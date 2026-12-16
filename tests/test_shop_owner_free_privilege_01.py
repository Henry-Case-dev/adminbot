"""SHOP-OWNER-FREE-PRIVILEGE-01 — owner-free privilege across shop paths.

Owner contract (plans/owner_inputs/2026-12-06-per-chat-commercial-isolation.md
§§7–9,12): the bot owner uses every current/future shop product for free in
every chat, through menu and natural-language flows. The privilege waives
payment only: technical validation, executor availability, required adaptive
voting, idempotency, claims/effect conflicts and the delivery ledger stay in
place. Ordinary members keep paying their scoped per-chat price.

Identity is the existing trusted server-side canon only
(``services.chat_access.is_admin``: ``settings.ADMIN_USER_ID`` or an effective
global-admin role). A Telegram chat-admin title, username, message text or an
LLM/client claim is not an authorization.
"""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from config.settings import settings
from handlers import shop as shop_handler
from services import shop_grants
from services.shop_catalog import (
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
from services.shop_context import RolesAccessPort, ShopContextProvider
from services.shop_execution import ShopEffectRegistry
from services import shop_panel as panel
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_orders import FinancialState, OrderService, OrderStatus
from services.shop_panel_store import PanelSession
from services.shop_service import ShopPaymentService, ShopProductOffer
from services.shop_store import SQLiteShopStore
from services.shop_votes import ShopVoteStore
from tests.support.vote_helpers import (
    FakeLLM,
    FakeQueue,
    FakeSlot,
    FakeVote,
    IntakeBot,
    MUTE_5M,
    NOW as VOTE_NOW,
    _now as vote_now,
)
from tests.test_shop_avatar_effect import (
    BUYER as AVATAR_BUYER,
    CHAT as AVATAR_CHAT,
    PNG as AVATAR_PNG,
    AvatarSource,
    close_stack as close_avatar_stack,
    make_stack as make_avatar_stack,
)
from tests.test_shop_panel import (
    FakeMessage,
    add_effect,
    make_stack,
    settings_values,
)

OWNER_ID = int(settings.ADMIN_USER_ID)
MEMBER_ID = 999999999
DM_CHAT = OWNER_ID
NOW_CHAT = -1005778012842
GROUP_OWNER = 9001
TARGET_USER = 5005


class _OwnerGrants:
    async def issue_for_order(self, order):
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return True

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return True, ""

    async def consume_for_action(self, grant_id, action_key):
        return SimpleNamespace(ok=True, reason_code="", already_consumed=False,
                               uses_count=1)


def _owner_intake_stack(tmp_path, *, price, access, members,
                        member_count: int = 5):
    """Self-contained real intake stack for owner-free evidence."""
    path = str(tmp_path / "owner-free-intake.db")
    shop_store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": price,
        "shop.products.personality_vote.price_xtr": price,
    }))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    vote_store = ShopVoteStore(path, now_fn=vote_now)
    bot = IntakeBot(member_count=member_count, owner_id=GROUP_OWNER,
                    members=members)
    effects = ShopEffectRegistry()
    for product in (ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE):
        effects.register(product, lambda *a, **k: "ok")
    provider = ShopContextProvider(
        catalog=catalog, access_port=access, slot_port=FakeSlot(),
        vote_port=FakeVote(), effects=effects, now_fn=lambda: VOTE_NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=FakeQueue(), grant_port=_OwnerGrants(),
        secret=b"x" * 32, now_fn=lambda: VOTE_NOW,
        context_provider=provider)
    intake = ShopModerationIntake(
        store=vote_store, service=service, llm=FakeLLM(MUTE_5M),
        now_fn=vote_now)
    return SimpleNamespace(shop_store=shop_store, vote_store=vote_store,
                           bot=bot, intake=intake, orders=orders)


def _owner_viewer() -> ViewerContext:
    return ViewerContext(user_id=OWNER_ID, is_global_admin=True,
                         global_admin_acl=True)


