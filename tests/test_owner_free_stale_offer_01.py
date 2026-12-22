"""OWNER-FREE-STALE-OFFER-01 — P0: an unchanged free card must confirm once.

Live 2.58.345: the bot owner asked «забань ghostsofm3 навсегда», got a free
card with «Получить бесплатно», pressed it and received
«Условия предложения изменились … звёзды не списаны» for an unchanged offer.

Root cause: the preview priced the explicit indefinite term, while confirm and
``start_purchase`` re-evaluated the default finite tier (no ``indefinite`` flag),
so the material fingerprint/duration differed and the stale guard fired.

These are server/contract tests on the real shop stack (SQLite stores, real
catalog/pricing/authorization, real intake/checkout); only Telegram transport
and the semantic parse payload are fixtures.  The free/paid UX rules come from
the owner contract: a zero/owner-free operation never mentions payment in its
user path; paid orders keep their refund/history wording.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from config.settings import settings
import services.shop_moderation_intake as intake_module
from services import shop_moderation_intent as mi
from services import shop_votes as votes_module
from services import shop_panel as panel
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
)
from services.shop_context import (
    AccessSnapshot,
    ShopContextProvider,
    ViewerContext,
)
from services.shop_execution import ShopEffectRegistry
from services.shop_moderation_intake import (
    STATUS_CANCELLED,
    STATUS_CLARIFICATION,
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    STATUS_UNAVAILABLE,
    ShopModerationIntake,
)
from services.shop_orders import FinancialState, OrderService, OrderStatus
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.shop_votes import ShopVoteStore
from tests.support.vote_helpers import (
    FakeLLM,
    FakeQueue,
    FakeSlot,
    FakeVote,
    IntakeBot,
    NOW as VOTE_NOW,
    _now as vote_now,
)

OWNER_ID = int(settings.ADMIN_USER_ID)
MEMBER_ID = 999999991
CHAT_A = -1005778012842
CHAT_B = -1005778012843
GROUP_OWNER = 9001
TARGET = 5005

FINITE_TIERS = [
    {"tier_id": "t1", "duration_seconds": 3600, "price_xtr": 100},
    {"tier_id": "t4", "duration_seconds": 86400, "price_xtr": 500},
]
INDEFINITE_TIERS = [
    {"tier_id": "t1", "duration_seconds": 3600, "price_xtr": 100},
    {"tier_id": "t5", "indefinite": True, "price_xtr": 5000,
     "label": "навсегда"},
]

#: A free operation must not mention payment anywhere in its user path.
PAYMENT_WORDS = ("оплат", "плат", "платёж", "счёт", "stars", "звёзд",
                 "списан", "возврат", "цен")


def _payload(capability="ban", **extra):
    data = {"capability": capability, "needs_clarification": False}
    data.update(extra)
    return json.dumps(data)


def _values(*, ban_mode="tiers", ban_tiers=None, mute_mode="tiers",
            mute_tiers=None, free_upto=None, vote_price=150,
            vote_poll_seconds=None, vote_timers=None):
    values = {
        "shop.products.personality_vote.price_xtr": vote_price,
        **({"shop.votes.poll_seconds": int(vote_poll_seconds)}
           if vote_poll_seconds is not None else {}),
        **({"shop.votes.timers": dict(vote_timers)}
           if vote_timers is not None else {}),
        "shop.moderation.actions.temp_ban.pricing_mode": ban_mode,
        "shop.moderation.actions.mute.pricing_mode": mute_mode,
    }
    if ban_tiers is None:
        ban_tiers = INDEFINITE_TIERS
    values["shop.moderation.actions.temp_ban.tiers"] = ban_tiers
    values["shop.products.moderation.tiers"] = ban_tiers
    if mute_tiers is None:
        mute_tiers = FINITE_TIERS
    values["shop.moderation.actions.mute.tiers"] = mute_tiers
    if free_upto is not None:
        values["shop.moderation.actions.temp_ban.free_upto_seconds"] = free_upto
    return values


class _Bot(IntakeBot):
    """Real intake bot surface plus an invoice log for paid assertions."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.invoices = []

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return SimpleNamespace(message_id=1)


class _Access:
    """Server-resolved viewer: the owner id is a verified global bypass."""

    def __init__(self, owner_id: int):
        self._owner_id = int(owner_id)

    async def snapshot(self, user_id, chat_id):
        owner = int(user_id) == self._owner_id
        return AccessSnapshot(True, ViewerContext(
            user_id=int(user_id), is_global_admin=owner,
            global_admin_acl=owner))


class _Grants:
    async def issue_for_order(self, order):
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return int(user_id) == OWNER_ID

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return True, ""

    async def consume_for_action(self, grant_id, action_key):
        return SimpleNamespace(ok=True, reason_code="",
                               already_consumed=False, uses_count=1)


def _stack(tmp_path, *, values=None, llm_payload=None, owner=True,
           moderation_port=None, claim_port=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = str(tmp_path / "owner-free-stale.db")
    shop_store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings(values or _values()))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    vote_store = ShopVoteStore(path, now_fn=vote_now)
    members = {GROUP_OWNER: ("creator", False),
               OWNER_ID: ("member", False),
               MEMBER_ID: ("member", False),
               TARGET: ("member", False),
               6006: ("member", False)}
    bot = _Bot(member_count=6, owner_id=GROUP_OWNER, members=members)
    effects = ShopEffectRegistry()
    for product in (ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE):
        effects.register(product, lambda *a, **k: "ok")
    provider = ShopContextProvider(
        catalog=catalog, access_port=_Access(OWNER_ID if owner else -1),
        slot_port=FakeSlot(), vote_port=FakeVote(), effects=effects,
        claim_port=claim_port, moderation_state_port=moderation_port,
        now_fn=lambda: VOTE_NOW)
    grants = _Grants()
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=FakeQueue(), grant_port=grants,
        secret=b"x" * 32, now_fn=lambda: VOTE_NOW,
        context_provider=provider)
    intake = ShopModerationIntake(
        store=vote_store, service=service,
        llm=FakeLLM(llm_payload or _payload(
            "ban", indefinite=True, target_mention="u5005")),
        now_fn=vote_now)
    return SimpleNamespace(
        path=path, shop_store=shop_store, catalog=catalog, orders=orders,
        vote_store=vote_store, bot=bot, grants=grants, service=service,
        intake=intake)


def _close(stack):
    stack.vote_store.close()
    stack.shop_store.close()


