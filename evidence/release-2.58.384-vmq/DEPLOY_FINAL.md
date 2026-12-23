# Release 2.58.384 — VMQ Q-02/Q-03 + QAN consumer influence: production deployment and verification

Task: `VMQ-RELEASE-2.58.384` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release commit HEAD:
`38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f`
(tree `21597811181bbac32bda5a4f351ff344355d9cf1`), branch
`release/2.58.384-final`; pushed to origin at this exact SHA before deploy.
**Product runtime is identical to reviewed candidate
`0d4dddf6559ef66e6f12d8a80ee745416aaf9b54`** (tree
`f49d7611bf05a9a8825e834f3a03029dae69983b`; integration branch
`release/2.58.384-vmq` kept at this commit; merge
`37b9e0035536aebc9eb18775ace5abe8ccb16421`, merge tree
`892cd2358c03e93334a51db038cb3c6033a9c920`).
Previous production / rollback target: 2.58.383 product
`34cbf1fe1bc70ac72273575ff71310b621d6b49e` (tree
`09f2820b63576aac93352b617b259806e631018c`), release ref
`49bd97fcea332f11948b9af910ba0f5195e8f4e4` (tree
`37d608426df972c933b42595e32bf4f26e37ac20`); earlier rollback 2.58.382
`1602efbe8dab7059e883617ccd6dd8f444c9290f` / release ref
`3e84475432b4112badcddef9ee52347bc3fad49c` remains present.
Post-deploy facts and check files are recorded on this evidence-only follow-up
commit of `release/2.58.384-final`; production remains deployed at
`38c4ecb0b`.

Restart window: 2026-12-23 09:18:42–09:18:51 UTC, one controlled
`systemctl restart admin_bot` (new unit PID `3848400`, start
`Wed 2026-12-23 09:18:44 UTC`, rc=0); local and public `/healthz` ready with
version `2.58.384` at 09:18:50 UTC. Manifest `deployed_at`:
`2026-12-23T09:18:34.059024Z`.
No product behavior edits in release/deploy, no prompt/personality/Style/
settings/PERMsoc changes, no real product-model/paid calls, IBM/QPU calls or
Telegram messages/Stars sent by release executor, no DB restore, no force push.

## Pre-deploy state (2026-12-23 09:18:04Z)

- Git: HEAD `34cbf1fe1bc70ac72273575ff71310b621d6b49e`, tree
  `09f2820b63576aac93352b617b259806e631018c`, branch
  `release/2.58.383-final`; tracked dirty 0; untracked 4
  (`.cache/`, `Advanced`, `App`, `Apps`), untracked sha
  `f38b6c9a8af0e22eb51792997359a58ecc47b64c5e7ef51831b2bc71501e390c`.
- Unit `admin_bot`: active/running, MainPID `3833206`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 08:36:44 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.383"}`.
- SQLite: `user_version=66`, tables 178, `schema_migrations=55`; counts
  `action_directives=69`, `obligation_effects=32`, `schema_migrations=55`,
  `shop_orders=92`, `shop_panel_drafts=215`, `shop_panel_windows=0`,
  `shop_panel_deliveries=0`, `shop_panel_links=0`, `shop_votes=49`,
  `shop_vote_ballots=117`, `shop_vote_events=313`, `shop_idempotency=627`,
  `shop_order_events=719`, `shop_ledger=0`, `tg_chat_membership=90`,
  `self_diag_samples=7450`.
- PostgreSQL: available, counts `bot_settings=589`, `bot_roles=4`,
  `bot_admins=4`, `chat_admins=1`, `chat_links=1`, `personas=2`,
  `prompt_revisions=253`, `prompt_activations=255`, `chat_profiles=4`;
  `prompt_revisions` / `prompt_activations` recent max
  `2026-12-23 08:36:49.103052+00:00`; owner settings/prompts/personas
  hashes captured in `checks/deploy_pre_summary.json`.
- Disk: `/dev/vda1` 99G, 37G used, 57G available (40%).
- Backup: existing verified snapshot `local_database_current.db.zst`
  2,728,557,810 B, uncompressed 15,472,488,448 B, `user_version=65`,
  purposes `deploy,pre_migration`; no backup/temp processes or snapshot temp
  files.

## Deploy actions

1. Remote `git fetch origin release/2.58.384-final` fetched exact branch
   commit `38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f` (tree
   `21597811181bbac32bda5a4f351ff344355d9cf1`); ancestry checks base 2.58.383
   ref `49bd97f`, deployed 2.58.383 product `34cbf1fe1`, reviewed candidate
   `0d4dddf6`, merge `37b9e0035`, rollback 2.58.382 ref `3e844754` all OK
   (`checks/deploy_checkout_pre.txt`).
2. Exact checkout as `adminbot`: `git checkout -B release/2.58.384-final
   38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f`; result HEAD exact `38c4ecb0b`,
   tree exact `215978111`, tracked dirty 0, untracked count 4 and names
   unchanged pre==post; `.env` stat (`adminbot:adminbot`, 8348 B, mtime
   `1796554147`), `local_database.db` (`adminbot:adminbot`, 15,570,866,176 B)
   and `media` preserved (`checks/deploy_checkout_apply.txt`).
   `APP_VERSION` file line = `2.58.384`.
3. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: `deployed_sha=38c4ecb0b9b9e7fa0b406273fbd4ebe941b22b4f`,
   `version=2.58.384`, `previous_sha=34cbf1fe1bc70ac72273575ff71310b621d6b49e`,
   `previous_version=2.58.383`, `effect=deploy`,
   `release_branch=release/2.58.384-final`,
   `deployed_at=2026-12-23T09:18:34.059024Z`, `schema=1`,
   `dirty_tracked=false` (`MANIFEST_RC=0`; `checks/deploy_manifest.txt`).
4. One controlled `systemctl restart admin_bot` (window 09:18:42–09:18:51 UTC,
   rc=0; new MainPID `3848400`, start `2026-12-23 09:18:44 UTC`).

## Health / unit / logs

- Unit after restart: active/running, MainPID `3848400`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 09:18:44 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`; old PID `3833206` replaced.
- Local `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.384"}`; public
  `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`,
  same body (at 09:18:50 UTC; `checks/deploy_restart.txt`,
  `checks/deploy_post_summary.json`).
- Deployed git post: HEAD `38c4ecb0b`, tree `215978111`, branch
  `release/2.58.384-final`, tracked dirty 0, untracked 4 unchanged.
- Schema: SQLite `user_version=66`, tables 178, `schema_migrations=55`
  unchanged (schema constants `66/56/55`); no migration executed
  (`migrations: complete | user_version=66 | total 0.0s`); no new tables
  (178 pre==post; 2.58.383 additive tables already present).
- PostgreSQL/state: all tracked counts equal pre==post (`bot_settings=589`,
  `bot_roles=4`, `bot_admins=4`, `chat_admins=1`, `chat_links=1`,
  `personas=2`, `prompt_revisions=253`, `prompt_activations=255`,
  `chat_profiles=4`); all tracked table hashes equal pre==post; prompt
  revisions/activations recent max unchanged
  `2026-12-23 08:36:49.103052+00:00` (no startup prompt/factory cutover in
  this release); owner settings/prompts/personas preserved.
- SQLite tracked table counts all equal pre==post; only `tg_chat_membership`
  content hash changed at equal count 90 during the live restart window
  (runtime membership update, not schema/settings/orders); all other tracked
  table hashes equal.
- Sanitized journal since 09:18:42 UTC (captured 09:21:10 UTC;
  `checks/deploy_log_summary.txt`): 432 lines, traceback headers 0, ERROR lines
  0, WARNING lines 4 (summary_memory smart_archive embedding superseded
  FTS-only, vision capability probe/vision media unavailable, shop-vote tick
  slow), changed-module error/warning/traceback lines 0. Startup markers:
  migrations complete user_version=66, Database initialized, Bot started,
  webapp lifespan started pg_available=True.

## Web shell / assets / CSP / version / UI markers

`checks/deploy_post_web_checks.json` (`ok=true`, problems 0):

- Local/public `/healthz`: 200, `no-store`, `{"status":"ok","version":"2.58.384"}`.
- Local/public `/web/`: 200, `Cache-Control: no-cache, no-store,
  must-revalidate`, CSP header present, shell parity equal (same SHA-256
  `1f4211ec0c9ef44527310be917027fa25cb5b4facdd38b40661bdf0673f55e6d`,
  1,901,824 bytes), `<meta name="app-version" content="2.58.384">`, no
  `__APP_VERSION__` placeholder; shell has `data-chat-links-panel`; deployed
  `web/app.js` contains `/api/access/chat_links`.
