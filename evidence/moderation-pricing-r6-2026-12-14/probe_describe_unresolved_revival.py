import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_votes import ShopVoteStore
from tests.test_moderation_natural_target_resolution import (
    LightWorkerDb, _filler_rows, _member_named, _member_row,
)
from tests.test_shop_moderation_intake import _FakeProfileService
from tests.test_moderation_target_edit_stage_panel import (
    _INTAKE_STORES, _stack, _open_target_editor,
    _l1_continue, _stored_session, _last_card,
)
from tests.test_shop_panel import NOW, FakeLLM


def _wire(dynamic):
    stack = dynamic["stack"]
    store = ShopVoteStore(":memory:")
    _INTAKE_STORES.append(store)
    intake = ShopModerationIntake(
        store=store, service=stack.service, llm=FakeLLM(dynamic["payload"]),
        now_fn=lambda: int(dynamic["now"].timestamp()), db=dynamic["db"])
    intake._profile_service = _FakeProfileService()
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    stack.intake = intake
    return intake


@pytest.mark.asyncio
async def test_probe_describe_unresolved_revival():
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    calls = {"n": 0}

    def payload(messages):
        calls["n"] += 1
        if calls["n"] == 2:
            return json.dumps({"capability": "mute",
                               "duration_seconds": 3600,
                               "target_mention": "Несуществующий",
                               "needs_clarification": False})
        return json.dumps({"capability": "mute", "duration_seconds": 3600,
                           "target_ref": "reply",
                           "needs_clarification": False})

    _wire({"stack": stack, "db": db, "now": NOW, "payload": payload})
    session = await _open_target_editor(stack)
    await _l1_continue(stack, session, "нет, Несуществующий на час",
                       reply_to_message=None)
    stored = _stored_session(stack, session)
    intent = dict(stored.intent or {})
    print("PROBE_AFTER_TYPED missing=", stored.missing,
          "panel_rt=", bool(session.reply_target),
          "flat_tid=", intent.get("target_user_id"),
          "params_tid=", (intent.get("params") or {}).get("target_user_id"))
    await _l1_continue(stack, session, "на час", reply_to_message=None)
    stored = _stored_session(stack, session)
    preview_intent = (stored.preview or {}).get("intent") or {}
    print("PROBE_AFTER_CONTINUE state=", stored.state,
          "preview_tid=", preview_intent.get("target_user_id"),
          "missing=", stored.missing,
          "card=", _last_card(stack)["text"][:120])
