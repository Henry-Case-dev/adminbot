# MOD-ACL-UX-01 M4C C3 - delta-review R1 релиза 2.58.234 (DDL 1)

- Дата: **2026-11-22 19:09 +12:00 / 07:09 UTC**. Роль: **Reviewer** (subagent); режим read-only по
  продукту, тестам, планам и очереди. Единственная запись - этот артефакт; SSH, production, БД,
  LLM/провайдеры, деплой и положительные ACL-записи не вызывались.
- Проверка: release worktree `.../mod-acl-ux-01-1e46be007668-69c6e7a5` @
  **`a7616de4adffa60be1d94be411e075599ad0a945`** (tracked clean, untracked clean) и base worktree
  `.../mod-acl-hardening-2-58-233-6be596e06fd2-8e3c6257` @ **`f232a3a30a79c074fc3d7fa75d8aa947720d76a4`**.
  Новых worktree не создавалось; временные пробы - в `%TEMP%\opencode\rev234` (удалены).
- **Вердикт R2 (актуальный, addendum §10): APPROVED_FOR_DEPLOY.** B01 (rollback) закрыт:
  prepared target `be23f5eff` + PostgreSQL-доказательство; forward DDL 1 безопасен. R1-вердикт
  `NEEDS_FIXES` сохранен исторически в §0-R1 (B01 был реальным дефектом release-пакета).

## 0-R2. Вердикт R2 (актуальный): APPROVED_FOR_DEPLOY

```json
{
  "artifact_schema": "release-delta-review-addendum/v1",
  "review": "R2 addendum",
  "supersedes": "R1 NEEDS_FIXES (M4C-C3-DR234-B01)",
  "verdict": "APPROVED_FOR_DEPLOY",
  "deploy_scope": "conditional_on_mandatory_preflight_and_postdeploy_ddl_verification",
  "reviewed_tip": "56e2450d2c02e3d8ac595b9a412a121127f57b57",
  "content_tip": "3b18ca1dd0a3e6c9c528bcbb1a2a975276dcf49f",
  "reviewed_base": "f232a3a30a79c074fc3d7fa75d8aa947720d76a4",
  "rollback_target": "be23f5eff7287b02e2e91d9b5a5af2b474198beb",
  "branch": "release/mod-acl-m4c3-2.58.234",
  "rollback_branch": "rollback/mod-acl-m4c3-ddl-compatible",
  "version": "2.58.234",
  "db_schema": 48,
  "ddl": 1,
  "forward_ddl_safe": true,
  "verified": false,
  "blockers": [],
  "b01": {
    "status": "RESOLVED",
    "raw_rollback_rule": "only when access_rows=0",
    "prepared_target_rule": "access_rows>0 -> be23f5eff, not raw",
    "target_scope": "f232a3a3 + services/pg_db.py 1/1 (CHECK += access); APP_VERSION 2.58.233; no C3 feature/UI",
    "target_pg_db_blob": "0174c28b6abe8fd04385e97592f870c0629dd909 (identical to forward 3b18ca1dd)",
    "target_ddl_statements": 62
  },
  "release_delta": {
    "commits_since_content": 3,
    "non_plans_files": "tests/test_acl_audit.py docstring only (comment-only, assertions unchanged)",
    "product_diff": "empty for services/ web/ config/; pins and UI bytes unchanged",
    "merges": 0
  },
  "independent_reproduction": {
    "engine": "PGlite 0.5.17 / PostgreSQL 18.7 wasm, local scratch",
    "ddl_source": "actual DDL_STATEMENTS extracted from git blobs f232a3a3 and be23f5eff by AST",
    "raw_old_with_access": "applied 24; ADD at index 24 failed with SQLSTATE 23514; constraint count 0; row intact",
    "prepared_target": "first start 62/62; insert access; second start 62/62; CHECK 11 values; access row preserved",
    "raw_old_zero_access": "62/62; CHECK 10 values",
    "accepted_values": "all 10 old values + access",
    "forward_add_equals_target_add": true
  },
  "checks": {
    "c3": "71 passed",
    "focused": "576 passed",
    "manifest_dry_run_actual_head": "version 2.58.234, dirty_tracked=false, branch ok, previous=null locally (no .deploy)",
    "rollback_target_diff": "only services/pg_db.py 1/1; target pg_db blob == forward",
    "runbook": "pre-rollback gate, PG targeted backup before DDL/rollback, 0/raw vs >0/target, expected constraint/DISTINCT, post-rollback constraint/roles/admins/GET, repeated startup, restore path, N07 corrected",
    "no_false_raw_rollback_claim": true
  },
  "nonblocking": [
    "M4C-C3-DR234-N01 matrix reset 37x118@320 (pre-existing; backlog)",
    "M4C-C3-DR234-N02 preflight constraint/DISTINCT (addressed in runbook section 2.3; keep as accuracy note)",
    "M4C-C3-DR234-N03 assembly BOM wording (corrected)",
    "M4C-C3-DR234-N04 cosmetic plural/space (backlog)",
    "carried C3-R1-N02..N08 backlog"
  ],
  "residual_operational_notes": [
    "rollback target intentionally not F8-pinned (documented; not a release candidate; acceptance is DDL proof + startup)",
    "confirm pg_dump/pg_restore availability and version before deploy; if absent, stop (fail-safe)",
    "PGlite is not the production PostgreSQL version/environment; production DDL/constraint is verified postdeploy"
  ],
  "limitations": [
    "No production/SSH/LLM/deploy in this review; VERIFIED is not claimed",
    "PGlite reproduction is a local scratch PostgreSQL 18.7, not production",
    "Browser Use not applicable in R2: no UI/product change since R1; R1 visual evidence remains valid for identical bytes"
  ]
}
```

