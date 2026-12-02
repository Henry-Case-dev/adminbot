# Сборка 2.58.295 — shop enablement + финальные пины 695, evidence policy source-first

**Дата:** 02.12.2026
**Ветка:** `release-2-58-295`
**База (deployed 2.58.294):** `8649885242bb0c14ace74ef5bb09c499a94a9d35` (tree `74f15f4d3d806f7c3c51a19a045c0aeda6b81445`, schema v53)
**Product commit:** `47d399e2257c8e152bd80a901960d116de2223a0` (tree `5642488029f9328a74019ae98faad2b5d94d74c2`)
**Worktree:** housekeeping-путь `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-295` (зарегистрирован)
**Отчёт:** docs-only, этот файл не входит в product commit.

## 1. Кандидаты

| # | Кандидат | Tree | Ревью | База диффа | Product diff |
|---|---|---|---|---|---|
| 1 | `6976625bc4799f9fa7af17498a776fbe74656c8f` (цепочка `864988524` → `2e75ff125` → `6976625bc`) | `7fc9ba476e986a4f0535f2d5dfb0456dc4167da8` | enablement `2e75ff125` — `e21415cdd`, r1 `plans/reports/shop-enablement-review-r1.md` (APPROVED_FOR_RELEASE_PREPARATION) | `864988524` | 74 файла |
| 2 | `c4ec66433de82e9484a566105b3d9db18ff0b929` | `ba1caa5fafd2b6e7a9d4de6714e0518976ede753` | `4e93be9d7`, r1 `plans/reports/evidence-policy-source-first-review-r1.md` (APPROVED_FOR_RELEASE_PREPARATION) | `864988524` | 6 файлов |

Диф кандидата 1 считался от `864988524` (эффективная база), а не от `2e75ff125`: оба слоя — enablement `2e75ff125` и финальный sweep `6976625bc` — входят ровно один раз. `32487c1a8` (пин 692) **не применялся**: он перекрыт `6976625bc`.

Review/assembly-коммиты кандидатов не применялись; `plans/reports/*` в product commit отсутствует.

## 2. Union proof

Метод: точные blob'ы кандидатов перенесены на release-базу (`git checkout <candidate> -- <paths>`), затем сверены индексные blob'ы.

- Файлов кандидата 1: **74**; кандидата 2: **6**; пересечение: **0**.
- `git rev-parse :<path>` == `git rev-parse <candidate>:<path>` для всех **80** путей на этапе переноса: **0 расхождений**. После bump единственное отличие — `plans/docs/param-registry-round1025.meta.md`: его pre-bump blob равен кандидату, а product blob отличается только литералом версии (`2.58.294` → `2.58.295`, раздел 3).
- Staged-набор = ровно union (80) + 4 version-only файла = **84**; посторонних путей нет.
- Пересекающихся файлов нет, поэтому hunk-декомпозиция не требуется: каждый файл целиком принадлежит одному кандидату.

### 2.1 Файлы кандидата 1 (74)

```
.env.example
bot.py
plans/docs/param-registry-round1025.meta.md
plans/docs/param-registry-round1025.tsv
plans/docs/screen-map-round1025.md
services/config_cache.py
services/output_projection.py
services/param_catalog.py
services/shop_catalog.py
services/shop_context.py
tests/fixtures/round1025/catalog_baseline.json
tests/fixtures/round1025/f8_baseline.json
tests/js/shop_ui_test.js
tests/test_budget_data_repair_round1024.py
tests/test_budget_global_toggle_round1024.py
tests/test_budget_guardrails_round1024.py
tests/test_budget_settings_round1019.py
tests/test_cfg02a_image_quota_ui.py
tests/test_cfg03_param_audit.py
tests/test_decision_making_round1026.py
tests/test_frontend_tab_mapping.py
tests/test_help_guide_round1014.py
tests/test_ia_inventory_round1025.py
tests/test_image_context_memory_round1026.py
tests/test_mca10a_random_source_block_c_round1037.py
tests/test_mca10b_random_applications_block_d_round1041.py
tests/test_mca17c_invariants_round1047.py
tests/test_mca19_block_f_round1043.py
tests/test_memory_lookup_round1026.py
tests/test_param_catalog.py
tests/test_round1025_f8_registry.py
tests/test_round106_ia_smoke.py
tests/test_self_reflection_provider_round1014.py
tests/test_settings_persistence_round1014.py
tests/test_shop_core.py
tests/test_shop_enablement.py
tests/test_shop_web.py
tests/test_summary_asap21_prefilter_removal.py
tests/test_summary_asap2_miniapp_round1027.py
tests/test_summary_deploy_round1026.py
tests/test_summary_fact_package.py
tests/test_summary_l1_clusterizer.py
tests/test_summary_l2_writer.py
tests/test_summary_logging_runid.py
tests/test_summary_publish_integration_round1026.py
tests/test_summary_test_run.py
tests/test_telegram_reactions_round1026.py
tests/test_tool_chains_round1026.py
tests/test_tool_coordinator_round1026.py
tests/test_ui_verbilizer_tabs_round1023.py
tests/test_unified_image_request_round1026.py
tests/test_webapp_access_matrix_read.py
tests/test_webapp_api.py
tests/test_webapp_f11_round1025.py
tests/test_webapp_f4_round1025.py
tests/test_webapp_f5_round1025.py
tests/test_webapp_f7_round1025.py
tests/test_webapp_f9_round1025.py
tests/test_webapp_hotfix10_round1025.py
tests/test_webapp_hotfix7_round1025.py
tests/test_webapp_hotfix8_round1025.py
tests/test_webapp_hotfix9_round1025.py
tests/test_webapp_parity_smoke.py
tests/test_webapp_round1010_ui.py
tests/test_webapp_round1011_ui.py
tests/test_webapp_round1012_ui.py
tests/test_webapp_round1013_ui.py
tests/test_webapp_round1014_ui.py
tests/test_webapp_round1020_ui.py
tests/test_webapp_round1026_polygon.py
tests/test_webapp_round109_ui.py
web/api/shop.py
web/app.js
web/index.html
```

