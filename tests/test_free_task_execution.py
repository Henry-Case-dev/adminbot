"""FREE-TASK-EXECUTION-01 — ordinary/deferred free tasks really execute.

Contract under test (not implementation details):

* the model's structured ``free_task`` in the single L1 plan is validated and
  reaches the EXISTING durable directive store/runner/scheduler;
* a deferred free task survives a restart and executes exactly once;
* an immediate free task is claimed/executed in the turn by the same runner;
* duplicate submissions/events do not produce a second delivery;
* delivery goes to the correct chat and keeps the addressed reply target;
* composite parts are several messages, each sent once;
* a free task can never obtain a grant, Stars, admin, moderation, paid media,
  identity change, external send or a live personality mutation.
"""
from __future__ import annotations

import asyncio
import datetime
from types import SimpleNamespace

import pytest
import pytest_asyncio

from services import chat_clock
from services import direct_l1 as l1
from services import free_tasks
from services import managed_directives as md
from services.database import DatabaseService

NOW = 1_700_000_000
CHAT = -1001234567890
USER = 501


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "free_tasks.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


def _snapshot(at: int = NOW) -> chat_clock.TimeSnapshot:
    moment = datetime.datetime.fromtimestamp(
        at, tz=datetime.timezone.utc)
    return chat_clock.TimeSnapshot(
        as_of_utc=moment, local_datetime=moment, weekday="пятница",
        timezone="UTC", utc_offset="+00:00",
        timezone_source="chat", config_version="")


def _message(text="напомни купить хлеб", user_id=USER):
    return SimpleNamespace(
        text=text, caption=None, message_id=77,
        from_user=SimpleNamespace(id=user_id))


def _task(**kwargs):
    defaults = dict(
        needed=True, kind=l1.FREE_TASK_REMINDER, text="купить хлеб",
        goal="", parts=(), due_day_offset=None, due_hour=None,
        due_minute=None, capabilities=())
    defaults.update(kwargs)
    return l1.FreeTask(**defaults)


def _plan(task=None, *, kind=l1.REQUEST_KIND_ORDINARY, source="llm",
          capabilities=(), target_message_id=None, target_user_id=None):
    return l1.L1Plan(
        action="reply", source=source, request_kind=kind,
        free_task=task, capabilities_needed=tuple(capabilities),
        target_message_id=target_message_id,
        target_user_id=target_user_id)


class Recorder:
    def __init__(self):
        self.calls = []

    async def __call__(self, step, ctx):
        self.calls.append((ctx.step_index, ctx.chat_id, dict(step)))
        return {"ok": True, "delivered": True,
                "result": {"ok": True, "text": step.get("text", "")}}


class Sender:
    def __init__(self):
        self.sent = []

    async def __call__(self, chat_id, text, reply_to=None):
        self.sent.append((int(chat_id), str(text), reply_to))
        return 1000 + len(self.sent)


async def _delivery_runner(db, sender):
    return md.DirectiveRunner(
        db, executor=md.build_tool_executor(
            None, bot=None, sender=sender, db=db),
        worker_id="free-test")


# ── parser / normalization ─────────────────────────────────────────────────

def test_plan_normalizes_structured_free_task():
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary",
        "free_task": {
            "needed": True, "kind": "reminder", "text": "поздравить Аню",
            "due": {"day_offset": 1, "hour": 9, "minute": 30}}})
    assert plan is not None and plan.free_task is not None
    assert plan.free_task.kind == l1.FREE_TASK_REMINDER
    assert plan.free_task.text == "поздравить Аню"
    assert plan.free_task.has_due and plan.free_task.is_deferred
    assert (plan.free_task.due_day_offset, plan.free_task.due_hour,
            plan.free_task.due_minute) == (1, 9, 30)


def test_invalid_or_non_ordinary_free_task_is_not_executed():
    bad = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary",
        "free_task": {"needed": True, "kind": "reminder"}})
    assert bad.free_task is None
    paid = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "task", "service_params": {"description": "x"},
        "free_task": {"needed": True, "kind": "reminder", "text": "x"}})
    assert paid.free_task is None


# ── durable store / exactly-once ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_free_directive_is_durable_and_has_no_grant(db):
    result = await md.create_free_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "купить хлеб"}],
        trigger={"kind": "at", "at": NOW + 60}, now=NOW)
    assert result.ok and result.created and result.directive is not None
    directive = result.directive
    assert directive.source_kind == md.SOURCE_FREE
    assert directive.grant_id == ""
    cursor = await db.db.execute("SELECT COUNT(*) AS c FROM action_grants")
    row = await cursor.fetchone()
    assert int(row["c"]) == 0
    assert directive.chat_id == CHAT and directive.next_due_at == NOW + 60


