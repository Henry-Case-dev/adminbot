"""SHOP-DYNAMIC-PANEL-01 rev37 — FIN-R8-01 personal execution state.

Owner source section 7 («Мои покупки», lines 215-230) requires the personal
purchase interface to show BOTH the financial state and the execution state.

After a real formal replacement the personal list/card/status must state that
the service ended due to the replacement *and* the canonical refund stage
(``Возвращаю звёзды`` / ``Звёзды возвращены``). The replacement fact comes only
from the durable ``shop_replacements`` row through the existing owning reader —
never from the current slot holder, the payment or the refund alone. So a late
unpaid refund or an ordinary paid order held by someone else can never be
mislabelled as replaced.

These tests drive the real callback handlers (``sp:mine`` / ``sp:st`` / ``sp:o``)
on the real store; the refund/replacement lifecycle is genuine, not a fixture.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services.shop_execution import ShopOrderExecuteWorker
from services.shop_store import reconcile_refunds_async
from services.shop_orders import (
    FinancialState,
    OrderStatus,
    RefundRecord,
)
from tests.test_shop_panel import FakeBot, FakeCallback
from tests.test_shop_auction import (
    BUYER,
    CHAT,
    NOW,
    OTHER,
    _buy_for,
    _checkout_with_conflict,
    _port,
    _view_for,
    ensure_claim_schema,
    make_stack,
)
import tests.test_shop_durable as durable


def _wire(service) -> None:
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(service)


async def _real_replaced_paid(tmp_path):
    """Real paid personality -> real public replacement -> real refund queue."""
    store, catalog, orders, service, _bot, _grants, _queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    first = await _checkout_with_conflict(
        orders, catalog, None, buyer=BUYER, target={"text": "пират"})
    paid = await _buy_for(service, first, payer=BUYER, charge="charge-r9-a")
    assert paid.outcome == "credited"
    port = _port(store, catalog)
    view = await _view_for(port, user=OTHER, target={"text": "робот"})
    second = await _checkout_with_conflict(
        orders, catalog, view, buyer=OTHER, target={"text": "робот"})
    paid2 = await _buy_for(service, second, payer=OTHER, charge="charge-r9-b")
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
    return store, service, old, second


@pytest.mark.asyncio
async def test_personal_surfaces_show_replacement_with_pending_refund(tmp_path):
    store, service, old, _second = await _real_replaced_paid(tmp_path)
    try:
        _wire(service)
        bot = FakeBot()

        mine = FakeCallback("sp:mine", bot=bot)
        await panel_handler.shop_panel_callback(mine)
        assert "Заменена новой услугой · Возвращаю звёзды" in bot.sent[-1]["text"]

        status = FakeCallback(f"sp:st:{old.order_id}", bot=bot)
        await panel_handler.shop_panel_callback(status)
        assert "Заменена новой услугой · Возвращаю звёзды" in \
            status.answers[-1]["text"]

        card = FakeCallback(f"sp:o:{old.order_id}", bot=bot)
        await panel_handler.shop_panel_callback(card)
        assert "Заменена новой услугой · Возвращаю звёзды" in \
            card.message.edited[-1][0]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_outbid_unknown_refund_requires_reconciliation_until_proven(tmp_path):
    store, service, old, _second = await _real_replaced_paid(tmp_path)
    calls = []

    async def refund(charge_id, amount_xtr):
        calls.append((charge_id, amount_xtr))
        raise TimeoutError

    async def transactions(*, offset, limit):
        return SimpleNamespace(transactions=[SimpleNamespace(
            id="returned-a", amount=-old.payment.amount_xtr, date=NOW,
            receiver=SimpleNamespace(user=SimpleNamespace(id=BUYER)))])

    async def check_views(expected):
        bot = FakeBot()
        mine = FakeCallback("sp:mine", bot=bot)
        status = FakeCallback(f"sp:st:{old.order_id}", bot=bot)
        card = FakeCallback(f"sp:o:{old.order_id}", bot=bot)
        for callback in (mine, status, card):
            await panel_handler.shop_panel_callback(callback)
        for text in (bot.sent[-1]["text"], status.answers[-1]["text"],
                     card.message.edited[-1][0]):
            assert f"Заменена новой услугой · {expected}" in text
            for other in ("Возвращаю звёзды", "Звёзды возвращены",
                          "Возврат звёзд требует проверки"):
                if other != expected:
                    assert other not in text

    try:
        _wire(service)
        api = SimpleNamespace(refund=refund)
        await check_views("Возвращаю звёзды")
        for _ in range(2):
            result = await reconcile_refunds_async(store, service.orders, api, now=NOW)
            assert [item["outcome"] for item in result] == ["attention"]
            assert store.confirmed_refunds() == []
            assert store.get(old.order_id).financial_state is FinancialState.REFUND_PENDING
            await check_views("Возврат звёзд требует проверки")

        history = SimpleNamespace(get_star_transactions=transactions)
        result = await reconcile_refunds_async(
            store, service.orders, api, star_port=history, now=NOW)
        assert [item["outcome"] for item in result] == ["confirmed"]
        assert await reconcile_refunds_async(
            store, service.orders, api, star_port=history, now=NOW) == []
        assert calls == [("charge-r9-a", old.payment.amount_xtr)]
        assert [(row.charge_id, row.amount_xtr) for row in store.confirmed_refunds()] == calls
        await check_views("Звёзды возвращены")
    finally:
        store.close()


@pytest.mark.asyncio
async def test_personal_surfaces_show_replacement_with_confirmed_refund(tmp_path):
    store, service, old, _second = await _real_replaced_paid(tmp_path)
    try:
        refund = RefundRecord(
            refund_id="r9-ref", amount_xtr=int(old.payment.amount_xtr),
            reason_code="superseded_by_bid", status="confirmed",
            created_at=NOW, confirmed_at=NOW)
        orders_view = service.orders
        orders_view.mark_refunded(
            old.order_id, refund, expected_version=old.version,
            idempotency_key="r9-ref", now=NOW)
        fresh = store.get(old.order_id)
        assert fresh.status is OrderStatus.REFUNDED
        assert fresh.financial_state is FinancialState.REFUNDED

        _wire(service)
        bot = FakeBot()

        mine = FakeCallback("sp:mine", bot=bot)
        await panel_handler.shop_panel_callback(mine)
        assert "Заменена новой услугой · Звёзды возвращены" in bot.sent[-1]["text"]

        status = FakeCallback(f"sp:st:{fresh.order_id}", bot=bot)
        await panel_handler.shop_panel_callback(status)
        assert "Заменена новой услугой · Звёзды возвращены" in \
            status.answers[-1]["text"]

        card = FakeCallback(f"sp:o:{fresh.order_id}", bot=bot)
        await panel_handler.shop_panel_callback(card)
        assert "Заменена новой услугой · Звёзды возвращены" in \
            card.message.edited[-1][0]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_ordinary_paid_delivered_without_replacement_stays_normal(tmp_path):
    """A paid executed order without a replacement row stays ordinary done."""
    store, catalog, orders, service, _bot, _grants, _queue = make_stack(tmp_path)
    try:
        checkout = await _checkout_with_conflict(
            orders, catalog, None, buyer=OTHER, target={"text": "робот"})
        paid = await _buy_for(service, checkout, payer=OTHER, charge="charge-n")
        assert paid.outcome == "credited"
        current = orders.store.get(checkout.order_id)
        executing = orders.start_execution(
            current.order_id, expected_version=current.version,
            idempotency_key="exec-n", now=NOW)
        delivered = orders.mark_delivered(
            executing.order_id, expected_version=executing.version,
            idempotency_key="deliver-n", execution_ref="directive:n", now=NOW)
        assert delivered.status is OrderStatus.DELIVERED

        _wire(service)
        bot = FakeBot()

        mine = FakeCallback("sp:mine", bot=bot, user_id=OTHER)
        await panel_handler.shop_panel_callback(mine)
        text = bot.sent[-1]["text"]
        assert "Заменена новой услугой" not in text
        assert "Выполнено" in text or "Действует до" in text

        status = FakeCallback(f"sp:st:{delivered.order_id}", bot=bot,
                              user_id=OTHER)
        await panel_handler.shop_panel_callback(status)
        st = status.answers[-1]["text"]
        assert "Заменена новой услугой" not in st
        assert "Выполнено" in st or "Действует до" in st
    finally:
        store.close()


@pytest.mark.asyncio
async def test_late_unpaid_refund_shows_refund_without_replacement(tmp_path):
    """A late uncredited payment is a refund, never a formal replacement."""
    import tests.test_shop_financial_status_2026_12_13 as fin
    stack, order = await fin._late_payment_stack(tmp_path)
    try:
        _wire(stack.service)
        bot = FakeBot()

        mine = FakeCallback("sp:mine", bot=bot)
        await panel_handler.shop_panel_callback(mine)
        text = bot.sent[-1]["text"]
        assert "Возвращаю звёзды" in text
        assert "Заменена новой услугой" not in text

        status = FakeCallback(f"sp:st:{order.order_id}", bot=bot)
        await panel_handler.shop_panel_callback(status)
        st = status.answers[-1]["text"]
        assert "Возвращаю звёзды" in st
        assert "Заменена новой услугой" not in st

        card = FakeCallback(f"sp:o:{order.order_id}", bot=bot)
        await panel_handler.shop_panel_callback(card)
        ct = card.message.edited[-1][0]
        assert "Возвращаю звёзды" in ct
        assert "Заменена новой услугой" not in ct
    finally:
        await stack.close()
