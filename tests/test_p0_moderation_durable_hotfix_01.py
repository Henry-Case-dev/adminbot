"""P0-MODERATION-DURABLE-HOTFIX-01 focused acceptance tests.

These drive the real product stack (purchase/order/grant/vote lifecycle +
existing action_directives/obligation_effects runner) with the simulated
Telegram boundary.  They cover absent-target approved bans, durable deferred
obligations, join-triggered immediate execution (no LLM), offline recovery,
duplicate events, lost API response, cancellation/expiry, and generic audited
restoration of an existing failed/cancelled approved order.
"""
from __future__ import annotations

import asyncio
import datetime
import importlib.util
import json
import threading
import time
from pathlib import Path
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram import Dispatcher
from aiogram.types import (
    Chat, ChatJoinRequest, ChatMemberLeft, ChatMemberMember,
    ChatMemberUpdated, Message, Update, User,
)

from handlers import moderation_join
from services import action_grants
from services import managed_directives as md
from services import moderation_deferred
from services import moderation_restoration
from services import obligation_effects as effects
from services import obligation_model as obligations
from services import shop_moderation_intent as moderation
from services import moderation_interaction
from services import shop_vote_conditions as conditions
from services import shop_votes as votes
from services.shop_catalog import MappingSettings, ProductKey, ShopCatalog
from services.shop_orders import OrderStatus
from tests.support import vote_simulation as sim

POLL_SECONDS = 600


def _long_catalog():
    return ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 0,
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.moderation.tiers": [
            {"tier_id": "long", "duration_seconds": 400 * 86400,
             "price_xtr": 0, "label": "long"},
            {"tier_id": "short", "duration_seconds": 600,
             "price_xtr": 0, "label": "short"},
        ],
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": 86400,
    }))


def _catalog():
    return ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 0,
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.moderation.tiers": [
            {"tier_id": "ban-inf", "indefinite": True, "price_xtr": 0,
             "label": "бессрочно"},
            {"tier_id": "short-10", "duration_seconds": 600,
             "price_xtr": 0, "label": "10 мин"},
        ],
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": 86400,
        "shop.moderation.actions.unban.price_xtr": 0,
        "shop.moderation.actions.unban.pricing_mode": "fixed",
    }))


async def _make_stack(tmp_path, **kwargs):
    kwargs.setdefault("price", 0)
    kwargs.setdefault("member_count", 6)
    kwargs.setdefault("members", _members())
    kwargs.setdefault("catalog", _catalog())
    return await sim.build_stack(tmp_path, **kwargs)


def _members():
    return {
        sim.DEFAULT_TARGET: "member",
        sim.DEFAULT_BUYER: "member",
        100: "member", 101: "member", 102: "member",
    }


def _install_ban_mode(stack, mode: str):
    """Install one stateful Telegram ban boundary behavior for the test."""
    session = stack.session
    session.ban_mode = str(mode)
    if getattr(session, "_hotfix_ban_wrapped", False):
        return
    original = session.make_request

    async def make_request(bot, method, timeout=None):
        if type(method).__name__ != "BanChatMember":
            return await original(bot, method, timeout=timeout)
        uid = int(method.user_id)
        mode_now = getattr(session, "ban_mode", "apply")
        if mode_now == "reject":
            session.unsupported.pop() if session.unsupported else None
            raise TelegramBadRequest(
                method=None, message="Bad Request: USER_NOT_PARTICIPANT")
        if mode_now == "apply_then_lost":
            session.members[uid] = "kicked"
            session.banned.append({"chat_id": int(method.chat_id),
                                   "user_id": uid})
            raise RuntimeError("simulated lost ban response")
        if mode_now == "noop":
            # Bot API answered success but the real member state did not
            # change: HTTP 200 alone is not proof of the approved ban.
            session.banned.append({"chat_id": int(method.chat_id),
                                   "user_id": uid})
            return True
        if mode_now == "temporary":
            # A finite kicked state for an approved indefinite ban is not
            # proof of the permanent restriction.
            session.members[uid] = "kicked"
            session.member_until[uid] = int(stack.clock["now"]) + 3600
            session.banned.append({"chat_id": int(method.chat_id),
                                   "user_id": uid})
            return True
        # apply
        session.members[uid] = "kicked"
        session.banned.append({"chat_id": int(method.chat_id),
                               "user_id": uid})
        return True

    session.make_request = make_request
    session._hotfix_ban_wrapped = True


def _event_member(stack, user_id: int, *, joined: bool = True):
    chat = Chat(id=sim.DEFAULT_CHAT, type="supergroup", title="Тестовая")
    user = User(id=int(user_id), is_bot=False, first_name=f"U{user_id}",
                username=f"u{user_id}")
    old = ChatMemberLeft(user=user)
    new = ChatMemberMember(user=user) if joined else ChatMemberLeft(user=user)
    return ChatMemberUpdated(
        chat=chat, from_user=user, date=datetime.datetime.now(
            datetime.timezone.utc),
        old_chat_member=old, new_chat_member=new)


async def _open_moderation(stack, *, capability="ban", duration=None,
                           indefinite=True):
    doc = conditions.build_deterministic_document(
        capability=capability,
        duration_seconds=(None if indefinite else duration),
        cadence=1, target_scope="member",
        target_user_id=sim.DEFAULT_TARGET,
        target_username=f"u{sim.DEFAULT_TARGET}",
        target_label=f"U{sim.DEFAULT_TARGET}",
        initiator_user_id=sim.DEFAULT_BUYER, revision=1,
        decision_mode="poll", poll_duration_seconds=POLL_SECONDS,
        indefinite=indefinite)
    target = sim.moderation_target(
        duration_seconds=(0 if (indefinite or duration is None)
                          else duration),
        capability=capability)
    target["indefinite"] = bool(indefinite)
    if indefinite or duration is None:
        target.pop("duration_seconds", None)
    order = await sim.purchase(
        stack, ProductKey.MODERATION, price=0,
        duration_seconds=(0 if indefinite else duration),
        target=target, vote_policy=doc)
    await sim.publish_via_worker(stack)
    return order, sim.latest_vote(stack, order.order_id)


async def _approve_with_target_left(stack, *, capability="ban",
                                    duration=None, indefinite=True):
    order, vote = await _open_moderation(
        stack, capability=capability, duration=duration,
        indefinite=indefinite)
    await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
    await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
    stack.session.members[sim.DEFAULT_TARGET] = "left"
    stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
    return order, vote


async def _directives(stack):
    return await md.list_directives(stack.db, states=(md.STATE_ACTIVE,))


