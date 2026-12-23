# Release 2.58.382 — R06 audit 23.12 closure: production deployment and verification

Task: `AUDIT-R06-RELEASE-2.58.382` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release commit HEAD:
`1602efbe8dab7059e883617ccd6dd8f444c9290f`
(tree `5e264f90a54a22dea47be3e64463bd1e54eb204f`), branch
`release/2.58.382-r06-audit`; pushed to origin at this exact SHA before deploy.
Release metadata/docs/version/evidence commit (parent of deployed predeploy
package commit): `d228f69b5f1913f3ed9edc38c35c14e2978f0343`
(tree `333281ec3eb9f9d510cea1d0dc97564a7acc370b`).
Reviewed candidate: `e263ebcb0f4a343be58e4ab4bcd786e28b4326f0` (tree
`e5dab958d3b905901f9ee2648e7ee36ed1a5f9b7`; branch
`feature/audit-r06-closure-2026-12-23` kept at this commit). Code commit
`ae192a8ece95f90fe05ffa1f144d8e5dec8d4554` is an ancestor; product runtime on
deployed `1602efbe8` is identical to reviewed candidate `e263ebcb0`
(metadata/docs/version/evidence delta only).

Previous production / rollback target: 2.58.381 product
`f04fb2cd18b54e0c87895fe8302ced9f8c2646c0` (tree
`3f1dcf9caf02ee2987a19a74019ca1104ec58deb`), release ref
`ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`; earlier rollback 2.58.380
`ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` / release ref
`535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`. Ancestry verified on production
before checkout: `ef156bd5`, `e263ebcb0`, `ae192a8ec` and `f04fb2cd1` are
ancestors of `1602efbe8`; rollback commits present in production git.

Restart window: 2026-12-23 05:59:06–05:59:56 UTC, one controlled
`systemctl restart admin_bot` (new unit start 05:59:15 UTC, rc=0); local and
public `/healthz` ready with version `2.58.382` at 05:59:56 / confirmed at
06:00:06 UTC. Manifest `deployed_at`: `2026-12-23T05:58:57.539011Z`.
No product behavior edits in release/deploy, no prompt/personality/Style/
settings/PERMsoc manual changes, no real product-model/paid calls, no real
Telegram messages/Stars, no force push, no DB restore.

## Pre-deploy state (2026-12-23 05:58–05:59 UTC)

- Git: HEAD `f04fb2cd18b54e0c87895fe8302ced9f8c2646c0`, tree
  `3f1dcf9caf02ee2987a19a74019ca1104ec58deb`, branch
  `release/2.58.381-vmq`; tracked dirty 0; untracked 4 (`.cache/`,
  `Advanced`, `App`, `Apps`; summary-probe digest
  `f38b6c9a8af0e22eb51792997359a58ecc47b64c5e7ef51831b2bc71501e390c`).
- Unit `admin_bot`: active/running, MainPID `3749091`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 04:16:09 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.381"}`.
- Schema: SQLite `user_version=66`, tables 172, schema_migrations 55; counts
  `action_directives=69`, `obligation_effects=32`, `shop_orders=92`,
  `shop_panel_drafts=215`, `shop_panel_windows=0`, `shop_panel_deliveries=0`,
  `shop_panel_links=0`, `shop_votes=49`, `shop_vote_ballots=117`,
  `shop_vote_events=313`, `shop_idempotency=627`, `shop_order_events=719`,
  `shop_ledger=0`, `tg_chat_membership=90`, `self_diag_samples=7411`.
- PostgreSQL pre counts+hashes captured in `deploy_pre_summary.json`:
  `bot_settings=589`, `bot_roles=4`, `bot_admins=4`, `chat_admins=1`,
  `chat_links=1`, `personas=2`, `prompt_revisions=251`,
  `prompt_activations=253`, `chat_profiles=4`; checkup prompt rows and recent
  max revisions/activations identical pre==post; owner settings/prompts/
  personas preserved.
- Disk: `/dev/vda1` 99G, 38G used, 57G available (40%).

