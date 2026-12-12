"""SHOP-NATIVE-PANEL-01 — rejected target provenance (shared panel/intake).

Regression of the confirmed moderation provenance defect: after a target-edit
clarification leaves the durable intake without a target (``missing`` contains
``target``), the panel used to keep ``reply_target`` and a later term-only
``relation=continue`` re-resolved the rejected participant A into a new
``intake_preview`` with a price and confirm.

These tests drive the real panel handlers, the real editable-preview/intake
path and the real order/invoice seams.  The semantic edit text is the existing
fixture boundary (``_l1_edit``/``_wire``); no phrase table is introduced.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_panel_store import SQLitePanelDraftStore
from services.shop_votes import ShopVoteStore
from tests.test_moderation_natural_target_resolution import (
    LightWorkerDb,
    _filler_rows,
    _member_named,
    _member_row,
)
from tests.test_moderation_target_edit_stage_panel import (
    _bot_question_card,
    _choose_edit_field,
    _human_message,
    _l1_edit,
    _last_card,
    _open_target_editor,
    _stored_session,
    _wire,
)
from tests.test_shop_editable_preview_2026_12_04 import (
    _duration_data,
    _stack,
    _target_message,
)
from tests.test_shop_natural_purchase import make_service_plan
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    FakeCallback,
    FakeLLM,
    FakeMessage,
    NOW,
    _INTAKE_STORES,
)
from tests.test_shop_moderation_intake import _FakeProfileService

PRIOR = 5005
OTHER = 5006


def _db():
    return LightWorkerDb(_filler_rows() + [
        _member_row(), _member_named(user_id=OTHER, first="Петя")])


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


def _delete_payload(messages):
    """Initial message target is a concrete reply; target edits name nobody."""
    text = str(messages[-1].get("content") or "")
    if "Изменяемое поле: target" in text:
        return json.dumps({"target_mention": "",
                           "needs_clarification": False})
    return json.dumps({"capability": "delete_message",
                       "target_ref": "reply",
                       "needs_clarification": False})


def _wire_delete(stack, *, db=None):
    store = ShopVoteStore(":memory:")
    _INTAKE_STORES.append(store)
    intake = ShopModerationIntake(
        store=store, service=stack.service, llm=FakeLLM(_delete_payload),
        now_fn=lambda: int(NOW.timestamp()), db=db)
    if db is not None:
        intake._profile_service = _FakeProfileService()
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    stack.intake = intake
    return intake


def _target_of(stored) -> int:
    preview = dict(getattr(stored, "preview", {}) or {})
    intent = dict(preview.get("intent") or {})
    params = dict(intent.get("params") or {})
    value = intent.get("target_user_id", params.get("target_user_id"))
    return int(value or 0)


async def _reject_target(stack, session):
    await panel_handler.shop_panel_pending_input(FakeMessage(
        "не его", bot=stack.bot, message_id=801,
        reply_to_message=_bot_question_card(session.session_message_id)))
    assert session.stage == "awaiting_edit_target"
    stored = _stored_session(stack, session)
    # A reject leaves no established target at all: the identity is dropped
    # from the durable intent too, not only from the panel pointer.
    assert "target" in set(stored.missing or ())
    assert stored.intent.get("target_user_id") is None
    assert "target_user_id" not in (stored.intent.get("params") or {})
    assert session.reply_target is None


@pytest.mark.asyncio
@pytest.mark.parametrize("reply_current", [False, True])
async def test_rejected_A_must_not_resurrect_on_term_continue(reply_current):
    stack = _stack()
    _wire(stack, edit_mention="", db=_db())
    session = await _open_target_editor(stack)
    await _reject_target(stack, session)

    reply = (
        _bot_question_card(session.session_message_id)
        if reply_current else None)
    term = FakeMessage("тогда на два часа", bot=stack.bot, message_id=802,
                       reply_to_message=reply)
    plan = make_service_plan(
        "moderation", description="тогда на два часа",
        duration_seconds=7200, relation="continue")
    await panel_handler.execute_service_request(plan, term)

    stored = _stored_session(stack, session)
    assert "target" in set(stored.missing or ())
    assert not stored.preview.get("intent"), "rejected A became confirmable"
    assert _target_of(stored) == 0
    assert session.stage == "awaiting_description"
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_term_change_with_valid_target_keeps_participant():
    """No rejection: changing only the term keeps the established target."""
    stack = _stack()
    _wire(stack, edit_mention="", db=_db())
    session = await _open_target_editor(stack)
    assert session.reply_target is not None
    assert int(session.reply_target.get("user_id") or 0) == PRIOR

    await _choose_edit_field(stack, "duration")
    await panel_handler.shop_panel_callback(
        FakeCallback(_duration_data(_last_card(stack), 7200), bot=stack.bot))

    stored = _stored_session(stack, session)
    assert "target" not in set(stored.missing or ())
    assert _target_of(stored) == PRIOR
    assert stored.preview["intent"]["duration_seconds"] == 7200
    assert session.reply_target is not None
    assert int(session.reply_target.get("user_id") or 0) == PRIOR
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_explicit_new_target_after_rejection_still_works():
    stack = _stack()
    _wire(stack, edit_mention="", db=_db())
    session = await _open_target_editor(stack)
    await _reject_target(stack, session)

    await _l1_edit(stack, session, "вот этого",
                   reply_to_message=_human_message(user_id=OTHER))
    stored = _stored_session(stack, session)
    assert session.stage == "intake_preview"
    assert _target_of(stored) == OTHER
    assert session.reply_target is not None
    assert int(session.reply_target.get("user_id") or 0) == OTHER


@pytest.mark.asyncio
async def test_delete_message_reject_clears_message_id_and_new_target_works():
    stack = _stack()
    _wire_delete(stack, db=_db())
    session = await _open_target_editor(stack)
    await _reject_target(stack, session)
    stored = _stored_session(stack, session)
    params = dict(stored.intent.get("params") or {})

    assert "target" in set(stored.missing or ())
    assert stored.intent.get("target_message_id") is None
    assert "target_message_id" not in stored.intent
    assert "message_id" not in stored.intent
    assert "message_id" not in params
    assert "target_user_id" not in params
    assert stack.intake._reply_from_intent(stored.intent) is None
    assert not stored.preview.get("intent")
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # A new explicit target (reply to a real participant) rebuilds the
    # checkout with that participant; the rejected message target is gone.
    await _l1_edit(stack, session, "вот этого",
                   reply_to_message=_human_message(user_id=OTHER))
    stored = _stored_session(stack, session)
    assert session.stage == "intake_preview"
    preview = dict(stored.preview.get("intent") or {})
    assert preview.get("message_id") == 9913
    assert preview.get("target_label") == "Петя"
    assert (stored.intent.get("params") or {}).get("message_id") == 9913
    assert stack.intake._reply_from_intent(stored.intent).message_id == 9913
    assert not stored.preview.get("unavailable")
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("field, kwargs", [
    ("duration", {"duration_seconds": 7200}),
    ("action", {"capability": "kick"}),
    ("proposal", {"text": "новый текст"}),
])
async def test_direct_non_target_edit_asks_target_when_missing(field, kwargs):
    stack = _stack()
    _wire(stack, edit_mention="", db=_db())
    session = await _open_target_editor(stack)
    await _reject_target(stack, session)
    stored = _stored_session(stack, session)

    outcome = await stack.intake.edit_field(
        user_id=BUYER, chat_id=CHAT,
        session_id=stored.session_id, field=field, **kwargs)

    assert outcome.status == "clarification", outcome
    assert "target" in tuple(outcome.missing or ())
    assert not outcome.preview.get("intent")
    current = stack.intake._store.session(stored.session_id)
    assert "target" in set(current.missing or ())
    assert not current.preview.get("intent")
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_stale_duration_callback_after_reject_keeps_target_prompt():
    """A delayed/replayed duration button must not rebuild A's proposal."""
    stack = _stack()
    _wire(stack, edit_mention="", db=_db())
    session = await _open_target_editor(stack)
    await _reject_target(stack, session)
    token = session.token
    prompt = _last_card(stack)["text"].lower()

    await panel_handler.shop_panel_callback(
        FakeCallback(f"sp:ifd:{token}:7200", bot=stack.bot))

    current = panel_handler._sessions.by_token_any(token)
    assert current is not None
    assert current.stage == "awaiting_edit_target"
    assert current.reply_target is None
    stored = _stored_session(stack, current)
    assert "target" in set(stored.missing or ())
    assert not stored.preview.get("intent"), "rejected A became confirmable"
    assert _target_of(stored) == 0
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    assert "ник" in prompt or "участник" in prompt or "ответь" in prompt


