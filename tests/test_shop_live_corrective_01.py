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
    AuthorizationSource,
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    PriceState,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from tests.support.shop_catalog_factory import (
    test_catalog as make_scoped_catalog,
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


def _moderation_values(*, fixed_price=3):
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
    return values


def _moderation_catalog(*, fixed_price=3):
    return ShopCatalog(settings=MappingSettings(
        _moderation_values(fixed_price=fixed_price)))


def test_fixed_only_moderation_actions_need_their_own_price():
    catalog = _moderation_catalog()
    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    # A product grid/price is not a one-shot price; every action must have its
    # own explicit value (or stay unconfigured, not free).
    for action in FIXED_ONLY_ACTIONS:
        effective = catalog.effective(ProductKey.MODERATION, action_key=action)
        assert effective.price_state.value == "invalid", action
        assert effective.pricing_issue == "action_price_missing", action

    priced = ShopCatalog(settings=MappingSettings({
        **_moderation_values(),
        **{f"shop.moderation.actions.{action}.price_xtr": 3
           for action in FIXED_ONLY_ACTIONS},
    }))
    for action in FIXED_ONLY_ACTIONS:
        effective = priced.effective(ProductKey.MODERATION, action_key=action)
        assert effective.pricing_mode.value == "fixed", action
        assert effective.price_state.value == "configured", action
        assert effective.price_xtr == 3, action
        availability = _product_availability(effective, spec, -100123)
        assert availability["state"] == "available", (action, availability)

    bare = _moderation_catalog(fixed_price=None)
    for action in FIXED_ONLY_ACTIONS:
        effective = bare.effective(ProductKey.MODERATION, action_key=action)
        assert effective.price_state.value == "invalid", action


def test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only():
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
    assert "shop.products.moderation.tiers" in keys
    # The old product pricing mode/price are removed, not written as a second
    # source; long actions own their modes and one-shots own their prices.
    assert "shop.products.moderation.pricing_mode" not in keys
    assert "shop.products.moderation.price_xtr" not in keys

    only_indefinite = CatalogUpdateRequest(
        mode="set", pricing={"mode": "tiers"}, tiers=[
            {"id": "inf", "name": "Навсегда", "indefinite": True,
             "price_xtr": 0, "order": 0},
        ])
    with pytest.raises(HTTPException) as exc:
        _pricing_write_plan(spec, only_indefinite, chat_id=None)
    assert exc.value.status_code == 422
    assert "конечным сроком" in str(exc.value.detail)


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
    previous_cache = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(pg))
    try:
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
    finally:
        chat_params.set_chat_params_cache(previous_cache)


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
    previous_cache = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(pg))
    try:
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
    finally:
        chat_params.set_chat_params_cache(previous_cache)


# --- owner privilege vs public commercial price (2026-12-07) -------------
KICK_CHAT = -1007777000123
KICK_TARGET = 5005
MEMBER_ID = 999999999


def _tier_only_moderation_catalog(*, chat_id=KICK_CHAT,
                                  global_values=None):
    """Real scoped catalog: a product-level duration grid, no fixed price."""
    values = {
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "h1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 12, "order": 0},
        ],
    }
    values.update(global_values or {})
    if chat_id is None:
        return make_scoped_catalog(values)
    return make_scoped_catalog(values, chat_id=chat_id)


def _kick_context(viewer):
    return OfferContext(
        chat_id=KICK_CHAT, viewer=viewer,
        target={"action": "kick", "target_user_id": KICK_TARGET},
        vote_available=True, executor_available=True, target_available=True)


def test_owner_invalid_one_shot_price_is_unavailable_like_member():
    """A missing required one-shot price blocks the owner like a member."""
    catalog = _tier_only_moderation_catalog()
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.INVALID  # reported base state
    owner = ViewerContext(user_id=ADMIN_ID, is_global_admin=True,
                          global_admin_acl=True)
    member = ViewerContext(user_id=MEMBER_ID)
    owner_offer = catalog.evaluate(
        ProductKey.MODERATION, _kick_context(owner))
    member_offer = catalog.evaluate(
        ProductKey.MODERATION, _kick_context(member))
    for offer in (owner_offer, member_offer):
        assert offer.can_purchase is False
        assert UnavailableReason.ACTION_PRICE_MISSING in offer.reasons
        assert AuthorizationSource.ADMIN_BYPASS not in offer.authorization_options
        with pytest.raises(OfferUnavailable):
            catalog.build_quote(
                ProductKey.MODERATION, _kick_context(owner),
                buyer_user_id=ADMIN_ID)
    assert owner_offer.reasons == member_offer.reasons


