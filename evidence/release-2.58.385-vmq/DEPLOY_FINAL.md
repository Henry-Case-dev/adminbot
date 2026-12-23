# Release 2.58.385 — VMQ Q-05/Q-06 dedicated IBM bit pool, atomic claims and direct-path purity: production deployment and verification

Task: `VMQ-RELEASE-2.58.385` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot`.
Deployed release commit HEAD:
`e01594fa290e41404bebf38818541b4145aa97bd`
(tree `19e1e7f2584bc2336b0567146a76364129bf2a5a`), branch
`release/2.58.385-final`; pushed to origin at this exact SHA before deploy.
**Product runtime is identical to reviewed candidate
`262da40c2ae547c0aaee7becae3e50cd27db7ee8`** (tree
`5d76db74ce6095eb0e4625845dfb588a14bf86a3`; integration branch
`release/2.58.385-vmq` kept at this commit; merge
`d7dc027f5759df7bcbc46a3835981a2ef4ad3ce0`, merge tree
`13cb7f7d4ff098e11f3feb8fc58744bb5645a371`; reviewed VMQ product
`704e394164fc824799d48f92dd6f2f5db5cee46c` / VMQ branch HEAD
`61376bbcc482e274ecf86bbd5037af282d45440b`).
Previous production / rollback target: 2.58.384 product
`38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f` (tree
`21597811181bbac32bda5a4f351ff344355d9cf1`), release ref
`02f97bee4434edf73187a90f573c927cec162b73` (tree
`8c8492762076d7c3d3edfabd330d0f249e348ca5`); earlier rollback 2.58.383
product `34cbf1fe1bc70ac72273575ff71310b621d6b49e` / release ref
`49bd97fcea332f11948b9af910ba0f5195e8f4e4` remains present.
Post-deploy facts and check files are recorded on this evidence-only follow-up
commit of `release/2.58.385-final`; production remains deployed at
`e01594fa2`.

Restart window: 2026-12-23 10:35:46–10:36:26 UTC, one controlled
`systemctl restart admin_bot` (new unit PID `3874343`, start
`Wed 2026-12-23 10:35:52 UTC`, rc=0); local and public `/healthz` ready with
version `2.58.385` at 10:36:24 UTC (at 10:38:35 UTC still 200 same body).
Manifest `deployed_at`: `2026-12-23T10:35:32.822508Z`.
No product behavior edits in release/deploy, no prompt/personality/Style/
settings/PERMsoc changes, no real product-model/paid calls, IBM/QPU calls or
Telegram messages/Stars sent by release executor, no DB restore, no force push.

## Pre-deploy state (captured 2026-12-23T10:20:59Z)

- Git: HEAD `38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f`, tree
  `21597811181bbac32bda5a4f351ff344355d9cf1`, branch
  `release/2.58.384-final`; tracked dirty 0; untracked 4
  (`.cache/`, `Advanced`, `App`, `Apps`), untracked sha
  `f38b6c9a8af0e22eb51792997359a58ecc47b64c5e7ef51831b2bc71501e390c`.
- Unit `admin_bot`: active/running, MainPID `3848400`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 09:18:44 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.384"}`.
- Files: `.env` `adminbot:adminbot` mode 0600 8348 B mtime `1796554147`
  sha256 `cd9a6260...`; `local_database.db` `adminbot:adminbot` mode 0640;
  `media` `adminbot:adminbot`.
- SQLite: `user_version=66`, tables 178, schema objects 507,
  `schema_migrations=55`; counts `action_directives=69`,
  `mca_random_batches=14`, `mca_random_draws=13819`,
  `mca_random_quota_state=1`, `mca_random_state=1`,
  `obligation_effects=32`, `schema_migrations=55`,
  `self_diag_samples=7462`, `shop_orders=92`, `shop_order_events=719`,
  `shop_panel_drafts=215`, `shop_panel_windows=0`,
  `shop_panel_deliveries=0`, `shop_panel_links=0`, `shop_votes=49`,
  `shop_vote_ballots=117`, `shop_vote_events=313`, `shop_idempotency=627`,
  `shop_ledger=0`, `tg_chat_membership=90`.
- PostgreSQL: available, counts `bot_settings=589`, `bot_roles=4`,
  `bot_admins=4`, `chat_admins=1`, `chat_links=1`, `personas=2`,
  `prompt_revisions=253`, `prompt_activations=255`, `chat_profiles=4`;
  `prompt_revisions` / `prompt_activations` recent max
  `2026-12-23 08:36:49.103052+00:00`; full table hashes captured in
  `checks/deploy_pre_summary.json`.
