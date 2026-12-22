# Release 2.58.378 — R06: production deployment and verification

Task: `R06-RELEASE-2.58.378` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release commit HEAD:
`a793ed63f68785b340c278657f6b29dae2489d4b`
(tree `efd402e9066aebd9b68f79d1f96944f412ef33ff`).
Branch `release/2.58.378-r06` was pushed at this exact deployed SHA before
deploy; the post-deploy `DEPLOY_FINAL.md` + deploy-check evidence commit is an
evidence-only child of `a793ed63f` on the same branch (product runtime
identical, no product edits). Production checked out local branch
`release/2.58.378-r06`.
Release metadata commit:
`8c5356223a5235b8db193ba0aea85105dcbe0f74` (tree
`117aeb2049d896de3174a333cd6580cd46951566`; metadata/docs/version + owner
audit + independent review evidence only; product runtime identical to
reviewed candidate).
Reviewed candidate HEAD: `566b41423ed027fc07d9b4f9f3617045c308d815`
(tree `085ab859f03178c74af42c9053748d422200bd27`); reviewed product code
`8bd5c8da73d7a66bf1eb27870f9cc730c577e080`; independent PASS:
`evidence/release-2.58.378-r06/independent-review/round4-recheck5/REVIEW.md`
(original `/workspace/adminbot/evidence/review-source-inputs-r06/round4-recheck5/REVIEW.md`).
Previous production / rollback target: 2.58.377 product
`60589314862a6b55cf62f9d89d8f7e37e69168e0` (tree
`3cda1c6f621a486d214fa2e26b2648ec1e3d3404`), release ref
`08a7af46d6b45f15c4cd11cda49784a2917b62df` (evidence-only child of product);
earlier rollback 2.58.376 `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`.
Ancestry verified before checkout: `git merge-base --is-ancestor
60589314862a6b55cf62f9d89d8f7e37e69168e0 a793ed63f` -> OK; `08a7af46d` ->
OK; reviewed candidate `566b41423` -> OK.
Restart window: 2026-12-22 16:14:13–16:14:21 UTC, one controlled
`systemctl restart admin_bot`.
Manifest `deployed_at`: `2026-12-22T16:13:53.822933Z`.
No DB migrations/DDL, no schema/data migration, no new secrets/dependencies,
no product edits beyond checkout/restart, no Telegram/production chat
messages, no owner prompt/personality/settings changes.

## Pre-deploy state (2026-12-22 16:13 UTC)

- Git: HEAD `60589314862a6b55cf62f9d89d8f7e37e69168e0`, tree
  `3cda1c6f621a486d214fa2e26b2648ec1e3d3404`, branch
  `release/2.58.377-r05b`; tracked dirty 0; untracked 606 entries, sorted
  list SHA-256 `29de65df82ae64a02620f0965807103d26e320bdd6abca1f1ab18cb9f999c4c0`.
- Unit `admin_bot`: active/running, MainPID `3327579`, NRestarts=0,
  ExecMainStatus=0, start `Tue 2026-12-22 10:25:04 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body
  `{"status":"ok","version":"2.58.377"}`.
- Schema: SQLite `user_version=65`, `schema_migrations=54`, tables=171;
  constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`. SQLite
  key counts: `action_directives=69`, `obligation_effects=32`,
  `shop_orders=92`, `shop_vote_ballots=117`, `shop_vote_events=309`,
  `shop_votes=49`, `tg_chat_membership=90`.
- Prompt pins: `FACTORY_SET_SHA256_12 f2fcbcef6056`,
  `factory_set_fingerprint f2fcbcef6056`, `seal_integrity {}`;
  labels/seals `factcheck.subject=factcheck-subject-s13-p0-live-fix`/
  `ba33debd4c1e`, `temporal.analyst=temporal-analyst-fct113-192-u1-p0-live-fix3`/
  `46dabfbfaa50`, `temporal.validator=temporal-validator-fc04-corrective-p0-live-fix3`/
  `518956ab14f7`.
- PostgreSQL 9-table counts and canonical-row hashes in
  `checks/deploy_pre_summary.json`: `bot_settings` 589, `bot_roles` 4,
  `bot_admins` 4, `chat_admins` 1, `chat_links` 1, `personas` 2,
  `prompt_revisions` 249, `prompt_activations` 251, `chat_profiles` 4.
- Disk: `/dev/vda1` 99G size, 37G used, 57G available (40%); free_bytes
  60,740,308,992. Backup `backups/local_database_current.db.zst` verified=True,
  sqlite-zstd, size 2,674,920,061 B, uncompressed 15,088,254,976 B,
  user_version 65, purposes `daily,deploy`.
  `backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes` -> `created=False reused=True
  adopted=False reason=code_only_release_reused_verified_snapshot`.

## Deploy actions

