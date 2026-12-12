"""SHOP-DYNAMIC-PANEL-01 rev28 — FIN04 paid refund + formal replacement.

A formally replaced REAL PAID order with REFUND_PENDING/REFUNDED must show
both the proven replacement and the canonical paid refund. The late-payment
projection intentionally skips paid orders, so the presentation must reuse
``status_text`` (order/payment/refund precedence), not the late map alone.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services import shop_panel
from services.shop_execution import ShopOrderExecuteWorker
from services.shop_orders import (
    FinancialState,
    OrderStatus,
    RefundRecord,
)
import tests.test_shop_durable as durable
from tests.test_shop_auction import (
    BUYER,
    CHAT,
    HOUR,
    NOW,
    OTHER,
    _buy_for,
    _checkout_with_conflict,
    _port,
    _view_for,
    ensure_claim_schema,
    make_stack,
)


def _replacement_status(live):
    return [entry.status for entry in live.recent]


async def _real_replaced_paid(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    first = await _checkout_with_conflict(
        orders, catalog, None, buyer=BUYER, target={"text": "пират"})
    paid = await _buy_for(service, first, payer=BUYER, charge="charge-a")
    assert paid.outcome == "credited"
    port = _port(store, catalog)
    view = await _view_for(port, user=OTHER, target={"text": "робот"})
    second = await _checkout_with_conflict(
        orders, catalog, view, buyer=OTHER, target={"text": "робот"})
    paid2 = await _buy_for(service, second, payer=OTHER, charge="charge-b")
    assert paid2.outcome == "credited"

    async def _hook(_rep):
        return True

    worker = ShopOrderExecuteWorker(
        store=store, orders=orders, grants=durable.FakeGrants(),
        effects=None, db=None, supersede_handler=_hook,
        now_fn=lambda: NOW)
    await worker._on_effect_applied(store.get(second.order_id),
                                    "directive:new")
    old = store.get(first.order_id)
    assert old.financial_state is FinancialState.REFUND_PENDING
    return store, orders, old


@pytest.mark.asyncio
async def test_fin04_formally_replaced_paid_refund_pending_composes(tmp_path):
    store, orders, old = await _real_replaced_paid(tmp_path)
    try:
        replaced = {old.order_id: NOW}
        late = shop_panel.late_refund_states_for(store, [old])
        assert late == {}  # canonical late projection skips a paid order
        live = shop_panel.live_state(
            [old], replaced_at=replaced, late_refund_states=late, now=NOW)
        assert "Заменена новой услугой · Возвращаю звёзды" in \
            _replacement_status(live)
        history = shop_panel.history_entries(
            [old], replaced_at=replaced, late_refund_states=late, now=NOW)
        assert [entry.status for entry in history] == [
            "Заменена новой услугой · Возвращаю звёзды"]
        # The personal list already showed the paid refund via status_text.
        assert "Возвращаю звёзды" in shop_panel.purchases_text(
            [old], late_refund_states=late)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_fin04_formally_replaced_paid_refunded_composes(tmp_path):
    store, orders, old = await _real_replaced_paid(tmp_path)
    try:
        refund = RefundRecord(
            refund_id="r8-ref", amount_xtr=int(old.payment.amount_xtr),
            reason_code="superseded_by_bid", status="confirmed",
            created_at=NOW, confirmed_at=NOW)
        orders.mark_refunded(
            old.order_id, refund, expected_version=old.version,
            idempotency_key="r8-ref", now=NOW)
        fresh = store.get(old.order_id)
        assert fresh.status is OrderStatus.REFUNDED
        assert fresh.financial_state is FinancialState.REFUNDED
        replaced = {fresh.order_id: NOW}
        late = shop_panel.late_refund_states_for(store, [fresh])
        assert late == {}
        live = shop_panel.live_state(
            [fresh], replaced_at=replaced, late_refund_states=late, now=NOW)
        assert "Заменена новой услугой · Звёзды возвращены" in \
            _replacement_status(live)
        history = shop_panel.history_entries(
            [fresh], replaced_at=replaced, late_refund_states=late, now=NOW)
        assert [entry.status for entry in history] == [
            "Заменена новой услугой · Звёзды возвращены"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_fin04_foreign_holder_unpaid_still_not_replaced(tmp_path):
    import tests.test_shop_financial_status_2026_12_13 as fin
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        live = shop_panel.live_state(
            [order], slot_holders={"personality": "foreign-order"},
            late_refund_states=shop_panel.late_refund_states_for(
                stack.shop_store, [order]), now=NOW)
        assert "Возвращаю звёзды" in _replacement_status(live)
        assert not any("Заменена новой услугой" in item
                       for item in _replacement_status(live))
    finally:
        await stack.close()
