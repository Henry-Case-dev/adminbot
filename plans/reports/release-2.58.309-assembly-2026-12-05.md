# Release 2.58.309 — assembly

**Дата:** 2026-12-05
**Ветка:** `release-2-58-309`
**Рабочая копия:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\EPIC-LIVING-PERSONALITY-2ef6a0d1792c-1148a392`
**База:** `9c4caa67e` (2.58.308, production-frozen line)
**Статус сборки:** собрано 7 одобренных кандидатов; версия `2.58.309` (version-step `0a00e6025`); **деплой, рестарт, push и live-проверки НЕ выполнялись.**

## 1. Коммиты

Все кандидаты — потомки базы `9c4caa67e`; каждый влит real-merge (`--no-ff`), по одному merge-коммиту на кандидата.

| # | Единица | Кандидат | Review | Merge-коммит | Родители merge |
|---|---|---|---|---|---|
| 1 | LP-VOTING-POLICY-01 | `97f26f163` | `0232408d3` | `1e9d5d1bd` | `9c4caa67e` + `97f26f163` |
| 2 | LP-VOTING-PROFILE-01 | `07b14ebbd` | `988074697` | `88bf03e69` | `1e9d5d1bd` + `07b14ebbd` |
| 3 | MODEL-PROBE-ALIAS-01 | `1549c7f9d` | `8a75320c8` | `48f8935eb` | `88bf03e69` + `1549c7f9d` |
| 4 | IMG-SIM-01 | `358780ba` | `54a32e1f` | `bae5d6fe9` | `48f8935eb` + `358780ba` |
| 5 | IMG-ERROR-CLASS-01 | `3b2d7974` | `692fefbf` | `c17a10ceb` | `bae5d6fe9` + `3b2d7974` |
| 6 | LP-PLAN-INTERVAL-FORM-01 | `773c9053` | `7fe48409` | `535b294c0` | `c17a10ceb` + `773c9053` |
| 7 | SHOP-PREVIEW-TERM-01 | `483b8947` | `4bc05348` | `28e74307d` | `535b294c0` + `483b8947` |

**Merge tip до отчёта:** `28e74307d` (отчётный коммит добавляется поверх).
Содержимое кандидатов не переписывалось: merge-родитель каждого коммита — ровно одобренный tip.

Осознанно **не включены** (отдельный follow-up релиз): request-kind, notify, reaction и budget-фиксы.

## 2. Prompt seal / counts — один честный пересчёт

Печати сняты с фактического merged registry (`services/prompt_registry.py`), не переписаны руками.

| Проверка | Значение |
|---|---|
| `FACTORY_SET_SHA256_12` | `7e7936b59928` |
| `factory_set_fingerprint()` | `7e7936b59928` (совпадает) |
| `seal_integrity()` | `{}` |
| blocks | **122** |
| with factory text | **121** |
| `FACTORY_REVISION_SEALS` | **121** |
| `FACTORY_REVISION_LABELS` | **109** |
| blocks with `pg_key` | **43** (42 уникальных ключа; `character.core` — документ из двух блоков-полей) |
| code-only blocks (без `pg_key`) | **79** |

Новые/изменённые печати merged-набора:

| Блок | (label, seal) |
|---|---|
| `shop.vote_policy` | `('shop-vote-policy-01', '0a1ea8cff5af')` |
| `shop.task_plan` | `('shop-task-plan-06', '3602b697b418')` |
| `message.image_failure.payment_required` | `('', 'f3ca0640a55f')` |
| `message.image_failure.authorization` | `('', '955e0bdcc68c')` |
| `message.image_failure.rate_limited` | `('', '527f0ef27e01')` |

**Как получен пин (доказательство, что не подогнан):**

- Каждый кандидат приходил со своим промежуточным пином (`fea0d773b465` у LP-VOTING-POLICY-01, `ee1e0cea368b` у IMG-ERROR-CLASS-01, `f1aabfd7a88b` у LP-PLAN-INTERVAL-FORM-01). Ни один из них не использован как финальный.
- После вливания всех prompt-меняющих единиц `factory_set_fingerprint()` вычислен из merged registry: `7e7936b59928`; это же значение записано в константу **один раз**.
- Литepалы в `tests/test_expression_isolation_followup.py` и `tests/test_p0_prompts_core.py`, а также счётчики `tests/test_prompt_field_audit.py` приведены к фактически вычисленным значениям; `seal_integrity() == {}`.
- Единственный пересчёт пина и сопутствующая правка count-пинов находятся в merge-коммите `535b294c0` (конфликт-резолюция LP-PLAN-INTERVAL-FORM-01). Синхронизация §2/§5 `docs/prompt-versioning-contract.md` — в `28e74307d`.
- EVOL-018 grep-аудит merged-дерева: **373 файла / 87 кандидатов / 2 allowlist / 85 закрыто / 0 вне реестра**.

## 3. Конфликты и их разрешение

1. **`c17a10ceb` (IMG-ERROR-CLASS-01):** конфликт в `services/prompt_registry.py` — только константа `FACTORY_SET_SHA256_12` (`fea0d773b465` из HEAD vs `ee1e0cea368b` кандидата). Добавления блоков/печатей/меток IMG-ERROR-CLASS-01 слились автоматически. Резолюция объединила оба набора, пин оставлен промежуточным до единого пересчёта.
2. **`535b294c0` (LP-PLAN-INTERVAL-FORM-01):**
   - `services/prompt_registry.py`, 3 участка: метка `shop.task_plan`, пара `(label, seal)`, константа набора. Резолюция: `shop-task-plan-06` + сохранённый `shop.vote_policy`; затем **один** пересчёт `7e7936b59928`.
   - `tests/test_expression_isolation_followup.py` и `tests/test_p0_prompts_core.py`: конфликт литерала пина — сведены к вычисленному `7e7936b59928`.
   - `tests/test_prompt_field_audit.py`: авто-мерж дал частичные счётчики IMG-ERROR-CLASS-01 (`121/120/120/108/43/78`); приведены к merged-набору (`122/121/121/109/43/79`).
   - `tests/test_evol018_prompt_audit.py`: файловый пин `371` → фактических `373` (три новых service-модуля).

Никакой конфликт не разрешён отбрасыванием одобренного поведения.

## 4. Тесты

Питон проекта: `.venv` основного checkout; запуск из release-worktree с `PYTHONPATH` на него.

### Targeted (merged set)

| Набор | Результат |
|---|---|
| Prompt registry/audit: `test_evol018_prompt_audit`, `test_prompt_field_audit`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_prompt_versioning_enforcement`, `test_soul1_registry_completeness`, `test_soul1_core_registry_api`, `test_model_routing_registry_coverage` | **90 passed, 4 failed** (все base-identical, см. ниже) |
| Prompt migrations/baseline/history/activation: `test_prompt_migrations`, `test_prompt_baseline`, `test_asap_prompt_history_integrity`, `test_evol016_prompt_activation` | **98 passed, 2 skipped** |
| `test_release_manifest` + `version_contract.py` | **20 passed** |
| Model probe/embedding: `test_model_provider_compatibility`, `test_llm_probe_routing`, `test_embed_identity_compat`, `test_embed_identity_compat_restart_legacy`, `test_model_routing_call_sites` | **93 passed** |
| IMG-ERROR-CLASS: `test_img_error_class_01` | **40 passed** |
| IMG-SIM: `test_image_provider_sim` | **64 passed** |
| Image integration: `test_media_execution_asap32`, `test_agentic_events_round1026`, `test_ar_c3_image_edit_capability`, `test_soul1_capability_fallbacks` | **144 passed** |
| `test_image_generation_round1023` (кроме repo-wide scan-узла) | **58 passed** |
| `test_image_generation_round1023::...::test_no_plaintext_image_key_in_repo` отдельно | **1 passed** (14 s) |
| Plan/preview: `test_lp_plan_interval_form_2026_12_05`, `test_shop_preview_term_2026_12_05`, `test_shop_prepay_clarify_2026_12_04`, `test_shop_web_prepay_clarify_2026_12_04`, `test_shop_editable_preview_2026_12_04`, `test_plan_delivery_shape_2026_12_04`, `test_shop_replan_recovery_2026_12_04` | **85 passed** |
| Voting new: `test_shop_vote_policy`, `test_shop_participation`, `test_shop_adaptive_votes` | **79 passed** |
| Voting existing: `test_shop_votes_handlers`, `test_shop_vote_effects`, `test_shop_vote_lifecycle`, `test_shop_vote_store`, `test_vote_simulation_acceptance` | **86 passed** |

