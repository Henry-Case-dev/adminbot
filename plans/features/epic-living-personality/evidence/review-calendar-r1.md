# SHOP-SCHEDULE-CALENDAR-01 — independent review R1

**Date:** 2026-12-03
**Reviewer:** independent Reviewer (DeepSeek V4.1 Flash 1017); no product,
test, shared-plan edits, no push/deploy/SSH/Stars.
**Contract:** `plans/owner_inputs/2026-12-04-action-runtime-capability-acceptance.md`
§7/§8/§9/§12 (and design `plans/features/epic-living-personality/design-auction-conflict-calendar.md` §5).

## Identity (verified)

| Item | Value |
|---|---|
| Requested candidate / HEAD | `72d5752e8f18ad1b61beb1c9fd22061d2fb26df3` (`docs(evidence): ...`) |
| Product commit | `e8506ebb7d2845f4f4c6e8067f4ffc47d0ebfbfa` |
| Product tree | `fdab1f743168b51d1cb34eeb417ed2a870368bd5` (the tree named in the request) |
| HEAD tree | `b66582d90f3162557ba8bb75d160f206f8444479` (adds only the Builder evidence file) |
| Base | `55e67d1221a2dc86beb1d0e64d0569d496b5671e`; verified ancestor, 2 commits ahead |
| Worktree | clean; branch `shop-schedule-calendar-01` |

The requested candidate hash is the docs/evidence commit; the product diff is
exactly `55e67d12..e8506ebb` and the tree is the requested `fdab1f...`.
No divergence.

## Verdict: **NEEDS_FIXES**

One blocking contract defect: the default calendar `skip` policy still runs a
stale occurrence at night when the *following* slot has not arrived. One
non-blocking control-state inconsistency (skip before scope stop). The core
calendar/grid math and durable-state tests are otherwise strong; the base
failures are genuine baseline failures.

## Blocking finding

### SCHED-R1-01 — `skip` decides "missed" only by the following slot; a morning alarm runs at night

**Expected:** §9: "Пропущенный утренний будильник не публиковать ночью." A
daily 09:00 `skip` occurrence that was never run at 09:00 must not execute 14
hours later (or 23h59 later); a missed occurrence is a missed occurrence, not
"late but still runnable until tomorrow".

**Actual:** `schedule_calendar.is_missed` defines missed only as
`now >= next_occurrence(next_due_at)` (`services/schedule_calendar.py:428-432`);
for a daily slot the following occurrence is 24 hours later. There is no
lateness/relevance bound for `skip`. `DirectiveRunner._scheduled_misfire`
(`services/managed_directives.py:3267-3289`) therefore returns `None` and the
normal run path executes the stale slot at 23:00.

Independent probe (real SQLite store, real runner; no product edits):

```
create daily 09:00 UTC, skip, at 08:00 -> next_due 09:00
run at 2026-01-05 23:00 -> steps_run=1, scheduled_at=09:00, no misfire audit
run at 2026-01-06 08:59 -> steps_run=1, scheduled_at=09:00, no misfire audit
run at 2026-01-06 09:01 -> misfire_skipped, steps_run=0, one audit row
```

At 23:00 and 08:59 the `deliver` step would be sent; only after the next 09:00
does the policy skip. This directly fails the §9 alarm example and the
`DEFAULT_MISFIRE` comment "alarms: no late-morning alarm at night"
(`services/schedule_calendar.py:56-60`). The new test suite only exercises a
multi-day-late skip (`tests/test_schedule_calendar.py:333-358`); it has no
same-day late / night boundary test, so it cannot catch this.

**Required correction:** define and apply a bounded lateness/relevance rule for
`skip` (per plan or policy; e.g. a grace window/time-of-day relevance) before
executing; then audit and advance to the next future slot as now. Add regression
tests at the same-day night point and at the chosen grace boundary. Do not
"fix" this by switching the default to `run_late` (that would still publish at
night).

## Non-blocking findings / gaps

### SCHED-R1-02 — skip is processed before the scope stop check

`_run_claim_inner` handles a missed `skip` before `_check_scope_stopped`
(`services/managed_directives.py:3430-3459`). Probe with an active chat
emergency stop and a missed daily `skip`:

