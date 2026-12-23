# VMQ-ONTO-01 continuation on production 2.58.380 (Q-02/Q-03)

- **Worktree/branch:** `feature/vmq-onto-01-continuation`
- **Base:** `535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c` (production 2.58.380 evidence HEAD; deployed runtime `ea59aa85e`)
- **Product candidates:** initial `cd57fbc1b58a48c7f8f35182ba247a4b2fcaea5e`;
  review-round-1 fixes `1b4f1590d2f321b32e7155da41237b011ca05814`
- **Scope:** bounded next executable slice from `requirements-map.json`:
  Q-03 IBM on-demand-first decision/events while `primary=ibm_quantum`,
  and Q-02 selection/fallback order visibility in events (+ `stale_config`
  reason for quarantined old-config stock). Review round 1 blockers B1/B2/B3
  fixed at the owning mechanism (see §3). No UI, prompts, personality,
  Style/settings/personality/PERMsoc/R04/R05B/R06/shop/self-diag changes.
- **Mode:** controlled local adapter/database probes; no network, no real
  paid QPU job, no production/DB writes, no credentials or private data.

## 1. Map reconciliation against current 2.58.380 code

Map snapshot read from the current workspace (untracked planning artifact,
copied into this commit for the requested update): 72 additional requirements
plus 1 required item `VMQ-A-01`; statuses before/after this slice remain
**28 VERIFIED, 7 REVIEW, 7 READY_FOR_LIVE, 31 PENDING** (no status inflation).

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
     Implemented here and hardened for concurrent exhaustion/dream failover
     in review round 1.
- **`slice-graph.json` is absent** from base `535b38f`, this branch and the
  workspace; map retains its historical `slice_graph_path` reference and
  `requirements_gate.py --stage plan` still reports only that missing file.
  No fabricated slice-graph was added.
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
    `invalid_channel`, `dependency_missing`, `auth_failed`,
    `permission_denied`, `invalid_instance`/`invalid_region`, `circuit_open`,
    `daily_job_limit`, `daily_usage_limit`, `refill_disabled`,
    `auto_refill_disabled`, `store_unavailable`, `throttled`, etc.); no
    silent fake success — including when `auto_refill=False` (production
    `mca_experience_jobs` archive-direction path), where no background task
    is created;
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
  behavior changed. `_schedule_refill` returns whether it created a task
  and records skip reason for honest `not_submitted`.

### Q-02 — selection/fallback event truth

- `random_fallback` carries `transition` (`prng` / `provider` / `defer`) and,
  when triggered by a draw/dream with `ProviderResolution`, persisted
  `selected_source`, `effective_source`, `primary_provider`,
  `resolved_primary`, `effective_provider`, `effective_order`,
  `fallback_order`, `fallback_order_mode`, `fallback_reason`, `skip_reasons`,
  and `effective_local_prng` (true only for the PRNG transition).
- Provider-to-provider failover (e.g. IBM unconfigured / ANU auth/429/invalid
  timeout/stale → LfDR) emits one notable provider transition (not spam per
  draw) with `reason_code=fallback_engaged`; PRNG transition remains
  `random_fallback` once per transition.
- `stale_config` reason distinguishes provider physical stock quarantined by
  old config fingerprint from ordinary `reserve_empty` when a provider is
  configured but has no usable current-config stock.
- PRNG remains outside provider registry/order; `effective_provider` is null
  or an allowed provider id, never `python-random`.

## 3. Independent review round 1 fixes (B1/B2/B3)

Review: `/workspace/adminbot/evidence/review-source-inputs-vmq/round1/REVIEW.md`
(candidate `7a3b8ed88`); verdict FAIL with 3 reproduced blockers; prior PASS
areas preserved.

