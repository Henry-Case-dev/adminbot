"""SHOP-CONFIG-SIMPLIFICATION-01 — free payment modes without tariff loss.

Owner source: plans/owner_inputs/2026-12-16-shop-config-simplification.md.
Exercises the real scoped resolver, save plans, storefront projection, natural
moderation intake and admin endpoint; no production access.
"""
from __future__ import annotations

import json
import types
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from config.settings import settings
from handlers import shop as handlers_shop
from services import shop_panel as panel
from services import shop_votes as votes
from services.shop_catalog import (
    GLOBAL_PAYMENT_MODE_FREE,
    GLOBAL_PAYMENT_MODE_KEY,
    GLOBAL_PAYMENT_MODE_SERVICES,
    OfferContext,
    PriceState,
    PricingMode,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
    action_supports_indefinite,
)
from services.shop_commercial_display import (
    moderation_action_views,
    offer_price_display,
    order_price_display,
)
from services.shop_config import ShopScope
from services.shop_moderation_intent import ReplyTarget
from services.shop_service import ShopProductOffer
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.support.vote_simulation import build_stack
from tests.test_shop_web import (
    ADMIN_ID,
    USER_ID,
    _Cache,
    _Harness,
    _admin_client,
    headers,
)
from web.api import deps as deps_mod
from web.api import shop as shop_api
from web.api.shop import (
    CatalogUpdateRequest,
    _moderation_write_plan,
    _payment_mode_write_items,
    _pricing_write_plan,
)

CHAT = -1005778012842
OTHER_CHAT = -1001111111111
MEMBER = 9191771888
TARGET = 7005
DAY = 86400
HOUR = 3600
WEEK = 7 * DAY


def _apply(values: dict, items, removed) -> dict:
    out = dict(values)
    for key, value, _category in items:
        out[key] = value
    for key in removed:
        out.pop(key, None)
    return out


def _moderation_catalog(*, values=None, chat_id=None, overrides=None):
    return make_catalog(values or {}, chat_id=chat_id, overrides=overrides,
                        migration_state="applied")


def _member_offer(catalog, product_key, *, action_key=None, duration=900,
                  indefinite=False, chat_id=CHAT):
    target = ({"action_key": action_key, "target_user_id": TARGET,
               "chat_id": chat_id} if action_key else None)
    return catalog.evaluate(
        product_key,
        OfferContext(
            chat_id=chat_id, viewer=ViewerContext(user_id=MEMBER),
            target=target, executor_available=True, vote_available=True),
        duration_seconds=(None if indefinite else duration),
        indefinite=indefinite)


def _catalog_payload(catalog, chat_id=CHAT):
    class Service:
        async def catalog_for(self, _chat_id=None):
            return catalog

    previous = shop_api.get_shop_service
    shop_api.get_shop_service = lambda: Service()
    try:
        request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(cache=None)))
        user = SimpleNamespace(id=MEMBER)
        import asyncio
        return asyncio.run(shop_api.shop_catalog(
            request, user, x_chat_id=str(chat_id)))
    finally:
        shop_api.get_shop_service = previous


# ── resolver precedence ──────────────────────────────────────────────────

def test_global_shop_free_overrides_services_and_keeps_availability_axis():
    values = {
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 50,
        "shop.products.task.enabled": False,
        "shop.payment_mode": GLOBAL_PAYMENT_MODE_FREE,
    }
    catalog = make_catalog(
        values, chat_id=CHAT,
        overrides={"shop.products.personality.payment_mode": "paid"},
        migration_state="applied")
    personality = catalog.effective(ProductKey.PERSONALITY)
    # Global shop free has priority over the chat's explicit paid override.
    assert personality.pricing_mode is PricingMode.FREE
    assert personality.price_xtr == 0
    assert personality.enabled is True
    offer = _member_offer(catalog, ProductKey.PERSONALITY, duration=900)
    assert offer.can_purchase is True
    assert offer.price_kind == "free"
    assert offer.price_xtr == 0
    assert offer.effective_price_xtr == 0

    # A disabled service stays disabled under every payment mode.
    task = catalog.effective(ProductKey.TASK)
    assert task.enabled is False
    assert task.price_xtr == 0
    blocked = _member_offer(catalog, ProductKey.TASK, duration=0)
    assert blocked.can_purchase is False
    assert UnavailableReason.PRODUCT_DISABLED in blocked.reasons


