# Release 2.58.375 — R05 integration (`R05-RELEASE`): production deployment and verification

Task: `R05-RELEASE` (workflow token/revision bound; not repeated here).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed candidate HEAD: `4e6dc4b044b57688e4c73b7897501679a401f419`
(tree `98a1ab1112c700c83d8059d7ea10d9aa39317c52`).
Branch: `release/2.58.375-r05`.
Release metadata commit: `fb3ada18d` (version `2.58.375`).
Product runtime commit: `4c2eb2ea1e9a45afbbb91de6efba57ed95497cca` (tree `acb30d7f34dfbc21c74a4244c939730c00acb937`).
`web/`, `services/`, `config/`, `handlers/` are identical to `4c2eb2ea1`; the only difference `4c2eb2ea1..4e6dc4b0` in runtime/tests/config is the follow-up `tests/test_r05_ux_screens.py` contract fix as documented in the release README. Remote `origin/release/2.58.375-r05` HEAD `8ae17e634855a4ded0fb3a59ec580f658b7c1dbc` differs from `4e6dc4b0` by 1 evidence/docs-only file; deployed exact `4e6dc4b0` as authorized.
Previous production / rollback target: `96797a6dc46364b21508398b10d932fd54c3ee6c` (2.58.374);
earlier rollbacks `090e3257` (2.58.373), `5db1a45e` (2.58.372), `cc53e3eb` (2.58.371), `591674872` (2.58.370), `b47fe8682` (2.58.369), `c90859206` (2.58.368).
Ancestry verified before checkout: `git merge-base --is-ancestor 96797a6dc 4e6dc4b04` → OK.
Restart window: 2026-12-21 02:43:24–31 UTC, one controlled `systemctl restart admin_bot`.
Manifest `deployed_at`: `2026-12-21T02:43:16.663178Z`.
No DB migrations/DDL, no schema/data changes, no new secrets/dependencies, no product edits beyond checkout/restart.

## Pre-deploy state (2026-12-21 02:42–02:43 UTC)

- Git: HEAD `96797a6dc46364b21508398b10d932fd54c3ee6c`, tree `050087d4580f44e420f3e94c52b6634960a1c04c`, branch `release/2.58.374-r04`; tracked `git status --porcelain --untracked-files=no` empty (0 lines).
- Untracked pre-existing set: top-level `?? .cache/`, `?? Advanced`, `?? App`, `?? Apps`; recursive `git status --porcelain --untracked-files=all`: 606 entries, sorted SHA-256 `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; filesystem metadata fingerprint `707cde983ea20b776341304aaca3bc908315784e735488d30d6e7367f2b9e837` (628 entries; `.cache` 685,445,545 bytes; Advanced/App/Apps empty).
- Release manifest before deploy: deployed_sha `96797a6dc…`, version `2.58.374`, previous_sha `090e3257d…`, previous_version `2.58.373`, release_branch `release/2.58.374-r04`.
- Unit `admin_bot`: active/running, MainPID 2629482, NRestarts=0, ExecMainStatus=0, user adminbot, WorkingDirectory `/var/www/admin_bot`.
- Schema: SQLite `user_version=65`, `schema_migrations=54`, tables=171; constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`.
- Prompt: `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity={}`.
- SQLite key counts: `shop_orders=88`, `shop_votes=47`, `shop_vote_ballots=98`, `shop_vote_events=303`, `action_directives=67`, `obligation_effects=32`, `tg_chat_membership=88`.
- PostgreSQL 9-table counts and canonical-row SHA-256 unchanged pre→post:
  `bot_settings` 589 (`966fac57…`), `bot_roles` 4 (`7eb78b69…`), `bot_admins` 4 (`50e8a257…`),
  `chat_admins` 1 (`280ee070…`), `chat_links` 1 (`c6edb997…`), `personas` 2 (`755271db…`),
  `prompt_revisions` 246 (`d996e452…`), `prompt_activations` 248 (`684ba991…`), `chat_profiles` 4 (`3415c8cf…`).
  Full hashes in `pre_state.json` / `post_state.json`; `diff -u` → `STATE_IDENTICAL`.
