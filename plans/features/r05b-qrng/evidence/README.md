# R05B-QRNG — evidence (Builder)

- **Worktree/branch:** `feature/r05b-qrng`
- **Base:** `5d97fe2082bb327985b518dfdc71a491b6fec9f8` (release 2.58.375)
- **Task:** `R05B-QRNG`, addendum `plans/ADMINBOT-R05B-SCROLL-QRNG-ADDENDUM.md` §3–4.
- **Scope:** QRNG fallback contract, consumption/refill/status, IBM access
  diagnosis, parameter catalog/docs, UI/JS + Python tests. No prompts,
  personality, settings/tariffs/probabilities/access-rule changes; no deploy;
  no production/user chats.

## Changes

1. **Fallback contract §3.2** (`services/mca_random_source.py`):
   - `build_effective_order`/`resolve_selection` centralize: explicit local
     mode untouched; `fallback_enabled=false` → primary only while raw manual
     order is preserved; `fallback_on` + `raw_order=None` or valid saved `[]`
     → automatic order from primary (IBM → ANU → LfDR); manual nonempty order
     preserved skipping primary/dupes; invalid/corrupt order is normalized
     defensively (never allow-all) with raw value/state preserved for
     diagnostics. Empty saved list is no longer `saved_order or DEFAULT_*`.
   - `ProviderResolution`/status separate raw order/state/mode, effective chain,
     forecast next-draw and last actual draw (`last_use`/`last_batch`), plus
     `reserve_total` / `reserve_reachable` / per-provider `reserve`.
2. **UI** (`web/app.js`, `web/index.html`):
   - Saved `[]` + fallback on displays `Автоматически · ANU → LfDR`; chip
     `автоматический порядок`; note explains the changed semantics and that
     disabling is the explicit toggle. Turning off the last manual checkbox
     explains automatic fallback return before save; Save/Cancel touch only
     `random.fallback_order`, never key parameters; save failure keeps draft.
   - Modules/Status/detail/summary show server-provided chain, total vs
     chain-reachable reserve vs per-provider reserve; per-provider limit only
     in the provider row; no total/limit ratio. IBM safe diagnosis view shows
     category, safe codes, time and next action. Quantum nondeterminism shows
     source+time of last draw and scheduled/overdue/disabled/no-data next due.
3. **Consumption/refill/status §3.3**:
   - Provider reserve map/quarantine/atomic draw untouched.
   - `refill_if_needed` no longer stops at the first full/watermark provider;
     `_maybe_schedule_refill` + background runner use `_refill_plan` and
     per-source `low_watermark` so large excluded/reserve stock cannot starve
     an available source; singleflight/throttle/recovery/quotas preserved.
4. **IBM diagnosis §3.4**:
   - Safe in-memory + durable evidence for last refill/access event (time,
     stage, code, safe HTTP/SDK code, exception type, config match, retry
     state, cached response); no token/headers/full CRN/body/secrets.
   - Sdk errors carry safe metadata; classification
     auth/resource/instance/quota/unavailable/network/unknown.
   - `_run_ibm_access` rechecks config after wait; stale/draft responses do not
     change current status; success clears matching old current blocker without
     key replacement; cached cooldown responses flagged; no QPU job.
5. **History §3.1** — see `empty-fallback-history.md`.
6. **Parameter catalog/docs**: `random.fallback_order` and
   `random.fallback_enabled` descriptions updated and F8 artifacts re-emitted
   (`plans/docs/param-registry-round1025.*`).
7. **Next due origin §3.3**: `qnd_diagnostics` distinguishes
   `scheduled`/`overdue`/`disabled`/`no_data`, exposes overdue raw time/chat
   and never presents a past date as a future event; UI renders accordingly.

## Tests (Q1–Q11)

| ID | Evidence |
|---|---|
| Q1 | `tests/test_r04_04_qrng_matrix.py::test_q1_legacy_saved_empty_with_fallback_on_uses_anu_automatically` + JS auto-order assertions |
| Q2 | `…::test_q2_absent_order_auto_uses_lfdr_when_ibm_and_anu_empty` |
| Q3 | `…::test_q3_manual_order_respected_without_attracting_excluded` |
| Q4 | `…::test_q4_explicit_off_primary_only_local_or_deferred_pools_intact` + updated matrix4 |
| Q5 | `…::test_q5_all_empty_refill_fail_then_success_auto_quantum` |
| Q6 | `…::test_q6_ibm_access_clears_blocker_refill_then_draw_without_anu_spend` + `test_qrng_p5_ibm_adapter.py::TestR05BIbmAccessDiagnosis` |
| Q7 | `…::test_q7_stale_during_check_draft_and_corrupt_order_no_foreign_spend` + `TestR05BIbmAccessDiagnosis::test_config_change_during_check_is_stale_and_does_not_apply` |
| Q8 | `…::test_q8_concurrent_last_primary_value_unique_and_refill_single_job` |
| Q9 | `…::test_q9_foreign_large_pool_does_not_suppress_refill_and_status_split` + UI reserve assertions |
| Q10 | `tests/test_r04_04_qrng_api.py::test_q10_fallback_empty_semantics_off_preservation_and_permissions` + JS Q10 draft/save/cancel/OFF/permissions/failure/chain assertions |
| Q11 | `tests/test_r05b_qrng_consumers.py` (nostalgia/initiative/memory real storage+service+journal+UI projection; no-draw decisions; next date) + JS q11 quantum view assertions |

