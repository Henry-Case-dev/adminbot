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
- Real-model semantic runs are stochastic. Failed attempts are preserved in
  `real-model/attempts/` and not hidden: earlier rounds exposed a free-task
  discovery-tool omission, simulation alias-isolation leak, ambiguous natural
  wording and a cancel clarification. In the follow-up round, intermediate
  candidate `41aca226` had one `params_owner_slavik_phrase` miss (the model
  classified it as a generic chat trigger and did not search the phrase
  toggle); an unchanged retry passed and the final exact candidate
  `39191a6c` passed all 12/12 cases in fresh batches.
- Free-text model wording can still vary, but the final candidate's
  confirmations/visibility/cancel replies were checked against independent
  expectations: no canonical keys, internal IDs, unix timestamps, raw seconds
  or `parameter_override` terms leak to user-facing text; timed replies match
  the stored chat-local expiry date/weekday/time; structured `ends_at_local`
  lets the server do exact calendar arithmetic in the chat timezone.
- `supports_temporary_change` is false for non-per-chat/global-only/hidden/
  protected/task-forbidden parameters and secret keys; temporary writes also
  revalidate catalog, type, scope and fresh task scope at execution time.
- Ordinary-member allowed parameter changes go through the existing durable
  free-task loop context with delegated task scope; a direct non-task chat
  member call keeps the strict canonical ACL denial. This asymmetry is
  intentional and covered by deterministic tests; the real-model buyer case
  exercises the allowed free-task path while the critical-price request is
  refused with no mutation.
- Base archive `696d182f` already fails the same 7 tests in
  `test_direct_l1_l1d_contract` (2), `test_mod_acl_ux_m2_tristate_write` (2)
  and stale `test_webapp_f7_round1025` (3); targeted/broad failure comparison is
  in `checks/base-identical-failures.txt`.
- Builder performed a scoped rendered check on an isolated local stand and
  refreshed actual rendered snippets/check JSON; independent non-author visual
  acceptance and independent Reviewer approval are separate and are not claimed
  here. No production deploy, version bump, workflow DB edit, AGENTS edit or
  live Telegram/Stars acceptance was performed by Builder.
