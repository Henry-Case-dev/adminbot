# P0-FC-LIVE-FIX4 — independent review fixes

- Branch: `feature/p0-fc-live-fix4`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX4-29d8f797d02a-f97a5553`
- Base: `3ec21aac13c1ff7b51034d34a4ed3143aa679041`
- Code candidate: `b73a82c1d7ae59b5281d7e757918f83ec5ebc1e3`
- Scope: only this worktree/branch; no deploy/finish, no paid live calls,
  no production/Telegram/gateway mutation, no prompts/personality/Style/
  settings changes, no fitted scenario terms.

## Blocking findings fixed

1. **B1 computed/source_number bypass.**
   In `validate_writer_numeric_attestation` the `source_number` branch now
   rejects any binding whose value matches a calculation assertion result or
   operand component for the referenced claim (including evidence-only bindings
   resolved through `claim_evidence_map`/linked/allowed claims). Correct
   computed answers require `kind=assertion` with `assertion_id`, operands and
   operation server recomputation; wrong computed values and foreign numbers
   remain rejected. Tests cover direct 12%/10%/2% substitutions, evidence-only
   substitution, valid assertion recompute and active `_temporal_verbalize`
   rejection into repair/no publication.

2. **B2 wrong sign with descriptive/unitless binding.**
   `_mention_matches_binding` now applies sign-conflict and sign-compatibility
   checks to every numeric kind before unit branches and no longer uses an
   unchecked `abs()` equality on the unitless/descriptive path. Non-assertion
   literal mentions cannot be bound with an opposite literal sign; descriptive
   unknown units remain unit-compatible but sign-strict. Tests cover direct
   `-237 голосов` vs positive `237` source and active Writer rejection/repair.

3. **B3 evidence-support period tokens.**
   Removed `_evidence_support_temporal_tokens` and its use as period proof.
   `kind=period/date` now verifies only claim periods/assertions or trusted
   evidence period fields (`published_at`/`event_at`/`date`, including
   canonical ISO date tokens for timestamps). Unrelated years and quantity
   numbers in evidence excerpts no longer satisfy period checks; own claim
   periods and cited evidence publication dates remain valid. Tests cover
   wrong/unrelated support year, `10%` as period, own claim period and
   evidence publication-date binding.

4. **B4 background_only inline proof citation.**
   Removed `background_only` from service claim-evidence verification maps
   (`_temporal_verbalize`, legacy verifier) and renderer `claim_ev_allowed`.
   Context/background evidence is not attached as inline proof citation to
   factual verified blocks or public proof links; only `supports`/`contradicts`/
   `qualifies` proof links are cited. Updated the previous test to assert the
   context URL is absent from rendered output, and added parser proof-map and
   direct renderer checks.

5. **B5 merge guard incomplete.**
   `merge_claim_coverage` now blocks basis-marked model parts of both
   `supported` and `mixed` verdicts from overriding server coverage with
   refuting/conflicting outcome when external evidence exists; top-level
   basis override remains blocked for `supported`/`mixed` under contrary
   coverage. Honest server contradiction/refutation is preserved. Tests cover
   refuted coverage + basis-mixed part -> refuted top/part and conflicting
   coverage + basis-mixed part -> mixed, plus existing basis/refutation paths.

6. **B6 whitespace-tolerant segments rendered glued.**
   Added `restore_segment_whitespace` in `services/factcheck_semantics.py`
   aligning verified segment texts to original answer character slices when
   only boundary whitespace differed; parser stores restored segment texts and
   renderer also reconstructs from original presentation text when blocks lack
   boundary whitespace. Active path and direct plain/HTML renderer tests assert
   actual rendered output preserves original spacing (no `10%в` gluing) and
   content changes still fail reconstruction.

## Verification (code candidate `b73a82c1`)

- `pytest_affected.txt`: **1375 passed, 7 skipped** over 63 affected
  factcheck/fc/temporal/search/acceptance/W17/prompt modules (including
  `test_p0_fc_live_fix.py`, `test_p0_fc_live_fix3.py`,
  `test_p0_fc_live_fix4.py`; only pre-existing opt-in skips).
- `pytest_focused.txt`: **168 passed** over focused live-fix/round4/prompt-pin/
  W17 modules.
- `pytest_voice01_baseline.txt`: **6 failed, 34 passed** — same pre-existing
  baseline debt unchanged.
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; factory fingerprint
  `f2fcbcef6056` matches `FACTORY_SET_SHA256_12`; registered prompt seals
  unchanged from base (no prompt/personality/settings changes in this round).
- `scenario_audit.txt`: changed product/tests files only; protected paths
  (`config/settings.py`, `services/factcheck_prompts.py`, `prompts/`,
  `AGENTS.md`) empty diff vs base; hidden/P0 scenario terms NONE.
- `diff_check.txt`: full-range and product/tests `git diff --check`
  base..HEAD rc=0.

## Residual

- No paid live calls or live matrix in this round (per instruction); full
  P0 §5 17-case acceptance remains NOT RUN/PENDING Reviewer after code PASS.
- A11 Vision provider HTTP 503 NOT_VERIFIED remains external; prior run2
  semantic/model residuals (A5/A8/A3/A12/H1 distinctions) require real live
  re-run for product acceptance; no fake PASS claimed.
- No deploy/finish performed.