@pytest.mark.asyncio
async def test_deferred_free_task_survives_restart_and_runs_once(db):
    recorder = Recorder()
    created = await md.create_free_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "noop"}],
        trigger={"kind": "at", "at": NOW + 100}, now=NOW)
    first = md.DirectiveRunner(db, executor=recorder, worker_id="first")
    ran = await first.run_due(now=NOW + 100)
    assert len(ran) == 1 and ran[0].ok
    assert len(recorder.calls) == 1
    assert ran[0].state == md.STATE_COMPLETED

    # A fresh process/worker after restart must not execute the same
    # occurrence again: the durable step row/directive state says completed.
    second = md.DirectiveRunner(db, executor=recorder, worker_id="second")
    assert await second.run_due(now=NOW + 500) == []
    assert len(recorder.calls) == 1


@pytest.mark.asyncio
async def test_expired_lease_never_runs_free_step_twice(db):
    """B1: two runners, lease expires while A is still inside the step.

    A already crossed the durable ``executing`` marker. B must resolve the
    step as an honest unknown and never call its executor; A may finish, but
    it can no longer complete/duplicate the step. Exactly one executor run.
    """
    started = asyncio.Event()
    release = asyncio.Event()
    calls = {"A": 0, "B": 0}

    class BlockingExecutor:
        def __init__(self, name):
            self.name = name

        async def __call__(self, step, ctx):
            calls[self.name] += 1
            if self.name == "A":
                started.set()
                await release.wait()
            return {"ok": True, "delivered": True}

    created = await md.create_free_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "loop", "goal": "разбери историю",
                "tools": ["get_recent_history"]}],
        trigger={"kind": "at", "at": NOW}, now=NOW)
    assert created.ok
    runner_a = md.DirectiveRunner(
        db, executor=BlockingExecutor("A"), worker_id="A",
        lease_seconds=1, clock=lambda: NOW)
    task_a = asyncio.create_task(runner_a.run_due(now=NOW))
    await asyncio.wait_for(started.wait(), timeout=5)
    # A owns the step and its durable executing marker is committed. Let the
    # 1-second logical lease expire, then a second worker claims the directive.
    runner_b = md.DirectiveRunner(
        db, executor=BlockingExecutor("B"), worker_id="B",
        lease_seconds=1, clock=lambda: NOW)
    result_b = await runner_b.run_due(now=NOW + 2)
    release.set()
    result_a = await asyncio.wait_for(task_a, timeout=5)

    assert calls == {"A": 1, "B": 0}, calls
    assert len(result_b) == 1
    assert result_b[0].reason_code == md.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN
    assert result_a and result_a[0].state in (md.STATE_FAILED,
                                              md.STATE_COMPLETED)
    # The durable step is terminal and never executes again.
    assert await runner_b.run_due(now=NOW + 10) == []
    assert calls == {"A": 1, "B": 0}


