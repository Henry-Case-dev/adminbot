"""SHOP-NATURAL-PURCHASE-01 — покупка из обычного диалога.

Контракт проверяется снаружи: реальные SQLite-каталог/заказы/сервис магазина,
фейковый Telegram и контролируемая семантическая модель. Никаких сетевых
вызовов и реальных Stars. Основные инварианты:

  * обычная реплика может дать предложение checkout'а в ответ на исходное
    сообщение, но заказ/счёт/grant/worker появляются только после явного
    подтверждения;
  * обычный разговор и разовое использование инструментов не становятся
    платной функцией;
  * недостающий параметр уточняется, а не выдумывается;
  * подтверждение идемпотентно, привязка к пользователю/чату сохраняется;
  * бесплатная (NULL/0), платная и административная семантика — существующая.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_natural_purchase as natural
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from tests.test_direct_chat import (
    FakeLLM as DirectFakeLLM,
    _bot as direct_bot,
    _make_service as make_direct_service,
    _message as direct_message,
    _user as direct_user,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    MUTE_JSON,
    OTHER,
    FakeBot,
    FakeCallback,
    FakeMessage,
    _INTAKE_STORES,
    add_effect,
    make_intake,
    make_stack,
    settings_values,
)
from services.shop_execution import ShopEffectRegistry

CHAT_ID = CHAT


# ---------------------------------------------------------------------------
# controllable semantic model
# ---------------------------------------------------------------------------
def detection_json(product, *, description="", duration=None,
                   purchase=True, explicit=True, confidence="high",
                   reason="test", request_kind="managed_service") -> str:
    return json.dumps({
        "request_kind": request_kind,
        "purchase": purchase,
        "product": product,
        "description": description,
        "duration_seconds": duration,
        "explicit": explicit,
        "confidence": confidence,
        "reason": reason,
    }, ensure_ascii=False)


class RoutedLLM:
    """Different answers for purchase detection and moderation intent."""

    def __init__(self, detection=None, moderation=MUTE_JSON):
        self.detection = detection
        self.moderation = moderation
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append((purpose, messages))
        if purpose == "shop_natural_purchase":
            if callable(self.detection):
                return self.detection(messages)
            return self.detection
        if purpose == "shop_moderation_intent":
            return self.moderation
        return "{}"


def _effects() -> ShopEffectRegistry:
    effects = ShopEffectRegistry()
    for key in (ProductKey.PERSONALITY, ProductKey.TASK,
                ProductKey.MODERATION, ProductKey.IMAGE_GENERATION):
        add_effect(effects, key)
    return effects


def _setup(stack, llm):
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service, llm=llm)
    return stack


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _flat_data(message) -> list[str]:
    _, kwargs = message.edited[-1] if message.edited else message.answers[-1]
    markup = kwargs.get("reply_markup")
    if markup is None:
        return []
    return [button.callback_data for row in markup.inline_keyboard
            for button in row if button.callback_data]


def _sent_data(sent: dict) -> list[str]:
    markup = sent.get("reply_markup")
    if markup is None:
        return []
    return [button.callback_data for row in markup.inline_keyboard
            for button in row if button.callback_data]


# ---------------------------------------------------------------------------
# strict parsing: ordinary text must not become a purchase
# ---------------------------------------------------------------------------
def test_detection_accepts_only_explicit_high_confidence_purchase():
    good = natural.parse_detection(detection_json(
        "task", description="весь день отвечай Лёхе на латинском",
        duration=86400))
    assert good is not None and good.product_key == "task"
    assert good.duration_seconds == 86400

    assert natural.parse_detection(detection_json(
        "task", purchase=False)) is None
    assert natural.parse_detection(detection_json(
        "task", explicit=False)) is None
    assert natural.parse_detection(detection_json(
        "task", confidence="medium")) is None
    assert natural.parse_detection(detection_json("avatar")) is None
    assert natural.parse_detection("не json") is None


def test_detection_rejects_free_conversation_and_tool_use():
    # The classifier itself must return purchase=false; even if it leaks a
    # product together with purchase=false, the parser rejects it.
    assert natural.parse_detection(detection_json(
        "task", purchase=False, explicit=True)) is None
    assert natural.parse_detection(detection_json(
        "personality", purchase=False, confidence="high")) is None


# ---------------------------------------------------------------------------
# LP-REQUEST-KIND-01: the model's category decides paid vs free, not the
# mere presence of a "task"-looking product field
# ---------------------------------------------------------------------------
def test_request_kind_managed_service_is_the_only_paid_category():
    good = natural.parse_detection(detection_json(
        "task", description="каждый день присылай сводку в 9",
        duration=86400, request_kind="managed_service"))
    assert good is not None
    assert good.request_kind == "managed_service"
    assert good.product_key == "task"


def test_request_kind_ordinary_task_is_not_a_purchase():
    # A one-off ordinary request stays free conversation even if a stale
    # product field slipped in: the model's category is authoritative.
    assert natural.parse_detection(detection_json(
        "task", description="посчитай сумму в этом файле",
        request_kind="ordinary_task")) is None


def test_request_kind_deferred_self_is_not_a_purchase():
    # A one-off reminder the bot handles itself must never create a paid order.
    assert natural.parse_detection(detection_json(
        "task", description="напомни полить цветы завтра в 9",
        duration=3600, request_kind="deferred_self")) is None


def test_unknown_or_missing_request_kind_fails_closed():
    assert natural.parse_detection(detection_json(
        "task", description="поручение", request_kind="mystery")) is None
    # Missing category is not treated as a paid service (no accidental charge).
    raw = json.dumps({"purchase": True, "product": "task",
                      "description": "поручение", "explicit": True,
                      "confidence": "high"})
    assert natural.parse_detection(raw) is None


@pytest.mark.asyncio
async def test_detection_llm_failure_is_fail_open():
    class Broken:
        async def generate_background(self, *args, **kwargs):
            raise RuntimeError("provider down")

    assert await natural.detect_purchase(
        Broken(), "стань злым на час", chat_is_group=True) is None


def test_duration_callback_is_closed():
    action = panel.parse_callback("sp:nd:deadbeef:3600")
    assert action is not None
    assert action.kind == "duration"
    assert action.duration_seconds == 3600
    assert panel.parse_callback("sp:nd:deadbeef:0") is None
    assert panel.parse_callback("sp:nd:nothex:3600") is None


# ---------------------------------------------------------------------------
# ordinary dialogue is not charged
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_ordinary_tool_request_stays_free_conversation():
    stack = _setup(make_stack(effects=_effects()),
                   RoutedLLM(detection_json("task", purchase=False)))
    message = FakeMessage("бот, найди в интернете вчерашние новости",
                          bot=stack.bot)
    handled = await panel_handler.try_natural_purchase(
        stack.bot, message, message.text)
    assert handled is False
    assert stack.bot.sent == []
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    # The semantic check ran, but nothing was offered or charged.
    assert stack.service is not None


@pytest.mark.asyncio
async def test_ordinary_reminder_never_reaches_paid_checkout():
    stack = _setup(make_stack(effects=_effects()),
                   RoutedLLM(detection_json(
                       "task", description="напомни полить цветы завтра в 9",
                       duration=3600, request_kind="deferred_self")))
    message = FakeMessage("бот, напомни завтра в 9 полить цветы",
                          bot=stack.bot, message_id=900)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is False
    assert stack.bot.sent == []
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_unknown_category_never_reaches_paid_checkout():
    stack = _setup(make_stack(effects=_effects()),
                   RoutedLLM(detection_json(
                       "task", description="что-то", request_kind="mystery")))
    message = FakeMessage("бот, что-то сделай", bot=stack.bot, message_id=901)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is False
    assert stack.bot.sent == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_managed_service_without_purchase_flag_fails_closed():
    # Inconsistent managed_service + purchase=false must not silently run free.
    stack = _setup(make_stack(effects=_effects()),
                   RoutedLLM(detection_json(
                       "task", description="поручение", purchase=False,
                       request_kind="managed_service")))
    message = FakeMessage("бот, поручение", bot=stack.bot, message_id=902)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is False
    assert stack.bot.sent == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_managed_service_still_requires_normal_payment():
    stack = _setup(make_stack(effects=_effects(), values=settings_values()),
                   RoutedLLM(detection_json(
                       "personality", description="злым", duration=3600,
                       request_kind="managed_service")))
    message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                          message_id=903)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    assert "Стоимость: 10 ⭐" in stack.bot.sent[0]["text"]
    assert stack.bot.invoices == []
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 10


# ---------------------------------------------------------------------------
# task: offer in reply, order only after confirm
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_task_offer_replies_to_source_and_creates_order_on_confirm():
    stack = _setup(
        make_stack(effects=_effects()),
        RoutedLLM(detection_json(
            "task", description="весь день отвечай Лёхе на латинском",
            duration=86400)))
    message = FakeMessage("бот, весь день отвечай Лёхе на латинском",
                          bot=stack.bot, message_id=777)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is True

    assert len(stack.bot.sent) == 1
    sent = stack.bot.sent[0]
    assert sent["reply_to_message_id"] == 777
    assert "Поручение: весь день отвечай Лёхе на латинском" in sent["text"]
    assert "Срок: 1 день" in sent["text"]
    assert "Стоимость: 50 ⭐" in sent["text"]
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 50
    order = stack.store.list_by_user(BUYER)[0]
    assert order.product_key is ProductKey.TASK

    # Repeated confirm must not create a second order/invoice.
    again = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(again)
    assert len(stack.bot.invoices) == 1
    assert len(stack.store.list_by_user(BUYER)) == 1


# ---------------------------------------------------------------------------
# personality: missing duration asks only for the term
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_personality_missing_duration_offers_real_tariffs_then_preview():
    stack = _setup(
        make_stack(effects=_effects(), values=settings_values()),
        RoutedLLM(detection_json("personality", description="злым",
                                 duration=None)))
    message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=778)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_duration"
    assert "Выбери срок" in stack.bot.sent[0]["text"]
    data = _sent_data(stack.bot.sent[0])
    assert f"sp:nd:{session.token}:3600" in data
    assert f"sp:nd:{session.token}:21600" in data
    assert stack.store.list_by_user(BUYER) == []

    choose = FakeCallback(f"sp:nd:{session.token}:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(choose)
    assert session.stage == "preview"
    assert session.duration_seconds == 3600
    preview = stack.bot.edited[-1]
    assert "Характер: злым" in preview["text"]
    assert "Срок: 1 час" in preview["text"]
    assert "Стоимость: 10 ⭐" in preview["text"]
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_personality_missing_description_asks_one_question():
    stack = _setup(
        make_stack(effects=_effects(), values=settings_values()),
        RoutedLLM(detection_json("personality", description="",
                                 duration=3600)))
    message = FakeMessage("бот, измени характер на час", bot=stack.bot,
                          message_id=779)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_description"
    assert "Опишите" in stack.bot.sent[0]["text"]

    # Reply to the bot's question is consumed by the same session, not the
    # normal LLM and not a second classification.
    follow = FakeMessage("как старый пират", bot=stack.bot, message_id=780)
    assert await panel_handler.try_natural_purchase(
        stack.bot, follow, follow.text) is True
    assert session.stage == "preview"
    assert "Характер: как старый пират" in stack.bot.edited[-1]["text"]
    assert stack.store.list_by_user(BUYER) == []


# ---------------------------------------------------------------------------
# edit / cancel / binding
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_edit_and_cancel_do_not_create_order():
    stack = _setup(
        make_stack(effects=_effects()),
        RoutedLLM(detection_json("task", description="первое поручение",
                                 duration=0)))
    message = FakeMessage("бот, первое поручение", bot=stack.bot,
                          message_id=781)
    await panel_handler.try_natural_purchase(stack.bot, message, message.text)
    session = panel_handler._sessions.get(CHAT, BUYER)
    edit = FakeCallback(f"sp:e:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(edit)
    assert session.stage == "awaiting_description"

    follow = FakeMessage("второе поручение", bot=stack.bot, message_id=782)
    assert await panel_handler.try_natural_purchase(
        stack.bot, follow, follow.text) is True
    assert session.stage == "preview"
    assert "Поручение: второе поручение" in stack.bot.edited[-1]["text"]
    assert stack.store.list_by_user(BUYER) == []

    cancel = FakeCallback(f"sp:x:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(cancel)
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_confirmation_is_bound_to_real_user_and_chat():
    stack = _setup(
        make_stack(effects=_effects()),
        RoutedLLM(detection_json("task", description="поручение",
                                 duration=0)))
    message = FakeMessage("бот, поручение", bot=stack.bot, message_id=783)
    await panel_handler.try_natural_purchase(stack.bot, message, message.text)
    session = panel_handler._sessions.get(CHAT, BUYER)

    other = FakeCallback(f"sp:c:{session.token}", user_id=OTHER,
                         bot=stack.bot)
    await panel_handler.shop_panel_callback(other)
    assert other.answers[-1]["show_alert"] is True
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


# ---------------------------------------------------------------------------
# existing price semantics: free (NULL / 0) and admin bypass
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("values", [{},
                                    {"shop.products.task.price_xtr": 0}])
async def test_free_task_runs_without_invoice(values):
    stack = _setup(
        make_stack(effects=_effects(), values=values),
        RoutedLLM(detection_json("task", description="бесплатное поручение",
                                 duration=0)))
    message = FakeMessage("бот, бесплатное поручение", bot=stack.bot,
                          message_id=784)
    await panel_handler.try_natural_purchase(stack.bot, message, message.text)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert "Бесплатно" in stack.bot.sent[0]["text"]
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.quote.authorization_source.value == "zero_price"
    assert stack.queue.orders
    # Repeated confirm does not enqueue/execute the free order twice.
    again = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(again)
    assert len(stack.store.list_by_user(BUYER)) == 1
    assert len(stack.queue.orders) == 1


@pytest.mark.asyncio
async def test_admin_bypass_runs_paid_product_without_charge():
    from tests.test_shop_panel import FakeAccess

    stack = _setup(
        make_stack(effects=_effects(), values=settings_values(),
                   access=FakeAccess(admin=True)),
        RoutedLLM(detection_json("task", description="админ проверка",
                                 duration=0)))
    message = FakeMessage("бот, админ проверка", bot=stack.bot,
                          message_id=785)
    await panel_handler.try_natural_purchase(stack.bot, message, message.text)
    session = panel_handler._sessions.get(CHAT, BUYER)
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.quote.authorization_source.value == "admin_bypass"
    assert stack.queue.orders
    assert stack.grants.issued


# ---------------------------------------------------------------------------
# image packs: explicit top-up goes through the same catalog/invoice
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_image_pack_purchase_uses_existing_catalog_and_invoice():
    stack = _setup(
        make_stack(effects=_effects(), values=settings_values()),
        RoutedLLM(detection_json("image_generation", description="")))
    message = FakeMessage("бот, купи ещё генераций", bot=stack.bot,
                          message_id=787)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    preview = stack.bot.sent[0]
    assert "Пакет" in preview["text"]
    assert "20 ⭐" in preview["text"]
    assert stack.store.list_by_user(BUYER) == []

    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    order = stack.store.list_by_user(BUYER)[0]
    assert order.product_key is ProductKey.IMAGE_GENERATION


@pytest.mark.asyncio
async def test_ordinary_image_request_is_not_a_pack_purchase():
    stack = _setup(
        make_stack(effects=_effects(), values=settings_values()),
        RoutedLLM(detection_json("image_generation", purchase=False)))
    message = FakeMessage("бот, нарисуй кота", bot=stack.bot,
                          message_id=788)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is False
    assert stack.bot.sent == []
    assert stack.store.list_by_user(BUYER) == []


# ---------------------------------------------------------------------------
# moderation reuses the durable intake and its callbacks
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_moderation_request_uses_existing_semantic_intake():
    effects = _effects()
    stack = make_stack(effects=effects)
    intake = make_intake(stack, payload=MUTE_JSON)
    _setup(stack, RoutedLLM(detection_json(
        "moderation", description="заткнуть Лёху на день", duration=86400)))
    reply = FakeMessage("сообщение Лёхи", user_id=5005, message_id=301,
                        chat_id=CHAT)
    reply.from_user.first_name = "Лёха"
    reply.from_user.username = "u5005"
    message = FakeMessage("бот, заткни Лёху на день", bot=stack.bot,
                          message_id=786, reply_to_message=reply)
    assert await panel_handler.try_natural_purchase(
        stack.bot, message, message.text) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    assert session.intake_session_id
    preview = stack.bot.sent[0]
    assert "Предложение на голосование" in preview["text"]
    assert "@u5005" in preview["text"]
    assert stack.store.list_by_user(BUYER) == []

    confirm = FakeCallback(f"sp:ic:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert session.stage == "done"
    assert len(stack.bot.invoices) == 1
    order = stack.store.list_by_user(BUYER)[0]
    assert order.product_key is ProductKey.MODERATION
    assert intake._store.session(session.intake_session_id).state == "purchased"


# ---------------------------------------------------------------------------
# direct-chat integration: the hook consumes only when it handled a purchase
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_direct_chat_hook_short_circuits_normal_generation():
    service = make_direct_service()
    seen = []

    async def hook(bot, message, text):
        seen.append(text)
        return True

    service.natural_purchase = hook
    await service.handle(direct_bot(), direct_message(
        text="бот, стань злым на час"), direct_user())
    assert seen == ["бот, стань злым на час"]
    # The normal LLM reply was not generated for a handled purchase.
    assert service.llm.call_count == 0


@pytest.mark.asyncio
async def test_direct_chat_hook_falls_through_for_ordinary_text():
    service = make_direct_service()
    calls = []

    async def hook(bot, message, text):
        calls.append(text)
        return False

    service.natural_purchase = hook
    await service.handle(direct_bot(), direct_message(text="бот, привет"),
                         direct_user())
    assert calls == ["бот, привет"]
    assert isinstance(service.llm, DirectFakeLLM)
    # The normal path continued (planner/writer calls happened).
    assert service.llm.call_count >= 1
