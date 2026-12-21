# P0-FC-ROUND7 — round4-recheck numeric residuals R1–R3

- Branch: `feature/p0-fc-round7`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-ROUND7-34cfc7ef6825-05a9097b`
- Base: `bb58e3b94937a0c4cd74bb9f62dfa2fb54706be6`
- Candidate: this commit on top of base. No deploy/finish; no prompts,
  personality, settings or AGENTS changes (`prompts_settings_unchanged.txt`).

## Fixed root causes

1. **R1 — compositional scale+currency/unit parsing and equivalence
   (`services/factcheck_semantics.py`).**
   - `numeric_mentions` now consumes prefix currencies and any adjacent sequence
     of formal unit tokens after the number (`$658 млрд`, `658 млрд $`,
     `658 млрд долларов`, `USD 658 млрд`, `$658 billion`, `658 billion USD`).
   - `_unit_canon` parses formal unit tokens compositionally, canonicalizes
     exact aliases (currency/scale/base words, `$`/`usd`/`долларов`,
     `млрд`/`billion`) and composes a canonical set in deterministic order
     (`$ млрд`/`млрд долларов`/`млрд $`/`$ billion`/`billion USD`/`usd млрд`
     all → `usd billion`). Unknown units stay raw, exact aliases only.
   - Strict matching compares the full canonical unit set: assertion `млрд`
     rejects writer-added currency; assertion `$ млрд` accepts equivalent
     `млрд долларов`; different currency (`€`, `рублей`) or scale (`млн`) and
     assertion missing/extra scale (`usd`/`billion` vs compound) are rejected.
   - Added direct canonical/parser and active-path tests for accepted paraphrases
     and rejected added/changed currency/scale.

2. **R2 — all explicit sign forms (`services/factcheck_semantics.py`).**
   - `numeric_mentions` recognizes ASCII `+`/`-`, Unicode minus U+2212 `−`,
     and Russian words `минус`/`плюс`, preserving `explicit_sign` and signed
     canonical value.
   - `_mention_matches_binding` enforces the sign contract for assertion
     bindings: `+10%`/`плюс 10%` under negative sign rejected; `−10%`/
     `минус 10%`/`-10%` under positive sign rejected; matching magnitude+sign
     and signed literal forms accepted; conflicting negative value with positive
     sign remains rejected. Validator propagates `explicit_sign` into checks.
   - Added active-path regressions for all sign forms (both accepted and
     rejected directions).

3. **R3 — ISO date formal tokens (`services/factcheck_semantics.py`).**
   - `_NUM_TOKEN_RE` matches ISO `YYYY-MM-DD` (and dot dates) before numeric
     splitting, so ISO dates are one formal date token (`is_date=True`,
     `unit=""`), never numeric quantities and never take a suffix unit word.
   - Formal date period tokens include canonical ISO equivalents, so dot/ISO
     spellings of the same calendar date match (`18.12.2026` ↔ `2026-12-18`);
     foreign ISO/dot periods are rejected, invalid calendar dates do not
     normalize.
   - Added active-path acceptance for `"На 2026-12-18 доллар стоит 83,2852
     рубля."` and rejection for a foreign ISO period.

## Verification

- `pytest_focused_round7.txt` (round4 numeric + semantics + W17 + critical +
  evidence style + subject contract): **200 passed**.
- `pytest_affected_56.txt` (56 affected factcheck/fc/temporal/search/acceptance
  modules, excluding live): **1287 passed, 7 skipped**.
- `pytest_extra_related.txt` (b07 temporal, voice L1 decision profile,
  p0_hc_temporal, ur234 ledger, bgs01 no-name-strip): **81 passed**.
- Reviewer `probe_recheck.py` rerun (`probe_recheck_after.txt`): combined
  `$ млрд` accepted while `usd`/`billion` rejected; `date_iso rejected=False`;
  all listed B1/B2/B3/B5 probes expected.
- Reviewer `probe_round4.py` + `probe_provider_context.py` rerun
  (`probe_round4_after.txt`, `probe_provider_context_after.txt`): no
  regression on B1–B6 fixes.
- `compileall -q -f services tests` → exit 0 (`compileall.txt`).
- Worktree `git diff --check` → exit 0; full-range checks recorded in
  `diff_check_full.txt` after commit.
- Protected paths unchanged (`prompts_settings_unchanged.txt`).

## Residual

- No deploy/finish performed.
- Round4-recheck required item 4 (update `PREPARATION.md` dry-run identity and
  run §5 live matrix on final approved candidate) is outside this numeric
  B1/B2 fix round and remains open for the §5/live lane; no paid calls or live
  runs were performed here.
