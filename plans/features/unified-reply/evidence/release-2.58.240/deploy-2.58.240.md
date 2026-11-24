# Deploy 2.58.240 — UNIFIED-REPLY UR-C-CLOCK

- **Роль:** DevOps. Хост `192.255.209.205`, checkout `/var/www/admin_bot`, unit `admin_bot`.
- **Авторизация:** delta review `delta-review-r1.md`
  (sha256 `d8884189e286371bda7f79db3a27889956c7d284ef41cbe48b4d35d36c2b1e37`)
  = `APPROVED_FOR_DEPLOY`, блокирующих findings нет; deploy_condition — ровно `f7e20e15d…`.
- **Итог:** **DEPLOY OK**. Выложен **точный content RC `f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9`**
  (detached), версия **2.58.240**. Branch tip `6782710c3` **не** выкладывался.
- **SSH-сессии (fail2ban-дисциплина):** 1 recon `09:26:18Z`; 1 основной прогон `09:31:40–09:38:22Z`;
  3 read-only наблюдения `09:44:05Z`, `09:47:06Z`, `09:50:17Z` с интервалом ≥2.5 мин.
  Пароль в командной строке не передавался, один логин на прогон, ретраев и параллельных сессий нет.

```json
{
  "release": "2.58.240",
  "deploy_mode": "code-only",
  "host": "192.255.209.205",
  "checkout": "/var/www/admin_bot",
  "unit": "admin_bot",
  "authorization": {"delta_review_sha256": "d8884189e286371bda7f79db3a27889956c7d284ef41cbe48b4d35d36c2b1e37",
                    "verdict": "APPROVED_FOR_DEPLOY", "blocking_findings": 0},
  "deployed": {
    "sha": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
    "version": "2.58.240",
    "checkout_mode": "detached",
    "tree_expected": "85777a31428eb6cfb6ea7a3094b71fa3a9e08826",
    "tree_actual": "85777a31428eb6cfb6ea7a3094b71fa3a9e08826",
    "branch_tip_not_deployed": "6782710c37be3cf4ff64c7c39b7adf86f3e718f7",
    "branch_tip_diff_vs_rc": "2 files, +370, только plans/features/unified-reply/evidence/release-2.58.240/",
    "base_rollback_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
    "base_version": "2.58.239",
    "manifest_deployed_at": "2026-11-24T09:36:13.845148Z",
    "restart_at": "2026-11-24T09:36:15Z",
    "manifest": {"effect": "deploy", "deployer": "devops-258240", "dirty_tracked": false,
                 "previous_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
                 "previous_version": "2.58.239"},
    "dirty_tracked_post": 0,
    "schema_delta_files": 0,
    "web_delta_files": 0
  },
  "preflight": {"head": "6123a1469bbfe1019d0a1ecdb65c383988444655", "version": "2.58.239",
                "dirty_tracked": 0, "service": "active", "nrestarts": 0, "main_pid": 3777360,
                "health": {"status": "ok", "version": "2.58.239"},
                "host_manifest_before": {"deployed_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
                                         "version": "2.58.239",
                                         "previous_sha": "b81ec52aa4834896c8e901269e69058612ae81bf",
                                         "previous_version": "2.58.238"},
                "disk_avail_bytes": 54938501120,
                "sqlite_user_version": 48, "tables": 130},
  "backup": {"path": "/var/www/admin_bot/backups/predeploy-258240-20261124T093140Z.db",
             "bytes": 5585489920,
             "sha256": "a30ae96c7b329fe0f6509d78a4ef4e548d2ad42df3cdb0ecda2e3df98c10a488",
             "quick_check": "ok", "user_version": 48, "tables": 130,
             "owner_mode": "adminbot:adminbot 600",
             "mode": "vacuum_into_readonly", "elapsed_s": 272},
  "post": {"health_local": {"status": "ok", "version": "2.58.240"},
           "health_public": {"status": "ok", "version": "2.58.240"},
           "sqlite": {"user_version": 48, "tables": 130, "pending": [], "ddl": 0},
           "service": {"active": "active", "nrestarts": 0, "main_pid": 3817811,
                       "exec_start": "2026-11-24T09:36:15Z", "procs": 1},
           "journal_at_09:38": {"lines": 162, "error": 0, "critical": 0, "traceback": 0,
                                "exception": 0, "worker_lost": 0},
           "journal_final_09:50": {"lines": 742, "error": 2, "critical": 0, "traceback": 0,
                                   "error_source": "services.anticliche_worker (pre-existing)"},
           "served": {"app_js_sha256": "d97fca59a05b10ecc96a8684f55a66494ad0ab6ec47f6ae01bc45fa6c77b807a",
                      "app_js_bytes": 2657173, "disk_eq_local_eq_public": true,
                      "index_pins": "app.css?v=2.58.240, app.js?v=2.58.240"},
           "identity": {"code": "verified_deployed", "reason": "",
                        "deployed_sha": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
                        "checkout_sha": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
                        "runtime_version": "2.58.240", "manifest_version": "2.58.240",
                        "version_consistent": true, "dirty": false}},
  "config_preservation": {"pg_config_tables": 10, "pg_config_rows": 1695,
                          "digest_before": "a68a7b640abf1da0582883f78c370c61a3829b58eff997297b40ba130a4232d0",
                          "digest_after": "a68a7b640abf1da0582883f78c370c61a3829b58eff997297b40ba130a4232d0",
                          "match": true,
                          "pg_container_started_at_unchanged": "2026-11-11T19:46:08.943789039Z"},
  "clock_observability": {"clock_included_true": 0, "clock_included_false": 1,
                          "skip_reason": "no_time_block", "fields_emitted":
                          ["module", "step", "channel", "chat_id", "clock_included", "skip_reason"],
                          "fallback_clock_dropped_code_path": "services/direct_execution.py"},
  "n2_watch": {"NoApiKeyForChat": 0, "budget_refusal": 0, "FAILURE_NO_KEY": 0,
               "classify_llm_failure": 0},
  "disk": {"avail_before": 54938501120, "avail_after_backup": 49352925184,
           "cleanup_deleted": "predeploy-258238-20261123T043230Z.db",
           "cleanup_freed_bytes": 5369356288, "deploy_pool_keep": 2,
           "deploy_pool_remaining": ["predeploy-258239-20261124T061843Z.db",
                                     "predeploy-258240-20261124T093140Z.db"],
           "avail_final": 54730911744, "own_temp_removed": true},
  "rollback": {"executed": false, "code_only_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
               "ddl": 0, "migrations": 0, "flags": 0, "ui": 0},
  "verdict": "DEPLOY_OK"
}
```

