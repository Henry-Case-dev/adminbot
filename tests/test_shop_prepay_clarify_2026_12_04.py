"""SHOP-PREPAY-CLARIFY-01 — buyer-facing ask-then-re-run before payment.

Contract under test (real catalog/order/service/panel handlers; only the
planner output and Telegram transport are controlled):

* for every closed ``needs`` kind the panel asks exactly that question and
  creates no draft/order/invoice;
* the user's answer is merged into the proposal and recompiled through the
  *same* planner, then the normal preview/confirm proceeds;
* cancel while a question is pending creates no order and replaces the card
  (no dangling question);
* an honestly impossible plan fails closed before payment, and a paid task
  whose plan still fails after payment keeps the reviewed refund safety net;
* the free-task path still authorizes without an invoice;
* re-entering a completed checkout never charges twice.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop as legacy_shop
from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services import shop_task_plan as planner
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import TaskEffect
from services.shop_task_plan import (
    CLARIFICATION_PARAMETERS,
    PlanClarification,
    PlanClarificationRequired,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeCallback,
    FakeMessage,
    add_effect,
    make_stack,
    pending_answer,
    settings_values,
)

NOW_TS = int(NOW.timestamp())

VALID_PLAN = {
    "steps": [{"action": "deliver", "text": "готово"}],
    # Far future so the preview-cached plan is reusable at confirmation.
    "trigger": {"kind": "at", "at": NOW_TS + 10 * 365 * 86400},
    "limits": {"max_runs": 1},
    "expires_at": None,
    "starts_at": None,
    "targets": {},
    "preview": {"what": "напоминание", "who": "в этом чате",
                "when": "через десять минут", "end": "один запуск"},
}


class ScriptedPlanner:
    """Controlled planner output: plans, clarification outcomes or errors."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def __call__(self, *, order, text):
        self.calls.append({
            "chat_id": getattr(order, "chat_id", None),
            "buyer_user_id": getattr(order, "buyer_user_id", None),
            "duration_seconds": getattr(
                getattr(order, "quote", None), "duration_seconds", None),
            "text": str(text or ""),
        })
        if not self.answers:
            raise AssertionError("planner called more times than scripted")
        item = self.answers.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def needs(parameter: str, question: str | None = None):
    return PlanClarificationRequired(PlanClarification(
        parameter, question or f"Уточните параметр «{parameter}»."))


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    legacy_shop.setup_shop(None)
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    legacy_shop.setup_shop(None)


def _setup(stack, answers):
    planner_stub = ScriptedPlanner(answers)
    stack.service.set_task_planner(planner_stub)
    panel_handler.setup_shop_panel(stack.service)
    return planner_stub


def _task_stack(*, free=False):
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    if free:
        values["shop.products.task.price_xtr"] = 0
    return make_stack(effects=effects, values=values)


async def _open_task_preview(stack, text: str = "Напомни мне о встрече"):
    await panel_handler.shop_panel_callback(
        FakeCallback("sp:start:task:0", bot=stack.bot))
    await panel_handler.shop_panel_pending_input(
        pending_answer(text, bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    return session


def _last_card(stack) -> dict:
    return stack.bot.edited[-1] if stack.bot.edited else stack.bot.sent[-1]


def _buttons(entry) -> list[str]:
    markup = entry.get("reply_markup")
    if markup is None:
        return []
    return [button.text for row in markup.inline_keyboard for button in row]


def _callback_data(entry) -> list[str]:
    markup = entry.get("reply_markup")
    if markup is None:
        return []
    return [button.callback_data for row in markup.inline_keyboard
            for button in row if button.callback_data]


def _orders(stack):
    return stack.store.list_by_user(BUYER)


# ---------------------------------------------------------------------------
# 1. Every closed needs kind asks first, then the answer recompiles/proceeds
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("parameter", sorted(CLARIFICATION_PARAMETERS))
async def test_each_needs_kind_asks_before_order_then_answer_charges(
        parameter):
    stack = _task_stack()
    planner_stub = _setup(
        stack, [needs(parameter, f"Нужен параметр {parameter}?"),
                VALID_PLAN])
    try:
        session = await _open_task_preview(stack)
        token = session.token
        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))

        # Asked, not charged: no order, no invoice, no confirm button.
        assert _orders(stack) == []
        assert stack.bot.invoices == []
        fresh = panel_handler._sessions.by_token(token, CHAT, BUYER)
        assert fresh is not None and fresh.stage == "awaiting_clarification"
        card = _last_card(stack)
        assert f"Нужен параметр {parameter}?" in card["text"]
        assert "Звёзды пока не списаны" in card["text"]
        assert all("Подтвердить" not in label and "Оплатить" not in label
                   for label in _buttons(card))
        # The whole proposal survived the question.
        assert "Напомни мне о встрече" in card["text"]

        # The answer is recompiled by the same planner, not charged yet.
        await panel_handler.shop_panel_pending_input(
            pending_answer("завтра в 18:00", bot=stack.bot))
        assert len(planner_stub.calls) == 2
        assert "завтра в 18:00" in planner_stub.calls[1]["text"]
        assert "Напомни мне о встрече" in planner_stub.calls[1]["text"]
        fresh = panel_handler._sessions.by_token(token, CHAT, BUYER)
        assert fresh is not None and fresh.stage == "preview"
        assert _orders(stack) == []

        # The explicit confirm now freezes the plan and charges once.
        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        orders = _orders(stack)
        assert len(orders) == 1
        assert len(stack.bot.invoices) == 1
        frozen = orders[0].quote.terms["target"]["plan"]
        assert frozen["trigger"]["kind"] == "at"
        # The preview compiled the clarification outcome and the recompiled
        # plan; confirmation reuses that exact plan instead of a third call.
        assert len(planner_stub.calls) == 2
    finally:
        stack.store.close()


