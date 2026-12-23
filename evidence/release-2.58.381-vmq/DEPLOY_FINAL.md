# Release 2.58.381 — VMQ Q-02/Q-03 local slice: production deployment and verification

Task: `VMQ-RELEASE-2.58.381` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release commit HEAD:
`f04fb2cd18b54e0c87895fe8302ced9f8c2646c0`
(tree `3f1dcf9caf02ee2987a19a74019ca1104ec58deb`), branch
`release/2.58.381-vmq`; pushed to origin at this exact SHA before deploy.
Release metadata/docs/version/evidence commit (parent of deployed evidence
commit): `ce1ae958352f4c78d3b5ef7becc9dd83bdd1bf6c`
(tree `907db14747a3131fc5bd311d37d0f2f42e495ab0`).
Reviewed candidate: `cd4116b3801921c663e0541dadd54dcff3c58463` (tree
`40150444c89938e1cdb8db2503f0365e2a2cc933`; branch
`feature/vmq-onto-01-continuation` kept at this commit). Code commits
`cd57fbc1b58a48c7f8f35182ba247a4b2fcaea5e` and
`1b4f1590d2f321b32e7155da41237b011ca05814` are ancestors; product runtime on
deployed `f04fb2cd1` is identical to reviewed candidate `cd4116b38`
(metadata/docs/version/evidence delta only).

Previous production / rollback target: 2.58.380 product
`ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` (tree
`3c5925d89b2ed89f620cc96317ae3ba8b3771b24`), release ref
`535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`; earlier rollback 2.58.379
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / release ref
`0c62a5d3b8d39b68768364281715a0a4fcea0f0e`. Ancestry verified on production
before checkout: `535b38f5` and `cd4116b38` are ancestors of `f04fb2cd1`;
rollback commits present in production git.

Restart window: 2026-12-23 04:16:03–04:16:21 UTC, one controlled
`systemctl restart admin_bot` (new unit start 04:16:09 UTC, rc=0); local and
public `/healthz` ready with version `2.58.381` at 04:16:21 UTC. Manifest
`deployed_at`: `2026-12-23T04:15:56.846283Z`.
No product behavior edits in release/deploy, no prompt/personality/Style/
settings/PERMsoc manual changes, no real IBM/QPU/paid calls, no real Telegram
messages/Stars, no force push, no DB restore.

## Pre-deploy state (2026-12-23 04:13–04:16 UTC)

- Git: HEAD `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc`, tree
  `3c5925d89b2ed89f620cc96317ae3ba8b3771b24`, branch
  `release/2.58.380-selfdiag`; tracked dirty 0; untracked 606 (summary-script
  sha `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`).
- Unit `admin_bot`: active/running, MainPID `3645783`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 03:13:16 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.380"}`.
- Schema: SQLite `user_version=66`, tables 173, schema_migrations 55; counts
  `action_directives=69`, `obligation_effects=32`, `shop_orders=92`,
  `shop_panel_drafts=215`, `shop_panel_windows=0`, `shop_panel_deliveries=0`,
  `shop_panel_links=0`, `shop_votes=49`, `shop_vote_ballots=117`,
  `shop_vote_events=313`, `shop_idempotency=627`, `shop_order_events=719`,
  `shop_ledger=0`, `tg_chat_membership=90`, `self_diag_samples=7391`.
- PostgreSQL pre counts+hashes captured in `deploy_pre_summary.json`:
  `bot_settings=589`, `bot_roles=4`, `bot_admins=4`, `chat_admins=1`,
  `chat_links=1`, `personas=2`, `prompt_revisions=251`,
  `prompt_activations=253`, `chat_profiles=4`; checkup prompt rows/last max
  identical; owner settings/prompts/personas preserved.
- Disk: `/dev/vda1` 99G, 38G used, 57G available (40%).

## Deploy actions

1. Remote `git fetch origin release/2.58.381-vmq` fetched exact branch commit
   `f04fb2cd18b54e0c87895fe8302ced9f8c2646c0`; ancestry `535b38f5` and
   `cd4116b38` OK.
2. Production checkout initially hit pre-existing ownership conflicts:
   many git refs/objects and tracked files/dirs created by earlier deploys
   were `root:root`, so the `adminbot` checkout could not replace 20 tracked
   paths (failed partial branch switch reported errors in the first attempt).
   Resolved by normalizing ownership of `.git`, existing tracked files and
   tracked parent directories to `adminbot:adminbot` (no untracked runtime
   files, `.env`, DB or media contents changed), then clean
   `git checkout -f HEAD` on `release/2.58.381-vmq`. Result: HEAD exact
   `f04fb2cd1`, tree exact `3f1dcf9ca`, tracked dirty 0, untracked count 606
   and summary-script untracked SHA unchanged pre==post; `.env` stat
   (`adminbot:adminbot`, 8348 B, mtime `1796554147`), `local_database.db`
   (adminbot/adminbot) and `media` preserved.
3. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: `deployed_sha=f04fb2cd18b54e0c87895fe8302ced9f8c2646c0`,
   `version=2.58.381`, `previous_sha=ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc`,
   `previous_version=2.58.380`, `effect=deploy`,
   `release_branch=release/2.58.381-vmq`,
   `deployed_at=2026-12-23T04:15:56.846283Z`, `schema=1`,
   `dirty_tracked=false` (MANIFEST_RC=0).
4. One controlled `systemctl restart admin_bot` (window 04:16:03–04:16:21 UTC,
   rc=0; new MainPID `3749091`, start `2026-12-23 04:16:09 UTC`).

## Health / unit / logs

- Unit after restart: active/running, MainPID `3749091`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 04:16:09 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`; old PID `3645783` replaced.
- Local `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.381"}`; public
  `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`,
  same body.
- Deployed git: HEAD `f04fb2cd18b54e0c87895fe8302ced9f8c2646c0`, tree
  `3f1dcf9caf02ee2987a19a74019ca1104ec58deb`, branch `release/2.58.381-vmq`,
  tracked dirty 0; untracked 606 unchanged; `.deploy/release.json` matches
  deployed SHA/version.
- Startup journal (`checks/deploy_log_summary.txt`, sanitized): new PID
  `3749091` logged `migrations: start | current user_version=66 | pending=[]`,
  `migrations: complete | user_version=66`, `Database initialized`,
  `Bot started, listening for messages...`, `[webapp] lifespan started |
  pg_available=True`. No schema migration occurred.
- Journal since 04:16:03 (captured 04:19 UTC): 785 lines, 14 traceback
  headers, 3 ERROR lines, 21 WARNING lines; **new-path errors
  (`random_ibm_demand`/`job_submitted`/`auto_refill_disabled`/
  `_selection_after_draw`/`build_dream_source`/fallback transition helpers):
  0**. Observed known pre-existing startup/runtime items: IBM QRNG startup
  refill failed with `permission_denied` (`random.ibm_job` task dead-failed,
  `random_batch` failed `permission_denied`, incident opened), semantic lag
  probe warnings, slow vision claim sweep / shop-vote ticks, `mca_experience`
  review-checkpoint rollback warning/error. These are existing components and
  the same IBM permission failure occurred at the previous 2.58.380 restart.
- **New path observed active in production (default ON):** at 04:19:11 UTC
  the running bot emitted durable `random_ibm_demand`
  `outcome=skipped`, `decision=not_submitted`, `reason=permission_denied`,
  `origin=operation`, `purpose=meme_trigger`, `job_id=null`,
  `task_job_id=null`, `primary_provider=ibm_quantum`,
  `resolved_primary=ibm_quantum`, `effective_provider=anu`,
  `effective_source=quantum`, `effective_order=[ibm_quantum, anu, lfdr]`,
  plus one `random_fallback` with `reason_code=fallback_engaged`,
  `transition=provider`, `effective_local_prng=false`,
  `effective_provider=anu` and blocker `permission_denied`. No
  `job_submitted` event; `task_jobs` shows the existing startup background
  `random.ibm_job` failed `permission_denied` (04:16:16–04:16:22 UTC) with
  no real QPU job/paid call submitted.

## Schema, state and preservation

- SQLite `user_version` remains `66` (no migration expected/applied); tables
  173; schema_migrations 55; `shop_panel_deliveries`/`shop_panel_links` still
  present (0 rows).
- Stable SQLite table row hashes pre==post: `action_directives`,
  `obligation_effects`, `schema_migrations`, `shop_idempotency`, `shop_ledger`,
  `shop_order_events`, `shop_orders`, `shop_panel_drafts`,
  `shop_panel_windows`, `shop_panel_deliveries`, `shop_panel_links`,
  `shop_vote_ballots`, `shop_vote_events`, `shop_votes`, `bot_settings`,
  `self_diag_samples` (7391). `tg_chat_membership` count remains 90; row hash
  changed due expected startup membership metadata sync (`updated_at`), no
  membership count/identity loss.
- PostgreSQL pre==post counts+hashes for all captured tables: `bot_settings`
  589, `bot_roles` 4, `bot_admins` 4, `chat_admins` 1, `chat_links` 1,
  `personas` 2, `prompt_revisions` 251, `prompt_activations` 253,
  `chat_profiles` 4. No new prompt rows/activations; checkup prompt rows and
  recent max timestamps identical pre==post. Owner settings/prompt/personality
  preserved; no manual edits.
- Protected scope preserved: no changes in release/deploy to prompts,
  personality/Style, settings, PERMsoc, shop/selfdiag/P0/R04/R05B/R06 code.

## Web shell / static contract

Raw results in `checks/deploy_post_web_checks.json` (`ok=true`, `problems=[]`):

- Local and public `/web/` and `/web/shop`: HTTP 200,
  `Cache-Control: no-cache, no-store, must-revalidate`, CSP present,
  `<meta name="app-version" content="2.58.381">`, no `__APP_VERSION__`
  placeholder. Shell `/web/` bytes 1,894,637 sha256
  `18669c058d58fa52d1a4a426927290f966091176b8578b1e788cb5f8d210a269`
  local==public; `/web/shop` bytes 39,496 sha256
  `b134e65a8e8395005c9ffd31fbf30305a1dda5b5082dedb8a16dfa3f4263d4b1`
  local==public.
