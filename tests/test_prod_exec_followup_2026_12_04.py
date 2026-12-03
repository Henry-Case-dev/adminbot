"""Production defects from the 2.58.303 live product acceptance.

Evidence: ``plans/features/epic-living-personality/evidence/
product-acceptance-2.58.303.md`` (commit 54c0e7953).  Three reproduced
defects, each with a RED test on the parent release and a GREEN test after
the fix:

* DEF-1 - an interval task "every P, N times" whose duration is N x P lost
  its last occurrence because the last grid slot equalled ``expires_at`` and
  the runner expired the directive at ``ts >= expires_at``.  Interval
  occurrences now get a bounded grace (never longer than one period, and never
  for an occurrence whose following slot already arrived).
* OBS-1 - a multi-run task order settled as ``delivered`` after its first
  occurrence while the directive kept running.  The order now stays
  ``executing`` until the directive is no longer live; a one-shot task still
  settles immediately, and an already delivered multi-run task whose directive
  later expires still settles as delivered (no refund/attention change).
* OBS-2 - "each fact as a separate message" was honoured only on the
  directive path; the direct reply path joined everything into one message.
  The direct path now splits an explicitly requested multi-message answer and
  reuses the same delivery primitive per message.

Real stacks only (SQLite directive/shop stores, real runner, real direct
deliver); fake LLM/Telegram transports stay fakes.
"""
from __future__ import annotations

import pytest
import pytest_asyncio

from services import managed_directives as md
from services import response_extent
from services.database import DatabaseService
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import TaskEffect
from tests.test_shop_agentic_execution import (
    NOW as AGENT_NOW,
    FakeRouter,
    FakeSender,
    LoopLLM,
    _create,
    _final,
    _issue,
)
from tests.test_shop_personality_task_effects import (
    NOW,
    RecordingExecutor,
    Stack,
    _directive_id,
    _task_plan,
    _worker_stack,
)

NOW_TS = int(NOW.timestamp())


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "prod303_followup.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


# ---------------------------------------------------------------------------
# DEF-1 - "every P, N times" must deliver exactly N occurrences
# ---------------------------------------------------------------------------

async def _run_interval(db, *, expires_at: int, ticks: list[int],
                        max_runs: int = 3):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": 60},
        limits={"max_runs": max_runs},
        expires_at=expires_at,
    )
    assert created.ok, created.reason_code
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, now_fn=lambda: AGENT_NOW)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="def1")
    for tick in ticks:
        await runner.run_due(now=tick)
    directive = await md.get_directive(db, created.directive.directive_id)
    return sender, directive


@pytest.mark.asyncio
@pytest.mark.parametrize("expiry_delta", [-1, 0, 1])
async def test_interval_last_occurrence_survives_the_term_boundary(
        db, expiry_delta):
    """Last grid slot 60/120/180; term ends at 180 (+/- boundary)."""
    last_slot = AGENT_NOW + 180
    sender, directive = await _run_interval(
        db,
        expires_at=last_slot + expiry_delta,
        ticks=[AGENT_NOW + 60, AGENT_NOW + 120, AGENT_NOW + 180],
    )
    assert [text for _chat, text, _reply in sender.sent] == ["ТИК"] * 3, (
        "все три запрошенных запуска обязаны доехать, включая последний "
        "слот на границе срока")
    assert directive is not None
    assert directive.state == md.STATE_COMPLETED
    assert directive.run_count == 3


@pytest.mark.asyncio
async def test_interval_occurrence_is_bounded_by_one_period(db):
    """Grace is capped: a slot whose next slot already arrived is expired."""
    last_slot = AGENT_NOW + 180
    sender, directive = await _run_interval(
        db,
        expires_at=last_slot,
        ticks=[AGENT_NOW + 60, AGENT_NOW + 120, AGENT_NOW + 240],
    )
    assert [text for _chat, text, _reply in sender.sent] == ["ТИК"] * 2, (
        "пропущенный слот (следующий уже наступил) не должен запускаться "
        "поздно из-за grace")
    assert directive is not None and directive.state == md.STATE_EXPIRED