- Disk: `/dev/vda1` 99G size, 36G used, 58G available (39%); free_bytes 61,628,973,056; no backup temp file present (`NO_TMP`).
- Existing backup: `backups/local_database_current.db.zst`, verified=True, legacy_full_copies=0, format sqlite-zstd, size 2,633,352,386 B, uncompressed 14,709,755,904 B, user_version 65, sha256 `aab89e5d7ff972dfcf3aa7628b2f121fdd47e09ac0988124594b555e4015e9ac`, integrity_check ok, purposes `daily` (created 2026-12-21T00:16:01Z by daily job). `backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes` → `created=False reused=True adopted=False reason=code_only_release_reused_verified_snapshot`; manifest `last_reused_at=2026-12-21T02:43:00.922776Z`, purposes `daily,deploy`.

## Deploy actions

1. Remote `git fetch --prune origin`; `origin/release/2.58.375-r05` fetched (`8ae17e634…`); commit `4e6dc4b0` present; ancestry from `96797a6dc` verified; rollback refs `96797a6dc`, `090e3257`, `5db1a45e`, `cc53e3eb`, `591674872`, `b47fe8682`, `c90859206` present.
2. Checkout local branch `release/2.58.375-r05` at exact `4e6dc4b044b57688e4c73b7897501679a401f419` (`--no-track`); HEAD/tree exact; tracked dirty=0; untracked top unchanged.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`:
   `deployed_sha=4e6dc4b044b57688e4c73b7897501679a401f419`,
   `version=2.58.375`, `previous_sha=96797a6dc46364b21508398b10d932fd54c3ee6c`,
   `previous_version=2.58.374`, `effect=deploy`,
   `release_branch=release/2.58.375-r05`,
   `deployed_at=2026-12-21T02:43:16.663178Z`, `schema=1`, `dirty_tracked=false`.
4. One `systemctl restart admin_bot` at 2026-12-21 02:43:24 UTC; new unit start 02:43:31 UTC.

## Health / unit / logs

- Unit after restart (final check 02:45:13 UTC): active/running, MainPID 2682383, NRestarts=0, ExecMainStatus=0, ExecMainStartTimestamp Mon 2026-12-21 02:43:31 UTC, user adminbot, WorkingDirectory `/var/www/admin_bot`; old PID 2629482 gone.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`, body `{"status":"ok","version":"2.58.375"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`, same body (SHA-256 `b1b31a25369f2ff51a028d91978a0df5b36a39d2223a728dc3d2365e721183a0`).
- Deployed git: HEAD `4e6dc4b044b57688e4c73b7897501679a401f419`, tree `98a1ab1112c700c83d8059d7ea10d9aa39317c52`, branch `release/2.58.375-r05`, tracked dirty=0.
- Old PID shutdown 02:43:24–31 UTC: clean and graceful (`polling stop graceful=True`, summary drain, workers stopped, runtime sqlite/pg closed, `bye elapsed_ms=2609`; no shutdown tracebacks); systemd `Deactivated successfully`/`Stopped`.
- New PID logs 02:43:31–02:45:13 UTC: 313 lines; 3 error/traceback lines are the known pre-existing IBM QRNG `IbmError`/`IBMInputValueError` stack at 02:43:49 (2 traceback lines + `TASK_FAILED ... IbmError`). No new non-IBM errors.
- Post preserved untracked: recursive 606 entries, hash `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; metadata hash `707cde98…`; top-level `.cache/ Advanced App Apps` unchanged.
- Post state (`post_state.json`) identical to pre (`STATE_IDENTICAL`): schema 65/56/55, `schema_migrations=54`, tables=171, prompt `1ade908a92cc`/seal `{}`, all SQLite key counts and all 9 PG table counts+SHA-256 unchanged.
- Rollback refs present: `96797a6dc` (2.58.374), `090e3257` (2.58.373), `5db1a45e` (2.58.372), `cc53e3eb` (2.58.371), `591674872` (2.58.370), `b47fe8682` (2.58.369), `c90859206` (2.58.368).

## Public shell / static cache / preload / assets / APIs

- Public `/web/`: HTTP 200, `Cache-Control: no-cache, no-store, must-revalidate`, CSP unchanged (`default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action 'self'`), `data-neural-ui` present, `data-boot-ghost` present, version `2.58.375` present, no `__APP_VERSION__` placeholders. Public shell body SHA-256 `8e0274feda964ec9823fd63e955b5329c0377531d52b651e5610f6582ccc6ba9` equals local endpoint body; deployed `web/index.html` template SHA-256 `535820d8e01ba2bcfc405200216b3d2c744de3c476bc7b55bb8b243dafd2d894` (matches provenance). Public `/web/?h=…` also no-store.
- **Vis-network preload verification:** exactly one `<link rel="preload" as="script" href="/static/vendor/vis-network/vis-network.min.js?v=2.58.375&h=f53f833ddb9b" data-cog-vis-preload>` in `<head>` at offset 1059, before `/web/app.js` at offset 8582; exact preload bytes 688,911, SHA-256 `f53f833ddb9bf97efe856bb0637d4fe88f39e39999c7e94a4b8afc8de8a1a2e5`, HTTP 200 `Cache-Control: public, max-age=31536000, immutable`; plain and wrong-`h` URLs HTTP 200 `no-cache, no-store, must-revalidate`. Gzip decoded equals identity.
- All 17 referenced versioned asset URLs in `/web/` use `?v=2.58.375&h=<sha12>`; all referenced JS/CSS fetched with exact `h` returned HTTP 200 `public, max-age=31536000, immutable`; all served SHA-256 matched deployed local raw bytes (app.css matched rendered version-substituted bytes).
- **Key asset hashes match deployed/provenance claims:**
  - `web/app.js` `3db8138819c50af4cb548ba0f179e637715ceed33ae49b3948cfa8c80d9f23f7`, h `3db8138819c5`, 3,501,593 B (matches provenance)
  - `web/index.html` template `535820d8e01ba2bcfc405200216b3d2c744de3c476bc7b55bb8b243dafd2d894` (matches provenance); served rendered shell `8e0274fe…`
  - `web/static/app.css` local raw `032d54d4ade42d40e01ddc8cae376a8c8709dc5ce74c6196b868be33e3f59d92`; served rendered `d1607cb9f487b077740e2f3fd45df6064f07c73af78dd3761c45129a0bc4832b`, h `d1607cb9f487`, 599,219 B
  - `web/static/neural/neural.css` `9979e818a7bd4e8f76c827344f472e138fde9cd4bdd536d9331746e962683a3d`, h `9979e818a7bd`, 174,666 B (matches provenance)
  - `web/static/neural/neural-scene.js` `2ea9b96892ebf0a3b8f3d0f7060c6456a24f52d511626b918546613f550e13f4`, h `2ea9b96892eb`, 227,111 B (matches provenance)
  - `web/static/neural/neural-console.js` `e30d7c4475530fd4a002363ac2b50a2448dff7ed579c3f914f92ab0736063477`, h `e30d7c447553`, 76,481 B (matches provenance)
  - `web/static/neural/neural-vendor.js` `a49dc0cda1033f560403765408e565acf69185085b1c3d4bff4332390d80b2ba`, h `a49dc0cda103`
  - `web/static/neural/vendor/canvas-ui.js` `9e9cbcac9669d0bb34367e6479d9616fdc96b57dff17c45eaaf711705ec3205f`, h `9e9cbcac9669`, 194,230 B (matches provenance)
  - `web/static/neural/vendor/ascii-rest.js` `10d712183cca175418cc48084338c09d88dd867d4295870747a34c111d8aa186`, h `10d712183cca`, 77,919 B (matches provenance)
  - `web/static/neural/vendor/html2canvas.min.js` `e87e550794322e574a1fda0c1549a3c70dae5a93d9113417a429016838eab8cb`, h `e87e55079432`
  - `web/static/neural/neural-ascii.js` `e589089a…`; `boot-ghost.js` `c580c046bb58e139d13ec4a36c284078121ef0c8269505a688b44f6b79721feb` h `c580c046bb58`, 7,763 B; `boot-watchdog.js` `99fa6274…`; `neural-frame.js` `930dff2520a4154b1ded741c13c6ee40af60123790f2a47b548a692bd8ab890e` h `930dff2520a4`; `telegram-init.js` h `854d136c6863`
  - `web/static/fonts/heartbeat-mono.woff2` `575713b20c1cb711ecdd18eca9799b1909bf07fd54f6125d4d5932481c391c04`, h `575713b20c1c`, 14,800 B, HTTP 200; Cache-Control `public, max-age=86400` (non-JS/CSS static asset contract), identity encoding
  - `web/static/vendor/vis-network/vis-network.min.js` `f53f833ddb9bf97efe856bb0637d4fe88f39e39999c7e94a4b8afc8de8a1a2e5`, h `f53f833ddb9b`, 688,911 B, immutable (matches provenance)
- Backend product hashes match provenance: `web/api/routes.py` `6c8e7147…`, `web/api/cognitive_map.py` `dc55726a…`, `services/database.py` `3a18fe03…`, `services/mca_random_source.py` `e88f17ee…`, `services/status_service.py` `d659d781…`, `services/provider_routing.py` `d63a9132…`, `services/factcheck_planner.py` `d273d3ee…`, `services/factcheck_renderer.py` `210e1057…`, `services/factcheck_service.py` `212134ce…`, `services/factcheck_orchestrator.py` `e0f335da…`, `config/settings.py` `0437f01a…`.
- Gzip negotiation active on all tested text key assets: `Content-Encoding: gzip`, `Vary: Accept-Encoding`; decoded SHA-256 equals identity bytes for every compressed asset; `heartbeat-mono.woff2` served identity (no gzip) and matches bytes.
- Plain `?v=2.58.375` and wrong `h=deadbeef0000` for app.css/neural.css/web app.js/boot-ghost.js/vis-network: HTTP 200 with `Cache-Control: no-cache, no-store, must-revalidate`.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`: HTTP 401, `Cache-Control: no-store`, JSON body 30 B sha `ec2aaba1…`.
- No-effect-selector scan across 34 served text pages/assets (including shell, /web/shop, neural/vendor JS/CSS, vis-network): zero matches for `nc-top-quality`, `neuralQualityOptions`, `Эффекты:`.