## 0-R1. Вердикт R1 (исторический): NEEDS_FIXES

```json
{
  "schema": "release-delta-review/v1",
  "task": "mod-acl-ux-01 / M4C C3 write, 409, audit, recheck",
  "release": "2.58.234",
  "review": "R1",
  "role": "Reviewer",
  "verdict": "NEEDS_FIXES",
  "deploy_scope": "blocked_pending_rollback_contract_fix",
  "reviewed_tip": "a7616de4adffa60be1d94be411e075599ad0a945",
  "content_tip": "3b18ca1dd0a3e6c9c528bcbb1a2a975276dcf49f",
  "reviewed_base": "f232a3a30a79c074fc3d7fa75d8aa947720d76a4",
  "candidate_tip": "0f808810d92fcb9116e2549c8106b5f360b9229c",
  "branch": "release/mod-acl-m4c3-2.58.234",
  "version": "2.58.234",
  "db_schema": 48,
  "ddl": 1,
  "ddl_forward_safe": true,
  "ddl_text": "normalized summary: ALTER TABLE chat_lore_history DROP CONSTRAINT IF EXISTS chat_lore_history_field_check; then ADD CONSTRAINT chat_lore_history_field_check CHECK (field IN the 11 values manual, auto, auto_enabled, auto_period_hours, auto_window_hours, remap, chat_admin, chat_params, chat_keys, gates, access)",
  "contract_ref": "plans/features/mod-acl-ux-01/evidence/m4c/c3-contract-2026-11-22.md@09e62ff7a sha256 3c8dcb7da6b689aee34ffddba9e36d3949482493b91b2389a045d57be202858c",
  "review_ref": "plans/features/mod-acl-ux-01/evidence/m4c/c3/review-r1.md@e96314dc7 sha256 deac5a9f1e0d6a9d753c71139e043d736298786de93afe272a1d8d7d92f90756 (APPROVED_FOR_RELEASE_PREPARATION)",
  "assembly_ref": "plans/features/mod-acl-ux-01/evidence/m4c/c3/release-2.58.234/assembly.md@a7616de4a",
  "runbook_ref": "plans/features/mod-acl-ux-01/evidence/m4c/c3/release-2.58.234/postdeploy-runbook-2.58.234.md@a7616de4a",
  "verified": false,
  "lineage": {
    "commits_base_to_tip": 6,
    "merges": 0,
    "base_is_ancestor_of_tip": true,
    "cherry_picks": [
      "d4b9b190e -> b371d583a patch-id b15588e8bd4337960c089a5906be5a01e236aec6",
      "a56713509 -> 91bc28d4b patch-id 507ea33d0d9c509c1bd9ccea7ee60f1dc46999a7",
      "7b242bde1 -> ddc66d995 patch-id abbaba31bd4bcb4df1f25998d298c6595331bc32",
      "0f808810d -> 5bf340dd0 patch-id 7c81aeeb724275c74400693f1fdf1a9b48b8671a"
    ],
    "patch_ids_match": "4/4",
    "tree_equality": "5bf340dd0 tree == 0f808810d tree == 814dacdbdf1f5b3eb19f7320f4c9ef990be49e85",
    "product_diff_candidate_to_content": "empty for services/ web/ config/",
    "extra_pin_commit": "3b18ca1dd: 6 files, 8 insertions / 8 deletions; only 2.58.233->2.58.234 literals in 4 JS tests + 2 e2e tools",
    "docs_commit": "a7616de4a: 23 files, +2912, only plans/ (assembly/tests/manifest/runbook/test-output)",
    "no_force": true
  },
  "bump": {
    "files": 32,
    "insertions": 35,
    "deletions": 35,
    "breakdown": "31 version-only files (34/34) + test_round1025_f8_registry.py version line (1/1); settings.py 1/1 with full changelog line",
    "profile_mismatches_bom_crlf": 0,
    "settings_profile": "UTF-8 BOM, 3645 CRLF",
    "live_2_58_233_pins": "none; 2 hits outside plans are historical text (settings changelog line, access.py comment)"
  },
  "ddl_facts": {
    "statements_total": 62,
    "statements_with_access": 1,
    "create_table_statements": 29,
    "create_index_statements": 19,
    "create_index_occurrences": 20,
    "add_column_statements": 10,
    "identical_counts_to_base": true,
    "new_tables_columns_indexes": 0,
    "old_values": 10,
    "new_values": 11,
    "superset": true,
    "old_check_rejects_access": true,
    "new_check_accepts_all_old_values": true,
    "ddl_order_indices": "create=8 < drop=23 < add=24",
    "statement_application": "PgDatabase.init() executes DDL_STATEMENTS sequentially on one connection without an explicit transaction; startup aborts on the first error",
    "startup_order": "ConfigCache.init() -> PgDatabase.init() runs before uvicorn Server and polling; single-process precondition",
    "sqlite": "48 confirmed independently: user_version=48, schema_migrations 48/48, 101 tables, chat_lore_history absent, quick_check ok",
    "rollback_compatible": false,
    "rollback_reason": "base f232a3a3 re-adds its own 10-value CHECK on every start; existing access rows violate it, ADD fails"
  },
  "code_invariants": {
    "audit": "services/acl_audit.py allowlist builder/parser, canonical JSON, insert on mutation connection, exception propagated (fail-closed)",
    "roles": "role_revision = sha256 of canonical role object; create_only/expected_revision -> 409 role_exists/role_absent/revision_mismatch; GET /api/roles exposes revision",
    "matrix": "updated_at per item from strict snapshot; CAS via expected_updated_at; expect_absent; no-op does not move token or write audit; GET keeps raw_value legacy partial semantics",
    "chat_override": "set_perm_override: FOR UPDATE + merge only perm_overrides[key] + UPDATE (CAS) + NOTIFY + audit in one transaction; DELETE reset; 404 chat_profile_absent/override_absent",
    "recheck": "before recovery/retry in _write_chat_overrides_with_retry; keys = settings_overrides | inherit_keys; effective_matrix from raw_value; deny -> 403 no second write; storage error -> 503",
    "lore_oversight": "field=access excluded in SQL in both product readers; no other product reader of chat_lore_history (grep: store.history 2 SQL + audit endpoint)",
    "second_acl_store": "none; audit uses existing chat_lore_history; override uses existing perm_overrides; revision is pure hash",
    "c2_frozen": "services/access_preview.py, web/api/deps.py, services/permissions.py, web/api/memory_agi.py, services/database.py, tools/ui_mod_acl_m4c1_roles_e2e.py, tools/ui_mod_acl_m4c2_preview_e2e.py blob-identical to base",
    "pins": {
      "PG_DB_SHA256_B07": "469775c2a363f5550e80a10b6717cec62c7cc7fce541bbc0a9e34f0437dc9dcd (computed from services/pg_db.py)",
      "ROUTES_SHA256_F11": "9ac3a8a60fe85eb4ca9af20f2e2be0c3b84b12a23b6c03fa6690ae41a3d4f4bf (computed from web/api/routes.py)"
    },
    "route_set": "api_router 76 (base 76); access_router 21 (base 19; +chat override DELETE, +audit GET)",
    "ui_bytes": "web/app.js, web/index.html, web/static/app.css byte-identical to reviewed candidate"
  },
  "independent_runs": {
    "c3_batch": "71 passed in 10.39s (test_acl_audit + test_webapp_access_write_safety + test_acl_legacy_inventory)",
    "focused": "576 passed in 38.38s (11 files)",
    "c1_c2_hardening_f11": "237 passed in 22.05s (17+124+63+33)",
    "pin_guard_24_tip": "4 failed, 856 passed in 74.24s; same 4 node ids",
    "pin_guard_4_base": "4 failed in 9.04s; identical node ids on f232a3a3 -> pre-existing, not C3",
    "node_11": "11/11 rc=0 (C3 WRITE, C1 roles/editor, C2 preview/admins, M3 235 checks, methods-dup 1791 keys/0 dup, HOTFIX7/8/9/10)",
    "node_check": "node --check web/app.js rc=0",
    "py_compile": "13 changed Python/tools rc=0",
    "e2e_c3": "PASS, failures=[]; 1440/1280/768/390/320; puts=3, role_posts=1, audit_gets=9, local_deletes=1; save button h>=44",
    "sqlite_smoke": "user_version=48, migrations 48/48, 101 tables, chat_lore_history absent, quick_check ok (temp DB created and removed)",
    "manifest_dry_run_actual_head": "version=2.58.234, deployed_sha=a7616de4a, dirty_tracked=false, release_branch ok, schema=1 (manifest format), previous=null locally (no .deploy/release.json)",
    "visual": "fresh C3 Playwright screenshots (1440/390, dirty/conflict/reset/audit) inspected; candidate Browser Use shots (desktop 1440, local 390) inspected; UI bytes identical"
  },
  "own_counterexamples": [
    "CHECK superset: parsed base/tip constraint lists; base 10 values are a subset of tip 11; each of the 10 old values accepted by the new CHECK; old CHECK rejects access; new accepts it",
    "DDL order/count: create(8) < drop(23) < add(24); 62 statements; 29 CREATE TABLE, 19 CREATE INDEX statements (20 occurrences), 10 ADD COLUMN; identical counts to base",
    "rollback degradation probe: ConfigCache.init() with a pg.init() that raises -> pg_available=False, roles={}, admins={}, upsert_role -> ConfigCacheUnavailableError (503); access_for(strict=True) raises AccessStorageUnavailable, strict=False resolves owner as role_global=user (not global_admin)",
    "base DDL re-run source: f232a3a30:services/pg_db.py unconditionally DROP + ADD CONSTRAINT with 10 values on every startup",
    "audit reader inventory: only services/chat_lore_store.py (2 SQL) and web/api/access.py audit GET read chat_lore_history; both product callers pass exclude_fields=('access',)",
    "access_preview snapshot: reads global_row.value only -> added raw_value is inert for C2 preview",
    "matrix reset control: 37x118 px at 320, 44x68 at 390, 74x31 at 1440; scrollWidth == innerWidth at all three (pre-existing base cell, C3 changed draft semantics only)",
    "git grep --text 2.58.233 outside plans: 2 hits, both historical text only",
    "manifest dry-run on actual HEAD is reproducible locally; previous=null without .deploy, as documented"
  ],  "blockers": [
    {
      "finding_id": "M4C-C3-DR234-B01",
      "severity": "high",
      "classification": "IN_SCOPE",
      "status": "open",
      "same_as": null,
      "title": "Rollback f232a3a3 after any access audit row is not compatible: old startup DDL re-adds the 10-value CHECK, fails on access rows, leaves constraint dropped and PG ACL cache empty",
      "sources": [
        "c3-contract-2026-11-22.md section 4.3 and 11.5 (rollback: extended CHECK remains, old code unaffected)",
        "assembly.md section 5 (rollback f232a3a3 compatible; CHECK not downgraded; no manual DDL)",
        "postdeploy-runbook-2.58.234.md section 5 (same claim)",
        "C3-R1-N07 wording inherits the same assumption"
      ],
      "expected": "Rollback f232a3a3 + restart keeps the extended CHECK, old code starts on PG, roles/admins load, ACL endpoints work; no data deletion, no manual DDL.",
      "actual": "Base f232a3a30:services/pg_db.py unconditionally runs DROP CONSTRAINT IF EXISTS + ADD CONSTRAINT chat_lore_history_field_check CHECK (field IN (10 values)) on every startup. PostgreSQL validates existing rows on ADD; any row written by 2.58.234 with field=access violates the 10-value check, so ADD fails (SQLSTATE 23514), while the preceding DROP is already committed. ConfigCache.init() catches the exception, retries 3x2s, keeps _pg_available=False and roles/admins empty. Probe: upsert_role -> ConfigCacheUnavailableError (503); access_for(strict=True) raises AccessStorageUnavailable; strict=False resolves the owner as role_global=user. The CHECK is left absent and no PG backup exists in the runbook (backup is SQLite only), so there is no restore path.",
      "where": [
        "f232a3a30:services/pg_db.py (ADD CONSTRAINT 10 values; DROP+ADD unconditional)",
        "3b18ca1dd:services/pg_db.py:205-210 (11 values)",
        "services/config_cache.py:258-286 (init swallows DDL errors, retries, in-memory fallback)",
        "services/roles.py:259-261 (strict read raises when roles empty and pg_available false)",
        "postdeploy-runbook-2.58.234.md section 5; assembly.md section 5; c3-contract section 4.3/11.5"
      ],
      "reproduction": "Static: read base DDL + config_cache.init + probe (performed). Real PG (to be confirmed on a scratch DB): create chat_lore_history with the 11-value CHECK, insert field=access, run base DDL statements -> ERROR check constraint is violated by some row; constraint absent afterwards. Also: after a 2.58.234 ACL mutation, roll back the code and restart -> journal shows PG init failure, roles/admins empty, ACL 503.",
      "impact": "A rollback in the exact scenario where it is most likely (the ACL feature was used and wrote audit rows) degrades the admin bot: ACL endpoints 503, owner is not resolved as global_admin, and the chat_lore_history field CHECK disappears. Data rows remain, but the advertised rollback contract is unworkable and the release has no valid rollback after the first ACL write.",
      "required_fix": [
        "Correct the rollback contract/assembly/runbook (and C3-R1-N07 wording) to the real behavior; remove the claim that the old code tolerates the extended CHECK.",
        "Define a safe path: (A) rollback allowed only while SELECT count(*) FROM chat_lore_history WHERE field=access is 0 (pre-rollback gate), otherwise roll forward with a hotfix based on 2.58.234 with the C3 write entry disabled; or (B) explicitly authorized metadata-only cleanup (export compact ids/count, then DELETE only field=access rows) before rollback, then verify pg_get_constraintdef has the 10-value CHECK, journal [pg_db] DDL ok / [config_cache] initialized with non-zero roles/admins, GET /api/roles 200; or (C) a rollback target with a compatibility patch (NOT VALID) released as a new version.",
        "Add a deterministic test/verification that models the old-DDL re-run against an existing access row; test_migration_idempotent_and_rollback_compatible currently asserts only source strings and does not exercise data.",
        "Re-review the corrected docs (and any code, if the chosen path changes code) with product bytes otherwise unchanged."
      ]
    }
  ],
  "nonblocking": [
    {
      "finding_id": "M4C-C3-DR234-N01",
      "severity": "low",
      "classification": "BACKLOG_ONLY",
      "status": "open_nonblocking",
      "title": "Matrix per-row reset control wraps and is under 44 px at 320/390",
      "expected": "Touch target >=44 px, readable label at 320/390 (C3 UI contract line: touch >=44).",
      "actual": "Measured 37x118 px at 320 and 44x68 at 390 (vertical text), 74x31 at 1440; no horizontal scroll. The same button existed at base in the same table cell; C3 only changed draft/disabled semantics.",
      "disposition": "Pre-existing layout class, not caused by the release; dedup with C3-R1-N04. Backlog/polish; no blocker."
    },
    {
      "finding_id": "M4C-C3-DR234-N02",
      "severity": "low",
      "classification": "BACKLOG_ONLY",
      "status": "open_nonblocking",
      "title": "Forward preflight records pg_get_constraintdef but does not state the expected list or a DISTINCT field subset check",
      "expected": "Preflight compares the live constraint with the expected 10-value definition and checks SELECT DISTINCT field FROM chat_lore_history is a subset of the old values before restart.",
      "actual": "Runbook section 2.3 records a pre-snapshot only; if production constraint diverges, the forward ADD would fail at startup (fail-closed, service down until fixed). Repo DDL is authoritative and was deployed by 2.58.233, so probability is low.",
      "disposition": "Runbook hardening for the next deploy; no blocker."
    },
    {
      "finding_id": "M4C-C3-DR234-N03",
      "severity": "trivial",
      "classification": "BACKLOG_ONLY",
      "status": "open_nonblocking",
      "title": "assembly.md BOM/CRLF wording inaccurate",
      "expected": "Evidence prose matches the machine artifact: 0 profile mismatches.",
      "actual": "assembly.md says the other 31 bump files are LF without BOM; 21 of them already carry UTF-8 BOM at base (profile unchanged, so bump-bytes.txt profile_mismatches=0 is correct). settings.py BOM + 3645 CRLF confirmed.",
      "disposition": "Docs-only; no effect on deploy."
    },
    {
      "finding_id": "M4C-C3-DR234-N04",
      "severity": "trivial",
      "classification": "BACKLOG_ONLY",
      "status": "open_nonblocking",
      "title": "Cosmetic copy: wrong plural on the new local block; missing space after colon in the audit summary",
      "expected": "Readable Russian plural and normal spacing.",
      "actual": "Rendered count plus the noun in the wrong form for 0/1 (reuses the pre-existing preview pattern); audit line renders with no space after the colon (C3-R1-N03 class).",
      "disposition": "Polish backlog; no blocker."
    },
    {
      "finding_id": "carried C3-R1-N02..N08",
      "severity": "low",
      "classification": "BACKLOG_ONLY",
      "status": "open_nonblocking",
      "title": "Prior approved-review backlog remains open",
      "expected": "Backlog stays visible and is handled outside this release.",
      "actual": "No regressions found; N07 wording is superseded by B01.",
      "disposition": "No change in status; none blocks this release by itself."
    }
  ],
  "mandatory_predeploy_conditions_after_fix": [
    "B01 corrected and re-reviewed (contract, assembly, runbook, N07 wording; plus chosen rollback path A/B/C).",
    "Single-process preflight first: exactly one bot.py, MainPID matches, no --workers; more than one -> stop/escalate.",
    "Read-only ACL snapshot matches 2.58.233: bot_roles 4 (admin/local_admin/moderator/user), bot_admins 3 (admin 1, moderator 2), chat_admins 1, custom roles 0; digests captured.",
    "Pre-deploy backup before restart (keep=2), quick_check ok, user_version=48; disk audit and free-space check.",
    "Clean tracked checkout; HEAD = authorized SHA; product diff from 3b18ca1dd empty; manifest written from actual HEAD before restart (version 2.58.234, previous f232a3a3 / 2.58.233, dirty_tracked=false).",
    "Restart; DDL applies before serving; postdeploy: health local/public 200, version 2.58.234, identity verified_deployed, schema 48, constraint contains access, NRestarts 0, single process, journal no DDL error, ACL 4/3/1/0 and digests unchanged, served bytes match, POST /api/admins 401, audit GET 401/403/200, read-only UI checks, disk audit/cleanup, no temp artifacts.",
    "No positive ACL writes, no live-chat/LLM calls, no manual DDL; if startup DDL fails -> stop and escalate.",
    "Rollback only per the corrected plan; VERIFIED only after actual deployed SHA and postdeploy evidence."
  ],
  "limitations": [
    "No production/SSH/deploy/DB/LLM access in this review; the effective production state is not verified here.",
    "PostgreSQL is not available locally: the forward DDL is proven by source, superset simulation and tests; B01 is proven by source semantics plus a deterministic degradation probe, and must be confirmed on a scratch PG (3-statement reproduction).",
    "Browser Use live was not re-run in this delta; the candidate Browser Use artifacts (real Chrome, same UI bytes) were reused and inspected, and fresh C3 Playwright e2e/screenshots were produced on the exact candidate bytes. Not a live TMA.",
    "Playwright/stand is a local synthetic API stand; production bytes/backends are not exercised.",
    "RFL remain RFL and are not owner QA: natural two-window 409/revoke mid-request, real local_admin TMA embeddings-403 session.",
    "VERIFIED is not claimed; deployed SHA and postdeploy evidence do not exist yet."
  ]
}
```
## 1. Lineage и состав

