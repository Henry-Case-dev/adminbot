"""Owner contract 2026-12-08: two-mode vote notifications.

The tests exercise the real ``ShopVoteStore``/``ShopVoteLifecycle`` graph,
the existing durable notification outbox and the real aiogram transport
(``sendRichMessage`` through the fake session).  They prove:

* exactly two modes and the safe ``pin_only`` default;
* the mode is frozen per vote and a setting change affects only the next vote;
* mention mode is one logical rich message with every trusted current human
  inside a closed native ``<details>`` block, real ``tg://user`` mentions and
  no first-N cap;
* pin-only produces no extra message;
* partial rosters are honest and never gate the vote;
* delivery is at-most-once on ambiguity, retries ``retry_after`` and survives a
  restart without duplicating a mention;
* the bot's own poll/rich/result messages have provenance (bot-output ledger)
  and do not enter the ordinary conversation window that feeds initiative.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services import shop_vote_conditions as conditions
from services import shop_vote_notification as notify
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_vote_policy import VotePlan  # noqa: F401  (documented type)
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
    from services import shop_vote_policy as policy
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


async def _seed(stack, rows) -> None:
    """Seed the canonical identity/membership registry (no second registry)."""
    for user_id, username, first_name, is_bot, status, is_member in rows:
        await stack.db.upsert_tg_identity(
            int(user_id), username=username, first_name=first_name,
            is_bot=bool(is_bot), source="mt_sync", confidence=0.95)
        await stack.db.upsert_tg_membership(
            sim.DEFAULT_CHAT, int(user_id), status=status,
            is_member=int(is_member), source="mt_sync", confidence=0.95)


async def _publish(stack, *, poll: int = 30):
    document = _document(poll=poll)
    order = await sim.purchase(
        stack, ProductKey.PERSONALITY_VOTE, price=0,
        target=sim.personality_target(text="Новая личность"),
        vote_policy=document)
    await sim.publish_via_worker(stack)
    return order, sim.latest_vote(stack, order.order_id)


def _flatten(chunks) -> list[int]:
    return [uid for chunk in chunks for uid in chunk["recipient_ids"]]


# ── pure mode/chunk contracts ──────────────────────────────────────────────
def test_exactly_two_modes_and_safe_default():
    assert notify.PIN_ONLY == "pin_only"
    assert notify.PIN_AND_MENTIONS == "pin_and_mentions"
    assert votes.NOTIFICATION_MODES == ("pin_only", "pin_and_mentions")
    assert votes.notification_mode_from_values(None, None) == (
        "pin_only", "default")
    assert votes.notification_mode_from_values("pin_and_mentions", None) == (
        "pin_and_mentions", "global")
    assert votes.notification_mode_from_values("pin_only",
                                               "pin_and_mentions") == (
        "pin_and_mentions", "chat")
    # An invalid explicit chat value must not override a valid global choice.
    assert votes.notification_mode_from_values(
        "pin_only", "adaptive-severity") == ("pin_only", "global")
    assert votes.normalize_notification_mode("PIN_AND_MENTIONS") == \
        "pin_and_mentions"
    assert votes.normalize_notification_mode("reminder") == "pin_only"


def test_rich_chunks_have_no_recipient_cap_and_valid_limits():
    recipients = [notify.MentionRecipient(
        user_id=i, username=(f"u{i}" if i % 2 else ""),
        display_name=f"Участник {i}") for i in range(1, 2001)]
    chunks = notify.build_rich_chunks(recipients)
    assert len(chunks) >= 3
    assert _flatten(chunks) == list(range(1, 2001))
    assert len(set(_flatten(chunks))) == 2000
    for chunk in chunks:
        html = chunk["html"]
        assert len(html) <= notify.MAX_RICH_CHARS
        assert html.startswith(
            "<details><summary>Оповещение участников</summary>")
        assert "<details open" not in html
        assert html.endswith("</details>")
        # The list is inside the collapsed block; no mention outside it.
        before, after = html.split("</summary>", 1)
        assert "<a " not in before
        assert "<a href=\"tg://user?id=" in after
        # details + paragraph = two blocks, below the documented 500 limit.
        assert notify.MAX_RICH_BLOCKS >= 2


def test_username_and_user_id_mentions_are_real():
    recipients = [
        notify.MentionRecipient(1, "alice", "Alice"),
        notify.MentionRecipient(2, "", "Боб"),
    ]
    html = notify.build_rich_chunks(recipients)[0]["html"]
    assert '<a href="tg://user?id=1">@alice</a>' in html
    assert '<a href="tg://user?id=2">Боб</a>' in html
    assert "https://t.me/" not in html


@pytest.mark.asyncio
async def test_roster_excludes_bots_and_departed_and_reports_partial(tmp_path):
    stack = await sim.build_stack(tmp_path)
    try:
        await _seed(stack, [
            (11, "alice", "Alice", False, "member", 1),
            (12, "", "Боб", False, "member", 1),
            (13, "botx", "Bot", True, "member", 1),
            (14, "gone", "Gone", False, "left", 0),
        ])
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=9, completeness="partial")
        snapshot = await notify.resolve_mention_recipients(
            stack.db, sim.DEFAULT_CHAT)
        ids = [item.user_id for item in snapshot.recipients]
        assert ids == [11, 12]
        assert snapshot.stats["excluded_bots"] == 1
        assert 14 not in ids
        assert snapshot.partial is True
        assert snapshot.stats["included"] == 2
        # Honest partial roster never becomes a vote gate.
        assert "roster_partial" in snapshot.stats["partial_reasons"]
    finally:
        await stack.close()


# ── lifecycle integration ─────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_pin_only_publishes_no_extra_message(tmp_path):
    stack = await sim.build_stack(tmp_path, notification_mode="pin_only")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        assert vote.state == votes.VOTE_OPEN
        assert vote.notification["mode"] == "pin_only"
        assert stack.session.poll_requests[-1]["disable_notification"] is True
        assert stack.session.pin_requests[-1]["disable_notification"] is False
        assert stack.vote_store.notification_rows(vote.vote_id) == []
        await stack.vote_worker.tick()
        assert stack.session.rich_messages == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_mention_mode_publishes_one_closed_rich_message(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [
            (11, "alice", "Alice", False, "member", 1),
            (12, "", "Боб", False, "member", 1),
            (13, "carol", "Carol", False, "administrator", 1),
            (14, "botx", "Bot", True, "member", 1),
            (15, "gone", "Gone", False, "left", 0),
        ])
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=3, completeness="full")
        order, vote = await _publish(stack)
        assert vote.notification["mode"] == "pin_and_mentions"
        assert stack.session.pin_requests[-1]["disable_notification"] is False
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
        sent = stack.session.rich_messages[0]
        html = sent["html"]
        assert sent["disable_notification"] is False
        assert sent["reply_parameters"].message_id == int(vote.message_id)
        assert "<details open" not in html
        assert "Оповещение участников" in html
        for uid in (11, 12, 13):
            assert f'tg://user?id={uid}' in html
        assert "tg://user?id=14" not in html
        assert "tg://user?id=15" not in html
        before, after = html.split("</summary>", 1)
        assert "<a " not in before
        assert html.count("<a href=\"tg://user?id=") == 3
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.notification["rich_sent"] is True
        summary = stack.vote_store.notification_summary(vote.vote_id)
        assert summary["sent"] == 1 and summary["pending"] == 0
        # Included mentions are not a push metric.
        assert "получили" not in html.lower()
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_mode_frozen_per_vote_and_setting_applies_next(tmp_path):
    stack = await sim.build_stack(tmp_path, notification_mode="pin_only")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order_a, vote_a = await _publish(stack)
        assert vote_a.notification["mode"] == "pin_only"
        stack.notify_mode["value"] = "pin_and_mentions"
        order_b, vote_b = await _publish(stack)
        assert vote_a.vote_id != vote_b.vote_id
        assert vote_b.notification["mode"] == "pin_and_mentions"
        # The old vote keeps the frozen pin-only mode; no retroactive mention.
        assert stack.vote_store.get(
            vote_a.vote_id).notification["mode"] == "pin_only"
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
        assert "tg://user?id=11" in stack.session.rich_messages[0]["html"]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_terminal_vote_cancels_unsent_rich_message(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack, poll=5)
        assert stack.vote_store.notification_rows(vote.vote_id)
        stack.advance(6)
        assert await stack.lifecycle.finalize_vote(vote.vote_id) is True
        await stack.vote_worker.tick()
        assert stack.session.rich_messages == []
        summary = stack.vote_store.notification_summary(vote.vote_id)
        assert summary["sent"] == 0
        assert summary["cancelled"] == 1
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state in votes.TERMINAL_VOTE_STATES
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_ambiguous_send_is_not_blindly_repeated(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        original = stack.bot.send_rich_message

        async def _boom(**kwargs):
            raise RuntimeError("network outcome unknown")

        stack.bot.send_rich_message = _boom
        await stack.vote_worker.tick()
        assert stack.session.rich_messages == []
        summary = stack.vote_store.notification_summary(vote.vote_id)
        assert summary["failed"] == 1
        # A failed ambiguous row is never retried automatically.
        stack.bot.send_rich_message = original
        await stack.vote_worker.tick()
        assert stack.session.rich_messages == []
        assert stack.vote_store.notification_summary(
            vote.vote_id)["failed"] == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_flood_retry_after_is_honoured(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        original = stack.bot.send_rich_message

        class _Flood(Exception):
            retry_after = 7

        async def _flood(**kwargs):
            raise _Flood("flood")

        stack.bot.send_rich_message = _flood
        await stack.vote_worker.tick()
        rows = stack.vote_store.notification_rows(vote.vote_id)
        assert rows and rows[0]["state"] == "pending"
        assert int(rows[0]["next_attempt_at"] or 0) >= stack.clock["now"] + 7
        assert stack.session.rich_messages == []
        stack.bot.send_rich_message = original
        stack.advance(8)
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_adaptive_rows_are_not_replayed(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        stack.vote_store.plan_notifications([{
            "vote_id": "legacy-vote", "step": "notify", "chunk_index": 0,
            "chunk_count": 1, "chat_id": sim.DEFAULT_CHAT,
            "delivery_kind": "mention_batch",
            "coverage": {"severity": "moderate", "strategy": "recently_active",
                         "text": "@old legacy"},
        }])
        assert stack.vote_store.notification_rows("legacy-vote")
        await stack.vote_worker.tick()
        rows = stack.vote_store.notification_rows("legacy-vote")
        assert rows[0]["state"] == "cancelled"
        assert rows[0]["last_error"] == "legacy_contract"
        assert stack.session.rich_messages == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_reply_target_and_forum_thread_are_preserved(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        # A forum topic is a durable part of the poll context; the rich reply
        # must use the same thread even when the planner did not receive the
        # original Message object (e.g. recovery after restart).
        stack.vote_store.merge_notification_json(
            vote.vote_id, {"thread_id": 77})
        await stack.vote_worker.tick()
        sent = stack.session.rich_messages[0]
        assert sent["message_thread_id"] == 77
        assert sent["reply_parameters"].message_id == int(vote.message_id)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restart_does_not_duplicate_mentions(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
        restarted = await sim.restart(stack)
        try:
            await restarted.vote_worker.tick()
            assert len(restarted.session.rich_messages) == 1
        finally:
            await restarted.close()
    finally:
        try:
            await stack.close()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_lost_plan_is_recovered_without_old_backlog(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "DELETE FROM shop_vote_notifications WHERE vote_id=?",
            (vote.vote_id,))
        # Simulate a crash before the planner inserted anything: the rows and
        # the plan claim are gone, while the frozen mode survives.
        await conn.execute(
            "UPDATE shop_votes SET notification_json=? WHERE vote_id=?",
            (json.dumps({"mode": "pin_and_mentions", "mode_source": "chat"}),
             vote.vote_id))
        await conn.commit()
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
        assert "tg://user?id=11" in stack.session.rich_messages[0]["html"]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_large_roster_is_chunked_without_repeating_recipients(tmp_path):
    rows = [(1000 + i, f"u{1000 + i}", f"U{1000 + i}", False, "member", 1)
            for i in range(1300)]
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions",
                                  member_count=len(rows))
    try:
        await _seed(stack, rows)
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=len(rows), completeness="full")
        order, vote = await _publish(stack)
        for _ in range(5):
            await stack.vote_worker.tick()
            stack.advance(notify.CHUNK_INTERVAL_SECONDS + 1)
        chunks = stack.session.rich_messages
        assert len(chunks) > 1
        ids: list[int] = []
        for chunk in chunks:
            html = chunk["html"]
            assert len(html) <= notify.MAX_RICH_CHARS
            ids.extend(int(value.split('"')[0])
                       for value in html.split('tg://user?id=')[1:])
        assert sorted(ids) == [uid for uid, *_ in rows]
        assert len(ids) == len(set(ids)) == len(rows)
        assert stack.vote_store.notification_summary(
            vote.vote_id)["sent"] == len(chunks)
    finally:
        await stack.close()


# ── concurrency / plan claim ───────────────────────────────────────────────
@pytest.mark.asyncio
async def test_concurrent_plan_claim_is_exclusive_across_connections(tmp_path):
    """Two stores (two processes) cannot both plan the same vote."""
    stack = await sim.build_stack(tmp_path, notification_mode="pin_only")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        now = stack.clock["now"]
        other = votes.ShopVoteStore(stack.path)
        try:
            first, second = await asyncio.gather(
                asyncio.to_thread(
                    stack.vote_store.claim_notification_plan, vote.vote_id,
                    token="one", now=now, lease_seconds=180,
                    mode=notify.PIN_AND_MENTIONS),
                asyncio.to_thread(
                    other.claim_notification_plan, vote.vote_id,
                    token="two", now=now, lease_seconds=180,
                    mode=notify.PIN_AND_MENTIONS),
            )
            winners = [item for item in (first, second) if item]
            assert len(winners) == 1
            assert winners[0]["attempt"] == 1
            # A fresh lease blocks a competing planner.
            assert other.claim_notification_plan(
                vote.vote_id, token="three", now=now, lease_seconds=180,
                mode=notify.PIN_AND_MENTIONS) is None
            # A stale lease lets recovery claim it again (crash recovery).
            again = other.claim_notification_plan(
                vote.vote_id, token="four", now=now + 181, lease_seconds=180,
                mode=notify.PIN_AND_MENTIONS)
            assert again is not None and again["attempt"] == 2
        finally:
            other.close()
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_concurrent_planners_produce_one_complete_deduplicated_plan(
        tmp_path):
    """Concurrent planners converge on one plan: every human once, none lost."""
    rows = [(1000 + i, f"u{1000 + i}", f"U{1000 + i}", False, "member", 1)
            for i in range(1300)]
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions",
                                  member_count=len(rows))
    try:
        await _seed(stack, rows)
        now = stack.clock["now"]
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=len(rows), completeness="full",
            last_sync_at=now, now=now)
        order, vote = await _publish(stack)
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "DELETE FROM shop_vote_notifications WHERE vote_id=?",
            (vote.vote_id,))
        await conn.execute(
            "UPDATE shop_votes SET notification_json=? WHERE vote_id=?",
            (json.dumps({"mode": "pin_and_mentions", "mode_source": "chat"}),
             vote.vote_id))
        await conn.commit()
        fresh = stack.vote_store.get(vote.vote_id)
        results = await asyncio.gather(*[
            stack.notifier._plan_vote(fresh) for _ in range(8)])
        # Exactly one call acquired the plan claim; the rest are no-ops.
        winners = [item for item in results if "reason" not in item]
        assert len(winners) == 1
        outbox = stack.vote_store.notification_rows(vote.vote_id)
        assert outbox
        assert len({int(row["chunk_count"]) for row in outbox}) == 1
        ids: list[int] = []
        for row in outbox:
            payload = json.loads(row["coverage_json"])
            ids.extend(int(value) for value in payload["recipient_ids"])
        assert sorted(ids) == [uid for uid, *_ in rows]
        assert len(ids) == len(set(ids)) == len(rows)
        stored = stack.vote_store.get(vote.vote_id).notification["rich"]
        assert sorted(stored["recipient_ids"]) == [uid for uid, *_ in rows]
        assert (len(stored["recipient_ids"])
                == len(set(stored["recipient_ids"])) == len(rows))
        # A later sequential attempt cannot add a second plan.
        again = await stack.notifier._plan_vote(fresh)
        assert again["reason"] == "already_planned"
        assert stack.vote_store.notification_rows(vote.vote_id) == outbox
        # The single plan delivers every recipient exactly once.
        for _ in range(6):
            await stack.vote_worker.tick()
            stack.advance(notify.CHUNK_INTERVAL_SECONDS + 1)
        sent_ids: list[int] = []
        for message in stack.session.rich_messages:
            sent_ids.extend(
                int(value.split('"')[0])
                for value in message["html"].split('tg://user?id=')[1:])
        assert sorted(sent_ids) == [uid for uid, *_ in rows]
        assert len(sent_ids) == len(set(sent_ids)) == len(rows)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_crashed_plan_with_rows_is_finished_not_replanned(tmp_path):
    """A crash between chunk insert and finish is repaired from the rows."""
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        now = stack.clock["now"]
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=1, completeness="full",
            last_sync_at=now, now=now)
        order, vote = await _publish(stack)
        conn = getattr(stack.db, "db", stack.db)
        # Simulate a crash after plan_notifications committed but before the
        # claim was marked done: rows stay, the claim lease is stale.
        await conn.execute(
            "UPDATE shop_votes SET notification_json=? WHERE vote_id=?",
            (json.dumps({
                "mode": "pin_and_mentions", "mode_source": "chat",
                "plan_claim": {"state": "claiming", "token": "crashed",
                               "claimed_at": now - 1000, "attempts": 1},
            }), vote.vote_id))
        await conn.commit()
        rows_before = stack.vote_store.notification_rows(vote.vote_id)
        # The roster grows after the snapshot; recovery must finish from the
        # already-inserted rows, not re-read and diverge.
        await _seed(stack, [(12, "bob", "Bob", False, "member", 1)])
        await stack.vote_worker.tick()
        rows_after = stack.vote_store.notification_rows(vote.vote_id)
        assert len(rows_after) == len(rows_before)
        assert ({int(row["chunk_index"]) for row in rows_after}
                == {int(row["chunk_index"]) for row in rows_before})
        summary = stack.vote_store.get(vote.vote_id).notification["rich"]
        assert summary["recipient_ids"] == [11]
        claim = stack.vote_store.get(
            vote.vote_id).notification.get("plan_claim")
        assert claim and claim["state"] == "done"
        assert len(stack.session.rich_messages) == 1
        html = stack.session.rich_messages[0]["html"]
        assert "tg://user?id=11" in html
        assert "tg://user?id=12" not in html
        assert len(stack.vote_store.notification_rows(
            vote.vote_id)) == len(rows_before)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_overtaken_planner_cannot_insert_or_seal(tmp_path):
    """A planner whose lease expired after another claim is fully fenced."""
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "DELETE FROM shop_vote_notifications WHERE vote_id=?",
            (vote.vote_id,))
        await conn.execute(
            "UPDATE shop_votes SET notification_json=? WHERE vote_id=?",
            (json.dumps({"mode": "pin_and_mentions", "mode_source": "chat"}),
             vote.vote_id))
        await conn.commit()
        now = stack.clock["now"]
        first = stack.vote_store.claim_notification_plan(
            vote.vote_id, token="old", now=now, lease_seconds=10,
            mode=notify.PIN_AND_MENTIONS)
        assert first is not None
        second = stack.vote_store.claim_notification_plan(
            vote.vote_id, token="new", now=now + 11, lease_seconds=180,
            mode=notify.PIN_AND_MENTIONS)
        assert second is not None and second["attempt"] == 2
        stale_rows = [{
            "vote_id": vote.vote_id, "step": "notify", "chunk_index": 0,
            "chunk_count": 1, "chat_id": sim.DEFAULT_CHAT,
            "delivery_kind": "mention_batch",
            "coverage": {"contract": "rich_v1", "html": "stale",
                         "recipient_ids": [11]},
        }]
        with pytest.raises(votes.NotificationPlanFenced):
            stack.vote_store.commit_notification_plan(
                vote.vote_id, token="old", now=now + 12, rows=stale_rows,
                patch={"rich": {"recipients": 1}})
        assert stack.vote_store.notification_rows(vote.vote_id) == []
        fresh_rows = [{
            "vote_id": vote.vote_id, "step": "notify", "chunk_index": 0,
            "chunk_count": 1, "chat_id": sim.DEFAULT_CHAT,
            "delivery_kind": "mention_batch",
            "coverage": {"contract": "rich_v1", "html": "fresh",
                         "recipient_ids": [11]},
        }]
        inserted = stack.vote_store.commit_notification_plan(
            vote.vote_id, token="new", now=now + 12, rows=fresh_rows,
            patch={"rich": {"recipients": 1, "recipient_ids": [11],
                            "planned": 1, "chunk_count": 1}})
        assert inserted == 1
        rows = stack.vote_store.notification_rows(vote.vote_id)
        assert len(rows) == 1
        assert "fresh" in rows[0]["coverage_json"]
        assert stack.vote_store.get(
            vote.vote_id).notification["plan_claim"]["state"] == "done"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_incomplete_chunk_batch_is_not_sent_or_marked_complete(tmp_path):
    """A partial batch is discarded and replanned; it is never a silent send."""
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [
            (11, "alice", "Alice", False, "member", 1),
            (12, "bob", "Bob", False, "member", 1),
        ])
        now = stack.clock["now"]
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=2, completeness="full",
            last_sync_at=now, now=now)
        order, vote = await _publish(stack, poll=3600)
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "DELETE FROM shop_vote_notifications WHERE vote_id=?",
            (vote.vote_id,))
        await conn.execute(
            "UPDATE shop_votes SET notification_json=? WHERE vote_id=?",
            (json.dumps({
                "mode": "pin_and_mentions", "mode_source": "chat",
                "plan_claim": {"state": "claiming", "token": "crashed",
                               "claimed_at": now - 1000, "attempts": 1},
            }), vote.vote_id))
        # One of two expected chunks only: an incomplete plan must not be
        # sealed or delivered.
        await conn.execute(
            "INSERT INTO shop_vote_notifications (vote_id, step, chunk_index, "
            "chunk_count, chat_id, delivery_kind, state, attempt, "
            "coverage_json) VALUES (?,?,?,?,?,?, 'pending', 0, ?)",
            (vote.vote_id, "notify", 0, 2, sim.DEFAULT_CHAT, "mention_batch",
             json.dumps({"contract": "rich_v1", "html": "partial",
                         "chunk_index": 0, "chunk_count": 2,
                         "recipient_ids": [11]})))
        await conn.commit()
        await stack.vote_worker.tick()
        # The partial batch is cancelled/discarded, not sent or sealed.
        assert stack.session.rich_messages == []
        assert stack.vote_store.notification_rows(vote.vote_id) == []
        claim = stack.vote_store.get(vote.vote_id).notification["plan_claim"]
        assert claim["state"] == "failed"
        # After the bounded retry a fresh complete plan is made and sent once.
        stack.advance(notify.ROSTER_RETRY_SECONDS + 1)
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
        html = stack.session.rich_messages[0]["html"]
        assert "tg://user?id=11" in html and "tg://user?id=12" in html
        assert stack.vote_store.get(
            vote.vote_id).notification["plan_claim"]["state"] == "done"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_finalization_waits_for_blocked_transport_then_records_sent(
        tmp_path):
    """A started transport is resolved before finalization claims completion."""
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        now = stack.clock["now"]
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=1, completeness="full",
            last_sync_at=now, now=now)
        order, vote = await _publish(stack, poll=5)
        started = asyncio.Event()
        release = asyncio.Event()

        original_send = stack.bot.send_rich_message

        async def _blocked(**kwargs):
            started.set()
            await release.wait()
            return await original_send(**kwargs)

        stack.bot.send_rich_message = _blocked
        stack.notifier._dispatch_settle_seconds = 2
        deliver_task = asyncio.create_task(stack.vote_worker.tick())
        await asyncio.wait_for(started.wait(), timeout=5)
        stack.advance(6)
        final_task = asyncio.create_task(
            stack.lifecycle.finalize_vote(vote.vote_id))
        await asyncio.sleep(0.2)
        assert not deliver_task.done()
        assert not final_task.done(), (
            "finalization completed while the transport call was in flight")
        release.set()
        await asyncio.wait_for(asyncio.gather(deliver_task, final_task),
                               timeout=5)
        assert len(stack.session.rich_messages) == 1
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state in votes.TERMINAL_VOTE_STATES
        assert fresh.notification.get("rich_sent") is True
        rows = stack.vote_store.notification_rows(vote.vote_id)
        assert rows and rows[0]["state"] == "sent"
        # A later tick cannot send a second rich message.
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_finalization_timeout_marks_late_transport_unknown(tmp_path):
    """Bounded timeout completes the vote and never reports the late send."""
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        now = stack.clock["now"]
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=1, completeness="full",
            last_sync_at=now, now=now)
        order, vote = await _publish(stack, poll=5)
        started = asyncio.Event()
        release = asyncio.Event()

        original_send = stack.bot.send_rich_message

        async def _blocked(**kwargs):
            started.set()
            await release.wait()
            return await original_send(**kwargs)

        stack.bot.send_rich_message = _blocked
        stack.notifier._dispatch_settle_seconds = 0.2
        deliver_task = asyncio.create_task(stack.vote_worker.tick())
        await asyncio.wait_for(started.wait(), timeout=5)
        stack.advance(6)
        final_task = asyncio.create_task(
            stack.lifecycle.finalize_vote(vote.vote_id))
        await asyncio.wait_for(final_task, timeout=3)
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state in votes.TERMINAL_VOTE_STATES
        assert not fresh.notification.get("rich_sent")
        assert fresh.notification.get("rich_unknown") is True
        assert fresh.notification.get("rich_dispatch_abandoned") is True
        # Release the already-started call: it must resolve as late/unknown,
        # never as a valid delivered notification.
        release.set()
        await asyncio.wait_for(deliver_task, timeout=5)
        fresh = stack.vote_store.get(vote.vote_id)
        assert not fresh.notification.get("rich_sent")
        assert fresh.notification.get("rich_dispatch_late") is True
        rows = stack.vote_store.notification_rows(vote.vote_id)
        assert rows and rows[0]["state"] == "failed"
        assert rows[0]["last_error"] == "late_after_terminal"
        events = {event["action"]
                  for event in stack.vote_store.events(vote.vote_id)}
        assert "rich_notification_late_unknown" in events
        # No second transport call.
        count = len(stack.session.rich_messages)
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == count
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_busy_dispatch_keeps_remaining_chunk_pending_and_delivers_later(
        tmp_path):
    """A crashed in-flight chunk must not cancel the still-pending chunks."""
    rows = [(1000 + i, f"u{1000 + i}", f"U{1000 + i}", False, "member", 1)
            for i in range(1300)]
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions",
                                  member_count=len(rows))
    try:
        await _seed(stack, rows)
        now = stack.clock["now"]
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=len(rows), completeness="full",
            last_sync_at=now, now=now)
        order, vote = await _publish(stack, poll=3600)
        planned = stack.vote_store.notification_rows(vote.vote_id)
        assert len(planned) > 1, "test needs more than one technical chunk"
        # Simulate a process crash after chunk0 was claimed and its dispatch
        # began, before the transport outcome was recorded.
        crashed = stack.vote_store.claim_notification(
            int(now), delivery_kind="mention_batch",
            coverage_marker="rich_v1")
        assert crashed and int(crashed["chunk_index"]) == 0
        began = stack.vote_store.begin_notification_dispatch(
            vote.vote_id, token="crashed", now=int(now),
            lease_seconds=notify.DISPATCH_LEASE_SECONDS)
        assert began
        # First tick: the next chunk sees a valid in-flight lease. It must be
        # released to pending, never cancelled.
        await stack.vote_worker.tick()
        assert stack.session.rich_messages == []
        after_first = stack.vote_store.notification_rows(vote.vote_id)
        pending = [row for row in after_first
                   if int(row["chunk_index"]) == 1]
        assert pending and pending[0]["state"] == "pending"
        assert int(pending[0]["next_attempt_at"] or 0) >= (
            int(now) + notify.DISPATCH_LEASE_SECONDS)
        assert not any(row["state"] == "cancelled" for row in after_first)
        # After the lease, exactly the remaining chunk is delivered once.
        stack.advance(notify.DISPATCH_LEASE_SECONDS + 1)
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
        delivered_ids = [
            int(value.split('"')[0])
            for value in stack.session.rich_messages[0]["html"].split(
                'tg://user?id=')[1:]]
        assert len(delivered_ids) == len(set(delivered_ids))
        # The crashed chunk is resolved by the existing stale path as unknown,
        # never retried or duplicated.
        stack.advance(notify.CLAIM_STALE_SECONDS + 1)
        await stack.vote_worker.tick()
        final_rows = stack.vote_store.notification_rows(vote.vote_id)
        crashed_rows = [row for row in final_rows
                        if int(row["chunk_index"]) == 0]
        assert crashed_rows and crashed_rows[0]["state"] == "failed"
        assert crashed_rows[0]["last_error"] == "delivery_unknown"
        assert len(stack.session.rich_messages) == 1
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_OPEN
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_not_open_dispatch_refusal_still_cancels_chunk(tmp_path):
    """A terminal transition between the read and begin still cancels the row."""
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        now = stack.clock["now"]
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=1, completeness="full",
            last_sync_at=now, now=now)
        order, vote = await _publish(stack)
        row = stack.vote_store.notification_rows(vote.vote_id)[0]
        payload = json.loads(row["coverage_json"])
        original_begin = stack.vote_store.begin_notification_dispatch

        def _begin_then_closed(vote_id, *, token, now, lease_seconds):
            # Deterministic race: the vote transitions after _deliver's initial
            # read but before the dispatch CAS.
            stack.vote_store.transition(
                vote_id, expected=(votes.VOTE_OPEN,),
                state=votes.VOTE_FINALIZING)
            return original_begin(vote_id, token=token, now=now,
                                  lease_seconds=lease_seconds)

        stack.vote_store.begin_notification_dispatch = _begin_then_closed
        outcome = await stack.notifier._deliver(row, payload, int(now))
        assert outcome == "cancelled"
        fresh = stack.vote_store.notification_rows(vote.vote_id)[0]
        assert fresh["state"] == "cancelled"
        assert fresh["last_error"] == "not_open"
        assert stack.session.rich_messages == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_roster_read_failure_releases_plan_for_retry(tmp_path):
    """A transient registry failure never seals an empty, permanent plan."""
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack, poll=3600)
        conn = getattr(stack.db, "db", stack.db)
        await conn.execute(
            "DELETE FROM shop_vote_notifications WHERE vote_id=?",
            (vote.vote_id,))
        await conn.execute(
            "UPDATE shop_votes SET notification_json=? WHERE vote_id=?",
            (json.dumps({"mode": "pin_and_mentions", "mode_source": "chat"}),
             vote.vote_id))
        await conn.commit()
        fresh = stack.vote_store.get(vote.vote_id)
        original = stack.db.list_tg_identity_members

        async def _boom(chat_id, limit=None):
            raise RuntimeError("registry temporarily down")

        stack.db.list_tg_identity_members = _boom
        try:
            failed = await stack.notifier._plan_vote(fresh)
        finally:
            stack.db.list_tg_identity_members = original
        assert failed["reason"] == "roster_unavailable"
        plan = stack.vote_store.get(vote.vote_id).notification.get("plan_claim")
        assert plan and plan["state"] == "failed"
        # Before the retry window a second attempt is refused; after it the
        # plan is retried and delivered instead of being lost.
        assert (await stack.notifier._plan_vote(fresh))["reason"] == \
            "already_planned"
        stack.advance(notify.ROSTER_RETRY_SECONDS + 1)
        retried = await stack.notifier._plan_vote(
            stack.vote_store.get(vote.vote_id))
        assert retried["planned"] == 1
        await stack.vote_worker.tick()
        assert len(stack.session.rich_messages) == 1
        assert "tg://user?id=11" in stack.session.rich_messages[0]["html"]
    finally:
        await stack.close()


# ── freshness / provenance ────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_stale_full_sync_is_partial_and_fresh_full_is_complete(tmp_path):
    stack = await sim.build_stack(tmp_path)
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        now = stack.clock["now"]
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=1, completeness="full",
            last_sync_at=now - notify.ROSTER_STALE_SECONDS - 1, now=now)
        stale = await notify.resolve_mention_recipients(
            stack.db, sim.DEFAULT_CHAT, now=now)
        assert [item.user_id for item in stale.recipients] == [11]
        assert stale.partial is True
        assert stale.stats["roster_stale"] is True
        assert "roster_stale" in stale.stats["partial_reasons"]
        # A fresh full sync keeps the same rows but is complete evidence.
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, last_sync_at=now, now=now)
        fresh = await notify.resolve_mention_recipients(
            stack.db, sim.DEFAULT_CHAT, now=now)
        assert fresh.partial is False
        assert fresh.stats["roster_stale"] is False
        assert fresh.stats["partial_reasons"] == []
        # No sync metadata at all is uncertain, never silently complete.
        await stack.db.db.execute(
            "DELETE FROM tg_chat_sync_state WHERE chat_id=?",
            (sim.DEFAULT_CHAT,))
        await stack.db.db.commit()
        unknown = await notify.resolve_mention_recipients(
            stack.db, sim.DEFAULT_CHAT, now=now)
        assert unknown.partial is True
        assert "roster_unknown" in unknown.stats["partial_reasons"]
    finally:
        await stack.close()


# ── close/send fencing ────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_claimed_chunk_is_cancelled_when_finalization_began(tmp_path):
    """A claimed (in-flight) chunk must not send after finalization began."""
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        now = stack.clock["now"]
        row = stack.vote_store.claim_notification(
            now, delivery_kind=notify.DELIVERY_RICH,
            coverage_marker=notify.RICH_CONTRACT)
        assert row is not None and row["state"] == "sending"
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_FINALIZING)
        outcome = await stack.notifier._deliver(
            row, json.loads(row["coverage_json"]), now)
        assert outcome == "cancelled"
        assert stack.session.rich_messages == []
        summary = stack.vote_store.notification_summary(vote.vote_id)
        assert summary["sent"] == 0
        assert summary["cancelled"] == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_finalizing_vote_cancels_pending_plan_before_delivery(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        assert stack.vote_store.notification_rows(vote.vote_id)
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_FINALIZING)
        await stack.vote_worker.tick()
        assert stack.session.rich_messages == []
        summary = stack.vote_store.notification_summary(vote.vote_id)
        assert summary["sent"] == 0
        assert summary["cancelled"] == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_rich_delivery_failure_does_not_gate_vote_finalization(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, notification_mode="pin_and_mentions",
        members={11: "member", 12: "member"})
    try:
        await _seed(stack, [
            (11, "alice", "Alice", False, "member", 1),
            (12, "", "Боб", False, "member", 1),
        ])
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=2, completeness="full",
            last_sync_at=stack.clock["now"], now=stack.clock["now"])
        order, vote = await _publish(stack, poll=5)

        async def _boom(**kwargs):
            raise RuntimeError("rich transport down")

        stack.bot.send_rich_message = _boom
        await stack.vote_worker.tick()
        assert stack.session.rich_messages == []
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_OPEN
        assert stack.vote_store.notification_summary(
            vote.vote_id)["failed"] == 1
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(6)
        assert await stack.lifecycle.finalize_vote(vote.vote_id) is True
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state in (votes.VOTE_APPROVED, votes.VOTE_EXECUTING,
                               votes.VOTE_EXECUTED)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_partial_roster_does_not_gate_finalization(tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions",
                                  members={11: "member", 12: "member"})
    try:
        await _seed(stack, [
            (11, "alice", "Alice", False, "member", 1),
            (12, "", "Боб", False, "member", 1),
        ])
        await stack.db.upsert_tg_chat_sync_state(
            sim.DEFAULT_CHAT, telegram_count=50, completeness="partial")
        order, vote = await _publish(stack, poll=5)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(6)
        # No rich message was delivered, yet the vote result is independent.
        assert await stack.lifecycle.finalize_vote(vote.vote_id) is True
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state in (votes.VOTE_APPROVED, votes.VOTE_EXECUTING,
                               votes.VOTE_EXECUTED)
        assert stack.vote_store.notification_summary(
            vote.vote_id)["sent"] == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_bot_outputs_have_provenance_and_do_not_feed_conversation(
        tmp_path):
    stack = await sim.build_stack(tmp_path,
                                  notification_mode="pin_and_mentions")
    try:
        await _seed(stack, [(11, "alice", "Alice", False, "member", 1)])
        order, vote = await _publish(stack)
        await stack.vote_worker.tick()
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT output_kind, source_feature, correlation_id "
            "FROM mca_bot_outputs WHERE chat_id=? ORDER BY output_id",
            (sim.DEFAULT_CHAT,))
        outputs = [dict(row) for row in await cursor.fetchall()]
        kinds = {row["output_kind"] for row in outputs}
        features = {row["source_feature"] for row in outputs}
        assert "rich_message" in kinds
        assert "shop_vote_notification" in features
        assert "shop_vote_poll" in features
        # The bot's own notification text is provenance, not an ordinary
        # participant message in the initiative window.
        cursor = await conn.execute(
            "SELECT COUNT(*) AS n FROM smart_messages "
            "WHERE chat_id=? AND text LIKE '%Оповещение участников%'",
            (sim.DEFAULT_CHAT,))
        assert int((await cursor.fetchone())["n"]) == 0
        # A real human message still enters the conversation history.
        await stack.db.save_smart_message(
            7001, sim.DEFAULT_CHAT, "привет, обсудим?", None,
            stack.clock["now"], "text", "Alice", message_id=9001)
        cursor = await conn.execute(
            "SELECT COUNT(*) AS n FROM smart_messages WHERE chat_id=?",
            (sim.DEFAULT_CHAT,))
        assert int((await cursor.fetchone())["n"]) == 1
    finally:
        await stack.close()


# ── wording ────────────────────────────────────────────────────────────────
def test_admin_notification_diagnostics_never_claim_push():
    from types import SimpleNamespace
    from web.api.shop import _vote_notification_snapshot

    class _Store:
        def notification_summary(self, vote_id, step):
            return {"rows": 2, "sent": 1, "pending": 1, "sending": 0,
                    "failed": 0, "cancelled": 0}

        def notification_rows(self, vote_id, step=None):
            return [{"state": "sent", "last_error": ""},
                    {"state": "pending", "last_error": "flood:7"}]

    vote = SimpleNamespace(
        vote_id="v1", pinned_message_id=700,
        notification={"mode": "pin_and_mentions",
                      "mode_source": "chat", "rich_sent": True,
                      "rich": {"recipients": 12,
                               "recipient_ids": list(range(1, 13)),
                               "roster_partial": True,
                               "chunk_count": 2,
                               "roster": {"completeness": "partial"}}})
    snap = _vote_notification_snapshot(_Store(), vote)
    assert snap["mode"] == "pin_and_mentions"
    assert snap["pin_confirmed"] is True
    assert snap["rich_sent"] is True
    assert snap["recipients_included"] == 12
    assert len(snap["recipient_ids"]) == 12
    assert snap["roster_partial"] is True
    assert snap["pending"] == 1
    assert snap["last_error"] == "flood:7"
    assert "push" not in json.dumps(snap, ensure_ascii=False).lower()
    assert "получили" not in json.dumps(snap, ensure_ascii=False).lower()


def test_question_names_concrete_action_and_reason_is_an_allegation():
    from services import shop_moderation_intent as moderation
    intent = moderation.IntentDraft(
        capability=moderation.CAP_MUTE, target_user_id=5005,
        target_username="target", duration_seconds=3600,
        reason="спамил рекламой")
    question = moderation.build_question(intent)
    assert "Замутить" in question
    assert "Ограничить" not in question
    terms = moderation.build_terms_text(
        intent, quorum=0, poll_seconds=600, price_text="Бесплатно",
        cleanup_guaranteed=True)
    assert "Заявленная инициатором причина: спамил рекламой" in terms
    assert "Причина по правилам чата" not in terms
