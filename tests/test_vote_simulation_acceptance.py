from __future__ import annotations

import pytest

from services import action_grants
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from tests.support.vote_simulation import (
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    DEFAULT_TARGET,
    build_stack,
    grant_id_for_order,
    latest_vote,
    moderation_target,
    outbox_refunds,
    personality_target,
    purchase,
    publish_via_worker,
    restart,
)


def _set_policy(monkeypatch, **overrides):
    values = dict(poll_seconds=600, quorum=3, adaptive_quorum=True,
                  microgroup_owner_confirmation=False)
    values.update(overrides)
    policy = votes.VotePolicy(**values)
    monkeypatch.setattr(votes, "vote_policy", lambda: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)
    return policy


def _members(*user_ids: int, target: int = DEFAULT_TARGET) -> dict[int, str]:
    return {int(uid): "member" for uid in (*user_ids, target)}


async def _open_moderation(stack, *, price: int = 0,
                           target: dict | None = None,
                           duration: int = 600,
                           buyer: int = 7001):
    order = await purchase(
        stack, ProductKey.MODERATION, price=price, buyer=buyer,
        duration_seconds=duration,
        target=target or moderation_target(duration_seconds=duration))
    await publish_via_worker(stack)
    return order, latest_vote(stack, order.order_id)


async def _open_personality(stack, *, price: int = 0, text: str,
                            duration: int = 3600, buyer: int = 7001):
    order = await purchase(
        stack, ProductKey.PERSONALITY_VOTE, price=price, buyer=buyer,
        duration_seconds=duration,
        target=personality_target(text=text))
    await publish_via_worker(stack)
    return order, latest_vote(stack, order.order_id)


