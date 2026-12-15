"""Comparable before/after metrics for P0-B shop reconciliation.

Run with the branch under test on PYTHONPATH; the same script and fixture
volume is executed against base 4e3eee74f and the candidate branch.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Called with cwd at the repository root (base or candidate).
from services import shop_votes as votes
from services.shop_orders import OrderStatus
from tests.support import vote_simulation as sim


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat()


def populate_history(path: str, *, delivered: int, events: int,
                     idem: int) -> None:
    now = datetime.now(timezone.utc)
    conn = sqlite3.connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        orders, evrows, idrows = [], [], []
        for idx in range(delivered):
            oid = f"hist-{idx:07d}"
            created = now - timedelta(days=15, seconds=idx)
            updated = created + timedelta(minutes=5)
            orders.append((oid, "moderation", 7001, sim.DEFAULT_CHAT,
                           sim.DEFAULT_CHAT, "delivered", "zero_price", 1, 2,
                           None, None, None, None, None, "mute:history", None,
                           None, _iso(created), _iso(updated)))
            for step in range(events):
                evrows.append((oid, "executing" if step else "draft",
                               "delivered", _iso(created + timedelta(seconds=step)),
                               f"h{step}", f"{oid}-k{step}"))
            for step in range(idem):
                idrows.append((oid, f"{oid}-k{step}", "delivered", 2,
                               _iso(updated)))
        conn.executemany(
            "INSERT INTO shop_orders (order_id, product_key, buyer_user_id, "
            "chat_id, origin_chat_id, status, financial_state, draft_revision, "
            "version, quote_json, payment_json, payment_charge_id, refund_json, "
            "authorization_ref, execution_ref, failure_reason, "
            "reservation_until, created_at, updated_at) VALUES (" +
            ",".join("?" * 19) + ")", orders)
        conn.executemany(
            "INSERT INTO shop_order_events (order_id, from_status, to_status, "
            "at, reason, idempotency_key) VALUES (?,?,?,?,?,?)", evrows)
        conn.executemany(
            "INSERT INTO shop_idempotency (order_id, idempotency_key, "
            "target_status, result_version, applied_at) VALUES (?,?,?,?,?)",
            idrows)
        conn.commit()
    finally:
        conn.close()


def insert_exec(path: str, oid: str) -> None:
    now = _iso(datetime.now(timezone.utc))
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO shop_orders (order_id, product_key, buyer_user_id, "
                "chat_id, origin_chat_id, status, financial_state, "
                "draft_revision, version, quote_json, payment_json, "
                "payment_charge_id, refund_json, authorization_ref, "
                "execution_ref, failure_reason, reservation_until, created_at, "
                "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (oid, "moderation", 7001, sim.DEFAULT_CHAT, sim.DEFAULT_CHAT,
                 "executing", "zero_price", 1, 1, None, None, None, None,
                 None, None, None, None, now, now))
            for step in range(4):
                conn.execute(
                    "INSERT INTO shop_order_events (order_id, from_status, "
                    "to_status, at, reason, idempotency_key) VALUES (?,?,?,?,?,?)",
                    (oid, "draft", "executing", now, f"s{step}",
                     f"{oid}-k{step}"))
                conn.execute(
                    "INSERT INTO shop_idempotency (order_id, idempotency_key, "
                    "target_status, result_version, applied_at) VALUES (?,?,?,?,?)",
                    (oid, f"{oid}-k{step}", "executing", 1, now))
    finally:
        conn.close()


def make_vote(oid: str, state: str, now: int):
    return votes.VoteRecord(
        vote_id=f"v-{oid}", kind=votes.KIND_MODERATION, order_id=oid,
        grant_id=f"g-{oid}", chat_id=sim.DEFAULT_CHAT,
        scope_key=f"chat:{sim.DEFAULT_CHAT}", buyer_user_id=7001, revision=1,
        state=state, intent={"capability": "mute", "target_user_id": 5005},
        question="?", proposal_text="mute",
        closes_at=(now + 600 if state == votes.VOTE_OPEN else now - 60),
        created_at=now, updated_at=now,
        result=({"approved": True} if state == votes.VOTE_EXECUTED else {}),
        execution_ref=(f"mute:5005:1" if state == votes.VOTE_EXECUTED else ""))


def install_counter(store):
    counter = {"n": 0}
    original_trace = getattr(store, "_trace_sql", None)

    def trace(stmt):
        counter["n"] += 1
        if callable(original_trace):
            original_trace(stmt)

    conns = []
    for attr in ("_conn", "_read_conn"):
        conn = getattr(store, attr, None)
        if conn is not None:
            try:
                conn.set_trace_callback(trace)
                conns.append(conn)
            except Exception:
                pass
    return counter


async def run(args):
    with tempfile.TemporaryDirectory() as td:
        stack = await sim.build_stack(
            Path(td), price=0, member_count=6,
            members={sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
                     100: "member", 101: "member"})
        try:
            populate_history(stack.path, delivered=args.delivered,
                             events=args.events, idem=args.idem)
            now = int(time.time())
            terminal = []
            for idx in range(args.executing):
                oid = f"exec-{idx:05d}"
                state = (votes.VOTE_EXECUTED if idx % 2 == 0
                         else votes.VOTE_OPEN)
                insert_exec(stack.path, oid)
                stack.vote_store.create(make_vote(oid, state, now))
                if state == votes.VOTE_EXECUTED:
                    terminal.append(oid)
            # Count SQL on both stores for the measured ticks.
            shop_counter = install_counter(stack.shop_store)
            vote_counter = install_counter(stack.vote_store)
            loop = asyncio.get_running_loop()
            gaps = []
            stop = asyncio.Event()

            async def heartbeat():
                last = loop.time()
                while not stop.is_set():
                    await asyncio.sleep(0.005)
                    cur = loop.time()
                    gaps.append((cur - last) * 1000.0)
                    last = cur

            hb = asyncio.create_task(heartbeat())
            await asyncio.sleep(0.02)  # let baseline heartbeat start first
            ticks = []
            sql_ticks = []
            try:
                for _ in range(args.ticks):
                    shop_counter["n"] = 0
                    vote_counter["n"] = 0
                    started = time.perf_counter()
                    await stack.run_vote_worker()
                    elapsed = (time.perf_counter() - started) * 1000.0
                    ticks.append(elapsed)
                    sql_ticks.append(shop_counter["n"] + vote_counter["n"])
            finally:
                stop.set()
                await hb
            tick_metrics = getattr(stack.vote_worker, "last_tick_metrics", None)
            reconcile_metrics = dict(
                getattr(stack.lifecycle, "_last_reconcile_metrics", {}) or {})
            delivered_after = sum(
                1 for oid in terminal
                if stack.shop_store.get(oid).status is OrderStatus.DELIVERED)
            result = {
                "mode": args.label,
                "delivered_history": args.delivered,
                "events_per_order": args.events,
                "idempotency_per_order": args.idem,
                "executing_orders": args.executing,
                "terminal_executing": len(terminal),
                "ticks": len(ticks),
                "tick_ms": [round(v, 3) for v in ticks],
                "tick_median_ms": round(statistics.median(ticks), 3),
                "tick_max_ms": round(max(ticks), 3),
                "sql_statements_per_tick": sql_ticks,
                "max_loop_gap_ms": round(max(gaps) if gaps else 0.0, 3),
                "p99_loop_gap_ms": round(
                    sorted(gaps)[max(0, int(len(gaps) * 0.99) - 1)]
                    if gaps else 0.0, 3),
                "settled_delivered": delivered_after,
                "reconcile_metrics": reconcile_metrics,
                "tick_metrics_present": bool(tick_metrics),
                "store_metrics": {
                    "shop": stack.shop_store.metrics()
                    if callable(getattr(stack.shop_store, "metrics", None))
                    else None,
                    "vote": stack.vote_store.metrics()
                    if callable(getattr(stack.vote_store, "metrics", None))
                    else None,
                },
            }
            return result
        finally:
            await stack.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="candidate")
    ap.add_argument("--delivered", type=int, default=4000)
    ap.add_argument("--events", type=int, default=10)
    ap.add_argument("--idem", type=int, default=10)
    ap.add_argument("--executing", type=int, default=80)
    ap.add_argument("--ticks", type=int, default=3)
    ns = ap.parse_args()
    print(json.dumps(asyncio.run(run(ns)), ensure_ascii=False, sort_keys=True))
