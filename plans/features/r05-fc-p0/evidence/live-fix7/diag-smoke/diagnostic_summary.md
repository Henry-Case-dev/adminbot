# Diagnostic smoke on base `85d3dc83e` (not final-candidate acceptance)

Isolated VPS diagnostic wrapper ran 4 synthetic public cases on base commit
`85d3dc83ed62600b26d3327ba70687664aba4fc3` only, to inspect verifier/source
failure causes without production/Telegram mutation. Runner mechanics:
`status=completed`, 4/4 cases completed, runner temp removed afterwards.
Semantic/visual acceptance remains PENDING_INDEPENDENT_REVIEW; this is NOT the
full 17-case P0 §5 live matrix.

Captured here: per-case `diagnostics_<case>.jsonl`, structured case reports,
events, and sanitized runner stdout (`run_summary.json`).

## Observed base failures and owning fixes implemented on branch

- **A2_recheck**: first Writer verify flagged unsupported `1799` (Napoleon/
  Pushkin) and an evidence-link issue; repair removed it, second verify then
  flagged derived “восемь лет разницы”. Numeric replay exposed schema-default
  `operand_index: null` being misclassified as operand binding and formal date
  components rejected; fixed operand-kind detection, date components, and
  added model-owned `kind=calculation` derived arithmetic bindings + prompt
  contract.
- **A6**: Writer verify returned `ok=true` twice, but base numeric validation
  rejected member/period/source numbers (same-value different-context conflict,
  operand-null misclassification, formal date components). Those deterministic
  rejections are fixed; final replay of the base verifier output validates
  numeric attestation cleanly (`numeric_ok=True`, 0 defects).
- **A7**: retrieval opened CBR archive pages for 12/17/27 Jan 2024 but not
  the exact 01.01.2024/current-rate page; verdict was
  `insufficient_evidence`; repaired verifier answer dropped archive values
  and passed. Base lacked model-driven official-domain search, larger search
  result set, alternative cloud extraction fallback, and context-evidence
  citation verification; these are implemented generically on branch.
- **A14**: first Writer verify caught five real unsupported/contradicted
  claims from the draft; repair produced corrected answer, but second verify
  returned paraphrased/mismatched segments and no numeric bindings, which the
  parser correctly rejected (`segments_mismatch`, unbound numeric mentions).
  Branch adds mandatory verbatim support quotes, prompt reinforcement to copy
  `<answer_text>` verbatim, context-evidence linking, and renderer dedupe.

Raw diagnostic outputs are base evidence, not proof that final live cases pass.