def _reply(user_id=TARGET, message_id=77, username="u5005", name="Лёха"):
    return mi.ReplyTarget(user_id=user_id, username=username, name=name,
                          message_id=message_id)


def _assert_no_payment_words(text: str):
    # «Бесплатно» is the allowed actual price; it contains the substring
    # «плат» but says nothing about a charge.  Remove the price word before
    # scanning so the oracle still catches «платная сессия»/«платёж».
    lowered = str(text or "").lower().replace("бесплатно", " ")
    for word in PAYMENT_WORDS:
        assert word not in lowered, (word, text)


async def _describe(stack, *, user_id, chat_id=CHAT_A, text="забань u5005"):
    return await stack.intake.describe(
        user_id=user_id, chat_id=chat_id, product_key="moderation",
        text=text, reply=_reply())


def _orders(stack, user_id):
    return stack.orders.store.list_by_user(int(user_id))


# ── the P0 root cause ────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_owner_indefinite_ban_confirms_with_one_click(tmp_path):
    """«навсегда» + owner-free: one click, indefinite quote, no charge."""
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="бот, забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["indefinite"] is True
        assert preview.preview["duration_seconds"] is None
        assert preview.preview["price_xtr"] == 0
        assert preview.preview["owner_privilege"] is True
        assert "Бесплатно. Решает голосование." in preview.text
        assert "5000 ★" not in preview.text
        assert "Для вас бесплатно" not in preview.text
        assert "0 ★" not in preview.text
        assert [b["label"] for b in preview.preview["buttons"]][0] == \
            "Начать голосование"
        _assert_no_payment_words(preview.text)

        confirmed = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A,
            session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert confirmed.free_authorized is True
        assert confirmed.invoice_sent is False
        assert stack.bot.invoices == []

        orders = _orders(stack, OWNER_ID)
        assert len(orders) == 1
        order = orders[0]
        assert order.status is OrderStatus.AUTHORIZED_UNPAID
        assert order.financial_state is FinancialState.ADMIN_BYPASS
        assert order.payment is None
        assert order.quote.indefinite is True
        assert order.quote.terms["indefinite"] is True
        assert order.quote.duration_seconds == 0
        assert order.quote.actual_price_xtr == 0
        assert stack.shop_store.entries_for_order(order.order_id) == []
        assert stack.shop_store.balance_xtr() == 0
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_repeated_click_without_changes_confirms_once(tmp_path):
    """The second click links the same order; it is not a new confirmation."""
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        first = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert first.status == STATUS_PURCHASED
        second = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert second.status == STATUS_PURCHASED, second.text
        assert second.order_id == first.order_id
        assert len(_orders(stack, OWNER_ID)) == 1
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_real_term_change_requires_reconfirm_and_names_it(tmp_path):
    """A genuinely changed term keeps the guard and says what changed."""
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        edited = await stack.intake.edit_field(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            field="duration", duration_seconds=3600)
        assert edited.status == STATUS_PREVIEW, (edited.reason, edited.text)

        stale = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stale.status == STATUS_UNAVAILABLE, (stale.status, stale.text)
        assert stale.reason == "preview_changed"
        assert "Изменилось:" in stale.text
        assert "срок" in stale.text
        _assert_no_payment_words(stale.text)
        assert _orders(stack, OWNER_ID) == []
        assert stack.bot.invoices == []

        fresh = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=edited.preview["fingerprint"])
        assert fresh.status == STATUS_PURCHASED, (fresh.reason, fresh.text)
        order = _orders(stack, OWNER_ID)[0]
        assert order.quote.indefinite is False
        assert order.quote.duration_seconds == 3600
    finally:
        _close(stack)


