# Release 2.58.380 — self-diag continuation: production deployment and verification

Task: `SELF-DIAG-RELEASE-2.58.380` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release commit HEAD:
`ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc`
(tree `3c5925d89b2ed89f620cc96317ae3ba8b3771b24`), branch
`release/2.58.380-selfdiag`; pushed to origin at this exact SHA before deploy.
Release metadata/docs/version/evidence commit (parent of deployed evidence
commit): `9e30ab3c1b9b2c57cdd35a96ffc463b3ba1b30d4`
(tree `91fa41d9eb713e72793d0b1a98b4d99205664ea0`).
Reviewed candidate: `429e8bdc47a270e83d37600522cf3e8c806b9ce` (tree
`febd836f93f40575bc0523552f8223878ba5fb78`; branch
`feature/self-diag-01-continuation` kept at this commit). Code commits
`2dd98332b10bef7e50909c2c1ca3b5eab0f164ac` (round1 PASS) and
`0799a74e22d88f4ebcb8cc1c3215f5088280a6b7` (round2 PASS) are ancestors of
the deployed commit; product runtime on deployed `ea59aa85e` is identical to
reviewed candidate `429e8bdc4` (metadata/docs/version/evidence delta only).

Previous production / rollback target: 2.58.379 product
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162` (tree
`2ecc304e557774f167bd4239e65561baab220652`), release ref
`0c62a5d3b8d39b68768364281715a0a4fcea0f0e`; earlier rollback 2.58.378
`a793ed63f68785b340c278657f6b29dae2489d4b` / release ref
`607474712601bcf9208727fae4e7fcc2077e234b`. Ancestry verified on production
before checkout: `d6704b5c1`, `2dd98332b`, `0799a74e2`, `429e8bdc4` are
ancestors of `ea59aa85e`; rollback commits present in production git.

Restart window: 2026-12-23 03:13:13–03:13:24 UTC command window, one
controlled `systemctl restart admin_bot` (new unit start 03:13:16 UTC, rc=0);
local `/healthz` ready with version `2.58.380` at 03:13:24 UTC.
Manifest `deployed_at`: `2026-12-23T03:13:07.066825Z`.
No product behavior edits in release/deploy, no prompt/personality/Style/
settings/PERMsoc manual changes, no real Telegram test messages/Stars, no
force push, no DB restore.

## Pre-deploy state (2026-12-23 03:03–03:13 UTC)

- Git: HEAD `d6704b5c13c7ab857fb5b0df0bedce9c60a68162`, tree
  `2ecc304e557774f167bd4239e65561baab220652`, branch `release/2.58.379-final`;
  tracked dirty 0; untracked 606 (list sha
  `29fcf9c9d8cfa3345f223568e25a10197540b8c559ba414958b511e4b095d4bd`).
- Unit `admin_bot`: active/running, MainPID `3618808`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 01:56:19 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.379"}`.
- Schema: SQLite `user_version=66`, tables 172, schema_migrations 55; counts
  `action_directives=69`, `obligation_effects=32`, `shop_orders=92`,
  `shop_panel_drafts=215`, `shop_panel_windows=0`, `shop_panel_deliveries=0`,
  `shop_panel_links=0`, `shop_votes=49`, `shop_vote_ballots=117`,
  `shop_vote_events=313`, `shop_idempotency=627`, `shop_order_events=719`,
  `shop_ledger=0`, `tg_chat_membership=90`, `self_diag_samples=7377`.
- PostgreSQL pre counts+hashes captured in `deploy_pre_summary.json`:
  `bot_settings=589`, `bot_roles=4`, `bot_admins=4`, `chat_admins=1`,
  `chat_links=1`, `personas=2`, `prompt_revisions=251`,
  `prompt_activations=253`, `chat_profiles=4`; checkup prompt rows/last max
  `2026-12-15 17:44:08+00:00` (owner manual revision preserved; recent factory
  shop rows from 2.58.379 deploy `2026-12-23 01:56:23+00:00`).
- Disk: `/dev/vda1` 99G, 37G used, 57G available (40%).

## Deploy actions

1. Remote `git fetch origin release/2.58.380-selfdiag` fetched exact branch
   commit `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` (FETCH_RC=0); ancestry
   checks `d6704b5c1`, `2dd98332b`, `0799a74e2` all OK.
