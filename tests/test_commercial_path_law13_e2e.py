"""COMMERCIAL-PATH-LAW13-01 — full user journey for a paid moderation kick.

Owner directive 2026-12-10 (A–K) and Law 13.  These are *journey* tests: the
real ``Handler``/intake/service/vote lifecycle/worker/store code runs on a
throwaway SQLite database against a simulated Telegram Bot API, and the
scenario asserts the independent facts a user sees: preview text/buttons,
invoice, absence of poll/effect before authorization, payment, poll, vote,
actual kick, ledger/refund state and visibility of the outcome.

Boundary honesty:
* A real L1/model is not configured for this isolated run.  The semantic
  request is therefore parsed through frozen typed moderation intents (the
  same shape the paid UI freezes); the intake/handlers/pricing/execution are
  the real product code.  Every such test says so explicitly.
* Telegram is the existing ``FakeTelegramSession`` behind a real
  ``aiogram.Bot`` (external membership/poll/effect API only).  The mini-app
  rendered UI has no browser here; C exercises the real FastAPI endpoint
  functions and catalog payload, and the rendered Mini App is reported as a
  gap in the evidence README.
* Stars never touch the Telegram Test Server or production: payment facts are
  injected through the real ``handle_successful_payment`` boundary.
"""
from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from config.settings import settings
from handlers import shop as handlers_shop
from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_vote_lifecycle as lifecycle_module
from services import shop_panel as panel
from services import shop_votes as votes
from services.shop_catalog import (
    AuthorizationSource,
    PriceState,
    ProductKey,
)
from services.shop_moderation_intake import (
    STATUS_CANCELLED,
    STATUS_CLARIFICATION,
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    STATUS_UNAVAILABLE,
    ShopModerationIntake,
)
from services.shop_moderation_intent import ReplyTarget
from services.shop_orders import (
    FinancialState,
    OrderStatus,
)
from services.shop_store import TelegramRefundAPI, reconcile_refunds_async
from services.stars_payments import LedgerKind
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    build_stack,
    latest_vote,
    moderation_target,
)
from tests.test_shop_panel import FakeCallback, FakeMessage

OWNER_ID = int(settings.ADMIN_USER_ID)
KICK_PRICE = 200
PAID_TIERS = [
    {"duration_seconds": 3600, "price_xtr": 100},
    {"duration_seconds": 21600, "price_xtr": 250},
    {"duration_seconds": 86400, "price_xtr": 500},
    {"duration_seconds": 604800, "price_xtr": 1000},
]
TARGET = DEFAULT_TARGET
BUYER = DEFAULT_BUYER

KICK_INTENT = json.dumps({
    "capability": "kick",
    "needs_clarification": False,
    "target_ref": "reply",
})
# The mini-app has no Telegram reply object: the same typed intent names the
# participant's numeric Telegram id instead.
KICK_INTENT_NUMERIC = json.dumps({
    "capability": "kick",
    "needs_clarification": False,
    "target_username": str(TARGET),
    "target_mention": str(TARGET),
})


class FrozenIntentLLM:
    """Model boundary only: returns the frozen typed moderation decision.

    The parser/intake, pricing, order, payment, vote and effect are real.
    """

    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.calls: list[list[dict]] = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        return self.payload


class RoleAccess:
    """Real access-port contract with explicit server-side viewer roles."""

    def __init__(self, roles: dict[int, dict] | None = None) -> None:
        self.roles = {int(k): dict(v) for k, v in (roles or {}).items()}

    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot, ViewerContext
        flags = dict(self.roles.get(int(user_id), {}))
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id),
                                                  **flags))


class ChatCatalogs:
    """Scoped catalog resolver for the two-chat inheritance scenario."""

    def __init__(self, catalogs: dict[int | None, object], policy) -> None:
        self._catalogs = dict(catalogs)
        self._policy = policy

    async def catalog(self, chat_id):
        return self._catalogs.get(
            int(chat_id) if chat_id is not None else None,
            self._catalogs[None])

    async def vote_policy(self, chat_id):
        return self._policy


@pytest.fixture(autouse=True)
def _clean_global_surfaces():
    panel_handler._panel_service = None
    panel_handler._sessions = panel_handler.panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    handlers_shop.setup_shop(None)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel_handler.panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    handlers_shop.setup_shop(None)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _install_policy(monkeypatch, *, poll_seconds: int = 600):
    policy = votes.VotePolicy(poll_seconds=poll_seconds, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda *a, **k: policy)
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda *a, **k: policy)
    return policy


def _catalog(*, kick_mode: str = "fixed", kick_price: int = KICK_PRICE,
             extra: dict | None = None, chat_id: int = DEFAULT_CHAT):
    values = {
        "shop.votes.poll_seconds": 600,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": PAID_TIERS,
        "shop.moderation.actions.kick.pricing_mode": kick_mode,
        "shop.moderation.actions.kick.price_xtr": kick_price,
    }
    values.update(extra or {})
    return make_catalog(values, chat_id=chat_id, overrides={},
                        migration_state="applied")


def _members(*extra: int) -> dict[int, str]:
    values = {BUYER: "member", TARGET: "member"}
    for uid in extra:
        values[int(uid)] = "member"
    return values


