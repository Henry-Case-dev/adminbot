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
from services.stars_payments import LedgerKind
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
from tests.support.grant_clock import grant_clock


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    """Pin the grants wall-clock seam to the imported calendar ``NOW``.

    ``test_shop_personality_task_effects`` fixes its order/grant timestamps at
    ``NOW``; this module builds the same stack, so the grant-expiry checks must
    observe that simulated instant rather than the real wall clock (which has
    moved past ``NOW + duration``).
    """
    with grant_clock(NOW):
        yield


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
async def test_unknown_step_without_stop_on_failure_is_attention_not_refund(
        tmp_path):
    """Two steps, ``stop_on_failure=False``: unknown step 0 + done step 1.

    The occurrence completes (``max_runs`` exhausted) with ``last_error=''``
    but one step's external effect is unknown. Settlement must map it to
    ``refund_attention``, never to an automatic full refund, because the
    unknown step may already have happened.
    """
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}},
               {"action": "deliver", "text": "готово"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1, "stop_on_failure": False})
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
        assert directive is not None
        outcomes = (
            (0, managed_directives.STEP_UNKNOWN,
             managed_directives.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN),
            (1, managed_directives.STEP_DONE, ""),
        )
        for index, step_state, step_reason in outcomes:
            claimed, _claim_reason, _ = await managed_directives.claim_step(
                stack.db, directive_id=directive.directive_id,
                expected_generation=directive.generation,
                expected_revision=directive.revision,
                occurrence=0, step_index=index,
                action_key=f"test:{directive.directive_id}:{index}",
                worker_id="unknown-nostop", now=int(NOW.timestamp()))
            assert claimed
            done = await managed_directives.complete_step(
                stack.db, directive_id=directive.directive_id,
                expected_generation=directive.generation,
                expected_revision=directive.revision,
                occurrence=0, step_index=index,
                step_state=step_state, reason=step_reason,
                now=int(NOW.timestamp()))
            assert done.ok
            directive = done.directive
        assert directive is not None
        assert directive.state in managed_directives.TERMINAL_STATES

        assert order.order_id in await worker.settle_task_orders()
        settled = stack.store.get(order.order_id)
        assert settled.status is OrderStatus.FAILED
        assert settled.financial_state is FinancialState.REFUND_ATTENTION
        assert settled.refund is not None \
            and settled.refund.status == "attention"

        directive = await managed_directives.get_directive(
            stack.db, directive.directive_id)
        assert directive is not None
        # No last_error is involved: the durable marker alone must drive it.
        assert directive.last_error == ""
        assert managed_directives.outcome_unknown(directive)
        assert not managed_directives.delivery_confirmed(directive)
        # The internal marker never leaks into the public plan contract.
        assert "_outcome_unknown" not in directive.limits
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
        assert managed_directives.delivery_confirmed(directive) is False
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_multi_step_emergency_stop_between_steps_is_not_delivery(
        tmp_path):
    """A done tool step must not make a later skipped deliver count as delivery."""
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}},
               {"action": "deliver", "text": "готово"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await _task_order(stack, plan, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    calls: list[str] = []

    class StopAfterFirstStep:
        async def __call__(self, step, ctx):
            calls.append(str(step.get("action")))
            if step.get("action") == "tool":
                await engage_emergency_stop(
                    stack.db, scope_key=scope_key_for(CHAT), reason="stop",
                    actor_user_id=1, admin_verified=True,
                    now=NOW.timestamp())
                return {"ok": True, "result": {"tool": step.get("tool")}}
            return {"ok": True, "delivered": True,
                    "result": {"delivered": True}}

    runner = managed_directives.DirectiveRunner(
        stack.db, executor=StopAfterFirstStep(), worker_id="stop-between",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW.timestamp() + 61)
        assert calls == ["tool"], "the deliver step must never run"
        refused = stack.store.get(order.order_id)
        assert refused.status is OrderStatus.FAILED
        assert refused.financial_state is FinancialState.REFUND_PENDING
        assert refused.refund is not None and refused.refund.status == "pending"
        scheduled = stack.store.get(order.order_id)
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(scheduled.execution_ref))
        assert directive is not None
        assert managed_directives.delivery_confirmed(directive) is False
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_failed_deliver_with_stop_on_failure_false_is_refunded(
        tmp_path):
    """stop_on_failure=false must not turn a failed delivery into success."""
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}},
               {"action": "deliver", "text": "готово"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 2, "stop_on_failure": False})
    order, grant = await _task_order(stack, plan, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)

    class DeliverFails:
        async def __call__(self, step, ctx):
            if step.get("action") == "tool":
                return {"ok": True, "result": {"tool": step.get("tool")}}
            return {"ok": False, "reason": "send_failed"}

    runner = managed_directives.DirectiveRunner(
        stack.db, executor=DeliverFails(), worker_id="soft-fail",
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
        assert directive is not None
        assert managed_directives.delivery_confirmed(directive) is False
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_edited_directive_still_proves_completed_delivery(tmp_path):
    """A revision bump drops step rows; the audit trail still proves delivery."""
    stack = await Stack(tmp_path).init()
    # No ``max_runs``: a requested count would make the later manual expiry a
    # truthful shortfall (covered by the interval-term contract tests). Here
    # the regression under test is that a revision bump must not erase the
    # durable proof that a real delivery happened.
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "тик"}],
        trigger={"kind": "interval", "every": 60},
        expires_at=int(NOW.timestamp()) + 180)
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
        # Old-revision step rows are gone, but the real action happened. Per
        # OBS-1 the multi-run order is still executing, so requests to settle
        # while the directive is live stay pending; the completed-delivery
        # fact survived the revision bump and settles only when the term ends.
        assert managed_directives.delivery_confirmed(
            await managed_directives.get_directive(
                stack.db, directive.directive_id)) is True
        assert order.order_id not in await worker.settle_task_orders()
        assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING
        await managed_directives.expire_directive(
            stack.db, directive.directive_id, reason="test_term_end",
            now=int(NOW.timestamp()) + 63)
        assert order.order_id in await worker.settle_task_orders()
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
        assert len(executor.calls) == 1
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_cancel_failure_revokes_grant_and_stops_execution(
        tmp_path, monkeypatch):
    """If directive cancellation fails, the grant is revoked as a hard stop."""
    from services import action_grants

    stack = await Stack(tmp_path).init()
    _plan, order, worker = await _scheduled_order(stack)
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)

    async def broken_cancel(*_args, **_kwargs):
        raise RuntimeError("cancel store unavailable")

    monkeypatch.setattr(managed_directives, "cancel_directive",
                        broken_cancel)
    try:
        cancelled_order = stack.orders.cancel(
            order.order_id, expected_version=order.version,
            idempotency_key="test-cancel", reason="buyer_cancelled",
            now=NOW)
        assert cancelled_order.status is OrderStatus.CANCELLED
        assert await effect.cancel(order, reason="buyer_cancelled") is True
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(order.execution_ref))
        grant = await action_grants.get_grant(stack.db, directive.grant_id)
        assert grant is not None
        assert grant.state == action_grants.STATE_REVOKED
        # Revoked grant denies the step: nothing executes.
        executor = RecordingExecutor()
        runner = managed_directives.DirectiveRunner(
            stack.db, executor=executor, worker_id="revoked",
            settlement=worker.settle_directive)
        await runner.run_due(now=NOW.timestamp() + 61)
        assert executor.calls == []
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_permanent_delivery_record_failure_is_attention(
        tmp_path, monkeypatch):
    """A performed action with an unwritable delivery is attention, not retry."""
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "готово"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await _task_order(stack, plan, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="record-fail")
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW.timestamp() + 61)
        assert len(executor.calls) == 1

        async def unwritable(*_args, **_kwargs):
            return False

        monkeypatch.setattr(worker, "_confirm_delivery", unwritable)
        settled = await worker.settle_task_orders()
        assert order.order_id in settled
        failed = stack.store.get(order.order_id)
        assert failed.status is OrderStatus.FAILED
        assert failed.financial_state is FinancialState.REFUND_ATTENTION
        assert failed.refund is not None \
            and failed.refund.status == "attention"
        # Idempotent: no second execution and no automatic refund retry.
        assert await worker.settle_task_orders() == []
        assert len(executor.calls) == 1
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_settle_task_orders_isolates_one_order_failure(
        tmp_path, monkeypatch):
    """One failing settlement must not abort the maintenance pass."""
    stack = await Stack(tmp_path).init()
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    orders = []
    try:
        for index in range(2):
            plan = _task_plan(
                steps=[{"action": "deliver", "text": f"t{index}"}],
                trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
                limits={"max_runs": 1})
            order, grant = await _task_order(stack, plan)
            await queue.enqueue(stack.store.get(order.order_id), grant)
            await worker.tick()
            scheduled = stack.store.get(order.order_id)
            directive = await managed_directives.get_directive(
                stack.db, _directive_id(scheduled.execution_ref))
            await managed_directives.cancel_directive(
                stack.db, directive.directive_id, reason="test_cancel",
                now=NOW.timestamp())
            orders.append(scheduled.order_id)

        original = worker.settle_directive
        calls = []

        async def flaky(directive):
            calls.append(directive.order_id)
            if len(calls) == 1:
                raise RuntimeError("one order failed")
            return await original(directive)

        monkeypatch.setattr(worker, "settle_directive", flaky)
        settled = await worker.settle_task_orders()
        assert calls, "both candidates must be visited"
        statuses = [stack.store.get(order_id).status for order_id in orders]
        assert statuses.count(OrderStatus.CANCELLED) == 1
        assert statuses.count(OrderStatus.EXECUTING) == 1
        assert settled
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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure, unknown",
    [("send_failed", False), ("delivery_unknown", True)],
    ids=["failed", "unknown"],
)
async def test_failed_last_run_after_delivery_is_attention_not_delivered(
        tmp_path, failure, unknown):
    """F1 (SHOP-TASK-SHORTFALL-R11): one of two promised runs did not deliver.

    ``stop_on_failure=false`` must not turn a failed/unknown occurrence into a
    completed run (and must not confirm the order delivery): the buyer got one
    real send out of the promised two, so the order fails with
    ``refund_attention`` — the delivered part is never auto-refunded — and
    exactly one credit/attention pair exists.
    """
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "тик"}],
        trigger={"kind": "interval", "every": 60, "misfire": "skip"},
        limits={"max_runs": 2, "stop_on_failure": False})
    order, grant = await _task_order(stack, plan, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)

    class SecondRunFails:
        def __init__(self):
            self.calls = 0

        async def __call__(self, step, ctx):
            self.calls += 1
            if self.calls == 1:
                return {"ok": True, "delivered": True,
                        "result": {"delivered": True}}
            return {"ok": False, "reason": failure}

    executor = SecondRunFails()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="failed-second-run",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        ticked = await worker.tick()
        assert ticked and ticked[0].status == "completed"
        scheduled = stack.store.get(order.order_id)
        assert scheduled.status is OrderStatus.EXECUTING
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(scheduled.execution_ref))
        assert directive is not None and directive.next_due_at is not None
        first_due = int(directive.next_due_at)

        # The first promised run really delivers; the multi-run order stays
        # honestly executing instead of an early "Выполнено".
        await runner.run_due(now=first_due)
        assert executor.calls == 1
        assert stack.store.get(order.order_id).status \
            is OrderStatus.EXECUTING

        # The last promised run fails/unknown. Its occurrence executed but
        # did not deliver, so it must not be counted as a completed run and
        # the order must never be confirmed delivered.
        await runner.run_due(now=first_due + 60)
        assert executor.calls == 2
        failed = stack.store.get(order.order_id)
        assert failed.status is OrderStatus.FAILED
        assert failed.financial_state is FinancialState.REFUND_ATTENTION
        assert failed.refund is not None
        assert failed.refund.status == "attention"

        final = await managed_directives.get_directive(
            stack.db, directive.directive_id)
        assert final is not None
        assert final.state == managed_directives.STATE_COMPLETED
        assert managed_directives.completed_run_count(final) == 1
        assert managed_directives.promised_run_count(final) == 2
        assert managed_directives.requested_run_shortfall(final) is True
        assert managed_directives.outcome_unknown(final) is unknown
        assert managed_directives.delivery_confirmed(final) is True
        # Internal run counters never leak into the public plan contract.
        assert "_runs_completed" not in final.limits
        assert "_runs_attempted" not in final.limits

        entries = stack.store.entries_for_order(order.order_id)
        assert [entry.kind for entry in entries].count(
            LedgerKind.PAYMENT_CREDIT) == 1
        attention = [entry for entry in entries
                     if entry.kind is LedgerKind.REFUND_ATTENTION
                     and entry.refund_state == "attention"]
        assert len(attention) == 1
        assert not [entry for entry in entries if entry.requires_refund]

        # Restart/sweep neither re-sends nor writes a second credit/attention.
        assert await worker.settle_task_orders() == []
        await runner.run_due(now=first_due + 240)
        assert executor.calls == 2
        assert len(stack.store.entries_for_order(order.order_id)) \
            == len(entries)
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()
