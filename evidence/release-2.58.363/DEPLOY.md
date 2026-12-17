# Controlled production deployment — 2.58.363 direct-chat social release

**Status:** DEPLOYED and verified on production `192.255.209.205:/var/www/admin_bot` (unit `admin_bot`, single worker PID `1056111`). Task `RELEASE-2.58.363-DIRECT-CHAT-01` (`READY_TO_SHIP`).

- **Deployed candidate:** `f88f071d60124adeb3bd70880b8c5fa6dbcda63c` on branch `fix/2.58.363-direct-chat-release` (version `2.58.363`, tree `2bf274103eec68b439cfd29d3caf2b3fa4b9fac6`); exact origin ref verified on host and after deployment.
- **Previous production / rollback target:** `629d9cee7c7e5437e51b04db77bc4908529c3879` (`fix/2.58.362-release`, version `2.58.362`, tree `2b83fbc4d3f1c6f9d945a1bede64a49ef094a664`); `629d9cee` is an ancestor of `f88f071d` (host and local checks passed). Candidate changes 30 non-evidence files relative to previous production; no new DDL and no prompt/Law14 changes.
- **Scope of this record:** delivery identity, health, logs, schema/prompt/state preservation, backup/disk and rollback readiness. Product/visual acceptance remains the independent evidence on `f88f071d`; this deployment ran no production user-flow, Telegram-mutating, Stars/payment or full test suite.

## Pre-deploy recon (UTC 15:41:58–15:42:02)

- Old unit: `active/running`, MainPID `1016334`, `NRestarts=0`, `ExecMainStatus=0`, `User=adminbot`, ActiveEnter `2026-12-17 13:42:12 UTC`.
- Old identity: HEAD `629d9cee…`, branch `fix/2.58.362-release`, tree `2b83fbc4…`; manifest `2.58.362` @ `629d9cee…`, previous `756de6e6…`/`2.58.361`.
- Old health: local and public `/healthz` HTTP 200 `{"status":"ok","version":"2.58.362"}`.
- Disk: `/dev/vda1` 34,233,312 KiB used / 63,591,372 KiB avail (35%).
- PostgreSQL: connected, `SELECT 1 = 1`, server `16.15`, database bytes `30,653,463`.
- SQLite prestate captured read-only (`deploy_checks/prestate.json`): global `PRAGMA user_version=65`, `schema_migrations` count/max `54/65`, 170 tables; shop schema const `56`, votes schema const `55`; `mca_incidents` 23 columns; `shop_runtime_cursors` present; `tg_chat_membership` 86 rows.
- Prompts prestate: `FACTORY_SET_SHA256_12=1ade908a92cc`, `factory_set_fingerprint()=1ade908a92cc`, `seal_integrity()=={}`.
- Counts: `action_directives=66` (active `2`), `shop_orders=87`, `shop_votes=47`, `shop_vote_ballots=98`. Active obligations include `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` (`moderation_deferred`, `capability=ban`, `indefinite=true`, chat `-1002661910336`, target `479167456`/`@ghostsofm3`, `generation=3`, `run_count=2`, `event_counter=2`, `deferred_reason=reconciled_applied_guard`) and `md1_ad2ae9983f7149b297e58c0546b905aa` (`shop_personality`).
- Pre-existing verified backup snapshot present: `backups/local_database_current.db.zst` (SQLite→zstd), size `2,440,583,900`, mode `644 adminbot:adminbot`, manifest status `verified`, `integrity_check=ok`, `sha256=e1791d6a…`, `uncompressed_bytes=13,217,275,904`, `uncompressed_sha256=ee884f5a…`, created `2026-12-17T00:11:57Z`.
- Tracked worktree clean; pre-existing untracked `.cache/`, `Advanced`, `App`, `Apps` preserved.

## Deploy transaction (UTC 15:42:26–15:43:18)

