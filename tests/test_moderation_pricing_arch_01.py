"""MODERATION-PRICING-ARCH-01 deterministic acceptance (owner §25/§26).

Expected prices are written independently here, not copied from the resolver.
"""
from __future__ import annotations

import pytest

from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    PriceState,
    PricingMode,
    ProductKey,
    ShopCatalog,
    ViewerContext,
    moderation_pricing_resource_key,
)
from services.shop_config import ShopScope
from services.shop_config_migrations import (
    moderation_migration_v1_guard,
    plan_moderation_pricing_migration,
)


HOUR = 3600
DAY = 86400
WEEK = 7 * DAY


def _grid():
    return [
        {"tier_id": "t1", "name": "Перевести дух",
         "duration_seconds": HOUR, "price_xtr": 100},
        {"tier_id": "t2", "name": "Потрогать траву",
         "duration_seconds": 6 * HOUR, "price_xtr": 250},
        {"tier_id": "t3", "name": "Небольшой расчилл",
         "duration_seconds": DAY, "price_xtr": 500},
        {"tier_id": "t4", "name": "Детокс",
         "duration_seconds": WEEK, "price_xtr": 1000},
        {"tier_id": "t5", "name": "Ликвидировать",
         "indefinite": True, "price_xtr": 5000},
    ]


def _settings(extra=None):
    values = {
        "shop.products.moderation.tiers": _grid(),
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": DAY,
        "shop.moderation.actions.media_restrict.pricing_mode": "free",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 100,
    }
    values.update(extra or {})
    return values


def _catalog(*, chat_id=-1001, overrides=None, values=None):
    return ShopCatalog(
        scope=ShopScope(
            chat_id=chat_id,
            root={"overrides": dict(overrides or {})},
            available=True,
            source="chat" if chat_id is not None else "global",
            migration_state="applied",
            require_migration_for_legacy=True,
        ),
        settings=MappingSettings(values or _settings()),
    )


def _context(*, chat_id=-1001, action, viewer=None, active=0,
             indefinite_active=False):
    return OfferContext(
        chat_id=chat_id,
        viewer=viewer or ViewerContext(user_id=7),
        target={"action_key": action, "target_user_id": 42},
        moderation_remaining_seconds=active,
        moderation_restriction_indefinite=indefinite_active,
    )


def _offer(catalog, action, *, seconds=None, indefinite=False, active=0,
           viewer=None, chat_id=-1001):
    return catalog.evaluate(
        ProductKey.MODERATION,
        _context(chat_id=chat_id, action=action, viewer=viewer,
                 active=active),
        duration_seconds=(None if indefinite else seconds),
        indefinite=indefinite,
    )


def test_acceptance_price_matrix_matches_owner_scenario():
    catalog = _catalog()

    # mute = tiers: 1h 100, 1d 500, indefinite 5000.
    assert _offer(catalog, "mute", seconds=HOUR).price_xtr == 100
    assert _offer(catalog, "mute", seconds=DAY).price_xtr == 500
    assert _offer(catalog, "mute", indefinite=True).price_xtr == 5000

    # ban = free up to 1 day (inclusive), 7d 1000, indefinite 5000.
    for seconds in (HOUR, 6 * HOUR, DAY):
        offer = _offer(catalog, "temp_ban", seconds=seconds)
        assert offer.price_kind == "free"
        assert offer.price_xtr == 0
        assert offer.free_reason == "free_upto"
    assert _offer(catalog, "temp_ban", seconds=WEEK).price_xtr == 1000
    assert _offer(catalog, "temp_ban", indefinite=True).price_xtr == 5000

    # media restriction = all available terms free.
    assert _offer(catalog, "media_restrict", seconds=HOUR).price_xtr == 0
    assert _offer(catalog, "media_restrict", seconds=WEEK).price_xtr == 0
    assert _offer(catalog, "media_restrict", indefinite=True).price_xtr == 0

    # delete-new-messages = disabled: no new purchase.
    disabled = _offer(catalog, "delete_new_messages", seconds=DAY)
    assert disabled.can_purchase is False
    assert disabled.price_kind == "unavailable"

    # one-shot: kick free, unban 100, both without a term.
    kick = _offer(catalog, "kick")
    assert kick.can_purchase is True
    assert kick.price_xtr == 0
    assert kick.duration_seconds == 0
    assert kick.effective.action_kind == "one_shot"
    unban = _offer(catalog, "unban")
    assert unban.price_xtr == 100
    assert unban.duration_seconds == 0


def test_free_upto_boundary_is_inclusive_and_independent_of_grid():
    values = _settings({
        "shop.moderation.actions.temp_ban.free_upto_seconds": 12 * HOUR,
    })
    catalog = _catalog(values=values)
    # No tariff on 12h is invented; it is only a price condition.
    assert _offer(catalog, "temp_ban", seconds=HOUR).price_xtr == 0
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR).price_xtr == 0
    assert _offer(catalog, "temp_ban", seconds=DAY).price_xtr == 500
    assert _offer(catalog, "temp_ban", indefinite=True).price_xtr == 5000


def test_accumulation_prices_only_the_additional_term():
    catalog = _catalog()
    # 0 + 6h <= 24h -> free.
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR, active=0).price_xtr == 0
    # 6h + 6h <= 24h -> free.
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR,
                  active=6 * HOUR).price_xtr == 0
    # 20h + 6h = 26h > 24h -> the 6h grid tariff (250), never a 26h price.
    beyond = _offer(catalog, "temp_ban", seconds=6 * HOUR, active=20 * HOUR)
    assert beyond.price_xtr == 250
    assert beyond.projected_restriction_seconds == 26 * HOUR
    # Exactly 24h + a further 6h is already beyond the free limit.
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR,
                  active=DAY).price_xtr == 250
    # An unknown live state never becomes free.
    unknown = _offer(catalog, "temp_ban", seconds=6 * HOUR, active=None)
    assert unknown.price_xtr == 250
    # Indefinite is never free-upto.
    assert _offer(catalog, "temp_ban", indefinite=True,
                  active=0).price_xtr == 5000


def test_missing_one_shot_price_defaults_free_and_explicit_zero_is_free():
    missing = _catalog()
    kick = missing.effective(
        ProductKey.MODERATION, action_key="kick")
    # Missing one-shot price after successful read: the known enabled action
    # costs 0 Stars for an ordinary user (owner 2026-12-24 §2).
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0
    assert kick.pricing_issue is None
    assert _offer(missing, "delete_message").can_purchase is True
    assert _offer(missing, "delete_message").price_xtr == 0
    assert _offer(missing, "delete_message").price_kind == "free"

    explicit = _catalog(values=_settings({
        "shop.moderation.actions.delete_message.price_xtr": 0,
    }))
    assert _offer(explicit, "delete_message").price_xtr == 0
    assert _offer(explicit, "delete_message").price_kind == "free"


def test_inheritance_and_two_chat_independence():
    global_values = _settings({
        "shop.moderation.actions.temp_ban.free_upto_seconds": 0,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
    })
    global_values.pop("shop.moderation.actions.temp_ban.free_upto_seconds")
    global_catalog = _catalog(chat_id=None, values=global_values)
    chat_a = _catalog(chat_id=-1001, values=global_values)
    chat_b = _catalog(chat_id=-1002, values=global_values, overrides={
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": DAY,
    })

    # Global/chat A inherit: ban 1d is paid at the grid tariff.
    assert _offer(global_catalog, "temp_ban", seconds=DAY,
                  chat_id=None).price_xtr == 500
    assert _offer(chat_a, "temp_ban", seconds=DAY).price_xtr == 500
    # Chat B overrides only its own rule; chat A is unchanged.
    assert _offer(chat_b, "temp_ban", seconds=DAY, chat_id=-1002).price_xtr == 0
    assert _offer(chat_a, "temp_ban", seconds=DAY).price_xtr == 500