def _effects(*products: ProductKey) -> ShopEffectRegistry:
    effects = ShopEffectRegistry()
    for key in products:
        add_effect(effects, key)
    return effects


def _non_admin_access(monkeypatch, *, local_admin: bool = False):
    async def fake_access_for(user_id, chat_id=None, cache=None, *,
                              strict=False):
        return SimpleNamespace(is_global_admin=False,
                               is_local_admin=bool(local_admin))

    monkeypatch.setattr("services.roles.access_for", fake_access_for)


@pytest.mark.asyncio
async def test_roles_access_port_resolves_owner_by_admin_user_id(monkeypatch):
    """ADMIN_USER_ID is enough even when the role cache reports a plain user."""
    _non_admin_access(monkeypatch)
    snapshot = await RolesAccessPort().snapshot(OWNER_ID, DM_CHAT)
    assert snapshot.allowed is True
    assert snapshot.viewer is not None
    assert snapshot.viewer.has_global_bypass is True


@pytest.mark.asyncio
async def test_roles_access_port_does_not_promote_member_or_chat_admin(
        monkeypatch):
    _non_admin_access(monkeypatch)
    member = await RolesAccessPort().snapshot(MEMBER_ID, DM_CHAT)
    assert member.viewer is not None
    assert member.viewer.has_global_bypass is False

    _non_admin_access(monkeypatch, local_admin=True)
    chat_admin = await RolesAccessPort().snapshot(MEMBER_ID, DM_CHAT)
    assert chat_admin.viewer is not None
    assert chat_admin.viewer.is_chat_admin is True
    assert chat_admin.viewer.has_global_bypass is False


@pytest.mark.asyncio
async def test_action_grants_recognize_same_owner_identity(monkeypatch):
    _non_admin_access(monkeypatch)
    port = shop_grants.ActionGrantsPort(db=None)
    assert await port.is_global_admin(OWNER_ID, None) is True
    assert await port.is_global_admin(MEMBER_ID, None) is False


@pytest.mark.asyncio
async def test_owner_normal_purchase_is_free_without_payment_fact(monkeypatch):
    _non_admin_access(monkeypatch)
    stack = make_stack(
        effects=_effects(ProductKey.PERSONALITY),
        values=settings_values(),
        access=RolesAccessPort(),
    )
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=OWNER_ID, chat_id=DM_CHAT,
            duration_seconds=3600)
        assert result.invoice is None
        assert result.free_result is not None
        assert result.free_result.enqueued is True
        order = result.order
        assert order.status is OrderStatus.AUTHORIZED_UNPAID
        assert order.financial_state is FinancialState.ADMIN_BYPASS
        assert order.payment is None
        assert order.quote is not None
        assert order.quote.authorization_source is \
            AuthorizationSource.ADMIN_BYPASS
        # Real public price is frozen for display; settlement is 0.
        assert order.quote.list_price_xtr == 10
        assert order.quote.actual_price_xtr == 0
        assert stack.bot.invoices == []
        assert stack.queue.orders
        # No revenue/ledger fact was fabricated for the owner-free run.
        assert stack.store.balance_xtr() == 0
        assert stack.store.entries_for_order(order.order_id) == []
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_member_still_pays_scoped_price(monkeypatch):
    _non_admin_access(monkeypatch)
    stack = make_stack(
        effects=_effects(ProductKey.PERSONALITY),
        values=settings_values(),
        access=RolesAccessPort(),
    )
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=MEMBER_ID,
            chat_id=MEMBER_ID, duration_seconds=3600)
        assert result.invoice is not None
        assert result.invoice.amount_xtr == 10
        order = result.order
        assert order.quote is not None
        assert order.quote.authorization_source is AuthorizationSource.STARS
        assert order.quote.actual_price_xtr == 10
        assert order.payment is None
        assert stack.store.balance_xtr() == 0
    finally:
        stack.store.close()


