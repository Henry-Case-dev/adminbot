# Release 2.58.311 — delivery

**Date:** 2026-12-05
**Released:** 2.58.311
**Deployed ref:** `6c2eb3d06fdbff9bed6db994591405df6a50de78`
**Previous ref:** `6d1e66862055429d9126f93b71d55533798ed0de` (2.58.310)
**Review:** `7c5df5168` — `plans/reports/review-release-2.58.311-2026-12-05.md` (APPROVED_FOR_DEPLOY)
**Assembly:** `6c2eb3d06` — `plans/reports/release-2.58.311-assembly-2026-12-05.md`
**Deploy target:** VPS `192.255.209.205`, `/var/www/admin_bot`, systemd unit `admin_bot`

## Contents

Five independently approved candidates, merged without rewriting their content:

| Candidate | Tip | Review |
|---|---|---|
| LIMIT-BASIS-REACTION-POLICY-01 | `8f99957e4` | `da289c319` |
| IMG-SIM-ISOLATION-01 | `1f8a1d32c` | `0cc64af5b` |
| FREE-TASK-EXECUTION-01 | `b4c380ce2` | `a6876d4c2` |
| SHOP-CANCEL-INTENT-01 | `2e6e98b64` | `3e9fa3220` |
| SHOP-WINDOW-LIFECYCLE-02 | `ea22c8fac` | `bc05defc2` |

Version step `8c2aafa15`; prompt-audit pin `f09190090`. `git log --first-parent 6d1e66862..6c2eb3d06` = exactly 8 commits (5 real-merge + version + pin + assembly). Tree `8b3c06a108f37322435bc085414943668df1e73d`; diff 40 files / +7716 / −412, matching the review.

## Pre-deploy state

- Deployed HEAD before deploy: `6d1e66862`, branch `release-2-58-310`, tracked working tree clean.
- Public `/healthz`: HTTP 200, `{"status":"ok","version":"2.58.310"}`.
- Service active, `NRestarts=0`, started 2026-12-04 21:10:10 UTC.
- Schema `PRAGMA user_version=60`; live `quick_check=ok`.
- Disk `/`: 99G, 33G free (66%).
- Candidate branch was not on origin; pushed `release-2-58-311` → `6c2eb3d06…` before deploy (verified by `git ls-remote`).

Note: the previous release's `.deploy/release.json` was stale (`version=2.58.309`, `deployed_sha=533ec498e`), although production was in fact running `6d1e66862` / 2.58.310 per HEAD and `/healthz`. Because the manifest writer derives `previous_*` from the manifest, the new manifest records `previous_sha=533ec498e` / `previous_version=2.58.309`; this is a pre-existing manifest-hygiene gap, not a deploy error. Actual prior deployed ref is `6d1e66862`.

## Pre-deploy backup

- `backups/pre_deploy_258311_20261205T003359Z.db` — 9,080,811,520 B (8.46 GiB), SQLite online back-up API (`backup`), created while the old process was running.
- Backup `PRAGMA user_version=60`, `quick_check=ok`.
- Free space 33,622,880 KiB before → 24,754,656 KiB after the copy; sufficient for the migration guard (DB × 2 = ~18.1 GiB).

## Deploy

- `git fetch` produced exactly `6c2eb3d06…`; ancestry from `6d1e66862` confirmed; checked out as `release-2-58-311`.
- First checkout attempt hit five root-owned `plans/features/epic-living-personality/evidence/*` files and root-owned `.git/logs/HEAD` (left by earlier root-run deploys), leaving those paths dirty. Manifest correctly refused (`tracked working tree is dirty`).
- Repair: ownership of `.git/logs` and the evidence directory/files set to `adminbot:adminbot`; the five files restored with `git checkout --`; tracked tree became clean. No product code changed.
- Manifest written before restart: `{"deployed_sha":"6c2eb3d06…","version":"2.58.311","dirty_tracked":false,"release_branch":"release-2-58-311",...}`.
- Drain precondition: `task_jobs` running/pending = 0, executing = 0.
- One `systemctl restart admin_bot`, rc=0. Startup guard `VACUUM INTO` + full read-back took 587.7 s; v61 applied in 0.0 s. `NRestarts=0`, `ExecMainStatus=0`, PID 4036487.

## Post-deploy identity, health, schema

