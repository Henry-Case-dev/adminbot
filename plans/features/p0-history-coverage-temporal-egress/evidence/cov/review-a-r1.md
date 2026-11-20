# HC-COV slice A - independent review r1

```json
{
  "schema": "p0-hc-cov-review-v1",
  "task": "p0-history-coverage-temporal-egress-01",
  "slice": "HC-COV",
  "candidate": "596f5e38d2de345df96f56509980527886e69ec0",
  "branch": "p0/hc-a",
  "base": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "evidence_tip": "88c17f61c6c88ee277bba494459de5174d513949",
  "worktree": "C:/Users/main/.config/opencode/WorkspaceData/worktrees/c742e4de9e92c489/p0-history-coverage-temporal-e-cbf9b3fab6a8-6a3294ea",
  "verdict": "NEEDS_FIXES",
  "covered_ids": ["HC-COV-SCOPE-OPERATIONAL", "HC-COV-SCOPE-RANGE", "HC-COV-SCOPE-STORED", "HC-COV-TRACE", "HC-COV-SOURCE-LAYERS", "HC-COV-NO-LIVE-QA", "HC-COV-CHAIN", "HC-COV-PARTIAL-CAUSE", "HC-COV-TIME-WINDOW", "HC-COV-REUSE-ENGINE", "HC-COV-DIAG-HONEST", "HC-ACC-HISTORY (supporting)"],
  "coverage_result": {
    "HC-COV-SCOPE-RANGE": "partial - ledger exists but false-complete and tail-skipped findings",
    "HC-COV-SCOPE-STORED": "partial - available exact for text range; skipped tail undercounted; unavailable-DB fallback not honest",
    "HC-COV-DIAG-HONEST": "blocked - anchor_missing can be reported complete; skipped tail undercounted",
    "HC-COV-TIME-WINDOW": "partial - text ranges/DST/local midnight pass; explicit time_window has no coverage ledger; single-word durations unresolved",
    "HC-COV-REUSE-ENGINE": "pass - no second engine/index/LLM supervisor; existing cursor/sample/segments reused",
    "HC-COV-TRACE": "partial - root-cause map is real, but production release/chat/trace facts are explicitly unavailable",
    "HC-COV-NO-LIVE-QA": "pass - synthetic SQLite only; no live chat/prod writes",
    "HC-ACC-HISTORY": "partial - 10h/24h/95-row pages/duplicate timestamps exercised; 400/2000/long-topic battery remains for ACCEPT"
  },
  "commands": [
    {"cmd": "python -m pytest tests/test_p0_hc_coverage.py -q", "result": "54 passed"},
    {"cmd": "python -m pytest tests/test_p0_hc_coverage.py tests/test_history_pages.py tests/test_history_segments.py tests/test_p0_history_depth_round1029.py tests/test_vmq_recent_window.py tests/test_asap2_boundary_marker.py -q", "result": "180 passed"},
    {"cmd": "python -m pytest <24-file mandatory set from evidence/cov/tests.json> -q", "result": "386 passed"},
    {"cmd": "git diff --name-status 1b7d43333..88c17f61c", "result": "only allowed product/test files + evidence/cov/**"},
    {"cmd": "git diff --name-status 596f5e38d..88c17f61c", "result": "evidence/cov only"}
  ],
  "mutations": [
    {"id": "review-m1-range-to-fts", "mutation": "range branch in _get_recent_history returns _recent_history_by_query instead of _history_range_bound_page", "test": "tests/test_p0_hc_coverage.py::TestCaptureAndRoute::test_range_bound_wins_over_query_fts_forbidden", "result": "1 failed (killed); restored"},
    {"id": "review-m2-wrong-midnight", "mutation": "local day start at 01:00 instead of local midnight", "test": "tests/test_p0_hc_coverage.py::TestResolveWindow::test_local_day_uses_chat_midnight_not_server_zone", "result": "1 failed (killed); restored"}
  ],
  "blockers": ["HC-A-F1", "HC-A-F2", "HC-A-F3", "HC-A-F4", "HC-A-F5"],
  "non_blocking": ["HC-A-F6", "HC-A-F7", "HC-A-F8", "HC-A-F9", "HC-A-F10"],
  "proof_limitations": [
    "No production trace or read-only copy of the real archive; all runtime evidence is a synthetic in-memory SQLite DatabaseService through the same service functions.",
    "No live Telegram/Direct turn, no Writer/LLM payload capture, no production deploy.",
    "test_speech_p0_a2_memory::TestSelfEchoNotFactual::test_style_anchors_not_broken fails identically at base 1b7d43333 (AnchorsDB lacks get_protected_facts); pre-existing, not caused by A."
  ]
}
```