## Deploy actions

1. Remote `git fetch origin release/2.58.382-r06-audit` fetched exact branch
   commit `1602efbe8dab7059e883617ccd6dd8f444c9290f` (tree
   `5e264f90a54a22dea47be3e64463bd1e54eb204f`); ancestry checks
   base/reviewed/code/previous-deployed all OK (`deploy_checkout_pre.txt`).
2. Exact checkout as `adminbot`: `git checkout -B release/2.58.382-r06-audit
   1602efbe8dab7059e883617ccd6dd8f444c9290f`; result HEAD exact
   `1602efbe8`, tree exact `5e264f90a`, tracked dirty 0, untracked count 4
   and digest unchanged pre==post; `.env` stat (`adminbot:adminbot`, 8348 B,
   mtime `1796554147`), `local_database.db` (adminbot/adminbot, 15,518,683,136
   B) and `media` preserved (`deploy_checkout_apply.txt`).
3. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: `deployed_sha=1602efbe8dab7059e883617ccd6dd8f444c9290f`,
   `version=2.58.382`, `previous_sha=f04fb2cd18b54e0c87895fe8302ced9f8c2646c0`,
   `previous_version=2.58.381`, `effect=deploy`,
   `release_branch=release/2.58.382-r06-audit`,
   `deployed_at=2026-12-23T05:58:57.539011Z`, `schema=1`,
   `dirty_tracked=false` (`MANIFEST_RC=0`, `deploy_manifest.txt`).
4. One controlled `systemctl restart admin_bot` (window 05:59:06–05:59:56 UTC,
   rc=0; new MainPID `3782803`, start `2026-12-23 05:59:15 UTC`).

## Health / unit / logs

- Unit after restart: active/running, MainPID `3782803`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 05:59:15 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`; old PID `3749091` replaced.
- Local `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.382"}`; public
  `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`,
  same body (confirmed 06:00:06 UTC; `deploy_restart_recheck.txt`,
  `deploy_post_summary.json`).
- Deployment note (honest): the initial restart polling loop in
  `deploy_restart.txt` reached its 25s cap before the process bound port 8000
  because startup completed in ~41s (PID 3782803 start 05:59:15, webapp
  lifespan started 05:59:52); the immediate follow-up recheck on the same PID
  at 06:00:06 UTC returned HTTP 200 / `2.58.382` locally and publicly. No
  second restart was performed and there was no crash/restart (NRestarts=0).
- Deployed git: HEAD `1602efbe8dab7059e883617ccd6dd8f444c9290f`, tree
  `5e264f90a54a22dea47be3e64463bd1e54eb204f`, branch
  `release/2.58.382-r06-audit`, tracked dirty 0; untracked count 4 unchanged;
  `.deploy/release.json` matches deployed SHA/version.
- Startup journal (`deploy_log_summary.txt`, sanitized): new PID `3782803`
  logged `migrations: start | current user_version=66 | pending=[]`,
  `migrations: complete | user_version=66`, `Database initialized`,
  `Bot started, listening for messages...` (05:59:51 UTC),
  `[webapp] lifespan started | pg_available=True` (05:59:52 UTC). No schema
  migration occurred.
- Journal since 05:59:06 UTC (captured ~06:01 UTC): 400 lines, 3 traceback
  headers, 1 ERROR line, 7 WARNING lines; **changed R06 closure module
  error/traceback lines: 0**. Observed known pre-existing startup/runtime
  items: IBM QRNG `permission_denied` task/startup failure (same at prior
  2.58.380/2.58.381 restarts), vision capability/media unavailable and slow
  claim sweep, shop-vote tick slow, `smart_archive` embedding superseded
  warning. No new-path production errors.

## Schema, state and preservation

