# Deploy 2.58.212 — W2b B1 history for sleep/nostalgia (2026-11-17)

Release `e070c229bfdafcc9b07115ad55fba8dde2e8cffb` (content `f7e61eb0`), branch `release/mod-acl-w2b-2.58.212`; base/rollback `9de44231` (2.58.211). Manifest 01:41:31Z; restart 01:41:31Z.

## Backup (fail-closed)
- `/var/www/admin_bot/backups/pre_deploy_258212_20261117T013443Z.db`, 3 794 022 400 B.
- sha256 `811a085f82b3746ecac02f30af2c2a6e564a34723d9d967c288531c0f532e518`.
- `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 tables; `smart_messages` 2 091 154 / max(id) 2 413 382 with delta 0. Read-only `.backup()` via venv python (no sqlite3 CLI on the host).

## Release identity
- Checkout exact `e070c229…`; HEAD==origin; tracked-dirty 0; `APP_VERSION=2.58.212`; backend delta over `9de44231` is 0 files (`services/`, `web/api/`).
- `.deploy/release.json`: deployed_sha `e070c229…`, version 2.58.212, previous_sha `9de44231…`, previous_version 2.58.211, release_branch, dirty_tracked=false, effect=deploy.
- Identity `verified_deployed` with the real process start and MainPID 1580437: deployed=checkout=`e070c229…`, dirty=false, conflict=[], previous_sha correct, runtime/manifest consistent. The collector leaves `branch=null` although git HEAD is the symbolic release ref; cosmetic, not a mismatch.

## Postdeploy
- local and public `https://admin-bot.duckdns.org/healthz`: 200 `{"status":"ok","version":"2.58.212"}`.
- SQLite `user_version=47`, `schema_migrations` 12..47 (36), `pending=[]`, 130 tables.
- unit active, MainPID 1580437, `NRestarts=0`; journal 349 lines after restart, 0 ERROR/CRITICAL/Traceback.
- Settings/profiles/prompts/activations/param_permissions/chat_lore_history counts unchanged from the 2.58.211 baseline, all max(updated_at/created_at) older than the deploy, and PG hot 180/360 plus the manual prompt `rev:d31300ef35a0` unchanged. M4A/W2a/M2.1 rows read successfully.
- Honest note: the first pre/post digest pass read SQLite (where these PG tables do not exist) and returned errors, not proof of change; there was no pre-deploy PG digest. Immutability is supported by identical counts, pre-deploy timestamps and pre=post hot values.

## Disk retention
- Before: deploy_backup 3 / 11 295 375 360 B; fresh daily `local_database_20261117.db`.
- `cleanup --apply`: deleted 1, freed 3 739 394 048 B (3.5 GiB), errors 0 — obsolete `pre_deploy_258210` plus sidecars removed; keep=2 (`pre_deploy_258212`, `pre_deploy_258211`).
- live DB 3 794 038 784 + WAL 304 912 + SHM 32 768 intact; daily/facts untouched; free 70 418 628 608 B ≈ 65.6 GiB.

## W2b deployed-byte checks
- Served `app.js?v=2.58.212` 2 379 301 B, sha256 `afec7538…0cadd0`, byte-identical to the checkout; index and CSS match after version substitution (17 and 2 replacements).
- Markers: `HISTORY_SOURCES` ×3, `historyMeta` ×6, `moduleFreshness` ×5, dream/nostalgia strings, `data-module-history` ×12, `.module-history` ×9; no version placeholder.
- `tools/ui_mod_acl_m4_catalog_e2e.py`: rc 0, failures [], 5 viewports × 63 flows, 0 pageerrors. W2b: sleep Overview 5 events/1 block/1 chips row/0 duplicates; history 6 rows with 12/14/12 px and active refresh; filter error → 1 row; chat switch resets filter (1→4); single-event state; loading seen/held; one fetch before=1/after=1; empty deep link → bare `#/modules/nostalgia` without a loop; denied/503/available:false → no history tab with one honest Overview block; 390 and 320 no horizontal overflow; 21 cards, 5 groups, 4/3/2/1/1.
- `MOD_ACL_M4A_SHOTS` pointed to a temporary directory which was deleted after the run; no production temp files remained. The deployed e2e report itself was ephemeral; the predeploy report and tests are in the release evidence.

## Honest gaps
- Browser Use was not run: `BU_CDP_URL` unset and `127.0.0.1:9222` unreachable; the browser check came from Playwright e2e.
- The e2e uses `/api` mocks; live permissions/403, a real 503 source and a TMA session were not tested (W3).
- No user settings or flags were changed and no messages were published.

## Rollback
Not required: health/version/schema/identity/served bytes are green. Target `9de44231` (2.58.211), schema 47, DDL 0; `pre_deploy_258212` retained. An earlier aborted run (no sqlite3 CLI) did not change production: no backup, checkout or restart occurred.
