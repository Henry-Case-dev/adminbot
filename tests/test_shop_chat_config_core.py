"""SHOP-CHAT-CONFIG-CORE-01 contract tests (RED-first around observed defects).

These tests exercise the real catalog/resolver semantics; no production access.
"""
from __future__ import annotations

import json

import pytest

from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    PRODUCT_SPECS,
    PriceState,
    ProductKey,
    ProductScope,
    ShopCatalog,
    UnavailableReason,
    UnscopedShopCatalogError,
    ViewerContext,
    action_supports_indefinite,
    canonicalize_tiers,
)
from services.shop_config import (
    MIGRATION_APPLIED_STATES,
    ShopConfigResolver,
    ShopScope,
)
from services.shop_config_migrations import (
    MIGRATION_MARKER_KEY,
    TARGET_CHAT_ID,
    compute_source_fingerprint,
    plan_shop_pricing_migration,
    run_shop_pricing_migration,
)
from tests.support.shop_catalog_factory import (
    test_catalog as make_catalog,
    test_scope as make_scope,
)


GLOBAL_PAID = {
    "shop.products.moderation.price_xtr": 1000,
    "shop.products.moderation.tiers": [
        {"duration_seconds": 3600, "price_xtr": 250,
         "label": "РџРµСЂРµРІРµСЃС‚Рё РґСѓС…"},
        {"duration_seconds": 18000, "price_xtr": 500,
         "label": "РџРѕС‚СЂРѕРіР°С‚СЊ С‚СЂР°РІСѓ"},
        {"duration_seconds": 43200, "price_xtr": 750,
         "label": "РќРµР±РѕР»СЊС€РѕР№ СЂР°СЃС‡РёР»Р»"},
        {"duration_seconds": 86400, "price_xtr": 1000,
         "label": "Р”РµС‚РѕРєСЃ"},
    ],
}


def test_shop_catalog_requires_explicit_scope():
    with pytest.raises(UnscopedShopCatalogError):
        ShopCatalog()
    # MappingSettings is the explicit test/legacy adapter; production modules
    # are checked by the AST test and may not use it.
    assert make_catalog({}).effective(ProductKey.MODERATION).price_state


def test_chat_tiers_override_global_and_do_not_add_base_price():
    global_catalog = make_catalog(GLOBAL_PAID)
    assert global_catalog.price_for_duration(ProductKey.MODERATION, 3600) == 250

    chat = make_catalog(
        GLOBAL_PAID,
        chat_id=-100,
        overrides={
            "shop.products.moderation.pricing_mode": "tiers",
            "shop.products.moderation.tiers": [
                {"duration_seconds": 3600, "price_xtr": 40,
                 "label": "Р§Р°СЃ"},
                {"duration_seconds": 7200, "price_xtr": 70,
                 "label": "Р”РІР° С‡Р°СЃР°"},
            ],
        },
    )
    effective = chat.effective(ProductKey.MODERATION)
    assert effective.pricing_mode.value == "tiers"
    assert effective.pricing_source.value == "chat_product"
    assert chat.price_for_duration(ProductKey.MODERATION, 3600) == 40
    assert chat.price_for_duration(ProductKey.MODERATION, 7200) == 70
    # No base-price add-on and no fallback to a global tariff.
    assert chat.price_for_duration(ProductKey.MODERATION, 18000) is None
    # Global catalog is unchanged by the chat override.
    assert global_catalog.price_for_duration(ProductKey.MODERATION, 3600) == 250


def test_free_is_explicit_and_inherit_is_not_free():
    explicit_global = {
        **GLOBAL_PAID,
        "shop.products.moderation.pricing_mode": "tiers",
    }
    chat_free = make_catalog(
        explicit_global, chat_id=-100,
        overrides={"shop.products.moderation.pricing_mode": "free"})
    effective = chat_free.effective(ProductKey.MODERATION)
    assert effective.pricing_mode.value == "free"
    assert effective.price_state is PriceState.CONFIGURED
    assert effective.price_xtr == 0

    inherited = make_catalog(explicit_global, chat_id=-100)
    assert inherited.effective(ProductKey.MODERATION).pricing_source.value == "global_product"
    assert inherited.price_for_duration(ProductKey.MODERATION, 3600) == 250

    explicit_inherit = make_catalog(
        explicit_global, chat_id=-100,
        overrides={"shop.products.moderation.pricing_mode": "inherit"})
    assert explicit_inherit.price_for_duration(
        ProductKey.MODERATION, 3600) == 250


@pytest.mark.parametrize("overrides", [
    {"shop.products.moderation.pricing_mode": "fixed"},
    {"shop.products.moderation.pricing_mode": "tiers"},
    {"shop.products.moderation.pricing_mode": "tiers",
     "shop.products.moderation.tiers": []},
    {"shop.products.moderation.pricing_mode": "bogus"},
])
def test_invalid_is_never_free(overrides):
    catalog = make_catalog(GLOBAL_PAID, chat_id=-100, overrides=overrides)
    effective = catalog.effective(ProductKey.MODERATION)
    assert effective.price_state is PriceState.INVALID
    assert effective.price_xtr is None
    assert effective.pricing_issue
    assert catalog.price_for_duration(ProductKey.MODERATION, 3600) is None


def test_explicit_zero_fixed_price_is_free_not_unavailable():
    # Owner 2026-12-09: an explicitly saved 0 is a free product, not a corrupt
    # paid price. A truly missing price or a negative one stays invalid.
    catalog = make_catalog(
        GLOBAL_PAID, chat_id=-100,
        overrides={"shop.products.moderation.pricing_mode": "fixed",
                   "shop.products.moderation.price_xtr": 0})
    effective = catalog.effective(ProductKey.MODERATION)
    assert effective.price_state is PriceState.CONFIGURED
    assert effective.price_xtr == 0

    negative = make_catalog(
        GLOBAL_PAID, chat_id=-100,
        overrides={"shop.products.moderation.pricing_mode": "fixed",
                   "shop.products.moderation.price_xtr": -5})
    assert negative.effective(ProductKey.MODERATION).price_state \
        is PriceState.INVALID


