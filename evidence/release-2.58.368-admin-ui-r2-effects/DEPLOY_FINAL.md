# Release 2.58.368 Admin UI R2 Effects/ASCII — production deployment and verification

Task: `ADMIN-UI-R2-CORRECTIVE-02`.
Target: `192.255.209.205:/var/www/admin_bot`.
Deployed candidate HEAD: `c908592066de96800288947552d0ad5fdc09914e`
(tree `2fd591348f95bbe4def80d695b17fb070f992285`).
Product commit: `6496f2d395cdb02e11ceac831585c8710b71c6bb`
(tree `43fe1639cd4ac595463d932bb84dda156610b0a4`), version `2.58.368`.
Branch: `feature/admin-ui-r2-corrective-02`.
Previous production / rollback target: `aa7d4382b5bab85f592ffa55b184b79b2037c8b6` (2.58.367).
Deployed 2026-12-19 20:59:01 UTC, one controlled restart; ancestry verified.
`.deploy/release.json`: deployed_sha c90859206…, previous_sha aa7d4382b…,
version 2.58.368, previous_version 2.58.367, effect deploy,
release_branch feature/admin-ui-r2-corrective-02, dirty_tracked=false.

## Health / unit / state
- Unit `admin_bot`: active/running, MainPID 2114890, NRestarts=0,
  ExecMainStatus=0, user adminbot; health ready 20:59:14 UTC.
- Local and public `https://admin-bot.duckdns.org/healthz`: HTTP 200
  `{"status":"ok","version":"2.58.368"}`, Cache-Control no-store.
- Schema unchanged: SQLite user_version 65, schema_migrations 54/65,
  SHOP_SCHEMA_VERSION 56, SHOP_VOTES_SCHEMA_VERSION 55; tables 170;
  key counts unchanged (shop_orders 88, shop_votes 47, ballots 98,
  action_directives 67, obligation_effects 32, tg_chat_membership 88).
- Prompts preserved: FACTORY_SET_SHA256_12=1ade908a92cc, match true, seal {}.
- PG pre/post fingerprints identical for all 9 tables (bot_settings 589,
  bot_roles 4, bot_admins 4, chat_admins 1, chat_links 1, personas 2,
  prompt_revisions 246, prompt_activations 248, chat_profiles 4).
- Tracked tree clean; pre-existing untracked set unchanged (606 entries,
  hash `0b89e033…`, .cache/Advanced/App/Apps preserved).
- Logs: new PID clean except known pre-existing IBM QRNG IbmError; old PID
  graceful-shutdown CancelledError job entries only; no new non-IBM errors.

## Browser Use / static shell / cache / assets
- Browser Use service user: available=true, capability present, tool enabled;
  Chromium executable `.cache/ms-playwright/chromium-1234/chrome-linux64/chrome`
  present (290,614,600 B).
- Public `/web/`: HTTP 200, data-neural-ui, data-boot-ghost, CSP, 18
  versioned/hashed local assets `?v=2.58.368&h=<sha12>`. `/web/`,
  `/web/?h=…`, `/web/shop.html`, `/web/shop.html?h=…`, `/web/shop` all 200
  and `no-cache, no-store, must-revalidate` (rendered /web/shop has CSP/no-store;
  direct raw shop.html template without CSP is unchanged route behavior).
- `/api/status`, `/api/status/summary`, `/api/shop/catalog`: HTTP 401 no-store.
- Exact `?h=` JS/CSS: 200 `public, max-age=31536000, immutable`; plain/wrong h:
  no-store.
- Served SHA-256 matched candidate and deployed remote for boot-ghost.js,
  boot-watchdog.js, neural.css/js/console/scene/vendor/ascii/frame,
  canvas-ui.js, ascii-rest.js, html2canvas.min.js, brain atlas/static ?v=8,
  app.js; rendered /static/app.css hash matches h `cce8c39d1e68`.
- Caddy gzip negotiation active (`Content-Encoding: gzip`, Vary Accept-Encoding),
  decoded SHA-256 equals identity bytes.
- No-selector scan across 24 served text assets/pages: zero occurrences of
  `nc-top-quality`, `neuralQualityOptions`, `Эффекты:`; served /web includes
  data-boot-ghost, boot-ghost.js, heartbeat/uptime-bar/gauge recipes.
- Static shell accessible unauthenticated. No authenticated owner/Telegram
  session was available/claimed.

## Live Telegram / Mini App status
- Live authenticated Mini App smoke NOT performed: local `gateway_cli --mode
  local status` reports network_unavailable/endpoint_stale (no listener);
  production `adminbot-e2e-gateway.service` inactive/dead disabled and
  `/run/adminbot-e2e/gateway.sock` absent. Honest gap recorded; no profile
  reset/copy, sessions not attempted/printed, no fake live PASS.
- `A-PROD` production identity/deployment/cache/static checks verified; live
  authenticated client part of `ASCII-13` remains unverified due unavailable
  client session (documented gap, not claimed as PASS).

## Backup / disk / rollback
- Pre-deploy backup ensure code-only reuse (`created=false,reused=true`);
  verified snapshot backups/local_database_current.db.zst 2,535,248,834 B
  sha256 `15c3ea34…` user_version 65. Post status verified=True,
  legacy_full_copies=0, purposes daily+deploy.
- Mandatory disk audit + cleanup --apply: deleted=0 freed=0 errors=0;
  disk 36G/99G used, 59G free (38%).
- Code-only rollback to `aa7d4382b` (2.58.367) safe; rollback ref present on
  production; not executed.

## Deviations / notes
- First ancestry check before bundle fetch failed due missing c908 commit
  object; none changed; bundle fetched, ancestry verified, then checkout.
- No DB migrations/schema changes, no new dependencies/secrets, no product or
  workflow DB edits, no force push.
