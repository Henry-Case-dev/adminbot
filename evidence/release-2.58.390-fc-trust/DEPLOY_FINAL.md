# Release 2.58.390 — FC-TRUST-01 resume: production deployment and verification

Task: `FC-TRUST-INTEGRATE-2.58.390` (P0, parent `fc-trust-01`).
Target: `192.255.209.205:/var/www/admin_bot`.
Deployed commit HEAD:
`bad649365e67471ae4e5c03080ac1e919cf7257b`
(tree `5ddafa396e4a4a67c1045a4f7dbeabbf5d8967f7`), branch
`release/2.58.390-final`; pushed to origin at this exact SHA before deploy.
**Product runtime is the reviewed candidate `bad649365`** = reviewed product/test
`b5d1dda523413798a09799954b6c2e23e9d7e0a4` + evidence/map
`a8147549ef683afa8c1da989d1f6d4737325f9cb` + review note
`ca35a5cafbc12ee596a5fee8ecd6f4dce740d4f4` + release metadata/evidence commit
`bad649365` on base deploy-evidence `58faeb54c26427776b8c2d4135cf98453d986b98`
(production 2.58.389 product `ab2b593493f696f68d4428effcf4dc09876a016c`).
**Previous production / rollback target 2.58.389:** deployed product
`ab2b593493f696f68d4428effcf4dc09876a016c`
(tree `a0b167ddd214514a528c01897b37e6ea367e81b1`), branch
`release/2.58.389-final`; earlier rollback 2.58.388
`47aae425097ec22ed9a3a428ad1f891c8c982e87`.
**Independent predeploy review:** `ca35a5cafbc12ee596a5fee8ecd6f4dce740d4f4`
(`plans/features/fc-trust-01/evidence/resume-2026-12-25/review-2026-12-25/independent-review-2026-12-25.md`;
Reviewer session `ses_d5517b584ffeBg0nHMRb5fgSVe`, **READY_TO_SHIP**, blocking
findings none; visual-quality passed). Record in this release's
`REVIEW_PREDEPLOY.md`.
**Deployed at:** 2026-12-25T02:28:07Z; healthy at 2026-12-25T02:28:29Z.

## Pre-deploy state (2026-12-25T02:11:50Z)

- HEAD `ab2b593493f696f68d4428effcf4dc09876a016c`, tree
  `a0b167ddd214514a528c01897b37e6ea367e81b1`, branch
  `release/2.58.389-final`, tracked dirty 0, untracked top-level pre-existing
  `.cache/`, `Advanced`, `App`, `Apps`.
- Manifest: deployed_sha `ab2b59349`, version `2.58.389`, previous_sha
  `47aae4250`, previous_version 2.58.388, release_branch
  `release/2.58.389-final`.
- Service `active`/`running`, MainPID 388086, NRestarts 0, ExecMainStatus 0;
  local healthz HTTP/1.1 200 OK, `cache-control: no-store`, body
  `{"status":"ok","version":"2.58.389"}`.
- SQLite `user_version=68`, user tables 180 (181 including `sqlite_sequence`),
  migrations 57, `schema_migrations` max 68 (`random_funnel_v68`), table
  `mca_random_funnel_runs` exists (schema unchanged from 2.58.389).
- Disk `/dev/vda1` 99G total / 38G used / 56G free (41%).
- Remote `release/2.58.390` = `bad649365...` after push before deploy.
- Backup status (`--verify --json`): `current_verified=true`, `verify_error=""`,
  free_bytes 59,638,530,048. Existing current snapshot was verified v67
  (`local_database_current.db.zst`, created 2026-12-25T00:14:28Z, size
  2,824,538,780 B, integrity_check=ok). Code-only deploy ensure
  (`--purpose pre_deploy --release-class code-only --old-code-schema-compatible
  yes`) failed closed because the snapshot source `user_version=67` did not
  match live schema `v68`; per `docs/runbook-disk-retention.md` §3/§6 the
  standard daily snapshot was refreshed first:
  `manage.py backup ensure --purpose daily --compression auto` created fresh
  verified v68 snapshot `local_database_current.db.zst` at
  2026-12-25T02:27:35Z (format `sqlite-zstd`, size 2,832,921,185 B,
  uncompressed 16,230,322,176 B, sha256 `01470d5d...`,
  `integrity_check=ok`, roundtrip sha256 matched, source `user_version=68`,
  `schema_objects=519`). Re-running code-only deploy ensure then returned
  `created=false`, `reused=true`, decision
  `code_only_with_proven_schema_compatibility_reuse_existing_no_new_backup`,
  reason `code_only_release_reused_verified_snapshot` (purposes
  `["daily","deploy"]`); no additional deploy copy was created.

## Deployment actions (2026-12-25T02:27:52Z – 02:28:29Z)

1. `git fetch origin`; `git checkout -B release/2.58.390-final
   bad649365e67471ae4e5c03080ac1e919cf7257b` (HEAD and tree confirmed; tracked
   dirty 0; untracked 4 pre-existing top-level items preserved).
2. `venv/bin/python tools/release_manifest.py`: wrote `.deploy/release.json`
   sha `bad649365e67471ae4e5c03080ac1e919cf7257b`, version `2.58.390`,
   previous `ab2b593493f696f68d4428effcf4dc09876a016c` (2.58.389), branch
   `release/2.58.390-final`, dirty_tracked false, schema 1, deployed_at
   `2026-12-25T02:28:07.897639Z`.