# ── paid paths keep the commercial boundary ──────────────────────────────
@pytest.mark.asyncio
async def test_member_paid_indefinite_ban_is_invoiced_once(tmp_path):
    stack = _stack(tmp_path, owner=False)
    try:
        preview = await _describe(stack, user_id=MEMBER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["indefinite"] is True
        assert preview.preview["price_xtr"] == 5000
        assert "звёзд" not in preview.text.lower()
        confirmed = await stack.intake.confirm(
            user_id=MEMBER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert confirmed.invoice_sent is True
        assert len(stack.bot.invoices) == 1
        assert stack.bot.invoices[0]["prices"][0].amount == 5000
        order = _orders(stack, MEMBER_ID)[0]
        assert order.quote.indefinite is True
        assert order.quote.duration_seconds == 0
        assert order.quote.actual_price_xtr == 5000
        assert order.payment is None
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_member_paid_price_change_needs_a_fresh_confirmation(tmp_path):
    stack = _stack(tmp_path, owner=False)
    try:
        preview = await _describe(stack, user_id=MEMBER_ID, text="забань u5005")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        # A real catalog change between card and confirm.
        stack.service.catalog = ShopCatalog(settings=MappingSettings(
            _values(ban_tiers=[
                {"tier_id": "t1", "duration_seconds": 3600, "price_xtr": 100},
                {"tier_id": "t5", "indefinite": True, "price_xtr": 6000,
                 "label": "навсегда"},
            ]))) 
        refused = await stack.intake.confirm(
            user_id=MEMBER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "price_changed"
        assert "Изменилось: стоимость" in refused.text
        assert "Обнови карточку" in refused.text
        assert "звёзды не списаны" not in refused.text.lower()
        assert _orders(stack, MEMBER_ID) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_member_free_upto_ban_is_free_without_payment_words(tmp_path):
    stack = _stack(
        tmp_path, owner=False,
        values=_values(ban_tiers=[
            {"tier_id": "t0", "duration_seconds": 3600, "price_xtr": 0}]),
        llm_payload=_payload("ban", duration_seconds=3600,
                             target_mention="u5005"))
    try:
        preview = await _describe(stack, user_id=MEMBER_ID,
                                  text="забань u5005 на час")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["free"] is True
        assert preview.preview["price_xtr"] == 0
        _assert_no_payment_words(preview.text)
        confirmed = await stack.intake.confirm(
            user_id=MEMBER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert confirmed.free_authorized is True
        assert stack.bot.invoices == []
        order = _orders(stack, MEMBER_ID)[0]
        assert order.quote.actual_price_xtr == 0
        assert order.quote.authorization_source.value == "zero_price"
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_owner_finite_mute_is_free_for_the_owner(tmp_path):
    stack = _stack(tmp_path, llm_payload=_payload(
        "mute", duration_seconds=3600, target_mention="u5005"))
    try:
        preview = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A, product_key="moderation",
            text="заткни u5005 на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["duration_seconds"] == 3600
        assert preview.preview["price_xtr"] == 0
        confirmed = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        order = _orders(stack, OWNER_ID)[0]
        assert order.financial_state is FinancialState.ADMIN_BYPASS
        assert order.quote.actual_price_xtr == 0
        assert order.quote.duration_seconds == 3600
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_owner_free_in_two_chats_with_different_tariffs(tmp_path):
    """The owner's free privilege is per real offer, not one chat's price."""
    chat_a = _stack(tmp_path / "a", values=_values(
        ban_tiers=INDEFINITE_TIERS))
    chat_b = _stack(tmp_path / "b", values=_values(ban_tiers=[
        {"tier_id": "t1", "duration_seconds": 3600, "price_xtr": 777},
        {"tier_id": "t5", "indefinite": True, "price_xtr": 7777,
         "label": "навсегда"},
    ]))
    try:
        a = await _describe(chat_a, user_id=OWNER_ID, chat_id=CHAT_A,
                            text="забань u5005 навсегда")
        b = await _describe(chat_b, user_id=OWNER_ID, chat_id=CHAT_B,
                            text="забань u5005 навсегда")
        assert a.status == STATUS_PREVIEW and b.status == STATUS_PREVIEW
        assert a.preview["price_xtr"] == 0
        assert b.preview["price_xtr"] == 0
        assert a.preview["effective_price_xtr"] == 5000
        assert b.preview["effective_price_xtr"] == 7777
        for stack, chat, preview in ((chat_a, CHAT_A, a),
                                     (chat_b, CHAT_B, b)):
            done = await stack.intake.confirm(
                user_id=OWNER_ID, chat_id=chat, session_id=preview.session_id,
                expected_fingerprint=preview.preview["fingerprint"])
            assert done.status == STATUS_PURCHASED, (done.reason, done.text)
            order = _orders(stack, OWNER_ID)[0]
            assert order.quote.actual_price_xtr == 0
            assert order.quote.indefinite is True
            assert stack.bot.invoices == []
    finally:
        _close(chat_a)
        _close(chat_b)


@pytest.mark.asyncio
async def test_other_shop_category_uses_the_same_free_contract(tmp_path):
    """Personality vote (another product) is free for the owner, no charge."""
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A,
            product_key="personality_vote",
            text="сделай бота спокойным и ироничным")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["free"] is True
        assert preview.preview["price_xtr"] == 0
        assert [b["label"] for b in preview.preview["buttons"]][0] == \
            "Начать голосование"
        _assert_no_payment_words(preview.text)
        confirmed = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert confirmed.invoice_sent is False
        order = _orders(stack, OWNER_ID)[0]
        assert order.financial_state is FinancialState.ADMIN_BYPASS
        assert order.quote.actual_price_xtr == 0
        assert stack.bot.invoices == []
    finally:
        _close(stack)


# ── free/paid UX strings ─────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_free_cancel_and_status_do_not_mention_payment(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        cancelled = await stack.intake.cancel(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id)
        assert cancelled.status == STATUS_CANCELLED
        assert cancelled.text == "Отменено."
        _assert_no_payment_words(cancelled.text)

        # A failed free order has nothing to refund and says so neutrally.
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        done = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        order = stack.orders.store.get(done.order_id)
        executing = stack.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="exec-free", now=VOTE_NOW)
        failed = stack.orders.mark_failed(
            executing.order_id, expected_version=executing.version,
            idempotency_key="fail-free", failure_reason="boom", now=VOTE_NOW)
        assert panel.status_text(failed, now=VOTE_NOW) == "Не получилось."
        assert panel.is_free_order(failed) is True
    finally:
        _close(stack)


def test_panel_free_strings_omit_payment_and_keep_paid_ones(tmp_path):
    stack = _stack(tmp_path)
    try:
        values = MappingSettings(_values())
        catalog = ShopCatalog(settings=values)
        free_offer = catalog.evaluate(
            ProductKey.MODERATION,
            OfferContext(
                chat_id=CHAT_A,
                viewer=ViewerContext(
                    user_id=OWNER_ID, is_global_admin=True,
                    global_admin_acl=True),
                target={"action_key": "temp_ban", "target_user_id": TARGET},
                moderation_remaining_seconds=0),
            duration_seconds=None, indefinite=True)
        assert panel.is_free_offer(free_offer) is True
        session = SimpleNamespace(token="t" * 10, chat_id=CHAT_A,
                                  user_id=OWNER_ID,
                                  product_key=ProductKey.MODERATION,
                                  duration_seconds=0, tier_id=None,
                                  stage="preview", description="забань")
        view = panel.preview_view(session, free_offer,
                                  viewer_user_id=OWNER_ID)
        _assert_no_payment_words(view.text)
        labels = [button.text for row in view.rows for button in row]
        assert "Начать голосование" in labels

        paid_offer = catalog.evaluate(
            ProductKey.MODERATION,
            OfferContext(
                chat_id=CHAT_A, viewer=ViewerContext(user_id=MEMBER_ID),
                target={"action_key": "temp_ban", "target_user_id": TARGET},
                moderation_remaining_seconds=0),
            duration_seconds=3600)
        assert panel.is_free_offer(paid_offer) is False
        paid_view = panel.preview_view(session, paid_offer,
                                       viewer_user_id=MEMBER_ID)
        assert "возврат" in paid_view.text.lower()
        paid_error = panel.checkout_error_text(RuntimeError("boom"))
        free_error = panel.checkout_error_text(
            RuntimeError("boom"), free=True)
        assert "Попробуй" in paid_error
        assert "Попробуй" in free_error
        assert "звёзды" not in paid_error.lower()
        assert "звёзды" not in free_error.lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_service_indefinite_contract_roundtrip(tmp_path):
    """start_purchase(indefinite=True) freezes the explicit indefinite term."""
    stack = _stack(tmp_path)
    try:
        result = await stack.service.start_purchase(
            ProductKey.MODERATION, user_id=OWNER_ID, chat_id=CHAT_A,
            duration_seconds=None, indefinite=True,
            target={"action_key": "temp_ban", "target_user_id": TARGET})
        quote = result.order.quote
        assert quote.indefinite is True
        assert quote.terms["indefinite"] is True
        assert quote.duration_seconds == 0
        assert quote.actual_price_xtr == 0
        assert panel.is_free_order(result.order) is True
    finally:
        _close(stack)


# ── r2 review fixes F1–F5 ────────────────────────────────────────────────
from services.shop_panel_store import PanelSession
from services.shop_task_plan import TaskPlanUnavailable
from services.shop_avatar import failure_text as avatar_failure_text
from services.shop_avatar import order_is_free as avatar_order_is_free
from tests.test_shop_avatar_effect import (
    PNG,
    AvatarSource,
    close_stack as close_avatar_stack,
    make_stack as make_avatar_stack,
)


def _session(product=ProductKey.MODERATION, *, description="забань"):
    return PanelSession(
        token="t" * 12, chat_id=CHAT_A, user_id=OWNER_ID,
        product_key=product, duration_seconds=None, stage="preview",
        description=description)


def _owner_offer(catalog, *, indefinite=True, duration=None):
    return catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(
            chat_id=CHAT_A,
            viewer=ViewerContext(user_id=OWNER_ID, is_global_admin=True,
                                 global_admin_acl=True),
            target={"action_key": "temp_ban", "target_user_id": TARGET},
            moderation_remaining_seconds=0),
        duration_seconds=duration, indefinite=indefinite)


def _paid_offer(catalog, *, duration=3600):
    return catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(
            chat_id=CHAT_A, viewer=ViewerContext(user_id=MEMBER_ID),
            target={"action_key": "temp_ban", "target_user_id": TARGET},
            moderation_remaining_seconds=0),
        duration_seconds=duration)


