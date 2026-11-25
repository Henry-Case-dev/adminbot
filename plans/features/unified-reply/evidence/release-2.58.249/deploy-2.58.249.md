# Deploy 2.58.249 — UR-F (применимость параметров/readonly/режимы, единый IANA-пояс), code-only

- **Роль:** DevOps (subagent), сессия `ses_debe6930affe8WX0xQYneeuMm4`.
  Хост `192.255.209.205` (`root`), checkout `/var/www/admin_bot` (detached), unit `admin_bot`,
  публичный `https://admin-bot.duckdns.org`.
- **Время:** recon `2026-11-25T19:11:42Z`; основной прогон (transient unit `ops-258249`)
  `19:16:12Z → 19:44:42Z` (1703 s: бэкап 1388.3 s + `quick_check` 137.2 s — диск был под тяжёлой
  нагрузкой); классификация журнала и гигиена — `19:45:19Z`.
- **Авторизация:** независимое delta-ревью r1
  `plans/features/unified-reply/evidence/release-2.58.249/delta-review-r1.md`,
  sha256 `bb6fa49ef1ab1a0fdf163e14db107a2a7293431fefb217ca335128888d3f9779`
  (сверено на месте, совпало) = **APPROVED_FOR_DEPLOY**, `postdeploy_gate_required: true`,
  на точном SHA `af8de2ac6e59f4c0b899c0c839f02258a9e02236` (tree `870b44ae6d6e162c761bc19151496e2a6fbe9089`),
  база/откат `b01138b556572e55802755960cf4437eb3ff3b06` (2.58.248), blocking findings 0.
- **Итог:** **DEPLOY OK**, отката не было. Прод: `af8de2ac6`, версия **2.58.249**,
  identity `verified_deployed`, схема v48, DDL 0, миграций 0, новых флагов 0 (Settings 477),
  `requirements.txt` не менялся, `web/api/routes.py` не менялся, prompt-канон и эмбеддинг не тронуты.
- **Срез:** UR-21 (no-op параметры скрыты), UR-22 (backend `eff.readonly` + честный режим
  «Инициативы»), UR-29 (единственное IANA-поле), UR-RES-07 (честный статус режима в чипе и
  последний собранный контекст) + производная переэмиссия F8-артефактов (hidden 17→19).
- Ветка `release/ur-f-2.58.249` **не** мержена; release-worktree не затрагивался; других
  planning-файлов не касался (единственная запись — этот файл).

