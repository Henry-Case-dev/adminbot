"""SQLITE-LOCK-CONTENTION-01 — populated-simulator concurrent SQLite load.

Runs real product code on one SQLite file under a populated virtual Telegram
chat: native shop votes/ballots through the real Dispatcher, shop orders and
executor, panel drafts, vote sessions, smart-cache markers, meme quota ledger,
publication/slot claims, memory message ingestion, community build and a
durable directive. All writers must serialize through the shared in-process
gate without SQLite lock errors or event-loop stalls.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone

import pytest

from services import action_grants as grants
from services import managed_directives as md
from services import memory_communities as communities
from services import message_identity
from services import shop_vote_conditions as conditions
from services import shop_votes as votes
from services.publication_coordination import (
    KIND_TEXT_INITIATIVE,
    PublicationCoordinator,
    SqliteClaimStore,
)
from services.database import (
    database_lock_exhausted_total,
    database_lock_retry_total,
)
from services.meme_initiative import SqliteQuotaLedger
from services.shop_catalog import ProductKey
from services.shop_orders import OrderStatus
from services.shop_panel_store import SQLitePanelDraftStore
from services.slot_claims import SqliteSlotClaimStore
from services.smart_cache import SmartCache
from tests.support.virtual_telegram_sim import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    DEFAULT_TARGET,
    VirtualParticipant,
    build_stack,
    latest_vote,
    moderation_target,
    publish_via_worker,
    purchase,
)

POLL_SECONDS = 600
SECOND_TARGET = 5006
SECOND_BUYER = 7002


def _set_policy(monkeypatch):
    policy = votes.VotePolicy(poll_seconds=POLL_SECONDS, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)


def _policy(*, target_user_id: int) -> dict:
    return conditions.build_deterministic_document(
        capability="mute",
        duration_seconds=POLL_SECONDS,
        cadence=1,
        target_scope="member",
        target_user_id=int(target_user_id),
        target_username=f"u{int(target_user_id)}",
        target_label=f"U{int(target_user_id)}",
        initiator_user_id=DEFAULT_BUYER,
        revision=1,
        decision_mode="poll",
        poll_duration_seconds=POLL_SECONDS)


def _people() -> list[VirtualParticipant]:
    return [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(SECOND_BUYER, "member", first_name="Второй",
                           username=None),
        VirtualParticipant(DEFAULT_TARGET, "member", first_name="Цель",
                           username=None),
        VirtualParticipant(SECOND_TARGET, "member", first_name="Цель-2",
                           username="u5006"),
    ] + [
        VirtualParticipant(11 + index, "member",
                           first_name=f"Участник{index}",
                           username=f"u{11 + index}")
        for index in range(8)
    ]


async def _open_free_vote(stack, *, target: int, buyer: int):
    order = await purchase(
        stack, ProductKey.MODERATION, price=0, buyer=buyer,
        duration_seconds=POLL_SECONDS,
        target=moderation_target(target_user_id=target,
                                 duration_seconds=POLL_SECONDS,
                                 capability="mute"),
        vote_policy=_policy(target_user_id=target))
    await publish_via_worker(stack)
    return order, latest_vote(stack, order.order_id)


async def _issue_directive(stack, *, now: int, owner: int, label: str):
    result = await grants.issue_grant(
        stack.db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=DEFAULT_CHAT,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id=f"stress-directive-{label}",
        ttl_seconds=3600, now=now)
    assert result.issued and result.grant is not None
    created = await md.create_directive(
        stack.db, owner_user_id=owner, chat_id=DEFAULT_CHAT,
        steps=[{"action": "noop"}],
        trigger={"kind": "at", "at": int(now) - 10},
        grant_id=result.grant.grant_id,
        grant_generation=result.grant.generation,
        admin_verified=False, source_text=f"stress {label}", now=now)
    assert created.ok and created.created
    return created.directive


async def _seed_memory_graph(db, chat_id: int) -> list[int]:
    node_ids: list[int] = []
    for index in range(16):
        node_id = await db.upsert_node(
            chat_id, f"stress entity {index}", "user")
        node_ids.append(int(node_id))
    for left in node_ids:
        for right in node_ids:
            if left != right:
                await db.upsert_edge(left, right, "knows")
    return node_ids


class _RecorderExecutor:
    def __init__(self):
        self.calls: list[tuple[int, int]] = []

    async def __call__(self, step, ctx):
        self.calls.append((int(ctx.step_index), int(ctx.chat_id)))
        return {"ok": True}


@pytest.mark.asyncio
async def test_populated_simulator_shared_sqlite_load(tmp_path, monkeypatch,
                                                       caplog):
    _set_policy(monkeypatch)
    people = _people()
    stack = await build_stack(
        tmp_path, price=0, member_count=len(people), participants=people,
        seed=11, strict=True)
    panel_store = None
    cache = None
    try:
        first_order, first_vote = await _open_free_vote(
            stack, target=DEFAULT_TARGET, buyer=DEFAULT_BUYER)
        second_order, second_vote = await _open_free_vote(
            stack, target=SECOND_TARGET, buyer=SECOND_BUYER)
        assert first_vote.state == votes.VOTE_OPEN
        assert second_vote.state == votes.VOTE_OPEN

        path = stack.path
        panel_store = await asyncio.to_thread(SQLitePanelDraftStore, path)
        cache = SmartCache(path)
        ledger = SqliteQuotaLedger(path)
        await asyncio.to_thread(ledger.apply_schema)
        claim_store = SqliteClaimStore(path)
        await asyncio.to_thread(claim_store.apply_schema)
        slot_store = SqliteSlotClaimStore(path)
        await asyncio.to_thread(slot_store.apply_schema)
        await _seed_memory_graph(stack.db, DEFAULT_CHAT)

        now_ts = int(stack.clock["now"])
        # Directives share the same DB writer with the rest of the workload.
        directives = [
            await _issue_directive(stack, now=now_ts, owner=501, label="a"),
            await _issue_directive(stack, now=now_ts, owner=502, label="b"),
        ]
        executor = _RecorderExecutor()
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="stress-runner")

        before_retry = database_lock_retry_total()
        before_exhausted = database_lock_exhausted_total()
        before_cache = time.monotonic()
        durations: dict[str, float] = {}
        stop_monitor = asyncio.Event()
        lag_stats = {"ticks": 0, "max_lag": 0.0}

        async def monitor():
            last = time.perf_counter()
            while not stop_monitor.is_set():
                await asyncio.sleep(0.01)
                current = time.perf_counter()
                lag = max(0.0, current - last - 0.01)
                lag_stats["max_lag"] = max(lag_stats["max_lag"], lag)
                lag_stats["ticks"] += 1
                last = current

        async def timed(name, coro):
            started = time.perf_counter()
            result = await coro
            durations[name] = max(durations.get(name, 0.0),
                                  time.perf_counter() - started)
            return result

        async def cast_ballots():
            voters = [11, 12, 13, 14, 15, 16]
            await asyncio.gather(
                stack.cast(first_vote.vote_id, voters[0], votes.OPTION_YES),
                stack.cast(second_vote.vote_id, voters[0], votes.OPTION_YES),
                stack.cast(first_vote.vote_id, voters[1], votes.OPTION_YES),
                stack.cast(second_vote.vote_id, voters[1], votes.OPTION_YES),
                stack.cast(first_vote.vote_id, voters[2], votes.OPTION_YES),
                stack.cast(second_vote.vote_id, voters[2], votes.OPTION_YES),
            )

        async def memory_ingest():
            for task_index in range(8):
                for offset in range(5):
                    tg_message_id = 900000 + task_index * 100 + offset
                    await message_identity.save_live_message(
                        stack.db, chat_id=DEFAULT_CHAT,
                        user_id=11 + task_index,
                        text=f"stress memory {task_index}:{offset}",
                        tg_message_id=tg_message_id, timestamp=now_ts)

        async def panel_writes():
            for index in range(16):
                session = await panel_store.run_async(
                    "create", chat_id=DEFAULT_CHAT, user_id=3000 + index,
                    product_key=ProductKey.MODERATION,
                    duration_seconds=POLL_SECONDS,
                    stage="awaiting_description")
                session.description = f"stress panel {index}"
                saved = await panel_store.run_async("save", session)
                assert saved is not None

        async def vote_session_writes():
            for index in range(16):
                session = votes.CheckoutSession(
                    session_id=f"stress-vote-session-{index}",
                    user_id=4000 + index, chat_id=DEFAULT_CHAT,
                    product_key="moderation",
                    state=votes.SESSION_COLLECTING,
                    proposal_text=f"stress {index}",
                    expires_at=now_ts + 3600,
                    created_at=now_ts, updated_at=now_ts)
                assert await stack.vote_store.run_async(
                    "create_session", session) is True

        async def shop_order_writes():
            for index in range(16):
                draft = await asyncio.to_thread(
                    stack.orders.create_draft,
                    buyer_user_id=5000 + index,
                    product_key=ProductKey.PERSONALITY,
                    chat_id=DEFAULT_CHAT,
                    order_id=f"stress-order-{index}",
                    now=stack.now)
                cancelled = await asyncio.to_thread(
                    stack.orders.cancel,
                    draft.order_id, expected_version=draft.version,
                    idempotency_key=f"stress-cancel-{index}",
                    reason="stress_cancel", now=stack.now)
                assert cancelled.status is OrderStatus.CANCELLED

        async def cache_writes():
            for index in range(16):
                key = f"stress-cache-{index}"
                await cache.set_update_marker(
                    key, json.dumps({"n": index}), ttl_seconds=3600)
                stored = await cache.get_update_marker(
                    key, ttl_seconds=3600)
                assert json.loads(stored) == {"n": index}

        async def meme_ledger_writes():
            for index in range(16):
                result = await asyncio.to_thread(
                    ledger.reserve, chat_id=-100900000 - index,
                    day_bucket="stress-day", job_id=f"stress-job-{index}",
                    limit=1000, tz_name="UTC", tz_source="default",
                    now_ts=now_ts)
                assert result.ok, result.reason
                await asyncio.to_thread(
                    ledger.mark, f"stress-job-{index}", "provider_called", "")

        async def publication_claim_writes():
            coordinator = PublicationCoordinator(
                stack.db, store=claim_store)
            for index in range(16):
                chat_id = -100800000 - index
                decision = await coordinator.acquire(
                    chat_id, KIND_TEXT_INITIATIVE, now=now_ts,
                    interval_seconds=0)
                assert decision.granted
                sending = await coordinator.begin_sending(
                    chat_id, decision.claim_id, now=now_ts)
                assert sending.granted
                assert await coordinator.release(
                    chat_id, decision.claim_id, published=True,
                    holder_kind=KIND_TEXT_INITIATIVE, holder_ref="stress",
                    now=now_ts) is True

        async def slot_claim_writes():
            results = await asyncio.gather(*(
                asyncio.to_thread(
                    slot_store.try_claim, kind="summary",
                    chat_id=-100700000 - index,
                    local_date="2026-12-15", local_slot="06:00",
                    slot_utc_instant=now_ts + index,
                    config_version="stress", claimed_at=now_ts)
                for index in range(16)))
            assert all(results)
            # Same slot raced concurrently: exactly one claimant wins.
            raced = await asyncio.gather(*(
                asyncio.to_thread(
                    slot_store.try_claim, kind="summary",
                    chat_id=-100699999, local_date="2026-12-15",
                    local_slot="12:00", slot_utc_instant=now_ts,
                    config_version="stress", claimed_at=now_ts)
                for _ in range(6)))
            assert sum(1 for granted in raced if granted) == 1

        async def memory_community_build():
            result = await communities.build_chat_communities(
                stack.db, DEFAULT_CHAT, now=now_ts,
                raise_on_error=True)
            assert result.status == communities.STATUS_ACTIVE
            assert result.communities

        async def directives_run():
            result = await runner.run_due(now=now_ts, limit=10)
            assert result is not None

        async def lifecycle_background():
            for _ in range(4):
                await stack.lifecycle.recover_stale(limit=5)
                await stack.lifecycle.publish_pending_results(limit=5)

        monitor_task = asyncio.create_task(monitor())
        try:
            await asyncio.wait_for(asyncio.gather(
                timed("ballots", cast_ballots()),
                timed("memory", memory_ingest()),
                timed("panel", panel_writes()),
                timed("vote_sessions", vote_session_writes()),
                timed("shop_orders", shop_order_writes()),
                timed("smart_cache", cache_writes()),
                timed("meme_ledger", meme_ledger_writes()),
                timed("publication_claims", publication_claim_writes()),
                timed("slot_claims", slot_claim_writes()),
                timed("memory_communities", memory_community_build()),
                timed("directives", directives_run()),
                timed("lifecycle_background", lifecycle_background()),
            ), timeout=45.0)
        finally:
            stop_monitor.set()
            await monitor_task
        elapsed = time.monotonic() - before_cache

        # No lock-error retries/exhaustion were needed: the shared gate kept
        # all in-process writers serialized and off the event loop.
        assert database_lock_retry_total() == before_retry
        assert database_lock_exhausted_total() == before_exhausted
        lock_text = caplog.text.lower()
        for marker in ("database_lock_exhausted", "begin immediate failed",
                       "attempt spooled", "lock exhausted"):
            assert marker not in lock_text, marker
        assert lag_stats["ticks"] >= 3
        assert lag_stats["max_lag"] < 2.0, lag_stats
        assert elapsed < 30.0

        # Finalize both open native polls through the real worker/effects.
        for voter in (11, 12, 13, 14, 15, 16):
            if voter not in (11, 12, 13):
                await stack.cast(first_vote.vote_id, voter,
                                 votes.OPTION_YES)
                await stack.cast(second_vote.vote_id, voter,
                                 votes.OPTION_YES)
        stack.advance(POLL_SECONDS + 1)
        await stack.run_vote_worker()
        for order, vote, target in (
                (first_order, first_vote, DEFAULT_TARGET),
                (second_order, second_vote, SECOND_TARGET)):
            row = stack.vote_store.get(vote.vote_id)
            assert row.state == votes.VOTE_EXECUTED
            assert int(row.result["yes"]) >= 1
            assert stack.shop_store.get(order.order_id).status \
                is OrderStatus.DELIVERED
            member = await stack.bot.get_chat_member(
                chat_id=DEFAULT_CHAT, user_id=target)
            status = getattr(member, "status", "")
            status = str(getattr(status, "value", status) or "")
            assert status == "restricted"

        # Durable side effects of the concurrent background work are intact.
        cursor = await stack.db.db.execute(
            f"SELECT COUNT(*) AS n FROM {communities.COMMUNITY_BUILDS_TABLE} "
            "WHERE chat_id=? AND status=?", (DEFAULT_CHAT,
                                             communities.STATUS_ACTIVE))
        assert int((await cursor.fetchone())["n"]) == 1
        for directive in directives:
            final = await md.get_directive(stack.db, directive.directive_id)
            assert final is not None
            assert final.state == md.STATE_COMPLETED
        assert len(executor.calls) >= 2
        for index in range(16):
            session = await asyncio.to_thread(
                panel_store.get, DEFAULT_CHAT, 3000 + index)
            assert session is not None and session.description == \
                f"stress panel {index}"
            assert stack.vote_store.session(
                f"stress-vote-session-{index}") is not None
            assert stack.shop_store.get(
                f"stress-order-{index}").status is OrderStatus.CANCELLED
            assert await cache.get_update_marker(
                f"stress-cache-{index}", ttl_seconds=3600) is not None
            assert ledger.status_counts(
                -100900000 - index, "stress-day") is not None
            snap = claim_store.snapshot(-100800000 - index)
            assert snap.get("last_publish_ts")
            assert slot_store.lookup(
                kind="summary", chat_id=-100700000 - index,
                local_date="2026-12-15", local_slot="06:00") is not None
        # Recording these numbers keeps the stress test's measured evidence
        # inspectable without changing production behavior.
        print("SQLITE_STRESS_METRICS", json.dumps({
            "elapsed_s": round(elapsed, 3),
            "event_loop_ticks": lag_stats["ticks"],
            "max_event_loop_lag_s": round(lag_stats["max_lag"], 4),
            "max_workload_s": {
                key: round(value, 3) for key, value in sorted(durations.items())
            },
            "lock_retries": database_lock_retry_total() - before_retry,
            "lock_exhausted": database_lock_exhausted_total() - before_exhausted,
        }, ensure_ascii=False, sort_keys=True))
    finally:
        if cache is not None:
            await cache.close()
        if panel_store is not None:
            try:
                await asyncio.to_thread(panel_store.close)
            except Exception:
                pass
        await stack.close()


@pytest.mark.asyncio
async def test_bridge_failure_offloads_sync_gate_without_deadlock(
        tmp_path, monkeypatch):
    """Bridge-failure journaling must not block the event loop on the gate.

    The shared SQLite gate is held by an asyncio task (same shape as
    ``DatabaseService._single_writer`` / ``SmartCache``). The failing meme
    cycle must offload the synchronous ledger writer, let the gate holder run
    and release, then finish and persist the failure row under a deadline.
    """
    from services import meme_initiative as meme
    from services.sqlite_write_gate import async_token, get_write_gate

    path = str(tmp_path / "meme-bridge-failure.db")
    ledger = SqliteQuotaLedger(path)
    await asyncio.to_thread(ledger.apply_schema)
    gate = get_write_gate(path)
    held = asyncio.Event()

    async def boom(*args, **kwargs):
        raise RuntimeError("bridge failure")

    monkeypatch.setattr(meme, "consider_chat", boom)

    async def holder():
        token = await async_token()
        await gate.acquire_async(token)
        held.set()
        try:
            await asyncio.sleep(0.15)
        finally:
            try:
                if gate.owner() is token:
                    gate.release(token)
            except RuntimeError:
                pass

    holder_task = asyncio.create_task(holder())
    await asyncio.wait_for(held.wait(), timeout=2.0)

    # Regression guard: if the product blocks the event-loop thread in
    # acquire_sync (the old bug), release from a thread so the test fails on
    # the deadline instead of hanging pytest forever.
    def _safety_release():
        try:
            if gate.owner() is holder_task:
                gate.release(holder_task)
        except RuntimeError:
            pass

    watchdog = threading.Timer(2.0, _safety_release)
    watchdog.daemon = True
    watchdog.start()

    ticks = 0
    stop = False

    async def pulse():
        nonlocal ticks
        while not stop:
            ticks += 1
            await asyncio.sleep(0.005)

    pulse_task = asyncio.create_task(pulse())
    try:
        ticks_before = ticks
        started = time.monotonic()
        results = await asyncio.wait_for(
            meme.on_initiative_cycle(
                None, [424242], ledger=ledger, now_ts=1700000000),
            timeout=1.0)
        elapsed = time.monotonic() - started
    finally:
        stop = True
        watchdog.cancel()
        await asyncio.gather(
            holder_task, pulse_task, return_exceptions=True)

    assert elapsed < 1.0
    assert ticks - ticks_before >= 5
    assert len(results) == 1
    result = results[0]
    assert result.outcome == "failed"
    assert result.reason == meme.SKIP_CYCLE_EXCEPTION
    assert result.detail == "RuntimeError"

    rows = await asyncio.to_thread(ledger.attempts, 424242, limit=20)
    terminal = [
        row for row in rows
        if str(row.get("stage")) == meme.STAGE_FAILED
    ]
    assert len(terminal) == 1
    row = terminal[0]
    assert row["outcome"] == "failed"
    assert row["reason_code"] == meme.SKIP_CYCLE_EXCEPTION
    assert "RuntimeError" in str(row.get("detail") or "")
    assert not os.path.exists(ledger.pending_path())
    assert meme.held_unpersisted(path) == []
    assert not gate.is_locked()
