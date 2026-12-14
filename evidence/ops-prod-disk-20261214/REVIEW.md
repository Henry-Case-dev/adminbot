# Independent review — OPS-PROD-DISK-CLEANUP-20261214-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d89b618b5ffeAMc2sbir5y7kZw` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-ops-disk` at
> `40553fdcc3381b2f4a066e1463eba8cbbdf91836`.

## Verdict: APPROVED / READY_TO_SHIP (not DONE)

**Candidate:** `40553fdcc3381b2f4a066e1463eba8cbbdf91836`
(branch `ops/prod-disk-cleanup-2026-12-14`, base master `59f60e789`, 7 files).
**Recommended review_ref:** `evidence/ops-prod-disk-20261214/REVIEW.md`.

## Accepted

- **Production cleanup (§14):** evidence arithmetic checks out:
  `81912740/15911944` → `63061452/34763232` KiB, freed `18 851 288` KiB =
  17.98 GiB, 84%→65%. 84% explanation correct:
  `used/(used+avail) = 83.7%`, ext4 reserve ~5 GiB; no metric bug, product
  metric code not changed.
- **Data/rollback preservation:** only oldest rollback copy
  `pre_deploy_2.58.346` with sidecar deleted; preserved live DB+WAL+SHM
  (`user_version=64`, `quick_check=ok`), daily, `pre_deploy_2.58.348`, moved
  `pre_migration_20261214_181920.db` (all three backups readable,
  `user_version=63`), facts/embeddings/config/PG/Docker volumes/.env
  untouched, service active `2.58.348`, health 200, checkout `1fa059a40`
  unchanged. Last working backup and required rollback set preserved.
- **Root cause and code:** real cause confirmed in code:
  `migration_backup()` defaulted writing to `db_path.parent`,
  `pre_migration_*` was not in CLI/daily deploy pool and was created without
  common prune. Fix in existing mechanism: `DEPLOY_BACKUP_PATTERNS` includes
  `pre_migration_*.db`, `resolve_backup_dir` for live DB, rotate after create,
  sidecar deleted only with its copy, fail-closed verify and kill-switch not
  weakened, non-live/explicit `backup_dir` keeps prior contract. No new
  retention service/user limits/broad deletion.
- **Tests/docs:** substantive tests added/updated
  (`test_disk_retention_deploy_backups.py`, `test_memory_backup.py`) and
  runbook/docs; claimed "106 passed" plausible by volume; Reviewer in this
  read-only lane did not run tests.
- **Scope/security:** 7 files match the task (2 services, 2 tests, 2 docs,
  RESULT.md), no secrets/private data in evidence.

## Blocking findings

None.

## Non-blocking notes

1. `services/memory_backup.py:352` + `services/disk_retention.py:394-417`:
   `migration_backup()` first calls `prune_migration_backups(keep=1)` then
   `prune_deploy_backups(keep=2)`. In rare case of two newest
   `pre_migration_*` and older `pre_deploy_*`, a newer pre-migration copy
   could be deleted while older pre-deploy is kept, differing from "2 newest
   among deploy/pre-migration". Last backup and daily are not lost, no leak;
   consider removing extra prune or aligning docs/test.
2. `evidence/ops-prod-disk-20261214/RESULT.md:44` states times
   "18:26 / 18:12", while actual names (lines 71–72) are `18:19:20` /
   `18:05:45`. Likely mtime/typo; for traceability align to filenames.
3. Evidence is Builder report; independent repeat SSH/df/health and test run
   not performed by Reviewer in this read-only lane. Does not change report
   completeness; post-deploy verification must be done by authorized
   executor/DevOps.

## Delivery status

Production cleanup is complete and may be considered done. **Code fix is not
yet deployed** (production remains `1fa059a40`), so the repeated-accumulation
root-cause task cannot be closed DONE yet: keep READY_TO_SHIP until
merge/release deployment and post-deploy verification (`manage.py disk
audit/cleanup`, health, version). Before deploy, the next DDL release would
again create `pre_migration_*.db` in the checkout root.
