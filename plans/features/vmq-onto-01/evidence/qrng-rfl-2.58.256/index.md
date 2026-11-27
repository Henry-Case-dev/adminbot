# QRNG recovery — evidence-only закрытие строк на выложенной сборке 2.58.256

Роль: DevOps, evidence-only. Продуктовый код, deploy, рестарт, настройки, прод-БД и карта
требований не менялись. Провайдерских вызовов — **0** (ни ANU, ни IBM, ни LfDR). Прод — только
чтение; временных файлов на хосте не создавалось, каталог прогона закрыт.

## 0. Идентичность и границы

| Что | Значение | Класс |
|---|---|---|
| Кандидат | `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` = 2.58.256 | — |
| Фактический прод SHA | `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c`, worktree чистый (`git status --porcelain` = 0 строк) | production |
| Фактическая версия | `APP_VERSION = "2.58.256"` | production |
| Юнит | `active/running`, `MainPID=813709`, `NRestarts=0`, `ExecMainStartTimestamp=Fri 2026-11-27 04:46:53 UTC` | production |
| Хост UTC замеров | `06:02:08Z` … `06:31Z` (2026-11-27) | production |
| БД | `/var/www/admin_bot/local_database.db`, 6 753 431 552 B, `user_version=49` | production |
| Служебные копии БД на хосте | `pre_migration_20261127_010909.db` 6.32 GB, `backups/predeploy-258255-…db` 6.71 GB, `backups/predeploy-258256-…db` 6.74 GB, `backups/local_database_20261127.db` 6.31 GB (≈26 GB) | production |
| Диск | 50 421 MiB занято из 103 084 MiB (50.9%), свободно 45 403 MiB | production |
| Отдача фронта | `127.0.0.1:8000` (python, MainPID 813709), TLS — caddy; nginx на хосте отсутствует | production |

Как обеспечено «только чтение»:

* PostgreSQL — одно соединение, `SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`;
  в выводе `SHOW transaction_read_only = on`.
* SQLite — `file:/var/www/admin_bot/local_database.db?mode=ro` + `PRAGMA query_only=ON`;
  в выводе `PRAGMA query_only = 1`. Любая попытка записи уронила бы пробу, а не изменила БД.
* `RandomSourceService(auto_refill=False)`, `client=None` — фоновый refill и сетевой клиент не
  создавались; провайдерский ключ читался только как in-process «игла» для литерального поиска в
  логах/бандле и для сравнения отпечатка (в вывод не попадает).
* Импорт кода — `PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B -` (никаких `.pyc`), скрипты
  подавались в stdin, файлы на хосте не создавались.
* SSH: 4 подключения за проход (`06:02`, `06:06`, `06:14`, `06:31` UTC), каждое — один короткий
  read-only прогон; перебора логинов/ретраев не было.

**Счётчик провайдерских вызовов этого прохода: 0.** Ни одного HTTP-запроса к ANU/IBM/LfDR; refill,
`POST /api/random/test`, `POST /api/random/ibm/smoke` не вызывались (в журнале 7/14 дней — 0 строк
`/api/random`). Резервы 1053 (ANU) + 1023 (LfDR) — остатки прежних партий, не результат этого прохода.

## 1. Что показал замер: квантовый источник сейчас не используется вообще

Это не дефект кода и не предмет этой строки-приёмки, но это фактическое состояние production,
которое определяет, что из строк вообще наблюдаемо.

```
random.fallback_order (PG)          = []            updated_at 2026-11-23T18:56:42Z, state=set
random.primary_provider (PG)        = нет строки    → primary_setting_state=absent, голова ibm_quantum
random.fallback_enabled (PG)        = нет строки    → заводское true

effective_order                     = ["ibm_quantum"]
ibm_quantum                         = configured=false, reserve=0, state=provider_unconfigured
anu / lfdr                          = configured=true, reserve 1053 / 1023 — ВНЕ порядка
effective_provider                  = null
effective_source                    = pseudorandom   (fallback_reason=provider_unconfigured)
```

Последствия по журналу (`mca_random_draws`, 5 982 строки):

| Что | Значение |
|---|---|
| последний квантовый draw | `2026-11-24T19:23:52Z` (ANU, batch `79ff517d…`) |
| первый PRNG-draw после переключения | `2026-11-24T19:59:29Z` |
| квантовых / PRNG с 2026-11-21 | 519 / 513 |
| всего | quantum 5 425 (ANU 739 + legacy 4 685 + LfDR 1), pseudorandom 557 |

Переключение совпадает с рестартом деплоя 2.58.244 (`2026-11-24T19:54:22Z`,
`evidence/release-2.58.244/deploy-2.58.244.md:103`), а не с записью настройки: между записью `[]`
(11-23 18:56) и рестартом квантовые значения расходовались, после рестарта — ни одного.

