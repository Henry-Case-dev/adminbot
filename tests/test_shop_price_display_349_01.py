"""SHOP-PRICE-DISPLAY-349-01 — owner 2026-12-14 display contract.

Owner source:
``plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md`` §2 and
``plans/owner_inputs/2026-12-14-price-tariff-consistency-amendment.md``.

Every surface distinguishes the configured/effective public price from the
buyer's personal privilege and final payable amount.  These tests assert the
observable surfaces (Telegram cards/previews, Web/Mini App catalog payloads,
purchase-time history) and the real moderation checkout path with synthetic
non-default grid prices/durations so hardcoding or inheritance mistakes fail.
"""
from __future__ import annotations

import json
import types

import pytest
from fastapi.testclient import TestClient

from config.settings import settings
from handlers import shop as handlers_shop
from services import shop_panel as panel
from services import shop_vote_lifecycle as lifecycle_module
from services import shop_votes as votes
from services.shop_catalog import (
    AuthorizationSource,
    MappingSettings,
    OfferContext,
    PriceState,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_moderation_intake import (
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    ShopModerationIntake,
)
from services.shop_moderation_intent import ReplyTarget
from services.shop_panel import PanelSession
from services.shop_service import ShopProductOffer
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    build_stack,
)
from tests.test_shop_panel import FakeAccess, add_effect, make_stack
from services.shop_execution import ShopEffectRegistry
from tests.test_shop_web import (
    ADMIN_ID,
    TEST_TOKEN,
    USER_ID,
    WEB_TASK_PLAN,
    _Cache,
    _Harness,
    _TaskPlannerStub,
    headers,
)
from web.api import deps as deps_mod
from web.api import shop as shop_api

CHAT = DEFAULT_CHAT
TARGET = DEFAULT_TARGET
MEMBER = DEFAULT_BUYER
OWNER_ID = int(settings.ADMIN_USER_ID)
DAY = 86400
HOUR = 3600
FOR_YOU_FREE = "Для вас бесплатно"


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


def _owner_viewer() -> ViewerContext:
    return ViewerContext(user_id=OWNER_ID, is_global_admin=True,
                         global_admin_acl=True)


def _member_viewer(user_id: int = MEMBER) -> ViewerContext:
    return ViewerContext(user_id=int(user_id))


def _task_catalog(*, override_price: int | str | None = 500):
    overrides = {
        "shop.products.task.pricing_mode": "fixed",
    }
    if override_price is not None:
        overrides["shop.products.task.price_xtr"] = override_price
    return make_catalog(
        {
            "shop.products.task.enabled": True,
            "shop.products.task.pricing_mode": "fixed",
            "shop.products.task.price_xtr": 999,
        },
        chat_id=CHAT,
        overrides=overrides,
        migration_state="applied",
    )


def _synthetic_moderation_values():
    grid = [
        {"tier_id": "s1", "name": "Час", "duration_seconds": HOUR,
         "price_xtr": 111},
        {"tier_id": "s2", "name": "День", "duration_seconds": DAY,
         "price_xtr": 555},
        {"tier_id": "s3", "name": "Неделя", "duration_seconds": 7 * DAY,
         "price_xtr": 777},
        {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
         "price_xtr": 3333},
    ]
    return {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.tiers": grid,
        "shop.moderation.actions.mute.pricing_mode": "free_upto",
        "shop.moderation.actions.mute.free_upto_seconds": DAY,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": 3 * DAY,
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 321,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.delete_message.enabled": False,
        "shop.moderation.actions.delete_message.price_xtr": 0,
        # Disabled action stays hidden; an enabled action without a price is
        # free after the 2026-12-24 owner correction and is covered by the
        # unified pricing matrix tests.
        "shop.moderation.actions.media_allow.enabled": False,
        "shop.votes.poll_seconds": 600,
    }


def _moderation_catalog():
    return make_catalog(
        _synthetic_moderation_values(),
        chat_id=CHAT,
        overrides={},
        migration_state="applied",
    )


async def _moderation_card(catalog, *, owner: bool):
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.MODERATION)
    stack = make_stack(
        catalog=catalog, effects=effects,
        access=FakeAccess(admin=owner),
        now_fn=lambda: __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc))
    try:
        user_id = OWNER_ID if owner else MEMBER
        views = await stack.service.list_offers(
            user_id=user_id, chat_id=CHAT)
        view = next(item for item in views
                    if item.product.key is ProductKey.MODERATION)
        return panel.product_view(view), view
    finally:
        stack.store.close()


