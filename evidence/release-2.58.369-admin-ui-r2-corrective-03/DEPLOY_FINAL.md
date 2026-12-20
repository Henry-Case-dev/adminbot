# Release 2.58.369 — Admin UI R2 corrective-03: production deployment and verification

Task: `ADMIN-UI-R2-CORRECTIVE-03-RELEASE-01` (workflow rev 8, READY_TO_SHIP; token not repeated here).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed candidate HEAD: `b47fe8682790d2224d04da2c8050e35205934cde`
(tree `d652da7fdf5e2075ac68d3e87fcb6b9b91ee608a`).
Release metadata / product commit: `285e9d136da1f7310cb1d8e52ff0fc9b082350cd`
(tree `344256635fcc7e3309461cde3907792e415c3576`), version `2.58.369`.
Branch: `release/2.58.369-admin-ui-r2-corrective-03`.
Reviewed candidate/product: `56c5e99d7cdefac9d2fcafde73224e026f40b2a4` / `79ba04253d7319d88764e32c6b67cfaa89349b9c`;
`git diff 56c5e99d7..b47fe8682 -- web` = 0 files, `git diff 79ba04253..b47fe8682 -- web` = 0 files.
Previous production / rollback target: `c908592066de96800288947552d0ad5fdc09914e`
(2.58.368; tree `2fd591348f95bbe4def80d695b17fb070f992285`), branch `feature/admin-ui-r2-corrective-02`.
Restart window: 2026-12-20 01:38:15–17 UTC, one controlled `systemctl restart admin_bot`.
Manifest `deployed_at`: `2026-12-20T01:38:10.269363Z`.
Ancestry verified before checkout: `git merge-base --is-ancestor c90859206 b47fe8682` → OK.
No DB migrations/DDL, no schema/data changes, no new secrets/dependencies.

## Pre-deploy state (2026-12-20 01:37 UTC)

- Git: HEAD `c908592066de96800288947552d0ad5fdc09914e`, tree `2fd591348f95bbe4def80d695b17fb070f992285`, branch `feature/admin-ui-r2-corrective-02`; tracked `git status --porcelain --untracked-files=no` empty (0 lines).
- Untracked pre-existing set: top-level `?? .cache/`, `?? Advanced`, `?? App`, `?? Apps`; recursive `git status --porcelain --untracked-files=all`: 606 entries, sorted SHA-256 `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; filesystem metadata fingerprint `707cde983ea20b776341304aaca3bc908315784e735488d30d6e7367f2b9e837` (628 entries; `.cache` 685,445,545 bytes; Advanced/App/Apps empty).
- Release manifest before deploy: deployed_sha `c90859206…`, version `2.58.368`, previous_sha `aa7d4382b…`, previous_version `2.58.367`, release_branch `feature/admin-ui-r2-corrective-02`.
- Unit `admin_bot`: active/running, MainPID 2114890, NRestarts=0, ExecMainStatus=0, user adminbot, WorkingDirectory `/var/www/admin_bot`.
- Schema: SQLite `user_version=65`, `schema_migrations=54`, tables=171; constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`.
- Prompt: `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity={}`.
- SQLite key counts: `shop_orders=88`, `shop_votes=47`, `shop_vote_ballots=98`, `shop_vote_events=303`, `action_directives=67`, `obligation_effects=32`, `tg_chat_membership=88`.
- PostgreSQL 9-table counts and canonical-row SHA-256 (all 9 identical pre→post):
  `bot_settings` 589 (`966fac57…`), `bot_roles` 4 (`7eb78b69…`), `bot_admins` 4 (`50e8a257…`),
  `chat_admins` 1 (`280ee070…`), `chat_links` 1 (`c6edb997…`), `personas` 2 (`755271db…`),
  `prompt_revisions` 246 (`d996e452…`), `prompt_activations` 248 (`684ba991…`), `chat_profiles` 4 (`0419c1b7…`).
  Full hashes in `pre_state.json` / `post_state.json`; `diff -u` → `STATE_IDENTICAL`.
- Disk: `/dev/vda1` 99G size, 36G used, 59G available (38%); free_bytes 62,347,087,872.
- Existing backup: `backups/local_database_current.db.zst`, verified=True, legacy_full_copies=0, format sqlite-zstd, size 2,586,167,460 B, uncompressed 14,374,391,808 B, user_version 65, sha256 `8bbce0a86a17f39f1edac1745edfaadd933352503b327ff6a7472f703a00fd58`, integrity_check ok, purposes `daily`. `backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes` → `created=False reused=True adopted=False reason=code_only_release_reused_verified_snapshot`; manifest now purposes `daily,deploy`.

## Deploy actions

