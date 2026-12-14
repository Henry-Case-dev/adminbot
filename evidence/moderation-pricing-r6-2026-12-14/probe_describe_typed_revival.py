import pytest

from handlers import shop_panel as panel_handler  # noqa: F401
from tests.test_moderation_target_edit_stage_panel import (
    LightWorkerDb, _filler_rows, _member_named, _member_row,
    _stack, _wire_typed_describe, _open_target_editor, _l1_continue,
    _stored_session, _last_card,
)


@pytest.mark.asyncio
async def test_probe_describe_typed_revival():
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire_typed_describe(stack, db=db, username="net_takogo")
    session = await _open_target_editor(stack)
    await _l1_continue(stack, session, "нет, @net_takogo на час",
                       reply_to_message=None)
    stored = _stored_session(stack, session)
    intent = dict(stored.intent or {})
    print("PROBE_AFTER_TYPED missing=", stored.missing,
          "panel_rt=", bool(session.reply_target),
          "flat_tid=", intent.get("target_user_id"),
          "params_tid=", (intent.get("params") or {}).get("target_user_id"),
          "resolution=", (intent.get("params") or {}).get("target_resolution"))
    await _l1_continue(stack, session, "на час", reply_to_message=None)
    stored = _stored_session(stack, session)
    preview_intent = (stored.preview or {}).get("intent") or {}
    print("PROBE_AFTER_CONTINUE state=", stored.state,
          "preview_tid=", preview_intent.get("target_user_id"),
          "missing=", stored.missing,
          "card=", _last_card(stack)["text"][:120])