Причина — осознанное изменение семантики `build_effective_order`, пришедшее в 2.58.244:

* 2.58.243 (`10f7c0f5e`, `services/mca_random_source.py:475-495`): при несохранённом primary
  действовал канонический порядок IBM→ANU→LfDR, сохранённый `[]` игнорировался;
* 2.58.244 (`5621bda8d`, `services/mca_random_source.py:489`) и далее 2.58.256
  (`c974d3b81`, `services/mca_random_source.py:477-500` + `resolve_selection:4545-4566`):
  явно сохранённая строка (в т.ч. пустая) — решение владельца, «пустой = без резерва», заводская
  цепочка не подставляется. Это документировано в docstring и соответствует owner §5.

Т.е. поведение рантайма — по контракту; продуктовая проблема в другом: сохранённый пустой порядок
означает, что при живых 2 076 квантовых значениях все розыгрыши идут локальным PRNG. Решение
(оставить так или вернуть ANU/LfDR в порядок) — настройка владельца; этот проход её не менял.

## 2. Вердикты по строкам

Каждый блок — machine-readable; `class` относится к каждому наблюдению внутри блока.

### 2.1 `QAN-REC-FALL-02` — PRNG не подставляется под видом квантового

```json
{
  "row": "QAN-REC-FALL-02",
  "verdict": "VERIFIED_CANDIDATE",
  "class": "production",
  "discriminator": "При полном отсутствии допустимого источника в действующем порядке рантайм отдаёт pseudorandom с явной подписью «не квантовый», entropy_class=null и провайдером null, строка журнала несёт source=pseudorandom/provider=python-random/fallback_reason, событие random_fallback записано, а сохранённая настройка не перезаписана. Провал дискриминатора: PRNG-строка с quantum/hardware_quantum, отсутствие события/причины, либо изменение сохранённого значения.",
  "observed_on_production": {
    "effective_source": "pseudorandom",
    "selected_source": "quantum",
    "prng_active": true,
    "prng_setting": true,
    "fallback_setting_label": "псевдослучайный откат (не квантовый)",
    "entropy_class": null,
    "provider": null,
    "fallback_reason": "provider_unconfigured",
    "saved_setting_row": "memory.random_fallback_to_pseudorandom = true, updated_at 2026-10-05T03:36:40Z (не перезаписывалась ни одним из рестартов)",
    "factory_default_in_code": "DEFAULT_FALLBACK = False (services/mca_random_source.py:246)",
    "journal_prng_rows": 557,
    "journal_quantum_rows": 5425,
    "rows_with_other_source": 0,
    "prng_row_shape": {"source": "pseudorandom", "provider": "python-random", "batch_id": null, "fallback_reason": "provider_unconfigured", "policy_version": "mca10a-v1", "config_version": "2.58.256"},
    "event_written": {"event_name": "random_fallback", "component": "random", "outcome": "silent", "reason_code": "random_fallback", "ts": 1795758537},
    "qnd_payload_last_prng_draw": {"source": "pseudorandom", "provider": "python-random", "draw_id": "4907dab94281474f84a449ae14615ffb", "fallback_reason": "provider_unconfigured"},
    "controlled_prng_off": {"effective_source": "deferred", "prng_active": false, "entropy_class": null, "note": "in-memory override только в процессе пробы; настройка не записывалась"}
  },
  "clauses": {
    "prng_never_labelled_quantum": "наблюдено: entropy_class=null, provider=null, label «псевдослучайный откат (не квантовый)», source=pseudorandom в журнале и в payload события",
    "no_hidden_substitution_for_optional_draws": "наблюдено косвенно: порядок ветвления — quantum-попытка, затем PRNG при разрешённом откате, иначе deferred (services/mca_random_source.py:4722-4749, 4881-4900); при prng_setting=false тот же живой снимок даёт deferred (controlled)",
    "conversation_keeps_working": "наблюдено: draws идут (последний 2026-11-27T05:58:59Z), бот active/running",
    "event_with_reason_recorded": "наблюдено: random_fallback reason_code=random_fallback + fallback_reason в строке draw",
    "old_pseudorandom_values_not_deleted": "строки не перезаписываются (INSERT OR IGNORE, services/mca_random_source.py:3190) и не перемаркируются; удаление возможно только существующим retention-прунингом по возрасту — вне этого прохода",
    "saved_true_not_rewritten": "наблюдено: updated_at 2026-10-05, значение true сохранено",
    "incompatible_legacy_config_shown_as_requires_resolution": "не наблюдалось (случая нет): сохранённое `[]` валидно, fallback_order_state=set; ветка requires_resolution в проде не активна"
  },
  "residual": "Подпись честная, но текст причины в UI для PRNG-режима называет только код «ключ не настроен» и не указывает провайдера (см. §7, наблюдение O-2).",
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/runtime-snapshot-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/key-scans-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/sql-journal-bundle-2.58.256.json"
  ]
}
```

