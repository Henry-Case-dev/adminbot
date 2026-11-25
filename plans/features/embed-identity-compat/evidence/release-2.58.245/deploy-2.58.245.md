# Deploy 2.58.245 — MODEL-SWAP-01..05 (механизм смены embedding-модели, code-only)

- **Роль:** DevOps (subagent `ses_deeb83fb3ffe9MPlJaFXC793sX`). Хост `192.255.209.205`
  (`root`), checkout `/var/www/admin_bot` (detached), unit `admin_bot` (user `adminbot`,
  `venv/bin/python`, local `127.0.0.1:8000`, public `https://admin-bot.duckdns.org`).
- **Окно:** `2026-11-25T06:05:05Z` (recon) → `2026-11-25T06:14:40Z` (финальный watch).
- **Авторизация:** независимый delta-review
  `plans/features/embed-identity-compat/evidence/release-2.58.245/delta-review-r1.md`,
  sha256 `688738dedad7d631bdf7a51e62960cb8eaf145e827c78185fc0a4c30f1839bb7` (сверен с файлом
  на диске) = **APPROVED_FOR_DEPLOY** на точном SHA `e3467ccb787709650af3f493a88861e60ac51684`,
  base/rollback `5621bda8dd302c19fa7cda29d84c8541c5d2304a` (2.58.244), blocking findings 0
  (DELTA-N1..N6 non-blocking).
- **Итог:** **DEPLOY OK**, гейт пройден. Выложен `e3467ccb7` (tree `d4f345054`), версия
  **2.58.245**. Rollback — code-only `5621bda8d`. DDL 0, миграций 0, новых флагов 0, schema v48,
  `requirements.txt` не менялся.
- **Смена embedding-модели НЕ выполнялась** (отдельное агентское действие после деплоя).
  Строки `MODEL-SWAP-03/04/05` остаются `delivered_awaiting_evidence`.