### 2.2 Файлы кандидата 2 (6)

```
services/direct_chat_service.py
services/direct_execution.py
services/evidence_policy.py
tests/test_direct_execution_image_edit_derivation.py
tests/test_evol_source_reader.py
tests/test_source_reader_evidence_policy.py
```

### 2.3 Точечные проверки

- `web/api/shop.py`, `web/app.js`, `web/index.html` — blob'ы равны кандидату 1 (`65beaae99` / `161c9a010` / `9bc9aacb9`); других web-изменений нет.
- `services/database.py` — blob `0a90f083e5abb7b539560a068e9393153ed7972c` идентичен базе; миграционная цепочка не менялась.
- `prompts/`, `media/`, `requirements*` — 0 изменённых файлов.
- `config/settings.py` — только литерал версии (раздел 3); `.env.example` — только комментарий к `SHOP_PAYLOAD_SECRET` (текст fail-closed), значений не меняет.

## 3. Версия 2.58.295

Метод: `bytes.replace(b"2.58.294", b"2.58.295")` по 5 файлам; предварительно проверено отсутствие `2.58.295` в них.

| Файл | Вхождений | Pre-bump blob | Post-bump blob | Обратная замена == pre-bump |
|---|---|---|---|---|
| `config/settings.py` | 1 | `35d975a6fa3128606766b84e607c41082a1f27c5` | `a00dfe31328fe42511e77a0cb547e9d1bdeea007` | да |
| `plans/docs/param-registry-round1025.meta.md` | 1 | `e86c2e10fb1c49ac3330507637ed0db3ded8ba9a` | `6ccd8132a0c105f73e41f485e066e59f8de8fcb5` | да |
| `tests/test_q07_field_stats.py` | 3 | `8577a0991269312a05cf039b15979865acb207a8` | `669309e7c1ff37892950cad57a810dbf773f2ece` | да |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 | `05c20dee180dd628650e0a1a1c62ae3e768f568f` | `139a2a992e8300030713c0a47c5ba49105ed2b26` | да |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 | `4dbf13fdbaebacec9ceeb1286a82cabf07c9940b` | `776e341b0c1b45e65a34af705199e402777f42c8` | да |

Итого **5 файлов / 9 вхождений**; diff по ним — 9 удалённых / 9 добавленных строк. Pre-bump blob'ы равны blob'ам базы/кандидата 1, т.е. обратная замена восстанавливает каждый pre-bump blob побайтово. Исторические версии в evidence/отчётах не переписывались.

## 4. Миграция

Миграции в релизе **нет**. `services/database.py` и вся migration-цепочка байт-идентичны `864988524`; v53 уже задеплоена, v54 в релиз не входит. Файлов с `migration|database|schema` в product diff нет.

## 5. Тесты

Python 3.12, pytest 9.1.1; база — отдельный checkout `864988524` (`WorkspaceData/temp`-аналог, удаляется после сборки).

