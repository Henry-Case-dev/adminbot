"""SHOP-SCHEDULE-CALENDAR-01 — calendar recurrence, misfire, pause/resume.

Contract under test (real store; fakes only for the external executor):

* calendar recurrence is anchored to a local wall clock in a frozen IANA
  zone, computed directly per frequency, with DST gap/fold, month-length and
  Feb-29 clamping; ``next_occurrence`` is strictly monotonic;
* the interval grid is anchored to ``starts_at``/``created_at``, so a restart
  or a pause/resume never shifts a permanent schedule;
* ``run_late``/``merge``/``skip``/``catch_up`` are real per-plan policies:
  a skipped occurrence produces no side effect and one honest audit row, a
  merged occurrence runs exactly once, catch-up runs each missed slot once and
  never duplicates after a restart;
* pause/resume, cancellation and emergency stop suppress scheduled runs;
* a long task interrupted after its durable consume resolves to an honest
  unknown outcome after restart and never delivers twice;
* periodic runs re-execute the frozen plan (fresh tool reads), and the plan
  itself is never mutated by a run;
* the planner only accepts a calendar zone supplied by the server.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import uuid
import zoneinfo

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import managed_directives as md
from services import schedule_calendar as sc
from services.database import DatabaseService
from services.shop_task_plan import parse_plan

UTC = datetime.timezone.utc
CHAT = -1001234567890
USER = 501


def _ts(*args) -> int:
    return int(datetime.datetime(*args, tzinfo=UTC).timestamp())


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "calendar.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


async def _issue(db, *, chat=CHAT, owner=USER, now=None):
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=chat,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-calendar-" + uuid.uuid4().hex,
        ttl_seconds=10 ** 9, now=now)
    assert result.issued and result.grant is not None
    return result.grant


async def _create(db, grant, *, trigger, steps, now, expires_at,
                  limits=None, targets=None):
    created = await md.create_directive(
        db, owner_user_id=USER, chat_id=CHAT, steps=steps, trigger=trigger,
        grant_id=grant.grant_id, grant_generation=grant.generation,
        source_text="календарное поручение", expires_at=expires_at,
        limits=limits, targets=targets, now=now)
    assert created.ok and created.directive is not None, created.reason_code
    return created.directive


async def _audit(db, directive_id):
    cursor = await db.db.execute(
        "SELECT action, reason, detail_json FROM %s WHERE directive_id=? "
        "ORDER BY audit_id" % md.ACTION_DIRECTIVE_AUDIT_TABLE,
        (directive_id,))
    rows = []
    for row in await cursor.fetchall():
        rows.append({"action": row["action"], "reason": row["reason"],
                     "detail": json.loads(row["detail_json"] or "{}")})
    return rows


class Recorder:
    def __init__(self):
        self.calls = []

    async def __call__(self, step, ctx):
        self.calls.append((ctx.step_index, ctx))
        return {"ok": True, "result": {"ok": True}}


class FakeSender:
    def __init__(self):
        self.sent = []

    async def __call__(self, chat_id, text, reply_to):
        self.sent.append((chat_id, text, reply_to))
        return 7000 + len(self.sent)


class FakeRouter:
    def __init__(self, values):
        self.values = list(values)
        self.calls = []

    async def dispatch(self, name, arguments, ctx):
        self.calls.append((name, dict(arguments or {})))
        return self.values.pop(0)


# ---------------------------------------------------------------------------
# 1. pure calendar math
# ---------------------------------------------------------------------------
def test_calendar_daily_across_spring_gap_and_fall_fold():
    daily = {"kind": "calendar", "freq": "daily", "tz": "Europe/Berlin",
             "at": "02:30", "anchor_date": "2026-03-20"}

    # Spring forward 2026-03-29: 02:30 does not exist; canonical first valid
    # instant is 03:00 CEST = 01:00 UTC (not 00:30 UTC, not 02:30 UTC).
    after = _ts(2026, 3, 28, 12, 0)
    assert sc.next_occurrence(daily, after) == _ts(2026, 3, 29, 1, 0)

    # Fall back 2026-10-25: 02:30 happens twice; fold=0 = 00:30 UTC.
    fold_day = {"kind": "calendar", "freq": "daily", "tz": "Europe/Berlin",
                "at": "02:30", "anchor_date": "2026-10-20"}
    after = _ts(2026, 10, 24, 12, 0)
    assert sc.next_occurrence(fold_day, after) == _ts(2026, 10, 25, 0, 30)
    # The next one is the following local day at CET, not the second 02:30.
    assert sc.next_occurrence(
        fold_day, _ts(2026, 10, 25, 0, 30)) == _ts(2026, 10, 26, 1, 30)


def test_calendar_monthly_clamps_31st_and_yearly_handles_feb29():
    monthly = {"kind": "calendar", "freq": "monthly", "tz": "UTC",
               "at": "09:00", "monthday": 31, "anchor_date": "2026-01-01"}
    assert sc.next_occurrence(
        monthly, _ts(2026, 1, 31, 12, 0)) == _ts(2026, 2, 28, 9, 0)
    assert sc.next_occurrence(
        monthly, _ts(2026, 2, 28, 12, 0)) == _ts(2026, 3, 31, 9, 0)
    assert sc.next_occurrence(
        monthly, _ts(2026, 3, 31, 12, 0)) == _ts(2026, 4, 30, 9, 0)
    # A monthday earlier than the anchor day starts at the *next* month, not
    # before the anchor date.
    anchored = {"kind": "calendar", "freq": "monthly", "tz": "UTC",
                "at": "09:00", "monthday": 1, "anchor_date": "2026-01-15"}
    assert sc.next_occurrence(anchored, _ts(2026, 1, 1)) \
        == _ts(2026, 2, 1, 9, 0)

    yearly = {"kind": "calendar", "freq": "yearly", "tz": "UTC",
              "at": "12:00", "anchor_date": "2024-02-29"}
    assert sc.next_occurrence(
        yearly, _ts(2025, 1, 1)) == _ts(2025, 2, 28, 12, 0)
    assert sc.next_occurrence(
        yearly, _ts(2027, 3, 1)) == _ts(2028, 2, 29, 12, 0)


def test_calendar_weekly_anchor_and_until_bound():
    weekly = {"kind": "calendar", "freq": "weekly", "tz": "UTC",
              "at": "12:00", "weekday": 6, "anchor_date": "2026-01-05"}
    assert sc.next_occurrence(
        weekly, _ts(2026, 1, 7)) == _ts(2026, 1, 11, 12, 0)
    assert sc.next_occurrence(
        weekly, _ts(2026, 1, 12)) == _ts(2026, 1, 18, 12, 0)

    bounded = dict(weekly, until=_ts(2026, 1, 18, 12, 0))
    assert sc.next_occurrence(bounded, _ts(2026, 1, 12)) \
        == _ts(2026, 1, 18, 12, 0)
    assert sc.next_occurrence(bounded, _ts(2026, 1, 18, 12, 0)) is None


def test_calendar_next_occurrence_is_strictly_monotonic():
    triggers = [
        {"kind": "calendar", "freq": "daily", "tz": "Europe/Berlin",
         "at": "02:30", "anchor_date": "2026-03-01"},
        {"kind": "calendar", "freq": "weekly", "tz": "America/New_York",
         "at": "01:15", "weekday": 6, "anchor_date": "2026-03-01"},
        {"kind": "calendar", "freq": "monthly", "tz": "Asia/Kathmandu",
         "at": "23:45", "monthday": 31, "anchor_date": "2026-01-01"},
        {"kind": "calendar", "freq": "yearly", "tz": "Pacific/Auckland",
         "at": "03:00", "anchor_date": "2024-02-29"},
    ]
    for trigger in triggers:
        slot = _ts(2026, 1, 1)
        seen = []
        for _ in range(400):
            nxt = sc.next_occurrence(trigger, slot)
            assert nxt is not None and nxt > slot
            seen.append(nxt)
            slot = nxt
        assert len(set(seen)) == len(seen)


def test_interval_grid_is_anchored_and_weekday_filtered():
    trigger = {"kind": "interval", "every": 3600}
    assert sc.first_interval_slot(
        trigger, not_before=1000, anchor=1000) == 1000
    assert sc.next_interval_slot(
        trigger, after=1000, anchor=1000) == 4600
    assert sc.next_interval_slot(
        trigger, after=4600, anchor=1000) == 8200
    # A late execution does not shift the grid phase.
    assert sc.next_interval_slot(
        trigger, after=4800, anchor=1000) == 8200

    weekdays = {"kind": "interval", "every": 7200, "tz": "UTC",
                "weekdays": [0, 1, 2, 3, 4]}
    anchor = _ts(2026, 1, 5)                     # Monday 00:00 UTC
    friday_late = _ts(2026, 1, 9, 22, 0)         # Friday 22:00 UTC
    assert sc.next_interval_slot(
        weekdays, after=friday_late, anchor=anchor) == _ts(2026, 1, 12)
    assert sc.count_missed(
        weekdays, now=_ts(2026, 1, 11, 23, 0),
        next_due_at=friday_late, anchor=anchor) == 1
    # Monday 00:00 is the next allowed slot; it is the following one.
    assert sc.is_missed(
        weekdays, now=_ts(2026, 1, 12), next_due_at=friday_late,
        anchor=anchor) is True


def test_hourly_year_estimate_is_8760_without_a_cap():
    start = _ts(2026, 1, 1)
    end = _ts(2027, 1, 1)
    estimate = sc.estimate_runs(
        {"kind": "interval", "every": 3600}, starts_at=start, expires_at=end)
    assert estimate["count"] == 8760
    assert "8760" in estimate["label"]


# ---------------------------------------------------------------------------
# 2. directive store: anchored next run, restart
# ---------------------------------------------------------------------------
DAY1 = _ts(2026, 1, 6, 9, 0)
DAY2 = _ts(2026, 1, 7, 9, 0)
DAY3 = _ts(2026, 1, 8, 9, 0)
DAY4 = _ts(2026, 1, 9, 9, 0)
CREATE = _ts(2026, 1, 5, 10, 0)
CREATE_DAY = _ts(2026, 1, 6, 8, 0)
END = _ts(2026, 1, 20, 10, 0)
DAILY = {"kind": "calendar", "freq": "daily", "tz": "UTC",
         "at": "09:00", "anchor_date": "2026-01-05"}


@pytest.mark.asyncio
async def test_calendar_next_run_is_anchored_across_restart(tmp_path):
    path = str(tmp_path / "anchored.db")
    service = DatabaseService(path)
    await service.initialize()
    try:
        grant = await _issue(service, now=CREATE)
        directive = await _create(
            service, grant, trigger=dict(DAILY, until=END),
            steps=[{"action": "noop"}], now=CREATE, expires_at=END)
        assert directive.next_due_at == DAY1
    finally:
        await service.close()

    reopened = DatabaseService(path)
    await reopened.initialize()
    try:
        record = await md.get_directive(reopened, directive.directive_id)
        assert record.next_due_at == DAY1
        recorder = Recorder()
        runner = md.DirectiveRunner(reopened, executor=recorder,
                                    worker_id="r1")
        assert (await runner.run_once(now=DAY1)).steps_run == 1
        after = await md.get_directive(reopened, directive.directive_id)
        assert after.next_due_at == DAY2
    finally:
        await reopened.close()

    again = DatabaseService(path)
    await again.initialize()
    try:
        persisted = await md.get_directive(again, directive.directive_id)
        assert persisted.next_due_at == DAY2
        assert persisted.run_count == 1
        assert [c[0] for c in recorder.calls] == [0]
    finally:
        await again.close()


@pytest.mark.asyncio
async def test_interval_grid_does_not_drift_across_restart(tmp_path):
    path = str(tmp_path / "interval-grid.db")
    now = 1_700_000_000
    service = DatabaseService(path)
    await service.initialize()
    try:
        grant = await _issue(service, now=now)
        directive = await _create(
            service, grant,
            trigger={"kind": "interval", "every": 3600},
            steps=[{"action": "noop"}], now=now,
            expires_at=now + 10 * 3600)
        assert directive.next_due_at == now + 3600
        recorder = Recorder()
        runner = md.DirectiveRunner(service, executor=recorder,
                                    worker_id="r1")
        assert (await runner.run_once(now=now + 3600)).steps_run == 1
        after = await md.get_directive(service, directive.directive_id)
        assert after.next_due_at == now + 7200
    finally:
        await service.close()

    reopened = DatabaseService(path)
    await reopened.initialize()
    try:
        # A late execution 5 minutes after the slot keeps the original grid
        # phase (next = anchor + k*every), not "restart time + every".
        recorder = Recorder()
        runner = md.DirectiveRunner(reopened, executor=recorder,
                                    worker_id="r2")
        assert (await runner.run_once(now=now + 7500)).steps_run == 1
        after = await md.get_directive(reopened, directive.directive_id)
        assert after.next_due_at == now + 10800
        assert after.next_due_at != now + 7500 + 3600
    finally:
        await reopened.close()


# ---------------------------------------------------------------------------
# 3. misfire policies
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_misfire_skip_runs_nothing_and_records_the_miss(db):
    grant = await _issue(db, now=CREATE)
    directive = await _create(
        db, grant,
        trigger=dict(DAILY, until=END, misfire="skip"),
        steps=[{"action": "noop"}], now=CREATE, expires_at=END)
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")

    late = _ts(2026, 1, 8, 12, 0)          # DAY2 following slot already passed
    result = await runner.run_once(now=late)
    assert result.ok and result.reason_code == "misfire_skipped"
    assert recorder.calls == []
    after = await md.get_directive(db, directive.directive_id)
    assert after.state == md.STATE_ACTIVE
    assert after.run_count == 0
    assert after.next_due_at == DAY4
    audit = await _audit(db, directive.directive_id)
    skipped = [row for row in audit if row["reason"] == "missed_slot_skipped"]
    assert len(skipped) == 1
    assert skipped[0]["detail"]["missed_count"] == 3
    assert skipped[0]["detail"]["scheduled_at"] == DAY1

    # The next future slot runs normally, once.
    assert (await runner.run_once(now=DAY4)).steps_run == 1
    assert [c[0] for c in recorder.calls] == [0]


@pytest.mark.asyncio
async def test_skip_same_day_night_does_not_publish_a_morning_alarm(db):
    """SCHED-R1-01: 09:00 skip must not run at 23:00 the same day."""
    grant = await _issue(db, now=CREATE_DAY)
    directive = await _create(
        db, grant, trigger=dict(DAILY, until=END, misfire="skip"),
        steps=[{"action": "deliver", "text": "доброе утро"}],
        now=CREATE_DAY, expires_at=END)
    assert directive.next_due_at == DAY1
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")

    night = _ts(2026, 1, 6, 23, 0)
    result = await runner.run_once(now=night)
    assert result.ok and result.reason_code == "misfire_skipped"
    assert result.steps_run == 0
    assert recorder.calls == []
    after = await md.get_directive(db, directive.directive_id)
    assert after.state == md.STATE_ACTIVE
    assert after.next_due_at == DAY2
    audit = await _audit(db, directive.directive_id)
    skipped = [row for row in audit if row["reason"] == "missed_slot_skipped"]
    assert len(skipped) == 1
    detail = skipped[0]["detail"]
    assert detail["scheduled_at"] == DAY1
    assert detail["lateness_seconds"] == 14 * 3600
    assert detail["beyond_grace"] is True
    assert detail["missed_count"] == 1


@pytest.mark.asyncio
async def test_skip_grace_boundary_inside_is_allowed_outside_is_skipped(db):
    grant = await _issue(db, now=CREATE_DAY)
    inside = await _create(
        db, grant, trigger=dict(DAILY, until=END, misfire="skip"),
        steps=[{"action": "noop"}], now=CREATE_DAY, expires_at=END)
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    # Exactly at the one-hour boundary is still the same morning slot.
    assert (await runner.run_once(now=DAY1 + 3600)).steps_run == 1
    assert len(recorder.calls) == 1
    assert (await md.get_directive(db, inside.directive_id)).run_count == 1

    grant2 = await _issue(db, now=CREATE_DAY)
    outside = await _create(
        db, grant2, trigger=dict(DAILY, until=END, misfire="skip"),
        steps=[{"action": "noop"}], now=CREATE_DAY, expires_at=END)
    recorder2 = Recorder()
    runner2 = md.DirectiveRunner(db, executor=recorder2, worker_id="r2")
    result = await runner2.run_once(now=DAY1 + 3601)
    assert result.reason_code == "misfire_skipped"
    assert recorder2.calls == []
    after = await md.get_directive(db, outside.directive_id)
    assert after.next_due_at == DAY2
    audit = await _audit(db, outside.directive_id)
    skipped = [row for row in audit if row["reason"] == "missed_slot_skipped"]
    assert skipped and skipped[0]["detail"]["lateness_seconds"] == 3601
    assert skipped[0]["detail"]["beyond_grace"] is True


@pytest.mark.asyncio
async def test_skip_grace_is_capped_by_the_occurrence_period(db):
    """A 2h interval gets a 1h skip grace, not a whole period or more."""
    now = 1_700_000_000
    slot = now + 7200
    grant = await _issue(db, now=now)
    inside = await _create(
        db, grant,
        trigger={"kind": "interval", "every": 7200, "misfire": "skip"},
        steps=[{"action": "noop"}], now=now, expires_at=now + 12 * 3600)
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    # 30 minutes late, the following 2h slot has not arrived -> allowed.
    assert (await runner.run_once(now=slot + 1800)).steps_run == 1
    assert len(recorder.calls) == 1

    grant2 = await _issue(db, now=now)
    beyond = await _create(
        db, grant2,
        trigger={"kind": "interval", "every": 7200, "misfire": "skip"},
        steps=[{"action": "noop"}], now=now, expires_at=now + 12 * 3600)
    recorder2 = Recorder()
    runner2 = md.DirectiveRunner(db, executor=recorder2, worker_id="r2")
    result = await runner2.run_once(now=slot + 3601)
    assert result.reason_code == "misfire_skipped"
    assert recorder2.calls == []
    assert (await md.get_directive(db, beyond.directive_id)).next_due_at \
        == slot + 7200


@pytest.mark.asyncio
async def test_misfire_merge_runs_once_with_missed_count(db):
    now = 1_700_000_000
    grant = await _issue(db, now=now)
    trigger = {"kind": "interval", "every": 3600, "misfire": "merge"}
    directive = await _create(
        db, grant, trigger=trigger, steps=[{"action": "noop"}], now=now,
        expires_at=now + 10 * 3600)
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")

    late = now + 3 * 3600 + 10
    result = await runner.run_once(now=late)
    assert result.steps_run == 1
    assert len(recorder.calls) == 1
    ctx = recorder.calls[0][1]
    assert ctx.misfire == "merge"
    assert ctx.missed_count == 3
    assert ctx.scheduled_at == now + 3600
    after = await md.get_directive(db, directive.directive_id)
    assert after.next_due_at == now + 4 * 3600
    audit = await _audit(db, directive.directive_id)
    merged = [row for row in audit if row["reason"] == "misfire_merge"]
    assert merged and merged[0]["detail"]["missed_count"] == 3

    assert (await runner.run_once(now=after.next_due_at)).steps_run == 1
    assert len(recorder.calls) == 2
    assert recorder.calls[1][1].missed_count == 0


@pytest.mark.asyncio
async def test_at_trigger_is_never_missed_and_runs_late_once(db):
    now = 1_700_000_000
    grant = await _issue(db, now=now)
    directive = await _create(
        db, grant, trigger={"kind": "at", "at": now + 60},
        steps=[{"action": "noop"}], now=now, expires_at=now + 3600)
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")

    result = await runner.run_once(now=now + 600)
    assert result.steps_run == 1
    assert len(recorder.calls) == 1
    assert recorder.calls[0][1].misfire == ""
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED


@pytest.mark.asyncio
async def test_catch_up_runs_each_missed_slot_once_and_not_after_restart(db):
    grant = await _issue(db, now=CREATE)
    directive = await _create(
        db, grant,
        trigger=dict(DAILY, until=END, misfire="catch_up"),
        steps=[{"action": "noop"}], now=CREATE, expires_at=END)
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")

    late = _ts(2026, 1, 8, 12, 0)
    for expected in (1, 2, 3):
        assert (await runner.run_once(now=late)).steps_run == 1
        assert len(recorder.calls) == expected
        row = await md.get_directive(db, directive.directive_id)
        assert row.run_count == expected
    after = await md.get_directive(db, directive.directive_id)
    assert after.next_due_at == DAY4
    assert (await runner.run_once(now=late)).reason_code \
        == md.REASON_DIRECTIVE_NO_DUE
    assert len(recorder.calls) == 3

    # Restart: the next due is in the future, so nothing is replayed.
    restarted = md.DirectiveRunner(db, executor=recorder, worker_id="r2")
    assert (await restarted.run_once(now=late)).reason_code \
        == md.REASON_DIRECTIVE_NO_DUE
    assert len(recorder.calls) == 3


# ---------------------------------------------------------------------------
# 4. pause / resume / cancel / emergency
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_pause_blocks_scheduled_run_and_resume_skips_to_next_future(db):
    grant = await _issue(db, now=CREATE)
    directive = await _create(
        db, grant, trigger=dict(DAILY, until=END),
        steps=[{"action": "noop"}], now=CREATE, expires_at=END)
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")

    paused = await md.pause_directive(
        db, directive.directive_id, expected_generation=directive.generation,
        now=CREATE + 1)
    assert paused.ok and paused.directive.state == md.STATE_PAUSED
    assert (await runner.run_once(now=DAY1)).reason_code \
        == md.REASON_DIRECTIVE_NO_DUE
    assert recorder.calls == []

    resumed = await md.resume_directive(
        db, directive.directive_id,
        expected_generation=paused.directive.generation,
        now=DAY1 + 5 * 3600)
    assert resumed.ok and resumed.directive.state == md.STATE_ACTIVE
    # The old slot is not replayed: the permanent anchor moves to the next
    # future occurrence only.
    assert resumed.directive.next_due_at == DAY2
    assert (await runner.run_once(now=DAY1)).reason_code \
        == md.REASON_DIRECTIVE_NO_DUE
    assert (await runner.run_once(now=DAY2)).steps_run == 1
    assert len(recorder.calls) == 1


class CancellingExecutor:
    def __init__(self, db, now):
        self.db = db
        self.now = now
        self.calls = []

    async def __call__(self, step, ctx):
        self.calls.append(ctx.step_index)
        if ctx.step_index == 0:
            await md.cancel_directive(
                self.db, ctx.directive_id,
                expected_generation=ctx.directive_generation,
                reason="owner_cancel", now=self.now)
        return {"ok": True, "result": {"ok": True}}


@pytest.mark.asyncio
async def test_cancel_during_scheduled_run_blocks_later_steps(db):
    grant = await _issue(db, now=CREATE)
    directive = await _create(
        db, grant, trigger=dict(DAILY, until=END),
        steps=[{"action": "noop"}, {"action": "deliver", "text": "нельзя"}],
        now=CREATE, expires_at=END)
    executor = CancellingExecutor(db, DAY1)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    await runner.run_once(now=DAY1)
    assert executor.calls == [0]
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_CANCELLED
    step1 = await md.get_step(db, directive.directive_id,
                              revision=final.revision, occurrence=0,
                              step_index=1)
    assert step1 is not None and step1["state"] == md.STEP_SKIPPED


@pytest.mark.asyncio
async def test_emergency_stop_prevents_a_pending_scheduled_run(db):
    grant = await _issue(db, now=CREATE)
    directive = await _create(
        db, grant, trigger=dict(DAILY, until=END),
        steps=[{"action": "noop"}], now=CREATE, expires_at=END)
    stop = await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), reason="test",
        admin_verified=True, now=CREATE + 1)
    assert stop.stopped
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    result = await runner.run_once(now=DAY1)
    assert result.blocked is True
    assert recorder.calls == []
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_STOPPED


@pytest.mark.asyncio
async def test_emergency_stop_does_not_advance_a_missed_skip(db):
    """SCHED-R1-02: the stop check runs before the skip branch."""
    grant = await _issue(db, now=CREATE_DAY)
    directive = await _create(
        db, grant, trigger=dict(DAILY, until=END, misfire="skip"),
        steps=[{"action": "noop"}], now=CREATE_DAY, expires_at=END)
    stop = await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), reason="test",
        admin_verified=True, now=CREATE_DAY + 1)
    assert stop.stopped
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    result = await runner.run_once(now=_ts(2026, 1, 6, 23, 0))
    assert result.blocked is True
    assert recorder.calls == []
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_STOPPED
    assert final.next_due_at is None
    audit = await _audit(db, directive.directive_id)
    assert not [row for row in audit
                if row["reason"] == "missed_slot_skipped"]


@pytest.mark.asyncio
async def test_emergency_stop_wins_on_a_multi_day_missed_skip(db):
    """SCHED-R2-01: a multi-day missed slot must still stop, never skip.

    The pre-R2 ordering evaluated the skip branch before the durable stop
    check. A same-day slot never produced a misfire there, so the original
    ordering test passed on the broken code; a slot missed by more than one
    period did fall through to ``misfire_skipped`` and advanced an
    emergency-stopped schedule. This case is the true regression test.
    """
    grant = await _issue(db, now=CREATE_DAY)
    directive = await _create(
        db, grant, trigger=dict(DAILY, until=END, misfire="skip"),
        steps=[{"action": "noop"}], now=CREATE_DAY, expires_at=END)
    stop = await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), reason="test",
        admin_verified=True, now=CREATE_DAY + 1)
    assert stop.stopped
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    late = _ts(2026, 1, 8, 12, 0)  # two days after DAY1: following slots passed
    result = await runner.run_once(now=late)
    assert result.blocked is True
    assert recorder.calls == []
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_STOPPED
    assert final.next_due_at is None
    assert final.run_count == 0
    audit = await _audit(db, directive.directive_id)
    assert not [row for row in audit
                if row["reason"] == "missed_slot_skipped"]


@pytest.mark.asyncio
async def test_pause_does_not_advance_a_missed_skip(db):
    grant = await _issue(db, now=CREATE_DAY)
    directive = await _create(
        db, grant, trigger=dict(DAILY, until=END, misfire="skip"),
        steps=[{"action": "noop"}], now=CREATE_DAY, expires_at=END)
    paused = await md.pause_directive(
        db, directive.directive_id,
        expected_generation=directive.generation, now=CREATE_DAY + 1)
    assert paused.ok and paused.directive.state == md.STATE_PAUSED
    assert paused.directive.next_due_at == DAY1
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    assert (await runner.run_once(now=_ts(2026, 1, 6, 23, 0))).reason_code \
        == md.REASON_DIRECTIVE_NO_DUE
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_PAUSED
    assert final.next_due_at == DAY1
    assert final.run_count == 0
    assert recorder.calls == []


@pytest.mark.asyncio
async def test_emergency_stop_during_scheduled_run_blocks_later_steps(db):
    grant = await _issue(db, now=CREATE)
    directive = await _create(
        db, grant, trigger=dict(DAILY, until=END),
        steps=[{"action": "noop"}, {"action": "deliver", "text": "нельзя"}],
        now=CREATE, expires_at=END)
    calls = []

    class StoppingExecutor:
        async def __call__(self, step, ctx):
            calls.append(ctx.step_index)
            if ctx.step_index == 0:
                await grants.engage_emergency_stop(
                    db, scope_key=grants.scope_key_for(CHAT),
                    reason="emergency", admin_verified=True, now=DAY1)
            return {"ok": True, "result": {"ok": True}}

    runner = md.DirectiveRunner(db, executor=StoppingExecutor(),
                                worker_id="r1")
    await runner.run_once(now=DAY1)
    assert calls == [0]
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_STOPPED
    step1 = await md.get_step(db, directive.directive_id,
                              revision=final.revision, occurrence=0,
                              step_index=1)
    assert step1 is not None and step1["state"] == md.STEP_SKIPPED


# ---------------------------------------------------------------------------
# 5. long task across restart / no duplicate start or delivery
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_consumed_scheduled_step_never_delivers_twice_after_restart(
        tmp_path):
    path = str(tmp_path / "long-task.db")
    now = 1_700_000_000
    service = DatabaseService(path)
    await service.initialize()
    try:
        grant = await _issue(service, now=now)
        directive = await _create(
            service, grant,
            trigger={"kind": "interval", "every": 3600},
            steps=[{"action": "deliver", "text": "готово"},
                   {"action": "deliver", "text": "ещё"}],
            now=now, expires_at=now + 10 * 3600)
        action_key = "md1:%s:%s:%s:%s" % (
            directive.directive_id, directive.revision, 0, 0)
        claimed, _, _ = await md.claim_step(
            service, directive_id=directive.directive_id,
            expected_generation=directive.generation,
            expected_revision=directive.revision, occurrence=0,
            step_index=0, action_key=action_key, worker_id="crashed",
            lease_seconds=30, now=now + 3600)
        assert claimed
        assert (await grants.consume_for_action(
            service, grant.grant_id, action_key, now=now + 3600)).ok
    finally:
        await service.close()

    reopened = DatabaseService(path)
    await reopened.initialize()
    try:
        sender = FakeSender()
        executor = md.build_tool_executor(
            FakeRouter([]), None, sender=sender, db=reopened)
        runner = md.DirectiveRunner(reopened, executor=executor,
                                    worker_id="after-restart")
        result = await runner.run_once(now=now + 3600 + 600)
        assert result.ok
        assert sender.sent == []          # no second delivery
        final = await md.get_directive(reopened, directive.directive_id)
        assert final.state == md.STATE_FAILED
        assert final.last_error == md.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN
        step1 = await md.get_step(reopened, directive.directive_id,
                                  revision=final.revision, occurrence=0,
                                  step_index=1)
        assert step1 is not None and step1["state"] == md.STEP_SKIPPED
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_two_runners_never_start_the_same_scheduled_occurrence(db):
    grant = await _issue(db, now=CREATE)
    await _create(
        db, grant, trigger=dict(DAILY, until=END),
        steps=[{"action": "noop"}], now=CREATE, expires_at=END)
    calls = []

    class SlowExecutor:
        async def __call__(self, step, ctx):
            calls.append(ctx.step_index)
            await asyncio.sleep(0.05)
            return {"ok": True, "result": {"ok": True}}

    first = md.DirectiveRunner(db, executor=SlowExecutor(), worker_id="a")
    second = md.DirectiveRunner(db, executor=SlowExecutor(), worker_id="b")
    results = await asyncio.gather(
        first.run_once(now=DAY1), second.run_once(now=DAY1))
    assert sum(1 for item in results if item.steps_run) == 1
    assert calls == [0]


# ---------------------------------------------------------------------------
# 6. periodic runs read fresh data; the frozen plan is not mutated
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_periodic_tool_runs_read_fresh_data_on_every_occurrence(db):
    now = 1_700_000_000
    grant = await _issue(db, now=now)
    directive = await _create(
        db, grant,
        trigger={"kind": "interval", "every": 60},
        steps=[{"action": "tool", "tool": "get_recent_history",
                "arguments": {}},
               {"action": "deliver", "text": "сводка"}],
        now=now, expires_at=now + 3600)
    router = FakeRouter(["10.0", "10.5"])
    sender = FakeSender()
    executor = md.build_tool_executor(router, None, sender=sender, db=db)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")

    assert (await runner.run_once(now=now + 61)).steps_run == 2
    assert (await runner.run_once(now=now + 121)).steps_run == 2
    # Each occurrence really re-read the source (two tool dispatches), and the
    # frozen plan text/trigger were not rewritten by execution.
    assert [name for name, _ in router.calls] == [
        "get_recent_history", "get_recent_history"]
    assert sender.sent == [(CHAT, "сводка", None), (CHAT, "сводка", None)]
    after = await md.get_directive(db, directive.directive_id)
    assert after.steps == directive.steps
    assert after.trigger == directive.trigger


# ---------------------------------------------------------------------------
# 7. planner: server-owned calendar zone, grammar
# ---------------------------------------------------------------------------
def _plan(trigger, **extra):
    payload = {
        "steps": [{"action": "deliver", "text": "тик"}],
        "trigger": trigger,
        "expires_at": _ts(2026, 2, 1),
        **extra,
    }
    return payload


def test_parse_plan_calendar_requires_and_overrides_the_chat_zone():
    payload = _plan({
        "kind": "calendar", "freq": "daily", "tz": "America/Los_Angeles",
        "at": "08:00", "anchor_date": "2026-01-05"})
    now = _ts(2026, 1, 4)
    assert parse_plan(payload, allowed_tools=(), now=now) is None
    parsed = parse_plan(payload, allowed_tools=(), now=now,
                        timezone="Europe/Moscow")
    assert parsed is not None
    assert parsed["trigger"]["tz"] == "Europe/Moscow"
    assert parsed["trigger"]["misfire"] == "skip"
    assert parsed["trigger"]["at"] == "08:00"

    # The server fills a missing anchor from the chat-local date.
    no_anchor = _plan({
        "kind": "calendar", "freq": "daily", "at": "08:00"})
    parsed = parse_plan(no_anchor, allowed_tools=(), now=now,
                        timezone="Europe/Moscow")
    assert parsed is not None
    local_day = datetime.datetime.fromtimestamp(
        now, tz=zoneinfo.ZoneInfo("Europe/Moscow")).date().isoformat()
    assert parsed["trigger"]["anchor_date"] == local_day


def test_parse_plan_interval_weekdays_needs_the_chat_zone():
    payload = _plan({
        "kind": "interval", "every": 7200, "until": _ts(2026, 2, 1),
        "weekdays": [0, 1, 2, 3, 4]})
    now = _ts(2026, 1, 4)
    assert parse_plan(payload, allowed_tools=(), now=now) is None
    parsed = parse_plan(payload, allowed_tools=(), now=now,
                        timezone="Europe/Moscow")
    assert parsed is not None
    assert parsed["trigger"]["weekdays"] == [0, 1, 2, 3, 4]
    assert parsed["trigger"]["tz"] == "Europe/Moscow"
    assert parsed["trigger"]["misfire"] == "merge"


def test_calendar_trigger_validation_rejects_ambiguous_fields():
    assert sc.validate_calendar_trigger(
        {"kind": "calendar", "freq": "weekly", "tz": "UTC", "at": "09:00",
         "anchor_date": "2026-01-05"})[0] is None           # no weekday
    assert sc.validate_calendar_trigger(
        {"kind": "calendar", "freq": "monthly", "tz": "UTC", "at": "09:00",
         "monthday": 32, "anchor_date": "2026-01-05"})[0] is None
    assert sc.validate_calendar_trigger(
        {"kind": "calendar", "freq": "daily", "tz": "Not/AZone",
         "at": "09:00", "anchor_date": "2026-01-05"})[0] is None
    assert sc.validate_calendar_trigger(
        {"kind": "calendar", "freq": "daily", "tz": "UTC", "at": "24:00",
         "anchor_date": "2026-01-05"})[0] is None
    assert sc.validate_calendar_trigger(
        {"kind": "calendar", "freq": "daily", "tz": "UTC", "at": "09:00",
         "anchor_date": "2026-01-05", "misfire": "retry_forever"})[0] is None
    clean, reason = sc.validate_calendar_trigger(
        {"kind": "calendar", "freq": "daily", "tz": "UTC", "at": "09:00",
         "anchor_date": "2026-01-05"})
    assert reason == "" and clean["at"] == "09:00"