## 1. Preflight (read-only, `09:31:40Z`)

| Параметр | Значение |
|---|---|
| HEAD | `6123a1469bbfe1019d0a1ecdb65c383988444655` (detached) |
| tracked dirty | 0 |
| unit | `active`/`running`, `NRestarts=0`, MainPID `3777360` |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.239"}` (порт 8000) |
| SQLite | `user_version=48`, 130 таблиц |
| Диск | avail `54 938 501 120 B`; порог `db 5 856 358 400 + 3 GB` пройден |

**Хостовый манифест ДО деплоя** — фактическое чтение (`URC240-DR2`):

```json
{"deployed_at": "2026-11-24T06:23:06.823062Z",
 "deployed_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655", "version": "2.58.239",
 "deployer": "devops-258239", "effect": "deploy", "dirty_tracked": false,
 "previous_sha": "b81ec52aa4834896c8e901269e69058612ae81bf", "previous_version": "2.58.238",
 "schema": 1}
```

Поэтому dry-run в чистом checkout и давал `previous_sha=null`: `.deploy/release.json`
gitignored и в момент сборки отсутствовал. На хосте манифест был, и после деплоя
`previous_sha/previous_version` заполнились корректно (`6123a1469` / `2.58.239`).

## 2. Pre-deploy backup

| Свойство | Значение |
|---|---|
| Путь | `/var/www/admin_bot/backups/predeploy-258240-20261124T093140Z.db` |
| Размер | **5 585 489 920 B** |
| sha256 | `a30ae96c7b329fe0f6509d78a4ef4e548d2ad42df3cdb0ecda2e3df98c10a488` |
| Integrity | `quick_check=ok`, `user_version=48`, 130 таблиц |
| Владелец/режим | `adminbot:adminbot 600` |
| Метод | `VACUUM INTO` из read-only подключения (`mode=ro`); писался как `.partial` и переименован только после проверки (≈272 с) |

PG-дамп не требовался: DDL 0, миграций 0, схема PG не менялась, контейнер
`adminbot-postgres` не перезапускался.

## 3. Выкладка