## Scope / diff check

- Product/test diff from `1b7d43333` to `596f5e38d`: `services/tool_router.py`, `services/direct_chat_service.py`, `services/direct_l1.py`, `services/prompt_style_blocks.py`, `services/tool_schemas.py`, `tests/test_history_pages.py`, `tests/test_p0_hc_coverage.py`, plus `evidence/cov/**`.
- `596f5e38d..88c17f61c` changes only `evidence/cov/**`; the worktree is clean at the evidence tip.
- No `database.py`, `canonical_context.py`, `summary_memory.py`, `chat_prompts.py`, `telegram_*`, packer, DDL, flags or version bump. No new index/store/LLM supervisor.
- `services/direct_execution.py` was not touched; the existing `chat_history` seam was sufficient.

## Independent checks and observed results

### Baseline / test evidence

- New file: `54 passed in 6.43s` (the implementation.md prose says 53; `tests.json` and raw `tests/new.txt` say 54 - doc typo, non-blocking).
- Focused set: `180 passed` (raw output had `WARNING: closed 29 leaked aiosqlite connection(s)`; no test failure).
- Mandatory 24-file set: `386 passed, 1 warning`.
- Base RED artifact is an import error for `_force_history_range_plan`; it proves the new contract symbols are absent at base, not behavioral RED.
- `tests/test_speech_p0_a2_memory.py::TestSelfEchoNotFactual::test_style_anchors_not_broken` fails at candidate and identically at base 1b7d43333 (`AttributeError: AnchorsDB object has no attribute get_protected_facts`); pre-existing UR-14 path, non-blocking for A.

### Positive contract checks

- `extract_history_window` handles the incident phrase "последние 10 часов", 24h, 30 minutes, 3 days, weeks, "полчаса", "сутки", local days with HH:MM, date ranges, month ranges; bare "10 часов" returns None; period-like unparsed returns `unresolved`.
- `resolve_history_window_at`: duration absolute seconds from `as_of`; local day start/end in IANA chat zone; "вчера" full local day; spring-forward nonexistent time shifts forward; fall-back uses `fold=0`; end of day inclusive; `clamped` on current day.
- `capture_history_range`: real anchor/oldest, exact COUNT, empty range `available=0/range_status=empty/reason=range_empty`, no cursor; duplicate timestamps (80 rows at one ts) paginated 80 seen/80 unique; `from > to` returns honest empty bound.
- `_get_recent_history`: active `ctx.history_sample` range wins over query/FTS; empty range returns `empty_window/range_empty`; range page uses existing v3 cursor; continuation copies range metadata from `ctx.history_sample` by `sample_id`; 95-row page chain covered every row once.
- Coverage: range short path emits `@@HISTORY_COVERAGE` and keeps the page; range fields `window_kind/from/to/as_of/clamped/requested/available/processed/remaining/lines/skipped`; `complete` is alias of `range_complete`; count header path unchanged by existing focused tests.
- Cause separation: `_history_partial` and `HISTORY_PARTIAL_LINE` are unchanged/operational; `HISTORY_PARTIAL_INLINE` is absent from `<Global_Context>` on a sampled turn; L1 "ОХВАТ ПЕРИОДА" note is additive; Writer instruction updated in one sentence in `prompt_style_blocks.py`; `chat_prompts.py` untouched.
- Capability force: `chat_history` added on reply/empty action only, not react/silent/clarify, not when already present; `_force_history_range_plan` test covers this.
- Cursor: existing v3 (15 fields) unchanged; no v4; range sample_id is `hs_` + 12 hex; count sample_id unchanged.

## Blocking findings

### HC-A-F1 (P0, IN_SCOPE) - empty delivered page with available > 0 is reported as complete coverage