```
skip -> True misfire_skipped state=active next=<next future>, no executor calls
merge/run_late/catch_up -> emergency_stop state=stopped
```

No execution/delivery occurred (the grant was revoked), so this is not a
delivery bypass in the probed chat-scope case. But the on-time path stops the
directive, while the missed-skip path leaves it ACTIVE and advances it; the
same lifecycle should not depend on whether the slot happened to be missed.
Move the scope/grant check before the misfire branch (or make the skip branch
perform the same stop/drop behavior). A global-scope directive with a
chat-local stop was not probed; that variant deserves the same ordering fix.

### SCHED-R1-03 — C2 tail and the §7/§8 limits are not delivered by this candidate

These are honest, declared follow-ups, not calendar-math defects, but they mean
this candidate cannot claim full §7/§8 acceptance:

- The pre-purchase panel estimate is still absent: `preview` can only attach
  `estimate` when a frozen plan is passed, and the panel does not pass one yet
  (`services/shop_task_effect.py:152-204`; Builder evidence C2 tail). The
  estimate computation itself is correct (see below), but §7's "user sees the
  scale before confirming" remains unverified.
- `ProductKey.TASK.max_duration_seconds = 90*86400` and the duplicated
  `shop_panel.parse_callback` guards remain. This is the design's §5.5
  "existing artificial cap that must go"; it is a contract gap for the parent
  (§7 "no maximum term", §8 monthly/yearly/indefinite terms), not a defect in
  the calendar recurrence code. It should stay explicitly pending.
- `_bounded` still refuses unbounded interval/calendar schedules
  (`services/managed_directives.py:1045-1054`), so §8/C06 "until I cancel" is
  not supported by this slice (the design explicitly excludes unbounded
  calendars). Do not describe the epic as complete on §8 until this is decided.

`estimate_runs` also returns `count=1` for an interval bounded only by
`max_runs` (no `expires_at`), so a max_runs-only preview has no useful scale
estimate; the end condition still shows "Не более N запусков". This is a
presentation gap in the C2 tail, not a scheduler defect.

### SCHED-R1-04 — housekeeping/doc drift (non-blocking)

- Builder evidence says the temporary base worktree was removed, but
  `C:\Users\main\AppData\Local\Temp\opencode\base-calendar-55e67d12` is still
  registered (clean, detached at `55e67d12`). Remove it when safe; it is not a
  product artifact.
- `tests/test_evol018_prompt_audit.py` comments still say 366 files / 72
  candidates while the pinned actuals are 369 / 84 (the assertion and
  `docs/prompt-versioning-contract.md` are correct). Update the stale comments
  in the same file so the next pin change is not misread as loosening.

## Independent probes (all on the exact product tree)

### Calendar recurrence

Independent oracle: Python `zoneinfo`, local-date constraint per frequency,
fold=0 for ambiguous wall times, first valid minute after a gap; no call into
`schedule_calendar.next_occurrence`.

- 128 triggers (8 IANA zones: Europe/Berlin, America/New_York, Asia/Kathmandu,
  Australia/Lord_Howe, America/Santiago, Pacific/Auckland, UTC, Europe/Moscow;
  4 times: 00:00, 01:30, 02:30, 23:45; daily, weekly-Sunday, monthly-31,
  yearly-Feb-29), 8 consecutive occurrences each = **1024 occurrences, 0
  mismatches**. Includes spring gap, fall fold, month-end clamp, Feb 29,
  midnight transitions (Santiago) and half-hour DST (Lord Howe).
- Exhaustive boundary probe: 7 anchor dates x 31 monthdays x 8 `after` points =
  **0 monthly mismatches**; 7 anchors x 3 times x 8 `after` = **0 yearly
  mismatches** (includes Feb 29 anchors and Dec 31 anchors).
- `test_calendar_next_occurrence_is_strictly_monotonic` (400 steps, four zones)
  passes; repeated sequences in the oracle are strictly increasing and
  duplicate-free.

### Anchored interval grid

- Grid phase invariance over `every` in {1, 60, 3600, 7200, 86400, 90000},
  several anchors and `now` values: **0 mismatches**; a late run keeps
  `anchor + k*every`.
