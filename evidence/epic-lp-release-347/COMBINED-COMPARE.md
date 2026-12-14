# COMBINED-COMPARE — independent combined run on 7a069494 vs 255a8d14

Non-author executor. Product/test/prompt/version/schema were not changed.
Every command below was run in a clean worktree checked out at the exact
commit; logs are tracked under `logs/combined/`.

## Identity

| Side | Commit | Tree | Worktree |
|---|---|---|---|
| Candidate | `7a0694942b888d6afa876ab0eab13f7244017632` | `4534099541956190bd58813ab6a6f5c97fc91a04` | `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-01-code-exec` |
| Base | `255a8d143cc13b577590b9c6b2e68048c35c23a0` | `9cbfeee4714e0618afab65b8c645c86826d53c1a` | `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-01-base-exec` |

`git status --porcelain` was empty before the runs (generated `local_database.db`
and caches are ignored). Python 3.12.16, pytest 9.2.0, Node v22.24.0.
Raw per-batch stdout/stderr — `logs/combined/{candidate,base}/<batch>.out`;
machine-readable failure sets — `logs/combined/compare.json`.

## Commands

The exact combined set is the union of `BATCHES.md` sections 1–11, run with
`pytest -q -p no:randomly` and the same file/node selection on both sides.
JS suite: `for f in tests/js/shop*.js; do node "$f"; done`.
Static: `python -m compileall -q bot.py config services handlers web tools tests`,
`node --check web/app.js`, `node --check tests/js/shop_ui_test.js`,
`git diff --check 255a8d14 <side>`.

## Result table

| Batch | Candidate | Base (comparable) | Failure-set diff |
|---|---|---|---|
| moderation (27 files candidate; 26 common + 1 new) | **5 failed / 650 passed** | **6 failed / 635 passed** | candidate-only **0**; base-only 1 (stale prompt pin, fixed) |
| shortfall groups 1–4 | **264 passed** | **262 passed** | 0 failures on both; +2 candidate-only passes |
| execution/calendar/agentic | **2 failed / 149 passed** | **3 failed / 148 passed** | candidate-only **0**; base-only 1 (stale plan-pin test, fixed) |
| shop UI pytest | **121 passed** | **116 passed** (new files absent) | 0 failures on both |
| shop UI e2e | **70 passed** | **70 passed** | 0 |
| prompt integrity | **1 failed / 121 passed** | **14 failed / 108 passed** | candidate-only **0**; base-only 13 seal/baseline failures, fixed |
| version-contract callers (27 files) | **37 failed / 855 passed** | **37 failed / 855 passed** | identical 37 node IDs |
| registry/version pins | **9 failed / 40 passed** | **9 failed / 40 passed** | identical 9 node IDs |
| fix regressions | **35 passed** | **19 passed** (common files only) | 0 failures |
| JS shop suite | **5/5 OK** | **5/5 OK** | — |
| static | compileall 0, node 0, diff-check 1 pre-existing blank-line warning | compileall 0, node 0, diff-check 0 | — |

**Union of common failures:** 45 unique node IDs (the 9 registry IDs are also
present via the version-contract caller batch). No candidate-only failed node
exists. The 15 base-only failures are all fixed by the candidate's approved
prompt seal/version-pin changes and are named in `logs/combined/compare.json`.

## New candidate test files (absent on base)

Three test files were added by the reviewed fixes and therefore cannot run on
`255a8d14`; their absence is recorded by the base runner:

- `tests/test_moderation_final_accept_fix_255a.py` (14 tests) — MODERATION r3;
- `tests/test_shop_ui_css_320.py` (2 tests) — CSS 320 clamp;
- `tests/test_shop_ui_rebuild_fix_255a.py` (3 tests) — M1–M4 shop UI.

All 19 pass on the candidate (`moderation` / `shop-ui-pytest` logs). This is a
deliberate selection difference, not a candidate failure. No test file was
deleted: `git diff --diff-filter=D --name-only 255a8d14 7a069494 -- tests` is
empty.

## Skip/xfail/weakening

- No added `skip`/`xfail` marker in the candidate diff:
  `git diff 255a8d14 7a069494 -- tests | grep -E '^\\+.*(pytest.mark.(skip|xfail)|pytest.skip|pytest.xfail)'`
  returns no lines.
- No removed test definition: the diff removes zero `def test_` lines and adds
  20 (14 moderation regression, 1 delivery-state, 2 CSS, 3 UI rebuild); the
  remaining pass-count deltas are new tests.
- Existing `skip` markers in unchanged files are historical; candidate and
  base batch summaries carry the same skip/xfail shape. No test was removed or
  marked skipped by the release slices.

## Raw failure sets (common)

- **Moderation — 5, base-identical:** `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`, `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`, `test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`, `test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`, `test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`.
- **Execution — 2, base-identical:** `test_mca01_tx_task_supervisor_round1027.py::test_write_points_go_through_single_writer`, `...::test_no_nested_raw_lock_in_serialized_methods`.
- **Prompt — 1, base-identical:** `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`.
- **Version-contract callers — 37 and registry pins — 9:** full node-ID lists
  are in `logs/combined/compare.json`; both lists are set-identical to base.
- **Base-only (fixed by candidate):** 15 IDs:
  - `test_moderation_interaction_live_230.py::test_referenced_prompt_keys_resolve`;
  - `test_shop_agentic_execution.py::test_task_plan_prompt_pins_match_registry`;
  - 13 prompt seal/baseline tests listed in `compare.json`.

These 45 common failures are pre-existing historical debt, not regressions of
the three fixes; the candidate fixes 15 additional base failures. Candidate-only
= 0.

## Static / JS

All five `tests/js/shop*.js` suites print their OK markers and exit 0 on both
sides. `compileall` and `node --check` exit 0. `git diff --check` on the
candidate reports exactly one pre-existing warning
(`tests/test_moderation_final_accept_fix_255a.py:912: new blank line at EOF`),
already present in the approved `74fcbadc`; base is clean.

## Boundary

These are engineering tests on an isolated checkout. Real Telegram, official
WebView/Mini App, real Stars/refunds and production PostgreSQL were not used.
Visual acceptance remains a separate scope (`PRODUCTION-LINEAGE.md` §gaps).