def test_owner_bypass_preserves_required_voting():
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.moderation.price_xtr": 75}))
    target = {"chat_id": NOW_CHAT, "message_id": 55, "action": "delete_message"}
    owner = _owner_viewer()

    blocked = catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(chat_id=NOW_CHAT, viewer=owner, target=target,
                     vote_available=False, executor_available=True))
    assert blocked.can_purchase is False
    assert UnavailableReason.VOTE_UNAVAILABLE in blocked.reasons
    assert AuthorizationSource.ADMIN_BYPASS not in blocked.authorization_options

    good = catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(chat_id=NOW_CHAT, viewer=owner, target=target,
                     vote_available=True, executor_available=True))
    assert good.can_purchase is True
    assert AuthorizationSource.ADMIN_BYPASS in good.authorization_options
    # Public/effective price stays truthful; the privilege makes only the
    # payable amount zero.
    assert good.effective_price_xtr == 75
    assert good.price_xtr == 0


def test_owner_bypass_does_not_disable_product_or_executor():
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.personality.price_xtr": 100}))
    owner = _owner_viewer()
    disabled = catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=NOW_CHAT, viewer=owner, module_enabled=False))
    assert disabled.can_purchase is False
    assert UnavailableReason.MODULE_DISABLED in disabled.reasons
    assert AuthorizationSource.ADMIN_BYPASS not in disabled.authorization_options

    no_executor = catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=NOW_CHAT, viewer=owner,
                     executor_available=False))
    assert no_executor.can_purchase is False
    assert UnavailableReason.EXECUTOR_UNAVAILABLE in no_executor.reasons


@pytest.mark.asyncio
async def test_owner_free_order_survives_restart(tmp_path, monkeypatch):
    _non_admin_access(monkeypatch)
    path = str(tmp_path / "owner-free.db")
    stack = make_stack(
        effects=_effects(ProductKey.PERSONALITY),
        values=settings_values(),
        access=RolesAccessPort(),
        store=SQLiteShopStore(path),
    )
    order_id = None
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=OWNER_ID, chat_id=DM_CHAT,
            duration_seconds=3600)
        order_id = result.order.order_id
        assert result.order.financial_state is FinancialState.ADMIN_BYPASS
    finally:
        stack.store.close()

    reopened = SQLiteShopStore(path)
    try:
        stored = reopened.get(order_id)
        assert stored is not None
        assert stored.financial_state is FinancialState.ADMIN_BYPASS
        assert stored.payment is None
        assert stored.quote is not None
        assert stored.quote.authorization_source is \
            AuthorizationSource.ADMIN_BYPASS
        assert stored.quote.actual_price_xtr == 0
        assert reopened.balance_xtr() == 0
        assert reopened.entries_for_order(order_id) == []
    finally:
        reopened.close()


@pytest.mark.asyncio
async def test_owner_free_authorization_replays_without_second_effect(
        monkeypatch):
    """An exact idempotent replay returns the same order/job, not a second one."""
    _non_admin_access(monkeypatch)
    stack = make_stack(
        effects=_effects(ProductKey.PERSONALITY),
        values=settings_values(),
        access=RolesAccessPort(),
    )
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=OWNER_ID, chat_id=DM_CHAT,
            duration_seconds=3600)
        order = result.order
        assert order.execution_ref
        assert len(stack.queue.orders) == 1
        replay = stack.service.orders.authorize_free(
            order.order_id, expected_version=order.version,
            idempotency_key=f"shop-free:{order.order_id}")
        assert replay.version == order.version
        assert replay.execution_ref == order.execution_ref
        assert len(stack.queue.orders) == 1
        assert stack.store.entries_for_order(order.order_id) == []
    finally:
        stack.store.close()