@pytest.mark.asyncio
async def test_stale_action_callback_after_reject_keeps_target_prompt():
    stack = _stack()
    _wire(stack, edit_mention="", db=_db())
    session = await _open_target_editor(stack)
    await _reject_target(stack, session)
    token = session.token

    await panel_handler.shop_panel_callback(
        FakeCallback(f"sp:ifa:{token}:kick", bot=stack.bot))

    current = panel_handler._sessions.by_token_any(token)
    assert current is not None
    assert current.stage == "awaiting_edit_target"
    assert current.reply_target is None
    stored = _stored_session(stack, current)
    assert "target" in set(stored.missing or ())
    assert not stored.preview.get("intent")
    assert _target_of(stored) == 0
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_action_change_with_valid_target_keeps_participant():
    """Control: a valid target is preserved across an action change."""
    stack = _stack()
    _wire(stack, edit_mention="", db=_db())
    session = await _open_target_editor(stack)
    assert session.reply_target is not None
    assert int(session.reply_target.get("user_id") or 0) == PRIOR

    await _choose_edit_field(stack, "action")
    await panel_handler.shop_panel_callback(
        FakeCallback(f"sp:ifa:{session.token}:kick", bot=stack.bot))

    stored = _stored_session(stack, session)
    assert "target" not in set(stored.missing or ())
    assert _target_of(stored) == PRIOR
    assert stored.preview["intent"]["capability"] == "kick"
    assert session.stage == "intake_preview"
    assert session.reply_target is not None
    assert int(session.reply_target.get("user_id") or 0) == PRIOR
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_restart_both_stores_rejects_stale_duration_callback(tmp_path):
    """Panel draft + intake restart; the old callback cannot revive A."""
    stack = _stack()
    original_store = panel_handler._sessions
    panel_path = tmp_path / "panel-target-provenance.db"
    intake_path = tmp_path / "intake-target-provenance.db"
    now_fn = lambda: int(NOW.timestamp())
    first_panel = first_intake_store = None
    second_panel = second_intake_store = None
    try:
        first_panel = SQLitePanelDraftStore(str(panel_path))
        first_intake_store = ShopVoteStore(str(intake_path), now_fn=now_fn)
        first_intake = ShopModerationIntake(
            store=first_intake_store, service=stack.service,
            llm=FakeLLM(_delete_payload), now_fn=now_fn, db=_db())
        first_intake._profile_service = _FakeProfileService()
        shop_votes_handler.setup_shop_votes(intake=first_intake,
                                            lifecycle=None)
        stack.intake = first_intake
        panel_handler._sessions = first_panel

        # The SQLite stores return fresh objects per read: re-fetch after each
        # callback instead of asserting on a detached instance.
        await panel_handler.shop_panel_callback(
            FakeCallback("sp:start:moderation:3600", bot=stack.bot))
        await panel_handler.shop_panel_pending_input(FakeMessage(
            "Удалить это сообщение", bot=stack.bot,
            reply_to_message=_target_message()))
        session = first_panel.get(CHAT, BUYER)
        assert session is not None and session.stage == "intake_preview"
        await _choose_edit_field(stack, "target")
        session = first_panel.get(CHAT, BUYER)
        assert session is not None and session.stage == "awaiting_edit_target"
        await panel_handler.shop_panel_pending_input(FakeMessage(
            "не его", bot=stack.bot, message_id=801,
            reply_to_message=_bot_question_card(session.session_message_id)))
        session = first_panel.get(CHAT, BUYER)
        assert session is not None and session.stage == "awaiting_edit_target"
        assert not session.reply_target
        token = session.token
        intake_id = session.intake_session_id
        first = first_intake_store.session(intake_id)
        assert first is not None
        assert "target" in set(first.missing or ())
        assert "message_id" not in (first.intent.get("params") or {})
        assert first.intent.get("target_message_id") is None
        first_panel.close()
        first_panel = None
        first_intake_store.close()
        first_intake_store = None

        second_panel = SQLitePanelDraftStore(str(panel_path))
        second_intake_store = ShopVoteStore(str(intake_path), now_fn=now_fn)
        second_intake = ShopModerationIntake(
            store=second_intake_store, service=stack.service,
            llm=FakeLLM(_delete_payload), now_fn=now_fn, db=_db())
        second_intake._profile_service = _FakeProfileService()
        shop_votes_handler.setup_shop_votes(intake=second_intake,
                                            lifecycle=None)
        stack.intake = second_intake
        panel_handler._sessions = second_panel

        stale = FakeCallback(f"sp:ifd:{token}:7200", bot=stack.bot)
        await panel_handler.shop_panel_callback(stale)
        # Redelivery of the same old update is also ignored.
        await panel_handler.shop_panel_callback(stale)

        current = second_panel.by_token_any(token)
        assert current is not None
        assert current.stage == "awaiting_edit_target"
        assert not current.reply_target
        stored = second_intake_store.session(intake_id)
        assert stored is not None
        assert "target" in set(stored.missing or ())
        assert "message_id" not in (stored.intent.get("params") or {})
        assert stored.intent.get("target_message_id") is None
        assert not stored.preview.get("intent")
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        panel_handler._sessions = original_store
        for store in (second_panel, first_panel, second_intake_store,
                      first_intake_store):
            if store is not None:
                store.close()