## Browser Use / disk cleanup / backup

- Browser Use as service user `adminbot` (HOME `/var/www/admin_bot`): `available=true`, `playwright_available=true`, capability `browser_use` declaration present, tool `browser` enabled, handler present; Chromium executable `/var/www/admin_bot/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome` present, 290,614,600 B. Capability/tool settings unchanged.
- `python manage.py disk audit` and `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` (no-op); db_backup count=1 2,633,352,386 B; legacy_full_copies=0; `/dev/vda1` 36G/99G used, 58G free (39%); no backup temp file present.
- Post `backup status --verify`: verified=True, format sqlite-zstd, size 2,633,352,386 B, uncompressed 14,709,755,904 B, user_version 65, purposes `daily,deploy`; manifest sha256 `aab89e5d…`, integrity_check ok, roundtrip sha256 matched.

## Rollback readiness

- Code-only rollback to `96797a6dc46364b21508398b10d932fd54c3ee6c` (2.58.374) is safe and ready: commit present, schema unchanged 65/56/55, no DB restore/migration needed; would require checkout + one controlled restart after quiesce. Not executed (deploy healthy).
- Earlier rollbacks (`090e3257`/2.58.373, `5db1a45e`/2.58.372, `cc53e3eb`/2.58.371, `591674872`/2.58.370, `b47fe8682`/2.58.369, `c90859206`/2.58.368) remain present with unchanged schema.
- Existing verified current snapshot remains single backup; no DB restore performed.

## Pending / deviations / gaps

- **Live Telegram / Telegram Web K Mini App and product API/model-routing/QRNG/map/browser checks: NOT performed / PENDING** — intentionally left to the separate independent executor postdeploy; no live Telegram or production API/browser PASS claimed here.
- No deviations or new non-IBM errors: old PID stopped cleanly; new PID only known pre-existing IBM QRNG error.
- `heartbeat-mono.woff2` uses existing non-JS/CSS static `max-age=86400` contract; all referenced versioned JS/CSS URLs (including vis-network) are immutable.
- No product edits, no workflow DB edits, no force-push, no DB restore, no untracked cleanup, no new secrets/dependencies/schema changes.
- Raw artifacts in this directory: `pre_git_service.txt`, `pre_state.json`, `pre_backup.txt`, `deploy_checkout.txt`, `deploy_manifest_write.txt`, `deploy_restart.txt`, `post_state.json`, `post_git_logs.txt`, `post_web_verify.json`, `verify_script_used.py`, `browser_use_check.json`, `post_disk_backup.txt`, `final_checks.txt`.
