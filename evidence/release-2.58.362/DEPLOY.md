# Controlled production deployment — 2.58.362 combined release

**Status:** DEPLOYED and verified on production `192.255.209.205:/var/www/admin_bot` (unit `admin_bot`, single worker PID `1016334`). Task `RELEASE-2.58.362-INTEGRATION-01` (`READY_TO_SHIP`).

- **Deployed candidate:** `629d9cee7c7e5437e51b04db77bc4908529c3879` on branch `fix/2.58.362-release` (version `2.58.362`, tree `2b83fbc4d3f1c6f9d945a1bede64a49ef094a664`); exact origin ref verified on host and after deployment.
- **Previous production / rollback target:** `756de6e6d2ecd4ec563a7a59daebd6d0e62e9973` (`fix/2.58.361-shop-integration`, version `2.58.361`, tree `87ae1b36d49d9e4f860d9e71b96e468e3e79c5a8`); `756de6e6` is an ancestor of `629d9cee` (host and local checks passed). Candidate changes 73 non-evidence files relative to previous production; no new DDL and no prompt/Law14 changes.
- **Scope of this record:** delivery identity, health, logs, schema/prompt/state preservation, backup/disk and rollback readiness. Product/visual acceptance remains the independent evidence on `629d9cee`; this deployment was not a new product-acceptance pass and ran no production user-flow, Telegram-mutating, Stars/payment or full test suite.

## Pre-deploy recon (UTC 13:40:32–13:40:50)

- Old unit: `active/running`, MainPID `787413`, `NRestarts=0`, `ExecMainStatus=0`, `User=adminbot`, ActiveEnter `2026-12-16 23:46:34 UTC`.
- Old identity: HEAD `756de6e6…`, branch `fix/2.58.361-shop-integration`, tree `87ae1b36…`; manifest `2.58.361` @ `756de6e6…`, previous `a3c7e764…`/`2.58.360`.
- Old health: local and public `/healthz` HTTP 200 `{"status":"ok","version":"2.58.361"}`.
- Disk: `/dev/vda1` 34,186,648 KiB used / 63,638,036 KiB avail (35%).
- PostgreSQL: `SELECT 1 = 1`, server `16.15`, database bytes `30,473,239`.
- SQLite prestate captured read-only (`deploy_checks/prestate.json`): global `PRAGMA user_version=65`, `schema_migrations` count/max `54/65`, 170 tables; shop schema const `56`, votes schema const `55`; `mca_incidents` 23 columns; `shop_runtime_cursors` present; `tg_chat_membership` 86 rows.
- Prompts prestate: `FACTORY_SET_SHA256_12=1ade908a92cc`, `factory_set_fingerprint()=1ade908a92cc`, `seal_integrity()=={}`.
- Counts: `action_directives=66` (active `2`), `shop_orders=87`, `shop_votes=47`, `shop_vote_ballots=98`. Active obligations include `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` (`moderation_deferred`, `capability=ban`, `indefinite=true`, chat `-1002661910336`, target `479167456`/`@ghostsofm3`, `generation=3`, `run_count=2`, `event_counter=2`, `deferred_reason=reconciled_applied_guard`) and `md1_ad2ae9983f7149b297e58c0546b905aa` (`shop_personality`).
- Pre-existing verified backup snapshot present: `backups/local_database_current.db.zst` (SQLite→zstd), size `2,440,583,900`, mode `644 adminbot:adminbot`, manifest status `verified`, `integrity_check=ok`, `sha256=e1791d6a…`, `uncompressed_bytes=13,217,275,904`, `uncompressed_sha256=ee884f5a…`, created `2026-12-17T00:11:57Z`.
- Tracked worktree clean; pre-existing untracked `.cache/`, `Advanced`, `App`, `Apps` preserved.

## Deploy transaction (UTC 13:41:47–13:42:21)

