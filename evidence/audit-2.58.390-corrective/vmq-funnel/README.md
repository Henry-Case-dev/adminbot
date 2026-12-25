# AUDIT-390-VMQ-FUNNEL — corrective for VMQ-ONTO-01 S-03 QAN funnel

Date: 2026-12-25
Branch: `audit-390-vmq-funnel` (base `057b52afe`, production 2.58.390)
Scope: owner audit 2026-12-25 §3 (`plans/owner_inputs/2026-12-25-audit-release-2.58.386-390.md`):
cross-chat operation identity conflict and conversion denominator/inconsistency.
Pure backend; no UI/JS, owner prompts/Personality/Style/Expression/settings/
tariffs/PERMsoc/requirements-map changes.

## Traced `operation_id` uniqueness boundary (code evidence)

`operation_id` (durable funnel `run_key`) is the **global** identity of one QAN
operation/run, not a chat-local key:

- `services/mca_random_source.py`: draw/journal ids are UUID4 hex
  (`draw_id = uuid.uuid4().hex` at lines 4159, 6317; claim id at 4086).
- `services/mca_exploration.py`: archive/belief/association/stale lifecycle
  `op_id` prefers `payload.draw_id` (the UUID), then `package_run_id`, then
  `job_id` (lines 1844, 1891, 2220, 2654 and 1806/2182/2616 in the pre-fix
  base); `TaskJobStore` job id defaults to `uuid.uuid4().hex`
  (`services/task_supervisor.py:581`).
- `services/mca_exploration.py:997`: conversation exploration defaults to
  `uuid.uuid4().hex[:16]`; `services/direct_chat_service.py:24423-24424`
  passes `correlation_id` (UUID4 hex from `usage_events.new_correlation_id()`,
  `services/usage_events.py:120-122`, with UUID fallback).
- Time-based ids embed chat where they can repeat:
  `services/dream_worker.py:1159` `f"sleep:{chat_id}:{run_at}"`,
  `services/dream_worker.py:2592/2864` `pipeline_run_id` or
  `f"deep:{chat_id}:{now}"`; `services/nostalgia_worker.py` uses draw UUID or
  `f"nostalgia:{chat_id}..."`; `services/meme_initiative.py:3701/4240` uses
  the job id UUID.
- Note: `dream_worker.py:2096` package run id `f"dream:{now_ts}"` is a
  fallback, not the primary draw identity; `after_sleep_direction` enqueues at
  most one background job per call and selection payloads carry the UUID
  `draw_id`.

Therefore the invariant is: **`operation_id` is globally unique; a same-id
event claiming another chat is inconsistent**. It must not merge into or move
facts from the first chat's row, and `run_key` must not become chat-scoped
(preserving existing S-03 `run_key = operation_id` contract and durable rows).
`record_funnel_event` now detects an existing row with a different `chat_id`
and returns `False` without touching the row (`services/mca_exploration.py:453-462`);
the event detail itself remains in `mca_events` under its own chat scope, and
a warning is logged.

## Conversion / inconsistency model

- `counts.*` remains the raw per-run flag aggregate (existing contract).
- Conversion (`funnel` stage `persisted_or_published` and
  `denominators.persisted_or_published`) uses the **accepted run set** for both
  numerator and denominator: `accepted=1 AND persisted_or_published=1` over
  `accepted=1` (`services/mca_exploration.py:617-624, 671-719`). No clamping;
  numerator is a subset of denominator so the rate cannot exceed 1.0.
- Runs with `persisted_or_published=1 AND accepted=0` are reported separately
  in additive `inconsistent.persisted_without_accepted` (also zero in
  `StatusService` disabled/unavailable shapes) and excluded from the accepted
  conversion numerator, never silently dropped. Because flags are OR-ed per
  run row (existing S-03 semantics), a late `accepted`/`decision_delivered`
  event reconciles the run on the next snapshot without mutating history.
- No schema/migration change: schema stays v68 (`mca_random_funnel_runs`
  unchanged; no new columns/tables). `suggested=1` on first insert is the
  existing S-03 run-entry semantics (kept; existing tests rely on it).

## Pre-fix reproduction (temporary SQLite + project DDL/handlers)

Command:
```
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python \
  evidence/audit-2.58.390-corrective/vmq-funnel/probe_funnel_audit.py \
  --out evidence/audit-2.58.390-corrective/vmq-funnel/probe-prefix.json
```
Actual pre-fix output (`probe-prefix.json`):

- Cross-chat conflict (chat 1 suggestion only, chat 2 accepted+persisted with
  same `op-conflict`):
  - row before chat-2 event != row after (`row_unchanged=false`)
  - chat 1: `runs=1 suggested=1 accepted=1 persisted_or_published=1`
  - chat 2: `runs=0` (no runs)
  - global: `runs=1`
  - `mca_events` retained both events (chat ids `[1, 2]`)
- Conversion inconsistent (run 1 both true; run 2 `decision_delivered=false,
  published_or_persisted=true`):
  - counts `runs=2 suggested=2 accepted=1 persisted_or_published=2`
  - `denominators.persisted_or_published = {numerator: 2, denominator: 1, rate: 2.0}`
  - funnel persisted stage `{count: 2, denominator: 1, rate: 2.0}` (200%)
  - no `inconsistent` accounting