async def _stack(tmp_path, *, catalog=None, access=None, resolver=None,
                 members=None, member_count=9):
    return await build_stack(
        tmp_path, price=KICK_PRICE,
        member_count=member_count,
        members=members if members is not None else _members(11, 12, 13),
        catalog=catalog if catalog is not None else _catalog(),
        access_port=access, policy_resolver=resolver)


def _intake(stack, *, payload: str = KICK_INTENT, aliases=None):
    return ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=FrozenIntentLLM(payload), db=stack.db, aliases=aliases,
        now_fn=lambda: stack.clock["now"])


def _bind_intake(stack, intake):
    shop_votes_handler.setup_shop_votes(intake=intake,
                                       lifecycle=stack.lifecycle)


def _reply_target() -> ReplyTarget:
    return ReplyTarget(user_id=TARGET, username="u5005", name="U5005")


async def _describe_kick(stack, intake, *, user_id: int = BUYER,
                         chat_id: int = DEFAULT_CHAT):
    return await intake.describe(
        user_id=int(user_id), chat_id=int(chat_id),
        product_key="moderation", text="Бот, кикни @u5005",
        reply=_reply_target())


async def _confirm(stack, intake, preview, *, user_id: int = BUYER,
                   chat_id: int = DEFAULT_CHAT, fingerprint=None):
    return await intake.confirm(
        user_id=int(user_id), chat_id=int(chat_id),
        session_id=preview.session_id,
        expected_fingerprint=(fingerprint
                              if fingerprint is not None
                              else preview.preview["fingerprint"]))


def _invoice(stack, order_id: str) -> dict:
    invoices = list(stack.session.invoices)
    assert invoices, "no invoice was sent"
    return invoices[-1]


async def _pay(stack, invoice: dict, *, payer: int = BUYER,
               charge: str = "charge:law13"):
    result = await stack.service.handle_successful_payment(
        payer_user_id=int(payer), chat_id=DEFAULT_CHAT, currency="XTR",
        total_amount=int(invoice["amount"]),
        invoice_payload=str(invoice["payload"]),
        charge_id=charge, paid_at=stack.now, now=stack.now)
    assert result.enqueued is True, result.reason
    return result


async def _approve_and_execute(stack, order_id: str, *, yes=(BUYER, 11, 12),
                               no=(13,)):
    await stack.run_shop_worker()
    vote = latest_vote(stack, order_id)
    assert vote.state == votes.VOTE_OPEN
    for uid in yes:
        await stack.cast(vote.vote_id, int(uid), votes.OPTION_YES)
    for uid in no:
        await stack.cast(vote.vote_id, int(uid), votes.OPTION_NO)
    stack.advance(3601)
    await stack.run_vote_worker()
    return stack.vote_store.get(vote.vote_id)


# ═══════════════════════════════════════════════════════════════════════
# A — natural request from an ordinary member
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_a_natural_paid_kick_full_journey(tmp_path, monkeypatch):
    """Natural request → preview → invoice → payment → vote → real kick."""
    _install_policy(monkeypatch)
    stack = await _stack(tmp_path)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        preview = await _describe_kick(stack, intake)
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        # Expected values come from the scenario's own configuration, never
        # from the service result.
        assert preview.preview["price_xtr"] == KICK_PRICE
        assert preview.preview["free"] is False
        assert preview.preview["owner_privilege"] is False
        labels = [b["label"] for b in preview.preview["buttons"]]
        assert labels[0] == f"Оплатить {KICK_PRICE} ★"
        assert preview.preview["action_options"]
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.session.invoices == []
        assert stack.session.polls == {}
        assert stack.session.banned == []

        confirmed = await _confirm(stack, intake, preview)
        assert confirmed.status == STATUS_PURCHASED, (confirmed.reason,
                                                      confirmed.text)
        assert confirmed.invoice_sent is True
        assert confirmed.free_authorized is False
        order = stack.orders.store.get(confirmed.order_id)
        assert order.status is OrderStatus.AWAITING_PAYMENT
        assert order.quote.authorization_source is AuthorizationSource.STARS
        assert order.quote.list_price_xtr == KICK_PRICE
        assert order.quote.actual_price_xtr == KICK_PRICE
        invoice = _invoice(stack, order.order_id)
        assert invoice["amount"] == KICK_PRICE
        # Authorization is the payment fact: nothing executes before it.
        assert stack.vote_store.list_for_order(order.order_id) == []
        assert stack.session.polls == {}
        assert stack.session.banned == []
        assert stack.session.unbanned == []

        await _pay(stack, invoice, charge="charge:law13-a")
        paid_order = stack.orders.store.get(order.order_id)
        assert paid_order.payment is not None
        assert paid_order.payment.amount_xtr == KICK_PRICE
        entries = stack.shop_store.entries_for_order(order.order_id)
        credits = [e for e in entries
                   if e.kind is LedgerKind.PAYMENT_CREDIT]
        assert len(credits) == 1 and credits[0].amount_xtr == KICK_PRICE
        assert stack.shop_store.balance_xtr() == KICK_PRICE

        vote = await _approve_and_execute(stack, order.order_id)
        assert vote.state == votes.VOTE_EXECUTED
        assert vote.result["approved"] is True
        assert vote.result["effect_capability"] == "kick"
        assert vote.result["effect_state"] == "applied"
        # The external Telegram effect really happened.
        assert [item["user_id"] for item in stack.session.banned] == [TARGET]
        assert [item["user_id"] for item in stack.session.unbanned] == [TARGET]
        delivered = stack.shop_store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.financial_state is FinancialState.STARS_PAID
    finally:
        await stack.close()


