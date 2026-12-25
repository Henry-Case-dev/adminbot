# Release 2.58.389 — VMQ-ONTO-01 S-03 durable QAN run funnel

**Branch:** `release/2.58.389-vmq`
**Integration merge:** `951c13e3d9d2c1a0d4f6f40c4d5279dbbee53878`
(merges reviewed VMQ S-03 branch `feature/vmq-onto-01-next2` @
`55f1fb4d356079779a520074834abe1adb59f971` onto production 2.58.388 base
`d088d821ee7b621361e493c21b9935631282b869`).
**Release metadata commit:** `4d5fe6272914036b81c54cd273975c3013da478f`
(version 2.58.389; metadata/docs/version fixture only).
**Production base / rollback target:** deployed commit
`47aae425097ec22ed9a3a428ad1f891c8c982e87` (2.58.388) / release-lineage
`d088d821ee7b621361e493c21b9935631282b869`.
**Reviewed VMQ product candidate:** `c3fc817e8d51c8c5722ffd3b49cdabb0cc7ca0d0`
(fix on `dff433ba5`; branch HEAD `55f1fb4d3` adds evidence/map only).
**Independent VMQ round-8 review:** PASS —
`/workspace/adminbot/evidence/review-source-inputs-vmq/round8-s03-recheck/REVIEW.md`.
**Date:** 25.12.2026

## Outcome

VMQ-ONTO-01 S-03 slice delivered on top of production 2.58.388 while
preserving all 2.58.388 P0 factcheck/audit fixes:

- Durable QAN run-funnel aggregates in additive table
  `mca_random_funnel_runs` (schema v67->v68 additive/idempotent; existing
  tables/events unchanged; repeat initialize is a no-op).
- Verified lifecycle attribution: `record_lifecycle` accepts verified
  `chat_id`/`purpose`/`operation_id` context and resolves from durable
  `task_jobs.payload` when omitted; emitted lifecycle events keep
  chat/trace/purpose; chatless/unverifiable events produce no funnel rows (no
  global-only phantom row, no cross-chat leak, no stage-name purpose fallback).
- Status snapshot `funnel` in `StatusService.random_source_snapshot` with
  separate chat/global/restricted scope, honest disabled/unavailable/deferred
  states, TTL-safe durable rows and scoped detail replay.
- No owner prompt/personality/Style/Expression/settings/tariffs/PERMsoc/UI/JS
  changes; product diff vs 2.58.388 base is limited to
  `services/database.py`, `services/mca_events.py`,
  `services/mca_exploration.py`, `services/status_service.py`,
  `tests/test_lp_combined_integration_01.py`,
  `tests/test_vmq_s03_run_funnel.py`.

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| New S-03 suite `tests/test_vmq_s03_run_funnel.py` | **7 passed** (`new_s03.log`) |
| Combined VMQ S-03 + P0 factcheck fix9 + LP integration + 4 audit-385 suites | **80 passed** (`focused_combined.log`) |
| Release manifest + R04-04 QRNG matrix version fixture | **49 passed** (`release_tools.log`) |
| Version contract (`tests.version_contract.assert_version_contract`) | OK |
| Param registry `tools/gen_param_registry_round1025.py --check` | **CHECK OK: реестр 768 == REGISTRY** (`param_registry.txt`) |
| Compile changed modules + `git diff --check` | OK (`compile_diff.txt`) |
| Migration v67->v68 additive/idempotent + status funnel | covered in 7-passed S-03 suite (round-8 review re-verified independently v67->v68 migration) |

## Boundaries and honest limitations

- No live Telegram, production LLM/Vision, real IBM/QPU, paid calls or
  secrets were used. Independent round-8 review notes S-03 live/preprod
  retention/window reconciliation and real IBM hardware remain external
  residuals; S-03 stays REVIEW in the VMQ map until delivery.
- Independent review of the assembled release delta (2.58.388 base + VMQ
  merge + metadata) is recorded in `REVIEW_PREDEPLOY.md` when completed;
  production deployment facts will be recorded in `DEPLOY_FINAL.md`.
