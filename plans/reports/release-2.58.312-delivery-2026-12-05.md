# Release 2.58.312 — delivery

**Date:** 2026-12-05
**Released:** 2.58.312
**Deployed ref:** `ed9075a839cae681360115fd90f3c806968c98cf`
**Previous deployed ref:** `6c2eb3d06fdbff9bed6db994591405df6a50de78` (2.58.311; rollback target)
**Review:** `d5abc52271` — `plans/reports/review-release-2.58.312-2026-12-05.md` (APPROVED_FOR_DEPLOY)
**Assembly:** `ed9075a83` — `plans/reports/release-2.58.312-assembly-2026-12-05.md`
**Candidate:** `833b48248` (`fix/shop-window-cleanup-03`)
**Deploy target:** VPS `192.255.209.205`, `/var/www/admin_bot`, systemd unit `admin_bot`

## 1. Candidate identity and local verification

- `release-2-58-312` was checked out at `ed9075a83`; the review branch (`review-release-2-58-312`, `d5abc52271`) differs only by the review report file (`A plans/reports/review-release-2.58.312-2026-12-05.md`).
- `git diff 833b48248..ed9075a83` contains only the version step (5 files / 9 version literals) and the assembly report; no `handlers/`, `services/` or cleanup-test change after the reviewed candidate.
- Local measured values: `APP_VERSION=2.58.312`; `_SCHEMA_VERSION_SHOP_PANEL_WINDOWS=61`; `FACTORY_SET_SHA256_12=bd9e3f3cd932`; `factory_set_fingerprint()=bd9e3f3cd932`; `seal_integrity()={}`; 122 blocks.
- Branch pushed to origin before deploy; `git ls-remote origin refs/heads/release-2-58-312` returned `ed9075a83…`.

## 2. Pre-deploy state

- Production HEAD before deploy: `6c2eb3d06…`, branch `release-2-58-311`, tracked working tree clean; service active since 2026-12-05 00:39:20 UTC; `/healthz` returned `{"status":"ok","version":"2.58.311"}`.
- Existing `.deploy/release.json` before deploy: `deployed_sha=6c2eb3d06…`, `version=2.58.311`, `previous_sha=533ec498…` / `previous_version=2.58.309`. Its `deployed_sha`/`version` were correct (unlike the previous release), but its historical `previous_*` fields were stale. Actual previous deployed ref recorded for this release: **`6c2eb3d06…`**.

## 3. Pre-restart read-only DB checks

DB: `settings.DB_PATH = /var/www/admin_bot/local_database.db` (SQLite, WAL).

- `PRAGMA user_version` = **61**.
- R-312-01/04 guard (`d.session_message_id = w.message_id`, `w.kind='main'`): **0 rows**, both on the live DB (02:29 UTC) and on the pre-deploy backup (02:30 UTC).
- Acceptance rows before restart (from the backup):

| id | token | stage | superseded | panel_message_id | session_message_id | revision | updated_at (UTC) |
|---|---|---|---|---|---|---|---|
| 442 | `4f1e2684` | cancelled | 1 | 440 | 442 | 4 | 2026-12-04 21:34:02 |
| 444 | `6e81eef9` | cancelled | 1 | 443 | 444 | 4 | 2026-12-04 21:35:58 |
| 449 | — | — | — | — | — | — | **no row** |
| 451 | `59e0082e` | cancelled | 1 | 450 | 451 | 4 | 2026-12-04 21:41:39 |

- `shop_panel_windows`: **0 rows**.
- No draft row references message 500 (`panel_message_id`/`session_message_id` = 0 rows).
- **449 condition unmet:** no 449 draft row, no bot marker, and no main-window registry row at all. Per R-312-02 the sweep must not touch 449; it was left as a documented residual.

## 4. Backup

- `backups/pre_deploy_258312_20261205T023008Z.db`
- Size **9,096,036,352 B** (8.47 GiB), created with the SQLite online backup API while the old process was running; `PRAGMA user_version=61`, `PRAGMA quick_check=ok`, 58 draft rows.
- Free space 31G before → 23G after the copy; enough for the 9 GB DB and a possible restore.
- Retention after deploy: 2 fresh deploy backups kept (`pre_deploy_258312`, `pre_deploy_258311`).

## 5. Deploy

- A first `git fetch` as `adminbot` failed: 566 root-owned files/directories under `.git` (plus 346 root-owned working-tree paths) from earlier root-run deploys prevented object writes. Ownership was repaired to `adminbot:adminbot`; no content changed. Retry succeeded.
- `git fetch` produced `origin/release-2-58-312=ed9075a83`; checked out as `release-2-58-312`; `6c2eb3d06` confirmed as ancestor; tracked tree clean.
- Manifest written before restart: `deployed_sha=ed9075a83…`, `version=2.58.312`, `previous_sha=6c2eb3d06…`, `previous_version=2.58.311`, `dirty_tracked=false`, `release_branch=release-2-58-312`.
- One `systemctl restart admin_bot`, rc=0. Service active, `NRestarts=0`, PID 4071016, start 2026-12-05 02:35:33 UTC.

## 6. Post-deploy identity, health, schema, seal