@pytest.mark.asyncio
async def test_absent_target_ban_applied_and_verified(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "apply")
    try:
        order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["effect_state"] == "applied"
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == 1
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        # A durable join guard remains active: if Telegram's action for an
        # absent user only produced a kick on return, the guard re-verifies
        # and reapplies a true permanent ban.
        assert any(str((d.targets or {}).get("kind"))
                   == moderation_deferred.KIND
                   for d in await _directives(stack))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_absent_target_ban_rejected_persists_durable_obligation(
        tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["effect_state"] == "deferred"
        assert str(fresh.execution_ref).startswith("deferred:")
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert stack.session.restricted == []
        active = await _directives(stack)
        deferred = [d for d in active
                    if str((d.targets or {}).get("kind"))
                    == moderation_deferred.KIND]
        assert len(deferred) == 1
        assert deferred[0].expires_at is None
        assert int(deferred[0].indefinite) == 1
        assert deferred[0].order_id == order.order_id
        assert deferred[0].targets["target_user_id"] == sim.DEFAULT_TARGET
        # No poll cleanup/refund/cancel path was taken.
        assert stack.shop_store.outbox_entries() == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_deferred_completion_offloads_blocking_write_off_event_loop(
        tmp_path):
    """The deferred path must run _complete_delivery off the event loop.

    _complete_delivery writes the order/ledger through the sync shop store and
    can wait on the shared sqlite write gate.  Calling it inline in
    _finish_moderation_deferred blocks the event loop during deferred/join/
    recovery; the fix must offload it just like applied/personality paths.
    """
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        order, vote = await _approve_with_target_left(stack)
        entered = threading.Event()
        release = threading.Event()
        left = threading.Event()
        seen_threads: list[int] = []
        original = stack.lifecycle._complete_delivery

        def guarded_complete(vote_arg, execution_ref, **kwargs):
            seen_threads.append(threading.get_ident())
            entered.set()
            # Simulates a blocking sync order/ledger write (write-gate wait).
            release.wait(timeout=1.0)
            try:
                return original(vote_arg, execution_ref, **kwargs)
            finally:
                left.set()

        stack.lifecycle._complete_delivery = guarded_complete
        main_thread = threading.get_ident()
        ticks_during = 0

        async def ticker():
            nonlocal ticks_during
            while not left.is_set():
                if entered.is_set():
                    ticks_during += 1
                await asyncio.sleep(0.005)

        ticker_task = asyncio.create_task(ticker())
        worker_task = asyncio.create_task(stack.run_vote_worker())
        try:
            deadline = time.monotonic() + 5.0
            while not entered.is_set() and time.monotonic() < deadline:
                await asyncio.sleep(0.005)
            assert entered.is_set(), "deferred completion was never reached"
            await asyncio.sleep(0.12)
            release.set()
            await asyncio.wait_for(
                asyncio.gather(worker_task, ticker_task), timeout=5.0)
        finally:
            release.set()
            for task in (worker_task, ticker_task):
                if not task.done():
                    task.cancel()
                    try:
                        await task
                    except (asyncio.CancelledError, Exception):
                        pass
        assert seen_threads and seen_threads[0] != main_thread, (
            "deferred _complete_delivery ran on the event-loop thread")
        assert ticks_during >= 3, (
            "event loop must keep ticking while deferred delivery waits on "
            "the sync write gate")
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["effect_state"] == "deferred"
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_deferred_persists_restart_join_applies_once_no_llm(
        tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "deferred"
        stack = await sim.restart(stack)
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.result["effect_state"] == "deferred"
        assert any(str((d.targets or {}).get("kind"))
                   == moderation_deferred.KIND
                   for d in await _directives(stack))
        # Target returns; ban now succeeds and is executed immediately via the
        # join event path without any model call.
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        event = _event_member(stack, sim.DEFAULT_TARGET)
        await moderation_join.on_chat_member(event)
        # A duplicate join event cannot double-apply.
        await moderation_join.on_chat_member(event)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == 1
        assert stack.session.unbanned == []
        applied = stack.vote_store.get(vote.vote_id)
        assert applied.result["effect_state"] == "applied"
        # The durable join guard remains active while the indefinite ban is
        # in force; duplicate joins cannot double-apply or unban it.
        assert any(str((d.targets or {}).get("kind"))
                   == moderation_deferred.KIND
                   for d in await _directives(stack))
        assert await effects.latest_effect(
            stack.db.db,
            resource_key=f"moderation:{sim.DEFAULT_CHAT}:"
                         f"{sim.DEFAULT_TARGET}:ban",
            effect_kind="ban",
            states=(obligations.EFFECT_APPLIED,)) is not None
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_join_request_triggers_immediate_deferred_ban(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        _order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "deferred"
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        request = SimpleNamespace(
            chat=Chat(id=sim.DEFAULT_CHAT, type="supergroup"),
            from_user=User(id=sim.DEFAULT_TARGET, is_bot=False,
                           first_name="U"),
            date=datetime.datetime.now(datetime.timezone.utc))
        await moderation_join.on_chat_join_request(request)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_offline_missed_join_recovered_by_reconciliation(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        _order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        # Bot restarts and the target already returned while it was offline.
        stack = await sim.restart(stack)
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        await stack.lifecycle.recover_stale(limit=10)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == 1
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "applied"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_api_applied_response_lost_reconciles_without_second_ban(
        tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "apply_then_lost")
    try:
        _order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["effect_state"] == "applied"
        assert fresh.result.get("effect_ref", "").startswith("reconciled:")
        assert len(stack.session.banned) == 1
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_deferred_cancel_and_expiry_invalidate_stale_obligation(
        tmp_path, monkeypatch):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        # Indefinite obligation cancelled through the standard moderation seam.
        order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "deferred"
        assert await stack.lifecycle.standing_rule_live(
            order_id=order.order_id) is True
        stopped = await stack.lifecycle.stop_standing_rule(
            order_id=order.order_id, actor_user_id=sim.DEFAULT_BUYER,
            reason="user_cancelled")
        assert stopped is True
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        await moderation_join.on_chat_member(
            _event_member(stack, sim.DEFAULT_TARGET))
        assert stack.session.banned == []
        # Timed obligation expires before the target returns.
        session_members = _members()
        (tmp_path / "timed").mkdir(parents=True, exist_ok=True)
        stack2 = await _make_stack(tmp_path / "timed", members=session_members)
        _install_ban_mode(stack2, "reject")
        try:
            _order2, vote2 = await _approve_with_target_left(
                stack2, capability="mute", duration=POLL_SECONDS,
                indefinite=False)
            await stack2.run_vote_worker()
            assert stack2.vote_store.get(
                vote2.vote_id).result["effect_state"] == "deferred"
            before_calls = len(stack2.session.restricted)
            stack2.advance(POLL_SECONDS + 1)
            stack2.session.members[sim.DEFAULT_TARGET] = "member"
            await moderation_deferred.trigger_deferred_for_target(
                stack2.db, stack2.bot, chat_id=sim.DEFAULT_CHAT,
                user_id=sim.DEFAULT_TARGET, event_key="expired-join",
                now=int(stack2.clock["now"]))
            assert len(stack2.session.restricted) == before_calls
            assert stack2.vote_store.get(
                vote2.vote_id).result["effect_state"] == "deferred"
        finally:
            await stack2.close()
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_guard_reapplies_true_ban_if_absent_ban_was_only_kick(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "apply")
    try:
        _order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "applied"
        assert len(stack.session.banned) == 1
        # Simulate Telegram accepting banChatMember for the absent member but
        # only kicking on return: the user is present again, not banned.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        stack.session.ban_mode = "apply"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        await moderation_join.on_chat_member(
            _event_member(stack, sim.DEFAULT_TARGET))
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == 2
        assert stack.session.unbanned == []
        # The durable guard stays active.
        assert any(str((d.targets or {}).get("kind"))
                   == moderation_deferred.KIND
                   for d in await _directives(stack))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_authorized_unban_cancels_deferred_guard(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        _order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "deferred"
        # Target returns and the qualified ban applies.
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        await moderation_join.on_chat_member(
            _event_member(stack, sim.DEFAULT_TARGET))
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        # Authorized unban vote lifts it and cancels the stale guard.
        unban_order, unban_vote = await _open_moderation(
            stack, capability="unban", duration=None, indefinite=False)
        await stack.cast(unban_vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(unban_vote.vote_id, 101, votes.OPTION_YES)
        stack.advance(int(unban_vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        assert stack.vote_store.get(unban_vote.vote_id).state \
            == votes.VOTE_EXECUTED
        assert stack.session.unbanned
        # Simulator models the Telegram unban only as the external call; mirror
        # its real result locally for the subsequent return event.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        assert not any(
            str((d.targets or {}).get("kind")) == moderation_deferred.KIND
            and str((d.targets or {}).get("capability")) == "ban"
            for d in await _directives(stack))
        # A later return cannot resurrect the cancelled ban obligation.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        ban_count = len(stack.session.banned)
        await moderation_join.on_chat_member(
            _event_member(stack, sim.DEFAULT_TARGET))
        assert len(stack.session.banned) == ban_count
    finally:
        await stack.close()


async def _legacy_failed_cancelled(stack, *, capability="ban",
                                   indefinite=True, duration=None,
                                   stale_text=None):
    order, vote = await _open_moderation(
        stack, capability=capability, duration=duration,
        indefinite=indefinite)
    await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
    await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
    public_marker = {"state": "sent", "message_id": 9999,
                     "sent_at": int(stack.clock["now"])}
    if stale_text:
        sent = await stack.bot.send_message(
            chat_id=sim.DEFAULT_CHAT, text=str(stale_text))
        public_marker["message_id"] = int(sent.message_id)
    result = {
        "approved": True, "yes": 2, "no": 0, "eligible": 2, "valid": 2,
        "recorded": 2, "period_recorded": 2,
        "tally_source": "durable_period_ballots",
        "public_result": public_marker,
    }
    assert stack.vote_store.transition(
        vote.vote_id, expected=(votes.VOTE_OPEN,), state=votes.VOTE_FAILED,
        result=result, failure_reason="target:target_not_member")
    stack.vote_store.record_event(vote.vote_id, "execution_failed",
                                  actor="system",
                                  detail="target:target_not_member")
    current = stack.shop_store.get(order.order_id)
    stack.orders.cancel(
        current.order_id, expected_version=current.version,
        idempotency_key=f"shop-vote-cancel:{current.order_id}",
        reason="moderation_target_unavailable")
    return order, vote


@pytest.mark.asyncio
async def test_restore_already_applied_ban_idempotent_no_reban_one_message(
        tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "apply")
    try:
        order, vote = await _legacy_failed_cancelled(stack)
        stack.session.members[sim.DEFAULT_TARGET] = "kicked"
        now = int(stack.clock["now"])
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=now)
        assert restored.ok, restored
        assert restored.applied is True and restored.changed is True
        fresh_vote = stack.vote_store.get(vote.vote_id)
        assert fresh_vote.state == votes.VOTE_EXECUTED
        assert fresh_vote.result["effect_state"] == "applied"
        assert fresh_vote.result["restoration"]["previous_vote_state"] == \
            "failed"
        fresh_order = stack.shop_store.get(order.order_id)
        assert fresh_order.status is OrderStatus.DELIVERED
        assert fresh_order.failure_reason is None
        # The already-applied ban was reconciled, never called twice.
        assert stack.session.banned == []
        # Applied effect and durable applied obligation exist.
        row = await effects.latest_effect(
            stack.db.db,
            resource_key=f"moderation:{sim.DEFAULT_CHAT}:"
                         f"{sim.DEFAULT_TARGET}:ban",
            effect_kind="ban", states=(obligations.EFFECT_APPLIED,))
        assert row is not None
        active = await _directives(stack)
        assert any(str((d.targets or {}).get("kind"))
                   == moderation_deferred.KIND
                   and d.order_id == order.order_id for d in active)
        messages = [str(m.get("text") or "")
                    for m in stack.session.messages
                    if "Уточнение по голосованию" in str(m.get("text") or "")]
        assert len(messages) == 1
        assert "заблокирован" in messages[0].lower()
        assert "активную проверку" in messages[0].lower()
        assert "ожида" not in messages[0].lower()
        # Repeat invocation is idempotent: no new message/effect/order.
        again = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=now + 5)
        assert again.ok and again.reason == "already_restored"
        assert again.changed is False
        messages2 = [str(m.get("text") or "")
                     for m in stack.session.messages
                     if "Уточнение по голосованию" in str(m.get("text") or "")]
        assert len(messages2) == 1
        assert stack.session.banned == []
        # If that observed kicked state was only a kick on return, the active
        # durable guard reapplies a true ban when the participant returns.
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        await moderation_join.on_chat_member(
            _event_member(stack, sim.DEFAULT_TARGET))
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restore_unapplied_target_left_creates_deferred_then_join(
        tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        order, vote = await _legacy_failed_cancelled(stack)
        stack.session.members[sim.DEFAULT_TARGET] = "left"
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]))
        assert restored.ok, restored
        assert restored.deferred is True
        assert restored.directive_id
        fresh_vote = stack.vote_store.get(vote.vote_id)
        assert fresh_vote.state == votes.VOTE_EXECUTED
        assert fresh_vote.result["effect_state"] == "deferred"
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert len([m for m in stack.session.messages
                    if "Уточнение по голосованию"
                    in str(m.get("text") or "")]) == 1
        again = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]) + 1)
        assert again.ok and again.reason == "already_restored"
        assert again.deferred is True
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        await moderation_join.on_chat_member(
            _event_member(stack, sim.DEFAULT_TARGET))
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == 1
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "applied"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restored_deferred_edits_stale_pending_result_then_join_applied_once(
        tmp_path):
    """M-01: restore-deferred and later join reconcile the sent public result.

    The old failed/cancelled order already owns a sent message with stale
    "ожидает применения" text.  Restoring to deferred must edit that message
    in place to the truthful absent-target statement, and the later join that
    applies the ban must edit the same message again to the executed fact.
    Idempotent repetition/duplicate join/recovery adds no edits, messages,
    clarifications or duplicate applied events.
    """
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        order, vote = await _legacy_failed_cancelled(
            stack,
            stale_text="Голосование прошло. Действие ожидает применения.")
        legacy = stack.vote_store.get(vote.vote_id)
        stale_id = int(legacy.result["public_result"]["message_id"])
        stack.session.members[sim.DEFAULT_TARGET] = "left"
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]))
        assert restored.ok and restored.reason == "restored_deferred"
        assert restored.deferred is True and restored.applied is False
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["effect_state"] == "deferred"
        marker = fresh.result["public_result"]
        assert marker["state"] == "sent"
        assert marker["message_id"] == stale_id
        assert marker["presented_effect_state"] == "deferred"
        edits = [e for e in stack.session.edited_messages
                 if int(e.get("message_id") or 0) == stale_id]
        assert len(edits) == 1
        deferred_text = str(edits[0]["text"])
        assert "ожидает применения" not in deferred_text
        assert "применится" in deferred_text and "отсутствует" in deferred_text
        clarifications = [
            m for m in stack.session.messages
            if "Уточнение по голосованию" in str(m.get("text") or "")]
        assert len(clarifications) == 1

        # Repeat restoration is idempotent: no extra edit/message/clarification.
        again = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]) + 1)
        assert again.ok and again.reason == "already_restored"
        assert len([e for e in stack.session.edited_messages
                    if int(e.get("message_id") or 0) == stale_id]) == 1
        assert len([m for m in stack.session.messages
                    if "Уточнение по голосованию"
                    in str(m.get("text") or "")]) == 1

        # Returning participant applies the ban; same result message is edited
        # to the applied/executed fact, without duplicate clarification.
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        await moderation_join.on_chat_member(
            _event_member(stack, sim.DEFAULT_TARGET))
        applied = stack.vote_store.get(vote.vote_id)
        assert applied.result["effect_state"] == "applied"
        assert applied.result["public_result"]["presented_effect_state"] \
            == "applied"
        edits = [e for e in stack.session.edited_messages
                 if int(e.get("message_id") or 0) == stale_id]
        assert len(edits) == 2
        applied_text = str(edits[-1]["text"])
        assert "Действие выполнено" in applied_text
        assert "ожидает применения" not in applied_text
        assert "отсутствует" not in applied_text
        assert len([m for m in stack.session.messages
                    if "Уточнение по голосованию"
                    in str(m.get("text") or "")]) == 1

        # Duplicate join and recovery do not edit or duplicate events again.
        await moderation_join.on_chat_member(
            _event_member(stack, sim.DEFAULT_TARGET))
        await stack.lifecycle.recover_stale()
        assert len([e for e in stack.session.edited_messages
                    if int(e.get("message_id") or 0) == stale_id]) == 2
        actions = [e["action"] for e in stack.vote_store.events(vote.vote_id)]
        assert actions.count("public_result_edited") == 2
        assert actions.count("deferred_applied") == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_reconcile_applied_deferred_edits_public_result_once(tmp_path):
    """M-01: periodic reconcile applying a deferred effect reconciles message."""
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        order, vote = await _legacy_failed_cancelled(
            stack,
            stale_text="Голосование прошло. Действие ожидает применения.")
        legacy = stack.vote_store.get(vote.vote_id)
        stale_id = int(legacy.result["public_result"]["message_id"])
        stack.session.members[sim.DEFAULT_TARGET] = "left"
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]))
        assert restored.ok and restored.reason == "restored_deferred"
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 5)
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.result["effect_state"] == "applied"
        assert fresh.result["public_result"]["presented_effect_state"] \
            == "applied"
        edits = [e for e in stack.session.edited_messages
                 if int(e.get("message_id") or 0) == stale_id]
        assert len(edits) == 2
        applied_text = str(edits[-1]["text"])
        assert "Действие выполнено" in applied_text
        assert "ожидает применения" not in applied_text
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=int(stack.clock["now"]) + 10)
        await stack.lifecycle.recover_stale()
        assert len([e for e in stack.session.edited_messages
                    if int(e.get("message_id") or 0) == stale_id]) == 2
        actions = [e["action"] for e in stack.vote_store.events(vote.vote_id)]
        assert actions.count("public_result_edited") == 2
        assert actions.count("deferred_applied") == 1
    finally:
        await stack.close()


