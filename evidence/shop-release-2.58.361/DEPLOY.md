# Controlled production deployment — 2.58.361 combined shop release

**Status:** DEPLOYED and verified on production `192.255.209.205:/var/www/admin_bot` (unit `admin_bot`, single worker PID `787413`).

- **Scope:** combined release for `SHOP-CONFIG-SIMPLIFICATION-01` + `SHOP-UX-COPY-CORRECTION-01`.
- **Approved candidate:** `756de6e6d2ecd4ec563a7a59daebd6d0e62e9973` (`fix/2.58.361-shop-integration`, version `2.58.361`, tree `87ae1b36d49d9e4f860d9e71b96e468e3e79c5a8`); product code tree identical to `b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df` (`git diff -- . ':(exclude)evidence'` empty; final commit adds evidence/docs only).
- **Previous production:** `a3c7e7641ddd110d395b39735b710d465ee09b4e` (`fix/2.58.360-moderation-authority-priority`, version `2.58.360`, tree `9e8f0ae5dc8ed902a883cf1edf52564dcee98957`); ancestor check passed.
- **Rollback baseline:** `f3e2fc6d58eb4196cd4d00b29619bc3d44ff1bf1` (2.58.359), code-only forward-fix only per owner directive; never restore DB over accepted votes/orders/obligations.
- **Review:** independent final Reviewer `READY_TO_SHIP` + `visual_review ACCEPT` on all 5 scopes on this candidate; acceptance evidence remains `evidence/shop-release-2.58.361/README.md` / `TESTS.md`. This deployment record verifies delivery identity and state, not a new product acceptance pass.

## Deployed identity and checks

- Release manifest `.deploy/release.json`: `2.58.361` @ `756de6e6d2ecd4ec563a7a59daebd6d0e62e9973`, branch `fix/2.58.361-shop-integration`, previous `2.58.360`/`a3c7e7641`, `dirty_tracked=false`, deployed at `2026-12-16T23:46:08.762355Z`.
- Clean stop `23:46:06Z` (`inactive/dead`, `MainPID=0`, no `bot.py` process); fetch exact origin tip `756de6e6d2ecd4ec563a7a59daebd6d0e62e9973` and checkout `fix/2.58.361-shop-integration` at `23:46:08Z`; manifest written `23:46:08Z`; service start `23:46:34Z`; health ready `2.58.361` at `23:46:52Z`.
- Local `/healthz` HTTP 200 `{"status":"ok","version":"2.58.361"}`; public `https://admin-bot.duckdns.org/healthz` HTTP 200 `{"status":"ok","version":"2.58.361"}` (checked `23:47:46Z` and `23:49:28Z`; local poll `200 200 200` at `23:49:27Z`).
- systemd `active/running`, `MainPID=787413`, `NRestarts=0`, `ExecMainStatus=0`, `User=adminbot`, `ActiveEnterTimestamp=Wed 2026-12-16 23:46:34 UTC`; single `bot.py` worker PID `787413`.
- Tracked status clean (`TRACKED_DIFF_COUNT=0`); pre-existing untracked `.cache/`, `Advanced`, `App`, `Apps` preserved.
- All 75 changed non-evidence files (`a3c7e7641..756de6e6d`, excluding `evidence/`) have deployed SHA-256 matching the local candidate worktree (`MISMATCH=[]`). Deployed tree hash matches candidate `87ae1b36d49d9e4f860d9e71b96e468e3e79c5a8`.
- Immediate read-only HTTP checks: `/healthz`, `/web/`, `/web/index.html`, `/web/app.js`, `/static/app.css` all HTTP 200; served `/web/app.js` SHA-256 `a38a519fe4dd8958476947c01d8074f62c25c209f9a83e82e49a81e232a919bf` matches deployed `web/app.js` file.
- Schema unchanged (`prestate.json` == `poststate.json` schema): global `PRAGMA user_version=65`, `schema_migrations` count 54 / max 65, shop schema const `56`, votes schema const `55`, `mca_incidents` 23 columns, `shop_runtime_cursors` present, `tg_chat_membership` rows 86.
- Prompt identity unchanged: `FACTORY_SET_SHA256_12=1ade908a92cc`, `factory_set_fingerprint()=1ade908a92cc`, `seal_integrity()=={}`.
- Startup logs `23:46:34–23:47:32Z`: 204 lines, INFO 199 / WARNING 4 / ERROR 0; `migrations: start | current user_version=65 | pending=[]`, `migrations: complete`, `[shop] durable service ready | migration=53`, `Bot started`, `Start polling`; no `Traceback`, `database is locked`, `OperationalError`, `SyncGateEventLoopBlockedError`, or `WriteGate`. The 4 warnings are the known startup model-route validation warnings (3× APINet `embedding_only_endpoint`) and `smart_archive` FTS-only superseded notice. Final check `23:49:31Z`: INFO 333 / WARNING 4 / ERROR 0 / Traceback 0, still single PID `787413`, `NRestarts=0`.

