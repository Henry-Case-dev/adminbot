# Деплой 2.58.251 (MOD-ACL-UX-01 M1-B, MAC-S4-174) — production

- **Кандидат:** `ffdc6eadf38b479509b68ba653b6b0b50200774b`, tree `587c797e7a289e8228ea126511f47566f913091e`,
  ветка `release/mod-acl-m1b-2.58.251` (upstream = HEAD, `git ls-remote` = точный SHA).
- **База/откат:** `a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba` (2.58.250).
- **Авторизация:** `plans/features/mod-acl-ux-01/evidence/release-2.58.251/delta-review-r1.md`,
  sha256 `f3da31c3d252ff5d2e72f06d0600f217e556cbe232a547854e08e7fe77da8d9d` (совпал при проверке),
  verdict `APPROVED_FOR_DEPLOY`, Reviewer session `ses_dead5b685ffev3YsLzRZHuOxJl`.
- **Продуктовая дельта:** один файл `services/chat_access.py` (+47/−6): `is_global_admin` делегирует
  `services.roles.is_effective_global_admin_role`; `is_admin` = этот канон ИЛИ `settings.ADMIN_USER_ID`.
  `web/api/deps.py` и `services/roles.py` побайтно равны базе.
- **Режим:** один recon (read-only) + один основной прогон (transient unit `ops-258251`, `--wait`), затем
  три коротких read-only до-проверки фактов (объяснены в §10). Merge, смена модели и чужие площадки не выполнялись.
- **Время:** 26.11.2026, UTC 00:25:25 → 00:32 (основной прогон 202 s).

