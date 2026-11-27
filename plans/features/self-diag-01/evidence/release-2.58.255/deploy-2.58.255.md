# Деплой 2.58.255 (SELF-DIAG-01 D6-19/D6-20: аналитика самодиагностики + `self_diag_samples` v49) — production

- **Кандидат (код):** `5ebdb98b30c4236bcdd074002797edd457bf3b13`, ветка `feat/selfdiag-d6-analytics`, база `10f389d74` (2.58.254).
- **Релизная ветка:** `release/selfdiag-d6-2.58.255` от кандидата; единственный дополнительный коммит — `aa4e9098a` «bump APP_VERSION and version pins».
- **Авторизация:** `plans/features/self-diag-01/evidence/d6-implementation-2026-11-27/review-r1.md`
  sha256 `85ca459e4b05336d8e260633540f6d991c6826cce755ff3595a9af7e71fe8fe9`, verdict `APPROVED_FOR_DEPLOY`,
  candidate `5ebdb98b3`, base `10f389d74`, 0 blocking findings; контракт `d6-19-d6-20-contract-2026-11-27.md`
  sha256 `e8510f093979b97e1f0e8368b742792ee67b9867d5cd53a5507b791e5e808f8a`.
- **Режим:** один recon (read-only, 01:03:01Z) + один основной прогон (01:05:54Z → 01:26:17Z) + отдельный
  шаг golden-прогона (01:28:59Z) + финальные read-only проходы до 02:07Z. Второго checkout, второго рестарта,
  merge и смены embedding-модели не было: `NRestarts=0`, один процесс.
- **Production:** `2.58.255`, `/healthz` local+public 200 `no-store`, identity `verified_deployed`,
  схема 48 → 49 (ровно `self_diag_samples` + его индекс), golden-прогон на выложенном SHA записан.
- **Вердикт: `DEPLOYED_AND_VERIFIED`** по всем обязательным пунктам постановки; незакрытых обязательных
  проверок нет. Отклонения harness и честные пробелы — §6.

