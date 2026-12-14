# Reviewer r6 NEEDS_FIXES — issues addressed

## Finding

Typed target clarifications (`target_unresolved`, `target_unresolved_reply`,
`target_source_unavailable`, any `target*`) via `_handle_intake_describe` /
`_describe_moderation` did not clear/ignore a stale
`PanelSession.reply_target`.  The durable checks
(`handlers/shop_panel.py` `durable_target_absent` and
`services/shop_moderation_intake.py` `stored_target_absent`/grounding) tested
only the exact `"target"` token, so a later no-reply `relation=continue` turn
substituted the stale panel human and could preview the old rejected target.

## Fix

- Added one authoritative target-scoped predicate in
  `services/shop_moderation_intake.py`:
  `is_target_scoped_missing(values)` — true for `"target"` and any `"target*"`.
  It is used by:
  - `handlers/shop_panel.py::_handle_intake_describe` durable missing check;
  - `handlers/shop_panel.py::_intake_target_scope` (edit/describe/foreign-card);
  - `services/shop_moderation_intake.py::_describe_moderation`
    `stored_target_absent` and grounding (`_grounded_fresh_target`);
  - `_clarify` target-scoped cleanup;
  - `edit_field` target-absent/current-reply checks (description of parity);
  - `_missing_category` (no-progress comparison).
- `_describe_moderation` now strips the old identity via
  `_without_target_identity(carried)` for any target-scoped durable state, not
  only exact `"target"`.
- Describe-path parity with the field editor:
  - `_handle_intake_describe` clears `session.reply_target` when the durable
    snapshot is target-scoped (`durable_target_scoped`) and when the outcome is
    a target-scoped clarification (including the no-progress branch);
  - `durable_target_absent` is `durable_target_scoped and not
    has_source_unavailable_target(snapshot)`, so a bot reply is still ignored
    for an absent target while a typed pending source-unavailable answer can
    still be re-read from the durable intent.
- Typed `target_source_unavailable` preservation:
  `has_source_unavailable_target(...)` recognizes `target_resolution ==
  "source_unavailable"` in flat intent or nested `params`.
  `_clarify` always drops the previously confirmed addressee/user id on a
  target-scoped clarification, but keeps only the honest pending
  source-unavailable fields (`target_username`, `target_mention`,
  `target_label`, `target_resolution`) from the current turn's params/intent.
  Thus an old confirmed human (5005) never survives a new source-unavailable
  target, while a real pending source-unavailable identity still survives
  retries and card answers.
- Non-target clarifications (duration/proposal/action) keep the established
  human exactly as before; current-card vs ordinary-bot provenance rules from
  the prior r6 fix remain in force.  No new UI copy/callback/limits/hardcode.

## Tests added (fail on prior candidate `15073890`, pass on fix)

- `test_describe_typed_target_clarification_clears_panel_pointer`
  (describe relation=continue -> typed `target_source_unavailable`; panel
  pointer and old 5005 removed from durable intent/params; pending
  `target_username=net_takogo` + `target_resolution=source_unavailable`
  preserved; later no-reply `на час` keeps source-unavailable wait, no preview).
- `test_describe_target_unresolved_clarification_clears_panel_pointer`
  (describe relation=continue -> typed `target_unresolved`; pointer and old
  identity cleared; later no-reply `на час` asks for target, no preview 5005).

RED log on prior candidate: `RED-prior-candidate-r6-followup.log` (2 failed,
22 passed).  GREEN log on fixed commit: `GREEN-candidate-r6-tests.log`
(24 passed).
