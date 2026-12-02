# Shop executors: temporary personality + universal task (EPIC-LIVING-PERSONALITY §5/§6)

- Worktree: `WorkspaceData/worktrees/c742e4de9e92c489/shop-exec-personality-task-267f56320da2-7bc0d4ff`
- Branch: `shop-exec-personality-task`
- Base: `3d0c0fce0` (2.58.296, v54 live, APPROVED_FOR_DEPLOY candidate `64ff7fc5a`)
- Product commits: `ab496e058` (feat) + `fecb85c99` (profile-provision fix) +
  `66a8b9104` (version bump, `APP_VERSION = "2.58.297"`) +
  `4820313a5` (review-r1 fixes: activation-anchored term + declared prompt +
  non-blocking N2/N3/N5) + `0b4d3800a` (R2-F1: split active/completed
  maintenance queries).
- Review: `plans/reports/shop-exec-personality-task-review-r1.md` (NEEDS_FIXES);
  this candidate corrects R1-F1/R1-F2 and the small non-blocking items.
- No new DB migration: v54 `action_directives` tables, `chat_params`, `action_grants`,
  `task_jobs` and the existing shop worker are reused. `v58` is not used.

## Changed files

Runtime:

- `services/shop_personality_effect.py` (new) — real `ProductKey.PERSONALITY`
  effect + admin cancel + bounded maintenance.
- `services/shop_personality_session.py` (new) — chat-scoped overlay document
  contract shared by the effect and the prompt composer (`shop.personality`,
  deliberately outside `prompts.*`/`character.*`/`style.*`).
- `services/shop_task_effect.py` (new) — real `ProductKey.TASK` effect + cancel.
- `services/shop_task_plan.py` (new) — free text → typed v54 plan through the
  existing `LLMClient` and the chat's real tool catalogue; validates with the
  same v54 validators `create_directive` uses.
- `services/shop_catalog.py` — `normalize_freeform_target()` and quote
  `terms["target"]` for the two products (catalog freezes the confirmed payload;
  no phrase parsing).
- `services/shop_grants.py` — the already-issued `paid_directive` grant carries
  the engine capability `managed_directive` for the two products; its expiry is
  anchored at the confirmed payment/authorization fact.
- `services/shop_execution.py` — additive `extra_maintainers` hook and an
  optional `timeout_seconds` hint on the one existing shop worker (defaults
  unchanged; existing callers untouched).
- `services/shop_context.py` — the personality chat slot covers the
  activation-anchored term instead of the frozen quote window.
- `services/prompt_composer.py` — `resolve_core_ref` reads a live, unexpired
  `shop.personality` overlay as `source="temporary"`, `origin="shop_purchase"`,
  `detail_reason="shop_temporary"`; expired/cleared overlays are ignored at read
  time, so restore does not depend on a timer.
- `services/prompt_registry.py` — registers `shop_temporary` in
  `CORE_DETAIL_REASONS` and declares/versions the new `shop.task_plan` prompt
  block (label + seal + factory-set fingerprint).
- `services/managed_directives.py` — the directive's trusted `source_text` is
  passed as the tool-turn query, so paid/user-turn-gated tools see the owner's
  real instruction (not model step arguments); delivery falls back to the
  confirmed reply target.
- `bot.py` — minimal marked registration of the two effects and the task
  compiler; the worker gets `_personality_effect.maintain` and the task
  product's timeout hint. No second scheduler/executor.

Tests: `tests/test_shop_personality_task_effects.py` (new, 35 tests) plus
deliberate pin updates in `tests/test_p0_prompts_core.py`,
`tests/test_expression_isolation_followup.py` and
`tests/test_evol018_prompt_audit.py` for the new factory-set fingerprint and
the actual audit counts.

Untouched as required: `web/`, `handlers/shop_panel.py`, moderation/avatar/
credits services and UI lanes.

## Contracts

### Personality

1. Catalog term/tier: `quote.duration_seconds`/`tier_label` from the canonical
   catalog; expiry = frozen quote time + term.
2. Free text comes from the frozen quote `terms["target"]["text"]` verbatim.
3. A durable v54 directive (source kind `shop_order`) is the session record;
   creation is idempotent by `shop-personality:<order>:<revision>`.
4. The effective Core is the chat-scoped overlay; `resolve_core_ref` returns it
   for subsequent replies; other prompt layers/tool catalogue are untouched
   (the overlay is a separate non-prompt key; the single-writer patch preserves
   all other override keys).
5. Expiry restore is a read-time fact; maintenance (existing shop worker cycle)
   releases the directive and clears the overlay. Admin cancel clears both.
