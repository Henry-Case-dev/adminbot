# Деплой 2.58.250 (UR-G/UR-B, UR-RES-01) — production

- **Кандидат:** `a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba`, tree `a77e3a23e14ff589e922851528b01c3f00032600`,
  ветка `release/ur-gb-2.58.250` (upstream = HEAD), код-кандидат `6cb4026f6`.
- **База/откат:** `af8de2ac6e59f4c0b899c0c839f02258a9e02236` (2.58.249).
- **Авторизация:** `plans/features/unified-reply/evidence/release-2.58.250/delta-review-r2.md`,
  sha256 `f17a2697e293f59c0446caf2d8a94957b8e1119a2dbe12f34fead89890165f69`
  (совпал при проверке), verdict `APPROVED_FOR_DEPLOY`, Reviewer session `ses_deb565153ffeCOWaX1ipm6hZPs`.
- **Режим:** один recon + один основной прогон (transient unit `ops-258250`), затем read-only
  до-проверка двух замечаний харнесса и одна финальная уборка. Merge/переключение модели/другие
  площадки не выполнялись.
- **Дата:** 25–26.11.2026 (UTC 22:56:27 → 23:07).

```json
{
  "release": "2.58.250",
  "deployed_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
  "tree": "a77e3a23e14ff589e922851528b01c3f00032600",
  "previous_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
  "previous_version": "2.58.249",
  "branch": "release/ur-gb-2.58.250",
  "base_is_ancestor": true,
  "commits_above_base": 8,
  "merges": 0,
  "delta_vs_base": {"files": 41, "insertions": 2446, "deletions": 43},
  "code_scope": {
    "product_files": ["services/direct_chat_service.py", "services/turn_trace.py"],
    "version_file": "config/settings.py (1/1: APP_VERSION + release note)",
    "ddl_changes": 0, "migrations": 0, "new_flags": 0, "new_endpoints": 0,
    "web_changes": 0, "prompt_changes": 0, "requirements_changes": 0
  },
  "verdict": "DEPLOY_OK",
  "automated_verdict": "DEPLOY_FAIL",
  "check_harness_corrections": [
    {"check": "health_local_no_store", "cause": "header dict was collected case-sensitively (uvicorn sends `cache-control`)",
     "on_host_proof": "HTTP/1.1 200 / server: uvicorn / cache-control: no-store / content-length: 36",
     "corrected": true},
    {"check": "backup_pool_keep_2", "cause": "pool counter matched a legacy `predeploy-258234-pg-*.dump` (category `other`) next to the SQLite pool",
     "on_host_proof": "`ls -1 backups/predeploy-*.db` = predeploy-258249-…db + predeploy-258250-…db (pool_db_count=2)",
     "corrected": true}
  ],
  "timings": {
    "script_total_s": 318, "health_wait_s": 6,
    "pre_snapshot_ts": "2026-11-25T22:56:27Z",
    "backup_create_s": 28.2, "backup_meta_quickcheck_s": 139.7,
    "manifest_deployed_at": "2026-11-25T22:59:25.554597Z",
    "unit_active_enter": "2026-11-25 22:59:30 UTC",
    "process_started_at": "2026-11-25T22:59:34.308620Z",
    "post_snapshot_ts": "2026-11-25T22:59:39Z",
    "journal_window": "2026-11-25T22:59:25Z..23:01:45Z"
  },
  "health": {
    "local": {"code": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.250\"}", "cache_control": "no-store"},
    "public": {"code": 200, "http": "HTTP/2 200", "body": "{\"status\":\"ok\",\"version\":\"2.58.250\"}", "cache_control": "no-store"},
    "api_health": {"code": 200, "body": "{\"status\":\"ok\"}"},
    "final_check": {"body": "2.58.250", "code_file": 200}
  },
  "api_status": {
    "no_initdata": 401, "with_admin_initdata": 200,
    "admin": {"role": "admin", "wildcard": true, "ref": "316e52bad714", "candidates": 3},
    "bot_version": "2.58.250",
    "bot_started_at": "2026-11-25T22:59:34.308620+00:00",
    "note": "/api/status не содержит блока deploy-identity и schema; identity доказана манифестом+collect_identity, схема — прямым PRAGMA"
  },
  "manifest": {
    "schema": 1, "effect": "deploy", "deployer": "devops-2.58.250",
    "deployed_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
    "version": "2.58.250", "dirty_tracked": false,
    "previous_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
    "previous_version": "2.58.249",
    "deployed_at": "2026-11-25T22:59:25.554597Z",
    "process_started_at": "2026-11-25T22:59:34.308620Z",
    "deployed_at_before_process": true
  },
  "identity": {
    "code": "verified_deployed", "reason": "",
    "deployed_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
    "checkout_sha": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
    "head": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba", "head_branch": "HEAD",
    "dirty": false, "conflict": [],
    "version_provenance": {"runtime": "2.58.250", "manifest": "2.58.250", "consistent": true},
    "sources": ["release_manifest", "git_head", "git_cli", "runtime_app_version", "process_start"]
  },
  "service": {
    "ActiveState": "active", "SubState": "running", "NRestarts": 0, "ExecMainStatus": 0,
    "MainPID": 276382, "ActiveEnterTimestamp": "Wed 2026-11-25 22:59:30 UTC",
    "processes": 1, "process": "276382 1 adminbot /var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py",
    "stray_processes": 0, "git_dirty_tracked": 0
  },
  "schema_ddl": {
    "user_version": 48, "tables": 130, "schema_migrations": 37, "ddl_objects": 325,
    "ddl_sha16_pre": "7da9ca9bbf28e79d", "ddl_sha16_post": "7da9ca9bbf28e79d",
    "ddl_zero": true, "migrations_applied": 0,
    "cross_run_note": "ddl_sha16 не сопоставим с записью 2.58.249 (b7e42f687420de8c) при равном числе объектов 325 — то же явление зафиксировано в 2.58.249; DDL 0 доказан внутрипрогонным равенством и git-диффом"
  },
  "settings": {
    "dataclass_fields": 477, "bot_settings_rows": 549, "bot_settings_digest_equal": true,
    "changed_keys": 0, "chat_profiles": 3, "chat_profiles_digest_equal": true,
    "initiative_effective": {"global_row_present": true, "global_row_value": "true", "chat_overrides": [null, null, null]}
  },
  "catalog": {"registry": 659, "groups": 121, "tab_rules": 23, "hidden": 19,
              "pre_equals_post": true, "check_rc": 0, "check_line": "CHECK OK: 659 == REGISTRY"},
  "served_bundle": {
    "app_js_http": 200, "app_js_bytes": 2713169,
    "app_js_served_sha256": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "app_js_disk_sha256": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "app_js_git_blob_sha256": "2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b",
    "index_http": 200, "index_served_bytes": 1534146, "index_disk_bytes": 1534272,
    "index_pins_2_58_250": 18, "index_literals_2_58_249": 0, "index_placeholders": 0,
    "byte_delta_explained": "18 подстановок __APP_VERSION__(15) -> 2.58.250(8) = -126 B"
  },
  "prompt": {
    "factory_constant": "10efa51a8dae", "factory_fingerprint": "10efa51a8dae",
    "seal_integrity": {}, "l1_factory_sha12": "ce6931304b24", "l1_factory_chars": 21605,
    "l1_sealed_label_revision": "fac:6cc832309123",
    "prompt_revisions_total": {"pre": 193, "post": 193},
    "prompt_activations_total": {"pre": 191, "post": 191},
    "canon_changed_by_this_release": false
  },
  "embedding": {
    "settings_model": "gemini-embedding-001", "settings_dim": 3072,
    "generations_rows": 4, "by_status": {"active": 1, "superseded": 3},
    "active": {"generation_id": 2, "index_name": "graph_facts_vec", "generation": 1,
               "provider": "generativelanguage.googleapis.com", "model": "gemini-embedding-001",
               "dims": 3072, "status": "active", "namespace": "default"},
    "model_swap_rows": 0, "max_activated_at": 1792734815,
    "active_identity_unchanged": true, "rebuild_started": false
  },
  "journal": {
    "window": "2026-11-25T22:59:25Z..23:01:45Z", "lines": 282,
    "priority_err": "только маркер '-- No entries --'",
    "text_error_critical_lines": 0, "tracebacks": 0,
    "markers": {"LLM HTTP 400": 0, "cooldown_s=60": 0, "model_swap": 0, "Traceback": 0},
    "warning_lines": 1,
    "warning_classes": {
      "services.summary_memory": "SmartModule: embedding generation not serviceable | index=smart_archive | status=superseded | FTS-only (A06) | build pending — source empty (предсуществующее состояние данных)"
    },
    "f6_initiative_context_lines": 0,
    "secrets_hits": {"journal": 0, "served_app_js": 0, "served_index": 0}
  },
  "backup": {
    "path": "backups/predeploy-258250-20261125T225631Z.db",
    "bytes": 6380408832,
    "sha256": "45a509445bf7ea9b1a955f77f1edd3804b899e57f18e74aeb9c5a136c34806bc",
    "quick_check": "ok", "user_version": 48, "tables": 130, "schema_migrations": 37,
    "ddl_objects": 325, "mode": "600", "owner": "adminbot:adminbot",
    "create_elapsed_s": 28.2, "meta_elapsed_s": 139.7,
    "method": "sqlite3 Connection.backup(pages=4096) из mode=ro"
  },
  "disk": {
    "audit_before_total_bytes": 24719912807,
    "deploy_pool_before": {"count": 3, "bytes": 19006898176},
    "cleanup_dry_run": "candidates=1 bytes=6283431936 (predeploy-258248), deploy_keep_newest_2",
    "cleanup_applied": {"deleted": 1, "bytes_freed": 6283464704, "skipped": 0, "errors": 0},
    "deploy_pool_after": {"count": 2, "bytes": 12723466240,
                          "files": ["predeploy-258249-20261125T191612Z.db",
                                    "predeploy-258250-20261125T225631Z.db"]},
    "audit_after_total_bytes": 18436448103,
    "avail_before_bytes": 50945683456, "avail_after_bytes": 50851364864,
    "legacy_unrelated_file": "backups/predeploy-258234-pg-20261122T075222Z.dump (107847 B, category=other) — не артефакт этого релиза, не член SQLite deploy-пула, не тронут"
  },
  "inspector_projection": {
    "mode": "read-only: mca_events projection + live GET /api/status/logs?trace_id= + байтовая идентичность выложенного кода",
    "direct_turn_events_total": 1307,
    "initiative_traces_post_deploy": 0,
    "initiative_traces_observed": "0 за окно наблюдения (инициатива событийная; за 4 минуты хода не было)",
    "refusal_invariant_violations": 0,
    "refusal_invariant_checked_traces": 0,
    "deployed_code_identity": {
      "services/direct_chat_service.py": {"blob_head": "6434483550d7", "blob_worktree": "6434483550d7",
        "sha256": "9c7b596f98ce900d4fe0d776039232008995feb945a39c43db2345e3aa7efea1"},
      "services/turn_trace.py": {"blob_head": "a286142891a7", "blob_worktree": "a286142891a7",
        "sha256": "39de534de94a281d71f024b9eb8d3d04a5ffa43a4233879f00bf479c7b710579"}
    },
    "guard_tokens": {"refusal_guard(!= REACTION_OK)": 1, "finish_initiative_react_def": 1,
                     "finish_initiative_react_calls": 3, "_TRACE_OUTCOMES": 2,
                     "unaccounted_exit": 1, "_initiative_finish_calls": 20,
                     "FLOW_INITIATIVE": 1, "terminal_state_def": 1, "emit_context_return_built": 1},
    "live_api_projection": {"route": "GET /api/status/logs?trace_id=<real direct trace>",
      "code": 200, "events": 12,
      "event_names": ["direct_turn_context", "direct_turn_writer", "direct_turn_delivery",
                      "direct_turn_selection", "mca07_retrieval", "reply_search_evidence",
                      "retrieved", "speech_extent", "tool_phase"],
      "stages": ["turn_context", "l2_writer", "delivery", "turn_selection", "retrieval", "search", "tool_phase", "direct_pre_send"],
      "outcomes": ["success", "skipped"]},
    "verdict": "цепочка хода проецируется живым Inspector-маршрутом; выложенный код побайтово равен ревьюированному кандидату и содержит все guard'ы UR-RES-01; живой инициативный ход в окне отсутствовал — см. ограничения"
  },
  "rollback": {
    "executed": false, "needed": false,
    "code_only_sha": "af8de2ac6e59f4c0b899c0c839f02258a9e02236",
    "dry_run_rc": 0,
    "manifest_hash_before_after": ["3f50767beb11c81f2b4d535cc257173b6caf627be1d9632aec9a015428b65c3e",
                                   "3f50767beb11c81f2b4d535cc257173b6caf627be1d9632aec9a015428b65c3e"],
    "dry_run_semantics": "инструмент сообщает deployed_sha/previous_sha = текущий checkout (a64ecb89b), rc 0, файл не пишется — проверка пути отката, не симуляция цели",
    "command": "cd /var/www/admin_bot && git checkout --detach af8de2ac6 && venv/bin/python tools/release_manifest.py --effect rollback && systemctl restart admin_bot"
  },
  "deviations": [
    "Автоматический merge-вердикт был DEPLOY_FAIL ровно по двум пунктам классификации харнесса (регистр заголовка Cache-Control; legacy `predeploy-258234-pg-*.dump` в счёте deploy-пула). Оба перепроверены на хосте read-only: `cache-control: no-store` присутствует, `pool_db_count=2`. Продуктовых отказов нет.",
    "Хост не имел локального ref `origin/release/ur-gb-2.58.250` до деплоя (recon): наличие ветки на upstream подтверждено локальным `git ls-remote` = точный SHA, затем fetch на хосте разрешил ref; кандидат сверен (remote ref, tree, ancestry) до checkout.",
    "Два вспомогательных read-only прогона проверки шли через `bash -s` со stdin и получили CR-артефакты PowerShell; значения выше взяты из чистых прогонов (base64-exec) — на прод это не влияло.",
    "`predeploy-258248-…db` удалён cleanup'ом (keep=2) — ожидаемо; rollback-база 258249 сохранена.",
    "ddl_sha16 текущего прогона (7da9ca9bbf28e79d) численно отличается от записи 2.58.249 при равном числе объектов 325 — то же самое было зафиксировано в 2.58.249; DDL 0 доказан внутрипрогонным равенством pre==post и git-диффом (0 миграций).",
    "После деплоя в `services/__pycache__`/`config/__pycache__` появились 3 .pyc, принадлежащие `adminbot` — их создал сам процесс бота при старте (не хелперы: у них PYTHONDONTWRITEBYTECODE=1). Не мусор агента, не удалялись."
  ],
  "unverified": [
    "Живая UI-страница Inspector не открывалась: вход требует Telegram initData в браузере. Проекция проверена тем же маршрутом, которым пользуется UI (`GET /api/status/logs?trace_id=`), плюс кодом проекции и БД.",
    "Живой инициативный ход (flow=initiative) в окне наблюдения не возник: 0 трейсов. Цепочка «L1 → tools → delivery → context» для инициативы подтверждена идентичностью выложенного кода, наличием guard'ов и инвариантом без нарушений; фактическое поведение — при обычной эксплуатации (BOUNDED ACCEPTANCE).",
    "Строка `[f6] initiative context event not persisted` в окне отсутствует (0 вхождений), потому что L1-silent инициативного хода не было; при её появлении это известная ложная тревога URGB-DR2-N1, а не потеря данных."
  ]
}
```