def test_interval_expiry_grace_is_bounded_by_the_period():
    from types import SimpleNamespace

    assert md.INTERVAL_EXPIRY_GRACE_SECONDS == 300
    assert md._interval_expiry_grace(
        SimpleNamespace(trigger={"kind": "interval", "every": 60})) == 60
    assert md._interval_expiry_grace(
        SimpleNamespace(trigger={"kind": "interval", "every": 3600})) == 300
    assert md._interval_expiry_grace(
        SimpleNamespace(trigger={"kind": "at", "at": 1})) == 0


async def _run_interval_loop(db, *, expires_at: int, ticks: list[int],
                             max_runs: int = 3):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "пришли тик",
                "tools": ["execute_web_search"]}],
        trigger={"kind": "interval", "every": 60},
        limits={"max_runs": max_runs},
        expires_at=expires_at,
    )
    assert created.ok, created.reason_code
    sender = FakeSender()
    clock = [ticks[0]]
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db,
        llm=LoopLLM([_final("ТИК") for _ in ticks]), now_fn=lambda: clock[0])
    runner = md.DirectiveRunner(db, executor=executor, worker_id="def1-loop")
    for tick in ticks:
        clock[0] = tick
        await runner.run_due(now=tick)
    directive = await md.get_directive(db, created.directive.directive_id)
    return sender, directive


@pytest.mark.asyncio
@pytest.mark.parametrize("expiry_delta", [-1, 0, 1])
async def test_interval_loop_last_occurrence_survives_the_term_boundary(
        db, expiry_delta):
    """The loop gate must honour the same boundary grace as deliver."""
    last_slot = AGENT_NOW + 180
    sender, directive = await _run_interval_loop(
        db,
        expires_at=last_slot + expiry_delta,
        ticks=[AGENT_NOW + 60, AGENT_NOW + 120, AGENT_NOW + 180],
    )
    assert [text for _chat, text, _reply in sender.sent] == ["ТИК"] * 3, (
        "loop-шаг на границе срока не должен терять последний запуск")
    assert directive is not None
    assert directive.state == md.STATE_COMPLETED
    assert directive.run_count == 3


@pytest.mark.asyncio
async def test_interval_loop_genuinely_missed_slot_never_fires(db):
    sender, directive = await _run_interval_loop(
        db,
        expires_at=AGENT_NOW + 180,
        ticks=[AGENT_NOW + 240],
    )
    assert sender.sent == []
    assert directive is not None and directive.state == md.STATE_EXPIRED


@pytest.mark.asyncio
async def test_interval_genuinely_missed_slot_never_fires_with_grace(db):
    """No occurrence ran and the following slot arrived: expire, not late-run."""
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver", "text": "ТИК"}],
        trigger={"kind": "interval", "every": 60},
        limits={"max_runs": 3},
        expires_at=AGENT_NOW + 180,
    )
    assert created.ok, created.reason_code
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, now_fn=lambda: AGENT_NOW)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="def1-miss")
    await runner.run_due(now=AGENT_NOW + 200)
    assert sender.sent == []
    directive = await md.get_directive(db, created.directive.directive_id)
    assert directive is not None and directive.state == md.STATE_EXPIRED


# ---------------------------------------------------------------------------
# OBS-1 - a multi-run task stays executing until the directive completes
# ---------------------------------------------------------------------------

async def _multi_run_order(stack, *, max_runs=2):
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "тик"}],
        trigger={"kind": "interval", "every": 60},
        limits={"max_runs": max_runs})
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "периодическое", "plan": plan},
        duration=0)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK,
                     TaskEffect(db=stack.db, now_fn=lambda: NOW).handler)
    return order, grant, queue, effects, worker


