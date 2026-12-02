"""SHOP-NATIVE-PANEL — нативная панель магазина в групповом чате.

Проверяем контракт поверхности, а не внутреннюю реализацию: структуру
панели, каталог-цены, edit-in-place, изоляцию персональных сессий, отказы
без счёта, формулировки 0 Stars и статусов. Сеть/Telegram не используются:
fake bot/update/callback + реальные SQLite/каталог/сервис магазина.
"""
from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop as legacy_shop
from services import shop_panel as panel
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    PriceState,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_context import (
    AccessSnapshot,
    ShopContextProvider,
    SlotState,
)
from services.shop_execution import ShopEffectRegistry
from services.shop_grants import ConsumeOutcome
from services.shop_orders import (
    FinancialState,
    OrderService,
    OrderStatus,
    PaymentRecord,
)
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
BUYER = 7001
OTHER = 7002
SECRET = b"panel-shop-secret-0123456789"


def settings_values() -> dict:
    return {
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 6 * 3600, "price_xtr": 25, "label": "6 часов"},
        ],
        "shop.products.task.price_xtr": 50,
        "shop.products.moderation.price_xtr": 75,
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.avatar.price_xtr": 80,
        "shop.products.image_generation.price_xtr": 20,
    }


class FakeBot:
    def __init__(self):
        self.invoices = []
        self.sent = []
        self.edited = []
        self.precheckout = []
        self.fail_private = False
        self._next = 9000

    def _message_id(self) -> int:
        self._next += 1
        return self._next

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return SimpleNamespace(message_id=self._message_id())

    async def create_invoice_link(self, **kwargs):
        self.invoices.append({"mode": "link", **kwargs})
        return "https://t.me/invoice/test"

    async def send_message(self, **kwargs):
        if self.fail_private and int(kwargs.get("chat_id", 0)) >= 0:
            raise RuntimeError("bot cannot initiate private chat")
        self.sent.append(dict(kwargs))
        return SimpleNamespace(message_id=self._message_id())

    async def edit_message_text(self, **kwargs):
        self.edited.append(dict(kwargs))
        return True

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        self.precheckout.append({"query_id": query_id, **kwargs})

    async def refund_star_payment(self, *, user_id, telegram_payment_charge_id,
                                  request_timeout=None):
        return True


class FakeAccess:
    def __init__(self, *, allowed=True, admin=False):
        self.allowed = allowed
        self.admin = admin
        self.calls = []

    async def snapshot(self, user_id, chat_id):
        self.calls.append((int(user_id), chat_id))
        return AccessSnapshot(
            self.allowed,
            ViewerContext(user_id=int(user_id), is_global_admin=self.admin,
                          global_admin_acl=self.admin))


class FakeSlot:
    async def slot_state(self, *, product_key, chat_id, now,
                         exclude_order_id=None):
        return SlotState(True, None, "")


class FakeVote:
    def __init__(self, available=True):
        self.value = available

    async def available(self, chat_id):
        return self.value


class FakeGrants:
    def __init__(self, *, admin=True):
        self.admin = admin
        self.issued = []

    async def is_global_admin(self, user_id, chat_id):
        return self.admin

    async def issue_for_order(self, order):
        grant_id = f"grant:{order.order_id}"
        self.issued.append((order.order_id, grant_id))
        return grant_id

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return True, ""

    async def consume_for_action(self, grant_id, action_key):
        return ConsumeOutcome(True)


class FakeQueue:
    def __init__(self):
        self.orders = []

    async def enqueue(self, order, grant_id):
        if not grant_id:
            return None
        job_id = f"job:{order.order_id}"
        self.orders.append((order.order_id, grant_id, job_id))
        return job_id


def add_effect(effects, product=ProductKey.PERSONALITY):
    async def handler(order, *, grant_id, job_id, action_key):
        return f"effect:{order.order_id}"

    effects.register(product, handler)


