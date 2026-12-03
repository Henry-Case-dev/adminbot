# Independent review — SHOP-REPLAN-RECOVERY-01

- Candidate: `ff99881993443a6fd991b46288d702be6979a7c4` (`fix(shop): bounded semantic replanning with repair, clarification and refund`)
- Branch / base: `feat/shop-replan-recovery-2026-12-04` / `f892c0358`
- Reviewed worktree: `...\worktrees\c742e4de9e92c489\SHOP-REPLAN-RECOVERY-01-043d20972e47-3e562eef` (read-only; experiments in a temp copy)
- Reviewer: independent Reviewer subagent, 2026-12-04

## Verdict

**APPROVED_FOR_RELEASE_PREPARATION** — the candidate itself has **no blocking findings**: bounded
replanning, repair-from-validation-error and the typed clarification are correct, fail-closed and
proven on the real directive/shop path. It must **not be deployed standalone as the complete
owner clause 12**: the buyer-facing "ask and re-run" does not exist on this base, and the addressee
roster slice must be merged with the prompt/pin reconciliation below (see Gating conditions).

## Per-item evidence

### 1. Protocol-level reasons + same correction contour + validators not loosened
- `services/shop_task_plan.py`: new `REASON_*` constants (protocol codes, not parsed prose);
  `validate_plan()` is the single validator and returns a typed `PlanValidation`.
- Rejection paths still call the same v54 functions: `managed_directives._validate_trigger`,
  `_validate_steps`, `_validate_limits`, `_bounded`, `_behavior_has_bound`; tool-announcement and
  `safe_loop_tool_names` filtering are unchanged in strength. `parse_plan()` is now a thin
  compatibility wrapper returning `.plan` (same public contract).
- Repair reuses `direct_l1.build_repair_messages` (D14 contour) with the additive
  `validation_error` keyword: the deterministic validation detail replaces the generic annotation,
  previous raw is still quoted once, bounded to 800 chars. Empty value keeps the old bytes.
- Evidence: tests 2/3/6 assert the exact detail ("trigger ... at|interval|calendar|event",
  offending tool name) reaches the model's repair message; `test_validation_is_not_loosened`
  proves unannounced tool / unbounded / past-at are still refused.

### 2. Attempt bound is the existing planner bound, and "no progress" terminates
- `_plan_call_budget()` = `max(2, direct_l1.L1_MAX_CALLS_PER_LEG)`; `L1_MAX_CALLS_PER_LEG == 3`
  (one primary + at most two different corrections, the same contour used by
  `direct_chat_service._execute_turn`). No new feature budget; transient retry and repairs share
  it (documented in the loop docstring).
- `while attempts < max_calls` with a single increment per iteration; every branch returns or
  `continue`s. Identical `(reason, detail)` twice returns `no_progress` immediately. Alternating
  failures are cut by the bound. Independent probe: answers `invalid json → unbounded interval →
  invalid json` produced exactly 3 calls and an honest failure (no spin, no 4th call).
- Minor non-blocking: the `max(2, ...)` floor would silently override a future tighter
  `L1_MAX_CALLS_PER_LEG`; today it cannot raise the bound above 3.

### 3. Clarification is a closed contract, never a plan, and fails before `create_directive`
- `CLARIFICATION_PARAMETERS` is a closed enum; `needs` must have a known `parameter` and a
  non-empty `question`; malformed `needs` is a repairable `clarification_invalid`, never a guess.
- `needs` is evaluated before trigger/steps, so `needs` + `steps` in one payload still yields a
  clarification and no plan (independent probe).
- `build_llm_compiler` raises `PlanClarificationRequired` only when `outcome.clarification` is set;
  `TaskEffect._resolve_plan` catches it first and raises
  `ShopEffectFailed("task_parameters_required:<parameter>")` at line ~283, i.e. **before**
  `create_directive` (line ~376) and before `extend_grant_expiry`. No directive row is written.
