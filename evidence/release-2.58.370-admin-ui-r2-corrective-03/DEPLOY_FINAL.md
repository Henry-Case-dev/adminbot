# Release 2.58.370 — Admin UI R2 corrective-03 live-fix: production deployment and verification

Task: `ADMIN-UI-R2-CORRECTIVE-03-RELEASE-02` (workflow rev 8, READY_TO_SHIP; token not repeated here).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed candidate HEAD: `5916748721ed0b97a3010896b46de8d5be0dce48`
(tree `b157124eabf2d00911062e0adbd08177e1a72028`).
Release metadata / product commit: `1fb36a2ed6a24fb83c1426f520cdef8e4f43d334`
(tree `639d420c2600766e4eb2fc9a9026f469544b2cdd`), version `2.58.370`.
Branch: `release/2.58.370-admin-ui-r2-corrective-03`.
Reviewed code candidate/product fix: `4c308e7fd07b7f7e4692bc05d5550abdc416dd51` (tree `8ddda093356f34a97d3cfeab4899bc93e455bffd`) / `cf6f38b21d11650e0594f2d349a11aaebeb55ac4`;
`git diff 4c308e7fd..591674872 -- web` = 0 files, `git diff 1fb36a2ed..591674872 -- web` = 0 files,
`git diff 4c308e7fd..1fb36a2ed -- web` = 0 files (product `web/` byte-identical to reviewed live-fix).
Previous production / rollback target: `b47fe8682790d2224d04da2c8050e35205934cde`
(2.58.369; tree `d652da7fdf5e2075ac68d3e87fcb6b9b91ee608a`), branch `release/2.58.369-admin-ui-r2-corrective-03`;
earlier rollback `c908592066de96800288947552d0ad5fdc09914e` (2.58.368).
Restart window: 2026-12-20 03:26:33–41 UTC, one controlled `systemctl restart admin_bot`.
Manifest `deployed_at`: `2026-12-20T03:26:27.475592Z`.
Ancestry verified before checkout: `git merge-base --is-ancestor b47fe8682 591674872` → OK (also `85ebc914b` ancestor OK).
No DB migrations/DDL, no data/schema changes, no new secrets/dependencies, no product edits beyond checkout/restart.

## Pre-deploy state (2026-12-20 03:25–03:26 UTC)

- Git: HEAD `b47fe8682790d2224d04da2c8050e35205934cde`, tree `d652da7fdf5e2075ac68d3e87fcb6b9b91ee608a`, branch `release/2.58.369-admin-ui-r2-corrective-03`; tracked `git status --porcelain --untracked-files=no` empty (0 lines).
- Untracked pre-existing set: top-level `?? .cache/`, `?? Advanced`, `?? App`, `?? Apps`; recursive `git status --porcelain --untracked-files=all`: 606 entries, sorted SHA-256 `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; filesystem metadata fingerprint `707cde983ea20b776341304aaca3bc908315784e735488d30d6e7367f2b9e837` (628 entries; `.cache` 685,445,545 bytes; Advanced/App/Apps empty).
- Release manifest before deploy: deployed_sha `b47fe8682…`, version `2.58.369`, previous_sha `c90859206…`, previous_version `2.58.368`, release_branch `release/2.58.369-admin-ui-r2-corrective-03`.
- Unit `admin_bot`: active/running, MainPID 2203612, NRestarts=0, ExecMainStatus=0, user adminbot, WorkingDirectory `/var/www/admin_bot`.
- Schema: SQLite `user_version=65`, `schema_migrations=54`, tables=171; constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`.
- Prompt: `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity={}`.
- SQLite key counts: `shop_orders=88`, `shop_votes=47`, `shop_vote_ballots=98`, `shop_vote_events=303`, `action_directives=67`, `obligation_effects=32`, `tg_chat_membership=88`.
- PostgreSQL 9-table counts and canonical-row SHA-256 unchanged pre→post:
  `bot_settings` 589 (`966fac57…`), `bot_roles` 4 (`7eb78b69…`), `bot_admins` 4 (`50e8a257…`),
  `chat_admins` 1 (`280ee070…`), `chat_links` 1 (`c6edb997…`), `personas` 2 (`755271db…`),
  `prompt_revisions` 246 (`d996e452…`), `prompt_activations` 248 (`684ba991…`), `chat_profiles` 4 (`0419c1b7…`).
  Full hashes in `pre_state.json` / `post_state.json`; `diff -u` → `STATE_IDENTICAL`.
