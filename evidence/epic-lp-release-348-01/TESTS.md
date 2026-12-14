# Tests and commands — merged candidate `0e2edcdda`

All Python runs use `/scratch/oc-abvenv312/bin/python` (3.12.16,
pytest 9.2.0) with `-q -p no:randomly`, from the release worktree root.
Node is v22.24.0. Logs are retained in `logs/` (force-added because `.log`
is ignored by Git; explicit paths only).

## Pricing r6

- `/scratch/oc-abvenv312/bin/python -m pytest -q -p no:randomly tests/test_moderation_target_edit_stage_panel.py`
  → **24 passed** (`logs/pricing-r6-24.log`).
- Targeted batch: `tests/test_moderation_target_edit_stage_panel.py`,
  `test_shop_moderation_intake.py`, `test_moderation_natural_target_resolution.py`,
  `test_shop_panel.py`, `test_shop_panel_lifecycle_58.py`,
  `test_moderation_tier_wait_consent_01.py`,
  `test_moderation_open_checkout_context_01.py`,
  `test_moderation_final_accept_fix_255a.py`,
  `test_own_bot_identity_and_natural_offer.py`,
  `test_shop_natural_purchase.py`, `test_shop_moderation_intent.py`,
  `test_shop_dynamic_panel.py` → **424 passed** in 35.49s
  (`logs/pricing-r6-target-edit-intake-panel-natural.log`).

## Event context / schema

- `tests/test_shop_task_event_context_01.py` → **12 passed** in 7.03s
  (`logs/event-context-12-only.log`), including additive/idempotent v64 and
  old-row projection tests.
- `tests/test_shop_task_event_context_01.py tests/test_shop_claims_conflict.py
  tests/test_shop_window_lifecycle_02.py` → **59 passed** in 11.20s
  (`logs/event-context-12-claims-window.log`).
- 21-suite command from the approved event-context evidence (event context,
  agentic execution, managed directives + full sequence, semantic delay,
  direct chat handlers, caption entry, root fix r5/r6, vote store, mca14
  schema additive, shop release 258297, t5150 startup migrations,
  personality task effects, shop plan contract, pending input plain, direct
  chat, claims/conflict, window lifecycle, durable, mtproto identity) →
  **796 passed** in 204.03s (`logs/event-context-21-suites.log`).

## Limits removal (combined with R11 + event context)

Command on the merged candidate:
`tests/test_bgs05_budgets.py tests/test_free_task_cancel_interval.py
tests/test_history_segments.py tests/test_lvs_l1_discovery_partial.py
tests/test_p0_l1_model_switch.py tests/test_selfdiag_corrective_research.py
tests/test_shop_task_plan_contract_2026_12_12.py
tests/test_unified_reply_ur_b_search_first.py
tests/test_shop_task_delivery_state.py`
→ **252 passed, 6 failed** in 35.49s (`logs/limits-affected-targeted.log`).

The 6 failing node IDs are base-identical on master base `3bafd1bc6`
(`logs/base-limits-6.log`: 6 failed, same IDs):

- `test_p0_l1_model_switch.py::TestL1RouteContract::test_dedicated_key_never_crosses_endpoint`
- `test_p0_l1_model_switch.py::TestL1Turn::test_dedicated_without_key_skips_leg_never_leaks_key`
- `test_selfdiag_corrective_research.py::TestContinuationContext::test_continuation_full_handle_writer_answer_after_real_read`
- `test_selfdiag_corrective_research.py::TestContinuationContext::test_continuation_plan_uses_real_ledger_report_and_reads_code`
- `test_selfdiag_corrective_research.py::TestL1OutageDegradation::test_preserved_decision_does_not_dispatch_tool_by_itself`
- `test_selfdiag_corrective_research.py::test_direct_l1_addendum_and_outage_keeps_previous_decision`

No candidate-only failure. The R11 `test_shop_task_delivery_state.py` and
`test_free_task_cancel_interval.py` pass on the combined candidate.

## Arch extraction

- `tests/test_moderation_tier_wait_consent_01.py` → **9 passed**
  (`logs/arch-tier-wait-consent-9.log`).
- Tier/preview targeted batch also includes `test_shop_live_tier_rev31.py`,
  `test_shop_editable_preview_2026_12_04.py`,
  `test_shop_preview_term_2026_12_05.py`, `test_shop_dynamic_panel.py`
  → **54 passed** (`logs/arch-tier-preview-targeted.log`).
- `tests/test_shop_panel.py` → **53 passed** (`logs/arch-shop-panel-53.log`).
- The assignment mentioned "arch tests 39"; the committed branch contains no
  test command/artifact of that name, so we ran the complete relevant
  tier/preview/panel set (107 tests) instead; all passed.

## Version / schema / static / JS

- Version contract direct call → `APP_VERSION 2.58.348` OK
  (`logs/identity-version-schema.log`).
- `tests/test_release_manifest.py tests/test_round1025_f8_registry.py`
  → **40 passed, 9 failed** (`logs/version-registry-pins.log`); the same 9
  registry fixture failures exist on base (`logs/base-registry.log`, 9 failed
  / 20 passed). Pre-existing drift, not introduced here.
- `tests/test_webapp_hotfix6_round1025.py tests/test_shop_claims_conflict.py
  tests/test_shop_durable.py` → **99 passed**
  (`logs/version-contract-callers.log`).
- `python -m compileall -q bot.py config handlers services SmartModule filters
  web tools tests` → exit 0.
- `node --check web/app.js` → exit 0.
- JS: `tests/js/shop_chat_config_web_test.js`,
  `shop_checkout_escape_test.js`, `shop_checkout_offer_summary_test.js`,
  `shop_duration_selection_test.js`, `shop_offer_presentation_ux_test.js`,
  `shop_ui_test.js`, `asap7_f2_direct_ui_test.js`,
  `app_methods_dup_keys_guard_test.js` → all OK, including
  `SHOP-CHECKOUT-ESCAPE-OK`, `SHOP-UI-OK`, `ASAP7-F2-DIRECT-UI-OK`
  (`logs/static-js.log`).
- `docker compose config`: **not run** — `docker: not installed` in the
  container (`logs/static-js.log`). Honest skip, not a pass.
- `git diff --check aa245e0ca HEAD -- . ':!evidence'` → exit 0. Full diff
  check reports trailing whitespace only in merged approved evidence logs/diff
  patches; our new logs were normalized.

## Rollback probe

See `VERSION-SCHEMA.md`; raw output in `logs/rollback-old-347-on-v64.log`
(`ROLLBACK_PROBE_OK`).

## Known gaps

- External real-model semantic S3 remains unverified (provider quota/auth
  blockers documented in `evidence/shop-task-event-context-01/results/real-semantic-blockers.json`);
  no fake model result claimed.
- Official Telegram client rendering not exercised; only the approved
  deterministic fixture.
- Full repository suite was not run; scope was targeted to touched contracts
  as requested. Prior approved broad runs remain in branch evidence.
- Arch branch has no independent REVIEW file; merged per assignment and
  verified behaviorally.
- No deployment/production acceptance was performed in this task.