- 6 коммитов `f232a3a3..a7616de4a`, 0 merge, база - предок tip. Cherry-pick 4/4 с
  идентичными patch-id; дерево `5bf340dd0` == `0f808810d` (`814dacdb...`); product-diff
  `services/ web/ config/` от reviewed candidate пуст. Дополнительный `3b18ca1dd` меняет 6
  тест/tool-файлов (8/8) и только литералы `2.58.233 -> 2.58.234`; docs-коммит `a7616de4a` -
  23 файла `plans/` (+2912), продуктовых файлов нет.
- Bump: 32 файла / 35 / 35; профили BOM/CRLF не менялись (0 mismatches), `settings.py` сохраняет
  UTF-8 BOM + 3645 CRLF. Живых пинов `2.58.233` нет: два вхождения вне `plans/` - исторический
  текст changelog и комментарий `access.py`.
- Пины совпадают с байтами: `services/pg_db.py` = `469775c2...`, `web/api/routes.py` = `9ac3a8a6...`;
  `@api_router` 76 (как в базе), `@access_router` 19 -> 21 (+DELETE reset, +GET audit).
- C2-инварианты: `access_preview.py`, `deps.py`, `permissions.py`, `memory_agi.py`, `database.py`
  и C1/C2 e2e-tools байт-идентичны базе; `access_preview` читает только `snapshot[...]['value']`,
  поэтому аддитивный `raw_value` для C2 инертен.

