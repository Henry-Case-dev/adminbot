"""Production defects from the 2.58.302 live acceptance (P1/P2/P3).

These are characterization tests on the real durable stacks (SQLite directive
store, real shop worker, real plan compiler); only the LLM and Telegram sender
are fakes.  Each test reproduces a live defect before the fix:

* P1 вЂ” a plan that explicitly asks for "each fact in a separate message" must
  actually deliver several messages, not one joined bubble;
* P2 вЂ” an accepted FREE task scheduled "in 1-2 minutes" must not silently
  expire and cancel itself at the instant it becomes due;
* P3 вЂ” "current time" must come from the server clock resolved into the chat's
  timezone, never from a web-search result, and a plan must never adopt a
  timezone produced by the model/search.
"""
from __future__ import annotations

import json
import zoneinfo
from datetime import datetime, timezone

import pytest
import pytest_asyncio

from services import managed_directives as md
from services import shop_task_plan as planner
from services.database import DatabaseService
from services.llm_client import LLMChatResult
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import TaskEffect
from tests.test_shop_agentic_execution import (
    CHAT as AGENT_CHAT,
    NOW as AGENT_NOW,
    FakeRouter,
    FakeSender,
    LoopLLM,
    USER,
    _create,
    _final,
    _issue,
)
from tests.test_shop_personality_task_effects import (
    NOW,
    RecordingExecutor,
    ScriptedLLM,
    Stack,
    TOOLS,
    _worker_stack,
    settings_values,
)

NOW_TS = int(NOW.timestamp())


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "prod258302.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


# ---------------------------------------------------------------------------
# P1 вЂ” explicit plan for separate messages must deliver several messages
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deliver_text_list_sends_each_item_as_separate_message(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver",
                "text": ["С„Р°РєС‚ Рѕ Р›СѓРЅРµ 1", "С„Р°РєС‚ Рѕ Р›СѓРЅРµ 2", "С„Р°РєС‚ Рѕ Р›СѓРЅРµ 3"]}])
    assert created.ok, created.reason_code
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, now_fn=lambda: AGENT_NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="p1-multi").run_once(now=AGENT_NOW)
    assert result.ok, result.reason_code
    assert [text for _chat, text, _reply in sender.sent] == [
        "С„Р°РєС‚ Рѕ Р›СѓРЅРµ 1", "С„Р°РєС‚ Рѕ Р›СѓРЅРµ 2", "С„Р°РєС‚ Рѕ Р›СѓРЅРµ 3"]
    assert len({chat for chat, _text, _reply in sender.sent}) == 1
    # Every delivery produced its own real Telegram message id.
    final = await md.get_directive(db, created.directive.directive_id)
    step_rows = await md._prior_step_results(
        db, created.directive.directive_id, revision=final.revision,
        occurrence=0, before_index=1)
    assert step_rows and len(step_rows[0].get("message_ids") or []) == 3


@pytest.mark.asyncio
async def test_compiler_accepts_deliver_text_list(db):
    plan = planner.parse_plan(
        {"steps": [{"action": "deliver", "text": ["РѕРґРёРЅ", "РґРІР°"]}],
         "trigger": {"kind": "at", "at": NOW_TS + 60},
         "limits": {"max_runs": 1}},
        allowed_tools={"execute_web_search"}, now=NOW_TS)
    assert plan is not None
    assert plan["steps"][0]["text"] == ["РѕРґРёРЅ", "РґРІР°"]


# ---------------------------------------------------------------------------
# P2 вЂ” accepted-at order must not expire at its own due time
# ---------------------------------------------------------------------------

def test_at_plan_default_expiry_does_not_precede_due_time():
    due = NOW_TS + 120
    plan = planner.parse_plan(
        {"steps": [{"action": "deliver", "text": "РџР РћР’Р•Р РљРђ"}],
         "trigger": {"kind": "at", "at": due},
         "limits": {"max_runs": 1}},
        allowed_tools={"execute_web_search"}, now=NOW_TS,
        default_expires_at=due)
    assert plan is not None
    assert plan["trigger"]["at"] == due
    expires = plan.get("expires_at")
    assert expires is None or int(expires) > due, (
        "an at-trigger bound must not end at/before its only occurrence")


