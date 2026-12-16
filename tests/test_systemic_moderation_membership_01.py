"""SYSTEMIC-MODERATION-MEMBERSHIP-01 focused acceptance tests.

Drives the real product stack (purchase/order/grant/vote lifecycle +
action_directives/obligation_effects/DirectiveRunner + join router) with the
populated virtual Telegram chat.  Covers membership lifecycle independence:
voluntary exits/returns during active restrictions, exact finite terms, media
restoration, reverse cancellation of deferred obligations, long finite chains,
frozen vote eligibility on rejoin, manual admin lift fencing and canonical
read facts.  No phrase filters, no production identifiers.
"""
from __future__ import annotations

import datetime
from types import SimpleNamespace

import pytest
from aiogram.types import (
    Chat, ChatJoinRequest, ChatMemberBanned, ChatMemberLeft, ChatMemberMember,
    ChatMemberRestricted, ChatMemberUpdated, Message, Update, User,
)

from handlers import moderation_join
from services import current_state as cs
from services import managed_directives as md
from services import moderation_deferred
from services import moderation_interaction as interaction
from services import obligations_admin
from services import shop_moderation_intent as moderation
from services import shop_votes as votes
from services.shop_catalog import MappingSettings, ProductKey, ShopCatalog
from tests.support import vote_simulation as sim

POLL_SECONDS = 600


def _catalog():
    return ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 0,
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.moderation.tiers": [
            {"tier_id": "indefinite", "indefinite": True, "price_xtr": 0,
             "label": "бессрочно"},
            {"tier_id": "short", "duration_seconds": 3600,
             "price_xtr": 0, "label": "1 час"},
            {"tier_id": "short10", "duration_seconds": 600,
             "price_xtr": 0, "label": "10 минут"},
            {"tier_id": "long", "duration_seconds": 400 * 86400,
             "price_xtr": 0, "label": "400 дней"},
            {"tier_id": "twodays", "duration_seconds": 2 * 86400,
             "price_xtr": 0, "label": "2 дня"},
        ],
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": 86400,
        "shop.moderation.actions.unban.price_xtr": 0,
        "shop.moderation.actions.unban.pricing_mode": "fixed",
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unmute.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.media_allow.price_xtr": 0,
        "shop.moderation.actions.media_allow.pricing_mode": "fixed",
    }))


def _members():
    return {
        sim.DEFAULT_TARGET: "member",
        sim.DEFAULT_BUYER: "member",
        100: "member", 101: "member", 102: "member",
    }


async def _make_stack(tmp_path, **kwargs):
    kwargs.setdefault("price", 0)
    kwargs.setdefault("member_count", 6)
    kwargs.setdefault("members", _members())
    kwargs.setdefault("catalog", _catalog())
    return await sim.build_stack(tmp_path, **kwargs)


async def _open_and_approve(stack, *, capability="mute", duration=3600,
                            indefinite=False, target_left_at_cast=False,
                            schedule=None, effect_duration_seconds=None):
    from services import shop_vote_conditions as conditions
    no_duration = indefinite or duration is None
    doc = conditions.build_deterministic_document(
        capability=capability,
        duration_seconds=(None if no_duration else duration),
        cadence=1, target_scope="member",
        target_user_id=sim.DEFAULT_TARGET,
        target_username=f"u{sim.DEFAULT_TARGET}",
        target_label=f"U{sim.DEFAULT_TARGET}",
        initiator_user_id=sim.DEFAULT_BUYER, revision=1,
        decision_mode="poll", poll_duration_seconds=POLL_SECONDS,
        indefinite=indefinite, schedule=schedule,
        effect_duration_seconds=effect_duration_seconds)
    target = sim.moderation_target(
        duration_seconds=(0 if no_duration else duration),
        capability=capability)
    target["indefinite"] = bool(indefinite)
    if no_duration:
        target.pop("duration_seconds", None)
    order = await sim.purchase(
        stack, ProductKey.MODERATION, price=0,
        duration_seconds=(0 if no_duration else duration),
        target=target, vote_policy=doc)
    await sim.publish_via_worker(stack)
    vote = sim.latest_vote(stack, order.order_id)
    await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
    await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
    if target_left_at_cast:
        stack.session.members[sim.DEFAULT_TARGET] = "left"
    stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
    await stack.run_vote_worker()
    return order, stack.vote_store.get(vote.vote_id)