```json
{
  "release": "2.58.245",
  "slice": "MODEL-SWAP-01..05",
  "rows": ["MODEL-SWAP-01", "MODEL-SWAP-02", "MODEL-SWAP-03", "MODEL-SWAP-04", "MODEL-SWAP-05"],
  "rows_status_after_deploy": {
    "MODEL-SWAP-03": "delivered_awaiting_evidence",
    "MODEL-SWAP-04": "delivered_awaiting_evidence",
    "MODEL-SWAP-05": "delivered_awaiting_evidence"
  },
  "deploy_mode": "code-only",
  "embedding_model_changed": false,
  "model_swap_started": false,
  "authorization": {
    "delta_review": "plans/features/embed-identity-compat/evidence/release-2.58.245/delta-review-r1.md",
    "delta_review_sha256": "688738dedad7d631bdf7a51e62960cb8eaf145e827c78185fc0a4c30f1839bb7",
    "verdict": "APPROVED_FOR_DEPLOY",
    "blocking_findings": 0,
    "nonblocking": ["DELTA-N1", "DELTA-N2", "DELTA-N3", "DELTA-N4", "DELTA-N5", "DELTA-N6"]
  },
  "deployed": {
    "sha": "e3467ccb787709650af3f493a88861e60ac51684",
    "tree": "d4f3450547112bef211b1cf83d5be9f0fa9f136d",
    "checkout_mode": "detached",
    "dirty_tracked": 0,
    "untracked": 0,
    "version": "2.58.245",
    "release_branch": "release/model-swap-2.58.245",
    "origin_release_sha": "e3467ccb787709650af3f493a88861e60ac51684",
    "base_rollback_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "base_tree": "9ba54421700e6f688c953152d7d59bb4837fdc56",
    "base_version": "2.58.244",
    "merge_base_is_ancestor": true,
    "delta_base_to_target": {"files": 40, "insertions": 2952, "deletions": 75},
    "requirements_or_migrations_diff_files": 0,
    "manifest": {
      "deployed_at": "2026-11-25T06:13:22.877729Z",
      "deployed_sha": "e3467ccb787709650af3f493a88861e60ac51684",
      "previous_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
      "previous_version": "2.58.244",
      "dirty_tracked": false,
      "effect": "deploy",
      "deployer": "devops-2.58.245",
      "schema": 1,
      "version": "2.58.245",
      "path": "/var/www/admin_bot/.deploy/release.json",
      "mode": "644 adminbot:adminbot"
    },
    "restart_at": "2026-11-25T06:13:28Z",
    "main_pid": 4135314
  },
  "preflight": {
    "head": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "branch": "HEAD (detached)",
    "dirty_tracked": 0,
    "app_version": "2.58.244",
    "manifest_previous": {"deployed_sha": "5621bda8d", "version": "2.58.244",
                          "previous_sha": "10f7c0f5e", "previous_version": "2.58.243"},
    "service": {"active": "active", "nrestarts": 0, "main_pid": 3966603,
                "result": "success", "exec_start": "2026-11-24T19:54:22Z", "procs": 1},
    "health": {"local": "2.58.244|200", "public": "2.58.244|200"},
    "served_pins": "18 x ?v=2.58.244",
    "root_redirect": "307 -> https://admin-bot.duckdns.org/web/",
    "model_swap_routes_unauth": "6/6 = 404 (до релиза маршрутов нет)",
    "db_bytes": 6139633664,
    "wal_bytes": 13900912,
    "disk_avail_bytes": 52310122496
  },
  "backup": {
    "path": "backups/predeploy-258245-20261125T060829Z.db",
    "bytes": 6139715584,
    "sha256": "284d07a98c1c16a7107e18f9806c852359ce318ae552abe944c65f0ee97abc06",
    "quick_check": "ok",
    "user_version": 48,
    "tables": 129,
    "schema_migrations": 37,
    "ddl_sha16": "b7e42f687420de8c",
    "ddl_equals_live_predeploy": true,
    "mode": "Connection.backup(pages=4096) из mode=ro источника (живой бот не блокировался)",
    "elapsed_s": 167.1,
    "owner_mode": "adminbot:adminbot 600"
  },
  "post": {
    "health": {"local_get": "{\"status\":\"ok\",\"version\":\"2.58.245\"}|200",
               "public_get": "{\"status\":\"ok\",\"version\":\"2.58.245\"}|200",
               "public_head": 200},
    "service": {"active": "active", "sub_state": "running", "result": "success",
                "exec_main_status": 0, "nrestarts": 0, "main_pid": 4135314,
                "exec_start": "2026-11-25T06:13:28Z", "procs": 1,
                "cgroup_pids": [4135314]},
    "api": {"api_health": "{\"status\":\"ok\"}|200",
            "api_status": "{\"detail\":\"missing init data\"}|401 (auth-gated)"},
    "identity": {
      "code": "verified_deployed", "reason": "",
      "deployed_sha": "e3467ccb787709650af3f493a88861e60ac51684",
      "checkout_sha": "e3467ccb787709650af3f493a88861e60ac51684",
      "dirty": false, "conflict": [],
      "version_provenance": {"runtime": "2.58.245", "manifest": "2.58.245", "consistent": true},
      "local_source_verification": "verified_deployed",
      "artifact": {"kind": "git_checkout", "release_branch": null},
      "upstream_head": {"sha": null, "reason": "no_remote_ref"},
      "deployed_at": "2026-11-25T06:13:22.877729Z",
      "process_started_at": "2026-11-25T06:13:28Z",
      "observed_at": "2026-11-25T06:13:49.129978Z",
      "effect": "deploy",
      "previous_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
      "previous_version": "2.58.244"
    },
    "served": {
      "index_bytes": 1530226,
      "index_sha16": "e5367d9a76a39acd",
      "pins_2_58_245": 18,
      "pins_2_58_244": 0,
      "app_version_placeholders_left": 0,
      "app_js_http": 200,
      "app_js_bytes": 2704712,
      "app_js_sha16": "7afabd71316ee6b0",
      "app_js_disk_sha16": "7afabd71316ee6b0",
      "app_js_disk_bytes": 2704712,
      "served_equals_disk": true
    },
    "sqlite": {"user_version": 48, "user_tables": 129, "schema_migrations": 37,
               "ddl_objects": 325, "ddl_sha16": "b7e42f687420de8c",
               "ddl_identical_to_predeploy_and_backup": true, "new_tables": 0,
               "ddl": 0, "migrations": 0},
    "journal": {"since": "2026-11-25T06:13:28Z", "lines_at_gate": 209, "lines_at_watch": 270,
                "error": 0, "critical": 0, "traceback": 0, "exception": 0,
                "embed_lines": 31, "model_swap_lines": 0, "startup_marker_lines": 0},
    "secrets": {"journal": {"google_key_pattern": 0, "sk_pattern": 0, "slack_pattern": 0,
                            "telegram_bot_token_pattern": 0, "postgres_uri": 0},
                "served_bundle": {"google_key_pattern": 0, "sk_pattern": 0,
                                  "telegram_bot_token_pattern": 0, "postgres_uri": 0,
                                  "env_key_leak": 0}}
  },
  "embedding_config": {
    "verdict": "UNCHANGED (config, keys, generation, live dims)",
    "effective_before": {
      "models.embedding_model_name": "gemini-embedding-001 (updated 2026-08-29T17:04:33Z)",
      "models.embedding_dim": 3072,
      "models.embedding_base_url": "https://api.nano-gpt.com/api/v1 (updated 2026-11-23T12:03:26Z)",
      "fallbacks": "fallback/fallback1/fallback2 = gemini-embedding-001 @ generativelanguage.googleapis.com"
    },
    "effective_after": "byte-identical to before (same 11 models.embedding_* values and updated_at)",
    "embedding_key_rows": {"keys.embedding_api_key": {"len": 46, "updated_at": "2026-11-23T12:03:26Z"},
                           "keys.embedding_fallback_api_key": {"len": 55, "updated_at": "2026-09-12T09:42:20Z"},
                           "keys.embedding_fallback_api_key_2": {"len": 55, "updated_at": "2026-09-12T09:42:20Z"},
                           "keys.embedding_quota_group_labels": {"len": 71, "updated_at": "2026-10-22T17:15:00Z"},
                           "identical_before_after": true},
    "pending": null,
    "pending_source": "нет строк mca_embedding_index_generations с config_revision LIKE 'model_swap:%' -> model_swap_state() = None (маршрут state auth-gated: 401)",
    "model_swap_rows_before_after": [0, 0],
    "model_swap_like_jobs_before_after": [0, 0],
    "active_generation": {"generation_id": 2, "index": "graph_facts_vec", "generation": 1,
                          "status": "active", "model": "gemini-embedding-001", "dims": 3072,
                          "config_revision": "adopt1:e540d4ad890e121d:a93485483697c3c3:12:1.000000:1.000000:1.0000:1792734815",
                          "activated_at": 1792734815, "unchanged": true},
    "superseded_generations": "smart_archive g1/g2/g3 (superseded) - без изменений",
    "live_index_dims_before_after": {"graph_facts_vec": 3072, "smart_archive": 3072},
    "rebuild_triggered_by_deploy": false,
    "jobs_running_after": 0,
    "row_counts_before_after": {"graph_facts": [40701, 40701], "graph_facts_vec": [40814, 40814],
                                "smart_archive_facts": [0, 0], "embedding_cache": [18401, 18398],
                                "task_jobs": [72684, 72688]},
    "settings_preserved": {
      "source": "PostgreSQL, 10 таблиц настроек/профилей/промптов",
      "digest_before": "5f7ac7d9e911e721d7ad167c9700d2f4048b378190ff506a021636f071423754",
      "digest_after": "5f7ac7d9e911e721d7ad167c9700d2f4048b378190ff506a021636f071423754",
      "equal": true,
      "per_table_rows_md5_equal": true,
      "bot_settings_rows": 549,
      "max_updated_at_before_after": "2026-11-23 18:56:42.029806+00:00"
    }
  },
  "smoke": {
    "path": "production executor services.embedding_control_plane.execute_embed -> EmbeddingExecutor -> LLMClient.embed_once (реальный провайдер), hot-config собран из PG read-only",
    "effective": {"model": "gemini-embedding-001", "dim_setting": 3072, "endpoint_host": "api.nano-gpt.com"},
    "source_fact": {"id": 41492, "chars": 119, "chat_id": -1004482340693, "origin": "bot_self_reply"},
    "embed": {"ok": true, "dims": 3072, "elapsed_s": 1.12},
    "knn_top5": [
      {"rank": 1, "fact_id": 41492, "distance": 0.007592, "cosine": 0.992408, "is_source": true},
      {"rank": 2, "fact_id": 23777, "distance": 0.155481, "cosine": 0.844519, "is_source": false},
      {"rank": 3, "fact_id": 23933, "distance": 0.186203, "cosine": 0.813797, "is_source": false},
      {"rank": 4, "fact_id": 19758, "distance": 0.189115, "cosine": 0.810885, "is_source": false},
      {"rank": 5, "fact_id": 19289, "distance": 0.192259, "cosine": 0.807741, "is_source": false}
    ],
    "knn_top1_is_source": true,
    "query": "SELECT fact_id, chat_id, origin, distance FROM graph_facts_vec WHERE embedding MATCH ? AND k = 5 (mode=ro + sqlite_vec)"
  },
  "routes_unauth": {
    "before": {"GET /api/memory/embedding-change": 404, "GET /api/memory/embedding-change/preview": 404,
               "POST /api/memory/embedding-change/probe": 404, "POST /api/memory/embedding-change/start": 404,
               "POST /api/memory/embedding-change/cancel": 404, "POST /api/memory/embedding-change/resume": 404},
    "after": {"GET /api/memory/embedding-change": 401, "GET /api/memory/embedding-change/preview": 401,
              "POST /api/memory/embedding-change/probe": 401, "POST /api/memory/embedding-change/start": 401,
              "POST /api/memory/embedding-change/cancel": 401, "POST /api/memory/embedding-change/resume": 401},
    "note": "401 = missing init data (маршруты смонтированы, не 404); 403 non-admin проверен Reviewer в изолированной среде (реальный _require_global_admin), initData на проде не подделывался"
  },
  "disk": {
    "df_total": 105557643264,
    "avail_before": 52310122496,
    "avail_after": 52120825856,
    "used_pct": 48,
    "db_bytes_after": 6139752448,
    "wal_bytes_after": 844632,
    "audit_before_cleanup": {"total_bytes": 23794982759, "deploy_backup": {"count": 3, "bytes": 18082000896}},
    "cleanup_dry_run": "candidates=1 bytes=5943320576 (predeploy-258243)",
    "cleanup_applied": {"deleted": 1, "bytes_freed": 5943320576, "skipped": 0, "errors": 0},
    "deploy_pool_keep": 2,
    "deploy_pool_remaining": ["backups/predeploy-258244-20261124T195140Z.db (5998964736)",
                              "backups/predeploy-258245-20261125T060829Z.db (6139715584)"],
    "daily_retained": "backups/local_database_20261125.db (5704790016)",
    "audit_after": {"total_bytes": 17851662183},
    "own_temp_artifacts": 0,
    "own_processes": 0,
    "untracked_files": 0
  },
  "rollback": {
    "executed": false,
    "needed": false,
    "command": "cd /var/www/admin_bot && git checkout --detach 5621bda8dd302c19fa7cda29d84c8541c5d2304a && python tools/release_manifest.py --effect rollback && systemctl restart admin_bot",
    "code_only_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "base_version": "2.58.244",
    "sha_present_on_host": true,
    "manifest_rollback_dry_run_rc": 0,
    "ddl": 0, "migrations": 0, "flags": 0, "requirements": 0,
    "restore_backup_if_needed": "backups/predeploy-258245-20261125T060829Z.db sha256 284d07a98c1c16a7107e18f9806c852359ce318ae552abe944c65f0ee97abc06"
  },
  "deviations": [
    "GET /api/status auth-gated (401 missing init data): версия 2.58.245 доказана телом /healthz (GET+HEAD), runtime APP_VERSION, in-process identity (version_provenance consistent) и манифестом; initData не подделывался (как и в 2.58.244).",
    "pending == null выведен из отсутствия строк model_swap: (model_swap_state() -> None при пустом наборе), т.к. маршрут state требует initData; 0 строк до и после.",
    "Корень / отдаёт 307 -> /web/, поэтому пины проверялись на https://admin-bot.duckdns.org/ с follow-redirect (18 x ?v=2.58.245, 0 x 2.58.244, 0 незаменённых __APP_VERSION__).",
    "journal startup-маркеры ('Application startup complete'/'Uvicorn running on') отсутствуют (0 строк) — сервис так не логирует; готовность доказана health 200 + 209-270 строками журнала без ошибок.",
    "embedding_cache 18401 -> 18398 (-3): штатное вытеснение кэша, не изменение конфига/схемы.",
    "task_jobs 72684 -> 72688 (+4: vision.media/initiative.observe) — обычная runtime-активность; swap-подобных задач 0.",
    "graph_facts_vec 40814 vs graph_facts 40701 — предсуществующий разрыв (не менялся деплоем).",
    "Бэкап занял 167.1 s (БД выросла до 6.14 GB с 6.00 GB) — в пределах окна, бот не блокировался (mode=ro + backup API).",
    "release_manifest.py записал .deploy/release.json как root; права нормализованы до 644 adminbot:adminbot (сервис читает).",
    "DELTA-N3 закрыт: манифест сгенерирован на точном e3467ccb7 (не на bump-tip)."
  ],
  "not_verified": [
    "403 non-admin на 6 маршрутах в проде: требует реального initData не-admin пользователя; проверено Reviewer в изолированной temp-БД (403 permission denied, реальный _require_global_admin).",
    "Реальный старт смены модели (MODEL-SWAP-03/04/05) намеренно не выполнялся — отдельное агентское действие с rebuild-доказательством; pending остаётся null.",
    "Mini App визуальная проверка 1440/390: рендер-байты (index 1.53 MB, ?v=2.58.245) и app.js идентичны диску; визуальный проход относится к UI-ревью, не к деплою."
  ],
  "verdict": "DEPLOY_OK"
}
```