@pytest.mark.asyncio
async def test_store_failure_on_attempt_marker_stays_retryable(db, monkeypatch):
    """R2-B1: transient store failure must not become a false completed row."""
    sender = Sender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    original = md.mark_step_attempt_result
    calls = {"n": 0}

    async def flaky(*args, **kwargs):
        if calls["n"] == 0:
            calls["n"] += 1
            return False, md.REASON_DIRECTIVE_STORE_UNAVAILABLE
        return await original(*args, **kwargs)

    monkeypatch.setattr(md, "mark_step_attempt_result", flaky)
    try:
        result = await free_tasks.submit_plan(
            _plan(_task(text="купить хлеб")), _message(),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert sender.sent == []
        first = await md.get_directive(db, result[free_tasks.DIRECTIVE_ID])
        assert first is not None and first.state == md.STATE_ACTIVE
        assert first.completed_steps == 0
        assert not md.delivery_confirmed(first)

        # The released lease makes the same directive claimable again; the
        # successful attempt delivers exactly once.
        scheduler = md.DirectiveRunner(
            db, executor=executor, worker_id="retry", clock=lambda: NOW)
        ran = await scheduler.run_due(now=NOW + 1)
        assert len(ran) == 1 and ran[0].ok
        final = await md.get_directive(db, result[free_tasks.DIRECTIVE_ID])
        assert final is not None and final.state == md.STATE_COMPLETED
        assert md.delivery_confirmed(final)
        assert len(sender.sent) == 1
        assert await scheduler.run_due(now=NOW + 30) == []
        assert len(sender.sent) == 1
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_foreign_attempt_marker_writes_nothing(db, monkeypatch):
    """R2-B1: lost owner must not complete/skip a step it does not own."""
    sender = Sender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)

    async def foreign(*args, **kwargs):
        return False, md.REASON_DIRECTIVE_STEP_BUSY

    monkeypatch.setattr(md, "mark_step_attempt_result", foreign)
    try:
        result = await free_tasks.submit_plan(
            _plan(_task(text="купить хлеб")), _message(),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert sender.sent == []
        final = await md.get_directive(db, result[free_tasks.DIRECTIVE_ID])
        assert final is not None and final.state == md.STATE_ACTIVE
        row = await md.get_step(
            db, result[free_tasks.DIRECTIVE_ID],
            revision=final.revision, occurrence=0, step_index=0)
        assert row["state"] == md.STEP_RUNNING
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_complete_step_refuses_foreign_running_owner(db):
    """R2-B1: a lost owner cannot overwrite a foreign RUNNING step."""
    created = await md.create_free_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "hello"}],
        trigger={"kind": "at", "at": NOW}, now=NOW)
    directive = created.directive
    claimed, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key="a", worker_id="A", lease_seconds=60, now=NOW,
        free_task=True)
    assert claimed and not reason
    foreign = await md.complete_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        step_state=md.STEP_SKIPPED, reason="stolen", now=NOW,
        expected_worker_id="B")
    assert not foreign.ok
    assert foreign.reason_code == md.REASON_DIRECTIVE_STEP_BUSY
    row = await md.get_step(
        db, directive.directive_id, revision=directive.revision,
        occurrence=0, step_index=0)
    assert row["state"] == md.STEP_RUNNING


@pytest.mark.asyncio
async def test_immediate_create_holds_lease_so_background_cannot_steal(db):
    """R3-B1: create+claim is atomic; background claim_due sees a live lease."""
    started = asyncio.Event()
    release = asyncio.Event()

    class BlockingSender:
        def __init__(self):
            self.sent = []

        async def __call__(self, chat_id, text, reply_to=None):
            self.sent.append((chat_id, text))
            started.set()
            await release.wait()
            return 1

    sender = BlockingSender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    try:
        task = asyncio.create_task(free_tasks.submit_plan(
            _plan(_task(text="сейчас")), _message(),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW))
        await asyncio.wait_for(started.wait(), timeout=5)
        # The directive was inserted already leased by the in-turn worker;
        # the background scheduler cannot claim it while execution is live.
        assert await md.claim_due(db, now=NOW) == []
        release.set()
        result = await asyncio.wait_for(task, timeout=5)
        assert result[free_tasks.SUPPRESS_WRITER] is True
        assert len(sender.sent) == 1
    finally:
        free_tasks.reset()


def test_expired_lease_does_not_suppress_writer():
    """R3-B1: in_progress requires a lease strictly newer than now."""
    live = SimpleNamespace(state=md.STATE_ACTIVE, lease_owner="bg",
                           lease_until=NOW + 1)
    expired = SimpleNamespace(state=md.STATE_ACTIVE, lease_owner="bg",
                              lease_until=NOW - 1)
    assert free_tasks._writer_decision(
        live, delivered_any=False, run_reason="", now=NOW) == (True,
                                                               "in_progress")
    assert free_tasks._writer_decision(
        expired, delivered_any=False, run_reason="directive_no_due",
        now=NOW) == (False, "directive_no_due")


