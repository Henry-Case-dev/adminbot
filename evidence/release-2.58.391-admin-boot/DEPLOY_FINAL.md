# Release 2.58.391 — P0-2 stable admin boot: production deployment and verification

**Task:** `P0-ADMIN-BOOT-2026-12-25` (P0; owner input §12, §14 scenario 10).
**Target:** `192.255.209.205:/var/www/admin_bot`, unit `admin_bot`.
**Deployed commit HEAD:** `9d97e95463c8d84a08b027d1327f9040f0bab5e0`
(tree `24bd3b065e11c9ea4108de6eeedeebf4b6a249ce`), branch
`release/2.58.391-admin-boot`; pushed to `origin` at this exact SHA before
deploy.
**Deployed product/test candidate:** `c77da96fcb1504278c37b0b88e5086b40494bd10`
(approved, unchanged). Deployment HEAD = candidate + release metadata/evidence
commit `68f020f04` + provenance-hash correction commit `9d97e9546` (no restart
was performed on `68f020f04`).
**Independent review:** READY_TO_SHIP,
`evidence/review-source-inputs-p0-admin-boot-2026-12-25/REVIEW_VERDICT.md`
(copied here as `REVIEW_VERDICT.md`); visual_review passed for scope `admin-ui`.
**Previous production / rollback target:** 2.58.390 product
`bad649365e67471ae4e5c03080ac1e919cf7257b` (tree
`5ddafa396e4a4a67c1045a4f7dbeabbf5d8967f7`, branch `release/2.58.390-final`).
**Deployed at:** 2026-12-25T07:44:42Z; healthy at 2026-12-25T07:44:53Z.

## Pre-deploy state (2026-12-25T07:39–07:44Z)

- Host HEAD `bad649365e67471ae4e5c03080ac1e919cf7257b`, tree
  `5ddafa396e4a4a67c1045a4f7dbeabbf5d8967f7`, branch
  `release/2.58.390-final`; APP_VERSION `2.58.390`; tracked tree clean;
  untracked pre-existing paths `.cache/`, `Advanced`, `App`, `Apps` preserved.
- Manifest before deploy: deployed_sha `bad649365e`, version `2.58.390`,
  release_branch `release/2.58.390-final`.
- Service `active`/`running`, MainPID `426118`, NRestarts `0`, ExecMainStatus
  `0`; local and public `/healthz` HTTP 200
  `{"status":"ok","version":"2.58.390"}`.
- Disk `/dev/vda1`: 99G total, 38G used, **56G free (41%)**.
- Backup status `--verify --json`: `current_verified=true`,
  `verify_error=""`; verified code-only-compatible v68 snapshot
  `backups/local_database_current.db.zst` (created 2026-12-25T02:27:35Z,
  sha256 `01470d5d763bd6d34b9287d2efc0e5e15128cdd09651c53ceb3ebd7d93664509`,
  integrity_check ok, roundtrip sha256 matched, source user_version 68).
- `backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes` → `created=False reused=True` rc 0
  (reason `code_only_release_reused_verified_snapshot`); no new deploy copy.

## Deployment actions

1. `git fetch origin`; `git checkout -B release/2.58.391-admin-boot
   9d97e95463c8d84a08b027d1327f9040f0bab5e0`; exact HEAD/tree confirmed;
   tracked dirty 0; all 13 product/test/version blobs matched `PROVENANCE.md`.
2. `venv/bin/python tools/release_manifest.py` at 2026-12-25T07:44:30Z wrote
   `.deploy/release.json`:
   `deployed_sha=9d97e95463c8d84a08b027d1327f9040f0bab5e0`, `version=2.58.391`,
   `previous_sha=bad649365e67471ae4e5c03080ac1e919cf7257b`, `previous_version=2.58.390`,
   `release_branch=release/2.58.391-admin-boot`, `dirty_tracked=false`.
3. Exactly one `systemctl restart admin_bot` at 2026-12-25T07:44:42Z,
   `RESTART_RC=0`. Readiness confirmed after 11 s at 07:44:53Z.

## Post-deploy verification (2026-12-25T07:44:53–07:46:10Z)

| Check | Result |
|---|---|
| Host HEAD / tree / branch | `9d97e95463c8d84a08b027d1327f9040f0bab5e0` / `24bd3b065e11c9ea4108de6eeedeebf4b6a249ce` / `release/2.58.391-admin-boot` |
| Host APP_VERSION / tracked dirty | `2.58.391` / `0` tracked |
| Unit | `active`/`running`, MainPID `525120`, NRestarts `0`, ExecMainStatus `0` |
| Local `/healthz` | HTTP 200, `cache-control: no-store`, `{"status":"ok","version":"2.58.391"}` |
| Public `https://admin-bot.duckdns.org/healthz` | HTTP 200, same JSON |
| `/api/health` (no auth) | HTTP 200 `{"status":"ok"}` |
| `/api/status`, `/api/access/chats`, `/api/me` (no auth) | HTTP 401 `{"detail":"missing init data"}` — routes mounted, auth/RBAC intact |
| Served `/static/boot-watchdog.js?v=2.58.391` | HTTP 200; sha256 `d9d8201d16d992eac4832fef6b0b34bab513a5c8f6a53bcecdd228dedeac9406` == deployed file; contains `__adminbotBootRetry`/`__adminbotBootStage` |
| SQLite schema after boot | `user_version=68`, 181 tables (unchanged, no migration) |
| Startup journal | New PID 525120: `Bot started, listening for messages...` (07:45:48Z), `[webapp] lifespan started \| pg_available=True` (07:45:48Z); `journalctl -p err..crit` since restart = **0** entries |
| Old-PID shutdown note | 07:45:36Z tracebacks belong to outgoing PID 426118 during graceful restart; no errors from new PID |
| `manage.py disk audit` | db_backup 1 × 2.6 GiB, facts_export 1 × 13.6 MiB, jsonl 5 × 31.8 KiB, other 22 × 263 KiB; total 2.7 GiB; forecast 2.9 GiB/30d |
| `manage.py disk cleanup --apply` | `deleted=0 bytes_freed=0 skipped=0 errors=0` |
| Disk after deploy | 99G total, 38G used, **56G free (41%)** |
| Backup after deploy | `current_verified=true`, `verify_error=""`; verified v68 snapshot reused |

## Rollback (prepared, NOT executed)

Code-only rollback to production 2.58.390
`bad649365e67471ae4e5c03080ac1e919cf7257b`, branch
`release/2.58.390-final`, schema unchanged v68, data preserved:

```
cd /var/www/admin_bot
git checkout -B release/2.58.390-final bad649365e67471ae4e5c03080ac1e919cf7257b
venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

Verified v68 snapshot `backups/local_database_current.db.zst` remains
available for full restore if ever needed.

## Honest limitations

- Deployment verification covers exact identity, service health, version,
  served changed static asset, auth route sanity, schema preservation, backup
  verification and disk hygiene. No DDL or settings changes occurred.
- Real Android Telegram Mini App, live mobile network and production reverse
  proxy behavior were **not** verified; rendered-UI and boot-hang checks were
  performed locally with Playwright route-stubs/simulation as recorded in the
  independent review. Full live product acceptance on Android is not claimed.
- No live Telegram, paid provider or real Stars checks were involved.
- P0-1/P0-3 work was not included; only the approved P0-2 candidate was
  deployed.
