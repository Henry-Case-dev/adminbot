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
