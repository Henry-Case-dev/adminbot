# Deploy 2.58.248 — P0 addendum (keyword provenance / media phantom intent / media intent binding / empty-input embeddings), code-only

- **Роль:** DevOps (subagent). Хост `192.255.209.205` (`root`), checkout `/var/www/admin_bot`
  (detached), unit `admin_bot`, публичный `https://admin-bot.duckdns.org`.
- **Время:** recon `2026-11-25T16:18:40Z`; основной прогон `16:22:47Z` → `16:36:43Z`
  (831 s, включая бэкап 47.6 s + `quick_check` 151.2 s и bounded-наблюдение 601 s);
  классификация журнала после окна — до `16:44Z`.
- **Авторизация:** независимое delta-ревью r1
  `plans/features/unified-reply/evidence/release-2.58.248/delta-review-r1.md`,
  sha256 `b8b3f2aa11984fb959e4c7482d06b0ea681ec5f67a589282de078fad85e7656e`
  (сверено на месте, совпало) = **APPROVED_FOR_DEPLOY** на точном SHA
  `b01138b556572e55802755960cf4437eb3ff3b06` (tree `3b857f29eb4d0353ee3cb61da0d1292daf9c1656`),
  blocking findings 0, non-blocking N1–N5.
- **Итог:** **DEPLOY OK**, отката не было. Прод: `b01138b55`, версия **2.58.248**,
  identity `verified_deployed`, схема v48, DDL 0, миграций 0, новых флагов 0 (Settings 477),
  `requirements.txt` не менялся, `pip install` не выполнялся, prompt-канон не изменён.
- **Срезы:** (1) provenance ключевого слова + удаление всех механизмов принудительного текста
  (решает L1: ответ/тишина/реакция, 🗿 при настоящем обращении); (2) фантомное медиа-намерение
  (не-визуальные медиа больше не «media-dependent»); (3) привязка медиа-намерения
  (одно фото → одно намерение, чужие/бот-картинки не связываются); (4) guard пустого входа эмбеддингов.
- Ветка `release/p0-2.58.248` **не** мержена; release-worktree не затрагивался; других worktree
  и planning-файлов не касался (единственная запись — этот файл).