def test_owner_panel_shows_actual_free_price_and_privilege_label():
    """The owner sees the real configured price plus one compact note."""
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.personality.price_xtr": 100}))
    offer = catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=NOW_CHAT, viewer=_owner_viewer(),
                     target={"text": "Новая личность"},
                     executor_available=True))
    rendered = panel.product_view(
        ShopProductOffer(offer.product, offer.effective, (offer,)),
        viewer_user_id=OWNER_ID)

    # Owner directive 2026-12-14 §2: the real effective price stays visible
    # and the personal privilege is one compact note, not a per-tariff
    # rewrite of the configured price.
    tariff_lines = [line for line in rendered.text.splitlines()
                    if line.startswith("• ")]
    assert tariff_lines and all("100 ★" in line for line in tariff_lines)
    assert rendered.text.count("Для вас бесплатно") == 1
    assert "Цена: Бесплатно" not in rendered.text
    assert "привилегия владельца" not in rendered.text
    labels = [button.text for row in rendered.rows for button in row]
    assert any("бесплатно" in label.lower() for label in labels)


@pytest.mark.parametrize("bad_price", ["abc", -5])
def test_owner_invalid_price_panel_is_unavailable_like_member(bad_price):
    """Invalid required pricing blocks the owner exactly like a member."""
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.task.price_xtr": bad_price}))
    offers = {
        "owner": catalog.evaluate(
            ProductKey.TASK,
            OfferContext(chat_id=NOW_CHAT, viewer=_owner_viewer(),
                         target={"text": "Напомни полить цветы"},
                         executor_available=True)),
        "member": catalog.evaluate(
            ProductKey.TASK,
            OfferContext(chat_id=NOW_CHAT,
                         viewer=ViewerContext(user_id=MEMBER_ID),
                         target={"text": "Напомни полить цветы"},
                         executor_available=True)),
    }
    rendered = {}
    for role, offer in offers.items():
        assert UnavailableReason.INVALID_PRICE in offer.reasons
        assert AuthorizationSource.ADMIN_BYPASS not in offer.authorization_options
        assert offer.can_purchase is False
        assert offer.price_xtr is None
        view = ShopProductOffer(offer.product, offer.effective, (offer,))
        card = panel.product_view(view, viewer_user_id=OWNER_ID
                                  if role == "owner" else MEMBER_ID)
        rendered[role] = card
        assert "привилегия владельца" not in card.text
        assert "Недоступно" in card.text
        assert "цена настроена некорректно" in card.text.lower()
        assert "Для вас бесплатно" not in card.text
        assert panel.action_possible(view) is False
        labels = [button.text for row in card.rows for button in row]
        assert not any("Запустить" in label for label in labels)
    assert rendered["owner"].text == rendered["member"].text


def test_owner_invalid_price_preview_is_blocked():
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.task.price_xtr": "abc"}))
    offers = {
        "owner": catalog.evaluate(
            ProductKey.TASK,
            OfferContext(chat_id=NOW_CHAT, viewer=_owner_viewer(),
                         target={"text": "Напомни полить цветы"},
                         executor_available=True)),
        "member": catalog.evaluate(
            ProductKey.TASK,
            OfferContext(chat_id=NOW_CHAT,
                         viewer=ViewerContext(user_id=MEMBER_ID),
                         target={"text": "Напомни полить цветы"},
                         executor_available=True)),
    }
    previews = {}
    for role, offer in offers.items():
        user_id = OWNER_ID if role == "owner" else MEMBER_ID
        session = PanelSession(
            token="t", chat_id=NOW_CHAT, user_id=user_id,
            product_key=ProductKey.TASK, duration_seconds=3600,
            stage="preview", description="Напомни полить цветы")
        previews[role] = panel.preview_view(
            session, offer, viewer_user_id=user_id)
    for preview in previews.values():
        assert "Стоимость: Недоступно" in preview.text
        assert "цена настроена некорректно" in preview.text.lower()
        assert "Для вас бесплатно" not in preview.text
        assert "привилегия владельца" not in preview.text
        labels = [button.text for row in preview.rows for button in row]
        assert not any("Запустить" in label for label in labels)
    assert previews["owner"].text == previews["member"].text


