# Deploy 2.58.241 — EMBED-SIMPLIFY (слайс `SIMPLIFY`)

- **Роль:** DevOps (subagent). Хост `192.255.209.205` (`vps159032-gqg`), checkout `/var/www/admin_bot`,
  unit `admin_bot` (user `adminbot`). Окно: `2026-11-24T11:56:55Z`–`12:10:56Z`.
- **Авторизация:** независимое ревью дельты `delta-review-r1.md`
  (sha256 `3d67ddd75d05f101ac8a2e2df097c391ef4f1ee7e39fc64c2e099a7512ca9d02`) = **`APPROVED_FOR_DEPLOY`**,
  candidate `3f42cfdd1…`, blocking findings **0**, non-blocking `EMB-241-DR1-N1..N4` (backlog).
- **Итог:** **DEPLOY OK**. Выложен ровно `3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c` (detached),
  tree `853dd3b471034fb297753604d98367ed208dbf6f`, версия **2.58.241**. Rollback — `f7e20e15d`.
- **Режим:** code-only. DDL 0 (схема побайтно равна pre-deploy backup), миграций 0, флагов 0,
  новых настроек 0, `web/*` 0 (визуальный гейт не применим).
- **SSH (fail2ban-дисциплина):** 5 подключений, все одиночные, интервал ≥ 1 мин, без ретраев:
  `11:56:55Z` (recon+preflight), `11:58:11Z` (backup+deploy+restart), `12:04:48Z` и `12:07:49Z`
  (функциональные прогоны; первый прогон упал на локальном баге harness до каких-либо мутаций),
  `12:10:56Z` (steady state + гигиена). Ни одного auth-фейла.