def _member_event(stack, user_id: int, *, joined: bool,
                  at: int | None = None):
    chat = Chat(id=sim.DEFAULT_CHAT, type="supergroup", title="Тестовая")
    user = User(id=int(user_id), is_bot=False, first_name=f"U{user_id}",
                username=f"u{user_id}")
    old = (ChatMemberLeft(user=user) if joined
           else ChatMemberMember(user=user))
    new = (ChatMemberMember(user=user) if joined
           else ChatMemberLeft(user=user))
    stamp = int(at if at is not None else stack.clock["now"])
    return ChatMemberUpdated(
        chat=chat, from_user=user,
        date=datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc),
        old_chat_member=old, new_chat_member=new)


async def _leave(stack, user_id: int):
    session = stack.session
    session.members[int(user_id)] = "left"
    session.member_permissions.pop(int(user_id), None)
    session.member_until.pop(int(user_id), None)
    moderation_join.setup_moderation_join(stack.db, stack.bot)
    await moderation_join.on_chat_member(
        _member_event(stack, user_id, joined=False))


async def _join(stack, user_id: int):
    session = stack.session
    session.members[int(user_id)] = "member"
    moderation_join.setup_moderation_join(stack.db, stack.bot)
    await moderation_join.on_chat_member(
        _member_event(stack, user_id, joined=True))


def _active_guards(active):
    return [d for d in active
            if str((d.targets or {}).get("kind") or "")
            == moderation_deferred.KIND]


