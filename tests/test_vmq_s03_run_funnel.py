"""VMQ-ONTO-01 S-03 — durable QAN run funnel with honest denominators/replay.

Production handlers (`mca_exploration.emit_influence`, `mca_events.flush_events`,
`mca_events.prune_events`, `StatusService.random_funnel_snapshot`) with
temporary SQLite; no network/LLM/QRNG calls.
"""
from __future__ import annotations

import time

import pytest

from services import mca_events, mca_exploration as mx, mca_gates
from services.database import DatabaseService
from services.status_service import StatusService


@pytest.fixture(autouse=True)
def _clean_event_buffer():
    mca_events.reset_pending()
    yield
    mca_events.reset_pending()


async def _fresh_db(tmp_path, name="s03.db"):
    db = DatabaseService(str(tmp_path / name))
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


@pytest.mark.asyncio
async def test_s03_funnel_counts_denominators_rates_and_outcomes(tmp_path):
    db = await _fresh_db(tmp_path, "s03_counts.db")
    try:
        # 1 suggested only; 1 accepted only; 1 accepted+persisted;
        # 1 explicit silent/not-persisted outcome.
        _run("op-suggested")
        _run("op-accepted", stage=mx.INFLUENCE_STAGE_DECISION,
             decision=True, outcome=mca_events.OUTCOME_SUCCESS)
        _run("op-persisted", stage=mx.INFLUENCE_STAGE_PERSISTED,
             decision=True, persisted=True,
             outcome=mca_events.OUTCOME_SUCCESS)
        _run("op-not-persisted", stage=mx.INFLUENCE_STAGE_NOT_PERSISTED,
             decision=False, persisted=False,
             outcome=mca_events.OUTCOME_SKIPPED, reason="exploration_not_used")
        await mca_events.flush_events(db)
        snap = await mx.random_funnel_snapshot(
            db, chat_id=5, chat_scope_allowed=True)
        assert snap["state"] == "ok" and snap["scope"] == "chat"
        counts = snap["counts"]
        assert counts["runs"] == 4
        assert counts["suggested"] == 4
        assert counts["accepted"] == 2
        assert counts["persisted_or_published"] == 1
        assert counts["not_persisted"] == 1
        assert counts["skipped"] == 1
        assert snap["denominators"]["accepted"] == {
            "numerator": 2, "denominator": 4, "rate": 0.5}
        assert snap["denominators"]["persisted_or_published"] == {
            "numerator": 1, "denominator": 2, "rate": 0.5}
        stages = {row["stage"]: row for row in snap["funnel"]}
        assert stages["suggested"]["count"] == 4
        assert stages["accepted"]["count"] == 2
        assert stages["accepted"]["denominator"] == 4
        assert stages["accepted"]["rate"] == 0.5
        assert stages["persisted_or_published"]["count"] == 1
        assert stages["persisted_or_published"]["denominator"] == 2
        assert stages["persisted_or_published"]["rate"] == 0.5
        assert snap["outcomes"].get("success", 0) >= 1
        assert snap["outcomes"].get("skipped") == 1
        assert snap["detail_replay"]["available"] is True
        assert snap["detail_replay"]["events_count"] == 4
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s03_no_denominator_no_fake_percentage_and_idempotent_run(
        tmp_path):
    db = await _fresh_db(tmp_path, "s03_denom.db")
    try:
        empty = await StatusService.random_funnel_snapshot(
            chat_id=5, chat_scope_allowed=True, db=db)
        assert empty["enabled"] is True
        assert empty["state"] == "no_data"
        assert empty["counts"]["runs"] == 0
        assert empty["denominators"]["accepted"]["rate"] is None
        assert empty["denominators"]["persisted_or_published"]["rate"] is None
        assert all(row["count"] == 0 and row["rate"] is None
                   for row in empty["funnel"])
        assert empty["detail_replay"]["available"] is False
        assert empty["detail_replay"]["reason"] == "no_runs"

        # Duplicate stage event for the same operation_id must not inflate the
        # suggested denominator (flags are per run).
        _run("op-only-suggested")
        _run("op-only-suggested")
        await mca_events.flush_events(db)
        snap = await mx.random_funnel_snapshot(
            db, chat_id=5, chat_scope_allowed=True)
        assert snap["counts"]["runs"] == 1
        assert snap["counts"]["suggested"] == 1
        assert snap["counts"]["accepted"] == 0
        assert snap["denominators"]["accepted"] == {
            "numerator": 0, "denominator": 1, "rate": 0.0}
        # No accepted runs -> persisted denominator 0 -> no percentage.
        assert snap["denominators"]["persisted_or_published"] == {
            "numerator": 0, "denominator": 0, "rate": None}
        cur = await db.db.execute(
            f"SELECT event_count, suggested FROM {mx.RANDOM_FUNNEL_TABLE} "
            "WHERE run_key = ?", ("op-only-suggested",))
        row = await cur.fetchone()
        assert int(row["event_count"]) == 2
        assert int(row["suggested"]) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s03_ttl_prune_keeps_durable_aggregate_but_marks_replay_gone(
        tmp_path, monkeypatch):
    db = await _fresh_db(tmp_path, "s03_ttl.db")
    try:
        _run("op-old", stage=mx.INFLUENCE_STAGE_PERSISTED, decision=True,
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
            "updated_at = ? WHERE run_key = ?", (old, old, old, "op-old"))
        await db.db.commit()
        monkeypatch.setattr(
            mca_gates, "terminal_event_retention_days", lambda: 90)
        removed = await mca_events.prune_events(db)
        assert removed >= 1
        cur = await db.db.execute(
            "SELECT COUNT(*) AS c FROM mca_events WHERE component = 'random' "
            "AND event_name = 'random_uses'")
        assert int((await cur.fetchone())["c"]) == 0
        cur = await db.db.execute(
            f"SELECT run_key, suggested, accepted, persisted_or_published "
            f"FROM {mx.RANDOM_FUNNEL_TABLE}")
        rows = [dict(r) for r in await cur.fetchall()]
        assert len(rows) == 1 and rows[0]["run_key"] == "op-old"
        assert (int(rows[0]["suggested"]), int(rows[0]["accepted"]),
                int(rows[0]["persisted_or_published"])) == (1, 1, 1)
        snap = await mx.random_funnel_snapshot(
            db, chat_id=5, chat_scope_allowed=True, window_days=365,
            now=now)
        assert snap["state"] == "ok"
        assert snap["counts"]["suggested"] == 1
        assert snap["counts"]["accepted"] == 1
        assert snap["counts"]["persisted_or_published"] == 1
        assert snap["denominators"]["accepted"]["rate"] == 1.0
        assert snap["denominators"]["persisted_or_published"]["rate"] == 1.0
        assert snap["detail_replay"]["available"] is False
        assert snap["detail_replay"]["reason"] == (
            "events_expired_after_retention")
        assert snap["detail_replay"]["events_count"] == 0
        assert snap["oldest_run_ts"] == old
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s03_scope_isolation_master_off_and_lightweight_status(
        tmp_path, monkeypatch):
    db = await _fresh_db(tmp_path, "s03_scope.db")
    try:
        _run("op-chat-100", chat_id=100,
             stage=mx.INFLUENCE_STAGE_PERSISTED, decision=True,
             persisted=True, outcome=mca_events.OUTCOME_SUCCESS)
        _run("op-chat-200", chat_id=200)
        await mca_events.flush_events(db)
        own = await mx.random_funnel_snapshot(
            db, chat_id=100, chat_scope_allowed=True)
        assert own["scope"] == "chat" and own["counts"]["runs"] == 1
        assert own["counts"]["persisted_or_published"] == 1
        other = await mx.random_funnel_snapshot(
            db, chat_id=999, chat_scope_allowed=True)
        assert other["state"] == "no_data" and other["counts"]["runs"] == 0
        global_admin = await mx.random_funnel_snapshot(
            db, chat_id=None, is_global_admin=True)
        assert global_admin["scope"] == "global"
        assert global_admin["counts"]["runs"] == 2
        restricted = await mx.random_funnel_snapshot(
            db, chat_id=None, is_global_admin=False)
        assert restricted["scope"] == "restricted"
        assert restricted["state"] == "restricted"
        assert restricted["counts"]["runs"] == 0

        monkeypatch.setattr(mca_gates, "random_uses_enabled", lambda: False)
        off = await StatusService.random_funnel_snapshot(
            chat_id=100, chat_scope_allowed=True, db=db)
        assert off["enabled"] is False and off["state"] == "disabled"
        assert off["detail_replay"]["reason"] == "disabled"

        # Status payload carries funnel; lightweight summary defers heavy read.
        monkeypatch.setattr(mca_gates, "random_uses_enabled", lambda: True)
        from services import mca_random_source as mrs
        svc = mrs.RandomSourceService(db, auto_refill=False)
        monkeypatch.setattr(mrs, "get_service", lambda db=None: svc)
        st = StatusService()
        full = await st.random_source_snapshot(
            chat_id=100, chat_scope_allowed=True, lightweight=False)
        assert full["funnel"]["enabled"] is True
        assert full["funnel"]["counts"]["runs"] == 1
        light = await st.random_source_snapshot(
            chat_id=100, chat_scope_allowed=True, lightweight=True)
        assert light["funnel"]["deferred"] is True
        assert light["funnel"]["scope"] == "chat"
    finally:
        await db.close()