@pytest.mark.asyncio
async def test_partial_confirmed_delivery_suppresses_writer(db):
    """Writer suppression for partials must be backed by a sent part."""
    calls = {"n": 0}

    class FailSecond:
        def __init__(self):
            self.sent = []

        async def __call__(self, chat_id, text, reply_to=None):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("second part failed")
            self.sent.append((chat_id, text))
            return 1

    sender = FailSecond()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    try:
        result = await free_tasks.submit_plan(
            _plan(_task(parts=("часть 1", "часть 2"))), _message(),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.SUPPRESS_WRITER] is True
        assert result[free_tasks.REASON] == "partial_delivery"
        assert len(sender.sent) == 1
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_unknown_without_confirmed_delivery_lets_writer_answer(db):
    """An assumption/unknown with zero confirmed sends must not silence Writer."""
    class UnknownExecutor:
        async def __call__(self, step, ctx):
            return {"ok": False, "reason": "delivery_unknown",
                    "outcome_unknown": True}

    free_tasks.setup(db, executor=UnknownExecutor(), sender=Sender(),
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    try:
        result = await free_tasks.submit_plan(
            _plan(_task(text="сейчас")), _message(),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.SUPPRESS_WRITER] is False
        final = await md.get_directive(db, result[free_tasks.DIRECTIVE_ID])
        assert final is not None and final.state == md.STATE_FAILED
        assert not await free_tasks._delivered_any(db, final)
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_duplicate_submission_is_idempotent(db):
    recorder = Recorder()
    kwargs = dict(
        owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "noop"}],
        trigger={"kind": "at", "at": NOW + 50}, now=NOW)
    first = await md.create_free_directive(db, **kwargs)
    second = await md.create_free_directive(db, **kwargs)
    assert first.ok and second.ok
    assert second.created is False
    assert second.directive.directive_id == first.directive.directive_id
    cursor = await db.db.execute(
        "SELECT COUNT(*) AS c FROM action_directives")
    assert int((await cursor.fetchone())["c"]) == 1
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="once")
    await runner.run_due(now=NOW + 50)
    await runner.run_due(now=NOW + 60)
    assert len(recorder.calls) == 1


@pytest.mark.asyncio
async def test_immediate_delivery_keeps_chat_and_addressed_reply(db):
    sender = Sender()
    runner = await _delivery_runner(db, sender)
    created = await md.create_free_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "Аня, с днём рождения!"}],
        trigger={"kind": "at", "at": NOW}, now=NOW,
        targets={"reply_to_message_id": 9001})
    run = await runner.run_directive(
        created.directive.directive_id, now=NOW)
    assert run.ok and run.state == md.STATE_COMPLETED
    assert sender.sent == [(CHAT, "Аня, с днём рождения!", 9001)]


@pytest.mark.asyncio
async def test_retry_at_next_second_uses_same_immediate_directive(db):
    """Non-blocking: per-turn retry must not create a second immediate send."""
    sender = Sender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    try:
        plan = _plan(_task(text="сейчас"))
        first = await free_tasks.submit_plan(
            plan, _message(), chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        second = await free_tasks.submit_plan(
            plan, _message(), chat_id=CHAT, snapshot=_snapshot(), now=NOW + 1)
        assert first[free_tasks.DIRECTIVE_ID] == \
            second[free_tasks.DIRECTIVE_ID]
        assert second[free_tasks.SUPPRESS_WRITER] is True
        assert second[free_tasks.REASON] == "delivered"
        assert len(sender.sent) == 1
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM action_directives")
        assert int((await cursor.fetchone())["c"]) == 1
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_immediate_clean_failure_does_not_suppress_writer(db):
    """B2: a failed sender without a delivered part must leave Writer work."""

    class FailingSender:
        def __init__(self):
            self.calls = 0

        async def __call__(self, chat_id, text, reply_to=None):
            self.calls += 1
            raise RuntimeError("telegram unavailable")

    sender = FailingSender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    try:
        result = await free_tasks.submit_plan(
            _plan(_task(text="купить хлеб")), _message(),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert result[free_tasks.REASON] == "failed"
        assert sender.calls == 1
        final = await md.get_directive(db, result[free_tasks.DIRECTIVE_ID])
        assert final is not None and final.state == md.STATE_FAILED
        assert not md.delivery_confirmed(final)
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_long_text_is_split_not_truncated_and_newlines_survive(db):
    """B3: 5000 chars reach the delivery splitter; \\n is not collapsed."""
    long_text = ("a" * 99 + "\n") * 49 + "a" * 100  # 5000 chars
    assert len(long_text) == 5000
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary",
        "free_task": {"needed": True, "kind": "reminder",
                      "text": long_text}})
    assert plan is not None and plan.free_task is not None
    assert len(plan.free_task.text) == 5000
    assert "\n" in plan.free_task.text

    sender = Sender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    try:
        result = await free_tasks.submit_plan(
            plan, _message(), chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.SUPPRESS_WRITER] is True
    finally:
        free_tasks.reset()
    assert len(sender.sent) >= 2, sender.sent
    delivered_a = sum(text.count("a") for _, text, _ in sender.sent)
    assert delivered_a == 49 * 99 + 100
    assert any("\n" in text for _, text, _ in sender.sent)


