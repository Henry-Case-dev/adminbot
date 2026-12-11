"""F1 r3 — panel-level target-edit clarification keeps the target editor.

Live integration defect (Law 13 state transition): after a target-edit
clarification with a typed reason (``target_ambiguous`` /
``target_source_unavailable`` / ``target_unavailable``) the panel stored
``awaiting_edit_action``.  The next natural answer was then parsed as an
*action* change, and «Назад» cancels the draft — the clarification could only
be answered by cancelling and starting over.

These tests drive the real panel callbacks, the real draft store and the real
intake/handler session path (``shop_panel_callback`` /
``shop_panel_pending_input``); they do not call ``edit_field`` directly.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_votes import ShopVoteStore
from tests.test_shop_editable_preview_2026_12_04 import (
    _field_data,
    _stack,
    _target_message,
)
from tests.test_shop_moderation_intake import _FakeProfileService
from tests.test_moderation_natural_target_resolution import (
    MEMBER_ID,
    LightWorkerDb,
    _filler_rows,
    _member_row,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeBot,
    FakeCallback,
    FakeLLM,
    FakeMessage,
    _INTAKE_STORES,
)

PRIOR = 5005
OTHER = 6006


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


class TelegramForbiddenError(Exception):
    """Same class name the directory classifies as a permission failure."""


class _ForbiddenPanelBot(FakeBot):
    """Panel bot whose getChatMember is Forbidden for one participant."""

    def __init__(self, member_id):
        super().__init__()
        self.member_id = int(member_id)

    async def get_chat_member(self, chat_id, user_id):
        if int(user_id) == self.member_id:
            raise TelegramForbiddenError("Forbidden: bot is not a member")
        return await super().get_chat_member(chat_id, user_id)


def _wire(stack, *, edit_mention, db=None, aliases=None):
    """Replace the panel intake with a real one carrying directory seams."""

    def payload(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: target" in text:
            if "это она" in text:
                # The second answer relies on the real replied participant.
                return json.dumps({"target_mention": "",
                                   "needs_clarification": False})
            return json.dumps({"target_mention": edit_mention,
                               "needs_clarification": False})
        return json.dumps({"capability": "mute", "duration_seconds": 3600,
                           "target_ref": "reply",
                           "needs_clarification": False})

    store = ShopVoteStore(":memory:")
    _INTAKE_STORES.append(store)
    intake = ShopModerationIntake(
        store=store, service=stack.service, llm=FakeLLM(payload),
        now_fn=lambda: int(NOW.timestamp()), db=db, aliases=aliases)
    if db is not None:
        intake._profile_service = _FakeProfileService()
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    stack.intake = intake
    return intake


async def _open_target_editor(stack):
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview", session

    choose = FakeCallback(_field_data(stack.bot, "target"), bot=stack.bot)
    await panel_handler.shop_panel_callback(choose)
    assert session.stage == "awaiting_edit_target", session.stage
    return session


async def _send_edit(stack, text: str, *, user_id: int = OTHER,
                     name: str = "Алина", message_id: int = 88):
    message = FakeMessage(
        text, bot=stack.bot,
        reply_to_message=_target_message(
            user_id=user_id, username=f"u{user_id}", name=name,
            message_id=message_id))
    await panel_handler.shop_panel_pending_input(message)


async def _answer_with_reply_and_expect_preview(stack, session):
    await _send_edit(stack, "это она")
    assert session.stage == "intake_preview", session.stage
    assert f"У{OTHER}" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_ambiguous_target_edit_keeps_target_editor_and_continues():
    stack = _stack()
    _wire(stack, edit_mention="Тёзка",
          aliases={str(PRIOR): "Тёзка", str(OTHER): "Тёзка"})
    session = await _open_target_editor(stack)

    await _send_edit(stack, "нет, Тёзка")
    assert session.stage == "awaiting_edit_target", session.stage
    card = stack.bot.edited[-1]["text"].lower()
    assert "несколько участников" in card

    # The next natural answer (a reply to the intended participant) reaches
    # the target editor and produces a real preview, not an action change.
    await _answer_with_reply_and_expect_preview(stack, session)


@pytest.mark.asyncio
async def test_unread_catalog_target_edit_keeps_target_editor_and_continues():
    db = LightWorkerDb(
        _filler_rows() + [_member_row()],
        name_lookup_error=RuntimeError("catalog unread"))
    stack = _stack()
    _wire(stack, edit_mention="LightWorker", db=db)
    session = await _open_target_editor(stack)

    await _send_edit(stack, "нет, LightWorker")
    assert session.stage == "awaiting_edit_target", session.stage
    card = stack.bot.edited[-1]["text"].lower()
    assert "попробуй позже" in card
    assert "не в чате" not in card

    await _answer_with_reply_and_expect_preview(stack, session)


@pytest.mark.asyncio
async def test_forbidden_membership_target_edit_keeps_target_editor_and_continues():
    db = LightWorkerDb(_filler_rows() + [_member_row()])
    stack = _stack()
    _wire(stack, edit_mention="LightWorker", db=db)
    session = await _open_target_editor(stack)

    original_bot = stack.service.bot
    stack.service.bot = _ForbiddenPanelBot(MEMBER_ID)
    try:
        await _send_edit(stack, "нет, LightWorker")
    finally:
        stack.service.bot = original_bot

    assert session.stage == "awaiting_edit_target", session.stage
    card = stack.bot.edited[-1]["text"].lower()
    assert "попробуй позже" in card
    assert "не в чате" not in card

    await _answer_with_reply_and_expect_preview(stack, session)


@pytest.mark.asyncio
async def test_target_editor_prompt_allows_naming_without_reply():
    # Owner requirement: a reply is an alternative way to identify the new
    # participant, not the only one.  The visible prompt must say that a
    # nickname/@username/ID is equally accepted.
    stack = _stack()
    _wire(stack, edit_mention="LightWorker")
    await _open_target_editor(stack)
    card = stack.bot.edited[-1]["text"].lower()
    assert "@username" in card
    assert "id" in card
    assert "ответьте" in card
