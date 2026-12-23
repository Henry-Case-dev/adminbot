# Release 2.58.383 — combined audit 23.12 + R06 closure + updated AGENTS: production deployment and verification

Task: `AUDIT-RELEASE-2.58.383` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release commit: `34cbf1fe1bc70ac72273575ff71310b621d6b49e`
(tree `09f2820b63576aac93352b617b259806e631018c`), branch
`release/2.58.383-final`; pushed to origin at this exact SHA before deploy.
This commit contains release metadata/docs/version/evidence; **product runtime
is identical to reviewed candidate `671ff615177e306be769f2605868c3a278c56b28`**
(tree `8b606373dc285ee79e6c2a29121360522f006ace`; integration branch
`release/2.58.383-audit` kept at that commit).
Previous production / rollback target: 2.58.382 product
`1602efbe8dab7059e883617ccd6dd8f444c9290f` (tree
`5e264f90a54a22dea47be3e64463bd1e54eb204f`), release ref
`3e84475432b4112badcddef9ee52347bc3fad49c`; earlier rollback 2.58.381
`f04fb2cd18b54e0c87895fe8302ced9f8c2646c0` / ref
`ef156bd5ca0dc79eef1039b8a0af48c26b24fecd` remains present.
Post-deploy facts and check files are recorded on this evidence-only follow-up
commit of `release/2.58.383-final`; production remains deployed at `34cbf1fe1`.

Restart window: 2026-12-23 08:36:41–08:36:52 UTC, one controlled
`systemctl restart admin_bot` (new unit PID `3833206`, start
`Wed 2026-12-23 08:36:44 UTC`, rc=0); local and public `/healthz` ready with
version `2.58.383` at 08:36:52 UTC. Manifest `deployed_at`:
`2026-12-23T08:36:33.826784Z`.
No product behavior edits in release/deploy, no prompt/personality/Style/
settings/PERMsoc changes, no real product-model/paid calls or Telegram
messages/Stars sent by release executor, no DB restore, no force push.

## Pre-deploy state (2026-12-23 08:35:52 UTC)

- Git: HEAD `1602efbe8dab7059e883617ccd6dd8f444c9290f`, tree
  `5e264f90a54a22dea47be3e64463bd1e54eb204f`, branch
  `release/2.58.382-r06-audit`; tracked dirty 0; untracked 4
  (`.cache/`, `Advanced`, `App`, `Apps`).
- Unit `admin_bot`: active/running, MainPID `3782803`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 05:59:15 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.382"}`.
- SQLite: `user_version=66`, tables 173, `schema_migrations=55`; counts
  `action_directives=69`, `obligation_effects=32`, `shop_orders=92`,
  `shop_panel_drafts=215`, `shop_panel_windows=0`, `shop_panel_deliveries=0`,
  `shop_panel_links=0`, `shop_votes=49`, `shop_vote_ballots=117`,
  `shop_vote_events=313`, `shop_idempotency=627`, `shop_order_events=719`,
  `shop_ledger=0`, `tg_chat_membership=90`, `self_diag_samples=7442`.
- PostgreSQL: available, counts `bot_settings=589`, `bot_roles=4`,
  `bot_admins=4`, `chat_admins=1`, `chat_links=1`, `personas=2`,
  `prompt_revisions=251`, `prompt_activations=253`, `chat_profiles=4`;
  checkup prompt rows count 6, hash `1811b207…`; owner settings/prompts/
  personas hashes captured in `deploy_pre_summary.json`.
- Disk: `/dev/vda1` 99G, 37G used, 57G available (40%).
- Backup: existing verified snapshot `local_database_current.db.zst`
  2,728,557,810 B, uncompressed 15,472,488,448 B, `user_version=65`,
  purposes `deploy,pre_migration`; no backup/temp processes or snapshot temp
  files.

## Deploy actions

1. Remote `git fetch origin release/2.58.383-final` fetched exact branch
   commit `34cbf1fe1bc70ac72273575ff71310b621d6b49e` (tree
   `09f2820b63576aac93352b617b259806e631018c`); ancestry checks base 2.58.382
   `3e844754`, deployed product `1602efbe8`, reviewed candidate `671ff6151`,
   combined `399406308` all OK (`deploy_checkout_pre.txt`).
2. Exact checkout as `adminbot`: `git checkout -B release/2.58.383-final
   34cbf1fe1bc70ac72273575ff71310b621d6b49e`; result HEAD exact
   `34cbf1fe1`, tree exact `09f2820b6`, tracked dirty 0, untracked count 4
   and names unchanged pre==post; `.env` stat (`adminbot:adminbot`, 8348 B,
   mtime `1796554147`), `local_database.db` (`adminbot:adminbot`,
   15,570,010,112 B) and `media` preserved (`deploy_checkout_apply.txt`).
   `APP_VERSION` file line = `2.58.383`.
3. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: `deployed_sha=34cbf1fe1bc70ac72273575ff71310b621d6b49e`,
   `version=2.58.383`, `previous_sha=1602efbe8dab7059e883617ccd6dd8f444c9290f`,
   `previous_version=2.58.382`, `effect=deploy`,
   `release_branch=release/2.58.383-final`,
   `deployed_at=2026-12-23T08:36:33.826784Z`, `schema=1`,
   `dirty_tracked=false` (`MANIFEST_RC=0`).
4. One controlled `systemctl restart admin_bot` (window 08:36:41–08:36:52 UTC,
   rc=0; new MainPID `3833206`, start `2026-12-23 08:36:44 UTC`).

## Health / unit / logs

- Unit after restart: active/running, MainPID `3833206`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 08:36:44 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`; old PID `3782803` replaced.
- Local `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.383"}`; public
  `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`,
  same body (at 08:36:52 UTC; `deploy_restart.txt`,
  `deploy_post_summary.json`).
- Deployed git post: HEAD `34cbf1fe1`, tree `09f2820b6`, branch
  `release/2.58.383-final`, tracked dirty 0, untracked 4 unchanged.
- Schema: SQLite `user_version=66`, `schema_migrations=55` unchanged (schema
  constants `66/56/55`); no migration executed (`migrations: complete |
  user_version=66 | total 0.0s`). Startup of the reviewed combined code lazily
  created 5 additive runtime tables via `CREATE TABLE IF NOT EXISTS`
  (`telegram_event_ingress`, `chat_context_links`, `shop_message_deletions`,
  `shop_message_deletion_grounds`, `shop_moderation_rule_events`; tables
  173→178) without changing `user_version`/migration count; existing tracked
  table counts unchanged and old 2.58.382 code ignores these extra tables, so
  code-only rollback remains safe without DB downgrade.
- PostgreSQL/state: all tracked counts equal pre==post (`bot_settings=589`,
  `bot_roles=4`, `bot_admins=4`, `chat_admins=1`, `chat_links=1`, `personas=2`,
  `chat_profiles=4`); `bot_settings`/roles/admins/links/personas/chat_profiles
  hashes unchanged; checkup prompt rows count 6 hash unchanged. Only expected
  startup prompt updates: `prompt_revisions` 251→253 and `prompt_activations`
  253→255 — exactly two reviewed technical factory shop prompts
  `shop.moderation.intent` (`rev:455f47d63660`, sha12 `b7928def15b4`,
  `fac:141a94c4717b`) and `shop.task_plan` (`rev:1bfc19fe83a1`, sha12
  `d1e10dd1ca57`, `fac:c5b2a2959f5d`), origin `factory`, release
  `evol-016-cutover`, applied 08:36:49 UTC (`deploy_prompt_startup_diff.txt`).
  No owner prompt/personality/Style/settings/PERMsoc changes.
- SQLite tracked table counts all equal pre==post; only `tg_chat_membership`
  content hash changed at equal count 90 during the live restart window
  (runtime membership update, not schema/settings/orders); all other selected
  table hashes equal.
- Sanitized journal since 08:36:41 UTC (`deploy_log_summary.txt`): 453 lines,
  traceback headers 0, ERROR lines 0, WARNING lines 4 (vision capability probe
  ×2 / vision media / smart_archive embedding superseded warning), changed
  module error/warning/traceback lines 0. Startup markers: migrations
  complete user_version=66, Database initialized, Bot started, webapp lifespan
  started pg_available=True.

## Web shell / assets / CSP / version / chat-links UI

`deploy_post_web_checks.json` (`ok=true`, problems 0):

- Local/public `/healthz`: 200, `no-store`, `{"status":"ok","version":"2.58.383"}`.
- Local/public `/web/`: 200, `Cache-Control: no-cache, no-store,
  must-revalidate`, CSP header present, shell parity equal (same SHA-256
  `bf25099b0a9be1b4e9f125eebf405b46011f69bf2cef2a341f0bce9e0e6a96ab`,
  1,901,824 bytes), `<meta name="app-version" content="2.58.383">`, no
  `__APP_VERSION__` placeholder; 22 versioned assets all local==public with
  immutable cache and matching disk bytes (except `/static/app.css`, whose
  runtime route substitutes the version into the disk template; served
  local==public SHA `5512c4b75329…`, disk raw `8d7f8343…`, expected).
