# Deploy 2.58.247 — P0 corrective (A: no program-generated replies / B: memory relevance / C: final-goal carrier + bounded media), code-only

- **Роль:** DevOps (subagent). Хост `192.255.209.205` (`root`), checkout `/var/www/admin_bot`
  (detached), unit `admin_bot`, публичный `https://admin-bot.duckdns.org`.
- **Время:** `2026-11-25T12:12:42Z` (recon) → `2026-11-25T12:44:38Z` (последняя bounded-проверка).
  Основной прогон: `12:16:27Z` → `12:21:10Z` (283 s, включая бэкап 39.8 s).
- **Авторизация:** независимое delta-ревью r1
  `plans/features/unified-reply/evidence/release-2.58.247/delta-review-r1.md`,
  sha256 `d768b5cab0afb8f4883ebd412c5bed0b4f26b833e510436cf7eafb6caa2de453` (сверено на месте,
  совпало побайтово) = **APPROVED_FOR_DEPLOY** на точном SHA
  `f2cb38c8412506261504b4000f7a7a53be143851` (tree `ecea51d7ee698f91e380ea08177e27e2df1243fe`),
  blocking findings 0, non-blocking R247-DR1-N1..N4.
- **Итог:** **DEPLOY OK**, отката не было. Прод: `f2cb38c84`, версия **2.58.247**.
  Rollback — code-only `78abc866c` (2.58.246). DDL 0, миграций 0, новых флагов 0, schema v48,
  `requirements.txt` не менялся, `pip install` не выполнялся.
- **Срезы:** (A) отсутствие программно-сгенерированных реплик + финализация/деградация +
  гейт публикации Летописца; (B) релевантность памяти (автор/период/роли, слой originals);
  (C) носитель конечной цели в L1-плане (канон EVR6→P0GM) + bounded `download_media` и медиа-роутинг.
- Ветка `release/p0-2.58.247` **не** мержена; release-worktree остался чистым на `f2cb38c84`.
- **Открытый сигнал:** новый после выкладки класс `LLM HTTP 400 … embeddings` (пустой вход) —
  см. §7 и `R247-DEP-N1`; на выкладку не влияет (честная деградация text-only), вынесен на triage.

