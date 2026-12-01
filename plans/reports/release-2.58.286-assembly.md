# Release 2.58.286 — mechanical assembly (AR-C1 + version bump)

**Тип:** механическая сборка релиза (перенос одобренного AR-C1 + version-only bump). Продуктовые изменения не вносились.
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-286-arc1-df948ea4ba78-6e4cc568`, ветка `release/2.58.286`.
**Дата:** 2026-12-01. Push/deploy не выполнялись; `plans/progress_scope.json` и `plans/workflow_state.md` не изменялись.

## Кандидат

| Поле | Значение |
|---|---|
| Base (production 2.58.285) | `a4eaebc5e05cc149eec816d405b5efd4d9b661cb` (tree `b9c1afff384131fe38d42337c68d80b6c51a75a8`) |
| Источник — AR-C1 | `728bba786c06cd22ba1d2f53e1be87f769e9b688` (6 файлов, +1322/−4; tree `36afb9225175517e593605e9341fcbce2d32dac3`) |
| Родитель источника | `a5874553935e975c76f393679990b4037a587c32` (LP-12-C F1, уже доставлен в base как `3afd82516`) |
| Cherry-pick продукта | `bb577c3092044d2123c335af82ed98be3351a97a` |
| Version-only commit | `c262ca60c5a079e8cb77f18be06b297e82e7c05d` |
| Кандидат (release HEAD до этого отчёта) | `c262ca60c5a079e8cb77f18be06b297e82e7c05d` |
| Tree кандидата | `a3353299c03cd29d9c9c1c45d283a5fa9e130521` |
| Diff base..кандидат | 11 путей, +1331/−13 |

`git cherry-pick 728bba786` применился чисто: без конфликтов, без ручных правок, автор/дата источника сохранены, тело сообщения пустое (как у предыдущих cherry-pick `0594d789e`/`3afd82516`).

Отсутствие дрейфа доказано заранее: `git diff --name-status a4eaebc5e a58745539 -- services/action_runtime.py services/capability_registry.py services/tool_result.py services/tool_router.py tests/test_action_runtime_contract.py tests/test_tool_schemas.py` — пусто, т.е. контекст всех шести затрагиваемых путей в production-базе совпадает с контекстом родителя AR-C1. Ветка `feat/ar-c1-action-contract` отведена от LP-12-C-ветки (не ancestor base), но перенесён ровно один коммит — сам AR-C1.

## Идентичность переноса

- `git diff --binary 728bba786^ 728bba786` **байт-идентичен** `git diff --binary a4eaebc5e bb577c309`: SHA-256 `b1391679be0d3a9b1c3ef0b42738f4bd9944dfc6d7a15699fc24f3cf7815cc21`, 89 640 байт (обе стороны).
- Карта «путь + blob SHA» для 6 путей AR-C1: кандидат == источник, SHA-256 `cc71d10918dc74e284b297e697e2c23abdbf4d82b278ce6a40a647071eb19db6` (одинакова для `728bba786:<path>` и `c262ca60c:<path>`).
- Все 6 blob-ов совпадают поштучно (кандидат = источник = `728bba786`):

```
services/action_runtime.py           f67fd76f320a2d4f55ab9c1a5fbbd278e27af256
services/capability_registry.py      ea8862ac19d963852ffa147761323a7a3d453ca9
services/tool_result.py              4911b123005731b58392cbe1ad19bcb381cde3e9
services/tool_router.py              06272c27c76972fd1330df574503a93bb50ee2b4
tests/test_action_runtime_contract.py 15c1c717a582edadedf805bc432b7fb8c6392387
tests/test_tool_schemas.py           8b2298572bba11c341edef60a39e55209ce06b9f
```

- Полный diff `a4eaebc5e..c262ca60c`: SHA-256 `4bb94d0c18b70b4d7dfadc7c82f05583e1d8075180dab5ce124f76a9b2886b34`, 437 197 байт. Поверх — только этот отчёт.
- `git diff --check a4eaebc5e HEAD` — **EXIT 0**.

## Полная identity `git diff --name-status a4eaebc5e HEAD` (до этого отчёта)

Ровно 11 путей: 9 `M`, 2 `A`; 11 файлов, +1331/−13.

| Тип | Путь |
|---|---|
| A | `services/action_runtime.py` |
| A | `tests/test_action_runtime_contract.py` |
| M | `services/capability_registry.py` |
| M | `services/tool_result.py` |
| M | `services/tool_router.py` |
| M | `tests/test_tool_schemas.py` |
| M | `config/settings.py` |
| M | `plans/docs/param-registry-round1025.meta.md` |
| M | `tests/test_q07_field_stats.py` |
| M | `tools/ui_mod_acl_m4b2_status_e2e.py` |
| M | `tools/ui_mod_acl_m4b3_status_e2e.py` |

Арифметика: 6 путей AR-C1 (+1322/−4) + 5 version-only путей (9/9) = 11; +1322+9 = 1331, −4−9 = −13. Этот отчёт — 12-й путь (единственный добавленный сверх переноса и bump).

## Изменения версии 2.58.285 -> 2.58.286

Отдельный commit `c262ca60c`, 5 файлов / 9 вхождений (те же поверхности, что у `5096243e4`):

| Файл | Вхождений |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`APP_VERSION`) |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Word-diff (`--word-diff=plain`): ровно 9 удалённых и 9 добавленных токенов версии, иных изменений нет; ни одна изменённая строка не содержит ничего, кроме литерала `2.58.285` -> `2.58.286` (проверено фильтром по строкам диффа). `HEAD (short)` в `.meta.md` намеренно не менялся — как во всех предыдущих bump-коммитах.

Независимая проверка «только литерал»: обратная замена `2.58.286 -> 2.58.285` в каждом из 5 файлов даёт blob, побайтово равный base-версии — `config/settings.py 42d7ca99`, `.meta.md b70f1953`, `test_q07_field_stats.py 4739c1c9`, `ui_mod_acl_m4b2_status_e2e.py 9ec597eb`, `ui_mod_acl_m4b3_status_e2e.py f3efe2b1`. Замена выполнялась на уровне байтов (`bytes.replace`) с контролем ожидаемого числа вхождений, поэтому BOM `EF BB BF` в `config/settings.py` сохранён (проверено: первые три байта файла — `EF BB BF`; в 2.58.285 такая же правка потребовала отдельного восстановления — здесь дефект не возникал).

Patch version-commit: SHA-256 `da00a8032516f58c6841809b6aa9a2d0935cbf58bcb697899bc81aff87ad7feb`, 347 557 байт.

## Проверки

Интерпретатор проекта `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (Python 3.12.0, pytest 9.1.1), запуск из worktree кандидата.

