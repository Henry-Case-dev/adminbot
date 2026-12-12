"""SHOP-DYNAMIC-PANEL-01 rev10 — FIN01/FIN02 consumer corrections.

FIN01: the ledger/outbox refund projection stays visible after a real
order expiry/cancel, not only while the order is AWAITING_PAYMENT.
FIN02: a failed ledger read is recorded as ``unknown`` (never absence or a
confirmed refund); native status shows "Проверяю состояние платежа" and does
not invite a second payment.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from handlers import shop_panel as handler
from services import shop_panel
from services.shop_orders import FinancialState, OrderStatus
import tests.test_shop_financial_status_2026_12_13 as fin

NOW = fin.NOW
CHAT = fin.CHAT
BUYER = fin.BUYER


class _Callback:
    def __init__(self):
        self.answers = []

    async def answer(self, text=None, show_alert=False):
        self.answers.append((text, show_alert))


@pytest.mark.asyncio
async def test_real_cancel_keeps_ledger_refund_visible(tmp_path):
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        entry = fin._late_entry(stack, order.order_id)
        cancelled = stack.orders.cancel(
            order.order_id, expected_version=order.version,
            idempotency_key="fin-r5-cancel", reason="expired",
            now=stack.now)
        fresh = stack.shop_store.get(cancelled.order_id)
        assert fresh.status is OrderStatus.CANCELLED
        assert fresh.payment is None
        assert stack.shop_store.late_payment_refund_state(
            fresh.order_id) == "pending"
        states = shop_panel.late_refund_states_for(
            stack.shop_store, [fresh])
        assert states == {fresh.order_id: "pending"}
        assert "Возвращаю звёзды" in shop_panel.status_text(
            fresh, late_refund_state="pending")
        assert "Возвращаю звёзды" in shop_panel.order_card_view(
            fresh, late_refund_state="pending").text
        assert "Возвращаю звёзды" in shop_panel.purchases_text(
            [fresh], late_refund_states=states)
        history = shop_panel.history_entries(
            [fresh], late_refund_states=states, now=NOW)
        assert any(entry.status == "Возвращаю звёзды" for entry in history)

        callback = _Callback()
        await handler._handle_status(
            callback, stack.service, BUYER, CHAT, fresh.order_id)
        assert "Возвращаю звёзды" in callback.answers[-1][0]
        assert "Счёт можно оплатить" not in callback.answers[-1][0]

        stack.shop_store.mark_outbox(entry.entry_id, "attention")
        assert "Проверяю состояние платежа" in shop_panel.status_text(
            fresh, late_refund_state="attention")
        callback = _Callback()
        await handler._handle_status(
            callback, stack.service, BUYER, CHAT, fresh.order_id)
        assert "Проверяю состояние платежа" in callback.answers[-1][0]
        stack.shop_store.mark_outbox(entry.entry_id, "done")
        assert "Звёзды возвращены" in shop_panel.status_text(
            fresh, late_refund_state="confirmed")
        callback = _Callback()
        await handler._handle_status(
            callback, stack.service, BUYER, CHAT, fresh.order_id)
        assert "Звёзды возвращены" in callback.answers[-1][0]
        # The cancelled order is still not forged into a paid credit.
        assert not [item for item in stack.shop_store.entries_for_order(
            fresh.order_id) if item.kind.value == "payment_credit"]
    finally:
        await stack.close()


def test_ledger_read_failure_is_unknown_not_absence():
    order = SimpleNamespace(
        order_id="order-unknown", payment=None,
        status=OrderStatus.AWAITING_PAYMENT,
        financial_state=FinancialState.AWAITING_PAYMENT,
        product_key=fin.ProductKey.PERSONALITY, quote=None,
        created_at=NOW, updated_at=NOW, refund=None)

    class _BrokenStore:
        def late_payment_refund_state(self, order_id):
            raise RuntimeError("ledger unavailable")

    states = shop_panel.late_refund_states_for(_BrokenStore(), [order])
    assert states == {"order-unknown": "unknown"}
    assert shop_panel.status_text(
        order, late_refund_state="unknown") == "Проверяю состояние платежа"
    assert shop_panel.status_text(
        order, late_refund_state=None) == "Ожидаю оплату"


@pytest.mark.asyncio
async def test_status_callback_unknown_never_invites_payment(
        tmp_path, monkeypatch):
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        store = stack.service.orders.store

        def _raise(_order_id):
            raise RuntimeError("ledger unavailable")

        monkeypatch.setattr(store, "late_payment_refund_state", _raise)
        callback = _Callback()
        await handler._handle_status(
            callback, stack.service, BUYER, CHAT, order.order_id)
        text = callback.answers[-1][0]
        assert "Проверяю состояние платежа" in text
        assert "Счёт можно оплатить" not in text
        assert "Ожидаю оплату" not in text
    finally:
        await stack.close()