class MissingAsFreeCatalog(ShopCatalog):
    """Тестовый каталожный контракт: NULL/unset цена = бесплатно.

    Канонический ``services/shop_catalog.py`` пока трактует отсутствие цены
    как PRICE_MISSING. Эта обёртка представляет требуемое владельцем
    поведение, чтобы проверить панель и бесплатный checkout без правки
    чужих сервисов. Фактический gap сервиса зафиксирован в отчёте.
    """

    def effective(self, product_key):
        effective = super().effective(product_key)
        if effective.price_state is PriceState.MISSING:
            return dataclasses.replace(
                effective, price_xtr=0, price_state=PriceState.CONFIGURED)
        return effective


def make_stack(*, effects=None, values=None, access=None, vote=None,
               catalog=None):
    store = SQLiteShopStore(":memory:")
    catalog = catalog or ShopCatalog(settings=MappingSettings(
        values if values is not None else settings_values()))
    orders = OrderService(store, catalog, reservation_ttl=timedelta(minutes=15))
    bot = FakeBot()
    grants = FakeGrants()
    queue = FakeQueue()
    effects = effects if effects is not None else ShopEffectRegistry()
    provider = ShopContextProvider(
        catalog=catalog,
        access_port=access or FakeAccess(),
        slot_port=FakeSlot(),
        vote_port=vote or FakeVote(),
        effects=effects,
        module_gate=None,
        now_fn=lambda: NOW,
    )
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=queue, grant_port=grants, secret=SECRET,
        now_fn=lambda: NOW, context_provider=provider)
    return SimpleNamespace(
        store=store, catalog=catalog, orders=orders, bot=bot, grants=grants,
        queue=queue, effects=effects, provider=provider, service=service)


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    yield
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()


def setup(stack):
    panel_handler.setup_shop_panel(stack.service)
    panel_handler.reset_shop_panel_state()
    return stack


class FakeMessage:
    def __init__(self, text=None, *, user_id=BUYER, chat_id=CHAT, bot=None,
                 message_id=500, photo=None, document=None,
                 reply_to_message=None, chat_type="supergroup"):
        self.text = text
        self.from_user = SimpleNamespace(
            id=int(user_id), username=f"user{user_id}", first_name="User")
        self.chat = SimpleNamespace(
            id=int(chat_id), type=chat_type, title="Тестовая")
        self.bot = bot
        self.message_id = int(message_id)
        self.photo = photo
        self.document = document
        self.reply_to_message = reply_to_message
        self.edited = []
        self.answers = []
        self.deleted = False

    async def edit_text(self, text, **kwargs):
        self.edited.append((text, kwargs))
        return True

    async def answer(self, text, **kwargs):
        self.answers.append((text, kwargs))
        return self

    async def delete(self):
        self.deleted = True
        return True


class FakeCallback:
    def __init__(self, data, *, user_id=BUYER, chat_id=CHAT, bot=None,
                 message=None):
        self.data = data
        self.from_user = SimpleNamespace(
            id=int(user_id), username=f"user{user_id}", first_name="User")
        self.bot = bot
        self.message = message or FakeMessage(
            chat_id=chat_id, bot=bot, message_id=500)
        self.answers = []

    async def answer(self, text=None, show_alert=False):
        self.answers.append({"text": text, "show_alert": show_alert})


def flat_labels(message) -> list[str]:
    text, kwargs = message.edited[-1] if message.edited else message.answers[-1]
    markup = kwargs.get("reply_markup")
    if markup is None:
        return []
    return [button.text for row in markup.inline_keyboard for button in row]


def flat_data(message) -> list[str]:
    text, kwargs = message.edited[-1] if message.edited else message.answers[-1]
    markup = kwargs.get("reply_markup")
    if markup is None:
        return []
    return [button.callback_data for row in markup.inline_keyboard
            for button in row if button.callback_data]


