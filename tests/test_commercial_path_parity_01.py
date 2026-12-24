"""COMMERCIAL-PATH-PARITY-01 — one commercial contract for every entry point.

Owner directive 2026-12-10 §§2–8.  The 2026-12-09 incident: an ordinary member
asked for a kick, the card said "Стоимость: Бесплатно" *and* "Подтвердить и
оплатить", and the bot answered "Бесплатный запуск подтверждён".  Production
data showed the reason: the 2026-12-05 pricing migration had snapshotted the
old zero-priced *duration* grid into an explicit ``chat_action free`` kick.

These tests pin the corrected contract:

* a duration tariff is never the price of a one-shot action (``_legacy_price``
  and the migration snapshot);
* a missing/lost one-shot price is ``action_price_missing``, never free;
* an inherited zero (inactive base or global free) is not a one-shot price;
* real free regimes (DEFAULT_FREE/NULL, FIXED 0, action free) still work;
* the owner privilege waives payment only, a chat-admin title is not it;
* the chat API keeps a ``global_action`` value as inheritance;
* the intake passes the confirmed price/holder to the final checkout boundary,
  and a mismatch is refused before any order/invoice.
"""
from __future__ import annotations

import json
import pytest

from services import shop_votes as votes
from services.shop_catalog import (
    AuthorizationSource,
    OfferContext,
    PriceState,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_orders import OrderStatus
from services.shop_moderation_intake import (
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    STATUS_UNAVAILABLE,
    ShopModerationIntake,
)
from services.shop_moderation_intent import ReplyTarget
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    DEFAULT_TARGET,
    build_stack,
    latest_vote,
    moderation_target,
)

CHAT = -1002661910336  # the real incident chat (main chat)
PAID_TIERS = [
    {"duration_seconds": 3600, "price_xtr": 100},
    {"duration_seconds": 21600, "price_xtr": 250},
    {"duration_seconds": 86400, "price_xtr": 500},
    {"duration_seconds": 604800, "price_xtr": 1000},
]
KICK_PRICE = 200


def _kick_context(*, viewer: ViewerContext | None = None, **overrides
                  ) -> OfferContext:
    values = dict(
        chat_id=CHAT,
        viewer=viewer or ViewerContext(user_id=7001),
        target={"capability": "kick", "target_user_id": 5005,
                "target_username": "u5005"},
    )
    values.update(overrides)
    return OfferContext(**values)


def _paid_chat_catalog(*, global_values=None, extra_overrides=None,
                       migration_state="applied",
                       chat_id: int = CHAT) -> ShopCatalog:
    settings = {
        "shop.votes.poll_seconds": 600,
        "shop.products.moderation.pricing_mode": "free",
        "shop.products.moderation.price_xtr": 0,
        # Production shape after the 2026-12-05 migration: the global product
        # is free, the main chat has paid duration tariffs.
        **(global_values or {}),
    }
    overrides = {
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": PAID_TIERS,
        **(extra_overrides or {}),
    }
    return make_catalog(settings, chat_id=chat_id, overrides=overrides,
                        migration_state=migration_state)


# ── incident root cause: legacy/migration pricing ───────────────────────
def test_legacy_duration_grid_never_prices_a_one_shot_kick():
    # Exact incident shape before the migration: a zero-priced duration grid
    # plus an inactive base price. The old code priced ``kick`` from the
    # default user-mute tier, i.e. 0 => free.
    catalog = make_catalog({
        "shop.products.moderation.price_xtr": 1000,
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 0},
            {"duration_seconds": 86400, "price_xtr": 0},
        ],
    })
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.INVALID
    assert kick.pricing_issue == "action_price_missing"
    assert kick.price_xtr is None
    # The duration action still uses its real tariff.
    assert catalog.price_for_duration(
        ProductKey.MODERATION, 3600, action_key="mute") == 0
    offer = catalog.evaluate(ProductKey.MODERATION, _kick_context())
    assert offer.can_purchase is False
    assert UnavailableReason.ACTION_PRICE_MISSING in offer.reasons
    assert offer.price_xtr is None