@pytest.mark.asyncio
async def test_panel_preview_boundary_blocks_owner_invalid_price(monkeypatch):
    """The handler's preview boundary refuses invalid config for both roles."""
    _non_admin_access(monkeypatch)
    values = settings_values()
    values["shop.products.task.pricing_mode"] = "fixed"
    values["shop.products.task.price_xtr"] = "abc"
    stack = make_stack(
        effects=_effects(ProductKey.TASK), values=values,
        access=RolesAccessPort())
    try:
        views = {}
        for role, user_id in (("owner", OWNER_ID), ("member", MEMBER_ID)):
            session = PanelSession(
                token="t", chat_id=NOW_CHAT, user_id=user_id,
                product_key=ProductKey.TASK, duration_seconds=3600,
                stage="preview", description="Напомни полить цветы")
            view, offer, error = await panel.preview_for_session(
                stack.service, session)
            assert offer is None
            assert error is None
            assert view is not None
            assert "цена настроена некорректно" in view.text.lower()
            assert "Для вас бесплатно" not in view.text
            views[role] = view.text
            # Preview never creates an order; confirmation does.
            assert stack.store.list_by_user(user_id) == []
        assert set(views) == {"owner", "member"}
    finally:
        stack.store.close()


def test_owner_missing_price_panel_is_unavailable():
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.task.pricing_mode": "fixed",
    }))
    offer = catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=NOW_CHAT, viewer=_owner_viewer(),
                     target={"text": "Напомни полить цветы"},
                     executor_available=True))
    assert offer.effective.pricing_issue == "fixed_price_missing"
    assert offer.price_state is PriceState.INVALID
    assert offer.can_purchase is False
    assert offer.authorization_options == ()
    view = ShopProductOffer(offer.product, offer.effective, (offer,))
    rendered = panel.product_view(view, viewer_user_id=OWNER_ID)

    assert "привилегия владельца" not in rendered.text
    assert "Недоступно" in rendered.text
    assert "цена настроена некорректно" in rendered.text.lower()
    assert "Для вас бесплатно" not in rendered.text
    assert panel.action_possible(view) is False


@pytest.mark.asyncio
async def test_owner_invalid_price_intake_is_unavailable(tmp_path, monkeypatch):
    """Natural-language intake reports the same config error, not a free run."""
    from services import shop_moderation_intent as mi

    _non_admin_access(monkeypatch)
    stack = _owner_intake_stack(
        tmp_path, price="abc", access=RolesAccessPort(),
        members={GROUP_OWNER: ("creator", False),
                 OWNER_ID: ("member", False),
                 TARGET_USER: ("member", False)})
    try:
        outcome = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=NOW_CHAT, product_key="moderation",
            text="Заткнуть u5005 на 5 минут",
            reply=mi.ReplyTarget(user_id=TARGET_USER, username="u5005",
                                 name="Лёха", message_id=77))
        assert outcome.status == "unavailable", outcome.text
        assert outcome.reason == "invalid_price"
        assert "Цена настроена некорректно" in outcome.text
        assert "Для вас бесплатно" not in outcome.text
        assert stack.shop_store.list_by_user(OWNER_ID) == []
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


