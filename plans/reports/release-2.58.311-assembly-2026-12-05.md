# Release 2.58.311 — assembly

**Дата:** 2026-12-05
**Ветка:** `release-2-58-311`
**Рабочая копия:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\EPIC-LIVING-PERSONALITY-2ef6a0d1792c-02ce11c8`
**База:** `6d1e66862` (2.58.310, deployed)
**Статус сборки:** собрано 5 одобренных кандидатов; версия `2.58.311` (version-step `8c2aafa15`); **деплой, push, рестарт и live-проверки НЕ выполнялись.**

## 1. Коммиты и порядок слияний

Все кандидаты влиты real-merge (`--no-ff`), по одному merge-коммиту на единицу; содержимое кандидатов не переписывалось.

| # | Единица | Кандидат | Review | Merge-коммит | Родители merge |
|---|---|---|---|---|---|
| 1 | LIMIT-BASIS-REACTION-POLICY-01 | `8f99957e4` | `da289c319` | `595400f15` | `6d1e66862` + `8f99957e4` |
| 2 | IMG-SIM-ISOLATION-01 | `1f8a1d32c` | `0cc64af5b` | `6e9c5db04` | `595400f15` + `1f8a1d32c` |
| 3 | FREE-TASK-EXECUTION-01 | `b4c380ce2` | `a6876d4c2` | `19ed363fa` | `6e9c5db04` + `b4c380ce2` |
| 4 | SHOP-CANCEL-INTENT-01 | `2e6e98b64` | `3e9fa3220` | `a13554e6b` | `19ed363fa` + `2e6e98b64` |
| 5 | SHOP-WINDOW-LIFECYCLE-02 | `ea22c8fac` | `bc05defc2` | `087de23ed` | `a13554e6b` + `ea22c8fac` |

- Merge tip до version-step: `087de23ed`.
- Version-step: `8c2aafa15` — `APP_VERSION 2.58.310 -> 2.58.311` (5 файлов / 9 вхождений).
- Assembly-bookkeeping prompt-аудита: `f09190090` (пин файлового состава, см. §3).
- Отчётный коммит добавляется поверх; итоговый HEAD указан в §9.

## 2. Конфликты и их разрешение

Текстовые конфликты были только в двух файлах; разрешены сохранением обоих поведений, без рефакторинга.

1. **`services/direct_l1.py`** (merge SHOP-CANCEL-INTENT-01, 2 участка):
   - Блок констант: оставлены и `FREE_TASK_*`/`FREE_TASK_GOAL_MAX`/`FREE_TASK_DAY_RANGE`, и `L1_SERVICE_ACTIONS`/`SERVICE_ACTION_START`/`SERVICE_ACTION_CANCEL`.
   - `L1Plan`: оставлены оба поля — `free_task: "FreeTask | None"` и `service_action: str = SERVICE_ACTION_START`.
   - Нормализация (`normalize_l1_plan`) слилась автоматически, проверено фактическое содержимое: `service_action` валидируется по закрытому множеству (невалидное значение у `managed_service` деградирует до `ordinary+degraded`, без service-полей), затем `normalize_service_request`, затем `free_task` нормализуется только для `ordinary`/`deferred_self`. Ни одна проверка не потеряна.
   - `__all__` содержит символы обоих изменений.
2. **`bot.py`** (merge SHOP-WINDOW-LIFECYCLE-02, участок импортов):
   - `from handlers.shop_panel import (sweep_shop_windows as _sweep_shop_windows, try_pending_session as _try_pending_session)`.
   - `from handlers.shop_service_cancel import execute_service_request as _execute_service_request` (post-L1 dispatcher cancel-ветки).
   - Дубликат `try_pending_session` из window-ветки не оставлен.
   - Остальные участки слились автоматически и проверены: `free_task=_free_tasks.submit_plan` в `DirectChatService`, `_free_tasks.setup(...)` на том же durable executor/scheduler, `service_request=_execute_service_request`, `await _sweep_shop_windows()` в существующем `_shop_worker_loop`.
3. **Без конфликтов, но проверены пересечения:**
   - `services/chat_prompts.py`: диф от базы — только две аддитивные addendum-константы (`DIRECT_L1_SERVICE_ACTION_ADDENDUM`, `DIRECT_L1_FREE_TASK_ADDENDUM`); канонические промпты не переписаны (см. §3).
   - `services/direct_chat_service.py`: сохранены оба hook’а — конструктор/ветка `free_task` (submit → suppress_writer/deferred через durable directives) и `service_request`/`service_actions` addendum; сброс `service_action` в `_ignore_autonomous_service_plan` на месте.
   - `handlers/shop_panel.py`, `services/shop_panel.py`, `services/shop_panel_store.py`, `services/database.py`: изменения только из window-ветки (остальные кандидаты их не трогали).

## 3. Prompt seal / counts — один честный пересчёт

Печати сняты с фактического merged registry (`services/prompt_registry.py`) штатным способом, не переписаны руками:

| Проверка | Значение |
|---|---|
| `FACTORY_SET_SHA256_12` | `bd9e3f3cd932` |
| `factory_set_fingerprint()` | `bd9e3f3cd932` (совпадает) |
| `seal_integrity()` | `{}` |
| blocks | **122** |
| with factory text | **121** |
| `FACTORY_REVISION_SEALS` | **121** |
| `FACTORY_REVISION_LABELS` | **109** |

Tuple-проверка: `(pin, computed, seal_integrity) = ("bd9e3f3cd932", "bd9e3f3cd932", {})`. Ни один заявленный prompt-блок не менялся, поэтому ни одна пара `(label, sha12(factory_text))` не пересчитывалась; `seal_integrity() == {}` доказывает, что все sealed тексты канонических промптов байт-идентичны базе 2.58.310.

**Prompt-файлы:** `services/chat_prompts.py` получил только аддитивные addendum-константы; `services/direct_l1.py` — аддитивные вставки в `build_l1_context` (`SERVICE_ACTIONS_SECTION`, free-task addendum при `free_tasks.configured()`). Канонические системные промпты не менялись.

**EVOL-018 grep-аудит merged-дерева:** `377 файлов / 88 кандидатов / 2 allowlist / 86 закрыто / 0 вне реестра`. Относительно 2.58.310 +1 файл: `services/free_tasks.py` (FREE-TASK-EXECUTION-01) и `handlers/shop_service_cancel.py` (SHOP-CANCEL-INTENT-01); новых prompt-констант они не добавляют, поэтому кандидаты остались 88. Файловый пин и §5 `docs/prompt-versioning-contract.md` приведены к фактическому merged-значению **377** (assembly-bookkeeping, содержимое промптов не менялось).

## 4. Версия

`APP_VERSION` бампнут `2.58.310 -> 2.58.311` отдельным коммитом `8c2aafa15`, ровно **5 файлов / 9 вхождений**:

- `config/settings.py` (1);
- `plans/docs/param-registry-round1025.meta.md` (1);
- `tests/test_q07_field_stats.py` (3);
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3);
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1).

`2.58.310` в этих файлах не осталось. Проверка `tests/version_contract.py`: `declared_version()=2.58.311`, runtime `APP_VERSION=2.58.311`, release-meta `2.58.311`, `assert_version_contract()` — OK.

## 5. Схема / миграция v60 → v61

- `services/database.py` добавляет аддитивный шаг `v61` (`_SCHEMA_VERSION_SHOP_PANEL_WINDOWS = 61`, `_migrate_shop_panel_windows_v61`, имя шага `shop_panel_windows_v61`).
- DDL: только `CREATE TABLE IF NOT EXISTS shop_panel_windows` и `CREATE INDEX IF NOT EXISTS idx_shop_panel_windows_expiry`. Плюс существующий repair-механизм v58-черновиков: `SHOP_PANEL_DRAFTS_SINGLE_ACTIVE_DDL` (частичный unique index `idx_shop_panel_drafts_one_active`) выполняется идемпотентно; он может изменить строки **только** в явном repair-случае дублирующихся активных черновиков (оставляет новейший).
- **Проверка на копии БД от предыдущего релиза:** БД создана кодом базы `6d1e66862` (schema v60), в неё добавлены sentinel-таблица `release_marker='keep-me'` и две строки `shop_panel_drafts` (`done` и `preview`); копия поднята merged-кодом 2.58.311. Результат:
  - `PRAGMA user_version`: 60 → 61;
  - `release_marker` не изменён;
  - строки `shop_panel_drafts` байт-идентичны до/после (token/stage/superseded/description/session_message_id/revision);
  - все pre-existing таблицы сохранили row-count; выросли только `schema_migrations` (+1) и новая `shop_panel_windows`;
  - присутствуют `idx_shop_panel_windows_expiry`, `idx_shop_panel_drafts_one_active`, запись `schema_migrations(61, shop_panel_windows_v61)`.
- Repair-случай покрыт тестом `test_repair_legacy_duplicate_active_drafts`: после v61 остаётся только новейший активный черновик, terminal/чужой-owner строки не меняются.
- Downgrade не требуется: старый код не читает `shop_panel_windows`; rollback — предыдущий релиз (таблица остаётся неиспользуемой).

## 6. Тесты (фактические прогоны merged-дерева)

Питон: `.venv` основного checkout; запуск из release-worktree с `PYTHONPATH` на него.

| Набор | Файлы | Результат |
|---|---|---|
| Feature set | `test_shop_window_lifecycle_02`, `test_free_task_execution`, `test_shop_cancel_intent`, `test_managed_directives`, `test_managed_directives_full_sequence_2026_12_04`, `test_image_provider_sim`, `test_shop_outcome_reaction`, `test_shop_vote_policy` | **401 passed, 2 failed** (оба — pre-existing grant-fixture, base-identical) |
| Shop panel / draft / CAS / DB | `test_shop_panel`, `test_shop_panel_lifecycle_58`, `test_shop_claims_conflict`, `test_database` | **174 passed** (known aiosqlite leak warning) |
| Prompt audit / migrations | `test_evol018_prompt_audit`, `test_prompt_field_audit`, `test_prompt_migrations`, `test_prompt_baseline`, `test_prompt_versioning_enforcement`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_soul1_registry_completeness`, `test_soul1_core_registry_api`, `test_model_routing_registry_coverage`, `test_asap_prompt_history_integrity`, `test_evol016_prompt_activation` | **188 passed, 4 failed, 2 skipped** (все 4 — pre-existing) |
| Direct / chat | `test_direct_chat`, `test_direct_chat_concurrency`, `test_direct_l1_l1d_contract`, `test_direct_chat_prompts`, `test_asap7_direct_l1`, `test_direct_l1_corrective_r1` | **271 passed, 1 failed** (pre-existing `test_build_l1_context_bot_replies_caps_and_limit`) |
| Vote suite + release/version | `test_shop_vote_lifecycle_adaptive`, `test_shop_vote_notify`, `test_shop_vote_lifecycle`, `test_shop_vote_effects`, `test_shop_votes_handlers`, `test_shop_vote_store`, `test_shop_participation`, `test_shop_adaptive_votes`, `test_release_manifest`, `test_q07_field_stats` | **199 passed** |

