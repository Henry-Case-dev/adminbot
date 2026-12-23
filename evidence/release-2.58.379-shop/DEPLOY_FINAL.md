# Release 2.58.379 — shop audit: production deployment and verification

Task: `SHOP-RELEASE-2.58.379` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release commit HEAD:
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162`
(tree `2ecc304e557774f167bd4239e65561baab220652`), branch
`release/2.58.379-final`; pushed to origin at this exact SHA before deploy.
Release metadata commit (parent of deployed evidence commit):
`dce2664b063dac4c49caffb1bfaec6272771cd92`
(tree `208620559526047e8ff04e6ee2d4331a907822a1`); metadata/docs/version +
copied independent review evidence only.
This `DEPLOY_FINAL.md` + deploy check artifacts are an evidence-only child
commit on top of `d6704b5c1` on the same branch (product runtime identical,
no product edits).

Reviewed candidates:
- integration `4f4681e10866e96722d4fe2eedc99a6e8f23ce49` (tree
  `4f7a28088a17220b979563b9cfd1558936dfca09`), PASS
  `independent-review/integration-review/REVIEW.md`;
- release-fix `3be32bd009b2198f513083177e34eeba47c1b709` (tree
  `4b7277fb2095b476bbbff275e8bb0b667f35641f`, notice logical-key fix), PASS
  `independent-review/integration-review2/REVIEW.md`.
Product runtime on deployed `d6704b5c1` is identical to `3be32bd00`.

Previous production / rollback target: 2.58.378 R06 product
`a793ed63f68785b340c278657f6b29dae2489d4b` (tree
`efd402e9066aebd9b68f79d1f96944f412ef33ff`), release ref
`607474712601bcf9208727fae4e7fcc2077e234b`; earlier rollback 2.58.377
`60589314862a6b55cf62f9d89d8f7e37e69168e0`.
Ancestry verified on production before checkout: `a793ed63f`, `607474712`,
`3be32bd00`, `4f4681e10` all ancestors of `d6704b5c1`; rollback commits
present in production git.

Restart window: 2026-12-23 01:56:07–01:56:19 UTC command window, one
controlled `systemctl restart admin_bot` (new unit start 01:56:19 UTC, rc=0);
local `/healthz` ready with version `2.58.379` at 01:56:58 UTC.
Manifest `deployed_at`: `2026-12-23T01:55:59.427003Z`.
No product behavior edits, no prompt/personality/settings/PERMsoc manual
changes, no real Telegram test messages/Stars, no force push, no DB restore.

## Pre-deploy state (2026-12-23 01:40–01:56 UTC)

- Git: HEAD `a793ed63f68785b340c278657f6b29dae2489d4b`, tree
  `efd402e9066aebd9b68f79d1f96944f412ef33ff`, branch
  `release/2.58.378-r06`; tracked dirty 0; untracked 606 (script hash
  `29fcf9c9d8cfa3345f223568e25a10197540b8c559ba414958b511e4b095d4bd`).
- Unit `admin_bot`: active/running, MainPID `3436957`, NRestarts=0,
  ExecMainStatus=0, start `Tue 2026-12-22 16:14:21 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.378"}`.
- Schema: SQLite `user_version=65`, schema_migrations=54, tables=170 (our
  `sqlite_master` count excluding `sqlite_%`); constants
  `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`; no
  `shop_panel_deliveries`/`shop_panel_links` tables.
- SQLite counts pre: `action_directives=69`, `obligation_effects=32`,
  `shop_orders=92`, `shop_panel_drafts=215`, `shop_panel_windows=0`,
  `shop_vote_ballots=117`, `shop_vote_events=313`, `shop_votes=49`,
  `shop_idempotency=627`, `shop_order_events=719`, `shop_ledger=0`,
  `tg_chat_membership=90`.
- Prompt pins pre: `FACTORY_SET_SHA256_12 f2fcbcef6056`,
  `factory_set_fingerprint f2fcbcef6056`, `seal_integrity {}`; owner labels
  `factcheck.subject=factcheck-subject-s13-p0-live-fix`,
  `temporal.analyst=temporal-analyst-fct113-192-u1-p0-live-fix3`,
  `temporal.validator=temporal-validator-fc04-corrective-p0-live-fix3`;
  shop labels `shop.task_plan=shop-task-plan-10`/`bc00a956469a`,
  `shop.moderation.intent=shop-moderation-intent-10`/`6191ccca6d9b`.
