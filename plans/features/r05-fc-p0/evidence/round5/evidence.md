# P0-FC-ROUND5 — four strict xfail product defects resolved

- Branch: `feature/p0-fc-round5`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-ROUND5-be1e52a2cdf0-57254267`
- Base/HEAD: `f0438f7467348cfb55246b79e162598db548d151`
- Candidate: this commit on top of base.
- No deploy/finish; no prompts/personality/settings changes
  (`prompts_settings_unchanged.txt` empty diff).

## Fixes

1. **B1 bare 4-digit count / `мм` unit / model-owned numeric binding.**
   - Product root cause was already replaced in base by round4-mech structured
     numeric attestation (`validate_writer_numeric_attestation`, unit aliases
     `сообщений`→messages, `мм`→mm; no lexical year/stem gate).
   - Round5 migrated the controlled model boundary in
     `tests/test_rlr_factcheck_numeric_stage.py::_NumericLLM` to the current
     structured verifier contract: it returns `numeric_bindings` for
     server-owned `number_mentions` referencing verified claim
     `numeric_assertions` (`assertion_id`, full tuple, unit conversion).
   - Removed strict xfails from `test_validated_numbers_keep_writer_text` and
     `test_supported_verdict_with_validated_numbers`; both preserve valid
     Writer text (`1 200 сообщений`, `120 мм`) with one
     `semantic_verify_writer` call and no repair.
   - Added negative regression
     `test_wrong_unit_or_currency_number_not_published` (1200 долларов vs
     1200 сообщений; 120 м vs 120 мм): unbound number triggers repair,
     draft is rejected, verified-only fallback is published.

2. **Critique section OFF ignored active `verified_blocks`.**
   - `factcheck_orchestrator._apply_critique_section_setting` now strips the
     critique section from `verdict_text` **and** from
     `uncertainty["verified_blocks"]` text while preserving claim/evidence
     IDs/links. `factcheck_renderer._serialize` also applies the same split
     to verified blocks when `allow_critique=False` (direct renderer
     boundary).
   - Facts and sources remain visible; master `flags.factcheck_enabled`
     untouched; regression checks both persisted-verdict and direct-render
     paths.

3. **Provider/timeout `status_detail` masked by `no_relation` assessments.**
   - `factcheck_planner.run_semantic_retrieval` technical classification now
     keys on absence of actual `evidence_items`, not on presence of any
     model assessment (`cavs`). `no_relation`/`unknown`/numeric-rejected
     assessments for other claims' documents no longer mask
     provider/timeout/deadline/rate-limit/cancel failures.
   - `status_detail`, `search_status`, `outcome`, and `gap_note` remain
     consistent; added provider-timeout regression alongside provider-error.

## Verification

- Target four tests + new negatives: `pytest_round5_four.txt` →
  **7 passed** (no xfails remain in target files).
- Round5 target files: `pytest_round5_target.txt` → **140 passed**.
- Affected 56-module factcheck glob (excluding live):
  `pytest_affected_factcheck.txt` → **1250 passed, 7 skipped**.
- Round4 defect repro after fixes: `repro_round4_defects_after.txt`
  (1200/120 unvalidated empty; measurement wrong units rejected; critique
  heading absent; provider status_detail=provider_error with technical gap).
- `compileall -q -f services tests` → exit 0 (`compileall.txt`).
- `git diff --check` → exit 0 (`diff_check.txt`).
- Target files contain no `xfail` markers.

## Residual

- No deploy/finish performed; P0 §5 live real-model acceptance remains
  outside this container/mechanical round.
- Correction after independent round4 review: this evidence's "No known
  residual for the four listed defects" claim was premature. Residual gaps
  in B1–B4 (prefix/symbol currency, percentage points, unknown units,
  formal dates/negative sign, pure-critique verified block, context masking
  of provider failure) were found by Reviewer and fixed in
  `feature/p0-fc-round6`; see `evidence/round6/evidence.md`. The round5
  `unvalidated_numbers`/`_NumericLLM` tests covered only a subset.
