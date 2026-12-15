"""SYS-WATCHDOG-INCIDENT-RECONCILE-01 — retention-safe incident reconciliation.

Covers:
* retention prune archives minimal final task outcome into active incident
  links before deleting terminal task_jobs rows (no second history store);
* reconcile closes only on verified terminal evidence (live row or preserved
  archive) and survives restart;
* non-terminal interrupted / unknown missing records keep incidents active
  with a concrete persisted reason;
* schema v65 additive/idempotent migration and fail-safe pruning.

TEST-LIFECYCLE: CONTRACT/REGRESSION (SYS-WATCHDOG-INCIDENT-RECONCILE-01)
R17: identifiers/codes/numbers only.
"""
import json
import time

import pytest

import services.database as dbmod
from services import mca_events as me
from services import mca_gates
from services import mca_incidents as inc
from services import mca_trace as mt
from services.database import DatabaseService
from services.task_supervisor import (JOB_COMPLETED, JOB_FAILED,
                                      JOB_INTERRUPTED, TaskJobStore)


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch, tmp_path):
    monkeypatch.setattr(dbmod, "_LOCK_BACKOFF", 0.0)
    monkeypatch.setenv("MCA_TELEMETRY_SPOOL_PATH",
                       str(tmp_path / "spool.jsonl"))
    me.reset_pending()
    mt.reset_sequences()
    yield
    me.reset_pending()
    mt.reset_sequences()


async def _db(tmp_path, name="incident_reconcile.db"):
    d = DatabaseService(str(tmp_path / name))
    await d.initialize()
    return d


async def _incident(db, *, job_id: str, pipeline_type: str = "qnd.test",
                    kind: str = "test.job") -> dict:
    result = await inc.open_or_update(
        db, process_id="watchdog.jobs", pipeline_type=pipeline_type,
        stage="takeover", reason_code="worker_lost",
        severity=inc.SEVERITY_ERROR, job_id=job_id, kind=kind,
        title=f"job {job_id}: worker_lost")
    assert result and result["status"] in ("created", "updated", "reopened")
    return result


async def _row(db, incident_id: str) -> dict:
    cursor = await db.db.execute(
        "SELECT * FROM mca_incidents WHERE incident_id = ?", (incident_id,))
    return dict(await cursor.fetchone())


async def _job(db, *, status: str, finished_at=None, reason_code=None,
               error_code=None, owner="qnd.test", kind="test.job") -> str:
    store = TaskJobStore(db)
    jid = await store.enqueue(owner=owner, kind=kind)
    await db.db.execute(
        "UPDATE task_jobs SET status = ?, reason_code = ?, error_code = ?, "
        "finished_at = ?, updated_at = ? WHERE job_id = ?",
        (status, reason_code, error_code, finished_at, int(time.time()), jid))
    await db.db.commit()
    return jid


@pytest.mark.asyncio
async def test_prune_archives_terminal_outcome_and_reconcile_after_delete(
        tmp_path):
    db = await _db(tmp_path)
    try:
        store = TaskJobStore(db)
        jid = await _job(db, status=JOB_COMPLETED, finished_at=1,
                         reason_code="done", error_code=None)
        other = await _job(db, status=JOB_COMPLETED, finished_at=1)
        created = await _incident(db, job_id=jid)
        incident_id = created["incident_id"]

        pruned = await store.prune(terminal_retention_seconds=1)
        assert pruned == 2
        assert await store.get(jid) is None
        assert await store.get(other) is None

        # Minimal final outcome is preserved on the active incident link.
        row = await _row(db, incident_id)
        evidence = json.loads(row["job_evidence_json"])
        rec = evidence["jobs"][jid]
        assert rec["status"] == JOB_COMPLETED
        assert rec["reason_code"] == "done"
        assert rec["finished_at"] == 1
        assert "archived_at" in rec
        assert "payload" not in rec and "result_ref" not in rec
        assert row["resolved_at"] is None

        # The task row is gone, yet reconcile uses the preserved evidence.
        result = await inc.reconcile_linked_incidents(
            db, store, process_id="watchdog.jobs")
        assert result["checked"] == 1
        assert result["resolved"] == 1
        assert result["inconclusive"] == 0
        row = await _row(db, incident_id)
        assert row["resolved_at"] is not None
        assert "jobs_terminal" in row["resolution_evidence"]
        assert "archived=1" in row["resolution_evidence"]
        assert await inc.active_incidents(db) == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_archived_reconcile_survives_restart(tmp_path):
    path = tmp_path / "restart.db"
    db = DatabaseService(str(path))
    await db.initialize()
    try:
        jid = await _job(db, status=JOB_COMPLETED, finished_at=1)
        created = await _incident(db, job_id=jid)
        incident_id = created["incident_id"]
        assert await TaskJobStore(db).prune(
            terminal_retention_seconds=1) == 1
    finally:
        await db.close()

    db2 = DatabaseService(str(path))
    await db2.initialize()
    try:
        store = TaskJobStore(db2)
        result = await inc.reconcile_linked_incidents(
            db2, store, process_id="watchdog.jobs")
        assert result["resolved"] == 1
        row = await _row(db2, incident_id)
        assert row["resolved_at"] is not None
        assert "archived=1" in row["resolution_evidence"]
    finally:
        await db2.close()


