"""P0 2026-12-24 — unified pricing/settings contract (owner TZ §2).

Isolated contracts: real settings loader/scoped resolver, real save plans,
real moderation intake/preview/confirm and the real payment service on the
existing SQLite simulation. No production access, no fitting to one chat or
username.
"""
from __future__ import annotations

import json

import pytest

from services import shop_votes as votes
from services.shop_catalog import (
    AuthorizationSource,
    MappingSettings,
    OfferContext,
    PriceState,
    PricingMode,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_commercial_display import (
    moderation_action_views,
    order_price_display,
)
from services.shop_config import ShopConfigResolver, ShopScope
from services.shop_moderation_intake import (
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    ShopModerationIntake,
)
from services.shop_moderation_intent import ReplyTarget
from services.shop_orders import FinancialState, OrderStatus
from services.shop_service import ShopPaymentService  # noqa: F401 — contract import
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    build_stack,
)
from web.api.shop import CatalogUpdateRequest, _moderation_write_plan

CHAT = DEFAULT_CHAT
MEMBER = DEFAULT_BUYER
TARGET = DEFAULT_TARGET
G_KICK = "shop.moderation.actions.kick.price_xtr"
G_PAYMODE = "shop.products.moderation.payment_mode"
G_MODE = "shop.products.moderation.pricing_mode"


class _BrokenSettings:
    def get(self, key, default=None):
        raise RuntimeError("config backend unavailable")


def _catalog(global_values=None, overrides=None, *,
             migration_state="applied", chat_id=CHAT, settings=None):
    return ShopCatalog(
        scope=ShopScope(
            chat_id=chat_id,
            root={"overrides": dict(overrides or {})},
            updated_at="2026-12-24T00:00:00+00:00",
            available=True,
            source="chat" if chat_id is not None else "global",
            migration_state=migration_state,
            require_migration_for_legacy=(migration_state is not None),
        ),
        settings=settings if settings is not None else MappingSettings(
            dict(global_values or {})),
    )


def _kick_offer(catalog, *, chat_id=CHAT, user_id=MEMBER, **ctx):
    target = {"action": "kick", "target_user_id": TARGET, "chat_id": chat_id}
    context = OfferContext(
        chat_id=chat_id,
        viewer=ViewerContext(user_id=user_id),
        target=target,
        target_available=True,
        executor_available=True,
        vote_available=True,
        module_enabled=True,
        user_allowed=True,
    )
    if ctx:
        from dataclasses import replace
        context = replace(context, **ctx)
    return catalog.evaluate(ProductKey.MODERATION, context)


def _effective_kick(catalog):
    return catalog.effective(ProductKey.MODERATION, action_key="kick")


def _apply(values, items, removed):
    out = dict(values)
    for key, value, _category in items:
        out[key] = value
    for key in removed:
        out.pop(key, None)
    return out


# ── TZ §2 price matrix on the real scoped resolver ───────────────────────