```json
{
  "release": "2.58.248",
  "slices": [
    {"id": "1", "rows": ["keyword-command provenance", "removal of every forced-text mechanism", "L1 decides reply/silent/react, moai for genuine address"],
     "files": ["handlers/direct_chat.py", "services/command_prefix.py", "services/direct_l1.py", "services/direct_chat_service.py", "services/agentic_events.py", "web/app.js"]},
    {"id": "2", "rows": ["media phantom intent: non-visual media is not media-dependent"],
     "files": ["services/direct_chat_service.py", "services/media_readiness.py", "services/mca_vision.py"]},
    {"id": "3", "rows": ["one photo -> one bound intent", "foreign and bot images do not bind"],
     "files": ["services/media_readiness.py", "services/mca_vision.py", "services/direct_chat_service.py"]},
    {"id": "4", "rows": ["empty-input embeddings guard"],
     "files": ["services/summary_memory.py"]}
  ],
  "deploy_mode": "code-only",
  "authorization": {
    "delta_review": "plans/features/unified-reply/evidence/release-2.58.248/delta-review-r1.md",
    "delta_review_sha256": "b8b3f2aa11984fb959e4c7482d06b0ea681ec5f67a589282de078fad85e7656e",
    "verdict": "APPROVED_FOR_DEPLOY",
    "reviewer_session": "ses_decadc194ffeznQhVPf68gyAJi",
    "blocking_findings": 0,
    "nonblocking": ["N1", "N2", "N3", "N4", "N5"]
  },
  "deployed": {
    "sha": "b01138b556572e55802755960cf4437eb3ff3b06",
    "tree": "3b857f29eb4d0353ee3cb61da0d1292daf9c1656",
    "version": "2.58.248",
    "release_branch": "release/p0-2.58.248",
    "origin_release_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
    "origin_matches_target": true,
    "checkout_mode": "detached",
    "dirty_tracked": 0,
    "untracked": 0,
    "code_candidate": "c3887d0cbcb9648638a7db1dae41309676d64aef",
    "tip_above_candidate_is_plans_only": true,
    "base_rollback_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
    "base_tree": "ecea51d7ee698f91e380ea08177e27e2df1243fe",
    "base_version": "2.58.247",
    "base_is_ancestor": true,
    "base_present_on_host": true,
    "commits_above_base": 12,
    "delta": {"files": 68, "insertions": 2745, "deletions": 274,
              "requirements_changed_files": 0,
              "requirements_blob_base": "ab4867a77b788769c4da15be125c457eae0a4b81",
              "requirements_blob_target": "ab4867a77b788769c4da15be125c457eae0a4b81",
              "requirements_sha256_on_disk": "5fe5d8158b42423b6281c597b467008adea402bd437f6957f18e4fba13f5deef",
              "migrations_changed_files": 0,
              "migrations_dir_files_on_disk": 0,
              "config_files": ["config/settings.py"],
              "settings_numstat": "1/1 (только строка APP_VERSION)",
              "prompt_files_changed": 0,
              "llm_client_or_embedding_control_plane_changed": 0,
              "new_flags": 0},
    "manifest": {
      "path": "/var/www/admin_bot/.deploy/release.json",
      "sha256": "bb739137a6012c56f44ce7f0caa403fc4b47cf28c3faa5be709acaf5813f973e",
      "content": {"deployed_at": "2026-11-25T16:26:29.203773Z",
                  "deployed_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
                  "deployer": "devops-2.58.248",
                  "dirty_tracked": false,
                  "effect": "deploy",
                  "previous_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
                  "previous_version": "2.58.247",
                  "schema": 1,
                  "version": "2.58.248"},
      "mode": "644 adminbot:adminbot"
    },
    "restart_at": "2026-11-25T16:26:33Z",
    "main_pid": 157297
  },
  "health": {
    "local": "{\"status\":\"ok\",\"version\":\"2.58.248\"}|200",
    "public": "{\"status\":\"ok\",\"version\":\"2.58.248\"}|200",
    "public_recheck_local_side": "{\"status\":\"ok\",\"version\":\"2.58.248\"}|200",
    "api_health": "{\"status\":\"ok\"}|200",
    "api_status": "401 {\"detail\":\"missing init data\"} (auth-gated, route exists)",
    "health_up_after_restart_s": 7,
    "recheck_after_observation_window": "local+public 2.58.248|200 at 16:36:43Z"
  },
  "service": {
    "active": "active", "sub_state": "running", "result": "success",
    "exec_main_status": 0, "nrestarts": 0, "main_pid": 157297,
    "exec_main_start": "2026-11-25T16:26:33Z",
    "cgroup_procs": 1,
    "ps_row": "157297 1 11:10 /var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py",
    "interpreter": "venv/bin/python (Python 3.12.3)"
  },
  "identity": {
    "code": "verified_deployed", "reason": "",
    "deployed_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
    "checkout_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
    "dirty": false, "conflict": [],
    "version_provenance": {"runtime": "2.58.248", "manifest": "2.58.248", "consistent": true},
    "local_source_verification": "verified_deployed",
    "effect": "deploy",
    "previous_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
    "previous_version": "2.58.247",
    "deployed_at": "2026-11-25T16:26:29.203773Z",
    "process_started_at": "2026-11-25T16:26:33Z",
    "deployed_before_start": true,
    "sources": ["release_manifest", "git_head", "git_cli", "runtime_app_version", "process_start"],
    "upstream_head": "null / reason=no_remote_ref (detached checkout, штатно)",
    "artifact": {"kind": "git_checkout", "release_branch": null, "schema_version": null}
  },
  "schema": {
    "user_version": 48,
    "user_tables": 130,
    "schema_migrations": 37,
    "ddl_objects": 325,
    "ddl_sha16_pre_live": "58b22f7a9fd10935",
    "ddl_sha16_pre_backup": "58b22f7a9fd10935",
    "ddl_sha16_post_live": "58b22f7a9fd10935",
    "equal_pre_backup_post": true,
    "ddl": 0, "migrations": 0, "new_flags": 0,
    "settings_fields_pre": 477, "settings_fields_post": 477,
    "backup_quick_check": "ok (151.2 s)",
    "ddl_method": "sha256(join('\\n', 'type|name|tbl_name|sql' по sqlite_master ORDER BY type,name))[:16]",
    "ddl_value_note": "значение не сравнимо с числом из evidence 2.58.247 (a3c233f0d3769adb) при том же количестве объектов 325; DDL 0 доказан равенством pre/backup/post в этом прогоне и git-диффом (0 файлов миграций, services/database.py не менялся)"
  },
  "prompt_effective_state": {
    "l1_block": "direct.base.l1_planner",
    "pre_deploy": {"factory_fp": "10efa51a8dae", "factory_const": "10efa51a8dae", "seal": {},
                    "l1_factory": "fac:ce6931304b24(l1-planner-final-goal)",
                    "l1_effective": {"source": "default", "revision": "act:ce6931304b24",
                                     "sha12": "ce6931304b24", "len": 21605,
                                     "differs_from_factory": false, "withheld": false,
                                     "provenance_reason": ""}},
    "post_deploy": {"factory_fp": "10efa51a8dae", "factory_const": "10efa51a8dae", "seal": {},
                     "l1_factory": "fac:ce6931304b24(l1-planner-final-goal)",
                     "l1_effective": {"source": "default", "revision": "act:ce6931304b24",
                                      "sha12": "ce6931304b24", "len": 21605,
                                      "differs_from_factory": false, "withheld": false,
                                      "provenance_reason": ""}},
    "pre_equals_post": true,
    "equals_2_58_247_runtime_record": true,
    "owner_custom_prompt_state": "persisted-переопределения нет (source=default, withheld=false); ничего не перезаписано и не сброшено",
    "canon_changed_by_this_release": false,
    "integrity_reject_lines": 0
  },
  "served_bundle": {
    "index_http": 200, "app_js_http": 200,
    "app_js_served_sha256": "a4422f77833c8d753ba6157ada5031daa8597f3343c535956d7afb426d5c95e9",
    "app_js_disk_sha256": "a4422f77833c8d753ba6157ada5031daa8597f3343c535956d7afb426d5c95e9",
    "app_js_served_equals_disk": true,
    "app_js_bytes": 2709099,
    "app_js_keyword_dict_lines": 2,
    "index_served_bytes": 1533296,
    "index_disk_bytes": 1533422,
    "index_served_pins_2_58_248": 18,
    "index_served_pins_2_58_247": 0,
    "index_served_placeholders": 0,
    "served_version_tokens": 18,
    "served_old_tokens": 0
  },
  "served_code_checks": {
    "own_message_text_in_command_prefix": 1,
    "command_prefix_attr_hits": 4,
    "trigger_type_in_direct_chat_service_lines": 50,
    "trigger_type_in_handler_lines": 6,
    "extract_image_assets_in_direct_chat_service": 3,
    "extract_image_assets_context": "services/direct_chat_service.py:15440-15441 (own_media / reply_media в _prepare_turn_media_evidence)",
    "TRIGGER_FORCE_KEYWORD_in_services_and_handlers": 0,
    "hasattr_direct_l1_FORCE_LINE": false,
    "hasattr_direct_l1_TRIGGER_KEYWORD": false,
    "embed_empty_guard_lines": 1,
    "embed_empty_guard_context": "services/summary_memory.py:3403-3415 (P0-EMBED-EMPTY, 'embed skipped | reason=empty_input')",
    "link_pending_intent_for_message": 1,
    "link_pending_intent_for_message_callers_in_mca_vision": 2,
    "same_author_helper_hits": 4,
    "is_media_dependent_definition": 1
  },
  "embedding_state": {
    "settings_model": "gemini-embedding-001",
    "settings_dim": 3072,
    "generations_total": 4,
    "active_generation": {"generation_id": 2, "index_name": "graph_facts_vec", "status": "active",
                          "provider": "generativelanguage.googleapis.com",
                          "model": "gemini-embedding-001", "dims": 3072,
                          "config_revision": "adopt1:e540d4ad890e121d:a93485483697c3c3:12:1.000000:1.000000:1.0000:1792734815"},
    "model_swap_rows": 0,
    "journal_model_swap_lines": 0,
    "rebuild_processes": 0,
    "generations_identical_pre_post": true,
    "untouched": true
  },
  "bounded_live_observations": {
    "window": "2026-11-25T16:26:33Z .. 16:36:43Z (601 s, 10 тиков)",
    "journal_lines": 743,
    "llm_http_400": 0,
    "embedding_cooldown_s_60": 0,
    "embed_empty_input_log_lines": 0,
    "journal_priority_err": 0,
    "journal_priority_histogram": {"6": 833, "5": 1},
    "text_error_lines": 2,
    "text_error_classes": {"services.anticliche_worker": 2},
    "traceback": {"count": 1, "at": "2026-11-25T16:36:03Z", "owner": "services.initiative_observer (WARNING + traceback)",
                  "class": "services.llm_client.LLMBadResponseError: no final text | kind=truncated_reasoning | finish_reason=length",
                  "status": "известный pre-existing класс; services/initiative_observer.py и services/llm_client.py этим релизом не изменялись (0 файлов в диффе)"},
    "critical": 0,
    "live_traffic": {
      "smart_messages_total": {"pre": 2115353, "post": 2115399},
      "rows_with_timestamp_after_restart": 31,
      "empty_text_messages_since_restart": 0,
      "new_mca_intents_since_restart": 0,
      "note": "трафик был (31 сообщение), новых vision-намерений нет — фантомных намерений не появилось"
    },
    "targeted_signal_exercised": false,
    "limitation": "живое пересланное медиа без текста (объект этого релиза) в окне не приходило: 0 сообщений с пустым текстом, 0 'LLM HTTP 400', 0 'cooldown_s=60'. Отсутствие сигнала подтверждено байтами выложенного кода и guard'ом, но не живым воспроизведением; повторять генерацию трафика искусственно запрещено (read-only наблюдение)."
  },
  "journal": {
    "since_restart_total_lines": 833,
    "text_error_total": 2,
    "text_error_classes": {"services.anticliche_worker": 2},
    "error_timestamps": ["2026-11-25T16:31:37Z"],
    "anticliche_7d_baseline_lines": 243,
    "traceback_known_class": "initiative_observer / llm_client LLMBadResponseError truncated_reasoning",
    "new_error_classes": 0,
    "secrets_hits": 0
  },
  "secrets": {
    "journal": {"sk": 0, "google_key": 0, "telegram_bot_token": 0, "ghp": 0},
    "served_app_js": 0,
    "manifest": 0,
    "patterns": ["sk-[A-Za-z0-9]{20,}", "AIza[0-9A-Za-z_-]{30,}", "ghp_[A-Za-z0-9]{30,}", "<bot_id>:AA[A-Za-z0-9_-]{30,}"],
    "env_file": "git status чистый (0), .env не в диффе и не изменялся деплоем"
  },
  "backup": {
    "path": "backups/predeploy-258248-20261125T162252Z.db",
    "bytes": 6283431936,
    "sha256": "b1b7faef30e2bdc14affb71da55f85d2c4653d58be1c8fa1a77f35f7024e5f14",
    "quick_check": "ok",
    "user_version": 48, "tables": 130, "schema_migrations": 37,
    "ddl_objects": 325, "ddl_sha16": "58b22f7a9fd10935",
    "ddl_equals_live_predeploy": true,
    "mode": "600 adminbot:adminbot",
    "create_elapsed_s": 47.6,
    "meta_elapsed_s": 151.2,
    "method": "sqlite3 Connection.backup(pages=4096) из mode=ro"
  },
  "disk": {
    "avail_before_bytes": 51194351616,
    "audit_before": {"total_bytes": 24350863207, "db_backup": {"count": 1, "bytes": 5704790016},
                     "deploy_backup": {"count": 3, "bytes": 18637783040}},
    "cleanup_dry_run": "candidates=1 bytes=6143778816 (predeploy-258246-20261125T071031Z.db, deploy_keep_newest_2)",
    "cleanup_applied": {"deleted": 1, "bytes_freed": 6143811584, "skipped": 0, "errors": 0},
    "deploy_pool_keep": 2,
    "deploy_pool_remaining": ["predeploy-258247-20261125T121627Z.db (6210572288)",
                              "predeploy-258248-20261125T162252Z.db (6283431936)"],
    "daily_retained": "local_database_20261125.db (5704790016)",
    "avail_after_cleanup_bytes": 51059847168,
    "avail_final_bytes": 51059662848,
    "db_bytes": 6284132352,
    "wal_bytes": 4198312,
    "shm_bytes": 32768,
    "own_temp_artifacts_after": 0,
    "own_processes_after": 0,
    "transient_unit_after": "inactive/collected, list-units ops-258248* = 0"
  },
  "rollback": {
    "executed": false, "needed": false,
    "dry_run_rc": 0,
    "dry_run_manifest_hash_before": "bb739137a6012c56f44ce7f0caa403fc4b47cf28c3faa5be709acaf5813f973e",
    "dry_run_manifest_hash_after": "bb739137a6012c56f44ce7f0caa403fc4b47cf28c3faa5be709acaf5813f973e",
    "dry_run_semantics": "tools/release_manifest.py --effect rollback --dry-run принимает effect, возвращает rc 0 и НЕ пишет файл; в dry-run deployed_sha = текущий checkout (b01138b55), т.е. это проверка пути отката, а не симуляция цели",
    "command": "cd /var/www/admin_bot && git checkout --detach f2cb38c8412506261504b4000f7a7a53be143851 && venv/bin/python tools/release_manifest.py --effect rollback && systemctl restart admin_bot",
    "code_only_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
    "base_version": "2.58.247",
    "base_is_ancestor": true,
    "sha_present_on_host": true,
    "would_revert": "четыре продуктовых среза 2.58.248 (provenance ключевого слова и отсутствие forced-text, медиа-предикат, привязка медиа-намерения, guard пустого embed-входа) и 3-строчную подпись словаря в web/app.js",
    "would_not_revert": "DDL/схему (0), миграции (0), флаги (0), requirements (0), prompt-канон (этим релизом не менялся), пользовательские настройки, эмбеддинг-поколения и векторы (не тронуты)",
    "restore_backup_if_needed": "backups/predeploy-258248-20261125T162252Z.db sha256 b1b7faef30e2bdc14affb71da55f85d2c4653d58be1c8fa1a77f35f7024e5f14 (не требуется: DDL 0)"
  },
  "deviations": [
    "Recon-проба (16:18:40Z) запускала python-снимок системным python3 без зависимостей (ModuleNotFoundError: dotenv); pre-deploy baseline (схема/DDL/flags/prompt/embedding) снят в начале основного прогона 16:22:52Z на неизменённом checkout 2.58.247 — до бэкапа, checkout и записи manifest. Значения валидны как pre-state.",
    "Первая main-сессия: PowerShell-пайп в ssh добавлял CRLF, polling-цикл упал с bash syntax error уже ПОСЛЕ старта transient unit. Деплой не перезапускался и не дублировался: один run.log, один файл бэкапа, одна запись manifest (16:26:29Z). Наблюдение продолжено отдельным подключением по той же unit.",
    "SSH-логинов 6 (recon 16:18:40; main 16:22:47; мониторинг при отладке пайпа; ожидание завершения и сбор лога; классификация журнала; контроль приоритетов journald). Все — одиночные успешные входы по ключу, без ретраев auth, без параллельных сессий, интервалы > 1 мин; банов fail2ban не было, финальные входы успешны.",
    "ddl_sha16 (58b22f7a9fd10935) численно отличается от записи evidence 2.58.247 (a3c233f0d3769adb) при равном числе объектов 325; точная сериализация прошлого замера невоспроизводима, поэтому DDL 0 доказан равенством pre-live/pre-backup/post-live в одном методе и git-диффом (0 миграций, services/database.py не менялся).",
    "Rollback dry-run сообщает deployed_sha = текущий checkout и previous_sha = b01138b55 (effect=rollback); это подтверждает работоспособность пути отката и отсутствие записи, но не является симуляцией цели f2cb38c84 — откат по-прежнему требует git checkout базового SHA.",
    "SERVED_APPJS_KEYWORD_LINE=2: grep-шаблон совпадает и с `keyword`, и с `force_keyword` (одна и та же подпись) — ожидаемо, не дубль.",
    "app.js/initiative_observer/llm_client/anticliche не входят в дифф релиза (0 файлов), поэтому единственный traceback окна отнесён к известному pre-existing классу по владельцу и по неизменности его файлов."
  ],
  "deploy_verdict": "DEPLOY_OK"
}
```

