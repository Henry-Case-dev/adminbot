"""MODERATION-NUMERIC-TARGET-01 — ordinary plain numeric target answer.

Owner observation 2026-12-14 (`evidence/moderation-owner-ban-347-r2`): after the
moderation checkout asked for the participant, a plain ``7006`` message from
the same buyer (no reply, no mention) could stay ``collecting`` while replying
to the question card advanced deterministically.  The numeric Telegram id is a
formal identifier and the open durable session already waits for that exact
participant; the continuation must not depend on the model choosing
``relation=continue`` or echoing the number in its description.

These tests drive the real ``Dispatcher`` with real ``Update``/``Message``
objects, the real Direct/pending hook, the real panel session store and the
real moderation intake.  Only the model boundary is a deterministic fixture:
it proves routing/state/identity behavior, not real-model phrasing quality.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from aiogram.types import Chat, Message, Update, User

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import shop_votes as votes
from services.direct_l1 import (
    L1Plan,
    REQUEST_KIND_ADMIN_ACTION,
    REQUEST_KIND_SOURCE_LLM,
    ServiceParams,
)
from services.shop_catalog import ProductKey
from services.shop_moderation_intake import STATUS_PREVIEW
from tests.test_moderation_interaction_live_01 import _values as moderation_values
from tests.test_shop_acceptance_virtual_e2e import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    make_stack as _acceptance_stack,
)
from tests.test_shop_panel import _INTAKE_STORES, make_intake
from tests.support.vote_simulation import DEFAULT_TARGET

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
BOT_USERNAME = "adminbot"
BUYER = int(DEFAULT_BUYER)
FOREIGN = 7002
TARGET = int(DEFAULT_TARGET)  # 5005: a real member of the acceptance chat


def _reset_panel() -> None:
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


@pytest.fixture(autouse=True)
def _isolate():
    from handlers import direct_chat as direct_module
    _reset_panel()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    direct_module.setup_direct_chat(None, None, None)
    yield
    _reset_panel()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    direct_module.setup_direct_chat(None, None, None)
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()


def _message(text, user_id, message_id, *, chat_id=DEFAULT_CHAT,
             chat_type="supergroup", reply_to=None, thread_id=None) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=int(chat_id), type=chat_type, title="Тестовая"),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{user_id}"),
        message_thread_id=thread_id,
        text=text, reply_to_message=reply_to)


def _bot_message(message_id, *, chat_id=DEFAULT_CHAT, thread_id=None,
                 bot_id=42) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая"),
        from_user=User(id=int(bot_id), is_bot=True, first_name="Adminbot"),
        message_thread_id=thread_id, text="вопрос магазина")


async def _feed(stack, message, update_id):
    await stack.dispatcher.feed_update(
        stack.bot, Update(update_id=int(update_id), message=message))


class _FakeL1:
    """Model boundary only: returns the structured plan selected by a test."""

    def __init__(self, plan=None, *, plans=None):
        self.plan = plan
        self.plans = list(plans) if plans is not None else None
        self.l1_calls = 0

    async def generate(self, messages, *, step=None, **kwargs):
        if step == "l1_planner":
            self.l1_calls += 1
            if self.plans is not None:
                payload = self.plans.pop(0)
            elif callable(self.plan):
                payload = self.plan(messages)
            else:
                payload = self.plan
            if payload is None:
                return ""
            if isinstance(payload, str):
                return payload
            return json.dumps(payload, ensure_ascii=False)
        return "ок"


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


async def _stack(tmp_path, *, values=None):
    stack = await _acceptance_stack(tmp_path, values=values)
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _clarify_ban() -> str:
    return json.dumps({
        "capability": "ban", "duration_seconds": 3600, "indefinite": False,
        "cadence": None, "match_media": None,
        "effect_duration_seconds": None, "schedule": None,
        "target_ref": None, "target_username": None, "target_mention": None,
        "reason": None, "needs_clarification": True, "clarify_target": True,
        "question": "Кого забанить на час?", "action_named": True,
    })


def _clarify_again() -> str:
    # Observed model-dependent parse of a bare number when the raw text was lost
    # in a paraphrase: it asks for the target again and makes no progress.
    return json.dumps({
        "capability": "ban", "duration_seconds": None, "indefinite": False,
        "cadence": None, "match_media": None,
        "effect_duration_seconds": None, "schedule": None,
        "target_ref": None, "target_username": None, "target_mention": None,
        "reason": None, "needs_clarification": True, "clarify_target": True,
        "question": "Кого забанить и на какой срок?", "action_named": False,
    })


async def _open_target_question(stack, *, payload=None):
    """Real Dispatcher -> Direct -> intake: a ban request without a target."""
    intake = make_intake(
        stack, payload=payload or [_clarify_ban(), _clarify_again()])
    llm = _FakeL1(plans=[
        _admin_plan("ban", description="Бот, забань на час", duration=3600),
        _admin_plan("ban", relation="continue",
                    description="Кого забанить и на какой срок?",
                    duration=None),
    ])
    _wire_direct(stack, llm)
    await _feed(stack, _message("Бот, забань на час", BUYER, 5001), 5001)
    session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
    assert session is not None
    assert session.stage == "awaiting_description"
    assert session.intake_session_id
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored is not None
    assert stored.state == votes.SESSION_COLLECTING
    assert "target" in tuple(stored.missing)
    assert llm.l1_calls == 1
    assert len(intake._llm.calls) == 1
    return intake, llm, session, stored


@pytest.mark.asyncio
async def test_plain_numeric_target_answer_advances_same_checkout_once(tmp_path):
    stack = await _stack(tmp_path, values=moderation_values())
    try:
        intake, llm, session, stored = await _open_target_question(stack)
        token = session.token
        session_id = stored.session_id
        stored_revision = stored.revision

        message = _message(str(TARGET), BUYER, 5002)
        assert message.reply_to_message is None
        await _feed(stack, message, 5002)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "intake_preview"
        preview = stack.intake_store.session(session_id)
        assert preview is not None
        assert preview.state == STATUS_PREVIEW
        assert preview.intent["capability"] == "ban"
        assert preview.intent["params"]["target_user_id"] == TARGET
        assert preview.intent["params"]["duration_seconds"] == 3600
        assert not stack.orders.store.list_by_user(BUYER)
        assert not stack.session.invoices

        # The formal numeric id is handled by the pending state boundary, not
        # by a second model read or a phrase table.
        assert llm.l1_calls == 1
        assert len(intake._llm.calls) == 1
        assert preview.revision > stored_revision

        # Re-delivery of the same Telegram update cannot run the continuation
        # twice or replace the buyer's checkout.
        revision = preview.revision
        await _feed(stack, message, 5002)
        again = stack.intake_store.session(session_id)
        assert again is not None and again.state == STATUS_PREVIEW
        assert again.revision == revision
        assert llm.l1_calls == 1
        assert len(intake._llm.calls) == 1
        assert panel_handler._sessions.get(DEFAULT_CHAT, BUYER).token == token
        assert not stack.orders.store.list_by_user(BUYER)
        assert not stack.session.invoices
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_plain_numeric_from_another_user_is_not_captured(tmp_path):
    stack = await _stack(tmp_path, values=moderation_values())
    try:
        intake, llm, session, stored = await _open_target_question(stack)
        intake_calls = len(intake._llm.calls)

        await _feed(stack, _message(str(TARGET), FOREIGN, 5010), 5010)

        owner_session = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert owner_session is not None and owner_session.token == session.token
        assert owner_session.stage == "awaiting_description"
        unchanged = stack.intake_store.session(stored.session_id)
        assert unchanged is not None
        assert unchanged.state == votes.SESSION_COLLECTING
        assert "target" in tuple(unchanged.missing)
        assert unchanged.revision == stored.revision
        assert panel_handler._sessions.get(DEFAULT_CHAT, FOREIGN) is None
        assert llm.l1_calls == 1
        assert len(intake._llm.calls) == intake_calls
        assert not stack.orders.store.list_by_user(FOREIGN)
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_unrelated_numeric_batch_or_new_intent_not_captured(tmp_path):
    stack = await _stack(tmp_path, values=moderation_values())
    try:
        intake, llm, session, stored = await _open_target_question(stack)
        llm.plans = [
            _admin_plan("ban", relation="continue",
                        description="Кого забанить и на какой срок?",
                        duration=3600),
            _plan(action="silent", request_kind="ordinary"),
        ]

        # A batch of digits is not one formal Telegram id; it belongs to L1.
        await _feed(stack, _message(f"{TARGET} 7006", BUYER, 5020), 5020)
        assert llm.l1_calls == 2
        still = stack.intake_store.session(stored.session_id)
        assert still is not None and still.state == votes.SESSION_COLLECTING
        assert "target" in tuple(still.missing)
        intake_calls = len(intake._llm.calls)

        # An explicit new request reaches the ordinary L1 flow as before and is
        # not mistaken for the numeric answer.
        await _feed(stack, _message("Бот, забань @u12 на час", BUYER, 5021),
                    5021)
        assert llm.l1_calls == 3
        after = stack.intake_store.session(stored.session_id)
        assert after is not None and after.state == votes.SESSION_COLLECTING
        assert "target" in tuple(after.missing)
        assert panel_handler._sessions.get(
            DEFAULT_CHAT, BUYER).token == session.token
        assert len(intake._llm.calls) == intake_calls
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_numeric_in_non_target_draft_or_without_session_not_captured(
        tmp_path):
    stack = await _stack(tmp_path, values=moderation_values())
    try:
        llm = _FakeL1(_plan(action="silent", request_kind="ordinary"))
        _wire_direct(stack, llm)
        before = len(stack.session.messages)
        await _feed(stack, _message(str(TARGET), BUYER, 5030), 5030)
        assert panel_handler._sessions.get(DEFAULT_CHAT, BUYER) is None
        assert llm.l1_calls == 0
        assert len(stack.session.messages) == before

        # A task draft awaits a description, not a participant id: a numeric
        # message is still ordinary L1 input, not a target answer.
        draft = panel_handler._sessions.create(
            chat_id=DEFAULT_CHAT, user_id=BUYER,
            product_key=ProductKey.TASK, duration_seconds=0,
            stage="awaiting_description", panel_message_id=1001,
            panel_message_from_bot=True)
        draft.session_message_id = 1002
        panel_handler._sessions.save(draft)
        await _feed(stack, _message("5005", BUYER, 5031), 5031)
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == draft.token
        assert fresh.stage == "awaiting_description"
        assert fresh.description == ""
        assert llm.l1_calls == 1
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_post_l1_continue_uses_raw_user_numeric_id_not_description(
        tmp_path):
    """If the existing L1 path runs, the raw user words still carry the id."""
    stack = await _stack(tmp_path, values=moderation_values())
    try:
        intake, llm, session, stored = await _open_target_question(stack)
        plan = L1Plan(
            action="reply", request_kind=REQUEST_KIND_ADMIN_ACTION,
            request_kind_source=REQUEST_KIND_SOURCE_LLM, service_id="",
            service_params=ServiceParams(
                description="Кого забанить и на какой срок?",
                duration_seconds=None, action="ban", target_username="",
                target_label="", relation="continue"))
        message = _message(str(TARGET), BUYER, 5050)
        handled = await panel_handler.execute_service_request(plan, message)
        assert handled is True
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == session.token
        assert fresh.stage == "intake_preview"
        preview = stack.intake_store.session(stored.session_id)
        assert preview is not None and preview.state == STATUS_PREVIEW
        assert preview.intent["params"]["target_user_id"] == TARGET
        assert len(intake._llm.calls) == 1
        assert not stack.orders.store.list_by_user(BUYER)
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_plain_numeric_target_still_validated_by_directory(tmp_path):
    stack = await _stack(tmp_path, values=moderation_values())
    try:
        intake, llm, session, stored = await _open_target_question(stack)
        await _feed(stack, _message("999999999", BUYER, 5060), 5060)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == session.token
        assert fresh.stage == "awaiting_description"
        blocked = stack.intake_store.session(stored.session_id)
        assert blocked is not None
        assert blocked.state == votes.SESSION_COLLECTING
        assert blocked.question != ""
        assert "target" not in dict(blocked.preview or {})
        assert not stack.orders.store.list_by_user(BUYER)
        assert llm.l1_calls == 1
        assert len(intake._llm.calls) == 1
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_plain_numeric_target_answer_also_works_via_panel_handler(
        tmp_path):
    """Entry-point parity: shop_panel router handles the same answer when
    the Direct module does not consume the plain message."""
    stack = await _stack(tmp_path, values=moderation_values())
    try:
        intake, llm, session, stored = await _open_target_question(stack)
        from handlers.direct_chat import setup_direct_chat
        setup_direct_chat(None, None, None)

        await _feed(stack, _message(str(TARGET), BUYER, 5070), 5070)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == session.token
        assert fresh.stage == "intake_preview"
        preview = stack.intake_store.session(stored.session_id)
        assert preview is not None and preview.state == STATUS_PREVIEW
        assert preview.intent["params"]["target_user_id"] == TARGET
        assert llm.l1_calls == 1
        assert len(intake._llm.calls) == 1
        assert not stack.orders.store.list_by_user(BUYER)
    finally:
        await stack.close()
        _reset_panel()


@pytest.mark.asyncio
async def test_reply_to_live_card_numeric_path_still_works_without_l1(
        tmp_path):
    stack = await _stack(tmp_path, values=moderation_values())
    try:
        intake, llm, session, stored = await _open_target_question(stack)
        card_id = session.session_message_id or session.panel_message_id
        reply = _bot_message(card_id, bot_id=stack.bot.id)
        await _feed(stack, _message(str(TARGET), BUYER, 5040,
                                    reply_to=reply), 5040)

        fresh = panel_handler._sessions.get(DEFAULT_CHAT, BUYER)
        assert fresh is not None and fresh.token == session.token
        assert fresh.stage == "intake_preview"
        preview = stack.intake_store.session(stored.session_id)
        assert preview is not None and preview.state == STATUS_PREVIEW
        assert preview.intent["params"]["target_user_id"] == TARGET
        assert llm.l1_calls == 1
        assert len(intake._llm.calls) == 1
        assert not stack.orders.store.list_by_user(BUYER)
    finally:
        await stack.close()
        _reset_panel()