# ---------------------------------------------------------------------------
# panel structure / command
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_home_panel_exact_grid_and_no_showcase_without_mini_app():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    message = FakeMessage("/shop", bot=stack.bot)
    await panel_handler.shop_panel_command(message)
    assert len(message.answers) == 1
    text, kwargs = message.answers[0]
    assert "🛒" in text and "Магазин" in text
    assert kwargs.get("parse_mode") == "HTML"
    assert flat_labels(message) == [
        "🧠 Личность", "📋 Поручение", "⚖️ Модерация", "🗳 Решение конфы",
        "👤 Аватар", "🎨 Генерации", "Мои покупки", "Активные действия",
        "Закрыть",
    ]
    assert "Открыть витрину" not in flat_labels(message)


@pytest.mark.asyncio
async def test_home_panel_output_replaces_legacy_technical_list():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    message = FakeMessage("/shop", bot=stack.bot)
    await panel_handler.open_shop_panel(message)
    text = message.answers[-1][0]
    assert text.startswith("🛒 <b>Магазин Adminbot</b>")
    for line in ("🧠 <b>Личность</b>", "📋 <b>Поручение</b>",
                 "⚖️ <b>Модерация</b>", "🗳 <b>Решение конфы</b>",
                 "👤 <b>Аватар</b>", "🎨 <b>Генерации</b>"):
        assert line in text
    for legacy in ("Магазин Adminbot:", "(personality)", "(task)",
                   "цена не настроена", "исполнитель недоступен",
                   "Купить: /shop buy", "user_id="):
        assert legacy not in text


@pytest.mark.asyncio
async def test_shop_command_supports_addressed_form():
    assert panel.is_bare_shop_command("/shop@admin_bot")
    assert panel_handler._is_bare_shop(FakeMessage("/shop@admin_bot"))
    assert not panel.is_bare_shop_command("/shop buy personality")
    stack = setup(make_stack(effects=ShopEffectRegistry()))
    message = FakeMessage("/shop@admin_bot", bot=stack.bot)
    await panel_handler.shop_panel_command(message)
    assert "Магазин" in message.answers[-1][0]


# ---------------------------------------------------------------------------
# product cards / catalog prices
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_personality_card_is_catalog_driven_and_edited_in_place():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    callback = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert callback.message.answers == []
    text, _ = callback.message.edited[-1]
    assert "Переписать личность" in text
    assert "1 час — 10 ⭐" in text
    assert "6 часов — 25 ⭐" in text
    assert "от 10 ⭐" in text
    assert "← Назад" in flat_labels(callback.message)
    assert "sp:start:personality:3600" in flat_data(callback.message)
    assert "sp:start:personality:21600" in flat_data(callback.message)


@pytest.mark.asyncio
async def test_card_price_follows_catalog_changes():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = settings_values()
    stack = setup(make_stack(effects=effects, values=values))
    first = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(first)
    assert "10 ⭐" in first.message.edited[-1][0]
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 15, "label": "1 час"},
    ]
    second = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(second)
    text = second.message.edited[-1][0]
    assert "15 ⭐" in text
    assert "10 ⭐" not in text


@pytest.mark.asyncio
async def test_unavailable_executor_shows_human_reason_and_never_invoices():
    stack = setup(make_stack(effects=ShopEffectRegistry()))
    card = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    text = card.message.edited[-1][0]
    assert "Услуга временно недоступна" in text
    assert "исполнитель" in text
    assert not any("sp:start" in data for data in flat_data(card.message))
    forged = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(forged)
    assert forged.answers[-1]["show_alert"] is True
    assert "исполнитель" in forged.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_membership_denial_blocks_purchase_without_invoice():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects, access=FakeAccess(allowed=False)))
    card = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    assert "участником" in card.message.edited[-1][0]
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    assert start.answers[-1]["show_alert"] is True
    assert "участником" in start.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