- Disk: `/dev/vda1` 99G size, 36G used, 59G available (38%); free_bytes 62,303,879,168.
- Existing backup: `backups/local_database_current.db.zst`, verified=True, legacy_full_copies=0, format sqlite-zstd, size 2,586,167,460 B, uncompressed 14,374,391,808 B, user_version 65, sha256 `8bbce0a86a17f39f1edac1745edfaadd933352503b327ff6a7472f703a00fd58`, integrity_check ok, purposes `daily,deploy`. `backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes` → `created=False reused=True adopted=False reason=code_only_release_reused_verified_snapshot`; manifest `last_reused_at=2026-12-20T03:26:15.450424Z`.

## Deploy actions

1. Remote `git fetch --prune origin`; `origin/release/2.58.370-admin-ui-r2-corrective-03` = `5916748721ed0b97a3010896b46de8d5be0dce48`; ancestry from `b47fe8682` verified; rollback refs `b47fe8682` and `c90859206` present.
2. Checkout new tracking branch `release/2.58.370-admin-ui-r2-corrective-03` at exact `591674872`; HEAD/tree exact; tracked dirty=0; untracked top unchanged.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`:
   `deployed_sha=5916748721ed0b97a3010896b46de8d5be0dce48`,
   `version=2.58.370`, `previous_sha=b47fe8682790d2224d04da2c8050e35205934cde`,
   `previous_version=2.58.369`, `effect=deploy`,
   `release_branch=release/2.58.370-admin-ui-r2-corrective-03`,
   `deployed_at=2026-12-20T03:26:27.475592Z`, `schema=1`, `dirty_tracked=false`.
4. One `systemctl restart admin_bot` at 2026-12-20 03:26:33 UTC; new unit start 03:26:41 UTC.

## Health / unit / logs

- Unit after restart (final check 03:28:05 UTC): active/running, MainPID 2239101, NRestarts=0, ExecMainStatus=0, ExecMainStartTimestamp Sun 2026-12-20 03:26:41 UTC, user adminbot, WorkingDirectory `/var/www/admin_bot`; old PID 2203612 gone.
- Initial 8-second health probe at 03:26:49 UTC occurred before uvicorn finished startup; no restart/retry was done. Service became healthy at 03:26:55 UTC.
- Old PID shutdown 03:26:33–41 UTC was graceful (`polling stop graceful=True`, summary drain, workers stopped, `vision drain timeout inflight=2` warning only, sqlite/pg closed, `bye`, systemd deactivated/stopped cleanly).
- New PID logs 03:26:41–03:28:05 UTC: 303 lines; only error/traceback lines are the known pre-existing IBM QRNG `IbmError` stack at 03:26:54 (2 traceback lines + `TASK_FAILED ... IbmError`). No new non-IBM errors.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`, body `{"status":"ok","version":"2.58.370"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`, same body (SHA-256 `0c6eea0df885ccd675b82b88f3929e868f946286143de6281f167eb0718fe76f`).
- Deployed git: HEAD `5916748721ed0b97a3010896b46de8d5be0dce48`, tree `b157124eabf2d00911062e0adbd08177e1a72028`, branch `release/2.58.370-admin-ui-r2-corrective-03`, tracked dirty=0.
- Post preserved untracked: recursive 606 entries, hash `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; metadata hash `707cde98…`; top-level `.cache/ Advanced App Apps` unchanged.
- Post state (`post_state.json`) identical to pre (`STATE_IDENTICAL`): schema 65/56/55, `schema_migrations=54`, tables=171, prompt `1ade908a92cc`/seal `{}`, all SQLite key counts and all 9 PG table counts+SHA-256 unchanged.
- Rollback refs present: `b47fe8682` (APP_VERSION 2.58.369), `c90859206` (APP_VERSION 2.58.368).

## Public shell / static cache / assets / APIs

- Public `/web/`: HTTP 200, `Cache-Control: no-cache, no-store, must-revalidate`, CSP present (`default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action 'self'`), `data-neural-ui` present, `data-boot-ghost` present, version `2.58.370` present, no `__APP_VERSION__` placeholders. Public shell body SHA-256 `7b6a2a4d81a5e8b195fc80dc151ff90f5f3d5d7b4a7e8a162db8a8484a675714` equals local endpoint body; deployed `web/index.html` template SHA-256 `ddb20b89665eb5d669ddcafe39d113e585d9aae2d148c54aa013483cbee7e11e` (server-rendered with version/fingerprints). Public `/web/?h=…` also no-store.
- Versioned URLs `?v=2.58.370&h=<sha12>` present for referenced assets; all 13 key assets fetched with exact `h` returned HTTP 200 `Cache-Control: public, max-age=31536000, immutable`; all served SHA-256 matched deployed local raw bytes (app.css matched rendered version-substituted bytes).
- **Changed assets match release/provenance claims exactly:**
  - `web/app.js` local+served SHA-256 `2e8b4d2626ef89d85bdacf219e5237805ca6da055ef621cf89ecde09758dac16`, h `2e8b4d2626ef`, 3,357,610 B (`Контекст` marker present ×9)
  - `web/static/app.css` local raw SHA-256 `27d517af7602dfe7fa4c75f025ec96cf07558224d6df1082d59fb8df11d34098`; served rendered SHA-256 `3bb6c43c3bfb573512dbb8220afc108b7835d1c911b611a98edc58e2bf9ca2e7`, h `3bb6c43c3bfb`, 596,864 B (`minmax(0` marker ×105)
  - `web/static/neural/neural-scene.js` local+served SHA-256 `6971a6c41ac81769d162bbbad139a57cbedefdd17af99c6edef51e0437d2db79`, h `6971a6c41ac8`, 203,730 B (`noteProgrammaticScrollReset` present ×1)
  - `web/static/neural/vendor/ascii-rest.js` local+served SHA-256 `4b14defea885ceeb856a55e7dab037279ddbfbe931905da0be74a21e10c43b25`, h `4b14defea885`, 76,511 B
- Unchanged key assets: `/static/boot-ghost.js` `6548e412…` h `6548e4127cfd`; `/static/boot-watchdog.js` `99fa6274…` h `99fa6274ef09`; `neural.css` `e325cf86…` h `e325cf86ace3`; `neural-ascii.js` `e589089a…` h `e589089a3406`; `neural-console.js` `f247dd7c…` h `f247dd7cbae7`; `neural-frame.js` `99fed383…` h `99fed383785e`; `neural-vendor.js` `086073b0…` h `086073b0134c`; `canvas-ui.js` `90908aea…` h `90908aeaacd4`; `html2canvas.min.js` `e87e5507…` h `e87e55079432`.
- Gzip negotiation active on all tested key assets: `Content-Encoding: gzip`, `Vary: Accept-Encoding`; decoded SHA-256 equals identity bytes in every case.
- Plain `?v=2.58.370` and wrong `h=deadbeef0000` for app.css/neural.css/web app.js/boot-ghost.js: HTTP 200 with `Cache-Control: no-cache, no-store, must-revalidate`.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`: HTTP 401, `Cache-Control: no-store`, JSON body 30 B sha `ec2aaba1…`.
- No-effect-selector scan across 36 served text pages/assets (including shell, /web/shop, neural/vendor JS/CSS): zero matches for `nc-top-quality`, `neuralQualityOptions`, `Эффекты:`.

## Browser Use / disk cleanup / backup

- Browser Use as service user `adminbot` (HOME `/var/www/admin_bot`): `available=true`, `playwright_available=true`, capability `browser_use` declaration present, tool `browser` enabled, handler present; Chromium executable `/var/www/admin_bot/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome` present, 290,614,600 B. Capability/tool settings unchanged.
- `python manage.py disk audit` and `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` (no-op); db_backup count=1 2,586,167,460 B; legacy_full_copies=0; `/dev/vda1` 36G/99G used, 59G free (38%). No destructive cleanup.
- Post `backup status --verify`: verified=True, format sqlite-zstd, size 2,586,167,460 B, user_version 65, purposes `daily,deploy`; manifest sha256 `8bbce0a8…`, integrity_check ok, roundtrip sha256 matched.

## Rollback readiness

- Code-only rollback to `b47fe8682790d2224d04da2c8050e35205934cde` (2.58.369) is safe and ready: commit present on production, schema unchanged 65/56/55, no DB restore/migration needed; would require checkout of `b47fe8682` + one controlled restart after quiesce. Not executed (deploy healthy).
- Earlier rollback to `c908592066de96800288947552d0ad5fdc09914e` (2.58.368) remains present with unchanged schema.
- Existing verified current snapshot remains single backup; no DB restore performed.

## Pending / deviations / gaps

- **Live Telegram Mini App check: NOT performed / PENDING** — intentionally left to the separate independent executor after deploy; no live authenticated Mini App PASS claimed here. No Telegram messages/actions performed by this deployment.
- No product edits, no workflow DB edits, no force-push, no DB restore, no untracked cleanup, no new secrets/dependencies/schema changes.
- Raw artifacts in this directory: `pre_git.txt`, `pre_service_disk.txt`, `pre_state.json`, `pre_backup.txt`, `deploy_checkout.txt`, `deploy_manifest_write.txt`, `deploy_restart.txt`, `post_restart_health_shutdown.txt`, `post_git.txt`, `post_state.json`, `post_logs.txt`, `post_web_verify.json`, `verify_script_used.py`, `browser_use_check.json`, `post_disk_backup.txt`, `final_checks.txt`.
