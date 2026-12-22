"""MODERATION-INDEPENDENT-REQUEST-01 — reverse action is a new order.

The open checkout stores one action capability.  A request for the opposite
direction (mute→unmute, media restriction→media restore, ban→unban) belongs to
a different purchasable capability with its own price, vote and effect.  The
L1 relation field is semantic input, but it cannot turn one capability into
another: when the model labels such a turn ``relation=edit``, the panel must
still start the normal independent checkout instead of offering to overwrite
the open order's action.

These tests use the real panel handler, durable intake, catalog pricing and
card rendering; only Telegram transport and the participant directory are
simulated.  No phrase/keyword table is added: the check is over canonical
capability names and the same durable snapshot the checkout already uses.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import action_grants as grants
from services import effect_authority
from services import obligation_model as obligations
from services import shop_grants
from services import shop_moderation_intent as moderation
from services.database import DatabaseService
from services.direct_l1 import parse_l1_plan
from tests.test_moderation_open_checkout_context_01 import (
    CHAT,
    BUYER,
    OTHER,
    P2_INTAKE,
    P2_L1_RAW,
    TARGET,
    _callbacks,
    _last_view,
    _open_p2,
    _values,
    _target,
)
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import (
    FakeCallback,
    FakeMessage,
    NOW as STACK_NOW,
    make_intake,
    make_stack,
)


def _reverse_stack(payload: str):
    """Stack with the reverse actions priced (one-shot fixed prices)."""
    values = _values()
    values.update({
        "shop.moderation.actions.media_allow.price_xtr": 0,
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 0,
    })
    stack = make_stack(effects=_effects(), values=values,
                       usernames={TARGET: "u6003", OTHER: "other"})
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    make_intake(stack, payload=payload)
    return stack


def _p3_plan(action: str, *, relation: str = "edit", duration=None,
             match_media: str = "") -> dict:
    return {
        "action": "reply",
        "request_kind": "managed_service",
        "service_id": "moderation",
        "service_action": "start",
        "service_params": {
            "description": "снять ограничение",
            "duration_seconds": duration,
            "action": action,
            "target_username": "u6003",
            "target_label": "",
            "target_ref": "",
            "relation": relation,
            "indefinite": False,
            "schedule": None,
            "match_media": match_media,
            "effect_duration_seconds": None,
        },
    }


def _intake(capability: str, *, duration=None, cadence=None,
            match_media=None) -> str:
    return json.dumps({
        "capability": capability,
        "duration_seconds": duration,
        "indefinite": False,
        "cadence": cadence,
        "match_media": match_media,
        "effect_duration_seconds": None,
        "schedule": None,
        "target_ref": "reply",
        "target_username": "u6003",
        "target_mention": None,
        "reason": None,
        "needs_clarification": False,
        "question": None,
    })


def _message(stack, text="Бот, снова разреши @u6003 отправлять медиа",
             *, message_id=1200):
    return FakeMessage(text, bot=stack.bot, message_id=message_id,
                       reply_to_message=_target())


def _session_state(stack, session_id):
    stored = stack.intake_store.session(session_id)
    assert stored is not None
    return stored


@pytest.mark.asyncio
async def test_media_allow_with_edit_relation_starts_new_order():
    """P3 media restore is independent even when L1 says relation=edit."""
    stack = _reverse_stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before = _session_state(stack, p2_id)
    before_fingerprint = before.preview.get("fingerprint")
    before_duration = before.preview.get("duration_seconds")
    stack.intake._llm.payload = _intake("media_allow")

    plan = parse_l1_plan(json.dumps(_p3_plan("unmute", relation="edit")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack)) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    # The no-active-restriction refusal is truthful in this fixture; what
    # matters is that the turn is a separate order, never an edit choice.
    assert current.stage in ("intake_preview", "intake_error"), current.stage
    assert current.intake_session_id != p2_id
    callbacks = _callbacks(_last_view(stack))
    assert not any(item.startswith(("sp:ire:", "sp:irn:"))
                   for item in callbacks), callbacks

    after = _session_state(stack, p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint
    assert after.preview.get("duration_seconds") == before_duration == 172800

    # P2 is untouched; the new attempt is a separate panel token/session.
    assert _session_state(stack, p2_id).intent["capability"] == \
        "media_restrict"
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_unmute_from_open_mute_starts_new_order():
    """The same formal reverse boundary also covers a plain mute."""
    mute_intake = json.dumps({
        "capability": "mute",
        "duration_seconds": 3600,
        "indefinite": False,
        "cadence": None,
        "match_media": None,
        "effect_duration_seconds": None,
        "schedule": None,
        "target_ref": "reply",
        "target_username": "u6003",
        "target_mention": None,
        "reason": None,
        "needs_clarification": False,
        "question": None,
    })
    stack = _reverse_stack(mute_intake)
    mute_plan = parse_l1_plan(json.dumps({
        **P2_L1_RAW,
        "service_params": {
            **P2_L1_RAW["service_params"],
            "description": "замутить @u6003 на час",
            "duration_seconds": 3600,
            "action": "mute",
            "match_media": "",
        },
    }))
    assert mute_plan is not None
    message = FakeMessage("Бот, замуть @u6003 на час", bot=stack.bot,
                          message_id=1100, reply_to_message=_target())
    assert await panel_handler.execute_service_request(
        mute_plan, message) is True
    mute_session = panel_handler._sessions.get(CHAT, BUYER)
    assert mute_session is not None and mute_session.stage == "intake_preview"
    mute_id = mute_session.intake_session_id
    before = _session_state(stack, mute_id)
    assert before.intent["capability"] == "mute"

    stack.intake._llm.payload = _intake("unmute")
    plan = parse_l1_plan(json.dumps(_p3_plan("unmute", relation="edit")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, размуть @u6003",
                       message_id=1201)) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.stage in ("intake_preview", "intake_error"), current.stage
    assert current.intake_session_id != mute_id
    assert not any(item.startswith(("sp:ire:", "sp:irn:"))
                   for item in _callbacks(_last_view(stack)))
    after = _session_state(stack, mute_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "mute"
    assert stack.orders.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_non_reverse_action_change_keeps_edit_or_new_choice():
    """A different, non-reverse action still gets the explicit choice."""
    stack = _reverse_stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    stack.intake._llm.payload = _intake(
        "delete_new_messages", duration=172800, cadence=1,
        match_media="photo")
    plan = parse_l1_plan(json.dumps(_p3_plan(
        "delete_new_messages", relation="edit", duration=172800,
        match_media="photo")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, удаляй новые фото @u6003 двое суток")
    ) is True
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.stage == panel_handler._CHECKOUT_CHOICE_STAGE
    assert current.intake_session_id == p2_id
    callbacks = _callbacks(_last_view(stack))
    assert any(item.startswith("sp:ire:") for item in callbacks), callbacks
    assert any(item.startswith("sp:irn:") for item in callbacks), callbacks
    assert not any(item.startswith("sp:ic:") for item in callbacks), callbacks
    assert _session_state(stack, p2_id).intent["capability"] == \
        "media_restrict"


def test_reverse_map_is_formal_and_covers_both_directions():
    reverse = panel_handler._REVERSE_CHECKOUT_ACTIONS
    assert "unmute" in reverse["mute"]
    assert "mute" in reverse["unmute"]
    assert "unban" in reverse["ban"]
    assert "ban" in reverse["unban"]
    assert "unmute" in reverse["media_restrict"]
    assert "media_allow" in reverse["media_restrict"]
    assert "media_restrict" in reverse["media_allow"]
    assert "kick" not in reverse
    assert "delete_new_messages" not in reverse


@pytest.mark.asyncio
async def test_new_independent_request_keeps_structured_duration():
    """A new order after an open P2 keeps the L1 172800 s term."""
    stack = _reverse_stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before = _session_state(stack, p2_id)
    before_fingerprint = before.preview.get("fingerprint")
    stack.intake._llm.payload = _intake(
        "delete_new_messages", duration=172800, cadence=1,
        match_media="photo")
    plan = parse_l1_plan(json.dumps(_p3_plan(
        "delete_new_messages", relation="new", duration=172800,
        match_media="photo")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _message(stack, "Бот, удаляй новые фото @u6003 двое суток")
    ) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.stage == "intake_preview"
    assert current.intake_session_id != p2_id
    p3 = _session_state(stack, current.intake_session_id)
    assert p3.state == "preview"
    assert p3.intent["capability"] == "delete_new_messages"
    assert p3.preview.get("duration_seconds") == 172800
    assert p3.preview.get("price_xtr") == 75
    after = _session_state(stack, p2_id)
    assert after.preview.get("duration_seconds") == 172800
    assert after.preview.get("fingerprint") == before_fingerprint
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_choice_new_keeps_172800_duration():
    """The explicit "separate order" choice keeps the structured term."""
    stack = _reverse_stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before = _session_state(stack, p2_id)
    before_fingerprint = before.preview.get("fingerprint")
    stack.intake._llm.payload = _intake(
        "delete_new_messages", duration=172800, cadence=1,
        match_media="photo")
    plan = parse_l1_plan(json.dumps(_p3_plan(
        "delete_new_messages", relation="edit", duration=172800,
        match_media="photo")))
    assert plan is not None
    message = FakeMessage(
        "Бот, удаляй новые фото @u6003 двое суток", bot=stack.bot,
        message_id=1300, reply_to_message=_target())
    assert await panel_handler.execute_service_request(plan, message) is True
    callbacks = _callbacks(_last_view(stack))
    new_cb = next(item for item in callbacks if item.startswith("sp:irn:"))
    await panel_handler.shop_panel_callback(FakeCallback(
        new_cb, bot=stack.bot,
        message=FakeMessage("выбор", bot=stack.bot, message_id=1301,
                            reply_to_message=_target())))

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.stage == "intake_preview"
    assert current.intake_session_id != p2_id
    p3 = _session_state(stack, current.intake_session_id)
    assert p3.state == "preview"
    assert p3.preview.get("duration_seconds") == 172800
    assert p3.preview.get("price_xtr") == 75
    assert _session_state(stack, p2_id).preview.get("fingerprint") == \
        before_fingerprint
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_media_allow_from_active_restriction_builds_new_preview(tmp_path):
    """With a real applied media restriction, the reverse request previews.

    The open P2 preview stays untouched even though the target already has a
    shop-applied media restriction; P3 is a separate order.  The effect and
    its provenance are written by the real moderation executor, not a fixture.
    """
    stack = _reverse_stack(P2_INTAKE)
    db = DatabaseService(str(tmp_path / "reverse-active.db"))
    await db.initialize()
    shop_grants.install_shop_capabilities()
    moment = int(STACK_NOW.timestamp())
    try:
        p2 = await _open_p2(stack)
        p2_id = p2.intake_session_id
        before = _session_state(stack, p2_id)
        before_fingerprint = before.preview.get("fingerprint")

        grant_result = await grants.issue_grant(
            db, kind=grants.KIND_MODERATION, owner_user_id=BUYER,
            chat_id=CHAT, capabilities=("shop_moderation_action",),
            scope={"params": {"capability": "media_restrict",
                              "target_user_id": TARGET, "chat_id": CHAT}},
            source_kind=grants.SOURCE_SYSTEM,
            ttl_seconds=30 * 24 * 3600, now=moment)
        assert grant_result.issued and grant_result.grant is not None
        authority = effect_authority.AuthorityContext(
            obligation_id=obligations.new_obligation_id(),
            grant_id=grant_result.grant.grant_id,
            grant_generation=grant_result.grant.generation,
            scope_key=grants.scope_key_for(CHAT),
            capability="shop_moderation_action",
            target={"capability": "media_restrict",
                    "target_user_id": TARGET, "chat_id": CHAT},
            operation_key="reverse-active-origin",
            actor_user_id=BUYER, basis="system")

        restricted_until = moment + 3600
        original_member = stack.bot.get_chat_member

        async def _get_chat_member(chat_id, user_id):
            if int(user_id) == TARGET:
                return SimpleNamespace(
                    status="restricted", is_member=True,
                    until_date=restricted_until,
                    can_send_messages=True, can_send_photos=False,
                    can_send_videos=False, can_send_documents=False,
                    can_send_audios=False, can_send_voice_notes=False,
                    can_send_video_notes=False, can_send_polls=True,
                    can_send_other_messages=False,
                    can_add_web_page_previews=True)
            return await original_member(chat_id, user_id)

        async def _restrict_chat_member(**_kwargs):
            return True

        stack.bot.get_chat_member = _get_chat_member
        stack.bot.restrict_chat_member = _restrict_chat_member
        origin = await moderation.execute_capability(
            stack.bot, chat_id=CHAT,
            intent={"capability": "media_restrict",
                    "target_user_id": TARGET, "duration_seconds": 3600},
            until_ts=restricted_until, authority=authority, db=db,
            now=moment)
        assert origin.ok, origin.reason
        stack.intake._db = db
        stack.intake._llm.payload = _intake("media_allow")

        plan = parse_l1_plan(json.dumps(_p3_plan("unmute", relation="edit")))
        assert plan is not None
        assert await panel_handler.execute_service_request(
            plan, _message(stack)) is True

        current = panel_handler._sessions.get(CHAT, BUYER)
        assert current is not None and current.stage == "intake_preview"
        assert current.intake_session_id != p2_id
        p3 = _session_state(stack, current.intake_session_id)
        assert p3.state == "preview"
        assert p3.intent["capability"] == "media_allow"
        assert p3.intent["target_user_id"] == TARGET
        assert p3.preview.get("price_xtr") == 0
        callbacks = _callbacks(_last_view(stack))
        assert any(item.startswith("sp:ic:") for item in callbacks), callbacks
        assert not any(item.startswith(("sp:ire:", "sp:irn:"))
                       for item in callbacks), callbacks
        after = _session_state(stack, p2_id)
        assert after.state == "preview"
        assert after.intent["capability"] == "media_restrict"
        assert after.preview.get("fingerprint") == before_fingerprint
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        await db.close()


# ---------------------------------------------------------------------------
# Live P3 reverse shapes (evidence/virtual-semantic-p3-live/reverse)
# ---------------------------------------------------------------------------
#: The dedicated L1 description of both live reverse turns.  It names the
#: direction in words and the target only by @username; the structured action
#: was ``unmute_media`` in attempt 1 and empty in attempt 3.  The specialized
#: parse named ``media_allow`` in both cases.
LIVE_REVERSE_DESCRIPTION = "разрешить @u6003 отправлять медиа"


def _live_reverse_plan(action: str, *, relation: str = "edit") -> dict:
    return _p3_plan(action, relation=relation, duration=172800,
                    match_media="media")


def _live_reverse_intake() -> str:
    """The exact specialized parse recorded for both live reverse turns."""
    return json.dumps({
        "capability": "media_allow", "duration_seconds": None,
        "indefinite": False, "cadence": None, "match_media": None,
        "effect_duration_seconds": None, "schedule": None,
        "target_ref": "p7", "target_username": "u6003",
        "target_mention": None, "reason": None,
        "needs_clarification": False, "question": None,
    })


async def _applied_media_restriction(tmp_path):
    """Stack with an open P2 preview and a real applied media restriction.

    The restriction is executed by the real moderation executor with its real
    grant/obligation provenance; only the Telegram member state is virtual.
    Without an applied restriction a media restore correctly answers
    ``not_restricted``, which is a different contract.
    """
    stack = _reverse_stack(P2_INTAKE)
    db = DatabaseService(str(tmp_path / "reverse-live.db"))
    await db.initialize()
    shop_grants.install_shop_capabilities()
    moment = int(STACK_NOW.timestamp())
    p2 = await _open_p2(stack)
    grant_result = await grants.issue_grant(
        db, kind=grants.KIND_MODERATION, owner_user_id=BUYER,
        chat_id=CHAT, capabilities=("shop_moderation_action",),
        scope={"params": {"capability": "media_restrict",
                          "target_user_id": TARGET, "chat_id": CHAT}},
        source_kind=grants.SOURCE_SYSTEM,
        ttl_seconds=30 * 24 * 3600, now=moment)
    assert grant_result.issued and grant_result.grant is not None
    authority = effect_authority.AuthorityContext(
        obligation_id=obligations.new_obligation_id(),
        grant_id=grant_result.grant.grant_id,
        grant_generation=grant_result.grant.generation,
        scope_key=grants.scope_key_for(CHAT),
        capability="shop_moderation_action",
        target={"capability": "media_restrict",
                "target_user_id": TARGET, "chat_id": CHAT},
        operation_key="reverse-live-origin",
        actor_user_id=BUYER, basis="system")
    restricted_until = moment + 3600
    original_member = stack.bot.get_chat_member

    async def _get_chat_member(chat_id, user_id):
        if int(user_id) == TARGET:
            return SimpleNamespace(
                status="restricted", is_member=True,
                until_date=restricted_until,
                can_send_messages=True, can_send_photos=False,
                can_send_videos=False, can_send_documents=False,
                can_send_audios=False, can_send_voice_notes=False,
                can_send_video_notes=False, can_send_polls=True,
                can_send_other_messages=False,
                can_add_web_page_previews=True)
        return await original_member(chat_id, user_id)

    async def _restrict_chat_member(**_kwargs):
        return True

    stack.bot.get_chat_member = _get_chat_member
    stack.bot.restrict_chat_member = _restrict_chat_member
    origin = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "media_restrict",
                "target_user_id": TARGET, "duration_seconds": 3600},
        until_ts=restricted_until, authority=authority, db=db, now=moment)
    assert origin.ok, origin.reason
    stack.intake._db = db
    return stack, db, p2


def _live_reverse_confirm(stack) -> str:
    callbacks = _callbacks(_last_view(stack))
    assert any(item.startswith("sp:ic:") for item in callbacks), callbacks
    assert not any(item.startswith(("sp:ire:", "sp:irn:"))
                   for item in callbacks), callbacks
    return next(item for item in callbacks if item.startswith("sp:ic:"))


async def _run_live_reverse(tmp_path, action: str):
    stack, db, p2 = await _applied_media_restriction(tmp_path)
    try:
        p2_id = p2.intake_session_id
        before = _session_state(stack, p2_id)
        old_confirm = _live_reverse_confirm(stack)
        stack.intake._llm.payload = _live_reverse_intake()
        plan = parse_l1_plan(json.dumps(_live_reverse_plan(action)))
        assert plan is not None
        assert await panel_handler.execute_service_request(
            plan, _message(stack, "Бот, теперь разреши @u6003 отправлять медиа",
                           message_id=1500)) is True

        current = panel_handler._sessions.get(CHAT, BUYER)
        assert current is not None and current.stage == "intake_preview"
        assert current.intake_session_id != p2_id, current.intake_session_id
        new = _session_state(stack, current.intake_session_id)
        assert new.state == "preview", new
        assert new.intent["capability"] == "media_allow", new.intent
        assert new.intent["target_user_id"] == TARGET, new.intent
        # The restore is one-shot; the restriction's stored term is not
        # carried into the independent order.
        assert new.preview.get("duration_seconds") is None, new.preview
        new_confirm = _live_reverse_confirm(stack)
        after = _session_state(stack, p2_id)
        assert after.state == "preview"
        assert after.intent["capability"] == "media_restrict"
        assert after.preview.get("fingerprint") == \
            before.preview.get("fingerprint")
        assert after.preview.get("duration_seconds") == 172800
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        # The old card's confirm cannot apply the new action: its fingerprint
        # no longer matches the session's current preview.
        await panel_handler.shop_panel_callback(FakeCallback(
            old_confirm, bot=stack.bot,
            message=FakeMessage("old card", bot=stack.bot, message_id=1001)))
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert _session_state(stack, p2_id).state == "preview"

        # The new card's confirm is the live action it renders.
        await panel_handler.shop_panel_callback(FakeCallback(
            new_confirm, bot=stack.bot,
            message=FakeMessage("new card", bot=stack.bot, message_id=1002)))
        orders = stack.orders.store.list_by_user(BUYER)
        assert len(orders) == 1, orders
        assert orders[0].quote.terms["params"]["capability"] == "media_allow"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_live_unmute_media_action_starts_independent_media_allow(
        tmp_path):
    """Live attempt 1: the real L1 token ``unmute_media`` + ``relation=edit``."""
    await _run_live_reverse(tmp_path, "unmute_media")


@pytest.mark.asyncio
async def test_live_empty_action_reverse_starts_independent_media_allow(
        tmp_path):
    """Live attempt 3: an empty L1 action cannot suppress the reverse turn.

    The strict reverse map cannot classify an empty action before the
    specialized parse, so the intake starts the independent session from the
    parse's own ``media_allow`` capability.  The open ``media_restrict`` order
    stays untouched and its card's confirm is rejected by the changed
    fingerprint.
    """
    await _run_live_reverse(tmp_path, "")


# ---------------------------------------------------------------------------
# Pre-L1 reply to the live card while the action editor is open
# ---------------------------------------------------------------------------
def _card_reply(stack, session) -> SimpleNamespace:
    """A real reply *to the live checkout card* (the bot's question)."""
    owner = panel_handler._owner_delivery_for(
        panel_handler._session_logical(session))
    ephemeral = (int(owner.ephemeral_message_id or 0)
                 if owner is not None and owner.transport == "ephemeral"
                 else 0)
    telegram = (int(owner.telegram_message_id or 0)
                if owner is not None and owner.transport == "private" else 0)
    reply = SimpleNamespace(
        message_id=0 if ephemeral else telegram,
        from_user=SimpleNamespace(
            id=int(stack.bot.id), username="permsoc_bot",
            first_name="Базовичок", last_name="", is_bot=True))
    if ephemeral:
        reply.ephemeral_message_id = ephemeral
    return reply


@pytest.mark.asyncio
async def test_reply_to_live_card_in_action_editor_cannot_flip_the_order(
        tmp_path):
    """The pre-L1 reply path cannot rewrite the open order's capability.

    ``_shop_panel_pending_input`` accepts a reply to the live checkout card
    before L1 and, in ``awaiting_edit_action``, sends its text straight to
    ``intake.edit_field(field="action")``.  A reverse direction must be
    refused by the durable intake itself: the open order, its fingerprint,
    revision and card stay as they were, and no order/invoice/precheckout is
    created.  The target has a real applied media restriction, so this is the
    live shape and not a free-order fixture.
    """
    stack, db, p2 = await _applied_media_restriction(tmp_path)
    try:
        p2_id = p2.intake_session_id
        before = _session_state(stack, p2_id)
        assert before.state == "preview"
        assert before.intent["capability"] == "media_restrict"
        p2.stage = "awaiting_edit_action"
        stack.intake._llm.payload = _live_reverse_intake()

        message = FakeMessage(
            "Бот, снова разреши @u6003 отправлять медиа", bot=stack.bot,
            message_id=1700, reply_to_message=_card_reply(stack, p2))
        # The pre-L1 path itself must consume the turn: it may not fall through
        # to L1 and start an order silently, and it may not write an edit.
        assert await panel_handler._shop_panel_pending_input(message) is True

        answers = [text for text, _kwargs in message.answers]
        assert any("отдельным заказом" in text for text in answers), answers

        after = _session_state(stack, p2_id)
        assert after.state == "preview"
        assert after.intent["capability"] == "media_restrict"
        assert after.preview.get("fingerprint") == \
            before.preview.get("fingerprint")
        assert after.revision == before.revision
        assert after.preview.get("duration_seconds") == 172800
        # Neither a new order/invoice nor a precheckout answer was produced
        # for the open checkout.
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.bot.precheckout == []
        # The live card itself was not rewritten.
        assert stack.bot.edited == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_reply_to_live_card_in_action_editor_keeps_sibling_edit(tmp_path):
    """A same-direction sibling edit through the same reply path still works.

    The refusal added at the durable intake boundary must not turn the action
    editor into a dead end: a non-reverse capability typed as a reply to the
    live card updates the same open order and its card, exactly as the
    callback selection does.
    """
    stack, db, p2 = await _applied_media_restriction(tmp_path)
    try:
        p2_id = p2.intake_session_id
        before = _session_state(stack, p2_id)
        p2.stage = "awaiting_edit_action"
        stack.intake._llm.payload = _intake("mute", duration=172800)

        message = FakeMessage(
            "Бот, лучше просто замуть @u6003 на двое суток", bot=stack.bot,
            message_id=1701, reply_to_message=_card_reply(stack, p2))
        assert await panel_handler._shop_panel_pending_input(message) is True

        assert message.answers == [], message.answers
        after = _session_state(stack, p2_id)
        assert after.intent["capability"] == "mute", after.intent
        assert after.revision > before.revision
        assert after.preview.get("fingerprint") != \
            before.preview.get("fingerprint")
        current = panel_handler._sessions.get(CHAT, BUYER)
        assert current is not None and current.intake_session_id == p2_id
        assert current.stage == "intake_preview", current.stage
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.bot.precheckout == []
        assert any("Замутить" in str(item.get("text") or "")
                   for item in stack.bot.edited), stack.bot.edited
    finally:
        await db.close()
