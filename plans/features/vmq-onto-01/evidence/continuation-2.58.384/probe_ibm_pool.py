#!/usr/bin/env python3
"""VMQ-ONTO-01 Q-05/Q-06 local probe (temp SQLite, scripted IBM boundary only).

No network, no real IBM credentials/QPU job, no paid calls. Production
RandomSourceService/RandomStore/IbmQuantumRuntimeClient/TaskJobStore handlers
are exercised; only the external IBM Qiskit runtime boundary is scripted.
"""
from __future__ import annotations

import argparse
import asyncio
import ast
import json
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from services import mca_random_source as mrs  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.task_supervisor import (  # noqa: E402
    TaskJobStore, reset_task_supervisor)


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now


class FakeBackend:
    def __init__(self, name="ibm_hw_1", qubits=16):
        self.name = name
        self.num_qubits = qubits

    def status(self):
        return SimpleNamespace(operational=True, pending_jobs=0)

    def configuration(self):
        return SimpleNamespace(simulator=False, n_qubits=self.num_qubits)


class FakeMeasure:
    def __init__(self, bitstrings):
        self._bitstrings = list(bitstrings)

    def get_bitstrings(self):
        return list(self._bitstrings)


class FakeResult:
    def __init__(self, bitstrings):
        self._pub = SimpleNamespace(data=SimpleNamespace(
            meas=FakeMeasure(bitstrings)))

    def __getitem__(self, index):
        if index != 0:
            raise IndexError(index)
        return self._pub


class FakeJob:
    def __init__(self, job_id, bitstrings, backend):
        self._job_id = job_id
        self._bitstrings = bitstrings
        self._backend = backend

    def job_id(self):
        return self._job_id

    def status(self):
        return "DONE"

    def result(self):
        return FakeResult(self._bitstrings)

    def backend(self):
        return self._backend

    def usage(self):
        return 0.5


class FakeService:
    def __init__(self, backends, job):
        self._backends = backends
        self._job = job
        self.job_calls = 0

    def backends(self, instance=None):
        return list(self._backends)

    def instances(self):
        return [{"name": "open-instance", "plan": "Open"}]

    def job(self, job_id):
        self.job_calls += 1
        return self._job

    def jobs(self, **kwargs):
        return []


class FakeSampler:
    def __init__(self, job):
        self.job = job
        self.calls = []

    def run(self, circuits, shots):
        self.calls.append({"shots": shots})
        return self.job


def _client(service, job):
    async def _sleep(_seconds):
        return None

    sampler = FakeSampler(job)
    client = mrs.IbmQuantumRuntimeClient(
        service_factory=lambda **kwargs: service,
        sampler_factory=lambda **kwargs: sampler,
        circuit_factory=lambda num_qubits: SimpleNamespace(
            num_qubits=num_qubits),
        transpiler=lambda circuit, backend: circuit,
        poll_interval=0.0, job_max_age=60.0, sleeper=_sleep)
    return client, sampler


def _bits_for(values, width=16):
    bits = []
    for value in values:
        bits.extend(int(bit) for bit in f"{int(value):0{width}b}")
    return bits


async def _fresh_db(directory, name):
    db = DatabaseService(str(Path(directory) / name))
    await db.initialize()
    return db


async def _insert_pool(svc, values, *, job_id, backend="ibm_hw_1",
                       measured_at=2000, late_to_pool=False):
    bits = _bits_for(values)
    provenance = {
        "job_id": job_id, "backend": backend,
        "submitted_at": int(measured_at) - 10,
        "completed_at": int(measured_at), "late_to_pool": bool(late_to_pool),
    }
    batch = mrs.AnuBatch(
        values=list(values), data_type="uint16", length=len(values),
        provider=mrs.PROVIDER_ID_IBM, provenance=provenance, bits=bits)
    batch_id = await svc._store.insert_batch(
        batch, config_fingerprint=svc._ibm_config_fingerprint(),
        external_ref=mrs._ibm_external_ref(provenance))
    return batch_id, bits


async def _claims(db):
    cur = await db.db.execute(
        f"SELECT * FROM {mrs.IBM_CLAIMS_TABLE} "
        "ORDER BY created_at, bit_start, claim_id")
    return [dict(r) for r in await cur.fetchall()]


