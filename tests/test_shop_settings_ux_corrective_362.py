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
