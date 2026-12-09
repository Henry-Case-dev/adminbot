"""Deterministic N/O coverage for the virtual Telegram simulator.

N: a paid long/periodic TASK materializes a real durable managed directive, the
   obligation survives a restart, it executes on the *virtual* clock and the
   order settles from the directive truth.  Cancellation before the due slot
   refunds through the existing outbox/reconcile path.

O: a paid temporary PERSONALITY is a real overlay with a finite term; a second
   conflicting personality is refused by the existing claim policy (no charge,
   no effect); after the term expires the overlay is no longer active and a new
   purchase is allowed.  The financial result of the conflict is asserted
   independently (balances, order states, external Stars history).

These tests use the real product services; the simulator supplies only the
external world (Telegram transport, Stars, virtual clock, scheduler tick).
"""
from __future__ import annotations

import pytest

from services import managed_directives as md
from services.shop_catalog import OfferUnavailable, ProductKey
from services.shop_orders import FinancialState, OrderStatus
from services.shop_personality_session import active_personality
from services.shop_store import TelegramRefundAPI, reconcile_refunds_async
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    admit_virtual_payment,
    build_stack,
    open_virtual_invoice,
    restart,
    virtual_precheckout,
    virtual_star_balance,
)

PRICE = 100
TASK_TEXT = "Пора пить воду"
PERSONALITY_TEXT = "Говори как пират"


def _interval_plan(now: int, *, every: int = 3600, runs: int = 2) -> dict:
    return {
        "trigger": {"kind": "interval", "every": every},
        "steps": [{"action": "deliver", "text": TASK_TEXT}],
        "limits": {"max_runs": runs},
        "expires_at": now + every * runs + 300,
    }


async def _pay(stack, result, payer: int = DEFAULT_BUYER):
    decision = await virtual_precheckout(stack, result.invoice, payer)
    assert decision["ok"] is True, decision
    payment = await admit_virtual_payment(stack, result.invoice, payer)
    await stack.run_shop_worker()
    return payment


