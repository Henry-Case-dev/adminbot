# VMQ-ONTO-01 continuation on production 2.58.380 (Q-02/Q-03)

- **Worktree/branch:** `feature/vmq-onto-01-continuation`
- **Base:** `535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c` (production 2.58.380 evidence HEAD; deployed runtime `ea59aa85e`)
- **Product candidate (this slice):** `cd57fbc1b58a48c7f8f35182ba247a4b2fcaea5e`
- **Scope:** bounded next executable slice from `requirements-map.json`:
  Q-03 IBM on-demand-first decision/events while `primary=ibm_quantum`,
  and Q-02 selection/fallback order visibility in events (+ `stale_config`
  reason for quarantined old-config stock). No UI, prompts, personality,
  Style/settings/personality/PERMsoc/R04/R05B/R06/shop/self-diag changes.
- **Mode:** controlled local adapter/database probe; no network, no real paid
  QPU job, no production/DB writes, no credentials or private data.

## 1. Map reconciliation against current 2.58.380 code

Map snapshot read from the current workspace (untracked planning artifact,
copied into this commit for the requested update): 72 additional requirements
plus 1 required item `VMQ-A-01`; statuses before this slice:
**28 VERIFIED, 7 REVIEW, 7 READY_FOR_LIVE, 31 PENDING** (same after; see §5).

Current code already contains later R04/R05B work absent when the main map's
`reconciliation_2_58_198_2026_11_13` was written:

- QRNG provider registry/adapters (IBM/ANU/LfDR), selector/fallback contract,
  provider admin fields/masks/checks, IBM P5A/P5B durable job lifecycle,
  R04-04 provider diagnostics/fallback attribution, R05B empty-reserve/chain
  semantics and provider reserve split are implemented; the companion
  `requirements-map-qrng-recovery-2026-11-17.json` already carries their
  verified/ready/review states and deployed evidence (up to 2.58.291 and later
  releases/R05B).
- VMQ-TIME-09 per-run year coverage UI (`status-analytics.js`, turn
  diagnostics), VMQ-TIME-01..03/07/09 (`READY_FOR_LIVE`), NEXT-01..05 and
  provider-admin 2026-11-29 review artifacts are already present; they were
  not reimplemented.
- Actual remaining local gaps found in this audit:
  1. **Q-03** — no on-demand-first decision/event on a draw when primary is
     IBM. Existing code only had background/watermark refill; no
     `attempted_fresh` / `joined_inflight` / `not_submitted(reason)` trace and
     no explicit join classification. Implemented here.
  2. **Q-02** — persistence/order/skip reasons existed, but
     `random_fallback` carried only `blocker/deferred`; provider-to-provider
     fallback was not emitted as a notable event; quarantined old-config
     stock produced generic `reserve_empty` instead of a stale reason.
     Implemented here.
- Not claimed/reconciled here (no status inflation): Q-04/QM-08 remain
  `blocked_external` on real IBM credentials/QPU; Q-05/Q-06/Q-09,
  S-01..S-03, U-01..U-02, I-01..I-06, R-01..R-04 and remaining live rows
  still require their own local increments, independent review and/or real
  live/provider evidence. Provider-management rows are covered by existing
  P3–P5/R04-04/R05B evidence, not re-marked VERIFIED by this Builder slice.

## 2. Implemented behavior

### Q-03 — IBM on-demand-first decision (`services/mca_random_source.py`)

- `RandomSourceService._ibm_demand_first` runs on eligible quantum draws
  (`draw_index`, `draw_probability`, `build_dream_source`) when the selected
  mode is `quantum` and effective primary is `ibm_quantum`, automatically
  (no manual mode switch). It never awaits a QPU job in the draw path.
- Decision taxonomy in durable notable event `random_ibm_demand` (component
  `random`, stage `demand`, registered in `services/mca_process_registry.py`):
  - `attempted_fresh` — no active IBM job/recovery, IBM configured and limits
    allow; creates ONE background refill via the existing
    `_schedule_refill(selection, force=True, demand=...)` / TaskSupervisor
    path (existing `refill_if_needed(force=True)`, durable `task_jobs`,
    coalesce and daily limits preserved);
  - `joined_inflight` — an active durable IBM job row or recovery is already
    running; no new submit (job/task ids recorded, config isolated);
  - `not_submitted` with truthful reason (`provider_unconfigured`,
    `dependency_missing`, `auth_failed`, `permission_denied`,
    `invalid_instance`/`invalid_region`/`invalid_channel`, `circuit_open`,
    `daily_job_limit`, `daily_usage_limit`, `refill_disabled`, `throttled`,
    etc.); no silent fake success;
  - `job_submitted` — emitted at actual `sampler.run` submission via a new
    optional `on_submitted` callback through `IbmQuantumRuntimeClient.fetch`
    → `_run_durable` → `_submit_and_wait` → `_run_on_backend` (not after
    completion), with `job_id`; existing `random_batch` success also carries
    `job_id` in its safe entity ids. A non-callback/synthetic path
    (tests) still records `job_submitted` from provenance.
- No second scheduler/service/provider; uses existing RandomSourceService,
  TaskSupervisor/task_jobs, IBM client, gates, limits and cooldown.
- `refill_if_needed`/`_do_refill`/`_do_ibm_refill` accept optional `demand`
  context only for truthful event reporting; no limits/quota/provider
  behavior changed. `_schedule_refill` now returns whether it created a task
  and records skip reason for honest `not_submitted`.

### Q-02 — selection/fallback event truth

