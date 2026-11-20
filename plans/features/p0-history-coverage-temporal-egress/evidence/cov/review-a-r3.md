# HC-COV slice A - targeted re-review r3 (HC-A-R2-F1)

```json
{
  "schema": "p0-hc-cov-review-v3",
  "task": "p0-history-coverage-temporal-egress-01",
  "slice": "HC-COV",
  "candidate": "a58104f691ff3a7d2c2a543d6bb5646dfc5b3fd4",
  "branch": "p0/hc-a",
  "base": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "evidence_tip": "658661710add58b88dfcb7a18a43bd7ad15d5f89",
  "previous_product": "5eed27762456e34e5748d1fd3e3ba6b01c386f75",
  "previous_review": "evidence/cov/review-a-r2.md",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "closed": ["HC-A-R2-F1"],
  "retained": ["HC-A-F1", "HC-A-F2", "HC-A-F3", "HC-A-F4 core + TIME-03 exception", "HC-A-F5"],
  "commands": {
    "new": "python -m pytest tests/test_p0_hc_coverage.py -q => 62 passed",
    "focused": "python -m pytest tests/test_p0_hc_coverage.py tests/test_history_pages.py tests/test_history_segments.py tests/test_p0_history_depth_round1029.py tests/test_vmq_recent_window.py tests/test_asap2_boundary_marker.py -q => 188 passed",
    "mandatory": "24-file mandatory set => 386 passed, 1 warning",
    "red_5eed": "same regression on 5eed2776 => 1 failed (KeyError reason / error masked), 61 passed",
    "mutation_unread": "remove unread/error from range error statuses => test_error_not_masked_and_retry_valid_window failed at empty_window; restored"
  },
  "scope": "Product diff 5eed2776..a58104f6 is only the explicit-window error/retry seam in tool_router.py and direct_chat_service.py; tip test diff adds the error-bound regression/guard; F1/F2/F3/F5 and core F4 unchanged.",
  "non_blocking": ["HC-A-F6", "HC-A-F7", "HC-A-F8", "HC-A-F10"],
  "proof_limitations": [
    "No production trace/read-only real archive; runtime proof is synthetic in-memory SQLite through the same functions.",
    "No live Direct/Telegram/Writer payload; no deploy.",
    "F8 TIME-03 explicit time_window+query FTS remains the documented pre-existing exception."
  ]
}
```

## HC-A-R2-F1 verification

- First explicit `time_window` failure: `_history_window_error_page` persists `range_status="unread"`, `reason="db_error"`/`timeout`/`search_failed` on `ctx.history_sample`; header is `status=error` with the original reason.
- Repeat `{}`: `_history_range_bound_page` recognizes `unread/error`, returns `status=error` with `db_error`; it does not fall into `empty_window/range_empty`.
- Coverage: `_ensure_history_range_coverage` treats `unread/error` as unread (`range_read=0`, `range_complete=0`, concrete reason); `collect_history_segments` checks the bound status before the last header and emits unread coverage even with an error source.
- Retry with a different valid `time_window`: the old error-bound is cleared, the new window is captured, `requested=available`, and coverage is `range_read=1/range_complete=1`.
- Valid empty window: remains `status=empty_window`, `reason=range_empty`; coverage `range_read=1/range_complete=1` (guard test).
- Regression `test_error_not_masked_and_retry_valid_window` fails on `5eed2776` (`KeyError: reason` at the persisted error bound; independent run) and passes on the candidate.
- Mutation removing `unread/error` from the range error statuses makes the retry test fail at `empty_window` (independent run; restored).

## Scope / no regression

- Product diff `5eed2776..a58104f6`: `services/tool_router.py`, `services/direct_chat_service.py` only, error/retry seam.
- Tip test diff: adds the explicit-window error-bound tests and changes the retry window; F1/F2/F3/F5 and core F4 tests/code are untouched.
- No `database.py`, `canonical_context.py`, `summary_memory.py`, `chat_prompts.py`, `telegram_*`, packer, DDL, flags, bump or B/C changes.
- New 62, focused 188, mandatory 386, all green; F1/F2 fixes and the F4 TIME-03 unit exception remain as previously reviewed.
- Deliberate exception: live turn (`turn_as_of>0`) uses `requested=available`; tool-only TIME-03 calls keep `requested=0/depth`; documented in code and review-fixes-r2; focused TIME-03 green.

## Remaining non-blocking

- **F6**: `_history_probe_row` None with unavailable `.db` still reads as `range_empty`, not `capture_failed/db_error`; not proven production-reachable.
- **F7**: one-word "час назад"/"минуту назад" remain unresolved; must be covered by `HC-ACC-TIME`.
- **F8**: explicit `time_window` + `query` is the documented TIME-03 FTS-in-window exception; no cursor, additive range header.
- **F10**: dead duck-typed fallback cap at 10,000 rows; production SQL path exact.

## B / C2 / ACCEPT remaining

- **B (HC-TIME)**: canonical/retrieval/episode/graph time matrix, `_fmt_ts`, `_format_timestamp`/reply-edit, one `turn_as_of`, DST/midnight, payload proof.
- **C1/C2**: `telegram_markup.py` + `_send_direct_answer` call-site; no global parse_mode/send-default or `/summary` changes; per-chunk fallback without duplicates.
- **ACCEPT**: paired baseline/candidate on a read-only real archive; History 10h/24h/arbitrary/400/2000/cross-page/long-topic; Time "час назад"/"минуту назад", midnight, DST, duplicate timestamps, edits/forwards; Channels storage->Writer; Telegram; free speech; final production SHA.

## Verdict

- `APPROVED_FOR_RELEASE_PREPARATION` for slice A: HC-A-R2-F1 is closed, F1/F2/F3/F5 and core F4 remain closed, and no regression was found in the targeted seam.
- Production trace and the real archive remain unavailable; this is an explicit evidence limitation, not a new blocker for A.
