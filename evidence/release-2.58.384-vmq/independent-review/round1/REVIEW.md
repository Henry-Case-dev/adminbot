# Independent review — VMQ-ONTO-01 continuation slice Q-02/Q-03

**Verdict: FAIL — engineering release readiness for this slice is blocked by concrete Q-02/Q-03 event/decision defects in the new code. Do not release/deploy this candidate as-is.**

- Branch: `feature/vmq-onto-01-continuation`
- Candidate HEAD: `7a3b8ed88fd6b10f958f9b74b403c99bcc04e4e5` (tree `be71975f5c26615638050ef963f7452d297ecac0`)
- Product candidate commit: `cd57fbc1b58a48c7f8f35182ba247a4b2fcaea5e`
- Base production 2.58.380: `535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c` (deployed `ea59aa85e`)
- `535b38f`, `ea59aa85e`, `cd57fbc1b` are ancestors of HEAD; worktree clean; `HEAD == origin/feature/vmq-onto-01-continuation` (`candidate_state.log`).
- Read-only review; no product edits, deploy, real IBM/paid calls, secrets, or production writes.

## Blockers (concrete, reproducible)

### B1 — Q-02 `random_fallback` uses stale pre-reservation selection: false effective source/provider and missing provider-transition event under concurrent exhaustion

- **Location:** `services/mca_random_source.py` `draw_index`/`draw_probability` lines 5578-5614 and 5629-5661; `_note_transition` lines 5025-5077. `resolve_selection()` is computed once before atomic `reserve_draw`; after `_quantum_index_draw` consumes/races remaining stock or falls back, the event still uses that stale `ProviderResolution` (or is skipped because `selection.skip_reasons` is empty).
- **Input / reproduction:** `probe_race_concurrency.log` (own probe, temporary SQLite, no network):
  1. Primary `anu` current-config stock = 1, fallback `lfdr` stock = 1, provider fallback enabled; two concurrent `draw_index` calls (`asyncio.gather`). Result: one quantum ANU draw + one quantum LfDR draw with `fallback_reason=provider_unavailable` in `mca_random_draws`, but **`random_fallback` events = `[]`** — no notable `fallback_engaged` provider transition at all.
  2. Primary `anu` stock = 1, no provider fallback stock, PRNG fallback enabled; two concurrent `draw_index` calls. Result: one quantum ANU draw + one `source=pseudorandom`, `provider=python-random`, `fallback_reason=provider_unavailable` draw, while the emitted `random_fallback` event carries **`effective_source="quantum"`, `effective_provider="anu"`, `resolved_primary="anu"`, `skip_reasons=[]`** — directly contradicting the actual PRNG result.
- **Impact:** Q-02 observability/analytics/status consumers receive a false effective provider/source for a real concurrent quantum→PRNG fallback, and a real provider→provider failover produces no `random_fallback`/`fallback_engaged` event. This violates Q-02 "selected/effective provider и порядок fallback ... видны в событиях", "one notable provider-transition `fallback_engaged` for provider-to-provider failover", and "no consumer mismatch / truthful selection state".
- **Required property:** derive reported selected/effective provider/source and fallback reason from the actual winning provider/fallback path after reservation/draw failure (and emit one provider-transition event whenever the actual provider differs from the resolved primary); do not report a stale pre-reservation `effective_provider=anu/effective_source=quantum` for a PRNG result.

### B2 — Q-03 `auto_refill=False` silently skips the demand-first decision/event (production archive-direction path)

- **Location:** `services/mca_random_source.py:5148-5165` `_ibm_demand_first()` returns `False` immediately when `not self._auto_refill or self.db is None or self._store is None`, before any event. Production `services/mca_experience_jobs.py:4697` constructs `RandomSourceService(self._db, auto_refill=False)` and calls `draw_index()` for archive-direction selection.
- **Input / reproduction:** `probe_q03_q02.log` (`OBSERVATION auto_refill_false_draw_decision`): fresh DB, IBM configured, primary default `ibm_quantum`, selected mode `quantum`, `RandomSourceService(db, auto_refill=False)`, `draw_index(3, purpose="archive_probe")` → `random_ibm_demand` events **0**, task_jobs **0**, draw falls to `pseudorandom`. Same silent return applies to `draw_probability`/`build_dream_source` under this flag (e.g. `probe_dream_failover.log` shows demand/fallback events both `[]`).
- **Impact:** an eligible `draw_index` operation with primary IBM performs no on-demand-first decision trace and does not record `not_submitted` with a truthful reason (e.g. refill/auto-refill disabled); it silently disappears from Q-03 observability. This contradicts Q-03 acceptance "каждая eligible-операция выполняет on-demand-first решение в момент операции ... и фиксирует not_submitted с причиной при невозможности" and README's claim that eligible quantum draws `draw_index`/`draw_probability`/`build_dream_source` automatically get the decision.
- **Required property:** every eligible primary-IBM operation must emit a truthful `random_ibm_demand` decision (including `not_submitted` with reason such as `refill_disabled`/`auto_refill_disabled`) instead of returning silently; background scheduling may remain disabled when `auto_refill=False`, but decision/event truth must not be skipped.