## 1. Приёмка кандидата и pre-flight

| Шаг | Результат |
|---|---|
| recon (22:56Z, один коннект) | `af8de2ac6` / 2.58.249, detached, dirty 0; unit `active/running`, `NRestarts=0`, MainPID 222792, старт `2026-11-25 19:41:53Z`; `/healthz` 2.58.249 (local+public); свободно 50 945 683 456 B; deploy-пул 2 |
| upstream | локальный `git ls-remote origin refs/heads/release/ur-gb-2.58.250` = `a64ecb89b…` (точный SHA) |
| сверка в прогоне | `origin/release/ur-gb-2.58.250` = SHA; `rev-parse SHA^{tree}` = `a77e3a23e…`; `merge-base --is-ancestor af8de2ac6 SHA` rc 0; 8 коммитов, merge 0; `git diff --shortstat` = 41 файл, +2446/−43. При несовпадении скрипт делает abort до checkout — прогон продолжился, значит проверки прошли |
| delta | `migrations/` 0 файлов и 0 изменений, `requirements.txt` 0, `web/` 0, `prompts/` 0, `config/settings.py` numstat `1/1` ⇒ новых флагов 0, новых endpoint 0, UI не менялся |
| checkout | `git checkout --detach a64ecb89b` rc 0; HEAD = SHA; `APP_VERSION=2.58.250`; `migrations/` пуст; владелец восстановлен точечно (41 файл + `.git` + `.deploy`), без `chown -R` по media |

