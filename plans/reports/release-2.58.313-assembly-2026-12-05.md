# Release 2.58.313 — assembly

**Дата:** 2026-12-05
**Ветка:** `release-2-58-313`
**Рабочая копия:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\EPIC-LIVING-PERSONALITY-2ef6a0d1792c-a0d242d0`
**База:** `8f90f4eea` (развёрнутый 2.58.312 + отчёт доставки)
**Статус сборки:** влиты два одобренных кандидата; версия `2.58.313`; **деплой, push, рестарт и live-проверки НЕ выполнялись.**

## 1. Коммиты и слияния

| Что | SHA | Примечание |
|---|---|---|
| База | `8f90f4eea` | 2.58.312, deployed |
| Кандидат 1 | `86b614b97` | `fix/shop-window-done-retry-05`; два коммита: `3670b7b43` (durable retry) + `86b614b97` (B-01) |
| Review 1 | `7717af470` | независимое ревью APPROVED |
| Merge 1 | ff до `86b614b97` | fast-forward, конфликтов нет |
| Кандидат 2 | `c9f70687e` | `fix/free-task-cancel-interval-04` |
| Review 2 | `de7face01` | независимое ревью APPROVED |
| Merge 2 | `2be4f087d` | real-merge (`--no-ff`), родители `86b614b97` + `c9f70687e` |
| Version-step | `e278b87e6` | bump `2.58.312 -> 2.58.313` |
| Report-step | docs-коммит поверх `e278b87e6` | файл этого отчёта |

Конфликтов не было. Merge 2 выполнен стратегией `ort`; содержимое кандидатов не переписывалось, посторонние ветки/коммиты не вливались. Review-ветки (`review-shop-window-done-retry-05-r2`, `review-free-task-cancel-interval-04`) содержат только файлы ревью и не вливались — как и в предыдущих релизах.

## 2. Состав диффа

`git diff --name-only 8f90f4eea..e278b87e6` — ровно 19 файлов (14 от кандидатов + 5 version-step):

- `bot.py`
- `handlers/shop_panel.py`
- `services/shop_panel_store.py`
- `tests/test_shop_window_cleanup_03.py`
- `tests/test_shop_window_done_retry_05.py`
- `plans/reports/fix-shop-window-done-retry-05-2026-12-05.md`
- `services/chat_prompts.py`
- `services/direct_chat_service.py`
- `services/direct_l1.py`
- `services/free_tasks.py`
- `services/managed_directives.py`
- `tests/test_free_task_cancel_interval.py`
- `tests/test_shop_cancel_intent.py`
- `plans/reports/fix-free-task-cancel-interval-04-2026-12-05.md`
- `config/settings.py`
- `plans/docs/param-registry-round1025.meta.md`
- `tests/test_q07_field_stats.py`
- `tools/ui_mod_acl_m4b2_status_e2e.py`
- `tools/ui_mod_acl_m4b3_status_e2e.py`

Посторонних файлов нет; `services/database.py` в диффе отсутствует.

## 3. Версия

`APP_VERSION` бампнут `2.58.312 -> 2.58.313` отдельным коммитом `e278b87e6`, ровно **5 файлов / 9 вхождений**:

- `config/settings.py` (1);
- `plans/docs/param-registry-round1025.meta.md` (1);
- `tests/test_q07_field_stats.py` (3);
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3);
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1).

`2.58.312` в этих пяти файлах не осталось (grep exit 1). `tests/version_contract.py` и `tests/test_release_manifest.py` — **20 passed**.

## 4. Prompt seal / counts — фактический замер merged-дерева

Замер сделан после merge и version bump, не по отчёту кандидата:

| Проверка | Значение |
|---|---|
| `APP_VERSION` | `2.58.313` |
| `FACTORY_SET_SHA256_12` (pin) | `bd9e3f3cd932` |
| `factory_set_fingerprint()` (computed) | `bd9e3f3cd932` |
| `seal_integrity()` | `{}` |
| blocks | **122** |
| factory texts | **121** |
| `FACTORY_REVISION_SEALS` | **121** |
| `FACTORY_REVISION_LABELS` | **109** |

Tuple: `(pin, computed, seal_integrity) = ("bd9e3f3cd932", "bd9e3f3cd932", {})`.

`services/chat_prompts.py` менялся кандидатом 2 — это ожидаемые addendum-инструкции (`direct_l1` service-action/free-task), а не канонические блоки реестра. Фактический `factory_set_fingerprint()` совпал с пином, `seal_integrity() == {}`; канонические заводские байты не изменились. EVOL-018 файловый пин остался **377** (новых `services/`/`handlers/` файлов нет, `test_evol018_prompt_audit.py` прошёл).

## 5. Схема / миграции

- `services/database.py` вне диффа база..HEAD.
- `_SCHEMA_VERSION_SHOP_PANEL_WINDOWS = 61` в базе и на HEAD.
- Кандидаты не содержат `CREATE TABLE` / `ALTER TABLE` / `CREATE INDEX` / новых migration-step.
- Схема остаётся **v61**, миграций нет; DDL 0.

## 6. Тесты (фактические прогоны merged-дерева)

Питон: `C:\Code\Python\adminbot\.venv\Scripts\python.exe`, запуск из release-worktree с `PYTHONPATH` на него. Чистая база прогнана в отдельном detached-worktree `base-8f90f4eea-258313`.

| Набор | Результат |
|---|---|
| `test_free_task_cancel_interval.py` (9) + `test_free_task_execution.py` + `test_shop_cancel_intent.py` | **60 passed** |
| `test_shop_window_done_retry_05.py` (13) + `test_shop_window_lifecycle_02.py` + `test_shop_window_cleanup_03.py` | **53 passed** |
| `test_shop_panel.py` + `test_shop_panel_lifecycle_58.py` + `test_shop_claims_conflict.py` + `test_database.py` + `test_shop_union_grants.py` | **178 passed** (known aiosqlite leak warning) |
| Все `tests/test_shop*.py` (43 файла) | **31 failed / 1152 passed** |
| Чистая база `8f90f4eea` (`tests/test_shop*.py`, 42 файла) | **31 failed / 1138 passed** |
| Директивы/гранты: `test_managed_directives.py`, `test_managed_directives_full_sequence_2026_12_04.py`, `test_free_task_execution.py`, `test_action_grants.py`, `test_exec_interval_grant_2026_12_04.py`, `test_shop_union_grants.py` | **3 failed / 119 passed** |
| Тот же набор на чистой базе | **3 failed / 119 passed** |
| `test_release_manifest.py` + `tests/version_contract.py` | **20 passed** |
| Prompt/pin/q07: `test_evol018_prompt_audit`, `test_prompt_field_audit`, `test_prompt_migrations`, `test_prompt_baseline`, `test_prompt_versioning_enforcement`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_soul1_registry_completeness`, `test_soul1_core_registry_api`, `test_model_routing_registry_coverage`, `test_asap_prompt_history_integrity`, `test_evol016_prompt_activation`, `test_q07_field_stats` | **4 failed / 198 passed / 2 skipped** (все 4 — pre-existing) |

