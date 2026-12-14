import pytest
from handlers import shop_panel as panel_handler
from tests.test_moderation_target_edit_stage_panel import (
    _wire, _stack, _open_target_editor, _ordinary_own_bot_message,
    _l1_continue, _stored_session, _last_card, _assert_no_financial_effect,
    LightWorkerDb, _filler_rows, _member_row, _member_named,
)
from tests.test_shop_natural_purchase import make_service_plan
from tests.test_shop_panel import FakeMessage

@pytest.mark.asyncio
async def test_probe_ownbot_continue():
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006, first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_target_editor(stack)
    message = FakeMessage("на час", bot=stack.bot, message_id=9930,
                          reply_to_message=_ordinary_own_bot_message())
    plan = make_service_plan("moderation", description="на час",
                             duration_seconds=3600, relation="continue")
    await panel_handler.execute_service_request(plan, message)
    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    print("ROW state=", stored.state, "stage=", session.stage,
          "preview_tid=", intent.get("target_user_id"),
          "missing=", stored.missing,
          "rt=", bool(session.reply_target),
          "card=", _last_card(stack)["text"][:120])