# ── Reviewer re-review: universal actual-state confirmation ──────────────
@pytest.mark.asyncio
async def test_present_target_http200_without_actual_ban_defers(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "noop")
    try:
        order, vote = await _open_moderation(stack)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["effect_state"] == "deferred"
        assert str(fresh.execution_ref).startswith("deferred:")
        # Telegram answered success, but the target is still an ordinary
        # member: the durable obligation stays active instead of an applied
        # claim.
        assert stack.session.members[sim.DEFAULT_TARGET] == "member"
        assert stack.session.banned
        assert all(call["user_id"] == sim.DEFAULT_TARGET
                   for call in stack.session.banned)
        active = await _directives(stack)
        assert any(str((d.targets or {}).get("kind"))
                   == moderation_deferred.KIND
                   and d.order_id == order.order_id for d in active)
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_indefinite_ban_temporary_kick_is_not_applied(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "temporary")
    try:
        order, vote = await _open_moderation(stack)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["effect_state"] == "deferred"
        assert stack.session.member_until[sim.DEFAULT_TARGET] > 0
        active = await _directives(stack)
        assert any(str((d.targets or {}).get("kind"))
                   == moderation_deferred.KIND for d in active)
    finally:
        await stack.close()


class _BoundaryBot:
    """Minimal actual-state Telegram boundary for direct executor tests."""

    id = 42

    def __init__(self, status: str, *, until: int = 0):
        self.status = status
        self.until = until
        self.calls: list[str] = []

    async def ban_chat_member(self, **_kwargs):
        self.calls.append("ban")

    async def get_chat(self, chat_id):
        return SimpleNamespace(
            id=int(chat_id), type="supergroup",
            permissions=SimpleNamespace(**{
                name: True for name in moderation.SEND_PERMISSION_FIELDS}))

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(status=self.status, is_member=(
            self.status in ("member", "administrator", "creator")),
            until_date=self.until,
            user=SimpleNamespace(id=int(user_id), is_bot=False))