## 2. DDL 1 - forward-часть (безопасна)

- `DROP CONSTRAINT IF EXISTS` + `ADD` с 11 значениями; DDL 62 statement, 29 CREATE TABLE,
  19 CREATE INDEX statement (20 вхождений), 10 ADD COLUMN - ровно как в базе; новых объектов нет.
  Порядок: create(8) < drop(23) < add(24). `PgDatabase.init()` применяет DDL до uvicorn/polling.
- Superset доказан симуляцией: все 10 старых значений проходят новый CHECK, `access` старый CHECK
  отвергает, новый принимает. SQLite независимо: 48, 48/48 миграций, 101 таблица,
  `chat_lore_history` отсутствует, `quick_check=ok`.
- Замечание: DDL идет statement-by-statement без явной транзакции (DROP коммитится до ADD). Это
  безопасно при single-process startup до обслуживания запросов; ошибка ADD прерывает startup
  (fail-closed), повторный запуск идемпотентен. Отдельного blocker из этого нет.

## 3. Блокер B01 - rollback

Проверено по исходникам, а не по формулировкам assembly:

1. `f232a3a30:services/pg_db.py` на **каждом** старте выполняет
   `DROP CONSTRAINT IF EXISTS chat_lore_history_field_check` и затем
   `ADD CONSTRAINT ... CHECK (field IN (10 старых значений))`. Старый код не "терпит" расширенный
   CHECK - он его удаляет и ставит свой узкий.
