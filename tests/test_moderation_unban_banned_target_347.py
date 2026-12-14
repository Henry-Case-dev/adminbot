"""MODERATION-UNBAN-BANNED-FIX-01 — known banned target stays resolvable.

Live 2.58.347 defect: after a real finite ban, «Бот, разбань U11» answered
«Этот участник сейчас не в чате» (``target_not_member``) although the target
was a known chat participant whose *current* status was exactly ``kicked``.
A reverse action must receive the identity of a known participant even when a
current ban makes ``getChatMember`` return a non-member status.  An arbitrary
stranger and a participant who genuinely left must still be refused.
"""
from __future__ import annotations

import json

import pytest

from services import addressee_resolution as addr
from services import participant_directory as pd
from services import shop_moderation_intent as mi
from tests.test_moderation_natural_target_resolution import LightWorkerDb
from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    OTHER,
    TARGET,
    FakeBot,
    STATUS_NOT_OWNER,
    STATUS_PREVIEW,
    _close,
    _stack,
)

USERNAME = "u5005"
NAME = "U11"


def _payload(capability, **extra):
    body = {"capability": capability, "needs_clarification": False}
    body.update(extra)
    return json.dumps(body)


def _kicked_db(*, membership="kicked"):
    return LightWorkerDb([{
        "user_id": TARGET, "first_name": NAME, "last_name": "",
        "username": USERNAME, "membership_status": membership,
    }])


def _kicked_bot(*, status="kicked"):
    return FakeBot(statuses={TARGET: status},
                   usernames={TARGET: USERNAME}, names={TARGET: NAME})


def _stub_plan(stack):
    """Skip the unrelated shop-origin/timer planning for a preview card."""
    async def _no_plan(**_kwargs):
        return None, None, ""

    stack.intake._plan_vote = _no_plan


async def _preview_unban(stack):
    _stub_plan(stack)
    return await stack.intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, разбань U11", reply=None)


@pytest.mark.asyncio
async def test_banned_identity_resolution_is_opt_in_and_preserves_default():
    """The canonical resolver only broadens when the caller asks for it."""
    db = _kicked_db()
    bot = _kicked_bot()

    candidate, status = await addr.resolve_explicit_identity(
        USERNAME, "username", chat_id=CHAT, db=db, bot=bot)
    assert candidate is None
    assert status == pd.NOT_MEMBER

    candidate, status = await addr.resolve_explicit_identity(
        USERNAME, "username", chat_id=CHAT, db=db, bot=bot,
        allow_banned=True)
    assert status == pd.RESOLVED
    assert candidate is not None
    assert int(candidate.user_id) == TARGET
    assert candidate.username == USERNAME
    assert candidate.name == NAME

    # A genuinely absent identity is never revived by the reverse allowance.
    unknown, unknown_status = await addr.resolve_explicit_identity(
        "GhostUser", "username", chat_id=CHAT, db=db, bot=_kicked_bot(),
        allow_banned=True)
    assert unknown is None
    assert unknown_status not in (pd.RESOLVED, pd.NOT_MEMBER)


@pytest.mark.asyncio
async def test_banned_numeric_id_and_display_name_resolve_for_reverse():
    db = _kicked_db()
    bot = _kicked_bot()
    by_id = await pd.ParticipantDirectory(db, bot=bot).resolve_user_id(
        str(TARGET), CHAT, allow_banned=True)
    assert by_id.status == pd.RESOLVED
    assert by_id.match is not None and by_id.match.user_id == TARGET
    by_name = await pd.ParticipantDirectory(db, bot=bot).resolve_display_name(
        NAME, CHAT, allow_banned=True)
    assert by_name.status == pd.RESOLVED
    assert by_name.match is not None and by_name.match.user_id == TARGET

    # Default callers keep the old honest membership answer.
    default = await pd.ParticipantDirectory(db, bot=bot).resolve_user_id(
        str(TARGET), CHAT)
    assert default.status == pd.NOT_MEMBER


@pytest.mark.asyncio
async def test_left_participant_is_not_revived_even_for_reverse():
    db = _kicked_db(membership="left")
    bot = _kicked_bot(status="left")
    candidate, status = await addr.resolve_explicit_identity(
        USERNAME, "username", chat_id=CHAT, db=db, bot=bot,
        allow_banned=True)
    assert candidate is None
    assert status == pd.NOT_MEMBER