### 2.2 `QAN-REC-PROV-02` — достоверное происхождение на реальных значениях

```json
{
  "row": "QAN-REC-PROV-02",
  "verdict": "VERIFIED_CANDIDATE",
  "class": "production",
  "discriminator": "На реальных строках журнала и партий присутствуют provider, source, batch_id, created_at, purpose, fallback_reason, config_version и отпечаток конфигурации партии; entropy_class выводится только для квантового действующего источника (hardware_quantum), PRNG-строки его не получают; quantum_seeded в новых записях отсутствует. Провал: отсутствие хотя бы одного из полей на живой строке, либо PRNG/legacy-строка с hardware_quantum.",
  "observed_on_production": {
    "draws_total": 5982,
    "draws_first_at": "2026-10-05T14:37:28Z",
    "per_value_fields_present": ["draw_id", "created_at", "chat_id", "purpose", "source", "provider", "batch_id", "value", "pool_size", "probability", "policy_version", "selected_id", "fallback_reason", "config_version"],
    "batch_fields_present": ["batch_id", "provider", "data_type", "length", "reserved_upto", "consumed_upto", "source", "created_at", "config_fingerprint", "external_ref"],
    "batch_last": {"batch_id": "7433344c13114ca3b302ee87718c82fa", "provider": "lfdr", "data_type": "uint8", "length": 1024, "created_at": 1795529371, "provider_id": "lfdr", "config_matches": true},
    "batches": {"legacy_anu": {"n": 7, "free": 0}, "anu": {"n": 2, "free": 1053}, "lfdr": {"n": 1, "free": 1023}},
    "config_fingerprint": {"present_in_batches": "9 из 10; NULL только у единственной lfdr-партии", "value_prefix": "ccc30b64", "exposed_to_ui": false},
    "entropy_class_distinct_from_unavailable": "в DTO нет литерала `unavailable`: недоступность выражена парой entropy_class=null + provider=null + blocker (runtime-snapshot); `hardware_quantum` — только класс реестра/квантового действующего источника",
    "quantum_seeded_rows": 0,
    "per_value_verification_status": "отдельной колонки нет; статус проверки выражен на уровне партии (config_matches) и провайдера (providers[].state: active/unverified/degraded/provider_unconfigured)"
  },
  "clauses": {
    "provider_entropy_batch_time_source_fallback_purpose": "наблюдено на живых строках (см. per_value_fields_present и raw/runtime-snapshot recent draws)",
    "hardware_quantum_vs_unavailable": "наблюдено: у трёх провайдеров реестра entropy_class=hardware_quantum, у действующего PRNG-режима entropy_class=null и provider=null",
    "quantum_seeded_only_historical": "наблюдено: 0 строк с иным source; новый PRNG-путь пишет source=pseudorandom",
    "prng_never_quantum": "наблюдено: 557 PRNG-строк без quantum-класса",
    "no_duplicate_journal": "используются только существующие mca_random_draws/mca_random_batches/mca_random_state/mca_random_quota_state; второго журнала розыгрышей нет"
  },
  "residual": "external_ref пуст во всех 10 партиях (ANU/LfDR не возвращают внешний идентификатор); внешний id задания появится только у IBM (сейчас не настроен).",
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/sql-journal-bundle-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/runtime-snapshot-2.58.256.json"
  ]
}
```

### 2.3 `QAN-REC-UI-02` — верхняя сводка из runtime-диагностики, а не из эха селектора