def test_enabled_is_an_independent_axis_with_local_precedence():
    catalog = make_catalog(
        {**GLOBAL_PAID, "shop.products.moderation.enabled": True},
        chat_id=-100,
        overrides={
            "shop.products.moderation.pricing_mode": "free",
            "shop.products.moderation.enabled": False,
        },
    )
    effective = catalog.effective(ProductKey.MODERATION)
    assert effective.price_state is PriceState.CONFIGURED
    assert effective.price_xtr == 0
    assert effective.enabled is False
    assert effective.enabled_source.value == "chat_product"


def test_action_level_price_precedence_and_fixed_only_compatibility():
    catalog = make_catalog(
        GLOBAL_PAID, chat_id=-100,
        overrides={
            "shop.products.moderation.pricing_mode": "tiers",
            "shop.products.moderation.tiers": [
                {"duration_seconds": 3600, "price_xtr": 300}],
            "shop.moderation.actions.kick.pricing_mode": "fixed",
            "shop.moderation.actions.kick.price_xtr": 45,
        },
    )
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 45
    assert kick.pricing_source.value == "chat_action"

    # Duration action inherits the local product tiers.
    mute = catalog.effective(ProductKey.MODERATION, action_key="mute")
    assert mute.pricing_source.value == "chat_product"
    assert catalog.price_for_duration(
        ProductKey.MODERATION, 3600, action_key="mute") == 300

    # Permanent ban is the indefinite variant of ban: it uses the same ban
    # rule and the shared grid, never a separate fixed price source.
    permanent = catalog.effective(ProductKey.MODERATION,
                                  action_key="permanent_ban")
    assert permanent.price_state is PriceState.CONFIGURED
    assert permanent.action_key == "temp_ban"
    assert permanent.indefinite_tier is None
    assert catalog.price_for_duration(
        ProductKey.MODERATION, 3600, action_key="permanent_ban") == 300

    # A grid without an indefinite tariff keeps permanent ban unavailable as
    # a term; it is not an independently priced one-shot action.
    no_fixed = make_catalog(
        {"shop.products.moderation.pricing_mode": "tiers",
         "shop.products.moderation.tiers": [
             {"duration_seconds": 3600, "price_xtr": 250}]},
        chat_id=-100)
    bare = no_fixed.effective(ProductKey.MODERATION,
                              action_key="permanent_ban")
    assert bare.price_state is PriceState.CONFIGURED
    assert bare.indefinite_tier is None
    assert bare.pricing_issue is None


def test_revision_is_isolated_between_chats():
    overrides_a = {
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 10,
    }
    overrides_b = {
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 20,
    }
    catalog_a = make_catalog(GLOBAL_PAID, chat_id=-100,
                             overrides=overrides_a)
    catalog_b = make_catalog(GLOBAL_PAID, chat_id=-200,
                             overrides=overrides_b)
    catalog_a2 = make_catalog(
        {**GLOBAL_PAID, "shop.products.moderation.price_xtr": 9999},
        chat_id=-100, overrides=overrides_a)

    assert catalog_a.effective(ProductKey.MODERATION).revision == \
        catalog_a2.effective(ProductKey.MODERATION).revision
    assert catalog_a.effective(ProductKey.MODERATION).revision != \
        catalog_b.effective(ProductKey.MODERATION).revision


def _personality_context(chat_id: int) -> OfferContext:
    return OfferContext(
        chat_id=chat_id,
        viewer=ViewerContext(user_id=42),
        target={"text": "РІСЂРµРјРµРЅРЅР°СЏ Р»РёС‡РЅРѕСЃС‚СЊ"},
    )


def test_quote_freezes_chat_price_and_commerce_scope():
    catalog = make_catalog(
        {"shop.products.personality.price_xtr": 50},
        chat_id=-100,
        overrides={"shop.products.personality.pricing_mode": "fixed",
                   "shop.products.personality.price_xtr": 25},
    )
    context = _personality_context(-100)
    quote = catalog.build_quote(ProductKey.PERSONALITY, context,
                                buyer_user_id=42, duration_seconds=3600)
    assert quote.list_price_xtr == 25
    assert quote.actual_price_xtr == 25
    assert quote.commerce_chat_id == -100
    assert quote.terms["pricing"]["mode"] == "fixed"
    assert quote.terms["pricing"]["source"] == "chat_product"
    assert quote.terms["commerce_chat_id"] == -100

    other = make_catalog({}, chat_id=-200)
    with pytest.raises(Exception):
        other.quote_freshness(quote)


