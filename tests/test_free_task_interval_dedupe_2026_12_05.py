"""F2/F1 corrective after live acceptance 2.58.313 (2026-12-05).

Live defect F2: the canonical request «каждые 2 минуты, всего 2 раза» produced
two structurally identical deliver steps **and** ``max_runs=2``; the free-task
adapter delivered both steps in every run, so the user received four messages
instead of the requested two.

Contract under test (observable, not implementation details):

* an explicit total count (``repeat``) is the number of deliveries for the
  whole series; identical duplicate deliver steps are one message, not a
  repetition, and cannot multiply that count;
* a recurring task whose normalized plan still needs several *distinct*
  messages per occurrence is ambiguous: it fails closed with a clarification
  (no directive, no sends) instead of silently multiplying repeat × parts;
* one-off duplicate delivery text is normalized to one message;
* a cancel request with no active task receives the structured state
  (``active=0`` plus the last free directive state) and lets the model answer
  honestly, instead of a historical ``already cancelled`` claim.

The real L1 normalizer, the real free-task adapter, the durable directive
store and the real scheduler are used. Only the external Telegram sender is a
double and time is the injectable clock.
"""
from __future__ import annotations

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
USER = 501


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "free_interval_dedupe.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


def _snapshot() -> chat_clock.TimeSnapshot:
    moment = datetime.datetime.fromtimestamp(NOW, tz=datetime.timezone.utc)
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


def _interval_plan(*, parts=(), text="", every=120, repeat=2):
    payload = {"needed": True, "kind": "reminder",
               "every_seconds": every, "repeat": repeat}
    if parts:
        payload["parts"] = list(parts)
    else:
        payload["text"] = text or "СЕРИЯ-313"
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": payload})
    assert plan is not None and plan.free_task is not None
    return plan


def _one_off_plan(*, parts=(), text=""):
    payload = {"needed": True, "kind": "reminder",
               "due": {"day_offset": 1, "hour": 12, "minute": 0}}
    if parts:
        payload["parts"] = list(parts)
    else:
        payload["text"] = text
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": payload})
    assert plan is not None and plan.free_task is not None
    return plan


def _cancel_plan(obligation_id=None):
    payload = {"action": "reply", "request_kind": "ordinary", "source": "llm",
               "service_action": "cancel"}
    if obligation_id:
        payload["cancel_target"] = {"kind": "free_task",
                                    "obligation_id": str(obligation_id)}
    plan = l1.normalize_l1_plan(payload)
    assert plan is not None
    return plan


# ── F2: one deliver step per occurrence, repeat = total deliveries ─────────


