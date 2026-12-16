# TESTS — commands, results and logs

Exact product commit tested: `04a1bab1a3189611273501ade366fe0a0cafef1f`
(tree `950ab9f791ce91a0b3d92ba6cebc0c73d014b251`). Python:
`/home/node/.venvs/adminbot/bin/python`. Logs under `checks/`.

## Focused hotfix tests

| Command | Result | Log |
|---|---|---|
| `python -m pytest -q tests/test_sqlite_write_gate.py tests/test_shop_writegate_offload_2_58_355.py -p no:cacheprovider` | **9 passed, 0 failed** (includes fail-fast test and exact contended sweep reproducer; existing worker-thread/reentrancy tests) | `checks/writegate.txt` |
| `python -m pytest -q tests/test_shop_interface_lifecycle_rev14.py tests/test_shop_window_lifecycle_02.py tests/test_shop_window_cleanup_03.py tests/test_shop_window_done_retry_05.py tests/test_shop_window_float_acceptance_01.py tests/test_shop_live_tier_rev31.py tests/test_shop_interface_lifecycle_rev8.py tests/test_moderation_tier_wait_consent_01.py tests/test_moderation_cancel_history_01.py tests/test_moderation_open_checkout_context_01.py tests/test_shop_checkout_lifecycle_ux_2026_12_15.py tests/test_shop_panel_lifecycle_58.py -p no:cacheprovider` | **181 passed, 0 failed** | `checks/shop-panel-focused.txt` |
| `python -m pytest -q tests/test_p0_moderation_durable_hotfix_01.py tests/test_systemic_moderation_membership_01.py tests/test_p0ab_durable_moderation_recovery.py tests/test_moderation_durable_slice_corrective.py tests/test_moderation_production_fix.py tests/test_moderation_unban_banned_target_347.py -p no:cacheprovider` | **158 passed, 0 failed** | `checks/moderation-focused.txt` |
| `python -m pytest -q tests/test_shop_panel.py tests/test_shop_durable.py tests/test_shop_release_258298.py tests/test_sqlite_lock_contention_stress.py tests/test_moderation_cancel_race_01.py -p no:cacheprovider` | **130 passed, 0 failed** | `checks/affected-smoke.txt` |
| `python -m pytest -q tests/test_evol018_prompt_audit.py tests/test_round1025_f8_registry.py::TestFrozenInvariants::test_app_version_recorded tests/test_database.py tests/test_lp_combined_integration_01.py tests/test_prompt_versioning_enforcement.py -p no:cacheprovider` | **141 passed, 0 failed** | `checks/version-schema-prompt.txt` |
| `python -m pytest -q tests/test_round1025_f8_registry.py -p no:cacheprovider` | **20 passed, 9 failed** — known base-identical catalog/screen-map baseline drift (see GAPS) | `checks/f8-registry-known-base-drift.txt` |

Total focused/affected passing assertions: **619 passed** (9+181+158+130+141)
plus the known F8 20 pass / 9 pre-existing failures.

## Static / audit

- `checks/static.txt`: `compileall` changed modules and broad `services handlers
  config tests tools bot.py` both exit 0; `node --check web/app.js` OK;
  `tests/version_contract.assert_version_contract()` OK (`APP_VERSION=2.58.355`,
  meta version match, `MIGRATION_MAX=65`).
- `tools/gen_param_registry_round1025.py --check` exits 1 with catalog/screen
  map drift (59 parameters without new place; known base-identical catalog
  drift, not introduced by this hotfix; see GAPS).

## Exact local incident reproducer

`tests/test_shop_writegate_offload_2_58_355.py`:
- seeds a durable panel draft with `SQLitePanelDraftStore` (stage
  `awaiting_description`, `session_message_id=701`), advances fake clock beyond
  session TTL;
- an async holder acquires the shared `WriteGate` via
  `async_write_guard(tmp_path/"panel.db")` and holds it across `await`;
- runs `await panel_handler.sweep_shop_windows(now=clock[0])` concurrently
  with a ticker;
- while holder still owns the gate, sweep is not done and event loop tick count
  keeps increasing (no blocked `Condition.wait` on loop);
- after release, sweep completes within timeout, reports `timed_out == 1`,
  and draft stage becomes `expired`; gate is unlocked afterward.

On the old synchronous path this either blocks the event loop forever or (with
the new `WriteGate` guard) fails fast; both would fail the test. The fixed
implementation offloads and completes correctly.

## Known base-identical failures (not introduced)

`tests/test_round1025_f8_registry.py` has 9 failures on this branch due to
pre-existing catalog/screen-map baseline drift (`param_catalog` has evolved in
the 2.58.35x releases; committed `param-registry-round1025.tsv` /
`screen-map-round1025.md` are intentionally historical). The hotfix did not
touch `services/param_catalog.py`, the F8 fixtures/maps, `web/api/routes.py` or
the release-manifest logic; only `APP_VERSION` textual bump/meta version was
added (the version-contract assertion passes). This matches the previously
recorded F8 drift class in `evidence/p0-moderation-durable-hotfix-01/README.md`
and is not caused by the write-gate fix. No tests or thresholds were weakened.
