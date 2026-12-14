"""FREE-TASK-CANCEL-INTERVAL-04 — cancellable and repeating free tasks.

Contract under test (observable, not implementation details):

* the model's structured ``service_action=cancel`` applies to an already
  created ordinary/deferred free directive and is executed against the SAME
  durable row the scheduler reads (CAS transition; no delivery afterwards);
* the answer is affirmative only when the row really became ``cancelled``;
  "nothing active", "already cancelled" and post-delivery cancels are honest;
* cancellation is scoped to the chat and the requesting user, idempotent,
  and never touches another user's task;
* a requested interval ("каждые 2 минуты, всего 2 раза") is stored as the
  existing durable ``interval`` trigger with the user's own ``repeat`` bound
  and delivered exactly that many times, then completed;
* cancelling an interval mid-series stops all further deliveries;
* the free-task instruction section survives the L1 context budget cap.

Tests drive the real parser, the real free-task adapter, the real durable
directive store and the real scheduler. Only the external Telegram sender is a
test double and time is the existing injectable clock.
"""
from __future__ import annotations

import asyncio
import datetime

import pytest
import pytest_asyncio

from services import chat_clock
from services import direct_l1 as l1
from services import free_tasks
from services import managed_directives as md
from services.database import DatabaseService

NOW = 1_700_000_000
CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 501
OTHER = 777


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "free_cancel_interval.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


def _snapshot(at: int = NOW) -> chat_clock.TimeSnapshot:
    moment = datetime.datetime.fromtimestamp(at, tz=datetime.timezone.utc)
    return chat_clock.TimeSnapshot(
        as_of_utc=moment, local_datetime=moment, weekday="пятница",
        timezone="UTC", utc_offset="+00:00",
        timezone_source="chat", config_version="")


class Message:
    def __init__(self, text: str, *, message_id: int = 77, user_id: int = USER):
        self.text = text
        self.caption = None
        self.message_id = message_id
        self.from_user = type("User", (), {"id": user_id})()
        self.answers: list[str] = []

    async def answer(self, text: str):
        self.answers.append(str(text))


class Sender:
    def __init__(self):
        self.sent = []

    async def __call__(self, chat_id, text, reply_to=None):
        self.sent.append((int(chat_id), str(text), reply_to))
        return 1000 + len(self.sent)


def _setup(db, sender):
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    return md.DirectiveRunner(
        db, executor=executor, worker_id="free-scheduler",
        clock=lambda: NOW)


def _deferred_plan(text="отправь B4", *, day=1, hour=12, minute=0):
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": {
            "needed": True, "kind": "reminder", "text": text,
            "due": {"day_offset": day, "hour": hour, "minute": minute}}})
    assert plan is not None and plan.free_task is not None
    return plan


def _cancel_plan(obligation_id=None):
    """Cancel decision; an identified target when the turn means one task.

    A bare cancel (no obligation id) is only a statement of intent: the server
    never picks a live row for it (an unrelated task must not be cancelled), so
    the tests that cancel a concrete task name it the way the model does from
    the ACTIVE OBLIGATIONS block.
    """
    payload = {"action": "reply", "request_kind": "ordinary", "source": "llm",
               "service_action": "cancel"}
    if obligation_id:
        payload["cancel_target"] = {"kind": "free_task",
                                    "obligation_id": str(obligation_id)}
    plan = l1.normalize_l1_plan(payload)
    assert plan is not None
    return plan


def _interval_plan(every=120, repeat=2, text="пить воду"):
    free_task = {"needed": True, "kind": "reminder", "text": text,
                 "every_seconds": every}
    if repeat is not None:
        free_task["repeat"] = repeat
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": free_task})
    assert plan is not None and plan.free_task is not None
    return plan


# ── D1: structured cancel of a deferred free task ─────────────────────────

