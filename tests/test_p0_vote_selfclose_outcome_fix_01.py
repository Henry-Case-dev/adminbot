"""P0-VOTE-SELFCLOSE-OUTCOME-FIX-01 regression tests.

Production shape: a poll created before the durable-capture marker was
published (legacy v60 row) self-closes at its deadline; ``stopPoll`` raises
``TelegramBadRequest`` and no closed-poll snapshot with native totals was
ever stored.  The durable period ballots must NOT be trusted blindly: the
vote fails closed as ``VOTE_FAILED incomplete_ballots`` with no moderation
effect, a revoked grant and refund/attention, and a truthful public result.

New polls published under the lossless write-ahead capture guarantee keep
their normal self-close tally.  Execution failures after an approved vote
also terminate consistently: failed vote, revoked grant, cancelled/refunded
order, and a public result (or in-place correction of a previously sent
message) that never claims the action is still waiting to execute.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest

from services import action_grants
from services import shop_moderation_intent as moderation
from services import shop_vote_conditions as conditions
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_orders import (
    FinancialState,
    OrderStatus,
    RefundScenario,
)
from tests.support import vote_simulation as sim

VOTERS = list(range(2001, 2024))
RETRACTED = 2023
POLL_SECONDS = 10


def _members() -> dict[int, str]:
    ids = [*VOTERS, 11, 12, 13, sim.DEFAULT_TARGET, sim.DEFAULT_BUYER]
    return {int(uid): "member" for uid in ids}


def _document(*, revision: int, capability: str = "mute",
              duration_seconds: int | None = 600,
              indefinite: bool = False) -> dict:
    return conditions.build_deterministic_document(
        capability=capability,
        duration_seconds=duration_seconds,
        cadence=1,
        target_scope="member",
        target_user_id=sim.DEFAULT_TARGET,
        target_username=f"u{sim.DEFAULT_TARGET}",
        target_label=f"U{sim.DEFAULT_TARGET}",
        initiator_user_id=sim.DEFAULT_BUYER,
        revision=int(revision),
        decision_mode="poll",
        poll_duration_seconds=POLL_SECONDS,
        indefinite=indefinite,
    )


def _legacy_intent(document: dict) -> dict:
    effect = document.get("effect") or {}
    target = document.get("target") or {}
    draft = moderation.IntentDraft(
        capability=str(effect.get("capability") or "mute"),
        target_user_id=target.get("user_id"),
        target_label=str(target.get("label") or ""),
        target_username=str(target.get("username") or ""),
        target_message_id=target.get("message_id"),
        duration_seconds=effect.get("duration_seconds"),
        indefinite=bool(effect.get("indefinite")),
        cadence=int(effect.get("cadence") or 1),
        reason="",
        proposal_text="legacy self-close",
    )
    intent = draft.as_intent()
    intent.update({
        "decision_mode": "poll",
        "single_rule": True,
        "policy_id": str(document.get("policy_id") or ""),
        "approval": dict(document.get("approval") or {}),
        "minimum_open_seconds": 0,
        "early_completion": False,
        "proposal_validity_seconds": 0,
        "initiator_user_id": sim.DEFAULT_BUYER,
        "initiator_is_owner": False,
        "indefinite": bool(effect.get("indefinite")),
        "cadence": effect.get("cadence"),
        "match_media": effect.get("match_media"),
        "schedule": effect.get("schedule"),
        "effect_duration_seconds": effect.get("effect_duration_seconds"),
    })
    assert "durable_capture" not in intent
    return intent


async def _create_legacy_poll(stack, *, price: int = 0,
                              capability: str = "mute",
                              duration: int | None = 600,
                              indefinite: bool = False,
                              poll_id: str = "legacy-selfclose-poll",
                              message_id: int = 777):
    order = await sim.purchase(
        stack, ProductKey.MODERATION, price=price,
        duration_seconds=(duration if duration is not None else 0),
        target=sim.moderation_target(duration_seconds=duration or 0))
    grant_id = await sim.grant_id_for_order(stack, order.order_id)
    document = _document(revision=int(order.quote.revision),
                         capability=capability, duration_seconds=duration,
                         indefinite=indefinite)
    intent = _legacy_intent(document)
    now = int(stack.clock["now"])
    vote = votes.VoteRecord(
        vote_id=f"legacy-{poll_id}",
        kind=votes.KIND_MODERATION,
        order_id=order.order_id,
        grant_id=str(grant_id),
        chat_id=sim.DEFAULT_CHAT,
        scope_key=f"chat:{sim.DEFAULT_CHAT}",
        buyer_user_id=sim.DEFAULT_BUYER,
        revision=int(order.quote.revision),
        state=votes.VOTE_OPEN,
        intent=intent,
        question="legacy poll",
        description="",
        proposal_text="legacy self-close",
        poll_id=poll_id,
        message_id=message_id,
        closes_at=now + POLL_SECONDS,
        created_at=now,
        updated_at=now,
        result={},
        policy=dict(document),
        policy_hash=str(document.get("policy_id") or ""),
        policy_schema_version=60,
        opens_at=now,
        valid_until=None,
    )
    assert stack.vote_store.create(vote)
    stack.session.polls[poll_id] = {
        "chat_id": sim.DEFAULT_CHAT,
        "message_id": message_id,
        "question": "legacy poll",
        "options": ["За", "Против"],
        "ballots": {},
    }
    stack.session.poll_by_message[message_id] = poll_id
    return order, grant_id, stack.vote_store.get(vote.vote_id)


def _raise_telegram_bad_request_on_stop(stack) -> None:
    original = stack.session.make_request

    async def make_request(bot, method, timeout=None):
        if type(method).__name__ == "StopPoll":
            raise TelegramBadRequest(
                method=None,
                message="Bad Request: poll has already been closed")
        return await original(bot, method, timeout=timeout)

    stack.session.make_request = make_request


async def _cast_production_shape(stack, vote_id: str) -> None:
    for uid in VOTERS[:12]:
        await stack.cast(vote_id, uid, votes.OPTION_YES)
    for uid in VOTERS[12:22]:
        await stack.cast(vote_id, uid, votes.OPTION_NO)
    await stack.cast(vote_id, RETRACTED, votes.OPTION_YES)
    await stack.cast(vote_id, RETRACTED, None)
    stored = stack.vote_store.ballots(vote_id)
    assert len(stored) == 23
    assert sum(1 for b in stored if b.choice == votes.OPTION_YES) == 12
    assert sum(1 for b in stored if b.choice == votes.OPTION_NO) == 10
    assert sum(1 for b in stored if b.retracted) == 1


@pytest.mark.asyncio
async def test_production_shape_legacy_self_close_fails_closed_no_effect(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=30, members=_members())
    try:
        order, grant_id, vote = await _create_legacy_poll(stack)
        await _cast_production_shape(stack, vote.vote_id)
        _raise_telegram_bad_request_on_stop(stack)
        stack.advance(POLL_SECONDS + 1)
        await stack.lifecycle.finalize_due()

        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "incomplete_ballots"
        assert fresh.result["reason"] == "incomplete_ballots"
        assert "approved" not in fresh.result
        assert fresh.result["native_total"] is None
        assert fresh.result["unverified_durable_tally"] is True
        assert fresh.result["recorded"] == 22
        assert fresh.result["period_recorded"] == 22
        assert fresh.result["closed_source"] == "self_closed"
        assert "tally_source" not in fresh.result

        # No moderation effect / no ban / no grant reuse.
        assert stack.session.restricted == []
        assert stack.session.banned == []
        grant = await action_grants.get_grant(stack.db, grant_id)
        assert grant is not None
        assert grant.state == action_grants.STATE_REVOKED
        assert grant.reason == "incomplete_ballots"

        # Free order cancelled, no refund outbox; public result is truthful.
        fresh_order = stack.shop_store.get(order.order_id)
        assert fresh_order.status is OrderStatus.CANCELLED
        assert fresh_order.failure_reason == "incomplete_ballots"
        assert stack.shop_store.outbox_entries() == []
        texts = [str(m.get("text") or "") for m in stack.session.messages]
        assert any("Не удалось достоверно определить итог голосования."
                   in text for text in texts), texts
        joined = "\n".join(texts)
        assert "Голосование прошло" not in joined
        assert "принято" not in joined.lower()
        assert "ожидает" not in joined
        assert "ждём исполнения" not in joined

        # Repeat ticks never approve/execute or double-publish.
        await stack.lifecycle.finalize_due()
        await stack.lifecycle.recover_stale()
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_FAILED
        assert len([t for t in texts if t]) == \
            len([m for m in stack.session.messages if m.get("text")])
        assert len([m for m in stack.session.messages
                    if "Не удалось достоверно определить итог голосования."
                    in str(m.get("text") or "")]) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_production_shape_legacy_self_close_paid_goes_to_attention(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=75, member_count=30, members=_members())
    try:
        order, grant_id, vote = await _create_legacy_poll(
            stack, price=75, poll_id="legacy-paid-poll", message_id=778)
        await _cast_production_shape(stack, vote.vote_id)
        _raise_telegram_bad_request_on_stop(stack)
        stack.advance(POLL_SECONDS + 1)
        await stack.lifecycle.finalize_due()

        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "incomplete_ballots"
        assert "approved" not in fresh.result
        assert stack.session.restricted == []
        assert stack.session.banned == []
        paid_order = stack.shop_store.get(order.order_id)
        assert paid_order.financial_state is FinancialState.REFUND_ATTENTION
        assert stack.shop_store.outbox_entries() == []
        entries = stack.shop_store.entries_for_order(order.order_id)
        assert any(getattr(e.kind, "value", e.kind) == "refund_attention"
                   for e in entries), entries
        grant = await action_grants.get_grant(stack.db, grant_id)
        assert grant.state == action_grants.STATE_REVOKED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_marked_poll_self_close_keeps_normal_tally(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=8,
        members=_members())
    try:
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600))
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        assert vote.intent.get("durable_capture") == \
            "write_ahead_spool_v1"
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.session.stop_poll_raises = True
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED, (
            fresh.failure_reason, dict(fresh.result or {}))
        assert fresh.result["yes"] == 2 and fresh.result["no"] == 0
        assert fresh.result["tally_source"] == "durable_period_ballots"
        assert [r["user_id"] for r in stack.session.restricted] \
            == [sim.DEFAULT_TARGET]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_closed_update_after_deadline_races_are_adopted_once(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=10, members=_members())
    try:
        _order, _grant_id, vote = await _create_legacy_poll(
            stack, poll_id="legacy-race-poll", message_id=779)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        # Simulate the authoritative closed update arriving immediately after
        # _stop_poll returned "self-closed without total" (race window).
        original_stop = stack.lifecycle._stop_poll

        async def stop_then_snapshot(v):
            outcome = await original_stop(v)
            stack.vote_store.record_poll_closed_update(
                vote.poll_id, native_total=2, native_options=[2, 0])
            return outcome

        stack.lifecycle._stop_poll = stop_then_snapshot
        stack.session.stop_poll_raises = True
        stack.advance(POLL_SECONDS + 1)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["native_total"] == 2
        assert fresh.result["native_options"] == [2, 0]
        assert fresh.result["closed_source"] == "closed_update"
        assert fresh.result["yes"] == 2 and fresh.result["no"] == 0
        events_before = stack.vote_store.events(vote.vote_id)
        # Late/duplicate closed update after terminal state is ignored and
        # cannot mutate or double-finalize the outcome.
        assert stack.vote_store.record_poll_closed_update(
            vote.poll_id, native_total=99, native_options=[99, 0]) is False
        await stack.lifecycle.finalize_due()
        await stack.lifecycle.recover_stale()
        final = stack.vote_store.get(vote.vote_id)
        assert final.state == votes.VOTE_EXECUTED
        assert final.result["native_total"] == 2
        events_after = stack.vote_store.events(vote.vote_id)
        assert [e["action"] for e in events_after].count("approved") == 1
        assert len(events_before) == len(events_after)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_target_left_execution_failure_consistent_and_truthful(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=8, members=_members())
    try:
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600))
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        grant_id = await sim.grant_id_for_order(stack, order.order_id)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        # A permanent refusal (bot lost restrict rights) still fails closed
        # and settles grant/order/public result truthfully.  A left target is
        # now covered by the durable deferred-moderation contract instead.
        stack.session.bot_can_restrict = False
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()

        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "target:bot_cannot_restrict"
        assert fresh.result.get("approved") is True
        assert stack.session.restricted == []
        assert stack.session.banned == []
        grant = await action_grants.get_grant(stack.db, grant_id)
        assert grant is not None
        assert grant.state == action_grants.STATE_REVOKED
        fresh_order = stack.shop_store.get(order.order_id)
        assert fresh_order.status is OrderStatus.CANCELLED
        assert fresh_order.failure_reason == "moderation_target_unavailable"

        facts = await stack.lifecycle._result_facts(fresh)
        assert facts["outcome"] == "execution_failed"
        assert facts["effect_state"] == "not_applied"
        status = stack.lifecycle._status_text(facts)
        assert "не выполнено" in status
        assert "ожидает" not in status
        fact_block = stack.lifecycle._facts_text(facts)
        assert "голосование прошло, но действие не выполнено" in fact_block
        assert "ожидает применения" not in fact_block
        fallback = stack.lifecycle._render_factual_fallback(facts)
        assert "Действие не применено." in fallback
        assert "ожидает" not in fallback

        messages_before = len(stack.session.messages)
        await stack.run_vote_worker()
        await stack.lifecycle.recover_stale()
        assert len(stack.session.messages) == messages_before
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_FAILED
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.CANCELLED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_failed_execution_corrects_previously_sent_pending_result(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=8, members=_members())
    try:
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600))
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        # Simulate a result message that was already sent while the vote was
        # still in EXECUTING (stale "waiting for execution" claim).
        approved_result = {
            "approved": True, "yes": 2, "no": 0, "valid": 2,
            "eligible": 2, "public_result": {"state": "pending",
                                             "attempts": 0},
        }
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_EXECUTING, result=approved_result)
        executing = stack.vote_store.get(vote.vote_id)
        assert await stack.lifecycle._deliver_public_result(executing) is True
        sent = [m for m in stack.session.messages
                if "Голосование прошло" in str(m.get("text") or "")]
        assert len(sent) == 1, stack.session.messages
        assert "Действие выполняется." in str(sent[0]["text"])
        sent_count = len(stack.session.messages)

        await stack.lifecycle._fail_execution(
            executing, "target:target_not_member", approved_result,
            refund_scenario=RefundScenario.MODERATION_TARGET_UNAVAILABLE,
            refund_reason="moderation_target_unavailable")
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.result["public_result"]["state"] == "sent"
        # No second message; the existing one is edited to the truthful
        # terminal failure state.
        assert len(stack.session.messages) == sent_count
        assert len(stack.session.edited_messages) == 1
        edited = stack.session.edited_messages[0]
        assert edited["message_id"] == sent[0]["message_id"]
        text = str(edited["text"])
        assert "Действие применено" not in text
        assert "Действие выполнено" not in text
        assert "Действие выполняется" not in text
        assert "ожидает" not in text
        assert "Действие не применено." in text
        actions = [e["action"] for e in stack.vote_store.events(vote.vote_id)]
        assert actions.count("public_result_edited") == 1
        assert actions.count("public_result_sent") == 1
        # The order/refund/grant side is settled once, not duplicated.
        fresh_order = stack.shop_store.get(order.order_id)
        assert fresh_order.status is OrderStatus.CANCELLED
        assert stack.session.restricted == []
        await stack.lifecycle.recover_stale()
        assert len(stack.session.messages) == sent_count
        assert len(stack.session.edited_messages) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_cancelled_vote_pending_result_reports_cancelled_truthfully(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=8, members=_members())
    try:
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600))
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        result = await stack.lifecycle.cancel(
            vote.vote_id, actor_user_id=sim.DEFAULT_BUYER)
        assert result.ok is True
        assert await stack.lifecycle.publish_pending_results() == [
            vote.vote_id]
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_CANCELLED
        texts = [str(m.get("text") or "") for m in stack.session.messages
                 if "Голосование отменено." in str(m.get("text") or "")]
        assert len(texts) == 1
        assert "Голосование отменено." in texts[0]
        assert "Не удалось достоверно определить" not in texts[0]
        assert "ожидает" not in texts[0]
        assert await stack.lifecycle.publish_pending_results() == []
    finally:
        await stack.close()
