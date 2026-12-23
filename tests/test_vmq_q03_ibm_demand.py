"""VMQ Q-03/Q-02: IBM on-demand-first decision and selection-aware fallback.

Controlled local provider adapter (no network / no paid QPU job):
  * primary=IBM automatically records `not_submitted` with the real reason
    (unconfigured/auth/limits) on each eligible draw;
  * a rational attempt schedules ONE new real QPU job through the existing
    background refill/TaskSupervisor path (`attempted_fresh`) without
    blocking the draw;
  * an already active IBM job is joined (`joined_inflight`), never duplicated;
  * successful IBM refill emits `job_submitted` + `job_id` in existing
    `random_batch`, without secrets;
  * `random_fallback` carries persisted selected/effective provider and the
    effective fallback order (Q-02).
"""
import asyncio
import json

import pytest

from services import mca_random_source as mrs
from services.database import DatabaseService
from services.task_supervisor import TaskJobStore, reset_task_supervisor


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)


class FakeIbmClient:
    """Pinned stub proving adapter availability; never calls QPU."""

    def __init__(self):
        self.available_flag = True
        self.calls = []

    def available(self):
        return self.available_flag

    def status(self):
        return {"fails": 0, "circuit_open_until": 0.0,
                "last_error": None, "last_success_at": None,
                "last_failure_at": None}

    async def fetch(self, **kwargs):  # pragma: no cover - not used directly
        self.calls.append(kwargs)
        raise AssertionError("unexpected direct IBM fetch in demand test")


@pytest.fixture
def cfg(monkeypatch):
    values = {}

    def fake(key, default):
        return values.get(key, default)

    monkeypatch.setattr(mrs, "_hot_setting", fake)
    return values


@pytest.fixture
def mem(monkeypatch):
    values = {}

    async def fake(key, chat_id, default):
        return values.get(key, default)

    monkeypatch.setattr(mrs, "_read_memory_setting", fake)
    return values


@pytest.fixture
def events(monkeypatch):
    captured = []

    def fake_emit(event_name, *, outcome, **fields):
        captured.append({"event_name": event_name, "outcome": outcome,
                         **fields})
        return {}

    monkeypatch.setattr(mrs.mca_events, "emit_mca_event", fake_emit)
    return captured


@pytest.fixture(autouse=True)
def _reset_supervisor():
    reset_task_supervisor()
    yield
    reset_task_supervisor()


async def _fresh_db(tmp_path, name="q03.db"):
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


def _ibm_ready(cfg):
    cfg[mrs.SETTING_IBM_KEY] = "ibm-test-key-0123456789abcdef"
    cfg[mrs.SETTING_IBM_CRN] = (
        "crn:v1:bluemix:public:quantum-computing:us-east:a/x:y::")
    cfg[mrs.SETTING_IBM_INSTANCE] = "open-instance"


def _demand_events(events):
    return [e for e in events if e["event_name"] == "random_ibm_demand"]


def _decisions(events):
    return [e.get("entity_ids", {}).get("decision")
            for e in _demand_events(events)]


async def _task_count(db):
    cur = await db.db.execute("SELECT COUNT(*) FROM task_jobs")
    return int((await cur.fetchone())[0])


