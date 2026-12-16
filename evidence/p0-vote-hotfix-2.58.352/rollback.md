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
- After the natural deadline: verify expected approved decision handling from
  preserved ballot/native totals, actual ban/order/pin/notification/ledger
  outcome, and absence of duplicate effects/refunds. Rollback after execution
  does not undo a delivered ban and does not require DB restore.
