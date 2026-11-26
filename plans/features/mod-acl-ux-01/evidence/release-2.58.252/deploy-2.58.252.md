# Деплой 2.58.252 (MOD-ACL-UX-01 M1-C) — production

- **Кандидат:** `b5bb71c7a6e89bbf13de88b6f013725dcf633563`, tree `5d6fc9634c13646f34924a213ebe0a07cf4f19d9`,
  ветка `release/mod-acl-m1c-2.58.252` (upstream = HEAD).
- **База/откат:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` (2.58.251).
- **Авторизация:** `plans/features/mod-acl-ux-01/evidence/release-2.58.252/delta-review-r1.md`,
  sha256 `7a7e570b24d23ff70e10d5114032c8e9a92fa80db6c819e16e66582ed568f8bb` (совпал при проверке),
  verdict `APPROVED_FOR_DEPLOY`, Reviewer session `ses_dea861824ffeu1NBvspR5ZtCb4`.
- **Режим:** один recon (read-only) + один основной прогон (transient unit `ops-258252`, `--wait`).
  Клиентский SSH-сеанс был прерван перезапуском среды, но unit продолжил работу; повторного деплоя не было.
  После прогона — только read-only до-проверки фактов (см. §10). Merge, смена модели и чужие площадки не выполнялись.
- **Время:** 26.11.2026, UTC 08:44:35 → 08:57:09 (основной прогон 761 s).
- **Вердикт:** `DEPLOY_OK`; единственный сбой первого прогона — harness `post_snapshot` (тип аргумента asyncpg),
  исправлен и перезапущен read-only, продукт не затронут.

```json
{
  "release": "2.58.252",
  "module": "MOD-ACL-UX-01 M1-C",
  "deployed_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
  "tree": "5d6fc9634c13646f34924a213ebe0a07cf4f19d9",
  "previous_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "previous_version": "2.58.251",
  "branch": "release/mod-acl-m1c-2.58.252",
  "remote_ref_matches": true,
  "base_is_ancestor": true,
  "verdict": "DEPLOY_OK",
  "timings": {
    "deploy_start": "2026-11-26T08:44:35Z",
    "backup_create_s": 613.2,
    "backup_meta_quickcheck_s": 122.9,
    "manifest_deployed_at": "2026-11-26T08:56:57.258795Z",
    "restart": "2026-11-26T08:56:57Z",
    "unit_active_enter": "Thu 2026-11-26 08:57:02 UTC",
    "process_started_at": "2026-11-26T08:57:06.810691+00:00",
    "elapsed_to_health_252_s": 754,
    "script_total_s": 761
  },
  "manifest": {
    "schema": 1, "effect": "deploy", "deployer": "devops-2.58.252",
    "deployed_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
    "version": "2.58.252",
    "previous_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
    "previous_version": "2.58.251",
    "dirty_tracked": false,
    "bytes_owner": "adminbot:adminbot 644",
    "checks": {"deployed_sha": true, "previous_sha": true, "previous_version": true,
               "version": true, "dirty_tracked": true, "effect": true, "bad": []}
  },
  "health": {
    "local": {"code": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.252\"}", "cache_control": "no-store"},
    "public": {"code": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.252\"}", "cache_control": "no-store", "http": "2"},
    "api_health": {"code": 200, "body": "{\"status\":\"ok\"}"},
    "api_status": {"code": 200, "bot_version": "2.58.252", "bot_state": "polling",
                   "bot_started_at": "2026-11-26T08:57:06.810691+00:00"}
  },
  "identity": {
    "code": "verified_deployed", "reason": "",
    "deployed_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
    "checkout_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
    "dirty": false, "conflict": [],
    "version_provenance": {"runtime": "2.58.252", "manifest": "2.58.252", "consistent": true},
    "deployed_at": "2026-11-26T08:56:57.258795Z",
    "process_started_at": "2026-11-26T08:57:06.810691+00:00",
    "ordering_by_values": true,
    "identity_record_field_deployed_at_before_process_started_at": null,
    "sources": ["release_manifest", "git_head", "git_cli", "runtime_app_version", "process_start"]
  },
  "service": {
    "ActiveState": "active", "SubState": "running", "NRestarts": 0, "ExecMainStatus": 0,
    "MainPID": 437495, "processes": 1,
    "process": "437495 1 adminbot /var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py",
    "git_dirty_tracked": 0
  },
  "schema_ddl": {
    "user_version": 48, "tables": 130, "schema_migrations": 37, "ddl_objects": 325,
    "ddl_sha16_pre": "b7e42f687420de8c", "ddl_sha16_post": "b7e42f687420de8c",
    "ddl_zero": true, "migrations_applied": 0
  },
  "served_blobs": {
    "services/prompt_text.py": {"blob12": "a2fe44b243fb", "prefix_ok": true, "equals_head_blob": true, "bytes": 9517, "sha256": "550f3e77630a67dc197eb4041cef6e1bb0d0cc2f222b11782b87c7a7ca12b1be"},
    "web/api/prompt_access.py": {"blob12": "f567e6abc05c", "prefix_ok": true, "equals_head_blob": true, "bytes": 8522, "sha256": "5163a452bd772fcbb0725cefa76507ba0d59180d51c03d4c8b6d2f01f657b7f6"},
    "services/prompt_registry.py": {"blob12": "0f4ce403dd4d", "prefix_ok": true, "equals_head_blob": true, "bytes": 285031, "sha256": "db9b21d4de5e67a787873b8687b5bffc4711ae4ad409e4f6ad9045aae67f48b9"},
    "services/prompt_composer.py": {"blob12": "fb73d1455e3e", "prefix_ok": true, "equals_head_blob": true, "bytes": 143507, "sha256": "f156da2636305ed93399938a5b3854a5a1cc8030b26cb48c95ce24a0e4d4bd1f"},
    "services/prompt_release_policy.py": {"blob12": "b382742126fc", "prefix_ok": true, "equals_head_blob": true, "bytes": 238500, "sha256": "8b6ace5388a6e095f5de7776d1ca6c28257b6a9e96010eaeb0c3e68528793214"},
    "services/chat_params.py": {"blob12": "9405cefe8af0", "prefix_ok": true, "equals_head_blob": true, "bytes": 79932, "sha256": "5800bab6e04d2c778eb0ddd526e31f1531f0dc9c2f4255550500371f21613456"},
    "web/api/deps.py": {"blob12": "77473021fcbc", "prefix_ok": true, "equals_head_blob": true, "bytes": 14364, "sha256": "685d84dd844bbf52a774c7dcd8b2283a737421c1403bb875c83fa2af071802e8"},
    "web/app.py": {"blob12": "7e23e45b6a85", "prefix_ok": true, "equals_head_blob": true, "bytes": 27770, "sha256": "1b79c656e4bb82defef5b34ab4d127e11dbfc8c18a86a6a73dcbb142526a1ea2"},
    "web/api/speech.py": {"blob12": "9579099a9ae8", "prefix_ok": true, "equals_head_blob": true, "bytes": 248384, "sha256": "ff0e7adc4166a908e58eaf03606c1687119e3eb23d171d435b4ce2e89c0de770"},
    "web/api/routes.py": {"blob12": "106d683eed7c", "prefix_ok": true, "equals_head_blob": true, "bytes": 401160, "sha256": "606899ac097d3a882b13693860dbe1dad7ad09816dcdd31630eaa88b16700663"},
    "services/access.py": {"blob12": "3bf957fcc87b", "prefix_ok": true, "equals_head_blob": true, "bytes": 35418, "sha256": "6b9427e98c652e722d9aa15e60f407cd873e4841b4de55b7299a9ea8b88d5dbb"},
    "web/app.js": {"blob12": "140a0dd6f85e", "prefix_ok": true, "equals_head_blob": true, "bytes": 2717581, "sha256": "2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6"},
    "web/index.html": {"blob12": "6eeeca285ee3", "prefix_ok": true, "equals_head_blob": true, "bytes": 1535068, "sha256": "97e3734ecac9eab8073104ff588f6d5a4e53782964a5f3357821446e47d1b0a8"}
  },
  "blob_mismatches": [],
  "served_bundle": {
    "app_js_http": 200, "app_js_bytes": 2717581,
    "app_js_served_sha256": "2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6",
    "app_js_equals_disk": true,
    "index_http": 200, "index_served_bytes": 1534942, "index_disk_bytes": 1535068,
    "index_pins_2_58_252": 18, "index_pins_2_58_251": 0, "index_placeholders": 0,
    "byte_delta_explained": "18 подстановок __APP_VERSION__(15) -> 2.58.252(8) = -126 B"
  },
  "openapi": {"pre_paths": 221, "post_paths": 221, "pre_ops": 261, "post_ops": 261,
              "added": [], "removed": []},
  "catalog": {"registry": 659, "groups": 121, "tab_rules": 23, "settings_fields": 477,
              "registry_check_rc": 0,
              "registry_check_line": "CHECK OK: реестр 659 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны.",
              "pre_equals_post": true},
  "settings": {
    "rows": 549, "digest32": "fa749ec2c9486a06db524936579e25e5",
    "digest_pre_equals_post": true,
    "mapped_to_settings_field": 468, "unmapped_no_settings_field": 81,
    "rows_updated_in_window": 0, "chat_profiles_updated_in_window": 0,
    "max_updated_at": "2026-11-25 12:19:45.967309+00:00",
    "note": "81/549 строк не имеют settings_field (PG-only/dynamic); они входят в digest с маркером <unmapped>, поэтому сравнение покрывает все 549 строк"
  },
  "prompt": {
    "factory_constant": "10efa51a8dae", "factory_fingerprint": "10efa51a8dae", "factory_equal": true,
    "seal_integrity": {}, "blocks": 113,
    "blocks_digest_pre": "7fe6de0e3c2713ab", "blocks_digest_post": "7fe6de0e3c2713ab",
    "l1_chars": 21605, "l1_sha12": "ce6931304b24",
    "revisions": 193, "activations": 191,
    "canon_changed_by_this_release": false
  },
  "embedding": {
    "rows": 4, "by_status": {"active": 1, "superseded": 3},
    "active": {"generation_id": 2, "index_name": "graph_facts_vec", "model": "gemini-embedding-001",
               "dims": 3072, "status": "active", "namespace": "default"},
    "model_swap_rows": 0, "rows_pre_equals_post": true, "model_changed": false
  },
  "probe_readonly": {
    "method": "live loopback HTTP к deployed процессу с initData, подписанным deployed BOT_TOKEN; реальные PG-роли; плюс in-process ASGI на deployed коде для формы роли, которой нет в prod-данных",
    "subject": {"block_id": "factcheck.base.single", "pg_key": "prompts.factcheck_system_prompt", "factory_chars": 5123},
    "observed": {
      "no_auth_blocks": 401,
      "blocks": {"admin": {"status": 200, "n": 114, "has_subject": true},
                 "moderator": {"status": 200, "n": 85, "has_subject": false},
                 "hidden_rows": 29},
      "block_detail": {"admin": {"status": 200, "factory_text_equal": true, "effective_text_chars": 4998, "effective_source": "global"},
                       "local_admin": {"status": 200},
                       "moderator": {"status": 403, "detail": "нет права на prompts.factcheck_system_prompt"}},
      "prompt_versions": {"admin": 200, "local_admin": 200, "moderator": 403},
      "prompt_baseline": {"admin": 200, "local_admin": 200, "moderator": 403},
      "prompt_diff": {"admin": 200, "moderator": 403},
      "prompt_source": {"admin": {"status": 200, "body_chars": 5123}, "moderator": {"status": 403}},
      "reset": {"moderator": 403}, "rollback": {"moderator": 403},
      "try": {"moderator": 403, "detail": "нет права на prompts.direct_chat_verbalizer_system_prompt"},
      "meme_post": {"moderator": 403},
      "inspector": {"admin_correlation": 200, "admin_snapshot": 200,
                    "moderator_correlation": 403, "moderator_snapshot": 403},
      "config": {"admin": {"status": 200, "has_subject_key": true, "prompts_occurrences": 36},
                 "moderator": {"status": 200, "has_subject_key": false, "prompts_occurrences": 9}},
      "core_style_expression_moderator": {"core": 200, "style": 200, "expression": 200,
        "why": "default_matrix для character./style. — view_roles [moderator, local_admin]; модератор по дефолту НЕ ограничен на эти документы. Ограничение на них проверено симуляцией явного override (§ simulated)"}
    },
    "simulated": {
      "case": "chat-granted moderator (role_chat=moderator) — такой формы в prod-данных нет; синтетический ctx на deployed коде и реальных данных, без записи в БД",
      "prompt_versions": {"status": 403, "detail": "нет права на prompts.factcheck_system_prompt"},
      "prompt_baseline": {"status": 403, "detail": "нет права на prompts.factcheck_system_prompt"},
      "block_detail": {"status": 403, "detail": "нет права на prompts.factcheck_system_prompt"},
      "core": {"status": 403, "detail": "нет права на character.core"},
      "style": {"status": 403, "detail": "нет права на style.policy"},
      "expression": {"status": 403, "detail": "нет права на character.expression"},
      "try": {"status": 403, "detail": "нет права на prompts.direct_chat_verbalizer_system_prompt"},
      "inspector_correlation": {"type": "PromptTextDenied", "status": 403},
      "inspector_mask_direct": {
        "text_restricted": "global_admin_only_no_key_provenance",
        "system_empty": true, "message_text_empty": true,
        "chars_preserved": true, "checksum_preserved": true,
        "admin_allow_text_system_chars": 5123,
        "note": "прямой вызов deployed _inspector_exact с фиктивной записью кольца; в живом процессе non-global inspector-актора и его записи кольца нет, поэтому наблюдаемо только 403"
      }
    },
    "honest_limit": "В prod-данных единственный chat-грант — local_admin (1313107079, chat -1002661910336); он видит prompt-текст по матрице. Chat-granted moderator и матричный override на character./style. отсутствуют; создавать их запрещено, поэтому эти две формы проверены read-only симуляцией на deployed коде."
  },
  "journal": {
    "deploy_window": {"since": "2026-11-26T08:44:35Z", "lines": 1407,
      "priority_err_at_check": 0, "error_lines_at_check": 0, "critical": 0,
      "tracebacks": 1, "warnings": 24,
      "traceback_note": "единственный traceback — 08:53:36, ДО рестарта: services.initiative_observer B01, LLMBadResponseError finish_reason=length (truncated_reasoning), фоновый LLM-вызов",
      "prompt_text_denied_info": 1},
    "post_restart": {"since": "2026-11-26T08:56:57Z", "lines_at_check": 555,
      "priority_err_at_check": 0, "tracebacks": 0, "http_500": 0,
      "critical": 0, "prompt_text_denied_info": 1,
      "scope_degraded": 0, "database_locked": 0,
      "warning_classes": {"services.summary_memory": 1, "services.anticliche_worker": 1,
                          "services.mca_vision": 1, "services.mca_events": 1},
      "error_class_later": {"count": 2, "logger": "services.anticliche_worker",
        "text": "sources_unavailable / wikipedia fetch_error", "at": "2026-11-26T09:02:07Z",
        "pre_existing": true,
        "evidence": "тот же класс 32 раза с 20.11.2026; до этого релиза — 25.11 23:04 и 26.11 00:33; кодом релиза не затронут"},
      "non_anticliche_error_or_critical": 0,
      "PromptTextDenied_escaped_500": 0},
    "warnings_known": "summary_memory (embedding superseded/FTS-only) — известный класс; anticliche/mca_vision/mca_events — фоновые WARNING"
  },
  "secrets_scan": {
    "env_values_checked": 18, "hits": 2, "real_secret_hits": 0,
    "matched": [
      {"key": "COBALT_API_URL", "kind": "non-secret URL", "in_journal": true, "in_bundle": false},
      {"key": "TELEGRAM_API_FILES_DIR", "kind": "non-secret directory path", "in_journal": true, "in_bundle": false}
    ],
    "scanned": ["journal", "served app.js", "served index"],
    "note": "совпадения возникли из-за ключей, содержащих API (URL/путь); значение токена/ключа/пароля/DSN не встретилось ни в journal, ни в бандле"
  },
  "backup": {
    "path": "backups/predeploy-258252-20261126T084440Z.db",
    "bytes": 6491832320,
    "sha256": "cadce8301bb395e57fdb6e16fb39009b9fcf3b6b68c3adb9609d9010423e36bd",
    "quick_check": "ok", "user_version": 48, "tables": 130,
    "schema_migrations": 37, "ddl_objects": 325,
    "mode": "600", "owner": "adminbot:adminbot (uid 999, gid 987)",
    "create_s": 613.2, "meta_s": 122.9,
    "method": "sqlite3 Connection.backup(pages=4096) из mode=ro",
    "integrity_recheck_after_companion_cleanup": {"sha256_matches": true, "quick_check": "ok"}
  },
  "disk": {
    "avail_before_bytes": 50338598912,
    "avail_after_cleanup_bytes": 50239385600,
    "deploy_pool_before": 2,
    "cleanup_dry_run": "candidates=1 bytes=6380408832 (predeploy-258250)",
    "cleanup_applied": "deleted=1 bytes_freed=6380408832 skipped=0 errors=0",
    "deploy_pool_after": {"count": 2, "files": ["predeploy-258251-20261126T002528Z.db (6392504320 B)",
                                                "predeploy-258252-20261126T084440Z.db (6491832320 B)"]},
    "second_dry_run": "candidates=0 bytes=0",
    "audit_total_bytes": 25297924413,
    "companions_removed": ["predeploy-258252-20261126T084440Z.db-shm (32768 B)",
                            "predeploy-258252-20261126T084440Z.db-wal (0 B)"],
    "daily_backup_untouched": "local_database_20261126.db (6024720384 B)"
  },
  "rollback": {
    "executed": false, "needed": false,
    "code_only_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
    "dry_run_rc": 0,
    "manifest_sha_before": "da762f2b1b92c6bd4bc797b22217992ee8809159ffff737e81485d2f1b25c0e8",
    "manifest_sha_after": "da762f2b1b92c6bd4bc797b22217992ee8809159ffff737e81485d2f1b25c0e8",
    "would_revert": "M1-C: services/prompt_text.py, web/api/prompt_access.py, стражи в prompt_registry/composer/release_policy/chat_params, TextScope в deps.py, reset-middleware в app.py, 403-границы speech/routes/meme, UI error states в web/app.js/index.html; APP_VERSION 2.58.252 -> 2.58.251",
    "would_not_revert": "схему (v48 не менялась), DDL (0), миграции (0), флаги (0), пользовательские настройки (0 строк updated в окне), prompt-канон (не менялся), эмбеддинг-поколения и векторы (swap 0), media и историю сообщений"
  },
  "hygiene": {
    "ops_units_after": "none",
    "bot_processes": 1,
    "root_owned_pyc": 0,
    "temp_dirs_after": "TMP_CLEAN",
    "stray_processes": 0
  },
  "deviations": [
    "Клиентский SSH прерван перезапуском среды; transient unit продолжил и завершил деплой (Result=success, ExecMainStatus=0). Повторного деплоя/второго checkout не было.",
    "Первый harness-прогон: post_snapshot упал на asyncpg (передан ISO-string вместо datetime для $1); продукт не затронут. Скрипт исправлен (datetime), post-снимок повторён read-only; значения ниже из успешного повтора.",
    "Первая версия probe обрезала тела ответов до 6000 байт, из-за чего blocks/config/source дали ложные 0/false; повтор с полными телами подтвердил фактическое поведение (дефекта продукта нет).",
    "Для реального модератора (134812796, без chat-гранта) core/style/expression возвращают 200: default_matrix этих категорий — [moderator, local_admin]. Требование «docs 403» проверено симуляцией явного override, а не выдачей реального 403.",
    "Inspector text_restricted наблюдаем только у inspector-способного non-global актора; такого актора и его записи кольца в prod нет. Живой модератор получает 403 на Inspector; маскировка доказана прямым вызовом deployed _inspector_exact (симуляция).",
    "81/549 строк bot_settings не имеют settings_field; digest включает их с маркером <unmapped>, pre == post.",
    "Создание бэкапа заняло 613.2 s (у 2.58.251 — 20.4 s) при том же методе; бэкап проверен (quick_check ok, sha256, повторная проверка после удаления companions). Причина не исследовалась: диск/целостность в порядке, продукт не затронут.",
    "/api/status отдаёт bot.state=polling (не running); unit active/running, health 200."
  ]
}
```

## 1. Приёмка кандидата и pre-flight

| Шаг | Результат |
|---|---|
| Локальная сверка | `git rev-parse HEAD` = `b5bb71c7a…`, tree `5d6fc9634…`, worktree clean |
| Хеш авторизации | delta-review-r1.md sha256 = `7a7e570b…f8bb` — совпал |
| upstream | `origin/release/mod-acl-m1c-2.58.252` = `b5bb71c7a…` |
| предок | `merge-base --is-ancestor ffdc6eadf… b5bb71c7a…` rc 0 |
| recon (08:40Z, read-only) | `ffdc6eadf` / 2.58.251, detached, dirty 0; unit active/running, NRestarts=0, MainPID 301020; `/healthz` local+public 200 2.58.251 + no-store; OpenAPI 221/261; free 50 345 459 712 B; deploy-пул 2 |
| сверка в прогоне | fetch → remote SHA; `SHA^{tree}` = `5d6fc9634…`; checkout `--detach` rc 0; HEAD = SHA; `APP_VERSION=2.58.252`; tracked dirty 0 |
| дельта | 81 файл; product-код — `services/prompt_text.py`, `web/api/prompt_access.py`, стражи в `prompt_registry/composer/release_policy/chat_params`, `deps.py`, `app.py`, `speech.py`, `routes.py`, `access.py`, `web/app.js/index.html`; `migrations/` 0; новые флаги 0; новые endpoints 0 |
| владение | изменённые пути и новые каталоги + `.git` возвращены `adminbot:adminbot`; `.deploy/release.json` — `adminbot:adminbot 644` |

## 2. Бэкап, манифест, рестарт

- Бэкап: `backups/predeploy-258252-20261126T084440Z.db` — **6 491 832 320 B**,
  sha256 `cadce8301bb395e57fdb6e16fb39009b9fcf3b6b68c3adb9609d9010423e36bd`,
  `quick_check=ok`, v48, 130 таблиц, 37 миграций, 325 объектов, `600 adminbot:adminbot`;
  создание 613.2 s, meta+quick_check 122.9 s (`Connection.backup(pages=4096)` из `mode=ro`).
- Манифест: `deployed_at 2026-11-26T08:56:57.258795Z`, `deployed_sha=b5bb71c7a…`,
  `previous_sha=ffdc6eadf…`, `previous_version=2.58.251`, `dirty_tracked=false`,
  `effect=deploy`, `deployer=devops-2.58.252`; все поля сверены (bad=[]).
- Рестарт: `systemctl restart admin_bot` rc 0; ActiveEnter 08:57:02Z; процесс стартовал
  08:57:06.810691Z; `/healthz` = 2.58.252 через ~754 s от начала прогона (ожидание после
  рестарта — секунды; основное время ушло на бэкап).

## 3. Post-deploy: health, identity, сервис, схема

| Проверка | Значение |
|---|---|
| HTTP | local `/healthz` **200** `{"status":"ok","version":"2.58.252"}` + `no-store`; public HTTP/2 **200**, тот же body + `no-store`; `/api/health` **200** `{"status":"ok"}` |
| Auth | `/api/status` с валидным initData владельца → **200**, `bot.version=2.58.252`, `bot.state=polling`, `started_at=08:57:06.810691Z`; без initData `/api/speech/blocks` → **401** |
| Identity | `collect_identity(process_started_at=status.started_at)` → **`verified_deployed`**, `conflict=[]`; `deployed_sha == checkout_sha == HEAD`; `dirty=false`; `version_provenance runtime=manifest=2.58.252, consistent=true`; `deployed_at 08:56:57.258` < `process_start 08:57:06.810` |
| Сервис | `active/running`, `ExecMainStatus=0`, **`NRestarts=0`**, MainPID 437495, **1** процесс `bot.py` (ppid 1, user adminbot); стрей-процессов 0 |
| Схема | v48, 130 таблиц, 37 миграций, 325 объектов; `ddl_sha16` pre == post (`b7e42f687420de8c`) ⇒ **DDL 0**; миграций 0; tracked dirty 0 |

## 4. Выложенный код и маршруты

- Все 13 блобов совпали с review-префиксами (0 mismatches) и побайтно равны git-блобам `HEAD`
  (`git hash-object` == `HEAD:path`); ключевые: `services/prompt_text.py a2fe44b2…`,
  `web/api/prompt_access.py f567e6ab…`, `services/prompt_registry.py 0f4ce403…`,
  `web/api/routes.py 106d683e…`, `web/app.js 140a0dd6…`, `web/index.html 6eeeca28…`.
- `web/app.js`: 200, 2 717 581 B, served = disk = git-blob = `2ee040c4…60f6`.
- `web/`: 200, **18** пинов `?v=2.58.252`, `2.58.251` — 0, `__APP_VERSION__` — 0;
  served 1 534 942 B vs disk 1 535 068 B = −126 B (18 × (15−8)).
- OpenAPI: 221 путь / 261 операция **до и после**, `added=[]`, `removed=[]` ⇒ новых endpoint нет.

## 5. Каталог, Settings, промпт, эмбеддинг

- Каталог: **659 / 121 / 23**; `gen_param_registry_round1025.py --check` rc 0,
  `CHECK OK`; `Settings` — **477** полей; pre == post.
- Settings: `bot_settings` **549** строк, digest `fa749ec2c9486a06db524936579e25e5`,
  **pre == post**; 468 строк сопоставлены `settings_field`, 81 — без него (PG-only/dynamic)
  и входят в digest с маркером `<unmapped>`; **0** строк с `updated_at` в окне,
  `chat_profiles` — **0** обновлений; максимум `2026-11-25 12:19:45.967309+00:00`.
- Промпт-канон: `FACTORY_SET_SHA256_12` = `factory_set_fingerprint` = **10efa51a8dae**;
  `seal_integrity()` = `{}`; 113 блоков, digest pre == post (`7fe6de0e3c2713ab`);
  L1 `direct.base.l1_planner` — **21 605** символов, sha12 **ce6931304b24**;
  `prompt_revisions` 193, `prompt_activations` 191.
- Эмбеддинг: 4 строки (1 active / 3 superseded), active gen2 `graph_facts_vec`,
  model `gemini-embedding-001`, dim **3072**; `config_revision LIKE 'model_swap:%'` = **0**;
  строки pre == post; модель не менялась.

## 6. Read-only restricted-chat probe (ядро релиза)

Метод: live loopback HTTP к deployed процессу с initData, подписанным deployed `BOT_TOKEN`;
реальные PG-роли; плюс in-process ASGI на deployed коде для формы роли, которой нет в prod-данных.
Записи в БД не было. Субъект: `factcheck.base.single` / `prompts.factcheck_system_prompt`
(factory 5123 символа), чат `-1002661910336`.

**Наблюдаемое (реальные данные):**

| Проверка | admin 5885953495 | local_admin 1313107079 | moderator 134812796 |
|---|---|---|---|
| `/api/speech/blocks` | 200, **114** блоков, субъект есть | — | 200, **85** блоков, субъекта нет (скрыто **29**) |
| `/api/speech/block/factcheck.base.single` | 200, `factory_text` равен, effective 4998 c. | 200 | **403** «нет права на prompts.factcheck_system_prompt» |
| `/api/prompts/…/versions` и `/baseline` | 200 | 200 | **403** |
| `/api/prompts/revisions/diff` и `…/source` | 200; source body 5123 c. | — | **403** |
| `POST /reset`, `/rollback`, `/speech/try`, meme POST | — | — | **403**; `try` называет `prompts.direct_chat_verbalizer_system_prompt` |
| `/api/speech/inspector` (correlation и snapshot) | 200 / 200 | — | **403** |
| `/api/config` | 200, ключ субъекта есть, 36 `prompts.` | — | 200, ключа субъекта нет, 9 упоминаний |
| core/style/expression | 200 | — | **200** (default_matrix этих категорий: `[moderator, local_admin]`) |

**Симулированное (deployed код, реальные данные, без записи):**

| Проверка | Результат |
|---|---|
| chat-granted moderator: versions/baseline/block detail | **403** «нет права на prompts.factcheck_system_prompt» |
| тот же + явный override на `character.core` / `style.policy` / `character.expression` | **403** по каждому ключу (core/style/expression) |
| `POST /speech/try` | **403** «нет права на prompts.direct_chat_verbalizer_system_prompt» |
| inspector correlation | `PromptTextDenied`, status **403** |
| `_inspector_exact(..., allow_text=False)` | `text_restricted=global_admin_only_no_key_provenance`, `system=""`, тексты messages `""`, chars/checksum сохранены; при `allow_text=True` — 5123 c. system |

Честная граница: единственный реальный chat-грант — `local_admin`, и он по матрице видит prompt-текст;
chat-granted moderator и override на character/style в prod отсутствуют, создавать их запрещено.
Поэтому именно эти две формы доказаны симуляцией на deployed коде, а всё остальное — наблюдаемыми
статусами реальных аккаунтов.

## 7. Журнал и секреты

| Метрика | Значение |
|---|---|
| окно деплоя | 08:44:35Z .. ~09:00Z, **1407** строк; priority ERR на момент проверки **0**; CRITICAL **0** |
| traceback | **1**, 08:53:36Z — **до** рестарта: `initiative_observer` B01, `LLMBadResponseError finish_reason=length` |
| WARNING | 24; классы известные (summary_memory, anticliche, mca_vision, mca_events, initiative) |
| после рестарта | 555 строк на момент проверки: traceback **0**, HTTP 500 **0**, `scope degraded` **0**, `database is locked` **0** |
| `prompt text denied` | 1 INFO-строка (`/api/speech/try`), ровно ожидаемое поведение; `PromptTextDenied` как 500 — **0** |
| поздние ERROR | 2 строки 09:02:07Z `services.anticliche_worker` — `sources_unavailable` / `wikipedia fetch_error`; **класс предсуществующий**: 32 случая с 20.11, в т.ч. 25.11 23:04 и 26.11 00:33; кодом релиза не затронут |
| секреты | 18 значений `.env`; 2 совпадения — `COBALT_API_URL` (URL) и `TELEGRAM_API_FILES_DIR` (путь), **не секреты**; токен/ключ/пароль/DSN — **0** в journal и бандле |

## 8. Бэкап, диск, уборка

- До: свободно **50 338 598 912 B**, deploy-пул 2.
- Новый бэкап: 6 491 832 320 B, sha `cadce830…36bd`, `quick_check=ok`, 600 adminbot.
- Dry-run: 1 кандидат — `predeploy-258250` (6 380 408 832 B).
- `--apply`: deleted 1, freed 6 380 408 832 B, skipped 0, errors 0; пул **3 → 2**:
  `predeploy-258251` + `predeploy-258252`. Повторный dry-run: **candidates=0**.
- `disk audit`: total **25 297 924 413 B**; `deploy_backup` — два файла; daily
  `local_database_20261126.db` не тронут.
- Companions нового бэкапа (`-shm` 32 768 B, `-wal` 0 B) удалены после проверки;
  повторная проверка `.db`: sha256 совпал, `quick_check=ok`.
- После: свободно **50 239 385 600 B** (на момент meta); уборка `/var/tmp/rel252*` — **TMP_CLEAN**,
  transient unit `ops-258252` собран, root-owned `.pyc` — 0, стрей-процессов — 0, `bot.py` — 1.

## 9. Готовность отката

```bash
cd /var/www/admin_bot
git checkout --detach ffdc6eadf38b479509b68ba653b6b0b50200774b   # 2.58.251
venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

