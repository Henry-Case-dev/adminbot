# Production deploy record — release 2.58.350 (EPIC-LP-RELEASE-350-01)

Status: **DEPLOYED and verified** on target (controlled deployment). No
production DB restore, no down-migration, no master/release branch mutation
and no workflow DB mutation were performed.

## Deployed identity

| | |
|---|---|
| Target | `192.255.209.205` `/var/www/admin_bot`, systemd unit `admin_bot` |
| Deployed HEAD | `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` |
| Deployed tree | `c885277d53b03e629f66026a45f2de7ae50046b2` |
| Branch | `release/2.58.350-lp-fixes` (local checkout; remote ref matches HEAD) |
| Version | `2.58.350` (`APP_VERSION`, `GET /healthz`) |
| Remote release ref | `960994a0f` (`refs/heads/release/2.58.350-lp-fixes`) |
| Previous deployed / rollback | `f7d736db28d86c7819b1df214b92addfd7b709f7` (2.58.349, tree `154e945c…`) |
| Ancestry check | `f7d736db` is ancestor of `960994a0f`; `HEAD^{tree}` exact |
| Release manifest | `.deploy/release.json`: sha `960994a0f…`, version `2.58.350`, previous `f7d736db…`/`2.58.349`, `effect=deploy`, `dirty_tracked=false`, written `2026-12-15T00:43:36Z` |
| Tracked worktree | clean; pre-existing untracked `.cache/`, `Advanced`, `App`, `Apps` preserved |
| Version contract | `assert_version_contract()` OK; `APP_VERSION=2.58.350`; `SHOP_SCHEMA_VERSION=55`; `FACTORY_SET_SHA256_12=487057e586e7` matches `factory_set_fingerprint()` |
| `.env` | untouched; mode `600 adminbot:adminbot`, size 8348, sha256 prefix `cd9a6260b8e2e122` (content never printed) |

## Recon (pre-deploy, UTC ~00:17–00:19)

- Old unit: active/running, MainPID `3963410`, NRestarts=0, ExecMainStatus=0.
- Old health local/public: HTTP 200 `version=2.58.349`.
- Disk: 61G used / 33G avail (66%).
- PG: connected (`SELECT 1 = 1`, server 16.15, db 28,376,087 bytes).
- SQLite baseline: `user_version=64`, `schema_migrations` count/max `53/64`,
  170 tables. Row counts: `action_directives=64`, `obligation_effects=25`,
  `action_directive_events=0`, `shop_orders=85`, `shop_order_events=665`,
  `shop_ledger=0`, `shop_refund_tx_bindings=0`, `shop_votes=46`,
  `shop_vote_ballots=75`, `shop_moderation_pricing_reservations=0`,
  `shop_checkout_sessions=126`, `shop_panel_drafts=199`.

## Fresh pre-deploy backup (required because no new DDL)

- Method: read-only live SQLite `VACUUM INTO` while service ran, staging
  partial under `backups/` then atomic rename, `chown adminbot:adminbot`,
  `chmod 640`.
- Path: `/var/www/admin_bot/backups/pre_deploy_2.58.350_20261215T002355Z.db`
- Size: `11,839,299,584` bytes; owner/mode `adminbot:adminbot 640`
- SHA-256: `be0d5b25a181d483065a2daeb9c6f61a74d539422b82bc40f5b833e92c3e98fb`
- Vacuum duration: `511.39s`; disk after backup: 72G used / 22G avail (78%).
- Read-back verification on the backup (read-only reopen):
  - `PRAGMA integrity_check` = **ok** (339.3s)
  - `PRAGMA user_version` = 64; tables = 170; `schema_migrations` = (53, 64)
  - All 12 tracked row counts matched the pre-deploy baseline exactly.
- Note: first attempt at `2026-12-15T00:19:39Z` hit the 240s operation timeout;
  its partial file was removed and its 1 KiB partial-journal cleaned. The
  retry above completed and was verified.

## Deploy and restart

- Fetch verified remote release ref/tree and ancestry; checkout
  `release/2.58.350-lp-fixes` at exact `960994a0f` preserving untracked paths.
- `tools/release_manifest.py` wrote `.deploy/release.json` (2026-12-15T00:43:36Z).
- One `systemctl restart admin_bot` at `2026-12-15T00:43:47Z` (old PID
  `3963410`). Unit active since `2026-12-15T00:43:57Z`, new MainPID
  `4030434`, `NRestarts=0`, `ExecMainStatus=0`, ActiveState=active,
  SubState=running. Health with version `2.58.350` observed ~17.8s after
  restart command; no migration/DDL ran.

