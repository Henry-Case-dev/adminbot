# DEPLOY — release 2.58.349 (EPIC-LP-349 production delivery)

Статус: **развёрнуто и проверено на production** (без live Telegram/Stars/LLM).
Время и даты ниже — UTC, 2026-12-14.

| | |
|---|---|
| Target | `192.255.209.205` `/var/www/admin_bot`, unit `admin_bot` |
| Candidate | `f7d736db28d86c7819b1df214b92addfd7b709f7` |
| Tree | `154e945c35fd2454e9987a7980b535cf1f07d484` |
| Branch | `release/2.58.349-lp-fixes` |
| Version | `2.58.349` (manifest `.deploy/release.json`) |
| Previous | `1fa059a40d4d141e78821edc6cba1ba034c58bac` / `2.58.348` |
| Manifest write | `2026-12-14T21:51:18.677863Z` (`effect=deploy`, `previous_version=2.58.348`) |
| Restart begin | `2026-12-14T21:51:31Z`, `systemctl restart admin_bot` rc=0, duration **7.20 s** |
| Unit active since | `2026-12-14 21:51:38 UTC` |

## Pre-deploy recon (read-only)

- Before deploy: HEAD `1fa059a40`, tree `d2c0688fcff0e81d217373e378ddde69105a63bb`,
  branch `release/2.58.348-lp-fixes`; tracked tree clean; unit active/running,
  MainPID `3894625`, NRestarts 0, ExecMainStatus 0; local/public `/healthz`
  HTTP 200 version `2.58.348`; `/api/health` HTTP 200.
- Remote branch `refs/heads/release/2.58.349-lp-fixes` = exact `f7d736db28d86c7819b1df214b92addfd7b709f7`;
  commit fetched, tree verified `154e945c...`, `1fa059a40` is ancestor of `f7d736db`.
- Disk before backup: `/` 99G total, 61G used, 34G avail (65%).
- `.env` sha256 `cd9a6260b8e2e122924a2b493410e2d49beec9f49ad51ab1d723872b6d934442`
  (mode 600, mtime 2026-12-06 10:49:07 UTC; content never printed; unchanged after deploy).
- Pre-existing untracked paths preserved (7): `.cache/python-entrypoints/`
  (4 files), `Advanced`, `App`, `Apps`. No cleaning performed; tracked tree
  clean before/after checkout and after smoke tests.
- Pre-deploy DB baseline: SQLite readable, `user_version=64`,
  `schema_migrations` max 64 / 53 rows, 170 tables; shop tables present;
  `shop_orders=85` (cancelled/admin_bypass 27, cancelled/zero_price 11,
  delivered/admin_bypass 14, delivered/zero_price 33), `shop_order_events=665`,
  `shop_refund_tx_bindings=0`, `shop_ledger.requires_refund != 0` = 0,
  `obligation_effects=25` (applied directive_step 3, applied kick 2,
  reverted mute 3, reverted unmute 3, superseded moderation_resource 11,
  superseded mute 3), `action_directives` active=1 / cancelled=10 /
  completed=38 / expired=13 / failed=2, `shop_votes=46`, `shop_vote_ballots=75`,
  `shop_service_claims=10`.

## Fresh pre-deploy backup

Canonical online snapshot via SQLite `VACUUM INTO` from read-only live DB
(`file:local_database.db?mode=ro`) to staging `/tmp/pre_deploy_2.58.349_20261214T213751Z.db`,
then atomic move into `backups/`; owner/mode matched deploy copies
(`adminbot:adminbot`, 640).

| | |
|---|---|
| Path | `backups/pre_deploy_2.58.349_20261214T213751Z.db` |
| Size | `11809800192` bytes (11.0 GiB) |
| SHA-256 | `a5e99bd1d1364e550c3594d819de2687b3a76af1fb8d9c526f9874bc67982f36` |
| Created / read-back | VACUUM INTO 441.5 s; full read-back verification 319.6 s |
| Read-back integrity | `PRAGMA integrity_check` → **ok** |
| Read-back schema/data | `user_version=64`, `schema_migrations` max 64 / 53 rows, 170 tables, `shop_orders=85`, `obligation_effects=25`, active directives=1 |

Staging path removed by move (no `/tmp/pre_deploy_*` left). Disk after backup:
72G used, 23G avail.

## Checkout / deploy effect

