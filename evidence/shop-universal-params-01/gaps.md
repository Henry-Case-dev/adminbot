# Gaps / honest notes — SHOP-UNIVERSAL-PARAMS-01

- Temporary overrides are implemented in the existing per-chat configuration
  layer (`chat_params.overrides`) and are deliberately chat-scoped; a
  temporary change requested with `scope=global` is rejected explicitly with
  `temporary_scope_unsupported` (no silent permanent conversion). Permanent
  global/chat writes keep the existing canonical path and remain supported.
- Completion condition is expressed by the model as a concrete
  `expires_at`/`duration_seconds` timestamp (e.g. “до понедельника” is resolved
  by the model using the chat clock; server validates exact boundaries).
  Arbitrary event-conditioned parameter restoration is not added as a new
  scheduler/mechanism.
- Real-model semantic runs are stochastic: the combined batch on the final
  candidate had 4/6 PASS; two failures were retried unchanged and passed
  separately on the same candidate. Failed batch is retained; no prompt or
  acceptance criterion was tuned to the example phrases.
- No production deploy, version bump, workflow DB edit, AGENTS edit, live
  Telegram/Stars acceptance or independent Reviewer approval was performed by
  Builder. Reviewer acceptance/live checks remain separate.
- Base archive `696d182f` already fails 4 unrelated tests
  (`test_direct_l1_l1d_contract` ×2, `test_mod_acl_ux_m2_tristate_write` ×2);
  the candidate fails the same 4 only — raw comparison in
  `checks/base-identical-failures.txt`. Prompt-audit pin was updated for the
  new `services/param_overrides.py` file (and the already-present integrated
  `services/task_scope.py` drift from base).
- No rendered UI/telegram copy changed; visual scope documented in
  `visual/SCOPE.md` (no visual screenshot acceptance applicable).
