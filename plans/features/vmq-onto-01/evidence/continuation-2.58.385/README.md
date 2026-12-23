# VMQ-ONTO-01 continuation on production 2.58.385 (S-03 durable run funnel)

- **Worktree/branch:** `feature/vmq-onto-01-next2`
- **Base:** `4ca7ea6f07f97ca1148653d16625b1392bcc2627` (production 2.58.385 evidence HEAD; deployed `e01594fa2`; includes combined audit/Action Router/AGENTS/R06/VMQ Q-02/Q-03/QAN influence/Q-05/Q-06/schema v67)
- **Product candidate:** `dff433ba50ad295479f241710e0c6f0e5460ee75`
- **Scope:** bounded next local slice from `requirements-map.json`: **S-03** durable QAN run funnel (suggested → accepted → persisted/published), honest denominators/rates, outcomes, durable historical aggregates after `mca_events` TTL/prune, replay-unavailable marking. No UI/JS/prompt/personality/Style/settings/PERMsoc changes; no deploy/version bump/prod/real IBM/QPU/paid/network/secrets.
- **Mode:** controlled local production handlers (`mca_exploration.emit_influence`, `mca_events.flush_events`/`prune_events`, `StatusService.random_funnel_snapshot`) + temporary SQLite; no external calls.

## 1. Map reconciliation before change (current 2.58.385)

Actual `additional_requirements` counts before slice: **27 VERIFIED / 16 REVIEW / 7 READY_FOR_LIVE / 22 PENDING** (72 rows). Existing delivered work was not duplicated/re-inflated:

- Q-02/Q-03 local demand/failover mechanics, Q-05/Q-06 IBM pool/purity (REVIEW), QAN consumer influence I-01..I-06/Q-09 (REVIEW), combined audit 23.12/Action Router/R06 2.58.382, R04/R05B QRNG provider UI/status/pools and IBM P5 provider-admin/status;
- remaining residuals honestly stay pending/external: Q-02/Q-03 live preprod, Q-05/Q-06 live review, Q-04/QM-08 IBM hardware `blocked_external`, S-01/S-02 provider measured health/sample age + IBM quota/jobs/queue/ready pool/fallback UI separation, S-03 live evidence, U-01/U-02 Status/Analytics UI network↔DB/trace/filters, QM live rows, R-01..R-04, VMQ-V/MEM/TIME live.
- Current code had live `random.uses` event feed (`StatusService.random_uses_snapshot`) and QAN influence flags, but **no durable funnel aggregation/denominators** that survives event TTL; `mca_event_aggregates` only aggregates ERROR fingerprints. This slice implements that missing owner mechanism.

## 2. Implemented mechanism (existing owners only)

- `services/mca_exploration.py` (owner of `random_uses`/influence):
  - additive DDL owner constants `RANDOM_FUNNEL_TABLE = mca_random_funnel_runs` (`run_key`, first/last ts, chat/operation/trace, purpose/source/provider, flags `suggested`/`accepted`/`persisted_or_published`/`not_persisted`/`silent`/`failed`/`skipped`/`no_draw`, `event_count`, last stage/outcome/reason, updated_at) and indexes;
  - `record_funnel_event(conn, ev)`: called inside existing `mca_events.flush_events` transaction for `random_uses`/`random_uses_lifecycle` events with stable run identity (`operation_id`/`trace_id`/`draw_id`); one row per run, flags OR-ed (duplicate delivery does not inflate denominators), unstable events never create phantom runs; no raw text/secrets;
  - `random_funnel_snapshot(db, ...)`: read-only scope-aware (`chat` / `global admin` / `restricted`) aggregate over durable rows with window/since/until; counts, funnel stages, explicit denominators/rates (`accepted` = accepted/suggested; `persisted_or_published` = persisted/accepted; rate `None` when denominator is 0), outcomes by `last_outcome`, durable oldest/newest run timestamps, and `detail_replay` availability: checks `mca_events` detail presence for the same scope/window; after events are pruned/expired it returns `available=false`, `reason="events_expired_after_retention"` while durable aggregates remain.