## Post-deploy verification

- Local `/healthz`: HTTP 200 `{"status":"ok","version":"2.58.350"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200
  `{"status":"ok","version":"2.58.350"}`.
- `/api/health`: HTTP 200 `{"status":"ok"}`.
- Web `/web/`: HTTP 200 (1,762,380 bytes), contains `2.58.350`;
  `/web/app.js` HTTP 200 (3,141,644 bytes); `/web/static/app.css` HTTP 200
  (575,420 bytes).
- SQLite: `user_version=64`, `schema_migrations=(53,64)`, 170 tables;
  `SHOP_SCHEMA_VERSION=55`; all 12 post-deploy row counts equal baseline.
- PG: connected, `SELECT 1 = 1`, server 16.15, db bytes 28,376,087.
- journal since restart: startup complete (`[shop] durable service ready |
  migration=53`, bot started, webapp lifespan `pg_available=True`). No
  CRITICAL / `database is locked` / ImportError / unexpected product
  tracebacks. Only ERROR is the pre-existing external IBM Quantum random
  source (`IbmError invalid_instance` for `random.source`), with 15 same
  occurrences before deploy.
- Live SQLite `PRAGMA quick_check` was not run (12 GB DB, >5 min expected);
  full `integrity_check=ok` was verified on the fresh backup, and live
  read-only schema/count queries succeeded.

## Disk audit and cleanup

- Pre-cleanup `manage.py disk audit`: db_backup 1 (11.0 GiB), deploy_backup
  3 (32.9 GiB), total 43.9 GiB; 22G avail.
- Dry-run `manage.py disk cleanup`: 1 candidate only —
  `pre_migration_20261214_181920.db` (`deploy_keep_newest_2`, 11,694,288,896
  bytes).
- `manage.py disk cleanup --apply` at `2026-12-15T00:44:54Z`:
  `deleted=1 bytes_freed=11694288896 (10.9 GiB) skipped=0 errors=0`.
- Post-cleanup audit: deploy_backup 2 (22.0 GiB: `pre_deploy_2.58.350_*` and
  `pre_deploy_2.58.349_*`), db_backup 1 (`local_database_20261215.db`
  preserved). Disk final: 62G used / 33G avail (66%). DB, WAL and SHM
  preserved.

## Deployed smoke (bounded, temp DB, no production writes)

Environment: `ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1`,
`DB_PATH=/tmp/adminbot-deploy-smoke.KOEWRP/smoke.db` (removed after run).

- Version contract + 8 affected module imports: **OK** (`2.58.350`, shop 55).
- `pytest -q -p no:cacheprovider -p no:randomly`:
  - `tests/test_shop_natural_personality_group_2026_12_15.py`
  - `tests/test_shop_price_display_349_01.py`
  - `tests/test_shop_web.py::test_admin_image_chat_scope_save_contract_and_reload`
  - `tests/test_shop_web.py::test_admin_image_pack_fields_and_canonical_price`
  - Result: **23 passed, 1 warning in 9.98s**.
- Time UTC ~00:45.

## Rollback readiness (verified, not executed)

- `f7d736db28d86c7819b1df214b92addfd7b709f7` commit present on host with tree
  `154e945c35fd2454e9987a7980b535cf1f07d484`; remote
  `release/2.58.349-lp-fixes` still points to it.
- Code-only rollback compatible with schema 64 / shop 55; no new DDL in
  2.58.350 and no down-migration required.
- Fresh pre-deploy backup

  (`/var/www/admin_bot/backups/pre_deploy_2.58.350_20261215T002355Z.db`, sha
  `be0d5b25…`) and prior rollback backup
  (`pre_deploy_2.58.349_20261214T213751Z.db`) plus daily backup preserved.
- No 2.58.350-specific retention delta; rollback to 2.58.349 keeps the
  deployed keep=2 deploy-backup pool behavior (2.58.350-only product fixes
  revert; data remains).

## Honest gaps / notes

- Personality live Telegram check in canonical «Тестовая» remains deferred/
  open under `SHOP-NATURAL-PURCHASE-01` (not full DONE, not owner QA).
- Real Telegram/Stars/official client and live LLM checks for the price/
  personality changes were not performed in this deploy; simulation +
  deterministic contract tests cover reviewed behavior.
- Live SQLite `quick_check` not run during deploy window (full backup
  `integrity_check=ok` is the primary integrity proof).
- Earlier 240s VACUUM INTO attempt timed out; retry succeeded and verified.