def test_owner_task_500_shows_real_chat_price_everywhere_and_member_keeps_it():
    catalog = _task_catalog(override_price=500)
    member_offer = catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_member_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True))
    owner_offer = catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_owner_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True))

    # Canonical chain: real effective price 500 for both; owner payable 0.
    assert member_offer.effective_price_xtr == 500
    assert member_offer.price_xtr == 500
    assert member_offer.authorization_options == (
        AuthorizationSource.STARS,)
    assert owner_offer.effective_price_xtr == 500
    assert owner_offer.price_xtr == 0
    assert owner_offer.authorization_options == (
        AuthorizationSource.ADMIN_BYPASS,)

    member_card = panel.product_view(
        ShopProductOffer(member_offer.product, member_offer.effective,
                         (member_offer,)))
    owner_card = panel.product_view(
        ShopProductOffer(owner_offer.product, owner_offer.effective,
                         (owner_offer,)))
    assert "500 ★" in member_card.text
    assert FOR_YOU_FREE not in member_card.text
    # Owner sees the actual free checkout, not the member's public price.
    assert "500 ★" not in owner_card.text
    assert "Бесплатно" in owner_card.text
    assert FOR_YOU_FREE not in owner_card.text
    assert "Цена: Бесплатно" not in owner_card.text

    session = PanelSession(
        token="task-500", chat_id=CHAT, user_id=MEMBER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="preview", description="Напомни полить цветы")
    member_preview = panel.preview_view(session, member_offer,
                                        viewer_user_id=MEMBER)
    owner_preview = panel.preview_view(session, owner_offer,
                                       viewer_user_id=OWNER_ID)
    assert "Стоимость: 500 ★" in member_preview.text
    assert FOR_YOU_FREE not in member_preview.text
    # Owner preview shows actual free without a stale public price/privilege.
    assert "Стоимость: Бесплатно" in owner_preview.text
    assert "500 ★" not in owner_preview.text
    assert FOR_YOU_FREE not in owner_preview.text
    assert "Оплата звёздами Telegram" not in owner_preview.text
    assert "привилегия владельца" not in owner_preview.text

    # Owner-free never mutates the saved chat value or the member's price.
    assert catalog.setting("shop.products.task.price_xtr") == 500
    assert catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_member_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True)).price_xtr == 500
    # Global value 999 is inherited by a chat without override; chat override
    # 500 stays independent and survives a fresh catalog reload.
    global_catalog = make_catalog(
        {
            "shop.products.task.enabled": True,
            "shop.products.task.pricing_mode": "fixed",
            "shop.products.task.price_xtr": 999,
        },
        chat_id=None, overrides={}, migration_state="applied")
    global_offer = global_catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=None, viewer=_member_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True))
    assert global_offer.effective_price_xtr == 999
    reopened = _task_catalog(override_price=500)
    reopened_offer = reopened.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_owner_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True))
    assert reopened_offer.effective_price_xtr == 500
    assert reopened_offer.price_xtr == 0

    # Explicit zero override is genuinely free for all — no personal note.
    free_catalog = _task_catalog(override_price=0)
    free_owner_offer = free_catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_owner_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True))
    assert free_owner_offer.effective_price_xtr == 0
    assert free_owner_offer.price_xtr == 0
    free_card = panel.product_view(ShopProductOffer(
        free_owner_offer.product, free_owner_offer.effective,
        (free_owner_offer,)))
    assert "Бесплатно" in free_card.text
    assert FOR_YOU_FREE not in free_card.text
    free_preview = panel.preview_view(session, free_owner_offer,
                                      viewer_user_id=OWNER_ID)
    assert "Стоимость: Бесплатно" in free_preview.text
    assert FOR_YOU_FREE not in free_preview.text

    # Missing/invalid required config is not free for anyone: owner and
    # member get the same truthful configuration error and no free label.
    bad_catalog = _task_catalog(override_price="abc")
    bad_member = bad_catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_member_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True))
    bad_owner = bad_catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_owner_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True))
    bad_member_card = panel.product_view(ShopProductOffer(
        bad_member.product, bad_member.effective, (bad_member,)))
    bad_owner_card = panel.product_view(ShopProductOffer(
        bad_owner.product, bad_owner.effective, (bad_owner,)))
    for offer, card in ((bad_member, bad_member_card),
                        (bad_owner, bad_owner_card)):
        assert offer.can_purchase is False
        assert UnavailableReason.INVALID_PRICE in offer.reasons
        assert offer.authorization_options == ()
        assert offer.effective_price_xtr is None
        assert offer.price_xtr is None
        assert "Недоступно" in card.text
        assert "Бесплатно" not in card.text
        assert FOR_YOU_FREE not in card.text
        assert "цена настроена некорректно" in card.text.lower()
    assert bad_member_card.text == bad_owner_card.text