- Deployed HEAD: **`ed9075a839cae681360115fd90f3c806968c98cf`**; branch `release-2-58-312`; tracked tree clean.
- `APP_VERSION = 2.58.312`.
- `PRAGMA user_version = 61`; schema constant 61.
- Seal tuple `(pin, computed, seal_integrity) = ("bd9e3f3cd932", "bd9e3f3cd932", {})`; 122 blocks (unchanged).
- `/healthz` local `http://127.0.0.1:8000/healthz` and public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `{"status":"ok","version":"2.58.312"}`.
- `systemctl is-active admin_bot` = `active`; `NRestarts=0`.
- Logs since restart: **0 CRITICAL**; 1 ERROR — MCA16 incident `inc_36afa761…` (`mca16_review_checkpoint` connection rollback during the restart window), the same pre-existing signature seen on 2026-12-04 20:55:56; one later WARN incident `inc_3f06e303…` at 02:42:38. Neither is in the shop cleanup path.

## 7. First sweep (startup + ≤300 s)

Sweep log at 02:36:03 UTC:

```
[shop] window cleanup | {'windows': 0, 'drafts': 0, 'stale': 20, 'panels': 0, 'done': 30, 'retired': 18}
```

DB after the sweep (compared row-by-row with the pre-deploy backup):

- 58 rows before and after; **0 tokens added/removed**; **0 rows deleted**.
- No changes to `stage`, `superseded`, `description`, `order_id`, `updated_at`, `panel_message_id` across all 58 rows.
- `done` rows: 30, all still `stage='done'`, `superseded=0`; `session_message_id` cleared (30→0).
- Cancelled/superseded rows still holding a session id: 20→**0**.
- 442 / 444 / 451: each claimed, `session_message_id` NULL, `revision` 4→**5**, `reply_target_json` = `{"_window_lost": true}`, text/stage/description unchanged; not among the deletion failures, therefore deactivated first and deleted.
- 449: still no row; **not swept** (condition unmet, see §3).
- 500: no DB reference and no sweep/delete log line; the empty window registry means no main-window pass ran. It was not deleted by this release.
- Two stale messages — `1262036` and `438` — returned `Bad Request: message to delete not found` (already absent before the sweep); nothing remains of them.
- Deactivate attempts: 32 failures — 26 × `TelegramRetryAfter: Flood control exceeded on EditMessageReplyMarkup` (35–40 s) and 6 × `message to edit not found`. The 28 late failures belong to the 30-card done pass (after the stale pass); 2 stale messages accounted for the rest. No user message, draft row, order, ledger or vote record was touched.

## 8. Second pass

- The next maintenance cycle ran on the existing 300 s loop. It produced no `window cleanup` line because `bot.py` logs that line only when `retired > 0` (all candidate ids were already NULL → 0 candidates).
- Since 02:41:00 UTC: **0 new `window delete/deactivate failed` lines**, **0 ERROR lines**, DB unchanged (same 58 rows, same NULL sets), service still `active`, health 200.
- Effective second-pass state: `stale=0`, `done=0`, `panels=0`; no repeated DELETE calls.

## 9. Disk audit / cleanup

`python manage.py disk audit` before cleanup:

- `db_backup`: 1 file / 8,540,123,136 B (8.0 GiB)
- `deploy_backup`: 3 files / 27,216,891,904 B (25.3 GiB)
- total 35,767,791,288 B (33.3 GiB); `/` 23G free (77%)

`python manage.py disk cleanup --apply`:

- deleted exactly `pre_deploy_258310_20261204T202227Z.db` — **9,040,044,032 B**; deleted=1, skipped=0, errors=0.
- After: `deploy_backup` 2 / 18,176,847,872 B (16.9 GiB), total 26,727,747,256 B (24.9 GiB); `/` **31G free (68%)**.
- Kept: `pre_deploy_258312_20261205T023008Z.db`, `pre_deploy_258311_20261205T003359Z.db`, daily `local_database_20261205.db`, migration backups, facts/JSONL. No user data, media, live DB or unknown file was removed.

## 10. Rollback readiness (not used)

Code-only rollback is schema-compatible (v61 unchanged, old code tolerates `session_message_id=NULL` / `window_lost`):

```bash
cd /var/www/admin_bot
sudo -u adminbot -H git checkout -B release-2-58-311 6c2eb3d06fdbff9bed6db994591405df6a50de78
sudo -u adminbot -H venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

Full data-level restore is available from `backups/pre_deploy_258312_20261205T023008Z.db` (v61). Already-deleted Telegram messages are **not** restored by a code rollback.

## 11. Deviations and residual risks

- **R-312-03 realized on the first sweep:** the sweep issued ~50 `EditMessageReplyMarkup` calls in one chat in ~13 s and hit Telegram FloodWait (35–40 s) on 26 calls. The claim had already detached the window ids, so those done-card keyboard removals are not retried. Done text/photo/receipt and stage were not deleted or rewritten. Stale checkout deletions were unaffected (18 deleted + 2 already absent).
- **449 not swept:** no draft row and no main-window registry row existed, so the bot-marker + different-main condition cannot be met. If the 449 message still exists in the test chat, a targeted evidence-based cleanup is needed; a broad rule must not be introduced.
- **Pre-existing ownership drift:** root-owned `.git` objects blocked the first fetch; repaired with a metadata-only chown. Future root-run checkouts can recreate it.
- **Pre-existing MCA16 incident:** `mca16_review_checkpoint` rollback failure and its incident records predate this release (2026-12-04 20:55) and are unrelated to the shop-window change.
- The first failed fetch briefly rewrote `.deploy/release.json` with the still-running 2.58.311 identity (02:34:42); the final manifest was rewritten correctly at 02:35:19 before restart, and no restart occurred in between.

## 12. Evidence limits

Live Telegram visual confirmation of message absence (442/444/451/500) was not performed through the E2E runner; the evidence is the DB claim/state, `retired=18` with only two `message to delete not found` failures (neither 442/444/451), empty window registry, and absence of any other delete attempt. Successful deletes log nothing; only failures are logged.