```json
{
  "release": "2.58.247",
  "slices": [
    {"id": "A", "rows": ["P0 answer finalization / no program text", "Летописец publication gate"],
     "files": ["services/direct_chat_service.py", "services/direct_execution.py", "services/checkup_service.py", "services/tool_loop.py", "services/database.py"]},
    {"id": "B", "rows": ["memory relevance / author / period / roles", "originals layer"],
     "files": ["services/direct_chat_service.py", "services/mca_retrieval_context.py", "services/tool_router.py", "services/database.py", "services/tool_schemas.py"]},
    {"id": "C", "rows": ["final goal in L1 plan", "bounded download_media + media routing"],
     "files": ["services/chat_prompts.py", "services/direct_l1.py", "services/prompt_migrations.py", "services/prompt_registry.py", "services/tool_schemas.py"]}
  ],
  "deploy_mode": "code-only",
  "authorization": {
    "delta_review": "plans/features/unified-reply/evidence/release-2.58.247/delta-review-r1.md",
    "delta_review_sha256": "d768b5cab0afb8f4883ebd412c5bed0b4f26b833e510436cf7eafb6caa2de453",
    "verdict": "APPROVED_FOR_DEPLOY",
    "reviewer_session": "ses_ded72d649ffeXEs20Opxb4uBKn",
    "blocking_findings": 0,
    "nonblocking": ["R247-DR1-N1", "R247-DR1-N2", "R247-DR1-N3", "R247-DR1-N4"]
  },
  "deployed": {
    "sha": "f2cb38c8412506261504b4000f7a7a53be143851",
    "tree": "ecea51d7ee698f91e380ea08177e27e2df1243fe",
    "version": "2.58.247",
    "release_branch": "release/p0-2.58.247",
    "origin_release_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
    "checkout_mode": "detached",
    "dirty_tracked": 0,
    "untracked": 0,
    "base_rollback_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "base_tree": "617b1a4e12ac65784ba7fb6f569f7ed5c892517d",
    "base_version": "2.58.246",
    "base_is_ancestor": true,
    "commits_above_base": 14,
    "delta": {"files": 80, "insertions": 4401, "deletions": 759,
              "requirements_changed_files": 0, "migrations_changed_files": 0,
              "config_files": ["config/settings.py"],
              "settings_numstat": "1/1 (только строка APP_VERSION)",
              "requirements_sha256_base": "5fe5d8158b42423b6281c597b467008adea402bd437f6957f18e4fba13f5deef",
              "requirements_sha256_target": "5fe5d8158b42423b6281c597b467008adea402bd437f6957f18e4fba13f5deef",
              "requirements_sha256_on_disk": "5fe5d8158b42423b6281c597b467008adea402bd437f6957f18e4fba13f5deef",
              "migrations_files_on_disk": 0,
              "new_flags": 0},
    "manifest": {
      "path": "/var/www/admin_bot/.deploy/release.json",
      "deployed_at": "2026-11-25T12:19:38.705927Z",
      "deployed_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
      "version": "2.58.247",
      "previous_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
      "previous_version": "2.58.246",
      "dirty_tracked": false,
      "effect": "deploy",
      "deployer": "devops-2.58.247",
      "schema": 1,
      "mode": "644 adminbot:adminbot"
    },
    "restart_at": "2026-11-25T12:19:38Z",
    "main_pid": 81584
  },
  "health": {
    "local": "{\"status\":\"ok\",\"version\":\"2.58.247\"}|200",
    "public": "{\"status\":\"ok\",\"version\":\"2.58.247\"}|200",
    "api_health": "{\"status\":\"ok\"}|200",
    "root_head": 307,
    "health_up_after_restart_s": 10,
    "recheck_12_44_07Z": "{\"status\":\"ok\",\"version\":\"2.58.247\"}|200"
  },
  "service": {
    "active": "active", "sub_state": "running", "result": "success",
    "exec_main_status": 0, "nrestarts": 0, "main_pid": 81584,
    "exec_main_start": "2026-11-25T12:19:41Z", "procs": 1
  },
  "identity": {
    "code": "verified_deployed", "reason": "",
    "deployed_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
    "checkout_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
    "dirty": false, "conflict": [],
    "version_provenance": {"runtime": "2.58.247", "manifest": "2.58.247", "consistent": true},
    "local_source_verification": "verified_deployed",
    "effect": "deploy",
    "previous_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "previous_version": "2.58.246",
    "deployed_at": "2026-11-25T12:19:38.705927Z",
    "process_started_at": "2026-11-25T12:19:41Z",
    "deployed_before_start": true,
    "sources": ["release_manifest", "git_head", "git_cli", "runtime_app_version", "process_start"]
  },
  "schema": {
    "user_version": 48,
    "user_tables": 130,
    "schema_migrations": 37,
    "ddl_objects": 325,
    "ddl_sha16_pre": "a3c233f0d3769adb",
    "ddl_sha16_live": "a3c233f0d3769adb",
    "ddl_sha16_post": "a3c233f0d3769adb",
    "ddl_sha16_backup": "a3c233f0d3769adb",
    "equal_pre_live_post_backup": true,
    "ddl": 0, "migrations": 0, "new_flags": 0,
    "live_quick_check": "ok (210.5 s, mode=ro)",
    "ddl_method": "sha256 по отсортированным строкам type|name|tbl_name|sql, [:16]"
  },
  "served_bundle": {
    "index_http": 200, "app_js_http": 200,
    "index_served_bytes": 1533296, "index_disk_bytes": 1533422,
    "index_served_equals_disk_after_version_substitution": true,
    "index_disk_placeholders": 18, "index_served_placeholders": 0,
    "served_pins_2_58_247": 18, "served_pins_2_58_246": 0,
    "app_js_served_equals_disk": true,
    "app_js_sha256": "71f45504aa71a08548f6cd760e0e1a17302b300ac6725befa566fac583b78423",
    "app_js_bytes": 2708849,
    "index_sha256": "638460a9fdd129f4753f7e2ca82450f851f68cb8bf7465ae6a6f38c89960f224",
    "api_config_time": "401 {\"detail\":\"missing init data\"} (auth-gated, роут есть)"
  },
  "prompt_effective_state": {
    "l1_block": "direct.base.l1_planner",
    "app_version": "2.58.247",
    "seal_integrity": {},
    "factory_set_fingerprint": "10efa51a8dae",
    "FACTORY_SET_SHA256_12": "10efa51a8dae",
    "factory_equal_constant": true,
    "l1_factory_sha12": "ce6931304b24",
    "l1_factory_len": 21605,
    "l1_factory_revision": "fac:ce6931304b24(l1-planner-final-goal)",
    "l1_effective": {
      "source": "default",
      "revision": "act:ce6931304b24",
      "factory_revision": "fac:ce6931304b24(l1-planner-final-goal)",
      "differs_from_factory": false,
      "sha12": "ce6931304b24",
      "len": 21605,
      "withheld": false,
      "provenance_reason": "",
      "stored_source": "",
      "stored_differs_from_factory": false
    },
    "owner_custom_prompt_active": false,
    "pre_deploy_baseline": {"factory_fp": "2cd38b272139", "l1_sha12": "619290834387",
                            "l1_len": 19052, "l1_factory_revision": "fac:619290834387(l1-planner-memory-scope)"},
    "integrity_reject_lines": 0,
    "single_head": "factory text and effective value are the same bytes; no stored PG override"
  },
  "embedding_state": {
    "settings_model": "gemini-embedding-001",
    "settings_dim": 3072,
    "settings_base_url": "https://apinet.cloud/v1",
    "active_generation": {"index_name": "graph_facts_vec", "generation": 1,
                          "provider": "generativelanguage.googleapis.com",
                          "model": "gemini-embedding-001", "dims": 3072,
                          "status": "active", "config_revision": "adopt1:e540d4ad890e121d:a93485483697c3c3:12:1.000000:1.000000:1.0000:1792734815"},
    "generations_total": 4, "generations_by_status": {"active": 1, "superseded": 3},
    "model_swap_generation_rows": 0,
    "journal_model_swap_lines": 0,
    "rebuild_processes": 0,
    "untouched": true
  },
  "bounded_live_observations": {
    "window": "2026-11-25T12:19:41Z .. 12:44:38Z",
    "served_code_markers": {
      "structured_partial_from_result_in_services": 0,
      "structured_partial_from_result_in_base_2_58_246": 2,
      "no_generative_path": 2, "media_delivered": 3, "_rag_originals": 1,
      "FINAL_GOAL_MAX": 1, "_DIRECT_L1_RULE7_PRODUCT_P0GM": 1,
      "old_finalize_values_hits": "2 — это параметры `fallback_phrases=` (media resume / factcheck), не finalize_mode"
    },
    "experience_tick": {
      "line": "2026-11-25 12:34:50,698 - services.mca_experience_jobs - INFO - [mca16] experience review tick | status=due | reason=active_queued | job_id=0e784b8804ec4300b23437762f68adf5",
      "offset_from_process_start_s": 909,
      "cadence_s": 900,
      "job": {"job_id": "0e784b8804ec4300b23437762f68adf5", "created_at": "2026-11-25T12:17:34Z",
              "status_at_12_43_17Z": "running", "reason": "worker_lost", "attempt": 2,
              "note": "джоба создана ДО рестарта, прервана остановкой процесса и подхвачена новым процессом (attempt 2, updated_at растёт 12:37:45→12:42:02→12:43:17); дубля нет, running ровно 1"},
      "startup_failure_line": "12:19:39,841 '[mca16] experience review tick failed' — принадлежит СТАРОМУ процессу (PID 4158810) в момент остановки, не новому"
    },
    "summary_payload": {
      "method": "in-process вызов точного прод-билдера _build_time_state(chat_id, ConfigCache) на выложенном коде; GET /api/config/time = 401 без initData",
      "dm": {"chat_id": 5885953495, "iana": "Asia/Yekaterinburg", "source": "global_legacy",
             "summary_schedule": {"available": true, "slots": ["00:00", "06:00", "12:00", "18:00"],
                                  "next_run_utc": null, "next_run_local": null,
                                  "enabled": null, "enabled_source": "dm_no_periodic"}},
      "group": {"chat_id": -1002661910336, "iana": "Asia/Yekaterinburg", "source": "global_legacy",
                "summary_schedule": {"available": true, "slots": ["00:00", "06:00", "12:00", "18:00"],
                                     "next_run_utc": "2026-11-25T13:00:00+00:00",
                                     "next_run_local": "25.11.2026 18:00",
                                     "enabled": true, "enabled_source": "global"}},
      "local_matches_iana": "13:00Z + 05:00 = 18:00 локально, слот совпадает",
      "dm_has_invented_next_run": false
    },
    "live_traffic": {
      "smart_messages_since_restart": 45,
      "media_only_messages": {"audio": 5, "photo": 2},
      "graph_facts_since_restart": {"bot_direct_reply": 9, "bot_self_reply": 7},
      "graph_facts_empty": 0,
      "graph_facts_len_range": "56..217",
      "note": "БД реально пишется: факты создаются, последний created_at 1795610479 (12:41:19Z)"
    },
    "limitation": "Живой пользовательский ход с tool-evidence и ПОСТОЯННО пустым Writer в окне не наблюдался; отсутствие программного partial подтверждено по выложенным байтам (маркер удалён из services/, база 2.58.246 его содержит 2×), не по единичному живому прогону."
  },
  "journal": {
    "window_after_restart_lines": 1890,
    "old_process_shutdown_errors": {
      "count": 2, "pid": 4158810, "at": "2026-11-25T12:19:39Z",
      "class": "database_connection_unrecoverable (op=task_jobs_finish)",
      "root": "sqlite3.ProgrammingError: Cannot operate on a closed database — systemctl restart закрыл БД, пока незавершённая experience-джоба (создана 12:17:34) дописывала финиш",
      "new_process_occurrences": 0
    },
    "new_process_errors": {
      "anticliche_worker": 2,
      "embedding_empty_input_400": 11,
      "mca_event_INCIDENT": 10
    },
    "pre_existing_baseline": {
      "window": "2026-11-18T12:00 .. 2026-11-25T12:19:30",
      "embed_transport_error": 1516,
      "EMBED_API_DEFERRED": 53,
      "mca_event_INCIDENT": 40,
      "LLM_HTTP_400_embeddings": 1,
      "anticliche_worker_ERROR_last_24h": 12
    },
    "integrity_reject": 0,
    "model_swap": 0,
    "critical": 0
  },
  "secrets": {
    "journal": {"sk": 0, "google_key": 0, "telegram_bot_token": 0, "postgres_uri": 0},
    "served_app_js": {"sk": 0, "google_key": 0, "telegram_bot_token": 0, "postgres_uri": 0},
    "served_index_html_bot_token": 0,
    "manifest": 0
  },
  "backup": {
    "path": "backups/predeploy-258247-20261125T121627Z.db",
    "bytes": 6210572288,
    "sha256": "8ee8e77ff467fd3ed7ff112fa6641843e6c69eff846e4a78f9330476ee92df85",
    "quick_check": "ok",
    "user_version": 48, "tables": 130, "schema_migrations": 37,
    "ddl_objects": 325, "ddl_sha16": "a3c233f0d3769adb",
    "ddl_equals_live_predeploy": true,
    "mode": "600 adminbot:adminbot",
    "elapsed_s": 39.8,
    "method": "sqlite3 Connection.backup(pages=4096) из mode=ro",
    "sidecars": "2 файла -shm/-wal рядом (штатный lifecycle)"
  },
  "disk": {
    "avail_before": 51831586816,
    "audit_before": {"total_bytes": 24207114087, "deploy_backup": {"count": 3, "bytes": 18494066688},
                     "db_backup": {"count": 1, "bytes": 5704790016}},
    "cleanup_dry_run": "candidates=1 bytes=6139715584 (predeploy-258245-20261125T060829Z.db, deploy_keep_newest_2)",
    "cleanup_applied": {"deleted": 1, "bytes_freed": 6139715584, "skipped": 0, "errors": 0},
    "deploy_pool_keep": 2,
    "deploy_pool_remaining": ["predeploy-258246-20261125T071031Z.db (6143778816)",
                              "predeploy-258247-20261125T121627Z.db (6210572288)"],
    "daily_retained": "local_database_20261125.db (5704790016)",
    "audit_after": {"total_bytes": 18067398503},
    "avail_after": 51797790720, "used_pct_after": 49,
    "db_bytes_after": 6221434880, "wal_bytes_after": 1392592,
    "own_temp_artifacts_after": 0, "own_processes_after": 0, "transient_unit_after": 0
  },
  "rollback": {
    "executed": false, "needed": false,
    "command": "cd /var/www/admin_bot && git checkout --detach 78abc866cc11ffba2ffaea2558080149859ce6ad && python tools/release_manifest.py --effect rollback && systemctl restart admin_bot",
    "code_only_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "base_version": "2.58.246",
    "sha_present_on_host": true,
    "ddl": 0, "migrations": 0, "flags": 0, "requirements": 0,
    "persisted_prompt_note": "persisted P0GM-ревизии НЕТ (effective source=default, stored_source='', differs_from_factory=false), поэтому code-only откат автоматически вернёт заводской канон 2.58.246 (fac:619290834387, l1-planner-memory-scope); остаточного P0GM в PG нет",
    "restore_backup_if_needed": "backups/predeploy-258247-20261125T121627Z.db sha256 8ee8e77ff467fd3ed7ff112fa6641843e6c69eff846e4a78f9330476ee92df85"
  },
  "deviations": [
    "Попытка 1 (12:15:35Z) упала на `git fetch`: transient systemd unit без HOME → git `dubious ownership`. Состояние НЕ менялось (падение до бэкапа/checkout; attempt 2 подтвердил PRE_HEAD=78abc866c). Исправлено Environment=HOME=/root + GIT_CONFIG_* safe.directory.",
    "SSH-логинов 8 (recon 12:12:42; attempt1 12:15:35; main 12:16:27; диагностика 12:22:52, 12:37:49, 12:41:59, 12:43:11, 12:44:38) — больше «1 recon + 1 main» из-за провала попытки и обязательной классификации нового ERROR-класса. Каждый — одиночный успешный коннект по ключу, без ретраев auth, без параллельных сессий, интервалы > 1 мин; банов fail2ban не наблюдалось.",
    "Наблюдение тика остановилось на первом совпадении (условие посчитало строку падения старого процесса тиком); реальный тик пойман отдельным окном в 12:34:50Z.",
    "Первый пробник identity вернул unavailable/root_missing (репо-корень не передан из stdin) — повтор с явным repo_root дал verified_deployed.",
    "Первый пробник embedding упал (EMBEDDING_MODEL_NAME — атрибут класса Settings, не модуля) — повтор через config.settings.settings.",
    "Первый пробник summary выбрал неверные ключи (payload вложен в summary_schedule) — повтор снял фактический payload.",
    "Деплой выполнен через transient systemd unit `ops-258247` (RuntimeMaxSec=3000) вместо чистого foreground, чтобы работа пережила обрыв SSH; unit завершился штатно, артефакты удалены.",
    "`git fetch` выполнен root'ом; манифест после записи возвращён к adminbot:adminbot (как в прошлых релизах).",
    "Первый live-quick_check на 6.2 ГБ не уложился в 240 s и был повторён с таймаутом 600 s (ok, 210.5 s)."
  ],
  "open_signal": {
    "id": "R247-DEP-N1",
    "class": "LLM HTTP 400 … embeddings (empty content / 'empty Part') → embed leg cooldown 60 s → EmbeddingNoUsableCredential → facts saved text-only",
    "count_since_deploy": 11,
    "clusters": ["12:20:59–12:21:02", "12:26:05–12:26:09", "12:37:24–12:37:27"],
    "baseline_7d_before": 1,
    "correlates_with": "media-only сообщения (audio 5, photo 2) в живом трафике",
    "impact": "векторная память деградирует до FTS/text-only на 60 s; факты сохраняются, данные не теряются, пользовательский ответ не затронут",
    "attribution": "не доказана; файлы summary_memory/embedding_control_plane/llm_client в diff отсутствуют, но медиа-путь — часть среза C; на triage Builder/Reviewer"
  },
  "deploy_verdict": "DEPLOY_OK"
}
```