def test_invalid_task_price_same_error_owner_member_surfaces(monkeypatch):
    """Telegram/Web/Mini App project the same configuration error for both roles.

    An invalid stored price blocks the owner exactly like an ordinary member:
    no privilege label, no free amount and the same configuration error
    throughout the shared surfaces.  A missing price is not corrupt data; the
    enabled service defaults to free (0) for every ordinary user.
    """
    catalogs = {
        "invalid": _task_catalog(override_price="abc"),
    }
    session_owner = PanelSession(
        token="owner-invalid", chat_id=CHAT, user_id=OWNER_ID,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="preview", description="Напомни полить цветы")
    session_member = PanelSession(
        token="member-invalid", chat_id=CHAT, user_id=MEMBER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="preview", description="Напомни полить цветы")

    monkeypatch.setattr(
        deps_mod, "settings", types.SimpleNamespace(API_TOKEN=TEST_TOKEN))

    for label, catalog in catalogs.items():
        assert catalog.effective(ProductKey.TASK).price_state is PriceState.INVALID
        offers = {}
        for role, viewer in (("owner", _owner_viewer()),
                             ("member", _member_viewer())):
            offer = catalog.evaluate(
                ProductKey.TASK,
                OfferContext(chat_id=CHAT, viewer=viewer,
                             target={"text": "Напомни полить цветы"},
                             executor_available=True))
            offers[role] = offer
            assert offer.can_purchase is False, (label, role)
            assert offer.can_execute is False, (label, role)
            assert UnavailableReason.INVALID_PRICE in offer.reasons
            assert offer.authorization_options == ()
            assert offer.effective_price_xtr is None
            assert offer.price_xtr is None
            assert offer.price_kind == "unavailable"
        assert offers["owner"].reasons == offers["member"].reasons

        # Telegram card/preview: identical truthful refusal, no free label.
        views = {
            role: panel.product_view(ShopProductOffer(
                offer.product, offer.effective, (offer,)))
            for role, offer in offers.items()
        }
        assert views["owner"].text == views["member"].text
        assert "цена настроена некорректно" in views["owner"].text.lower()
        assert FOR_YOU_FREE not in views["owner"].text
        assert "Бесплатно" not in views["owner"].text
        previews = {
            "owner": panel.preview_view(session_owner,
                                        offers["owner"],
                                        viewer_user_id=OWNER_ID),
            "member": panel.preview_view(session_member,
                                         offers["member"],
                                         viewer_user_id=MEMBER),
        }
        assert previews["owner"].text == previews["member"].text
        assert "Стоимость: Недоступно" in previews["owner"].text
        assert "цена настроена некорректно" in previews["owner"].text.lower()
        assert FOR_YOU_FREE not in previews["owner"].text
        preview_buttons = [
            button.text for row in previews["owner"].rows for button in row]
        assert not any("Запустить" in text for text in preview_buttons)

        # Web/Mini App catalog + checkout use the same canonical projection.
        harness = _Harness(catalog=catalog)
        harness.service.set_task_planner(
            _TaskPlannerStub([WEB_TASK_PLAN, WEB_TASK_PLAN]))
        monkeypatch.setattr(handlers_shop, "_shop_service", harness.service)
        with TestClient(harness.app(_Cache())) as client:
            payloads = {}
            for role, user_id in (("owner", ADMIN_ID), ("member", USER_ID)):
                payload = client.get(
                    "/api/shop/catalog",
                    headers=headers(user_id, chat_id=CHAT))
                assert payload.status_code == 200, payload.text
                product = {p["key"]: p for p in payload.json()["products"]}[
                    "task"]
                payloads[role] = product
                assert product["storefront_price_label"] == "Недоступно"
                assert product["price_state"] == "invalid"
                assert product["privilege_label"] == ""
                assert product["payable_price_xtr"] is None
                assert product["availability"]["state"] == "not_configured"
                assert product["availability"]["reasons"] == ["invalid_price"]
            assert payloads["owner"]["storefront_price_label"] == \
                payloads["member"]["storefront_price_label"]
            assert payloads["owner"]["privilege_label"] == \
                payloads["member"]["privilege_label"]
            assert payloads["owner"]["payable_price_xtr"] == \
                payloads["member"]["payable_price_xtr"]

            checkouts = {}
            for role, user_id in (("owner", ADMIN_ID), ("member", USER_ID)):
                resp = client.post(
                    "/api/shop/checkout",
                    headers=headers(user_id, chat_id=CHAT),
                    json={"product_key": "task",
                          "target": {"text": "Напомни полить цветы"},
                          "kind": "user"})
                assert resp.status_code == 200, resp.text
                checkouts[role] = resp.json()
                assert checkouts[role]["status"] == "not_configured"
                assert checkouts[role]["reason"] == "invalid_price"
            assert checkouts["owner"] == checkouts["member"]
            assert harness.store.list_by_user(ADMIN_ID) == []
            assert harness.store.list_by_user(USER_ID) == []
            assert harness.bot.invoices == []

    # A missing fixed price on a known enabled service is free (0 Stars),
    # never an INVALID_PRICE refusal, for both owner and ordinary member.
    missing = make_catalog(
        {
            "shop.products.task.enabled": True,
            "shop.products.task.pricing_mode": "fixed",
        },
        chat_id=CHAT, overrides={}, migration_state="applied")
    missing_eff = missing.effective(ProductKey.TASK)
    assert missing_eff.price_state is PriceState.CONFIGURED
    assert missing_eff.price_xtr == 0
    assert missing_eff.pricing_mode.value == "free"
    for role, viewer, user_id in (
            ("owner", _owner_viewer(), OWNER_ID),
            ("member", _member_viewer(), MEMBER)):
        offer = missing.evaluate(
            ProductKey.TASK,
            OfferContext(chat_id=CHAT, viewer=viewer,
                         target={"text": "Напомни полить цветы"},
                         executor_available=True))
        assert offer.can_purchase is True, role
        assert offer.price_xtr == 0, role
        assert offer.effective_price_xtr == 0, role
        assert offer.price_kind == "free", role
    harness = _Harness(catalog=missing)
    monkeypatch.setattr(handlers_shop, "_shop_service", harness.service)
    with TestClient(harness.app(_Cache())) as client:
        for role, user_id in (("owner", ADMIN_ID), ("member", USER_ID)):
            payload = client.get(
                "/api/shop/catalog",
                headers=headers(user_id, chat_id=CHAT)).json()
            product = {p["key"]: p for p in payload["products"]}["task"]
            assert product["storefront_price_label"] == "Бесплатно", role
            assert product["price_state"] == "configured", role
            assert product["availability"]["state"] == "available", role