@pytest.mark.asyncio
async def test_smoke_positive_paid_vote(tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    members = _members(11, 12, 13, 14)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=members, owner_id=DEFAULT_OWNER)
    try:
        order, vote = await _open_moderation(stack, price=75)
        assert vote.state == votes.VOTE_OPEN
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["approved"] is True
        assert row.result["quorum_source"] == "adaptive"
        assert stack.session.restricted[0]["user_id"] == DEFAULT_TARGET
        assert stack.shop_store.get(order.order_id).status is OrderStatus.DELIVERED

        # The granted action is consumed exactly once; replaying the same
        # action key stays idempotent.
        grant_id = await grant_id_for_order(stack, order.order_id)
        action_key = f"vote:{vote.vote_id}:execute"
        first = await stack.shop_grants.consume_for_action(grant_id, action_key)
        second = await stack.shop_grants.consume_for_action(grant_id, action_key)
        assert first.ok is True and first.already_consumed is True
        assert second.ok is True and second.already_consumed is True
        assert first.uses_count == second.uses_count
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT COUNT(*) FROM action_grant_usages "
            "WHERE grant_id=? AND action_key=?", (grant_id, action_key))
        assert (await cursor.fetchone())[0] == 1
        # Duplicate ticks and a late duplicate poll update do not re-apply it.
        await stack.cast(vote.vote_id, 14, votes.OPTION_YES)
        await stack.run_vote_worker()
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_lost_vote_refunds_exactly_once_across_retries_and_restart(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    members = _members(11, 12, 13, 14)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=members)
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_NO)
        await stack.cast(vote.vote_id, 13, votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.result["yes"] == 1 and row.result["no"] == 2
        assert stack.session.restricted == []
        assert len(outbox_refunds(stack)) == 1
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING

        # Duplicate poll updates, repeated ticks and a restart must never
        # create a second refund or a late sanction.
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.run_vote_worker()
        await stack.lifecycle.recover_stale()
        stack.lifecycle.reconcile_orders()
        assert len(outbox_refunds(stack)) == 1
        assert stack.session.restricted == []

        stack = await restart(stack)
        await stack.run_vote_worker()
        await stack.lifecycle.recover_stale()
        stack.lifecycle.reconcile_orders()
        assert len(outbox_refunds(stack)) == 1
        assert stack.session.restricted == []
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_REJECTED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_adaptive_quorum_is_capped_by_real_eligible_voters(
        tmp_path, monkeypatch):
    # "3 participants, one is the bot": owner + one member + bot. Configured
    # quorum 3 must not become an impossible requirement.
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    stack = await build_stack(tmp_path, price=0, member_count=3,
                              members={11: "member"},
                              owner_id=DEFAULT_OWNER)
    try:
        order, vote = await _open_personality(
            stack, text="спокойная личность", buyer=11)
        assert vote.state == votes.VOTE_OPEN
        assert stack.session.polls, "regular group must use a native poll"
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, DEFAULT_OWNER, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.result["eligible_voters"] == 2
        assert row.result["quorum"] == 2
        assert row.result["quorum_source"] == "adaptive"
        assert row.state == votes.VOTE_EXECUTED
        assert stack.persona.overrides == "спокойная личность"
        assert stack.shop_store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_adaptive_quorum_does_not_lower_a_reachable_configuration(
        tmp_path, monkeypatch):
    # 3 eligible voters: quorum 3 stays 3, two votes are not enough.
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    stack = await build_stack(tmp_path, price=0, member_count=4,
                              members=_members(11, 12, 13),
                              owner_id=DEFAULT_OWNER)
    try:
        order, vote = await _open_personality(
            stack, text="слишком рано", buyer=11)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.result["eligible_voters"] == 3
        assert row.result["quorum"] == 3
        assert row.state == votes.VOTE_REJECTED
        assert stack.persona.overrides == "исходная личность"
        assert stack.shop_store.get(order.order_id).status is OrderStatus.FAILED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_microgroup_owner_initiated_moderation_executes_without_poll(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=True)
    stack = await build_stack(tmp_path, price=0, member_count=3,
                              members={DEFAULT_TARGET: "member"},
                              owner_id=DEFAULT_OWNER)
    try:
        order, vote = await _open_moderation(
            stack, price=0, buyer=DEFAULT_OWNER,
            target=moderation_target(target_user_id=DEFAULT_TARGET))
        assert not stack.session.polls
        assert vote.state == votes.VOTE_EXECUTED
        assert votes.decision_mode_of(vote.intent) \
            == votes.DECISION_OWNER_CONFIRMATION
        assert stack.session.restricted[0]["user_id"] == DEFAULT_TARGET
        assert stack.shop_store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_microgroup_member_needs_factual_owner_confirmation(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=True)
    stack = await build_stack(tmp_path, price=0, member_count=3,
                              members={11: "member"}, owner_id=DEFAULT_OWNER)
    try:
        rejected_order, rejected_vote = await _open_personality(
            stack, text="не та личность", buyer=11)
        assert not stack.session.polls
        assert rejected_vote.state == votes.VOTE_OPEN
        controls = [m for m in stack.session.messages
                    if m.get("reply_markup") is not None]
        assert controls
        assert "Решение подтверждает владелец группы" in controls[0]["text"]
        assert any("ownerok" in str(getattr(button, "callback_data", ""))
                   for row in controls[0]["reply_markup"].inline_keyboard
                   for button in row)

        # A regular member cannot confirm, even though the vote belongs to
        # their own proposal.
        await stack.click(f"shopmod:ownerok:{rejected_vote.vote_id}", 11)
        assert stack.vote_store.get(rejected_vote.vote_id).state == votes.VOTE_OPEN
        assert stack.session.restricted == []
        assert any("только владелец группы" in answer["text"]
                   for answer in stack.session.callback_answers)

        # The factual group creator may reject; the free order is cancelled
        # and the persona is not applied.
        await stack.click(f"shopmod:ownerno:{rejected_vote.vote_id}",
                          DEFAULT_OWNER)
        assert stack.vote_store.get(rejected_vote.vote_id).state \
            == votes.VOTE_REJECTED
        assert stack.persona.overrides == "исходная личность"
        await stack.run_vote_worker()
        assert stack.shop_store.get(rejected_order.order_id).status \
            is OrderStatus.FAILED

        order, vote = await _open_personality(
            stack, text="новая личность", buyer=11)
        await stack.click(f"shopmod:ownerok:{vote.vote_id}", DEFAULT_OWNER)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.persona.overrides == "новая личность"
        assert stack.shop_store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_tie_is_not_approval_even_when_quorum_is_reached(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=7,
                              members=_members(11, 12, 13, 14, 15))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_NO)
        await stack.cast(vote.vote_id, 14, votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.result["valid"] == 4
        assert row.result["yes"] == row.result["no"] == 2
        assert row.result["approved"] is False
        assert row.state == votes.VOTE_REJECTED
        assert stack.session.restricted == []
        assert len(outbox_refunds(stack)) == 1
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_competing_polls_in_one_chat_are_isolated(tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(
        tmp_path, price=0, member_count=6,
        members=_members(11, 12, 13, 14, 5005, 5006))
    try:
        order_a, vote_a = await _open_moderation(
            stack, target=moderation_target(target_user_id=5005))
        order_b, vote_b = await _open_moderation(
            stack, target=moderation_target(target_user_id=5006))
        assert len(stack.session.polls) == 2
        assert vote_a.poll_id != vote_b.poll_id

        # Poll A passes; poll B fails. Each ballot is bound to its own poll id.
        await stack.cast(vote_a.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote_a.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote_a.vote_id, 13, votes.OPTION_YES)
        await stack.cast(vote_b.vote_id, 11, votes.OPTION_NO)
        await stack.cast(vote_b.vote_id, 12, votes.OPTION_NO)
        await stack.cast(vote_b.vote_id, 13, votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()

        assert stack.vote_store.get(vote_a.vote_id).state == votes.VOTE_EXECUTED
        assert stack.vote_store.get(vote_b.vote_id).state == votes.VOTE_REJECTED
        assert [entry["user_id"] for entry in stack.session.restricted] == [5005]
        assert stack.shop_store.get(order_a.order_id).status \
            is OrderStatus.DELIVERED
        assert stack.shop_store.get(order_b.order_id).status \
            is OrderStatus.CANCELLED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_buyer_cancel_via_callback_refunds_exactly_once(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.click(f"shopmod:cancel:{vote.vote_id}", 9999)
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_OPEN
        assert outbox_refunds(stack) == []

        await stack.click(f"shopmod:cancel:{vote.vote_id}", 7001)
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_CANCELLED
        assert len(outbox_refunds(stack)) == 1
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
        assert (DEFAULT_CHAT, vote.message_id) in stack.session.deleted

        # Repeated click and a late poll answer never re-execute or re-refund.
        await stack.click(f"shopmod:cancel:{vote.vote_id}", 7001)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.run_vote_worker()
        assert len(outbox_refunds(stack)) == 1
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_vote_change_and_retraction_follow_last_update(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=0, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order_a, vote_a = await _open_moderation(stack)
        await stack.cast(vote_a.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote_a.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote_a.vote_id, 13, votes.OPTION_YES)
        await stack.cast(vote_a.vote_id, 13, votes.OPTION_NO)

        order_b, vote_b = await _open_moderation(stack)
        await stack.cast(vote_b.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote_b.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote_b.vote_id, 13, votes.OPTION_YES)
        await stack.cast(vote_b.vote_id, 13, None)

        stack.advance(601)
        await stack.run_vote_worker()
        row_a = stack.vote_store.get(vote_a.vote_id)
        row_b = stack.vote_store.get(vote_b.vote_id)
        assert row_a.result["yes"] == 2 and row_a.result["no"] == 1
        assert row_a.state == votes.VOTE_EXECUTED
        assert row_b.result["valid"] == 2
        assert row_b.state == votes.VOTE_REJECTED
        assert [entry["user_id"] for entry in stack.session.restricted] \
            == [DEFAULT_TARGET]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_non_member_and_bot_ballots_are_not_valid(tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(
        tmp_path, price=0, member_count=5,
        members=_members(11, 12, 13, 14))
    try:
        stack.session.members[98] = "restricted"
        stack.session.members[99] = "left"
        stack.session.restricted_nonmembers.add(98)
        order, vote = await _open_moderation(stack)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 42, votes.OPTION_YES)   # the bot
        await stack.cast(vote.vote_id, 99, votes.OPTION_YES)   # not a member
        await stack.cast(vote.vote_id, 98, votes.OPTION_YES)   # restricted out
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.result["valid"] == 2
        assert row.result["eligible"] == 2
        assert row.state == votes.VOTE_REJECTED
        assert stack.session.restricted == []
        assert stack.shop_store.get(order.order_id).status is OrderStatus.CANCELLED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_personality_applies_then_expires_on_controlled_clock(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=0, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_personality(
            stack, text="временная личность", duration=3600)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.persona.overrides == "временная личность"
        assert row.role_until == stack.clock["now"] + 3600
        assert stack.shop_store.get(order.order_id).status is OrderStatus.DELIVERED

        stack.advance(3601)
        await stack.run_vote_worker()
        assert stack.persona.overrides == "исходная личность"
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_EXPIRED
        await stack.run_vote_worker()
        assert stack.persona.overrides == "исходная личность"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_closed_poll_update_survives_unavailable_stop_poll(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        await stack.feed_closed_poll(vote.vote_id)
        stack.session.stop_poll_raises = True
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["native_total"] == 3
        assert stack.session.restricted[0]["user_id"] == DEFAULT_TARGET
        assert stack.shop_store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restart_mid_vote_resumes_without_second_poll(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        poll_id = vote.poll_id
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)

        stack = await restart(stack)
        assert len(stack.session.polls) == 1
        assert stack.vote_store.get(vote.vote_id).poll_id == poll_id
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.session.restricted[0]["user_id"] == DEFAULT_TARGET
        assert stack.shop_store.get(order.order_id).status is OrderStatus.DELIVERED
        assert len(stack.session.polls) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_emergency_stop_blocks_execution_and_refunds_once(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stopped = await action_grants.engage_emergency_stop(
            stack.db, scope_key=f"chat:{DEFAULT_CHAT}",
            reason="simulation_stop", actor_user_id=1,
            admin_verified=True)
        assert stopped.stopped is True
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert str(row.failure_reason).startswith("gate:")
        assert stack.session.restricted == []
        assert len(outbox_refunds(stack)) == 1
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
        await stack.run_vote_worker()
        stack.lifecycle.reconcile_orders()
        assert len(outbox_refunds(stack)) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_target_leaving_after_vote_fails_closed_and_refunds(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stack.session.members[DEFAULT_TARGET] = "left"
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "target:target_not_member"
        assert stack.session.restricted == []
        assert len(outbox_refunds(stack)) == 1
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_personality_activation_failure_refunds_once(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_personality(
            stack, price=75, text="не применится", duration=3600)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stack.persona.fail_writes = True
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "persona_apply_failed"
        assert stack.persona.overrides == "исходная личность"
        assert len(outbox_refunds(stack)) == 1
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
        await stack.run_vote_worker()
        stack.lifecycle.reconcile_orders()
        assert len(outbox_refunds(stack)) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_emergency_stop_cancels_an_open_proposal_without_auto_refund(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        stopped = await action_grants.engage_emergency_stop(
            stack.db, scope_key=f"chat:{DEFAULT_CHAT}",
            reason="simulation_stop_open", actor_user_id=1,
            admin_verified=True)
        assert stopped.stopped is True
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_CANCELLED
        assert row.failure_reason == "emergency_stop"
        assert stack.session.restricted == []
        assert outbox_refunds(stack) == []
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_ATTENTION
        await stack.run_vote_worker()
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_ATTENTION
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_pre_registered_managed_action_is_resumable_after_restart(
        tmp_path, monkeypatch):
    """A crash between managed-action registration and the effect must retry.

    The lifecycle registers ``vote:<id>:execute`` before the effect. If the
    process dies after that INSERT, ``approved`` recovery calls
    ``_execute_approved`` again. The durable row is exactly the state the
    retry needs, so the repeated registration is an idempotent success and
    the approved action resumes within the declared execution window —
    applying the paid sanction once, spending the grant once, and refunding
    nothing.
    """
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        grant_id = await grant_id_for_order(stack, order.order_id)
        action_ref = f"vote:{vote.vote_id}:execute"
        # What the previous attempt durably wrote before the process died.
        assert await action_grants.register_managed_action(
            stack.db, action_ref=action_ref, grant_id=grant_id,
            scope_key=f"chat:{DEFAULT_CHAT}") is True
        stack = await restart(stack)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            f"recovery refused the pre-registered action: "
            f"state={row.state} reason={row.failure_reason!r}")
        assert [r["user_id"] for r in stack.session.restricted] \
            == [DEFAULT_TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert outbox_refunds(stack) == []
        # Exactly one consumption row for this action, and duplicate ticks or
        # a late ballot neither re-apply nor refund.
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT COUNT(*) FROM action_grant_usages "
            "WHERE grant_id=? AND action_key=?", (grant_id, action_ref))
        assert (await cursor.fetchone())[0] == 1
        await stack.cast(vote.vote_id, 14, votes.OPTION_YES)
        await stack.run_vote_worker()
        stack.lifecycle.reconcile_orders()
        assert len(stack.session.restricted) == 1
        assert outbox_refunds(stack) == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_pre_consumed_managed_action_resumes_without_second_use(
        tmp_path, monkeypatch):
    """The other pre-effect crash window: grant spent, marker not yet written.

    The durable ``APPROVED -> EXECUTING`` marker is written before the
    external effect, so an ``approved`` vote that already consumed its grant
    has certainly not applied the sanction yet. Recovery must resume it,
    keep the consumption idempotent (no second use, no second refund) and
    apply the effect once.
    """
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        grant_id = await grant_id_for_order(stack, order.order_id)
        action_ref = f"vote:{vote.vote_id}:execute"
        assert await action_grants.register_managed_action(
            stack.db, action_ref=action_ref, grant_id=grant_id,
            scope_key=f"chat:{DEFAULT_CHAT}") is True
        first = await action_grants.consume_for_action(
            stack.db, grant_id, action_ref)
        assert first.ok is True and first.already_consumed is False
        stack = await restart(stack)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            f"recovery refused the pre-consumed action: "
            f"state={row.state} reason={row.failure_reason!r}")
        assert [r["user_id"] for r in stack.session.restricted] \
            == [DEFAULT_TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert outbox_refunds(stack) == []
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT COUNT(*) FROM action_grant_usages "
            "WHERE grant_id=? AND action_key=?", (grant_id, action_ref))
        assert (await cursor.fetchone())[0] == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_conflicting_managed_action_ref_still_fails_closed(
        tmp_path, monkeypatch):
    """A real registration conflict is not a retry: no effect, one refund.

    The durable row under this ``action_ref`` belongs to another scope, so the
    retry cannot claim the stopped-action identity for this vote. The
    lifecycle keeps failing closed with exactly one refund and no sanction.
    """
    _set_policy(monkeypatch, quorum=3)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        grant_id = await grant_id_for_order(stack, order.order_id)
        action_ref = f"vote:{vote.vote_id}:execute"
        assert await action_grants.register_managed_action(
            stack.db, action_ref=action_ref, grant_id=grant_id,
            scope_key="chat:%d" % (DEFAULT_CHAT - 1)) is True
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "managed_action_unavailable"
        assert stack.session.restricted == []
        assert len(outbox_refunds(stack)) == 1
        await stack.run_vote_worker()
        stack.lifecycle.reconcile_orders()
        assert len(outbox_refunds(stack)) == 1
        assert stack.session.restricted == []
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# VOTE-GRANT-TTL-01 — grant authorization must outlive the poll
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_grant_covers_a_poll_as_long_as_the_paid_term(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3, poll_seconds=600)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75, duration=600)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        grant_id = await grant_id_for_order(stack, order.order_id)
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT expires_at FROM action_grants WHERE grant_id=?",
            (grant_id,))
        expires_at = int((await cursor.fetchone())[0])
        assert expires_at >= int(vote.closes_at) + \
            votes.VOTE_GRANT_MARGIN_SECONDS
        # The poll runs its whole window; execution happens right after it.
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            f"paid action expired with its own poll: state={row.state} "
            f"reason={row.failure_reason!r}")
        assert [r["user_id"] for r in stack.session.restricted] \
            == [DEFAULT_TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert outbox_refunds(stack) == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_expired_grant_still_fails_closed_with_one_refund(
        tmp_path, monkeypatch):
    """A genuinely expired grant is not resurrected: one refund, no effect.

    The bot is unavailable past the whole bounded authorization horizon, so
    the grant really is expired at execution. The vote still fails closed,
    the expired grant stays expired, and retries never refund twice.
    """
    _set_policy(monkeypatch, quorum=3, poll_seconds=600)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75, duration=600)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        grant_id = await grant_id_for_order(stack, order.order_id)
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT expires_at FROM action_grants WHERE grant_id=?",
            (grant_id,))
        expires_at = int((await cursor.fetchone())[0])
        # Move past the grant expiry (and therefore past the poll close) while
        # the process was effectively down.
        stack.advance(max(601, expires_at - int(stack.clock["now"]) + 1))
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "grant:grant_expired"
        assert stack.session.restricted == []
        assert len(outbox_refunds(stack)) == 1
        cursor = await conn.execute(
            "SELECT state FROM action_grants WHERE grant_id=?", (grant_id,))
        assert (await cursor.fetchone())["state"] == "expired"
        # No resurrection and no second refund on retries.
        await stack.run_vote_worker()
        stack.lifecycle.reconcile_orders()
        cursor = await conn.execute(
            "SELECT state FROM action_grants WHERE grant_id=?", (grant_id,))
        assert (await cursor.fetchone())["state"] == "expired"
        assert len(outbox_refunds(stack)) == 1
        assert stack.session.restricted == []
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# VOTE-SELFCLOSE-01 — the poll closing by its own timer must still be tallied
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_self_closed_poll_tallies_recorded_ballots(
        tmp_path, monkeypatch):
    """An auto-closed poll is finalized from its durable ballots.

    ``open_period`` makes Telegram close the poll exactly at ``closes_at``;
    the lifecycle's own ``stop_poll`` then raises (the live 2.58.303
    behaviour). With a quorum already recorded the paid action must execute,
    not be rejected as ``poll_unavailable``.
    """
    _set_policy(monkeypatch, quorum=3, poll_seconds=600)
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        # The poll reaches its own timer; stopping an already-closed poll is
        # rejected by Telegram and no closed update is stored.
        stack.session.stop_poll_raises = True
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            f"self-closed poll lost its ballots: state={row.state} "
            f"reason={row.failure_reason!r} result={dict(row.result or {})}")
        assert row.result["yes"] == 3 and row.result["no"] == 0
        assert row.result["stopped"] is False
        assert [r["user_id"] for r in stack.session.restricted] \
            == [DEFAULT_TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert outbox_refunds(stack) == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_self_closed_poll_without_quorum_reports_real_tally(
        tmp_path, monkeypatch):
    """The live shape: one real ballot must never be announced as 0/0.

    The poll self-closes, ``stop_poll`` fails, one yes is recorded. The vote
    is rejected for the real tally (no quorum), not for an unavailable poll,
    and the announcement carries the recorded numbers.
    """
    _set_policy(monkeypatch, quorum=3, poll_seconds=600)
    stack = await build_stack(tmp_path, price=0, member_count=6,
                              members=_members(11, 12, 13, 14))
    try:
        order, vote = await _open_moderation(stack, price=0)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.session.stop_poll_raises = True
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.failure_reason == "vote_not_passed"
        assert row.result["yes"] == 1 and row.result["no"] == 0
        assert row.result["recorded"] == 1
        texts = [str(m.get("text") or "") for m in stack.session.messages]
        assert any("Голосование не прошло: 1 за, 0 против" in text
                   for text in texts), texts
        assert stack.session.restricted == []
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.CANCELLED
    finally:
        await stack.close()
