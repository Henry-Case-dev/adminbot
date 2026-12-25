# Unified-reply reconciliation — tests & changed-test honesty check

Date: 2026-12-25 UTC. Read-only worktree:
`/scratch/worktrees/b09e23f3a1543f6e/unified-reply-resume-2026-12-2-d3cd624890ff-ab134e08`
HEAD `d3b90fbf7daa9eb2ba9fcd272a62fbf3e5344616`; tests commit
`720ad5d449fa6d247abd03529d6b5f8eda0368c4`; base
`58faeb54c26427776b8c2d4135cf98453d986b98`.

## Executed checks (fresh, independent)

- Full UR pytest set (39 files: `tests/test_llm_completion_metadata_ur18.py`,
  `tests/test_unified_reply_ur_b_*.py`, `tests/test_ur*.py`), from worktree with
  `ADMINBOT_SKIP_DOTENV=1 PYTHONPATH` via `/scratch/r05-venv312/bin/python -m pytest -q ...`:
  **711 passed, 0 skipped, 2 warnings in 100.56s**, exit 0 (`full-ur-pytest.txt`).
- `node --check web/app.js`: exit 0; JS tests all exit 0
  (`ur_f_inspector_step3_test.js` -> `UR-F-STEP3-OK`,
  `ur_ban08_ui_test.js` -> `UR-BAN08-UI-OK`,
  `ur_ui_settings_test.js` -> `UR-F-UI-OK`, `unified_ui21_test.js` -> `UNIFIED-UI21-OK`)
  (`js-checks.txt`).

## Scope / diff review (`720ad5d44` vs base)

Only 9 test files changed (`225 insertions, 36 deletions`):
`tests/js/ur_f_inspector_step3_test.js`, `tests/test_ur_10_no_pre_truncation.py`,
`tests/test_ur_12_summary_watermark.py`, `tests/test_ur_13_memory_types_scale.py`,
`tests/test_ur_acceptance_trace.py`, `tests/test_ur_b_live_wiring.py`,
`tests/test_ur_c_clock.py`, `tests/test_ur_d_writer.py`,
`tests/test_ur_f_inspector_step1.py`. Non-tests/plans diff base..tests is empty;
protected paths untouched; worktree tracked status clean (only 2 pre-existing
untracked `requirements-map-p0*.json` files).

## Honesty review of changed tests

No test-specific weakening or fixture-fitting found:
- `test_ur_10_no_pre_truncation.py`: reply marker `(ответ на msg:5)` -> `(ответ на tg:5)`
  matches current product `services/direct_l1.py:4014` (`(ответ на {parent_ref})`,
  with `tg:<id>` default). Property (no clip, P0/reply intact) unchanged.
- `test_ur_12_summary_watermark.py`: test double accepts `**kwargs` (`role`-kwarg
  of active call); assertions unchanged.
- `test_ur_13_memory_types_scale.py`: new
  `test_retrieval_dedup_uses_entity_identity_not_source_message` exercises real
  `rc._dedup` / `_candidate_identity`: distinct graph facts sharing `tg:77` kept,
  same fact across channels merged to best score, message dedup by `tg:88`.
- `test_ur_acceptance_trace.py`: UR-30.2 strengthened (`len(fc_bot.sent) >= 2`
  and lossless join equals long verdict, one ledger row retained).
- `test_ur_b_live_wiring.py`: new
  `test_simple_paths_make_no_extra_llm_overseer_call`: chat-only and simple
  `open_world` search run tool phase with `service.llm.call_count == 0`; search
  executed exactly once for search path.
- `test_ur_c_clock.py`: semantic factcheck clock tests now use
  `_RoutedFactcheckLLM` JSON double for active scope/assess/verdict/validator/
  writer-verify stages; assertions still require exactly one
  `<Chat_Time_Context>`, `phase="answer"`, `Europe/Moscow`, source date absent;
  `chat_id=None` asserts no clock block in every call; `TestHistoryIsNotClock`
  adds a past **bot** reply with time utterance and asserts identical clock
  block. Double is keyed by internal step names (test-double coupling, not
  user/topic branching); the tested property is the real clock payload.
- `test_ur_d_writer.py`: tiny budget 450 -> 750 (section price) and assertion
  changed from `0 < len(markers2) <= 12` to
  `0 < len(markers2) < len(markers)` + subset. The no-cap property (markers >12)
  is still asserted in the first half; tiny-budget partial selection remains
  asserted. Minor observation: explicit `<=12` bound on the tiny case was
  dropped, but the substantive no-hard-cap and trimming properties remain.
- `test_ur_f_inspector_step1.py`: `model_window` fixture 11000/11400 -> 8000
  (same file already defines `PRIMARY_WINDOW = 8000`); assertions unchanged,
  eviction/attribution checks intact. Provider-boundary transport stub updated
  to `_post` with legacy fallback retained.
- `tests/js/ur_f_inspector_step3_test.js`: inspector slice boundary now uses
  next top-level `<!-- ═══` section instead of stale B07 anchor; assertion
  "no truncate on id/dates in inspector" preserved.

## Limits

Deterministic tests and local rendered UI only; real LLM/preprod, real Telegram
and production deployment were not exercised. No ship/fix verdict.