```json
{
  "row": "QAN-REC-UI-02",
  "verdict": "VERIFIED_CANDIDATE",
  "class": "production",
  "discriminator": "Отдаваемый браузеру бандл побайтово равен дереву выложенного коммита, сводка в нём связана с полями `random.*` из `GET /api/status`, а контролы — с сохранённым значением. Провал: сводка читает значение из локального состояния селектора/черновика, либо отдаваемые байты не совпадают с коммитом.",
  "observed_on_production": {
    "served_bundle": {
      "web/app.js": {"bytes": 2722117, "sha256": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb"},
      "web/index.html": {"bytes": 1543351, "sha256": "a81940bfcf0750be9b3b10a54b62a030a5aa2793bd767651caf7920a5cc666ed"},
      "matches_git_blobs": "да, оба sha256 совпадают с `git cat-file blob c974d3b81:web/app.js` / `:web/index.html`"
    },
    "binding_proof": {
      "index.html:7621-7625": "data-random-summary / data-random-summary-state ← randomActivityView.stateLabel",
      "app.js:12937-12940": "randomSource() = _randomSourceView(this.statusData.random)",
      "app.js:16951-17062": "_randomSourceView читает r.effective_provider / r.effective_order / r.prng_active / r.entropy_class; комментарий в коде: «ТОЛЬКО из runtime diagnostics (/api/status), не из положения контрола»",
      "app.js:33518-33528": "randomEffectiveUsedLabel(): effectiveProvider → resolvedPrimary («настроен, нет расходуемого запаса») → «нет доступного»",
      "app.js:33851-33854": "randomNowView(): при prngActive источник = «псевдослучайный (локальный)»"
    },
    "runtime_values_that_differ_from_saved_setting": {
      "saved": "primary_provider отсутствует → заводской голова ibm_quantum (primary_setting_state=absent); fallback_order=[]",
      "runtime": "effective_provider=null, effective_order=[\"ibm_quantum\"], prng_active=true",
      "meaning": "сводка показывает «нет доступного» / «псевдослучайный (локальный)» при сохранённом «IBM Quantum», т.е. это не эхо контрола"
    }
  },
  "clauses": {
    "top_summary_from_runtime": "наблюдено на отдаваемых байтах + значениях рантайма",
    "not_selector_echo": "наблюдено: сохранённое и фактическое различны и сводка берёт фактическое",
    "no_fake_green": "наблюдено: quantum_active=false при prng_active=true, entropy_class=null"
  },
  "residual": "HTTP-ответ `/api/status` с TMA-сессией не снимался (нет initData): использован тот же код формирования снимка на живых данных + побайтовое совпадение отдаваемого бандла.",
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/runtime-snapshot-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/sql-journal-bundle-2.58.256.json"
  ]
}
```

### 2.4 `QAN-REC-ACT-01` — «Активность» из журналов, открытие страницы без запросов

```json
{
  "row": "QAN-REC-ACT-01",
  "verdict": "VERIFIED_CANDIDATE",
  "class": "production",
  "discriminator": "Числа «Активности» совпадают с независимым подсчётом по mca_random_draws, вход в модуль делает единственный GET существующего /api/status и не делает ни одного POST/QRNG-вызова; тот же путь на read-only БД не совершает ни одной записи. Провал: расхождение чисел с журналом, второй источник счёта, либо запись/сетевой вызов на открытии.",
  "observed_on_production": {
    "dto_draws": {"quantum": 5425, "pseudorandom": 557},
    "sql_independent": {"quantum": 5425, "quantum_breakdown": "ANU 4685 + anu 739 + lfdr 1", "pseudorandom": 557, "total": 5982},
    "field_block_source": "services/status_service.py:549-596 → service.field_snapshot → SELECT ... FROM mca_random_draws (services/mca_random_source.py:7368-7382)",
    "open_path": "app.js:31257-31264 — при входе в mod_random (global admin, если statusData ещё нет) вызывается только loadStatus() = GET /api/status; POST-вызовов нет",
    "no_qrng_http_7d": {"api_random_lines": 0, "post_random_test": 0},
    "read_only_execution": "status_snapshot() и recent_draws() выполнены на mode=ro/query_only соединении: ни одной попытки записи (иначе проба упала бы), 0 сетевых вызовов"
  },
  "clauses": {
    "numbers_from_journals": "наблюдено (двойной независимый счёт совпадает до строки)",
    "opening_creates_no_requests": "код на отдаваемых байтах: только существующий GET /api/status; в журнале 7 дней 0 обращений к /api/random",
    "no_draw_batch_delta_on_open": "наблюдено косвенно и строго: путь открытия не содержит write-вызовов, а исполнение status-пути на read-only БД не сделало ни одной записи"
  },
  "residual": "Авторизованного открытия страницы в окне 7 дней не было (все 26 строк /api/status — 401 missing_init_data), поэтому буквальный «дельта до/после открытия» не снят; заменён доказательством по отдаваемым байтам и исполнением на read-only БД.",
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/key-scans-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/runtime-snapshot-2.58.256.json"
  ]
}
```

### 2.5 `QAN-REC-SEC-01` — ключевой материал не уходит наружу