def test_legacy_missing_one_shot_price_is_invalid_not_free():
    # Product-level NULL is the agreed legacy free regime for the product...
    catalog = make_catalog({})
    assert catalog.effective(ProductKey.MODERATION).price_xtr == 0
    # ...but a lost one-shot price is missing commercial data, not free.
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.INVALID
    assert kick.pricing_issue == "action_price_missing"


def test_legacy_explicit_fixed_price_is_still_used():
    # A legacy product with an explicit fixed price and no duration grid is a
    # real one-shot configuration; the fix must not disable it.
    catalog = make_catalog({"shop.products.moderation.price_xtr": 75})
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 75


def test_migration_never_snapshots_a_tier_into_a_free_kick():
    from services.shop_config_migrations import (
        TARGET_CHAT_ID,
        compute_source_fingerprint,
        plan_shop_pricing_migration,
    )

    global_values = {
        "shop.products.moderation.price_xtr": 1000,
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 0},
            {"duration_seconds": 86400, "price_xtr": 0},
        ],
    }
    plan = plan_shop_pricing_migration(
        global_values=global_values, chat_roots={},
        expected_fingerprint=compute_source_fingerprint(global_values),
        test_chat_id=-1005778012842)
    patch = plan.chat_patch[TARGET_CHAT_ID]
    assert "shop.moderation.actions.kick.pricing_mode" not in patch
    assert "shop.moderation.actions.kick.price_xtr" not in patch
    assert "kick" in plan.report["products"]["moderation"][
        "requires_configuration"]
    assert "delete_message" in plan.report["products"]["moderation"][
        "requires_configuration"]


# ── paid kick must not take a price from the duration grid ──────────────
def test_paid_chat_missing_kick_price_defaults_free_not_from_grid():
    catalog = _paid_chat_catalog()
    # A missing one-shot price is 0 Stars for a known enabled action, never
    # derived from the duration grid.
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0
    assert kick.pricing_source.value != "chat_action"
    # The real duration tariff of the chat is unaffected.
    assert catalog.price_for_duration(
        ProductKey.MODERATION, 3600, action_key="mute") == 100
    offer = catalog.evaluate(ProductKey.MODERATION, _kick_context())
    assert offer.can_purchase is True
    assert offer.price_xtr == 0
    assert offer.authorization_options == (AuthorizationSource.ZERO_PRICE,)


def test_inactive_chat_base_zero_does_not_substitute_for_action_price():
    catalog = _paid_chat_catalog(extra_overrides={
        "shop.products.moderation.price_xtr": 0,
    })
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    # The product base zero is not an action price; the missing action price
    # defaults to 0 Stars without becoming an explicit action value.
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0
    assert kick.pricing_source.value != "chat_action"


def test_explicit_paid_action_price_is_charged():
    catalog = _paid_chat_catalog(extra_overrides={
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": KICK_PRICE,
    })
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == KICK_PRICE
    assert kick.pricing_source.value == "chat_action"
    offer = catalog.evaluate(ProductKey.MODERATION, _kick_context())
    assert offer.can_purchase is True
    assert offer.price_xtr == KICK_PRICE
    assert offer.authorization_options == (AuthorizationSource.STARS,)


# ── real free regimes keep working ──────────────────────────────────────
def test_default_free_and_explicit_zero_still_work():
    # Migration applied with nothing configured: a known enabled action with
    # no applicable price is free (0 Stars), not an error/blocked offer.
    null_catalog = make_catalog({}, migration_state="applied")
    kick = null_catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0
    assert kick.pricing_issue is None
    offer = null_catalog.evaluate(ProductKey.MODERATION, _kick_context())
    assert offer.can_purchase is True
    assert offer.price_kind == "free"
    # Explicit product FIXED 0 = free.
    fixed_zero = make_catalog({
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 0,
    }, migration_state="applied")
    kick = fixed_zero.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0
    # Explicit action-level free/0 = free (intentional one-shot setting).
    for value in ("free", "fixed"):
        catalog = _paid_chat_catalog(extra_overrides={
            "shop.moderation.actions.kick.pricing_mode": value,
            "shop.moderation.actions.kick.price_xtr": 0,
        })
        kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
        assert kick.price_state is PriceState.CONFIGURED
        assert kick.price_xtr == 0
        assert kick.pricing_source.value == "chat_action"
        offer = catalog.evaluate(ProductKey.MODERATION, _kick_context())
        assert offer.price_kind == "free"
        assert offer.authorization_options == (AuthorizationSource.ZERO_PRICE,)


