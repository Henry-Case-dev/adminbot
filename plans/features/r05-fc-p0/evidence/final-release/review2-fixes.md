# Independent review2 blocking defects — fixes and targeted recheck

- Branch: `feature/p0-factcheck-release`
- Base before recheck: `93e6916cbf9a5fa31899ece463548cb734d1b0e2`
- Previous code candidate: `f484925fd18d79b68115255b67a922a6eb829dbf`
- New code candidate: `a0d4a05e1ea052026dc3276ef2e57524bac37070`
- Scope: only the two blocking defects from
  `/workspace/adminbot/evidence/review-source-inputs-adminbot-p0/final-release-review2/validation.md`;
  no deploy, no production/Telegram/gateway mutation, no prompt/personality/
  Style/settings changes, no fitted examples, no matrix/platform expansion.

## Defect A — free-text basis placeholder changed verdict

**Root cause:** `_basis_marked` treated any alphanumeric `uncertainty.basis*`
string (including `none`, `N/A`, `unknown`, `null`, `0`, `x`, arbitrary label)
as an authoritative formal basis. `merge_claim_coverage` then enabled
`preserve_analytical` globally, copying a contrary model part onto a claim
with confirmed external evidence and overriding the top-level aggregate.

**Fix:**
- Added shared formal validator
  `services/factcheck_semantics.py::structured_basis_claim_ids` /
  `structured_basis_marked`: only `uncertainty["basis"]` as a structured
  object `{"kind": <closed formal kind>, "claim_ids": [...]}` is decision-
  relevant; free-text basis strings/labels/placeholders are descriptive only
  and never alter a verdict. `service`, `temporal_factcheck` and
  `derive_execution_state` all use this one validated helper.
- `merge_claim_coverage` now computes a per-claim structural external-evidence
  check (coverage evidence, bound citations, model bound refs/quotes,
  confirmed/refuted/conflicting/partial outcome, or claim-linked evidence
  rows). A structured basis applies only to listed claims with **no** external
  evidence; it cannot override confirming/refuting external coverage, and the
  top-level basis override requires every run claim to be in the structured
  basis scope and free of external evidence.
- `_downgrade_unbacked_positive` also accepts only validated structured basis.
- Structural conflict rule: coverage `refuted` + model `mixed` now follows
  structural refuted coverage (cautious `insufficient_evidence` still
  preserved; coverage `supported` + contrary part still limited to
  `insufficient_evidence`; both-sided `mixed` preserved).
- Superseded basis-string tests were migrated to the structured contract or
  updated to assert the new restriction (external evidence cannot be
  overridden).

## Defect B — non-Latin/Cyrillic Writer content discarded

**Root cause:** after service-token removal, `strip_service_tokens` rejected
the cleaned text whenever `re.search(r"[A-Za-zА-Яа-яЁё]", cleaned)` failed.
Georgian/Chinese/Arabic/Greek (any non-Latin/Cyrillic script) content became
empty whenever a service token/container/word cleanup triggered, including on
the active Writer/HTML/plain/delivery seam.

**Fix:**
- Removed the alphabet whitelist. “Service-only/empty” is now decided with
  the existing formal formatting-separator rule
  (`factcheck_semantics.is_formatting_separator`): only empty/punctuation/
  whitespace remainder after removing actual service markers is rejected.
- Service cleanup removes containers, tags, field assignments, enums, service
  IDs and OCR markers; bare English words `claim/part` are no longer stripped
  from real prose. A paired service label+ID (`claim c1`, `part p2`) is
  removed as one service token. Pure punctuation input is left as formatting.
- Added focused tests for Georgian, Chinese, Arabic and Greek content with
  service tokens/containers and for the full Georgian Writer path including a
  stray `ev-1` token; accepted Writer content is delivered, not replaced by
  fallback.

## Targeted verification

- `pytest_review2_targeted.txt`: **346 passed, 7 skipped** over the new
  release contract + prior P0/factcheck regression/merge/verifier/renderer/
  finalization/acceptance suites.
- Additional direct-dependency batch (`test_fc_trust_relation_binding`,
  `_retrieval`, `_assertion_kind`, `fct221_r3_top_refuted`,
  `live_fix5`, `live_fix6`): **135 passed**.
- Independent Reviewer probe script replayed read-only:
  `review2_probes_recheck.txt`: **22 passed, 0 failed** (both previously
  failing defects and all other probes pass).
- `compileall_review2.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe_review2.txt`: `seal_integrity()=={}`; fingerprint
  `f2fcbcef6056`; `prompt_diff_check_review2.txt`: no prompt/personality/
  Style/settings changes in this recheck.
- `scenario_audit_review2.txt`: added-line hidden/run4 scenario term scan 0
  hits.
- `diff_check_review2.txt`: `git diff --check` clean.

## Residual / external limits

- No live paid/provider model calls or full 17-case matrix in this recheck
  (owner release decision; external LLM/Vision residuals remain separate).
- Structured formal-basis field is now a technical service contract for
  structured producers/tests; existing model prompts were not changed per
  scope, so free-text model `basis` notes no longer affect verdicts (they
  remain descriptive caveats). Live semantic quality/live provider status
  remains unverified here.
- Non-blocking residual from review2 remains documented: `SafeFetcher.
  stream_to_file` non-2xx relies on downstream validation; not part of the
  two blocking fixes and not changed here.
