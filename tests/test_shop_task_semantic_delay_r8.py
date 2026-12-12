"""SHOP-AGENTIC-EXECUTION-01 r8 — semantic event triggers + delayed terminal.

Three NEEDS_FIXES items from the independent r7 handoff:

1. **R5-J2** — a semantic event request ("when I write about the weather / a
   walk") must be matched by *meaning*, not by a literal ``text_contains``
   substring. The plan carries ``trigger.semantic``; ``notify_event`` asks the
   existing real LLM client, while ``text_contains`` stays the explicit literal
   control.
2. **R4-F3** — a delayed materialization that can no longer fit the accepted
   run count must reach the real terminal order state *and* a buyer-visible
   result, not only raise inside the effect handler.
3. **check/create race** — the reachability check and the durable directive
   creation must use the same instant, otherwise a clock tick between them can
   silently drop the last accepted run.

Only the external LLM/TG edges are faked; the directive store, event rows,
shop orders/worker, grants and settlement are the real durable stack.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from services import managed_directives as md
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import SCHEDULE_STALE, TaskEffect, build_task_effect
from services.shop_task_plan import SHOP_TASK_PLAN_SYSTEM_PROMPT
from tests.test_shop_agentic_execution import (
    CHAT,
    NOW,
    USER,
    _create,
    _issue,
)
from tests.test_shop_personality_task_effects import (
    NOW as SHOP_NOW,
    RecordingExecutor,
    Stack,
    _directive_id,
    _task_plan,
    _worker_stack,
    settings_values,
)

NOW_TS = int(SHOP_NOW.timestamp())


# ── semantic event: test doubles and payloads ────────────────────────────
class ScriptedSemanticLLM:
    """Fake real-LLM edge returning one boolean meaning decision per call."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    async def generate_background(self, messages, *, purpose,
                                  deadline=None):
        self.calls.append({"messages": messages, "purpose": purpose,
                           "deadline": deadline})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _message_event(*, message_id=501, text="льёт дождь, иду в парк",
                   user_id=USER, chat_id=CHAT, kind="message"):
    return {
        "event_key": "msg:%s:%s:%s" % (chat_id, message_id, kind),
        "kind": kind,
        "kinds": [kind],
        "chat_id": chat_id,
        "user_id": user_id,
        "message_id": message_id,
        "has_media": False,
        "media_kind": "",
        "reply_to_bot": False,
        "text": text,
    }


SEMANTIC_CRITERION = "сообщение о погоде или о планах на прогулку"


async def _semantic_directive(db, *, semantic=SEMANTIC_CRITERION,
                              author=USER, text_contains=None):
    grant = await _issue(db)
    trigger = {"kind": "event", "event": "message", "semantic": semantic}
    if author is not None:
        trigger["user_id"] = author
    if text_contains is not None:
        trigger["text_contains"] = text_contains
    return await _create(
        db, grant, steps=[{"action": "deliver", "text": "совет"}],
        trigger=trigger, limits={"max_runs": 3})


