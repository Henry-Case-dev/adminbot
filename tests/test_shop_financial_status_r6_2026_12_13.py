"""SHOP-DYNAMIC-PANEL-01 rev16 — FIN03 slot/replacement presentation.

A real uncredited late-payment/refund fact must stay visible on home/live and
history even when another holder occupies the slot or a replacement row
filtered the order. Slot truth and refund truth are represented together;
ordinary displaced/paid precedence remains unchanged.
"""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from services import shop_panel
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
import tests.test_shop_financial_status_2026_12_13 as fin

NOW = fin.NOW
CHAT = fin.CHAT
BUYER = fin.BUYER
SLOT = ProductKey.PERSONALITY.value


def _recent_statuses(live):
    return [entry.status for entry in live.recent]


@pytest.mark.asyncio
async def test_foreign_holder_keeps_pending_refund_on_home(tmp_path):
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        fresh = stack.shop_store.get(order.order_id)
        states = shop_panel.late_refund_states_for(stack.shop_store, [fresh])
        live = shop_panel.live_state(
            [fresh], slot_holders={SLOT: "foreign-order"},
            late_refund_states=states, now=NOW)
        statuses = _recent_statuses(live)
        assert any("Возвращаю звёзды" == status for status in statuses), statuses
        assert not any("Заменена новой услугой" in status for status in statuses)
        # No fake paid/delivered/replaced state.
        assert fresh.payment is None
        assert fresh.status is OrderStatus.AWAITING_PAYMENT

        entry = fin._late_entry(stack, fresh.order_id)
        stack.shop_store.mark_outbox(entry.entry_id, "attention")
        live = shop_panel.live_state(
            [fresh], slot_holders={SLOT: "foreign-order"},
            late_refund_states=shop_panel.late_refund_states_for(
                stack.shop_store, [fresh]), now=NOW)
        assert any("Проверяю состояние платежа" == status
                   for status in _recent_statuses(live))
        assert not any("Заменена новой услугой" in status
                       for status in _recent_statuses(live))
        stack.shop_store.mark_outbox(entry.entry_id, "done")
        live = shop_panel.live_state(
            [fresh], slot_holders={SLOT: "foreign-order"},
            late_refund_states=shop_panel.late_refund_states_for(
                stack.shop_store, [fresh]), now=NOW)
        assert any("Звёзды возвращены" == status
                   for status in _recent_statuses(live))
        assert not any("Заменена новой услугой" in status
                       for status in _recent_statuses(live))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_expired_order_with_foreign_holder_keeps_refund(tmp_path):
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        cancelled = stack.orders.cancel(
            order.order_id, expected_version=order.version,
            idempotency_key="r6-expire", reason="expired", now=stack.now)
        fresh = stack.shop_store.get(cancelled.order_id)
        states = shop_panel.late_refund_states_for(stack.shop_store, [fresh])
        live = shop_panel.live_state(
            [fresh], slot_holders={SLOT: "foreign-order"},
            late_refund_states=states, now=NOW)
        assert any("Возвращаю звёзды" == status
                   for status in _recent_statuses(live))
        assert not any("Заменена новой услугой" in status
                       for status in _recent_statuses(live))
        assert fresh.status is OrderStatus.CANCELLED
        assert fresh.payment is None
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_replacement_filter_keeps_refund_in_live_and_history(tmp_path):
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        fresh = stack.shop_store.get(order.order_id)
        states = shop_panel.late_refund_states_for(stack.shop_store, [fresh])
        replaced = {fresh.order_id: NOW}
        live = shop_panel.live_state(
            [fresh], replaced_at=replaced, late_refund_states=states, now=NOW)
        assert "Заменена новой услугой · Возвращаю звёзды" in \
            _recent_statuses(live)
        history = shop_panel.history_entries(
            [fresh], replaced_at=replaced, late_refund_states=states, now=NOW)
        assert any(entry.status == "Заменена новой услугой · Возвращаю звёзды"
                   for entry in history)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_unknown_foreign_holder_is_honest_not_hidden(tmp_path):
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        fresh = stack.shop_store.get(order.order_id)
        live = shop_panel.live_state(
            [fresh], slot_holders={SLOT: "foreign-order"},
            late_refund_states={fresh.order_id: "unknown"}, now=NOW)
        assert any("Проверяю состояние платежа" == status
                   for status in _recent_statuses(live))
        assert not any("Заменена новой услугой" in status
                       for status in _recent_statuses(live))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_ordinary_displaced_paid_order_keeps_plain_slot_status(tmp_path):
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        paid = dataclasses.replace(
            order, status=OrderStatus.DELIVERED,
            financial_state=FinancialState.STARS_PAID,
            payment=SimpleNamespace(amount_xtr=100, currency="XTR"))
        live = shop_panel.live_state(
            [paid], slot_holders={SLOT: "foreign-order"}, now=NOW)
        # Foreign occupancy alone is not a replacement of this paid order.
        assert _recent_statuses(live) == ["Выполнено"]
        # A formal durable replacement row is the proven relation and still
        # displays the replacement.
        history = shop_panel.history_entries(
            [paid], replaced_at={paid.order_id: NOW}, now=NOW)
        assert [entry.status for entry in history] == ["Заменена новой услугой"]
    finally:
        await stack.close()
