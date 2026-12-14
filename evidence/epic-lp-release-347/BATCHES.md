# BATCHES — точные выборки прогонов

Все команды выполнялись из корня соответствующего worktree
(`/scratch/oc-abvenv312/bin/python -m pytest ... -q -p no:randomly`).
`-p no:randomly` фиксирует порядок: иначе счётчики и часть падений не
сравнимы.

Кандидат: `7a0694942b888d6afa876ab0eab13f7244017632`.
База для red-proof: worktree с detached `255a8d143cc13b577590b9c6b2e68048c35c23a0`.

## 1. Moderation — `logs/moderation-batch.out`

27 файлов: `tests/` с именами, содержащими `moderation`, `shop_panel` или
`pending` (glob `test_moderation*`, `test_shop_panel*`,
`test_shop_pending_input*`, `test_shop_moderation_*`):

```
tests/test_moderation_342_regressions.py
tests/test_moderation_admin_rights_01.py
tests/test_moderation_cancel_history_01.py
tests/test_moderation_cancel_race_01.py
tests/test_moderation_durable_slice_corrective.py
tests/test_moderation_duration_handoff_01.py
tests/test_moderation_final_accept_fix_255a.py
tests/test_moderation_interaction_live_01.py
tests/test_moderation_interaction_live_220.py
tests/test_moderation_interaction_live_230.py
tests/test_moderation_interaction_rev191.py
tests/test_moderation_media_allow_filter_01.py
tests/test_moderation_media_condition_01.py
tests/test_moderation_natural_target_resolution.py
tests/test_moderation_open_checkout_context_01.py
tests/test_moderation_pricing_arch_01.py
tests/test_moderation_production_fix.py
tests/test_moderation_reservation_ownership.py
tests/test_moderation_reverse_edit_bypass_01.py
tests/test_moderation_reverse_independent_01.py
tests/test_moderation_target_edit_stage_panel.py
tests/test_moderation_tier_wait_consent_01.py
tests/test_shop_moderation_intake.py
tests/test_shop_moderation_intent.py
tests/test_shop_panel.py
tests/test_shop_panel_lifecycle_58.py
tests/test_shop_pending_input_plain_2026_12_12.py
```

## 2. Shortfall groups 1–4 — `logs/shortfall-groups.out`

```
tests/test_shop_task_delivery_state.py tests/test_shop_task_run_shortfall_r11.py
tests/test_managed_directives.py
tests/test_shop_settlement_fix_2026_12_12.py tests/test_shop_settlement_fix_r2_2026_12_12.py
tests/test_shop_settlement_fix_r3_2026_12_13.py tests/test_shop_settlement_fix_r4_2026_12_13.py
tests/test_shop_settlement_fix_r5_2026_12_13.py
tests/test_managed_directives_full_sequence_2026_12_04.py tests/test_interval_term_2026_12_04.py
tests/test_prod_exec_followup_2026_12_04.py
tests/test_free_task_execution.py tests/test_free_task_cancel_interval.py
tests/test_shop_task_preview_truth_60235.py tests/test_shop_task_scheduler_cancel_r11.py
tests/test_shop_task_root_fix_r5.py tests/test_shop_task_root_fix_r6.py
tests/test_shop_task_schedule_base_red_r13.py tests/test_shop_task_schedule_differential_r13.py
tests/test_shop_task_schedule_provenance_r7.py tests/test_shop_task_plan_contract_2026_12_12.py
```

74 + 76 + 71 + 43 = 264 — совпадает с четырьмя группами одобренного
evidence `shop-task-shortfall-fix-255a` (там они названы по отдельности).
Core-группы 1–3 того evidence были ad-hoc и их точные file-списки в evidence
не записаны; вместо угадывания ниже взяты явные выборки тех же модулей.

## 3. Execution/calendar/agentic — `logs/execution-calendar-agentic.out`