```json
{
  "release": "2.58.251",
  "module": "MOD-ACL-UX-01 M1-B (MAC-S4-174)",
  "deployed_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "tree": "587c797e7a289e8228ea126511f47566f913091e",
  "previous_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
  "previous_version": "2.58.250",
  "branch": "release/mod-acl-m1b-2.58.251",
  "remote_ref_matches": true,
  "base_is_ancestor": true,
  "verdict": "DEPLOY_OK",
  "automated_verdict": "DEPLOY_FAIL",
  "automated_checks": {"passed": 77, "total": 84, "hard_fail_ids": [
    "single_process", "chat_access_sha256", "settings_numstat_version_only",
    "prompt_l1_sha12", "embedding_model_swap_rows", "app_js_served_equals_disk",
    "disk_cleanup_applied_ok"
  ]},
  "harness_corrections": [
    {"check": "single_process", "cause": "pgrep -f 'venv/bin/python bot.py' matched a literal string that does not occur in the full cmdline",
     "host_proof": "MainPID 301020 = ps: '301020 1 adminbot /var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py'; pgrep -af 'bot\\.py' = 1", "corrected": true},
    {"check": "chat_access_sha256", "cause": "expected sha256 was produced through a PowerShell text pipeline (LF->CRLF), not from the git object",
     "host_proof": "git cat-file blob HEAD:services/chat_access.py = 4949 B sha256 22b54f2d…f042c = sha256sum services/chat_access.py", "corrected": true},
    {"check": "settings_numstat_version_only", "cause": "numstat string kept the file name after tab->slash substitution",
     "host_proof": "config/settings.py numstat = 1/1 (single APP_VERSION line)", "corrected": true},
    {"check": "prompt_l1_sha12", "cause": "checker compared the by_sha dict value instead of its key",
     "host_proof": "l1_match block direct.base.l1_planner, 21605 chars, sha12 ce6931304b24, sealed rev fac:6cc832309123", "corrected": true},
    {"check": "embedding_model_swap_rows", "cause": "parent PG snapshot aborted on a SQLite-only table (mca_embedding_index_generations), losing all PG values",
     "host_proof": "SQLite read-only: config_revision LIKE 'model_swap:%' = 0; generations = 4, pre == post", "corrected": true},
    {"check": "app_js_served_equals_disk", "cause": "git-side sha256 computed from decoded text, not bytes",
     "host_proof": "served = disk = git blob 2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b (2713169 B)", "corrected": true},
    {"check": "disk_cleanup_applied_ok", "cause": "regex did not allow the human-readable size between bytes_freed and skipped",
     "host_proof": "deploy pool 3 -> 2: [predeploy-258250, predeploy-258251]; second dry-run = 0 candidates", "corrected": true}
  ],
  "timings": {
    "pre_start": "2026-11-26T00:25:25Z", "checkout": "00:28:13Z", "manifest_deployed_at": "2026-11-26T00:28:14.461722Z",
    "restart": "00:28:15Z", "process_started_at": "2026-11-26T00:28:19.280205Z", "health_251": "00:28:21Z",
    "health_wait_s": 6, "script_total_s": 202,
    "backup_create_s": 20.4, "backup_meta_quickcheck_s": 138.7,
    "verification_connections": 3
  },
  "health": {
    "local": {"code": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.251\"}", "cache_control": "no-store", "server": "uvicorn"},
    "public": {"code": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.251\"}", "cache_control": "no-store", "via": "1.1 Caddy"},
    "api_health": {"code": 200, "body": "{\"status\":\"ok\"}"}
  },
  "api_status": {
    "anon": 401, "admin_initdata": 200, "bot_version": "2.58.251",
    "bot_started_at": "2026-11-26T00:28:19.280205+00:00", "bot_state": "running",
    "note": "/api/status не содержит deploy-identity и schema; identity доказана collect_identity, схема — прямым PRAGMA"
  },
  "manifest": {
    "schema": 1, "effect": "deploy", "deployer": "devops-2.58.251",
    "deployed_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b", "version": "2.58.251",
    "previous_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba", "previous_version": "2.58.250",
    "dirty_tracked": false, "deployed_at": "2026-11-26T00:28:14.461722Z",
    "owner_mode": "adminbot:adminbot 644", "bytes": 310
  },
  "identity": {
    "code": "verified_deployed", "reason": "",
    "deployed_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
    "checkout_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
    "git_head": "ffdc6eadf38b479509b68ba653b6b0b50200774b", "dirty": false, "conflict": [],
    "version_provenance": {"runtime": "2.58.251", "manifest": "2.58.251", "consistent": true},
    "deployed_at_before_process_started_at": true,
    "sources": ["release_manifest", "git_head", "git_cli", "runtime_app_version", "process_start"]
  },
  "service": {
    "ActiveState": "active", "SubState": "running", "NRestarts": 0, "ExecMainStatus": 0,
    "MainPID": 301020, "ActiveEnterTimestamp": "Thu 2026-11-26 00:28:15 UTC",
    "process": "301020 1 adminbot /var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py",
    "processes": 1, "stray_processes": 0, "git_dirty_tracked": 0
  },
  "schema_ddl": {
    "user_version": 48, "tables": 130, "schema_migrations": 37, "ddl_objects": 325,
    "ddl_sha16_pre": "b7e42f687420de8c", "ddl_sha16_post": "b7e42f687420de8c",
    "ddl_zero": true, "migrations_applied": 0,
    "note": "ddl_sha16 равен записи 2.58.249 и отличается от записи 2.58.250 при равном числе объектов 325 — то же кросс-прогонное явление; DDL 0 доказан внутрипрогонным равенством и git-диффом (0 миграций, 0 DDL)"
  },
  "delta_scope": {
    "files": 46, "product_files": ["services/chat_access.py"], "services_files": 1,
    "settings_numstat": "1/1 (APP_VERSION line)", "migrations": 0, "web_changes": 0,
    "prompt_changes": 0, "requirements_changes": 0, "new_flags": 0, "new_endpoints": 0
  },
  "served_blobs": {
    "services/chat_access.py": {"blob": "e435fd829d421463d854f08b1bd8550e46481917", "bytes": 4949,
      "sha256": "22b54f2d5347e43924a448dfac43befd98552299860c409feda89fbe724f042c",
      "contains_is_global_admin": true, "contains_is_effective_global_admin_role": true,
      "head_blob_sha256": "22b54f2d5347e43924a448dfac43befd98552299860c409feda89fbe724f042c"},
    "web/api/deps.py": {"blob": "509b387d4894dda8575b6d36ab307e6fbb2a848c", "bytes": 13110,
      "equals_base_blob": "509b387d4894", "head_blob_sha256": "901caa3f5cb9c9842f18f7e5750bc027e9ea6d94fb8479fa1e0cd4f94d9464e6"},
    "services/roles.py": {"blob": "05072893989984654824d894e2eb344fdb3d8ce9", "bytes": 16632,
      "equals_base_blob": "050728939899", "head_blob_sha256": "0ee8476093b235e809fe480fe8d7cf080d831042981bdd3f5307388e700a572f"},
    "web/api/routes.py": {"blob": "91b9721113df6a5d3de5338ca9b652134003d527", "equals_base_blob": "91b9721113df"}
  },
  "openapi": {"pre_paths": 221, "post_paths": 221, "pre_ops": 261, "post_ops": 261,
              "added": [], "removed": []},
  "catalog": {"registry": 659, "groups": 121, "tab_rules": 23,
              "registry_check_rc": 0,
              "registry_check_line": "CHECK OK: реестр 659 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны.",
              "settings_fields": 477,
              "coverage_helper_info": {"settings_fields_missing": 11, "settings_fields_extra": 34,
                "note": "диагностический helper сверки REGISTRY с _SETTINGS_FIELDS, не контракт релиза; param_catalog побайтно равен базе"}},
  "settings": {
    "dataclass_fields": 477,
    "bot_settings_rows": 549,
    "bot_settings_changed_since_0025": 0,
    "bot_settings_max_updated_at": "2026-11-25 12:19:45.967309+00:00",
    "bot_settings_digest32": "65dde41b4aeb289721df311af942eb0c",
    "chat_profiles_rows": 3, "chat_profiles_digest32": "43f98dcc2b30fee5a3a9820b137f8f96",
    "bot_roles_rows": 4, "bot_admins_rows": 3, "chat_admins_rows": 1,
    "digest_equality_source": "прямое сравнение pre/post недоступно (см. §10, PG-снимок); заменено доказательством отсутствия записи: 0 строк с updated_at в окне деплоя + 549 строк, как в записи 2.58.250; digest зафиксирован для будущих сверок"
  },
  "prompt": {
    "factory_constant": "10efa51a8dae", "factory_fingerprint": "10efa51a8dae", "factory_equal": true,
    "seal_integrity": {}, "blocks": 113, "blocks_digest_pre": "e76d0c7a88486cda", "blocks_digest_post": "e76d0c7a88486cda",
    "l1_block": "direct.base.l1_planner", "l1_factory_sha12": "ce6931304b24", "l1_factory_chars": 21605,
    "l1_sealed_revision": "fac:6cc832309123",
    "prompt_revisions": 193, "prompt_activations": 191,
    "canon_changed_by_this_release": false
  },
  "embedding": {
    "settings_model": "gemini-embedding-001", "settings_dim": 3072,
    "generations_rows": 4, "by_status": {"active": 1, "superseded": 3},
    "active": {"generation_id": 2, "index_name": "graph_facts_vec", "model": "gemini-embedding-001",
               "dims": 3072, "status": "active", "namespace": "default", "activated_at": 1792734815},
    "rows_pre_equals_post": true, "model_swap_rows": 0, "rebuild_started": false
  },
  "served_bundle": {
    "app_js_http": 200, "app_js_bytes": 2713169,
    "app_js_served_sha256": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "app_js_disk_sha256": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "app_js_git_blob_sha256": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "index_http": 200, "index_served_bytes": 1534146, "index_disk_bytes": 1534272,
    "index_pins_2_58_251": 18, "index_pins_2_58_250": 0, "index_placeholders": 0,
    "byte_delta_explained": "18 подстановок __APP_VERSION__(15) -> 2.58.251(8) = -126 B"
  },
  "journal": {
    "window": "2026-11-26T00:28:14Z..00:28:47Z", "lines": 207,
    "priority_err_lines": 0, "text_error": 0, "text_critical": 0, "tracebacks": 0,
    "markers": {"LLM HTTP 400": 0, "cooldown_s=60": 0, "model_swap": 0, "database is locked": 0},
    "warnings": 1,
    "warning_classes": {"services.summary_memory": "SmartModule: embedding generation not serviceable | index=smart_archive | status=superseded — известный класс, предсуществующее состояние данных (тот же WARNING был в 2.58.250)"},
    "extended_window": {"since": "2026-11-26T00:28:00Z", "lines": 379, "err_priority": 0, "tracebacks": 0, "error_critical": 0}
  },
  "secrets_scan": {"checked_env_keys": 14, "hits_total": 0, "scanned": ["journal", "served app.js", "served index"]},
  "backup": {
    "path": "backups/predeploy-258251-20261126T002528Z.db",
    "bytes": 6392504320,
    "sha256": "ee4e13d7993e4683d1342a33be9fbdb818aad8df856db9ebb116a2f077afc134",
    "quick_check": "ok", "user_version": 48, "tables": 130, "schema_migrations": 37, "ddl_objects": 325,
    "mode": "600", "owner": "adminbot:adminbot",
    "create_s": 20.4, "meta_s": 138.7, "method": "sqlite3 Connection.backup(pages=4096) из mode=ro"
  },
  "disk": {
    "avail_before_bytes": 50494300160, "avail_after_bytes": 50453770240,
    "deploy_pool_before": 2,
    "cleanup_dry_run": "candidates=1 bytes=6343057408 (predeploy-258249)",
    "cleanup_applied": "выполнен; deploy-пул 3 -> 2",
    "deploy_pool_after": {"count": 2, "files": ["predeploy-258250-20261125T225631Z.db (6380408832 B)",
                                                "predeploy-258251-20261126T002528Z.db (6392504320 B)"]},
    "second_dry_run": "candidates=0 bytes=0",
    "audit_total_bytes": 18806059325,
    "categories": {"db_backup": 6024720384, "deploy_backup": 12772913152, "facts_export": 8188360, "other": 204859}
  },
  "smoke": {
    "method": "реальный ConfigCache-снимок из PG (bot_roles/bot_admins, форма _load_all) + deployed services.chat_access и deployed web/api/deps; read-only",
    "roles": [{"role_name": "admin", "role_type": "global_admin", "wildcard": true},
              {"role_name": "moderator", "role_type": "moderator", "wildcard": false},
              {"role_name": "local_admin", "role_type": "local_admin", "wildcard": false},
              {"role_name": "user", "role_type": "user", "wildcard": false}],
    "admins": [{"telegram_id": 5885953495, "role_name": "admin"},
               {"telegram_id": 1313107079, "role_name": "moderator"},
               {"telegram_id": 134812796, "role_name": "moderator"}],
    "rows": [
      {"identity": "owner settings.ADMIN_USER_ID / bot_admins", "telegram_id": 5885953495, "role": "admin",
       "chat_is_global_admin": true, "chat_privilege": "admin", "deps_is_global_admin": true, "deps_has_access": true},
      {"identity": "bot_admins moderator", "telegram_id": 1313107079, "role": "moderator",
       "chat_is_global_admin": false, "chat_privilege": "moderator", "deps_is_global_admin": false, "deps_has_access": false},
      {"identity": "bot_admins moderator", "telegram_id": 134812796, "role": "moderator",
       "chat_is_global_admin": false, "chat_privilege": "moderator", "deps_is_global_admin": false, "deps_has_access": false},
      {"identity": "ordinary user (нет реального не-админа в истории — SYNTHETIC negative control, помечен)", "telegram_id": 999000001, "role": null,
       "chat_is_global_admin": false, "chat_privilege": "user", "deps_is_global_admin": false, "deps_has_access": false}
    ],
    "parity": {"compared": 5, "mismatch": 0, "chat_grants_api_denies": 0, "api_grants_chat_denies": 0},
    "fail_closed_no_cache": {"is_global_admin(owner)": false, "is_admin(owner)": true, "privilege(owner)": "admin"},
    "honest_limit": "в prod-данных нет identity с именем роли != 'admin' и role_type=global_admin/wildcard; исправленная ветка на живом аккаунте не наблюдаема, она доказана тождеством канона и probe ревью (20/20). Parity на реальных аккаунтах подтверждает отсутствие регрессии."
  },
  "rollback": {
    "executed": false, "needed": false, "code_only_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
    "dry_run_rc": 0,
    "manifest_sha_before": "d81330a82008eac0c4987253bf2e30e2193081319ccb064345c557739f2c9e86",
    "manifest_sha_after": "d81330a82008eac0c4987253bf2e30e2193081319ccb064345c557739f2c9e86",
    "would_revert": "services/chat_access.py -> базовое правило role_name=='admin'; APP_VERSION 2.58.251 -> 2.58.250 + release-note/пины; evidence/docs коммиты релиза",
    "would_not_revert": "схему (v48 не менялась), DDL (0), миграции (0), флаги (0), пользовательские настройки (не менялись), prompt-канон (не менялся), эмбеддинг-поколения и векторы (не менялись), media и историю сообщений"
  },
  "hygiene": {"root_pyc": 0, "stray_ops_processes": 0, "temp_dirs_after": 0,
              "unit_ops_258251": "not-found (collected)"}
}
```

