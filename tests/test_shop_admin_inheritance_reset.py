"""SHOP-ADMIN-CONTROL-01 — return a chat price to global inheritance.

The editor presents one explicit action: delete this chat's price unit and
resolve the product from the global scope again. These tests exercise the
real server save plans and the real scoped resolver, independently of the
frontend text:

* explicit free/NULL and "no local value" stay different states;
* the reset deletes only the price unit (availability and unrelated settings
  survive);
* a tier grid is removed together with its mode/fixed price;
* global settings have no parent and reject ``inherit``;
* moderation's shared grid and action rules are reset coherently;
* the raw editor view reports a truthful ``local_pricing_override``.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from services.shop_catalog import (
    PRODUCT_SPECS,
    ProductKey,
    ShopCatalog,
)
from tests.support.shop_catalog_factory import (
    test_catalog as make_catalog,
    test_scope as make_scope,
)
from web.api.shop import (
    CatalogUpdateRequest,
    _moderation_write_plan,
    _pricing_write_plan,
    _raw_price_view,
)

CHAT_ID = -1005778012842
GLOBAL_PAID = {
    "shop.products.personality.pricing_mode": "fixed",
    "shop.products.personality.price_xtr": 100,
    "shop.products.personality.tiers": None,
    "limits.unrelated": 0.33,
}


def _spec(key: ProductKey):
    return PRODUCT_SPECS[key]


def _apply(overrides: dict, items, removed) -> dict:
    target = dict(overrides)
    for key, value, _category in items:
        target[key] = value
    for key in removed:
        target.pop(key, None)
    return target


def test_chat_reset_deletes_tiers_mode_and_price_but_keeps_other_settings():
    overrides = {
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "Час"},
        ],
        "shop.products.personality.enabled": False,
        "limits.chat_only": 0.42,
    }
    catalog = make_catalog(GLOBAL_PAID, chat_id=CHAT_ID,
                           overrides=overrides)
    local = catalog.effective(ProductKey.PERSONALITY)
    assert local.pricing_source.value == "chat_product"
    assert local.has_tiers

    items, removed = _pricing_write_plan(
        _spec(ProductKey.PERSONALITY),
        CatalogUpdateRequest(mode="inherit"),
        chat_id=CHAT_ID, catalog=catalog)

    assert items == []  # price reset writes nothing
    assert set(removed) == {
        "shop.products.personality.pricing_mode",
        "shop.products.personality.price_xtr",
        "shop.products.personality.tiers",
        "shop.products.personality.payment_mode",
    }
    after = _apply(overrides, items, removed)
    # Availability and every unrelated setting survive the price reset.
    assert after == {
        "shop.products.personality.enabled": False,
        "limits.chat_only": 0.42,
    }

    inherited = make_catalog(GLOBAL_PAID, chat_id=CHAT_ID, overrides=after)
    effective = inherited.effective(ProductKey.PERSONALITY)
    assert effective.pricing_source.value == "global_product"
    assert effective.pricing_mode.value == "fixed"
    assert effective.price_xtr == 100
    assert not effective.has_tiers


def test_explicit_local_free_resets_to_global_paid_not_the_other_way_round():
    overrides = {
        "shop.products.personality.pricing_mode": "free",
        "shop.products.personality.price_xtr": 0,
        "shop.products.personality.tiers": None,
    }
    catalog = make_catalog(GLOBAL_PAID, chat_id=CHAT_ID,
                           overrides=overrides)
    assert catalog.effective(ProductKey.PERSONALITY).price_xtr == 0

    items, removed = _pricing_write_plan(
        _spec(ProductKey.PERSONALITY),
        CatalogUpdateRequest(mode="inherit"),
        chat_id=CHAT_ID, catalog=catalog)
    after = _apply(overrides, items, removed)
    assert after == {}

    inherited = make_catalog(GLOBAL_PAID, chat_id=CHAT_ID, overrides=after)
    effective = inherited.effective(ProductKey.PERSONALITY)
    # An explicit local free override does not survive as a hidden free price.
    assert effective.price_xtr == 100
    assert effective.pricing_source.value == "global_product"


def test_absent_local_price_stays_inherited_and_global_reset_is_explicit_free():
    inherited = make_catalog(GLOBAL_PAID, chat_id=CHAT_ID)
    effective = inherited.effective(ProductKey.PERSONALITY)
    assert effective.pricing_source.value == "global_product"

    with pytest.raises(HTTPException) as excinfo:
        _pricing_write_plan(
            _spec(ProductKey.PERSONALITY),
            CatalogUpdateRequest(mode="inherit"),
            chat_id=None, catalog=inherited)
    assert excinfo.value.status_code == 422

    # The existing global reset contract is unchanged: it explicitly marks
    # the product free instead of deleting the only price source.
    global_catalog = make_catalog(GLOBAL_PAID)
    items, _removed = _pricing_write_plan(
        _spec(ProductKey.PERSONALITY),
        CatalogUpdateRequest(reset=True),
        chat_id=None, catalog=global_catalog)
    values = {key: value for key, value, _category in items}
    # SHOP-CONFIG-SIMPLIFICATION-01: free is a separate payment-mode layer;
    # saved pricing/tariffs stay untouched for a later return to paid.
    assert values["shop.products.personality.payment_mode"] == "free"
    assert "shop.products.personality.pricing_mode" not in values
    assert "shop.products.personality.price_xtr" not in values
    assert "shop.products.personality.tiers" not in values


MODERATION_GRID = [
    {"tier_id": "g1", "name": "Час", "duration_seconds": 3600,
     "price_xtr": 100},
    {"tier_id": "g2", "name": "Сутки", "duration_seconds": 86400,
     "price_xtr": 500},
]
MODERATION_ACTIONS = {
    "mute": {"mode": "free_upto", "free_upto_seconds": 86400},
    "temp_ban": {"mode": "tiers"},
    "unban": {"price_xtr": 300},
    "kick": {"price_xtr": 0},
}


def _global_moderation() -> dict:
    body = CatalogUpdateRequest(
        tiers=[dict(row) for row in MODERATION_GRID],
        action_pricing={key: dict(value)
                        for key, value in MODERATION_ACTIONS.items()})
    items, removed = _moderation_write_plan(
        _spec(ProductKey.MODERATION), body, chat_id=None,
        catalog=make_catalog({}))
    values: dict = {}
    return _apply(values, items, removed)


def test_moderation_reset_removes_grid_and_action_rules_but_keeps_switches():
    values = _global_moderation()
    overrides = {
        "shop.products.moderation.tiers": [
            {"tier_id": "c1", "name": "Два часа", "duration_seconds": 7200,
             "price_xtr": 40},
        ],
        "shop.moderation.actions.mute.pricing_mode": "free",
        "shop.moderation.actions.mute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 999,
        "shop.moderation.actions.kick.enabled": False,
        "shop.products.moderation.enabled": False,
        "limits.unrelated": 0.42,
    }
    catalog = make_catalog(values, chat_id=CHAT_ID, overrides=overrides)
    assert catalog.price_for_duration(
        ProductKey.MODERATION, 7200) == 40
    assert catalog.effective(
        ProductKey.MODERATION, action_key="unban").price_xtr == 999

    items, removed = _moderation_write_plan(
        _spec(ProductKey.MODERATION),
        CatalogUpdateRequest(mode="inherit"),
        chat_id=CHAT_ID, catalog=catalog)

    assert items == []
    assert "shop.products.moderation.tiers" in removed
    assert "shop.moderation.actions.mute.pricing_mode" in removed
    assert "shop.moderation.actions.mute.free_upto_seconds" in removed
    assert "shop.moderation.actions.unban.price_xtr" in removed
    # Availability switches are not part of the price unit.
    assert "shop.moderation.actions.kick.enabled" not in removed
    assert "shop.products.moderation.enabled" not in removed

    after = _apply(overrides, items, removed)
    assert after["shop.moderation.actions.kick.enabled"] is False
    assert after["shop.products.moderation.enabled"] is False
    assert after["limits.unrelated"] == 0.42
    assert not any("price_xtr" in key or "pricing_mode" in key
                   or key.endswith(".tiers") for key in after)

    inherited = make_catalog(values, chat_id=CHAT_ID, overrides=after)
    # The global grid and action prices are effective again.
    assert inherited.price_for_duration(
        ProductKey.MODERATION, 3600) == 100
    assert inherited.effective(
        ProductKey.MODERATION, action_key="unban").price_xtr == 300
    assert inherited.effective(
        ProductKey.MODERATION, action_key="mute").pricing_mode.value \
        == "free_upto"

    with pytest.raises(HTTPException) as excinfo:
        _moderation_write_plan(
            _spec(ProductKey.MODERATION),
            CatalogUpdateRequest(mode="inherit"),
            chat_id=None, catalog=make_catalog(values))
    assert excinfo.value.status_code == 422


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


def _raw_view(monkeypatch, overrides, values, *, chat_id=CHAT_ID,
              key=ProductKey.PERSONALITY):
    scope = make_scope(chat_id=chat_id, overrides=overrides)
    service = SimpleNamespace(resolver=_Resolver(scope))
    monkeypatch.setattr("web.api.shop.get_shop_service", lambda: service)
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(cache=_Cache(values))))
    return _raw_price_view(request, _spec(key), chat_id=chat_id)


def test_raw_view_reports_local_override_only_when_a_price_key_exists(monkeypatch):
    values = {"shop.products.personality.price_xtr": 100}
    owned = _raw_view(
        monkeypatch,
        {"shop.products.personality.price_xtr": 0,
         "shop.products.personality.pricing_mode": "free"},
        values)
    assert owned["local_pricing_override"] is True
    assert owned["price_state_raw"] == "zero"

    inherited = _raw_view(monkeypatch, {}, values)
    assert inherited["local_pricing_override"] is False

    # Availability is a separate axis, not a price override.
    availability_only = _raw_view(
        monkeypatch, {"shop.products.personality.enabled": False}, values)
    assert availability_only["local_pricing_override"] is False

    global_scope = _raw_view(
        monkeypatch, {"shop.products.personality.price_xtr": 0},
        values, chat_id=None)
    assert global_scope["local_pricing_override"] is False


def test_raw_view_reports_moderation_action_price_override(monkeypatch):
    values = _global_moderation()
    overrides = {
        "shop.moderation.actions.unban.price_xtr": 999,
        "shop.moderation.actions.kick.enabled": False,
    }
    view = _raw_view(monkeypatch, overrides, values,
                     key=ProductKey.MODERATION)
    assert view["local_pricing_override"] is True

    availability_only = _raw_view(
        monkeypatch, {"shop.moderation.actions.kick.enabled": False}, values,
        key=ProductKey.MODERATION)
    assert availability_only["local_pricing_override"] is False
