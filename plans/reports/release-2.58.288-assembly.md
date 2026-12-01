# Release 2.58.288 — mechanical assembly (AR-C3 + version bump)

**Тип:** механическая сборка релиза (перенос одобренного AR-C3 + version-only bump). Продуктовые изменения не вносились.
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-288-arc3-d11d01b10f9f-21dc35ab`, ветка `release/2.58.288`.
**Дата:** 2026-12-01. Push/deploy не выполнялись; `plans/progress_scope.json` и `plans/workflow_state.md` не изменялись.

## Кандидат

| Поле | Значение |
|---|---|
| Base (production 2.58.287, включает AR-C1+C2) | `3eb6a86d00307c8480b5414d2be1fff2db2ca1fe` (tree `0ae036ffe06c934ceefac4e74ab798ea87ca1d03`) |
| Источник — AR-C3 | `d60ce1cc61e58e0425a87098f4daaae59c6af2c7` (7 файлов, +1739/−241; tree `54317e3266b1eccc08e348a794d1130223156e27`) |
| Родитель источника | `728bba786c06cd22ba1d2f53e1be87f769e9b688` (AR-C1; tree `36afb9225175517e593605e9341fcbce2d32dac3`) |
| Cherry-pick продукта | `76480f44127956cebf9461419327469df2d8ee88` (tree `abec05dc17e7265f2fe8c3c1fe736c0bf4b30c9a`) |
| Version-only commit | `36c3cc82b2e8f08a4709b38c4574272ebf3d9c29` |
| Кандидат (release HEAD до этого отчёта) | `36c3cc82b2e8f08a4709b38c4574272ebf3d9c29` |
| Tree кандидата | `459d5a2d5f917656313a8f19d0bdd464c2a9eebb` |
| Diff base..кандидат | 12 путей, +1748/−250 |

`git cherry-pick d60ce1cc6` применился чисто: без конфликтов, без ручных правок, автор/дата источника сохранены (`Henry <henry.case.202@gmail.com>`, `2026-12-01 17:28:15 +1200`). Над base ровно 2 коммита (AR-C3 + bump).

Дрейфа контекста не было: C3 затрагивает иные пути, чем C1/C2, поэтому перенос на C1+C2 прошёл без пересечений.

## Идентичность переноса

- `git diff 3eb6a86d0 HEAD -- <7 путей>` **байт-идентичен** `git diff d60ce1cc6^ d60ce1cc6 -- <те же 7 путей>`:
  - SHA-256 диффа: `9bf6dac0590cb813d2c980ed78a6c6639f8635fb755bd51c935b2da5fa7078f1` (обе стороны, сравнение — прямое равенство байтов);
  - git-blob-hash диффа: `48667655079a798669550e30d60d07b01fa89f68` (совпадает).
- Blob-ы кандидата совпадают с источником поштучно:

```
services/bot_output_ledger.py            59199dbee96c28044cbf8692cde148c848dc0f12
services/image_generation.py             f81d39c48dc167d4db45a000cf9756b158d6e030
services/telegram_send.py                445d1472bd5d48d973fe5fc5eabd8c6721f2663e
services/tool_router.py                  6d9a39f39759817d95136a47deba0d7141f7fcd6
services/tool_schemas.py                 a441c69e5a674384a2c7b200fb2d2e2e1abdfca6
tests/test_action_runtime_media.py       898b079c8aa6b941e98d0b30966c6210d2e94c49
tests/test_image_generation_round1023.py dd0c2f0d168ed57e897c12238caf4851b048b0a2
```

- Полный diff `3eb6a86d0..36c3cc82b`: SHA-256 `d0ecbdb66465825c1d8add36b6c6a147a5adbc4549650a02f77003b407a809c6`, 280 879 байт (до добавления этого отчёта).
- `git diff --check 3eb6a86d0 HEAD` — **EXIT 0**; маркеров конфликтов в перенесённых путях — 0.

## Полная identity `git diff --name-status 3eb6a86d0 HEAD` (до этого отчёта)

Ровно 12 путей: 11 `M`, 1 `A`; 12 файлов, +1748/−250.

| Тип | Путь | Источник изменения |
|---|---|---|
| M | `services/bot_output_ledger.py` | AR-C3 |
| M | `services/image_generation.py` | AR-C3 |
| M | `services/telegram_send.py` | AR-C3 |
| M | `services/tool_router.py` | AR-C3 |
| M | `services/tool_schemas.py` | AR-C3 |
| A | `tests/test_action_runtime_media.py` | AR-C3 |
| M | `tests/test_image_generation_round1023.py` | AR-C3 |
| M | `config/settings.py` | version-only |
| M | `plans/docs/param-registry-round1025.meta.md` | version-only |
| M | `tests/test_q07_field_stats.py` | version-only |
| M | `tools/ui_mod_acl_m4b2_status_e2e.py` | version-only |
| M | `tools/ui_mod_acl_m4b3_status_e2e.py` | version-only |

Арифметика: 7 путей AR-C3 (+1739/−241) + 5 version-only путей (9/9) = 12; +1739+9 = 1748, −241−9 = −250. Этот отчёт — 13-й путь (единственный добавленный сверх переноса и bump).

## Изменения версии 2.58.287 -> 2.58.288

Отдельный commit `36c3cc82b`, 5 файлов / 9 вхождений (те же поверхности, что у `e1c2849e9`):

| Файл | Вхождений |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`APP_VERSION`) |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Word-diff (`--word-diff=plain --word-diff-regex='[0-9.]+'`): ровно 9 хунков, в каждом только `[-2.58.287-]{+2.58.288+}`; ни одна изменённая строка не содержит ничего, кроме литерала версии.

Независимая проверка «только литерал»: замена выполнена на уровне байтов (`bytes.replace`) с контролем ожидаемого числа вхождений; обратная замена `2.58.288 -> 2.58.287` в каждом из 5 файлов даёт blob, **побайтово равный** base-версии.

## Проверки

Интерпретатор проекта `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (Python 3.12.0), запуск из worktree кандидата.