| Шаг | Результат |
|---|---|
| `git fetch --prune origin` | rc=0 |
| `git cat-file -t f7e20e15d…` | `commit` |
| `git checkout --detach f7e20e15d…` | rc=0, HEAD = `f7e20e15d…` |
| `HEAD^{tree}` | `85777a31428eb6cfb6ea7a3094b71fa3a9e08826` == ожидаемое |
| tracked dirty после checkout | 0 |
| файлов миграций/DDL в дельте `6123a1469..HEAD` | 0 |
| файлов `web/` в дельте | 0 |
| blob `web/app.js` на диске | `b36974e3c1101bff9de2635b2f71f949f2109923` == blob RC; 2 657 173 B |
| `tools/release_manifest.py --deployer devops-258240 --effect deploy` | rc=0, `deployed_at=2026-11-24T09:36:13.845148Z` |
| `systemctl restart admin_bot` | rc=0 |
| health | 200 `2.58.240` с **1-й** попытки |

Порядок «манифест → рестарт» соблюдён, поэтому identity может быть `verified_deployed`
(`process_start 09:36:15Z` > `manifest deployed_at 09:36:13.845Z`).

## 4. Post-deploy проверки

| Проверка | Результат |
|---|---|
| `/healthz` local | **200** `{"status":"ok","version":"2.58.240"}` |
| `/healthz` public (`admin-bot.duckdns.org`) | **200** `2.58.240` |
| Service | `active`, **`NRestarts=0`**, MainPID `3817811`, exec start `09:36:15Z`, **1** процесс |
| SQLite | `user_version=48`; 130 таблиц (== до); startup `pending=[]`; **DDL 0** |
| Identity | `code=verified_deployed`, `reason=""`, `deployed_sha == checkout_sha == f7e20e15d…`, `runtime=manifest=2.58.240`, `version_consistent=true`, `dirty=false` |
| Journal `09:36:15–09:38:22` | 162 строки; **0** ERROR, **0** CRITICAL, **0** Traceback, **0** Exception, **0** worker_lost |
| Journal `09:50:17` (steady state) | 742 строки; 2 ERROR (см. §8, pre-existing `anticliche`), **0** Traceback, **0** CRITICAL |
| `/web/app.js` | 2 657 173 B; sha256 `d97fca59…` — **disk == local HTTP == public HTTP** |
| `/web/index.html` | `app.css?v=2.58.240`, `app.js?v=2.58.240` |
| Auth boundary | `/api/status` → **401** (маршрут зарегистрирован, не 404) |
| Steady state `09:44Z` / `09:47Z` / `09:50Z` | health 200 `2.58.240`, `NRestarts=0`, 1 процесс, HEAD `f7e20e15d`, dirty 0 |

## 5. Сохранность настроек / профилей / промптов / ключей

Сравнение до/после по конфигурационному срезу PostgreSQL (10 таблиц, 1 695 строк, regex
`setting|profile|prompt|admin|role|budget|byok|timezone`). Значения **не печатались**:
на таблицу считался `count:md5(string_agg(...))`, затем один агрегированный sha256.

```
PG_DIGEST_BEFORE=a68a7b640abf1da0582883f78c370c61a3829b58eff997297b40ba130a4232d0
PG_DIGEST_AFTER =a68a7b640abf1da0582883f78c370c61a3829b58eff997297b40ba130a4232d0
PG_DIGEST_MATCH=YES
```

Контейнер PG `StartedAt=2026-11-11T19:46:08.943789039Z` — **до и после** одинаков, т.е.
хранилище настроек не перезапускалось и не мигрировалось. Деплой code-only; записи
пользовательских настроек в коде релиза отсутствуют.

## 6. Диск / retention / гигиена (P0-PROD-DISK-01)

| Шаг | Результат |
|---|---|
| `disk audit` до cleanup | `deploy_backup` 3 шт. (15.4 GiB), `db_backup` 1 (5.0 GiB), total 20.4 GiB |
| `disk cleanup --apply` | `deleted=1 bytes_freed=5 369 356 288 (5.0 GiB) skipped=0 errors=0` |
| Удалён | `predeploy-258238-20261123T043230Z.db` (вне политики) |
| Deploy-пул **keep=2** | `predeploy-258239-…db` + `predeploy-258240-…db` |
| Диск | `54 938 501 120` → (backup) `49 352 925 184` → (финал) **`54 730 911 744` B** |
| Свои временные файлы | `/tmp/.predeploy258240.sha` удалён, `TMP_258240_AFTER_DEL=0`; `.partial` — 0; агентских процессов — 0 |

