# Release 2.58.390 — FC-TRUST-01 resume

**Branch:** `release/2.58.390`
**Task:** `FC-TRUST-INTEGRATE-2.58.390` (P0, parent `fc-trust-01`).
**Reviewed candidate:** product/test
`b5d1dda523413798a09799954b6c2e23e9d7e0a4`, evidence/map
`a8147549ef683afa8c1da989d1f6d4737325f9cb`, independent round-3 review note
`ca35a5cafbc12ee596a5fee8ecd6f4dce740d4f4`.
**Base:** `58faeb54c26427776b8c2d4135cf98453d986b98` (2.58.389 deploy
evidence); production 2.58.389 product
`ab2b593493f696f68d4428effcf4dc09876a016c`.
**Release metadata/evidence commit:** `bad649365e67471ae4e5c03080ac1e919cf7257b`
on `release/2.58.390` (version 2.58.390 and release docs/evidence only);
deployed to production. Independent predeploy review
`ca35a5caf` **READY_TO_SHIP** ([REVIEW_PREDEPLOY.md](REVIEW_PREDEPLOY.md)),
production deployment/verification recorded in
[DEPLOY_FINAL.md](DEPLOY_FINAL.md).
**Production base / rollback target:** production 2.58.389
`ab2b593493f696f68d4428effcf4dc09876a016c` (new code only; schema unchanged
v68); previous base 2.58.388 `47aae425097ec22ed9a3a428ad1f891c8c982e87`.
**Date:** 25.12.2026

## Outcome

FC-TRUST-01 resume slice delivered on top of production 2.58.389 while
preserving all 2.58.389/2.58.388/2.58.387 functionality:

- **FCT-902 / trace:** durable `claim_trace` anchors in `stage_trace`
  (`target → claim_id → query → candidate → fetched passage → semantic
  relation → evidence_id → part verdict → final verdict → Writer payload
  anchors → delivered text`); digest/sizes/anchors/codes, allowed queries and
  candidate/fetched URLs stored, raw claim (digest/length only), Writer
  payload, rationale/quote and prompts not stored; secret-like values masked
  on write.
- **FCT-901 / aggregate:** existing summary/UI exposes coverage, providers and
  failure reasons, opened/read pages, accepted/rejected evidence with
  reasons/roles, Writer blocks, latency, actual model usage per stage when
  measured; missing signal stays `null` / not measured.
- **FCT-903 / counters:** ten counters/shares derived from durable
  run/evidence/event data; real `media_partial` signal from
  `unverified_media`; `entity_collision` remains honestly `null` (no durable
  detector/signal).
- **FCT-905 / audit redaction:** shared `services/audit_redaction.py`
  reuses existing R17 maskers at run/evidence/stage write, full run/evidence
  API read and external search boundary; storage-level secret/private test
  added.
- **UI:** temporal factcheck summary/modal adds compact verification chain and
  evidence fields; follow-up `4b1e4ac0b` fixes rendered summary
  (`whitespace-pre-wrap`, `.fc-summary-lines`), separate semantic
  relation/evidence-role mappers, `.fc-trace-line` and URL wrapping without
  horizontal scroll at 320 px; follow-up `b5d1dda52` maps all categorical
  summary keys (`relations`, `roles`, `part_reasons`,
  `provider_stats.failure_reasons`) to human labels with neutral fallback
  «другая причина».
- No schema/DDL changes (v68 untouched; `services/database.py` change is
  redaction and `stage_trace.extra` only). No owner prompts, Personality
  Core/Style/Expression, settings, tariffs, PERMsoc or AGENTS changes;
  product diff vs production 2.58.389 base is limited to the reviewed
  FC-TRUST files plus version metadata/evidence.

Reviewed candidate commits in this release (`58faeb54c..ca35a5caf`):
`e8f3c253b` (trace/counters/redaction), `6fddc1eb3` (evidence/map),
`4b1e4ac0b` (render/labels/320px), `5e56773f0` (evidence),
`b5d1dda52` (human reason labels), `a8147549e` (evidence/map),
`ca35a5caf` (independent review note).

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| Focused FC-TRUST suite (6 files: `test_fc_trust_resume_observability.py`, `test_fc_trust_s6_aggregates.py`, `test_fc_trust_s6_aggregate_api.py`, `test_fc_trust_s6_run_link.py`, `test_fc_trust_s5_writer.py`, `test_fc_trust_acceptance.py`) | **55 passed, 7 skipped, 2 warnings** (10.09s) |
| Targeted JS pytest `-k fc_trust_observability_labels` | **1 passed, 56 deselected** |
| `node --check web/app.js` | OK (rc 0) |
| `node tests/js/fc_trust_observability_labels_test.js` and `node tests/js/round1044_temporal_factcheck_ui_test.js` | `FC-TRUST-OBSERVABILITY-LABELS-OK` / `MCA20-TEMPORAL-UI-OK` (rc 0) |
| Release manifest + R04-04 QRNG matrix (`tests/test_release_manifest.py`, `tests/test_r04_04_qrng_matrix.py`) | **49 passed** (28.17s); first concurrent run showed one flaky timing failure in `test_moved_checkout_after_manifest_is_mismatch_with_both_shas` (`verified_running_checkout` instead of `mismatch`), isolated and combined rerun passed |
| Full `tests/test_webapp_js_unit.py` (baseline comparison) | **12 failed, 45 passed** — unchanged documented pre-existing failures (version 2.58.34/old grid/CSP/analytics); new FC-TRUST JS test passes |
| Version contract (`tests.version_contract.assert_version_contract`) | OK |
| Param registry `python tools/gen_param_registry_round1025.py --check` | **CHECK OK: реестр 768 == REGISTRY** (`param_registry.txt`) |
| `python -m compileall` changed Python files + `git diff --check` | OK (`compile_diff.txt`) |
| Product/protected diff audit vs base `58faeb54c` | `config/` only `APP_VERSION` line; no protected path changes (`integration_summary.txt`) |

## Boundaries and honest limitations

- No live Telegram, paid search, live model/vision providers, real Stars or
  production deployment were used in this release-preparation slice.
  Completed evidence is simulation/rendered-UI/local-test based:
  available-agent-model simulation R1–R4 + replay A1/A2/A14/H1_reverse and
  Playwright render at 1440x900/390x844/320x568 were already produced on the
  reviewed candidate (`plans/features/fc-trust-01/evidence/resume-2026-12-25/`).
- Independent predeploy review returned **READY_TO_SHIP**, no blockers
  (`REVIEW_PREDEPLOY.md`). Production deployment of
  `bad649365e67471ae4e5c03080ac1e919cf7257b` on branch
  `release/2.58.390-final` completed and verified healthy at version 2.58.390
  (`DEPLOY_FINAL.md`); schema unchanged v68, fresh verified v68 backup
  snapshot available, rollback target 2.58.389 `ab2b59349`.
- Remaining honest gaps from FC-TRUST map: FCT-175/FCT-223/FCT-224 stay
  PENDING (live providers/keys and full cross-subsystem regression not
  available in this slice), FCT-901/902/903/905 remain REVIEW until
  independent review/deployment, `entity_collision` stays `null`; trace
  diagnostics mode keeps technical status codes as global-admin diagnostics
  (nonblocking).
- Rollback: code-only rollback target is production 2.58.389
  `ab2b59349` (schema unchanged v68, no data migration/downgrade needed);
  previous base 2.58.388 `47aae4250`.