**Итого targeted: 1272 passed, 38 failed (все pre-existing), 2 skipped.**

### 31 pre-existing grant-fixture

`test_shop_personality_task_effects.py` + `test_shop_task_delivery_state.py`:

| Дерево | Результат |
|---|---|
| Merged `f09190090` | **31 failed / 39 passed** |
| Clean base `6d1e66862` | **31 failed / 39 passed** |

Сравнение полных списков FAILED: **candidate-only = 0, base-only = 0** (списки идентичны).

### Остальные pre-existing падения (воспроизведены на чистой базе)

Все 7 падений из targeted-наборов воспроизведены на `6d1e66862` по тем же node id, значит релизом не введены:

1. `test_managed_directives_full_sequence_2026_12_04.py::test_failed_part_is_honest_unknown_with_refund_path` — grant-fixture `assert grant_id` → None.
2. `test_managed_directives_full_sequence_2026_12_04.py::test_shop_preview_discloses_planned_message_volume` — тот же grant-fixture.
3. `test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit` — base-identical.
4. `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` — давний дрейф `direct.base.synthesizer`.
5. `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` — устаревший line-pointer.
6–7. `test_model_routing_registry_coverage.py::{test_every_text_call_site_is_mapped_or_explicitly_transport,test_call_site_registry_points_at_real_functions_and_task_literals}` — BOM в `services/image_credits.py`.

