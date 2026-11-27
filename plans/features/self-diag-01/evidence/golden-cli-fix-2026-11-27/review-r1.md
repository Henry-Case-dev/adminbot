# SELF-DIAG-01 — независимое ревью r1: bootstrap golden CLI

| Поле | Значение |
|---|---|
| Кандидат | `815087f784a3a3c3988a8c33d041342d91ef5705` (`fix/selfdiag-golden-cli`) |
| База | `aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9` (2.58.255) |
| Worktree | `WorkspaceData/worktrees/.../self-diag-01-0ccfa8fbf52b-3aa8ffd0` (чистый на момент ревью) |
| Evidence | `plans/features/self-diag-01/evidence/golden-cli-fix-2026-11-27/index.md`, sha256 `5c89b56b4a4388faecc65231843d0c82b7e91f53c95219c8d3b95eedf7ca4bfc` (commit `167b5ebc3`) |
| Ревьюер | `ses_de526fdd0fferT6gXrBIJ7uraU` (не автор кандидата) |
| Вердикт | **APPROVED_FOR_RELEASE** |

## Что проверено лично

Диф `aa4e9098a..815087f78` — ровно два файла: `scripts/record_self_diag_golden.py` (+7) и
`tests/test_record_self_diag_golden.py` (+56/-2). Ни версии, ни схемы, ни payload аналитики, ни
requirements/plans, ни зависимостей не меняется (`config/`, `migrations/`, `services/` — 0 строк).

### 1. Минимальность и безопасность bootstrap

```python
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
```

- Конвенция репозитория: `scripts/run_golden_questions.py:25` и
  `scripts/disable_dm_heavy_modules.py:27-30` добавляют корень тем же способом. Кандидат даже
  аккуратнее — с проверкой `not in`.
- Корень содержит только пакеты проекта (`services`, `config`, `web`, `handlers`, `filters`,
  `SmartModule`, `tests`, `tools`) и файлы `bot.py`, `manage.py`, `conftest.py`, `_sim_real.py`,
  `check_remote_bot.py`, `debug_remote.py`, `deploy_v2.9.2.py`. Пересечение с top-level именами
  установленных пакетов `.venv` — пусто; stdlib-имён среди них нет, так что перекрытия нет.
- `sys.path` модифицируется после всех модульных импортов скрипта (argparse/asyncio/…) и до первого
  локального импорта; сама вставка не содержит импорта, циклических зависимостей не создаёт.
- `-m`-форма не ломается: при запуске из корня путь уже в `sys.path`, вставка не выполняется
  (в худшем случае — безвредный дубликат при ином написании пути). Проверено фактически (ниже).
- Скрипт больше нигде не импортируется в рантайме (grep по репозиторию без `plans/`: только тест и
  docstring), поэтому import-time сайд-эффект не задевает приложение.

### 2. Воспроизведение обеих форм запуска (чужие cwd, внешний golden-модуль с `services`)

Внешний golden брался буквально из константы `FOREIGN_GOLDEN` теста (извлечён через `ast`), архив
дерева — `git archive <sha>` в `%TEMP%`, env без `PYTHONPATH`.

| Сценарий | rc | Итог |
|---|---|---|
| tip, plain path, чужой cwd | 0 | `cases=1 passed=1 failed=0 ... code=815087f78...` |
| tip, `-m` из корня | 0 | `cases=1 passed=1 ...` |
| base `aa4e9098a`, plain path, чужой cwd | **2** | `metadata error: golden set import failed: ModuleNotFoundError` |
| base `aa4e9098a`, `-m` из корня | 0 | `cases=1 passed=1` — объясняет, почему релизный прогон 2.58.255 прошёл |
| tip-копия без блока bootstrap, plain path | **2** | тот же `ModuleNotFoundError` |

Сквозной реальный golden-набор на tip (`--dry-run`, 37 кейсов, без LLM/сети):

| Форма | Итог |
|---|---|
| plain path из чужого cwd | rc=0, `cases=37 passed=37 failed=0 skipped=0 error=0 false_diagnosis=0` |
| plain path из корня | rc=0, те же 37/37 |
| `-m` из корня | rc=0, те же 37/37 |

Записанное поведение (событие `self_diag_golden_run`) не затрагивается: при `--dry-run` запись не
выполняется, а диф не меняет ни payload, ни `_record_event`.

### 3. Тест: дискриминирует ли?

- Тест в копии tip-дерева с удалённым bootstrap: `1 failed`, `assert 2 == 0` + `metadata error:
  golden set import failed: ModuleNotFoundError` (строки 155-156 теста).
- Тот же тест в копии base-дерева `aa4e9098a`: `1 failed in 3.42s`, `assert 2 == 0`, тот же stderr.
- Тот же тест в немодифицированной копии tip: `1 passed in 6.96s`.
- Полный файл на tip: `4 passed in 5.06s`.

То есть тест падает именно из-за отсутствия бутстрапа, а не из-за окружения, и проверяет обе
формы запуска. `env.pop("PYTHONPATH")` исключает подмену через переменную окружения.