## 1. Pre-flight и приёмка кандидата

| Шаг | Результат |
|---|---|
| pre-state | `78abc866c` / 2.58.246, detached, dirty 0; unit `active/running`, `NRestarts=0`, MainPID 4158810; `/healthz` ok 2.58.246 local+public; DB 6 210 514 944 B |
| `git fetch --prune origin` (12:16:28Z) | rc 0; `origin/release/p0-2.58.247 = f2cb38c84` |
| сверка | `^{tree}` = `ecea51d7ee…`; `merge-base --is-ancestor 78abc866c f2cb38c84` rc 0; 14 коммитов |
| delta | **80 файлов, +4401/−759**; `requirements.txt` 0 файлов (sha256 `5fe5d815…deef` база=цель=диск); `migrations/` 0; `config/` — только `config/settings.py`, numstat `1/1` ⇒ новых флагов **0** |
| pins кандидата | `app.js` `71f45504:2708849`; `index.html` `638460a9:1533422` (18 × `__APP_VERSION__` в шаблоне) |
| backup | `predeploy-258247-20261125T121627Z.db` **6 210 572 288 B**, sha256 `8ee8e77f…df85`, `quick_check=ok`, uv 48, 130 таблиц, 37 миграций, 325 объектов, `ddl=a3c233f0d3769adb` == live ⇒ **DDL 0**; 39.8 s; `600 adminbot:adminbot` |
| checkout | `git checkout --detach f2cb38c8`: HEAD/tree совпали, dirty 0, `APP_VERSION=2.58.247`, `migrations/` пуст |
| manifest | `release_manifest.py --effect deploy --deployer devops-2.58.247`: `deployed_at 12:19:38.705927Z`, `previous=78abc866c/2.58.246`, `dirty_tracked=false`, `644 adminbot:adminbot` |
| restart | `systemctl restart admin_bot` rc 0; health `2.58.247` через 10 s |