## 1. Pre-flight и приёмка кандидата

| Шаг | Результат |
|---|---|
| pre-state (16:18:40Z recon, 16:22:52Z подтверждение) | `f2cb38c84` / 2.58.247, detached, dirty 0; unit `active/running`, `NRestarts=0`, MainPID 81584, старт `12:19:41Z`; `/healthz` ok 2.58.247 local+public; `cgroup_procs=1`; свободно 51 194 351 616 B |
| преддеплойный журнал | за 24 ч: `-p err` 0; `LLM HTTP 400` 11; `cooldown_s=60` 11 (ровно тот класс, который закрывает срез 4) |
| `git fetch --prune origin` (16:26:20Z) | rc 0; `origin/release/p0-2.58.248 = b01138b55`; tree `3b857f29e`; `merge-base --is-ancestor f2cb38c84 b01138b55` rc 0; 12 коммитов |
| delta | **68 файлов, +2745/−274**; `requirements.txt` blob `ab4867a77` база=цель, на диске `5fe5d815…deef`; `migrations/` 0 изменённых и 0 файлов на диске; `config/` — только `config/settings.py`, numstat `1/1` ⇒ новых флагов **0**; prompt-файлы 0; `llm_client.py`/`embedding_control_plane.py` 0 |
| backup | `predeploy-258248-20261125T162252Z.db` **6 283 431 936 B**, sha256 `b1b7faef…5f14`, `quick_check=ok` (151.2 s), uv 48, 130 таблиц, 37 миграций, 325 объектов, `ddl=58b22f7a9fd10935` == live ⇒ **DDL 0**; создание 47.6 s; `600 adminbot:adminbot` |
| checkout | `git checkout --detach b01138b55` rc 0; HEAD/tree совпали (b01138b55 / 3b857f29e), dirty 0, `APP_VERSION=2.58.248`, `migrations/` пуст, `web/app.js` `a4422f77:2709099`; владелец восстановлен `chown -R adminbot:adminbot` |
| manifest | `release_manifest.py --effect deploy --deployer devops-2.58.248`: `deployed_at 16:26:29.203773Z`, `previous=f2cb38c84/2.58.247`, `dirty_tracked=false`, `effect=deploy`, `644 adminbot:adminbot`, sha256 `bb739137…973e` |
| restart | `systemctl restart admin_bot` rc 0; health `2.58.248` через **7 s**; старт процесса `16:26:33Z` |

