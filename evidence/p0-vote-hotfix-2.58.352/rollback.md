# Rollback / deployment notes (2.58.352)

- Deployment target base: production 2.58.351 (`7a24af11b`), no schema or
  migration change (`PRAGMA user_version` stays 64, shop schema stays 56).
- Rollback is code-only to 2.58.351 after quiescing writers; old code remains
  schema-compatible. Do not restore any DB backup over accepted votes/orders
  (forward-fix only). Do not edit the active production vote/order or call
  `stopPoll` early.
- Before deploy: take the normal pre-deploy SQLite backup per existing
  deployment workflow, verify active vote still `open` with unchanged deadline
  and policy, and do not alter its state.
- During deploy: normal service restart may interrupt polling; the durable vote
  row, ballots, deadline and sandboxed spool semantics preserve the active vote;
  durable update gate prevents acknowledging poll updates before persistence.
- After the natural deadline: under the corrected adversarial safety model the
  production shape (durable 12/10 vs native 14/10) is expected to terminate
  honestly as `VOTE_FAILED incomplete_ballots` (no ban, refund/attention) when
  the mismatch is observed, rather than falsely executing; verify actual
  terminal state, no moderation effect, notification, order/refund-attention
  ledger, pin/cleanup, and no duplicate effects/refunds. Rollback after any
  execution does not undo a delivered ban and does not require DB restore.
