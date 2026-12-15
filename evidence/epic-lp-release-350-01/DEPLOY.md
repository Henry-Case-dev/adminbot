# DEPLOY plan — release 2.58.350 (EPIC-LP-RELEASE-350-01)

Status: **not deployed** by this Builder task. No production deploy, restart,
push to `master`, or workflow DB mutation was performed. This is the planned
controlled delivery/post-deploy verification following the approved 2.58.349
runbook pattern.

| | |
|---|---|
| Target | `192.255.209.205` `/var/www/admin_bot`, systemd unit `admin_bot` |
| Release branch | `release/2.58.350-lp-fixes` |
| Code candidate | `8046e01ad2fad570649790e4c6afbca259930318` (tree `4fb3ff72…`) |
| Release candidate | branch HEAD after evidence commit (exact SHA in handoff / remote ref) |
| Version | `2.58.350` (`.deploy/release.json`) |
| Current deployed / rollback | `f7d736db28d86c7819b1df214b92addfd7b709f7` (2.58.349, tree `154e945c…`) |
| Schema / migration | global `user_version` **64**, shop schema **55**; **no new DDL/migration** |
| Rollback | code-only to `f7d736db` (2.58.349) after CLEAN STOP/quiesce; no down-migration |

## Pre-deploy recon (read-only)

1. Confirm remote `refs/heads/release/2.58.350-lp-fixes` matches the approved
   release ref from review; fetch and verify tree = recorded candidate tree,
   `f7d736db` ancestor of candidate, tracked tree clean.
2. Record deployed state: current HEAD/ref, `APP_VERSION` (expected
   `2.58.349`), unit active/running, MainPID/NRestarts/ExecMainStatus,
   `.deploy/release.json`, `/healthz` and `/api/health`, disk free/usage,
   `.env` sha256/mode (content never printed), pre-existing untracked paths.
3. Check disk headroom before backup: free space > current DB size + margin;
   preserve unrelated untracked/runtime paths and current backup set.
4. Read-only DB baseline: SQLite `PRAGMA user_version=64`,
   `schema_migrations`, table count, shop/obligation/order/vote rows
   (read-only counts); PostgreSQL connectivity/integrity.

## Fresh pre-deploy backup (required)

Because 2.58.350 adds no DDL, the migration backup guard will not fire.
Create a fresh canonical online SQLite backup:

- `VACUUM INTO` from read-only live DB to staging under `/tmp`, then atomic
  move into canonical `backups/` as
  `pre_deploy_2.58.350_<UTC>.db` with production owner/mode (e.g.
  `adminbot:adminbot`, 640).
- Verify read-back: hash, `PRAGMA integrity_check` = ok, `user_version=64`,
  schema/table counts and row counts match baseline.
- Remove staging path after move; confirm disk headroom after backup and that
  the previous 2.58.349 rollback backup remains until retention cleanup.

## Deploy effect

1. Checkout exact verified release candidate on branch
   `release/2.58.350-lp-fixes` with clean tracked tree (untracked preserved).
2. Verify host constants: `APP_VERSION=2.58.350`,
   `SHOP_SCHEMA_VERSION=55`, `tests/version_contract.assert_version_contract()`
   OK, `FACTORY_SET_SHA256_12=487057e586e7` matches
   `factory_set_fingerprint()`.
3. Run `venv/bin/python tools/release_manifest.py` to write
   `.deploy/release.json` with exact SHA/tree/version `2.58.350` and previous
   `f7d736db` / `2.58.349`.
4. `systemctl restart admin_bot`; confirm no migration/DDL executed.

## Post-restart verification (required)

- Unit `active/running`, new MainPID, `NRestarts=0`, `ExecMainStatus=0`,
  journal/startup logs free of tracebacks/schema errors.
- Local and public `/healthz` → HTTP 200 `version == "2.58.350"`;
  `/api/health` → 200 ok; Web/Mini App health and shop API reachable.
- SQLite `PRAGMA user_version` == 64, `PRAGMA quick_check(1)` == ok, shop
  schema 55; PostgreSQL health/integrity.
- Functional smoke: shop catalog/Web API returns canonical prices/conditions;
  no production test side effects.
- `python manage.py disk audit` and `python manage.py disk cleanup --apply`:
  no fail-closed abort; `pre_migration_*`/deploy backup pool keep=2 and fresh
  daily backup preserved.
- Read-only before/after check: active obligations/directives,
  `obligation_effects`, orders/refunds/ledger, votes/ballots, moderation
  reservations/effects, pending shop drafts, DB/WAL/SHM and backup set are
  intact.
- Verify `.deploy/release.json`, remote release ref and deployed commit/tree
  identity.

## Rollback

If material failure: contain/stop writes, deploy `f7d736db` (2.58.349)
code-only through the standard workflow, restart, verify health/version
`2.58.349` and schema 64/55. No down-migration needed. Preserve data and
evidence; do not restore the pre-deploy DB unless a data-level incident
requires it (restoration would lose post-deploy data).
