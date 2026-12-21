# P0-R05-FC B5 — old factcheck tests group A migration

- Branch: `feature/p0-fc-tests-a`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-TESTS-A-716d26e8d602-fa76a2cf`
- Base candidate: `d12b45ffa5fff151f70c6b6ea9803ad193d58bac`
- Scope: only the 9 assigned test modules + this evidence directory. No service,
  prompt, personality, settings or deployment changes.

## Result

Combined run (all 9 modules):

`/scratch/r05-venv312/bin/python -m pytest -q tests/test_factcheck_attribution_cfg06.py tests/test_factcheck_evidence_delivery.py tests/test_factcheck_fc_r1_fix.py tests/test_factcheck_finalization.py tests/test_factcheck_grounding_cove_round1021.py tests/test_factcheck_orchestrator_cfg06.py tests/test_factcheck_p0_fc.py tests/test_factcheck_post_release_w1.py tests/test_factcheck_post_release_w2.py`

→ **205 passed, 3 xfailed** (see `per_file_results.txt`).

- Module-level `P0-OBSOLETE-LEGACY-TESTS` skips removed from all 9 modules.
- No module-level skip remains; no tests deleted. 3 tests are `xfail(strict=True)`
  with concrete product-bug reasons and exact repro in
  `repro_product_defects.py` / `repro_product_defects.txt` (BUG1/BUG2).
- `compileall` on all 9 modules passed; `git diff --check` clean.

## Migrations per module

- `test_factcheck_attribution_cfg06.py` (24 passed): fake service provides
  `analyze_factcheck_scope` (controlled semantic scope boundary) so attribution
  thesis/participant-name privacy invariants are exercised through the active
  semantic planner/search path. Attribution detection/resolution/evidence tests
  unchanged.
- `test_factcheck_evidence_delivery.py` (12 passed): RecordingLLM answers active
  `semantic_scope_analyze` / `semantic_assess_evidence` /
  `semantic_verify_writer` steps; retrieval outcomes carry current-run provider
  trace + claim coverage; fallback adapter call located by step rather than
  first call. All evidence capacity/remainder/fallback/provenance invariants
  unchanged.
- `test_factcheck_fc_r1_fix.py` (24 passed, 1 xfailed):
  * semantic-query tests migrated from removed lexical planner query
    heuristics to controlled model semantic scope → active planner pass-through
    (meaning queries not raw slice, unsafe filtered, budgets honored).
  * relevance cascade tests migrated to P0 no-lexical-prefilter contract
    (non-empty provider result returned as ok; semantic model decides relevance).
  * offline replay uses controlled model scope/assessment/verification; active
    single-decomposition/evidence/verifier/merge/renderer remain real.
  * `test_validator_downgrade_wins_over_supported_parts` keeps original C1.9
    assertion and is strict-xfailed due to BUG1.
- `test_factcheck_finalization.py` (17 passed): RecordingLLM handles structured
  semantic steps; retrieval outcomes carry provider trace and claim coverage;
  model parts use server claim IDs; partial inventory expectation updated to
  structured claim coverage + technical boundary; legacy `check_claim` tests
  migrated through active semantic route; prompt seals/stage profile assertions
  updated to canonical structured route (no editor stage).
- `test_factcheck_grounding_cove_round1021.py` (11 passed): grounding tests
  exercise active `FactCheckService._finalize_text` (legacy single finalizer
  boundary, including tool-context anchors); CoVe reasoning tests exercise the
  active structured `check_claim` semantic route (`strip_reasoning_tags` still
  active; reasoning-only draft never published). Grounding validator unit
  coverage remains in `test_grounding_validator.py`.
- `test_factcheck_orchestrator_cfg06.py` (32 passed): fake service exposes
  controlled semantic scope and accepts `retrieval`; no_claim/routing/egress/
  observability invariants unchanged.
- `test_factcheck_p0_fc.py` (37 passed): old lexical planner query fixtures
  migrated to semantic scope fixtures; `_JsonLLM`/`_FailingVerbalizer`/fake
  service handle active semantic steps; retrieval outcomes carry provider
  trace; FC01..FC09, FCT-013, F1–F6, vision and real service-path invariants
  preserved; FC07 renderer fallback asserts both distinguishable parts without
  obsolete universal header.
- `test_factcheck_post_release_w1.py` (36 passed, 2 xfailed): fake aggregator
  reports real provider trace; RoutedLLM/BrokenValidatorLLM handle semantic
  steps; planner partial-success tests use explicit claim coverage + injected
  fetch; low-overlap test migrated to P0 no-lexical-filter contract; no-analysis
  payload accepts structured technical coverage boundary. Logical-analysis
  part-preservation tests keep original assertions and are strict-xfailed due
  to BUG2.
- `test_factcheck_post_release_w2.py` (12 passed): `_JournalLLM` handles active
  semantic steps; directive occurs exactly once (analyst system prompt only);
  canonical stage profile includes scope/verify with no extra directive layer;
  FC-06C cleanup invariants unchanged.

## Genuine product defects found (not edited; service code untouched)

Reproduced in `repro_product_defects.py`, output in `repro_product_defects.txt`:

1. **BUG1 — validator downgrade overridden by coverage merge.**
   `merge_claim_coverage()` rebuilds parts from `ClaimCoverage` (`confirmed` →
   `supported`) and calls `_aggregate_factual_verdict("insufficient_evidence",
   merged_parts)`, escalating a validator-corrected `insufficient_evidence`
   back to `supported` (violates C1.9 “validator downgrade not rolled back by
   aggregate”). xfail:
   `test_factcheck_fc_r1_fix.py::TestVapingReplayOffline::test_validator_downgrade_wins_over_supported_parts`.
2. **BUG2 — model analytical/basis parts replaced by empty-evidence coverage.**
   With provider failure/no evidence, `merge_claim_coverage()` replaces model
   parts carrying logical `basis` analysis (`refuted`/`supported` distinctions)
   with technical/insufficient coverage parts; top factual may remain `mixed`
   via basis override, but part-level content is lost. xfails:
   `test_factcheck_post_release_w1.py::TestEmptyEvidenceAnalysisContinues::test_contradiction_explained_not_uncertain`,
   `...::test_principle_vs_unverified_spec_separated`.
3. **BUG3 — direct envelope Writer verification uses wrong claim-id field.**
   In `FactCheckService._temporal_verbalize`, when claim coverage is absent,
   `verify_claims = list(tf.decompose_claim(env))` yields `ClaimPart` objects with
   `part_id`, but `allowed_claim_ids` reads `getattr(c, "claim_id", "")` → `{""}`;
   a valid model verification segment citing server claim id `c1` is rejected as
   `foreign claim_id c1`, so direct `check_claim_envelope()` without retrieval
   coverage always discards Writer text and publishes deterministic fallback.
   (Product orchestrator path normally supplies coverage, so tests supply
   coverage; direct repro in `repro_product_defects.py` BUG3.)

## Observed non-blocking behavior changes documented in migrated tests

- New semantic retrieval returns evidence refs in provider/candidate order (old
  `test_run_retrieval_ranks...` ordering by claim coverage count is gone); test
  now asserts exact per-source claim links/coverage and source kinds/dates.
- Renderer no longer emits universal “По утверждениям:” header even in fallback
  (fallback still distinguishes confirmed/insufficient parts and missing-link
  caveat). Old header assertion replaced with direct part/distinction checks.
- Search cascade no longer applies lexical relevance/low-overlap filtering or
  `low_overlap_fallback` trace reason; non-empty provider output is `ok` and
  relevancy is decided by semantic assessment downstream (P0-Law01).

## Commands

```bash
/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_factcheck_attribution_cfg06.py \
  tests/test_factcheck_evidence_delivery.py \
  tests/test_factcheck_fc_r1_fix.py \
  tests/test_factcheck_finalization.py \
  tests/test_factcheck_grounding_cove_round1021.py \
  tests/test_factcheck_orchestrator_cfg06.py \
  tests/test_factcheck_p0_fc.py \
  tests/test_factcheck_post_release_w1.py \
  tests/test_factcheck_post_release_w2.py
# 205 passed, 3 xfailed

/scratch/r05-venv312/bin/python -m compileall -q <9 modules>
git diff --check
PYTHONPATH=. /scratch/r05-venv312/bin/python \
  plans/features/r05-fc-p0/evidence/tests-a/repro_product_defects.py
```

## Resolution note

The 3 strict xfails reported above (BUG1/BUG2 plus BUG3) and the remaining
group defects were fixed at root in `plans/features/r05-fc-p0/evidence/product-fix/evidence.md`;
xfail markers were removed and all tests now pass normally.