1. Remote `git fetch --prune origin`; `origin/release/2.58.378-r06` fetched at
   `a793ed63f68785b340c278657f6b29dae2489d4b`;
   `origin/feature/r06-personality-all-replies` at `566b41423`;
   `origin/release/2.58.377-r05b` at `08a7af46d`. Ancestry from production
   product `605893148`, release ref `08a7af46d` and reviewed candidate
   `566b41423` to `a793ed63f` verified; all rollback refs present
   (`605893148`, `08a7af46d`, `c9d4e8de6`, `e0fbb84d5`, `4e6dc4b04`).
2. Checkout local branch `release/2.58.378-r06` at exact
   `a793ed63f68785b340c278657f6b29dae2489d4b`
   (`git checkout --no-track -b release/2.58.378-r06 <sha>`);
   HEAD/tree exact; tracked dirty 0; untracked count unchanged 606 / list SHA
   unchanged `29de65df82ae64a02620f0965807103d26e320bdd6abca1f1ab18cb9f999c4c0`.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`:
   `deployed_sha=a793ed63f68785b340c278657f6b29dae2489d4b`,
   `version=2.58.378`, `previous_sha=60589314862a6b55cf62f9d89d8f7e37e69168e0`,
   `previous_version=2.58.377`, `effect=deploy`,
   `release_branch=release/2.58.378-r06`,
   `deployed_at=2026-12-22T16:13:53.822933Z`, `schema=1`,
   `dirty_tracked=false`; checkout `APP_VERSION=2.58.378`.
4. One `systemctl restart admin_bot` at 2026-12-22 16:14:13–16:14:21 UTC;
   new unit start 16:14:21 UTC, rc=0.

## Health / unit / logs

- Unit after restart (final check 16:16:52 UTC): active/running, MainPID
  `3436957`, NRestarts=0, ExecMainStatus=0, ExecMainStartTimestamp Tue
  2026-12-22 16:14:21 UTC, user `adminbot`, WorkingDirectory
  `/var/www/admin_bot`; old PID `3327579` replaced.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`,
  body `{"status":"ok","version":"2.58.378"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200,
  `Cache-Control: no-store`, same body.
- Deployed git: HEAD `a793ed63f68785b340c278657f6b29dae2489d4b`, tree
  `efd402e9066aebd9b68f79d1f96944f412ef33ff`, branch
  `release/2.58.378-r06`, tracked dirty 0; untracked unchanged 606 / list SHA
  `29de65df82ae64a02620f0965807103d26e320bdd6abca1f1ab18cb9f999c4c0`.
- New PID journal since 16:14:20 UTC (381 lines at 16:16:52 UTC): 3
  traceback headers + 1 TASK_FAILED line are the known pre-existing IBM QRNG
  `permission_denied` task (`random.source` / `random.ibm_job` / `IbmError`;
  provider `ibm_quantum`), plus known pre-existing
  `services.summary_memory` embedding/FTS-only warning and existing
  `shop_vote_lifecycle` slow-tick warning. **New-path errors: 0** across
  changed R06 / `telegram_send` / factcheck / checkup / summary / nostalgia /
  voice / video / youtube / free_tasks / managed_directives / tool_loop /
  authorial / shop cancel paths. No production chat messages or factcheck
  path exercised.

## Preserved state / schema / prompts

- Post state (`checks/deploy_post_summary.json`, `checks/deploy_state_diff.txt`,
  full keyed snapshots compared pre/post) is identical to pre except
  `app_version` 2.58.377 → 2.58.378: SQLite `user_version=65`, tables=171,
  `schema_migrations=54`, all tracked table counts unchanged;
  `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55` unchanged.
- Prompt pins unchanged: `FACTORY_SET_SHA256_12=f2fcbcef6056`,
  `factory_set_fingerprint=f2fcbcef6056`, `seal_integrity={}`; all
  labels/seals unchanged.
- PostgreSQL: all 9 table counts/hashes identical pre→post
  (`bot_settings` 589, `bot_roles` 4, `bot_admins` 4, `chat_admins` 1,
  `chat_links` 1, `personas` 2, `prompt_revisions` 249,
  `prompt_activations` 251, `chat_profiles` 4).
- Keyed detail diff: all 9 tables added=0 removed=0 changed=0. No
  owner-authored prompts/personality/Style/Law14/settings edits by
  deployment; no DB restore/migration.

## Web shell / static contract

- Local and public `/web/`: HTTP 200, `Cache-Control: no-cache, no-store,
  must-revalidate`, CSP unchanged (`default-src 'self'; script-src 'self'
  'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:;
  font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org
  https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action
  'self'`), `<meta name="app-version" content="2.58.378">`, no
  `__APP_VERSION__` placeholder.
- Shell body 1,892,376 B SHA-256
  `7e4512167923fa6dea5c20fdede242da3d995af173437c51005249518d772f52`
  equals local and public (updated from 2.58.377 only by versioned asset URLs
  from the version bump; R06 changes no web assets).
- `/web/app.js?v=2.58.378&h=a43085d6ed9e` local/public HTTP 200
  `public, max-age=31536000, immutable` SHA-256
  `a43085d6ed9e9018eae3d8eaadd6b4a95b8a16dee28701313c415fe6a7fa8a31`
  matches disk. `/static/neural/neural-scene.js?v=2.58.378&h=893fa4922e65`
  local/public HTTP 200 immutable SHA-256
  `893fa4922e6503d8ad9290ef4b022ef866351b92142f72efbbe593067fa9e50e`
  matches disk; `neural-console.js`, `neural-vendor.js`, `neural.css` served
  immutable and match disk. `web/static/app.css` served hash
  `298d4ecc1d5c...` matches its URL fingerprint and is equal local/public
  (existing CSS serving transform; source asset unchanged from base and R06
  touches no web asset).
- Deployed `web/static/neural/vendor/canvas-ui.js` disk and served (plain and
  `?v=2.58.378`, local and public) SHA-256
  `0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545`, matching
  reviewed provenance. Dynamic module response uses existing
  `no-cache, no-store, must-revalidate`.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`:
  HTTP 401, `Cache-Control: no-store`, local and public.