- Financial settlement on the real path (independent probes, real `ShopExecuteWorker` +
  `TaskEffect`):
  - paid task (`settings task=50`) + `needs` → order `FAILED`, `financial_state=REFUND_PENDING`,
    0 `action_directives`, no delivery;
  - free/admin task + `needs` → order `CANCELLED`, 0 directives, no delivery, no refund row.
  This matches `_fail_order` (paid → failed + refund-pending/outbox; `payment is None` → cancel).
- `tests/test_shop_replan_recovery...::test_impossible_paid_task_refunds_without_effect` covers the
  paid refund with invalid JSON; the clarification variant (paid and free) was verified by this
  review's own probe.

### 4. Addressee resolution / safe degrade on this base
- `_resolve_addressee`: with a roster, an opaque `addressed_ref` is resolved only through
  `roster.get(ref)`; a numeric `addressed_user_id` is accepted only if
  `roster.persons()/candidates` really contains that id. Unresolved → `PlanClarification("addressee",
  ADDRESSEE_QUESTION)`, never an invented id. `_clean_targets` no longer copies
  `addressed_user_id`, so the only way into the plan is this resolver.
- This branch: `services/addressee_resolution.py` is absent, so `bot.py::_shop_task_roster` returns
  `None` on `ImportError` and the compiler logs/falls back — no crash, legacy numeric field kept.
  Disclosed limitation: on this base the "only if roster contains it" guarantee is therefore not
  active in production; the hard guarantee arrives with the addressee merge. No new trust was
  introduced (the numeric field was already trusted before this change).
- Cross-branch inspection (read-only) of `feat/addressee-resolution-2026-12-04`:
  `build_roster(*, chat_id, db=None, bot=None, ...)` matches the `bot.py` call, and
  `AddresseeRoster.get/persons/prompt_block` matches `_resolve_addressee`. **But** its
  `prompt_block()` says "ref — значение для `target_ref`" and instructs `target_username` /
  `needs_clarification`, which contradicts this candidate's `targets.addressed_ref` / `needs`
  schema. Naive merge would let the model answer in an unknown field and the addressed task would
  silently run chat-wide (no clarification). This is a merge blocker, not a defect of this commit.

### 5. Previous step results and pre-row executability checks
- `managed_directives` already supports `message_ids` and rejects forward/self refs
  (`_validate_ref_source`: `index < current`) and never-produced fields. The prompt now advertises
  `steps.<n>.message_ids` and "any earlier step", matching the validator exactly; `steps.<n>.text`,
  `.tool`, `.ok` match `_REF_STEP_FIELDS`.
- Runtime proof: `test_previous_step_message_id_reaches_later_step` runs the real
  `DirectiveRunner` and shows the second delivery receives the first message id; the unusable-result
  test shows `REASON_DIRECTIVE_REF_UNAVAILABLE`, no fabricated target and no send.
- Executability before the directive row: planner enforces announced tools, trigger, bounds and
  limits; `create_directive` re-validates trigger/steps/limits/bounds, resolves the grant and checks
  emergency stop **before** the `INSERT`. On this base the plan is still compiled only after
  payment (see item 8), so pre-payment executability is not possible; post-payment checks are
  before any effect and the money outcome is fail-closed.

### 6. Prompt revision, seal and fingerprint
- `shop.task_plan` label `shop-task-plan-04 → 05`, seal `fdb020f0d8d8 → 02654a5d4149`, set pin
  `e55b2833e4bf → 3dd4884aa1f9`. Recomputed honestly in code:
  `sha256(SHOP_TASK_PLAN_SYSTEM_PROMPT)[:12] == 02654a5d4149`,
  `FACTORY_SET_SHA256_12 == factory_set_fingerprint() == 3dd4884aa1f9`, `seal_integrity() == {}`.
- Prompt text matches the code contract: `needs` enum == `CLARIFICATION_PARAMETERS`; roster →
  `targets.addressed_ref`, otherwise known `addressed_user_id`, else `needs`; `$ref` list includes
  `message_ids` and earlier-only steps; no `chat_id/grant/payment/scope` fields.