## 1. Pre-flight (read-only, `06:05:05Z` и `06:08:28Z`)

| Проверка | Значение |
|---|---|
| HEAD / branch | `5621bda8d` / detached |
| tracked dirty / untracked | 0 / 0 |
| unit | `active/running`, `Result=success`, `NRestarts=0`, MainPID `3966603`, старт `2026-11-24T19:54:22Z`, **1** процесс (cgroup) |
| `/healthz` local + public | `2.58.244|200` / `2.58.244|200` |
| `.deploy/release.json` | `5621bda8d`/2.58.244, `previous=10f7c0f5e`/2.58.243 |
| served пины | 18 × `?v=2.58.244` |
| 6 маршрутов `embedding-change` | **404** (в 2.58.244 их нет — база для проверки «401, не 404») |
| SQLite | `user_version=48`, 129 таблиц, 37 миграций, 325 объектов, `ddl_sha16=b7e42f687420de8c` |
| generations | `graph_facts_vec` g1 **active** `gemini-embedding-001`/3072 (`adopt1:…`), `smart_archive` g1/g2/g3 superseded; `model_swap:` строк **0** |
| live vec dims | `graph_facts_vec` 3072, `smart_archive` 3072 |
| строки | `graph_facts` 40701, `graph_facts_vec` 40814, `smart_archive_facts` 0, `embedding_cache` 18401 |
| PG embedding | `gemini-embedding-001` / dim 3072 / `api.nano-gpt.com/api/v1`; fallback1/2 тоже `gemini-embedding-001` |
| PG digest (10 таблиц) | `5f7ac7d9…423754`; `bot_settings` 549 строк; `max(updated_at)` `2026-11-23T18:56:42Z` |
| БД / диск | 6 139 633 664 B (WAL 13.9 MB); свободно 52 310 122 496 B (48 %) |
| deploy-пул | `predeploy-258243` (5.94 GB), `predeploy-258244` (6.00 GB), daily `local_database_20261125` |

