# SHOP-SCHEDULE-CALENDAR-01 — evidence

**Base:** `55e67d1221a2dc86beb1d0e64d0569d496b5671e` (SHOP-AGENTIC-EXECUTION-01
candidate merged onto production 2.58.299 v59; claims/replacements and the
agentic directive runtime already present, not re-implemented).
**Candidate (R2):** `f24fd40a177efa48847ff0c948efad3f16fb2df6`
**Tree (R2):** `5fb3357f31abd3b895f43722708d7332d6c099f1`
**R1 candidate (historical):** `e8506ebb7d2845f4f4c6e8067f4ffc47d0ebfbfa`
**Branch:** `shop-schedule-calendar-01` (isolated worktree, no push/deploy/SSH,
no real Stars).

## R2 — SCHED-R1-01 / SCHED-R1-02 correction

**Reviewed R1:** `plans/features/epic-living-personality/evidence/review-calendar-r1.md`
(commit `a9f87526`), verdict NEEDS_FIXES.

### Root cause (SCHED-R1-01)

`is_missed` defined a missed occurrence only as "the following scheduled slot
has arrived". For a daily 09:00 `skip` directive the following slot is 24h
later, so a slot claimed at 23:00 the same day (or 08:59 next day) was still
"late but runnable" and the normal run path executed it. The skip policy had
no lateness/relevance bound of its own; the reviewer's real-runner probe
correctly reproduced the §9 violation ("missed morning alarm must not be
published at night").

### Grace rule and value

- `services/schedule_calendar.SKIP_LATE_GRACE_SECONDS = 3600` (one hour).
- Effective grace is `min(period, 3600)` (`lateness_grace_seconds`): daily,
  weekly, monthly and yearly alarms get one hour; a short interval gets at
  most its own period, so a 10-minute feed never receives a one-hour grace.
- `is_beyond_grace` uses strict `>`: exactly at the boundary is still
  runnable, one second later is skipped.
- Scope: the window is the **skip** relevance rule only. `merge`, `run_late`
  and `catch_up` keep their contract-defined missed-slot behaviour (one
  merged run, one late run, or a full one-by-one catch-up); applying skip's
  window to them would change their defined semantics. `at` keeps the plan's
  own `expires_at` as its relevance bound (design §5.3). No per-product value
  and no unbounded window were introduced.
- Rationale: §9 names the morning-alarm case; one hour keeps the alarm in the
  morning, is short relative to any calendar occurrence, and leaves a real
  recovery margin for scheduler downtime. The period cap prevents a short
  interval from getting a disproportionately long window.
- A skipped slot is audited with the exact `scheduled_at`, `lateness_seconds`,
  `beyond_grace`, `missed_count` and `policy`; `run_count` is unchanged and
  the next future slot is scheduled.

### Ordering (SCHED-R1-02)

The misfire branch moved **after** the durable scope/emergency-stop check in
`DirectiveRunner._run_claim_inner`. A stopped schedule now stops (`state =
stopped`, `next_due_at = NULL`) and never advances; a paused schedule remains
paused with its `next_due_at` unchanged. The on-time and missed paths now have
the same lifecycle ordering.

### RED / GREEN

RED on the pre-fix candidate `72d5752e8` (real store, new tests copied into a
temporary detached checkout): `test_skip_same_day_night_does_not_publish_a_morning_alarm`
and `test_skip_grace_boundary_inside_is_allowed_outside_is_skipped` **failed**
(the 23:00 run executed and the just-outside run did not skip).

GREEN on `f24fd40a1`: both tests pass; the existing 22 schedule tests remain
green (27 total). A 2h-interval grace test and two control-ordering tests were
added. Temporary RED checkout was restored and removed without `--force`.

### R2 test counts

| Suite | Result |
|---|---|
| `tests/test_schedule_calendar.py` | **27 passed** (22 existing + 5 new) |
| `tests/test_managed_directives.py` | **41 passed** |
| `tests/test_shop_agentic_execution.py` | **30 passed** |
| `tests/test_shop_personality_task_effects.py` | **49 passed** |
| Combined schedule/managed/agentic/effects | **147 passed** |
| Full shop set (27 files) | **664 passed, 4 failed** (same 4 base-identical IDs) |
| Prompt set (7 files) | **153 passed, 1 skipped, 2 failed** (same 2 base-identical IDs) |
| `compileall` / `git diff --check` | exit 0 / exit 0 |

Base proof: detached `55e67d12` (temporary worktree, removed) reproduces the
same six failure IDs: the four shop tests and the two prompt tests listed in
R1. No new failure or flake.

### Housekeeping

- Removed the stale registered base worktree
  `C:\Users\main\AppData\Local\Temp\opencode\base-calendar-55e67d12`
  (verified clean, detached at `55e67d12`) with `git worktree remove`, no
  `--force`.
- `tests/test_evol018_prompt_audit.py` stale comments corrected from 366/72
  to the actual **369 files / 84 candidates** (assertions unchanged;
  `docs/prompt-versioning-contract.md` was already correct).

### Still-open (honestly deferred, not claimed by R2)

- **C2 tail:** the pre-purchase panel estimate line still needs the TASK
  frozen-plan/preflight wiring; `estimate` is present in the task preview
  payload, not yet rendered on the first preview card.
- **§5.5:** `ProductKey.TASK.max_duration_seconds = 90*86400` and the
  duplicated `shop_panel.parse_callback` guards remain; monthly/yearly terms
  from calendar arithmetic are deferred to that cap-removal slice.
- **Unbounded calendar/interval** ("until I cancel") remains refused by
  `_bounded`; design §5.1/§5.2 intentionally scopes this slice to bounded
  schedules. Do not claim full §8 completion until this is decided.
- Live Telegram E2E, production deploy/restart and real rate limits were not
  exercised; this is a decision/durable-state slice.

## Scope

`plans/owner_inputs/2026-12-04-action-runtime-capability-acceptance.md`
§7 (long/intensive tasks and scale), §8 (calendar/time/schedules), §9
(missed runs), §12 (periodic fresh data), §19 (platform limits), §21
(independent scenarios) as they apply to scheduling, per
`plans/features/epic-living-personality/design-auction-conflict-calendar.md`
§5. No new scheduler, executor, queue, money path or DDL.

## Requirement -> implementation -> test

| Requirement | Implementation | Tests |
|---|---|---|
| Calendar trigger with day/time anchoring and timezone (§8, design §5.1) | `services/schedule_calendar.py`: `validate_calendar_trigger`, `next_occurrence`, `first_occurrence`; `services/managed_directives.py`: `TRIGGER_CALENDAR`, `_validate_trigger` calendar branch, `_initial_next_due`, `_next_due_after_run` | `test_calendar_daily_across_spring_gap_and_fall_fold`, `test_calendar_weekly_anchor_and_until_bound`, `test_calendar_trigger_validation_rejects_ambiguous_fields`, `test_calendar_next_run_is_anchored_across_restart` |
| Daily / weekly / monthly / yearly recurrence; month length, Feb 29, DST gap/fold (§8) | direct per-frequency local-date computation; `chat_clock.local_wall_to_utc` for every wall time; monthly `monthrange` clamp; yearly month/day from `anchor_date` | `test_calendar_monthly_clamps_31st_and_yearly_handles_feb29` (incl. anchor mid-month), `test_calendar_daily_across_spring_gap_and_fall_fold`, `test_calendar_next_occurrence_is_strictly_monotonic` (400 steps, four zones) |
| Interval and calendar are distinct; interval grid must not drift across restart or pause/resume (§8, design §5.2) | durable grid anchor `starts_at` or `created_at`; `first_interval_slot`/`next_interval_slot`; resume recomputes the next grid slot, never `now + every` | `test_interval_grid_is_anchored_and_weekday_filtered`, `test_interval_grid_does_not_drift_across_restart`, `test_pause_blocks_scheduled_run_and_resume_skips_to_next_future` |
| "Каждые два часа по будням" (§8) | optional interval `weekdays` + frozen local `tz`; weekday-aware grid alignment and missed counting | `test_interval_grid_is_anchored_and_weekday_filtered`, `test_parse_plan_interval_weekdays_needs_the_chat_zone` |
| Absolute/relative bounds: `until` / `expires_at` / `max_runs`; no unbounded calendar (§8) | `_bounded` accepts calendar `until`; create derives `expires_at` from `until`; `next_occurrence` returns `None` beyond `until`; impossible schedule refused at create | `test_calendar_weekly_anchor_and_until_bound`, `test_calendar_trigger_validation_rejects_ambiguous_fields` |
| Missed-run semantics: not one hard rule; no silent drop; no burst (§9, design §5.3) | `is_missed` = following scheduled slot arrived; `misfire_policy` per plan (default `at=run_late`, `interval=merge`, `calendar=skip`); `skip` writes one audit row and no step rows; `merge`/`run_late` run once with `missed_count`; `catch_up` advances one slot per tick; all audited in `action_directive_audit` | `test_misfire_skip_runs_nothing_and_records_the_miss`, `test_misfire_merge_runs_once_with_missed_count`, `test_at_trigger_is_never_missed_and_runs_late_once`, `test_catch_up_runs_each_missed_slot_once_and_not_after_restart` |
| Pause/resume, expiry, cancellation, emergency stop interact with schedules; a paused/stopped schedule never fires (§9/§16) | existing lifecycle states filter `claim_due`; pause keeps `next_due`, resume computes the next future slot; cancel/stop drop pending steps; emergency stop is checked before every step; no schedule bypass | `test_pause_blocks_scheduled_run_and_resume_skips_to_next_future`, `test_cancel_during_scheduled_run_blocks_later_steps`, `test_emergency_stop_during_scheduled_run_blocks_later_steps`, `test_emergency_stop_prevents_a_pending_scheduled_run` |
| Long task across restart keeps honest state, never double-starts, never duplicates delivery (§15/§18) | existing per-step lease + occurrence key + `consume_for_action`/loop gate reused unchanged; a consumed step resolves to `STEP_UNKNOWN` after restart and later steps are skipped | `test_consumed_scheduled_step_never_delivers_twice_after_restart`, `test_two_runners_never_start_the_same_scheduled_occurrence` |
| Periodic runs read fresh data, frozen plan is not replayed/mutated (§12) | every occurrence re-executes the frozen steps; `tool`/`loop` dispatch again; planner prompt rule 8 explicitly forbids putting a once-fetched value into `deliver`; trigger/steps are never rewritten by a run | `test_periodic_tool_runs_read_fresh_data_on_every_occurrence` |
| Scale estimate before a large schedule (§7, design §5.4) | `estimate_runs` (presentation only, no cap); `shop_task_effect.preview` attaches `estimate` for >1 expected runs; `trigger_label` renders calendar/interval-weekday schedules | `test_hourly_year_estimate_is_8760_without_a_cap`; preview path exercised by existing task-effect tests |
| Planner may never choose the timezone; server injects the chat zone (§8) | `parse_plan(timezone=...)` overwrites `tz` for calendar/interval-weekdays, refuses without a valid chat zone, fills a missing daily/weekly/monthly `anchor_date` from the chat-local date; `compile_plan` injects the local wall clock; `build_llm_compiler` resolves via `chat_clock.resolve_chat_timezone` | `test_parse_plan_calendar_requires_and_overrides_the_chat_zone`, `test_parse_plan_interval_weekdays_needs_the_chat_zone`, `test_task_plan_prompt_pins_match_registry` |
| No artificial caps (§19/§26) | no new message/step/token/time limits; direct O(1)/per-occurrence calendar math; `run_due(limit=20)` remains the existing batch bound; `max_runs`/`until`/`expires_at` only | monotonic/estimate tests; full agentic suite unchanged |

## Test evidence (R1, historical; R2 counts above)

Commands run from the isolated worktree.

| Suite | Result |
|---|---|
| `tests/test_managed_directives.py` | **41 passed** |
| `tests/test_shop_agentic_execution.py` (full agentic suite, incl. prompt-pin test) | **30 passed** |
| `tests/test_schedule_calendar.py` (new) | **22 passed** |
| `tests/test_shop_personality_task_effects.py` | **49 passed** |
| Full shop set (`tests/test_shop_*.py` + `test_schedule_calendar.py`, 27 files) | **659 passed, 4 failed** (all 4 base-identical, below) |
| Prompt set (`test_evol018_prompt_audit`, `test_soul1_registry_completeness`, `test_prompt_baseline`, `test_prompt_field_audit`, `test_evol016_prompt_activation`, `test_prompt_versioning_enforcement`, `test_prompt_migrations`) | **153 passed, 1 skipped, 2 failed** (both base-identical, below) |
| `py -3 -m compileall -q services handlers tests` | exit 0 |
| `git diff --check` | exit 0 |

### Base-identical failures (verified on detached `55e67d12` checkout)

| Test | Base result |
|---|---|
| `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants` | **failed on base** |
| `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute` | **failed on base** |
| `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds` | **failed on base** |
| `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds` | **failed on base** |
| `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` | **failed on base** |
| `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` | **failed on base** |

Base verification used a temporary detached worktree at
`C:\Users\main\AppData\Local\Temp\opencode\base-calendar-55e67d12`
(removed after the checks). No product change targets those failures.

### Prompt registry pin (intentional, same commit)

`SHOP_TASK_PLAN_SYSTEM_PROMPT` gained calendar/weekdays/misfire, the
server-provided chat wall clock and the fresh-data rule. The registry seal was
updated in the same commit: label `shop-task-plan-03`, seal
`8be71c171763`, `FACTORY_SET_SHA256_12 = 7a7ba6baf76c`. The new module
`services/schedule_calendar.py` (no prompt constants) moves the EVOL-018
audited file count from 368 to 369; `tests/test_evol018_prompt_audit.py` and
`docs/prompt-versioning-contract.md` §5 were updated together.

## Coverage and honesty

### Covered in this slice
- calendar recurrence with the frozen chat zone; DST gap/fold, month clamp,
  Feb 29, weekly, yearly; anchor date lower bound;
- interval grid anchoring (restart/pause no drift) and local weekday filters;
- `skip` / `merge` / `run_late` / `catch_up` with durable audit, no burst,
  `run_count` semantics preserved for skipped occurrences;
- pause/resume/cancel/emergency interaction; two-runner single start;
- restart after a consumed scheduled step: no second delivery, honest
  `STEP_UNKNOWN`; periodic re-execution (fresh tool reads) with the frozen
  plan unchanged;
- planner timezone ownership, missing-anchor fill, grammar rejection;
- scale estimate computation and task-preview attachment.

### Not verified here (honest limits)
- **Live Telegram E2E** in «Тестовая» (`-1005778012842`) was not run. This
  slice is decision/math/durable-state; no live delivery claim is made.
  Existing live gates remain for the delivery/release path.
- **Production**: no deploy, no effective-state, no restart of the live
  process. The scheduler tick/persisted `next_due_at` is proven on a real
  SQLite store with the production code, but not on the production host.
- **Long calendar terms** (months/years) are proven on controlled clocks and
  direct arithmetic, not by waiting; this is the contract-approved equivalent.
- The admin/web panel does not yet show a dedicated schedule/estimate line.
  `estimate` is present in the task preview payload; the visual line is the
  C2 tail below.
- Real 429/FloodWait/Telegram rate limits were not exercised in this slice.

### Non-blocking follow-ups (not silently dropped)
1. **C2 tail:** render the calendar/estimate line in `services/shop_panel.py`
   / `handlers/shop_panel.py` before purchase. The base currently wires only
   the avatar checkout preflight; the TASK plan is still compiled in the
   effect path, so there is no frozen plan available at the first preview
   card. This belongs after the TASK preflight/frozen-plan wiring (A).
2. **§5.5 TASK duration cap:** `services/shop_catalog.py`
   `ProductKey.TASK.max_duration_seconds = 90*86400` and the duplicated
   `90*86400` guards in `services/shop_panel.parse_callback` still exist.
   Replace with `shop.products.task.max_duration_seconds` (absent = no upper
   bound) and derive monthly/yearly terms by calendar arithmetic. This
   removes a limit; it is not a schedule-execution defect and does not affect
   the scheduler behaviour proven above.
3. Timezone changes after purchase are deliberately **not** re-anchored: the
   zone is frozen with the plan so a permanent schedule cannot silently
   shift. An explicit re-anchor action would be a separate product decision.
4. Planner quality for data feeds: the prompt now forbids a once-fetched
   value in `deliver`, but the model can still choose a poor plan. This is a
   prompt/plan-audit quality signal, not a code defect; no artificial cap or
   retry loop was added.

## Safety

No DDL, no migration, no second scheduler/executor/queue, no claims edits, no
change to the reviewed agentic `$ref`/behavior/loop semantics. No secrets,
production access, SSH, push or Stars. Worktree is isolated on branch
`shop-schedule-calendar-01`.
