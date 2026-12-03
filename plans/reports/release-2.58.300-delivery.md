# Delivery — Adminbot 2.58.300 (production)

Date: 2026-12-03 01:31–01:36 UTC
Target: `192.255.209.205:/var/www/admin_bot` (unit `admin_bot`, branch `release/2.58.300`)
Content: dynamic shop panel (live `/shop` state, per-product live states, honest replaced/refund
history, history pagination, claim release on canonical close), free-preview copy without Stars
for zero price, shop header using the bot character name with safe fallback. Code-only.

## 1. Deployed candidate

| Item | Value |
|---|---|
| Deployed ref (branch tip) | `717ca6e02f1ab2b856b4143e48b19095c7151e7c` (`release-2-58-300`) |
| Deployed tree | `2c6eecaf16541581813cd65c2b658f77bec012db` |
| Product commit / tree | `226be14e1deb41896191ade2f968bec8d8b46a0c` / `7f584350ec63c882ff05fc1bcf20dd6e74915e64` |
| Commits above product | 4, all docs-only (`plans/reports/release-2.58.300-assembly.md`, `...-review.md`) |
| Review | `plans/reports/release-2.58.300-review.md` (`717ca6e02`) — APPROVED_FOR_RELEASE_PREPARATION, no blocking finding |
| APP_VERSION | `2.58.300` |
| Publish | `git push -u origin release-2-58-300` (new branch, non-force) |

Local identity was verified before deploy: clean tree, `4f1917d19` is an ancestor
(`merge-base --is-ancestor` exit 0), 17 commits since base, product tree `7f584350` present in
history, `services/database.py` and `services/param_catalog.py` byte-identical to base.

## 2. Pre-state (2.58.299)

| Item | Value |
|---|---|
| HEAD / tree | `4f1917d19ab6642a36e0efd78a183b4a9603ec99` / `167f9b3f008a3ca168de98f4bfdd530b65f7a6a7` |
| APP_VERSION | `2.58.299` |
| Unit / NRestarts / boot | active / 0 / 2026-12-03 00:22:41 UTC |
| `PRAGMA user_version` | 59 |
| PG `bot_settings` | 566 rows, md5 `66d1afc7811c0b4ea039004707d5b2f3` |
| `.env` | 8248 bytes, sha256 prefix `35d55427e1fc` |
| Param registry | 703 (expected 703) |
| `pre_migration_*.db` | `pre_migration_20261203_001206.db` only |
| Local / public healthz | 200 `2.58.299` / 200 `2.58.299` |
| Disk | 99G total, 58G used, 36G free, 62% |
| Git status | 2 pre-existing untracked entries (`.cache/`, `pre_migration_20261201_214957.db-journal`), left untouched |

## 3. Deploy

`git fetch origin release-2-58-300` → guard `FETCH_HEAD == 717ca6e02` → `git checkout -B release/2.58.300 717ca6e02`
→ `systemctl restart admin_bot` once. No migration step was needed: the startup migration runner logged
`[database] migrations: start | current user_version=59 | pending=[]` and **no** `migration backup-guard`
line, so no DDL ran and no new `pre_migration_*.db` was produced.

## 4. Verification (actual runtime, after restart)

| Check | Result |
|---|---|
| HEAD / tree / branch | `717ca6e02` / `2c6eecaf` / `release/2.58.300` |
| APP_VERSION | `2.58.300` |
| `python -m compileall` equivalent boot | clean import, no ImportError |
| Migrations | `current user_version=59 | pending=[]`; no backup-guard; no new `pre_migration_*.db` |
| `PRAGMA user_version` / migration book | 59; v52…v59 rows intact (`action_grants_v52` … `shop_claims_v59`) |
| Local `/healthz` | 200 `{"status":"ok","version":"2.58.300"}` (ready 14 s after restart) |
| Public `https://admin-bot.duckdns.org/healthz` | 200 `{"status":"ok","version":"2.58.300"}` |
| Unit | `active`, `NRestarts=0`, active since 01:33:16 UTC, stable through 01:36:18 UTC |
| Journal (new boot) | 0 ERROR/CRITICAL, 0 ImportError, 0 HTTP 500 |
| PG `bot_settings` | 566 rows, md5 `66d1afc7811c0b4ea039004707d5b2f3` (identical) |
| PG `bot_admins` / `chat_profiles` | 3 / 4 (identical) |
| `.env` | 8248 bytes, sha256 prefix `35d55427e1fc` (identical) |
| Param registry | 703 (expected 703) |
| Shop tables (SQLite) | `shop_service_claims` 0, `shop_replacements` 0, `shop_orders` 4, `shop_panel_drafts` 0 — unchanged after smoke |
| Disk | 36G free, 62% used; `manage.py disk audit` OK; `disk cleanup --apply` deleted=0; deploy/daily backup pool unchanged |

