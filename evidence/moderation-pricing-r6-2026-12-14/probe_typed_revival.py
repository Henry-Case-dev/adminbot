import pytest
from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_votes as votes
from tests.test_moderation_target_edit_stage_panel import (
    _wire, _stack, _open_target_editor, _bot_question_card, _l1_edit,
    _l1_continue, _stored_session, _last_card, _isolate,
    LightWorkerDb, _filler_rows, _member_row, _member_named, CHAT, BUYER,
)

@pytest.mark.asyncio
async def test_probe_typed():
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006, first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="Несуществующий", db=db)
    session = await _open_target_editor(stack)
    card = _bot_question_card(session.session_message_id)
    await _l1_edit(stack, session, "нет, Несуществующий", reply_to_message=card)
    stored = _stored_session(stack, session)
    intent = dict(stored.intent or {})
    print("BASE clarified rt=", bool(session.reply_target),
          "durable_tid=", (intent.get("params") or {}).get("target_user_id"),
          "flat=", intent.get("target_user_id"), "missing=", stored.missing)
    await _l1_continue(stack, session, "на час", reply_to_message=None)
    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    print("BASE continued state=", stored.state,
          "preview_tid=", intent.get("target_user_id"),
          "card=", _last_card(stack)["text"][:120])