async def _pools(db):
    cur = await db.db.execute(f"SELECT * FROM {mrs.IBM_POOL_TABLE}")
    return [dict(r) for r in await cur.fetchall()]


def _static_audit():
    source = (ROOT / "services" / "mca_random_source.py").read_text(
        encoding="utf-8")
    tree = ast.parse(source)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    # Locate random.Random usages with enclosing function context. Only the
    # explicit PRNG fallback methods and the separate Q-07 null-calibration
    # Monte Carlo are allowed; all other (especially IBM direct) usages fail.
    locations = []

    def walk(node, stack):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stack = stack + [node.name]
        if isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "random"
                    and func.attr == "Random"):
                locations.append({"line": int(node.lineno),
                                  "function": stack[-1] if stack else ""})
        for child in ast.iter_child_nodes(node):
            walk(child, stack)

    walk(tree, [])
    prng_fallback = {"_prng_index_draw", "_prng_probability_draw", "pick"}
    null_calibration = {"null_thresholds"}
    unexpected = [loc for loc in locations
                  if loc["function"] not in (prng_fallback
                                             | null_calibration)]
    return {
        "module": "services/mca_random_source.py",
        "imports_random": "random" in imports,
        "imports_numpy_random": "numpy" in imports,
        "imports_secrets": "secrets" in imports,
        "random_Random_call_locations": locations,
        "prng_fallback_methods": sorted(prng_fallback),
        "null_calibration_methods": sorted(null_calibration),
        "unexpected_random_Random_calls": unexpected,
        "direct_path_clean": (not unexpected
                              and "numpy" not in imports
                              and "secrets" not in imports),
        "note": "random.Random remains only in explicit PRNG fallback methods "
                "and separate Q-07 null calibration Monte Carlo; IBM "
                "client/fetch/debias/deposit/pool claim/draw do not use it.",
    }


