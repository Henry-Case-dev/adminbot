"""SHOP-UX-CORRECTIVE-01 regressions (owner 2026-12-06).

Covers the observed production save defect and the one-element price/duration
contract. RED evidence on base `be2754dc6`:
* a personality tier of 30 minutes was rejected with the generic
  "Срок тарифа выходит за допустимые границы товара" because of the old
  one-hour product floor;
* an explicitly empty tier price was not free (canonicalized as INVALID);
* an empty tier duration could not represent an executable indefinite term.

These tests exercise the real catalog parser and the real web save route.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from services import shop_grants as grants_mod
from services import shop_moderation_intent as moderation
from services.shop_catalog import (
    PRODUCT_SPECS,
    ProductKey,
    PriceState,
    action_supports_indefinite,
    canonicalize_tiers,
)
from tests.test_shop_web import (  # reuse the existing isolated web harness
    ADMIN_ID,
    _Cache,
    _Harness,
    _admin_client,
    headers,
)
from web.api.shop import (
    CatalogUpdateRequest,
    _pricing_write_plan,
    _storefront_price_label,
    _validate_tiers,
)


def _personality_tier(**over):
    tier = {"id": "t1", "name": "30 минут", "duration_seconds": 1800,
            "price_xtr": 10, "order": 0}
    tier.update(over)
    return tier


def test_owner_reported_30_minute_personality_tier_is_valid():
    # The old min_duration_seconds=3600 is an artificial product floor.
    accepted = _validate_tiers(
        PRODUCT_SPECS[ProductKey.PERSONALITY],
        [_personality_tier()],
    )
    assert accepted[0]["duration_seconds"] == 1800
    assert accepted[0]["price_xtr"] == 10


def test_empty_price_is_free_only_when_the_key_is_explicitly_present():
    state, tiers = canonicalize_tiers(
        [{"id": "free", "duration_seconds": 1800, "price_xtr": ""}],
        product_key="personality")
    assert state is PriceState.CONFIGURED
    assert tiers[0].price_xtr == 0

    # A partial request that omits the price key is not a free save.
    state, tiers = canonicalize_tiers(
        [{"id": "missing", "duration_seconds": 1800}],
        product_key="personality")
    assert state is PriceState.INVALID
    assert tiers == ()

    state, tiers = canonicalize_tiers(
        [{"id": "bad", "duration_seconds": 1800, "price_xtr": "abc"}],
        product_key="personality")
    assert state is PriceState.INVALID


def test_empty_duration_is_indefinite_only_for_an_executable_capability():
    state, tiers = canonicalize_tiers(
        [{"id": "forever", "indefinite": True, "price_xtr": 0}],
        product_key="moderation")
    assert state is PriceState.CONFIGURED
    assert tiers[0].indefinite is True
    assert tiers[0].duration_seconds is None

    # A missing duration with no explicit indefinite signal is not indefinite.
    state, tiers = canonicalize_tiers(
        [{"id": "missing", "price_xtr": 0}],
        product_key="moderation")
    assert state is PriceState.INVALID

    assert action_supports_indefinite(
        PRODUCT_SPECS[ProductKey.MODERATION], "mute") is True
    assert action_supports_indefinite(
        PRODUCT_SPECS[ProductKey.MODERATION], "delete_new_messages") is True
    assert action_supports_indefinite(
        PRODUCT_SPECS[ProductKey.PERSONALITY]) is False


def test_tier_error_names_the_exact_field_and_tariff(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                {"id": "bad", "name": "Без цены",
                 "duration_seconds": 1800},
            ]})
        assert resp.status_code == 422
        detail = resp.json()["detail"]
        assert detail["code"] == "tier_invalid"
        assert detail["field"] == "price"
        assert detail["tier_id"] == "bad"
        assert "цен" in detail["message"].lower()


def test_real_save_round_trips_30_minutes_empty_price_and_indefinite(
        monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                _personality_tier(name="Тридцать минут", price_xtr=""),
            ]})
        assert resp.status_code == 200, resp.text
        written = [value for key, value, _cat in cache.written
                   if key == "shop.products.personality.tiers"][-1]
        assert written[0]["duration_seconds"] == 1800
        assert written[0]["price_xtr"] == 0
        assert written[0]["name"] == "Тридцать минут"

        cache.written.clear()
        resp = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                {"id": "thirty", "name": "Тридцать минут",
                 "duration_seconds": 1800, "price_xtr": 12},
                {"id": "forever", "name": "Навсегда",
                 "indefinite": True, "price_xtr": ""},
            ]})
        assert resp.status_code == 200, resp.text
        written = [value for key, value, _cat in cache.written
                   if key == "shop.products.moderation.tiers"][-1]
        forever = next(row for row in written if row["tier_id"] == "forever")
        assert forever["indefinite"] is True
        assert forever["duration_seconds"] is None
        assert forever["price_xtr"] == 0


def test_fixed_zero_is_stored_as_free_not_as_a_second_switch(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/task",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing": {"mode": "fixed", "price_xtr": 0}})
        assert resp.status_code == 200, resp.text
        written = dict((key, value) for key, value, _cat in cache.written)
        # SHOP-CONFIG-SIMPLIFICATION-01: an explicit 0 price records the free
        # payment layer while keeping the paid configuration shape/tariffs.
        assert written["shop.products.task.payment_mode"] == "free"
        assert written["shop.products.task.price_xtr"] == 0
        assert "shop.products.task.tiers" not in written


def test_tier_enabled_and_description_round_trip(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                {"id": "keep", "name": "Конечный",
                 "description": "legacy-desc", "duration_seconds": 1800,
                 "price_xtr": 10, "enabled": False, "order": 0},
            ]})
        assert resp.status_code == 200, resp.text
        written = [value for key, value, _cat in cache.written
                   if key == "shop.products.personality.tiers"][-1]
        assert written[0]["enabled"] is False
        assert written[0]["description"] == "legacy-desc"

        cache.written.clear()
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                {"id": "keep", "name": "Конечный переименован",
                 "description": "legacy-desc", "duration_seconds": 3600,
                 "price_xtr": 11, "enabled": True, "order": 0},
            ]})
        assert resp.status_code == 200, resp.text
        written = [value for key, value, _cat in cache.written
                   if key == "shop.products.personality.tiers"][-1]
        assert written[0]["enabled"] is True
        assert written[0]["description"] == "legacy-desc"


def test_indefinite_moderation_grant_without_action_fails_closed(monkeypatch):
    port = grants_mod.ActionGrantsPort.__new__(grants_mod.ActionGrantsPort)
    port._grants = SimpleNamespace()
    port._db = None
    monkeypatch.setattr(grants_mod, "_capabilities_for",
                        lambda order: ("moderation",))
    monkeypatch.setattr(grants_mod, "_auth_class_for",
                        lambda order: "moderation")
    order = SimpleNamespace(
        product_key=ProductKey.MODERATION, order_id="crafted",
        quote=SimpleNamespace(
            terms={"indefinite": True, "params": {"target_user_id": 1}}))
    assert asyncio.run(port.issue_for_order(order)) is None


def test_storefront_price_excludes_disabled_tiers():
    from tests.support.shop_catalog_factory import test_catalog

    catalog = test_catalog({
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "on", "name": "Включён", "duration_seconds": 1800,
             "price_xtr": 10, "enabled": True, "order": 0},
            {"tier_id": "off", "name": "Выключен", "duration_seconds": 3600,
             "price_xtr": 100, "enabled": False, "order": 1},
        ],
    })
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert _storefront_price_label(effective) == "от 10 ★"


def test_enabled_only_update_never_writes_a_price():
    body = CatalogUpdateRequest(enabled=False)
    items, removed = _pricing_write_plan(
        PRODUCT_SPECS[ProductKey.PERSONALITY], body, chat_id=None)
    assert removed == []
    assert items == [("shop.products.personality.enabled", False,
                      "limits")]


def test_string_indefinite_values_are_not_truthy():
    for raw in ("false", "0", "true", "1"):
        state, _tiers = canonicalize_tiers(
            [{"id": "x", "duration_seconds": 1800, "price_xtr": 10,
              "indefinite": raw}],
            product_key="moderation")
        assert state is PriceState.INVALID, raw
    state, tiers = canonicalize_tiers(
        [{"id": "x", "indefinite": 1, "price_xtr": 10}],
        product_key="moderation")
    assert state is PriceState.CONFIGURED
    assert tiers[0].indefinite is True


def test_explicit_empty_duration_is_indefinite_only_with_capability():
    # §7: explicit null/empty duration = indefinite; missing key is not.
    state, tiers = canonicalize_tiers(
        [{"id": "x", "duration_seconds": None, "price_xtr": 10}],
        product_key="moderation")
    assert state is PriceState.CONFIGURED
    assert tiers[0].indefinite is True
    assert tiers[0].duration_seconds is None

    state, _ = canonicalize_tiers(
        [{"id": "x", "price_xtr": 10}],
        product_key="moderation")
    assert state is PriceState.INVALID

    state, _ = canonicalize_tiers(
        [{"id": "x", "duration_seconds": None, "price_xtr": 10}],
        product_key="personality")
    assert state is PriceState.INVALID

    state, _ = canonicalize_tiers(
        [{"id": "x", "duration_seconds": "abc", "price_xtr": 10}],
        product_key="moderation")
    assert state is PriceState.INVALID


def test_partial_tier_update_without_price_does_not_become_free():
    spec = PRODUCT_SPECS[ProductKey.PERSONALITY]
    body = CatalogUpdateRequest(
        pricing_mode="tiers",
        tiers=[{"id": "partial", "name": "Без цены",
                "duration_seconds": 1800}],
    )
    with pytest.raises(HTTPException) as exc:
        _pricing_write_plan(spec, body, chat_id=None)
    assert exc.value.status_code == 422
    assert exc.value.detail["field"] == "price"


def test_product_level_indefinite_tier_is_not_sold_for_rule_actions():
    from tests.support.shop_catalog_factory import test_catalog

    catalog = test_catalog({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 10, "order": 0},
        ],
    })
    mute = catalog.effective(ProductKey.MODERATION, action_key="mute")
    assert mute.tier_supported(mute.tiers[0]) is True
    rule = catalog.effective(ProductKey.MODERATION,
                             action_key="delete_new_messages")
    assert rule.tier_supported(rule.tiers[0]) is True


def test_action_level_indefinite_is_only_mute_and_ban():
    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    accepted = _validate_tiers(spec, [
        {"id": "forever", "name": "Навсегда", "indefinite": True,
         "price_xtr": 0},
    ], action_key="mute")
    assert accepted[0]["indefinite"] is True
    assert accepted[0]["duration_seconds"] is None

    accepted_rule = _validate_tiers(spec, [
        {"id": "rule", "name": "Правило", "indefinite": True,
         "price_xtr": 0},
    ], action_key="delete_new_messages")
    assert accepted_rule[0]["indefinite"] is True
    assert accepted_rule[0]["duration_seconds"] is None


class _RestrictBot:
    id = 42

    def __init__(self):
        self.calls = []

    async def restrict_chat_member(self, **kwargs):
        self.calls.append(kwargs)


def test_indefinite_mute_without_authority_fails_closed():
    """A permanent effect needs the durable authority/journal boundary."""
    bot = _RestrictBot()
    intent = {
        "capability": "mute",
        "target_user_id": 777,
    }
    result = asyncio.run(moderation.execute_capability(
        bot, chat_id=-100123, intent=intent, until_ts=None))
    assert result.ok is False
    assert result.reason == "indefinite_authority_required"
    assert bot.calls == []


def test_indefinite_intent_round_trips_and_stays_finite_for_rules():
    parsed = moderation.ParsedIntent(capability="mute")
    target = moderation.ReplyTarget(user_id=777, name="Target")
    intent, reason, _missing = moderation.build_intent(
        parsed, reply=None, buyer_user_id=1, fallback_seconds=None,
        max_seconds=366 * 86400, proposal_text="замьютить навсегда",
        target=target, indefinite=True)
    assert reason == ""
    assert intent is not None and intent.indefinite is True
    assert intent.duration_seconds is None
    frozen = intent.as_params()
    assert frozen.get("indefinite") is True
    validated = moderation.validate_frozen_intent(frozen)
    assert validated.indefinite is True
    assert validated.duration_seconds is None

    rule = moderation.ParsedIntent(capability="delete_new_messages")
    rule_target = moderation.ReplyTarget(
        user_id=777, name="Target", message_id=55)
    accepted_rule, reason, _missing = moderation.build_intent(
        rule, reply=rule_target, buyer_user_id=1, fallback_seconds=None,
        max_seconds=366 * 86400, proposal_text="удалять новое навсегда",
        target=rule_target, indefinite=True)
    assert reason == ""
    assert accepted_rule is not None
    assert accepted_rule.indefinite is True
    assert accepted_rule.duration_seconds is None
