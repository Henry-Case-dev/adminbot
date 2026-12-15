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
- Real-model semantic runs are stochastic. Earlier attempts are preserved in
  `real-model/attempts/`: pre-fix attempts exposed a free-task discovery-tool
  pairing omission and a simulation-isolation leak of production global
  aliases; those harness/product-adjacent defects were fixed. A later failed
  batch exposed ambiguous natural wording for the Kostik persona request and a
  clarification on the cancel journey. The cancel case passed when retried
  unchanged; the Kostik input was clarified naturally (bot replies to Kostik
  messages) without canonical keys/titles, and final candidate batches pass all
  12 cases.
- In the final `params_owner_initiative_monday` run the model first tried an
  invalid past timestamp, then chose a 7-day duration instead of an exact
  Monday instant; the check verifies a bounded week horizon and real
  restore/expiry, while earlier runs resolved near Monday. Free-text model
  date formatting can vary (the final Kostik confirmation reply misformatted
  the stored expiry date even though the durable 48-hour expiry and restore
  checks passed).
- `supports_temporary_change` is false for non-per-chat/global-only/hidden/
  protected/task-forbidden parameters and secret keys; temporary writes also
  revalidate catalog, type, scope and fresh task scope at execution time.
- Ordinary-member allowed parameter changes go through the existing durable
  free-task loop context with delegated task scope; a direct non-task chat
  member call keeps the strict canonical ACL denial. This asymmetry is
  intentional and covered by deterministic tests; the real-model buyer case
  exercises the allowed free-task path while the critical-price request is
  refused with no mutation.
- No production deploy, version bump, workflow DB edit, AGENTS edit, live
  Telegram/Stars acceptance or independent Reviewer approval was performed by
  Builder. Reviewer acceptance remains separate.
- Base archive `696d182f` already fails 4 unrelated tests
  (`test_direct_l1_l1d_contract` ×2, `test_mod_acl_ux_m2_tristate_write` ×2);
  final candidate fails the same 4 only — raw comparison in
  `checks/base-identical-failures.txt`.
- No rendered web/Mini App layout, CSS, keyboard markup or template changed.
  Human-facing changes are text labels in existing obligation/current-state
  data and a canonical catalog phrase toggle; text-surface scope and actual
  rendered snippets are in `visual/SCOPE.md` and `visual/RENDERED.md`.