## 2. Post-deploy: identity, service, schema, bundle

| Проверка | Результат |
|---|---|
| HTTP | `/healthz` local `2.58.247\|200`, public `2.58.247\|200`, `/api/health ok\|200`, `HEAD /` 307 |
| Identity (`collect_identity("/var/www/admin_bot", process_started_at=12:19:41Z)`) | `verified_deployed`; `deployed_sha == checkout_sha == f2cb38c8`; `dirty=false`, `conflict=[]`; `version_provenance runtime=manifest=2.58.247 consistent=true`; `effect=deploy`, `previous=78abc866c/2.58.246`; `deployed_at 12:19:38.705Z` < `process_started_at 12:19:41Z` |
| Service | `active/running`, `Result=success`, `ExecMainStatus=0`, **`NRestarts=0`**, MainPID 81584, старт `12:19:41Z`, **1** процесс |
| Schema/DDL | uv 48, 130 таблиц, 37 миграций, `ddl_sha16=a3c233f0d3769adb` на pre/live/post/backup ⇒ **DDL 0**; файлов миграций 0; `requirements.txt` не изменился; live `quick_check=ok` (210.5 s, `mode=ro`) |
| Served bundle | `/web/` 200, `/web/app.js` 200; index served `1533296` = disk `1533422` после подстановки `__APP_VERSION__`→`2.58.247` (yes), **18** пинов `?v=2.58.247`, `2.58.246` — 0, placeholder в отдаче — 0; `app.js` served == disk (`71f45504…8423`, 2 708 849 B) |