@pytest.mark.asyncio
async def test_duplicate_parts_are_collapsed_to_one_deliver_step(db):
    sender = Sender()
    _setup(db, sender)
    try:
        result = await free_tasks.submit_plan(
            _interval_plan(parts=["СЕРИЯ-313", "СЕРИЯ-313"], repeat=2),
            Message("каждые 2 минуты, всего 2 раза"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.DEFERRED]
        stored = await md.get_directive(db, result[free_tasks.DIRECTIVE_ID])
        assert stored is not None
        assert stored.steps == (
            {"action": "deliver", "text": "СЕРИЯ-313"},)
        assert int(stored.limits.get("max_runs")) == 2
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_duplicate_parts_with_repeat_deliver_exactly_n_total(db):
    """RED on 2.58.313: two identical steps × two runs = four messages."""
    sender = Sender()
    scheduler = _setup(db, sender)
    try:
        result = await free_tasks.submit_plan(
            _interval_plan(parts=["СЕРИЯ-313", "СЕРИЯ-313"], repeat=2),
            Message("каждые 2 минуты, всего 2 раза"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        directive_id = result[free_tasks.DIRECTIVE_ID]

        await scheduler.run_due(now=NOW + 120)
        await scheduler.run_due(now=NOW + 240)
        await scheduler.run_due(now=NOW + 360)
        await scheduler.run_due(now=NOW + 480)

        delivered = [text for _chat, text, _reply in sender.sent]
        assert delivered == ["СЕРИЯ-313", "СЕРИЯ-313"]
        final = await md.get_directive(db, directive_id)
        assert final is not None and final.state == md.STATE_COMPLETED
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_repeat_one_delivers_once(db):
    sender = Sender()
    scheduler = _setup(db, sender)
    try:
        result = await free_tasks.submit_plan(
            _interval_plan(parts=["ОДИН-РАЗ", "ОДИН-РАЗ"], repeat=1),
            Message("каждые 2 минуты, всего 1 раз"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        directive_id = result[free_tasks.DIRECTIVE_ID]
        await scheduler.run_due(now=NOW + 120)
        await scheduler.run_due(now=NOW + 240)
        assert [text for _chat, text, _reply in sender.sent] == ["ОДИН-РАЗ"]
        final = await md.get_directive(db, directive_id)
        assert final is not None and final.state == md.STATE_COMPLETED
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_one_off_duplicate_parts_are_one_message(db):
    sender = Sender()
    scheduler = _setup(db, sender)
    try:
        result = await free_tasks.submit_plan(
            _one_off_plan(parts=["СООБЩЕНИЕ", "СООБЩЕНИЕ"]),
            Message("отправь СООБЩЕНИЕ"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        pending = await md.get_directive(db, result[free_tasks.DIRECTIVE_ID])
        await scheduler.run_due(now=int(pending.next_due_at))
        assert [text for _chat, text, _reply in sender.sent] == ["СООБЩЕНИЕ"]
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_recurring_distinct_parts_fail_closed_with_clarification(db):
    """repeat is the total; several distinct messages per run would multiply."""
    sender = Sender()
    _setup(db, sender)
    try:
        before = await md.list_directives(
            db, owner_user_id=USER, limit=200)
        message = Message("каждые 2 минуты присылай A и B, всего 2 раза")
        result = await free_tasks.submit_plan(
            _interval_plan(parts=["A", "B"], repeat=2), message,
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        after = await md.list_directives(
            db, owner_user_id=USER, limit=200)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.REASON] == "ambiguous_plan"
        assert message.answers, "the user must get a clarification, not silence"
        assert len(after) == len(before), "no directive may be created"
        assert sender.sent == []
    finally:
        free_tasks.reset()


# ── F1: structured no-active state instead of a historical claim ───────────


@pytest.mark.asyncio
async def test_no_active_after_a_past_cancel_exposes_structured_state(db):
    sender = Sender()
    _setup(db, sender)
    try:
        created = await free_tasks.submit_plan(
            _one_off_plan(text="прошлое поручение"),
            Message("поставь поручение"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        first = Message("отмени это", message_id=81)
        # The setup cancel names the task: a bare cancel never picks a row.
        cancelled = await free_tasks.submit_plan(
            _cancel_plan(created[free_tasks.DIRECTIVE_ID]), first,
            chat_id=CHAT, now=NOW + 1)
        assert cancelled[free_tasks.REASON] == "cancelled"

        # No active task now. The historical cancellation is a fact, not an
        # answer: the model receives the state and formulates the reply.
        plan = _cancel_plan()
        second = Message("отмени все активные поручения", message_id=82)
        result = await free_tasks.submit_plan(
            plan, second, chat_id=CHAT, now=NOW + 2)

        assert result[free_tasks.HANDLED]
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert second.answers == [], "no canned historical 'already cancelled'"
        state = result["cancel_state"]
        assert state["active"] == 0
        assert state["latest_state"] == md.STATE_CANCELLED

        block = l1.build_l2_plan_block(plan)
        assert "активных" in block
        assert "отмен" in block

        final = await md.get_directive(db, created[free_tasks.DIRECTIVE_ID])
        assert final is not None and final.state == md.STATE_CANCELLED
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_no_active_without_history_exposes_empty_state(db):
    sender = Sender()
    _setup(db, sender)
    try:
        plan = _cancel_plan()
        message = Message("отмени поручение", message_id=83)
        result = await free_tasks.submit_plan(
            plan, message, chat_id=CHAT, now=NOW)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert message.answers == []
        state = result["cancel_state"]
        assert state["active"] == 0
        assert state["latest_state"] == ""
        block = l1.build_l2_plan_block(plan)
        assert "активных" in block
    finally:
        free_tasks.reset()