- Disk: `/dev/vda1` 99G, 37G used, 57G available (40%).
- Backup before release: verified canonical snapshot was old v65
  (`local_database_current.db.zst` 2,728,557,810 B, uncompressed
  15,472,488,448 B, `user_version=65`, purposes `deploy,pre_migration`).
  Because this release contains DDL v66→v67, a fresh pre-migration snapshot
  was created/verified BEFORE checkout/restart per release backup policy:
  `manage.py backup ensure --purpose pre_migration --release-class ddl
  --has-ddl --old-code-schema-compatible yes --target-version 67 --json`
  (decision class `ddl`, `requires_fresh_snapshot=true`); finished verified
  `local_database_current.db.zst` 2,744,126,937 B, uncompressed
  15,587,774,464 B, sha256 `970bc3fc...`, `user_version=66`, integrity_check
  ok, purposes `pre_migration`, free bytes 60,518,907,904
  (`checks/deploy_backup_ensure.txt`, `deploy_pre_backup_verified.json`).

## Deploy actions

1. Remote `git fetch origin release/2.58.385-final` (as `adminbot`) fetched
   exact branch commit `e01594fa290e41404bebf38818541b4145aa97bd` (tree
   `19e1e7f2584bc2336b0567146a76364129bf2a5a`); ancestry checks base 2.58.384
   ref `02f97bee4`, deployed 2.58.384 product `38c4ecb0b`, reviewed candidate
   `262da40c2`, merge `d7dc027f5`, VMQ candidate `61376bbcc`, VMQ product
   `704e39416`, earlier rollback 2.58.383 ref `49bd97fce` / product
   `34cbf1fe1` all OK (`checks/deploy_checkout_pre.txt`).
2. Exact checkout as `adminbot`: `git checkout -B release/2.58.385-final
   e01594fa290e41404bebf38818541b4145aa97bd`; result HEAD exact `e01594fa2`,
   tree exact `19e1e7f25`, tracked dirty 0, untracked count 4 and names
   unchanged pre==post; `.env` stat unchanged (`adminbot:adminbot`, 8348 B,
   mtime `1796554147`), `local_database.db` and `media` ownership preserved;
   `APP_VERSION` file line = `2.58.385` (`checks/deploy_checkout_apply.txt`).
3. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: `deployed_sha=e01594fa290e41404bebf38818541b4145aa97bd`,
   `version=2.58.385`, `previous_sha=38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f`,
   `previous_version=2.58.384`, `effect=deploy`,
   `release_branch=release/2.58.385-final`,
   `deployed_at=2026-12-23T10:35:32.822508Z`, `schema=1`,
   `dirty_tracked=false` (`MANIFEST_RC=0`; `checks/deploy_manifest.txt`).
4. One controlled `systemctl restart admin_bot` (window 10:35:46–10:36:26 UTC,
   rc=0; new MainPID `3874343`, start `2026-12-23 10:35:52 UTC`).

## Health / unit / logs

- Unit after restart: active/running, MainPID `3874343`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 10:35:52 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`; old PID `3848400` replaced; later
  check 10:38:35 UTC unchanged active/NRestarts=0.
- Local `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.385"}`; public
  `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`,
  same body (at 10:36:24 UTC and 10:38:35 UTC; `checks/deploy_restart.txt`,
  `checks/deploy_post_summary.json`).
- Deployed git post: HEAD `e01594fa2`, tree `19e1e7f25`, branch
  `release/2.58.385-final`, tracked dirty 0, untracked 4 unchanged.
- Schema migration: SQLite `user_version` **66→67**, tables **178→180**,
  schema objects **507→515**, `schema_migrations` **55→56** with exactly one
  new row `(67, ibm_bit_pool_v67)`, no removed migration rows; new tables
  `mca_ibm_bit_pool` and `mca_ibm_bit_claims` created with expected columns
  and indexes (`idx_mca_ibm_bit_pool_batch/job`,
  `idx_mca_ibm_bit_claims_batch/pool_range`), both 0 rows; startup log
  `migrations: start | current user_version=66 | pending=[67]` →
  `migration v67: IBM bit pool/claims ready` →
  `migrations: complete | user_version=67`. Migration started 10:35:57,
  complete 10:36:10 (13.1 s), DB initialized 10:36:10, bot started 10:36:24,
  webapp lifespan started 10:36:24 `pg_available=True`
  (`checks/deploy_schema_migrations.txt`, `deploy_state_compare.txt`).
