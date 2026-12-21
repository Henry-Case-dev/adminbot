# P0-FC-ROUND6 — round4 review B1–B6 fixes

- Branch: `feature/p0-fc-round6`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-ROUND6-ca9f890c41c6-96cede7c`
- Base: `07df3523afdaadb4f7b4d0955f4300dac866f878` (round4 reviewed identity)
- Candidate: this commit on top of base. No deploy/finish; no prompts,
  personality, settings or AGENTS changes (`prompts_settings_unchanged.txt`).

## Fixed blocking findings

1. **B1 — numeric units/currency/p.p. (`services/factcheck_semantics.py`).**
   - `numeric_mentions` now parses prefix and suffix currencies (`$`, `€`,
     `₽`, `£`, currency codes) and combined units (`$658 млрд` → `$ млрд`),
     percentage points phrases (`процентных пунктов`, `п.п.`,
     `percentage points`) as canonical `pp`, distinct from `%`.
   - Removed startswith/stem prefix unit canonicalization: unit forms are
     exact aliases; `_unit_canon("процентных")` is no longer `%`.
   - `_mention_matches_binding` requires explicit matching units: a missing /
     unknown mention unit cannot match a non-empty binding unit; `%` and `pp`
     are distinct; currency/unit conversion remains exact (`1 км ↔ 1000 м`).
   - Active path rejects `$10`, `€10`, `10 ₽`, `10 футов`, `10 процентных
     пунктов`, `10 п.п.` against percent and accepts matching-currency/pp
     assertions; regression coverage added in
     `tests/test_p0_r05_fc_round4_numeric.py`.

2. **B2 — formal dates and negative sign (`services/factcheck_semantics.py`).**
   - Dot/ISO dates (`18.12.2026`, `2026-12-18`) are formal date tokens: they
     never take a following unit word (`доллар`, `года`) and are handled by
     period/date matching by value, not Decimal numeric comparison.
   - Negative sign normalization: `(value=10, sign="-")` and
     `(value=-10, sign="-")` compare by magnitude + semantic sign; positive
     magnitude text `10%` and explicit negative literal `-10%` are both
     accepted under `sign="-"`; negative literal under `sign="+"` is rejected;
     sign/value conflicts (`value<0` with positive sign) are rejected.
   - Added active regressions for date followed by unit-like words,
     punctuation dates, magnitude+signed forms, negative literal, and foreign
     date period rejection.

3. **B3 — critique OFF pure-critique blocks.**
   - Added `factcheck_renderer.strip_critique_block` returning empty body with
     `had_critique=True` for a block consisting only of the critique section.
   - `_apply_critique_section_setting` and renderer `allow_critique=False`
     now drop pure-critique verified blocks and strip mixed fact+critique
     blocks while preserving fact blocks, claim/evidence IDs, caveats,
     sources and the module master toggle.
   - Single/multi-block and direct-renderer regressions added.

4. **B4 — provider failure masked by context documents.**
   - Planner technical precedence now uses only actual proof evidence
     (`support/refute/partial`, opened); `context/background_only` docs no
     longer suppress provider/timeout/deadline failures.
   - `search_status`, `status_detail`, `outcome`, `gap_note` are consistent:
     context + failed provider → `provider_failed / provider_error /
     not_checked_technical / технический сбой`.
   - Added context-masking regression; reviewer `probe_provider_context.py`
     now reports identical technical result for `no_relation`, `unknown`,
     `context`.

5. **B5 — Law 01 active substring provenance heuristic.**
   - Removed `_is_request_unit` substring containment from
     `factcheck_planner.py`; request anchor now comes only from server/model
     provenance `source=user_request` (or explicit request-origin subject).
   - Removed substring matching from `_matching_item` (exact normalized
     identity only in blocked/no-scope fallback).
   - Updated mixed-subject test fixtures to carry explicit
     `source=user_request` provenance and added negative test proving
     substring-equal claim/request text without provenance is not anchored.
   - Added precise owner citations for `is_referential_claim`
     (`plans/features/add-tr/source-add-tr-2026-10-19.md` §ADD-TR.3 item 2 +
     `review-tr-fix2.md` §2 boundaries), suitability
     (`plans/owner_inputs/2026-10-31-asap-fc-admission.md`), and removed
     unused `_NON_DIRECT_NOTE`.

6. **B6 — W17 related tests.**
   - `test_er54_two_phase_statements_are_never_one_proposition` migrated to
     model-owned `SemanticScope` metrics (plus explicit no-scope fallback
     returns empty lexical metrics).
   - `test_er54_same_phase_contradiction_is_still_flagged` migrated from
     removed `_ClaimRun`/`_finalize_claim` to real `build_retrieval_plan` /
     `run_retrieval` with controlled external search/fetch/assessor, asserting
     `CLAIM_OUTCOME_CONFLICTING`/`contradictory_evidence` and refute-only
     `CLAIM_OUTCOME_REFUTED`.
   - `tests/test_evol_w17_small_canon_reqs.py` → **15 passed**.

## Nonblocking fixes

- Measurement attestation now validates binding `metric` (wrong metric
  rejected); source_number evidence ID must be linked to a current claim
  when `claim_evidence_map` is present (unlinked evidence rejected).
- Full-range evidence hygiene: stripped trailing whitespace from
  `plans/features/r05-fc-p0/evidence/round4-tests/pytest_voice01_baseline.txt`;
  corrected round4-mech/round5 evidence claims about prior residual coverage.

## Verification

- Reviewer `probe_round4.py` re-run: `probe_round4_after.txt` (all negative
  currency/unit/pp/unknown cases rejected; date and `-10%` cases accepted;
  pure critique block removed in orchestrator+renderer; provider context fixed;
  structural validator checks K).
- Reviewer `probe_provider_context.py` re-run:
  `probe_provider_context_after.txt` (context no longer masks provider error).
- Affected 56-module factcheck glob (excluding live):
  `pytest_affected_56.txt` → **1264 passed, 7 skipped**.
- Focused round6 suite (W17 + residual 4 + semantics + numeric + subject +
  search): `pytest_focused_round6.txt` → **435 passed**.
- W17 exact: `pytest_w17.txt` → **15 passed**.
- Extra related modules: `pytest_extra_related.txt` → **81 passed**.
- `compileall -q -f services tests` → exit 0 (`compileall.txt`).
- Worktree `git diff --check` → exit 0; full-range checks recorded after
  commit (`diff_check_full.txt`).
- Protected paths unchanged (`prompts_settings_unchanged.txt`).

## Residual

- No deploy/finish performed.
- **B7 runner/§5 live acceptance** from round4 review is not part of this
  assigned B1–B6 code-fix round and remains open: real-model A1–A14/B1–B8
  matrix is not run in this container (`has_product_llm=False`); runner
  production-equivalent ToolRouter/memory wiring, A11 Vision path and live
  material staging remain for the §5/live lane.
- Pre-existing `test_asap_fc_voice01_verbalizer.py` baseline debt (6 failures
  at base) was not changed by this candidate.