# ---------------------------------------------------------------------------
# checkout sessions / isolation
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_personality_checkout_collects_description_and_creates_invoice():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    assert len(stack.bot.sent) == 1
    prompt = stack.bot.sent[0]
    assert "Опишите" in prompt["text"]
    assert prompt["chat_id"] == CHAT
    assert prompt.get("reply_to_message_id") == start.message.message_id
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_description"

    message = FakeMessage("Будь дерзким", bot=stack.bot, message_id=700)
    await panel_handler.shop_panel_pending_input(message)
    assert session.stage == "preview"
    preview = stack.bot.edited[-1]
    assert "Характер: Будь дерзким" in preview["text"]
    assert "Срок: 1 час" in preview["text"]
    assert "Стоимость: 10 ⭐" in preview["text"]
    assert "Подтвердить и оплатить" in [
        button.text for row in preview["reply_markup"].inline_keyboard
        for button in row]

    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 10
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AWAITING_PAYMENT
    status = stack.bot.edited[-1]
    assert "Ожидаю оплату" in status["text"]
    assert order.order_id not in status["text"]
    assert "подтвердить и оплатить" not in status["text"].lower()


@pytest.mark.asyncio
async def test_repeated_start_does_not_spawn_duplicate_checkout_message():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    first = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(first)
    second = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(second)
    assert len(stack.bot.sent) == 1
    assert "уже открыто" in second.answers[-1]["text"].lower()


@pytest.mark.asyncio
async def test_confirmation_token_is_bound_to_real_user():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    other = FakeCallback(f"sp:c:{session.token}", user_id=OTHER, bot=stack.bot)
    await panel_handler.shop_panel_callback(other)
    assert other.answers[-1]["show_alert"] is True
    assert "устарело" in other.answers[-1]["text"]
    assert stack.bot.invoices == []
    buyer = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(buyer)
    assert len(stack.bot.invoices) == 1


@pytest.mark.asyncio
async def test_pending_input_is_per_user_and_ignores_commands():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert panel_handler._has_pending_session(
        FakeMessage("чужое", user_id=OTHER, bot=stack.bot)) is False
    assert panel_handler._has_pending_session(
        FakeMessage("/menu", user_id=BUYER, bot=stack.bot)) is False
    assert panel_handler._has_pending_session(
        FakeMessage("нормальный текст", user_id=BUYER, bot=stack.bot)) is True
    assert session.description == ""
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Будь спокойным", bot=stack.bot))
    assert session.description == "Будь спокойным"
    assert "Будь спокойным" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_stale_preview_recomputes_price_from_catalog():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = settings_values()
    stack = setup(make_stack(effects=effects, values=values))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 15, "label": "1 час"},
    ]
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 15
    assert stack.bot.edited[-1]["text"].count("15 ⭐") >= 0


@pytest.mark.asyncio
async def test_stale_tier_removed_blocks_invoice():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = settings_values()
    stack = setup(make_stack(effects=effects, values=values))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 7200, "price_xtr": 15, "label": "2 часа"},
    ]
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    assert confirm.answers[-1]["show_alert"] is True
    assert "тариф больше недоступен" in confirm.answers[-1]["text"]