- `--effect rollback --dry-run` → **rc 0**, `.deploy/release.json` не изменён
  (sha256 до == после: `da762f2b…c0e8`).
- **Вернёт:** M1-C-код (prompt_text/prompt_access, стражи, TextScope/middleware, 403-границы,
  UI error states) и `APP_VERSION` 2.58.252 → 2.58.251.
- **Не вернёт / не затронет:** схему (v48), DDL (**0**), миграции (**0**), флаги (**0**),
  `requirements.txt`, пользовательские настройки (**0** строк updated), prompt-канон
  (не менялся), эмбеддинг-поколения/векторы (swap 0), media и историю сообщений.

## 10. Отклонения и ограничения

1. **SSH-клиент прерван** перезапуском среды; unit продолжил и завершил деплой
   (`Result=success`, `ExecMainStatus=0`). Второго checkout/деплоя не было.
2. **Первый `post_snapshot` упал** на asyncpg: ISO-строка вместо `datetime` для `$1`.
   Продукт не затронут; скрипт исправлен, снимок повторён read-only — значения §3/§5 из успешного повтора.
3. **Первая версия probe** обрезала тела до 6000 B → ложные 0/false в blocks/config/source.
   Повтор с полными телами подтвердил фактическое поведение; дефекта продукта нет.