def test_owner_price_matrix_through_real_catalog():
    # No applicable price and no payment markers -> 0 Stars.
    free = _catalog({})
    eff = _effective_kick(free)
    assert (eff.price_state, eff.price_xtr, eff.pricing_mode) == (
        PriceState.CONFIGURED, 0, PricingMode.FREE)
    offer = _kick_offer(free)
    assert offer.can_purchase is True and offer.price_xtr == 0
    assert offer.authorization_options == (AuthorizationSource.ZERO_PRICE,)
    assert offer.price_kind == "free"

    # Legacy chat pricing_mode=free alone -> 0 Stars.
    legacy = _catalog({}, {G_MODE: "free"})
    assert _effective_kick(legacy).price_xtr == 0
    assert _kick_offer(legacy).price_xtr == 0

    # Legacy free + product price 0 -> 0 Stars.
    legacy_zero = _catalog({}, {G_MODE: "free",
                                "shop.products.moderation.price_xtr": 0})
    assert _kick_offer(legacy_zero).price_xtr == 0

    # Legacy chat free overrides inherited global kick 60 -> 0 Stars.
    legacy_vs_global = _catalog({G_KICK: 60}, {G_MODE: "free"})
    assert _kick_offer(legacy_vs_global).price_xtr == 0

    # New chat payment_mode=free with or without global price stays 0.
    for globals_ in ({G_KICK: 60}, {}):
        paid_mode_free = _catalog(globals_, {G_PAYMODE: "free"})
        offer = _kick_offer(paid_mode_free)
        assert offer.can_purchase is True and offer.price_xtr == 0
        assert offer.authorization_options == (
            AuthorizationSource.ZERO_PRICE,)

    # Only payment_mode=paid and no tariff -> 0 Stars, no block/amount.
    paid_no_tariff = _catalog({}, {G_PAYMODE: "paid"})
    eff = _effective_kick(paid_no_tariff)
    assert eff.price_state is PriceState.CONFIGURED
    assert eff.price_xtr == 0
    assert _kick_offer(paid_no_tariff).price_xtr == 0

    # Explicit action zero and NULL are free.
    for value in (0, None):
        zero = _catalog({}, {"shop.moderation.actions.kick.price_xtr": value})
        assert _kick_offer(zero).price_xtr == 0
        assert _kick_offer(zero).authorization_options == (
            AuthorizationSource.ZERO_PRICE,)

    # Explicit kick 25 without free mode remains paid.
    paid = _catalog({G_KICK: 25})
    assert _effective_kick(paid).price_xtr == 25
    offer = _kick_offer(paid)
    assert offer.can_purchase is True and offer.price_xtr == 25
    assert offer.authorization_options == (AuthorizationSource.STARS,)

    # Global payment_mode=paid + kick 60, chat inherit -> 60.
    inherited_paid = _catalog(
        {G_PAYMODE: "paid", G_KICK: 60},
        {G_PAYMODE: "inherit"})
    assert _kick_offer(inherited_paid).price_xtr == 60

    # Global only kick 60: explicit chat inherit behaves like absent local
    # keys (both inherit the applicable positive tariff 60).
    inherited_from_price = _catalog({G_KICK: 60}, {G_PAYMODE: "inherit"})
    inherited_default = _catalog({G_KICK: 60}, {})
    assert _kick_offer(inherited_from_price).price_xtr == 60
    assert _kick_offer(inherited_default).price_xtr == 60


@pytest.mark.asyncio
async def test_matrix_through_production_resolver_and_settings_loader():
    """The same matrix via ShopConfigResolver (production loader/scope)."""
    marker = {"state": "applied", "version": 1, "blocked_products": []}

    class _LiveSettings:
        def __init__(self, values):
            self.values = dict(values)

        def get(self, key, default=None):
            return self.values.get(key, default)

    async def reader_for(overrides):
        async def read(chat_id):
            return {"overrides": dict(overrides)}, "rev-1", True
        return read

    cases = [
        ({}, {}, 0),
        ({G_KICK: 60}, {G_MODE: "free"}, 0),
        ({G_KICK: 60}, {G_PAYMODE: "free"}, 0),
        ({}, {G_PAYMODE: "paid"}, 0),
        ({}, {"shop.moderation.actions.kick.price_xtr": 0}, 0),
        ({G_KICK: 25}, {}, 25),
        ({G_KICK: 60}, {G_PAYMODE: "inherit"}, 60),
    ]
    for global_values, overrides, expected in cases:
        resolver = ShopConfigResolver(
            settings=_LiveSettings({
                "shop.pricing.migration_2026_12_05": marker,
                **global_values,
            }),
            chat_params_reader=await reader_for(overrides))
        catalog = await resolver.catalog(CHAT)
        offer = _kick_offer(catalog)
        assert offer.can_purchase is True, (global_values, overrides)
        assert offer.price_xtr == expected, (global_values, overrides)
        if expected == 0:
            assert offer.authorization_options == (
                AuthorizationSource.ZERO_PRICE,)
        else:
            assert offer.authorization_options == (AuthorizationSource.STARS,)

    # A settings read failure through the production resolver is not free.
    class _Broken:
        def get(self, key, default=None):
            raise RuntimeError("settings down")

    resolver = ShopConfigResolver(
        settings=_Broken(), chat_params_reader=await reader_for({}))
    catalog = await resolver.catalog(CHAT)
    offer = _kick_offer(catalog)
    assert offer.can_purchase is False
    assert offer.authorization_options == ()
    assert UnavailableReason.CONFIG_INCOMPLETE in offer.reasons