### 4. Оценка `stdin=DEVNULL` / явных `PIPE` (коммит `815087f78`)

- Изменение только в тестовом хелпере `_run_cli`; утверждения не тронуты (`returncode`, `cases=`,
  `passed=`, отсутствие `metadata error`).
- Оно не маскирует продуктовый дефект: тест запускает реальный скрипт и проверяет его rc/вывод;
  внутренний `_run_pytest` скрипта по-прежнему `capture_output=True`, и любая его ошибка всплывёт
  как rc=2/`pytest rc=`.
- `capture_output=True` в репозитории используется ещё в 15 тестах (node/git), так что это локальная
  стабилизация конкретного Windows-раннера, а не системное утверждение.
- `WinError 6` в этом окружении не воспроизведён: версия теста из `c7d8e59c1` (с `capture_output=True`)
  прошла 1 прогон. Это не опровергает прежнее наблюдение (флейк), но и не даёт подтверждения причины;
  на решении не сказывается.
- Вывод: правомерное исправление окружения, не скрывающее продукт.

### 5. Прогоны (точные счётчики)

| Команда | Результат |
|---|---|
| 3 набора: `test_record_self_diag_golden.py`, `test_self_diag_samples.py`, `test_self_diag_analytics_sources.py` | **20 passed in 7.40s** |
| 4 набора (+ `test_self_diag_golden.py`) | **59 passed in 10.78s** |
| `test_record_self_diag_golden.py` | **4 passed in 5.06s** |
| `test_self_diag_golden.py` ×3 | **39 passed** каждый раз |

### 6. Base-red parity (8 файлов из `d6-implementation-2026-11-27/base-red-compare.json`)

Собственный прогон на tip: **10 failed, 170 passed in 14.07s**. Новых красных — 0; все 10 входят в
зафиксированные 12. Совпало имя-в-имя:

