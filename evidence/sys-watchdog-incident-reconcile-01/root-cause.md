# Root cause and fix

## Confirmed defect

`TaskJobStore.prune()` deleted terminal `task_jobs` rows older than retention. `reconcile_linked_incidents()` resolved an active incident only by calling `job_store.get(job_id)` for every linked job. Once retention deleted a linked terminal row, `get()` returned `None`, so reconciliation classified the incident `inconclusive` forever and the incident stayed open despite a known final outcome. The incident row had no preserved terminal task outcome, and `mca_incidents.jobs_json` only stored bounded job IDs.

Additionally, the reconcile terminal-status check only accepted `completed|succeeded|failed|cancelled`, while retention treats any non-active row with `finished_at` as terminal (for example durable `paused` partial topic-consolidation). That mismatch left final `paused` jobs permanently `pending` in production although they could already be pruned. Reconciliation also exposed only aggregate counters, not a concrete reason for still-open incidents.

## Fix (smallest sound scope, existing mechanisms)

1. Additive migration v65 (`services/database.py`): nullable `mca_incidents.job_evidence_json`, guarded/idempotent, existing rows untouched; old code never reads it.
2. `TaskJobStore.prune()` (`services/task_supervisor.py`): inside the same write transaction and before `DELETE`, call `mca_incidents.archive_terminal_jobs()` to store minimal final outcome (`status`, `reason_code`, `error_code`, `finished_at`, `archived_at`; no payload/result_ref) for terminal jobs referenced by active incidents. If evidence cannot be persisted (missing incident table column), the transaction fails and linked rows are not deleted (fail-safe). Unlinked terminal rows still prune normally. Resolved incident rows are not rewritten.
3. `reconcile_linked_incidents()` (`services/mca_incidents.py`):
   - terminal outcome = settled status OR non-active status with `finished_at` (covers `paused`, `finished`, `validation_failed`, explicitly finished `interrupted`);
   - use live `task_jobs` row when present, otherwise the preserved outcome in `job_evidence_json`;
   - only resolve when every linked job has verified terminal evidence; `resolution_evidence` retains `jobs_terminal:` format and appends `|archived=N` when preserved evidence was used;
   - unresolved/non-terminal and unknown/missing-record incidents stay open and persist a bounded concrete `reason` in `job_evidence_json`, returned in reconcile `reasons` and exposed by `active_incidents()` as `reconcile_reason`;
   - return `reasons` is excluded from existing bounded `WATCHDOG_SWEEP` usage counters (five existing keys preserved).
4. No duplicate history store: preserved outcomes live on the existing incident links (`mca_incidents`), which already own job evidence/history for reconciliation and audit.

## Production findings (read-only)

8 open incidents on production HEAD `960994a0...`:

| Incident | pipeline | linked jobs | outcome with candidate logic |
|---|---|---|---|
| `inc_616b825d...` | lp11b | 1 × `paused` (`topic_consolidation_partial`, `finished_at` set) | resolves with `jobs_terminal:afaf93e7f1a74139=paused` |
| `inc_fba906d9...` | lp11b | 1 × `paused` (same job) | resolves with same verified terminal outcome |
| `inc_0bf85af4...` | qnd.event | 19 × `interrupted` (`worker_lost`, no `finished_at`) | stays open: `not_terminal:...=interrupted/worker_lost;...` |
| `inc_4cfb76e9...` | qnd.event | 1 × `interrupted` (`checkpoint_missing`, no `finished_at`) | stays open: concrete reason |
| `inc_59d4d507...` | qnd.event | 1 × `interrupted` (`checkpoint_missing`, no `finished_at`) | stays open: concrete reason |
| `inc_0c5cc3a7...` | qnd.event | 1 × `interrupted` (`checkpoint_missing`, no `finished_at`) | stays open: concrete reason |
| `inc_c1633276...` | vision.media | 8 × `interrupted` (`worker_lost`) + 3 × `completed` | stays open: concrete reason for parked jobs |
| `inc_9b7b2d37...` | summary | 2 × `interrupted` (`worker_lost`) + 1 × `completed` | stays open: concrete reason for parked jobs |

No linked job record was missing in the current production snapshot; the preservation path fixes the latent retention failure and works for already-pruned jobs when evidence was archived. Replaying the snapshot on an isolated DB with candidate code: `checked=8, resolved=2, pending=6, inconclusive=0, failed=0` (see `prod-sanitized/reconcile-simulation.json`). Production was not modified (read-only verification only).