6. Restart: retry finds the same directive and re-applies the same overlay; a
   second purchase/retry never creates a second directive.
7. Free/paid/admin use the existing quote/authorization path:
   `zero_price`/`admin_bypass` never create an invoice; `stars` requires a real
   payment; saved non-zero prices are used as-is.

### Task

1. Free semantic text is compiled once by the existing LLM/tool runtime into
   the v54 plan schema (`at`/`interval`/`event`, `tool`/`deliver` steps,
   `limits`, `starts_at`/`expires_at`, addressed target, preview).
2. Only tools announced for the chat may appear; unknown tools and unbounded
   periodic/event plans are rejected before any directive/side effect.
3. The plan is materialized as one durable directive with the same
   `paid_directive` grant; execution stays in `DirectiveRunner` (multi-step,
   delayed/periodic/event, delivery, cancellation, grant revocation, emergency
   stop).
4. Retry never recompiles: an existing directive for the order is returned.
5. Cancel/emergency stop/grant revocation stop future steps; restart sees
   durable state and does not double-execute.

## Verification

Environment: `C:\Code\Python\adminbot\.venv\Scripts\python.exe`; isolated temp
SQLite/PG-free stacks; no production access.

Base (`3d0c0fce0`, worktree `shop-exec-base-red-...`), 16 suites
`test_managed_directives`, `test_action_grants`, `test_action_control_api`,
`test_action_runtime_{authorization,contract,e2e,media,plan,reconciliation}`,
`test_shop_{core,durable,enablement,image_effect,ui_backend,union_grants,web}`:

```
462 passed, 1 warning
```

Branch (same 16 suites + `test_shop_personality_task_effects`):

```
497 passed, 1 warning
```

=> 35 new tests (26 original + 8 review-r1 cases + 1 R2-F1 regression),
0 new failures vs base.
The old file/candidate pin in `test_evol018_prompt_audit.py` was already red on
the 2.58.296 base; it is updated to the actual candidate tree (352/82/80,
test-only) and now passes.

Additional:

- `python -m compileall` on all changed modules — OK.
- `python -m tests.routes_contract --check` — `web/api/routes.py` and
  `web/api/shop.py` contracts match (no route drift).
- Prompt-core regression suites (`test_p0_prompts_core`,
  `test_p0_checkup_core_contract`, `test_asap_w1_semantics`,
  `test_expression_isolation_followup`): 50 passed. The two fingerprint pins
  were deliberately moved to the new `FACTORY_SET_SHA256_12` (`96668e984f63`)
  because the new block legitimately changes the factory set; the test also
  still asserts the constant equals the recomputed fingerprint.
- `test_evol018_prompt_audit.py`: 11 passed (seal/fingerprint integrity and
  the audit now sees `SHOP_TASK_PLAN_SYSTEM_PROMPT` as a candidate and closes
  it through the real registry).
- Deploy identity: `test_deploy_identity.py` = 38 passed; the three identity
  files = 119 passed.

The 35 tests cover: personality purchase → preview → apply → effective reply
Core → expiry restore → admin cancel → restart; maintenance on chat/global
emergency stop; per-user/chat isolation; free/paid/admin quotes and saved price;
missing-description failure before side effects; the overlay's single-writer
CAS store + unrelated-key preservation + missing-profile provisioning; task
one-off/delayed/multi-tool/addressed delivery, periodic and event triggers,
free-text compiler, non-determinism-safe retry, invalid/past/unbounded plans,
cancel/grant-revocation/emergency stop, restart without double execution; both
products executed through the real `ShopEffectRegistry` + `ShopOrderExecuteWorker`
+ `task_jobs` queue; the directive tool turn carries the user instruction;
term-start at activation (personality/task/grant/slot); the declared compiler
prompt and audit visibility; the worker timeout hint; delivery fallback to the
confirmed reply target and the no-technical-id preview; completed-session
overlay cleanup; ACTIVE expiry/stop not starved by a 50-completed backlog.

## Not verified live / limitations (honest)

- No live Telegram E2E in this run: the environment restarted repeatedly during
  the assignment. "Effective reply" is proven at the exact reply source
  (`prompt_composer.resolve_core_ref`), not via a real LLM message in the
  «Тестовая» chat.
- Preview/confirmation UI wiring is intentionally outside this lane (`web/`,
  shop panel untouched). The executor exposes `preview()` for both products and
  accepts a pre-confirmed plan in the quote target; the UI lane must display it
  before payment and include the confirmed plan. The Telegram
  `/shop buy ... text=` path has no pre-payment plan preview and compiles at
  execution time.
