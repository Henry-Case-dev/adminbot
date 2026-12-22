"""SHOP-NATIVE-PANEL-01 — обычный ввод продолжает открытое оформление.

Причина дефекта (retained evidence n3-late-confirm-plain): после вопроса
панели обычное сообщение покупателя без ``reply_to_message`` и упоминания не
доходило ни до панели (фильтр требовал reply), ни до L1 (Direct не видел
триггера), поэтому черновик оставался на месте.

Контракт исправления (review F1/F2):
  * явный reply на живую карточку, картинка и reply выбранному участнику
    продолжают оформление до L1 (прежнее поведение сохранено);
  * любой другой обычный текст — и в личке, и в группе — может быть
    посторонним вопросом или новым запросом, поэтому панель его не
    сохраняет, а отдаёт существующему L1 с целью открытого черновика как
    ДАННЫМИ; модель выбирает ``relation=continue|edit|new``;
  * чужой участник, команда и reply другому человеку не перехватываются;
  * тема форума входит в область сессии: тот же автор в другой теме не
    продолжает чужое оформление.

Тесты гоняют настоящий ``Dispatcher`` и настоящие ``Update``/``Message``.
Семантический L1 намеренно заменён моделью-фикстурой: она доказывает
маршрутизацию и передачу контекста (L1 — граница смысла), но не качество
реальной модели. Реальный shop-checkout/сессии/intake/рендер остаются
продуктовыми.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.direct_l1 import (
    L1Plan,
    REQUEST_KIND_MANAGED_SERVICE,
    REQUEST_KIND_SOURCE_LLM,
    ServiceParams,
)
from services.shop_catalog import ProductKey
from tests.test_moderation_interaction_live_01 import _values as moderation_values
from tests.test_shop_acceptance_virtual_e2e import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    make_stack as _acceptance_stack,
)
from tests.test_shop_panel import make_intake
from tests.support.vote_simulation import DEFAULT_TARGET

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
BOT_USERNAME = "adminbot"
BUYER = int(DEFAULT_BUYER)
FOREIGN = int(DEFAULT_TARGET)
PRIVATE_CHAT = 9001
TOPIC_A = 11
TOPIC_B = 22


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _reset_panel() -> None:
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


@pytest.fixture(autouse=True)
def _isolate():
    from handlers import direct_chat as direct_module
    _reset_panel()
    direct_module.setup_direct_chat(None, None, None)
    yield
    _reset_panel()
    direct_module.setup_direct_chat(None, None, None)


def _message(text, user_id, message_id, *, chat_id=DEFAULT_CHAT,
             chat_type="supergroup", reply_to=None, thread_id=None,
             is_topic_message=None, is_forum=None) -> Message:
    # Existing topic tests model a real forum topic; a Telegram non-forum
    # reply chain can also carry message_thread_id without is_topic_message.
    topic = (thread_id is not None if is_topic_message is None
             else bool(is_topic_message))
    forum = (topic if is_forum is None else bool(is_forum))
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=int(chat_id), type=chat_type, title="Тестовая",
                  is_forum=forum),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{user_id}"),
        message_thread_id=thread_id,
        is_topic_message=topic if topic else None,
        text=text, reply_to_message=reply_to)


def _bot_message(message_id, *, chat_id=DEFAULT_CHAT, thread_id=None,
                 bot_id=42) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая",
                  is_forum=thread_id is not None),
        from_user=User(id=int(bot_id), is_bot=True, first_name="Adminbot"),
        message_thread_id=thread_id,
        is_topic_message=True if thread_id is not None else None,
        text="вопрос магазина")


async def _feed(stack, message, update_id):
    await stack.dispatcher.feed_update(
        stack.bot, Update(update_id=int(update_id), message=message))


def _callback(data, user_id, message_id, *, chat_id=DEFAULT_CHAT,
              thread_id=None) -> CallbackQuery:
    ephemeral = int(message_id) >= 50000
    msg_kwargs = {"message_id": 0 if ephemeral else int(message_id)}
    if ephemeral:
        msg_kwargs["ephemeral_message_id"] = int(message_id)
    return CallbackQuery(
        id=f"cb-{user_id}-{message_id}-{data}"[:60],
        from_user=User(id=int(user_id), is_bot=False, first_name="U"),
        chat_instance="shop-pending",
        data=data,
        message=Message(
            date=NOW,
            chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая"),
            from_user=User(id=int(user_id), is_bot=False, first_name="U"),
            message_thread_id=thread_id, text="panel", **msg_kwargs))


async def _feed_callback(stack, callback, update_id):
    await stack.dispatcher.feed_update(
        stack.bot, Update(update_id=int(update_id), callback_query=callback))


async def _stack(tmp_path, *, values=None):
    stack = await _acceptance_stack(tmp_path, values=values)
    panel_handler.setup_shop_panel(stack.service)
    stack.service.set_task_planner(_fake_planner)
    return stack


async def _fake_planner(*, order, text, **_kwargs):
    """A real-shaped free interval task plan, compiled deterministically."""
    from services import shop_task_plan
    now = int(NOW.timestamp())
    raw = {
        "steps": [{"action": "deliver", "text": "Проверь чайник."}],
        "trigger": {"kind": "interval", "every": 120,
                    "until": now + 360, "misfire": "skip"},
        "starts_at": now + 120,
        "limits": {"max_runs": 3},
        "targets": {},
        "preview": {"end": "после третьего напоминания"},
    }
    validated = shop_task_plan.validate_plan(
        json.dumps(raw), allowed_tools=set(), now=now)
    assert validated.ok, validated.reason
    return validated.plan


def _create_draft(product=ProductKey.TASK, *, chat_id=DEFAULT_CHAT,
                  user_id=BUYER, stage="awaiting_description",
                  thread_id=None, description="", intake_session_id=None):
    session = panel_handler._sessions.create(
        chat_id=int(chat_id), user_id=int(user_id),
        product_key=product, duration_seconds=0, stage=stage,
        panel_message_id=1001, panel_message_from_bot=True,
        thread_id=thread_id)
    session.session_message_id = 1002
    session.description = description
    if intake_session_id:
        session.intake_session_id = intake_session_id
    panel_handler._sessions.save(session)
    return session


def _content_draft(product=ProductKey.PERSONALITY_VOTE, *, thread_id=None,
                   chat_id=DEFAULT_CHAT, user_id=BUYER):
    """Open /shop personality-vote draft awaiting the description answer."""
    session = _create_draft(
        product=product, chat_id=chat_id, user_id=user_id,
        stage="awaiting_description", thread_id=thread_id)
    session.content_required = True
    session.content_confirmed = False
    panel_handler._sessions.save(session)
    return session


def _durable_intake(store, *, session_id, product="moderation",
                    thread_id=None, question="Опишите поручение"):
    from services import shop_votes as votes
    now = int(NOW.timestamp())
    return store.create_session(votes.CheckoutSession(
        session_id=session_id, user_id=BUYER, chat_id=DEFAULT_CHAT,
        product_key=product, state=votes.SESSION_COLLECTING,
        question=question, intent={}, missing=(),
        expires_at=now + 3600, created_at=now, updated_at=now,
        thread_id=thread_id))


class _FakeL1:
    """Model boundary only: returns the structured plan selected by a test.

    One plan per planner call.  This proves routing/context delivery, not the
    real model's semantic choice; real-model acceptance remains a separate
    lane.
    """

    def __init__(self, plan=None, *, plans=None, text=None):
        self.plan = plan
        self.plans = list(plans) if plans is not None else None
        self.answer_text = text or "ок"
        self.l1_calls = 0
        self.steps: list[str] = []
        self.l1_messages: list = []

    def _plan_payload(self, messages):
        if self.plans is not None:
            return self.plans.pop(0)
        if callable(self.plan):
            return self.plan(messages)
        return self.plan

    async def generate(self, messages, *, step=None, **kwargs):
        self.steps.append(step)
        if step == "l1_planner":
            self.l1_calls += 1
            self.l1_messages.append(messages)
            payload = self._plan_payload(messages)
            if payload is None:
                return ""
            if isinstance(payload, str):
                return payload
            return json.dumps(payload, ensure_ascii=False)
        if step == "l2_writer":
            return self.answer_text
        return self.answer_text


def _plan(**over) -> dict:
    base = {
        "action": "reply", "reaction": None, "response_act": "answer",
        "extent": "auto", "tone": "inherit", "emotional_mirroring": "none",
        "structure": "chat", "delivery_hint": "plain",
        "tool_policy": "none", "capabilities_needed": [],
        "needs_clarification": False, "clarification_target": None,
        "confidence": 0.9,
    }
    base.update(over)
    return base


def _managed_task_continue(text, relation="continue") -> dict:
    return _plan(
        request_kind="managed_service", service_id="task",
        service_params={"description": text, "duration_seconds": 0,
                        "relation": relation})


def _managed_personality_continue(text, relation="continue") -> dict:
    # ``personality`` is the natural id the L1 plan may name; the open vote
    # draft is bound as the continuation target by its state.
    return _plan(
        request_kind="managed_service", service_id="personality",
        service_params={"description": text, "duration_seconds": 0,
                        "relation": relation})


def _admin_plan(action, *, relation="", description="", duration=3600) -> dict:
    return _plan(
        request_kind="admin_action", service_id="",
        service_params={"description": description, "duration_seconds": duration,
                        "action": action, "target_username": "",
                        "target_label": "", "relation": relation})


def _wire_direct(stack, llm):
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services.direct_chat_service import (
        DirectChatService,
        DirectChatThrottle,
    )
    from services.summary_aliases import AliasResolver
    from tests.support.virtual_semantic import EmptyMemorySeam
    service = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0), tool_router=None,
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(service, stack.bot.id, BOT_USERNAME)
    return service


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit_start", [True, False])
async def test_plain_shop_task_through_delayed_paid_execution(tmp_path, explicit_start):
    from services import free_tasks, managed_directives as md, shop_task_plan
    from services.shop_orders import OrderStatus
    from tests.test_shop_acceptance_virtual_e2e import _last_sent, _last_edit, _data

    stack = await _stack(tmp_path)
    base = int(stack.now.timestamp())
    text = "Каждые две минуты пиши «Пора гулять» трижды, закончи через шесть минут"
    llm = _FakeL1(_plan(request_kind="ordinary", service_params={"relation": "continue"},
                        free_task={"needed": True, "kind": "reminder", "text": "Пора гулять"}))
    service = _wire_direct(stack, llm)
    service.free_task = free_tasks.submit_plan

    async def send(chat_id, body, reply_to):
        return await stack.bot.send_message(chat_id, body)

    executor = md.build_tool_executor(None, stack.bot, sender=send, db=stack.db,
                                      now_fn=lambda: stack.clock["now"])
    free_tasks.setup(stack.db, executor=executor, sender=send)

    async def planner(**kwargs):
        raw = {"trigger": {"kind": "interval", "every": 120, "until": base + 360,
                           "misfire": "skip"}, "limits": {"max_runs": 3},
               "steps": [{"action": "deliver", "text": "Пора гулять"}]}
        if explicit_start:
            raw["starts_at"] = base + 120
        return shop_task_plan.validate_plan(raw, allowed_tools=set(), now=base).plan

    stack.service.set_task_planner(planner)
    try:
        await _feed(stack, _message("/shop", BUYER, 40), 40)
        window = _last_sent(stack)["message_id"]
        for number, prefix in enumerate(("sp:p:task", "sp:start:task:"), 41):
            card = _last_sent(stack) if number == 41 else _last_edit(stack)
            data = next(value for value in _data(card) if value.startswith(prefix))
            await _feed_callback(stack, _callback(data, BUYER, window), number)
        draft = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert draft.stage == "awaiting_description"
        message = _message(text, BUYER, window + 3)
        await _feed(stack, message, 43)
        await _feed(stack, message, 43)
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh.token == draft.token and fresh.description == text
        assert fresh.stage == "preview" and llm.l1_calls == 1
        assert "l2_writer" not in llm.steps
        assert "БЕСПЛАТНОЕ ПОРУЧЕНИЕ" in _prompt_text(llm)
        assert "≈ 3 запуска" in _last_edit(stack)["text"]
        assert not stack.session.invoices and not stack.orders.store.list_by_user(BUYER)
        assert not (await (await stack.db.db.execute("SELECT 1 FROM action_directives")).fetchone())
        confirm = next(v for v in _data(_last_edit(stack)) if v.startswith("sp:c:"))
        await _feed_callback(stack, _callback(confirm, BUYER, fresh.session_message_id), 44)
        invoice, = stack.session.invoices
        order, = stack.orders.store.list_by_user(BUYER)
        assert order.status is OrderStatus.AWAITING_PAYMENT
        paid = await stack.service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=DEFAULT_CHAT, currency="XTR",
            total_amount=invoice["amount"], invoice_payload=invoice["payload"],
            charge_id="simulated-charge", paid_at=stack.now, now=stack.now)
        assert paid.enqueued
        stack.advance(121)
        stack.now = datetime.fromtimestamp(base + 121, timezone.utc)
        await stack.run_shop_worker()
        directive, = await md.list_by_order(stack.db, order.order_id)
        assert directive.next_due_at == base + 120
        assert directive.trigger["until"] == base + 360
        runner = md.DirectiveRunner(stack.db, executor=executor,
                                    settlement=stack.worker.settle_directive)
        for offset, expected in [(121, 1), (239, 1), (240, 2), (360, 3), (481, 3)]:
            stack.clock["now"] = base + offset
            await runner.run_due(now=base + offset)
            assert sum(m["text"] == "Пора гулять" for m in stack.session.messages) == expected
            assert stack.orders.store.get(order.order_id).status is (
                OrderStatus.DELIVERED if expected == 3 else OrderStatus.EXECUTING)
    finally:
        free_tasks.reset()
        await stack.close()


@pytest.mark.asyncio
async def test_independent_free_request_then_cancel_draft(tmp_path):
    from services import free_tasks, managed_directives as md

    stack = await _stack(tmp_path)
    llm = _FakeL1(plans=[
        _plan(request_kind="ordinary", service_params={"relation": "new"},
              free_task={"needed": True, "kind": "message", "text": "Привет!"}),
        _plan(request_kind="managed_service", service_id="task",
              service_action="cancel", service_params={"relation": "continue"}),
    ])
    service = _wire_direct(stack, llm)
    service.free_task = free_tasks.submit_plan

    async def send(chat_id, body, reply_to):
        return await stack.bot.send_message(chat_id, body)

    free_tasks.setup(stack.db, executor=md.build_tool_executor(
        None, stack.bot, sender=send, db=stack.db), sender=send)
    try:
        draft = _create_draft()
        await _feed(stack, _message("А отдельно отправь привет", BUYER, 1010), 1010)
        assert any(m["text"] == "Привет!" for m in stack.session.messages)
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh.token == draft.token and fresh.stage == "awaiting_description"
        await _feed(stack, _message("Передумал, закрой оформление", BUYER, 1011), 1011)
        assert panel_handler._sessions.by_token_any(draft.token).stage == "cancelled"
        assert not stack.orders.store.list_by_user(BUYER)
    finally:
        free_tasks.reset()
        await stack.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('label,relation', [
    ('task', 'continue'), ('personality', 'continue'),
    ('personality', 'edit'), ('moderation', 'edit')])
async def test_task_replaced_during_planning_ignores_old_answer(
        tmp_path, label, relation):
    stack = await _stack(tmp_path)
    try:
        old = _create_draft()

        def replace_while_planning(messages):
            if label == 'moderation':
                old.description = 'Новая версия'
                panel_handler._sessions.save(old)
            else:
                _create_draft()
            return _plan(
                request_kind='managed_service', service_id=label,
                service_params={
                    'relation': relation,
                    'description': 'сокращённое описание'})

        llm = _FakeL1(replace_while_planning)
        _wire_direct(stack, llm)
        await _feed(stack, _message("Пришли прогноз завтра в полдень", BUYER, 1020), 1020)
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh.stage == "awaiting_description" and "l2_writer" not in llm.steps
        if label == 'moderation':
            assert fresh.token == old.token and fresh.description == 'Новая версия'
        else:
            assert fresh.token != old.token and not fresh.description
    finally:
        await stack.close()


def _prompt_text(llm, index=-1) -> str:
    """OCR-free read of the planner request: the L1 call is a list of messages."""
    return "\n".join(
        str(m.get("content") or "")
        for m in llm.l1_messages[index] if isinstance(m, dict))


# ---------------------------------------------------------------------------
# trigger/scope (deterministic state check, no model)
# ---------------------------------------------------------------------------
def test_pending_scope_is_owner_topic_and_stage_not_global_text():
    _reset_panel()
    _create_draft(stage="awaiting_description")
    own = _message("Через две минуты напомни", BUYER, 41)
    foreign = _message("Через две минуты напомни", FOREIGN, 42)
    command = _message("/shop", BUYER, 43)
    reply_other = _message(
        "ага", BUYER, 44,
        reply_to=Message(message_id=7, date=NOW,
                         chat=Chat(id=DEFAULT_CHAT, type="supergroup"),
                         from_user=User(id=FOREIGN, is_bot=False,
                                        first_name="F"),
                         text="чужое"))

    assert panel_handler.pending_input_trigger(own) == "pending_input"
    assert panel_handler.pending_input_trigger(foreign) is None
    assert panel_handler.pending_input_trigger(command) is None
    assert panel_handler.pending_input_trigger(reply_other) is None

    context = panel_handler.pending_input_context(DEFAULT_CHAT, BUYER)
    assert "услуга: task" in context
    assert panel_handler.pending_input_context(DEFAULT_CHAT, FOREIGN) == ""

    session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
    private = _message("на час", BUYER, 46, chat_id=PRIVATE_CHAT,
                       chat_type="private")
    group = _message("на час", BUYER, 47)
    # Plain text is never consumed before L1 — not even in a one-to-one chat,
    # because the same text can be an unrelated question.  The L1 decides.
    assert panel_handler._pending_session_accepts_text(private, session) is False
    assert panel_handler._pending_session_accepts_text(group, session) is False
    # An explicit reply to the live card still continues pre-L1.
    assert panel_handler._pending_session_accepts_text(
        _message("на час", BUYER, 48,
                 reply_to=_bot_message(1002)), session) is True

    session.stage = "awaiting_edit_duration"
    panel_handler._sessions.save(session)
    assert panel_handler._pending_session_accepts_text(private, session) is False
    assert panel_handler._pending_session_accepts_text(group, session) is False
    assert panel_handler.pending_input_trigger(
        _message("на два часа", BUYER, 49)) == "pending_input"

    session.stage = "awaiting_image"
    panel_handler._sessions.save(session)
    assert panel_handler._pending_session_accepts_text(
        _message("", BUYER, 50), session) is False
    assert panel_handler.pending_input_trigger(
        _message("опиши словами", BUYER, 51)) == "pending_input"

    # A closed / non-continuable draft is not a pending input.
    session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
    session.stage = "preview"
    panel_handler._sessions.save(session)
    assert panel_handler.pending_input_trigger(own) is None
    assert panel_handler.pending_input_context(DEFAULT_CHAT, BUYER) == ""


def test_forum_topic_is_part_of_the_session_scope():
    _reset_panel()
    _create_draft(stage="awaiting_description", thread_id=TOPIC_A)
    same_topic = _message("Через две минуты напомни", BUYER, 61,
                          thread_id=TOPIC_A)
    other_topic = _message("Через две минуты напомни", BUYER, 62,
                           thread_id=TOPIC_B)
    no_topic = _message("Через две минуты напомни", BUYER, 63)

    assert panel_handler.pending_input_trigger(same_topic) == "pending_input"
    assert panel_handler.pending_input_trigger(other_topic) is None
    assert panel_handler.pending_input_trigger(no_topic) is None
    assert "услуга: task" in panel_handler.pending_input_context(
        DEFAULT_CHAT, BUYER, thread_id=TOPIC_A)
    assert panel_handler.pending_input_context(
        DEFAULT_CHAT, BUYER, thread_id=TOPIC_B) == ""
    assert panel_handler.pending_input_context(DEFAULT_CHAT, BUYER) == ""

    session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
    assert panel_handler._pending_session_accepts_text(
        same_topic, session) is False   # plain text goes to L1
    assert panel_handler._pending_session_accepts_text(
        other_topic, session) is False
    assert panel_handler._pending_session_accepts_text(
        _message("ответ", BUYER, 64, thread_id=TOPIC_A,
                 reply_to=_bot_message(1002, thread_id=TOPIC_A)),
        session) is True


# ---------------------------------------------------------------------------
# private chat: plain text reaches L1, which decides
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_private_plain_message_continues_via_l1_once(tmp_path):
    stack = await _stack(tmp_path)
    text = "Через две минуты напомни проверить чайник"
    llm = _FakeL1(_managed_task_continue(text))
    _wire_direct(stack, llm)
    try:
        session = _create_draft(chat_id=PRIVATE_CHAT, user_id=PRIVATE_CHAT)
        token = session.token
        message = _message(text, PRIVATE_CHAT, 201, chat_id=PRIVATE_CHAT,
                           chat_type="private")
        await _feed(stack, message, 201)

        fresh = panel_handler._sessions.get(PRIVATE_CHAT, PRIVATE_CHAT)
        assert fresh is not None
        assert fresh.token == token, "a second draft replaced the open one"
        assert fresh.stage == "preview"
        assert fresh.description == text
        assert llm.l1_calls == 1
        assert "ОТКРЫТОЕ ОФОРМЛЕНИЕ" in _prompt_text(llm)
        assert "услуга: task" in _prompt_text(llm)

        # Re-delivering the same Telegram update is idempotent: the draft is
        # already past the awaiting stage, so no second L1 turn/order.
        await _feed(stack, message, 201)
        assert llm.l1_calls == 1
        assert panel_handler._sessions.get(
            PRIVATE_CHAT, PRIVATE_CHAT).token == token
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_private_unrelated_text_is_not_persisted_as_draft(tmp_path):
    stack = await _stack(tmp_path)
    # The existing L1 classifies an ordinary question as unrelated chat.  The
    # panel must not have stored the text before that decision.
    llm = _FakeL1(_plan(action="silent", request_kind="ordinary"))
    _wire_direct(stack, llm)
    try:
        session = _create_draft(chat_id=PRIVATE_CHAT, user_id=PRIVATE_CHAT)
        token = session.token
        await _feed(stack, _message(
            "как сам вообще?", PRIVATE_CHAT, 211, chat_id=PRIVATE_CHAT,
            chat_type="private"), 211)

        fresh = panel_handler._sessions.get(PRIVATE_CHAT, PRIVATE_CHAT)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_description"
        assert fresh.description == ""
        assert llm.l1_calls == 1, "the ambiguous text still reached L1"
    finally:
        await stack.close()
        _reset_panel()


# ---------------------------------------------------------------------------
# group chat: plain text reaches the existing L1 and continues once
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_group_plain_message_continues_via_l1_once(tmp_path):
    stack = await _stack(tmp_path)
    text = "Через две минуты напомни проверить чайник"
    llm = _FakeL1(_managed_task_continue(text))
    _wire_direct(stack, llm)
    try:
        session = _create_draft()
        token = session.token
        message = _message(text, BUYER, 301)
        await _feed(stack, message, 301)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None
        assert fresh.token == token, "the open draft was replaced"
        assert fresh.stage == "preview"
        assert fresh.description == text
        assert panel.session_task_plan(fresh) is not None
        assert llm.l1_calls == 1
        assert "ОТКРЫТОЕ ОФОРМЛЕНИЕ" in _prompt_text(llm)
        assert "услуга: task" in _prompt_text(llm)

        # Re-delivering the same Telegram update is idempotent.
        await _feed(stack, message, 301)
        assert llm.l1_calls == 1
        assert panel_handler._sessions.get(
            DEFAULT_CHAT, BUYER).token == token
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_group_unrelated_plain_text_preserves_the_draft(tmp_path):
    stack = await _stack(tmp_path)
    llm = _FakeL1(_plan(action="silent", request_kind="ordinary"))
    _wire_direct(stack, llm)
    try:
        session = _create_draft()
        token = session.token
        await _feed(stack, _message("как сам вообще?", BUYER, 311), 311)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_description"
        assert fresh.description == ""
        assert llm.l1_calls == 1, "the ambiguous text still reached L1"
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_group_foreign_participant_text_is_not_captured(tmp_path):
    stack = await _stack(tmp_path)
    llm = _FakeL1(_managed_task_continue("чужое"))
    _wire_direct(stack, llm)
    try:
        session = _create_draft()
        token = session.token
        await _feed(stack, _message("Мне тоже напомни", FOREIGN, 321), 321)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_description"
        assert fresh.description == ""
        assert panel_handler._sessions.get(DEFAULT_CHAT, FOREIGN) is None
        assert llm.l1_calls == 0, "a foreign participant is not the draft owner"
    finally:
        await stack.close()
        _reset_panel()


# ---------------------------------------------------------------------------
# forum topics: same author in another topic cannot resume the draft
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_foreign_topic_plain_text_does_not_resume_the_draft(tmp_path):
    stack = await _stack(tmp_path)
    # Unaddressed text in another topic is ordinary chat: it must not reach the
    # L1 as a pending answer and must not touch the topic-A draft.
    llm = _FakeL1(_managed_task_continue("чужое"))
    _wire_direct(stack, llm)
    try:
        session = _create_draft(thread_id=TOPIC_A)
        token = session.token
        await _feed(stack, _message("Через две минуты напомни", BUYER, 331,
                                    thread_id=TOPIC_B), 331)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_description"
        assert fresh.description == ""
        assert fresh.thread_id == TOPIC_A
        assert llm.l1_calls == 0
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_addressed_foreign_topic_continue_cannot_mutate_the_draft(
        tmp_path):
    stack = await _stack(tmp_path)
    try:
        session = _create_draft(thread_id=TOPIC_A)
        token = session.token
        plan = L1Plan(
            action="reply", request_kind=REQUEST_KIND_MANAGED_SERVICE,
            request_kind_source=REQUEST_KIND_SOURCE_LLM, service_id="task",
            service_params=ServiceParams(
                description="чужой текст", duration_seconds=0,
                relation="continue"))
        message = _message("бот, продолжи оформление", BUYER, 341,
                           thread_id=TOPIC_B)
        await panel_handler.execute_service_request(plan, message)

        original = panel_handler._sessions.by_token_any(token)
        assert original is not None
        assert original.description == "", "topic-A draft was overwritten"
        assert original.thread_id == TOPIC_A
        active = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert active is not None and active.token != token
        assert active.thread_id == TOPIC_B
    finally:
        await stack.close()
        _reset_panel()


# ---------------------------------------------------------------------------
# clarification and edit stages continue through the same L1 decision
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_clarification_plain_answer_continues_the_same_draft(tmp_path):
    stack = await _stack(tmp_path)
    base = "Напомни проверить чайник"
    llm = _FakeL1(_managed_task_continue("через два часа"))
    _wire_direct(stack, llm)
    try:
        session = _create_draft(stage="awaiting_clarification",
                                description=base)
        token = session.token
        await _feed(stack, _message("через два часа", BUYER, 351), 351)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "preview"
        assert base in fresh.description
        assert "через два часа" in fresh.description
        assert panel.session_task_plan(fresh) is not None
        assert llm.l1_calls == 1
        assert "ответить на уточняющий вопрос" in _prompt_text(llm)
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_edit_stage_plain_correction_keeps_the_same_checkout(tmp_path):
    """Real Dispatcher + real moderation intake: a plain correction edits the
    open preview instead of becoming a new request."""
    stack = await _stack(tmp_path, values=moderation_values())
    intake = make_intake(stack, payload=[
        json.dumps({
            "capability": "mute", "duration_seconds": 3600,
            "target_ref": "reply", "target_mention": "U",
            "needs_clarification": False}),
        json.dumps({
            "capability": "kick", "duration_seconds": None,
            "target_ref": "reply", "target_mention": "U",
            "needs_clarification": False}),
    ])
    llm = _FakeL1(plans=[
        _admin_plan("mute", description="мут Target на 1 час"),
        _admin_plan("kick", relation="edit",
                    description="лучше просто исключи его"),
    ])
    _wire_direct(stack, llm)
    try:
        target = _message("сообщение цели", FOREIGN, 300)
        start = _message("бот, мут Target на 1 час", BUYER, 361,
                         reply_to=target)
        await _feed(stack, start, 361)

        session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert session is not None
        token = session.token
        assert session.stage == "intake_preview"
        assert session.intake_session_id
        stored = stack.intake_store.session(session.intake_session_id)
        assert stored is not None
        assert stored.intent["capability"] == "mute"

        # The user chose "Изменить действие" in the existing panel.  The next
        # ordinary message (no reply, no address) is the answer to that prompt.
        session.stage = "awaiting_edit_action"
        panel_handler._sessions.save(session)
        await _feed(stack, _message("лучше просто исключи его", BUYER, 362),
                    362)

        same = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert same is not None and same.token == token
        assert same.stage == "intake_preview"
        edited = stack.intake_store.session(same.intake_session_id)
        assert edited.intent["capability"] == "kick"
        # The verified addressee survives the correction.
        assert edited.intent["params"]["target_user_id"] == FOREIGN
        assert llm.l1_calls == 2
        assert "ОТКРЫТОЕ ОФОРМЛЕНИЕ" in _prompt_text(llm, index=1)
        assert "изменить действие оформления" in _prompt_text(llm, index=1)
        assert intake is not None
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_reply_to_live_card_still_continues_without_l1(tmp_path):
    stack = await _stack(tmp_path)
    llm = _FakeL1(_managed_task_continue("не должен вызываться"))
    _wire_direct(stack, llm)
    try:
        session = _create_draft()
        token = session.token
        text = "Через две минуты напомни проверить чайник"
        reply = _bot_message(1002, bot_id=stack.bot.id)
        await _feed(stack, _message(text, BUYER, 371, reply_to=reply), 371)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == token
        assert fresh.description == text
        assert llm.l1_calls == 0, "an explicit reply is pre-L1 state"
    finally:
        await stack.close()
        _reset_panel()


# ---------------------------------------------------------------------------
# F1: personality vote — plain and reply text share the content confirmation
# ---------------------------------------------------------------------------
async def _assert_content_confirmed(stack, token):
    session = panel_handler._sessions.by_token_any(token)
    assert session is not None
    assert session.stage == "awaiting_duration"
    assert session.content_confirmed is True
    assert "ТЕСТОВЫЙ" not in str(session.description or "")
    assert stack.orders.store.list_by_user(BUYER) == [], \
        "Да must not buy anything"
    answers = [item.get("text", "") for item in stack.session.callback_answers]
    assert not any("изменилось" in item or "устарело" in item
                   for item in answers), answers


async def _press_content_yes(stack, token, *, message_id=1002,
                             thread_id=None, update_id=500):
    await _feed_callback(
        stack, _callback(f"sp:cc:{token}", BUYER, message_id,
                         thread_id=thread_id), update_id)


@pytest.mark.asyncio
async def test_personality_vote_plain_answer_confirms_content_then_yes(
        tmp_path):
    stack = await _stack(tmp_path)
    text = "доброжелательный библиотекарь"
    llm = _FakeL1(_managed_personality_continue(text))
    _wire_direct(stack, llm)
    try:
        session = _content_draft()
        token = session.token
        await _feed(stack, _message(text, BUYER, 401), 401)

        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == text
        assert fresh.content_required is True
        assert fresh.content_confirmed is False
        assert not fresh.intake_session_id, "commerce started before Да"
        assert llm.l1_calls == 1
        assert "услуга: personality_vote" in _prompt_text(llm)

        await _press_content_yes(stack, token)
        await _assert_content_confirmed(stack, token)
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_personality_vote_plan_label_binds_the_open_vote_draft(tmp_path):
    """The post-L1 executor binds ``relation=continue`` to the open vote draft.

    The vote way has no separate natural-start id; the existing open draft is
    the authoritative target, so the same content confirmation is used even
    when the plan names the product directly.
    """
    stack = await _stack(tmp_path)
    text = "доброжелательный библиотекарь"
    _wire_direct(stack, _FakeL1(_plan(action="silent")))
    try:
        session = _content_draft()
        plan = L1Plan(
            action="reply", request_kind=REQUEST_KIND_MANAGED_SERVICE,
            request_kind_source=REQUEST_KIND_SOURCE_LLM,
            service_id="personality_vote",
            service_params=ServiceParams(
                description=text, duration_seconds=0, relation="continue"))
        await panel_handler.execute_service_request(
            plan, _message(text, BUYER, 405))
        fresh = panel_handler._sessions.by_token_any(session.token)
        assert fresh is not None
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == text
        assert not fresh.intake_session_id
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_personality_vote_reply_confirms_content_then_yes(tmp_path):
    stack = await _stack(tmp_path)
    text = "доброжелательный библиотекарь"
    llm = _FakeL1(_managed_personality_continue("не должен вызываться"))
    _wire_direct(stack, llm)
    try:
        session = _content_draft()
        token = session.token
        reply = _bot_message(session.session_message_id or 1002,
                             bot_id=stack.bot.id)
        await _feed(stack, _message(text, BUYER, 411, reply_to=reply), 411)

        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == text
        assert not fresh.intake_session_id
        assert llm.l1_calls == 0, "reply is consumed pre-L1"

        await _press_content_yes(stack, token, update_id=511)
        await _assert_content_confirmed(stack, token)
    finally:
        await stack.close()
        _reset_panel()


# ---------------------------------------------------------------------------
# F2: forum topics — durable intake recovery and consumers stay in the topic
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_topic_a_intake_is_not_recovered_from_topic_b(tmp_path):
    stack = await _stack(tmp_path)
    intake = make_intake(stack)
    assert _durable_intake(stack.intake_store, session_id="intake-topic-a",
                           product="moderation", thread_id=TOPIC_A)
    source_before = stack.intake_store.session("intake-topic-a")
    assert source_before is not None
    assert source_before.thread_id == TOPIC_A
    original = _create_draft(
        product=ProductKey.MODERATION, stage="awaiting_description",
        thread_id=TOPIC_A)
    original_token = original.token
    llm = _FakeL1(_admin_plan("mute", relation="continue",
                              description="мут на час"))
    _wire_direct(stack, llm)
    try:
        assert intake.latest_open_session(
            user_id=BUYER, chat_id=DEFAULT_CHAT, product_key="moderation",
            thread_id=TOPIC_B) is None
        assert intake.latest_open_session(
            user_id=BUYER, chat_id=DEFAULT_CHAT, product_key="moderation",
            thread_id=TOPIC_A).session_id == "intake-topic-a"
        # A different topic still addresses the bot explicitly, so the turn
        # reaches the real post-L1 executor but must not revive topic A.
        await _feed(stack, _message(
            f"@{BOT_USERNAME} продолжи оформление", BUYER, 421,
            thread_id=TOPIC_B), 421)

        superseded = panel_handler._sessions.by_token_any(original_token)
        assert superseded is not None and superseded.superseded is True
        active = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert active is not None and active.token != original_token
        assert active.thread_id == TOPIC_B
        assert active.intake_session_id != "intake-topic-a"
        recovered = intake.latest_open_session(
            user_id=BUYER, chat_id=DEFAULT_CHAT, product_key="moderation",
            thread_id=TOPIC_B)
        assert recovered is not None
        assert recovered.session_id != "intake-topic-a"
        assert recovered.thread_id == TOPIC_B

        source_after = stack.intake_store.session("intake-topic-a")
        assert source_after.state == source_before.state
        assert source_after.revision == source_before.revision
        assert source_after.updated_at == source_before.updated_at
        assert source_after.thread_id == TOPIC_A
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_topic_b_draft_does_not_consume_topic_a_intake(tmp_path):
    stack = await _stack(tmp_path)
    make_intake(stack, payload=[json.dumps({
        "capability": "mute", "duration_seconds": None,
        "target_ref": "reply", "target_mention": "",
        "needs_clarification": False})])
    assert _durable_intake(stack.intake_store, session_id="intake-topic-a",
                           product="moderation", thread_id=TOPIC_A)
    source_before = stack.intake_store.session("intake-topic-a")
    session = _create_draft(
        product=ProductKey.MODERATION, stage="awaiting_description",
        thread_id=TOPIC_B, intake_session_id="intake-topic-a")
    session.reply_target = {
        "user_id": FOREIGN, "username": "target", "name": "Target",
        "message_id": 300, "is_bot": False}
    panel_handler._sessions.save(session)
    token = session.token
    llm = _FakeL1(_managed_task_continue("не должен вызываться"))
    _wire_direct(stack, llm)
    try:
        reply = _bot_message(session.session_message_id or 1002,
                             thread_id=TOPIC_B, bot_id=stack.bot.id)
        await _feed(stack, _message(
            "мут на час", BUYER, 431, thread_id=TOPIC_B,
            reply_to=reply), 431)

        current = panel_handler._sessions.by_token_any(token)
        assert current is not None
        assert current.intake_session_id != "intake-topic-a"
        source_after = stack.intake_store.session("intake-topic-a")
        assert source_after.state == source_before.state
        assert source_after.revision == source_before.revision
        assert source_after.updated_at == source_before.updated_at
        assert source_after.thread_id == TOPIC_A
        if current.intake_session_id:
            bound = stack.intake_store.session(current.intake_session_id)
            assert bound is not None and bound.thread_id == TOPIC_B
        assert llm.l1_calls == 0, "the reply stayed on the panel consumer"
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_non_forum_scope_keeps_empty_thread_and_recovers(tmp_path):
    stack = await _stack(tmp_path)
    intake = make_intake(stack)
    try:
        assert _durable_intake(stack.intake_store, session_id="intake-no-topic",
                               product="moderation", thread_id=None)
        found = intake.latest_open_session(
            user_id=BUYER, chat_id=DEFAULT_CHAT, product_key="moderation",
            thread_id=None)
        assert found is not None and found.session_id == "intake-no-topic"
        assert found.thread_id is None
        assert intake.latest_open_session(
            user_id=BUYER, chat_id=DEFAULT_CHAT, product_key="moderation",
            thread_id=TOPIC_A) is None
    finally:
        await stack.close()
        _reset_panel()


# ---------------------------------------------------------------------------
# F3 regression: TASK and parallel buyers keep their own checkouts
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_parallel_buyers_continue_only_their_own_drafts(tmp_path):
    stack = await _stack(tmp_path)
    second = 8101
    first_text = "Через две минуты напомни проверить чайник"
    second_text = "Через две минуты напомни проверить плиту"
    llm = _FakeL1(plans=[_managed_task_continue(first_text),
                         _managed_task_continue(second_text)])
    _wire_direct(stack, llm)
    try:
        first = _create_draft(thread_id=TOPIC_A)
        other = _create_draft(thread_id=TOPIC_A, user_id=second)
        await _feed(stack, _message(first_text, BUYER, 441,
                                    thread_id=TOPIC_A), 441)
        await _feed(stack, _message(second_text, second, 442,
                                    thread_id=TOPIC_A), 442)

        first_after = panel_handler._sessions.by_token_any(first.token)
        second_after = panel_handler._sessions.by_token_any(other.token)
        assert first_after is not None and second_after is not None
        assert first_after.token == first.token
        assert second_after.token == other.token
        assert first_after.description == first_text
        assert second_after.description == second_text
        assert first_after.stage == "preview"
        assert second_after.stage == "preview"
        assert llm.l1_calls == 2
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_task_plain_input_still_uses_the_common_consumer(tmp_path):
    """Products without content_required keep their previous continuation."""
    stack = await _stack(tmp_path)
    text = "Через две минуты напомни проверить чайник"
    llm = _FakeL1(_managed_task_continue(text))
    _wire_direct(stack, llm)
    try:
        session = _create_draft(stage="awaiting_description")
        await _feed(stack, _message(text, BUYER, 451), 451)
        fresh = panel_handler._sessions.by_token_any(session.token)
        assert fresh is not None and fresh.token == session.token
        assert fresh.stage == "preview"
        assert fresh.description == text
        assert llm.l1_calls == 1
    finally:
        await stack.close()
        _reset_panel()


# ---------------------------------------------------------------------------
# B4 round-3: group-origin draft continued by plain DM through real Direct
# ---------------------------------------------------------------------------
def _add_private_deliveries(session, *, extra=True):
    from datetime import timedelta as _td
    from services.shop_panel_store import WindowDelivery
    deadline = panel_handler._store_now() + _td(minutes=30)
    store = panel_handler._sessions
    panel_row = store.register_delivery(WindowDelivery(
        logical_window=panel_handler._session_logical(session),
        generation=1, state_version=1, purpose="owner_interactive",
        source_chat_id=DEFAULT_CHAT, source_thread_id=None,
        owner_user_id=BUYER, recipient_user_id=BUYER,
        recipient_role="buyer", transport="private",
        delivery_chat_id=BUYER, telegram_message_id=1001,
        expires_at=deadline, delete_due_at=deadline,
        cleanup_state="active"))
    if extra:
        store.register_delivery(WindowDelivery(
            logical_window=f"private:{BUYER}", generation=1, state_version=1,
            purpose="owner_interactive", source_chat_id=BUYER,
            source_thread_id=None, owner_user_id=BUYER,
            recipient_user_id=BUYER, recipient_role="buyer",
            transport="private", delivery_chat_id=BUYER,
            telegram_message_id=1002, expires_at=deadline,
            delete_due_at=deadline, cleanup_state="active"))
    return panel_row


@pytest.mark.asyncio
async def test_group_draft_plain_dm_with_two_private_windows_continues_via_direct(
        tmp_path):
    stack = await _stack(tmp_path)
    llm = _FakeL1(_managed_task_continue("Проверь чайник"))
    _wire_direct(stack, llm)
    try:
        session = _create_draft(product=ProductKey.TASK,
                                stage="awaiting_description")
        _add_private_deliveries(session, extra=True)
        dm = _message("Проверь чайник", BUYER, 950, chat_id=BUYER,
                      chat_type="private")
        assert panel_handler._source_chat_id(dm) == DEFAULT_CHAT
        assert panel_handler.pending_input_trigger(dm, "Проверь чайник") == \
            "pending_input"
        assert "услуга: task" in panel_handler.pending_input_context(
            BUYER, BUYER)
        await _feed(stack, dm, 950)
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == session.token
        assert fresh.description == "Проверь чайник"
        assert fresh.stage == "preview"
        assert llm.l1_calls == 1
        prompt = _prompt_text(llm)
        assert "ОТКРЫТОЕ ОФОРМЛЕНИЕ" in prompt
        assert "услуга: task" in prompt
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_plain_dm_unrelated_l1_leaves_draft_unchanged(tmp_path):
    stack = await _stack(tmp_path)
    llm = _FakeL1(_plan(action="reply", request_kind="ordinary",
                        service_params={"relation": "new"}))
    _wire_direct(stack, llm)
    try:
        session = _create_draft(product=ProductKey.TASK,
                                stage="awaiting_description")
        _add_private_deliveries(session, extra=True)
        await _feed(stack, _message("как сам вообще?", BUYER, 951,
                                    chat_id=BUYER, chat_type="private"), 951)
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == session.token
        assert fresh.stage == "awaiting_description"
        assert fresh.description == ""
        assert llm.l1_calls == 1
        # A different buyer's DM cannot read or bind this draft.
        other = _message("чужое сообщение", FOREIGN, 952, chat_id=FOREIGN,
                         chat_type="private")
        assert panel_handler.pending_input_trigger(other) is None
        assert panel_handler.pending_input_context(FOREIGN, FOREIGN) == ""
    finally:
        await stack.close()
        _reset_panel()