```json
{
  "row": "QAN-REC-SEC-01",
  "verdict": "VERIFIED_CANDIDATE",
  "class": "production",
  "discriminator": "Литеральное значение ключа (40 символов) не встречается ни в одном сканированном канале, GET-контракт отдаёт только {configured,last4}, а /api/status не проецирует key_fingerprint. Провал: хотя бы одно вхождение значения/отпечатка в ответе, логе или бандле.",
  "observed_on_production": {
    "key_shape": {"present": true, "chars": 40, "last4": "Lz5l", "env_copy": "отсутствует (env-переменных random-like нет; settings.RANDOM_QUANTUM_API_KEY = 0 символов)"},
    "channel_scans": {
      "journalctl -u admin_bot (14 дней)": {"lines": 215907, "key_literal_hits": 0, "x_api_key_lines": 0, "authorization_bearer_lines": 0},
      "web/app.js (served)": {"key_literal_hits": 0, "mentions_setting_name_only": true},
      "web/index.html (served)": {"key_literal_hits": 0},
      "services/mca_random_source.py": {"key_literal_hits": 0},
      ".env": {"key_literal_hits": 0},
      "GET-контракт": "web/api/routes.py:362-371 _mask_secret → {\"configured\": bool, \"last4\": str|null} для ВСЕХ, включая global admin; полное значение не отдаётся, замена только POST /api/config"
    },
    "status_dto": {
      "raw_snapshot_has_key_fingerprint": true,
      "projected_by_status_dto": false,
      "projection": "services/status_service.py:639-725 — белый список полей, key_fingerprint отсутствует; last_batch тоже белый список без config_fingerprint"
    }
  },
  "clauses": {
    "no_key_in_get_responses": "source-proof на отдаваемых байтах: единственная точка выдачи секретов маскирует всегда",
    "no_key_in_logs": "наблюдено: 215 907 строк журнала за 14 дней, 0 вхождений значения, 0 строк с x-api-key/Bearer",
    "no_key_in_bundle": "наблюдено: 0 вхождений в отдаваемых app.js/index.html",
    "no_key_in_telemetry": "наблюдено: в payload событий QND только source/provider/draw_id/fallback_reason; значение ключа отсутствует"
  },
  "residual": "Шифрование at-rest в PG не проверялось (вне этой строки); проверялось отсутствие утечки по каналам выдачи/логов/бандла.",
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/key-scans-2.58.256.json"
  ]
}
```

### 2.6 `QAN-REC-KEY-01` — ключ доходит до провайдерского пути и не перезаписывается

```json
{
  "row": "QAN-REC-KEY-01",
  "verdict": "VERIFIED_CANDIDATE",
  "class": "production",
  "discriminator": "Рантайм читает то же 40-символьное значение, что лежит в PG; его отпечаток совпадает с отпечатком, записанным при активации ANU, и с отпечатком конфигурации израсходованных ANU-партий; строка PG не обновлялась ни на одном рестарте, а сид при старте физически не может её перезаписать. Провал: пустой/иной ключ в рантайме, несовпадение отпечатков, либо обновление строки на рестарте.",
  "observed_on_production": {
    "pg_row": {"key": "keys.random_quantum_api_key", "chars": 40, "updated_at": "2026-10-07T14:58:05Z"},
    "runtime": {"resolve_len": 40, "same_value_in_pg_and_runtime": true, "env_setting_chars": 0},
    "fingerprint_chain": {
      "runtime_key_fingerprint_12": "ccc30b640bbc",
      "mca_random_state.key_fingerprint_12": "ccc30b640bbc",
      "consumed_anu_batches_config_fingerprint_8": "ccc30b64",
      "matches": true
    },
    "no_overwrite_on_restart": {
      "code": "services/pg_db.py:669-673 INSERT ... ON CONFLICT (key) DO NOTHING; services/pg_db.py:857 сид пропускает spec.secret (ключ не сидируется вовсе); services/config_cache.py:193-199 перезапись только через POST /api/config",
      "observed": "updated_at ключа 2026-10-07T14:58:05Z предшествует всем рестартам, включая текущий ExecMainStartTimestamp 2026-11-27T04:46:53Z; NRestarts=0 с момента старта"
    },
    "key_path": "services/mca_random_source.py:4415-4419 _resolve_key(): hot(PG) → env fallback; env пуст, значит действует PG-значение; заголовок x-api-key (services/mca_random_source.py:507)",
    "existing_values_still_served": "739 квантовых draw провайдера `anu` (2026-11-19T21:16Z … 2026-11-24T19:23Z) с партиями, несущими тот же отпечаток"
  },
  "clauses": {
    "key_reaches_provider_path": "наблюдено по цепочке отпечатков PG-ключ = активированное состояние = израсходованные ANU-партии",
    "not_overwritten": "наблюдено (updated_at + DO NOTHING + сид без секретов)",
    "settings_write": "не выполнялся (запрещён рамками прохода)"
  },
  "residual": "Свежий HTTP-запрос с ключом не делался (это условие QAN-REC-ANU-01): «ключ доходит до провайдера» доказан непрерывностью отпечатка и реально израсходованными партиями, а не новым ответом провайдера.",
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/key-scans-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/sql-journal-bundle-2.58.256.json"
  ]
}
```

