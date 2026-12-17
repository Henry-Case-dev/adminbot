"""P0 regression: authorized durable moderation survives real re-entry.

Drives the real ``aiogram`` Dispatcher + ``ParticipantObservationMiddleware``
+ ``moderation_join_router`` + active directive runner over the populated
virtual Telegram stand.  The bug fixed here was that a membership row updated
to ``member`` by middleware/join handling made reconciliation treat a still
active approved obligation as a legitimate external lift and skip it.
"""
from __future__ import annotations

import datetime

import pytest
from aiogram import Dispatcher
from aiogram.types import (
    Chat, ChatMemberBanned, ChatMemberLeft, ChatMemberMember,
    ChatMemberUpdated, Message, Update, User,
)

from handlers import moderation_join
from handlers.participant_sync import ParticipantObservationMiddleware
from services import managed_directives as md
from services import moderation_deferred
from services import participant_directory
from tests.support import vote_simulation as sim
from tests.test_systemic_moderation_membership_01 import (
    _active_guards,
    _make_stack,
    _open_and_approve,
)

def _detach_join_router() -> None:
    """Keep the module-singleton router include-able by other test modules."""
    router = moderation_join.moderation_join_router
    parent = router.parent_router
    if parent is not None:
        try:
            if router in parent.sub_routers:
                parent.sub_routers.remove(router)
        except Exception:      # noqa: BLE001
            pass
        router._parent_router = None


def _join_dispatcher() -> Dispatcher:
    _detach_join_router()
    dp = Dispatcher()
    dp.update.outer_middleware(ParticipantObservationMiddleware())
    dp.include_router(moderation_join.moderation_join_router)
    return dp


def _chat_member_event(*, joined: bool, at: int,
                       banned: bool = False) -> ChatMemberUpdated:
    chat = Chat(id=sim.DEFAULT_CHAT, type="supergroup", title="Тестовая")
    user = User(id=sim.DEFAULT_TARGET, is_bot=False,
                first_name=f"U{sim.DEFAULT_TARGET}",
                username=f"u{sim.DEFAULT_TARGET}")
    if banned:
        old = ChatMemberMember(user=user)
        new = ChatMemberBanned(user=user, until_date=0)
    elif joined:
        old = ChatMemberLeft(user=user)
        new = ChatMemberMember(user=user)
    else:
        old = ChatMemberMember(user=user)
        new = ChatMemberLeft(user=user)
    return ChatMemberUpdated(
        chat=chat, from_user=user,
        date=datetime.datetime.fromtimestamp(at, datetime.timezone.utc),
        old_chat_member=old, new_chat_member=new)


def _new_members_message(*, at: int, mid: int) -> Message:
    user = User(id=sim.DEFAULT_TARGET, is_bot=False,
                first_name=f"U{sim.DEFAULT_TARGET}",
                username=f"u{sim.DEFAULT_TARGET}")
    return Message(
        message_id=mid,
        date=datetime.datetime.fromtimestamp(at, datetime.timezone.utc),
        chat=Chat(id=sim.DEFAULT_CHAT, type="supergroup", title="Тестовая"),
        from_user=user,
        new_chat_members=[user])


async def _setup_join_runtime(stack):
    participant_directory.set_runtime(
        participant_directory.ParticipantDirectory(
            stack.db, bot=stack.bot))
    moderation_join.setup_moderation_join(stack.db, stack.bot)
    return _join_dispatcher()


async def _feed_update(dp: Dispatcher, stack, update_id: int, **fields):
    await dp.feed_update(
        stack.bot, Update(update_id=update_id, **fields))


async def _teardown_join_runtime():
    _detach_join_router()
    participant_directory.set_runtime(None)


