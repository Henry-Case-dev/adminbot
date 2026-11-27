# Выкладка 2.58.256 — Q-07 (статистика поля допустимых фокусов) + исправление golden CLI

- **Версия production:** `2.58.256`, `/healthz` local+public 200 `no-store`.
- **Deployed SHA:** `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c`, tree `124f09d4dc65aae8811e9991d7f2d5ff2297c5fc`, ветка `release/2.58.256-bundle`, checkout detached (как в 2.58.254/2.58.255), tracked-dirty 0.
- **База / откат:** `aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9` (2.58.255), code-only.
- **Схема:** v49 до и после, `ddl_sha16` и хеш имён таблиц совпадают — DDL 0, миграций нет.
- **Авторизация кандидатов:** два независимых `APPROVED_FOR_RELEASE` с 0 blocking (sha256 ревью сверены с выданными значениями), контракт Q-07 сверен.

```json
{
  "release": "2.58.256",
  "content": "«Статус» показывает честную статистику поля допустимых фокусов по реальному журналу draw (состояние, порог нулевой модели, карта), а bootstrap-скрипт golden-самопроверки работает при запуске по пути из любого каталога",
  "branch": "release/2.58.256-bundle",
  "deployed_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
  "tree": "124f09d4dc65aae8811e9991d7f2d5ff2297c5fc",
  "checkout_mode": "detached HEAD at the release tip (production has no local branch, same as 2.58.254/2.58.255)",
  "previous_sha": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
  "previous_version": "2.58.255",
  "rollback_sha": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
  "rollback_version": "2.58.255",
  "authorisation": {
    "q07_review": {
      "path": "plans/features/vmq-onto-01/evidence/q07-implementation-2026-11-27/review-r1.md",
      "sha256": "4b2ead7a50258a1c0b531553b8691f2923c5632dc82557f8a3c0862c5dad6221",
      "verdict": "APPROVED_FOR_RELEASE", "blocking": 0,
      "candidate": "c7e6e95a397ed65def82a6220059a3c1f23a09d1", "base": "aa4e9098a",
      "reviewer_session": "ses_de4cd80caffeSVQWsXMoxMgMra"
    },
    "q07_contract": {
      "path": "plans/features/vmq-onto-01/evidence/q-07-contract-2026-11-27.md",
      "sha256": "6beab458aee7ec2357ec710cd08650e35f629e0cc72f2c1cfb796d661c3c0688"
    },
    "golden_review": {
      "path": "plans/features/self-diag-01/evidence/golden-cli-fix-2026-11-27/review-r1.md",
      "sha256": "2b110ea9fcc71ec672ee231834912ba6c5c570e54833867b7cc599ad26ac83e2",
      "verdict": "APPROVED_FOR_RELEASE", "blocking": 0,
      "candidate": "815087f784a3a3c3988a8c33d041342d91ef5705", "base": "aa4e9098a",
      "reviewer_session": "ses_de526fdd0fferT6gXrBIJ7uraU"
    }
  },
  "integration": {
    "merge_commits": ["e9b89619f (Q-07 c7e6e95a3)", "1d1cc43d6 (golden 815087f78)"],
    "conflicts": 0,
    "files_from_candidates": 8,
    "candidate_file_sha256_vs_reviewed_tip": {
      "services/mca_random_source.py": {"tip": "3cd75b5ad4dda13ac64fa603080acf470673b3548215f4be4651b26f57a30da3", "release": "3cd75b5ad4dda13ac64fa603080acf470673b3548215f4be4651b26f57a30da3", "equal": true},
      "services/status_service.py": {"tip": "56d5955f99b68442f2fb26ea808347460e41770831c053bc7ba780e1b497e229", "release": "56d5955f99b68442f2fb26ea808347460e41770831c053bc7ba780e1b497e229", "equal": true},
      "web/app.js": {"tip": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb", "release": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb", "equal": true},
      "web/index.html": {"tip": "a81940bfcf0750be9b3b10a54b62a030a5aa2793bd767651caf7920a5cc666ed", "release": "a81940bfcf0750be9b3b10a54b62a030a5aa2793bd767651caf7920a5cc666ed", "equal": true},
      "plans/features/vmq-onto-01/evidence/vmq-q0/null-calibration.json": {"tip": "fedbafc3cf79da2b22a29ca1e27dca408e12e48a5cdd324fd5aeb64a46b1a5d8", "release": "fedbafc3cf79da2b22a29ca1e27dca408e12e48a5cdd324fd5aeb64a46b1a5d8", "equal": true},
      "scripts/record_self_diag_golden.py": {"tip": "37afaadc279a1dc965bbe3f8f4ff8ea5fe483681c7f5a2e4fcb2857a2b7451ae", "release": "37afaadc279a1dc965bbe3f8f4ff8ea5fe483681c7f5a2e4fcb2857a2b7451ae", "equal": true},
      "tests/test_record_self_diag_golden.py": {"tip": "a20f9efa21b83edaeb5c8ca94bab7cd1e66a69a7f1152bec5d497089c25a9c60", "release": "a20f9efa21b83edaeb5c8ca94bab7cd1e66a69a7f1152bec5d497089c25a9c60", "equal": true},
      "tests/test_q07_field_stats.py": {
        "tip": "bd85207ce85543dc0628a0ad5ef3847f08222cb8dd7fa7f23923790359e24bac",
        "release": "deae50be146017f89a73ae5e9cfc388e74ec343fef243944d4b6e76cefc36f74",
        "equal": false,
        "reason": "the standard version bump rewrote exactly 3 version literals (255->256): docstring line 4, fixture `config_version` at lines 78 and 99. No behavioural line changed."
      }
    },
    "note": "the only reviewed file whose bytes changed between the reviewed tip and the release tip is tests/test_q07_field_stats.py, and only at the three version literals; every product file is byte-identical"
  },
  "version_bump": {
    "commit": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
    "files": 29,
    "insertions": 34,
    "deletions": 34,
    "proof": "git diff of the bump commit: 34 removed / 34 added lines; substituting 2.58.255 -> 2.58.256 reproduces every added line byte-for-byte (34/34 pairs), non-version-only line pairs 0. Includes config/settings.py APP_VERSION, the F8 meta doc, 25 test/tool version pins and the 3 version literals of the Q-07 test.",
    "settings_history_note_not_extended": "the single-line release-history comment in config/settings.py was not extended, so the bump stays provably version-only; this file is the release record"
  },
  "routes_pin": {
    "constant": "ROUTES_SHA256_F11",
    "canonical_pin": "tests/test_round1025_f8_registry.py:138",
    "pin_value": "6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30",
    "deployed_file_sha256": "6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30",
    "re_pinned": false,
    "reason": "neither candidate touches web/api/routes.py; the real bytes still match the canonical pin, so no re-pin was needed and none was made",
    "known_stale_duplicate": "tests/test_mca23_planned_vs_actual.py:42 still pins 453e17f8… and fails test_routes_pin_untouched identically on base and on this tip (pre-existing, Q07-BL-07)"
  },
  "predeploy_checks": {
    "focused_suites_release_tip": {
      "files": ["tests/test_q07_field_stats.py", "tests/test_record_self_diag_golden.py", "tests/test_status_service.py", "tests/test_round1025_f8_registry.py"],
      "result": "86 passed, 0 failed (18.13 s)"
    },
    "focused_suites_base_aa4e9098a": {
      "files": ["tests/test_record_self_diag_golden.py", "tests/test_status_service.py", "tests/test_round1025_f8_registry.py"],
      "result": "75 passed, 0 failed (9.13 s)"
    },
    "base_red_parity": {
      "result": "identical: zero failing node ids on base and on the release tip in the focused suites; the +11 tests are the 10 new Q-07 tests and the new CLI test",
      "known_pre_existing_red": "tests/test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched — 1 failed on base and 1 failed on tip, same node id, stale duplicate pin (Q07-BL-07)",
      "adjacent_reenacted": "tests/test_webapp_round1026_polygon.py + tests/test_mca23_planned_vs_actual.py on tip: 46 passed, 1 failed (same node id as base)"
    },
    "static": {
      "py_compile": ["services/mca_random_source.py", "services/status_service.py", "scripts/record_self_diag_golden.py", "config/settings.py"],
      "py_compile_rc": 0,
      "node_check_web_app_js": "rc 0",
      "js_dup_keys_guard": "METHODS-DUP-KEYS-OK keys=1876 duplicate-problems=0"
    }
  },
  "health": {
    "local": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.256\"}", "cache_control": "no-store"},
    "public": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.256\"}", "cache_control": "no-store"},
    "api_health": {"status": 200, "body": "{\"status\":\"ok\"}"}
  },
  "identity": {
    "verdict": "verified_deployed",
    "source": "deployed services.deploy_identity.collect_identity(repo_root, process_started_at=real /proc start of MainPID)",
    "deployed_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
    "checkout_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
    "deployed_sha_equals_git_head": true,
    "dirty": false,
    "version_provenance": {"runtime": "2.58.256", "manifest": "2.58.256", "consistent": true},
    "previous_sha": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
    "previous_version": "2.58.255",
    "effect": "deploy",
    "deployed_at": "2026-11-27T04:46:51.083656Z",
    "process_started_at": "2026-11-27T04:46:53Z",
    "deployed_at_before_process_start": true,
    "conflict": [],
    "checks": {
      "deployed_sha_head": true, "previous_sha_base": true, "previous_version_prev": true,
      "version_manifest": true, "effect_deploy": true, "dirty_false": true,
      "deployed_at_before_process_start": true
    }
  },
  "service": {
    "ActiveState": "active", "SubState": "running", "NRestarts": "0",
    "MainPID": "813709", "ActiveEnterTimestamp": "Fri 2026-11-27 04:46:53 UTC",
    "process_count": 1,
    "health_up_after_restart_s": 5.1
  },
  "schema": {
    "before": {"user_version": 49, "tables": 130, "indexes": 122, "ddl_objects": 252,
               "ddl_sha16": "87c4aed3e0e185fe", "schema_migrations": [12, 49],
               "migrations_count": 38, "table_names_hash": "318ba366e5e03766"},
    "after": {"user_version": 49, "tables": 130, "indexes": 122, "ddl_objects": 252,
              "ddl_sha16": "87c4aed3e0e185fe", "schema_migrations": [12, 49],
              "migrations_count": 38, "table_names_hash": "318ba366e5e03766"},
    "ddl_delta": 0,
    "note": "neither candidate contains DDL; the release tip was checked against the pre-deploy snapshot"
  },
  "preserved_state": {
    "settings": {"rows": 549, "digest32": "aae303c40f91c56f58b9c485c25702fe",
                 "max_updated_at": "2026-11-25T12:19:45.967309+00:00",
                 "formula": "md5(join(sorted(key\\tcategory\\tjsonb_text), '\\n'))[:32]",
                 "equal_before_after": true,
                 "equal_to_2_58_255_record": true},
    "prompts": {"rows": 29, "sha256_16_key_val": "368b85de91e539a2",
                "equal_before_after": true, "equal_to_2_58_255_record": true},
    "embedding": {"rows": 4, "by_status": {"active": 1, "superseded": 3},
                  "active": [{"generation_id": 2, "index_name": "graph_facts_vec",
                              "namespace": "default", "model": "gemini-embedding-001", "dims": 3072}],
                  "equal_before_after": true, "model_swap": 0}
  },
  "q07_live": {
    "route": "GET /api/status (loopback, initData signed with the deployed API_TOKEN, global-admin scope)",
    "http": 200,
    "random": {"enabled": true, "available": true, "recent_draws_scope": "global"},
    "field": {
      "ready": true, "policy_version": "mca-field-v1", "window_days": 30,
      "scope": "global", "maps": 76,
      "records": {"rows": 5000, "used": 163, "skipped_no_selection": 4769,
                  "skipped_unmappable": 68, "skipped_malformed": 0,
                  "by_source": {"quantum": 151, "pseudorandom": 12}},
      "primary": {
        "map_fingerprint": "56327a4c3ad9e10d", "cells": 3, "observations": 34,
        "weighting": "uniform", "state": "ok", "anomaly_kind": "blind",
        "anomaly_score": 2.304, "null_quantile": 2.789, "null_alpha": 0.99,
        "null_sims": 1000, "qualifying_cells": 0, "power_direction": null,
        "top_cells": [
          {"ref": "association_pair", "observed": 5, "expected": 11.333, "z": -2.304},
          {"ref": "archive_sample", "observed": 17, "expected": 11.333, "z": 2.062},
          {"ref": "belief_review", "observed": 12, "expected": 11.333, "z": 0.243}],
        "note": "no_cell_above_threshold"
      },
      "others": [
        {"map_fingerprint": "11e3202fb04d44bc", "cells": 2, "observations": 11, "state": "ok", "anomaly_kind": "blind"},
        {"map_fingerprint": "be391cdae42a9d22", "cells": 50, "observations": 10, "state": "insufficient_history", "anomaly_kind": "none"},
        {"map_fingerprint": "7bed2b74ae29faa9", "cells": 5, "observations": 8, "state": "insufficient_history", "anomaly_kind": "none"},
        {"map_fingerprint": "4010721f79955f3c", "cells": 5, "observations": 6, "state": "insufficient_history", "anomaly_kind": "none"}]
    },
    "ui_state": "ok_blind",
    "honest_result": "the real journal does reach calibrated state `ok` with kind `blind` (no cell above the 0.99 null quantile): the paragraph prints «Состояние: норма · порог нулевой модели 2.789 · аномалий 0», not `no_data`/`insufficient_history`",
    "independent_recomputation": {
      "method": "one bounded read-only SELECT over mca_random_draws (last 30 days, internal purpose `activation_selfcheck` excluded) grouped with the deployed module's pure functions map_fingerprint/canonical_cells/classify_field",
      "rows_30d_raw": 5213, "rows_30d_considered": 5213,
      "used": 163, "skipped_no_selection": 4769, "skipped_unmappable": 68,
      "skipped_malformed": 0, "maps": 76, "by_source": {"quantum": 151, "pseudorandom": 12},
      "top_map": {"map_fingerprint": "56327a4c3ad9e10d", "observations": 34, "cells": 3},
      "matches_payload": {"map_fingerprint": true, "observations": true,
                          "cells": true, "maps": true, "records_rows": true},
      "verdict": {"state": "ok", "kind": "blind", "null_quantile": 2.789, "null_sims": 1000}
    },
    "no_invented_number": "every number in the block is derived from rows actually read: 5000 sampled rows, 163 used, 76 maps, 34 observations / 3 cells in the primary map, threshold 2.789 from 1000 null simulations. Rows without a usable selection (4769) and unmappable rows (68) are counted, not silently converted into observations"
  },
  "golden_cli_live": {
    "plain_path_from_repo_root": {"rc": 0, "seconds": 8.16,
      "stdout": "self-diag golden: cases=37 passed=37 failed=0 skipped=0 error=0 false_diagnosis=0 code=c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c dirty=False"},
    "plain_path_from_unrelated_cwd": {"rc": 0, "seconds": 8.05, "cwd": "/tmp",
      "stdout": "self-diag golden: cases=37 passed=37 failed=0 skipped=0 error=0 false_diagnosis=0 code=c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c dirty=False"},
    "module_form": {"rc": 0, "seconds": 8.21,
      "stdout": "self-diag golden: cases=37 passed=37 failed=0 skipped=0 error=0 false_diagnosis=0 code=c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c dirty=False"},
    "second_golden_event_created": false,
    "event_count_before_after": [1, 1],
    "note": "all three runs used --dry-run, so nothing was written; the single recorded golden event is the pre-existing one from 2.58.255"
  },
  "bundle": {
    "app_js": {"served_status": 200, "served_bytes": 2722117,
               "served_sha256": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb",
               "disk_sha256": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb",
               "equals_disk": true, "_quantumFieldView_present": true},
    "index": {"served_status": 200, "served_bytes": 1543225,
              "served_sha256": "67ee949ffd04e75c91e81ca5c49340e83a09fc1f954a13e026fae6f22a5e4ab4",
              "disk_sha256": "a81940bfcf0750be9b3b10a54b62a030a5aa2793bd767651caf7920a5cc666ed",
              "equals_disk": false,
              "difference": "server-side version substitution only (nothing else): pins 2.58.256 x18, 2.58.255 x0",
              "field_block_present": true, "field_state_binding": true}
  },
  "ui": {
    "how": "release-tip web/index.html + web/app.js (app.js proven byte-identical to the served bytes) rendered locally with the REAL production /api/status payload captured at the gate; Playwright chromium, headless",
    "viewports": ["1440x900", "390x844"],
    "state": "ok_blind",
    "text": "Поле допустимых фокусов · окно 30 дней | Наблюдений 34 · ячеек 3 · карт 76 | Состояние: норма · порог нулевой модели 2.789 · аномалий 0",
    "numbers_on_screen": ["0", "2.789", "3", "30", "34", "76"],
    "numbers_from_payload_only": true,
    "no_overflow": [true, true],
    "field_after_mechanisms": [true, true],
    "console_errors": 0, "page_errors": 0,
    "verdict": "PASS"
  },
  "journal": {
    "window": "2026-11-27T04:46:51Z -> 04:54Z",
    "lines": 672, "errors": 5, "warnings": 8, "tracebacks": 5,
    "attribution": [
      "2 ERROR + 4 tracebacks belong to the OLD PID 753466 at 04:46:51 (services.database mca16_review_checkpoint: connection marked unrecoverable while the old process was being stopped; restart happened at 04:46:53). Not caused by either candidate: neither touches services/database.py or mca_experience_jobs.py",
      "1 ERROR from the NEW PID at 04:48:00 is the incidents subsystem recording that old-process failure as an INCIDENT event (stage=takeover, reason_code=incident_opened), not a crash",
      "2 ERROR at 04:51:57 from services.anticliche_worker (wikipedia sources_unavailable / fetch_error) — the documented pre-existing external-source class",
      "1 traceback from the NEW PID at 04:47:05 services.qnd_diagnostics._rows aiosqlite fetch — documented baseline class"
    ],
    "changed_module_mentions": 0,
    "changed_modules_grep": "mca_random_source|status_service|quantumFieldView|_field_block|record_self_diag_golden -> 0 lines"
  },
  "credentials": {
    "scanned_keys": 15, "scanned_values": 15,
    "scope": "post-deploy journal + served web/app.js + served web/index.html",
    "value_hits": 0, "pattern_hits": {"sk-": 0, "AIza": 0, "telegram_bot_token": 0}
  },
  "backup": {
    "path": "/var/www/admin_bot/backups/predeploy-258256-20261127T044259Z.db",
    "bytes": 6741397504,
    "sha256": "f093eabd2b0681dfa64fc203de97c8b78287726e973888ca5ad60a3465715632",
    "copy_seconds": 51.36, "sha_seconds": 5.78,
    "quick_check": "ok", "quick_check_seconds": 173.7,
    "user_version": 49, "tables": 131, "mode": "600 adminbot:adminbot",
    "sidecars": "a 0-byte -wal and a 32768-byte -shm appeared next to the copy; quick_check with them present was ok, the copy sha256 was unchanged, so both were removed (the .db is self-contained)",
    "keep": 2
  },
  "disk": {
    "audit_rc": 0, "audit_total_bytes": 26430354622,
    "dry_run_before": {"candidates": 1, "bytes": 6667157504, "would_delete": "predeploy-258254-20261126T211619Z.db (deploy_keep_newest_2)"},
    "apply": {"rc": 0, "deleted": 1, "bytes_freed": 6667190272, "errors": 0},
    "dry_run_after": {"candidates": 0},
    "deploy_pool_after": ["predeploy-258255-20261127T010554Z.db", "predeploy-258256-20261127T044259Z.db"],
    "avail_bytes_before_deploy": 46604718080,
    "avail_bytes_after_cleanup": 46536916992,
    "use_pct_after": 54,
    "free_human": "43.3 GiB",
    "own_temp_files": "removed: /tmp/rel256_gate.py, /tmp/rel256_gate.out/.err, /tmp/rel256_verify.py (verified: no /tmp/rel256* left). /tmp/pytest-of-root (42 MB, mtime 24.11) predates this deploy and was left untouched"
  },
  "rollback": {
    "target": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9",
    "target_version": "2.58.255",
    "mode": "code-only: git checkout --detach aa4e9098a + tools/release_manifest.py --effect rollback --restart",
    "base_commit_present": true,
    "diff_files": 36,
    "diff_plans_files": 2,
    "consequence": "no schema change was applied, so a code rollback leaves nothing behind: v49 stays valid for both tips, no table/row is added or rewritten (the field block is a read-only projection and disappears with the code; the golden CLI fix is script-local). Settings/prompts/embedding are untouched by both directions"
  },
  "not_verified": [
    "The live `/api/status/self-diagnosis` payload (200) raises no top-level/analytics/runtime `identity` block in this build, so identity was produced by the deployed producer `services.deploy_identity.collect_identity` in-process with the real process start time, not read out of the HTTP payload",
    "`ok_anomaly` / `attractor` / `void` / `power` states were not observed live: the real volume gives `ok`+`blind` for the top map, and the remaining 4 exposed maps are `insufficient_history`. No production data was seeded to force them",
    "Only 163 of 5000 sampled journal rows carry a mappable selection (4769 have no `selected_id`, 68 are unmappable), so the field statistics describe a small slice of real draws; this is the honest state at the current volume, not a defect of the release",
    "The backup was verified by sha256 + PRAGMA quick_check, not by an actual restore",
    "The rollback was verified by base-commit presence and diff review, not by performing a rollback",
    "No natural Telegram owner turn exercised the paragraph in production UI; rendering was checked against the deployed bytes with the real payload",
    "The restart window contains a DB-connection ERROR from the OLD process (see journal attribution): it is a shutdown-interruption artefact of the in-flight mca16 review tick, is recorded as an INCIDENT by the new process, and is not attributable to the released code"
  ],
  "artifacts": [
    "gate-2.58.256.json (full machine data: pre/post snapshots, backup, checkout, manifest, identity, schema, Q-07 payload + recomputation, CLI, bundle, journal, credentials, disk, rollback)",
    "ui-gate.json + q07-deployed-{1440,390}.png",
    "authorisation: ../q07-implementation-2026-11-27/review-r1.md, ../q-07-contract-2026-11-27.md, ../../self-diag-01/evidence/golden-cli-fix-2026-11-27/review-r1.md"
  ]
}
```

