"""Candidate-bound probe for SHOP-TASK-SHORTFALL-R11.

Runs the real paid order/quote/grant/directive/settlement stack (SQLite temp
dir, recording transport executor) for the two live defect shapes from
``evidence/calendar-704a``:

1. ``first``: the accepted plan promised three 2-minute sends; the scheduler
   comes up after the first slot (``misfire=skip``), the last slot executes and
   the directive ends ``completed`` after one real send.
2. ``False-240``: an explicit ``starts_at`` promise materializes late (+4:00),
   so only two of the three slots remain runnable.

Both must close the order as an honest partial failure with the payment routed
to manual review — not ``delivered`` while the ledger keeps the charge. The
probe prints the actual durable facts so the README can quote them.
"""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from services import managed_directives as md
from tests.support.grant_clock import grant_clock
from tests.test_shop_task_run_shortfall_r11 import (
    BASE,
    FIRST,
    LAST,
    PERIOD,
    RUNS,
    Stack,
    _materialize,
    _paid_stack,
    _promise_plan,
    _runner,
    RecordingExecutor,
)
from tests.test_shop_personality_task_effects import NOW


def _print_order(label: str, stack, order) -> None:
    live = stack.store.get(order.order_id)
    refund = live.refund
    entries = stack.store.entries_for_order(order.order_id)
    print(f"{label}: order={live.order_id} status={live.status.value} "
          f"financial={live.financial_state.value} "
          f"refund={refund.status if refund else None}")
    print(f"{label}: ledger=" + ", ".join(
        f"{entry.kind.value}(requires_refund={entry.requires_refund}, "
        f"refund_state={entry.refund_state})" for entry in entries))


async def _first_shape(tmp: Path) -> None:
    (tmp / "first").mkdir(parents=True, exist_ok=True)
    stack: Stack = await _paid_stack(tmp / "first")
    try:
        order, directive = await _materialize(
            stack, plan=_promise_plan(explicit_start=True, max_runs=False),
            creation_ts=BASE)
        print(f"first: directive={directive.directive_id} "
              f"next_due={directive.next_due_at} promised="
              f"{md.promised_run_count(directive)}")
        executor = RecordingExecutor()
        worker, runner = await _runner(stack, executor)
        try:
            await runner.run_due(now=FIRST + 121)
            print(f"first: after skipped slot state="
                  f"{(await md.get_directive(stack.db, directive.directive_id)).state} "
                  f"sends={len(executor.calls)}")
            await runner.run_due(now=LAST)
            final = await md.get_directive(stack.db, directive.directive_id)
            print(f"first: final state={final.state} "
                  f"completed={md.completed_run_count(final)} "
                  f"promised={md.promised_run_count(final)} "
                  f"shortfall={md.requested_run_shortfall(final)} "
                  f"sends={len(executor.calls)}")
            # A later wake-up must not send late or twice.
            await runner.run_due(now=LAST + PERIOD)
            print(f"first: after late wake-up sends={len(executor.calls)}")
        finally:
            worker.close()
        _print_order("first", stack, order)
    finally:
        await stack.aclose()


async def _late_shape(tmp: Path) -> None:
    (tmp / "late").mkdir(parents=True, exist_ok=True)
    stack: Stack = await _paid_stack(tmp / "late")
    try:
        order, directive = await _materialize(
            stack, plan=_promise_plan(explicit_start=True, max_runs=False),
            creation_ts=BASE + 2 * PERIOD)
        print(f"late: directive={directive.directive_id} "
              f"next_due={directive.next_due_at} promised="
              f"{md.promised_run_count(directive)}")
        executor = RecordingExecutor()
        worker, runner = await _runner(stack, executor)
        try:
            await runner.run_due(now=BASE + 2 * PERIOD)
            await runner.run_due(now=LAST)
            final = await md.get_directive(stack.db, directive.directive_id)
            print(f"late: final state={final.state} "
                  f"completed={md.completed_run_count(final)} "
                  f"promised={md.promised_run_count(final)} "
                  f"shortfall={md.requested_run_shortfall(final)} "
                  f"sends={len(executor.calls)}")
        finally:
            worker.close()
        _print_order("late", stack, order)
    finally:
        await stack.aclose()


async def main() -> None:
    print(f"candidate base={RUNS} slots, period={PERIOD}s, "
          f"until=+{LAST - BASE}s")
    with grant_clock(NOW):
        with tempfile.TemporaryDirectory(prefix="r11-probe-") as raw:
            root = Path(raw)
            await _first_shape(root)
            await _late_shape(root)


if __name__ == "__main__":
    asyncio.run(main())