def test_owner_cannot_run_unknown_moderation_action():
    """An unknown action is not activated by the owner privilege."""
    catalog = _tier_only_moderation_catalog()
    viewer = ViewerContext(user_id=ADMIN_ID, is_global_admin=True,
                           global_admin_acl=True)
    context = OfferContext(
        chat_id=KICK_CHAT, viewer=viewer,
        target={"action": "self_destruct", "target_user_id": KICK_TARGET},
        vote_available=True, executor_available=True, target_available=True)
    offer = catalog.evaluate(ProductKey.MODERATION, context)
    assert offer.can_purchase is False
    assert UnavailableReason.TARGET_UNAVAILABLE in offer.reasons
    assert AuthorizationSource.ADMIN_BYPASS not in offer.authorization_options


def test_owner_free_never_clears_unreadable_critical_config():
    """A critical-config read failure is not a commercial-price error."""
    from services.shop_config import ShopScope

    scope = ShopScope(
        chat_id=KICK_CHAT, root={}, updated_at=None, available=False,
        source="chat", migration_state=None)
    catalog = ShopCatalog(scope=scope, settings=MappingSettings({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "h1", "duration_seconds": 3600, "price_xtr": 12}],
    }))
    viewer = ViewerContext(user_id=ADMIN_ID, is_global_admin=True,
                           global_admin_acl=True)
    offer = catalog.evaluate(ProductKey.MODERATION, _kick_context(viewer))
    assert offer.can_purchase is False
    assert UnavailableReason.CONFIG_INCOMPLETE in offer.reasons
    assert AuthorizationSource.ADMIN_BYPASS not in offer.authorization_options


def test_owner_invalid_price_does_not_bypass_disabled_or_vote():
    """The privilege waives payment only; technical prerequisites stay."""
    catalog = _tier_only_moderation_catalog()
    viewer = ViewerContext(user_id=ADMIN_ID, is_global_admin=True,
                           global_admin_acl=True)
    base = dict(
        chat_id=KICK_CHAT, viewer=viewer,
        target={"action": "kick", "target_user_id": KICK_TARGET},
        vote_available=True, executor_available=True, target_available=True)
    disabled = catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(**{**base, "module_enabled": False}))
    assert disabled.can_purchase is False
    assert UnavailableReason.MODULE_DISABLED in disabled.reasons

    product_off = _tier_only_moderation_catalog(global_values={
        "shop.products.moderation.enabled": False})
    off_offer = product_off.evaluate(
        ProductKey.MODERATION, OfferContext(**base))
    assert off_offer.can_purchase is False
    assert UnavailableReason.PRODUCT_DISABLED in off_offer.reasons

    no_vote = catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(**{**base, "vote_available": False}))
    assert no_vote.can_purchase is False
    assert UnavailableReason.VOTE_UNAVAILABLE in no_vote.reasons
    with pytest.raises(OfferUnavailable):
        catalog.build_quote(ProductKey.MODERATION,
                            OfferContext(**{**base, "vote_available": False}),
                            buyer_user_id=ADMIN_ID)

    no_executor = catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(**{**base, "executor_available": False}))
    assert no_executor.can_purchase is False
    assert UnavailableReason.EXECUTOR_UNAVAILABLE in no_executor.reasons


def test_member_without_fixed_action_price_stays_unavailable():
    """The owner privilege is not a general price-error bypass."""
    catalog = _tier_only_moderation_catalog()
    viewer = ViewerContext(user_id=MEMBER_ID)
    offer = catalog.evaluate(ProductKey.MODERATION, _kick_context(viewer))
    assert offer.can_purchase is False
    assert UnavailableReason.ACTION_PRICE_MISSING in offer.reasons
    assert AuthorizationSource.ADMIN_BYPASS not in offer.authorization_options
    with pytest.raises(OfferUnavailable):
        catalog.build_quote(ProductKey.MODERATION, _kick_context(viewer),
                            buyer_user_id=MEMBER_ID)


def test_fixed_only_actions_accept_their_own_admin_price_in_one_save():
    """All one-shot actions can be configured explicitly in the same product
    save; no product fixed price is invented or inherited."""
    bare = _tier_only_moderation_catalog(chat_id=None)
    body = CatalogUpdateRequest(
        mode="set", pricing={"mode": "tiers"},
        tiers=[{"id": "h1", "name": "1 час", "duration_seconds": 3600,
                "price_xtr": 12, "order": 0}],
        action_pricing={
            action: {"price_xtr": 7, "enabled": True}
            for action in FIXED_ONLY_ACTIONS
        })
    items, _removed = _pricing_write_plan(
        PRODUCT_SPECS[ProductKey.MODERATION], body, chat_id=None,
        catalog=bare)
    written = {key: value for key, value, _cat in items}
    for action in FIXED_ONLY_ACTIONS:
        assert written[f"shop.moderation.actions.{action}.price_xtr"] == 7
        assert f"shop.moderation.actions.{action}.pricing_mode" not in written
    preview = bare.preview_with(items, _removed)
    for action in FIXED_ONLY_ACTIONS:
        effective = preview.effective(ProductKey.MODERATION, action_key=action)
        assert effective.price_state is PriceState.CONFIGURED, action
        assert effective.price_xtr == 7, action