- Pre-check matched previous HEAD/tree/health; `git fetch origin fix/2.58.362-release` returned exact `629d9cee…`; ancestry from `756de6e6…` verified before stop.
- Clean stop `13:41:48Z` → `MainPID=0`, `NRestarts=0`, `ActiveState=inactive`, `SubState=dead`, no `bot.py` process.
- Checkout `fix/2.58.362-release` at exact `629d9cee…` `13:42:00Z`; HEAD/branch/tree exact; tracked diff count `0`; `APP_VERSION=2.58.362`; pre-existing untracked files preserved.
- `.deploy/release.json` written via `tools/release_manifest.py --deployer orchestrator` at `2026-12-17T13:42:01.129444Z`: sha `629d9cee…`, version `2.58.362`, branch `fix/2.58.362-release`, previous `756de6e6…`/`2.58.361`, `effect=deploy`, `dirty_tracked=false`; owner restored `644 adminbot:adminbot`.
- Backup policy applied with `manage.py backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes --json`: `created=false`, `reused=true`, reason `code_only_release_reused_verified_snapshot`, classification `code-only`, `may_create_new_snapshot=false`, `reuse_existing_only=true`. Snapshot bytes/sha unchanged; manifest updated (`purposes=["daily","deploy"]`, `last_reused_at=2026-12-17T13:42:12.031689Z`). Exactly one full DB copy remains; no DB restore or production data/settings/prices mutation.
- Exactly one `systemctl restart admin_bot` at `13:42:12Z`; local health ready `2.58.362` at `13:42:21Z`.
- Unit after deploy: `active/running`, MainPID `1016334`, `NRestarts=0`, `ExecMainStatus=0`, `User=adminbot`, ActiveEnter `2026-12-17 13:42:12 UTC`; single `bot.py` worker PID `1016334`.

## Post-deploy verification (UTC 13:42:40–13:44:44)

- Local `/healthz`: HTTP 200 `{"status":"ok","version":"2.58.362"}`; public `https://admin-bot.duckdns.org/healthz`: HTTP 200 `{"status":"ok","version":"2.58.362"}` (checked `13:43:10Z`, `13:44:23Z`, `13:44:44Z`); local `/api/health`: HTTP 200 `{"status":"ok"}`.
- HTTP pages (local and public, both HTTP 200): `/web/` and `/web/index.html` 1,840,993 bytes, contain version `2.58.362` (hash `3bf08814…`; served template substitutes `__APP_VERSION__` placeholders); `/web/app.js` 3,254,644 bytes SHA-256 `7774b0dd8abef282408a5cd790cd3cc8c94d79fb45c1dbcc630af5f664be8de0` (matches deployed file); `/web/static/app.css` 594,363 bytes SHA-256 `14cf3a7b072d9eb346a4fa194e211102a6b9d643607f29fafc6098385f7cb151` (matches deployed file); `/static/app.css` is served with the two version placeholders substituted (`5cf90de7…`, 594,349 bytes, `2.58.362`).
- Deployed tracked tree equals `2b83fbc4…`; tracked status clean; untracked `.cache/`, `Advanced`, `App`, `Apps` preserved. All 73 changed non-evidence files between `756de6e6..629d9cee` match local candidate SHA-256 exactly (`missing=[]`, `extra=[]`, `mismatch=[]`, `deploy_checks/sha256-compare.json`).
- State preservation (`prestate.json` vs `poststate.json`, `state-preservation.json`): every captured field identical (`differing_keys=[]`, `all_checks_unchanged=true`), including schema `65/56/55`, prompts `1ade908a92cc` / seal `{}`, counts `directives=66` (active `2`), `orders=87`, `votes=47`, `ballots=98`, both active obligations, related order `ad403a76…` and vote `235506ab…`, obligation effects and financial/status distributions.
- PostgreSQL post-deploy: connected, `SELECT 1 = 1`, server `16.15`, database bytes `30,473,239`.
- Startup migration logs: `migrations: start | current user_version=65 | pending=[]`, `migrations: complete`, `[shop] durable service ready | migration=53`, `Bot started`, `Start polling`, `[webapp] lifespan started | pg_available=True`; no DDL/migration executed.
- Log review (`startup-logs.txt`, `log-analysis.txt`, since `13:42:12Z`): single known pre-existing external IBM Quantum `random.source` `IbmError invalid_instance` failure block (1 ERROR line; 3 Traceback header lines from the same failure; 5 `IbmError` lines), same class present before deploy (5 matching lines in prior 24 h, last `2026-12-17T00:02:09Z`). Non-IBM ERROR lines `0`; forbidden patterns (`database is locked`, `OperationalError`, `SyncGateEventLoopBlockedError`, `WriteGate`, `ImportError`, `CRITICAL`) `0`. Startup warnings are known model-route APINet `embedding_only_endpoint` (3), `smart_archive` FTS-only superseded (1), external random/vision probe notices and slow-sweep timing warnings under startup load.
- Final unit still active/running, single PID `1016334`, `NRestarts=0`.