@pytest.mark.asyncio
async def test_execute_capability_defaults_to_actual_ban_state():
    # No caller-supplied confirm callback: the executor boundary itself must
    # refuse an HTTP success that did not change the native state.
    now = int(time.time())
    unconfirmed = _BoundaryBot("member")
    outcome = await moderation.execute_capability(
        unconfirmed, chat_id=sim.DEFAULT_CHAT,
        intent={"capability": "ban",
                "target_user_id": sim.DEFAULT_TARGET},
        until_ts=now + 600, now=now)
    assert outcome.ok is False
    assert outcome.reason == "target_absent_deferred"
    assert unconfirmed.calls == ["ban"]

    confirmed = _BoundaryBot("kicked", until=now + 600)
    outcome = await moderation.execute_capability(
        confirmed, chat_id=sim.DEFAULT_CHAT,
        intent={"capability": "ban",
                "target_user_id": sim.DEFAULT_TARGET},
        until_ts=now + 600, now=now)
    assert outcome.ok is True
    assert confirmed.calls == ["ban"]


@pytest.mark.asyncio
async def test_restoration_dry_run_never_mutates(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "apply")
    try:
        order, vote = await _legacy_failed_cancelled(stack)
        stack.session.members[sim.DEFAULT_TARGET] = "left"
        before_events = list(stack.vote_store.events(vote.vote_id))
        before_messages = list(stack.session.messages)
        result = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id,
            now=int(stack.clock["now"]), dry_run=True)
        assert result.ok, result
        assert result.reason == "dry_run_ready"
        assert result.applied is False and result.deferred is True
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_FAILED
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.CANCELLED
        assert stack.session.messages == before_messages
        assert stack.session.banned == []
        assert stack.vote_store.events(vote.vote_id) == before_events

        # An already-applied Telegram state is reported without any send.
        stack.session.members[sim.DEFAULT_TARGET] = "kicked"
        again = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id,
            now=int(stack.clock["now"]) + 1, dry_run=True)
        assert again.ok and again.applied is True
        assert again.deferred is False
        assert stack.session.messages == before_messages
        assert stack.session.banned == []
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_FAILED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restoration_active_grant_with_consumed_usage(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "apply")
    try:
        order, vote = await _legacy_failed_cancelled(stack)
        action_ref = f"vote:{vote.vote_id}:execute"
        consumed = await action_grants.consume_for_action(
            stack.db, vote.grant_id, action_ref)
        assert consumed.ok is True
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT COUNT(*) FROM action_grant_usages WHERE grant_id=?",
            (vote.grant_id,))
        usage_count = int((await cursor.fetchone())[0])
        assert usage_count >= 1
        cursor = await conn.execute("SELECT COUNT(*) FROM shop_orders")
        order_count = int((await cursor.fetchone())[0])
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]))
        assert restored.ok, restored
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_EXECUTED
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        # The restoration performs the first real native effect and may add
        # one usage for that exact operation, but never a second order/charge.
        cursor = await conn.execute(
            "SELECT COUNT(*) FROM action_grant_usages WHERE grant_id=?",
            (vote.grant_id,))
        after_restore_usage = int((await cursor.fetchone())[0])
        assert after_restore_usage <= usage_count + 1
        cursor = await conn.execute("SELECT COUNT(*) FROM shop_orders")
        assert int((await cursor.fetchone())[0]) == order_count
        repeated = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id,
            now=int(stack.clock["now"]) + 1)
        assert repeated.ok and repeated.reason == "already_restored"
        cursor = await conn.execute(
            "SELECT COUNT(*) FROM action_grant_usages WHERE grant_id=?",
            (vote.grant_id,))
        assert int((await cursor.fetchone())[0]) == after_restore_usage
        # The original failed/cancelled audit trail remains present.
        events = stack.vote_store.events(vote.vote_id)
        assert any(str(e.get("action") or "") == "execution_failed"
                   for e in events)
        history = stack.shop_store.get(order.order_id).history
        assert any(str(getattr(e, "reason", "")) ==
                   "moderation_target_unavailable" for e in history)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_chat_members_triggers_durable_guard(tmp_path):
    stack = await _make_stack(tmp_path)
    _install_ban_mode(stack, "reject")
    try:
        _order, vote = await _approve_with_target_left(stack)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "deferred"
        stack.session.ban_mode = "apply"
        stack.session.members[sim.DEFAULT_TARGET] = "member"
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        user = User(id=sim.DEFAULT_TARGET, is_bot=False,
                    first_name="U", username="u")
        message = Message(
            message_id=1,
            date=datetime.datetime.now(datetime.timezone.utc),
            chat=Chat(id=sim.DEFAULT_CHAT, type="supergroup", title="Тестовая"),
            from_user=user, new_chat_members=[user])
        await moderation_join.on_new_chat_members(message)
        assert stack.session.members[sim.DEFAULT_TARGET] == "kicked"
        assert len(stack.session.banned) == 1
        assert stack.vote_store.get(vote.vote_id).result["effect_state"] \
            == "applied"
    finally:
        await stack.close()