```json
{
  "release": "2.58.241",
  "slice": "SIMPLIFY",
  "deploy_mode": "code-only",
  "authorization": {"delta_review_sha256": "3d67ddd75d05f101ac8a2e2df097c391ef4f1ee7e39fc64c2e099a7512ca9d02",
                    "verdict": "APPROVED_FOR_DEPLOY", "blocking_findings": 0},
  "deployed": {
    "sha": "3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c",
    "tree_expected": "853dd3b471034fb297753604d98367ed208dbf6f",
    "tree_actual": "853dd3b471034fb297753604d98367ed208dbf6f",
    "checkout_mode": "detached", "dirty_tracked": 0,
    "version": "2.58.241", "runtime_version": "2.58.241",
    "base_rollback_sha": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
    "base_version": "2.58.240",
    "manifest": {"deployed_at": "2026-11-24T12:03:22.327118Z", "deployer": "devops-258241",
                 "previous_sha": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
                 "previous_version": "2.58.240", "dirty_tracked": false, "effect": "deploy"},
    "manifest_before": {"deployed_sha": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
                        "version": "2.58.240", "previous_sha": "6123a1469bbfe1019d0a1ecdb65c383988444655",
                        "previous_version": "2.58.239"},
    "restart_at": "2026-11-24T12:03:22Z", "process_start": "2026-11-24T12:03:23Z"
  },
  "delta": {"files": 42, "web": 0, "migrations": 0, "services_database_py": 0,
            "graphrag_rebuild_py": 0, "slice_code_files": ["services/embedding_control_plane.py",
            "services/llm_client.py", "services/summary_memory.py"]},
  "preflight": {"head": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9", "dirty_tracked": 0,
                "dirty_untracked": 0, "health": {"local": "2.58.240", "public": "2.58.240"},
                "active": "active", "nrestarts": 0, "main_pid": 3817811,
                "exec_start": "2026-11-24T09:36:15Z", "procs": 1,
                "db_bytes": 5882081280, "disk_avail_bytes": 54717038592},
  "backup": {"path": "/var/www/admin_bot/backups/predeploy-258241-20261124T115812Z.db",
             "bytes": 5609562112,
             "sha256": "136ec1faf0a62aeae877bc6781831f186df644e1070a7da036da32359e8ab636",
             "quick_check": "ok", "user_version": 48, "tables": 130,
             "graph_facts": 39285, "graph_facts_vec": 39398,
             "owner_mode": "adminbot:adminbot 600", "mode": "vacuum_into_readonly",
             "elapsed_s": 194},
  "post": {"health": {"local": "2.58.241", "public": "2.58.241"},
           "service": {"active": "active", "nrestarts": 0, "main_pid": 3849390,
                       "exec_start": "2026-11-24T12:03:23Z", "procs": 1},
           "identity": {"code": "verified_deployed", "reason": "",
                        "deployed_sha": "3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c",
                        "checkout_sha": "3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c",
                        "runtime_version": "2.58.241", "manifest_version": "2.58.241",
                        "version_consistent": true, "dirty": false,
                        "sources": ["release_manifest", "git_head", "git_cli",
                                    "runtime_app_version", "process_start"], "conflict": []},
           "sqlite": {"user_version": 48, "tables": 130,
                      "schema_migrations": {"rows": 37, "max_version": 48},
                      "ddl": 0, "ddl_schema_identical_to_backup": true},
           "served": {"app_js_bytes": 2657173,
                      "app_js_sha256": "d97fca59a05b10ecc96a8684f55a66494ad0ab6ec47f6ae01bc45fa6c77b807a",
                      "disk_eq_local_eq_public": true,
                      "index_pins": "app.css?v=2.58.241, app.js?v=2.58.241 (/web/ and public /web/)",
                      "root_slash": "307 redirect", "api_status": 401},
           "journal": {"lines": 584, "error": 2, "critical": 0, "traceback": 0,
                       "exception": 0, "worker_lost": 0,
                       "error_source": "services.anticliche_worker (pre-existing class)"}},
  "effective_config": {
    "profiles": {"primary": {"base": "https://api.nano-gpt.com/api/v1", "model": "gemini-embedding-001",
                             "group": "apinet_paid", "source": "hot"},
                 "fallback_1": {"base": "https://generativelanguage.googleapis.com/v1beta/openai",
                                "model": "gemini-embedding-001", "group": "google_free_1", "source": "hot"},
                 "fallback_2": {"base": "https://generativelanguage.googleapis.com/v1beta/openai",
                                "model": "gemini-embedding-001", "group": "google_free_2", "source": "hot"}},
    "dims": {"value": 3072, "source": "hot (models.embedding_dim)", "ddl": "float[3072]"},
    "credentials": {"pool": 3, "key_source": "hot", "primary_len": 44, "primary_sha8": "f1a3725f",
                    "fallback1_sha8": "e921b1b6", "fallback2_sha8": "08a15809"},
    "env_note": "EMBEDDING_BASE_URL в unit задан (apinet), но effective primary — PG-значение NanoGPT (hot)"
  },
  "legs": {"primary": {"ok": true, "http": 200, "dims": 3072, "latency_ms": [1362, 4820]},
           "fallback_1": {"ok": true, "http": 200, "dims": 3072, "latency_ms": [663, 388]},
           "fallback_2": {"ok": true, "http": 200, "dims": 3072, "latency_ms": [339, 475]},
           "executor": {"vectors": 1, "dims": 3072, "credentials_used": ["primary"],
                        "attempts": 1, "http_calls": 1, "deferred": 0}},
  "memory_write": {"result": "saved", "elapsed_ms": 820, "fact_id": 40077,
                   "chat_id": -1002661910336, "origin": "user_memory", "status": "confirmed",
                   "weight": 1.0, "importance": 8, "created_at": 1795522188,
                   "expires_at": 1795608588, "vec_dims": 3072, "embedding_i8": true,
                   "counts": {"graph_facts": "39285->39286", "graph_facts_vec": "39398->39399"},
                   "compat": {"state": "compatible", "class": "ADMITTED_COMPATIBLE",
                              "serviceable": true, "needs_probe": false, "action": "none"},
                   "gate": {"reads": true, "writes": true}},
  "semantic_read": {"query_dims": 3072, "candidates": 65, "target_rank": 1,
                    "cosine": 0.819402, "rank1_fact_id": 40077},
  "log_markers": {
    "window_old": "2026-11-23T12:09:53Z..2026-11-24T12:03:23Z (2.58.240)",
    "window_new": "2026-11-24T12:03:23Z.. (2.58.241)",
    "old": {"identity changed - rebuild required": 12, "not serviceable": 15,
            "compatibility probe pending": 0, "EMBEDDING_COMPAT_": 0,
            "embed credential auth_failed": 0, "COMPAT_": 0, "compat_insufficient": 0,
            "vector writes blocked": 0, "fallback route not admitted": 0, "REINDEX_REQUIRED": 0},
    "new": {"identity changed - rebuild required": 0, "compatibility probe pending": 0,
            "EMBEDDING_COMPAT_": 0, "embed credential auth_failed": 0,
            "not serviceable": 1, "COMPAT_": 0, "compat_insufficient": 0,
            "vector writes blocked": 0, "fallback route not admitted": 0, "REINDEX_REQUIRED": 0},
    "not_serviceable_new_source": "smart_archive | superseded | source empty — pre-existing class",
    "compat_paused_jobs": 0
  },
  "generations": {"rows": 4,
                  "graph_facts_vec": "gen1 active, model=gemini-embedding-001, dims=3072, casefold-strip-v1",
                  "smart_archive": "gen1..gen3 superseded",
                  "active_rows_with_namespaced_model": 0},
  "pg_config_digest": {"tables": 10, "rows": 1695,
                       "before": "a3e519e09ad7f441850b6a71efabf190f16ac7c38716ce46264435383459dbc9",
                       "after": "a3e519e09ad7f441850b6a71efabf190f16ac7c38716ce46264435383459dbc9",
                       "match": true},
  "disk": {"avail_before": 54717038592, "avail_after_backup": 49104261120,
           "cleanup_deleted": "predeploy-258239-20261124T061843Z.db",
           "cleanup_freed_bytes": 5550247936, "deploy_pool_keep": 2,
           "deploy_pool_remaining": ["predeploy-258240-20261124T093140Z.db",
                                     "predeploy-258241-20261124T115812Z.db"],
           "avail_final": 54663745536, "own_temp_removed": true, "partial_files": 0},
  "rollback": {"executed": false, "code_only_sha": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
               "ddl": 0, "migrations": 0, "flags": 0, "data_migration": false},
  "verdict": "DEPLOY_OK"
}
```