### 2.7 `QAN-REC-CFG-01` — сохранённые значения читаются рантаймом и переживают рестарт

```json
{
  "row": "QAN-REC-CFG-01",
  "verdict": "VERIFIED_CANDIDATE",
  "class": "production",
  "discriminator": "Сохранённая строка настроек определяет действующий порядок на живом рантайме и после рестарта; несохранённые поля дают ровно заводские значения. Провал: сохранённое значение игнорируется, либо рестарт его сбрасывает/переписывает.",
  "observed_on_production": {
    "saved_rows": {
      "random.fallback_order": {"value": [], "updated_at": "2026-11-23T18:56:42Z", "state": "set"},
      "keys.random_quantum_api_key": {"chars": 40, "updated_at": "2026-10-07T14:58:05Z"},
      "memory.random_fallback_to_pseudorandom": {"value": true, "updated_at": "2026-10-05T03:36:40Z"},
      "memory.random_source": {"value": "quantum", "updated_at": "2026-10-05T03:36:40Z"}
    },
    "not_saved_factory_effective": {
      "random.primary_provider": "строки нет → ibm_quantum, state=absent",
      "random.fallback_enabled": "строки нет → заводское true",
      "keys.random_quantum_plan": "строки нет → Trial (svc._plan())",
      "keys.random_quantum_batch_length": "строки нет → 1024",
      "keys.random_quantum_data_type": "строки нет → uint16",
      "keys.random_quantum_request_timeout_seconds": "строки нет → 5.0",
      "keys.random_quantum_refill_low_watermark": "строки нет → 256",
      "keys.random_quantum_buffer_max_values": "строки нет → 2048"
    },
    "read_by_runtime": "effective_order=[\"ibm_quantum\"] ровно следует сохранённому пустому порядку (services/mca_random_source.py:4546-4566), fallback_setting=true следует сохранённой настройке, key_present=true следует сохранённому ключу",
    "survives_restart": {
      "proof": "после рестарта 2026-11-24T19:54:22Z рантайм применил сохранённый пустой порядок (последний квантовый draw 19:23:52Z → первый PRNG 19:59:29Z); текущий процесс стартовал 2026-11-27T04:46:53Z и читает те же значения (updated_at 11-23 и 10-05)",
      "seed_safety": "INSERT ... ON CONFLICT (key) DO NOTHING (services/pg_db.py:669-673) — существующие значения не перетираются"
    }
  },
  "clauses": {
    "saved_selector_read": "наблюдено: primary отсутствует → заводской ibm_quantum; сохранённый порядок применён как есть",
    "saved_order_read": "наблюдено (effective_order следует `[]`)",
    "saved_refill_limits_read": "неприменимо в этом окне: переопределений refill/лимитов не сохранено, действуют заводские, и рантайм отдаёт именно их",
    "survive_restart": "наблюдено по смене поведения на рестарте и по updated_at относительно ExecMainStartTimestamp"
  },
  "residual": "Живой перезаписи refill/limit через UI не было, поэтому доказано чтение заводских значений и сохранённого порядка, а не сохранённого пользовательского лимита.",
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/key-scans-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/selector-timeline-2.58.256.json"
  ]
}
```

### 2.8 `QAN-REC-ANU-01` — живой запрос не выполнялся (парковка)

```json
{
  "row": "QAN-REC-ANU-01",
  "verdict": "UNVERIFIABLE",
  "class": "production",
  "discriminator": "Строка требует реального HTTP-запроса ANU действующим ключом и получения валидной партии. В этом проходе он сознательно не выполнялся (расход квоты провайдера).",
  "observed_on_production": {
    "client_contract_on_deployed_bytes": {"header": "x-api-key", "endpoint_host": "api.quantumnumbers.anu.edu.au", "data_types": ["hex16", "hex8", "uint16", "uint8"], "length_bounds": [1, 1024], "hex_bounds": [1, 10], "default_timeout_s": 5},
    "key_present": true,
    "anu_reserve": 1053,
    "anu_state": "active",
    "quota": {"period": "2026-11", "success": 6, "failed": 0, "unknown": 0, "manual_checks": 0},
    "existing_anu_values_worked_after_ui_move": "739 квантовых draw провайдера `anu`, 2026-11-19T21:16Z … 2026-11-24T19:23Z",
    "technical_batch_in_ui": "«Дополнительно» свёрнуто и не делает запросов при открытии (details_zero_network — прежняя приёмка 2.58.217, код не менялся)"
  },
  "parked": {
    "precondition": "один реальный HTTP-запрос ANU с сохранённым ключом (расходует квоту провайдера: в текущем периоде уже 6 успешных) И сохранённый порядок, включающий `anu` — сейчас random.fallback_order=[] и ANU вне порядка, поэтому refill/draw до него не дойдут",
    "needs_code": false,
    "who": "DevOps по отдельной авторизации на платный/квотный вызов; затем Reviewer"
  },
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/runtime-snapshot-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/selector-timeline-2.58.256.json"
  ]
}
```