## 1. Что сделано

| Шаг | Результат |
|---|---|
| 1 | Обе ветки интегрированы в `release/2.58.256-bundle` от `aa4e9098a` merge-коммитами: 8 файлов, 0 конфликтов |
| 2 | Байтовая идентичность проверена по `git cat-file blob`: 7 из 8 файлов совпадают с reviewed tip; `tests/test_q07_field_stats.py` отличается только 3 version-литералами после bump |
| 3 | Bump 2.58.255 → 2.58.256: 29 файлов / 34 вхождения, доказано version-only (34/34 пар, 0 не-версионных) |
| 4 | `ROUTES_SHA256_F11`: реальные байты `web/api/routes.py` = `6b5391e5…` = канонический пин, re-pin не требовался |
| 5 | Predeploy: release tip 86 passed; база 75 passed; base-red set пуст на обоих; известный `test_routes_pin_untouched` падает одинаково на базе и tip |
| 6 | Backup `predeploy-258256-…db` 6 741 397 504 B, sha256 `f093eabd…`, `quick_check=ok`, `user_version=49`, keep=2 |
| 7 | Checkout detached на `c974d3b81`, APP_VERSION 2.58.256, dirty 0; manifest `devops-2.58.256`, restart за 2.53 с |
| 8 | `/healthz` поднялся за 5.1 с; local+public 200 `no-store`, версия 2.58.256; `/api/health` 200 |
| 9 | Identity `verified_deployed`, deployed_sha == git HEAD, dirty false, previous 2.58.255; NRestarts 0, один процесс |
| 10 | Схема v49 до/после: `ddl_sha16` и хеш имён таблиц совпадают, DDL 0 |
| 11 | Settings 549 / digest32 `aae303c4…`, prompts 29 / `368b85de91e539a2`, embedding 4 (active gemini 3072) — без изменений и равны записи 2.58.255 |
| 12 | Q-07 live: `random.field` честный `ok`/`blind` на реальном журнале; независимый пересчёт совпал по fingerprint/observations/cells/maps/rows и по вердикту |
| 13 | Golden CLI: 3 формы запуска rc=0 (37/37), второй событийной записи нет |
| 14 | UI 1440/390: абзац на месте, `ok_blind`, все числа из payload, 0 ошибок консоли, без overflow |
| 15 | Credential-scan: 15 ключей, 0 совпадений; journal: 0 строк про изменённые модули |
| 16 | `disk audit` + `cleanup --apply`: удалён 1 старый deploy-backup, освобождено 6 667 190 272 B, пул keep=2, свободно 46 536 916 992 B (54 %) |
| 17 | Свои временные файлы на сервере удалены; `/tmp/rel256*` пусто |

