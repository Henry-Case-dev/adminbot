# Release 2.58.389 — VMQ-ONTO-01 S-03 durable QAN run funnel: production deployment and verification

Task: `VMQ-INTEGRATE-2.58.389` (P0, parent `vmq-onto-01`).
Target: `192.255.209.205:/var/www/admin_bot`.
Deployed commit HEAD:
`ab2b593493f696f68d4428effcf4dc09876a016c`
(tree `a0b167ddd214514a528c01897b37e6ea367e81b1`), branch
`release/2.58.389-final`; pushed to origin at this exact SHA before deploy.
**Product runtime is identical to reviewed candidate `ab2b59349`**
(integration branch `release/2.58.389-vmq` kept at reviewed commit; merge
`951c13e3d9d2c1a0d4f6f40c4d5279dbbee53878` integrates reviewed VMQ S-03
candidate `55f1fb4d356079779a520074834abe1adb59f971` / product fix
`c3fc817e8d51c8c5722ffd3b49cdabb0cc7ca0d0` onto production 2.58.388 base
`d088d821ee7b621361e493c21b9935631282b869`; release metadata commit
`4d5fe6272914036b81c54cd273975c3013da478f`).
**Previous production / rollback target 2.58.388:** deployed product
`47aae425097ec22ed9a3a428ad1f891c8c982e87`
(tree `03690e202d0ede6361017880ab1a4f5efe07dae8`), branch
`release/2.58.388-final`; earlier rollback 2.58.387
`1eeff34bc80e82d3479beb78683f0446c14bb0ae`.
**Independent predeploy review:** `2d8e96517a7e2d25d4f09f0cc351aa17501cdb92:evidence/release-2.58.389-vmq/REVIEW_PREDEPLOY.md`
(Reviewer session `ses_d5568b549ffed2KYrH626qAJ05`, **READY_TO_SHIP**, no blockers).
**Deployed at:** 2026-12-25T00:28:51Z; healthy at 2026-12-25T00:29:29Z.

## Pre-deploy state (2026-12-25T00:28:14Z)

- HEAD `47aae425097ec22ed9a3a428ad1f891c8c982e87`, tree
  `03690e202d0ede6361017880ab1a4f5efe07dae8`, branch
  `release/2.58.388-final`, tracked dirty 0, untracked 4 (pre-existing
  top-level `.cache/`, `Advanced`, `App`, `Apps`).
- Manifest: deployed_sha `47aae4250`, version `2.58.388`, previous_sha
  `1eeff34bc`, previous_version 2.58.387.
- Service active PID 383834, NRestarts 0; local healthz HTTP/1.1 200 OK
  `cache-control: no-store` body `{"status":"ok","version":"2.58.388"}`.
- SQLite `user_version=67`, tables 179, migrations 56.
- Disk `/dev/vda1` 99G total / 38G used / 56G free (41%).
- Remote `release/2.58.389-final` = `ab2b59349...`; ancestry verified:
  `47aae4250` (2.58.388) and `55f1fb4d3` (VMQ S-03) are ancestors.
- Backup ensure (`--purpose pre_migration --release-class ddl --has-ddl
  --compression auto --json`): existing verified fresh snapshot
  `backups/local_database_current.db.zst` reused (`created=false`,
  `reused=true`, `reason=fresh_verified_snapshot_reused`,
  format `sqlite-zstd`, size 2,824,538,780 bytes, uncompressed
  16,214,007,808 bytes, created 2026-12-25T00:14:28Z,
  `integrity_check=ok`, roundtrip sha256 matched, source `user_version=67`).
  `backup status --verify --json`: `current_verified=true`,
  `verify_error=""`, free_bytes 59,667,492,864.

## Deployment actions (2026-12-25T00:28:51Z – 00:29:29Z)

1. `git checkout -B release/2.58.389-final ab2b593493f696f68d4428effcf4dc09876a016c`
   (HEAD and tree confirmed; tracked dirty 0; untracked 4 unchanged).
2. `python tools/release_manifest.py` via `adminbot` venv: wrote
   `.deploy/release.json` sha `ab2b593493f696f68d4428effcf4dc09876a016c`,
   version `2.58.389`, previous `47aae425097ec22ed9a3a428ad1f891c8c982e87`
   (2.58.388), branch `release/2.58.389-final`, dirty_tracked False,
   schema 1 (manifest schema field), deployed_at
   `2026-12-25T00:28:51.862028Z`.