**Итого targeted: 858 passed, 4 failed, 2 skipped.**

4 targeted-падения **воспроизведены на чистой базе `9c4caa67e`** по тем же node id (base-identical):

1. `tests/test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` — `direct.base.synthesizer` без admin-surface (дрейф до релиза).
2. `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` — устаревший line-pointer `internal.lore.init`.
3. `tests/test_model_routing_registry_coverage.py::test_every_text_call_site_is_mapped_or_explicitly_transport` — `ast.parse` падает на BOM в `services/image_credits.py`.
4. `tests/test_model_routing_registry_coverage.py::test_call_site_registry_points_at_real_functions_and_task_literals` — та же BOM-причина.

### Broad shop/vote/plan sweep

`-k "shop or vote or participation or plan or preview" tests`:

| Дерево | Результат |
|---|---|
| Candidate `28e74307d` | **1506 passed, 41 failed, 6 skipped**, 24155 deselected (318 s) |
| Clean base `9c4caa67e` (detached worktree) | **1434 passed, 41 failed, 6 skipped**, 24022 deselected (359 s) |

Сравнение множеств падений: **candidate-only = 0, base-only = 0** — все 41 падение pre-existing (в основном `test_shop_personality_task_effects.py`, `test_shop_task_delivery_state.py`, а также `test_asap_speech_i_matrix`, `test_mem_time_l1_scope`, `test_selfdiag_corrective_research`, `test_soul1_machine_profile_no_core`). Релизом не введено ни одного нового падения.