### Commands / results

- `/scratch/r05-venv312/bin/python -m pytest -q tests/test_r04_04_qrng_matrix.py tests/test_r04_04_qrng_api.py tests/test_qrng_p3_selector.py tests/test_qrng_p5_ibm_adapter.py tests/test_qrng_p5b_ibm_admin.py tests/test_qrng_f01_activation_batch_scope.py tests/test_r05b_qrng_consumers.py tests/test_qnd_metrics.py tests/test_qnd_schedule.py tests/test_param_catalog.py tests/test_round1025_f8_registry.py tests/test_mca10a_random_source_block_b_round1037.py` → **301 passed** (после исправлений по ревью; см. `review-fixes.md`).
- Focused JS (all passed): `r04_04_random_ui_test.js`, `qrng_ui_state_test.js`,
  `qrng_ui08_main_screen_test.js`, `qrng_p4_random_ui_test.js`,
  `qrng_p5b_ibm_fields_test.js`, `qrng_ui07_provider_block_test.js`,
  `round1037_random_source_test.js`, `m4b3_experience_feed_test.js`,
  `asap6_wave2_ux_tabs_test.js`, `round1025_f5_workspace_route_test.js`,
  `admin_ui_r2_corrective_03_test.js`.
- `/scratch/r05-venv312/bin/python -m py_compile services/mca_random_source.py services/status_service.py services/qnd_diagnostics.py services/param_catalog.py` → OK.
- `node --check web/app.js` → OK.
- `/scratch/r05-venv312/bin/python tools/gen_param_registry_round1025.py --check` → CHECK OK (768 == REGISTRY).
- `git diff --check` → clean.

### Baseline-only unrelated failures observed (not caused by this diff)

When running wider `tests/test_qrng_p1_isolation.py`:
`TestRandomBatchProvenanceMigration` expects schema `user_version == 48` whereas
the release-2.58.375 tree has `65`; `TestProviderOperationRbac::test_api_status_has_no_key_fingerprint`
uses a `_no_health()` fake without the existing `purpose` kwarg. Neither file
path is touched by this diff; recorded honestly rather than weakened.

## Review fixes (independent review FAIL)

См. `review-fixes.md`: B1 (UI IBM diagnosis truthfulness), B2
(`refill_if_needed` watermark contract restored, no lower-priority refill
when primary is healthy), B3 (primary change draft + pre-save chain
preview/confirm, Cancel writes nothing), N1–N3. The previously failing
`test_mca10a_random_source_block_b_round1037.py::test_refill_watermark_buffer_and_gates`
now passes.

## External / residual status (not PASS)

- **IBM live `ibm_check_access`:** not executed in this isolated Builder pass
  (no production/stand/gateway access allowed; no paid QPU jobs created).
  Deterministic synthetic/diagnostic IBM access/refill classification and stale/
  cache/clear-blocker behavior are proven by tests above. Existing production
  evidence (`plans/features/r04-04/evidence/raw/production_diagnostics.json`,
  2026-12-20) records read-only failure with sanitized message
  “account that does not have access to the instance …” and saved key+CRN
  fingerprint matching the last successful batch; this is **resource/instance
  access denial**, not proof of QPU/refill. To close externally, the authorised
  owner must verify/restore IBM Cloud account access to the CRN instance (or
  save corrected key/CRN) and run existing «Проверить доступ»; then verify a
  real refill and next draw without pre-spending ANU. Status remains unverified
  externally.
- **Vision:** not part of R05B-QRNG diff; no Vision code/config changed and no
  Vision live check was performed in this pass.
- **Rendered browser/visual review:** JS logic/template assertions pass; no
  production/user Telegram or browser session was used in this Builder pass.
  Independent Reviewer/live UI acceptance remains as required by the workflow.
- **Operational reset-to-inheritance** on 2.58.375 documented in
  `empty-fallback-history.md`; not counted as product fix.
