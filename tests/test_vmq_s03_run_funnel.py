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


@pytest.mark.asyncio
async def test_s03_lifecycle_archive_shape_retains_chat_purpose_trace(tmp_path):
    """Actual record_lifecycle→flush→chat/global/restricted snapshot path.

    Uses the production archive lifecycle payload shape (including the
    verified chat_id/purpose/operation context passed by execution callers),
    never pre-populating synthetic funnel rows."""
    db = await _fresh_db(tmp_path, "s03_lifecycle.db")
    try:
        await mx.record_lifecycle(
            db, "job-archive-1", stage=mx.LIFE_ACCEPTED,
            reason_code="exploration_stored_only", pipeline_run_id="pr-1",
            chat_id=100, purpose=mx.PURPOSE_ARCHIVE_SAMPLE,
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
            reason_code="exploration_not_used", pipeline_run_id="pr-2",
            chat_id=100, purpose=mx.PURPOSE_ARCHIVE_SAMPLE,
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
        assert [(r["run_key"], r["chat_id"], r["purpose"]) for r in rows] == [
            ("draw-archive-op-1", 100, mx.PURPOSE_ARCHIVE_SAMPLE),
            ("draw-archive-op-2", 100, mx.PURPOSE_ARCHIVE_SAMPLE),
        ]
        assert (int(rows[0]["suggested"]), int(rows[0]["accepted"]),
                int(rows[0]["persisted_or_published"])) == (1, 1, 1)
        assert (int(rows[1]["suggested"]), int(rows[1]["accepted"]),
                int(rows[1]["not_persisted"])) == (1, 0, 1)
        cur = await db.db.execute(
            "SELECT chat_id, trace_id, entity_ids FROM mca_events "
            "WHERE event_name = 'random_uses_lifecycle' ORDER BY rowid")
        events = [dict(r) for r in await cur.fetchall()]
        assert len(events) == 2
        assert all(e["chat_id"] == 100 for e in events)
        assert [e["trace_id"] for e in events] == [
            "draw-archive-op-1", "draw-archive-op-2"]
        import json as _json
        assert all(_json.loads(e["entity_ids"]).get("purpose")
                   == mx.PURPOSE_ARCHIVE_SAMPLE and
                   _json.loads(e["entity_ids"]).get("chat_id") == 100
                   for e in events)
        chat = await mx.random_funnel_snapshot(
            db, chat_id=100, chat_scope_allowed=True)
        assert chat["state"] == "ok" and chat["scope"] == "chat"
        assert chat["counts"]["runs"] == 2
        assert chat["counts"]["suggested"] == 2
        assert chat["counts"]["accepted"] == 1
        assert chat["counts"]["persisted_or_published"] == 1
        assert chat["counts"]["not_persisted"] == 1
        assert chat["denominators"]["accepted"] == {
            "numerator": 1, "denominator": 2, "rate": 0.5}
        assert chat["denominators"]["persisted_or_published"] == {
            "numerator": 1, "denominator": 1, "rate": 1.0}
        global_admin = await mx.random_funnel_snapshot(
            db, chat_id=None, is_global_admin=True)
        assert global_admin["scope"] == "global"
        assert global_admin["counts"] == chat["counts"]
        restricted = await mx.random_funnel_snapshot(
            db, chat_id=None, is_global_admin=False)
        assert restricted["scope"] == "restricted"
        assert restricted["counts"]["runs"] == 0
        # No cross-chat leak.
        other_chat = await mx.random_funnel_snapshot(
            db, chat_id=200, chat_scope_allowed=True)
        assert other_chat["state"] == "no_data"
        assert other_chat["counts"]["runs"] == 0
        # Detail replay for chat scope includes the lifecycle events.
        assert chat["detail_replay"]["available"] is True
        assert chat["detail_replay"]["events_count"] == 2
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s03_lifecycle_resolves_context_from_job_payload_when_omitted(
        tmp_path):
    """Older/lifecycle-shaped callers without explicit context still resolve
    verified chat/purpose/operation from the durable task_jobs payload in the
    same flush transaction (no stage-name fallback, no guessed chat)."""
    db = await _fresh_db(tmp_path, "s03_lifecycle_job.db")
    try:
        from services.task_supervisor import TaskJobStore
        import json as _json
        store = TaskJobStore(db)
        job_id = await store.enqueue(
            owner="random.uses", kind=mx.exploration_job_kind(
                mx.PURPOSE_ARCHIVE_SAMPLE),
            coalesce_key="archive:200:run:archive_sample",
            payload=_json.dumps({
                "type": mx.PURPOSE_ARCHIVE_SAMPLE,
                "chat_id": 200,
                "draw_id": "draw-job-arch-1",
                "package_run_id": "pkg-1",
            }), max_attempts=1)
        await mx.record_lifecycle(
            db, job_id, stage=mx.LIFE_ACCEPTED,
            reason_code="exploration_stored_only", pipeline_run_id="pr-3",
            entity={
                "type": mx.PURPOSE_ARCHIVE_SAMPLE,
                "operation_id": "draw-job-arch-1",
                "influence_stage": mx.INFLUENCE_STAGE_PERSISTED,
                "decision_delivered": True,
                "published_or_persisted": True,
                "evidence_count": 1,
                "final": mx.FINAL_STORED_ONLY,
            },
            outcome=mca_events.OUTCOME_SUCCESS)
        await mca_events.flush_events(db)
        cur = await db.db.execute(
            f"SELECT run_key, chat_id, purpose FROM {mx.RANDOM_FUNNEL_TABLE}")
        rows = [dict(r) for r in await cur.fetchall()]
        assert rows == [{"run_key": "draw-job-arch-1", "chat_id": 200,
                         "purpose": mx.PURPOSE_ARCHIVE_SAMPLE}]
        chat = await mx.random_funnel_snapshot(
            db, chat_id=200, chat_scope_allowed=True)
        assert chat["state"] == "ok" and chat["counts"]["runs"] == 1
        assert chat["counts"]["persisted_or_published"] == 1
        other = await mx.random_funnel_snapshot(
            db, chat_id=100, chat_scope_allowed=True)
        assert other["state"] == "no_data" and other["counts"]["runs"] == 0
        assert chat["detail_replay"]["available"] is True
        assert chat["detail_replay"]["events_count"] == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s03_real_archive_job_lifecycle_funnel_chat_scope(tmp_path):
    """End-to-end production archive job handler → lifecycle events → flush →
    chat/global/restricted funnel (verified chat/purpose/operation retained)."""
    from services import mca_random_source as mrs
    db = await _fresh_db(tmp_path, "s03_archive_job.db")

    class _Source:
        async def draw_index(self, n, **kwargs):
            return mrs.DrawResult(
                index=1, source=mrs.MODE_QUANTUM,
                selected_source=mrs.MODE_QUANTUM,
                provider_id=mrs.PROVIDER_ID_ANU,
                provider=mrs.PROVIDER_ID_ANU,
                draw_id="draw-s03-archive-real",
                policy_version=kwargs.get("policy_version"))

    try:
        rows = [
            (-100, 1, "обсуждение старых встреч в октябре", 1696118400),
            (-100, 1, "подробности октябрьской встречи друзей", 1696204800),
            (-100, 1, "обсуждение старых встреч в ноябре", 1698796800),
            (-100, 1, "подробности ноябрьской встречи друзей", 1698883200),
        ]
        for cid, uid, text, ts in rows:
            await db.db.execute(
                "INSERT INTO smart_messages (chat_id, user_id, text, "
                "timestamp) VALUES (?,?,?,?)", (cid, uid, text, ts))
        await db.db.commit()
        selected = await mx._archive_sample_select_and_enqueue(
            db, _Source(), package_run_id="s03-archive-run")
        assert selected.get("status") == "selected", selected
        status = await mx.execute_archive_sample_job(
            db, selected["job_id"], llm=None)
        assert status == "succeeded"
        await mca_events.flush_events(db)
        cur = await db.db.execute(
            f"SELECT run_key, chat_id, purpose, suggested, accepted, "
            f"persisted_or_published FROM {mx.RANDOM_FUNNEL_TABLE}")
        rows_db = [dict(r) for r in await cur.fetchall()]
        assert len(rows_db) == 1
        row = rows_db[0]
        assert row["chat_id"] == -100
        assert row["purpose"] == mx.PURPOSE_ARCHIVE_SAMPLE
        assert row["run_key"] == "draw-s03-archive-real"
        assert (int(row["suggested"]), int(row["accepted"]),
                int(row["persisted_or_published"])) == (1, 1, 1)
        chat = await mx.random_funnel_snapshot(
            db, chat_id=-100, chat_scope_allowed=True)
        assert chat["state"] == "ok" and chat["counts"]["runs"] == 1
        assert chat["counts"]["suggested"] == 1
        assert chat["counts"]["accepted"] == 1
        assert chat["counts"]["persisted_or_published"] == 1
        assert chat["denominators"]["accepted"]["rate"] == 1.0
        assert chat["denominators"]["persisted_or_published"]["rate"] == 1.0
        assert chat["detail_replay"]["available"] is True
        global_admin = await mx.random_funnel_snapshot(
            db, chat_id=None, is_global_admin=True)
        assert global_admin["counts"]["runs"] == 1
        assert global_admin["counts"]["persisted_or_published"] == 1
        restricted = await mx.random_funnel_snapshot(
            db, chat_id=None, is_global_admin=False)
        assert restricted["scope"] == "restricted"
        assert restricted["counts"]["runs"] == 0
        other = await mx.random_funnel_snapshot(
            db, chat_id=-200, chat_scope_allowed=True)
        assert other["state"] == "no_data"
        assert other["counts"]["runs"] == 0
    finally:
        await db.close()
