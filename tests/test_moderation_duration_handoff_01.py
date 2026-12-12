"""MODERATION-DURATION-HANDOFF-01 — structured L1 term reaches the intake.

Root cause replay from
``evidence/moderation-p2-p3-independent/attempts/10-continuous/continuous-llm_raw.json``
(case ``p2_media_restrict``): the real L1 plan carried
``duration_seconds=172800`` and the target, but ``execute_service_request``
passed only the L1 description ("запретить присылать фото и видео") to
``intake.describe``; the duration was neither in the established params nor
honoured from the panel value, so the specialized parser asked for the term
again and no preview/card was produced.

These tests replay the actual captured L1 plan and the actual captured
``shop_moderation_intent`` output.  They use the real panel handler, durable
intake, catalog pricing and card rendering; only the Telegram transport and
the participant directory are simulated.  No phrase/keyword logic is added.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import participant_directory as pdir
from services.direct_l1 import (
    L1Plan,
    REQUEST_KIND_ADMIN_ACTION,
    REQUEST_KIND_SOURCE_LLM,
    ServiceParams,
)
from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    FakeParticipantsDb,
    _close,
    _stack,
)
from tests.test_shop_panel import FakeMessage

# Exact captured second call for the p2 case: the specialized parser did not
# recover the term from the paraphrased description and asked again.
P2_INTENT_RAW = json.dumps({
    "capability": "media_restrict",
    "duration_seconds": None,
    "indefinite": False,
    "cadence": None,
    "match_media": None,
    "effect_duration_seconds": None,
    "schedule": None,
    "target_ref": None,
    "target_username": None,
    "target_mention": None,
    "reason": None,
    "needs_clarification": True,
    "question": "Кого именно ограничить и на какой срок?",
})

P2_TEXT = ("Бот, запрети @u6003 присылать фото-видео на двое суток")


class _FakeMt:
    available = True

    def resolve_username(self, username):
        async def _go():
            if str(username or "").lstrip("@").casefold() == "u6003":
                return {"kind": "user", "user_id": 6003,
                        "username": "u6003", "first_name": "Сергей",
                        "last_name": "", "is_bot": False, "access_hash": 1}
            return {"kind": "none", "username": ""}
        return _go()


def _p2_plan(duration_seconds=172800, *, relation="new") -> L1Plan:
    """The captured L1 ``service_params`` for the p2 media restriction."""
    return L1Plan(
        action="reply",
        request_kind=REQUEST_KIND_ADMIN_ACTION,
        request_kind_source=REQUEST_KIND_SOURCE_LLM,
        service_id="",
        service_params=ServiceParams(
            description="запретить присылать фото и видео",
            duration_seconds=duration_seconds,
            action="mute",
            target_username="u6003",
            target_label="",
            target_ref="",
            indefinite=False,
            schedule=None,
            match_media="photo_video",
            effect_duration_seconds=None,
            relation=relation,
        ),
    )


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    pdir.set_runtime(None)
    yield
    pdir.set_runtime(None)
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _setup(tmp_path):
    db = FakeParticipantsDb([])
    stack = _stack(tmp_path, llm_payload=P2_INTENT_RAW, db=db)
    stack.bot.sent = []
    stack.bot.edited = []

    async def _send_message(**kwargs):
        stack.bot.sent.append(dict(kwargs))
        return SimpleNamespace(message_id=1000 + len(stack.bot.sent))

    async def _edit_message_text(**kwargs):
        stack.bot.edited.append(dict(kwargs))
        return True

    stack.bot.send_message = _send_message
    stack.bot.edit_message_text = _edit_message_text
    panel_handler.setup_shop_panel(stack.service)
    shop_votes_handler.setup_shop_votes(intake=stack.intake, lifecycle=None)
    pdir.set_runtime(pdir.ParticipantDirectory(
        db, bot=stack.bot, mtproto=_FakeMt()))
    return stack


def _message(bot, text=P2_TEXT, *, message_id=910) -> FakeMessage:
    return FakeMessage(text, bot=bot, message_id=message_id)


def _preview(stack, panel_session):
    stored = stack.intake._store.session(panel_session.intake_session_id)
    assert stored is not None
    return dict(stored.preview or {})


@pytest.mark.asyncio
async def test_p2_raw_l1_duration_reaches_preview_and_card(tmp_path):
    """GREEN: the captured 172800 s term is not lost in the panel handoff."""
    stack = _setup(tmp_path)
    try:
        message = _message(stack.bot)
        assert await panel_handler.execute_service_request(
            _p2_plan(172800), message) is True
        panel_session = panel_handler._sessions.get(CHAT, BUYER)
        assert panel_session is not None
        assert panel_session.stage == "intake_preview", panel_session.stage
        preview = _preview(stack, panel_session)
        assert preview["duration_seconds"] == 172800
        assert preview["intent"]["capability"] == "media_restrict"
        assert preview["intent"]["target_user_id"] == 6003
        assert int(preview["price_xtr"]) == 75
        # A real confirm button with the material fingerprint is rendered.
        rendered = stack.bot.sent[-1]
        callbacks = [
            str(button.callback_data)
            for row in rendered["reply_markup"].inline_keyboard
            for button in row if button.callback_data]
        assert any(item.startswith("sp:ic:") for item in callbacks)
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_absent_structured_duration_still_asks_and_creates_nothing(
        tmp_path):
    """Negative: no duration is invented; the intake asks for the term."""
    stack = _setup(tmp_path)
    try:
        message = _message(stack.bot)
        assert await panel_handler.execute_service_request(
            _p2_plan(None), message) is True
        panel_session = panel_handler._sessions.get(CHAT, BUYER)
        assert panel_session is not None
        assert panel_session.stage != "intake_preview"
        stored = stack.intake._store.session(panel_session.intake_session_id)
        assert stored is not None
        assert stored.state == "collecting"
        assert stored.preview == {} or not stored.preview.get(
            "duration_seconds")
        text = str(stack.bot.sent[-1]["text"] if stack.bot.sent else "")
        assert "срок" in text.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_explicit_new_duration_supersedes_the_earlier_term(tmp_path):
    """A new structured user term replaces the prior 172800 s term."""
    stack = _setup(tmp_path)
    try:
        # The completed F1 control: 86400 first, then an explicit 172800.
        first = _message(stack.bot, message_id=911)
        assert await panel_handler.execute_service_request(
            _p2_plan(86400), first) is True
        panel_session = panel_handler._sessions.get(CHAT, BUYER)
        assert panel_session.stage == "intake_preview"
        assert _preview(stack, panel_session)["duration_seconds"] == 86400

        second = _message(stack.bot, "Нет, на двое суток", message_id=912)
        assert await panel_handler.execute_service_request(
            _p2_plan(172800, relation="continue"), second) is True
        panel_session = panel_handler._sessions.get(CHAT, BUYER)
        assert panel_session.stage == "intake_preview", panel_session.stage
        preview = _preview(stack, panel_session)
        assert preview["duration_seconds"] == 172800
        assert preview["duration_seconds"] != 86400
        assert preview["intent"]["target_user_id"] == 6003
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_fresh_structured_term_wins_over_the_session_value(tmp_path):
    """The stored/panel value must not override the fresh structured term."""
    stack = _setup(tmp_path)
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=P2_TEXT,
            established={"action": "mute", "duration_seconds": 172800,
                         "target_username": "u6003",
                         "match_media": "photo_video"},
            duration_seconds=172800)
        assert first.status == "preview", (first.reason, first.text)
        assert first.preview["duration_seconds"] == 172800

        # The panel still holds the old value, but this turn carries a fresh
        # explicit structured term (3600): the fresh one must win.
        edited = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Нет, на час", session_id=first.session_id,
            established={"action": "mute", "duration_seconds": 3600,
                         "target_username": "u6003",
                         "match_media": "photo_video"},
            duration_seconds=172800)
        assert edited.status == "preview", (edited.reason, edited.text)
        assert edited.preview["duration_seconds"] == 3600
        stored = stack.intake._store.session(first.session_id)
        assert stored.preview["duration_seconds"] == 3600
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)
