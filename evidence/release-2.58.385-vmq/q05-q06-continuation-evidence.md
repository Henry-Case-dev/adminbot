# VMQ-ONTO-01 continuation on production 2.58.384 (Q-05 / Q-06)

- **Worktree/branch:** `feature/vmq-onto-01-next`
- **Base:** `02f97bee4434edf73187a90f573c927cec162b73` (production 2.58.384
  evidence HEAD; deployed runtime `38c4ecb0`; includes combined audit 23.12,
  Action Router addendum, updated owner `AGENTS.md`, R06 2.58.382 and VMQ
  Q-02/Q-03/QAN consumer influence 2.58.384)
- **Product candidate:** `704e394164fc824799d48f92dd6f2f5db5cee46c`
- **Scope:** bounded next local slice from `requirements-map.json`:
  Q-05 dedicated IBM measured-bit pool with atomic full bit-range claims and
  restart/cancel/rollback recovery; Q-06 IBM direct-path purity, deterministic
  replay from stored bits and separate PRNG `source_kind`. No UI/JS/prompt/
  personality/Style/settings/PERMsoc changes, no production writes, no deploy,
  no version bump, no real IBM/QPU/paid/network calls and no secrets.
- **Mode:** controlled local production handlers (`RandomSourceService`,
  `RandomStore`, `IbmQuantumRuntimeClient`, `TaskJobStore`) + temporary SQLite
  + scripted external IBM runtime boundary.

## 1. Reconciliation against current 2.58.384 code

Already delivered and **not** duplicated/re-inflated here:

- R04/R05B QRNG provider selector/fallback/reserve/admin/status and IBM P5
  durable `task_jobs` lifecycle, on-demand-first Q-03 events, Q-02 failover
  truth, QAN consumer influence I-01..I-06/Q-09, combined audit 23.12, Action
  Router and R06 2.58.382.
- `plans/features/vmq-onto-01/requirements-map.json` actual additional-row
  counts before this slice: **27 VERIFIED / 14 REVIEW / 7 READY_FOR_LIVE /
  24 PENDING** (72 rows). The map's historical `counts_2026_12_03_d1` block is
  preserved as history.
- Prior continuation residual explicitly left Q-05/Q-06 pool race/purity
  replay unimplemented; current 2.58.384 IBM path stored packed values in the
  shared `mca_random_batches` table without a separate IBM bit pool, bit-range
  claim ledger, `late_to_pool` provenance or explicit `source_kind`.

## 2. Implemented mechanisms (existing owners only)

### Q-05 — dedicated IBM pool, atomic full bit-range claims, recovery

- `services/mca_random_source.py` owner DDL + additive schema v67 in
  `services/database.py` (`ibm_bit_pool_v67`):
  - `mca_ibm_bit_pool` — one row per real IBM job/batch with ordered debiased
    bits (`bits_json`), `bits_total`, `bits_claimed`, `bit_width=16`,
    `job_id`, `backend`, `measured_at`, `submitted_at`, `late_to_pool`,
    `source_kind`, `config_fingerprint`;
  - `mca_ibm_bit_claims` — immutable full-range claims with `pool_id`,
    `job_id`, `bit_start`, `bit_end`, `value_start`, `value_count`,
    `usage_class`, `purpose`/`chat_id`/`run_id`, `source_kind`.
  - Existing tables/rows are not rewritten; old code does not read new tables.
- `AnuBatch.bits` is filled by `IbmQuantumRuntimeClient._batch_from_result`
  with the exact ordered debiased bits; `RandomStore.insert_batch` creates the
  separate IBM pool row in the same transaction as the batch for IBM deposits
  (including resume/recovery deposits). Duplicate deterministic deposit is
  idempotent (`INSERT OR IGNORE` by deterministic `ibm_<sha256(job_id)>`
  batch/pool id).
- `_ibm_deposit_batch(..., late_to_pool=True)` is used by recovery; a
  cancelled/expired job completed after its original operation is recorded in
  the pool with `late_to_pool=1` and never rewrites the old run.
