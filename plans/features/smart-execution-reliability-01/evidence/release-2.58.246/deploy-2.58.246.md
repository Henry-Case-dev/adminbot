# Deploy 2.58.246 — E-LAG scheduler (§due-gate) + UR-28.4 (summary schedule в `GET /api/config`), code-only

- **Роль:** DevOps (subagent). Хост `192.255.209.205` (`root`), checkout `/var/www/admin_bot`
  (detached), unit `admin_bot`, публичный `https://admin-bot.duckdns.org`.
- **Время:** `2026-11-25T07:05:23Z` (recon) → `2026-11-25T07:10:30Z`…`07:34:45Z` (основной прогон,
  1455 s) → `2026-11-25T07:38:50Z` (одна короткая bounded-проверка после прогона).
- **Авторизация:** независимое delta-ревью r2
  `plans/features/smart-execution-reliability-01/evidence/release-2.58.246/delta-review-r2.md`,
  sha256 `b2d39225afe7e0fc08c641bbd5d3fdd1bd9043e25357668d08d792d7338e23eb` (сверено на месте) =
  **APPROVED_FOR_DEPLOY** на точном SHA `78abc866cc11ffba2ffaea2558080149859ce6ad`,
  blocking findings 0.
- **Итог:** **DEPLOY OK**, отката не было. Прод: `78abc866c` (tree `617b1a4e1`), версия **2.58.246**.
  Rollback — code-only `e3467ccb7` (2.58.245). DDL 0, миграций 0, новых флагов 0, schema v48,
  `requirements.txt` не менялся.
- **Срезы:** E-LAG scheduler (`EXP-E-LAG-01`, `EXP-E-TRUNC-01` — см. `assembly.md`) и
  UR-28.4 / UR-C-SCHED (summary module: честное DM-состояние, следующий запуск группы
  в чат-локальном времени).
- Ветка `release/2.58.246` **не** мержена (`git merge-base --is-ancestor 78abc866c master` = rc 1),
  release-worktree остался чистым на `78abc866c`.