2. PostgreSQL валидирует существующие строки при `ADD CONSTRAINT ... CHECK` (без `NOT VALID`).
   Любая строка `field='access'`, записанная 2.58.234, дает ошибку 23514; DROP уже закоммичен,
   поэтому constraint остается отсутствующим.
3. `ConfigCache.init()` перехватывает исключение (`3 x 2 s`), ставит `_pg_available=False` и не
   выполняет `_load_all()`. Детерминированная проба: `roles()=={}`, `admins()=={}`,
   `upsert_role -> ConfigCacheUnavailableError (503)`, `access_for(strict=True)` raise,
   `strict=False` дает владельцу `role_global=user` (не global_admin).
4. PG-бэкапа в runbook нет (backup - SQLite), поэтому восстановить/обойти строки `access` при
   откате нечем.

Итог: откат к `f232a3a3` безопасен только пока нет ни одной audit-строки; после первого ACL-действия
он деградирует ACL-кэш и теряет CHECK, а контракт/assembly/runbook утверждают обратное. Это
материальный дефект release-пакета (не forward-кода), поэтому вердикт NEEDS_FIXES.

## 4. Code review (без блокеров)

- Audit: allowlist builder (`entity/op/role_name/telegram_id/key/before/after`), canonical JSON,
  `parse_event` отбрасывает неизвестные поля и помечает malformed; insert - на коннекте транзакции
  мутации, ошибка прокидывается (fail-closed), `old_value=''`, `chat_id=0` для глобальных.
