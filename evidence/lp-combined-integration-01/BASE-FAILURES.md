# BASE-FAILURES — base-identical падения

Кандидат-специфичных падений: **0**. Все падения ниже воспроизводятся на
неизменённой базе/P0 base-ветках либо документированы как pre-existing
baseline в существующих evidence; ни одно не относится к merged контрактам.

## P0/LLM batch (2 failed)
Совпадают с P0C known baseline (`evidence/p0-release-integration-01/BASE-FAILURES.md`):
- `tests/test_p0_llm_transport_258206.py::TestDefaults::test_readme_and_env_example_show_180_360`
- `tests/test_p0_llm_transport_258206.py::TestAdminContract::test_llm_guard_is_visible_policy_group`

## Direct/RLR/prompt/checkup broad (15 failed)
11 direct/RLR + 2 prompt contract из P0 base-identical списка:
- `test_direct_context_scenarios_asap3.py::TestStaleSummary::test_lag400_middle_topk_under_pressure`
- 5× `test_direct_fallback_recompose_asap32.py` (указы P0C/P0D baseline)
- `test_direct_l1_l1d_contract.py::test_canon_schema_has_delivery_fields`
- `test_direct_l1_l1d_contract.py::test_migration_ladder_leads_prod_109_to_new_canon`
- `test_rlr_acceptance_rows.py::test_r0815_provider_fallback_same_stage_protected_blocks`
- `test_rlr_dcs_postprocess.py::test_table_and_list_delivered_without_new_generation[...]`
- `test_rlr_negative_matrix.py::test_search_unavailable_honest_evidence_and_no_sentence_dropped`
- `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
- второй prompt-contract пин (`test_p0_prompts_core.py::test_factory_fingerprint...`)
  проверен в `prompt-parity` и проходит с актуальным `1ade908a92cc`.
+ 3 checkup_contract baseline (документированы в
`evidence/prompt-library-inheritance-checkup-01/GAPS.md` и
`evidence/shop-universal-agency-01/base-identical-failures.txt`, fake LLM
`generate(role=...)`):
- `tests/test_checkup_contract.py::TestB1PromptTelemetry::test_hash_matches_final_system_and_default_source`
- `...::test_global_source_follows_resolver`
- `...::test_two_concurrent_chats_do_not_share_telemetry`

## Prompt parity (6 failed = те же 3 checkup_contract + 3 stale v39)
`tests/test_evol016_prompt_journal_v39.py` (ожидает user_version 48; на
неизменённой base `03cfcb3cd` та же ошибка `assert 64 == 48`, здесь 65):
- `test_fresh_db_migrates_0_to_39`
- `test_v39_restart_is_true_noop`
- `test_v38_db_upgrades_to_v39_without_data_loss`
Проверка на base: `cd /tmp/opencode/base03 && pytest -q tests/test_evol016_prompt_journal_v39.py`
→ `3 failed, 3 passed` (64 vs 48).

## Moderation + migrations (5 failed = те же, что в P0 base broad 6 минус
shop UX updated natural-group window test):
- `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`
- `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`
- `test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`
- `test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`
- `test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`
Источник: `evidence/p0-release-integration-01/BASE-FAILURES.md` и
`evidence/shop-natural-purchase-01/checks/base-identical-failures.txt`.

## Watchdog targeted (2 failed)
BOM `U+FEFF` в неизменённом `services/image_stars_credits.py` ломает AST-скан
(документировано в `evidence/sys-watchdog-incident-reconcile-01/tests.md` и
`evidence/sys-vision-sweep-timeout-01/tests.md`):
- `tests/test_mca01_tx_task_supervisor_round1027.py::test_write_points_go_through_single_writer`
- `tests/test_mca01_tx_task_supervisor_round1027.py::test_no_nested_raw_lock_in_serialized_methods`

## JS full (20 failed)
Все 20 файлов входят в base failure list
`evidence/p0-release-integration-01/checks/base-js-tests.txt` (23 base failures);
candidate-only JS failures = 0. Список из `checks/js-all.txt`:
`asap8_w2_shell_mobile_nav_test.js`, `evol_cog_scene_test.js`,
`mca23_response_pipeline_test.js`, `mod_acl_ux_m4_review_fixes_test.js`,
`mod_acl_ux_m4a_w2b_history_test.js`, `round1020_ui_rework_test.js`,
`round1020_ui_test.js`, `round1021_ui_audit_test.js`,
`round1024_dossier_feed_test.js`, `round1024_nodeflow_test.js`,
`round1025_f5_models_test.js`, `round1025_f6_analytics_memory_test.js`,
`round1025_hotfix10_glass_geometry_bg_test.js`,
`round1025_hotfix7_shell_glass_heartbeat_test.js`,
`round1025_hotfix8_shell_aurora_test.js`,
`round1025_hotfix9_shell_flex_glass_aurora_test.js`,
`round1025_ia_routing_test.js`, `routing_test.js`,
`ur_f_inspector_step3_test.js`, `vue_mount_test.js`.

## Baseline environment notes
- Python 3.11 интерпретатор не подходит для `services/shop_moderation_intent.py`
  (approved 3.12 f-string); все проверки выполнены Python 3.12.16.
- `scripts/`/`tests/` broad suites могут закрывать leaked aiosqlite connections
  в teardown (pre-existing warning; не ошибка теста).