def test_service_chat_modes_inherit_free_paid_precedence():
    base = {
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
    }
    # Global service free; chat inherit -> free.
    glob_free = {**base, "shop.products.personality.payment_mode": "free"}
    inherited = make_catalog(glob_free, chat_id=CHAT,
                             migration_state="applied")
    assert inherited.effective(ProductKey.PERSONALITY).price_xtr == 0
    # Chat explicit paid overrides the global service free.
    chat_paid = make_catalog(
        glob_free, chat_id=CHAT,
        overrides={"shop.products.personality.payment_mode": "paid"},
        migration_state="applied")
    assert chat_paid.effective(ProductKey.PERSONALITY).price_xtr == 100
    # Global service paid; chat explicit free -> free.
    chat_free = make_catalog(
        base, chat_id=CHAT,
        overrides={"shop.products.personality.payment_mode": "free"},
        migration_state="applied")
    assert chat_free.effective(ProductKey.PERSONALITY).pricing_mode \
        is PricingMode.FREE
    assert chat_free.effective(ProductKey.PERSONALITY).price_xtr == 0
    # Chat explicit inherit falls back to global service mode (paid).
    chat_inherit = make_catalog(
        base, chat_id=CHAT,
        overrides={"shop.products.personality.payment_mode": "inherit"},
        migration_state="applied")
    assert chat_inherit.effective(ProductKey.PERSONALITY).price_xtr == 100


# ── tariff/pricing preservation round-trips ──────────────────────────────

def test_global_service_free_toggle_preserves_and_restores_tiers():
    spec = shop_api.PRODUCT_SPECS[ProductKey.PERSONALITY]
    grid = [
        {"id": "h", "name": "Час", "duration_seconds": HOUR,
         "price_xtr": 100},
        {"id": "d", "name": "День", "duration_seconds": DAY,
         "price_xtr": 500, "order": 1},
    ]
    values = {}
    values = _apply(values, *_pricing_write_plan(
        spec, CatalogUpdateRequest(pricing_mode="tiers", tiers=grid),
        chat_id=None))
    before = values["shop.products.personality.tiers"]
    # Toggle to free: only the free-mode layer key changes.
    free_items, free_removed = _pricing_write_plan(
        spec, CatalogUpdateRequest(payment_mode="free"), chat_id=None)
    assert free_removed == []
    assert {key for key, _value, _cat in free_items} == {
        "shop.products.personality.payment_mode"}
    values = _apply(values, free_items, free_removed)
    assert values["shop.products.personality.tiers"] == before
    free_catalog = make_catalog(values, migration_state="applied")
    effective = free_catalog.effective(ProductKey.PERSONALITY)
    assert effective.pricing_mode is PricingMode.FREE
    assert effective.price_xtr == 0
    assert effective.payment_mode == "free"
    assert free_catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER)),
        duration_seconds=900).price_xtr == 0

    # Return to paid: the original tariffs/durations/ids/prices return as-is.
    paid_items, paid_removed = _pricing_write_plan(
        spec, CatalogUpdateRequest(payment_mode="paid"), chat_id=None)
    values = _apply(values, paid_items, paid_removed)
    assert values["shop.products.personality.tiers"] == before
    paid = make_catalog(values, migration_state="applied")
    restored = paid.effective(ProductKey.PERSONALITY)
    assert restored.pricing_mode is PricingMode.TIERS
    assert [(t.tier_id, t.name, t.duration_seconds, t.price_xtr)
            for t in restored.tiers] == [
        ("h", "Час", HOUR, 100),
        ("d", "День", DAY, 500),
    ]
    assert paid.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER)),
        duration_seconds=HOUR).price_xtr == 100


def test_fixed_price_free_toggle_preserves_and_restores_price():
    spec = shop_api.PRODUCT_SPECS[ProductKey.TASK]
    values = _apply({}, *_pricing_write_plan(
        spec, CatalogUpdateRequest(pricing_mode="fixed", price_xtr=75),
        chat_id=None))
    free_items, free_removed = _pricing_write_plan(
        spec, CatalogUpdateRequest(payment_mode="free"), chat_id=None)
    values = _apply(values, free_items, free_removed)
    assert values["shop.products.task.price_xtr"] == 75
    free = make_catalog(values, migration_state="applied")
    assert free.effective(ProductKey.TASK).price_xtr == 0
    assert free.effective(ProductKey.TASK).saved_price_xtr == 75
    paid_items, paid_removed = _pricing_write_plan(
        spec, CatalogUpdateRequest(payment_mode="paid"), chat_id=None)
    values = _apply(values, paid_items, paid_removed)
    paid = make_catalog(values, migration_state="applied")
    assert paid.effective(ProductKey.TASK).price_xtr == 75
    assert paid.effective(ProductKey.TASK).pricing_mode is PricingMode.FIXED