**Примечание:** `test_image_generation_round1023::...::test_no_plaintext_image_key_in_repo` при прогоне в большом batch упирался в pytest-timeout 60 s (repo-wide скан); отдельным прогоном проходит за 14 s. Это окруженческий таймаут, не дефект кандидата.

## 5. Изменённые файлы / схема

- Диапазон `9c4caa67e..28e74307d`: **49 файлов, +8254 / −287**.
- Ключевое: `services/shop_vote_policy.py`, `services/shop_participation.py`, `services/image_provider_sim.py`, `services/image_generation.py`, `services/capability_registry.py`, `services/llm_probe.py`, `services/embedding_control_plane.py`, `services/shop_task_plan.py`, `services/shop_panel*.py`, `handlers/shop_panel.py`, `services/prompt_registry.py`, `services/chat_prompts.py`, `config/settings.py`, `AGENTS.md`, evidence IMG-SIM.
- `services/database.py` **байт-идентичен** базе; в diff `services/handlers/config/web/bot.py` нет новых `CREATE/ALTER/DROP TABLE|INDEX`, `SCHEMA_VERSION`, `MIGRATION_STEP`, `APP_VERSION`. **DDL/миграций 0, backup/restore не требуется.**
- `APP_VERSION` бампнут `2.58.308 → 2.58.309` отдельным коммитом `0a00e6025` (5 файлов / 9 вхождений: `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py` ×3, `tools/ui_mod_acl_m4b2_status_e2e.py` ×3, `tools/ui_mod_acl_m4b3_status_e2e.py`). Это **единственное изменение кода после отчёта `6e8863111`**; DDL/миграций по-прежнему 0.

## 6. Деплой (не выполнялся)

Не деплоить без отдельного поручения. Rollback-target при необходимости — база `9c4caa67e` / 2.58.308; текущая версия `2.58.309`; изменения code-only, схема та же, restore БД не нужен.

## 7. Непроверенное / честные пробелы

- Деплой, рестарт, health/version/schema, live Telegram E2E и Browser Use — **не выполнялись** (задача — сборка).
- Независимый review этой сборки ещё не выполнялся. Версия `2.58.309` бампнута version-step `0a00e6025` (см. §8).
- Broad sweep не разбирался по каждому из 41 падения отдельным base-прогоном; base-identity установлена сравнением полных списков падений (оба дерева — 41 падение, множества совпадают) плюс отдельным base-прогоном 4 targeted-узлов.
- Request-kind / notify / reaction / budget-фиксы в релиз намеренно не входят — отдельный follow-up.

## 8. Version step (после первичного отчёта)

- Исходный HEAD отчёта: `6e8863111`.
- Version-step коммит: **`0a00e6025`** — `release(2.58.309): bump APP_VERSION 2.58.308 -> 2.58.309 (5 files / 9 occurrences)`.
- Изменено ровно **5 файлов / 9 вхождений**: `config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1), `tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3), `tools/ui_mod_acl_m4b3_status_e2e.py` (1). `2.58.308` в этих файлах не осталось.
- Это единственное изменение кода после `6e8863111`; merge-коммиты и содержимое кандидатов не менялись (история не переписана).
- Новый HEAD после bump: `0a00e6025`; финальный HEAD ветки — следующий docs-коммит с этой правкой отчёта.
- Проверки: `tests/test_release_manifest.py` + `tests/version_contract.py` + `tests/test_q07_field_stats.py` — **30 passed**.
- Identity smoke: runtime `APP_VERSION=2.58.309`, `declared_version=2.58.309`, meta `APP_VERSION=2.58.309`, `__APP_VERSION__` в `web/index.html` присутствует, `assert_version_contract()` = OK.
- Деплой / push / DONE по-прежнему не выполнялись.