- PostgreSQL 9 table counts/hashes pre: `bot_settings` 589, `bot_roles` 4,
  `bot_admins` 4, `chat_admins` 1, `chat_links` 1, `personas` 2,
  `prompt_revisions` 249, `prompt_activations` 251, `chat_profiles` 4.
- Disk: `/dev/vda1` 99G, 37G used, 57G available (40%).
- Pre-migration backup: `backup ensure --purpose deploy --release-class ddl`
  created fresh verified snapshot at `2026-12-23T01:54:49.094460Z`:
  `local_database_current.db.zst`, sqlite-zstd, size 2,728,557,810 B,
  uncompressed 15,472,488,448 B, `sqlite.user_version=65`,
  `integrity_check=ok`, sha256 `88a60dc337130eae9827c062f8d8db4ec61458a56201968376636c8f92e7f7ce`,
  purposes `deploy,pre_migration`, `verified=true`. The earlier existing
  daily snapshot was also verified (`user_version=65`) but superseded by
  this fresh DDL snapshot.

## Deploy actions

1. Remote `git fetch --prune origin` fetched new `release/2.58.379-final`
   (`d6704b5c1`) and `release/2.58.379-shop` (`3be32bd00`) refs; pre-existing
   remote refs with legacy root ownership could not be updated as adminbot
   (non-blocking; exact release/rollback commit objects present and ancestry
   verified).
