"""SHOP-AGENTIC-EXECUTION-01 r6 — R5-F1, R5-F2, R4-F3 delayed confirmation.

Root fixes atop the r5 candidate ``28465d110`` (independent r5 review
``evidence/shop-task-r5-review-inputs/REVIEW-r5.md``):

* **R5-F1** — the effect preview ran the calendar counter for an ``event``
  trigger, which returned 0, storing ``Не более 0 запусков (срок)``. An event
  task's volume is its requested ``max_runs`` (each matching event is one run),
  not a calendar grid.
* **R5-F2** — the plan validator called the counter without ``max_runs`` and
  walked the whole grid to ``until`` (≈31.5M steps for 1 s × 365 days × N=3).
  Reachability must be proven in at most ``max_runs`` steps.
* **R4-F3 (delayed confirmation)** — a plan coherent at preview
  (``starts_at``/``every``/``until``/``max_runs``) could lose a slot when
  confirmation/payment/materialization happened after the first slot, then
  complete and settle as delivered. The accepted run count must be preserved
  (re-anchor a derived deadline) or the effect must fail honestly (an explicit
  deadline is never extended), never a false delivered.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services import managed_directives as md
from services import schedule_calendar
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectFailed
from services.shop_orders import OrderStatus
from services.shop_task_effect import (
    SCHEDULE_STALE,
    TaskEffect,
    _reconcile_materialized_schedule,
    preview as task_preview,
)
from services.shop_task_plan import (
    _schedule_volume_problem,
    count_scheduled_runs,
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

CHAT = -1001234567890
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
        target={"text": "каждую минуту", "plan": plan},
        duration=duration,
    )
    effect = TaskEffect(db=stack.db, now_fn=lambda: _moment(creation_ts))
    ref = await effect.handler(
        order, grant_id=grant_id, job_id="job", action_key="act")
    directive = await md.get_directive(stack.db, _directive_id(ref))
    assert directive is not None
    return order, grant_id, directive


def _event_order():
    from types import SimpleNamespace
    return SimpleNamespace(
        quote=SimpleNamespace(duration_seconds=600, actual_price_xtr=0,
                              frozen_at=ACTIVATION_TS, terms={}),
        target={"text": "собираться"})


# ── R5-F1: event preview uses the event contract, not the calendar ─────────
def test_event_preview_shows_requested_runs_not_zero():
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "совет"}],
        trigger={"kind": "event", "event": "message", "user_id": 7001},
        limits={"max_runs": 3},
        expires_at=ACTIVATION_TS + 600,
        preview={"end": "через 10 минут"},
    )
    view = task_preview(_event_order(), plan)
    assert view["end_condition"] == "через 10 минут"
    assert "0 запуск" not in view["end_condition"]
    assert "0 запуск" not in str(view.get("estimate", ""))
    assert "3" in view.get("estimate", "")


def test_event_count_is_requested_runs_not_a_calendar_grid():
    assert count_scheduled_runs(
        {"kind": "event", "event": "message"}, starts_at=None,
        now=ACTIVATION_TS, max_runs=3) == 3
    assert count_scheduled_runs(
        {"kind": "event", "event": "message"}, starts_at=None,
        now=ACTIVATION_TS) == 0


# ── R5-F2: reachability is bounded by max_runs, not the whole grid ─────────
def test_long_grid_reachability_is_bounded(monkeypatch):
    calls = {"n": 0}
    original = schedule_calendar.next_interval_slot

    def counting(*args, **kwargs):
        calls["n"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(schedule_calendar, "next_interval_slot", counting)
    # One-second interval over a year, three requested runs.
    trigger = {"kind": "interval", "every": 1,
               "until": ACTIVATION_TS + 365 * 86400, "misfire": "skip"}
    problem = _schedule_volume_problem(
        trigger, {"max_runs": 3}, starts_at=ACTIVATION_TS + 1,
        now=ACTIVATION_TS)
    assert problem == ""
    # At most one grid advance per requested run; never ~31.5M.
    assert calls["n"] <= 3


def test_long_grid_validate_is_fast_and_accepts():
    import json
    trigger = {"kind": "interval", "every": 1,
               "until": ACTIVATION_TS + 365 * 86400, "misfire": "skip"}
    plan = {"steps": [{"action": "deliver", "text": "x"}],
            "trigger": trigger, "limits": {"max_runs": 3},
            "starts_at": ACTIVATION_TS + 1, "targets": {}}
    validated = validate_plan(
        json.dumps(plan), allowed_tools=set(), now=ACTIVATION_TS,
        timezone="Europe/Moscow")
    assert validated.ok, validated.detail


# ── R4-F3: delayed confirmation/materialization ────────────────────────────
def test_reconcile_reanchors_a_derived_deadline():
    # Reviewer example: first run T+120, every 120, derived until T+360,
    # materialized one second after the first slot.
    starts = ACTIVATION_TS + 120
    trigger = {"kind": "interval", "every": 120, "until": starts + 240,
               "misfire": "skip"}
    new_starts, new_until, error = _reconcile_materialized_schedule(
        trigger, {"max_runs": 3}, starts, now=starts + 1)
    assert error == ""
    assert new_starts is not None and new_starts > starts
    assert new_until is not None and new_until > starts + 240
    # The re-anchored grid still yields exactly three runs.
    assert count_scheduled_runs(
        {"kind": "interval", "every": 120}, starts_at=new_starts,
        now=starts + 1, until=new_until, max_runs=3) == 3


def test_reconcile_keeps_an_explicit_earlier_deadline():
    starts = ACTIVATION_TS + 120
    # Explicit earlier until: only one slot fits before the user's own bound.
    trigger = {"kind": "interval", "every": 120, "until": starts + 120,
               "misfire": "skip"}
    new_starts, new_until, error = _reconcile_materialized_schedule(
        trigger, {"max_runs": 3}, starts, now=starts + 1)
    assert error == ""
    assert new_starts == starts and new_until == starts + 120


def test_reconcile_rejects_an_explicit_later_deadline_it_cannot_meet():
    starts = ACTIVATION_TS + 120
    trigger = {"kind": "interval", "every": 120, "until": starts + 1000,
               "misfire": "skip"}
    _new_starts, _new_until, error = _reconcile_materialized_schedule(
        trigger, {"max_runs": 3}, starts, now=starts + 900)
    assert error == SCHEDULE_STALE


@pytest.mark.asyncio
async def test_delayed_materialization_preserves_three_runs(tmp_path):
    stack = await Stack(tmp_path).init()
    try:
        starts = ACTIVATION_TS + PERIOD
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "ТИК"}],
            trigger={"kind": "interval", "every": PERIOD,
                     "until": starts + 2 * PERIOD, "misfire": "skip"},
            limits={"max_runs": 3},
            # Deliberately omit expires_at: the engine extends the term to the
            # schedule floor, so only the trigger's own until is the bound.
        )
        plan["starts_at"] = starts
        # Confirmation/payment/materialization lands one second after the
        # first slot (the R4-F3 delayed shape).
        creation_ts = starts + 1
        order, _grant_id, directive = await _materialize(
            stack, plan=plan, duration=3 * PERIOD, creation_ts=creation_ts)

        # The schedule was re-anchored, not truncated: the accepted count fits.
        assert directive.starts_at is not None
        assert directive.starts_at > starts
        assert directive.expires_at is not None
        assert directive.expires_at > starts + 2 * PERIOD
        assert directive.limits.get("max_runs") == 3

        executor = RecordingExecutor()
        _queue, _effects, worker = await _worker_stack(stack)
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="r6-delayed",
            settlement=worker.settle_directive)
        try:
            for _ in range(3):
                due = (await md.get_directive(
                    stack.db, directive.directive_id)).next_due_at
                assert due is not None
                await runner.run_due(now=due)
            assert len(executor.calls) == 3
            final = await md.get_directive(stack.db, directive.directive_id)
            assert final is not None and final.state == md.STATE_COMPLETED
            assert stack.store.get(order.order_id).status \
                is OrderStatus.DELIVERED
            # No fourth run even well after the last slot.
            await runner.run_due(now=directive.expires_at + 10 * PERIOD)
            assert len(executor.calls) == 3
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_explicit_later_deadline_after_delay_fails_honestly(tmp_path):
    stack = await Stack(tmp_path).init()
    try:
        starts = ACTIVATION_TS + PERIOD
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "ТИК"}],
            trigger={"kind": "interval", "every": PERIOD,
                     "until": starts + 1000, "misfire": "skip"},
            limits={"max_runs": 3},
        )
        plan["starts_at"] = starts
        with pytest.raises(ShopEffectFailed) as raised:
            await _materialize(
                stack, plan=plan, duration=3 * PERIOD,
                creation_ts=starts + 900)
        assert raised.value.reason_code == SCHEDULE_STALE
    finally:
        await stack.db.close()
        stack.store.close()