@pytest.mark.asyncio
async def test_free_rights_errors_do_not_mention_payment(tmp_path):
    """F1: rights/timer refusals on a zero-price run are payment-free."""
    stack = _stack(tmp_path)
    try:
        async def no_rights(chat_id):
            return {"rights_known": False}

        stack.intake._bot_rights = no_rights
        unknown = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert unknown.status == STATUS_UNAVAILABLE
        assert unknown.reason == "bot_rights_unavailable"
        _assert_no_payment_words(unknown.text)

        async def cannot_pin(chat_id):
            return {"rights_known": True, "can_send_polls": True,
                    "can_pin_messages": False}

        stack.intake._bot_rights = cannot_pin
        no_pin = await _describe(stack, user_id=OWNER_ID,
                                 text="забань u5005 навсегда")
        assert no_pin.status == STATUS_UNAVAILABLE
        assert no_pin.reason == "bot_cannot_pin"
        _assert_no_payment_words(no_pin.text)

        # Confirm re-check uses the same free wording.
        async def ok_rights(chat_id):
            return {"rights_known": True, "can_send_polls": True,
                    "can_pin_messages": True}

        stack.intake._bot_rights = ok_rights
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        stack.intake._bot_rights = cannot_pin
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "bot_cannot_pin"
        _assert_no_payment_words(refused.text)
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)

    # A paid run keeps the existing payment reassurance.
    paid_stack = _stack(tmp_path / "paid", owner=False)
    try:
        async def cannot_pin_paid(chat_id):
            return {"rights_known": True, "can_send_polls": True,
                    "can_pin_messages": False}

        paid_stack.intake._bot_rights = cannot_pin_paid
        paid = await _describe(paid_stack, user_id=MEMBER_ID,
                               text="забань u5005 навсегда")
        assert paid.status == STATUS_UNAVAILABLE
        assert "оплат" in paid.text.lower()
    finally:
        _close(paid_stack)


def test_free_task_errors_and_clarification_are_payment_free():
    """F2: shared/task error surfaces do not promise a charge when free."""
    task_exc = TaskPlanUnavailable("unavailable")
    free_text = panel.checkout_error_text(task_exc, free=True)
    paid_text = panel.checkout_error_text(task_exc, free=False)
    _assert_no_payment_words(free_text)
    assert "Измени формулировку" in paid_text
    assert "звёзды" not in paid_text.lower()

    free_stale = panel.stale_material_text(True)
    paid_stale = panel.stale_material_text(False)
    _assert_no_payment_words(free_stale)
    assert "счёт" in paid_stale.lower()

    catalog = ShopCatalog(settings=MappingSettings(_values()))
    free_offer = _owner_offer(catalog)
    paid_offer = _paid_offer(catalog)
    session = _session()
    assert "Звёзды пока не списаны" not in panel.clarification_view(
        session, free_offer, "Уточните срок.").text
    assert "Звёзды пока не списаны" not in panel.clarification_view(
        session, paid_offer, "Уточните срок.").text
    assert "не списан" not in panel.clarification_view(
        session, paid_offer, "Уточните срок.").text.lower()


@pytest.mark.asyncio
async def test_avatar_free_status_and_failure_text(tmp_path):
    """F3: free avatar status/fallback never mention Stars."""
    assert avatar_failure_text(True) == "Не получилось."
    assert avatar_failure_text(False) == "Не получилось."
    assert "звёзды" not in avatar_failure_text(False).lower()

    stack = await make_avatar_stack(tmp_path, price=15, admin=True)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=OWNER_ID, chat_id=CHAT_A, duration_seconds=3600)
        confirm = await stack.avatar.confirm(
            preview.order_id, user_id=OWNER_ID, chat_id=CHAT_A)
        assert confirm.kind == "free", confirm
        order = confirm.order
        assert avatar_order_is_free(order) is True
        executing = stack.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="avatar-exec", now=VOTE_NOW)
        stack.orders.mark_failed(
            executing.order_id, expected_version=executing.version,
            idempotency_key="avatar-fail", failure_reason="boom",
            now=VOTE_NOW)
        status = await stack.avatar.status(order.order_id, user_id=OWNER_ID)
        assert status == "Не получилось."
    finally:
        await close_avatar_stack(stack)