@pytest.mark.asyncio
async def test_accepted_free_at_order_with_duration_delivers_not_cancelled(
        tmp_path):
    """Live P2: accepted "in two minutes" became РћС‚РјРµРЅРµРЅРѕ with no delivery."""
    stack = await Stack(tmp_path).init()
    text = "С‡РµСЂРµР· РґРІРµ РјРёРЅСѓС‚С‹ РЅР°РїРёС€Рё РџР РћР’Р•Р РљРђ"
    compile_order, _grant = await stack.order(
        ProductKey.TASK, target={"text": text}, duration=120)
    payload = {"steps": [{"action": "deliver", "text": "РџР РћР’Р•Р РљРђ"}],
               "trigger": {"kind": "at", "at": NOW_TS + 120},
               "limits": {"max_runs": 1}}
    plan = await planner.compile_plan(
        llm=ScriptedLLM(json.dumps(payload, ensure_ascii=False)),
        order=compile_order, text=text, tools=TOOLS, now=NOW_TS)
    assert plan is not None

    order, grant = await stack.order(
        ProductKey.TASK, target={"text": text, "plan": plan}, duration=120)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK,
                     TaskEffect(db=stack.db, now_fn=lambda: NOW).handler)
    executor = RecordingExecutor()
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="p2-at",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "completed"
        scheduled = stack.store.get(order.order_id)
        assert scheduled.status is OrderStatus.EXECUTING

        await runner.run_due(now=NOW_TS + 121)
        assert executor.calls, "the scheduled deliver must really run"
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED, delivered.status
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


# ---------------------------------------------------------------------------
# P3 вЂ” current time from the server clock in the chat timezone; never search
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_clock_local_ref_delivers_server_time_in_chat_zone(
        db, monkeypatch):
    from services import chat_clock

    monkeypatch.setattr(
        chat_clock, "resolve_chat_timezone_sync",
        lambda chat_id, **kwargs: ("Asia/Yekaterinburg", "chat", ""))
    grant = await _issue(db)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": {"$ref": "clock.local"}}])
    assert created.ok, created.reason_code
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, now_fn=lambda: AGENT_NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="p3-clock").run_once(now=AGENT_NOW)
    assert result.ok, result.reason_code
    assert sender.sent, "the time text must be delivered"
    expected = datetime.fromtimestamp(
        AGENT_NOW, tz=timezone.utc).astimezone(
            zoneinfo.ZoneInfo("Asia/Yekaterinburg"))
    delivered = sender.sent[0][1]
    assert expected.strftime("%d.%m.%Y %H:%M") in delivered
    assert "Asia/Yekaterinburg" in delivered
    # The other timezone must never appear in place of the chat's own zone.
    assert "UTC" in delivered


@pytest.mark.asyncio
async def test_loop_separate_flag_delivers_paragraphs_as_separate_messages(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "три факта о Луне",
                "tools": ["execute_web_search"], "separate": True}])
    assert created.ok, created.reason_code
    llm = LoopLLM([_final("факт 1\n\nфакт 2\n\nфакт 3")])
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter("ok"), None, sender=sender, db=db, llm=llm,
        now_fn=lambda: AGENT_NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="p1-loop").run_once(now=AGENT_NOW)
    assert result.ok, result.reason_code
    assert [text for _chat, text, _reply in sender.sent] == [
        "факт 1", "факт 2", "факт 3"]