## 2. Бэкап, манифест, рестарт

- Бэкап: `backups/predeploy-258250-20261125T225631Z.db` — **6 380 408 832 B**,
  sha256 `45a509445bf7ea9b1a955f77f1edd3804b899e57f18e74aeb9c5a136c34806bc`,
  `quick_check=ok`, uv 48, 130 таблиц, 37 миграций, 325 объектов, `600 adminbot:adminbot`;
  создание 28.2 s, meta+quick_check 139.7 s (`Connection.backup(pages=4096)` из `mode=ro`).
- Манифест: `deployed_at 2026-11-25T22:59:25.554597Z`, `deployed_sha=a64ecb89b…`,
  `previous_sha=af8de2ac6…`, `previous_version=2.58.249`, `dirty_tracked=false`,
  `effect=deploy`, `deployer=devops-2.58.250` — **R250-N1 (previous) закрыт с сервера**.
- Рестарт: `systemctl restart admin_bot` rc 0; `/healthz` = 2.58.250 через **6 s**;
  `process_started_at 22:59:34.308Z` > `deployed_at 22:59:25.554Z`.

## 3. Post-deploy: identity, сервис, схема

| Проверка | Значение |
|---|---|
| HTTP | local `/healthz` **200** `2.58.250` + `cache-control: no-store` (проверено заголовками: `HTTP/1.1 200`, `server: uvicorn`, `content-length: 36`); public `HTTP/2 200` `2.58.250` + `no-store`; `/api/health` **200** `{"status":"ok"}` |
| Auth | `/api/status` без initData → **401**; с валидным initData admin (`wildcard`, 3 кандидата) → **200**, `bot.version=2.58.250` |
| Identity | `verified_deployed`, `conflict=[]`; `deployed_sha == checkout_sha == HEAD == a64ecb89b`; `dirty=false`; `version_provenance runtime=manifest=2.58.250, consistent=true`; sources `release_manifest/git_head/git_cli/runtime_app_version/process_start` |
| Сервис | `active/running`, `Result/ExecMainStatus=0`, **`NRestarts=0`**, MainPID 276382, старт `22:59:30Z`, **1** процесс `bot.py`, стрей-процессов 0 |
| Схема | uv **48**, 130 таблиц, 37 миграций, 325 объектов; `ddl_sha16` pre == post ⇒ **DDL 0**; миграций применено 0; `git status` tracked 0 |
| Settings | `dataclass.fields(Settings)` = **477**; `bot_settings` 549 строк, digest pre == post, **0** изменённых ключей; `chat_profiles` 3, digest pre == post |
| Каталог | **659 / 121 / 23** (hidden 19), pre == post; `gen_param_registry_round1025.py --check` rc 0, `CHECK OK: 659 == REGISTRY` |
| Effective-конфиг Инициативы | `flags.initiative_enabled` = `true` (глобальная строка), 3 чата без override ⇒ затронутый путь реально активен |