3. `systemctl restart admin_bot`; readiness poll confirmed active + healthz
   version 2.58.389 at 00:29:29Z (`WAIT_OK 1`).

## Post-deploy verification (2026-12-25T00:29:29Z – 00:29:32Z)

| Check | Result |
|---|---|
| Service | `active`, MainPID 388086, NRestarts 0, ExecMainStatus 0 |
| Local healthz | HTTP/1.1 200 OK, `cache-control: no-store`, `{"status":"ok","version":"2.58.389"}` |
| SQLite schema after boot | `user_version=68`, tables 180, migrations 57, `schema_migrations` row v68 = 1, table `mca_random_funnel_runs` exists (additive v67→v68 applied at startup) |
| Module imports (adminbot venv) | `IMPORT_OK 2.58.389 True True True` — `services.mca_exploration.random_funnel_snapshot`, `StatusService.random_funnel_snapshot`, `factcheck_renderer._part_bindings` present (P0 factcheck fixes preserved) |
| Deployed blobs | `services/database.py d3104c3ab21daa5ef331f6a41dcb20083fc326bc`, `services/mca_events.py 4cfeab5c4714819b8a69856a9ce4eaa9f5f0926f`, `services/mca_exploration.py 148330dfbd9c4f061c352d917b28e2ace8e38bbd`, `services/status_service.py ae4f80a1b69b8fe360b5ddf0266dd136a6944424`, `tests/test_vmq_s03_run_funnel.py 6b918971affb0015cb9d6c9e16469a7efffc91db` — all match `PROVENANCE.md` for reviewed candidate `ab2b59349` |
| Startup log | Scheduler started, vision media worker started, goodmorning scheduler started, "Bot started, listening for messages...", uptime heartbeat started, `[webapp] lifespan started | pg_available=True` |
| Log errors since restart | 8 matches — all the pre-existing external IBM CRN permission error from `random.ibm_job` (`IBMInputValueError` / `IbmError code=permission_denied`, API token lacks access to the configured IBM instance); no new errors from VMQ S-03 deploy, migrations or webapp |
| Disk after deploy | `/dev/vda1` 99G / 38G used / 56G free (41%) |
| `manage.py disk audit` | forecast 105,064,229 bytes/day, projected_30d 3,151,926,888 (2.9 GiB), 18 files, immutable 0 |
| `manage.py disk cleanup --apply` | deleted 0, bytes_freed 0, skipped 0, errors 0 |

## Independent review summary

Independent read-only Reviewer reviewed exact candidate
`ab2b593493f696f68d4428effcf4dc09876a016c` (bundle
`/workspace/adminbot/evidence/review-source-inputs-vmq-2.58.389/`) and
returned **READY_TO_SHIP**, blocking findings: none. Confirmed: product delta
equals reviewed VMQ S-03 slice (additive v67→v68, lifecycle
chat/purpose/trace attribution, Status funnel snapshot); P0 factcheck/audit
2.58.388 and 2.58.387 files untouched; protected paths diff 0 (no owner
prompts/personality/Style/settings/tariffs/PERMsoc/UI/JS); checks confirm
claimed properties (7 S-03 tests, 80 combined VMQ/factcheck/audit/LP tests,
49 release-tool tests, version contract, param registry CHECK OK, compile
OK). Nonblocking doc/evidence notes recorded in
`REVIEW_PREDEPLOY.md`.

## Honest limitations and residual scope

- Simulation-first verification per Law 15 and the owner directive
  2026-12-24: no live Telegram, production LLM/Vision, real IBM/QPU hardware,
  paid calls or secret changes were made for this backend/evidence-only
  release. Live/preprod retention/window reconciliation for S-03 and the
  configured IBM CRN/QPU access remain honest external residuals in the VMQ
  map; S-03 stays REVIEW in the VMQ requirements map rather than being
  prematurely marked VERIFIED.
- Rollback target is production 2.58.388 (`47aae4250`). The new table
  `mca_random_funnel_runs` (schema v68) is additive; rollback code 2.58.388
  runs on the v68 database without requiring schema downgrade (the additive
  table remains unused by 2.58.388). Pre-migration verified backup
  `local_database_current.db.zst` (v67 snapshot, 2026-12-25T00:14:28Z) is
  available in `backups/`.
