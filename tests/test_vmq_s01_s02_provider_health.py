"""S-01/S-02 (VMQ-O): honest measured provider health/sample age/probe log
and separated IBM runtime facts (connected/backend/QPU/quota/jobs/queue/pool/
fallback), computed read-only from real DB/events without network probes."""
import json
import time
from unittest.mock import patch

import aiosqlite

import pytest

from services import mca_events, mca_gates
from services import mca_random_source as mrs
from services.database import DatabaseService
from services.status_service import _ReadOnlyDbView
from services.task_supervisor import TaskJobStore


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now


@pytest.fixture
def mem(monkeypatch):
    values = {}

    async def fake(key, chat_id, default):
        return values.get(key, default)

    monkeypatch.setattr(mrs, "_read_memory_setting", fake)
    return values


@pytest.fixture
def cfg(monkeypatch):
    values = {}

    def fake(key, default):
        return values.get(key, default)

    monkeypatch.setattr(mrs, "_hot_setting", fake)
    return values


async def fresh_db(path):
    db = DatabaseService(str(path))
    await db.initialize()
    return db


def make_service(db, *, clock=None):
    return mrs.RandomSourceService(db, auto_refill=False,
                                   clock=clock or FakeClock())


def _ibm_ready(cfg):
    cfg[mrs.SETTING_IBM_KEY] = "ibm-test-key-0123456789abcdef"
    cfg[mrs.SETTING_IBM_CRN] = (
        "crn:v1:bluemix:public:quantum-computing:us-east:a/x:y::")


async def _insert_batch(db, provider, values, *, fp=None, created_at=None):
    return await mrs.RandomStore(db).insert_batch(
        mrs.AnuBatch(values=list(values), data_type="uint16",
                     length=len(values), provider=provider),
        config_fingerprint=fp, created_at=created_at)


def _emit_check(provider, *, healthy, ts, stage="access", blocker=None,
                reason_code=None, latency=25, length=8,
                payload_validated=True, fp="", **extra):
    entity = {
        "healthy": healthy, "persisted": True, "deposited": False,
        "length": length, "latency_ms": latency, "reason": None,
        "config_fp": fp, "payload_validated": payload_validated,
        "cached_response": False,
    }
    entity.update(extra)
    with patch.object(mca_events.time, "time", return_value=float(ts)):
        mca_events.emit_mca_event(
            "random_check",
            outcome="success" if healthy else "failed",
            level="INFO" if healthy else "WARN",
            component="random", provider=provider, stage=stage,
            reason_code=(reason_code or blocker),
            duration_ms=latency, entity_ids=entity)


def _provider(snap, pid):
    return next(p for p in snap["providers"] if p["id"] == pid)


