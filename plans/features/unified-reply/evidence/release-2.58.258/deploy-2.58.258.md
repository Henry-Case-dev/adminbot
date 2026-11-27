# Выкладка 2.58.258 — UR-BAN-02 (физический предел шагов adaptive-цепочки)

- **Версия production:** `2.58.258`, `/healthz` local+public 200 `no-store`.
- **Deployed SHA:** `886d11073cfdaa4646597c3a2b1ae09fde42c342`, tree `8508d99cb322058cc1b867c46b0be7d36e9bf838`,
  ветка `release/ur-ban02-2.58.258` (checkout detached, как в 2.58.254–257), tracked-dirty 0.
- **База / откат:** `9516c912554bb1062f62a63b6689f418c1cb5425` (2.58.257), code-only.
- **Авторизация:** delta-review r1 `APPROVED_FOR_DEPLOY`, 0 blocking, sha256
  `829fef024397a59bb25dc59451ef2bccc70e1b2f48a77bec45ca670d96019d1f`; оба условия ревью выполнены
  (манифест/identity на фактический `886d11073`; прод переключён fetch/checkout с проверкой `rev-parse HEAD`).
- **Продуктовая дельта:** только `services/direct_execution.py` (blob `f138c7a737036a7cb30e354722019ba38d5c1cb3`,
  37+/19−); bump — 29 файлов / 34 строки version-only (`config/settings.py` → `APP_VERSION = "2.58.258"`).