- Existing data preserved: `mca_random_batches` (14), `mca_random_draws`
  (13819), `mca_random_state`/`mca_random_quota_state`, `shop_orders` (92),
  `shop_order_events` (719), shop panels/votes/ballots/events, idempotency,
  ledger, `action_directives` (69), `obligation_effects` (32) counts and
  content hashes equal pre==post; `schema_migrations` changed only by new
  v67 row; `self_diag_samples` grew 7462→7465 (runtime telemetry);
  `tg_chat_membership` content hash changed at equal count 90 (runtime
  membership update in restart window, same class as prior release); all
  other tracked tables/counts/hashes equal (`deploy_state_compare.txt`).
  `.env` sha256/stat and media stat unchanged.
- PostgreSQL/state: all tracked counts and full table hashes equal pre==post
  (`bot_settings=589`, `bot_roles=4`, `bot_admins=4`, `chat_admins=1`,
  `chat_links=1`, `personas=2`, `prompt_revisions=253`,
  `prompt_activations=255`, `chat_profiles=4`); prompt
  revisions/activations recent max unchanged
  `2026-12-23 08:36:49.103052+00:00` (no startup prompt/factory cutover);
  owner settings/prompts/personas preserved.
- Sanitized journal since 10:35:46 UTC (captured 10:38:41 UTC;
  `checks/deploy_log_summary.txt`): 395 lines, traceback headers 0, ERROR lines
  0, WARNING lines 7 (known pre-existing categories only: summary_memory
  smart_archive embedding superseded FTS-only; mca_vision claim sweep slow;
  shop-vote tick slow ×3; vision capability probe/vision media unavailable
  http_503), changed-module error/warning/traceback lines 0.

## Web shell / assets / CSP / version / UI markers

`checks/deploy_post_web_checks.json` (`ok=true`, problems 0):

- Local/public `/healthz`: 200, `no-store`,
  `{"status":"ok","version":"2.58.385"}`.
- Local/public `/web/`: 200, `Cache-Control: no-cache, no-store,
  must-revalidate`, CSP header present, shell parity equal (same SHA-256
  `247d721d5c9417d62dae046211156bfe76c4cea5856a8db9c709f398d0784a6f`,
  1,901,824 bytes), `<meta name="app-version" content="2.58.385">`, no
  `__APP_VERSION__` placeholder; shell has `data-chat-links-panel`; deployed
  `web/app.js` contains `/api/access/chat_links`.
- 17 static assets extracted from the shell: 16 release-versioned
  (`?v=2.58.385&h=...`) all local==public with immutable cache and matching
  disk bytes (except `/static/app.css`, whose runtime route substitutes the
  version into the disk template; local==public expected); 1 pre-existing
  poster `/static/neural/brain/prisma-static.png?v=8` local==public==disk with
  its existing `max-age=86400` cache.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`,
  `/api/access/chat_links`: HTTP 401 with `Cache-Control: no-store` local and
  public.

## Deployed code presence

`checks/deploy_code_presence.txt`: deployed HEAD/tree exact; 33 key product/
test/map files sha256 equal release commit
(`services/mca_random_source.py`, `database.py`, `status_service.py`,
`tests/test_vmq_q05_q06_ibm_pool.py`, `services/direct_chat_service.py`,
`chat_links.py`, `chart_renderer.py`, `event_ingress.py`, `tool_schemas.py`,
`capability_catalog.py`, `action_runtime.py`, `universal_capabilities.py`,
`media_send.py`, `shop_moderation_intent.py`, `addressee_resolution.py`,
`shop_task_plan.py`, `shop_window_delivery.py`, `managed_directives.py`,
`mca_dream_history.py`, `mca_episodes.py`, `meme_initiative.py`,
`nostalgia_worker.py`, `dream_worker.py`, `mca_exploration.py`,
`prompt_registry.py`, `web/app.js`, `web/index.html`, `web/api/chat_links.py`,
`config/settings.py`, `AGENTS.md`,
`plans/features/vmq-onto-01/requirements-map.json`); `HASH_MISMATCH_COUNT=0`,
`HASH_MATCH=OK`. Symbols present local and remote: Q-05/Q-06
`mca_ibm_bit_pool`, `mca_ibm_bit_claims`, `IBM_POOL_DDL_SQLITE_STATEMENTS`,
`_claim_ibm_range`, `late_to_pool`, `SOURCE_KIND_QUANTUM_DIRECT`
(`quantum_direct`), `SOURCE_KIND_PRNG_FALLBACK` (`prng_fallback`),
`source_kind_for`, `ibm_pool_snapshot`, `ibm_bit_pool_v67`,
`_migrate_ibm_bit_pool_v67`, `_SCHEMA_VERSION_IBM_BIT_POOL = 67`, status
`source_kind`/`ibm_pool`; combined audit markers `render_chart`,
`linked_chat`, `chat_links`, `event_ingress`, app.js chat-links API, shell
chat-links panel, direct-chat preserved; remote `APP_VERSION=2.58.385`,
factory `7a703acc0b6b`, `seal_integrity {}`; tool canon **34** unique, tail
`render_chart`, `linked_chat`, old index30 `shop_service_request`, index31
`browser`, old order/tail match true. No prompt/personality/Style/settings/
PERMsoc changes.

## Disk / backup retention

`checks/deploy_disk_backup.txt` (post-deploy):

- `disk audit`: `db_backup` count=1 2,744,126,937 B; `facts_export` 1
  13,773,402 B; `jsonl_retention` 5 32,570 B; `other` 22 269,306 B; total
  2,758,202,215 B (~2.6 GiB).
- `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- `backup status --verify`: `verified=True`, format sqlite-zstd, size
  2,744,126,937 B, uncompressed 15,587,774,464 B, `user_version=66`,
  purposes `pre_migration`, free bytes 60,513,521,664; `/dev/vda1` 99G, 37G
  used, 57G available (40%). Verified fresh pre-migration snapshot retained;
  no backup temp processes and no `.local_database_current.snapshot.tmp-*`
  files remain; current snapshot + manifest only.

