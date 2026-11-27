# SELF-DIAG-01 D6 — независимое ревью r1 (`SD1-D6-19` / `SD1-D6-20`)

Роль: Reviewer, read-only. Дата: 2026-11-27. Сессия: `ses_de58da217ffeFzr2MZwnQWBSXE`.
Продукт, тесты, план, карта, БД, прод и сервис не менялись: единственная запись — этот файл.
Деплой/рестарт/запись настроек не выполнялись.

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "candidate": "5ebdb98b30c4236bcdd074002797edd457bf3b13",
  "base": "10f389d74674edb7b743384e0a0695e825189f43",
  "base_version": "2.58.254",
  "contract": "plans/features/self-diag-01/evidence/d6-19-d6-20-contract-2026-11-27.md",
  "contract_sha256": "e8510f093979b97e1f0e8368b742792ee67b9867d5cd53a5507b791e5e808f8a",
  "builder_evidence_sha256": "7855e2cabd2833f30c69f22c1a8376ed8af9ad6c2380bbb3542b7d0038952602",
  "branch": "feat/selfdiag-d6-analytics",
  "worktree": "C:\\Users\\main\\.config\\opencode\\WorkspaceData\\worktrees\\c742e4de9e92c489\\self-diag-01-0ccfa8fbf52b-fbaf7c20",
  "findings": {
    "blocking": [],
    "backlog_only": [
      {
        "id": "D6-R1-B01",
        "area": "code_checks classification completeness",
        "location": "web/api/routes.py:4684-4735 (_self_diag_code_checks), :4440 (_SELF_DIAG_MISMATCH_REASONS)",
        "observed": "read с source_ref_json {check=source_identity, revision_kind=checkout, version_verified=false, deployed_sha=null, checkout_sha=null, sha_match=null, reason=null} даёт reads=1 при sha_verified_reads=0, sha_unproven_reads=0, wrong_sha_reads=0 (сумма корзин 0). UI показывает «Проверки кода: 1 · подтверждённый SHA: 0 · SHA не подтверждён: 0 · против неправильного SHA: 0».",
        "expected_by_contract": "Контракт §2.5 определяет sha_unproven_reads только для revision_kind in {deployed_files, files}; буквально реализовано верно.",
        "why_not_blocking": "Число «против неправильного SHA: 0» истинно (нет доказательств ошибки), выдуманных значений нет; это пробел полноты классификации на редком случае (identity недоступна).",
        "evidence": "мой проб с одной строкой: reads=1, buckets=0/0/0"
      },
      {
        "id": "D6-R1-B02",
        "area": "duplicate stale routes pin (pre-existing red, not caused by candidate)",
        "location": "tests/test_mca23_planned_vs_actual.py:42-499",
        "observed": "Пин в этом тесте = 453e17f8a1cd29d54fcdb187a6c6ccac53673426d3c284e6db2672acdeb604a5; байты base web/api/routes.py = 677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719, кандидата = 6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30. Тест красный и на базе, и на кандидате.",
        "expected_by_contract": "Пин-канон один — tests/test_round1025_f8_registry.py (L-F11S-1).",
        "evidence": "арифметика хешей base/кандидата; прогон 12 failed идентичен base-red-compare.json"
      },
      {
        "id": "D6-R1-B03",
        "area": "stale guards (pre-existing red)",
        "location": "tests/test_tool_coordinator_round1026.py:506 (test_forbidden_paths_out_of_diff), :904 (test_canon_twelve_tools)",
        "observed": "assert len(TOOL_CALLING_TOOLS) == 17 устарел; forbidden-paths-гард диффит против старого baseline и падает на любом web/-срезе; красный на базе тем же набором имён.",
        "why_not_blocking": "Контракт явно разрешает правку web/*; новых инструментов/запрещённых путей кандидат не добавляет; падение предсуществует.",
        "evidence": "мой прогон 8 base-red файлов на кандидате: 12 failed ровно с именами evidence"
      },
      {
        "id": "D6-R1-B04",
        "area": "golden run degraded-state visibility",
        "location": "scripts/record_self_diag_golden.py:130-143, web/api/routes.py:4633-4683, web/index.html (строка golden)",
        "observed": "payload несёт skipped/error, но endpoint/UI их не показывают: прогон «все skipped» отрисуется как «Golden eval: 0/37 · false diagnosis: 0» (числа реальные, состояние вырожденное).",
        "why_not_blocking": "Нули не выдуманы (0 failed — правда), failed/passed видны; это недостающая детализация, не подделка числа.",
        "evidence": "чтение build_payload + endpoint builder"
      },
      {
        "id": "D6-R1-B05",
        "area": "growth label edge",
        "location": "services/self_diag_samples.py:327-333 (_reason_for), web/index.html (ветка else роста)",
        "observed": "При >=1 срезе, но NULL db_bytes (файл БД не читается) reason=no_history_yet, и UI пишет «История начнёт копиться после выкладки: срезов: N».",
        "why_not_blocking": "prod db_path реален; число срезов показано верно; edge только при нечитаемом файле.",
        "evidence": "мой прогон record() на :memory: (sample_count=1, reason=no_history_yet)"
      },
      {
        "id": "D6-R1-B06",
        "area": "observed share edge",
        "location": "web/api/routes.py:4616-4628",
        "observed": "runs>0 при claims {0,0,0} даёт measured=false, reason=no_diagnostic_runs_in_window и observed=0 (текст причины говорит «прогонов нет», хотя runs=1).",
        "why_not_blocking": "Случай требует нулевых claims-счётчиков; значение 0 не показывается UI (ветка «не измерена»).",
        "evidence": "чтение кода + payload-пробы"
      },
      {
        "id": "D6-R1-B07",
        "area": "telemetry free-text hardening",
        "location": "services/tool_router.py:2514 (reason из keys reason/reason_code/detail/error, cap 64)",
        "observed": "Сейчас это закрытые машинные теги (services/source_reader.py:987-1009: detail — тег, не URL/текст), поэтому утечки нет; но выборка не проверяет значение по whitelist.",
        "why_not_blocking": "Фактический контракт источника R17-safe; рекомендация — whitelist кодов на будущее.",
        "evidence": "чтение источника reason/detail + T13-подобный проб"
      }
    ]
  },
  "checks": {
    "contract_compliance_metrics": "PASS — инциденты (mca_incidents + отдельная ось mca_events level=ERROR), observed-share (source_ref_json.claims из checkup/inspect), golden (записанный прогон), code_checks (identity из существующего payload), samples (300-с тик, 30-дневная ретенция, сегменты (pid, process_started_at)). Синтетических/захардкоженных метрик не найдено; hypothesis честно null + no_hypothesis_producer.",
    "no_invented_numbers": "PASS — пустой стор: active=0 только после успешного SELECT; observed/reads/false_diagnosis/db_growth_bytes = null + reason; db=None и падающий/частично-падающий стор → available=false, чисел нет; первый CPU-срез NULL (проверено реальным record()).",
    "migration": "PASS — 48→49, только CREATE TABLE + CREATE INDEX + PRAGMA user_version; 22 колонки по контракту; повторный initialize() no-op (1 строка книги v49); тик реально пишет и прунит >30 сут; миграция на стартовом пути (bot.py:329 DatabaseService(settings.DB_PATH).initialize() → _run_migrations).",
    "routes_pin": "PASS — sha256(web/api/routes.py) кандидата = 6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30 (совпал с пином); base = 677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719 (совпал с предыдущим пином); route-set 77 = 77, добавленных/удалённых путей 0.",
    "write_scope": "PASS с зафиксированным отклонением — 8 продукт + 1 скрипт + 3 новых теста + f8 re-pin + 1 строка EXPECTED_GRACE; plans/config/prompts/БД не тронуты, удалённых файлов нет.",
    "expected_grace_deviation": "Принято как минимальное и оправданное (см. §5).",
    "tests_as_discriminators": "PASS — 19/19 новых; мутанты T2 (cpu 0.0), T5 (segments=1 и усреднение CPU), T7 (рост 0 / hypothesis 0 / wrong_sha 0) падают; RED-доказательства воспроизводимы, файл samples побайтно восстановлен (sha 04b7b90f…).",
    "ui": "PASS — 3 состояния × 1440/390: 0 console/page errors, 0 POST, 0 horizontal overflow, запрещённых чисел в no-history/unavailable нет; новый график/поллер/карточка отсутствуют.",
    "base_red_parity": "PASS — кандидат: 12 failed (имена совпали с evidence); base: 12 failed по evidence + mca23 пин доказан арифметикой хешей; затронутые кандидатом файлы в этих падениях не участвуют.",
    "security": "PASS — только числа/коды/40-hex; statements/промпты/пути не пишутся; endpoint под существующим get_tma_user; новых маршрутов/флагов/LLM на пути нет."
  },
  "not_verified_by_design": [
    "E2/E3/E4 контракта (prod user_version=49, >=2 срезов, записанный golden-прогон на выложенном SHA) — только после штатного деплоя",
    "живые observed/code-check числа — появятся с первым реальным диагностическим прогоном (честный unknown)"
  ],
  "reviewer_session": "ses_de58da217ffeFzr2MZwnQWBSXE"
}
```

## 1. Что сверено самостоятельно (не на слово)

| Объект | Команда/наблюдение | Результат |
|---|---|---|
| sha256 контракта | `Get-FileHash …d6-19-d6-20-contract-2026-11-27.md` | `e8510f09…808f8a` — совпал |
| sha256 evidence index | `Get-FileHash …/index.md` | `7855e2ca…952602` — совпал |
| Диапазон правок | `git diff --name-status 10f389d74..HEAD` | 14 файлов: 8 продукт, 1 скрипт, 3 новых теста, f8 re-pin, +1 строка `EXPECTED_GRACE` |
| Чистота worktree | `git status --short` | пусто (worktree оставлен как найден) |
| Нет правок плана/конфига/промптов | `git diff --name-only …` c фильтром `plans/|config/|prompts` | пусто; удалённых файлов нет |
| Роут-пин | `sha256(web/api/routes.py)` и `git cat-file -p 10f389d74:web/api/routes.py` | кандидат `6b5391e5…aa30` (=пин), base `677bef0b…45719` (=предыдущий пин) |
| Набор маршрутов | regex `@api_router.(get|post|…)` по base и кандидату | 77 = 77, added=[], removed=[], Δ=0 |
| Миграция | file-DB: `initialize()` → `PRAGMA user_version`, `sqlite_master`, `schema_migrations` | 49; таблица + `idx_self_diag_samples_ts`; книга `(49,'self_diag_samples_v49')`; повторный `initialize()` — no-op (1 строка) |
| Апгрейд 48→49 | DROP таблицы/индекса + DELETE книги + `PRAGMA user_version=48` → `initialize()` | снова 49, таблица и 22 колонки на месте, ровно одна строка книги |
| Реальный тик | `MemoryMaintenanceService._tick_self_diag_samples()` на file-DB | 1-й срез `cpu_percent=NULL`, 2-й `3.5`; `db_bytes/wal_bytes` реальные; рост `measured=true`; `segments=1` |
| Ретенция | строка `now-31d` + тик | удалена; свежая сохранена |
| Пустой стор | `_self_diag_payload(None)` на пустой БД | инциденты `available=true, active=0`; observed `null`/`no_diagnostic_runs_in_window`; golden `false_diagnosis=null`/`no_golden_run_recorded`; code `reads=null`; рост `no_history_yet`; в JSON нет `"…": 0` для неизмеренных полей |
| Падающий стор | прокси, бросающий на `execute`; и DB без таблиц `mca_*` | все блоки `available=false, store_unavailable`, чисел нет; `samples=[]`, `process_segments=null` |
| Частичный отказ | падает только запрос `self_diag_samples` | рост `store_unavailable`, остальные блоки живы (изоляция честная) |
| Новые тесты | `pytest tests/test_self_diag_{samples,analytics_sources},test_record_self_diag_golden, f8, checkup_contract, p0_scheduler` | **101 passed** |
| Golden-junit | реальный прогон `tests/test_self_diag_golden.py --junitxml` + парсер скрипта | 37 кейсов распознано, 37 passed, false_diagnosis=0 (реальный нулевой прогон) |
| Дискриминация | мутанты `_host_cpu_percent→0.0`, `_segments→1`, усреднение CPU по сегментам, `db_growth_bytes→0`, `hypothesis→0`, `wrong_sha_reads→0` | все 6 мутантов дают падение T2/T5/T7 |
| Восстановление RED | sha256 `services/self_diag_samples.py` | `04b7b90f…` = заявленный в red-proof.txt восстановленный хеш |
| Base-red (кандидат) | 8 файлов как в evidence | **12 failed**, имена ровно как в base-red-compare.json |
| mca23 пин | значение пина против байтов base | пин `453e17f8…` ≠ base `677bef0b…` → красный на базе, не регрессия кандидата |
| UI (Playwright) | 3 состояния × 1440×900 / 390×844, `channel=chrome`, реальные builders кандидата | 0 missing, 0 forbidden, overflow 0, console 0, POST 0 |
| UI (реальный браузер) | Brave через `browse`: with-data / no-history / unavailable | тексты ровно по контракту; в unavailable — 5×«источник недоступен (store_unavailable)», чисел нет |

Команды для воспроизведения (мои, временные скрипты удалены после прогона):
`pytest tests/test_self_diag_samples.py tests/test_self_diag_analytics_sources.py tests/test_record_self_diag_golden.py tests/test_round1025_f8_registry.py tests/test_checkup_contract.py tests/test_p0_scheduler_loop.py -q`;
пробники: `DatabaseService(file).initialize()` + `_tick_self_diag_samples()` + `routes._self_diag_payload(None)`; мутанты — через `mock`/monkeypatch без правок файлов; UI — локальный сервер со стабами и Playwright (`channel=chrome`), затем Brave через `browse`.

## 2. Доверено с обоснованием

- **Базовая колонка base-red** (`base-red-compare.json`): мой прогон кандидата даёт те же 12 имён; затронутые кандидатом файлы (`tool_router`, `routes`, `checkup`, `memory_maintenance`, web) не участвуют в этих падениях, а `mca23` доказан арифметикой хешей (пин ≠ base). Новых красных нет.
- **Скриншоты Builder'а**: я перерендерил те же реальные `index.html`/`app.js` с теми же payload'ами своими инструментами (Playwright + Brave) и получил тот же контрактный текст; расхождений не нашёл.
- **`detail` в source_reader как закрытый тег** — по docstring/`to_payload` (services/source_reader.py:987-1009), не по значению в проде.

## 3. Маршрутный пин (обязательная сверка)

- Кандидат: `sha256(web/api/routes.py)` = `6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30` — **равен** пину в `tests/test_round1025_f8_registry.py:138`.
- База: байты `10f389d74:web/api/routes.py` = `677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719` — **равен** предыдущему пину из комментария.
- Route-set: 77 объявлений в base и 77 в кандидате, added/removed = 0. Изменилось только тело существующего `GET /api/status/self-diagnosis` (+ helpers). Пин не подделан, а пересчитан из реальных байтов.

## 4. Миграция и последствие отката

- v49 применяется штатным раннером (`_run_migrations` берёт шаги `version > current`), вызывается из `DatabaseService.initialize()` (`services/database.py`), а тот — из `bot.py:329-333` (`DatabaseService(settings.DB_PATH)`), то есть это стартовый путь, не только тест.
- DDL — дословно в `services/self_diag_samples.SELF_DIAG_SAMPLES_DDL_SQLITE`; шаг добавляет только `CREATE TABLE IF NOT EXISTS` + `CREATE INDEX IF NOT EXISTS` + `PRAGMA user_version=49`. Backfill/UPDATE/DELETE существующих таблиц нет.
- Повторный `initialize()` — no-op: `user_version=49`, ровно одна строка книги, таблица не пересоздаётся.
- **Откат на `10f389d74`:** `current=49`, максимальный шаг старого кода 48 → `pending=[]`, ни один шаг не применяется, backup-guard не запускается (нет `s.version > current`), строка книги 49 остаётся, legacy-baseline не добавляется (версия уже есть в книге). Старый код ни разу не делает `SELECT` из `self_diag_samples`. Последствие: в SQLite остаётся **инертная таблица `self_diag_samples` + индекс `idx_self_diag_samples_ts` + строка книги `(49,'self_diag_samples_v49')`**, `user_version` остаётся 49; поведение, ошибки, данные и прод-функции не затрагиваются. Повторная выкладка кандидата — тоже no-op (шаг идемпотентен), старые срезы доживают до ретенции.
- Оговорка: миграция требует включённого раннера (`MCA_SCHEMA_MIGRATIONS_ENABLED`, default ON). При OFF таблицы не будет и витрина честно покажет `store_unavailable` (не выдуманный ноль).

## 5. Отклонение write-scope: `self_diag_samples: 60` в `EXPECTED_GRACE`

`tests/test_p0_scheduler_loop.py:549` — одна строка. Оценка: **минимально и оправдано, контракт не ослаблен**.
`EXPECTED_GRACE` — закрытый реестр, и тест (`:574-621`) проверяет для каждого джоба: grace не `None` (не заводская 1 с), grace == зафиксированному значению, `coalesce is True`, `max_instances == 1`, `grace <= interval`. Добавление id нового джоба (300 с → 60 с) сохраняет все инварианты и распространяет их на новый джоб; альтернатива — не регистрировать джоб — противоречила бы контракту (`always_registered`). Ослабления (снятия assert, увеличения допуска, исключения джоба) нет. Значение 60 = прецедент 300-секундных тиков (`_MAINTENANCE_TICK_MISFIRE_GRACE_SECONDS = 60`), фактические параметры джоба совпадают с контрактом (`IntervalTrigger(300)`, `max_instances=1`, `coalesce=True`, grace 60).

## 6. Наблюдения по каждому требованию контракта

- **Инциденты по подсистемам**: `COALESCE(pipeline_type, process_id,'unknown')`, `active/unacknowledged/repeats/worst_severity/last_ts`, `in_window` отдельным запросом, `scope="job_watchdog"`, отдельная ось `errors_by_component` (top-10, `level='ERROR'`). Kill-switch `mca_gates.incidents_enabled()` учитывает master (`observability_enabled()`), при OFF — `available=false, incidents_disabled`, чисел нет. Соответствует §2.1.
- **Доля observed**: источник — те же события `checkup_triggered`/`inspect_runtime_called`, куда добавляются только счётчики claim-kind (`claims`), statements не пишутся. Знаменатель `observed+correlated+not_checked`, `observed_share` 4 знака, `runs` — число событий с claims; `runs=0` → значения `null`, `measured=false`. Соответствует §2.2.
- **Гипотезы**: `hypothesis=null`, `hypothesis_available=false`, `hypothesis_share=null`, `note=no_hypothesis_producer`; в UI «гипотезы диагностикой не классифицируются», без «0». Соответствует §2.3 (парк, не подделка).
- **Golden eval**: одно событие `self_diag_golden_run`, реальный pytest-прогон существующего набора (37 кейсов; имя теста `test_golden_case[id]` парсится корректно — проверено на реальном junit), `false_diagnosis` = упавшие кейсы с `dimension ∈ {hallucination, scope}`, id ≤ 20, `--dry-run` не пишет, временный junit удаляется в `finally`, нет записи → `available=false, no_golden_run_recorded`. Соответствует §2.4.
- **Код против неправильного SHA**: identity берётся из уже существующих полей payload (`provenance.deployed_sha/checkout_sha/revision_kind/version_verified`), в событие идут только 40-hex/коды; `wrong_sha_reads` = `sha_match=false` или mismatch-код; `sha_unproven_reads` = `revision_kind ∈ {deployed_files, files}`; `reads=0` → все числа `null`. Реализация включает также `commit_not_available` в mismatch-коды: это расширение согласуется с §1.4 (перечень готовых mismatch-кодов) и сохраняет замкнутость `reads`; буквальный список §2.5 из четырёх кодов расширен, не сужен.
- **D6-20**: аддитивная таблица и индекс по точной DDL; писатель — существующий планировщик (`MemoryMaintenanceService.start()`), джоб `self_diag_samples` регистрируется **всегда** (без флага), `IntervalTrigger(300)`, `max_instances=1`, `coalesce=True`, grace 60; тик `record` + `prune` в `try/except` + `logger.warning` (ошибка не рвёт планировщик); ретенция 30 сут; первый CPU-срез `NULL`; отсутствующий `-wal`/`-shm` → `NULL`; сегменты `(pid, process_started_at)`, процессные поля только из текущего сегмента, host-дельты по всему окну с числом сегментов. Соответствует §3.
- **UI**: пять строк внутри существующего `data-self-diagnosis-analytics`, три состояния каждая, только два хелпера (`selfDiagBytes`, `selfDiagShare`), поллинг/кнопка/позиция сохранены, новых карточек/графиков/поллеров/POST нет; `—` вместо нулей; секретов и текстов промптов нет. Соответствует §4 и `ui_states`.
- **Вне контракта ничего не менялось**: `analytics.inspect_runtime/checkup/get_bot_health/event_counts/secret_value_disclosures/retries/cache_hits/stale_reads`, `runtime`, `sources`, `missing_evidence`, `jobs`, `integrations`, `code_check`, `storage_text`, `window` сохранены (проверено на живом payload).

## 7. Не проверено (честно) и что остаётся на пост-деплой

- E2/E3/E4 контракта: `user_version=49` на проде, ≥2 реальных срезов с `(pid, process_started_at)`, сверка `segments` с `systemctl show -p MainPID`, один записанный golden-прогон на выложенном SHA — только после штатного деплоя. Настоящий вердикт не заменяет эти проверки.
- Живые числа observed/code-checks появятся лишь с первым реальным диагностическим прогоном; до него — честный `unknown` (не блокер, зафиксировано контрактом §7).
- Строка версии в кандидате остаётся `2.58.254`; штатный релиз (манифест/версия) — этап деплоя, не предмет этого ревью.

## 8. Инцидентальные (не кандидат)

- В планировочном root `C:\Code\Python\adminbot` остаются untracked `tmp_delta2.py`, `tmp_delta_probe.py`, `tmp_rows.txt` и часть `media/**` — гигиена рабочего каталога, к кандидату отношения не имеет.

## 9. Вердикт

`APPROVED_FOR_DEPLOY` для кандидата `5ebdb98b30c4236bcdd074002797edd457bf3b13` на базе `10f389d74`.
Блокирующих нарушений контракта, регрессий кандидата или выдуманных чисел не найдено. Семь замечаний — backlog-only (классификация краевого случая code_checks, два stale-пина/гарда, детализация golden/роста, whitelist причин, NULL-vs-нет-истории) и не являются вето. Обязательные пост-деплойные доказательства E2/E3/E4 остаются в силе и должны быть собраны штатным деплоем.