def test_paid_neighboring_chat_is_preserved():
    global_values = {G_KICK: 25}
    free_chat = _catalog(global_values, {G_MODE: "free"}, chat_id=CHAT)
    paid_chat = _catalog(global_values, {}, chat_id=-100999)
    assert _kick_offer(free_chat).price_xtr == 0
    assert _kick_offer(free_chat).authorization_options == (
        AuthorizationSource.ZERO_PRICE,)
    paid_offer = _kick_offer(paid_chat, chat_id=-100999)
    assert paid_offer.price_xtr == 25
    assert paid_offer.authorization_options == (AuthorizationSource.STARS,)
    # A duration action in the free chat remains free while the neighbouring
    # paid chat keeps its shared grid tariff.
    grid = {
        "shop.products.moderation.tiers": [
            {"tier_id": "h", "name": "Час",
             "duration_seconds": 3600, "price_xtr": 100}],
        "shop.moderation.actions.mute.pricing_mode": "tiers",
    }
    free_chat_grid = _catalog({**global_values, **grid},
                              {G_MODE: "free"}, chat_id=CHAT)
    paid_chat_grid = _catalog({**global_values, **grid}, {}, chat_id=-100999)
    free_offer = free_chat_grid.evaluate(
        ProductKey.MODERATION,
        OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
                     target={"action": "mute", "target_user_id": TARGET,
                             "chat_id": CHAT},
                     target_available=True, executor_available=True,
                     vote_available=True),
        duration_seconds=3600)
    paid_offer_grid = paid_chat_grid.evaluate(
        ProductKey.MODERATION,
        OfferContext(chat_id=-100999, viewer=ViewerContext(user_id=MEMBER),
                     target={"action": "mute", "target_user_id": TARGET,
                             "chat_id": -100999},
                     target_available=True, executor_available=True,
                     vote_available=True),
        duration_seconds=3600)
    assert free_offer.price_xtr == 0
    assert paid_offer_grid.price_xtr == 100


def test_corrupt_and_unreadable_config_are_not_free():
    corrupt = _catalog({}, {"shop.moderation.actions.kick.price_xtr": "bad"})
    eff = _effective_kick(corrupt)
    assert eff.price_state is PriceState.INVALID
    assert eff.pricing_issue == "invalid_price"
    offer = _kick_offer(corrupt)
    assert offer.can_purchase is False
    assert UnavailableReason.INVALID_PRICE in offer.reasons
    assert offer.authorization_options == ()

    broken = _catalog(settings=_BrokenSettings())
    eff = _effective_kick(broken)
    assert eff.price_state is PriceState.INVALID
    assert eff.pricing_issue == "config_unavailable"
    offer = _kick_offer(broken)
    assert offer.can_purchase is False
    assert UnavailableReason.CONFIG_INCOMPLETE in offer.reasons
    assert offer.authorization_options == ()


def test_incomplete_migration_never_authorizes_free():
    scope = ShopScope(
        chat_id=CHAT, root={"overrides": {}}, updated_at=None,
        available=True, source="chat", migration_state=None,
        require_migration_for_legacy=True)
    no_marker = ShopCatalog(scope=scope, settings=MappingSettings({}))
    assert _kick_offer(no_marker).can_purchase is False
    assert AuthorizationSource.ZERO_PRICE not in (
        _kick_offer(no_marker).authorization_options or ())

    explicit_free = ShopCatalog(
        scope=scope,
        settings=MappingSettings({"shop.payment_mode": "free"}))
    offer = _kick_offer(explicit_free)
    assert offer.can_purchase is False
    assert UnavailableReason.CONFIG_PENDING_MIGRATION in offer.reasons
    assert offer.authorization_options == ()


