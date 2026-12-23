#!/usr/bin/env python3
"""Reviewer independent Q-05/Q-06 probe on integrated candidate 262da40c2 / merge d7dc027f5.

Uses real production RandomSourceService/RandomStore/IbmQuantumRuntimeClient/
TaskJobStore and temporary SQLite; only the external IBM runtime boundary is
scripted. No network, real QPU, credentials or product edits.
"""
from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path('/scratch/worktrees/b09e23f3a1543f6e/VMQ-INTEGRATE-2-58-385-0844bb044bc1-343fb0b4')
sys.path.insert(0, str(ROOT))

from services import mca_random_source as mrs
from services.database import DatabaseService
from services.task_supervisor import TaskJobStore, reset_task_supervisor


class Clock:
    def __init__(self, start=5000.0):
        self.now = float(start)

    def __call__(self):
        return self.now


class Backend:
    def __init__(self, name, *, qubits=16, simulator=False, operational=True,
                 pending=1):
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


class Measure:
    def __init__(self, bitstrings):
        self._b = list(bitstrings)

    def get_bitstrings(self):
        return list(self._b)


class Result:
    def __init__(self, bitstrings=None, *, quasi=False):
        if quasi:
            self._pub = SimpleNamespace(data=SimpleNamespace(
                quasi_dists={"0": 1.0}))
        else:
            self._pub = SimpleNamespace(data=SimpleNamespace(
                meas=Measure(bitstrings or [])))

    def __getitem__(self, idx):
        if idx != 0:
            raise IndexError(idx)
        return self._pub


class Job:
    def __init__(self, job_id, bitstrings, backend, *, quasi=False,
                 states=("DONE",)):
        self._id = job_id
        self._bitstrings = list(bitstrings)
        self._backend = backend
        self._quasi = quasi
        self._states = list(states)

    def job_id(self):
        return self._id

    def status(self):
        if len(self._states) > 1:
            return self._states.pop(0)
        return self._states[0]

    def result(self):
        return Result(self._bitstrings, quasi=self._quasi)

    def backend(self):
        return self._backend

    def usage(self):
        return 0.25


class RuntimeService:
    def __init__(self, backends, jobs):
        self._backends = list(backends)
        self._jobs = dict(jobs)
        self.job_lookups = 0

    def backends(self, instance=None):
        return list(self._backends)

    def instances(self):
        return [{"name": "r6-instance", "plan": "Open"}]

    def job(self, job_id):
        self.job_lookups += 1
        return self._jobs.get(job_id)

    def jobs(self, **kwargs):
        return []


class Sampler:
    def __init__(self, job):
        self.job = job
        self.runs = []

    def run(self, circuits, shots):
        self.runs.append({"shots": int(shots), "circuits": len(circuits)})
        return self.job


def make_client(service, job):
    async def sleeper(_s):
        return None

    sampler = Sampler(job)
    client = mrs.IbmQuantumRuntimeClient(
        service_factory=lambda **kwargs: service,
        sampler_factory=lambda **kwargs: sampler,
        circuit_factory=lambda n: SimpleNamespace(num_qubits=n),
        transpiler=lambda circuit, backend: circuit,
        poll_interval=0.0, job_max_age=90.0, sleeper=sleeper)
    return client, sampler


def bits_for(values, width=16):
    out = []
    for value in values:
        out.extend(int(b) for b in format(int(value), f"0{width}b"))
    return out


def bitstrings_for_values(values):
    """Create 256 shots (128 pairs) whose von-Neumann pairs yield exactly
    the bits of `values` in order; remaining pairs discard."""
    bits = bits_for(values)
    chunks = [bits[i:i + 16] for i in range(0, len(bits) - len(bits) % 16, 16)]
    shots = []
    for ci in range(128):
        if ci < len(chunks):
            chunk = chunks[ci]
            left = "".join("1" if b else "0" for b in chunk)
            right = "".join("0" if b else "1" for b in chunk)
        else:
            left = "0" * 16
            right = "0" * 16
        shots.extend([left, right])
    return shots


def setup_config(monkeypatch_cfg, monkeypatch_mem, *, fallback=False,
                 primary=mrs.PROVIDER_ID_IBM, key="r6-own-key-0123456789abcdef",
                 crn="crn:v1:bluemix:public:quantum-computing:us-east:a/r6::"):
    monkeypatch_cfg.clear()
    monkeypatch_cfg.update({
        mrs.SETTING_IBM_KEY: key,
        mrs.SETTING_IBM_CRN: crn,
        mrs.SETTING_PRIMARY_PROVIDER: primary,
    })
    monkeypatch_mem.clear()
    monkeypatch_mem[mrs.SETTING_FALLBACK] = bool(fallback)


async def fresh_db(dirpath, name):
    db = DatabaseService(str(Path(dirpath) / name))
    await db.initialize()
    return db


async def pool_rows(db):
    cur = await db.db.execute(f"SELECT * FROM {mrs.IBM_POOL_TABLE} ORDER BY pool_id")
    return [dict(r) for r in await cur.fetchall()]


