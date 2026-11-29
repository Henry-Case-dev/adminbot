# FCT-192 S4/U2 Builder Evidence

Date: 2026-11-29

## Candidate

- Exact parent: `04b8486f64b98bee5fd20dd767172add2ea4e96c`
- Base ref: `release/2.58.276`
- APP_VERSION at base: `2.58.276`
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fc-trust-01-5efb63338e2a-4b7ba59b`
- Scope: `services/factcheck_service.py`, `tests/test_fc_trust_relation_binding.py`

## Implemented contract

`merge_claim_coverage` now validates Analyst `evidence_quotes` against the
current run's cited `ClaimEvidence.note`, using NFKC, casefold, whitespace
collapse, and outer-quote normalization. Foreign, empty, non-contained, and
snippet-only quotes cannot bind a qualitative supported/refuted part and produce
`insufficient_evidence` with a human gap note. Quantitative evidence binds via
existing `number:<metric>+<unit>` basis; mixed parts require both sides to bind;
logical `basis*` remains an exception. `relation_binding` is additive and is
`metric`, `quote`, or empty. No renderer, EvidenceMap, URL, ID, prompt, stage,
flag, schema, or unrelated surface was changed.

## Verification

- Baseline exact-base `tests/test_fc_trust_relation_binding.py`: `32 passed`.
- Candidate contract and adjacent suites:
  `tests/test_fc_trust_relation_binding.py`, `test_fc_trust_verdict.py`,
  `test_fc_trust_assertion_kind.py`, `test_fc_trust_s1_contract.py`,
  `test_fc_trust_retrieval.py`: **183 passed**, 2 pre-existing pytest option
  warnings (`timeout`, `timeout_method`).
- `py -3 -m compileall -q services/factcheck_service.py tests/test_fc_trust_relation_binding.py`: passed.
- `git diff --check`: passed.
- Forbidden-file/product boundary scan: only the two authorized product/test
  files and this bounded evidence file changed.

Review and production delivery were not performed. No live chats, SSH,
network, IBM, QPU, or owner QA were used.
