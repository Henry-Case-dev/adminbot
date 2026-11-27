# SELF-DIAG-01 — golden CLI: запуск по пути скрипта (2026-11-27)

Корректирующий дефект, найденный при деплое 2.58.255: документированный и
поставляемый CLI `scripts/record_self_diag_golden.py` не запускался напрямую.
Исправление кода без деплоя, без записи в production и без изменения поведения.

## Привязка

| Поле | Значение |
|---|---|
| База | `aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9` (2.58.255, `release/selfdiag-d6-2.58.255`) |
| Ветка | `fix/selfdiag-golden-cli` |
| Tip (исходный) | `c7d8e59c18a1dac2f154db637df89ee50b27fb81` |
| Tip (актуальный) | `815087f784a3a3c3988a8c33d041342d91ef5705` (стабилизация теста, см. дополнение ниже) |
| Worktree | `WorkspaceData/worktrees/.../self-diag-01-0ccfa8fbf52b-3aa8ffd0` (чистый) |
| Окружение | Windows, `.venv` Python 3.12.0, pytest 9.1.1 |

## Дефект

```
python scripts/record_self_diag_golden.py --dry-run
self-diag golden: metadata error: golden set import failed: ModuleNotFoundError
RC=2
```

Причина (точная, без маскирующего обработчика): `load_cases` импортирует
`tests/test_self_diag_golden.py`, который на строке 45 делает
`from services import chat_params`. При запуске по пути скрипта Python кладёт в
`sys.path` каталог `scripts/`, а не корень репозитория:

```
File "...\tests\test_self_diag_golden.py", line 45, in <module>
    from services import chat_params
ModuleNotFoundError: No module named 'services'
```

`python -m scripts.record_self_diag_golden` работал, потому что `-m` кладёт в
`sys.path` текущий каталог (корень репозитория), — поэтому релизный golden-прогон
2.58.255 использовал модульную форму без правки кода. Документированный прямой
вызов при этом падал.

## Исправление

`scripts/record_self_diag_golden.py` (+7 строк, без изменения логики):

```python
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
```

Это существующая конвенция репозитория: `scripts/run_golden_questions.py` и
`scripts/disable_dm_heavy_modules.py` добавляют корень так же. Дубликат пути не
создаётся (проверка `not in`), корень содержит только модули проекта и не
перекрывает stdlib; новых зависимостей нет.

`tests/test_record_self_diag_golden.py` (+54/-2): регрессионный тест
`test_cli_runs_as_plain_script_and_as_module` — subprocess-вызов по абсолютному
пути скрипта из временного (чужого) cwd с внешним golden-модулем, который
импортирует `services` из корня, плюс та же проверка для `-m`-формы.

## RED → GREEN

Один и тот же тест, база и исправленный код:

| Состояние | Команда | Результат |
|---|---|---|
| RED (база `aa4e9098a`, правка скрипта отсутствует) | `python -m pytest tests/test_record_self_diag_golden.py::test_cli_runs_as_plain_script_and_as_module -q` | `1 failed in 4.51s`; `assert 2 == 0`, stderr `self-diag golden: metadata error: golden set import failed: ModuleNotFoundError` |
| GREEN (tip `c7d8e59c1`) | `python -m pytest tests/test_record_self_diag_golden.py -q` | `4 passed in 5.21s` |

## Сквозная проверка CLI (tip `c7d8e59c1`, реальный golden-набор)

| Вызов | cwd | Результат |
|---|---|---|
| `python <worktree>/scripts/record_self_diag_golden.py --dry-run` | чужой временный каталог | rc=0, `cases=37 passed=37 failed=0 ... false_diagnosis=0` |
| `python scripts/record_self_diag_golden.py --dry-run` | корень worktree | rc=0, те же 37/37 |
| `python -m scripts.record_self_diag_golden --dry-run` | корень worktree | rc=0, те же 37/37 |

`dirty=True` в выводе — ожидаемо: прогон выполнялся на worktree с
незакоммиченными на тот момент правками; `code=aa4e9098a...`.

## Прогоны затронутых наборов

| Набор | Результат |
|---|---|
| `tests/test_record_self_diag_golden.py` | 4 passed |
| `tests/test_record_self_diag_golden.py` + `tests/test_self_diag_golden.py` + `tests/test_self_diag_analytics_sources.py` + `tests/test_self_diag_samples.py` | 59 passed in 10.48s |

## Base-red parity (8 файлов из `evidence/d6-implementation-2026-11-27/base-red-compare.json`)

Результат на исправленном tip: `10 failed, 170 passed in 16.07s`.

Набор падений — подмножество зафиксированных 12, **новых красных нет**:

- `test_outgoing_guard_round1022.py::TestSendPointsCoverage::test_every_send_point_is_registered_or_allowlisted`
- `test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff`
- `test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools`
- `test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged`
- `test_unified_image_request_round1026.py::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline`
- `test_webapp_f9_round1025.py::TestInvariants::test_secrets_count_28`
- `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
- `test_mod_acl_ux_01_m4_module_params.py::test_js_fixture_matches_live_contract`
- `test_status_section_ui_merge_round1019.py::TestStatusSectionMerge::test_mode_version_line_removed`
- `test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched`

Отличие от записи 12: два `TestTelegramSendWrappers::test_send_rich_message_*`
(`test_outgoing_guard_round1022.py`) в текущем окружении проходят (27 passed,
1 failed при отдельном прогоне файла). Это environment/import-зависимость
исходного base-red, а не следствие правки: изменённые файлы эти тесты не
импортируют, и набор красных только уменьшился.

## Наблюдения (вне скоупа, без правок)

- Первый «холодный» прогон `-m ... --dry-run` в новом worktree дал
  `cases=37 passed=36 failed=1`; три последующих прогона и прямой
  `pytest tests/test_self_diag_golden.py` — 37/37 и 39 passed соответственно.
  Однократное наблюдение не воспроизведено; к правке `sys.path` отношения не
  имеет (правка касается только импорта корня), в скоуп не включалось.
- Каноническая `master` (`458bc29fd`) не содержит историю release-ветки
  `release/selfdiag-d6-2.58.255`; исправление базируется на выложенном
  `aa4e9098a`, как указано в задании. Ветку `master` это не меняет, кроме
  коммита с этим evidence.

## Изменённые файлы

```
scripts/record_self_diag_golden.py    |  7 +++++
tests/test_record_self_diag_golden.py | 54 +++++++++++++++++++++++++++++++++--
```

## Воспроизведение

```bash
git worktree add <path> -b fix/selfdiag-golden-cli aa4e9098a
cd <path>
python scripts/record_self_diag_golden.py --dry-run          # было: rc=2 metadata error
python -m pytest tests/test_record_self_diag_golden.py -q    # 4 passed
```

## Рабочие артефакты

- Worktree с кандидатом оставлен для независимого ревью; удержание зафиксировано
  в `cleanup_retained.json` рядом с этим файлом (`unit-check`:
  `handoff_accounted=true`, `unaccounted_count=0`). Событие освобождения — вердикт
  ревью и решение об интеграции ветки.
- Временный run-каталог с логами прогонов закрыт (`run-close --apply`,
  `removed=1`); результаты сохранены в этом файле.

## Дополнение после перезапуска сервера (2026-11-27)

Оригинальная сессия Builder была прервана перезапуском сервера уже после того, как она закоммитила
`c7d8e59c1` (сам бутстрап и тест) и это evidence. При восстановлении в той же ветке остался один
незакоммиченный хвост: тест использовал `capture_output=True` и на этом раннере падал с известным
Windows `WinError 6` (невалидный унаследованный stdin). Хвост закрыт коммитом `815087f78`
(`stdin=DEVNULL`, явные `PIPE`, логика утверждений не менялась), поэтому итоговый tip ветки —
`815087f78`, а не `c7d8e59c1`.

Проверено при восстановлении:

- обе формы запуска из постороннего каталога с внешним golden-модулем, импортирующим `services`:
  `rc=0`, `cases=1 passed=1 failed=0 skipped=0 error=0 false_diagnosis=0`;
- RED-дискриминатор: при временно убранном бутстрапе новый тест падает (`1 failed`), файл восстановлен
  побайтно (sha256 диска == sha256 git-блоба `37afaadc…`);
- три затронутых набора (`test_record_self_diag_golden.py`, `test_self_diag_samples.py`,
  `test_self_diag_analytics_sources.py`): **20 passed**;
- known base-red в этом проходе не перепрогонялся: изменение касается одного скрипта и одного теста и не
  затрагивает общий runtime-путь; набор base-red для 2.58.255 зафиксирован прежним evidence как неизменный
  (12 failed, те же имена).

Авторство восстановительного хвоста — Orchestrator, поэтому независимое ревью обязательно: ревьюер не
является автором изменения.

## Проверки Builder после восстановления (итоговый tip `815087f78`)

Оригинальная сессия Builder возобновлена; ниже — фактически выполненные на итоговом tip проверки,
закрывающие то, что в дополнении выше помечено как не перепроверенное.

- **Итоговый tip:** `815087f784a3a3c3988a8c33d041342d91ef5705` (`fix/selfdiag-golden-cli`), worktree
  чистый (`git status --porcelain` пуст), база `aa4e9098a`.
- **RED на финальной редакции теста** (дискриминирующая проверка в одноразовом detached-worktree на
  `aa4e9098a` с побайтно скопированным тестом, без правки бутстрапа):
  `1 failed in 5.63s`, `assert 2 == 0`, stderr `self-diag golden: metadata error: golden set import
  failed: ModuleNotFoundError`.
- **GREEN на `815087f78`:** четыре затронутых набора (`test_record_self_diag_golden.py`,
  `test_self_diag_golden.py`, `test_self_diag_analytics_sources.py`, `test_self_diag_samples.py`) —
  `59 passed in 10.69s`; отдельно `test_record_self_diag_golden.py` — 4 passed.
- **Base-red parity на `815087f78`** (те же 8 файлов из `d6-implementation-2026-11-27/base-red-compare.json`):
  `10 failed, 170 passed in 16.07s`; все 10 имён входят в зафиксированные 12, новых красных нет.
  Два `TestTelegramSendWrappers::test_send_rich_message_*` в этом окружении проходят — environment-
  зависимость исходного base-red, не связанная с правкой (см. раздел выше).
- **Сквозной CLI на `815087f78`:** те же три формы запуска (plain-путь из чужого cwd, plain-путь из
  корня, `-m`) — `rc=0`, `cases=37 passed=37 failed=0 ... false_diagnosis=0`.