### 2.9 `QAN-REC-FALL-01` — порядок/таймауты: наблюдаемая часть и парковка

```json
{
  "row": "QAN-REC-FALL-01",
  "verdict": "UNVERIFIABLE",
  "class": "production",
  "discriminator": "Проверяемая без провокации сбоя часть: неподтверждённый запас предпочтительного источника не используется, обычный draw не делает сетевых вызовов и не ждёт очередей, при исчерпании порядка и выключенном PRNG отдаётся deferred. Непроверяемая: переход к следующему разрешённому источнику (в порядке он один) и классификация реального сбоя (401/429/timeout).",
  "observed_on_production": {
    "primary_skipped_without_reserve": "ibm_quantum: configured=false, reserve=0 → в effective_provider не попадает, blocker=provider_unconfigured (фальшивого зелёного нет)",
    "draw_path_has_no_network": "services/mca_random_source.py:4816-4879 — draw только reserve_draw (локальный SQLite); HTTP живёт в refill-пути",
    "no_waiting_on_provider_queue": "в 14-дневном журнале 0 строк refill/smoke; IBM не настроен (ibm_state=provider_unconfigured, ключ/CRN отсутствуют), заданий нет; обычные draw идут с интервалом минуты-десятки минут",
    "honest_unavailable_controlled": "при prng_setting=false тот же живой снимок даёт effective_source=deferred, prng_active=false (in-memory, без записи настроек)",
    "next_allowed_source_not_observable": "effective_order=[\"ibm_quantum\"] — второго элемента нет, сохранённый порядок пуст"
  },
  "parked": {
    "precondition_timeout_and_traversal": "сохранённый порядок минимум с одним провайдером после primary (например [\"anu\",\"lfdr\"]) + реальный draw: тогда наблюдаем переход и работу по порядку",
    "precondition_failure_classes": "реальный таймаут/401/429/отказ провайдера (не синтетический запрос) для классификации reason-code и раздельных таймаутов HTTP/очередь/исполнение",
    "needs_code": false,
    "who": "DevOps по факту реального события/после изменения порядка владельцем; вердикт — Reviewer"
  },
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/runtime-snapshot-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/qrng-rfl-2.58.256/raw/sql-journal-bundle-2.58.256.json"
  ]
}
```

## 3. Сводка

| Строка | Вердикт | Класс | Ключевое значение |
|---|---|---|---|
| `QAN-REC-FALL-02` | VERIFIED_CANDIDATE | production | `pseudorandom` + `prng_active=true` + `entropy_class=null` + подпись «не квантовый» + `random_fallback`; сохранённый `true` не перезаписан |
| `QAN-REC-PROV-02` | VERIFIED_CANDIDATE | production | 14 полей значения и 10 полей партии на живых строках; `hardware_quantum` только у квантового; `quantum_seeded` = 0 |
| `QAN-REC-UI-02` | VERIFIED_CANDIDATE | production | served `app.js` sha256 `781bac1c…` = blob коммита; сводка ← `/api/status.random`; сохранённое ≠ фактическое |
| `QAN-REC-ACT-01` | VERIFIED_CANDIDATE | production | 5 425 / 557 совпадает с SQL; вход = один GET `/api/status`; 0 `/api/random` за 7 дней |
| `QAN-REC-SEC-01` | VERIFIED_CANDIDATE | production | 215 907 строк логов и оба бандла — 0 вхождений ключа; `{configured,last4}`; fingerprint не проецируется |
| `QAN-REC-KEY-01` | VERIFIED_CANDIDATE | production | 40 симв., env пуст, `ccc30b640bbc` = состояние = отпечаток израсходованных партий; `updated_at` 2026-10-07 |
| `QAN-REC-CFG-01` | VERIFIED_CANDIDATE | production | сохранённый `[]` применён и пережит рестарт 11-24T19:54:22Z; лимиты — заводские |
| `QAN-REC-ANU-01` | UNVERIFIABLE | production | живой ANU-запрос не выполнялся (квота); клиентский контракт на выложенных байтах цел |
| `QAN-REC-FALL-01` | UNVERIFIABLE | production | primary без запаса не используется, draw без сети; переход/сбои — только при непустом порядке и реальном отказе |

