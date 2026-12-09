"""Single deterministic voting rule for every chat size (owner 2026-12-09).

New votes are ordinary native polls decided after the timer by a strict
majority of valid ballots: «За» > «Против» approves; a tie, an empty poll or
more «Против» rejects. Chat size, participant count, turnout and owner status
never change the result. Legacy frozen rows keep their historical outcome.

These tests use the real lifecycle, store, poll and grant code on a throwaway
SQLite database; only Telegram's external poll/membership state is simulated.
"""
from __future__ import annotations

import pytest

from services import shop_vote_conditions as conditions
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from tests.support import vote_simulation as sim

CHAT = sim.DEFAULT_CHAT
BUYER = sim.DEFAULT_BUYER


def _members(*ids: int) -> dict[int, str]:
    return {int(uid): "member" for uid in (*ids, sim.DEFAULT_TARGET)}


def _document(*, poll_seconds: int = 600) -> dict:
    return conditions.build_deterministic_document(
        capability="mute",
        duration_seconds=600,
        cadence=1,
        target_scope="member",
        target_user_id=sim.DEFAULT_TARGET,
        target_username=f"u{sim.DEFAULT_TARGET}",
        target_label=f"U{sim.DEFAULT_TARGET}",
        initiator_user_id=BUYER,
        revision=1,
        decision_mode="poll",
        poll_duration_seconds=poll_seconds,
    )


async def _open_vote(stack):
    order = await sim.purchase(
        stack, ProductKey.MODERATION, price=0, duration_seconds=600,
        target=sim.moderation_target(duration_seconds=600),
        vote_policy=_document())
    await sim.publish_via_worker(stack)
    return order, sim.latest_vote(stack, order.order_id)


def test_decide_outcome_is_the_single_rule():
    assert conditions.decide_outcome(1, 0) == conditions.OUTCOME_APPROVED
    assert conditions.decide_outcome(0, 1) == conditions.OUTCOME_REJECTED
    assert conditions.decide_outcome(0, 0) == conditions.OUTCOME_NO_VOTES
    assert conditions.decide_outcome(1, 1) == conditions.OUTCOME_TIE
    assert conditions.decide_outcome(2, 1) == conditions.OUTCOME_APPROVED
    assert conditions.decide_outcome(1, 2) == conditions.OUTCOME_REJECTED


def test_terms_text_states_the_single_rule():
    from services import shop_moderation_intent as moderation

    text = moderation.build_terms_text(
        moderation.IntentDraft(
            capability=moderation.CAP_MUTE, target_user_id=sim.DEFAULT_TARGET,
            target_username="u", duration_seconds=600, cadence=1,
            proposal_text="mute"),
        quorum=0, poll_seconds=600, price_text="Бесплатно",
        cleanup_guaranteed=True, free=True)
    lowered = text.lower()
    assert "кворум" not in lowered
    assert "«за» больше «против»" in lowered
    assert "один голос" not in lowered
    assert "открытое" not in lowered


@pytest.mark.asyncio
@pytest.mark.parametrize("member_count", [3, 4, 8])
@pytest.mark.parametrize("yes,no,state", [
    (1, 0, votes.VOTE_EXECUTED),
    (0, 1, votes.VOTE_REJECTED),
    (1, 1, votes.VOTE_REJECTED),
    (0, 0, votes.VOTE_REJECTED),
    (2, 1, votes.VOTE_EXECUTED),
])
async def test_same_result_across_chat_sizes(
        tmp_path, member_count, yes, no, state):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=member_count,
        members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_vote(stack)
        voters = list(range(11, 11 + yes + no))
        for index in range(yes):
            await stack.cast(vote.vote_id, voters[index], votes.OPTION_YES)
        for index in range(no):
            await stack.cast(
                vote.vote_id, voters[yes + index], votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == state
        assert row.result["yes"] == yes and row.result["no"] == no
        assert "quorum" not in row.result
        if state == votes.VOTE_EXECUTED:
            assert stack.session.restricted
            assert stack.shop_store.get(order.order_id).status \
                is OrderStatus.DELIVERED
        else:
            assert stack.session.restricted == []
            # A paid order would be refunded; a free one is cancelled.
            assert stack.shop_store.get(order.order_id).status in (
                OrderStatus.CANCELLED, OrderStatus.FAILED,
                OrderStatus.REFUNDED)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_vote_change_before_close_uses_last_ballot(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=4,
        members=_members(11, 12, 13))
    try:
        _order, vote = await _open_vote(stack)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 11, votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.result["yes"] == 0 and row.result["no"] == 1
        assert row.state == votes.VOTE_REJECTED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_late_vote_after_close_is_excluded(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=4,
        members=_members(11, 12))
    try:
        _order, vote = await _open_vote(stack)
        stack.advance(int(vote.closes_at) - int(vote.opens_at))
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(1)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.session.stop_poll_raises = True
        await stack.lifecycle.finalize_due()
        row = stack.vote_store.get(vote.vote_id)
        assert row.result["yes"] == 1
        assert row.result["late_excluded"] == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_rejection_refunds_paid_order_once(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=75, member_count=4,
        members=_members(11, 12, 13))
    try:
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=75, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600),
            vote_policy=_document())
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        await stack.cast(vote.vote_id, 11, votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert stack.session.restricted == []
        assert len(sim.outbox_refunds(stack)) == 1
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
        # A repeated tick never creates a second refund.
        await stack.run_vote_worker()
        assert len(sim.outbox_refunds(stack)) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_no_replay_after_restart(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=4,
        members=_members(11, 12, 13))
    try:
        _order, vote = await _open_vote(stack)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_EXECUTED
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()

    # Restart on the same durable file; the terminal row must not re-execute.
    stack2 = await sim.build_stack(None, existing=stack)
    try:
        await stack2.run_vote_worker()
        assert stack2.vote_store.get(vote.vote_id).state == votes.VOTE_EXECUTED
        assert len(stack2.session.restricted) == 1
    finally:
        await stack2.close()
