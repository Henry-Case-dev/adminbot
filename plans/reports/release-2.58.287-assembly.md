# Release 2.58.287 — mechanical assembly (AR-C2 + version bump)

**Тип:** механическая сборка релиза (перенос одобренного AR-C2 + version-only bump). Продуктовые изменения не вносились.
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-287-arc2-f4ab325897c4-b3666e59`, ветка `release/2.58.287`.
**Дата:** 2026-12-01. Push/deploy не выполнялись; `plans/progress_scope.json` и `plans/workflow_state.md` не изменялись.

## Кандидат

| Поле | Значение |
|---|---|
| Base (production 2.58.286) | `56b82ab2621e2d2e3144e61fecff6569ed0bfb83` (tree `7c64d1391c2b0d1826d8a82477b12e43f2b0f7ea`) |
| Источник — AR-C2 | `5c472715b94330fa5038cda9cbc12583e56879a4` (3 файла, +708/−12; tree `ee47941a7d33dc0bf8a1ac7f163fdd23cef92e34`) |
| Родитель источника | `728bba786c06cd22ba1d2f53e1be87f769e9b688` (AR-C1, уже доставлен в base как `bb577c309`) |
| Cherry-pick продукта | `1ca686ea321337bbb6ec56d67ae203cc6a754c20` (tree `53d863dbfa134c4b45677ea4314049be079c2cfc`) |
| Version-only commit | `e1c2849e9f7f85313ff7b8d4114cefc550db738f` |
| Кандидат (release HEAD) | `e1c2849e9f7f85313ff7b8d4114cefc550db738f` |
| Tree кандидата | `313f7f77f33108a1256b245de9f38682f5c1e63c` |
| Diff base..кандидат | 8 путей, +717/−21 |

`git cherry-pick -x 5c472715b` применился чисто: без конфликтов, без ручных правок, автор/дата источника сохранены (`Henry <henry.case.202@gmail.com>`, `2026-12-01 17:12:49 +1200`), тело сообщения пустое, трейлер `(cherry picked from commit 5c472715b…)` добавлен. Над base ровно 2 коммита.

Дрейфа контекста не было: для обоих изменяемых путей blob в production-базе **совпадает** с blob родителя источника — `services/action_runtime.py` `f67fd76f…`, `services/tool_loop.py` `13cbd802…`; новый `tests/test_action_runtime_plan.py` в базе отсутствует (чистое `A`). Ветка `feat/ar-c2-plan-binding` не является потомком base, но перенесён ровно один коммит — сам AR-C2.

## Идентичность переноса

- `git diff --binary 56b82ab26 HEAD -- <3 пути>` **байт-идентичен** `git diff --binary 728bba786 5c472715b -- <те же 3 пути>`: SHA-256 `18a567e39dca1df695a7dbad13d2cd21b873c3784c04183e449584e9e0695113`, 42 652 байта (обе стороны, сравнение — прямое равенство байтов, не только хеша).
- Blob-ы кандидата совпадают с источником поштучно (карта «путь + blob SHA», SHA-256 карты `95d132b622ffb41546311a0260f3fb4c83d61a2253bf0908a1033a72c62b7727`):

```
services/action_runtime.py            a56ec8b31e3ab6bcb964f4be182d9358df9e004f  (base f67fd76f…)
services/tool_loop.py                 a38935e17b091e97261c89b5d711c5be9aa7e55c  (base 13cbd802…)
tests/test_action_runtime_plan.py     608ed262dadac162d78bf98d070dee3a344700a7  (в base отсутствует)
```

- Полный diff `56b82ab26..e1c2849e9`: SHA-256 `a1c7d8854d01df4e14f0648082ef874ce808d49c5600d5bf897e6bd58f2f7c63`, 205 377 байт (до добавления этого отчёта).
- `git diff --check 56b82ab26 HEAD` — **EXIT 0**; маркеров конфликтов в трёх перенесённых путях — 0.

## Полная identity `git diff --name-status 56b82ab26 HEAD` (до этого отчёта)

Ровно 8 путей: 6 `M`, 2 `A`; 8 файлов, +717/−21.

| Тип | Путь | Источник изменения |
|---|---|---|
| M | `services/action_runtime.py` | AR-C2 |
| M | `services/tool_loop.py` | AR-C2 |
| A | `tests/test_action_runtime_plan.py` | AR-C2 |
| M | `config/settings.py` | version-only |
| M | `plans/docs/param-registry-round1025.meta.md` | version-only |
| M | `tests/test_q07_field_stats.py` | version-only |
| M | `tools/ui_mod_acl_m4b2_status_e2e.py` | version-only |
| M | `tools/ui_mod_acl_m4b3_status_e2e.py` | version-only |

Арифметика: 3 пути AR-C2 (+708/−12) + 5 version-only путей (9/9) = 8; +708+9 = 717, −12−9 = −21. Этот отчёт — 9-й путь (единственный добавленный сверх переноса и bump).

## Изменения версии 2.58.286 -> 2.58.287

Отдельный commit `e1c2849e9`, 5 файлов / 9 вхождений (те же поверхности, что у `c262ca60c`):

| Файл | Вхождений |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`APP_VERSION`) |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Word-diff (`--word-diff=plain --word-diff-regex='[0-9.]+'`): ровно 9 хунков, в каждом только `[-2.58.286-]{+2.58.287+}`; ни одна изменённая строка не содержит ничего, кроме литерала версии. `HEAD (short)` в `.meta.md` намеренно не менялся — как во всех предыдущих bump-коммитах.

Независимая проверка «только литерал»: замена выполнена на уровне байтов (`bytes.replace`) с контролем ожидаемого числа вхождений; обратная замена `2.58.287 -> 2.58.286` в каждом из 5 файлов даёт blob, **побайтово равный** base-версии. BOM `EF BB BF` в `config/settings.py` сохранён (первые три байта файла — `efbbbf`).

## Проверки

Интерпретатор проекта `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (Python 3.12.0, pytest 9.1.1), запуск из worktree кандидата.

