# Release 2.58.298 — production delivery

**Date:** 2026-12-02 (UTC), target `192.255.209.205:/var/www/admin_bot`, service `admin_bot`.
**Verdict:** DELIVERED — 2.58.298 is live, schema v58 applied, all checks green.

## 1. Candidate and identity

| Item | Value |
|---|---|
| Deployed commit (production HEAD) | `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9` |
| Deployed tree | `22b72a574722b18e9601bd8f7193307ccd04e651` |
| Branch on host | `release/2.58.298` (cut from the published ref) |
| Published ref | `origin/release-2-58-298` = `7a35ebfe31754cd61c975325a2cecce23394df3c` (non-force push) |
| Product candidate | `b71c33b0b89edf27a2ce07bcaf44500c9228417b`, tree `61d9fdb0e4d8485a8fda9999d81b2e051f5536ae` |
| Delta above product candidate | 3 files, all `plans/reports/` (assembly r2 evidence + review r3) |
| Independent review | r3, `7a35ebfe31754cd61c975325a2cecce23394df3c` — APPROVED_FOR_RELEASE_PREPARATION, no blocking findings |
| `APP_VERSION` | `2.58.298` |
| Base / previous production | `0c71bf46262d3e2528a7f4eeb1a1cca530e1bb35` = 2.58.297, schema v57 |
| Ancestry | `0c71bf462` is an ancestor of the deployed commit |
| Working tree on host | clean except pre-existing `?? .cache/` and `?? pre_migration_20261201_214957.db-journal` (not created by this deploy) |

Deployed tree equals the reviewed tree of `33c3bff53`; production serves exactly the approved product code.

## 2. Deploy transaction

1. Local identity verified: tip `33c3bff53`, product tree `61d9fdb0`, ancestry to `0c71bf462`, clean worktree, delta above `b71c33b0` = docs only.
2. `git push origin release-2-58-298` (no `--force`).
3. Host: `git fetch origin release-2-58-298`, then `git checkout -B release/2.58.298 33c3bff53`. No reset, no force.
4. Pre-state recorded (below), `systemctl restart admin_bot` issued once.
5. Health restored after 550 s (see migration proof), then a second restart validated no-op behaviour.
6. Fail2ban/SSH discipline: one short recon, then a small number of sequential sessions, single login each, no polling loops, no retries after auth errors.

## 3. Migration proof (v57 → v58)

Pre-state: `user_version=57`, `schema_migrations` 46 rows (1..57), 0 duplicates, 158 tables, 424 schema objects, `shop_panel_drafts` absent, DB `local_database.db` 8.39 GB.

Boot 1 (`21:58:03` UTC):

```
[database] migrations: start | current user_version=57 | pending=[58]
[database] migration backup-guard: start | target_version=57 (VACUUM INTO + read-back ...)
[database] migration backup-guard: done in 535.1s
[database] migrations: complete | user_version=58 | total 535.1s
```

- Guard backup: `pre_migration_20261202_215803.db`, 7 905 271 808 bytes, sha256 prefix `f9c69baa1f753c36`.

Post-state:

| Check | Result |
|---|---|
| `user_version` | **58** |
| `schema_migrations` | 47 rows, max 58, 0 duplicates |
| v58 row | exactly `(58, shop_panel_drafts_v58)` |
| v52..v57 markers | `action_grants_v52`, `shop_durable_v53`, `managed_directives_v54`, `shop_votes_v55`, `image_credits_v56`, `shop_avatar_v57` — all present |
| Tables / objects | 158 → 159; 424 → 428 (`shop_panel_drafts` + PK autoindex + `idx_shop_panel_drafts_owner` + `idx_shop_panel_drafts_expiry`) — nothing removed |
| `shop_panel_drafts` rows | **0** |

Boot 2 (`22:07:39` UTC):

```
[database] migrations: start | current user_version=58 | pending=[]
[database] migrations: complete | user_version=58 | total 0.0s
```

Backup count stayed 1 with the identical sha256 prefix → genuine no-op, no new backup.

Guard backup validated read-only: `user_version=57`, `schema_migrations` 46 rows/max 57, 158 tables, no `shop_panel_drafts`, `shop_orders=4`, `shop_votes=0`, `action_grants=4` — a usable v57 rollback snapshot.

## 4. Runtime checks

| Check | Result |
|---|---|
| HEAD / tree | `33c3bff53` / `22b72a57…` exact |
| `APP_VERSION` in deployed code | `2.58.298` |
| `http://127.0.0.1:8000/healthz` | **200** |
| `https://admin-bot.duckdns.org/healthz` | **200**, body `{"status":"ok","version":"2.58.298"}` |
| Unit state | `active`, `NRestarts=0` (both boots), MainPID 3169550 since 22:07:47 UTC |
| Second restart | health in 6 s, `pending=[]`, 0 new backups |
| `bot_settings` (PG) | 566 rows, md5 `86548ee78fc7729b556b0555f3ff2864`, `max(updated_at)=2026-12-02T03:24:31.211731+00:00` — identical before/after |
| Registry check | `len(REGISTRY)=700` == 700 persisted rows |
| `.env` | sha256 prefix `35d55427e1fc`, size 8248 — unchanged |
| New feature flags | none added (only `APP_VERSION` line changed in `config/settings.py`) → nothing to default-enable; no canary gate introduced |