## 1. Preflight (`11:56:55Z`, read-only)

| Проверка | Значение |
|---|---|
| HEAD / tree | `f7e20e15d…` / `85777a31428eb6cfb6ea7a3094b71fa3a9e08826` |
| tracked / untracked dirty | 0 / 0 |
| unit | `active`/`running`, `NRestarts=0`, MainPID `3817811`, exec start `09:36:15Z`, 1 процесс |
| `/healthz` local + public | 200 `{"status":"ok","version":"2.58.240"}` оба |
| SQLite | `user_version=48`, 130 таблиц |
| БД / диск | 5 882 081 280 B; avail `54 717 038 592 B` (нужно ≈ БД + 3 GB — с запасом) |
| `.deploy/release.json` (до) | `deployed_sha=f7e20e15d`, `version=2.58.240`, **`previous_sha=6123a1469…`** (`2.58.239`) |
| target SHA на хосте | отсутствовал → `git fetch --prune origin` (rc=0), затем `cat-file -t` = `commit` |
| backups до | 3 deploy-копии (16.56 GB суммарно) + daily `local_database_20261124.db` |

## 2. Pre-deploy backup

| Параметр | Значение |
|---|---|
| Путь | `backups/predeploy-258241-20261124T115812Z.db` |
| Байты | **5 609 562 112** |
| sha256 | `136ec1faf0a62aeae877bc6781831f186df644e1070a7da036da32359e8ab636` |
| Integrity | `quick_check=ok`, `user_version=48`, 130 таблиц, `graph_facts=39285`, `graph_facts_vec=39398` |
| Владелец/режим | `adminbot:adminbot 600` |
| Метод | `VACUUM INTO` из read-only подключения (`mode=ro`), `.partial` → rename только после успеха; 194 с |

PG-дамп не делался: PG-схема и данные этим релизом не меняются (DDL 0), см. §6 (digest).

## 3. Выкладка