## 1. Приёмка кандидата и pre-flight

| Шаг | Результат |
|---|---|
| Локальная сверка | `git rev-parse HEAD` = `ffdc6eadf…`, tree `587c797e7…`, worktree clean |
| Хеш авторизации | delta-review-r1.md sha256 = `f3da31c3…8d9d` — совпал |
| upstream | `git ls-remote origin refs/heads/release/mod-acl-m1b-2.58.251` = `ffdc6eadf…` |
| recon (00:19:48Z, один коннект, read-only) | `a64ecb89b` / 2.58.250, detached, tracked dirty 0; unit `active/running`, `NRestarts=0`, MainPID 276382; `/healthz` local+public 200 `2.58.250` + `no-store`; OpenAPI 221 путей / 261 операций; свободно 50 494 300 160 B; deploy-пул 2 |
| сверка в прогоне | fetch → `origin/release/…` = SHA; `SHA^{tree}` = `587c797e7…`; `merge-base --is-ancestor a64ecb89b SHA` rc 0; checkout `--detach` rc 0; HEAD = SHA; `APP_VERSION=2.58.251`; tracked dirty 0 |
| дельта | 46 файлов; `services/` 1 файл; `config/settings.py` numstat **1/1**; `migrations/` 0; `web/` 0; `prompts/` 0; `requirements.txt` 0 ⇒ новых флагов/эндпоинтов/DDL нет |
| владение | изменённые пути + новые каталоги + `.git` возвращены `adminbot:adminbot`; `.deploy/release.json` — `adminbot:adminbot 644` |