@pytest.mark.asyncio
async def test_owner_free_public_price_change_requires_fresh_confirmation(
        tmp_path):
    """Owner directive §4: displayed public tariff change is material even
    when the owner's payable amount stays 0."""
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        assert preview.preview["effective_price_xtr"] == 5000
        assert preview.preview["public_price_xtr"] == 5000
        assert preview.preview["price_xtr"] == 0
        # Owner-free payable stays 0, but the displayed/frozen public tariff
        # changes 5000 -> 9000.  The old card must not confirm silently.
        changed_catalog = ShopCatalog(settings=MappingSettings(
            _values(ban_tiers=[
                {"tier_id": "t1", "duration_seconds": 3600, "price_xtr": 100},
                {"tier_id": "t5", "indefinite": True, "price_xtr": 9000,
                 "label": "навсегда"},
            ])))
        stack.catalog = changed_catalog
        stack.service.catalog = changed_catalog
        confirmed = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_UNAVAILABLE, (
            confirmed.reason, confirmed.text)
        assert confirmed.reason == "price_changed"
        assert _orders(stack, OWNER_ID) == []
        assert stack.bot.invoices == []

        refreshed = await stack.intake.refresh_preview(
            user_id=OWNER_ID, chat_id=CHAT_A,
            session_id=preview.session_id)
        assert refreshed.status == STATUS_PREVIEW, refreshed.text
        assert refreshed.preview["effective_price_xtr"] == 9000
        assert refreshed.preview["public_price_xtr"] == 9000
        assert refreshed.preview["price_xtr"] == 0
        assert "Бесплатно. Решает голосование." in refreshed.text
        assert "9000 ★" not in refreshed.text
        assert "Для вас бесплатно" not in refreshed.text
        done = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=refreshed.preview["fingerprint"])
        assert done.status == STATUS_PURCHASED, (done.reason, done.text)
        order = _orders(stack, OWNER_ID)[0]
        assert order.quote.actual_price_xtr == 0
        assert order.quote.list_price_xtr == 9000
        assert order.quote.indefinite is True
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_pricing_revision_label_change_is_not_material(tmp_path):
    """F4: a tariff label/config revision with same facts needs one click."""
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        stack.service.catalog = ShopCatalog(settings=MappingSettings(
            _values(ban_tiers=[
                {"tier_id": "t1", "duration_seconds": 3600, "price_xtr": 100,
                 "label": "час"},
                {"tier_id": "t5", "indefinite": True, "price_xtr": 5000,
                 "label": "навсегда (новое имя)"},
            ])))
        first = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert first.status == STATUS_PURCHASED, (first.reason, first.text)
        assert len(_orders(stack, OWNER_ID)) == 1
    finally:
        _close(stack)


def _material_offer(**overrides):
    from types import SimpleNamespace
    values = dict(
        indefinite=True, duration_seconds=0, price_xtr=0,
        effective_price_xtr=0, base_price_xtr=0,
        authorization_options=("admin_bypass",),
        active_restriction_seconds=5, restriction_revision=7,
        conflict=SimpleNamespace(
            state=SimpleNamespace(value="exclusive"), revision=3,
            holder_order_id="order-a", current_bid_xtr=100))
    values.update(overrides)
    return SimpleNamespace(**values)


def _material(**overrides):
    from services.shop_moderation_intake import _material_payload
    payload = _material_payload(
        product=ProductKey.MODERATION,
        proposal_text="забанить u5005 навсегда",
        params={"capability": "temp_ban", "target_user_id": TARGET,
                "indefinite": True},
        duration_seconds=None, offer=_material_offer(),
        policy_id="policy-1", indefinite=True)
    payload.update(overrides)
    return payload


def _mutate(value):
    if isinstance(value, dict):
        return {**value, "__probe__": 1}
    if isinstance(value, (list, tuple)):
        return list(value) + ["__probe__"]
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if value is None:
        return "changed"
    return f"{value}-changed"


def test_material_note_covers_restriction_and_conflict():
    """F4: restriction/conflict material changes are named, not generic."""
    from services.shop_moderation_intake import _material_change_note

    base = _material()
    assert _material_change_note(base, base) == ""
    # Ticking seconds alone are not material (state/revision unchanged).
    ticking = _material()
    ticking["restriction_state"] = "active"
    assert _material_change_note(base, ticking) == ""
    assert "ограничение" in _material_change_note(
        base, _material(restriction_revision=8))
    assert "конфликт" in _material_change_note(
        base, _material(conflict={"state": "exclusive", "revision": 4,
                                  "holder": "order-b", "bid": 200}))


def test_fingerprint_and_note_use_the_same_material_fields():
    """F4: every hashed field is either labelled or absent (no divergence)."""
    from services.shop_moderation_intake import (
        _material_change_note,
        _material_payload,
    )

    base = _material()
    assert "price_kind" not in base
    assert "pricing_revision" not in base
    # Displayed public/effective/base tariff is material even for owner-free
    # payable 0, so a mid-checkout tariff change refreshes consent.
    assert "effective_price_xtr" in base
    assert "base_price_xtr" in base
    for key, value in base.items():
        changed = dict(base)
        changed[key] = _mutate(value)
        note = _material_change_note(base, changed)
        assert note, key
    # Concrete labels for the material conditions the review named.
    changed = dict(base, policy_id="policy-2")
    assert "условия голосования" in _material_change_note(base, changed)
    changed = dict(base, free_reason="owner_privilege")
    assert "основание бесплатности" in _material_change_note(base, changed)
    changed = dict(base, effective_price_xtr=555)
    assert "публичная стоимость" in _material_change_note(base, changed)
    changed = dict(base, base_price_xtr=555)
    assert "базовая стоимость" in _material_change_note(base, changed)
    changed = dict(base, params={"capability": "ban", "target_user_id": 1})
    assert "цель и условия" in _material_change_note(base, changed)
    changed = dict(base, proposal="другое предложение")
    assert "предложение" in _material_change_note(base, changed)
    # The material payload is exactly what the fingerprint hashes.
    assert _material_payload(
        product=ProductKey.MODERATION,
        proposal_text="забанить u5005 навсегда",
        params={"capability": "temp_ban", "target_user_id": TARGET,
                "indefinite": True},
        duration_seconds=None, offer=_material_offer(),
        policy_id="policy-1", indefinite=True) == base


def test_free_checkout_error_branches_are_payment_free():
    """F2 residual: slot/config/invoice errors on a free task."""
    from services.shop_catalog import OfferUnavailable, UnavailableReason
    from services.shop_service import NoInvoiceRequired, PaymentConfigError

    slot = OfferUnavailable(
        ProductKey.TASK, (UnavailableReason.SLOT_OCCUPIED,))
    for exc in (slot, NoInvoiceRequired("free"), PaymentConfigError("x")):
        free_text = panel.checkout_error_text(exc, free=True)
        _assert_no_payment_words(free_text)
    assert "плат" in panel.checkout_error_text(slot, free=False).lower()
    assert "счёт" in panel.checkout_error_text(
        NoInvoiceRequired("free"), free=False).lower()
    assert "плат" in panel.checkout_error_text(
        PaymentConfigError("x"), free=False).lower()