def test_migration_plan_moves_main_chat_and_blocks_unattributed_paid():
    global_values = {
        **GLOBAL_PAID,
        "shop.products.moderation.enabled": True,
        "shop.products.personality.price_xtr": 80,
        "shop.products.personality.tiers": None,
    }
    fingerprint = compute_source_fingerprint(global_values)
    plan = plan_shop_pricing_migration(
        global_values=global_values,
        chat_roots={},
        expected_fingerprint=fingerprint,
        test_chat_id=-1005778012842,
    )
    assert plan.state == "blocked_unattributed_paid"
    blocked = {item["product"] for item in plan.report["blocked_products"]}
    assert "personality" in blocked
    assert "moderation" not in blocked

    patch = plan.chat_patch[TARGET_CHAT_ID]
    assert patch["shop.products.moderation.pricing_mode"] == "tiers"
    migrated_tiers = patch["shop.products.moderation.tiers"]
    # Additive legacy migration (owner 2026-12-05): same rows and exact
    # price/duration/label are preserved, plus deterministic ids, explicit
    # order and canonical name. No owner preset is invented in code.
    assert len(migrated_tiers) == len(
        GLOBAL_PAID["shop.products.moderation.tiers"])
    for index, (before, after) in enumerate(zip(
            GLOBAL_PAID["shop.products.moderation.tiers"], migrated_tiers)):
        assert after["duration_seconds"] == before["duration_seconds"]
        assert after["price_xtr"] == before["price_xtr"]
        assert after["label"] == before["label"]
        assert after["tier_id"]
        assert after["order"] == index
    assert len({tier["tier_id"] for tier in migrated_tiers}) == len(
        migrated_tiers)
    # Exact inactive saved base price is preserved, not used as add-on.
    assert patch["shop.products.moderation.price_xtr"] == 1000
    # COMMERCIAL-PATH-PARITY-01 (owner 2026-12-10 §5/§6): a duration grid is
    # not a one-shot price. The old migration snapshotted the default mute tier
    # (zero in production) into an explicit free kick; that created the
    # 2026-12-09 free paid-kick incident. A fixed-only action now requires an
    # explicit action price and is never derived from a grid.
    assert "shop.moderation.actions.kick.pricing_mode" not in patch
    assert "shop.moderation.actions.kick.price_xtr" not in patch
    assert "shop.moderation.actions.delete_message.pricing_mode" not in patch
    assert set(plan.report["products"]["moderation"]
               ["requires_configuration"]) >= {
        "kick", "delete_message", "unmute", "unban", "media_allow"}

    # Global moderation becomes explicitly free; old code must not charge
    # В«РўРµСЃС‚РѕРІР°СЏВ» after a rollback.
    assert plan.global_updates["shop.products.moderation.pricing_mode"] == "free"
    assert plan.global_updates["shop.products.moderation.price_xtr"] == 0
    assert plan.global_updates["shop.products.moderation.tiers"] is None
    assert plan.report["test_chat_local_shop_keys"] == []


def test_migration_fingerprint_mismatch_is_fail_closed():
    plan = plan_shop_pricing_migration(
        global_values=GLOBAL_PAID,
        chat_roots={},
        expected_fingerprint="deadbeef",
        test_chat_id=-1,
    )
    assert plan.state == "blocked_source_mismatch"
    assert plan.set_marker is False
    assert plan.chat_patch == {}
    assert plan.global_updates == {}


def test_migration_blocks_test_chat_local_shop_keys():
    fingerprint = compute_source_fingerprint(GLOBAL_PAID)
    plan = plan_shop_pricing_migration(
        global_values=GLOBAL_PAID,
        chat_roots={-1005778012842: {
            "overrides": {"shop.products.moderation.price_xtr": 1}}},
        expected_fingerprint=fingerprint,
        test_chat_id=-1005778012842,
    )
    assert plan.state == "blocked_test_chat_local_shop"
    assert plan.chat_patch == {}
    assert plan.report["test_chat_local_shop_keys"]


def test_migration_attribution_moves_paid_product_and_preserves_other_data():
    global_values = {
        **GLOBAL_PAID,
        "shop.products.moderation.enabled": True,
        "shop.products.avatar.price_xtr": 80,
    }
    fingerprint = compute_source_fingerprint(global_values)
    plan = plan_shop_pricing_migration(
        global_values=global_values,
        chat_roots={TARGET_CHAT_ID: {"overrides": {
            "memory.dream_enabled": False}}},
        expected_fingerprint=fingerprint,
        attributions={"avatar": {"product": "avatar",
                                 "target_chat_id": TARGET_CHAT_ID}},
        test_chat_id=-1005778012842,
    )
    assert plan.state == "applied"
    patch = plan.chat_patch[TARGET_CHAT_ID]
    assert patch["shop.products.avatar.pricing_mode"] == "fixed"
    assert patch["shop.products.avatar.price_xtr"] == 80
    # Unrelated existing chat override is preserved by merge semantics.
    assert patch["memory.dream_enabled"] is False
    assert plan.global_updates["shop.products.avatar.pricing_mode"] == "free"
    assert plan.global_updates["shop.products.avatar.price_xtr"] == 0


def test_resolver_reads_chat_overrides_once_and_isolates_chats():
    import asyncio

    roots = {
        -100: ({"overrides": {
            "shop.products.moderation.pricing_mode": "fixed",
            "shop.products.moderation.price_xtr": 7}}, "t1", True),
        -200: ({"overrides": {
            "shop.products.moderation.pricing_mode": "free"}}, "t2", True),
    }
    calls = []

    async def reader(chat_id):
        calls.append(chat_id)
        return roots[int(chat_id)]

    async def scenario():
        resolver = ShopConfigResolver(
            settings=MappingSettings(GLOBAL_PAID), chat_params_reader=reader)
        a = await resolver.catalog(-100)
        b = await resolver.catalog(-200)
        assert a.price_for_duration(ProductKey.MODERATION, 3600) == 7
        # Production resolver requires the mandatory pricing migration before
        # authorizing free use: an unmarked scope is fail-closed.
        b_eff = b.effective(ProductKey.MODERATION)
        assert b_eff.price_xtr is None
        assert b_eff.pricing_issue == "config_pending_migration"
        assert calls == [-100, -200]

        # The production resolver refuses an unmarked paid legacy moderation
        # instead of leaking it into every chat before migration.
        global_catalog = resolver.catalog_for(resolver.scope_global())
        pending = global_catalog.effective(ProductKey.MODERATION)
        assert pending.price_state is PriceState.INVALID
        assert pending.pricing_issue == "config_pending_migration"

    asyncio.run(scenario())


