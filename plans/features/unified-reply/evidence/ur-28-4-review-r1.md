# UR-28.4 review r1 — manual `/summary` chat zone + local next run

- Verdict: **NEEDS_FIXES** (1 blocking IN_SCOPE finding)
- Candidate worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\unified-reply-ur-28-4-8f90ccbbf7c0-5f1f9542`
- Branch `feat/ur-28-4-2026-11-25`, HEAD `5aa66b9bb`, code candidate `b423fbccf`, base/rollback `5621bda8d` (2.58.244)
- Reviewer session `ses_deef46103ffegXC0u2nXiIPzR9` (read-only; no product/test/ledger edits kept)
- Row `UR-28.4` in `plans/features/unified-reply/requirements-map.json` (still `PENDING`), slice `UR-C-SCHED`

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "5aa66b9bb5f471c05754daa4724500451987c902",
  "code_candidate": "b423fbccf",
  "base": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
  "row": "UR-28.4",
  "row_verdict": "NEEDS_FIXES",
  "blocking_findings": [
    "B-1"
  ],
  "nonblocking_findings": [
    "N-1",
    "N-2"
  ],
  "backlog_findings": [
    "BL-1"
  ],
  "tests_run": [
    "tests/test_ur_per_chat_schedule.py",
    "tests/test_ur_c_sched.py",
    "tests/test_ur_c_clock.py",
    "tests/test_summary_scheduler.py",
    "tests/test_summary_generator.py",
    "tests/test_ur_ui_effective_config.py",
    "tests/test_goodmorning.py"
  ],
  "tests_passed": {
    "tests/test_ur_per_chat_schedule.py": "5 passed",
    "test_ur_c_sched+test_ur_c_clock+test_summary_scheduler+test_ur_ui_effective_config": "91 passed",
    "test_goodmorning+test_summary_scheduler+test_ur_c_sched": "81 passed",
    "tests/test_summary_generator.py": "63 passed, 2 failed (identical on base)"
  },
  "base_red": {
    "file": "tests/test_ur_per_chat_schedule.py copied onto 5621bda8d",
    "result": "3 failed, 2 passed",
    "failed": [
      "test_time_payload_summary_next_run_in_chat_local_time",
      "test_time_payload_global_scope_has_no_fake_chat_schedule",
      "test_get_config_time_endpoint_carries_summary_schedule"
    ],
    "reason": "TypeError: _build_time_state() got an unexpected keyword argument 'now_utc'; endpoint lacks summary_schedule",
    "summary_generator_base": "2 failed, 63 passed (same two TestEpic60RunningSummary tests as candidate -> pre-existing)"
  },
  "mutations": {
    "attempted": 5,
    "killed": 4,
    "survived": 1,
    "details": [
      {
        "id": "M1",
        "change": "routes.py: summary_schedule.timezone = 'UTC' instead of snap.timezone",
        "result": "killed",
        "evidence": "2 failed (test_time_payload_summary_next_run_in_chat_local_time, test_get_config_time_endpoint_carries_summary_schedule)"
      },
      {
        "id": "M2",
        "change": "app.js: drop loadSummarySchedule() from _ensureHistoryForWorkspace (chat switch)",
        "result": "killed",
        "evidence": "Playwright probe exit 1, timeout waiting for chat B value; header stayed at chat A (26.11.2026 06:00 Europe/Moscow) -> stale"
      },
      {
        "id": "M3",
        "change": "index.html: remove 'ручной /summary его не сдвигает' span",
        "result": "killed",
        "evidence": "UI probe failed 2 assertions (1440x900, 390x844) 'manual /summary note rendered'"
      },
      {
        "id": "M5",
        "change": "services/summary_generator.py: chat_clock.snapshot(None) on manual path",
        "result": "killed",
        "evidence": "1 failed: payload carried Europe/Berlin instead of Asia/Almaty"
      },
      {
        "id": "M4",
        "change": "routes.py: schedule['enabled'] = True (ignore per-chat resolver)",
        "result": "survived",
        "evidence": "31 passed; no assertion covers a chat with summaries disabled -> N-1"
      }
    ],
    "restored": true,
    "restore_proof": "git status --porcelain empty, HEAD 5aa66b9bb after every mutation"
  },
  "independent_probes": [
    "UI state matrix on real web/index.html+web/app.js with stubbed API: ready / off / error / no_chat at 1440x900 and 390x844 (Playwright)",
    "Real scope-selector chat switch A->B: next run recomputed, one /api/config/time per chat, no stale A value",
    "Out-of-order race: slow chat A (2.5 s) answered after switching to B -> final state B only, no foreign value",
    "DM scope (chat_id=12345): server payload and rendered UI show a phantom next run (B-1)",
    "DST gap (Asia/Beirut 2026-03-29 00:00 nonexistent) -> gap-shifted 01:00 local, label equals UTC instant",
    "DST fold (Europe/Berlin 2026-10-25) -> 06:00 local consistent with UTC instant",
    "Browser Use human-like render check: desktop 1426x806 and emulated 390x844, DM and group scope"
  ],
  "ddl_new_objects": [],
  "new_flags": [],
  "new_stores": [],
  "new_endpoints": [],
  "write_scope_violations": [],
  "ui_checked_viewports": [
    "1440x900",
    "390x844",
    "1426x806 (Browser Use)",
    "390x844 emulated (Browser Use)"
  ],
  "reviewer_session": "ses_deef46103ffegXC0u2nXiIPzR9"
}
```

