"""VMQ-ONTO-01 Q-05/Q-06 — dedicated IBM bit pool, atomic bit-range claims,
restart/cancel/transaction recovery and IBM direct-path purity/replay.

Controlled local proof: temporary SQLite, fake IBM runtime boundary only (no
network, no real QPU job/credentials). Production handlers stay real
(`RandomSourceService`, `RandomStore`, `IbmQuantumRuntimeClient`, TaskJobStore).
"""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from services import mca_random_source as mrs
from services.database import DatabaseService
from services.task_supervisor import (TaskJobStore, TaskSupervisor,
                                      reset_task_supervisor)


# ── scripted IBM boundary (no network / no huge fake abstraction) ──────────
class FakeBackend:
    def __init__(self, name="ibm_hw_1", qubits=16, simulator=False,
                 operational=True, pending=0):
        self.name = name
        self.num_qubits = qubits
        self._simulator = simulator
        self._operational = operational
        self._pending = pending

    def status(self):
        return SimpleNamespace(operational=self._operational,
                               pending_jobs=self._pending)

    def configuration(self):
        return SimpleNamespace(simulator=self._simulator,
                               n_qubits=self.num_qubits)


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
    def __init__(self, *, job_id="IBM-POOL-JOB-1", states=("DONE",),
                 bitstrings=None, backend=None, usage=1.0):
        self._job_id = job_id
        self._states = list(states)
        self._bitstrings = list(bitstrings or [])
        self._backend = backend or FakeBackend()
        self._usage = usage

    def job_id(self):
        return self._job_id

    def status(self):
        if len(self._states) > 1:
            return self._states.pop(0)
        return self._states[0]

    def result(self):
        return FakeResult(self._bitstrings)

    def backend(self):
        return self._backend

    def usage(self):
        return self._usage


class FakeSampler:
    def __init__(self, job):
        self.job = job
        self.calls = []

    def run(self, circuits, shots):
        self.calls.append({"circuits": circuits, "shots": shots})
        return self.job


class FakeService:
    def __init__(self, backends=None, *, jobs=None, instances=None):
        self._backends = list(backends or [])
        self._jobs = dict(jobs or {})
        self._instances = list(instances or [{"name": "open-instance",
                                              "plan": "Open"}])
        self.job_calls = 0

    def backends(self, instance=None):
        return list(self._backends)

    def instances(self):
        return list(self._instances)

    def job(self, job_id):
        self.job_calls += 1
        return self._jobs[job_id]

    def jobs(self, **kwargs):
        return []


def _make_client(service, job):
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


@pytest.fixture(autouse=True)
def _reset_supervisor():
    reset_task_supervisor()
    yield
    reset_task_supervisor()


async def _fresh_db(tmp_path, name="q05.db"):
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


def _ibm_ready(cfg):
    cfg[mrs.SETTING_IBM_KEY] = "ibm-test-key-0123456789abcdef"
    cfg[mrs.SETTING_IBM_CRN] = (
        "crn:v1:bluemix:public:quantum-computing:us-east:a/x:y::")


def _ibm_fp(svc):
    return svc._ibm_config_fingerprint()


def _bits_for_values(values, width=16):
    out = []
    for value in values:
        out.extend(int(bit) for bit in f"{int(value):0{width}b}")
    return out


async def _insert_ibm_pool_batch(svc, values, *, job_id="IBM-POOL-JOB-1",
                                 backend="ibm_hw_1", late_to_pool=False,
                                 measured_at=200):
    bits = _bits_for_values(values)
    provenance = {
        "job_id": job_id, "backend": backend,
        "submitted_at": int(measured_at) - 10,
        "completed_at": int(measured_at),
    }
    if late_to_pool:
        provenance["late_to_pool"] = True
    batch = mrs.AnuBatch(
        values=list(values), data_type="uint16", length=len(values),
        provider=mrs.PROVIDER_ID_IBM, provenance=provenance, bits=bits)
    batch_id = await svc._store.insert_batch(
        batch, config_fingerprint=_ibm_fp(svc),
        external_ref=mrs._ibm_external_ref(provenance))
    return batch_id, bits


