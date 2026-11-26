# Деплой 2.58.254 (MOD-ACL-UX-01 MAC-S4-172 egress) — production

- **Кандидат:** `10f389d74674edb7b743384e0a0695e825189f43`, tree `b3f750594762d58d49a03a8283ec4ba6935bbbfe`,
  ветка `release/mod-acl-egress-2.58.254` (origin = этот SHA, сверено `git ls-remote` до checkout).
- **База/откат:** `54546ab5b201a5d8bd169bad613e730d371fc3b9` (2.58.253), code-only.
- **Авторизация:** `plans/features/mod-acl-ux-01/evidence/release-2.58.254/delta-review-r2.md`
  sha256 `e1195cf55c1967bcc0355079a382bc78003e8dede05648c028d2cd34ab4d436f`, verdict `APPROVED_FOR_DEPLOY`,
  candidate `10f389d74`, tree `b3f750594`, code type `de5f6cd0f`, base `54546ab5b`, reviewer `ses_dea861824ffeu1NBvspR5ZtCb4`;
  перепроверен локально: sha256 файла совпал до запуска.
- **Режим:** один recon (read-only, 21:07Z) + один основной прогон (21:15Z → 21:24:04Z: upload + `timeout 2400 bash`).
  Второго checkout, второго рестарта, merge, смены embedding-модели не было: `NRestarts=0`, один процесс, `started_at 21:21:31.898917Z`.
- **Production:** `2.58.254`, `/healthz` local+public 200 `no-store`, identity `verified_deployed`, schema v48 / DDL 0.
- **Вердикт: `DEPLOYED_AND_VERIFIED`.** Откат не требуется. Отклонения harness (не продукта) — раздел 12.