def test_missing_term_on_active_paid_grid_is_not_free():
    values = {
        "shop.products.moderation.tiers": [
            {"tier_id": "h1", "name": "Час",
             "duration_seconds": 3600, "price_xtr": 100}],
        "shop.moderation.actions.mute.pricing_mode": "tiers",
    }
    catalog = _catalog(values)
    context = OfferContext(
        chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
        target={"action": "mute", "target_user_id": TARGET, "chat_id": CHAT},
        target_available=True, executor_available=True, vote_available=True)
    okay = catalog.evaluate(ProductKey.MODERATION, context,
                            duration_seconds=3600)
    assert okay.can_purchase is True and okay.price_xtr == 100
    missing_term = catalog.evaluate(ProductKey.MODERATION, context,
                                    duration_seconds=7200)
    assert missing_term.can_purchase is False
    assert missing_term.price_xtr is None
    assert missing_term.authorization_options == ()
    assert UnavailableReason.INVALID_TIER in missing_term.reasons


def test_unknown_and_disabled_actions_never_become_free():
    unknown = _catalog({})
    offer = _kick_offer(unknown, target={"action": "teleport"})
    # evaluate uses context target action; replace via direct context below
    context = OfferContext(
        chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
        target={"action": "teleport", "target_user_id": TARGET,
                "chat_id": CHAT},
        target_available=True, executor_available=True, vote_available=True)
    offer = unknown.evaluate(ProductKey.MODERATION, context,
                             duration_seconds=3600)
    assert offer.can_purchase is False
    assert offer.authorization_options == ()

    disabled = _catalog({
        "shop.moderation.actions.kick.enabled": False,
    })
    eff = _effective_kick(disabled)
    assert eff.enabled is False
    offer = _kick_offer(disabled)
    assert offer.can_purchase is False
    assert offer.authorization_options == ()
    assert UnavailableReason.PRODUCT_DISABLED in offer.reasons


def test_free_keeps_rights_member_target_and_vote_checks():
    catalog = _catalog({})
    for field, reason in (
            ("user_allowed", UnavailableReason.NOT_PERMITTED),
            ("target_available", UnavailableReason.TARGET_UNAVAILABLE),
            ("vote_available", UnavailableReason.VOTE_UNAVAILABLE)):
        offer = _kick_offer(catalog, **{field: False})
        assert offer.can_purchase is False
        assert reason in offer.reasons
        assert offer.authorization_options == ()


# ── panel save, reopen/restart, tariff preservation and normalization ────

def test_panel_save_free_reopen_restart_and_restore_paid():
    spec = __import__("services.shop_catalog", fromlist=["PRODUCT_SPECS"]) \
        .PRODUCT_SPECS[ProductKey.MODERATION]
    values = {G_KICK: 60}
    overrides: dict = {}
    before = _catalog(values, overrides)
    assert _kick_offer(before).price_xtr == 60

    items, removed = _moderation_write_plan(
        spec, CatalogUpdateRequest(payment_mode="free"),
        chat_id=CHAT, catalog=before)
    assert {key for key, _value, _cat in items} == {G_PAYMODE}
    assert removed == []
    overrides = _apply(overrides, items, removed)
    assert values[G_KICK] == 60  # saved positive tariff untouched
    assert overrides[G_PAYMODE] == "free"

    reopened = _catalog(values, dict(overrides))  # fresh restart
    eff = _effective_kick(reopened)
    assert eff.price_state is PriceState.CONFIGURED
    assert eff.price_xtr == 0
    assert eff.pricing_mode is PricingMode.FREE
    assert eff.saved_price_xtr == 60
    assert _kick_offer(reopened).price_xtr == 0

    # Switching back to paid restores the saved positive tariff.
    paid_items, paid_removed = _moderation_write_plan(
        spec, CatalogUpdateRequest(payment_mode="paid"),
        chat_id=CHAT, catalog=reopened)
    overrides = _apply(overrides, paid_items, paid_removed)
    restored = _catalog(values, overrides)
    assert _kick_offer(restored).price_xtr == 60


