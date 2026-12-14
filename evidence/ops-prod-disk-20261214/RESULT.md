# OPS-PROD-DISK-CLEANUP-20261214-01 — production disk cleanup

Date: 2026-12-14 UTC. Target: VPS `192.255.209.205` (`vanilla-dream-vps`),
`/var/www/admin_bot`. Authorized urgent operational lane (owner directive
2026-12-14 §14).

## Result

- **Before:** `/dev/vda1` 99G size, 79G used, 16G avail, **84%**. `df -P`:
  `103083636` KiB total, `81912740` KiB used, `15911944` KiB avail.
- **After:** 99G size, 61G used, 34G avail, **65%**. `df -P`:
  `103083636` KiB total, `63061452` KiB used, `34763232` KiB avail.
- **Freed:** 18,851,288 KiB = **17.98 GiB**; availability more than doubled.
- **Metric difference (UI 98.3 GB / 78.1 GB / 84%):** not a bug. Total/used
  match `df -P` exactly in GiB (98.31 GiB total, 78.10 GiB used). ext4 reserves
  ~5% (~5 GiB) excluded from `Available`, so `used/(used+avail)` = 84%
  (`df` capacity), whereas `used/total` = 79.4%. No product metric code changed.

## Before — main consumers

- `/var/www/admin_bot`: 59G
  - live `local_database.db` 12,454,608,896 B + WAL 35,897,592 B (WAL/SHM untouched)
  - `backups/` 33G: daily `local_database_20261214.db` 11.4G;
    `pre_deploy_2.58.348_...db` 11.7G; `pre_deploy_2.58.346_...db` 11.8G
  - root `pre_migration_20261214_181920.db` 11.7G (outside `backups/` and CLI audit)
- `/tmp`: 7.1G — stale test/candidate copies left on prod:
  `/tmp/vsem-exec-030696f` 2.5G, `/tmp/vsem-exec-2.58.345` 955M,
  `/tmp/vsem-p3-fixed` 1.1G, `/tmp/opencode` 2.5G (two clean 1.1G candidate
  worktree copies + 223M unban copy).
- `/var/log`: 1.1G (journald 501.8M under configured 7d/500M cap; rsyslog
  `syslog`/`auth.log` rotation weekly rotate 4).
- `/var/lib/containerd` 1.4G; Docker: 4 images/4 containers/1 volume all
  active, `docker system df` reclaimable **0B** (not touched).
- `/opt` 1.1G (`adminbot-e2e` Playwright 916M test infra kept), `/srv` 915M
  (radio service kept), `/usr` 3.2G OS.

## Cleaned / rotated

- Moved `pre_migration_20261214_181920.db` (user_version 63, 482 schema
  objects) from checkout root into canonical `backups/` (bytes preserved).
- Removed oldest rollback copy per unified keep=2 policy:
  `backups/pre_deploy_2.58.346_20261213T024223Z.db` 11,819,749,376 B plus its
  `-wal`/`-shm` sidecars (newest two rollback copies kept: pre-migration
  20261214 18:26 and pre-deploy 2.58.348 18:12; daily kept).
- Removed stale checkout-root orphan sidecars/journals (no matching `.db`):
  `predeploy-258181.db-{wal,shm}`, `predeploy-258182.db-{wal,shm}`,
  `pre_migration_20261201_214957.db-journal`.
- Removed heavy `/tmp` candidate/test copies (kept small evidence/logs/reports):
  vsem `candidate`/`candidate.tar`/`pw-browsers`/work dirs (~4.4G); clean
  `/tmp/opencode/reverse-render-347` clone; clean registered worktree
  `/tmp/opencode/owner-ban-347-r2` via `git worktree remove`;
  `unban-347/{base,cand,*.tar.gz}`; `reverse-render-347-work`; generated diff.
  `/tmp` 7.1G → 266M.
- Removed runbook-listed stale `/root/deploy-258154..258180`, `/root/vmq*`
  (Nov 14–16 tails, ~1.4M).
- `apt-get clean`: `/var/cache/apt/archives` 92M → 24K.
- Existing retention commands run on prod: `manage.py disk audit`,
  `disk cleanup` dry-run (`candidates=0`) and `--apply` (`deleted=0,
  bytes_freed=0`); no fail-closed abort, fresh valid daily backup present.
  Production still runs pre-fix code, so its audit classifies
  `pre_migration_*` as `other`; after pending deploy it becomes `deploy_backup`.

