# Release 2.58.367 Admin UI R2 Corrective — production deployment and verification

Target: `192.255.209.205:/var/www/admin_bot`.
Deployed candidate HEAD: `aa7d4382b5bab85f592ffa55b184b79b2037c8b6`
(tree `2f210c2d56f4717ef895359aee2c14aaa42c48fa`).
Product/release-metadata commit: `2995795fe6a76ac010ea2d7e984b792b87b58d04`
(tree `903b6adf4983ebd689662ea33aa15da5c06a1c93`), version `2.58.367`.
Branch: `feature/admin-ui-r2-corrective-01`.
Previous production / rollback target: `07bc3e0a7c497359689a6aa4cae622b8c6a2b6a2` (2.58.366).
Lineage verified; deployed 2026-12-18 21:53:39 UTC in one restart.
`.deploy/release.json`: deployed_sha aa7d4382b…, previous_sha 07bc3e0a7…,
version 2.58.367, previous_version 2.58.366, effect deploy,
release_branch feature/admin-ui-r2-corrective-01, dirty_tracked false.

## Health / preserved state
- Unit `admin_bot`: active/running, MainPID 1684928, NRestarts=0,
  ExecMainStatus=0, user adminbot; tracked tree clean; pre-existing untracked
  set unchanged (606 entries, hash `0b89e033…`, preserved).
- Local and public `https://admin-bot.duckdns.org/healthz`: HTTP 200
  `{"status":"ok","version":"2.58.367"}`; public Cache-Control no-store.
- Schema unchanged: SQLite user_version 65, schema_migrations 65/54,
  shop_votes_v55/image_credits_v56 present; startup migrations pending=[].
- Prompts preserved: FACTORY_SET_SHA256_12=1ade908a92cc, seal_integrity={}.
- PG fingerprints pre/post preserved for bot_settings (589,
  `12529282…`), bot_roles, bot_admins, chat_admins, chat_links, personas,
  prompt_revisions, prompt_activations. `chat_profiles` row count 4; hash
  changed only because live LoreWorker updated chat -1002661910336 at
  21:52:25Z before restart/manifest (not deploy-caused).
- Browser Use: available=True, capability enabled, Chromium executable
  present/executable at `.cache/ms-playwright/chromium-1234/chrome-linux64/chrome`.
- Logs: startup clean (pg_available=True, polling active); only known
  pre-existing IBM QRNG invalid_instance errors. Old PID shutdown log showed
  one LoreWorker.tick CancelledError from graceful stop.

## Static shell / caching / assets
- Public `/web/` HTTP 200: `data-neural-ui`, 17 fingerprinted local assets
  `?v=2.58.367&h=<sha12>`, CSP present, Cache-Control
  `no-cache, no-store, must-revalidate`.
- `/web/`, `/web/?h=deadbeefcafe`, `/web/shop.html`, `/web/shop.html?h=deadbeefcafe`,
  `/web/shop`: HTTP 200 and no-store.
- `/api/status`, `/api/status/summary`, `/api/shop/catalog`: HTTP 401 and
  Cache-Control no-store.
- Exact fingerprinted CSS/JS with matching `?h=` served
  `public, max-age=31536000, immutable`; wrong/absent `h` served no-store.
- Served SHA-256 matched deployed candidate for checked neural assets
  (neural.css/js, console, scene, vendor, ascii, frame, canvas-ui.js,
  ascii-rest.js, html2canvas.min.js, brain/prisma-atlas.png, prisma-static.png,
  /web/app.js) and substituted /static/app.css.
- Caddy gzip negotiation verified (`Content-Encoding: gzip`,
  `Vary: Accept-Encoding`); identity bytes/hashes match. No proxy/header
  discrepancy found.
- Auth gap: static shell accessible; no authenticated admin/live
  Telegram/owner browser session was assumed/tested, so authenticated live UI
  is not claimed as post-deploy verified.

## Backup / disk / rollback
- Pre-deploy backup ensure (code-only, old schema compatible):
  created=False, reused=True; existing verified snapshot
  local_database_current.db.zst `389cc16a…` 2,484,605,347 B user_version 65.
  Post-deploy backup status verified=True, legacy_full_copies=0.
- Mandatory disk audit + cleanup --apply: deleted=0 freed=0 errors=0;
  disk 35G/99G used, 59G free (38%); snapshot/manifest intact.
- Code-only rollback to `07bc3e0a7` (2.58.366) is schema-safe; rollback ref
  present in production branch `feature/admin-ui-r2-full-migration` and
  origin. No rollback executed.

## Deviations
- Key-based SSH with ~/.ssh/adminbot_deploy denied; used authorized existing
  machine credential via provided deploy wrappers without printing values,
  fail2ban respected.
- Initial SCP timed out partway (24,023,040/41,596,103 B); remainder appended
  over SSH and full bundle SHA-256 verified before fetch.
- First health probe 6s after restart hit connection refused while startup
  completed (~11s); subsequent local/public checks passed.
- No DB migrations, no product/workflow DB edits, no force push.