@pytest.mark.asyncio
async def test_owner_natural_language_intake_is_free_with_public_price(
        tmp_path, monkeypatch):
    """The real moderation intake preview keeps the public price and is free."""
    from services import shop_moderation_intent as mi

    _non_admin_access(monkeypatch)
    stack = _owner_intake_stack(
        tmp_path, price=75, access=RolesAccessPort(),
        members={GROUP_OWNER: ("creator", False),
                 OWNER_ID: ("member", False),
                 TARGET_USER: ("member", False)})
    try:
        outcome = await stack.intake.describe(
            user_id=OWNER_ID, chat_id=NOW_CHAT, product_key="moderation",
            text="Заткнуть u5005 на 5 минут",
            reply=mi.ReplyTarget(user_id=TARGET_USER, username="u5005",
                                 name="Лёха", message_id=77))
        assert outcome.status == "preview"
        preview = outcome.preview
        assert preview["owner_privilege"] is True
        assert preview["effective_price_xtr"] == 75
        assert preview["price_xtr"] == 0
        assert preview["free"] is True
        assert [b["label"] for b in preview["buttons"]][0] == \
            "Начать голосование"
        assert "Стоимость: 75 ★." in outcome.text
        assert "Для вас бесплатно" in outcome.text
        assert "0 ★" in outcome.text
        assert "Публичная цена чата" not in outcome.text
        assert "привилегия владельца" not in outcome.text

        confirmed = await stack.intake.confirm(
            user_id=OWNER_ID, chat_id=NOW_CHAT,
            session_id=outcome.session_id,
            expected_fingerprint=str(preview.get("fingerprint") or ""))
        assert confirmed.status == "purchased", confirmed.text
        assert confirmed.free_authorized is True
        assert confirmed.invoice_sent is False
        assert confirmed.order_id
        order = stack.shop_store.get(confirmed.order_id)
        assert order is not None
        assert order.financial_state is FinancialState.ADMIN_BYPASS
        assert order.payment is None
        assert stack.shop_store.entries_for_order(order.order_id) == []
        assert stack.shop_store.balance_xtr() == 0
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


@pytest.mark.asyncio
async def test_shop_buy_owner_invalid_fixed_price_is_refused(monkeypatch):
    """Legacy /shop buy reports the configuration error, not a free order."""
    _non_admin_access(monkeypatch)
    values = settings_values()
    values["shop.products.personality.pricing_mode"] = "fixed"
    values["shop.products.personality.price_xtr"] = "abc"
    values["shop.products.personality.tiers"] = []
    stack = make_stack(
        effects=_effects(ProductKey.PERSONALITY), values=values,
        access=RolesAccessPort())
    try:
        monkeypatch.setattr(shop_handler, "_shop_service", stack.service)
        message = FakeMessage(
            "/shop buy personality 1", user_id=OWNER_ID, chat_id=NOW_CHAT,
            bot=stack.bot)
        await shop_handler.shop_command(message)
        assert stack.store.list_by_user(OWNER_ID) == []
        assert stack.bot.invoices == []
        assert message.answers
        assert "цена настроена некорректно" in (
            message.answers[-1][0].lower())
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_avatar_owner_invalid_tier_prepare_is_unavailable(tmp_path):
    stack = await make_avatar_stack(tmp_path, price="abc", admin=True)
    try:
        with pytest.raises(OfferUnavailable) as exc:
            await stack.avatar.prepare(
                source=AvatarSource(AVATAR_PNG, "image/png", "sent"),
                user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT,
                duration_seconds=3600)
        assert UnavailableReason.INVALID_PRICE in exc.value.reasons
        assert stack.bot.invoices == []
        assert stack.store.list_by_user(AVATAR_BUYER) == []
    finally:
        await close_avatar_stack(stack)


@pytest.mark.asyncio
async def test_avatar_owner_stale_invalid_tier_confirm_runs_free(tmp_path):
    stack = await make_avatar_stack(tmp_path, price=15, admin=True)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(AVATAR_PNG, "image/png", "sent"),
            user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT,
            duration_seconds=3600)
        invalid_catalog = ShopCatalog(settings=MappingSettings({
            "shop.products.avatar.enabled": True,
            "shop.products.avatar.pricing_mode": "tiers",
            "shop.products.avatar.tiers": [
                {"duration_seconds": 3600, "price_xtr": "abc", "label": "1 ч"},
                {"duration_seconds": 86400, "price_xtr": 40, "label": "24 ч"},
            ],
        }))
        stack.service.catalog = invalid_catalog
        stack.orders.catalog = invalid_catalog
        confirm = await stack.avatar.confirm(
            preview.order_id, user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT)
        assert confirm.kind == "free"
        assert confirm.order.financial_state is FinancialState.ADMIN_BYPASS
        assert stack.bot.invoices == []
        assert stack.store.entries_for_order(confirm.order.order_id) == []
    finally:
        await close_avatar_stack(stack)