## 4. Отдаваемый бандл, промпт, эмбеддинг

- `web/app.js`: HTTP 200, **2 713 169 B**, served = disk = git-blob =
  `2d07188859c8fd5064187931d2dafdb652332c0f5ad8f5f7be932e8173e4491b`.
- `web/`: HTTP 200, **18** пинов `?v=2.58.250`, `2.58.249` — **0**, `__APP_VERSION__` — **0**;
  served 1 534 146 B vs disk 1 534 272 B = −126 B (18 × (15−8)).
- Промпт-канон: `FACTORY_SET_SHA256_12` = `fingerprint` = **10efa51a8dae**; `seal_integrity()` = `{}`;
  L1 factory `sha12` **ce6931304b24**, 21 605 символов; `prompt_revisions` 193/193,
  `prompt_activations` 191/191 (pre == post) ⇒ релиз ничего не писал.
- Эмбеддинг: `gemini-embedding-001`, dim **3072**; 4 строки реестра (1 active / 3 superseded),
  active — gen 2 `graph_facts_vec`; `model_swap`-строк **0**, `max_activated_at` не менялся,
  перестройка не запускалась.

## 5. Журнал и секреты

| Метрика | Значение |
|---|---|
| окно | 22:59:25Z .. 23:01:45Z, **282** строки |
| `journalctl -p err` | только маркер `-- No entries --` |
| текстовые `ERROR`/`CRITICAL` | **0**; traceback **0** |
| маркеры | `LLM HTTP 400` 0, `cooldown_s=60` 0, `model_swap` 0 |
| WARNING | **1**: `services.summary_memory` — `smart_archive` superseded, FTS-only, `build pending — source empty` (предсуществующее состояние данных) |
| `[f6] initiative context event not persisted` | **0** (L1-silent инициативного хода не было) |
| секреты | journal 0, served `app.js` 0, served `index.html` 0 (сверка по фактическим значениям `.env`, без их вывода) |

