# VMQ-ONTO-01 round 6 — independent review: Q-05 / Q-06 candidate

## Verdict

**PASS — engineering release readiness confirmed for VMQ Q-05/Q-06 candidate product `704e394164fc824799d48f92dd6f2f5db5cee46c` (branch HEAD `61376bbcc482e274ecf86bbd5037af282d45440b`).**

No concrete blocker was found in the Q-05/Q-06 local candidate. The separate
IBM measured-bit pool, full bit-range claims, concurrent/restart/cancel/
rollback recovery, IBM direct-path PRNG purity, deterministic replay and
separate PRNG `source_kind` all passed independent probes and tests. Live
preprod/QPU evidence and real Q-04/QM-08 hardware acceptance remain external
and unclaimed; Q-05/Q-06 stay **REVIEW**, not VERIFIED.

Reviewed state (read-only):
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/vmq-onto-01-next-9119f139c7e2-24c97d5c`;
- Branch `feature/vmq-onto-01-next`; HEAD `61376bbcc482e274ecf86bbd5037af282d45440b`,
  tree `13cb7f7d4ff098e11f3feb8fc58744bb5645a371`; worktree clean;
- `HEAD == origin/feature/vmq-onto-01-next`;
- base production 2.58.384 `02f97bee4434edf73187a90f573c927cec162b73` and
  product candidate `704e394164fc824799d48f92dd6f2f5db5cee46c` are ancestors;
- no product edits, deploy, version bump, network/IBM/QPU/paid calls or secrets
  used by reviewer.

## 1. Q-05 independent verification

Own probe `independent_probe_r6.py` / `.json` uses real production
`RandomSourceService`/`RandomStore`/`IbmQuantumRuntimeClient`/`TaskJobStore`
on temporary SQLite; only the external IBM runtime boundary is scripted.

- **Real client deposit → separate pool / measured bits:** the real
  `IbmQuantumRuntimeClient.fetch` path executed a scripted hardware job
  (256 shots, 16 qubits, `simulator=False`), debiased/packed 48 bits and
  deposited one `mca_ibm_bit_pool` row with `job_id=OWN-CLIENT-JOB-1`,
  `backend=ibm_own_hw`, `bits_total=48`, `bit_width=16`,
  `source_kind=quantum_direct`, `late_to_pool=0`. Stored `bits_json` matched
  the exact expected 48 measured/debiased bits (`pool_bits_match_batch=true`).
  Three draws returned `0x1234`, `0xABCD`, `0x00FF` with claims
  `0..16`, `16..32`, `32..48`, matching `job_id`/`pool_id`; exhaustion became
  `deferred=true`, no PRNG value invented.
- **Simulator / quasi rejection:** scripted simulator backend failed with
  `no_backend`; `quasi_dists` result failed with `validation_failed`; both left
  0 pool rows and 0 batch rows. No simulator/average result enters the pool.
- **Concurrent claims (20 concurrent claimers > 12):** 20 unique draw IDs and
  20 unique values; 20 claims with contiguous non-overlapping ranges
  `0..16 … 304..320`, `bits_claimed=320/480`, `bits_ready=160`,
  `provider_reserve=10`. Restart on the same DB consumed `320..336` (value
  320), adding claim 21 with no reissue.
- **Transaction rollback:** a SQLite trigger aborted the draw-journal insert
  after the claim update; the whole transaction rolled back (`claims=0`,
  `draw_rows=0`, `bits_claimed=0`, batch watermarks `0/0`). After removing the
  trigger the next draw claimed `0..16` once (value 11).
- **Idempotent deposit:** repeated deposit for the same job produced the same
  deterministic batch ID, exactly 1 batch row and 1 pool row, and preserved
  the original bits.
- **Late/cancelled recovery:** a cancelled durable IBM job with stored cursor
  was recovered with `recovery_started=1`, 0 sampler calls, 1 pool row,
  `late_to_pool=1`, `job_id/backend` preserved; repeated recovery did not
  duplicate the pool row. First pooled draw claimed `0..16` with
  `job_id=OWN-RECOVER-1`; after restart the next draw claimed `16..32`
  (no reissue).
- **Dream chunk:** candidate test plus independent pool path confirm one
  contiguous chunk claim and next draw advancing past the full claimed range.
- **Additive schema v67:** rewound a DB to `PRAGMA user_version=66` without
  pool tables, with legacy batch/draw rows; re-initialization created both
  `mca_ibm_bit_pool` and `mca_ibm_bit_claims`, recorded migration version 67
  exactly once, preserved legacy rows, and old readers (`provider_reserve`,
  `last_batch_info`, `journal_stats`) continued working; second init left one
  migration row. Candidate `tests/test_lp_combined_integration_01.py` and
  `test_t5150_startup_migrations_round1046.py`/`test_ur_c_sched.py` passed
  (24 passed).

## 2. Q-06 independent verification

- **Static audit:** no `numpy` import, no `secrets` import; `random.Random`
  appears only in `CoreDreamRandomSource.pick` (explicit pseudorandom branch),
  `_prng_index_draw`, `_prng_probability_draw` and separate Q-07
  `null_thresholds`; no unexpected random-module calls on direct paths.
- **Runtime purity:** monkeypatching `mrs.random.Random` and
  `randrange/shuffle/choice/sample/seed/random` to raise during IBM direct
  `draw_index` (including 65535 rejection then 65534 accepted), `draw_probability`
  and `build_dream_source`/`pick` produced `prng_calls_during_direct=0` and no
  error. Results were `source_kind=quantum_direct`, `provider_id=ibm_quantum`,
  `source_impl=ibm-quantum`; journal rows were only `source=quantum`,
  `provider=ibm_quantum`.
- **Replay:** reconstructing each claim's 16-bit chunk from stored pool
  `bits_json` reproduced the exact drawn value/index (`65535→null` rejected,
  `65534→index 2`, `7→index 1`), and claim ranges matched draws. The saved
  pool bits + claim range are sufficient for deterministic replay; no seed was
  required.
- **PRNG fallback labeling:** with no provider stock and explicit fallback
  enabled, draws/probability returned `source=pseudorandom`,
  `provider=python-random`, `source_kind=prng_fallback`, `provider_id=null`,
  `entropy_class=null`; journal rows were `source=pseudorandom` /
  `provider=python-random`; dream meta also reported `prng_fallback`. Status
  reported `source_kind=prng_fallback`; deferred/no-stock status reported
  `no_draw`. PRNG is never mislabeled IBM/quantum.
- **Status safety:** snapshot with an IBM pool exposed additive
  `source_kind`/`ibm_pool` counters (bits total/claimed/ready, claims,
  usage classes, last job/backend/measured_at, late flag) and no raw API key,
  CRN, `bits_json` or config fingerprint.

Candidate probe rerun (`candidate_probe_rerun.json` / `.log`) reproduced all 8
claimed scenarios and recorded `external_hardware_live=false`,
`network_used=false`, `qpu_jobs_submitted=false`, `real_credentials_used=false`.

## 3. Tests and regression

- `tests/test_vmq_q05_q06_ibm_pool.py`: **8 passed** (`new_tests.log`).
- Own focused affected set (25 VMQ/QRNG/R04/R05B/Q07/QND/status/MCA10a files):
  **482 passed, 7 failed** (`focused_25.log`). All 7 failures are pre-existing
  baseline classes and reproduce independently on production parent `02f97bee`
  (`baseline_7_on_base.log`, 7 failed same nodes): 2× P1 migration hardcoded
  max step 48, 4× stale status/`_no_health`/catalog fixtures, 1× pinned
  reason-code count. Candidate-induced failures: **0**.
- Combined audit 23.12 (10 files incl. rendered chat-links UI): **358 passed**
  (`combined_10.log`).
- R06 simulator matrix: **73 IDs / 231 runs — 231 passed, 0 failed**
  (`r06_matrix.log`, `r06-scenarios/`).
- R06 baseline compare probes: **7 fixed, 0 candidate failures**
  (`r06_baseline.log`).
- R06 closure/personality tests: **31 passed** (`r06_tests.log`).
- Migration/startup affected set: **24 passed** (`migration_affected.log`).
- JS: `node --check web/app.js` OK; 7 focused QRNG/R04-04 JS tests OK
  (`js_checks.log`).
- `py_compile`/compile of changed modules/test/probe OK; `git diff --check`
  clean (`branch_identity.log`).

## 4. Preserved prior PASS, scope and map honesty

- Prior accepted evidence remains preserved: combined audit round 4
  (`399406308`), integration recheck (`671ff615`), VMQ round 5 (`deb5874d3`)
  and VMQ integration (`0d4dddf6`, merge `37b9e0035`).
- Product diff `02f97bee..704e39416` touches only
  `services/mca_random_source.py`, `services/database.py`,
  `services/status_service.py`, `tests/test_vmq_q05_q06_ibm_pool.py`,
  `tests/test_lp_combined_integration_01.py` (plus evidence/map/README in
  HEAD). No prompt/personality/Style/settings/PERMsoc/web/UI/JS changes;
  `APP_VERSION` remains `2.58.384`.
- Map/evidence (`branch_identity.log` and hash audit): Q-05/Q-06 are **REVIEW**
  only; Q-02/Q-03/Q-04/QM-07/QM-08 remain PENDING; counts are
  **27 VERIFIED / 16 REVIEW / 7 READY_FOR_LIVE / 22 PENDING** (72 additional
  rows); `plans/features/vmq-onto-01/slice-graph.json` remains absent; all
  summary artifact SHA-256 values match disk.
- Architecture/no-fitting check: the change extends the existing
  `RandomSourceService`/`RandomStore` and owner DDL, adds no parallel runtime,
  catalog, scheduler, prompt hint, example-specific rule or new quota; pool
  claims are general bit-range/watermark invariants verified on scripts with
  independent values/job IDs.

## 5. Residual / live notes (non-blocking)

- Q-05/Q-06 `live_required` preprod evidence and real IBM QPU hardware remain
  external PENDING (`Q-04`/`QM-08` blocked_external); no real IBM credentials,
  QPU jobs or paid calls were used, and this review does not claim Q-04
  `shots`/`is_simulator` live provenance or VERIFIED status. Simulator/quasi
  rejection was verified at the client boundary; the new pool row records
  `job_id`, `backend`, timestamps, `late_to_pool`, `bits_total` and
  `source_kind`, while explicit `shots`/`is_simulator` columns remain Q-04
  pending.
- Pre-existing `_ibm_external_ref` truncation in `RandomStore.insert_batch`
  (`[:200]` on the legacy `external_ref` column) still produces truncated
  legacy batch provenance JSON for long real job payloads; this is unchanged
  from base `02f97bee` and is not used by the new pool/claims path.
- Pre-v67 IBM batch rows without stored `bits` have no pool row; old-path
  consumption remains watermark-protected but does not create a new claims
  row (observed in `legacy_ibm_batch` probe). New deposits and late recovery
  all create pool rows/claims. If legacy real IBM stock exists in production,
  backfill/claim enforcement belongs to Q-04/preprod live handling; not a
  blocker for the reviewed new Q-05/Q-06 local candidate.
- No deploy, production writes, version bump, Telegram/real-LLM/QPU tests or
  fixes were performed by reviewer.

## Raw files

- `REVIEW.md` — this review.
- `independent_probe_r6.py`, `independent_probe_r6.log`,
  `independent_probe_r6.json` — own Q-05/Q-06 production-handler probe.
- `candidate_probe_rerun.json`, `candidate_probe_rerun.log` — candidate probe
  rerun with external output path.
- `new_tests.log`, `focused_25.log`, `baseline_7_on_base.log`,
  `combined_10.log`, `migration_affected.log`, `r06_matrix.log`,
  `r06-scenarios/`, `r06_baseline.log`, `r06_tests.log`, `js_checks.log`.
- `branch_identity.log` — branch/worktree/ancestor/diff/compile/map hash checks.