@pytest.mark.asyncio
async def test_s01_health_fresh_stale_unknown_unconfigured_and_probe_log(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "s01.db")
    try:
        now = int(time.time())
        cfg[mrs.SETTING_KEY] = "anu-test-key"
        anu_fp = mrs.key_fingerprint("anu-test-key")
        # LfDR: свежий валидный sample (batch + успешная проверка).
        await _insert_batch(db, mrs.PROVIDER_ID_LFDR, [1, 2, 3, 4],
                            fp="lfdr-public-v1", created_at=now - 5)
        _emit_check(mrs.PROVIDER_ID_LFDR, healthy=True, ts=now - 5,
                    latency=42, length=4, payload_validated=True,
                    fp="lfdr-public-v1")
        _emit_check(mrs.PROVIDER_ID_LFDR, healthy=False, ts=now - 20,
                    latency=15, length=None, payload_validated=False,
                    blocker="validation_failed", stage="parse",
                    fp="lfdr-public-v1")
        # ANU: валидный, но устаревший sample (заведомо старше TTL 60 c).
        await _insert_batch(db, mrs.PROVIDER_ID_ANU, [5, 6, 7],
                            fp=anu_fp, created_at=now - 3600)
        _emit_check(mrs.PROVIDER_ID_ANU, healthy=True, ts=now - 3600,
                    latency=90, length=3, payload_validated=True,
                    fp=anu_fp)
        # IBM: настроен, но никаких проверок/hardware sample не было.
        _ibm_ready(cfg)
        await mca_events.flush_events(db)
        svc = make_service(db)
        snap = await svc.status_snapshot(1)

        lf = _provider(snap, mrs.PROVIDER_ID_LFDR)
        lh = lf["health"]
        assert lh["service_status"] == "healthy", lh
        assert lh["healthy"] is True
        assert lh["last_valid_sample_at"] >= now - 5
        assert lh["sample_age_sec"] is not None and lh["sample_age_sec"] <= 10
        assert lh["response_latency_ms"] == 42
        assert lh["consecutive_failures"] == 0
        assert lh["probe_ttl_seconds"] == mca_gates.random_provider_probe_ttl_seconds()
        assert len(lf["probe_log"]) == 2
        assert lf["probe_log"][0]["payload_validated"] is True
        assert lf["probe_log"][1]["payload_validated"] is False
        assert "config_fp" not in lf["probe_log"][0]
        assert "config_fp" not in lh

        anu = _provider(snap, mrs.PROVIDER_ID_ANU)
        ah = anu["health"]
        assert ah["service_status"] == "stale", ah
        assert ah["healthy"] is False
        assert ah["probe_stale"] is True
        assert ah["last_valid_sample_at"] is not None
        assert ah["sample_age_sec"] >= 3500

        ibm = _provider(snap, mrs.PROVIDER_ID_IBM)
        ih = ibm["health"]
        assert ih["service_status"] == "unknown", ih
        assert ih["healthy"] is False
        assert ih["last_valid_sample_at"] is None
        rt = ibm["ibm_runtime"]
        assert rt["connected"] is None
        assert rt["backend_operational"] is None
        assert rt["last_qpu_job_completed"] is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s01_http_200_validation_failure_is_not_healthy(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "s01_fail.db")
    try:
        now = int(time.time())
        cfg[mrs.SETTING_KEY] = "anu-test-key"
        anu_fp = mrs.key_fingerprint("anu-test-key")
        _emit_check(mrs.PROVIDER_ID_ANU, healthy=False, ts=now,
                    latency=20, length=None, payload_validated=False,
                    blocker="validation_failed", stage="parse",
                    http_status=200, fp=anu_fp)
        await mca_events.flush_events(db)
        snap = await make_service(db).status_snapshot(1)
        ah = _provider(snap, mrs.PROVIDER_ID_ANU)["health"]
        assert ah["healthy"] is False
        assert ah["service_status"] == "unavailable", ah
        assert ah["last_error_code"] == "validation_failed"
        assert ah["active_failure"] is True
        assert ah["active_error_code"] == "validation_failed"
        assert ah["last_failure_at"] is not None
        assert ah["consecutive_failures"] == 1
        # HTTP 200 сам по себе не даёт healthy и валидного sample.
        assert ah["last_valid_sample_at"] is None
        plog = _provider(snap, mrs.PROVIDER_ID_ANU)["probe_log"]
        assert plog[0]["payload_validated"] is False
        assert plog[0]["http_status"] == 200
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s02_ibm_runtime_separates_access_check_from_hardware_sample(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "s02.db")
    try:
        now = int(time.time())
        _ibm_ready(cfg)
        cfg[mrs.SETTING_FALLBACK_ORDER] = ["anu", "lfdr"]
        ibm_fp = mrs.key_fingerprint("|".join((
            cfg[mrs.SETTING_IBM_KEY], cfg[mrs.SETTING_IBM_CRN],
            mrs.IBM_INSTANCE_DEFAULT, mrs.IBM_REGION_DEFAULT,
            mrs.IBM_CHANNEL)))
        _emit_check(
            mrs.PROVIDER_ID_IBM, healthy=True, ts=now - 2,
            latency=77, length=None, payload_validated=None,
            fp=ibm_fp, selected_backend="ibm_hw_1",
            queue={"pending_jobs": 3},
            queues={"ibm_hw_1": 3, "ibm_hw_2": 0})
        await mca_events.flush_events(db)
        svc = make_service(db)
        snap0 = await svc.status_snapshot(1)
        ibm0 = _provider(snap0, mrs.PROVIDER_ID_IBM)
        rt0 = ibm0["ibm_runtime"]
        # Read-only access check подтверждает connected/backend, но НЕ
        # является последним hardware sample.
        assert rt0["connected"] is True
        assert rt0["backend_operational"] is True
        assert rt0["selected_backend"] == "ibm_hw_1"
        assert rt0["queues"] == {"ibm_hw_1": 3, "ibm_hw_2": 0}
        assert rt0["selected_queue"] == 3
        assert rt0["last_qpu_job_completed"] is None
        assert rt0["last_qpu_job_completed_at"] is None
        assert ibm0["health"]["last_valid_sample_at"] is None
        assert ibm0["health"]["service_status"] == "unknown"
        assert "quota" in rt0 and "pool" in rt0 and "fallback" in rt0

        # Завершённый проверенный QPU job (измеренные биты в отдельном пуле)
        # становится hardware sample; late_to_pool виден отдельно.
        bits = []
        for value in (0x1234, 0xABCD):
            bits.extend(int(b) for b in f"{value:016b}")
        measured_at = now - 5
        await mrs.RandomStore(db).insert_batch(
            mrs.AnuBatch(values=[0x1234, 0xABCD], data_type="uint16",
                         length=2, provider=mrs.PROVIDER_ID_IBM,
                         provenance={"job_id": "IBM-S02-1",
                                     "backend": "ibm_hw_1",
                                     "submitted_at": measured_at - 10,
                                     "completed_at": measured_at,
                                     "late_to_pool": True},
                         bits=bits),
            config_fingerprint=ibm_fp,
            external_ref=mrs._ibm_external_ref(
                {"job_id": "IBM-S02-1", "backend": "ibm_hw_1",
                 "completed_at": measured_at}))
        snap = await svc.status_snapshot(1)
        ibm = _provider(snap, mrs.PROVIDER_ID_IBM)
        rt = ibm["ibm_runtime"]
        assert rt["last_qpu_job_completed"] is True
        assert rt["last_qpu_job_completed_at"] == measured_at
        assert rt["pool"]["bits_ready"] == 32
        assert rt["pool"]["late_to_pool_pools"] == 1
        assert rt["pool"]["pools"] == 1
        assert rt["rates"]["late_to_pool"] == 1.0
        assert rt["quota"]["daily_jobs_used"] == 0
        assert rt["quota"]["daily_jobs_limit"] is not None
        assert rt["fallback"]["order"] == ["ibm_quantum", "anu", "lfdr"]
        assert ibm["health"]["last_valid_sample_at"] == measured_at
        # Свежий hardware sample (5 c < TTL 300 c) -> healthy.
        assert ibm["health"]["service_status"] == "healthy", ibm["health"]
        # Секреты и fingerprint не попадают в новые публичные блоки
        # (история `last_check` сохраняет собственный прежний контракт).
        blob = repr(snap)
        assert cfg[mrs.SETTING_IBM_KEY] not in blob
        assert cfg[mrs.SETTING_IBM_CRN] not in blob
        assert ibm_fp not in repr(ibm["health"])
        assert ibm_fp not in repr(ibm["probe_log"])
        assert ibm_fp not in repr(rt)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_status_snapshot_never_triggers_provider_http(tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "s01_noprobe.db")
    try:
        cfg[mrs.SETTING_KEY] = "anu-test-key"
        _ibm_ready(cfg)
        calls = []

        def fake_http(*args, **kwargs):
            calls.append((args, kwargs))
            raise AssertionError("status_snapshot must not call provider HTTP")

        svc = make_service(db)
        svc.set_lfdr_client(mrs.LfdrClient(http_get=fake_http,
                                           min_interval=0.0,
                                           clock=lambda: 0.0))
        snap = await svc.status_snapshot(1)
        assert calls == []
        assert len(snap["providers"]) == 3
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s01_healthy_provider_with_historical_failure_has_no_active_error(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "s01_hist.db")
    try:
        now = int(time.time())
        cfg[mrs.SETTING_KEY] = "anu-test-key"
        anu_fp = mrs.key_fingerprint("anu-test-key")
        failed_at = now - 20
        healthy_at = now - 5
        await _insert_batch(db, mrs.PROVIDER_ID_ANU, [5, 6, 7],
                            fp=anu_fp, created_at=healthy_at)
        _emit_check(mrs.PROVIDER_ID_ANU, healthy=False, ts=failed_at,
                    latency=15, length=None, payload_validated=False,
                    blocker="validation_failed", stage="parse",
                    fp=anu_fp)
        _emit_check(mrs.PROVIDER_ID_ANU, healthy=True, ts=healthy_at,
                    latency=90, length=3, payload_validated=True,
                    fp=anu_fp)
        await mca_events.flush_events(db)
        snap = await make_service(db).status_snapshot(1)
        ah = _provider(snap, mrs.PROVIDER_ID_ANU)["health"]
        assert ah["service_status"] == "healthy", ah
        assert ah["healthy"] is True
        assert ah["active_failure"] is False
        assert ah["active_error_code"] is None
        # Historical failure remains available separately, not as active error.
        assert ah["last_error_code"] == "validation_failed"
        assert ah["last_failure_at"] == failed_at
        assert ah["consecutive_failures"] == 0
        # F2: health snapshot does not duplicate pool units in bytes.
        assert "bytes_ready" not in ah
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s01_unconfigured_and_unprobed_have_no_invented_circuit_or_failures(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "s01_unconf.db")
    try:
        svc = make_service(db)
        snap = await svc.status_snapshot(1)
        for pid in (mrs.PROVIDER_ID_IBM, mrs.PROVIDER_ID_ANU,
                    mrs.PROVIDER_ID_LFDR):
            h = _provider(snap, pid)["health"]
            assert h["circuit_state"] is None, (pid, h)
            assert h["consecutive_failures"] is None, (pid, h)
            assert h["active_failure"] is False, (pid, h)
            assert h["active_error_code"] is None, (pid, h)
        _ibm_ready(cfg)
        snap2 = await svc.status_snapshot(1)
        ih = _provider(snap2, mrs.PROVIDER_ID_IBM)["health"]
        assert ih["service_status"] == "unknown", ih
        assert ih["circuit_state"] is None, ih
        assert ih["consecutive_failures"] is None, ih
        assert ih["last_error_code"] is None, ih
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_s02_ibm_runtime_uses_supplied_readonly_db_connection(
        tmp_path, cfg, mem):
    main = await fresh_db(tmp_path / "s02_main.db")
    alt_path = tmp_path / "s02_alt.db"
    alt = await fresh_db(alt_path)
    ro_conn = None
    try:
        store = TaskJobStore(alt)
        expired_id = await store.enqueue(
            owner=mrs.IBM_JOB_OWNER, kind=mrs.IBM_JOB_KIND,
            coalesce_key="random.ibm.active.0",
            payload=json.dumps({"probe": True}))
        await store.save_checkpoint(
            expired_id,
            cursor_token=json.dumps({
                "job": "IBM-ALT-EXPIRED", "state": "submitted"}),
            processed=0)
        await store.finish(expired_id, status="failed",
                           reason_code="expired", recovery=True)
        done_id = await store.enqueue(
            owner=mrs.IBM_JOB_OWNER, kind=mrs.IBM_JOB_KIND,
            coalesce_key="random.ibm.active.1",
            payload=json.dumps({"probe": True}))
        await store.finish(done_id, status="completed",
                           result_ref=json.dumps({"usage": 7.5}))
        await alt.close()
        ro_conn = await aiosqlite.connect(str(alt_path))
        ro_conn.row_factory = aiosqlite.Row
        await ro_conn.execute("PRAGMA query_only = ON")
        ro_view = _ReadOnlyDbView(ro_conn)
        snap = await make_service(main).status_snapshot(1, db=ro_view)
        rt = _provider(snap, mrs.PROVIDER_ID_IBM)["ibm_runtime"]
        assert rt["inflight_jobs"] == 1, rt
        assert rt["active_job"] is not None
        assert rt["active_job"]["ibm_job_id"] == "IBM-ALT-EXPIRED"
        assert rt["quota"]["daily_jobs_used"] == 2
        assert rt["quota"]["daily_qpu_seconds_used"] == 7.5
        assert {j["job_id"] for j in rt["jobs"]} == {expired_id, done_id}
    finally:
        if ro_conn is not None:
            await ro_conn.close()
        await main.close()