@pytest_asyncio.fixture()
async def db(tmp_path):
    from services.database import DatabaseService
    service = DatabaseService(str(tmp_path / "r8.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


# ── R5-J2: semantic meaning, not substring ───────────────────────────────
@pytest.mark.asyncio
async def test_semantic_event_fires_on_meaning_without_literal_word(db):
    """R5-J2: a relevant message without the old substring still schedules.

    The old planner emitted ``text_contains="прогул"``; "льёт дождь, иду в
    парк" never matched it. The model judges the user's condition instead.
    """
    created = await _semantic_directive(db)
    assert created.ok, created.reason_code
    assert created.directive.trigger.get("semantic") == SEMANTIC_CRITERION
    assert "text_contains" not in created.directive.trigger

    llm = ScriptedSemanticLLM([json.dumps({"match": True})])
    notified = await md.notify_event(
        db, _message_event(text="льёт дождь, иду в парк"), now=NOW,
        semantic_llm=llm)
    assert created.directive.directive_id in notified.scheduled
    assert len(llm.calls) == 1
    payload = llm.calls[0]["messages"][1]["content"]
    assert SEMANTIC_CRITERION in payload
    assert "льёт дождь, иду в парк" in payload


@pytest.mark.asyncio
async def test_semantic_event_false_decision_does_not_schedule(db):
    created = await _semantic_directive(db)
    assert created.ok
    llm = ScriptedSemanticLLM([json.dumps({"match": False})])
    notified = await md.notify_event(
        db, _message_event(text="поставь чайник"), now=NOW,
        semantic_llm=llm)
    assert created.directive.directive_id in notified.ignored
    assert notified.scheduled == ()


@pytest.mark.asyncio
async def test_semantic_event_check_error_never_fires(db):
    created = await _semantic_directive(db)
    assert created.ok
    llm = ScriptedSemanticLLM([RuntimeError("provider down")])
    notified = await md.notify_event(
        db, _message_event(text="льёт дождь"), now=NOW, semantic_llm=llm)
    assert notified.scheduled == ()
    assert created.directive.directive_id in notified.ignored


@pytest.mark.asyncio
async def test_semantic_event_without_evaluator_is_skipped(db):
    created = await _semantic_directive(db)
    assert created.ok
    notified = await md.notify_event(
        db, _message_event(text="льёт дождь"), now=NOW)
    assert notified.scheduled == ()
    assert created.directive.directive_id in notified.ignored


@pytest.mark.asyncio
async def test_semantic_event_author_filter_avoids_the_model(db):
    created = await _semantic_directive(db, author=USER)
    assert created.ok
    llm = ScriptedSemanticLLM([json.dumps({"match": True})])
    notified = await md.notify_event(
        db, _message_event(text="льёт дождь", user_id=USER + 1),
        now=NOW, semantic_llm=llm)
    assert notified.scheduled == ()
    assert llm.calls == []


@pytest.mark.asyncio
async def test_duplicate_semantic_event_does_not_reevaluate(db):
    created = await _semantic_directive(db)
    assert created.ok
    llm = ScriptedSemanticLLM([
        json.dumps({"match": True}),
        json.dumps({"match": True}),
    ])
    event = _message_event(message_id=909, text="льёт дождь")
    first = await md.notify_event(
        db, event, now=NOW, semantic_llm=llm)
    second = await md.notify_event(
        db, event, now=NOW + 1, semantic_llm=llm)
    assert first.scheduled == (created.directive.directive_id,)
    assert second.scheduled == ()
    assert created.directive.directive_id in second.duplicates
    assert len(llm.calls) == 1


@pytest.mark.asyncio
async def test_literal_text_contains_control_keeps_working_without_model(db):
    created = await _semantic_directive(
        db, semantic=None, text_contains="прогул")
    assert created.ok
    assert created.directive.trigger.get("text_contains") == "прогул"
    scheduled = await md.notify_event(
        db, _message_event(text="сегодня отличная прогулка"), now=NOW)
    assert created.directive.directive_id in scheduled.scheduled
    missed = await md.notify_event(
        db, _message_event(message_id=502, text="совсем другой текст"),
        now=NOW + 1)
    assert missed.scheduled == ()


@pytest.mark.asyncio
async def test_semantic_trigger_requires_a_nonempty_criterion(db):
    grant = await _issue(db)
    result = await md.create_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "x"}],
        trigger={"kind": "event", "event": "message", "semantic": "   "},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        expires_at=NOW + 3600, limits={"max_runs": 3}, now=NOW)
    assert not result.ok
    assert result.reason_code == md.REASON_DIRECTIVE_INVALID


def test_semantic_parse_accepts_documented_answers():
    assert md._parse_semantic_match('{"match": true}') is True
    assert md._parse_semantic_match('{"match": false}') is False
    assert md._parse_semantic_match("true") is True
    assert md._parse_semantic_match("false") is False
    assert md._parse_semantic_match('{"match": "true"}') is True
    assert md._parse_semantic_match("не уверен") is False
    assert md._parse_semantic_match("") is False


def test_planner_prompt_separates_semantic_from_literal_substring():
    prompt = SHOP_TASK_PLAN_SYSTEM_PROMPT
    assert "semantic" in prompt
    assert "проверяется по смыслу" in prompt
    assert "не используй text_contains для описания темы" in prompt


# ── R4-F3: delayed materialization reaches order + buyer ─────────────────
def _delayed_stale_plan() -> dict:
    # Two 60 s slots fit before ``until`` when the directive is created at
    # ``NOW_TS + 1``: the accepted three runs are no longer reachable.
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": 60,
                 "until": NOW_TS + 120, "misfire": "skip"},
        limits={"max_runs": 3},
    )
    plan["starts_at"] = None
    return plan


