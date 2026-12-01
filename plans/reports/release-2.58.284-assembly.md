# Release 2.58.284 — mechanical assembly (LP-12-B + version bump)

**Тип:** механическая сборка релиза (перенос одобренной ветки LP-12-B + version-only bump).
**Worktree:** `WorkspaceData/worktrees/.../release-2-58-284-lp12b-537b06dfacf3-645c9499`, ветка `release/2.58.284`.
**Дата:** 2026-12-01. Push/deploy не выполнялись; `plans/progress_scope.json` и `plans/workflow_state.md` не изменялись.

## Кандидат

| Поле | Значение |
|---|---|
| Base (production 2.58.283) | `307ec25354357c8e000f79caa5f242596db0cf8f` (tree `88e1cb5ccd75ae81fac7e7ada5020ea921f59d65`) |
| Источник — продукт | `e77f9b23bc812845131af98b3fbc1af35162b557` (84 файла, +1610/−329) |
| Источник — evidence | `d0df53cdbc0ca29da914df87322023718a144f00` (1 файл, +118) |
| Источник — corrective F1 | `f10878d5a341ea20f909089cd5ede5ae2725b3f2` (19 файлов, +164/−99) |
| Cherry-pick продукта | `98e3aa3e85c5be01dbfc4385486a6eeccc444ccb` |
| Cherry-pick evidence | `0ca56ad2a82ea3c3e26a824958ec1aff5cbefed2` |
| Cherry-pick corrective | `692f82f60372904e8a0412c4f526e19346f0caa0` |
| Version-only commit | `045052e963f80050498bb312258279bcbd439337` |
| Whitespace-only fix | `0bcf81d258b15051c25af9aa374a37de30fff91b` (1 файл, 1 удаление — хвостовая пустая строка) |
| Кандидат (release HEAD до этого отчёта) | `0bcf81d258b15051c25af9aa374a37de30fff91b` |
| Tree кандидата | `08af58d1b9332d41e3da985c88779f1c92be5d46` |

Перенос `307ec2535..f10878d5a` (ровно 3 линейных коммита) применился чисто: без конфликтов, без ручных правок, порядок коммитов сохранён.

## Идентичность переноса

`git diff --binary 307ec2535 98e3aa3e8` **байт-идентичен** `git diff --binary 307ec2535 e77f9b23b`:

- SHA-256: `1dc400c340171b237e8f9c963dfa96ac52bfc104ed2d7e1e0461d978a0a56571` (оба diff: 224 607 байт);
- 84 blob SHA совпадают: карта «путь + blob» ref/candidate идентична (`fc /b` exit 0), SHA-256 карты `02466305c5eb36895a78b73561963b0e3a4d2fb288fc6f543de4a5019d0af126`.

`git diff --binary e77f9b23b d0df53cdb` **байт-идентичен** `git diff --binary 98e3aa3e8 0ca56ad2a`:

- SHA-256: `7b1f37c20726981d8c3d5276b20573a0dd6eb071ecefcabdec04fdb0e263175f` (10 577 байт).

`git diff --binary d0df53cdb f10878d5a` **байт-идентичен** `git diff --binary 0ca56ad2a 692f82f60`:

- SHA-256: `53cdf8c00d6f03c8bfc8f8e4131f9362376628efa6e5080600f1f03c6d9f4944` (43 113 байт);
- 19 blob SHA совпадают: карта ref/candidate идентична (`fc /b` exit 0), SHA-256 карты `2ed1bb2e249922433227b25673f5935cbac0a3bed03076429c075a66785ceb95`.

Полный diff сборки `307ec2535..045052e96`: SHA-256 `4c247fe2cea226c5c82bb516c399ca0fe8c553cbd150df4a0f5456aeecaf853e`, 437 409 байт. Поверх него — только whitespace-коммит `0bcf81d25` (одна удалённая пустая строка) и этот отчёт.

**Единственное сознательное расхождение с одобренным tip:** evidence-документ `lp-12-b-candidate.md` в кандидате — это blob `f10878d5a` минус ровно один завершающий байт `0A` (12 334 → 12 333 байт, префикс совпадает побайтово). Продуктовые и тестовые blob не тронуты: повторная проверка после фикса даёт те же SHA-256 (`1dc400c3…a056571` для продукта, `53cdf8c0…6d9f4944` для corrective) и `fc /b` exit 0.