# ---------------------------------------------------------------------------
# 2. Cancel mid-question: no order, no dangling question, stale confirm dead
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_cancel_mid_question_creates_no_order_and_replaces_card():
    stack = _task_stack()
    planner_stub = _setup(stack, [needs("time", "На когда напомнить?")])
    try:
        session = await _open_task_preview(stack)
        token = session.token
        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        assert _orders(stack) == []
        assert "На когда напомнить?" in _last_card(stack)["text"]

        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:x:{token}", bot=stack.bot))
        assert _orders(stack) == []
        assert stack.bot.invoices == []
        card = _last_card(stack)
        assert "На когда напомнить?" not in card["text"]
        assert "отменено" in card["text"].lower()
        cancelled = panel_handler._sessions.by_token(token, CHAT, BUYER)
        assert cancelled is not None and cancelled.stage == "cancelled"

        # A stale confirm button cannot revive a cancelled question.
        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        assert _orders(stack) == []
        assert len(planner_stub.calls) == 1
    finally:
        stack.store.close()


# ---------------------------------------------------------------------------
# 3. Honest planner failure fails closed before payment
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_impossible_plan_fails_before_payment_without_order():
    stack = _task_stack()
    # Preview tries once for the term; a failed preview attempt is not cached,
    # so the explicit confirmation retries and fails closed before payment.
    planner_stub = _setup(stack, [None, None])
    try:
        session = await _open_task_preview(stack, "Сделай невозможное")
        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{session.token}", bot=stack.bot))
        assert _orders(stack) == []
        assert stack.bot.invoices == []
        assert len(planner_stub.calls) == 2
        assert "Не удалось собрать поручение" in _last_card(stack)["text"]
    finally:
        stack.store.close()


# ---------------------------------------------------------------------------
# 4. Post-payment safety net is preserved: paid failure refunds, no effect
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_paid_plan_failure_after_payment_refunds_without_effect(
        tmp_path):
    from tests.test_shop_personality_task_effects import (
        Stack as EffectStack,
        _worker_stack,
        settings_values as effect_settings,
    )
    from tests.test_shop_replan_recovery_2026_12_04 import (
        SequencedLLM,
        _tools_provider,
    )

    stack = await EffectStack(
        tmp_path, values=effect_settings(task=50)).init()
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "сделай невозможное"}, duration=0)
    queue, effects, worker = await _worker_stack(stack)
    llm = SequencedLLM(["{not json", "{not json", "{not json"])
    effect = TaskEffect(
        db=stack.db,
        compiler=planner.build_llm_compiler(
            llm, tools_provider=_tools_provider))
    effects.register(ProductKey.TASK, effect.handler)
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        fresh = stack.store.get(order.order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) AS c FROM action_directives")
        row = await cursor.fetchone()
        assert int(row["c"]) == 0
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