def test_owner_privilege_waives_payment_but_keeps_effective_price():
    catalog = _catalog()
    owner = ViewerContext(user_id=7, is_global_admin=True,
                          global_admin_acl=True)
    offer = _offer(catalog, "mute", seconds=DAY, viewer=owner)
    assert offer.price_xtr == 0
    assert offer.effective_price_xtr == 500
    assert offer.price_kind == "paid"


def test_permanent_ban_uses_ban_rule_and_shared_indefinite_tariff():
    catalog = _catalog()
    permanent = _offer(catalog, "permanent_ban", indefinite=True)
    assert permanent.price_xtr == 5000
    assert permanent.effective.action_key == "temp_ban"
    # A separate permanent-ban key is not a price source.
    other = _catalog(values=_settings({
        "shop.moderation.actions.permanent_ban.price_xtr": 1234,
    }))
    assert _offer(other, "permanent_ban", indefinite=True).price_xtr == 5000


def test_migration_preserves_and_flags_incompatible_permanent_ban():
    global_values = _settings({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.delete_message.price_xtr": 25,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.permanent_ban.pricing_mode": "fixed",
        "shop.moderation.actions.permanent_ban.price_xtr": 3000,
    })
    global_values.pop("shop.moderation.actions.temp_ban.pricing_mode")
    plan = plan_moderation_pricing_migration(
        global_values=global_values,
        chat_roots={},
        v1_report={"products": {"moderation": {
            "fixed_actions_migrated": ["kick", "delete_message"]}}},
    )
    # Free long actions stay free, grid actions stay tiers.
    assert plan.global_updates[
        "shop.moderation.actions.media_restrict.pricing_mode"] == "free"
    assert plan.global_updates[
        "shop.moderation.actions.mute.pricing_mode"] == "tiers"
    # The v1 grid-derived zero kick is not trusted as an intentional free one-shot.
    assert "shop.moderation.actions.kick.price_xtr" in plan.global_removals
    assert any(item["action"] == "kick"
               for item in plan.report["requires_configuration"])
    # A genuinely explicit positive one-shot price is preserved.
    assert plan.global_updates[
        "shop.moderation.actions.delete_message.price_xtr"] == 25
    # The old separate permanent-ban price differs from the shared indefinite
    # tariff: keep it only in the migration record and block indefinite sales.
    conflicts = plan.report["permanent_ban_price_conflict"]
    assert len(conflicts) == 1
    assert conflicts[0]["legacy_price_xtr"] == 3000
    assert conflicts[0]["shared_indefinite_price_xtr"] == 5000
    assert plan.global_updates[
        "shop.moderation.indefinite_price_conflict"]["actions"] == ["temp_ban"]
    # The legacy price never becomes a grid tariff or a competing source.
    assert "shop.moderation.actions.permanent_ban.price_xtr" \
        in plan.global_removals
    assert plan.global_updates.get(
        "shop.moderation.actions.temp_ban.pricing_mode") == "tiers"


def test_quote_freezes_effective_price_and_owner_payable_separately():
    catalog = _catalog()
    free_quote = catalog.build_quote(
        ProductKey.MODERATION,
        _context(action="temp_ban"),
        buyer_user_id=7, duration_seconds=DAY)
    assert free_quote.list_price_xtr == 0
    assert free_quote.actual_price_xtr == 0
    assert free_quote.authorization_source.value == "zero_price"

    paid_quote = catalog.build_quote(
        ProductKey.MODERATION,
        _context(action="temp_ban"),
        buyer_user_id=7, duration_seconds=WEEK)
    assert paid_quote.list_price_xtr == 1000
    assert paid_quote.actual_price_xtr == 1000
    assert paid_quote.authorization_source.value == "stars"

    owner = ViewerContext(user_id=7, is_global_admin=True,
                          global_admin_acl=True)
    owner_quote = catalog.build_quote(
        ProductKey.MODERATION,
        _context(action="mute", viewer=owner),
        buyer_user_id=7, duration_seconds=DAY)
    assert owner_quote.list_price_xtr == 500
    assert owner_quote.actual_price_xtr == 0
    assert owner_quote.authorization_source.value == "admin_bypass"


def test_preview_fingerprint_includes_free_authorization_basis():
    from services.shop_moderation_intake import preview_fingerprint

    catalog = _catalog()
    plan = {"action_key": "mute", "target_user_id": 42, "chat_id": -1001}
    user_offer = _offer(catalog, "mute", seconds=DAY)
    owner = ViewerContext(user_id=7, is_global_admin=True,
                          global_admin_acl=True)
    owner_offer = _offer(catalog, "mute", seconds=DAY, viewer=owner)
    user_fp = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="mute",
        params=plan, duration_seconds=DAY, offer=user_offer)
    owner_fp = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="mute",
        params=plan, duration_seconds=DAY, offer=owner_offer)
    assert user_fp != owner_fp
    # Effective price is truthful on both sides; only the payable/basis differs.
    assert user_offer.effective_price_xtr == 500
    assert owner_offer.effective_price_xtr == 500
    assert owner_offer.price_xtr == 0


def test_migration_plan_is_deterministic_and_idempotent():
    values = _settings({"shop.products.moderation.pricing_mode": "tiers"})
    first = plan_moderation_pricing_migration(
        global_values=values, chat_roots={}, v1_report={"products": {}})
    second = plan_moderation_pricing_migration(
        global_values=values, chat_roots={}, v1_report={"products": {}})
    assert first.global_updates == second.global_updates
    assert first.global_removals == second.global_removals
    assert first.report == second.report


def test_product_moderation_off_cannot_be_bypassed_by_action_setting():
    catalog = _catalog(values=_settings({
        "shop.products.moderation.enabled": False,
        "shop.moderation.actions.kick.enabled": True,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.mute.pricing_mode": "free",
    }))
    assert _offer(catalog, "kick").can_purchase is False
    assert _offer(catalog, "mute", seconds=HOUR).can_purchase is False


def test_migration_keeps_free_upto_for_every_duration_action():
    """A real free-upto rule is not force-disabled outside mute/temp-ban."""
    values = _settings({
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": 12 * HOUR,
        "shop.moderation.actions.delete_new_messages.pricing_mode": "free_upto",
        "shop.moderation.actions.delete_new_messages.free_upto_seconds": DAY,
    })
    plan = plan_moderation_pricing_migration(
        global_values=values, chat_roots={}, v1_report={"products": {}})
    for action, seconds in (("media_restrict", 12 * HOUR),
                            ("delete_new_messages", DAY)):
        assert plan.global_updates[
            f"shop.moderation.actions.{action}.pricing_mode"] == "free_upto"
        assert plan.global_updates[
            f"shop.moderation.actions.{action}.free_upto_seconds"] == seconds
    # A missing/zero boundary remains an intentionally disabled rule.
    missing = _settings({
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
    })
    disabled = plan_moderation_pricing_migration(
        global_values=missing, chat_roots={}, v1_report={"products": {}})
    assert disabled.global_updates[
        "shop.moderation.actions.media_restrict.pricing_mode"] == "disabled"


def test_migration_preserves_action_level_disabled_with_product_mode():
    values = _settings({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.moderation.actions.mute.enabled": False,
        "shop.moderation.actions.media_restrict.enabled": False,
    })
    plan = plan_moderation_pricing_migration(
        global_values=values, chat_roots={}, v1_report={"products": {}})
    assert plan.global_updates[
        "shop.moderation.actions.mute.pricing_mode"] == "disabled"
    assert plan.global_updates[
        "shop.moderation.actions.media_restrict.pricing_mode"] == "disabled"

    catalog = _catalog(values=_settings({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.mute.enabled": False,
    }))
    mute = catalog.effective(ProductKey.MODERATION, action_key="mute")
    assert mute.enabled is False
    assert _offer(catalog, "mute", seconds=HOUR).can_purchase is False