# ── 2026-12-16 re-review: kick absence, consumed grant, CLI dry-run ───────
class _KickBot:
    id = 42

    def __init__(self, *, final_status: str):
        self.final_status = final_status
        self.status = "member"
        self.calls: list[str] = []

    async def ban_chat_member(self, **_kwargs):
        self.calls.append("ban")

    async def unban_chat_member(self, **_kwargs):
        self.calls.append("unban")
        self.status = self.final_status

    async def get_chat(self, chat_id):
        return SimpleNamespace(
            id=int(chat_id), type="supergroup",
            permissions=SimpleNamespace(
                **{name: True for name in moderation.SEND_PERMISSION_FIELDS}))

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(
            status=self.status,
            is_member=self.status in ("member", "administrator", "creator"),
            until_date=0,
            user=SimpleNamespace(id=int(user_id), is_bot=False))


@pytest.mark.asyncio
async def test_kick_requires_actual_absence_not_http_success():
    no_op = _KickBot(final_status="member")
    outcome = await moderation.execute_capability(
        no_op, chat_id=sim.DEFAULT_CHAT,
        intent={"capability": moderation.CAP_KICK,
                "target_user_id": sim.DEFAULT_TARGET},
        until_ts=None, now=int(time.time()))
    assert outcome.ok is False
    assert outcome.reason == "target_absent_deferred"
    assert no_op.status == "member"

    left = _KickBot(final_status="left")
    outcome = await moderation.execute_capability(
        left, chat_id=sim.DEFAULT_CHAT,
        intent={"capability": moderation.CAP_KICK,
                "target_user_id": sim.DEFAULT_TARGET},
        until_ts=None, now=int(time.time()))
    assert outcome.ok is True
    assert left.status == "left"


@pytest.mark.asyncio
async def test_true_consumed_grant_is_rejected_without_mutation(tmp_path):
    stack = await _make_stack(tmp_path)
    try:
        order, vote = await _legacy_failed_cancelled(stack)
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "UPDATE action_grants SET state='consumed' WHERE grant_id=?",
            (vote.grant_id,))
        await conn.commit()
        before_events = list(stack.vote_store.events(vote.vote_id))
        before_messages = list(stack.session.messages)
        result = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]))
        assert result.ok is False
        assert result.reason == "grant_inactive"
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_FAILED
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.CANCELLED
        assert stack.vote_store.events(vote.vote_id) == before_events
        assert stack.session.messages == before_messages
    finally:
        await stack.close()


class _CliBot:
    status = "left"

    def __init__(self, _token):
        self.session = SimpleNamespace(close=self._close)
        self.sent: list[dict] = []

    async def _close(self):
        return None

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(
            status=self.status,
            is_member=self.status in ("member", "administrator", "creator"),
            until_date=0,
            user=SimpleNamespace(id=int(user_id), is_bot=False))

    async def get_chat(self, chat_id):
        return SimpleNamespace(
            id=int(chat_id), type="supergroup",
            permissions=SimpleNamespace(
                **{name: True for name in moderation.SEND_PERMISSION_FIELDS}))

    async def send_message(self, **_kwargs):
        raise AssertionError("dry run must not send messages")


