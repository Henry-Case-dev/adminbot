"""SHOP-ACCEPTANCE-01 — виртуальная сквозная приёмка всех товаров магазина.

Границы доказательства (Law 12):

* Telegram — существующий ``FakeTelegramSession`` за настоящим ``aiogram.Bot``.
  Настоящий ``Dispatcher`` получает реальные ``Update``/``Message``/
  ``CallbackQuery``; ``/shop`` и ``/shop@adminbot`` проходят штатные фильтры
  aiogram и реальные обработчики панели.
* Checkout, заказы, котировки, ledger, ``action_grants``, SQLite-хранилища,
  обработчик исполнения и (где применимо) реальные эффекты товаров — продуктовый
  код. Реальные Stars, Telegram Test Server и внешний генератор изображений не
  вызываются.
* Для изображений проверяется пакет кредитов: покупка без ``resume_prompt`` не
  вызывает провайдера; исполнение пакета — реальный ``build_image_generation_handler``,
  который начисляет durable-лот и не дергает внешний API.
* Семантический слой естественного языка и глубокие эффекты (применение/
  восстановление личности, аватара, многошаговое поручение, голосование и
  модерация) проверяются существующими наборами ``test_shop_*`` / law13; в
  evidence README они запускаются отдельно и цитируются по именам тестов. Здесь
  сводно проверяется пользовательская поверхность, коммерческая матрица,
  отмена/expiry, durability, изоляция и эквивалентность Web API.

Продуктовый код не изменялся: только тестовая инфраструктура
(``FakeTelegramSession`` получил запись ``EditMessageText`` и
``active_usernames`` для штатного ``/shop@bot``) и этот новые acceptance-тесты.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiogram import Dispatcher
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from handlers import shop as shop_handler
from handlers import shop_panel as panel_handler
from handlers import shop_votes as votes_handler
from services import image_credits
from services import shop_panel as panel
from services.shop_avatar import AvatarAssetStore, SQLiteAvatarStore
from services.shop_avatar_effect import build_avatar_effect_handler
from services.shop_catalog import (
    AuthorizationSource,
    OfferContext,
    PriceState,
    PricingMode,
    ProductKey,
    UnavailableReason,
    ViewerContext,
)
from services.shop_image_effect import build_image_generation_handler
from services.shop_orders import FinancialState, OrderStatus
from services.shop_personality_effect import PersonalityEffect
from services.shop_task_effect import TaskEffect
from services.stars_payments import LedgerKind
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    build_stack,
    restart,
)

from config.settings import settings

NOW = datetime.now(timezone.utc).replace(microsecond=0)
OWNER_ID = int(settings.ADMIN_USER_ID)

#: Независимая от продукта таблица цен: ожидания в тестах берутся отсюда,
#: а не из ответа проверяемого сервиса.
PRICES: dict[ProductKey, int] = {
    ProductKey.PERSONALITY: 40,
    ProductKey.TASK: 50,
    ProductKey.MODERATION: 200,
    ProductKey.PERSONALITY_VOTE: 150,
    ProductKey.AVATAR: 80,
    ProductKey.IMAGE_GENERATION: 20,
}
PACK_SIZE = 3
BUYER2 = 7002
BUYER3 = 7003


class RoleAccess:
    """Реальный access-port контракт с явными серверными ролями."""

    def __init__(self, roles: dict[int, dict] | None = None) -> None:
        self.roles = {int(k): dict(v) for k, v in (roles or {}).items()}

    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot, ViewerContext
        flags = dict(self.roles.get(int(user_id), {}))
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id),
                                                  **flags))


class MemoryOverrides:
    """Durable-enough персона-хранилище для эффекта личности в симуляции."""

    def __init__(self) -> None:
        self.docs: dict[int, dict] = {}

    async def get(self, chat_id: int):
        return self.docs.get(int(chat_id))

    async def apply(self, chat_id: int, document):
        self.docs[int(chat_id)] = dict(document)
        return True

    async def clear(self, chat_id: int, **_kwargs):
        self.docs.pop(int(chat_id), None)
        return True


class FakeProfile:
    """Граница профиля бота: без реальных setMyProfilePhoto вызовов."""

    async def current_photo(self, *, with_bytes=True):
        return None

    async def set_photo(self, content, mime):
        return True

    async def remove_photo(self):
        return True


def settings_values(prices: dict[ProductKey, int] | None = None, *,
                    enabled: bool = True) -> dict:
    values: dict[str, object] = {}
    for key in ProductKey:
        values[f"shop.products.{key.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{key.value}.enabled"] = enabled
        values[f"shop.products.{key.value}.price_xtr"] = int(
            (prices or PRICES)[key])
    values["shop.products.image_generation.pack_size"] = PACK_SIZE
    return values


def catalog_for(prices: dict[ProductKey, int] | None = None, *,
                values: dict | None = None, chat_id: int | None = DEFAULT_CHAT):
    return make_catalog(
        values if values is not None else settings_values(prices),
        chat_id=chat_id, migration_state="applied")


def register_real_effects(stack, tmp_path, overrides=None):
    """Регистрирует реальные обработчики всех товаров в стеке симуляции."""
    overrides = overrides or MemoryOverrides()
    stack.effects.register(
        ProductKey.PERSONALITY,
        PersonalityEffect(db=stack.db, overrides=overrides,
                          now_fn=lambda: stack.now))
    stack.effects.register(
        ProductKey.TASK, TaskEffect(db=stack.db, now_fn=lambda: stack.now).handler)
    stack.effects.register(
        ProductKey.IMAGE_GENERATION,
        build_image_generation_handler(bot=stack.bot, db=stack.db))
    previous_store = getattr(stack, "avatar_store", None)
    if previous_store is not None:
        previous_store.close()
    avatar_store = SQLiteAvatarStore(stack.path)
    avatar_store.ensure_schema()
    assets = AvatarAssetStore(directory=tmp_path / "avatar-assets")
    stack.effects.register(
        ProductKey.AVATAR,
        build_avatar_effect_handler(
            store=avatar_store, assets=assets, profile=FakeProfile(),
            db=stack.db, bot=stack.bot))
    # Owned by the stack so ``VoteSimStack.close``/``restart`` release the
    # SQLite handle instead of leaking one connection per test.
    stack.avatar_store = avatar_store
    stack.avatar_assets = assets
    return overrides


async def make_stack(tmp_path, *, prices=None, values=None, access=None):
    base = tmp_path
    base.mkdir(parents=True, exist_ok=True)
    stack = await build_stack(
        base, price=0, member_count=12,
        members={uid: "member" for uid in (
            DEFAULT_BUYER, BUYER2, BUYER3, DEFAULT_TARGET, 8101, 8102,
            8103, 8104, 8105, 8106)},
        catalog=catalog_for(prices, values=values), access_port=access,
        now=NOW)
    register_real_effects(stack, tmp_path)
    return stack


def _message(text: str, user_id: int, message_id: int,
             *, reply_to: Message | None = None) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=DEFAULT_CHAT, type="supergroup"),
        from_user=User(id=int(user_id), is_bot=False, first_name=f"U{user_id}"),
        text=text, reply_to_message=reply_to)


def _callback(data: str, user_id: int, message_id: int) -> CallbackQuery:
    return CallbackQuery(
        id=f"cb-{user_id}-{message_id}-{data}"[:60],
        from_user=User(id=int(user_id), is_bot=False, first_name="U"),
        chat_instance="shop-acceptance",
        data=data,
        message=Message(
            message_id=int(message_id), date=NOW,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup"),
            from_user=User(id=int(user_id), is_bot=False,
                           first_name="U"),
            text="panel"))


def _markup(entry: dict | None):
    return getattr(entry.get("reply_markup") if entry else None,
                   "inline_keyboard", []) or []


def _buttons(entry: dict | None) -> list:
    return [button for row in _markup(entry) for button in row]


def _data(entry: dict | None) -> list[str]:
    return [str(getattr(button, "callback_data", "") or "")
            for button in _buttons(entry)]


def _panel_dispatcher() -> Dispatcher:
    # Router is a module singleton; tests that use Dispatcher re-parent it.
    panel_handler.shop_panel_router._parent_router = None
    dispatcher = Dispatcher()
    dispatcher.include_router(panel_handler.shop_panel_router)
    return dispatcher


async def _send_command(dispatcher, stack, text: str, user_id: int,
                        message_id: int) -> None:
    await dispatcher.feed_update(
        stack.bot, Update(update_id=message_id,
                          message=_message(text, user_id, message_id)))


async def _click(dispatcher, stack, data: str, user_id: int,
                 message_id: int) -> None:
    eph = next((item for item in reversed(stack.session.ephemeral_messages)
                if int(item.get("ephemeral_message_id") or 0)
                == int(message_id)
                and int(item.get("receiver_user_id") or 0) == int(user_id)),
               None)
    if eph is not None:
        callback = CallbackQuery(
            id=f"cb-{user_id}-{message_id}-{data}"[:60],
            from_user=User(id=int(user_id), is_bot=False, first_name="U"),
            chat_instance="shop-acceptance", data=data,
            message=Message(
                message_id=0, ephemeral_message_id=int(message_id), date=NOW,
                chat=Chat(id=DEFAULT_CHAT, type="supergroup"),
                from_user=User(id=int(user_id), is_bot=False, first_name="U"),
                text="panel"))
    else:
        callback = _callback(data, user_id, message_id)
    await dispatcher.feed_update(
        stack.bot,
        Update(update_id=message_id + 50_000, callback_query=callback))


def _ephemeral_for(stack, user_id: int = DEFAULT_BUYER) -> list[dict]:
    return [item for item in stack.session.ephemeral_messages
            if int(item.get("receiver_user_id") or 0) == int(user_id)]


def _last_sent(stack, user_id: int = DEFAULT_BUYER) -> dict:
    candidates = []
    for item in _ephemeral_for(stack, user_id):
        copy = dict(item)
        copy["message_id"] = int(copy.get("ephemeral_message_id") or 0)
        candidates.append(copy)
    for item in stack.session.messages:
        if int(item.get("chat_id") or 0) in (int(DEFAULT_CHAT), int(user_id)):
            candidates.append(dict(item))
    if candidates:
        return max(candidates, key=lambda item: int(item.get("seq") or 0))
    assert stack.session.messages, "panel sent no message"
    return stack.session.messages[-1]


def _last_edit(stack, user_id: int = DEFAULT_BUYER) -> dict:
    candidates = []
    for item in stack.session.edited_messages:
        if int(item.get("ephemeral_message_id") or 0):
            if int(item.get("receiver_user_id") or 0) != int(user_id):
                continue
            copy = dict(item)
            copy["message_id"] = int(copy.get("ephemeral_message_id") or 0)
            candidates.append(copy)
        else:
            candidates.append(dict(item))
    if candidates:
        return max(candidates, key=lambda item: int(item.get("seq") or 0))
    assert stack.session.edited_messages, "panel edited no message"
    return stack.session.edited_messages[-1]


@pytest.fixture(autouse=True)
def _isolate_shop_surfaces():
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_handler.setup_shop(None)
    votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_handler.setup_shop(None)
    votes_handler.setup_shop_votes(intake=None, lifecycle=None)


# ───────────────────────────────────────────────────────────────────────
# 1. /shop и /shop@bot_username через настоящий Dispatcher
# ───────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_shop_and_addressed_command_open_one_panel_via_dispatcher(tmp_path):
    stack = await make_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 1)
        sent = _last_sent(stack)
        text = sent["text"]
        assert "Магазин" in text
        assert "Выбери услугу, с оформлением я помогу." in text
        data = _data(sent)
        # One «Личность» section (two ways), plus each other product.
        assert "sp:per" in data
        assert "sp:p:task" in data
        assert "sp:p:moderation" in data
        assert "sp:p:avatar" in data
        assert "sp:p:image_generation" in data
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []
        assert stack.session.invoices == []
        assert stack.session.polls == {}

        # Addressed form is the same bare command and edits the same window.
        await _send_command(dispatcher, stack, "/shop@adminbot", DEFAULT_BUYER, 2)
        edit = _last_edit(stack)
        assert edit["message_id"] == sent["message_id"]
        assert edit["chat_id"] == DEFAULT_CHAT
        assert "Магазин" in edit["text"]
        assert len(_ephemeral_for(stack, DEFAULT_BUYER)) == 1
        assert stack.session.messages == []

        # A foreign bot mention is not this bot's command: no panel/no charge.
        before_sent = len(stack.session.ephemeral_messages)
        before_edits = len(stack.session.edited_messages)
        await _send_command(dispatcher, stack, "/shop@otherbot", DEFAULT_BUYER, 3)
        assert len(stack.session.ephemeral_messages) == before_sent
        assert len(stack.session.edited_messages) == before_edits
        assert stack.session.invoices == []

        # A different participant opening the addressed form gets an own window.
        await _send_command(dispatcher, stack, "/shop@adminbot", BUYER2, 4)
        assert len(_ephemeral_for(stack, BUYER2)) == 1
        own = _last_sent(stack, BUYER2)
        assert own["message_id"] != sent["message_id"]
        assert "Магазин" in own["text"]
        assert stack.orders.store.list_by_user(BUYER2) == []
    finally:
        await stack.close()


# ───────────────────────────────────────────────────────────────────────
# 2. Все пять товаров: карточка, серверная цена, кнопки, без заказа
# ───────────────────────────────────────────────────────────────────────
PRODUCT_CARDS = [
    (ProductKey.PERSONALITY, "Личность", "sp:p:personality"),
    (ProductKey.TASK, "Поручения", "sp:p:task"),
    (ProductKey.MODERATION, "Модерация", "sp:p:moderation"),
    (ProductKey.PERSONALITY_VOTE, "Личность через голосование",
     "sp:p:personality_vote"),
    (ProductKey.AVATAR, "Аватар", "sp:p:avatar"),
    (ProductKey.IMAGE_GENERATION, "Генерации",
     "sp:p:image_generation"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("product,title,card_data", PRODUCT_CARDS)
async def test_each_product_card_shows_server_price_and_buttons(
        tmp_path, product, title, card_data):
    stack = await make_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 1)
        window_id = _last_sent(stack)["message_id"]
        await _click(dispatcher, stack, card_data, DEFAULT_BUYER, window_id)
        card = _last_edit(stack)
        assert title in card["text"]
        assert f"{PRICES[product]} ★" in card["text"]
        assert "Услуга временно недоступна" not in card["text"]
        start = [item for item in _data(card)
                 if item.startswith(f"sp:start:{product.value}:")]
        assert start, (product, _data(card))
        assert not stack.orders.store.list_by_user(DEFAULT_BUYER)
        assert stack.session.invoices == []
        assert stack.session.polls == {}

        if product is ProductKey.MODERATION:
            assert "голосование" in card["text"].lower()
            assert "за" in card["text"].lower() and "против" in card["text"].lower()
        if product is ProductKey.PERSONALITY_VOTE:
            assert "голос" in card["text"].lower()
        if product is ProductKey.AVATAR:
            assert "Измени мою аватарку" in card["text"]
        if product is ProductKey.IMAGE_GENERATION:
            assert "Твой баланс:" in card["text"]
            assert "Тарифы:" in card["text"]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_personality_section_offers_both_real_ways(tmp_path):
    stack = await make_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 1)
        window_id = _last_sent(stack)["message_id"]
        await _click(dispatcher, stack, "sp:per", DEFAULT_BUYER, window_id)
        view = _last_edit(stack)
        labels = [button.text for button in _buttons(view)]
        assert "Изменить личность" in labels
        data = _data(view)
        assert any(item.startswith("sp:start:personality:") for item in data)
        assert any(item.startswith("sp:start:personality_vote:") for item in data)
        assert stack.session.invoices == []
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []
    finally:
        await stack.close()


# ───────────────────────────────────────────────────────────────────────
# 3. Кнопка оформления каждого товара: сбор параметра, без счёта
# ───────────────────────────────────────────────────────────────────────
START_EXPECTATIONS = {
    ProductKey.PERSONALITY: ("awaiting_description", "каким я должен стать"),
    ProductKey.TASK: ("awaiting_description", "Расскажи, что мне нужно сделать"),
    ProductKey.MODERATION: ("awaiting_description", "Кого и как нужно ограничить"),
    ProductKey.PERSONALITY_VOTE: ("awaiting_description", "Опиши, какую личность предложить голосованию"),
    ProductKey.AVATAR: ("awaiting_image", "Пришли картинку"),
    ProductKey.IMAGE_GENERATION: ("preview", "3 генерации"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("product", list(ProductKey))
async def test_start_button_collects_the_required_parameter(tmp_path, product):
    stack = await make_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    user_id = 8101 + list(ProductKey).index(product)
    try:
        await _send_command(dispatcher, stack, "/shop", user_id, 1)
        window_id = _last_sent(stack, user_id)["message_id"]
        await _click(dispatcher, stack, f"sp:p:{product.value}", user_id,
                     window_id)
        card = _last_edit(stack, user_id)
        start_data = next(
            item for item in _data(card)
            if item.startswith(f"sp:start:{product.value}:"))
        await _click(dispatcher, stack, start_data, user_id, window_id)

        stage, phrase = START_EXPECTATIONS[product]
        session = panel_handler._sessions.get(DEFAULT_CHAT, user_id)
        assert session is not None and session.product_key is product
        assert session.stage == stage, (product, session.stage)
        sent = _last_sent(stack, user_id)
        assert phrase.lower() in sent["text"].lower(), sent["text"]
        assert stack.orders.store.list_by_user(user_id) == []
        assert stack.session.invoices == []
        assert stack.session.polls == {}
    finally:
        await stack.close()


# ───────────────────────────────────────────────────────────────────────
# 4. Коммерческая матрица всех товаров: цена/авторизация
# ───────────────────────────────────────────────────────────────────────
def _catalog_offer(catalog, product, *, viewer=None):
    """Каталожный offer с данными, которые обязательны для этого товара.

    Карточка/checkout передают typed target и срок; проверка цены не должна
    подменять эту обязательную часть «пустым» контекстом.
    """
    viewer = viewer or ViewerContext(user_id=DEFAULT_BUYER)
    target = None
    duration = None
    if product is ProductKey.MODERATION:
        target = {"capability": "kick", "needs_clarification": False,
                  "target_username": str(DEFAULT_TARGET)}
        duration = 3600
    elif product is ProductKey.PERSONALITY_VOTE:
        target = {"proposal": "новая личность"}
        duration = 3600
    elif product is ProductKey.PERSONALITY:
        duration = 3600
    elif product is ProductKey.AVATAR:
        duration = 3600
    context = OfferContext(chat_id=DEFAULT_CHAT, viewer=viewer, target=target)
    return catalog.evaluate(product, context, duration_seconds=duration)


@pytest.mark.parametrize("product", list(ProductKey))
def test_positive_price_is_paid_for_every_product(product):
    catalog = catalog_for()
    offer = _catalog_offer(catalog, product)
    assert offer.can_purchase is True
    assert offer.price_kind == "paid"
    assert offer.effective_price_xtr == PRICES[product]
    assert offer.authorization_options == (AuthorizationSource.STARS,)


@pytest.mark.parametrize("product", list(ProductKey))
def test_explicit_zero_is_free_for_every_product(product):
    catalog = catalog_for({key: (0 if key is product else PRICES[key])
                           for key in ProductKey})
    offer = _catalog_offer(catalog, product)
    assert offer.can_purchase is True
    assert offer.price_kind == "free"
    assert offer.effective_price_xtr == 0
    assert offer.authorization_options == (AuthorizationSource.ZERO_PRICE,)


@pytest.mark.parametrize("product", list(ProductKey))
def test_unset_price_regimes_are_explicit_not_implicit_zero(product):
    # Действующий контракт: товар без сохранённой цены и без платного режима
    # читается как legacy/default free (0), а не как «платно по умолчанию».
    values = {f"shop.products.{product.value}.enabled": True}
    legacy_catalog = catalog_for(values=values)
    legacy_effective = legacy_catalog.effective(product)
    assert legacy_effective.price_state is PriceState.CONFIGURED
    assert legacy_effective.price_xtr == 0
    if product is not ProductKey.MODERATION:
        legacy_free = _catalog_offer(legacy_catalog, product)
        assert legacy_free.price_kind == "free"
        assert legacy_free.effective_price_xtr == 0
    else:
        # Known enabled one-shot action without its own price is free (0)
        # by the owner 2026-12-24 rule (never uses the duration grid).
        kick = legacy_catalog.effective(ProductKey.MODERATION,
                                        action_key="kick")
        assert kick.price_state is PriceState.CONFIGURED
        assert kick.price_xtr == 0
        assert kick.pricing_mode is PricingMode.FREE

    # Явно выбранный платный режим без цены не создаёт сумму/блокировку:
    # известная включённая услуга без применимой цены стоит 0 Stars.
    values = settings_values()
    values.pop(f"shop.products.{product.value}.price_xtr")
    fixed_missing = _catalog_offer(catalog_for(values=values), product)
    assert fixed_missing.can_purchase is True
    assert fixed_missing.price_state is PriceState.CONFIGURED
    assert fixed_missing.effective_price_xtr == 0
    assert fixed_missing.price_kind == "free"
    assert fixed_missing.authorization_options == (
        AuthorizationSource.ZERO_PRICE,)

    # Явная некорректная цена — тоже недоступность, не 0.
    values = settings_values()
    values[f"shop.products.{product.value}.price_xtr"] = -5
    broken = _catalog_offer(catalog_for(values=values), product)
    assert broken.can_purchase is False
    assert broken.price_state is PriceState.INVALID
    assert UnavailableReason.INVALID_PRICE in broken.reasons


def test_missing_one_shot_action_price_defaults_free():
    """Известное включённое действие без применимой цены стоит 0 Stars."""
    values = {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 100}],
    }
    catalog = catalog_for(values=values)
    kick = catalog.effective(ProductKey.MODERATION, action_key="kick")
    assert kick.price_state is PriceState.CONFIGURED
    assert kick.price_xtr == 0
    assert kick.pricing_issue is None
    offer = catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(chat_id=DEFAULT_CHAT,
                     viewer=ViewerContext(user_id=DEFAULT_BUYER),
                     target={"capability": "kick",
                             "needs_clarification": False,
                             "target_username": str(DEFAULT_TARGET)}),
        duration_seconds=3600)
    assert offer.can_purchase is True
    assert offer.price_kind == "free"
    assert offer.price_xtr == 0
    assert offer.authorization_options == (
        AuthorizationSource.ZERO_PRICE,)


@pytest.mark.parametrize("product", list(ProductKey))
def test_owner_is_free_but_chat_admin_pays_every_product(product):
    owner = _catalog_offer(
        catalog_for(), product, viewer=ViewerContext(
            user_id=DEFAULT_BUYER, is_global_admin=True,
            global_admin_acl=True))
    assert owner.can_purchase is True
    # Публичная цена не переписывается, но к оплате 0: платит не владелец.
    assert owner.effective_price_xtr == PRICES[product]
    assert owner.price_xtr == 0
    assert owner.authorization_options == (AuthorizationSource.ADMIN_BYPASS,)

    chat_admin = _catalog_offer(
        catalog_for(), product, viewer=ViewerContext(
            user_id=DEFAULT_BUYER, is_chat_admin=True))
    assert chat_admin.price_kind == "paid"
    assert chat_admin.effective_price_xtr == PRICES[product]
    assert chat_admin.authorization_options == (AuthorizationSource.STARS,)


# ───────────────────────────────────────────────────────────────────────
# 5. Реальный checkout всех товаров: счёт, оплата, ledger, без эффекта
# ───────────────────────────────────────────────────────────────────────
PURCHASE_KWARGS = {
    ProductKey.PERSONALITY: {"duration_seconds": 3600,
                             "target": {"text": "будь строгим"}},
    ProductKey.TASK: {"duration_seconds": 0,
                      "target": {"text": "напомни"}},
    ProductKey.MODERATION: {
        "duration_seconds": 3600,
        "target": {"capability": "kick", "needs_clarification": False,
                   "target_username": str(DEFAULT_TARGET)}},
    ProductKey.PERSONALITY_VOTE: {"duration_seconds": 3600,
                                  "target": {"text": "новая личность"}},
    ProductKey.AVATAR: {"duration_seconds": 3600,
                        "target": {"file_id": "fid:avatar",
                                   "origin": "sent"}},
    ProductKey.IMAGE_GENERATION: {"duration_seconds": 0},
}


@pytest.mark.asyncio
@pytest.mark.parametrize("product", list(ProductKey))
async def test_paid_checkout_matrix_uses_server_price_and_single_ledger_fact(
        tmp_path, product):
    stack = await make_stack(tmp_path)
    buyer = DEFAULT_BUYER
    try:
        result = await stack.service.start_purchase(
            product, user_id=buyer, chat_id=DEFAULT_CHAT,
            now=stack.now, **PURCHASE_KWARGS[product])
        order = result.order
        assert order.status is OrderStatus.AWAITING_PAYMENT
        assert order.quote is not None
        assert order.quote.list_price_xtr == PRICES[product]
        assert order.quote.actual_price_xtr == PRICES[product]
        assert order.quote.authorization_source is AuthorizationSource.STARS
        assert result.invoice is not None
        assert int(result.invoice.amount_xtr) == PRICES[product]
        assert stack.shop_store.entries_for_order(order.order_id) == []
        assert stack.shop_store.balance_xtr() == 0
        assert stack.vote_store.list_for_order(order.order_id) == []
        assert stack.session.polls == {}
        assert stack.session.banned == []
        # The invoice is not a payment: no effect is authorized yet.
        assert order.execution_ref is None

        payment = await stack.service.handle_successful_payment(
            payer_user_id=buyer, chat_id=DEFAULT_CHAT, currency="XTR",
            total_amount=PRICES[product],
            invoice_payload=stack.session.invoices[0]["payload"],
            charge_id=f"charge:accept:{product.value}",
            paid_at=stack.now, now=stack.now)
        assert payment.durable is True
        assert payment.enqueued is True, (product, payment.reason)
        paid = stack.orders.store.get(order.order_id)
        assert paid.financial_state is FinancialState.STARS_PAID
        entries = stack.shop_store.entries_for_order(order.order_id)
        credits = [entry for entry in entries
                   if entry.kind is LedgerKind.PAYMENT_CREDIT]
        assert len(credits) == 1
        assert credits[0].amount_xtr == PRICES[product]
        assert stack.shop_store.balance_xtr() == PRICES[product]
        assert stack.session.polls == {}
        assert stack.session.banned == []
    finally:
        await stack.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("product", list(ProductKey))
async def test_free_owner_and_chat_admin_checkout_are_distinct_for_each_product(
        tmp_path, product):
    free_values = settings_values({key: 0 for key in ProductKey})
    free_stack = await make_stack(tmp_path / "free", values=free_values)
    try:
        result = await free_stack.service.start_purchase(
            product, user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            now=free_stack.now, **PURCHASE_KWARGS[product])
        assert result.invoice is None
        assert result.order.quote.authorization_source is \
            AuthorizationSource.ZERO_PRICE
        assert result.order.quote.actual_price_xtr == 0
        assert result.free_result is not None
        assert result.free_result.enqueued is True
        assert free_stack.shop_store.entries_for_order(
            result.order.order_id) == []
        assert free_stack.shop_store.balance_xtr() == 0
        assert free_stack.session.invoices == []
    finally:
        await free_stack.close()

    owner_stack = await make_stack(
        tmp_path / "owner",
        access=RoleAccess({OWNER_ID: {
            "is_global_admin": True, "global_admin_acl": True}}))
    try:
        result = await owner_stack.service.start_purchase(
            product, user_id=OWNER_ID, chat_id=DEFAULT_CHAT,
            now=owner_stack.now, **PURCHASE_KWARGS[product])
        assert result.invoice is None
        assert result.order.quote.authorization_source is \
            AuthorizationSource.ADMIN_BYPASS
        assert result.order.quote.list_price_xtr == PRICES[product]
        assert result.order.quote.actual_price_xtr == 0
        assert result.order.payment is None
        assert result.free_result is not None
        assert result.free_result.enqueued is True
        assert owner_stack.shop_store.balance_xtr() == 0
        assert owner_stack.session.invoices == []
    finally:
        await owner_stack.close()

    admin_stack = await make_stack(
        tmp_path / "chat-admin",
        access=RoleAccess({DEFAULT_BUYER: {"is_chat_admin": True}}))
    try:
        result = await admin_stack.service.start_purchase(
            product, user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            now=admin_stack.now, **PURCHASE_KWARGS[product])
        assert result.invoice is not None
        assert int(result.invoice.amount_xtr) == PRICES[product]
        assert result.order.quote.authorization_source is \
            AuthorizationSource.STARS
    finally:
        await admin_stack.close()


# ───────────────────────────────────────────────────────────────────────
# 6. Отмена/expiry/отказ pre-checkout всех товаров: без эффекта и списания
# ───────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_cancel_expire_and_refused_precheckout_never_execute(tmp_path):
    stack = await make_stack(tmp_path)
    try:
        orders = []
        for index, product in enumerate(ProductKey):
            result = await stack.service.start_purchase(
                product, user_id=DEFAULT_BUYER + index,
                chat_id=DEFAULT_CHAT, now=stack.now,
                **PURCHASE_KWARGS[product])
            orders.append(result.order)
        assert len(stack.session.invoices) == len(ProductKey)

        for index, order in enumerate(orders):
            if index % 2 == 0:
                stack.orders.cancel(
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"accept-cancel:{index}",
                    reason="buyer_closed", now=stack.now)
            else:
                stack.orders.expire_if_due(
                    order.order_id, now=stack.now + timedelta(minutes=16))
        assert all(stack.orders.store.get(order.order_id).status
                   is OrderStatus.CANCELLED for order in orders)

        # A fresh awaiting order proves the refusal is about the amount, not
        # about an already cancelled/expired reservation.
        fresh = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=DEFAULT_BUYER,
            chat_id=DEFAULT_CHAT, now=stack.now,
            **PURCHASE_KWARGS[ProductKey.IMAGE_GENERATION])
        assert fresh.order.status is OrderStatus.AWAITING_PAYMENT
        fresh_payload = str(stack.session.invoices[-1]["payload"])

        # Positive control: the correct total is approved (no charge yet).
        accepted = await stack.service.handle_pre_checkout(
            query_id="accept-precheckout-ok", payer_user_id=DEFAULT_BUYER,
            currency="XTR",
            total_amount=PRICES[ProductKey.IMAGE_GENERATION],
            invoice_payload=fresh_payload, now=stack.now)
        assert accepted.approved is True

        # Inflated total must fail on the amount, with an explicit reason.
        refused = await stack.service.handle_pre_checkout(
            query_id="accept-precheckout", payer_user_id=DEFAULT_BUYER,
            currency="XTR",
            total_amount=PRICES[ProductKey.IMAGE_GENERATION] + 1,
            invoice_payload=fresh_payload, now=stack.now)
        assert refused.approved is False
        assert refused.reason == "AmountMismatchError", refused.reason
        assert stack.shop_store.entries_for_order(
            fresh.order.order_id) == []

        assert stack.shop_store.balance_xtr() == 0
        assert all(stack.shop_store.entries_for_order(order.order_id) == []
                   for order in orders)
        assert stack.session.polls == {}
        assert stack.session.banned == []
        assert stack.session.unbanned == []
        await stack.run_shop_worker()
        assert stack.session.polls == {}
        assert stack.session.banned == []
        assert stack.session.unbanned == []
    finally:
        await stack.close()


# ───────────────────────────────────────────────────────────────────────
# 7. Изоляция пользователей и отсутствие двойного списания
# ───────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_two_buyers_are_isolated_and_replayed_charge_is_not_credited_twice(
        tmp_path):
    stack = await make_stack(tmp_path)
    try:
        first = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=DEFAULT_BUYER,
            chat_id=DEFAULT_CHAT, now=stack.now)
        second = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=BUYER2,
            chat_id=DEFAULT_CHAT, now=stack.now)
        assert first.order.order_id != second.order.order_id
        assert first.invoice is not None and second.invoice is not None
        assert [order.order_id for order in
                stack.orders.store.list_by_user(DEFAULT_BUYER)] == \
            [first.order.order_id]
        assert [order.order_id for order in
                stack.orders.store.list_by_user(BUYER2)] == \
            [second.order.order_id]

        # The same charge replayed concurrently must produce one ledger fact.
        async def pay(attempt: int):
            return await stack.service.handle_successful_payment(
                payer_user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
                currency="XTR", total_amount=PRICES[ProductKey.IMAGE_GENERATION],
                invoice_payload=first.invoice.payload,
                charge_id="charge:accept-race", paid_at=stack.now,
                now=stack.now)

        outcomes = await asyncio.gather(pay(1), pay(2))
        assert all(item.durable for item in outcomes)
        credits = [entry for entry in
                   stack.shop_store.entries_for_order(first.order.order_id)
                   if entry.kind is LedgerKind.PAYMENT_CREDIT]
        assert len(credits) == 1
        assert credits[0].amount_xtr == PRICES[ProductKey.IMAGE_GENERATION]
        assert stack.shop_store.entries_for_order(second.order.order_id) == []
        assert stack.shop_store.outbox_entries() == []

        await stack.run_shop_worker()
        first_balance = await image_credits.balance(
            stack.db, chat_id=DEFAULT_CHAT, user_id=DEFAULT_BUYER,
            day=stack.now.date())
        second_balance = await image_credits.balance(
            stack.db, chat_id=DEFAULT_CHAT, user_id=BUYER2,
            day=stack.now.date())
        assert first_balance["paid_available"] == PACK_SIZE
        assert second_balance["paid_available"] == 0
        assert stack.orders.store.get(first.order.order_id).status \
            is OrderStatus.DELIVERED
        assert stack.orders.store.get(second.order.order_id).status \
            is OrderStatus.AWAITING_PAYMENT

        # The second buyer pays later and gets an independent package.
        paid = await stack.service.handle_successful_payment(
            payer_user_id=BUYER2, chat_id=DEFAULT_CHAT, currency="XTR",
            total_amount=PRICES[ProductKey.IMAGE_GENERATION],
            invoice_payload=second.invoice.payload,
            charge_id="charge:accept-second", paid_at=stack.now,
            now=stack.now)
        assert paid.enqueued is True
        await stack.run_shop_worker()
        second_balance = await image_credits.balance(
            stack.db, chat_id=DEFAULT_CHAT, user_id=BUYER2,
            day=stack.now.date())
        assert second_balance["paid_available"] == PACK_SIZE
    finally:
        await stack.close()


# ───────────────────────────────────────────────────────────────────────
# 8. Перезапуск продукта: durable-пакет и никакого второго начисления
# ───────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_image_pack_is_durable_across_restart_without_double_grant(
        tmp_path):
    stack = await make_stack(tmp_path)
    try:
        result = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=DEFAULT_BUYER,
            chat_id=DEFAULT_CHAT, now=stack.now)
        invoice = result.invoice
        assert invoice is not None
        payment = await stack.service.handle_successful_payment(
            payer_user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            currency="XTR", total_amount=PRICES[ProductKey.IMAGE_GENERATION],
            invoice_payload=invoice.payload, charge_id="charge:accept-restart",
            paid_at=stack.now, now=stack.now)
        assert payment.enqueued is True
        results = await stack.run_shop_worker()
        assert results and results[0].status == "completed"
        balance = await image_credits.balance(
            stack.db, chat_id=DEFAULT_CHAT, user_id=DEFAULT_BUYER,
            day=stack.now.date())
        assert balance["paid_available"] == PACK_SIZE
        lot = await image_credits.lot_for_order(
            stack.db, result.order.order_id)
        assert lot is not None and int(lot["quantity"]) == PACK_SIZE

        restarted = await restart(stack)
        register_real_effects(restarted, tmp_path)
        try:
            replayed = await restarted.service.handle_successful_payment(
                payer_user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
                currency="XTR",
                total_amount=PRICES[ProductKey.IMAGE_GENERATION],
                invoice_payload=invoice.payload,
                charge_id="charge:accept-restart", paid_at=restarted.now,
                now=restarted.now)
            assert replayed.outcome in ("replayed", "duplicate_charge")
            assert replayed.enqueued is False
            again = await restarted.run_shop_worker()
            assert again == []
            balance = await image_credits.balance(
                restarted.db, chat_id=DEFAULT_CHAT, user_id=DEFAULT_BUYER,
                day=restarted.now.date())
            assert balance["paid_available"] == PACK_SIZE
            assert restarted.orders.store.get(
                result.order.order_id).status is OrderStatus.DELIVERED
        finally:
            await restarted.close()
    finally:
        # ``restart`` closes the original stores; this is the no-op path when
        # the original stack was already restarted.
        try:
            await stack.close()
        except Exception:
            pass


# ───────────────────────────────────────────────────────────────────────
# 9. Web API: витрина всех товаров и эквивалентность checkout
# ───────────────────────────────────────────────────────────────────────
def _web_request():
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(cache=None)))


@pytest.mark.asyncio
async def test_web_catalog_payload_matches_the_same_server_catalog(tmp_path):
    from web.api import shop as web_shop

    stack = await make_stack(tmp_path)
    shop_handler.setup_shop(stack.service)
    try:
        payload = await web_shop._catalog_payload(
            _web_request(), SimpleNamespace(id=DEFAULT_BUYER), DEFAULT_CHAT)
        assert payload["ok"] is True
        assert payload["currency"] == "XTR"
        assert payload["owner_privilege"] is False
        products = {item["key"]: item for item in payload["products"]}
        assert set(products) == {key.value for key in ProductKey}
        for product, expected in PRICES.items():
            row = products[product.value]
            assert row["price_xtr"] == expected, product
            assert row["price_state"] == "configured", product
            assert row["enabled"] is True
            assert row["price_semantics"] == "paid"
        moderation = products[ProductKey.MODERATION.value]
        assert moderation["requires_action"] is True
        one_shot = {row["key"]: row
                    for row in moderation["moderation"]["one_shot_actions"]}
        assert one_shot["kick"]["price_xtr"] == PRICES[ProductKey.MODERATION]
        # The Mini App storefront is the server package size, not a client one.
        assert "image_generation" in products
        assert payload["checkout"]["state"] == "open"

        free_stack = await make_stack(
            tmp_path / "free-web",
            values=settings_values({key: 0 for key in ProductKey}))
        shop_handler.setup_shop(free_stack.service)
        try:
            free_payload = await web_shop._catalog_payload(
                _web_request(), SimpleNamespace(id=DEFAULT_BUYER),
                DEFAULT_CHAT)
            free_products = {item["key"]: item
                             for item in free_payload["products"]}
            for product in ProductKey:
                assert free_products[product.value]["price_xtr"] == 0
                assert free_products[product.value]["price_semantics"] == \
                    "free_zero"
        finally:
            await free_stack.close()
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_web_checkout_for_every_product_uses_the_same_quote(tmp_path):
    from web.api import shop as web_shop

    stack = await make_stack(tmp_path)

    async def planner(*, order, text):
        return {
            "steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at",
                        "at": int(stack.now.timestamp()) + 60},
            "preview": {"what": text},
        }

    stack.service.set_task_planner(planner)
    shop_handler.setup_shop(stack.service)
    from services.shop_avatar import ProfilePhoto
    from services.shop_avatar_effect import AvatarPurchaseService
    from tests.test_shop_avatar_effect import PNG as AVATAR_PNG

    class _WebAvatarProfile:
        async def current_photo(self, *, with_bytes=True):
            return ProfilePhoto(
                file_unique_id="web-base", file_id="fid-base",
                content=(AVATAR_PNG if with_bytes else b""), mime="image/png")

    avatar_purchase = AvatarPurchaseService(
        shop=stack.service, store=stack.avatar_store,
        assets=stack.avatar_assets, profile=_WebAvatarProfile(),
        db=stack.db)
    stack.service.set_checkout_preflight(avatar_purchase.preflight_order)
    stack.service.set_checkout_target_validator(
        avatar_purchase.validate_target)
    try:
        request = _web_request()
        user = SimpleNamespace(id=DEFAULT_BUYER)
        chat_header = str(DEFAULT_CHAT)

        # Moderation: the manual form is retired; semantic intake is required.
        manual = await web_shop.shop_checkout(
            request,
            web_shop.CheckoutRequest(product_key="moderation"),
            user, chat_header)
        assert manual["status"] == "semantic_intake_required"
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []

        # Vote is target-scoped for the same reason as moderation: the manual
        # form is retired, typed/semantic intake is required and no order or
        # Stars invoice is fabricated by the web adapter.
        vote = await web_shop.shop_checkout(
            request,
            web_shop.CheckoutRequest(product_key="personality_vote"),
            user, chat_header)
        assert vote["status"] == "semantic_intake_required"
        assert [order for order in
                stack.orders.store.list_by_user(DEFAULT_BUYER)
                if order.product_key is ProductKey.PERSONALITY_VOTE] == []

        avatar_asset = await stack.avatar_assets.save(
            stack.db, chat_id=DEFAULT_CHAT, content=AVATAR_PNG,
            mime="image/png", kind="source", key="web-avatar")
        web_targets = {
            "personality": ({"text": "будь строгим"}, 3600),
            "task": ({"text": "напомни"}, 0),
            "avatar": ({"asset_id": avatar_asset.asset_id}, 3600),
            "image_generation": (None, 0),
        }
        for product_value, (target, duration) in web_targets.items():
            product = ProductKey(product_value)
            response = await web_shop.shop_checkout(
                request,
                web_shop.CheckoutRequest(
                    product_key=product_value,
                    duration_seconds=duration, target=target),
                user, chat_header)
            assert response["status"] in ("invoice_created",
                                          "authorized_unpaid"), (
                product_value, response)
            if response["status"] == "invoice_created":
                assert response["amount_xtr"] == PRICES[product]
            orders = [order for order in
                      stack.orders.store.list_by_user(DEFAULT_BUYER)
                      if order.product_key is product]
            assert len(orders) == 1, (product_value, len(orders))
            assert orders[0].quote.actual_price_xtr == PRICES[product]
            assert orders[0].quote.authorization_source is \
                AuthorizationSource.STARS

        # A free product through the same endpoint creates no Stars fact.
        free_stack = await make_stack(
            tmp_path / "free-checkout",
            values=settings_values({ProductKey.PERSONALITY: 0,
                                    ProductKey.TASK: PRICES[ProductKey.TASK],
                                    ProductKey.MODERATION:
                                        PRICES[ProductKey.MODERATION],
                                    ProductKey.PERSONALITY_VOTE:
                                        PRICES[ProductKey.PERSONALITY_VOTE],
                                    ProductKey.AVATAR:
                                        PRICES[ProductKey.AVATAR],
                                    ProductKey.IMAGE_GENERATION:
                                        PRICES[ProductKey.IMAGE_GENERATION]}))
        shop_handler.setup_shop(free_stack.service)
        try:
            free = await web_shop.shop_checkout(
                request,
                web_shop.CheckoutRequest(
                    product_key="personality", duration_seconds=3600,
                    target={"text": "бесплатная личность"}),
                user, chat_header)
            assert free["status"] == "authorized_unpaid", free
            assert free["enqueued"] is True
            assert free["amount_xtr"] is None
            created = free_stack.orders.store.get(free["order_id"])
            assert created.quote.authorization_source is \
                AuthorizationSource.ZERO_PRICE
            assert free_stack.shop_store.entries_for_order(
                created.order_id) == []
        finally:
            await free_stack.close()
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_dispatcher_three_accounts_private_windows_and_observer_copy(tmp_path):
    """Real Dispatcher: buyer A, buyer B and observer V stay separated."""
    from tests.support.vote_simulation import DEFAULT_OWNER

    stack = await make_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 10)
        first = _ephemeral_for(stack, DEFAULT_BUYER)
        assert len(first) == 1
        buyer_id = int(first[0]["ephemeral_message_id"])
        observer_initial = _ephemeral_for(stack, DEFAULT_OWNER)
        assert len(observer_initial) == 1
        assert observer_initial[0]["reply_markup"] is None
        # No personal card reached the public group or another participant.
        assert stack.session.messages == []
        assert _ephemeral_for(stack, BUYER2) == []
        assert "Магазин" in first[0]["text"]

        await _click(dispatcher, stack, "sp:p:personality",
                     DEFAULT_BUYER, buyer_id)
        buyer_edits = [e for e in stack.session.edited_messages
                       if int(e.get("receiver_user_id") or 0) == DEFAULT_BUYER]
        observer_edits = [e for e in stack.session.edited_messages
                          if int(e.get("receiver_user_id") or 0)
                          == DEFAULT_OWNER]
        assert buyer_edits and "Личность" in buyer_edits[-1]["text"]
        assert buyer_edits[-1]["reply_markup"] is not None
        assert observer_edits and observer_edits[-1]["reply_markup"] is None
        assert "sp:" not in observer_edits[-1]["text"]
        assert observer_edits[-1]["text"].strip()
        assert int(observer_edits[-1].get("ephemeral_message_id") or 0) == int(
            observer_initial[0]["ephemeral_message_id"])
        assert stack.session.messages == []

        # Buyer B opens an independent window; buyer A's card is untouched.
        a_before = next(item for item in stack.session.ephemeral_messages
                        if int(item["ephemeral_message_id"]) == buyer_id)
        await _send_command(dispatcher, stack, "/shop", BUYER2, 20)
        b_window = _ephemeral_for(stack, BUYER2)
        assert len(b_window) == 1
        assert int(b_window[0]["ephemeral_message_id"]) != buyer_id
        a_after = next(item for item in stack.session.ephemeral_messages
                       if int(item["ephemeral_message_id"]) == buyer_id)
        assert a_after["text"] == a_before["text"]
        assert a_after["receiver_user_id"] == DEFAULT_BUYER
        assert stack.session.messages == []

        # A forged callback from buyer B on buyer A's ephemeral card is denied.
        forged = CallbackQuery(
            id="cb-forged", from_user=User(id=BUYER2, is_bot=False,
                                           first_name="U2"),
            chat_instance="shop-acceptance", data="sp:p:personality",
            message=Message(
                message_id=0, ephemeral_message_id=buyer_id, date=NOW,
                chat=Chat(id=DEFAULT_CHAT, type="supergroup"),
                from_user=User(id=DEFAULT_BUYER, is_bot=False,
                               first_name="U1"),
                text="panel"))
        edits_before = len(stack.session.edited_messages)
        await dispatcher.feed_update(
            stack.bot, Update(update_id=99, callback_query=forged))
        assert len(stack.session.edited_messages) == edits_before
        assert stack.session.callback_answers
        assert "другого участника" in str(
            stack.session.callback_answers[-1].get("text") or "")
        assert stack.session.messages == []
    finally:
        await stack.close()