def test_missing_one_shot_price_partial_save_keeps_tariff_untouched():
    from web.api.shop import CatalogUpdateRequest, _moderation_write_plan
    from services.shop_catalog import PRODUCT_SPECS

    values = _settings()
    values.pop("shop.moderation.actions.kick.price_xtr", None)
    catalog = _catalog(values=values)
    # Availability-only partial update must not invent an explicit 0 tariff.
    body = CatalogUpdateRequest(
        action_pricing={"kick": {"enabled": True}})
    items, _removed = _moderation_write_plan(
        PRODUCT_SPECS[ProductKey.MODERATION], body, chat_id=None,
        catalog=catalog)
    written = {key: value for key, value, _cat in items}
    assert "shop.moderation.actions.kick.price_xtr" not in written
    assert "shop.moderation.actions.kick.pricing_mode" not in written
    assert written["shop.moderation.actions.kick.enabled"] is True
    # An explicit owner-entered 0 is a real free action.
    body = CatalogUpdateRequest(
        action_pricing={"kick": {"price_xtr": 0, "enabled": True}})
    items, _removed = _moderation_write_plan(
        PRODUCT_SPECS[ProductKey.MODERATION], body, chat_id=None,
        catalog=catalog)
    written = {key: value for key, value, _cat in items}
    assert written["shop.moderation.actions.kick.price_xtr"] == 0


def test_legacy_disabled_is_removed_by_inherit_and_tiers():
    from web.api.shop import _moderation_action_write_items

    values = _settings({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.moderation.actions.mute.pricing_mode": "tiers",
    })
    catalog = _catalog(values=values, overrides={
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.mute.enabled": False,
    })
    assert _offer(catalog, "mute", seconds=HOUR).can_purchase is False

    items, removed = _moderation_action_write_items("mute",
                                                    {"mode": "inherit"})
    assert "shop.moderation.actions.mute.enabled" in removed
    preview = catalog.preview_with(items, frozenset(removed))
    inherited = preview.effective(ProductKey.MODERATION, action_key="mute")
    assert inherited.enabled is True
    assert _offer(preview, "mute", seconds=HOUR).can_purchase is True

    items, removed = _moderation_action_write_items("mute",
                                                    {"mode": "tiers"})
    # SHOP-CONFIG-SIMPLIFICATION-01: changing a pricing mode preserves the
    # saved per-action availability setting; an explicitly disabled action
    # stays disabled until availability itself is re-enabled.
    assert "shop.moderation.actions.mute.enabled" not in removed
    preview = catalog.preview_with(items, frozenset(removed))
    assert _offer(preview, "mute", seconds=HOUR).can_purchase is False

    # A genuine owner-selected disabled mode still blocks.
    items, removed = _moderation_action_write_items("mute",
                                                    {"mode": "disabled"})
    preview = catalog.preview_with(items, frozenset(removed))
    assert _offer(preview, "mute", seconds=HOUR).can_purchase is False


def test_chat_can_return_long_action_to_global_rule():
    from web.api.shop import CatalogUpdateRequest, _moderation_action_write_items

    items, removed = _moderation_action_write_items(
        "mute", {"mode": "inherit"})
    assert items == []
    assert "shop.moderation.actions.mute.pricing_mode" in removed
    assert "shop.moderation.actions.mute.free_upto_seconds" in removed
    body = CatalogUpdateRequest(action_pricing={"mute": {"mode": "inherit"}})
    assert body.action_pricing["mute"]["mode"] == "inherit"


def test_concurrent_accumulation_uses_provider_reservation(monkeypatch,
                                                           tmp_path):
    import asyncio
    from types import SimpleNamespace
    from services import shop_context as context_mod
    from services import shop_moderation_intent as intent_mod
    from services.shop_store import SQLiteShopStore

    store = SQLiteShopStore(str(tmp_path / "reserve.db"))
    now = 1_800_000_000
    target_end = now + 18 * HOUR
    reserved_end = now + 24 * HOUR

    async def fake_assess_intent(bot, db, *, chat_id, intent, now=None):
        state = SimpleNamespace(
            banned=True, ban_until=target_end, ban_indefinite=False,
            muted=False, mute_until=None, mute_indefinite=False)
        return None, state, ""

    monkeypatch.setattr(intent_mod, "assess_intent", fake_assess_intent)

    class Access:
        async def snapshot(self, user_id, chat_id):
            return context_mod.AccessSnapshot(
                True, ViewerContext(user_id=user_id))

    class Slots:
        async def slot_state(self, **_kwargs):
            return context_mod.SlotState(True)

    class Votes:
        async def available(self, _chat_id):
            return True

    class Effects:
        def available(self, _product):
            return True

    port = context_mod.TelegramModerationStatePort(None, None, store)
    provider = context_mod.ShopContextProvider(
        catalog=_catalog(), access_port=Access(), slot_port=Slots(),
        vote_port=Votes(), effects=Effects(),
        moderation_state_port=port, now_fn=lambda: __import__(
            "datetime").datetime.fromtimestamp(now, __import__(
                "datetime").timezone.utc))
    key = moderation_pricing_resource_key(-1001, 42, "temp_ban")
    ok, _until = store.reserve_moderation_restriction(
        key, reserved_end, order_id="o1", now=now)
    assert ok

    ctx = asyncio.run(provider.context_for_offer(
        ProductKey.MODERATION, user_id=7, chat_id=-1001,
        duration_seconds=6 * HOUR,
        target={"action_key": "temp_ban", "target_user_id": 42},
        exclude_order_id="o2"))
    assert ctx.moderation_remaining_seconds == 24 * HOUR
    assert ctx.moderation_restriction_revision == reserved_end
    offer = _catalog().evaluate(
        ProductKey.MODERATION, ctx, duration_seconds=6 * HOUR)
    assert offer.price_xtr == 250
    store.close()


def test_v2_migration_respects_v1_blocked_guards():
    for state in ("blocked_source_mismatch",
                  "blocked_unexpected_local_override",
                  "blocked_test_chat_local_shop",
                  "blocked_target_missing"):
        assert moderation_migration_v1_guard({"state": state}) == state
    assert moderation_migration_v1_guard({"state": "applied"}) == ""


def test_migration_runner_idempotent_on_pg_path(tmp_path):
    import asyncio
    import json
    from services.shop_config import MIGRATION_MARKER_KEY
    from services.shop_config_migrations import (
        MODERATION_PRICING_MARKER_KEY, run_moderation_pricing_migration)

    class Conn:
        def __init__(self):
            self.settings = {
                "shop.products.moderation.pricing_mode": "tiers",
                "shop.products.moderation.tiers": _grid(),
                "shop.moderation.actions.kick.price_xtr": 0,
                MIGRATION_MARKER_KEY: {
                    "state": "applied",
                    "products": {"moderation": {
                        "fixed_actions_migrated": ["kick"]}}},
            }
            self.profiles = [{
                "chat_id": -1001,
                "chat_params": {"overrides": {
                    "shop.products.moderation.pricing_mode": "tiers",
                    "shop.products.moderation.tiers": _grid(),
                }},
            }]
            self.markers = {}
            self.history = []

        def transaction(self):
            class T:
                async def __aenter__(self_inner):
                    return self_inner
                async def __aexit__(self_inner, *exc):
                    return False
            return T()

        async def execute(self, sql, *args):
            if sql.startswith("DELETE FROM bot_settings"):
                self.settings.pop(args[0], None)
            elif "INSERT INTO bot_settings" in sql:
                self.settings[args[0]] = json.loads(args[1]) \
                    if isinstance(args[1], str) else args[1]
                if args[0] in (MODERATION_PRICING_MARKER_KEY,
                               MIGRATION_MARKER_KEY):
                    self.markers[args[0]] = self.settings[args[0]]
            elif "INSERT INTO chat_lore_history" in sql:
                self.history.append(args)
            return "OK"

        async def fetchrow(self, sql, *args):
            if "FROM bot_settings WHERE key = $1" in sql:
                value = self.settings.get(args[0]) \
                    if args[0] in self.markers or args[0] not in (
                        MODERATION_PRICING_MARKER_KEY,
                        MIGRATION_MARKER_KEY) else self.settings.get(args[0])
                return ({"value": value} if value is not None else None)
            if "FOR UPDATE" in sql:
                return next((p for p in self.profiles
                             if int(p["chat_id"]) == int(args[0])), None)
            return None

        async def fetch(self, sql, *args):
            if "FROM bot_settings" in sql:
                keys = set(args[0])
                return [{"key": k, "value": v}
                        for k, v in self.settings.items() if k in keys]
            if "FROM chat_profiles" in sql:
                return self.profiles
            return []

    conn = Conn()
    cache = type("Cache", (), {
        "pg_available": True,
        "pg": type("PG", (), {"pool": type("Pool", (), {
            "acquire": lambda self: type("A", (), {
                "__aenter__": lambda s: _async(conn),
                "__aexit__": lambda s, *e: _async(False)})(),
        })()})(),
        "reload": lambda self: _async(None),
    })()

    def _async(value):
        async def run():
            return value
        return run()

    first = asyncio.run(run_moderation_pricing_migration(cache))
    assert first.get("state") == "applied"
    assert conn.settings[
        "shop.moderation.actions.mute.pricing_mode"] in ("tiers", "free")
    assert "shop.moderation.actions.kick.price_xtr" not in conn.settings
    assert MODERATION_PRICING_MARKER_KEY in conn.settings
    second = asyncio.run(run_moderation_pricing_migration(cache))
    assert second.get("reason") == "already_migrated"


