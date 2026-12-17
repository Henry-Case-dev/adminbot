# SHOP-UNIVERSAL-SCOPE-01 — dynamic task-service delegation scope

- **Task:** SHOP-UNIVERSAL-SCOPE-01 (owner source:
  `plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md` §3–§6).
- **Branch:** `feat/shop-universal-scope-2026-12-15`
- **Base (integrated universal base):**
  `41ba8bf45505bf72ac6a542a345acabc47e50c5d` (2.58.350 + approved universal
  agency capabilities; version/workflow/AGENTS unchanged, no deploy).
- **Product candidate commit:**
  `c18f0dfeba44068a6288f669b4a5ebe53aefbffe`
  (tree `e4d1e2477099a955b5e4cecfdac10672d714744f`).
- **Evidence:** this directory in the follow-up evidence commit; all visual
  artifacts were generated against the exact product candidate above
  (`raw/meta.json`).

## What changed

### Canonical scope model (`services/task_scope.py`)

- Single server-side owner of task visibility/delegation policy. No second tool
  or parameter catalog: tools/groups/effects/auth classes come from
  `capability_catalog` + `tool_schemas` + `action_policy`; parameters/groups
  and safety metadata from `param_catalog`; modules/behavior areas from
  `module_registry`.
- Configuration uses existing multi-chat contracts:
  - global default: `bot_settings` key `shop.task_scope.policy`
    (`ConfigCache`/`hot_config`);
  - per-chat override: `chat_params.overrides` under the same key; absent means
    inherit the global layer item by item; a chat reset removes the key.
- Policy supports allow/deny of individual tools, tool groups, individual
  parameters, parameter groups, modules, behavior areas (`catalog_group`), and
  master gates `read_access` / `write_access`.
- Precedence: chat item > chat group > global item > global group > canonical
  default. Empty/absent layers inherit; malformed/unreadable configured policy
  fails closed for task execution (`scope_invalid`/`scope_unavailable`), while
  ordinary direct-chat behavior outside task delegation is unchanged.
- Canonical defaults when nothing is configured are explicit in the module
  docstring: classified non-admin/non-grant tools allowed; admin/grant-class
  tools denied by default (existing ACL gates still apply); visible
  non-protected settings readable; non-critical per-chat settings writable;
  product modules readable/writable; infrastructure/maintenance/system/hidden
  modules and secrets/prompts/keys/owner/pricing/voting/critical parameters
  never writable (or readable for protected values) through a task.
- Explicit safety/delegation metadata added to canonical declarations:
  `CapabilityDeclaration.scope_group`/`critical` and
  `ParamSpec.task_delegation` (`allowed`/`read_only`/`forbidden`), marked on
  owner/admin identity, image billing/prices, auction/voting rules, self-diag
  repo identity and summary admin-only setting. New capabilities/parameters
  appear automatically in the dynamic catalog through their standard
  declaration (`register_capability` / `register_param`); `ParamSpec` rejects
  unknown delegation metadata.

### Execution-time authorization

- `ToolRouter.dispatch` checks the fresh task scope for every call when a
  server-trusted task context marker is present (attached only by the
  directive executor for task/free-task directives; direct chat has no marker
  and is unchanged). Tool denial returns an explicit error before the handler.
- Payer/owner/chat authority: marker must match trusted `ctx.user_id` and
  `ctx.chat_id` (and grant reference when present); model arguments never
  select scope/permissions or grant; existing action-policy/ACL/grant checks
  remain authoritative.
- `get_parameters`/`set_parameter` and
  `get_behavior_modules`/`set_behavior_module` enforce tool + item/group/area
  + read/write gate + explicit critical metadata at execution. In task
  delegation a non-admin buyer may perform only allowed non-critical chat
  writes (per-chat parameter/controllable module); global writes still require
  a real global admin. Canonical value normalization/type/rule validation is
  enforced (fixed `_validate_value` to use real strict type checks instead of
  swallowing a missing helper).
- Critical protections: secrets/provider keys, prompts, hidden keys, prices,
  billing, auction/voting rules, admin/owner identity, global-only security
  settings and system modules are refused even if a stored scope tries to
  allow them; purchase of a task never becomes a universal permission, and
  moderation/payment/vote/ACL/emergency-stop/grant checks are untouched.
- Deferred/long-running obligations re-check fresh policy at execution
  (`chat_params.get_chat_params_fresh` in production) before each tool,
  delivery part and behavior step; revoking a tool/parameter after
  materialization or first occurrence fails the step and stops the obligation
  instead of using stale plan authority. The task planner also sees only
  scope-allowed tools through `task_scope.filter_tool_schemas`.