## 7. Изменённые файлы / диапазон

До отчётного коммита: `6d1e66862..f09190090` — **39 файлов, +7570 / −412**.
Ключевое: `bot.py`, `services/direct_l1.py`, `services/chat_prompts.py`, `services/direct_chat_service.py`, `services/free_tasks.py`, `services/managed_directives.py`, `services/shop_outcome_reaction.py`, `services/shop_vote_policy.py`, `services/image_generation.py`, `services/worker_budget.py`, `services/image_provider_sim.py`, `services/image_capabilities.py`, `services/cover_style_edit.py`, `services/media_execution.py`, `handlers/shop_panel.py`, `handlers/shop_service_cancel.py`, `services/shop_panel.py`, `services/shop_panel_store.py`, `services/database.py`, версия/мета-файлы, тесты, evidence и owner input.

## 8. Конфликты/ограничения, о которых честно

- Сборка не деплоилась, не пушилась, не перезапускалась и не проходила независимый review этой сборки; product acceptance/live Telegram E2E не выполнялись.
- Targeted-наборы выбраны по инструкции, а не полным прогоном `tests/`; полный deselected-агрегат не воспроизводился.
- 31 pre-existing grant-fixture и 7 прочих pre-existing падений сохранены как долг; релизом не введено ни одного нового (все подтверждены на чистой базе).
- Prompt-аудит пин 377 — измеренное merged-значение; содержимое канонических промптов не менялось (`seal_integrity() == {}`).
- Миграция проверена на копии БД, созданной кодом предыдущего релиза (v60), а не на production-копии; downgrade не выполнялся, rollback — предыдущий релиз.
- Новый файл `handlers/shop_service_cancel.py` — post-L1 executor, не новый семантический классификатор; выбор `start`/`cancel` делает модель в существующем L1-плане, код валидирует закрытое множество и владельца.

## 9. Итоговый HEAD

- Merge tip до version-step: `087de23ed`.
- Version-step: `8c2aafa15`.
- Prompt-audit pin: `f09190090`.
- Отчётный коммит: следующий docs-коммит поверх `f09190090` (см. `git log -1` ветки `release-2-58-311`).
- Деплой / push / DONE не выполнялись.