## 2. Post-deploy: identity, service, schema, bundle

| Проверка | Результат |
|---|---|
| HTTP | `/healthz` local `2.58.248|200`, public `2.58.248|200`, `/api/health ok|200`, `/api/status` `401` (auth-gated, маршрут есть) |
| Identity (`collect_identity("/var/www/admin_bot", process_started_at="2026-11-25T16:26:33Z")`) | `verified_deployed`; `deployed_sha == checkout_sha == b01138b55`; `dirty=false`, `conflict=[]`; `version_provenance runtime=manifest=2.58.248 consistent=true`; `effect=deploy`, `previous=f2cb38c84/2.58.247`; `deployed_at 16:26:29.203Z` **<** `process_started_at 16:26:33Z` |
| Service | `active/running`, `Result=success`, `ExecMainStatus=0`, **`NRestarts=0`**, MainPID 157297, старт `16:26:33Z`, **1** процесс в cgroup (`157297 1 … bot.py`) |
| Schema/DDL | uv 48, 130 таблиц, 37 миграций, 325 объектов, `ddl_sha16=58b22f7a9fd10935` на pre-live / pre-backup / post-live ⇒ **DDL 0**, миграций 0; `Settings` 477 полей до и после; `requirements.txt` не менялся |
| Served bundle | `/web/` 200, `/web/app.js` 200; `app.js` served **==** disk (`a4422f77…95e9`, 2 709 099 B); index served 1 533 296 B = disk 1 533 422 B после 18 подстановок `__APP_VERSION__`; **18** пинов `?v=2.58.248`, `2.58.247` — 0, placeholder — 0 |