@pytest.mark.asyncio
async def test_composite_parts_are_separate_messages_sent_once(db):
    sender = Sender()
    runner = await _delivery_runner(db, sender)
    created = await md.create_free_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "часть 1"},
               {"action": "deliver", "text": "часть 2"}],
        trigger={"kind": "at", "at": NOW}, now=NOW)
    await runner.run_directive(created.directive.directive_id, now=NOW)
    assert [item[1] for item in sender.sent] == ["часть 1", "часть 2"]
    # Repeat tick: completed directive is never re-sent.
    assert await runner.run_due(now=NOW + 10) == []
    assert len(sender.sent) == 2


# ── paid/sensitive authority is never granted ─────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("steps", [
    [{"action": "behavior", "text": "будь злым", "expires_at": NOW + 500}],
    [{"action": "tool", "tool": "generate_image",
      "arguments": {"prompt": "кот"}}],
    [{"action": "loop", "goal": "нарисуй", "tools": ["generate_image"]}],
    [{"action": "loop", "goal": "модерируй",
      "tools": ["moderate_message"]}],
])
async def test_free_task_refuses_paid_sensitive_and_mutation_steps(db, steps):
    result = await md.create_free_directive(
        db, owner_user_id=USER, chat_id=CHAT, steps=steps,
        trigger={"kind": "at", "at": NOW}, now=NOW)
    assert not result.ok
    assert result.reason_code in (
        md.REASON_DIRECTIVE_FREE_ACTION_INVALID,
        md.REASON_DIRECTIVE_FREE_TOOL_FORBIDDEN)
    cursor = await db.db.execute("SELECT COUNT(*) AS c FROM action_grants")
    assert int((await cursor.fetchone())["c"]) == 0


def test_free_tool_classification_subtracts_paid_and_sensitive():
    assert md.is_free_loop_tool("get_recent_history")
    assert md.is_free_loop_tool("execute_web_search")
    assert not md.is_free_loop_tool("generate_image")
    assert not md.is_free_loop_tool("moderate_message")
    assert not md.is_free_loop_tool("send_external")
    assert not md.is_free_loop_tool("behavior")


# ── adapter used by the real Direct turn ──────────────────────────────────

@pytest.mark.asyncio
async def test_submit_deferred_does_not_suppress_writer_and_immediate_does(
        db, tmp_path):
    sender = Sender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (),
                     clock=lambda: NOW)
    try:
        deferred = await free_tasks.submit_plan(
            _plan(_task(due_day_offset=1, due_hour=12, due_minute=0)),
            _message(), chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert deferred[free_tasks.HANDLED]
        assert deferred[free_tasks.DEFERRED]
        assert not deferred[free_tasks.SUPPRESS_WRITER]
        assert sender.sent == []

        immediate = await free_tasks.submit_plan(
            _plan(_task(text="сейчас")), _message(),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert immediate[free_tasks.HANDLED]
        assert immediate[free_tasks.IMMEDIATE]
        assert immediate[free_tasks.SUPPRESS_WRITER]
        assert sender.sent and sender.sent[0][0] == CHAT
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_analysis_steps_declare_only_free_tools(db):
    free_tasks.setup(
        db, executor=md._default_executor,
        active_tools=lambda chat_id: (
            "get_recent_history", "generate_image", "execute_web_search"),
        clock=lambda: NOW)
    try:
        sample = SimpleNamespace(
            free_task=_task(kind=l1.FREE_TASK_ANALYSIS, text="",
                            goal="разбери историю", capabilities=(
                                "chat_history", "image_generation")),
            capabilities_needed=("chat_history", "image_generation"),
            final_goal="разбери историю")
        steps = await free_tasks.build_steps(
            sample.free_task, sample, chat_id=CHAT)
        assert steps and steps[0]["action"] == "loop"
        assert "get_recent_history" in steps[0]["tools"]
        assert "generate_image" not in steps[0]["tools"]
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_submit_uses_existing_store_and_runner_for_duplicate_event(db):
    sender = Sender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (),
                     clock=lambda: NOW)
    try:
        plan = _plan(_task(due_day_offset=0, due_hour=18, due_minute=0))
        first = await free_tasks.submit_plan(
            plan, _message(), chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        second = await free_tasks.submit_plan(
            plan, _message(), chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert first[free_tasks.DIRECTIVE_ID] == \
            second[free_tasks.DIRECTIVE_ID]
        runner = md.DirectiveRunner(db, executor=executor,
                                    worker_id="free-adapter-test")
        await runner.run_due(now=NOW + 18 * 3600)
        await runner.run_due(now=NOW + 19 * 3600)
        assert len(sender.sent) == 1
    finally:
        free_tasks.reset()