```json
{
  "release": "2.58.255",
  "content": "D6-19/D6-20: analytics dashboard reads real incident/observed/golden/code-check sources with honest nulls, and a new 300s maintenance tick stores host/DB/WAL/queue samples in the additive self_diag_samples table (schema 49) with 30-day retention",
  "deployed_sha": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
  "tree": "c078b8f817a99e9ae0e4ca9e99dc734aa6facf62",
  "candidate_sha": "5ebdb98b30c4236bcdd074002797edd457bf3b13",
  "branch": "release/selfdiag-d6-2.58.255",
  "checkout_mode": "detached HEAD at the reviewed release tip (production had no local branch, as in 2.58.254)",
  "previous_sha": "10f389d74674edb7b743384e0a0695e825189f43",
  "previous_version": "2.58.254",
  "rollback_sha": "10f389d74674edb7b743384e0a0695e825189f43",
  "rollback_version": "2.58.254",
  "version_bump": {
    "commit": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
    "files": 32,
    "insertions": 35,
    "deletions": 35,
    "proof": "git diff 5ebdb98b3..aa4e9098a: 35 changed line pairs; substituting 2.58.254 -> 2.58.255 (and 2\\.58\\.254 -> 2\\.58\\.255 in 4 js tests) reproduces every added line byte-for-byte; the only exception by design is config/settings.py, whose single changed line is the APP_VERSION constant with an inline release-history comment, and whose delta is exactly the leading literal APP_VERSION = \"2.58.255\". 35/35 version-only, non-version changes 0.",
    "settings_history_note_not_extended": "the single-line release history comment in config/settings.py was intentionally not extended with a 2.58.255 paragraph, so the bump stays provably version-only; this release's record is this file"
  },
  "release_diff_vs_base": {
    "files": 45,
    "reviewed_candidate_files": 14,
    "version_only_files": 31,
    "note": "14 files are exactly the reviewed candidate set (8 product + 1 script + 3 new tests + f8 re-pin + 1 EXPECTED_GRACE line); the remaining 31 are insensitive to the version bump only"
  },
  "routes_pin": {
    "constant": "ROUTES_SHA256_F11",
    "pinned_in": "tests/test_round1025_f8_registry.py:138",
    "pin_value": "6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30",
    "deployed_file_sha256": "6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30",
    "git_blob_sha256": "6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30",
    "re_pinned": false,
    "reason": "the version bump does not touch web/api/routes.py, so the bytes are unchanged from the reviewed candidate; no re-pin was needed and none was made"
  },
  "predeploy_checks": {
    "focused_suites": {
      "files": ["tests/test_self_diag_samples.py", "tests/test_self_diag_analytics_sources.py",
                "tests/test_record_self_diag_golden.py", "tests/test_round1025_f8_registry.py",
                "tests/test_checkup_contract.py", "tests/test_p0_scheduler_loop.py"],
      "result": "101 passed",
      "note": "identical to the independent review's 101 passed"
    },
    "base_red_parity": {
      "files": 8,
      "result": "12 failed, 168 passed",
      "failed_names": [
        "test_outgoing_guard_round1022.py::TestTelegramSendWrappers::test_send_rich_message_sanitizes_and_uses_html_mode",
        "test_outgoing_guard_round1022.py::TestTelegramSendWrappers::test_send_rich_message_markdown_cover_uses_markdown_link",
        "test_outgoing_guard_round1022.py::TestSendPointsCoverage::test_every_send_point_is_registered_or_allowlisted",
        "test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff",
        "test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools",
        "test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged",
        "test_unified_image_request_round1026.py::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline",
        "test_webapp_f9_round1025.py::TestInvariants::test_secrets_count_28",
        "test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface",
        "test_mod_acl_ux_01_m4_module_params.py::test_js_fixture_matches_live_contract",
        "test_status_section_ui_merge_round1019.py::TestStatusSectionMerge::test_mode_version_line_removed",
        "test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched"
      ],
      "verdict": "identical to base-red-compare.json recorded by the candidate evidence; no new red"
    }
  },
  "timings": {
    "recon_utc": "2026-11-27T01:03:01Z",
    "deploy_start_utc": "2026-11-27T01:05:54Z",
    "backup_written_utc": "2026-11-27T01:06:21Z",
    "manifest_utc": "2026-11-27T01:09:02.635234Z",
    "process_started_utc": "2026-11-27T01:09:05Z",
    "migration_backup_guard": "01:09:09.413Z -> 01:16:05.212Z (415.8s, VACUUM INTO of the 6.7 GB SQLite on the prod volume)",
    "migration_result": "user_version=49 at 01:16:05.218Z",
    "health_up_after_s": 338.2,
    "health_up_note": "338.2 s is the sum of the two harness wait windows; the first 200 on /healthz came at ~01:16:05Z, i.e. ~420 s after the restart, immediately after the migration backup-guard finished (the gap between the two passes is not counted)",
    "post_gate_finished_utc": "2026-11-27T01:26:17Z",
    "golden_run_utc": "2026-11-27T01:28:59Z"
  },
  "health": {
    "local": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.255\"}", "cache_control": "no-store"},
    "public": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.255\"}", "cache_control": "no-store"},
    "api_health": {"status": 200, "body": "{\"status\":\"ok\"}"}
  },
  "service": {
    "ActiveState": "active", "SubState": "running", "NRestarts": "0",
    "MainPID": "753466", "ActiveEnterTimestamp": "Fri 2026-11-27 01:09:05 UTC",
    "process_count": 1
  },
  "identity": {
    "verdict": "verified_deployed",
    "checks": {
      "deployed_sha_target": true, "deployed_sha_head": true, "tree_target": true,
      "version_manifest": true, "previous_sha_base": true, "previous_version_prev": true,
      "effect_deploy": true, "dirty_false": true, "health_local_version": true,
      "health_public_version": true, "nrestarts_zero": true, "process_count_one": true,
      "deployed_at_before_process_start": true
    },
    "failed": [], "unresolved": []
  },
  "manifest": {
    "deployed_sha": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
    "version": "2.58.255",
    "previous_sha": "10f389d74674edb7b743384e0a0695e825189f43",
    "previous_version": "2.58.254",
    "dirty_tracked": false, "effect": "deploy", "deployer": "devops-2.58.255", "schema": 1,
    "deployed_at": "2026-11-27T01:09:02.635234Z"
  },
  "schema": {
    "before": {"user_version": 48, "tables": 129, "indexes": 121, "ddl_objects": 250,
               "ddl_sha16": "54cfffdd9c2e3abf", "schema_migrations": [37, 48]},
    "after": {"user_version": 49, "tables": 130, "indexes": 122, "ddl_objects": 252,
              "ddl_sha16": "3510907ec8be3931", "schema_migrations": [38, 49]},
    "ddl_delta_objects": ["table:self_diag_samples", "index:idx_self_diag_samples_ts"],
    "ddl_delta": 2,
    "book_row": [49, "self_diag_samples_v49"],
    "sample_columns": 22,
    "additive_only": true,
    "data_loss": "none: CREATE TABLE/INDEX IF NOT EXISTS + PRAGMA user_version only; no UPDATE/DELETE/backfill; prompts/settings/embedding/rows intact (see settings, embedding)",
    "settings": {"rows": 549, "digest32": "aae303c40f91c56f58b9c485c25702fe",
                 "max_updated_at": "2026-11-25T12:19:45.967309+00:00",
                 "rows_updated_in_deploy_window": 0,
                 "note": "digest formula md5(join(sorted(key\\tcategory\\tjsonb_text), '\\n')) — identical to the value recorded at 2.58.254"},
    "prompts": {"rows": 29, "sha256_16": "368b85de91e539a2",
                "note": "sha256[:16] of sorted 'key\\tvalue' over prompts.* — identical to the value recorded at 2.58.254"},
    "embedding": {"rows": 4, "by_status": {"active": 1, "superseded": 3},
                  "active": [{"generation_id": 2, "index_name": "graph_facts_vec",
                              "namespace": "default", "model": "gemini-embedding-001", "dims": 3072}],
                  "pre_equals_post": true, "model_swap": 0}
  },
  "samples": {
    "rows_at_gate": 2,
    "rows_final": 10,
    "first_sample_utc": "2026-11-27T01:21:05Z",
    "last_sample_utc": "2026-11-27T02:06:05Z",
    "cadence_seconds": 300,
    "pid": 753466,
    "process_started_at": 1795741749,
    "pid_matches_mainpid": true,
    "first_cpu_percent": null,
    "later_cpu_percent": [8.1, 4.7, 7.6, 7.5, 7.0, 7.7, 7.4, 7.2, 6.8],
    "db_bytes_first": 6705410048,
    "db_bytes_last": 6705700864,
    "db_growth_bytes_real": 290816,
    "wal_bytes": 4581472,
    "shm_bytes": 32768,
    "queue_depth": 0,
    "retention_probe": {
      "inserted_row_ts_offset_days": -31,
      "pruned_by_maintenance_tick": true,
      "rows_left": 0,
      "note": "a synthetic row older than 30 days was inserted after the first tick and was deleted by the same tick's prune path; nothing was left behind"
    }
  },
  "endpoint": {
    "route": "GET /api/status/self-diagnosis",
    "auth": "loopback HTTP with initData signed by the deployed settings.API_TOKEN, harness user 424242001",
    "http": 200,
    "incidents": {"available": true, "measured": true, "reason": null, "scope": "job_watchdog",
                  "active": 3, "unacknowledged": 3, "in_window": 2,
                  "by_subsystem": ["qnd.event: 1 (repeats 20, ERROR)", "summary: 1 (repeats 3, ERROR)",
                                   "vision.media: 1 (repeats 12, ERROR)"],
                  "errors_by_component": [{"component": "incidents", "errors": 2},
                                          {"component": "summary", "errors": 1}]},
    "observed_vs_hypothesis": {"available": true, "measured": false,
                               "reason": "no_diagnostic_runs_in_window",
                               "observed": null, "correlated": null, "not_checked": null,
                               "runs": 0, "observed_share": null,
                               "hypothesis": null, "hypothesis_available": false,
                               "hypothesis_share": null, "note": "no_hypothesis_producer"},
    "golden_eval_after_run": {"available": true, "measured": true, "reason": null,
                              "run_ts": 1795742939, "case_total": 37, "passed": 37,
                              "failed": 0, "false_diagnosis": 0, "false_diagnosis_ids": [],
                              "code_sha": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9", "schema": 1},
    "golden_eval_before_run": {"available": false, "measured": false,
                               "reason": "no_golden_run_recorded", "case_total": null,
                               "passed": null, "false_diagnosis": null},
    "code_checks": {"available": true, "measured": false, "reason": "no_reads_in_window",
                    "reads": null, "sha_verified_reads": null, "sha_unproven_reads": null,
                    "wrong_sha_reads": null, "mismatch_reasons": {}},
    "db_growth": {"available": true, "measured": true, "sample_count": 3, "segments": 1,
                  "db_bytes_now": 6705410048, "wal_bytes_now": 4581472,
                  "db_growth_bytes": 0, "wal_growth_bytes": 0, "free_delta_bytes": -249856,
                  "source": "self_diag_samples", "db_scope": "sqlite"},
    "queue_growth": {"available": true, "measured": true, "sample_count": 3, "segments": 1,
                     "peak_depth": 0, "delta_depth": 0, "current": {"depth": 0, "oldest_age_seconds": null}},
    "resources_process_segments": 1,
    "resources_samples_in_payload": 3,
    "honest_zero_audit": {
      "known_absences_are_null_with_reason": ["observed_share", "runs", "code reads", "golden before the run", "hypothesis"],
      "measured_zeros_present": ["db_growth_bytes=0 while measured=true and sample_count=3", "wal_growth_bytes=0", "queue depth=0 after a successful read"],
      "invented_numbers_found": 0
    }
  },
  "golden_run": {
    "command": "venv/bin/python -m scripts.record_self_diag_golden (deployed checkout, unchanged code)",
    "rc": 0,
    "seconds": 8.8,
    "stdout": "self-diag golden: cases=37 passed=37 failed=0 skipped=0 error=0 false_diagnosis=0 code=aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9 dirty=False",
    "event": {"id": 628937, "ts": 1795742939, "component": "self_diag", "stage": "golden",
              "level": "INFO", "schema": 1, "case_total": 37, "passed": 37, "failed": 0,
              "false_diagnosis": 0, "code_sha": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
              "dirty": false, "runner": "pytest"},
    "visible_in_payload": true
  },
  "bundle": {
    "app_js": {"served_status": 200, "served_bytes": 2718456,
               "served_sha256": "89918f7ee73703773d3d135a637a8ad7e884d491265ab154f725279ab04cd8a2",
               "disk_sha256": "89918f7ee73703773d3d135a637a8ad7e884d491265ab154f725279ab04cd8a2",
               "equals_disk": true},
    "index": {"status": 200, "bytes": 1542172,
              "sha256": "0c6bf776707cdf6fb086593ed3fdef6b6ee56427358c9ba38d3558d870e73067",
              "pins_v_258255": 18, "pins_v_258254": 0, "total_v_pins": 18}
  },
  "ui": {
    "how": "the production index.html bytes as served + web/app.js (byte-identical to the checkout) served locally; /api/me, /api/status, /api/config are real production captures; the analytics block is the real production payload (with-data) and its documented empty/unavailable forms for the other two states",
    "viewports": ["1440x900", "390x844"],
    "states": ["with-data", "no-history", "unavailable"],
    "runs": 6,
    "console_errors": 0,
    "page_errors": 0,
    "horizontal_overflow": 0,
    "new_posts": 0,
    "with_data_text": "Инциденты: 3 активных (watchdog задач) · по подсистемам: qnd.event: 1, summary: 1, vision.media: 1 · ошибки по компонентам: incidents: 2, summary: 1 | Доля observed не измерена: диагностических прогонов в окне нет | Golden eval: 37/37 · false diagnosis: 0 · прогон 27.11.2026, 13:28:59 · код aa4e9098a3dc | Проверок кода в окне нет — счётчик не измерен | Рост за 24 ч: БД 0 Б, WAL 0 Б, свободно +6.07 ГБ · срезов: 3 · сегментов процессов: 1",
    "no_history_text": "Golden eval: прогонов не записано (запускается скриптом, не таймером) | История начнёт копиться после выкладки: срезов: 0 (следующий — через ≤5 мин) | false diagnosis: 0 отсутствует",
    "unavailable_text": "5 строк «источник недоступен (store_unavailable)» (инциденты, доля observed, golden, проверки кода, история ресурсов), в этих строках нет ни одной цифры",
    "verdict": "PASS"
  },
  "journal": {
    "window": "2026-11-27T01:05:00Z -> 02:07Z",
    "lines": 3338, "errors": 4, "warnings": 89, "tracebacks": 2, "http_5xx": 0,
    "error_attribution": [
      "01:09:02 services.mca_events SUMMARY_RUN_DONE outcome=failed — PID 686533, the OLD process before restart; this job family had 16 errors in the 2.58.254 baseline",
      "01:09:02 apscheduler SummarySchedulerService._tick exception — PID 686533 (old process, shutdown window)",
      "01:21:05 services.anticliche_worker sources_unavailable — new PID, external source fetch failure, same class as documented at 2.58.254",
      "01:21:05 services.anticliche_worker wikipedia fetch_error — same class"
    ],
    "traceback_attribution": [
      "old PID 686533: SummarySchedulerService._tick (shutdown window)",
      "new PID 753466: services.qnd_diagnostics._rows aiosqlite fetch — documented baseline class (2 errors at 2.58.254)"
    ],
    "changed_module_mentions": {"self_diag_samples": 7, "memory_maintenance": 18,
                                "tool_router": 0, "checkup": 0, "routes.py": 0,
                                "app.js": 0, "index.html": 0},
    "attribution_verdict": "no ERROR/WARNING line is attributed to the new modules; the 7 self_diag_samples mentions are scheduler/job lines"
  },
  "credentials": {
    "scanned_keys": 13, "scanned_values": 13,
    "scope": "post-deploy journal (3490 lines) + served web/app.js + served index.html",
    "hits": 0
  },
  "backup": {
    "path": "backups/predeploy-258255-20261127T010554Z.db",
    "bytes": 6705086464,
    "sha256": "dd84fa4b5121bbf58713cd7e8279978d80c2fff9973e2779e9945bacf69e70c2",
    "quick_check": "ok", "quick_check_seconds": 153.9, "copy_seconds": 26.7, "sha_seconds": 6.3,
    "user_version": 48, "tables": 129, "schema_migrations": [37, 48],
    "mode": "600 adminbot:adminbot",
    "companions_removed": ["predeploy-258255-20261127T010554Z.db-shm (32768 B)",
                           "predeploy-258255-20261127T010554Z.db-wal (0 B)"],
    "migration_copy": {"name": "pre_migration_20261127_010909.db", "bytes": 6319206400,
                       "created_utc": "2026-11-27T01:13:38Z", "keep": 1,
                       "note": "pre-existing migration backup-guard behaviour (VACUUM INTO, keep=1), not a deploy artefact of this harness"}
  },
  "disk": {
    "audit": {"rc": 0, "top_categories": ["deploy_backup 6.7 GB", "db_backup 6.3 GB", "facts_export 8.4 MB"]},
    "cleanup_dry_run_before": {"rc": 0, "candidates": 1, "bytes": 6520946688,
                               "would_delete": "predeploy-258253-20261126T114059Z.db (deploy_keep_newest_2)"},
    "cleanup_apply": {"rc": 0, "deleted": 1, "bytes_freed": 6520979456, "errors": 0},
    "cleanup_dry_run_after": {"rc": 0, "candidates": 0},
    "deploy_pool_after": ["predeploy-258254-20261126T211619Z.db", "predeploy-258255-20261127T010554Z.db"],
    "deploy_pool_keep": 2,
    "avail_bytes_before_deploy": 49199341568,
    "avail_bytes_after_cleanup": 46640091136,
    "use_pct_after": 54,
    "backups_dir_bytes": 19688924350,
    "free_space_note": "the 2.6 GB net decrease vs pre-deploy is the new 6.7 GB deploy backup + the 6.3 GB migration copy, offset by the 6.5 GB keep=2 deletion"
  },
  "rollback": {
    "target": "10f389d74674edb7b743384e0a0695e825189f43",
    "target_version": "2.58.254",
    "mode": "code-only: git checkout --detach <base> + tools/release_manifest.py --effect rollback + systemctl restart admin_bot",
    "dry_run_rc": 0,
    "base_commit_present": true,
    "diff_files_total": 45,
    "code_diff_files_excl_plans": 44,
    "new_table_consequence": "SQLite keeps the inert self_diag_samples table + idx_self_diag_samples_ts and the schema_migrations row (49,'self_diag_samples_v49'); user_version stays 49. The 2.58.254 runner sees no step > 49, applies nothing, runs no backup-guard, and never SELECTs the table. Behaviour, data and existing features are unaffected; re-deploying 2.58.255 is a no-op migration and old samples survive to their 30-day retention.",
    "caveat": "requires MCA_SCHEMA_MIGRATIONS_ENABLED=ON for the forward direction; it is the existing default and was effectively ON (the migration ran)"
  },
  "not_verified": [
    "live observed-share and code-check numbers: no diagnostic run happened in the window, so the payload is null + reason (contract §7 honest unknown); instrumentation itself is covered by T11-T14 and the payload shape is visible in the UI as «не измерена»",
    "hypothesis share: parked by contract (no producer); the API returns null + no_hypothesis_producer and the UI prints no zero",
    "PostgreSQL database size sampling: excluded by contract (db_scope=sqlite)",
    "rollback was verified by dry-run and by reading the migration runner, not by an actual rollback of production"
  ],
  "deviations": [
    "git pull --ff-only was not applicable: the production checkout is a detached HEAD (no local branch, same as 2.58.254). The equivalent verified sequence was used: fetch the release ref from origin, assert origin SHA == reviewed release tip, git checkout --detach, then assert HEAD/tree/APP_VERSION/dirty.",
    "The first gate pass aborted its 240 s health window: startup ran the pre-existing migration backup-guard (VACUUM INTO of the 6.7 GB SQLite) for 415.8 s, so /healthz only answered at ~01:16:20Z. No second checkout and no second restart were performed; the post-deploy gate continued read-only against the same process and deployment.",
    "scripts/record_self_diag_golden.py invoked as a path (python scripts/record_self_diag_golden.py) exits rc=2 with 'metadata error: golden set import failed: ModuleNotFoundError' because load_cases executes tests/test_self_diag_golden.py without putting the repo root on sys.path. Reproduced locally on the release tip. Invoked as a module (python -m scripts.record_self_diag_golden) it works and was used for the recorded run; the code was not modified. This is a real defect for the documented path invocation and is handed to Builder as a release finding (the event and payload evidence above are genuine).",
    "The local /healthz cache-control read returned null in the first pass because the harness compared headers case-sensitively; the re-read with a case-insensitive lookup shows no-store (both local and public).",
    "The prompt digest printed by the gate's own formula (md5 of key\\tcategory\\tvalue) differs from the 2.58.254 record; the exact 2.58.254 value 368b85de91e539a2 is reproduced as sha256[:16] of sorted 'key\\tvalue', which proves prompts are unchanged. Settings digest32 matches the recorded value under the documented formula.",
    "The UI gate serves the production index.html bytes and the byte-identical app.js locally (large public fetches from this workstation time out), with /api/me taken from the real production response where only is_global_admin is forced true so the admin-only section renders; /api/status and /api/config are real production captures. No production write, no second poller, no new route."
  ],
  "artifacts": [
    "gate-2.58.255.json (full machine data: pre/post snapshots, samples, payload, disk, rollback)",
    "endpoint-payload.json (real production payload after the golden run)",
    "ui-report.json + ui-{1440,390}-{with-data,no-history,unavailable}.png",
    "review-r1.md (authorisation, in d6-implementation-2026-11-27/)"
  ]
}
```

