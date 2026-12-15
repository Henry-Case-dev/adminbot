"""P0-B shop reconciliation performance and event-loop responsiveness.

Reproduces the realistic production shape (thousands of delivered orders with
history/idempotency rows, long-lived/indefinite active orders, executing orders
with terminal votes) and proves the measured root causes of the 7.5 s block:
N+1 hydration, full active-order scans, per-order vote queries and synchronous
work on the asyncio loop.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pytest

from services import shop_votes as votes
from services.shop_orders import OrderStatus
from services.shop_store import SQLiteShopStore
from tests.support import vote_simulation as sim


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def _populate_history(path: str, *, delivered: int = 1200,
                      events_per_order: int = 6,
                      idempotency_per_order: int = 6) -> None:
    """Seed realistic delivered history without going through service calls."""
    now = datetime.now(timezone.utc)
    conn = sqlite3.connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        order_rows = []
        event_rows = []
        idem_rows = []
        for index in range(delivered):
            order_id = f"hist-{index:06d}"
            created = now - timedelta(days=10, seconds=index)
            updated = created + timedelta(minutes=5)
            status = "delivered" if index % 7 else "executing"
            if status != "delivered":
                continue
            order_rows.append((
                order_id, "moderation", 7001, sim.DEFAULT_CHAT,
                sim.DEFAULT_CHAT, "delivered", "zero_price", 1, 2,
                None, None, None, None, None, "mute:history",
                None, None, _iso(created), _iso(updated)))
            for step in range(events_per_order):
                event_rows.append((
                    order_id, "executing" if step else "draft", status,
                    _iso(created + timedelta(seconds=step)),
                    f"history-step-{step}",
                    f"hist-key-{order_id}-{step}"))
            for step in range(idempotency_per_order):
                idem_rows.append((
                    order_id, f"hist-key-{order_id}-{step}", "delivered",
                    2, _iso(updated)))
        conn.executemany(
            "INSERT INTO shop_orders (order_id, product_key, buyer_user_id, "
            "chat_id, origin_chat_id, status, financial_state, "
            "draft_revision, version, quote_json, payment_json, "
            "payment_charge_id, refund_json, authorization_ref, "
            "execution_ref, failure_reason, reservation_until, created_at, "
            "updated_at) VALUES (" + ",".join("?" * 19) + ")",
            order_rows)
        conn.executemany(
            "INSERT INTO shop_order_events (order_id, from_status, "
            "to_status, at, reason, idempotency_key) VALUES (?,?,?,?,?,?)",
            event_rows)
        conn.executemany(
            "INSERT INTO shop_idempotency (order_id, idempotency_key, "
            "target_status, result_version, applied_at) VALUES (?,?,?,?,?)",
            idem_rows)
        conn.commit()
    finally:
        conn.close()


def _insert_executing_order(path: str, order_id: str, *,
                            events: int = 4) -> None:
    now = datetime.now(timezone.utc)
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO shop_orders (order_id, product_key, "
                "buyer_user_id, chat_id, origin_chat_id, status, "
                "financial_state, draft_revision, version, quote_json, "
                "payment_json, payment_charge_id, refund_json, "
                "authorization_ref, execution_ref, failure_reason, "
                "reservation_until, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (order_id, "moderation", sim.DEFAULT_BUYER, sim.DEFAULT_CHAT,
                 sim.DEFAULT_CHAT, "executing", "zero_price", 1, 1,
                 None, None, None, None, None, None, None, None,
                 _iso(now), _iso(now)))
            for step in range(events):
                conn.execute(
                    "INSERT INTO shop_order_events (order_id, from_status, "
                    "to_status, at, reason, idempotency_key) "
                    "VALUES (?,?,?,?,?,?)",
                    (order_id, "draft", "executing", _iso(now),
                     f"step-{step}", f"{order_id}-key-{step}"))
                conn.execute(
                    "INSERT INTO shop_idempotency (order_id, idempotency_key, "
                    "target_status, result_version, applied_at) "
                    "VALUES (?,?,?,?,?)",
                    (order_id, f"{order_id}-key-{step}", "executing", 1,
                     _iso(now)))
    finally:
        conn.close()


def _vote_record(order_id: str, *, state: str, now: int) -> votes.VoteRecord:
    return votes.VoteRecord(
        vote_id=f"v-{order_id}", kind=votes.KIND_MODERATION,
        order_id=order_id, grant_id=f"g-{order_id}",
        chat_id=sim.DEFAULT_CHAT, scope_key=f"chat:{sim.DEFAULT_CHAT}",
        buyer_user_id=sim.DEFAULT_BUYER, revision=1, state=state,
        intent={"capability": "mute", "target_user_id": sim.DEFAULT_TARGET},
        question="Действие?", proposal_text="mute",
        closes_at=(now + 600 if state == votes.VOTE_OPEN else now - 60),
        created_at=now, updated_at=now,
        result=({"approved": True} if state == votes.VOTE_EXECUTED else {}),
        execution_ref=(f"mute:{sim.DEFAULT_TARGET}:1"
                       if state == votes.VOTE_EXECUTED else ""))
    # noqa: E501


@pytest.mark.asyncio
async def test_b01_reconcile_bounded_page_cursor_and_batch_queries(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6,
        members={sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member"})
    try:
        path = stack.path
        # Realistic production history: 1200 delivered orders * 6 events +
        # 6 idempotency rows.  The old active_slot_orders() hydrated every one
        # of them with 2 extra queries and all history/idempotency rows.
        await asyncio.to_thread(_populate_history, path)
        # 40 executing orders: even ids terminal-executed, odd ids still open.
        now = int(time.time())
        terminal_orders = []
        open_orders = []
        for index in range(40):
            order_id = f"exec-{index:04d}"
            state = (votes.VOTE_EXECUTED if index % 2 == 0
                     else votes.VOTE_OPEN)
            record = _vote_record(order_id, state=state, now=now)
            await asyncio.to_thread(_insert_executing_order, path, order_id)
            await asyncio.to_thread(
                stack.vote_store.create, record)
            if state == votes.VOTE_EXECUTED:
                terminal_orders.append(order_id)
            else:
                open_orders.append(order_id)

        # Batch hydration keeps the full Order contract while removing N+1.
        store = SQLiteShopStore(path)
        try:
            before = store.sql_statement_count
            orders = await asyncio.to_thread(store.active_slot_orders)
            full_sql = store.sql_statement_count - before
            assert len(orders) >= 1000
            sample = next(o for o in orders if o.order_id == "hist-000001")
            assert len(sample.history) == 6
            assert len(sample.idempotency_log) == 6
            # One page + two batched child queries per 400-row chunk (not
            # 2 per order: old path would be ~2100 statements here).
            chunks = (len(orders) + 399) // 400
            assert full_sql <= 1 + 2 * chunks, (
                f"active slot hydration SQL={full_sql} for {len(orders)}")
            before = store.sql_statement_count
            light = await asyncio.to_thread(
                store.active_slot_orders, hydrate_meta=False)
            light_sql = store.sql_statement_count - before
            assert len(light) == len(orders)
            assert light_sql <= 2, f"light projection SQL={light_sql}"
            assert all(o.history == () and o.idempotency_log == {}
                       for o in light[:10])
            # Indexed keyset plan for executing orders.
            conn = sqlite3.connect(path)
            try:
                plan = conn.execute(
                    "EXPLAIN QUERY PLAN SELECT order_id FROM shop_orders "
                    "WHERE status IN ('executing') AND order_id > ? "
                    "ORDER BY order_id LIMIT ?", ("exec-0000", 10)).fetchall()
            finally:
                conn.close()
            plan_text = " ".join(str(row) for row in plan)
            assert "idx_shop_orders_status_order" in plan_text, plan_text
        finally:
            store.close()

        # One bounded page scans only EXECUTING orders and uses batched votes.
        # Call enough pages to cover every executing order (cursor rotation).
        settled_total = []
        for _ in range(12):
            settled = stack.lifecycle.reconcile_orders(limit=10)
            settled_total.extend(settled)
            metrics = stack.lifecycle._last_reconcile_metrics
            assert metrics["scanned"] <= 10
            # Bounded page/cursor + per-settled transition cost only (never
            # proportional to the 1000+ historical delivered orders).
            assert metrics["shop_sql_statements"] <= 6 + 8 * len(settled)
        assert set(settled_total) == {f"v-{oid}" for oid in terminal_orders}
        assert len(settled_total) == len(set(settled_total))
        for order_id in terminal_orders:
            assert stack.shop_store.get(order_id).status \
                is OrderStatus.DELIVERED
        for order_id in open_orders:
            assert stack.shop_store.get(order_id).status \
                is OrderStatus.EXECUTING
        # Executing orders with no terminal vote need only the page query +
        # one batched vote query + cursor get/set: no per-order hydration.
        # Force cursor to inspect a page of open votes only.
        cursor_name = stack.lifecycle.RECONCILE_CURSOR_NAME
        stack.shop_store.set_runtime_cursor(cursor_name, "exec-0000")
        before = stack.shop_store.sql_statement_count
        stack.lifecycle.reconcile_orders(limit=5)
        page_sql = stack.shop_store.sql_statement_count - before
        metrics = stack.lifecycle._last_reconcile_metrics
        assert metrics["scanned"] <= 5
        assert page_sql <= 12, f"bounded page SQL={page_sql}"
        assert metrics["sql_statements"] <= 20
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_b01_heavy_history_tick_does_not_stall_loop_or_callbacks(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6,
        members={sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
                 **{100 + i: "member" for i in range(4)}})
    try:
        await asyncio.to_thread(
            _populate_history, stack.path, delivered=2500,
            events_per_order=8, idempotency_per_order=8)
        from tests.test_p0ab_durable_moderation_recovery import (
            _sim_open_moderation, _many_voters)
        _order, active_vote = await _sim_open_moderation(stack)
        # Add executing orders with terminal votes so reconciliation does real
        # work during the measured tick.
        now = int(time.time())
        for index in range(12):
            order_id = f"heavy-exec-{index:04d}"
            await asyncio.to_thread(_insert_executing_order, stack.path,
                                    order_id)
            await asyncio.to_thread(
                stack.vote_store.create,
                _vote_record(order_id, state=votes.VOTE_EXECUTED, now=now))

        loop = asyncio.get_running_loop()
        gaps: list[float] = []
        stop = asyncio.Event()

        async def _heartbeat():
            last = loop.time()
            while not stop.is_set():
                await asyncio.sleep(0.005)
                current = loop.time()
                gaps.append((current - last) * 1000.0)
                last = current

        heartbeat = asyncio.create_task(_heartbeat())
        await asyncio.sleep(0.02)
        tick_durations: list[float] = []
        callback_durations: list[float] = []

        async def _timed_tick() -> float:
            started = time.perf_counter()
            await stack.run_vote_worker()
            return (time.perf_counter() - started) * 1000.0

        async def _timed_cast(index: int) -> float:
            await stack.cast(
                active_vote.vote_id, 100 + (index % 4),
                votes.OPTION_YES if index % 2 == 0 else votes.OPTION_NO)
            return time.perf_counter()

        try:
            for index in range(6):
                # Launch the heavy tick and a real poll_answer callback in
                # the same loop turn: the callback must complete concurrently,
                # not only after the tick has been awaited to completion.
                tick_task = asyncio.create_task(_timed_tick())
                cast_started = time.perf_counter()
                cast_task = asyncio.create_task(_timed_cast(index))
                cast_done = await cast_task
                callback_durations.append(
                    (cast_done - cast_started) * 1000.0)
                tick_durations.append(await tick_task)
            # Concurrent ticks: single-flight reconciliation, no overlap/stall.
            await asyncio.gather(
                stack.run_vote_worker(), stack.run_vote_worker(),
                stack.run_vote_worker())
        finally:
            stop.set()
            await heartbeat
        metrics = stack.vote_worker.last_tick_metrics
        assert metrics["duration_ms"] >= 0
        assert "stages_ms" in metrics and "reconcile" in metrics
        assert metrics["reconcile"]["scanned"] <= 10
        assert metrics["reconcile"]["limit"] == 10
        assert max(tick_durations) < 2000.0, tick_durations
        max_gap = max(gaps) if gaps else 0.0
        p99_gap = sorted(gaps)[max(0, int(len(gaps) * 0.99) - 1)] \
            if gaps else 0.0
        assert max_gap < 500.0, f"event loop stalled {max_gap:.1f} ms"
        # Callback acknowledgement/processing latency remains far below 1 s.
        assert max(callback_durations) < 1000.0, callback_durations
        # Vote intake was not lost or duplicated by concurrent heavy work.
        ballots = {b.user_id: b.choice
                   for b in stack.vote_store.ballots(active_vote.vote_id)}
        assert len(ballots) == 4
        assert metrics["reconcile"]["sql_statements"] >= 0
        # Recovered metrics are observable with actual measured values.
        assert stack.lifecycle._last_recovery_metrics["limit"] == 10
        assert p99_gap < 250.0
    finally:
        await stack.close()
