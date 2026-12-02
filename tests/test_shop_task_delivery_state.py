"""Shop task delivery state: plan creation is not successful execution.

Live defect 2.58.297: the order was marked ``delivered`` when the directive
plan was materialized, before the directive actually ran and delivered the
message.  These are contract tests on the real durable shop/directive stacks:

* creating the plan leaves the order honestly ``executing`` ("Запланировано");
* the order becomes ``delivered`` only after the directive occurrence really
  executed;
* a failed/expired/cancelled directive settles the order with the existing
  refund/cancel/attention semantics;
* restart/reconciliation settles a delivered directive without re-executing
  it (no double delivery, no second scheduler).
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from services import managed_directives, shop_panel
from services.action_grants import engage_emergency_stop, scope_key_for
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import TaskEffect
from tests.test_shop_personality_task_effects import (
    BUYER,
    CHAT,
    NOW,
    RecordingExecutor,
    Stack,
    _directive_id,
    _task_plan,
    _worker_stack,
    settings_values,
)


async def _task_order(stack, plan, *, duration=0):
    order, grant = await stack.order(
        ProductKey.TASK,
        target={"text": "поручение", "plan": plan},
        duration=duration)
    return order, grant


async def _scheduled_order(stack, *, at_offset=60):
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "готово"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + at_offset},
        limits={"max_runs": 1})
    order, grant = await _task_order(stack, plan)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    job_id = await queue.enqueue(stack.store.get(order.order_id), grant)
    assert job_id
    results = await worker.tick()
    assert results and results[0].status == "completed"
    return plan, stack.store.get(order.order_id), worker


@pytest.mark.asyncio
async def test_plan_creation_is_not_delivery(tmp_path):
    stack = await Stack(tmp_path).init()
    _plan, order, worker = await _scheduled_order(stack)
    try:
        assert order.status is OrderStatus.EXECUTING
        assert order.execution_ref.startswith("pending:directive:")
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(order.execution_ref))
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        assert directive.run_count == 0
        # The buyer sees an honest scheduled status, not "Выполнено".
        assert shop_panel.status_text(order) == "Запланировано"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_order_delivered_only_after_directive_execution(tmp_path):
    stack = await Stack(tmp_path).init()
    _plan, order, worker = await _scheduled_order(stack)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="delivery-state",
        settlement=worker.settle_directive)
    try:
        # Still scheduled: nothing may be marked delivered or executed.
        await runner.run_due(now=NOW.timestamp() + 30)
        assert executor.calls == []
        assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING

        await runner.run_due(now=NOW.timestamp() + 61)
        assert [call[0]["action"] for call in executor.calls] == ["deliver"]
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.execution_ref.startswith("directive:")
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(delivered.execution_ref))
        assert directive is not None and directive.run_count == 1
        # The user-facing status now reports the completed action.
        assert shop_panel.status_text(delivered) == "Выполнено"

        # A restarted runner must not execute or deliver a second time.
        restarted = managed_directives.DirectiveRunner(
            stack.db, executor=executor, worker_id="delivery-restart",
            settlement=worker.settle_directive)
        assert await restarted.run_due(now=NOW.timestamp() + 62) == []
        assert len(executor.calls) == 1
        assert await worker.settle_task_orders() == []
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_delayed_task_keeps_scheduled_until_due(tmp_path):
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "позже"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 3600},
        limits={"max_runs": 1})
    order, grant = await _task_order(stack, plan)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="delayed",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        scheduled = stack.store.get(order.order_id)
        assert scheduled.status is OrderStatus.EXECUTING
        assert shop_panel.status_text(scheduled) == "Запланировано"

        assert await runner.run_due(now=NOW.timestamp() + 60) == []
        assert executor.calls == []
        assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING

        await runner.run_due(now=NOW.timestamp() + 3601)
        assert len(executor.calls) == 1
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_failed_directive_refunds_paid_task(tmp_path):
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await _task_order(stack, plan, duration=3600)

    class FailingExecutor:
        async def __call__(self, step, ctx):
            return {"ok": False, "reason": "tool_error"}

    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=FailingExecutor(), worker_id="failed",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW.timestamp() + 61)
        failed = stack.store.get(order.order_id)
        assert failed.status is OrderStatus.FAILED
        assert failed.financial_state is FinancialState.REFUND_PENDING
        assert failed.refund is not None and failed.refund.status == "pending"
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(failed.execution_ref))
        assert directive is not None and directive.state == "failed"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_failed_free_task_cancels_without_delivery(tmp_path):
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60})
    order, grant = await _task_order(stack, plan)

    class FailingExecutor:
        async def __call__(self, step, ctx):
            return {"ok": False, "reason": "tool_error"}

    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=FailingExecutor(), worker_id="free-failed",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW.timestamp() + 61)
        cancelled = stack.store.get(order.order_id)
        assert cancelled.status is OrderStatus.CANCELLED
        assert cancelled.financial_state is not FinancialState.STARS_PAID
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_unknown_outcome_is_attention_not_auto_refund(tmp_path):
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await _task_order(stack, plan, duration=3600)

    class UnknownExecutor:
        async def __call__(self, step, ctx):
            return {"ok": False, "reason": "outcome_unknown"}

    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=UnknownExecutor(), worker_id="unknown",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW.timestamp() + 61)
        unsettled = stack.store.get(order.order_id)
        assert unsettled.status is OrderStatus.FAILED
        assert unsettled.financial_state is FinancialState.REFUND_ATTENTION
        assert unsettled.refund is not None \
            and unsettled.refund.status == "attention"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_step_outcome_unknown_maps_to_attention(tmp_path):
    """The directive's own unknown-outcome marker must not auto-refund."""
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await _task_order(stack, plan, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        scheduled = stack.store.get(order.order_id)
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(scheduled.execution_ref))
        claimed, _reason, _ = await managed_directives.claim_step(
            stack.db, directive_id=directive.directive_id,
            expected_generation=directive.generation,
            expected_revision=directive.revision, occurrence=0, step_index=0,
            action_key=f"test:{directive.directive_id}", worker_id="t",
            now=int(NOW.timestamp()))
        assert claimed
        done = await managed_directives.complete_step(
            stack.db, directive_id=directive.directive_id,
            expected_generation=directive.generation,
            expected_revision=directive.revision, occurrence=0, step_index=0,
            step_state=managed_directives.STEP_UNKNOWN,
            reason=managed_directives.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN,
            now=int(NOW.timestamp()))
        assert done.ok
        assert order.order_id in await worker.settle_task_orders()
        unsettled = stack.store.get(order.order_id)
        assert unsettled.status is OrderStatus.FAILED
        assert unsettled.financial_state is FinancialState.REFUND_ATTENTION
        assert unsettled.refund is not None \
            and unsettled.refund.status == "attention"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_expired_before_execution_refunds_and_runs_nothing(tmp_path):
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "поздно"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 600},
        limits={"max_runs": 1},
        expires_at=int(NOW.timestamp()) + 900)
    order, grant = await _task_order(stack, plan, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="expired",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW.timestamp() + 3601)
        assert executor.calls == []
        expired = stack.store.get(order.order_id)
        assert expired.status is OrderStatus.FAILED
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(expired.execution_ref))
        assert directive is not None and directive.state == "expired"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_emergency_stop_before_execution_is_not_delivery(tmp_path):
    """A skipped-only occurrence advances run_count but is not delivery."""
    stack = await Stack(tmp_path).init()
    _plan, order, worker = await _scheduled_order(stack)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="stopped",
        settlement=worker.settle_directive)
    try:
        await engage_emergency_stop(
            stack.db, scope_key=scope_key_for(CHAT), reason="stop",
            actor_user_id=1, admin_verified=True, now=NOW.timestamp())
        await runner.run_due(now=NOW.timestamp() + 61)
        assert executor.calls == []
        stopped = stack.store.get(order.order_id)
        assert stopped.status is OrderStatus.CANCELLED
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(order.execution_ref))
        assert directive is not None
        assert await managed_directives.has_completed_step(
            stack.db, directive.directive_id) is False
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_edited_directive_still_proves_completed_delivery(tmp_path):
    """A revision bump drops step rows; the audit trail still proves delivery."""
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "тик"}],
        trigger={"kind": "interval", "every": 60},
        limits={"max_runs": 3})
    order, grant = await _task_order(stack, plan)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="edited")
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW.timestamp() + 61)
        assert len(executor.calls) == 1
        scheduled = stack.store.get(order.order_id)
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(scheduled.execution_ref))
        assert directive is not None and directive.run_count == 1
        updated = await managed_directives.update_directive(
            stack.db, directive.directive_id,
            expected_revision=directive.revision,
            expected_generation=directive.generation,
            steps=directive.steps, trigger=directive.trigger,
            limits=directive.limits, targets=directive.targets,
            now=int(NOW.timestamp()) + 62)
        assert updated.ok
        # Old-revision step rows are gone, but the real action happened.
        assert order.order_id in await worker.settle_task_orders()
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
        assert len(executor.calls) == 1
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_cancelled_directive_settles_scheduled_free_order(tmp_path):
    stack = await Stack(tmp_path).init()
    _plan, order, worker = await _scheduled_order(stack)
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)
    try:
        assert await effect.cancel(order, actor_user_id=1,
                                   reason="buyer_cancelled")
        settled = await worker.settle_task_orders()
        assert order.order_id in settled
        cancelled = stack.store.get(order.order_id)
        assert cancelled.status is OrderStatus.CANCELLED
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_restart_reconciles_delivered_directive_without_reexecution(
        tmp_path):
    """A crash after the action but before the order write must not re-run it."""
    stack = await Stack(tmp_path).init()
    _plan, order, worker = await _scheduled_order(stack)
    executor = RecordingExecutor()
    # No settlement observer on purpose: simulate a crash between the real
    # directive execution and the order transition.
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="crash")
    try:
        await runner.run_due(now=NOW.timestamp() + 61)
        assert len(executor.calls) == 1
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(order.execution_ref))
        assert directive is not None and directive.run_count == 1
        still_executing = stack.store.get(order.order_id)
        assert still_executing.status is OrderStatus.EXECUTING

        settled = await worker.settle_task_orders()
        assert order.order_id in settled
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.execution_ref.startswith("directive:")
        # Reconciliation is idempotent and never calls the executor again.
        assert await worker.settle_task_orders() == []
        assert len(executor.calls) == 1
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_orphan_sweep_does_not_refund_scheduled_task(tmp_path):
    stack = await Stack(tmp_path).init()
    _plan, order, worker = await _scheduled_order(stack)
    try:
        worker._sweep_seconds = 1
        worker._now_fn = lambda: NOW + timedelta(seconds=60)
        assert await worker.sweep_executing() == []
        assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()