| Шаг | Результат |
|---|---|
| `git fetch --prune origin` | rc=0 (подтянуты `release/embed-simplify-2.58.241`, `fix/embed-simplify-2026-11-24`, `feat/qrng-ibm-p5b`) |
| `git checkout --detach 3f42cfdd1…` | rc=0, HEAD = `3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c` |
| `HEAD^{tree}` | `853dd3b471034fb297753604d98367ed208dbf6f` == ожидаемое (**YES**) |
| tracked dirty после checkout | 0 |
| `APP_VERSION` в файле | `2.58.241` |
| Дельта `f7e20e15d..HEAD` | **42** файла; `web/` **0**, `migrations/` **0**, `services/database.py` **0**, `services/graphrag_rebuild.py` **0**; код слайса — 3 файла (`embedding_control_plane.py`, `llm_client.py`, `summary_memory.py`) |
| `web/app.js` на диске | 2 657 173 B, sha256 `d97fca59…b807a` (не изменился) |
| `tools/release_manifest.py --effect deploy` | rc=0, `deployed_at=2026-11-24T12:03:22.327118Z`, `previous_sha=f7e20e15d…`, `previous_version=2.58.240`, `dirty_tracked=false` |
| `systemctl restart admin_bot` | rc=0 (после записи манифеста) |
| health | 200 `2.58.241` с **1-й** попытки |

## 4. Post-deploy: базовые проверки

| Проверка | Результат |
|---|---|
| `/healthz` local / public | 200 `2.58.241` / 200 `2.58.241` |
| Service | `active`, **`NRestarts=0`**, MainPID `3849390`, exec start `12:03:23Z`, **1** процесс (`bot.py`) |
| Identity (in-process `deploy_identity.collect_identity` с реальным `process_started_at` сервиса) | `code=verified_deployed`, `reason=""`, `deployed_sha == checkout_sha == 3f42cfdd1…`, `runtime=manifest=2.58.241`, `version_consistent=true`, `dirty=false`, `conflict=[]` |
| SQLite | `user_version=48`, 130 таблиц, `schema_migrations` 37 строк / max 48, **DDL 0** (схема `sqlite_master` побайтно равна pre-deploy backup: `schema_sha=e3b8d01c3742ee2b`, см. §7) |
| Journal `12:03:23Z→12:10:56Z` | 584 строки; **2** ERROR, **0** CRITICAL, **0** Traceback, **0** Exception, **0** worker_lost |
| `/web/app.js` | 2 657 173 B; sha256 `d97fca59…` — **disk == local HTTP == public HTTP** |
| `/web/index.html` | `app.css?v=2.58.241`, `app.js?v=2.58.241` (local и public) |
| `/` | 307 redirect (приложение живёт под `/web/`); `/index.html` → 404 |
| `/api/status` | **401** (auth boundary на месте, не 404) |

ERROR-строки за окно — только известный pre-existing класс `services.anticliche_worker`
(`step=fetch reason=sources_unavailable`, `step=refresh reason=wikipedia count=0`), тот же класс
в 2.58.240 (§8).

## 5. Release-specific proof (blocking)

### 5.1 Effective embedding config (аудит §7 п.1–3)

Источник каждого значения: `hot` = PostgreSQL `bot_settings` (runtime-значение), `env` = окружение
unit, `default` = дефолт кода. Значения ключей не выбирались — только `len/sha8/last4`.

| Параметр | Значение | Источник |
|---|---|---|
| primary base_url | `https://api.nano-gpt.com/api/v1` | **hot** (`models.embedding_base_url`, upd `2026-11-23 12:03:26Z`) |
| primary model | `gemini-embedding-001` | **hot** (`models.embedding_model_name`, upd `2026-08-29 17:04:33Z`) |
| dims | `3072` | **hot** (`models.embedding_dim`) + DDL `float[3072]` |
| fallback_1 | `…googleapis.com/v1beta/openai`, `gemini-embedding-001`, группа `google_free_1` | **hot** (`models.embedding_fallback1_*`, upd `2026-10-22 16:41:12Z`) |
| fallback_2 | тот же Google endpoint, `gemini-embedding-001`, группа `google_free_2` | **hot** (`models.embedding_fallback2_*`, upd `2026-10-22 16:41:34Z`) |
| ключи | alias `primary` (len 44, sha8 `f1a3725f`, last4 `349c`), `fallback_1` (len 53, sha8 `e921b1b6`), `fallback_2` (len 53, sha8 `08a15809`) | **hot**, `key_source=hot` для всех трёх |
| env | `EMBEDDING_BASE_URL` задан в unit (`apinet`), `EMBEDDING_MODEL_NAME` задан | **env**, но effective primary — PG (hot побеждает env) |

Итог: **primary NanoGPT + 2 Google fallback, модель `gemini-embedding-001`, dims 3072**, все значения
из PG hot-config; env-слой не переопределяет.

Реестр поколений (`mca_embedding_index_generations`, 4 строки):

