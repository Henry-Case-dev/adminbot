"""SHOP-DYNAMIC-PANEL-01 rev22 — FIN03 negative oracle.

A foreign slot holder proves only that the slot is occupied, not that this
unpaid/cancelled order executed or was replaced. The canonical refund stage
must stay visible without a fictional «Заменена новой услугой». A formal
``replaced_at`` row may compose the real replacement with a real refund.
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
SLOT = ProductKey.PERSONALITY.value


def _live(stack, order, state=None, *, replaced_at=None):
    states = ({order.order_id: state} if state is not None
              else shop_panel.late_refund_states_for(stack.shop_store, [order]))
    return shop_panel.live_state(
        [order], slot_holders={SLOT: "foreign-order"},
        replaced_at=replaced_at, late_refund_states=states, now=NOW)


def _statuses(live):
    return [entry.status for entry in live.recent]


async def _late_order(tmp_path):
    stack, order = await fin._late_payment_stack(tmp_path)
    return stack, stack.shop_store.get(order.order_id)


@pytest.mark.asyncio
async def test_fin03_awaiting_foreign_holder_pending_not_replaced(tmp_path):
    stack, order = await _late_order(tmp_path)
    try:
        statuses = _statuses(_live(stack, order))
        assert "Возвращаю звёзды" in statuses
        assert not any("Заменена новой услугой" in item for item in statuses)
        assert order.status is OrderStatus.AWAITING_PAYMENT
        assert order.payment is None
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_fin03_awaiting_foreign_holder_attention_not_replaced(tmp_path):
    stack, order = await _late_order(tmp_path)
    try:
        entry = fin._late_entry(stack, order.order_id)
        stack.shop_store.mark_outbox(entry.entry_id, "attention")
        statuses = _statuses(_live(stack, order))
        assert "Проверяю состояние платежа" in statuses
        assert not any("Заменена новой услугой" in item for item in statuses)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_fin03_awaiting_foreign_holder_confirmed_not_replaced(tmp_path):
    stack, order = await _late_order(tmp_path)
    try:
        entry = fin._late_entry(stack, order.order_id)
        stack.shop_store.mark_outbox(entry.entry_id, "done")
        statuses = _statuses(_live(stack, order))
        assert "Звёзды возвращены" in statuses
        assert not any("Заменена новой услугой" in item for item in statuses)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_fin03_cancelled_foreign_holder_pending_not_replaced(tmp_path):
    stack, order = await _late_order(tmp_path)
    try:
        cancelled = stack.orders.cancel(
            order.order_id, expected_version=order.version,
            idempotency_key="r7-expire", reason="expired", now=stack.now)
        fresh = stack.shop_store.get(cancelled.order_id)
        statuses = _statuses(_live(stack, fresh))
        assert "Возвращаю звёзды" in statuses
        assert not any("Заменена новой услугой" in item for item in statuses)
        assert fresh.status is OrderStatus.CANCELLED
        assert fresh.payment is None
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_fin03_unknown_foreign_holder_not_replaced(tmp_path):
    stack, order = await _late_order(tmp_path)
    try:
        statuses = _statuses(_live(stack, order, "unknown"))
        assert "Проверяю состояние платежа" in statuses
        assert not any("Заменена новой услугой" in item for item in statuses)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_fin03_formally_replaced_refund_composes_both(tmp_path):
    stack, order = await _late_order(tmp_path)
    try:
        live = _live(stack, order, replaced_at={order.order_id: NOW})
        assert "Заменена новой услугой · Возвращаю звёзды" in _statuses(live)
        history = shop_panel.history_entries(
            [order], replaced_at={order.order_id: NOW},
            late_refund_states={order.order_id: "pending"}, now=NOW)
        assert [entry.status for entry in history] == [
            "Заменена новой услугой · Возвращаю звёзды"]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_fin03_paid_precedence_not_replaced_by_foreign_slot(tmp_path):
    stack, order = await _late_order(tmp_path)
    try:
        paid = dataclasses.replace(
            order, status=OrderStatus.DELIVERED,
            financial_state=FinancialState.STARS_PAID,
            payment=SimpleNamespace(amount_xtr=100, currency="XTR"))
        statuses = _statuses(_live(stack, paid))
        assert statuses == ["Выполнено"]
        assert "Заменена новой услугой" not in statuses
    finally:
        await stack.close()
