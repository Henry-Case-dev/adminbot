# Release 2.58.386 — production deployment and verification

Task: `P0-RELEASE-2.58.386` (DevOps delivery; workflow finish by Orchestrator).
Target: `192.255.209.205:/var/www/admin_bot`.

Deployed commit: `9568103ae45a0e15623045dc577271fd38e99e15`
(tree `e07f7968c72eb0061ba7f0aee917118f5be6ff90`), branch
`release/2.58.386-final`; product runtime identical to independently reviewed
candidate `1735c69c001c2639e517a599897b32d8b6929510`.

Release metadata-only commit content:
- `config/settings.py`: `APP_VERSION = "2.58.386"` + concise hotfix summary.
- `plans/docs/param-registry-round1025.meta.md`: version/HEAD short updated.
- `tests/test_r04_04_qrng_matrix.py`: version fixture `2.58.385 -> 2.58.386`.
- `CHANGELOG.md`, `README.md`, `evidence/release-2.58.386-p0/`.
- Product code diff vs `1735c69c`: empty (verified locally and on production).
- No product behavior, prompts/personality/Style/settings/PERMsoc changes.

## Pre-deploy state (captured 2026-12-24T09:15:28Z)

- Git: HEAD `e01594fa290e41404bebf38818541b4145aa97bd`, tree
  `19e1e7f2584bc2336b0567146a76364129bf2a5a`, branch
  `release/2.58.385-final`, tracked dirty 0, untracked top-level 4 unchanged
  (`.cache/`, `Advanced`, `App`, `Apps`); `APP_VERSION = "2.58.385"`.
- Unit `admin_bot`: active/running, PID `3874343`, NRestarts 0,
  ExecMainStatus 0, start `2026-12-23 10:35:52 UTC`, user `adminbot`.
- Local `http://127.0.0.1:8000/healthz` and public
  `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`,
  body `{"status":"ok","version":"2.58.385"}`.
- `.env` metadata `adminbot:adminbot` mode 600 8348 B mtime `1796554147`
  sha256 `cd9a6260b8e2e122924a2b493410e2d49beec9f49ad51ab1d723872b6d934442`;
  `local_database.db` `adminbot:adminbot 640`; `media` `adminbot:adminbot`.
- SQLite `user_version=67`, tables 180, schema objects 515,
  `schema_migrations=56` max 67. Counts: `action_directives=69`,
  `obligation_effects=32`, `shop_orders=92`, `shop_order_events=719`,
  `shop_panel_drafts=217`, `shop_panel_windows=0`,
  `shop_panel_deliveries=4`, `shop_panel_links=0`, `shop_votes=49`,
  `shop_vote_ballots=117`, `shop_vote_events=313`, `shop_idempotency=627`,
  `shop_ledger=0`, `tg_chat_membership=90`, `self_diag_samples=7736`,
  `mca_random_batches=15`, `mca_random_draws=10167`.
- Disk `/dev/vda1` 99G, 38G used, 56G avail (41%).
- Verified daily SQLite backup present: `local_database_current.db.zst`
  created/verified `2026-12-24T00:14:12Z`, `user_version=67`,
  `integrity_check=ok`, size 2,778,109,508 B, sha256
  `5e2a3327876d60a1832dd8a1d1cf7325fa7b3f607dff63855c7741b97f8f5ab3`.

## Deploy actions

1. As `adminbot`: `git fetch origin release/2.58.386-final` fetched
   `9568103ae45a0e15623045dc577271fd38e99e15`; ancestry checks confirmed
   deployed `e01594fa2`, reviewed candidate `1735c69c0`, base `4ca7ea6f0`
   are ancestors.
2. Exact checkout as `adminbot`:
   `git checkout -B release/2.58.386-final 9568103ae45a0e15623045dc577271fd38e99e15`;
   HEAD/tree/branch exact; tracked dirty 0; untracked 4 unchanged; `.env`,
   `local_database.db`, `media` ownership/mode preserved; `APP_VERSION` line
   `2.58.386`; runtime diff vs candidate empty.
3. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: deployed_sha `9568103ae45...`, version `2.58.386`,
   previous_sha `e01594fa290e...`, previous_version `2.58.385`,
   effect `deploy`, release_branch `release/2.58.386-final`, deployed_at
   `2026-12-24T09:15:57.096629Z`, dirty_tracked false, schema 1; rc 0.
4. One controlled `systemctl restart admin_bot` 09:16:01Z; new MainPID
   `104068`, start `2026-12-24 09:16:05 UTC`, NRestarts 0, ExecMainStatus 0,
   active/running, user `adminbot`.

## Post-deploy state (captured 2026-12-24T09:17:34Z)

- Local and public `/healthz` HTTP 200, `Cache-Control: no-store`,
  `{"status":"ok","version":"2.58.386"}`.
- HEAD `9568103ae45a0e15623045dc577271fd38e99e15`, tree
  `e07f7968c72eb0061ba7f0aee917118f5be6ff90`, branch
  `release/2.58.386-final`, tracked dirty 0, untracked top-level 4 unchanged.
- Schema unchanged (`user_version=67`, tables 180, schema objects 515,
  migrations 56); startup log `pending=[]`, `migrations: complete |
  user_version=67`; all SQLite counts equal pre==post; `.env` stat/sha256
  unchanged; PostgreSQL counts equal expected values, prompt activation max
  unchanged `2026-12-23 08:36:49.103052+00:00`.
- Disk unchanged 99G/38G/56G (41%); `manage.py disk cleanup --apply`
  deleted 0 bytes.
- Logs since restart: 338 lines, 1 ERROR line and 3 traceback headers from
  known pre-existing IBM `random.source` TASK_FAILED (`permission_denied`),
  same operation_id appears 10x in pre-restart 2026-12-24 logs (8 ERROR,
  5 traceback); changed-module error/traceback lines 0.

## Live post-deploy product probe (read-only, deployed code + real config)

`checks/deploy_pricing_live.json`: read-only PostgreSQL SELECT of
`bot_settings`/`chat_profiles` and deployed `ShopCatalog` evaluation for the
production moderation target chat (alias `bb8fd239`, migration `applied`):
- kick effective: `PriceState.CONFIGURED`, `price_xtr=0`,
  `pricing_source=ConfigSource.DEFAULT_FREE`, `payment_mode=free`,
  `pricing_issue=null`;
- ordinary user offer: `can_purchase=true`, `price_kind=free`, `price_xtr=0`,
  `authorization_options=["AuthorizationSource.ZERO_PRICE"]`, `reasons=[]`;
- global kick: `PriceState.CONFIGURED`, `price_xtr=0`, `DEFAULT_FREE`.
Before fix on 2.58.385: `INVALID/action_price_missing`, blocked. No writes,
messages or Stars.

## Live Telegram E2E

UNVERIFIED live: no authorized Telegram Web session/gateway/native browser in
this executor container (`gateway_cli --mode local status` ->
`network_unavailable`/`endpoint_stale`; no DISPLAY/E2E env/listeners).
Isolated candidate evidence (`evidence/p0-group-delivery-free-pricing/`)
remains valid for runtime semantics; production runtime tree equals candidate.
Details and exact top-level next step:
`checks/deploy_telegram_e2e_availability.json`. No owner personal session or
Telethon used; no live messages sent. Canonical «Тестовая» is not a forum
(`is_forum=false`); topic live check requires an authorized forum test chat.

## Rollback

Checkout `4ca7ea6f07f97ca1148653d16625b1392bcc2627` (2.58.385; code identical
to previously deployed `e01594fa2`) as `adminbot`, one controlled
`systemctl restart admin_bot`, confirm `/healthz` version `2.58.385`.
No schema migration in 2.58.386, so no schema downgrade/restore needed;
`.env`/DB/data/config preserved.
