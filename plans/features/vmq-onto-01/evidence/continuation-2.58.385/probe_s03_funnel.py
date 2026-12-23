#!/usr/bin/env python3
"""VMQ-ONTO-01 S-03 local probe: durable QAN run funnel + TTL replay truth.

Temporary SQLite, production handlers only (`emit_influence`, mca_events flush/
prune, StatusService.random_funnel_snapshot); no network/LLM/QRNG calls.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from services import mca_events, mca_exploration as mx, mca_gates  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.status_service import StatusService  # noqa: E402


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


async def run_probe() -> dict:
    scenarios = {}
    with tempfile.TemporaryDirectory(prefix="vmq-s03-probe-") as tmp:
        # 1) counts/denominators/rates/outcomes from real emit+flush path.
        mca_events.reset_pending()
        db = await _fresh_db(tmp, "counts.db")
        try:
            _run("op-suggested")
            _run("op-accepted", stage=mx.INFLUENCE_STAGE_DECISION,
                 decision=True, outcome=mca_events.OUTCOME_SUCCESS)
            _run("op-persisted", stage=mx.INFLUENCE_STAGE_PERSISTED,
                 decision=True, persisted=True,
                 outcome=mca_events.OUTCOME_SUCCESS)
            _run("op-not-persisted", stage=mx.INFLUENCE_STAGE_NOT_PERSISTED,
                 outcome=mca_events.OUTCOME_SKIPPED,
                 reason="exploration_not_used")
            await mca_events.flush_events(db)
            snap = await StatusService.random_funnel_snapshot(
                chat_id=5, chat_scope_allowed=True, db=db)
            scenarios["funnel_counts_denominators"] = {
                "state": snap.get("state"),
                "scope": snap.get("scope"),
                "counts": snap.get("counts"),
                "denominators": snap.get("denominators"),
                "funnel": snap.get("funnel"),
                "outcomes": snap.get("outcomes"),
                "detail_replay": snap.get("detail_replay"),
            }
        finally:
            await db.close()

        # 2) no denominator -> no rate; duplicate event does not inflate run.
        mca_events.reset_pending()
        db = await _fresh_db(tmp, "denom.db")
        try:
            empty = await StatusService.random_funnel_snapshot(
                chat_id=5, chat_scope_allowed=True, db=db)
            _run("op-only-suggested")
            _run("op-only-suggested")
            await mca_events.flush_events(db)
            snap = await mx.random_funnel_snapshot(
                db, chat_id=5, chat_scope_allowed=True)
            cur = await db.db.execute(
                f"SELECT event_count, suggested FROM {mx.RANDOM_FUNNEL_TABLE} "
                "WHERE run_key = ?", ("op-only-suggested",))
            row = await cur.fetchone()
            scenarios["no_denominator_and_idempotence"] = {
                "empty_state": empty.get("state"),
                "empty_accepted_rate": empty["denominators"]["accepted"]["rate"],
                "empty_persisted_rate": empty["denominators"][
                    "persisted_or_published"]["rate"],
                "after_duplicate_counts": snap.get("counts"),
                "after_duplicate_denominators": snap.get("denominators"),
                "run_row": dict(row) if row is not None else None,
            }
        finally:
            await db.close()

        # 3) TTL/prune: durable aggregate survives, detailed replay unavailable.
        mca_events.reset_pending()
        db = await _fresh_db(tmp, "ttl.db")
        try:
            _run("op-old", stage=mx.INFLUENCE_STAGE_PERSISTED,
                 decision=True, persisted=True,
                 outcome=mca_events.OUTCOME_SUCCESS)
            await mca_events.flush_events(db)
            now = int(time.time())
            old = now - 120 * 86400
            await db.db.execute(
                "UPDATE mca_events SET ts = ? WHERE component = 'random' "
                "AND event_name IN ('random_uses','random_uses_lifecycle')",
                (old,))
            await db.db.execute(
                f"UPDATE {mx.RANDOM_FUNNEL_TABLE} SET first_ts = ?, "
                "last_ts = ?, updated_at = ? WHERE run_key = ?",
                (old, old, old, "op-old"))
            await db.db.commit()
            original_retention = mca_gates.terminal_event_retention_days
            mca_gates.terminal_event_retention_days = lambda: 90
            try:
                removed = await mca_events.prune_events(db)
            finally:
                mca_gates.terminal_event_retention_days = original_retention
            cur = await db.db.execute(
                "SELECT COUNT(*) AS c FROM mca_events WHERE component = 'random' "
                "AND event_name = 'random_uses'")
            events_left = int((await cur.fetchone())["c"])
            snap = await mx.random_funnel_snapshot(
                db, chat_id=5, chat_scope_allowed=True, window_days=365,
                now=now)
            scenarios["ttl_prune_durable_aggregate"] = {
                "events_pruned": int(removed or 0),
                "events_left": events_left,
                "state": snap.get("state"),
                "counts": snap.get("counts"),
                "denominators": snap.get("denominators"),
                "detail_replay": snap.get("detail_replay"),
            }
        finally:
            await db.close()

        # 3b) lifecycle archive-shape path: verified chat/purpose/trace are
        # emitted and attributed consistently across chat/global/restricted.
        mca_events.reset_pending()
        db = await _fresh_db(tmp, "lifecycle.db")
        try:
            await mx.record_lifecycle(
                db, "job-archive-1", stage=mx.LIFE_ACCEPTED,
                reason_code="exploration_stored_only",
                pipeline_run_id="pr-1", chat_id=100,
                purpose=mx.PURPOSE_ARCHIVE_SAMPLE,
                operation_id="draw-archive-op-1",
                entity={
                    "type": mx.PURPOSE_ARCHIVE_SAMPLE,
                    "operation_id": "draw-archive-op-1",
                    "influence_stage": mx.INFLUENCE_STAGE_PERSISTED,
                    "decision_delivered": True,
                    "published_or_persisted": True,
                    "evidence_count": 2,
                    "final": mx.FINAL_STORED_ONLY,
                },
                outcome=mca_events.OUTCOME_SUCCESS)
            await mx.record_lifecycle(
                db, "job-archive-2", stage=mx.LIFE_ACCEPTED,
                reason_code="exploration_not_used",
                pipeline_run_id="pr-2", chat_id=100,
                purpose=mx.PURPOSE_ARCHIVE_SAMPLE,
                operation_id="draw-archive-op-2",
                entity={
                    "type": mx.PURPOSE_ARCHIVE_SAMPLE,
                    "operation_id": "draw-archive-op-2",
                    "influence_stage": mx.INFLUENCE_STAGE_NOT_PERSISTED,
                    "decision_delivered": False,
                    "published_or_persisted": False,
                    "rejection_reason": "exploration_not_used",
                    "final": mx.FINAL_NOT_USED,
                },
                outcome=mca_events.OUTCOME_SKIPPED)
            await mca_events.flush_events(db)
            cur = await db.db.execute(
                f"SELECT run_key, chat_id, purpose, suggested, accepted, "
                f"persisted_or_published, not_persisted FROM "
                f"{mx.RANDOM_FUNNEL_TABLE} ORDER BY run_key")
            rows = [dict(r) for r in await cur.fetchall()]
            cur = await db.db.execute(
                "SELECT chat_id, trace_id, entity_ids FROM mca_events "
                "WHERE event_name='random_uses_lifecycle' ORDER BY rowid")
            evrows = [dict(r) for r in await cur.fetchall()]
            chat100 = await mx.random_funnel_snapshot(
                db, chat_id=100, chat_scope_allowed=True)
            glob = await mx.random_funnel_snapshot(
                db, chat_id=None, is_global_admin=True)
            restricted = await mx.random_funnel_snapshot(
                db, chat_id=None, is_global_admin=False)
            scenarios["lifecycle_archive_shape"] = {
                "rows": rows,
                "events": evrows,
                "chat100": {
                    "scope": chat100.get("scope"),
                    "state": chat100.get("state"),
                    "counts": chat100.get("counts"),
                    "denominators": chat100.get("denominators"),
                    "detail_replay": chat100.get("detail_replay"),
                },
                "global": {
                    "scope": glob.get("scope"),
                    "state": glob.get("state"),
                    "counts": glob.get("counts"),
                },
                "restricted": {
                    "scope": restricted.get("scope"),
                    "state": restricted.get("state"),
                    "counts": restricted.get("counts"),
                },
            }
        finally:
            await db.close()

        # 4) scope isolation + master OFF truthful disabled.
        mca_events.reset_pending()
        db = await _fresh_db(tmp, "scope.db")
        try:
            _run("op-chat-100", chat_id=100,
                 stage=mx.INFLUENCE_STAGE_PERSISTED, decision=True,
                 persisted=True, outcome=mca_events.OUTCOME_SUCCESS)
            _run("op-chat-200", chat_id=200)
            await mca_events.flush_events(db)
            own = await mx.random_funnel_snapshot(
                db, chat_id=100, chat_scope_allowed=True)
            other = await mx.random_funnel_snapshot(
                db, chat_id=999, chat_scope_allowed=True)
            glob = await mx.random_funnel_snapshot(
                db, chat_id=None, is_global_admin=True)
            restricted = await mx.random_funnel_snapshot(
                db, chat_id=None, is_global_admin=False)
            original_enabled = mca_gates.random_uses_enabled
            mca_gates.random_uses_enabled = lambda: False
            try:
                off = await StatusService.random_funnel_snapshot(
                    chat_id=100, chat_scope_allowed=True, db=db)
            finally:
                mca_gates.random_uses_enabled = original_enabled
            scenarios["scope_and_disabled"] = {
                "own_scope": own.get("scope"),
                "own_runs": own["counts"].get("runs"),
                "other_state": other.get("state"),
                "other_runs": other["counts"].get("runs"),
                "global_scope": glob.get("scope"),
                "global_runs": glob["counts"].get("runs"),
                "restricted_scope": restricted.get("scope"),
                "restricted_state": restricted.get("state"),
                "off_enabled": off.get("enabled"),
                "off_state": off.get("state"),
                "off_replay": off.get("detail_replay"),
            }
        finally:
            await db.close()
    mca_events.reset_pending()
    return {
        "schema": "vmq-continuation-s03-funnel-v1",
        "date": "2026-12-23",
        "task": "vmq-onto-01 continuation on production 2.58.385",
        "mode": "controlled local production handlers + temporary SQLite",
        "network_used": False,
        "external_live": False,
        "real_provider_calls": 0,
        "scenarios": scenarios,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(
        ROOT / "plans/features/vmq-onto-01/evidence/continuation-2.58.385/"
        "probe-funnel.json"))
    args = ap.parse_args()
    payload = asyncio.run(run_probe())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print("VMQ_S03_FUNNEL_PROBE_OK", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