- Роли: `role_revision` - чистый sha256 канонического объекта; `create_only`/`expected_revision`
  и 409 `role_exists|role_absent|revision_mismatch`; no-op не пишет audit и не двигает ревизию;
  GET `/api/roles` отдает revision. Rename/delete - та же ревизия, 422 на оба токена.
- Матрица: per-item `updated_at` из строгого снимка; CAS/`expect_absent`; no-op не двигает токен;
  GET считает `effective_matrix` по `raw_value` (легаси partial не теряет унаследованный edit).
- Чатовый override: `set_perm_override` - `FOR UPDATE` + merge только `perm_overrides[key]` +
  UPDATE (CAS) + NOTIFY + audit в одной транзакции; сброс - `value=None` + DELETE endpoint;
  404 `chat_profile_absent`/`override_absent`, 409 без значений.
- Recheck: перед recovery/retry, набор `settings_overrides | inherit_keys`, матрица по `raw_value`,
  отказ -> 403 без второй записи, недоступность -> 503. S1/S2-инварианты не менялись.
- Lore/oversight: исключение `access` в SQL у обоих продуктовых читателей; иных читателей
  `chat_lore_history` в продукте нет. Второго ACL/store нет.

## 5. Тесты (запущены самостоятельно)

- C3: **71 passed**; focused: **576 passed**; C1/C2/hardening/F11: **237 passed** (17+124+63+33).
- Pin-guard 24 файла: **856 passed, 4 failed** - те же 4 node-id, что на базе `f232a3a3`
  (воспроизведено отдельно: 4 failed) - pre-existing, не регрессия.