## 2. Бэкап, манифест, рестарт

- Бэкап: `backups/predeploy-258251-20261126T002528Z.db` — **6 392 504 320 B**,
  sha256 `ee4e13d7993e4683d1342a33be9fbdb818aad8df856db9ebb116a2f077afc134`,
  `quick_check=ok`, v48, 130 таблиц, 37 миграций, 325 объектов, `600 adminbot:adminbot`;
  создание 20.4 s, meta+quick_check 138.7 s (`Connection.backup(pages=4096)` из `mode=ro`).
- Манифест: `deployed_at 2026-11-26T00:28:14.461722Z`, `deployed_sha=ffdc6eadf…`,
  `previous_sha=a64ecb89b…`, `previous_version=2.58.250`, `dirty_tracked=false`,
  `effect=deploy`, `deployer=devops-2.58.251`.
- Рестарт: `systemctl restart admin_bot` rc 0; `/healthz` = 2.58.251 через **6 s**;
  `process_started_at 00:28:19.280Z` > `deployed_at 00:28:14.461Z`.

## 3. Post-deploy: health, identity, сервис, схема

| Проверка | Значение |
|---|---|
| HTTP | local `/healthz` **200** `{"status":"ok","version":"2.58.251"}` + `cache-control: no-store`; public `HTTP 200` (via Caddy) тот же body + `no-store`; `/api/health` **200** `{"status":"ok"}` |
| Auth | `/api/status` без initData → **401**; с валидным initData (владелец) → **200**, `bot.version=2.58.251`, `bot.state=running` |
| Identity | `verified_deployed`, `conflict=[]`; `deployed_sha == checkout_sha == HEAD`; `dirty=false`; `version_provenance runtime=manifest=2.58.251, consistent=true`; sources `release_manifest/git_head/git_cli/runtime_app_version/process_start` |
| Сервис | `active/running`, `ExecMainStatus=0`, **`NRestarts=0`**, MainPID 301020, start `00:28:15Z`, **1** процесс `bot.py` (301020, ppid 1, user adminbot); стрей-процессов 0 |
| Схема | v48, 130 таблиц, 37 миграций, 325 объектов; `ddl_sha16` pre == post (`b7e42f687420de8c`) ⇒ **DDL 0**; миграций 0; tracked dirty 0 |