## 3. Наличие нового кода на сервере

| Маркер (grep по выложенному дереву) | Значение |
|---|---|
| `services/command_prefix.py` `own_message_text` | 1 |
| `services/command_prefix.py` `command_prefix` | 4 |
| `trigger_type` в `services/direct_chat_service.py` / `handlers/direct_chat.py` | 50 / 6 строк |
| `extract_image_assets` в `services/direct_chat_service.py` | 3 (`15440-15441`: `own_media`, `reply_media` в `_prepare_turn_media_evidence`) |
| `TRIGGER_FORCE_KEYWORD` в `services/`+`handlers/` | **0** |
| `hasattr(services.direct_l1, "FORCE_LINE")` / `"TRIGGER_KEYWORD"` | **False** / **False** |
| пустой embed-вход | `services/summary_memory.py:3403-3415`, лог `embed skipped | reason=empty_input` |
| `link_pending_intent_for_message` / вызовы в `mca_vision` | 1 / 2 |
| `_same_author` / `is_media_dependent` | 4 / 1 |
| `web/app.js` словарь | `keyword` и `force_keyword` → «обращение ключевым словом» |

## 4. Prompt effective state (должен остаться как в 2.58.247)

```
factory_set_fingerprint = 10efa51a8dae   FACTORY_SET_SHA256_12 = 10efa51a8dae   seal_integrity = {}
L1 factory   = fac:ce6931304b24(l1-planner-final-goal), 21605 символов
L1 effective = source=default, act:ce6931304b24, sha12 ce6931304b24, 21605,
               differs_from_factory=false, withheld=false, provenance_reason=''
```