### Сравнение FAILED node-id с чистой базой

| Дерево | Shop set | Directive set | Всего |
|---|---|---|---|
| Merged `e278b87e6` | 31 failed | 3 failed | **34** |
| Clean base `8f90f4eea` | 31 failed | 3 failed | **34** |
| candidate-only | 0 | 0 | **0** |
| base-only | 0 | 0 | **0** |

34 pre-existing падения, не 35:

- **31** — grant-fixture: `test_shop_personality_task_effects.py` (23) + `test_shop_task_delivery_state.py` (8);
- **2** — `test_managed_directives_full_sequence_2026_12_04.py` (`test_failed_part_is_honest_unknown_with_refund_path`, `test_shop_preview_discloses_planned_message_volume`);
- **1** — `test_exec_interval_grant_2026_12_04.py::test_interval_task_delivers_exactly_all_scheduled_runs`.

Новых падений нет; списки merged и base совпадают полностью. +14 passed у merged shop-набора: 13 новых тестов `test_shop_window_done_retry_05.py` и +1 в обновлённом `test_shop_cancel_intent.py`.

4 pre-existing падения prompt/pin/q07 — те же, что в 2.58.311: `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface` (дрейф `direct.base.synthesizer`), `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines` (line-pointer), два `test_model_routing_registry_coverage` (BOM в `services/image_credits.py`). Релизом не введены и не исправлялись.

## 7. Конфликты / ограничения, о которых честно

- Конфликтов при merge не было; разрешать ничего не пришлось.
- Сборка не деплоилась, не пушилась и не перезапускалась; production/live Telegram E2E не выполнялись.
- Независимый review именно этой сборки не проводился; review `7717af470` и `de7face01` относятся к кандидатам.
- Прогнаны целевые наборы по инструкции; полный `tests/` не воспроизводился.
- 34 pre-existing падения сохранены как долг; новых не введено (списки base-identical).
- В инструкции для `test_free_task_cancel_interval.py` указано «13», фактически в одобренном кандидате **9 тестов** (это же число в отчёте `fix-free-task-cancel-interval-04-2026-12-05.md`, §3). Файл не урезан: 9 test-функций, без parametrize; 9 + 51 (`test_free_task_execution` + `test_shop_cancel_intent`) = 60 passed.

## 8. Итоговый HEAD

- Merge 1 (ff): `86b614b97`.
- Merge 2 (`--no-ff`): `2be4f087d`.
- Version-step: `e278b87e6`.
- Report-step: docs-коммит поверх `e278b87e6` (см. `git log -1` ветки `release-2-58-313`).
- Деплой / push / рестарт / DONE не выполнялись.