## 2. Выкладка (`06:08:29Z`–`06:13:36Z`)

| Шаг | Результат |
|---|---|
| `git fetch --prune origin` | rc 0; `origin/release/model-swap-2.58.245` = `e3467ccb7`; target tree `d4f345054`; delta `5621bda8d..e3467ccb7` = **40 файлов, +2952/−75**; `requirements.txt`/`migrations/` = **0** файлов; `merge-base --is-ancestor` = yes |
| Backup | `backups/predeploy-258245-20261125T060829Z.db`, **6 139 715 584 B**, sha256 `284d07a9…7abc06`, `quick_check=ok`, uv 48, 129 таблиц, 37 миграций, `ddl_sha16=b7e42f68…` = pre-deploy ⇒ **DDL 0**; 167.1 s; `adminbot:adminbot 600` |
| `git checkout --detach e3467ccb7` | rc 0; tree `d4f345054` = ожидаемое; dirty 0; `APP_VERSION = "2.58.245"` |
| `tools/release_manifest.py --effect deploy --deployer devops-2.58.245` | rc 0; `deployed_at=06:13:22.877729Z`, `deployed_sha=e3467ccb7`, `version=2.58.245`, `previous=5621bda8d/2.58.244`, `dirty_tracked=false`, `effect=deploy`; права 644 adminbot:adminbot |
| `systemctl restart admin_bot` | rc 0; health `2.58.245` на 3-й проверке (~6 s) |