## 3. Prompt effective state (критично для среза C)

```
seal_integrity            = {}
factory_set_fingerprint() = 10efa51a8dae
FACTORY_SET_SHA256_12     = 10efa51a8dae
L1 factory                = fac:ce6931304b24(l1-planner-final-goal), 21605 символов
L1 effective              = source=default, act:ce6931304b24, differs_from_factory=false,
                            withheld=false, stored_source='', sha12 ce6931304b24 / 21605
```

- Новая голова P0GM `ce6931304b24` (`l1-planner-final-goal`) — активна; базовая линия до выкладки
  была `619290834387` / 19052 (EVR6), значит выложенный канон действительно новый.
- **Кастомного/персистентного промпта владельца нет**: `source=default`, `stored_source=''`,
  `differs_from_factory=false` — ничего не перезаписывалось и не сбрасывалось.
- `integrity_reject` в journal — **0**.

## 4. Наблюдение experience-tick (bounded)

Реальный тик после рестарта (ровно на 900-секундной каденции):

```
2026-11-25 12:34:50,698 - services.mca_experience_jobs - INFO - [mca16] experience review tick
| status=due | reason=active_queued | job_id=0e784b8804ec4300b23437762f68adf5
```

- `job_id 0e784b88…` создан **до** рестарта (12:17:34Z), прерван остановкой процесса, подхвачен
  новым ( `reason=worker_lost`, attempt 2, `updated_at` растёт: 12:37:45 → 12:42:02 → 12:43:17 ),
  `running` ровно 1, дубля нет.