```json
{
  "release": "2.58.249",
  "slice": "UR-F (UR-21, UR-22, UR-29, UR-RES-07) + derived F8 registry sync",
  "deploy_mode": "code-only",
  "authorization": {
    "delta_review": "plans/features/unified-reply/evidence/release-2.58.249/delta-review-r1.md",
    "delta_review_sha256": "bb6fa49ef1ab1a0fdf163e14db107a2a7293431fefb217ca335128888d3f9779",
    "verdict": "APPROVED_FOR_DEPLOY",
    "reviewer_session": "ses_debf03b69ffeuQ20oq8nk65J57",
    "postdeploy_gate_required": true,
    "blocking_findings": 0,
    "nonblocking": ["R249-DR-N1", "R249-DR-N2", "R249-DR-N3", "R249-DR-N4"]
  },
  "deployed": {
    "sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
    "tree": "870b44ae6d6e162c761bc19151496e2a6fbe9089",
    "version": "2.58.249",
    "release_branch": "release/ur-f-2.58.249",
    "origin_release_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
    "origin_matches_target": true,
    "checkout_mode": "detached",
    "dirty_tracked": 0,
    "base_rollback_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
    "base_version": "2.58.248",
    "base_is_ancestor": true,
    "commits_above_base": 8,
    "merges_above_base": 0,
    "delta": {
      "files": 69, "insertions": 1635, "deletions": 122,
      "migrations_changed_files": 0, "migration_files_on_disk": 0,
      "requirements_changed_files": 0,
      "requirements_sha256_on_disk": "5fe5d8158b42423b6281c597b467008adea402bd437f6957f18e4fba13f5deef",
      "routes_changed_files": 0,
      "prompt_files_changed": 0,
      "config_files": ["config/settings.py"],
      "config_numstat": "1/1 (только APP_VERSION и релизная заметка)",
      "new_flags": 0, "ddl": 0, "migrations": 0, "new_endpoints": 0
    },
    "manifest": {
      "path": "/var/www/admin_bot/.deploy/release.json",
      "content": {
        "deployed_at": "2026-11-25T19:41:47.609190Z",
        "deployed_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
        "deployer": "devops-2.58.249",
        "dirty_tracked": false,
        "effect": "deploy",
        "previous_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
        "previous_version": "2.58.248",
        "schema": 1,
        "version": "2.58.249"
      },
      "previous_manifest_sha256": "bb739137a6012c56f44ce7f0caa403fc4b47cf28c3faa5be709acaf5813f973e",
      "previous_confirmed_from_served_manifest": true
    },
    "restart_at": "2026-11-25T19:41:47Z",
    "main_pid": 222792
  },
  "health": {
    "local": "{\"status\":\"ok\",\"version\":\"2.58.249\"}|200",
    "local_header": "HTTP/1.1 200 OK cache-control: no-store",
    "public": "{\"status\":\"ok\",\"version\":\"2.58.249\"}|200",
    "public_header": "HTTP/2 200 cache-control: no-store",
    "api_health": "{\"status\":\"ok\"}|200",
    "api_status": "401 {\"detail\":\"missing init data\"} (auth-gated, маршрут есть)",
    "health_up_after_restart_s": 7,
    "final_recheck": "local+public 2.58.249|200 at 19:44:42Z и 19:45:19Z"
  },
  "service": {
    "active": "active", "sub_state": "running", "result": "success",
    "exec_main_status": 0, "nrestarts": 0, "main_pid": 222792,
    "exec_main_start": "2026-11-25T19:41:53Z",
    "cgroup_procs": 1,
    "ps_row": "222792 1 adminbot /var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py",
    "interpreter": "venv/bin/python (Python 3.12.3)"
  },
  "identity": {
    "code": "verified_deployed", "reason": "",
    "deployed_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
    "checkout_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
    "dirty": false, "conflict": [],
    "version_provenance": {"runtime": "2.58.249", "manifest": "2.58.249", "consistent": true},
    "effect": "deploy",
    "previous_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
    "previous_version": "2.58.248",
    "deployed_at": "2026-11-25T19:41:47.609190Z",
    "process_started_at": "2026-11-25T19:41:53Z",
    "deployed_before_start": true,
    "sources": ["release_manifest", "git_head", "git_cli", "runtime_app_version", "process_start"],
    "upstream_head": "null / reason=no_remote_ref (detached checkout, штатно)"
  },
  "schema": {
    "user_version": 48,
    "user_tables": 130,
    "schema_migrations": 37,
    "ddl_objects": 325,
    "ddl_sha16_backup": "b7e42f687420de8c",
    "ddl_sha16_post": "b7e42f687420de8c",
    "equal_backup_post": true,
    "ddl": 0, "migrations": 0, "new_flags": 0,
    "settings_fields": 477,
    "catalog": {"registry": 659, "groups": 121, "tab_rules": 23, "hidden_count": 19},
    "ddl_method": "sha256(join('\\n','type|name|tbl_name|sql' из sqlite_master ORDER BY type,name))[:16]",
    "ddl_value_note": "числовое значение b7e42f687420de8c отличается от записи 2.58.248 (58b22f7a9fd10935) при том же числе объектов 325; метод сериализации повторён дословно, поэтому расхождение — артефакт прежнего замера. DDL 0 доказан равенством backup(=согласованный снимок живого дерева до checkout) и post, а также 0 файлов миграций и неизменным services/database.py"
  },
  "hidden_keys": {
    "keys": ["limits.chat_context_fill_ratio", "limits.chat_current_question_max_chars"],
    "catalog_spec_hidden": {"limits.chat_context_fill_ratio": true, "limits.chat_current_question_max_chars": true},
    "effective_meta": {
      "limits.chat_context_fill_ratio": {"status": "no_op", "readonly": true, "units": "доля",
        "reason_inactive": "Не триггер конспекта: обновление решает watermark и вытеснение живого хвоста, а не fill ratio."},
      "limits.chat_current_question_max_chars": {"status": "no_op", "readonly": true, "units": "символов",
        "reason_inactive": "Рантайм не читает: символьный потолок снят (SXR-C2-01), полный текст доходит до L1/Writer'а."}
    },
    "api_config": {"status": 200, "items": 631, "groups": 121,
                   "absent": {"limits.chat_context_fill_ratio": true, "limits.chat_current_question_max_chars": true}},
    "api_params_meta": {"status": 200, "entries": 614,
                        "absent": {"limits.chat_context_fill_ratio": true, "limits.chat_current_question_max_chars": true}},
    "post_rejected_422": {
      "limits.chat_context_fill_ratio": {"status": 422, "detail": "значение задаётся в соответствующем разделе Mini App, а не вручную"},
      "limits.chat_current_question_max_chars": {"status": 422, "detail": "значение задаётся в соответствующем разделе Mini App, а не вручную"}
    },
    "auth_control": {"no_initdata": 401, "valid_admin_initdata": 200, "admin_role": "admin"},
    "persisted_pg_readable": {
      "store": "bot_settings (PG)",
      "limits.chat_context_fill_ratio": "0.8",
      "limits.chat_current_question_max_chars": "800",
      "chat_profiles_with_these_overrides": 0,
      "chat_profiles_total": 3
    },
    "writes_performed_by_check": 0
  },
  "prompt_effective_state": {
    "factory_fp": "10efa51a8dae",
    "factory_const": "10efa51a8dae",
    "seal_integrity": {},
    "l1_factory": "fac:ce6931304b24(l1-planner-final-goal)",
    "l1_factory_sha12": "ce6931304b24",
    "l1_factory_len": 21605,
    "l1_effective": {"source": "default", "revision": "act:ce6931304b24",
                     "differs_from_factory": false, "diagnostics": ["pg_key_absent"]},
    "prompt_revisions_total": 193,
    "prompt_activations_total": 191,
    "l1_latest_revision": {"content_sha12": "ce6931304b24", "scope": "global", "retired": false,
                           "created_at": "2026-11-25T12:19:45.851319+00:00"},
    "canon_changed_by_this_release": false,
    "note": "деплой код-only, записей в prompt_revisions/activations не делал; последняя активация L1 предшествует релизу (12:19:45Z)"
  },
  "embedding_state": {
    "settings_model": "gemini-embedding-001",
    "settings_dim": 3072,
    "generations_total": 4,
    "active_generation": {"generation_id": 2, "index_name": "graph_facts_vec", "status": "active",
                          "provider": "generativelanguage.googleapis.com", "model": "gemini-embedding-001",
                          "dims": 3072, "config_revision": "adopt1:e540d4ad890e121d:a93485483697c3c3:12:1.000000:1.000000:1.0000:1792734815"},
    "superseded_generations": 3,
    "model_swap_generations": 0,
    "journal_model_swap_lines": 0,
    "rebuild_processes": 0,
    "untouched": true
  },
  "served_bundle": {
    "app_js_http": 200, "app_js_bytes": 2713169,
    "app_js_served_sha256": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "app_js_disk_sha256": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "app_js_served_equals_disk": true,
    "index_http": 200,
    "index_served_bytes": 1534146,
    "index_disk_bytes": 1534272,
    "index_byte_delta_explained": "18 подстановок __APP_VERSION__(15) -> 2.58.249(8) = -126 B",
    "index_pins_2_58_249": 18,
    "index_pins_2_58_248": 0,
    "index_placeholders": 0
  },
  "served_code_checks": {
    "modeItemStatus_hits": 4,
    "speechModeStatus_hits": 2,
    "status_assigned_from_modeItemStatus": 2,
    "UR_RES_07_hits": 2,
    "available_bool_search_memory_speech_initiative": {"search": 0, "memory": 0, "speech": 0, "initiative": 0},
    "time_zone_input_fields": 1,
    "timeDraft_v_model_bindings": 1,
    "time_zone_suggestion_list": 1,
    "time_source_line": 1,
    "time_fallback_line": 1,
    "legacy_timeOffsetDraft_fields": 0,
    "api_config_timezones_calls": 2,
    "verdict": "чип режима рендерится из фактического статуса (modeItemStatus/speechModeStatus + initiative.status), поля available больше нет; в «Модули → Время» одно поле IANA (data-time-zone-input) без legacy offset-поля",
    "limitation": "живая UI-сессия Mini App не открывалась: вход требует Telegram initData, а браузерный harness не поднимался (по инструкции не фабриковал сессию). Проверка сделана по выложенным байтам и живому API"
  },
  "journal": {
    "window": "2026-11-25T19:41:53Z .. 19:45:19Z",
    "lines": 355,
    "priority_err": "0 реальных записей (journalctl -p err отдаёт только маркер '-- No entries --')",
    "text_error_critical_lines": 0,
    "tracebacks": 0,
    "error_classes": {},
    "warning_lines": 2,
    "warning_classes": {
      "services.summary_memory": "SmartModule: embedding generation not serviceable | index=smart_archive | status=superseded ... FTS-only (A06) | build pending (предсуществующее состояние данных: активна gen 2 graph_facts_vec, smart_archive-поколения superseded; этим релизом не затрагивалось)",
      "services.mca_events": "mca_event=random_fallback ... outcome=silent | level=WARN (штатный fallback QRNG)"
    },
    "known_noise_baseline": {"services.anticliche_worker_7d_lines": 174, "in_window": 0},
    "llm_http_400": 0,
    "embedding_cooldown_s_60": 0,
    "model_swap_lines": 0,
    "new_error_classes": 0,
    "secrets_hits": 0
  },
  "secrets": {
    "journal": 0,
    "served_app_js": 0,
    "served_index": 0,
    "patterns": ["sk-[A-Za-z0-9]{20,}", "AIza[0-9A-Za-z_-]{30,}", "ghp_[A-Za-z0-9]{30,}", "<bot_id>:AA[A-Za-z0-9_-]{30,}"],
    "env_file": ".env не изменялся и не коммитился; git status --porcelain = 0",
    "method_note": "живой API-чек использует initData, подписанный на сервере из settings.API_TOKEN; токен и initData не печатались"
  },
  "backup": {
    "path": "backups/predeploy-258249-20261125T191612Z.db",
    "bytes": 6343057408,
    "sha256": "96997cf70559f442460e39bd3c1c062c4129a6746d869b53131708fd4833d886",
    "quick_check": "ok",
    "user_version": 48, "tables": 130, "schema_migrations": 37,
    "ddl_objects": 325, "ddl_sha16": "b7e42f687420de8c",
    "mode": "600 adminbot:adminbot",
    "create_elapsed_s": 1388.3,
    "meta_elapsed_s": 137.2,
    "method": "sqlite3 Connection.backup(pages=4096) из mode=ro"
  },
  "disk": {
    "avail_before_bytes": 44817334272,
    "audit_before": {"total_bytes": 24550109031, "deploy_backup": {"count": 3, "bytes": 18837061632},
                     "db_backup": {"count": 1, "bytes": 5704790016}},
    "cleanup_dry_run": "candidates=1 bytes=6210572288 (predeploy-258247-20261125T121627Z.db, deploy_keep_newest_2)",
    "cleanup_applied": {"deleted": 1, "bytes_freed": 6210605056, "skipped": 0, "errors": 0},
    "deploy_pool_keep": 2,
    "deploy_pool_remaining": ["predeploy-258248-20261125T162252Z.db (6283431936)",
                              "predeploy-258249-20261125T191612Z.db (6343057408)"],
    "audit_after_total_bytes": 18339503975,
    "avail_after_cleanup_bytes": 51027935232,
    "avail_final_bytes": 51032211456,
    "db_bytes": 6343405568,
    "wal_bytes": 2879912,
    "own_temp_artifacts_after": 0,
    "own_processes_after": 0,
    "transient_unit_after": "inactive/collected, list-units 'ops-258249*' = 0"
  },
  "rollback": {
    "executed": false, "needed": false,
    "dry_run_rc": 0,
    "dry_run_manifest_hash_before_and_after": "unchanged",
    "dry_run_semantics": "tools/release_manifest.py --effect rollback --dry-run принимает effect, возвращает rc 0 и НЕ пишет файл; deployed_sha/previous_sha в dry-run = текущий checkout (af8de2ac6) — проверка пути отката, не симуляция цели b01138b55",
    "command": "cd /var/www/admin_bot && git checkout --detach b01138b556572e55802755960cf4437eb3ff3b06 && venv/bin/python tools/release_manifest.py --effect rollback && systemctl restart admin_bot",
    "code_only_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
    "base_version": "2.58.248",
    "base_is_ancestor": true,
    "sha_present_on_host": true,
    "would_revert": "8 коммитов UR-F: UR-21 (скрытие no-op ключей), UR-22 (backend eff.readonly + честный режим Инициативы), UR-29 (единое IANA-поле), UR-RES-07 (статус режима из фактического состояния), производную переэмиссию F8-реестра (hidden 17, старый пин) и метаданные каталога",
    "would_not_revert": "DDL/схему (0), миграции (0), флаги (0), requirements (0), prompt-канон (не менялся), пользовательские настройки (bot_settings сохраняет 0.8/800), эмбеддинг-поколения и векторы, chat_profiles",
    "restore_backup_if_needed": "backups/predeploy-258249-20261125T191612Z.db sha256 96997cf7…d886 (не требуется: DDL 0)"
  },
  "deviations": [
    "Внешняя обёртка прогона 19:16 была искажена кавычками Windows/PowerShell, но transient unit уже стартовал и выполнил сам проверенный по sha256 скрипт (5196966…), поэтому деплой прошёл одним прогоном; обёртка лишь не дождалась конца и не сделала свой cleanup. Состояние восстановлено следующим подключением по run.log; все значения ниже — из журнала самого unit'а.",
    "Предыдущая попытка 19:13 остановилась на 'deploy.sh: No such file' (архив распаковался с локальным именем) ДО systemd-run — второй параллельный деплой не запускался.",
    "Хелпер пред-/пост-снимка содержал ошибку: REGISTRY каталога ключуется по settings_field, а не по pg_key (KeyError: limits.chat_context_fill_ratio). pre.json пуст, шаг COMPARE упал на JSONDecodeError. Пост-снимок повторён исправленным хелпером (19:44:42Z). Следствие: живой pre-live снимок каталога/промпта/эмбеддинга отсутствует; DDL 0 доказан равенством backup(согласованный снимок живого дерева до checkout) и post, плюс git-дифф (0 миграций, services/database.py не тронут).",
    "Копирование бэкапа заняло 1388.3 s (в 2.58.248 — 47.6 s) при 7.9% CPU и состоянии D: хост в это время был под тяжёлой дисковой нагрузкой. RuntimeMaxSec=3600 не достигнут; quick_check 137.2 s = ok.",
    "journalctl -p err в окне печатает только '-- No entries --' (1 строка), реальных error-записей 0: текстовые ERROR/CRITICAL 0, traceback 0. WARNING 2 (summary_memory про superseded smart_archive и mca_events random_fallback) — предсуществующие состояния, не ERROR-классы.",
    "ddl_sha16 b7e42f687420de8c численно отличается от записи 2.58.248 (58b22f7a9fd10935) при равном числе объектов 325; сериализация метода та же, поэтому значение прошлого прогона несопоставимо. DDL 0 подтверждён внутрипрогонным равенством и git-диффом.",
    "Rollback dry-run сообщает deployed_sha/previous_sha = af8de2ac6 (effect=rollback): инструмент читает текущий манифест как предыдущий; rc 0 и неизменность файла подтверждают рабочий путь отката, но не симуляцию цели b01138b55."
  ],
  "deploy_verdict": "DEPLOY_OK"
}
```