- Narrow integration hooks in `services/managed_directives.py`:
  `_validate_steps` now permits declared schema arguments (e.g.
  `set_parameter`'s canonical `scope` enum) while still rejecting undeclared
  authority/chat fields (lines 1131–1142); `_deliver_parts` re-checks scope
  before each physical delivery (lines 4747–4778); behavior step check
  (lines 5190–5205); tool/loop `ToolContext` marker attach (lines 5234–5239,
  5574–5579); structured `error/denied/unavailable/delivery_unknown` JSON
  tool results mark a step failed (lines 5246–5269). Media/event payload code
  was not edited. `services/shop_task_plan.py` filters planner schemas
  (lines 1473–1483).

### Admin API / UI

- `GET /api/shop/admin/task-scope` returns the live catalog
  (tools/groups/params/param groups/modules/areas with availability, defaults,
  global/chat/effective states) and policy; auth uses existing `_shop_access`
  and canonical ACL matrix for `shop.task_scope.policy` (global admin for
  global scope; chat admin/moderator view/edit matrix for chat scope; member
  403).
- `POST /api/shop/admin/catalog/task` accepts `task_scope` /
  `task_scope_reset` in the same canonical write unit as the product save
  (`_pricing_write_plan`), validates policy shape (422 typed error), writes
  global via `cache.set_many` and chat via `chat_params.set_chat_params`;
  scope-only UI saves do not freeze unrelated pricing/availability overrides.
- Product editor for «Дать поручение» adds a compact section using existing
  `.shop-*` design components/tokens: read/write gate selects, tabbed
  Инструменты/Параметры/Модули with search, group toggles, expandable
  parameter groups, locked/disabled critical entries, tri-state
  inherit/allow/deny selects, reset-to-global button, error/loading states.
  No admin redesign; responsive stacked controls at narrow widths.

## Verification (candidate `c18f0dfeb`)

- New deterministic tests `tests/test_shop_universal_scope_01.py`: **14 passed**
  (`checks/scope-new-pytest.txt`).
- Targeted existing suites (27 files: universal agency + followup, capability
  registry/intent/fallbacks/AR-C3/mod ACL, action runtime
  authorization/contract/plan/e2e/media/reconciliation, param catalog,
  managed directives/full sequence, admin commands, shop web/prepay/UX/admin
  inheritance/chat config/task plan): **724 passed, 0 failed**
  (`checks/targeted-pytest.txt`). No base-identical failures; no tests weakened.
- JS suites (`tests/js/*shop*.js` + duplicate-method guard): **all rc=0**
  (`checks/js-tests.txt`); `node --check web/app.js` rc=0
  (`checks/js-syntax.txt`); compileall rc=0 (`checks/compileall.txt`).
- Rendered local stand (real FastAPI/template/app.js/router/service/stores;
  external Telegram/Stars/chat_params/L1-intent/bot_settings simulated at the
  boundary; NOT official client): **87/87 checks, 0 failed, 23 PNG**
  (`json/playwright_scope_checks.json`, `png/`, `raw/`, `checks/visual-run.txt`).
  Coverage: owner desktop 1280 save→reopen→reload→effective API; chat
  override save/reopen/reload/reset inheritance; mobile 390 save/reload and
  narrow 320 layouts; tools/params/modules catalog/search/groups; member
  storefront and admin 403 at 1280/390/320; Mini App compact 390 owner/member
  storefront; no horizontal overflow/clipped controls/internal tokens; no page
  errors.

## Gaps / honest limits

- Independent Reviewer review and independent Browser Use are not part of this
  Builder run; the rendered evidence is Builder-produced Playwright on the
  local isolated stand. Reviewer/non-authoring executor must independently
  verify candidate `c18f0dfeb` and affected visual surfaces.
- No live Telegram/Stars payment, production deployment, version bump or
  workflow DB mutation was performed; no real provider/paid API calls were
  made.
- The stand simulates external Telegram/Stars/chat_params/L1-intent/global
  settings boundaries; local Chromium console has unrelated admin boot 503s
  (existing isolated stand endpoints), zero page errors.
- No database migration is required (scope policy is stored in existing
  `bot_settings`/`chat_params` JSON overlays). Base-identical failures: none
  in the recorded targeted run; full project suite not run.
- Concurrent ownership note: another Builder owns media/event files; the
  listed narrow `managed_directives.py`/`shop_task_plan.py` hooks must be
  reconciled by Orchestrator if those files merge concurrently.