## Preserved / verified

- Live DB untouched: `local_database.db` + `-wal` + `-shm`; `PRAGMA
  user_version=64`; `PRAGMA quick_check(1)=ok`; live table counts before/after
  readable (`smart_messages` 2,160,146→2,160,147; `task_jobs`
  147,855→147,857; `mca_events` 1,085,728→1,085,740; `mca_bot_outputs` 2764).
- Restore set retained (all readable, `user_version=63`, 482 schema objects):
  - `backups/local_database_20261214.db` 11,439,009,792 B (daily)
  - `backups/pre_deploy_2.58.348_20261214T180545Z.db` 11,747,778,560 B
  - `backups/pre_migration_20261214_181920.db` 11,694,288,896 B
  - `facts_20261214.txt`, `dossier_jobs/`, config preflight/rollback dirs
  - message history, media, memory/vector storage, PG volume and active
    Docker volumes untouched; `.env`/config untouched.
- Service: `admin_bot` **active**, MainPID 3894625, `NRestarts=0`, unchanged
  start 18:19:15 UTC; `/healthz` 200 `{"status":"ok","version":"2.58.348"}`;
  `/api/health` 200 `{"status":"ok"}`. Containers stay healthy
  (`adminbot-postgres`, `telegram-bot-api`, `cobalt`, `bgutil-pot`).
  Inode use 4%, no stray test/opencode processes left.
- Production checkout identity unchanged: HEAD
  `1fa059a40d4d141e78821edc6cba1ba034c58bac`, branch
  `release/2.58.348-lp-fixes`, version `2.58.348`; pre-existing untracked
  `.cache/`, `Advanced`, `App`, `Apps` left as-is.

## Root cause and code fix (branch `ops/prod-disk-cleanup-2026-12-14`)

1. **Runtime migration backup was outside canonical backup lifecycle.**
   `services/memory_backup.migration_backup()` defaulted to `db_path.parent`
   (`/var/www/admin_bot`), not `backups/`; `disk audit/cleanup` scans only the
   canonical backup dir, and `plan_cleanup` had no migration pool. On this DDL
   release (v64) backup-guard created a fourth full ~11.7G copy beside daily +
   2 deploy copies, while `pre_migration` stayed outside `disk cleanup` keep=2.
   **Fix:** `pre_migration` joins the deploy rollback pool keep=2
   (`DEPLOY_BACKUP_PATTERNS`), live DB migration backups default to the
   canonical backup dir (`resolve_backup_dir`), and `migration_backup`
   immediately enforces `prune_deploy_backups(keep=2)`; sidecars dropped with
   migration copies. Docs updated: `docs/runbook-disk-retention.md`,
   `docs/deploy-disk-retention-t4506.md`. Tests added/updated in
   `tests/test_disk_retention_deploy_backups.py`, `tests/test_memory_backup.py`.
2. **Operational accumulation:** heavy candidate/test copies under `/tmp`
   (~6.8G) created during prior VPS test runs were outside every retention
   pattern. Confirmed stale copies removed now; runbook records that such runs
   must not persist on production. Remaining `/var/log` 1.1G is not primary;
   journald retention config is active (7d/500M) and rsyslog rotation intact.
3. **Pending deploy:** code fix is committed/pushed on
   `ops/prod-disk-cleanup-2026-12-14`; production checkout was intentionally
   left at reviewed `1fa059a40` / 2.58.348. After normal delivery, new code
   will write future migration copies to `backups/` and keep only 2 newest
   rollback copies total.

## Checks

- Targeted tests: `tests/test_disk_retention_deploy_backups.py`,
  `tests/test_memory_backup.py`, `tests/test_mca14_schema_additive_round1027.py`,
  `tests/test_disk_retention_round1024.py`,
  `tests/test_mca17_perimeter_events.py` — **106 passed** (1 deselected:
  pre-existing env-dependent `test_subprocess_missing_sqlite_quiet_warning`,
  container has `/usr/bin/sqlite3` so fallback warning is not emitted).
- Post-cleanup production read-only checks: `df`, `du`, `docker ps`,
  `systemctl`, `curl /healthz`/`/api/health`, SQLite live check + backup headers,
  `manage.py disk audit|cleanup`, `git rev-parse HEAD`/`git status`.