## Rollback readiness

- Code-only rollback to production 2.58.384 product
  `38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f` / release ref
  `02f97bee4434edf73187a90f573c927cec162b73` is available: commits present in
  production git; additive v67 tables are compatible with old code (old code
  does not read them), so exact checkout + one controlled restart after
  quiesce requires no DB downgrade/restore and preserves existing data; fresh
  verified v66 pre-migration snapshot also exists if explicitly needed. Not
  executed (deploy healthy).
- Earlier rollback 2.58.383 `34cbf1fe1bc70ac72273575ff71310b621d6b49e` / ref
  `49bd97fcea332f11948b9af910ba0f5195e8f4e4` remains present.

## Pending / deviations / gaps

- **Q-05/Q-06 remain `REVIEW`** in the VMQ requirements map pending live/
  preprod/provider evidence; map counts **27 VERIFIED / 16 REVIEW /
  7 READY_FOR_LIVE / 22 PENDING** (72 additional rows + required VMQ-A-01);
  `slice-graph.json` remains absent.
- **Q-02/Q-03 remain `PENDING`** pending live/preprod provider matrix
  evidence; **Q-04/QM-08 remain `blocked_external`** (real IBM
  QPU/credentials/instance/Open Plan queue/job and real external provider
  matrix); legacy pre-v67 IBM batch rows without stored bits continue through
  the old watermark path (nonblocking compatibility residual).
- **Live checks not run:** real Telegram/Stars/real product LLM/live TMA
  semantic checks were not run during release preparation/deploy; simulator,
  deterministic real-route/local Chromium UI evidence and production health/
  identity/state checks only. No real IBM/QPU/paid calls, Telegram messages or
  Stars were made by the release executor.
- **R06 72-sample behavioral evaluation remains `blocked_no_product_llm`**
  (no real configured product/judge model pair; no fake PASS).
- Known pre-existing test failures are recorded honestly in `README.md` and
  `checks/`; no product regression of this release. No new-path production
  errors occurred; honest live-state note: `self_diag_samples` +3 and
  `tg_chat_membership` content updated at equal count 90 during the restart
  window; expected v67 migration row added and both new tables empty.

## Raw artifacts in `checks/`

`deploy_pre_summary.json`, `deploy_pre_backup_status.json`,
`deploy_backup_ensure.txt`, `deploy_pre_backup_verified.json`,
`deploy_checkout_pre.txt`, `deploy_checkout_apply.txt`, `deploy_manifest.txt`,
`deploy_restart.txt`, `deploy_post_summary.json`, `deploy_schema_migrations.txt`,
`deploy_state_compare.txt`, `deploy_log_summary.txt`,
`deploy_post_web_checks.json`, `deploy_code_presence.txt`,
`deploy_disk_backup.txt`, `release_identity.txt`, `version_meta.txt`.
