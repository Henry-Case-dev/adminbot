# Release 2.58.312 — assembly

**Дата:** 2026-12-05
**Ветка:** `release-2-58-312`
**Рабочая копия:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\EPIC-LIVING-PERSONALITY-2ef6a0d1792c-f7b20e0f`
**База:** `6c2eb3d06` (2.58.311, deployed)
**Статус сборки:** влит один одобренный кандидат; версия `2.58.312`; **деплой, push, рестарт и live-проверки НЕ выполнялись.**

## 1. Коммиты и слияние

| Что | SHA | Примечание |
|---|---|---|
| База | `6c2eb3d06` | 2.58.311, deployed |
| Кандидат | `833b48248` | `fix/shop-window-cleanup-03` |
| Review | `2ae3dde60` | независимое ревью APPROVED |
| Merge-коммит | `f359bf296` | real-merge (`--no-ff`), родители `6c2eb3d06` + `833b48248` |
| Version-step | `0e0f29549` | bump `2.58.311 -> 2.58.312` |
| Отчётный коммит | docs-коммит поверх `0e0f29549` | см. `git log -1` ветки |

Merge выполнен без конфликтов (`ort` strategy). Содержимое кандидата не переписывалось. Посторонние ветки/коммиты не вливались.

Кандидат меняет ровно 4 файла:

- `handlers/shop_panel.py` — терминальный cancelled draft на live main-окне возвращает домашнюю поверхность; sweep получил `deactivate_first` и stale-main-panel/terminal-draft проходы;
- `services/shop_panel.py` — одна строка проброса параметра sweep;
- `services/shop_panel_store.py` — +300 строк запросов/claim'ов для terminal cancelled/superseded drafts и stale bot panels;
- `tests/test_shop_window_cleanup_03.py` — новый набор (11 тестов).

## 2. Версия

`APP_VERSION` бампнут `2.58.311 -> 2.58.312` отдельным коммитом `0e0f29549`, ровно **5 файлов / 9 вхождений** (как в `8c2aafa15`):

- `config/settings.py` (1);
- `plans/docs/param-registry-round1025.meta.md` (1);
- `tests/test_q07_field_stats.py` (3);
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3);
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1).

`2.58.311` в этих файлах не осталось.

## 3. Prompt seal / counts — без пересчёта

Печати не пересчитывались и не переписывались; снят фактический tuple merged-дерева штатным способом:

| Проверка | Значение |
|---|---|
| `FACTORY_SET_SHA256_12` | `bd9e3f3cd932` |
| `factory_set_fingerprint()` | `bd9e3f3cd932` (совпадает) |
| `seal_integrity()` | `{}` |
| blocks | **122** |
| with factory text | **121** |
| `FACTORY_REVISION_SEALS` | **121** |
| `FACTORY_REVISION_LABELS` | **109** |

Tuple: `(pin, computed, seal_integrity) = ("bd9e3f3cd932", "bd9e3f3cd932", {})`.

`git diff 6c2eb3d06..HEAD` не содержит ни одного prompt-файла (`services/chat_prompts.py`, `services/prompt_registry.py`, `services/direct_l1.py`, `prompts/`, `services/prompt_text.py` — 0 изменений), значит байты канонических промптов те же, что у базы; `seal_integrity() == {}` это подтверждает.

EVOL-018 файловый пин остаётся **377**: новый файл кандидата (`tests/test_shop_window_cleanup_03.py`) вне сканируемых `services/`/`handlers/`; `services/shop_panel_store.py` уже существовал в базе. Grep-аудит: `377 файлов / 88 кандидатов / 86 закрыто / 2 allowlist / 0 вне реестра`.

## 4. Схема / миграции

- `services/database.py` в диффе база..HEAD отсутствует: `_SCHEMA_VERSION_SHOP_PANEL_WINDOWS = 61` в базе и на HEAD.
- Кандидат не содержит `CREATE TABLE` / `ALTER TABLE` / `CREATE INDEX` / новых migration-step.
- Схема остаётся **v61**, миграций нет; DDL 0.

## 5. Тесты (фактические прогоны merged-дерева)

Питон: `C:\Code\Python\adminbot\.venv\Scripts\python.exe`, запуск из release-worktree с `PYTHONPATH` на него.

| Набор | Результат |
|---|---|
| `tests/test_shop_window_cleanup_03.py` | **11 passed** |
| `tests/test_shop_window_lifecycle_02.py` + cleanup | **40 passed** |
| `tests/test_shop_panel.py` + `test_shop_panel_lifecycle_58.py` + `test_shop_claims_conflict.py` + `test_database.py` | **174 passed** (known aiosqlite leak warning) |
| Все `tests/test_shop*.py` (42 файла) | **1138 passed / 31 failed** |
| `tests/test_release_manifest.py` + `tests/version_contract.py` | **20 passed** |

### Сравнение 31 падения с базой `6c2eb3d06`

База прогнана тем же способом в отдельном detached-worktree `base-6c2eb3d06-258312` (41 файл, без нового cleanup-теста):

| Дерево | Результат |
|---|---|
| Candidate `0e0f29549` (`tests/test_shop*.py`) | **31 failed / 1138 passed** |
| Clean base `6c2eb3d06` (`tests/test_shop*.py`) | **31 failed / 1127 passed** |

Сравнение полных списков FAILED node-id: **candidate-only = 0, base-only = 0** (наборы идентичны; +11 passed у кандидата — это новый `test_shop_window_cleanup_03.py`).

Все 31 падения — известный pre-existing grant-fixture в `tests/test_shop_personality_task_effects.py` (23) и `tests/test_shop_task_delivery_state.py` (8); релизом не введены и не исправлялись.

## 6. Изменённые файлы / диапазон

До отчётного коммита: `6c2eb3d06..0e0f29549` — **9 файлов, +769 / −16**:

`config/settings.py`, `handlers/shop_panel.py`, `plans/docs/param-registry-round1025.meta.md`, `services/shop_panel.py`, `services/shop_panel_store.py`, `tests/test_q07_field_stats.py`, `tests/test_shop_window_cleanup_03.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`.

## 7. Честные пробелы

- Сборка не деплоилась, не пушилась, не перезапускалась; production/live Telegram E2E не выполнялись.
- Независимый review этой сборки (assembly) не проводился; review `2ae3dde60` относится к кандидату, не к собранному дереву.
- Прогнаны целевые наборы по инструкции; полный `tests/` не воспроизводился.
- 31 pre-existing падение сохранено как долг; новых падений не введено (base-identical списки).
- Prompt-аудит пин 377 — измеренное merged-значение; пересчёта печати не было (`seal_integrity() == {}`).
- `test_evol018_prompt_audit.py` содержит историческую подпись «assembled 2.58.311 tree»; файловый состав не изменился (377), поэтому пин/подпись не трогались.

## 8. Итоговый HEAD

- Merge tip: `f359bf296`.
- Version-step: `0e0f29549`.
- Отчётный коммит: следующий docs-коммит поверх `0e0f29549` (см. `git log -1` ветки `release-2-58-312`).
- Деплой / push / DONE не выполнялись.
