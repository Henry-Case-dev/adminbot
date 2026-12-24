# Release 2.58.387 — audit corrective on production 2.58.386 P0 hotfix

Task: `AUDIT-385-RELEASE-2.58.387` (delivery/independent test executor;
Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot`.

- Owner requirement: `plans/owner_inputs/2026-12-23-audit-2.58.385-corrective.md`,
  retaining `plans/ADMINBOT-P0-GROUP-DELIVERY-AND-FREE-PRICING.md` and
  amendment `plans/owner_inputs/2026-12-24-p0-group-delivery-amendment.md`.
- Production base / rollback target: `9568103ae45a0e15623045dc577271fd38e99e15`
  (2.58.386, branch `release/2.58.386-final`).
- Reviewed integration candidate: `0496555b8b07f65f9ee1cdceea535bbbe8cc5335`
  (`release/2.58.386-audit`; product code identical to
  `24a93c30fb05aa6c6f4485b8112e17efb24a3bb4`); audit evidence in
  `evidence/audit-2.58.385-corrective/`, P0 evidence in
  `evidence/p0-group-delivery-free-pricing/`.
- Release metadata commit: `1eeff34bc80e82d3479beb78683f0446c14bb0ae`
  (tree `9152d03c81624cbe2931576de959decd0e0e8b4f`), branch
  `release/2.58.387-final`, pushed fast-forward to origin.
  **Product runtime is identical to `0496555b8`**; metadata-only changes:
  `config/settings.py` (`APP_VERSION`), `CHANGELOG.md`, `README.md`,
  `plans/docs/param-registry-round1025.meta.md`,
  `tests/test_r04_04_qrng_matrix.py` version fixture, `evidence/`.
  No product handler/service/web/prompt/personality/settings/PERMsoc change;
  no schema migration (67/56/55).

## Delivered scope

- **Audit corrective:** attribution/topic grounding (A1/A2/E1/E3), order-bound
  continuations / checkout verification / cross-chat link context / deferred
  applied-proof resume (C4/E5), deletion publication-time and pending-delivery
  collision guard (D5), M3 media-over-action-mute fully-covered refusal and
  deferred-after-mute with applied-effect proof, C1–C2 chart provenance/units/
  gaps.
- **Retained 2.58.386 P0 hotfix:** group-origin ephemeral personal menus in
  source chat/topic with public actions/results, technical-DM-only fallback,
  unified free pricing (missing applicable price = free 0 Stars, corrupt
  price/mode = `INVALID` and blocked), paid tariffs/privileges preserved.
- **Unchanged:** owner prompts, Personality Core/Style/Expression, settings,
  tariffs, rights, PERMsoc; schema `67/56/55`.

## Deployed result

- Production HEAD `1eeff34bc80e82d3479beb78683f0446c14bb0ae`, tree
  `9152d03c81624cbe2931576de959decd0e0e8b4f`, branch
  `release/2.58.387-final`, tracked dirty 0; product runtime diff vs
  `0496555b8` empty; manifest `.deploy/release.json` version `2.58.387`,
  deployed_at `2026-12-24T10:38:47.969534Z`, previous `9568103ae` /
  `2.58.386`.
- One controlled `systemctl restart admin_bot` 2026-12-24
  10:38:47–10:38:57 UTC, rc 0, new MainPID `130575`, NRestarts 0,
  ExecMainStatus 0, active/running, user `adminbot`.
- Local and public `/healthz` HTTP 200 `Cache-Control: no-store`,
  body `{"status":"ok","version":"2.58.387"}`.
- Schema unchanged: SQLite `user_version=67`, user tables 179, filtered schema
  objects 393, raw `sqlite_master` objects 515, `schema_migrations=56`
  (max 67), startup `pending=[]`; no migration ran. All key SQLite and PG
  counts and `.env` metadata identical pre==post.
- Disk 99G / 38G used / 56G avail (41%); `manage.py disk cleanup --apply`
  deleted 0 bytes.
- Logs: no error/traceback in changed modules (new PID 130575). Known
  pre-existing IBM `random.source` `TASK_FAILED` (`permission_denied`)
  appeared once at 10:39:10 (same category in pre-restart journal). Two
  aiogram update exceptions and closed-database/`no active connection` errors
  occurred in the **old** PID 104068 during graceful shutdown 10:38:47–10:38:53
  before new PID start; two `INCIDENT opened` events (`qnd.event`,
  `asap8b01`) logged in new PID at 10:40:15, consistent with those aborted
  in-flight updates. Late window after 10:40:30: 0 errors/tracebacks.

## Live vs isolated vs UNVERIFIED

- **LIVE read-only on deployed production commit/config:**
  `deploy_pricing_live.json` — real production PostgreSQL settings read
  read-only and evaluated by deployed `ShopCatalog` for moderation target chat
  (alias `bb8fd239`, migration `applied`): kick `PriceState.CONFIGURED`,
  `price_xtr=0`, `pricing_source=ConfigSource.DEFAULT_FREE`, `payment_mode=free`;
  ordinary user offer `can_purchase=true`, `price_kind=free`,
  `authorization_options=[ZERO_PRICE]`, `reasons=[]`; global kick `CONFIGURED`,
  0, `DEFAULT_FREE`. No writes, messages, Stars.
- **LIVE read-only deployed audit-module integrity:** `deploy_audit_modules.json`
  — 17 changed/audit modules imported successfully and key audit symbols
  present; audit test files present. No writes/external effects. Full behavior
  semantics are proven by reviewed isolated evidence (product runtime identical
  to accepted integration).
- **Local release metadata checks:** `py_compile config/settings.py` OK;
  `git diff --check` clean; `tests.version_contract.assert_version_contract()`
  → `VERSION_CONTRACT_OK 2.58.387`;
  `tools/gen_param_registry_round1025.py --check` → `CHECK OK`;
  `tests/test_release_manifest.py` 20 passed;
  `tests/test_r04_04_qrng_matrix.py` 29 passed; product-code diff vs
  `0496555b8` empty.
- **UNVERIFIED live Telegram user journey:** no authorized Telegram Web
  session/gateway/native browser in this executor container
  (`gateway_cli --mode local status` → `network_unavailable`/
  `endpoint_stale`; no DISPLAY/E2E env/listeners). Details/next safe step in
  `deploy_telegram_e2e_availability.json`. No owner session, Telethon, live
  messages or production chat writes attempted.
- **UNVERIFIED natural-LLM C1–C2** research/chart scenario remains UNVERIFIED
  as documented in `evidence/audit-2.58.385-corrective/`; deterministic
  evidence is not claimed as live LLM proof.

## Rollback

Checkout `9568103ae45a0e15623045dc577271fd38e99e15` (2.58.386) as `adminbot`,
one controlled `systemctl restart admin_bot`, confirm `/healthz` version
`2.58.386`. No schema migration in this release, so no schema downgrade/
restore needed; `.env`/DB/data/config preserved.

Detailed pre/deploy/post facts and comparison: `DEPLOY_FINAL.md`,
`deploy_pre_summary.json`, `deploy_post_summary.json`,
`deploy_state_compare.txt`, `release_identity.txt`.