- Versioned assets `public, max-age=31536000, immutable` HTTP 200:
  `/web/app.js?v=2.58.381&h=f0baf35e3b2d` local==public==on-disk sha256
  `f0baf35e3b2ded2fc580c4bfe05366e20fba9823b5b94cc197226c8debfb13c7`;
  `/static/app.css?v=2.58.381&h=6876fe4e24a7` local==public==version-substituted
  on-disk sha256
  `6876fe4e24a7af7a43756b606011083ffdd42048163640ccd4c8f39ba36df5f5`
  (raw CSS has `__APP_VERSION__` token substituted to `2.58.381` by the
  existing web pipeline).
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`:
  HTTP 401 with `Cache-Control: no-store` local and public.

## Deployed code presence

`checks/deploy_code_presence.txt`: deployed HEAD/tree exact; product file
sha256 on production equal release commit
(`services/mca_random_source.py` `f74a1df7…`,
`services/mca_process_registry.py` `8f52d604…`,
`config/settings.py` `90b752a1…`, `web/app.js` `f0baf35e…`,
`web/index.html` `3440ecd3…`, `README.md` `43456207…`, `CHANGELOG.md`
`c82f49ab…`). Symbols present in deployed code: `random_ibm_demand`,
`auto_refill_disabled`, `_ibm_demand_first`, `_selection_after_draw`,
`_note_provider_result_transition`, `_note_fallback_transition`,
`build_dream_source`, `on_submitted`, registry `random_ibm_demand`, and
`APP_VERSION = "2.58.381"`.

## Disk / backup retention

`checks/deploy_disk_backup.txt`, `checks/deploy_backup_ensure.json`:

- `disk audit`: `db_backup` count=1 2,728,557,810 B; `facts_export` 1
  13,773,402 B; `jsonl_retention` 5 32,570 B; `other` 22 269,318 B; total
  2,742,633,100 B (~2.6 GiB).
- `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- `backup status --verify`: `verified=true`, format sqlite-zstd, size
  2,728,557,810 B, uncompressed 15,472,488,448 B, `user_version=65`,
  purposes `deploy,pre_migration`, free bytes 60,427,935,744; `/dev/vda1` 99G,
  38G used, 57G available (40%). No backup/temp processes remain; no
  `.local_database_current.snapshot.tmp-*` files remain.
- **Backup note (honest):** `backup ensure --purpose deploy --release-class
  code-only --old-code-schema-compatible yes` failed closed with
  `no suitable verified existing snapshot for code-only release; refusing to
  create a new full copy solely for deploy` (same as prior 2.58.380 deploy:
  existing verified snapshot records `user_version=65` while live schema is
  66). The existing verified snapshot was retained; no new full copy was
  forced and no DB restore/downgrade was needed. Code-only rollback to
  2.58.380 remains safe without DB restore.

## Rollback readiness

- Code-only rollback to production 2.58.380 product
  `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` / release ref
  `535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c` is available: commits present in
  production git; schema unchanged (`66/56/55`), no migration occurred, so
  no DB downgrade/restore required. Would require exact checkout + one
  controlled restart after quiesce. Not executed (deploy healthy).
- Earlier rollback 2.58.379
  `d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / ref
  `0c62a5d3b8d39b68768364281715a0a4fcea0f0e` remains present.

## Pending / deviations / gaps

- Q-02/Q-03 remain `PENDING` in
  `plans/features/vmq-onto-01/requirements-map.json`: deployment and observed
  production event emission are not live/provider acceptance; independent
  post-deploy live matrix/provider evidence is still required.
- External blocked residuals unchanged: real IBM QPU job/credentials/Open Plan
  queue/measurements (`Q-04`/`QM-08`), real external provider matrix
  (IBM/ANU/LfDR) for Q-02, Q-03 bounded adaptive wait and
  `fresh_used`/`inflight_shared_used`/`pooled_used`/deadline accounting,
  remaining Q-05/Q-06/Q-09/S/U/I/R rows. No fake PASS or status inflation.
- Known pre-existing test failures remain documented in `README.md` and
  `checks/` (`test_reason_codes_additive_only`, stale selfdiag test doubles,
  stale CFG03 lists, historical stale status-widget assertions).
- Honest operational notes: checkout ownership normalization was required on
  production (pre-existing root-owned tracked paths from earlier deploys);
  known IBM `permission_denied` startup warnings/task failure continued;
  backup code-only ensure failed closed as before. No new-path production
  errors occurred.

## Raw artifacts in `checks/`

`deploy_pre_summary.json`, `deploy_post_summary.json`,
`deploy_post_web_checks.json`, `deploy_code_presence.txt`,
`deploy_log_summary.txt`, `deploy_post_runtime_activity.txt`,
`deploy_disk_backup.txt`, `deploy_pre_disk_backup.txt`,
`deploy_backup_ensure.json`, `deploy_checkout_pre.txt`,
`deploy_manifest.txt`, `deploy_restart.txt`.
