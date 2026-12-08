"""Owner decision 2026-12-09: the native pin is the only vote notification.

The mass-mention mechanism (Rich Messages, expandable blockquotes, recipient
lists, its mode setting and its outbox) is removed.  These tests pin the
remaining observable contract on the real lifecycle/store/Telegram fake:

* the poll is published silently and pinned exactly once with
  ``disable_notification=False``;
* no additional message (Rich, blockquote or mention list) is produced;
* a restart/recovery tick never re-pins an already pinned poll;
* finishing or cancelling a vote unpins exactly its own poll and leaves other
  pins (including parallel active votes) untouched;
* the retired module, setting and HTTP route are gone rather than hidden.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from services import shop_vote_conditions as conditions
from services import shop_vote_policy as policy
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from tests.support import vote_simulation as sim


def _profile(eligible: int = 3) -> dict:
    return {
        "eligible_voters": eligible,
        "eligible_source": "chat_member_count",
        "confirmed_people": eligible,
        "known_bots": 0,
        "unaccounted_people": 0,
        "voter_upper_bound": eligible,
        "identity_coverage": 1.0,
        "roster_quality": "full",
        "participant_count": eligible + 1,
        "restricted_members": 0,
        "active_1h": eligible, "active_24h": eligible,
        "active_7d": eligible, "active_30d": eligible,
        "regular_participants": eligible,
        "hourly_activity": [0] * 24,
        "weekday_activity": [0] * 7,
        "votes_observed": 0,
        "typical_turnout": 0.0,
        "typical_first_vote_seconds": 0.0,
        "last_vote_at": 0,
        "active_votes": [],
        "data_quality": "full",
        "confidence": 0.9,
        "unknown_reasons": [],
        "sources": ["chat_member_count"],
        "computed_at": 1,
        "window_days": 30,
    }


def _document(*, poll: int = 30, eligible: int = 3) -> dict:
    plan = policy.class_defaults(policy.CLASS_MODERATE,
                                 eligible_voters=eligible, urgency="normal")
    from dataclasses import replace
    plan = replace(plan, poll_duration_seconds=int(poll),
                   minimum_open_seconds=0, proposal_validity_seconds=0,
                   quorum=0)
    return conditions.build_policy_document(
        plan=plan, class_key=policy.CLASS_MODERATE,
        intent={"capability": "personality_change", "target_user_id": None,
                "target_scope": "chat"},
        profile=_profile(eligible), initiator_user_id=sim.DEFAULT_BUYER,
        revision=1, decision_mode=policy.DECISION_POLL)


async def _seed(stack) -> None:
    for user_id, username, first_name in (
            (11, "alice", "Alice"), (12, "", "Боб"), (13, "carol", "Carol")):
        await stack.db.upsert_tg_identity(
            int(user_id), username=username, first_name=first_name,
            is_bot=False, source="mt_sync", confidence=0.95)
        await stack.db.upsert_tg_membership(
            sim.DEFAULT_CHAT, int(user_id), status="member",
            is_member=1, source="mt_sync", confidence=0.95)


async def _publish(stack, *, poll: int = 30):
    document = _document(poll=poll)
    order = await sim.purchase(
        stack, ProductKey.PERSONALITY_VOTE, price=0,
        target=sim.personality_target(text="Новая личность"),
        vote_policy=document)
    await sim.publish_via_worker(stack)
    return order, sim.latest_vote(stack, order.order_id)


@pytest.mark.asyncio
async def test_publish_is_a_loud_pin_and_no_mass_mention(tmp_path):
    stack = await sim.build_stack(tmp_path)
    try:
        await _seed(stack)
        order, vote = await _publish(stack)
        assert vote.state == votes.VOTE_OPEN
        # The poll itself is silent; the native pin is the single loud event.
        assert len(stack.session.poll_requests) == 1
        assert stack.session.poll_requests[0]["disable_notification"] is True
        assert len(stack.session.pin_requests) == 1
        pin = stack.session.pin_requests[0]
        assert pin["disable_notification"] is False
        assert pin["message_id"] == int(vote.message_id)
        # No mass mention: no Rich message and no extra notification text.
        assert stack.session.rich_messages == []
        for message in stack.session.messages:
            text = str(message.get("text") or "")
            assert "Оповещение участников" not in text
            assert "tg://user" not in text
            assert "<blockquote" not in text
            assert "@alice" not in text and "@carol" not in text
        # The retired mode/outbox is not frozen into a new vote.  The legacy
        # notification columns stay in the schema for old databases, but the
        # native-pin runtime neither writes nor reads them: a new row keeps
        # only their database defaults.
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT notification_json, notified_at, reminded_at FROM "
            "shop_votes WHERE vote_id=?", (vote.vote_id,))
        assert tuple(await cursor.fetchone()) == ("{}", None, None)
        assert "notification_mode" not in vote.intent
        assert "notification_mode_source" not in vote.intent
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restart_and_recovery_do_not_repin(tmp_path):
    stack = await sim.build_stack(tmp_path)
    try:
        await _seed(stack)
        order, vote = await _publish(stack)
        pins_before = len(stack.session.pin_requests)
        assert pins_before == 1
        restarted = await sim.restart(stack)
        try:
            await restarted.vote_worker.tick()
            await restarted.vote_worker.tick()
            assert len(restarted.session.pin_requests) == pins_before
            assert len(restarted.session.poll_requests) == 1
            # A restart followed by real execution must not re-pin either.
            await restarted.cast(vote.vote_id, 11, votes.OPTION_YES)
            restarted.advance(31)
            assert await restarted.lifecycle.finalize_vote(vote.vote_id) is True
            assert len(restarted.session.pin_requests) == pins_before
            assert restarted.vote_store.get(vote.vote_id) is not None
        finally:
            await restarted.close()
    finally:
        try:
            await stack.close()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_finalize_unpins_only_its_own_poll(tmp_path):
    stack = await sim.build_stack(tmp_path)
    try:
        await _seed(stack)
        order, vote = await _publish(stack, poll=5)
        # Another message is pinned in the same chat (admin/other feature).
        stack.session.pinned.append((sim.DEFAULT_CHAT, 4242))
        stack.advance(6)
        assert await stack.lifecycle.finalize_vote(vote.vote_id) is True
        assert stack.session.unpins == [{
            "chat_id": sim.DEFAULT_CHAT, "message_id": int(vote.message_id)}]
        # The unrelated pin is untouched.
        assert (sim.DEFAULT_CHAT, 4242) in stack.session.pinned
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state in (votes.VOTE_APPROVED, votes.VOTE_EXECUTING,
                               votes.VOTE_EXECUTED, votes.VOTE_REJECTED)
        events = {event["action"]
                  for event in stack.vote_store.events(vote.vote_id)}
        assert "poll_unpinned" in events
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_cancel_unpins_only_its_own_poll(tmp_path):
    stack = await sim.build_stack(tmp_path)
    try:
        await _seed(stack)
        order, vote = await _publish(stack, poll=600)
        stack.session.pinned.append((sim.DEFAULT_CHAT, 7777))
        result = await stack.lifecycle.cancel(
            vote.vote_id, actor_user_id=sim.DEFAULT_BUYER)
        assert result.ok is True
        assert stack.session.unpins == [{
            "chat_id": sim.DEFAULT_CHAT, "message_id": int(vote.message_id)}]
        assert (sim.DEFAULT_CHAT, 7777) in stack.session.pinned
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_CANCELLED
        assert "poll_unpinned" in {
            event["action"] for event in stack.vote_store.events(vote.vote_id)}
    finally:
        await stack.close()


def test_retired_notification_surface_is_actually_gone():
    assert importlib.util.find_spec("services.shop_vote_notification") is None
    from services import param_catalog
    from services import shop_config_migrations
    keys = {spec.pg_key for spec in param_catalog.REGISTRY.values()}
    assert "shop.votes.notification_mode" not in keys
    assert "shop.votes.notify.allow_mass_mentions" not in keys
    # The dead adaptive notification-settings layer and its hot key are gone;
    # only the native pin remains.  Legacy vote_plan/v1 fields and frozen
    # document readers stay for old rows.
    assert not hasattr(policy, "NotificationSettings")
    assert not hasattr(policy, "_notification_settings")
    assert not hasattr(policy, "_notification_issues")
    assert not hasattr(policy, "_default_notification_strategy")
    assert "shop.votes.notify.allow_mass_mentions" not in \
        shop_config_migrations._PRICE_KEYS
    # Even the severe class default keeps the fixed native-pin contract: no
    # adaptive mass-mention/known-members fallback is computed any more.
    severe_default = policy.class_defaults(
        policy.CLASS_SEVERE, eligible_voters=50)
    assert severe_default is not None
    assert severe_default.notification_strategy == policy.NOTIFY_NONE
    from web.api import shop as shop_api
    assert not hasattr(shop_api, "shop_admin_save_vote_notification_mode")
    assert not hasattr(shop_api, "_notification_mode_payload")
    contract = json.loads(Path(
        "tests/fixtures/shop_routes_contract.json").read_text(
        encoding="utf-8"))
    paths = {entry["path"] for entry in contract["routes"]}
    assert "/api/shop/admin/vote-notification-mode" not in paths
