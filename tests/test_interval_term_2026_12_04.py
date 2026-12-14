"""Interval directive term must cover its requested schedule (2.58.306 live).

Live defect: a bounded "каждую минуту ... всего два раза" task was quoted with
``duration_seconds = 60`` measured from activation, while the durable interval
grid spans ``created_at + 120``. The directive's own ``expires_at`` was the
quote term (activation + 60), so the second slot fell 66 s past it, outside the
runner grace: occurrence 1 was ``skipped reason=expired`` and the shop order
still settled ``delivered`` with **1 of 2** runs.

Contract under test, through the real order/quote/grant/directive path with a
stubbed transport executor:

* the authoritative grid anchor is the directive's durable creation (or an
  explicit ``starts_at``), not the activation/quote instant;
* the directive term and the grant window share one schedule-derived floor
  (``first_due + (N-1)*P`` clamped by ``until``), so they cannot disagree;
* a quoted term shorter than the schedule still delivers all requested runs;
* never more than ``max_runs`` and never past ``until``;
* a genuinely skipped requested run settles the order as an honest
  failure/attention, never a clean ``delivered``;
* intervals without ``max_runs`` and non-interval ``at`` directives keep their
  existing term semantics.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services import action_grants as grants
from services import managed_directives as md
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import TaskEffect
from tests.test_shop_personality_task_effects import (
    NOW,
    RecordingExecutor,
    Stack,
    _directive_id,
    _task_plan,
    _worker_stack,
    settings_values,
)
from tests.support.grant_clock import grant_clock

CHAT = -1001234567890
PERIOD = 60
#: Live checkout -> plan/directive materialization lag (6 s on production).
LAG_SECONDS = 6
ACTIVATION_TS = int(NOW.timestamp())


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    """Pin the grants wall-clock seam to the ``NOW`` calendar used above."""
    with grant_clock(NOW):
        yield


def _moment(ts: int) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc)


async def _materialize(stack, *, plan, duration, creation_ts):
    """Real order/quote/grant, then the directive at ``creation_ts``."""
    order, grant_id = await stack.order(
        ProductKey.TASK,
        target={"text": "каждую минуту", "plan": plan},
        duration=duration,
    )
    effect = TaskEffect(db=stack.db, now_fn=lambda: _moment(creation_ts))
    ref = await effect.handler(
        order, grant_id=grant_id, job_id="job", action_key="act")
    directive = await md.get_directive(stack.db, _directive_id(ref))
    assert directive is not None
    return order, grant_id, directive


async def _stack(tmp_path):
    return await Stack(tmp_path).init()


@pytest.mark.asyncio
async def test_short_quoted_term_still_delivers_every_requested_run(tmp_path):
    """Live N=2 shape: quote term 60 s, two-run grid spans created_at + 120."""
    stack = await _stack(tmp_path)
    try:
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "ТИК-2"}],
            trigger={"kind": "interval", "every": PERIOD},
            limits={"max_runs": 2},
            # The live quote term measured from activation, shorter than the
            # anchored two-slot grid.
            expires_at=ACTIVATION_TS + PERIOD,
        )
        creation_ts = ACTIVATION_TS + LAG_SECONDS
        order, grant_id, directive = await _materialize(
            stack, plan=plan, duration=PERIOD, creation_ts=creation_ts)

        last_slot = creation_ts + 2 * PERIOD
        assert directive.created_at == creation_ts
        assert directive.next_due_at == creation_ts + PERIOD
        assert directive.expires_at == last_slot, (
            "the term must cover the last requested slot, not the shorter "
            "activation-based quote bound")
        assert last_slot > ACTIVATION_TS + PERIOD, "live defect shape"

        stored = await grants.get_grant(stack.db, grant_id)
        assert stored is not None and int(stored.expires_at) >= last_slot

        queue, effects, worker = await _worker_stack(stack)
        executor = RecordingExecutor()
        effects.register(ProductKey.TASK, TaskEffect(
            db=stack.db, now_fn=lambda: _moment(creation_ts)).handler)
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="interval-term",
            settlement=worker.settle_directive)
        try:
            await runner.run_due(now=creation_ts + PERIOD)
            assert len(executor.calls) == 1
            assert stack.store.get(order.order_id).status \
                is OrderStatus.EXECUTING

            await runner.run_due(now=creation_ts + 2 * PERIOD)
            assert len(executor.calls) == 2, (
                "the second requested slot must not be lost to the directive "
                "term ending before the schedule")

            final = await md.get_directive(stack.db, directive.directive_id)
            assert final is not None and final.state == md.STATE_COMPLETED
            assert final.run_count == 2
            assert stack.store.get(order.order_id).status \
                is OrderStatus.DELIVERED

            # No third run appears even well after the last slot.
            await runner.run_due(now=creation_ts + 3 * PERIOD)
            assert len(executor.calls) == 2
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_three_run_schedule_still_delivers_three_of_three(tmp_path):
    stack = await _stack(tmp_path)
    try:
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "ТИК-3"}],
            trigger={"kind": "interval", "every": PERIOD},
            limits={"max_runs": 3},
            expires_at=ACTIVATION_TS + 3 * PERIOD,
        )
        creation_ts = ACTIVATION_TS + 10
        order, _grant_id, directive = await _materialize(
            stack, plan=plan, duration=3 * PERIOD, creation_ts=creation_ts)
        assert directive.expires_at == creation_ts + 3 * PERIOD

        executor = RecordingExecutor()
        _queue, _effects, worker = await _worker_stack(stack)
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="interval-term-3",
            settlement=worker.settle_directive)
        try:
            for index in range(1, 4):
                await runner.run_due(now=creation_ts + index * PERIOD)
            assert len(executor.calls) == 3
            assert stack.store.get(order.order_id).status \
                is OrderStatus.DELIVERED
            await runner.run_due(now=creation_ts + 4 * PERIOD)
            assert len(executor.calls) == 3, "never more than max_runs"
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_until_earlier_than_run_span_stops_at_until(tmp_path):
    """A schedule bounded by ``until`` never runs slot after that bound.

    The shop planner refuses this incoherent promise before payment
    (``max_runs=3`` inside a one-slot deadline is ``schedule_inconsistent`` and
    is recompiled with a fitting count). The directive runtime keeps its own
    contract — an explicit ``until`` is a hard stop — so it is asserted here
    directly through ``create_directive``, without the shop materialization
    check that now rejects the unreachable promise.
    """
    stack = await _stack(tmp_path)
    try:
        creation_ts = ACTIVATION_TS + LAG_SECONDS
        steps = [{"action": "deliver", "text": "до"}]
        trigger = {"kind": "interval", "every": PERIOD,
                   "until": creation_ts + PERIOD}
        # The order itself is a coherent one-slot purchase; the incoherent
        # legacy directive (``max_runs=3`` inside a one-slot ``until``) is
        # created directly below, exactly as an old row would look. The shop
        # no longer authorizes that promise, but the runtime contract still
        # has to honour its own hard ``until``.
        order, grant_id = await stack.order(
            ProductKey.TASK,
            target={"text": "до", "plan": _task_plan(
                steps=steps,
                trigger={"kind": "interval", "every": PERIOD,
                         "until": creation_ts + PERIOD},
                limits={"max_runs": 1})},
            duration=PERIOD)
        created = await md.create_directive(
            stack.db, owner_user_id=order.buyer_user_id,
            chat_id=order.chat_id,
            steps=steps, trigger=trigger, grant_id=grant_id,
            source_text="до", source_kind=md.SOURCE_SHOP_ORDER,
            order_id=order.order_id, limits={"max_runs": 3},
            targets={"kind": "shop_task"},
            idempotency_key="interval-until-early", actor_source="shop",
            now=creation_ts)
        assert created.ok and created.directive is not None
        directive = created.directive
        assert directive.expires_at == creation_ts + PERIOD

        executor = RecordingExecutor()
        _queue, _effects, worker = await _worker_stack(stack)
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="interval-until",
            settlement=worker.settle_directive)
        try:
            await runner.run_due(now=creation_ts + PERIOD)
            assert len(executor.calls) == 1
            final = await md.get_directive(stack.db, directive.directive_id)
            assert final is not None
            assert final.state == md.STATE_COMPLETED
            await runner.run_due(now=creation_ts + 2 * PERIOD)
            assert len(executor.calls) == 1, "never after until"
            # ``until`` is the user's own bound, so this is not a shortfall.
            assert stack.store.get(order.order_id).status \
                is OrderStatus.DELIVERED
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_skipped_requested_run_is_honest_failure_not_delivered(
        tmp_path):
    """A requested run that cannot happen must not settle as clean delivered."""
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    try:
        creation_ts = ACTIVATION_TS + LAG_SECONDS
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "раз"}],
            trigger={"kind": "interval", "every": PERIOD},
            limits={"max_runs": 2},
        )
        order, _grant_id, directive = await _materialize(
            stack, plan=plan, duration=2 * PERIOD, creation_ts=creation_ts)
        assert directive.expires_at == creation_ts + 2 * PERIOD

        executor = RecordingExecutor()
        _queue, _effects, worker = await _worker_stack(stack)
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="interval-shortfall",
            settlement=worker.settle_directive)
        try:
            await runner.run_due(now=creation_ts + PERIOD)
            assert len(executor.calls) == 1
            # The term ends before the second requested run can execute.
            expired = await md.expire_directive(
                stack.db, directive.directive_id, reason="test_term_end",
                now=creation_ts + PERIOD + 1)
            assert expired.ok
            assert md.requested_run_shortfall(expired.directive)

            settled = await worker.settle_task_orders()
            assert order.order_id in settled
            failed = stack.store.get(order.order_id)
            assert failed.status is OrderStatus.FAILED, (
                "1 of 2 requested runs must not be reported as delivered")
            assert failed.financial_state is FinancialState.REFUND_ATTENTION
            assert failed.refund is not None \
                and failed.refund.status == "attention"
            assert await worker.settle_task_orders() == []
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_interval_without_max_runs_keeps_term_unchanged(tmp_path):
    stack = await _stack(tmp_path)
    try:
        creation_ts = ACTIVATION_TS + LAG_SECONDS
        term = ACTIVATION_TS + 3 * PERIOD
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "бесконечно"}],
            trigger={"kind": "interval", "every": PERIOD},
            expires_at=term,
        )
        _order, _grant_id, directive = await _materialize(
            stack, plan=plan, duration=3 * PERIOD, creation_ts=creation_ts)
        assert directive.limits.get("max_runs") is None
        assert directive.expires_at == term, (
            "an interval without a requested count keeps its own bound")
        assert directive.next_due_at == creation_ts + PERIOD
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_non_interval_at_term_is_unchanged(tmp_path):
    stack = await _stack(tmp_path)
    try:
        creation_ts = ACTIVATION_TS + LAG_SECONDS
        at = ACTIVATION_TS + PERIOD
        term = ACTIVATION_TS + 3600
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "один раз"}],
            trigger={"kind": "at", "at": at},
            limits={"max_runs": 1},
            expires_at=term,
        )
        _order, _grant_id, directive = await _materialize(
            stack, plan=plan, duration=3600, creation_ts=creation_ts)
        assert directive.expires_at == term
        assert directive.next_due_at == at
    finally:
        await stack.db.close()
        stack.store.close()