# ── privileges ──────────────────────────────────────────────────────────
def test_owner_bypass_waives_payment_but_not_execution_checks():
    catalog = _paid_chat_catalog(extra_overrides={
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": KICK_PRICE,
    })
    owner = ViewerContext(user_id=468142125, is_global_admin=True,
                          global_admin_acl=True)
    offer = catalog.evaluate(ProductKey.MODERATION,
                             _kick_context(viewer=owner))
    assert offer.can_execute is True
    assert offer.price_kind == "paid"  # public list price stays truthful
    assert offer.authorization_options == (AuthorizationSource.ADMIN_BYPASS,)
    quote = catalog.build_quote(
        ProductKey.MODERATION,
        _kick_context(viewer=owner), buyer_user_id=owner.user_id)
    assert quote.list_price_xtr == KICK_PRICE
    assert quote.authorization_source is AuthorizationSource.ADMIN_BYPASS
    assert quote.actual_price_xtr == 0
    # Execution checks are not waived: a disabled product stays unavailable.
    blocked = catalog.evaluate(ProductKey.MODERATION, _kick_context(
        viewer=owner, module_enabled=False))
    assert blocked.can_execute is False
    assert UnavailableReason.MODULE_DISABLED in blocked.reasons


def test_chat_admin_title_is_not_owner_privilege():
    catalog = _paid_chat_catalog(extra_overrides={
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": KICK_PRICE,
    })
    chat_admin = ViewerContext(user_id=7001, is_chat_admin=True)
    assert chat_admin.has_global_bypass is False
    offer = catalog.evaluate(ProductKey.MODERATION,
                             _kick_context(viewer=chat_admin))
    assert offer.price_xtr == KICK_PRICE
    assert offer.authorization_options == (AuthorizationSource.STARS,)


# ── chat-scope global action stays inheritance ──────────────────────────
def test_chat_scope_global_action_stays_inherit():
    settings = {
        "shop.votes.poll_seconds": 600,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": PAID_TIERS,
        "shop.moderation.actions.kick.pricing_mode": "free",
        "shop.moderation.actions.kick.price_xtr": 0,
    }
    inherited = make_catalog(settings, chat_id=CHAT, overrides={},
                             migration_state="applied")
    kick = inherited.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0
    assert kick.pricing_source.value == "global_action"
    # The admin card stores an explicit "inherit" instead of freezing the
    # global value into a local one; the effective decision is unchanged.
    stored = make_catalog(settings, chat_id=CHAT, overrides={
        "shop.moderation.actions.kick.pricing_mode": "inherit"},
        migration_state="applied")
    kick = stored.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_xtr == 0
    assert kick.pricing_source.value == "global_action"


# ── final boundary: confirmed price/holder ──────────────────────────────
def test_zero_price_card_uses_a_free_confirm_label():
    from handlers.shop_votes import _preview_keyboard

    # The 2026-12-09 card showed "Бесплатно" with a "Подтвердить и оплатить"
    # button. The button must state the actual charge.
    free = _preview_keyboard("session", free=True)
    assert free.inline_keyboard[0][0].text == "Начать голосование"
    paid = _preview_keyboard("session", free=False, price=200)
    assert paid.inline_keyboard[0][0].text == "Оплатить 200 ★"


@pytest.mark.asyncio
async def test_wrong_confirmed_price_is_refused_before_any_order(tmp_path):
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members={DEFAULT_TARGET: "member",
                                       DEFAULT_BUYER: "member"})
    try:
        with pytest.raises(Exception) as excinfo:
            await stack.service.start_purchase(
                ProductKey.MODERATION, user_id=DEFAULT_BUYER,
                chat_id=DEFAULT_CHAT, duration_seconds=600,
                target=moderation_target(duration_seconds=600),
                expected_price_xtr=1)
        assert excinfo.value.__class__.__name__ == "OfferChanged"
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []
        assert stack.session.invoices == []
    finally:
        await stack.close()