```json
{
  "release": "2.58.254",
  "content": "MAC-S4-172 egress: chat send chokepoint applies log_ring.sanitize before outgoing cleanup; deferred-evidence resume goes through the wrapper; strict allowlist module has zero bare aiogram primitives",
  "deployed_sha": "10f389d74674edb7b743384e0a0695e825189f43",
  "tree": "b3f750594762d58d49a03a8283ec4ba6935bbbfe",
  "previous_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
  "previous_version": "2.58.253",
  "branch": "release/mod-acl-egress-2.58.254",
  "checkout_mode": "detached HEAD at reviewed head",
  "deploy_window_start_utc": "2026-11-26T21:15:00Z",
  "backup_started_utc": "2026-11-26T21:16:19Z",
  "manifest_deployed_at": "2026-11-26T21:21:16.553385Z",
  "process_started_at": "2026-11-26T21:21:31.898917+00:00",
  "health_up_after_s": 7,
  "finished_utc": "2026-11-26T21:24:04Z",
  "manifest": {
    "deployed_sha": "10f389d74674edb7b743384e0a0695e825189f43",
    "version": "2.58.254",
    "previous_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
    "previous_version": "2.58.253",
    "dirty_tracked": false,
    "effect": "deploy",
    "deployer": "devops-2.58.254",
    "schema": 1
  },
  "identity": {
    "verdict": "verified_deployed",
    "checks": {
      "deployed_sha_target": true,
      "deployed_sha_head": true,
      "tree_target": true,
      "version_manifest": true,
      "previous_sha_base": true,
      "previous_version_prev": true,
      "effect_deploy": true,
      "dirty_false": true,
      "health_local_version": true,
      "health_public_version": true,
      "status_version": true,
      "deployed_at_before_process_start": true
    },
    "failed": [],
    "unresolved": []
  },
  "health": {
    "local": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.254\"}", "cache_control": "no-store"},
    "public": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.254\"}", "cache_control": "no-store"},
    "api_health": {"status": 200, "body": "{\"status\":\"ok\"}"}
  },
  "service": {
    "ActiveState": "active",
    "SubState": "running",
    "NRestarts": "0",
    "MainPID": "686533",
    "ActiveEnterTimestamp": "Thu 2026-11-26 21:21:28 UTC",
    "process_count": 1
  },
  "api_status": {
    "http": 200,
    "method": "loopback HTTP to deployed process; initData signed with deployed settings.API_TOKEN; harness user 424242001 (default role user)",
    "bot": {"version": "2.58.254", "state": "polling", "mode": "polling",
            "started_at": "2026-11-26T21:21:31.898917+00:00", "uptime_seconds": 356.0},
    "top_keys": ["bot", "context", "experience", "intents", "llm", "llm_stats", "permsoc", "quantum", "random", "server", "uptime"]
  },
  "schema": {
    "user_version": 48,
    "tables": 129,
    "indexes": 121,
    "ddl_objects": 250,
    "ddl_sha16": "b873022c5c1d2cf6",
    "schema_migrations": 37,
    "schema_migrations_max": 48,
    "pre_from_backup": {"user_version": 48, "tables": 129, "indexes": 121,
                        "ddl_objects": 250, "ddl_sha16": "b873022c5c1d2cf6",
                        "schema_migrations": 37, "schema_migrations_max": 48},
    "ddl_delta": 0,
    "counter_note": "my counter excludes sqlite_% objects (129/250) vs earlier releases' 130/251; pre==post identity is the actual DDL-0 proof"
  },
  "blobs": {
    "services/telegram_send.py": {"sha256": "81b4cbfe351cd457fc110445f694a16e90c0b6458efc272cd196413897096aeb", "bytes": 16795, "match": true},
    "services/direct_chat_service.py": {"sha256": "35f04dc2f78bc86ff21a8eaabcca482c4884b930e1e6362211a3ca63c663b211", "bytes": 1326271, "match": true},
    "web/api/routes.py": {"sha256": "677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719", "bytes": 403267, "match": true},
    "web/app.js": {"sha256": "2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6", "bytes": 2717581, "match": true},
    "services/param_catalog.py": {"sha256": "8e64374a7ed10bed0194b7a34f26b088aa2c13ea5044eda5f38269e274794100", "bytes": 432744, "match": true},
    "tests/test_outgoing_guard_round1022.py": {"sha256": "bce51199f325ace34f21f78e7756cda0c128fff1e7ba29603dcfa5f1c79a20d4", "bytes": 20205, "match": true},
    "tests/test_mod_acl_ux_01_s4_172_egress.py": {"sha256": "160c2ede6f2097a31cd6b8986107928522b78f37de9225c03052a823d4e54231", "bytes": 21030, "match": true},
    "matched": "7/7",
    "serving_note": "for .py files: bytes on disk in the deployed checkout, which the unit started from at 21:21:28Z (file mtime 21:21:16Z <= process start); no HTTP serving of source"
  },
  "openapi": {"paths": 221, "operations": 261, "routes_sha256": "677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719", "routes_matches_pin": true, "new_endpoints": 0},
  "bundle": {
    "app_js": {"served_status": 200, "served_bytes": 2717581,
               "served_sha256": "2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6",
               "disk_sha256": "2ee040c49751f06159c73775c5467398e566b45c9aea4a83ff44f5f31ac460f6",
               "equals_disk": true},
    "index": {"status": 200, "bytes": 1534942, "pins_v_258254": 18, "pins_v_258253": 0,
              "literal_prev_version": 0, "placeholder": 0, "total_pins": 19}
  },
  "catalog": {"registry": 659, "groups": 121, "tab_rules": 23, "settings_fields": 477,
              "registry_check_rc": 0,
              "registry_check_line": "CHECK OK: реестр 659 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны."},
  "settings": {
    "rows": 549,
    "digest32": "aae303c40f91c56f58b9c485c25702fe",
    "digest_formula": "md5(join(sorted(key\\tcategory\\tjsonb_text), '\\n'))",
    "rows_updated_in_window": 0,
    "window_start": "2026-11-26T21:15:00Z",
    "max_updated_at": "2026-11-25T12:19:45.967309+00:00",
    "prompt_rows": 29,
    "prompt_digest16": "368b85de91e539a2"
  },
  "prompt_canon": {"factory_set_sha12": "10efa51a8dae", "factory_texts": 113,
                   "factory_texts_sha16": "66332becee0d319e", "registry_version": "soul1-w3-1",
                   "code_diff_vs_base": []},
  "embedding": {"rows": 4, "by_status": {"active": 1, "superseded": 3},
                "active": [{"generation_id": 2, "index_name": "graph_facts_vec", "namespace": "default",
                            "model": "gemini-embedding-001", "dims": 3072}],
                "pre_equals_post": true, "model_swap": 0},
  "egress_checks": {
    "executed": "in-process on the deployed checkout (module import, no network); the resume probe used a fake bot that recorded calls; plus the two reviewed pytest modules",
    "guard_enabled": true,
    "sanitizer_is_log_ring_sanitize": true,
    "sk_secret_masked": true,
    "bearer_masked": true,
    "bearer_kept_keyword": true,
    "ordinary_string_byte_identical": {"non_colliding_id": true, "chars_in": 167, "chars_out": 167,
                                       "colliding_id": "-1001234567890 -> '-100***67890' (167->165)"},
    "collision_explanation": "production _SECRETS contains a registered secret of length 5 equal to the digit run '12345'; the existing log_ring rule masks it anywhere, including inside a chat id. Not a new rule and not a candidate regression (services/log_ring.py unchanged); ids without that substring pass byte-identical.",
    "resume_probe": {"delivered": true, "sends": 1, "chat_id": 10, "reply_to_message_id": 5,
                     "secret_masked": true, "mask_marker": true},
    "bare_sites_direct_chat_service": [],
    "scanner_selftest": {"wrappers_detected": 0, "bares_detected": 3},
    "module_in_strict_allowlist": true,
    "strict_allowlist": ["services/direct_chat_service.py"],
    "pytest": {"files": ["tests/test_mod_acl_ux_01_s4_172_egress.py", "tests/test_outgoing_guard_round1022.py"],
               "result": "1 failed, 49 passed in 2.77s",
               "failure": "tests/test_outgoing_guard_round1022.py::TestSendPointsCoverage::test_every_send_point_is_registered_or_allowlisted (handlers/prompt_readback.py unregistered send point) — documented base-red, fails identically on the base per assembly (6 base == 6 candidate)"}
  },
  "journal": {
    "post_restart_window": {"since": "2026-11-26T21:21:16Z", "lines": 891,
                            "error_lines": 5, "warning_lines": 5, "tracebacks": 3, "http_5xx": 0,
                            "classes": {"services.anticliche_worker": 3, "services.mca_events": 2,
                                        "services.qnd_diagnostics": 2, "apscheduler.executors.default": 1,
                                        "services.mca_vision": 1, "services.summary_memory": 1}},
    "baseline_3h15m": {"since": "2026-11-26T18:00:00Z", "until": "2026-11-26T21:15:00Z", "lines": 16069,
                       "error_lines": 8, "warning_lines": 145, "tracebacks": 14,
                       "classes": {"services.llm_client": 47, "services.mca_events": 37, "apscheduler.scheduler": 23,
                                   "services.mca_experience_jobs": 16, "services.summary_memory": 10,
                                   "services.embedding_control_plane": 10, "services.cover_style_edit": 3,
                                   "services.qnd_diagnostics": 2, "services.summary_l1_clusterizer": 2,
                                   "services.dream_worker": 1, "services.summary_fact_package": 1,
                                   "services.cover_style_jobs": 1}},
    "attribution": [
      "apscheduler.executors.default traceback 21:21:22 (PID 490808, the OLD process, before restart) = memory_maintenance._tick_experience_review -> mca_experience_jobs; same job family had 16 errors in the baseline",
      "qnd_diagnostics tracebacks (2) = aiosqlite fetchall in qnd_diagnostics._rows; class present in the baseline (2)",
      "mca_events INCIDENT level=ERROR (2) = durable event rows, outcome=success; class present in the baseline (37)",
      "mca_vision WARNING 'drain timeout inflight=2' 21:21:22 = shutdown of the OLD process",
      "anticliche_worker ERROR/WARNING 21:26:32 = external source fetch failure (reason=sources_unavailable / wikipedia), class not in the 3h15m baseline, no changed module in the path"
    ],
    "changed_module_mentions": 0,
    "new_release_related_classes": 0
  },
  "credentials": {
    "scanned_keys": ["API_TOKEN", "CHECKUP_BETTERSTACK_SQL_PASSWORD", "EMBEDDING_FALLBACK_API_KEY", "EXA_API_KEY",
                     "GROQ_API_KEY", "IMAGE_API_KEY", "LLM_API_KEY", "LLM_FALLBACK_API_KEY", "LOGTAIL_SOURCE_TOKEN",
                     "OPENROUTER_API_KEY", "POSTGRES_DSN", "SENTRY_DSN", "TAVILY_API_KEY"],
    "scanned_values": 13,
    "hits_in_journal_and_served_app_js": 0,
    "non_credential_values_excluded_by_key": []
  },
  "backup": {
    "path": "backups/predeploy-258254-20261126T211619Z.db",
    "bytes": 6667157504,
    "sha256": "aed8f4fa2c5a71623ccc36fda81c3e31b22b52d2c11e0ad8409357c486cb22a7",
    "quick_check": "ok",
    "quick_check_seconds": 131.9,
    "sha_seconds": 5.8,
    "user_version": 48,
    "tables": 129,
    "schema_migrations": 37,
    "mode_owner": "600 adminbot:adminbot",
    "companions_removed": ["predeploy-258254-20261126T211619Z.db-shm (32768 B)", "predeploy-258254-20261126T211619Z.db-wal (0 B)"]
  },
  "disk": {
    "apply": {"rc": 0, "deleted": 1, "bytes_freed": 6491865088, "category": "deploy_backup keep=2"},
    "dry_run_after": {"rc": 0, "candidates": 0},
    "deploy_pool": ["predeploy-258253-20261126T114059Z.db", "predeploy-258254-20261126T211619Z.db"],
    "deploy_pool_count": 2,
    "backups_dir": "18G",
    "audit_total_bytes": 19221315901,
    "avail_bytes": 49577631744,
    "use_pct": 51,
    "avail_before_bytes": 49752281088
  },
  "rollback": {
    "target": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
    "target_version": "2.58.253",
    "mode": "code-only: detached checkout + release_manifest --effect rollback + restart",
    "release_manifest_rollback_dry_run_rc": 0,
    "dry_run_out": {"deployed_sha": "10f389d74674edb7b743384e0a0695e825189f43", "version": "2.58.254", "effect": "rollback"},
    "base_commit_present": true,
    "code_diff_files_excl_plans": 35,
    "would_revert": "MAC-S4-172 egress code (services/telegram_send.py, services/direct_chat_service.py, their tests) and the version pins (APP_VERSION 2.58.254 -> 2.58.253)",
    "would_not_revert": "schema v48, DDL (0 new objects), migrations (0), flags (0), settings/prompt values, embedding generations, media and message history, backups"
  },
  "deviations": [
    "First (deploy) run finished all phases rc=0, but the merged result JSON was written into the temp dir that the same script deletes at the end (harness bug). Deploy was NOT repeated: the same state was re-collected read-only at 21:24-21:43Z (no second checkout, no second restart).",
    "Connection budget was exceeded: 9 SSH sessions total (1 recon + 1 deploy run + 7 short read-only verification/cleanup passes) instead of the intended 2, because of the harness write/capture defects above. All 9 authenticated successfully with the same key, no auth failures, no retries after a failed login, sessions spaced >=1 min. No fail2ban ban occurred.",
    "pg chat_profiles window query failed on an asyncpg type (str passed to timestamptz) — harness limitation; the settings window count (0) succeeded.",
    "Long stdout streams were truncated by the local capture; values were re-read in small bounded prints.",
    "table/index/ddl counters differ from earlier releases because sqlite_% objects are excluded; pre==post identity is the DDL-0 evidence.",
    "mapped/unmapped settings counter was dropped: REGISTRY is keyed by env-style names while bot_settings uses dotted pg_keys, so the harness did not join them. Not a gate; the digest plus rows_updated_in_window=0 are the settings evidence.",
    "5-char registered secret collides with a digit run inside one probe chat id (documented above); the same string with a non-colliding id is byte-identical."
  ]
}
```