## 6. Бэкап и диск

- До: audit total **24 719 912 807 B** (23.0 GiB), deploy-пул 3 × 19 006 898 176 B.
- Dry-run: 1 кандидат (`predeploy-258248`), причина `deploy_keep_newest_2`.
- `--apply`: **deleted=1**, freed **6 283 464 704 B**, skipped 0, errors 0 ⇒ пул **2**
  (`predeploy-258249` + `predeploy-258250`), daily `local_database_20261125.db` не тронут.
- После: total **18 436 448 103 B** (17.2 GiB). Свободно 50 945 683 456 → 50 851 364 864 B
  (финально 50 846 752 768 B).
- Legacy `predeploy-258234-pg-20261122T075222Z.dump` (107 847 B, категория `other`) — не артефакт
  этого релиза и не член SQLite deploy-пула; оставлен как есть.

## 7. Inspector projection — вердикт

Проверено три независимых слоя:

1. **Идентичность выложенного кода.** `services/direct_chat_service.py` и `services/turn_trace.py`
   в рабочем дереве побайтово равны блобам `HEAD` (`6434483550d7`, `a286142891a7`) — тому самому
   кандидату, что одобрен в `delta-review-r2`.
2. **Наличие guard'ов в выложенных байтах.** `!= REACTION_OK` — 1 (guard отказа реакции до
   manifest/attempts), `_finish_initiative_react` — def 1 / 3 call-site, `_TRACE_OUTCOMES` — 2,
   `unaccounted_exit` — 1 (finally-сеть), `_initiative_finish` — 20 вызовов,
   `FLOW_INITIATIVE = "initiative"` — 1, `terminal_state` — 1, `return built` — 1.
