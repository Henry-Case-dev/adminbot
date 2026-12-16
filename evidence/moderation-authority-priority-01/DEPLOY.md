# Controlled production deployment — 2.58.360 Moderation authority priority

**Status:** DEPLOYED and verified on production `192.255.209.205:/var/www/admin_bot` (unit `admin_bot`, single worker PID `744452`).

- **Task:** `MODERATION-AUTHORITY-PRIORITY-01`.
- **Approved candidate:** `a3c7e7641ddd110d395b39735b710d465ee09b4e` (`fix/2.58.360-moderation-authority-priority`, code commit `292763176de8c46fd8eff561540d4bcbfd02c75c`, version `2.58.360`, tree `9e8f0ae5dc8ed902a883cf1edf52564dcee98957`).
- **Previous production:** `f3e2fc6d58eb4196cd4d00b29619bc3d44ff1bf1` (`fix/2.58.359-context-overflow-moderation`, version `2.58.359`, tree `cf050206c2ccd38856115f24c1db5074febbb430`); ancestor check passed.
- **Review:** independent Reviewer `READY_TO_SHIP` + `visual_review ACCEPT` on `a3c7e7641`; evidence `evidence/moderation-authority-priority-01/`.

## Deployed identity and checks

- Release manifest `.deploy/release.json`: `2.58.360` @ `a3c7e7641`, previous `2.58.359`/`f3e2fc6d5`, `dirty_tracked=false`, deployed at `2026-12-16T21:03:55Z`.
- Clean stop `21:03:53Z`; checkout/fetch exact candidate `21:03:54Z`; service start `21:04:07Z`; health ready `2.58.360` at `21:04:29Z`.
- Local/public `/healthz` both HTTP 200 `{"status":"ok","version":"2.58.360"}`; systemd `active/running`, `MainPID=744452`, `NRestarts=0`, `ExecMainStatus=0`; one `bot.py` worker.
- Tracked status clean; pre-existing untracked `.cache/`, `Advanced`, `App`, `Apps` preserved; UI label «Приоритет над администраторами» present in deployed `web/index.html`.
- Changed deployed files SHA-256 match the approved candidate for all 10 checked source/doc files.
- Schema unchanged: global `user_version=65`, `schema_migrations` 54/max 65, shop `56`, votes `55`, `mca_incidents` 23 columns, `shop_runtime_cursors` present, membership rows 86.
- Prompt identity unchanged: `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity()=={}`.
- Startup logs: migrations pending `[]` (no DDL), `[shop] durable service ready`, `Bot started`, `Start polling`; window INFO 203 / WARNING 4 / ERROR 0; no traceback/database locked/SyncGate errors.
- Backup: code-only release reused verified single copy `backups/local_database_current.db` (13,093,765,120 bytes; created=false, reused=true); no new full copy.
- Disk audit/cleanup: one full DB backup, cleanup deleted=0 bytes_freed=0 skipped=0 errors=0; root filesystem 46% used, ~53.7 GiB available. Old safe `/tmp/p0cand359-run1`, `/tmp/p0-run*.log` absent; no production temp staging left.

## State preservation and moderation reconciliation verification

- Prestate `21:02:23Z` vs poststate `21:04:42Z` (`deploy_checks/state-preservation.json`): schema/prompts/counts/orders/votes identical; `votes=47`, `orders=87`, ballots=98, directives total=66/active=2 unchanged.
- Active moderation obligation `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` remains the single active moderation directive: `kind=moderation_deferred`, `capability=ban`, `indefinite=true`, chat `-1002661910336`, target `479167456` (`@ghostsofm3`), `generation=3`, `run_count=2`, `event_counter=2`, `deferred_reason=reconciled_applied_guard`.
- Original vote `235506abaff844579b648dc51417decb` remains `executed` (`reconciled:ban:479167456`, effect applied); order `ad403a76eb6b7b47a2e2425df4504098` remains `delivered`/`admin_bypass`, version 9; no new order/vote/payment created.
- One-time post-deploy read-only Telegram `getChatMember/getChat` (no mutating calls): chat `-1002661910336` supergroup, target `479167456` status `kicked`, `until_date=0` — ban already active in Telegram, so priority reconciliation correctly did not reapply it.
- No prior `external_admin_lift`/`external_admin_change` cancelled moderation obligations existed in production state checked. No DB manual mutation or test on production restrictions was performed.

## Rollback and limitations

- Code-only rollback target: `f3e2fc6d58eb4196cd4d00b29619bc3d44ff1bf1` (2.58.359) after clean stop/quiesce; schema unchanged, so do not restore DB over accepted votes/orders/obligations — forward-fix state only. Verified single backup copy preserved.
- Live real Telegram test-chat multi-actor moderation experiment (manual admin lift followed by restore) was not performed because no second authorized test account was available for an independent admin action; simulator/virtual Telegram coverage is complete (307 focused tests) and production reconciliation/state was verified read-only as required. No hardcoded production identifiers were added to product code.

## Artifacts

- `deploy_checks/deploy-transcript.txt`, `postflight.txt`, `disk-and-backup.txt`
- `deploy_checks/prestate.json`, `poststate.json`, `state-preservation.json`
- `SHA256SUMS`