## Disk / backup cleanup

- `python manage.py disk audit` post: db_backup count=1 2,674,920,061 B;
  facts_export count=1 13,622,747 B; jsonl_retention count=5 32,570 B;
  other count=22 269,311 B; total 2,688,844,689 B.
- `python manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0
  errors=0` (no-op).
- `backup status --verify` post: verified=True, format sqlite-zstd, size
  2,674,920,061 B, uncompressed 15,088,254,976 B, user_version 65, purposes
  `daily,deploy`; free_bytes 60,729,802,752 (~60.7 GB). `/dev/vda1` 99G, 37G
  used, 57G available (40%). No temporary deploy artifacts or backup copies
  left; `.deploy/release.json` is the standard manifest.

## Rollback readiness

- Code-only rollback to deployed 2.58.377 product
  `60589314862a6b55cf62f9d89d8f7e37e69168e0` / release ref
  `08a7af46d6b45f15c4cd11cda49784a2917b62df` is safe and ready: commits
  present in production git (verified within deploy checkout), schema unchanged
  65/56/55, no DB restore/migration needed; would require checkout + one
  controlled restart after quiesce. Not executed (deploy healthy).
- Earlier rollback 2.58.376
  `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e` /
  `e0fbb84d57e9724f4c50f54284c9ee0f66b19fad` and 2.58.375
  `4e6dc4b044b57688e4c73b7897501679a401f419` remain present.
- No prompt/settings/personality/DB revision changes were written by this
  deployment; rollback needs no prompt state restoration.

## Pending / deviations / gaps

- **Live real product-LLM semantic behavioral acceptance remains
  NOT_VERIFIED / `blocked_no_product_llm`:** 72 samples (12 IDs × 3 × A/B)
  require a configured product LLM and independent judge; none is configured
  in this container. No behavior PASS is claimed. Resumption: configure the
  product model/judge and run `behavioral_eval.py --out-dir
  <outside-candidate-dir>` on the exact deployed candidate.
- **Real Telegram client observations and shop private-window/addressee
  audit are not part of this release**; the shop P0 branch continues
  separately (0 shop private-window/addressee files changed vs 2.58.377).
- Known unrelated baseline failures preserved honestly, not waived:
  targeted affected suites 855 passed / 3 failed (`test_summary_generator`
  two `TestEpic60RunningSummary` failures in unchanged scheduling/timing
  logic; `test_summary_l2_writer::test_catalog_delta_sanctioned` settings
  field 479 vs 478); release tools 232 passed / 1 failed
  (`test_deploy_identity_d4b::test_missing_root_or_commit_is_honest`);
  R05B browser addendum 7 setup errors because this environment has
  Playwright chromium 1248/1259 but expects build 1260 (not claimed PASS;
  R06 changes no web asset and R05B browser acceptance belongs to 2.58.377).
- First R06 focused pytest attempt hit the repo's 60 s per-test timeout during
  concurrent unrelated shop-branch pytest load; rerun with engineering
  timeout 300 s completed 26 passed in 64.01 s (independent review
  `raw_pytest_r06.txt` also recorded 26 passed).
- No deviations in deploy mechanics: old PID replaced by new PID, one restart,
  no product edits, no force push, no DB restore, no untracked cleanup, no new
  secrets/dependencies/schema changes, no production chat messages.
- Raw artifacts in `evidence/release-2.58.378-r06/checks/`:
  `release_checks.txt`, `pytest_r06.txt`, `sim_check/`, `behavioral_check/`,
  `owner-audit-probe.json`, `invariance_run/`, `baseline_run/`,
  `pytest_targeted.txt`, `pytest_p0_r05b.txt`,
  `pytest_r05b_browser_addendum_unavailable.txt`,
  `pytest_release_tools.txt`, `js_contracts.txt`, `deploy_pre_summary.json`,
  `deploy_post_summary.json`, `deploy_state_diff.txt`,
  `deploy_checkout_manifest.txt`, `deploy_restart.txt`,
  `deploy_post_web_checks.txt`, `deploy_disk_backup.txt`,
  `deploy_log_summary.txt`, `final_checks.txt`.