- Only `shop.task_plan` prompt bytes changed; no personality/character prompt was touched
  (prompt_registry diff has three hunks: label, seal, pin).
- Merge note: the addressee branch also changes registry pins/labels, so the combined factory
  fingerprint and the two literal-pin tests must be recomputed after merge (not by editing SHA).

### 7. Tests: comparability and honesty
- Independent RED reproduction: base `f892c0358` sources + this new test file → **9 failed, 4 passed**
  (matches the Builder's claim). The 4 that pass on base are the pre-existing executor/refund/
  validation guards, i.e. they are regression guards, not new-behaviour proof.
- Candidate: new file **13 passed**; related set
  (`test_shop_personality_task_effects`, `test_shop_agentic_execution`,
  `test_prod_agentic_delivery_258302`, `test_p0_prompts_core`,
  `test_expression_isolation_followup`, new file) = **123 passed**; `test_schedule_calendar` 28
  passed; prompt audit/activation/barrier 41 passed + 1 skipped. No assertion was weakened: the only
  edits to existing tests are the two factory-pin literals (required by the prompt revision, guarded
  by `seal_integrity()`); no test was deleted or skipped.
- Not independently reproduced: the claimed broad "744 passed / 4 known union-durable failures"
  selection (the broad `-k shop` run was interrupted by a server restart). This is disclosure only;
  the affected modules I did run are green.

### 8. Buyer-facing gap (judgement)
- Typed and side-effect-free, but there is **no consumer** of `task_parameters_required` anywhere in
  the tree: no checkout preflight compiles a plan for `ProductKey.TASK`
  (`set_checkout_preflight` is avatar-only), the panel preview does not compile, and
  `_notify_task_failure` is only used for directive-terminal settlement, not for effect failures.
  Consequence on this base: a buyer pays for an addressee-dependent task, receives
  "Оплата получена. Запускаю заказ.", then the order fails and refunds with **no question and no
  retry**; the panel only shows refund status. For a common request ("передай это Лёше") the paid
  order cannot proceed.
- Because the prompt now explicitly forbids a guessed numeric addressee when no roster is supplied,
  this path becomes the expected outcome for addressed tasks; before the change the model could
  omit the addressee and deliver chat-wide. That is a real product-behaviour change for that class.
- Therefore: acceptable as the planner-side slice (safe, no invented ids, no double charge, honest
  reason); **not acceptable as a standalone release of owner clause 12**. The ask/re-plan must land
  with the checkout seam before the feature is declared delivered end-to-end.

## Blocking findings

None against this candidate. Its in-scope contract (bounded retries/repair, no progress stop, typed
side-effect-free clarification, fail-closed settlement) is implemented and independently proven.

## Gating conditions before end-to-end release (merge / release preparation)

1. **Addressee prompt contract reconciliation (hard)**: align `AddresseeRoster.prompt_block()` with
   `targets.addressed_ref` + `needs` (remove `target_ref`/`target_username`/`needs_clarification`
   wording for this consumer), or map those fields explicitly in the plan validator. Otherwise a
   merged system silently loses the addressee and executes chat-wide.
2. **Recompute factory fingerprint + `shop.task_plan` seal/pins after the merge** of the addressee
   branch's prompt revisions; update the two literal-pin tests by recomputation, never by hand.
3. **Ask-then-re-run before declaring clause 12 delivered**: wire the typed clarification to the
   buyer (checkout/intake or a post-payment question) and re-plan with the supplied parameter.
   Until then, this branch must not be deployed alone as the completed feature.
4. **Do not weaken the roster guarantee**: on merge, a numeric id must remain accepted only if the
   server-built roster contains it; the provider must stay `None`-on-failure, never a guessed list.

## Residual / unverified
- Broad "744/4" selection not re-run (server restart); individual affected modules green.
- Live Telegram E2E was not applicable: this change is planner/validator/settlement logic with no
  UI or transport surface; the real DB, directive runner, effect worker and refund state were
  exercised locally.
- No deployment performed or claimed; production identity/health is outside this review.