- Значения **идентичны до и после** выкладки и совпадают с runtime-записью 2.58.247
  (`deploy-2.58.247.md`, §3) ⇒ канон этим релизом не изменён.
- Персистентного/кастомного переопределения владельца нет (`source=default`, `withheld=false`);
  ничего не перезаписано и не сброшено. `integrity_reject` — 0.

## 5. Bounded live observation (read-only, 601 s)

Окно `16:26:33Z .. 16:36:43Z`, 743 строки журнала:

| Метрика | Значение |
|---|---|
| `LLM HTTP 400` (embeddings) | **0** |
| `cooldown_s=60` | **0** |
| `embed skipped | reason=empty_input` | 0 (пустых embed-запросов не возникало) |
| `model_swap:` в журнале / строк `model_swap` в БД / процессов rebuild | 0 / 0 / 0 |
| journald приоритет `err` | **0** (гистограмма: info 833, notice 1) |
| текстовые `ERROR`/`CRITICAL` | 2, оба `services.anticliche_worker` (16:31:37Z, известный класс; 7-дневный baseline класса — 243 строки) |
| traceback | 1: `16:36:03Z`, `services.initiative_observer` (WARNING) → `LLMBadResponseError: no final text | kind=truncated_reasoning`; файлы `initiative_observer.py`/`llm_client.py` релизом не менялись |
| живой трафик | `smart_messages` 2 115 353 → 2 115 399; 31 строка с `timestamp` после рестарта; **0** сообщений с пустым текстом; новых `mca_intents` — 0 |

