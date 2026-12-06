"""SHOP-LIVE-01/02/03 live regressions on 2.58.316.

Covers the three production blockers found by live acceptance:
* a product-level moderation tier grid must not invalidate fixed-only actions;
* a finite-only product cannot save an empty term (no silent 3600 default);
* the first per-chat save must create the scope profile instead of 409.
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from services import chat_params
from services.shop_catalog import (
    MODERATION_ACTION_POLICIES,
    PRODUCT_SPECS,
    MappingSettings,
    ProductKey,
    ShopCatalog,
)
from tests.test_chat_params import _FakeConn, _FakePg
from tests.test_shop_web import (
    ADMIN_ID,
    _Cache,
    _Harness,
    _admin_client,
    headers,
)
from web.api.shop import (
    CatalogUpdateRequest,
    _pricing_write_plan,
    _product_availability,
)


FIXED_ONLY_ACTIONS = tuple(
    action for action, policy in MODERATION_ACTION_POLICIES.items()
    if policy == "fixed_only"
)
NEW_DM = 9191771888
NEW_GROUP = -1007777000999


def _moderation_catalog(*, fixed_price=3):
    values = {
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "f30", "name": "30 мин",
             "duration_seconds": 1800, "price_xtr": 12, "order": 0},
            {"tier_id": "inf", "name": "Навсегда", "indefinite": True,
             "duration_seconds": None, "price_xtr": 0, "order": 1},
        ],
    }
    if fixed_price is not None:
        values["shop.products.moderation.price_xtr"] = fixed_price
    return ShopCatalog(settings=MappingSettings(values))


def test_fixed_only_moderation_actions_survive_product_tier_grid():
    catalog = _moderation_catalog()
    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    for action in FIXED_ONLY_ACTIONS:
        effective = catalog.effective(ProductKey.MODERATION, action_key=action)
        assert effective.pricing_mode.value == "fixed", action
        assert effective.price_state.value == "configured", action
        assert effective.pricing_issue is None, action
        assert effective.price_xtr == 3, action
        availability = _product_availability(effective, spec, -100123)
        assert availability["state"] == "available", (action, availability)

    # Without a compatible fixed/free value a fixed-only action stays invalid;
    # the save guard below rejects that state instead of inventing a price.
    bare = _moderation_catalog(fixed_price=None)
    for action in FIXED_ONLY_ACTIONS:
        effective = bare.effective(ProductKey.MODERATION, action_key=action)
        assert effective.price_state.value == "invalid", action


def test_moderation_tier_plan_keeps_fixed_price_and_rejects_indefinite_only():
    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    mixed = CatalogUpdateRequest(
        mode="set", pricing={"mode": "tiers"}, tiers=[
            {"id": "f30", "name": "30 мин", "duration_seconds": 1800,
             "price_xtr": 12, "order": 0},
            {"id": "inf", "name": "Навсегда", "indefinite": True,
             "price_xtr": 0, "order": 1},
        ])
    items, _removed = _pricing_write_plan(spec, mixed, chat_id=None)
    keys = [key for key, _value, _cat in items]
    assert "shop.products.moderation.pricing_mode" in keys
    assert "shop.products.moderation.tiers" in keys
    assert "shop.products.moderation.price_xtr" not in keys, (
        "the compatible fixed price must survive a product tier save")

    only_indefinite = CatalogUpdateRequest(
        mode="set", pricing={"mode": "tiers"}, tiers=[
            {"id": "inf", "name": "Навсегда", "indefinite": True,
             "price_xtr": 0, "order": 0},
        ])
    with pytest.raises(HTTPException) as exc:
        _pricing_write_plan(spec, only_indefinite, chat_id=None)
    assert exc.value.status_code == 422
    message = str(exc.value.detail)
    assert "delete_new_messages" in message
    assert "media_restrict" in message

    # A fixed-only action without a compatible fixed/free value blocks the
    # product-level tier switch instead of silently becoming unexecutable.
    bare = _moderation_catalog(fixed_price=None)
    with pytest.raises(HTTPException) as exc:
        _pricing_write_plan(spec, mixed, chat_id=None, catalog=bare)
    assert exc.value.status_code == 422
    assert "permanent_ban" in str(exc.value.detail)


def test_personality_empty_or_indefinite_term_is_rejected_by_backend():
    spec = PRODUCT_SPECS[ProductKey.PERSONALITY]
    cases = [
        ("explicit null + not indefinite",
         {"duration_seconds": None, "indefinite": False}),
        ("explicit indefinite", {"duration_seconds": None, "indefinite": True}),
        ("missing duration", {}),
    ]
    for label, duration in cases:
        tier = {"id": "p1", "name": "Без срока", "price_xtr": 0,
                "order": 0, **duration}
        body = CatalogUpdateRequest(mode="set",
                                    pricing={"mode": "tiers"}, tiers=[tier])
        with pytest.raises(HTTPException) as exc:
            _pricing_write_plan(spec, body, chat_id=None)
        assert exc.value.status_code == 422, label
        assert "duration" in str(exc.value.detail), label


class _PgCache(_Cache):
    def __init__(self, pg):
        super().__init__()
        self.pg_available = True
        self.pg = pg


def test_first_per_chat_shop_save_creates_profile_and_dm_defaults(monkeypatch):
    conn = _FakeConn()
    pg = _FakePg(conn)
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(pg))
    cache = _PgCache(pg)
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/task",
            headers=headers(ADMIN_ID, chat_id=NEW_DM),
            json={"pricing": {"mode": "fixed", "price_xtr": 7}})
        assert resp.status_code == 200, resp.text

        assert NEW_DM in conn.profiles
        root = chat_params._load_chat_params(
            conn.profiles[NEW_DM]["chat_params"])
        overrides = root.get("overrides") or {}
        assert overrides["shop.products.task.price_xtr"] == 7
        assert overrides["shop.products.task.pricing_mode"] == "fixed"
        # The first DM write must not lose the canonical heavy-module OFF
        # defaults created by ensure_scope_profile semantics.
        assert overrides["memory.dream_enabled"] is False
        assert overrides["flags.summary_enabled"] is False

        # Re-read through the canonical cache after the write.
        readback = asyncio.run(
            chat_params.get_chat_params_cache().get_chat_params(NEW_DM))
        assert (readback.get("overrides") or {}).get(
            "shop.products.task.price_xtr") == 7

        # A second save uses the normal optimistic path and still succeeds.
        second = client.post(
            "/api/shop/admin/catalog/task",
            headers=headers(ADMIN_ID, chat_id=NEW_DM),
            json={"pricing": {"mode": "fixed", "price_xtr": 9},
                  "expected_updated_at": resp.json()["product"].get(
                      "updated_at")})
        assert second.status_code == 200, second.text
        root2 = chat_params._load_chat_params(
            conn.profiles[NEW_DM]["chat_params"])
        assert (root2.get("overrides") or {}).get(
            "shop.products.task.price_xtr") == 9


def test_ensure_profile_keeps_explicit_cas_conflict_for_absent_row():
    conn = _FakeConn()
    pg = _FakePg(conn)
    with pytest.raises(chat_params.ChatParamsConflict) as exc:
        asyncio.run(chat_params.set_chat_params(
            NEW_DM, {"overrides": {"shop.products.task.price_xtr": 7}},
            expected_updated_at="2020-01-01T00:00:00+00:00",
            ensure_profile=True, dm=True, pg=pg))
    assert exc.value.current_updated_at is None
    assert NEW_DM not in conn.profiles


def test_first_group_scope_save_creates_default_profile(monkeypatch):
    conn = _FakeConn()
    pg = _FakePg(conn)
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(pg))
    cache = _PgCache(pg)
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/task",
            headers=headers(ADMIN_ID, chat_id=NEW_GROUP),
            json={"pricing": {"mode": "fixed", "price_xtr": 5}})
        assert resp.status_code == 200, resp.text
        assert NEW_GROUP in conn.profiles
        root = chat_params._load_chat_params(
            conn.profiles[NEW_GROUP]["chat_params"])
        assert (root.get("overrides") or {}).get(
            "shop.products.task.price_xtr") == 5