- Pre-check matched previous HEAD/tree/health; `git fetch origin fix/2.58.363-direct-chat-release` returned exact `f88f071d…`; ancestry from `629d9cee…` verified before stop.
- Clean stop `15:42:27Z` → `MainPID=0`, `NRestarts=0`, `ActiveState=inactive`, `SubState=dead`, no `bot.py` process.
- Checkout `fix/2.58.363-direct-chat-release` at exact `f88f071d…` `15:42:32Z`; HEAD/branch/tree exact; tracked diff count `0`; `APP_VERSION=2.58.363`; pre-existing untracked files preserved.
- `.deploy/release.json` written via `tools/release_manifest.py --deployer orchestrator` at `2026-12-17T15:42:32.671838Z`: sha `f88f071d…`, version `2.58.363`, branch `fix/2.58.363-direct-chat-release`, previous `629d9cee…`/`2.58.362`, `effect=deploy`, `dirty_tracked=false`; owner restored `644 adminbot:adminbot`.
- Backup policy applied with `manage.py backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes --json`: `created=false`, `reused=true`, reason `code_only_release_reused_verified_snapshot`, classification `code-only`, `may_create_new_snapshot=false`, `reuse_existing_only=true`. Snapshot bytes/sha unchanged; manifest updated (`purposes=["daily","deploy"]`, `last_reused_at=2026-12-17T15:42:43.949667Z`). Exactly one full DB copy remains; no DB restore or production data/settings/prices mutation.
- Exactly one `systemctl restart admin_bot` at `15:42:43Z`; local health ready `2.58.363` at `15:43:18Z` (~35 s startup; unit active/running).
- Unit after deploy: `active/running`, MainPID `1056111`, `NRestarts=0`, `ExecMainStatus=0`, `User=adminbot`, ActiveEnter `2026-12-17 15:42:43 UTC`; single `bot.py` worker PID `1056111`.

## Post-deploy verification (UTC 15:43:47–15:44:48)

- Local `/healthz`: HTTP 200 `{"status":"ok","version":"2.58.363"}`; public `https://admin-bot.duckdns.org/healthz`: HTTP 200 `{"status":"ok","version":"2.58.363"}` (checked `15:43:56Z`, `15:44:45Z`); local `/api/health`: HTTP 200 `{"status":"ok"}`.
- HTTP pages (local and public, both HTTP 200): `/web/` and `/web/index.html` 1,840,993 bytes, contain version `2.58.363` (hash `c368724d…`; served template substitutes `__APP_VERSION__` placeholders); `/web/app.js` 3,254,644 bytes SHA-256 `7774b0dd8abef282408a5cd790cd3cc8c94d79fb45c1dbcc630af5f664be8de0` (matches deployed file); `/web/static/app.css` 594,363 bytes SHA-256 `14cf3a7b072d9eb346a4fa194e211102a6b9d643607f29fafc6098385f7cb151` (matches deployed file); `/static/app.css` served with the two version placeholders substituted (`5f965f88…`, 594,349 bytes, `2.58.363`).
- Deployed tracked tree equals `2bf27410…`; tracked status clean; untracked `.cache/`, `Advanced`, `App`, `Apps` preserved. All 30 changed non-evidence files between `629d9cee..f88f071d` match local candidate SHA-256 exactly (`missing=[]`, `extra=[]`, `mismatch=[]`, `deploy_checks/sha256-compare.json`).
- State preservation (`prestate.json` vs `poststate.json`, `state-preservation.json`): every captured field identical (`differing_keys=[]`, `all_checks_unchanged=true`), including schema `65/56/55`, prompts `1ade908a92cc` / seal `{}`, counts `directives=66` (active `2`), `orders=87`, `votes=47`, `ballots=98`, both active obligations, related order `ad403a76…` and vote `235506ab…`, obligation effects and financial/status distributions.
- PostgreSQL post-deploy: connected, `SELECT 1 = 1`, server `16.15`, database bytes `30,653,463`.
- Startup migration logs: `migrations: start | current user_version=65 | pending=[]`, `migrations: complete`, `[shop] durable service ready | migration=53`, `Bot started`, `Start polling`, `[webapp] lifespan started | pg_available=True`; no DDL/migration executed.
- Log review (`startup-logs.txt`, `log-analysis.txt`, since `15:42:43Z`): known pre-existing external IBM Quantum `random.source` `IbmError invalid_instance` failure block (1 ERROR line; 3 Traceback header lines from the same failure; 5 `IbmError` lines; same class present before deploy, 10 matching lines in prior 24 h). One further ERROR-level telemetry event at `15:44:15Z`: `mca_event=INCIDENT` (`outcome=success`, `stage=takeover`, `reason_code=incident_opened`, entity `inc_2b1a527a79ba46a5b5425904be1e672b`) paired with `WATCHDOG_TAKEOVER` (`takeover_recovered`, `status=recovered`, `attempt=1`, stale job `9c74cb52ec12453bb43ec88bebf54d39`, `kind=experience.review`, `reason=worker_lost`, `recovered=1 failed=0`). This is routine watchdog recovery of a pre-restart stale job after the clean stop/restart, not a release failure; incident opened by watchdog telemetry. All other non-IBM ERROR lines: `0`. Forbidden patterns (`database is locked`, `OperationalError`, `SyncGateEventLoopBlockedError`, `WriteGate`, `ImportError`, `CRITICAL`) `0`. Warnings are known APINet `embedding_only_endpoint` route notices (3), `smart_archive` FTS-only superseded (1), external IBM/random/vision probe notices.
- Final unit still active/running, single PID `1056111`, `NRestarts=0`.

