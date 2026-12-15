# Base-identical failures

Сравнение проводилось против базы `4e3eee74f12f699126854d752602b107262f3a1d`
(production 2.58.350 + owner directives), извлечённой `git archive` в
`/tmp/opencode/p0-release-base` (disposable, удалена после проверки). Логи base
— `checks/base-*.txt`.

**Кандидат-специфичных падений: 0.** Все падения combined candidate либо
совпадают по node id с базой, либо известны как environment/archive-артефакты
(см. ниже); ни одно не относится к исправляемым контрактам P0.

## Совпадающие наборы

| Набор | Candidate | Base | Вывод |
|---|---|---|---|
| `tests/test_shop_*.py tests/test_moderation*.py` | 6 failed / 2585 passed | 6 failed / 2585 passed | те же 6 node id |
| `test_direct*.py test_rlr*.py test_smart_cache*.py test_smartmodule*.py ...` | 11 failed / 1000 passed | 11 failed / 995 passed | те же 11 node id; +5 новых passed-тестов P0D/P0D-edit |
| `test_status*.py test_webapp*.py test_llm*.py test_model_*.py test_embed*.py test_selfdiag*.py ...` | 109 failed / 2404 passed | 113 failed / 2400 passed | candidate-only = `[]`; base-only 4 — артефакт git-archive без `.git`/веточного контекста (`test_protected_optics_zero_diff` ×3, `test_health_javascript_map`) |
| Prompt contract (6 файлов) | 2 failed / 129 passed | 2 failed / 129 passed | те же 2 node id |
| `test_p0_embed_503_failover.py` | 3 failed / 16 passed | 3 failed / 16 passed | те же 3 node id |
| `test_direct_fallback_recompose_asap32.py` | 5 failed / 3 passed | 5 failed / 3 passed | те же 5 node id |
| P0C misc baseline node ids (6) | 6 failed | 6 failed | те же 6 node id |
| JS `tests/js/*.js` | 129 pass / 23 fail | 127 pass / 25 fail | candidate failures — подмножество base; candidate-only = 0; base-only 2 — артефакт копии без git |

## Точные списки известных падений

### P0C baseline (6 misc + 3 embed + 5 direct fallback)
- `tests/test_p0_llm_transport_258206.py::TestDefaults::test_readme_and_env_example_show_180_360`
- `tests/test_p0_llm_transport_258206.py::TestAdminContract::test_llm_guard_is_visible_policy_group`
- `tests/test_chat_keys.py::test_parallel_generate_usage_attributed_per_chat`
- `tests/test_p0_l1_model_switch.py::TestL1RouteContract::test_dedicated_key_never_crosses_endpoint`
- `tests/test_p0_l1_model_switch.py::TestL1Turn::test_dedicated_without_key_skips_leg_never_leaks_key`
- `tests/test_webapp_round1012_ui.py::TestCatalogDelta1012::test_counts`
- `tests/test_p0_embed_503_failover.py::test_all_legs_down_saves_text_only_then_recovers_backfill`
- `tests/test_p0_embed_503_failover.py::test_alternatives_unusable_text_only_without_repeated_primary_503`
- `tests/test_p0_embed_503_failover.py::test_group_probe_backfill_writes_vector_and_clears_group`
- `tests/test_direct_fallback_recompose_asap32.py::TestGenerateChatRecompose::test_chat_recomposed_under_fallback_budget_tools_kept`
- `...::test_chat_no_adapter_primary_sized_payload_fallback`
- `...::test_chat_adapter_failure_loud_oversized_diagnostic`
- `...::TestGenerateStrengthenedDiagnostics::test_generate_adapter_error_loud_and_payload_intact`
- `...::test_generate_adapter_invalid_shape_loud`

### Broad shop/moderation (те же 6)
- `tests/test_shop_natural_personality_group_2026_12_15.py::test_visual_window_expiry_keeps_draft_and_plain_answer_continues`
- `tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`
- `tests/test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`
- `tests/test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`
- `tests/test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`
- `tests/test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`

### Broad direct/RLR (те же 11)
- 5 из `test_direct_fallback_recompose_asap32.py` (выше)
- `tests/test_direct_context_scenarios_asap3.py::TestStaleSummary::test_lag400_middle_topk_under_pressure`
- `tests/test_direct_l1_l1d_contract.py::test_canon_schema_has_delivery_fields`
- `tests/test_direct_l1_l1d_contract.py::test_migration_ladder_leads_prod_109_to_new_canon`
- `tests/test_rlr_acceptance_rows.py::test_r0815_provider_fallback_same_stage_protected_blocks`
- `tests/test_rlr_dcs_postprocess.py::test_table_and_list_delivered_without_new_generation[...]`
- `tests/test_rlr_negative_matrix.py::test_search_unavailable_honest_evidence_and_no_sentence_dropped`

### Prompt contract (те же 2)
- `tests/test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
- `tests/test_p0_prompts_core.py::test_factory_fingerprint_and_labels_after_p0_changes`

Полные списки broad-LLM (109) и base (113) — в
`checks/broad-llm-status-web.txt` и `checks/base-broad-llm-status-web.txt`;
machine-check diff: `candidate-only = []`.
