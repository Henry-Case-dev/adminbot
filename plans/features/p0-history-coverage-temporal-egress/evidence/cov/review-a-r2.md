# HC-COV slice A - targeted re-review r2 (F1-F5)

```json
{
  "schema": "p0-hc-cov-review-v2",
  "task": "p0-history-coverage-temporal-egress-01",
  "slice": "HC-COV",
  "candidate": "5eed27762456e34e5748d1fd3e3ba6b01c386f75",
  "branch": "p0/hc-a",
  "base": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "evidence_tip": "7603ff0b34e5573db5c56951a9155ac994ad373e",
  "previous_product": "596f5e38d2de345df96f56509980527886e69ec0",
  "previous_review": "evidence/cov/review-a-r1.md (r1 Needs Fixes)",
  "verdict": "NEEDS_FIXES",
  "closed_findings": ["HC-A-F1", "HC-A-F2", "HC-A-F3", "HC-A-F5"],
  "partial_findings": ["HC-A-F4"],
  "blockers": ["HC-A-R2-F1"],
  "non_blocking": ["HC-A-F6", "HC-A-F7", "HC-A-F8", "HC-A-F10"],
  "covered_ids": ["HC-COV-SCOPE-OPERATIONAL", "HC-COV-SCOPE-RANGE", "HC-COV-SCOPE-STORED", "HC-COV-TRACE", "HC-COV-SOURCE-LAYERS", "HC-COV-NO-LIVE-QA", "HC-COV-CHAIN", "HC-COV-PARTIAL-CAUSE", "HC-COV-TIME-WINDOW", "HC-COV-REUSE-ENGINE", "HC-COV-DIAG-HONEST", "HC-ACC-HISTORY (supporting)"],
  "commands": {
    "new": "python -m pytest tests/test_p0_hc_coverage.py -q => 60 passed",
    "focused": "python -m pytest tests/test_p0_hc_coverage.py tests/test_history_pages.py tests/test_history_segments.py tests/test_p0_history_depth_round1029.py tests/test_vmq_recent_window.py tests/test_asap2_boundary_marker.py -q => 186 passed",
    "mandatory": "24-file mandatory set => 386 passed, 1 warning",
    "red_596": "same 60-test file on product 596f5e38 => 5 failed, 55 passed",
    "mutation_f1": "reintroduce empty_window override => 1 failed (killed); restored",
    "mutation_f2": "drop tail skipped increment => 1 failed (killed); restored"
  },
  "proof_limitations": [
    "No production trace/read-only real archive; runtime proof is synthetic in-memory SQLite through the same service functions.",
    "No live Direct/Telegram/Writer payload; no deploy.",
    "F8 TIME-03 explicit time_window+query FTS remains the documented pre-existing exception."
  ]
}
```

## Scope / candidate

- Product candidate `5eed27762`; evidence tip `7603ff0b3`.
- Diff `596f5e38..7603ff0b3` for product/tests only: `services/direct_chat_service.py`, `services/tool_router.py`, `tests/test_p0_hc_coverage.py`; evidence changes only under `evidence/cov/**`.
- No `database.py`, `canonical_context.py`, `summary_memory.py`, `chat_prompts.py`, `telegram_*`, packer, DDL, flags, bump or B/C files.
- No product/test/map edits were made by the reviewer; temporary mutation/RED worktrees were removed and units closed.

## F1 closed: anchor_missing no longer complete

- `_short_range` now requires `incomplete_n == 0` and `delivered = lines + skipped >= available`; `processed` uses delivered, not `available`.
- Independent test: 20 rows captured, rows deleted after capture, dispatch and `collect_history_segments` -> header `empty_window available=20 incomplete=1 reason=anchor_missing`; coverage `range_complete=0 processed=0 lines=0 skipped=0 reason=anchor_missing`.
- Mutation `review-r2-F1`: ignore `incomplete` and `full=(not has_next)` -> `test_retention_after_capture_is_not_complete_coverage` failed (expected); restored. Result: closed.

## F2 closed: tail-page skipped rows counted

- `_iter_history_sample_entries` adds `max(0, len(rows)-len(lines))` to `stats["skipped"]`; segmented `processed = ok_rows + skipped`.
- Independent test: 120 rows, one empty/media-less row at position 61, slot 4000 -> `available=120 processed=120 lines=119 skipped=1 range_complete=1 reason=""`.
- Mutation `review-r2-F2`: remove skipped increment -> `test_skipped_tail_page_rows_are_counted` failed (`processed=119`); restored. Result: closed.

## F3 closed: current-state gate

- `is_history_period_request` is a pure turn-level gate; `_capture_turn_history_sample` drops the spec when false; tool `_get_recent_history` still uses the grammar directly (explicit tool path not over-narrowed).
- Independent checks: `"как дела сегодня?"` spec `local_day`, gate False; `"он пришёл 10 минут назад"` duration, gate False; `"что было сегодня?"` and `"за сегодня"` gate True; `"что было 10 минут назад"` gate True.
- Tests: current-state returns None; explicit today/10-min history captures range. Result: closed.

