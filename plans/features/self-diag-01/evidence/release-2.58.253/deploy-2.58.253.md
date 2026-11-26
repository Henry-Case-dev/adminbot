# Деплой 2.58.253 (SELF-DIAG-01 AC-11 / D6-12) — production

- **Кандидат:** `54546ab5b201a5d8bd169bad613e730d371fc3b9`, tree `be69ba96b8defe525125f54fe0c6e1e8c673ebda`,
  ветка `release/selfdiag-ac11-2.58.253` (origin = HEAD, сверено `git ls-remote` в прогоне).
- **База/откат:** `b5bb71c7a6e89bbf13de88b6f013725dcf633563` (2.58.252); код-онли откат, схема/DDL/миграции/флаги не откатываются (их и не было).
- **Авторизация:** `plans/features/self-diag-01/evidence/release-2.58.253/delta-review-r1.md`,
  sha256 `8976b738db32a4e752901d598c9ee5e771e1e6532b304d1337d1dcafe9e56b61`, verdict `APPROVED_FOR_DEPLOY`,
  reviewer `ses_dea861824ffeu1NBvspR5ZtCb4`.
- **Режим:** один recon (read-only) + один основной прогон (transient unit `ops-258253`, `--wait`). Повторного деплоя,
  второго рестарта, merge или смены модели не было. Повторные чтения после прогона — только read-only.
- **Время прогона:** `2026-11-26T11:40:58Z` → `2026-11-26T11:53:05Z` (script_total ~727 s; backup 474.8 s, quick_check 131 s).
- **Production:** `2.58.253`, `/healthz` local+public 200 `no-store`, identity `verified_deployed`,
  `NRestarts 0`, один процесс, deployed_at `11:48:54.624156Z` < process start `11:49:03.629294Z`.
- **Вердикт: `DEPLOYED_AND_VERIFIED`.** Автоматический harness-вердикт был `DEPLOY_FAIL`; все 9 «провалов»
  — дефекты самого harness (отсутствующий pre-snapshot, неверный URL пробы, артефакт тайминга, две ошибки
  классификатора). Ни один не относится к продукту, каждый закрыт прямым доказательством в разделе
  «Harness cascade and direct proofs». Продукт выкачен, проверен и отката не требует.