| index | gen | status | model | dims | preproc | fp |
|---|---|---|---|---|---|---|
| `graph_facts_vec` | 1 | **active** | `gemini-embedding-001` | 3072 | `casefold-strip-v1` | `96f80838f683` |
| `smart_archive` | 1–3 | superseded | `gemini-embedding-001` | 3072 | `casefold-strip-v1` | `96f80838…`/`2d0efab0`/`7f6d610c` |

ACTIVE-строк с namespace-формой модели (`models/…`, `google/…`): **0**. Резолвер на deployed SHA:
`graph_facts_vec` → `state=compatible`, `class=ADMITTED_COMPATIBLE`, `reason=""`, `action=none`,
`serviceable=true`, `needs_probe=false`; gate чтения/записи: `reads=true`, `writes=true`.

### 5.2 Один реальный embed на каждую ногу

Приложение-путь: `services.llm_probe.probe_openai(... kind="embeddings")` с фактическими
credential'ами из `build_credential_pool()` (тот же вызов, что использует `POST /api/llm/test`:

UI-кнопка «Проверить»). Два независимых прогона (первые цифры — холодный/тёплый разброс).

| Нога | Endpoint | ok | HTTP | dims | latency |
|---|---|---|---|---|---|
| **primary** | `api.nano-gpt.com/api/v1` | **true** | 200 | **3072** | 1 362 ms (холодный 4 820 ms) |
| **fallback_1** | `generativelanguage.googleapis.com/v1beta/openai` | **true** | 200 | **3072** | 663 ms (второй прогон 388 ms) |
| **fallback_2** | тот же Google endpoint (свой ключ/группа) | **true** | 200 | **3072** | 339 ms (второй прогон 475 ms) |

Reason-code: ни одна нога не отказала → `auth_failed=0`, `transport error=0`, `rate limit=0`,
`fallback route not admitted=0` в окне после рестарта.

Runtime-путь (`EmbeddingExecutor.embed`, приоритет P1_WRITE): 1 вектор, **3072**, `credentials_used=['primary']`,
`attempts=1`, `http_calls=1`, `deferred=0`, `last_served={alias: primary, provider: api.nano-gpt.com,
model: gemini-embedding-001}`.

### 5.3 Одна контролируемая запись «запомни»

| Параметр | Значение |
|---|---|
| Метод | `MemoryManager.remember_user_fact(chat_id=<активный чат>, ttl_days=1)` — production-путь, без LLM-извлечения |
| Результат | **`saved`** за 820 ms |
| `graph_facts` | **39285 → 39286 (+1)** |
| `graph_facts_vec` | **39398 → 39399 (+1)** |
| Строка | `id=40077`, `chat_id=-1002661910336`, `origin=user_memory`, `status=confirmed`, `weight=1.0`, `importance=8`, `created_at=1795522188`, `expires_at=1795608588` (TTL 1 сутки) |
| Вектор | `vec_length=3072`, `embedding_i8` заполнен |
| Маркировка | текст начинается `[verify-2.58.241] c7a41 …` (нейтральный текст о конфигурации эмбеддингов, без пользовательских данных) |
| Compat во время записи | `state=compatible`, `class=ADMITTED_COMPATIBLE`; **нет** `EMBEDDING_COMPAT_INCOMPATIBLE`, **нет** `identity_changed`, **нет** `REINDEX_REQUIRED`, **нет** `vector writes blocked`; `graphrag_rebuild`-джоб с `reason_code/payload like '%compat%'` = **0** |

Уборка: запись истекает сама по `expires_at` (`2026-11-25T12:09:48Z`); при необходимости удаляется
только `graph_facts.id=40077` + `graph_facts_vec.fact_id=40077` (+ кэш двух текстов). Полные копии БД
для этого не создавались.

### 5.4 Семантическое чтение

| Параметр | Значение |
|---|---|
| Query-embedding | 3072 dims (тот же runtime-путь) |
| Кандидатов в scope чата | 65 |
| **Цель** `id=40077` | **rank 1**, **cosine 0.819402** |
| Верх выдачи | 40077 (0.8194), далее 4622, 4588, 4603, 33517 |

### 5.5 Audit §7 grep: до / после

Окна разделены моментом рестарта: **old** = `2026-11-23T12:09:53Z..12:03:23Z` (трафик 2.58.240),
**new** = `12:03:23Z..12:10:56Z` (2.58.241). Дополнительно снят 24-часовой baseline перед деплоем.