## Backup, disk and hygiene

- `manage.py backup status --verify --json`: `current_filename=local_database_current.db.zst`, `current_verified=true`, `legacy_count=0`, one full copy, sha `e1791d6a…`, `integrity_check=ok`, `roundtrip=sha256_matched`.
- `manage.py disk audit`: `db_backup` 1 (2,440,583,900 bytes), `facts_export` 1 (12.7 MB), `jsonl_retention` 5, `other` 22, total `2,453,617,694` bytes.
- `manage.py disk cleanup` dry-run candidates `0`; `--apply` `deleted=0 bytes_freed=0 skipped=0 errors=0`. No destructive cleanup beyond existing retention.
- Disk after deploy: 34,249,120 KiB used / 63,575,564 KiB avail (36%).
- No deployment staging/temp leftovers on host; local temp files removed. SSH used bounded sequential sessions only.

## Rollback readiness (verified, not executed)

- Immediate rollback target: `629d9cee7c7e5437e51b04db77bc4908529c3879` (2.58.362) present on host with tree `2b83fbc4…`; `629d9cee` is ancestor of deployed HEAD. Code-only rollback is schema-safe because schema/prompts are unchanged (global 65, shop 56, votes 55, factory `1ade908a92cc`, seal `{}`); no down-migration needed.
- Verified snapshot `backups/local_database_current.db.zst` (sha `e1791d6a…`) plus manifest remain intact. **Do not restore DB over accepted votes/orders/obligations**; use clean-stop code rollback/forward-fix to preserve state.
- Procedure if needed: `systemctl stop admin_bot`, checkout `fix/2.58.362-release` at `629d9cee…`, write manifest with `--effect rollback`, `systemctl start admin_bot`, verify health `2.58.362` and state.

## Honest notes / gaps

- Known pre-existing IBM Quantum `random.source` external error continues to appear; it was present before deploy (10 matching lines in prior 24 h).
- One expected post-restart watchdog recovery incident was recorded at ERROR telemetry level (`WATCHDOG_TAKEOVER`/`INCIDENT` for stale `experience.review` job, recovered successfully, no failed takeover); it is not a release failure and no production state was manually modified.
- Code-only backup policy reused the existing verified compressed snapshot; no new snapshot was created or required (schema-compatible code-only release).
- Health readiness took ~35 s after restart (previous ~9 s); service came up active/running with `NRestarts=0` and no migration/lock/import error.
- No production user-flow, Telegram mutating call, Stars/payment or full suite was run during deployment; candidate product/visual acceptance remains on `f88f071d`.

## Artifacts

- `evidence/release-2.58.363/deploy_checks/preflight.txt`, `prestate.json`, `capture_state.py`
- `evidence/release-2.58.363/deploy_checks/deploy-transcript.txt`, `deploy-transcript.err`
- `evidence/release-2.58.363/deploy_checks/postflight.txt`, `poststate.json`, `state-preservation.json`, `http-checks.txt`
- `evidence/release-2.58.363/deploy_checks/candidate-sha256.txt`, `deployed-sha256.txt`, `sha256-compare.json`
- `evidence/release-2.58.363/deploy_checks/startup-logs.txt`, `log-analysis.txt`, `disk-and-backup.txt`
- `SHA256SUMS`