## Backup, disk and hygiene

- `manage.py backup status --verify --json`: `current_filename=local_database_current.db.zst`, `current_verified=true`, `legacy_count=0`, one full copy, sha `e1791d6a…`, `integrity_check=ok`, `roundtrip=sha256_matched`.
- `manage.py disk audit`: `db_backup` 1 (2,440,583,900 bytes), `facts_export` 1 (12.7 MB), `jsonl_retention` 5, `other` 22, total `2,453,617,694` bytes.
- `manage.py disk cleanup` dry-run candidates `0`; `--apply` `deleted=0 bytes_freed=0 skipped=0 errors=0`. No destructive cleanup beyond existing retention.
- Disk after deploy: 34,236,768 KiB used / 63,587,916 KiB avail (35%).
- No deployment staging/temp leftovers on host; local temp files removed. SSH used bounded sequential sessions only.

## Rollback readiness (verified, not executed)

- Immediate rollback target: `756de6e6d2ecd4ec563a7a59daebd6d0e62e9973` (2.58.361) present on host with tree `87ae1b36…`; `756de6e6` is ancestor of deployed HEAD. Code-only rollback is schema-safe because schema/prompts are unchanged (global 65, shop 56, votes 55, factory `1ade908a92cc`, seal `{}`); no down-migration needed.
- Verified snapshot `backups/local_database_current.db.zst` (sha `e1791d6a…`) plus manifest remain intact. **Do not restore DB over accepted votes/orders/obligations**; use clean-stop code rollback/forward-fix to preserve state.
- Procedure if needed: `systemctl stop admin_bot`, checkout `fix/2.58.361-shop-integration` at `756de6e6…`, write manifest with `--effect rollback`, `systemctl start admin_bot`, verify health `2.58.361` and state.

## Honest notes / gaps

- Known pre-existing IBM Quantum `random.source` external error continues to appear in production logs; it is not introduced by 2.58.362 and was present before deploy.
- Code-only backup policy reused the existing verified compressed snapshot; no new snapshot was created or required (schema-compatible code-only release).
- No production user-flow, Telegram mutating call, Stars/payment or full suite was run during deployment; candidate product/visual acceptance remains on `629d9cee`.

## Artifacts

- `evidence/release-2.58.362/deploy_checks/preflight.txt`, `prestate.json`, `capture_state.py`
- `evidence/release-2.58.362/deploy_checks/deploy-transcript.txt`, `deploy-transcript.err`
- `evidence/release-2.58.362/deploy_checks/postflight.txt`, `poststate.json`, `state-preservation.json`, `http-checks.txt`
- `evidence/release-2.58.362/deploy_checks/candidate-sha256.txt`, `deployed-sha256.txt`, `sha256-compare.json`
- `evidence/release-2.58.362/deploy_checks/startup-logs.txt`, `log-analysis.txt`, `disk-and-backup.txt`
- `SHA256SUMS`