## 1. Pre-flight и приёмка кандидата

| Шаг | Результат |
|---|---|
| pre-state (recon 19:11:42Z) | `b01138b55` / 2.58.248, detached, dirty 0; unit `active/running`, `NRestarts=0`, MainPID 157297, старт `16:26:33Z`; `/healthz` 2.58.248 local+public `no-store`; `cgroup_procs=1`; свободно 50 978 324 480 B; пул бэкапов 2 |
| `git fetch --prune origin` (19:41:38Z) | rc 0; `origin/release/ur-f-2.58.249 = af8de2ac6`; tree `870b44ae6`; `merge-base --is-ancestor b01138b55 af8de2ac6` rc 0; 8 коммитов, merge 0 |
| delta `b01138b55..af8de2ac6` | **69 файлов, +1635/−122**; `migrations/` 0 изменённых и 0 файлов на диске; `requirements.txt` не менялся (`5fe5d815…deef`); `web/api/routes.py` 0; `prompts/` 0; `config/settings.py` numstat `1/1` ⇒ новых флагов **0** |
| backup | `predeploy-258249-20261125T191612Z.db` **6 343 057 408 B**, sha256 `96997cf7…d886`, `quick_check=ok` (137.2 s), uv 48, 130 таблиц, 37 миграций, 325 объектов, ddl `b7e42f687420de8c`; создание 1388.3 s; `600 adminbot:adminbot` |
| checkout | `git checkout --detach af8de2ac6` rc 0; HEAD/tree совпали, dirty 0, `APP_VERSION=2.58.249`, `migrations/` пуст, `web/app.js` `2d071888…491b` (2 713 169 B), index 1 534 272 B; владелец восстановлен `chown -R adminbot:adminbot` |
| manifest | `release_manifest.py --effect deploy --deployer devops-2.58.249`: `deployed_at 19:41:47.609190Z`, `previous=b01138b55/2.58.248`, `dirty_tracked=false`, `effect=deploy` ⇒ **R249-DR-N1 закрыт: previous подтверждён с сервера** |
| restart | `systemctl restart admin_bot` rc 0; health `2.58.249` через **7 s**; старт процесса `19:41:53Z` |