## F5 closed: "за 3 дня до этого"

- `_HISTORY_ZA_RE` now has a word boundary after the unit group; "за 3 дня до этого" returns None; "за 3 дня" remains duration/3 days.
- Wrong positive test expectation was replaced; `test_za_days_before_event_is_not_now_anchored_duration` passes. Result: closed.

## F4: core closed, error/retry seam remains open

- Core verified: explicit `time_window` chronology sets `ctx.history_sample` for non-empty, empty and error paths; live turn (`turn_as_of>0`) sets `requested=available`; `collect_history_segments` emits range coverage. Test `test_explicit_time_window_gets_coverage` passes (`requested=available=2`, coverage `range_read=1 range_complete=1 processed=2 lines=2`).
- Empty explicit window probe: header `empty_window range_empty available=0 requested=0`; ctx sample `range_status=empty`; coverage `range_read=1 range_complete=1 reason=range_empty`. Correct.
- Deliberate TIME-03 exception: tool-only calls without `turn_as_of` keep `requested=0/depth`; code comment and `review-fixes.md` document it; focused `test_vmq_recent_window` is green. This preserves the accepted unit contract and is not treated as a breach for live Direct turns.
- **HC-A-R2-F1 (P1, IN_SCOPE blocker): error state is masked by a later empty range page.**
  - Repro: patch `ToolRouter._history_read_page` to raise on the first call; `ctx = ToolContext(..., turn_as_of=1001)`; dispatch explicit `{"time_window":{"last_seconds":200}}` -> error page `window_kind=time_range status=error reason=db_error`; `ctx.history_sample` is an error bound with `range_status="unread"`, `available=0`.
  - Dispatch again with `{}` -> header `window_kind=time_range status=empty_window reason=range_empty available=0`.
  - `collect_history_segments` with both sources -> coverage head: `complete=1 range_read=1 available=0 processed=0 reason=range_empty`; the prior `db_error` is lost.
  - Root cause: `_history_window_error_page` now persists `ctx.history_sample` with `range_status="unread"`, but `_history_range_bound_page` only treats `capture_failed`/`unresolved` as errors; `"unread"` falls into `available < 1` -> `empty_window/range_empty`. `collect_history_segments` also keys on the last header, so an error source followed by an empty source is masked.
  - Expected: a persisted error bound must remain `status=error`/`reason=db_error` with `range_complete=0`; a retry with a new valid window must not be overridden by the error bound; coverage must not say `range_complete=1` after an error.
  - Fix direction: treat `range_status="unread"/"error"` as error in `_history_range_bound_page`; preserve error reason in `_ensure_history_range_coverage`; add a regression test for explicit-window error followed by a second call/coverage.

## Non-blocking (unchanged)

- **F6 (BACKLOG_ONLY)**: `_history_probe_row` returning None when `.db` is unavailable is still interpreted as `range_empty`, not `capture_failed/db_error`; not proven production-reachable.
- **F7 (BACKLOG_ONLY / ACCEPT)**: one-word "час назад"/"минуту назад" remain unresolved; fail-closed, but HC-ACC-TIME must cover them later.
- **F8 (observation)**: explicit `time_window` + `query` still uses TIME-03 FTS-in-window; range header fields are additive and no cursor is issued. Documented exception; keep in ACCEPT.
- **F10 (BACKLOG_ONLY, test-only)**: dead duck-typed fallback caps at 10,000 rows; production SQL path uses exact COUNT.
- F9 is closed: implementation.md, tests.json and raw new.txt all agree on 60 passed.

## B / C2 / ACCEPT remaining

- **B (HC-TIME)**: canonical/retrieval/episode/graph time metadata matrix, `_fmt_ts`, `_format_timestamp`/reply-edit, one `turn_as_of`, DST/midnight, payload proof.
- **C1/C2**: `telegram_markup.py` + `_send_direct_answer` call-site; no global parse_mode/send-default or `/summary` changes; per-chunk fallback without duplicates.
- **ACCEPT**: paired baseline/candidate on a read-only real archive; History 10h/24h/arbitrary/400/2000/cross-page/long-topic; Time "час назад"/"минуту назад", midnight, DST, duplicate timestamps, edits/forwards; Channels storage->Writer; Telegram; free speech; final production SHA.
- **A follow-up**: fix HC-A-R2-F1 (error retention/coverage) and add the error/retry regression. F1/F2/F3/F5 need no further work; F4 core and the TIME-03 unit exception are accepted.

## Verdict

- `NEEDS_FIXES` because F4's explicit-window error/retry seam still permits an error to be reported as a complete empty range. The rest of the targeted F1-F5 fixes are closed and the test/mutation evidence is sound.
- No production trace, live Direct turn or real archive was available; this limitation is unchanged and is not the sole reason for the verdict.