- 17 static assets extracted from the shell: 16 release-versioned
  (`?v=2.58.384&h=...`) all local==public with immutable cache and matching
  disk bytes (except `/static/app.css`, whose runtime route substitutes the
  version into the disk template; local==public expected); 1 pre-existing
  poster `/static/neural/brain/prisma-static.png?v=8` local==public==disk with
  its existing `max-age=86400` cache.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`,
  `/api/access/chat_links`: HTTP 401 with `Cache-Control: no-store` local and
  public.

## Deployed code presence

`checks/deploy_code_presence.txt`: deployed HEAD/tree exact; 30 key product
files sha256 equal release commit (`services/chart_renderer.py`,
`chat_links.py`, `event_ingress.py`, `action_runtime.py`,
`capability_catalog.py`, `tool_schemas.py`, `shop_moderation_intent.py`,
`addressee_resolution.py`, `shop_window_delivery.py`,
`direct_chat_service.py`, `managed_directives.py`, `media_send.py`,
`shop_task_plan.py`, `universal_capabilities.py`, `mca_exploration.py`,
`dream_worker.py`, `mca_dream_history.py`, `mca_episodes.py`,
`meme_initiative.py`, `nostalgia_worker.py`, `status_service.py`,
`mca_random_source.py`, `mca_dream_random.py`, `web/api/chat_links.py`,
`web/app.js`, `web/index.html`, `config/settings.py`,
`services/prompt_registry.py`, `AGENTS.md`,
`plans/features/vmq-onto-01/requirements-map.json`;
`HASH_MISMATCH_COUNT=0`, `HASH_MATCH=OK`). Symbols present local and remote:
Q-02/Q-03 `random_ibm_demand`, `auto_refill_disabled`, `joined_inflight`;
QAN consumer influence `emit_influence`, `INFLUENCE_STAGE_DECISION`,
`INFLUENCE_STAGE_PUBLISHED`, `selection_changed` in nostalgia/meme/dream,
`baseline_focus_ref` in dream history, truthful `episode_ids`,
initiative `INFLUENCE_STAGE_PUBLISHED`, status influence details; combined
audit files/markers (`render_chart`, `linked_chat`, `chat_links` runtime/API,
`event_ingress`, `chart_renderer`, shell/API markers); remote
`APP_VERSION=2.58.384`, factory `7a703acc0b6b`, `seal_integrity {}`; tool canon
**34** unique, tail `render_chart`, `linked_chat`, old index30
`shop_service_request`, index31 `browser`, handlers/declarations present;
`AGENTS.md` SHA-256 `245eccd1…` equals owner-updated copy. No prompt/personality/
Style/settings/PERMsoc changes.

## Disk / backup retention

`checks/deploy_disk_backup.txt` (post-deploy):

- `disk audit`: `db_backup` count=1 2,728,557,810 B; `facts_export` 1
  13,773,402 B; `jsonl_retention` 5 32,570 B; `other` 22 269,318 B; total
  2,742,633,100 B (~2.6 GiB).
- `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- `backup status --verify`: `verified=True`, format sqlite-zstd, size
  2,728,557,810 B, uncompressed 15,472,488,448 B, `user_version=65`,
  purposes `deploy,pre_migration`, free bytes 60,564,783,104; `/dev/vda1`
  99G, 37G used, 57G available (40%). Existing verified snapshot retained; no
  new full copy forced for this schema-unchanged code-only release; no backup
  temp processes and no `.local_database_current.snapshot.tmp-*` files remain.

## Rollback readiness

- Code-only rollback to production 2.58.383 product
  `34cbf1fe1bc70ac72273575ff71310b621d6b49e` / release ref
  `49bd97fcea332f11948b9af910ba0f5195e8f4e4` is available: commits present in
  production git, schema constants unchanged (`66/56/55`), no migration
  version bump/DDL rollback needed; exact checkout + one controlled restart
  after quiesce. Not executed (deploy healthy).
- Earlier rollback 2.58.382 `1602efbe8dab7059e883617ccd6dd8f444c9290f` / ref
  `3e84475432b4112badcddef9ee52347bc3fad49c` remains present.

## Pending / deviations / gaps

- **Q-02/Q-03 remain `PENDING`** in the VMQ requirements map pending live/
  preprod provider matrix evidence; local controlled evidence and integration
  PASS do not equal live acceptance.
- **I-01..I-06/Q-09 remain `REVIEW`**; map counts remain 14 REVIEW / 28
  VERIFIED / 7 READY_FOR_LIVE / 24 PENDING (72 additional requirements + 1
  required item VMQ-A-01 = 73); real preprod `consumer-*.json` /
  `same-pool-influence.json` and real provider matrix remain pending;
  `slice-graph.json` remains absent.
- **External blocked:** real IBM QPU credentials/instance/Open Plan queue/job
  (`Q-04`/`QM-08`, `blocked_external`); VMQ remaining Q-05/Q-06 pool
  race/purity evidence and S/U/live rows remain pending/backlog.
- **Live checks not run:** real Telegram/Stars/real product LLM/live TMA
  semantic checks were not run during release preparation/deploy; simulator,
  deterministic real-route/local Chromium UI evidence and production
  health/identity/state checks only. No real IBM/QPU/paid calls, Telegram
  messages or Stars were made by the release executor.
- **R06 72-sample behavioral evaluation remains `blocked_no_product_llm`**
  (no real configured product/judge model pair; no fake PASS).
- Known pre-existing test failures are recorded honestly in `README.md` and
  `checks/` (tool canon 21-set 6 baseline failures; cfg03 4 known historical);
  no product regression of this release. No new-path production errors
  occurred; honest live-state note: `tg_chat_membership` content updated at
  equal count 90 during the restart window; no schema migration and no prompt
  revisions/factory cutover occurred.

## Raw artifacts in `checks/`

`deploy_pre_summary.json`, `deploy_post_summary.json`,
`deploy_post_web_checks.json`, `deploy_code_presence.txt`,
`deploy_checkout_pre.txt`, `deploy_checkout_apply.txt`,
`deploy_manifest.txt`, `deploy_restart.txt`, `deploy_log_summary.txt`,
`deploy_disk_backup.txt`, `release_identity.txt`, `version_meta.txt`.