@pytest.mark.asyncio
async def test_schedule_stale_reaches_terminal_order_and_buyer_notice(
        tmp_path):
    """R4-F3: effect failure must land in the real order and tell the buyer."""
    from services.shop_execution import (
        ShopEffectRegistry,
        ShopOrderExecuteWorker,
    )
    from services.shop_runtime import TaskJobExecutionQueue

    stack = await Stack(tmp_path, values=settings_values(task=10)).init()
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "три раза", "plan": _delayed_stale_plan()},
        duration=3600)
    assert order.status is OrderStatus.EXECUTING

    queue = TaskJobExecutionQueue(stack.db, stack.grants)
    effects = ShopEffectRegistry()
    stale_effect = TaskEffect(
        db=stack.db,
        now_fn=lambda: datetime.fromtimestamp(NOW_TS + 1, tz=timezone.utc))
    effects.register(ProductKey.TASK, stale_effect.handler)
    notices = []

    async def notifier(failed_order, *, reason, attention):
        notices.append((failed_order.order_id, reason, attention))

    worker = ShopOrderExecuteWorker(
        store=stack.store, orders=stack.orders, grants=stack.grants,
        effects=effects, db=stack.db, now_fn=lambda: SHOP_NOW,
        notifier=notifier)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        assert results[0].reason == "effect:" + SCHEDULE_STALE
        fresh = stack.store.get(order.order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        assert notices == [
            (order.order_id, "effect:" + SCHEDULE_STALE, False)]
        # No directive was created, so nothing can later complete/deliver.
        assert await md.list_by_order(stack.db, order.order_id) == []
    finally:
        worker.close()
        await stack.aclose()


# ── check/create race: one instant for validation and creation ───────────
class SequenceClock:
    """Wall clock that advances only between the effect's own reads."""

    def __init__(self, moments):
        self.moments = list(moments)
        self.last = self.moments[-1] if self.moments else SHOP_NOW
        self.calls = 0

    def __call__(self):
        if not self.moments:
            return self.last
        self.calls += 1
        self.last = self.moments.pop(0)
        return self.last


@pytest.mark.asyncio
async def test_clock_tick_between_check_and_create_cannot_drop_a_run(
        tmp_path):
    """The validated grid must be the persisted grid.

    The clock jumps 121 s after the reachability read (as it could while the
    planner/paid fences run). If creation anchors at the later tick, only one
    of the accepted three slots survives. Sharing one captured instant keeps
    the contract.
    """
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": 120,
                 "until": NOW_TS + 360, "misfire": "skip"},
        limits={"max_runs": 3},
    )
    plan["starts_at"] = None
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "три раза", "plan": plan},
        duration=3600)

    # Base reads the clock once for the check and again for creation; the
    # second read lands past the first slot. The candidate captures one
    # instant and reuses it for both.
    clock = SequenceClock([
        SHOP_NOW,
        SHOP_NOW + timedelta(seconds=121),
        SHOP_NOW + timedelta(seconds=121),
    ])
    effect = TaskEffect(db=stack.db, now_fn=clock)
    ref = await effect.handler(
        order, grant_id=grant, job_id="job", action_key="act")
    directive = await md.get_directive(stack.db, _directive_id(ref))
    assert directive is not None
    # The durable anchor is the validated instant, not the later wall tick.
    assert int(directive.created_at) == NOW_TS

    executor = RecordingExecutor()
    _queue, _effects, worker = await _worker_stack(stack)
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="r8-race",
        settlement=worker.settle_directive)
    try:
        for _ in range(5):
            current = await md.get_directive(stack.db, directive.directive_id)
            if current is None or current.next_due_at is None:
                break
            await runner.run_due(now=current.next_due_at)
        assert len(executor.calls) == 3
        final = await md.get_directive(stack.db, directive.directive_id)
        assert final.state == md.STATE_COMPLETED
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        worker.close()
        await stack.aclose()


# ── the public effect factory keeps the same clock contract ───────────────
def test_build_task_effect_accepts_now_and_order_reader(tmp_path):
    effect = build_task_effect(
        db=None, now_fn=lambda: SHOP_NOW, order_reader=None)
    assert isinstance(effect, TaskEffect)