- **B1 — concurrent reserve exhaustion stale selection/event (Q-02):**
  `draw_index`/`draw_probability` now pass an actual `attempt_skips` map
  through `_quantum_index_draw`/`_quantum_probability_draw`; each provider
  whose atomic `reserve_draw` returned `None` records its truthful reason
  (`reserve_empty`/`stale_config`/provider state). After the draw,
  `_selection_after_draw` builds a post-reservation snapshot with the actual
  winning `effective_provider`/`effective_source`, real `skip_reasons`, and
  actual `fallback_reason`; `_note_quantum_result_transition` and
  `_note_fallback_transition` emit the provider (`fallback_engaged`) or PRNG
  (`random_fallback`, `effective_local_prng=true`) transition from that
  snapshot. Race fallback draw `fallback_reason` now uses the actual first
  skip reason (`reserve_empty`) instead of stale generic
  `provider_unavailable`; no stale `effective_source=quantum`/
  `effective_provider=anu`/`skip_reasons=[]` for PRNG results, and provider
  race failover emits its event.
- **B2 — silent skip with `auto_refill=False` (Q-03):**
  `_ibm_demand_first` validates configured credentials/channel first, checks
  active durable/recovery jobs (joined_inflight without submit), then emits
  `not_submitted(auto_refill_disabled)` when `auto_refill=False` and creates
  no background task; `store_unavailable` if no store. Every eligible
  `draw_index`/`draw_probability`/`build_dream_source` path records a demand
  decision even with `auto_refill=False`, including the production
  `ExperienceReviewRunner._pick_archive_direction` service created at
  `services/mca_experience_jobs.py:4697`. Invalid IBM channel is reported
  specifically as `invalid_channel`.
- **B3 — dream provider failover invisible (Q-02):**
  `build_dream_source` tracks skipped providers during atomic `reserve_chunk`
  attempts and routes a successful chunk through the same
  `_note_provider_result_transition` mechanism (one `fallback_engaged`
  provider transition with actual provider/order/skip/transition); dream PRNG
  defer uses `_selection_after_draw` for truthful `effective_source`,
  `effective_provider=None`, `effective_local_prng` and real skip reasons;
  healthy primary resets transition key with no fallback event.

## 4. Evidence artifacts

- `plans/features/vmq-onto-01/evidence/vmq-q0-ibm/demand-first-events.json`
  — 6 probe scenarios: `unconfigured`, `auth_failed`, `daily_job_limit`,
  `attempted_fresh`, `joined_inflight`, `job_submitted`; includes sanitized
  events, tasks count and explicit `external_hardware_live=false`.
- `plans/features/vmq-onto-01/evidence/vmq-q0/failover-matrix.json`
  — 6 scenarios: `unconfigured`, `auth_failed`, `quota_exhausted` (429),
  `validation_failed` (invalid JSON), `timeout`, `stale_config`; each shows
  draw source/provider/reason, transition event, selected/effective/order and
  `prng_is_not_provider=true`; `live_provider_matrix_completed=false`.
- `plans/features/vmq-onto-01/evidence/continuation-2.58.380/review-fixes-probe.json`
  — review round-1 reproduction probe: B1 concurrent provider/PRNG races
  with `event_count=1`, truthful effective fields and skip reasons; B2
  auto_refill=false for all 3 ops + production experience archive-direction
  with `auto_refill_disabled` and zero tasks; B3 dream provider failover with
  one provider transition.
- `plans/features/vmq-onto-01/evidence/continuation-2.58.380/probe_review_fixes.py`
  — reproducible review-fixes probe script.
- `plans/features/vmq-onto-01/evidence/continuation-2.58.380/summary.json`
  — machine-readable row/evidence/residual map.
- `plans/features/vmq-onto-01/evidence/continuation-2.58.380/probe_continuation.py`
  — reproducible original slice probe script (demand/failover).

## 5. Tests / checks (candidate `1b4f1590d`)

- New review-fix suite `tests/test_vmq_q02_q03_review_fixes.py` (10 tests):
  B1 concurrent provider/PRNG races, B2 auto_refill=false for
  draw_index/draw_probability/build_dream_source + production
  ExperienceReviewRunner archive path + invalid_channel, B3 dream provider
  failover/primary healthy/PRNG.
