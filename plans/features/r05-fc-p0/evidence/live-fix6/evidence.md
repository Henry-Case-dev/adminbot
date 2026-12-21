# P0-FC-LIVE-FIX6 — formal operator/sign parsing for operand attestations

- Branch: `feature/p0-fc-live-fix6`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX6-ea317a3d0871-063af08b`
- Base: `a59b718d9b7e89ec7d248266eb9b7de546201522`
- Code candidate: `6ac0a5d4ec6303511a516128560ae2ea0e00117f`
- Scope: only this worktree/branch; no deploy/finish, no paid live calls,
  no production/Telegram/gateway mutation, no personality/Style/user prompt
  or settings changes, no fitted scenario terms.

## Root cause fixed

- Removed `_is_binary_operator_minus` (clause-wide lexical heuristic based on
  any preceding digit). `numeric_mentions` now performs formal token parsing
  of arithmetic operator/literal-sign syntax between adjacent numeric
  mentions: `binary_operator` (`+`/`-`) is recorded separately from
  `literal_sign`/`explicit_sign`/`value`:
  * `"12% минус 10% равно 2%."` -> mention `"минус 10"`: `value=10`,
    `literal_sign=""`, `binary_operator="-"`.
  * `"12% и -10% равно 2%."` -> mention `"-10"`: `value=-10`,
    `literal_sign="-"`, `binary_operator=""` (conjunction breaks expression
    shape; literal minus is preserved).
  * `"5% плюс -10% равно -5%."` -> mention `"плюс -10"`: `value=-10`,
    `literal_sign="-"`, `binary_operator="+"`.
  * Connectors/punctuation/base words keep literal sign; operators are only
    recognized in actual operand-operator-operand syntax.
- Operand attestation validation (`_operand_binding_problem` /
  `validate_writer_numeric_attestation`):
  * Literal negative `-10` cannot satisfy positive operand `10` or a
    non-negative binding sign; positive literal cannot take negative sign.
  * Signed arithmetic works when the calculation assertion operands include
    the negative operand (`[5, -10]`, `add` -> `-5`): signed binding
    (`value=-10, sign="-", operator="+", operation="add"`) and signed result
    binding are accepted after server recomputation; symbolic `"5% + -10%"`
    also accepted. Wrong literal sign for a negative operand rejects.
  * Binary subtraction still binds positive operands `12,10`; a negative
    binding sign on the subtracted positive literal rejects.
  * Mandatory operand fields enforced: missing `claim_id`, `sign`,
    `operation`, `assertion_id`, `operand_index`, `unit` (and missing value)
    reject.
  * All live-fix5 safeguards preserved: explicit computed result assertion
    binding required, operand-as-result/operands-only rejected, wrong
    value/result/unit/sign/operation/index/foreign claim/assertion,
    `source_number` computed-result substitution rejected; result-only phrase
    accepted.
- Minimal technical `WRITER_VERIFY_SYSTEM` schema/rule update only
  (unregistered prompt block; documented in `prompt_diff.txt`): adds optional
  `operator` field and clarifies mandatory operand fields and literal sign /
  binary operator semantics. Registered prompt seals and factory pin remain
  unchanged (`seal_integrity()=={}`, `f2fcbcef6056`).

## Verification on code candidate `6ac0a5d4ec6303511a516128560ae2ea0e00117f`

- `pytest_focused.txt`: **181 passed** over live_fix, live_fix3, live_fix4,
  live_fix5, live_fix6, round4 numeric, semantics, prompts-core, expression
  isolation and W17 prompt-pin tests.
- `pytest_affected.txt`: **1388 passed, 7 skipped** over 65 affected
  factcheck/fc/temporal/search/acceptance/prompt/W17 modules (only
  pre-existing opt-in skips).
- New `tests/test_p0_fc_live_fix6.py` (6 tests): direct+active reject of
  `"12% и -10% равно 2%"` with positive operands (and negative-signed
  mismatch); binary minus accepted; signed arithmetic
  `"5% плюс -10% равно -5%"` and `"5% + -10% равно -5%"` accepted with
  signed operand/result bindings; wrong literal sign rejects; mandatory
  field absence rejects; active Writer rejects literal-negative mismatch
  into repair and accepts signed arithmetic without repair.
- `recheck_probe.txt`: direct literal-negative mismatch `False`; signed
  direct/abs-binding `True`; missing claim_id/sign/operation `False`; active
  literal-negative rejected with repair; active signed accepted.
- `pytest_voice01_baseline.txt`: **6 failed, 34 passed** — same pre-existing
  baseline debt unchanged.
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; factory fingerprint
  `f2fcbcef6056` matches `FACTORY_SET_SHA256_12`; all registered seals
  unchanged.
- `scenario_audit.txt`: changed product/tests only
  `services/factcheck_semantics.py` and `tests/test_p0_fc_live_fix6.py`;
  protected paths (`config/settings.py`, `services/factcheck_prompts.py`,
  `prompts/`, `AGENTS.md`) empty diff; hidden/P0 scenario terms NONE; no
  `_is_binary_operator_minus` heuristic remaining.
- `diff_check.txt`: full and product/tests `git diff --check` vs base rc=0.

## Residual

- No paid live calls or full 17-case matrix this round (per instruction);
  P0 §5 full live acceptance remains NOT RUN/PENDING Reviewer after code PASS.
- A11 Vision HTTP 503 remains external NOT_VERIFIED; live semantic/model
  residuals require real live re-run for product acceptance; no deploy/finish
  claimed.