def test_legacy_free_save_and_partial_update_preserve_saved_tariffs():
    spec = __import__("services.shop_catalog", fromlist=["PRODUCT_SPECS"]) \
        .PRODUCT_SPECS[ProductKey.MODERATION]
    values = {
        G_MODE: "fixed",
        "shop.products.moderation.price_xtr": 60,
        G_KICK: 25,
    }
    catalog = _catalog(values)
    # Old client free toggle normalizes to the free layer, never deleting
    # saved legacy price/action values.
    items, removed = _moderation_write_plan(
        spec, CatalogUpdateRequest(pricing_mode="free"),
        chat_id=None, catalog=catalog)
    written = {key: value for key, value, _cat in items}
    assert written[G_PAYMODE] == "free"
    assert "shop.products.moderation.price_xtr" not in removed
    assert G_MODE not in removed
    assert G_KICK not in removed
    saved = _apply(values, items, removed)
    reopened = _catalog(saved, chat_id=None)
    assert _kick_offer(reopened, chat_id=None, user_id=MEMBER).price_xtr == 0

    # A partial enabled-only update never resets an existing saved tariff.
    enabled_items, enabled_removed = _moderation_write_plan(
        spec, CatalogUpdateRequest(enabled=True),
        chat_id=None, catalog=reopened)
    assert enabled_removed == []
    assert all("price_xtr" not in key for key, _v, _c in enabled_items)
    after_enabled = _apply(saved, enabled_items, enabled_removed)
    assert after_enabled[G_KICK] == 25
    assert after_enabled["shop.products.moderation.price_xtr"] == 60

    action_items, action_removed = _moderation_write_plan(
        spec, CatalogUpdateRequest(action_pricing={"kick": {"enabled": True}}),
        chat_id=None, catalog=reopened)
    assert action_removed == []
    assert all("price_xtr" not in key for key, _v, _c in action_items)
    after_action = _apply(saved, action_items, action_removed)
    assert after_action[G_KICK] == 25


def test_older_free_yields_to_newer_paid_and_restores_action_tariff():
    # Older local free remains free without a newer explicit decision.
    older_free = _catalog({G_KICK: 25}, {G_MODE: "free"})
    assert _kick_offer(older_free).price_xtr == 0
    # A newer explicit paid layer restores the saved positive action tariff.
    newer_paid = _catalog({G_KICK: 25, G_PAYMODE: "paid"},
                          {G_MODE: "free"})
    offer = _kick_offer(newer_paid)
    assert offer.can_purchase is True
    assert offer.price_xtr == 25
    assert offer.authorization_options == (AuthorizationSource.STARS,)
    # An inherited global free marker with an action-level paid tariff is
    # identical with and without an explicit chat inherit marker.
    global_free = {G_MODE: "free", G_KICK: 60}
    no_key = _kick_offer(_catalog(global_free, {}))
    explicit = _kick_offer(_catalog(global_free, {G_PAYMODE: "inherit"}))
    assert no_key.price_xtr == explicit.price_xtr == 60


def test_panel_display_marks_missing_price_action_free():
    catalog = _catalog({})
    rows = {row["key"]: row for row in moderation_action_views(catalog)}
    assert rows["kick"]["condition_label"] == "Бесплатно"
    assert rows["kick"]["price_xtr"] == 0
    assert rows["kick"]["effective_price_xtr"] == 0


# ── real intake / confirm / order / no payment for missing price ─────────

class _RoleAccess:
    def __init__(self, roles=None):
        self.roles = {int(k): dict(v) for k, v in (roles or {}).items()}

    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot
        flags = self.roles.get(int(user_id), {})
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id),
                                                  **flags))


class _FreshRestrictionPort:
    async def remaining(self, **kwargs):
        from services.shop_context import RestrictionState
        return RestrictionState(indefinite=False, remaining_seconds=0,
                                revision=0)


class _FrozenIntentLLM:
    def __init__(self, payload: str):
        self.payload = payload

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        return self.payload


KICK_INTENT = json.dumps({
    "capability": "kick",
    "target_ref": "reply",
    "needs_clarification": False,
})


def _reply():
    return ReplyTarget(user_id=TARGET, username=f"u{TARGET}",
                       name=f"U{TARGET}", message_id=77)


def _install_policy(monkeypatch):
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda *a, **k: policy)
    import services.shop_vote_lifecycle as lifecycle
    monkeypatch.setattr(lifecycle, "vote_policy", lambda *a, **k: policy)
    return policy