- `APP_VERSION = 2.58.311`; HEAD `6c2eb3d06…`; tracked working tree clean; branch `release-2-58-311`.
- `.deploy/release.json`: `deployed_sha=6c2eb3d06…`, `version=2.58.311`, `dirty_tracked=false`, `effect=deploy`.
- Local `http://127.0.0.1:8000/healthz` and public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `{"status":"ok","version":"2.58.311"}`.
- `PRAGMA user_version=61`; live `quick_check=ok`.
- `shop_panel_windows` present (0 rows); `idx_shop_panel_windows_expiry` present; `idx_shop_panel_drafts_one_active` present; `schema_migrations(61, shop_panel_windows_v61)`; `max(schema_migrations)=61`.
- `shop_panel_drafts`: 52 rows / 30 active / 22 superseded, unchanged before and after (same tokens, none added/removed, superseded count identical). The designed startup idle sweep (`[shop] window cleanup | {'windows': 0, 'drafts': 3, 'retired': 3}`) retired three transport messages older than the 24 h window TTL and therefore set `session_message_id=NULL`, `revision+1` for exactly those three tokens (`642c63fc` 3→4, `69f3b952` 5→6, `e9b273a6` 6→7). No draft became superseded, no content/stage changed; all three remain non-terminal and resumable from `/shop`. This is the new feature's intended lifecycle, not an unexpected migration side effect.
- Factory seal: pin `bd9e3f3cd932`, `factory_set_fingerprint()=bd9e3f3cd932`, `seal_integrity()={}`, 121 factory texts — byte-identical to 2.58.310.
- Image simulator OFF: `Settings.IMAGE_PROVIDER_SIMULATION_ENABLED=False`, `simulation_enabled()=False`, not set in `.env`.
- Deployed-module import smoke: `handlers.shop_panel.sweep_shop_windows`, `handlers.shop_panel.try_pending_session`, `handlers.shop_service_cancel.execute_service_request`, `services.free_tasks.submit_plan` all import and resolve.

## Logs

- Since start: 0 CRITICAL, 0 HTTP 500, 0 `Traceback (most recent call last)` headers, 2 ERROR lines — both the pre-existing external `anticliche`/Wikipedia `sources_unavailable` class, unrelated to deploy or migration.
- Repeated `File ".../memory_backup.py"` lines at 00:45–00:48 are faulthandler stack samples during the 587 s `VACUUM INTO`, not exceptions; the guard then logged `pre-migration copy created + read-back ok`.
- `WATCHDOG_SWEEP` entries are routine success logs; one `[vision] claim sweep slow | dur=19.48s` warning during post-restart warm-up.

## Smoke

Performed safely and read-only on the deployed instance:

- Schema/table/index/migration checks above; window registry empty and draft store healthy.
- Idle-window sweep executed on the real maintenance cycle (`windows=0, drafts=3, retired=3`) with no error.
- Simulator flag OFF and ordinary image path not redirected by any simulated state.
- Deployed modules import cleanly.

**Not performed — honest gap:** live Telegram product smoke (`/shop` open/replace, start→checkout, cancel without new order, free reminder) and a real image generation call. The canonical runner attaches to loopback CDP `127.0.0.1:9222`, but that endpoint currently exposes only `about:blank` from a non-E2E Chrome process (`foreign_origin`); starting the prepared E2E shortcut from the agent process tree is prohibited (VPN inheritance) and reusing/restarting the owner's browser is not allowed. No paid image generation or destructive test action was performed. These scenarios were independently exercised in the approved candidate's tests/review but are not claimed as live production smoke here.

## Disk

- `disk audit` before cleanup: 32.0 GiB total (deploy_backup 3 × 24.1 GiB, db_backup 8.0 GiB, facts 10 MiB, other 233 KiB).
- `disk cleanup --apply`: deleted exactly `pre_deploy_258296_20261202T062958Z.db` (7,708,037,120 B / 7.2 GiB), keep=2 honoured.
- After: `/` 63G used, **31G free (68%)**. Retained newest deploy backups `pre_deploy_258311` (9.08 GB) and `pre_deploy_258310` (9.04 GB), plus daily `local_database_20261205.db` (8.54 GB) and the migration backup `pre_migration_*`.

## Rollback readiness (not used)

Code-only rollback needs no schema downgrade — v61 is additive and 2.58.310 does not read `shop_panel_windows`:

```bash
cd /var/www/admin_bot
sudo -u adminbot -H git checkout -B release-2-58-310 6d1e66862055429d9126f93b71d55533798ed0de
sudo -u adminbot -H venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

`user_version` stays 61; `shop_panel_windows`/indexes remain unused. Full DB restore (only if data-level revert is required) is available from `backups/pre_deploy_258311_20261205T003359Z.db` (schema 60) or the startup `pre_migration_*` copy; code-only rollback is preferred because no schema/data rollback is required. Rollback was not used.

## Limitations

- Live Telegram smoke and a real image-provider call were not executed for the environmental reason above; they remain unconfirmed live for this deployment, not failed.
- The pre-existing stale `.deploy/release.json` from 2.58.310 caused `previous_*` in the new manifest to name 2.58.309; the actual previous deployed ref is `6d1e66862`.
- Five evidence files and `.git/logs/HEAD` were root-owned from earlier deploys; ownership was repaired to `adminbot` as part of this deploy. Future root-run checkouts can recreate the condition.