```json
{
  "release": "2.58.246",
  "slices": [
    {"id": "E-LAG", "rows": ["EXP-E-LAG-01", "EXP-E-TRUNC-01"], "files": ["services/mca_experience_jobs.py", "services/memory_maintenance.py"]},
    {"id": "UR-28.4 / UR-C-SCHED", "rows": ["UR-28.4"], "files": ["web/api/routes.py", "web/app.js", "web/index.html"]}
  ],
  "deploy_mode": "code-only",
  "authorization": {
    "delta_review": "plans/features/smart-execution-reliability-01/evidence/release-2.58.246/delta-review-r2.md",
    "delta_review_sha256": "b2d39225afe7e0fc08c641bbd5d3fdd1bd9043e25357668d08d792d7338e23eb",
    "verdict": "APPROVED_FOR_DEPLOY",
    "reviewer_session": "ses_dee8ac561ffea2wQZXq0GPoHWs",
    "blocking_findings": 0
  },
  "deployed": {
    "sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "tree": "617b1a4e12ac65784ba7fb6f569f7ed5c892517d",
    "version": "2.58.246",
    "release_branch": "release/2.58.246",
    "origin_release_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "checkout_mode": "detached",
    "dirty_tracked": 0,
    "untracked": 0,
    "base_rollback_sha": "e3467ccb787709650af3f493a88861e60ac51684",
    "base_tree": "d4f3450547112bef211b1cf83d5be9f0fa9f136d",
    "base_version": "2.58.245",
    "base_is_ancestor": true,
    "delta": {"files": 47, "insertions": 2069, "deletions": 62,
              "product_files": ["config/settings.py", "services/mca_experience_jobs.py",
                                "services/memory_maintenance.py", "web/api/routes.py",
                                "web/app.js", "web/index.html",
                                "tools/ui_mod_acl_m4b2_status_e2e.py",
                                "tools/ui_mod_acl_m4b3_status_e2e.py"],
              "requirements_or_migrations": 0,
              "config_files": ["config/settings.py"],
              "settings_numstat": "1/1 (только строка APP_VERSION)"},
    "artifact_hashes": {
      "web/api/routes.py": {"sha256": "8f582128a2c7c9c8e23fd20b2e0f045236856a8297bc0480aae22607a4ac09a1",
                            "bytes": 400944, "matches_ROUTES_SHA256_F11": true},
      "web/app.js": {"sha16": "71f45504aa71a085", "bytes": 2708849},
      "web/index.html": {"sha16": "638460a9fdd129f4", "bytes": 1533422},
      "requirements.txt": {"sha256": "5fe5d8158b42423b6281c597b467008adea402bd437f6957f18e4fba13f5deef",
                           "same_as_base": true}
    },
    "manifest": {
      "path": "/var/www/admin_bot/.deploy/release.json",
      "deployed_at": "2026-11-25T07:17:27.344963Z",
      "deployed_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
      "version": "2.58.246",
      "previous_sha": "e3467ccb787709650af3f493a88861e60ac51684",
      "previous_version": "2.58.245",
      "dirty_tracked": false,
      "effect": "deploy",
      "deployer": "devops-2.58.246",
      "schema": 1,
      "mode": "644 adminbot:adminbot"
    },
    "restart_at": "2026-11-25T07:17:29Z",
    "main_pid": 4158810
  },
  "health": {
    "local": "{\"status\":\"ok\",\"version\":\"2.58.246\"}|200",
    "public": "{\"status\":\"ok\",\"version\":\"2.58.246\"}|200",
    "public_head": 200,
    "api_health": "{\"status\":\"ok\"}|200",
    "health_up_after_restart_s": 7
  },
  "service": {
    "active": "active", "sub_state": "running", "result": "success",
    "exec_main_status": 0, "nrestarts": 0, "main_pid": 4158810,
    "exec_main_start": "2026-11-25T07:17:29Z", "procs": 1
  },
  "identity": {
    "code": "verified_deployed", "reason": "",
    "deployed_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "checkout_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "dirty": false, "conflict": [],
    "version_provenance": {"runtime": "2.58.246", "manifest": "2.58.246", "consistent": true},
    "local_source_verification": "verified_deployed",
    "effect": "deploy",
    "previous_sha": "e3467ccb787709650af3f493a88861e60ac51684",
    "previous_version": "2.58.245",
    "deployed_at": "2026-11-25T07:17:27.344963Z",
    "process_started_at": "2026-11-25T07:17:28Z",
    "deployed_before_start": true
  },
  "schema": {
    "user_version": 48, "user_tables": 129, "schema_migrations": 37,
    "ddl_objects": 250, "ddl_sha16": "af1976e41523e27b", "tables_sha16": "50e442d498ba05d1",
    "equal_pre_backup_post": true, "ddl": 0, "migrations": 0, "new_flags": 0,
    "ddl_method": "sha256 по отсортированным строкам type|name|tbl_name|sql, [:16]"
  },
  "served_bundle": {
    "index_http": 200, "app_js_http": 200,
    "index_served_equals_disk_after_version_substitution": true,
    "index_served_bytes": 1533296, "index_disk_bytes": 1533422,
    "pins_2_58_246": 18, "pins_2_58_245": 0, "other_version_mentions": 0,
    "placeholders_app_version": 0,
    "app_js_served_equals_disk": true,
    "app_js_sha16": "71f45504aa71a085", "app_js_bytes": 2708849,
    "api_config_time_http": "401 {\"detail\":\"missing init data\"} (auth-gated, роут есть)"
  },
  "tick_observation": {
    "window": "2026-11-25T07:17:29Z (restart) .. 2026-11-25T07:34:44Z",
    "journal_reads": ["07:18:11Z lines=208 ticks=0", "07:19:41Z lines=302 ticks=0",
                      "07:33:44Z lines=1200 ticks=1", "07:34:44Z lines=1296 ticks=1"],
    "tick_lines_total": 1,
    "tick_line": "2026-11-25 07:32:33,702 - services.mca_experience_jobs - INFO - [mca16] experience review tick | status=due | reason=retry_due | rows=2030824 lag_rows=2030824 lag_ready_rows=2030824 retry_due=1",
    "tick_offset_from_restart_s": 903,
    "busy_loop": false,
    "decision_inputs_before": {
      "last_completed_job": "38d5568189ce4bdaa7098cd3b9b50792",
      "job_counts_by_status": {"completed": 941, "failed": 2, "interrupted": 1},
      "cursor_message_rowid": 95160, "semantic_watermark": 2432499,
      "backlog_rows": 0, "lag_rows": 2030824, "lag_ready_rows": 2030824,
      "retry_due_chats": 1, "lag_source": "cursor_distance"
    },
    "drain_after": {
      "new_job": "e09e36c8802f42b3971d4b1b16388bbc", "status": "running",
      "cursor_message_rowid": 95260, "semantic_watermark": 2435727,
      "backlog_rows": 2605, "lag_ready_rows": 0, "retry_due_chats": 0,
      "later_snapshot_07_38_50Z": {"status": "running", "cursor_message_rowid": 95260,
                                   "semantic_watermark": 2435727, "backlog_rows": 1165,
                                   "lag_ready_rows": 0},
      "bounded_batch_evidence": "WARNING [mca16] semantic batch truncated | rows=106 | budget=4608 | attempt=1"
    },
    "honest_note": "пасс реальный (не сфабрикован): 1 тик ровно на +903 s после старта, интервал 900 s; далее тиков нет"
  },
  "summary_module": {
    "method": "in-process вызов точного прод-билдера _build_time_state(chat_id, ConfigCache) из web/api/routes.py на выложенном коде; HTTP GET /api/config/time = 401 (нет initData)",
    "dm": {"chat_id": 5885953495, "iana": "Asia/Yekaterinburg", "timezone_source": "global_legacy",
           "next_run_utc": null, "next_run_local": null, "enabled": null,
           "enabled_source": "dm_no_periodic", "utc_fallback": false},
    "group": {"chat_id": -1002661910336, "iana": "Asia/Yekaterinburg", "timezone_source": "global_legacy",
              "slots": ["00:00", "06:00", "12:00", "18:00"],
              "next_run_utc": "2026-11-25T13:00:00+00:00", "next_run_local": "25.11.2026 18:00",
              "enabled": true, "enabled_source": "global",
              "local_matches_iana": true},
    "dm_has_invented_next_run": false
  },
  "journal": {
    "lines_deploy_window": 1296, "error": 2, "critical": 0, "traceback": 1, "exception": 0, "warning": 10,
    "errors_are_release_related": false,
    "error_lines": [
      "anticliche_worker | step=fetch status=error reason=sources_unavailable problems=0 version=11",
      "anticliche_worker | step=refresh status=fetch_error reason=wikipedia count=0 version=11"
    ],
    "traceback_origin": "services/initiative_observer.py:2975 _evaluate_window -> asyncio.wait_for -> services/llm_client.generate (таймаут LLM, залогирован WARNING '[b01] opportunity eval failed')",
    "touched_by_release": "ни один из файлов этих компонентов не входит в diff e3467ccb7..78abc866c"
  },
  "secrets": {
    "journal": {"sk": 0, "google_key": 0, "telegram_bot_token": 0, "postgres_uri": 0, "slack": 0},
    "served_app_js": {"sk": 0, "google_key": 0, "telegram_bot_token": 0, "postgres_uri": 0},
    "served_index_bot_token": 0
  },
  "backup": {
    "path": "backups/predeploy-258246-20261125T071031Z.db",
    "bytes": 6143778816,
    "sha256": "4fc4cc4e535c4a82d1d2c0a4b656470a7b1e793a5e0f5bf6bcebbd1695574418",
    "quick_check": "ok", "user_version": 48, "tables": 129, "schema_migrations": 37,
    "ddl_sha16": "af1976e41523e27b", "ddl_equals_live_predeploy": true,
    "mode": "600 adminbot:adminbot",
    "elapsed_s": 231.2,
    "method": "sqlite3 Connection.backup(pages=4096) из mode=ro",
    "sidecars": "32 KB -shm / 0 B -wal рядом с копией (часть артефакта бэкапа, штатный lifecycle)"
  },
  "disk": {
    "total_bytes": 105557643264,
    "avail_before": 52089221120, "avail_after": 51910107136,
    "used_pct_after": 49,
    "db_bytes_after": 6155419648, "wal_bytes_after": 4181832,
    "audit_before": {"total_bytes": 23995473767, "deploy_backup": {"count": 3, "bytes": 18282459136},
                     "db_backup": {"count": 1, "bytes": 5704790016}},
    "cleanup_dry_run": "candidates=1 bytes=5998964736 (predeploy-258244-20261124T195140Z.db, deploy_keep_newest_2)",
    "cleanup_applied": {"deleted": 1, "bytes_freed": 5998964736, "skipped": 0, "errors": 0},
    "deploy_pool_keep": 2,
    "deploy_pool_remaining": ["backups/predeploy-258245-20261125T060829Z.db (6139715584)",
                              "backups/predeploy-258246-20261125T071031Z.db (6143778816)"],
    "daily_retained": "backups/local_database_20261125.db (5704790016)",
    "audit_after": {"total_bytes": 17996509031},
    "own_temp_artifacts_after": 0,
    "own_processes_after": 0
  },
  "rollback": {
    "executed": false, "needed": false,
    "command": "cd /var/www/admin_bot && git checkout --detach e3467ccb787709650af3f493a88861e60ac51684 && python tools/release_manifest.py --effect rollback && systemctl restart admin_bot",
    "code_only_sha": "e3467ccb787709650af3f493a88861e60ac51684",
    "base_version": "2.58.245",
    "sha_present_on_host": true,
    "ddl": 0, "migrations": 0, "flags": 0, "requirements": 0,
    "manifest_rollback_dry_run": "rc 0 — проверено Reviewer (deploy не дублировал, см. deviations)",
    "restore_backup_if_needed": "backups/predeploy-258246-20261125T071031Z.db sha256 4fc4cc4e535c4a82d1d2c0a4b656470a7b1e793a5e0f5bf6bcebbd1695574418"
  },
  "deviations": [
    "SSH-логинов 3 (recon 07:05, основной прогон 07:10–07:34, одна bounded-проверка 07:38): третья — проверка traceback/ERROR в journal, остатков /tmp и прогресса review-джобы, без ретраев и параллельных коннектов.",
    "GET /api/config/time = 401 (нет initData), поэтому summary проверен in-process вызовом того же прод-билдера на реальной PG-конфигурации и реальных chat_id, а не HTTP-запросом.",
    "DDL-дайджест пересчитан единым скриптом на pre/backup/post (250 объектов); абсолютное число объектов отличается от метода прошлых релизов (325 с внутренними индексами) — значимо только равенство до/после = DDL 0.",
    "2 ERROR и 1 traceback в journal относятся к anticliche (внешние источники недоступны) и initiative_observer (таймаут LLM) — компоненты вне diff релиза; зафиксированы как есть, не блокируют.",
    "release_manifest --effect rollback --dry-run повторно на хосте не запускался, чтобы не наращивать SSH-логины; базовый коммит присутствует и является предком."
  ],
  "verdict": "DEPLOY_OK"
}
```