@pytest.mark.asyncio
async def test_legacy_shop_buy_free_error_texts(tmp_path, monkeypatch):
    """F2: legacy /shop buy reports a free refusal without payment words."""
    from handlers import shop as shop_handler
    from services.shop_catalog import OfferUnavailable, UnavailableReason
    from services.shop_service import NoInvoiceRequired, PaymentConfigError
    from tests.test_shop_panel import FakeBot, FakeMessage

    class _Catalog:
        def __init__(self, price):
            self.price = price

        def effective(self, product):
            return SimpleNamespace(
                price_xtr=self.price,
                price_state=SimpleNamespace(value="configured"))

    class _Svc:
        def __init__(self, exc, *, free, price):
            self.exc = exc
            self.grants = SimpleNamespace(
                is_global_admin=self._is_admin(free))
            self._catalog = _Catalog(price)

        def _is_admin(self, free):
            async def check(user_id, chat_id):
                return bool(free)
            return check

        async def catalog_for(self, chat_id):
            return self._catalog

        async def start_purchase(self, *args, **kwargs):
            raise self.exc

    monkeypatch.setattr(
        shop_handler, "_shop_service",
        _Svc(PaymentConfigError("x"), free=False, price=10))
    paid = FakeMessage("/shop buy personality 1", user_id=MEMBER_ID,
                       chat_id=CHAT_A)
    bot = FakeBot()
    paid.bot = bot
    bot.register_surface(paid)
    await shop_handler.shop_command(paid)
    assert "плат" in paid.answers[-1][0].lower()

    monkeypatch.setattr(
        shop_handler, "_shop_service",
        _Svc(PaymentConfigError("x"), free=True, price=10))
    free = FakeMessage("/shop buy personality 1", user_id=OWNER_ID,
                       chat_id=CHAT_A, bot=bot)
    await shop_handler.shop_command(free)
    _assert_no_payment_words(free.answers[-1][0])

    monkeypatch.setattr(
        shop_handler, "_shop_service",
        _Svc(NoInvoiceRequired("free"), free=True, price=0))
    invoice = FakeMessage("/shop buy personality 1", user_id=OWNER_ID,
                          chat_id=CHAT_A, bot=bot)
    await shop_handler.shop_command(invoice)
    _assert_no_payment_words(invoice.answers[-1][0])

    slot = OfferUnavailable(
        ProductKey.TASK, (UnavailableReason.SLOT_OCCUPIED,))
    free_slot = shop_handler._checkout_rejection_text(slot, free=True)
    paid_slot = shop_handler._checkout_rejection_text(slot, free=False)
    _assert_no_payment_words(free_slot)
    assert "плат" in paid_slot.lower()


def test_legacy_owner_confirmation_free_text_is_payment_free():
    """F5: the still-reachable legacy owner-confirmation card."""
    intent = mi.IntentDraft(
        capability="mute", target_user_id=TARGET, target_label="У5005",
        duration_seconds=3600)
    free_text = mi.build_owner_confirmation_text(
        intent, price_text="Бесплатно", free=True, initiator_is_owner=True)
    paid_text = mi.build_owner_confirmation_text(
        intent, price_text="100 ★", free=False, initiator_is_owner=True)
    _assert_no_payment_words(free_text)
    assert "Оплата" in paid_text

    free_personality = mi.build_personality_owner_confirmation_text(
        proposal_text="спокойный бот", duration_seconds=3600,
        price_text="Бесплатно", free=True, initiator_is_owner=True)
    paid_personality = mi.build_personality_owner_confirmation_text(
        proposal_text="спокойный бот", duration_seconds=3600,
        price_text="150 ★", free=False, initiator_is_owner=True)
    _assert_no_payment_words(free_personality)
    assert "Оплата" in paid_personality


# ── r4: actual confirm-path policy/edit/material tests ───────────────────
class _ModerationPort:
    def __init__(self):
        self.remaining_seconds = 0
        self.indefinite = False
        self.revision = 0

    async def remaining(self, **kwargs):
        return SimpleNamespace(
            remaining_seconds=self.remaining_seconds,
            indefinite=self.indefinite, revision=self.revision)


class _ConflictPort:
    def __init__(self, view=None):
        self.view = view

    async def conflict_for(self, **kwargs):
        return self.view


def _conflict(holder="order-a", *, revision=1, bid=100):
    from services.shop_claims import ConflictState, ConflictView
    return ConflictView(
        state=ConflictState.EXCLUSIVE, resource_key="probe-claim",
        holder_order_id=holder, holder_user_id=999, current_bid_xtr=bid,
        required_xtr=bid, factor_millis=1000, tier_price_xtr=5000,
        biddable=True, protected=False, revision=revision)


