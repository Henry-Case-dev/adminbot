#!/usr/bin/env python3
"""AUDIT-390-VMQ-FUNNEL local probe: cross-chat operation conflict and
conversion denominator / out-of-order / retention scenarios.

Temporary SQLite with project DDL and production handlers only
(`emit_influence`, `mca_events.flush_events`/`prune_events`,
`random_funnel_snapshot`); no network/LLM/QRNG calls.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from services import mca_events, mca_exploration as mx, mca_gates  # noqa: E402
from services.database import DatabaseService  # noqa: E402


async def _fresh_db(directory, name):
    db = DatabaseService(str(Path(directory) / name))
    await db.initialize()
    return db


def _run(operation_id, *, stage=mx.INFLUENCE_STAGE_SELECTED,
         decision=False, persisted=False, outcome=None, reason=None,
         chat_id=5, purpose="archive_sample", chosen="ep-2", baseline="ep-1"):
    mx.emit_influence(
        purpose=purpose, chat_id=chat_id, operation_id=operation_id,
        chosen_focus_ref=chosen, baseline_focus_ref=baseline, stage=stage,
        decision_delivered=decision, published_or_persisted=persisted,
        evidence_count=1 if persisted else 0,
        persisted_refs=(chosen,) if persisted else (),
        actual_source="quantum", actual_provider="anu",
        outcome=outcome, reason_code=reason)


async def _rows(db):
    cur = await db.db.execute(
        f"SELECT * FROM {mx.RANDOM_FUNNEL_TABLE} ORDER BY run_key")
    return [dict(r) for r in await cur.fetchall()]


async def _snap(db, *, chat_id=None, global_admin=False, window_days=30,
                now=None):
    return await mx.random_funnel_snapshot(
        db, chat_id=chat_id, is_global_admin=global_admin,
        chat_scope_allowed=chat_id is not None,
        window_days=window_days, now=now)


async def _compact_snap(snap):
    return {
        "scope": snap.get("scope"),
        "state": snap.get("state"),
        "counts": snap.get("counts"),
        "denominators": snap.get("denominators"),
        "funnel": snap.get("funnel"),
        "inconsistent": snap.get("inconsistent"),
        "outcomes": snap.get("outcomes"),
        "detail_replay": snap.get("detail_replay"),
    }


async def _scenario_conflict(tmp):
    rows_out = {}
    mca_events.reset_pending()
    db = await _fresh_db(tmp, "conflict.db")
    try:
        # Chat 1: suggestion only.
        _run("op-conflict", chat_id=1)
        await mca_events.flush_events(db)
        cur = await db.db.execute(
            f"SELECT * FROM {mx.RANDOM_FUNNEL_TABLE} WHERE run_key = ?",
            ("op-conflict",))
        before = dict(await cur.fetchone())
        # Chat 2: same operation_id, accepted+persisted (inconsistent cross-chat).
        _run("op-conflict", chat_id=2,
             stage=mx.INFLUENCE_STAGE_PERSISTED, decision=True, persisted=True,
             outcome=mca_events.OUTCOME_SUCCESS)
        await mca_events.flush_events(db)
        cur = await db.db.execute(
            f"SELECT * FROM {mx.RANDOM_FUNNEL_TABLE} WHERE run_key = ?",
            ("op-conflict",))
        after = dict(await cur.fetchone())
        rows_out["row_before_chat2_event"] = before
        rows_out["row_after_chat2_event"] = after
        rows_out["row_unchanged"] = before == after
        rows_out["all_rows"] = await _rows(db)
        rows_out["chat1"] = await _compact_snap(await _snap(db, chat_id=1))
        rows_out["chat2"] = await _compact_snap(await _snap(db, chat_id=2))
        rows_out["global"] = await _compact_snap(
            await _snap(db, global_admin=True))
        cur = await db.db.execute(
            "SELECT chat_id, trace_id, entity_ids FROM mca_events "
            "WHERE component = 'random' AND event_name = 'random_uses' "
            "ORDER BY rowid")
        rows_out["events"] = [dict(r) for r in await cur.fetchall()]
        return rows_out
    finally:
        await db.close()


async def _scenario_conversion(tmp):
    mca_events.reset_pending()
    db = await _fresh_db(tmp, "conversion.db")
    try:
        # Run 1: both accepted+persisted. Run 2: persisted flag without
        # decision_delivered (contradictory input from the owner audit).
        _run("run-1", chat_id=3, stage=mx.INFLUENCE_STAGE_PERSISTED,
             decision=True, persisted=True,
             outcome=mca_events.OUTCOME_SUCCESS)
        _run("run-2", chat_id=3, stage=mx.INFLUENCE_STAGE_PERSISTED,
             decision=False, persisted=True,
             outcome=mca_events.OUTCOME_SUCCESS)
        await mca_events.flush_events(db)
        snap = await _snap(db, chat_id=3)
        return {
            "rows": await _rows(db),
            "chat3": await _compact_snap(snap),
        }
    finally:
        await db.close()


async def _scenario_duplicates(tmp):
    mca_events.reset_pending()
    db = await _fresh_db(tmp, "duplicates.db")
    try:
        _run("op-dup", chat_id=4)
        _run("op-dup", chat_id=4)
        _run("op-dup", chat_id=4, stage=mx.INFLUENCE_STAGE_DECISION,
             decision=True, outcome=mca_events.OUTCOME_SUCCESS)
        _run("op-dup", chat_id=4, stage=mx.INFLUENCE_STAGE_DECISION,
             decision=True, outcome=mca_events.OUTCOME_SUCCESS)
        await mca_events.flush_events(db)
        return {
            "rows": await _rows(db),
            "chat4": await _compact_snap(await _snap(db, chat_id=4)),
        }
    finally:
        await db.close()


async def _scenario_reverse_order(tmp):
    mca_events.reset_pending()
    db = await _fresh_db(tmp, "reverse.db")
    try:
        # Reverse/late event order: accepted/persisted first, suggested last.
        _run("op-reverse", chat_id=5, stage=mx.INFLUENCE_STAGE_PERSISTED,
             decision=True, persisted=True,
             outcome=mca_events.OUTCOME_SUCCESS)
        _run("op-reverse", chat_id=5)
        await mca_events.flush_events(db)
        return {
            "rows": await _rows(db),
            "chat5": await _compact_snap(await _snap(db, chat_id=5)),
        }
    finally:
        await db.close()


async def _scenario_late_reconciliation(tmp):
    mca_events.reset_pending()
    db = await _fresh_db(tmp, "late.db")
    try:
        # First event is contradictory persisted-without-accepted.
        _run("op-late", chat_id=6, stage=mx.INFLUENCE_STAGE_PERSISTED,
             decision=False, persisted=True,
             outcome=mca_events.OUTCOME_SUCCESS)
        await mca_events.flush_events(db)
        before = await _snap(db, chat_id=6)
        # Late accepted event for the same run makes it consistent.
        _run("op-late", chat_id=6, stage=mx.INFLUENCE_STAGE_DECISION,
             decision=True, persisted=False,
             outcome=mca_events.OUTCOME_SUCCESS)
        await mca_events.flush_events(db)
        after = await _snap(db, chat_id=6)
        return {
            "before_late_accepted": await _compact_snap(before),
            "after_late_accepted": await _compact_snap(after),
            "rows": await _rows(db),
        }
    finally:
        await db.close()


async def _scenario_retention(tmp):
    mca_events.reset_pending()
    db = await _fresh_db(tmp, "retention.db")
    try:
        _run("op-old-ok", chat_id=7, stage=mx.INFLUENCE_STAGE_PERSISTED,
             decision=True, persisted=True,
             outcome=mca_events.OUTCOME_SUCCESS)
        _run("op-old-inconsistent", chat_id=7,
             stage=mx.INFLUENCE_STAGE_PERSISTED, decision=False,
             persisted=True, outcome=mca_events.OUTCOME_SUCCESS)
        await mca_events.flush_events(db)
        now = int(time.time())
        old = now - 120 * 86400
        await db.db.execute(
            "UPDATE mca_events SET ts = ? WHERE component = 'random' "
            "AND event_name IN ('random_uses','random_uses_lifecycle')",
            (old,))
        await db.db.execute(
            f"UPDATE {mx.RANDOM_FUNNEL_TABLE} SET first_ts = ?, last_ts = ?, "
            "updated_at = ?", (old, old, old))
        await db.db.commit()
        original = mca_gates.terminal_event_retention_days
        mca_gates.terminal_event_retention_days = lambda: 90
        try:
            removed = await mca_events.prune_events(db)
        finally:
            mca_gates.terminal_event_retention_days = original
        cur = await db.db.execute(
            "SELECT COUNT(*) AS c FROM mca_events WHERE component = 'random' "
            "AND event_name IN ('random_uses','random_uses_lifecycle')")
        events_left = int((await cur.fetchone())["c"])
        snap = await _snap(db, chat_id=7, window_days=365, now=now)
        return {
            "events_pruned": int(removed or 0),
            "events_left": events_left,
            "rows": await _rows(db),
            "chat7": await _compact_snap(snap),
        }
    finally:
        await db.close()


async def _scenario_scope(tmp):
    mca_events.reset_pending()
    db = await _fresh_db(tmp, "scope.db")
    try:
        _run("op-chat-100", chat_id=100,
             stage=mx.INFLUENCE_STAGE_PERSISTED, decision=True,
             persisted=True, outcome=mca_events.OUTCOME_SUCCESS)
        _run("op-chat-200", chat_id=200)
        _run("op-chat-300", chat_id=300,
             stage=mx.INFLUENCE_STAGE_PERSISTED, decision=False,
             persisted=True, outcome=mca_events.OUTCOME_SUCCESS)
        await mca_events.flush_events(db)
        return {
            "chat100": await _compact_snap(await _snap(db, chat_id=100)),
            "chat200": await _compact_snap(await _snap(db, chat_id=200)),
            "chat300": await _compact_snap(await _snap(db, chat_id=300)),
            "chat999": await _compact_snap(await _snap(db, chat_id=999)),
            "global": await _compact_snap(
                await _snap(db, global_admin=True)),
        }
    finally:
        await db.close()


async def run_probe() -> dict:
    scenarios = {}
    with tempfile.TemporaryDirectory(prefix="audit390-vmq-funnel-") as tmp:
        scenarios["conflict_cross_chat"] = await _scenario_conflict(tmp)
        scenarios["conversion_inconsistent"] = await _scenario_conversion(tmp)
        scenarios["duplicate_events"] = await _scenario_duplicates(tmp)
        scenarios["reverse_order"] = await _scenario_reverse_order(tmp)
        scenarios["late_reconciliation"] = await _scenario_late_reconciliation(tmp)
        scenarios["retention_prune"] = await _scenario_retention(tmp)
        scenarios["scope_isolation"] = await _scenario_scope(tmp)
    mca_events.reset_pending()
    return {
        "schema": "audit-390-vmq-funnel-probe-v1",
        "mode": "controlled local production handlers + temporary SQLite",
        "network_used": False,
        "scenarios": scenarios,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    payload = asyncio.run(run_probe())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print("AUDIT_390_VMQ_FUNNEL_PROBE_OK", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