## 1. Pre-flight (read-only, `07:05:23Z` recon → `07:10:30Z` начало прогона)

| Показатель | Значение |
|---|---|
| HEAD / branch | `e3467ccb7` / detached, dirty 0 |
| unit | `active/running`, `Result=success`, `NRestarts=0`, MainPID `4135314` |
| `/healthz` local + public | `2.58.245|200` / `2.58.245|200` |
| `.deploy/release.json` | `e3467ccb7`/2.58.245, `previous=5621bda8d`/2.58.244 |
| served pins | 18 × `?v=2.58.245` (+1 `<base>?v=` без версии) |
| SQLite | uv 48, 129 таблиц, 37 миграций, `ddl_sha16=af1976e41523e27b`, `tables_sha16=50e442d498ba05d1` |
| DB / WAL | 6 143 516 672 B; доступно 52 089 221 120 B |
| deploy-пул | `predeploy-258244` (5.99 GB), `predeploy-258245` (6.14 GB), daily `local_database_20261125` |

## 2. Приёмка кандидата и backup (`07:10:30Z`→`07:17:27Z`)

| Шаг | Результат |
|---|---|
| `git fetch --prune origin` | rc 0 (новая ветка `release/2.58.246`), `origin/release/2.58.246 = 78abc866c` |
| target | `commit`, tree `617b1a4e1`; `merge-base --is-ancestor e3467ccb7 78abc866c` rc 0 |
| delta | 47 файлов, **+2069/−62**; `requirements.txt`/`migrations/` = **0**; `config/` = только `config/settings.py`, numstat `1/1`, изменена **только** строка `APP_VERSION` (`-2.58.245` → `+2.58.246`) ⇒ новых флагов **0** |
| pins кандидата | `routes.py` sha256 `8f582128…09a1` = константа `ROUTES_SHA256_F11`; `app.js` `71f45504:2708849`; `index.html` `638460a9:1533422`; `requirements.txt` = байт-в-байт с базой |
| backup | `backups/predeploy-258246-20261125T071031Z.db`, **6 143 778 816 B**, sha256 `4fc4cc4e…74418`, `quick_check=ok`, uv 48, 129 таблиц, 37 миграций, `ddl_sha16=af1976e41523e27b` == live ⇒ **DDL 0**; 231.2 s; `600 adminbot:adminbot` |
| `git checkout --detach 78abc866c` | rc 0, HEAD/tree совпали, dirty 0, `APP_VERSION="2.58.246"` |
| `release_manifest.py --effect deploy` | rc 0; `deployed_at=07:17:27.344963Z`, `deployed_sha=78abc866c`, `version=2.58.246`, `previous=e3467ccb7/2.58.245`, `dirty_tracked=false`, файл `644 adminbot:adminbot` |
| `systemctl restart admin_bot` | rc 0; health `2.58.246` через 7 s |

