# Release 2.58.320 — DIRECT-CHAT-SEMANTIC-P0-01 P10/P06/P15 corrective

## Base

- Deployed base: `4be842f29ac744b32ca1d46238209120c533fccf` (2.58.319).
- Branch: `fix/semantic-p0-p10-p06-p15`.
- Version: `2.58.320` (5 pin files / 9 occurrences, version strings only).
- No schema, DDL, migration, flag, endpoint or new engine.

## P10 — addressed ambiguous question must not be dropped

`_decision_pre_action` rule (9) no longer silences a `recent_reply` turn when
the context is addressed (`context.addressed`). An addressed direct question
now reaches the normal reply/planning path, which resolves the reference from
the conversation or asks a natural clarification. This is the existing
`addressed` signal; no pronoun/word filter. Background (not addressed) keeps
the previous silent behaviour.

## P06 — no count table without computed per-topic counts

- Added the existing history-intent markers as `tool_router.is_history_intent`
  (same closed marker set as the period gate; not a new filter).
- `_capture_turn_history_sample` now captures the AVAILABLE history span
  (`capture_history_range`) for a history/recap/statistics request without an
  explicit boundary, so the existing `get_recent_history`/count tools read the
  relevant window instead of the current slice.
- `capture_history_range` now exposes the exact `window_total` (= existing
  COUNT) in the range head.
- Writer canon: no table with a count/rank column unless per-topic numbers are
  present; otherwise name the total window count (if computed) and give a
  qualitative topic list.

## P15 — detailed chronology keeps known 2025 fact

The same history-intent capture gives the L1 planner a history-range note and
the tool phase a `time_range` bound, so `get_recent_history` over 2025–2026
returns the known 2025 message instead of “no data”. An explicit year is NOT
replaced by the available span (P02/P03 honesty kept). Writer gets
`<Resolved_Period>` with the captured absolute bounds.

## Deterministic evidence

- RED on `4be842f2`: 6 new targeted tests failed (P10 addressed decision,
  P06/P15 span capture + exact `window_total`, resolved-period span, L1/Writer
  prompt contracts).
- Assembled fix tree: 804 passed, 1 failed
  (`test_decision_making_round1026.py::TestBounds::test_counts_sanctioned` —
  param-registry count 768 vs 703, fails identically on `4be842f2`).
- History/coverage set: 114 passed.
- Egress: 109 passed. Shop quick: 23 passed.
- `py_compile` on changed Python: OK. `git diff --check`: clean.

## Live-only

Model-level positive P-classes (P05/P06/P08/P09/P10/P11/P12/P13/P14/P15) are
re-run by Reviewer with the production provider on the VPS stand. This
sandbox has no configured provider.

## Rollback

Code-only rollback to `4be842f29ac744b32ca1d46238209120c533fccf` (2.58.319).
No data/schema change to revert.
