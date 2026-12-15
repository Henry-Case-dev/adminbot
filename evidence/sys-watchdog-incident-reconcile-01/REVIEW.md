# Independent review — SYS-WATCHDOG-INCIDENT-RECONCILE-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8501e808ffeAsfgdXsA5BCXiQ` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-sys-watchdog` at evidence HEAD
> `808d56c4afa3e2081e194a988c39e94f901434aa`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact candidate:** `6c42e13de6abf62a8ed7e63db3feb6c5bc63be76`
(branch `fix/sys-watchdog-incident-2026-12-15`, base
`03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`)
**Reviewed evidence HEAD:** `808d56c4afa3e2081e194a988c39e94f901434aa`
**Recommended `review_ref`:** `evidence/sys-watchdog-incident-reconcile-01/REVIEW.md`

## Confirmed from sources

- **Root cause and fix:** `TaskJobStore.prune()`
  (`services/task_supervisor.py:969-1001`) in the same write transaction calls
  `mca_incidents.archive_terminal_jobs()` before `DELETE`; archival failure rolls
  back transaction (fail-safe, rows not deleted). Minimal fields
  `status/reason_code/error_code/finished_at/archived_at` saved without
  `payload/result_ref`; resolved incidents untouched
  (`services/mca_incidents.py:372-429`).
- **Reconcile:** `services/mca_incidents.py:320-331,452-581` uses live row or
  preserved evidence; closes only on confirmed terminal outcome (settled status
  or inactive row with `finished_at`, incl paused); `interrupted` without
  `finished_at` and missing record remain open with concrete reason in
  `job_evidence_json.reason`, `reasons`, and
  `active_incidents().reconcile_reason` (`:614-617`). `_sweep_usage` still
  publishes five bounded counters, `reasons` does not inflate usage
  (`services/mca_watchdog.py:435-438`).
- **Migration v65:** `services/database.py:605,1987-1993,3561-3568,4622-4648`
  adds nullable/additive `mca_incidents.job_evidence_json`; guards via
  `sqlite_master`/`PRAGMA table_info`, rerun no-op, old rows not rewritten;
  column included in `_MCA_INCIDENTS_DDL`. Cold revert compatible: old code
  ignores column and runner skips at `user_version=65` (`:3707-3709`).
- **No duplicate storage/queue/watchdog:** only existing `mca_incidents` column;
  diff touches `services/database.py`, `mca_incidents.py`, `mca_watchdog.py`,
  `task_supervisor.py`, test and evidence.
- **Tests:** `tests/test_sys_watchdog_incident_reconcile_01.py:77-298` — 8
  substantive tests cover archival/prune/reconcile, restart, paused, interrupted
  without finished_at, missing job, resolved history unchanged, fail-safe prune,
  v65 idempotence. Assertions independently checked.
- **Production evidence:** `prod-sanitized/active-incidents-snapshot.json` shows
  8 open incidents: 2 paused+finished_at and 6 interrupted without finished_at;
  no secrets/private data. `reconcile-simulation.json`: checked 8, resolved 2,
  pending 6, inconclusive 0, failed 0; reasons match bounded format. Production
  read-only, no production writes in tree.

## Blocking findings

None. No material code defects, contract regressions or fake closures found.

## Non-blocking observations / honest gaps

1. Missing saved test log: `tests.md:19` references `tests/pytest-broad.log`
   absent from evidence; broad tests not independently rerun by read-only
   Reviewer.
2. Wrong BOM filename in evidence: `tests.md:15`/`gaps.md:6` say
   `services/image_stars_credits.py`; likely `services/image_credits.py`;
   correct path/log needed for pre-existing AST failures.
3. AST allowlist for `database.py` not updated for v65 (+2 sanctioned commits in
   `_migrate_incident_job_evidence_v65`, existing allowlist already stale and
   red due BOM/pre-existing mismatch; not blocker for fix).
4. `TaskJobStore.prune` has no production call site in this tree (tests only);
   ops-retention trigger outside checkout/manual. Contract fixed as requested.
5. Deployment/backup: v65 raises `user_version` to 65 and adds DDL. Next release
   runner automatically runs migration backup-guard
   (`services/database.py:3673-3681` VACUUM INTO + read-back) — requires disk
   headroom, verified pre-migration snapshot/read-back and restore/rollback
   anchor per DevOps; assembly must avoid conflict with another lane claiming
   v65. Cold rollback compatible. After deploy first sweep closes 2 paused and
   leaves 6 interrupted open by contract.
6. No UI/visual scope changed; additive API field `reconcile_reason` only.

## Russian outcome

Кандидат соответствует заявленному контракту; можно передавать на
контролируемую доставку после стандартной проверки snapshot/DevOps и
исправления неблокирующих evidence-неточностей.
