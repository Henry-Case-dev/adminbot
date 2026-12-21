# Release 2.58.374 — Admin UI R2 corrective-04 live-fix: production deployment and verification

Task: `R04-06` (workflow token/revision bound; not repeated here).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed candidate HEAD: `96797a6dc46364b21508398b10d932fd54c3ee6c`
(tree `050087d4580f44e420f3e94c52b6634960a1c04c`).
Branch: `release/2.58.374-r04`.
Release metadata commit: `65b86d78f28f01335b747ff16f5f948834d515a4`
(tree `f3d98497ed9ef5de38014ebb5e21bd1d8bcd1b1a`), version `2.58.374`.
Product integration merge: `2bea4f9051de69735543663415f766371ecfd5a6`
(tree `83492580dc0acfec6e4791c154f5b56f5b891007`). `git diff 65b86d78f..96797a6 -- web services config tests` = 0 files; runtime `web/` and `services/` match product integration (metadata commit only updates config/tests version pins). Remote `origin/release/2.58.374-r04` HEAD `79c797ce9d9accde98652e2f441e6d9a53e11b50` differs from `96797a6` by 1 docs/evidence-only file; deployed exact `96797a6` as authorized.
Previous production / rollback target: `090e3257dab72a0fbc6dc79f376340762538ed69` (2.58.373);
earlier rollbacks `5db1a45e` (2.58.372), `cc53e3eb` (2.58.371), `591674872` (2.58.370), `b47fe8682` (2.58.369), `c90859206` (2.58.368).
Ancestry verified before checkout: `git merge-base --is-ancestor 090e3257 96797a6` → OK.
Restart window: 2026-12-20 23:59:50–53 UTC, one controlled `systemctl restart admin_bot`.
Manifest `deployed_at`: `2026-12-20T23:59:44.515463Z`.
No DB migrations/DDL, no schema/data changes, no new secrets/dependencies, no product edits beyond checkout/restart.

## Pre-deploy state (2026-12-20 23:58–23:59 UTC)

- Git: HEAD `090e3257dab72a0fbc6dc79f376340762538ed69`, tree `b81681722419a0ece8d5576431c3bb97263f7b1f`, branch `release/2.58.373-r04`; tracked `git status --porcelain --untracked-files=no` empty (0 lines).
- Untracked pre-existing set: top-level `?? .cache/`, `?? Advanced`, `?? App`, `?? Apps`; recursive `git status --porcelain --untracked-files=all`: 606 entries, sorted SHA-256 `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; filesystem metadata fingerprint `707cde983ea20b776341304aaca3bc908315784e735488d30d6e7367f2b9e837` (628 entries; `.cache` 685,445,545 bytes; Advanced/App/Apps empty).
- Release manifest before deploy: deployed_sha `090e3257d…`, version `2.58.373`, previous_sha `5db1a45e0…`, previous_version `2.58.372`, release_branch `release/2.58.373-r04`.
- Unit `admin_bot`: active/running, MainPID 2484169, NRestarts=0, ExecMainStatus=0, user adminbot, WorkingDirectory `/var/www/admin_bot`.
- Schema: SQLite `user_version=65`, `schema_migrations=54`, tables=171; constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`.
- Prompt: `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity={}`.
- SQLite key counts: `shop_orders=88`, `shop_votes=47`, `shop_vote_ballots=98`, `shop_vote_events=303`, `action_directives=67`, `obligation_effects=32`, `tg_chat_membership=88`.
- PostgreSQL 9-table counts and canonical-row SHA-256 unchanged pre→post:
  `bot_settings` 589 (`966fac57…`), `bot_roles` 4 (`7eb78b69…`), `bot_admins` 4 (`50e8a257…`),
  `chat_admins` 1 (`280ee070…`), `chat_links` 1 (`c6edb997…`), `personas` 2 (`755271db…`),
  `prompt_revisions` 246 (`d996e452…`), `prompt_activations` 248 (`684ba991…`), `chat_profiles` 4 (`3415c8cf…`).
  Full hashes in `pre_state.json` / `post_state.json`; `diff -u` → `STATE_IDENTICAL`.