4. **core/style/expression для модератора — 200** по default_matrix (`[moderator, local_admin]`).
   Требование «docs 403» проверено симуляцией явного override, а не подменой наблюдаемого 403.
5. **Inspector text_restricted** в живом процессе недостижим: нет non-global inspector-актора
   и его записи кольца. Живой модератор получает 403; маскировка доказана прямым вызовом
   deployed `_inspector_exact` (симуляция).
6. **81/549** строк `bot_settings` без `settings_field`; digest включает их с маркером,
   pre == post, поэтому сравнение покрывает все строки.
7. **Бэкап 613.2 s** против 20.4 s у 2.58.251 при том же методе; целостность и sha256 проверены,
   свободного места достаточно, продукт не затронут. Причина отдельно не исследовалась.
8. `/api/status` отдаёт `bot.state=polling`; unit active/running, health 200.
9. Read-only до-проверки после основного прогона (identity/status, probe v2, journal/history,
   backup integrity) выполнялись отдельными короткими сессиями; деплой-прогон был один.

## 11. Точные команды

```powershell
# 1) recon (один коннект, read-only)
ssh -i "$env:USERPROFILE\.ssh\adminbot_vps" -o BatchMode=yes -o ConnectTimeout=15 root@192.255.209.205 `
  "printf %s <b64> | base64 -d > /var/tmp/rel252/recon.py && cd /var/www/admin_bot && \
   PYTHONDONTWRITEBYTECODE=1 venv/bin/python /var/tmp/rel252/recon.py; rm -rf /var/tmp/rel252"