## 3. Post-deploy сводка (`07:17:34Z`→`07:34:45Z`, `07:38:50Z`)

| Проверка | Результат |
|---|---|
| HTTP | `/healthz` local `2.58.246|200`, public `2.58.246|200`, HEAD 200, `/api/health ok|200` |
| Identity (`collect_identity`, in-process) | `verified_deployed`, `deployed_sha == checkout_sha == 78abc866c`, `dirty=false`, `conflict=[]`, `version_provenance runtime=manifest=2.58.246 consistent=true`, `effect=deploy`, `previous=e3467ccb7/2.58.245`; `deployed_at 07:17:27.344Z` < `process_started_at 07:17:28Z` |
| Service | `active/running`, `Result=success`, `ExecMainStatus=0`, **`NRestarts=0`**, MainPID `4158810`, старт `07:17:29Z`, **1** процесс |
| Schema/DDL | uv 48, 129 таблиц, 37 миграций, `ddl_sha16=af1976e41523e27b` == pre == backup ⇒ **DDL 0**; новых таблиц 0; файлов миграций 0; `requirements.txt` sha256 не изменился |
| Served bundle | `/web/` 200, `/web/app.js` 200; index = disk после подстановки версии (`1533296` vs `1533422`), **18** пинов `?v=2.58.246`, `2.58.245` — 0, `__APP_VERSION__` — 0; `app.js` served == disk (`71f45504aa71a085`, 2 708 849 B) |
| `/api/config/time` | `401 {"detail":"missing init data"}` — роут на месте, auth-gated |