def test_migrated_chat_disable_keeps_its_override_and_can_be_released():
    """A chat legacy ``enabled=false`` becomes a saved ``disabled`` mode.

    Dropping the legacy key alone would silently re-inherit the global rule,
    so the migration must write the equivalent mode in that chat and remove
    the competing key.  Saving inherit/tiers afterwards is then an explicit
    admin decision, not a hidden resurrection of a disabled action.
    """
    global_values = _settings({
        "shop.products.moderation.pricing_mode": "tiers",
    })
    chat_override = {"shop.moderation.actions.mute.enabled": False}
    plan = plan_moderation_pricing_migration(
        global_values=global_values,
        chat_roots={-1001: {"overrides": dict(chat_override)}},
        v1_report={"products": {}})
    chat_updates = plan.chat_updates[-1001]
    assert chat_updates["shop.moderation.actions.mute.pricing_mode"] \
        == "disabled"
    assert "shop.moderation.actions.mute.enabled" \
        in plan.chat_removals[-1001]

    overrides = dict(chat_override)
    overrides.update(chat_updates)
    for key in plan.chat_removals[-1001]:
        overrides.pop(key, None)
    assert "shop.moderation.actions.mute.enabled" not in overrides
    migrated = _catalog(values=global_values, overrides=overrides)
    assert _offer(migrated, "mute", seconds=HOUR).can_purchase is False

    from web.api.shop import _moderation_action_write_items

    items, removed = _moderation_action_write_items("mute", {"mode": "inherit"})
    preview = migrated.preview_with(items, frozenset(removed))
    assert preview.effective(ProductKey.MODERATION,
                             action_key="mute").enabled is True
    assert _offer(preview, "mute", seconds=HOUR).can_purchase is True

    items, removed = _moderation_action_write_items("mute", {"mode": "tiers"})
    preview = migrated.preview_with(items, frozenset(removed))
    assert _offer(preview, "mute", seconds=HOUR).can_purchase is True

    items, removed = _moderation_action_write_items("mute", {"mode": "disabled"})
    preview = migrated.preview_with(items, frozenset(removed))
    assert _offer(preview, "mute", seconds=HOUR).can_purchase is False


def test_claim_guard_refusal_releases_reservation(tmp_path):
    import asyncio
    from tests.test_shop_moderation_intake import (
        BUYER, CHAT, NOW, _stack)
    from services.shop_service import PurchaseClaimLost

    stack = _stack(tmp_path, price=0, secret=None)
    try:
        class Port:
            async def remaining(self, **_kwargs):
                from services.shop_context import RestrictionState
                return RestrictionState(
                    indefinite=False, remaining_seconds=0, revision=0)

        stack.service.context_provider._moderation_state_port = Port()
        target = {"action_key": "temp_ban", "target_user_id": 5005,
                  "chat_id": CHAT, "duration_seconds": 3600}
        with pytest.raises(PurchaseClaimLost):
            asyncio.run(stack.service.start_purchase(
                ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
                duration_seconds=3600, target=target, order_id="probe-order",
                claim_guard=lambda: False))
        key = moderation_pricing_resource_key(CHAT, 5005, "temp_ban")
        assert stack.shop_store.moderation_reserved_until(
            key, now=int(NOW.timestamp())) is None
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


def test_checkout_failure_after_reservation_releases_it(tmp_path):
    """A failure after reserving must not leave a phantom accumulation term."""
    import asyncio
    from tests.test_shop_moderation_intake import (
        BUYER, CHAT, NOW, _stack)

    stack = _stack(tmp_path, price=0, secret=None)
    key = moderation_pricing_resource_key(CHAT, 5005, "temp_ban")
    try:
        class Port:
            async def remaining(self, **_kwargs):
                from services.shop_context import RestrictionState
                return RestrictionState(
                    indefinite=False, remaining_seconds=0, revision=0)

        stack.service.context_provider._moderation_state_port = Port()

        def _boom(order, context=None):
            # The reservation already exists here; the failure must undo it.
            assert stack.shop_store.moderation_reserved_until(
                key, now=int(NOW.timestamp())) is not None
            raise RuntimeError("preflight_failed")

        stack.service.set_checkout_preflight(_boom)
        target = {"action_key": "temp_ban", "target_user_id": 5005,
                  "chat_id": CHAT, "duration_seconds": 3600}
        with pytest.raises(RuntimeError):
            asyncio.run(stack.service.start_purchase(
                ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
                duration_seconds=3600, target=target,
                order_id="probe-error-order"))
        assert stack.shop_store.moderation_reserved_until(
            key, now=int(NOW.timestamp())) is None
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


def test_accepted_order_keeps_its_reservation_when_repeat_is_refused(tmp_path):
    """An accepted order's reservation must survive a later refused attempt.

    The order key is action-scoped, so the accepted-order guard can match the
    order's real reservation instead of releasing it as if it were foreign.
    """
    import asyncio
    from services.shop_context import RestrictionState
    from services.shop_orders import OrderStatus, PaymentStateError
    from tests.test_shop_moderation_intake import (
        BUYER, CHAT, NOW, _stack)

    stack = _stack(tmp_path, price=0, secret=None)
    key = moderation_pricing_resource_key(CHAT, 5005, "temp_ban")
    now_ts = int(NOW.timestamp())

    class Port:
        async def remaining(self, **_kwargs):
            return RestrictionState(
                indefinite=False, remaining_seconds=0, revision=0)

    stack.service.context_provider._moderation_state_port = Port()
    target = {"action_key": "temp_ban", "target_user_id": 5005,
              "chat_id": CHAT, "duration_seconds": 3600}
    try:
        accepted = asyncio.run(stack.service.start_purchase(
            ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
            duration_seconds=3600, target=target,
            order_id="accepted-order"))
        assert accepted.order.status is OrderStatus.AUTHORIZED_UNPAID
        assert stack.shop_store.moderation_reserved_until(
            key, now=now_ts) is not None

        # Repeating the same order id cannot resume an accepted purchase.  The
        # refusal must not release the reservation that already belongs to it.
        with pytest.raises(PaymentStateError):
            asyncio.run(stack.service.start_purchase(
                ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
                duration_seconds=3600, target=target,
                order_id="accepted-order"))
        assert stack.shop_store.moderation_reserved_until(
            key, now=now_ts) is not None
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