| Шаблон | old (2.58.240) | new (2.58.241) | 24h baseline (до деплоя) |
|---|---|---|---|
| `identity changed — rebuild required` | 12 | **0** | 13 |
| `compatibility probe pending` | 0 | **0** | 0 |
| `EMBEDDING_COMPAT_*` | 0 | **0** | 0 |
| `embed credential auth_failed` | 0 | **0** | 0 |
| `not serviceable` | 15 | **1** | 16 |
| `COMPAT_` | 0 | **0** | 0 |
| `compat_insufficient` | 0 | **0** | 0 |
| `vector writes blocked` | 0 | **0** | 0 |
| `fallback route not admitted` | 0 | **0** | 0 |
| `REINDEX_REQUIRED` / `identity_changed` | 0 | **0** | 0 |

Единственное новое `not serviceable` — `smart_archive | status=superseded | … build pending — source
empty (nothing to vectorize)`, т.е. архивный индекс без источника; это pre-existing класс (15 строк
в окне 2.58.240), не `graph_facts_vec`, паузы сборки и rebuild не запускает.

## 6. Сохранность настроек/профилей/промптов/ключей

Read-only digest PostgreSQL по 10 таблицам (`bot_admins`, `bot_roles`, `bot_settings`,
`bot_settings_bak_20260903`, `chat_admins`, `chat_profiles`, `cover_style_profiles`,
`prompt_activations`, `prompt_revisions`, `worker_budget`), 1 695 строк; `md5(string_agg(...))` по
таблице + sha256 агрегата. Event/log/history/audit/session/uptime/metric/snapshot-таблицы исключены.

```
PG_DIGEST_BEFORE=a3e519e09ad7f441850b6a71efabf190f16ac7c38716ce46264435383459dbc9
PG_DIGEST_AFTER =a3e519e09ad7f441850b6a71efabf190f16ac7c38716ce46264435383459dbc9
MATCH=YES   PG_ROWS=1695 (== до)
```

Старт PG-инстанса в этой выкладке отдельно не сверялся (не проверялось); digest снят с того же живого
инстанса дважды, DDL/сиды в рамках проверки не выполнялись (`ConfigCache._load_all()` — только SELECT).

## 7. DDL 0 — машинная сверка со pre-deploy backup

```
DDL_BACKUP=uv:48 tables:130 mig:37/48 schema_sha:e3b8d01c3742ee2b
DDL_LIVE  =uv:48 tables:130 mig:37/48 schema_sha:e3b8d01c3742ee2b
DDL_SCHEMA_IDENTICAL=YES   DDL_USER_VERSION_IDENTICAL=YES
```

`schema_sha` — sha256 отсортированных DDL-выражений `sqlite_master`. Миграционные строки в журнале
после рестарта — только `services.config_migrations` INFO «уже новый дефолт» (идемпотентные
config-миграции, без DDL; новых версий `schema_migrations` нет: 37/48 как в backup).

## 8. Pre-existing (не относится к релизу)

1. 2 ERROR после рестарта — `services.anticliche_worker`: `step=fetch reason=sources_unavailable`
   и `step=refresh reason=fetch_error reason=wikipedia count=0`. Тот же класс в 2.58.240 (2 ERROR).
2. `smart_archive … source empty` WARNING — архивный индекс без источника (см. §5.5).
3. `graphrag_rebuild` джобы: `cancelled` ×1 и `validation_failed` ×1 (исторические, `coalesce_key`
   с fp `96f80838…` эпохи 2.58.240); новых джоб после деплоя не создано, `embedding_rebuild_lease`
   — `finished` (643).
4. `main`-ветка/host-манифест: `previous_sha` до деплоя указывал на `6123a1469` (2.58.239) — это
   штатное поле «предыдущий релиз», а не расхождение.

## 9. Диск / retention (P0-PROD-DISK-01)