| Набор | Release | База | Новые падения |
|---|---|---|---|
| Shop: `test_shop_core`, `test_shop_durable`, `test_shop_ui_backend`, `test_shop_image_effect`, `test_shop_enablement`, `test_shop_union_grants`, `test_shop_web` | **208 passed, 0 failed** | 196 passed, 0 failed | нет; +12 тестов enablement |
| Evidence/reader/direct: `test_source_reader_evidence_policy`, `test_evol_source_reader`, `test_direct_execution_image_edit_derivation`, `test_source_reader_{canonical_self_resolution,diagnostic_egress,turn_resolution}`, `test_smart_{c1_source_reader_limits,corrective_source_reader}`, 14 × `test_direct_*` | **644 passed, 7 failed** | 630 passed, 7 failed | нет; +14 тестов нового файла |
| Action-runtime + tool_router (6 × `test_action_runtime_*.py` + `test_tool_router`) | **223 passed, 0 failed** | 223 passed, 0 failed | нет |
| Params/menu/JS/registry: `test_param_catalog`, `test_cfg03_param_audit`, `test_frontend_tab_mapping`, `test_budget_*`, `test_webapp_js_unit`, `test_menu`, `test_round1025_f8_registry`, `test_ia_inventory_round1025`, ~45 webapp/summary/tool-пинов | **1852 passed, 61 failed** | 1788 passed, 125 failed | **нет**; 64 base-only падений (пины 676) исправлены sweep'ом |

**Предсуществующие падения (все 61 существуют на базе, name-for-name):**

1. 10 × `test_summary_l1_clusterizer` (stub-LLM/лог-контракты).
2. 13 × `test_webapp_js_unit` (routing/round1021/1024/1025/ur-f JS-юниты).
3. 3 × `test_frontend_tab_mapping`, 2 × `test_cfg03_param_audit`, 4 × `test_budget_guardrails_round1024`, 3 × `test_budget_global_toggle_round1024`, 1 × `test_budget_data_repair_round1024`.
4. Снапшоты/зеркала: 4 × `test_webapp_f4_round1025`, 1 × `test_webapp_f5/f7/f9_round1025`, 12 × `test_webapp_round10{10,11,14,20}_ui`/`round109_ui`, 1 × `test_webapp_round1026_polygon`.
5. 3 × `test_round106_ia_smoke` (youtube-гейт/11 модулей/access windows), 1 × `test_ia_inventory_round1025`, 1 × `test_mca19_block_f_round1043`, 1 × `test_settings_persistence_round1014` (RAG cap).

База дополнительно красная на 8 × `test_round1025_f8_registry` и 56 пин-тестах (REGISTRY 676); на релизе они зелёные (`695`). Итог: **0 новых падений**, 64 base-only падения устранены sweep'ом.

### 5.1 Evidence/direct — точный список 7 base-red (идентичен базе)

`test_direct_context_scenarios_asap3::TestStaleSummary::test_lag400_middle_topk_under_pressure`; 5 × `test_direct_fallback_recompose_asap32` (`test_chat_recomposed_under_fallback_budget_tools_kept`, `test_chat_no_adapter_primary_sized_payload_fallback`, `test_chat_adapter_failure_loud_oversized_diagnostic`, `test_generate_adapter_error_loud_and_payload_intact`, `test_generate_adapter_invalid_shape_loud`); `test_direct_l1_corrective_r1::test_build_l1_context_bot_replies_caps_and_limit`.

## 6. Статические и контрактные проверки

- `python tools/gen_param_registry_round1025.py --check` → **CHECK OK: реестр 695 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны**.
- F8 baseline: `test_round1025_f8_registry` — зелёный (0 падений), fixtures соответствуют сгенерированным значениям (`catalog_baseline.json`, `f8_baseline.json` регенерированы кандидатом).
- `python -m compileall -q bot.py handlers services web tests` → OK.
- `python -m tests.routes_contract --check` → **CHECK OK** для `routes_contract.json` и `shop_routes_contract.json`.
- Node: `node tests/js/shop_ui_test.js` → **SHOP-UI-OK**.
- `git diff --check 864988524 HEAD` → **exit 2**, единственное замечание: `tests/test_shop_enablement.py:453: new blank line at EOF`. Файл побайтово равен blob'у одобренного кандидата 1 (`new blank line at EOF` унаследован, не внесён сборкой); исправление нарушило бы требование byte-identity, поэтому оставлено как есть. Функционального влияния нет.

## 7. Откат

- Код: **`864988524`** (deployed 2.58.294) либо **`c78a7303c`** — docs-коммит поверх `864988524`, чей tree `518095cd` отличается от `74f15f4d` только двумя `plans/reports/*`; код у него идентичен 2.58.294.
- БД: откат не требуется — миграций нет, v53 уже задеплоена, v54 не входит; данные/настройки/секреты не меняются.

## 8. Готовность

Product commit `47d399e` (tree `564248802`) собран из двух одобренных кандидатов; union доказан побайтово, пересечений нет; версия 2.58.295 с обратимой заменой; миграций нет; все заявленные наборы без новых падений (61 оставшееся падение совпадает с базой по именам). **Готово к независимому assembly review.** Push и deploy не выполнялись; queue/checkpoint не редактировались.