## 1. Exact procedure and timings

Один recon до старта (21:07:31Z, read-only) дал: HEAD `54546ab5b`, чистый tracked-tree, `.deploy/release.json`
= `54546ab5b`/2.58.253, unit active/running `NRestarts=0`, 1 процесс, `local_database.db` 6358M, backup-пул
`predeploy-258252…` + `predeploy-258253…` (18G), `POSTGRES_DSN` присутствует в `.env` (1 строка), local
`/healthz` на `127.0.0.1:8000` = 200, public 200 `no-store` v2.58.253, `?v=`-пины и версия — как в 2.58.253.

Основной прогон (старт 21:15Z, manifest 21:21:16Z, финиш 21:24:04Z, ~9 мин):

| шаг | что выполнено | результат |
|---|---|---|
| 1 | `pre` snapshot (read-only): git, unit, manifest, health, SQLite schema, PG `bot_settings`, catalog, prompt, embedding, disk, journal за 30 мин | ок, rc=0 |
| 2 | pre-deploy backup `src.backup(dst, pages=4096)` при `mode=ro` → `backups/predeploy-258254-20261126T211619Z.db`, `chown adminbot:adminbot`, `chmod 600` | 6 667 157 504 B, создан 21:16:19Z |
| 3 | verify backup: sha256 + `PRAGMA quick_check` + метаданные | `ok`, 131.9 s |
| 4 | `git fetch --prune origin +refs/heads/release/mod-acl-egress-2.58.254:…`; `git rev-parse origin/<branch>` == `10f389d74` | совпало |
| 5 | `git checkout --detach 10f389d74674edb7b743384e0a0695e825189f43` | HEAD и tree совпали, dirty 0 |
| 6 | проверка `APP_VERSION` в `config/settings.py` | `2.58.254` |
| 7 | `venv/bin/python tools/release_manifest.py --deployer devops-2.58.254` | rc=0, `deployed_at 21:21:16.553385Z`, previous `54546ab5b`/2.58.253 |
| 8 | `systemctl restart admin_bot` | rc=0, `/healthz` 2.58.254 через 7 s |
| 9 | `post` (read-only): health, identity, SQLite, PG, catalog, prompt, blobs, bundle, OpenAPI, egress, journal, credentials, disk, backup | rc=0, 150 s |
| 10 | `manage.py disk cleanup --apply` (deploy keep=2) | rc=0, deleted=1, freed 6 491 865 088 B |
| 11 | `manage.py disk cleanup` (dry-run) + `manage.py disk audit` | rc=0, candidates=0 |
| 12 | rollback readiness: `release_manifest --effect rollback --dry-run`, база, diff BASE..HEAD | rc=0 |