| Проверка | Результат |
|---|---|
| AR-C3: `pytest -q tests/test_action_runtime_media.py` | **18 passed** (6.07 s) |
| Media-регрессии: `pytest -q tests/test_asap5_image_admin.py tests/test_unified_image_request_round1026.py tests/test_image_generation_round1023.py` | **125 passed** (11.80 s); pytest EXIT 0, единственный warning — `closed 1 leaked aiosqlite connection(s)` |
| AR-C1/C2 контракт+план: `pytest -q tests/test_action_runtime_contract.py tests/test_action_runtime_plan.py` | **86 passed** (4.32 s) |
| `python -m compileall -q` (7 перенесённых Python-путей + 4 Python-файла bump; `.meta.md` не компилируется) | EXIT 0 |
| `python -m tests.routes_contract --check` | `CHECK OK … соответствует web/api/routes.py`, EXIT 0 |
| `node`-проверка | **Не применима**: `web/**` не затронут (`git diff --name-only 3eb6a86d0 HEAD -- web/` = 0 путей) |
| runtime `APP_VERSION` (`import config.settings`) | `2.58.288` |
| `git diff --check 3eb6a86d0 HEAD` | EXIT 0 |

Предсуществующих падений в прогнанных наборах нет (0 failed, 0 error). Полный `pytest tests` не прогонялся.

## Отклонения и честные пробелы

- **Полный `pytest tests` не прогонялся** — как и в предыдущих механических сборках: покрытие соответствует назначенным наборам и затронутым поверхностям AR-C3 (`services/image_generation.py`, `services/tool_router.py`, `services/telegram_send.py`, `services/tool_schemas.py`, `services/bot_output_ledger.py`).
- **`node`-проверка не выполнялась** — `web/**` не изменён, проверять нечего.
- **Реальный Telegram E2E generate/edit отложен до деплоя.** AR-C3 — разделение produce/deliver медиа; фактическая генерация и правка изображения через реальный Telegram Bot API требуют развёрнутого кандидата, поэтому live/E2E выполняется после деплоя, а не в этой сборке. Это ограничение среды, а не регрессия сборки.
- **Deploy/effective-state не проверялись** — вне назначения задачи, за DevOps.
- **Временных артефактов не осталось**: промежуточные выгрузки диффов жили в `%TEMP%` и удалены после использования; worktree чист по переносу и bump.