def _load_restore_cli():
    path = Path(__file__).resolve().parents[1] / "scripts" / \
        "restore_moderation_order.py"
    spec = importlib.util.spec_from_file_location(
        "restore_moderation_order_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _snapshot_db(path: str) -> dict[str, tuple[int, int, bytes]]:
    base = Path(path)
    return {
        item.name: (item.stat().st_size, item.stat().st_mtime_ns,
                    item.read_bytes())
        for item in base.parent.glob(base.name + "*")
    }


@pytest.mark.asyncio
async def test_cli_dry_run_is_strictly_read_only(tmp_path, monkeypatch,
                                                 capsys):
    stack = await _make_stack(tmp_path)
    try:
        order, _vote = await _legacy_failed_cancelled(stack)
        stack.session.members[sim.DEFAULT_TARGET] = "left"
        db_path = str(stack.path)
    finally:
        await stack.close()
    before = _snapshot_db(db_path)
    cli = _load_restore_cli()
    monkeypatch.setattr(cli, "Bot", _CliBot)
    _CliBot.status = "left"
    args = SimpleNamespace(
        db=db_path, token="test-token", order_id=order.order_id,
        dry_run=True, no_clarification=False)
    rc = await cli._run(args)
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 0, payload
    assert payload["ok"] is True and payload["reason"] == "dry_run_ready"
    assert payload["deferred"] is True
    assert _snapshot_db(db_path) == before

    _CliBot.status = "member"
    rc = await cli._run(args)
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 0, payload
    assert payload["ok"] is True and payload["deferred"] is True
    assert _snapshot_db(db_path) == before

    _CliBot.status = "kicked"
    rc = await cli._run(args)
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 0, payload
    assert payload["ok"] is True and payload["applied"] is True
    assert _snapshot_db(db_path) == before


async def _set_result(vote_id: str, **fields) -> None:
    from services.shop_votes import ShopVoteStore
    store = ShopVoteStore(stack_path_holder["path"])
    try:
        row = store.get(vote_id)
        result = dict(row.result or {})
        result.update(fields)
        store.transition(vote_id, expected=(row.state,), state=row.state,
                         result=result)
    finally:
        store.close()


stack_path_holder: dict[str, str] = {}


@pytest.mark.asyncio
async def test_restoration_recognizes_original_finite_end(tmp_path):
    stack = await _make_stack(tmp_path)
    stack_path_holder["path"] = str(stack.path)
    try:
        order, vote = await _legacy_failed_cancelled(
            stack, capability="mute", indefinite=False, duration=600)
        start = int(vote.closes_at)
        original_end = start + 600
        await _set_result(vote.vote_id, effect_until=original_end)
        stack.clock["now"] = start + 120
        stack.session.members[sim.DEFAULT_TARGET] = "restricted"
        stack.session.member_permissions[sim.DEFAULT_TARGET] = {
            name: False for name in moderation.SEND_PERMISSION_FIELDS}
        stack.session.member_until[sim.DEFAULT_TARGET] = original_end
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=start + 120)
        assert restored.ok, restored
        assert restored.applied is True
        assert stack.session.restricted == []
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_EXECUTED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restoration_reapplies_finite_with_original_end(tmp_path):
    stack = await _make_stack(tmp_path)
    stack_path_holder["path"] = str(stack.path)
    try:
        order, vote = await _legacy_failed_cancelled(
            stack, capability="mute", indefinite=False, duration=600)
        start = int(vote.closes_at)
        original_end = start + 600
        await _set_result(vote.vote_id, effect_until=original_end)
        stack.clock["now"] = start + 120
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=start + 120)
        assert restored.ok, restored
        calls = [c for c in stack.session.restricted
                 if int(c["user_id"]) == sim.DEFAULT_TARGET]
        assert calls
        assert int(calls[-1]["until_date"]) == original_end
    finally:
        await stack.close()


# ── Context isolation and bounded finite deferred confirmation ───────────
@pytest.mark.asyncio
async def test_deferred_confirmation_context_is_task_local():
    import asyncio
    seen: dict[str, int] = {}

    async def worker(name: str, user_id: int):
        token = moderation_deferred._CONFIRM_CONTEXT.set({
            "moderation": None, "bot": None, "db": None,
            "chat_id": sim.DEFAULT_CHAT, "user_id": user_id,
            "now": 1, "until_ts": None})
        try:
            await asyncio.sleep(0)
            context = moderation_deferred._CONFIRM_CONTEXT.get()
            seen[name] = int(context["user_id"])
        finally:
            moderation_deferred._CONFIRM_CONTEXT.reset(token)

    await asyncio.gather(worker("a", 11), worker("b", 22))
    assert seen == {"a": 11, "b": 22}


def test_long_finite_deferred_uses_bounded_until():
    now = 1_700_000_000
    logical_end = now + 400 * 86400
    expected = moderation._bounded_platform_until(logical_end, now=now)
    assert expected is not None and expected < logical_end
    state = SimpleNamespace(
        banned=False, ban_until=None, ban_indefinite=False,
        muted=True, mute_until=expected, mute_indefinite=False,
        restricted=True, restriction_until=expected,
        restriction_indefinite=False, member=True,
        send_permissions={"can_send_messages": False},
        member_status="restricted")
    assert moderation_deferred._state_confirms(
        state, capability="mute", indefinite=False,
        until_ts=expected, now=now)
    assert not moderation_deferred._state_confirms(
        state, capability="mute", indefinite=False,
        until_ts=logical_end, now=now)


def moderation_interaction_for_tests(directive, *, moment: int):
    return md.DirectiveStepContext(
        directive_id=directive.directive_id,
        revision=directive.revision,
        occurrence=0,
        step_index=0,
        scope_key=directive.scope_key,
        chat_id=directive.chat_id,
        owner_user_id=directive.owner_user_id,
        grant_id=directive.grant_id,
        action_key="long-finite-test",
        targets=dict(directive.targets),
        source_text="",
        order_id=str(directive.order_id or ""),
        obligation_id=str(directive.obligation_id or ""),
        directive_chat_id=directive.chat_id,
        expires_at=directive.expires_at,
        grant_generation=directive.grant_generation,
        directive_generation=directive.generation,
        directive_revision=directive.revision,
        now=int(moment))


