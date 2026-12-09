"""MODERATION-PRICING-ARCH-01 deterministic acceptance (owner §25/§26).

Expected prices are written independently here, not copied from the resolver.
"""
from __future__ import annotations

import pytest

from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    PriceState,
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


def test_missing_one_shot_price_is_not_free_and_explicit_zero_is():
    missing = _catalog()
    assert missing.effective(
        ProductKey.MODERATION, action_key="delete_message").pricing_issue \
        == "action_price_missing"
    assert _offer(missing, "delete_message").can_purchase is False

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


def test_missing_one_shot_price_is_not_saved_as_free():
    from web.api.shop import CatalogUpdateRequest, _moderation_write_plan
    from services.shop_catalog import PRODUCT_SPECS

    values = _settings()
    values.pop("shop.moderation.actions.kick.price_xtr", None)
    catalog = _catalog(values=values)
    body = CatalogUpdateRequest(
        action_pricing={"kick": {"enabled": True}})
    with pytest.raises(Exception):
        _moderation_write_plan(
            PRODUCT_SPECS[ProductKey.MODERATION], body, chat_id=None,
            catalog=catalog)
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
    assert "shop.moderation.actions.mute.enabled" in removed
    preview = catalog.preview_with(items, frozenset(removed))
    assert _offer(preview, "mute", seconds=HOUR).can_purchase is True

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
    key = moderation_pricing_resource_key(-1001, 42)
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
        key = moderation_pricing_resource_key(CHAT, 5005)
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
    key = moderation_pricing_resource_key(CHAT, 5005)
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
    key_5005 = moderation_pricing_resource_key(CHAT, 5005)
    key_6006 = moderation_pricing_resource_key(CHAT, 6006)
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
    key = moderation_pricing_resource_key(CHAT, 5005)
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