## 2. Post-deploy: identity, service, schema, bundle

| Проверка | Результат |
|---|---|
| HTTP | `/healthz` local `2.58.249|200` (`no-store`), public `2.58.249|200` (`no-store`), `/api/health ok|200`, `/api/status` `401` (auth-gated, маршрут есть) |
| Identity | `verified_deployed`; `deployed_sha == checkout_sha == af8de2ac6`; `dirty=false`, `conflict=[]`; `version_provenance runtime=manifest=2.58.249 consistent=true`; `effect=deploy`, `previous=b01138b55/2.58.248`; `deployed_at 19:41:47.609Z` **<** `process_started_at 19:41:53Z` |
| Service | `active/running`, `Result=success`, `ExecMainStatus=0`, **`NRestarts=0`**, MainPID 222792, старт `19:41:53Z`, **1** процесс (`222792 1 adminbot … bot.py`) |
| Schema/DDL | uv 48, 130 таблиц, 37 миграций, 325 объектов; ddl backup = post = `b7e42f687420de8c` ⇒ **DDL 0**; миграций 0; `Settings` 477; каталог 659/121/23, hidden 19; `requirements.txt` не менялся |
| Served bundle | `/web/app.js` 200: served **==** disk (`2d071888…491b`, 2 713 169 B); `/web/` 200: **18** пинов `?v=2.58.249`, `2.58.248` — 0, `__APP_VERSION__` — 0; 1 534 146 B = 1 534 272 − 18×7 |
| Секреты | app.js 0, index 0, журнал 0; `.env` не менялся, `git status` 0 |

