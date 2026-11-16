# Deploy 2.58.211 - MOD-ACL-UX-01 M4A W2a (prod)

Manifest/restart UTC: 2026-11-16 22:03:22 / 22:03:28.
Production `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`,
runtime interpreter `/var/www/admin_bot/venv/bin/python`, app on `127.0.0.1:8000` behind Caddy.

- Release: `9de44231cd773951fb53670bf94cb626ffd7c1bb` (content `1e41afd5`, docs commit after).
- Branch: `release/mod-acl-w2a-2.58.211`; base/rollback `4f8d7007efc4e6546f390f5fef147e8fbd2e8f86` (2.58.210).
- Commits over base: 4; HEAD==origin branch==release SHA; `dirty_tracked=0`, untracked=0.
- Backend delta `4f8d7007..HEAD` for `services/` + `web/api/`: **0 files** (UI/test-only).

## Backup (fail-closed)
- `/var/www/admin_bot/backups/pre_deploy_258211_20261116T215757Z.db`, 3 761 991 680 B.
- sha256 `5c8064d3051472b4dd6e6899603e0620dc6dd1d5ae5722a7ad776bfc855ac145` (recomputed and matched).
- `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 tables.
- `smart_messages`: backup 2 090 925 vs live 2 090 932 at verify (delta 7 = writes during the 170 s read-only copy);
  `max(id)` backup 2 413 153 <= live 2 413 160.
- First attempt aborted fail-closed on strict row equality (delta 6). No checkout and no restart happened in that
  attempt; production stayed on 2.58.210, and the same verified copy was reused instead of a second 3.7 GB copy.

## Manifest `.deploy/release.json`
version `2.58.211`, deployed_sha `9de44231:`, previous_sha `4f8d7007:`, previous_version `2.58.210`,
release_branch `release/mod-acl-w2a-2.58.211`, `dirty_tracked=false`, `effect=deploy`,
deployed_at `2026-11-16T22:03:22.914316Z`.

## Postdeploy
- `/healthz` local (`127.0.0.1:8000`) and public: `200 {"status":"ok","version":"2.58.211"}` (also after cleanup).
- SQLite: `user_version=47`, `schema_migrations` min 12 / max 47 / count 36, 130 tables; no migration errors.
- Identity `verified_deployed`: deployed=checkout=`9de44231:`, dirty=false, conflict=[], upstream
  `refs/remotes/origin/release/mod-acl-w2a-2.58.211`; version_provenance runtime=manifest=`2.58.211`, consistent=true;
  process_started_at 22:03:28 > deployed_at 22:03:22.
- Unit active/running, MainPID 1534291, **NRestarts=0**.
- Journal since restart: 1 730 lines, 2 ERROR lines, both `services.anticliche_worker`
  (`step=fetch status=error reason=sources_unavailable`, `step=refresh status=fetch_error reason=wikipedia`).
  Same pattern occurred 12x before the deploy (15:27, 19:54 ...): pre-existing scheduled-source failure,
  unrelated to this UI-only release. No CRITICAL, no Traceback.

## Preservation (read-only PG + SQLite)
- `bot_settings` 548 rows, `chat_profiles` 3, `prompt_revisions` 191, `prompt_activations` 189 - all equal to the
  2.58.210 post-deploy baseline.
- `chat_params` per chat: overrides/gates 8/4, 32/1, 5/2 (= baseline 8/32/5 and 4/1/2); keys 0, perm_overrides 0;
  top keys `gates, keys, meta, overrides, perm_overrides, v` readable.
- PG 180/360 unchanged: `models.llm_timeout=180.0` @ `2026-11-16 12:44:24.161969+00`,
  `models.llm_total_budget=360.0` @ `.163612+00`.
- Manual prompt `rev:d31300ef35a0`: 1 row, origin manual, scope chat, sha prefix `31d175065461` - unchanged.
- Note: a `prompts` relation does not exist in PG (probe limitation); prompt text lives in `prompt_revisions` (unchanged).

## Disk retention
- `disk audit` before: db_backup 1 (3.1 GiB), deploy_backup 3 (10.4 GiB), facts 1, total 13.5 GiB;
  daily `local_database_20261116.db` mtime 2026-11-16T00:01Z (0 days, <7 precondition met).
- `disk cleanup --apply`: deleted=1, bytes_freed 3 691 970 560 (3.4 GiB), errors=0 - removed
  `pre_deploy_258209_20261116T152015Z.db` **with both sidecars** (no `*258209*` file left); keep=2.
- Kept: `pre_deploy_258211_...` (3 761 991 680) and `pre_deploy_258210_...` (3 739 361 280), sidecars present.
- Live DB 3 762 106 368 + WAL 2 109 472 + SHM 32 768 intact; daily and facts mtimes untouched.
- Free after: 69 082 236 KB (~65.9 GiB), 30% used, total backups 10.1 GiB.

## W2a postdeploy (deployed bytes)
- `/web/app.js?v=2.58.211`: 2 357 114 B, sha256 `7b4686e9…23ada` - identical to the production checkout file.
- `/web/`: served 1 371 008 B, sha256 `bf79032e…e8a4` - checkout file with `__APP_VERSION__`→`2.58.211`
  (17 substitutions, reproduced locally to the same hash).
- `/static/app.css`: 508 313 B, sha256 `faf6ca66…20cd6` - checkout file with 2 substitutions (-14 bytes, reproduced).
- Markers: index `data-module-checked`=1, `module-catalog`=2, `data-module-`=40; app.js `WS_OVERVIEW_LIVE`=3,
  `adminbot.module_tab`=2, `workspaceTabKeyTarget`=2, `onWorkspaceTabsKeydown`=1, `moduleFreshness`=5; css `module-catalog`=9, `44px`=132.
- `registry_for_frontend()`: 21 modules, 21 ids, 5 groups (autonomy/communication/media/memory/system),
  permission keys `can_read,can_edit`, `validate_registry()`=[].
- `tools/ui_mod_acl_m4_catalog_e2e.py` on these exact bytes: **rc=0, failures=0, 43 flows**
  (defaults, keyboard, tab exit, memory/reload/scope, freshness, narrow, 5 viewport tiers incl. 768).

## Browser verification limits (honest)
- Browser Use unavailable: `BU_CDP_URL=http://127.0.0.1:9222` unreachable (daemon did not start).
- In-app browser: `[browser.disconnected]`.
- Fallback: local Chromium against the public URL - `/healthz` 200 loads; `/web/`, `app.js`, `app.css`
  end with `ECONNRESET`/never-completing document inside Chromium's network stack from this machine, while curl
  on the same host downloads them complete and byte-identical. No TMA auth-gate determination was made; nothing simulated.

## Rollback
Not executed: health/version/schema/identity/preservation all pass. Base `4f8d7007` (2.58.210), schema 47, DDL 0,
backup `pre_deploy_258211_...` retained.

## Artifacts
`deployed-e2e-2.58.211/` (report + 16 screenshots, 2.21 MB) next to this file - untracked in the release worktree.
