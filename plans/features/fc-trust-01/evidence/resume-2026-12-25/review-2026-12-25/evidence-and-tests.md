# Round 3 tests / labels / evidence honesty — FC-TRUST-01

Candidate HEAD `a8147549ef683afa8c1da989d1f6d4737325f9cb`, product `b5d1dda523413798a09799954b6c2e23e9d7e0a4`.

## Tests

- Focused 6 files: **55 passed, 7 skipped, 2 warnings in 11.17s** (exit 0), `checks/fixed2/pytest-focused.txt`.
- Targeted JS pytest `-k fc_trust_observability_labels`: **1 passed, 56 deselected** (exit 0), `pytest-js-targeted.txt`.
- `node --check web/app.js`: exit 0 (`node-check.txt`); `node tests/js/fc_trust_observability_labels_test.js`: `FC-TRUST-OBSERVABILITY-LABELS-OK` exit 0 (`js-fc-trust-labels.txt`).
- Full `tests/test_webapp_js_unit.py`: **12 failed, 45 passed** (exit 1), matches documented unchanged baseline (`pytest-webapp-js-full.txt`).

## Label mappers vs backend codes

- `web/app.js:34260-34304`: added `temporalPartReasonLabel` and `temporalProviderFailureReasonLabel`; aggregate uses them for `ed.part_reasons` and `ps.failure_reasons`; unknown values → neutral `другая причина`, never raw key.
- Coverage checked against backend sources: planner `CLAIM_STATUS_*` (`verified/refuted/partial/no_relevant_sources/evidence_insufficient_for_exact_number/evidence_conflicting/source_extract_failed/provider_error/deadline_exceeded/search_not_started/claim_unidentified/source_unreadable/provider_timeout/rate_limit/resource_limit/cancelled`), `CLAIM_OUTCOME_REASON` values (`contradictory_evidence/deadline_exceeded/provider_unavailable/source_missing/insufficient_evidence`), `no_relation`, `not_attempted`, `source_failed`, plus provider `level_failure_reason` values (`irrelevant_results/empty_results/rate_limit/timeout/provider_error`) and trace reasons (`budget`, `low_overlap_fallback`, `provider_unavailable`). All mapped; independent probe 24+8 codes no bad, unknown fallback asserted.
- No scenario/topic/example branching; maps are static code→Russian label tables. Minor wording note: provider `budget` → «не хватило времени на запрос» matches `timeout_budget` exhaustion in `search_aggregator._left()`; not misleading in current code.

## Docs/map honesty

- `b5d1dda52` diff: only `web/app.js` + `tests/js/fc_trust_observability_labels_test.js`; `a8147549e` diff: only docs/evidence/map (README/reconciliation/raw/ui-render/map); no protected paths.
- Reconciliation/README updated to candidate `b5d1dda52`, note Reviewer NEEDS_FIXES visual-quality reason labels fixed, statuses remain REVIEW/PENDING. Binding scope explicitly lists 4b1e and b5d follow-ups and says no factcheck/aggregate logic changes.
- Map statuses unchanged: 161 items — `PENDING 58, REVIEW 54, VERIFIED 40, READY_FOR_LIVE 9`; FCT-901/902/903/905 remain `REVIEW`; no inflation. Binding `candidate_commit=b5d1dda52`, `previous_candidate_commit=e8f3c253b`; all 13 `evidence_refs` sha256 match actual files (0 mismatches).
- Available-model files unchanged since previous verified `e8f3c253b`; README updated only. No new live LLM/search re-run performed this round.