### B3 — Q-02 `build_dream_source` provider-to-provider failover emits no `random_fallback`/`fallback_engaged` event

- **Location:** `services/mca_random_source.py:8456-8510` `build_dream_source()`: when `selection.effective_provider` is a fallback provider (e.g. LfDR because IBM is unconfigured) it reserves a chunk from `selection.effective_order` and returns `CoreDreamRandomSource` directly without calling `_note_transition`; only `_dream_fallback` (PRNG/defer) calls it.
- **Input / reproduction:** `probe_dream_failover_autorefill.log`: primary `ibm_quantum` unconfigured, fallback order `['lfdr']`, fallback enabled, LfDR stock 20; `build_dream_source()` returns `CoreDreamRandomSource(provider='lfdr')` and selection reports `skip_reasons=[{ibm_quantum: provider_unconfigured}]`, but `random_fallback` events = `[]` (only the demand event is emitted).
- **Impact:** provider-to-provider failover in the Q-03 eligible dream consumer is invisible in Q-02 notable transition events; violates the same Q-02 failover-notability property for this consumer.
- **Required property:** when `build_dream_source` uses a fallback provider (or crosses provider order after exhaustion), emit the one notable provider transition event with actual selected/effective provider/order/skip reasons, same contract as `draw_index`.

## Verified PASS areas

### 1. Q-03 main-path mechanics (auto_refill=True) — PASS except B2/B3

Own probe `probe_q03_q02.log` (**37 passed, 0 failed**, 2 observations):
- `draw_index`, `draw_probability`, `build_dream_source` with primary IBM emit `random_ibm_demand`; unconfigured/auth_failed/daily_job_limit/daily_usage_limit/circuit_open/dependency_missing/throttled/refill_disabled produce `not_submitted` with truthful reasons and no task (`reason_*` checks PASS).
- `attempted_fresh` does not block the draw (0.002 s) and schedules exactly one background refill task via real `refill_if_needed(force=True, demand=...)`/TaskSupervisor/task_jobs; a concurrent draw during the active refill gets `joined_inflight` (`refill_in_progress`) with no second fetch/task (`attempted_fresh_nonblocking_draw`, `attempted_fresh_event_and_single_refill_task`, `concurrent_draw_joins_without_duplicate`).
- Active durable IBM job (`kind=random.ibm_job`, status running) and real recovery path (`_recover_ibm_jobs` with interrupted row, blocked fake `resume`) both yield `joined_inflight` with job id/task id, zero fetches, zero new submit (`active_durable_job_joined_no_submit`, `recovery_joined_no_duplicate_submit`).
- `job_submitted` callback fires only after `sampler.run` returns a non-empty `job_id`; missing job id → `delivery_unknown` with no callback; sampler failure → no callback; callback exception swallowed without breaking fetch (`callback_after_sampler_job_id_with_provenance`, `missing_job_id_no_job_submitted_callback`, `sampler_failure_no_job_submitted_callback`, `callback_exception_does_not_break_fetch`).
- Successful refill emits one `job_submitted` and one `random_batch` success carrying `job_id`, `batch_id`, `length`, `config_fp`; stored batch `external_ref` includes `job_id`; no secret/CRN/key in events (`actual_submit_emits_one_job_submitted_and_random_batch_job_id`, `stored_batch_provenance_and_single_refill_job`, `events_no_secrets`).
- Event registry/contract: one `random.source` process, `demand` stage/`random_ibm_demand` event declared once, code scan finds emitter, `fallback_engaged`/existing reason codes present in dictionary; real `build_event` and durable `emit_mca_event`→`flush_events` persist `random_ibm_demand` with safe entity fields (`registry_demand_registered`, `build_event_random_ibm_demand_safe`, `random_ibm_demand_durable_flush`).
- Tests: focused 13-file suite `253 passed, 1 failed` (`pytest_focused_13.log`); the single failure is the pre-existing `test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only` pinned REASON_CODES 360 vs IBM P5 literals, reproduced from base source (`base_failure_repro.log`: same missing-literal set on base, test assertion unchanged in base). New `tests/test_vmq_q03_ibm_demand.py` 8 passed; focused 3-file subset `35 passed, 1 same failure` (`pytest_q03_q02_focused.log`).
- Extra regression selection (`pytest_extra_regression.log`): 267 passed, 6 failed — all 6 are baseline-stale unrelated tests outside the diff (Settings field count 479 vs 478 in block_c, schema version 66 vs 48 in qrng_p1 migration tests, stale `_no_health` doubles missing `purpose` kwargs in status tests); candidate changed only `services/mca_random_source.py` + `services/mca_process_registry.py` + tests/evidence, not those modules. JS R04-04 UI test `R04-04-UI-OK`; `node --check web/app.js` OK; `py_compile` changed files OK; `git diff --check` clean.

