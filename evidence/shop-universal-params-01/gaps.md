# Gaps / honest notes — SHOP-UNIVERSAL-PARAMS-01

- Temporary overrides are intentionally per-chat only. `scope=global` with a
  temporary field or condition is rejected explicitly with
  `temporary_scope_unsupported`; permanent global/chat writes remain on the
  existing canonical path.
- Event conditions reuse the existing durable directive/event/semantic-watcher
  mechanism (no second scheduler). A condition must be formally valid and its
  participant author must resolve unambiguously through canonical participant
  resolution (`participant`/`user_id`/`me`/`any`); `semantic` expresses meaning
  only. An unresolved/ambiguous author is refused instead of guessed.
- Overlapping temporary restore copy is computed from the actual remaining
  holders/base at the moment the current change ends through canonical
  resolvers; condition-bound or timing-uncertain other holders produce neutral
  wording instead of a state promise. Future external admin/global changes
  made after a confirmation are inherently not knowable at confirmation time;
  when such a change supersedes a holder its own confirmation carries no
  restore promise, and the runtime keeps the admin/base value.
- Real-model semantic runs are stochastic. Failed attempts are preserved in
  `real-model/attempts/` and not hidden. Exact-candidate failures retained:
  one batch chose `flags.permsoc_enabled` instead of the Kostik flag; one
  batch skipped the condition write tool; one batch tried `set_behavior_module`
  instead of natural cancel; one turn3 permanent request was not executed.
  Every main case passed on the exact candidate in independent runs; all
  failed attempts remain verbatim. `final-batch2.json` embeds an explicit
  `composition_note` and combines only exact-candidate passes (cancel/overlap/
  restart/kostik from one run, condition from another with identical candidate/
  tree/file hashes). Earlier failed efforts from prior candidates remain too.
- NB-1 stale semantic checks were updated to the confirmation-only write result
  contract (call arguments + durable/live state + confirmation fields) and the
  affected cases `parameters_write` and `behavior_modules_write` both pass:
  2/2 (`real-model/final-tools-batch.json`).
- Free-text model wording can still vary, but confirmations/visibility/cancel
  replies are checked for no canonical keys/internal IDs/Unix timestamps/raw
  seconds/`parameter_override`, truthful stored chat-local date/weekday/time,
  truthful restore wording against actual canonical after-expiry/remaining-
  holder state, and concrete cancel setting/state copy.
- `supports_temporary_change` is false for non-per-chat/global-only/hidden/
  protected/task-forbidden parameters and secret keys; temporary writes also
  revalidate catalog, type, scope and fresh task scope at execution time.
- Ordinary-member allowed parameter changes go through the existing durable
  free-task loop context with delegated task scope; a direct non-task chat
  member call keeps the strict canonical ACL denial. The real-model buyer case
  exercises the allowed free-task path while the critical-price request is
  refused with no mutation.
- Base archive `696d182f` already fails the same 7 tests in
  `test_direct_l1_l1d_contract` (2), `test_mod_acl_ux_m2_tristate_write` (2)
  and stale `test_webapp_f7_round1025` (3); targeted/broad failure comparison is
  in `checks/base-identical-failures.txt`.
- Web tree is unchanged since rendered candidate `39191a6c`;
  `visual/rendered-web-check.json` (38/38) remains applicable. The registered
  visual scopes are updated in `visual/SCOPE.md`; prior independent visual
  evidence branch HEAD `a2582b13` belongs to the prior candidate. Independent
  non-author visual recheck on the new candidate and independent Reviewer
  approval remain separate and are not claimed here. No production deploy,
  version bump, workflow DB edit, AGENTS edit or live Telegram/Stars acceptance
  was performed by Builder.