def test_global_marker_turns_legacy_off_and_missing_mode_to_default_free():
    marker = {"state": "applied", "version": 1, "blocked_products": []}
    values = {
        "shop.products.moderation.pricing_mode": "free",
        "shop.products.moderation.price_xtr": 1000,
        "shop.products.moderation.tiers": GLOBAL_PAID[
            "shop.products.moderation.tiers"],
        "shop.pricing.migration_2026_12_05": marker,
        "shop.products.personality.price_xtr": 500,
    }
    catalog = make_catalog(values, migration_state="applied")
    moderation = catalog.effective(ProductKey.MODERATION)
    assert moderation.pricing_mode.value == "free"
    assert moderation.price_xtr == 0
    # No explicit mode for personality after the marker: legacy keys are not a
    # runtime price source; the explicit code default is free.
    personality = catalog.effective(ProductKey.PERSONALITY)
    assert personality.price_state is PriceState.CONFIGURED
    assert personality.price_xtr == 0
    assert personality.pricing_source.value == "default_free"


def test_blocked_product_fails_closed_until_local_override():
    marker = {"state": "blocked_unattributed_paid", "version": 1,
              "blocked_products": ["personality"]}
    catalog = make_catalog(
        {"shop.products.personality.price_xtr": 80,
         "shop.pricing.migration_2026_12_05": marker},
        migration_state="blocked_unattributed_paid",
        migration_blocked=("personality",),
    )
    blocked = catalog.effective(ProductKey.PERSONALITY)
    assert blocked.price_state is PriceState.INVALID
    assert blocked.pricing_issue == "config_pending_migration"

    local = make_catalog(
        {"shop.products.personality.price_xtr": 80,
         "shop.pricing.migration_2026_12_05": marker},
        chat_id=-100,
        overrides={"shop.products.personality.pricing_mode": "free"},
        migration_state="blocked_unattributed_paid",
        migration_blocked=("personality",),
    )
    assert local.effective(ProductKey.PERSONALITY).price_xtr == 0


class _AsyncpgDataError(Exception):
    """Аналог asyncpg.exceptions.DataError (BIGINT-параметр)."""


class _FakeTxn:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _StrictMigrationConn:
    """PG-фейк со СТРОГОЙ проверкой типов, как asyncpg.

    ``chat_lore_history.changed_by`` — BIGINT: строка даёт DataError и
    откатывает всю миграцию. Тест должен ловить это так же, как production,
    а не молча принимать любой аргумент.
    """

    def __init__(self, settings, profiles):
        self._settings = settings
        self._profiles = profiles
        self.executed = []
        self.history = []
        self.marker = None

    def transaction(self):
        return _FakeTxn()

    async def fetchrow(self, sql, *args):
        if "FROM bot_settings WHERE key = $1" in sql:
            return self.marker
        if "FOR UPDATE" in sql:
            chat_id = int(args[0])
            return next((row for row in self._profiles
                         if int(row["chat_id"]) == chat_id), None)
        return None

    async def fetch(self, sql, *args):
        if "FROM bot_settings" in sql:
            keys = set(args[0]) if args else set()
            return [{"key": key, "value": value}
                    for key, value in self._settings.items() if key in keys]
        if "FROM chat_profiles" in sql:
            return self._profiles
        return []

    async def execute(self, sql, *args):
        self.executed.append((sql, args))
        if "INSERT INTO chat_lore_history" in sql:
            # SQL: VALUES ($1, 'chat_params', $2, $3, $4) → changed_by=$2.
            changed_by = args[1]
            if changed_by is not None and not (
                    isinstance(changed_by, int)
                    and not isinstance(changed_by, bool)):
                raise _AsyncpgDataError(
                    f"invalid input for query argument $2: {changed_by!r} "
                    "('str' object cannot be interpreted as an integer)")
            self.history.append({
                "chat_id": int(args[0]), "field": "chat_params",
                "changed_by": changed_by,
                "old_value": args[2], "new_value": args[3]})
            return "INSERT 0 1"
        return "OK"


class _Acquire:
    def __init__(self, conn):
        self._conn = conn

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *exc):
        return False


class _Pool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return _Acquire(self._conn)


class _FakeCache:
    def __init__(self, conn):
        self.pg_available = True
        self.pg = type("PG", (), {"pool": _Pool(conn)})()
        self.reloaded = False

    async def reload(self):
        self.reloaded = True


def test_migration_sql_is_one_transaction_and_preserves_unrelated_data():
    import asyncio

    settings = {
        **GLOBAL_PAID,
        "shop.products.moderation.enabled": True,
    }
    fingerprint = compute_source_fingerprint(settings)
    profile = {
        "chat_id": TARGET_CHAT_ID,
        "chat_params": {"overrides": {"memory.dream_enabled": False}},
    }
    conn = _StrictMigrationConn(settings, [profile])
    cache = _FakeCache(conn)

    original_environ = __import__("os").environ.copy()
    __import__("os").environ["SHOP_PRICING_MIGRATION_FINGERPRINT"] = fingerprint
    try:
        report = asyncio.run(run_shop_pricing_migration(
            cache, test_chat_id=-1005778012842))
    finally:
        __import__("os").environ.clear()
        __import__("os").environ.update(original_environ)

    assert report["state"] == "applied"
    joined = "\n".join(sql for sql, _args in conn.executed)
    assert "UPDATE chat_profiles" in joined
    assert "INSERT INTO chat_lore_history" in joined
    assert "pg_notify('chat_params_updated'" in joined
    assert "INSERT INTO bot_settings" in joined
    # B1: BIGINT audit actor is NULL (system/bot), never the string label.
    assert len(conn.history) == 1
    assert conn.history[0]["changed_by"] is None
    # Money/history/grants are not rewritten by the pricing migration.
    for forbidden in ("shop_orders", "shop_ledger", "action_grants",
                      "image_credit"):
        assert forbidden not in joined
    assert cache.reloaded is True
    marker_calls = [args for sql, args in conn.executed
                    if MIGRATION_MARKER_KEY in str(args)]
    assert marker_calls


