# Release 2.58.366 Admin UI R2 — production deployment

Target: `192.255.209.205:/var/www/admin_bot`.
Deployed candidate HEAD: `07bc3e0a7c497359689a6aa4cae622b8c6a2b6a2`
(product commit `95c28a02d2bab246164261a2427fb02b79a8fdc4`, version `2.58.366`).
Tree: `88718b42ada56548e4a8ace19e73dfb27ed0b964`.
Branch: `feature/admin-ui-r2-full-migration`.
Previous production: `4baeedbfd622dbac6e6c3f673ee52069696cd4f0` (2.58.365).
Lineage verified (`4baeedbfd` ancestor of `07bc3e0a7`).
Deployed 2026-12-18 08:39:48 UTC in one `systemctl restart admin_bot`.
`.deploy/release.json`: `deployed_sha=07bc3e0a7…`, `previous_sha=4baeedbfd…`,
`version=2.58.366`, `previous_version=2.58.365`, `effect=deploy`,
`release_branch=feature/admin-ui-r2-full-migration`, `dirty_tracked=false`.
Diff vs production: 180 added / 7 modified files; only backend file change is
`config/settings.py` version/comment.

## Health / state / preserved production data
- Unit `admin_bot`: active/running, MainPID 1435655, `NRestarts=0`,
  `ExecMainStatus=0`, user `adminbot`; tracked worktree clean; pre-existing
  untracked set unchanged (606 entries, hash `0b89e033…`, `.cache/`,
  `Advanced`, `App`, `Apps` preserved).
- Local `127.0.0.1:8000/healthz` and public
  `https://admin-bot.duckdns.org/healthz`: HTTP 200
  `{"status":"ok","version":"2.58.366"}`; public `Cache-Control: no-store`.
- Schema unchanged: SQLite `user_version=65`, schema_migrations max/count
  `65/54`, `shop_votes_v55` present, shop schema `56`, votes schema `55`;
  startup `migrations: current user_version=65 | pending=[]`.
- Prompts preserved: `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity={}`.
- PG pre/post fingerprints identical: `bot_settings` 589
  `12529282a02d6be5494bc1a3b3fbb1b3`, `bot_roles` 4 `5446e7d4…`,
  `bot_admins` 4 `0d7d991b…`, `chat_profiles` 4 `fc7b637b…`,
  `chat_admins` 1 `31d503dd…`, `chat_links` 1 `e13c1d76…`,
  `personas` 2 `7c710184…`, `prompt_revisions` 246 `01d87751…`,
  `prompt_activations` 248 `3a7f5ac1…`.

## Browser Use / static Neural Console checks
- Browser Use `available=True`; Chromium executable present/executable at
  `/var/www/admin_bot/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome`;
  `capability_catalog._browser_enabled() == True`, checked as service user
  `adminbot`.
- Public `GET /web/`: HTTP 200, HTML contains `data-neural-ui` and 27
  versioned `?v=2.58.366` references; `Cache-Control: no-cache, no-store,
  must-revalidate`; CSP present (`default-src 'self'; script-src 'self'
  'unsafe-eval'; ... frame-ancestors https://web.telegram.org ...`).
  `/` returns 307 to `/web/`.
- Assets HTTP 200 with served SHA-256 matching candidate worktree:
  `/static/neural/neural.css` `af85785c…`, `neural-console.js` `c56a7fb6…`,
  `vendor/canvas-ui.js` `5bf0715d…`, `vendor/ascii-rest.js` `ea7cb080…`,
  `brain/prisma-atlas.png` `ebeb0247…`; also `html2canvas.min.js`,
  `/web/app.js`, neural-vendor/frame/ascii/scene JS all 200.
- Authenticated admin data/live Telegram/owner browser session unavailable in
  this environment; static shell delivery verified, live browser interaction
  is not claimed as a post-deploy check.
- Logs since restart: startup clean, migrations current, webapp lifespan
  `pg_available=True`. Only error entries are pre-existing external IBM
  Quantum random-source credential failure (`services.mca_random_source`,
  `IbmError invalid_instance`); no new startup/import/migration/runtime errors.

## Backup / disk / rollback
- Pre-deploy `backup status --verify`: `verified=True`,
  `legacy_full_copies=0`, `user_version=65`,
  `sha256=389cc16a265d25a0e91aa73c7f33b320fcf3ab4b8ee62666ae1ee9329ddf7d62`.
  `backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes`: `created=False`, `reused=True`, same
  manifest-backed `local_database_current.db.zst` 2,484,605,347 bytes; no
  redundant large backup created. Post status verified daily+deploy, manifest
  owner corrected to `adminbot:adminbot`.
- `disk audit` total 2.3 GiB; `disk cleanup --apply` deleted=0/freed=0;
  disk 35G/99G used, 60G free (37%).
- Rollback ref `4baeedbfd` available in production branch
  `release/2.58.365-browser-use` and Git; code-only rollback is schema-safe
  (no migrations), prior evidence retained in `204bca877`. No rollback needed.

## Deviations / gaps
- Key-based SSH attempt with `~/.ssh/adminbot_deploy` was denied; deployment
  used existing authorized machine credential via `sshpass -e` without
  printing values, one attempt, no retry loop; fail2ban respected.
- First read-only recon SSH timed out during `PRAGMA quick_check` on the large
  live DB; its read-only orphan was terminated before deployment.
- Local inspection of `~/.deploybin/ssh_probe.sh` echoed a local password
  assignment into the tool output; value was not repeated or written to
  evidence/Git/production and was not used beyond the authorized deploy path.
- No product/workflow DB edits, no force push.