## 4. Наблюдение тика experience-review (bounded, `07:17:29Z`–`07:34:44Z`)

Чтения journal: `07:18:11Z` (208 строк, тиков 0), `07:19:41Z` (302, 0), `07:33:44Z` (1200, **1**),
`07:34:44Z` (1296, **1**). Реальный пасс состоялся ровно на границе 900-секундного интервала:

```
2026-11-25 07:32:33,702 - services.mca_experience_jobs - INFO - [mca16] experience review tick
| status=due | reason=retry_due | rows=2030824 lag_rows=2030824 lag_ready_rows=2030824 retry_due=1
```

- Решение принято **из измеренной задержки** (`lag_source=cursor_distance`, `lag_ready_rows=2 030 824`),
  а не «по каденции» — это и есть предмет E-LAG-01. `retry_at` (0) не блокировал due.
- Busy-loop нет: 1 строка тика за окно, смещение +903 s, следующий тик ожидается +900 s позже.
- Дренаж (реальные счётчики, не догадка): последняя завершённая джоба `38d55681…` —
  `cursor_message_rowid=95160`, `semantic_watermark=2432499`, `backlog_rows=0`;
  сразу после пасса создана `e09e36c8…` (`running`): `cursor_message_rowid=95260` (**+100**),
  `semantic_watermark=2435727` (**+3228**), `lag_ready_rows 2030824 → 0`, `retry_due_chats 1 → 0`,
  `backlog_rows` 2605 (`07:34:44Z`) → **1165** (`07:38:50Z`) — очередь реально убывает.
  Ограничение батча работает по проекту: `WARNING [mca16] semantic batch truncated | rows=106 | budget=4608 | attempt=1`.