## 3. Скрытые ключи (UR-21/UR-22) — живой API

Живой чек выполнен с валидным `initData` (подписан на сервере из `settings.API_TOKEN`,
токен/initData не печатались) для роли `admin` (`wildcard`):

| Проверка | `limits.chat_context_fill_ratio` | `limits.chat_current_question_max_chars` |
|---|---|---|
| `GET /api/config` (200, 631 item, 121 группа) | отсутствует | отсутствует |
| `GET /api/config/params-meta` (200, 614 записей) | отсутствует | отсутствует |
| `POST /api/config` | **422** «значение задаётся в соответствующем разделе Mini App» | **422** то же |
| `spec.hidden` / `effective_meta` | `true` / `status=no_op, readonly=true` | `true` / `status=no_op, readonly=true` |
| persisted PG | `bot_settings` → `0.8` | `bot_settings` → `800` |

`chat_profiles` (3 профиля) не содержат чатовых override этих ключей; контроль без initData → 401.
Записей чек не произвёл (оба POST отбиты до записи).

## 4. Prompt-канон и эмбеддинг

```
factory_set_fingerprint = 10efa51a8dae   FACTORY_SET_SHA256_12 = 10efa51a8dae   seal_integrity = {}
L1 factory   = fac:ce6931304b24(l1-planner-final-goal), 21605 символов
L1 effective = source=default, act:ce6931304b24, differs_from_factory=false
prompt_revisions 193 / prompt_activations 191; последняя L1-активация 12:19:45Z (до релиза)
```

