# SELF-DIAG-01 D6 — реализация `SD1-D6-19` / `SD1-D6-20`

Роль: Builder. Дата: 2026-11-27. Задание: реализовать утверждённый контракт
двух аналитических строк. Деплой/рестарт/запись в прод **не выполнялись**.

```json
{
  "artifact_schema": "self-diag-01/d6-implementation-v1",
  "contract": {
    "path": "plans/features/self-diag-01/evidence/d6-19-d6-20-contract-2026-11-27.md",
    "sha256": "e8510f093979b97e1f0e8368b742792ee67b9867d5cd53a5507b791e5e808f8a"
  },
  "planning_root": "C:\\Code\\Python\\adminbot",
  "base_commit": "10f389d74674edb7b743384e0a0695e825189f43",
  "base_version": "2.58.254",
  "branch": "feat/selfdiag-d6-analytics",
  "tip": "5ebdb98b30c4236bcdd074002797edd457bf3b13",
  "worktree": "C:\\Users\\main\\.config\\opencode\\WorkspaceData\\worktrees\\c742e4de9e92c489\\self-diag-01-0ccfa8fbf52b-fbaf7c20",
  "migration": {
    "from": 48,
    "to": 49,
    "step": "self_diag_samples_v49",
    "table": "self_diag_samples",
    "index": "idx_self_diag_samples_ts(ts)",
    "additive_only": true,
    "backfill": false,
    "ddl_owner": "services/self_diag_samples.py"
  },
  "tests": {
    "new_19_passed": 19,
    "adjacent_12_files_passed": 280,
    "golden_set_passed": 39,
    "known_base_red_files": 8,
    "known_base_red_failed_candidate": 12,
    "known_base_red_failed_base": 12,
    "known_base_red_parity": true,
    "red_proof": [
      {"id": "RED-A", "mutation": "first CPU sample NULL -> 0.0", "test": "T2", "result": "1 failed"},
      {"id": "RED-B", "mutation": "empty store db_growth_bytes -> 0", "test": "T7", "result": "1 failed"}
    ]
  },
  "routes_pin": {
    "name": "ROUTES_SHA256_F11",
    "previous": "677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719",
    "new": "6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30",
    "reason": "served web/api/routes.py bytes changed: body of the existing GET /api/status/self-diagnosis gained the six analytics blocks and stored samples; no new routes/decorators/paths, route inventory delta 0"
  },
  "ui": {
    "engine": "Playwright + installed Google Chrome (channel=chrome)",
    "independent_browser": "Brave via browse extension (text readback)",
    "viewports": ["1440x900", "390x844 (mobile block captured at 390 wide, taller canvas)"],
    "states": ["no-history", "with-data", "unavailable"],
    "console_or_page_errors": 0,
    "post_requests": 0,
    "horizontal_overflow_px": 0
  },
  "parked": [
    "hypothesis share (no producer in services/handlers/web; response is hypothesis=null, hypothesis_available=false, note=no_hypothesis_producer)",
    "PostgreSQL database size (db_scope=sqlite)",
    "charts/sparklines/new dashboard",
    "backfill of past history",
    "live observed/code-check numbers until a real diagnostic run happens",
    "post-deploy E2/E3/E4 checks (no deploy in this assignment)"
  ]
}
```

## 1. Что сделано (продуктовое поведение)

### `SD1-D6-19` — аналитика диагностики (4/5 подметрик + честный парк)