Journal note (honest): the new boot contains one `Traceback`, which is the known
`[shop-vote] lifecycle tick failed → sqlite3.OperationalError: database is locked` WARNING from
`shop_vote_lifecycle._loop`/`expire_sessions` during the boot burst (loop lag 5.9 s, 8 GB DB).
It is **pre-existing and not a regression**: the 2.58.299 boot window (00:23–01:33, same day) logged
18 such ticks / 26 tracebacks at identical file:line, and `services/shop_votes.py` /
`shop_vote_lifecycle.py` are untouched by this delta. The tick recovers on the next pass.

## 5. Character-name header — real production proof

The reviewer could not reach this from the office environment. Read-only, on the production host:

- `getMe` with the live bot credentials → `ok=True`, `first_name="Базовичок"`.
- The deployed `services/shop_panel.shop_title()` run on the host with that value returns
  `🛒 <b>Магазин Базовичка</b>`; with an empty source it returns `🛒 <b>Магазин</b>` (safe fallback).
- Code path: `handlers/shop_panel.py::_character_name()` reads `Bot._me.first_name` (fallback
  `bot.me()`), and both `/shop` entry points (`message` and `callback` handlers) pass it as
  `bot_name=` into `home_view()` → `shop_title()`. No `Adminbot` label exists in the title path.

No message was sent to the owner's working chat; a live panel render was therefore not produced, and
the proof is the real profile `first_name` plus the deployed render function and call path.

## 6. Read-only smoke (test chat `-1005778012842`, TMA signature generated on host)

| Endpoint | Result |
|---|---|
| `GET /api/shop/catalog` (`X-Chat-Id: -1005778012842`) | 200; 6 products (`personality`, `task`, `moderation`, `personality_vote`, `avatar`, `image_generation`); `checkout = {state: open, paid: true, free: true, admin_bypass: true, reason: null}`; `auction.enabled = true`; every product `price_state=configured`, `price_semantics=free_zero`, `price_label="Бесплатно"`, `enabled=true`, `availability.state=available`, `executor_available=true` |
| `GET /api/shop/admin/overview` (global-admin role) | 200; keys include `products`(6), `orders`(4), `replacements`, `settings`, `finance`, `kpi`, `checkout`, `emergency`, `actions` |

No Stars payment and no purchase were made; shop tables were identical before and after the smoke.

## 7. Rollback (code-only, same v59 schema)

```bash
cd /var/www/admin_bot
git checkout -B release/2.58.299 4f1917d19ab6642a36e0efd78a183b4a9603ec99
systemctl restart admin_bot
```

Verify after rollback: `/healthz` (local 8000 and public) reports `2.58.299`, unit `active` with
`NRestarts=0`, `PRAGMA user_version=59` and `pending=[]` (no migration runs, no new
`pre_migration_*.db`), `bot_settings` 566 rows/md5 `66d1afc…`, `.env` unchanged, registry 703.
Schema is unchanged by this release, so no data rollback is required.

## 8. Deviations and limits

- Deployed branch tip `717ca6e02` (not `bdba1b015`): one further docs-only commit (the approved review
  report) landed on `release-2-58-300` after the brief was written. Product code is identical
  (`226be14e1` / tree `7f584350`); only `plans/reports/release-2.58.300-review.md` differs.
- `pre_migration_20261203_001206.db` (00:12 UTC) predates this deploy and belongs to the 2.58.299
  release; it was left in place. `disk cleanup --apply` found nothing eligible to delete (deploy pool
  keep=2 already satisfied) — no backup was removed by this delivery.
- The panel header is proven from the real profile name + deployed renderer, not from a live
  `/shop` message (no messages were sent to owner chats by design).