@pytest.mark.asyncio
async def test_real_dispatcher_join_event_reapplies_active_ban(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="ban", indefinite=True)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        assert guard
        bans_before = len(stack.session.banned)
        # Technical loss of the previously confirmed ban: the target is once
        # again present in Telegram before the real join update arrives.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        dp = await _setup_join_runtime(stack)
        event = _chat_member_event(
            joined=True, at=int(stack.clock["now"]) + 10)
        stack.clock["now"] += 10
        stack.now = datetime.datetime.fromtimestamp(
            stack.clock["now"], datetime.timezone.utc)
        await _feed_update(
            dp, stack, 9001, chat_member=event)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == bans_before + 1
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
    finally:
        await _teardown_join_runtime()
        await stack.close()


@pytest.mark.asyncio
async def test_member_row_overwritten_before_reconcile_still_reapplies_ban(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="ban", indefinite=True)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        assert guard
        assert str((guard[0].targets or {}).get("deferred_reason") or "") in (
            "applied_absent_guard", "applied_guard",
            "reconciled_applied_guard")
        bans_before = len(stack.session.banned)
        # The target is present in Telegram and the canonical membership row
        # was already overwritten to member by the observation middleware /
        # join handling.  In the old code reconcile saw membership False and
        # skipped the still-authorized guard.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        user = User(id=sim.DEFAULT_TARGET, is_bot=False,
                    first_name=f"U{sim.DEFAULT_TARGET}",
                    username=f"u{sim.DEFAULT_TARGET}")
        await participant_directory.persist_membership(
            stack.db, sim.DEFAULT_CHAT, user,
            status="member", is_member=True,
            source=participant_directory.SOURCE_BOT_EVENT,
            confidence=0.95, now=int(stack.clock["now"]) + 5)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 5)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == bans_before + 1
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
    finally:
        await stack.close()


def _admin_lift_event(*, old, new, at: int, actor_id: int = 9001):
    admin = User(id=int(actor_id), is_bot=False,
                 first_name="OtherAdmin", username="other_admin")
    return ChatMemberUpdated(
        chat=Chat(id=sim.DEFAULT_CHAT, type="supergroup", title="Тестовая"),
        from_user=admin,
        date=datetime.datetime.fromtimestamp(at, datetime.timezone.utc),
        old_chat_member=old, new_chat_member=new)


async def _cancel_audit_row(stack, directive_id: str):
    import sqlite3
    con = sqlite3.connect(stack.path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            "SELECT action, state, reason, actor_user_id, actor_source "
            "FROM action_directive_audit WHERE directive_id=? "
            "ORDER BY audit_id DESC LIMIT 1", (directive_id,)).fetchone()
        return dict(row) if row is not None else None
    finally:
        con.close()


def _priority_off(monkeypatch):
    from services import shop_config

    async def _off(chat_id):
        return False

    monkeypatch.setattr(shop_config, "admin_authority_priority", _off)


@pytest.mark.asyncio
async def test_external_admin_lift_of_ban_cancels_active_obligation_and_is_not_fought(
        tmp_path, monkeypatch):
    _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="ban", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        old = stack.session._member(sim.DEFAULT_TARGET, status="kicked")
        # Another administrator lifts the ban: Telegram reports from_user=admin
        # and new status left (unbanned).  This is legitimate, not a return.
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        new = stack.session._member(sim.DEFAULT_TARGET, status="left")
        dp = await _setup_join_runtime(stack)
        stack.clock["now"] += 5
        stack.now = datetime.datetime.fromtimestamp(
            stack.clock["now"], datetime.timezone.utc)
        await _feed_update(
            dp, stack, 9101, chat_member=_admin_lift_event(
                old=old, new=new, at=int(stack.clock["now"])))
        canceled = await md.get_directive(stack.db, guard.directive_id)
        assert canceled is not None
        assert canceled.state == md.STATE_CANCELLED
        assert canceled.reason == "external_admin_lift"
        audit = await _cancel_audit_row(stack, guard.directive_id)
        assert audit is not None
        assert audit["actor_user_id"] == 9001
        assert audit["actor_source"] == "telegram_admin"
        assert audit["reason"] == "external_admin_lift"
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        # Reconciliation and a later return must not resurrect the lifted ban.
        bans_before = len(stack.session.banned)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 10)
        stack.session.join_chat(sim.DEFAULT_TARGET)
        await _feed_update(
            dp, stack, 9102, chat_member=_chat_member_event(
                joined=True, at=int(stack.clock["now"]) + 20))
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 30)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.banned) == bans_before
    finally:
        await _teardown_join_runtime()
        await stack.close()