@pytest.mark.asyncio
async def test_natural_unban_of_kicked_target_reaches_preview(tmp_path):
    stack = _stack(tmp_path, db=_kicked_db(), bot=_kicked_bot(),
                   llm_payload=_payload("unban", target_username=USERNAME))
    try:
        outcome = await _preview_unban(stack)
        assert outcome.status == STATUS_PREVIEW, outcome
        intent = outcome.preview["intent"]
        assert intent["capability"] == "unban"
        assert int(intent["target_user_id"]) == TARGET
        assert intent["target_username"] == USERNAME
        assert NAME in intent["target_label"]
        assert "@" not in intent["target_username"]
        assert "не в чате" not in (outcome.text or "")
        assert "не в чате" not in (outcome.question or "")
        # Preview is not a purchase and creates no order.
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_l1_plan_target_of_reverse_action_keeps_known_banned_identity(
        tmp_path):
    # The first semantic read (L1) names the participant and the action, while
    # the specialized parse intentionally omits the target.  The plan target
    # must still be resolved for the reverse direction.
    stack = _stack(tmp_path, db=_kicked_db(), bot=_kicked_bot(),
                   llm_payload=_payload("unban"))
    try:
        async def _no_plan(**_kwargs):
            return None, None, ""

        stack.intake._plan_vote = _no_plan
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, разбань U11", reply=None,
            established={"action": "unban", "target_username": NAME})
        assert outcome.status == STATUS_PREVIEW, outcome
        intent = outcome.preview["intent"]
        assert int(intent["target_user_id"]) == TARGET
        assert intent["target_label"] == NAME
        assert intent["target_username"] == USERNAME
        assert "разбанить" in (outcome.text or "").lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_non_reverse_action_still_refuses_kicked_target(tmp_path):
    stack = _stack(tmp_path, db=_kicked_db(), bot=_kicked_bot(),
                   llm_payload=_payload("mute", duration_seconds=600,
                                        target_username=USERNAME))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть U11 на 10 минут", reply=None)
        assert outcome.status != STATUS_PREVIEW
        assert "target_not_member" in tuple(outcome.missing or ())
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unban_preview_is_owner_scoped_and_creates_no_order(tmp_path):
    stack = _stack(tmp_path, price=0, secret=None, db=_kicked_db(),
                   bot=_kicked_bot(),
                   llm_payload=_payload("unban", target_username=USERNAME))
    try:
        preview = await _preview_unban(stack)
        assert preview.status == STATUS_PREVIEW, preview
        # A foreign user can never confirm somebody else's reverse card.
        foreign = await stack.intake.confirm(
            user_id=OTHER, chat_id=CHAT, session_id=preview.session_id)
        assert foreign.status == STATUS_NOT_OWNER
        assert stack.orders.store.list_by_user(OTHER) == []
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_verify_target_reverse_allows_only_a_live_ban():
    bot = _kicked_bot()
    kicker = dict(chat_id=CHAT, user_id=TARGET, needs_restrict=True,
                  needs_delete=False, buyer_user_id=BUYER,
                  capability=mi.CAP_UNBAN)
    facts = await mi.verify_target(bot, reverse=True, **kicker)
    assert facts.ok, facts
    assert facts.status == "kicked"
    assert facts.username == USERNAME
    assert facts.name == NAME

    # Without the reverse allowance the same state stays an honest refusal.
    plain = await mi.verify_target(bot, **kicker)
    assert not plain.ok and plain.reason == "target_not_member"

    # A participant who left is not a ban and cannot be "unbanned".
    left = await mi.verify_target(
        _kicked_bot(status="left"), reverse=True,
        **{**kicker, "capability": mi.CAP_UNBAN})
    assert not left.ok and left.reason == "target_not_member"


async def _first_clarification(stack, *, text, payload):
    """Open a checkout that is waiting for the participant identity."""
    stack.llm.payload = payload
    first = await stack.intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text=text, reply=None)
    assert first.status == "clarification", first
    assert "target" in tuple(first.missing or ()), first
    return first


async def _answer_with_id(stack, first, *, value):
    # A bare numeric id is the formal answer the checkout waits for; it must
    # not depend on another model call to reinterpret the number.
    return await stack.intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text=str(value), reply=None, session_id=first.session_id)


@pytest.mark.asyncio
async def test_numeric_target_answer_of_unban_resolves_a_banned_member(
        tmp_path):
    """The identity-answer entry point follows the same reverse allowance.

    A user can answer the bot's own target question with the bare Telegram id.
    For an open reverse checkout that id may be a currently banned participant
    and must still reach the preview, not "participant is not in the chat".
    """
    stack = _stack(tmp_path, db=_kicked_db(), bot=_kicked_bot(),
                   llm_payload=_payload("unban"))
    try:
        first = await _first_clarification(
            stack, text="Бот, разбань", payload=_payload("unban"))
        # The shop-origin reverse gate is a separate purchase invariant and is
        # not the identity-resolution mechanism under test here.
        _stub_plan(stack)
        second = await _answer_with_id(stack, first, value=TARGET)
        assert second.status == STATUS_PREVIEW, second
        assert second.session_id == first.session_id
        intent = second.preview["intent"]
        assert intent["capability"] == "unban"
        assert int(intent["target_user_id"]) == TARGET
        assert "не в чате" not in (second.text or "")
        assert "не в чате" not in (second.question or "")
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_numeric_target_answer_of_forward_action_still_refuses_ban(
        tmp_path):
    """A forward action keeps the honest membership answer for a banned id."""
    stack = _stack(tmp_path, db=_kicked_db(), bot=_kicked_bot(),
                   llm_payload=_payload("mute", duration_seconds=600))
    try:
        first = await _first_clarification(
            stack, text="Бот, замуть на 10 минут",
            payload=_payload("mute", duration_seconds=600))
        second = await _answer_with_id(stack, first, value=TARGET)
        assert second.status != STATUS_PREVIEW
        assert "target_not_member" in tuple(second.missing or ())
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_numeric_target_answer_of_unban_refuses_a_member_who_left(
        tmp_path):
    """A person who genuinely left is not revived by the reverse allowance."""
    stack = _stack(tmp_path, db=_kicked_db(membership="left"),
                   bot=_kicked_bot(status="left"),
                   llm_payload=_payload("unban"))
    try:
        first = await _first_clarification(
            stack, text="Бот, разбань", payload=_payload("unban"))
        second = await _answer_with_id(stack, first, value=TARGET)
        assert second.status != STATUS_PREVIEW
        assert "target_not_member" in tuple(second.missing or ())
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)