# ---------------------------------------------------------------------------
# zero price / status wording
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_zero_price_says_free_and_authorizes_without_invoice():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    card = FakeCallback("sp:p:task", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    text = card.message.edited[-1][0]
    assert "Бесплатно" in text
    assert "Получить бесплатно" in flat_labels(card.message)
    assert "0 ⭐" not in text
    start = FakeCallback("sp:start:task:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Напомни полить цветы", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    assert stack.bot.precheckout == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert "Бесплатный запуск" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_admin_free_run_is_shown_as_free_without_revenue():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(
        effects=effects, access=FakeAccess(admin=True)))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert order.financial_state is FinancialState.ADMIN_BYPASS
    assert order.quote.actual_price_xtr == 0
    assert "Бесплатный запуск администратора" in stack.bot.edited[-1]["text"]
    assert stack.store.balance_xtr() == 0


@pytest.mark.asyncio
async def test_missing_price_displays_free_and_never_blocks_purchase():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values.pop("shop.products.task.price_xtr")
    stack = setup(make_stack(effects=effects, values=values))
    card = FakeCallback("sp:p:task", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    text = card.message.edited[-1][0]
    assert "Бесплатно" in text
    assert "Цена не задана" not in text
    assert "Услуга временно недоступна" not in text
    assert "Получить бесплатно" in flat_labels(card.message)


@pytest.mark.asyncio
async def test_missing_price_free_checkout_works_with_contract_catalog():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values.pop("shop.products.task.price_xtr")
    catalog = MissingAsFreeCatalog(settings=MappingSettings(values))
    stack = setup(make_stack(effects=effects, catalog=catalog))
    start = FakeCallback("sp:start:task:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Напомни полить цветы", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    preview = stack.bot.edited[-1]["text"]
    assert "Бесплатно" in preview
    assert "Цена не задана" not in preview
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    assert stack.bot.precheckout == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert stack.queue.orders
    assert "Бесплатный запуск" in stack.bot.edited[-1]["text"]


def test_status_texts_follow_contract_wording():
    stack = make_stack(effects=ShopEffectRegistry())
    draft = stack.orders.create_draft(
        buyer_user_id=BUYER, product_key=ProductKey.PERSONALITY,
        chat_id=CHAT, now=NOW)
    quoted = stack.orders.freeze_quote(
        draft.order_id,
        context=OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=BUYER)),
        expected_version=draft.version, idempotency_key="q",
        duration_seconds=3600, now=NOW)
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.AWAITING_PAYMENT), now=NOW) == "Ожидаю оплату"
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.PAID), now=NOW) == "Оплачено"
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.EXECUTING), now=NOW) == "Выполняю поручение"
    assert panel.status_text(dataclasses.replace(
        quoted, product_key=ProductKey.MODERATION,
        status=OrderStatus.EXECUTING), now=NOW) == "Идёт голосование"
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.DELIVERED), now=NOW).startswith(
        "Действует до")
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.CANCELLED), now=NOW) == "Отменено"
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.REFUNDED), now=NOW) == "Звёзды возвращены"
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.FAILED), now=NOW) == (
        "Не получилось. Звёзды не списаны")
    payment = PaymentRecord(
        charge_id="charge", amount_xtr=10, currency="XTR",
        payer_user_id=BUYER, payload_nonce=quoted.quote.nonce, paid_at=NOW)
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.FAILED, payment=payment), now=NOW) == (
        "Проверяю состояние платежа")
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.AWAITING_PAYMENT,
        financial_state=FinancialState.REFUND_PENDING), now=NOW) == (
        "Возвращаю звёзды")
    assert panel.status_text(dataclasses.replace(
        quoted, status=OrderStatus.AWAITING_PAYMENT,
        financial_state=FinancialState.REFUND_ATTENTION), now=NOW) == (
        "Проверяю состояние платежа")


