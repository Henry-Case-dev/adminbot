# FCT-192 S4/U2 Corrective Evidence

Date: 2026-11-29

## Candidate basis

- Reviewed parent: `d483b98f930cb9f2e3c7bcabe4602b85b730ba93`
- Original parent: `04b8486f64b98bee5fd20dd767172add2ea4e96c`
- APP_VERSION: `2.58.276`
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fc-trust-01-5efb63338e2a-4b7ba59b`
- Reviewer findings addressed: `FCT-192-U2-F1`, `FCT-192-U2-F2`.

## Corrections

`number:<metric>+<unit>` is now accepted as a metric binding only when the
current `ClaimUnit` has both existing quantitative `metrics` and `units`.
Numeric material in a qualitative claim therefore cannot replace a contained
quote and downgrades to `insufficient_evidence` with `gap_note`.

For `mixed`, support and contradiction are validated independently. A metric
binding on one side and a contained quote on the other preserve `mixed`; a
missing or invalid binding on either side still downgrades. The additive field
remains `metric|quote|""`, with heterogeneous valid bindings represented by
`quote` as the conservative combined value.

## Verification

- Focused `tests/test_fc_trust_relation_binding.py`: `45 passed`.
- Adjacent FCT suites (`test_fc_trust_verdict.py`,
  `test_fc_trust_assertion_kind.py`, `test_fc_trust_s1_contract.py`,
  `test_fc_trust_retrieval.py`): `140 passed`.
- `py -3 -m compileall -q services/factcheck_service.py tests/test_fc_trust_relation_binding.py`: passed.
- `git diff --check`: passed after removing one test-line trailing space.
- Forbidden-surface check: candidate changes remain limited to the two
  authorized code/test files and bounded evidence under this directory.

Review and production delivery remain outside this assignment.