# ── controlled full path: natural request -> paid kick ──────────────────
class _FakeLLM:
    def __init__(self, payload):
        self.payload = payload

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        return self.payload


KICK_INTENT = json.dumps({
    "capability": "kick",
    "needs_clarification": False,
    "target_ref": "reply",
})


def _set_policy(monkeypatch, **overrides):
    values = dict(poll_seconds=600, quorum=0)
    values.update(overrides)
    policy = votes.VotePolicy(**values)
    monkeypatch.setattr(votes, "vote_policy", lambda: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)
    return policy


@pytest.mark.asyncio
async def test_paid_kick_natural_path_charges_and_executes(tmp_path,
                                                           monkeypatch):
    _set_policy(monkeypatch)
    catalog = _paid_chat_catalog(
        chat_id=DEFAULT_CHAT,
        extra_overrides={
            "shop.moderation.actions.kick.pricing_mode": "fixed",
            "shop.moderation.actions.kick.price_xtr": KICK_PRICE,
        })
    members = {DEFAULT_TARGET: "member", DEFAULT_BUYER: "member",
               11: "member", 12: "member", 13: "member"}
    stack = await build_stack(tmp_path, price=KICK_PRICE, member_count=9,
                              members=members, catalog=catalog)
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_FakeLLM(KICK_INTENT), db=stack.db,
        now_fn=lambda: stack.clock["now"])
    seen: dict[str, object] = {}
    original_start = stack.service.start_purchase

    async def _spy_start(*args, **kwargs):
        seen.update(kwargs)
        return await original_start(*args, **kwargs)

    monkeypatch.setattr(stack.service, "start_purchase", _spy_start)
    try:
        preview = await intake.describe(
            user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            product_key="moderation", text="Бот, кикни @u5005",
            reply=ReplyTarget(user_id=DEFAULT_TARGET, username="u5005",
                              name="U5005"))
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        # The expected price comes from the scenario's own configuration, not
        # from the service's result.
        assert preview.preview["price_xtr"] == KICK_PRICE
        assert preview.preview["free"] is False
        assert preview.preview["owner_privilege"] is False
        labels = [b["label"] for b in preview.preview["buttons"]]
        assert labels[0] == f"Оплатить {KICK_PRICE} ★"
        assert "На какой срок" not in preview.text
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []

        confirmed = await intake.confirm(
            user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (confirmed.reason,
                                                      confirmed.text)
        assert confirmed.invoice_sent is True
        assert confirmed.free_authorized is False
        # The confirmed price/holder cross the final server boundary.
        assert seen["expected_price_xtr"] == KICK_PRICE
        assert "expected_conflict" in seen
        order = stack.orders.store.get(confirmed.order_id)
        assert order.status is OrderStatus.AWAITING_PAYMENT
        assert order.quote.authorization_source is AuthorizationSource.STARS
        assert order.quote.list_price_xtr == KICK_PRICE
        assert order.quote.actual_price_xtr == KICK_PRICE
        # No vote and no Telegram execution before the payment fact.
        assert stack.vote_store.list_for_order(order.order_id) == []
        assert stack.session.polls == {}
        assert stack.session.banned == []
        assert len(stack.session.invoices) == 1

        invoice = stack.session.invoices[-1]
        assert invoice["amount"] == KICK_PRICE
        paid = await stack.service.handle_successful_payment(
            payer_user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            currency="XTR", total_amount=int(invoice["amount"]),
            invoice_payload=invoice["payload"],
            charge_id="charge:parity-01", paid_at=stack.now, now=stack.now)
        assert paid.enqueued is True, paid.reason

        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        assert vote.state == votes.VOTE_OPEN
        assert stack.session.polls, "the paid order must publish its poll"

        await stack.cast(vote.vote_id, DEFAULT_BUYER, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_NO)
        # A one-off kick uses its own configured voting timer (3600 s), not
        # the long-effect poll_seconds table.
        stack.advance(3601)
        await stack.run_vote_worker()
        result = stack.vote_store.get(vote.vote_id)
        assert result.state == votes.VOTE_EXECUTED
        assert result.result["approved"] is True
        assert result.result["effect_capability"] == "kick"
        assert result.result["effect_state"] == "applied"
        # The external Telegram effect really happened (kick = ban+unban).
        assert [item["user_id"] for item in stack.session.banned] == [
            DEFAULT_TARGET]
        assert [item["user_id"] for item in stack.session.unbanned] == [
            DEFAULT_TARGET]
        assert stack.shop_store.get(
            order.order_id).status is OrderStatus.DELIVERED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_intentionally_free_kick_is_free_and_labelled_free(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    catalog = _paid_chat_catalog(
        chat_id=DEFAULT_CHAT,
        extra_overrides={
            "shop.moderation.actions.kick.pricing_mode": "free",
            "shop.moderation.actions.kick.price_xtr": 0,
        })
    stack = await build_stack(
        tmp_path, price=0, member_count=9,
        members={DEFAULT_TARGET: "member", DEFAULT_BUYER: "member"},
        catalog=catalog)
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_FakeLLM(KICK_INTENT), db=stack.db,
        now_fn=lambda: stack.clock["now"])
    try:
        preview = await intake.describe(
            user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            product_key="moderation", text="Бот, кикни @u5005",
            reply=ReplyTarget(user_id=DEFAULT_TARGET, username="u5005",
                              name="U5005"))
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["free"] is True
        assert preview.preview["price_xtr"] == 0
        assert "Бесплатно. Решает голосование." in preview.text
        labels = [b["label"] for b in preview.preview["buttons"]]
        assert labels[0] == "Начать голосование"

        confirmed = await intake.confirm(
            user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED
        assert confirmed.free_authorized is True
        assert confirmed.invoice_sent is False
        assert stack.session.invoices == []
        order = stack.orders.store.get(confirmed.order_id)
        assert order.quote.authorization_source is AuthorizationSource.ZERO_PRICE
        assert order.quote.actual_price_xtr == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_material_change_at_the_boundary_represents_the_offer(
        tmp_path, monkeypatch):
    from services.shop_catalog import OfferChanged

    _set_policy(monkeypatch)
    catalog = _paid_chat_catalog(
        chat_id=DEFAULT_CHAT,
        extra_overrides={
            "shop.moderation.actions.kick.pricing_mode": "fixed",
            "shop.moderation.actions.kick.price_xtr": KICK_PRICE,
        })
    stack = await build_stack(
        tmp_path, price=KICK_PRICE, member_count=9,
        members={DEFAULT_TARGET: "member", DEFAULT_BUYER: "member"},
        catalog=catalog)
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_FakeLLM(KICK_INTENT), db=stack.db,
        now_fn=lambda: stack.clock["now"])

    async def _changed(*args, **kwargs):
        raise OfferChanged("moderation", "price_changed")

    monkeypatch.setattr(stack.service, "start_purchase", _changed)
    try:
        preview = await intake.describe(
            user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            product_key="moderation", text="Бот, кикни @u5005",
            reply=ReplyTarget(user_id=DEFAULT_TARGET, username="u5005",
                              name="U5005"))
        assert preview.status == STATUS_PREVIEW
        outcome = await intake.confirm(
            user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert outcome.status == STATUS_UNAVAILABLE
        assert outcome.reason == "price_changed"
        assert "цена изменилась" in outcome.text.lower()
        assert "звёзды не списаны" not in outcome.text.lower()
        # The actual current offer is re-presented for a fresh confirmation.
        assert outcome.preview.get("fingerprint")
        assert outcome.preview.get("price_xtr") == KICK_PRICE
        session = stack.vote_store.session(preview.session_id)
        assert session.state == votes.SESSION_PREVIEW
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []
        assert stack.session.invoices == []
        assert stack.session.polls == {}
    finally:
        await stack.close()
