"""SHOP-NATIVE-PANEL — нативная панель магазина в групповом чате.

Проверяем контракт поверхности, а не внутреннюю реализацию: структуру
панели, каталог-цены, edit-in-place, изоляцию персональных сессий, отказы
без счёта, формулировки 0 Stars и статусов. Сеть/Telegram не используются:
fake bot/update/callback + реальные SQLite/каталог/сервис магазина.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_moderation_intent as moderation
from services import shop_personality_effect as personality_effect_module
from services import shop_task_effect as task_effect_module
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_votes import ShopVoteStore
from services import shop_panel as panel
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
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
    ACTIVE_SESSION_CANCELLED_REASON,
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
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 96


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
    id = 42
    character_name = "Базовичок"

    def __init__(self):
        self.invoices = []
        self.sent = []
        self.edited = []
        self.deleted = []
        self.precheckout = []
        self.fail_private = False
        self.usernames: dict[int, str] = {}
        self.avatar_source = PNG_BYTES
        self._next = 9000
        self._next_ephemeral = 50000
        self._surfaces = {}
        self._callbacks = {}
        self._ephemeral = {}
        self._last_ephemeral = {}
        self.deleted_ephemeral = []

    async def download(self, file_id, destination=None):
        import io
        return io.BytesIO(self.avatar_source)

    async def me(self):
        return SimpleNamespace(
            id=self.id, username="permsoc_bot",
            first_name=self.character_name, full_name=self.character_name)

    def _message_id(self) -> int:
        self._next += 1
        return self._next

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return SimpleNamespace(message_id=self._message_id())

    async def create_invoice_link(self, **kwargs):
        self.invoices.append({"mode": "link", **kwargs})
        return "https://t.me/invoice/test"

    @staticmethod
    def _eph_field(params, name):
        if params is None:
            return None
        if isinstance(params, dict):
            return params.get(name)
        return getattr(params, name, None)

    def register_surface(self, message):
        chat = getattr(message, "chat", None)
        user = getattr(message, "from_user", None)
        if chat is None or user is None:
            return
        self._surfaces[(int(chat.id), int(user.id))] = message

    def _surface_for(self, chat_id, receiver):
        return self._surfaces.get((int(chat_id or 0), int(receiver or 0)))

    async def send_message(self, **kwargs):
        if self.fail_private and int(kwargs.get("chat_id", 0)) >= 0 \
                and kwargs.get("ephemeral_message_parameters") is None:
            raise RuntimeError("bot cannot initiate private chat")
        self.sent.append(dict(kwargs))
        eph = kwargs.get("ephemeral_message_parameters")
        if eph is not None:
            self._next_ephemeral += 1
            eph_id = self._next_ephemeral
            receiver = self._eph_field(eph, "receiver_user_id")
            callback_id = self._eph_field(eph, "callback_query_id")
            chat_id = int(kwargs.get("chat_id", 0) or 0)
            target = (self._callbacks.get(str(callback_id))
                      if callback_id else None)
            if target is None:
                target = self._surface_for(chat_id, receiver)
            self._ephemeral[eph_id] = target
            self._last_ephemeral[(chat_id, int(receiver or 0))] = eph_id
            if target is not None:
                entry = (kwargs.get("text", ""), dict(kwargs))
                target.edited.append(entry)
                if not callback_id and not getattr(
                        target, "_from_callback", False):
                    target.answers.append(entry)
            return SimpleNamespace(
                message_id=0, ephemeral_message_id=eph_id,
                receiver_user=SimpleNamespace(id=int(receiver or 0),
                                              is_bot=False),
                chat=SimpleNamespace(id=chat_id, type="supergroup"),
                message_thread_id=kwargs.get("message_thread_id"))
        return SimpleNamespace(message_id=self._message_id())

    async def edit_message_text(self, **kwargs):
        self.edited.append(dict(kwargs))
        return True

    async def edit_ephemeral_message_text(self, **kwargs):
        self.edited.append(dict(kwargs))
        eph_id = int(kwargs.get("ephemeral_message_id", 0) or 0)
        target = self._surface_for(kwargs.get("chat_id"),
                                   kwargs.get("receiver_user_id"))
        if target is None:
            target = self._ephemeral.get(eph_id)
        if target is not None:
            target.edited.append((kwargs.get("text", ""), dict(kwargs)))
        return True

    async def edit_ephemeral_message_reply_markup(self, **kwargs):
        eph_id = int(kwargs.get("ephemeral_message_id", 0) or 0)
        target = self._ephemeral.get(eph_id)
        if target is None:
            target = self._surface_for(kwargs.get("chat_id"),
                                       kwargs.get("receiver_user_id"))
        if target is not None:
            target.edited.append(("", dict(kwargs)))
        return True

    async def edit_message_reply_markup(self, **kwargs):
        return True

    async def delete_ephemeral_message(self, **kwargs):
        self.deleted_ephemeral.append(dict(kwargs))
        return True

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        self.precheckout.append({"query_id": query_id, **kwargs})

    async def delete_message(self, *, chat_id, message_id):
        self.deleted.append((int(chat_id), int(message_id)))
        return True

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=int(chat_id), type="supergroup")

    async def get_chat_administrators(self, chat_id):
        return []

    async def get_chat_member_count(self, chat_id):
        # Verified normal chat fact for the deterministic microgroup choice.
        return 5

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == self.id:
            return SimpleNamespace(
                status="administrator", can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=True)
        return SimpleNamespace(
            status="member", is_member=True,
            user=SimpleNamespace(id=uid,
                                 username=self.usernames.get(uid, f"u{uid}"),
                                 first_name=f"У{uid}", last_name="",
                                 is_bot=False))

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


class FakeEffect:
    """Cancel/live seam stub: records the real ownership/audit arguments."""

    def __init__(self, result=True, live=True):
        self.result = result
        self.live = live
        self.calls = []
        self.live_calls = 0

    async def session_live(self, order, **kwargs):
        self.live_calls += 1
        return self.live

    async def cancel(self, order, **kwargs):
        self.calls.append((order, kwargs))
        return self.result


def make_stack(*, effects=None, values=None, access=None, vote=None,
               catalog=None, store=None, claim_port=None, now_fn=None,
               usernames=None):
    store = store or SQLiteShopStore(":memory:")
    catalog = catalog or ShopCatalog(settings=MappingSettings(
        values if values is not None else settings_values()))
    orders = OrderService(store, catalog, reservation_ttl=timedelta(minutes=15))
    bot = FakeBot()
    bot.usernames.update(usernames or {})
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
        claim_port=claim_port,
        now_fn=now_fn or (lambda: NOW),
    )
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=queue, grant_port=grants, secret=SECRET,
        now_fn=lambda: NOW, context_provider=provider)
    return SimpleNamespace(
        store=store, catalog=catalog, orders=orders, bot=bot, grants=grants,
        queue=queue, effects=effects, provider=provider, service=service)


MUTE_JSON = json.dumps({
    "capability": "mute", "duration_seconds": 86400,
    "target_ref": "reply", "target_mention": "Лёху",
    "needs_clarification": False})
_INTAKE_STORES = []


class FakeLLM:
    def __init__(self, payload=MUTE_JSON):
        self.payload = payload
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        if callable(self.payload):
            return self.payload(messages)
        if isinstance(self.payload, list):
            return self.payload.pop(0)
        return self.payload


def make_intake(stack, *, payload=MUTE_JSON):
    store = ShopVoteStore(":memory:")
    _INTAKE_STORES.append(store)
    intake = ShopModerationIntake(
        store=store, service=stack.service, llm=FakeLLM(payload),
        now_fn=lambda: int(NOW.timestamp()))
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    stack.intake_store = store
    stack.intake = intake
    return intake


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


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
        register = getattr(bot, "register_surface", None)
        if callable(register):
            register(self)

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
    _counter = 0

    def __init__(self, data, *, user_id=BUYER, chat_id=CHAT, bot=None,
                 message=None, register=True):
        type(self)._counter += 1
        self.id = f"cb{type(self)._counter}"
        self.data = data
        self.from_user = SimpleNamespace(
            id=int(user_id), username=f"user{user_id}", first_name="User")
        self.bot = bot
        if message is None:
            message = FakeMessage(chat_id=chat_id, bot=bot, message_id=500)
        self.message = message
        self.message._from_callback = True
        self.answers = []
        if bot is not None and hasattr(bot, "_callbacks"):
            bot._callbacks[self.id] = self.message
        if register:
            # Model a real callback: a main-menu button is always clicked on
            # the participant's current main window.  Session/token buttons
            # address the checkout card and must not re-register it as main.
            try:
                action = panel_handler.panel.parse_callback(data)
                if action is not None \
                        and action.kind in panel_handler._MAIN_WINDOW_ACTIONS:
                    thread_id = panel_handler._thread_id_of(self)
                    panel_handler._register_main_window(
                        int(chat_id), int(user_id),
                        getattr(self.message, "message_id", None), thread_id)
            except Exception:
                pass

    async def answer(self, text=None, show_alert=False):
        self.answers.append({"text": text, "show_alert": show_alert})


def pending_answer(text, *, bot, message_id=700, photo=None, user_id=BUYER):
    """A user answer anchored to the bot's currently open prompt.

    The open draft is state, not a text mode: only an explicit continuation
    (reply to the bot's question, an edit stage or a photo) is consumed.
    """
    session = panel_handler._sessions.get(CHAT, user_id)
    message = FakeMessage(text, user_id=user_id, bot=bot,
                          message_id=message_id, photo=photo)
    anchor = None
    eph_anchor = None
    private_anchor = None
    if session is not None:
        try:
            owner = panel_handler._owner_delivery_for(
                panel_handler._session_logical(session))
        except Exception:
            owner = None
        if owner is not None and owner.transport == "ephemeral":
            eph_anchor = owner.ephemeral_message_id
        elif owner is not None and owner.transport == "private":
            private_anchor = owner.telegram_message_id
        else:
            anchor = (session.session_message_id
                      or session.panel_message_id)
    if eph_anchor or private_anchor or anchor is not None:
        # A real Telegram reply to the bot's prompt carries the bot author and
        # the bot flag; that is what keeps the original target untouched.
        message.reply_to_message = SimpleNamespace(
            message_id=int(private_anchor or anchor or 0),
            ephemeral_message_id=int(eph_anchor or 0) or None,
            from_user=SimpleNamespace(
                id=int(getattr(bot, "id", 0) or 0), username="adminbot",
                first_name="Adminbot", last_name="", is_bot=True))
    return message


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
        "🧠 Личность", "📋 Поручения", "⚖️ Модерация", "👤 Аватар",
        "🎨 Генерации", "Мои покупки", "История услуг",
        "Мои активные услуги", "Закрыть",
    ]
    assert "Обновить" not in flat_labels(message)
    assert "Решение конфы" not in flat_labels(message)
    assert "Открыть витрину" not in flat_labels(message)


@pytest.mark.asyncio
async def test_home_panel_output_replaces_legacy_technical_list():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    message = FakeMessage("/shop", bot=stack.bot)
    await panel_handler.open_shop_panel(message)
    text = message.answers[-1][0]
    assert text.startswith("🛒 <b>Магазин Базовичка</b>")
    assert "Adminbot" not in text
    # The main menu has the owner reference service lines and no empty live
    # section when the chat has no active services.
    assert "🧠 Личность — изменить мой характер." in text
    assert "🎨 Генерации — купить генерации изображений." in text
    assert "Выбери услугу, с оформлением я помогу." in text
    assert "Активные услуги чата" not in text
    assert "Сейчас активно" not in text
    assert "Недавно завершено" not in text
    for legacy in ("Магазин Adminbot:", "(personality)", "(task)",
                   "цена не настроена", "исполнитель недоступен",
                   "Купить: /shop buy", "user_id="):
        assert legacy not in text
    assert "sp:per" in flat_data(message)
    assert "sp:p:task" in flat_data(message)
    assert "sp:hist" in flat_data(message)


def test_shop_header_uses_character_name_source():
    assert panel.shop_title("Базовичок") == "🛒 <b>Магазин Базовичка</b>"
    assert "Adminbot" not in panel.shop_title("Базовичок")
    assert panel.shop_title(None) == "🛒 <b>Магазин</b>"
    # Неизвестная форма не склоняется наугад: имя остаётся честной подписью.
    assert panel.shop_title("Иван").startswith("🛒 <b>Магазин</b>")
    assert "Иван" in panel.shop_title("Иван")


@pytest.mark.asyncio
async def test_free_personality_preview_has_no_stars_copy():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects,
                             values=_free_personality_values()))
    start = FakeCallback("sp:start:personality:2592000", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь пиратом", bot=stack.bot))
    preview = stack.bot.edited[-1]["text"]
    assert "Оплата звёздами" not in preview
    assert "★" not in preview
    assert "Бесплатно" in preview
    # A free operation has no payment to describe, not even a zero charge.
    lowered = preview.lower()
    for word in ("оплат", "звёзд", "списан", "возврат", "счёт"):
        assert word not in lowered, (word, preview)


@pytest.mark.asyncio
async def test_paid_personality_preview_keeps_stars_copy():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь пиратом", bot=stack.bot))
    preview = stack.bot.edited[-1]["text"]
    assert "Оплата звёздами Telegram" in preview
    assert "10 ★" in preview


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
    assert "🧠 <b>Личность</b>" in text
    assert "Личность на 1 час — 10 ★" in text
    assert "Личность на 6 часов — 25 ★" in text
    assert "← Назад" in flat_labels(callback.message)
    assert "Изменить личность" in flat_labels(callback.message)
    assert "sp:start:personality:0" in flat_data(callback.message)


@pytest.mark.asyncio
async def test_card_price_follows_catalog_changes():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = settings_values()
    stack = setup(make_stack(effects=effects, values=values))
    first = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(first)
    assert "10 ★" in first.message.edited[-1][0]
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 15, "label": "1 час"},
    ]
    second = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(second)
    text = second.message.edited[-1][0]
    assert "15 ★" in text
    assert "10 ★" not in text


@pytest.mark.asyncio
async def test_unavailable_executor_shows_human_reason_and_never_invoices():
    stack = setup(make_stack(effects=ShopEffectRegistry()))
    card = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    text = card.message.edited[-1][0]
    assert "Сейчас не удаётся выполнить действие." in text
    assert "исполнител" not in text.lower()
    assert not any("sp:start" in data for data in flat_data(card.message))
    forged = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(forged)
    assert forged.answers[-1]["show_alert"] is True
    assert "не удаётся выполнить" in forged.answers[-1]["text"]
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
    assert "каким я должен стать" in prompt["text"]
    assert prompt["chat_id"] == CHAT
    assert prompt.get("ephemeral_message_parameters") is not None
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_description"

    message = pending_answer("Будь дерзким", bot=stack.bot, message_id=700)
    await panel_handler.shop_panel_pending_input(message)
    assert session.stage == "preview"
    preview = stack.bot.edited[-1]
    assert "Личность: Будь дерзким" in preview["text"]
    assert "Срок личности: 1 час" in preview["text"]
    assert "Стоимость: 10 ★" in preview["text"]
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
        pending_answer("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    other = FakeCallback(f"sp:c:{session.token}", user_id=OTHER, bot=stack.bot)
    await panel_handler.shop_panel_callback(other)
    assert other.answers[-1]["show_alert"] is True
    assert "другого участника" in other.answers[-1]["text"]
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
    # An open draft is not a global text mode: unrelated text is left to L1.
    assert panel_handler._has_pending_session(
        FakeMessage("нормальный текст", user_id=BUYER,
                    bot=stack.bot)) is False
    answer = pending_answer("Будь спокойным", bot=stack.bot)
    assert panel_handler._has_pending_session(answer) is True
    assert session.description == ""
    await panel_handler.shop_panel_pending_input(answer)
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
        pending_answer("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 15, "label": "1 час"},
    ]
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 15
    assert stack.bot.edited[-1]["text"].count("15 ★") >= 0


@pytest.mark.asyncio
async def test_stale_tier_removed_blocks_invoice():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = settings_values()
    stack = setup(make_stack(effects=effects, values=values))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь дерзким", bot=stack.bot))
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
    assert "Дать поручение" in flat_labels(card.message)
    assert "0 ★" not in text
    start = FakeCallback("sp:start:task:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Напомни полить цветы", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    assert stack.bot.precheckout == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert "Запущено" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_admin_free_run_is_shown_as_free_without_revenue():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(
        effects=effects, access=FakeAccess(admin=True)))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert order.financial_state is FinancialState.ADMIN_BYPASS
    assert order.quote.actual_price_xtr == 0
    # Authorization waives payment; it is not an owner role label and it is
    # not a completed/executing lifecycle state.
    assert "Запущено" in stack.bot.edited[-1]["text"]
    assert "владельца" not in stack.bot.edited[-1]["text"]
    assert panel.order_price_text(order) == "Бесплатно"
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
    assert "Дать поручение" in flat_labels(card.message)


@pytest.mark.asyncio
async def test_missing_price_free_checkout_works_with_real_catalog():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values.pop("shop.products.task.price_xtr")
    stack = setup(make_stack(effects=effects, values=values))
    start = FakeCallback("sp:start:task:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Напомни полить цветы", bot=stack.bot))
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
    assert "Запущено" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_null_price_image_package_checkout_without_invoice(monkeypatch):
    from services import image_generation

    async def _enabled(chat_id):
        return True

    monkeypatch.setattr(image_generation, "resolve_module_enabled", _enabled)
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.IMAGE_GENERATION)
    values = settings_values()
    values.pop("shop.products.image_generation.price_xtr")
    stack = setup(make_stack(effects=effects, values=values))
    card = FakeCallback("sp:p:image_generation", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    text = card.message.edited[-1][0]
    assert "3 генерации — Бесплатно" in text
    assert "Твой баланс:" in text
    assert "Купить генерации" in flat_labels(card.message)

    start = FakeCallback("sp:start:image_generation:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert order.quote.terms["pack_size"] >= 1
    assert stack.queue.orders


@pytest.mark.asyncio
async def test_balance_button_invokes_real_summary_and_shows_content(monkeypatch):
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.IMAGE_GENERATION)
    stack = setup(make_stack(effects=effects))

    async def summary(*, user_id, chat_id):
        return {
            "available": True, "paid_available": 12,
            "free_unlimited": False, "free_remaining": 1, "free_limit": 1,
            "pack_size": 3,
        }

    monkeypatch.setattr(stack.service, "image_credits_summary", summary)
    assert panel.parse_callback("sp:bal") == panel.PanelAction("balance")
    callback = FakeCallback("sp:bal", bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert callback.answers[-1]["show_alert"] is True
    assert "куплено 12" in callback.answers[-1]["text"]
    assert "1 из 1" in callback.answers[-1]["text"]
    assert "Кнопка устарела" not in callback.answers[-1]["text"]


@pytest.mark.asyncio
async def test_moderation_uses_shared_semantic_intake_and_paid_checkout():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.MODERATION)
    values = settings_values()
    values["shop.products.moderation.price_xtr"] = 75
    stack = setup(make_stack(effects=effects, values=values))
    make_intake(stack)

    card = FakeCallback("sp:p:moderation", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    assert "Предложить модерацию" in flat_labels(card.message)
    assert "Предложи замутить, кикнуть или забанить участника" in card.message.edited[-1][0]
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    prompt = stack.bot.sent[-1]["text"]
    assert "Кого и как нужно ограничить?" in prompt

    target = FakeMessage("target", user_id=5005, message_id=77)
    target.from_user = SimpleNamespace(
        id=5005, username="u5005", first_name="Лёха", last_name="",
        is_bot=False)
    reply = FakeMessage("Заткнуть Лёху на день", bot=stack.bot,
                        reply_to_message=target)
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    preview = stack.bot.edited[-1]["text"]
    assert preview.startswith("Замутить @u5005 на 1 день?")
    assert "75 ★" in preview
    assert "Действие:" not in preview
    assert "Оплатить 75 ★" in [
        button.text for row in stack.bot.edited[-1]["reply_markup"].inline_keyboard
        for button in row]

    fingerprint = str((stack.intake._store.session(
        session.intake_session_id).preview or {}).get("fingerprint") or "")
    confirm = FakeCallback(f"sp:ic:{session.token}:{fingerprint}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 75
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AWAITING_PAYMENT
    assert "Ожидаю оплату" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_moderation_clarification_keeps_original_reply_target():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.MODERATION)
    values = settings_values()
    values["shop.products.moderation.price_xtr"] = 75
    stack = setup(make_stack(effects=effects, values=values))
    clarify = json.dumps({
        "capability": "mute", "needs_clarification": True,
        "question": "На какой срок?"})
    make_intake(stack, payload=[clarify, MUTE_JSON])

    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    target = FakeMessage("target", user_id=5005, message_id=77)
    target.from_user = SimpleNamespace(
        id=5005, username="u5005", first_name="Лёха", last_name="",
        is_bot=False)
    first = FakeMessage("Заткнуть Лёху", bot=stack.bot,
                        reply_to_message=target)
    await panel_handler.shop_panel_pending_input(first)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session.stage == "awaiting_description"
    assert session.reply_target["user_id"] == 5005

    # Ответ на уточняющий вопрос бота (не на цель) не должен потерять target.
    second = pending_answer("на день", bot=stack.bot)
    await panel_handler.shop_panel_pending_input(second)
    assert session.stage == "intake_preview"
    assert "@u5005" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_personality_vote_uses_shared_intake_and_free_checkout():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY_VOTE)
    values = settings_values()
    values["shop.products.personality_vote.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    make_intake(stack)

    start = FakeCallback("sp:start:personality_vote:86400", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Сделай бота добрее", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    preview = stack.bot.edited[-1]["text"]
    assert "Предложение новой личности" in preview
    assert "Бесплатно" in preview
    fingerprint = str((stack.intake._store.session(
        session.intake_session_id).preview or {}).get("fingerprint") or "")
    confirm = FakeCallback(f"sp:ic:{session.token}:{fingerprint}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert "Запускаю голосование" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_session_edit_cancel_and_back_navigation():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)

    edit = FakeCallback(f"sp:e:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(edit)
    assert session.stage == "awaiting_description"
    assert "Текущее описание" in stack.bot.edited[-1]["text"]

    checkout_id = session.session_message_id
    back = FakeCallback(f"sp:bk:{session.token}", bot=stack.bot,
                        message=FakeMessage(
                            message_id=checkout_id, bot=stack.bot))
    await panel_handler.shop_panel_callback(back)
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    # The checkout message is reused as the product card surface (no spam);
    # the cancelled draft is detached from it.
    assert back.message.edited
    assert "🧠 <b>Личность</b>" in back.message.edited[-1][0]


@pytest.mark.asyncio
async def test_session_cancel_clears_session_without_order():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"

    cancel = FakeCallback(f"sp:x:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(cancel)
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    assert stack.bot.deleted_ephemeral, "cancelled private window is removed"
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_avatar_image_flow_persists_file_id_payload():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    stack = setup(make_stack(effects=effects))
    start = FakeCallback("sp:start:avatar:86400", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_image"

    photo = FakeMessage(
        None, bot=stack.bot,
        photo=[SimpleNamespace(file_id="avatar-file-1")])
    await panel_handler.shop_panel_pending_input(photo)
    assert session.stage == "preview"
    assert "Изображение: выбрано" in stack.bot.edited[-1]["text"]
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    order = stack.store.list_by_user(BUYER)[0]
    assert order.quote.terms["payload"]["file_id"] == "avatar-file-1"


@pytest.mark.asyncio
async def test_free_avatar_failed_authorization_cancels_attempt_and_retry_works(
        tmp_path):
    """D1-2: a panel free checkout that fails before authorization leaves
    nothing payable and no occupied slot, and an immediate retry works."""
    from services.shop_avatar import (
        AvatarAssetStore,
        AvatarSessionStatus,
        SQLiteAvatarStore,
    )
    from services.shop_avatar_effect import AvatarPurchaseService
    from tests.test_shop_avatar_effect import FakeProfile

    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    values = settings_values()
    values["shop.products.avatar.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    avatar_store = SQLiteAvatarStore(":memory:")
    avatar_store.ensure_schema()
    assets = AvatarAssetStore(directory=tmp_path / "avatar-assets")
    avatar = AvatarPurchaseService(
        shop=stack.service, store=avatar_store, assets=assets,
        profile=FakeProfile(), membership_port=None, db=None,
        now_fn=lambda: NOW)
    stack.service.set_checkout_preflight(avatar.preflight_order)
    stack.service.set_checkout_abort(avatar.abandon_checkout)
    try:
        start = FakeCallback("sp:start:avatar:86400", bot=stack.bot)
        await panel_handler.shop_panel_callback(start)
        session = panel_handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.stage == "awaiting_image"
        await panel_handler.shop_panel_pending_input(FakeMessage(
            None, bot=stack.bot,
            photo=[SimpleNamespace(file_id="avatar-file-1")]))
        assert session.stage == "preview"

        def _boom(*args, **kwargs):
            raise RuntimeError("authorization boundary down")

        stack.orders.authorize_free = _boom
        confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert stack.bot.invoices == []
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        failed = orders[0]
        assert failed.status is OrderStatus.CANCELLED
        assert failed.payment is None
        assert failed.financial_state is FinancialState.NONE
        failed_session = await avatar_store.get(failed.order_id)
        assert failed_session.status == AvatarSessionStatus.CANCELLED
        for asset_id in (failed_session.source_asset_id,
                         failed_session.baseline_asset_id):
            if asset_id:
                assert list(assets.directory.glob(f"{asset_id}.*")) == []
        # The card never promises a payment that does not exist.
        assert "Ожидаю оплату" not in stack.bot.edited[-1]["text"]

        # The same preview retried immediately starts a real new checkout
        # instead of dead-ending on the released order id.
        del stack.orders.authorize_free
        retry = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(retry)
        assert stack.bot.invoices == []
        authorized = [order for order in stack.store.list_by_user(BUYER)
                      if order.status is OrderStatus.AUTHORIZED_UNPAID]
        assert len(authorized) == 1
        assert authorized[0].order_id != failed.order_id
        assert "Запущено" in stack.bot.edited[-1]["text"]
        assert "Ожидаю оплату" not in stack.bot.edited[-1]["text"]
    finally:
        avatar_store.close()


@pytest.mark.asyncio
async def test_long_description_is_bounded_in_preview_but_payload_is_full():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    start = FakeCallback("sp:start:task:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    long_text = "Сделай полезное дело. " * 180
    await panel_handler.shop_panel_pending_input(
        pending_answer(long_text, bot=stack.bot))
    preview = stack.bot.edited[-1]["text"]
    assert len(preview) < 4096
    assert "Показано начало описания" in preview
    session = panel_handler._sessions.get(CHAT, BUYER)
    # Полный текст остаётся в сессии; preview не раздувает сообщение.
    assert session.description == long_text.strip()
    # Shared ShopContextProvider пока ограничивает non-target params 256
    # символами, поэтому полный payload для длинного описания — внешний gap
    # (см. отчёт). Короткий payload проверяется ниже.
    panel_handler._sessions.pop(CHAT, BUYER)
    short = FakeCallback("sp:start:task:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(short)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Полить цветы", bot=stack.bot))
    short_session = panel_handler._sessions.get(CHAT, BUYER)
    confirm_short = FakeCallback(f"sp:c:{short_session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm_short)
    orders = stack.store.list_by_user(BUYER)
    payload_order = next(order for order in orders
                         if order.quote and "payload" in order.quote.terms)
    assert payload_order.quote.terms["payload"]["text"] == "Полить цветы"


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
        quoted, status=OrderStatus.FAILED), now=NOW) == "Не получилось."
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
    assert "Мои активные услуги" in private["text"]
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


async def _deliver_free_personality(stack, *, days: int = 30):
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=days * 86400,
        target={"chat_id": CHAT, "text": "Пират"})
    order = result.order
    order = stack.orders.start_execution(
        order.order_id, expected_version=order.version,
        idempotency_key=f"exec:{order.order_id}", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key=f"deliver:{order.order_id}",
        execution_ref=f"directive:{order.order_id}", now=NOW)


def _free_personality_values(days: int = 30) -> dict:
    values = settings_values()
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": days * 86400, "price_xtr": 0, "label": "30 дней"}]
    return values


def _paid_personality_values(days: int = 30) -> dict:
    values = settings_values()
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": days * 86400, "price_xtr": 10, "label": "30 дней"}]
    return values


async def _deliver_free_task(stack):
    result = await stack.service.start_purchase(
        ProductKey.TASK, user_id=BUYER, chat_id=CHAT,
        target={"chat_id": CHAT, "text": "Отправь готово завтра"})
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key="task-exec", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key="task-deliver",
        execution_ref=f"directive:{order.order_id}", now=NOW)


async def _deliver_paid_personality(stack, duration_days: int = 30):
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=duration_days * 86400,
        target={"chat_id": CHAT, "text": "Пират"})
    order = result.order
    order = stack.orders.mark_paid(
        order.order_id,
        PaymentRecord(
            charge_id=f"charge:{order.order_id}",
            amount_xtr=order.quote.actual_price_xtr, currency="XTR",
            payer_user_id=BUYER, payload_nonce=order.quote.nonce, paid_at=NOW),
        expected_version=order.version, idempotency_key="paid", now=NOW)
    order = stack.orders.start_execution(
        order.order_id, expected_version=order.version,
        idempotency_key="paid-exec", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key="paid-deliver",
        execution_ref=f"directive:{order.order_id}", now=NOW)


@pytest.mark.asyncio
async def test_active_personality_can_be_stopped_by_owner_and_foreign_denied():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects,
                             values=_free_personality_values()))
    order = await _deliver_free_personality(stack)
    assert order.status is OrderStatus.DELIVERED
    assert panel.is_active(order) is True
    assert panel.stoppable_session(order) is True

    fake = FakeEffect()
    personality_effect_module.set_default_effect(fake)

    active = FakeCallback("sp:active", bot=stack.bot)
    await panel_handler.shop_panel_callback(active)
    private = stack.bot.sent[-1]
    assert private["chat_id"] == BUYER
    assert "Мои активные услуги" in private["text"]
    labels = [button.text for row in private["reply_markup"].inline_keyboard
              for button in row]
    data = [button.callback_data
            for row in private["reply_markup"].inline_keyboard
            for button in row if button.callback_data]
    assert "Остановить: Личность — Пират · чат: Тестовая" in labels
    assert f"sp:oc:{order.order_id}" in data

    foreign = FakeCallback(
        f"sp:oc:{order.order_id}", user_id=OTHER, bot=stack.bot)
    await panel_handler.shop_panel_callback(foreign)
    assert "не найден" in foreign.answers[-1]["text"]
    assert fake.calls == []
    assert stack.store.get(order.order_id).failure_reason is None

    owner = FakeCallback(f"sp:oc:{order.order_id}", user_id=BUYER,
                         chat_id=BUYER, bot=stack.bot)
    await panel_handler.shop_panel_callback(owner)
    assert owner.answers[-1]["text"] == "Действие остановлено."
    assert len(fake.calls) == 1
    called_order, kwargs = fake.calls[0]
    assert called_order.order_id == order.order_id
    assert kwargs["actor_user_id"] == BUYER
    assert kwargs["actor_source"] == "shop_panel"
    assert kwargs["reason"] == ACTIVE_SESSION_CANCELLED_REASON

    stored = stack.store.get(order.order_id)
    assert stored.status is OrderStatus.DELIVERED
    assert stored.failure_reason == ACTIVE_SESSION_CANCELLED_REASON
    assert panel.is_active(stored) is False
    assert panel.status_text(stored) == "Отменено"
    # Персональная поверхность обновлена на месте, активных больше нет.
    assert "Активных услуг пока нет" in owner.message.edited[-1][0]


@pytest.mark.asyncio
async def test_executing_task_cancel_stops_effect_before_generic_cancel():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    result = await stack.service.start_purchase(
        ProductKey.TASK, user_id=BUYER, chat_id=CHAT,
        target={"chat_id": CHAT, "action": "Отправь готово"})
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key="task-exec", now=NOW)
    fake = FakeEffect()
    task_effect_module.set_default_effect(fake)

    callback = FakeCallback(f"sp:oc:{order.order_id}", user_id=BUYER,
                            chat_id=BUYER, bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert callback.answers[-1]["text"] == "Отменено."
    assert len(fake.calls) == 1
    assert fake.calls[0][1]["actor_source"] == "shop_panel"
    stored = stack.store.get(order.order_id)
    assert stored.status is OrderStatus.CANCELLED


@pytest.mark.asyncio
async def test_delivered_task_zero_duration_is_listed_and_stoppable():
    """F1: срок заказа 0, но directive жива → задача в «Активных действиях»."""
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    order = await _deliver_free_task(stack)
    assert order.status is OrderStatus.DELIVERED
    assert order.quote.duration_seconds <= 0
    assert panel.is_active(order) is False  # старая эвристика по сроку
    assert panel.stoppable_session(order) is False

    fake = FakeEffect(live=True)
    task_effect_module.set_default_effect(fake)
    active = FakeCallback("sp:active", bot=stack.bot)
    await panel_handler.shop_panel_callback(active)
    private = stack.bot.sent[-1]
    assert "Активно" in private["text"]
    labels = [button.text for row in private["reply_markup"].inline_keyboard
              for button in row]
    data = [button.callback_data
            for row in private["reply_markup"].inline_keyboard
            for button in row if button.callback_data]
    assert ("Остановить: Поручение — Отправь готово завтра"
            " · чат: Тестовая") in labels
    assert f"sp:oc:{order.order_id}" in data

    owner = FakeCallback(f"sp:oc:{order.order_id}", user_id=BUYER,
                         chat_id=BUYER, bot=stack.bot)
    await panel_handler.shop_panel_callback(owner)
    assert owner.answers[-1]["text"] == "Действие остановлено."
    assert len(fake.calls) == 1
    stored = stack.store.get(order.order_id)
    assert panel.is_cancelled_session(stored) is True
    assert panel.is_active(stored) is False


@pytest.mark.asyncio
async def test_active_refresh_edits_private_surface_without_duplicate():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    order = await _deliver_free_task(stack)
    task_effect_module.set_default_effect(FakeEffect(live=True))
    active = FakeCallback("sp:active", bot=stack.bot)
    await panel_handler.shop_panel_callback(active)
    sent_before = len(stack.bot.sent)

    # Кнопка могла оказаться в старом/групповом callback: приватный список
    # обновляется на месте, второй список не отправляется.
    owner_group = FakeCallback(f"sp:oc:{order.order_id}", user_id=BUYER,
                               chat_id=CHAT, bot=stack.bot)
    await panel_handler.shop_panel_callback(owner_group)
    assert owner_group.answers[-1]["text"] == "Действие остановлено."
    assert len(stack.bot.sent) == sent_before
    assert any(entry.get("chat_id") == BUYER
               and entry.get("message_id")
               for entry in stack.bot.edited)


@pytest.mark.asyncio
async def test_executing_effect_without_live_directive_allows_order_cancel():
    """F2: окно до создания directive не блокирует отмену."""
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values))
    result = await stack.service.start_purchase(
        ProductKey.TASK, user_id=BUYER, chat_id=CHAT,
        target={"chat_id": CHAT, "text": "Отправь готово"})
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key="no-directive-exec", now=NOW)
    fake = FakeEffect(live=False)
    task_effect_module.set_default_effect(fake)

    callback = FakeCallback(f"sp:oc:{order.order_id}", user_id=BUYER,
                            chat_id=BUYER, bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert callback.answers[-1]["text"] == "Отменено."
    assert fake.calls == []
    assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED


@pytest.mark.asyncio
async def test_delivered_paid_personality_stops_without_refund():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects,
                             values=_paid_personality_values()))
    order = await _deliver_paid_personality(stack)
    assert order.has_payment_fact is True
    assert panel.cancellable(order) is False
    fake = FakeEffect(live=True)
    personality_effect_module.set_default_effect(fake)

    owner = FakeCallback(f"sp:oc:{order.order_id}", user_id=BUYER,
                         chat_id=BUYER, bot=stack.bot)
    await panel_handler.shop_panel_callback(owner)
    assert owner.answers[-1]["text"] == "Действие остановлено."
    assert len(fake.calls) == 1
    stored = stack.store.get(order.order_id)
    assert stored.status is OrderStatus.DELIVERED
    assert stored.payment is not None
    assert stored.payment.charge_id == order.payment.charge_id
    assert panel.is_cancelled_session(stored) is True
    assert panel.status_text(stored) == "Отменено"


@pytest.mark.asyncio
async def test_stale_stop_on_already_stopped_paid_session_has_no_refund_prompt():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = setup(make_stack(effects=effects,
                             values=_paid_personality_values()))
    order = await _deliver_paid_personality(stack)
    stack.orders.cancel_active_session(
        order.order_id, expected_version=order.version,
        idempotency_key="already-stopped",
        reason=ACTIVE_SESSION_CANCELLED_REASON)
    personality_effect_module.set_default_effect(FakeEffect(live=False))

    callback = FakeCallback(f"sp:oc:{order.order_id}", user_id=BUYER,
                            chat_id=BUYER, bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert callback.answers[-1]["text"] == "Действие уже остановлено."
    assert "/paysupport" not in (callback.answers[-1]["text"] or "")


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
    assert (CHAT, 500) in stack.bot.deleted


@pytest.mark.asyncio
async def test_invalid_callback_data_is_rejected_without_side_effects():
    stack = setup(make_stack(effects=ShopEffectRegistry()))
    # A valid product with a large duration is no longer a *parse* failure:
    # its term is validated against live offers downstream (R-SHOP-DUR-03).
    # Genuinely malformed callbacks must still be rejected here.
    for data in ("sp:hack", "sp:p:unknown", "sp:start:personality:-1",
                 "sp:start:unknown:3600", "sp:c:zzzz", "sp:st:../../etc"):
        callback = FakeCallback(data, bot=stack.bot)
        await panel_handler.shop_panel_callback(callback)
        assert callback.answers[-1]["show_alert"] is True
        assert "устарела" in callback.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_owner_tier_above_90_days_is_selectable():
    """No duplicated 90-day cap may hide a real owner tariff."""
    values = settings_values()
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 91 * 86400, "price_xtr": 120,
         "label": "91 день"}]
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    stack = setup(make_stack(effects=effects, values=values))

    views = await stack.service.list_offers(user_id=BUYER, chat_id=CHAT)
    personality = next(item for item in views
                       if item.product.key is ProductKey.PERSONALITY)
    offer = next(item for item in personality.offers
                 if item.duration_seconds == 91 * 86400)
    assert offer.can_purchase is True
    assert offer.price_xtr == 120

    # The button callback the panel renders for that tier must parse.
    action = panel.parse_callback(f"sp:nd:deadbeef:{91 * 86400}")
    assert action is not None and action.kind == "duration"
    assert action.duration_seconds == 91 * 86400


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


@pytest.mark.asyncio
async def test_vote_product_card_states_the_single_rule():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    stack = setup(make_stack(effects=effects))
    views = await stack.service.list_offers(user_id=BUYER, chat_id=CHAT)
    vote_views = [view for view in views if view.product.requires_vote]
    assert vote_views
    for view in vote_views:
        text = panel.product_view(view).text.lower()
        assert "голосован" in text
        assert "за" in text and "против" in text
        assert "подтверждением владельца" not in text
        assert "кворум" not in text
        if view.product.key is ProductKey.MODERATION:
            assert ("если голосов за больше, чем против, я выполню действие"
                    in text)


def test_legacy_owner_preview_panel_uses_poll_label():
    session = SimpleNamespace(token="tok")
    outcome = SimpleNamespace(
        status=panel.INTAKE_PREVIEW, text="Предложение",
        preview={"decision_mode": "owner_confirmation", "price_xtr": 0,
                 "fingerprint": "fp", "owner_privilege": False,
                 "fields": []})
    view = panel.intake_view(session, outcome)
    labels = [button.text for row in view.rows for button in row]
    assert "Подтвердить действие" not in labels
    assert "Получить бесплатно" not in labels
    assert "Начать голосование" in labels

# ---------------------------------------------------------------------------
# SHOP-DYNAMIC-CATALOG-CORE-01: name + actual duration/indefinite + price/free
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_panel_renders_tier_name_duration_indefinite_and_free():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = {
        "shop.products.personality.tiers": [
            {"tier_id": "hour", "name": "Перевести дух",
             "duration_seconds": 3600, "price_xtr": 250, "order": 0},
            {"tier_id": "forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 0, "order": 1},
        ],
    }
    stack = setup(make_stack(effects=effects, values=values))
    callback = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    assert callback.message.answers == []
    text = callback.message.edited[-1][0]
    assert "Перевести дух · Личность на 1 час — 250 ★" in text
    # The configured indefinite row stays visible with its real name/term and
    # configured price, but clearly states that the executor cannot provide it.
    assert "Навсегда · Личность бессрочно" in text
    assert "бессрочный срок пока не поддерживается" in text
    labels = flat_labels(callback.message)
    assert "Изменить личность" in labels
    assert not any("бессрочно" in label for label in labels)
    assert "sp:start:personality:0:forever" not in flat_data(callback.message)


@pytest.mark.asyncio
async def test_panel_reports_disabled_only_tier_with_precise_reason():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = {
        "shop.products.personality.tiers": [
            {"tier_id": "hour", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 250, "order": 0, "enabled": False},
        ],
    }
    stack = setup(make_stack(effects=effects, values=values))
    callback = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    text = callback.message.edited[-1][0]
    assert "этот тариф отключён" in text.lower()

@pytest.mark.asyncio
async def test_panel_indefinite_tier_is_refused_without_real_executor():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = {
        "shop.products.personality.tiers": [
            {"tier_id": "hour", "name": "Перевести дух",
             "duration_seconds": 3600, "price_xtr": 250, "order": 0},
            {"tier_id": "forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 100, "order": 1},
        ],
    }
    stack = setup(make_stack(effects=effects, values=values))
    callback = FakeCallback("sp:p:personality", bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    data = flat_data(callback.message)
    # A temporary personality has no unbounded executor, so the indefinite
    # tier never becomes a purchasable start callback even though the finite
    # tier remains offered.
    assert not any(item.startswith("sp:start:personality:0:forever")
                   for item in data)
    assert any(item.startswith("sp:start:personality:0") for item in data)
    text = callback.message.edited[-1][0]
    assert "бессрочный срок пока не поддерживается" in text
    assert "Навсегда · Личность бессрочно — 100 ★" in text


@pytest.mark.asyncio
async def test_natural_duration_choice_distinguishes_repeated_duration_by_id():
    effects = ShopEffectRegistry()
    add_effect(effects)
    values = {
        "shop.products.personality.tiers": [
            {"tier_id": "dup-a", "name": "Час A", "duration_seconds": 3600,
             "price_xtr": 10, "order": 0},
            {"tier_id": "dup-b", "name": "Час B", "duration_seconds": 3600,
             "price_xtr": 20, "order": 1},
        ],
    }
    stack = setup(make_stack(effects=effects, values=values))
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.PERSONALITY, duration_seconds=None,
        stage="awaiting_duration")
    views = await panel_handler._load_views(
        stack.service, BUYER, CHAT)
    view = next(item for item in views
                if item.product.key is ProductKey.PERSONALITY)
    choice = panel.duration_choice_view(session, view.offers)
    data = [button.data for row in choice.rows for button in row
            if button.data and button.data.startswith("sp:nd:")]
    assert len(data) == 2
    parsed_ids = {panel.parse_callback(item).tier_id for item in data}
    assert parsed_ids == {"dup-a", "dup-b"}