@pytest.mark.asyncio
async def test_long_finite_deferred_one_call_across_ticks(tmp_path):
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 0,
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.moderation.tiers": [
            {"tier_id": "long", "duration_seconds": 400 * 86400,
             "price_xtr": 0, "label": "long"},
            {"tier_id": "short", "duration_seconds": 600,
             "price_xtr": 0, "label": "short"},
        ],
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": 86400,
    }))
    stack = await _make_stack(tmp_path, catalog=catalog)
    try:
        order, vote = await _legacy_failed_cancelled(
            stack, capability="mute", indefinite=False,
            duration=400 * 86400)
        now = int(stack.clock["now"])
        long_end = now + 400 * 86400
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_FAILED,),
            state=votes.VOTE_EXECUTING, result=dict(vote.result or {}),
            failure_reason="")
        fresh_vote = stack.vote_store.get(vote.vote_id)
        authority = await stack.lifecycle._moderation_authority(
            fresh_vote, order)
        assert authority is not None
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "UPDATE action_grants SET expires_at=? WHERE grant_id=?",
            (long_end + 30 * 86400, vote.grant_id))
        await conn.commit()
        directive_id, reason = await moderation_deferred.create_deferred_directive(
            stack.db, authority=authority, order_id=order.order_id,
            vote_id=vote.vote_id, chat_id=sim.DEFAULT_CHAT,
            owner_user_id=int(vote.buyer_user_id),
            execution_intent={
                "capability": "mute",
                "target_user_id": sim.DEFAULT_TARGET,
                "duration_seconds": 400 * 86400,
                "indefinite": False},
            until_ts=long_end, reason="long_finite_test", now=now)
        assert directive_id, reason
        directive = await md.get_directive(stack.db, directive_id)
        assert directive is not None
        sub = _deferred_ctx(directive, now)
        result = await moderation_deferred.execute_deferred_step(
            None, sub, db=stack.db, bot=stack.bot, now_fn=lambda: now)
        assert result.get("ok") is True, result
        calls = [c for c in stack.session.restricted
                 if int(c["user_id"]) == sim.DEFAULT_TARGET]
        assert len(calls) == 1
        first_end = int(calls[0]["until_date"])
        plan = moderation_interaction.plan_between(now, long_end)
        assert first_end == plan.first.end
        assert _deferred_event_count(stack, vote.vote_id) == 1

        later = now + 10
        import dataclasses as _dc
        sub2 = _dc.replace(sub, now=later)
        result2 = await moderation_deferred.execute_deferred_step(
            None, sub2, db=stack.db, bot=stack.bot, now_fn=lambda: later)
        assert result2.get("ok") is True, result2
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=later)
        calls = [c for c in stack.session.restricted
                 if int(c["user_id"]) == sim.DEFAULT_TARGET]
        assert len(calls) == 1
        assert _deferred_event_count(stack, vote.vote_id) == 1
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,))
        renewal = next(d for d in active
                       if int((d.targets or {}).get("sub_index") or -1) == 1)

        # First_end + epsilon, before the renewal tick: the guard must defer
        # to the active renewal directive and issue no second native call.
        boundary = first_end + 1
        sub_boundary = _dc.replace(sub, now=boundary)
        boundary_result = await moderation_deferred.execute_deferred_step(
            None, sub_boundary, db=stack.db, bot=stack.bot,
            now_fn=lambda: boundary)
        assert boundary_result.get("ok") is True, boundary_result
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=boundary)
        assert len([c for c in stack.session.restricted
                    if int(c["user_id"]) == sim.DEFAULT_TARGET]) == 1
        assert _deferred_event_count(stack, vote.vote_id) == 1

        # Execute the real renewal through the existing DirectiveRunner path.
        renewal_start = plan.sub(1).start
        runner = md.DirectiveRunner(
            stack.db,
            executor=md.build_tool_executor(
                None, stack.bot, db=stack.db,
                now_fn=lambda: renewal_start),
            worker_id="long-finite-test")
        renewal_result = await runner.run_directive(
            renewal.directive_id, now=renewal_start + 1)
        assert renewal_result.ok, renewal_result
        calls = [c for c in stack.session.restricted
                 if int(c["user_id"]) == sim.DEFAULT_TARGET]
        assert len(calls) == 2
        assert int(calls[-1]["until_date"]) == plan.sub(1).end
        assert _deferred_event_count(stack, vote.vote_id) == 2

        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=plan.sub(1).end - 10)
        assert len([c for c in stack.session.restricted
                    if int(c["user_id"]) == sim.DEFAULT_TARGET]) == 2
        assert _deferred_event_count(stack, vote.vote_id) == 2
    finally:
        await stack.close()


def _deferred_ctx(directive, moment: int):
    return md.DirectiveStepContext(
        directive_id=directive.directive_id,
        revision=directive.revision,
        occurrence=0,
        step_index=0,
        scope_key=directive.scope_key,
        chat_id=directive.chat_id,
        owner_user_id=directive.owner_user_id,
        grant_id=directive.grant_id,
        action_key="long-finite-test",
        targets=dict(directive.targets),
        source_text="",
        order_id=str(directive.order_id or ""),
        obligation_id=str(directive.obligation_id or ""),
        directive_chat_id=directive.chat_id,
        expires_at=directive.expires_at,
        grant_generation=directive.grant_generation,
        directive_generation=directive.generation,
        directive_revision=directive.revision,
        now=int(moment))


@pytest.mark.asyncio
async def test_restoration_long_finite_production_shape(tmp_path):
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        order, vote = await _legacy_failed_cancelled(
            stack, capability="mute", indefinite=False,
            duration=400 * 86400)
        start = int(vote.closes_at)
        approved_end = start + 400 * 86400
        from services import moderation_interaction as interaction
        plan = interaction.plan_between(start, approved_end)
        first_end = plan.first.end
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "UPDATE action_grants SET expires_at=? WHERE grant_id=?",
            (approved_end + 30 * 86400, vote.grant_id))
        await conn.commit()
        stack.session.members[sim.DEFAULT_TARGET] = "restricted"
        stack.session.member_permissions[sim.DEFAULT_TARGET] = {
            name: False for name in moderation.SEND_PERMISSION_FIELDS}
        stack.session.member_until[sim.DEFAULT_TARGET] = int(first_end)
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=start + 120)
        assert restored.ok, restored
        assert restored.applied is True
        assert stack.session.restricted == []
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,))
        assert any(
            str((d.targets or {}).get("kind")) == "moderation_renewal"
            and int((d.targets or {}).get("sub_index") or -1) == 1
            for d in active)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restoration_renewal_chain_failure_is_not_success(
        tmp_path, monkeypatch):
    from services import shop_moderation_intent as mi
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        order, vote = await _legacy_failed_cancelled(
            stack, capability="mute", indefinite=False,
            duration=400 * 86400)
        start = int(vote.closes_at)
        approved_end = start + 400 * 86400
        plan = moderation_interaction.plan_between(start, approved_end)
        first_end = plan.first.end
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "UPDATE action_grants SET expires_at=? WHERE grant_id=?",
            (approved_end + 30 * 86400, vote.grant_id))
        await conn.commit()
        stack.session.members[sim.DEFAULT_TARGET] = "restricted"
        stack.session.member_permissions[sim.DEFAULT_TARGET] = {
            name: False for name in moderation.SEND_PERMISSION_FIELDS}
        stack.session.member_until[sim.DEFAULT_TARGET] = int(first_end)

        async def _fail_renewal(*_args, **_kwargs):
            return False, "chain_store_failed"

        monkeypatch.setattr(
            mi, "schedule_renewal_directive", _fail_renewal)
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=start + 120)
        assert restored.ok is False
        assert "renewal_chain_failed" in restored.reason
    finally:
        await stack.close()


def _deferred_event_count(stack, vote_id: str) -> int:
    return len([
        event for event in stack.vote_store.events(vote_id)
        if str(event.get("action") or "") == "deferred_applied"])