## 2. Что чем проверено (executed vs local)

- **На deployed-процессе (HTTP):** `/healthz` local+public, `/api/health`, `/api/status` (loopback, initData
  подписан deployed `API_TOKEN`, harness-пользователь без роли), `/web/app.js`, `/` — реальные ответы
  работающего unit'а `admin_bot` (PID 686533).
- **In-process на deployed-checkout:** `_maybe_sanitize` (planted `sk-…`, `Bearer …`, обычная строка),
  fake-bot resume-проба, `_bare_sites(services/direct_chat_service.py)`, строгий allowlist, sanitizer identity,
  SQLite-факты, PG-факты, каталог, prompt factory, OpenAPI `create_app(MagicMock())`.
- **Запуск тестов на deployed-коде:** `pytest -q -p no:cacheprovider tests/test_mod_acl_ux_01_s4_172_egress.py
  tests/test_outgoing_guard_round1022.py` → `1 failed, 49 passed` (единственный fail — документированный
  base-red `handlers/prompt_readback.py`, воспроизводится на базе).
- **Сеть не использовалась** для проверки egress: fake-bot только записывал вызовы; в Telegram ничего не отправлялось.

## 3. Ключевые наблюдения

- Отправка в чат идёт через chokepoint: `send_text`/`edit_text_safe`/`send_rich_message`/cover-article вызывают
  `_maybe_sanitize` = `sanitize_outgoing(_sanitize_secrets(text))`, и `_sanitize_secrets is log_ring.sanitize`
  (тождество объектов проверено на deployed-коде).
