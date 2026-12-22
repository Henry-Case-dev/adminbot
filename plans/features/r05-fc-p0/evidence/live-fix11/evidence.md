# P0-FC-LIVE-FIX11 — live-fix10 recheck closure (two remaining gaps)

- Branch: `feature/p0-fc-live-fix11`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX11-6615987f7842-3650b82e`
- Base: `72716d6d70f5998273f548e04bea526f6972b767`
- Code candidate: `d6dba1068df2309f06c94079dd2c1cc1f1442c66`
- Scope: only this worktree/branch; no live paid calls, no deploy/finish,
  no production/Telegram/gateway mutation, no prompt/personality/settings
  changes.

## Remaining gaps fixed

1. **Generic 5xx / trailing shell guard incomplete**
   - `_HTTP_ERROR_SHELL_RE` now includes `http version not supported`, so
     `505 HTTP Version Not Supported` is rejected like 500/501/502/503/504.
   - `_GENERIC_ERROR_SHELL_RE` now covers `http version not supported` and
     allows a short trailing phrase/sentence after an anchored generic shell
     (`Service Unavailable. Try later.`, `Internal Server Error. Please retry.`,
     `Service Unavailable - Try again.`, `505 ... Try later.`), while still
     preserving legitimate prose that merely contains those words (e.g.
     `Service Unavailable is a common HTTP status code ...` or the existing
     access-denied article text).
   - Verified cloud extraction rejects `505 HTTP Version Not Supported` and
     `Service Unavailable. Try later.` and falls back to Exa; planner rejects
     a 200-response 505 shell instead of opening it (`probe_recheck.txt`).
2. **Cautious model merge with bound evidence but no summary caveat**
   - Conflicting coverage + cautious model `insufficient_evidence` now uses
     `(model_has_caveat or model_has_bound_inputs)` and preserves
     `insufficient_evidence` even when `uncertainty.summary` is empty.
   - Partial coverage + model `mixed` now preserves `mixed` for bound evidence
     (or caveated) inputs without a summary. FC-04.7 remains: partial coverage
     with only indirect/qualifies evidence still downgrades to insufficient.
   - Tests cover conflicting bound-no-summary, partial mixed bound-no-summary,
     and the indirect/qualifies negative control.

## Verification on code candidate `d6dba1068`

- `pytest_focused.txt`: **304 passed** over focused regression/contract files
  (`live_fix11`, `live_fix10`, `live_fix9`, `factcheck_p0_fc`,
  `fc_backend_corrective`, `fc_trust_fct221_corrective`, `fc_trust_s1_contract`,
  `fc_trust_verdict`, `live_fix4`, `live_fix7`, `r05_fc_factcheck`,
  SSRF/safe-fetch).
- `pytest_affected.txt`: **1636 passed, 7 skipped** over 75 affected
  factcheck/fc/temporal/search/acceptance/prompt/W17/SSRF modules (7
  pre-existing opt-in skips).
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; fingerprint `f2fcbcef6056`;
  registered revisions unchanged.
- `prompt_diff_check.txt`: **0** prompt changes vs base.
- `scenario_audit.txt`: added-line hidden/run4 scenario term scan **0 hits**;
  protected prompt/personality paths diff **0**.
- `probe_recheck.txt`: direct product replay confirms 500–505 and trailing
  shell rejection, legitimate prose preservation, cloud fallback, planner
  rejection, and bound-no-summary cautious merge behavior.
- `diff_check.txt`: code/tests diff-check exit 0; full-range check recorded
  after evidence commit.

## External / residual (unchanged, not product fixes)

- Run4 external provider failures remain external: primary `nano-gpt.com`
  HTTP 402 insufficient_balance, fallback `apinet.cloud` timeouts/quota; A11
  Vision `openrouter.ai` model probe HTTP 503 (image-content NOT_VERIFIED).
- Full 17-case live acceptance was not run (no live paid calls authorized here).
- No deploy, merge, workflow finish, or production/Telegram/gateway mutation.
