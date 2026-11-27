# Выкладка 2.58.257 — FCT-S2-TARGET + VMQ MEM-07 (резерв старшего периода)

- **Версия production:** `2.58.257`, `/healthz` local+public 200 `no-store`.
- **Deployed SHA:** `9516c912554bb1062f62a63b6689f418c1cb5425`, tree `1aa0ebd24a35e3b5c950027075e3949e073dbee4`, ветка `release/2.58.257-bundle`, checkout detached (как в 2.58.254/255/256), tracked-dirty 0. Дерево сервера совпадает с локальным tip-деревом.
- **База / откат:** `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` (2.58.256), code-only.
- **Схема:** v49 до и после, `ddl_sha16` и хеш имён таблиц совпадают — DDL 0, миграций нет.
- **Авторизация кандидатов:** два независимых `APPROVED_FOR_RELEASE` с 0 blocking; sha256 контракта и обоих ревью пересчитаны из blob-байтов `master` и совпали с выданными значениями.

```json
{
  "release": "2.58.257",
  "content": "Явный фактчек по ответу на намёк/альбом теперь проверяет именно ту публикацию (у каждого тезиса все реальные носители по возрастанию, подпись из буфера не приписывается адресату Reply), а память не теряет принятую строку старшего периода в доборе",
  "branch": "release/2.58.257-bundle",
  "deployed_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "tree": "1aa0ebd24a35e3b5c950027075e3949e073dbee4",
  "server_tree_matches_local_tip": true,
  "checkout_mode": "detached HEAD at the release tip (production has no local branch)",
  "previous_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
  "previous_version": "2.58.256",
  "rollback_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
  "rollback_version": "2.58.256",
  "authorisation": {
    "fct_s2_contract": {
      "path": "plans/features/fc-trust-01/evidence/fct-s1-contract-2026-11-27.md",
      "sha256": "29a29052015e0df0a5c79c6a6747e8ca8d222ebd30404acb02a55712cdc3167b"
    },
    "fct_s2_review_r2": {
      "path": "plans/features/fc-trust-01/evidence/fct-s2-target-implementation-2026-11-27/review-r2.md",
      "sha256": "cea97295f1cde8232e3bf80a6eb97f94b63709ea74f6541b49fcb4d8329973ce",
      "verdict": "APPROVED_FOR_RELEASE", "blocking": 0, "f1": "RESOLVED",
      "candidate": "70e03c97f0f76d73c9c0203f66583d61cb2bff46", "base": "c974d3b81",
      "reviewer_session": "ses_de448b01effeepiP1WqdrPXnGX"
    },
    "mem07_review_r1": {
      "path": "plans/features/vmq-onto-01/evidence/mem07-fix-2026-11-27/review-r1.md",
      "sha256": "ed359a35caee96fa7d70e0bb8eb8ad9d13078f37a84e71f4e2c9005a2f7e7de0",
      "verdict": "APPROVED_FOR_RELEASE", "blocking": 0,
      "candidate": "6dfc1d3661535a972880262621758ed5f0a74bf0", "base": "c974d3b81",
      "reviewer_session": "ses_de44f588effekCDaqjXbAE91lF"
    },
    "builder_evidence_hashes_verified": {
      "fct_s2_index": "83862899c6cb601416d66aeb6bcfcda2b6fd71d87851d3650e5d2bd3416464b6"
    }
  },
  "integration": {
    "merge_commits": ["697c7fa51 (FCT-S2 70e03c97f)", "71fc0d1b5 (MEM-07 6dfc1d366)"],
    "conflicts": 0,
    "files_from_candidates": 9,
    "candidate_file_sha256_vs_reviewed_tip": {
      "handlers/factcheck.py": {"tip": "6ee326968dd3101309a6c6fe671c9f06d27e982142786311686572e5507637d3", "release": "6ee326968dd3101309a6c6fe671c9f06d27e982142786311686572e5507637d3", "equal": true},
      "services/factcheck_orchestrator.py": {"tip": "3ce4d705735df25bee4bf987378136d58a6c77ee23fb5c487d785450304d41e0", "release": "3ce4d705735df25bee4bf987378136d58a6c77ee23fb5c487d785450304d41e0", "equal": true},
      "services/factcheck_service.py": {"tip": "5bcb4e7f340c78d4e7c1dc1ad412c8e4bdb4779f8266b2f356bbbe45f85aab20", "release": "5bcb4e7f340c78d4e7c1dc1ad412c8e4bdb4779f8266b2f356bbbe45f85aab20", "equal": true},
      "tests/test_fc_trust_target.py": {"tip": "fba1fc6b0eb06c9295f309cfc3068116f79a6b04d54470ea8fc4430d8c38249b", "release": "fba1fc6b0eb06c9295f309cfc3068116f79a6b04d54470ea8fc4430d8c38249b", "equal": true},
      "tests/fixtures/fc_trust_target/album_claims.json": {"tip": "2cb9f13d00a7d5da311ff686ec2b2f61ec2770b77568941f19436976c78277eb", "release": "2cb9f13d00a7d5da311ff686ec2b2f61ec2770b77568941f19436976c78277eb", "equal": true},
      "tests/test_factcheck_handlers.py": {"tip": "a0cef92fa3ab800b060f0b80c1ad44819d4da0a1ea0e17d59aa653680137210c", "release": "a0cef92fa3ab800b060f0b80c1ad44819d4da0a1ea0e17d59aa653680137210c", "equal": true},
      "services/direct_chat_service.py": {"tip": "baf0656e769cca9d26bdb5931584a53c21f11e37571d7c88de4f449e61b1c943", "release": "baf0656e769cca9d26bdb5931584a53c21f11e37571d7c88de4f449e61b1c943", "equal": true},
      "services/mca_retrieval_context.py": {"tip": "f8bb71ed63b5543f323c852ed206d3401d2a6acfd54cb2e94172bd95729dd335", "release": "f8bb71ed63b5543f323c852ed206d3401d2a6acfd54cb2e94172bd95729dd335", "equal": true},
      "tests/test_vmq_mem07_oldrow_reservation.py": {"tip": "c750f0eebed3949ee53be709d407ea6eac934e992875a293fbe89fc4dcea339c", "release": "c750f0eebed3949ee53be709d407ea6eac934e992875a293fbe89fc4dcea339c", "equal": true}
    },
    "note": "all 9 candidate files are byte-identical (git cat-file blob) at the reviewed tips and at the release tip; the version bump did not touch them (their 2.58.256 occurrences are test content/provenance, not pins)",
    "base_to_tip_diff": "38 files changed, 1929 insertions(+), 73 deletions(-) = 9 candidate files + 29 version-pin files"
  },
  "version_bump": {
    "commit": "9516c912554bb1062f62a63b6689f418c1cb5425",
    "files": 29,
    "insertions": 34,
    "deletions": 34,
    "proof": "git diff -U0 of the bump commit: 34 removed / 34 added lines; substituting 2.58.256 -> 2.58.257 reproduces every added line byte-for-byte (34/34 pairs), non-version-only pairs 0, files outside the 29-file pin set 0",
    "settings": "config/settings.py line 3618 APP_VERSION \"2.58.256\" -> \"2.58.257\" (line length 53788 unchanged); the single-line release-history comment was not extended",
    "untouched_on_purpose": [
      "tests/test_fc_trust_target.py:4 (base provenance comment)",
      "tests/fixtures/fc_trust_target/album_claims.json:4 (thesis text used as fixture content)",
      "tests/test_vmq_mem07_oldrow_reservation.py:3,24 (base provenance comment)"
    ]
  },
  "routes_pin": {
    "constant": "ROUTES_SHA256_F11",
    "canonical_pin": "tests/test_round1025_f8_registry.py:138",
    "pin_value": "6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30",
    "deployed_file_sha256": "6b5391e5d51af52cb4c49f9452ca2c2d30f8a2a3660ca7cb6d94be4623f6aa30",
    "deployed_file_bytes": 419882,
    "re_pinned": false,
    "reason": "neither candidate changes web/api/routes.py (diff empty vs base); the real bytes still equal the canonical pin, derived from the bytes, so no re-pin was made",
    "known_stale_duplicate": "tests/test_mca23_planned_vs_actual.py:42 pins 453e17f8… and fails test_routes_pin_untouched identically on base and on this tip (pre-existing)"
  },
  "predeploy_checks": {
    "focused_release_tip": {
      "files": ["tests/test_fc_trust_target.py", "tests/test_vmq_mem07_oldrow_reservation.py", "tests/test_round1025_f8_registry.py"],
      "result": "70 passed, 0 failed"
    },
    "focused_base_c974d3b81_with_new_tests": {"result": "28 failed, 42 passed",
      "explanation": "20 RED nodes in test_fc_trust_target.py + 8 in test_vmq_mem07_oldrow_reservation.py (matches review-r2 20/10 and mem07-r1 8/3); f8 registry green on both"},
    "adjacent_factcheck_set": {
      "files": 43, "result_tip": "1 failed, 886 passed", "result_base": "21 failed, 866 passed",
      "delta": "exactly the 20 new fc nodes; the single pre-existing failure is identical by node id on base and tip",
      "pre_existing_node": "tests/test_asap_fc_voice_l1_decision_profile.py::test_direct_service_l1_payload_gets_profile_from_turn_frame"
    },
    "adjacent_memory_set": {
      "files": 51, "result_tip": "13 failed, 1140 passed", "result_base": "21 failed, 1132 passed",
      "delta": "exactly the 8 new mem07 nodes",
      "pre_existing_nodes": "12 (memory_communities_migration x4, memory_identity x2, memory_quality_contract_07 x3, mem_time_l1_scope x3) + tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year — all identical by node id on base and tip"
    },
    "f8_registry": "tests/test_round1025_f8_registry.py green on base and on tip",
    "base_red_set_unchanged": true,
    "base_red_method": "same file sets run on a detached c974d3b81 tree with the three new test artefacts copied in; failing node ids compared one by one"
  },
  "health": {
    "local": {"status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.257\"}", "cache_control": "no-store"},
    "public": {"url": "https://admin-bot.duckdns.org/healthz", "status": 200, "body": "{\"status\":\"ok\",\"version\":\"2.58.257\"}", "cache_control": "no-store"},
    "api_health": {"status": 200, "body": "{\"status\":\"ok\"}"}
  },
  "identity": {
    "verdict": "verified_deployed",
    "source": "deployed services.deploy_identity.collect_identity(repo_root, process_started_at=real /proc/<MainPID> start)",
    "deployed_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
    "checkout_sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
    "deployed_sha_equals_git_head": true,
    "server_tree_equals_local_tip_tree": true,
    "dirty": false,
    "effect": "deploy",
    "deployed_at": "2026-11-27T07:30:30.822619Z",
    "process_started_at": "2026-11-27T07:30:32.581314Z",
    "deployed_at_before_process_start": true,
    "previous_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
    "previous_version": "2.58.256",
    "manifest_version": "2.58.257",
    "conflict": [],
    "deployer": "devops-2.58.257"
  },
  "service": {
    "ActiveState": "active", "SubState": "running", "NRestarts": "0",
    "MainPID": "861259", "ActiveEnterTimestamp": "Fri 2026-11-27 07:30:32 UTC",
    "process_count": 1,
    "restart_seconds": 1.82, "health_up_after_s": 7.6
  },
  "schema": {
    "before": {"user_version": 49, "tables": 130, "indexes": 122, "ddl_objects": 327,
               "ddl_sha16": "09ee1b6b75e36cde", "table_names_hash": "318ba366e5e03766"},
    "after":  {"user_version": 49, "tables": 130, "indexes": 122, "ddl_objects": 327,
               "ddl_sha16": "09ee1b6b75e36cde", "table_names_hash": "318ba366e5e03766"},
    "ddl_delta": 0,
    "formulas": {
      "ddl_sha16": "sha256(join(sorted('type|name|sql') over sqlite_master))[:16]",
      "table_names_hash": "sha256(join(sorted(non-system table names)))[:16]",
      "note": "self-consistent before/after snapshot; ddl_objects counts every sqlite_master row (tables+indexes+triggers), so it is not comparable to the 252 figure of the 2.58.256 doc which used a narrower set"
    }
  },
  "preserved_state": {
    "settings": {"rows": 549, "digest32": "aae303c40f91c56f58b9c485c25702fe",
                 "max_updated_at": "2026-11-25 12:19:45.967309+00",
                 "formula": "md5(join(sorted(key\\tcategory\\tjsonb_text), '\\n'))[:32]",
                 "equal_to_2_58_256_record": true},
    "prompts": {"rows": 29, "sha256_16_key_val": "368b85de91e539a2",
                "formula": "sha256(join(sorted(key\\tjsonb_text),'\\n'))[:16] over category='prompts'",
                "equal_to_2_58_256_record": true},
    "embedding": {"rows": 4, "by_status": {"active": 1, "superseded": 3},
                  "active": [{"generation_id": 2, "index_name": "graph_facts_vec", "generation": 1,
                              "model": "gemini-embedding-001", "dims": 3072, "namespace": "default"}],
                  "equal_to_2_58_256_record": true}
  },
  "bundle": {
    "index": {"served_status": 200, "served_bytes": 1543225,
              "served_sha256": "60cb03af7167663a1bc1c68cd863bad26061919995374d0bb71e37374df6a500",
              "disk_sha256": "a81940bfcf0750be9b3b10a54b62a030a5aa2793bd767651caf7920a5cc666ed",
              "difference": "server-side version substitution only",
              "pins_2_58_257": 18, "pins_2_58_256": 0},
    "app_js": {"served_status": 200, "served_bytes": 2722117,
               "served_sha256": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb",
               "disk_sha256": "781bac1c34af77c470d498275177c6c5e478b4e51b41adeabf4c78781ef95beb",
               "equals_disk": true, "pins_2_58_257": 0}
  },
  "fct_s2_live": {
    "method": "read-only in-process probe on the deployed checkout: real services.factcheck_service.resolve_claim_publication over a synthetic durable row set (3-element album, reply to 73, saved origin columns) + real emit_target_trace with services.mca_events.emit_mca_event captured in memory (no DB writes, no Telegram egress, no messages sent)",
    "album_scenario": {
      "target_source": "album", "target_elements": 3, "album_incomplete": false,
      "claim_count": 1, "claim_anchor_ids": [71], "anchors_ascending": true,
      "author_identity_kind": "public_user", "author_user_id": 555,
      "forward_origin_type": "user", "forward_sender_user_id": 555,
      "hint_resolution": "none",
      "traces_per_input": {"handler_v1": 1, "orchestrator_v2": 1},
      "event_names": ["factcheck_target"]
    },
    "route_parity": {
      "fields": 35,
      "field_key_sets_equal": true,
      "only_differing_field": {"route": ["handler_v1", "orchestrator_v2"]},
      "verdict": "legacy and v2 produce the same trace fields; the single difference is the declared route label"
    },
    "multi_carrier_thesis_contract_7": {"claim_count": 1, "claim_anchor_ids": [71, 72, 73],
      "anchors_ascending": true, "traces": 1,
      "note": "one thesis on three carriers (caption#2 + OCR#1/#3 case) collapses to one claim with every carrier listed ascending — the F1 fix observed on deployed code"},
    "two_segments_late_reply": {"claim_count": 2, "claim_anchor_ids": [71, 72, 73, 74],
      "anchors_ascending": true, "traces": 1},
    "hint_field_propagation": {"hint_resolution": "structural", "claim_origin": "context_window",
      "target_source": "contextual", "traces": 1,
      "note": "the publication was replaced exactly as handlers/factcheck.py:1251-1266 does for a resolved antecedent; the real emit path then carries the field into the trace"},
    "required_fields_present": ["claim_count", "claim_anchor_ids", "author_identity_kind",
      "forward_origin_type", "hint_resolution", "target_kind", "target_source", "route"],
    "honest_limit": "the antecedent decision itself (_probe_context / fsg._infer_source_claim) needs a real Telegram Message, the reply window and LLM material; no user-visible message was sent, so the resolution was not triggered live — only its field plumbing was (see not_verified)"
  },
  "mem07_live": {
    "method": "deployed services.mca_retrieval_context.reserve_period_append called directly on deterministic dict rows (no DB, no provider)",
    "symbol_present": true,
    "exported_in_all": "services/mca_retrieval_context.py:4448 (__all__)",
    "caller": "services/direct_chat_service.py:17733 (_rag_unified_rows)",
    "cases": {
      "two_top_plus_older_budget2": {"result": [2600, 2024], "expected": [2600, 2024], "meaning": "older accepted period reserves the last slot"},
      "two_top_only_budget2": {"result": [2600, 2601], "expected": [2600, 2601], "meaning": "single period -> previous slice byte-identical"},
      "mixed_inside_budget": {"result": [2600, 2024], "expected": [2600, 2024], "meaning": "already diverse selection untouched"},
      "budget_exceeds_rows": {"result": [2600, 2601, 2024], "expected": [2600, 2601, 2024]},
      "unknown_year_not_period": {"result": [2600, 2601], "expected": [2600, 2601], "meaning": "unknown year is not counted as a period"},
      "budget1_boundary": {"result": [2600], "expected": [2600], "meaning": "documented boundary: one slot cannot hold both periods"},
      "two_old_periods_one_slot": {"result": [2600, 2024], "expected": [2600, 2024], "meaning": "exactly one slot displaced, no sort by year"}
    },
    "all_cases_match": true,
    "archive_limit": "the archive-level coverage numbers (0.20 -> 0.40) were not re-measured here: the query leg needs the gemini-embedding-001 provider, which is absent on the measurement machine; the rule itself is verified deterministically on the deployed build"
  },
  "journal": {
    "window": "2026-11-27T07:30:28Z -> 07:33Z",
    "lines": 269, "errors": 1, "critical": 0, "tracebacks": 0, "warnings": 1,
    "changed_module_mentions": 0,
    "attribution": [
      "1 ERROR at 07:31:37 from the NEW PID: services.mca_events records an INCIDENT (stage=takeover, reason_code=incident_opened, pipeline_type=vision.media) for the vision-media job that was in flight when the previous process stopped; outcome=success, not a crash, not a code path of either candidate",
      "1 WARNING at 07:30:37 services.summary_memory: embedding generation not serviceable (status=superseded) -> FTS-only (A06); the documented pre-existing class, identical on 2.58.256",
      "0 lines mention factcheck_service/factcheck_orchestrator/handlers.factcheck/direct_chat_service/mca_retrieval_context/reserve_period_append/claim_anchor_ids"
    ]
  },
  "credentials": {
    "scanned_keys": 14, "scanned_values": 14,
    "scope": "post-deploy journal + served web/index.html + served web/app.js (env values of TOKEN|KEY|SECRET|PASSWORD|DSN)",
    "hits": {"journal": 0, "index": 0, "app_js": 0}, "total_hits": 0
  },
  "backup": {
    "path": "/var/www/admin_bot/backups/predeploy-258257-20261127T072559Z.db",
    "bytes": 6766456832,
    "sha256": "450604f133ee790eb989c06d186a5fcc24f2709000a50596a8200e479da9a89e",
    "method": "sqlite3 backup API from the live DB (read-only source), journal_mode=delete on the copy",
    "copy_seconds": 29.18, "sha_seconds": 11.72, "quick_check": "ok", "quick_check_seconds": 157.8,
    "user_version": 49, "tables": 130, "mode": "600 adminbot:adminbot",
    "sidecars": "none left next to the copy",
    "keep": 2
  },
  "disk": {
    "audit_total_bytes": 26529588414,
    "audit_before": {"deploy_backup_count": 3, "deploy_backup_bytes": 20212940800},
    "dry_run_before": {"candidates": 1, "bytes": 6705086464,
                       "would_delete": "predeploy-258255-20261127T010554Z.db (deploy_keep_newest_2)"},
    "apply": {"deleted": 1, "bytes_freed": 6705086464, "errors": 0},
    "dry_run_after": {"candidates": 0},
    "deploy_pool_after": ["predeploy-258256-20261127T044259Z.db (6741397504)",
                          "predeploy-258257-20261127T072559Z.db (6766456832)"],
    "avail_bytes_before_deploy": 46464718080,
    "avail_bytes_after_backup": 39696867328,
    "avail_bytes_after_cleanup": 46413115392,
    "avail_bytes_final": 46410297344,
    "use_pct_after": 54,
    "free_human": "43.2 GiB",
    "own_temp_files": "removed: /tmp/gate_core.py, /tmp/gate2.py, /tmp/live_probe.py, /tmp/live_probe2.py (verified no /tmp/live_probe* or /tmp/gate* left); no background process owned by this deploy (ppid=1 python list contains only the pre-existing fail2ban/unattended-upgrades/vanilla-dream-radio services)"
  },
  "rollback": {
    "target": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
    "target_version": "2.58.256",
    "mode": "code-only: git checkout --detach c974d3b81 + tools/release_manifest.py --effect rollback --restart",
    "base_commit_present_on_server": true,
    "schema_residue": "none — DDL 0, v49 valid for both tips, no table/row added or rewritten",
    "consequence": "the factcheck target trace returns to the pre-fix shape (single anchor per segment, buffer caption attributable to the Reply address) and the append budget returns to the unfixed order; no data is invalidated: claim traces are append-only events, no stored publication is rewritten, and the memory reservation only changes which already-accepted row is delivered"
  },
  "not_verified": [
    "Live Telegram input for the factcheck target trace: no user-visible message was sent, so the antecedent decision (_probe_context / fsg._infer_source_claim) did not run; the trace fields it sets were verified by propagation from the deployed assignment sites, not by a live resolution event",
    "The multi-carrier contract (§7) was reproduced by supplying the segment structure to the deployed object and emit path; real OCR/vision rows were not present in the harness (the vision render call failed open on the fake DB), so a real album with stored analysis was not observed",
    "Archive-level MEM-07 coverage (0.20 -> 0.40) was not re-measured: the query leg needs gemini-embedding-001, absent on the measurement host",
    "The backup was verified by sha256 + PRAGMA quick_check, not by an actual restore",
    "The rollback was verified by base-commit presence and diff review, not by performing a rollback",
    "Identity was produced by the deployed producer in-process with the real process start time, not read from an HTTP payload",
    "Pre-existing base-red sets remain unchanged and are not caused by this release: 1 factcheck voice-L1 node, 12 memory migration/quality/L1-scope nodes, 1 vmq quota node"
  ],
  "artifacts": [
    "authorisation: ../fct-s1-contract-2026-11-27.md, ../fct-s2-target-implementation-2026-11-27/review-r2.md, ../../vmq-onto-01/evidence/mem07-fix-2026-11-27/review-r1.md"
  ]
}
```