## 2. Q-07 живьём — что именно честно

Реальный журнал за 30 дней: 5213 строк, из них 5000 попадают в bounded-выборку. Только 163 строки дают отображаемый выбор (`selected_id` + `candidates_json`), 4769 строк без выбора и 68 немаппируемых — они посчитаны в `records.skipped_*`, а не выданы за наблюдения. Карт 76; ведущая карта `56327a4c3ad9e10d` (3 ячейки, 34 наблюдения) даёт `state=ok`, `anomaly_kind=blind`: максимум |z| 2.304 ниже порога 2.789 (квантиль 0.99 по 1000 симуляциям нулевой модели), ни одна ячейка не пробила порог. Аномальных состояний в реальном объёме нет, и выпуск их не имитирует.

Независимый пересчёт (тот же SQL, но отдельный путь группировки + чистые функции модуля) совпал с ответом HTTP построчно по fingerprint/observations/cells/maps/rows и по порогу — числа не выведены из непрочитанного источника.

## 3. Откат

`git checkout --detach aa4e9098a` + `tools/release_manifest.py --effect rollback --restart`. База в репозитории есть, диф 36 файлов (2 в `plans/`). Схема не менялась, поэтому после отката не остаётся ни таблиц, ни строк: v49 валидна для обеих версий, блок поля (read-only проекция) исчезает вместе с кодом, правка golden CLI — локальная для скрипта.

## 4. Честные пробелы

См. `not_verified`. Главное: identity проверена продюсером в процессе (в live-payload этого билда блока `identity` нет по проверенным путям); аномальные состояния поля живьём не наблюдались, потому что реальный объём их не даёт; откат и восстановление из бэкапа проверены доказательствами, а не фактическим выполнением.
