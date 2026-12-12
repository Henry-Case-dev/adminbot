"""SHOP-NATIVE-PANEL-01 — обычный ввод продолжает открытое оформление.

Причина дефекта (retained evidence n3-late-confirm-plain): после вопроса
панели обычное сообщение покупателя без ``reply_to_message`` и упоминания не
доходило ни до панели (фильтр требовал reply), ни до L1 (Direct не видел
триггера), поэтому черновик оставался на месте.

Контракт исправления:
  * личный чат: единственный участник — покупатель, поэтому обычный текст
    однозначно продолжает вопрос панели (identity/chat/stage);
  * группа: обычный текст может быть и ответом, и посторонним разговором,
    поэтому он доходит до существующего L1, а не поглощается панелью;
  * чужой участник, команда и reply другому человеку не перехватываются.

Тесты гоняют настоящий ``Dispatcher`` и настоящие ``Update``/``Message``;
с fake-моделью проверяется маршрутизация (L1 — граница смысла), реальный
shop-checkout/сессии/рендер остаются продуктовыми.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from aiogram.types import Chat, Message, Update, User

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from tests.test_shop_acceptance_virtual_e2e import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    make_stack as _acceptance_stack,
)
from tests.support.vote_simulation import DEFAULT_TARGET

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
BOT_USERNAME = "adminbot"
BUYER = int(DEFAULT_BUYER)
FOREIGN = int(DEFAULT_TARGET)
PRIVATE_CHAT = 9001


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
             chat_type="supergroup", reply_to=None) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=int(chat_id), type=chat_type, title="Тестовая"),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{user_id}"),
        text=text, reply_to_message=reply_to)


async def _feed(stack, message, update_id):
    await stack.dispatcher.feed_update(
        stack.bot, Update(update_id=int(update_id), message=message))


async def _stack(tmp_path):
    stack = await _acceptance_stack(tmp_path)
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
                  user_id=BUYER, stage="awaiting_description"):
    session = panel_handler._sessions.create(
        chat_id=int(chat_id), user_id=int(user_id),
        product_key=product, duration_seconds=0, stage=stage,
        panel_message_id=1001, panel_message_from_bot=True)
    session.session_message_id = 1002
    panel_handler._sessions.save(session)
    return session


class _FakeL1:
    """Model boundary only: returns the structured plan selected by a test."""

    def __init__(self, plan: dict | None = None, *, text=None):
        self.plan = plan
        self.answer_text = text or "ок"
        self.l1_calls = 0
        self.steps: list[str] = []
        self.l1_messages: list = []

    def _plan_payload(self, messages):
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


def _managed_task_continue(text):
    return _plan(
        request_kind="managed_service", service_id="task",
        service_params={"description": text, "duration_seconds": 0,
                        "relation": "continue"})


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


# ---------------------------------------------------------------------------
# trigger scope (state check, no model)
# ---------------------------------------------------------------------------
def test_trigger_only_for_the_owner_with_an_open_draft():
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

    assert panel_handler.pending_input_trigger(own) == \
        "pending_input"
    assert panel_handler.pending_input_trigger(foreign) is None
    assert panel_handler.pending_input_trigger(command) is None
    assert panel_handler.pending_input_trigger(reply_other) is None
    assert panel_handler.pending_input_trigger(
        _message("привет", BUYER, 45)) == "pending_input"

    context = panel_handler.pending_input_context(DEFAULT_CHAT, BUYER)
    assert "услуга: task" in context
    assert panel_handler.pending_input_context(DEFAULT_CHAT, FOREIGN) == ""

    # Private chat is unambiguous for plain text and edit stages; a group is
    # left to L1 (the existing safeguard test covers the group refusal).
    session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
    private = _message("на час", BUYER, 46, chat_id=PRIVATE_CHAT,
                       chat_type="private")
    group = _message("на час", BUYER, 47)
    assert panel_handler._pending_session_accepts_text(private, session) is True
    assert panel_handler._pending_session_accepts_text(group, session) is False
    session.stage = "awaiting_edit_duration"
    panel_handler._sessions.save(session)
    assert panel_handler._pending_session_accepts_text(private, session) is True
    assert panel_handler._pending_session_accepts_text(group, session) is False
    session.stage = "awaiting_description"
    panel_handler._sessions.save(session)

    # A closed / non-continuable draft is not a pending input.
    session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
    session.stage = "preview"
    panel_handler._sessions.save(session)
    assert panel_handler.pending_input_trigger(own) is None
    assert panel_handler.pending_input_context(DEFAULT_CHAT, BUYER) == ""


# ---------------------------------------------------------------------------
# private chat: plain text is the unambiguous answer
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_private_plain_message_continues_the_same_draft(tmp_path):
    stack = await _stack(tmp_path)
    try:
        session = _create_draft(chat_id=PRIVATE_CHAT, user_id=PRIVATE_CHAT)
        token = session.token
        text = "Через две минуты напомни проверить чайник"
        await _feed(stack, _message(
            text, PRIVATE_CHAT, 201, chat_id=PRIVATE_CHAT,
            chat_type="private"), 201)

        fresh = panel_handler._sessions.get(PRIVATE_CHAT, PRIVATE_CHAT)
        assert fresh is not None
        assert fresh.token == token, "a second draft replaced the open one"
        assert fresh.stage in ("preview", "awaiting_content_confirm")
        assert fresh.description == text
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
        # The existing L1 got the open draft's current goal as DATA, so the
        # model can choose `relation=continue` by meaning (not print-matching).
        # The L1 context travels in the user message of the single planner
        # call; the canonical system prompt stays unchanged.
        prompt_text = "\n".join(
            str(m.get("content") or "") for msg in llm.l1_messages
            for m in msg if isinstance(m, dict))
        assert "ОТКРЫТОЕ ОФОРМЛЕНИЕ" in prompt_text
        assert "услуга: task" in prompt_text

        # Re-delivering the same Telegram update is idempotent: the draft is
        # already past the awaiting stage, so no second L1 turn/order.
        await _feed(stack, message, 301)
        assert llm.l1_calls == 1
        assert panel_handler._sessions.get(DEFAULT_CHAT, BUYER).token == token
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_group_unrelated_plain_text_preserves_the_draft(tmp_path):
    stack = await _stack(tmp_path)
    # Unrelated turn: L1 classifies ordinary chat (not the open task), so the
    # draft must be preserved.  The plan is valid (no retry/fallback).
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
    finally:
        await stack.close()
        _reset_panel()