def _markup_buttons(kwargs: dict) -> list:
    markup = kwargs.get("reply_markup")
    if markup is None:
        return []
    return [button for row in markup.inline_keyboard for button in row]


def _panel_confirm_data(edits: list[dict]) -> str:
    for kwargs in reversed(edits):
        for button in _markup_buttons(kwargs):
            data = str(button.callback_data or "")
            if data.startswith("sp:ic:"):
                return data
    raise AssertionError("the rendered moderation card has no confirm button")


# ═══════════════════════════════════════════════════════════════════════
# B — the same kick through the /shop panel
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_b_paid_kick_through_shop_panel(tmp_path, monkeypatch):
    """Product page → tariff → participant reply → confirm → invoice → kick."""
    _install_policy(monkeypatch)
    stack = await _stack(tmp_path)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    edits: list[dict] = []
    original_edit = stack.bot.edit_message_text

    async def _record_edit(*args, **kwargs):
        edits.append(dict(kwargs))
        return await original_edit(*args, **kwargs)

    stack.bot.edit_message_text = _record_edit
    from tests.test_shop_acceptance_virtual_e2e import _last_edit, _last_sent
    try:
        # Real user entry: /shop → Модерация.  The shop window is personal
        # (ephemeral in the group), so the simulator is the independent view.
        shop_message = FakeMessage("/shop", user_id=BUYER, bot=stack.bot)
        await panel_handler.shop_panel_command(shop_message)
        shop_kwargs = _last_sent(stack, BUYER)
        shop_text = str(shop_kwargs.get("text") or "")
        assert "Магазин" in shop_text
        moderation_button = next(
            button for button in _markup_buttons(shop_kwargs)
            if str(button.callback_data or "") == "sp:p:moderation")
        assert "Модерация" in moderation_button.text
        product = FakeCallback(moderation_button.callback_data, bot=stack.bot)
        await panel_handler.shop_panel_callback(product)
        product_shown = _last_edit(stack, BUYER)
        product_text = str(product_shown.get("text") or "")
        assert "Модерация" in product_text
        assert "Предложи замутить, кикнуть или забанить участника" in product_text
        assert "Тарифы:" in product_text
        assert "★" in product_text
        start_buttons = [
            button for button in _markup_buttons(product_shown)
            if button.text == "Предложить модерацию"
            and str(button.callback_data or "").startswith(
                "sp:start:moderation:")]
        assert len(start_buttons) == 1, "no single moderation CTA"

        start = FakeCallback(start_buttons[0].callback_data, bot=stack.bot)
        await panel_handler.shop_panel_callback(start)
        session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert session is not None
        assert session.stage == "awaiting_description"
        assert stack.session.invoices == []

        # The panel asked for the participant; replying to their message is
        # the real user answer, not a second parallel order.
        target_message = FakeMessage("сообщение", user_id=TARGET,
                                     message_id=3001)
        target_message.from_user = SimpleNamespace(
            id=TARGET, username="u5005", first_name="U5005",
            last_name="", is_bot=False)
        description = FakeMessage(
            "кикни", user_id=BUYER, message_id=3002, bot=stack.bot,
            reply_to_message=target_message)
        await panel_handler.shop_panel_pending_input(description)

        session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert session.stage == "intake_preview"
        stored = stack.vote_store.session(session.intake_session_id)
        assert stored is not None
        assert stored.preview["price_xtr"] == KICK_PRICE
        confirm_label = [b["label"] for b in stored.preview["buttons"]][0]
        assert confirm_label == f"Оплатить {KICK_PRICE} ★"
        confirm_shown = _last_edit(stack, BUYER)
        confirm_data = _panel_confirm_data(
            list(stack.session.edited_messages) + edits)
        confirm_button = next(
            button for button in _markup_buttons(confirm_shown)
            if str(button.callback_data or "") == confirm_data)
        assert confirm_button.text == f"Оплатить {KICK_PRICE} ★"

        confirm = FakeCallback(confirm_data, bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        orders = stack.orders.store.list_by_user(BUYER)
        assert len(orders) == 1
        order = orders[0]
        assert order.status is OrderStatus.AWAITING_PAYMENT
        assert order.quote.authorization_source is AuthorizationSource.STARS
        assert order.quote.actual_price_xtr == KICK_PRICE
        invoice = _invoice(stack, order.order_id)
        assert invoice["amount"] == KICK_PRICE
        assert stack.session.polls == {}
        assert stack.session.banned == []

        await _pay(stack, invoice, charge="charge:law13-b")
        vote = await _approve_and_execute(stack, order.order_id)
        assert vote.state == votes.VOTE_EXECUTED
        assert vote.result["effect_capability"] == "kick"
        assert [item["user_id"] for item in stack.session.banned] == [TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        await stack.close()


def _web_request():
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(cache=None)))