- `services/mca_events.py`: flush hook aggregates random-use events in the same write transaction (fail-open per event; event persistence not blocked by old/partial DB).
- `services/database.py`: additive migration **v68** `random_funnel_v68` (owner DDL applied; existing tables/events/rows untouched; repeat no-op; PG no-op).
- `services/status_service.py`: additive classmethod `StatusService.random_funnel_snapshot` (master OFF → honest `disabled`; fail-open unavailable; scope rules) and additive `funnel` block in `/api/status.random` (`random_source_snapshot`); lightweight summary defers heavy funnel read like uses/field. Existing `random.uses` snapshot contract (including exact SHAPE on OFF) unchanged.
- No new settings/catalog keys, no second runtime/planner/event store; UI/JS files unchanged (U-01/U-02 remain separate pending rows).

## 3. Tests and probe evidence

New `tests/test_vmq_s03_run_funnel.py` (4 tests):
- real `emit_influence` + `flush_events` run funnel counts/denominators/rates/outcomes (`suggested=4, accepted=2, persisted=1, not_persisted=1`, rates 0.5/0.5, replay available);
- no runs / no denominator: state `no_data`, both rates `None`; duplicate event for same `operation_id` does not inflate `suggested` (`runs=1`, `event_count=2`); accepted=0 → persisted denominator 0 → rate `None` (accepted rate 0.0 only because suggested denominator exists);
- TTL/prune: events pruned (`mca_events` count 0), durable funnel row kept, snapshot still counts 1/1/1 with rates 1.0/1.0, `detail_replay.available=false`, reason `events_expired_after_retention`;
- scope isolation chat A/B/global/restricted, master OFF truthful `disabled`, status payload carries funnel and lightweight summary defers it.

Probe artifacts (reproducible via `python plans/features/vmq-onto-01/evidence/continuation-2.58.385/probe_s03_funnel.py`):
- `plans/features/vmq-onto-01/evidence/continuation-2.58.385/probe-funnel.json`;
- `plans/features/vmq-onto-01/evidence/vmq-o/funnel-denominators.json` (expected S-03 artifact; controlled local data, `external_live=false`, `network_used=false`, `real_provider_calls=0`).

## 4. Checks and results (product candidate `dff433ba5`)

| Check | Result |
|---|---|
| New `tests/test_vmq_s03_run_funnel.py` | **4 passed** |
| Focused affected VMQ/QRNG/MCA-10a/10b/status/QND (31 files incl. new) | **553 passed, 7 failed** — all 7 pre-existing base baseline classes (p1 migration hardcoded max 48 ×2, stale status/catalog fixtures ×4, pinned reason-code count ×1); candidate-induced **0** |
| Combined audit 23.12 (10 files incl. rendered `test_chat_links_ui_e2e.py`) | **358 passed** |
| R06 focused 15 files | **614 passed** |
| R06 simulator matrix | **73 IDs / 231 runs: 231 passed, 0 failed** |
| R06 baseline compare | **7 fixed, 0 candidate failures** |
| Smoke (status/QND/R05B/QRNG/shop/selfdiag/P0 prompts; 20 files) | **338 passed** |
| Migration-affected (`test_lp_combined_integration_01` updated for additive v68 + `test_ur_c_sched` + `test_mca14_schema_additive_round1027` + startup migrations) | **41 passed**; direct v67→v68 idempotence probe **ok=true** (version 68, one book row `(68, random_funnel_v68)`, table created, second initialize no-op, existing event/batch preserved) |
| JS | `node --check web/app.js` OK; 7 focused QRNG/R04-04 JS tests PASS |
| Compile/diff | `py_compile` changed modules/test/probe OK; `git diff --check` clean |
| Rendered/UI | no web/UI/JS files changed; existing rendered chat-links suite passed in combined run; visual gate not applicable (pure backend/additive status data) |

## 5. Residual / honest limits

- S-03 moved only **PENDING → REVIEW**: live/preprod reconciliation evidence over real retention/window and independent Reviewer approval still required; no VERIFIED claim.
- S-01/S-02 provider-health/sample-age/probe-log and IBM quota/jobs/queue/ready-pool/fallback split UI, U-01/U-02 Status/Analytics network↔DB/trace/filters, Q-02/Q-03/Q-05/Q-06 live, Q-04/QM-08 hardware `blocked_external`, QM live rows, R-01..R-04 and VMQ-V/MEM/TIME live rows remain on their existing map rows.
- Counts after slice: **27 VERIFIED / 17 REVIEW / 7 READY_FOR_LIVE / 21 PENDING** (72 additional rows); `slice-graph.json` remains absent.
- No deploy, production writes, version bump, real Telegram/Stars/QPU/LLM, secrets or other worktrees touched.