- Resume-путь `DirectChatService.resume_deferred_evidence` больше не делает голый `bot.send_message`: ровно один
  send, chat 10, `reply_to_message_id=5`, секрет замаскирован, `_bare_sites` = `[]`, модуль в
  `SEND_ALLOWLIST_NO_BARE_SENDS`.
- Строка без совпадений с зарегистрированными секретами возвращается байт-в-байт (167/167). Единственное
  отличие в пробе — совпадение с 5-символьным зарегистрированным секретом внутри chat id; это существующее
  правило `log_ring` (файл не менялся), а не новое поведение релиза.
- Настройки не менялись: `rows_updated_in_window=0`, `max_updated_at` = 2026-11-25T12:19:45Z (до деплоя),
  prompt code-diff пуст, embedding: 1 active generation, модель `gemini-embedding-001`, 3072 — pre == post.
- В журнале и в отдаваемом `app.js` нет ни одного значения из 13 credential-ключей; упоминаний изменённых
  модулей в журнале нет; новых классов ERROR/traceback, связанных с релизом, нет.

## 4. Rollback

Code-only возврат на `54546ab5b` (2.58.253): `git checkout --detach 54546ab5b` +
`venv/bin/python tools/release_manifest.py --effect rollback` + `systemctl restart admin_bot`.
Приложение откатится полностью (код egress и пины версии), данные и схема — нет: schema v48, DDL 0,
миграций 0, флагов 0, настройки/промпты/embedding-поколения/история не откатываются и не требуют откатa.
`--effect rollback --dry-run` на текущем checkout → rc 0 (dry-run печатает manifest без записи).

## 5. Гигиена

После прогона: временные скрипты `/tmp/rel254*` удалены (`left=[]`), WAL/SHM-компаньоны нового бэкапа удалены,
`backups/` = 18G, deploy-пул ровно 2 (2.58.253 + 2.58.254), dry-run очистки 0 кандидатов, свободно
49 577 631 744 B (51% занято). Фоновых процессов не осталось, unit — один процесс.

## 6. Ссылки

- Авторизация: `delta-review-r2.md` (sha256 `e1195cf5…d436f`), r1 `delta-review-r1.md`.
- Сборка/тесты/манифест кандидата: `assembly.md`, `test-output/` в этом каталоге.
- Предыдущий чекпоинт: `plans/features/self-diag-01/evidence/release-2.58.253/deploy-2.58.253.md`.