**Честно:** целевой сигнал (пересланное медиа без текста) в окне **не возникал** — ни `LLM HTTP 400`,
ни `cooldown_s=60` не появились, но и повода не было. Отсутствие пустых embed-запросов и фантомных
намерений подтверждено байтами выложенного кода (guard + предикат) и отсутствием новых vision-намерений,
а не живым воспроизведением; искусственно генерировать трафик в проде запрещено.

## 6. Бэкап, диск, гигиена

- Бэкап: **6 283 431 936 B**, sha256 `b1b7faef30e2bdc14affb71da55f85d2c4653d58be1c8fa1a77f35f7024e5f14`,
  `quick_check=ok`, `600 adminbot:adminbot`.
- Диск: до очистки `disk audit` — total 24 350 863 207 B (22.7 GiB), deploy-пул 3 × 18 637 783 040 B.
  Dry-run: 1 кандидат; `--apply`: deleted 1, freed **6 143 811 584 B**, errors 0 ⇒ **keep=2**
  (`258247`, `258248`), daily `local_database_20261125.db` сохранён.
- После: свободно **51 059 847 168 B** (финально 51 059 662 848 B), БД 6 284 132 352 B, WAL 4 198 312 B, shm 32 768 B.
- Свои артефакты: `/root/ops-258248` удалён, `/tmp/served_*` удалены, transient unit `ops-258248` — inactive/collected,
  `list-units 'ops-258248*'` = 0, процессов деплоя — 0, `git status --porcelain` на проде — 0.