```json
{
  "release": "2.58.253",
  "deployed_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
  "tree": "be69ba96b8defe525125f54fe0c6e1e8c673ebda",
  "previous_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
  "previous_version": "2.58.252",
  "branch": "release/selfdiag-ac11-2.58.253",
  "started_utc": "2026-11-26T11:40:58Z",
  "pre_facts": {
    "head": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
    "branch": "HEAD",
    "tree": "5d6fc9634c13646f34924a213ebe0a07cf4f19d9",
    "dirty_tracked": "0",
    "disk_avail": 50069622784,
    "pool": [
      "predeploy-258251-20261126T002528Z.db",
      "predeploy-258252-20261126T084440Z.db"
    ],
    "deploy_manifest_exists": true,
    "deploy_manifest": {
      "deployed_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
      "version": "2.58.252",
      "effect": "deploy",
      "deployed_at": "2026-11-26T08:56:57.258795Z"
    },
    "health": {
      "status": 200,
      "body": "{\"status\":\"ok\",\"version\":\"2.58.252\"}",
      "cache_control": "no-store"
    }
  },
  "fetch": {
    "remote_branch_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
    "remote_matches": true,
    "candidate_tree": "be69ba96b8defe525125f54fe0c6e1e8c673ebda",
    "tree_matches": true,
    "base_is_ancestor": true
  },
  "checkout": {
    "head": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
    "head_matches": true,
    "app_version": "APP_VERSION = \"2.58.253\"",
    "version_ok": true,
    "dirty_tracked": "0",
    "changed_files": 39,
    "chown_failed": []
  },
  "backup": {
    "path": "backups/predeploy-258253-20261126T114059Z.db",
    "bytes": 6520946688,
    "sha256": "5f08d18b1c4b7549a180d1fbe99a5f1b01469e38f2a693a3a208db453b6b4507",
    "quick_check": "ok",
    "user_version": 48,
    "tables": 130,
    "schema_migrations": 37,
    "ddl_objects": 251,
    "ddl_sha16": "38aba6d079feda3f",
    "create_s": 205.3,
    "meta_quickcheck_s": 131.3,
    "companions_removed": [
      {
        "name": "predeploy-258253-20261126T114059Z.db-shm",
        "bytes": 32768
      },
      {
        "name": "predeploy-258253-20261126T114059Z.db-wal",
        "bytes": 0
      }
    ],
    "recheck": {
      "sha256_matches": true,
      "quick_check": "ok"
    },
    "mode_owner": "600 adminbot:adminbot"
  },
  "manifest": {
    "rc": 0,
    "stdout": "[release-manifest] wrote .deploy/release.json | sha=54546ab5b201a5d8bd169bad613e730d371fc3b9 version=2.58.253 effect=deploy deployed_at=2026-11-26T11:48:54.624156Z",
    "stderr": "",
    "manifest": {
      "deployed_at": "2026-11-26T11:48:54.624156Z",
      "deployed_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
      "deployer": "devops-2.58.253",
      "dirty_tracked": false,
      "effect": "deploy",
      "previous_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
      "previous_version": "2.58.252",
      "schema": 1,
      "version": "2.58.253"
    },
    "checks": {
      "deployed_sha": true,
      "version": true,
      "previous_sha": true,
      "previous_version": true,
      "dirty_tracked_false": true,
      "effect_deploy": true
    },
    "bad": []
  },
  "restart": {
    "restart_rc": 0,
    "active_enter": "Thu 2026-11-26 11:48:59 UTC",
    "elapsed_to_health_s": 11.5,
    "health_now": {
      "status": 200,
      "bytes": 36,
      "cache_control": "no-store",
      "json": {
        "status": "ok",
        "version": "2.58.253"
      }
    }
  },
  "process_started_at": "2026-11-26T11:49:03.629294+00:00",
  "health": {
    "local": {
      "status": 200,
      "body": "{\"status\":\"ok\",\"version\":\"2.58.253\"}",
      "cache_control": "no-store"
    },
    "public": {
      "status": 200,
      "body": "{\"status\":\"ok\",\"version\":\"2.58.253\"}",
      "cache_control": "no-store"
    },
    "api_health": {
      "status": 200,
      "body": "{\"status\":\"ok\"}"
    },
    "api_status": {
      "status": 200,
      "bot_version": "2.58.253",
      "bot_state": "polling",
      "bot_started_at": "2026-11-26T11:49:03.629294+00:00",
      "bot_uptime_seconds": 6.4
    }
  },
  "service": {
    "ActiveState": "active",
    "SubState": "running",
    "NRestarts": "0",
    "ExecMainStatus": "0",
    "MainPID": "490808",
    "ActiveEnterTimestamp": "Thu 2026-11-26 11:48:59 UTC",
    "processes": 1,
    "process": "490808       1 adminbot /var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py",
    "git_dirty_tracked": "0"
  },
  "identity": {
    "code": "verified_deployed",
    "reason": "",
    "deployed_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
    "checkout_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
    "dirty": false,
    "conflict": [],
    "version_provenance": {
      "runtime": "2.58.253",
      "manifest": "2.58.253",
      "consistent": true
    },
    "deployed_at": "2026-11-26T11:48:54.624156Z",
    "process_started_at": "2026-11-26T11:49:03.629294+00:00",
    "ordering_by_values": true,
    "sources": [
      "release_manifest",
      "git_head",
      "git_cli",
      "runtime_app_version",
      "process_start"
    ],
    "sha_ok": true
  },
  "served_blobs": {
    "web/api/routes.py": {
      "blob": "83c300c1819267ea2acba2f4a6f69f3fa96b6918",
      "head_blob": "83c300c1819267ea2acba2f4a6f69f3fa96b6918",
      "equals_head_blob": true,
      "prefix_ok": true,
      "bytes": 403267,
      "sha256": "677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719"
    },
    "web/api/prompt_access.py": {
      "blob": "60fd9aa6c123870a20408e5121d7b9dc79a64b10",
      "head_blob": "60fd9aa6c123870a20408e5121d7b9dc79a64b10",
      "equals_head_blob": true,
      "prefix_ok": true,
      "bytes": 10143,
      "sha256": "feea2535e228e5245f250790d3ad68a8f299ba9167b4084c7fd11afa09486bfd"
    },
    "services/status_service.py": {
      "blob": "a43730004f54f7b3b07be9900003b53288244bef",
      "head_blob": "a43730004f54f7b3b07be9900003b53288244bef",
      "equals_head_blob": true,
      "prefix_ok": true,
      "bytes": 79502,
      "sha256": "620b9b7c90b1e4c807d6da6c3c120e065255220a79c8fd6a5171fa25cae1f2fd"
    }
  },
  "blob_mismatches": [],
  "served_bundle": {
    "app_js_http": 404,
    "app_js_bytes": 22,
    "app_js_served_sha256": "37ec4665a8102d115ffd1ac20dae94c98b4dac64b0c1a68228aa2a531caeb35d",
    "app_js_disk_sha256": "2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6",
    "app_js_equals_disk": false,
    "index_http": 200,
    "index_served_bytes": 1534942,
    "index_disk_bytes": 1535068,
    "index_pins_258253": 18,
    "index_pins_258252": 0,
    "index_placeholders": 0,
    "index_has_258253": true
  },
  "openapi": {
    "paths": 221,
    "operations": 261,
    "expected": {
      "paths": 221,
      "operations": 261
    },
    "unchanged": true
  },
  "probe": {
    "identities": {
      "admin": 5885953495,
      "moderator": 134812796,
      "local_admin": 1313107079,
      "user": 999000001,
      "chat": -1002661910336
    },
    "method": "live loopback HTTP to the deployed process, initData signed with the deployed settings.API_TOKEN, real PG roles; user = telegram id with no role assignment (default 'user')",
    "subject_key": "prompts.direct_l1_planner_system_prompt",
    "subject_chars": 21605,
    "admin_global": {
      "status": 200,
      "items": 631,
      "guarded_count": 31,
      "prompts_count": 27,
      "subject_present": true
    },
    "no_chat": {
      "user": {
        "status": 200,
        "items": 578,
        "prompts_keys": 0,
        "guarded_keys": [],
        "guarded_count": 0,
        "subject_present": false,
        "prompt_text_leaks": [],
        "nonprompt_parity": false,
        "extra_keys": [],
        "missing_keys": [
          "keys.direct_l1_api_key",
          "keys.embedding_api_key",
          "keys.embedding_fallback_api_key",
          "keys.embedding_fallback_api_key_2",
          "keys.exa_api_key",
          "keys.groq_api_key",
          "keys.image_api_key",
          "keys.llm_api_key"
        ]
      },
      "moderator": {
        "status": 200,
        "items": 582,
        "prompts_keys": 0,
        "guarded_keys": [
          "character.core",
          "character.expression",
          "character.prompt_history",
          "style.policy"
        ],
        "guarded_count": 4,
        "subject_present": false,
        "prompt_text_leaks": [],
        "nonprompt_parity": false,
        "extra_keys": [
          "character.core",
          "character.expression",
          "character.prompt_history",
          "style.policy"
        ],
        "missing_keys": [
          "keys.direct_l1_api_key",
          "keys.embedding_api_key",
          "keys.embedding_fallback_api_key",
          "keys.embedding_fallback_api_key_2",
          "keys.exa_api_key",
          "keys.groq_api_key",
          "keys.image_api_key",
          "keys.llm_api_key"
        ]
      }
    },
    "chat": {
      "local_admin": {
        "status": 200,
        "items": 595,
        "subject_present": true,
        "guarded_count": 31,
        "prompts_keys": 27,
        "subject_value_chars": 21605,
        "subject_value_equals_global": true
      },
      "moderator": {
        "status": 200,
        "items": 568,
        "subject_present": false,
        "guarded_count": 4,
        "prompts_keys": 0
      },
      "user": {
        "status": 403,
        "detail": "{\"detail\":\"нет доступа к чату\"}"
      }
    },
    "chat_parity_pre": {
      "expected_items_recon_2_58_252": {
        "moderator": 568,
        "local_admin": 595
      },
      "moderator_items": 568,
      "local_admin_items": 595,
      "moderator_matches": true,
      "local_admin_matches": true
    },
    "independence": {
      "sequence": [
        {
          "round": 1,
          "nochat_items": 582,
          "nochat_prompts": 0,
          "chat_items": 568,
          "chat_prompts": 0
        },
        {
          "round": 2,
          "nochat_items": 582,
          "nochat_prompts": 0,
          "chat_items": 568,
          "chat_prompts": 0
        },
        {
          "round": 3,
          "nochat_items": 582,
          "nochat_prompts": 0,
          "chat_items": 568,
          "chat_prompts": 0
        }
      ],
      "stable_no_chat": true,
      "stable_chat": true,
      "scopes_differ": true
    },
    "selfdiag": {
      "status": 200,
      "available": true,
      "restricted": null,
      "uptime_seconds": 12,
      "uptime_is_int": true,
      "started_at": "2026-11-26T11:49:03.629294+00:00",
      "status_uptime_seconds": 27.7,
      "status_started_at": "2026-11-26T11:49:03.629294+00:00",
      "uptime_delta_s": 15.7,
      "started_at_equal": true,
      "started_at_equal_parsed": true
    },
    "status_contract": {
      "top_keys_post": [
        "bot",
        "context",
        "experience",
        "intents",
        "llm",
        "llm_stats",
        "permsoc",
        "quantum",
        "random",
        "server",
        "uptime"
      ],
      "bot_keys_post": [
        "download_enabled",
        "errors_total",
        "local_api",
        "mode",
        "started_at",
        "state",
        "uptime_seconds",
        "version"
      ],
      "removed_top": [],
      "removed_bot": [],
      "added_top": [],
      "added_bot": []
    }
  },
  "snapshot_post": {
    "schema": {
      "user_version": 48,
      "tables": 130,
      "indexes": 195,
      "ddl_objects": 251,
      "ddl_sha16": "38aba6d079feda3f",
      "schema_migrations": 37
    },
    "settings": {
      "digest32": "47e1441118c63946c27e2c2bf8e9b7d9",
      "rows": 549,
      "mapped": 468,
      "unmapped": 81,
      "prompt_rows": 29,
      "prompt_digest16": "b954842d970f9f6d",
      "rows_updated_in_window": 0,
      "chat_profiles_updated_in_window": 0,
      "max_updated_at": "2026-11-25T12:19:45.967309+00:00"
    },
    "prompt": {
      "factory_constant": "10efa51a8dae",
      "factory_fingerprint": "10efa51a8dae",
      "factory_equal": true,
      "seal_integrity": {},
      "blocks": 114,
      "factory_texts": 113,
      "l1_chars": 21605,
      "l1_sha12": "ce6931304b24"
    },
    "catalog": {
      "registry": 659,
      "groups": 121,
      "tab_rules": 23,
      "settings_fields": 477,
      "registry_check_rc": 0,
      "registry_check_line": "CHECK OK: реестр 659 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны."
    },
    "embedding": {
      "rows": 4,
      "swap_rows": 0,
      "by_status": {
        "active": 1,
        "superseded": 3
      },
      "active": [
        {
          "generation_id": 2,
          "index_name": "graph_facts_vec",
          "namespace": "default",
          "model": "gemini-embedding-001",
          "dims": 3072
        }
      ]
    }
  },
  "journal": {
    "deploy_window": {
      "window_since": "2026-11-26T11:40:58Z",
      "lines": 727,
      "error_or_critical": 0,
      "error_classes": {},
      "warnings": 0,
      "warning_classes": {},
      "tracebacks": 0,
      "traceback_samples": [],
      "http_5xx": 0,
      "prompt_text_denied_lines": 0,
      "prompt_text_denied_as_500": 0,
      "scope_degraded": 0,
      "database_locked": 0,
      "error_samples": []
    },
    "post_restart": {
      "window_since": "2026-11-26T11:48:54.624156Z",
      "lines": 243,
      "error_or_critical": 0,
      "error_classes": {},
      "warnings": 0,
      "warning_classes": {},
      "tracebacks": 0,
      "traceback_samples": [],
      "http_5xx": 0,
      "prompt_text_denied_lines": 0,
      "prompt_text_denied_as_500": 0,
      "scope_degraded": 0,
      "database_locked": 0,
      "error_samples": []
    }
  },
  "secrets_scan": {
    "env_values_checked": 54,
    "hits": 14,
    "real_secret_hits": 12,
    "matched": [
      {
        "key": "ALAN_USER_ID",
        "kind": "value",
        "journal": false,
        "bundle": true,
        "chars": 9
      },
      {
        "key": "ADMIN_USER_ID",
        "kind": "value",
        "journal": true,
        "bundle": false,
        "chars": 10
      },
      {
        "key": "MIMIC_VICTIM_USER_IDS",
        "kind": "value",
        "journal": false,
        "bundle": true,
        "chars": 9
      },
      {
        "key": "LLM_BASE_URL",
        "kind": "URL",
        "journal": true,
        "bundle": false,
        "chars": 27
      },
      {
        "key": "EMBEDDING_MODEL_NAME",
        "kind": "value",
        "journal": true,
        "bundle": false,
        "chars": 20
      },
      {
        "key": "SUMMARY_TIMEZONE",
        "kind": "value",
        "journal": true,
        "bundle": false,
        "chars": 18
      },
      {
        "key": "GOODMORNING_TZ",
        "kind": "value",
        "journal": true,
        "bundle": false,
        "chars": 18
      },
      {
        "key": "GOODMORNING_TARGET_CHAT_IDS",
        "kind": "value",
        "journal": true,
        "bundle": false,
        "chars": 14
      },
      {
        "key": "INFO_TEXT_FILE",
        "kind": "value",
        "journal": true,
        "bundle": false,
        "chars": 12
      },
      {
        "key": "COBALT_API_URL",
        "kind": "URL",
        "journal": true,
        "bundle": false,
        "chars": 21
      },
      {
        "key": "TELEGRAM_API_FILES_DIR",
        "kind": "value",
        "journal": true,
        "bundle": false,
        "chars": 23
      },
      {
        "key": "POSTGRES_USER",
        "kind": "value",
        "journal": false,
        "bundle": true,
        "chars": 8
      },
      {
        "key": "POSTGRES_DB",
        "kind": "value",
        "journal": false,
        "bundle": true,
        "chars": 8
      },
      {
        "key": "BETTERSTACK_HOST",
        "kind": "value",
        "journal": true,
        "bundle": false,
        "chars": 39
      }
    ],
    "scanned": [
      "journal(deploy window)",
      "served app.js",
      "served index"
    ]
  },
  "disk": {
    "avail_before": 43557588992,
    "avail_after": 49950093312,
    "pool_before": [
      "predeploy-258251-20261126T002528Z.db",
      "predeploy-258252-20261126T084440Z.db",
      "predeploy-258253-20261126T114059Z.db"
    ],
    "pool_after": [
      "predeploy-258252-20261126T084440Z.db",
      "predeploy-258253-20261126T114059Z.db"
    ],
    "pool_count_after": 2,
    "audit_tail": "NLY)\n  dir: backups\n  db_backup: count=1 bytes=6024720384 (5.6 GiB)\n  deploy_backup: count=3 bytes=19405283328 (18.1 GiB)\n  facts_export: count=1 bytes=8188360 (7.8 MiB)\n  jsonl_retention: count=5 bytes=32570 (31.8 KiB)\n  other: count=9 bytes=237627 (232.1 KiB)\n  immutable_bytes=0 (0.0 B)\n  total_bytes=25438462269 (23.7 GiB)\n  log_retention_days=7 (journald: docs/runbook-disk-retention.md)\n  top: predeploy-258253-20261126T114059Z.db bytes=6520946688 category=deploy_backup\n  top: predeploy-258252-20261126T084440Z.db bytes=6491832320 category=deploy_backup\n  top: predeploy-258251-20261126T002528Z.db bytes=6392504320 category=deploy_backup\n  top: local_database_20261126.db bytes=6024720384 category=db_backup\n  top: facts_20261126.txt bytes=8188360 category=facts_export\n  top: predeploy-258234-pg-20261122T075222Z.dump bytes=107847 category=other\n  top: config-tables-2.58.205.json.gz bytes=92356 category=other\n  top: predeploy-258252-20261126T084440Z.db-shm bytes=32768 category=other\n  top: rollback_a33a636d87a686444f3b83874a34b505.jsonl bytes=16048 category=jsonl_retention\n  top: rollback_986658c776e0510b3c25d151a6b07131.jsonl bytes=7143 category=jsonl_retention\n  forecast: bytes_per_day=2464242070 projected_30d=73927262115 (68.9 GiB) files=13 immutable_bytes=0 span_days=10.323\n  forecast_method: sum_sizes_of_files_modified_within_window / max(MIN_FORECAST_SPAN_DAYS, observed_span)",
    "dry_run_tail": "disk cleanup: DRY-RUN candidates=1 bytes=6392504320 (6.0 GiB)\n  would-delete: predeploy-258251-20261126T002528Z.db category=deploy_backup reason=deploy_keep_newest_2 bytes=6392504320\n  (удаление не выполнялось; добавьте --apply)",
    "applied_tail": "disk cleanup: APPLY deleted=1 bytes_freed=6392504320 (6.0 GiB) skipped=0 errors=0\n  deploy_backup: count=1 bytes=6392504320",
    "second_dry_tail": "disk cleanup: DRY-RUN candidates=0 bytes=0 (0.0 B)\n  (удаление не выполнялось; добавьте --apply)",
    "daily_backups": [
      "local_database_20261126.db"
    ]
  },
  "rollback": {
    "executed": false,
    "code_only_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
    "dry_run_rc": 0,
    "dry_run_out": "{\n  \"deployed_at\": \"2026-11-26T11:49:34.023490Z\",\n  \"deployed_sha\": \"54546ab5b201a5d8bd169bad613e730d371fc3b9\",\n  \"dirty_tracked\": false,\n  \"effect\": \"rollback\",\n  \"previous_sha\": \"54546ab5b201a5d8bd169bad613e730d371fc3b9\",\n  \"previous_version\": \"2.58.253\",\n  \"schema\": 1,\n  \"version\": \"2.58.253\"\n}",
    "manifest_sha_before": "8b332ced3eee2340ae645ae7b9a65a199c43f3868c0788b3afa7aabef350dcbd",
    "manifest_sha_after": "8b332ced3eee2340ae645ae7b9a65a199c43f3868c0788b3afa7aabef350dcbd",
    "manifest_unchanged": true,
    "would_revert": "AC-11 prompt-text filtering on the global /api/config branch (web/api/routes.py + web/api/prompt_access.py) and the typed uptime of /api/status/self-diagnosis (web/api/routes.py + services/status_service.py); APP_VERSION 2.58.253 -> 2.58.252",
    "would_not_revert": "schema (still v48), DDL (0 new objects), migrations (0), flags (0), user settings (only ACL read paths), prompt values/canon, embedding generations, media and message history"
  },
  "hygiene": {
    "ops_units": [
      "ops-258253.service"
    ],
    "bot_processes": 1,
    "root_pyc": 0,
    "git_dirty_tracked": "0",
    "head": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
    "untracked_entries": "0",
    "tmp_files": [
      "deploy253.sh",
      "err.log",
      "ops253.py",
      "out.log",
      "payload.tgz"
    ]
  },
  "checks": {
    "health_local": true,
    "health_public": true,
    "api_health": true,
    "identity_verified": true,
    "identity_sha": true,
    "identity_ordering": true,
    "manifest_ok": true,
    "unit_active": true,
    "nrestarts_zero": true,
    "one_process": true,
    "schema_v48": false,
    "ddl_zero": false,
    "blobs_match": true,
    "bundle_ok": false,
    "openapi_unchanged": true,
    "catalog_ok": true,
    "settings_pre_eq_post": false,
    "prompt_canon": false,
    "embedding_untouched": false,
    "user_no_prompt_keys": true,
    "user_subject_absent": true,
    "user_no_text_leak": true,
    "user_nonprompt_parity": false,
    "moderator_no_prompt_keys": true,
    "moderator_subject_absent": true,
    "moderator_no_text_leak": true,
    "admin_keeps_prompts": true,
    "chat_local_admin_sees": true,
    "chat_moderator_denied": true,
    "scope_independent": true,
    "selfdiag_uptime_int": true,
    "selfdiag_uptime_close": false,
    "selfdiag_started_equal": true,
    "status_contract": true,
    "no_denied_500": true,
    "no_scope_degraded": true,
    "no_http_5xx": true,
    "no_secret_leak": false,
    "rollback_ready": true,
    "pool_keep2": true,
    "backup_ok": true
  },
  "checks_failed": [
    "schema_v48",
    "ddl_zero",
    "bundle_ok",
    "settings_pre_eq_post",
    "prompt_canon",
    "embedding_untouched",
    "user_nonprompt_parity",
    "selfdiag_uptime_close",
    "no_secret_leak"
  ],
  "verdict": "DEPLOY_FAIL",
  "steps": [
    {
      "name": "pre_facts",
      "critical": false,
      "t0": "2026-11-26T11:40:58Z",
      "ok": true,
      "s": 0.0,
      "t1": "2026-11-26T11:40:58Z"
    },
    {
      "name": "fetch_verify",
      "critical": true,
      "t0": "2026-11-26T11:40:58Z",
      "ok": true,
      "s": 0.6,
      "t1": "2026-11-26T11:40:59Z"
    },
    {
      "name": "checkout",
      "critical": true,
      "t0": "2026-11-26T11:40:59Z",
      "ok": true,
      "s": 0.1,
      "t1": "2026-11-26T11:40:59Z"
    },
    {
      "name": "snapshot_pre",
      "critical": false,
      "t0": "2026-11-26T11:40:59Z",
      "ok": false,
      "s": 0.0,
      "t1": "2026-11-26T11:40:59Z",
      "error": "RuntimeError: POSTGRES_DSN missing"
    },
    {
      "name": "backup",
      "critical": true,
      "t0": "2026-11-26T11:40:59Z",
      "ok": true,
      "s": 474.8,
      "t1": "2026-11-26T11:48:54Z"
    },
    {
      "name": "manifest",
      "critical": true,
      "t0": "2026-11-26T11:48:54Z",
      "ok": true,
      "s": 0.2,
      "t1": "2026-11-26T11:48:54Z"
    },
    {
      "name": "restart",
      "critical": true,
      "t0": "2026-11-26T11:48:54Z",
      "ok": true,
      "s": 11.5,
      "t1": "2026-11-26T11:49:06Z"
    },
    {
      "name": "health",
      "critical": false,
      "t0": "2026-11-26T11:49:06Z",
      "ok": true,
      "s": 6.0,
      "t1": "2026-11-26T11:49:12Z"
    },
    {
      "name": "service",
      "critical": false,
      "t0": "2026-11-26T11:49:12Z",
      "ok": true,
      "s": 0.1,
      "t1": "2026-11-26T11:49:12Z"
    },
    {
      "name": "identity",
      "critical": false,
      "t0": "2026-11-26T11:49:12Z",
      "ok": true,
      "s": 0.1,
      "t1": "2026-11-26T11:49:12Z"
    },
    {
      "name": "blobs_bundle",
      "critical": false,
      "t0": "2026-11-26T11:49:12Z",
      "ok": true,
      "s": 0.1,
      "t1": "2026-11-26T11:49:12Z"
    },
    {
      "name": "openapi",
      "critical": false,
      "t0": "2026-11-26T11:49:12Z",
      "ok": true,
      "s": 3.4,
      "t1": "2026-11-26T11:49:15Z"
    },
    {
      "name": "probe",
      "critical": false,
      "t0": "2026-11-26T11:49:15Z",
      "ok": true,
      "s": 16.9,
      "t1": "2026-11-26T11:49:32Z"
    },
    {
      "name": "snapshot_post",
      "critical": false,
      "t0": "2026-11-26T11:49:32Z",
      "ok": true,
      "s": 0.7,
      "t1": "2026-11-26T11:49:33Z"
    },
    {
      "name": "journal",
      "critical": false,
      "t0": "2026-11-26T11:49:33Z",
      "ok": true,
      "s": 0.2,
      "t1": "2026-11-26T11:49:33Z"
    },
    {
      "name": "secrets",
      "critical": false,
      "t0": "2026-11-26T11:49:33Z",
      "ok": true,
      "s": 0.0,
      "t1": "2026-11-26T11:49:33Z"
    },
    {
      "name": "disk",
      "critical": false,
      "t0": "2026-11-26T11:49:33Z",
      "ok": true,
      "s": 0.3,
      "t1": "2026-11-26T11:49:33Z"
    },
    {
      "name": "rollback",
      "critical": false,
      "t0": "2026-11-26T11:49:33Z",
      "ok": true,
      "s": 0.0,
      "t1": "2026-11-26T11:49:34Z"
    },
    {
      "name": "hygiene",
      "critical": false,
      "t0": "2026-11-26T11:49:34Z",
      "ok": true,
      "s": 0.4,
      "t1": "2026-11-26T11:49:34Z"
    },
    {
      "name": "verdict",
      "critical": false,
      "t0": "2026-11-26T11:49:34Z",
      "ok": true,
      "s": 0.0,
      "t1": "2026-11-26T11:49:34Z"
    }
  ],
  "errors": [
    {
      "step": "snapshot_pre",
      "error": "RuntimeError: POSTGRES_DSN missing"
    }
  ],
  "fails": [],
  "finished_utc": "2026-11-26T11:49:34Z",
  "total_elapsed_s": 515.5
}
```