## State preservation

- Prestate captured `23:44:55Z` (2.58.360) and poststate `23:47:32Z` (2.58.361): schema, prompts, counts, order status/financial distribution, vote state distribution, obligation effects, active directives, and related order/vote rows all identical (`deploy_checks/state-preservation.json`, `all_checks_unchanged=true`).
- Counts unchanged: `votes=47`, `orders=87`, ballots=98, directives total=66 / active=2; no new order/vote/payment created.
- Active moderation obligation `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` remains active: `kind=moderation_deferred`, `capability=ban`, `indefinite=true`, chat `-1002661910336`, target `479167456` (`@ghostsofm3`), `generation=3`, `run_count=2`, `event_counter=2`, `deferred_reason=reconciled_applied_guard`; the second active directive `md1_ad2ae9983f7149b297e58c0546b905aa` (`shop_personality`) also unchanged.
- Related order `ad403a76eb6b7b47a2e2425df4504098` remains `delivered` / `admin_bypass`, version 9; related vote `235506abaff844579b648dc51417decb` remains `executed` (`reconciled:ban:479167456`, policy hash `sha256:053079b2…`, `result_json` effect state applied, `deferred_applied_at=1797442113`).
- Extended read-only comparison (`deploy_checks/state-preservation-extended.json`) confirms the full related vote/order/moderation-directive projection matches the pre-2.58.361 production baseline (2.58.360 poststate from `630362a8b`). No DB manual mutation or production user-state test was performed.

## Backup, disk and hygiene

- Code-only release policy applied: `manage.py backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes --json` returned `created=false`, `reused=true`, `reason=code_only_release_reused_verified_snapshot`, decision `classification=code-only`, `requires_fresh_snapshot=false`, `may_create_new_snapshot=false`, `reuse_existing_only=true`.
- Single verified snapshot `backups/local_database_current.db` unchanged: `13,093,765,120` bytes, mode `640 adminbot:adminbot`, mtime `2026-12-16 14:20:32.800538263 +0000`, SHA-256 `6a1d77de0b29d0445a09a7d44150ab40ebae0152a83fcfb6bc4ce379667b682f`; exactly one full DB copy remains. Manifest `last_reused_at=2026-12-16T23:46:34.233931Z`, mode/owner `644 adminbot:adminbot`; `.deploy/release.json` also `644 adminbot:adminbot`.
- `manage.py disk audit`: `db_backup count=1 bytes=13093765120`, `facts_export 1`, `jsonl_retention 5`, `other 22`, total `13106641574`; `disk cleanup` dry-run candidates `0`; `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- Root filesystem at `23:49:27Z`: `/dev/vda1` `103083636` blocks, used `44193272`, available `53631412` KiB (~51.2 GiB), 46% used.
- No deployment staging/temp leftovers created. The leftovers scan matched only pre-existing unrelated `/root/vmq_probe.py` and `/tmp/dep258208_boot_*` files, which were not touched.

## Rollback notes and limitations

- Immediate code rollback target after clean stop/quiesce: previous production `a3c7e7641ddd110d395b39735b710d465ee09b4e` (2.58.360); owner-specified rollback baseline remains `f3e2fc6d58eb4196cd4d00b29619bc3d44ff1bf1` (2.58.359). Schema/prompts are unchanged (65/56/55, factory `1ade908a92cc`, seal `{}`), so code-only rollback is schema-safe; do **not** restore DB over accepted votes/orders/obligations — forward-fix state only.
- No production user-flow, Telegram mutating call, Stars/payment, or full test suite was run during deployment. Candidate product/visual acceptance remains the independent acceptance evidence on `756de6e6d`; deployment checks cover delivered code identity, health, logs, schema/prompt pins, durable state preservation, backup/disk, and rollback readiness.

## Artifacts

- `deploy_checks/preflight.txt`, `deploy-transcript.txt`, `deploy-transcript.err`, `postflight.txt`, `final-check.txt`
- `deploy_checks/prestate.json`, `poststate.json`, `poststate_extended.json`, `state-preservation.json`, `state-preservation-extended.json`
- `deploy_checks/disk-and-backup.txt`
- `SHA256SUMS`