## 4. Выложенный код и маршруты

- `services/chat_access.py`: `git hash-object` = `e435fd829d42…` (== blob кандидата), 4949 B,
  sha256 `22b54f2d…f042c` == sha256 блоба `HEAD`; содержит `is_global_admin` и
  `is_effective_global_admin_role`.
- `web/api/deps.py` blob `509b387d4894…` и `services/roles.py` blob `050728939899…` — **равны базе**
  (и, значит, кандидату: на хосте они побайтно те же, что в base).
- `web/api/routes.py` blob `91b9721113df…` — равен базе.
- OpenAPI: 221 путь / 261 операция **до и после**, `added=[]`, `removed=[]` ⇒ новых endpoint нет.

## 5. Каталог, Settings, промпт, эмбеддинг

- Каталог: **659 / 121 / 23**; `gen_param_registry_round1025.py --check` rc 0,
  `CHECK OK: реестр 659 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`;
  `Settings` — **477** полей.
- Settings: `bot_settings` **549** строк, **0** строк с `updated_at` в окне деплоя
  (максимум `2026-11-25 12:19:45.967309+00:00`), digest `65dde41b4aeb289721df311af942eb0c`;
  `chat_profiles` 3 строки, digest `43f98dcc2b30fee5a3a9820b137f8f96`; `bot_roles` 4, `bot_admins` 3,
  `chat_admins` 1 — **настройки не менялись**.