@pytest.mark.asyncio
async def test_q03_unconfigured_records_not_submitted_without_job(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path)
    try:
        svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
        await svc.draw_index(3, chat_id=7, purpose="nostalgia_schedule")
        _ibm_demand = _demand_events(events)
        assert len(_ibm_demand) == 1
        entity = _ibm_demand[0]["entity_ids"]
        assert entity["decision"] == "not_submitted"
        assert entity["reason"] == "provider_unconfigured"
        assert entity["purpose"] == "nostalgia_schedule"
        assert entity["effective_order"] == ["ibm_quantum", "anu", "lfdr"]
        assert await _task_count(db) == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q03_auth_blocked_records_not_submitted_reason(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path)
    try:
        _ibm_ready(cfg)
        svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
        svc.set_ibm_client(FakeIbmClient())
        svc._note_ibm_failure("auth_failed", stage="permission")
        await svc.draw_index(3, chat_id=1, purpose="initiative_schedule")
        _ibm_demand = _demand_events(events)
        assert len(_ibm_demand) == 1
        entity = _ibm_demand[0]["entity_ids"]
        assert entity["decision"] == "not_submitted"
        assert entity["reason"] == "auth_failed"
        assert await _task_count(db) == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q03_daily_limit_records_not_submitted_reason(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path)
    try:
        _ibm_ready(cfg)
        cfg[mrs.SETTING_IBM_MAX_JOBS_PER_DAY] = 0
        svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
        svc.set_ibm_client(FakeIbmClient())
        await svc.draw_index(3, chat_id=1, purpose="initiative_schedule")
        entity = _demand_events(events)[-1]["entity_ids"]
        assert entity["decision"] == "not_submitted"
        assert entity["reason"] == "daily_job_limit"
        assert await _task_count(db) == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q03_attempted_fresh_schedules_one_nonblocking_job(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path)
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = True
        svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
        svc.set_ibm_client(FakeIbmClient())
        gate = asyncio.Event()
        started = asyncio.Event()
        calls = []

        async def fake_refill(*, force=False, demand=None):
            calls.append({"force": force, "demand": dict(demand or {})})
            started.set()
            await gate.wait()
            return {"status": "ok"}

        svc.refill_if_needed = fake_refill
        draw = await svc.draw_index(3, chat_id=11,
                                    purpose="nostalgia_schedule")
        assert draw.index is not None
        await asyncio.wait_for(started.wait(), timeout=1.0)
        assert len(calls) == 1
        assert calls[0]["force"] is True
        assert calls[0]["demand"]["purpose"] == "nostalgia_schedule"
        assert calls[0]["demand"]["chat_id"] == 11
        entity = _demand_events(events)[-1]["entity_ids"]
        assert entity["decision"] == "attempted_fresh"
        assert entity["pool_ready"] == 0
        # Draw did not wait for the QPU job.
        assert not gate.is_set()
        gate.set()
        await asyncio.wait_for(svc._refill_task, timeout=1.0)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q03_active_job_is_joined_without_new_submit(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path)
    try:
        _ibm_ready(cfg)
        svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
        svc.set_ibm_client(FakeIbmClient())
        store = TaskJobStore(db)
        job_id = await store.enqueue(
            owner=mrs.IBM_JOB_OWNER, kind=mrs.IBM_JOB_KIND,
            coalesce_key="random.ibm.active.0",
            payload=json.dumps({"probe": True}))
        await store.mark_running(job_id)
        await store.save_checkpoint(
            job_id,
            cursor_token=json.dumps({
                "job": "IBM-ACTIVE-1", "state": "submitted",
                "shots": 256, "qubits": 16,
                "submitted_at": 1000, "values": 1024,
                "purpose": "refill",
                "config_fp": svc._ibm_config_fingerprint(),
            }),
            processed=0)
        await svc.draw_index(3, chat_id=2, purpose="initiative_schedule")
        entity = _demand_events(events)[-1]["entity_ids"]
        assert entity["decision"] == "joined_inflight"
        assert entity["reason"] == "job_in_progress"
        assert entity["job_id"] == "IBM-ACTIVE-1"
        assert entity["task_job_id"] == job_id
        assert await _task_count(db) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q03_job_submitted_event_and_safe_batch_provenance(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path)
    try:
        _ibm_ready(cfg)
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        svc.set_ibm_client(FakeIbmClient())

        async def fake_fetch_batch(key, *, manual, provider, deposit=None,
                                   on_submitted=None):
            if on_submitted is not None:
                on_submitted({"job_id": "IBM-JOB-9",
                              "backend": "ibm_hw"})
            return mrs.AnuBatch(
                values=[1, 2, 3, 4], data_type="uint16", length=4,
                provider=provider,
                provenance={"job_id": "IBM-JOB-9", "backend": "ibm_hw",
                            "batch_id": "batch-9", "plan": "Open",
                            "usage_seconds": 1.0})

        svc._fetch_batch = fake_fetch_batch
        result = await svc._do_ibm_refill(demand={
            "chat_id": 3, "purpose": "deep_sleep", "requested_at": 1001,
            "pool_ready": 0, "effective_order": ["ibm_quantum"]})
        assert result["ok"] is True
        demand = _demand_events(events)
        assert [e["entity_ids"]["decision"] for e in demand] == [
            "job_submitted"]
        assert demand[0]["entity_ids"]["job_id"] == "IBM-JOB-9"
        assert demand[0]["entity_ids"]["origin"] == "on_demand"
        batch = [e for e in events if e["event_name"] == "random_batch"]
        assert batch and batch[-1]["outcome"] == "success"
        assert batch[-1]["entity_ids"]["job_id"] == "IBM-JOB-9"
        blob = json.dumps(events, ensure_ascii=False)
        assert "ibm-test-key" not in blob
        assert "crn:v1:" not in blob
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q02_stale_quarantined_stock_reports_stale_reason(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path)
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
        cfg[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        cfg[mrs.SETTING_KEY] = "anu-new-key"
        mem[mrs.SETTING_FALLBACK] = True
        store = mrs.RandomStore(db)
        await store.insert_batch(
            mrs.AnuBatch(values=[1, 2, 3], data_type="uint16", length=3,
                         provider=mrs.PROVIDER_ID_ANU),
            config_fingerprint=mrs.key_fingerprint("anu-old-key"))
        await store.insert_batch(
            mrs.AnuBatch(values=[4, 5, 6], data_type="uint16", length=3,
                         provider=mrs.PROVIDER_ID_LFDR),
            config_fingerprint=None)
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        snap = await svc.status_snapshot(1)
        assert snap["effective_provider"] == "lfdr"
        assert snap["skip_reasons"] == [
            {"provider": "anu", "reason": "stale_config"}]
        draw = await svc.draw_index(2, chat_id=1, purpose="nostalgia_schedule")
        assert draw.provider_id == "lfdr"
        assert draw.fallback_reason == "stale_config"
        fallback = [e for e in events if e["event_name"] == "random_fallback"]
        assert fallback[-1]["entity_ids"]["skip_reasons"] == [
            {"provider": "anu", "reason": "stale_config"}]
        assert fallback[-1]["entity_ids"]["effective_provider"] == "lfdr"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q02_fallback_event_carries_selected_effective_and_order(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path)
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "ibm_quantum"
        cfg[mrs.SETTING_FALLBACK_ORDER] = ["anu", "lfdr"]
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        mem[mrs.SETTING_SOURCE] = "quantum"
        mem[mrs.SETTING_FALLBACK] = True
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        await svc.draw_index(3, chat_id=5, purpose="nostalgia_schedule")
        fallback = [e for e in events if e["event_name"] == "random_fallback"]
        assert len(fallback) == 1
        entity = fallback[0]["entity_ids"]
        assert entity["blocker"]
        assert entity["selected_source"] == "quantum"
        assert entity["effective_source"] == "pseudorandom"
        assert entity["primary_provider"] == "ibm_quantum"
        assert entity["effective_order"] == ["ibm_quantum", "anu", "lfdr"]
        assert entity["fallback_order"] == ["anu", "lfdr"]
        assert entity["fallback_order_mode"] == "manual"
        assert "effective_provider" in entity
    finally:
        await db.close()