## 1. Что сделано

| Шаг | Результат |
|---|---|
| 1 | `release/2.58.257-bundle` от `c974d3b81`; обе ветки влиты merge-коммитами, 0 конфликтов, 9 файлов кандидатов |
| 2 | Байтовая идентичность: все 9 файлов равны reviewed tip (`git cat-file blob`), расхождений нет |
| 3 | Bump 2.58.256 → 2.58.257: 29 файлов / 34 вхождения, доказано version-only (34/34 пар, 0 не-версионных строк) |
| 4 | `ROUTES_SHA256_F11`: реальные байты `6b5391e5…` = канонический пин, re-pin не требовался и не делался |
| 5 | Predeploy: срез 70 passed; фактчек-набор 886 passed (1 предсуществующий red); память 1140 passed (13 предсуществующих); base-red набор совпал по node id |
| 6 | Backup 6 766 456 832 B, sha256 `450604f1…`, `quick_check=ok`, v49, keep=2 |
| 7 | Checkout detached на `9516c9125`, APP_VERSION 2.58.257, dirty 0, дерево сервера = дерево tip |
| 8 | Рестарт 1.82 с, `/healthz` поднялся за 7.6 с: local+public 200 `no-store`, версия 2.58.257 |
| 9 | Identity `verified_deployed`, deployed_sha == git HEAD, deployed_at < process_started_at, NRestarts 0, один процесс |
| 10 | Схема v49 до/после: `ddl_sha16` и хеш имён совпадают, DDL 0 |
| 11 | Settings 549 / `aae303c4…`, prompts 29 / `368b85de91e539a2`, embedding 4 (active gen2 3072) — равны записи 2.58.256 |
| 12 | FCT-S2 live: 35 полей, наборы ключей равны у legacy и v2, различается только `route`; §7 → `claim_count=1`, `[71,72,73]`; 1 трасса на вход |
| 13 | MEM-07 live: символ и вызывающий на месте, 7 детерминированных кейсов совпали с правилом |
| 14 | Journal: 0 строк про изменённые модули, 0 traceback; единственный ERROR — запись подсистемы инцидентов о vision-job старого процесса |
| 15 | Credential-scan: 14 значений, 0 совпадений в journal/index/app.js |
| 16 | `disk audit` + `cleanup --apply`: удалён 1 старый deploy-backup, освобождено 6 705 086 464 B, пул keep=2, свободно 46 410 297 344 B (54 %) |
| 17 | Свои временные файлы на сервере удалены, фоновых процессов не осталось |

