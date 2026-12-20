# Release 2.58.372 — Admin UI R2 corrective-04 live-fix: production deployment and verification

Task: `R04-06` (workflow token/revision bound; not repeated here).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed candidate HEAD: `5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a`
(tree `e79d7e8dd4db2410a2c218040a7dc3bc56df937e`).
Branch: `release/2.58.372-r04`.
Release metadata commit: `cce4ccd5688763724b8c75b81be3564cf2ab6810`
(tree `5909891fb2ccc95b0a354b95b8c55f0595d14f55`), version `2.58.372`.
Runtime/tests final fix: `5d4dc38013db94abf70879c23281057279ffbcf1`
(tree `002acb751a172616606fc2a4d72862f351a9eeb8`); `git diff 5d4dc3801..5db1a45e -- web services config tests` = 0 files (runtime identical).
Remote `origin/release/2.58.372-r04` HEAD `fc81399382ce4b982e8b70fc4d835ca87da2947c` differs from `5db1a45e` by 1 docs/evidence-only file; deployed exact `5db1a45e` as authorized.
Previous production / rollback target: `cc53e3ebc222a15c6c5569fbc3a1e846eef33450` (2.58.371);
earlier rollbacks `591674872` (2.58.370), `b47fe8682` (2.58.369), `c90859206` (2.58.368).
Ancestry verified before checkout: `git merge-base --is-ancestor cc53e3eb 5db1a45e` → OK.
Restart window: 2026-12-20 13:54:08–18 UTC, one controlled `systemctl restart admin_bot`.
Manifest `deployed_at`: `2026-12-20T13:54:02.098341Z`.
No DB migrations/DDL, no schema/data changes, no new secrets/dependencies, no product edits beyond checkout/restart.

## Pre-deploy state (2026-12-20 13:53 UTC)

- Git: HEAD `cc53e3ebc222a15c6c5569fbc3a1e846eef33450`, tree `e90f1e18327c73dfcf64b0c5e4d20743ae06cbe6`, branch `release/2.58.371-r04`; tracked `git status --porcelain --untracked-files=no` empty (0 lines).
- Untracked pre-existing set: top-level `?? .cache/`, `?? Advanced`, `?? App`, `?? Apps`; recursive `git status --porcelain --untracked-files=all`: 606 entries, sorted SHA-256 `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; filesystem metadata fingerprint `707cde983ea20b776341304aaca3bc908315784e735488d30d6e7367f2b9e837` (628 entries; `.cache` 685,445,545 bytes; Advanced/App/Apps empty).
- Release manifest before deploy: deployed_sha `cc53e3ebc…`, version `2.58.371`, previous_sha `591674872…`, previous_version `2.58.370`, release_branch `release/2.58.371-r04`.
- Unit `admin_bot`: active/running, MainPID 2383512, NRestarts=0, ExecMainStatus=0, user adminbot, WorkingDirectory `/var/www/admin_bot`.
- Schema: SQLite `user_version=65`, `schema_migrations=54`, tables=171; constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`.
- Prompt: `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity={}`.
- SQLite key counts: `shop_orders=88`, `shop_votes=47`, `shop_vote_ballots=98`, `shop_vote_events=303`, `action_directives=67`, `obligation_effects=32`, `tg_chat_membership=88`.
- PostgreSQL 9-table counts and canonical-row SHA-256 unchanged pre→post:
  `bot_settings` 589 (`966fac57…`), `bot_roles` 4 (`7eb78b69…`), `bot_admins` 4 (`50e8a257…`),
  `chat_admins` 1 (`280ee070…`), `chat_links` 1 (`c6edb997…`), `personas` 2 (`755271db…`),
  `prompt_revisions` 246 (`d996e452…`), `prompt_activations` 248 (`684ba991…`), `chat_profiles` 4 (`0419c1b7…`).
  Full hashes in `pre_state.json` / `post_state.json`; `diff -u` → `STATE_IDENTICAL`.
- Disk: `/dev/vda1` 99G size, 36G used, 58G available (39%); free_bytes 62,029,426,688.
- Existing backup: `backups/local_database_current.db.zst`, verified=True, legacy_full_copies=0, format sqlite-zstd, size 2,586,167,460 B, uncompressed 14,374,391,808 B, user_version 65, sha256 `8bbce0a86a17f39f1edac1745edfaadd933352503b327ff6a7472f703a00fd58`, integrity_check ok, purposes `daily,deploy`. `backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes` → `created=False reused=True adopted=False reason=code_only_release_reused_verified_snapshot`; manifest `last_reused_at=2026-12-20T13:53:49.011919Z`.

## Deploy actions

