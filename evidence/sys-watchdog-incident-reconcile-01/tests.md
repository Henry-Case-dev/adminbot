# Checks

Environment: `/scratch/oc-abvenv312/bin/python` (CPython 3.12; repo has pre-existing 3.12 f-string requiring syntax in `services/shop_moderation_intent.py`).

- New deterministic tests: `tests/test_sys_watchdog_incident_reconcile_01.py` — 8 passed:
  - prune archives terminal outcome before deleting task row; reconcile resolves from archive; history retained;
  - archive + reconcile survives DB restart;
  - `paused` final outcome resolves honestly (evidence contains `=paused`);
  - interrupted without `finished_at` stays open with persisted/API concrete reason;
  - missing job without archive stays open (`inconclusive`) with concrete reason;
  - resolved incident history/evidence not rewritten by prune;
  - prune fails safe (rolls back, job retained) when archive write fails;
  - migration v65 additive/idempotent on simulated v64 table.
- Targeted existing regression: `test_smart_corrective_watchdog_lifecycle.py`, `test_smart_corrective_watchdog_events.py`, `test_smart_corrective_watchdog_observability.py`, `test_smart_corrective_recovery_scope.py`, `test_smart_exec_learning_incidents.py`, `test_mca17a_observability_core_round1027.py`, `test_mca01_tx_task_supervisor_round1027.py`, `test_mca14_schema_additive_round1027.py`, `test_lp11b_memory_topic_consolidation.py`, `test_shop_task_event_context_01.py`: 231 passed, 2 failed.
  - The 2 failures (`test_write_points_go_through_single_writer`, `test_no_nested_raw_lock_in_serialized_methods`) are pre-existing and unrelated: AST scan throws `SyntaxError: invalid non-printable character U+FEFF` from tracked `services/image_stars_credits.py` BOM; neither file was modified by this candidate.
- `compileall`: targeted changed files + new test exit 0; broad `services handlers config tools` exit 0.
- Production read-only check: SSH + `sqlite3` URI `mode=ro`; 8 active incidents / 168 total, 151163 task_jobs rows, 0 linked-job records missing; snapshot replay on isolated DB `resolved=2`, `pending=6`. No production writes.

Full pytest log: `tests/pytest-broad.log`.