- `git fetch origin +refs/heads/release/2.58.349-lp-fixes:refs/remotes/origin/release/2.58.349-lp-fixes`
- `git checkout -B release/2.58.349-lp-fixes f7d736db28d86c7819b1df214b92addfd7b709f7`
  with clean tracked tree; untracked paths untouched.
- Host constants before restart: `APP_VERSION=2.58.349`, `SHOP_SCHEMA_VERSION=55`;
  `tests/version_contract.assert_version_contract()` OK;
  `FACTORY_SET_SHA256_12=487057e586e7` matches `factory_set_fingerprint()`.
- `venv/bin/python tools/release_manifest.py` → rc 0, wrote
  `.deploy/release.json` with exact SHA `f7d736db...`, tree identity, version
  `2.58.349`, previous `1fa059a40...` / `2.58.348`.
- No new DDL: global `user_version` and shop schema unchanged (64/55).

## Post-restart verification

- Unit: `ActiveState=active`, `SubState=running`, MainPID `3963410`
  (was `3894625`), `NRestarts=0`, `ExecMainStatus=0`,
  ActiveEnterTimestamp `Mon 2026-12-14 21:51:38 UTC`. Local health became
  `2.58.349` on readiness loop attempt 26.
- Local `http://127.0.0.1:8000/healthz` → HTTP 200 `{"status":"ok","version":"2.58.349"}`.
- Public `https://admin-bot.duckdns.org/healthz` → HTTP 200
  `{"status":"ok","version":"2.58.349"}`.
- `http://127.0.0.1:8000/api/health` → HTTP 200 `{"status":"ok"}`.
- Web panel `/web/` → HTTP 200, 1 760 109 bytes; 18 occurrences of `2.58.349`;
  asset reference `/web/app.js?v=2.58.349`.
- SQLite: readable; `user_version=64`; `schema_migrations` max 64 / 53 rows;
  170 tables; all 7 shop tables present; contribution table columns
  `resource_key, order_id, until, updated_at`; `SHOP_SCHEMA_VERSION=55`.
- SQLite `PRAGMA quick_check(1)` bounded to 120 s → **timed out (rc=124)**,
  no result recorded; full backup `integrity_check` is the primary integrity
  proof. Live DB itself remains readable and healthy.
- PostgreSQL: connection/integrity check ok (`SELECT 1` = 1,
  server_version `16.15`, public tables 30); no secrets printed.
- Data preservation before/after: `shop_orders=85` with identical status/finance
  breakdown, `shop_order_events=665`, `shop_refund_tx_bindings=0`,
  `shop_ledger.requires_refund != 0` = 0, `obligation_effects=25` identical
  state breakdown, directives active=1 with same full breakdown,
  `shop_votes=46`, `shop_vote_ballots=75`, `shop_service_claims=10`.
  `local_database.db` + `-wal`/`-shm` present and owned `adminbot:adminbot`.
- Journal since restart (`journalctl -u admin_bot --since "2026-12-14 21:51:31"`):
  352 lines at first check / 411 at final check; **0 CRITICAL, 0 ImportError/
  ModuleNotFoundError, 0 "database is locked"**; startup completed normally
  (`Bot started, listening for messages...`, webapp `pg_available=True`).
  One ERROR-level event: external IBM Quantum `invalid_instance` for periodic
  `random.source` (pre-existing external provider warning; stack from
  `mca_random_source.py`), plus warnings: SmartModule embedding FTS-only
  (empty source), qiskit token account warning, IBM task failed/unmapped
  reason code, Better Stack transport TimeoutError. No unexpected product
  tracebacks or DB errors.

## Post-deploy retention (`manage.py disk audit/cleanup`)

- Verified deployed code active: `DEPLOY_BACKUP_PATTERNS` includes
  `pre_migration_*.db`, `DEPLOY_BACKUP_KEEP=2`,
  `migration_backup._default_migration_backup_dir` uses `resolve_backup_dir`,
  and `migration_backup` calls `prune_deploy_backups`.
- Pre-cleanup audit: `backups/` 43.5 GiB total — `db_backup` 1 (10.7 GiB),
  `deploy_backup` 3 (32.8 GiB: fresh `pre_deploy_2.58.349...`,
  `pre_deploy_2.58.348_20261214T180545Z.db`,
  `pre_migration_20261214_181920.db`), `facts_export` 1, etc.
- Dry-run: 1 candidate —
  `pre_deploy_2.58.348_20261214T180545Z.db` (`deploy_backup`,
  `reason=deploy_keep_newest_2`, 11 747 778 560 bytes / 10.9 GiB).
