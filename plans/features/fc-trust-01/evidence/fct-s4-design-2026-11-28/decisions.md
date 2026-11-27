# FCT-S4 decisions (Orchestrator, 2026-11-28)

Source: `s4-design.md` sha256 `3afe70294ff357aa568a4c92b8ebaea2808fcefbb29824518cb68dc65c6c8c9d`.
These are dispatch decisions, not new acceptance criteria; the owner-backed rows stay in the requirements map.

- **D1 — accepted.** The fact-check `assertion_kind` axis is added to `ClaimUnit` (additive, closed set, structural
  assignment only). This is already implemented in the S1 candidate `c55b0ddb4` (branch
  `fix/fct-s1-contract-gaps-2026-11-28`), which is in re-review; the S4 unit must build on it and must not introduce a
  second taxonomy or reuse the memory `assertion_kind` values.
- **D2 — accepted.** `publication_kind` is a separate axis on `ClaimEvidence` rather than an extension of `source_kind`,
  so the existing four source kinds keep their meaning and the new values stay additive.
- **D3 — accepted.** `execution_status` lives on `CheckedVerdict` and is produced by the orchestrator, not inside
  `TemporalVerdict`, so the technical state is one value per run and is available to the renderer.
- **D4 — accepted.** The S4 write scope is widened to the real seams: `services/factcheck_orchestrator.py`,
  `services/factcheck_planner.py`, `services/factcheck_renderer.py`. `evidence_policy.py` and `relation_evidence.py`
  stay out of this slice. One writer per file at a time; U1 and U2 do not overlap on a file, U3 starts after U2 freezes
  the verdict shape.
- **D5, D7, D8 — held for the S4 builder evidence.** The builder must not invent behaviour here: FCT-504 parity is
  proven on the existing envelope path, `snippet_only` support for attribution claims stays disallowed until evidence
  says otherwise, and no search backoff is added (LLM retry/backoff unchanged).
- **D6 — open release check.** The effective production value of `FACTCHECK_PIPELINE_V2_ENABLED` must be recorded at the
  next release handoff, together with parity in the opposite state; the factory default `False` alone is not evidence of
  production behaviour.

The P0 defect noted in the design (`CLAIM_OUTCOME_PARTIAL` mapped to `mixed`, so a one-sided partial produces a false
top-level `mixed`) is the first U2 unit and must be fixed before any publication-facing change.