| Шаг | Результат |
|---|---|
| `manage.py disk audit` | `deploy_backup` 3 (15.6 GiB), `db_backup` 1 (5.0 GiB), `facts_export` 1 (7.4 MiB), `jsonl` 5, `other` 6; total 20.6 GiB; `log_retention_days=7` |
| `manage.py disk cleanup --apply` (deploy-пул keep=2) | `deleted=1 bytes_freed=5 550 247 936 skipped=0 errors=0` — удалён `predeploy-258239-20261124T061843Z.db` |
| Deploy-пул после | `predeploy-258240-20261124T093140Z.db` + `predeploy-258241-20261124T115812Z.db` (keep=2) |
| Daily db-бэкап | `local_database_20261124.db` (5.0 GiB) сохранён |
| Свободно | `54 717 038 592` → (backup) `49 104 261 120` → (cleanup) **`54 663 745 536` B** |
| Свои временные файлы | `TMP_LEFT=0` (`/tmp/d258241*`, `/tmp/d241_idx*` отсутствуют), `.partial` в `backups/` — 0 |

Оставлено для откатa: `predeploy-258241-…db` (sha256 выше) + `predeploy-258240-…db`.

## 10. Что не проверено / ограничения (честно)

1. **Identity** считана in-process тем же `deploy_identity.collect_identity` с фактическим
   `process_started_at` сервиса (`ExecMainStartTimestamp`), а не через `/api/status/self-diagnosis`
   запущенного процесса: endpoint требует валидную TMA-сессию (mint initData не делался).
   Входы идентичны тем, что использует процесс (тот же checkout/манифест/время старта), код —
   `verified_deployed`.
2. **`POST /api/llm/test` по HTTP** не вызывался по той же причине (нужен global-admin TMA);
   вместо него вызван тот же серверный путь `services.llm_probe.probe_openai`, которым этот
   endpoint пользуется, с фактическими credential'ами из пула. Latency холодного primary выше
   (4.8 s) — это первый вызов после простоя ноги, не деградация.
3. Семантическое чтение выполнено через `MemoryManager._vec_candidates` (production-путь KNN),
   не через HTTP `/api/memory/search` (нужна TMA-сессия).
4. Запись сделана вторым процессом (`initialize_existing`, без DDL) в тот же SQLite (WAL);
   конкурентных ошибок блокировки не было (`saved`, +1/+1, 820 ms).
5. `smart_archive` остаётся `superseded`/`source empty` — это состояние данных, не дефект релиза;
   поведение `insufficient` на нём кодом не проверялось (на `graph_facts_vec` — `compatible`).
6. Гейт `requirements_gate.py check --map … --stage deploy` на каноническом planning-checkout
   **падает** (`SIMPL-01..07 = PENDING`, `candidate_commit` mismatch): ledger не обновлён
   Orchestrator'ом на момент выкладки. Деплой выполнен по явному мандату Orchestrator и
   проверенному артефакту ревью (sha256 `3d67ddd7…`), а не по статусу в карте. Обновление
   статусов (`REVIEW → VERIFIED`) и запись REVIEW — за Orchestrator.
7. Визуальный гейт не применялся: `web/*` в дельте 0.

## 11. Rollback

Код-only: `git checkout --detach f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9` (2.58.240) + рестарт.
DDL 0, миграций 0, флагов 0, миграции данных нет; схема остаётся `48`; записанный после деплоя
вектор/факт `id=40077` валиден и для 2.58.240 (формат MSI/`admit1:` не менялся). Rollback-копия —
`predeploy-258241-20261124T115812Z.db` (sha256 §2), предыдущая — `predeploy-258240-…db`. Не выполнялся.

## 12. Команды (воспроизводимость, без секретов)

- Preflight/backup/deploy: `ssh -i <key> root@192.255.209.205 'bash -s'` со скриптом, включающим
  `git fetch --prune origin`, `git checkout --detach <sha>`, `tools/release_manifest.py --effect deploy`,
  `systemctl restart admin_bot`, `journalctl -u admin_bot -S <iso>`.
- Функциональные проверки: `runuser -u adminbot -- env HOME=/home/adminbot PYTHONIOENCODING=utf-8
  ./venv/bin/python -` (код на stdin), cwd `/var/www/admin_bot`: `config.settings`, `services.config_cache`
  (`ConfigCache()._load_all()` — read-only, без DDL/сидов), `services.embedding_control_plane`,
  `services.llm_probe`, `services.summary_memory`, `services.database` (`initialize_existing`).
- PG digest: `asyncpg` в read-only транзакции (`connection.transaction(readonly=True)`).
- SQLite проверки: `file:…?mode=ro` + `sqlite_vec.loadable_path()` для `vec0`.