2. Checkout exact `d6704b5c13c7ab857fb5b0df0bedce9c60a68162` to local branch
   `release/2.58.379-final`. First adminbot checkout partially hit legacy
   root-owned paths (`tools/virtual_sim_viewer/model.py`, `render.py`) and
   missing 2.58.378 evidence paths; repaired with `git checkout -- .` as
   root, then restored adminbot ownership for changed refs/files/`.deploy`,
   yielding exact HEAD/tree, tracked dirty 0, untracked 606 and same list
   hash `29fcf9c9...` as pre.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`:
   `deployed_sha=d6704b5c13c7ab857fb5b0df0bedce9c60a68162`,
   `version=2.58.379`, `previous_sha=a793ed63f68785b340c278657f6b29dae2489d4b`,
   `previous_version=2.58.378`, `effect=deploy`,
   `release_branch=release/2.58.379-final`,
   `deployed_at=2026-12-23T01:55:59.427003Z`, `schema=1`,
   `dirty_tracked=false`.
4. One `systemctl restart admin_bot` (window 01:56:07–01:56:19 UTC, rc=0;
   new MainPID `3618808`, start `2026-12-23 01:56:19 UTC`).

## Health / unit / logs

- Unit after restart: active/running, MainPID `3618808`, NRestarts=0,
  ExecMainStatus=0, start `Wed 2026-12-23 01:56:19 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`; old PID `3436957` replaced.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`,
  body `{"status":"ok","version":"2.58.379"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200,
  `Cache-Control: no-store`, same body.
- Deployed git: HEAD `d6704b5c13c7ab857fb5b0df0bedce9c60a68162`, tree
  `2ecc304e557774f167bd4239e65561baab220652`, branch
  `release/2.58.379-final`, tracked dirty 0; untracked 606 / list hash
  unchanged `29fcf9c9d8cfa3345f223568e25a10197540b8c559ba414958b511e4b095d4bd`;
  `.deploy/release.json` matches deployed SHA/version.
- Startup journal events (sanitized summary in
  `checks/deploy_log_summary.txt`): migration start `current user_version=65`,
  `migration v66: shop window deliveries ready`, `migration v66 applied |
  shop_window_deliveries_v66`, `migrations: complete | user_version=66 |
  total 12.1s`, `Database initialized`, `[shop] legacy public windows closed
  | {'closed': 11, 'keyboard_removed': 0, 'deferred': 0, 'skipped': 0}`,
  `Bot started`, `lifespan started | pg_available=True`, polling started.
- Journal error/warning summary (~618 lines since 01:56:07 UTC): 3 traceback
  headers, 1 ERROR line, 4 WARNING lines — all known pre-existing IBM QRNG
  `permission_denied`/`IbmError` task, known embedding superseded FTS-only
  warning, and known `shop_vote_lifecycle` slow-tick warning. **New-path
  errors: 0** across shop personal/window delivery, shop cancel, legacy
  public closure, shop panel and votes paths; no `window cleanup failed` or
  `legacy window close failed`. Legacy closure logs contain only message ids
  and permanent TelegramBadRequest outcomes; no personal message texts.
  No Telegram test messages were sent.

## Schema migration and preservation

- SQLite `user_version` 65→66; schema_migrations 54→55 with new step
  `(66, shop_window_deliveries_v66)`; tables 170→172; new tables
  `shop_panel_deliveries` and `shop_panel_links` present and empty (0 rows);
  constants global `66`, `SHOP_SCHEMA_VERSION=56`,
  `SHOP_VOTES_SCHEMA_VERSION=55`.
- Old rows/IDs preserved: `action_directives` 69, `obligation_effects` 32,
  `shop_votes` 49, `shop_vote_ballots` 117, `shop_vote_events` 313,
  `shop_idempotency` 627, `shop_order_events` 719, `shop_ledger` 0 — all
  row hashes identical pre→post.
- `shop_orders`: 92 rows same IDs and all existing columns identical
  pre→post; only additive nullable `invoice_link` column added by reviewed
  candidate `ensure_schema` (`_ensure_order_columns`). No orders/invoices
  created; frozen terms/quote JSON unchanged.
- `shop_panel_drafts`: all 215 rows preserved by ID/token; exactly 11 rows
  updated by startup legacy-public closure (`closed=11, skipped=0`) — old
  public anchors cleared (`panel_message_id=NULL`, `session_message_id=NULL`,
  revision/updated_at/reply_target JSON updated); no personal text leak; old
  public buttons revoked; no order/invoice.
- `shop_panel_windows`: 0 rows before and after.
- `tg_chat_membership`: all 90 rows preserved; 81 rows updated only metadata
  fields by startup MTProto full sync (`updated_at`), expected runtime
  maintenance.
- Prompt pins post: owner labels `factcheck.subject`,
  `temporal.analyst`, `temporal.validator` and their seals unchanged;
  reviewed shop label changes only:
  `shop.task_plan` `shop-task-plan-10`/`bc00a956469a` →
  `shop-task-plan-11`/`52b2ce71af3d`;
  `shop.moderation.intent` `shop-moderation-intent-10`/`6191ccca6d9b` →
  `shop-moderation-intent-11`/`6509c2130b5d`;
  `FACTORY_SET_SHA256_12 f2fcbcef6056` → `0926fa66c65f`,
  `factory_set_fingerprint 0926fa66c65f`, `seal_integrity {}`.
- PostgreSQL: `bot_settings` 589, `bot_roles` 4, `bot_admins` 4,
  `chat_admins` 1, `chat_links` 1, `personas` 2, `chat_profiles` 4 —
  counts+hashes identical pre→post (no owner settings/personality/roles
  edits). `prompt_revisions` 249→251 and `prompt_activations` 251→253:
  exactly 2 new shop code-scope factory rows auto-registered at
  2026-12-23 01:56:23.901920+00:00 for the reviewed shop labels:
  `shop.task_plan` rev `rev:bfd440edf9f0` content_sha12 `52b2ce71af3d`
  factory `fac:f565dd13f407` activation `3009` applied; and
  `shop.moderation.intent` rev `rev:223677e3c639` content_sha12
  `6509c2130b5d` factory `fac:e1c61ad58156` activation `3008` applied.
  No owner prompt revisions/activations changed.

## Web shell / static contract

- Local and public `/web/` and `/web/shop`: HTTP 200,
  `Cache-Control: no-cache, no-store, must-revalidate`, CSP unchanged
  (`default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self'
  'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src
  'self'; frame-ancestors https://web.telegram.org
  https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action
  'self'`), `<meta name="app-version" content="2.58.379">`, no
  `__APP_VERSION__` placeholder.
- Shell hashes local==public:
  `/web/` bytes=1,894,182 sha256
  `f0c40b115fb5f429f9caac739bad8c4009466115e1305bf2cfab3f69a6984192`;
  `/web/shop` bytes=39,496 sha256
  `3472cfb7c46fd06e31157aa56aa59bca909af632282bc599008f51b2f6d81fe9`.
- Versioned assets local==public HTTP 200
  `public, max-age=31536000, immutable`:
  `/web/app.js?v=2.58.379&h=4751d35b6ca5` sha256
  `4751d35b6ca5df8837d1410d32fb77261e94dd72bd860834d154ff27a24fb925`
  matches disk; `/static/app.css?v=2.58.379&h=be037dc15652` sha256
  `be037dc15652fd292f1b495691582eea3e0156667366989c5caebf0c7b956387`
  matches URL fingerprint (existing CSS serving transform; source disk
  `8d7f8343...` unchanged); neural-scene/console/vendor/css served immutable
  and match disk (`893fa4922e65...`, `ca15439cc48c...`, `09abb59dba67...`,
  `3041213770b6...`). `canvas-ui.js` plain and `?v=2.58.379` HTTP 200
  `no-cache, no-store, must-revalidate` sha256
  `0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545`
  matches disk (reviewed provenance).
- Unauthenticated `/api/status`, `/api/status/summary`,
  `/api/shop/catalog`: HTTP 401, `Cache-Control: no-store`, local and public.

## Disk / backup cleanup

- `python manage.py disk audit` post: `db_backup` count=1 2,728,557,810 B;
  `facts_export` count=1 13,773,402 B; `jsonl_retention` count=5 32,570 B;
  `other` count=22 269,318 B; total 2,742,633,100 B (~2.6 GiB).
- `python manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0
  skipped=0 errors=0` (no-op).
- `backup status --verify` post: `verified=true`, format sqlite-zstd, size
  2,728,557,810 B, uncompressed 15,472,488,448 B, `user_version=65`,
  purposes `deploy,pre_migration`, sha256
  `88a60dc337130eae9827c062f8d8db4ec61458a56201968376636c8f92e7f7ce`;
  free_bytes 60,489,179,136 (~60.5 GB); `/dev/vda1` 99G, 37G used, 57G
  available (40%). No temporary snapshot artifacts left (a first backup
  attempt interrupted by local tool timeout was cleaned up by exact temp
  file names and replaced by the verified snapshot above).

## Rollback readiness

- Code-only rollback to production 2.58.378 R06 product
  `a793ed63f68785b340c278657f6b29dae2489d4b` / release ref
  `607474712601bcf9208727fae4e7fcc2077e234b` is available and safe:
  commits present in production git; additive v66 tables
  (`shop_panel_deliveries`, `shop_panel_links`) and nullable
  `shop_orders.invoice_link` column are ignored by old code; no DB
  downgrade/restore required; would require exact checkout + one controlled
  restart after quiesce. Not executed (deploy healthy).
- Earlier rollback 2.58.377
  `60589314862a6b55cf62f9d89d8f7e37e69168e0` remains present.
- Pre-migration verified snapshot (`user_version=65`) is retained in
  `backups/local_database_current.db.zst` if full restore were ever needed.
- No owner settings/personality/prompt revisions/activations were manually
  edited; only reviewed shop factory rows were auto-registered on startup.

## Pending / deviations / gaps

- **Live Telegram with three real accounts A/B/V, official client ephemeral
  delivery/disappearance observations, real Stars payments/refunds, and real
  LLM semantic previews remain NOT_VERIFIED / external live-gap.** No real
  Telegram test messages or Stars were sent.
- **R06 real product-LLM behavioral 72 samples remain honest
  `blocked_no_product_llm`** (no configured product LLM/judge); no PASS
  claimed.
- Known historical failures preserved honestly: full shop suite 2437 passed
  / 2 documented historical failures
  (`test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`,
  `test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout`);
  release tools 76 passed / 1 known pre-existing timing flake
  (`test_moved_checkout_after_manifest_is_mismatch_with_both_shas`);
  unrelated historical baseline failures remain documented in project
  evidence.
- Operational notes: temporary backup tool timeout/cleanup and legacy
  root-owned checkout/remote-ref permission issues were handled without
  data loss or product edits; final working tree is exact committed SHA with
  tracked dirty 0 and unchanged untracked list.

## Raw artifacts in `checks/`

`deploy_pre_summary.json`, `deploy_post_summary.json`,
`deploy_state_diff.txt`, `deploy_recon.txt`, `deploy_preflight_fetch.txt`,
`deploy_backup_ensure.json`, `deploy_checkout_manifest.txt`,
`deploy_restart.txt`, `deploy_post_web_checks_local.txt`,
`deploy_post_web_checks_public.txt`, `deploy_pg_disk.txt`,
`deploy_pg_shop_prompt_rows.txt`, `deploy_log_summary.txt`,
`final_checks.txt`.