## 1. Порядок выполнения

| шаг | что выполнено | результат |
|---|---|---|
| 1 | recon (read-only, один коннект, 15 с таймаут) | HEAD `10f389d74`, detached, tracked-dirty 0, manifest 2.58.254, unit active `NRestarts=0`, 1 процесс, схема 48, `self_diag_samples` нет, доступно 49.2 ГБ, deploy-пул 258253+258254 |
| 2 | pre-snapshot в том же прогоне (git/unit/manifest/health/SQLite/embedding/диск/backups) | rc=0 |
| 3 | pre-deploy backup `sqlite3.backup(pages=4096)` при `mode=ro` → `backups/predeploy-258255-…db`, `chown adminbot:adminbot`, `chmod 600` | 6 705 086 464 B, 26.7 с на копирование |
| 4 | verify: sha256 + `PRAGMA quick_check` + метаданные; удаление `-shm`/`-wal` компаньонов | `ok`, 153.9 с, `user_version 48`, 129 таблиц |
| 5 | `git fetch --prune origin +refs/heads/release/selfdiag-d6-2.58.255:…`, сверка `origin/<branch>` == релизный tip | совпало (`aa4e9098a`) |
| 6 | `git checkout --detach aa4e9098a…`, сверка HEAD/tree/APP_VERSION/dirty | tree `c078b8f81`, `2.58.255`, dirty 0 |
| 7 | `venv/bin/python tools/release_manifest.py --deployer devops-2.58.255` | rc=0, `deployed_at 01:09:02.635234Z`, previous 2.58.254 |
| 8 | `systemctl restart admin_bot` | rc=0; миграция завершилась в 01:16:05Z (`user_version=49`) |
| 9 | post-gate (read-only): health, identity, схема/DDL-дельта, тики срезов, endpoint, bundle, журнал, credential-scan, диск, rollback | rc=0 (01:26:17Z) |
| 10 | golden-прогон на выложенном SHA (`-m`) + сверка события и payload | rc=0, 37/37, `false_diagnosis=0` |
| 11 | `manage.py disk audit` / `cleanup` (dry-run) / `cleanup --apply` / `cleanup` (dry-run) | 1 кандидат → удалён 1, освобождено 6 520 979 456 B, после — 0 кандидатов |
| 12 | UI-гейт 3 состояния × 1440/390 на выложенных байтах | PASS, 0 ошибок консоли |
| 13 | уборка: `/tmp/rel255`, `/tmp/rel255b` удалены, процессов не осталось | `tmp_left=[]`, `stray=[]` |