@pytest.mark.asyncio
async def test_finite_mute_leave_return_restores_original_end(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        order, vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED, vote.failure_reason
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        applied_at = int(stack.clock["now"])
        original_end = applied_at + 3600
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        guards = _active_guards(active)
        assert len(guards) == 1
        assert int(guards[0].expires_at) == original_end
        first_calls = len(stack.session.restricted)
        # Leave during the active term (Telegram drops the native restriction).
        await _leave(stack, sim.DEFAULT_TARGET)
        stack.advance(600)
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        # Original authorized end preserved -- never reset/extended by return.
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
        assert len(stack.session.restricted) == first_calls + 1
        # After expiry a later return must not resurrect the cancelled term.
        stack.advance(original_end - int(stack.clock["now"]) + 5)
        stack.session.members[sim.DEFAULT_TARGET] = "left"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.restricted) == first_calls + 1
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_indefinite_mute_leave_return_restores_indefinite(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", indefinite=True)
        assert vote.state == votes.VOTE_EXECUTED, vote.failure_reason
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) == 0
        calls = len(stack.session.restricted)
        await _leave(stack, sim.DEFAULT_TARGET)
        stack.advance(30)
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) == 0
        assert len(stack.session.restricted) == calls + 1
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        assert guard.expires_at is None and int(guard.indefinite) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_media_restriction_leave_return_restores_and_respects_expiry(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="media_restrict", duration=3600,
            indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED, vote.failure_reason
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        assert original_end == int(stack.clock["now"]) + 3600
        perms = stack.session.member_permissions[sim.DEFAULT_TARGET]
        assert perms["can_send_photos"] is False
        assert perms["can_send_messages"] is True
        calls = len(stack.session.restricted)
        await _leave(stack, sim.DEFAULT_TARGET)
        stack.advance(120)
        # Reset permissions to a normal member as Telegram does after leave.
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        perms = stack.session.member_permissions[sim.DEFAULT_TARGET]
        assert perms["can_send_photos"] is False
        assert perms["can_send_messages"] is True
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
        assert len(stack.session.restricted) == calls + 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_with_durable_term_absence_never_supersedes_obligation(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        await _leave(stack, sim.DEFAULT_TARGET)
        # Reading/classifying another moderation request for the absent target
        # must not mistake membership absence for an external replacement.
        fence = await moderation.observe_moderation_resource(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, capability="mute")
        raw = await moderation.read_moderation_state(
            stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, db=stack.db,
            now=int(stack.clock["now"]))
        folded = await moderation.with_durable_term(
            stack.db, raw, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, capability="mute", fence=fence,
            now=int(stack.clock["now"]))
        assert folded.muted is True
        assert int(folded.mute_until) == original_end
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        # An extension requested while the target is absent preserves/extends
        # the original remaining term instead of starting from zero.
        decision = moderation.classify_intent(
            folded, {"capability": "mute", "duration_seconds": 600},
            chat_id=sim.DEFAULT_CHAT, user_id=sim.DEFAULT_TARGET,
            now=int(stack.clock["now"]), allow_absent=True)
        assert decision.ok, decision
        assert decision.outcome == interaction.OUTCOME_ACCUMULATED
        assert int(decision.effective_until) == original_end + 600
        # The original guard is still active; nothing was destroyed.
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_authorized_unban_cancels_deferred_obligation_while_absent(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        # Approved ban deferred because the target is absent and Telegram
        # rejected the native call.
        stack.session.ban_mode = "reject"
        original_make = stack.session.make_request

        async def reject_ban(bot, method, timeout=None):
            if type(method).__name__ == "BanChatMember":
                from aiogram.exceptions import TelegramBadRequest
                raise TelegramBadRequest(
                    method=None, message="Bad Request: USER_NOT_PARTICIPANT")
            return await original_make(bot, method, timeout=timeout)

        stack.session.make_request = reject_ban
        _order, ban_vote = await _open_and_approve(
            stack, capability="ban", indefinite=True, target_left_at_cast=True)
        assert ban_vote.result.get("effect_state") == "deferred"
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        # Authorized unban while the target is still absent.
        unban_order, unban_vote = await _open_and_approve(
            stack, capability="unban", duration=None, indefinite=False)
        assert unban_vote.state == votes.VOTE_EXECUTED, unban_vote.failure_reason
        assert unban_vote.result.get("effect_state") == "applied"
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        # The old ban obligation cannot resurrect on the later return.
        stack.session.ban_mode = "apply"
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] != "kicked"
        assert stack.session.banned == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_authorized_unmute_cancels_deferred_active_mute_while_absent(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        # Apply a finite mute normally, then target leaves; the guard keeps the
        # obligation.  An authorized unmute while absent cancels it.
        _order, mute_vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        assert mute_vote.state == votes.VOTE_EXECUTED
        await _leave(stack, sim.DEFAULT_TARGET)
        unmute_order, unmute_vote = await _open_and_approve(
            stack, capability="unmute", duration=None, indefinite=False)
        assert unmute_vote.state == votes.VOTE_EXECUTED, \
            unmute_vote.failure_reason
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_vote_return_after_join_matches_frozen_eligibility_policy(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        from services import shop_vote_conditions as conditions
        doc = conditions.build_deterministic_document(
            capability="mute", duration_seconds=600, cadence=1,
            target_scope="member", target_user_id=sim.DEFAULT_TARGET,
            target_username=f"u{sim.DEFAULT_TARGET}",
            target_label=f"U{sim.DEFAULT_TARGET}",
            initiator_user_id=sim.DEFAULT_BUYER, revision=1,
            decision_mode="poll", poll_duration_seconds=POLL_SECONDS)
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600),
            vote_policy=doc)
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 102, votes.OPTION_NO)
        # Voter 100 leaves and returns while the vote is open: durable join
        # evidence after opens_at must exclude that ballot at tally.
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        stack.session.members[100] = "left"
        await moderation_join.on_chat_member(
            _member_event(stack, 100, joined=False))
        stack.session.members[100] = "member"
        await moderation_join.on_chat_member(
            _member_event(stack, 100, joined=True))
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state != votes.VOTE_EXECUTED
        assert int(fresh.result.get("excluded_joined_after_start") or 0) == 1
        assert int(fresh.result.get("yes") or 0) == 1
        assert int(fresh.result.get("no") or 0) == 1
        assert stack.session.restricted == []
        assert any(
            str(e.get("action") or "") == "member_joined"
            for e in stack.vote_store.events(vote.vote_id))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_technical_loss_without_admin_cancellation_is_reapplied_by_reconcile(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        calls = len(stack.session.restricted)
        # The live restriction disappeared while the target stayed present,
        # with no Telegram ChatMemberUpdated from an administrator.  This is a
        # technical loss, not an authorized cancellation: the active guard
        # must re-apply the approved remaining term.  A membership row saying
        # "member" alone is not proof of an external admin action.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        from services import participant_directory
        await participant_directory.persist_membership(
            stack.db, sim.DEFAULT_CHAT,
            User(id=sim.DEFAULT_TARGET, is_bot=False,
                 first_name=f"U{sim.DEFAULT_TARGET}",
                 username=f"u{sim.DEFAULT_TARGET}"),
            status="member", is_member=True, source="bot_api_event",
            confidence=0.95, now=int(stack.clock["now"]) + 5)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 5)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
        assert len(stack.session.restricted) == calls + 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_finite_ban_deferred_return_keeps_original_end_and_expires(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="ban", duration=3600, indefinite=False,
            target_left_at_cast=True)
        assert vote.state == votes.VOTE_EXECUTED, vote.failure_reason
        assert vote.result.get("effect_state") == "deferred"
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))[0]
        original_end = int(guard.expires_at)
        assert original_end is not None
        stack.advance(600)
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
        bans = len(stack.session.banned)
        # Expire the original term; a later return must not resurrect the ban.
        stack.advance(original_end - int(stack.clock["now"]) + 5)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]))
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert len(stack.session.banned) == bans
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_long_finite_absence_renewal_skips_and_guard_restores_original_chain(
        tmp_path):
    from tests.test_p0_moderation_durable_hotfix_01 import _long_catalog
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=400 * 86400,
            indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED, vote.failure_reason
        start = int(stack.clock["now"])
        approved_end = start + 400 * 86400
        plan = interaction.plan_between(start, approved_end)
        first_end = plan.first.end
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == first_end
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        renewal = next(d for d in active
                       if str((d.targets or {}).get("kind") or "")
                       == "moderation_renewal")
        guard = next(d for d in active
                     if str((d.targets or {}).get("kind") or "")
                     == moderation_deferred.KIND)
        assert int(guard.targets["logical_end"]) == approved_end
        # Target is absent when the renewal slot arrives.
        stack.session.members[sim.DEFAULT_TARGET] = "left"
        stack.session.member_permissions.pop(sim.DEFAULT_TARGET, None)
        stack.session.member_until.pop(sim.DEFAULT_TARGET, None)
        import dataclasses as _dc
        stack.clock["now"] = first_end + 1
        runner = md.DirectiveRunner(
            stack.db,
            executor=md.build_tool_executor(
                None, stack.bot, db=stack.db,
                now_fn=lambda: first_end + 1),
            worker_id="systemic-long-renewal")
        result = await runner.run_directive(
            renewal.directive_id, now=first_end + 1)
        assert result.ok, result
        assert len(stack.session.restricted) == 1       # skipped, no call
        assert stack.session.members[sim.DEFAULT_TARGET] == "left"
        # Guard stays active and restores the remaining original window on
        # return without extending beyond the approved logical end.
        guard_row = await md.get_directive(stack.db, guard.directive_id)
        assert guard_row is not None and guard_row.state == md.STATE_ACTIVE
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == approved_end
        assert len(stack.session.restricted) == 2
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_deferred_obligation_canonical_facts_are_truthful(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        stack.session.ban_mode = "reject"
        original_make = stack.session.make_request

        async def reject_ban(bot, method, timeout=None):
            if type(method).__name__ == "BanChatMember":
                from aiogram.exceptions import TelegramBadRequest
                raise TelegramBadRequest(
                    method=None, message="Bad Request: USER_NOT_PARTICIPANT")
            return await original_make(bot, method, timeout=timeout)

        stack.session.make_request = reject_ban
        order, vote = await _open_and_approve(
            stack, capability="ban", indefinite=True, target_left_at_cast=True)
        assert vote.result.get("effect_state") == "deferred"
        entries, note = await obligations_admin.list_obligations(
            stack.db, chat_id=sim.DEFAULT_CHAT, include_global=True)
        assert note == ""
        matching = [e for e in entries
                    if e.order_id == order.order_id and e.live]
        assert matching
        assert f"{sim.DEFAULT_TARGET}" in matching[0].target_label
        assert "moderation_deferred" not in matching[0].target_label
        assert matching[0].description
        recorded = await cs.effective_end(
            stack.db, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, now=int(stack.clock["now"]))
        assert recorded is not None
        assert recorded["capability"] == "ban"
        assert recorded["enforcement"] == "deferred_obligation"
        assert recorded["end"]["indefinite"] is True
        actual = await cs.moderation_actual(
            stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, now=int(stack.clock["now"]))
        comparison = cs.compare_moderation(actual, recorded)
        assert comparison["recorded_active"] is True
        assert comparison["recorded_enforcement"] == "deferred_obligation"
        assert comparison["mismatch"] is True
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_repeated_exit_return_keeps_original_term_each_time(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        calls = len(stack.session.restricted)
        for step in range(2):
            await _leave(stack, sim.DEFAULT_TARGET)
            stack.advance(60 + step * 30)
            await _join(stack, sim.DEFAULT_TARGET)
            assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
            assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
                == original_end
            assert len(stack.session.restricted) == calls + step + 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restart_preserves_active_guard_and_restores_on_return(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        await _leave(stack, sim.DEFAULT_TARGET)
        stack = await sim.restart(stack)
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_temporary_bot_permission_loss_keeps_pending_guard(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        await _leave(stack, sim.DEFAULT_TARGET)
        stack.session.bot_can_restrict = False
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        # The obligation is not destroyed by a temporary permission loss.
        guard = _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        assert guard
        assert guard[0].state == md.STATE_ACTIVE
        stack.session.bot_can_restrict = True
        await moderation_deferred.trigger_deferred_for_target(
            stack.db, stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, event_key="rights-restored",
            now=int(stack.clock["now"]))
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_target_exit_during_open_vote_does_not_annul_approved_result(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        from services import shop_vote_conditions as conditions
        doc = conditions.build_deterministic_document(
            capability="mute", duration_seconds=None, cadence=1,
            target_scope="member", target_user_id=sim.DEFAULT_TARGET,
            target_username=f"u{sim.DEFAULT_TARGET}",
            target_label=f"U{sim.DEFAULT_TARGET}",
            initiator_user_id=sim.DEFAULT_BUYER, revision=1,
            decision_mode="poll", poll_duration_seconds=POLL_SECONDS,
            indefinite=True)
        target = sim.moderation_target(duration_seconds=0, capability="mute")
        target["indefinite"] = True
        target.pop("duration_seconds", None)
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=0,
            target=target, vote_policy=doc)
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        # Target leaves while the vote is still open.
        await _leave(stack, sim.DEFAULT_TARGET)
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED, fresh.failure_reason
        assert fresh.result.get("effect_state") == "deferred"
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_one_shot_kick_of_absent_target_never_becomes_deferred_ban(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        order, vote = await _open_and_approve(
            stack, capability="kick", duration=None, indefinite=False,
            target_left_at_cast=True)
        assert vote.state == votes.VOTE_EXECUTED, vote.failure_reason
        assert stack.session.banned == []
        assert not any(
            str((d.targets or {}).get("kind") or "")
            == moderation_deferred.KIND
            for d in await md.list_directives(
                stack.db, states=(md.STATE_ACTIVE,), limit=None))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_media_allow_of_absent_target_cancels_pending_restriction(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="media_restrict", duration=3600,
            indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED, vote.failure_reason
        await _leave(stack, sim.DEFAULT_TARGET)
        allow_order, allow_vote = await _open_and_approve(
            stack, capability="media_allow", duration=None, indefinite=False)
        assert allow_vote.state == votes.VOTE_EXECUTED, \
            allow_vote.failure_reason
        assert not _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
        await _join(stack, sim.DEFAULT_TARGET)
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_join_handler_with_renamed_user_uses_trusted_user_id(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=False)
        stack.advance(10)
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=True, username="RenamedNewNick",
            first_name="НовоеИмя")
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_offline_missed_join_restores_mute_from_recorded_absence(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=3600, indefinite=False)
        original_end = int(stack.session.member_until[sim.DEFAULT_TARGET])
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=False)
        stack = await sim.restart(stack)
        # Target returned while the bot was offline (no event received).
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        await stack.lifecycle.recover_stale(limit=10)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == original_end
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_periodic_occurrence_guard_restores_within_active_window(
        tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        day = 86400
        order, vote = await _open_and_approve(
            stack, capability="mute", duration=2 * day, indefinite=False,
            schedule={"kind": "interval", "every": day},
            effect_duration_seconds=8 * 3600)
        assert vote.state == votes.VOTE_EXECUTED, vote.failure_reason
        assert vote.result.get("effect_state") == "scheduled"
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        periodic = next(d for d in active
                        if str((d.targets or {}).get("kind") or "")
                        == "moderation_periodic")
        due = int(periodic.next_due_at or 0)
        assert due > int(stack.clock["now"])
        stack.clock["now"] = due
        runner = md.DirectiveRunner(
            stack.db,
            executor=md.build_tool_executor(
                None, stack.bot, db=stack.db, now_fn=lambda: due),
            worker_id="periodic-occurrence-test")
        run_result = await runner.run_once(now=due)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        occurrence_end = due + 8 * 3600
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == occurrence_end
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        occ_guard = next(
            d for d in active
            if str((d.targets or {}).get("kind") or "")
            == moderation_deferred.KIND)
        assert int(occ_guard.expires_at) == occurrence_end
        stack.advance(600)
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=False)
        stack.advance(600)
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=True)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == occurrence_end
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_target_exit_between_payment_and_publication_does_not_cancel(
        tmp_path):
    from services import shop_vote_conditions as conditions
    stack = await _make_stack(tmp_path)
    try:
        doc = conditions.build_deterministic_document(
            capability="ban", duration_seconds=None, cadence=1,
            target_scope="member", target_user_id=sim.DEFAULT_TARGET,
            target_username=f"u{sim.DEFAULT_TARGET}",
            target_label=f"U{sim.DEFAULT_TARGET}",
            initiator_user_id=sim.DEFAULT_BUYER, revision=1,
            decision_mode="poll", poll_duration_seconds=POLL_SECONDS,
            indefinite=True)
        target = sim.moderation_target(duration_seconds=0, capability="ban")
        target["indefinite"] = True
        target.pop("duration_seconds", None)
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=0,
            target=target, vote_policy=doc)
        stack.session.exit_chat(sim.DEFAULT_TARGET)
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        assert vote.state == votes.VOTE_OPEN
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED, fresh.failure_reason
        assert fresh.result.get("effect_state") == "deferred"
    finally:
        await stack.close()


class _UnbanLLM:
    def __init__(self, payload: str):
        self.payload = payload

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        return self.payload


@pytest.mark.asyncio
async def test_natural_unban_preview_for_absent_target_with_active_obligation(
        tmp_path):
    import json
    from services import participant_directory
    from services.shop_moderation_intake import ShopModerationIntake, STATUS_PREVIEW
    stack = await _make_stack(tmp_path)
    try:
        await _leave(stack, sim.DEFAULT_TARGET)
        user = SimpleNamespace(
            id=sim.DEFAULT_TARGET, username=f"u{sim.DEFAULT_TARGET}",
            first_name=f"U{sim.DEFAULT_TARGET}", last_name="", is_bot=False)
        await participant_directory.persist_identity(
            stack.db, user, source="test", confidence=1.0,
            now=int(stack.clock["now"]))
        await participant_directory.persist_membership(
            stack.db, sim.DEFAULT_CHAT, user, status="left",
            is_member=False, source=participant_directory.SOURCE_BOT_EVENT,
            confidence=0.95, now=int(stack.clock["now"]))
        conn = getattr(stack.db, "db", stack.db)
        now = int(stack.clock["now"])
        await conn.execute(
            "INSERT INTO action_directives "
            "(directive_id, owner_user_id, chat_id, scope_key, source_kind, "
            "state, trigger_json, steps_json, targets_json, created_at, "
            "updated_at, idempotency_key, indefinite) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("legacy-ban-guard", sim.DEFAULT_BUYER, sim.DEFAULT_CHAT,
             f"chat:{sim.DEFAULT_CHAT}", "shop_order", "active",
             json.dumps({"kind": "event", "event": "moderation_target_join"}),
             json.dumps([{"action": "moderation"}]), json.dumps({
                 "kind": moderation_deferred.KIND, "capability": "ban",
                 "target_user_id": sim.DEFAULT_TARGET,
                 "chat_id": sim.DEFAULT_CHAT, "indefinite": True}),
             now, now, "legacy-ban-guard", 1))
        await conn.commit()
        intake = ShopModerationIntake(
            store=stack.vote_store, service=stack.service,
            llm=_UnbanLLM(json.dumps({
                "capability": "unban", "target_username": "u5005",
                "needs_clarification": False})),
            now_fn=lambda: int(stack.clock["now"]), db=stack.db, aliases={})

        async def _no_plan(**_kwargs):
            return None, None, ""

        intake._plan_vote = _no_plan
        outcome = await intake.describe(
            user_id=sim.DEFAULT_BUYER, chat_id=sim.DEFAULT_CHAT,
            product_key="moderation", text="Бот, разбань U5005", reply=None)
        assert outcome.status == STATUS_PREVIEW, (outcome.status, outcome.reason, outcome.missing)
        assert int(outcome.preview["intent"]["target_user_id"]) \
            == sim.DEFAULT_TARGET
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_indefinite_directive_gets_join_guard_on_return(
        tmp_path):
    import json
    stack = await _make_stack(tmp_path)
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", indefinite=True)
        assert vote.state == votes.VOTE_EXECUTED
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        guard = _active_guards(active)[0]
        conn = getattr(stack.db, "db", stack.db)
        targets = dict(guard.targets)
        targets["kind"] = "moderation_indefinite"
        now = int(stack.clock["now"])
        await conn.execute(
            "DELETE FROM action_directives WHERE directive_id=?",
            (guard.directive_id,))
        await conn.execute(
            "INSERT INTO action_directives "
            "(directive_id, owner_user_id, chat_id, scope_key, source_kind, "
            "state, trigger_json, steps_json, targets_json, grant_id, "
            "grant_generation, order_id, revision, generation, created_at, "
            "updated_at, idempotency_key, indefinite) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("legacy-indef", guard.owner_user_id, guard.chat_id,
             guard.scope_key, guard.source_kind, "active",
             json.dumps({"kind": "event",
                         "event": f"moderation-indefinite:{vote.vote_id}"}),
             json.dumps([{"action": "moderation"}]), json.dumps(targets),
             guard.grant_id, guard.grant_generation, guard.order_id, 1, 1,
             now, now, "legacy-indef-key", 1))
        await conn.commit()
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=False)
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=True)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) == 0
        legacy_row = await md.get_directive(stack.db, "legacy-indef")
        assert legacy_row is not None and legacy_row.state \
            == md.STATE_CANCELLED
        assert _active_guards(await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_join_evidence_spools_under_db_lock_and_excludes_return(
        tmp_path):
    import asyncio
    import json
    import sqlite3
    import time
    from pathlib import Path
    from services import participant_directory
    from services import shop_vote_conditions as conditions

    stack = await _make_stack(tmp_path)
    previous_runtime = participant_directory.get_runtime()
    try:
        doc = conditions.build_deterministic_document(
            capability="mute", duration_seconds=600, cadence=1,
            target_scope="member", target_user_id=sim.DEFAULT_TARGET,
            target_username=f"u{sim.DEFAULT_TARGET}",
            target_label=f"U{sim.DEFAULT_TARGET}",
            initiator_user_id=sim.DEFAULT_BUYER, revision=1,
            decision_mode="poll", poll_duration_seconds=POLL_SECONDS)
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600),
            vote_policy=doc)
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 102, votes.OPTION_NO)
        # Production middleware owns the membership row; this test exercises
        # the vote join-evidence path itself under an external SQLite lock.
        participant_directory.set_runtime(
            participant_directory.ParticipantDirectory(
                stack.db, bot=stack.bot))
        await stack.membership_transition(100, joined=False)
        lock_conn = sqlite3.connect(stack.path, timeout=0)
        try:
            lock_conn.execute("BEGIN IMMEDIATE")
            started = time.monotonic()
            await asyncio.wait_for(
                stack.membership_transition(100, joined=True), timeout=2.0)
            elapsed = time.monotonic() - started
            assert elapsed < 1.5
            spool_dir = Path(str(stack.path) + ".vote_spool")
            entries = sorted(spool_dir.glob("*.json"))
            assert any('"kind":"member_join"' in p.read_text(encoding="utf-8")
                       for p in entries)
        finally:
            try:
                lock_conn.rollback()
            finally:
                lock_conn.close()
        flushed = await stack.lifecycle.flush_pending_ballots(limit=50)
        assert int(flushed.get("drained") or 0) >= 1
        assert int(flushed.get("remaining") or 0) == 0
        assert any(
            str(e.get("action") or "") == "member_joined"
            and "user=100" in str(e.get("detail") or "")
            for e in stack.vote_store.events(vote.vote_id))
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state != votes.VOTE_EXECUTED
        assert int(fresh.result.get("excluded_joined_after_start") or 0) == 1
        assert int(fresh.result.get("yes") or 0) == 1
        assert int(fresh.result.get("no") or 0) == 1
    finally:
        participant_directory.set_runtime(previous_runtime)
        await stack.close()