## 6. Independent review round 7 fix (lifecycle attribution)

Review: `/workspace/adminbot/evidence/review-source-inputs-vmq/round7-s03-funnel/REVIEW.md`
on candidate `dff433ba5` / HEAD `f65ae305e`: one blocker — real
`random_uses_lifecycle` events from `record_lifecycle` lost chat scope and
actual purpose (`chat_id=NULL`, fallback `purpose="accepted"`), so chat-scoped
funnel snapshots omitted real archive lifecycle runs while global showed them.

**Root cause:** `record_lifecycle` accepted no chat/purpose/operation context
and archive/belief/association lifecycle callers emitted entities without
`chat_id`/`purpose`/trace; `record_funnel_event` fell back to lifecycle stage
name (`accepted`) and never resolved job payload/context. The archive-sample
path has no preceding aggregated `random_uses` event to supply chat later.

**Fix at owning boundary (product `c3fc817e8d51c8c5722ffd3b49cdabb0cc7ca0d0`):**

- `services/mca_exploration.record_lifecycle` now accepts verified
  `chat_id`, `purpose`, `operation_id` context, emits `chat_id` + `trace_id`
  on the event row and preserves `purpose`/`operation_id`/`chat_id` in the
  safe entity payload; if a caller omits context it resolves it from the
  durable `task_jobs.payload` for that job (verified chat/type/draw/package
  run), never from the lifecycle stage name.
- All production lifecycle callers updated to pass verified context:
  archive-sample (`chat_id`/`archive_sample`/draw or package run),
  belief-review, association-pair, and stale-queued cleanup (resolved from
  job payload); `record_lifecycle` also derives from `entity.type`/payload
  when older lifecycle-shaped callers omit it.
- `record_funnel_event` uses actual purpose (`purpose`/`type` for lifecycle;
  event stage only for `random_uses` where stage is purpose), resolves
  chat/purpose/operation from job payload when missing, treats generic
  `final` stored/used outcomes as persisted/published, and **refuses to
  create a durable row without verified chat_id and purpose** — no global-only
  chatless row, no cross-chat leak, no stage-name purpose fallback.

**Regression coverage (`tests/test_vmq_s03_run_funnel.py`, now 7 passed):**

- actual `record_lifecycle`→`flush_events`→chat/global/restricted snapshot
  with production archive lifecycle payload shape: rows `(draw-archive-op-1,
  chat=100, purpose=archive_sample)`, events carry `chat_id=100`,
  `trace_id=operation_id`, entity `purpose/chat_id`; chat100 counts 2 runs /
  1 accepted / 1 persisted / 1 not_persisted with rates 0.5/1.0, global counts
  identical, restricted 0, other chat `no_data`;
- lifecycle-shaped call omitting explicit context resolves chat/purpose/op from
  durable `task_jobs.payload` and attributes correctly;
- real end-to-end archive job handler `_archive_sample_select_and_enqueue` →
  `execute_archive_sample_job` → flush → chat/global/restricted funnel:
  single run `draw-s03-archive-real`, `chat_id=-100`,
  `purpose=archive_sample`, suggested/accepted/persisted 1/1/1, other chat no
  leak;
- prior 4 funnel tests preserved (counts/denominators, no-denominator/dupes,
  TTL/replay unavailable, scope/master-off/lightweight status).

**Checks after fix (candidate `c3fc817e8`):** new S-03 suite **7 passed**;
focused affected 31 files **556 passed, 7 failed** (same pre-existing baseline
classes, candidate-induced 0); combined audit **358 passed**; R06 focused
**614 passed**, matrix **231/231**, baseline **7 fixed/0 candidate failures**;
smoke **338 passed**; migration v67→v68 idempotence **ok=true**; JS/compile/diff
clean; no schema version change (kept v68 additive). S-03 remains **REVIEW**
(no VERIFIED); live/preprod evidence and independent re-review pending.