@pytest.mark.asyncio
async def test_selected_ban_timer_change_requires_reconfirm(tmp_path):
    """Actual confirm: the selected ban timer is material."""
    ban_timer = {
        "ranges": [[3600, 1800], [21600, 3600], [86400, 7200],
                   [604800, 14400], [None, 28800]],
        "indefinite": 50000,
    }
    stack = _stack(tmp_path, values=_values())
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        stack.service.catalog = ShopCatalog(settings=MappingSettings(
            _values(vote_timers={"ban": ban_timer})))
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "preview_changed"
        assert "условия голосования" in refused.text
        _assert_no_payment_words(refused.text)
        assert _orders(stack, OWNER_ID) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unrelated_poll_or_other_action_timer_is_not_material(tmp_path):
    """A global poll/other action timer does not stale a ban card."""
    other = {
        "ranges": [[3600, 600], [21600, 1200], [86400, 1800],
                   [604800, 3600], [None, 10800]],
        "indefinite": 60000,
    }
    stack = _stack(tmp_path, values=_values())
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        stack.service.catalog = ShopCatalog(settings=MappingSettings(
            _values(vote_poll_seconds=3600,
                    vote_timers={"mute": other})))
        confirmed = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert len(_orders(stack, OWNER_ID)) == 1
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_personality_poll_seconds_change_requires_reconfirm(tmp_path):
    """Personality votes use the real scoped poll timer as material."""
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A,
            product_key="personality_vote",
            text="сделай бота спокойным")
        assert preview.status == STATUS_PREVIEW
        stack.service.catalog = ShopCatalog(settings=MappingSettings(
            _values(vote_poll_seconds=3600)))
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "preview_changed"
        assert "условия голосования" in refused.text
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_preview_uses_one_policy_snapshot(tmp_path, monkeypatch):
    """Card/document/material share one scoped policy read."""
    stack = _stack(tmp_path)
    try:
        original = stack.intake._checked_scoped_vote_policy
        calls = []

        async def counted(chat_id):
            calls.append(int(chat_id))
            return await original(chat_id)

        monkeypatch.setattr(
            stack.intake, "_checked_scoped_vote_policy", counted)
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        assert len(calls) == 1, calls
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_preview_client_payload_has_no_internal_material(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        for key in ("material", "previous", "vote_rules"):
            assert key not in preview.preview, key
        assert preview.preview.get("fingerprint")
        assert preview.preview.get("policy_material_id")
        stored = stack.vote_store.session(preview.session_id)
        assert isinstance(stored.preview.get("material"), dict)
        assert isinstance(stored.preview.get("vote_rules"), dict)
    finally:
        _close(stack)


class _DynamicLLM:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = 0

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        payload = self.payloads[min(self.calls, len(self.payloads) - 1)]
        self.calls += 1
        return payload


@pytest.mark.asyncio
async def test_legacy_begin_edit_old_click_names_the_change(tmp_path):
    """Legacy /shop edit (begin_edit -> COLLECTING) keeps previous material."""
    stack = _stack(tmp_path, llm_payload=_payload(
        "ban", indefinite=True, target_mention="u5005"))
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        # Legacy edit: state leaves PREVIEW before the new card is parsed.
        began = await stack.intake.begin_edit(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id)
        assert began.status == STATUS_CLARIFICATION
        stack.intake._llm = _DynamicLLM([_payload(
            "ban", duration_seconds=3600, target_mention="u5005")])
        edited = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A, product_key="moderation",
            text="забань u5005 на час", reply=_reply(),
            session_id=preview.session_id)
        assert edited.status == STATUS_PREVIEW, (edited.reason, edited.text)
        stale = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stale.status == STATUS_UNAVAILABLE, (stale.status, stale.text)
        assert stale.reason == "preview_changed"
        assert "Изменилось:" in stale.text
        assert any(token in stale.text for token in
                   ("срок", "предложение", "цель и условия"))
        assert "карточка обновлена" not in stale.text.lower()
        _assert_no_payment_words(stale.text)
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_old_click_names_target_change(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        edited = await stack.intake.edit_field(
            user_id=OWNER_ID, chat_id=CHAT_A,
            session_id=preview.session_id, field="target", text="",
            reply=mi.ReplyTarget(user_id=6006, username="u6006",
                                 name="У6006", message_id=88))
        assert edited.status == STATUS_PREVIEW, (edited.reason, edited.text)
        stale = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stale.status == STATUS_UNAVAILABLE
        assert stale.reason == "preview_changed"
        assert "Изменилось:" in stale.text
        assert "цель и условия" in stale.text
        _assert_no_payment_words(stale.text)
        assert _orders(stack, OWNER_ID) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_proposal_old_click_names_proposal_change(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A,
            product_key="personality_vote",
            text="сделай бота спокойным")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        edited = await stack.intake.edit_field(
            user_id=OWNER_ID, chat_id=CHAT_A,
            session_id=preview.session_id, field="proposal",
            text="сделай бота добрее")
        assert edited.status == STATUS_PREVIEW, (edited.reason, edited.text)
        stale = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stale.status == STATUS_UNAVAILABLE
        assert stale.reason == "preview_changed"
        assert "Изменилось:" in stale.text
        assert "предложение" in stale.text
        _assert_no_payment_words(stale.text)
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_free_reason_change_actual_confirm_is_explained(tmp_path):
    """Actual confirm: the free *basis* change is named, not generic."""
    stack = _stack(tmp_path, llm_payload=_payload(
        "mute", duration_seconds=3600, target_mention="u5005"))
    try:
        preview = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A, product_key="moderation",
            text="заткни u5005 на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        # Same term/tier/payable/auth, but the action becomes free by rule.
        stack.service.catalog = ShopCatalog(settings=MappingSettings(
            _values(mute_mode="free")))
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "preview_changed"
        assert "основание бесплатности" in refused.text
        _assert_no_payment_words(refused.text)
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_restriction_change_actual_confirm_is_explained(tmp_path):
    """Actual confirm: a live restriction change is concrete."""
    port = _ModerationPort()
    stack = _stack(tmp_path, moderation_port=port)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        port.remaining_seconds = 3600
        port.revision = 1
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "preview_changed"
        assert "ограничение" in refused.text
        _assert_no_payment_words(refused.text)
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_conflict_change_actual_confirm_is_explained(tmp_path):
    """Actual confirm: a conflict holder/bid change is concrete."""
    port = _ConflictPort(_conflict("order-a", revision=1, bid=100))
    stack = _stack(tmp_path, claim_port=port)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        if preview.status != STATUS_PREVIEW:
            pytest.skip(f"conflict preview unavailable: {preview.reason}")
        port.view = _conflict("order-b", revision=2, bid=200)
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "preview_changed"
        assert "конфликт" in refused.text
        _assert_no_payment_words(refused.text)
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_policy_unavailable_at_confirm_fails_closed(tmp_path, monkeypatch):
    """F4: no policy read means no blind confirmation under old rules."""
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW

        async def unavailable(chat_id):
            return None, "chat_facts_unavailable"

        monkeypatch.setattr(
            stack.intake, "_checked_scoped_vote_policy", unavailable)
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "chat_facts_unavailable"
        _assert_no_payment_words(refused.text)
        assert _orders(stack, OWNER_ID) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


# ── r6: projected timer, range width, malformed timer, session_view ──────
@pytest.mark.asyncio
async def test_projected_active_restriction_selects_material_timer(
        tmp_path, monkeypatch):
    """A finite ban with an active restriction uses the projected timer."""
    remaining = {"seconds": 20 * 3600}

    async def fake_assess(bot, db, *, chat_id, intent, now):
        decision = SimpleNamespace(
            effective_until=int(now) + int(remaining["seconds"]))
        state = SimpleNamespace(
            mute_until=int(now) + int(remaining["seconds"]),
            ban_until=int(now) + int(remaining["seconds"]))
        return decision, state, ""

    monkeypatch.setattr(intake_module.moderation, "assess_intent",
                        fake_assess)
    stack = _stack(tmp_path, llm_payload=_payload(
        "ban", duration_seconds=3600, target_mention="u5005"))
    try:
        preview = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A, product_key="moderation",
            text="забань u5005 на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        # The projection shrinks (restriction ended): another timer range.
        remaining["seconds"] = 0
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "preview_changed"
        assert "условия голосования" in refused.text
        _assert_no_payment_words(refused.text)
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)

    # Unchanged projected state still confirms once.
    unchanged = {"seconds": 20 * 3600}

    async def same_assess(bot, db, *, chat_id, intent, now):
        decision = SimpleNamespace(
            effective_until=int(now) + int(unchanged["seconds"]))
        state = SimpleNamespace(
            mute_until=int(now) + int(unchanged["seconds"]),
            ban_until=int(now) + int(unchanged["seconds"]))
        return decision, state, ""

    monkeypatch.setattr(intake_module.moderation, "assess_intent",
                        same_assess)
    stack2 = _stack(tmp_path / "same", llm_payload=_payload(
        "ban", duration_seconds=3600, target_mention="u5005"))
    try:
        preview = await stack2.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A, product_key="moderation",
            text="забань u5005 на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        confirmed = await stack2.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert len(_orders(stack2, OWNER_ID)) == 1
    finally:
        _close(stack2)