2. Checked out exact `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` to local branch
   `release/2.58.380-selfdiag` (CHECKOUT_RC=0). Changed tracked files (80) and
   new git refs/logs/objects ownership restored to `adminbot:adminbot`; tracked
   dirty 0, untracked 606 unchanged (same list hash). `.env`, DB, media, cache,
   and untracked runtime files preserved.
3. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: `deployed_sha=ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc`,
   `version=2.58.380`, `previous_sha=d6704b5c13c7ab857fb5b0df0bedce9c60a68162`,
   `previous_version=2.58.379`, `effect=deploy`,
   `release_branch=release/2.58.380-selfdiag`,
   `deployed_at=2026-12-23T03:13:07.066825Z`, `schema=1`,
   `dirty_tracked=false` (MANIFEST_RC=0).
4. One controlled `systemctl restart admin_bot` (window 03:13:13–03:13:24 UTC,
   rc=0; new MainPID `3645783`, start `2026-12-23 03:13:16 UTC`).

## Health / unit / logs

- Unit after restart: active/running, MainPID `3645783`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 03:13:16 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`; old PID `3618808` replaced.
- Local `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.380"}`; public
  `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`,
  same body.
- Deployed git: HEAD `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc`, tree
  `3c5925d89b2ed89f620cc96317ae3ba8b3771b24`, branch
  `release/2.58.380-selfdiag`, tracked dirty 0; untracked 606 unchanged;
  `.deploy/release.json` matches deployed SHA/version.
- Startup journal (`checks/deploy_log_summary.txt`, sanitized): new PID
  `3645783` logged `migrations: start | current user_version=66 | pending=[]`,
  `migrations: complete | user_version=66`, `Database initialized`,
  `Bot started, listening for messages...`, `[webapp] lifespan started |
  pg_available=True`, polling started. No schema migration occurred.
- Journal since 03:13:13: 925 lines, 5 traceback headers, 3 ERROR lines, 19
  WARNING lines; **new-path errors (self-diagnosis/log_backend/
  backend_identity/checkup/deploy.identity): 0**. Observed transient startup
  items: old PID `3618808` APScheduler `MemoryMaintenanceService` error at
  03:13:14 during shutdown; new PID startup/catch-up included known IBM QRNG
  `IbmError`/`permission_denied`, vision claim-sweep slow/timeouts, shop_vote
  slow ticks, and one `database: rollback failed — connection marked
  unrecoverable | op=task_jobs_recover` at 03:15:32 (component unrelated to
  changed paths; no recurrence). Since 03:17:00 UTC: **0 ERROR, 0 WARNING,
  0 Traceback**; service active and healthy. No new-path failure lines.

## Schema, state and preservation

- SQLite `user_version` remains `66` (no migration expected/applied); tables
  172; schema_migrations 55; `shop_panel_deliveries`/`shop_panel_links` still
  present (0 rows).
- Stable SQLite table row hashes pre==post: `action_directives`,
  `obligation_effects`, `shop_idempotency`, `shop_ledger`,
  `shop_order_events`, `shop_orders`, `shop_panel_drafts`,
  `shop_panel_windows`, `shop_panel_deliveries`, `shop_panel_links`,
  `shop_vote_ballots`, `shop_vote_events`, `shop_votes`, `bot_settings`.
  `self_diag_samples` grew 7377→7379 (normal runtime telemetry).
  `tg_chat_membership` count remains 90; row hash changed due expected startup
  membership metadata sync (`updated_at`), no membership count/identity
  loss.
- PostgreSQL pre==post counts+hashes for all captured tables: `bot_settings`
  589, `bot_roles` 4, `bot_admins` 4, `chat_admins` 1, `chat_links` 1,
  `personas` 2, `prompt_revisions` 251, `prompt_activations` 253,
  `chat_profiles` 4. No new prompt rows/activations; checkup prompt rows and
  recent max timestamps identical pre==post. Owner settings/prompt/personality
  preserved; no manual edits.

## Web shell / static contract

Raw results in `checks/deploy_post_web_checks.json` (problems `[]`):