# ---------------------------------------------------------------------------
# P2 — grant expiry can be extended, never resurrected
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_grant_expiry_extends_only_active_and_never_shortens(db):
    from services import action_grants as grants

    def _grant(expires_at):
        return grants.issue_grant(
            db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=USER,
            chat_id=AGENT_CHAT,
            capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
            source_kind=grants.SOURCE_ZERO_PRICE, order_id="o-ext",
            expires_at=expires_at, now=AGENT_NOW)

    issued = await _grant(AGENT_NOW + 60)
    assert issued.issued
    gid = issued.grant.grant_id
    # An explicit later bound extends the already-issued grant.
    assert await grants.extend_grant_expiry(
        db, gid, not_before=AGENT_NOW + 600, now=AGENT_NOW + 1)
    assert int((await grants.get_grant(db, gid)).expires_at) == AGENT_NOW + 600
    # A shorter request never shortens the term.
    assert not await grants.extend_grant_expiry(
        db, gid, not_before=AGENT_NOW + 100, now=AGENT_NOW + 2)
    assert int((await grants.get_grant(db, gid)).expires_at) == AGENT_NOW + 600
    # A revoked grant is never resurrected.
    await grants.revoke_grant(db, gid, reason="test", now=AGENT_NOW + 3)
    assert not await grants.extend_grant_expiry(
        db, gid, not_before=AGENT_NOW + 900, now=AGENT_NOW + 4)
    # An already-expired grant is not revived either.
    expired = await _grant(AGENT_NOW + 10)
    assert not await grants.extend_grant_expiry(
        db, expired.grant.grant_id, not_before=AGENT_NOW + 900,
        now=AGENT_NOW + 20)


@pytest.mark.asyncio
async def test_failed_terminal_task_notifies_buyer_instead_of_silent_cancel(
        tmp_path):
    from services.shop_execution import ShopEffectRegistry, ShopOrderExecuteWorker
    from services.shop_runtime import TaskJobExecutionQueue

    stack = await Stack(tmp_path).init()
    plan = {"steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at", "at": NOW_TS + 60},
            "limits": {"max_runs": 1}}
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "провал", "plan": plan}, duration=0)
    queue = TaskJobExecutionQueue(stack.db, stack.grants)
    effects = ShopEffectRegistry()
    effects.register(ProductKey.TASK,
                     TaskEffect(db=stack.db, now_fn=lambda: NOW).handler)
    notices = []

    async def notifier(failed_order, *, reason, attention):
        notices.append((failed_order.order_id, reason, attention))

    worker = ShopOrderExecuteWorker(
        store=stack.store, orders=stack.orders, grants=stack.grants,
        effects=effects, db=stack.db, now_fn=lambda: NOW,
        notifier=notifier)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        # Expire the directive without any occurrence, as a system failure.
        (directive,) = await md.list_by_order(stack.db, order.order_id)
        await md.expire_directive(
            stack.db, directive.directive_id, reason="test_expired",
            now=NOW_TS + 1)
        await worker.settle_task_orders()
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
        assert notices == [(order.order_id, "directive_expired", False)]
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_multi_deliver_rechecks_gate_before_each_message(db):
    """RV-PAD-01: a stop committed after message 1 must stop messages 2-3."""
    from services import action_grants as grants

    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver", "text": ["one", "two", "three"]}])
    assert created.ok, created.reason_code
    sent: list[str] = []

    class StoppingSender:
        async def __call__(self, chat_id, text, reply_to):
            sent.append(text)
            if len(sent) == 1:
                await grants.engage_emergency_stop(
                    db, scope_key=grants.scope_key_for(AGENT_CHAT),
                    admin_verified=True, now=AGENT_NOW)
            return 9000 + len(sent)

    executor = md.build_tool_executor(
        FakeRouter(), None, sender=StoppingSender(), db=db,
        now_fn=lambda: AGENT_NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="p1-gate").run_once(now=AGENT_NOW)
    assert sent == ["one"], sent
    assert result.state == md.STATE_FAILED
    final = await md.get_directive(db, created.directive.directive_id)
    assert md.outcome_unknown(final) is True
    assert final.last_error == "delivery_unknown"