## 3. Post-deploy гейт (`06:13:48Z`–`06:14:11Z`, отдельный независимый прогон)

| Проверка | Результат |
|---|---|
| Identity (`collect_identity`, in-process) | `code=verified_deployed`, `reason=""`, `deployed_sha == checkout_sha == e3467ccb7`, `dirty=false`, `conflict=[]`, `version_provenance runtime=manifest=2.58.245, consistent=true`, `effect=deploy`, `previous=5621bda8d/2.58.244`; `deployed_at 06:13:22.877Z` < `process_started_at 06:13:28Z` (`/proc/4135314/stat` + btime) |
| Service | `active/running`, `Result=success`, `ExecMainStatus=0`, **`NRestarts=0`**, MainPID `4135314`, старт `06:13:28Z`, **1** процесс |
| HTTP | `/healthz` local `…2.58.245|200`, public `…2.58.245|200`, HEAD 200; `/api/health` `ok|200`; `/api/status` `401` (auth) |
| Served пины | index 1 530 226 B (`e5367d9a…`): **18 × `?v=2.58.245`**, `2.58.244` — **0**, `__APP_VERSION__` — **0**; `/web/app.js` 200, 2 704 712 B `7afabd71…` = диск |
| 6 маршрутов `embedding-change` | **401** × 6 (`missing init data`), не 404 ⇒ смонтированы |
| Schema/DDL | uv 48, 129 таблиц, 37 миграций, 325 объектов, `ddl_sha16=b7e42f687420de8c` — идентичен pre-deploy и бэкапу ⇒ **DDL 0**, новых таблиц 0 |
| Embedding config | 11 ключей `models.embedding_*` байт-в-байт как до деплоя (значения и `updated_at`); `keys.embedding_*` — те же длины/времена; PG digest `5f7ac7d9…` **идентичен**, 549 строк `bot_settings`, `max(updated_at)` не сдвинулся |
| pending / swap | swap-строк **0** до и после, swap-подобных job **0**, `jobs_running=0` ⇒ `pending=null`, автостарт смены модели не произошёл |
| Live index | `graph_facts_vec` active g1 3072 `adopt1:…` без изменений; vec-dims 3072/3072; rebuild деплоем не запускался |
| Embed smoke (production executor) | ok, **dims 3072**, 1.12 s, endpoint `api.nano-gpt.com` |
| KNN self-match | источник `fact 41492` — **rank 1**, cosine **0.992408** (distance 0.007592); далее 0.844519 / 0.813797 / 0.810885 / 0.807741 |
| Journal после restart | 209 строк на гейте, 270 на финальном watch; **0 ERROR / 0 CRITICAL / 0 Traceback / 0 Exception**; 31 embed-строка (INFO), 0 model_swap-строк |
| Секреты | journal: Google-key 0, `sk-` 0, Slack 0, bot-token 0, postgres-URI 0; bundle: те же 0 + 0 утечек env-ключей |
| Диск | `disk audit` 22.2 GiB → `cleanup --apply` удалил **1** файл (`predeploy-258243`, 5 943 320 576 B), errors 0, keep=2; после: 16.6 GiB, свободно **52 120 825 856 B** (48 %), БД 6 139 752 448 B |
| Rollback readiness | `5621bda8d` присутствует; `release_manifest --effect rollback --dry-run` rc 0 |
| Гигиена | `/tmp/ops-258245-*` = 0, своих процессов = 0, untracked = 0, HEAD `e3467ccb7`, dirty 0 |