- Промпт-канон: `FACTORY_SET_SHA256_12` = `factory_set_fingerprint` = **10efa51a8dae**;
  `seal_integrity()` = `{}`; L1-блок `direct.base.l1_planner` — **21 605** символов, sha12 **ce6931304b24**,
  sealed rev `fac:6cc832309123`; digest 113 фабричных блоков pre == post (`e76d0c7a88486cda`);
  `prompt_revisions` 193, `prompt_activations` 191 (как в записи 2.58.250) ⇒ релиз ничего не писал.
- Эмбеддинг: `gemini-embedding-001`, dim **3072**; 4 строки реестра (1 active / 3 superseded),
  active — gen 2 `graph_facts_vec`; строки pre == post; `config_revision LIKE 'model_swap:%'` = **0**,
  перестройка не запускалась.

## 6. Журнал, секреты, отдаваемый бандл

| Метрика | Значение |
|---|---|
| окно | 00:28:14Z .. 00:28:47Z, **207** строк (расширенное окно с 00:28:00Z — 379 строк) |
| `journalctl -p err` | **0** (только маркер `-- No entries --`) |
| `ERROR`/`CRITICAL` | **0**; traceback **0** |
| маркеры | `LLM HTTP 400` 0, `cooldown_s=60` 0, `model_swap` 0, `database is locked` 0 |
| WARNING | **1**: `services.summary_memory` — `smart_archive` superseded, embedding not serviceable — известный класс, предсуществующее состояние данных (тот же WARNING в 2.58.250) |
| секреты | сверка по 14 фактическим значениям `.env`: journal 0, served `app.js` 0, served index 0 |
| `web/app.js` | 200, **2 713 169 B**, served = disk = git-blob = `2d071888…491b` |
| `web/` | 200, **18** пинов `?v=2.58.251`, `2.58.250` — **0**, `__APP_VERSION__` — **0**; served 1 534 146 B vs disk 1 534 272 B = −126 B (18 × (15−8)) |

## 7. Поведенческая проверка предиката на реальных данных