- Disk before deploy: `/dev/vda1` 99G size, 36G used, 58G available (39%); free_bytes 61,789,646,848.
- Existing backup: `backups/local_database_current.db.zst`, verified=True, legacy_full_copies=0, format sqlite-zstd, size 2,586,167,460 B, uncompressed 14,374,391,808 B, user_version 65, sha256 `8bbce0a86a17f39f1edac1745edfaadd933352503b327ff6a7472f703a00fd58`, integrity_check ok, purposes `daily,deploy`. `backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes` → `created=False reused=True adopted=False reason=code_only_release_reused_verified_snapshot`; manifest `last_reused_at=2026-12-20T23:59:32.970913Z`.

## Deploy actions

1. Remote `git fetch --prune origin`; `origin/release/2.58.374-r04` fetched (`79c797ce9…`); commit `96797a6` present; ancestry from `090e3257` verified; rollback refs `090e3257`, `5db1a45e`, `cc53e3eb`, `591674872`, `b47fe8682`, `c90859206` present.
2. Checkout local branch `release/2.58.374-r04` at exact `96797a6dc46364b21508398b10d932fd54c3ee6c` (`--no-track`); HEAD/tree exact; tracked dirty=0; untracked top unchanged.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`:
   `deployed_sha=96797a6dc46364b21508398b10d932fd54c3ee6c`,
   `version=2.58.374`, `previous_sha=090e3257dab72a0fbc6dc79f376340762538ed69`,
   `previous_version=2.58.373`, `effect=deploy`,
   `release_branch=release/2.58.374-r04`,
   `deployed_at=2026-12-20T23:59:44.515463Z`, `schema=1`, `dirty_tracked=false`.
4. One `systemctl restart admin_bot` at 2026-12-20 23:59:50 UTC; new unit start 23:59:53 UTC.

## Health / unit / logs

- Unit after restart (check 00:02:21 UTC): active/running, MainPID 2629482, NRestarts=0, ExecMainStatus=0, ExecMainStartTimestamp Sun 2026-12-20 23:59:53 UTC, user adminbot, WorkingDirectory `/var/www/admin_bot`; old PID 2484169 gone.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`, body `{"status":"ok","version":"2.58.374"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`, same body (SHA-256 `23703619aa53d94668464eee426939c7acf3cf0bc3d0c3757c7e2bacdf03aa10`).
- Deployed git: HEAD `96797a6dc46364b21508398b10d932fd54c3ee6c`, tree `050087d4580f44e420f3e94c52b6634960a1c04c`, branch `release/2.58.374-r04`, tracked dirty=0.
- Old PID shutdown 23:59:50–53 UTC: polling stop `graceful=True`, summary drain, workers stopped, runtime sqlite closed, `bye` (`elapsed_ms=716`), systemd `Deactivated successfully`/`Stopped`. Shutdown-window traces on the OLD 2.58.373 PID included a pre-existing LLM HTTP 400 (OpenRouter/Nvidia degraded function) during an in-flight semantic call, `mca16` semantic lag closed-database warnings, and `database: rollback failed — connection marked unrecoverable` in the same in-flight experience-review job; process still exited cleanly.
- New PID logs 23:59:53–00:02:21 UTC: 332 lines; 1 ERROR-level line is a watchdog `INCIDENT` record (`outcome=success`, stage `takeover`, `reason_code=incident_opened`) taking over a stale job from the old process; no traceback or unhandled error. No IBM QRNG traceback in this window (startup/provider state blocked/unavailable as before).
- Post preserved untracked: recursive 606 entries, hash `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; metadata hash `707cde98…`; top-level `.cache/ Advanced App Apps` unchanged.
- Post state (`post_state.json`) identical to pre (`STATE_IDENTICAL`): schema 65/56/55, `schema_migrations=54`, tables=171, prompt `1ade908a92cc`/seal `{}`, all SQLite key counts and all 9 PG table counts+SHA-256 unchanged.
- Rollback refs present: `090e3257` (2.58.373), `5db1a45e` (2.58.372), `cc53e3eb` (2.58.371), `591674872` (2.58.370), `b47fe8682` (2.58.369), `c90859206` (2.58.368).

## Public shell / static cache / preload / assets / APIs

- Public `/web/`: HTTP 200, `Cache-Control: no-cache, no-store, must-revalidate`, CSP unchanged (`default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action 'self'`), `data-neural-ui` present, `data-boot-ghost` present, version `2.58.374` present, no `__APP_VERSION__` placeholders. Public shell body SHA-256 `603aa43619423517d63f308ba7d602456804158bfe394d975c00bc87bb8e0627` equals local endpoint body; deployed `web/index.html` template SHA-256 `017983c5504fb06c41c54f005b911705412f7f9a29829fcd966ae36e441e2faa` (matches provenance). Public `/web/?h=…` also no-store.
- **Vis-network preload verification:** exactly one `<link rel="preload" as="script" href="/static/vendor/vis-network/vis-network.min.js?v=2.58.374&h=f53f833ddb9b" data-cog-vis-preload>` in `<head>` at offset 1059, before `/web/app.js` at offset 1691695; exact preload bytes 688,911, SHA-256 `f53f833ddb9bf97efe856bb0637d4fe88f39e39999c7e94a4b8afc8de8a1a2e5`, HTTP 200 `Cache-Control: public, max-age=31536000, immutable`; plain and wrong-`h` URLs HTTP 200 `no-cache, no-store, must-revalidate`. Gzip decoded equals identity.
- All 22 referenced versioned asset URLs in `/web/` use `?v=2.58.374&h=<sha12>`; all referenced JS/CSS fetched with exact `h` returned HTTP 200 `public, max-age=31536000, immutable`; all served SHA-256 matched deployed local raw bytes (app.css matched rendered version-substituted bytes).
- **Key asset hashes match release provenance (`plans/features/r04-06/evidence/provenance/SHA256SUMS.txt`):**
  - `web/app.js` local+served `97fedda9272d8f935e7e4e71157701faeedb2e5090087490848e11a36fb66ab4`, h `97fedda9272d`, 3,422,948 B
  - `web/index.html` local template `017983c5504fb06c41c54f005b911705412f7f9a29829fcd966ae36e441e2faa`; served rendered shell `603aa436…`
  - `web/static/app.css` local raw `4a5a76bde2c0db8fdcd9d6c515d9d9c71b1632cae1a17c9166ed7fbed7969901`; served rendered `d80451363c90c14b2b9947a8227875721620780db67a921e84f18cfc8c2cbed1`, h `d80451363c90`, 598,630 B
  - `web/static/neural/neural-scene.js` `b1c05e04e63b2e20010d3b9c9c3cf7ea4ca25a1086ee5976abdf1aad2f3eed1e`, h `b1c05e04e63b`, 215,215 B
  - `web/static/neural/neural-console.js` `2eb9df8424f61ea35b2f6701439d323a840ce0bdabe0a6d9c7ef0aeee5d02a6e`, h `2eb9df8424f6`
  - `web/static/neural/neural-vendor.js` `a49dc0cda1033f560403765408e565acf69185085b1c3d4bff4332390d80b2ba`, h `a49dc0cda103`
  - `web/static/neural/neural.css` `4b218d49d1a8d5dbe18005e8d8a930ff366816ddf8edad6d5381776e0a57cf47`, h `4b218d49d1a8`
  - `web/static/neural/vendor/canvas-ui.js` `9cfcc7a8ab048d70d7ea6ff9cb3c2f76def060886845e76e77b2a6d3014bd782`, h `9cfcc7a8ab04`
  - `web/static/neural/vendor/ascii-rest.js` `10d712183cca175418cc48084338c09d88dd867d4295870747a34c111d8aa186`, h `10d712183cca`
  - `web/static/fonts/heartbeat-mono.woff2` `575713b20c1cb711ecdd18eca9799b1909bf07fd54f6125d4d5932481c391c04`, h `575713b20c1c`, 14,800 B, HTTP 200; Cache-Control `public, max-age=86400` (non-JS/CSS static asset contract), identity encoding
  - `web/static/vendor/vis-network/vis-network.min.js` `f53f833ddb9bf97efe856bb0637d4fe88f39e39999c7e94a4b8afc8de8a1a2e5`, h `f53f833ddb9b`, 688,911 B, immutable
  - `neural-ascii.js` `e589089a…`; `boot-ghost.js` `6548e412…`; `boot-watchdog.js` `99fa6274…`; `neural-frame.js` `99fed383…`; `html2canvas.min.js` `e87e5507…`
- Backend product hashes match provenance: `web/api/routes.py` `a24b209f…`, `web/api/cognitive_map.py` `dc55726a…`, `services/database.py` `3a18fe03…`, `services/mca_random_source.py` `e88f17ee…`, `services/mca_exploration.py` `fd97b7ab…`, `services/status_service.py` `18007fc6…`, `config/settings.py` `ff3ff536…`.
- Gzip negotiation active on all tested text key assets: `Content-Encoding: gzip`, `Vary: Accept-Encoding`; decoded SHA-256 equals identity bytes for every compressed asset; `heartbeat-mono.woff2` served identity (no gzip) and matches bytes.
- Plain `?v=2.58.374` and wrong `h=deadbeef0000` for app.css/neural.css/web app.js/boot-ghost.js/vis-network: HTTP 200 with `Cache-Control: no-cache, no-store, must-revalidate`.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`: HTTP 401, `Cache-Control: no-store`, JSON body 30 B sha `ec2aaba1…`.
- No-effect-selector scan across 39 served text pages/assets (including shell, /web/shop, neural/vendor JS/CSS, vis-network): zero matches for `nc-top-quality`, `neuralQualityOptions`, `Эффекты:`.

