# Release 2.58.377 — R05B: production deployment and verification

Task: `R05B-RELEASE-2.58.377` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release candidate HEAD: `60589314862a6b55cf62f9d89d8f7e37e69168e0`
(tree `3cda1c6f621a486d214fa2e26b2648ec1e3d3404`).
Branch refs pushed at exact deployed SHA: `release/2.58.377-r05b` and
`release/2.58.377-final` (both `605893148`; fast-forward from reviewed
`5d930041f`, no force push). Production checked out local branch
`release/2.58.377-r05b`.
Release metadata commit: `96b65a858a8287ff8ce02aff273db59c315de74c` (version
`2.58.377`; metadata/docs/version fixtures only; product runtime identical).
Reviewed candidate HEAD: `5d930041f8291a5667175e1d68a3e0ebc2c5d3e3`; reviewed
product code `0af9d362aea538960afd56ced421c3f9808eca16`; independent PASS:
`/workspace/adminbot/evidence/review-source-inputs-r05b/motion-recheck/validation.md`
and `qrng-recheck/validation.md`.
Previous production / rollback target: 2.58.376 product
`c9d4e8de6870d04990ebcfa8bb2dfa395e22947e` (tree
`ad5e9662c21ada775e65a3fcc6d2eff432574e0f`), release ref
`e0fbb84d57e9724f4c50f54284c9ee0f66b19fad`; earlier rollback 2.58.375
`4e6dc4b044b57688e4c73b7897501679a401f419`.
Ancestry verified before checkout: `git merge-base --is-ancestor
c9d4e8de6870d04990ebcfa8bb2dfa395e22947e 605893148` -> OK; reviewed candidate
`5d930041f` ancestor -> OK.
Restart window: 2026-12-22 10:24:24–10:25:04 UTC, one controlled
`systemctl restart admin_bot`.
Manifest `deployed_at`: `2026-12-22T10:24:17.916635Z`.
No DB migrations/DDL, no schema/data migration, no new secrets/dependencies,
no product edits beyond checkout/restart, no Telegram/production chat messages
or owner prompt/personality/settings changes.

## Pre-deploy state (2026-12-22 10:23 UTC)

- Git: HEAD `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`, tree
  `ad5e9662c21ada775e65a3fcc6d2eff432574e0f`, branch
  `release/2.58.376-p0`; tracked dirty 0; untracked 606 entries, sorted list
  SHA-256 `087853466961366d59c87cafbfa9af8b304dca78a1413cba0a2083aeaf45dbde`.
- Unit `admin_bot`: active/running, MainPID `3239326`, NRestarts=0,
  ExecMainStatus=0, user `adminbot`, WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.376"}`.
- Schema: SQLite `user_version=65`, `schema_migrations=54`, tables=170;
  constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`. SQLite
  key counts: `action_directives=67`, `obligation_effects=32`,
  `shop_orders=88`, `shop_vote_ballots=98`, `shop_vote_events=303`,
  `shop_votes=47`, `tg_chat_membership=90`.
- Prompt pins: `FACTORY_SET_SHA256_12 f2fcbcef6056`,
  `factory_set_fingerprint f2fcbcef6056`, `seal_integrity {}`; labels/seals
  `factcheck.subject=factcheck-subject-s13-p0-live-fix`/`ba33debd4c1e`,
  `temporal.analyst=temporal-analyst-fct113-192-u1-p0-live-fix3`/`46dabfbfaa50`,
  `temporal.validator=temporal-validator-fc04-corrective-p0-live-fix3`/`518956ab14f7`.
- PostgreSQL 9-table counts and canonical-row hashes in
  `checks/deploy_pre_summary.json`: `bot_settings` 589, `bot_roles` 4,
  `bot_admins` 4, `chat_admins` 1, `chat_links` 1, `personas` 2,
  `prompt_revisions` 249, `prompt_activations` 251, `chat_profiles` 4.
- Disk: `/dev/vda1` 99G size, 37G used, 57G available (40%); free_bytes
  60,919,390,208. Backup `backups/local_database_current.db.zst` verified=True,
  sqlite-zstd, size 2,674,920,061 B, uncompressed 15,088,254,976 B,
  user_version 65, purposes `daily,deploy`.
  `backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes` -> `created=False reused=True
  adopted=False reason=code_only_release_reused_verified_snapshot`.

## Deploy actions

1. Remote `git fetch --prune origin`; `origin/release/2.58.377-r05b` and
   `origin/release/2.58.377-final` fetched at
   `60589314862a6b55cf62f9d89d8f7e37e69168e0`; ancestry from `c9d4e8de6` and
   reviewed `5d930041f` verified; rollback refs `c9d4e8de6`, `4e6dc4b04`,
   `5d97fe208`, `96797a6dc` present.
2. Checkout local branch `release/2.58.377-r05b` at exact
   `60589314862a6b55cf62f9d89d8f7e37e69168e0` (`--no-track`);
   HEAD/tree exact; tracked dirty 0; untracked count unchanged 606 / list SHA
   unchanged `087853466961366d59c87cafbfa9af8b304dca78a1413cba0a2083aeaf45dbde`.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`:
   `deployed_sha=60589314862a6b55cf62f9d89d8f7e37e69168e0`,
   `version=2.58.377`, `previous_sha=c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`,
   `previous_version=2.58.376`, `effect=deploy`,
   `release_branch=release/2.58.377-r05b`,
   `deployed_at=2026-12-22T10:24:17.916635Z`, `schema=1`,
   `dirty_tracked=false`.