def test_moderation_free_toggle_preserves_grid_and_action_settings():
    spec = shop_api.PRODUCT_SPECS[ProductKey.MODERATION]
    grid = [
        {"id": "h", "name": "Час", "duration_seconds": HOUR,
         "price_xtr": 100},
        {"id": "inf", "name": "Бессрочно", "indefinite": True,
         "price_xtr": 5000},
    ]
    body = CatalogUpdateRequest(
        tiers=grid,
        action_pricing={
            "mute": {"mode": "free_upto", "free_upto_seconds": DAY},
            "temp_ban": {"mode": "tiers"},
            "media_restrict": {"mode": "free"},
            "delete_new_messages": {"mode": "disabled"},
            "kick": {"price_xtr": 50},
            "unban": {"price_xtr": 0},
        })
    values = _moderation_catalog(values={})
    values = _apply({}, *_moderation_write_plan(
        spec, body, chat_id=None, catalog=values))
    snapshot = dict(values)
    free = _moderation_catalog(values=values)
    items, removed = _moderation_write_plan(
        spec, CatalogUpdateRequest(payment_mode="free"),
        chat_id=None, catalog=free)
    assert removed == []
    assert items == [
        ("shop.products.moderation.payment_mode", "free", "limits")]
    after = _apply(values, items, removed)
    for key in ("shop.products.moderation.tiers",
                "shop.moderation.actions.mute.pricing_mode",
                "shop.moderation.actions.mute.free_upto_seconds",
                "shop.moderation.actions.media_restrict.pricing_mode",
                "shop.moderation.actions.delete_new_messages.pricing_mode",
                "shop.moderation.actions.kick.price_xtr",
                "shop.moderation.actions.unban.price_xtr"):
        assert after[key] == snapshot[key]
    free_catalog = _moderation_catalog(values=after)
    # Allowed actions are free at arbitrary supported terms; disabled stays off.
    for action in ("mute", "temp_ban", "media_restrict", "kick", "unban"):
        offer = _member_offer(free_catalog, ProductKey.MODERATION,
                              action_key=action,
                              duration=900 if action in (
                                  "mute", "temp_ban", "media_restrict") else 0)
        assert offer.can_purchase is True, action
        assert offer.price_kind == "free", action
        assert offer.price_xtr == 0, action
    disabled = _member_offer(free_catalog, ProductKey.MODERATION,
                             action_key="delete_new_messages", duration=900)
    assert disabled.can_purchase is False
    assert UnavailableReason.PRODUCT_DISABLED in disabled.reasons
    # Return to paid restores grid and per-action rules exactly.
    paid_items, paid_removed = _moderation_write_plan(
        spec, CatalogUpdateRequest(payment_mode="paid"),
        chat_id=None, catalog=free_catalog)
    restored_values = _apply(after, paid_items, paid_removed)
    restored = _moderation_catalog(values=restored_values)
    mute = restored.effective(ProductKey.MODERATION, action_key="mute")
    assert mute.pricing_mode is PricingMode.FREE_UPTO
    assert mute.free_upto_seconds == DAY
    ban = _member_offer(restored, ProductKey.MODERATION,
                        action_key="temp_ban", duration=HOUR)
    assert ban.price_xtr == 100
    ban_indefinite = _member_offer(
        restored, ProductKey.MODERATION, action_key="temp_ban",
        indefinite=True)
    assert ban_indefinite.price_xtr == 5000
    # Grid itself is unchanged (same ids/durations/prices/order).
    assert restored.effective(ProductKey.MODERATION).tiers == \
        _moderation_catalog(values=snapshot).effective(
            ProductKey.MODERATION).tiers


# ── validation: free absence valid, corrupt/negative invalid ─────────────

def test_validation_zero_null_free_and_rejects_negative_corrupt():
    spec = shop_api.PRODUCT_SPECS[ProductKey.PERSONALITY]
    # Fixed price 0/NULL/empty is free, never a validation error.
    for price in (0, None, ""):
        items, removed = _pricing_write_plan(
            spec, CatalogUpdateRequest(pricing_mode="fixed",
                                       price_xtr=price),
            chat_id=None)
        values = _apply({}, items, removed)
        catalog = make_catalog(values, migration_state="applied")
        assert catalog.effective(ProductKey.PERSONALITY).price_xtr == 0
    # Negative fixed price is still rejected (Pydantic boundary).
    with pytest.raises(ValueError):
        CatalogUpdateRequest(pricing_mode="fixed", price_xtr=-1)
    # Negative tier price is still rejected.
    with pytest.raises(HTTPException) as exc:
        _pricing_write_plan(
            spec, CatalogUpdateRequest(
                pricing_mode="tiers",
                tiers=[{"id": "x", "name": "Час",
                        "duration_seconds": HOUR, "price_xtr": -5}]),
            chat_id=None)
    assert exc.value.status_code == 422
    # Corrupt stored negative price is INVALID, never silently free, even
    # with the free mode absent; corrupt tariff list stays INVALID in free.
    corrupt = make_catalog({
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": -5,
        "shop.products.personality.payment_mode": "free",
    }, migration_state="applied")
    eff = corrupt.effective(ProductKey.PERSONALITY)
    assert eff.price_state is PriceState.INVALID
    corrupt_tiers = make_catalog({
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "bad", "duration_seconds": HOUR, "price_xtr": -1}],
        "shop.products.personality.payment_mode": "free",
    }, migration_state="applied")
    assert corrupt_tiers.effective(ProductKey.PERSONALITY).price_state \
        is PriceState.INVALID
    # Free mode accepts absent/empty tariff config.
    absent = make_catalog({
        "shop.products.personality.payment_mode": "free",
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [],
    }, migration_state="applied")
    abs_eff = absent.effective(ProductKey.PERSONALITY)
    assert abs_eff.price_state is PriceState.CONFIGURED
    assert abs_eff.price_xtr == 0
    # Payment mode write validation.
    with pytest.raises(HTTPException):
        _payment_mode_write_items(spec, "bogus", chat_id=None)
    with pytest.raises(HTTPException):
        _payment_mode_write_items(spec, "inherit", chat_id=None)
    assert _payment_mode_write_items(spec, "inherit", chat_id=CHAT)[0] == [
        ("shop.products.personality.payment_mode", "inherit", "limits")]
    assert _payment_mode_write_items(spec, "inherit",
                                     chat_id=CHAT)[1] == []


