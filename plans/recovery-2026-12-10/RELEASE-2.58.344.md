# Release 2.58.344 — deployment record

Date: 2026-12-11
Candidate: `c8465e442149cbce4c296f84bbc2d05045f873b5`
Base/rollback: `73c812605d99246a2c3ef9b5dc43e8ba5122577a` (2.58.343)

## What changed

- Trustworthy lease identity in `services/shop_execution.py`: Linux start identity from
  `/proc/<pid>/stat` field 22 (`starttime` ticks), zombie rejected, legacy
  `create_time` leases still readable. A live holder can no longer be mistaken for
  dead (job theft), and the test no longer overwrites `started`.
- `DatabaseService.initialize()` closes the previous connection before reopening
  (removes aiosqlite connection/thread leaks on re-init).
- Test-only virtual shop acceptance matrix/evidence and review fixes (no product
  behavior beyond the two items above).
- No new DDL: `PRAGMA user_version=63`, shop schema 54.
- Rollback: code-only to `73c812605`; data/schema unchanged.

## Deployment

- Production `192.255.209.205`, `/var/www/admin_bot`, branch
  `release/2.58.344-combined`.
- Thin Git bundle `73c812605..c8465e442`, fetched and fast-forwarded; exact SHA
  verified on the VPS.
- `systemctl restart admin_bot`: active, `NRestarts=0`.
- `/healthz` local and external: HTTP 200 `2.58.344`.
- Disk 63G used / 31G free (67%).

## Acceptance evidence

- Focused review re-run: 56 acceptance, 33 UI backend, 736/1616 shop, 2 JS;
  evidence bound to `5f4dc044c`/`98c84cc92`.
- Independent shop acceptance re-review: Approved for READY_TO_SHIP (controlled),
  live Telegram/TMA/Stars/L1/image/profile gaps remain explicit.
- Version contract + release manifest: 20 passed; `APP_VERSION=2.58.344`.

## Remaining gaps

Live Telegram/official client, real Stars, TMA auth/render, real L1/Writer, real
image generator/avatar profile, and real moderation quorum are still not run.
These require the external test environment; they do not invalidate 2.58.344.