## 2. Что чем проверено

- **На работающем процессе (HTTP):** `/healthz` local (127.0.0.1:8000) и public (duckdns) — 200, `no-store`,
  версия 2.58.255; `/api/health` 200; `/api/status/self-diagnosis` — 200 с подписанным initData.
- **На выложенном checkout:** sha256 `web/api/routes.py` (== git blob == пин), sha256 `web/app.js`,
  `PRAGMA user_version`, `sqlite_master`, `schema_migrations`, `mca_events`, `self_diag_samples`.
- **На проде через psql-пул приложения:** `bot_settings` (549 строк, digest32), `prompts.*` (29 строк), промпт-диджесты в двух формулах.
- **Тестами на релизном tip:** 101 passed в фокусных наборах; 12 failed ровно с именами base-red.
- **UI:** локальный сервер отдаёт production-байты `index.html`/`app.js`; Playwright (chrome, headless) 6 прогонов.

## 3. Ключевые наблюдения

- Миграция 48→49 добавила ровно два объекта: `self_diag_samples` (22 колонки) и `idx_self_diag_samples_ts`;
  строка книги `(49,'self_diag_samples_v49')`; `ddl_sha16` изменился только за счёт них. Существующие
  таблицы/строки не тронуты (`CREATE ... IF NOT EXISTS` + `PRAGMA user_version`), данных не потеряно.