@pytest.mark.asyncio
async def test_moderation_storefront_shows_dynamic_grid_conditions_and_hides_disabled():
    catalog = _moderation_catalog()
    owner_card, owner_view = await _moderation_card(catalog, owner=True)
    member_card, member_view = await _moderation_card(catalog, owner=False)

    # Available actions only; disabled/unconfigured variants excluded.
    assert "Предложи замутить, кикнуть или забанить участника" in owner_card.text
    assert ("Решение принимается голосованием. Если голосов за больше, чем "
            "против, я выполню действие.") in owner_card.text
    assert "Удаление новых сообщений" not in owner_card.text
    assert "Удаление одного сообщения" not in owner_card.text
    assert "Снятие запрета медиа" not in owner_card.text

    # Owner sees actual free for every action; no misleading public prices.
    for line in ("Мут — Бесплатно", "Бан — Бесплатно",
                 "Запрет медиа — Бесплатно", "Снятие мута — Бесплатно",
                 "Разбан — Бесплатно", "Кик — Бесплатно"):
        assert line in owner_card.text, line
    for price in ("111 ★", "555 ★", "777 ★", "3333 ★"):
        assert price not in owner_card.text
        assert price in member_card.text
    assert FOR_YOU_FREE not in owner_card.text
    assert FOR_YOU_FREE not in member_card.text
    assert ("Мут — Бесплатно до 1 дня, далее по тарифам "
            "(7 дней — 777 ★; бессрочно — 3333 ★)"
            in member_card.text)
    assert ("Запрет медиа — Бесплатно до 3 дней, далее по тарифам"
            in member_card.text)
    assert "Бан — По тарифам" in member_card.text
    owner_buttons = [b.text for row in owner_card.rows for b in row]
    member_buttons = [b.text for row in member_card.rows for b in row]
    assert owner_buttons == member_buttons == [
        "Предложить модерацию", "← Назад", "Закрыть"]
    assert all("★" not in b for b in owner_buttons)
    assert owner_view.moderation and member_view.moderation
    owner_keys = {r["key"] for r in owner_view.moderation["actions"]}
    member_keys = {r["key"] for r in member_view.moderation["actions"]}
    assert owner_keys == member_keys
    assert "delete_new_messages" not in owner_keys
    assert "delete_message" not in owner_keys
    assert "media_allow" not in owner_keys