def test_admin_route_saves_all_one_shot_prices_in_one_unit(monkeypatch):
    """The real admin route accepts per-action settings and validates them."""
    bare = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "h1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 12, "order": 0},
        ],
    }))
    cache = _Cache()
    cache.pg_available = True
    h = _Harness(catalog=bare)
    payload = {
        "pricing": {"mode": "tiers", "tiers": [
            {"id": "h1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 12, "order": 0},
        ]},
        "action_pricing": {
            action: {"price_xtr": 4, "enabled": True}
            for action in FIXED_ONLY_ACTIONS
        },
    }
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=headers(ADMIN_ID, chat_id=None), json=payload)
        assert resp.status_code == 200, resp.text
        written = {key: value for key, value, _cat in cache.written}
        for action in FIXED_ONLY_ACTIONS:
            assert written[
                f"shop.moderation.actions.{action}.price_xtr"] == 4
            assert f"shop.moderation.actions.{action}.pricing_mode" \
                not in written

    # Per-action settings alone are also a valid unit (no grid write).
    cache_actions = _Cache()
    cache_actions.pg_available = True
    h_actions = _Harness(catalog=bare)
    with _admin_client(monkeypatch, h_actions, cache_actions) as client:
        resp = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"mode": "set", "action_pricing": {
                action: {"price_xtr": 0}
                for action in FIXED_ONLY_ACTIONS}})
        assert resp.status_code == 200, resp.text
        written = {key: value for key, value, _cat in cache_actions.written}
        for action in FIXED_ONLY_ACTIONS:
            assert written[
                f"shop.moderation.actions.{action}.price_xtr"] == 0

    # A grid-only save is valid; unconfigured one-shot actions stay
    # unavailable rather than blocking every unrelated admin save.
    fresh = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "h1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 12, "order": 0},
        ],
    }))
    cache2 = _Cache()
    cache2.pg_available = True
    h2 = _Harness(catalog=fresh)
    with _admin_client(monkeypatch, h2, cache2) as client:
        resp = client.post(
            "/api/shop/admin/catalog/moderation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing": {"mode": "tiers", "tiers": [
                {"id": "h1", "name": "1 час", "duration_seconds": 3600,
                 "price_xtr": 12, "order": 0}]}})
        assert resp.status_code == 200, resp.text


def test_action_endpoint_saves_own_fixed_price_without_inheritance(monkeypatch):
    """A one-shot action endpoint writes its own price; product values never
    become a hidden inherited one-shot price."""
    priced = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 3,
    }))
    cache = _Cache()
    cache.pg_available = True
    h = _Harness(catalog=priced)
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/moderation/kick",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"price_xtr": 9, "enabled": True})
        assert resp.status_code == 200, resp.text
        written = {key: value for key, value, _cat in cache.written}
        assert written["shop.moderation.actions.kick.price_xtr"] == 9
        assert "shop.moderation.actions.kick.pricing_mode" not in written

    # Sending no price is not an implicit free/inherit action; the route
    # rejects an empty request instead of inventing a value.
    cache2 = _Cache()
    cache2.pg_available = True
    h2 = _Harness(catalog=priced)
    with _admin_client(monkeypatch, h2, cache2) as client:
        resp = client.post(
            "/api/shop/admin/moderation/kick",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing": {}})
        assert resp.status_code == 422, resp.text


def test_one_chat_action_price_does_not_change_another_chat():
    global_values = {
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "h1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 12, "order": 0},
        ],
    }
    chat_a = make_scoped_catalog(global_values, chat_id=-100111)
    chat_b = make_scoped_catalog(global_values, chat_id=-100222)
    body = CatalogUpdateRequest(
        action_pricing={action: {"price_xtr": 0}
                        for action in FIXED_ONLY_ACTIONS})
    items, removed = _pricing_write_plan(
        PRODUCT_SPECS[ProductKey.MODERATION], body, chat_id=-100111,
        catalog=chat_a)
    preview_a = chat_a.preview_with(items, removed)
    preview_b = chat_b.preview_with([], frozenset())
    for action in FIXED_ONLY_ACTIONS:
        assert preview_a.effective(
            ProductKey.MODERATION, action_key=action).price_xtr == 0, action
        # The other chat keeps its own unresolved state; it must not inherit
        # a local write made in a sibling chat.
        assert preview_b.effective(
            ProductKey.MODERATION, action_key=action).price_state is \
            PriceState.INVALID, action