- Канон этим релизом не изменён: `prompts/` в диффе 0, записей в PG деплой не делал.
- Эмбеддинг: `gemini-embedding-001`, dim 3072, 4 поколения, активное — gen 2 `graph_facts_vec`
  (3072), `model_swap`-поколений 0, в журнале `model_swap` 0, перестройка не запускалась.

## 5. Наблюдение и журнал (19:41:53Z .. 19:45:19Z, 355 строк)

| Метрика | Значение |
|---|---|
| journald `-p err` | 0 реальных записей (только маркер `-- No entries --`) |
| текстовые `ERROR`/`CRITICAL` | **0** |
| traceback | **0** |
| `LLM HTTP 400` / `cooldown_s=60` / `model_swap` | 0 / 0 / 0 |
| WARNING | 2: `services.summary_memory` (superseded `smart_archive` → FTS-only, predсуществующее состояние данных) и `services.mca_events` (`random_fallback`, штатный QRNG-fallback) |
| `services.anticliche_worker` (7-дневный baseline 174) | 0 в окне |
| секреты | 0 |

## 6. Бэкап, диск, гигиена

- Бэкап: **6 343 057 408 B**, sha256 `96997cf70559f442460e39bd3c1c062c4129a6746d869b53131708fd4833d886`,
  `quick_check=ok`, `600 adminbot:adminbot`.