@pytest.mark.asyncio
async def test_multi_run_task_order_stays_executing_until_directive_completes(
        tmp_path):
    stack = await Stack(tmp_path).init()
    order, grant, queue, _effects, worker = await _multi_run_order(stack)
    executor = RecordingExecutor()
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="obs1",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING

        await runner.run_due(now=NOW_TS + 61)
        assert len(executor.calls) == 1
        live = stack.store.get(order.order_id)
        assert live.status is OrderStatus.EXECUTING, (
            "многоразовое поручение не должно становиться «Выполнено» "
            "после первого запуска")
        directive = await md.get_directive(stack.db, _directive_id(
            live.execution_ref))
        assert directive is not None and directive.state == md.STATE_ACTIVE

        await runner.run_due(now=NOW_TS + 121)
        assert len(executor.calls) == 2
        done = stack.store.get(order.order_id)
        assert done.status is OrderStatus.DELIVERED
        final = await md.get_directive(stack.db, _directive_id(
            done.execution_ref))
        assert final is not None and final.state == md.STATE_COMPLETED
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_one_shot_task_still_settles_delivered_immediately(tmp_path):
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "раз"}],
        trigger={"kind": "at", "at": NOW_TS + 60},
        limits={"max_runs": 1})
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "разовое", "plan": plan},
        duration=0)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK,
                     TaskEffect(db=stack.db, now_fn=lambda: NOW).handler)
    executor = RecordingExecutor()
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="obs1-one",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW_TS + 61)
        assert len(executor.calls) == 1
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_multi_run_task_expiring_before_all_runs_is_not_delivered(
        tmp_path):
    """A requested run that never happened must not settle as clean delivery.

    Supersedes the old OBS-1 expectation that a later expiry of a partially
    executed multi-run task was reported as ``delivered``. The performed run
    still never becomes a refund (a free task has no refund), but the order
    now settles with the honest shortfall outcome instead of claiming the
    whole task completed.
    """
    stack = await Stack(tmp_path).init()
    order, grant, queue, _effects, worker = await _multi_run_order(stack)
    executor = RecordingExecutor()
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="obs1-expire",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW_TS + 61)
        assert len(executor.calls) == 1
        live = stack.store.get(order.order_id)
        assert live.status is OrderStatus.EXECUTING
        directive = await md.get_directive(stack.db, _directive_id(
            live.execution_ref))
        assert md.requested_run_shortfall(
            await md.get_directive(stack.db, directive.directive_id)) is False
        await md.expire_directive(stack.db, directive.directive_id,
                                  reason="test_term_end", now=NOW_TS + 62)
        await worker.settle_task_orders()
        settled = stack.store.get(order.order_id)
        assert settled.status is OrderStatus.CANCELLED, (
            "1 of 2 requested runs must not be reported as delivered")
        assert settled.failure_reason == "execution_task_runs_incomplete"
        assert settled.financial_state is not FinancialState.STARS_PAID
        assert settled.refund is None
        # Idempotent: no second settlement and no re-execution.
        assert await worker.settle_task_orders() == []
        assert len(executor.calls) == 1
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


# ---------------------------------------------------------------------------
# OBS-2 - explicit "separate message" request on the direct reply path
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("query", [
    "Пришли три факта о Нептуне. Каждый факт отдельным сообщением.",
    "Отправь это тремя отдельными сообщениями.",
    "Не одним сообщением, а каждое отдельно.",
    "Не одним сообщением, а каждым отдельно.",
    "Пришли без воды тремя отдельными сообщениями.",
    "Без лишних слов пришли тремя отдельными сообщениями.",
    "Не спеши но пришли тремя отдельными сообщениями.",
    "Напиши каждый пункт отдельным сообщением.",
    "Отправляй отдельными сообщениями.",
    "Не одним сообщением, но каждым отдельно",
    "Не одним сообщением, однако каждым отдельно",
    "Не одним сообщением, зато каждым отдельно",
    "Не одним сообщением, но отдельными",
    "Не хочу, чтобы ты присылал отдельными сообщениями, но пришли отдельными",
    "Не хочу, чтобы ты присылал отдельными сообщениями, однако пришли отдельными",
    "Не хочу, чтобы ты присылал отдельными сообщениями, зато пришли отдельными",
    "Пришли отдельными сообщениями, а не одним",
    "Send each fact in a separate message.",
])
def test_explicit_separate_message_request_is_recognised(query):
    assert response_extent.explicit_separate_messages(query) is True