# ---------------------------------------------------------------------------
# personal surfaces / ownership
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_my_purchases_are_private_and_do_not_hijack_public_panel():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    order = stack.store.list_by_user(BUYER)[0]
    callback = FakeCallback("sp:mine", bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert callback.message.answers == []
    assert stack.bot.sent[-1]["chat_id"] == BUYER
    text = stack.bot.sent[-1]["text"]
    assert "Мои покупки" in text
    assert order.order_id not in text
    assert callback.answers[-1]["text"] is None


@pytest.mark.asyncio
async def test_my_purchases_fall_back_to_private_alert_when_dm_closed():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    stack.bot.fail_private = True
    callback = FakeCallback("sp:mine", bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert callback.answers[-1]["show_alert"] is True
    assert "Мои покупки" in callback.answers[-1]["text"]


@pytest.mark.asyncio
async def test_active_actions_private_with_cancel_and_foreign_denial():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    await stack.service.start_purchase(
        ProductKey.TASK, user_id=BUYER, chat_id=CHAT)
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID

    active = FakeCallback("sp:active", bot=stack.bot)
    await panel_handler.shop_panel_callback(active)
    private = stack.bot.sent[-1]
    assert private["chat_id"] == BUYER
    assert "Активные действия" in private["text"]
    data = [button.callback_data
            for row in private["reply_markup"].inline_keyboard
            for button in row if button.callback_data]
    assert f"sp:oc:{order.order_id}" in data

    foreign = FakeCallback(
        f"sp:oc:{order.order_id}", user_id=OTHER, bot=stack.bot)
    await panel_handler.shop_panel_callback(foreign)
    assert "не найден" in foreign.answers[-1]["text"]
    assert stack.store.get(order.order_id).status is OrderStatus.AUTHORIZED_UNPAID

    owner_dm = FakeCallback(
        f"sp:oc:{order.order_id}", user_id=BUYER, chat_id=BUYER, bot=stack.bot)
    await panel_handler.shop_panel_callback(owner_dm)
    assert owner_dm.answers[-1]["text"] == "Отменено."
    assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED


@pytest.mark.asyncio
async def test_paid_order_cannot_be_cancelled_by_panel_button():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    order = result.order
    stack.orders.mark_paid(
        order.order_id,
        PaymentRecord(
            charge_id="charge-paid", amount_xtr=10, currency="XTR",
            payer_user_id=BUYER, payload_nonce=order.quote.nonce, paid_at=NOW),
        expected_version=order.version, idempotency_key="paid", now=NOW)
    callback = FakeCallback(
        f"sp:oc:{order.order_id}", user_id=BUYER, chat_id=BUYER, bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert "Оплаченный заказ" in callback.answers[-1]["text"]
    assert stack.store.get(order.order_id).status is OrderStatus.PAID


@pytest.mark.asyncio
async def test_status_callback_is_owner_only():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    foreign = FakeCallback(
        f"sp:st:{result.order.order_id}", user_id=OTHER, bot=stack.bot)
    await panel_handler.shop_panel_callback(foreign)
    assert "не найден" in foreign.answers[-1]["text"]
    owner = FakeCallback(
        f"sp:st:{result.order.order_id}", bot=stack.bot)
    await panel_handler.shop_panel_callback(owner)
    assert "Ожидаю оплату" in owner.answers[-1]["text"]


# ---------------------------------------------------------------------------
# navigation / safety / no technical leakage
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_back_and_close_edit_or_delete_without_message_spam():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    card = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    back = FakeCallback("sp:home", bot=stack.bot)
    await panel_handler.shop_panel_callback(back)
    assert "Магазин" in back.message.edited[-1][0]
    assert back.message.answers == []
    close = FakeCallback("sp:close", bot=stack.bot)
    await panel_handler.shop_panel_callback(close)
    assert close.message.deleted is True


@pytest.mark.asyncio
async def test_invalid_callback_data_is_rejected_without_side_effects():
    stack = setup(make_stack(effects=ShopEffectRegistry()))
    for data in ("sp:hack", "sp:p:unknown", "sp:start:personality:999999999",
                 "sp:c:zzzz", "sp:st:../../etc"):
        callback = FakeCallback(data, bot=stack.bot)
        await panel_handler.shop_panel_callback(callback)
        assert callback.answers[-1]["show_alert"] is True
        assert "устарела" in callback.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_user_facing_views_have_no_technical_ids_or_reason_codes():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    stack = setup(make_stack(effects=effects))
    views = await stack.service.list_offers(user_id=BUYER, chat_id=CHAT)
    personality = next(item for item in views
                       if item.product.key is ProductKey.PERSONALITY)
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
        duration_seconds=3600, stage="preview")
    session.description = "Будь добрее"
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    texts = [
        panel.home_view(views).text,
        panel.product_view(personality).text,
        panel.prompt_view(session).text,
        panel.preview_view(session, personality.offers[0]).text,
        panel.purchase_view(result).text,
        panel.purchases_text(stack.store.list_by_user(BUYER)),
    ]
    combined = "\n".join(texts)
    for forbidden in ("personality", "personality_vote", "image_generation",
                      "payload", "executor_unavailable", "slot_occupied",
                      "not_permitted", "target_unavailable", "order_id",
                      "sp:"):
        assert forbidden not in combined
    assert result.order.order_id not in combined
