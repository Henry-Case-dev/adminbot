# Shop task delivery state — plan creation is not execution

- Base: `0c71bf462` (release 2.58.297).
- Branch: `shop-task-delivery-state`.
- Product commits: `ce34dd95b` (main fix) and `2723178ef` (completed-step
  proof across directive edits); followed by this docs commit.
- Scope: `ProductKey.TASK` only; personality/image/avatar/vote paths unchanged.

## Defect

Live E2E 2.58.297 (`plans/reports/shop-live-e2e-2.58.297.md` and journal)
showed order `90510f95a280459296c10c00d76e0d4a` becoming `delivered` at
11:52:52 right after `directive.planned`, while the directive actually ran at
11:53:46. The order displayed "Выполнено" while the task was still scheduled.

Root cause: `TaskEffect.handler` returned `directive:<id>` when the plan was
materialized. `ShopOrderExecuteWorker` treats a normal handler return as a
completed delivery, so `_confirm_delivery` immediately wrote `delivered`. The
durable directive was still `active` with `run_count=0`.

## Fix

1. `services/shop_task_effect.py`
   - `TaskEffect.handler` returns `pending:directive:<id>` for both a new and a
     previously materialized directive (restart/retry keeps one plan and never
     claims delivery). The produced/pending checkpoint path still prevents a
     second compiled plan.
   - `_directive_for_order` understands the pending reference for cancel.
2. `services/shop_execution.py` (existing shop worker, no second scheduler)
   - The worker's existing `PENDING_RESULT_PREFIX` path keeps the order
     `executing`, attaches `execution_ref=pending:directive:<id>` and finishes
     the job `effect_pending`.
   - `settle_directive` confirms `delivered` only when the directive has a
     durably `done` step and at least one completed occurrence. `run_count`
     alone is not proof: a skipped-only occurrence (emergency stop/refusal)
     still advances the index.
   - A terminal directive without execution settles the order through the
     existing `_fail_order` path: paid → `failed` + refund pending (or
     refund-attention for unknown outcome), free → `cancelled`.
   - `settle_task_orders` is a bounded maintenance pass (startup/periodic) for
     crash recovery: a directive that already executed is marked delivered
     without executing it again.
   - `sweep_executing` no longer refunds an order owned by a durable directive,
     so a scheduled task is not treated as an orphan.
3. `services/managed_directives.py`
   - `DirectiveRunner` accepts an optional settlement observer and invokes it
     after every claimed run (normal and early expiry/stop/failure branches).
     A module-level handler is installed by `bot.py`; the observer is a
     product callback, not an executor.
   - `has_completed_step` exposes the durable DONE-step fact used for delivery
     (with the audit trail as fallback, so an edit that drops old step rows
     cannot erase proof of an action that already happened).
   - `start_scheduler` passes the optional settlement through.
4. `services/shop_panel.py` / `handlers/shop_panel.py`
   - While the order is `executing` and points to a pending directive, the user
     sees "Запланировано"; after real execution the ordinary delivered status
     applies.
   - Cancelling a free scheduled task from the panel also cancels its directive
     so a cancelled task cannot still run.
5. `bot.py` installs/clears the settlement handler with the same shop worker.

No new scheduler, executor, queue or migration. Free/paid/admin authorization
and refund semantics are the existing ones; no real charges were made.

## Tests

New contract suite `tests/test_shop_task_delivery_state.py` (13 tests):

- order is `executing`/`pending:directive:` and the UI says "Запланировано" at
  plan creation;
- `delivered` only after the directive action really executed;
- delayed task stays scheduled until due;
- paid failure → `failed` + refund pending; free failure → `cancelled`;
- unknown outcome → refund-attention (no automatic refund);
- expiry before execution → no executor call + refund;
- cancellation of a scheduled free task → `cancelled`, no execution;
- emergency-stop skipped-only occurrence is not delivery;
- restart after real execution reconciles to `delivered` without re-execution;
- an edited directive still proves the earlier delivered action from its audit
  trail;
- orphan sweep does not refund a scheduled task.

Existing `tests/test_shop_personality_task_effects.py` updated to the new
contract (task handler is pending; delivered after runner execution).

Commands (same venv, isolated worktree):

```
python -m pytest tests/test_shop_task_delivery_state.py -q
# 13 passed

# baseline batch on untouched base 0c71bf462:
python -m pytest tests/test_shop_core.py tests/test_shop_durable.py \
  tests/test_shop_panel.py tests/test_shop_release_258297.py \
  tests/test_shop_web.py tests/test_shop_ui_backend.py \
  tests/test_shop_union_grants.py tests/test_action_grants.py \
  tests/test_action_runtime_authorization.py \
  tests/test_action_runtime_contract.py tests/test_shop_vote_effects.py \
  tests/test_shop_vote_lifecycle.py tests/test_shop_moderation_intake.py \
  tests/test_shop_image_effect.py tests/test_shop_avatar_effect.py \
  tests/test_shop_enablement.py tests/test_managed_directives.py -q
# 536 passed

# same files + personality/task + new suite on the candidate:
# 584 passed

python -m compileall -q services handlers bot.py   # exit 0
```

Routes check (`test_routes_contract_barriers`, `test_unified_core_route_coverage`,
`test_epic33_router_isolation`, `test_epic37_router_isolation`): 81 passed,
4 failed identically on the untouched base (committed route manifest pin and
fact-check/vision reply timing), so they are pre-existing and unrelated.

RED/GREEN independent challenge (same real stack, no test edits):

```
base 0c71bf462:
  job_reason: delivered
  order_status: delivered
  execution_ref: directive:md1_...
  directive_state: active
  directive_run_count: 0

candidate ce34dd95b:
  job_reason: effect_pending
  order_status: executing
  execution_ref: pending:directive:md1_...
  directive_state: active
  directive_run_count: 0
```

## Remaining limitations

- Not deployed: production 2.58.297 still marks task orders delivered at plan
  creation until this branch is assembled and released by DevOps.
- Orders incorrectly marked `delivered` before the fix are historical; this
  change does not retroactively rewrite them (no automatic refund/mutation of
  already-settled history).
- No live Telegram E2E was run for this branch; the defect and fix are proven
  by the journal correlation plus the real-stack contract suite. A live check
  stays a DevOps/release step when the candidate is deployed.