## 2. FCT-S2 живьём — что именно проверено

Проба выполнена на выложенном коде, без единого сообщения в Telegram: реальный `resolve_claim_publication` получил синтетический durable-набор (альбом из трёх элементов, Reply на 73, сохранённые origin-колонки), а `emit_target_trace` — перехваченный в памяти сток событий, поэтому ни строки в БД, ни сетевого выхода не было.

Что видно в трассе: `target_source=album`, три элемента, `claim_count=1`, `claim_anchor_ids=[71]` (единственный носитель текста — caption на 71), `author_identity_kind=public_user` (uid 555 из origin), `forward_origin_type=user`, `hint_resolution` присутствует. Для §7 отдельно подана структура «один тезис на трёх носителях»: `claim_count=1`, `claim_anchor_ids=[71,72,73]` по возрастанию — это и есть исправление F1 на выложенном коде. Два разных тезиса с Reply на поздний элемент: `claim_count=2`, `[71,72,73,74]` по возрастанию. На каждый вход — ровно одно событие `factcheck_target`.

Паритет маршрутов: legacy и v2 дают одинаковый набор из 35 полей; единственное различие — объявленный `route`, что и требуется.

Чего проверить живьём нельзя без реального апдейта: само решение об антецеденте (`_probe_context` / `fsg._infer_source_claim`) требует Message, окна ответов и материала LLM. Проверено, что поле доезжает до трассы из той же публикации, которую выставляет handler; сама резолюция не запускалась.