- Node: 11/11 rc=0 (включая M3 235 проверок и methods-dup 1791 ключей/0 дублей);
  `node --check web/app.js` rc=0; `py_compile` 13 файлов rc=0.
- C3 Playwright e2e: **PASS**, `failures=[]`, 1440/1280/768/390/320; PUT=3, role POST=1,
  audit GET=9, local DELETE=1; h-scroll 0, save button h>=44. Скриншоты просмотрены.
- SQLite smoke: 48/48/101/quick_check ok. Manifest dry-run на фактическом HEAD: version 2.58.234,
  dirty=false, previous=null локально (ожидаемо без `.deploy`).
- Browser Use: live-прогон в этой дельте не повторялся; использованы артефакты кандидата
  (real Chrome, те же UI-байты) + свежий Playwright и визуальный осмотр. Ограничение честно
  зафиксировано.

## 6. Manifest и runbook

- Manifest dry-run на content tip в evidence (`3b18ca1dd`, version 2.58.234, previous
  `f232a3a3`/2.58.233, dirty=false) согласуется с `tools/release_manifest.py`; previous в артефакте
  восстановлен локально (документировано), deploy обязан прочитать реальный previous.
- Runbook покрывает single-process preflight, ACL 4/3/1/0, backup, restart, health/version/identity/
  schema/DDL/NRestarts/journal/digests, served bytes, 401/403, read-only reset/409 boundary, disk,
  rollback; запрет live-chat/LLM/positive writes соблюден. Единственная фактическая ошибка -
  раздел rollback (раздел 3 выше).

## 7. Nonblocking

- `M4C-C3-DR234-N01`: per-row "Сбросить" 37x118@320 / 44x68@390 / 74x31@1440; кнопка была в базе
  в той же ячейке, C3 изменил только draft-семантику. Pre-existing polish, dedup с N04.
- `M4C-C3-DR234-N02`: preflight раздела 2.3 не фиксирует ожидаемое определение constraint и
  `SELECT DISTINCT field`; рекомендуется добавить до следующего деплоя.
- `M4C-C3-DR234-N03`: фраза assembly про "остальные 31 - LF без BOM" неточна (21 файл уже с BOM
  в базе; machine-артефакт `bump-bytes.txt` корректен).
- `M4C-C3-DR234-N04`: "1 перекрытий" и отсутствующий пробел после двоеточия в audit-сводке -
  косметика (C3-R1-N03 класс).
- `C3-R1-N02..N08` остаются backlog; N07-формулировка исправляется вместе с B01.

## 8. Честность и ограничения

- PostgreSQL локально недоступен: forward DDL доказан исходником/суперсетом/тестами/симуляцией;
  B01 - исходником и детерминированной пробой деградации, но не исполнением на живом PG.
  Перед выбором rollback-пути воспроизвести 3 SQL-инструкции на scratch-PG.
