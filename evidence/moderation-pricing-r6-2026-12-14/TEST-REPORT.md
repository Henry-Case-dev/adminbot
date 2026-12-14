# Test report — MODERATION-PRICING-01 r6

All commands use `/scratch/oc-abvenv312/bin/python -m pytest` in the worktree
unless noted as the pristine `aa245e0ca` extraction.

## R6 follow-up (Reviewer NEEDS_FIXES: typed target clarifications in describe path)

Full file `tests/test_moderation_target_edit_stage_panel.py` (24 tests):

| Tree | Result | Log |
|---|---|---|
| prior candidate `15073890` (source `b9db3675`) | 2 failed, 22 passed | `RED-prior-candidate-r6-followup.log` |
| fixed candidate `532b4c25` | 24 passed | `GREEN-candidate-r6-tests.log` |

Failing on the prior candidate:
- `test_describe_typed_target_clarification_clears_panel_pointer`
- `test_describe_target_unresolved_clarification_clears_panel_pointer`

## Regression RED/GREEN (initial r6)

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

**242 passed** (`GREEN-targeted-suites.log`).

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
- Fixed candidate `532b4c25`: **10 failed, 2508 passed, 25500 deselected**
  (`GREEN-broad-run.log`) — the same 7 pre-existing failures plus 3
  order-sensitive failures in `tests/test_shop_task_preview_truth_60235.py`
  (`test_partial_execution_notice_is_truthful`,
  `test_late_payment_cannot_materialize_three_runs_into_one_slot`,
  `test_count_only_three_runs_survives_late_payment`).  That file passes
  completely in isolation (**8 passed**) and together with
  `test_shop_pending_input_plain_2026_12_12.py` +
  `test_shop_personality_task_effects.py` (**131 passed**); the failure is
  `grant_id=None` in the shared broad-run order and is outside the changed
  moderation/reply paths.  11 new r6 tests pass.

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