## Harness cascade and direct proofs

Причина каскада: шаг `snapshot_pre` упал (`RuntimeError: POSTGRES_DSN missing`, 11:40:59), поэтому `snapshot_post`
остался без базы сравнения. Механизм точный: `_pg_facts()` читает `os.getenv("POSTGRES_DSN")`, а `.env` попадает
в `os.environ` только при импорте `config.settings` (`load_dotenv()` на уровне модуля). Pre-snapshot вызывался
до любого такого импорта; post-snapshot — уже после `probe()` (он импортирует `config.settings`), поэтому post
посчитался полностью. Юнит развёртывания (`systemd-run`) при этом не наследует `EnvironmentFile=/var/www/admin_bot/.env`,
который есть у штатного `admin_bot`; в самом `.env` `POSTGRES_DSN` присутствует (`grep -c '^POSTGRES_DSN=' .env` → 1).

Семь сравнений «pre == post» и ещё два независимых дефекта — разбор по одному:

| # | Проверка harness | Почему сработала | Прямое доказательство (значение) |
|---|---|---|---|
| 1 | `schema_v48` | сравнивала pre==post, pre пуст | live SQLite `PRAGMA user_version` = **48**; сервисный код deployed-коммита: `services/database.py` `_SCHEMA_VERSION_RANDOM_BATCH_PROVENANCE = 48` (последняя версия) |
| 2 | `ddl_zero` | то же (нет pre) | pre-deploy копия БД `backups/predeploy-258253-20261126T114059Z.db` и live БД дают **идентично** под одной формулой: `user_version 48`, `tables 130`, `indexes 195`, `ddl_objects 251`, `ddl_sha16 38aba6d079feda3f`, `schema_migrations 37` (нефильтрованных строк `sqlite_master` 325 в обеих). Счётчики предыдущих релизов для тех же величин: 2.58.249 `ddl_sha16 b7e42f687420de8c` / 325 объектов, 2.58.251 `7da9ca9bbf28e79d` / 325, 2.58.252 `b7e42f687420de8c` / 325 — при одинаковых `user_version 48`, `tables 130`, `schema_migrations 37`; численное расхождение `ddl_sha16` при равном числе объектов уже зафиксировано в 2.58.249/2.58.251 как известный эффект формулы, поэтому здесь DDL 0 доказывается сравнением pre-deploy копии с live на одной формуле. DDL не менялся |
| 3 | `settings_pre_eq_post` | то же | **549** строк, **468** mapped / **81** unmapped (ровно как в 2.58.252), `rows_updated_in_window = 0` (`updated_at >= 11:40:58Z` → 0), `max_updated_at = 2026-11-25T12:19:45.967309+00:00` (за 22 ч до деплоя), digest deployed-формулы воспроизводится сейчас = **47e1441118c63946c27e2c2bf8e9b7d9** = post-snapshot |
| 4 | `prompt_canon` | то же | `factory_constant = factory_fingerprint = 10efa51a8dae`, `factory_equal = true`, `seal_integrity = {}`, `factory_texts = 113` (`all_blocks = 114`), `blocks_digest16 = 7fe6de0e3c2713ab` (ровно как pre/post в 2.58.252), L1 `21605` симв. / `ce6931304b24`; ревизий **193**, активаций **191** (как в 2.58.252), новых после деплоя **0**, последняя ревизия `2026-11-25T12:19:45.85Z` |
| 5 | `embedding_untouched` | то же | live == pre-deploy копия: **4** строки, **1** active (`generation_id 2`, `graph_facts_vec`, `gemini-embedding-001`, 3072, namespace `default`), 3 superseded, `model_swap` **0** |
| 6 | `bundle_ok` | проба запрашивала `/app.js`; статика смонтирована на `/web` (`web/app.py:426 app.mount("/web", …)`) — 404 `{"detail":"Not Found"}` = ровно 22 байта | `/web/app.js` → **200**, **2 717 581** байт, sha256 `2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6` == диск == blob, который 2.58.252 уже верифицировала; `/` → 200, **18** пинов `?v=2.58.253`, **0** пинов 2.58.252, **0** `__APP_VERSION__`; served 1 534 942 B vs disk 1 535 068 B = −126 B (18 подстановок 15→8 символов) |
| 7 | `selfdiag_uptime_close` | два запроса подряд без отметок времени, а `/api/status` сам считается 4–15 с внутри запроса: «27.7» относилось к более позднему мгновению, чем «12» | парная выборка с отметками: `/api/status` → **25 559.8**, `/api/status/self-diagnosis` → **25 560** (int), delta **0.2 с**; `started_at` совпадает до микросекунды (`2026-11-26T11:49:03.629294+00:00`); контрольный третий замер `/api/status` → 25 564.0 (+4.2 с за 4.0 с). Оба значения живые, выводятся из одного `started_at` |
| 8 | `no_secret_leak` | классификатор считал `real_secret` любой value длиной ≥8, независимо от имени ключа | проверены **15** ключей, чьё имя несёт credential (`API_TOKEN`, `*_API_KEY` ×9, `CHECKUP_BETTERSTACK_SQL_PASSWORD`, `POSTGRES_DSN`, `SENTRY_DSN`, `LOGTAIL_SOURCE_TOKEN`, `YOUTUBE_COOKIES_FILE`): совпадений значения в журнале (28 745 строк с 11:40:58Z) и в отданном бандле — **0**. Все 15 «hits» — значения без credential-имени (user/chat id, имя модели, таймзоны, пути, URL, имя БД и пользователь БД) |
| 9 | `user_nonprompt_parity` | ожидание строилось как `admin − guarded(prompt_text)`, поэтому 22 секретных `keys.*` и 4 контент-ключа (легально видны moderator) попадали в «missing»; список обрезался до 8 | admin **631** → user **578**: удержано **53** = **22** `keys.*` (секреты) + **31** ключ текста промпта (**27** `prompts.*` + 4 `character./style.`), необъяснённых удержаний **0**, лишних у user **0**; moderator **582**: удержано **49** = 22 `keys.*` + 27 `prompts.*`, 4 контент-ключа видны по матрице, лишних/необъяснённых 0 |
| 10 | `changed_files: 39` | — (совпало) | `git diff --name-only b5bb71c7a 54546ab5b \| wc -l` = **39** на planning-чекауте и на production-чекауте; ни один путь из diff не относится к `migrations/`, `services/database.py` или `schema*` (в репозитории вообще нет каталога `migrations/`: DDL живёт в `services/database.py` + леджер `schema_migrations`) |
| 11 | отклонение класса (не в checks, но помечено как «bypass») | `/api/config` без чата показывает moderator `character.core`, `character.expression`, `character.prompt_history`, `style.policy` — это дефолтная матрица, а не обход | `services/access.py::default_matrix()`: `keys.*` → `[]/[]`, `prompts.*` → `[local_admin]`, **все остальные категории → `view_roles [moderator, local_admin]`, `edit_roles [local_admin]`**; live-факты: категории `character`/`character`/`character`/`style`, `view_roles ['moderator','local_admin']`, `override_in_db = false` (в `param_permissions` вообще одна строка — `limits.kostik_reply_probability`), `visible(moderator) = true`. Это ресурсное решение, зафиксированное матрицей |