def test_incompatible_existing_order_does_not_reserve_new_target(tmp_path):
    """A refused checkout must not leave a phantom term for its own target.

    A reused order id may already belong to another buyer's accepted purchase;
    the reservation created for the new target must be released without
    touching the accepted target's reservation.
    """
    import asyncio
    from services.shop_context import RestrictionState
    from services.shop_orders import OrderStatus, PaymentStateError
    from tests.test_shop_moderation_intake import (
        BUYER, CHAT, NOW, _stack)

    stack = _stack(tmp_path, price=0, secret=None)
    key_5005 = moderation_pricing_resource_key(CHAT, 5005, "temp_ban")
    key_6006 = moderation_pricing_resource_key(CHAT, 6006, "temp_ban")
    now_ts = int(NOW.timestamp())

    class Port:
        async def remaining(self, **_kwargs):
            return RestrictionState(
                indefinite=False, remaining_seconds=0, revision=0)

    stack.service.context_provider._moderation_state_port = Port()
    target_5005 = {"action_key": "temp_ban", "target_user_id": 5005,
                   "chat_id": CHAT, "duration_seconds": 3600}
    target_6006 = {"action_key": "temp_ban", "target_user_id": 6006,
                   "chat_id": CHAT, "duration_seconds": 3600}
    try:
        accepted = asyncio.run(stack.service.start_purchase(
            ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
            duration_seconds=3600, target=target_5005,
            order_id="shared-order"))
        assert accepted.order.status is OrderStatus.AUTHORIZED_UNPAID
        assert stack.shop_store.moderation_reserved_until(
            key_5005, now=now_ts) is not None

        # Another buyer reuses the accepted order id for a different target.
        with pytest.raises(PaymentStateError):
            asyncio.run(stack.service.start_purchase(
                ProductKey.MODERATION, user_id=BUYER + 1, chat_id=CHAT,
                duration_seconds=3600, target=target_6006,
                order_id="shared-order"))
        assert stack.shop_store.moderation_reserved_until(
            key_6006, now=now_ts) is None
        assert stack.shop_store.moderation_reserved_until(
            key_5005, now=now_ts) is not None

        # Same buyer and order id, different target: the accepted order is not
        # resumable and the reservation made for 6006 must be released.
        with pytest.raises(PaymentStateError):
            asyncio.run(stack.service.start_purchase(
                ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
                duration_seconds=3600, target=target_6006,
                order_id="shared-order"))
        assert stack.shop_store.moderation_reserved_until(
            key_6006, now=now_ts) is None
        assert stack.shop_store.moderation_reserved_until(
            key_5005, now=now_ts) is not None
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


def test_order_cancel_and_expiry_release_reservation(tmp_path):
    """A cancelled or expired invoice can never apply its reserved term."""
    from datetime import timedelta
    from tests.test_shop_moderation_intake import BUYER, CHAT, NOW, _stack

    stack = _stack(tmp_path, price=0, secret=None)
    key = moderation_pricing_resource_key(CHAT, 5005, "temp_ban")
    now_ts = int(NOW.timestamp())
    try:
        draft = stack.orders.create_draft(
            buyer_user_id=BUYER, product_key=ProductKey.MODERATION,
            chat_id=CHAT, now=NOW)
        stack.shop_store.reserve_moderation_restriction(
            key, now_ts + 3600, order_id=draft.order_id, now=now_ts)
        assert stack.shop_store.moderation_reserved_until(
            key, now=now_ts) is not None
        stack.orders.cancel(
            draft.order_id, expected_version=draft.version,
            idempotency_key="probe-cancel", reason="probe", now=NOW)
        assert stack.shop_store.moderation_reserved_until(
            key, now=now_ts) is None

        draft = stack.orders.create_draft(
            buyer_user_id=BUYER, product_key=ProductKey.MODERATION,
            chat_id=CHAT, now=NOW)
        stack.shop_store.reserve_moderation_restriction(
            key, now_ts + 3600, order_id=draft.order_id, now=now_ts)
        quoted = stack.orders.freeze_quote(
            draft.order_id,
            context=OfferContext(
                chat_id=CHAT, viewer=ViewerContext(user_id=BUYER),
                target={"action_key": "temp_ban", "target_user_id": 5005}),
            expected_version=draft.version,
            idempotency_key="probe-quote", duration_seconds=3600, now=NOW,
            catalog=stack.catalog)
        awaiting = stack.orders.begin_checkout(
            quoted.order_id, expected_version=quoted.version,
            idempotency_key="probe-checkout", now=NOW)
        stack.orders.expire_if_due(
            awaiting.order_id, now=NOW + timedelta(minutes=20))
        assert stack.shop_store.moderation_reserved_until(
            key, now=now_ts) is None
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


def test_indefinite_conflict_blocks_only_indefinite_ban_sales():
    conflict = {
        "actions": ["temp_ban"],
        "details": [],
    }
    catalog = _catalog(values=_settings({
        "shop.moderation.indefinite_price_conflict": conflict,
    }))
    indefinite = _offer(catalog, "temp_ban", indefinite=True)
    assert indefinite.can_purchase is False
    assert indefinite.reasons
    # Finite ban sales remain available at the normal rule.
    finite = _offer(catalog, "temp_ban", seconds=WEEK)
    assert finite.can_purchase is True
    assert finite.price_xtr == 1000


# ═══════════════════════════════════════════════════════════════════════
# MODERATION-PRICING-01 follow-up: free_upto for every duration action,
# capability-specific live state, storefront reference grid.
# ═══════════════════════════════════════════════════════════════════════

DURATION_ACTIONS = ("mute", "temp_ban", "media_restrict",
                    "delete_new_messages")


def _free_upto_settings(action: str, seconds: int = DAY):
    return _settings({
        f"shop.moderation.actions.{action}.pricing_mode": "free_upto",
        f"shop.moderation.actions.{action}.free_upto_seconds": seconds,
    })


@pytest.mark.parametrize("action", DURATION_ACTIONS)
def test_free_upto_all_duration_actions_is_inclusive(action):
    catalog = _catalog(values=_free_upto_settings(action))
    for seconds in (HOUR, 6 * HOUR, DAY):
        offer = _offer(catalog, action, seconds=seconds)
        assert offer.can_purchase is True
        assert offer.price_kind == "free"
        assert offer.price_xtr == 0
        assert offer.free_reason == "free_upto"
    # A real tariff beyond the inclusive boundary is charged in full.
    assert _offer(catalog, action, seconds=WEEK).price_xtr == 1000


@pytest.mark.parametrize("action", DURATION_ACTIONS)
def test_free_upto_independent_threshold_no_synthetic_tier(action):
    catalog = _catalog(values=_free_upto_settings(action, 12 * HOUR))
    # 12h is only a price condition; no 12h tariff is invented.
    assert _offer(catalog, action, seconds=HOUR).price_xtr == 0
    assert _offer(catalog, action, seconds=6 * HOUR).price_xtr == 0
    assert _offer(catalog, action, seconds=DAY).price_xtr == 500
    assert catalog.effective(
        ProductKey.MODERATION, action_key=action).tier_for(12 * HOUR) is None


@pytest.mark.parametrize("action", DURATION_ACTIONS)
def test_accumulation_prices_the_additional_term_for_all_actions(action):
    catalog = _catalog(values=_free_upto_settings(action))
    # 0 + 6h <= 24h -> free.
    assert _offer(catalog, action, seconds=6 * HOUR, active=0).price_xtr == 0
    # 20h + 6h = 26h > 24h -> the 6h grid tariff (250), not a 26h price.
    beyond = _offer(catalog, action, seconds=6 * HOUR, active=20 * HOUR)
    assert beyond.price_xtr == 250
    assert beyond.projected_restriction_seconds == 26 * HOUR
    # Exactly at the limit + another term is already beyond.
    assert _offer(catalog, action, seconds=6 * HOUR,
                  active=DAY).price_xtr == 250
    # Unknown live state never becomes free.
    assert _offer(catalog, action, seconds=6 * HOUR,
                  active=None).price_xtr == 250