@pytest.mark.asyncio
async def test_partial_multi_deliver_is_durable_unknown_no_auto_refund(
        tmp_path):
    """RV-PAD-03: 1-of-3 sent + stop_on_failure=false must be attention."""
    from services.shop_execution import ShopEffectRegistry, ShopOrderExecuteWorker
    from services.shop_runtime import TaskJobExecutionQueue

    stack = await Stack(tmp_path, values=settings_values(task=100)).init()
    plan = {"steps": [{"action": "deliver", "text": ["a", "b", "c"]}],
            "trigger": {"kind": "at", "at": NOW_TS + 60},
            "limits": {"max_runs": 1, "stop_on_failure": False}}
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "частично", "plan": plan},
        duration=3600)
    queue = TaskJobExecutionQueue(stack.db, stack.grants)
    effects = ShopEffectRegistry()
    effects.register(ProductKey.TASK,
                     TaskEffect(db=stack.db, now_fn=lambda: NOW).handler)
    worker = ShopOrderExecuteWorker(
        store=stack.store, orders=stack.orders, grants=stack.grants,
        effects=effects, db=stack.db, now_fn=lambda: NOW)
    sent: list[str] = []

    class FailSecond:
        async def __call__(self, chat_id, text, reply_to):
            sent.append(text)
            if len(sent) == 2:
                return None
            return 9000 + len(sent)

    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FailSecond(), db=stack.db,
        now_fn=lambda: NOW_TS)
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="p3-partial",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW_TS + 61)
        assert sent == ["a", "b"], sent
        (directive,) = await md.list_by_order(stack.db, order.order_id)
        assert md.outcome_unknown(directive) is True
        failed = stack.store.get(order.order_id)
        assert failed.status is OrderStatus.FAILED
        assert failed.financial_state is FinancialState.REFUND_ATTENTION
        assert failed.refund is not None and failed.refund.status == "attention"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.parametrize("count", [0, 1, 20, 21, 50, 200])
def test_separate_messages_are_not_truncated(count):
    """User-declared separate parts are all kept (no arbitrary cap)."""
    text = "\n\n".join(f"p{index}" for index in range(count))
    parts = md._split_separate_messages(text)
    assert len(parts) == count


@pytest.mark.asyncio
async def test_loop_separate_fifty_paragraphs_is_delivered_in_full(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "много фактов",
                "tools": ["execute_web_search"], "separate": True}])
    assert created.ok, created.reason_code
    text = "\n\n".join(f"p{index}" for index in range(50))
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter("ok"), None, sender=sender, db=db,
        llm=LoopLLM([_final(text)]), now_fn=lambda: AGENT_NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="p1-cap").run_once(now=AGENT_NOW)
    assert result.ok, result.reason_code
    assert [message for _chat, message, _reply in sender.sent] == [
        f"p{index}" for index in range(50)]


@pytest.mark.asyncio
async def test_directive_missing_notifies_buyer(tmp_path, monkeypatch):
    """Residual RV-PAD-R1: a missing directive must not close silently."""
    from services.shop_execution import ShopEffectRegistry, ShopOrderExecuteWorker
    from services.shop_runtime import TaskJobExecutionQueue

    stack = await Stack(tmp_path).init()
    plan = {"steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at", "at": NOW_TS + 60},
            "limits": {"max_runs": 1}}
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "потеря", "plan": plan}, duration=0)
    queue = TaskJobExecutionQueue(stack.db, stack.grants)
    effects = ShopEffectRegistry()
    effects.register(ProductKey.TASK,
                     TaskEffect(db=stack.db, now_fn=lambda: NOW).handler)
    notices = []

    async def notifier(failed_order, *, reason, attention):
        notices.append(reason)

    worker = ShopOrderExecuteWorker(
        store=stack.store, orders=stack.orders, grants=stack.grants,
        effects=effects, db=stack.db, now_fn=lambda: NOW,
        notifier=notifier)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()

        async def missing(_order):
            return None, True

        monkeypatch.setattr(worker, "_task_directive", missing)
        await worker.settle_task_orders()
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
        assert notices == ["directive_missing"]
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


def test_interval_plan_never_keeps_a_model_chosen_timezone():
    plan = planner.parse_plan(
        {"steps": [{"action": "deliver", "text": "С‚РёРє"}],
         "trigger": {"kind": "interval", "every": 60,
                     "until": NOW_TS + 600,
                     "tz": "Asia/Yekaterinburg"},
         "limits": {"max_runs": 2}},
        allowed_tools={"execute_web_search"}, now=NOW_TS,
        timezone="Europe/Moscow")
    assert plan is not None
    assert plan["trigger"].get("tz") in (None, "Europe/Moscow")