```json
{
  "release": "2.58.258",
  "content": "Адаптивная цепочка исследования останавливается на физическом анти-цикле шагов, а не крутится без предела; явная политика объёма по-прежнему применяется только при включённых бюджетах",
  "branch": "release/ur-ban02-2.58.258",
  "deployed_sha": "886d11073cfdaa4646597c3a2b1ae09fde42c342",
  "tree": "8508d99cb322058cc1b867c46b0be7d36e9bf838",
  "checkout_mode": "detached HEAD at the release tip",
  "previous_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "previous_version": "2.58.257",
  "rollback_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "rollback_version": "2.58.257",
  "authorisation": {
    "delta_review_r1": {
      "path": "plans/features/unified-reply/evidence/release-2.58.258/delta-review-r1.md",
      "sha256": "829fef024397a59bb25dc59451ef2bccc70e1b2f48a77bec45ca670d96019d1f",
      "verdict": "APPROVED_FOR_DEPLOY", "blocking": 0,
      "conditions": [
        "REV-R1-01: manifest/identity must carry the actual tip 886d11073 — done",
        "REV-R1-02: prod was on origin/release/2.58.257-bundle — fetch/checkout of the 2.58.258 branch done, rev-parse HEAD verified before restart, no no-op pull"
      ]
    }
  },
  "integration": {
    "product_files": 1,
    "product_blob": {"services/direct_execution.py": "f138c7a737036a7cb30e354722019ba38d5c1cb3"},
    "product_delta_vs_base": "37 insertions / 19 deletions in one file; web/, handlers/, prompts, database untouched",
    "version_bump": "29 files / 34 lines, version-only; config/settings.py single-line change (APP_VERSION 2.58.257 -> 2.58.258)",
    "base_ancestor": true
  },
  "predeploy_state": {
    "head": "9516c912554bb1062f62a63b6689f418c1cb5425",
    "dirty_tracked": 0,
    "health_local": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.257\"}", "cache_control": "no-store"},
    "health_public": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.257\"}", "cache_control": "no-store"},
    "manifest": {"deployed_sha": "9516c912554bb1062f62a63b6689f418c1cb5425", "version": "2.58.257", "effect": "deploy", "deployed_at": "2026-11-27T07:30:30.822619Z"},
    "journal_40min": {"lines": 4029, "errors": 0, "tracebacks": 10, "direct_execution": 1},
    "avail_kb": 45297284
  },
  "checkout": {
    "fetch": "git fetch --prune origin release/ur-ban02-2.58.258 -> FETCH_HEAD 886d11073cfdaa4646597c3a2b1ae09fde42c342",
    "head": "886d11073cfdaa4646597c3a2b1ae09fde42c342",
    "tree": "8508d99cb322058cc1b867c46b0be7d36e9bf838",
    "dirty_tracked": 0,
    "app_version": "2.58.258",
    "direct_exec_blob": "f138c7a737036a7cb30e354722019ba38d5c1cb3",
    "manifest_written": {"deployed_at": "2026-11-27T11:58:04.453846Z", "deployed_sha": "886d11073cfdaa4646597c3a2b1ae09fde42c342", "version": "2.58.258", "effect": "deploy", "previous_sha": "9516c912554bb1062f62a63b6689f418c1cb5425", "previous_version": "2.58.257", "dirty_tracked": false},
    "manifest_rc": 0
  },
  "health": {
    "local": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.258\"}", "cache_control": "no-store"},
    "public": {"url": "https://admin-bot.duckdns.org/healthz", "status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.258\"}", "cache_control": "no-store"},
    "api_health": {"status": 200, "body": "{\"status\":\"ok\"}"},
    "up_after_restart_s": 6
  },
  "identity": {
    "verdict": "verified_deployed",
    "source": "deployed services.deploy_identity.collect_identity(repo_root, process_started_at=real /proc/<MainPID> start)",
    "deployed_sha": "886d11073cfdaa4646597c3a2b1ae09fde42c342",
    "checkout_sha": "886d11073cfdaa4646597c3a2b1ae09fde42c342",
    "deployed_sha_equals_git_head": true,
    "dirty": false,
    "effect": "deploy",
    "deployed_at": "2026-11-27T11:58:04.453846Z",
    "process_started_at": "2026-11-27T11:58:05.860000Z",
    "deployed_at_before_process_start": true,
    "previous_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
    "previous_version": "2.58.257",
    "manifest_version": "2.58.258",
    "version_provenance": {"consistent": true, "manifest": "2.58.258", "runtime": "2.58.258"},
    "sources": ["release_manifest", "git_head", "git_cli", "runtime_app_version", "process_start"],
    "conflict": [],
    "repo_origin": "Henry-Case-dev/adminbot"
  },
  "service": {
    "ActiveState": "active", "SubState": "running", "NRestarts": "0",
    "MainPID": "945255", "ExecMainStartTimestamp": "Fri 2026-11-27 11:58:06 UTC",
    "process_count": 1
  },
  "schema": {
    "before": {"user_version": 49, "tables": 130, "indexes": 196, "ddl_objects": 327,
               "ddl_sha16": "9b3fba48bfc4dde7", "table_names_hash": "318ba366e5e03766"},
    "after":  {"user_version": 49, "tables": 130, "indexes": 196, "ddl_objects": 327,
               "ddl_sha16": "9b3fba48bfc4dde7", "table_names_hash": "318ba366e5e03766"},
    "ddl_delta": 0,
    "formulas": {
      "ddl_sha16": "sha256('\\n'.join(sorted('type|name|sql' over every sqlite_master row)))[:16]",
      "table_names_hash": "sha256('\\n'.join(sorted(non-system table names)))[:16]",
      "note": "self-consistent snapshot; index count includes autoindexes, so it is not comparable to the 122 figure of the 2.58.257 doc which counted only sql-defined indexes"
    }
  },
  "preserved_state": {
    "settings": {"rows": 549, "digest32": "4a6f2292a862646ff54a9abcaaeb7807",
                 "categories": {"content": 7, "flags": 110, "keys": 18, "limits": 231, "memory": 44, "models": 67, "prompts": 29, "reactions": 39, "temporal": 4},
                 "formula": "md5('\\n'.join(sorted(key\\tcategory\\tjsonb_text)))[:32] over bot_settings",
                 "equal_before_after": true, "equal_to_2_58_257_row_count": true},
    "prompts": {"rows": 29, "sha256_16_key_val": "368b85de91e539a2",
                "formula": "sha256('\\n'.join(sorted(key\\tjsonb_text)))[:16] over category='prompts'",
                "equal_before_after": true,
                "equals_2_58_257_recorded_digest": true},
    "embedding": {"rows": 4, "by_status": {"active": 1, "superseded": 3},
                  "active": [{"generation_id": 2, "index_name": "graph_facts_vec", "generation": 1,
                              "model": "gemini-embedding-001", "dims": 3072, "namespace": "default"}],
                  "equal_before_after": true}
  },
  "bundle": {
    "index": {"url": "/web/index.html", "status": 200, "served_bytes": 1543225,
              "served_sha256": "ac8a925b317f3b8d90e5f870c0f030423c4c4ee9282715a4920994eb31ddac0e",
              "disk_sha256": "a81940bfcf0750be9b3b10a54b62a030a5aa2793bd767651caf7920a5cc666ed",
              "difference": "server-side version substitution only",
              "cache_control": "no-cache, no-store, must-revalidate",
              "pins_2_58_258": 18, "pins_2_58_257": 0},
    "app_js": {"url": "/web/app.js", "status": 200, "bytes": 2722117,
               "served_sha256": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb",
               "disk_sha256": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb",
               "equals_disk": true, "pins_2_58_258": 0},
    "css": {"url": "/web/static/app.css", "status": 200},
    "api_config": {"status": 401, "note": "authentication required — expected, not an error"}
  },
  "journal": {
    "window": "2026-11-27T11:58:05Z -> 11:59:26Z (the deployed PID only)",
    "lines": 268, "errors": 0, "critical": 0, "tracebacks": 0,
    "changed_module_mentions": 0,
    "warnings": 2,
    "warning_attribution": "services.summary_memory: embedding generation not serviceable (index=smart_archive, status=superseded) -> FTS-only (A06); the same documented pre-existing class was already present under 2.58.257 (1 occurrence in the 40-minute pre-deploy window)",
    "failed_attempt_window": {"window": "11:54:50 -> 11:56:45", "tracebacks": 16,
      "cause": "PermissionError: [Errno 13] Permission denied: '/var/www/admin_bot/config/settings.py' — see incident"}
  },
  "credentials": {
    "scanned_values": 14, "scope": "post-deploy journal + served /web/index.html + served /web/app.js (env values matching TOKEN|KEY|SECRET|PASSWORD|DSN)",
    "hits": {"journal": 0, "index": 0, "app_js": 0}, "total_hits": 0
  },
  "ur_ban02_live": {
    "method": "in-process probe on the deployed checkout (/var/www/admin_bot/services/direct_execution.py), fake LLM always asks for another tool, fake router always returns fresh non-empty material; no Telegram egress, no DB writes, budgets flag read from PG (read-only) or patched for case B",
    "error_text_stream_outside_probe_json": {
      "reason": "both streams were captured; the probe's own stdout is pure JSON",
      "details": ["stderr only: 'model_capacity: unknown model ... planning window=1000000' (pre-existing capacity warning) and '[settings] chat layer unavailable ... chat=-1001234567890' from the synthetic probe chat id; assertions used the real returned window_tokens"],
      "verdict": "probe JSON is intact and rc=0; stderr is unrelated to the assertions"
    },
    "derivation_max_steps": {"window_0": 4, "window_65536": 4, "window_131072": 8, "window_262144": 16, "window_1000000": 16},
    "cases": {
      "A_default_budgets": {"llm_calls": 16, "dispatched_steps": 16, "stop_reason": "max_steps",
        "meta_max_steps": 16, "meta_steps": 16, "window_tokens": 1000000,
        "limits_enforced": true, "evidence_sources": 16, "material_kept": true, "degraded": true},
      "B_budgets_off_env_steps_3": {"llm_calls": 16, "dispatched_steps": 16, "stop_reason": "max_steps",
        "meta_max_steps": 16, "meta_steps": 16, "limits_enforced": false,
        "evidence_sources": 16, "material_kept": true,
        "meaning": "operator env DIRECT_ORCHESTRATOR_MAX_STEPS=3 does not leak into the safety bound while budgets are OFF"},
      "C_budgets_on_env_steps_3": {"llm_calls": 3, "dispatched_steps": 3, "stop_reason": "max_steps",
        "meta_max_steps": 3, "meta_steps": 3, "limits_enforced": true, "material_kept": true,
        "meaning": "explicit operator policy still applies when budgets are ON (control)"}
    },
    "verdicts": {"A_bounded_by_window": true, "A_steps_equal_actual_limit": true,
                 "B_env_not_leaked": true, "C_explicit_applies": true},
    "all_ok": true,
    "subject_side_observation": "evidence_sources retained with content in every case (material kept), chain_meta['max_steps'] equals the actual stop bound instead of only the window derivation"
  },
  "incident": {
    "severity": "production outage, ~1 min 45 s, no data touched",
    "sequence": [
      "11:55:00 first attempt wrote the manifest and restarted with umask 077 in the operator shell",
      "git checkout had just rewritten the 2.58.257->2.58.258 differing files as root:root 0600, so the service user adminbot could not read config/settings.py",
      "service entered auto-restart: 15 failed starts, public /healthz 502, local health down",
      "11:56:43 rollback to 9516c9125 executed (tools/release_manifest.py --effect rollback --restart); /healthz 200 in 12 s, single process, schema still v49",
      "retry with umask 022 and explicit chown adminbot:adminbot + chmod 644/755 for all 80 changed paths, verified readable by the service user, then restart",
      "11:58:06 service active; manifest rewritten with effect=deploy, deployed_sha=886d11073"
    ],
    "root_cause": "operator shell umask, not product code: the release bytes are byte-identical to the reviewed candidate",
    "data_impact": "none — the failure happened at `from config.settings import settings`, before any DB or network work; schema fingerprint identical across all attempts",
    "verification_after_fix": {"service_user_read": "readok (su -s /bin/sh adminbot)", "new_process_errors": 0, "new_process_tracebacks": 0}
  },
  "backup": {
    "path": "backups/predeploy-258258-20261127T115028Z.db",
    "bytes": 6816780288,
    "sha256": "da214268b21c45b95e55857e82bd3ebb417cb6d0986213ffe3839a8eee04c5a0",
    "method": "sqlite3 backup API from the live DB (read-only source), journal_mode=delete on the copy",
    "copy_seconds": 35.23, "quick_check": "ok", "quick_check_seconds": 169.2,
    "user_version": 49, "tables": 131, "mode": "600 adminbot:adminbot",
    "sidecars": "none left next to the copy",
    "keep": 2
  },
  "disk": {
    "avail_bytes_before_deploy_kb": 45297284,
    "dry_run_before": {"candidates": 1, "bytes": 6741397504,
                       "would_delete": "predeploy-258256-20261127T044259Z.db (deploy_keep_newest_2)"},
    "apply": {"deleted": 1, "bytes_freed": 6741397504, "errors": 0},
    "dry_run_after": {"candidates": 0},
    "deploy_pool_after": ["predeploy-258257-20261127T072559Z.db", "predeploy-258258-20261127T115028Z.db"],
    "avail_kb_final": 45237600,
    "use_pct_after": 54,
    "free_human": "43.1 GiB",
    "own_temp_files": "removed: server-side /tmp/ban02-* work dirs (verified none left, including the journal temp); no background process owned by this deploy (the only python with ppid=1 are the pre-existing fail2ban/unattended-upgrades/vanilla-dream-radio services)"
  },
  "rollback": {
    "target": "9516c912554bb1062f62a63b6689f418c1cb5425",
    "target_version": "2.58.257",
    "mode": "code-only: git checkout --detach 9516c9125 + tools/release_manifest.py --effect rollback --restart",
    "base_commit_present_on_server": true,
    "actually_exercised": true,
    "exercise_result": "health 200 in 12 s, one process, NRestarts counter continued from the failed loop, schema v49 unchanged",
    "schema_residue": "none — DDL 0, v49 valid for both tips, no table/row added or rewritten by the release",
    "consequence": "the adaptive chain returns to the unbounded behaviour (no physical step anti-cycle) and chain_meta has no actual max_steps; nothing stored is invalidated"
  },
  "not_verified": [
    "Live Telegram turn through the adaptive chain: the probe drives the deployed run_adaptive_chain with a fake LLM/router, so no real user message was processed by the new bound; the bound, stop_reason and retained material were verified on the deployed code path itself",
    "The 16 tracebacks of the failed first attempt are recorded as-is (they are the operator-permission failure, not a product defect); no attempt was made to prove they cannot recur because the cause was removed (umask + explicit ownership)",
    "Backup verified by sha256 + PRAGMA quick_check, not by an actual restore",
    "The rollback was exercised for the same tip but not re-verified by restoring from the backup",
    "settings digest32 is self-derived (4a6f2292...) and is not byte-comparable with the 2.58.257 document value (different column derivation); row count 549 and the prompts digest 368b85de91e539a2 do match the 2.58.257 record",
    "Map-level `requirements_gate.py check --stage deploy` on the whole unified-reply map reports map-wide inventory failures (273, rows are not individually candidate-bound); the release authorisation used here is the per-release delta review, consistent with 2.58.250-257 practice, and the maps were not modified"
  ],
  "artifacts": [
    "authorisation: ../delta-review-r1.md (sha256 829fef02...)",
    "assembly: ../assembly.md"
  ]
}
```