- Deployed shell has `data-chat-links-panel`; deployed versioned `web/app.js`
  contains `/api/access/chat_links` and UI panel wiring.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`,
  `/api/access/chat_links`: HTTP 401 with `Cache-Control: no-store` local and
  public.

## Deployed code presence

`deploy_code_presence.txt`: deployed HEAD/tree exact; 20 key product files
sha256 equal release commit (`services/chart_renderer.py`, `chat_links.py`,
`event_ingress.py`, `action_runtime.py`, `capability_catalog.py`,
`tool_schemas.py`, `shop_moderation_intent.py`, `addressee_resolution.py`,
`shop_window_delivery.py`, `direct_chat_service.py`, `managed_directives.py`,
`media_send.py`, `shop_task_plan.py`, `universal_capabilities.py`,
`web/api/chat_links.py`, `web/app.js`, `web/index.html`, `config/settings.py`,
`services/prompt_registry.py`, `AGENTS.md`; `HASH_MISMATCH_COUNT=0`,
`HASH_MATCH=OK`). Symbols present local and remote: tool canon **34** unique,
first 32 order preserved (`index30=shop_service_request`, `index31=browser`),
tail `render_chart`, `linked_chat`; handlers/declarations present through
canonical `capability_catalog`; `event_ingress`, `action_runtime`, `chat_links`
runtime/API, `chart_renderer` files present; `APP_VERSION = "2.58.383"`;
`AGENTS.md` SHA-256 `245eccd1…` equals owner-updated copy; factory pin
`7a703acc0b6b`, `seal_integrity {}`.

## Disk / backup retention

`deploy_pre_disk_backup.txt`, `deploy_disk_backup.txt`:

- `disk audit`: `db_backup` count=1 2,728,557,810 B; `facts_export` 1
  13,773,402 B; `jsonl_retention` 5 32,570 B; `other` 22 269,318 B; total
  2,742,633,100 B (~2.6 GiB).
- `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- `backup status --verify`: `verified=True`, format sqlite-zstd, size
  2,728,557,810 B, uncompressed 15,472,488,448 B, `user_version=65`,
  purposes `deploy,pre_migration`, free bytes 60,573,814,784; `/dev/vda1`
  99G, 37G used, 57G available (40%). Existing verified snapshot retained; no
  new full copy forced for this schema-unchanged code-only release; no
  backup/temp processes and no `.local_database_current.snapshot.tmp-*` files
  remain.

## Rollback readiness

- Code-only rollback to production 2.58.382 product
  `1602efbe8dab7059e883617ccd6dd8f444c9290f` / release ref
  `3e84475432b4112badcddef9ee52347bc3fad49c` is available: commits present in
  production git, schema constants unchanged (`66/56/55`), no migration
  version bump/DDL rollback needed; additive runtime tables created by 2.58.383
  are ignored by 2.58.382. Would require exact checkout + one controlled
  restart after quiesce. Not executed (deploy healthy).
- Earlier rollback 2.58.381 `f04fb2cd18b54e0c87895fe8302ced9f8c2646c0` / ref
  `ef156bd5ca0dc79eef1039b8a0af48c26b24fecd` remains present.

## Pending / deviations / gaps

- **Live real Telegram A/B/V/ephemeral/Stars, real product LLM and live TMA
  semantic checks were not run** during release preparation/deploy; simulator,
  deterministic real-route/local Chromium UI evidence and production
  health/identity/state checks only. No real model/paid calls, no Telegram
  messages/Stars sent by release executor, no secrets printed.
- **R06 72-sample behavioral evaluation remains `blocked_no_product_llm`** (no
  real configured product/judge model pair; no fake PASS).
- **VMQ I-02 no-change blocker remains deferred** and was not included/changed.
- Known pre-existing test failures are recorded honestly in `README.md` and
  `checks/` (tool canon 21-set 6 baseline failures reproduced on base; 27-set
  26 pre-existing; smoke 5 pre-existing incl. checkup baseline reproduced on
  extracted 2.58.382; cfg03 4 known historical); no product regression of this
  release. No new-path production errors occurred.
- Honest state notes: startup created the 5 additive runtime tables and applied
  the 2 expected technical shop factory prompt revisions/activations described
  above; `tg_chat_membership` row content updated at equal count by live
  runtime.

## Raw artifacts in `checks/`

`deploy_pre_summary.json`, `deploy_post_summary.json`,
`deploy_post_web_checks.json`, `deploy_code_presence.txt`,
`deploy_checkout_pre.txt`, `deploy_checkout_apply.txt`,
`deploy_manifest.txt` (from `deploy_checkout_apply.txt`),
`deploy_restart.txt`, `deploy_log_summary.txt`,
`deploy_pre_disk_backup.txt`, `deploy_disk_backup.txt`,
`deploy_prompt_startup_diff.txt`, `release_identity.txt`, `version_meta.txt`.