- Строка `12:19:39,841 [mca16] experience review tick failed` относится к **старому** процессу
  (PID 4158810) в момент `systemctl restart`: `sqlite3.ProgrammingError: Cannot operate on a
  closed database` при `task_jobs_finish`. В новом процессе `database_connection_unrecoverable`
  — **0**. Это гоночное завершение при остановке, а не дефект выложенных байтов
  (`services/database.py` в релизе изменён только аддитивным `years=` + `ORDER BY timestamp DESC`
  в read-only чтении).

## 5. Summary-модуль (реальный код, реальные чаты)

| Область | Payload (`summary_schedule`) |
|---|---|
| DM `5885953495` | `available=true`, `next_run_utc=null`, `next_run_local=null`, `enabled=null`, **`enabled_source="dm_no_periodic"`**, зона `Asia/Yekaterinburg`, слоты 4 |
| Группа `-1002661910336` | `next_run_utc=2026-11-25T13:00:00+00:00`, `next_run_local="25.11.2026 18:00"`, `enabled=true`, `enabled_source=global`, слоты `[00:00,06:00,12:00,18:00]`; 13:00Z+05:00 = 18:00 локально |

Ограничение: `GET /api/config/time` = `401 {"detail":"missing init data"}`; проверка выполнена
in-process вызовом того же прод-билдера `_build_time_state`.

