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

from types import SimpleNamespace

import pytest

from handlers import direct_chat as direct_handler
from handlers import shop_panel as panel_handler
from services import chat_prompts as cp
from services import prompt_registry as pr
from services.shop_catalog import ProductKey
from tests.test_moderation_interaction_live_01 import (
    _make_tiered_stack,
    _payload,
)
from tests.test_shop_panel import BUYER, CHAT, FakeMessage, make_intake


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