def test_web_catalog_uses_shared_display_and_hides_disabled_product(monkeypatch):
    monkeypatch.setattr(
        deps_mod, "settings", types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    values = _synthetic_moderation_values()
    values.update({
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 999,
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 777,
        "shop.products.personality_vote.enabled": False,
    })
    catalog = make_catalog(
        values, chat_id=CHAT,
        overrides={
            "shop.products.task.pricing_mode": "fixed",
            "shop.products.task.price_xtr": 500,
        },
        migration_state="applied")
    harness = _Harness(catalog=catalog)
    monkeypatch.setattr(handlers_shop, "_shop_service", harness.service)
    with TestClient(harness.app(_Cache())) as client:
        owner = client.get("/api/shop/catalog",
                           headers=headers(ADMIN_ID, chat_id=CHAT)).json()
        member = client.get("/api/shop/catalog",
                            headers=headers(USER_ID, chat_id=CHAT)).json()
        admin_overview = client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID, chat_id=CHAT)).json()
        member_checkout = client.post(
            "/api/shop/checkout",
            headers=headers(USER_ID, chat_id=CHAT),
            json={"product_key": "personality", "duration_seconds": 3600,
                  "target": {"text": "Спокойный бот"}, "kind": "user"})
        owner_checkout = client.post(
            "/api/shop/checkout",
            headers=headers(ADMIN_ID, chat_id=CHAT),
            json={"product_key": "personality", "duration_seconds": 3600,
                  "target": {"text": "Спокойный бот"}, "kind": "user"})

    # Disabled product disappears from the user storefront...
    assert "personality_vote" not in {
        p["key"] for p in owner["products"]}
    assert "personality_vote" not in {
        p["key"] for p in member["products"]}
    # ...but remains available in owner admin management.
    admin_products = {p["key"]: p for p in admin_overview["products"]}
    assert admin_products["personality_vote"]["enabled"] is False

    owner_task = {p["key"]: p for p in owner["products"]}["task"]
    member_task = {p["key"]: p for p in member["products"]}["task"]
    assert owner_task["storefront_price_label"] == "500 ★"
    assert owner_task["price_label"] == "500 ★"
    assert owner_task["privilege_label"] == FOR_YOU_FREE
    assert owner_task["payable_price_xtr"] == 0
    assert member_task["storefront_price_label"] == "500 ★"
    assert member_task["privilege_label"] == ""
    assert member_task["payable_price_xtr"] == 500

    owner_mod = {p["key"]: p for p in owner["products"]}["moderation"]
    member_mod = {p["key"]: p for p in member["products"]}["moderation"]
    assert owner_mod["privilege_label"] == FOR_YOU_FREE
    assert member_mod["privilege_label"] == ""
    assert [row["price_xtr"] for row in owner_mod["tiers"]] == [
        111, 555, 777, 3333]
    assert [row["price_xtr"] for row in member_mod["tiers"]] == [
        111, 555, 777, 3333]
    assert all(row["privilege_label"] == FOR_YOU_FREE
               for row in owner_mod["tiers"])
    assert all(row["privilege_label"] == ""
               for row in member_mod["tiers"])
    display = {row["key"]: row for row in owner_mod["moderation"][
        "display_actions"]}
    assert display["mute"]["condition_label"] == (
        "Бесплатно до 1 дня, далее по тарифам")
    assert display["media_restrict"]["condition_label"] == (
        "Бесплатно до 3 дней, далее по тарифам")
    assert display["unban"]["condition_label"] == "321 ★"
    assert "delete_new_messages" not in display
    assert "delete_message" not in display
    assert "media_allow" not in display

    # Checkout also uses the canonical effective chain: ordinary buyer pays
    # exactly the shown 777; owner pays 0 with the same frozen public 777.
    assert member_checkout.status_code == 200, member_checkout.text
    member_body = member_checkout.json()
    assert member_body["status"] == "invoice_created", member_body
    assert member_body["amount_xtr"] == 777
    assert member_body["list_price_xtr"] == 777
    assert member_body["actual_price_xtr"] == 777
    assert owner_checkout.status_code == 200, owner_checkout.text
    owner_body = owner_checkout.json()
    assert owner_body["status"] == "authorized_unpaid", owner_body
    assert owner_body["authorization_source"] == "admin_bypass"
    assert owner_body["list_price_xtr"] == 777
    assert owner_body["actual_price_xtr"] == 0
    assert harness.bot.invoices
    assert all(inv["prices"][0].amount == 777
               for inv in harness.bot.invoices)


@pytest.mark.asyncio
async def test_moderation_free_action_with_all_tiers_disabled_is_not_advertised():
    values = _synthetic_moderation_values()
    values["shop.moderation.actions.mute.pricing_mode"] = "free"
    values["shop.products.moderation.tiers"] = [
        {"tier_id": "s1", "name": "Час", "duration_seconds": HOUR,
         "price_xtr": 111, "enabled": False},
        {"tier_id": "s2", "name": "День", "duration_seconds": DAY,
         "price_xtr": 555, "enabled": False},
        {"tier_id": "s3", "name": "Неделя", "duration_seconds": 7 * DAY,
         "price_xtr": 777, "enabled": False},
        {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
         "price_xtr": 3333, "enabled": False},
    ]
    catalog = make_catalog(
        values, chat_id=CHAT, overrides={}, migration_state="applied")
    card, view = await _moderation_card(catalog, owner=False)
    mute_effective = catalog.effective(
        ProductKey.MODERATION, action_key="mute")
    assert mute_effective.pricing_mode.value == "free"
    assert mute_effective.has_tiers
    assert mute_effective.purchasable_tiers == ()
    # SHOP-CONFIG-SIMPLIFICATION-01: a free action does not depend on saved
    # tariff availability; saved disabled tariffs are temporarily not applied.
    mute_offer = catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(chat_id=CHAT, viewer=_member_viewer(),
                     target={"action_key": "mute", "target_user_id": TARGET},
                     executor_available=True, vote_available=True),
        duration_seconds=HOUR)
    assert mute_offer.can_purchase is True
    assert mute_offer.price_kind == "free"
    keys = {row["key"] for row in view.moderation["actions"]}
    assert "mute" in keys
    assert "Мут — Бесплатно" in card.text
    # Independent one-shot pricing remains available and displayed.
    assert "unban" in keys
    assert "Разбан — 321 ★" in card.text