async def _claims(db):
    cur = await db.db.execute(
        f"SELECT * FROM {mrs.IBM_CLAIMS_TABLE} "
        "ORDER BY created_at, bit_start, claim_id")
    return [dict(r) for r in await cur.fetchall()]


async def _pool_rows(db):
    cur = await db.db.execute(f"SELECT * FROM {mrs.IBM_POOL_TABLE}")
    return [dict(r) for r in await cur.fetchall()]


# ── Q-05: separate IBM pool + full bit-range atomic claims ──────────────────
@pytest.mark.asyncio
async def test_q05_ibm_deposit_creates_separate_pool_and_claims_full_ranges(
        tmp_path, cfg, mem):
    db = await _fresh_db(tmp_path, "q05_pool.db")
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = False
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        # Deterministic values with known 16-bit chunks.
        values = [0x1234, 0xABCD, 0x00FF, 0xFF00]
        batch_id, bits = await _insert_ibm_pool_batch(
            svc, values, job_id="IBM-POOL-1", measured_at=2000)
        snap = await svc.status_snapshot(1)
        pool = snap["ibm_pool"]
        assert pool["pools"] == 1 and pool["claims"] == 0
        assert pool["bits_total"] == len(bits) == 64
        assert pool["bits_ready"] == 64
        assert pool["last_job_id"] == "IBM-POOL-1"
        assert pool["last_backend"] == "ibm_hw_1"
        assert pool["last_measured_at"] == 2000
        assert pool["source_kind"] == mrs.SOURCE_KIND_QUANTUM_DIRECT
        ibm = next(p for p in snap["providers"]
                   if p["id"] == mrs.PROVIDER_ID_IBM)
        assert ibm["pool_ready_bits"] == 64
        assert ibm["pool_claims"] == 0
        # Strictly separated: no ANU/LfDR pool rows/claims.
        assert (await _pool_rows(db))[0]["provider"] == mrs.PROVIDER_ID_IBM
        assert len(await _pool_rows(db)) == 1

        draw = await svc.draw_index(2, chat_id=7, purpose="q05")
        assert draw.provider_id == mrs.PROVIDER_ID_IBM
        assert draw.batch_id == batch_id
        assert draw.source_kind == mrs.SOURCE_KIND_QUANTUM_DIRECT
        assert draw.pool_id == batch_id
        assert draw.job_id == "IBM-POOL-1"
        assert (draw.bit_start, draw.bit_end) == (0, 16)
        assert draw.usage_class == "pooled_used"
        claims = await _claims(db)
        assert len(claims) == 1
        claim = claims[0]
        assert (claim["bit_start"], claim["bit_end"]) == (0, 16)
        assert (claim["value_start"], claim["value_count"]) == (0, 1)
        assert claim["job_id"] == "IBM-POOL-1"
        assert claim["source_kind"] == mrs.SOURCE_KIND_QUANTUM_DIRECT
        assert claim["usage_class"] == "pooled_used"
        snap2 = await svc.status_snapshot(1)
        assert snap2["ibm_pool"]["bits_claimed"] == 16
        assert snap2["ibm_pool"]["bits_ready"] == 48
        assert snap2["ibm_pool"]["claims"] == 1
        assert snap2["provider_reserve"][mrs.PROVIDER_ID_IBM] == 3

        # Exhaust remaining ranges; each claim is unique/contiguous.
        for expected_start in (16, 32, 48):
            d = await svc.draw_index(2, chat_id=7, purpose="q05")
            assert (d.bit_start, d.bit_end) == (
                expected_start, expected_start + 16)
        assert [c["bit_start"] for c in await _claims(db)] == [0, 16, 32, 48]
        exhausted = await svc.draw_index(2, chat_id=7, purpose="q05")
        assert exhausted.deferred is True
        assert len(await _claims(db)) == 4
        assert (await svc.status_snapshot(1))["ibm_pool"]["bits_ready"] == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q05_concurrent_claims_disjoint_and_restart_no_reissue(
        tmp_path, cfg, mem):
    path = tmp_path / "q05_race.db"
    db = await _fresh_db(tmp_path, "q05_race.db")
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = False
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        values = list(range(100, 120))  # 20 distinct 16-bit values / 320 bits
        batch_id, bits = await _insert_ibm_pool_batch(
            svc, values, job_id="IBM-RACE-1")
        draws = await asyncio.gather(*[
            svc.draw_index(19, chat_id=i, purpose="race")
            for i in range(12)])
        assert all(d.provider_id == mrs.PROVIDER_ID_IBM for d in draws)
        assert all(d.batch_id == batch_id for d in draws)
        assert len({d.draw_id for d in draws}) == 12
        claims = await _claims(db)
        assert len(claims) == 12
        ranges = sorted((c["bit_start"], c["bit_end"]) for c in claims)
        assert ranges == [(i * 16, i * 16 + 16) for i in range(12)]
        assert len({c["value_start"] for c in claims}) == 12
        # No overlaps by full range.
        for left, right in zip(ranges, ranges[1:]):
            assert left[1] <= right[0]
        assert (await svc.status_snapshot(1))["ibm_pool"]["bits_claimed"] == 192
    finally:
        await db.close()

    # Restart: persisted pool/claims/watermark; next claim continues, bits not
    # reissued.
    db2 = await _fresh_db(tmp_path, "q05_race.db")
    try:
        svc2 = mrs.RandomSourceService(db2, auto_refill=False,
                                       clock=FakeClock())
        draw = await svc2.draw_index(19, chat_id=99, purpose="restart")
        assert draw.provider_id == mrs.PROVIDER_ID_IBM
        assert draw.batch_id == batch_id
        assert (draw.bit_start, draw.bit_end) == (192, 208)
        assert draw.value == int(values[12])
        claims = await _claims(db2)
        assert len(claims) == 13
        ranges = sorted((c["bit_start"], c["bit_end"]) for c in claims)
        assert ranges[0] == (0, 16) and ranges[-1] == (192, 208)
        assert all(left[1] <= right[0]
                   for left, right in zip(ranges, ranges[1:]))
        assert (await svc2.status_snapshot(1))["ibm_pool"]["bits_claimed"] == 208
    finally:
        await db2.close()