- Late reconciliation before late accepted event:
  - denominator `{numerator: 1, denominator: 0, rate: null}`, no separate
    inconsistent indicator
- Retention after prune kept the same 2/1 = 2.0 aggregate.

## Post-fix verification (same probe scenarios)

Command:
```
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python \
  evidence/audit-2.58.390-corrective/vmq-funnel/probe_funnel_audit.py \
  --out evidence/audit-2.58.390-corrective/vmq-funnel/probe-postfix.json
```
Actual post-fix output (`probe-postfix.json`):

- Cross-chat conflict:
  - `row_unchanged=true`; chat 1 stays `runs=1 suggested=1 accepted=0
    persisted_or_published=0`
  - chat 2 remains `runs=0` (no phantom row); global `runs=1`
  - raw event detail still in `mca_events` for chats `[1, 2]`
- Conversion inconsistent (same two runs):
  - counts `runs=2 suggested=2 accepted=1 persisted_or_published=2`
  - `inconsistent.persisted_without_accepted = 1`
  - `denominators.persisted_or_published = {numerator: 1, denominator: 1, rate: 1.0}`
  - accepted denominator `{numerator: 1, denominator: 2, rate: 0.5}`
  - funnel persisted stage `{count: 1, denominator: 1, rate: 1.0}` (no >100%)
- Late reconciliation:
  - before late accepted: `accepted=0`, raw persisted `1`,
    `inconsistent.persisted_without_accepted=1`, conversion `{0, 0, null}`
  - after late accepted: `accepted=1`, conversion `{1, 1, 1.0}`,
    `inconsistent.persisted_without_accepted=0`
- Duplicate events (4 events, same run): `event_count=4`, flags stay
  `suggested=1 accepted=1`, conversion bounded `0.0..1.0`.
- Reverse order (accepted+persisted then suggested, then duplicate): one run,
  `event_count=2`, `suggested=1 accepted=1 persisted=1`, rates `1.0`.
- Retention prune (90d, events pruned `2`, events left `0`):
  - durable rows survive: counts `runs=2 accepted=1 persisted=2`,
    conversion `{1, 1, 1.0}`, `inconsistent.persisted_without_accepted=1`,
    `detail_replay.reason=events_expired_after_retention`.
- Scope isolation: chat 100/200/300 each `runs=1`, chat 300 inconsistent=1,
  global `runs=3`, unknown chat 999 `state=no_data`.

## Automated tests

Added 5 tests to `tests/test_vmq_s03_run_funnel.py` (suite now 12 tests):
cross-chat conflict immutability + chat/global scope; conversion denominator +
separate inconsistent count; inconsistent first event + duplicates + late
accepted reconciliation; reverse stage order/duplicate idempotence; retention
prune preserving valid conversion and separate inconsistent count. Existing 7
S-03 tests remain unchanged except one additive assertion on the disabled
shape's `inconsistent` field.

Commands/results:
- `ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q tests/test_vmq_s03_run_funnel.py`
  → **12 passed** (1 warning).
- Focused batch (`test_vmq_s03_run_funnel.py`,
  `test_vmq_q1_consumer_influence.py`, `test_mca10b_random_applications_block_{a,b,c,d}_round1041.py`,
  `test_mca13_event_contract_round1027.py`,
  `test_mca10a_random_source_block_d_round1037.py`, `test_status_service.py`,
  `test_mca14_schema_additive_round1027.py`, `test_lp_combined_integration_01.py`)
  → **185 passed, 1 failed**.
  - Baseline/unrelated failure:
    `test_mca10a_random_source_block_d_round1037.py::test_build_snapshot_contains_random_block`
    fails with `TypeError: _no_health() got an unexpected keyword argument
    'purpose'` because that test's monkeypatch stub predates the current
    `StatusService._check_health(..., purpose=...)` call in `_build_llm_card`;
    this change touches neither `_check_health` nor `_build_llm_card`.
- Status/QRNG focused batch (`test_asap8_v6_c06a_status_ui.py`,
  `test_r04_04_qrng_api.py`, `test_q07_field_stats.py`,
  `test_r04_04_qrng_matrix.py`) → **50 passed**.
- `python -m py_compile` on changed files + probe script and `git diff --check`
  → OK.

## Honest limits

- No live Telegram, production DB, LLM/QRNG calls or real events were used;
  probe/test data are synthetic events on temporary SQLite through production
  handlers/DDL.
- Cross-chat conflicting event detail is preserved in `mca_events` and logged,
  but the durable funnel does not add a separate conflict counter (no schema
  change; first row must stay untouched). After event retention prune that
  conflict detail is gone; no phantom run was created in either chat.
- Inconsistency accounting covers the conversion contradiction
  `persisted_or_published=1 AND accepted=0`; stage flags remain monotonic
  OR-ed per S-03 (a later contradictory `false` never retracts an already
  observed `true` stage).
- Existing unrelated baseline test failure listed above remains outside this
  change.
