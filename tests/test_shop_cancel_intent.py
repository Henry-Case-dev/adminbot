"""SHOP-CANCEL-INTENT-01: structured stop of an already-bought service.

The model decides ``service_action`` inside the same L1 plan; the code only
validates the closed enum, checks ownership/state and executes the existing
effect/directive cancellation seam. These tests use the real shop order store,
the real panel service registration and the real effect seam stub, not a
second classifier.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_service_cancel as cancel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import shop_personality_effect as personality_effect_module
from services import shop_task_effect as task_effect_module
from services.direct_l1 import (
    REQUEST_KIND_MANAGED_SERVICE,
    REQUEST_KIND_ORDINARY,
    SERVICE_ACTION_CANCEL,
    SERVICE_ACTION_START,
    normalize_l1_plan,
    parse_l1_plan,
)
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_orders import ACTIVE_SESSION_CANCELLED_REASON, OrderStatus
from tests.test_direct_chat import (
    _bot as direct_bot,
    _make_service as make_direct_service,
    _message as direct_message,
    _user as direct_user,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    OTHER,
    NOW,
    FakeEffect,
    FakeMessage,
    _free_personality_values,
    _paid_personality_values,
    add_effect,
    make_stack,
)
from tests.test_shop_natural_purchase import (
    _INTAKE_STORES,
    _setup,
)

def _effects() -> ShopEffectRegistry:
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    add_effect(effects, ProductKey.TASK)
    return effects


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


#: Recorded real L1 output for "останови смену личности" after the same-call
#: addendum (see the evidence JSON). It is a controlled input, not a generated
#: proof: the parser/full direct path must accept the actual model plan.
REAL_CANCEL_RAW = (
    '{"action":"reply","reaction":null,"delivery":"chat",'
    '"target_message_id":null,"target_user_id":null,'
    '"response_act":"other","extent":"micro","tone":"neutral",'
    '"emotional_mirroring":"none","structure":"chat",'
    '"delivery_hint":"plain","tool_policy":"none",'
    '"capabilities_needed":[],"needs_clarification":false,'
    '"clarification_target":null,"confidence":0.9,"future_intent":null,'
    '"external_claims":[],"recheck":false,'
    '"knowledge_origin":"conversation_only","search_intent":'
    '"not_applicable","preserve_source_facts":false,"memory_scope":"auto",'
    '"final_goal":"остановить действующую смену личности",'
    '"delivery_shape":"single","reply_to_part":"first",'
    '"request_kind":"managed_service","service_id":"personality",'
    '"service_params":{"description":"остановить смену личности",'
    '"duration_seconds":null},"service_action":"cancel"}')


def _cancel_plan(service_id="personality", **extra):
    data = {"action": "reply", "request_kind": "managed_service",
            "service_id": service_id, "service_action": "cancel"}
    data.update(extra)
    plan = normalize_l1_plan(data)
    assert plan is not None
    plan.source = "llm"
    return plan


async def _deliver_personality(stack, *, user_id=BUYER, chat_id=CHAT,
                               days: int = 30):
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=user_id, chat_id=chat_id,
        duration_seconds=days * 86400,
        target={"chat_id": chat_id, "text": "Пират"})
    order = result.order
    order = stack.orders.start_execution(
        order.order_id, expected_version=order.version,
        idempotency_key=f"exec:{order.order_id}", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key=f"deliver:{order.order_id}",
        execution_ref=f"directive:{order.order_id}", now=NOW)


# ---------------------------------------------------------------------------
# plan contract: the same model plan carries start/cancel
# ---------------------------------------------------------------------------
def test_plan_accepts_cancel_for_known_service():
    plan = _cancel_plan()
    assert plan.request_kind == REQUEST_KIND_MANAGED_SERVICE
    assert plan.service_action == SERVICE_ACTION_CANCEL
    assert plan.wants_service_cancel() is True


def test_real_model_cancel_plan_parses_and_wants_cancel():
    plan = parse_l1_plan(REAL_CANCEL_RAW)
    assert plan is not None
    assert plan.request_kind == REQUEST_KIND_MANAGED_SERVICE
    assert plan.service_id == "personality"
    assert plan.wants_service_cancel() is True


@pytest.mark.parametrize("value", [
    False, True, 1, [], {}, "cancel ", "CANCEL", "start ", "START", ""])
def test_noncanonical_service_action_degrades_and_never_buys(value):
    raw = json.dumps({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "personality", "service_action": value})
    plan = parse_l1_plan(raw)
    assert plan is not None
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.request_kind_is_degraded() is True
    assert plan.service_id == ""
    assert plan.service_action == SERVICE_ACTION_START
    assert plan.wants_service_cancel() is False


def test_absent_action_is_backward_compatible_start():
    plan = normalize_l1_plan({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "personality"})
    assert plan.service_action == SERVICE_ACTION_START
    assert plan.wants_service_cancel() is False


def test_explicitly_invalid_action_is_not_silently_a_purchase():
    plan = normalize_l1_plan({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "personality", "service_action": "mystery"})
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.request_kind_is_degraded() is True
    assert plan.service_action == SERVICE_ACTION_START
    assert plan.service_id == ""


def test_cancel_without_known_service_degrades_and_never_buys():
    plan = normalize_l1_plan({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "free_money", "service_action": "cancel"})
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.request_kind_is_degraded() is True
    assert plan.service_action == SERVICE_ACTION_START


@pytest.mark.parametrize("service_id", ["avatar", "personality_vote"])
def test_cancel_plan_keeps_known_non_session_product_without_buying(
        service_id):
    plan = _cancel_plan(service_id)
    assert plan.request_kind == REQUEST_KIND_MANAGED_SERVICE
    assert plan.service_id == service_id
    assert plan.wants_service_cancel() is True


@pytest.mark.asyncio
@pytest.mark.parametrize("service_id", ["avatar", "personality_vote"])
async def test_cancel_non_session_product_replies_and_never_buys(service_id):
    stack = _setup(make_stack(effects=_effects(),
                              values=_free_personality_values()))
    message = FakeMessage("бот, останови это", user_id=BUYER,
                          chat_id=CHAT, message_id=460, bot=stack.bot)
    assert await cancel_handler.execute_service_request(
        _cancel_plan(service_id), message) is True
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    assert message.answers and "нечего" in message.answers[-1][0].lower()


def test_ordinary_cancel_is_kept_for_free_task_but_drops_service_fields():
    """FREE-TASK-CANCEL-INTERVAL-04: the same structured intent cancels a free
    deferred task. It is not a shop purchase: service id/params are dropped,
    and the plan is explicitly a free-task cancel."""
    plan = normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary",
        "service_id": "personality", "service_action": "cancel"})
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.service_action == SERVICE_ACTION_CANCEL
    assert plan.wants_free_task_cancel() is True
    assert plan.service_id == "" and plan.service_params is None


def test_disallowed_category_drops_service_action():
    plan = normalize_l1_plan({
        "action": "reply", "request_kind": "disallowed",
        "service_id": "personality", "service_action": "cancel"})
    assert plan.request_kind == "disallowed"
    assert plan.service_action == SERVICE_ACTION_START
    assert plan.wants_free_task_cancel() is False


# ---------------------------------------------------------------------------
# owner cancellation of a live delivered personality
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize('price,other_chat', [
    (0, CHAT - 1), (15, CHAT - 1), (0, CHAT)])
async def test_pending_task_cancel_in_buyer_chat_survives_restart(
        tmp_path, price, other_chat):
    from services import managed_directives as md
    from services.shop_orders import FinancialState
    from tests.test_shop_personality_task_effects import (
        Stack, RecordingExecutor, _make_task, _task_plan, _worker_stack,
        settings_values, NOW as start)

    stack = await Stack(tmp_path, values=settings_values(task=price)).init()
    panel_handler.setup_shop_panel(stack.service)
    task_effect_module.set_default_effect(task_effect_module.TaskEffect(
        db=stack.db, now_fn=lambda: start))
    due = int(start.timestamp()) + 600
    orders = []
    try:
        for chat, text in ((CHAT, 'Обед'), (other_chat, 'Прогулка')):
            plan = _task_plan(steps=[{'action': 'deliver', 'text': text}],
                              trigger={'kind': 'at', 'at': due})
            order, _, ref = await _make_task(stack, plan, buyer=BUYER, chat=chat)
            orders.append(stack.orders.attach_execution_ref(
                order.order_id, expected_version=order.version,
                execution_ref=ref, idempotency_key='pending'))
        here, elsewhere = orders
        message = FakeMessage('Отмени поручение', user_id=BUYER, chat_id=CHAT,
                              bot=stack.bot)
        for target in ({'order_id': elsewhere.order_id}
                       if other_chat != CHAT else {},
                       {'order_id': here.order_id, 'obligation_id': elsewhere.execution_ref.split(':')[-1]},
                       {'kind': 'free_task'}):
            await cancel_handler.execute_service_request(
                _cancel_plan('task', cancel_target=target), message)
            for order in orders:
                row, = await md.list_by_order(stack.db, order.order_id)
                assert row.state == md.STATE_ACTIVE
        target = None
        if other_chat == CHAT:
            target = {'obligation_id': here.execution_ref.split(':')[-1]}
        await cancel_handler.execute_service_request(
            _cancel_plan('task', cancel_target=target), message)
        cancelled, = await md.list_by_order(stack.db, here.order_id)
        assert cancelled.state == md.STATE_CANCELLED
        assert stack.bot.sent[-1]["text"] == 'Поручение остановлено.'
        assert int(stack.bot.sent[-1]["chat_id"]) == BUYER
        assert stack.store.get(elsewhere.order_id) == elsewhere
        _, _, worker = await _worker_stack(stack)
        try:
            await worker.settle_task_orders()
            stored = stack.store.get(here.order_id)
            assert stored.status is (OrderStatus.FAILED if price else OrderStatus.CANCELLED)
            assert stored.financial_state is (
                FinancialState.REFUND_PENDING if price
                else FinancialState.ZERO_PRICE)
            assert not await worker.settle_task_orders()
            executor = RecordingExecutor()
            runner = md.DirectiveRunner(
                stack.db, executor=executor, settlement=worker.settle_directive)
            await runner.run_due(now=due)
            assert [(ctx.chat_id, step['text']) for step, ctx in executor.calls] == [
                (other_chat, 'Прогулка')]
            assert stack.store.get(elsewhere.order_id).status is OrderStatus.DELIVERED
        finally:
            worker.close()
    finally:
        await stack.aclose()


@pytest.mark.asyncio
async def test_active_personality_is_stopped_by_owned_cancel_plan():
    stack = _setup(make_stack(effects=_effects(),
                              values=_free_personality_values()))
    order = await _deliver_personality(stack)
    fake = FakeEffect(live=True)
    personality_effect_module.set_default_effect(fake)
    message = FakeMessage("бот, отмени смену личности", user_id=BUYER,
                          chat_id=CHAT, message_id=451, bot=stack.bot)

    assert await cancel_handler.execute_service_request(
        _cancel_plan(), message) is True

    assert len(fake.calls) == 1
    called_order, kwargs = fake.calls[0]
    assert called_order.order_id == order.order_id
    assert kwargs["actor_user_id"] == BUYER
    assert kwargs["actor_source"] == "direct_chat"
    assert kwargs["reason"] == ACTIVE_SESSION_CANCELLED_REASON

    stored = stack.store.get(order.order_id)
    assert stored.status is OrderStatus.DELIVERED
    assert panel.is_cancelled_session(stored) is True
    assert panel.is_active(stored) is False
    # No new purchase/draft/invoice was created by the cancel turn.
    assert len(stack.store.list_by_user(BUYER)) == 1
    assert stack.bot.invoices == []
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    assert "остановлена" in message.answers[-1][0].lower()


@pytest.mark.asyncio
async def test_cancel_without_active_session_replies_and_never_buys():
    stack = _setup(make_stack(effects=_effects(),
                              values=_free_personality_values()))
    message = FakeMessage("бот, останови смену личности", user_id=BUYER,
                          chat_id=CHAT, message_id=452, bot=stack.bot)

    assert await cancel_handler.execute_service_request(
        _cancel_plan(), message) is True

    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    assert "нет" in message.answers[-1][0].lower()


@pytest.mark.asyncio
async def test_other_users_active_session_is_not_cancelled():
    stack = _setup(make_stack(effects=_effects(),
                              values=_free_personality_values()))
    foreign_order = await _deliver_personality(stack, user_id=OTHER,
                                               chat_id=CHAT)
    fake = FakeEffect(live=True)
    personality_effect_module.set_default_effect(fake)
    message = FakeMessage("бот, отмени смену личности", user_id=BUYER,
                          chat_id=CHAT, message_id=453, bot=stack.bot)

    assert await cancel_handler.execute_service_request(
        _cancel_plan(), message) is True

    assert fake.calls == []
    stored = stack.store.get(foreign_order.order_id)
    assert stored.failure_reason is None
    assert panel.is_active(stored) is True
    assert stack.store.list_by_user(BUYER) == []
    assert "нет" in message.answers[-1][0].lower()


@pytest.mark.asyncio
async def test_double_cancel_is_idempotent_and_does_not_buy():
    stack = _setup(make_stack(effects=_effects(),
                              values=_free_personality_values()))
    order = await _deliver_personality(stack)
    fake = FakeEffect(live=True)
    personality_effect_module.set_default_effect(fake)

    first = FakeMessage("бот, отмени смену личности", user_id=BUYER,
                        chat_id=CHAT, message_id=454, bot=stack.bot)
    second = FakeMessage("бот, отмени смену личности", user_id=BUYER,
                         chat_id=CHAT, message_id=455, bot=stack.bot)
    assert await cancel_handler.execute_service_request(
        _cancel_plan(), first) is True
    assert await cancel_handler.execute_service_request(
        _cancel_plan(), second) is True

    assert len(fake.calls) == 1          # second turn never re-ran the effect
    assert "уже" in second.answers[-1][0].lower()
    assert len(stack.store.list_by_user(BUYER)) == 1
    assert stack.store.get(order.order_id).failure_reason == \
        ACTIVE_SESSION_CANCELLED_REASON


@pytest.mark.asyncio
async def test_paid_personality_stop_preserves_payment_without_refund():
    stack = _setup(make_stack(effects=_effects(),
                              values=_paid_personality_values()))
    order = await _deliver_personality_paid(stack)
    fake = FakeEffect(live=True)
    personality_effect_module.set_default_effect(fake)
    message = FakeMessage("бот, останови смену личности", user_id=BUYER,
                          chat_id=CHAT, message_id=456, bot=stack.bot)

    assert await cancel_handler.execute_service_request(
        _cancel_plan(), message) is True

    stored = stack.store.get(order.order_id)
    assert stored.status is OrderStatus.DELIVERED
    assert stored.payment is not None
    assert stored.payment.charge_id == order.payment.charge_id
    assert stored.refund is None
    assert panel.is_cancelled_session(stored) is True


async def _deliver_personality_paid(stack, *, user_id=BUYER, chat_id=CHAT,
                                    days: int = 30):
    from services.shop_orders import PaymentRecord

    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=user_id, chat_id=chat_id,
        duration_seconds=days * 86400,
        target={"chat_id": chat_id, "text": "Пират"})
    order = result.order
    order = stack.orders.mark_paid(
        order.order_id,
        PaymentRecord(
            charge_id=f"charge:{order.order_id}",
            amount_xtr=order.quote.actual_price_xtr, currency="XTR",
            payer_user_id=user_id, payload_nonce=order.quote.nonce,
            paid_at=NOW),
        expected_version=order.version, idempotency_key="paid", now=NOW)
    order = stack.orders.start_execution(
        order.order_id, expected_version=order.version,
        idempotency_key="paid-exec", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key="paid-deliver",
        execution_ref=f"directive:{order.order_id}", now=NOW)


# ---------------------------------------------------------------------------
# Direct routing: the same L1 plan enters the cancel executor, not Writer
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_direct_cancel_plan_stops_session_and_skips_writer(monkeypatch):
    stack = _setup(make_stack(effects=_effects(),
                              values=_free_personality_values()))
    order = await _deliver_personality(stack)
    fake = FakeEffect(live=True)
    personality_effect_module.set_default_effect(fake)

    service = make_direct_service()
    service.service_request = cancel_handler.execute_service_request

    async def fake_plan(*args, **kwargs):
        return _cancel_plan(), {}

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    message = FakeMessage("бот, отмени смену личности", user_id=BUYER,
                          chat_id=CHAT, message_id=457, bot=stack.bot)

    await service.handle(stack.bot, message, message.from_user)

    assert service.llm.call_count == 0          # Writer not called
    assert len(fake.calls) == 1
    assert panel.is_cancelled_session(
        stack.store.get(order.order_id)) is True
    assert "остановлена" in message.answers[-1][0].lower()


@pytest.mark.asyncio
async def test_noncanonical_action_never_reaches_checkout(monkeypatch):
    """`service_action: false` on a managed request must ask, not offer/buy."""
    stack = _setup(make_stack(effects=_effects(),
                              values=_free_personality_values()))
    plan = parse_l1_plan(json.dumps({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "personality", "service_action": False}))
    assert plan is not None and plan.request_kind_is_degraded() is True
    service = make_direct_service()
    service.service_request = cancel_handler.execute_service_request

    async def fake_plan(*args, **kwargs):
        return plan, {}

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    bot = direct_bot()
    message = direct_message(text="бот, отмени смену личности",
                             user=direct_user(user_id=BUYER))
    message.chat.id = CHAT

    await service.handle(bot, message, message.from_user)

    assert service.llm.call_count == 0          # no Writer narrative
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    sent_text = str(bot.send_message.await_args.args[-1])
    assert "Уточни" in sent_text


@pytest.mark.asyncio
async def test_full_direct_l1_adapter_routes_recorded_cancel_plan(monkeypatch):
    """Real `_plan_direct_l1` adapter + parser + direct branch + cancel seam.

    Only the model response is controlled (the recorded real L1 plan above);
    context assembly, normalization, routing and the shop effect seam are the
    production code. This also proves the addendum is in the same L1 payload.
    """
    from tests.test_asap2_clar_contract import _drive_l1
    from tests.test_asap7_direct_l1 import _FakeLLM
    from tests.test_direct_chat import FakeMemory

    stack = _setup(make_stack(effects=_effects(),
                              values=_free_personality_values()))
    order = await _deliver_personality(stack)
    fake = FakeEffect(live=True)
    personality_effect_module.set_default_effect(fake)

    llm = _FakeLLM(l1=REAL_CANCEL_RAW, l2="не должен вызываться")
    service, _bot, _msg, _user = _drive_l1(
        monkeypatch, "бот, отмени смену личности", llm=llm,
        memory=FakeMemory())
    service.service_request = cancel_handler.execute_service_request
    message = FakeMessage("бот, отмени смену личности", user_id=BUYER,
                          chat_id=CHAT, message_id=458, bot=stack.bot)

    await service.handle(stack.bot, message, message.from_user)

    calls = llm.calls_of("l1_planner")
    assert len(calls) == 1
    payload = "\n".join(str(m.get("content") or "") for m in calls[0]["messages"])
    assert "УПРАВЛЕНИЕ УСЛУГОЙ" in payload
    assert "service_action" in payload
    assert llm.calls_of("l2_writer") == []      # Writer not called
    assert len(fake.calls) == 1
    assert panel.is_cancelled_session(
        stack.store.get(order.order_id)) is True
    assert "остановлена" in message.answers[-1][0].lower()
