# Release 2.58.299 — production delivery

**Date:** 2026-12-03 (UTC), target `192.255.209.205:/var/www/admin_bot`, service `admin_bot`.
**Verdict:** DELIVERED — 2.58.299 live, schema v59 applied, all checks green.

## 1. Candidate and identity

| Item | Value |
|---|---|
| Deployed commit (production HEAD) | `4f1917d19ab6642a36e0efd78a183b4a9603ec99` |
| Deployed tree | `167f9b3f008a3ca168de98f4bfdd530b65f7a6a7` |
| Branch on host | `release/2.58.299` (created from the published ref) |
| Published ref | `origin/release-2-58-299` = `4f1917d19…` (non-force push) |
| Product candidate | `edf1f2336c74e3eb24ae2d283af8c9953e50df8e`, tree `5f486df8dfe9cc48a33487168412328e67897402` |
| Delta above product candidate | 2 files, both `plans/reports/` (`release-2.58.299-assembly.md` M + `release-2.58.299-review-r2.md` A) — docs only |
| Independent review | `plans/reports/release-2.58.299-review-r2.md` (commit `4f1917d19`) — APPROVED_FOR_RELEASE_PREPARATION, no blocking findings |
| `APP_VERSION` | `2.58.299` |
| Base / previous production | `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9`, tree `22b72a574722b18e9601bd8f7193307ccd04e651`, schema v58 |
| Ancestry | `33c3bff53` is an ancestor of the deployed commit |
| Working tree on host | clean except pre-existing untracked `?? .cache/` and `?? pre_migration_20261201_214957.db-journal` (not created by this deploy) |

The product tree of the deployed commit equals the reviewed product tree
(`5f486df8…`); the only delta is the two preview/review documents.

## 2. Deploy transaction

1. Local identity verified: branch `release-2-58-299`, tip `4f1917d19`, product tree
   `5f486df8`, ancestry to `33c3bff53`, `git status --porcelain` empty, docs-only
   delta above `edf1f2336`.
2. `git push origin release-2-58-299` (no `--force`); new branch created, remote SHA
   equals local HEAD.
3. Host pre-state recorded (§3), then `git fetch origin release-2-58-299`
   (`FETCH_HEAD=4f1917d19`) and `git checkout -B release/2.58.299 4f1917d19`. No reset,
   no force.
4. One `systemctl restart admin_bot` at `00:11:59` UTC.
5. Second restart at `00:22:39` UTC to prove no-op behaviour.
6. SSH discipline: one short recon, then a small number of sequential sessions, single
   login each, no polling loops, no retries after auth errors.

## 3. Pre-state (recorded before the restart)

| Check | Value |
|---|---|
| HEAD / tree / branch | `33c3bff53` / `22b72a57…` / `release/2.58.298` |
| `APP_VERSION` | `2.58.298` |
| Unit | `active (running)`, `NRestarts=0`, MainPID `3169550` |
| `user_version` | **58** |
| `schema_migrations` | 47 rows, max 58, 0 duplicates |
| Tables / schema objects | 159 / 428 |
| `shop_panel_drafts` / `shop_orders` / `shop_votes` / `action_grants` | 0 / 4 / 0 / 4 |
| `shop_service_claims`, `shop_replacements`, `idx_shop_claim_exclusive_holder` | absent |
| `bot_settings` (PG) | 566 rows, md5 `1717d539165ce602fa040f27873c27f7`, `max(updated_at)=2026-12-02T03:24:31.211731Z` |
| `.env` | sha256 prefix `35d55427e1fc`, size 8248 |
| Disk | `/` 99 G total, 58 G used, **36 G free** (62 %) |
| DB `local_database.db` | 8 421 761 024 bytes |

## 4. Migration proof (v58 → v59, exactly one new migration)

Boot 1 (`00:12:06` … `00:21:11` UTC):

```
[database] migrations: start | current user_version=58 | pending=[59]
[database] migration backup-guard: start | target_version=58 (VACUUM INTO + read-back …)
[database] migration backup-guard: done in 545.4s
[database] migrations: complete | user_version=59 | total 545.4s
```

- Guard backup: `pre_migration_20261203_001206.db`, 7 931 334 656 bytes, sha256 prefix
  `24034bccc538e551`.