3. **Живая проекция.** Реальный прямой ход через `GET /api/status/logs?trace_id=…` вернул
   **12 событий** одной цепочкой: `direct_turn_context → direct_turn_writer → direct_turn_delivery`
   (+ `direct_turn_selection`, `mca07_retrieval`, `tool_phase`, `retrieved`, `speech_extent`),
   стадии `turn_context/l2_writer/delivery/...`, исходы `success|skipped`. Это тот же маршрут,
   которым Inspector читает `mca_events.query_events`.

**Ограничение (честно):** за окно наблюдения не было **ни одного** инициативного хода
(`flow=initiative` — 0 трейсов; затронуто 1307 событий `direct_turn_*` за всё время), поэтому
цепочка инициативы и ветка отказа реакции не наблюдались на живых данных после деплоя.
Инвариант «отказ реакции не может дать delivery success» проверен на всех найденных
инициативных трейсах — нарушений **0** при 0 проверенных трейсах, то есть это отсутствие
контрпримеров, а не подтверждение на живом трафике. Фактическое поведение — при обычной
эксплуатации; живая UI-страница Inspector не открывалась (нужен Telegram initData в браузере).

## 8. Готовность отката

```bash
cd /var/www/admin_bot
git checkout --detach af8de2ac6e59f4c0b899c0c839f02258a9e02236   # 2.58.249
venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

- `--effect rollback --dry-run` → **rc 0**, `.deploy/release.json` не изменён
  (sha256 до == после: `3f50767beb11…c3e`). Инструмент в dry-run показывает
  `deployed_sha/previous_sha` = текущий checkout (`a64ecb89b`) — это проверка пути отката,
  а не симуляция цели.
- **Вернёт:** 8 коммитов UR-G (продуктовый код `services/direct_chat_service.py` ±221 строк,
  `services/turn_trace.py` ±40, тесты `tests/test_ur_acceptance_trace.py` +798, evidence),
  строку версии 2.58.250 → 2.58.249 и метаданные реестра каталога.
- **Не вернёт / не затронет:** DDL и схему (**0**, v48 остаётся), миграции (**0**), флаги (**0**),
  `requirements.txt` (не менялся), prompt-канон (не менялся), пользовательские настройки
  (`bot_settings` 549 строк digest equal, `chat_profiles` digest equal), эмбеддинг-поколения и
  векторы (swap 0, перестройки нет), media и историю сообщений.
- Бэкап на случай необходимости: `predeploy-258250-…db` sha256 `45a50944…06bc` (не требуется: DDL 0).

## 9. Точные команды

```powershell
# 1) recon (один коннект, ~15 s), read-only
Get-Content -Raw recon_lf.sh | ssh -i "$env:USERPROFILE\.ssh\adminbot_vps" `
  -o BatchMode=yes -o ConnectTimeout=15 root@192.255.209.205 'bash -s'

# 2) основной прогон: base64 payload -> /var/tmp/ops-258250, transient unit, --wait
ssh ... root@192.255.209.205 'mkdir -p /var/tmp/ops-258250 && printf %s <b64> | base64 -d \
  > /var/tmp/ops-258250/payload.tgz && tar -xzf ... && chmod 0755 .../deploy250.sh && \
  systemd-run --unit=ops-258250 --wait --collect --property=RuntimeMaxSec=5400 \
    --property=WorkingDirectory=/var/www/admin_bot --property=Environment=HOME=/root \
    --property=Environment=PYTHONDONTWRITEBYTECODE=1 \
    --property=StandardOutput=append:/var/tmp/ops-258250/run.log \
    --property=StandardError=append:/var/tmp/ops-258250/run.err \
    /bin/bash /var/tmp/ops-258250/deploy250.sh'

# 3) read-only до-проверка двух пунктов + финальная уборка (base64-exec, без stdin-артефактов)
ssh ... 'printf %s <b64> | base64 -d | bash -s'
```