def test_free_mode_zero_tiers_accepts_save_and_no_tariff_needed():
    spec = shop_api.PRODUCT_SPECS[ProductKey.MODERATION]
    catalog = _moderation_catalog(values={})
    items, removed = _moderation_write_plan(
        spec, CatalogUpdateRequest(payment_mode="free", tiers=[]),
        chat_id=None, catalog=catalog)
    values = _apply({}, items, removed)
    assert values["shop.products.moderation.payment_mode"] == "free"
    assert "shop.products.moderation.tiers" not in values
    saved = _moderation_catalog(values=values)
    assert saved.effective(ProductKey.MODERATION).price_xtr == 0


# ── durations and indefinite in free mode ────────────────────────────────

def test_free_arbitrary_durations_and_indefinite_without_tariffs():
    values = {
        "shop.products.moderation.payment_mode": "free",
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.media_restrict.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "tiers",
    }
    catalog = _moderation_catalog(values=values)
    for seconds in (15 * 60, 3 * HOUR, WEEK, 300 * DAY):
        offer = _member_offer(catalog, ProductKey.MODERATION,
                              action_key="mute", duration=seconds)
        assert offer.can_purchase is True, seconds
        assert offer.price_xtr == 0
        assert offer.duration_seconds == seconds
    indefinite = _member_offer(catalog, ProductKey.MODERATION,
                               action_key="temp_ban", indefinite=True)
    assert indefinite.can_purchase is True
    assert indefinite.indefinite is True
    assert indefinite.price_xtr == 0
    media_indef = _member_offer(catalog, ProductKey.MODERATION,
                                action_key="media_restrict",
                                indefinite=True)
    assert media_indef.can_purchase is True
    # Standing delete-new supports the same indefinite obligation semantics.
    delete_new = _member_offer(catalog, ProductKey.MODERATION,
                               action_key="delete_new_messages",
                               indefinite=True)
    assert delete_new.can_purchase is True
    assert delete_new.indefinite is True
    assert delete_new.price_xtr == 0
    finite_delete_new = _member_offer(
        catalog, ProductKey.MODERATION, action_key="delete_new_messages",
        duration=45 * 60)
    assert finite_delete_new.can_purchase is True
    assert finite_delete_new.price_xtr == 0
    # Personality is a finite temp session; indefinite stays unavailable.
    personality = make_catalog({
        "shop.products.personality.payment_mode": "free",
    }, chat_id=CHAT, migration_state="applied")
    assert _member_offer(personality, ProductKey.PERSONALITY,
                         duration=15 * 60).can_purchase is True
    assert _member_offer(personality, ProductKey.PERSONALITY,
                         indefinite=True).can_purchase is False


# ── ordinary storefront / Telegram presentation ──────────────────────────

def test_ordinary_member_storefront_and_telegram_show_simple_free():
    values = {
        "shop.payment_mode": "free",
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "paid", "name": "Час", "duration_seconds": HOUR,
             "price_xtr": 777}],
        "shop.products.moderation.tiers": [
            {"tier_id": "m1", "name": "Час", "duration_seconds": HOUR,
             "price_xtr": 333}],
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.media_restrict.pricing_mode": "free",
        "shop.moderation.actions.kick.price_xtr": 50,
    }
    catalog = make_catalog(values, chat_id=CHAT, migration_state="applied")
    payload = _catalog_payload(catalog)
    products = {row["key"]: row for row in payload["products"]}
    personality = products["personality"]
    assert personality["storefront_price_label"] == "Бесплатно"
    assert personality["price_label"] == "Бесплатно"
    assert personality["pricing_mode"] == "free"
    assert personality["privilege_label"] == ""
    moderation = products["moderation"]
    assert moderation["storefront_price_label"] == "Бесплатно"
    for row in moderation["moderation"]["display_actions"]:
        assert row["condition_label"] == "Бесплатно", row
    # Telegram card uses the same canonical offer and never stale prices.
    offer = _member_offer(catalog, ProductKey.PERSONALITY, duration=HOUR)
    assert offer.effective_price_xtr == 0
    view = panel.product_view(ShopProductOffer(
        offer.product, offer.effective, (offer,)))
    assert "Бесплатно" in view.text
    assert "777 ★" not in view.text
    assert "Для вас бесплатно" not in view.text
    # Moderation action projection from the same catalog is simple/free.
    actions = {row["key"]: row
               for row in moderation_action_views(catalog)}
    assert actions["mute"]["condition_label"] == "Бесплатно"
    assert actions["kick"]["condition_label"] == "Бесплатно"