@pytest.mark.asyncio
async def test_restoration_long_finite_guard_keeps_original_start(tmp_path):
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        order, vote = await _legacy_failed_cancelled(
            stack, capability="mute", indefinite=False,
            duration=400 * 86400)
        start = int(vote.closes_at)
        approved_end = start + 400 * 86400
        plan = moderation_interaction.plan_between(start, approved_end)
        first_end = plan.first.end
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "UPDATE action_grants SET expires_at=? WHERE grant_id=?",
            (approved_end + 30 * 86400, vote.grant_id))
        await conn.commit()
        stack.session.members[sim.DEFAULT_TARGET] = "restricted"
        stack.session.member_permissions[sim.DEFAULT_TARGET] = {
            name: False for name in moderation.SEND_PERMISSION_FIELDS}
        stack.session.member_until[sim.DEFAULT_TARGET] = int(first_end)
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=start + 120)
        assert restored.ok and restored.applied is True, restored
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,))
        guard = next(d for d in active
                     if str((d.targets or {}).get("kind"))
                     == moderation_deferred.KIND)
        assert int(guard.targets["logical_start"]) == start
        assert int(guard.targets["logical_end"]) == approved_end
        assert any(
            str((d.targets or {}).get("kind")) == "moderation_renewal"
            and int((d.targets or {}).get("sub_index") or -1) == 1
            for d in active)
        assert stack.session.restricted == []
        assert _deferred_event_count(stack, vote.vote_id) == 0
        assert len([e for e in stack.vote_store.events(vote.vote_id)
                    if str(e.get("action") or "") == "executed"]) == 1

        later = start + 200
        await moderation_deferred.trigger_deferred_for_target(
            stack.db, stack.bot, chat_id=sim.DEFAULT_CHAT,
            user_id=sim.DEFAULT_TARGET, event_key="test-join", now=later)
        await moderation_deferred.reconcile_deferred_obligations(
            stack.db, stack.bot, now=later)
        assert stack.session.restricted == []
        assert int(stack.session.member_until[sim.DEFAULT_TARGET]) == first_end
        assert _deferred_event_count(stack, vote.vote_id) == 1

        renewal = next(d for d in active
                       if str((d.targets or {}).get("kind"))
                       == "moderation_renewal")
        import dataclasses as _dc
        renewal = await md.get_directive(stack.db, renewal.directive_id)
        renewal_start = int(
            getattr(renewal, "next_due_at", 0)
            or (getattr(renewal, "trigger", {}) or {}).get("at")
            or first_end)
        print("RSTATE", renewal.state, renewal.next_due_at, renewal.trigger)
        assert renewal_start <= approved_end
        runner = md.DirectiveRunner(
            stack.db,
            executor=md.build_tool_executor(
                None, stack.bot, db=stack.db,
                now_fn=lambda: renewal_start),
            worker_id="restoration-renewal-test")
        renewal_result = await runner.run_directive(
            renewal.directive_id, now=renewal_start + 1)
        assert renewal_result.ok, renewal_result
        calls = [c for c in stack.session.restricted
                 if int(c["user_id"]) == sim.DEFAULT_TARGET]
        assert len(calls) == 1
        assert int(calls[-1]["until_date"]) == approved_end
        assert _deferred_event_count(stack, vote.vote_id) == 2
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_presence_user_join_reaches_moderation_join_router(
        tmp_path, monkeypatch):
    from handlers import slava_presence
    stack = await _make_stack(tmp_path)
    called: list[tuple[int, int]] = []

    async def _record(_db, _bot, *, chat_id, user_id, event_key="",
                      now=None):
        called.append((int(chat_id), int(user_id)))
        return []

    monkeypatch.setattr(
        moderation_deferred, "trigger_deferred_for_target", _record)
    moderation_join.setup_moderation_join(stack.db, stack.bot)
    slava_presence.setup_presence(stack.db, None)
    dp = Dispatcher()
    dp.include_router(moderation_join.moderation_join_router)
    dp.include_router(slava_presence.slava_presence_router)
    user = User(id=479167456, is_bot=False, first_name="Slava",
                username="slava")
    event = ChatMemberUpdated(
        chat=Chat(id=sim.DEFAULT_CHAT, type="supergroup", title="Тестовая"),
        from_user=user, date=datetime.datetime.now(datetime.timezone.utc),
        old_chat_member=ChatMemberLeft(user=user),
        new_chat_member=ChatMemberMember(user=user))
    await dp.feed_update(
        stack.bot, Update(update_id=1, chat_member=event))
    assert called == [(sim.DEFAULT_CHAT, 479167456)]
    await stack.close()


@pytest.mark.asyncio
async def test_restoration_renewal_chain_failure_not_success(tmp_path, monkeypatch):
    from services import shop_moderation_intent as mi
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        order, vote = await _legacy_failed_cancelled(
            stack, capability="mute", indefinite=False,
            duration=400 * 86400)
        start = int(vote.closes_at)
        approved_end = start + 400 * 86400
        plan = moderation_interaction.plan_between(start, approved_end)
        first_end = plan.first.end
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "UPDATE action_grants SET expires_at=? WHERE grant_id=?",
            (approved_end + 30 * 86400, vote.grant_id))
        await conn.commit()
        stack.session.members[sim.DEFAULT_TARGET] = "restricted"
        stack.session.member_permissions[sim.DEFAULT_TARGET] = {
            name: False for name in moderation.SEND_PERMISSION_FIELDS}
        stack.session.member_until[sim.DEFAULT_TARGET] = int(first_end)

        async def _fail(*_args, **_kwargs):
            return False, "idempotency_conflict"

        monkeypatch.setattr(mi, "schedule_renewal_directive", _fail)
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=start + 120)
        assert restored.ok is False
        assert "renewal_chain_failed" in restored.reason
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restoration_renewal_chain_failure_not_ok(tmp_path, monkeypatch):
    from services import shop_moderation_intent as mi
    stack = await _make_stack(tmp_path, catalog=_long_catalog())
    try:
        order, vote = await _legacy_failed_cancelled(
            stack, capability="mute", indefinite=False,
            duration=400 * 86400)
        start = int(vote.closes_at)
        approved_end = start + 400 * 86400
        plan = moderation_interaction.plan_between(start, approved_end)
        first_end = plan.first.end
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "UPDATE action_grants SET expires_at=? WHERE grant_id=?",
            (approved_end + 30 * 86400, vote.grant_id))
        await conn.commit()
        stack.session.members[sim.DEFAULT_TARGET] = "restricted"
        stack.session.member_permissions[sim.DEFAULT_TARGET] = {
            name: False for name in moderation.SEND_PERMISSION_FIELDS}
        stack.session.member_until[sim.DEFAULT_TARGET] = int(first_end)

        async def _fail_renewal(*_args, **_kwargs):
            return False, "chain_conflict"

        monkeypatch.setattr(
            mi, "schedule_renewal_directive", _fail_renewal)
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=start + 120)
        assert restored.ok is False
        assert "renewal_chain_failed" in restored.reason
    finally:
        await stack.close()