1. Remote `git fetch --prune origin`; `origin/release/2.58.369-admin-ui-r2-corrective-03` = `b47fe8682790d2224d04da2c8050e35205934cde`; commit present; ancestry to `c90859206` verified.
2. Checkout new tracking branch `release/2.58.369-admin-ui-r2-corrective-03` at exact `b47fe8682`; HEAD/tree exact; tracked dirty=0; untracked top unchanged.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`:
   `deployed_sha=b47fe8682790d2224d04da2c8050e35205934cde`,
   `version=2.58.369`, `previous_sha=c908592066de96800288947552d0ad5fdc09914e`,
   `previous_version=2.58.368`, `effect=deploy`,
   `release_branch=release/2.58.369-admin-ui-r2-corrective-03`,
   `deployed_at=2026-12-20T01:38:10.269363Z`, `schema=1`, `dirty_tracked=false`.
4. One `systemctl restart admin_bot` at 2026-12-20 01:38:15 UTC; new unit start 01:38:17 UTC.

## Health / unit / logs

- Unit after restart (final check 01:40:28 UTC): active/running, MainPID 2203612, NRestarts=0, ExecMainStatus=0, ExecMainStartTimestamp Sun 2026-12-20 01:38:17 UTC, user adminbot, WorkingDirectory `/var/www/admin_bot`; old PID 2114890 gone.
- Old PID shutdown in 01:38:15–17 UTC logs was graceful (`polling stop graceful=True`, summary drain, workers stopped, sqlite/pg closed, `bye`, systemd stopped); no new shutdown errors.
- New PID logs 01:38:17–01:40:28 UTC: 360 lines; only error/traceback lines are the known pre-existing IBM QRNG `IbmError`/`IBMInputValueError` stack at 01:38:27 (one TASK_FAILED event, 3 lines consisting of 2 traceback lines + IbmError log). No new non-IBM errors.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`, body `{"status":"ok","version":"2.58.369"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`, same body (SHA-256 `cc6b93e4…`), Caddy/uvicorn.
- Deployed git: HEAD `b47fe8682790d2224d04da2c8050e35205934cde`, tree `d652da7fdf5e2075ac68d3e87fcb6b9b91ee608a`, branch `release/2.58.369-admin-ui-r2-corrective-03`, tracked dirty=0.
- Post hidden/preserved untracked: recursive 606 entries, hash `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; metadata hash `707cde98…`; top-level `.cache/ Advanced App Apps` unchanged.
- Post state (`post_state.json`) identical to pre: schema 65/56/55, `schema_migrations=54`, tables=171, prompt `1ade908a92cc`/seal `{}`, all SQLite key counts and all 9 PG table counts+SHA-256 unchanged.
- Rollback ref `c908592066de96800288947552d0ad5fdc09914e` present (`commit`), APP_VERSION there `2.58.368`.

## Public shell / static cache / assets / APIs

- Public `/web/`: HTTP 200, `Cache-Control: no-cache, no-store, must-revalidate`, CSP present (`default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action 'self'`), `data-neural-ui` present, `data-boot-ghost` present, version `2.58.369` present, no `__APP_VERSION__` placeholders. Public shell body SHA-256 `22aa2d7ffae25bb805533315fada706f20957ceca6a5e7ede174e1a3f9b680a7` equals local endpoint body; deployed `web/index.html` template SHA-256 `ddb20b89665eb5d669ddcafe39d113e585d9aae2d148c54aa013483cbee7e11e` (server-rendered with version/fingerprints). Public `/web/?h=…` also no-store.
- Versioned URLs `?v=2.58.369&h=<sha12>` present for all referenced assets; all 13 key assets fetched with exact `h` returned HTTP 200 `Cache-Control: public, max-age=31536000, immutable`; all served SHA-256 matched deployed local raw bytes (app.css matched rendered version-substituted bytes; h `ca09235e1ef4`, rendered SHA-256 `ca09235e1ef444ec44907b86517aaa6e76f78ab613161b350429fa70a9ca0681`). Key served SHA-256 values:
  - `/web/app.js` h `9c0b4fe29a2d` → `9c0b4fe29a2d9c72320d0b36f705af954d38a0a7e8c61cf2fc42b0531f80f19e` (3,355,323 B)
  - `/static/neural/neural.css` h `e325cf86ace3` → `e325cf86ace3ac214990200355a8f26ede7f19725682e01b56232729e33b55d8`
  - `/static/neural/neural-scene.js` h `c6610f4c31c7` → `c6610f4c31c75a2203d0b0b4419e104068a192219670366b297e1d72d1d86c59`
  - `/static/neural/neural-console.js` h `f247dd7cbae7` → `f247dd7cbae7ad6173880bc3be791a7476fed0cef42d67bd9cfd94c2103a0d6e`
  - `/static/neural/neural-vendor.js` h `086073b0134c` → `086073b0134caa213eda0baac8899b419c9066289f01ca8f3988a321d6c72e35`
  - `/static/neural/neural-ascii.js` h `e589089a3406` → `e589089a3406331984497ec4b58b60d76e3b9bfe59e6f0fe51f76686a95e4214`
  - `/static/neural/neural-frame.js` h `99fed383785e` → `99fed383785ef9c226824c0e824955336ce7d28d4a0f02cfd3eed64f26eada88`
  - `/static/neural/vendor/ascii-rest.js` h `099bb76d5bcb` → `099bb76d5bcb7ca8efa7c340663d49d9885a7de30ea031e9344bcb135180d442`
  - `/static/neural/vendor/canvas-ui.js` h `90908aeaacd4` → `90908aeaacd4c4f7c3e16d605bb75eaed05684a5b8a63fcf58c194a8fd8202d8`
  - `/static/neural/vendor/html2canvas.min.js` h `e87e55079432` → `e87e550794322e574a1fda0c1549a3c70dae5a93d9113417a429016838eab8cb`
  - `/static/boot-ghost.js` h `6548e4127cfd` → `6548e4127cfd3b3eef96c1ea460f4e59bc6d21f5e16125c9a854255139c69cd2`
  - `/static/boot-watchdog.js` h `99fa6274ef09` → `99fa6274ef096d20d317d8702a426caaf784ba36a46f6f48891a9f9379cc7b74`
  - `/static/app.css` h `ca09235e1ef4` → rendered `ca09235e1ef444ec44907b86517aaa6e76f78ab613161b350429fa70a9ca0681` (local template raw SHA `4a19318f…`; server substitutes `__APP_VERSION__`)
- Gzip negotiation active on all tested key assets: `Content-Encoding: gzip`, `Vary: Accept-Encoding`; decoded SHA-256 equals identity bytes in every case.
- Plain `?v=2.58.369` and wrong `h=deadbeef0000` for app.css/neural.css/web app.js/boot-ghost.js: HTTP 200 with `Cache-Control: no-cache, no-store, must-revalidate`.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`: HTTP 401, `Cache-Control: no-store`, JSON body 30 B sha `ec2aaba1…`.
- No-effect-selector scan across 36 served text pages/assets (including shell, /web/shop, neural/vendor JS/CSS): zero matches for `nc-top-quality`, `neuralQualityOptions`, `Эффекты:`.