## Browser Use / disk cleanup / backup

- Browser Use as service user `adminbot` (HOME `/var/www/admin_bot`): `available=true`, `playwright_available=true`, capability `browser_use` declaration present, tool `browser` enabled, handler present; Chromium executable `/var/www/admin_bot/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome` present, 290,614,600 B. Capability/tool settings unchanged.
- `python manage.py disk audit` and `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` (no-op). At audit time the scheduled daily MemoryBackup job (started by the new bot at 00:00:00 UTC, 05:00 Asia/Yekaterinburg) was actively creating its own `.local_database_current.snapshot.tmp-…` SQLite snapshot (~14.7 GB, owned/adminbot, `.backup.lock` present); it was left untouched. Current verified snapshot `local_database_current.db.zst` remains valid (`status --verify`: verified=True, purposes `daily,deploy`, sha256 `8bbce0a8…`, integrity ok, roundtrip sha256 matched). Disk at audit/check time: `/dev/vda1` 99G size, 50G used, 44G free (54%) due to the active daily snapshot temp file; no destructive cleanup performed.

## Rollback readiness

- Code-only rollback to `090e3257dab72a0fbc6dc79f376340762538ed69` (2.58.373) is safe and ready: commit present, schema unchanged 65/56/55, no DB restore/migration needed; would require checkout + one controlled restart after quiesce. Not executed (deploy healthy).
- Earlier rollbacks (`5db1a45e`/2.58.372, `cc53e3eb`/2.58.371, `591674872`/2.58.370, `b47fe8682`/2.58.369, `c90859206`/2.58.368) remain present with unchanged schema.
- Existing verified current snapshot remains single backup; no DB restore performed.