| Проверка | Результат |
|---|---|
| AR-C2: `pytest -q tests/test_action_runtime_plan.py` | **13 passed** (18.81 s) |
| `pytest -q tests/test_mca23_phase2.py` | **44 passed** (3.51 s) |
| Профиль 151: `pytest -q tests/test_tool_loop.py tests/test_tool_router.py tests/test_tool_schemas.py tests/test_action_runtime_contract.py` | **151 passed** (4.61 s) |
| Профиль 234: `pytest -q tests/test_direct_chat.py tests/test_tool_chains_round1026.py tests/test_smart_exec_evidence.py` | **234 passed** (18.25 s) |
| Профиль 126: `pytest -q tests/test_smart_exec_ab_round1114.py tests/test_smart_exec_evidence.py tests/test_tool_calling_round1015.py tests/test_agentic_events_round1026.py` | **126 passed** (6.56 s) |
| Объединённый профиль: `pytest -q tests/test_action_runtime_plan.py tests/test_mca23_phase2.py tests/test_tool_loop.py tests/test_tool_router.py tests/test_tool_schemas.py tests/test_action_runtime_contract.py` | **208 passed** (4.86 s) = 13+44+151 |
| AR-C1: `pytest -q tests/test_action_runtime_contract.py tests/test_tool_schemas.py` | **89 passed** (3.50 s) |
| `python -m compileall -q` (3 перенесённых пути + 4 Python-файла bump; `.meta.md` не компилируется) | EXIT 0 |
| `python -m tests.routes_contract --check` | `CHECK OK … соответствует web/api/routes.py`, EXIT 0 |
| runtime `APP_VERSION` (`import config.settings`) | `2.58.287` |
| `git diff --check 56b82ab26 HEAD` | EXIT 0 |

Состав профилей 151/234/126 восстановлен не по догадке, а по фактическим командам AR-C2-сборки (в очереди зафиксирован только итог «13/44/151/234/126»): те же три набора файлов воспроизводятся на кандидате **точным совпадением всех пяти чисел** (13 / 44 / 151 / 234 / 126) и объединённого 208. Набор `test_smart_exec_evidence.py` намеренно входит и в 234, и в 126 — как в исходном прогоне.

Предсуществующих падений в прогнанных наборах нет (0 failed, 0 error). Полный `pytest tests` не прогонялся.

## Отклонения и честные пробелы

- **Полный `pytest tests` не прогонялся** — как и в предыдущих механических сборках: покрытие соответствует назначенным наборам и затронутым поверхностям AR-C2 (`services/tool_loop.py`, `services/action_runtime.py`).
- **Визуальная проверка не выполнялась**: AR-C2 не трогает `web/**`; UI-приёмка слайса выполнялась на его собственном кандидате.
- **Live/E2E и реальные типизированные публикаторы не проверялись** — на момент AR-C2 их ещё нет (появляются в C3); это ограничение самого слайса, зафиксированное его ревью, а не регрессия сборки.
- **Deploy/effective-state не проверялись** — вне назначения задачи, за DevOps.
- **Сравнение с base по падениям не потребовалось**: в прогнанных наборах падений 0, поэтому NEW/CLOSED-множества пусты по построению.
- **Временных артефактов не осталось**: скрипты замены версии/identity и промежуточные выгрузки жили в `%TEMP%\opencode\…` и удалены после использования; worktree чист (`git status` пуст).