- Source: `services/direct_chat_service.py::collect_history_segments` `_short_range` (`status == empty_window` treated as `is_empty`, `range_complete = complete and (is_empty or not has_next)`), combined with `tool_router._history_range_bound_page` (`available > 0`, `fetched == 0` -> `empty_window`, `incomplete=1`, `reason=anchor_missing`).
- Repro: 20 range rows, capture range, delete rows after capture, dispatch `get_recent_history`, run `collect_history_segments`. Page header observed: `status=empty_window available=20 incomplete=1 reason=anchor_missing`; coverage observed: `complete=1 range_complete=1 processed=20 remaining=0 lines=0 reason=anchor_missing`.
- Expected: `range_complete=0`, `processed=0` (or actual read rows), `reason=anchor_missing`/retention; never a complete claim when the page delivered zero rows. This contradicts the page's own `incomplete=1` and `HC-COV-DIAG-HONEST`.
- Contract refs: `HC-COV-SCOPE-RANGE`, `HC-COV-DIAG-HONEST`; A section 2.5; user edge "unread capture / no silent truncation".

### HC-A-F2 (P0, IN_SCOPE) - skipped rows in the tail pages are not counted

- Source: `DirectChatService._iter_history_sample_entries` updates `stats["fetched"]` and `stats["lines"]` for tail pages, but never `stats["skipped"]`; `collect_history_segments` uses only `page_stats["skipped"]` from delivered page headers for `processed`/`range_complete`.
- Repro: 120 range rows, one empty-text/media-less row at position 61 (page 2), `slot_chars=4000`, segmented path. Observed: `available=120`, `range_complete=0`, `processed=119`, `lines=119`, `skipped=0`, `reason=tail_missing`.
- Expected: `skipped=1`, `processed=120`, `range_complete=1` (the row was read but has no presentable line). A skipped row in a delivered first page is counted (short-path test), but the same row in a tail page is lost; this contradicts `HC-COV-SCOPE-RANGE`/`HC-COV-SCOPE-STORED` and the "skipped accounting" edge case.
- Contract refs: `HC-COV-SCOPE-RANGE`, `HC-COV-SCOPE-STORED`; A section 2.5; user edge "skipped accounting".

### HC-A-F3 (P0, IN_SCOPE) - current-state "сегодня" turns into a forced history range

- Source: `extract_history_window("как дела сегодня?")` returns `local_day`; `_capture_turn_history_sample` creates a range with no history-question gate; `_l1_tool_phase` then forces `chat_history` on a reply plan.
- Repro: DB with one row today; `_capture_turn_history_sample(CHAT_ID, "как дела сегодня?", now)` observed `window_kind=time_range`, `available=1`, `range_status=ok`. This is an ordinary current-state question, not a request about a history period.
- Expected: no range/force for current-state small talk; per A section 6 risk table the parser/planner must require a period plus history marker, and "сейчас/что делать" must not force range. The implementation only checks for a temporal marker ("сегодня"), not for a historical purpose.
- Contract refs: A section 6 risk "current-state vs historical"; `HC-COV-TIME-WINDOW`; owner section 3 ("Вопросы без временной границы...").
- Fix direction: gate turn capture/force on a history-intent marker, or keep the range as information but do not force `chat_history` for current-state; add a regression test.

### HC-A-F4 (P0, IN_SCOPE) - explicit time_window chronology produces no coverage ledger and requested=0

- Source: `_history_chronology_in_window` updates the bound to `window_kind=time_range` but does not assign it to `ctx.history_sample`; `collect_history_segments` therefore returns `None` for a model-supplied explicit window. The header observed `window_kind=time_range`, `requested=0`, `available=2`, `processed=2`; `ctx.history_sample=None`; `collect_history_segments=None`.
- Expected: a range (explicit since/until/last_seconds) must get the existing `@@HISTORY_COVERAGE` ledger (`range_read/range_complete/lines/skipped`) and the Writer instruction; for a range `requested` must be `available` (A section 2.3), not 0. The user edge "explicit since/until" is not covered.
- Contract refs: `HC-COV-SCOPE-RANGE`, `HC-COV-TIME-WINDOW`; A section 2.1 step 6, section 2.3, section 2.5.

### HC-A-F5 (P0, IN_SCOPE) - "за 3 дня до этого" is resolved as the last 3 days

- Source: `_HISTORY_ZA_RE` negative lookahead `(?!\s+до\b)` is defeated by `\w*` backtracking; `extract_history_window("за 3 дня до этого")` returns `duration/3 days` (raw `"за 3 дн"`). `resolve_history_window_at` resolves `[now-3d, now]`, although the phrase means "3 days before that event", not "last 3 days".
- The new test `TestExtractWindow.test_duration_with_marker` explicitly asserts this wrong behavior, so the test suite currently protects the defect.
- Expected: `unresolved` (or None), not a now-anchored duration; the closed grammar in A section 2.2 lists `N ... назад` / "за последние N", not "за N до <event>". Fix the regex and the test.
- Contract refs: `HC-COV-TIME-WINDOW`; A section 2.2 closed grammar.

