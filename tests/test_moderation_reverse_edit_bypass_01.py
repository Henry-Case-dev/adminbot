"""MODERATION-INDEPENDENT-REQUEST-01 — the reverse direction is never an edit.

Independent-executor evidence (``evidence/moderation-natural-ban-exec/``,
``BYPASS.md``) confirmed three real bypasses of the reverse routing after the
first candidate:

1. the ``_EDIT_STAGES`` text path: ``execute_service_request`` reached
   ``_handle_intake_edit_text`` before the reverse guard, so ``relation=edit``
   while an ``awaiting_edit_*`` stage was open rewrote the open order's action;
2. the explicit ``intake_edit_action`` card: the action editor offered every
   moderation capability, including the opposite direction, and edited the
   same ``intake_session_id``;
3. the reverse map missed the formal compatibility ids ``temp_ban`` /
   ``permanent_ban`` / ``media_unrestrict``.

The regression keeps the same rule as the first candidate: the direction of a
restriction is a separate purchasable capability.  A turn or an old card that
names the opposite direction starts the ordinary independent checkout; it never
reaches the open order's action field.  Legitimate sibling edits (target,
term, another action value of the same family) keep the existing editor.

Only Telegram transport, the clock and the participant directory are
simulated; the panel handler, the durable intake, catalog pricing and card
rendering are the real product paths.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.direct_l1 import parse_l1_plan
from tests.test_moderation_open_checkout_context_01 import (
    CHAT,
    BUYER,
    OTHER,
    TARGET,
    _callbacks,
    _last_view,
    _open_p2,
    _target,
)
from tests.test_moderation_reverse_independent_01 import (
    _intake,
    _message,
    _p3_plan,
    _reverse_stack,
    _session_state,
)
from tests.test_shop_panel import FakeCallback, FakeMessage


def _card(stack):
    return _last_view(stack)


def _callbacks_of(stack) -> list[str]:
    return _callbacks(_card(stack))


async def _click(stack, data: str, *, user_id: int = BUYER):
    callback = FakeCallback(data, user_id=user_id, bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    return callback


def _capability_data(stack, capability: str) -> str:
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    return f"sp:ifa:{session.token}:{capability}"


def _field_data(stack, field: str) -> str:
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    return f"sp:if:{session.token}:{field}"


async def _open_action_editor(stack) -> None:
    """Open the real action editor: "Изменить" -> field chooser -> action."""
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    await _click(stack, f"sp:ie:{session.token}")
    await _click(stack, _field_data(stack, "action"))


def _preview_fingerprint(stack, session_id: str) -> str:
    stored = _session_state(stack, session_id)
    return str(stored.preview.get("fingerprint") or "")


# ---------------------------------------------------------------------------
# 2. Explicit action-editor card: the opposite direction is not offered
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_action_editor_does_not_offer_the_opposite_direction():
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    opened = _session_state(stack, p2.intake_session_id)
    assert opened.intent["capability"] == "media_restrict"

    await _open_action_editor(stack)

    callbacks = _callbacks_of(stack)
    # A sibling restriction stays a value of this order's action field.
    assert any(item.startswith("sp:ifa:") and item.endswith(":mute")
               for item in callbacks), callbacks
    # The opposite direction is its own order, not this field's value.
    for reverse in ("unmute", "media_allow"):
        assert not any(item.endswith(f":{reverse}") for item in callbacks), (
            reverse, callbacks)


@pytest.mark.asyncio
async def test_explicit_reverse_action_callback_leaves_open_order_untouched():
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = _preview_fingerprint(stack, p2_id)
    before_revision = _session_state(stack, p2_id).revision

    await _open_action_editor(stack)
    # A stale/replayed old card may still carry the reverse capability.
    callback = await _click(stack, f"sp:ifa:{p2.token}:unmute")

    answers = [item["text"] or "" for item in callback.answers]
    assert any("отдельным заказом" in text for text in answers), answers

    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    assert session.intake_session_id == p2_id
    after = _session_state(stack, p2_id)
    assert after.intent["capability"] == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint
    assert after.revision == before_revision
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


def _p3_plan_payload() -> str:
    """The P2 intake payload from the open-checkout suite."""
    from tests.test_moderation_open_checkout_context_01 import P2_INTAKE
    return P2_INTAKE


# ---------------------------------------------------------------------------
# 1. Edit-stage text bypass: the reverse turn is a new checkout
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_reverse_text_while_action_editor_is_open_starts_new_order():
    """``relation=edit`` during ``awaiting_edit_action`` cannot flip the order.

    The stage is the durable state the panel writes when the action editor
    asked for a concrete value (``_apply_intake_edit`` clarification); the
    turn under test is the real L1 plan execution for a natural phrase.
    """
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = _preview_fingerprint(stack, p2_id)
    before = _session_state(stack, p2_id)

    p2.stage = "awaiting_edit_action"
    stack.intake._llm.payload = _intake("unmute")

    plan = parse_l1_plan(json.dumps(_p3_plan("unmute", relation="edit")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, размуть @u6003", message_id=1400)) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.intake_session_id != p2_id
    assert current.stage in ("intake_preview", "intake_error"), current.stage
    assert not any(item.startswith(("sp:ire:", "sp:irn:"))
                   for item in _callbacks_of(stack))

    after = _session_state(stack, p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint
    assert after.intent.get("params") == before.intent.get("params")
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_reverse_text_while_target_editor_is_open_starts_new_order():
    """The same rule holds for the target editor, not only the action one."""
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = _preview_fingerprint(stack, p2_id)

    p2.stage = "awaiting_edit_target"
    stack.intake._llm.payload = _intake("media_allow", duration=None)

    plan = parse_l1_plan(json.dumps(_p3_plan("media_allow", relation="edit")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, разреши @u6003 медиа",
                       message_id=1401)) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.intake_session_id != p2_id
    after = _session_state(stack, p2_id)
    assert after.intent["capability"] == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_reverse_direction_alias_is_a_new_order():
    """The formal ``media_unrestrict`` id is the same reverse direction."""
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = _preview_fingerprint(stack, p2_id)
    stack.intake._llm.payload = _intake("media_allow")

    plan = parse_l1_plan(json.dumps(_p3_plan(
        "media_unrestrict", relation="edit")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, снова разреши @u6003 медиа",
                       message_id=1402)) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.stage != panel_handler._CHECKOUT_CHOICE_STAGE
    assert current.intake_session_id != p2_id
    assert not any(item.startswith(("sp:ire:", "sp:irn:"))
                   for item in _callbacks_of(stack))
    after = _session_state(stack, p2_id)
    assert after.intent["capability"] == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint


def test_alias_map_resolves_to_the_canonical_family():
    """Compatibility ids keep the canonical direction of the same action."""
    assert panel_handler._canonical_checkout_action("temp_ban") == "ban"
    assert panel_handler._canonical_checkout_action("permanent_ban") == "ban"
    assert panel_handler._canonical_checkout_action("ban_permanent") == "ban"
    assert panel_handler._canonical_checkout_action(
        "media_unrestrict") == "media_allow"
    assert panel_handler._canonical_checkout_action("mute") == "mute"

    # An aliased reverse direction is recognized against the open order ...
    assert panel_handler._is_reverse_action("unban", "temp_ban") is True
    assert panel_handler._is_reverse_action("unban", "permanent_ban") is True
    assert panel_handler._is_reverse_action(
        "media_restrict", "media_unrestrict") is True
    # ... and an alias of the SAME capability is not a reverse direction.
    assert panel_handler._is_reverse_action("ban", "permanent_ban") is False
    assert panel_handler._is_reverse_action(
        "media_allow", "media_unrestrict") is False
    assert "media_unrestrict" in panel_handler._reverse_actions_for(
        "media_restrict")
    assert {"temp_ban", "permanent_ban"} <= panel_handler._reverse_actions_for(
        "unban")


# ---------------------------------------------------------------------------
# Legitimate sibling edits keep the existing editor
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_target_edit_of_same_order_keeps_the_checkout():
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id

    await _click(stack, f"sp:ie:{p2.token}")
    await _click(stack, _field_data(stack, "target"))
    assert p2.stage == "awaiting_edit_target"

    other = FakeMessage("сообщение второго", user_id=OTHER, message_id=310,
                        chat_id=CHAT)
    stack.intake._llm.payload = json.dumps({
        "capability": None, "needs_clarification": False, "question": None,
    })
    answer = FakeMessage("нет, он", bot=stack.bot, message_id=1403,
                         reply_to_message=other)
    await panel_handler.shop_panel_pending_input(answer)

    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    assert session.intake_session_id == p2_id
    stored = _session_state(stack, p2_id)
    assert stored.intent["capability"] == "media_restrict"
    assert int(stored.intent["target_user_id"]) == OTHER
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_duration_edit_of_same_order_keeps_the_checkout():
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id

    await _click(stack, f"sp:ie:{p2.token}")
    await _click(stack, _field_data(stack, "duration"))
    duration_button = next(
        item for item in _callbacks_of(stack)
        if item.startswith("sp:ifd:") and ":3600" in item)
    await _click(stack, duration_button)

    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    assert session.intake_session_id == p2_id
    stored = _session_state(stack, p2_id)
    assert stored.intent["capability"] == "media_restrict"
    assert int(stored.intent["duration_seconds"]) == 3600
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_other_action_value_edit_of_same_order_keeps_the_checkout():
    """A sibling restriction capability is still an action-field value."""
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id

    await _open_action_editor(stack)
    callback = await _click(stack, _capability_data(stack, "mute"))
    assert "отдельным заказом" not in " ".join(
        item["text"] or "" for item in callback.answers)

    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    assert session.intake_session_id == p2_id
    stored = _session_state(stack, p2_id)
    assert stored.intent["capability"] == "mute"
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_reverse_request_for_another_target_keeps_old_order():
    """The new order targets the named participant; the old one is intact."""
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = _preview_fingerprint(stack, p2_id)
    stack.intake._llm.payload = _intake("media_allow")

    params = dict(_p3_plan("media_allow", relation="edit")["service_params"])
    params.update({"target_username": "other", "target_ref": "",
                   "target_label": ""})
    plan = parse_l1_plan(json.dumps({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "moderation", "service_action": "start",
        "service_params": params,
    }))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, разреши другому медиа",
                       message_id=1404)) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.intake_session_id != p2_id
    after = _session_state(stack, p2_id)
    assert after.intent["capability"] == "media_restrict"
    assert int(after.intent["target_user_id"]) == TARGET
    assert after.preview.get("fingerprint") == before_fingerprint
    assert stack.orders.store.list_by_user(BUYER) == []


# ---------------------------------------------------------------------------
# Foreign / stale / restart
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_foreign_user_reverse_callback_changes_nothing():
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = _preview_fingerprint(stack, p2_id)

    await _open_action_editor(stack)
    await _click(stack, f"sp:ifa:{p2.token}:unmute", user_id=OTHER)

    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.intake_session_id == p2_id
    after = _session_state(stack, p2_id)
    assert after.intent["capability"] == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_stale_reverse_callback_after_new_order_changes_nothing():
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = _preview_fingerprint(stack, p2_id)

    # A genuine separate order appears on top: the old card is superseded.
    stack.intake._llm.payload = _intake("media_allow")
    plan = parse_l1_plan(json.dumps(_p3_plan("media_allow", relation="edit")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, разреши @u6003 медиа",
                       message_id=1405)) is True
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.intake_session_id != p2_id

    await _click(stack, f"sp:ifa:{p2.token}:unmute")

    after = _session_state(stack, p2_id)
    assert after.intent["capability"] == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint
    assert panel_handler._sessions.get(CHAT, BUYER) is not None
    assert panel_handler._sessions.get(
        CHAT, BUYER).intake_session_id == current.intake_session_id
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_restart_keeps_reverse_turn_independent_and_old_order_intact():
    """After a restart the reverse turn still starts its own checkout.

    The short-lived panel window is lost, the durable intake is not.  The turn
    must not fall back to the edit-vs-new choice of the restored order, and a
    replayed old card must not reach that order.
    """
    stack = _reverse_stack(_p3_plan_payload())
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    old_token = p2.token
    before_fingerprint = _preview_fingerprint(stack, p2_id)
    before_revision = _session_state(stack, p2_id).revision

    panel_handler.reset_shop_panel_state()
    assert panel_handler._sessions.get(CHAT, BUYER) is None

    stack.intake._llm.payload = _intake("media_allow")
    plan = parse_l1_plan(json.dumps(_p3_plan("media_allow", relation="edit")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, снова разреши @u6003 медиа",
                       message_id=1406)) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.stage != panel_handler._CHECKOUT_CHOICE_STAGE
    assert current.intake_session_id != p2_id
    assert not any(item.startswith(("sp:ire:", "sp:irn:"))
                   for item in _callbacks_of(stack))

    # A replay of the old card cannot reach the durable order.
    await _click(stack, f"sp:ifa:{old_token}:unmute")
    after = _session_state(stack, p2_id)
    assert after.intent["capability"] == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint
    assert after.revision == before_revision
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