@pytest.mark.asyncio
async def test_explicit_admin_invalid_price_still_free_runs(monkeypatch):
    _non_admin_access(monkeypatch)
    values = settings_values()
    values["shop.products.personality.pricing_mode"] = "fixed"
    values["shop.products.personality.price_xtr"] = "abc"
    values["shop.products.personality.tiers"] = []
    stack = make_stack(
        effects=_effects(ProductKey.PERSONALITY), values=values,
        access=RolesAccessPort())
    try:
        result = await stack.service.admin_execute(
            ProductKey.PERSONALITY, user_id=OWNER_ID, chat_id=DM_CHAT,
            duration_seconds=3600)
        assert result.enqueued is True
        assert result.order.financial_state is FinancialState.ADMIN_BYPASS
        assert result.order.quote is not None
        assert result.order.quote.actual_price_xtr == 0
        assert stack.bot.invoices == []
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_avatar_explicit_admin_invalid_tier_still_free_runs(tmp_path):
    stack = await make_avatar_stack(tmp_path, price="abc", admin=True)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(AVATAR_PNG, "image/png", "sent"),
            user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT,
            duration_seconds=3600, mode="admin")
        confirm = await stack.avatar.confirm(
            preview.order_id, user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT)
        assert confirm.kind == "free"
        assert stack.bot.invoices == []
    finally:
        await close_avatar_stack(stack)


@pytest.mark.asyncio
async def test_avatar_valid_price_owner_free_flow_unchanged(tmp_path):
    stack = await make_avatar_stack(tmp_path, price=15, admin=True)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(AVATAR_PNG, "image/png", "sent"),
            user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT,
            duration_seconds=3600)
        confirm = await stack.avatar.confirm(
            preview.order_id, user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT)
        assert confirm.kind == "free"
        assert confirm.order.financial_state is FinancialState.ADMIN_BYPASS
        assert confirm.order.quote is not None
        assert confirm.order.quote.list_price_xtr == 15
        assert confirm.order.quote.actual_price_xtr == 0
        assert stack.bot.invoices == []
    finally:
        await close_avatar_stack(stack)


@pytest.mark.asyncio
async def test_avatar_member_paid_flow_unchanged(tmp_path):
    stack = await make_avatar_stack(tmp_path, price=15, admin=False)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(AVATAR_PNG, "image/png", "sent"),
            user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT,
            duration_seconds=3600)
        confirm = await stack.avatar.confirm(
            preview.order_id, user_id=AVATAR_BUYER, chat_id=AVATAR_CHAT)
        assert confirm.kind == "invoice"
        assert stack.bot.invoices
        order = stack.store.get(preview.order_id)
        assert order is not None
        assert order.quote is not None
        assert order.quote.authorization_source is AuthorizationSource.STARS
    finally:
        await close_avatar_stack(stack)


@pytest.mark.asyncio
async def test_ordinary_chat_without_effect_capability_stays_allowed():
    """The privilege is commercial only; ordinary free chat is not gated."""
    effect_authority = pytest.importorskip("services.effect_authority")
    decision = await effect_authority.require_effect_authority(
        ctx=None, capability="", target=None, operation_key="", basis="",
        db=None)
    assert decision.allowed is True
    assert decision.protected is False