def test_migration_invalid_source_is_blocked_not_freed_or_partially_applied():
    """B2: an INVALID source must stay blocked, never become fixed 0/free."""
    global_values = {
        "shop.products.moderation.price_xtr": "not-a-number",
        "shop.products.moderation.tiers": None,
    }
    fingerprint = compute_source_fingerprint(global_values)
    plan = plan_shop_pricing_migration(
        global_values=global_values,
        chat_roots={},
        expected_fingerprint=fingerprint,
        test_chat_id=-1,
    )
    assert plan.state == "blocked_invalid_source"
    assert plan.chat_patch == {}
    assert plan.global_updates == {}
    # No product was migrated; runtime must keep the legacy read-adapter
    # (invalid stays invalid) instead of treating this marker as "applied".
    assert "blocked_invalid_source" not in MIGRATION_APPLIED_STATES
    assert plan.report["source_snapshot"][
        "shop.products.moderation.price_xtr"] == "not-a-number"
    assert "shop.votes.poll_seconds" in plan.report["source_snapshot"]
    assert any(item["product"] == "moderation"
               for item in plan.report["blocked_products"])


@pytest.mark.parametrize("overrides", [
    {"shop.products.personality.pricing_mode": "inherit"},
    {"shop.products.personality.price_xtr": 80},
])
def test_blocked_state_local_incomplete_override_never_falls_to_free(overrides):
    """B5: local inherit / price-only is not safe evidence; fail closed."""
    marker = {"state": "blocked_unattributed_paid", "version": 1,
              "blocked_products": ["personality"]}
    catalog = make_catalog(
        {"shop.products.personality.price_xtr": 80,
         "shop.pricing.migration_2026_12_05": marker},
        chat_id=-100,
        overrides=overrides,
        migration_state="blocked_unattributed_paid",
        migration_blocked=("personality",),
    )
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert effective.price_state is PriceState.INVALID
    assert effective.pricing_issue == "config_pending_migration"
    assert effective.price_xtr is None


def test_blocked_unexpected_local_override_never_falls_to_free():
    """B5: any blocked migration state is unavailable, not DEFAULT_FREE."""
    marker = {"state": "blocked_unexpected_local_override", "version": 1,
              "blocked_products": [key.value for key in ProductKey]}
    catalog = make_catalog(
        {"shop.products.personality.price_xtr": 80,
         "shop.pricing.migration_2026_12_05": marker},
        chat_id=-100,
        overrides={"shop.products.personality.pricing_mode": "inherit"},
        migration_state="blocked_unexpected_local_override",
        migration_blocked=tuple(key.value for key in ProductKey),
    )
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert effective.price_state is PriceState.INVALID
    assert effective.pricing_issue == "config_pending_migration"
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 3600) is None


@pytest.mark.parametrize("blocked_state", [
    "blocked_test_chat_local_shop",
    "blocked_unexpected_local_override",
])
@pytest.mark.parametrize("overrides", [
    {"shop.products.personality.pricing_mode": "free"},
    {"shop.products.personality.pricing_mode": "fixed",
     "shop.products.personality.price_xtr": 5},
    {"shop.products.personality.pricing_mode": "inherit"},
    {"shop.products.personality.price_xtr": 5},
])
def test_hard_migration_blocked_states_ignore_any_local_pricing(
        blocked_state, overrides):
    """B5: test-chat/unexpected-local blocks are not overridable locally."""
    marker = {"state": blocked_state, "version": 1,
              "blocked_products": [key.value for key in ProductKey]}
    catalog = make_catalog(
        {"shop.products.personality.price_xtr": 80,
         "shop.pricing.migration_2026_12_05": marker},
        chat_id=-100,
        overrides=overrides,
        migration_state=blocked_state,
        migration_blocked=tuple(key.value for key in ProductKey),
    )
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert effective.price_state is PriceState.INVALID
    assert effective.pricing_issue == "config_pending_migration"
    assert effective.price_xtr is None
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 3600) is None


def test_duration_action_cannot_inherit_product_fixed_price():
    """B6: duration_policy=tiers allows only inherit/free/tiers."""
    catalog = make_catalog(
        {"shop.products.moderation.pricing_mode": "fixed",
         "shop.products.moderation.price_xtr": 500},
        chat_id=-100,
    )
    mute = catalog.effective(ProductKey.MODERATION, action_key="mute")
    assert mute.price_state is PriceState.INVALID
    assert mute.pricing_issue == "incompatible_inherited_mode"
    assert catalog.price_for_duration(
        ProductKey.MODERATION, 12 * 3600, action_key="mute") is None


def test_unreadable_chat_params_fail_paid_decisions_closed():
    """B4: reader available=False must not silently use global/default."""
    import asyncio

    async def reader(chat_id):
        return ({"overrides": {
            "shop.products.moderation.pricing_mode": "free"}}, None, False)

    async def scenario():
        resolver = ShopConfigResolver(
            settings=MappingSettings(GLOBAL_PAID),
            chat_params_reader=reader)
        catalog = await resolver.catalog(-100)
        effective = catalog.effective(ProductKey.MODERATION)
        assert effective.price_state is PriceState.INVALID
        assert effective.pricing_issue == "scope_unavailable"
        offer = catalog.evaluate(
            ProductKey.PERSONALITY, OfferContext(
                chat_id=-100, viewer=ViewerContext(user_id=42),
                target={"text": "x"}))
        assert offer.can_purchase is False
        assert any(reason.value == "config_incomplete"
                   for reason in offer.reasons)

    asyncio.run(scenario())


