"""FREE-TASK-INTERVAL-DEDUPE-05 — canonical regression for the 2.58.341 port.

Live 2.58.313 / 2.58.340 F2: the canonical request «каждые 2 минуты, всего
2 раза» produced **four** messages instead of two, because the model emitted two
identical deliver steps *and* ``repeat=2``; the free-task adapter executed every
step in every run, so the explicit user total was multiplied by the duplicate
parts. The same structural rule already protected the paid planner.

This file pins the user-visible contract end to end, independently of the
implementation:

* the canonical free interval request (duplicate identical parts + total 2)
  delivers exactly two messages on the scheduler's virtual time, stores one
  deliver step and finishes ``completed`` — no fifth message later;
* the paid periodic equivalent (real order -> grant -> durable interval
  directive) delivers exactly two occurrences on virtual time and only then
  settles the order delivered.

The real L1 normalizer, the real free-task adapter, the durable directive
store, the real scheduler/runner, the real order/quote/grant path and the real
task effect are exercised. Only the external Telegram sender (free path) and
the step executor (paid path) are doubles, and time is injectable.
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


# ── free interval path ──────────────────────────────────────────────────────


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "free_interval_canonical.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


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


def _snapshot() -> chat_clock.TimeSnapshot:
    moment = datetime.datetime.fromtimestamp(NOW, tz=datetime.timezone.utc)
    return chat_clock.TimeSnapshot(
        as_of_utc=moment, local_datetime=moment, weekday="пятница",
        timezone="UTC", utc_offset="+00:00",
        timezone_source="chat", config_version="")


def _canonical_plan():
    """The structured decision observed for «каждые 2 минуты, всего 2 раза».

    The model repeated the same text in ``parts`` and also set the explicit
    total ``repeat=2``. That shape must not become 2 x 2 deliveries.
    """
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": {"needed": True, "kind": "reminder",
                      "parts": ["СЕРИЯ-313", "СЕРИЯ-313"],
                      "every_seconds": 120, "repeat": 2}})
    assert plan is not None and plan.free_task is not None
    return plan


def _one_off_plan(text="поручение"):
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": {"needed": True, "kind": "reminder",
                      "text": text,
                      "due": {"day_offset": 1, "hour": 12, "minute": 0}}})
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


def _setup_free(db, sender):
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    return md.DirectiveRunner(
        db, executor=executor, worker_id="free-canonical",
        clock=lambda: NOW)


@pytest.mark.asyncio
async def test_canonical_free_interval_delivers_exactly_two(db):
    sender = Sender()
    scheduler = _setup_free(db, sender)
    try:
        message = Message(
            "каждые 2 минуты, всего 2 раза, присылай СЕРИЯ-313")
        result = await free_tasks.submit_plan(
            _canonical_plan(), message, chat_id=CHAT,
            snapshot=_snapshot(), now=NOW)
        assert result[free_tasks.HANDLED]
        assert result[free_tasks.DEFERRED]
        directive_id = result[free_tasks.DIRECTIVE_ID]

        # One stored deliver step: repetition belongs to the interval trigger
        # and its explicit total, never to duplicate steps.
        stored = await md.get_directive(db, directive_id)
        assert stored is not None
        assert stored.steps == (
            {"action": "deliver", "text": "СЕРИЯ-313"},)
        assert int(stored.limits.get("max_runs")) == 2
        assert int(stored.trigger.get("every")) == 120

        for offset in (120, 240, 360, 480):
            await scheduler.run_due(now=NOW + offset)

        delivered = [text for _chat, text, _reply in sender.sent]
        assert delivered == ["СЕРИЯ-313", "СЕРИЯ-313"], (
            "«всего 2 раза» is exactly two deliveries")
        final = await md.get_directive(db, directive_id)
        assert final is not None and final.state == md.STATE_COMPLETED
        assert final.run_count == 2
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_live_obligation_reference_reaches_the_planner_as_data(db):
    """The model can only name a target it was actually shown.

    The structured ``obligation_id`` rendered into the L1 context is the same
    reference the executor resolves; with nothing live the context payload is
    unchanged (no empty section).
    """
    sender = Sender()
    _setup_free(db, sender)
    try:
        created = await free_tasks.submit_plan(
            _canonical_plan(), Message("напоминание"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        directive_id = created[free_tasks.DIRECTIVE_ID]

        rendered = await free_tasks.render_active_obligations(
            db=db, chat_id=CHAT, owner_user_id=USER)
        assert f"obligation_id={directive_id}" in rendered
        assert "бесплатное поручение" in rendered

        header = f"[{l1.ACTIVE_OBLIGATIONS_SECTION}]\n"
        context = l1.build_l1_context(
            query="отмени это", active_obligations=rendered)
        assert header in context
        assert f"obligation_id={directive_id}" in context
        # Empty store: no extra section, existing payload unchanged. The
        # addendum prose names the block, so only the rendered header counts.
        empty = l1.build_l1_context(query="отмени это")
        assert header not in empty

        # The rendered id is a real target: the executor resolves exactly it.
        plan = l1.normalize_l1_plan({
            "action": "reply", "request_kind": "ordinary", "source": "llm",
            "service_action": "cancel",
            "cancel_target": {"kind": "free_task",
                              "obligation_id": directive_id}})
        message = Message("отмени напоминание", message_id=90)
        result = await free_tasks.submit_plan(
            plan, message, chat_id=CHAT, now=NOW + 5)
        assert result[free_tasks.REASON] == "cancelled"
        assert result[free_tasks.DIRECTIVE_ID] == directive_id
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_concurrent_cancel_win_is_reported_as_already_cancelled(
        db, monkeypatch):
    """A cancel that loses the race must not claim it performed the stop.

    The target is resolved while the row is still live; another actor cancels
    the same obligation before the CAS. ``cancel_directive`` then finds the row
    already in the target state (an idempotent, no-write success). The turn
    must report "already cancelled", never a fresh cancellation it did not
    perform.
    """
    sender = Sender()
    _setup_free(db, sender)
    try:
        created = await free_tasks.submit_plan(
            _one_off_plan(), Message("поставь поручение", message_id=70),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        directive_id = created[free_tasks.DIRECTIVE_ID]
        stale = await md.get_directive(db, directive_id)
        assert stale is not None and stale.state == md.STATE_ACTIVE

        async def _stale_get(_db, _directive_id, *args, **kwargs):
            return stale

        # The target read happened before the other actor's cancel.
        monkeypatch.setattr(md, "get_directive", _stale_get)

        winner = await md.cancel_directive(
            db, directive_id, expected_generation=stale.generation,
            actor_user_id=USER, actor_source="direct_chat",
            reason="user_cancelled", now=NOW + 1)
        assert winner.ok and winner.directive is not None
        assert winner.directive.state == md.STATE_CANCELLED

        message = Message("отмени это", message_id=71)
        result = await free_tasks.submit_plan(
            _cancel_plan(directive_id), message, chat_id=CHAT, now=NOW + 2)
        assert result[free_tasks.REASON] == "already_cancelled"
        assert message.answers == [free_tasks.CANCEL_ALREADY_TEXT]
        assert free_tasks.CANCEL_DONE_TEXT not in message.answers
    finally:
        free_tasks.reset()


# ── wrong-target protection (live 2.58.341 duplicate-cancel defect) ────────


@pytest.mark.asyncio
async def test_duplicate_cancel_of_terminal_target_spares_unrelated_live_task(
        db):
    """Live F1: re-cancelling an already-cancelled reminder cancelled «цветы».

    The terminal target is absent from the ACTIVE OBLIGATIONS list, so the plan
    can only be a generic cancel. The server must not treat the only live
    obligation as the target: it asks, the unrelated reminder stays active and
    no false "Поручение отменено" is produced.
    """
    sender = Sender()
    _setup_free(db, sender)
    try:
        backup = await free_tasks.submit_plan(
            _one_off_plan("бэкап"), Message("напомни про бэкап"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        backup_id = backup[free_tasks.DIRECTIVE_ID]
        first = await free_tasks.submit_plan(
            _cancel_plan(backup_id), Message("отмени бэкап", message_id=60),
            chat_id=CHAT, now=NOW + 1)
        assert first[free_tasks.REASON] == "cancelled"

        flowers = await free_tasks.submit_plan(
            _one_off_plan("цветы"), Message("напомни про цветы",
                                            message_id=61),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW + 2)
        flowers_id = flowers[free_tasks.DIRECTIVE_ID]

        plan = _cancel_plan()
        message = Message("отмени ещё раз напоминание про бэкап",
                          message_id=62)
        result = await free_tasks.submit_plan(
            plan, message, chat_id=CHAT, now=NOW + 3)

        assert result[free_tasks.REASON] == "needs_clarification"
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert message.answers == [], "no false 'Поручение отменено'"
        state = result["cancel_state"]
        assert state["outcome"] == "needs_clarification"
        assert state["active"] == 1
        block = l1.build_l2_plan_block(plan)
        assert "отмена НЕ выполнена" in block

        assert (await md.get_directive(db, backup_id)).state \
            == md.STATE_CANCELLED
        assert (await md.get_directive(db, flowers_id)).state \
            == md.STATE_ACTIVE
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_generic_cancel_with_one_live_task_does_not_guess(db):
    """A bare cancel never selects the only live row by itself."""
    sender = Sender()
    _setup_free(db, sender)
    try:
        created = await free_tasks.submit_plan(
            _one_off_plan("единственное"), Message("напомни"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        directive_id = created[free_tasks.DIRECTIVE_ID]

        message = Message("отмени", message_id=63)
        result = await free_tasks.submit_plan(
            _cancel_plan(), message, chat_id=CHAT, now=NOW + 1)

        assert result[free_tasks.REASON] == "needs_clarification"
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert message.answers == []
        assert result["cancel_state"]["active"] == 1
        assert (await md.get_directive(db, directive_id)).state \
            == md.STATE_ACTIVE
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_explicit_terminal_target_reports_already_cancelled(db):
    """An explicitly named terminal target is answered honestly, never re-cancelled."""
    sender = Sender()
    _setup_free(db, sender)
    try:
        backup = await free_tasks.submit_plan(
            _one_off_plan("бэкап"), Message("напомни про бэкап"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        backup_id = backup[free_tasks.DIRECTIVE_ID]
        await free_tasks.submit_plan(
            _cancel_plan(backup_id), Message("отмени бэкап", message_id=64),
            chat_id=CHAT, now=NOW + 1)
        flowers = await free_tasks.submit_plan(
            _one_off_plan("цветы"), Message("напомни про цветы",
                                            message_id=65),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW + 2)
        flowers_id = flowers[free_tasks.DIRECTIVE_ID]

        message = Message("отмени напоминание про бэкап", message_id=66)
        result = await free_tasks.submit_plan(
            _cancel_plan(backup_id), message, chat_id=CHAT, now=NOW + 3)

        assert result[free_tasks.REASON] == "already_cancelled"
        assert message.answers == [free_tasks.CANCEL_ALREADY_TEXT]
        assert free_tasks.CANCEL_DONE_TEXT not in message.answers
        assert (await md.get_directive(db, flowers_id)).state \
            == md.STATE_ACTIVE
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_one_live_clarification_uses_terminal_record_not_live_row(db):
    """The only live obligation is never described as historical/not active.

    Live review of 31530175a: the "last record" fact used the newest free row
    of ANY state, i.e. the sole live obligation, and the plan block said
    «активно (историческая запись, не активное поручение)». The fact must come
    from the newest TERMINAL row (or be absent).
    """
    sender = Sender()
    _setup_free(db, sender)
    try:
        old = await free_tasks.submit_plan(
            _one_off_plan("бэкап"), Message("напомни про бэкап"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        old_id = old[free_tasks.DIRECTIVE_ID]
        await free_tasks.submit_plan(
            _cancel_plan(old_id), Message("отмени бэкап", message_id=68),
            chat_id=CHAT, now=NOW + 1)

        live = await free_tasks.submit_plan(
            _one_off_plan("цветы"), Message("напомни про цветы",
                                            message_id=69),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW + 2)
        live_id = live[free_tasks.DIRECTIVE_ID]

        plan = _cancel_plan()
        message = Message("отмени напоминание", message_id=70)
        result = await free_tasks.submit_plan(
            plan, message, chat_id=CHAT, now=NOW + 3)

        assert result[free_tasks.REASON] == "needs_clarification"
        state = result["cancel_state"]
        assert state["active"] == 1
        # The last-record fact is the terminal row, never the live obligation.
        assert state["latest_state"] == md.STATE_CANCELLED

        block = l1.build_l2_plan_block(plan)
        assert "отменено (историческая запись" in block
        assert "активно (историческая запись" not in block
        assert (await md.get_directive(db, live_id)).state == md.STATE_ACTIVE
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_one_live_clarification_without_terminal_history_has_no_claim(
        db):
    """With no terminal record the block makes no history claim at all."""
    sender = Sender()
    _setup_free(db, sender)
    try:
        live = await free_tasks.submit_plan(
            _one_off_plan("единственное"), Message("напомни"),
            chat_id=CHAT, snapshot=_snapshot(), now=NOW)
        live_id = live[free_tasks.DIRECTIVE_ID]

        plan = _cancel_plan()
        message = Message("отмени", message_id=71)
        result = await free_tasks.submit_plan(
            plan, message, chat_id=CHAT, now=NOW + 1)

        state = result["cancel_state"]
        assert state["active"] == 1
        assert state["latest_state"] == ""
        block = l1.build_l2_plan_block(plan)
        assert "историческая запись" not in block
        assert "отмена НЕ выполнена" in block
        assert (await md.get_directive(db, live_id)).state == md.STATE_ACTIVE
    finally:
        free_tasks.reset()


@pytest.mark.asyncio
async def test_generic_cancel_never_stops_a_live_paid_order(tmp_path):
    """A bare cancel must not cancel a live paid shop obligation either.

    The same seam owns shop-order directives. Without an identified target a
    generic cancel now asks instead of stopping a purchased task.
    """
    from services.shop_orders import OrderStatus
    from tests.test_shop_panel import BUYER as SHOP_BUYER
    from tests.test_shop_panel import CHAT as SHOP_CHAT
    from tests.test_shop_personality_task_effects import (
        NOW as SHOP_NOW,
        Stack,
        _make_task,
        _task_plan,
    )

    stack = await Stack(tmp_path).init()
    try:
        payload = _task_plan(
            steps=[{"action": "deliver", "text": "PAID-ORDER"}],
            trigger={"kind": "at", "at": int(SHOP_NOW.timestamp()) + 60})
        order, _grant, ref = await _make_task(stack, payload)
        directive_id = ref.split(":", 2)[-1]

        sender = Sender()
        executor = md.build_tool_executor(
            None, bot=None, sender=sender, db=stack.db)
        free_tasks.setup(stack.db, executor=executor, sender=sender,
                         active_tools=lambda chat_id: (), clock=lambda: NOW)
        message = Message("отмени", message_id=67, user_id=SHOP_BUYER)
        result = await free_tasks.submit_plan(
            _cancel_plan(), message, chat_id=SHOP_CHAT, now=NOW + 1)

        assert result[free_tasks.REASON] == "needs_clarification"
        assert result[free_tasks.SUPPRESS_WRITER] is False
        assert message.answers == []
        assert (await md.get_directive(stack.db, directive_id)).state \
            == md.STATE_ACTIVE
        assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING
    finally:
        free_tasks.reset()
        await stack.db.close()
        stack.store.close()


# ── paid periodic equivalent ───────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    """Pin the grants wall-clock seam to the ``NOW`` calendar used above."""
    from tests.support.grant_clock import grant_clock
    moment = datetime.datetime.fromtimestamp(NOW, tz=datetime.timezone.utc)
    with grant_clock(moment):
        yield


@pytest.mark.asyncio
async def test_canonical_paid_interval_delivers_exactly_two(tmp_path):
    from services import action_grants as grants
    from services.shop_catalog import ProductKey
    from services.shop_orders import OrderStatus
    from services.shop_task_effect import TaskEffect
    from tests.test_shop_personality_task_effects import (
        NOW as SHOP_NOW,
        RecordingExecutor,
        Stack,
        _directive_id,
        _task_plan,
        _worker_stack,
    )

    period = 120
    runs = 2
    activation = int(SHOP_NOW.timestamp())
    creation_ts = activation + 10     # checkout -> plan materialization lag
    term_end = activation + period * runs

    stack = await Stack(tmp_path).init()
    try:
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "СЕРИЯ-313"}],
            trigger={"kind": "interval", "every": period},
            limits={"max_runs": runs},
            expires_at=term_end)
        order, grant_id = await stack.order(
            ProductKey.TASK,
            target={"text": "каждые 2 минуты, всего 2 раза", "plan": plan},
            duration=period * runs)
        effect = TaskEffect(
            db=stack.db,
            now_fn=lambda: datetime.datetime.fromtimestamp(
                creation_ts, tz=datetime.timezone.utc))
        ref = await effect.handler(
            order, grant_id=grant_id, job_id="job", action_key="act")
        directive_id = _directive_id(ref)
        directive = await md.get_directive(stack.db, directive_id)
        assert directive is not None
        assert int(directive.limits.get("max_runs")) == runs

        executor = RecordingExecutor()
        _queue, _effects, worker = await _worker_stack(stack)
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="paid-canonical",
            settlement=worker.settle_directive)
        try:
            ticks = [creation_ts + period * index
                     for index in range(1, runs + 1)]
            await runner.run_due(now=ticks[0])
            assert len(executor.calls) == 1
            await runner.run_due(now=ticks[1])
            assert len(executor.calls) == 2, (
                "the paid series delivers exactly its two occurrences")
            # Nothing beyond the explicit total.
            await runner.run_due(now=ticks[1] + period * 5)
            assert len(executor.calls) == 2
        finally:
            if worker is not None:
                worker.close()

        final = await md.get_directive(stack.db, directive_id)
        assert final is not None and final.state == md.STATE_COMPLETED
        assert final.run_count == runs
        settled = stack.store.get(order.order_id)
        assert settled.status is OrderStatus.DELIVERED
    finally:
        await stack.db.close()
        stack.store.close()