@pytest.mark.asyncio
async def test_q05_partial_claim_transaction_failure_rolls_back_no_reissue(
        tmp_path, cfg, mem, monkeypatch):
    db = await _fresh_db(tmp_path, "q05_rollback.db")
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = False
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        values = [11, 22, 33]
        batch_id, bits = await _insert_ibm_pool_batch(
            svc, values, job_id="IBM-ROLLBACK-1")
        original = mrs.RandomStore._claim_ibm_range
        calls = {"n": 0}

        async def broken(conn, **kwargs):
            result = await original(conn, **kwargs)
            calls["n"] += 1
            raise RuntimeError("simulated crash after partial claim write")

        monkeypatch.setattr(mrs.RandomStore, "_claim_ibm_range",
                            staticmethod(broken))
        with pytest.raises(RuntimeError):
            await svc._store.reserve_draw(
                n=2, meta={"chat_id": 1, "purpose": "rollback",
                           "policy_version": "mca10a-v1",
                           "config_version": "test"},
                config_fingerprint=_ibm_fp(svc),
                provider_ids=mrs.PROVIDER_STORAGE_IDS[
                    mrs.PROVIDER_ID_IBM])
        assert calls["n"] == 1
        # Whole transaction rolled back: no claim/watermark/pool consumption.
        assert await _claims(db) == []
        snap = await svc.status_snapshot(1)
        assert snap["ibm_pool"]["bits_claimed"] == 0
        assert snap["provider_reserve"][mrs.PROVIDER_ID_IBM] == 3
        cur = await db.db.execute(
            "SELECT reserved_upto, consumed_upto FROM mca_random_batches "
            "WHERE batch_id = ?", (batch_id,))
        row = await cur.fetchone()
        assert (int(row["reserved_upto"]), int(row["consumed_upto"])) == (0, 0)

        # Restored transaction: same first range is still available once.
        monkeypatch.setattr(mrs.RandomStore, "_claim_ibm_range",
                            staticmethod(original))
        draw = await svc.draw_index(2, chat_id=1, purpose="after_rollback")
        assert (draw.bit_start, draw.bit_end) == (0, 16)
        assert len(await _claims(db)) == 1
        assert (await svc.status_snapshot(1))["ibm_pool"]["bits_claimed"] == 16
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q05_late_cancelled_job_recovers_into_pool_once(
        tmp_path, cfg, mem):
    db = await _fresh_db(tmp_path, "q05_late.db")
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = False
        backend = FakeBackend("ibm_hw_late")
        bitstrings = [
            ("0110" * 4 if index % 2 == 0 else "1010" * 4)
            for index in range(256)]
        job = FakeJob(job_id="IBM-LATE-1", states=("DONE",),
                      bitstrings=bitstrings, backend=backend, usage=0.5)
        service = FakeService([backend], jobs={"IBM-LATE-1": job})
        client, sampler = _make_client(service, job)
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
            row_id,
            cursor_token=json.dumps({
                "job": "IBM-LATE-1", "state": "submitted",
                "shots": 256, "qubits": 16,
                "submitted_at": int(time.time()) - 5,
                "values": 8, "purpose": "refill",
                "plan": "Open",
                "config_fp": svc._ibm_config_fingerprint(),
            }), processed=0)
        await store.finish(row_id, status="cancelled",
                           reason_code="cancelled", recovery=True)
        started = await svc._recover_ibm_jobs()
        assert started == 1
        await asyncio.gather(*list(svc._ibm_recovery_tasks),
                             return_exceptions=True)
        assert sampler.calls == []
        pools = await _pool_rows(db)
        assert len(pools) == 1
        pool = pools[0]
        assert pool["job_id"] == "IBM-LATE-1"
        assert pool["backend"] == "ibm_hw_late"
        assert int(pool["late_to_pool"]) == 1
        assert int(pool["bits_total"]) > 0
        assert int(pool["bits_claimed"]) == 0
        assert int(pool["measured_at"]) > 0
        row = await store.get(row_id)
        assert row["status"] == "completed"
        # Repeated recovery does not duplicate pool/result.
        await svc._recover_ibm_jobs()
        assert len(await _pool_rows(db)) == 1
        snap = await svc.status_snapshot(1)
        assert snap["ibm_pool"]["late_to_pool_pools"] == 1
        assert snap["ibm_pool"]["bits_ready"] == int(pool["bits_total"])
        # Recovered late bits are usable strictly from the IBM pool.
        draw = await svc.draw_index(2, chat_id=3, purpose="late_use")
        assert draw.provider_id == mrs.PROVIDER_ID_IBM
        assert draw.job_id == "IBM-LATE-1"
        assert draw.source_kind == mrs.SOURCE_KIND_QUANTUM_DIRECT
        assert (draw.bit_start, draw.bit_end) == (0, 16)
        claims = await _claims(db)
        assert len(claims) == 1 and claims[0]["job_id"] == "IBM-LATE-1"
        assert claims[0]["usage_class"] == "pooled_used"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q05_dream_chunk_claims_full_contiguous_range(
        tmp_path, cfg, mem):
    db = await _fresh_db(tmp_path, "q05_chunk.db")
    try:
        _ibm_ready(cfg)
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = mrs.PROVIDER_ID_IBM
        cfg[mrs.SETTING_KEY] = ""
        mem[mrs.SETTING_FALLBACK] = False
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        values = [0x0100 + i for i in range(20)]
        batch_id, bits = await _insert_ibm_pool_batch(
            svc, values, job_id="IBM-DREAM-1")
        source = await svc.build_dream_source(
            77, k_hint=3, chat_id=5)
        assert source is not None and source.source == mrs.MODE_QUANTUM
        assert source.provider == mrs.PROVIDER_ID_IBM
        assert source.source_kind == mrs.SOURCE_KIND_QUANTUM_DIRECT
        picked, meta = source.pick(list(range(10)), chat_id=5,
                                   purpose=mrs.PURPOSE_LESS_STUDIED, k=2)
        assert len(picked) == 2
        assert meta["source_kind"] == mrs.SOURCE_KIND_QUANTUM_DIRECT
        claims = await _claims(db)
        assert len(claims) == 1
        claim = claims[0]
        take = claim["value_count"]
        assert take >= mrs.DREAM_CHUNK_MIN
        assert (claim["bit_start"], claim["bit_end"]) == (
            0, take * mrs.IBM_BIT_WIDTH)
        assert claim["claim_id"]
        # Next draw starts after the chunk's full bit range.
        draw = await svc.draw_index(2, chat_id=5, purpose="after_chunk")
        assert draw.bit_start == take * mrs.IBM_BIT_WIDTH
        assert draw.bit_end == (take + 1) * mrs.IBM_BIT_WIDTH
        assert (await svc.status_snapshot(1))["ibm_pool"]["bits_claimed"] == (
            take + 1) * mrs.IBM_BIT_WIDTH
    finally:
        await db.close()