4. One `systemctl restart admin_bot` at 2026-12-22 10:24:24–10:25:04 UTC;
   new unit start 10:25:04 UTC.

## Health / unit / logs

- Unit after restart (final check 10:26:20 UTC): active/running, MainPID
  `3327579`, NRestarts=0, ExecMainStatus=0, ExecMainStartTimestamp Tue
  2026-12-22 10:25:04 UTC, user `adminbot`, WorkingDirectory
  `/var/www/admin_bot`; old PID `3239326` gone.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`,
  body `{"status":"ok","version":"2.58.377"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200,
  `Cache-Control: no-store`, same body.
- Deployed git: HEAD `60589314862a6b55cf62f9d89d8f7e37e69168e0`, tree
  `3cda1c6f621a486d214fa2e26b2648ec1e3d3404`, branch
  `release/2.58.377-r05b`, tracked dirty 0; untracked unchanged 606 / list SHA
  `0878534669…`.
- New PID journal since start (300 lines at 10:26:20 UTC): 3 error/traceback
  lines are the known pre-existing IBM QRNG `permission_denied` task at
  10:25:13 (2 Traceback headers + `TASK_FAILED ... IbmError` /
  `random_batch`; config_fp `5b02ebba1882`), plus known pre-existing vision
  provider `http_503` warning at 10:25:15. No new path errors. No factcheck or
  Telegram message path exercised (no production chat messages sent).

## Preserved state / schema / prompts

- Post state (`checks/deploy_post_summary.json`, `checks/deploy_state_diff.txt`,
  full keyed snapshots compared pre/post) is identical to pre:
  SQLite `user_version=65`, tables=170, `schema_migrations=54`, all tracked
  table counts unchanged; `SHOP_SCHEMA_VERSION=56`,
  `SHOP_VOTES_SCHEMA_VERSION=55` unchanged.
- Prompt pins unchanged: `FACTORY_SET_SHA256_12=f2fcbcef6056`,
  `factory_set_fingerprint=f2fcbcef6056`, `seal_integrity={}`; all
  labels/seals unchanged.
- PostgreSQL: all 9 table counts/hashes identical pre->post
  (`bot_settings` 589, `bot_roles` 4, `bot_admins` 4, `chat_admins` 1,
  `chat_links` 1, `personas` 2, `prompt_revisions` 249,
  `prompt_activations` 251, `chat_profiles` 4).
- Keyed detail diff: `bot_settings`, `personas`, `prompt_revisions`,
  `prompt_activations` added=0 removed=0 changed=0. No owner-authored
  prompts/personality/Style/Law14/settings edits by deployment; no DB
  restore/migration.

## Web shell / static contract

- Local and public `/web/`: HTTP 200, `Cache-Control: no-cache, no-store,
  must-revalidate`, CSP unchanged (`default-src 'self'; script-src 'self'
  'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:;
  font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org
  https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action
  'self'`), `<meta name="app-version" content="2.58.377">`, no
  `__APP_VERSION__` placeholder.
- Shell body SHA-256
  `f50c501767591f57d0fb97076a676134529dc3e0f2890ee1ff83678782663a5b`
  (1,892,376 B) equals local and public; `/web/app.js?v=2.58.377&h=a43085d6ed9e`
  HTTP 200 `public, max-age=31536000, immutable` SHA-256
  `a43085d6ed9e9018eae3d8eaadd6b4a95b8a16dee28701313c415fe6a7fa8a31`;
  `/static/neural/neural-scene.js?v=2.58.377&h=893fa4922e65` HTTP 200 immutable
  SHA-256 `893fa4922e6503d8ad9290ef4b022ef866351b92142f72efbbe593067fa9e50e`.
- Deployed `web/static/neural/vendor/canvas-ui.js` disk and served (plain and
  `?v=2.58.377`, local and public) SHA-256
  `0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545`, matching
  reviewed provenance; sources `5d0fcf10…` / `fff2da7d…` and
  `PROVENANCE.md` `cf9899ca…` unchanged. Dynamic module response uses existing
  `no-cache, no-store, must-revalidate` (fresh versioned fetch).
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`:
  HTTP 401, `Cache-Control: no-store`.

## Disk / backup cleanup

- `python manage.py disk audit` post: db_backup count=1 2,674,920,061 B;
  facts_export count=1 13,622,747 B; jsonl_retention count=5 32,570 B;
  other count=22 269,311 B; total 2,688,844,689 B.
- `python manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0
  errors=0` (no-op).
- `backup status --verify` post: verified=True, format sqlite-zstd, size
  2,674,920,061 B, uncompressed 15,088,254,976 B, user_version 65, purposes
  `daily,deploy`; free_bytes 60,886,425,600 (~60.9 GB). `/dev/vda1` 99G, 37G
  used, 57G available (40%). No temporary deploy artifacts or backup copies
  left; `.deploy/release.json` is the standard manifest.

## Rollback readiness

- Code-only rollback to deployed 2.58.376 product
  `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e` / release ref
  `e0fbb84d57e9724f4c50f54284c9ee0f66b19fad` is safe and ready: commit
  present, schema unchanged 65/56/55, no DB restore/migration needed; would
  require checkout + one controlled restart after quiesce. Not executed
  (deploy healthy).
- Earlier rollback 2.58.375 `4e6dc4b044b57688e4c73b7897501679a401f419` /
  `5d97fe2082bb327985b518dfdc71a491b6fec9f8` and 2.58.374 `96797a6dc` remain
  present.
- No prompt/settings journal/revision changes were written by this deployment
  (unlike 2.58.376 technical factcheck factory activation); rollback needs no
  prompt state restoration.

## Pending / deviations / gaps

- **External IBM/QPU remains unverified:** production startup journal shows
  known pre-existing IBM QRNG `permission_denied` (token/account not authorized
  for configured instance CRN); no live IBM access/refill/QPU job was run.
  R05B QRNG fallback/chain/status/UI is verified by independent/local tests and
  controlled adapters, not an external IBM account.
- **Not verified in this delivery:** real Android Telegram WebView/device,
  real Telegram client/owner GPU, full U03 20-minute/10× campaign, WebGL
  context restore under SwiftShader; candidate browser test S4 has documented
  cold-SwiftShader timing flake (independent acceptance PASS, virtual-clock S4
  pass). No production chat messages or live UI click-through were performed;
  verification is read-only health/web/static/state/logs.
- No deviations in deploy mechanics: old PID replaced by new PID, one restart,
  no product edits, no force push, no DB restore, no untracked cleanup, no new
  secrets/dependencies/schema changes, no R06.
- Raw artifacts in `evidence/release-2.58.377-r05b/checks/`:
  `release_checks.txt`, `js_contracts.txt`, `pytest_r05b_qrng.txt`,
  `pytest_p0_factcheck.txt`, `pytest_release_tools.txt`,
  `browser_contracts.txt`, `provenance_checks.txt`,
  `deploy_pre_summary.json`, `deploy_post_summary.json`,
  `deploy_state_diff.txt`, `deploy_checkout_manifest.txt`,
  `deploy_restart.txt`, `deploy_post_web_checks.txt`,
  `deploy_disk_backup.txt`, `deploy_log_summary.txt`, `final_checks.txt`.
