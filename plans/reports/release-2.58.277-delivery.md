# Release 2.58.277 delivery evidence

Date: 2026-11-30
Target: `root@192.255.209.205:/var/www/admin_bot` (systemd unit `admin_bot`)
Deployed candidate: `56fcd0a393fe2aafaa4b05010b8695b8bfcc0376`
Deployed tree: `bd733ccb8fe57ebfddb4755e59fc2c365213c6d6`
Base (previous production): `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (2.58.276, tree `a66a41c09efb6250de9930891f9ba4da9d36c56f`)
Version: `2.58.277`

## Independent review

- Artifact: `plans/reports/release-2.58.277-delta-review-r1.md`
- Review commit: `c1e4914796d0b25fe1b0430f2d2855289e949c3d`
- SHA-256: `3782B3C9BFE77F601A3F243A3B8F4AB411E5F6BAE6C0FBD3C42BCE9F761D414D` (matches the approved hash)
- Verdict: `APPROVED_FOR_RELEASE_PREPARATION`

## Local preflight

- Assembly worktree `release-2-58-277-...` on branch `release/2.58.277`: tracked tree clean, `HEAD` and `HEAD^{tree}` exactly matched the candidate and tree above.
- Candidate is a descendant of the base: `git merge-base --is-ancestor 30ec9a024 56fcd0a3` exit 0 (6 commits: factcheck FCT-221 corrective, D4-B credibility-safe diagnostic egress, version bump, predeploy evidence).
- Base..candidate diff: 22 files (3 `services/*.py`, 1 `config/settings.py`, tests, tools, plans/docs). No `prompts/` file, no media file, no settings/prompt-default change.
- `config/settings.py` diff is exactly 1 insertion / 1 deletion and only `APP_VERSION = "2.58.276"` -> `"2.58.277"`.

## Publication

- `git push origin 56fcd0a3:refs/heads/release/2.58.277` (non-force, new branch), exit 0.
- `git ls-remote --heads origin release/2.58.277` returned `56fcd0a393fe2aafaa4b05010b8695b8bfcc0376`; no other ref was written.

## Production pre-state

- `HEAD=30ec9a024c5e80170ae6c2702481c82a9873aaa4`, tree `a66a41c09efb6250de9930891f9ba4da9d36c56f`, branch label `release/2.58.275` (historic label, content was 2.58.276).
- Tracked tree clean; the only untracked path was the known runtime `.cache/`.
- Unit `active`; local `/healthz` and public `https://admin-bot.duckdns.org/healthz` both `200` with `{"status":"ok","version":"2.58.276"}`.
- `.cache/` fingerprint (aggregate sha256 of all file contents): `fc9ca921e1c322a29c007b0d5395b7f09eefce34d486d31581531c1e8538bc2d`, containing `python-entrypoints/`.

## Deploy actions

- `git fetch --prune origin release/2.58.277` exit 0, remote tip `56fcd0a3`; ancestry of base re-confirmed on production.
- `git pull --ff-only origin release/2.58.277` exit 0 (fast-forward, no merge commit).
- Post-pull `HEAD=56fcd0a393fe2aafaa4b05010b8695b8bfcc0376`, `tree=bd733ccb8fe57ebfddb4755e59fc2c365213c6d6`; tracked tree clean, only `?? .cache/` untracked.
- `systemctl restart admin_bot` was issued only after the exact-tip guard passed (`EXACT_TIP_OK`), at `2026-11-30T14:49:23Z`, exit 0.

## Post-deploy proof

- `APP_VERSION` from `venv/bin/python -c "from config.settings import APP_VERSION"` = `2.58.277`.
- Unit `active` / `running`, `NRestarts=0`, `MainPID=2202757` unchanged across a 5 s interval; re-checked at the end of the session: `MainPID=2202757`, `NRestarts=0`, still `active`.
- Local `http://127.0.0.1:8000/healthz` = `200` `{"status":"ok","version":"2.58.277"}`; public `https://admin-bot.duckdns.org/healthz` = `200` `{"status":"ok","version":"2.58.277"}` (re-checked twice, identical).
- Journal since restart: `-p warning` returned no entries; grep over `traceback|critical|sqlite3.OperationalError|database is locked|fatal` returned no matches.
- SQLite (read-only URI, `local_database.db`): `PRAGMA user_version = 50`, `PRAGMA quick_check(10) = ok`. No migration/DDL executed by this release.
- Runtime code identity for the changed behaviour: deployed `services/source_reader.py` contains the new D4-B sanitizers (`_sanitize_diagnostic_egress` x3, `_drop_redacted_reference` x4) and `services/factcheck_service.py` contains the FC-04.7 marker; `import services.source_reader, services.factcheck_service, services.factcheck_planner` printed `IMPORTS_OK`.
- Cache preserved: `.cache/` aggregate sha256 after deploy/restart `fc9ca921e1c322a29c007b0d5395b7f09eefce34d486d31581531c1e8538bc2d`, identical to pre-deploy; file untouched.
- Settings/prompt preservation:
  - `git diff --name-only base..candidate -- prompts | wc -l` = `0`.
  - `git diff --numstat base..candidate -- config/settings.py` = `1 1`, and the only changed content line is `APP_VERSION`. No hot-config/settings table write, no prompt revision, no new flags in this release.
- No media changes: `git diff --name-only base..candidate -- media` returned nothing.

## Disk / retention

- `df -h /`: 99 G total, 53 G used, 41 G available, 57% used (before and after cleanup, unchanged).
- `manage.py disk audit`: `db_backup` count=1 (6.6 GiB), `deploy_backup` count=2 (12.7 GiB, `predeploy-258258-...`, `predeploy-258257-...`), `facts_export` 1 (8.7 MiB), `total_bytes=20681303713` (19.3 GiB), `backups/` = 20 G.
- `manage.py disk cleanup` (dry-run): candidates=0, bytes=0.
- `manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`; the deploy pool already satisfies keep=2 and the daily `db_backup` pool keep=1 is satisfied by `local_database_20261130.db`.

## Rollback readiness

- `git cat-file -e 30ec9a024...` present; `git merge-base --is-ancestor 30ec9a024 56fcd0a3` true on production.
- Rollback is code-only (`git reset --hard 30ec9a024` or checkout of that commit + `systemctl restart admin_bot`); the release changes no schema, no data shape and no stored settings, so no data rollback step is required.

## Limitations (honest)

- No live Telegram scenario was executed for this delivery (out of scope by instruction); the changed factcheck/source-reader behaviour was verified by the independent combined review plus deployed code identity, imports and service health, not by live chat traffic.
- No pre-deploy database backup file was created for this deployment: the release contains no schema or data change (`user_version=50`, DDL 0), and a fresh same-day daily backup `local_database_20261130.db` existed before the deploy.
- Production branch label remains `release/2.58.275` while `HEAD`/tree are 2.58.277; this is the established project convention for deploys and does not affect deployed identity.
- `quick_check` is a logical integrity check, not a full `integrity_check`; it ran read-only against a 7.7 GiB database.
- SSH sessions were run sequentially with `BatchMode=yes`, `IdentitiesOnly=yes`, `ConnectTimeout=15`; no auth retries and no parallel sessions. No temporary files were left on production (`/tmp` was not used; only inline scripts over stdin).