- `RandomStore.reserve_draw` / `reserve_chunk` claim a full bit range
  (`value_start*16 .. (value_start+take)*16`) through `_claim_ibm_range` inside
  the same `write_transaction` as batch watermark and draw journal:
  - explicit overlap query against `mca_ibm_bit_claims`;
  - contiguous watermark CAS on `mca_ibm_bit_pool.bits_claimed`;
  - any partial write failure raises internal `_ReservationAbort` and rolls
    the whole transaction back (no lost/reissued bits);
  - concurrent requests serialize via existing single-writer transaction, get
    disjoint contiguous ranges; persisted claims survive restart and are never
    reissued.
- `ReservedDraw`/`ReservedChunkValue`/`DrawResult` carry additive
  `pool_id`, `job_id`, `bit_start`, `bit_end`, `usage_class`, `source_kind`.
- Read-only `RandomStore.ibm_pool_snapshot()` (no raw bits/fingerprint/secrets)
  exposes `pools`, `bits_total`, `bits_claimed`, `bits_ready`, `claims`,
  `late_to_pool_pools`, `last_measured_at`, `last_job_id`, `last_backend`,
  `last_claim_at`, `usage_classes`, `source_kind`; `status_snapshot` and
  `StatusService.random_source_snapshot` include `ibm_pool` and provider pool
  counters. This is a backend prerequisite only — S-02 UI separation remains
  PENDING.

### Q-06 — direct IBM purity, replay and separate PRNG `source_kind`

- Explicit constants/helper `SOURCE_KIND_QUANTUM_DIRECT = "quantum_direct"`,
  `SOURCE_KIND_PRNG_FALLBACK = "prng_fallback"`, `source_kind_for()`.
- `DrawResult` and `CoreDreamRandomSource` metadata carry `source_kind`;
  status snapshot exposes effective `source_kind`.
- IBM direct path uses deterministic ordered bits/von Neumann debias/pack and
  pool claims; no `random.Random`, `numpy.random`, `secrets`, seed expansion,
  XOR with PRNG or pseudorandom shuffle. Explicit local PRNG fallback remains
  separate and is labelled `prng_fallback`; journal keeps
  `source=pseudorandom`, `provider=python-random`, `provider_id=null`,
  `entropy_class=null`.
- Deterministic replay from stored `mca_ibm_bit_pool.bits_json` and claim bit
  range reproduces the exact value/index (including rejection-sampling
  rejection of value 65535 in the same draw and honest journaling).

## 3. Row mapping and evidence

| Row | Local implementation | Tests | Probe/artifact | Status |
|---|---|---|---|---|
| **Q-05** | Separate IBM pool/claim layer + recovery/late flag + atomic rollback + backend status split | `tests/test_vmq_q05_q06_ibm_pool.py` (pool/deposit, concurrent race, restart no-reissue, transaction rollback, cancelled/late recovery, dream chunk) | `plans/features/vmq-onto-01/evidence/vmq-q0-ibm/pool-race-restart.json`; `continuation-2.58.384/probe-ibm-pool.json` | **PENDING → REVIEW** |
| **Q-06** | `source_kind` separation, PRNG-free IBM direct draw/dream, deterministic replay from bits/claims, code-path audit | same test file (`random.Random` boom during draw/dream, replay, PRNG `source_kind`) | `plans/features/vmq-onto-01/evidence/vmq-q0-ibm/purity-replay-audit.md`; `continuation-2.58.384/probe-ibm-pool.json` | **PENDING → REVIEW** |

Probe scenarios (machine-readable, reproducible via
`python plans/features/vmq-onto-01/evidence/continuation-2.58.384/probe_ibm_pool.py`):

- `q05_deposit_claims_ranges`: 4-value IBM deposit → pool 64 bits, four
  contiguous 16-bit claims, exhaustion deferred (no fake PRNG), no overlap.