@pytest.mark.asyncio
async def test_telegram_free_product_card_ignores_saved_paid_tariffs(tmp_path):
    catalog = _moderation_catalog(values={
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "m1", "name": "Час", "duration_seconds": HOUR,
             "price_xtr": 25, "order": 0},
            {"tier_id": "m2", "name": "День", "duration_seconds": DAY,
             "price_xtr": 100, "order": 1},
        ],
        "shop.products.moderation.payment_mode": "free",
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.media_restrict.pricing_mode": "tiers",
    })
    stack = await build_stack(
        tmp_path, price=0, member_count=6,
        members={MEMBER: "member", TARGET: "member", 7002: "member",
                 7003: "member", 7004: "member"},
        catalog=catalog, access_port=_RoleAccess({MEMBER: {}}))
    try:
        views = await stack.service.list_offers(
            user_id=MEMBER, chat_id=CHAT)
        moderation = next(
            v for v in views if v.product.key is ProductKey.MODERATION)
        # Saved paid grid stays persisted for the admin editor, but the member
        # Telegram card presents one canonical free action and no stale grid.
        assert len(moderation.effective.tiers) == 2
        assert len(moderation.offers) == 1
        view = panel.product_view(moderation, viewer_user_id=MEMBER,
                                  chat_id=CHAT)
        assert "Стоимость: Бесплатно" in view.text
        assert "Тарифы:" not in view.text
        assert "Час · 1 час" not in view.text
        assert "День · 1 день" not in view.text
        assert "25 ★" not in view.text and "100 ★" not in view.text
        labels = [b.text for row in view.rows for b in row]
        start_data = [b.data for row in view.rows for b in row
                      if str(b.data or "").startswith(
                          "sp:start:moderation:")]
        assert len(start_data) == 1
        assert "Предложить модерацию" in labels
        assert not any("★" in label for label in labels)
    finally:
        try:
            stack.store.close()
        except Exception:
            pass


# ── natural moderation intake with free arbitrary duration ───────────────

class _RoleAccess:
    def __init__(self, roles=None):
        self.roles = {int(k): dict(v) for k, v in (roles or {}).items()}

    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot
        flags = self.roles.get(int(user_id), {})
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id),
                                                  **flags))


class _FrozenIntentLLM:
    def __init__(self, payload: str):
        self.payload = payload

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        return self.payload


class _FreshRestrictionPort:
    async def remaining(self, **kwargs):
        from services.shop_context import RestrictionState
        return RestrictionState(indefinite=False, remaining_seconds=0,
                                revision=0)


def _reply():
    return ReplyTarget(user_id=TARGET, username=f"u{TARGET}",
                       name=f"U{TARGET}", message_id=77)


MUTE_15M = json.dumps({
    "capability": "mute", "duration_seconds": 15 * 60,
    "target_ref": "reply", "needs_clarification": False,
})


@pytest.mark.asyncio
async def test_natural_free_moderation_intake_accepts_arbitrary_duration(
        tmp_path, monkeypatch):
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda *a, **k: policy)
    catalog = _moderation_catalog(values={
        "shop.products.moderation.payment_mode": "free",
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.media_restrict.pricing_mode": "free",
    })
    access = _RoleAccess({MEMBER: {}})
    stack = await build_stack(
        tmp_path, price=0, member_count=6,
        members={MEMBER: "member", TARGET: "member", 7002: "member",
                 7003: "member", 7004: "member"},
        catalog=catalog, access_port=access)
    stack.service.context_provider._moderation_state_port = \
        _FreshRestrictionPort()
    from services.shop_moderation_intake import ShopModerationIntake, STATUS_PREVIEW
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_FrozenIntentLLM(MUTE_15M), db=stack.db,
        now_fn=lambda: stack.clock["now"])
    try:
        outcome = await intake.describe(
            user_id=MEMBER, chat_id=CHAT, product_key="moderation",
            text="замути на 15 минут", reply=_reply())
        assert outcome.status == STATUS_PREVIEW, outcome.text
        preview = outcome.preview
        assert preview["price_text"] == "Бесплатно"
        assert preview["free"] is True
        assert preview["price_xtr"] == 0
        assert preview["effective_price_xtr"] == 0
        assert preview["duration_seconds"] == 15 * 60
        assert "15 минут" in outcome.text
        assert preview.get("duration_options") == []
        assert "777 ★" not in outcome.text
        assert "333 ★" not in outcome.text
    finally:
        try:
            stack.store.close()
        except Exception:
            pass


# ── historical orders / quotes are immutable across mode switch ──────────