- Existing checkout input contract: the web/Telegram shop context normalizes
  non-image targets as typed params (≤256 chars per value). Direct callers/tests
  pass longer personality text uncapped; the web/Telegram input cap is a
  UI/checkout-lane concern, not an executor quota.
- Personality/task are still offered before a target is present (base catalog
  contract); without text the effect fails honestly with `target_missing` /
  `task_plan_required` before any side effect and the worker refunds (Stars) or
  cancels (free) — money is never kept for an unfulfilled order.
- Emergency-stop restore for an active personality overlay is applied on the
  existing shop-worker maintenance cycle (default 30 s); replies stop honoring
  an expired/cancelled overlay immediately, and the engine's own event/directive
  stop checks are immediate for tasks.
- A crash in the narrow window after the v54 directive is created but before the
  `effect_produced` checkpoint is recorded is treated by the existing worker as
  `outcome_unknown`; in this base that path is `_fail_order("outcome_unknown")`
  **without** `refund_attention`, i.e. `refund_pending`/automatic refund, and
  the directive/overlay may remain active until cancelled. This is a known base
  `effect_started` follow-up, not introduced by this candidate; the admin lane
  must cancel the effect (or maintenance must also scan the affected state).

## Review r1 fixes (candidate `shop-exec-personality-task`, 2.58.297)

- **R1-F1 (fixed):** the paid term now starts at confirmed activation.
  `shop_personality_effect._expiry` uses the effect-start `now` (not
  `quote.frozen_at`); `shop_task_plan._plan_expiry` uses the compiler/effect
  `now`; `shop_grants.issue_for_order` anchors the grant at the confirmed
  payment/authorization fact (`order.updated_at`) with a current-time fallback.
  Probe test: frozen 12:00, effect 12:10, duration 3600 → `expires_at` is
  activation+3600 (+600 s vs the old quote anchor).
- **R1-F2 (fixed):** the compiler instruction was renamed
  `SHOP_TASK_PLAN_SYSTEM_PROMPT` (so the EVOL-018 grep heuristic sees it) and
  declared via `prompt_registry.declare_prompt` as block `shop.task_plan`
  (`services/shop_task_plan.SHOP_TASK_PLAN_SYSTEM_PROMPT`, composition point
  `shop/task_plan`). Label `shop-task-plan-01`, seal `sha12` recorded in
  `FACTORY_REVISION_SEALS`, `FACTORY_SET_SHA256_12` bumped
  (`25c48d093c8e` → `96668e984f63`). The new test proves the audit sees the
  constant as an unregistered candidate with an empty registry and closes it
  with the real registry.
- **N2:** task product registered with a bounded `timeout_seconds=240` hint on
  the existing worker (compile may exceed the 30 s global liveness window).
- **N3:** delivery falls back to the confirmed `reply_to_message_id` target;
  the human preview never prints a raw numeric participant id.
- **N5:** maintenance also cleans the overlay of a `completed` `at` session.
- **N4:** admin cancel remains an explicit effect seam (`cancel()` +
  `default_effect()`); a generic directive cancel does not clear the overlay.
- **N6:** identity counts corrected: `test_deploy_identity.py` = 38 passed;
  the three identity files = 119 passed. `test_evol018_prompt_audit.py`'s
  file/candidate pin was stale and is updated to the actual candidate tree
  (352/82/80, test-only; it was already red on the 2.58.296 base); the new
  registry block is covered by its own test and by seal/fingerprint integrity.

## Review r2 fix (candidate `shop-exec-personality-task`, 2.58.297)

- **R2-F1 (fixed):** `PersonalityEffect.maintain` no longer mixes
  `STATE_COMPLETED` into the ACTIVE expiry/stop query. It performs a separate
  bounded ACTIVE query first (expiry/emergency-stop cleanup) and a separate
  bounded COMPLETED overlay sweep afterwards, so an old completed backlog
  cannot starve an active session. Regression test: 50 completed personality
  directives created before one active session + chat emergency stop +
  `maintain(limit=50)` → the active directive is cancelled, the overlay is
  cleared and `resolve_core_ref` is no longer `temporary`. The simple N5
  completed-session cleanup test remains.

Cross-lane notes (outside this lane, not edited):

- `shop_grants` activation anchoring is shared by all term products: the avatar
  lane must reconcile the same confirmed-activation anchor.
- The prompt fingerprint/count pins must be re-pinned on the final combined
  tree when lanes are merged.
- N4 admin-cancel caller remains a separate lane; the effect seam is exposed
  via `cancel()` + `default_effect()`.