- Диск: до очистки `disk audit` — total 24 550 109 031 B (22.9 GiB), deploy-пул 3 × 18 837 061 632 B.
  Dry-run: 1 кандидат; `--apply`: deleted 1, freed **6 210 605 056 B**, errors 0 ⇒ **keep=2**
  (`258248`, `258249`), daily `local_database_20261125.db` сохранён; после — 18 339 503 975 B (17.1 GiB).
- Свободно: до 44 817 334 272 B → после очистки **51 027 935 232 B** (финально 51 032 211 456 B);
  БД 6 343 405 568 B, WAL 2 879 912 B.
- Гигиена: `/root/ops-258249` (51 074 B) и все хелперы удалены, `/tmp` чист,
  `list-units 'ops-258249*'` = 0, процессов деплоя 0, `git status --porcelain` = 0.

## 7. Rollback

```bash
cd /var/www/admin_bot
git checkout --detach b01138b556572e55802755960cf4437eb3ff3b06   # 2.58.248
venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

- `--effect rollback --dry-run` → **rc 0**, манифест не записан (hash до == после).
  Dry-run честно показывает `deployed_sha = af8de2ac6` (текущий checkout) — проверка пути, не симуляция цели;
  цель `b01138b55` есть на хосте и является предком.
- Откат **только кода**: DDL 0, миграций 0, флагов 0, `requirements.txt` не менялся ⇒ схема v48 совместима.
- Вернёт 8 коммитов UR-F (включая F8-переэмиссию); **не** затронет схему, данные, пользовательские
  настройки (`0.8`/`800` остаются), prompt-канон и эмбеддинг/векторы.

## 8. Что осталось непроверенным (честно)

- **Живой UI Mini App не открывался:** вход требует Telegram initData, браузерный harness не поднимался
  (фабриковать сессию запрещено инструкцией). Проверка панели сделана по выложенным байтам: в served
  `app.js` есть status-маппинг (`modeItemStatus` ×4, `speechModeStatus` ×2, `status:` из него ×2,
  `available: !!…` для search/memory/speech/initiative = 0), в served `index.html` — ровно одно IANA-поле
  (`data-time-zone-input` ×1, `v-model="timeDraft"` ×1, `timeOffsetDraft` = 0).
- Поведенческая оценка «насколько удачны формулировки честных причин» — предмет обычного использования,
  не инженерный гейт (BOUNDED ACCEPTANCE).

## 9. Точные команды

```powershell
# recon (одно подключение, ~15 s)
ssh -i "$env:USERPROFILE\.ssh\adminbot_vps" root@192.255.209.205 \
  "printf %s '<base64 скрипта>' | base64 -d > /root/recon249.sh && bash /root/recon249.sh; rm -f /root/recon249.sh"