## 7. Проверки релиза (наблюдаемость UR-C-CLOCK)

| Что | Результат |
|---|---|
| `clock_included=false` на техническом пути | **1** запись: `chat_id=None`, `skip_reason=no_time_block` (естественный вызов, не форсировался) |
| Поля наблюдаемости в логе | фактически эмитятся `module`, `step`, `channel`, `chat_id`, `clock_included`, `skip_reason` |
| `clock_included=true` на пользовательском пути | **0** — естественного answer-запроса за окно наблюдения (≈14 мин) не было |
| `fallback_clock_dropped` как код-путь | присутствует: `services/direct_execution.py` (2 вхождения); не форсировался |
| `URC-CLOCK-N2` `NoApiKeyForChat` | **0** |
| `URC-CLOCK-N2` budget-refusal (`budget_exceeded\|refus\|denied\|BudgetExceeded`) | **0** |
| `FAILURE_NO_KEY` / `classify_llm_failure` | **0** / **0** |

Честная интерпретация: технический путь подтверждён (блок часов не протекает в tool-путь,
`skip_reason` заполняется). Answer-путь за окно не наблюдался — это отсутствие трафика,
а не подтверждённый отказ.

## 8. Pre-existing ошибки (отдельно от релиза)

1. **Pre-restart traceback** (окно `08:56–09:36`): 1 шт., класс
   `services.llm_client.LLMBadResponseError`, кадры `services/llm_client.py` и
   `services/initiative_observer.py`. Возник **до** выкладки.
2. **2 ERROR после рестарта** (`09:41:19Z`), logger `services.anticliche_worker`:
   `event=pipeline_step component=anticliche step=fetch status=error reason=sources_unavailable`
   и `step=refresh status=fetch_error reason=wikipedia count=0`. Traceback отсутствует —
   это отказ внешнего источника, а не исключение кода.
3. **Эти ошибки — recurring pre-existing**, не регрессия релиза (logger не входит в дельту
   `6123a1469..f7e20e15d`). Журнал по UTC-дням: `18.11` — 10, `19.11` — 4, `20.11` — 14,
   `21.11` — 12, `22.11` — 12, `23.11` — 2, `24.11` — 4. Причины за 7 дней:
   `reason=sources_unavailable` 29, `reason=wikipedia` 29, `reason=started` 32.
4. За 7 дней до деплоя в журнале есть и другие pre-existing ERROR-логгеры
   (`services.llm_client` 123, `services.anticliche_worker` 58, `services.summary_memory` 27,
   `services.mca_events` 19, `services.image_generation` 8, `apscheduler` 7,
   `services.summary_generator` 5, `aiogram.dispatcher` 2) — это фоновая картина проекта,
   с 2.58.240 не связанная; новых классов после рестарта не появилось.

## 9. Rollback (не выполнялся)

Готовность: code-only возврат на `6123a1469bbfe1019d0a1ecdb65c383988444655` (2.58.239;
DDL 0, миграций 0, флагов 0, UI 0). На месте: pre-deploy backup
`predeploy-258240-20261124T093140Z.db` (sha256 выше) и предыдущий
`predeploy-258239-20261124T061843Z.db`. Откат данных не требуется.

## 10. Что не удалось проверить (честные ограничения)

1. `clock_included=true` на реальном пользовательском answer-пути — естественного запроса
   в окне ≈14 мин не было (0). Подтверждено обратное: поле эмитится, `skip_reason` работает.
2. `VER_NOW`/`VER_AFTER` в моём основном прогоне пусты: `cut -d'"'` исказился при передаче
   через SSH-обёртку (`cut: the delimiter must be a single character`). Это дефект **моей
   команды**, не продукта: версия независимо подтверждена `/healthz` (local+public),
   манифестом, `identity.runtime_version` и пинами `index.html`.
3. `URC-CLOCK-R2-A` (`image_day`/`image_next_reset` для чата с legacy/`GOODMORNING_TZ`-поясом)
   не проверялся: требует реального chat-контекста с таким поясом. Остаётся BACKLOG_ONLY.
4. Тяжёлые функциональные прогоны (LLM-генерация, поиск/YouTube) в этом деплое не
   инициировались: `N2`-наблюдение выполнено по фактическому журналу (0 отказов), а не
   синтетическим запросом.