1. Remote `git fetch --prune origin`; `origin/release/2.58.372-r04` fetched (`fc8139938…`); commit `5db1a45e` present; ancestry from `cc53e3eb` verified; rollback refs `cc53e3eb`, `591674872`, `b47fe8682`, `c90859206` present.
2. Checkout local branch `release/2.58.372-r04` at exact `5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a` (`--no-track`); HEAD/tree exact; tracked dirty=0; untracked top unchanged.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`:
   `deployed_sha=5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a`,
   `version=2.58.372`, `previous_sha=cc53e3ebc222a15c6c5569fbc3a1e846eef33450`,
   `previous_version=2.58.371`, `effect=deploy`,
   `release_branch=release/2.58.372-r04`,
   `deployed_at=2026-12-20T13:54:02.098341Z`, `schema=1`, `dirty_tracked=false`.
4. One `systemctl restart admin_bot` at 2026-12-20 13:54:08 UTC; new unit start 13:54:18 UTC.

## Health / unit / logs

- Unit after restart (final check 13:55:58 UTC): active/running, MainPID 2437581, NRestarts=0, ExecMainStatus=0, ExecMainStartTimestamp Sun 2026-12-20 13:54:18 UTC, user adminbot, WorkingDirectory `/var/www/admin_bot`; old PID 2383512 gone.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`, body `{"status":"ok","version":"2.58.372"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`, same body (SHA-256 `8061d552c9fb515d1dcb993cc71142e9f4eb14d94b28012dadbb8e3d8382906d`).
- Deployed git: HEAD `5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a`, tree `e79d7e8dd4db2410a2c218040a7dc3bc56df937e`, branch `release/2.58.372-r04`, tracked dirty=0.
- Old PID shutdown 13:54:08–18 UTC: graceful polling stop (`graceful=True`), summary drain, workers stopped, sqlite/pg closed, `bye`; systemd `Deactivated successfully`/`Stopped`. During shutdown finalization the OLD 2.58.371 PID emitted one `shop-vote lifecycle tick failed` warning/traceback (`sqlite3.ProgrammingError: Cannot operate on a closed database`) and one cancelled/closed in-flight `MemoryMaintenanceService._tick_experience_review` job error; process still exited cleanly. These are shutdown-window issues on the old PID, not present on the new PID.
- New PID logs 13:54:18–13:55:58 UTC: 337 lines; only error/traceback lines are the known pre-existing IBM QRNG `IbmError` stack at 13:54:37 (2 traceback lines + `TASK_FAILED ... IbmError`). No new non-IBM errors.
- Post preserved untracked: recursive 606 entries, hash `0b89e0337921411e3d94d9b37fc37db953ec079e2aeca043deca3d861b3796ec`; metadata hash `707cde98…`; top-level `.cache/ Advanced App Apps` unchanged.
- Post state (`post_state.json`) identical to pre (`STATE_IDENTICAL`): schema 65/56/55, `schema_migrations=54`, tables=171, prompt `1ade908a92cc`/seal `{}`, all SQLite key counts and all 9 PG table counts+SHA-256 unchanged.
- Rollback refs present: `cc53e3eb` (2.58.371), `591674872` (2.58.370), `b47fe8682` (2.58.369), `c90859206` (2.58.368).

## Public shell / static cache / assets / APIs

- Public `/web/`: HTTP 200, `Cache-Control: no-cache, no-store, must-revalidate`, CSP unchanged (`default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action 'self'`), `data-neural-ui` present, `data-boot-ghost` present, version `2.58.372` present, no `__APP_VERSION__` placeholders. Public shell body SHA-256 `9946a7c55c7fa423c5207ef0786cfe42e3795e4667b306b45c7afb4ff5367e96` equals local endpoint body; deployed `web/index.html` template SHA-256 `7fcbd9005cc7840ae4721fc1eeb34d0f2cd1f30c898679fb3eca50d4fb8239c4` (matches provenance). Public `/web/?h=…` also no-store.
- All 21 referenced versioned asset URLs in `/web/` use `?v=2.58.372&h=<sha12>`; all referenced JS/CSS fetched with exact `h` returned HTTP 200 `Cache-Control: public, max-age=31536000, immutable`; all served SHA-256 matched deployed local raw bytes (app.css matched rendered version-substituted bytes).
- **Key asset hashes match release provenance (`plans/features/r04-06/evidence/provenance/SHA256SUMS.txt`):**
  - `web/app.js` local+served `a3f6292f63ceaa2f7fad2ceda6d16eb844bf6d5702823a155bc3f53551b6cac9`, h `a3f6292f63ce`, 3,420,032 B
  - `web/index.html` local template `7fcbd9005cc7840ae4721fc1eeb34d0f2cd1f30c898679fb3eca50d4fb8239c4`; served rendered shell `9946a7c5…`
  - `web/static/app.css` local raw `4a5a76bde2c0db8fdcd9d6c515d9d9c71b1632cae1a17c9166ed7fbed7969901`; served rendered `254938387f3b308ef8d0ac01d03a13bc2825ef2a6af1972110924d4d83fdf149`, h `254938387f3b`, 598,630 B
  - `web/static/neural/neural-scene.js` `b1c05e04e63b2e20010d3b9c9c3cf7ea4ca25a1086ee5976abdf1aad2f3eed1e`, h `b1c05e04e63b`, 215,215 B
  - `web/static/neural/neural-console.js` `2eb9df8424f61ea35b2f6701439d323a840ce0bdabe0a6d9c7ef0aeee5d02a6e`, h `2eb9df8424f6`
  - `web/static/neural/neural-vendor.js` `a49dc0cda1033f560403765408e565acf69185085b1c3d4bff4332390d80b2ba`, h `a49dc0cda103`
  - `web/static/neural/neural.css` `4b218d49d1a8d5dbe18005e8d8a930ff366816ddf8edad6d5381776e0a57cf47`, h `4b218d49d1a8`
  - `web/static/neural/vendor/canvas-ui.js` `9cfcc7a8ab048d70d7ea6ff9cb3c2f76def060886845e76e77b2a6d3014bd782`, h `9cfcc7a8ab04`
  - `web/static/neural/vendor/ascii-rest.js` `10d712183cca175418cc48084338c09d88dd867d4295870747a34c111d8aa186`, h `10d712183cca`
  - `web/static/fonts/heartbeat-mono.woff2` `575713b20c1cb711ecdd18eca9799b1909bf07fd54f6125d4d5932481c391c04`, h `575713b20c1c`, 14,800 B, HTTP 200; Cache-Control `public, max-age=86400` (non-JS/CSS static asset contract), identity encoding
  - `neural-ascii.js` `e589089a…`; `boot-ghost.js` `6548e412…`; `boot-watchdog.js` `99fa6274…`; `neural-frame.js` `99fed383…`; `html2canvas.min.js` `e87e5507…`