- `random_fallback` now carries `transition` (`prng` / `provider` / `defer`)
  and, when triggered by a draw with `ProviderResolution`, persisted
  `selected_source`, `effective_source`, `primary_provider`,
  `resolved_primary`, `effective_provider`, `effective_order`,
  `fallback_order`, `fallback_order_mode`, `fallback_reason`, `skip_reasons`.
- Provider-to-provider failover (e.g. IBM unconfigured / ANU auth/429/invalid
  timeout/stale → LfDR) emits one notable provider transition (not spam per
  draw) with `reason_code=fallback_engaged`; PRNG transition remains
  `random_fallback` once per transition.
- `stale_config` reason distinguishes provider physical stock quarantined by
  old config fingerprint from ordinary `reserve_empty` when a provider is
  configured but has no usable current-config stock.
- PRNG remains outside provider registry/order; `effective_provider` is null
  or an allowed provider id, never `python-random`.

## 3. Evidence artifacts

- `plans/features/vmq-onto-01/evidence/vmq-q0-ibm/demand-first-events.json`
  — 6 probe scenarios: `unconfigured`, `auth_failed`, `daily_job_limit`,
  `attempted_fresh`, `joined_inflight`, `job_submitted`; includes sanitized
  events, tasks count and explicit `external_hardware_live=false`.
- `plans/features/vmq-onto-01/evidence/vmq-q0/failover-matrix.json`
  — 6 scenarios: `unconfigured`, `auth_failed`, `quota_exhausted` (429),
  `validation_failed` (invalid JSON), `timeout`, `stale_config`; each shows
  draw source/provider/reason, transition event, selected/effective/order and
  `prng_is_not_provider=true`; `live_provider_matrix_completed=false`.
- `plans/features/vmq-onto-01/evidence/continuation-2.58.380/summary.json`
  — machine-readable row/evidence/residual map.
- `plans/features/vmq-onto-01/evidence/continuation-2.58.380/probe_continuation.py`
  — reproducible controlled probe script (no network/real credentials).

## 4. Tests / checks (candidate `cd57fbc1b`)

- `/scratch/r05-venv312/bin/python -m pytest -q tests/test_vmq_q03_ibm_demand.py tests/test_mca10a_random_source_block_b_round1037.py tests/test_mca10a_random_source_block_e_round1037.py tests/test_qrng_p3_selector.py tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py tests/test_qrng_f01_activation_batch_scope.py tests/test_r04_04_qrng_matrix.py tests/test_r04_04_qrng_api.py tests/test_r05b_qrng_consumers.py tests/test_qnd_metrics.py tests/test_qnd_schedule.py tests/test_vmq_q0_source_audit.py`
  → **253 passed, 1 failed**; the single failure is the pre-existing
  `tests/test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only`
  (already documented as pre-existing in R05B/QRNG notes: IBM P5 literals such
  as `job_in_progress`/`abandoned_before_submit` are not in the pinned
  `mca_events.REASON_CODES` count 360; this slice added no reason-code
  literal to `REASON_CODES` and did not alter the pinned count).
- New focused test file `tests/test_vmq_q03_ibm_demand.py` (8 tests): demand
  decisions/reasons, nonblocking fresh schedule, active-job join without
  duplicate task, accurate `job_submitted` + safe batch provenance, stale
  quarantine reason, selection-aware fallback event.
- `py_compile services/mca_random_source.py services/mca_process_registry.py`
  → OK; `git diff --check` → clean.
- No UI/JS change in this slice; no visual gate applicable (pure backend).
  P0/R05B/R06/shop/self-diag smoke: not rerun unnecessarily; no files in
  those paths touched; only random source/registry and focused tests changed.

## 5. Residual / external blockers (honest)

- **Q-03:**
  - Local controlled tests prove decision/event mechanics and single-submit
    join/no-duplicate behavior; **real IBM hardware job** (Q-04/QM-08) is
    still blocked by absent owner IBM credentials/instance quota. In
    production with saved credentials but no usable access the service
    honestly records `not_submitted` with the real reason.
  - Bounded adaptive wait and `fresh_used` / `inflight_shared_used` /
    `pooled_used` usage-class accounting with fresh-fragment/deadline
    semantics from §6.1/§2.2 are not claimed complete in this slice; they
    remain on the Q-03/Q-05 backlog and require real/controlled deadline
    tests. `expected_evidence` artifact is produced as controlled local
    probe, not live hardware evidence; Q-03 status stays `PENDING` (not
    VERIFIED/REVIEW without independent review and live preprod evidence).
- **Q-02:** local failover matrix on controlled responses produced; real
  external provider matrix remains live (`live_required=true, preprod`), and
  status stays `PENDING` with evidence appended for independent review.
- **Map counts unchanged:** 28 VERIFIED / 7 REVIEW / 7 READY_FOR_LIVE /
  31 PENDING (required 73 incl. VMQ-A-01). No external/live row was marked
  VERIFIED; historical records preserved; map copy and continuation block are
  additive.
- Next decision: independent Reviewer verifies Q-02/Q-03 candidate and live
  provider behavior; separate approved increment for IBM adaptive wait/fresh
  usage classes and remaining QAN consumer/S/U observability rows.

## 6. Changed files (product commit `cd57fbc1b`)

- `services/mca_random_source.py`
- `services/mca_process_registry.py`
- `tests/test_vmq_q03_ibm_demand.py` (new)
- `tests/test_mca10a_random_source_block_b_round1037.py` (provider transition
  assertion for new Q-02 notable event)
- `tests/test_mca10a_random_source_block_e_round1037.py` (new notable
  `random_ibm_demand` stage/event declaration)