- SSH/production/LLM/деплой не вызывались; production-данные не читались; VERIFIED не заявлен;
  deployed SHA отсутствует. RFL не назначаются owner QA.
- Временные пробы и сервер стенда остановлены и удалены; worktree релиза остался clean.

## 9. Команды (ключевые)

```text
git rev-parse/merge-base/rev-list --merges; git show | git patch-id --stable (4/4)
git diff --check f232a3a3..a7616de4a (rc=0); git diff 0f808810d 3b18ca1dd -- services web config (empty)
python: AST DDL count/order; CHECK subset simulation; SHA256 pg_db.py/routes.py; SQLite 48 smoke
python -m pytest tests/test_acl_audit.py tests/test_webapp_access_write_safety.py tests/test_acl_legacy_inventory.py -q
python -m pytest <10 focused files> -q; python -m pytest C1 C2 hardening F11 -q
python -m pytest <24 pin files> -q; base: 4 node ids
node tests/js/*.js (11 files); node --check web/app.js; python -m py_compile <13 files>
python tools/ui_mod_acl_m4c3_write_e2e.py   (5 viewports)
python tools/release_manifest.py --dry-run  (actual HEAD)
python probe: ConfigCache.init() with failing pg.init() -> pg_available False / empty roles
```

## 10. Addendum R2 (2026-11-22 19:40 +12:00 / 07:40 UTC) - B01 RESOLVED

- R2: release tip **`56e2450d2c02e3d8ac595b9a412a121127f57b57`**, content tip
  **`3b18ca1dd...`**, base **`f232a3a3...`**, rollback target **`be23f5eff...`**; release worktree
  at 56e2450d2 tracked/untracked clean. 3 docs commits; `tests/test_acl_audit.py` docstring
  comment-only (assertions unchanged) - so the delta is docs + comment-only, not pure docs; product
  dirs `services/ web/ config/` unchanged, pins and UI bytes unchanged. C3 71, focused 576.
- Rollback target: diff vs base only `services/pg_db.py` 1/1 (CHECK += access); blob
  `0174c28b...` byte-identical to forward `3b18ca1dd`; DDL 62 statements; APP_VERSION 2.58.233;
  no C3 feature/UI; branch pushed without force.
- B01 independently reproduced (PGlite 0.5.17 / PostgreSQL 18.7, local scratch; actual DDL lists
  extracted from git blobs by AST, not hand-written):
  - raw old f232a3a3 on a DB with an `access` row: 24 statements applied, ADD at index 24 failed
    with SQLSTATE 23514, constraint count 0, data row intact;
  - prepared target on a fresh DB: 62/62; insert `access`; second start 62/62; CHECK with 11 values;
    `access` row preserved;
  - raw old with zero `access` rows: 62/62; CHECK with 10 values;
  - all 10 old values + `access` accepted by the target CHECK; forward ADD == target ADD.
- Runbook/assembly corrected: pre-rollback gate `count(field=access)`, targeted PG backup before DDL
  and before rollback, `0 -> raw` vs `>0 -> prepared target` (metadata-cleanup only with separate
  authorization, never raw), expected constraint/DISTINCT checks, post-rollback constraint/roles/
  admins/GET, repeated startup idempotency, restore path, N07 corrected. No remaining false claim
  that raw f232a3a3 tolerates `access` rows.
- Findings: **B01 RESOLVED**. N01-N04 remain nonblocking; N02 is addressed by runbook section 2.3,
  N03 wording corrected; N01/N04 stay backlog. `C3-R1-N02..N08` remain backlog.
- Residual operational notes (nonblocking): rollback target is intentionally not F8-pinned
  (documented; not a release candidate); confirm `pg_dump`/`pg_restore` availability/version on the
  host before deploy (otherwise stop - fail-safe); PGlite is not the production environment.
- **Verdict: APPROVED_FOR_DEPLOY.** Forward DDL 1 is safe; rollback contract is now workable
  (`0 -> raw`, `>0 -> prepared target`). Deploy only with the mandatory single-process/ACL/preflight,
  SQLite+PG backups, actual-HEAD manifest, postdeploy DDL/constraint/identity/ACL/served-bytes checks,
  and the corrected rollback rule. VERIFIED is not claimed (no deployed SHA/postdeploy evidence).
- Commands: `git diff f232a3a3..be23f5ef` (only pg_db 1/1), `git diff 3b18ca1dd..56e2450d2`
  (product empty), C3 71 + focused 576, manifest dry-run at actual HEAD, PGlite full-DDL repro.

### Ограничения R2

- PGlite - реальный PostgreSQL 18.7, но не production-версия/окружение; фактическое применение DDL
  и constraint проверяются postdeploy.
- SSH/production/LLM/деплой не вызывались; production-данные не читались; VERIFIED не заявлен.
- Browser Use в R2 не применим: UI/продуктовые байты не менялись с R1; прежнее визуальное
  evidence остается валидным для идентичных байтов.