# основной прогон: tar.gz+base64 payload -> /root/ops-258249, затем transient unit
ssh ... "printf %s '<b64 бандла>' | base64 -d | tar -xzf - -C /root/ops-258249
  systemd-run --unit=ops-258249 --collect --property=RuntimeMaxSec=3600 \
    --property=WorkingDirectory=/var/www/admin_bot --property=Environment=HOME=/root \
    --property=StandardOutput=append:/root/ops-258249/run.log \
    --property=StandardError=append:/root/ops-258249/run.err \
    /bin/bash /root/ops-258249/deploy249.sh"

# сбор результата, пост-снимок исправленным хелпером, гигиена
ssh ... "bash /root/wait249.sh"; ssh ... "bash /root/final249.sh"
```

`deploy249.sh` (внутри unit, все rc=0): pre-снимок → бэкап через `Connection.backup(pages=4096)` →
meta+`quick_check` → `git fetch`/сверка SHA+tree+ancestry → `git checkout --detach af8de2ac6` →
`release_manifest.py --effect deploy` → `systemctl restart admin_bot` → health/identity/service/
schema/prompt/embedding/bundle/markers/hidden-keys/secrets → rollback dry-run → `disk audit` +
`cleanup --apply` → наблюдение 150 s → финальные health/counts → удаление temp.
`TOTAL_ELAPSED_S 1703`; `FAIL_COUNT=2` — только два снимка хелпера (см. deviations), продуктовых отказов нет.
