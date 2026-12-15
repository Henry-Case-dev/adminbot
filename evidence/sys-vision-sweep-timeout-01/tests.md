# Checks for SYS-VISION-SWEEP-TIMEOUT-01

Python/pytest: `/scratch/oc-abvenv312/bin/python` (3.12.16).

## New regression suite
- `tests/test_sys_vision_sweep_timeout_01.py` — **8 passed**:
  1. `test_interrupted_progress_resumes_after_cancellation`
  2. `test_watchdog_budget_partial_completion_and_continuation`
  3. `test_worker_recover_stage_returns_within_existing_timeout_and_resumes`
  4. `test_stranded_interrupted_recovers_and_terminal_closes_analysis`
  5. `test_delivery_unknown_interrupted_not_resumed_by_watchdog`
  6. `test_queued_wait_does_not_burn_attempts_while_worker_alive`
  7. `test_concurrent_sweeps_singleflight_and_cas_no_duplicate`
  8. `test_populated_queue_recovers_under_background_db_load`

## Regression suites run (actual results)
- `tests/test_evol_vision_sync_core.py tests/test_smart_corrective_recovery_scope.py`
  — **53 passed** (25.54 s)
- `tests/test_p0_vision_fix_core.py tests/test_smart_corrective_watchdog_lifecycle.py
  tests/test_smart_corrective_watchdog_events.py tests/test_mca19_block_c_round1043.py`
  — **143 passed** (43.36 s)
- `tests/test_evol_vision_sync_wave2.py tests/test_mca17a_observability_core_round1027.py`
  — **97 passed** (32.61 s), existing leaked-connection warning from suite
- `tests/test_action_runtime_reconciliation.py tests/test_mca19_block_c_round1043.py
  tests/test_vision_dl_fix.py tests/test_vision_adapt.py`
  — **48 passed, 38 skipped** (PIL absent), exit 0
- `tests/test_virtual_telegram_sim_populated.py tests/test_sys_vision_sweep_timeout_01.py`
  — **9 passed** (6.16 s)
- `python -m compileall -q services tests/test_sys_vision_sweep_timeout_01.py` — OK

## Pre-existing unrelated failures observed during broader sweep
- `tests/test_mca01_tx_task_supervisor_round1027.py`

  `test_write_points_go_through_single_writer` and
  `test_no_nested_raw_lock_in_serialized_methods` fail with
  `SyntaxError: invalid non-printable character U+FEFF` while AST-scanning
  untouched `services/image_credits.py` (BOM).
- `tests/test_mca19_block_e_round1043.py::test_vision_routes_in_fixture_baseline`
  fails because `web/api/routes.py` has model-routing routes not present in
  `tests/fixtures/round1025/f8_baseline.json` (files untouched by candidate).
- `tests/test_mca19_block_f_round1043.py::test_catalog_counts_sanctioned`
  fails `len(pc.REGISTRY) == 762 != 703` (untouched registry/catalog files).

These were not caused by or modified in this task; candidate files are only
`services/media_readiness.py`, `services/mca_vision.py`, and the new test.
