# Release 2.58.365 Browser Use — production deployment

Target: `192.255.209.205:/var/www/admin_bot`.
Deployed candidate: `4baeedbfd622dbac6e6c3f673ee52069696cd4f0`
(product `8deef368a85c8adb60b9ef264698cf2a9e3642ae`), tree
`054141cc2b412de17b175f6b42dd5a79798b9cf4`.
Branch: `release/2.58.365-browser-use`. Previous production:
`e3ec7c4a1cc47c48b44fda8febbbdf1c1c606484` (2.58.364); ancestry verified.
Deployed 2026-12-18 03:12:12 UTC in one restart.

## Browser Use dependencies / engine
- Playwright 1.62.0 already in `/var/www/admin_bot/venv`; installed Chromium
  OS deps (`playwright install-deps chromium` rc=0) and Chromium engine as
  `adminbot` (`/var/www/admin_bot/venv/bin/playwright install chromium` rc=0).
- Engine Chromium/Headless Shell 151.0.7922.34 (`chromium-1234`,
  `chromium_headless_shell-1234`), cache `/var/www/admin_bot/.cache/ms-playwright`
  (656 MB, owner `adminbot`), executable
  `/var/www/admin_bot/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome`.
- Service-user smoke as `adminbot` (`HOME=/var/www/admin_bot`): headless launch
  succeeded, `page.title()=="smoke-ok"`, version 151.0.7922.34, no root/owner/
  Telegram profile used.
- Deployed app service user: `services.browser_use.available() == True`,
  `find_chromium_executable()` equals installed path, `browser` capability
  declaration present and enabled.

## Health / preserved state
- Unit `admin_bot` active/running, `NRestarts=0`, `ExecMainStatus=0`,
  MainPID 1312651, user `adminbot`; local and public `/healthz` HTTP 200
  `{"status":"ok","version":"2.58.365"}`; effective APP_VERSION 2.58.365.
- Schema unchanged: SQLite user_version 65, shop 56, votes 55; no migrations.
- `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity={}`.
- PG pre/post fingerprints identical: bot_settings 589 rows hash
  `895fa86dd79852f3d42744e3`, prompt settings 29 rows hash
  `02b310269544243bee5d5a63`, chat_profiles 4 hash
  `65ecc269548ff10fd7483845`; personas/admins/roles unchanged.
- Transfer bundle sha256 `0fd70a12…352c`, verified and removed; tracked tree
  clean; pre-existing untracked set unchanged.

## Backup / disk / rollback
- Pre-deploy SQLite online snapshot created and verified; post-deploy mandatory
  disk audit/cleanup removed redundant old pre-deploy copy (deleted=1,
  bytes_freed=13,640,617,984) after current manifest-backed snapshot;
  `backups/local_database_current.db.zst` 2,484,605,347 B retained, disk
  34G/99G used, 60G free (37%).
- Code-only rollback safe to `e3ec7c4a1` (2.58.364, branch
  `fix/2.58.364-release`) present on host; no DB restore/migration needed.

## Gaps / deviations
- Live Telegram acceptance not executed: gateway status `endpoint_stale` /
  `network_unavailable` (no authorized runner/profile in environment);
  virtual `send_media` path and capability probe/import verified.
- Journal since restart only pre-existing external QRNG IBM error; no new
  startup/import/runtime errors.
- `install-deps` triggered needrestart; two existing liquidsoap services
  restarted and verified active; admin_bot unaffected.
- One early local inspection command echoed deploy-credentials password lines
  into the DevOps subagent tool output; values were not written to
  evidence/Git/chat, not repeated, and no external system received them beyond
  the configured model context.