@pytest.mark.asyncio
async def test_cancel_deferred_free_task_blocks_scheduled_delivery(db):
    sender = Sender()
    scheduler = _setup(db, sender)
    try:
        created = await free_tasks.submit_plan(
            _deferred_plan(), Message("отправь B4"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert created[free_tasks.HANDLED] and created[free_tasks.DEFERRED]
        directive_id = created[free_tasks.DIRECTIVE_ID]
        pending = await md.get_directive(db, directive_id)
        due = int(pending.next_due_at)

        cancel_message = Message("отмени это поручение", message_id=78)
        cancelled = await free_tasks.submit_plan(
            _cancel_plan(directive_id), cancel_message,
            chat_id=CHAT, now=NOW + 1)
        assert cancelled[free_tasks.HANDLED]
        assert cancelled[free_tasks.SUPPRESS_WRITER] is True
        assert cancelled[free_tasks.REASON] == "cancelled"
        assert cancel_message.answers == [free_tasks.CANCEL_DONE_TEXT]

        final = await md.get_directive(db, directive_id)
        assert final is not None and final.state == md.STATE_CANCELLED

        # The scheduler reads the same durable row: nothing is delivered at the
        # originally requested instant, and a second tick cannot resurrect it.
        await scheduler.run_due(now=due)
        await scheduler.run_due(now=due + 1)
        assert sender.sent == []
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_cancel_without_active_task_is_honest_not_false_success(db):
    sender = Sender()
    _setup(db, sender)
    try:
        plan = _cancel_plan()
        message = Message("отмени напоминание", message_id=80)
        result = await free_tasks.submit_plan(
            plan, message, chat_id=CHAT, now=NOW)
        assert result[free_tasks.HANDLED]
        # The model receives the structured state and answers honestly; code
        # does not freeze a "no active"/"already cancelled" phrase.
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert result[free_tasks.REASON] == "no_active_task"
        assert message.answers == []
        assert result["cancel_state"]["active"] == 0
        assert result["cancel_state"]["latest_state"] == ""
        assert "активных" in l1.build_l2_plan_block(plan)
        assert free_tasks.CANCEL_DONE_TEXT not in message.answers
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_cancel_is_idempotent_and_scoped_to_user_and_chat(db):
    sender = Sender()
    _setup(db, sender)
    try:
        created = await free_tasks.submit_plan(
            _deferred_plan("моё поручение"), Message("моё поручение"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert created[free_tasks.DEFERRED]
        # A different user's task in the same chat must not be affected.
        foreign = await md.create_free_directive(
            db, owner_user_id=OTHER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "чужое поручение"}],
            trigger={"kind": "at", "at": NOW + 7200}, now=NOW)
        assert foreign.ok and foreign.directive is not None
        other_chat = await md.create_free_directive(
            db, owner_user_id=USER, chat_id=OTHER_CHAT,
            steps=[{"action": "deliver", "text": "другой чат"}],
            trigger={"kind": "at", "at": NOW + 7200}, now=NOW)
        assert other_chat.ok and other_chat.directive is not None

        first = Message("отмени", message_id=81)
        assert (await free_tasks.submit_plan(
            _cancel_plan(created[free_tasks.DIRECTIVE_ID]), first,
            chat_id=CHAT, now=NOW + 1)
        )[free_tasks.REASON] == "cancelled"
        assert first.answers == [free_tasks.CANCEL_DONE_TEXT]

        mine = await md.get_directive(db, created[free_tasks.DIRECTIVE_ID])
        assert mine is not None and mine.state == md.STATE_CANCELLED
        assert (await md.get_directive(
            db, foreign.directive.directive_id)).state == md.STATE_ACTIVE
        assert (await md.get_directive(
            db, other_chat.directive.directive_id)).state == md.STATE_ACTIVE

        second = Message("ещё раз отмени", message_id=82)
        again = await free_tasks.submit_plan(
            _cancel_plan(), second, chat_id=CHAT, now=NOW + 2)
        assert again[free_tasks.REASON] == "no_active_task"
        # No active row; the last state is factual context for the model, not a
        # frozen reply. No second cancellation is claimed.
        assert again[free_tasks.SUPPRESS_WRITER] is False
        assert second.answers == []
        assert again["cancel_state"]["latest_state"] == md.STATE_CANCELLED
        assert (await md.get_directive(
            db, foreign.directive.directive_id)).state == md.STATE_ACTIVE
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_cancel_after_delivery_does_not_claim_a_stop(db):
    sender = Sender()
    scheduler = _setup(db, sender)
    try:
        created = await free_tasks.submit_plan(
            _deferred_plan("уже доставлено"), Message("уже доставлено"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        pending = await md.get_directive(db, created[free_tasks.DIRECTIVE_ID])
        due = int(pending.next_due_at)
        await scheduler.run_due(now=due)
        assert len(sender.sent) == 1

        message = Message("отмени это", message_id=83)
        result = await free_tasks.submit_plan(
            _cancel_plan(), message, chat_id=CHAT, now=due + 5)
        assert result[free_tasks.HANDLED]
        assert free_tasks.CANCEL_DONE_TEXT not in message.answers
        assert message.answers == []
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert result["cancel_state"]["latest_state"] == md.STATE_COMPLETED
        final = await md.get_directive(db, created[free_tasks.DIRECTIVE_ID])
        assert final is not None and final.state == md.STATE_COMPLETED
        await scheduler.run_due(now=due + 10)
        assert len(sender.sent) == 1
    finally:
        free_tasks.reset()


# ── D2: requested interval is stored and really repeated ──────────────────

@pytest.mark.asyncio
async def test_interval_free_task_delivers_exactly_requested_runs(db):
    sender = Sender()
    scheduler = _setup(db, sender)
    try:
        result = await free_tasks.submit_plan(
            _interval_plan(every=120, repeat=2, text="каждые 2 минуты"),
            Message("каждые 2 минуты, всего 2 раза"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.DEFERRED]
        directive_id = result[free_tasks.DIRECTIVE_ID]

        stored = await md.get_directive(db, directive_id)
        assert stored is not None
        assert stored.trigger.get("kind") == md.TRIGGER_INTERVAL
        assert int(stored.trigger.get("every")) == 120
        assert int(stored.limits.get("max_runs")) == 2
        assert sender.sent == []

        await scheduler.run_due(now=NOW + 120)
        assert len(sender.sent) == 1
        await scheduler.run_due(now=NOW + 240)
        assert len(sender.sent) == 2
        await scheduler.run_due(now=NOW + 360)
        await scheduler.run_due(now=NOW + 480)
        assert len(sender.sent) == 2
        final = await md.get_directive(db, directive_id)
        assert final is not None and final.state == md.STATE_COMPLETED
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_cancel_interval_mid_series_stops_further_deliveries(db):
    sender = Sender()
    scheduler = _setup(db, sender)
    try:
        result = await free_tasks.submit_plan(
            _interval_plan(every=60, repeat=5, text="серия"),
            Message("каждую минуту, всего 5 раз"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        directive_id = result[free_tasks.DIRECTIVE_ID]
        await scheduler.run_due(now=NOW + 60)
        assert len(sender.sent) == 1

        message = Message("отмени серию", message_id=84)
        cancelled = await free_tasks.submit_plan(
            _cancel_plan(directive_id), message, chat_id=CHAT, now=NOW + 70)
        assert cancelled[free_tasks.REASON] == "cancelled"
        assert message.answers == [free_tasks.CANCEL_DONE_TEXT]
        await scheduler.run_due(now=NOW + 120)
        await scheduler.run_due(now=NOW + 180)
        await scheduler.run_due(now=NOW + 240)
        assert len(sender.sent) == 1
        final = await md.get_directive(db, directive_id)
        assert final is not None and final.state == md.STATE_CANCELLED
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_cancel_during_in_flight_series_blocks_remaining_sends(db):
    """The durable gate between physical sends must honour a concurrent cancel.

    This is the D3 race: a delivery already crossed its claim when the user
    cancels. The confirmation must still be truthful and no further part may
    be sent after the cancelled row commits.
    """
    started = asyncio.Event()
    release = asyncio.Event()

    class BlockingSender:
        def __init__(self):
            self.sent = []

        async def __call__(self, chat_id, text, reply_to=None):
            self.sent.append((int(chat_id), str(text)))
            if len(self.sent) == 1:
                started.set()
                await release.wait()
            return 2000 + len(self.sent)

    sender = BlockingSender()
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    try:
        parts_plan = l1.normalize_l1_plan({
            "action": "reply", "request_kind": "ordinary", "source": "llm",
            "free_task": {"needed": True, "kind": "reminder",
                          "parts": ["часть 1", "часть 2"],
                          "due": {"day_offset": 1, "hour": 12, "minute": 0}}})
        created = await free_tasks.submit_plan(
            parts_plan, Message("две части"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        directive_id = created[free_tasks.DIRECTIVE_ID]
        pending = await md.get_directive(db, directive_id)
        due = int(pending.next_due_at)

        runner = md.DirectiveRunner(
            db, executor=executor, worker_id="race-runner",
            clock=lambda: due)
        running = asyncio.create_task(runner.run_due(now=due))
        await asyncio.wait_for(started.wait(), timeout=5)

        cancel_message = Message("отмени", message_id=85)
        cancelled = await free_tasks.submit_plan(
            _cancel_plan(directive_id), cancel_message,
            chat_id=CHAT, now=due + 1)
        assert cancelled[free_tasks.REASON] == "cancelled"
        assert cancel_message.answers == [free_tasks.CANCEL_DONE_TEXT]

        release.set()
        await asyncio.wait_for(running, timeout=10)
        assert sender.sent == [(CHAT, "часть 1")]
        final = await md.get_directive(db, directive_id)
        assert final is not None and final.state == md.STATE_CANCELLED
    finally:
        free_tasks.reset()


def test_interval_without_user_count_is_indefinite_not_one_off():
    """OWNER-LIMITS-REMOVAL-01: отсутствие общего числа доставок — это
    бессрочное interval-поручение, а не отказ и не one-off."""
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": {"needed": True, "kind": "reminder", "text": "x",
                      "every_seconds": 120}})
    assert plan is not None and plan.free_task is not None
    assert plan.free_task.is_recurring is True
    assert plan.free_task.repeat is None
    assert plan.free_task.is_deferred is True


@pytest.mark.asyncio
async def test_indefinite_interval_is_durable_and_survives_restart(db):
    """Бессрочное interval-поручение: durable-строка без max_runs/expires,
    доставки идут после перезапуска процесса (новый runner) до отмены."""
    sender = Sender()
    scheduler = _setup(db, sender)
    try:
        result = await free_tasks.submit_plan(
            _interval_plan(every=120, repeat=None, text="каждые 2 минуты"),
            Message("каждые 2 минуты"), chat_id=CHAT,
            snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.DEFERRED]
        directive_id = result[free_tasks.DIRECTIVE_ID]
        stored = await md.get_directive(db, directive_id)
        assert stored is not None
        assert stored.trigger.get("kind") == md.TRIGGER_INTERVAL
        assert int(stored.trigger.get("every")) == 120
        assert "max_runs" not in stored.limits
        assert stored.indefinite is True
        assert stored.expires_at is None
        assert sender.sent == []

        await scheduler.run_due(now=NOW + 120)
        assert len(sender.sent) == 1
        # Перезапуск: независимый runner на той же durable-строке продолжает
        # расписание, не теряя и не повторяя доставки.
        executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
        restarted = md.DirectiveRunner(
            db, executor=executor, worker_id="free-scheduler-restart",
            clock=lambda: NOW)
        await restarted.run_due(now=NOW + 240)
        assert len(sender.sent) == 2
        await restarted.run_due(now=NOW + 360)
        assert len(sender.sent) == 3
        final = await md.get_directive(db, directive_id)
        assert final is not None and final.state == md.STATE_ACTIVE
    finally:
        free_tasks.reset()


def test_free_task_instruction_section_survives_context_budget_cap():
    body = "FREE-INSTRUCTION " * 40
    text = ("[СООБЩЕНИЕ]\nпривет\n\n[БЕСПЛАТНОЕ ПОРУЧЕНИЕ]\n" + body)
    out = l1._cap_context(
        text,
        sections_budget=[("СООБЩЕНИЕ", "привет"),
                         ("БЕСПЛАТНОЕ ПОРУЧЕНИЕ", body)],
        budget=40)
    assert body in out