## 3. MEM-07 живьём

Символ `reserve_period_append` есть в выложенном `services/mca_retrieval_context.py` (и в `__all__`), вызывается из `direct_chat_service.py:17733`. На детерминированных строках: бюджет 2 при двух строках верхнего периода и одной принятой старшей → `[2026, 2024]` (старшая занимает последний слот); один период → прежний срез байт-в-байт; неизвестный год периодом не считается; бюджет 1 — честная граница; два старших периода отнимают ровно один слот. Крышечные числа покрытия по архиву (0.20 → 0.40) здесь не перемерялись — для query-ноги нужен провайдер `gemini-embedding-001`.

## 4. Откат

`git checkout --detach c974d3b81` + `tools/release_manifest.py --effect rollback --restart`. База на сервере есть, схема не менялась: v49 валидна для обеих версий, ни таблицы, ни строки релиз не добавил. После отката фактчек вернётся к прежней форме анкоров, а добор — к прежнему порядку; сохранённые данные не перезаписываются (трассы — append-only события).

## 5. Честные пробелы

См. `not_verified`. Главное: живой Telegram-апдейт для антецедента не прогонялся (сообщения не отправлялись), реальный альбом с сохранённым анализом изображений не наблюдался, крышечные числа MEM-07 по архиву не перемерялись, восстановление из бэкапа и сам откат проверены доказательствами, а не выполнением.