Journal, new boot (since 22:08:00 UTC): **0** `ERROR`, `CRITICAL`, `Traceback`, `ImportError`, `HTTP 500`.

Journal, shutdown window of the previous instance (22:07:44–22:07:45, before `Started 22:07:47`): 1 `ERROR` (`rollback failed — connection marked unrecoverable`, `op=throttle_refund`) and 5 `Traceback` lines (asyncio `CancelledError` → `no active connection` in factcheck cooldown refund, shop-vote reconcile read). These are cancellation artefacts of in-flight handlers during `systemctl stop`. The pattern predates this release — journals 30.11–02.12 (before deploy) already contain 5 `connection marked unrecoverable`, 55 `no active connection` and 565 `Traceback` occurrences. Not a 2.58.298 regression; recorded as incidental pre-existing shutdown noise.

## 5. Read-only smoke (no writes, no Stars)

Mini App auth is enforced by design (`X-Chat-Id` alone → 401 `missing init data`). Smoke used a freshly signed `initData` minted in-process from the bot token (never printed/logged) for the global admin account, plus `X-Chat-Id: -1005778012842`; all calls `GET`.

| Call | Result |
|---|---|
| `GET /api/shop/catalog` | **200**; `checkout={"state":"open","paid":true,"free":true,"admin_bypass":true,"reason":null}`; **6** products, each with `price_label` (`personality`, `task`, `moderation`, `personality_vote`, `avatar`, `image_generation`) |
| `GET /api/shop/admin/overview` | **200**; `chat_id=-1005778012842`, `currency=XTR`, `checkout.state=open`, products/`kpi`/`finance`/`settings` blocks present |
| Moderator identity on `/admin/overview` | 403 `только для глобального админа` — expected RBAC behaviour, not a fault |
| Post-smoke tables | `shop_panel_drafts=0`, `shop_orders=4`, `shop_votes=0`, `action_grants=4` — unchanged |

## 6. Disk

| Metric | Value |
|---|---|
| `df -h /` | 99 G total, 58 G used, **37 G free** (62 %) |
| `manage.py disk audit` | total 20.7 GiB; largest: `pre_deploy_258296_…db` 7.7 GB, `local_database_20261202.db` 7.6 GB, `predeploy-258258-…db` 6.8 GB |
| `manage.py disk cleanup --apply` | `deleted=0 bytes_freed=0 skipped=0 errors=0` — justified: all items sit inside the deploy-pool `keep=2` policy and the daily DB backup |

No manual deletion performed; the pre-migration backup (7.9 GB) is retained deliberately as the rollback snapshot.

## 7. Rollback options (exact)

After v58 a **code-only revert is NOT a schema rollback**. Two valid paths:

**A. Forward-fix (preferred):** deploy a newer reviewed ref on top of `33c3bff53`; v58 is additive, so any v58-aware build rolls forward without data work.

**B. Full rollback (code + pre-migration DB):**

```bash
systemctl stop admin_bot
cd /var/www/admin_bot
git checkout -B release/2.58.297 0c71bf46262d3e2528a7f4eeb1a1cca530e1bb35
mkdir -p rollback-258298
mv local_database.db local_database.db-wal local_database.db-shm rollback-258298/ 2>/dev/null
cp pre_migration_20261202_215803.db local_database.db
chown adminbot:adminbot local_database.db
systemctl start admin_bot
# verify: user_version=57, APP_VERSION 2.58.297, /healthz 200
```

- PG (`bot_settings`) needs no restore: md5/max(updated_at) unchanged by this release.
- `.env` unchanged; nothing to revert there.
- Data written between the guard snapshot (22:03 UTC) and the stop is not in the backup — acceptable window because the bot was still initialising and not serving Telegram traffic until 22:06:58.

## 8. Deviations / notes

1. **Brief said branch tip `33c3bff53`; actual tip was `7a35ebfe`** — the Reviewer's r3 approval document landed above the evidence commit. `33c3bff53..7a35ebfe` is exactly one `plans/reports/` file (162 lines) and no product code. The briefed `33c3bff53` was deployed; product trees of both commits are identical (`61d9fdb0` for product files). A later `git pull --ff-only` on the host branch would advance to `7a35ebfe` harmlessly (docs only).
2. Smoke required a signed Mini App `initData`; the token was read in-process and never printed, logged or committed.
3. `/api/shop/admin/overview` was exercised with the global admin identity (a moderator identity correctly gets 403).
4. Pre-existing untracked `.cache/` and `pre_migration_20261201_214957.db-journal` on the host were left untouched.
5. All agent temp files on the host (`/tmp` probes) were removed; only the legitimate guard backup and policy-retained deploy backups remain.