Собран реальный снимок `ConfigCache` из PG (`bot_roles` ×4, `bot_admins` ×3, форма `_load_all`),
затем на выложенном коде сравнены бот-предикат и канон админки. Записи в БД не было.

| identity | роль | бот: is_global_admin / privilege | админка: user_is_global_admin / has_access("access") |
|---|---|---|---|
| 5885953495 (владелец, `settings.ADMIN_USER_ID` и `bot_admins`) | `admin`, role_type `global_admin`, wildcard | **true / admin** | **true / true** |
| 1313107079 (`bot_admins`) | `moderator` | false / moderator | false / false |
| 134812796 (`bot_admins`) | `moderator` | false / moderator | false / false |
| 999000001 (**synthetic** negative control) | нет роли | false / user | false / false |

- Паритет: **5 сравнений, 0 расхождений**, «бот даёт — админка нет» **0**, обратных **0**
  (владелец посчитан дважды: как `settings.ADMIN_USER_ID` и как строка `bot_admins`; уникальных identity — 4).
- Fail-closed: без кэша `is_global_admin(owner)=false`, `is_admin(owner)=true` (R6-фолбэк `ADMIN_USER_ID`),
  `privilege=admin` — как объявлено контрактом.
- **Честное ограничение:** в prod-данных нет аккаунта с именем роли ≠ `admin` и `role_type=global_admin`
  или wildcard-only — то есть именно та форма, которую чинит M1-B, на живом аккаунте не наблюдается.
  Единственная админ-роль (`admin`) несёт `role_type=global_admin` и wildcard, и старый предикат по имени
  тоже дал бы `true`. Поэтому живой smoke доказывает **паритет и отсутствие регрессии**, а исправленная
  ветка доказана тождеством канона (`services.roles.is_effective_global_admin_role`) и probe ревью (20/20).
  Фиктивная «глобальная» identity не создавалась.

## 8. Бэкап, диск, уборка

- До: свободно **50 494 300 160 B**, deploy-пул 2.
- Dry-run: 1 кандидат — `predeploy-258249` (6 343 057 408 B).
- `--apply`: выполнен, deploy-пул 3 → **2**: `predeploy-258250` (6 380 408 832 B) +
  `predeploy-258251` (6 392 504 320 B). Повторный dry-run: **candidates=0**.
- `disk audit`: total **18 806 059 325 B** (17.5 GiB), `deploy_backup` 12 772 913 152 B,
  `db_backup` 6 024 720 384 B (daily `local_database_20261126.db` не тронут).
- После: свободно **50 453 770 240 B** (баланс: +6.39 GB бэкап − удалённый пул).
- Уборка: `/var/tmp/ops-258251*` и `/var/tmp/258251-result.json` удалены; `TMPDIRS_AFTER=0`;
  transient unit `ops-258251` — `not-found`; root-owned `.pyc` — 0; стрей-процессов — 0.

## 9. Готовность отката