## 7. Rollback

```bash
cd /var/www/admin_bot
git checkout --detach f2cb38c8412506261504b4000f7a7a53be143851   # 2.58.247
venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

- `--effect rollback --dry-run` → **rc 0**, manifest не изменён (sha256 до == после == `bb739137…973e`).
  Dry-run честно показывает `deployed_sha = b01138b55` (текущий checkout) — это проверка пути отката,
  а не симуляция цели; цель `f2cb38c84` присутствует на хосте и является предком.
- Откат **только кода**: DDL 0, миграций 0, флагов 0, `requirements.txt` не менялся ⇒ схема v48 совместима.
- Откат вернёт 4 срезa и 3-строчную подпись словаря `web/app.js`; **не** затронет схему, данные,
  пользовательские настройки, prompt-канон (он этим релизом не менялся) и эмбеддинг-поколения/векторы.
- Бэкап для восстановления (не требуется): `backups/predeploy-258248-20261125T162252Z.db`, sha256 `b1b7faef…5f14`.

## 8. Что осталось непроверенным

- Живой сценарий «пересланное медиа без текста» / «свой текст с „бот“» / «silent L1 → 🗿»
  в окне не возникал (0 сообщений с пустым текстом). Это поведенческая проверка на реальном
  трафике владельца; она не блокирует релиз и не требует действий владельца как QA — при появлении
  такого сообщения сигнал будет виден в журнале (`LLM HTTP 400`, `cooldown_s=60`) и в `mca_intents`.
- Визуальный рендер Mini App не проверялся: изменение — аддитивная подпись словаря, served `app.js`
  побайтово равен проверенному в ревью файлу.
- Значение `ddl_sha16` не сравнимо с прошлым релизом численно (см. deviations), равенство внутри
  прогона и git-дифф дают DDL 0.

## 9. Точные команды

```powershell
# recon (одно подключение)
Get-Content -Raw recon.sh | ssh -i "$env:USERPROFILE\.ssh\adminbot_vps" root@192.255.209.205 "base64 -d | bash"
# main run: upload gzip+base64, затем transient unit (переживает обрыв SSH)
ssh ... "echo <b64> | base64 -d | gunzip > /root/ops-258248/deploy.sh && sha256sum … &&
  systemd-run --unit=ops-258248 --collect --property=RuntimeMaxSec=3000 --property=WorkingDirectory=/var/www/admin_bot
    --property=Environment=HOME=/root --property=StandardOutput=append:/root/ops-258248/run.log /bin/bash /root/ops-258248/deploy.sh"
# сбор лога и очистка
ssh ... "cat /root/ops-258248/run.log; gzip -c /root/ops-258248/run.log | base64 -w0; rm -rf /root/ops-258248"
```

Внутри `deploy.sh` (порядок и тайминги, все rc=0): pre-снимок → бэкап (`Connection.backup`) → meta+`quick_check` →
`git fetch`/сверка SHA+tree+ancestry → `git checkout --detach b01138b55` → `release_manifest.py --effect deploy` →
`systemctl restart admin_bot` → health/identity/service/schema/prompt/embedding/bundle/markers/secrets →
rollback dry-run → `disk audit` + `cleanup --apply` → наблюдение 601 s → финальные health/counts → удаление temp.
`DONE_RC_OK`, `TOTAL_ELAPSED_S 831`.