- Backend product hashes match provenance: `web/api/routes.py` `a24b209f…`, `web/api/cognitive_map.py` `dc55726a…`, `services/database.py` `3a18fe03…`, `services/mca_random_source.py` `b4752ad1…`, `services/mca_exploration.py` `fd97b7ab…`, `services/status_service.py` `a7c96665…`, `config/settings.py` `ebbf1df7…`.
- Gzip negotiation active on all tested text key assets: `Content-Encoding: gzip`, `Vary: Accept-Encoding`; decoded SHA-256 equals identity bytes for every compressed asset; `heartbeat-mono.woff2` served identity (no gzip) and matches bytes.
- Plain `?v=2.58.372` and wrong `h=deadbeef0000` for app.css/neural.css/web app.js/boot-ghost.js: HTTP 200 with `Cache-Control: no-cache, no-store, must-revalidate`.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`: HTTP 401, `Cache-Control: no-store`, JSON body 30 B sha `ec2aaba1…`.
- No-effect-selector scan across 37 served text pages/assets (including shell, /web/shop, neural/vendor JS/CSS): zero matches for `nc-top-quality`, `neuralQualityOptions`, `Эффекты:`.

## Browser Use / disk cleanup / backup

- Browser Use as service user `adminbot` (HOME `/var/www/admin_bot`): `available=true`, `playwright_available=true`, capability `browser_use` declaration present, tool `browser` enabled, handler present; Chromium executable `/var/www/admin_bot/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome` present, 290,614,600 B. Capability/tool settings unchanged.
- `python manage.py disk audit` and `disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` (no-op); db_backup count=1 2,586,167,460 B; legacy_full_copies=0; `/dev/vda1` 36G/99G used, 58G free (39%). No destructive cleanup.
- Post `backup status --verify`: verified=True, format sqlite-zstd, size 2,586,167,460 B, user_version 65, purposes `daily,deploy`; manifest sha256 `8bbce0a8…`, integrity_check ok, roundtrip sha256 matched.

## Rollback readiness

- Code-only rollback to `cc53e3ebc222a15c6c5569fbc3a1e846eef33450` (2.58.371) is safe and ready: commit present, schema unchanged 65/56/55, no DB restore/migration needed; would require checkout + one controlled restart after quiesce. Not executed (deploy healthy).
- Earlier rollbacks to `591674872` (2.58.370), `b47fe8682` (2.58.369), `c90859206` (2.58.368) remain present with unchanged schema.
- Existing verified current snapshot remains single backup; no DB restore performed.

## Pending / deviations / gaps

- **Live Telegram / Telegram Web K Mini App and production QRNG/cognitive-map browser checks: NOT performed / PENDING** — intentionally left to the separate independent executor postdeploy; no live Telegram or production browser PASS claimed here.
- Old PID shutdown emitted two shutdown-window error/warning traces (`shop-vote lifecycle tick failed`/sqlite closed and one cancelled in-flight experience-review job); old PID still exited cleanly, new PID is clean apart from the known pre-existing IBM QRNG error.
- `heartbeat-mono.woff2` uses the existing non-JS/CSS static `max-age=86400` contract (200, correct provenance hash, identity encoding); all referenced versioned JS/CSS URLs are immutable.
- No product edits, no workflow DB edits, no force-push, no DB restore, no untracked cleanup, no new secrets/dependencies/schema changes.
- Raw artifacts in this directory: `pre_git_service.txt`, `pre_state.json`, `pre_backup.txt`, `deploy_checkout.txt`, `deploy_manifest_write.txt`, `deploy_restart.txt`, `post_state.json`, `post_git_logs.txt`, `post_web_verify.json`, `verify_script_used.py`, `browser_use_check.json`, `post_disk_backup.txt`, `final_checks.txt`.