def test_free_upto_never_frees_an_indefinite_term():
    for action in ("mute", "temp_ban", "media_restrict"):
        catalog = _catalog(values=_free_upto_settings(action))
        offer = _offer(catalog, action, indefinite=True)
        assert offer.indefinite is True
        assert offer.price_xtr == 5000
    # Standing delete-new supports the same explicit indefinite term.
    delete_new = _catalog(values=_free_upto_settings("delete_new_messages"))
    assert _offer(delete_new, "delete_new_messages",
                  indefinite=True).can_purchase is True


def test_free_upto_admin_write_accepts_media_and_delete_new():
    from fastapi import HTTPException

    from services.shop_catalog import (
        moderation_free_upto_key,
        moderation_mode_key,
    )
    from web.api.shop import _moderation_action_write_items

    for action in ("media_restrict", "delete_new_messages"):
        items, removed = _moderation_action_write_items(
            action, {"mode": "free_upto", "free_upto_seconds": 12 * HOUR})
        values = {key: value for key, value, _cat in items}
        assert values[moderation_mode_key(action)] == "free_upto"
        assert values[moderation_free_upto_key(action)] == 12 * HOUR
        with pytest.raises(HTTPException):
            _moderation_action_write_items(
                action, {"mode": "free_upto", "free_upto_seconds": 0})
        with pytest.raises(HTTPException):
            _moderation_action_write_items(
                action, {"mode": "free_upto"})


def test_zero_shared_grid_is_free_for_every_duration_action():
    zero_grid = [
        {"tier_id": "z1", "name": "Час", "duration_seconds": HOUR,
         "price_xtr": 0},
        {"tier_id": "z2", "name": "Сутки", "duration_seconds": DAY,
         "price_xtr": 0},
    ]
    # Explicit zero/empty shared tariffs are free for all duration actions,
    # including media/delete-new; one-shot prices stay independent.
    values = _settings({
        "shop.products.moderation.tiers": zero_grid,
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.media_restrict.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "tiers",
    })
    catalog = _catalog(values=values)
    for action in DURATION_ACTIONS:
        assert _offer(catalog, action, seconds=HOUR).price_xtr == 0
        assert _offer(catalog, action, seconds=DAY).price_xtr == 0
    # A one-shot without its own configured price is free (0) by the
    # owner 2026-12-24 rule: known enabled action without applicable price.
    assert _offer(catalog, "delete_message").can_purchase is True
    assert _offer(catalog, "delete_message").price_xtr == 0


def test_missing_shared_grid_defaults_free_and_free_is_valid():
    values = _settings()
    values.pop("shop.products.moderation.tiers")
    missing = _catalog(values=values)
    # A tier rule without a tariff grid creates no amount/block: known
    # enabled duration actions default to free (0), corrupt grids stay invalid.
    for action in ("mute", "temp_ban"):
        offer = _offer(missing, action, seconds=HOUR)
        assert offer.can_purchase is True
        assert offer.price_kind == "free"
        assert offer.price_xtr == 0
        assert offer.effective.price_state is PriceState.CONFIGURED
        assert offer.effective.pricing_issue is None
    # An explicitly free action does not require any tariff grid and accepts
    # an arbitrary supported term.
    free_media = _offer(missing, "media_restrict", seconds=15 * 60)
    assert free_media.can_purchase is True
    assert free_media.price_kind == "free"
    assert free_media.price_xtr == 0
    # A disabled action is unavailable for another (typed) reason, never free.
    disabled = _offer(missing, "delete_new_messages", seconds=HOUR)
    assert disabled.can_purchase is False
    assert disabled.price_kind == "unavailable"
    unknown = _offer(_catalog(), "teleport", seconds=HOUR)
    assert unknown.can_purchase is False
    assert unknown.price_xtr is None
    assert unknown.effective.pricing_issue == "unknown_action"


def test_disabled_media_and_delete_new_cannot_be_bypassed_by_old_button():
    from services.shop_catalog import UnavailableReason

    values = _settings({
        "shop.moderation.actions.media_restrict.pricing_mode": "disabled",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        # A stale action-level toggle must not resurrect a disabled mode.
        "shop.moderation.actions.media_restrict.enabled": True,
        "shop.moderation.actions.delete_new_messages.enabled": True,
    })
    catalog = _catalog(values=values)
    for action in ("media_restrict", "delete_new_messages"):
        offer = _offer(catalog, action, seconds=HOUR)
        assert offer.can_purchase is False
        assert UnavailableReason.PRODUCT_DISABLED in offer.reasons
    # The product-level switch also still blocks every action.
    off = _catalog(values=_settings({
        "shop.products.moderation.enabled": False,
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": DAY,
    }))
    assert _offer(off, "media_restrict", seconds=HOUR).can_purchase is False


def test_media_and_delete_new_free_upto_chat_inheritance_and_override():
    global_values = _free_upto_settings("media_restrict")
    global_values.update(_free_upto_settings("delete_new_messages"))
    global_catalog = _catalog(chat_id=None, values=global_values)
    chat_a = _catalog(chat_id=-1001, values=global_values)
    chat_b = _catalog(chat_id=-1002, values=global_values, overrides={
        "shop.moderation.actions.media_restrict.pricing_mode": "disabled",
    })
    for action in ("media_restrict", "delete_new_messages"):
        assert _offer(global_catalog, action, seconds=HOUR,
                      chat_id=None).price_xtr == 0
        assert _offer(chat_a, action, seconds=HOUR).price_xtr == 0
    # Chat B overrides only media; chat A and delete-new are unaffected.
    assert _offer(chat_b, "media_restrict", seconds=HOUR,
                  chat_id=-1002).can_purchase is False
    assert _offer(chat_a, "media_restrict", seconds=HOUR).price_xtr == 0
    assert _offer(chat_b, "delete_new_messages", seconds=HOUR,
                  chat_id=-1002).price_xtr == 0


def test_storefront_moderation_reference_grid_and_action_price():
    import asyncio
    from types import SimpleNamespace

    import web.api.shop as shop_api

    catalog = _catalog()

    class Service:
        def __init__(self, cat):
            self.catalog = cat

        async def catalog_for(self, chat_id=None):
            return self.catalog

    def _storefront(cat):
        previous = shop_api.get_shop_service
        shop_api.get_shop_service = lambda: Service(cat)
        try:
            request = SimpleNamespace(
                app=SimpleNamespace(state=SimpleNamespace(cache=None)))
            return asyncio.run(shop_api._catalog_payload(
                request, SimpleNamespace(id=7), -1001))
        finally:
            shop_api.get_shop_service = previous

    payload = _storefront(catalog)
    product = next(item for item in payload["products"]
                   if item["key"] == "moderation")
    # Without an action_key the row is the shared reference grid, not FREE.
    assert product["pricing_mode"] != "free"
    assert product["price_state"] == "configured"
    assert product["price_xtr"] is None
    assert product["requires_action"] is True
    assert len(product["tiers"]) == len(_grid())
    assert [row["duration_seconds"] for row in product["tiers"]] == [
        3600, 21600, 86400, 604800, None]
    assert len(product["moderation"]["shared_tiers"]) == len(_grid())
    long_modes = {row["key"]: row["mode"]
                  for row in product["moderation"]["long_actions"]}
    assert long_modes == {
        "mute": "tiers", "temp_ban": "free_upto",
        "delete_new_messages": "disabled", "media_restrict": "free"}

    # After the action is selected, the catalog resolves its final rule.
    assert _offer(catalog, "mute", seconds=HOUR).price_xtr == 100
    assert _offer(catalog, "temp_ban", seconds=DAY).price_xtr == 0
    assert _offer(catalog, "media_restrict", seconds=WEEK).price_xtr == 0
    assert _offer(catalog, "delete_new_messages",
                  seconds=DAY).can_purchase is False

    # No shared grid and no applicable positive price -> free default, same
    # as the action rows.
    values = _settings()
    values.pop("shop.products.moderation.tiers")
    missing = _storefront(_catalog(values=values))
    missing_product = next(item for item in missing["products"]
                           if item["key"] == "moderation")
    assert missing_product["pricing_mode"] == "free"
    assert missing_product["price_state"] == "configured"
    assert missing_product["price_xtr"] == 0
    assert missing_product["tiers"] == []
    assert missing_product["availability"]["state"] == "available"