- Local and public `/web/` and `/web/shop`: HTTP 200,
  `Cache-Control: no-cache, no-store, must-revalidate`, CSP present,
  `<meta name="app-version" content="2.58.380">`, no `__APP_VERSION__`
  placeholder. Shell `/web/` bytes=1,894,637 sha256
  `aaea5a30258bce25ed43094b7b8a90b1d94c7db44b70670f5761d3820f1d8e7c`
  local==public; `/web/shop` bytes=39,496 sha256
  `26241f0d7525bf54…` local==public.
- Versioned assets `public, max-age=31536000, immutable` HTTP 200:
  `/web/app.js?v=2.58.380&h=f0baf35e3b2d` local==public==on-disk sha256
  `f0baf35e3b2ded2fc580c4bfe05366e20fba9823b5b94cc197226c8debfb13c7`;
  `/static/app.css?v=2.58.380&h=d13521094a86` local==public.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`:
  HTTP 401 with `Cache-Control: no-store` local and public.

## Live post-deploy self-diagnosis proof (`SD1-D6-12`)

### API — read-only authenticated loopback GET

`checks/deploy_selfdiag_api.json`: `GET http://127.0.0.1:8000/api/status/
self-diagnosis` with signed TMA auth returned **HTTP 200**, `Cache-Control:
no-store`, latency 7.249 s. Payload keys:
`analytics, available, chat_id, code_check, generated_at, integrations, jobs,
log_backend, missing_evidence, resources, runtime, sources, storage_text,
window` (`has_log_backend=true`).

- `log_backend`: `available=true`, `kind=systemd`,
  `backend=systemd_journal`, `unit=admin_bot.service`,
  `source="systemd journal (unit=admin_bot.service)"`, `reason_code=""`,
  `last_state/last_journal_state/used_fallback=null`; **no `github` in
  `log_backend`** (`log_backend_not_github=true`).
- `code_check` remains separate:
  `{"provider":"github","repo_origin":"Henry-Case-dev/adminbot",
  "source_read_enabled":true}`.
- `runtime`: `app_version=2.58.380`, `pid=3645783`,
  `deployed_sha=ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc`,
  `checkout_sha=ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc`,
  `runtime_type=python`, `repo_origin=Henry-Case-dev/adminbot`.
- Secret-marker scan on raw response: `[]`.

### Rendered UI — live production `/web/#/` (read-only)

`checks/deploy_ui_render.json` + screenshots `checks/deploy_ui_selfdiag_1440.png`
(sha256 `44b8535f50137b758babff73543ea3cfecd31f240a1e394eb71912bce90afd75`,
284,352 B) and `checks/deploy_ui_selfdiag_390.png` (sha256
`6d751f695c1a94e9366d6c3869c227a86b1992bb90e577aa1b86f60d7550b508`,
197,660 B). Real production shell/assets rendered in Chromium with
authenticated global-admin read-only session (`sessionStorage` app auth
mechanism, fresh signed initData; no token stored in evidence), clicked the
real `[data-self-diagnosis-refresh]` button, scrolled the self-diagnosis block
into view; screenshots clipped to the self-diagnosis block's visible region
(no account chrome/personal data).

- **1440×900** and **390×844**: both fields rendered separately and visible
  in viewport:
  `Лог-бэкенд: системный журнал systemd (admin_bot.service)` and
  `Проверка кода: GitHub · чтение кода: включено · repo:
  Henry-Case-dev/adminbot`; `has_false_log_backend_github=false`;
  `log_backend_visible=true`; `code_check_visible=true`; horizontal overflow
  `doc=0, body=0`; `page_errors=[]`; body secret markers `[]`.
- Requests: GET-only (`1440` GET=108, `390` GET=77; non-read methods `{}`).
  Only console error per viewport is benign existing `/favicon.ico` HTTP 404
  (location captured; no functional/API failure).
- Runtime block shows `Версия: 2.58.380 · PID: 3645783`, exact deployed_sha and
  checkout sha.

### Deployed code presence

`checks/deploy_code_presence.txt`: deployed HEAD/tree exact; product file
sha256 values on production equal release commit (`diagnostic_collector.py`,
`runtime_probes.py`, `system_logs_fetcher.py`, `web/api/routes.py`,
`web/app.js`, `web/index.html`); `include_commits` in
`collect_for_checkup`, `recent_commits` in `runtime_probes`,
`backend_identity` in `system_logs_fetcher`, `_self_diag_log_backend` and
`"log_backend"` payload in `routes.py`, `data-self-diagnosis-log-backend` and
`selfDiagLogBackendLabel` in UI all present.