- Weekday filter brute force (6 zones incl. Santiago/Lord Howe; every in
  {1800,3600,7200,21600}; four weekday sets; 10 slots): **0 mismatches**.
- `count_missed` vs brute force (5 zones, 4 intervals, 3 weekday sets, 20
  random windows): **0 mismatches**. Longer-than-day intervals and their
  weekday grids: no functional mismatch (the only oracle `[]` vs `None`
  differences were impossible weekday grids that correctly have no slot).

### Durable runner / misfire / control

- `catch_up` across restart: first run scheduled 11:00 `missed_count=3`;
  after close/reopen the next run scheduled 12:00 `missed_count=2`; no duplicate
  occurrence. `merge` and `skip` after restart: no due/no duplicate.
- `run_late`/merge at a missed slot: exactly one run, context `misfire` and
  `missed_count`; audit row written; next due future.
- `catch_up` interval: one run per `run_once`, next due advances one slot;
  `max_runs=2` completes after two runs.
- Two concurrent runners on a `skip` slot: one `misfire_skipped`, one
  `directive_no_due`; no double run.
- Pause during a multi-step run: later step is not executed; the consumed step
  resolves to the existing honest unknown path on a later attempt, never
  re-delivered (matches the existing `consume_for_action` guard).
- Emergency stop + on-time run: stops/no executor call (existing test).
- Emergency stop + missed `skip`: see SCHED-R1-02 (active, no delivery).

### Test evidence (reproduced exactly)

| Suite | Result |
|---|---|
| `tests/test_managed_directives.py` | **41 passed** |
| `tests/test_shop_agentic_execution.py` | **30 passed** |
| `tests/test_schedule_calendar.py` (new) | **22 passed** |
| `tests/test_shop_personality_task_effects.py` | **49 passed** |
| Full shop set (27 files) | **659 passed, 4 failed** (same 4 names on base) |
| Prompt set (7 files) | **153 passed, 1 skipped, 2 failed** (same 2 names on base) |
| `py -3 -m compileall -q services handlers tests` | exit 0 |
| `git diff --check 55e67d12..72d5752e8` | exit 0 |

Base verification used detached `55e67d12` in
`C:\Users\main\AppData\Local\Temp\opencode\review-base-calendar-r1`:
the four shop failures and two prompt failures below reproduce with the same
names on base.

| Test | Base result |
|---|---|
| `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants` | failed on base |
| `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute` | failed on base |
| `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds` | failed on base |
| `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds` | failed on base |
| `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` | failed on base |
| `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` | failed on base |

No new failure or flake was observed. The 4 shop failures are not in files
touched by this diff; the 2 prompt failures are baseline.

### Prompt pin / audit count

- `pr.sha12(pr.factory_text("shop.task_plan")) == "8be71c171763"` and
  `pr.FACTORY_REVISION_LABELS["shop.task_plan"] == "shop-task-plan-03"`.
- `pr.factory_set_fingerprint() == "7a7ba6baf76c"`.
- Audit count: **369 files, 84 candidates, 2 allowlisted, 82 closed, 0 outside**
  on the exact tree; the new module has no prompt constants, so the 369 pin and
  the `shop.task_plan` seal are legitimate, not loosened. The prompt diff adds
  calendar/weekdays/misfire and the fresh-data rule; it does not truncate or
  impose a new instruction quota.

## Honest limits (not verified)

- No live Telegram E2E in «Тестовая», no production deploy/restart, no real
  Stars, no real rate-limit/FloodWait exercise.
- No UI change in this candidate; therefore no Playwright/Browser Use UI check
  is applicable. The C2 panel estimate line and the §5.5 90-day-cap removal are
  not delivered and remain parent-level gaps (SCHED-R1-03).
- Timezone changes after purchase are deliberately not re-anchored; this is
  documented and not tested as a live re-anchor action.

**Verdict: NEEDS_FIXES** — fix SCHED-R1-01 (and preferably SCHED-R1-02 ordering)
before release preparation; re-review the exact correction and the affected
skip/misfire tests.
