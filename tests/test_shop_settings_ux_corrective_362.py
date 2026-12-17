"""SHOP-SETTINGS-UX-CORRECTIVE-01 (2.58.362) focused regressions.

Covers the canonical price contract, the owner moderation scenario with no
tariffs, mode-switch preservation, independent permissions, indefinite
standing delete-new rules, and the rendered JS contract.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from services.shop_catalog import (
    OfferContext,
    ProductKey,
    UnavailableReason,
    ViewerContext,
)
from services.shop_commercial_display import moderation_action_views
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.test_shop_web import (
    ADMIN_ID,
    _Cache,
    _Harness,
    _admin_client,
    headers,
)

CHAT = -1001111111111
MEMBER = 9191771888
TARGET = 7005


def _member_offer(catalog, action_key, *, duration=None, indefinite=False):
    target = {"action_key": action_key, "target_user_id": TARGET,
              "chat_id": CHAT}
    return catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
                     target=target, executor_available=True,
                     vote_available=True),
        duration_seconds=duration, indefinite=indefinite)


@pytest.mark.parametrize("raw,status,value,message", [
    ("", 200, 0, ""),
    ("   ", 200, 0, ""),
    ("0", 200, 0, ""),
    ("00", 200, 0, ""),
    ("1", 200, 1, ""),
    (" 500 ", 200, 500, ""),
    ("-1", 422, None, "Цена не может быть отрицательной."),
    ("1.5", 422, None, "Укажите целое число Stars."),
    ("1,5", 422, None, "Укажите целое число Stars."),
    ("abc", 422, None, "Укажите целое число Stars."),
    ("1e3", 422, None, "Укажите целое число Stars."),
    ("NaN", 422, None, "Укажите целое число Stars."),
    ("Infinity", 422, None, "Укажите целое число Stars."),
    ("10000001", 422, None, "Цена не может быть больше 10 000 000 Stars."),
])
def test_api_price_table_matches_canonical_contract(monkeypatch, raw, status,
                                                    value, message):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/task",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing": {"mode": "fixed", "price_xtr": raw}})
        assert resp.status_code == status, resp.text
        if status == 200:
            assert cache.values["shop.products.task.price_xtr"] == value
        else:
            assert message in resp.text
            assert value is None


def test_one_shot_action_price_accepts_empty_zero_and_rejects_invalid(
        monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        free_long = {key: {"mode": "free"} for key in (
            "mute", "temp_ban", "media_restrict", "delete_new_messages")}
        for raw in ("", "0", "00", " 7 "):
            cache.written.clear()
            action_pricing = dict(free_long)
            action_pricing["kick"] = {"enabled": True, "price_xtr": raw}
            resp = client.post(
                "/api/shop/admin/catalog/moderation",
                headers=headers(ADMIN_ID, chat_id=None),
                json={"action_pricing": action_pricing})
            assert resp.status_code == 200, (raw, resp.text)
            written = dict((k, v) for k, v, _c in cache.written)
            expected = int(str(raw).strip() or "0")
            assert written["shop.moderation.actions.kick.price_xtr"] == \
                expected
        for raw, message in (
                ("-1", "Цена не может быть отрицательной."),
                ("1.5", "Укажите целое число Stars.")):
            action_pricing = dict(free_long)
            action_pricing["kick"] = {"enabled": True, "price_xtr": raw}
            resp = client.post(
                "/api/shop/admin/catalog/moderation",
                headers=headers(ADMIN_ID, chat_id=None),
                json={"action_pricing": action_pricing})
            assert resp.status_code == 422, resp.text
            assert message in resp.text


def test_scenario_a_free_moderation_without_tariffs_saves_and_is_buyable(
        monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    long_actions = ("mute", "temp_ban", "media_restrict",
                    "delete_new_messages")
    one_shots = ("kick", "unban", "unmute", "delete_message")
    action_pricing = {key: {"mode": "free"} for key in long_actions}
    action_pricing.update({
        key: {"enabled": True, "price_xtr": 0} for key in one_shots})
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={
                "pricing": {"mode": "tiers", "tiers": []},
                "action_pricing": action_pricing,
            })
        assert resp.status_code == 200, resp.text
        written = dict((k, v) for k, v, _c in cache.written)
        assert cache.values.get("shop.products.moderation.tiers") is None
        for key in long_actions:
            assert cache.values[
                f"shop.moderation.actions.{key}.pricing_mode"] == "free"
        for key in one_shots:
            assert cache.values[
                f"shop.moderation.actions.{key}.price_xtr"] == 0
        # Canonical pricing save records the independent payment-mode layer
        # explicitly; removing the legacy pricing_mode marker must not flip
        # a paid service into default-free on reopen.
        assert written.get("shop.products.moderation.payment_mode") == "paid"

    catalog = make_catalog(cache.values, chat_id=CHAT,
                           migration_state="applied")
    views = {row["key"]: row for row in moderation_action_views(catalog)}
    for key in (*long_actions, *one_shots):
        assert views[key]["condition_label"] == "Бесплатно", key
        assert views[key]["price_label"] == "Бесплатно", key
    # ordinary member: kick and arbitrary long terms including indefinite
    kick = _member_offer(catalog, "kick", duration=None)
    assert kick.can_purchase is True and kick.price_xtr == 0
    for next_duration in (900, 3 * 3600, 45 * 86400):
        offer = _member_offer(catalog, "mute", duration=next_duration)
        assert offer.can_purchase is True, next_duration
        assert offer.price_xtr == 0
        assert offer.duration_seconds == next_duration
    indefinite = _member_offer(catalog, "delete_new_messages", indefinite=True)
    assert indefinite.can_purchase is True
    assert indefinite.indefinite is True
    assert indefinite.price_xtr == 0


def test_global_shop_free_and_service_mode_preserve_saved_configuration(
        monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    tiers = [
        {"id": "h", "name": "Час", "duration_seconds": 3600,
         "price_xtr": 11, "order": 0, "enabled": True},
        {"id": "d", "name": "День", "duration_seconds": 86400,
         "price_xtr": 22, "order": 1, "enabled": False},
    ]
    with _admin_client(monkeypatch, h, cache) as client:
        saved = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing": {"mode": "tiers", "tiers": tiers},
                  "action_pricing": {
                      "mute": {"mode": "free_upto",
                               "free_upto_seconds": 7200},
                      "kick": {"enabled": True, "price_xtr": 7}}})
        assert saved.status_code == 200, saved.text
        snapshot = {
            "shop.products.moderation.tiers": cache.values.get(
                "shop.products.moderation.tiers"),
            "shop.moderation.actions.mute.pricing_mode": cache.values.get(
                "shop.moderation.actions.mute.pricing_mode"),
            "shop.moderation.actions.mute.free_upto_seconds": cache.values.get(
                "shop.moderation.actions.mute.free_upto_seconds"),
            "shop.moderation.actions.kick.price_xtr": cache.values.get(
                "shop.moderation.actions.kick.price_xtr"),
        }
        assert snapshot["shop.products.moderation.tiers"]
        # Service mode toggle changes only the mode layer.
        free = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"payment_mode": "free"})
        assert free.status_code == 200, free.text
        for key, value in snapshot.items():
            assert cache.values.get(key) == value, key
        assert cache.values["shop.products.moderation.payment_mode"] == "free"
        # Whole-shop free mode preserves every service's saved config too.
        shop_free = client.post(
            "/api/shop/admin/settings/payment-mode",
            headers=headers(ADMIN_ID, chat_id=None), json={"mode": "free"})
        assert shop_free.status_code == 200, shop_free.text
        for key, value in snapshot.items():
            assert cache.values.get(key) == value, key
        # Return paid mode explicitly, then whole shop to per-service mode.
        client.post("/api/shop/admin/catalog/moderation",
                    headers=headers(ADMIN_ID, chat_id=None),
                    json={"payment_mode": "paid"})
        client.post("/api/shop/admin/settings/payment-mode",
                    headers=headers(ADMIN_ID, chat_id=None),
                    json={"mode": "services"})
        for key, value in snapshot.items():
            assert cache.values.get(key) == value, key
        paid_catalog = make_catalog(cache.values, chat_id=CHAT,
                                    migration_state="applied")
        restored = paid_catalog.effective(ProductKey.MODERATION)
        assert [(t.tier_id, t.name, t.duration_seconds, t.price_xtr,
                 t.enabled, t.order) for t in restored.tiers] == [
            ("h", "Час", 3600, 11, True, 0),
            ("d", "День", 86400, 22, False, 1),
        ]


def test_moderation_indefinite_rule_uses_zero_expiry_sentinel():
    """Standing delete-new indefinite is executable and never expires due."""
    from services.shop_votes import (
        ModerationRule,
        RULE_ACTIVE,
        ShopVoteStore,
    )

    store = ShopVoteStore(":memory:")
    store.create_rule(ModerationRule(
        rule_id="r-indef", vote_id="v1", order_id="o1", grant_id="g1",
        chat_id=CHAT, target_user_id=TARGET, cadence=1, state=RULE_ACTIVE,
        activated_at=1000, expires_at=0, match_media=""))
    assert store.rules_due(10**9) == []
    assert store.active_rules(CHAT, TARGET)[0].expires_at == 0


def test_js_settings_ux_contract_runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node недоступен")
    root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [node, str(root / "tests" / "js" /
                   "shop_settings_ux_corrective_362_test.js")],
        capture_output=True, text=True, timeout=60, cwd=str(root))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SHOP-SETTINGS-UX-CORRECTIVE-362-JS-OK" in result.stdout

@pytest.mark.asyncio
async def test_authorize_free_passes_supplied_now_to_claim_check(tmp_path):
    from services import shop_claims as claims
    from tests.test_shop_claims_conflict import ensure_claim_schema, held_claim
    from tests.test_shop_durable import (
        BUYER as DURABLE_BUYER, CHAT as DURABLE_CHAT, NOW,
        awaiting_order, make_stack,
    )

    store, catalog, orders, service, *_ = make_stack(
        tmp_path, settings_values={"shop.products.personality.price_xtr": 0})
    ensure_claim_schema(str(tmp_path / "shop.db"))
    try:
        store.insert_claim(held_claim(
            resource=claims.personality_key(DURABLE_CHAT),
            order_id="other-live", active_until=int(NOW.timestamp()) + 3600))
        waiting = awaiting_order(orders, catalog)
        with pytest.raises(claims.ClaimConflict):
            await service.authorize_free(
                waiting.order_id, user_id=DURABLE_BUYER,
                expected_version=waiting.version,
                idempotency_key="free-controlled-now", now=NOW)
    finally:
        store.close()


def test_moderation_all_indefinite_grid_and_indefinite_delete_new(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={
                "pricing": {"mode": "tiers", "tiers": [
                    {"id": "inf", "name": "Бессрочно", "indefinite": True,
                     "price_xtr": 100},
                ]},
                "action_pricing": {
                    "delete_new_messages": {"mode": "tiers"},
                    "mute": {"mode": "tiers"},
                    "temp_ban": {"mode": "tiers"},
                    "media_restrict": {"mode": "tiers"},
                },
            })
        assert resp.status_code == 200, resp.text
        saved = cache.values["shop.products.moderation.tiers"]
        assert len(saved) == 1 and saved[0]["indefinite"] is True
        assert saved[0]["duration_seconds"] is None
    catalog = make_catalog(cache.values, chat_id=CHAT,
                           migration_state="applied")
    for action in ("mute", "temp_ban", "media_restrict",
                   "delete_new_messages"):
        offer = _member_offer(catalog, action, indefinite=True)
        assert offer.can_purchase is True, (action, offer.reasons)
        assert offer.indefinite is True
        assert offer.price_xtr == 100


def test_image_parameters_validation_and_zero_unlimited_contract(monkeypatch):
    from services.database import DatabaseService
    from services import image_credits

    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        for field, raw, message in (
                ("pack_size", 0, "Размер пакета — целое число больше нуля."),
                ("pack_size", "abc", "Размер пакета — целое число больше нуля."),
                ("pack_size", 1.5, "Размер пакета — целое число больше нуля."),
                ("free_daily", -1, "Суточная квота — целое число ≥ 0."),
                ("free_daily", "abc", "Суточная квота — целое число ≥ 0."),
                ("free_daily", 1.5, "Суточная квота — целое число ≥ 0.")):
            resp = client.post(
                "/api/shop/admin/catalog/image_generation",
                headers=headers(ADMIN_ID, chat_id=None),
                json={field: raw})
            assert resp.status_code == 422, (field, raw, resp.text)
            assert message in resp.text
        ok = client.post(
            "/api/shop/admin/catalog/image_generation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pack_size": 5, "free_daily": 0})
        assert ok.status_code == 200, ok.text
        assert cache.values["limits.image_free_per_user_per_chat_daily"] == 0
        assert cache.values["billing.image_paid_pack_size"] == 5

    async def _check_unlimited():
        db = DatabaseService(str(tmp_path_db / "img.db"))
        await db.initialize()
        try:
            for idx in range(4):
                res = await image_credits.reserve_credit(
                    db, chat_id=CHAT, user_id=MEMBER,
                    idem_key=f"unlimited-{idx}", day="2026-12-17",
                    free_limit=0)
                assert res["action"] == "reserve", res
                assert res["source"] == "free_unlimited", res
        finally:
            await db.close()

    import asyncio
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tmp_path_db = Path(td)
        asyncio.run(_check_unlimited())

def test_raw_price_view_reports_active_local_config_with_explicit_inherit(
        monkeypatch):
    from types import SimpleNamespace
    from services.shop_catalog import PRODUCT_SPECS, ProductKey
    from tests.support.shop_catalog_factory import test_scope as make_scope
    from web.api.shop import _raw_price_view

    class _Cache:
        def __init__(self, values):
            self.values = dict(values)

        def get(self, key, default=None):
            return self.values.get(key, default)

    class _Resolver:
        def __init__(self, scope):
            self.scope = scope

        def cached_scope(self, _chat_id):
            return self.scope

    def raw_view(key, global_values, overrides):
        catalog = make_catalog(
            global_values, chat_id=CHAT, overrides=overrides,
            migration_state="applied")
        scope = make_scope(chat_id=CHAT, overrides=overrides)
        service = SimpleNamespace(resolver=_Resolver(scope))
        monkeypatch.setattr("web.api.shop.get_shop_service", lambda: service)
        request = SimpleNamespace(app=SimpleNamespace(
            state=SimpleNamespace(cache=_Cache(global_values))))
        effective = catalog.effective(key)
        view = _raw_price_view(
            request, PRODUCT_SPECS[key], chat_id=CHAT,
            catalog=catalog, effective=effective)
        return catalog, effective, view

    # Local positive price remains applied under explicit payment_mode
    # inherit; the editor must show the local source and reset control.
    task_global = {
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 500,
    }
    task_overrides = {
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 75,
        "shop.products.task.payment_mode": "inherit",
    }
    catalog, effective, view = raw_view(
        ProductKey.TASK, task_global, task_overrides)
    assert effective.pricing_source.value == "chat_product"
    assert effective.price_xtr == 75
    assert view["local_pricing_override"] is True
    assert view["price_xtr_raw"] == 75

    # Dormant legacy free/zero keys ignored by explicit inherit are not shown
    # as an active local override/reset.
    pers_global = {
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 100,
             "label": "1 час"}],
    }
    pers_overrides = {
        "shop.products.personality.pricing_mode": "free",
        "shop.products.personality.price_xtr": 0,
        "shop.products.personality.payment_mode": "inherit",
    }
    catalog, effective, view = raw_view(
        ProductKey.PERSONALITY, pers_global, pers_overrides)
    assert effective.pricing_source.value == "global_product"
    assert view["local_pricing_override"] is False

    # Moderation: a local grid or local action rule remains active and is
    # reported as local; dormant legacy product keys are not.
    mod_global = {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.payment_mode": "paid",
        "shop.products.moderation.tiers": [
            {"tier_id": "mg1", "name": "Час",
             "duration_seconds": 3600, "price_xtr": 100}],
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.media_restrict.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "tiers",
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": 10,
    }
    mod_grid = {
        "shop.products.moderation.tiers": [
            {"tier_id": "mc1", "name": "Два часа",
             "duration_seconds": 7200, "price_xtr": 40}],
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.products.moderation.payment_mode": "inherit",
    }
    catalog, effective, view = raw_view(
        ProductKey.MODERATION, mod_global, mod_grid)
    assert catalog.effective(
        ProductKey.MODERATION).pricing_source.value == "chat_product"
    assert catalog.price_for_duration(ProductKey.MODERATION, 7200) == 40
    assert view["local_pricing_override"] is True
    mod_action = {
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": 99,
        "shop.products.moderation.payment_mode": "inherit",
    }
    catalog, effective, view = raw_view(
        ProductKey.MODERATION, mod_global, mod_action)
    assert catalog.effective(
        ProductKey.MODERATION, action_key="kick").price_xtr == 99
    assert view["local_pricing_override"] is True
    mod_dormant = {
        "shop.products.moderation.pricing_mode": "free",
        "shop.products.moderation.price_xtr": 0,
        "shop.products.moderation.payment_mode": "inherit",
    }
    catalog, effective, view = raw_view(
        ProductKey.MODERATION, mod_global, mod_dormant)
    assert catalog.price_for_duration(ProductKey.MODERATION, 3600) == 100
    assert view["local_pricing_override"] is False

    # Personality vote method: local fixed price 50 + explicit inherit is
    # active, reported as local, and reset removes only vote keys.
    from services.shop_catalog import ConfigSource
    from web.api.shop import CatalogUpdateRequest, _pricing_write_plan

    vote_global = {
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 25,
        "shop.products.personality_vote.payment_mode": "paid",
    }
    vote_overrides = {
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 50,
        "shop.products.personality_vote.payment_mode": "inherit",
        "shop.products.personality.tiers": [
            {"tier_id": "p1", "name": "Час",
             "duration_seconds": 3600, "price_xtr": 123}],
        "shop.products.personality.pricing_mode": "tiers",
    }
    catalog, effective, view = raw_view(
        ProductKey.PERSONALITY_VOTE, vote_global, vote_overrides)
    assert effective.pricing_source is ConfigSource.CHAT_PRODUCT
    assert effective.price_xtr == 50
    assert view["local_pricing_override"] is True
    assert view["price_xtr_raw"] == 50
    items, removed = _pricing_write_plan(
        PRODUCT_SPECS[ProductKey.PERSONALITY_VOTE],
        CatalogUpdateRequest(mode="inherit"),
        chat_id=CHAT, catalog=catalog)
    assert items == []
    assert set(removed) == {
        "shop.products.personality_vote.pricing_mode",
        "shop.products.personality_vote.price_xtr",
        "shop.products.personality_vote.tiers",
        "shop.products.personality_vote.payment_mode",
    }
    assert not any(key.startswith("shop.products.personality.") for key in removed)
    after_vote = dict(vote_overrides)
    for key in removed:
        after_vote.pop(key, None)
    after_cat = make_catalog(
        vote_global, chat_id=CHAT, overrides=after_vote,
        migration_state="applied")
    vote_after = after_cat.effective(ProductKey.PERSONALITY_VOTE)
    assert vote_after.pricing_source is ConfigSource.GLOBAL_PRODUCT
    assert vote_after.price_xtr == 25
    imm_after = after_cat.effective(ProductKey.PERSONALITY)
    assert imm_after.pricing_source is ConfigSource.CHAT_PRODUCT
    assert [t.price_xtr for t in imm_after.tiers] == [123]

    # Dormant legacy vote free/zero keys under explicit inherit are not a
    # false local override/reset.
    vote_dormant = {
        "shop.products.personality_vote.pricing_mode": "free",
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.personality_vote.payment_mode": "inherit",
    }
    catalog, effective, view = raw_view(
        ProductKey.PERSONALITY_VOTE, vote_global, vote_dormant)
    assert effective.pricing_source is ConfigSource.GLOBAL_PRODUCT
    assert effective.price_xtr == 25
    assert view["local_pricing_override"] is False


def test_dormant_legacy_pricing_is_not_reported_as_active_saved_config(
        monkeypatch):
    """Dormant legacy task/vote/image free keys under explicit inherit.

    The resolver must recover the active global paid saved shape, so admin
    payload canonical saved_* fields match the effective config instead of
    the ignored local free/zero markers. Raw local diagnostics stay truthful
    and local_pricing_override remains false; the frontend uses the
    effective price/source and renders no reset button.
    """
    from types import SimpleNamespace
    from services.shop_catalog import (
        PRODUCT_SPECS,
        ConfigSource,
        PriceState,
        PricingMode,
    )
    from tests.support.shop_catalog_factory import test_scope as make_scope
    from web.api.shop import _product_payload, _raw_price_view

    class _Cache:
        def __init__(self, values):
            self.values = dict(values)

        def get(self, key, default=None):
            return self.values.get(key, default)

    class _Resolver:
        def __init__(self, scope):
            self.scope = scope

        def cached_scope(self, _chat_id):
            return self.scope

    def payload_view(key, global_values, overrides):
        catalog = make_catalog(
            global_values, chat_id=CHAT, overrides=overrides,
            migration_state="applied")
        scope = make_scope(chat_id=CHAT, overrides=overrides)
        service = SimpleNamespace(resolver=_Resolver(scope))
        monkeypatch.setattr("web.api.shop.get_shop_service", lambda: service)
        request = SimpleNamespace(app=SimpleNamespace(
            state=SimpleNamespace(cache=_Cache(global_values))))
        effective = catalog.effective(key)
        payload = _product_payload(effective, CHAT, updated_at="rev")
        payload.update(_raw_price_view(
            request, PRODUCT_SPECS[key], chat_id=CHAT,
            catalog=catalog, effective=effective))
        return effective, payload

    task_global = {
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 500,
        "shop.products.task.payment_mode": "paid",
    }
    task_dormant = {
        "shop.products.task.pricing_mode": "free",
        "shop.products.task.price_xtr": 0,
        "shop.products.task.payment_mode": "inherit",
    }
    effective, payload = payload_view(
        ProductKey.TASK, task_global, task_dormant)
    assert effective.pricing_mode is PricingMode.FIXED
    assert effective.pricing_source is ConfigSource.GLOBAL_PRODUCT
    assert effective.price_xtr == 500
    assert effective.saved_pricing_mode == "fixed"
    assert effective.saved_price_xtr == 500
    assert effective.saved_pricing_source == "global_product"
    assert payload["price_xtr"] == 500
    assert payload["pricing_source"] == "global_product"
    assert payload["saved_pricing_mode"] == "fixed"
    assert payload["saved_price_xtr"] == 500
    assert payload["local_pricing_override"] is False
    assert payload["price_state"] == "configured"
    # Raw local diagnostics still record the dormant saved keys; they are not
    # hidden, just not treated as the active config.
    assert payload["price_state_raw"] == "zero"
    assert payload["price_xtr_raw"] == 0

    vote_global = {
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 25,
        "shop.products.personality_vote.payment_mode": "paid",
    }
    vote_dormant = {
        "shop.products.personality_vote.pricing_mode": "free",
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.personality_vote.payment_mode": "inherit",
    }
    effective, payload = payload_view(
        ProductKey.PERSONALITY_VOTE, vote_global, vote_dormant)
    assert effective.pricing_source is ConfigSource.GLOBAL_PRODUCT
    assert effective.price_xtr == 25
    assert effective.saved_pricing_mode == "fixed"
    assert effective.saved_price_xtr == 25
    assert payload["saved_pricing_mode"] == "fixed"
    assert payload["saved_price_xtr"] == 25
    assert payload["local_pricing_override"] is False

    image_global = {
        "shop.products.image_generation.pricing_mode": "fixed",
        "billing.image_pack_price_xtr": 40,
        "shop.products.image_generation.payment_mode": "paid",
    }
    image_dormant = {
        "shop.products.image_generation.pricing_mode": "free",
        "shop.products.image_generation.price_xtr": 0,
        "shop.products.image_generation.payment_mode": "inherit",
    }
    effective, payload = payload_view(
        ProductKey.IMAGE_GENERATION, image_global, image_dormant)
    assert effective.pricing_source is ConfigSource.GLOBAL_PRODUCT
    assert effective.price_xtr == 40
    assert effective.saved_pricing_mode == "fixed"
    assert effective.saved_price_xtr == 40
    assert payload["saved_pricing_mode"] == "fixed"
    assert payload["saved_price_xtr"] == 40
    assert payload["local_pricing_override"] is False

    pers_global = {
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 100, "label": "1 час"}],
        "shop.products.personality.payment_mode": "paid",
    }
    pers_dormant = {
        "shop.products.personality.pricing_mode": "free",
        "shop.products.personality.price_xtr": 0,
        "shop.products.personality.payment_mode": "inherit",
    }
    effective, payload = payload_view(
        ProductKey.PERSONALITY, pers_global, pers_dormant)
    assert effective.pricing_source is ConfigSource.GLOBAL_PRODUCT
    assert effective.pricing_mode is PricingMode.TIERS
    assert [t.price_xtr for t in effective.tiers] == [100]
    assert effective.saved_pricing_mode == "tiers"
    assert effective.saved_price_xtr is None
    assert effective.saved_price_state is PriceState.CONFIGURED
    assert payload["saved_pricing_mode"] == "tiers"
    assert payload["saved_price_xtr"] is None
    assert payload["local_pricing_override"] is False

    # Free layer still reports the real saved paid configuration.
    task_free_global = {
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 75,
        "shop.products.task.payment_mode": "free",
    }
    effective, payload = payload_view(
        ProductKey.TASK, task_free_global, {})
    assert effective.payment_mode == "free"
    assert effective.price_xtr == 0
    assert effective.saved_pricing_mode == "fixed"
    assert effective.saved_price_xtr == 75
    assert payload["saved_pricing_mode"] == "fixed"
    assert payload["saved_price_xtr"] == 75

    # Active free layers (whole-shop / service free) with dormant legacy local
    # keys still report the global paid config that returns when free ends,
    # not the ignored local free/zero marker; effective price stays 0.
    for free_values in (
            {**task_global, "shop.payment_mode": "free"},
            {**task_global, "shop.products.task.payment_mode": "free"}):
        effective, payload = payload_view(
            ProductKey.TASK, free_values, task_dormant)
        assert effective.payment_mode == "free"
        assert effective.price_xtr == 0
        assert effective.saved_pricing_mode == "fixed"
        assert effective.saved_price_xtr == 500
        assert effective.saved_pricing_source == "global_product"
        assert effective.saved_price_state is PriceState.CONFIGURED
        assert payload["payment_mode"] == "free"
        assert payload["price_xtr"] == 0
        assert payload["saved_pricing_mode"] == "fixed"
        assert payload["saved_price_xtr"] == 500
        assert payload["pricing_source"].endswith((
            "shop_free", "payment_mode"))
        assert payload["local_pricing_override"] is False
        assert payload["price_state_raw"] == "zero"
        assert payload["price_xtr_raw"] == 0
        # Returning to paid restores the same global 500.
        effective, payload = payload_view(
            ProductKey.TASK, task_global, task_dormant)
        assert effective.payment_mode == "paid"
        assert effective.price_xtr == 500
        assert effective.pricing_source is ConfigSource.GLOBAL_PRODUCT
        assert payload["saved_price_xtr"] == 500

    effective, payload = payload_view(
        ProductKey.PERSONALITY_VOTE,
        {**vote_global, "shop.payment_mode": "free"}, vote_dormant)
    assert effective.payment_mode == "free"
    assert effective.price_xtr == 0
    assert effective.saved_pricing_mode == "fixed"
    assert effective.saved_price_xtr == 25
    assert effective.saved_pricing_source == "global_product"
    assert payload["saved_price_xtr"] == 25
    assert payload["local_pricing_override"] is False

    effective, payload = payload_view(
        ProductKey.IMAGE_GENERATION,
        {**image_global, "shop.payment_mode": "free"}, image_dormant)
    assert effective.payment_mode == "free"
    assert effective.price_xtr == 0
    assert effective.saved_pricing_mode == "fixed"
    assert effective.saved_price_xtr == 40
    assert effective.saved_pricing_source == "global_product"
    assert payload["saved_price_xtr"] == 40
    assert payload["local_pricing_override"] is False

    for tiered_key, tiered_global, tiered_dormant in (
            (ProductKey.PERSONALITY, pers_global, pers_dormant),
            (ProductKey.AVATAR, {
                "shop.products.avatar.pricing_mode": "tiers",
                "shop.products.avatar.tiers": [
                    {"duration_seconds": 3600, "price_xtr": 100,
                     "label": "1 час"}],
                "shop.products.avatar.payment_mode": "paid",
            }, {
                "shop.products.avatar.pricing_mode": "free",
                "shop.products.avatar.price_xtr": 0,
                "shop.products.avatar.payment_mode": "inherit",
            })):
        product_name = tiered_key.value
        for free_values in (
                {**tiered_global, "shop.payment_mode": "free"},
                {**tiered_global,
                 f"shop.products.{product_name}.payment_mode": "free"}):
            effective, payload = payload_view(
                tiered_key, free_values, tiered_dormant)
            assert effective.payment_mode == "free"
            assert effective.pricing_mode is PricingMode.FREE
            assert effective.price_xtr == 0
            assert effective.saved_pricing_mode == "tiers"
            assert effective.saved_price_xtr is None
            assert effective.saved_pricing_source == "global_product"
            assert len(effective.tiers) == 1
            assert effective.tiers[0].name == "1 час"
            assert effective.tiers[0].duration_seconds == 3600
            assert effective.tiers[0].price_xtr == 100
            assert effective.tier_effective_price(effective.tiers[0]) == 0
            assert payload["payment_mode"] == "free"
            assert payload["pricing_mode"] == "free"
            assert payload["has_tiers"] is True
            assert payload["tier_count"] == 1
            assert [(t["name"], t["duration_seconds"], t["price_xtr"],
                     t["effective_price_xtr"])
                    for t in payload["tiers"]] == [
                        ("1 час", 3600, 100, 0)]
            assert payload["saved_pricing_mode"] == "tiers"
            assert payload["local_pricing_override"] is False
            assert payload["price_state_raw"] == "zero"
            assert payload["price_xtr_raw"] == 0
            assert payload["price_label"] == "Бесплатно"
            assert payload["storefront_price_label"] == "Бесплатно"
            # Returning to paid restores the same saved grid at price 100.
            paid_cat = make_catalog(
                tiered_global, chat_id=CHAT, overrides=tiered_dormant,
                migration_state="applied")
            assert paid_cat.price_for_duration(tiered_key, 3600) == 100
            effective_paid, payload_paid = payload_view(
                tiered_key, tiered_global, tiered_dormant)
            assert effective_paid.pricing_mode is PricingMode.TIERS
            assert effective_paid.pricing_source is ConfigSource.GLOBAL_PRODUCT
            assert [t.price_xtr for t in effective_paid.tiers] == [100]
            assert [t["price_xtr"] for t in payload_paid["tiers"]] == [100]