def test_local_admin_global_order_masks_refund_and_support_finance():
    """B7: own-chat GLOBAL order must not leak buyer finance to a local admin.

    A chat-scoped admin can see that the order exists (it was bought in their
    chat), but the order amount, the refund amount and the buyer support text
    are financial data. The payload must mask refund/support for that viewer
    while the buyer and a verified global admin keep the full data.
    """
    from datetime import datetime, timezone

    from web.api.shop import _order_payload

    from tests import test_shop_web as web

    h = web._Harness()
    order = web._make_order(h, ProductKey.AVATAR, chat_id=web.CHAT_ID)
    # GLOBAL product: chat_id is None, the purchase chat is origin_chat_id.
    assert order.chat_id is None
    assert order.origin_chat_id == web.CHAT_ID

    current = h.store.get(order.order_id)
    h.orders.begin_checkout(
        order.order_id, expected_version=current.version,
        idempotency_key="checkout-b7")
    web._pay(h, order.order_id, "charge-b7-refund-support")
    paid = h.store.get(order.order_id).payment.amount_xtr
    refund_amount = 7
    current = h.store.get(order.order_id)
    h.orders.record_refund_pending(
        order.order_id,
        web.RefundRecord(
            refund_id="refund-b7", amount_xtr=refund_amount,
            reason_code="late", status="pending",
            created_at=datetime.now(timezone.utc)),
        expected_version=current.version,
        idempotency_key="refund-b7")
    order = h.store.get(order.order_id)
    full_support = f"Подтверждено Stars: {paid} ★"

    async def payload(viewer_id: int, *, is_admin: bool):
        return await _order_payload(
            h.service, order, viewer_id=viewer_id, viewer_is_admin=is_admin)

    import asyncio

    local_admin = asyncio.run(payload(web.LOCAL_ADMIN_ID, is_admin=False))
    assert local_admin["can_view_amount"] is False
    assert local_admin["amount_xtr"] is None
    assert local_admin["currency"] is None
    assert local_admin["refund"]["amount_xtr"] is None
    assert full_support not in local_admin["support"]["text"]
    assert "★" not in local_admin["support"]["text"]

    buyer = asyncio.run(payload(web.USER_ID, is_admin=False))
    assert buyer["can_view_amount"] is True
    assert buyer["refund"]["amount_xtr"] == refund_amount
    assert full_support in buyer["support"]["text"]

    global_admin = asyncio.run(payload(web.ADMIN_ID, is_admin=True))
    assert global_admin["can_view_amount"] is True
    assert global_admin["refund"]["amount_xtr"] == refund_amount
    assert full_support in global_admin["support"]["text"]

# ---------------------------------------------------------------------------
# SHOP-DYNAMIC-CATALOG-CORE-01 (owner P0 2026-12-05)
# Canonical tier model: stable id, name, order, indefinite, free, availability,
# enable/disable, one scoped catalog and one catalog version.
# ---------------------------------------------------------------------------

DYNAMIC_TIERS = {
    "shop.products.personality.pricing_mode": "tiers",
    "shop.products.personality.tiers": [
        {"tier_id": "tier-second", "name": "Второй", "duration_seconds": 7200,
         "price_xtr": 0, "order": 1, "description": "бесплатный"},
        {"tier_id": "tier-first", "name": "Первый", "duration_seconds": 3600,
         "price_xtr": 50, "order": 0},
        {"tier_id": "tier-forever", "name": "Навсегда", "indefinite": True,
         "price_xtr": 100, "order": 2},
    ],
}


def _dynamic_offer_context(chat_id: int = -100) -> OfferContext:
    return OfferContext(
        chat_id=chat_id,
        viewer=ViewerContext(user_id=42),
        target={"text": "временная личность"},
    )


def test_dynamic_tiers_have_stable_ids_order_names_and_indefinite():
    catalog = make_catalog(DYNAMIC_TIERS)
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert [tier.tier_id for tier in effective.tiers] == [
        "tier-first", "tier-second", "tier-forever"]
    assert [tier.order for tier in effective.tiers] == [0, 1, 2]
    assert [tier.display_name for tier in effective.tiers] == [
        "Первый", "Второй", "Навсегда"]
    assert effective.tiers[1].is_free is True
    assert effective.tiers[1].price_xtr == 0
    forever = effective.tiers[2]
    assert forever.indefinite is True
    assert forever.duration_seconds is None
    # Actual duration selects the exact tier; indefinite is never converted
    # into a far-future timestamp.
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 3600) == 50
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 7200) == 0
    # A temporary personality must have a finite term; its executor has no
    # unbounded mode. The configured indefinite tier stays visible for
    # configuration compatibility but is not purchasable or quotable.
    offer = catalog.evaluate(ProductKey.PERSONALITY,
                             _dynamic_offer_context(), tier_id="tier-forever")
    assert offer.indefinite is True
    assert offer.price_xtr is None
    assert offer.duration_seconds == 0
    assert offer.can_purchase is False
    assert UnavailableReason.INDEFINITE_UNSUPPORTED in offer.reasons
    with pytest.raises(OfferUnavailable):
        catalog.build_quote(
            ProductKey.PERSONALITY, _dynamic_offer_context(),
            buyer_user_id=42, tier_id="tier-forever")


def test_global_scope_tiers_are_concrete_and_chat_inherit_marks_source():
    # SDC-01: the global scope is the source and has no parent, so its own
    # tariffs must never be marked inherited (that hid the real name/duration/
    # price and made a global save fail).
    global_catalog = make_catalog(DYNAMIC_TIERS)
    global_effective = global_catalog.effective(ProductKey.PERSONALITY)
    assert [t.inherit for t in global_effective.tiers] == [False, False, False]
    global_payload = [t.as_payload() for t in global_effective.tiers]
    assert [row["name"] for row in global_payload] == [
        "Первый", "Второй", "Навсегда"]
    assert global_payload[0]["duration_seconds"] == 3600
    assert global_payload[0]["price_xtr"] == 50

    # A chat that has no local pricing genuinely inherits from the global
    # scope; only then is the source flag set.
    inherited = make_catalog(DYNAMIC_TIERS, chat_id=-100)
    inherited_effective = inherited.effective(ProductKey.PERSONALITY)
    assert [t.inherit for t in inherited_effective.tiers] == [True, True, True]

    # A local chat override is a concrete value again, not inherited.
    local = make_catalog(
        DYNAMIC_TIERS, chat_id=-100,
        overrides={
            "shop.products.personality.pricing_mode": "tiers",
            "shop.products.personality.tiers": [
                {"tier_id": "local", "name": "Локальный",
                 "duration_seconds": 3600, "price_xtr": 7},
            ],
        })
    assert [t.inherit for t in local.effective(ProductKey.PERSONALITY).tiers] \
        == [False]