@pytest.mark.parametrize("query", [
    "Пришли это одним сообщением.",
    "Расскажи три факта о Нептуне.",
    "Отправь сообщение в чат.",
    "Не отправляй отдельными сообщениями, пришли одним.",
    "Не нужно отдельными сообщениями — всё одним сообщением.",
    "Без отдельных сообщений, пожалуйста.",
    "Не присылай отдельно, всё одним сообщением.",
    "Пришли тремя фактами, но не отдельными сообщениями.",
    "Не хочу, чтобы ты отправлял отдельными сообщениями.",
    "Не надо, чтобы это было отдельными сообщениями.",
    "Не нужно, чтобы ты делил на отдельные сообщения.",
    "Я не хочу, чтобы ответ приходил отдельными сообщениями.",
    "Не спеши, просто расскажи.",
    "Не знаю, что и сказать.",
    "Без воды, только по делу.",
    "Не одним сообщением, но одним",
    "Не одним сообщением, но не надо отдельными",
    "Не одним сообщением, но, пожалуйста, не надо отдельными",
    "Не одним сообщением, но не надо отдельными сообщениями",
    "Отправь это. А теперь про отдельные сообщения: не надо",
    "Отправь это одним сообщением, а отдельными сообщениями не надо",
    "Пришли одним сообщением. А отдельными сообщениями не надо",
    'Он сказал: "не одним сообщением, но отдельными", но пришли одним',
    "Do not send each fact in a separate message.",
])
def test_ordinary_request_is_not_treated_as_separate(query):
    assert response_extent.explicit_separate_messages(query) is False


class _DirectBot:
    """Telegram shell for ``_send_direct_answer``: records each real send."""

    def __init__(self):
        self.sent: list[str] = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append(str(text))
        return _Sent(7000 + len(self.sent))


class _Sent:
    def __init__(self, message_id):
        self.message_id = message_id


@pytest.mark.asyncio
async def test_direct_answer_separates_paragraphs_when_explicitly_requested():
    from services import direct_chat_service as dcs

    bot = _DirectBot()
    last = await dcs.DirectChatService._send_direct_answer(
        bot, -1001234567890, "факт 1\n\nфакт 2\n\nфакт 3", None,
        separate=True)
    assert bot.sent == ["факт 1", "факт 2", "факт 3"]
    assert last == 7001


@pytest.mark.asyncio
async def test_direct_answer_separates_line_items_when_explicitly_requested():
    from services import direct_chat_service as dcs

    bot = _DirectBot()
    await dcs.DirectChatService._send_direct_answer(
        bot, -1001234567890, "1. факт\n2. факт\n3. факт", None,
        separate=True)
    assert bot.sent == ["1. факт", "2. факт", "3. факт"]


@pytest.mark.asyncio
async def test_direct_answer_without_request_stays_one_message():
    from services import direct_chat_service as dcs

    bot = _DirectBot()
    await dcs.DirectChatService._send_direct_answer(
        bot, -1001234567890, "факт 1\n\nфакт 2", None, separate=False)
    assert len(bot.sent) == 1


@pytest.mark.asyncio
async def test_separate_batch_stops_on_cancellation():
    """The direct turn's cancellation stops the remaining parts."""
    import asyncio
    from services import direct_chat_service as dcs

    class CancellingBot(_DirectBot):
        async def send_message(self, chat_id, text, **kwargs):
            self.sent.append(str(text))
            if len(self.sent) == 2:
                raise asyncio.CancelledError()
            return _Sent(7000 + len(self.sent))

    bot = CancellingBot()
    with pytest.raises(asyncio.CancelledError):
        await dcs.DirectChatService._send_direct_answer(
            bot, -1001234567890, "а\n\nб\n\nв", None, separate=True)
    assert bot.sent == ["а", "б"]


@pytest.mark.asyncio
async def test_separate_batch_stops_after_a_failed_part():
    from services import direct_chat_service as dcs

    class FailingBot(_DirectBot):
        async def send_message(self, chat_id, text, **kwargs):
            self.sent.append(str(text))
            if len(self.sent) == 2:
                return None
            return _Sent(7000 + len(self.sent))

    bot = FailingBot()
    first = await dcs.DirectChatService._send_direct_answer(
        bot, -1001234567890, "а\n\nб\n\nв", None, separate=True)
    assert bot.sent == ["а", "б"]
    assert first == 7001


@pytest.mark.asyncio
async def test_direct_turn_honours_explicit_separate_request_end_to_end(
        tmp_path, monkeypatch):
    """Real Direct turn: explicit request -> several real Telegram sends."""
    from tests.test_p0t_reply_target import _Bot, _plan, _run

    _svc, bot, _db, _msg = await _run(
        tmp_path, monkeypatch,
        plan=_plan(),
        text="Пришли три факта о Нептуне. Каждый факт отдельным сообщением.",
        answer="факт 1\n\nфакт 2\n\nфакт 3",
    )
    assert [item["text"] for item in bot.sent] == [
        "факт 1", "факт 2", "факт 3"]
