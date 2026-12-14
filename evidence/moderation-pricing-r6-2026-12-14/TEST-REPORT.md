# Test report — MODERATION-PRICING-01 r6

All commands use `/scratch/oc-abvenv312/bin/python -m pytest` in the worktree
unless noted as the pristine `aa245e0ca` extraction.

## Regression RED/GREEN

Selection: the 8 filtered r6 tests in
`tests/test_moderation_target_edit_stage_panel.py`.

| Tree | Result | Log |
|---|---|---|
| pristine base `aa245e0ca` | 3 failed, 5 passed | `RED-base-r6-tests.log` |
| candidate `b9db367529ed` | 8 passed | `GREEN-candidate-r6-tests.log` |

Base failures:
- `test_describe_continuation_ordinary_bot_with_saved_human_not_restored`
- `test_relation_continue_ordinary_bot_does_not_revive_saved_human`
- `test_typed_target_clarification_clears_panel_pointer_and_does_not_revive`

The other 5 are controls/coverage that pass on both trees.

## Targeted suites (candidate)

`tests/test_moderation_target_edit_stage_panel.py`,
`tests/test_shop_target_provenance_2026_12_12.py`,
`tests/test_shop_moderation_intake.py`, `tests/test_shop_panel.py`,
`tests/test_own_bot_identity_and_natural_offer.py`,
`tests/test_moderation_natural_target_resolution.py`:

**240 passed** (`GREEN-targeted-suites.log`).

## Extended suites (candidate)

`test_moderation_open_checkout_context_01.py`,
`test_moderation_duration_handoff_01.py`,
`test_moderation_interaction_live_01.py`, `test_shop_votes_handlers.py`,
`test_shop_natural_purchase.py`,
`test_shop_editable_preview_2026_12_04.py`,
`test_shop_vote_composition_corrective.py`:

**182 passed, 1 failed** (`GREEN-extended-suites.log`).
The failure `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`
fails identically on pristine base (see `BASELINE-preexisting-failures.log`).

## Broad selection

`pytest tests -q -k "shop or moderation or own_bot"`

- Base `aa245e0ca`: **7 failed, 2500 passed, 25500 deselected**
  (`BASELINE-broad-run-summary.txt`).
- Candidate `b9db367529ed`: **7 failed, 2509 passed, 25500 deselected**
  (`GREEN-broad-run.log`) — exactly the same 7 pre-existing failures, plus the
  9 new r6 tests passing.

Pre-existing failures (identical on base, unrelated to this diff):
1. `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`
2. `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`
3. `test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`
4. `test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`
5. `test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`
6. `test_shop_pending_input_plain_2026_12_12.py::test_plain_shop_task_through_delayed_paid_execution[True]`
7. `test_shop_pending_input_plain_2026_12_12.py::test_plain_shop_task_through_delayed_paid_execution[False]`

## Semantic natural L1/Writer

UNVERIFIED — see `SEMANTIC.md` for the exact external blocker.