## 6. Секреты, диск, гигиена

- Секреты: journal `sk` 0, Google-key 0, bot-token 0, postgres-URI 0; served `app.js` — те же 0;
  served `index.html` — bot-token 0; manifest — 0.
- Диск: аудит до очистки 22.5 GiB (deploy-пул 3 × 17.2 GiB, db_backup 1 × 5.3 GiB);
  dry-run — 1 кандидат (`predeploy-258245`, 6 139 715 584 B); `--apply`: deleted 1,
  freed 6 139 715 584 B, errors 0 ⇒ **keep=2** (`258246`, `258247`), daily `local_database_20261125.db`
  сохранён; после — 16.8 GiB, свободно **51 797 790 720 B** (49 %), БД 6 221 434 880 B, WAL 1 392 592 B.
- Свои артефакты: `/tmp/ops-258247*` — 0, процессов `ops-258247` — 0, transient unit — 0,
  checkout clean (dirty 0).

## 7. Новый сигнал после выкладки (честно, не блокирует)

`R247-DEP-N1`. После рестарта появился класс `LLM HTTP 400 … embeddings` с телом
`EmbedContentRequest.content contains an empty Part` / `Invalid input: input cannot be empty`:
11 строк, три кластера (12:20:59–12:21:02, 12:26:05–12:26:09, 12:37:24–12:37:27), все три ноги
(primary nano-gpt, fallback_1/2 Google) уходят в cooldown 60 s → `EmbeddingNoUsableCredential`
→ `graphrag memorize … facts saved text-only` + одно `EMBED_API_DEFERRED` на батч.