@pytest.mark.asyncio
async def test_external_admin_lift_of_mute_cancels_active_obligation_and_is_not_fought(
        tmp_path, monkeypatch):
    _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", indefinite=True)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        new = stack.session._member(sim.DEFAULT_TARGET, status="member")
        dp = await _setup_join_runtime(stack)
        stack.clock["now"] += 5
        stack.now = datetime.datetime.fromtimestamp(
            stack.clock["now"], datetime.timezone.utc)
        await _feed_update(
            dp, stack, 9103, chat_member=_admin_lift_event(
                old=old, new=new, at=int(stack.clock["now"])))
        canceled = await md.get_directive(stack.db, guard.directive_id)
        assert canceled is not None and canceled.state == md.STATE_CANCELLED
        assert canceled.reason == "external_admin_lift"
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        calls = len(stack.session.restricted)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 10)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.restricted) == calls
    finally:
        await _teardown_join_runtime()
        await stack.close()


@pytest.mark.asyncio
async def test_external_admin_lift_of_media_restriction_cancels_and_is_not_fought(
        tmp_path, monkeypatch):
    _priority_off(monkeypatch)
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="media_restrict", duration=3600)
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        old = stack.session._member(sim.DEFAULT_TARGET, status="restricted")
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        new = stack.session._member(sim.DEFAULT_TARGET, status="member")
        dp = await _setup_join_runtime(stack)
        stack.clock["now"] += 5
        stack.now = datetime.datetime.fromtimestamp(
            stack.clock["now"], datetime.timezone.utc)
        await _feed_update(
            dp, stack, 9104, chat_member=_admin_lift_event(
                old=old, new=new, at=int(stack.clock["now"])))
        canceled = await md.get_directive(stack.db, guard.directive_id)
        assert canceled is not None and canceled.state == md.STATE_CANCELLED
        assert canceled.reason == "external_admin_lift"
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        calls = len(stack.session.restricted)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 10)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.restricted) == calls
    finally:
        await _teardown_join_runtime()
        await stack.close()


@pytest.mark.asyncio
async def test_delayed_new_chat_members_does_not_restore_member_after_kick(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="ban", indefinite=True)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        # Telegram confirmed the kick and the middleware recorded that fact.
        user = User(id=sim.DEFAULT_TARGET, is_bot=False,
                    first_name=f"U{sim.DEFAULT_TARGET}",
                    username=f"u{sim.DEFAULT_TARGET}")
        await participant_directory.persist_membership(
            stack.db, sim.DEFAULT_CHAT, user,
            status="kicked", is_member=False,
            source=participant_directory.SOURCE_BOT_EVENT,
            confidence=0.95, now=int(stack.clock["now"]) + 11)
        dp = await _setup_join_runtime(stack)
        # A delayed service-message fallback from the join races the confirmed
        # kick.  It must not overwrite canonical membership to member while a
        # live authorized guard exists.
        message = _new_members_message(
            at=int(stack.clock["now"]) + 11, mid=555001)
        stack.clock["now"] += 11
        stack.now = datetime.datetime.fromtimestamp(
            stack.clock["now"], datetime.timezone.utc)
        await _feed_update(
            dp, stack, 9002, message=message)
        row = await stack.db.get_tg_membership(
            sim.DEFAULT_CHAT, sim.DEFAULT_TARGET)
        assert row is not None
        assert str(row.get("status") or "") == "kicked"
        assert not bool(row.get("is_member"))
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
    finally:
        await _teardown_join_runtime()
        await stack.close()