### 2. Q-02 normal selection/fallback paths — PASS except B1/B3

`probe_q03_q02.log`:
- `stale_config` for configured provider with only old-config quarantined stock vs `reserve_empty` when no old stock; `status_snapshot` skip reasons, `DrawResult.fallback_reason`, draw journal and `random_fallback` event agree; current `provider_reserve` excludes quarantined ANU stock while `provider_stock` sees it (`stale_config_reason_not_reserve_empty`, `stale_stock_quarantine_reserves_truthful`, `reserve_empty_not_stale_when_no_old_stock`).
- Provider transition `fallback_engaged` carries persisted `selected_source`, `effective_source`, `primary_provider`, `resolved_primary`, `effective_provider`, `effective_order`, `fallback_order`, `fallback_order_mode`, `fallback_reason`, `skip_reasons`, `transition=provider`; one event per transition (deduped across repeated draws) (`stale_config_*`, `anu_auth_failed_provider_transition_single_event`, `ibm_unconfigured_provider_transition_single_event`).
- PRNG transition `random_fallback` carries selection fields and emits once per transition; local PRNG never appears in provider order/effective_provider (`prng_transition_fields_once`, `prng_last_not_provider_in_event`).
- Defer transition `transition=defer`, deferred=true, valid dictionary reason_code (`defer_transition_fields`).
- Evidence controlled failover matrix has 6 scenarios and hashes match map; `random_fallback` structure matches current code for non-concurrent cases.

### 3. Map / evidence / hygiene

`map_evidence_check.log`, `candidate_state.log`:
- `Q-02` and `Q-03` remain **PENDING** (not VERIFIED/REVIEW); counts across 73 required rows unchanged: **28 VERIFIED / 7 REVIEW / 7 READY_FOR_LIVE / 31 PENDING**. Candidate map matches `/workspace/adminbot/plans/features/vmq-onto-01/requirements-map.json` exactly on statuses; only differences are Q-02/Q-03 evidence entries plus additive `continuation_2_58_380` block. `Q-04` and `QM-08` remain PENDING with `blocked_external=true`; README/summary explicitly state IBM hardware live and real provider matrix are NOT_VERIFIED. No other map rows inflated.
- `summary.json` SHA matches map continuation `machine_summary_sha256`; all 4 artifact hashes (demand-first-events, failover-matrix, README, probe script) and Q-02/Q-03 row evidence hashes match files.
- Branch clean/pushed; base/deployed/code ancestors verified; changed files limited to 11 (2 product files, 3 tests, evidence/map/continuation); protected prompt/personality/PERMsoc/settings paths diff empty (`candidate_state.log`).
- `slice-graph.json`: absent from both base `535b38f` and candidate HEAD (and workspace); map retains historical `slice_graph_path`/slice-graph references; no fabricated/copied slice-graph file. README states map snapshot was copied from the untracked workspace artifact, but does not explicitly note slice-graph's absence (nonblocking evidence-note gap; not a false claim).

## Nonblocking observations / residuals

- **Invalid IBM channel reason:** with key/CRN present but `keys.random_ibm_channel` invalid, `_ibm_demand_first()` checks `_ibm_configured()` first and records `not_submitted` reason `provider_unconfigured` rather than `invalid_channel` (README lists `invalid_channel` among reasons). `probe_q03_q02.log` `OBSERVATION invalid_channel_demand_reason`. Truthful enough to block, but less specific; recommend special-casing invalid channel if README keeps that claim.
- **Modules UI for `stale_config`:** `web/app.js` `randomReasonSummaryText`/`QRNG_SWITCH_REASON_RU` has no `stale_config` label, so the existing UI fallback renders «причина не описана» for a stale-config skip. It does not display a false reason, but the new code adds a status reason without a human label; no UI files changed in this slice.
- **Live residuals (honest):** Q-03 adaptive wait / `fresh_used` / `inflight_shared_used` / `pooled_used` / deadline accounting not implemented/claimed; real IBM QPU job and credentials remain blocked external (Q-04/QM-08); real external provider matrix for Q-02 remains preprod live; Q-02/Q-03 left PENDING; remaining map rows remain pending/live as documented.

## Evidence files (round 1)

- `REVIEW.md`
- `candidate_state.log`, `map_evidence_check.log`, `base_failure_repro.log`
- `probe_q03_q02.log`, `probe_race_concurrency.log`, `probe_dream_failover.log`, `probe_dream_failover_autorefill.log`
- `pytest_focused_13.log`, `pytest_q03_q02_focused.log`, `pytest_extra_regression.log`
- `js_r04_04_random_ui.log`, `js_extra.log`, `compileall_changed.log`, `diff_check.log`