# ── Q-06: no PRNG in effective IBM direct path + deterministic replay ───────
@pytest.mark.asyncio
async def test_q06_ibm_direct_draw_uses_no_prng_and_replays_from_bits(
        tmp_path, cfg, mem, monkeypatch):
    db = await _fresh_db(tmp_path, "q06_purity.db")
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = False
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        # Values chosen to map unambiguously under rejection sampling n=5.
        values = [65535, 4, 9, 14, 19]
        batch_id, bits = await _insert_ibm_pool_batch(
            svc, values, job_id="IBM-PURE-1")

        class BoomRandom:
            def __init__(self, *args, **kwargs):
                raise AssertionError("PRNG must not be used on IBM direct path")

        monkeypatch.setattr(mrs.random, "Random", BoomRandom)
        for name in ("randrange", "shuffle", "choice", "sample", "seed"):
            monkeypatch.setattr(
                mrs.random, name,
                lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("PRNG must not be used on IBM direct path")))

        first = await svc.draw_index(5, chat_id=9, purpose="purity_index")
        assert first.provider_id == mrs.PROVIDER_ID_IBM
        assert first.source_kind == mrs.SOURCE_KIND_QUANTUM_DIRECT
        assert first.source_impl == "ibm-quantum"
        # First value 65535 is rejected inside the same draw (own claim range),
        # second claim range supplies the accepted value 4.
        assert (first.bit_start, first.bit_end) == (16, 32)
        assert first.attempts == 2
        assert first.value == 4 and first.index == 4 % 5
        # Replay from stored pool bits + claim ranges reproduces exact choice.
        pool = (await _pool_rows(db))[0]
        stored_bits = json.loads(pool["bits_json"])
        claims = await _claims(db)
        assert [(c["bit_start"], c["bit_end"]) for c in claims] == [
            (0, 16), (16, 32)]
        rejected_chunk = stored_bits[
            claims[0]["bit_start"]:claims[0]["bit_end"]]
        replayed_rejected = int("".join(str(b) for b in rejected_chunk), 2)
        assert replayed_rejected == 65535
        assert mrs.map_value_to_index(replayed_rejected, 5, 65536) is None
        chunk = stored_bits[
            claims[1]["bit_start"]:claims[1]["bit_end"]]
        replayed_value = int("".join(str(b) for b in chunk), 2)
        assert replayed_value == first.value
        assert mrs.map_value_to_index(replayed_value, 5, 65536) == first.index
        # Next draw advances past both claimed ranges, never reissues.
        second = await svc.draw_index(5, chat_id=9, purpose="purity_second")
        assert second.bit_start == 32 and second.bit_end == 48
        # Rejection draw was journaled; quantum source only.
        rows = await svc.recent_draws(limit=10)
        assert rows and all(r["source"] == "quantum" for r in rows)
        assert all(r["provider"] == mrs.PROVIDER_ID_IBM for r in rows)
        # Status marks the effective source kind honestly.
        snap = await svc.status_snapshot(1)
        assert snap["source_kind"] == mrs.SOURCE_KIND_QUANTUM_DIRECT
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q06_prng_fallback_is_distinct_source_kind(tmp_path, cfg, mem):
    db = await _fresh_db(tmp_path, "q06_prng.db")
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = True
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        result = await svc.draw_index(7, chat_id=1, purpose="prng_only")
        assert result.source == mrs.MODE_PSEUDORANDOM
        assert result.provider == mrs.PROVIDER_PRNG
        assert result.source_kind == mrs.SOURCE_KIND_PRNG_FALLBACK
        assert result.source_impl == mrs.SOURCE_IMPL_PRNG
        assert result.provider_id is None
        assert result.entropy_class is None
        assert result.source_kind != mrs.SOURCE_KIND_QUANTUM_DIRECT
        snap = await svc.status_snapshot(1)
        assert snap["source_kind"] == mrs.SOURCE_KIND_PRNG_FALLBACK
        rows = await svc.recent_draws(limit=5)
        assert rows[0]["source"] == "pseudorandom"
        assert rows[0]["provider"] == mrs.PROVIDER_PRNG
        # Source kinds are distinct labels, not mixed into one field.
        assert mrs.source_kind_for("quantum", mrs.PROVIDER_ID_IBM) == \
            mrs.SOURCE_KIND_QUANTUM_DIRECT
        assert mrs.source_kind_for("pseudorandom", None) == \
            mrs.SOURCE_KIND_PRNG_FALLBACK
        assert mrs.source_kind_for("deferred", None) == "no_draw"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q06_dream_ibm_pick_uses_no_prng(tmp_path, cfg, mem,
                                               monkeypatch):
    db = await _fresh_db(tmp_path, "q06_dream.db")
    try:
        _ibm_ready(cfg)
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = mrs.PROVIDER_ID_IBM
        cfg[mrs.SETTING_KEY] = ""
        mem[mrs.SETTING_FALLBACK] = False
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        values = [3, 8, 13, 18, 23, 28, 33, 38, 43, 48, 53, 58]
        await _insert_ibm_pool_batch(svc, values, job_id="IBM-DREAM-PURE")
        source = await svc.build_dream_source(
            88, k_hint=2, chat_id=6)
        assert source is not None and source.source == mrs.MODE_QUANTUM

        class BoomRandom:
            def __init__(self, *args, **kwargs):
                raise AssertionError("PRNG must not be used for IBM dream")

        monkeypatch.setattr(mrs.random, "Random", BoomRandom)
        picked, meta = source.pick(list(range(7)), chat_id=6,
                                   purpose=mrs.PURPOSE_LESS_STUDIED, k=2)
        assert len(picked) == 2
        assert meta["source_kind"] == mrs.SOURCE_KIND_QUANTUM_DIRECT
        assert meta["source_impl"] == "ibm-quantum"
        assert meta["provider_id"] == mrs.PROVIDER_ID_IBM
    finally:
        await db.close()