def test_canonical_tiers_accept_r9_id_alias_and_emit_both_ids():
    # The accepted r9 editor reads/writes ``id`` (web/app.js b79d2da7:
    # shopTierViewOf -> raw.id, shopAdminCanonicalTiers -> id: t.id). Accepting
    # it as an alias of ``tier_id`` keeps the round-trip stable.
    state, tiers = canonicalize_tiers(
        [{"id": "keep-me", "name": "A", "duration_seconds": 3600,
          "price_xtr": 5}],
        product_key="personality")
    assert state is PriceState.CONFIGURED
    assert tiers[0].tier_id == "keep-me"
    payload = tiers[0].as_payload()
    assert payload["id"] == payload["tier_id"] == "keep-me"
    # ``tier_id`` remains the canonical input.
    state, tiers = canonicalize_tiers(
        [{"tier_id": "canonical", "duration_seconds": 3600, "price_xtr": 1}],
        product_key="personality")
    assert state is PriceState.CONFIGURED
    assert tiers[0].as_payload()["id"] == "canonical"
    # Two contradictory ids for one row are ambiguous and fail closed.
    state, _ = canonicalize_tiers(
        [{"id": "one", "tier_id": "two", "duration_seconds": 3600,
          "price_xtr": 1}], product_key="personality")
    assert state is PriceState.INVALID


def test_indefinite_gate_refuses_products_without_a_real_executor():
    # The capability is grounded in a real executor, not a switch to flip.
    # Moderation can omit until_date and persist an unbounded mute/ban; a
    # bought personality and an avatar remain finite temporary sessions.
    assert PRODUCT_SPECS[ProductKey.MODERATION].supports_indefinite is True
    assert PRODUCT_SPECS[ProductKey.PERSONALITY].supports_indefinite is False
    assert PRODUCT_SPECS[ProductKey.AVATAR].supports_indefinite is False

    values = {
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 100, "order": 0},
        ],
    }
    catalog = make_catalog(values)
    context = _dynamic_offer_context()
    offer = catalog.evaluate(ProductKey.PERSONALITY, context,
                             tier_id="forever")
    assert offer.indefinite is True
    assert offer.price_xtr is None
    assert offer.can_purchase is False
    assert UnavailableReason.INDEFINITE_UNSUPPORTED in offer.reasons
    with pytest.raises(OfferUnavailable):
        catalog.build_quote(
            ProductKey.PERSONALITY, context, buyer_user_id=42,
            tier_id="forever")

    # Moderation's executor can persist an unbounded muted/banned state.
    values = {
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 100, "order": 0},
        ],
    }
    catalog = make_catalog(values)
    moderation = catalog.effective(ProductKey.MODERATION)
    assert moderation.tiers[0].indefinite is True
    assert moderation.tier_supported(moderation.tiers[0]) is True
    assert action_supports_indefinite(PRODUCT_SPECS[ProductKey.MODERATION],
                                      "mute") is True
    assert action_supports_indefinite(PRODUCT_SPECS[ProductKey.MODERATION],
                                      "ban") is True
    assert action_supports_indefinite(PRODUCT_SPECS[ProductKey.MODERATION],
                                      "delete_new_messages") is True

    values = {
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"tier_id": "forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 100, "order": 0},
        ],
    }
    catalog = make_catalog(values)
    context = OfferContext(chat_id=None)
    offer = catalog.evaluate(ProductKey.AVATAR, context,
                             tier_id="forever")
    assert offer.indefinite is True
    assert offer.price_xtr is None
    assert offer.can_purchase is False
    assert UnavailableReason.INDEFINITE_UNSUPPORTED in offer.reasons
    with pytest.raises(OfferUnavailable):
        catalog.build_quote(
            ProductKey.AVATAR, context, buyer_user_id=42,
            tier_id="forever")

def test_dynamic_tier_id_survives_rename_reorder_and_price_edit():
    edited = {
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            # Same ids, renamed/re-priced/re-ordered payload.
            {"tier_id": "tier-second", "name": "Два часа", "duration_seconds": 7200,
             "price_xtr": 111, "order": 0},
            {"tier_id": "tier-first", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 222, "order": 1},
            {"tier_id": "tier-forever", "name": "Бессрочно", "indefinite": True,
             "price_xtr": 333, "order": 2},
        ],
    }
    before = make_catalog(DYNAMIC_TIERS).effective(ProductKey.PERSONALITY)
    after = make_catalog(edited).effective(ProductKey.PERSONALITY)
    # The stable id set is unchanged; only the explicit order moved.
    assert {t.tier_id for t in before.tiers} == {
        t.tier_id for t in after.tiers}
    # Reorder persisted.
    assert [t.tier_id for t in after.tiers][:2] == [
        "tier-second", "tier-first"]
    assert after.tiers[0].display_name == "Два часа"
    assert after.tiers[0].price_xtr == 111


def test_dynamic_tiers_allow_repeated_duration_and_disable_exact_tier():
    values = {
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "dup-a", "name": "Час A", "duration_seconds": 3600,
             "price_xtr": 10, "order": 0},
            {"tier_id": "dup-b", "name": "Час B", "duration_seconds": 3600,
             "price_xtr": 20, "order": 1},
        ],
    }
    catalog = make_catalog(values)
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert len(effective.tiers) == 2
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 3600) == 10
    assert effective.tier_by_id("dup-b").price_xtr == 20

    disabled = {
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "dup-a", "name": "Час A", "duration_seconds": 3600,
             "price_xtr": 10, "order": 0, "enabled": False},
            {"tier_id": "dup-b", "name": "Час B", "duration_seconds": 3600,
             "price_xtr": 20, "order": 1},
        ],
    }
    catalog = make_catalog(disabled)
    # First purchasable tier wins deterministically; disabled one is skipped.
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 3600) == 20
    offer = catalog.evaluate(ProductKey.PERSONALITY,
                             _dynamic_offer_context(), tier_id="dup-a")
    assert offer.can_purchase is False
    assert UnavailableReason.TIER_DISABLED in offer.reasons