- Read-back of the guard copy (read-only): `user_version=58`, 47 migration rows,
  0 v59 tables, `shop_orders=4`, `action_grants=4` — a usable v58 rollback snapshot.

Post-state:

| Check | Result |
|---|---|
| `user_version` | **59** |
| `schema_migrations` | 48 rows, max 59, 0 duplicates |
| v59 row | exactly one: `(59, shop_claims_v59)` |
| v52..v58 markers | `action_grants_v52`, `shop_durable_v53`, `managed_directives_v54`, `shop_votes_v55`, `image_credits_v56`, `shop_avatar_v57`, `shop_panel_drafts_v58` — all present |
| Tables / objects | 159 → **161**; 428 → **438** (2 tables + autoindexes + partial unique index) — nothing removed |
| Partial unique index | `CREATE UNIQUE INDEX idx_shop_claim_exclusive_holder ON shop_service_claims(resource_key) WHERE mode = 'exclusive' AND state IN ('pending','held')` |
| `shop_service_claims` / `shop_replacements` rows | **0 / 0** |
| v58 tables intact | `shop_panel_drafts` 0, `shop_orders` 4, `shop_votes` 0, `action_grants` 4, `action_directives`, `image_credit_lots`, `shop_avatar_sessions` all present |

## 5. Runtime checks

| Check | Result |
|---|---|
| HEAD / tree | `4f1917d19` / `167f9b3f…` exact |
| `APP_VERSION` in deployed code | `2.58.299` |
| `http://127.0.0.1:8000/healthz` | **200**, after 564 s from the restart (migration window) |
| `https://admin-bot.duckdns.org/healthz` | **200**, body `{"status":"ok","version":"2.58.299"}` |
| Unit | `active (running)`, `NRestarts=0`; MainPID `3205108` since `00:12:02` UTC |
| Second restart | `00:22:39` → `Stopped 00:22:41`, `Started 00:22:41`; health **200 in 14 s**; MainPID `3209176` |
| Boot 2 migration | `pending=[]`, `complete | user_version=59 | total 0.0s` — genuine no-op, no new backup (guard count 1, same sha256 prefix) |
| `bot_settings` (PG) | 566 rows, md5 `1717d539165ce602fa040f27873c27f7`, `max(updated_at)=2026-12-02T03:24:31.211731Z` — identical before/after |
| `.env` | sha256 prefix `35d55427e1fc`, size 8248 — unchanged |
| Registry | `len(REGISTRY)=703` == `EXPECTED_REGISTRY_SIZE=703`; categorized 676 == 676; the three declared auction keys present |
| New flags | only `shop.auction.enabled` / `factor_millis` / `products`; effective state read from the running service: `enabled=true`, `factor_millis=2000`, `factor=2.0`, `products=["personality","avatar"]` — enabled by default on first deploy, no owner override rows in `bot_settings` |

Journal, new boots:

- Boot 1 (`since 00:11:59`): **0** `ERROR`, `CRITICAL`, `Traceback`, `ImportError`, `HTTP 500`.
- Boot 2 (`since 00:22:41`): **0** of the same.
- One `WARNING` in boot 2: `SmartModule: embedding generation not serviceable | index=smart_archive | status=superseded`. The same message occurs 60 times in the journal before this deploy → pre-existing class, not a 2.58.299 regression. Boot 1 logged 8 warnings of the same kind during index re-anchoring.

## 6. Read-only smoke (no writes, no Stars)

Mini App auth is enforced (`X-Chat-Id` alone → 401), so the smoke used a freshly signed
`initData` minted in-process from the bot token (token and signature never printed,
logged or committed) for the global admin account, plus `X-Chat-Id: -1005778012842`;
all calls `GET`.

| Call | Result |
|---|---|
| `GET /api/shop/catalog` | **200**; **6** products — keys `avatar, image_generation, moderation, personality, personality_vote, task`, all `enabled=true`, **6/6** with `price_label`; `checkout={"state":"open","paid":true,"free":true,"admin_bypass":true,"reason":null}` |
| `GET /api/shop/admin/overview` | **200**; `chat_id=-1005778012842`, `currency=XTR`, `checkout.state=open`, `ok=true`; blocks `products`, `kpi`, `finance`, `settings`, `orders`, `replacements` present; `settings.auction` = enabled, factor 2000 ms, products personality+avatar |
| Post-smoke tables | `shop_service_claims=0`, `shop_replacements=0`, `shop_panel_drafts=0`, `shop_orders=4`, `shop_votes=0`, `action_grants=4` — unchanged |

