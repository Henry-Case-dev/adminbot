# Release 2.58.386 — P0 group delivery and free pricing hotfix

Task: `P0-RELEASE-2.58.386` (DevOps delivery; Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot`.

- Owner requirement: `plans/ADMINBOT-P0-GROUP-DELIVERY-AND-FREE-PRICING.md`,
  amendment `plans/owner_inputs/2026-12-24-p0-group-delivery-amendment.md`.
- Production base: `4ca7ea6f07f97ca1148653d16625b1392bcc2627` (code identical to
  deployed `e01594fa290e41404bebf38818541b4145aa97bd`, 2.58.385).
- Reviewed candidate: `1735c69c001c2639e517a599897b32d8b6929510`
  (independent review `READY_TO_SHIP`, both blockers closed; 51 focused tests,
  probes exit 0; see `evidence/p0-group-delivery-free-pricing/`).
- Release metadata commit: `9568103ae45a0e15623045dc577271fd38e99e15`
  (tree `e07f7968c72eb0061ba7f0aee917118f5be6ff90`), branch
  `release/2.58.386-final`, pushed fast-forward to origin.
  **Product runtime is identical to `1735c69c001c2639e517a599897b32d8b6929510`**;
  metadata-only changes: `config/settings.py` (`APP_VERSION`),
  `plans/docs/param-registry-round1025.meta.md`, `tests/test_r04_04_qrng_matrix.py`
  version fixture, `CHANGELOG.md`, `README.md`, `evidence/`. No product
  handler/service/web/prompt/personality/settings/PERMsoc change; no schema
  migration (67/56/55).

## Deployed result

- Production HEAD `9568103ae45a0e15623045dc577271fd38e99e15`, tree
  `e07f7968c72eb0061ba7f0aee917118f5be6ff90`, branch
  `release/2.58.386-final`, tracked dirty 0; manifest
  `.deploy/release.json` version `2.58.386`, deployed_at
  `2026-12-24T09:15:57.096629Z`, previous `e01594fa2` / `2.58.385`.
- One controlled `systemctl restart admin_bot` 2026-12-24
  09:16:01–09:16:05 UTC, rc 0, new MainPID `104068`, NRestarts 0,
  ExecMainStatus 0, active/running, user `adminbot`.
- Local and public `/healthz` HTTP 200 `Cache-Control: no-store`,
  body `{"status":"ok","version":"2.58.386"}`.
- Schema unchanged: SQLite `user_version=67`, tables 180, schema objects 515,
  `schema_migrations=56` (max 67), startup pending=[]; no migration ran.
- SQLite key counts and `.env` stat/sha256 unchanged pre==post; PostgreSQL
  counts `bot_settings=589`, `bot_roles=4`, `bot_admins=4`, `chat_admins=1`,
  `chat_links=1`, `personas=2`, `prompt_revisions=253`,
  `prompt_activations=255`, `chat_profiles=4` (prompt max unchanged).
- Disk 99G / 38G used / 56G avail (41%); `manage.py disk cleanup --apply`
  deleted 0 bytes.
- Logs since restart: 338 lines, 0 error lines in changed modules; 1 known
  pre-existing IBM `random.source` TASK_FAILED (`permission_denied`) also
  present 10 times in the pre-restart 2026-12-24 journal (8 ERROR lines,
  5 traceback headers); no new product-module errors/tracebacks.

## Post-deploy verification (live vs isolated vs UNVERIFIED)

- **LIVE read-only on deployed production commit/config**:
  `checks/deploy_pricing_live.json` — real production settings from
  PostgreSQL evaluated by deployed `ShopCatalog` for the moderation target
  chat (alias `bb8fd239`, migration `applied`): kick `PriceState.CONFIGURED`,
  `price_xtr=0`, `pricing_source=ConfigSource.DEFAULT_FREE`,
  `payment_mode=free`; ordinary user offer `can_purchase=true`,
  `price_kind=free`, `price_xtr=0`, `authorization_options=[ZERO_PRICE]`,
  `reasons=[]` (previously on 2.58.385: INVALID/`action_price_missing`,
  blocked). No DB writes, messages, stars or external side effects.
- **Reused valid isolated proof for runtime semantics**: candidate
  `1735c69c` + `evidence/p0-group-delivery-free-pricing/` — 51 focused tests
  and probes covering group/topic ephemeral menu, no auto-DM fallback,
  zero-DM/zero-edit legacy paths, free 0 Stars order/zero ledger, public
  vote result/execution, corrupt price INVALID, paid neighbor/privilege
  preservation, duplicate callback/update idempotency. Product runtime tree
  on production is identical to that candidate.
- **UNVERIFIED live Telegram user journey**: canonical Telegram Web
  session/test account «LightBaller»/native browser/gateway is not available
  in this executor container (`gateway_cli --mode local status` ->
  `network_unavailable`/`endpoint_stale`, no DISPLAY/E2E profiles/ports).
  No live Telegram message/callback/vote/Stars action was performed; no
  owner personal profile used; Telethon not resumed. Exact Orchestrator
  top-level action is in `checks/deploy_telegram_e2e_availability.json`.
  Note: canonical «Тестовая» is a non-forum supergroup (`is_forum=false`);
  topic/ephemeral-in-topic live check needs an authorized forum test chat.
  Paid neighbor chat and negative vote outcome remain UNVERIFIED live
  (covered only by isolated evidence).

## Rollback

- Target: production 2.58.385 `4ca7ea6f07f97ca1148653d16625b1392bcc2627`
  (code identical to previously deployed `e01594fa2`, branch
  `release/2.58.385-final`), checkout as `adminbot`, one controlled
  `systemctl restart admin_bot`, verify `/healthz` version `2.58.385`.
- No schema change and no data migration in 2.58.386; rollback needs no
  schema downgrade and preserves data/config. Verified daily SQLite backup
  `local_database_current.db.zst` (`created_at 2026-12-24T00:14:12Z`,
  verified, `user_version=67`, integrity ok) exists; no restore needed for
  code-only rollback.
