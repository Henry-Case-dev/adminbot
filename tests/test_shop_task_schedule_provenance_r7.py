"""SHOP-AGENTIC-EXECUTION-01 r7 — explicit-vs-derived deadline provenance.

Independent r6 review blocking finding: ``_reconcile_materialized_schedule``
inferred "derived deadline" from the numeric equality
``trigger.until == last preview slot``. A user explicitly stating that exact
instant was then silently extended, violating "an explicit user deadline is
never prolonged". It also returned an unreachable schedule unchanged when
``starts_at`` was absent, even though the runtime anchors that grid at
directive creation and would deliver fewer than the accepted ``max_runs``.

The corrected contract is structural, not coincidental:

* ``trigger.until`` present -> the user explicitly supplied that deadline
  (the planner guidance emits ``until`` only in that case; a count-only
  "N раз" plan carries ``limits.max_runs`` and omits ``until``). It is never
  extended; if the actual materialization instant leaves fewer than
  ``max_runs`` slots inside it, the effect fails honestly
  (``task_schedule_unreachable`` -> existing settlement refund).
* ``trigger.until`` absent -> the horizon is the requested count. The runtime
  anchors at creation (or explicit ``starts_at``) and delivers exactly
  ``max_runs``; delayed materialization cannot truncate it.

Coverage: explicit-until control, paired derived/no-until count, and
``starts_at is None`` delayed materialization for interval and calendar N3/N4.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
import pytest_asyncio

from services import managed_directives as md
from services import schedule_calendar
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectFailed
from services.shop_orders import OrderStatus
from services.shop_task_effect import SCHEDULE_STALE, TaskEffect
from services.shop_task_plan import (
    materialized_schedule_problem,
    validate_plan,
)
from tests.support.grant_clock import grant_clock
from tests.test_shop_personality_task_effects import (
    NOW,
    RecordingExecutor,
    Stack,
    _directive_id,
    _task_plan,
    _worker_stack,
)

PERIOD = 60
ACTIVATION_TS = int(NOW.timestamp())


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    with grant_clock(NOW):
        yield


def _moment(ts: int) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc)


async def _materialize(stack, *, plan, duration, creation_ts):
    order, grant_id = await stack.order(
        ProductKey.TASK,
        target={"text": "напоминание", "plan": plan},
        duration=duration,
    )
    effect = TaskEffect(db=stack.db, now_fn=lambda: _moment(creation_ts))
    ref = await effect.handler(
        order, grant_id=grant_id, job_id="job", action_key="act")
    directive = await md.get_directive(stack.db, _directive_id(ref))
    assert directive is not None
    return order, grant_id, directive


def _calendar_trigger(*, now: int) -> dict:
    day = datetime.fromtimestamp(int(now), tz=timezone.utc).date()
    return {"kind": "calendar", "freq": "daily", "tz": "UTC",
            "at": "12:00", "anchor_date": day.isoformat(),
            "misfire": "skip"}


def _calendar_slots(trigger: dict, *, now: int, count: int = 3) -> list[int]:
    slots: list[int] = []
    slot = schedule_calendar.first_occurrence(trigger, not_before=int(now))
    while slot is not None and len(slots) < count:
        slots.append(int(slot))
        slot = schedule_calendar.next_occurrence(trigger, int(slot))
    assert len(slots) == count
    return slots


def _validated(plan: dict):
    import json
    return validate_plan(
        json.dumps(plan), allowed_tools=set(), now=ACTIVATION_TS,
        timezone="UTC")


async def _run_three(runner, stack, directive_id):
    for _ in range(3):
        due = (await md.get_directive(stack.db, directive_id)).next_due_at
        assert due is not None
        await runner.run_due(now=due)


@pytest_asyncio.fixture
async def stack(tmp_path):
    instance = await Stack(tmp_path).init()
    try:
        yield instance
    finally:
        await instance.db.close()
        instance.store.close()


# ── structural provenance unit contract ───────────────────────────────────
def test_explicit_until_at_the_preview_last_slot_is_not_treated_as_derived():
    starts = ACTIVATION_TS + 120
    trigger = {"kind": "interval", "every": 120, "until": starts + 240,
               "misfire": "skip"}
    # The r6 equality: this explicit bound happens to equal the third slot.
    assert schedule_calendar.first_interval_slot(
        trigger, not_before=starts, anchor=starts) == starts
    # After one slot is consumed, an explicit deadline is preserved, not moved.
    assert materialized_schedule_problem(
        trigger, {"max_runs": 3}, starts, now=starts + 120) == SCHEDULE_STALE


def test_plan_validation_accepts_the_explicit_deadline_that_later_goes_stale():
    starts = ACTIVATION_TS + 120
    plan = {
        "steps": [{"action": "deliver", "text": "ТИК"}],
        "trigger": {"kind": "interval", "every": 120, "until": starts + 240,
                    "misfire": "skip"},
        "limits": {"max_runs": 3},
        "starts_at": starts,
        "targets": {},
    }
    validated = _validated(plan)
    assert validated.ok, validated.detail
    # Coherent when confirmed, but a delay past the first slot leaves two
    # runs inside the user's own deadline: materialization must fail honestly.
    assert materialized_schedule_problem(
        validated.plan["trigger"], validated.plan["limits"], starts,
        now=starts + 120) == SCHEDULE_STALE


def test_count_only_plan_has_no_deadline_to_reconcile():
    # No trigger.until: the requested count is the horizon at any anchor.
    assert materialized_schedule_problem(
        {"kind": "interval", "every": 120}, {"max_runs": 3}, None,
        now=ACTIVATION_TS + 5000) == ""
    assert materialized_schedule_problem(
        {"kind": "interval", "every": 120}, {"max_runs": 3},
        ACTIVATION_TS + 120, now=ACTIVATION_TS + 5000) == ""


def test_calendar_explicit_until_counts_from_the_creation_instant():
    trigger = _calendar_trigger(now=ACTIVATION_TS)
    _first, second, third = _calendar_slots(trigger, now=ACTIVATION_TS)
    # Two occurrences fit in this deadline, not the accepted three.
    trigger["until"] = second
    assert materialized_schedule_problem(
        trigger, {"max_runs": 3}, None, now=ACTIVATION_TS) == SCHEDULE_STALE
    # Three occurrences fit: unchanged, and the deadline is preserved as-is.
    trigger["until"] = third
    assert materialized_schedule_problem(
        trigger, {"max_runs": 3}, None, now=ACTIVATION_TS) == ""
    assert trigger["until"] == third


def test_at_and_event_have_no_grid_reconciliation():
    for trigger in ({"kind": "at", "at": ACTIVATION_TS + 60},
                    {"kind": "event", "event": "message"}):
        assert materialized_schedule_problem(
            trigger, {"max_runs": 3}, None, now=ACTIVATION_TS) == ""


# ── N4: explicit deadline + promised three deliveries (control) ───────────
@pytest.mark.asyncio
async def test_explicit_deadline_control_delivers_three_after_delay(stack):
    starts = ACTIVATION_TS + PERIOD
    # Explicit deadline still leaves three grid slots after the first one is
    # consumed by a full interval of materialization delay.
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": PERIOD,
                 "until": starts + 3 * PERIOD, "misfire": "skip"},
        limits={"max_runs": 3},
    )
    plan["starts_at"] = starts
    order, _grant_id, directive = await _materialize(
        stack, plan=plan, duration=3600, creation_ts=starts + PERIOD)

    assert directive.trigger.get("until") == starts + 3 * PERIOD
    executor = RecordingExecutor()
    _queue, _effects, worker = await _worker_stack(stack)
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="r7-explicit",
        settlement=worker.settle_directive)
    try:
        await _run_three(runner, stack, directive.directive_id)
        assert len(executor.calls) == 3
        final = await md.get_directive(stack.db, directive.directive_id)
        assert final is not None and final.state == md.STATE_COMPLETED
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        worker.close()


# ── N4: explicit deadline that the delay makes unreachable ────────────────
@pytest.mark.asyncio
async def test_interval_explicit_deadline_without_starts_at_fails_honestly(
        stack):
    # No starts_at: the runtime anchors at directive creation. The deadline
    # fits all three slots at the quote instant, but the one-second
    # materialization delay moves the anchor and leaves only two; the effect
    # must still fail honestly (the earlier pre-payment guard is exercised by
    # the r12 contract tests).
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": PERIOD,
                 "until": ACTIVATION_TS + 3 * PERIOD, "misfire": "skip"},
        limits={"max_runs": 3},
    )
    with pytest.raises(ShopEffectFailed) as raised:
        await _materialize(
            stack, plan=plan, duration=3600, creation_ts=ACTIVATION_TS + 1)
    assert raised.value.reason_code == SCHEDULE_STALE


@pytest.mark.asyncio
async def test_calendar_explicit_deadline_without_starts_at_fails_honestly(
        stack):
    trigger = _calendar_trigger(now=ACTIVATION_TS)
    first, second, third = _calendar_slots(trigger, now=ACTIVATION_TS)
    # All three slots fit at the quote instant; materializing after the first
    # calendar occurrence skips it, leaving two inside the deadline.
    trigger["until"] = third
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger=trigger, limits={"max_runs": 3},
        expires_at=third + 3600,
    )
    with pytest.raises(ShopEffectFailed) as raised:
        await _materialize(
            stack, plan=plan, duration=7 * 86400,
            creation_ts=first + 1)
    assert raised.value.reason_code == SCHEDULE_STALE


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['calendar', 'interval'])
async def test_three_inclusive_slots_after_runner_restart(stack, kind):
    if kind == 'calendar':
        trigger = _calendar_trigger(now=ACTIVATION_TS)
        first = NOW.replace(hour=12, minute=0, second=0, microsecond=0).timestamp()
        slots = [int(first) + (i + (first < ACTIVATION_TS)) * 86400 for i in range(3)]
    else:
        trigger = {'kind': 'interval', 'every': 120}
        slots = [ACTIVATION_TS + offset for offset in (120, 240, 360)]
    trigger['until'] = slots[-1]
    plan = _task_plan(steps=[{'action': 'deliver', 'text': 'Обед'}],
                      trigger=trigger, limits={'max_runs': 3})
    order, _, directive = await _materialize(
        stack, plan=plan, duration=0, creation_ts=ACTIVATION_TS)
    assert directive.expires_at == slots[-1]
    executor = RecordingExecutor()
    for index, due in enumerate(slots):
        current = await md.get_directive(stack.db, directive.directive_id)
        assert current.next_due_at == due
        runner = md.DirectiveRunner(stack.db, executor=executor, worker_id=f'run-{index}')
        with grant_clock(due):
            await runner.run_due(now=due)
        assert [step['text'] for step, _ in executor.calls] == ['Обед'] * (index + 1)
    await runner.run_due(now=slots[-1] + 1)
    assert len(executor.calls) == 3
    final = await md.get_directive(stack.db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED and final.next_due_at is None
    _, _, worker = await _worker_stack(stack)
    try:
        assert await worker.settle_task_orders() == [order.order_id]
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
        assert not await worker.settle_task_orders()
    finally:
        worker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('explicit', [False, True])
async def test_single_interval_slot_at_inclusive_end(stack, explicit):
    end = ACTIVATION_TS + 180
    plan = _validated({
        "steps": [{"action": "deliver", "text": "Финиш"}],
        **({"starts_at": end, "expires_at": end} if explicit else {}),
        "trigger": {"kind": "interval", "every": 180, "until": end},
        "limits": {"max_runs": 1}})
    assert plan.ok
    _, _, directive = await _materialize(
        stack, plan=plan.plan, duration=3600, creation_ts=end)
    assert directive.next_due_at == directive.expires_at == end
    executor = RecordingExecutor()
    runner = md.DirectiveRunner(stack.db, executor=executor)
    await runner.run_due(now=end)
    assert len(executor.calls) == 1


@pytest.mark.asyncio
async def test_retry_after_deadline_does_not_send(stack):
    end = ACTIVATION_TS + 360
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": 120, "until": end},
        limits={"max_runs": 1}, expires_at=end + 3600)
    plan["starts_at"] = end - 120
    await _materialize(stack, plan=plan, duration=3600, creation_ts=end - 121)
    clock = [end - 120]
    attempts = []

    class DelayedSender:
        def with_live_gate(self, gate):
            async def retry(chat_id, text, reply_to):
                attempts.append("waiting")
                clock[0] = end + 1
                await gate.assert_live()
                attempts.append("sent")
                return 11
            return retry

    runner = md.DirectiveRunner(stack.db, executor=md.build_tool_executor(
        None, None, sender=DelayedSender(), db=stack.db, now_fn=lambda: clock[0]))
    await runner.run_due(now=clock[0])
    assert attempts == ["waiting"]


@pytest.mark.asyncio
async def test_late_runner_cannot_send_past_explicit_deadline(stack):
    end = ACTIVATION_TS + 360
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": 120, "until": end},
        limits={"max_runs": 3}, expires_at=end + 3600)
    plan["starts_at"] = end - 240
    order, _, directive = await _materialize(
        stack, plan=plan, duration=3600, creation_ts=end - 241)
    executor = RecordingExecutor()
    runner = md.DirectiveRunner(stack.db, executor=executor)
    for tick in (end - 240, end - 120, end + 1):
        await runner.run_due(now=tick)
    assert len(executor.calls) == 2
    final = await md.get_directive(stack.db, directive.directive_id)
    assert final.state == md.STATE_EXPIRED
    assert stack.store.get(order.order_id).status is not OrderStatus.DELIVERED


@pytest.mark.asyncio
async def test_missed_first_slot_fails_before_directive(stack):
    # Independent r5 evidence (n3-late-payment-reply): starts_at + until +
    # max_runs=3, materialized after missing the first slot used to deliver
    # two, complete the directive and settle the order as delivered.
    starts = ACTIVATION_TS + 120
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": 120,
                 "until": starts + 240, "misfire": "skip"},
        limits={"max_runs": 3}, expires_at=starts + 240,
    )
    plan["starts_at"] = starts
    order, grant_id = await stack.order(
        ProductKey.TASK,
        target={"text": "напоминание", "plan": plan},
        duration=3600,
    )
    effect = TaskEffect(db=stack.db, now_fn=lambda: _moment(starts + 120))
    with pytest.raises(ShopEffectFailed) as raised:
        await effect.handler(
            order, grant_id=grant_id, job_id="job", action_key="act")
    assert raised.value.reason_code == SCHEDULE_STALE
    # Nothing was materialized, so no directive can complete/deliver falsely.
    assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING
    cursor = await stack.db.db.execute(
        "SELECT COUNT(*) AS c FROM action_directives")
    row = await cursor.fetchone()
    assert int(row["c"] if row is not None else 0) == 0


# ── N3: derived/no-until count materializes without starts_at ────────────
@pytest.mark.asyncio
async def test_calendar_count_only_materializes_three_without_starts_at(stack):
    trigger = _calendar_trigger(now=ACTIVATION_TS)
    _first, _second, third = _calendar_slots(trigger, now=ACTIVATION_TS)
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger=trigger, limits={"max_runs": 3},
        expires_at=third + 3600,
    )
    order, _grant_id, directive = await _materialize(
        stack, plan=plan, duration=7 * 86400,
        creation_ts=ACTIVATION_TS)
    assert directive.starts_at is None
    assert "until" not in directive.trigger

    executor = RecordingExecutor()
    _queue, _effects, worker = await _worker_stack(stack)
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="r7-calendar",
        settlement=worker.settle_directive)
    try:
        await _run_three(runner, stack, directive.directive_id)
        assert len(executor.calls) == 3
        final = await md.get_directive(stack.db, directive.directive_id)
        assert final is not None and final.state == md.STATE_COMPLETED
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        worker.close()
