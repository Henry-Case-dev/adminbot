# P0-FC-LIVE-FIX2 — independent review fixes

- Branch: `feature/p0-fc-live-fix2`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX2-47d496934889-f0c2980e`
- Base: `de1baa6b208b6e2bc36ec0940b79ead3baa2773e`
- Code candidate: `3fbb426071a59c23a30af47fc5456cc362bedf36`
- Prior code lineage: `33a27b8d6b703823ad7210b8b349a99cca3daad3..de1baa6b2`
  (`a56e74134` code candidate of live-fix).
- Scope: only this worktree/branch; no deploy/finish, no production/Telegram/
  gateway access, no paid live calls in this round, no prompts/personality/
  Style/settings changes.

## Blocking findings resolved

1. **B1 runtime crash in formal-date numeric check.**
   `services/factcheck_semantics.py`: compiled `_DATE_PATTERN_RE` and replaced
   `_DATE_PATTERN.findall` with regex substitution in
   `_canon_source_text_dates`. Conflicting formal/ISO/dot source dates for
   `kind=date` now return `numeric_not_in_specific_source` (support/partial)
   instead of raising `AttributeError`. Added direct support/partial ISO+dot
   regression and real `run_retrieval` regression in
   `tests/test_p0_fc_live_fix.py`.

2. **B2 writer numeric-attestation global bypass.**
   Removed the global `_mention_verified_without_binding` scan of all claims/
   evidence and absolute value/unit matching. New unbound verification is
   strictly scoped:
   - model semantic binding required for quantitative/source numbers
     (object/metric/sign/period/translation/paraphrase; computed assertions
     require explicit assertion binding and server operand recomputation);
   - unbound mentions allowed only as own temporal values (year/date or a
     generic natural-language day+month+year phrase) from the specific cited
     claim's structured temporal assertion/period or cited linked evidence
     period field, with segment scoping (`segments` passed from active and
     legacy paths) and no cross-claim/cross-evidence scans;
   - direct calls without segments only consider an unambiguous single claim/
     evidence scope;
   - wrong subject, negative literal under positive sign, foreign claim/evidence
     numbers, and wrong computed operand/result now reject into repair/no
     publication; valid own year/date, natural-language date, explicit
     assertion binding, source-number binding, translation/paraphrase remain
     accepted.
   Tests added in `tests/test_p0_fc_live_fix.py` (direct validator scope/sign/
   foreign/computed positives+negatives) and
   `tests/test_p0_r05_fc_round4_numeric.py` (four active-path bypass repros +
   positive own unbound year), plus explicit documentation and a test for the
   model-owned no-contract quantitative scope boundary in
   `numeric_claim_problem`.

3. **B3 quantity/count sign contract.**
   `validate_numeric_assertion` now requires `sign` for `quantity` and
   `count` (all quantitative kinds), and `_effective_sign` no longer defaults
   omitted sign to `"="`. Signless quantity/count are invalid; positive (`+`)
   and equality (`=`) continue to pass when explicit. Tests cover quantity/
   count missing/present sign.

4. **B4 hidden/scenario-specific dates/terms in product comments/tests.**
   Removed hidden scenario dates from product comments and replaced
   scenario-specific dates in `tests/test_p0_fc_live_fix.py` with generic
   synthetic dates; audited all changed product/test files for scenario terms
   (none found, `scenario_audit.txt`). Generic tests remain independent and
   mechanism-oriented.

5. **B5 evidence hygiene / accurate counts.**
   Stripped trailing whitespace from
   `plans/features/r05-fc-p0/evidence/live-fix/pytest_voice01_baseline.txt`;
   corrected prior `evidence.md` and `diff_check_full.txt` wording to avoid
   inaccurate count/diff claims. Stored old run 1315 passed / 7 skipped,
   reviewer 56-file run 1313 passed / 7 skipped, and current 59-file run
   1320 passed / 7 skipped are explicitly distinguished by file set. Full-range
   `git diff --check` now exits 0 for `33a27b8d..HEAD`, `3325f1cc4..HEAD`,
   `821463451..HEAD` (`diff_check.txt`).

## Verification on code candidate `3fbb426`

- `pytest_affected.txt`: **1320 passed, 7 skipped** (59 affected
  factcheck/fc/temporal/search/acceptance/W17/prompt modules, excluding live;
  only pre-existing opt-in skips).
- `pytest_focused_pins.txt`: **112 passed** (`test_p0_fc_live_fix.py` 25,
  `test_p0_r05_fc_round4_numeric.py` 59, prompt-pin/expression/W17 28).
- `pytest_voice01_baseline.txt`: **6 failed, 34 passed** — same pre-existing
  baseline debt, no new failures.
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity {}`; factory fingerprint
  `2902440d653b` matches `FACTORY_SET_SHA256_12`; service prompt seals
  `factcheck.subject`, `temporal.analyst`, `temporal.validator` match.
- `diff_check.txt`: full-range diff-check ranges exit 0; protected paths
  (`config/settings.py`, `services/factcheck_prompts.py`, `prompts/`,
  `AGENTS.md`) empty diff; changed file list recorded.
- `scenario_audit.txt`: no hidden/P0 scenario terms in changed product/tests.
- Reviewer raw probe re-run: B formal-date conflict returns
  `numeric_not_in_specific_source` without exception; C unbound wrong subject/
  sign/foreign/computed all reject; signless quantity/count invalid. (The
  probe's final unrelated G section itself references a non-existent test
  constant; no product failure there.)

## Residual / not run

- No paid live calls or VPS smoke in this round (per instruction); prior
  smoke evidence and HTTP402 external blocker remain as recorded under
  `../live-fix/`. P0 §5 full acceptance remains NOT RUN; deploy/finish not
  performed.
- No protected prompt/personality/Style/settings changes; no new prompt seal
  changes.