def test_frozen_quote_and_order_history_are_not_rewritten_by_mode_switch():
    paid_catalog = make_catalog({
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
    }, chat_id=CHAT, migration_state="applied")
    context = OfferContext(
        chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
        executor_available=True)
    free_catalog = make_catalog({
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality.payment_mode": "free",
    }, chat_id=CHAT, migration_state="applied")
    free_quote = free_catalog.build_quote(
        ProductKey.PERSONALITY, context, buyer_user_id=MEMBER,
        duration_seconds=HOUR)
    assert free_quote.list_price_xtr == 0
    assert free_quote.actual_price_xtr == 0
    # Returning to paid does not rewrite a frozen free quote/order snapshot.
    assert _member_offer(paid_catalog, ProductKey.PERSONALITY,
                         duration=HOUR).price_xtr == 100
    assert free_quote.list_price_xtr == 0
    assert free_quote.actual_price_xtr == 0
    display = order_price_display(SimpleNamespace(
        payment=None, quote=free_quote))
    assert display.state == "free"
    assert display.display_label == "Бесплатно"
    # A paid quote frozen before the free switch keeps its paid snapshot.
    paid_quote = paid_catalog.build_quote(
        ProductKey.PERSONALITY, context, buyer_user_id=MEMBER,
        duration_seconds=HOUR)
    assert paid_quote.list_price_xtr == 100
    assert paid_quote.actual_price_xtr == 100
    assert _member_offer(free_catalog, ProductKey.PERSONALITY,
                         duration=HOUR).price_xtr == 0
    assert paid_quote.list_price_xtr == 100
    assert paid_quote.actual_price_xtr == 100
    assert order_price_display(SimpleNamespace(
        payment=None, quote=paid_quote)).display_label == "100 ★"


# ── admin global mode endpoint ───────────────────────────────────────────

def test_admin_global_payment_mode_endpoint_saves_and_requires_global_admin(
        monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        denied = client.post(
            "/api/shop/admin/settings/payment-mode",
            headers=headers(USER_ID, chat_id=None), json={"mode": "free"})
        assert denied.status_code == 403
        invalid = client.post(
            "/api/shop/admin/settings/payment-mode",
            headers=headers(ADMIN_ID, chat_id=None), json={"mode": "bogus"})
        assert invalid.status_code == 422
        ok = client.post(
            "/api/shop/admin/settings/payment-mode",
            headers=headers(ADMIN_ID, chat_id=None), json={"mode": "free"})
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["ok"] is True
        assert body["mode"] == GLOBAL_PAYMENT_MODE_FREE
        assert cache.values[GLOBAL_PAYMENT_MODE_KEY] == GLOBAL_PAYMENT_MODE_FREE
        overview = client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID, chat_id=None))
        assert overview.status_code == 200
        pm = overview.json()["settings"]["payment_mode"]
        assert set(pm) >= {"mode", "options", "can_edit"}
        assert pm["can_edit"] is True
        back = client.post(
            "/api/shop/admin/settings/payment-mode",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"mode": "services"})
        assert back.status_code == 200
        assert cache.values[GLOBAL_PAYMENT_MODE_KEY] == \
            GLOBAL_PAYMENT_MODE_SERVICES


# ── review corrective r1: free duration with saved tiers, legacy modes ────

def test_free_duration_from_catalog_with_saved_tiers_personality_avatar():
    from handlers.shop_panel import _duration_from_catalog
    for product in (ProductKey.PERSONALITY, ProductKey.AVATAR):
        values = {
            f"shop.products.{product.value}.pricing_mode": "tiers",
            f"shop.products.{product.value}.tiers": [
                {"tier_id": "h", "name": "Час",
                 "duration_seconds": HOUR, "price_xtr": 100},
                {"tier_id": "d", "name": "День",
                 "duration_seconds": DAY, "price_xtr": 500},
            ],
            f"shop.products.{product.value}.payment_mode": "free",
        }
        catalog = make_catalog(values, chat_id=CHAT,
                               migration_state="applied")
        effective = catalog.effective(product)
        assert effective.payment_mode == "free"
        assert len(effective.tiers) == 2  # saved tariffs still stored/applied
        assert _duration_from_catalog(
            None, product, 15 * 60, catalog) == 15 * 60
        assert _duration_from_catalog(
            None, product, 2 * HOUR, catalog) == 2 * HOUR
        assert _duration_from_catalog(
            None, product, None, catalog) == int(
                catalog.get_spec(product).default_duration_seconds or 0)