| Подметрика | Источник | Реализация |
|---|---|---|
| инциденты по подсистемам | `mca_incidents` | `analytics.incidents`: активные по `COALESCE(pipeline_type, process_id)`, `unacknowledged`, `repeats`, `worst_severity` (порядок CRITICAL>ERROR>WARN>INFO), `in_window`; `scope="job_watchdog"` — стор наполняет только watchdog задач |
| ошибки по компонентам | `mca_events level='ERROR'` | отдельная ось `errors_by_component` (top-10), не инциденты |
| доля observed | `mca_events.source_ref_json.claims` | чек-ап и `inspect_runtime_called` теперь пишут счётчики `observed/correlated/not_checked/unknown`; витрина суммирует окно, `observed_share` 4dp, `runs`; `runs=0` → значения `null`, `measured=false`, `reason=no_diagnostic_runs_in_window` |
| false diagnosis в golden eval | `scripts/record_self_diag_golden.py` → событие `self_diag_golden_run` | запускает существующий 37-кейсовый набор через pytest+junit, `false_diagnosis` = упавшие кейсы с `dimension ∈ {hallucination, scope}`, id ≤ 20, `by_category`, `code_sha`, `dirty`; `--dry-run` не пишет; нет записи → `available=false, reason=no_golden_run_recorded` |
| код против неправильного SHA | события `read_source_verified` / `code_unavailable` | `_emit_read_source_outcome` кладёт в `source_ref_json` только identity (40hex, `sha_match`, `version_verified`, `revision_kind`, `reason`); классификация `sha_verified_reads` / `sha_unproven_reads` (deployed_files/files — НЕ «неправильный SHA») / `wrong_sha_reads`; `reads=0` → null + reason |
| доля hypothesis | — | **PARK**: `hypothesis=null`, `hypothesis_available=false`, `hypothesis_share=null`, `note=no_hypothesis_producer` |

### `SD1-D6-20` — derived-срезы во времени

- Новая аддитивная таблица `self_diag_samples` (v49) + индекс `ts`; DDL — в
  `services/self_diag_samples.py`, шаг `_migrate_self_diag_samples_v49`
  применяет его; `user_version 48 → 49`, без backfill и правок существующих
  таблиц.
- Писатель — существующий `MemoryMaintenanceService`: job
  `self_diag_samples`, `IntervalTrigger(300s)`, `max_instances=1`,
  `coalesce=True`, grace 60s. Новых демонов/планировщиков/флагов/LLM нет.
- Ретенция 30 суток выполняется в том же тике (`prune`).
- Первый системный CPU-замер пишется как `NULL` (не 0.0); отсутствующий
  `-wal`/`-shm` — `NULL`, а не 0 байт; недоступная очередь — NULL-колонки.
- Сегменты процессов: `(pid, process_started_at)`; `segments` отдаётся
  рядом с host-дельтами; процессные поля (`process_current`) берутся только
  из последнего сегмента и через рестарт не усредняются.
- Витрина: `analytics.db_growth` / `analytics.queue_growth` (первый/последний
  срез, дельты, peak/delta глубины, `sample_count`, `segments`, reason
  `no_history_yet` / `single_sample`), `resources.samples` (≤288, ascending),
  `resources.process_segments`.

### UI (существующий блок «Аналитика» на «Статусе»)

Пять новых строк внутри `data-self-diagnosis-analytics` и три состояния
каждой (данные / истории нет / источник недоступен). Добавлены только два
хелпера `selfDiagBytes` и `selfDiagShare`; поллинг/кнопка/позиция/вид не
менялись. Секретов, текстов промптов и новых POST нет.

## 2. Миграция и DDL-дельта

```
user_version: 48 -> 49
schema_migrations: (49, 'self_diag_samples_v49')
+ CREATE TABLE self_diag_samples (22 колонки, все числовые nullable; ts NOT NULL)
+ CREATE INDEX idx_self_diag_samples_ts ON self_diag_samples (ts)
```

Полный вывод `migration-v49.txt`: свежая БД → 49; повторный `initialize()` →
49/no-op; книга схемы содержит ровно одну строку v49. Изменений/удалений
существующих таблиц нет.

## 3. Файлы

Новые:

- `services/self_diag_samples.py` (DDL, record/prune/series/summarize)
- `scripts/record_self_diag_golden.py`
- `tests/test_self_diag_samples.py` (T1-T6)
- `tests/test_self_diag_analytics_sources.py` (T7-T16)
- `tests/test_record_self_diag_golden.py` (T17-T19)

Изменённые:

- `services/database.py` (v49 + шаг + локальный импорт владельца DDL)
- `services/memory_maintenance.py` (константа, job id, регистрация, тик)
- `services/tool_router.py` (identity в `source_ref_json`, claims в inspect)
- `handlers/checkup.py` (claims в существующий `source_ref_json`)
- `web/api/routes.py` (шесть блоков + серия samples; новых маршрутов 0)
- `web/index.html`, `web/app.js` (5 строк, 3 состояния, 2 хелпера)
- `tests/test_round1025_f8_registry.py` (осознанный re-pin F11)
- `tests/test_p0_scheduler_loop.py` (+1 id в `EXPECTED_GRACE`: новый job
  `self_diag_samples` — иначе существующий контракт grace падал бы на любом
  новом job обслуживания; значение 60 = прецедент 300-секундных тиков)

`ROUTES_SHA256_F11`: старый `677bef0b…45719`, новый `6b5391e5…aa30`;
пересчитан из реальных байт. Причина: изменилось ТОЛЬКО тело существующего
маршрута `GET /api/status/self-diagnosis`; набор маршрутов/декораторов/путей
не менялся (f8 29/29).

## 4. Тесты

| Набор | Результат |
|---|---|
| Новые T1-T19 | **19 passed** (`tests-new.txt`) |
| Смежные 12 файлов (новые + checkup/scheduler/maintenance/tool_router/status/web/f8) | **280 passed** (`tests-adjacent.txt`) |
| Существующий golden-набор | **39 passed** (`tests-golden.txt`) |
| Known base-red, 8 файлов, per-file candidate vs base `10f389d74` | **12 failed / 12 failed, имена совпадают** (`base-red-compare.txt/json`) |
| RED proof | RED-A (T2) `1 failed`; RED-B (T7) `1 failed`; файлы восстановлены побайтно (`red-proof.txt`) |

Known base-red (идентично на базе и кандидате): outgoing_guard 3,
tool_coordinator 2, unified_image 2, webapp_f9 1, prompt_field_audit 1,
m4_module_params 1, status_section_ui_merge 1, mca23 1. Это предсуществующие
падения, не регрессии.

Наблюдавшаяся нестабильность окружения: `WinError 6` при `subprocess.run`
в некоторых смешанных прогонах; изолированные per-file прогоны базы и
кандидата дают идентичные результаты, повторные прогоны проходят. Также
отсутствует pytest-плагин `timeout` (предупреждения «Unknown config option»
— не наши).

## 5. UI-состояния и скриншоты

Payload'ы для трёх состояний сгенерированы **реальными** builder'ами
кандидата: пустая БД (`no-history`), засеянная БД (`with-data`), `db=None`
(`unavailable`). Рендер — реальные `web/index.html` + `web/app.js`
кандидата; API-стабы детерминированные, self-diagnosis отдаётся из
`endpoint-*.json`.

| Состояние | 1440x900 | 390 wide |
|---|---|---|
| no-history | `ui-1440-no-history.png` | `ui-390-no-history.png` |
| with-data | `ui-1440-with-data.png` | `ui-390-with-data.png` |
| unavailable | `ui-1440-unavailable.png` | `ui-390-unavailable.png` |

