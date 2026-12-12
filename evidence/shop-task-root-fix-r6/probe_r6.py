"""R6 RED/GREEN probe: R5-F1 event preview, R5-F2 long grid, R4-F3 delay.

Runs against a candidate's product modules. On the r5 candidate it shows the
defects; on the r6 candidate it shows the fixes. Prints one JSON object.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from services import schedule_calendar
from services import shop_task_plan as P
from services.shop_task_effect import preview as task_preview

T = 1_800_000_000


def _event_preview():
    order = SimpleNamespace(
        quote=SimpleNamespace(duration_seconds=600, actual_price_xtr=0,
                              frozen_at=T, terms={}),
        target={"text": "собираться"})
    plan = {"steps": [{"action": "deliver", "text": "совет"}],
            "trigger": {"kind": "event", "event": "message", "user_id": 7001},
            "limits": {"max_runs": 3}, "expires_at": T + 600, "targets": {},
            "preview": {"end": "через 10 минут"}}
    view = task_preview(order, plan)
    return {
        "end_condition": view["end_condition"],
        "estimate": view.get("estimate", ""),
        "has_zero": "0 запуск" in (view["end_condition"]
                                   + " " + str(view.get("estimate", ""))),
    }


def _long_grid():
    calls = {"n": 0}
    cap = 1000

    class _Stop(Exception):
        pass

    original = schedule_calendar.next_interval_slot

    def counting(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] > cap:
            raise _Stop()
        return original(*args, **kwargs)

    schedule_calendar.next_interval_slot = counting
    exceeded = False
    problem = None
    t0 = time.time()
    try:
        trigger = {"kind": "interval", "every": 1,
                   "until": T + 365 * 86400, "misfire": "skip"}
        problem = P._schedule_volume_problem(
            trigger, {"max_runs": 3}, starts_at=T + 1, now=T)
    except _Stop:
        exceeded = True
    finally:
        schedule_calendar.next_interval_slot = original
    elapsed = time.time() - t0
    return {"calls": calls["n"], "capped": exceeded,
            "elapsed_s": round(elapsed, 4), "problem": problem}


async def _delayed():
    from tests.support.grant_clock import grant_clock
    from tests.test_shop_personality_task_effects import (
        NOW, Stack, _task_plan, _worker_stack, _directive_id,
        RecordingExecutor,
    )
    from services import managed_directives as md
    from services.shop_task_effect import TaskEffect
    from services.shop_catalog import ProductKey

    activation = int(NOW.timestamp())
    starts = activation + 60
    from pathlib import Path
    with grant_clock(NOW):
        stack = await Stack(Path("/tmp/r6-probe-work")).init()
        try:
            plan = _task_plan(
                steps=[{"action": "deliver", "text": "ТИК"}],
                trigger={"kind": "interval", "every": 60,
                         "until": starts + 120, "misfire": "skip"},
                limits={"max_runs": 3})
            plan["starts_at"] = starts
            order, grant = await stack.order(
                ProductKey.TASK, target={"text": "x", "plan": plan},
                duration=180)
            creation = starts + 1
            effect = TaskEffect(
                db=stack.db,
                now_fn=lambda: datetime.fromtimestamp(creation, tz=timezone.utc))
            ref = await effect.handler(
                order, grant_id=grant, job_id="j", action_key="a")
            directive = await md.get_directive(stack.db, _directive_id(ref))
            executor = RecordingExecutor()
            _q, _e, worker = await _worker_stack(stack)
            runner = md.DirectiveRunner(
                stack.db, executor=executor, worker_id="r6-probe",
                settlement=worker.settle_directive)
            try:
                for _ in range(4):
                    current = await md.get_directive(
                        stack.db, directive.directive_id)
                    if current is None or current.next_due_at is None:
                        break
                    await runner.run_due(now=current.next_due_at)
                final = await md.get_directive(stack.db, directive.directive_id)
                return {
                    "runs": len(executor.calls),
                    "directive_state": final.state if final else None,
                    "starts_at": directive.starts_at,
                    "expires_at": directive.expires_at,
                    "order_status": stack.store.get(order.order_id).status.value,
                }
            finally:
                worker.close()
        finally:
            await stack.db.close()
            stack.store.close()


def main():
    result = {"event_preview": _event_preview(), "long_grid": _long_grid()}
    try:
        result["delayed"] = asyncio.run(_delayed())
    except Exception as exc:      # noqa: BLE001 — report the exact class
        result["delayed"] = {"error": type(exc).__name__,
                             "detail": str(exc)[:200]}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