@pytest.mark.asyncio
@pytest.mark.parametrize("global_values,overrides", [
    ({}, {}),
    ({G_KICK: 60}, {G_MODE: "free"}),
    ({G_KICK: 60}, {G_PAYMODE: "free"}),
])
async def test_free_kick_intake_confirm_no_invoice(tmp_path, monkeypatch,
                                                   global_values, overrides):
    _install_policy(monkeypatch)
    catalog = _catalog(global_values, overrides)
    members = {TARGET: "member", MEMBER: "member", 7002: "member",
               7003: "member", 7004: "member"}
    stack = await build_stack(
        tmp_path, price=0, member_count=6, members=members,
        catalog=catalog, access_port=_RoleAccess({MEMBER: {}}))
    stack.service.context_provider._moderation_state_port = \
        _FreshRestrictionPort()
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_FrozenIntentLLM(KICK_INTENT), db=stack.db,
        now_fn=lambda: stack.clock["now"])
    try:
        preview = await intake.describe(
            user_id=MEMBER, chat_id=CHAT, product_key="moderation",
            text="кикни его", reply=_reply())
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["free"] is True
        assert preview.preview["price_xtr"] == 0
        assert preview.preview["price_text"] == "Бесплатно"
        confirmed = await intake.confirm(
            user_id=MEMBER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (confirmed.reason,
                                                      confirmed.text)
        assert confirmed.free_authorized is True
        assert confirmed.invoice_sent is False
        order = stack.orders.store.get(confirmed.order_id)
        assert order is not None
        assert order.status is OrderStatus.AUTHORIZED_UNPAID
        assert order.financial_state is FinancialState.ZERO_PRICE
        assert order.payment is None
        assert order.reservation_until is None
        assert order.quote is not None
        assert order.quote.actual_price_xtr == 0
        assert order.quote.authorization_source is \
            AuthorizationSource.ZERO_PRICE
        assert stack.session.invoices == []
        assert stack.session.polls == {}
        assert stack.shop_store.balance_xtr() == 0
        assert stack.shop_store.entries_for_order(order.order_id) == []
    finally:
        await stack.close()


def test_price_change_invalidates_consent_and_paid_snapshot_survives():
    free_catalog = _catalog({})
    paid_catalog = _catalog({G_KICK: 25})
    target = {"action": "kick", "target_user_id": TARGET, "chat_id": CHAT}
    context = OfferContext(
        chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
        target=target, target_available=True, executor_available=True,
        vote_available=True)
    free_quote = free_catalog.build_quote(
        ProductKey.MODERATION, context, buyer_user_id=MEMBER,
        duration_seconds=0)
    assert free_quote.actual_price_xtr == 0
    fresh = paid_catalog.quote_freshness(free_quote, context=context)
    assert fresh.is_current is False

    paid_quote = paid_catalog.build_quote(
        ProductKey.MODERATION, context, buyer_user_id=MEMBER,
        duration_seconds=0)
    assert paid_quote.actual_price_xtr == 25
    display = order_price_display(type("O", (), {
        "payment": None, "quote": paid_quote})())
    assert display.state == "paid"
    # Changing the live config to free defaults never rewrites the frozen
    # paid quote snapshot.
    assert _kick_offer(free_catalog).price_xtr == 0
    assert paid_quote.actual_price_xtr == 25
    assert paid_quote.list_price_xtr == 25


# ── stored configuration corruption: present-invalid vs truly absent ─────

def _with_level(where, key, value):
    if where == "local":
        return {}, {key: value}
    return {key: value}, {}


@pytest.mark.parametrize("where", ["local", "global"])
def test_corrupt_product_fields_block_all_moderation_paths(where):
    corrupt_tiers = [{"duration_seconds": 3600, "price_xtr": "bad"}]
    mode_issue = "invalid_mode" if where == "local" else "invalid_global_mode"
    cases = [
        ("shop.products.moderation.price_xtr", "bad", "invalid_price"),
        ("shop.products.moderation.price_xtr", -5, "invalid_price"),
        ("shop.products.moderation.pricing_mode", "bad", mode_issue),
        ("shop.products.moderation.tiers", corrupt_tiers, "invalid_tiers"),
    ]
    for key, value, expected_issue in cases:
        globals_, overrides = _with_level(where, key, value)
        catalog = _catalog(globals_, overrides)
        for action_key, duration in (("kick", 0), ("mute", 3600)):
            eff = catalog.effective(ProductKey.MODERATION,
                                    action_key=action_key)
            assert eff.price_state is PriceState.INVALID, (where, key)
            assert eff.pricing_issue == expected_issue, (
                where, key, eff.pricing_issue)
            assert eff.price_xtr is None
            context = OfferContext(
                chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
                target={"action": action_key, "target_user_id": TARGET,
                        "chat_id": CHAT},
                target_available=True, executor_available=True,
                vote_available=True, module_enabled=True,
                user_allowed=True)
            offer = catalog.evaluate(ProductKey.MODERATION, context,
                                     duration_seconds=duration)
            assert offer.can_purchase is False, (where, key, action_key)
            assert offer.authorization_options == ()
            assert UnavailableReason.INVALID_PRICE in offer.reasons
        reference = catalog.moderation_reference()
        assert reference.price_state is PriceState.INVALID, (where, key)
        assert reference.pricing_issue == expected_issue, (
            where, key, reference.pricing_issue)

        # An explicit free payment-mode layer must not hide corrupt saved data.
        g_free, o_free = _with_level(where, key, value)
        if where == "local":
            o_free = {**o_free, G_PAYMODE: "free"}
        else:
            g_free = {**g_free, G_PAYMODE: "free"}
        free_catalog = _catalog(g_free, o_free)
        eff = free_catalog.effective(ProductKey.MODERATION,
                                     action_key="kick")
        assert eff.price_state is PriceState.INVALID, (where, key, "free")
        assert eff.pricing_issue == expected_issue
        assert _kick_offer(free_catalog).can_purchase is False
        assert _kick_offer(free_catalog).authorization_options == ()


@pytest.mark.parametrize("where", ["local", "global"])
@pytest.mark.parametrize("product_key", [
    ProductKey.PERSONALITY,
    ProductKey.TASK,
    ProductKey.PERSONALITY_VOTE,
    ProductKey.AVATAR,
    ProductKey.IMAGE_GENERATION,
])
def test_corrupt_product_fields_block_non_moderation_products(where, product_key):
    base = f"shop.products.{product_key.value}"
    mode_issue = "invalid_mode" if where == "local" else "invalid_global_mode"
    cases = [
        (f"{base}.price_xtr", "bad", "invalid_price"),
        (f"{base}.pricing_mode", "bad", mode_issue),
        (f"{base}.tiers", [{"duration_seconds": 3600, "price_xtr": -1}],
         "invalid_tiers"),
    ]
    if product_key is ProductKey.IMAGE_GENERATION:
        cases.append(("billing.image_pack_price_xtr", "bad", "invalid_price"))
    for key, value, expected_issue in cases:
        globals_, overrides = _with_level(where, key, value)
        catalog = _catalog(globals_, overrides, chat_id=None)
        eff = catalog.effective(product_key)
        assert eff.price_state is PriceState.INVALID, (where, key)
        assert eff.pricing_issue == expected_issue, (
            where, key, eff.pricing_issue)
        assert eff.price_xtr is None
        # Explicit free mode also never authorizes corrupt stored config.
        g_free, o_free = _with_level(where, key, value)
        if where == "local":
            o_free = {**o_free,
                      f"shop.products.{product_key.value}.payment_mode": "free"}
        else:
            g_free = {**g_free,
                      f"shop.products.{product_key.value}.payment_mode": "free"}
        free_catalog = _catalog(g_free, o_free, chat_id=None)
        free_eff = free_catalog.effective(product_key)
        assert free_eff.price_state is PriceState.INVALID, (where, key, "free")
        assert free_eff.pricing_issue == expected_issue


def test_absent_and_legacy_valid_fields_remain_free():
    # Truly absent product pricing keeps the documented 0 Stars behavior.
    for product_key in (ProductKey.TASK, ProductKey.PERSONALITY):
        for values in ({}, {f"shop.products.{product_key.value}.price_xtr": 0},
                       {f"shop.products.{product_key.value}.price_xtr": None},
                       {f"shop.products.{product_key.value}.price_xtr": " "}):
            catalog = _catalog(values)
            eff = catalog.effective(product_key)
            assert eff.price_state is PriceState.CONFIGURED, (product_key, values)
            assert eff.price_xtr == 0
            assert eff.pricing_mode is PricingMode.FREE
    # Valid stale legacy price/tiers after migration are not corrupt data.
    stale = _catalog({
        "shop.products.personality.price_xtr": 40,
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 25}],
    })
    stale_eff = stale.effective(ProductKey.PERSONALITY)
    assert stale_eff.price_state is PriceState.CONFIGURED
    assert stale_eff.price_xtr == 0
    assert stale_eff.pricing_source.value == "default_free"
    # Explicit free moderation action with absent/NULL/empty price stays free.
    for price in (None, "", 0):
        catalog = _catalog({}, {G_KICK: price})
        offer = _kick_offer(catalog)
        assert offer.can_purchase is True and offer.price_xtr == 0
        assert offer.authorization_options == (AuthorizationSource.ZERO_PRICE,)


