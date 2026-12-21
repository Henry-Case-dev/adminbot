# P0-FC-PRODUCT-FIX — product defects fixed after merged B5 groups

- Branch: `feature/p0-fc-product-fix`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-PRODUCT-FIX-5703bd7e25b3-0e528348`
- Base (merged B5 groups): `eb48ae33713aa743f98922bca99f41307ca71702`
- Candidate: this commit on top of base (the commit containing this file).
- Owner constraints kept: no root/production/gateway/other-worktree changes,
  no prompts/personality/settings changes, no deployment, no new semantic
  dictionary/regex heuristics.

## Fixed product defects

1. **Validator precedence in merge (`merge_claim_coverage`, BUG1).**
   A part marked `validator_suppressed` by `apply_validator` now keeps the
   validator's non-positive verdict; coverage re-aggregation cannot lift the
   top/parts back to `supported`. Regression xfail removed:
   `test_factcheck_fc_r1_fix.py::test_validator_downgrade_wins_over_supported_parts`.
2. **Analytical/basis parts with empty evidence (BUG2).**
   When the model conclusion carries explicit `basis*` and the whole run has
   no server evidence, coverage supplies statuses/links but does not replace
   model analytical part text/verdicts (supported/refuted/insufficient);
   logical top and part verdicts remain consistent. Xfails removed:
   `test_factcheck_post_release_w1.py::test_contradiction_explained_not_uncertain`,
   `...::test_principle_vs_unverified_spec_separated`,
   `test_fc_trust_acceptance.py::test_s7_09_logical_basis_part_status_product_defect`.
3. **Resource telemetry (BUG3/#3/#7).**
   `run_semantic_retrieval` now emits effective `budget_seconds`, actual
   `refine_calls` (not 0), and per-claim `search_status`/`status_detail`/
   `gap_note` for deadline, product budget, rate-limit, timeout and provider
   failures; `ClaimCoverage.budget_exhausted` marks actually unchecked parts.
   Xfail removed: `test_factcheck_resources.py::test_outcome_reports_effective_budget_and_refine_count`,
   `test_fc_trust_acceptance.py::test_s7_09_refine_calls_metric_product_defect`.
   Strengthened existing mixed-attempts test to assert cause-specific gap
   markers; added per-claim deadline/budget regression in P0 semantics.
4. **Per-claim mixed-subject provenance/anchors (#4).**
   Semantic scope `request_claims` carries server provenance `source=user_request`;
   in a mixed subject only the request-attributable claim gets the request
   message/author anchor and `source=user_request`. A material phrase sharing
   words with the request remains material-only (`anchor=None`, no request
   author/source). Xfail removed:
   `factcheck_acceptance/test_s17_subject_acceptance.py::test_material_phrase_shared_with_request_is_not_anchored_to_user`;
   migrated mixed/subject tests updated to verify per-claim anchors.
5. **Off-topic public source links (#5).**
   `build_presentation` publishes only links relevant to verified claims
   (displayable support/refute/qualify evidence, citation ids, or explicit
   verified refs) when claim coverage exists. Orchestrator envelope/fallback
   paths also drop URLs whose only model assessments are
   no_relation/context/unknown; internal EvidenceMap provenance is preserved.
   Xfail removed:
   `test_fc_trust_acceptance.py::test_s7_06_off_topic_source_link_not_published_product_defect`.
6. **Provider publication date precedence (#8).**
   `run_semantic_retrieval` keeps provider pack `published_at`/source when an
   opened page lacks HTML date metadata (page date still wins when present;
   no date remains honest unknown). Xfail removed:
   `test_fc_trust_acceptance.py::test_s7_01_provider_publication_date_preserved_product_defect`.
7. **Sensitive-quote structural guard (#9).**
   `merge_claim_coverage` restores the FCT-113/FCT-192 guard: a claim with
   `assertion_signal=yes` and structurally unresolved `assertion_kind` cannot
   become positive; verdict/part are `insufficient_evidence` and
   `uncertainty.assertion_kind_unknown` is set. Xfail removed:
   `test_fc_trust_assertion_kind.py::test_sensitive_quote_without_attribution_is_not_supported_product_defect`.
8. **Active tool-route capability (#10).**
   Active semantic stages of `FactCheckService.check_claim`/`check_claim_envelope`
   (scope, evidence assessment, analyst/validator JSON, writer verification)
   route through the existing `_invoke_llm`/`chat_with_tools` tool-loop when
   `tool_router` + `chat_id` are present; orchestrator passes `chat_id` when
   supported. No fixed iteration/context/cost limit added; actual router dispatch
   verified in `test_p0_r05_fc_semantics.py::test_active_semantic_path_dispatches_tool_router_tools`.
9. **STOP_NO_PROGRESS owner contract (#11).**
   Empty provider result path restored to `STOP_NO_PROGRESS`, distinct from
   `STOP_PATHS_EXHAUSTED` (some results but insufficient) and provider failure
   (`rate_limit`/`provider_timeout`/`providers_unavailable`). Migrated test
   updated back to owner contract.
10. **Formal nav/footer cleanup (#13).**
    `extract_full_document_text` removes HTML5 `<nav>`/`<footer>` landmark
    markup before extraction (formal tag structure only; no text heuristics).
    Covered by `test_extract_full_document_text_drops_formal_nav_boilerplate`.

Round3 fixes rechecked unchanged (independent repro): numeric unit conversion
1 км ↔ 1000 м, non-year 4-digit with `м` not treated as year, foreign object
`Компания-конкурент`/`Завод` rejected, measurement 42 messages accepted / 43
rejected; renderer preserves segment spacing and blocks foreign URL; verify
payload includes full support `TAIL_CAVEAT` plus uncertainty/search boundary;
aggregator without trace yields no synthesized `provider_calls` and
`provider_trace_unavailable`.

## Independent repro output

`PYTHONPATH=. /scratch/r05-venv312/bin/python plans/features/r05-fc-p0/evidence/product-fix/repro_product_fixes.py > plans/features/r05-fc-p0/evidence/product-fix/repro_product_fixes.txt`

Key lines:
- `assessment 1km vs 1000m: None`; `writer 1000m unbound: ()`
- `Компания-конкурент ... unbound: ('10',)`, `Завод ... unbound: ('10',)`
- `measurement 42: () 43: ('43',)`
- renderer `... — пересказ. Second sentence.`, `glued: False`, `evil url: False`
- `verify full evidence: True caveat+boundary: True`
- `provider_calls: () search_status: provider_trace_unavailable`
- `validator precedence top/parts: insufficient_evidence ['insufficient_evidence']`
- `analytical basis preserved: mixed [('c1', 'refuted')]`
- `sensitive quote guard: insufficient_evidence True`
- `mixed material anchor: {'anchor_tg_message_id': None, 'author': '', 'source': ''}`
- `budget_seconds/refine: 120.0 1`; `provider date preserved: 1793318400 provider`
- `public links: ('https://example.org/good',)`

## Tests (exact commands and results)

- Merged B5 34 modules + P0 semantics + live tests:
  `/scratch/r05-venv312/bin/pytest -q <34 modules> tests/test_p0_r05_fc_semantics.py tests/test_p0_r05_fc_live.py`
  → **860 passed, 9 skipped** (`pytest_merged_groups.txt`).
- Affected factcheck glob (56 modules: `test_*factcheck*.py`, `test_fc_*.py`,
  `test_r05_fc_factcheck.py`, `test_p0_r05_fc_semantics.py`,
  `test_*temporal*.py`, `tests/factcheck_acceptance/test_*.py`):
  → **1224 passed, 23 skipped** (`pytest_affected_factcheck.txt`).
- Adjacent non-factcheck search/role-routing suite
  (`test_search_aggregator.py`, `test_search_short_tokens.py`,
  `test_search_source_dates.py`, `test_mem08_search_read_model.py`,
  `test_factcheck_role_routing.py`) → **118 passed** (`pytest_adjacent.txt`).
- Live search boundary:
  `ADMINBOT_P0_FC_LIVE_SEARCH=1 pytest -q tests/test_p0_r05_fc_live.py::test_live_search_boundary`
  → **1 passed** (`live_search_pytest.txt`, real DDG boundary).
- `compileall -q services tests` exit 0 (`compileall.txt`); `git diff --check`
  exit 0 (`diff_check_worktree.txt`).
- All 10 strict xfail product markers removed from the tests; corresponding
  tests pass normally. No module-level `P0-OBSOLETE-LEGACY-TESTS` skip remains.

## Justified skips / residuals

- Per-test skips retained only where a concrete prerequisite/replacement is
  documented: 6 old `test_rlr_factcheck_numeric_stage.py` legacy-report tests
  replaced by structured semantic contract tests; 10 old StepLLM-protocol tests
  in `test_evol_factcheck_critical.py` replaced by P0 semantic tests; live
  Telegram/model tests require external configured environment. No module-level
  skip.
- Real-model §5 remains externally blocked in this container:
  `blocked: no product LLM configuration (base_url/api_key/model)`
  (`live_model_pytest.txt`); no fake PASS claimed.
- Outside this task's merged 34-module/affected set, pre-existing old-contract
  `tests/test_evol_fc_evidence_style.py` still fails against removed heuristic
  APIs (untouched, not part of the B5 migration groups). No deploy/finish.
