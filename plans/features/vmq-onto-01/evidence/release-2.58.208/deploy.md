# Deploy 2.58.208 — VMQ/MEM-TIME recent window (2026-11-16)

Release `a32624033f04820792bcb44bc701c2d252a2bd8b` (content `e4ca6c40`), branch `release/vmq-recent-window-2.58.208`; base/rollback `8e68e48b` (2.58.207). Restart 14:09:22Z.

## Backup (fail-closed)
- `/var/www/admin_bot/backups/pre_deploy_258208_20261116T140510Z.db`, 3 679 707 136 B.
- sha256 `85842409c6c779427b74135ba4e36c37f213579d44afe9413bfccc8ab3f4d505`.
- `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 tables, `schema_migrations max=47`, `smart_messages=2 090 309`.
- Source opened `mode=ro` with `PRAGMA query_only=1`; free before 69 312 200 KB.

## Release identity
- Checkout `a3262403…`, HEAD==origin, dirty_tracked=0, `APP_VERSION=2.58.208`.
- `.deploy/release.json`: deployed_sha `a3262403…`, version 2.58.208, previous_sha `8e68e48b…`, previous_version 2.58.207, branch, dirty_tracked=false, effect=deploy.
- Operational note: three preflight attempts failed before touching the service (heredoc CRLF, wrong probe dir, int-vs-dict snapshot); a fourth took the backup/checkout and stopped on BOM parsing before writing the production manifest; the resume run completed. The 14:05–14:09Z window had checkout 2.58.208, process 2.58.207 and no restart; the only restart was at 14:09:22Z.

## Postdeploy
- local and public `https://admin-bot.duckdns.org/healthz`: 200 `{"status":"ok","version":"2.58.208"}`.
- SQLite `user_version=47`, `schema_migrations max=47`, `pending=[]`.
- identity `verified_deployed`: deployed=checkout=`a3262403…`, dirty=false, runtime/manifest 2.58.208 consistent, previous_sha `8e68e48b…`, conflict=[].
- unit active, MainPID 1434696, `NRestarts=0`; journal 201 lines after restart, 0 ERROR/CRITICAL/Traceback.
- 22 preservation checks equal: settings count/digest (including excluding checkup and excluding timeout/budget), profiles, prompts/revisions/activations/manual revision. `models.llm_timeout=180.0`, `models.llm_total_budget=360.0`, `updated_at` still 12:44:24Z (not overwritten by 2.58.207), manual `rev:d31300ef35a0` intact.

## Disk retention
- `disk audit`: db_backup 1 (3.1 GiB), deploy_backup 3 (10.2 GiB), facts 1, jsonl 5, total 13.3 GiB.
- dry-run: one candidate `pre_deploy_258206…` (3 642 937 344 B, `deploy_keep_newest_2`).
- `--apply`: deleted 1, freed 3 642 937 344 B, skipped 0, errors 0.
- Remaining deploy copies: `pre_deploy_258208…` and `pre_deploy_258207…` with their sidecars; daily `local_database_20261116.db` and facts kept; live `local_database.db` + WAL + SHM intact.
- Free 69 286 264 KB final; disk 99G/28G/67G (30%).

## VMQ postdeploy (deployed ToolRouter, DB mode=ro, no writes)
Chat `bb8fd23954ef` (2 078 530 messages, last 14:09:28Z):
- `time_window.last_seconds=7200` → `status=ok`, `available=window_total=111`, `requested=0`, `processed=40`, `remaining=71`, `has_next=1`, `truncated=0`, `incomplete=0`.
- Window `1794830975` (12:09:35Z) … `1794838175` (14:09:35Z), 7200 s; label `16.11.2026 12:09 UTC – 16.11.2026 14:09 UTC`.
- Independent SQL COUNT in the window = 111 = `window_total` = `available`; page 40 rows, all UTC stamps; page bounds inside the window.
- Checks true: status ok/empty, window matches request, UTC label, count matches DB, no old leak, all lines UTC, page bounds inside window.
- Cursor v3 present; second page `status=ok`, processed 80, remaining 31, has_next 1, same window, no old leak.
- Explicit `since/until` ISO UTC 12:09:35–13:09:35 → `status=ok`, `window_to=1794834575`, 40 rows, inside bounds.
- Fail-closed: `last_seconds=0` → JSON `unsupported` + `reason_code=time_window_out_of_range`; broken cursor → `ОШИБКА get_recent_history: unknown_cursor`.
- Probe rc=0.

## Deployed markers
- `time_window` in `services/tool_schemas.py` 373–425; `tool_router.py` has `since_ts` ×11, `order="time"` ×4, `_history_utc_stamp` ×3, `"v3"` ×3; `canonical_context._fmt_ts:220`, `direct_chat_service._ha_fmt_ts:422`.
- SMART 2.58.207 markers present: `structural_diagnostic_research` in `direct_l1`/`direct_chat_service`; `report_sent_partial` in `handlers/checkup`/`web/api/routes`; `prov_policy` group at `web/app.js:898`; `migrate_llm_guard_defaults` in `bot.py`; catalog `models_llm_guard`.

## Honest gaps
- A real Telegram owner query ("what happened in the last couple of hours") with the model emitting `time_window` and the delivered answer was not run; the deployed router was exercised on the real DB read-only. Parked as a background observation on the next natural message, not owner QA.
- `disk audit` forecast (~400 GiB/30d) is a one-day-window artifact that included three deploy copies; after cleanup two remain, so it is not a real trend.

## Rollback
Not required. Target `8e68e48b` (2.58.207), schema 47/DDL 0; `pre_deploy_258208` present; PG 180/360 survives a code rollback. M2.1 untouched.