## Browser Use / disk cleanup

- Browser Use as service user `adminbot` (HOME `/var/www/admin_bot`): `available=true`, `playwright_available=true`, capability `browser_use` declaration present, tool `browser` enabled, handler present; Chromium executable `/var/www/admin_bot/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome` present, 290,614,600 B. Capability/tool settings not changed by deploy.
- Post `python manage.py disk audit` and `disk cleanup --apply`: cleanup `deleted=0 bytes_freed=0 skipped=0 errors=0`; db_backup count=1 2,586,167,460 B; legacy_full_copies=0; `/dev/vda1` 36G/99G used, 59G free (38%). No destructive cleanup.

## Rollback readiness

- Code-only rollback to `c908592066de96800288947552d0ad5fdc09914e` (2.58.368) is safe and ready: commit object present on production, previous schema is unchanged (65/56/55), no DB restore/migration needed; would require checkout of `c90859206` + one controlled restart after quiesce. Not executed (deploy healthy).
- Existing verified current snapshot remains single backup (`purposes daily,deploy`); no DB restore performed.

## Pending / deviations / gaps

- **Live Telegram Mini App check: NOT performed / PENDING** — intentionally left to the separate independent executor using the restored gateway after deploy; no live authenticated Mini App PASS claimed here. No Telegram messages/actions performed by this deployment.
- No product edits, no workflow DB edits, no force-push, no DB restore, no untracked cleanup, no new secrets/dependencies/schema changes.
- Auxiliary note: an initial read-only SQLite `PRAGMA integrity_check` diagnostic connection (redundant with verified backup snapshot) was terminated and its two orphaned remote processes cleaned; no writes, no impact on tracked/untracked state or service.
- Raw artifacts in this directory: `pre_git.txt`, `pre_service_disk.txt`, `pre_state.json`, `pre_backup_status.txt`, `pre_backup_ensure.txt`, `backup_manifest.json`, `deploy_checkout.txt`, `deploy_manifest_write.txt`, `deploy_restart.txt`, `post_git.txt`, `post_logs.txt`, `post_state.json`, `post_backup_status.txt`, `final_service_check.txt`, `post_disk_cleanup.txt`, `post_web_verify.json`, `browser_use_check.json`, `public_healthz_headers.txt`/`body.txt`, `web_shell_headers.txt`, `web_shell.html`, `local_asset_hashes.txt`, `web_files_listing.txt`.