## 1. Что сделано

| Шаг | Результат |
|---|---|
| 1 | Прод до деплоя: `9516c9125` / 2.58.257, tracked-dirty 0, local+public 200 `no-store`, схема v49 |
| 2 | Backup 6 816 780 288 B, sha256 `da214268…`, `quick_check=ok`, v49, mode 600 adminbot, keep=2 |
| 3 | `disk cleanup --apply`: удалён `predeploy-258256`, освобождено 6 741 397 504 B; пул = 258257 + 258258, вариантов к удалению 0 |
| 4 | `git fetch` ветки `release/ur-ban02-2.58.258` → `FETCH_HEAD 886d11073`; checkout detached, HEAD/tree/dirty/blob/APP_VERSION сверены |
| 5 | Манифест: `deployed_sha=886d11073`, `version=2.58.258`, `effect=deploy`, `previous=9516c9125/2.58.257`, rc=0 |
| 6 | Health local 200 `{"status":"ok","version":"2.58.258"}` `no-store`; public HTTP/2 200 то же; `/api/health` 200 |
| 7 | `active/running`, `NRestarts=0`, MainPID 945255, один процесс `bot.py` |
| 8 | Identity `verified_deployed`: deployed==checkout==git HEAD, deployed_at 11:58:04.45 < process_started 11:58:05.86, version_provenance consistent |
| 9 | Схема до/после: v49, 130 таблиц, 327 объектов, `ddl_sha16=9b3fba48bfc4dde7`, хеш имён `318ba366e5e03766` — DDL 0 |
| 10 | Settings 549 / prompts 29 / embedding 4 (active gen2 `gemini-embedding-001` 3072, `graph_facts_vec`) — до == после; prompts-дайджест совпал с записью 2.58.257 |
| 11 | Bundle: `/web/index.html` 200, 1 543 225 B, 18 пинов `2.58.258`, 0 пинов `2.58.257`; `/web/app.js` 200, 2 722 117 B, sha равен диску (`781bac1c…`), 0 пинов; `/web/static/app.css` 200 |
| 12 | Journal нового PID: 268 строк, 0 ERROR, 0 CRITICAL, 0 Traceback, 0 упоминаний `direct_execution`; 2 WARNING — известный класс A06 (`smart_archive` superseded), тот же и на 2.58.257 |
| 13 | Credential-scan: 14 значений, 0 совпадений в journal/index/app.js |
| 14 | UR-BAN-02 live: A — `stop_reason=max_steps`, шаги 16 == предел, материал сохранён; B — env-политика 3 не протекает при budgets OFF (`limits_enforced=false`, предел 16); C — явная политика 3 применяется; `all_ok=true` |
| 15 | Disk финал: свободно 45 237 600 KB (43.1 GiB, 54 %), своих временных файлов нет, фоновых процессов нет |

