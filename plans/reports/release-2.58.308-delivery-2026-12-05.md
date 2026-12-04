# Release 2.58.308 — delivery record (2026-12-05)

- Candidate / deployed commit: `9c4caa67e4624da74f76ff4beec73e6c13bf3000`
- Previous: `8fcc95279c769c00c178419557255c1d13d8dc97` (2.58.307)
- Independent review: `3ed02be73` — `plans/reports/review-release-2.58.308-2026-12-05.md` (APPROVED_FOR_DEPLOY)
- Release branch on host: `release/2.58.308` (fetch + checkout freeze, tracked-dirty 0)

## Manifest (written before the single restart)

```json
{"deployed_at":"2026-12-04T13:35:18.762023Z","deployed_sha":"9c4caa67e4624da74f76ff4beec73e6c13bf3000",
 "dirty_tracked":false,"effect":"deploy","previous_sha":"8fcc95279c769c00c178419557255c1d13d8dc97",
 "previous_version":"2.58.307","release_branch":"release/2.58.308","schema":1,"version":"2.58.308"}
```

## Drain precondition (read-only, before checkout)

`open_paid_without_exec=0`, `executing=0`, `queued/running jobs=0`. Orders 30 (delivered 22, cancelled 8), grants 30, directives 21, ledger 0 — nothing to finish or cancel.

## Restart and identity

- One `systemctl restart admin_bot`, rc=0, `active/running`, `MainPID=3842729`, `NRestarts=0`, `ExecMainStatus=0`, started 13:35:20Z.
- `deploy_identity.collect_identity()` → `verified_deployed`; `deployed_sha = checkout_sha = 9c4caa67e`; `dirty=false`; `manifest_stale=false`; `conflict=[]`; version provenance `2.58.308 / 2.58.308 consistent=true`.
- APP_VERSION `2.58.308`; HEAD after all checks `9c4caa67e`, tracked-dirty 0.

## Health, schema, seals, settings

- Local `127.0.0.1:8000/healthz` 3× 200; public `https://admin-bot.duckdns.org/healthz` 200 `{"status":"ok","version":"2.58.308"}`.
- Schema: `PRAGMA user_version=59`, `schema_migrations` 48 / max 59, no pending DDL; `services/database.py` blob `afd16c5dbf6e4eee6033b45f0888783196693fe2` byte-identical to base; constants 52 / 54 / 59.
- Seals on the live candidate: `factory_set_fingerprint() = 2ab692443855`, `seal_integrity() = {}`.
- `.env` unchanged: 8248 B, mtime 1796190109, sha256[:16] `35d55427e1fc6651` (matches 2.58.307 evidence).
- `bot_settings`: 566 rows; the only change is the factory activation of the new L1 planner canon (`release=evol-016-cutover, block=direct.base.l1_planner, action=activate, detail=factory_activate, rev=rev:c8375bf46cf0, blocks=116 changed=1 retired=0`) — part of this release, not a user-setting reset.

## Journal and disk

- Since restart: 0 HTTP 500, 0 INCIDENT, 0 CRITICAL.
- ERROR 3: two `anticliche sources_unavailable/wikipedia` (external source, pre-existing class) and one `background/shop_natural_purchase` LLM timeout within the module's 8 s budget — not a checkout or delivery path.
- Two `shop_vote_lifecycle` tracebacks ending in `database is locked`: pre-existing residual, the same tracebacks occur 54 times in the 2.58.307 window (before restart), not a regression of this release.
- Disk: `/` 99G, free 36G (63%); `disk audit` total 21.2 GiB (db_backup 1×7.7 GiB, deploy_backup 2×13.5 GiB); `disk cleanup --apply` deleted 0, deploy keep=2 respected.

## Live checks in «Тестовая» (agent-run via the canonical gateway, attach mode, durable profile, chat `-1005778012842`)

- Delivery shape multi: reply to card 352 produced three separate messages in order (353, 354, 355) — not merged. Own message 352 deleted.
- Pre-payment clarification, Telegram panel: `Сделай` → card 380 «Что именно сделать? Уточни поручение.» + «Звёзды пока не списаны», no confirm buttons; at that moment orders 30 unchanged, invoiced 0, grants 30, directives 21, stage `awaiting_clarification`. Answer 382 → preview, still 0 orders / 0 invoices. Explicit confirm → exactly one order `30cd07d13dd8436f884cb741b07d194e`, `task`, `zero_price`, `delivered`, execution `md1_10355462725c434b8f6c226fe13b1075`; bot delivered greeting 383. Ledger 0.
- Pre-payment clarification, web checkout (real production route): `POST /api/shop/checkout` with a signed TMA initData of the test account and the canonical `X-Chat-Id`, incomplete `Сделай` → `clarification_required`, parameter `other`, orders 31 unchanged, invoiced 0. Repeat with the answer → `authorized_unpaid`, exactly one order `bbeecf35d54b4ae69dc61be8e9c2200e`, `task`, `zero_price`, `delivered`, execution `md1_d3412be0281143bf9894436b1d6ccda1`, orders 32, invoiced 0, ledger 0; bot delivered greeting 385. Mini App UI was not automated (the gateway does not drive it); the real production HTTP route with a real TMA signature was used, not a mock.
- Ordinary reply smoke: reply to a bot message → single answer 386.
- Cleanup: all own messages removed (`351,352,356,359,360,361,364,365,368,369,371,373,374,377,378,381,382,384`; 356 was already absent; repeat cleanup confirmed 359–361). Bot and owner messages untouched. No paid image generation. Gateway and the E2E Chrome were stopped, temporary probe/log files removed, durable profile preserved.

## Residual artifacts

Two free test orders in the canonical test chat: `30cd07d…` and `bbeecf35…`, both `task`, `zero_price`, `delivered`, ledger 0, no real Stars. No active directives or orders.

## Rollback

Not used. Readiness: `8fcc95279` is an ancestor of HEAD and present in the checkout; `database.py` byte-identical, schema v59 unchanged, so code-only rollback via `git checkout -B release/2.58.307 8fcc95279` + `tools/release_manifest.py --effect rollback` + one restart, with the prompt canon reverting through the existing `ACTIVE → SC13 → SC12 → SC0` chain.

## Limitations

- Web checkout was verified on the real production HTTP route, not by clicking the Mini App UI; the Telegram panel was verified through the live UI via the gateway.
- `shop_vote_lifecycle` database-locked tracebacks are a pre-existing residual, confirmed in the 2.58.307 window.
- Long-term phrasing/personality quality was not assessed and is not a criterion of this acceptance.