## 7. Disk

| Metric | Value |
|---|---|
| `df -h /` | 99 G total, 58 G used, **36 G free** (62 %) — unchanged by the deploy (new guard backup replaced the rotated one) |
| `manage.py disk audit` | `db_backup: count=1 bytes=7 919 960 064 (7.4 GiB)`; `deploy_backup: count=2 bytes=14 524 817 408 (13.5 GiB)`; forecast ≈ 37.2 GiB/30 d |
| `manage.py disk cleanup` (dry-run) | candidates 0, bytes 0 |
| `manage.py disk cleanup --apply` | `deleted=0 bytes_freed=0 skipped=0 errors=0` — all items sit inside the deploy-pool `keep=2` policy |

No manual deletion. The pre-migration snapshot `pre_migration_20261203_001206.db`
(7.4 GiB) is retained as the rollback copy; the previous `pre_migration_20261202_215803.db`
was rotated out by the existing deploy-pool retention (keep = current + previous deploy
backup), not by hand.

## 8. Rollback (exact)

After v59 a **code-only revert is NOT a schema rollback**. Two valid paths:

**A. Forward-fix (preferred):** deploy a newer reviewed ref on top of `4f1917d19`; v59 is
additive, so any v59-aware build rolls forward without data work.

**B. Full rollback (code + pre-migration DB):**

```bash
systemctl stop admin_bot
cd /var/www/admin_bot
git checkout -B release/2.58.298 33c3bff536fa560e5c22d3148d83e8ee4bdc23a9
mkdir -p rollback-258299
mv local_database.db local_database.db-wal local_database.db-shm rollback-258299/ 2>/dev/null
cp pre_migration_20261203_001206.db local_database.db
chown adminbot:adminbot local_database.db    # service user is adminbot; file mode 640
systemctl start admin_bot
# verify: user_version=58, APP_VERSION 2.58.298, /healthz 200
```

- PG (`bot_settings`) needs no restore: 566 rows / md5 / `max(updated_at)` unchanged.
- `.env` unchanged; nothing to revert there.
- Data written after the guard snapshot (`00:12:06`) is not in the backup. The bot was
  migrating and not serving Telegram traffic until health returned at `00:21:23`, so the
  exposed window is the post-migration serving window only — a normal, disclosed limit.

## 9. Deviations / notes

1. **Briefed tip vs deployed HEAD.** Product candidate `edf1f2336` is the reviewed
   product; deployed HEAD `4f1917d19` adds exactly the two `plans/reports/` documents
   (assembly + review r2, 257 insertions / 31 deletions). No product, test or config
   byte differs — deployed tree `167f9b3f…` = product tree `5f486df8…` + those docs.
2. **Docs commit above the deployed HEAD.** This delivery report is committed on
   `release-2-58-299` after the deploy, so the branch tip moves one docs-only commit
   above the verified runtime HEAD. The running code remains `4f1917d19`.
3. **Guard-backup rotation.** The 2.58.298-era `pre_migration_20261202_215803.db` was
   removed by the existing deploy-pool retention during this deploy; the current v58
   snapshot (`pre_migration_20261203_001206.db`) is the rollback copy and was read back
   successfully.
4. **Pre-existing untracked files** on the host (`.cache/`,
   `pre_migration_20261201_214957.db-journal`) were left untouched.
5. **No agent temp files on the host.** All verification scripts were streamed over
   stdin; `/tmp` contains only older unrelated scripts from previous sessions
   (`deploy_main.sh`, `d258215*.sh`, …), which were not touched.
6. **Pre-existing warnings** (`SmartModule: embedding generation not serviceable`) are
   present 60 times before this deploy; recorded as incidental, not a regression.
7. No secrets (bot token, `initData`, signature, API hash, DB DSN) were printed, logged,
   written to a file or committed.
