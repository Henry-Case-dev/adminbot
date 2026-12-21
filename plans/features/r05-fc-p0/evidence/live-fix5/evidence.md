# P0-FC-LIVE-FIX5 — B7 calculation operand attestation

- Branch: `feature/p0-fc-live-fix5`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX5-ca102a0ca859-3ae25d61`
- Base: `4190fef9670c76135c81b4664b81eaa7cc355d0a`
- Code candidate: `a9a7cf6bdb7c4eef9557250833bd4bdeeba420eb`
- Scope: only this worktree/branch; no deploy/finish, no paid live calls,
  no production/Telegram/gateway mutation, no personality/Style/user prompt
  changes, no fitted scenario terms.

## B7 fixed without reopening computed-result substitution

- `services/factcheck_semantics.py`:
  * Extended verifier binding contract with `kind="operand"` (also accepts
    `source_number` + explicit `operand_index` reference for compatibility).
    Operand bindings require `claim_id`/`assertion_id` (indexed), valid
    calculation assertion, valid `operand_index`, exact operand value/unit/
    sign and operation/period/base context when supplied; foreign claim/
    evidence IDs, missing assertion_id, out-of-range operands and wrong
    operand values/units/signs/operations reject.
  * Operand bindings are accepted only when the same attestation also contains
    an explicit valid `kind="assertion"` computed result binding with operands
    and operation server recomputation; operand-only answers (including using
    an operand as the result) reject.
  * Binary operator minus handling for operand mentions: in expressions like
    `"12% минус 10% равно 2%."`, the parsed `"минус 10"` mention is treated as
    operator minus + positive operand 10 for `kind=operand`, while literal
    negative mentions/sign mismatches still reject.
  * Existing B1 result-substitution guard remains: `source_number` without a
    valid operand reference matching a calculation result/operand is rejected
    (wrong `12%`/`10%`/evidence-only substitution still fails). All live-fix4
    fixes preserved (sign descriptive-unit, period tokens, context non-proof,
    merge contradiction guard, rendered whitespace restoration).
- Technical prompt schema minimally updated only in `WRITER_VERIFY_SYSTEM`
  (unregistered prompt block; no sealed prompt changed): enum adds `operand`,
  schema adds `operand_index`, rules require operand binding fields and a
  separate result assertion binding. See `prompt_diff.txt`. Registered prompt
  seals and factory pin remain unchanged (`seal_integrity()=={}`,
  `f2fcbcef6056`).

## Verification on code candidate `a9a7cf6b`

- `pytest_focused.txt`: **175 passed** (`test_p0_fc_live_fix.py`,
  `live_fix3`, `live_fix4`, `live_fix5`, round4, semantics + prompt-pin/
  expression/W17).
- `pytest_affected.txt`: **1382 passed, 7 skipped** over 64 affected
  factcheck/fc/temporal/search/acceptance/W17/prompt modules (including all
  live-fix test modules; only pre-existing opt-in skips).
- New `tests/test_p0_fc_live_fix5.py`: direct + active tests for correct
  `"12% минус 10% равно 2%."` operand explanations, English/paraphrase and
  reversed operand order, wrong operand (11 vs 12), operand used as result,
  wrong computed result, missing assertion_id/foreign claim, wrong unit/sign/
  operation/index, result-only `"Разница составила 2%."`, and active Writer
  accept/reject paths.
- `pytest_voice01_baseline.txt`: **6 failed, 34 passed** — same pre-existing
  baseline debt unchanged.
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; factory fingerprint
  `f2fcbcef6056` matches `FACTORY_SET_SHA256_12`; all registered seals
  unchanged.
- `scenario_audit.txt`: changed product/tests only
  `services/factcheck_semantics.py` and `tests/test_p0_fc_live_fix5.py`;
  protected paths (`config/settings.py`, `services/factcheck_prompts.py`,
  `prompts/`, `AGENTS.md`) empty diff; hidden/P0 scenario terms NONE.
- `diff_check.txt`: base..HEAD full and product/tests `git diff --check` rc=0.

## Residual

- No paid live calls/live matrix this round (per instruction); P0 §5 full
  17-case acceptance remains NOT RUN/PENDING Reviewer after code PASS.
- A11 Vision HTTP 503 remains external NOT_VERIFIED; prior live semantic/
  model residuals require real live re-run for product acceptance; no fake
  PASS or deployment/finish claimed.