# ═══════════════════════════════════════════════════════════════════════
# C — the same commercial contract through the catalog / Mini App API
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_c_mini_app_api_matches_the_same_kick_checkout(
        tmp_path, monkeypatch):
    """Catalog payload → semantic describe/confirm → invoice → kick.

    The rendered Mini App UI (real buttons in a browser) is a separate live
    check (Law 11 Q); this test executes the real FastAPI endpoint functions
    and the same server services.  The evidence README records that gap.
    """
    from web.api import shop as web_shop
    from web.api import shop_votes as web_votes

    _install_policy(monkeypatch)
    stack = await _stack(tmp_path)
    intake = _intake(stack, payload=KICK_INTENT_NUMERIC)
    _bind_intake(stack, intake)
    handlers_shop.setup_shop(stack.service)
    try:
        user = SimpleNamespace(id=BUYER)
        request = _web_request()

        # 1. The storefront payload is the server price, not a client value.
        payload = await web_shop._catalog_payload(
            request, user, DEFAULT_CHAT)
        moderation = next(
            item for item in payload["products"]
            if item["key"] == "moderation")
        assert moderation["requires_action"] is True
        one_shot = {row["key"]: row
                    for row in moderation["moderation"]["one_shot_actions"]}
        assert one_shot["kick"]["price_xtr"] == KICK_PRICE
        assert payload["checkout"]["state"] == "open"

        # 2. The manual moderation checkout is gone: the semantic endpoint is
        # the only entry, and it creates nothing by itself.
        manual = await web_shop.shop_checkout(
            request,
            web_shop.CheckoutRequest(product_key="moderation"),
            user, str(DEFAULT_CHAT))
        assert manual["status"] == "semantic_intake_required"
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.session.invoices == []

        described = await web_votes.shop_describe(
            request,
            web_votes.DescribeBody(product_key="moderation",
                                   text="кикни 5005"),
            user, str(DEFAULT_CHAT))
        assert described["status"] == STATUS_PREVIEW, described
        assert described["preview"]["price_xtr"] == KICK_PRICE
        assert described["preview"]["free"] is False
        assert described["invoice_sent"] is False
        assert stack.orders.store.list_by_user(BUYER) == []

        confirmed = await web_votes.shop_confirm(
            web_votes.ConfirmBody(
                session_id=described["session_id"],
                fingerprint=described["preview"]["fingerprint"]),
            user, str(DEFAULT_CHAT))
        assert confirmed["status"] == STATUS_PURCHASED, confirmed
        assert confirmed["invoice_sent"] is True
        assert confirmed["free_authorized"] is False
        order = stack.orders.store.list_by_user(BUYER)[0]
        assert order.status is OrderStatus.AWAITING_PAYMENT
        assert order.quote.authorization_source is AuthorizationSource.STARS
        invoice = _invoice(stack, order.order_id)
        assert invoice["amount"] == KICK_PRICE
        assert stack.session.polls == {}
        assert stack.session.banned == []

        await _pay(stack, invoice, charge="charge:law13-c")
        vote = await _approve_and_execute(stack, order.order_id)
        assert vote.state == votes.VOTE_EXECUTED
        assert [item["user_id"] for item in stack.session.banned] == [TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        await stack.close()


# ═══════════════════════════════════════════════════════════════════════
# D — verified owner: payment waived, execution/vote/checks kept
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_d_owner_bypass_waives_payment_not_vote_or_checks(
        tmp_path, monkeypatch):
    _install_policy(monkeypatch)
    access = RoleAccess({OWNER_ID: {
        "is_global_admin": True, "global_admin_acl": True}})
    stack = await _stack(
        tmp_path, access=access,
        members={OWNER_ID: "member", TARGET: "member", 11: "member",
                 12: "member", 13: "member"})
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        preview = await _describe_kick(stack, intake, user_id=OWNER_ID)
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["owner_privilege"] is True
        assert preview.preview["free"] is True
        assert preview.preview["price_xtr"] == 0
        assert preview.preview["effective_price_xtr"] == KICK_PRICE
        labels = [b["label"] for b in preview.preview["buttons"]]
        assert labels[0] == "Начать голосование"

        confirmed = await _confirm(stack, intake, preview, user_id=OWNER_ID)
        assert confirmed.status == STATUS_PURCHASED, (confirmed.reason,
                                                      confirmed.text)
        assert confirmed.free_authorized is True
        assert confirmed.invoice_sent is False
        assert stack.session.invoices == []
        order = stack.orders.store.get(confirmed.order_id)
        assert order.payment is None
        assert order.quote.authorization_source is AuthorizationSource.ADMIN_BYPASS
        assert order.quote.list_price_xtr == KICK_PRICE
        assert order.quote.actual_price_xtr == 0
        assert order.financial_state is FinancialState.ADMIN_BYPASS
        assert stack.shop_store.entries_for_order(order.order_id) == []
        assert stack.shop_store.balance_xtr() == 0

        # A free run still needs the collective vote and the same effect.
        vote = await _approve_and_execute(stack, order.order_id)
        assert vote.state == votes.VOTE_EXECUTED
        assert vote.result["approved"] is True
        assert [item["user_id"] for item in stack.session.banned] == [TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED

        # A second owner preview does not survive a revoked execution fact:
        # the confirm boundary re-reads the participant and refuses.
        second = await _describe_kick(stack, intake, user_id=OWNER_ID)
        assert second.status == STATUS_PREVIEW, second.text
        stack.session.members[TARGET] = "left"
        refused = await _confirm(stack, intake, second, user_id=OWNER_ID)
        assert refused.status == STATUS_CLARIFICATION, refused.text
        assert len(stack.orders.store.list_by_user(OWNER_ID)) == 1
        assert len(stack.session.invoices) == 0
    finally:
        await stack.close()


# ═══════════════════════════════════════════════════════════════════════
# E — an ordinary Telegram chat admin has no owner bypass
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_e_chat_admin_pays_the_same_contract(tmp_path, monkeypatch):
    _install_policy(monkeypatch)
    access = RoleAccess({BUYER: {"is_chat_admin": True}})
    stack = await _stack(tmp_path, access=access)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        preview = await _describe_kick(stack, intake)
        assert preview.status == STATUS_PREVIEW, preview.text
        assert preview.preview["owner_privilege"] is False
        assert preview.preview["price_xtr"] == KICK_PRICE
        assert [b["label"] for b in preview.preview["buttons"]][0] == \
            f"Оплатить {KICK_PRICE} ★"

        confirmed = await _confirm(stack, intake, preview)
        assert confirmed.status == STATUS_PURCHASED, confirmed.text
        assert confirmed.invoice_sent is True
        assert confirmed.free_authorized is False
        order = stack.orders.store.get(confirmed.order_id)
        assert order.quote.authorization_source is AuthorizationSource.STARS
        assert _invoice(stack, order.order_id)["amount"] == KICK_PRICE

        await _pay(stack, _invoice(stack, order.order_id),
                   charge="charge:law13-e")
        await _approve_and_execute(stack, order.order_id)
        assert [item["user_id"] for item in stack.session.banned] == [TARGET]
    finally:
        await stack.close()


# ═══════════════════════════════════════════════════════════════════════
# F — intentionally free 0/NULL regimes
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_f_intentionally_free_kick_still_requires_the_vote(
        tmp_path, monkeypatch):
    _install_policy(monkeypatch)
    catalog = _catalog(kick_mode="free", kick_price=0)
    stack = await _stack(tmp_path, catalog=catalog)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        preview = await _describe_kick(stack, intake)
        assert preview.status == STATUS_PREVIEW, preview.text
        assert preview.preview["free"] is True
        assert preview.preview["price_xtr"] == 0
        assert "Бесплатно. Решает голосование." in preview.text
        assert [b["label"] for b in preview.preview["buttons"]][0] == \
            "Начать голосование"

        confirmed = await _confirm(stack, intake, preview)
        assert confirmed.status == STATUS_PURCHASED, confirmed.text
        assert confirmed.free_authorized is True
        assert confirmed.invoice_sent is False
        assert stack.session.invoices == []
        order = stack.orders.store.get(confirmed.order_id)
        assert order.quote.authorization_source is \
            AuthorizationSource.ZERO_PRICE
        assert order.quote.actual_price_xtr == 0
        # Free does not waive the collective vote or the external effect.
        assert stack.vote_store.list_for_order(order.order_id) == []
        assert stack.session.banned == []
        vote = await _approve_and_execute(stack, order.order_id)
        assert vote.state == votes.VOTE_EXECUTED
        assert [item["user_id"] for item in stack.session.banned] == [TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        await stack.close()


def test_f_legacy_product_free_and_fixed_zero_are_real_free_regimes():
    # An explicit one-shot value is a real price.  Product ``fixed`` 0 is the
    # migrated explicit-free regime; a legacy explicit fixed value without the
    # migration marker is the old product price (still preserved).
    fixed = make_catalog({
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 0,
    }, migration_state="applied")
    kick = fixed.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0

    legacy_paid = make_catalog({
        "shop.products.moderation.price_xtr": 75,
    })
    kick = legacy_paid.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 75

    # A legacy no-setting product still reads as the old free product, and a
    # known enabled one-shot action without its own price is free (0 Stars)
    # after the 2026-12-24 owner correction.
    legacy = make_catalog({}, migration_state="applied")
    assert legacy.effective(ProductKey.MODERATION).price_xtr == 0
    kick = legacy.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0
    assert kick.pricing_issue is None


# ═══════════════════════════════════════════════════════════════════════
# G — a price change before final confirmation is a new agreement
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_g_price_change_before_confirm_needs_a_fresh_agreement(
        tmp_path, monkeypatch):
    _install_policy(monkeypatch)
    stack = await _stack(tmp_path)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        preview = await _describe_kick(stack, intake)
        assert preview.status == STATUS_PREVIEW, preview.text
        assert preview.preview["price_xtr"] == KICK_PRICE

        # The real scoped catalog changes between card and confirmation.
        changed = _catalog(kick_price=250)
        stack.service.catalog = changed
        stack.orders.catalog = changed
        refused = await _confirm(stack, intake, preview)
        assert refused.status == STATUS_UNAVAILABLE, refused.text
        assert refused.reason == "price_changed"
        assert "цена изменилась" in refused.text.lower()
        assert "звёзды не списаны" not in refused.text.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.session.invoices == []

        # The server re-presents the actual current offer for a new confirm.
        refreshed = await intake.refresh_preview(
            user_id=BUYER, chat_id=DEFAULT_CHAT,
            session_id=preview.session_id)
        assert refreshed.status == STATUS_PREVIEW, refreshed.text
        assert refreshed.preview["price_xtr"] == 250
        assert refreshed.preview["fingerprint"] != \
            preview.preview["fingerprint"]

        agreed = await _confirm(
            stack, intake, refreshed,
            fingerprint=refreshed.preview["fingerprint"])
        assert agreed.status == STATUS_PURCHASED, agreed.text
        order = stack.orders.store.get(agreed.order_id)
        assert order.quote.list_price_xtr == 250
        assert order.quote.actual_price_xtr == 250
        assert _invoice(stack, order.order_id)["amount"] == 250

        await _pay(stack, _invoice(stack, order.order_id),
                   charge="charge:law13-g")
        await _approve_and_execute(stack, order.order_id)
        assert [item["user_id"] for item in stack.session.banned] == [TARGET]
    finally:
        await stack.close()


# ═══════════════════════════════════════════════════════════════════════
# H — inheritance/override/disable across two chats; missing price defaults free
# ═══════════════════════════════════════════════════════════════════════
CHAT_B = -1001234567890
CHAT_C = -1009876543210
CHAT_D = -1005550001111


@pytest.mark.asyncio
async def test_h_inheritance_override_disable_and_missing_price(
        tmp_path, monkeypatch):
    policy = _install_policy(monkeypatch)
    global_catalog = _catalog(kick_price=KICK_PRICE, chat_id=None)
    inherited = _catalog(kick_price=KICK_PRICE, chat_id=DEFAULT_CHAT)
    overridden = _catalog(kick_price=50, chat_id=CHAT_B)
    disabled = _catalog(
        kick_mode="disabled", kick_price=0, chat_id=CHAT_C,
        extra={"shop.moderation.actions.kick.enabled": False})
    missing = make_catalog({
        "shop.votes.poll_seconds": 600,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": PAID_TIERS,
    }, chat_id=CHAT_D, overrides={}, migration_state="applied")
    resolver = ChatCatalogs({
        None: global_catalog,
        DEFAULT_CHAT: inherited,
        CHAT_B: overridden,
        CHAT_C: disabled,
        CHAT_D: missing,
    }, policy)
    stack = await _stack(tmp_path, catalog=global_catalog, resolver=resolver)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        # Chat A inherits the global rule: 200.
        preview_a = await _describe_kick(stack, intake, chat_id=DEFAULT_CHAT)
        assert preview_a.status == STATUS_PREVIEW, preview_a.text
        assert preview_a.preview["price_xtr"] == KICK_PRICE
        confirmed_a = await _confirm(stack, intake, preview_a,
                                     chat_id=DEFAULT_CHAT)
        assert confirmed_a.status == STATUS_PURCHASED, confirmed_a.text
        invoice_a = _invoice(stack, confirmed_a.order_id)
        assert invoice_a["amount"] == KICK_PRICE

        # Chat B has its own override: 50, and chat A stays 200.
        preview_b = await _describe_kick(stack, intake, chat_id=CHAT_B)
        assert preview_b.status == STATUS_PREVIEW, preview_b.text
        assert preview_b.preview["price_xtr"] == 50
        confirmed_b = await _confirm(stack, intake, preview_b,
                                     chat_id=CHAT_B)
        assert confirmed_b.status == STATUS_PURCHASED, confirmed_b.text
        invoice_b = _invoice(stack, confirmed_b.order_id)
        assert invoice_b["amount"] == 50
        assert [inv["amount"] for inv in stack.session.invoices] == [200, 50]
        order_a = stack.orders.store.get(confirmed_a.order_id)
        assert order_a.quote.list_price_xtr == KICK_PRICE

        # Chat C disabled the action: no session/order/invoice.
        before = len(stack.session.invoices)
        preview_c = await _describe_kick(stack, intake, chat_id=CHAT_C)
        assert preview_c.status == STATUS_UNAVAILABLE, preview_c.text
        assert preview_c.reason == "product_disabled"
        assert len(stack.session.invoices) == before

        # Chat D has no one-shot price: a known enabled action is free (0),
        # confirmed without invoice or charge.
        preview_d = await _describe_kick(stack, intake, chat_id=CHAT_D)
        assert preview_d.status == STATUS_PREVIEW, preview_d.text
        assert preview_d.preview["price_xtr"] == 0
        assert preview_d.preview["free"] is True
        confirmed_d = await _confirm(stack, intake, preview_d, chat_id=CHAT_D)
        assert confirmed_d.status == STATUS_PURCHASED, confirmed_d.text
        assert confirmed_d.free_authorized is True
        assert confirmed_d.invoice_sent is False
        assert len(stack.session.invoices) == before
    finally:
        await stack.close()


# ═══════════════════════════════════════════════════════════════════════
# I — a nested paid moderation action cannot ride a composite free task
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_i_composite_task_cannot_embed_a_paid_moderation_action(
        monkeypatch):
    from services import direct_l1 as l1
    from services import free_tasks
    from services import managed_directives as md

    announced = ("get_recent_history", "generate_image", "moderate_message",
                 "kick_member")

    async def _active_tools(chat_id):
        return announced

    monkeypatch.setattr(free_tasks, "_active_tool_names_async",
                        _active_tools)
    task = l1.FreeTask(
        needed=True, kind=l1.FREE_TASK_COMPOSITE, text="",
        parts=("Готово",),
        goal="сведи обсуждение и кикни нарушителя",
        capabilities=("chat_history", "image_generation", "moderation",
                      "kick_member"))
    plan = l1.L1Plan(
        action="reply", source="llm", request_kind="ordinary",
        free_task=task,
        capabilities_needed=("chat_history", "image_generation",
                             "moderation", "kick_member"))
    steps = await free_tasks.build_steps(task, plan, chat_id=DEFAULT_CHAT)
    tools = []
    for step in steps:
        tools.extend(step.get("tools") or ())
        assert step.get("action") in ("deliver", "loop")
    # The free part still runs; the protected/paid tool is not embedded.
    assert "get_recent_history" in tools
    assert "generate_image" not in tools
    assert "moderate_message" not in tools
    assert "kick_member" not in tools
    # The shared free/paid classifier is the one used by the executor.
    assert md.is_free_loop_tool("get_recent_history") is True
    assert md.is_free_loop_tool("moderate_message") is False
    assert md.is_free_loop_tool("kick_member") is False


# ═══════════════════════════════════════════════════════════════════════
# J — closing/refusing/expiring an invoice never executes
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_j_closed_refused_and_expired_invoices_do_not_execute(
        tmp_path, monkeypatch):
    _install_policy(monkeypatch)
    stack = await _stack(tmp_path)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        # 1. Cancel the semantic preview before any order exists.
        preview = await _describe_kick(stack, intake)
        assert preview.status == STATUS_PREVIEW
        cancelled = await intake.cancel(
            user_id=BUYER, chat_id=DEFAULT_CHAT,
            session_id=preview.session_id)
        assert cancelled.status == STATUS_CANCELLED
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.session.invoices == []

        # 2. Close the invoice order explicitly.
        first = await _describe_kick(stack, intake)
        first_confirmed = await _confirm(stack, intake, first)
        order_a = stack.orders.store.get(first_confirmed.order_id)
        stack.orders.cancel(
            order_a.order_id, expected_version=order_a.version,
            idempotency_key="law13-j-close", reason="buyer_closed",
            now=stack.now)
        assert stack.orders.store.get(order_a.order_id).status \
            is OrderStatus.CANCELLED

        # 3. Refuse the pre-checkout (wrong amount): Telegram is told no and
        # nothing is activated or executed.
        second = await _describe_kick(stack, intake)
        second_confirmed = await _confirm(stack, intake, second)
        order_b = stack.orders.store.get(second_confirmed.order_id)
        invoice_b = _invoice(stack, order_b.order_id)
        refused = await stack.service.handle_pre_checkout(
            query_id="query:law13-j", payer_user_id=BUYER, currency="XTR",
            total_amount=int(invoice_b["amount"]) + 1,
            invoice_payload=str(invoice_b["payload"]), now=stack.now)
        assert refused.approved is False
        assert stack.orders.store.get(order_b.order_id).status \
            is OrderStatus.AWAITING_PAYMENT

        # 4. Let the reservation expire: no invoice can execute afterwards.
        third = await _describe_kick(stack, intake)
        third_confirmed = await _confirm(stack, intake, third)
        order_c = stack.orders.store.get(third_confirmed.order_id)
        expired = stack.orders.expire_if_due(
            order_c.order_id, now=stack.now + timedelta(minutes=16))
        assert expired.status is OrderStatus.CANCELLED

        for order_id in (order_a.order_id, order_b.order_id,
                         order_c.order_id):
            assert stack.vote_store.list_for_order(order_id) == []
        assert stack.session.polls == {}
        assert stack.session.banned == []
        assert stack.session.unbanned == []
        assert stack.shop_store.balance_xtr() == 0
        await stack.run_shop_worker()
        assert stack.session.polls == {}
        assert stack.session.banned == []
    finally:
        await stack.close()


# ═══════════════════════════════════════════════════════════════════════
# K — rejection / execution error produces a real compensation, not a
#     partial success
# ═══════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_k_vote_rejection_refunds_and_reports_no_action(
        tmp_path, monkeypatch):
    _install_policy(monkeypatch)
    stack = await _stack(tmp_path)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        preview = await _describe_kick(stack, intake)
        confirmed = await _confirm(stack, intake, preview)
        order = stack.orders.store.get(confirmed.order_id)
        invoice = _invoice(stack, order.order_id)
        await _pay(stack, invoice, charge="charge:law13-k-reject")
        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        assert vote.state == votes.VOTE_OPEN
        # Rejection: more "Против" than "За" with the same single rule.
        for uid in (BUYER, 11, 12):
            await stack.cast(vote.vote_id, uid, votes.OPTION_NO)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stack.advance(3601)
        await stack.run_vote_worker()

        rejected = stack.vote_store.get(vote.vote_id)
        assert rejected.state == votes.VOTE_REJECTED
        assert rejected.result["approved"] is False
        assert stack.session.banned == []
        assert stack.session.unbanned == []
        assert [item["user_id"] for item in stack.session.banned] == []
        pending = stack.orders.store.get(order.order_id)
        assert pending.financial_state is FinancialState.REFUND_PENDING
        entries = stack.shop_store.entries_for_order(order.order_id)
        adjustment = [e for e in entries
                      if e.kind is LedgerKind.ADJUSTMENT]
        assert adjustment and adjustment[0].requires_refund is True
        assert adjustment[0].amount_xtr == KICK_PRICE
        # The user sees the actual outcome, not a partial success.
        assert any("Действие не выполнено" in str(m.get("text") or "")
                   for m in stack.session.messages)

        # The outbox is processed through the real Telegram refund port; the
        # simulated Bot API records the actual refund call.
        await reconcile_refunds_async(
            stack.shop_store, stack.orders,
            TelegramRefundAPI(stack.bot, stack.shop_store), now=stack.now)
        assert stack.session.refunds == [
            {"user_id": BUYER, "charge_id": "charge:law13-k-reject"}]
        refunded = stack.orders.store.get(order.order_id)
        assert refunded.status is OrderStatus.REFUNDED
        assert stack.shop_store.confirmed_refund_for(
            "charge:law13-k-reject") is not None
        assert stack.shop_store.outbox_entries() == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_k_execution_error_after_approval_refunds_and_never_claims_applied(
        tmp_path, monkeypatch):
    """The target becomes unavailable after the winning vote.

    The service was not delivered for a known reason, so the financial policy
    is a full refund, not a partial success.
    """
    _install_policy(monkeypatch)
    stack = await _stack(tmp_path)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        preview = await _describe_kick(stack, intake)
        confirmed = await _confirm(stack, intake, preview)
        order = stack.orders.store.get(confirmed.order_id)
        invoice = _invoice(stack, order.order_id)
        await _pay(stack, invoice, charge="charge:law13-k-error")
        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        assert vote.state == votes.VOTE_OPEN
        # The participant leaves between the winning vote and execution.
        stack.session.members[TARGET] = "left"
        for uid in (BUYER, 11, 12):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        stack.advance(3601)
        await stack.run_vote_worker()

        failed = stack.vote_store.get(vote.vote_id)
        assert failed.state == votes.VOTE_FAILED
        assert failed.result.get("effect_state") not in ("applied",)
        assert stack.session.banned == []
        pending = stack.orders.store.get(order.order_id)
        assert pending.financial_state is FinancialState.REFUND_PENDING
        entries = stack.shop_store.entries_for_order(order.order_id)
        assert any(e.kind is LedgerKind.ADJUSTMENT and e.requires_refund
                   for e in entries)

        await reconcile_refunds_async(
            stack.shop_store, stack.orders,
            TelegramRefundAPI(stack.bot, stack.shop_store), now=stack.now)
        assert stack.session.refunds == [
            {"user_id": BUYER, "charge_id": "charge:law13-k-error"}]
        refunded = stack.orders.store.get(order.order_id)
        assert refunded.status is OrderStatus.REFUNDED
        assert stack.session.banned == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_k_telegram_failure_is_manual_compensation_not_partial_success(
        tmp_path, monkeypatch):
    """An unknown external Telegram outcome goes to the refund-attention lane.

    The product must not claim the effect was applied and must not auto-send a
    second refund for a possibly delivered action; the existing financial
    policy hands it to manual review.  This is recorded as the actual policy
    in the evidence README (no automatic refund for an unproven effect).
    """
    _install_policy(monkeypatch)
    stack = await _stack(tmp_path)
    intake = _intake(stack)
    _bind_intake(stack, intake)
    try:
        preview = await _describe_kick(stack, intake)
        confirmed = await _confirm(stack, intake, preview)
        order = stack.orders.store.get(confirmed.order_id)
        invoice = _invoice(stack, order.order_id)
        await _pay(stack, invoice, charge="charge:law13-k-attention")
        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        assert vote.state == votes.VOTE_OPEN
        stack.session.ban_raises = True
        for uid in (BUYER, 11, 12):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        stack.advance(3601)
        await stack.run_vote_worker()

        settled = stack.vote_store.get(vote.vote_id)
        assert settled.state in (votes.VOTE_FAILED, votes.VOTE_EXECUTING)
        assert settled.result.get("effect_state") not in ("applied",)
        assert stack.session.banned == []
        pending = stack.orders.store.get(order.order_id)
        # An unproven external outcome is deliberately not auto-refunded: the
        # existing policy parks it in the refund-attention/manual-review lane
        # so a possibly applied kick cannot become a free service or a double
        # refund.  This is the actual compensation policy, recorded as a
        # limitation in the evidence README.
        assert pending.financial_state is FinancialState.REFUND_ATTENTION
        assert pending.status in (OrderStatus.EXECUTING, OrderStatus.FAILED)
        # A manual-review state is not a confirmed refund, not delivered and
        # not a partial success.
        assert pending.status is not OrderStatus.REFUNDED
        assert pending.refund is None or pending.refund.status != "confirmed"
    finally:
        await stack.close()
