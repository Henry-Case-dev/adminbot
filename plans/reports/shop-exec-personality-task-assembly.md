# Shop executors: temporary personality + universal task (EPIC-LIVING-PERSONALITY §5/§6)

- Worktree: `WorkspaceData/worktrees/c742e4de9e92c489/shop-exec-personality-task-267f56320da2-7bc0d4ff`
- Branch: `shop-exec-personality-task`
- Base: `3d0c0fce0` (2.58.296, v54 live, APPROVED_FOR_DEPLOY candidate `64ff7fc5a`)
- Product commits: `ab496e058` (feat) + `fecb85c99` (profile-provision fix) +
  `66a8b9104` (version bump, `APP_VERSION = "2.58.297"`)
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
  the engine capability `managed_directive` for the two products.
- `services/shop_execution.py` — additive `extra_maintainers` hook on the one
  existing shop worker (default empty; existing callers unchanged).
- `services/prompt_composer.py` — `resolve_core_ref` reads a live, unexpired
  `shop.personality` overlay as `source="temporary"`, `origin="shop_purchase"`,
  `detail_reason="shop_temporary"`; expired/cleared overlays are ignored at read
  time, so restore does not depend on a timer.
- `services/prompt_registry.py` — registers `shop_temporary` in
  `CORE_DETAIL_REASONS`.
- `services/managed_directives.py` — the directive's trusted `source_text` is
  passed as the tool-turn query, so paid/user-turn-gated tools see the owner's
  real instruction (not model step arguments).
- `bot.py` — minimal marked registration of the two effects and the task
  compiler; the worker gets `_personality_effect.maintain`. No second
  scheduler/executor.

Tests: `tests/test_shop_personality_task_effects.py` (new, 26 tests).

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
488 passed, 1 warning
```

=> 26 new tests, 0 new failures vs base, no base-red.

Additional:

- `python -m compileall` on all changed modules — OK.
- `python -m tests.routes_contract --check` — `web/api/routes.py` and
  `web/api/shop.py` contracts match (no route drift).
- Prompt-core regression suites (`test_p0_prompts_core`,
  `test_p0_checkup_core_contract`, `test_asap_w1_semantics`,
  `test_expression_isolation_followup`): 50 passed.

The 26 tests cover: personality purchase → preview → apply → effective reply
Core → expiry restore → admin cancel → restart; maintenance on chat/global
emergency stop; per-user/chat isolation; free/paid/admin quotes and saved price;
missing-description failure before side effects; the overlay's single-writer
CAS store + unrelated-key preservation + missing-profile provisioning; task
one-off/delayed/multi-tool/addressed delivery, periodic and event triggers,
free-text compiler, non-determinism-safe retry, invalid/past/unbounded plans,
cancel/grant-revocation/emergency stop, restart without double execution; both
products executed through the real `ShopEffectRegistry` + `ShopOrderExecuteWorker`
+ `task_jobs` queue; the directive tool turn carries the user instruction.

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
  `outcome_unknown` (attention/manual review, not auto-refund); the directive
  stays active for review.
