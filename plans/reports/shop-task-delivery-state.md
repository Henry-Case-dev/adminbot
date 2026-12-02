# Shop task delivery state — plan creation is not execution

- Base: `0c71bf462` (release 2.58.297).
- Branch: `shop-task-delivery-state`.
- Product commits: `ce34dd95b` (main fix), `2723178ef` (delivery proof across
  edits) and `329cf449d` (review F1: occurrence-level delivery proof,
  cancellation hard-stop, per-order isolation, attention on unwritable
  delivery record); followed by this docs commit.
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
   - `settle_directive` confirms `delivered` only from a durable
     occurrence-level fact: **every** step of a completed occurrence is
     `done`. `run_count` alone is not proof (a skipped/failed last step can
     advance it), and `stop_on_failure=false` cannot turn a failed delivery
     into success. A paid order with any skipped/failed/unknown step in the
     would-be delivered occurrence goes to refund/attention.
   - A terminal directive without execution settles the order through the
     existing `_fail_order` path: paid → `failed` + refund pending (or
     refund-attention for unknown outcome), free → `cancelled`.
   - `settle_task_orders` is a bounded maintenance pass (startup/periodic) for
     crash recovery: a directive that already executed is marked delivered
     without executing it again. Each order is isolated in `try/except`, so one
     failing paid order cannot abort the pass.
   - If the real action happened but the local `delivered` transition stays
     unwritable after bounded retries, the order goes to a durable
     refund-attention outcome (never an automatic refund and never an endless
     delivery retry).
   - `sweep_executing` no longer refunds an order owned by a durable directive,
     so a scheduled task is not treated as an orphan.
3. `services/managed_directives.py`
   - `DirectiveRunner` accepts an optional settlement observer and invokes it
     after every claimed run (normal and early expiry/stop/failure branches).
     A module-level handler is installed by `bot.py`; the observer is a
     product callback, not an executor.
   - `complete_step` records the internal durable `_delivery_confirmed` fact
     only when the closing occurrence has every step `done`; `delivery_confirmed`
     exposes it and the public limits view filters it. Edits preserve the fact
     (`stop_on_failure=false` cannot erase/upgrade it).
   - `start_scheduler` passes the optional settlement through.
4. `services/shop_panel.py` / `handlers/shop_panel.py`
   - While the order is `executing` and points to a pending directive, the user
     sees "Запланировано"; after real execution the ordinary delivered status
     applies.
   - Cancelling a free scheduled task from the panel also cancels its directive.
     `TaskEffect.cancel` retries once and **revokes the directive grant** as a
     hard stop; if both fail the panel reports that the task could not be
     stopped instead of a false success.
5. `bot.py` installs/clears the settlement handler with the same shop worker.

No new scheduler, executor, queue or migration. Free/paid/admin authorization
and refund semantics are the existing ones; no real charges were made.

## Review F1 (blocking) and resolution

The first candidate accepted “any done step + run_count>0” as delivery. Two
reachable paths broke it: an emergency stop between a done tool step and the
delivery step, and `stop_on_failure=false` with a failed delivery step. Both
produced `delivered` with no message sent. The fix replaces that with a durable
occurrence fact written only when every step of the closing occurrence reached
`done`; both paths now settle paid orders as `failed` + refund pending and both
have dedicated real-stack regressions (18-test suite above).

## Tests

New contract suite `tests/test_shop_task_delivery_state.py` (18 tests):

- order is `executing`/`pending:directive:` and the UI says "Запланировано" at
  plan creation;
- `delivered` only after the directive action really executed;
- delayed task stays scheduled until due;
- paid failure → `failed` + refund pending; free failure → `cancelled`;
- unknown outcome → refund-attention (no automatic refund);
- expiry before execution → no executor call + refund;
- cancellation of a scheduled free task → `cancelled`, no execution;
- **F1 repro 1**: [tool done, deliver skipped by an emergency stop between
  steps] → paid order `failed` + refund pending, deliver never runs;
- **F1 repro 2**: [tool ok, deliver fail] with
  `{"max_runs": 2, "stop_on_failure": false}` → paid order `failed` + refund
  pending, never delivered;
- emergency-stop skipped-only occurrence is not delivery;
- restart after real execution reconciles to `delivered` without re-execution;
- an edited directive still proves the earlier delivered action;
- orphan sweep does not refund a scheduled task;
- cancel-store failure still revokes the grant and denies execution;
- a permanently unwritable delivery transition becomes refund-attention;
- one failing settlement does not abort the maintenance pass.

Existing `tests/test_shop_personality_task_effects.py` updated to the new
contract (task handler is pending; delivered after runner execution).

Commands (same venv, isolated worktree):

```
python -m pytest tests/test_shop_task_delivery_state.py -q
# 18 passed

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
# 532 passed, 4 failed (pre-existing fixed-timestamp grant expiry in
# test_shop_durable/test_shop_union_grants; identical failures on base and
# candidate after the clock crossed the fixtures' 2026-12-02 grant term)

# same files + personality/task + new suite on the candidate:
# 585 passed, 4 failed (the same pre-existing four)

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
