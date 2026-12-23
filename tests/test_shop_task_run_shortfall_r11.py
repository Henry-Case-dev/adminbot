"""A paid task is fulfilled by its whole promised grid, not by one run (R11).

Live defect SHOP-TASK-SHORTFALL-R11 (evidence ``calendar-704a``): a purchased
"every 2 minutes, until the 6th minute" task promised three sends.  The
scheduler came up after the first slot, ``misfire=skip`` dropped it, the last
slot ran and the directive ended ``completed`` with ``run_count=1`` — yet the
order was settled ``delivered`` while the 50 XTR ledger charge stayed.  The
old guard (``requested_run_shortfall``) only looked at ``expired``/``failed``
plus an explicit ``max_runs``, so ``completed`` and deadline-only schedules
slipped through.

Contract under test, through the real order/quote/grant/directive/settlement
path with a recording transport executor:

* the promise is the canonical runtime grid of the accepted plan, anchored at
  an explicit ``starts_at`` or the durable creation (payment) instant;
* a terminal directive (``completed``/``expired``/``failed``) that executed
  fewer occurrences than that grid is a shortfall: the order fails honestly
  with ``refund_attention`` (a performed action never auto-refunds) and the
  buyer notice names the real money state;
* a fully executed grid stays ``delivered``; a deliberate stop/cancel is not a
  shortfall; an open-ended or time-boxed estimate has no promised count;
* no late or duplicate send appears after the term.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
import pytest

from services import managed_directives as md
from services.shop_catalog import ProductKey
from services.shop_execution import REASON_TASK_RUNS_INCOMPLETE
from services.shop_orders import FinancialState, OrderStatus
from services.shop_panel import task_failure_notice_text
from services.shop_task_effect import TaskEffect
from services.stars_payments import LedgerKind
from tests.support.grant_clock import grant_clock
from tests.test_shop_personality_task_effects import (
    NOW,
    RecordingExecutor,
    Stack,
    _directive_id,
    _worker_stack,
    settings_values,
)

BASE = int(NOW.timestamp())
PERIOD = 120
LAST = BASE + 3 * PERIOD
FIRST = BASE + PERIOD
RUNS = 3


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    with grant_clock(NOW):
        yield


def _moment(ts: int) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc)


async def _paid_stack(tmp_path):
    return await Stack(tmp_path, values=settings_values(task=100)).init()


def _promise_plan(*, explicit_start: bool, max_runs: bool) -> dict:
    """The accepted plan from the live reproducer (2-minute grid, 3 slots)."""
    trigger = {"kind": "interval", "every": PERIOD, "until": LAST,
               "misfire": "skip"}
    plan = {"steps": [{"action": "deliver", "text": "Сверь показания"}],
            "trigger": trigger}
    if explicit_start:
        plan["starts_at"] = FIRST
    if max_runs:
        plan["limits"] = {"max_runs": RUNS}
    return plan


async def _materialize(stack, *, plan: dict, creation_ts: int):
    """Real paid order/quote/grant, then the directive at ``creation_ts``."""
    order, grant_id = await stack.order(
        ProductKey.TASK,
        target={"text": "напоминание", "plan": plan},
        duration=3 * PERIOD,
    )
    effect = TaskEffect(db=stack.db, now_fn=lambda: _moment(creation_ts))
    ref = await effect.handler(
        order, grant_id=grant_id, job_id="job", action_key="act")
    directive = await md.get_directive(stack.db, _directive_id(ref))
    assert directive is not None
    return order, directive


async def _runner(stack, executor, *, notifier=None):
    _queue, _effects, worker = await _worker_stack(stack)
    if notifier is not None:
        worker._notifier = notifier
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="r11-shortfall",
        settlement=worker.settle_directive)
    return worker, runner


class _Notices:
    def __init__(self):
        self.calls = []

    async def __call__(self, order, *, reason, attention):
        self.calls.append((order.order_id, str(reason), bool(attention)))


@pytest.mark.asyncio
@pytest.mark.parametrize("max_runs", [True, False],
                         ids=["max_runs", "until_only"])
async def test_missed_first_slot_is_an_honest_shortfall(tmp_path, max_runs):
    """1 of 3 sends must not settle ``delivered`` (live ``first`` shape)."""
    stack = await _paid_stack(tmp_path)
    try:
        plan = _promise_plan(explicit_start=True, max_runs=max_runs)
        order, directive = await _materialize(
            stack, plan=plan, creation_ts=BASE)
        assert directive.next_due_at == FIRST, (
            "the accepted explicit start is the first promised slot")

        executor = RecordingExecutor()
        notices = _Notices()
        worker, runner = await _runner(stack, executor, notifier=notices)
        try:
            # Scheduler comes up after the first slot: skip keeps the promise
            # intact (next future slot), it must not consume a paid run.
            await runner.run_due(now=FIRST + 121)
            assert executor.calls == []
            live = await md.get_directive(stack.db, directive.directive_id)
            assert live.state == md.STATE_ACTIVE
            assert stack.store.get(order.order_id).status \
                is OrderStatus.EXECUTING

            # Last slot executes; the grid then ends.
            await runner.run_due(now=LAST)
            assert len(executor.calls) == 1
            final = await md.get_directive(stack.db, directive.directive_id)
            assert final.state == md.STATE_COMPLETED
            assert md.completed_run_count(final) == 1
            assert md.promised_run_count(final) == RUNS
            assert md.requested_run_shortfall(final) is True

            failed = stack.store.get(order.order_id)
            assert failed.status is OrderStatus.FAILED
            assert failed.financial_state is FinancialState.REFUND_ATTENTION
            assert failed.refund is not None
            assert failed.refund.status == "attention"
            assert notices.calls and notices.calls[-1] == (
                order.order_id, REASON_TASK_RUNS_INCOMPLETE, True)

            # No late/duplicate send and no second money movement.
            await runner.run_due(now=LAST + PERIOD)
            await runner.run_due(now=LAST + 5 * PERIOD)
            assert len(executor.calls) == 1
            entries = stack.store.entries_for_order(order.order_id)
            kinds = [entry.kind.value for entry in entries]
            assert kinds.count(LedgerKind.PAYMENT_CREDIT.value) == 1
            assert not [entry for entry in entries if entry.requires_refund]
            assert any(entry.kind is LedgerKind.REFUND_ATTENTION
                       and entry.refund_state == "attention"
                       for entry in entries)
            assert await worker.settle_task_orders() == []
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_delayed_materialization_cannot_drop_a_promised_slot(tmp_path):
    """A late payment cannot silently shrink an explicit 3-slot promise.

    The plan was accepted with ``starts_at=+2:00`` and a deadline at +6:00.
    It materializes at +4:00, so the first slot is already gone: two sends
    are a shortfall, not a complete task.
    """
    stack = await _paid_stack(tmp_path)
    try:
        plan = _promise_plan(explicit_start=True, max_runs=False)
        order, directive = await _materialize(
            stack, plan=plan, creation_ts=BASE + 2 * PERIOD)
        assert directive.next_due_at == BASE + 2 * PERIOD
        assert md.promised_run_count(directive) == RUNS

        executor = RecordingExecutor()
        worker, runner = await _runner(stack, executor)
        try:
            await runner.run_due(now=BASE + 2 * PERIOD)
            await runner.run_due(now=LAST)
            assert len(executor.calls) == 2
            final = await md.get_directive(stack.db, directive.directive_id)
            assert final.state == md.STATE_COMPLETED
            assert md.completed_run_count(final) == 2
            assert stack.store.get(order.order_id).status \
                is OrderStatus.FAILED
            assert stack.store.get(order.order_id).financial_state \
                is FinancialState.REFUND_ATTENTION
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit_start, max_runs", [
    (True, True), (True, False), (False, True), (False, False)],
    ids=["start+count", "start+deadline", "count", "deadline"])
async def test_complete_grid_stays_delivered(tmp_path, explicit_start,
                                             max_runs):
    """Every promised occurrence really sent → clean delivery, no refund."""
    stack = await _paid_stack(tmp_path)
    try:
        plan = _promise_plan(explicit_start=explicit_start,
                             max_runs=max_runs)
        order, directive = await _materialize(
            stack, plan=plan, creation_ts=BASE)
        executor = RecordingExecutor()
        notices = _Notices()
        worker, runner = await _runner(stack, executor, notifier=notices)
        try:
            for slot in (FIRST, BASE + 2 * PERIOD, LAST):
                await runner.run_due(now=slot)
            assert len(executor.calls) == RUNS
            final = await md.get_directive(stack.db, directive.directive_id)
            assert md.requested_run_shortfall(final) is False
            delivered = stack.store.get(order.order_id)
            assert delivered.status is OrderStatus.DELIVERED
            assert delivered.financial_state is FinancialState.STARS_PAID
            assert notices.calls == []
            entries = stack.store.entries_for_order(order.order_id)
            assert not [entry for entry in entries if entry.requires_refund]
            assert not [entry for entry in entries
                        if entry.kind is LedgerKind.REFUND_ATTENTION]
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_deliberate_stop_is_not_a_shortfall(tmp_path):
    """The buyer stopping after a real run is a choice, not a missed promise."""
    stack = await _paid_stack(tmp_path)
    try:
        plan = _promise_plan(explicit_start=True, max_runs=True)
        order, directive = await _materialize(
            stack, plan=plan, creation_ts=BASE)
        executor = RecordingExecutor()
        worker, runner = await _runner(stack, executor)
        try:
            await runner.run_due(now=FIRST)
            assert len(executor.calls) == 1
            stopped = await md.cancel_directive(
                stack.db, directive.directive_id, reason="buyer_stop",
                actor_user_id=order.buyer_user_id, actor_source="buyer",
                now=FIRST + 1)
            assert stopped.ok
            final = await md.get_directive(stack.db, directive.directive_id)
            assert final.state == md.STATE_CANCELLED
            assert md.promised_run_count(final) == RUNS
            assert md.requested_run_shortfall(final) is False
            # The settlement observer is what turns a terminal directive into
            # the order outcome; run it on the stopped row directly.
            settled = await worker.settle_directive(final)
            assert settled == "delivered"
            delivered = stack.store.get(order.order_id)
            assert delivered.status is OrderStatus.DELIVERED
            assert delivered.financial_state is FinancialState.STARS_PAID
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_delayed_payment_reduces_the_promise_instead_of_shortfalling(
        tmp_path):
    """Without ``starts_at`` the grid is anchored at payment (estimate case).

    This is the until-only *deadline* plan (no ``limits.max_runs``): the card
    shows the user's deadline, not an exact "3 раза" promise, and the count is
    honestly derived from the payment instant.  An exact ``max_runs=3`` plan
    is a different contract: it either carries ``starts_at``, is refused
    before payment when the deadline cannot fit three slots, or fails closed
    at materialization (tests in ``test_shop_task_preview_truth_60235``).
    """
    stack = await _paid_stack(tmp_path)
    try:
        plan = _promise_plan(explicit_start=False, max_runs=False)
        assert "max_runs" not in plan
        creation = BASE + PERIOD + PERIOD  # paid only by +4:00
        order, directive = await _materialize(
            stack, plan=plan, creation_ts=creation)
        assert md.promised_run_count(directive) == 1, (
            "a later payment anchors the grid later, so it promises fewer "
            "runs — that is the labelled estimate, not a shortfall")
        executor = RecordingExecutor()
        worker, runner = await _runner(stack, executor)
        try:
            await runner.run_due(now=creation + PERIOD)
            assert len(executor.calls) == 1
            final = await md.get_directive(stack.db, directive.directive_id)
            assert final.state == md.STATE_COMPLETED
            assert md.requested_run_shortfall(final) is False
            assert stack.store.get(order.order_id).status \
                is OrderStatus.DELIVERED
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


def _directive(trigger, *, limits=None, state=md.STATE_COMPLETED,
               starts_at=None, created_at=BASE, runs=1, expires_at=None):
    return SimpleNamespace(
        trigger=trigger, limits=dict(limits or {}),
        _limits={**dict(limits or {}), "_runs_completed": runs},
        state=state, starts_at=starts_at, created_at=created_at,
        expires_at=expires_at)


def test_open_ended_time_boxed_and_one_off_have_no_promised_count():
    """Only a finite grid is a promise; estimates and one-offs never are."""
    open_ended = _directive(
        {"kind": "interval", "every": PERIOD, "misfire": "skip"})
    assert md.promised_run_count(open_ended) is None
    assert md.requested_run_shortfall(open_ended) is False

    one_off = _directive({"kind": "at", "at": BASE + PERIOD})
    assert md.promised_run_count(one_off) is None
    assert md.requested_run_shortfall(one_off) is False

    on_event = _directive({"kind": "event", "event": "message"})
    assert md.promised_run_count(on_event) is None
    assert md.requested_run_shortfall(on_event) is False

    # A term-only (tariff) plan is presented as an estimate, so a term that
    # ends without new runs is not a broken count promise.
    time_boxed = _directive(
        {"kind": "interval", "every": PERIOD, "misfire": "skip"},
        expires_at=BASE + PERIOD)
    assert md.promised_run_count(time_boxed) is None
    assert md.requested_run_shortfall(time_boxed) is False


def test_calendar_grid_with_deadline_is_a_promise():
    """A calendar task with an explicit deadline promises the same grid."""
    created = int(datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc).timestamp())
    daily = {"kind": "calendar", "freq": "daily", "tz": "UTC",
             "at": "09:00", "anchor_date": "2026-01-05",
             "until": int(datetime(2026, 1, 7, 10, 0,
                                   tzinfo=timezone.utc).timestamp())}
    # 09:00 on Jan 6 and Jan 7 fall inside the deadline (Jan 5 10:00 start).
    directive = _directive(daily, created_at=created, runs=1)
    assert md.promised_run_count(directive) == 2
    assert md.requested_run_shortfall(directive) is True

    complete = _directive(daily, created_at=created, runs=2)
    assert md.requested_run_shortfall(complete) is False


def test_failure_notice_names_the_real_money_state():
    """The buyer text never promises a refund that was not actually queued."""
    unpaid = task_failure_notice_text(paid=False, attention=False)
    assert "не выполнено" in unpaid
    assert "звёзды не списаны" not in unpaid.lower()

    attention = task_failure_notice_text(
        paid=True, attention=True, partial=True)
    assert "выполнено не полностью" in attention
    assert "проверяется" in attention and "/paysupport" in attention
    assert "возврат звёзд оформляется" not in attention

    refund = task_failure_notice_text(paid=True, attention=False)
    assert "возврат звёзд оформляется" in refund.lower()
    assert "/paysupport" not in refund