@pytest.mark.parametrize("where", ["local", "global"])
def test_corrupt_action_fields_are_not_hidden_by_free_mode(where):
    g, o = _with_level(where, G_KICK, "bad")
    mode_key = "shop.moderation.actions.kick.pricing_mode"
    g_mode, o_mode = _with_level(where, mode_key, "free")
    g = {**g, **g_mode}
    o = {**o, **o_mode}
    catalog = _catalog(g, o)
    eff = _effective_kick(catalog)
    assert eff.price_state is PriceState.INVALID
    assert eff.pricing_issue == "invalid_price"
    assert _kick_offer(catalog).can_purchase is False
    assert _kick_offer(catalog).authorization_options == ()

    # Present non-string action mode is invalid, not absent/fixed.
    g2, o2 = _with_level(where, mode_key, 123)
    bad_mode = _catalog(g2, o2)
    eff2 = _effective_kick(bad_mode)
    assert eff2.price_state is PriceState.INVALID
    assert eff2.pricing_issue == "invalid_mode"

    # Corrupt saved action tiers are not hidden by an explicit free action.
    g3, o3 = _with_level(
        where, "shop.moderation.actions.kick.tiers",
        [{"duration_seconds": 3600, "price_xtr": "bad"}])
    g3 = {**g3, **g_mode}
    o3 = {**o3, **o_mode}
    bad_tiers = _catalog(g3, o3)
    eff3 = _effective_kick(bad_tiers)
    assert eff3.price_state is PriceState.INVALID
    assert eff3.pricing_issue == "invalid_tiers"

    # A valid saved dormant action price with explicit free stays free.
    g4, o4 = _with_level(where, G_KICK, 25)
    g4 = {**g4, **g_mode}
    o4 = {**o4, **o_mode}
    dormant = _catalog(g4, o4)
    assert _kick_offer(dormant).price_xtr == 0
    assert _kick_offer(dormant).authorization_options == (
        AuthorizationSource.ZERO_PRICE,)


@pytest.mark.asyncio
async def test_corrupt_product_config_through_production_resolver():
    marker = {"state": "applied", "version": 1, "blocked_products": []}

    class _LiveSettings:
        def __init__(self, values):
            self.values = dict(values)

        def get(self, key, default=None):
            return self.values.get(key, default)

    async def reader_for(overrides):
        async def read(chat_id):
            return {"overrides": dict(overrides)}, "rev-1", True
        return read

    for global_values, overrides in (
        ({"shop.products.moderation.price_xtr": "bad"}, {}),
        ({}, {"shop.products.moderation.price_xtr": "bad"}),
        ({}, {"shop.products.moderation.pricing_mode": "bad"}),
        ({G_KICK: 25},
         {G_MODE: "free", G_KICK: "bad"}),
    ):
        resolver = ShopConfigResolver(
            settings=_LiveSettings({
                "shop.pricing.migration_2026_12_05": marker,
                **global_values,
            }),
            chat_params_reader=await reader_for(overrides))
        catalog = await resolver.catalog(CHAT)
        offer = _kick_offer(catalog)
        assert offer.can_purchase is False, (global_values, overrides)
        assert offer.authorization_options == ()
        assert UnavailableReason.INVALID_PRICE in offer.reasons
