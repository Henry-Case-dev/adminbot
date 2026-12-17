# Independent review — OPS-BACKUP-SINGLE-COPY-01 (final)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8567fe58ffeKsVQZdHM1hIpas` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-backup-single-copy` at evidence HEAD
> `8a060ec1fb4b909105d9303ac97f1fd4bb6e8842`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact product candidate:** `ddbccd47a785fbffbbe3fe80a576a50dc42a2532`
**Branch/base:** `ops/backup-single-copy-2026-12-15`, base
`a763df868eec9debe2c34aefe7c921d3be7d0616`
**Reviewed evidence HEAD:** `8a060ec1fb4b909105d9303ac97f1fd4bb6e8842`
**Recommended `review_ref`:** `evidence/ops-backup-single-copy-01/REVIEW.md`

## Verified closure

- **B1 fail-closed manifest/integrity:** `services/backup_storage.py:60-146`
  validates full manifest schema/dataset/kind/status/filename/format/compression/
  sizes/SHA-256/sqlite metadata/timestamps/purposes/verification/source.
  `services/disk_retention.py:259-296` validates full manifest plus actual
  protected file size and SHA-256; invalid/corrupted/same-size content yields
  `invalid`. `plan_cleanup` (`562-615`) returns empty, `apply_cleanup`
  (`658-776`) aborts `current_backup_unverified` before any deletion, and
  direct/prune paths (`428-482`) are no-ops. Legacy no-manifest policy preserves
  newest copy and never deletes sole copy; valid current remains protected and
  cleanup works. Covered by `tests/test_backup_single_copy.py:661-735`
  (same-size corruption, five manifest mutations, direct prune no-op, clean
  valid cleanup).
- **B2 sidecars:** `services/disk_retention.py:400-423` defines exact
  `-wal`/`-shm`/`-journal` companions; `_prune_full_backups` (`470-479`) and
  `apply_cleanup` (`736-743`) drop them for removed `db_backup` and
  `deploy_backup` copies only; retained/current and working DB sidecars are
  untouched. Covered by `tests/test_backup_single_copy.py:737-800` and
  `tests/test_disk_retention_deploy_backups.py:287-318,435-482`.
- **Non-blocking fixes:** restore `--force` removes stale `-journal`
  (`services/memory_backup.py:1241-1244`, test `533-559`, runbook `124-130`);
  stale code-only fail-closed and reuse env/CLI tests
  (`tests/test_backup_single_copy.py:803-864`, `manage.py:865,1086,1095`);
  no vacuous `or True` remains in affected tests; `plans/MEMORY.md:71,88` and
  `docs/runbook-disk-retention.md` updated; `tools/disk_retention.py:1-10,
  137-155` marked HISTORICAL with `keep_newest=1`/`keep_current_month=False`
  and matching test `tests/test_disk_retention_server_t4506.py:605-607`;
  evidence commands/node lists exact; no secrets in repo evidence.
- **Preservation:** version `2.58.350`, no DDL/schema changes, `AGENTS.md`
  unchanged and proposed block preserved in evidence; production baseline
  read-only with no deploy/cleanup.

## Independent execution evidence inspected

Non-author fresh environment (`Python 3.12.16`, starting evidence HEAD
`8e4992e1…`, product diff empty except evidence): focused 18-file suite
**429 passed, 2 warnings, 0 failed**; `test_backup_single_copy.py`
**25 passed**; `compileall` rc=0; `git diff --check` rc=0; post-test
product/test tree clean.

## Blocking findings

None.

## Honest remaining gaps (DevOps, non-blocking for candidate approval)

Production transition not executed: `backup adopt`, full production
`backup verify`/deep integrity, `disk cleanup --apply`, actual compressed
size/timing measurements, before/after disk and post-deploy health remain
DevOps work. Production still holds three legacy copies (~33 GiB) until that
controlled step. Full repository test suite not run; documented unrelated
pre-existing failures remain outside this change.

## Russian outcome

Кандидат `ddbccd47a785fbffbbe3fe80a576a50dc42a2532` одобрен к контролируемой
доставке; блокеры B1/B2 закрыты и подтверждены независимым прогоном. После
merge DevOps должен выполнить `backup adopt/verify` и `disk cleanup --apply` с
фиксацией фактических production-замеров.