async def claims(db):
    cur = await db.db.execute(
        f"SELECT * FROM {mrs.IBM_CLAIMS_TABLE} ORDER BY bit_start, claim_id")
    return [dict(r) for r in await cur.fetchall()]


async def insert_batch(svc, values, *, job_id, backend_name="ibm_own_hw",
                       late=False, fp=None, bits=None):
    prov = {
        "job_id": job_id, "backend": backend_name,
        "submitted_at": 4000, "completed_at": 4010,
        "is_simulator": False, "shots": 256,
        "accepted_bits": len(bits if bits is not None else bits_for(values)),
    }
    if late:
        prov["late_to_pool"] = True
    batch = mrs.AnuBatch(
        values=list(values), data_type="uint16", length=len(values),
        provider=mrs.PROVIDER_ID_IBM, provenance=prov,
        bits=list(bits if bits is not None else bits_for(values)))
    if fp is None:
        fp = svc._ibm_config_fingerprint()
    bid = await svc._store.insert_batch(
        batch, config_fingerprint=fp,
        external_ref=mrs._ibm_external_ref(prov),
        batch_id="ibm_" + hashlib.sha256(job_id.encode()).hexdigest()[:32])
    return bid, batch


async def static_audit():
    src = (ROOT / 'services' / 'mca_random_source.py').read_text(
        encoding='utf-8')
    tree = ast.parse(src)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imports.add(a.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split('.')[0])
    random_locs = []
    call_names = []

    def walk(node, stack):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stack = stack + [node.name]
        if isinstance(node, ast.Call):
            f = node.func
            if (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
                    and f.value.id == 'random'):
                call_names.append((f.attr, stack[-1] if stack else ''))
            if (isinstance(f, ast.Attribute)
                    and isinstance(f.value, ast.Name)
                    and f.value.id == 'random' and f.attr == 'Random'):
                random_locs.append((node.lineno,
                                    stack[-1] if stack else ''))
        for ch in ast.iter_child_nodes(node):
            walk(ch, stack)
    walk(tree, [])
    allowed = {'_prng_index_draw', '_prng_probability_draw', 'pick',
               'null_thresholds'}
    unexpected = [x for x in random_locs if x[1] not in allowed]
    unexpected_calls = [(name, fn) for name, fn in call_names
                        if fn not in allowed and fn != 'Random']
    return {
        'imports_numpy': 'numpy' in imports,
        'imports_secrets': 'secrets' in imports,
        'random_Random_locations': random_locs,
        'unexpected_Random_locations': unexpected,
        'unexpected_random_calls': unexpected_calls,
        'direct_path_static_clean': not unexpected and not unexpected_calls
        and 'numpy' not in imports and 'secrets' not in imports,
    }