@pytest.mark.asyncio
async def test_active_renewal_lookup_survives_more_than_200_directives(
        tmp_path):
    import json
    from tests.test_p0_moderation_durable_hotfix_01 import _long_catalog
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=400 * 86400,
            indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        guard = _active_guards(active)[0]
        renewal = next(d for d in active
                       if str((d.targets or {}).get("kind") or "")
                       == "moderation_renewal")
        assert int(renewal.targets["sub_index"]) == 1
        conn = getattr(stack.db, "db", stack.db)
        now = int(stack.clock["now"])
        rows = []
        for index in range(205):
            rows.append((
                f"filler-{index:04d}", sim.DEFAULT_BUYER, sim.DEFAULT_CHAT,
                guard.scope_key, "free", "active",
                json.dumps({"kind": "at", "at": now + 1000}),
                json.dumps([{"action": "noop"}]),
                json.dumps({"kind": "filler"}),
                now - 100000 + index, now - 100000 + index,
                f"filler-key-{index:04d}"))
        await conn.executemany(
            "INSERT INTO action_directives "
            "(directive_id, owner_user_id, chat_id, scope_key, source_kind, "
            "state, trigger_json, steps_json, targets_json, created_at, "
            "updated_at, idempotency_key) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        await conn.commit()
        ctx = SimpleNamespace(
            obligation_id=guard.obligation_id, chat_id=sim.DEFAULT_CHAT)
        assert await moderation_deferred._renewal_owns_window(
            stack.db, ctx, guard.targets, 1) is True
        assert await moderation_deferred._has_active_renewal(
            stack.db, ctx, guard.targets) is True
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_long_finite_renewal_rights_loss_retries_and_recovers(
        tmp_path):
    from aiogram.exceptions import TelegramForbiddenError
    from tests.test_p0_moderation_durable_hotfix_01 import _long_catalog
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=400 * 86400,
            indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED
        start = int(stack.clock["now"])
        approved_end = start + 400 * 86400
        plan = interaction.plan_between(start, approved_end)
        first_end = plan.first.end
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        renewal = next(d for d in active
                       if str((d.targets or {}).get("kind") or "")
                       == "moderation_renewal")
        lost = {"on": True}
        original = stack.session.make_request

        async def make_request(bot, method, timeout=None):
            if lost["on"] and type(method).__name__ == "RestrictChatMember":
                raise TelegramForbiddenError(
                    method=None,
                    message="Forbidden: bot is not an administrator")
            return await original(bot, method, timeout=timeout)

        stack.session.make_request = make_request
        stack.clock["now"] = first_end + 1
        runner = md.DirectiveRunner(
            stack.db,
            executor=md.build_tool_executor(
                None, stack.bot, db=stack.db,
                now_fn=lambda: int(stack.clock["now"])),
            worker_id="renewal-rights-test")
        await runner.run_once(now=first_end + 1)
        row = await md.get_directive(stack.db, renewal.directive_id)
        assert row is not None and row.state == md.STATE_ACTIVE
        assert int(row.next_due_at) > first_end + 1
        assert len(stack.session.restricted) == 1
        lost["on"] = False
        stack.clock["now"] = int(row.next_due_at)
        await runner.run_once(now=int(row.next_due_at))
        fresh = await md.get_directive(stack.db, renewal.directive_id)
        assert fresh is not None and fresh.state == md.STATE_COMPLETED
        calls = [c for c in stack.session.restricted
                 if int(c["user_id"]) == sim.DEFAULT_TARGET]
        assert len(calls) == 2
        assert int(calls[-1]["until_date"]) == approved_end
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_renewal_absent_skip_migrates_guard_and_restores(
        tmp_path):
    from tests.test_p0_moderation_durable_hotfix_01 import _long_catalog
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        _order, vote = await _open_and_approve(
            stack, capability="mute", duration=400 * 86400,
            indefinite=False)
        assert vote.state == votes.VOTE_EXECUTED
        start = int(stack.clock["now"])
        approved_end = start + 400 * 86400
        plan = interaction.plan_between(start, approved_end)
        first_end = plan.first.end
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        guard = _active_guards(active)[0]
        renewal = next(d for d in active
                       if str((d.targets or {}).get("kind") or "")
                       == "moderation_renewal")
        conn = getattr(stack.db, "db", stack.db)
        # Simulate a deployed legacy long-finite chain: renewal only, no guard.
        await conn.execute(
            "DELETE FROM action_directives WHERE directive_id=?",
            (guard.directive_id,))
        await conn.commit()
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=False)
        stack.clock["now"] = first_end + 1
        runner = md.DirectiveRunner(
            stack.db,
            executor=md.build_tool_executor(
                None, stack.bot, db=stack.db,
                now_fn=lambda: int(stack.clock["now"])),
            worker_id="legacy-renewal-absent")
        await runner.run_directive(renewal.directive_id, now=first_end + 1)
        assert len(stack.session.restricted) == 1
        fresh_active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        guards = _active_guards(fresh_active)
        assert len(guards) == 1
        assert int(guards[0].targets["logical_start"]) == start
        assert int(guards[0].targets["logical_end"]) == approved_end
        await stack.membership_transition(
            sim.DEFAULT_TARGET, joined=True)
        assert stack.session.members[sim.DEFAULT_TARGET] == "restricted"
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) \
            == approved_end
        assert len(stack.session.restricted) == 2
    finally:
        await stack.close()