## Disk / backup retention

`checks/deploy_disk_backup.txt`:

- `disk audit`: `db_backup` count=1 2,728,557,810 B; `facts_export` 1
  13,773,402 B; `jsonl_retention` 5 32,570 B; `other` 22 269,318 B; total
  2,742,633,100 B (~2.6 GiB).
- `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- `backup status --verify`: `verified=true`, format sqlite-zstd, size
  2,728,557,810 B, uncompressed 15,472,488,448 B, `user_version=65`,
  purposes `deploy,pre_migration`, free bytes 60,460,711,936; `/dev/vda1` 99G,
  37G used, 57G available (40%). No backup/temp processes remain; no
  `.local_database_current.snapshot.tmp-*` files remain.
- **Backup note (honest):** `backup ensure --purpose deploy --release-class
  code-only --old-code-schema-compatible yes` failed closed with
  `no suitable verified existing snapshot for code-only release` because the
  existing verified snapshot records `user_version=65` while live schema is
  66. A manual `backup ensure --purpose daily` attempt started a 15.5 GB temp
  snapshot copy on the slow VPS disk, exceeded the executor timeout during
  verification, and was terminated (TERM/KILL confirmed), with its exact
  temporary `.local_database_current.snapshot.tmp-99e867b2…db` + `-shm/-wal`
  files removed and disk usage restored to 37G/57G free. The existing verified
  snapshot was retained; no DB restore/downgrade was needed or performed.
  Code-only rollback to 2.58.379 remains safe without DB restore.

## Rollback readiness

- Code-only rollback to production 2.58.379 product
  `d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / release ref
  `0c62a5d3b8d39b68768364281715a0a4fcea0f0e` is available: commits present in
  production git; schema unchanged (`66/56/55`), no migration occurred, so
  no DB downgrade/restore required. Would require exact checkout + one
  controlled restart after quiesce. Not executed (deploy healthy).
- Earlier rollback 2.58.378
  `a793ed63f68785b340c278657f6b29dae2489d4b` / ref
  `607474712601bcf9208727fae4e7fcc2077e234b` remains present.

## Pending / deviations / gaps

- `SD1-D6-12` is now supported by live production API + rendered UI proof
  (`log_backend` `systemd_journal`/`admin_bot.service` separate from
  `code_check=github`); continuation evidence/map updated to `VERIFIED` in the
  evidence follow-up commit on this branch.
- Live Telegram/LLM semantic rows remain NOT_VERIFIED / `READY_FOR_LIVE`
  (`SD1-SEM-08`, `SD1-D5-05`, `SD1-D6-02`, `SD1-GRAL-06`, `SD1-D6-04`,
  `SD1-D6-06`, `SD1-D7-03`), `SD1-D6-19` production golden event row not
  written read-only, `SD1-D4-09`/`SD1-D6-07` live VPS checkup bundle not run
  (explicit checkup trigger would be a Telegram/message action and was not
  performed), and `SD1-D7-04` remains for Orchestrator finalization (both
  independent reviews PASS are captured in `independent-review/`). No real
  Telegram messages/Stars/LLM calls were sent in deployment verification.
- Honest operational notes above: transient startup slow/error lines in
  unrelated existing components with no recurrence after 03:17 UTC, and the
  daily backup attempt timed out/cleaned; existing verified snapshot retained.

## Raw artifacts in `checks/`

`deploy_pre_summary.json`, `deploy_post_summary.json`,
`deploy_selfdiag_api.json`, `deploy_ui_render.json`,
`deploy_ui_selfdiag_1440.png`, `deploy_ui_selfdiag_390.png`,
`deploy_post_web_checks.json`, `deploy_log_summary.txt`,
`deploy_code_presence.txt`, `deploy_disk_backup.txt`,
`deploy_pre_disk_backup.txt`, `deploy_backup_ensure.json`,
`deploy_backup_daily.json`, `deploy_checkout_pre.txt`,
`deploy_manifest.txt`, `deploy_restart.txt`.