- `disk cleanup --apply`: **deleted=1, bytes_freed=11747778560 (10.9 GiB),
  skipped=0, errors=0**, no fail-closed abort; fail-closed verify preserved
  (fresh valid daily backup `local_database_20261214.db`, 10.7 GiB, remained).
- Post-cleanup backup set: `db_backup=1` (daily `local_database_20261214.db`),
  `deploy_backup=2` (fresh `pre_deploy_2.58.349_20261214T213751Z.db` +
  `pre_migration_20261214_181920.db`), `facts_export=1`; total 32.6 GiB.
  No unknown/manual deletion; no WAL/SHM of live DB touched.
- Final disk: 99G size, 61G used, 33G avail (65%; 34G available immediately
  after cleanup before normal runtime writes).

## Deployed-checkout smoke

Ran from `/var/www/admin_bot` with `ADMINBOT_SKIP_DOTENV=1`,
`PYTHONDONTWRITEBYTECODE=1`, temp DB paths via pytest `tmp_path`, no production
writes:

- Version contract + import smoke (`services.memory_backup`,
  `services.shop_store`, `services.disk_retention`, `services.prompt_registry`)
  → OK; `APP_VERSION=2.58.349`, `SHOP_SCHEMA_VERSION=55`,
  `FACTORY_SET_SHA256_12 487057e586e7`.
- Bounded pytest subset: `tests/test_moderation_media_scope_01.py`,
  `tests/test_moderation_numeric_target_plain_2026_12_14.py`,
  `tests/test_shop_avatar_tier_confirm_01.py`,
  `tests/test_disk_retention_deploy_backups.py`,
  `tests/test_release_manifest.py` → **120 passed in 11.76 s**, rc 0.
- Candidate broader matrix (`293/1`, `640/5`, `733/1 skipped`, etc.) was
  already independently reviewed in `REVIEW.md`/`TESTS.md`; not rerun here.
- After smoke: tracked tree clean, untracked count still 7 (same paths).

## Rollback readiness (verified, not executed)

- Rollback commit `1fa059a40d4d141e78821edc6cba1ba034c58bac` exists on host
  (tree `d2c0688fcff0e81d217373e378ddde69105a63bb`), local branch
  `release/2.58.348-lp-fixes` points to it; `APP_VERSION` there is `2.58.348`.
- Code-only rollback compatible: schema 64 / shop 55 already deployed; no down
  migration; data created after deploy remains compatible.
- Rollback backup readiness: fresh `backups/pre_deploy_2.58.349_20261214T213751Z.db`
  present, size 11.8G, sha `a5e99bd1...`, full integrity read-back ok; previous
  rollback set preserved in `backups/`: `pre_migration_20261214_181920.db`
  (18:26 UTC) and daily `local_database_20261214.db`. Per policy the older
  `pre_deploy_2.58.348_20261214T180545Z.db` was rotated by cleanup (keep=2);
  fresh 2.58.349 snapshot is schema-identical 64/55 and usable for rollback.
- Rollback procedure (not run): CLEAN STOP/quiesce writers → checkout exact
  `1fa059a40d4d141e78821edc6cba1ba034c58bac` (branch
  `release/2.58.348-lp-fixes`) → write manifest with
  `tools/release_manifest.py --effect rollback` → one `systemctl restart admin_bot`
  → verify health/version `2.58.348`, schema 64/55, data/backup set. Note:
  rollback to 2.58.348 reverts retention behavior (future `pre_migration_*.db`
  returns to old root path and is not in keep=2 pool).

## Restrictions / honest gaps

- No real Telegram account, official client, Stars payment/refund, live LLM or
  visual UI acceptance was performed in this deployment; existing candidate
  evidence covers local/simulator/visual reconstruction only.
- No new DDL; PostgreSQL untouched. No firewall/VPN changes, no secrets printed,
  production master/release branches and workflow DB not modified by this
  deploy task.
- Live SQLite `PRAGMA quick_check(1)` exceeded 120 s and is honestly
  incomplete; full pre-deploy backup integrity_check=ok.
- Known release-scope gaps inherited from candidate evidence: price/tariff
  display fix (`SHOP-PRICE-DISPLAY-349-01`) and group personality checkout
  conflict fix are intentionally not part of 2.58.349; base-identical test
  failures listed in `TESTS.md` remain.
