"""rev191 focused regressions: reply routing and service-context boundary.

Live evidence (Test chat, 2026-12-07 16:09-16:30 UTC):

* an ordinary reply to a bot/panel prompt was consumed by the pre-L1 pending
  hook; when the panel edit did not deliver a visible answer the turn stayed
  silent (msg863);
* a reply to an old bot message did not produce DIRECT_TRIGGER at all when the
  update carried no usable bot author (msg866);
* an ordinary answer referenced an open pending moderation action (msg875).

These tests use the real panel handler/pending store and the real Direct
trigger classifier.  Only the model/LLM and Telegram transport are simulated.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from aiogram.dispatcher.event.bases import SkipHandler

from handlers import direct_chat as direct_handler
from handlers import shop_panel as panel_handler
from services import chat_prompts as cp
from services import prompt_registry as pr
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_moderation_intent import ReplyTarget
from tests.test_moderation_interaction_live_01 import (
    _make_tiered_stack,
    _payload,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    FakeMessage,
    _INTAKE_STORES,
    make_intake,
)
from tests.test_shop_natural_purchase import make_service_plan


@pytest.fixture(autouse=True)
def _isolate_panel_state():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


def _target() -> ReplyTarget:
    return ReplyTarget(user_id=5005, username="light34",
                       name="LightNight34", message_id=301)


def _seed_panel_session(*, stage: str, intake_session_id: str = "",
                        panel_message_id: int = 862):
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.MODERATION,
        duration_seconds=120, stage=stage,
        panel_message_id=panel_message_id)
    session.session_message_id = panel_message_id
    session.intake_session_id = intake_session_id
    return session


@pytest.fixture(autouse=True)
def _isolate_direct(monkeypatch):
    old_service = direct_handler._service
    old_bot_id = direct_handler._bot_id
    yield
    direct_handler._service = old_service
    direct_handler._bot_id = old_bot_id


@pytest.mark.asyncio
async def test_failed_panel_delivery_does_not_swallow_ordinary_reply():
    """A stale panel edit must return the turn to Direct, not silence it."""
    stack = _make_tiered_stack()
    make_intake(stack, payload=[_payload("mute", 120)])
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.MODERATION,
        duration_seconds=120, stage="awaiting_description",
        panel_message_id=862)
    session.session_message_id = 862

    async def unavailable_edit(**_kwargs):
        raise RuntimeError("message can't be edited")

    async def unavailable_send(**_kwargs):
        raise RuntimeError("chat is unavailable")

    stack.bot.edit_message_text = unavailable_edit
    stack.bot.send_message = unavailable_send
    prompt = FakeMessage("уточняющий вопрос", user_id=42, message_id=862)
    prompt.from_user.is_bot = True
    ordinary = FakeMessage("как сам?", bot=stack.bot, message_id=863,
                           reply_to_message=prompt)

    handled = await panel_handler.try_pending_session(
        stack.bot, ordinary, "как сам?")
    # False is the contract that lets Direct answer the ordinary question.
    assert handled is False
    # The draft itself is preserved for a genuine later answer.
    assert panel_handler._sessions.get(CHAT, BUYER) is not None


@pytest.mark.asyncio
async def test_known_bot_output_reply_triggers_direct():
    """A reply to a durable bot output is an explicit reply-to-bot intent."""

    class LedgerDB:
        async def get_bot_output_by_tg(self, chat_id, tg_message_id):
            if (int(chat_id), int(tg_message_id)) == (CHAT, 853):
                return {"output_id": 1, "tg_message_id": 853}
            return None

    direct_handler._bot_id = 4242
    direct_handler._service = SimpleNamespace(db=LedgerDB())

    old_panel = FakeMessage("старая карточка", user_id=777, message_id=853)
    # A foreign/missing bot author is exactly the live case: the update does
    # not identify this bot, but the durable ledger does.
    old_panel.from_user.is_bot = True
    reply = FakeMessage("@NoSuchUser_zzz", bot=old_panel, message_id=866,
                        reply_to_message=old_panel)
    assert await direct_handler._known_bot_reply(reply) is True
    assert direct_handler._direct_trigger_type(
        reply, known_bot_reply=True) == "reply_to_bot"

    # A reply to an unknown message is not promoted by the ledger.
    unknown = FakeMessage("старое", user_id=777, message_id=999)
    unknown.from_user.is_bot = True
    other = FakeMessage("@NoSuchUser_zzz", bot=unknown, message_id=867,
                        reply_to_message=unknown)
    assert await direct_handler._known_bot_reply(other) is False

    # The ordinary author check still wins without the ledger.
    own = FakeMessage("своя карточка", user_id=4242, message_id=854)
    own.from_user.is_bot = True
    own_reply = FakeMessage("как сам?", bot=own, message_id=868,
                            reply_to_message=own)
    assert await direct_handler._known_bot_reply(own_reply) is True


def test_writer_prompt_has_service_context_boundary():
    """The final-text Writer must not resume an unrelated service panel."""
    assert cp.PREV_DIRECT_VERBALIZER_REV191 == (
        cp.PREV_DIRECT_VERBALIZER_SC17 + "\n\n"
        + cp._VERBALIZER_COVERAGE_COUNTS_SC17)
    assert cp.DIRECT_VERBALIZER_SYSTEM_PROMPT == (
        cp.PREV_DIRECT_VERBALIZER_REV191 + "\n\n"
        + cp._VERBALIZER_SERVICE_CONTEXT_BOUNDARY)
    boundary = cp._VERBALIZER_SERVICE_CONTEXT_BOUNDARY
    assert "служебн" in boundary.casefold()
    assert "не упоминай" in boundary
    assert "не продолжай" in boundary
    assert pr.factory_text("direct.base.l2_writer") == \
        cp.DIRECT_VERBALIZER_SYSTEM_PROMPT
    assert pr.sha12(cp.DIRECT_VERBALIZER_SYSTEM_PROMPT) == \
        "0de153f1c652"


@pytest.mark.asyncio
async def test_undelivered_edit_propagates_skip_not_silent():
    """The real router handler must not mark an undelivered edit handled."""
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[
        _payload("mute", 120),
        json.dumps({"duration_seconds": 3600,
                    "needs_clarification": False}),
    ])
    created = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="мут LightNight34 на 2 минуты", reply=_target())
    assert created.session_id
    _seed_panel_session(stage="awaiting_edit_duration",
                        intake_session_id=created.session_id)

    async def unavailable(**_kwargs):
        raise RuntimeError("telegram unavailable")

    stack.bot.edit_message_text = unavailable
    stack.bot.send_message = unavailable
    message = FakeMessage("на час", bot=stack.bot, message_id=869)

    # A non-reply correction reaches the editor through the L1 relation route;
    # the pre-L1 router no longer consumes arbitrary text.
    handled = await panel_handler.execute_service_request(
        make_service_plan("moderation", description="на час",
                          duration_seconds=3600, relation="edit"), message)
    assert handled is False
    # The edit parser really ran; the failure is the undelivered panel update.
    assert len(intake._llm.calls) >= 2
    assert panel_handler._sessions.get(CHAT, BUYER) is not None


@pytest.mark.asyncio
async def test_undelivered_description_propagates_skip_not_silent():
    """The real router handler must not swallow an undelivered description."""
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[_payload("mute", 120)])
    _seed_panel_session(stage="awaiting_description")
    prompt = FakeMessage("уточняющий вопрос", user_id=42, message_id=862)
    prompt.from_user.is_bot = True
    message = FakeMessage("как сам?", bot=stack.bot, message_id=863,
                          reply_to_message=prompt)

    async def unavailable(**_kwargs):
        raise RuntimeError("telegram unavailable")

    stack.bot.edit_message_text = unavailable
    stack.bot.send_message = unavailable

    with pytest.raises(SkipHandler):
        await panel_handler.shop_panel_pending_input(message)
    assert intake._llm.calls
    assert panel_handler._sessions.get(CHAT, BUYER) is not None


@pytest.mark.asyncio
async def test_undelivered_clarification_propagates_skip_not_silent():
    """TASK clarification: real recompile, failed panel delivery, no silence."""
    stack = _make_tiered_stack()
    planner_calls: list[str] = []

    async def planner(*, order, text):
        planner_calls.append(str(text))
        return {"trigger": {"kind": "once"}}

    stack.service.set_task_planner(planner)
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.TASK,
        duration_seconds=120, stage="awaiting_clarification",
        panel_message_id=862)
    session.session_message_id = 862
    session.description = "напомни мне проверить отчёт"
    prompt = FakeMessage("уточняющий вопрос", user_id=42, message_id=862)
    prompt.from_user.is_bot = True
    message = FakeMessage("каждый день в 10", bot=stack.bot, message_id=870,
                          reply_to_message=prompt)

    attempts: list[str] = []

    async def unavailable(**kwargs):
        attempts.append(str(kwargs.get("message_id") or kwargs.get("chat_id")))
        raise RuntimeError("telegram unavailable")

    stack.bot.edit_message_text = unavailable
    stack.bot.send_message = unavailable

    with pytest.raises(SkipHandler):
        await panel_handler.shop_panel_pending_input(message)
    # The real TASK recompile reached the planner and then the panel delivery.
    assert planner_calls, "clarification did not reach the task planner"
    assert attempts, "clarification did not reach the panel edit/send"
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == session.token
    assert still.stage == "awaiting_clarification"
    # Delivery failed, so nothing was duplicated or silently counted as sent.
    assert stack.bot.sent == []
    assert stack.bot.edited == []


@pytest.mark.asyncio
async def test_successful_edit_router_path_stays_handled():
    """A delivered edit still returns normally (no SkipHandler)."""
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[
        _payload("mute", 120),
        json.dumps({"duration_seconds": 3600,
                    "needs_clarification": False}),
    ])
    created = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="мут LightNight34 на 2 минуты", reply=_target())
    assert created.session_id
    _seed_panel_session(stage="awaiting_edit_duration",
                        intake_session_id=created.session_id)
    message = FakeMessage("на час", bot=stack.bot, message_id=869)

    assert await panel_handler.execute_service_request(
        make_service_plan("moderation", description="на час",
                          duration_seconds=3600, relation="edit"),
        message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    ephemeral = [item for item in stack.bot.sent
                 if item.get("ephemeral_message_parameters") is not None]
    assert ephemeral, "successful edit must render the personal card"
    assert all(item.get("ephemeral_message_parameters") is not None
               for item in stack.bot.sent), "personal card leaked publicly"