## 4. SSH-дисциплина (fail2ban)

4 успешных root-логина проектным ключом `adminbot_vps`, неудачных аутентификаций **0**,
ретраев/поллеров нет, интервалы ≥ 20 s (recon `06:05`, деплой `06:08–06:13`, гейт `06:13`,
финальный watch `06:14`). Проверки статуса — через HTTPS (443, `/healthz`), не через SSH.

## 5. Откат

```bash
cd /var/www/admin_bot
git checkout --detach 5621bda8dd302c19fa7cda29d84c8541c5d2304a   # 2.58.244
python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

DDL 0, миграций 0, флагов 0, `requirements.txt` не менялся ⇒ откат **code-only**; схему v48 и
данные не откатывать. Полный бэкап на случай восстановления данных:
`backups/predeploy-258245-20261125T060829Z.db`
sha256 `284d07a98c1c16a7107e18f9806c852359ce318ae552abe944c65f0ee97abc06`.

## 6. Статусы строк

`MODEL-SWAP-01`, `MODEL-SWAP-02` — механизм в проде (маршруты/UI/гейты живы). `MODEL-SWAP-03/04/05`
остаются **`delivered_awaiting_evidence`**: реальная смена модели + rebuild-live-доказательство —
отдельное агентское действие после этого деплоя, в рамках данного деплоя модель не менялась.
Оркестратор привязывает строки по этому evidence.