## 1. Actual diff / callers inspected

`git diff 5621bda8d b423fbccf --name-status`:

```
A plans/features/unified-reply/evidence/ur-28-4-2026-11-25.md
A plans/features/unified-reply/evidence/ur-28-4/ur284-report.json
A plans/features/unified-reply/evidence/ur-28-4/ur284-summary-desktop-1440.png
A plans/features/unified-reply/evidence/ur-28-4/ur284-summary-mobile-390.png
A tests/test_ur_per_chat_schedule.py
M web/api/routes.py
M web/app.js
M web/index.html
```

`b423fbccf..5aa66b9bb` touches only the evidence markdown. Additive-only confirmed:

- `web/api/routes.py`: `_summary_schedule_state()` + one new key `summary_schedule` in the existing
  read-only `GET /api/config/time` payload; `_build_time_state(..., now_utc=None)` keyword injection.
  No new route, table, flag, setting or migration; `grep` over the added lines found no
  `@router.`, `CREATE TABLE`, `os.environ[`, `Intl.DateTimeFormat`, `toLocaleString`.
- Timezone comes from the existing ChatClock snapshot (`chat_clock.snapshot(chat_id, at_utc=...)`,
  canonical chain `limits.chat_timezone` -> `limits.summary_timezone` -> `GOODMORNING_TZ` -> factory).
  `next_due_utc` (pre-existing, `git log -S "def next_due_utc"` -> `1ca13926d`, UR-C-SCHED v42)
  re-resolves through `slot_claims.resolve_chat_zone` -> `chat_clock.resolve_chat_timezone`;
  the same chain, not a second resolver. No browser-side zone conversion.
- `services/*` untouched; slot scale, DST gap/fold (`slot_instant_for`), claim and scheduler
  semantics unchanged.
- `web/app.js`: `loadSummarySchedule()` + two call sites, verified reachable:
  `applyRoute` -> `_ensureModuleData` (deep-link / module open, pre-admin branch) and
  `setActiveChat` -> `_ensureHistoryForWorkspace` (chat switch). Response applied only when
  `_chatBound(epoch, chatId)` and `_payloadChatMatches(data, chatId)` hold.
- `web/index.html`: header block for `mod_summary` with honest `loading|ready|off|no_chat|error`.
- `param_catalog` check: `{k for k in keys if 'summary' in k and 'time' in k} == {'limits.summary_timezone'}`
  (existing legacy layer of the same chain; no second summary timezone setting).

Command results (worktree, `PYTHONPATH=<worktree>`, `-p no:cacheprovider`):

| run | result |
|---|---|
| `pytest tests/test_ur_per_chat_schedule.py -q` | 5 passed |
| `pytest tests/test_ur_c_sched.py tests/test_ur_c_clock.py tests/test_summary_scheduler.py tests/test_ur_ui_effective_config.py -q` | 91 passed |
| `pytest tests/test_goodmorning.py tests/test_summary_scheduler.py tests/test_ur_c_sched.py -q` | 81 passed |
| `pytest tests/test_summary_generator.py -q` | 63 passed, 2 failed |
| `node --check web/app.js` | OK (exit 0) |