# 2) основной прогон: payload.tgz -> /var/tmp/rel252, transient unit, --wait
ssh ... root@192.255.209.205 'mkdir -p /var/tmp/rel252 && printf %s <b64> | base64 -d \
  > /var/tmp/rel252/payload.tgz && tar -xzf /var/tmp/rel252/payload.tgz -C /var/tmp/rel252 && \
  chmod 0755 /var/tmp/rel252/deploy252.sh && systemd-run --unit=ops-258252 --wait --collect \
    --property=RuntimeMaxSec=2400 --property=WorkingDirectory=/var/www/admin_bot \
    --property=Environment=HOME=/root --property=Environment=PYTHONDONTWRITEBYTECODE=1 \
    --property=StandardOutput=append:/var/tmp/rel252/run.log \
    --property=StandardError=append:/var/tmp/rel252/run.err \
    /bin/bash /var/tmp/rel252/deploy252.sh; cat /var/tmp/rel252/fails.txt; \
  gzip -c /var/tmp/rel252/result.json | base64 -w0'

# 3) read-only до-проверки (post-снимок, probe v2, identity/journal, backup integrity)
ssh ... 'bash /var/tmp/rel252b/run2.sh'   # + отдельные короткие сессии §10.9
```

- Внутри основного unit: pre-факты → fetch/сверка SHA+tree+ancestry → detached checkout →
  владение → pre-снимок (новый код, данные не менялись) → бэкап → manifest → restart →
  ожидание health → post-снимок → probe → blobs/bundle/journal/secrets/disk/rollback/hygiene → сборка.
- `UNIT_RC=0`, `FAILS=post_snapshot` (исправлен), `TOTAL_ELAPSED_S=761`.

## 12. Что не проверено

Живой Telegram/WebView, живой групповой чат с chat-granted moderator (формы нет в данных),
реальный PG-отказ/401 Telegram (стабы), полный 23k-набор тестов (как и в ревью).
Production-наблюдение ACL-поведения на реальной ограниченной роли остаётся в рамках
естественной эксплуатации; технические границы этого релиза подтверждены выше.