- `q05_concurrent_claims_restart`: 12 concurrent draws → 12 unique claim IDs,
  ranges `0..16 .. 176..192`, restart → next claim `192..208` value 112, no
  reissue.
- `q05_rollback_after_partial_claim`: exception after partial claim insert →
  0 claims, 0 claimed bits, reserve 3, next draw claims `0..16`.
- `q05_late_cancelled_recovery_pool`: cancelled job with known ID recovered →
  one pool row `late_to_pool=true`, 0 sampler calls, repeated recovery no
  duplicate, pool claim works with `job_id`/`source_kind`.
- `q05_dream_chunk_claim`: dream chunk claims contiguous `0..160` (10*16) and
  next draw starts at 160.
- `q06_ibm_direct_no_prng_replay`: `random.Random` raises during draw →
  `purity_ok=true`; replay from stored bits yields `65535→null`, `4→index 4`,
  `9→index 4` matching draws; status `quantum_direct`.
- `q06_prng_fallback_separate_source_kind`: fallback `source_kind=prng_fallback`,
  `provider=python-random`, no entropy class/provider id.
- `q06_static_audit`: no `numpy`/`secrets` imports; `random.Random` only in
  explicit PRNG fallback methods and separate Q-07 null calibration; no
  unexpected direct-path calls.

## 4. Checks and results (product candidate `704e39416`)

| Check | Result |
|---|---|
| New `tests/test_vmq_q05_q06_ibm_pool.py` | **8 passed** |
| Focused affected VMQ/QRNG/MCA-10a/status/QND suite (27 files) | **490 passed, 7 failed** — all 7 are pre-existing base classes: p1 migration tests hardcode max step 48 (x2), stale `_no_health` signature/status-catalog fixtures (x4), pinned reason-code count (x1); candidate-induced **0** |
| Combined audit 23.12 (10 files incl. rendered `test_chat_links_ui_e2e.py`) | **358 passed** |
| R06 focused 15 files | **614 passed** |
| R06 simulator matrix | **73 IDs / 231 runs: 231 passed, 0 failed** |
| R06 baseline compare | **7 fixed, 0 candidate failures** |
| Smoke (status/QND/R05B/QRNG/shop/selfdiag/P0 prompts; 20 files) | **338 passed** |
| Migration-affected (`test_lp_combined_integration_01` updated for additive v67, `test_ur_c_sched`, startup migrations) | **55 passed, 2 failed** — 2 pre-existing unrelated `SyntaxError` from BOM in untouched `services/image_credits.py`; v67 upgrade/idempotence assertions pass |
| JS | `node --check web/app.js` OK; 7 focused QRNG/R04-04 JS tests passed |
| Compile/diff | `py_compile` changed modules/test/probe OK; `git diff --check` clean |
| Rendered/UI | no web/UI/JS files changed; rendered chat-links suite passed; visual gate not applicable (pure backend/additive status payload) |

## 5. Residual / honest limits

- Q-05/Q-06 moved only **PENDING → REVIEW**: live/preprod provider/hardware
  evidence and independent Reviewer approval are still required; no VERIFIED
  claim.
- Real IBM credentials/QPU/hardware acceptance remains **blocked_external**
  (Q-04/QM-08); probe explicitly records `external_hardware_live=false`,
  `network_used=false`, `qpu_jobs_submitted=false`, `real_credentials_used=false`.
- Adaptive wait / `fresh_used` / `inflight_shared_used` / `pooled_used`
  deadline accounting from Q-03 and S-01..S-03 / U-01..U-02 / QM live rows
  remain on their existing map rows (not claimed here; `ibm_pool` snapshot is
  backend data only, not UI acceptance).
- Counts after slice: **27 VERIFIED / 16 REVIEW / 7 READY_FOR_LIVE / 22 PENDING**
  (72 additional rows); `slice-graph.json` remains absent (honest).
- No deploy, production writes, version bump, real Telegram/Stars/QPU/live
  product LLM, secrets or other worktrees touched.