The six already-VERIFIED UR-C-SCHED rows do not regress (slots/claim/DST/no-burst/Goodmorning suites green).

## 2. Base RED reproduced honestly

Temporary detached worktree at `5621bda8d` (created with `git worktree add --detach`, removed afterwards),
the new test file copied in unchanged:

```
3 failed, 2 passed
FAILED test_time_payload_summary_next_run_in_chat_local_time      (TypeError: unexpected keyword 'now_utc')
FAILED test_time_payload_global_scope_has_no_fake_chat_schedule   (TypeError: unexpected keyword 'now_utc')
FAILED test_get_config_time_endpoint_carries_summary_schedule     (no summary_schedule in payload)
```

`tests/test_summary_generator.py` on that same base: 2 failed, 63 passed — the same
`TestEpic60RunningSummary::test_below_ratio_no_trigger` and
`::test_expired_summary_stays_then_retriggers_on_new_messages` as on the candidate, so those are
pre-existing and not caused by the change. (Builder wrote "88 passed" for this file; the actual
count is 65 tests total on both revisions. The substantive claim holds, the number is wrong — N-2.)

## 3. Assertion discrimination (read + mutation-tested)

Assertions are concrete and discriminating, not tautological: exact UTC instant (`2026-07-15T15:00:00+00:00`),
exact local label (`15.07.2026 18:00`), exact key set of the schedule dict, absence of a second
tz key, `phase="answer"` + `Asia/Almaty` + `+05:00` with `Europe/Berlin` asserted absent, and negative
key-set inspection. Mutations kill 4 of 5 attempted:

| id | mutation | result |
|---|---|---|
| M1 | `summary_schedule.timezone = "UTC"` instead of the chat zone | killed (2 failed) |
| M2 | remove the chat-switch reload call | killed (UI probe: header stays on chat A) |
| M3 | remove the "manual /summary does not move it" note | killed (UI probe, both viewports) |
| M5 | manual `/summary` snapshot with `chat_id=None` (global zone) | killed (payload showed Europe/Berlin) |
| M4 | `schedule["enabled"] = True`, ignoring the per-chat resolver | **survived** (31 passed) -> N-1 |

Every mutation was reverted with `git checkout -- <file>`; after each one
`git status --porcelain` was empty and HEAD stayed `5aa66b9bb`.

## 4. My own counterexamples

**a. Chat zone + DST (real `_build_time_state`)**

- `Asia/Beirut`, now `2026-03-28T21:30Z` (00:00 local slot does not exist, spring gap):
  `next_run_utc=2026-03-28T22:00:00+00:00`, `next_run_local=29.03.2026 01:00`, recomputed local
  from the UTC instant = the same string -> gap handled by the shared slot rule, no crash, honest label.
- `Europe/Berlin`, now `2026-10-24T23:00Z` (fold): `06:00` local consistent with the UTC instant.
- Group chat in `Asia/Almaty` with global `Europe/Berlin`: payload and manual `/summary` prompt carry
  the chat zone (covered by the test, confirmed by M5 kill).

**b. Global scope / no chat / disabled**

Real `web/index.html` + `web/app.js`, stubbed API, Playwright 1440x900 and 390x844:
`no_chat` text ("выберите чат — следующий запуск считается в его поясе"), `off` text for a disabled
chat, `error` for an unavailable payload — each without an invented time, `scrollWidth == innerWidth`,
0 console/page errors, exactly one `/api/config/time` per chat switch.

**c. Stale value on chat switch / out-of-order**