## 4. Источники доказательств (все — production, кроме отмеченного controlled)

| Файл | Что внутри |
|---|---|
| `raw/identity-2.58.256.txt` | SHA/версия/юнит/время/диск/БД/сокеты |
| `raw/runtime-snapshot-2.58.256.json` | `status_snapshot()` на живых данных, проекция recent draws, `runtime_prng_off` (controlled), клиент ANU |
| `raw/sql-journal-bundle-2.58.256.json` | партии/журнал/состояние/квота, скан журнала, sha256 отдаваемого бандла |
| `raw/selector-timeline-2.58.256.json` | сырая строка `random.fallback_order`, таймлайн квантовых/PRNG draw, сверка с рестартом 2.58.244 |
| `raw/key-scans-2.58.256.json` | цепочка отпечатков ключа, эффективные лимиты, контракт ANU, сканы логов/файлов, HTTP-строки журнала |

## 5. Команды (воспроизведение)

```
# 1) recon: идентичность и границы (один SSH, stdin-скрипт)
type recon.sh | ssh -i <key> root@<prod>          # bash читает скрипт со stdin

# 2..4) пробы: скрипт подаётся в stdin, код deployed, без .pyc, без файлов на хосте
type probe.py  | ssh -i <key> root@<prod> "cd /var/www/admin_bot && PYTHONDONTWRITEBYTECODE=1 timeout 300 venv/bin/python -B -"
type probe2.py | ssh -i <key> root@<prod> "cd /var/www/admin_bot && PYTHONDONTWRITEBYTECODE=1 timeout 240 venv/bin/python -B -"
type probe3.py | ssh -i <key> root@<prod> "cd /var/www/admin_bot && PYTHONDONTWRITEBYTECODE=1 timeout 240 venv/bin/python -B -"
```

Внутри проб: `SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`; `aiosqlite.connect("file:...?mode=ro", uri=True)` +
`PRAGMA query_only=ON`; `RandomSourceService(auto_refill=False)`; ни одного `POST`, ни одного `httpx`/`requests` вызова.

## 6. Что осталось непроверенным и почему

* **HTTP-payload `/api/status` с TMA-сессией** не снимался: initData нет, а подделывать её запрещено.
  Заменено: тот же код формирования снимка на живых данных + побайтовое совпадение отдаваемого бандла с коммитом.
* **Буквальная дельта draw/batch при открытии страницы** не снята: авторизованных открытий в окне 7 дней не было.
  Заменено: путь открытия (один GET, ни одного write/сетевого вызова) и исполнение status-пути на read-only БД.
* **`field`/`uses` подблоки DTO** не исполнялись (нужны chat-scope/`mca_events`); их SQL — только чтение
  (`mca_random_draws`, `mca_events`), источник чисел проверен отдельно.
* **Шифрование ключа at-rest в PG** не проверялось (вне строки SEC-01).
* **Реальный отказ провайдера** не провоцировался: строка FALL-01 в этой части запаркована.

## 7. Наблюдения (не блокируют строки, не являются приёмкой)

* **O-1 (продуктовое состояние, требует решения владельца/PM).** `random.fallback_order=[]` держит
  ANU/LfDR вне порядка: при 2 076 доступных квантовых значениях все розыгрыши с
  `2026-11-24T19:59Z` идут локальным PRNG. Поведение соответствует контракту («пустой = без резерва»),
  но если пустой порядок не был осознанным решением, его нужно вернуть через UI — запись настройки
  вне рамок этого прохода.
* **O-2 (формулировка).** В PRNG-режиме UI пишет «псевдослучайный (локальный) — ключ не настроен»:
  причина относится к основному источнику (IBM), но текст не называет субъект, и его легко прочитать
  как «ключ ANU не настроен», хотя ключ ANU есть (`key_present=true`, ANU `active`).
  `randomNowView()` называет провайдера только когда `effectiveProvider != primaryId`.
* **O-3 (диск, P0-PROD-DISK-01 §8).** На хосте лежат 4 служебные копии БД ≈26 GB
  (`pre_migration_20261127_010909.db`, `backups/predeploy-258255-…`, `backups/predeploy-258256-…`,
  `backups/local_database_20261127.db`). `python manage.py disk audit` / `cleanup --apply` этим
  проходом не выполнялись (read-only); retention по deploy-пулу (keep=2) стоит прогнать штатным DevOps-шагом.
* **O-4 (логи).** В 14-дневном журнале нет ни одной строки refill/smoke — это ожидаемо при пустом
  порядке, но означает, что «живой refill» в окне не наблюдался вообще.
