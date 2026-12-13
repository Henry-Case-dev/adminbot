"""SHOP-SCHEDULE-CALENDAR-01 r13 — one count owner and boundary parity.

Independent r12 review (F1-A) found two counter implementations:
``services.schedule_calendar.scheduled_runs`` (card) and
``services.shop_task_plan.count_scheduled_runs`` (validator/runtime).  r13
collapses the latter to a delegating wrapper.  These tests prove that
delegation structurally and exercise the boundaries where a duplicated loop
would drift:

* interval: ``starts_at`` ahead/past, count-only, no ``starts_at``, exact
  ``until`` (last slot included, one second before excluded), trigger
  ``until`` vs argument ``until``;
* calendar: daily grid, exact third/second occurrence as ``until``;
* ``at``: ``until`` before/equal/after the instant;
* ``event``: requested cap vs no cap (``until`` is not a wall-clock bound).

For each shape the independent grid oracle, the canonical count, the
delegating wrapper and the card estimate must agree.  The confirmation check
and the real durable runner are covered at the same boundaries (delivery
count and the last scheduled instant), including a genuinely late occurrence
whose *actual* send is after the shown end (F3-B).
"""
from __future__ import annotations

import datetime
import uuid

import pytest
import pytest_asyncio

from services import managed_directives as md
from services import schedule_calendar as sc
from services import shop_panel as panel
from services import shop_task_plan as plan
from services.database import DatabaseService
from tests.support.grant_clock import grant_clock

UTC = datetime.timezone.utc
EVERY = 120
RUNS = 3


# ── independent oracle (public grid primitives, no canonical helper) ──────
def _grid(trigger: dict, *, now: int, starts_at: int | None = None,
          until: int | None = None, max_runs: int | None = None
          ) -> tuple[int, int | None, int | None]:
    kind = str(trigger.get("kind") or "")
    limit = min([int(value) for value in (until, trigger.get("until"))
                 if value is not None], default=None)
    cap = int(max_runs) if max_runs else None
    if kind == "interval":
        anchor = int(starts_at) if starts_at is not None else int(now)
        not_before = (int(starts_at) if starts_at is not None
                      and int(starts_at) > int(now) else int(now) + 1)
        slot = sc.first_interval_slot(trigger, not_before=not_before,
                                      anchor=anchor)

        def advance(value):
            return sc.next_interval_slot(trigger, after=int(value),
                                         anchor=anchor)
    elif kind == "calendar":
        not_before = int(now) if starts_at is None \
            else max(int(now), int(starts_at))
        slot = sc.first_occurrence(trigger, not_before=not_before)

        def advance(value):
            return sc.next_occurrence(trigger, int(value))
    elif kind == "at":
        at = trigger.get("at")
        if at is None or (limit is not None and int(at) > limit):
            return 0, None, None
        return 1, int(at), int(at)
    elif kind == "event":
        return (int(cap) if cap is not None else 0), None, None
    else:
        return 0, None, None
    count, first, last = 0, None, None
    while slot is not None and (limit is None or int(slot) <= limit):
        if cap is not None and count >= cap:
            break
        count += 1
        first = int(slot) if first is None else first
        last = int(slot)
        slot = advance(slot)
    return count, first, last


def _card_count(trigger: dict, *, now: int, starts_at=None, until=None,
                max_runs=None) -> int:
    """The count the buyer card shows, parsed from its real product text."""
    moment = datetime.datetime.fromtimestamp(int(now), tz=UTC)
    body = panel._task_scale_text(
        type("Offer", (), {"duration_seconds": 0})(),
        {"trigger": dict(trigger), "starts_at": starts_at,
         "expires_at": until, "limits": {"max_runs": max_runs}},
        now=moment)
    if not body:            # 0/1 run cards intentionally show no scale line
        return 0
    return int(body.split("≈ ")[1].split()[0])


def _now() -> int:
    return int(datetime.datetime.now(UTC).replace(microsecond=0).timestamp())


# ── F1-A: one owner, wrapper delegates ────────────────────────────────────
def test_count_scheduled_runs_is_a_delegating_wrapper(monkeypatch):
    import inspect

    calls = []
    real = sc.scheduled_runs

    def spy(*args, **kwargs):
        calls.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(sc, "scheduled_runs", spy)
    trigger = {"kind": "interval", "every": EVERY}
    value = plan.count_scheduled_runs(
        trigger, starts_at=_now() + 10, now=_now(), max_runs=RUNS)
    assert calls, "shop_task_plan must delegate to schedule_calendar"
    assert value == real(trigger, starts_at=_now() + 10, now=_now(),
                         max_runs=RUNS)
    source = inspect.getsource(plan.count_scheduled_runs)
    assert "schedule_calendar.scheduled_runs(" in source
    assert "while slot" not in source and "first_interval_slot" not in source