- Payload (sha256 `c9d39bb7f374a4aecfe1a67e4734f34e28479fa8ab2270f26bacde95da340297`):
  `deploy250.sh`, `snapshot.py`, `backup.py`, `authutil.py`, `postcheck.py`, `projection.py`, `merge.py`.
- Хелпер пред-/пост-снимка **исправлен**: ключ `REGISTRY` берётся по `settings_field` через
  `param_catalog` (`len(pc.REGISTRY)`, `settings_field_coverage()`), а не по `pg_key` — та ошибка
  (`KeyError: limits.chat_context_fill_ratio`) из 2.58.249 не повторилась: `pre.json` и `post.json`
  получены полностью и сравнены.
- Внутри unit (все шаги): pre-снимок → бэкап → fetch/сверка SHA+tree+ancestry → detached checkout →
  manifest → restart → health/identity/status/schema/prompt/embedding/bundle/markers/secrets →
  projection → registry `--check` → `disk audit`/`cleanup`/`apply` → rollback dry-run →
  наблюдение 120 s → merge.
- `TOTAL_ELAPSED_S=318`, `health_wait_s=6`, `FAILS=` (продуктовых отказов нет).

## 10. Уборка

`/var/tmp/ops-258250` удалён, `ops-258250` unit `inactive` + collected,
процессов деплоя 0, `.deploy/release.json` — `adminbot:adminbot 644`, `git status` tracked 0.
