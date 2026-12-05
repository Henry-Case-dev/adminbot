"""DEF-1 follow-up (2.58.305 live): an interval task's grant must cover its
last scheduled run.

Live shape reproduced on production ``f892c0358`` (release-2-58-305):

* order ``1dd26ef1…`` / directive ``md1_fe7e6f99…``, ``every=60``,
  ``max_runs=3``;
* the paid term (``quote.duration_seconds = 180``) is measured from the
  confirmed activation instant, while the typed plan (and therefore the
  durable directive) is materialized ~10 s later;
* the directive grid is anchored at ``created_at``, so its last occurrence is
  ``created_at + 180`` -- about 10 s after the grant's ``expires_at``;
* ``DirectiveRunner`` admits that slot through ``INTERVAL_EXPIRY_GRACE`` but
  ``action_grants.check_generation`` rejected it at ``now >= expires_at``,
  the step failed ``grant_expired`` and the order settled ``delivered`` after
  two of three promised runs.

Contract under test: a bounded interval directive authorizes exactly ``N``
occurrences; its grant must stay valid for the last occurrence plus the same
bounded grace the runner uses, while a genuinely expired grant (any other
trigger, or a term that really ended) must still reject.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import managed_directives as md
from services.database import DatabaseService
from services.shop_catalog import ProductKey
from services.shop_orders import OrderStatus
from services.shop_task_effect import TaskEffect
from tests.test_shop_personality_task_effects import (
    NOW,
    RecordingExecutor,
    Stack,
    _directive_id,
    _task_plan,
    _worker_stack,
)
from tests.support.grant_clock import grant_clock

CHAT = -1001234567890
OWNER = 501
PERIOD = 60
RUNS = 3
#: Live checkout -> plan materialization lag (9.7 s on production).
LAG_SECONDS = 10
#: The activation instant recorded by the test ``Stack`` for this zero-price
#: task order (the order's durable ``updated_at`` is the frozen NOW).
ACTIVATION_TS = int(NOW.timestamp())
NEW_NOW = int(NOW.timestamp())


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    """Pin the grants wall-clock seam to the ``NOW`` calendar used above."""
    with grant_clock(NOW):
        yield


def _moment(ts: int) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc)


async def _live_shape_task(tmp_path):
    """Real order/quote/freeze/payment -> grant, then a delayed directive."""
    stack = await Stack(tmp_path).init()
    try:
        return await _live_shape_task_on(stack)
    except BaseException:
        await stack.db.close()
        stack.store.close()
        raise


async def _live_shape_task_on(stack):
    duration = PERIOD * RUNS
    term_end = ACTIVATION_TS + duration
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "тик"}],
        trigger={"kind": "interval", "every": PERIOD},
        limits={"max_runs": RUNS},
        expires_at=term_end,
    )
    order, grant_id = await stack.order(
        ProductKey.TASK,
        target={"text": "каждую минуту, всего три раза", "plan": plan},
        duration=duration,
    )
    stored = await grants.get_grant(stack.db, grant_id)
    assert stored is not None and stored.expires_at == term_end, (
        "the paid term is measured from confirmed activation",
        stored.expires_at if stored is not None else None,
        term_end,
    )
    # The directive is created only after the plan is materialized, ~10 s
    # after the grants/term were frozen.
    creation_ts = ACTIVATION_TS + LAG_SECONDS
    effect = TaskEffect(db=stack.db, now_fn=lambda: _moment(creation_ts))
    ref = await effect.handler(
        order, grant_id=grant_id, job_id="job", action_key="act")
    directive_id = _directive_id(ref)
    directive = await md.get_directive(stack.db, directive_id)
    assert directive is not None
    return stack, order, grant_id, directive_id, directive, creation_ts


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "exec_interval_grant.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_interval_task_delivers_exactly_all_scheduled_runs(tmp_path):
    stack, order, grant_id, directive_id, directive, creation_ts = (
        await _live_shape_task(tmp_path))
    try:
        # Real grid: one occurrence per period, anchored at creation.
        last_slot = creation_ts + RUNS * PERIOD
        activation_term = ACTIVATION_TS + PERIOD * RUNS
        assert directive.created_at == creation_ts
        assert directive.next_due_at == creation_ts + PERIOD
        # The directive term must cover its own last scheduled slot, even when
        # the activation-based quote term would end earlier (live N=2 defect).
        assert directive.expires_at == last_slot, (
            "the directive term must not end before the last requested run")
        assert last_slot > activation_term, (
            "the live defect shape requires the anchored last slot to land "
            "after the activation-based term")

        executor = RecordingExecutor()
        worker = None
        _queue, _effects, worker = await _worker_stack(stack)
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="def1-grant",
            settlement=worker.settle_directive)
        try:
            ticks = [creation_ts + PERIOD * index
                     for index in range(1, RUNS + 1)]
            await runner.run_due(now=ticks[0])
            assert len(executor.calls) == 1
            assert stack.store.get(order.order_id).status \
                is OrderStatus.EXECUTING, (
                    "a multi-run task must not settle before its last run")

            await runner.run_due(now=ticks[1])
            assert len(executor.calls) == 2
            assert stack.store.get(order.order_id).status \
                is OrderStatus.EXECUTING

            await runner.run_due(now=ticks[2])
            assert len(executor.calls) == 3, (
                "the promised third occurrence must not be lost to "
                "grant_expired at the anchored grid boundary")
        finally:
            if worker is not None:
                worker.close()

        final = await md.get_directive(stack.db, directive_id)
        assert final is not None and final.state == md.STATE_COMPLETED
        assert final.run_count == RUNS

        settled = stack.store.get(order.order_id)
        assert settled.status is OrderStatus.DELIVERED, (
            "the order settles only after the last scheduled run")

        # The terminal directive keeps the last occurrence's step row. It must
        # be a real delivery, never the grant-expired refusal seen live.
        cursor = await stack.db.db.execute(
            "SELECT occurrence, step_index, state, reason FROM %s "
            "WHERE directive_id=? ORDER BY occurrence, step_index"
            % md.ACTION_DIRECTIVE_STEPS_TABLE, (directive_id,))
        rows = await cursor.fetchall()
        assert rows, "the last occurrence must have a durable step outcome"
        assert {int(row["occurrence"]) for row in rows} == {RUNS - 1}
        for row in rows:
            assert row["state"] == md.STEP_DONE
            assert row["reason"] != grants.REASON_GRANT_EXPIRED

        stored_after = await grants.get_grant(stack.db, grant_id)
        assert stored_after is not None
        assert int(stored_after.expires_at) >= last_slot, (
            "the authorization covers every grid slot the runner admits")
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_non_interval_grant_expired_outside_schedule_still_rejects(
        db):
    """A genuinely expired grant (a one-off plan) is never resurrected."""
    issued = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=OWNER,
        chat_id=CHAT,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-expired-oneoff", ttl_seconds=120, now=NEW_NOW)
    assert issued.issued and issued.grant is not None
    created = await md.create_directive(
        db, owner_user_id=OWNER, chat_id=CHAT,
        steps=[{"action": "noop"}],
        trigger={"kind": "at", "at": NEW_NOW + 60},
        grant_id=issued.grant.grant_id,
        grant_generation=issued.grant.generation,
        expires_at=NEW_NOW + 3600, now=NEW_NOW)
    assert created.ok and created.directive is not None

    recorder = RecordingRecorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="expired")
    await runner.run_due(now=NEW_NOW + 180)

    assert recorder.calls == [], (
        "an expired grant outside an interval schedule must never authorize "
        "an effect")
    step = await md.get_step(
        db, created.directive.directive_id, revision=1,
        occurrence=0, step_index=0)
    assert step is not None
    assert step["state"] == md.STEP_FAILED
    assert step["reason"] == grants.REASON_GRANT_EXPIRED


@pytest.mark.asyncio
async def test_interval_creation_does_not_resurrect_an_expired_grant(db):
    """The bounded extension only applies to a still-live grant (fail-closed)."""
    issued = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=OWNER,
        chat_id=CHAT,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-expired-interval", ttl_seconds=10, now=NEW_NOW)
    assert issued.issued and issued.grant is not None
    refused = await md.create_directive(
        db, owner_user_id=OWNER, chat_id=CHAT,
        steps=[{"action": "noop"}],
        trigger={"kind": "interval", "every": PERIOD},
        grant_id=issued.grant.grant_id,
        grant_generation=issued.grant.generation,
        limits={"max_runs": RUNS}, expires_at=NEW_NOW + 600,
        now=NEW_NOW + 120)
    assert refused.ok is False
    assert refused.reason_code == grants.REASON_GRANT_EXPIRED
    stored = await grants.get_grant(db, issued.grant.grant_id)
    assert stored is not None and stored.state == grants.STATE_EXPIRED


class RecordingRecorder:
    def __init__(self):
        self.calls = []

    async def __call__(self, step, ctx):
        self.calls.append((step, ctx))
        return {"ok": True, "result": {"noop": True}}