async def run_probe() -> dict:
    cfg = {
        mrs.SETTING_IBM_KEY: "ibm-test-key-0123456789abcdef",
        mrs.SETTING_IBM_CRN: (
            "crn:v1:bluemix:public:quantum-computing:us-east:a/x:y::"),
    }
    mem = {mrs.SETTING_FALLBACK: False}

    def fake_hot(key, default):
        return cfg.get(key, default)

    async def fake_mem(key, chat_id, default):
        return mem.get(key, default)

    mrs._hot_setting = fake_hot
    mrs._read_memory_setting = fake_mem
    reset_task_supervisor()
    scenarios = {}

    with tempfile.TemporaryDirectory(prefix="vmq-q05-q06-probe-") as tmp:
        # 1) deposit -> separate IBM pool, full range claims, exhaustion.
        db = await _fresh_db(tmp, "pool.db")
        try:
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            values = [0x1234, 0xABCD, 0x00FF, 0xFF00]
            batch_id, bits = await _insert_pool(
                svc, values, job_id="IBM-PROBE-POOL-1")
            before = await svc.status_snapshot(1)
            draws = []
            for _ in range(4):
                d = await svc.draw_index(2, chat_id=7, purpose="probe_pool")
                draws.append({
                    "provider_id": d.provider_id, "batch_id": d.batch_id,
                    "value": d.value, "index": d.index,
                    "source_kind": d.source_kind, "pool_id": d.pool_id,
                    "job_id": d.job_id, "bit_start": d.bit_start,
                    "bit_end": d.bit_end, "usage_class": d.usage_class,
                })
            exhausted = await svc.draw_index(2, chat_id=7,
                                             purpose="probe_pool")
            claims = await _claims(db)
            after = await svc.status_snapshot(1)
            scenarios["q05_deposit_claims_ranges"] = {
                "batch_id": batch_id,
                "values": values,
                "bits_total": len(bits),
                "before_pool": before["ibm_pool"],
                "draws": draws,
                "exhausted_deferred": bool(exhausted.deferred),
                "claims": [
                    {"bit_start": c["bit_start"], "bit_end": c["bit_end"],
                     "value_start": c["value_start"],
                     "value_count": c["value_count"],
                     "job_id": c["job_id"], "usage_class": c["usage_class"],
                     "source_kind": c["source_kind"]}
                    for c in claims],
                "after_pool": after["ibm_pool"],
                "provider_pool_ready_bits": next(
                    p["pool_ready_bits"] for p in after["providers"]
                    if p["id"] == mrs.PROVIDER_ID_IBM),
                "no_overlap": all(
                    claims[i]["bit_end"] <= claims[i + 1]["bit_start"]
                    for i in range(len(claims) - 1)),
            }
        finally:
            await db.close()

        # 2) concurrent claims + restart persistence / no reissue.
        race_path = Path(tmp) / "race.db"
        db = await _fresh_db(tmp, "race.db")
        try:
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            values = list(range(100, 120))
            batch_id, bits = await _insert_pool(
                svc, values, job_id="IBM-PROBE-RACE-1")
            draws = await asyncio.gather(*[
                svc.draw_index(19, chat_id=i, purpose="probe_race")
                for i in range(12)])
            claims = await _claims(db)
            ranges = sorted((c["bit_start"], c["bit_end"]) for c in claims)
            race_info = {
                "batch_id": batch_id,
                "concurrent_draws": len(draws),
                "unique_draw_ids": len({d.draw_id for d in draws}),
                "unique_value_starts": len({c["value_start"]
                                            for c in claims}),
                "ranges": [list(r) for r in ranges],
                "non_overlapping": all(
                    ranges[i][1] <= ranges[i + 1][0]
                    for i in range(len(ranges) - 1)),
                "bits_claimed": (await svc.status_snapshot(1))[
                    "ibm_pool"]["bits_claimed"],
            }
        finally:
            await db.close()
        db2 = await _fresh_db(tmp, "race.db")
        try:
            svc2 = mrs.RandomSourceService(db2, auto_refill=False,
                                           clock=FakeClock())
            draw = await svc2.draw_index(19, chat_id=99,
                                         purpose="probe_restart")
            claims2 = await _claims(db2)
            race_info["restart"] = {
                "draw_batch_id": draw.batch_id,
                "bit_start": draw.bit_start, "bit_end": draw.bit_end,
                "value": draw.value, "expected_value": values[12],
                "claims_after_restart": len(claims2),
                "ranges_after_restart": sorted(
                    [c["bit_start"], c["bit_end"]] for c in claims2),
                "bits_claimed": (await svc2.status_snapshot(1))[
                    "ibm_pool"]["bits_claimed"],
            }
            scenarios["q05_concurrent_claims_restart"] = race_info
        finally:
            await db2.close()

        # 3) transaction failure after partial claim -> full rollback, then
        #    same first range available once.
        db = await _fresh_db(tmp, "rollback.db")
        try:
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            values = [11, 22, 33]
            batch_id, bits = await _insert_pool(
                svc, values, job_id="IBM-PROBE-ROLLBACK-1")
            original = mrs.RandomStore._claim_ibm_range

            async def broken(conn, **kwargs):
                await original(conn, **kwargs)
                raise RuntimeError("simulated crash after partial claim write")

            mrs.RandomStore._claim_ibm_range = staticmethod(broken)
            failed = False
            try:
                await svc._store.reserve_draw(
                    n=2,
                    meta={"chat_id": 1, "purpose": "rollback",
                          "policy_version": "mca10a-v1",
                          "config_version": "probe"},
                    config_fingerprint=svc._ibm_config_fingerprint(),
                    provider_ids=mrs.PROVIDER_STORAGE_IDS[
                        mrs.PROVIDER_ID_IBM])
            except RuntimeError:
                failed = True
            mrs.RandomStore._claim_ibm_range = staticmethod(original)
            after_fail = {
                "raised": failed,
                "claims": len(await _claims(db)),
                "pool": (await svc.status_snapshot(1))["ibm_pool"],
                "reserve": (await svc.status_snapshot(1))[
                    "provider_reserve"][mrs.PROVIDER_ID_IBM],
            }
            draw = await svc.draw_index(2, chat_id=1,
                                        purpose="after_rollback")
            scenarios["q05_rollback_after_partial_claim"] = {
                "after_failure": after_fail,
                "after_restore_draw": {
                    "bit_start": draw.bit_start, "bit_end": draw.bit_end,
                    "claims": len(await _claims(db)),
                },
            }
        finally:
            await db.close()

        # 4) cancelled/late job recovery -> separate pool late_to_pool,
        #    repeated recovery idempotent, pool claim usable.
        db = await _fresh_db(tmp, "late.db")
        try:
            backend = FakeBackend("ibm_hw_late")
            bitstrings = [
                ("0110" * 4 if index % 2 == 0 else "1010" * 4)
                for index in range(256)]
            job = FakeJob("IBM-PROBE-LATE-1", bitstrings, backend)
            service = FakeService([backend], job)
            client, sampler = _client(service, job)
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            svc.set_ibm_client(client)
            store = TaskJobStore(db)
            row_id = await store.enqueue(
                owner=mrs.IBM_JOB_OWNER, kind=mrs.IBM_JOB_KIND,
                coalesce_key="random.ibm.active.0",
                payload=json.dumps({"purpose": "refill"}), max_attempts=1)
            await store.mark_running(row_id)
            await store.save_checkpoint(
                row_id, cursor_token=json.dumps({
                    "job": "IBM-PROBE-LATE-1", "state": "submitted",
                    "shots": 256, "qubits": 16,
                    "submitted_at": int(time.time()) - 5,
                    "values": 8, "purpose": "refill", "plan": "Open",
                    "config_fp": svc._ibm_config_fingerprint(),
                }), processed=0)
            await store.finish(row_id, status="cancelled",
                               reason_code="cancelled", recovery=True)
            started = await svc._recover_ibm_jobs()
            await asyncio.gather(*list(svc._ibm_recovery_tasks),
                                 return_exceptions=True)
            pools = await _pools(db)
            await svc._recover_ibm_jobs()
            pools_again = await _pools(db)
            draw = await svc.draw_index(2, chat_id=3,
                                        purpose="probe_late_use")
            scenarios["q05_late_cancelled_recovery_pool"] = {
                "recovery_started": started,
                "sampler_calls": len(sampler.calls),
                "row_status": (await store.get(row_id))["status"],
                "pool_rows": len(pools),
                "pool_job_id": pools[0]["job_id"] if pools else None,
                "pool_backend": pools[0]["backend"] if pools else None,
                "late_to_pool": bool(pools[0]["late_to_pool"]) if pools else None,
                "measured_at": pools[0]["measured_at"] if pools else None,
                "pool_rows_after_repeat": len(pools_again),
                "snapshot_pool": (await svc.status_snapshot(1))["ibm_pool"],
                "draw": {"provider_id": draw.provider_id,
                         "job_id": draw.job_id,
                         "source_kind": draw.source_kind,
                         "bit_start": draw.bit_start,
                         "bit_end": draw.bit_end},
                "claims": len(await _claims(db)),
            }
        finally:
            await db.close()

        # 5) dream chunk claim is a full contiguous bit range.
        db = await _fresh_db(tmp, "chunk.db")
        try:
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            values = [0x0100 + i for i in range(20)]
            await _insert_pool(svc, values, job_id="IBM-PROBE-DREAM-1")
            source = await svc.build_dream_source(77, k_hint=3, chat_id=5)
            picked, meta = source.pick(list(range(10)), chat_id=5,
                                       purpose=mrs.PURPOSE_LESS_STUDIED, k=2)
            claims = await _claims(db)
            draw = await svc.draw_index(2, chat_id=5,
                                        purpose="probe_after_chunk")
            take = claims[0]["value_count"]
            scenarios["q05_dream_chunk_claim"] = {
                "picked": picked, "picked_len": len(picked),
                "source_kind": meta["source_kind"],
                "provider_id": meta["provider_id"],
                "claim_bit_start": claims[0]["bit_start"],
                "claim_bit_end": claims[0]["bit_end"],
                "claim_value_count": take,
                "next_draw_bit_range": [draw.bit_start, draw.bit_end],
                "expects_contiguous": (
                    claims[0]["bit_end"] == take * mrs.IBM_BIT_WIDTH
                    and draw.bit_start == claims[0]["bit_end"]),
                "bits_claimed": (await svc.status_snapshot(1))[
                    "ibm_pool"]["bits_claimed"],
            }
        finally:
            await db.close()

        # 6) Q-06 purity/replay: boom on random.Random during IBM draw.
        db = await _fresh_db(tmp, "purity.db")
        try:
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            values = [65535, 4, 9, 14, 19]
            batch_id, bits = await _insert_pool(
                svc, values, job_id="IBM-PROBE-PURE-1")
            original_random = mrs.random.Random

            class BoomRandom:
                def __init__(self, *args, **kwargs):
                    raise AssertionError("PRNG used on IBM direct path")

            mrs.random.Random = BoomRandom
            purity_ok = True
            error = None
            first = None
            try:
                first = await svc.draw_index(
                    5, chat_id=9, purpose="probe_purity")
                second = await svc.draw_index(
                    5, chat_id=9, purpose="probe_purity_second")
            except Exception as exc:  # pragma: no cover - failure evidence
                purity_ok = False
                error = f"{type(exc).__name__}: {exc}"
                second = None
            finally:
                mrs.random.Random = original_random
            pool = (await _pools(db))[0]
            stored_bits = json.loads(pool["bits_json"])
            claims = await _claims(db)
            replay = []
            for claim in claims:
                chunk = stored_bits[claim["bit_start"]:claim["bit_end"]]
                replayed_value = int("".join(str(b) for b in chunk), 2)
                replay.append({
                    "bit_start": claim["bit_start"],
                    "bit_end": claim["bit_end"],
                    "replayed_value": replayed_value,
                    "index_for_n5": mrs.map_value_to_index(
                        replayed_value, 5, 65536),
                })
            scenarios["q06_ibm_direct_no_prng_replay"] = {
                "purity_ok": purity_ok, "error": error,
                "first": None if first is None else {
                    "value": first.value, "index": first.index,
                    "attempts": first.attempts,
                    "source_kind": first.source_kind,
                    "source_impl": first.source_impl,
                    "provider_id": first.provider_id,
                    "job_id": first.job_id,
                    "bit_start": first.bit_start, "bit_end": first.bit_end,
                },
                "second": None if second is None else {
                    "value": second.value, "index": second.index,
                    "source_kind": second.source_kind,
                    "bit_start": second.bit_start, "bit_end": second.bit_end,
                },
                "replay_from_stored_bits": replay,
                "replay_matches_first_value":
                    bool(first is not None and any(
                        r["bit_start"] == first.bit_start
                        and r["bit_end"] == first.bit_end
                        and r["replayed_value"] == first.value
                        and r["index_for_n5"] == first.index
                        for r in replay)),
                "status_source_kind": (await svc.status_snapshot(1))[
                    "source_kind"],
            }
        finally:
            await db.close()

        # 7) Q-06 PRNG fallback separate source_kind (fresh DB, no stock).
        mem[mrs.SETTING_FALLBACK] = True
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
        db = await _fresh_db(tmp, "prng.db")
        try:
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            result = await svc.draw_index(7, chat_id=1, purpose="probe_prng")
            scenarios["q06_prng_fallback_separate_source_kind"] = {
                "source": result.source, "provider": result.provider,
                "source_kind": result.source_kind,
                "source_impl": result.source_impl,
                "provider_id": result.provider_id,
                "entropy_class": result.entropy_class,
                "distinct_from_quantum_direct": (
                    result.source_kind != mrs.SOURCE_KIND_QUANTUM_DIRECT),
                "status_source_kind": (await svc.status_snapshot(1))[
                    "source_kind"],
            }
        finally:
            await db.close()

    scenarios["q06_static_audit"] = _static_audit()
    reset_task_supervisor()
    return {
        "schema": "vmq-continuation-ibm-pool-v1",
        "date": "2026-12-23",
        "task": "vmq-onto-01 continuation on production 2.58.384",
        "mode": "controlled local production handlers + scripted IBM boundary",
        "external_hardware_live": False,
        "network_used": False,
        "qpu_jobs_submitted": False,
        "real_credentials_used": False,
        "scenarios": scenarios,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(
        ROOT / "plans/features/vmq-onto-01/evidence/continuation-2.58.384/"
        "probe-ibm-pool.json"))
    args = ap.parse_args()
    payload = asyncio.run(run_probe())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print("VMQ_Q05_Q06_PROBE_OK", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