- Normal A->B switch recomputes from the payload (request for B observed, A's value gone).
- Race probe: chat A delayed 2.5 s, switched to B immediately; A's late answer is dropped
  (`_chatBound` epoch guard), final state is B (`Asia/Almaty`), no page errors.
- M2 proves the switch wiring is the only thing keeping this fresh — it is load-bearing, not decorative.

**d. UI via Browser Use (independent lens)**

Real page served with the production static handler; only `/api/*` and `telegram-web-app.js`
are stubbed. Desktop 1426x806 and emulated 390x844: readable one/two-line block, correct hierarchy,
no page overflow, badge + date + zone + note all present. Same lens reproduced B-1 (below).

## 5. Findings

### B-1 — BLOCKING (IN_SCOPE): DM scope advertises a next run that never happens

- **Where**: `web/api/routes.py::_summary_schedule_state` (no DM branch) + `web/index.html`
  header block (`v-if="workspaceModule.id === 'mod_summary'"` without `isDmCtx()`).
- **Expected**: for a DM (`chat_id > 0`) there is no periodic summary — F-14 is accepted and
  implemented (`services/summary_scheduler.py::_tick`: `if chat_id > 0: ... continue`), so the UI
  must not show a scheduled run (it must hide the line or say "в ЛС периодических сводок нет —
  только ручной /summary").
- **Actual**: `_build_time_state(12345, ...)` returns `available=true, enabled=true (source=global),
  next_run_utc=2026-11-25T09:00:00+00:00, next_run_local="25.11.2026 12:00"`, and with a DM selected
  the real UI renders `Плановый запуск 25.11.2026 12:00 · Europe/Moscow · локальное время чата;
  ручной /summary его не сдвигает` (`isDmCtx() === true`, `activeChatId === 12345`). Reproduced with
  Playwright and again visually through Browser Use.
- **Why it blocks**: it is a contradictory, user-visible value produced by this change — the new
  surface promises a run the accepted scheduler never executes. DMs are the owner's primary scope
  in this pet project. The Builder evidence (`ur-28-4-2026-11-25.md`, "Остаточное") states the
  opposite ("блок показывает расписание только для группового чата, где планировщик реально
  работает"), so accepting would also accept a false acceptance statement.
- **Exact fix** (both halves):
  1. `routes.py::_summary_schedule_state`: if `chat_id` is not `None` and `int(chat_id) > 0`,
     return the dict with `next_run_utc=None`, `next_run_local=None`, `enabled=None`,
     `enabled_source="dm_no_periodic"` (keep `timezone`/`slots`), so no consumer can reuse a
     phantom value.
  2. `index.html`: either hide the block for `isDmCtx()` (`&& !isDmCtx()`) or add the explicit
     honest branch; extend `tests/test_ur_per_chat_schedule.py` with
     `test_time_payload_dm_has_no_periodic_next_run` (chat_id `12345` -> `next_run_local is None`)
     and correct the evidence sentence.
- **Disposition**: return to Builder, focused fix + re-review of the DM seam only.

### N-1 — nonblocking: `enabled` derivation is not discriminated by any test

Mutation M4 (`schedule["enabled"] = True`, ignoring `summary_effective_enabled`) survives all 31
tests of the focused set. The rendered `off` state is covered only with a stubbed payload. Suggested
assertion: chat override `flags.summary_enabled=false` -> `schedule["enabled"] is False` and
`enabled_source` non-empty. Code itself is correct today; this is coverage, not a defect.

### N-2 — nonblocking/procedural: evidence test count is wrong

Evidence states `88 passed, 2 failed` for `tests/test_summary_generator.py`; actual is 65 tests,
`63 passed, 2 failed`, identical on base and candidate. Conclusion unaffected; the number should be
corrected when the evidence is touched for B-1.

### BL-1 — backlog: next-run label does not age while the page stays open

`next_run_local` is a server snapshot taken on module open / chat switch; there is no refresh when
the slot passes, so an open tab can keep showing a past time as "next". No timer was introduced by
design (documented in the evidence). Suggest a cheap re-fetch on tab visibility or a client-side
`slot passed -> reload` note; low priority, not part of this row's acceptance.

## 6. Not findings (checked, acceptable)

- Hidden gotcha avoided: `/api/config/time` already returns `chat_id`, so `_payloadChatMatches`
  does not reject the payload — verified in the real render, not assumed.
- `next_due_utc` performs no claim and no DB write; the payload cannot consume a slot or cause a burst
  of overdue summaries.
- Additive key on a read-only endpoint keeps the existing authorization path; no new data exposure.
- Headings/labels/units are honest; the state is not colour-only (text states), the manual
  `/summary` note is explicit.
- Formally `web/**` sits outside the literal `write_scope` list of UR-C-SCHED, but the row is a UI
  row and `web/api/routes.py` + `web/app.js` + `web/index.html` are the minimal surface it needs —
  recorded, not a violation.

## 7. Residuals (not blockers)

Not deployed, not merged; production behaviour unproven; DM has no periodic summary (F-14) — the
latter is now also the reason for B-1 in the UI.
