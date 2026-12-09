# Release 2.58.339 — delivery (DevOps)

**Date:** 2026-12-09 (server UTC 07:19–07:22)
**Released:** 2.58.339 (combined corrective, schema 63, no DDL)
**Deployed ref:** `623df7990296927a7adce1a198c4aca784d15399`
**Deployed tree:** `b5b71f09bed3a91196de558029f4dccf7ad647a6` (`HEAD^{tree}`)
**Previous ref / rollback base:** `9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2` (2.58.338)
**Release branch:** `release/2.58.339-corrective` (pushed non-force; `ls-remote` = `623df7990`)
**Deploy target:** VPS `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`

## Pre-deploy (verified)

- Branch `release/2.58.338-corrective`, HEAD `9a166dad`, tracked tree clean.
- Unit active; public `/healthz` 200 (local probe initially used the wrong port 8080 → corrected: app listens `127.0.0.1:8000`).
- SQLite `PRAGMA user_version=63`; PG `bot_settings` 584 rows.

## PRE == POST (no data reset)

| Item | PRE | POST |
|---|---|---|
| SQLite user_version | 63 | 63 |
| media files / content sha16 | 68 / `04825f8bd676739c` | 68 / `04825f8bd676739c` |
| PG bot_settings rows / sha16 | 584 / `189440d7e99abb11` | 584 / `189440d7e99abb11` |
| PG bot_roles sha16 | `3d70fb6b0466fef8` | `3d70fb6b0466fef8` |
| PG bot_admins sha16 | `1b83f7f60f27b71d` | `1b83f7f60f27b71d` |

Settings/prompts unchanged (categories counts identical: prompts 29, flags 111, limits 258, models 71).

## Deploy steps

1. Origin: `git push origin release/2.58.339-corrective` (new branch, non-force); `ls-remote` confirmed `623df7990`.
2. Prod: `git fetch --prune origin` → `git checkout -B release/2.58.339-corrective origin/release/2.58.339-corrective`; HEAD before restart `623df7990`, `9a166dad` confirmed ancestor, tracked tree clean.
3. `systemctl restart admin_bot`.
4. `.deploy/release.json` (deploy-generated, gitignored) updated to `623df7990` / 2.58.339, previous `9a166dad`.

No new DB backup: release is code-only (no DDL, schema 63), free space 8.2 GiB < 10.5 GB DB; code-only rollback does not need a DB copy.

## Verification

- Deployed branch `release/2.58.339-corrective`, HEAD == origin == `623df7990`; dirty tracked files 0.
- `APP_VERSION = "2.58.339"`; public body `{"status":"ok","version":"2.58.339"}`.
- `/healthz`: local `127.0.0.1:8000` = 200, public `https://admin-bot.duckdns.org/healthz` = 200.
- `PRAGMA user_version=63`; `systemctl is-active=active`, `MainPID=1593279`, `NRestarts=0`, `ExecMainStatus=0`.
- Journal since restart: only the pre-existing QRNG IBM error class (`invalid_instance`; 21 occurrences in the 3 days before restart, same after) and the old process shutdown traceback at 07:19:50. No new release-related errors.
- Disk: 86G/99G used, 8.2G free (92%); `manage.py disk audit` + `disk cleanup` dry-run: 0 safe candidates (deploy pool keep=2 satisfied).

## Rollback (code-only, no data/schema change)

```
cd /var/www/admin_bot
git fetch origin
git checkout -B release/2.58.338-corrective 9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2
sudo systemctl restart admin_bot
```
Rewrite `.deploy/release.json` to `9a166dad` after rollback. Data/schema untouched by this release, so no DB restore or writer quiesce is required.

## Not done (out of scope)

Live Telegram acceptance was not performed (separate step). Status: READY_FOR_LIVE.