def test_legacy_payment_marker_overridden_by_explicit_new_layer():
    global_values = {
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality.payment_mode": "paid",
    }
    legacy_free = {
        "shop.products.personality.pricing_mode": "free",
        "shop.products.personality.price_xtr": 0,
    }
    # Explicit inherit ignores legacy local free marker and follows global paid.
    catalog = make_catalog(
        global_values, chat_id=CHAT,
        overrides={**legacy_free,
                   "shop.products.personality.payment_mode": "inherit"},
        migration_state="applied")
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert effective.payment_mode == "paid"
    assert effective.payment_override == "inherit"
    assert effective.pricing_mode is PricingMode.FIXED
    assert effective.price_xtr == 100
    assert effective.price_state is PriceState.CONFIGURED
    # Explicit paid over legacy free restores the saved paid shape, not free.
    paid_catalog = make_catalog(
        global_values, chat_id=CHAT,
        overrides={**legacy_free,
                   "shop.products.personality.payment_mode": "paid"},
        migration_state="applied")
    paid = paid_catalog.effective(ProductKey.PERSONALITY)
    assert paid.payment_mode == "paid"
    assert paid.pricing_mode is PricingMode.FIXED
    assert paid.price_xtr == 100
    # Without any saved paid shape the paid layer creates no amount/block:
    # a known enabled service without applicable price is free (0).
    unset = make_catalog(
        {"shop.products.personality.payment_mode": "paid"},
        chat_id=CHAT,
        overrides={**legacy_free,
                   "shop.products.personality.payment_mode": "paid"},
        migration_state="applied")
    unset_eff = unset.effective(ProductKey.PERSONALITY)
    assert unset_eff.payment_mode == "paid"
    assert unset_eff.price_state is PriceState.CONFIGURED
    assert unset_eff.price_xtr == 0
    assert unset_eff.pricing_mode is PricingMode.FREE
    # Global service free overrides a legacy local paid shape; payload shows
    # inherited mode instead of misleading "paid".
    global_free = {
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality.payment_mode": "free",
    }
    free_catalog = make_catalog(
        global_free, chat_id=CHAT,
        overrides={"shop.products.personality.pricing_mode": "fixed",
                   "shop.products.personality.price_xtr": 50},
        migration_state="applied")
    free_eff = free_catalog.effective(ProductKey.PERSONALITY)
    assert free_eff.payment_mode == "free"
    assert free_eff.payment_override == "inherit"
    assert free_eff.price_xtr == 0
    payload = _catalog_payload(free_catalog)
    row = {p["key"]: p for p in payload["products"]}["personality"]
    assert row["payment_mode"] == "free"
    assert row["payment_override"] == "inherit"
    assert row["storefront_price_label"] == "Бесплатно"


def test_chat_inherit_save_stores_marker_and_reload_is_paid_global():
    spec = shop_api.PRODUCT_SPECS[ProductKey.PERSONALITY]
    global_values = {
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
    }
    overrides = {
        "shop.products.personality.pricing_mode": "free",
        "shop.products.personality.price_xtr": 0,
    }
    catalog = make_catalog(global_values, chat_id=CHAT,
                           overrides=overrides, migration_state="applied")
    assert catalog.effective(ProductKey.PERSONALITY).payment_mode == "free"
    items, removed = _pricing_write_plan(
        spec, CatalogUpdateRequest(payment_mode="inherit"),
        chat_id=CHAT, catalog=catalog)
    assert items == [("shop.products.personality.payment_mode",
                      "inherit", "limits")]
    assert removed == []
    new_overrides = {**overrides, **{k: v for k, v, _ in items}}
    reloaded = make_catalog(global_values, chat_id=CHAT,
                            overrides=new_overrides,
                            migration_state="applied")
    eff = reloaded.effective(ProductKey.PERSONALITY)
    assert eff.payment_mode == "paid"
    assert eff.payment_override == "inherit"
    assert eff.price_xtr == 100
    assert eff.pricing_mode is PricingMode.FIXED
    assert eff.price_state is PriceState.CONFIGURED


def test_legacy_moderation_without_action_rules_restores_paid_grid():
    values = {
        "shop.products.moderation.pricing_mode": "free",
        "shop.products.moderation.tiers": [
            {"tier_id": "h", "name": "Час",
             "duration_seconds": HOUR, "price_xtr": 100}],
        "shop.products.moderation.payment_mode": "paid",
    }
    catalog = make_catalog(values, migration_state="applied")
    eff = catalog.effective(ProductKey.MODERATION, action_key="mute")
    assert eff.payment_mode == "paid"
    assert eff.pricing_mode is PricingMode.TIERS
    assert eff.price_state is PriceState.CONFIGURED
    assert len(eff.tiers) == 1


