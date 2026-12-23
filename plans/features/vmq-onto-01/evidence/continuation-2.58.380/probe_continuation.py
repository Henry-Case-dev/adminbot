"""Controlled local probe for VMQ-ONTO-01 continuation slice (Q-02/Q-03).

Produces sanitized, deterministic evidence JSON without network, real paid
QPU jobs, real credentials or production writes:
  * vmq-q0-ibm/demand-first-events.json  (Q-03)
  * vmq-q0/failover-matrix.json          (Q-02)

Run from the repository root with the project venv:
  python plans/features/vmq-onto-01/evidence/continuation-2.58.380/probe_continuation.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import mca_events  # noqa: E402
from services import mca_random_source as mrs  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.task_supervisor import TaskJobStore, reset_task_supervisor  # noqa: E402

EVIDENCE_DIR = Path(__file__).resolve().parent


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now


class FakeIbmClient:
    def available(self):
        return True

    def status(self):
        return {"fails": 0, "circuit_open_until": 0.0,
                "last_error": None, "last_success_at": None,
                "last_failure_at": None}

    async def fetch(self, **kwargs):  # pragma: no cover - never called
        raise AssertionError("unexpected direct IBM fetch in probe")


def _event_view(ev: dict | None) -> dict | None:
    if not ev:
        return None
    out = {k: ev[k] for k in (
        "event_name", "outcome", "level", "component", "stage",
        "reason_code", "provider", "chat_id") if ev.get(k) is not None}
    raw = ev.get("entity_ids")
    if raw:
        try:
            out["entity_ids"] = json.loads(raw)
        except Exception:
            out["entity_ids"] = raw
    return out


class Capture:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self._orig_emit = None

    def __enter__(self):
        self._orig_emit = mrs.mca_events.emit_mca_event

        def fake_emit(event_name, *, outcome, **fields):
            built = mca_events.build_event(
                event_name, outcome=outcome, **fields)
            if built:
                self.events.append(built)
            return built or {}

        mrs.mca_events.emit_mca_event = fake_emit
        return self

    def __exit__(self, *_exc):
        mrs.mca_events.emit_mca_event = self._orig_emit
        return False

    def filtered(self, *names):
        return [_event_view(e) for e in self.events
                if e.get("event_name") in names]


async def _fresh_db(tmpdir: str, name: str):
    db = DatabaseService(str(Path(tmpdir) / name))
    await db.initialize()
    return db


def _install_settings():
    orig_hot = mrs._hot_setting
    orig_mem = mrs._read_memory_setting
    hot: dict = {}
    mem: dict = {}

    def fake_hot(key, default):
        return hot.get(key, default)

    async def fake_mem(key, chat_id, default):
        return mem.get(key, default)

    mrs._hot_setting = fake_hot
    mrs._read_memory_setting = fake_mem
    return hot, mem, (orig_hot, orig_mem)


def _restore_settings(orig):
    mrs._hot_setting, mrs._read_memory_setting = orig


def _ibm_ready(hot: dict) -> None:
    hot[mrs.SETTING_IBM_KEY] = "test-not-real-ibm-key-0123456789"
    hot[mrs.SETTING_IBM_CRN] = (
        "crn:v1:bluemix:public:quantum-computing:us-east:a/b:c::")
    hot[mrs.SETTING_IBM_INSTANCE] = "open-instance"


def _ok_uint16(length: int):
    return (200, {},
            '{"success": true, "type": "uint16", "length": %d, "data": %s}'
            % (length, list(range(length))))


def _ok_lfdr(length: int):
    qrn = "".join("%02x" % (i % 256) for i in range(length))
    return 200, {}, json.dumps({"length": length, "qrn": qrn})


def _http_client(responses):
    calls = []

    async def http_get(url, headers, params, timeout):
        calls.append(str(url))
        item = responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        status, hdrs, text = item
        return mrs._HttpResponse(status=status, headers=hdrs, text=text)

    return http_get, calls


async def _probe_noop_refill(*, force=False, demand=None):
    return {"status": "probe_noop"}


async def _drain(svc) -> None:
    task = getattr(svc, "_refill_task", None)
    if task is not None:
        await asyncio.gather(task, return_exceptions=True)


async def probe_demand_first():
    reset_task_supervisor()
    hot, mem, orig = _install_settings()
    scenarios = []
    with tempfile.TemporaryDirectory() as tmpdir, Capture() as cap:
        try:
            # 1. Unconfigured primary IBM.
            hot.clear(); mem.clear()
            hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
            db = await _fresh_db(tmpdir, "d1.db")
            svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
            svc.refill_if_needed = _probe_noop_refill
            await svc.draw_index(3, chat_id=42, purpose="nostalgia_schedule")
            await _drain(svc)
            scenarios.append({
                "scenario": "unconfigured",
                "events": cap.filtered("random_ibm_demand"),
                "tasks": await _task_count(db),
            })
            await db.close()

            # 2. Auth failure is a truthful not_submitted reason.
            cap.events.clear(); hot.clear(); mem.clear(); _ibm_ready(hot)
            hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
            db = await _fresh_db(tmpdir, "d2.db")
            svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
            svc.set_ibm_client(FakeIbmClient())
            svc.refill_if_needed = _probe_noop_refill
            svc._note_ibm_failure("auth_failed", stage="permission")
            await svc.draw_index(3, chat_id=42, purpose="initiative_schedule")
            await _drain(svc)
            scenarios.append({
                "scenario": "auth_failed",
                "events": cap.filtered("random_ibm_demand"),
                "tasks": await _task_count(db),
            })
            await db.close()

            # 3. Daily job limit is a truthful not_submitted reason.
            cap.events.clear(); hot.clear(); mem.clear(); _ibm_ready(hot)
            hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
            hot[mrs.SETTING_IBM_MAX_JOBS_PER_DAY] = 0
            db = await _fresh_db(tmpdir, "d3.db")
            svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
            svc.set_ibm_client(FakeIbmClient())
            svc.refill_if_needed = _probe_noop_refill
            await svc.draw_index(3, chat_id=42, purpose="initiative_schedule")
            await _drain(svc)
            scenarios.append({
                "scenario": "daily_job_limit",
                "events": cap.filtered("random_ibm_demand"),
                "tasks": await _task_count(db),
            })
            await db.close()

            # 4. Rational fresh attempt schedules one background job.
            cap.events.clear(); hot.clear(); mem.clear(); _ibm_ready(hot)
            mem[mrs.SETTING_FALLBACK] = True
            db = await _fresh_db(tmpdir, "d4.db")
            svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
            svc.set_ibm_client(FakeIbmClient())
            calls = []

            async def fake_refill(*, force=False, demand=None):
                calls.append({"force": bool(force),
                              "purpose": (demand or {}).get("purpose")})
                return {"status": "scheduled"}

            svc.refill_if_needed = fake_refill
            draw = await svc.draw_index(3, chat_id=42,
                                        purpose="nostalgia_schedule")
            if svc._refill_task is not None:
                await svc._refill_task
            scenarios.append({
                "scenario": "attempted_fresh",
                "draw": {"source": draw.source, "provider_id": draw.provider_id},
                "refill_calls": calls,
                "events": cap.filtered("random_ibm_demand"),
                "tasks": await _task_count(db),
            })
            await db.close()

            # 5. Existing active real job is joined, not duplicated.
            cap.events.clear(); hot.clear(); mem.clear(); _ibm_ready(hot)
            hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
            db = await _fresh_db(tmpdir, "d5.db")
            svc = mrs.RandomSourceService(db, auto_refill=True, clock=FakeClock())
            svc.set_ibm_client(FakeIbmClient())
            svc.refill_if_needed = _probe_noop_refill
            store = TaskJobStore(db)
            job_row_id = await store.enqueue(
                owner=mrs.IBM_JOB_OWNER, kind=mrs.IBM_JOB_KIND,
                coalesce_key="random.ibm.active.0",
                payload=json.dumps({"probe": True}))
            await store.mark_running(job_row_id)
            await store.save_checkpoint(
                job_row_id,
                cursor_token=json.dumps({
                    "job": "IBM-ACTIVE-PROBE", "state": "submitted",
                    "shots": 256, "qubits": 16, "submitted_at": 1000,
                    "values": 8, "purpose": "refill",
                    "config_fp": svc._ibm_config_fingerprint(),
                }), processed=0)
            await svc.draw_index(3, chat_id=42,
                                 purpose="initiative_schedule")
            await _drain(svc)
            scenarios.append({
                "scenario": "joined_inflight",
                "events": cap.filtered("random_ibm_demand"),
                "tasks": await _task_count(db),
            })
            await db.close()

            # 6. Actual submission receipt event + safe random_batch provenance.
            cap.events.clear(); hot.clear(); mem.clear(); _ibm_ready(hot)
            db = await _fresh_db(tmpdir, "d6.db")
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            svc.set_ibm_client(FakeIbmClient())

            async def fake_fetch_batch(key, *, manual, provider, deposit=None,
                                       on_submitted=None):
                if on_submitted is not None:
                    on_submitted({"job_id": "IBM-JOB-PROBE",
                                  "backend": "ibm_hw_probe"})
                return mrs.AnuBatch(
                    values=[1, 2, 3, 4], data_type="uint16", length=4,
                    provider=provider,
                    provenance={"job_id": "IBM-JOB-PROBE",
                                "backend": "ibm_hw_probe",
                                "batch_id": "batch-probe", "plan": "Open",
                                "usage_seconds": 1.0})

            svc._fetch_batch = fake_fetch_batch
            await svc._do_ibm_refill(demand={
                "chat_id": 42, "purpose": "deep_sleep", "requested_at": 1001,
                "pool_ready": 0, "effective_order": ["ibm_quantum"]})
            scenarios.append({
                "scenario": "job_submitted",
                "events": cap.filtered("random_ibm_demand", "random_batch"),
                "tasks": await _task_count(db),
            })
            await db.close()
        finally:
            _restore_settings(orig)
            reset_task_supervisor()
    return {
        "schema": "vmq-continuation-q03-probe-v1",
        "date": "2026-12-23",
        "base_version": "2.58.380",
        "mode": "controlled_local_adapter_no_network_no_real_ibm_credentials",
        "external_hardware_live": False,
        "external_blocker": (
            "IBM Quantum real QPU verification (Q-04/QM-08) requires owner "
            "credentials/quota; this probe proves decision/event mechanics."),
        "scenarios": scenarios,
    }


async def _task_count(db) -> int:
    cur = await db.db.execute("SELECT COUNT(*) FROM task_jobs")
    return int((await cur.fetchone())[0])


async def probe_failover():
    reset_task_supervisor()
    hot, mem, orig = _install_settings()
    scenarios = []
    with tempfile.TemporaryDirectory() as tmpdir, Capture() as cap:
        try:
            # A. unconfigured IBM (all sources empty, explicit PRNG allowed).
            hot.clear(); mem.clear()
            hot[mrs.SETTING_PRIMARY_PROVIDER] = "ibm_quantum"
            hot[mrs.SETTING_FALLBACK_ORDER] = ["anu", "lfdr"]
            hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
            mem[mrs.SETTING_SOURCE] = "quantum"
            mem[mrs.SETTING_FALLBACK] = True
            db = await _fresh_db(tmpdir, "f0.db")
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            draw = await svc.draw_index(3, chat_id=7,
                                        purpose="nostalgia_schedule")
            scenarios.append(_failover_row(
                "unconfigured", cap, draw, expected="provider_unconfigured"))
            await db.close()

            # B. Provider failures → LfDR fallback with real reason codes.
            cases = [
                ("auth_failed", (401, {}, '{"error":"bad key"}')),
                ("quota_exhausted", (429, {}, '{"error":"slow down"}')),
                ("validation_failed", (200, {}, "{not-json")),
                ("timeout", asyncio.TimeoutError("probe timeout")),
            ]
            for idx, (name, response) in enumerate(cases, start=1):
                cap.events.clear(); hot.clear(); mem.clear()
                hot[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
                hot[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
                hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
                hot[mrs.SETTING_KEY] = "anu-probe-key-not-real"
                hot[mrs.SETTING_BATCH_LENGTH] = 8
                mem[mrs.SETTING_SOURCE] = "quantum"
                db = await _fresh_db(tmpdir, f"f{idx}.db")
                anu_http, _ = _http_client([response])
                lfdr_http, _ = _http_client([_ok_lfdr(8)])
                anu = mrs.AnuClient(http_get=anu_http, min_interval=0.0)
                lfdr = mrs.LfdrClient(http_get=lfdr_http, min_interval=0.0)
                svc = mrs.RandomSourceService(db, client=anu,
                                              auto_refill=False,
                                              clock=FakeClock())
                svc.set_lfdr_client(lfdr)
                await svc.refill_if_needed(force=True)
                draw = await svc.draw_index(3, chat_id=7,
                                            purpose="nostalgia_schedule")
                scenarios.append(_failover_row(
                    name, cap, draw, expected=name))
                await db.close()

            # C. Quarantined old-config batch → stale_config reason.
            cap.events.clear(); hot.clear(); mem.clear()
            hot[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
            hot[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
            hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
            hot[mrs.SETTING_KEY] = "anu-new-probe-key"
            mem[mrs.SETTING_SOURCE] = "quantum"
            mem[mrs.SETTING_FALLBACK] = True
            db = await _fresh_db(tmpdir, "f_stale.db")
            store = mrs.RandomStore(db)
            await store.insert_batch(
                mrs.AnuBatch(values=[1, 2, 3], data_type="uint16", length=3,
                             provider=mrs.PROVIDER_ID_ANU),
                config_fingerprint=mrs.key_fingerprint("anu-old-probe-key"))
            await store.insert_batch(
                mrs.AnuBatch(values=[4, 5, 6], data_type="uint16", length=3,
                             provider=mrs.PROVIDER_ID_LFDR),
                config_fingerprint=None)
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            draw = await svc.draw_index(3, chat_id=7,
                                        purpose="nostalgia_schedule")
            scenarios.append(_failover_row(
                "stale_config", cap, draw, expected="stale_config"))
            await db.close()
        finally:
            _restore_settings(orig)
            reset_task_supervisor()
    return {
        "schema": "vmq-continuation-q02-failover-matrix-v1",
        "date": "2026-12-23",
        "base_version": "2.58.380",
        "mode": "controlled_local_providers_no_network",
        "live_provider_matrix_completed": False,
        "external_residual": (
            "Real external provider matrix (IBM/ANU/LfDR) still requires "
            "live provider access; local controlled responses prove reason "
            "codes, persisted selection and event fields."),
        "prng_last": True,
        "scenarios": scenarios,
    }


def _failover_row(name: str, cap: Capture, draw, *, expected: str) -> dict:
    fallbacks = [e for e in cap.events
                 if e.get("event_name") == "random_fallback"]
    view = _event_view(fallbacks[-1]) if fallbacks else None
    demand = [e for e in cap.events
              if e.get("event_name") == "random_ibm_demand"]
    entity = (view or {}).get("entity_ids") or {}
    return {
        "scenario": name,
        "expected_reason": expected,
        "draw": {
            "source": str(getattr(draw, "source", "") or ""),
            "provider_id": getattr(draw, "provider_id", None),
            "fallback_reason": getattr(draw, "fallback_reason", None),
        },
        "event": view,
        "demand_event": _event_view(demand[-1]) if demand else None,
        "checks": {
            "selected_source": entity.get("selected_source"),
            "effective_source": entity.get("effective_source"),
            "effective_provider": entity.get("effective_provider"),
            "effective_order": entity.get("effective_order"),
            "fallback_order": entity.get("fallback_order"),
            "skip_reasons": entity.get("skip_reasons"),
            "prng_is_not_provider": (
                entity.get("effective_provider") not in (
                    "python-random", "prng", "pseudorandom")),
        },
    }


async def main():
    demand = await probe_demand_first()
    failover = await probe_failover()
    demand_path = EVIDENCE_DIR.parent / "vmq-q0-ibm" / "demand-first-events.json"
    failover_path = EVIDENCE_DIR.parent / "vmq-q0" / "failover-matrix.json"
    demand_path.parent.mkdir(parents=True, exist_ok=True)
    failover_path.parent.mkdir(parents=True, exist_ok=True)
    demand_path.write_text(
        json.dumps(demand, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    failover_path.write_text(
        json.dumps(failover, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print("wrote", demand_path.relative_to(ROOT))
    print("wrote", failover_path.relative_to(ROOT))


if __name__ == "__main__":
    asyncio.run(main())