def test_admin_overview_shared_tiers_come_from_the_reference_grid():
    """The admin shared grid is the reference, not the first action's row."""
    import asyncio
    from types import SimpleNamespace

    import web.api.shop as shop_api

    values = _settings({
        "shop.moderation.actions.mute.pricing_mode": "free",
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
    })
    catalog = _catalog(values=values)

    class Service:
        orders = None
        context_provider = None
        payload_secret = None
        resolver = None

        async def catalog_for(self, chat_id=None):
            return catalog

    async def _no_actions(*_args, **_kwargs):
        return [], ""

    previous_service = shop_api.get_shop_service
    previous_actions = shop_api._admin_actions
    shop_api.get_shop_service = lambda: Service()
    shop_api._admin_actions = _no_actions
    try:
        request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(cache=None)))
        payload = asyncio.run(shop_api._admin_overview(
            request, SimpleNamespace(id=7), -1001,
            auth={"global": True, "cache": None, "ctx": None,
                  "access": None, "chat_id": -1001}))
    finally:
        shop_api.get_shop_service = previous_service
        shop_api._admin_actions = previous_actions
    product = next(item for item in payload["products"]
                   if item["key"] == "moderation")
    # The first action (mute) is free with no tiers; the reference grid must
    # still expose the real shared tariffs.
    assert len(product["moderation"]["shared_tiers"]) == len(_grid())
    assert [row["duration_seconds"]
            for row in product["moderation"]["shared_tiers"]] == [
        3600, 21600, 86400, 604800, None]


def test_reference_row_without_a_grid_is_free_by_default():
    from web.api.shop import _price_label, _storefront_price_label

    values = _settings()
    values.pop("shop.products.moderation.tiers")
    catalog = _catalog(values=values)
    reference = catalog.effective(ProductKey.MODERATION)
    assert reference.price_state is PriceState.CONFIGURED
    assert reference.price_xtr == 0
    assert reference.pricing_mode is PricingMode.FREE
    assert _price_label(reference) == "Бесплатно"
    assert _storefront_price_label(reference) == "Бесплатно"
    # A concrete duration action without the shared grid follows the same rule.
    action = catalog.effective(ProductKey.MODERATION, action_key="mute")
    assert _price_label(action) == "Бесплатно"
    assert _storefront_price_label(action) == "Бесплатно"


def test_moderation_state_port_is_capability_specific(tmp_path):
    import asyncio

    from services import moderation_interaction as interaction
    from services import shop_moderation_intent as intent_mod
    from services.database import DatabaseService
    from services.shop_context import (
        RestrictionState,
        TelegramModerationStatePort,
        ViewerContext as ContextViewer,  # noqa: F401 — namespace parity
    )
    from services.shop_store import SQLiteShopStore
    from services.shop_votes import (
        ModerationRule,
        RULE_ACTIVE,
        ShopVoteStore,
    )

    now = 1_800_000_000
    chat, user = -1001, 42
    path = str(tmp_path / "state.db")

    async def main():
        db = DatabaseService(path)
        await db.initialize()
        store = SQLiteShopStore(path)
        vote_store = ShopVoteStore(path)
        try:
            # The real production delete-new effect is a standing rule in
            # ``shop_moderation_rules`` (created by the vote lifecycle), not a
            # fabricated obligation effect.  Create it through the existing
            # store so the port is checked against the real source.
            assert vote_store.create_rule(ModerationRule(
                rule_id="rule-dn", vote_id="vote-dn", order_id="order-dn",
                grant_id="grant-dn", chat_id=chat, target_user_id=user,
                cadence=1, state=RULE_ACTIVE, activated_at=now,
                expires_at=now + 5 * HOUR, match_media=""))

            port = TelegramModerationStatePort(None, db, store,
                                               rule_store=vote_store)

            # delete_new reads its own active standing rule term.
            dn = await port.remaining(chat_id=chat, user_id=user,
                                      capability="delete_new_messages",
                                      now=now)
            assert dn == RestrictionState(False, 5 * HOUR, now + 5 * HOUR)
            # A rule whose real expiry passed is not a free-upto term.
            expired = await port.remaining(
                chat_id=chat, user_id=user,
                capability="delete_new_messages", now=now + 6 * HOUR)
            assert expired == RestrictionState(False, 0, now + 5 * HOUR)

            # A mute reservation must not inflate delete-new or media.
            store.reserve_moderation_restriction(
                moderation_pricing_resource_key(chat, user, "mute"),
                now + 12 * HOUR, order_id="mute-order", now=now)
            dn = await port.remaining(chat_id=chat, user_id=user,
                                      capability="delete_new_messages",
                                      now=now)
            assert dn.remaining_seconds == 5 * HOUR
            # The action-scoped reservation of the same action is folded in.
            store.reserve_moderation_restriction(
                moderation_pricing_resource_key(
                    chat, user, "delete_new_messages"),
                now + 8 * HOUR, order_id="dn-order", now=now)
            dn = await port.remaining(chat_id=chat, user_id=user,
                                      capability="delete_new_messages",
                                      now=now)
            assert dn.remaining_seconds == 8 * HOUR

            def media_state(**overrides):
                values = dict(
                    member=True, muted=False, banned=False,
                    send_permissions={
                        "can_send_messages": True,
                        "can_send_photos": False,
                        "can_send_videos": False,
                        "can_send_documents": False,
                        "can_send_audios": False,
                        "can_send_video_notes": False,
                        "can_send_voice_notes": False,
                        "can_send_other_messages": False,
                    },
                    restricted=True,
                    restriction_until=now + 3 * HOUR,
                )
                values.update(overrides)
                return interaction.ModerationState(**values)

            original = intent_mod.read_moderation_state

            async def fake_read(bot, **_kwargs):
                return media_state()

            intent_mod.read_moderation_state = fake_read
            try:
                media = await port.remaining(chat_id=chat, user_id=user,
                                             capability="media_restrict",
                                             now=now)
                # Media uses its own finite term, never the delete-new 5h/8h.
                assert media == RestrictionState(False, 3 * HOUR,
                                                 now + 3 * HOUR)
                # A full mute is another action: its term is never reused.
                intent_mod.read_moderation_state = (
                    lambda bot, **kw: _async_return(media_state(
                        muted=True, mute_until=now + 20 * HOUR,
                        send_permissions={"can_send_messages": False})))
                muted = await port.remaining(chat_id=chat, user_id=user,
                                             capability="media_restrict",
                                             now=now)
                assert muted is None
                # An ordinary member has no media restriction of its own.
                intent_mod.read_moderation_state = (
                    lambda bot, **kw: _async_return(media_state(
                        restricted=False, send_permissions={
                            "can_send_messages": True,
                            "can_send_photos": True})))
                absent = await port.remaining(chat_id=chat, user_id=user,
                                              capability="media_restrict",
                                              now=now)
                assert absent.remaining_seconds == 0
                assert absent.indefinite is False
                # An unreadable media state is unknown, never free.
                intent_mod.read_moderation_state = _raise_async
                unknown = await port.remaining(chat_id=chat, user_id=user,
                                               capability="media_restrict",
                                               now=now)
                assert unknown is None
            finally:
                intent_mod.read_moderation_state = original

            # An unknown capability is not treated as ban.
            assert await port.remaining(chat_id=chat, user_id=user,
                                        capability="teleport",
                                        now=now) is None
        finally:
            vote_store.close()
            store.close()
            await db.close()

    asyncio.run(main())