@pytest.mark.asyncio
async def test_owner_public_tariff_change_mid_checkout_requires_new_preview(
        tmp_path, monkeypatch):
    _install_policy(monkeypatch)
    access = _RoleAccess({
        OWNER_ID: {"is_global_admin": True, "global_admin_acl": True},
    })
    stack, catalog = await _moderation_stack(tmp_path, access)
    try:
        intake = _intake(stack, BAN_DAY)
        preview = await intake.describe(
            user_id=OWNER_ID, chat_id=CHAT, product_key="moderation",
            text="забань u5005 на сутки", reply=_reply())
        assert preview.status == STATUS_PREVIEW, preview.text
        assert preview.preview["effective_price_xtr"] == 555
        assert preview.preview["public_price_xtr"] == 555
        assert preview.preview["price_xtr"] == 0
        assert preview.preview["privilege_label"] == FOR_YOU_FREE
        old_fp = preview.preview["fingerprint"]

        changed_values = _synthetic_moderation_values()
        changed_values["shop.products.moderation.tiers"] = [
            {"tier_id": "s1", "name": "Час", "duration_seconds": HOUR,
             "price_xtr": 111},
            {"tier_id": "s2", "name": "День", "duration_seconds": DAY,
             "price_xtr": 999},
            {"tier_id": "s3", "name": "Неделя", "duration_seconds": 7 * DAY,
             "price_xtr": 777},
            {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
             "price_xtr": 3333},
        ]
        changed_catalog = make_catalog(
            changed_values, chat_id=CHAT, overrides={},
            migration_state="applied")
        stack.catalog = changed_catalog
        stack.service.catalog = changed_catalog

        refused = await intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=old_fp)
        assert refused.status == "unavailable", (refused.reason, refused.text)
        assert refused.reason == "price_changed"
        assert stack.orders.store.list_by_user(OWNER_ID) == []
        assert stack.session.invoices == []

        fresh = await intake.refresh_preview(
            user_id=OWNER_ID, chat_id=CHAT, session_id=preview.session_id)
        assert fresh.status == STATUS_PREVIEW, fresh.text
        assert fresh.preview["effective_price_xtr"] == 999
        assert fresh.preview["public_price_xtr"] == 999
        assert fresh.preview["price_xtr"] == 0
        assert fresh.preview["privilege_label"] == FOR_YOU_FREE
        assert "Бесплатно. Решает голосование." in fresh.text
        assert "999 ★" not in fresh.text
        assert FOR_YOU_FREE not in fresh.text

        done = await intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=fresh.preview["fingerprint"])
        assert done.status == STATUS_PURCHASED, done.text
        assert done.free_authorized is True
        assert done.invoice_sent is False
        assert stack.session.invoices == []
        order = stack.orders.store.get(done.order_id)
        assert order.quote.authorization_source is \
            AuthorizationSource.ADMIN_BYPASS
        assert order.quote.list_price_xtr == 999
        assert order.quote.actual_price_xtr == 0
        assert panel.order_price_text(order) == "Бесплатно"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_global_chat_inheritance_override_and_reopen_stay_independent():
    catalog = _moderation_catalog()
    global_catalog = make_catalog(
        _synthetic_moderation_values(), chat_id=None, overrides={},
        migration_state="applied")
    chat_override = make_catalog(
        _synthetic_moderation_values(), chat_id=CHAT,
        overrides={
            "shop.moderation.actions.mute.pricing_mode": "disabled",
            "shop.moderation.actions.unban.price_xtr": 0,
        },
        migration_state="applied")

    global_card, _ = await _moderation_card(catalog, owner=False)
    override_card, _ = await _moderation_card(chat_override, owner=False)
    assert "Мут — Бесплатно до 1 дня, далее по тарифам" in global_card.text
    assert "Мут —" not in override_card.text
    assert "Разбан — 321 ★" in global_card.text
    assert "Разбан — Бесплатно" in override_card.text

    # Global scope is unchanged; reopening a fresh catalog with the same
    # values reproduces the same effective result (no owner-free mutation).
    fresh = _moderation_catalog()
    reopened_card, _ = await _moderation_card(fresh, owner=False)
    assert "Мут — Бесплатно до 1 дня, далее по тарифам" in reopened_card.text
    assert "Разбан — 321 ★" in reopened_card.text
    assert global_catalog.effective(
        ProductKey.MODERATION, action_key="mute").free_upto_seconds == DAY