# ---------------------------------------------------------------------------
# 5. Free-task path is unchanged: no invoice, real order, frozen plan
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_free_task_confirm_with_plan_stays_free():
    stack = _task_stack(free=True)
    _setup(stack, [VALID_PLAN])
    try:
        session = await _open_task_preview(stack, "Считай до десяти")
        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{session.token}", bot=stack.bot))
        orders = _orders(stack)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.AUTHORIZED_UNPAID
        assert stack.bot.invoices == []
        assert orders[0].quote.terms["target"]["plan"]["steps"]
    finally:
        stack.store.close()


# ---------------------------------------------------------------------------
# 6. Re-entering a completed checkout does not charge twice
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_reentry_does_not_duplicate_charge():
    stack = _task_stack()
    planner_stub = _setup(stack, [VALID_PLAN])
    try:
        session = await _open_task_preview(stack)
        token = session.token
        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        assert len(_orders(stack)) == 1
        assert len(stack.bot.invoices) == 1

        again = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(again)
        assert len(_orders(stack)) == 1
        assert len(stack.bot.invoices) == 1
        assert "уже оформлен" in again.answers[-1]["text"].lower()
        assert len(planner_stub.calls) == 1
    finally:
        stack.store.close()


# ---------------------------------------------------------------------------
# 7. Service-level seam: no draft exists when the planner asks
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_start_purchase_asks_before_draft_and_missing_text():
    stack = _task_stack()
    _setup(stack, [needs("addressee", "Кому передать?")])
    try:
        with pytest.raises(PlanClarificationRequired) as err:
            await stack.service.start_purchase(
                ProductKey.TASK, user_id=BUYER, chat_id=CHAT,
                target={"text": "передай ему"})
        assert err.value.parameter == "addressee"
        assert _orders(stack) == []
        assert stack.bot.invoices == []

        # No description at all is a typed content question, never a charge.
        with pytest.raises(PlanClarificationRequired) as content:
            await stack.service.start_purchase(
                ProductKey.TASK, user_id=BUYER, chat_id=CHAT, target=None)
        assert content.value.parameter == "content"
        assert _orders(stack) == []
    finally:
        stack.store.close()


# ---------------------------------------------------------------------------
# 8. The pre-payment request carries the paid term as the plan bound
# ---------------------------------------------------------------------------
class _OneAnswerLLM:
    def __init__(self, answer: str):
        self.answer = answer

    async def generate(self, messages, **kwargs):
        return self.answer


@pytest.mark.asyncio
async def test_task_plan_request_carries_the_paid_term():
    request = planner.TaskPlanRequest(
        chat_id=CHAT, buyer_user_id=BUYER, duration_seconds=3600)
    answer = json.dumps({
        "steps": [{"action": "deliver", "text": "тик"}],
        "trigger": {"kind": "interval", "every": 3600},
        "limits": {},
    })
    outcome = await planner.compile_plan_outcome(
        llm=_OneAnswerLLM(answer), order=request, text="напоминай каждый час",
        tools=[], now=NOW_TS)
    assert outcome.ok, outcome.reason
    # The interval has no explicit bound; the pre-payment request supplies the
    # chosen paid term as the default plan bound (same as the paid order).
    assert outcome.plan["expires_at"] == NOW_TS + 3600


# ---------------------------------------------------------------------------
# 9. The legacy /shop buy task path resumes in the same durable card
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_legacy_shop_buy_task_opens_answerable_question():
    stack = _task_stack()
    _setup(stack, [needs("time", "На когда напомнить?"),
                   VALID_PLAN, VALID_PLAN])
    legacy_shop.setup_shop(stack.service)
    try:
        await legacy_shop.shop_command(
            FakeMessage("/shop buy task prompt=Напомни", bot=stack.bot))
        assert _orders(stack) == []
        assert stack.bot.invoices == []
        card = stack.bot.sent[-1]
        assert "На когда напомнить?" in card["text"]
        session = panel_handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.stage == "awaiting_clarification"

        await panel_handler.shop_panel_pending_input(
            pending_answer("завтра утром", bot=stack.bot))
        session = panel_handler._sessions.by_token(
            session.token, CHAT, BUYER)
        assert session is not None and session.stage == "preview"
        assert _orders(stack) == []

        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{session.token}", bot=stack.bot))
        assert len(_orders(stack)) == 1
        assert len(stack.bot.invoices) == 1
    finally:
        stack.store.close()