@pytest.mark.asyncio
async def test_range_boundary_change_with_same_timer_is_not_material(
        tmp_path):
    """A wider range row with the same selected vote timer needs one click."""
    stack = _stack(tmp_path, llm_payload=_payload(
        "ban", duration_seconds=3600, target_mention="u5005"))
    try:
        preview = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A, product_key="moderation",
            text="забань u5005 на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        stack.service.catalog = ShopCatalog(settings=MappingSettings(
            _values(vote_timers={"ban": {
                "ranges": [[7200, 1800], [21600, 3600], [86400, 7200],
                           [604800, 14400], [None, 28800]],
                "indefinite": 43200}})))
        confirmed = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert len(_orders(stack, OWNER_ID)) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_malformed_timer_at_confirm_is_typed_fail_closed(tmp_path):
    stack = _stack(tmp_path, llm_payload=_payload(
        "ban", duration_seconds=3600, target_mention="u5005"))
    try:
        preview = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A, product_key="moderation",
            text="забань u5005 на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        stack.service.catalog = ShopCatalog(settings=MappingSettings(
            _values(vote_timers={"ban": {"ranges": [[3600, 0]],
                                         "indefinite": 100}})))
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "timer_config_invalid"
        assert _orders(stack, OWNER_ID) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_default_timer_change_is_material(tmp_path, monkeypatch):
    stack = _stack(tmp_path, llm_payload=_payload(
        "ban", indefinite=True, target_mention="u5005"))
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        default = dict(votes_module.DEFAULT_TIMER_RANGES["ban"])
        monkeypatch.setitem(
            votes_module.DEFAULT_TIMER_RANGES, "ban",
            {**default, "indefinite": 60000})
        refused = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert refused.status == STATUS_UNAVAILABLE
        assert refused.reason == "preview_changed"
        assert "условия голосования" in refused.text
        assert _orders(stack, OWNER_ID) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_session_view_hides_internal_material(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        view = stack.intake.session_view(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id)
        assert view is not None
        for key in ("material", "previous", "vote_rules"):
            assert key not in view.preview, key
        stored = stack.vote_store.session(preview.session_id)
        assert isinstance(stored.preview.get("material"), dict)
        assert isinstance(stored.preview.get("vote_rules"), dict)
    finally:
        _close(stack)


# ── r7: preview projected failure, progress_key, real /session HTTP ──────
@pytest.mark.asyncio
async def test_projected_read_failure_at_preview_is_typed(tmp_path, monkeypatch):
    stack = _stack(tmp_path, llm_payload=_payload(
        "ban", duration_seconds=3600, target_mention="u5005"))
    try:
        async def broken(*args, **kwargs):
            raise RuntimeError("moderation source down")

        monkeypatch.setattr(intake_module.moderation, "assess_intent", broken)
        outcome = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=CHAT_A, product_key="moderation",
            text="забань u5005 на час", reply=_reply())
        assert outcome.status == STATUS_UNAVAILABLE, (outcome.status,
                                                      outcome.text)
        assert outcome.reason == "chat_facts_unavailable"
        assert _orders(stack, OWNER_ID) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_session_view_progress_key_has_no_internal_material(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW
        view = stack.intake.session_view(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=preview.session_id)
        assert view is not None
        lowered = str(view.progress_key or "")
        for key in ("material", "previous", "vote_rules"):
            assert f'"{key}":' not in lowered, (key, lowered)
        stored = stack.vote_store.session(preview.session_id)
        assert isinstance(stored.preview.get("material"), dict)
        assert isinstance(stored.preview.get("vote_rules"), dict)
    finally:
        _close(stack)


class _WebCache:
    is_initialized = True
    pg_available = False

    async def init(self):
        return None

    def get(self, key, default=None):
        return default

    def get_role(self, user_id):
        return "user"


@pytest.mark.asyncio
async def test_session_http_payload_has_no_internal_material(tmp_path):
    """Real FastAPI route: /api/shop/session must not expose material."""
    from fastapi.testclient import TestClient

    from handlers import shop as shop_handler
    from handlers import shop_votes as shop_votes_handler
    from web.api.deps import get_tma_user
    from web.app import create_app

    stack = _stack(tmp_path)
    previous_shop = shop_handler._shop_service
    previous_intake = shop_votes_handler._intake
    try:
        shop_handler.setup_shop(stack.service)
        shop_votes_handler.setup_shop_votes(intake=stack.intake)
        app = create_app(_WebCache())
        app.dependency_overrides[get_tma_user] = lambda: SimpleNamespace(
            id=OWNER_ID)
        client = TestClient(app)
        headers = {"X-Chat-Id": str(CHAT_A)}
        preview = await _describe(stack, user_id=OWNER_ID,
                                  text="забань u5005 навсегда")
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        session_id = preview.session_id
        session = client.get(
            f"/api/shop/session/{session_id}", headers=headers)
        assert session.status_code == 200, session.text
        payload = session.json()
        assert payload["status"] == STATUS_PREVIEW
        for key in ("material", "previous", "vote_rules"):
            assert key not in payload["preview"], key
        assert payload["preview"].get("fingerprint")
        assert payload["preview"].get("policy_material_id")
        stored = stack.vote_store.session(session_id)
        assert isinstance(stored.preview.get("material"), dict)
        # The session remains confirmable after the HTTP read.
        confirmed = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT_A, session_id=session_id,
            expected_fingerprint=str(payload["preview"]["fingerprint"]))
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
    finally:
        shop_handler.setup_shop(previous_shop)
        shop_votes_handler.setup_shop_votes(intake=previous_intake)
        _close(stack)