# ── interval parity across all boundaries ────────────────────────────────
@pytest.mark.parametrize("case", [
    # starts ahead, until exactly the third slot -> all three
    dict(starts=120, until=360, max_runs=3, expected=3),
    # until one second before the third slot -> only two
    dict(starts=120, until=359, max_runs=3, expected=2),
    # count-only, no deadline -> requested count
    dict(starts=120, until=None, max_runs=3, expected=3),
    # no starts_at, count-only -> anchored at the measurement instant
    dict(starts=None, until=None, max_runs=3, expected=3),
    # no starts_at, hard deadline three periods from now -> three
    dict(starts=None, until=360, max_runs=3, expected=3),
    # a trigger.until earlier than the argument's until is the hard bound
    dict(starts=120, until=360, max_runs=5, expected=2, trigger_until=359),
])
def test_interval_boundary_parity(case):
    now = _now()
    starts = None if case["starts"] is None else now + case["starts"]
    until = None if case["until"] is None else now + case["until"]
    trigger = {"kind": "interval", "every": EVERY}
    arg_until = until
    if "trigger_until" in case:
        trigger["until"] = now + case["trigger_until"]
        # The argument is later; the trigger's own bound must win.
    expected, _first, last = _grid(
        trigger, now=now, starts_at=starts, until=arg_until,
        max_runs=case["max_runs"])
    assert expected == case["expected"]
    canonical = sc.scheduled_runs(
        trigger, starts_at=starts, now=now, until=arg_until,
        max_runs=case["max_runs"])
    wrapper = plan.count_scheduled_runs(
        trigger, starts_at=starts, now=now, until=arg_until,
        max_runs=case["max_runs"])
    assert canonical == wrapper == expected
    assert sc.last_scheduled_run(
        trigger, starts_at=starts, now=now, until=arg_until,
        max_runs=case["max_runs"]) == last
    # Only trigger.until is a hard deadline for a count-bounded order.
    confirm_trigger = dict(trigger)
    if arg_until is not None:
        confirm_trigger.setdefault("until", arg_until)
    assert _card_count(confirm_trigger, now=now, starts_at=starts, until=arg_until,
                       max_runs=case["max_runs"]) == expected
    # Confirmation keeps a plan only while the promised count still fits.
    confirm_until = arg_until
    assert panel.task_plan_is_current(
        {"trigger": confirm_trigger, "starts_at": starts,
         "limits": {"max_runs": case["max_runs"]},
         "expires_at": confirm_until}, now=now) is (
             expected >= int(case["max_runs"]))


def _daily(now: int) -> dict:
    day = datetime.datetime.fromtimestamp(now, tz=UTC).date()
    return {"kind": "calendar", "freq": "daily", "tz": "UTC",
            "at": "12:00", "anchor_date": day.isoformat(), "misfire": "skip"}


def test_calendar_boundary_parity_at_the_exact_occurrence():
    now = int(datetime.datetime(2026, 12, 13, 10, 0, tzinfo=UTC).timestamp())
    trigger = _daily(now)
    first = sc.first_occurrence(trigger, not_before=now)
    second = sc.next_occurrence(trigger, first)
    third = sc.next_occurrence(trigger, second)
    for until, expected in ((third, 3), (second, 2), (third - 1, 2)):
        bound = dict(trigger, until=until)
        assert sc.scheduled_runs(
            bound, starts_at=None, now=now, until=until, max_runs=3
        ) == plan.count_scheduled_runs(
            bound, starts_at=None, now=now, until=until, max_runs=3
        ) == _grid(bound, now=now, until=until, max_runs=3)[0] == expected
        assert _card_count(bound, now=now, until=until, max_runs=3) \
            == expected
    assert panel.task_plan_is_current(
        {"trigger": dict(trigger, until=second),
         "limits": {"max_runs": 3}}, now=now) is False
    assert panel.task_plan_is_current(
        {"trigger": dict(trigger, until=third),
         "limits": {"max_runs": 3}}, now=now) is True


def test_at_and_event_boundaries_share_the_same_count():
    now = _now()
    at = now + 60
    for until, expected in ((at - 1, 0), (at, 1), (None, 1)):
        trigger = {"kind": "at", "at": at}
        assert sc.scheduled_runs(trigger, starts_at=None, now=now,
                                 until=until) == plan.count_scheduled_runs(
            trigger, starts_at=None, now=now, until=until) == expected
    event = {"kind": "event", "event": "message"}
    assert sc.scheduled_runs(event, starts_at=None, now=now,
                             until=now - 10, max_runs=4) \
        == plan.count_scheduled_runs(event, starts_at=None, now=now,
                                     until=now - 10, max_runs=4) == 4
    assert sc.scheduled_runs(event, starts_at=None, now=now) == 0


# ── real durable runner at the same boundaries ──────────────────────────
class _Recorder:
    def __init__(self):
        self.times = []

    async def __call__(self, step, ctx):
        self.times.append(int(ctx.now))
        return {"ok": True, "delivered": True, "result": {"delivered": True}}


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "schedule-differential.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