async def main():
    out = {}
    old_hot = mrs._hot_setting
    old_mem = mrs._read_memory_setting
    cfg, mem = {}, {}

    def hot(key, default):
        return cfg.get(key, default)

    async def memget(key, chat_id, default):
        return mem.get(key, default)

    mrs._hot_setting = hot
    mrs._read_memory_setting = memget
    reset_task_supervisor()
    try:
        with tempfile.TemporaryDirectory(prefix='vmq-r6-probe-',
                                         dir='/tmp/opencode') as td:
            # ── 1. full IBM runtime client -> measured bits/pool/provenance ─
            setup_config(cfg, mem, fallback=False)
            db = await fresh_db(td, 'client.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                vals = [0x1234, 0xABCD, 0x00FF]
                shots = bitstrings_for_values(vals)
                backend = Backend('ibm_own_hw')
                job = Job('OWN-CLIENT-JOB-1', shots, backend,
                          states=('QUEUED', 'DONE'))
                service = RuntimeService([backend], {'OWN-CLIENT-JOB-1': job})
                client, sampler = make_client(service, job)
                deposited = {}

                async def _deposit(batch):
                    bid = await svc._ibm_deposit_batch(
                        batch, svc._ibm_config_fingerprint())
                    deposited['batch_id'] = bid
                    return bid
                batch = await client.fetch(
                    api_key=cfg[mrs.SETTING_IBM_KEY],
                    crn=cfg[mrs.SETTING_IBM_CRN],
                    instance='r6-instance', length=3, deposit=_deposit)
                pools = await pool_rows(db)
                pool = pools[0] if pools else {}
                bit_array = json.loads(pool.get('bits_json') or '[]')
                cur = await db.db.execute(
                    'SELECT batch_id, external_ref FROM mca_random_batches '
                    'WHERE batch_id=?', (deposited.get('batch_id'),))
                brow = dict(await cur.fetchone())
                raw_ext = brow.get('external_ref') or ''
                try:
                    ext = json.loads(raw_ext)
                    ext_valid = True
                except Exception:
                    ext = {'_raw': raw_ext, '_parse_error': 'truncated_or_invalid'}
                    ext_valid = False
                snap = await svc.status_snapshot(1)
                snap_text = json.dumps(snap, ensure_ascii=False, default=str)
                # draw all three values and replay from stored bits
                draws = [await svc.draw_index(2, chat_id=71, purpose='r6')
                         for _ in range(3)]
                claims_after = await claims(db)
                replayed = []
                for c in claims_after:
                    chunk = bit_array[c['bit_start']:c['bit_end']]
                    val = int(''.join(str(b) for b in chunk), 2)
                    replayed.append({
                        'claim_id': c['claim_id'], 'job_id': c['job_id'],
                        'range': [c['bit_start'], c['bit_end']],
                        'value': val, 'usage': c['usage_class'],
                        'source_kind': c['source_kind'],
                        'job_matches': c['job_id'] == 'OWN-CLIENT-JOB-1',
                        'pool_matches': c['pool_id'] == pool.get('pool_id'),
                    })
                exhausted = await svc.draw_index(2, chat_id=71,
                                                 purpose='r6-exhaust')
                out['client_pool'] = {
                    'sampler_runs': sampler.runs,
                    'provenance': {
                        k: (batch.provenance or {}).get(k) for k in (
                            'job_id', 'backend', 'is_simulator', 'shots',
                            'accepted_bits', 'values', 'raw_bits', 'bias',
                            'extraction')},
                    'pool_count': len(pools),
                    'pool_row': {k: pool.get(k) for k in (
                        'pool_id', 'batch_id', 'job_id', 'provider',
                        'backend', 'measured_at', 'submitted_at',
                        'late_to_pool', 'bits_total', 'bits_claimed',
                        'bit_width', 'source_kind', 'config_fingerprint')},
                    'pool_bits_len': len(bit_array),
                    'pool_bits_match_batch': bit_array == bits_for(vals)[:48],
                    'batch_external_ref_raw': raw_ext,
                    'batch_external_ref_length': len(raw_ext),
                    'batch_external_ref_valid_json': ext_valid,
                    'batch_external_ref': ext,
                    'batch_sim_false': ext.get('sim') is False,
                    'batch_shots': ext.get('shots'),
                    'batch_bits_count': ext.get('bits'),
                    'snapshot_ibm_pool': snap.get('ibm_pool'),
                    'snapshot_source_kind': snap.get('source_kind'),
                    'snapshot_no_raw_key': cfg[mrs.SETTING_IBM_KEY] not in snap_text,
                    'snapshot_no_raw_crn': cfg[mrs.SETTING_IBM_CRN] not in snap_text,
                    'snapshot_no_bits_json': 'bits_json' not in snap_text,
                    'draws': [{
                        'value': d.value, 'index': d.index, 'attempts': d.attempts,
                        'source_kind': d.source_kind,
                        'usage_class': d.usage_class,
                        'provider_id': d.provider_id,
                        'job_id': d.job_id, 'pool_id': d.pool_id,
                        'range': [d.bit_start, d.bit_end],
                    } for d in draws],
                    'claims': replayed,
                    'draw_values_match': [
                        d.value for d in draws] == vals,
                    'ranges_contiguous': [
                        c['range'] for c in replayed] == [
                        [0, 16], [16, 32], [32, 48]],
                    'exhausted_deferred': bool(exhausted.deferred),
                    'exhausted_source_kind': exhausted.source_kind,
                    'exhausted_usage_class': exhausted.usage_class,
                }
            finally:
                await db.close()

            # ── 2. simulator / quasi_dists / counts rejected, no pool ─────
            setup_config(cfg, mem, fallback=False)
            db = await fresh_db(td, 'reject.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                sim_backend = Backend('ibm_sim', simulator=True)
                sim_job = Job('OWN-SIM-JOB', bitstrings_for_values([1]),
                              sim_backend)
                sim_service = RuntimeService([sim_backend],
                                             {'OWN-SIM-JOB': sim_job})
                sim_client, _ = make_client(sim_service, sim_job)
                sim_error = None
                try:
                    await sim_client.fetch(
                        api_key=cfg[mrs.SETTING_IBM_KEY],
                        crn=cfg[mrs.SETTING_IBM_CRN], instance='r6-instance',
                        length=1, deposit=svc._ibm_deposit_batch)
                except Exception as exc:
                    sim_error = (type(exc).__name__,
                                 str(getattr(exc, 'code', '') or ''))
                hw_backend = Backend('ibm_hw_q')
                quasi_job = Job('OWN-QUASI-JOB',
                                bitstrings_for_values([1]), hw_backend,
                                quasi=True)
                quasi_service = RuntimeService([hw_backend],
                                               {'OWN-QUASI-JOB': quasi_job})
                quasi_client, _ = make_client(quasi_service, quasi_job)
                quasi_error = None
                try:
                    await quasi_client.fetch(
                        api_key=cfg[mrs.SETTING_IBM_KEY],
                        crn=cfg[mrs.SETTING_IBM_CRN], instance='r6-instance',
                        length=1, deposit=svc._ibm_deposit_batch)
                except Exception as exc:
                    quasi_error = (type(exc).__name__,
                                   str(getattr(exc, 'code', '') or ''))
                direct_error = None
                try:
                    quasi_client._batch_from_result(
                        result=Result(quasi=True),
                        backend_info={'name': 'ibm_hw_q', 'simulator': False,
                                      'num_qubits': 16},
                        job_id='x', shots=256, num_qubits=16, requested=1,
                        submitted_at=1, plan='Open', usage=0.1,
                        usage_source='job', crn='crn', region='r',
                        channel='c', instance='i')
                except Exception as exc:
                    direct_error = (type(exc).__name__,
                                    str(getattr(exc, 'code', '') or ''))
                out['rejections'] = {
                    'simulator_fetch_error': sim_error,
                    'simulator_pool_rows': len(await pool_rows(db)),
                    'simulator_batch_rows': int((await (await db.db.execute(
                        'SELECT COUNT(*) n FROM mca_random_batches')).fetchone())['n']),
                    'quasi_fetch_error': quasi_error,
                    'quasi_direct_error': direct_error,
                    'pool_rows_after_reject': len(await pool_rows(db)),
                }
            finally:
                await db.close()

            # ── 3. 20 concurrent claimers + restart + contiguous ranges ───
            setup_config(cfg, mem, fallback=False)
            path = Path(td) / 'race.db'
            db = await fresh_db(td, 'race.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                vals = list(range(300, 330))  # 30 values = 480 bits
                bid, _ = await insert_batch(svc, vals, job_id='OWN-RACE-1')
                draws = await asyncio.gather(*[
                    svc.draw_index(17, chat_id=100 + i, purpose='r6_race')
                    for i in range(20)])
                cls = await claims(db)
                ranges = sorted((c['bit_start'], c['bit_end']) for c in cls)
                pool_snap = (await svc.status_snapshot(1))['ibm_pool']
                out['race_20'] = {
                    'batch_id': bid,
                    'all_ibm': all(d.provider_id == mrs.PROVIDER_ID_IBM
                                   for d in draws),
                    'all_deferred_false': all(not d.deferred for d in draws),
                    'unique_draw_ids': len({d.draw_id for d in draws}),
                    'unique_values': len({d.value for d in draws}),
                    'values_match_expected': all(
                        d.value is not None for d in draws) and sorted(
                        d.value for d in draws) == sorted(vals[:20]),
                    'claims_count': len(cls),
                    'ranges_contiguous': ranges == [
                        (i * 16, i * 16 + 16) for i in range(20)],
                    'non_overlapping': all(ranges[i][1] <= ranges[i + 1][0]
                                           for i in range(len(ranges) - 1)),
                    'bits_claimed': pool_snap.get('bits_claimed'),
                    'bits_total': pool_snap.get('bits_total'),
                    'bits_ready': pool_snap.get('bits_ready'),
                    'claims_snapshot': pool_snap.get('claims'),
                    'usage_classes': pool_snap.get('usage_classes'),
                    'provider_reserve': (await svc.status_snapshot(1))[
                        'provider_reserve'].get(mrs.PROVIDER_ID_IBM),
                }
            finally:
                await db.close()
            db = await fresh_db(td, 'race.db')
            try:
                svc2 = mrs.RandomSourceService(db, auto_refill=False,
                                               clock=Clock())
                after = await svc2.draw_index(17, chat_id=999,
                                              purpose='r6_restart')
                cls2 = await claims(db)
                out['race_20']['restart_draw'] = {
                    'batch_id': after.batch_id,
                    'value': after.value,
                    'expected_value': vals[20],
                    'range': [after.bit_start, after.bit_end],
                    'claim_count': len(cls2),
                    'bits_claimed': (await svc2.status_snapshot(1))[
                        'ibm_pool']['bits_claimed'],
                    'newness': after.value not in vals[:20],
                }
            finally:
                await db.close()

            # ── 4. rollback when journal insert fails after claim write ───
            setup_config(cfg, mem, fallback=False)
            db = await fresh_db(td, 'rollback.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                vals = [11, 22, 33, 44]
                bid, _ = await insert_batch(svc, vals, job_id='OWN-RB-1')
                await db.db.execute(
                    "CREATE TRIGGER r6_boom BEFORE INSERT ON mca_random_draws "
                    "WHEN NEW.purpose = 'r6_boom' BEGIN "
                    "SELECT RAISE(ABORT, 'r6_boom'); END")
                await db.db.commit()
                failed = None
                try:
                    await svc._store.reserve_draw(
                        n=2,
                        meta={'chat_id': 5, 'purpose': 'r6_boom',
                              'policy_version': mrs.POLICY_VERSION,
                              'config_version': 'r6'},
                        config_fingerprint=svc._ibm_config_fingerprint(),
                        provider_ids=mrs.PROVIDER_STORAGE_IDS[
                            mrs.PROVIDER_ID_IBM])
                except Exception as exc:
                    failed = type(exc).__name__
                state_after_fail = {
                    'failed_exception': failed,
                    'claims': len(await claims(db)),
                    'draw_rows': int((await (await db.db.execute(
                        'SELECT COUNT(*) n FROM mca_random_draws')).fetchone())['n']),
                    'pool_claimed': (await pool_rows(db))[0]['bits_claimed'],
                    'batch_watermarks': dict(await (await db.db.execute(
                        'SELECT reserved_upto, consumed_upto FROM '
                        'mca_random_batches WHERE batch_id=?', (bid,))).fetchone()),
                }
                await db.db.execute('DROP TRIGGER r6_boom')
                await db.db.commit()
                ok_draw = await svc.draw_index(2, chat_id=5,
                                               purpose='r6_after_rb')
                cls_ok = await claims(db)
                out['rollback_journal_failure'] = {
                    'after_failure': state_after_fail,
                    'after_restore': {
                        'value': ok_draw.value,
                        'range': [ok_draw.bit_start, ok_draw.bit_end],
                        'claims': len(cls_ok),
                        'claim_range': [cls_ok[0]['bit_start'],
                                        cls_ok[0]['bit_end']],
                    },
                }
            finally:
                await db.close()

            # ── 5. idempotent duplicate deposits + late cancelled recovery ─
            setup_config(cfg, mem, fallback=False)
            db = await fresh_db(td, 'dup.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                vals = [0x1111, 0x2222, 0x3333]
                bid, batch = await insert_batch(svc, vals,
                                                job_id='OWN-DUP-1')
                dup_batch = mrs.AnuBatch(
                    values=list(vals), data_type='uint16', length=len(vals),
                    provider=mrs.PROVIDER_ID_IBM,
                    provenance=dict(batch.provenance, late_to_pool=True),
                    bits=bits_for([0x9999, 0x8888, 0x7777]))
                bid2 = await svc._ibm_deposit_batch(
                    dup_batch, svc._ibm_config_fingerprint(),
                    late_to_pool=True)
                pools = await pool_rows(db)
                batches_n = int((await (await db.db.execute(
                    'SELECT COUNT(*) n FROM mca_random_batches')).fetchone())['n'])
                out['duplicate_deposit'] = {
                    'same_batch_id': bid == bid2,
                    'pool_rows': len(pools),
                    'batch_rows': batches_n,
                    'bits_unchanged': json.loads(pools[0]['bits_json'])
                    == bits_for(vals),
                    'late_flag_first_wins': int(pools[0]['late_to_pool']),
                }
            finally:
                await db.close()

            setup_config(cfg, mem, fallback=False)
            rec_path = Path(td) / 'recover.db'
            db = await fresh_db(td, 'recover.db')
            try:
                backend = Backend('ibm_own_recover')
                vals = [0x1010, 0x2020, 0x3030, 0x4040]
                shots = bitstrings_for_values(vals)
                job = Job('OWN-RECOVER-1', shots, backend)
                service = RuntimeService([backend], {'OWN-RECOVER-1': job})
                client, sampler = make_client(service, job)
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                svc.set_ibm_client(client)
                store = TaskJobStore(db)
                row_id = await store.enqueue(
                    owner=mrs.IBM_JOB_OWNER, kind=mrs.IBM_JOB_KIND,
                    coalesce_key='random.ibm.active.0',
                    payload=json.dumps({'purpose': 'refill'}),
                    max_attempts=1)
                await store.mark_running(row_id)
                await store.save_checkpoint(row_id, cursor_token=json.dumps({
                    'job': 'OWN-RECOVER-1', 'state': 'submitted',
                    'shots': 256, 'qubits': 16,
                    'submitted_at': int(time.time()) - 5,
                    'values': 4, 'purpose': 'refill', 'plan': 'Open',
                    'config_fp': svc._ibm_config_fingerprint(),
                }), processed=0)
                await store.finish(row_id, status='cancelled',
                                   reason_code='cancelled', recovery=True)
            finally:
                await db.close()
            # restart: reopen before recovery
            db = await fresh_db(td, 'recover.db')
            try:
                svc2 = mrs.RandomSourceService(db, auto_refill=False,
                                               clock=Clock())
                svc2.set_ibm_client(client)
                started = await svc2._recover_ibm_jobs()
                await asyncio.gather(*list(svc2._ibm_recovery_tasks),
                                     return_exceptions=True)
                pools = await pool_rows(db)
                pool = pools[0] if pools else {}
                cur = await db.db.execute(
                    'SELECT batch_id, external_ref FROM mca_random_batches '
                    'WHERE provider=?', (mrs.PROVIDER_ID_IBM,))
                batch_rows = [dict(r) for r in await cur.fetchall()]
                raw_ext = (batch_rows[0]['external_ref'] or '') if batch_rows else ''
                try:
                    ext = json.loads(raw_ext) if raw_ext else {}
                except Exception:
                    ext = {'_raw': raw_ext, '_parse_error': 'truncated_or_invalid'}
                before_repeat_pools = len(pools)
                await svc2._recover_ibm_jobs()
                await asyncio.gather(*list(svc2._ibm_recovery_tasks),
                                     return_exceptions=True)
                draw = await svc2.draw_index(3, chat_id=88,
                                             purpose='r6_late')
                cls = await claims(db)
                row = await TaskJobStore(db).get(row_id)
                out['late_cancelled_recovery'] = {
                    'recovery_started': started,
                    'sampler_runs': len(sampler.runs),
                    'job_lookups': service.job_lookups,
                    'row_status': row.get('status'),
                    'pool_rows': len(pools),
                    'pool_rows_after_repeat': len(await pool_rows(db)),
                    'late_to_pool': int(pool.get('late_to_pool') or 0),
                    'job_id': pool.get('job_id'),
                    'backend': pool.get('backend'),
                    'bits_total': pool.get('bits_total'),
                    'external_ref': ext,
                    'draw': {
                        'provider_id': draw.provider_id,
                        'job_id': draw.job_id,
                        'value': draw.value,
                        'range': [draw.bit_start, draw.bit_end],
                        'source_kind': draw.source_kind,
                        'usage_class': draw.usage_class,
                    },
                    'claim_count': len(cls),
                    'claim_job': cls[0]['job_id'] if cls else None,
                }
            finally:
                await db.close()
            # restart after claim: next range not reissued
            db = await fresh_db(td, 'recover.db')
            try:
                svc3 = mrs.RandomSourceService(db, auto_refill=False,
                                               clock=Clock())
                next_draw = await svc3.draw_index(3, chat_id=88,
                                                  purpose='r6_late_2')
                out['late_cancelled_recovery']['after_restart_next'] = {
                    'value': next_draw.value,
                    'range': [next_draw.bit_start, next_draw.bit_end],
                    'claim_count': len(await claims(db)),
                }
            finally:
                await db.close()

            # ── 5b. pre-v67 legacy IBM batch (no pool row) ───────────────
            setup_config(cfg, mem, fallback=False)
            db = await fresh_db(td, 'legacy_ibm.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                val = [0x4321, 0x8765]
                await db.db.execute(
                    'INSERT INTO mca_random_batches (batch_id, provider, '
                    'data_type, length, values_json, reserved_upto, '
                    'consumed_upto, source, created_at, config_fingerprint, '
                    'external_ref) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                    ('legacy-ibm-own-1', mrs.PROVIDER_ID_IBM, 'uint16', 2,
                     json.dumps(val), 0, 0, 'quantum', 4000,
                     svc._ibm_config_fingerprint(),
                     '{"job":"LEGACY-IBM-1","backend":"old_hw","sim":false}'))
                await db.db.commit()
                d = await svc.draw_index(2, chat_id=77, purpose='r6_legacy')
                cls = await claims(db)
                out['legacy_ibm_batch'] = {
                    'deferred': bool(d.deferred),
                    'value': d.value, 'provider_id': d.provider_id,
                    'batch_id': d.batch_id, 'pool_id': d.pool_id,
                    'job_id': d.job_id, 'bit_start': d.bit_start,
                    'bit_end': d.bit_end, 'source_kind': d.source_kind,
                    'usage_class': d.usage_class,
                    'claims_count': len(cls),
                    'pool_rows': len(await pool_rows(db)),
                    'batch_watermark': dict(await (await db.db.execute(
                        'SELECT reserved_upto, consumed_upto FROM '
                        'mca_random_batches WHERE batch_id=?',
                        ('legacy-ibm-own-1',))).fetchone()),
                }
            finally:
                await db.close()

            # ── 6. v66 -> v67 additive migration/idempotence/old readers ──
            db = await fresh_db(td, 'migration.db')
            try:
                now = 1700000000
                await db.db.execute(
                    'INSERT INTO mca_random_batches (batch_id, provider, '
                    'data_type, length, values_json, reserved_upto, '
                    'consumed_upto, source, created_at, config_fingerprint, '
                    'external_ref) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                    ('legacy-own-1', 'anu', 'uint16', 2,
                     json.dumps([10, 20]), 0, 0, 'quantum', now, 'legacy-fp',
                     None))
                await db.db.execute(
                    'INSERT INTO mca_random_draws (draw_id, created_at, '
                    'chat_id, purpose, source, provider, batch_id, value, '
                    'candidates_json, pool_size, probability, policy_version, '
                    'selected_id, fallback_reason, config_version) '
                    'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    ('legacy-draw-1', now, 7, 'legacy', 'quantum', 'anu',
                     'legacy-own-1', 10, None, None, None, 'v1', '0',
                     None, '2.58.384'))
                await db.db.commit()
                await db.db.execute(f'DROP TABLE {mrs.IBM_CLAIMS_TABLE}')
                await db.db.execute(f'DROP TABLE {mrs.IBM_POOL_TABLE}')
                await db.db.execute(
                    'DELETE FROM schema_migrations WHERE version >= 67')
                await db.db.execute('PRAGMA user_version = 66')
                await db.db.commit()
            finally:
                await db.close()
            db = await fresh_db(td, 'migration.db')
            try:
                cur = await db.db.execute('PRAGMA user_version')
                uv = int((await cur.fetchone())[0])
                tables = {r['name'] for r in await (await db.db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
                mig67 = int((await (await db.db.execute(
                    'SELECT COUNT(*) n FROM schema_migrations '
                    'WHERE version=67')).fetchone())['n'])
                old_batch = dict(await (await db.db.execute(
                    'SELECT * FROM mca_random_batches WHERE batch_id=?',
                    ('legacy-own-1',))).fetchone())
                old_draw = dict(await (await db.db.execute(
                    'SELECT * FROM mca_random_draws WHERE draw_id=?',
                    ('legacy-draw-1',))).fetchone())
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                legume_reserve = await svc._store.provider_reserve()
                legume_last = await svc._store.last_batch_info()
                legume_stats = await svc._store.journal_stats()
                out['migration_v67'] = {
                    'user_version': uv,
                    'tables_created': [mrs.IBM_POOL_TABLE in tables,
                                       mrs.IBM_CLAIMS_TABLE in tables],
                    'migration_row_count': mig67,
                    'old_batch_preserved': old_batch.get('values_json') == '[10, 20]',
                    'old_draw_preserved': old_draw.get('value') == 10,
                    'old_reader_reserve': legume_reserve.get(mrs.PROVIDER_ID_ANU),
                    'old_reader_last_batch': legume_last.get('batch_id'),
                    'old_reader_stats': legume_stats,
                    'new_pool_rows': len(await pool_rows(db)),
                    'new_claims': len(await claims(db)),
                }
            finally:
                await db.close()
            db = await fresh_db(td, 'migration.db')
            try:
                mig67b = int((await (await db.db.execute(
                    'SELECT COUNT(*) n FROM schema_migrations '
                    'WHERE version=67')).fetchone())['n'])
                out['migration_v67']['second_init_migration67_count'] = mig67b
            finally:
                await db.close()

            # ── 7. Q-06 purity (IBM draw/dream/probability) + replay + PRNG fallback
            setup_config(cfg, mem, fallback=False)
            db = await fresh_db(td, 'purity.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                vals = [65535, 65534, 7, 9, 14, 20, 25, 30]
                bid, _ = await insert_batch(svc, vals, job_id='OWN-PURE-1')
                original_random = mrs.random.Random
                original_funcs = {name: getattr(mrs.random, name)
                                  for name in ('randrange', 'shuffle', 'choice',
                                               'sample', 'seed', 'random')}
                boom = {'n': 0}

                def _boom(*a, **k):
                    boom['n'] += 1
                    raise AssertionError('PRNG used on IBM direct path')

                class BoomRandom:
                    def __init__(self, *a, **k):
                        _boom()

                mrs.random.Random = BoomRandom
                for name in original_funcs:
                    setattr(mrs.random, name, _boom)
                purity_error = None
                try:
                    first = await svc.draw_index(3, chat_id=91,
                                                 purpose='r6_pure1')
                    second = await svc.draw_index(3, chat_id=91,
                                                  purpose='r6_pure2')
                    prob = await svc.draw_probability(chat_id=91,
                                                      purpose='r6_prob')
                except Exception as exc:
                    purity_error = f'{type(exc).__name__}: {exc}'
                    first = second = prob = None
                finally:
                    mrs.random.Random = original_random
                    for name, fn in original_funcs.items():
                        setattr(mrs.random, name, fn)
                pool = (await pool_rows(db))[0]
                stored = json.loads(pool['bits_json'])
                cls = await claims(db)
                replay = []
                for c in cls[:3]:
                    chunk = stored[c['bit_start']:c['bit_end']]
                    value = int(''.join(str(b) for b in chunk), 2)
                    replay.append({
                        'range': [c['bit_start'], c['bit_end']],
                        'value': value,
                        'index3': mrs.map_value_to_index(value, 3, 65536),
                    })
                recent = await svc.recent_draws(limit=10)
                snap = await svc.status_snapshot(1)
                # Dream quantum pick from a second batch with boom active.
                db_dream = await fresh_db(td, 'dream.db')
                try:
                    svc_d = mrs.RandomSourceService(db_dream, auto_refill=False,
                                                    clock=Clock())
                    add_vals = [3, 8, 13, 18, 23, 28, 33, 38, 43, 48]
                    await insert_batch(svc_d, add_vals,
                                       job_id='OWN-DREAM-PURE')
                    # primary IBM/key empty already in cfg; fallback false
                    cfg[mrs.SETTING_KEY] = ''
                    cfg[mrs.SETTING_PRIMARY_PROVIDER] = mrs.PROVIDER_ID_IBM
                    src = await svc_d.build_dream_source(321, k_hint=2,
                                                         chat_id=92)
                    mrs.random.Random = BoomRandom
                    for name in original_funcs:
                        setattr(mrs.random, name, _boom)
                    dream_error = None
                    try:
                        picked, meta = src.pick(list(range(7)), chat_id=92,
                                                purpose=mrs.PURPOSE_LESS_STUDIED,
                                                k=2)
                    except Exception as exc:
                        dream_error = f'{type(exc).__name__}: {exc}'
                        picked, meta = None, None
                    finally:
                        mrs.random.Random = original_random
                        for name, fn in original_funcs.items():
                            setattr(mrs.random, name, fn)
                finally:
                    await db_dream.close()
                out['purity'] = {
                    'purity_error': purity_error,
                    'prng_calls_during_direct': boom['n'],
                    'first': None if first is None else {
                        'value': first.value, 'index': first.index,
                        'attempts': first.attempts,
                        'source_kind': first.source_kind,
                        'source_impl': first.source_impl,
                        'provider_id': first.provider_id,
                        'job_id': first.job_id,
                        'range': [first.bit_start, first.bit_end],
                    },
                    'second': None if second is None else {
                        'value': second.value, 'index': second.index,
                        'source_kind': second.source_kind,
                        'range': [second.bit_start, second.bit_end],
                    },
                    'probability': None if prob is None else {
                        'value': prob.value, 'source_kind': prob.source_kind,
                        'source_impl': prob.source_impl,
                        'provider_id': prob.provider_id,
                        'range': [prob.bit_start, prob.bit_end],
                    },
                    'claims': [
                        {'range': [c['bit_start'], c['bit_end']],
                         'job_id': c['job_id'],
                         'source_kind': c['source_kind']}
                        for c in cls[:4]],
                    'replay': replay,
                    'replay_first_match': bool(first and replay and any(
                        r['range'] == [first.bit_start, first.bit_end]
                        and r['value'] == first.value
                        and r['index3'] == first.index for r in replay)),
                    'journal_sources': sorted({r['source'] for r in recent}),
                    'journal_providers': sorted({r['provider'] for r in recent}),
                    'status_source_kind': snap.get('source_kind'),
                    'status_ibm_pool': snap.get('ibm_pool'),
                    'dream': {
                        'picked': picked,
                        'meta': {k: (meta or {}).get(k) for k in (
                            'source', 'provider', 'provider_id', 'source_impl',
                            'source_kind', 'batch_id', 'draw_ids',
                            'reserved', 'used')} if meta else None,
                        'dream_error': dream_error,
                    },
                }
            finally:
                await db.close()

            # PRNG fallback distinct and deferred no_draw
            setup_config(cfg, mem, fallback=True)
            cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
            cfg[mrs.SETTING_KEY] = ''
            db = await fresh_db(td, 'prng.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                pr = await svc.draw_index(5, chat_id=93,
                                          purpose='r6_prng')
                prp = await svc.draw_probability(chat_id=93,
                                                 purpose='r6_prng_p')
                snap = await svc.status_snapshot(1)
                rows = await svc.recent_draws(limit=5)
                src = await svc.build_dream_source(11, k_hint=2, chat_id=93)
                picked, meta = src.pick(list(range(4)), chat_id=93,
                                        purpose=mrs.PURPOSE_LESS_STUDIED, k=2)
                out['prng_fallback'] = {
                    'draw_source': pr.source, 'draw_provider': pr.provider,
                    'draw_source_kind': pr.source_kind,
                    'draw_usage_class': pr.usage_class,
                    'draw_provider_id': pr.provider_id,
                    'draw_entropy_class': pr.entropy_class,
                    'draw_source_impl': pr.source_impl,
                    'prob_source_kind': prp.source_kind,
                    'prob_provider': prp.provider,
                    'status_source_kind': snap.get('source_kind'),
                    'journal': [{
                        'source': r['source'], 'provider': r['provider'],
                        'fallback_reason': r['fallback_reason']} for r in rows[:2]],
                    'dream_source_kind': meta.get('source_kind'),
                    'dream_provider_id': meta.get('provider_id'),
                    'dream_source': meta.get('source'),
                }
            finally:
                await db.close()
            setup_config(cfg, mem, fallback=False)
            cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
            cfg[mrs.SETTING_KEY] = ''
            db = await fresh_db(td, 'deferred.db')
            try:
                svc = mrs.RandomSourceService(db, auto_refill=False,
                                              clock=Clock())
                dr = await svc.draw_index(5, chat_id=94,
                                          purpose='r6_deferred')
                snap = await svc.status_snapshot(1)
                out['deferred'] = {
                    'deferred': dr.deferred, 'reason': dr.reason,
                    'source_kind': dr.source_kind,
                    'status_source_kind': snap.get('source_kind'),
                    'is_quantum_direct': dr.source_kind
                    == mrs.SOURCE_KIND_QUANTUM_DIRECT,
                }
            finally:
                await db.close()

        out['static_audit'] = await static_audit()
        out['source_kinds'] = {
            'ibm': mrs.source_kind_for('quantum', mrs.PROVIDER_ID_IBM),
            'prng': mrs.source_kind_for('pseudorandom', None),
            'deferred': mrs.source_kind_for('deferred', None),
        }
    finally:
        mrs._hot_setting = old_hot
        mrs._read_memory_setting = old_mem
        reset_task_supervisor()
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == '__main__':
    asyncio.run(main())