## Pending / deviations / gaps

- **Live Telegram / Telegram Web K Mini App and product API/map/QRNG browser checks: NOT performed / PENDING** — intentionally left to the separate independent executor postdeploy; no live Telegram or production API/browser PASS claimed here.
- New PID logged 1 watchdog `INCIDENT` ERROR entry (`outcome=success`) taking over a stale job from the old process shutdown; no traceback/unhandled errors. Old PID stopped cleanly with shutdown-window in-flight job/database warnings noted above.
- Scheduled daily backup snapshot was in progress during post-deploy disk audit; temp snapshot file left untouched and will publish/cleanup via existing backup lifecycle.
- `heartbeat-mono.woff2` uses existing non-JS/CSS static `max-age=86400` contract; all referenced versioned JS/CSS URLs (including vis-network) are immutable.
- No product edits, no workflow DB edits, no force-push, no DB restore, no untracked cleanup, no new secrets/dependencies/schema changes.
- Later check 00:04:09 UTC: unit active/running, MainPID 2629482, NRestarts=0, ExecMainStatus=0; 0 new ERROR/CRITICAL/Traceback lines since 00:02:21; daily snapshot temp file still actively present (untouched); disk 44G free.
- Raw artifacts in this directory: `pre_git_service.txt`, `pre_state.json`, `pre_backup.txt`, `deploy_checkout.txt`, `deploy_manifest_write.txt`, `deploy_restart.txt`, `post_state.json`, `post_git_logs.txt`, `post_web_verify.json`, `verify_script_used.py`, `browser_use_check.json`, `post_disk_backup.txt`, `final_checks.txt`, `final_check_later.txt`.