def test_web_api_chat_inherit_save_and_reload_paid_global(monkeypatch):
    from services.shop_catalog import MappingSettings
    from services.shop_config import ShopConfigResolver

    cache = _Cache()
    cache.pg_available = True
    cache.pg = None
    global_values = {
        "shop.pricing.migration_2026_12_05": {
            "state": "applied", "version": 1, "blocked_products": []},
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality.tiers": [
            {"duration_seconds": HOUR, "price_xtr": 100, "label": "1 час"}],
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 10,
        "shop.products.moderation.tiers": None,
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 20,
        "shop.products.personality_vote.enabled": True,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 20,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "fixed",
        "shop.products.avatar.price_xtr": 20,
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 20,
        "billing.image_pack_price_xtr": 20,
        "billing.image_paid_pack_size": 5,
        "limits.image_free_per_user_per_chat_daily": 2,
        "billing.image_stars_enabled": True,
        "billing.image_resume_pending_request": True,
    }
    overrides_store = {
        CHAT: {"overrides": {
            "shop.products.personality.pricing_mode": "free",
            "shop.products.personality.price_xtr": 0,
        }, "updated_at": "chat-rev-1"}
    }

    class _LiveSettings:
        def get(self, key, default=None):
            if key in cache.values:
                return cache.values.get(key)
            return global_values.get(key, default)

    async def reader(chat_id):
        row = overrides_store.get(int(chat_id))
        if row is None:
            return {"overrides": {}}, None, True
        return {"overrides": dict(row["overrides"])}, row["updated_at"], True

    class _ParamsCache:
        async def get_chat_params(self, chat_id):
            row = overrides_store.get(int(chat_id))
            return {"overrides": dict(row["overrides"])} if row else {
                "overrides": {}}

        async def invalidate_chat(self, chat_id):
            return True

        def peek_chat_params(self, chat_id):
            row = overrides_store.get(int(chat_id))
            return {"overrides": dict(row["overrides"])} if row else None

    async def set_chat_params(chat_id, params, **kwargs):
        overrides = dict((params or {}).get("overrides") or {})
        overrides_store[int(chat_id)] = {
            "overrides": overrides, "updated_at": "chat-rev-2"}
        return {"overrides": overrides, "updated_at": "chat-rev-2"}

    monkeypatch.setattr("services.chat_params.get_chat_params_cache",
                        lambda: _ParamsCache())
    monkeypatch.setattr("services.chat_params.set_chat_params",
                        set_chat_params)
    resolver = ShopConfigResolver(
        settings=_LiveSettings(), chat_params_reader=reader)
    h = _Harness(catalog=resolver.catalog_for(resolver.scope_global()))
    h.service.resolver = resolver
    with _admin_client(monkeypatch, h, cache) as client:
        before = client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID, chat_id=CHAT))
        assert before.status_code == 200, before.text
        before_row = {p["key"]: p for p in before.json()["products"]}[
            "personality"]
        assert before_row["payment_mode"] == "free"
        assert before_row["price_xtr"] == 0
        saved = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=CHAT),
            json={"payment_mode": "inherit"})
        assert saved.status_code == 200, saved.text
        assert overrides_store[CHAT]["overrides"][
            "shop.products.personality.payment_mode"] == "inherit"
        after = client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID, chat_id=CHAT))
        row = {p["key"]: p for p in after.json()["products"]}[
            "personality"]
        assert row["payment_mode"] == "paid"
        assert row["payment_override"] == "inherit"
        assert row["local_pricing_override"] is False
        assert row["pricing_mode"] == "tiers"
        assert row["price_state"] == "configured"
        assert row["has_tiers"] is True
        assert [t["price_xtr"] for t in row["tiers"]] == [100]


def test_migration_applied_default_free_without_layer_is_not_paid_recovered():
    # No explicit pricing_mode/payment_mode after the applied migration must
    # stay the documented default-free regime; stale legacy price/tiers are
    # not a runtime paid source.
    values = {
        "shop.products.personality.price_xtr": 500,
        "shop.products.moderation.price_xtr": 500,
        "shop.products.task.price_xtr": 500,
    }
    catalog = make_catalog(values, migration_state="applied")
    personality = catalog.effective(ProductKey.PERSONALITY)
    assert personality.price_state is PriceState.CONFIGURED
    assert personality.price_xtr == 0
    assert personality.pricing_mode is PricingMode.FREE
    assert personality.pricing_source.value == "default_free"
    assert personality.payment_mode == "free"
    moderation = catalog.effective(ProductKey.MODERATION)
    assert moderation.price_state is PriceState.CONFIGURED
    assert moderation.price_xtr == 0
    assert moderation.payment_mode == "free"
    empty = make_catalog({}, migration_state="applied")
    assert empty.effective(ProductKey.MODERATION).price_xtr == 0
    assert empty.effective(ProductKey.TASK).price_xtr == 0
    assert empty.effective(ProductKey.TASK).payment_mode == "free"
    # Empty free config still allows free work; a paid layer without any saved
    # paid shape creates no amount/block (0 Stars for a known enabled service).
    paid = make_catalog(
        {"shop.products.task.payment_mode": "paid"},
        migration_state="applied")
    paid_eff = paid.effective(ProductKey.TASK)
    assert paid_eff.payment_mode == "paid"
    assert paid_eff.price_state is PriceState.CONFIGURED
    assert paid_eff.price_xtr == 0
    assert paid_eff.pricing_mode is PricingMode.FREE


def test_image_pack_price_key_does_not_make_other_products_paid():
    values = {
        "shop.products.personality.pricing_mode": "free",
        "shop.products.personality.price_xtr": 0,
    }
    catalog = make_catalog(
        values, chat_id=CHAT,
        overrides={"billing.image_pack_price_xtr": 50})
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert effective.payment_mode == "free"
    assert effective.price_xtr == 0
    assert effective.price_state is PriceState.CONFIGURED
    assert effective.payment_override == "inherit"
    # The image product itself still sees its own local legacy shape.
    image = catalog.effective(ProductKey.IMAGE_GENERATION)
    assert image.payment_mode == "paid"