## Non-blocking findings / observations

- **HC-A-F6 (BACKLOG_ONLY; not proven production-reachable)** - `capture_history_range` treats `_history_probe_row(...) is None` (db exists but `.db` is None / connection unavailable) as `range_status=empty/reason=range_empty`, not `capture_failed/db_error`; the duck-typed fallback below is unreachable for such fakes because `_history_probe_row` returns None. Repro: fake DB with `get_recent_messages` and `db=None` -> `available=0, range_status=empty`. Realistic only before/after DB lifecycle; still a false "no stored rows" claim. The code comment says caller must have a fallback; it does not here.
- **HC-A-F7 (BACKLOG_ONLY / ACCEPT)** - natural one-word durations "час назад" and "минуту назад" are `unresolved`/`window_unresolved`, not a resolved duration. Fail-closed (no FTS/default) and no false data, but `HC-ACC-TIME` explicitly requires these in the later battery; A should either extend the grammar or explicitly park this for B/ACCEPT.
- **HC-A-F8 (non-blocking observation)** - model-supplied `time_window` + `query` still calls FTS in-window (existing TIME-03 behavior, `fts_called=1`), and the resulting page now carries `window_kind=time_range`/range header fields with `available=matched` and no cursor. This is the documented preserved TIME-03 exception, not a new FTS substitution for the active turn range; keep the distinction in ACCEPT.
- **HC-A-F9 (non-blocking)** - `implementation.md` says "53 passed" while `tests/new.txt`/`tests.json` show 54; evidence typo only.
- **HC-A-F10 (BACKLOG_ONLY, test-only)** - the `capture_history_range` duck-typed fallback caps at `get_recent_messages(chat_id, 10000)` and derives `available` from that list; it is currently dead for fakes without `.db` and would be a silent cap if reached. Production SQL path uses exact COUNT; do not rely on the fallback.
- **Minor observations** - `_history_range_bound_page` maps a marker with `range_status=unresolved`/`reason=window_invalid` to tool reason `window_unresolved` (coverage can retain `window_invalid`); empty `from > to` header keeps inverted `window_from/window_to`; `collect_history_segments` returns `None` on any non-header history source, so an error-source turn falls back to the `_ensure_history_range_coverage` `not_checked`/`tool_unavailable` path rather than naming the exact timeout. None of these are release blockers for A.

## What B / C2 / ACCEPT still need

- **B (HC-TIME)**: canonical/time matrix across `canonical_context`, `mca_retrieval_context`, episodes/graph facts, `summary_memory`, DB SELECT lists; `_fmt_ts`; `_format_timestamp`/`_history_lines` reply/edit path; one `turn_as_of`; DST/midnight; payload proof with real anonymized L2 examples. B must not rely on A's `requested/processed` if A's ledger is corrected.
- **C1/C2 (HC-EGRESS)**: C1 `services/telegram_markup.py` and C2 `_send_direct_answer` call-site; no `/summary`/global parse_mode/send defaults; per-chunk fallback without duplicates; Telegram fake-Bot tests.
- **ACCEPT (HC-ACC)**: paired baseline/candidate on a read-only/isolated real archive with fixed as-of/provider/model; History 10h/24h/arbitrary/400/2000/cross-page/long-topic; Time "час назад"/"минуту назад", local midnight, DST, duplicate timestamps, edits/forwards; Channels storage->Writer loss; Telegram; free-speech; mandatory regression; final production SHA. A's synthetic evidence does not replace this.
- **A follow-up**: fix F1-F5 with focused tests (empty-page/retention, skipped tail, current-state gate, explicit-window coverage, "за N до"), then re-review the exact changed seams; the rest of the A contract (incident trace limitation, F6/F7/F10) remains visible but non-blocking for this slice.

## Reviewer notes

- No product/test/plan edits were made by the reviewer. Temporary base and mutation worktrees were created under the installed `WorkspaceData/worktrees` layout, used only for the two independent mutations and the base `test_speech` check, then restored and removed cleanly; temporary probe scripts are reviewer-owned and removed after use.
- Static review confirmed parameterized range SQL, IANA-zone resolution through the existing chat clock, no DDL/flags/bump, no second history/summary engine and no new Telegram/prompt-canon changes.
- The candidate is not approved for release preparation while F1-F5 stand; the verdict is NEEDS_FIXES, not because of the synthetic-fixture limitation alone.