async def _async_return(value):
    return value


async def _raise_async(*_args, **_kwargs):
    raise RuntimeError("state unavailable")


def test_provider_maps_each_duration_action_to_its_own_capability():
    import asyncio
    from datetime import datetime, timezone

    from services.shop_context import (
        AccessSnapshot,
        RestrictionState,
        ShopContextProvider,
        SlotState,
    )

    calls: list[str] = []

    class Port:
        async def remaining(self, *, capability, **_kwargs):
            calls.append(capability)
            return RestrictionState(False, 3600, 123)

    class Access:
        async def snapshot(self, user_id, chat_id):
            return AccessSnapshot(True, ViewerContext(user_id=user_id))

    class Slots:
        async def slot_state(self, **_kwargs):
            return SlotState(True)

    class Votes:
        async def available(self, _chat_id):
            return True

    class Effects:
        def available(self, _product):
            return True

    provider = ShopContextProvider(
        catalog=_catalog(), access_port=Access(), slot_port=Slots(),
        vote_port=Votes(), effects=Effects(), moderation_state_port=Port(),
        now_fn=lambda: datetime(2026, 12, 10, tzinfo=timezone.utc))

    async def main():
        for action in DURATION_ACTIONS:
            context = await provider.context_for_offer(
                ProductKey.MODERATION, user_id=7, chat_id=-1001,
                duration_seconds=HOUR,
                target={"action_key": action, "target_user_id": 42})
            assert context.moderation_remaining_seconds == 3600
        # One-shot actions never read a duration state.
        context = await provider.context_for_offer(
            ProductKey.MODERATION, user_id=7, chat_id=-1001,
            target={"action_key": "kick", "target_user_id": 42})
        assert context.moderation_remaining_seconds is None

    asyncio.run(main())
    assert calls == ["mute", "ban", "media_restrict",
                     "delete_new_messages"]


def test_admin_moderation_toggle_does_not_change_price_or_grant_bypass():
    from services.shop_catalog import AuthorizationSource

    off = _catalog()
    on = _catalog(values=_settings({
        "shop.moderation.allow_admin_moderation": True,
    }))
    for action, seconds in (("mute", HOUR), ("temp_ban", DAY),
                            ("media_restrict", WEEK)):
        assert _offer(off, action, seconds=seconds).price_xtr == \
            _offer(on, action, seconds=seconds).price_xtr

    # A Telegram chat admin title is not the owner-free privilege.
    local_admin = ViewerContext(user_id=7, is_chat_admin=True)
    local = _offer(on, "mute", seconds=DAY, viewer=local_admin)
    assert local.price_xtr == 500
    assert local.authorization_options == (AuthorizationSource.STARS,)

    owner = ViewerContext(user_id=7, is_global_admin=True,
                          global_admin_acl=True)
    owner_offer = _offer(on, "mute", seconds=DAY, viewer=owner)
    assert owner_offer.price_xtr == 0
    assert owner_offer.authorization_options == (
        AuthorizationSource.ADMIN_BYPASS,)

    # A title without the effective ACL never becomes a bypass.
    titled = ViewerContext(user_id=7, is_global_admin=True,
                           global_admin_acl=False)
    assert _offer(on, "mute", seconds=DAY, viewer=titled).price_xtr == 500


def test_impossible_admin_target_is_not_sold():
    import asyncio

    from services import shop_moderation_intent as moderation
    from tests.test_moderation_admin_rights_01 import (
        BOT_ID as ADMIN_BOT_ID,
        BUYER as ADMIN_BUYER,
        CHAT as ADMIN_CHAT,
        OWNER as ADMIN_OWNER,
        TARGET as ADMIN_TARGET,
        VirtualTelegram,
    )

    async def main():
        bot = VirtualTelegram()
        bot.seed_admin(can_be_edited=False)
        immutable = await moderation.verify_target(
            bot, chat_id=ADMIN_CHAT, user_id=ADMIN_TARGET,
            needs_restrict=True, needs_delete=False,
            buyer_user_id=ADMIN_BUYER, capability="mute",
            allow_admin_moderation=True)
        assert immutable.ok is False
        assert immutable.reason == "target_admin_immutable"
        owner = await moderation.verify_target(
            bot, chat_id=ADMIN_CHAT, user_id=ADMIN_OWNER,
            needs_restrict=True, needs_delete=False,
            buyer_user_id=ADMIN_BUYER, capability="mute",
            allow_admin_moderation=True)
        assert owner.ok is False and owner.reason == "target_protected"
        own_bot = await moderation.verify_target(
            bot, chat_id=ADMIN_CHAT, user_id=ADMIN_BOT_ID,
            needs_restrict=True, needs_delete=False,
            buyer_user_id=ADMIN_BUYER, capability="mute",
            allow_admin_moderation=True)
        assert own_bot.ok is False and own_bot.reason == "target_own_bot"

    asyncio.run(main())


def test_delete_new_reservation_is_action_scoped_and_serialized(tmp_path):
    """The existing commerce reservation now runs for every duration action."""
    from types import SimpleNamespace

    from services.shop_catalog import (
        PRODUCT_SPECS,
        OfferChanged,
    )
    from tests.test_shop_moderation_intake import BUYER, CHAT, NOW, _stack

    stack = _stack(tmp_path, price=0, secret=None)
    service = stack.service
    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    try:
        offer = SimpleNamespace(indefinite=False, duration_seconds=HOUR)
        context = SimpleNamespace(
            chat_id=CHAT,
            target={"action_key": "delete_new_messages",
                    "target_user_id": 5005},
            moderation_remaining_seconds=2 * HOUR,
            moderation_restriction_indefinite=False,
        )
        key = service._reserve_moderation_restriction(
            spec=spec, context=context, offer=offer,
            order_id="dn-first", now=NOW)
        assert key == moderation_pricing_resource_key(
            CHAT, 5005, "delete_new_messages")
        now_ts = int(NOW.timestamp())
        assert stack.shop_store.moderation_reserved_until(
            key, now=now_ts) == now_ts + 3 * HOUR
        # Another action's reservation key is independent.
        mute_key = moderation_pricing_resource_key(CHAT, 5005, "mute")
        assert stack.shop_store.moderation_reserved_until(
            mute_key, now=now_ts) is None
        # A concurrent confirmation from the same stale remaining value is
        # refused instead of buying a second free/extended term.
        with pytest.raises(OfferChanged):
            service._reserve_moderation_restriction(
                spec=spec, context=context, offer=offer,
                order_id="dn-second", now=NOW)
        # Releasing the first checkout reservation frees the resource.
        service._release_moderation_reservation(
            "dn-first", resource_key=key)
        assert stack.shop_store.moderation_reserved_until(
            key, now=now_ts) is None
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


@pytest.mark.parametrize("action", ("media_restrict", "delete_new_messages"))
def test_four_modes_apply_to_media_and_delete_new(action):
    """All four duration modes are available for every real long action."""
    tiers = _catalog(values=_settings({
        f"shop.moderation.actions.{action}.pricing_mode": "tiers",
    }))
    assert _offer(tiers, action, seconds=HOUR).price_xtr == 100
    assert _offer(tiers, action, seconds=DAY).price_xtr == 500

    free = _catalog(values=_settings({
        f"shop.moderation.actions.{action}.pricing_mode": "free",
    }))
    assert _offer(free, action, seconds=HOUR).price_xtr == 0
    assert _offer(free, action, seconds=WEEK).price_xtr == 0

    free_upto = _catalog(values=_free_upto_settings(action, DAY))
    assert _offer(free_upto, action, seconds=DAY).price_xtr == 0
    assert _offer(free_upto, action, seconds=WEEK).price_xtr == 1000

    disabled = _catalog(values=_settings({
        f"shop.moderation.actions.{action}.pricing_mode": "disabled",
    }))
    assert _offer(disabled, action, seconds=HOUR).can_purchase is False