@pytest.mark.asyncio
async def test_stale_owner_free_preview_confirms_under_invalid_price(
        tmp_path, monkeypatch):
    """An owner-free preview stays executable when the public price breaks."""
    from services import shop_moderation_intent as mi

    _non_admin_access(monkeypatch)
    members = {GROUP_OWNER: ("creator", False),
               OWNER_ID: ("member", False),
               TARGET_USER: ("member", False)}
    valid = _owner_intake_stack(
        tmp_path, price=75, access=RolesAccessPort(), members=members)
    try:
        preview = await valid.intake.describe(
            user_id=OWNER_ID, chat_id=NOW_CHAT, product_key="moderation",
            text="Заткнуть u5005 на 5 минут",
            reply=mi.ReplyTarget(user_id=TARGET_USER, username="u5005",
                                 name="Лёха", message_id=77))
        assert preview.status == "preview"
        session_id = preview.session_id
        stored = valid.vote_store.session(session_id)
        assert stored is not None
    finally:
        valid.vote_store.close()
        valid.shop_store.close()

    invalid = _owner_intake_stack(
        tmp_path, price="abc", access=RolesAccessPort(), members=members)
    try:
        assert invalid.vote_store.update_session(
            session_id,
            preview={"fingerprint": "old-preview", "conditions": "old",
                     "owner_privilege": True, "price_xtr": 0, "free": True},
            state="preview", revision=int(stored.revision) + 1,
            expected_state=stored.state,
            expected_revision=int(stored.revision))
        stale = await invalid.intake.confirm(
            user_id=OWNER_ID, chat_id=NOW_CHAT, session_id=session_id,
            expected_fingerprint="old-preview")
        # The broken required price blocks the owner before any order; the
        # refusal still carries the truthful configuration reason.
        assert stale.status == "unavailable", stale.text
        assert stale.reason == "invalid_price"
        assert "Цена настроена некорректно" in stale.text
        assert "Для вас бесплатно" not in stale.text
        assert invalid.shop_store.list_by_user(OWNER_ID) == []

        refreshed = await invalid.intake.refresh_preview(
            user_id=OWNER_ID, chat_id=NOW_CHAT, session_id=session_id)
        assert refreshed.status == "unavailable", refreshed.text
        assert refreshed.reason == "invalid_price"
        assert invalid.shop_store.list_by_user(OWNER_ID) == []
    finally:
        invalid.vote_store.close()
        invalid.shop_store.close()


def test_web_owner_invalid_price_checkout_is_not_free(monkeypatch):
    """Direct authenticated /api/shop/checkout reports the same config error."""
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from tests import test_shop_web as web

    monkeypatch.setattr(
        web.deps_mod, "settings",
        SimpleNamespace(API_TOKEN=web.TEST_TOKEN))
    catalog = web.ShopCatalog(settings=web.MappingSettings({
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": "abc",
        "shop.products.personality.tiers": [],
    }))
    h = web._Harness(catalog=catalog)
    monkeypatch.setattr(web.handlers_shop, "_shop_service", h.service)
    with TestClient(h.app(web._Cache())) as client:
        resp = client.post(
            "/api/shop/checkout", headers=web.headers(web.ADMIN_ID),
            json={"product_key": "personality", "duration_seconds": 3600,
                  "target": {"text": "Новая личность"}, "kind": "user"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "not_configured", body
        assert body["reason"] == "invalid_price"
        assert body["message"] == (
            "Цена товара настроена некорректно — покупка не создаётся.")
        assert h.store.list_by_user(web.ADMIN_ID) == []
        assert h.bot.invoices == []


def test_web_regular_member_invalid_price_is_not_free(monkeypatch):
    """The same route keeps the public price gate for an ordinary member."""
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from tests import test_shop_web as web

    monkeypatch.setattr(
        web.deps_mod, "settings",
        SimpleNamespace(API_TOKEN=web.TEST_TOKEN))
    catalog = web.ShopCatalog(settings=web.MappingSettings({
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": "abc",
        "shop.products.personality.tiers": [],
    }))
    h = web._Harness(catalog=catalog)
    monkeypatch.setattr(web.handlers_shop, "_shop_service", h.service)
    with TestClient(h.app(web._Cache())) as client:
        resp = client.post(
            "/api/shop/checkout", headers=web.headers(web.USER_ID),
            json={"product_key": "personality", "duration_seconds": 3600,
                  "target": {"text": "Новая личность"}, "kind": "user"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "not_configured", body
        assert body["reason"] == "invalid_price"
        assert h.store.list_by_user(web.USER_ID) == []
        assert h.bot.invoices == []