- SQLite `user_version` remains `66` (no migration expected/applied); tables
  172; schema_migrations 55. All tracked table counts identical pre==post
  (`action_directives=69`, `obligation_effects=32`, `schema_migrations=55`,
  `shop_idempotency=627`, `shop_ledger=0`, `shop_order_events=719`,
  `shop_orders=92`, `shop_panel_drafts=215`, `shop_panel_windows=0`,
  `shop_panel_deliveries=0`, `shop_panel_links=0`, `shop_vote_ballots=117`,
  `shop_vote_events=313`, `shop_votes=49`, `tg_chat_membership=90`,
  `self_diag_samples=7411`).
- Stable SQLite table row hashes pre==post for 15/16 tracked tables;
  `tg_chat_membership` count remains 90 and row hash changed due expected
  startup membership metadata sync (`updated_at`), no membership count/
  identity loss.
- PostgreSQL pre==post counts+hashes identical for all captured tables:
  `bot_settings=589`, `bot_roles=4`, `bot_admins=4`, `chat_admins=1`,
  `chat_links=1`, `personas=2`, `prompt_revisions=251`,
  `prompt_activations=253`, `chat_profiles=4`; checkup prompt rows and recent
  max revision/activation timestamps identical pre==post. Owner settings/
  prompt/personality preserved; no manual edits.
- Protected scope preserved: no changes in release/deploy to prompts,
  personality/Style, settings, PERMsoc, shop/selfdiag/P0/R04/R05B/R06/VMQ;
  schema constants `66/56/55`; no migration.

## Web shell / static contract

Raw results in `deploy_post_web_checks.json` (`ok=true`, `problems=[]`):

- Local and public `/web/` and `/web/shop`: HTTP 200,
  `Cache-Control: no-cache, no-store, must-revalidate`, CSP present,
  `<meta name="app-version" content="2.58.382">`, no `__APP_VERSION__`
  placeholder. Shell `/web/` bytes 1,894,637 sha256
  `9157db7fc9a81fb4bb4cff3e1b7330251bfa9e7e12e00dc7134f71306c83f016`
  local==public; `/web/shop` bytes 39,496 sha256
  `e68048644dcd6aef55e9b3f7bfe4f45a3081848390c5ea5eeeebaf13b30bf982`
  local==public.
- All versioned shell/shop assets local==public==on-disk (23 + 5): e.g.
  `/web/app.js?v=2.58.382&h=f0baf35e3b2d` sha256
  `f0baf35e3b2ded2fc580c4bfe05366e20fba9823b5b94cc197226c8debfb13c7`;
  `/static/app.css?v=2.58.382&h=134aa7c36e3c` version-substituted sha256
  `134aa7c36e3c037bf3044c07e8fcf6b5dbe33027429e58c8af9da5d7208d0472` (raw CSS contains the existing `__APP_VERSION__` token
  substituted by the web pipeline); `/static/neural/brain/prisma-static.png?v=8`
  cache `public, max-age=86400`.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`:
  HTTP 401 with `Cache-Control: no-store` local and public.

## Deployed code presence

`deploy_code_presence.txt`: deployed HEAD/tree exact; product file sha256 on
production equal release commit (`services/prompt_composer.py` `8335b79e…`,
`services/free_tasks.py` `411582cd…`, `services/factcheck_orchestrator.py`
`d0e64d0b…`, `services/llm_client.py` `a200e330…`,
`services/direct_chat_service.py` `d57714fa…`,
`services/managed_directives.py` `b2afa333…`,
`evidence/r06-personality-all-replies/scripts/behavioral_eval.py`
`b7715adc…`, `config/settings.py` `eeff814d…`, `web/app.js` `f0baf35e…`,
`web/index.html` `3440ecd3…`, `README.md` `dbc32437…`, `CHANGELOG.md`
`30d52473…`; `HASH_MATCH=OK`). Symbols present in deployed code:
`ProtectedText`, `authorial_template`, `_FACT_DATE_RE`, `_FACT_TIME_RE`,
`_FACT_GROUP_NUM_RE`, `_fact_signature`, sealed status/negation prose,
`_validate_protected_output`, `handlers/summary.py authorial=True`,
`free_tasks.py ProtectedText(text, protected=(text,), authorial=False)`,
`factcheck_orchestrator.py persona_short_reply`/`task_id`,
`behavioral_eval.py _KNOWN_PROVIDER_PREFIXES`, `_KNOWN_MODEL_FAMILIES`,
`_judge_independence`, `unknown_model_identity`, `distinct_known_models`, and
`APP_VERSION = "2.58.382"` (`2.58.383` absent).

## Disk / backup retention

`deploy_disk_backup.txt`, `deploy_backup_ensure.json`:

- `disk audit`: `db_backup` count=1 2,728,557,810 B; `facts_export` 1
  13,773,402 B; `jsonl_retention` 5 32,570 B; `other` 22 269,318 B; total
  2,742,633,100 B (~2.6 GiB).
- `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- `backup status --verify`: `verified=true`, format sqlite-zstd, size
  2,728,557,810 B, uncompressed 15,472,488,448 B, `user_version=65`,
  purposes `deploy,pre_migration`, free bytes 60,601,860,096; `/dev/vda1`
  99G, 37G used, 57G available (40%). No backup/temp processes remain; no
  `.local_database_current.snapshot.tmp-*` files remain.