```
tests/test_exec_interval_grant_2026_12_04.py
tests/test_free_task_interval_canonical_2026_12_10.py
tests/test_free_task_interval_dedupe_2026_12_05.py
tests/test_lp_plan_interval_form_2026_12_05.py
tests/test_mca01_tx_task_supervisor_round1027.py
tests/test_policy_default_deny_2026_12_04.py
tests/test_prod_agentic_delivery_258302.py
tests/test_schedule_calendar.py
tests/test_shop_agentic_execution.py
```

## 4. Shop UI

- pytest — `logs/shop-ui-pytest.out`: `tests/test_shop_ui_css_320.py`,
  `tests/test_shop_ui_rebuild_fix_255a.py`, `tests/test_shop_web.py`,
  `tests/test_shop_ui_backend.py` (121 — совпадает с одобренным evidence).
- e2e — `logs/shop-ui-e2e.out`: `tests/test_commercial_path_law13_e2e.py`,
  `tests/test_shop_acceptance_virtual_e2e.py` (70 — совпадает).
- JS — `logs/js-shop-suite.out`: `node tests/js/shop*.js` (5 файлов).

## 5. Web/auction/owner-free — `logs/web-auction-owner-free.out`

```
tests/test_shop_web.py tests/test_shop_auction.py
tests/test_shop_auction_refund_copy.py tests/test_owner_free_stale_offer_01.py
tests/test_shop_owner_free_privilege_01.py tests/test_moderation_open_checkout_context_01.py
```

## 6. Media — `logs/media.out` и `logs/base-media.out`

```
tests/test_moderation_media_condition_01.py
tests/test_moderation_media_allow_filter_01.py
tests/test_moderation_342_regressions.py
tests/test_media_execution_asap32.py
tests/test_action_runtime_media.py
tests/test_native_media_tools_round1024.py
tests/test_native_reply_media_context_round1024.py
```

166 собранных, 165 passed / 1 failed на обеих сторонах. Исторический
«Media deterministic 162» — другой ad-hoc набор из
`moderation-fix-be0b-r2`; здесь используется более широкий явный список.

## 7. Prompt integrity — `logs/prompt-integrity.out`, `logs/base-prompt-seal-debt.out`

```
tests/test_direct_chat_prompts.py tests/test_prompt_versioning_enforcement.py
tests/test_prompt_field_audit.py tests/test_evol018_prompt_audit.py
tests/test_prompt_baseline.py
```

## 8. Version contract / registry

- `logs/version-contract-callers.out` и `logs/base-version-contract-callers.out`:
  все 27 файлов `tests/*.py`, вызывающие `assert_version_contract`.
- `logs/registry-version-pins.out` и `logs/base-registry-version-pins.out`:
  `tests/test_round1025_f8_registry.py`, `tests/test_release_manifest.py`.
- `logs/version-contract.out`: прямой `assert_version_contract()`.

## 9. Base-identical семь node ID — `logs/base-identical-7.out`

```
tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window
tests/test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant
tests/test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer
tests/test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct
tests/test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview
tests/test_mca01_tx_task_supervisor_round1027.py::test_write_points_go_through_single_writer
tests/test_mca01_tx_task_supervisor_round1027.py::test_no_nested_raw_lock_in_serialized_methods
```

Кандидатская сторона — те же node ID внутри `moderation-batch.out` (5) и
`execution-calendar-agentic.out` (2); списки сверены `diff` — идентичны.

## 10. Статика — `logs/compileall.out`, `logs/node-check.out`, `logs/diff-check.out`

```
python -m compileall -q bot.py config services handlers web tools tests
node --check web/app.js && node --check tests/js/shop_ui_test.js
git diff --check 255a8d14 HEAD
```

## 11. Fix regressions — `logs/fix-regressions.out`

`tests/test_moderation_final_accept_fix_255a.py`,
`tests/test_shop_task_delivery_state.py`.