@pytest.mark.asyncio
async def test_paid_periodic_task_runs_on_virtual_time_and_survives_restart(
        tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, star_balances={DEFAULT_BUYER: 1000})
    try:
        now = int(stack.clock["now"])
        result = await open_virtual_invoice(
            stack, ProductKey.TASK, price=PRICE, buyer=DEFAULT_BUYER,
            duration_seconds=0,
            target={"text": "Напоминай каждые 2 часа два раза",
                    "plan": _interval_plan(now)})
        payment = await _pay(stack, result)
        assert payment.telegram_payment_charge_id
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        assert virtual_star_balance(stack, stack.session.bot_id) == 100

        order = stack.shop_store.get(result.order.order_id)
        assert order is not None and order.status is OrderStatus.EXECUTING
        directives = await md.list_by_order(stack.db, order.order_id)
        assert len(directives) == 1
        directive = directives[0]
        assert directive.state == md.STATE_ACTIVE
        assert directive.trigger.get("kind") == md.TRIGGER_INTERVAL
        assert directive.next_due_at and directive.next_due_at > now

        # The paid obligation and the schedule are durable, not in-memory.
        stack = await restart(stack)
        directives = await md.list_by_order(stack.db, order.order_id)
        assert [d.directive_id for d in directives] == [directive.directive_id]
        assert directives[0].state == md.STATE_ACTIVE
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.EXECUTING

        # First occurrence on virtual time (no real wait).
        stack.advance(3601)
        first = await stack.run_directive_scheduler()
        assert first and first[0].ok
        delivered = [m["text"] for m in stack.session.messages
                     if m.get("text") == TASK_TEXT]
        assert delivered == [TASK_TEXT]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.EXECUTING

        # Second (last) occurrence completes the directive and settles delivery.
        stack.advance(3600)
        second = await stack.run_directive_scheduler()
        assert second and second[0].state == md.STATE_COMPLETED
        delivered = [m["text"] for m in stack.session.messages
                     if m.get("text") == TASK_TEXT]
        assert delivered == [TASK_TEXT, TASK_TEXT]
        settled = stack.shop_store.get(order.order_id)
        assert settled.status is OrderStatus.DELIVERED
        assert settled.financial_state is FinancialState.STARS_PAID
        # No refund for legitimately performed runs.
        assert not [tx for tx in stack.session.star_history
                    if tx.transaction_type == "refund"]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_paid_task_cancelled_before_due_refunds_through_outbox(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, star_balances={DEFAULT_BUYER: 1000})
    try:
        now = int(stack.clock["now"])
        result = await open_virtual_invoice(
            stack, ProductKey.TASK, price=PRICE, buyer=DEFAULT_BUYER,
            duration_seconds=0,
            target={"text": "Отправь сообщение позже",
                    "plan": {
                        "trigger": {"kind": "at", "at": now + 3600},
                        "steps": [{"action": "deliver", "text": TASK_TEXT}],
                    }})
        payment = await _pay(stack, result)
        charge = payment.telegram_payment_charge_id
        order = stack.shop_store.get(result.order.order_id)
        directives = await md.list_by_order(stack.db, order.order_id)
        assert directives and directives[0].state == md.STATE_ACTIVE

        # The obligation is cancelled before its due slot.
        assert await md.cancel_directive(
            stack.db, directives[0].directive_id,
            actor_source="admin", reason="test_cancel")
        await stack.settle_tasks()
        failed = stack.shop_store.get(order.order_id)
        assert failed.status is OrderStatus.FAILED
        assert failed.financial_state is FinancialState.REFUND_PENDING
        # The external Stars were not moved by a local FAILED/REFUND_PENDING.
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        assert virtual_star_balance(stack, stack.session.bot_id) == 100

        api = TelegramRefundAPI(stack.bot, stack.shop_store)
        await reconcile_refunds_async(
            stack.shop_store, stack.orders, api,
            now=stack.now, star_port=stack.bot)
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
        refunds = [tx for tx in stack.session.star_history
                   if tx.transaction_type == "refund"]
        assert [tx.id for tx in refunds] == [charge]
        assert not [m for m in stack.session.messages
                    if m.get("text") == TASK_TEXT]
        # The refund fact is exposed to the current-state read model so a
        # natural "куда делись Stars" question can be answered truthfully.
        from services import current_state
        block = await current_state.context_block(
            stack.db, chat_id=DEFAULT_CHAT, now=int(stack.clock["now"]),
            viewer_user_id=DEFAULT_BUYER)
        assert "Возвраты:" in block and "Stars возвращены" in block
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_temporary_personality_conflict_expiry_and_repurchase(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, star_balances={DEFAULT_BUYER: 1000},
        claims=True)
    try:
        first = await open_virtual_invoice(
            stack, ProductKey.PERSONALITY, price=PRICE, buyer=DEFAULT_BUYER,
            duration_seconds=60, target={"text": PERSONALITY_TEXT})
        await _pay(stack, first)
        first_order = stack.shop_store.get(first.order.order_id)
        assert first_order.status is OrderStatus.DELIVERED
        document = await stack.personality_store.get(DEFAULT_CHAT)
        assert document is not None
        assert str(document.get("order_id")) == first.order.order_id
        assert active_personality(
            document, now=int(stack.clock["now"])) is not None
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900

        # A conflicting purchase while the term is live is refused by the
        # existing claim policy: no order, no invoice, no charge.
        with pytest.raises(OfferUnavailable):
            await open_virtual_invoice(
                stack, ProductKey.PERSONALITY, price=PRICE,
                buyer=DEFAULT_BUYER, duration_seconds=60,
                target={"text": "Говори как робот"})
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        assert virtual_star_balance(stack, stack.session.bot_id) == 100
        document = await stack.personality_store.get(DEFAULT_CHAT)
        assert str(document.get("order_id")) == first.order.order_id

        # Term expiry: the overlay is no longer active (read-time restore) and
        # the scheduled noop occurrence completes.
        stack.advance(61)
        assert active_personality(
            await stack.personality_store.get(DEFAULT_CHAT),
            now=int(stack.clock["now"])) is None
        await stack.run_directive_scheduler()

        # After expiry a new temporary personality can be bought and applied.
        second = await open_virtual_invoice(
            stack, ProductKey.PERSONALITY, price=PRICE, buyer=DEFAULT_BUYER,
            duration_seconds=60, target={"text": "Говори как робот"})
        await _pay(stack, second)
        second_order = stack.shop_store.get(second.order.order_id)
        assert second_order.status is OrderStatus.DELIVERED
        document = await stack.personality_store.get(DEFAULT_CHAT)
        assert str(document.get("order_id")) == second.order.order_id
        assert active_personality(
            document, now=int(stack.clock["now"])) is not None
        # Two performed terms were charged; the refused conflict was free.
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 800
        assert virtual_star_balance(stack, stack.session.bot_id) == 200
        assert not [tx for tx in stack.session.star_history
                    if tx.transaction_type == "refund"]
        # The first (still-delivered) order was never refunded.
        assert stack.shop_store.get(first.order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_task_effect_uses_the_wired_plan_compiler(tmp_path):
    """No plan in the target: the configured compiler really runs."""
    calls: list[str] = []

    async def _compiler(*, order, text):
        calls.append(str(text))
        now = int(stack.clock["now"])
        return {
            "trigger": {"kind": "at", "at": now + 600},
            "steps": [{"action": "deliver", "text": TASK_TEXT}],
        }

    stack = await build_stack(
        tmp_path, price=PRICE, star_balances={DEFAULT_BUYER: 1000},
        task_compiler=_compiler)
    try:
        result = await open_virtual_invoice(
            stack, ProductKey.TASK, price=PRICE, buyer=DEFAULT_BUYER,
            duration_seconds=0, target={"text": "Сложное поручение"})
        await _pay(stack, result)
        assert calls == ["Сложное поручение"]
        order = stack.shop_store.get(result.order.order_id)
        directives = await md.list_by_order(stack.db, order.order_id)
        assert directives and directives[0].state == md.STATE_ACTIVE
    finally:
        await stack.close()


def test_viewer_renders_virtual_stars_payment_lifecycle(tmp_path):
    """The local viewer shows the whole virtual-Stars sequence explicitly."""
    from tools.virtual_sim_viewer.model import build_model
    from tools.virtual_sim_viewer.render import render_run

    metadata = {
        "run_id": "vtsim-stars-viewer",
        "scenario": "stars-viewer",
        "mode": "deterministic",
        "seed": 1,
        "started_at": "2026-12-09T00:00:00+00:00",
        "version": {"commit": "deadbeef", "dirty": False},
    }
    events = [
        {"seq": 1, "type": "invoice_created", "source": "virtual_telegram",
         "virtual_time": 1000,
         "data": {"invoice_id": "vinv-1", "title": "Управление чатом",
                  "amount": 100, "currency": "XTR", "payload": "p"}},
        {"seq": 2, "type": "precheckout_opened", "source": "virtual_telegram",
         "virtual_time": 1001,
         "data": {"query_id": "q1", "payer": 7001, "amount": 100}},
        {"seq": 3, "type": "precheckout_answered", "source": "virtual_telegram",
         "virtual_time": 1001, "data": {"query_id": "q1", "ok": True}},
        {"seq": 4, "type": "precheckout_answered", "source": "virtual_telegram",
         "virtual_time": 1002, "data": {"query_id": "q2", "ok": False}},
        {"seq": 5, "type": "payment_succeeded", "source": "virtual_telegram",
         "virtual_time": 1003,
         "data": {"charge_id": "tg-charge-1", "payer": 7001, "amount": 100,
                  "payer_balance": 900, "bot_balance": 100}},
        {"seq": 6, "type": "refund_succeeded", "source": "virtual_telegram",
         "virtual_time": 1004,
         "data": {"charge_id": "tg-charge-1", "payer": 7001, "amount": 100,
                  "payer_balance": 1000, "bot_balance": 0}},
        {"seq": 7, "type": "refund_failed", "source": "virtual_telegram",
         "virtual_time": 1005,
         "data": {"charge_id": "tg-charge-2", "reason": "refund_unavailable"}},
        {"seq": 8, "type": "reconcile", "source": "virtual_telegram",
         "virtual_time": 1006,
         "data": {"checked": 2, "matched_credits": 1, "matched_refunds": 1,
                  "unrecorded_credits": [], "unmatched_refunds": [],
                  "missing_refunds": [], "truncated": False}},
        {"seq": 9, "type": "stars_balance", "source": "virtual_telegram",
         "virtual_time": 1007,
         "data": {"payer": 7001, "payer_balance": 1000, "bot_balance": 0}},
    ]
    model = build_model(metadata, events, {"users": []}, {}, True)
    page = render_run(model, "http://127.0.0.1:8760")
    assert "виртуальные Stars" in page
    assert "Счёт выставлен" in page
    assert "Окно оплаты открыто" in page
    assert "Проверка оплаты пройдена" in page
    assert "Проверка оплаты не пройдена" in page
    assert "Оплата получена" in page
    assert "Stars возвращены" in page
    assert "Ошибка платёжной операции" in page
    assert "Сверка Stars" in page
    assert "реальные платежи и возвраты не выполнялись" in page