- **Backup note (honest):** `backup ensure --purpose deploy --release-class
  code-only --old-code-schema-compatible yes` failed closed with
  `no suitable verified existing snapshot for code-only release; refusing to
  create a new full copy solely for deploy` (same as prior 2.58.381 deploy:
  existing verified snapshot records `user_version=65` while live schema is
  66). The existing verified snapshot was retained; no new full copy was
  forced and no DB restore/downgrade was needed. Code-only rollback to
  2.58.381 remains safe without DB restore.

## Rollback readiness

- Code-only rollback to production 2.58.381 product
  `f04fb2cd18b54e0c87895fe8302ced9f8c2646c0` / release ref
  `ef156bd5ca0dc79eef1039b8a0af48c26b24fecd` is available: commits present in
  production git; schema unchanged (`66/56/55`), no migration occurred, so no
  DB downgrade/restore required. Would require exact checkout + one controlled
  restart after quiesce. Not executed (deploy healthy).
- Earlier rollback 2.58.380
  `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` / ref
  `535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c` remains present.

## Pending / deviations / gaps

- **Live product/judge model behavioural acceptance remains
  `blocked_no_product_llm`:** 72-sample design was not executed against a
  real configured product LLM + independent judge pair in this container. No
  fake PASS or status inflation.
- Real Telegram/browser semantic acceptance was not run during release/
  deploy. Deterministic simulator/handler/storage evidence and production
  health/identity/state checks only; no real Telegram messages, Stars, paid
  calls or production secrets were used.
- Combined audit 23.12 branch (addressee selection/unmute/private delivery/
  directives/moderation/action-router) remains an active separate branch and
  is not included in this R06 closure release.
- Known pre-existing test failures remain documented honestly in `README.md`
  and `checks/` (3 stale selfdiag test doubles, 5 historical prompt-field/
  webapp_hotfix7 stale assertions, 2 Playwright-environment errors); no
  product failure of this release. No new-path production errors occurred.
- Honest operational notes: startup took ~41s (longer than the 25s initial
  health loop; follow-up same-PID recheck confirmed 200/`2.58.382`); known
  IBM `permission_denied` startup warnings/task failure continued; backup
  code-only ensure failed closed as before.

## Raw artifacts in `checks/`

`deploy_pre_summary.json`, `deploy_post_summary.json`,
`deploy_post_web_checks.json`, `deploy_code_presence.txt`,
`deploy_checkout_pre.txt`, `deploy_checkout_apply.txt`,
`deploy_manifest.txt`, `deploy_restart.txt`, `deploy_restart_recheck.txt`,
`deploy_log_summary.txt`, `deploy_pre_disk_backup.txt`,
`deploy_disk_backup.txt`, `deploy_backup_ensure.json`,
`release_identity.txt`, `version_meta.txt`.