- Писатель реально работает: 10 срезов по 300 с, `pid=753466 == MainPID`, `process_started_at` совпадает,
  первый `cpu_percent` = NULL, далее 4.7–8.1 %, `db_bytes` вырос на 290 816 B за окно, `wal/shm` читаются
  из файлов, `queue_depth` = 0 после успешного чтения.
- Ретенция проверена не «по коду», а на проде: вставленная строка старше 30 дней удалена тем же тиком.
- Витрина честна: где источник пуст — `null` + причина; где прочитан — реальные числа (нулевой рост БД
  показан как 0 при `measured=true` и `sample_count=3`); «против неправильного SHA» и «hypothesis» не
  выдаются за ноль.
- Golden-прогон на выложенном SHA дал 37/37 и `false_diagnosis=0`; событие `self_diag_golden_run` (id 628937)
  видно в payload (`available=true`, `run_ts` совпадает).
- Пин маршрутов не менялся: bump не трогает `web/api/routes.py`; `ROUTES_SHA256_F11` совпал с фактическими
  байтами выложенного файла и с его git-блобом — осознанного re-pin не требовалось и он не делался.
- В journal и отдаваемом бандле нет ни одного из 13 credential-значений.

## 4. Откат

`git checkout --detach 10f389d74` + `release_manifest --effect rollback` + `systemctl restart admin_bot`
(code-only; dry-run rc 0, база присутствует, 45 файлов в диффе, 44 вне `plans/`).
Последствие новой таблицы описано в блоке `rollback.new_table_consequence`: таблица, индекс и строка
книги остаются инертными, `user_version=49`, старый код их не читает; поведение и данные не затрагиваются.