- Базовая линия: за 7 дней до выкладки такое 400 — **1** раз; при этом общий класс сбоев ног
  эмбеддингов (`embed transport error`) — 1516, `EMBED_API_DEFERRED` — 53, `mca_event=INCIDENT` — 40,
  т.е. деградация до text-only сама по себе pre-existing и штатная.
- Корреляция: кластеры совпадают с медиа-сообщениями без текста в живом трафике
  (`smart_messages`: audio 5, photo 2 с пустым текстом). Сохранённые факты непустые
  (56..217 симв.), потерь данных нет, ответы пользователям не затронуты.
- Атрибуция не доказана: `summary_memory.py`, `embedding_control_plane.py`, `llm_client.py`
  в diff отсутствуют, но медиа-путь — часть среза C. Требует triage Builder/Reviewer;
  на приёмку выкладки не влияет (честная деградация, отсутствие пользовательского сбоя).

## 8. Rollback

```bash
cd /var/www/admin_bot
git checkout --detach 78abc866cc11ffba2ffaea2558080149859ce6ad   # 2.58.246
python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

DDL 0, миграций 0, флагов 0, `requirements.txt` не менялся ⇒ откат **code-only**, схема v48
совместима; базовый коммит на хосте есть и является предком. **Persisted-ревизии P0GM нет**
(effective `source=default`, `stored_source=''`), поэтому откат кода вернёт заводской канон
2.58.246 `fac:619290834387` автоматически — остаточного P0GM в PG не останется.

## 9. Что осталось непроверенным

- Живой пользовательский ход с tool-evidence и пустым Writer в окне наблюдения не состоялся;
  отсутствие программного partial подтверждено байтами выложенного кода (маркер
  `structured_partial_from_result` в `services/` — 0 против 2 в 2.58.246), а не единичным прогоном.
- `R247-DEP-N1` — причина пустого входа эмбеддинга не локализована (нужен разбор Builder на
  локальном воспроизведении); пользовательского влияния не наблюдается.
- Живой рендер Mini App на устройстве не проверялся: `app.js`/`index.html` совпадают с
  проверенными в ревью байтами, пины на месте.