Проверено в Playwright: 0 console/page errors, 0 POST, 0 горизонтального
overflow; все ожидаемые подписи присутствуют (assert'ы в `ui-report.json`).
Дополнительно — независимый браузер Brave (`browse`): реальный рендер
with-data, текст в `browse-with-data.txt`. Browser Use MCP был недоступен
(нет automation Chrome на CDP 9222) — зафиксировано честно, вместо него
использован Brave.

Три состояния, как они выглядят:

- **with-data**: `Инциденты: 3 активных (watchdog задач) · по подсистемам:
  watchdog.jobs: 2, archive: 1 · ошибки по компонентам: db: 1`;
  `Наблюдаемые/связанные/не проверено: 10/2/3 · доля observed: 66.7% ·
  гипотезы диагностикой не классифицируются`; `Golden eval: 36/37 · false
  diagnosis: 1 …`; `Проверки кода: 3 · подтверждённый SHA: 1 · SHA не
  подтверждён: 1 · против неправильного SHA: 1`; `Рост за 24 ч: БД +977 КБ,
  WAL +244 КБ, свободно -4.8 МБ · срезов: 6 · сегментов процессов: 1`.
- **no-history** (стор прочитан, записей нет): `0 активных … записей нет`,
  `Доля observed не измерена`, `прогонов не записано`, `Проверок кода в окне
  нет`, `История начнёт копиться после выкладки: срезов: 0`.
- **unavailable**: все пять строк — `источник недоступен
  (store_unavailable)`; чисел нет.

## 6. Что реализовано vs честно припарковано

Реализовано: инциденты по подсистемам + отдельная ось ошибок; доли
observed/correlated/not_checked из инструментированных существующих событий;
golden false diagnosis через существующий набор; классификация проверок кода
по SHA; таблица/тик/ретенция/серия срезов; сегменты процессов; три UI
состояния.

Припарковано (не выдаётся за сделанное):

- **hypothesis share** — в прод-коде нет производителя `CLAIM_HYPOTHESIS`;
  витрина отдаёт `null`/`false`/`no_hypothesis_producer`. Это отдельное
  продуктовое решение о классификации вывода Writer'а.
- **PostgreSQL size** — `db_scope=sqlite`, дешёвого существующего источника
  нет.
- **графики/карточки/дашборды**, backfill прошлого.
- **живые числа** observed/code checks появятся только с реальным
  диагностическим прогоном; до него — честный unknown (инструментация
  доказана T11-T14, отрицательный контроль — T7).
- **E2/E3/E4** (прод-миграция, ≥2 среза, записанный golden-прогон) — только
  после штатного деплоя; в этом задании деплоя/рестарта/прод-записи не было.

## 7. Точные команды

```powershell
# worktree
python C:\Users\main\.config\opencode\tools\workflow_housekeeping.py worktree-path --repo C:\Code\Python\adminbot --epic self-diag-01
git worktree add <path> -b feat/selfdiag-d6-analytics 10f389d74
python ...workflow_housekeeping.py register-worktree --repo C:\Code\Python\adminbot --epic self-diag-01 --unit d6-analytics --path <path>

# новые тесты
python -m pytest tests/test_self_diag_samples.py tests/test_self_diag_analytics_sources.py tests/test_record_self_diag_golden.py -v -p no:cacheprovider

# смежные
python -m pytest tests/test_self_diag_samples.py tests/test_self_diag_analytics_sources.py tests/test_record_self_diag_golden.py tests/test_checkup_contract.py tests/test_p0_scheduler_loop.py tests/test_memory_maintenance.py tests/test_tool_router.py tests/test_status_service.py tests/test_webapp_status_control.py tests/test_webapp_design_tokens_round1025.py tests/test_webapp_request_status_log.py tests/test_round1025_f8_registry.py -q -p no:cacheprovider

# golden set
python -m pytest tests/test_self_diag_golden.py -q -p no:cacheprovider

# миграция
python <run>\migration_check.py

# UI
python <run>\ui_d6_states.py

# RED proof
python <run>\red_proof.py

# base-red parity
python <run>\compare_base_red.py
```

## 8. Воспроизведение

Скрипты прогонов сохранены в `repro/` (не продукт, только evidence):

- `repro/ui_d6_states.py` — три состояния, Playwright+Chrome, скриншоты/отчёт
- `repro/serve_ui.py` — тот же рендер для независимого Brave (`browse`)
- `repro/migration_check.py` — v49 + повторный initialize
- `repro/red_proof.py` — RED-A/RED-B с побайтным восстановлением
- `repro/compare_base_red.py` — per-file candidate vs base `10f389d74`

Пути внутри скриптов указывают на конкретный worktree/run этого кандидата;
для повторного прогона замените их на свой checkout/run.

## 9. Ограничения

- Деплой, рестарт, запись настроек/БД прода не выполнялись (по заданию).
  Поэтому E1-E4 контракта, требующие выложенного SHA и реальных срезов,
  остаются на пост-деплой.
- UI-фикстуры детерминированные: payload'ы сделаны реальными builder'ами
  кандидата, но данные синтетические (прод не читался). Живой прод-рендер —
  после деплоя.
- `WinError 6` в subprocess-тестах — свойство окружения Windows; доказана
  идентичность per-file результатов базы и кандидата.
- `ROUTES_SHA256_F11` re-pin обязателен и объяснён выше; других byte-freeze
  правок не потребовалось.
- Секреты: в новых полях только числа/коды/40-hex; скриншоты и payload'ы
  секретов не содержат.
