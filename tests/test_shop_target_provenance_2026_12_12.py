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

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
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
)
from tests.test_shop_natural_purchase import make_service_plan
from tests.test_shop_panel import (
    BUYER,
    FakeCallback,
    FakeMessage,
    _INTAKE_STORES,
)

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
    # ``missing`` is the durable "no established target" fact.  The editor may
    # keep the old identity for the retry, but it is not an established
    # addressee and the panel pointer must not survive as a hidden fallback.
    assert "target" in set(stored.missing or ())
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