## 5. Summary-модуль (реальный код, реальные чаты)

| Область | Payload |
|---|---|
| DM `5885953495` | `next_run_utc=null`, `next_run_local=null`, `enabled=null`, **`enabled_source="dm_no_periodic"`**, `iana=Asia/Yekaterinburg`, `utc_fallback=false` — выдуманного «следующего запуска» нет |
| Группа `-1002661910336` | `next_run_utc=2026-11-25T13:00:00+00:00`, `next_run_local="25.11.2026 18:00"`, `enabled=true`, `enabled_source=global`, `slots=[00:00,06:00,12:00,18:00]`, зона `Asia/Yekaterinburg` — 13:00Z+05:00 = **18:00 локально**, слот совпадает |

## 6. Секреты, диск, гигиена

- Секреты: journal `sk` 0, Google-key 0, bot-token 0, postgres-URI 0, Slack 0; served `app.js` — те же 0;
  served `index.html` — bot-token 0.
- `disk audit` до очистки: 22.3 GiB, deploy-пул 3 копии; dry-run: 1 кандидат
  (`predeploy-258244`, 5 998 964 736 B); `--apply`: deleted 1, freed 5 998 964 736 B, errors 0 → **keep=2**;
  после: 16.8 GiB, свободно **51 910 107 136 B** (49 %), БД 6 155 419 648 B (WAL 4 181 832 B).
- Собственные артефакты: временный каталог `/tmp/ops-258246-*` удалён trap'ом (проверено — 0),
  процессов `ops-258246` — 0, untracked/dirty в checkout — 0.

## 7. Rollback

```bash
cd /var/www/admin_bot
git checkout --detach e3467ccb787709650af3f493a88861e60ac51684   # 2.58.245
python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

DDL 0, миграций 0, флагов 0, `requirements.txt` не менялся ⇒ откат **code-only**; схема v48
backward-compatible. Базовый коммит присутствует на хосте и является предком выложенного.
Восстановление из копии при необходимости: `backups/predeploy-258246-20261125T071031Z.db`
sha256 `4fc4cc4e535c4a82d1d2c0a4b656470a7b1e793a5e0f5bf6bcebbd1695574418`.

## 8. Отклонения и что осталось непроверенным

- Один дополнительный короткий SSH-логин (07:38:50Z) — проверка `ERROR/Traceback` в journal,
  отсутствия `/tmp`-остатков и прогресса review-джобы; ретраев, параллельных коннектов и
  фоновых поллеров не было, интервалы > 1 мин.
- `GET /api/config/time` недоступен без initData ⇒ summary проверен in-process вызовом
  `_build_time_state` из выложенного кода на реальной PG-конфигурации; это сильнее чтения кода,
  но это не HTTP-ответ с устройства.
- 2 `ERROR` (anticliche: `sources_unavailable`, `fetch_error reason=wikipedia`) и 1 traceback
  (`initiative_observer` → `asyncio.wait_for` → `llm_client.generate`, таймаут LLM, залогирован WARNING)
  к релизу не относятся: `services/anticliche_worker.py`, `services/initiative_observer.py`,
  `services/llm_client.py` в diff `e3467ccb7..78abc866c` отсутствуют.
- `release_manifest --effect rollback --dry-run` на хосте повторно не запускался (минимизация SSH),
  rc 0 подтверждён независимым ревью на том же tip.
- Живой рендер Mini App на устройстве не проверялся: байты `app.js`/`index.html` совпадают с
  проверенными Playwright-прогонами (19/19 в ревью), пины на месте.