3. `systemctl restart admin_bot`; readiness poll confirmed active + healthz
   version 2.58.390 at 02:28:29Z (`WAIT_OK 6`).

## Post-deploy verification (2026-12-25T02:28:40Z – 02:28:49Z)

| Check | Result |
|---|---|
| Service | `active`/`running`, MainPID 426118, NRestarts 0, ExecMainStatus 0 |
| Local healthz | HTTP 200, `{"status":"ok","version":"2.58.390"}` |
| SQLite schema after boot | `user_version=68`, user tables 180 (181 incl `sqlite_sequence`), migrations 57, max migration 68 (`random_funnel_v68`), `mca_random_funnel_runs` exists — unchanged, no migration |
| Deployed blobs (git hash-object) | All 16 changed product/test blobs match `PROVENANCE.md` (e.g. `services/audit_redaction.py df58c125...`, `services/database.py acf59fb4...`, `services/temporal_factcheck.py 9811909b...`, `web/app.js 35606a76...`, `web/api/routes.py 9c36c97b...`) |
| Protected paths diff vs 2.58.389 | NONE (no owner prompts/personality/Style/Expression/tariffs/PERMsoc/AGENTS/settings changes) |
| Startup log | Scheduler/APScheduler, SmartModule scheduler, managed-directives, MemoryBackup scheduler (daily 05:00 Asia/Yekaterinburg), vision media worker, goodmorning scheduler, "Bot started, listening for messages...", `[webapp] lifespan started \| pg_available=True` |
| Errors since restart | Only pre-existing external IBM CRN `permission_denied` (`IBMInputValueError` / `IbmError code=permission_denied`, API token lacks access to configured IBM instance); no new errors from FC-TRUST deploy/webapp. The 02:28:08 `sqlite3.ProgrammingError: Cannot operate on a closed database` traceback is from the outgoing PID 388086 during graceful shutdown at restart |
| Disk after deploy | `/dev/vda1` 99G / 38G used / 56G free (41%); free_bytes 59,619,483,648 |
| `manage.py disk audit` | db_backup count=1 bytes=2,832,921,185; facts_export count=1 14,286,060; jsonl_retention count=5 32,570; other count=22 269,312; immutable_bytes=0; total 2,847,509,127; forecast 105,052,497 bytes/day, projected_30d 3,151,574,920 (2.9 GiB), files=18 |
| `manage.py disk cleanup --apply` | `deleted=0 bytes_freed=0 skipped=0 errors=0` |
| Backup after deploy (`status --verify --json`) | `current_verified=true`, `verify_error=""`; v68 snapshot `local_database_current.db.zst` verified, sha256 `01470d5d...`, roundtrip sha256 matched |

## Independent review summary

Independent read-only Reviewer reviewed candidate
`a8147549ef683afa8c1da989d1f6d4737325f9cb` (product `b5d1dda52`, follow-ups
`4b1e4ac0b`/`b5d1dda52`) + release metadata/evidence `bad649365` and returned
**READY_TO_SHIP**, blocking findings none; visual-quality passed for the
temporal factcheck run detail/aggregate panel and claim trace. Checks
confirmed 55 passed / 7 skipped focused FC-TRUST tests, targeted JS 1 passed,
node check OK, JS label test OK, 49 release/R04-04 tests passed (after one
isolated flaky timing failure that passed on rerun), unchanged 12-failed/45-
passed pre-existing `test_webapp_js_unit.py` baseline, version/param-registry/
compile/protected-path checks OK, 24+8 label codes mapped with neutral
fallback, Playwright render at 1440x900/390x844/320x568 clean with no raw enum
keys and no 320px trace overflow. Nonblocking notes recorded in
`REVIEW_PREDEPLOY.md`.

## Honest limitations and residual scope

- No live Telegram, paid search, live LLM/vision providers, real Stars or
  schema migration were performed for this deployment verification; release
  evidence remains simulation/rendered-UI/local-test based. FCT-175/FCT-223/
  FCT-224 remain PENDING and FCT-901/902/903/905 remain REVIEW in the
  FC-TRUST map; `entity_collision` remains honestly `null`. Trace diagnostics
  mode keeps technical status codes in global-admin diagnostics.
- Known pre-existing IBM CRN/QPU `permission_denied` remains external and
  unchanged.
- Production deploy HEAD is `bad649365`; the evidence-only commit containing
  this `DEPLOY_FINAL.md`/`REVIEW_PREDEPLOY.md` is not deployed to production
  (same pattern as 2.58.389 where `58faeb54c` was evidence-only).

## Rollback

- Code-only rollback target: production 2.58.389
  `ab2b593493f696f68d4428effcf4dc09876a016c` (tree
  `a0b167ddd214514a528c01897b37e6ea367e81b1`, branch
  `release/2.58.389-final`); earlier base 2.58.388
  `47aae425097ec22ed9a3a428ad1f891c8c982e87`.
- Schema is unchanged v68 (no DDL migration), so code-only rollback to
  2.58.389 runs on the same database without schema downgrade. A fresh
  verified v68 snapshot `backups/local_database_current.db.zst`
  (2026-12-25T02:27:35Z) is available for full restore if ever needed.