def _install_policy(monkeypatch):
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda *a, **k: policy)
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda *a, **k: policy)
    return policy


async def _moderation_stack(tmp_path, access):
    catalog = _moderation_catalog()
    stack = await build_stack(
        tmp_path, price=0, member_count=6,
        members={
            OWNER_ID: "member", MEMBER: "member", TARGET: "member",
            7002: "member", 7003: "member", 7004: "member",
        },
        catalog=catalog, access_port=access)
    return stack, catalog


def _intake(stack, payload: str):
    return ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_FrozenIntentLLM(payload), db=stack.db,
        now_fn=lambda: stack.clock["now"])


def _reply(user_id: int = TARGET):
    return ReplyTarget(user_id=int(user_id), username=f"u{int(user_id)}",
                       name=f"U{int(user_id)}", message_id=77)


BAN_DAY = json.dumps({
    "capability": "ban", "duration_seconds": DAY,
    "target_ref": "reply", "needs_clarification": False,
})
MUTE_DAY = json.dumps({
    "capability": "mute", "duration_seconds": DAY,
    "target_ref": "reply", "needs_clarification": False,
})


@pytest.mark.asyncio
async def test_moderation_preview_checkout_history_snapshot_and_price_change(
        tmp_path, monkeypatch):
    _install_policy(monkeypatch)
    access = _RoleAccess({
        OWNER_ID: {"is_global_admin": True, "global_admin_acl": True},
        MEMBER: {},
    })
    stack, catalog = await _moderation_stack(tmp_path, access)

    class _FreshRestrictionPort:
        async def remaining(self, **kwargs):
            from services.shop_context import RestrictionState
            return RestrictionState(indefinite=False, remaining_seconds=0,
                                    revision=0)

    # External Telegram restriction state: target has no active restriction.
    stack.service.context_provider._moderation_state_port = \
        _FreshRestrictionPort()
    try:
        # Owner: paid ban day shows 555 + personal privilege, payable 0.
        owner_intake = _intake(stack, BAN_DAY)
        owner_preview = await owner_intake.describe(
            user_id=OWNER_ID, chat_id=CHAT, product_key="moderation",
            text="забань u5005 на сутки", reply=_reply())
        assert owner_preview.status == STATUS_PREVIEW, owner_preview.text
        preview = owner_preview.preview
        assert preview["effective_price_xtr"] == 555
        assert preview["public_price_xtr"] == 555
        assert preview["price_xtr"] == 0
        assert preview["payable_price_xtr"] == 0
        assert preview["privilege_label"] == FOR_YOU_FREE
        assert preview["price_text"] == "555 ★"
        assert "Бесплатно. Решает голосование." in owner_preview.text
        assert "555 ★" not in owner_preview.text
        assert FOR_YOU_FREE not in owner_preview.text
        assert "0 ★" not in owner_preview.text
        options = {int(row["seconds"]): row
                   for row in preview["duration_options"]
                   if row.get("seconds")}
        assert options[DAY]["price_text"] == "555 ★"
        assert options[DAY]["privilege_label"] == FOR_YOU_FREE
        assert options[HOUR]["price_text"] == "111 ★"
        assert [b["label"] for b in preview["buttons"]][0] == \
            "Начать голосование"

        owner_confirm = await owner_intake.confirm(
            user_id=OWNER_ID, chat_id=CHAT,
            session_id=owner_preview.session_id,
            expected_fingerprint=preview["fingerprint"])
        assert owner_confirm.status == STATUS_PURCHASED, owner_confirm.text
        assert owner_confirm.free_authorized is True
        assert owner_confirm.invoice_sent is False
        assert stack.session.invoices == []
        owner_order = stack.orders.store.get(owner_confirm.order_id)
        assert owner_order is not None
        assert owner_order.quote.authorization_source is \
            AuthorizationSource.ADMIN_BYPASS
        assert owner_order.quote.list_price_xtr == 555
        assert owner_order.quote.actual_price_xtr == 0
        assert panel.order_price_text(owner_order) == "Бесплатно"
        owner_payload = await shop_api._order_payload(
            stack.service, owner_order, viewer_id=OWNER_ID)
        assert owner_payload["price_display_label"] == (
            f"555 ★ · {FOR_YOU_FREE}")
        assert owner_payload["list_price_xtr"] == 555
        assert owner_payload["payable_price_xtr"] == 0
        assert owner_payload["privilege_label"] == FOR_YOU_FREE

        # Ordinary member: same action shows real 555 without privilege and
        # creates a real Stars invoice for exactly that amount.
        member_intake = _intake(stack, BAN_DAY)
        member_preview = await member_intake.describe(
            user_id=MEMBER, chat_id=CHAT, product_key="moderation",
            text="забань u7002 на сутки", reply=_reply(7002))
        assert member_preview.status == STATUS_PREVIEW, member_preview.text
        mprev = member_preview.preview
        assert mprev["effective_price_xtr"] == 555
        assert mprev["price_xtr"] == 555
        assert mprev["privilege_label"] == ""
        assert mprev["price_text"] == "555 ★"
        assert ("555 ★. При отклонении голосования — возврат."
                in member_preview.text)
        assert FOR_YOU_FREE not in member_preview.text
        assert [b["label"] for b in mprev["buttons"]][0] == "Оплатить 555 ★"
        member_confirm = await member_intake.confirm(
            user_id=MEMBER, chat_id=CHAT,
            session_id=member_preview.session_id,
            expected_fingerprint=mprev["fingerprint"])
        assert member_confirm.status == STATUS_PURCHASED, member_confirm.text
        assert member_confirm.free_authorized is False
        assert member_confirm.invoice_sent is True
        assert stack.session.invoices[-1]["amount"] == 555
        member_order = stack.orders.store.get(member_confirm.order_id)
        assert member_order.quote.authorization_source is \
            AuthorizationSource.STARS
        assert member_order.quote.actual_price_xtr == 555
        assert panel.order_price_text(member_order) == "555 ★"
        member_payload = await shop_api._order_payload(
            stack.service, member_order, viewer_id=MEMBER)
        assert member_payload["price_display_label"] == "555 ★"
        assert member_payload["privilege_label"] == ""
        assert member_payload["amount_xtr"] == 555

        # Virtual Stars payment through the real payment boundary binds the
        # invoice amount to this order without real Stars spend.
        invoice = stack.session.invoices[-1]
        paid = await stack.service.handle_successful_payment(
            payer_user_id=MEMBER, chat_id=CHAT, currency="XTR",
            total_amount=555, invoice_payload=str(invoice["payload"]),
            charge_id="charge:price-display-349",
            paid_at=stack.now, now=stack.now)
        assert paid.enqueued is True, paid.reason
        paid_order = stack.orders.store.get(member_order.order_id)
        assert paid_order.payment is not None
        assert paid_order.payment.amount_xtr == 555
        assert panel.order_price_text(paid_order) == "555 ★"

        # Free-for-all action: mute free up to 1 day is Бесплатно for everyone,
        # never owner-privilege wording, even for the owner.
        mute_intake = _intake(stack, MUTE_DAY)
        mute_owner = await mute_intake.describe(
            user_id=OWNER_ID, chat_id=CHAT, product_key="moderation",
            text="замуть u7003 на сутки", reply=_reply(7003))
        assert mute_owner.status == STATUS_PREVIEW, mute_owner.text
        assert mute_owner.preview["effective_price_xtr"] == 0
        assert mute_owner.preview["privilege_label"] == ""
        assert "Бесплатно. Решает голосование." in mute_owner.text
        assert FOR_YOU_FREE not in mute_owner.text

        # Change the current catalog price; the history snapshot stays as
        # purchased (never recalculated from the new catalog).
        changed_values = _synthetic_moderation_values()
        changed_values["shop.products.moderation.tiers"] = [
            {"tier_id": "s1", "name": "Час", "duration_seconds": HOUR,
             "price_xtr": 999},
            {"tier_id": "s2", "name": "День", "duration_seconds": DAY,
             "price_xtr": 999},
            {"tier_id": "s3", "name": "Неделя", "duration_seconds": 7 * DAY,
             "price_xtr": 999},
            {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
             "price_xtr": 999},
        ]
        changed_catalog = make_catalog(
            changed_values, chat_id=CHAT, overrides={},
            migration_state="applied")
        day_offer = changed_catalog.evaluate(
            ProductKey.MODERATION,
            OfferContext(chat_id=CHAT, viewer=_member_viewer(),
                         target={"action_key": "temp_ban",
                                 "target_user_id": TARGET},
                         executor_available=True, vote_available=True),
            duration_seconds=DAY)
        assert day_offer.effective_price_xtr == 999
        # Old orders retain their frozen 555 snapshot and labels.
        assert panel.order_price_text(stack.orders.store.get(
            owner_order.order_id)) == "Бесплатно"
        assert panel.order_price_text(stack.orders.store.get(
            member_order.order_id)) == "555 ★"
        owner_history = panel.purchases_text([owner_order])
        assert "Бесплатно" in owner_history
        assert FOR_YOU_FREE not in owner_history
    finally:
        await stack.close()