- `test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched`
- `test_mod_acl_ux_01_m4_module_params.py::test_js_fixture_matches_live_contract`
- `test_outgoing_guard_round1022.py::TestSendPointsCoverage::test_every_send_point_is_registered_or_allowlisted`
- `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
- `test_status_section_ui_merge_round1019.py::TestStatusSectionMerge::test_mode_version_line_removed`
- `test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools`
- `test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff`
- `test_unified_image_request_round1026.py::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline`
- `test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged`
- `test_webapp_f9_round1025.py::TestInvariants::test_secrets_count_28`

Пропали два записанных красных — оба `TestTelegramSendWrappers::test_send_rich_message_*`
(окруженческая зависимость исходного base-red, кандидат их не импортирует). Evidence описывает это
же расхождение; подтверждаю независимо.

### 7. Чистота и production

- `git status --porcelain` в worktree пуст; работал только в `%TEMP%`-копиях, продуктовые файлы не
  правил.
- Ветка содержит только 2 коммита и 2 файла; evidence-коммиты (`f9755743b`, `167b5ebc3`) — только
  документация на `master`, не продуктовый код.
- Деплоя, рестарта, записей в настройки/БД и production-файлов не было; production остаётся
  `aa4e9098a` (2.58.255) по deploy evidence. Кандидат не меняет деплой-путь.

## Оценка evidence (включая раскрытие авторства восстановления)

- sha256 текущего файла совпал с указанным финальным `5c89b56b…`; более ранний `505e72c0…`
  соответствует blob из `f9755743b` (восстановленное evidence + addendum) — файл законно дополнен
  позже секцией Builder, это не подмена.
- Addendum честно говорит: хвост `815087f78` сделан при восстановлении Orchestrator'ом, независимое
  ревью обязательно; числа (20 passed, RED, 37/37) и «known base-red не перепрогонялся» помечены как
  не перепроверенные в том проходе. Это адекватное раскрытие, не завышение.
- Финальная секция утверждает, что сессия Builder возобновилась и выполнила проверки на итоговом tip.
  Личность исполнителя я не могу подтвердить, но все заявленные в ней числа я воспроизвёл
  независимо (RED `1 failed`/`assert 2 == 0`; 4/4 и 59/59; 10 failed/170 passed, все 10 из 12; три
  формы CLI 37/37; sha256 скрипта `37afaadc…` совпал с диском). Содержательного завышения нет.
- Единственные не воспроизведённые мной наблюдения — однократный «холодный» 36/37 и `WinError 6`.
  Оба самим evidence помечены как environment-наблюдения вне скоупа; ни одно не влияет на контракт
  bootstrap и не является основанием не выпускать CLI-фикс. Мой прогон: 3×39 passed в golden-наборе и
  37/37 через CLI — повторить 36/37 не удалось.
- Мелкий дефект документации: таблица «Привязка» в начале всё ещё указывает Tip `c7d8e59c1`, хотя
  addendum и финальная секция явно называют `815087f78`. Не блокирует (ниже, backlog).

## Findings

Блокирующих находок нет.

```json
{
  "verdict": "APPROVED_FOR_RELEASE",
  "candidate": "815087f78",
  "candidate_full": "815087f784a3a3c3988a8c33d041342d91ef5705",
  "base": "aa4e9098a",
  "base_full": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
  "blocking": [],
  "backlog_only": [
    {
      "id": "GC-R1-B1",
      "type": "documentation",
      "where": "evidence index.md, table 'Привязка', Tip",
      "expected": "итоговый tip 815087f78",
      "actual": "указан c7d8e59c1; исправлено в addendum и финальной секции, но шапка не обновлена",
      "impact": "косметика, риск путаницы при цитировании шапки"
    },
    {
      "id": "GC-R1-B2",
      "type": "observation",
      "where": "test_self_diag_golden.py golden-набор",
      "expected": "стабильные 37/37",
      "actual": "однократный 36/37 в evidence; мной не воспроизведён (3x39 passed, CLI 37/37)",
      "impact": "вне скоупа bootstrap; наблюдать, не блокирует"
    },
    {
      "id": "GC-R1-B3",
      "type": "test-harness",
      "where": "tests/test_record_self_diag_golden.py::_run_cli",
      "expected": "стабильный вызов subprocess на Windows-раннере",
      "actual": "ранее WinError 6 с capture_output=True; мной не воспроизведён на старой версии (1 pass)",
      "impact": "изменение assertion-нейтрально; не скрывает продукт"
    },
    {
      "id": "GC-R1-B4",
      "type": "convention",
      "where": "scripts/record_self_diag_golden.py",
      "expected": "bootstrap как в run_golden_questions.py / disable_dm_heavy_modules.py",
      "actual": "модульный import-time side effect (вставка ROOT в sys.path) — та же конвенция репозитория",
      "impact": "приемлемо, скрипт нигде не импортируется приложением"
    }
  ],
  "checks": {
    "diff_files": ["scripts/record_self_diag_golden.py", "tests/test_record_self_diag_golden.py"],
    "diff_numstat": {"scripts/record_self_diag_golden.py": "+7/-0", "tests/test_record_self_diag_golden.py": "+56/-2"},
    "no_version_schema_payload_change": true,
    "no_requirements_map_change": true,
    "top_level_shadow_of_installed_packages": [],
    "cli_plain_foreign_cwd": {"rc": 0, "cases": 1, "passed": 1},
    "cli_module_form": {"rc": 0, "cases": 1, "passed": 1},
    "cli_base_plain_foreign_cwd": {"rc": 2, "error": "ModuleNotFoundError"},
    "cli_tip_without_bootstrap": {"rc": 2, "error": "ModuleNotFoundError"},
    "real_cli_37_cases": {"plain_foreign_cwd": "37/37 rc=0", "plain_root": "37/37 rc=0", "module_form": "37/37 rc=0"},
    "test_on_base_tree": "1 failed (assert 2 == 0, ModuleNotFoundError)",
    "test_on_tip_tree": "1 passed",
    "test_on_mutated_tip_without_bootstrap": "1 failed (assert 2 == 0, ModuleNotFoundError)",
    "suites_3": "20 passed in 7.40s",
    "suites_4": "59 passed",
    "record_suite": "4 passed",
    "golden_suite_3x": "39 passed x3",
    "base_red_8_files": {"result": "10 failed, 170 passed in 14.07s", "new_red": 0, "recorded_red": 12, "disappeared": 2},
    "old_capture_output_test_version": "1 passed (WinError 6 not reproduced)",
    "script_sha256": "37afaadc279a1dc965bbe3f8f4ff8ea5fe483681c7f5a2e4fcb2857a2b7451ae",
    "evidence_sha256": "5c89b56b4a4388faecc65231843d0c82b7e91f53c95219c8d3b95eedf7ca4bfc",
    "production_write": false,
    "deploy_or_restart": false
  },
  "reviewer_session": "ses_de526fdd0fferT6gXrBIJ7uraU"
}
```

## Команды (сокращённо)

```bash
git diff aa4e9098a..815087f78
git archive aa4e9098a | tar -x -C %TEMP%/selfdiag-review-r1/base_tree
git archive 815087f78 | tar -x -C %TEMP%/selfdiag-review-r1/tip_tree
python <foreign_cwd>/scripts/record_self_diag_golden.py --dry-run --golden-tests foreign_golden.py
python -m scripts.record_self_diag_golden --dry-run
python -m pytest tests/test_record_self_diag_golden.py tests/test_self_diag_samples.py tests/test_self_diag_analytics_sources.py -q
python -m pytest tests/test_record_self_diag_golden.py tests/test_self_diag_golden.py tests/test_self_diag_samples.py tests/test_self_diag_analytics_sources.py -q
python -m pytest <8 base-red files> -q --tb=no
```

## Ограничения доказательства

- Копии base/tip в `%TEMP%` без `.git` и `.env`: для `--dry-run` это корректно, `code_sha/dirty`
  равны `None`; на реальном worktree все три формы дали `code=815087f78… dirty=False`.
- Авторство восстановительного хвоста проверяется только по раскрытию Orchestrator/Builder; мной
  подтверждены результаты, а не личности сессий.
- Production-поведение не проверялось (нет деплоя в этом ревью); вердикт относится к кандидату
  `815087f78`, не к продакшену.