## Изменения версии 2.58.283 -> 2.58.284

Отдельный commit `045052e96`, 5 файлов / 9 вхождений (те же поверхности, что у `307ec2535`):

| Файл | Вхождений |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION = "2.58.283"`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`APP_VERSION`) |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Word-level diff (`--word-diff=porcelain -U0`) содержит ровно 9 удалённых и 9 добавленных токенов, все — литерал версии (`"2.58.283"` → `"2.58.284"` и его варианты в бэктиках/круглых скобках/с запятой). Иных изменений нет. `HEAD (short)` в `.meta.md` намеренно не менялся — как во всех предыдущих bump-коммитах.

Patch version-commit: SHA-256 `88bae0c7efd7a19f23acf68c30511069d857431b4ed789c27691e1ede6b0ac90`, git blob SHA-1 `e23cd8915a92281f3cde7a1b6ea7b9cf614f717d`.

## Полная identity `git diff --name-status 307ec2535 HEAD`

Ровно 104 пути. Арифметика: 84 продуктовых + 16 новых путей corrective (19 минус 3 test-файла, уже входящих в продуктовые: `test_cfg03_param_audit.py`, `test_post_asap5_w2_tech_reasoning.py`, `test_prompt_migrations.py`) + 4 version-only файла (`config/settings.py`, `tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`; пятый version-файл `plans/docs/param-registry-round1025.meta.md` уже входит в продуктовые 84). Лишних путей нет:

- 101 `M`, 3 `A`;
- 87 `tests/*` (71 из продуктового коммита + 18 из corrective − 2 общих), 17 не-тестовых.

Не-тестовые пути:

```
M  config/settings.py
M  plans/docs/param-registry-round1025.meta.md
M  plans/docs/param-registry-round1025.tsv
M  plans/docs/screen-map-round1025.md
A  plans/features/epic-living-personality/evidence/lp-12-b-candidate.md
M  services/capability_registry.py
M  services/chat_prompts.py
M  services/config_cache.py
M  services/direct_capabilities.py
M  services/param_catalog.py
M  services/prompt_migrations.py
M  services/prompt_registry.py
A  services/social_sources/gates.py
M  services/tool_router.py
M  services/tool_schemas.py
M  tools/ui_mod_acl_m4b2_status_e2e.py
M  tools/ui_mod_acl_m4b3_status_e2e.py
```

Этот отчёт — 105-й путь (единственный файл, добавленный сверх переноса).

## Проверки

venv `C:\Code\Python\adminbot\.venv`.

| Проверка | Результат |
|---|---|
| `pytest -q tests/test_lp12b_social_selection.py` | **18 passed** (5.83 s) |
| A9-набор + LP-12-B (9 файлов: `test_tool_schemas`, `test_direct_l1_l1d_contract`, `test_asap_speech_r3b_canon`, `test_post_asap5_w2_tech_reasoning`, `test_prompt_migrations`, `test_soul1_capability_registry`, `test_ur_search_first`, `test_lp11c_topic_consumers`, `test_lp12b_social_selection`) | **169 passed** (13.18 s) |
| 71 изменённый test-файл на кандидате | **65 failed, 2260 passed** (142.9 s) |
| те же 70 файлов на базе `307ec2535` | **113 failed, 2194 passed** (142.5 s) |
| сравнение множеств падений (candidate vs base) | **новых 0**, закрыто **48** |
| F1-поверхность: 15 файлов из таблицы ревью F1 на кандидате | 9 failed / 356 passed — **все 9 id идентичны базе**; на базе те же 6 файлов дают 14 failed (закрыто 5) |
| `tests/test_cfg03_param_audit.py` | кандидат 2 failed / 15 passed; база 3 failed / 14 passed (закрыт `TestPins::test_counts_and_artifacts`) |
| `python tools/gen_param_registry_round1025.py --check` | `CHECK OK: реестр 676 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`, EXIT 0 |
| `python -m compileall -q <100 изменённых .py>` | EXIT 0 |
| runtime `APP_VERSION` / счётчики каталога | `2.58.284`; REGISTRY **676** / GROUPS **123** / `_TAB_BY_GROUP` **121** / TAB_RULES **23** |
| `git diff --check 307ec2535 98e3aa3e8` (продукт) | EXIT 0 |
| `git diff --check 692f82f60 045052e96` (bump) | EXIT 0 |
| `git diff --check 307ec2535 HEAD` (после whitespace-фикса) | **EXIT 0** |

## Предсуществующие падения (65) и сравнение с базой

Все 65 падений присутствуют на базе `307ec2535` побайтово теми же id (`set(candidate) − set(base) = 0`). Группировка по файлам:

```
test_summary_l1_clusterizer.py 10 | test_asap5_integration_w3.py 8 | test_round106_ia_smoke.py 4
test_webapp_round1020_ui.py 4 | test_webapp_f4_round1025.py 4 | test_budget_guardrails_round1024.py 4
test_mca20_integration_round1045.py 3 | test_budget_global_toggle_round1024.py 3 | test_checkup_contract.py 3
test_frontend_tab_mapping.py 3 | test_webapp_round1014_ui.py 3 | test_webapp_round1010_ui.py 3
test_tool_download_quality_round1017.py 2 | test_cfg03_param_audit.py 2 | test_mca10b_random_applications_block_d_round1041.py 2
test_mca19_block_f_round1043.py 1 | test_webapp_round1011_ui.py 1 | test_budget_data_repair_round1024.py 1
test_webapp_f5_round1025.py 1 | test_settings_persistence_round1014.py 1 | test_webapp_parity_smoke.py 1
test_webapp_f7_round1025.py 1
```

48 закрытых id — устаревшие счётчики каталога/реестра, которые продуктовый коммит привёл в актуальное состояние (676/123/121/23):

```
tests/test_budget_data_repair_round1024.py::TestFlagBoundary::test_delta_catalog_zero
tests/test_budget_global_toggle_round1024.py::TestCatalog::test_counts
tests/test_budget_guardrails_round1024.py::TestCatalogPins::test_registry_counts_pinned
tests/test_budget_guardrails_round1024.py::TestDeltaZeroGuard::test_catalog_counts_unchanged_by_guardrails
tests/test_budget_settings_round1019.py::TestCatalogDeltaF3::test_counts
tests/test_cfg02a_image_quota_ui.py::TestCfg02aCatalogAndUiContract::test_catalog_artifacts_untouched
tests/test_cfg03_param_audit.py::TestPins::test_counts_and_artifacts
tests/test_decision_making_round1026.py::TestBounds::test_counts_sanctioned
tests/test_frontend_tab_mapping.py::TestTabMappingAudit::test_mapped_and_counts
tests/test_help_guide_round1014.py::TestCatalogDelta::test_counts
tests/test_image_context_memory_round1026.py::TestFlagsAndCanon::test_catalog_counts_unchanged
tests/test_mca10a_random_source_block_c_round1037.py::TestCatalogContract::test_counts_sanctioned_delta
tests/test_mca17c_invariants_round1047.py::test_no_ddl_catalog_ks_tools_delta
tests/test_mca19_block_f_round1043.py::test_catalog_counts_sanctioned
tests/test_memory_lookup_round1026.py::TestContract::test_kill_switch_not_in_catalog
tests/test_round106_ia_smoke.py::TestCatalogInvariant106::test_counts
tests/test_self_reflection_provider_round1014.py::TestCatalogAndSettingsF8::test_catalog_delta_plus_four
tests/test_settings_persistence_round1014.py::TestCatalogInvariant::test_counts_unchanged
tests/test_summary_asap2_miniapp_round1027.py::test_t3960_tab_rules_mod_summary_covers_new_groups
tests/test_summary_asap21_prefilter_removal.py::test_catalog_summary_filter_keys_removed
tests/test_summary_deploy_round1026.py::TestBounds::test_catalog_delta_zero
tests/test_summary_fact_package.py::TestLivePathInvariants::test_catalog_zero_delta
tests/test_summary_l1_clusterizer.py::TestCanon::test_catalog_delta_sanctioned
tests/test_summary_l2_writer.py::TestCanon::test_catalog_delta_sanctioned
tests/test_summary_logging_runid.py::TestInvariants::test_catalog_zero_delta
tests/test_summary_publish_integration_round1026.py::TestBoundaries::test_catalog_zero_delta
tests/test_summary_test_run.py::test_catalog_zero_delta
tests/test_telegram_reactions_round1026.py::TestBoundaries::test_counts_unchanged
tests/test_tool_chains_round1026.py::TestR17AndBoundaries::test_catalog_counts_unchanged
tests/test_tool_coordinator_round1026.py::TestBounds::test_version_and_catalog
tests/test_ui_verbilizer_tabs_round1023.py::TestCatalogDelta::test_counts
tests/test_unified_image_request_round1026.py::TestBoundsA3::test_catalog_counts_unchanged
tests/test_webapp_access_matrix_read.py::TestStrictMatrix::test_global_admin_with_pool_gets_622
tests/test_webapp_f11_round1025.py::TestD6Invariants::test_catalog_delta_zero
tests/test_webapp_f4_round1025.py::test_catalog_delta_zero
tests/test_webapp_f5_round1025.py::test_catalog_delta_zero
tests/test_webapp_f7_round1025.py::TestInvariants::test_catalog_delta_zero
tests/test_webapp_hotfix10_round1025.py::TestVersionAndInvariants::test_catalog_invariants
tests/test_webapp_hotfix7_round1025.py::TestAreaD_FlagsAcceptance::test_catalog_invariants
tests/test_webapp_hotfix8_round1025.py::TestFlagsAcceptance::test_catalog_invariants
tests/test_webapp_hotfix9_round1025.py::TestFlagsAcceptance::test_catalog_invariants
tests/test_webapp_round1010_ui.py::TestCatalog1010::test_counts
tests/test_webapp_round1011_ui.py::TestCatalogDelta1011::test_counts_unchanged
tests/test_webapp_round1012_ui.py::TestCatalogDelta1012::test_counts
tests/test_webapp_round1013_ui.py::TestCatalogDelta1013::test_counts
tests/test_webapp_round1014_ui.py::TestCatalogInvariant::test_counts_unchanged
tests/test_webapp_round1020_ui.py::TestHumanReadableLabels::test_counters_not_grown
tests/test_webapp_round1026_polygon.py::TestFlagsAndInvariants::test_catalog_invariants
```

## Честные пробелы

- **`git diff --check` — EXIT 0 после отдельного whitespace-фикса.** Изначально диапазон давал EXIT 2 из-за унаследованного от одобренного corrective замечания `lp-12-b-candidate.md:149: new blank line at EOF`. Оно снято коммитом `0bcf81d25` (`docs(evidence): drop trailing blank line`), который удаляет ровно один завершающий байт `0A` в evidence-документе. Продуктовые/тестовые blob не менялись, patch-идентичность переноса и corrective перепроверена (те же SHA-256). Это единственное расхождение с tip `f10878d5a`; markdown-документ, не продуктовый код.
- **Полный `pytest tests` не прогонялся** (как и в кандидате: сборка содержит долгие/сетевые pre-existing кейсы). Покрытие — A9 + LP-12-B, 71 изменённый файл, F1-поверхность и прямое сравнение множеств падений с базой.
- **Точный список 23 ранее новых test-id не воспроизводился заново**: перечень 47 prompt/registry-файлов, по которому ревью измеряло «21 + 2», в evidence не зафиксирован. Вместо этого прогнаны все 18 файлов, затронутых corrective F1: новых падений нет, 9 оставшихся красных побайтово совпадают с базой, фактические пины корректны (active canon `8e6536a6226d`, `FACTORY_SET_SHA256_12 = 25c48d093c8e`, метка `l1-planner-social-selection`, registry 676/123/121/23 — подтверждено зелёными тестами этих файлов и `--check`).
- **Live-проба 2ch не запускалась** (A8: optional, без сети). Сетевых вызовов в прогонах не было.
- **Визуальная проверка не требуется для этого переноса**: LP-12-B не меняет `web/**`/UI-файлы; новая секция настроек рендерится существующим data-driven каталогом, UI-карточки — LP-12-C.
- **Deploy/effective-state не проверялись** (вне назначения задачи; за DevOps).
- Временный base-worktree `WorkspaceData/worktrees/.../release-2-58-284-base-check-...` (detached `307ec2535`, пустой) создавался только для сравнения падений и после проверок удалён штатным `git worktree remove` (без `--force`); регистрация очищена, остатков нет.