| Проверка | Результат |
|---|---|
| AR-C1: `pytest -q tests/test_action_runtime_contract.py tests/test_tool_schemas.py` | **89 passed** (73 + 16; 11.41 s) |
| Профиль «action + tool-loop/dispatch» (9 файлов: `test_tool_router`, `test_tool_loop`, `test_tool_calling_round1015`, `test_tool_chains_round1026`, `test_tool_coordinator_round1026`, `test_caps_tool_results`, `test_mca11_tool_result_round1028`, `test_action_runtime_contract`, `test_tool_schemas`) | **341 passed** (10.24 s) |
| Профиль «capability registry/adapters/gates» (7 файлов: `test_soul1_capability_registry`, `test_soul1_capability_fallbacks`, `test_soul1_capability_intent`, `test_mod_acl_ux_01_m21_adapters`, `test_mod_acl_ux_01_m21_gates`, `test_lp12b_social_selection`, `test_param_sensitivity_registration`) | **177 passed** (13.13 s) |
| Профиль «core route/decision/agentic» (4 файла: `test_unified_core_route_coverage`, `test_decision_making_round1026`, `test_agentic_ai_round1020`, `test_smoke_round1016_tool_loop`) | **158 passed** (6.32 s) |
| `pytest -q tests/test_webapp_api.py` (API-поверхность на изменённом `settings.py`) | **171 passed**, 1 pre-existing deprecation warning (22.89 s) |
| `python -m compileall -q services/action_runtime.py services/capability_registry.py services/tool_result.py services/tool_router.py tests/test_action_runtime_contract.py tests/test_tool_schemas.py config/settings.py` | EXIT 0 |
| `python -m tests.routes_contract --check` | `CHECK OK … соответствует web/api/routes.py`, EXIT 0 |
| runtime `APP_VERSION` (`import config.settings`) | `2.58.286` |
| `git diff --check a4eaebc5e HEAD` | EXIT 0 |

Предсуществующих падений в прогнанных наборах нет (0 failed). Полный `pytest tests` не прогонялся — как и в предыдущих механических сборках: покрытие соответствует назначенным наборам и затронутым поверхностям AR-C1.

## Отклонения и честные пробелы

- **Наборы «233/158/147» не воспроизведены как именованные профили**: в репозитории нет ни манифеста профилей, ни профильного раннера (`tools/*profile*`, `pytest.ini`/`pyproject` секции отсутствуют). Вместо угадывания чисел прогнаны три связных эквивалентных набора по затронутым поверхностям — 341 / 177 / **158** (158 совпал с ожидаемым значением точно), плюс фокус AR-C1 89. Это расхождение в форме проверки, не в охвате: те же файлы, что затрагивает `services/tool_router.py`, `services/capability_registry.py`, `services/tool_result.py`.
- **Полный `pytest tests` не прогонялся** (долгие/сетевые pre-existing кейсы вне назначения механической сборки).
- **Визуальная проверка не выполнялась**: AR-C1 не трогает `web/**`; UI-приёмка слайса выполнялась на его кандидате.
- **Deploy/effective-state не проверялись** — вне назначения задачи, за DevOps.
- **Сравнение с base по падениям не потребовалось**: в прогнанных наборах падений 0, поэтому NEW/CLOSED-множества пусты по построению.
- **Промежуточных/временных артефактов не осталось**: скрипт замены версии и временный каталог обратной проверки жили в `%TEMP%\opencode\…` и удалены после использования; worktree чист (`git status` пуст).