- New original suite `tests/test_vmq_q03_ibm_demand.py` (8 tests).
- Focused Python (15 files including both new files and block_b/block_e,
  qrng P3/P5/P5B/F01, r04_04 matrix/API, r05b consumers, qnd metrics/schedule,
  vmq_q0_source_audit):
  **263 passed, 1 failed**; the sole failure is the pre-existing
  `tests/test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only`
  (pinned `REASON_CODES` count 360 vs pre-existing IBM P5 literals; base
  source reproduces same extra set; this slice added no `REASON_CODES` literal).
- R04/R05B/status/UI regression selection:
  `tests/test_status_service.py tests/test_qnd_event_path.py
  tests/test_qnd_publication.py tests/test_r05b_layout.py
  tests/test_asap8_v6_c06a_status_ui.py tests/test_r05b_qrng_consumers.py` →
  98 passed, 5 failed; all 5 are pre-existing stale unrelated
  `tests/test_evol001_005_status_widgets.py` assertions on untouched
  `web/index.html`/`web/app.js` markup counts (baseline stale; no files in
  those paths changed).
- JS: `node --check web/app.js` OK; `r04_04_random_ui_test.js`,
  `qrng_p4_random_ui_test.js`, `qrng_p5b_ibm_fields_test.js`,
  `qrng_ui07_provider_block_test.js`, `qrng_ui08_main_screen_test.js`,
  `qrng_ui_state_test.js`, `round1037_random_source_test.js` all PASS.
- `py_compile` changed modules/probes → OK; `git diff --check` → clean.
- No UI/JS change in this slice; no visual gate applicable (pure backend).
  R06/shop/selfdiag/P0/R05B runtime paths untouched.

## 6. Residual / external blockers (honest)

- **Q-03:** local controlled tests prove decision/event mechanics and
  single-submit join/no-duplicate behavior; **real IBM hardware job**
  (Q-04/QM-08) is still blocked by absent owner IBM credentials/instance
  quota. Bounded adaptive wait and `fresh_used` / `inflight_shared_used` /
  `pooled_used` usage-class accounting with fresh-fragment/deadline semantics
  from §6.1/§2.2 remain on the Q-03/Q-05 backlog and are not claimed here.
  Q-03 status stays `PENDING` (not VERIFIED/REVIEW without independent
  review and live preprod evidence).
- **Q-02:** controlled local failover + race probes produced; real external
  provider matrix remains live (`live_required=true, preprod`), status stays
  `PENDING` with evidence appended for independent review.
- **Map counts unchanged:** 28 VERIFIED / 7 REVIEW / 7 READY_FOR_LIVE /
  31 PENDING (required 73 incl. VMQ-A-01). No external/live row was marked
  VERIFIED; historical records preserved; map copy and continuation block are
  additive. `slice-graph.json` remains absent as noted honestly.
- Next decision: independent Reviewer re-review of candidate `1b4f1590d` and
  live provider behavior; separate approved increment for IBM adaptive
  wait/fresh usage classes and remaining QAN consumer/S/U observability rows.

## 7. Changed files

- Product commit `cd57fbc1b`:
  `services/mca_random_source.py`, `services/mca_process_registry.py`,
  `tests/test_vmq_q03_ibm_demand.py`, modified block_b/block_e tests.
- Review-fix commit `1b4f1590d`:
  `services/mca_random_source.py`,
  `tests/test_vmq_q02_q03_review_fixes.py` (new).
- Evidence/map commit:
  `plans/features/vmq-onto-01/evidence/continuation-2.58.380/{README.md,summary.json,probe_continuation.py,probe_review_fixes.py,review-fixes-probe.json}`,
  `plans/features/vmq-onto-01/evidence/vmq-q0-ibm/demand-first-events.json`,
  `plans/features/vmq-onto-01/evidence/vmq-q0/failover-matrix.json`,
  `plans/features/vmq-onto-01/requirements-map.json`.
