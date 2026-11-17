# Deploy 2.58.213 — W2b B2 history factcheck/experience (2026-11-17)

Release `34c25d0949f3d29edd6f8230fa27913608719526` (content `a2f92b7d`), branch `release/mod-acl-w2b2-2.58.213`; base/rollback `e070c229` (2.58.212). Manifest 04:11:13Z; restart 04:11:15Z.

## Backup (fail-closed)
- `/var/www/admin_bot/backups/pre_deploy_258213_20261117T040548Z.db`, 3 814 191 104 B.
- sha256 `e6274731000ad25f00ac65999e5f62b4295cd9dc345f62054ff221e0cdb9544e`.
- `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 tables; `smart_messages` 2 091 154 / max(id) 2 413 382 matched live at copy time. Read-only `.backup()` via venv python.
- Created before any change; the same copy was reused, no second 3.8 GB copy.

## Release identity
- Exact checkout `34c25d09`; branch `release/mod-acl-w2b2-2.58.213`; tracked-dirty 0; `APP_VERSION=2.58.213`; backend diff over `e070c229` is 0 files; `node --check web/app.js` OK.
- Manifest: version 2.58.213, deployed_sha `34c25d09…`, previous_sha `e070c229…`, previous_version 2.58.212, dirty_tracked=false, effect=deploy. The evidence content tip `a2f92b7d` is not the deployed SHA (the final tip differs only by evidence/e2e).
- Identity `verified_deployed`: deployed=checkout=`34c25d09`, dirty=false, conflict=[], runtime/manifest consistent, process_started_at 04:11:14.890Z > deployed_at 04:11:13.471Z, previous_sha `e070c229`.

## Postdeploy
- local and public `/healthz`: 200 `{"status":"ok","version":"2.58.213"}`.
- SQLite `user_version=47`, 130 tables, migrations 12..47 (36, no gaps); deploy code returns 47 steps/max 47 → `pending=[]`.
- unit active, MainPID 1612527, `NRestarts=0`; journal 283 lines, 0 ERROR/CRITICAL/Traceback.
- PG pre/post: bot_settings 548, bot_settings_bak_20260903 244, chat_profiles 3, param_permissions 1, chat_lore_history 303, cover_style_profiles 1, prompt_revisions 191, prompt_activations 189 — counts, digests and max(updated_at) identical; `CHANGED_TABLES []`. Hot 180/360 and the manual prompt `rev:d31300ef35a0` unchanged; 30 prompt keys have identical sha/len. Digest coverage is 8 template tables of 30 public tables, not the whole DB.
- Catalog reads 21 modules and 6 history sources, including `factcheck.temporal.runs` and `memory.lessons`.

## Disk retention
- Before: deploy_backup 3 / 11 370 205 184 B; db_backup 1 / 3 571 834 880 B; facts 1.
- `cleanup --apply`: deleted 1, freed 3 762 024 448 B, errors 0 — `pre_deploy_258211` plus its `-shm/-wal`; keep=2.
- Remaining: `pre_deploy_258213` 3 814 191 104 and `pre_deploy_258212` 3 794 022 400 with sidecars; daily `local_database_20261117.db` and facts untouched; live DB 3 814 219 776 + WAL 304 912 + SHM 32 768 intact; free 65.50 GiB (30%).

## B2 deployed-byte checks
- `/web/app.js?v=2.58.213` 2 398 050 B, sha256 `2f04cded…39a7f`, byte-identical to the checkout; `/web/` and `/static/app.css` match after version substitution; `no-store`.
- Markers: `factcheck.temporal.runs` ×8, `memory.lessons` ×11, `historyStateFor` ×15, `historyEnvelopeText` ×1, `scopeEpoch` ×48, `temporalRunsScope/Epoch` ×4/×4, `historyRowCanDetail` ×1, `loadTemporalRuns`/`loadLessons` ×11/×11; index `data-module-history` ×13, `-count` ×1, `-state` ×6.
- Playwright on the host could not start Chromium as `adminbot`; no production e2e was fabricated. The e2e ran on a clean worktree exactly `34c25d09` (app.js sha matched the served bytes): rc 0, failures 0, 5 viewports (1440/1280/768/390/320), 93 flows, no page errors.
- Factcheck: Overview 5 rows/1 block/1 chips row; History 6 rows (tfr-1..6), filter refuted → 2, detail by `run_id` (1 request), one fetch 2→2; denied/off/unavailable/empty → no tab with an honest state and one Overview block; empty deep link → bare `#/modules/factcheck`.
- Experience: Overview 3/1, History 4 rows, "уроков: 4 / implemented"; filter candidate → 1; fetch 1→1; disabled → off "уроков: 0 / disabled"; empty → "0 / not_run"; deep link → bare.
- A→B→A at 1280 and 390: factcheck A-run → B-run → A-run with one get per area; experience A-lesson@1 → B-lesson@1 → A-lesson@1 with one get each; no foreign rows; 390 `scrollWidth=390`, 12 px, one chips row, zero duplicates.
- The temporary screenshots/report directory (2 513 336 B) was deleted; the worktree is clean.

## Incident (DevOps harness, not a product defect)
- At 04:08:51Z the first run successfully brought up `34c25d09` (health 200/2.58.213, manifest correct), but the identity harness was called without `repo_root` (`unavailable/root_missing`) and the verdict parser failed on a two-line JSON, triggering an automatic rollback to `e070c229` at 04:08:59Z (manifest effect=rollback, health 200/2.58.212).
- The cause is DevOps wrapper logic, not release code. The rerun at 04:11:13Z deployed `34c25d09`; identity with an explicit `repo_root` returned `verified_deployed`. PG pre/post shows no data/settings changes during the window. Production spent ~8 seconds on 2.58.213, then returned to 2.58.212, then the final 2.58.213.

## Honest gaps
- Browser Use was not used: `BU_CDP_URL` unset; 127.0.0.1:9222 and :19988 closed.
- Live TMA/403/503/permissions were not tested (W3).
- No settings/flags changed and no publications were made.

## Rollback
Not required. Target `e070c229` (2.58.212), schema 47, DDL 0; `pre_deploy_258212` and `pre_deploy_258213` retained; daily/facts preserved.