async def _materialize(db, *, trigger, starts_at, expires_at, max_runs, now):
    from services import action_grants as grants
    with grant_clock(datetime.datetime.fromtimestamp(now, tz=UTC)):
        grant = await grants.issue_grant(
            db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=501,
            chat_id=-1001234567890,
            capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
            scope={"params": {"directive": True}},
            source_kind=grants.SOURCE_MANUAL_ADMIN,
            order_id="order-diff-" + uuid.uuid4().hex,
            ttl_seconds=10 ** 9, now=now)
        assert grant.issued and grant.grant is not None
        created = await md.create_directive(
            db, owner_user_id=501, chat_id=-1001234567890,
            steps=[{"action": "deliver", "text": "напоминание"}],
            trigger=trigger, grant_id=grant.grant.grant_id,
            grant_generation=grant.grant.generation,
            source_text="напоминай", starts_at=starts_at,
            expires_at=expires_at, limits={"max_runs": max_runs}, now=now)
    assert created.ok and created.directive is not None
    recorder = _Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="diff")
    return created.directive.directive_id, recorder, runner


@pytest.mark.asyncio
async def test_runtime_delivers_the_canonical_count_at_the_exact_boundary(db):
    now = _now()
    trigger = {"kind": "interval", "every": EVERY, "until": now + 360,
               "misfire": "merge"}
    directive_id, recorder, runner = await _materialize(
        db, trigger=trigger, starts_at=now + 120, expires_at=now + 360,
        max_runs=RUNS, now=now)
    delivered = []
    while True:
        directive = await md.get_directive(db, directive_id)
        if directive is None or directive.state != md.STATE_ACTIVE \
                or directive.next_due_at is None:
            break
        due = int(directive.next_due_at)
        outcome = await runner.run_once(now=due)
        assert outcome.steps_run == 1
        delivered.append(due)
    assert len(delivered) == sc.scheduled_runs(
        trigger, starts_at=now + 120, now=now, until=now + 360,
        max_runs=RUNS) == plan.count_scheduled_runs(
        trigger, starts_at=now + 120, now=now, until=now + 360,
        max_runs=RUNS) == RUNS
    assert delivered[-1] == sc.last_scheduled_run(
        trigger, starts_at=now + 120, now=now, until=now + 360,
        max_runs=RUNS)


@pytest.mark.asyncio
async def test_count_only_runtime_anchors_at_activation(db):
    now = _now()
    trigger = {"kind": "interval", "every": EVERY, "misfire": "merge"}
    directive_id, _recorder, runner = await _materialize(
        db, trigger=trigger, starts_at=None, expires_at=None,
        max_runs=RUNS, now=now)
    delivered = []
    while True:
        directive = await md.get_directive(db, directive_id)
        if directive is None or directive.state != md.STATE_ACTIVE \
                or directive.next_due_at is None:
            break
        due = int(directive.next_due_at)
        await runner.run_once(now=due)
        delivered.append(due)
    assert len(delivered) == RUNS
    canonical_last = sc.last_scheduled_run(
        trigger, starts_at=None, now=now, max_runs=RUNS)
    assert delivered[-1] == canonical_last == now + RUNS * EVERY
    term = panel.task_plan_term(
        {"trigger": trigger, "starts_at": None,
         "limits": {"max_runs": RUNS}},
        now=datetime.datetime.fromtimestamp(now, tz=UTC))
    assert "последний запуск по расписанию около " in term


@pytest.mark.asyncio
async def test_late_occurrence_actual_send_is_after_the_shown_scheduled_end(db):
    now = _now()
    slot1 = now + EVERY
    slot3 = now + 3 * EVERY
    trigger = {"kind": "interval", "every": EVERY, "until": slot3,
               "misfire": "merge"}
    directive_id, recorder, runner = await _materialize(
        db, trigger=trigger, starts_at=slot1, expires_at=slot3,
        max_runs=RUNS, now=now)
    schedule = [slot1, slot1 + EVERY, slot3]
    actual = []
    for index, due in enumerate(schedule):
        # The last occurrence is executed 90 s after its grid slot but well
        # inside the bounded grace (period 120 s): genuinely late yet valid.
        run_at = due + 90 if index == 2 else due
        directive = await md.get_directive(db, directive_id)
        assert directive is not None and directive.next_due_at == due
        outcome = await runner.run_once(now=run_at)
        assert outcome.steps_run == 1
        actual.append(run_at)
    assert len(actual) == RUNS
    assert actual[-1] > schedule[-1]
    # The card states the scheduled end, not a promise of the send instant.
    term = panel.task_plan_term(
        {"trigger": trigger, "starts_at": slot1,
         "limits": {"max_runs": RUNS}, "expires_at": slot3},
        now=datetime.datetime.fromtimestamp(now, tz=UTC))
    stamp = datetime.datetime.fromtimestamp(slot3, tz=UTC)
    assert "по расписанию" in term
    assert f"{stamp:%d.%m %H:%M} UTC" in term
    assert sc.last_scheduled_run(
        trigger, starts_at=slot1, now=now, until=slot3,
        max_runs=RUNS) == slot3