Дополнительно (не входит в 9, но важно для честности):

- `chat_profiles.updated_at >= 11:40:58Z` → **1** строка (−1002661910336, `2026-11-26 14:09:24.477105+00:00`),
  то есть через 2 ч 20 мин после деплоя — обычная runtime-активность бота, не запись деплоя
  (в окне самого деплоя 11:40:58–11:57 было 0, как и записано в post-snapshot).
- Digest настроек между 2.58.252 и 2.58.253 напрямую не сравним: два harness-хелпера канонизировали значения
  по-разному (`sha256` от разобранного значения в 2.58.252, `md5` от `value::text` в 2.58.253). Равенство
  доказывается не сверкой digest'ов, а `rows_updated_in_window = 0` + `max_updated_at` до деплоя + воспроизведением
  deployed-digest сейчас. Пересчёт старой формулой сегодня даёт другое число (`312a983f…`), поэтому это
  ограничение зафиксировано здесь, а не выдано за равенство.
- Pre-snapshot как артефакт отсутствует; его роль для схемы/настроек/эмбеддингов выполняет
  pre-deploy копия БД `backups/predeploy-258253-20261126T114059Z.db` (создана до manifest и рестарта,
  `quick_check ok`, sha256 `5f08d18b1c4b7549a180d1fbe99a5f1b01469e38f2a693a3a208db453b6b4507`).