@pytest.mark.asyncio
async def test_paused_final_outcome_resolves_without_faking_success(tmp_path):
    db = await _db(tmp_path)
    try:
        store = TaskJobStore(db)
        jid = await _job(db, status="paused", finished_at=1796837410,
                         reason_code="topic_consolidation_partial")
        created = await _incident(db, job_id=jid, pipeline_type="lp11b",
                                  kind="memory.topics.consolidate")
        result = await inc.reconcile_linked_incidents(
            db, store, process_id="watchdog.jobs")
        assert result["resolved"] == 1
        row = await _row(db, created["incident_id"])
        assert "=paused" in row["resolution_evidence"]
        evidence = json.loads(row["job_evidence_json"])
        assert evidence["jobs"][jid]["status"] == "paused"
        assert evidence["jobs"][jid]["reason_code"] == (
            "topic_consolidation_partial")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_interrupted_without_finish_stays_open_with_reason(tmp_path):
    db = await _db(tmp_path)
    try:
        store = TaskJobStore(db)
        jid = await _job(db, status=JOB_INTERRUPTED, finished_at=None,
                         reason_code="checkpoint_missing")
        created = await _incident(db, job_id=jid)
        incident_id = created["incident_id"]
        result = await inc.reconcile_linked_incidents(
            db, store, process_id="watchdog.jobs")
        assert result["resolved"] == 0
        assert result["pending"] == 1
        assert result["inconclusive"] == 0
        assert "not_terminal:" in result["reasons"][incident_id]
        assert "checkpoint_missing" in result["reasons"][incident_id]
        row = await _row(db, incident_id)
        assert row["resolved_at"] is None
        reason = json.loads(row["job_evidence_json"])["reason"]
        assert "not_terminal:" in reason
        active = await inc.active_incidents(db)
        assert active[0]["reconcile_reason"] == reason
        # A parked interrupted row is not pruned by retention.
        assert await store.get(jid) is not None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_missing_job_without_archive_stays_open_with_reason(tmp_path):
    db = await _db(tmp_path)
    try:
        store = TaskJobStore(db)
        created = await _incident(db, job_id="no_such_job")
        incident_id = created["incident_id"]
        result = await inc.reconcile_linked_incidents(
            db, store, process_id="watchdog.jobs")
        assert result["inconclusive"] == 1
        assert result["resolved"] == 0
        assert "missing_job_record:" in result["reasons"][incident_id]
        row = await _row(db, incident_id)
        assert row["resolved_at"] is None
        reason = json.loads(row["job_evidence_json"])["reason"]
        assert "missing_job_record:" in reason
        active = await inc.active_incidents(db)
        assert len(active) == 1
        assert active[0]["reconcile_reason"] == reason
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_resolved_incident_history_not_rewritten_by_prune(tmp_path):
    db = await _db(tmp_path)
    try:
        store = TaskJobStore(db)
        jid = await _job(db, status=JOB_FAILED, finished_at=1,
                         reason_code="old")
        created = await _incident(db, job_id=jid)
        incident_id = created["incident_id"]
        assert await inc.resolve(db, incident_id,
                                 evidence="verified manual") is True
        before = await _row(db, incident_id)
        assert await store.prune(terminal_retention_seconds=1) == 1
        after = await _row(db, incident_id)
        assert after["resolved_at"] == before["resolved_at"]
        assert after["resolution_evidence"] == "verified manual"
        assert after["job_evidence_json"] == before["job_evidence_json"]
        assert after["updated_at"] == before["updated_at"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_prune_fails_safe_when_archive_write_fails(tmp_path,
                                                        monkeypatch):
    db = await _db(tmp_path)
    try:
        store = TaskJobStore(db)
        jid = await _job(db, status=JOB_COMPLETED, finished_at=1)
        await _incident(db, job_id=jid)

        async def _boom(*_a, **_kw):
            raise RuntimeError("archive unavailable")

        monkeypatch.setattr(inc, "archive_terminal_jobs", _boom)
        with pytest.raises(RuntimeError, match="archive unavailable"):
            await store.prune(terminal_retention_seconds=1)
        # Transaction rolled back: the terminal job row was not deleted.
        assert await store.get(jid) is not None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_schema_v65_additive_and_idempotent(tmp_path):
    path = str(tmp_path / "v65.db")
    service = DatabaseService(path)
    await service.initialize()
    try:
        steps = {s.version: s.name
                 for s in DatabaseService.migration_steps()}
        assert steps.get(65) == "incident_job_evidence_v65"
        cols = {str(r["name"]) for r in await (await service.db.execute(
            "PRAGMA table_info(mca_incidents)")).fetchall()}
        assert "job_evidence_json" in cols

        # Simulate a v64 incident table without the additive column.
        await service.db.execute(
            "ALTER TABLE mca_incidents DROP COLUMN job_evidence_json")
        now = int(time.time())
        await service.db.execute(
            "INSERT INTO mca_incidents (incident_id, fingerprint, process_id, "
            "pipeline_type, stage, severity, title, first_ts, last_ts, "
            "repeat_count, jobs_json, chats_json, fallback_used, created_at, "
            "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("inc_old", "fp", "watchdog.jobs", "qnd.test", "takeover",
             "ERROR", "old", now, now, 1, "[]", "[]", 0, now, now))
        await service.db.commit()
        await service._migrate_incident_job_evidence_v65()
        await service._migrate_incident_job_evidence_v65()
        cols = {str(r["name"]) for r in await (await service.db.execute(
            "PRAGMA table_info(mca_incidents)")).fetchall()}
        assert "job_evidence_json" in cols
        row = await _row(service, "inc_old")
        assert row["title"] == "old"
        assert row["job_evidence_json"] is None
    finally:
        await service.close()