```bash
cd /var/www/admin_bot
git checkout --detach a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba   # 2.58.250
venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

- `--effect rollback --dry-run` → **rc 0**, `.deploy/release.json` не изменён
  (sha256 до == после: `d81330a820…9e86`). Инструмент в dry-run печатает `deployed_sha/previous_sha` =
  текущий checkout (`ffdc6eadf`) — проверка пути отката, не симуляция цели.
- **Вернёт:** `services/chat_access.py` к правилу `role_name == "admin"`; `APP_VERSION` 2.58.251 → 2.58.250
  и release-note/пины; коммиты evidence/docs релиза.
- **Не вернёт / не затронет:** схему (v48 не менялась), DDL (**0**), миграции (**0**), флаги (**0**),
  `requirements.txt` (не менялся), пользовательские настройки (`bot_settings` 549 строк, 0 изменённых),
  prompt-канон (не менялся), эмбеддинг-поколения/векторы (swap 0), media и историю сообщений.

## 10. Отклонения, ограничения и честные замечания

1. **Автоматический вердикт харнесса — `DEPLOY_FAIL` ровно по 7 пунктам классификации**, все 7 перепроверены
   на хосте и не являются продуктовыми отказами (§ `harness_corrections`): шаблон `pgrep` для cmdline;
   ожидаемый sha256, посчитанный через текстовый пайплайн PowerShell; numstat с именем файла; форма
   `l1_match`; PG-запрос к SQLite-only таблице; git-sha `app.js` из декодированного текста; regex вывода cleanup.
2. **Из-за пункта 5 PG-снимок pre/post целиком не сохранился** (исключение на `mca_embedding_index_generations`
   в PG), поэтому прямое сравнение digest `bot_settings`/`chat_profiles` недоступно. Заменено честным
   доказательством отсутствия записи: **0** строк с `updated_at` в окне деплоя, `bot_settings` 549 и
   `chat_profiles` 3 — те же количества, что в записи 2.58.250; digest зафиксированы для будущих сверок.
3. `ddl_sha16` этого прогона (`b7e42f687420de8c`) совпадает с записью 2.58.249 и отличается от записи 2.58.250
   (`7da9ca9bbf28e79d`) при равном числе объектов 325 — то же кросс-прогонное явление, что зафиксировано ранее;
   DDL 0 доказан внутрипрогонным pre == post и нулевыми миграциями в дельте.
4. Проверка «leftovers» в read-only проходе показала 1, потому что glob совпал с собственным рабочим каталогом
   проверки до его удаления; фактическое состояние: `TMPDIRS_AFTER=0`.
5. `settings_field_coverage()` сообщает 11 «не покрытых» полей Settings и 34 «лишних» записи — это
   диагностический helper сверки со статическим `_SETTINGS_FIELDS`, не контракт релиза; `param_catalog`
   побайтно равен базе, каталог 659/121/23 и `--check` OK.
6. Вспомогательные read-only проходы (3 короткие сессии) выполнялись только для фактов, которые нельзя
   получить по HTTPS (счётчик процессов, байтовые хеши блобов, PG-настройки, journal). Деплой-прогон был один.

## 11. Точные команды

```powershell
# 1) recon (один коннект, read-only)
ssh -i "$env:USERPROFILE\.ssh\adminbot_vps" -o BatchMode=yes -o ConnectTimeout=15 root@192.255.209.205 `
  "printf %s <b64> | base64 -d > /var/tmp/opencode_recon.sh && bash /var/tmp/opencode_recon.sh; rm -f /var/tmp/opencode_recon.sh"

# 2) основной прогон: payload.tgz -> /var/tmp/ops-258251, transient unit, --wait
ssh ... root@192.255.209.205 'mkdir -p /var/tmp/ops-258251 && printf %s <b64> | base64 -d \
  > /var/tmp/ops-258251/payload.tgz && tar -xzf /var/tmp/ops-258251/payload.tgz -C /var/tmp/ops-258251 && \
  chmod 0755 /var/tmp/ops-258251/deploy251.sh && systemd-run --unit=ops-258251 --wait --collect \
    --property=RuntimeMaxSec=2400 --property=WorkingDirectory=/var/www/admin_bot \
    --property=Environment=HOME=/root --property=Environment=PYTHONDONTWRITEBYTECODE=1 \
    --property=StandardOutput=append:/var/tmp/ops-258251/run.log \
    --property=StandardError=append:/var/tmp/ops-258251/run.err \
    /bin/bash /var/tmp/ops-258251/deploy251.sh; \
  cat /var/tmp/ops-258251/fails.txt; gzip -c /var/tmp/258251-result.json | base64 -w0; \
  rm -rf /var/tmp/ops-258251 /var/tmp/258251-result.json'

# 3) read-only до-проверка фактов (один коннект)
ssh ... root@192.255.209.205 'bash /var/tmp/ops-258251v/verify.sh; rm -rf /var/tmp/ops-258251v'
```

- Внутри основного unit: pre-снимок → бэкап → fetch/сверка SHA+tree+ancestry → detached checkout →
  возврат владения → manifest → restart → ожидание health → post-снимок → predicate smoke → журнал →
  `disk audit`/`cleanup`/`apply` → rollback dry-run → гигиена → сборка результата.
- `UNIT_RC=0`, `FAILS=` (пусто), `TOTAL_ELAPSED_S=202`, `HEALTH_WAIT_S=6`.