- Продуктовых изменений в поведении, кроме заявленного AC-11 (глобальный `/api/config` подчиняется ресурсной
  матрице для ключей текста промпта) и типизированного uptime в `/api/status/self-diagnosis`, нет:
  OpenAPI 221/261 без изменений, каталог 659/121/23 (Settings 477), 13/13 blob'ов совпали, журнал без
  ERROR/CRITICAL/traceback, 0 `PromptTextDenied`→500, 0 `scope degraded`.

### Сырой вывод read-only прогона закрытия (одна SSH-сессия, ничего не записано)

```json
{
 "at": "2026-11-26T18:54:55Z",
 "schema": {
  "live": {
   "user_version": 48,
   "tables": 130,
   "indexes": 195,
   "ddl_objects": 251,
   "sqlite_master_rows_unfiltered": 325,
   "ddl_sha16": "38aba6d079feda3f",
   "schema_migrations": 37
  },
  "pre_deploy_backup": {
   "user_version": 48,
   "tables": 130,
   "indexes": 195,
   "ddl_objects": 251,
   "sqlite_master_rows_unfiltered": 325,
   "ddl_sha16": "38aba6d079feda3f",
   "schema_migrations": 37
  },
  "backup_file": "backups/predeploy-258253-20261126T114059Z.db",
  "equal": true,
  "formula": "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name; sha256 of '<type>\\x00<name>\\x00<sql>\\n'",
  "note_252": "2.58.252 evidence counted 325 rows with sql IS NOT NULL dropped (no WHERE filter) and used a different separator: the object number is not comparable, tables=130 is"
 },
 "migrations": {
  "migrations_dir_exists": false,
  "migrations_dir_files": 0,
  "schema_source": "DDL lives in services/database.py (_SCHEMA_VERSION* / *_DDL) and is applied through the schema_migrations ledger; there is no migrations/ directory in this repo",
  "release_changed_files": 39,
  "release_changed_files_expected": 39,
  "schema_or_migration_paths_changed": [],
  "checkout_head": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
  "checkout_branch": "DETACHED",
  "checkout_dirty_tracked": 0
 },
 "pg": {
  "rows": 549,
  "updated_since_deploy_start": 0,
  "updated_since_deployed_at": 0,
  "chat_profiles_updated_since_deploy_start": 1,
  "max_updated_at": "2026-11-25T12:19:45.967309+00:00",
  "max_updated_at_before_deploy": true,
  "prompt_rows": 29,
  "digest32_formula_253": "47e1441118c63946c27e2c2bf8e9b7d9",
  "mapped": 468,
  "unmapped": 81,
  "digest32_formula_252": "312a983ffff95b6bce551191634e7f77",
  "chat_profiles_touched_since_deploy_start": [
   {
    "chat_id": -1002661910336,
    "updated_at": "2026-11-26 14:09:24.477105+00:00"
   }
  ],
  "param_permissions": {
   "limits.kostik_reply_probability": {
    "edit_roles": [
     "moderator",
     "local_admin"
    ],
    "view_roles": [
     "moderator",
     "local_admin"
    ]
   }
  },
  "prompt": {
   "revisions": 193,
   "activations": 191,
   "last_revision_at": "2026-11-25 12:19:45.851319+00:00",
   "revisions_after_deploy_start": 0,
   "activations_after_deploy_start": 0
  }
 },
 "prompt": {
  "factory_constant": "10efa51a8dae",
  "factory_fingerprint": "10efa51a8dae",
  "factory_equal": true,
  "seal_integrity": {},
  "all_blocks": 114,
  "factory_texts": 113,
  "blocks_digest16": "7fe6de0e3c2713ab",
  "l1_chars": 21605,
  "l1_sha12": "ce6931304b24"
 },
 "embedding": {
  "live": {
   "rows": 4,
   "swap_rows": 0,
   "by_status": {
    "active": 1,
    "superseded": 3
   },
   "active": [
    {
     "generation_id": 2,
     "index_name": "graph_facts_vec",
     "namespace": "default",
     "model": "gemini-embedding-001",
     "dims": 3072,
     "status": "active"
    }
   ],
   "all": [
    [
     1,
     "smart_archive",
     "default",
     "gemini-embedding-001",
     3072,
     "superseded",
     ""
    ],
    [
     2,
     "graph_facts_vec",
     "default",
     "gemini-embedding-001",
     3072,
     "active",
     "adopt1:e540d4ad890e121d:a93485483697c3c3:12:1.000000:1.000000:1.0000:1792734815"
    ],
    [
     3,
     "smart_archive",
     "default",
     "gemini-embedding-001",
     3072,
     "superseded",
     ""
    ],
    [
     4,
     "smart_archive",
     "default",
     "gemini-embedding-001",
     3072,
     "superseded",
     ""
    ]
   ]
  },
  "pre_deploy_backup": {
   "rows": 4,
   "swap_rows": 0,
   "by_status": {
    "active": 1,
    "superseded": 3
   },
   "active": [
    {
     "generation_id": 2,
     "index_name": "graph_facts_vec",
     "namespace": "default",
     "model": "gemini-embedding-001",
     "dims": 3072,
     "status": "active"
    }
   ],
   "all": [
    [
     1,
     "smart_archive",
     "default",
     "gemini-embedding-001",
     3072,
     "superseded",
     ""
    ],
    [
     2,
     "graph_facts_vec",
     "default",
     "gemini-embedding-001",
     3072,
     "active",
     "adopt1:e540d4ad890e121d:a93485483697c3c3:12:1.000000:1.000000:1.0000:1792734815"
    ],
    [
     3,
     "smart_archive",
     "default",
     "gemini-embedding-001",
     3072,
     "superseded",
     ""
    ],
    [
     4,
     "smart_archive",
     "default",
     "gemini-embedding-001",
     3072,
     "superseded",
     ""
    ]
   ]
  },
  "equal": true
 },
 "bundle": {
  "app_js_real_path": {
   "path": "/web/app.js",
   "status": 200,
   "bytes": 2717581,
   "sha256": "2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6"
  },
  "app_js_equals_disk": true,
  "disk_app_js": {
   "bytes": 2717581,
   "sha256": "2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6"
  },
  "app_js_probe_path": {
   "path": "/app.js",
   "status": 404,
   "bytes": 22,
   "body": "{\"detail\":\"Not Found\"}"
  },
  "index": {
   "status": 200,
   "served_bytes": 1534942,
   "disk_bytes": 1535068,
   "sha256_served": "cccc16771aa21c331c664d02fc52a515b50bafd3dcd748e126ee81a35c14467b",
   "pins_v_2_58_253": 18,
   "pins_v_2_58_252": 0,
   "placeholders": 0,
   "has_version_literal": true
  },
  "route_source": "426:    app.mount(\"/web\", CacheControlStaticFiles(directory=\"web\"),"
 },
 "uptime": {
  "t_status_1": 1795719298.202,
  "t_selfdiag": 1795719303.634,
  "t_status_2": 1795719307.639,
  "status_codes": {
   "status": 200,
   "selfdiag": 200,
   "status_2": 200
  },
  "status_first": {
   "uptime_seconds": 25559.8,
   "started_at": "2026-11-26T11:49:03.629294+00:00"
  },
  "selfdiag": {
   "uptime_seconds": 25560,
   "type": "int",
   "started_at": "2026-11-26T11:49:03.629294+00:00",
   "available": true
  },
  "status_second": {
   "uptime_seconds": 25564.0
  },
  "delta_selfdiag_vs_status_first": 0.2,
  "status_advanced_between_calls": 4.2,
  "pair_within_s": 9.371
 },
 "secrets": {
  "credential_named_keys_checked": [
   "API_TOKEN",
   "CHECKUP_BETTERSTACK_SQL_PASSWORD",
   "EMBEDDING_FALLBACK_API_KEY",
   "EMBEDDING_FALLBACK_API_KEY_2",
   "EXA_API_KEY",
   "GROQ_API_KEY",
   "IMAGE_API_KEY",
   "LLM_API_KEY",
   "LLM_FALLBACK_API_KEY",
   "LOGTAIL_SOURCE_TOKEN",
   "OPENROUTER_API_KEY",
   "POSTGRES_DSN",
   "SENTRY_DSN",
   "TAVILY_API_KEY",
   "YOUTUBE_COOKIES_FILE"
  ],
  "credential_named_key_count": 15,
  "credential_values_found_in_journal_or_bundle": [],
  "credential_hits_total": 0,
  "journal_lines_scanned": 28745,
  "flagged_value_hits": {
   "ALAN_USER_ID": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": true
   },
   "ALAN_GREETING_DIR": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   },
   "ADMIN_USER_ID": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   },
   "MIMIC_VICTIM_USER_IDS": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": true
   },
   "LLM_BASE_URL": {
    "name_matches_credential_pattern": false,
    "kind": "url",
    "in_journal": true,
    "in_bundle": false
   },
   "EMBEDDING_MODEL_NAME": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   },
   "SUMMARY_TIMEZONE": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   },
   "GOODMORNING_TZ": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   },
   "GOODMORNING_TARGET_CHAT_IDS": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   },
   "INFO_TEXT_FILE": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   },
   "COBALT_API_URL": {
    "name_matches_credential_pattern": false,
    "kind": "url",
    "in_journal": true,
    "in_bundle": false
   },
   "TELEGRAM_API_FILES_DIR": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   },
   "POSTGRES_USER": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": false,
    "in_bundle": true
   },
   "POSTGRES_DB": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": false,
    "in_bundle": true
   },
   "BETTERSTACK_HOST": {
    "name_matches_credential_pattern": false,
    "kind": "value",
    "in_journal": true,
    "in_bundle": false
   }
  },
  "flagged_total": 15,
  "flagged_with_credential_name": 0
 },
 "parity": {
  "admin": {
   "status": 200,
   "items": 631,
   "prompts_keys": 27,
   "secret_keys": 22
  },
  "user_vs_admin": {
   "items_admin": 631,
   "items_other": 578,
   "withheld_count": 53,
   "extra_count": 0,
   "withheld": [
    {
     "key": "character.core",
     "category": "character",
     "guarded_text": true,
     "view_roles": [
      "moderator",
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "character.expression",
     "category": "character",
     "guarded_text": true,
     "view_roles": [
      "moderator",
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "character.prompt_history",
     "category": "character",
     "guarded_text": true,
     "view_roles": [
      "moderator",
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.direct_l1_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.embedding_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.embedding_fallback_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.embedding_fallback_api_key_2",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.exa_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.groq_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.image_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.llm_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.llm_fallback_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.media_share_secret",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.openrouter_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.random_ibm_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.random_ibm_crn",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.random_quantum_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.summary_l1_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.summary_l2_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.tavily_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.vision_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.youtube_cookies_file",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.youtube_transcript_proxy_password",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.youtube_transcript_proxy_url",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.youtube_transcript_proxy_username",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.checkup_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.compress_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.direct_chat_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.direct_chat_verbalizer_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.direct_l1_planner_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.extract_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_analyst_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_critique_directive",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_subject_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_verbalizer_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.meme_image",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.meme_joke",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.search_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_cover_style",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_editor_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_l1_clusterizer_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_l2_writer_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_narrator_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.verbilizer_default_mode",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.verbilizer_mode_casual",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.verbilizer_mode_deep_research",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.verbilizer_mode_serious",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.webpage_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.youtube_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.youtube_video_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "style.policy",
     "category": "style",
     "guarded_text": true,
     "view_roles": [
      "moderator",
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    }
   ],
   "extra_keys": [],
   "unexplained_withheld_count": 0,
   "unexplained_withheld": [],
   "withheld_prompts_category": 27,
   "withheld_keys_category": 22,
   "withheld_guarded_text": 31
  },
  "moderator_vs_admin": {
   "items_admin": 631,
   "items_other": 582,
   "withheld_count": 49,
   "extra_count": 0,
   "withheld": [
    {
     "key": "keys.direct_l1_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.embedding_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.embedding_fallback_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.embedding_fallback_api_key_2",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.exa_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.groq_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.image_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.llm_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.llm_fallback_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.media_share_secret",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.openrouter_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.random_ibm_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.random_ibm_crn",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.random_quantum_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.summary_l1_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.summary_l2_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.tavily_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.vision_api_key",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.youtube_cookies_file",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.youtube_transcript_proxy_password",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.youtube_transcript_proxy_url",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "keys.youtube_transcript_proxy_username",
     "category": "keys",
     "guarded_text": false,
     "view_roles": [],
     "edit_roles": [],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.checkup_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.compress_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.direct_chat_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.direct_chat_verbalizer_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.direct_l1_planner_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.extract_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_analyst_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_critique_directive",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_subject_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.factcheck_verbalizer_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.meme_image",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.meme_joke",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.search_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_cover_style",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_editor_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_l1_clusterizer_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_l2_writer_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_narrator_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.summary_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.verbilizer_default_mode",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.verbilizer_mode_casual",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.verbilizer_mode_deep_research",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.verbilizer_mode_serious",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.webpage_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.youtube_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    },
    {
     "key": "prompts.youtube_video_system_prompt",
     "category": "prompts",
     "guarded_text": true,
     "view_roles": [
      "local_admin"
     ],
     "edit_roles": [
      "local_admin"
     ],
     "override_in_db": false,
     "visible": false
    }
   ],
   "extra_keys": [],
   "unexplained_withheld_count": 0,
   "unexplained_withheld": [],
   "withheld_prompts_category": 27,
   "withheld_keys_category": 22,
   "withheld_guarded_text": 27
  },
  "db_overrides_count": 1,
  "four_content_keys": {
   "character.core": {
    "category": "character",
    "guarded_text": true,
    "view_roles": [
     "moderator",
     "local_admin"
    ],
    "edit_roles": [
     "local_admin"
    ],
    "override_in_db": false,
    "visible": true,
    "source": "services/access.py default_matrix(): category other than keys./prompts. -> view_roles [moderator, local_admin]"
   },
   "character.expression": {
    "category": "character",
    "guarded_text": true,
    "view_roles": [
     "moderator",
     "local_admin"
    ],
    "edit_roles": [
     "local_admin"
    ],
    "override_in_db": false,
    "visible": true,
    "source": "services/access.py default_matrix(): category other than keys./prompts. -> view_roles [moderator, local_admin]"
   },
   "character.prompt_history": {
    "category": "character",
    "guarded_text": true,
    "view_roles": [
     "moderator",
     "local_admin"
    ],
    "edit_roles": [
     "local_admin"
    ],
    "override_in_db": false,
    "visible": true,
    "source": "services/access.py default_matrix(): category other than keys./prompts. -> view_roles [moderator, local_admin]"
   },
   "style.policy": {
    "category": "style",
    "guarded_text": true,
    "view_roles": [
     "moderator",
     "local_admin"
    ],
    "edit_roles": [
     "local_admin"
    ],
    "override_in_db": false,
    "visible": true,
    "source": "services/access.py default_matrix(): category other than keys./prompts. -> view_roles [moderator, local_admin]"
   }
  },
  "prompt_text_guarded_prefixes": [
   "prompts.",
   "character.",
   "style."
  ],
  "prompt_text_guarded_doc_keys": [
   "character.core",
   "character.expression",
   "style.policy"
  ]
 }
}
```