## 2. Инцидент первой попытки (честно)

Первый прогон (11:55:00) выполнил манифест и рестарт при `umask 077` в операторской оболочке. `git checkout`
только что перезаписал файлы, отличающиеся между 2.58.257 и 2.58.258, как `root:root 0600`; служебный
пользователь `adminbot` не смог прочитать `config/settings.py` (`PermissionError: [Errno 13]`), сервис ушёл в
auto-restart (15 запусков, public `/healthz` 502). Откат на `9516c9125` выполнен в 11:56:43 (манифест
`effect=rollback`), health 200 через 12 с, схема осталась v49. Повторный деплой — с `umask 022`, явным
`chown adminbot:adminbot` и `chmod 644/755` для всех 80 изменённых путей, с проверкой чтения под служебным
пользователем; старт 11:58:06 успешен.

Причина — механическая (права файлов в операторской оболочке), не продуктовый код: байты релиза идентичны
ревьюированному кандидату. Данные не затронуты: падение происходило на импорте `config.settings`, до БД и сети;
fingerprint схемы одинаков во всех попытках.

## 3. Откат

`git checkout --detach 9516c9125` + `tools/release_manifest.py --effect rollback --restart`. База на сервере есть,
релиз code-only: схема v49 валидна для обеих версий, ни таблицы, ни строки релиз не добавил. Откат уже
выполнялся фактически в ходе инцидента и подтверждён health/процессом/схемой.

## 4. Честные пробелы

См. `not_verified`: живой Telegram-ход через adaptive-цепочку не прогонялся (проверен исполняемый путь на
выложенном коде), восстановление из бэкапа и повторный откат проверены наличием базы/схемы, а не выполнением,
`settings`-дайджест самосчитанный (row count и prompts-дайджест совпадают с записью 2.58.257).