## 5. Гигиена

`/tmp/rel255` и `/tmp/rel255b` удалены вместе с junit-временными файлами golden-скрипта; фоновых процессов
не осталось; unit — один процесс; deploy-пул ровно 2; dry-run очистки после `--apply` — 0 кандидатов;
свободно 46 640 091 136 B (54 % занято). Единственный крупный остаток сверх плана — штатный
`pre_migration_20261127_010909.db` (6.32 ГБ, keep=1) миграционного backup-guard, сохранён как копия откатa.

## 6. Отклонения и честные пробелы

См. `deviations` и `not_verified` в блоке выше. Кратко: detached-проверка вместо `git pull --ff-only`;
первый проход гейта не дождался health из-за 415.8 с миграционного VACUUM INTO (без второго рестарта);
вызов golden-скрипта путём падает по `ModuleNotFoundError` — записанный прогон сделан через `-m`,
дефект вызова передан Builder'у; живой observed-share и code-checks остаются честным unknown до первого
реального диагностического прогона (контракт §7), hypothesis запаркован контрактом, PG-размер вне scope.

## 7. Ссылки

- Авторизация: `../d6-implementation-2026-11-27/review-r1.md` (sha256 `85ca459e…fe8fe9`).
- Контракт: `../d6-19-d6-20-contract-2026-11-27.md` (sha256 `e8510f09…808f8a`).
- Машинные данные: `gate-2.58.255.json`, `endpoint-payload.json`, `ui-report.json`, скриншоты `ui-*.png`.
- Предыдущий чекпоинт: `plans/features/mod-acl-ux-01/evidence/release-2.58.254/deploy-2.58.254.md`.