def test_catalog_version_is_stable_and_changes_with_commercial_edits():
    base = make_catalog(DYNAMIC_TIERS)
    equivalent = make_catalog(json.loads(json.dumps(DYNAMIC_TIERS)))
    assert base.catalog_version() == equivalent.catalog_version()

    renamed_values = json.loads(json.dumps(DYNAMIC_TIERS))
    renamed_values["shop.products.personality.tiers"][1]["name"] = "Другое имя"
    renamed = make_catalog(renamed_values)
    assert renamed.catalog_version() != base.catalog_version()

    reordered_values = json.loads(json.dumps(DYNAMIC_TIERS))
    reordered_values["shop.products.personality.tiers"][1]["order"] = 5
    reordered = make_catalog(reordered_values)
    assert reordered.catalog_version() != base.catalog_version()

    # Chat override is a different scoped snapshot; global stays untouched.
    chat = make_catalog(DYNAMIC_TIERS, chat_id=-100, overrides={
        "shop.products.personality.pricing_mode": "free"})
    assert chat.catalog_version() != base.catalog_version()
    assert base.catalog_version() == make_catalog(
        DYNAMIC_TIERS).catalog_version()


def test_migration_canonicalizes_legacy_tiers_idempotently():
    fingerprint = compute_source_fingerprint(GLOBAL_PAID)
    first = plan_shop_pricing_migration(
        global_values=GLOBAL_PAID, chat_roots={},
        expected_fingerprint=fingerprint, test_chat_id=-1005778012842)
    second = plan_shop_pricing_migration(
        global_values=GLOBAL_PAID, chat_roots={},
        expected_fingerprint=fingerprint, test_chat_id=-1005778012842)
    first_tiers = first.chat_patch[TARGET_CHAT_ID][
        "shop.products.moderation.tiers"]
    second_tiers = second.chat_patch[TARGET_CHAT_ID][
        "shop.products.moderation.tiers"]
    assert [t["tier_id"] for t in first_tiers] == [
        t["tier_id"] for t in second_tiers]
    assert [t["order"] for t in first_tiers] == [0, 1, 2, 3]
    # No hardcoded preset: names come from the stored labels.
    assert [t["name"] for t in first_tiers] == [
        row["label"] for row in GLOBAL_PAID[
            "shop.products.moderation.tiers"]]


def test_canonicalize_tiers_rejects_ambiguous_and_mixed_rows():
    state, _ = canonicalize_tiers(
        [{"tier_id": "x", "duration_seconds": 3600}],
        product_key="personality")
    assert state is PriceState.INVALID          # missing price
    state, _ = canonicalize_tiers(
        [{"tier_id": "x", "duration_seconds": 0, "price_xtr": 10}],
        product_key="personality")
    assert state is PriceState.INVALID          # zero duration, not indefinite
    state, _ = canonicalize_tiers(
        [{"tier_id": "x", "duration_seconds": 3600, "price_xtr": 10},
         {"tier_id": "x", "duration_seconds": 7200, "price_xtr": 20}],
        product_key="personality")
    assert state is PriceState.INVALID          # duplicate stable id


def test_persisted_chat_override_survives_resolver_restart_and_stays_isolated():
    """A new process reads the persisted chat_profiles row, not process state.

    The one-time migration writes the target chat's overrides into
    ``chat_profiles.chat_params``; a fresh resolver (the next process after a
    restart) must resolve the same tiers from that stored row while every other
    chat keeps the post-migration global configuration.
    """
    import asyncio

    settings = {
        **GLOBAL_PAID,
        "shop.products.moderation.enabled": True,
    }
    fingerprint = compute_source_fingerprint(settings)
    profile = {
        "chat_id": TARGET_CHAT_ID,
        "chat_params": {"overrides": {"memory.dream_enabled": False}},
    }
    conn = _StrictMigrationConn(settings, [profile])
    cache = _FakeCache(conn)
    report = asyncio.run(run_shop_pricing_migration(
        cache, expected_fingerprint=fingerprint,
        target_chat_id=TARGET_CHAT_ID, test_chat_id=-1000000009))
    assert report["state"] == "applied"

    # Reconstruct the committed bot_settings and chat_profiles row from the
    # real migration's SQL calls: this is the durable state a restart sees.
    settings_after = dict(settings)
    for sql, args in conn.executed:
        if "INSERT INTO bot_settings" in sql:
            settings_after[str(args[0])] = json.loads(args[1])
    update_args = next(args for sql, args in conn.executed
                       if "UPDATE chat_profiles" in sql)
    persisted_root = json.loads(update_args[1])
    assert persisted_root["overrides"]["memory.dream_enabled"] is False

    async def reader(chat_id):
        if int(chat_id) == int(TARGET_CHAT_ID):
            return persisted_root, "persisted", True
        return {"overrides": {}}, "persisted", True

    async def scenario():
        resolver = ShopConfigResolver(
            settings=MappingSettings(settings_after),
            chat_params_reader=reader)
        target = await resolver.catalog(TARGET_CHAT_ID)
        other = await resolver.catalog(-1000000009)
        assert target.effective(ProductKey.MODERATION).pricing_source.value \
            == "chat_product"
        assert target.price_for_duration(ProductKey.MODERATION, 3600) == 250
        # The other chat inherits the post-migration global free decision and
        # is never affected by the target chat's stored tiers.
        assert other.effective(ProductKey.MODERATION).price_xtr == 0
        assert other.price_for_duration(ProductKey.MODERATION, 3600) == 0

    asyncio.run(scenario())
