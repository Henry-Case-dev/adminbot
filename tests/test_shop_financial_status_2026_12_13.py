"""SHOP-DYNAMIC-PANEL-01 rev4 — canonical late-payment refund rendering.

The order is an uncredited late payment: its canonical ``financial_state``
stays ``AWAITING_PAYMENT``, while the ledger/refund outbox holds the real
refund. These tests prove the presentation boundary (native panel + web) uses
that single money source, without a text postprocessor or a forged paid order.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services import shop_panel
from services.shop_catalog import MappingSettings, ProductKey, ShopCatalog
from services.shop_context import (
    BotVotePort,
    ClaimContextPort,
    ShopContextProvider,
    StoreSlotPort,
)
from services.shop_orders import FinancialState, OrderStatus
from services.shop_store import TelegramRefundAPI, reconcile_refunds_async
from tests.support.vote_simulation import (
    DEFAULT_CHAT,
    build_stack,
    personality_target,
    purchase,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
CHAT = DEFAULT_CHAT
BUYER = 7001
FUTURE = int(NOW.timestamp()) + 3600
HOUR = 3600


class _MemOverrides:
    def __init__(self):
        self.docs = {}

    async def get(self, chat_id):
        return self.docs.get(int(chat_id))

    async def apply(self, chat_id, document):
        self.docs[int(chat_id)] = dict(document)
        return True

    async def clear(self, chat_id, **_kwargs):
        self.docs.pop(int(chat_id), None)
        return True


class _Access:
    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot
        from services.shop_catalog import ViewerContext
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id)))


def _claim_aware_provider(stack):
    port = ClaimContextPort(
        stack.shop_store, legacy=StoreSlotPort(stack.shop_store),
        allow_replacement=True, catalog=stack.catalog,
        now_fn=lambda: stack.now)
    stack.service.context_provider = ShopContextProvider(
        catalog=stack.catalog, access_port=_Access(),
        slot_port=port, vote_port=BotVotePort(stack.bot),
        effects=stack.effects, claim_port=port,
        now_fn=lambda: stack.now)
    return port


async def _late_payment_stack(tmp_path):
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality_vote.price_xtr": 0,
    }))
    stack = await build_stack(tmp_path, catalog=catalog, now=NOW,
                              members={BUYER: "member"})
    from services.shop_personality_effect import PersonalityEffect
    stack.effects.register(
        ProductKey.PERSONALITY,
        PersonalityEffect(db=stack.db, overrides=_MemOverrides(),
                          now_fn=lambda: stack.now))
    _claim_aware_provider(stack)
    frozen = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=HOUR, target={"text": "Ты пират"}, now=stack.now)
    invoice = frozen.invoice
    await purchase(
        stack, ProductKey.PERSONALITY_VOTE, buyer=BUYER, price=0,
        duration_seconds=HOUR,
        target=personality_target(text="коллективная личность"))
    await stack.run_shop_worker()
    payment = await stack.service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
        total_amount=int(invoice.amount_xtr),
        invoice_payload=invoice.payload,
        charge_id="charge-late-panel", paid_at=stack.now, now=stack.now)
    assert payment.outcome == "late_payment"
    return stack, frozen.order


def _late_entry(stack, order_id):
    return next(e for e in stack.shop_store.entries_for_order(order_id)
                if e.requires_refund)


def test_status_text_projection_preserves_pure_contract():
    order = SimpleNamespace(
        status=OrderStatus.AWAITING_PAYMENT, payment=None,
        financial_state=FinancialState.AWAITING_PAYMENT,
        product_key=ProductKey.PERSONALITY, quote=None,
        created_at=NOW, updated_at=NOW, refund=None)
    # Store-less caller stays honest (no invented refund).
    assert shop_panel.status_text(order) == "Ожидаю оплату"
    assert shop_panel.status_text(
        order, late_refund_state="pending") == "Возвращаю звёзды"
    assert shop_panel.status_text(
        order, late_refund_state="attention") == "Проверяю состояние платежа"
    assert shop_panel.status_text(
        order, late_refund_state="confirmed") == "Звёзды возвращены"
    # A valid paid order keeps its ordinary precedence, never the late label.
    paid = SimpleNamespace(
        status=OrderStatus.PAID, payment=SimpleNamespace(amount_xtr=100),
        financial_state=FinancialState.STARS_PAID,
        product_key=ProductKey.PERSONALITY, quote=None,
        created_at=NOW, updated_at=NOW, refund=None)
    assert shop_panel.status_text(
        paid, late_refund_state="pending") == "Оплачено"


@pytest.mark.asyncio
async def test_native_surfaces_render_ledger_refund(tmp_path):
    stack, order = await _late_payment_stack(tmp_path)
    try:
        state = stack.shop_store.late_payment_refund_state(order.order_id)
        assert state == "pending"
        states = shop_panel.late_refund_states_for(
            stack.shop_store, [stack.shop_store.get(order.order_id)])
        assert states == {order.order_id: "pending"}
        assert "Возвращаю звёзды" in shop_panel.purchases_text(
            [stack.shop_store.get(order.order_id)],
            late_refund_states=states)
        assert "Возвращаю звёзды" in shop_panel.order_card_view(
            stack.shop_store.get(order.order_id),
            late_refund_state=state).text
        live = shop_panel.live_state(
            [stack.shop_store.get(order.order_id)],
            viewer_user_id=BUYER, late_refund_states=states, now=NOW)
        rendered = [entry.status for entry in
                    (*live.active, *live.in_process, *live.recent)]
        assert "Возвращаю звёзды" in rendered
        # The order is not forged into a paid/delivered state.
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status is OrderStatus.AWAITING_PAYMENT
        assert fresh.payment is None
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_confirmed_refund_renders_and_web_status(tmp_path):
    stack, order = await _late_payment_stack(tmp_path)
    try:
        entry = _late_entry(stack, order.order_id)
        # Pending → attention → confirmed from the same outbox fact.
        assert stack.shop_store.late_payment_refund_state(
            order.order_id) == "pending"
        stack.shop_store.mark_outbox(entry.entry_id, "attention")
        assert stack.shop_store.late_payment_refund_state(
            order.order_id) == "attention"
        stack.shop_store.mark_outbox(entry.entry_id, "done")
        assert stack.shop_store.late_payment_refund_state(
            order.order_id) == "confirmed"

        fresh = stack.shop_store.get(order.order_id)
        states = shop_panel.late_refund_states_for(
            stack.shop_store, [fresh])
        assert states == {order.order_id: "confirmed"}
        assert "Звёзды возвращены" in shop_panel.purchases_text(
            [fresh], late_refund_states=states)
        assert "Звёзды возвращены" in shop_panel.order_card_view(
            fresh, late_refund_state="confirmed").text

        entries = stack.shop_store.entries_for_order(order.order_id)
        assert fresh.status is OrderStatus.AWAITING_PAYMENT
        assert fresh.payment is None
        assert not [e for e in entries if e.kind.value == "payment_credit"]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_reconcile_confirmed_once_and_rendered_ui(tmp_path):
    stack, order = await _late_payment_stack(tmp_path)
    try:
        api = TelegramRefundAPI(stack.bot, stack.shop_store)
        first = await reconcile_refunds_async(
            stack.shop_store, stack.orders, api, now=stack.now)
        assert first and all(r.get("outcome") == "confirmed"
                             for r in first)
        second = await reconcile_refunds_async(
            stack.shop_store, stack.orders, api, now=stack.now)
        assert not [r for r in second if r.get("outcome") == "confirmed"]
        assert len(stack.session.refunds) == 1
        assert stack.shop_store.outbox_entries() == []
        fresh = stack.shop_store.get(order.order_id)
        assert stack.shop_store.late_payment_refund_state(
            order.order_id) == "confirmed"
        states = shop_panel.late_refund_states_for(
            stack.shop_store, [fresh])
        assert "Звёзды возвращены" in shop_panel.purchases_text(
            [fresh], late_refund_states=states)
        from web.api.shop import _order_display_status
        assert _order_display_status(
            fresh, stack.shop_store.entries_for_order(order.order_id)) \
            == "refund_confirmed"
        # Still an uncredited order: no paid/delivered effect or invoice.
        assert fresh.status is OrderStatus.AWAITING_PAYMENT
        assert fresh.payment is None
        assert not [e for e in stack.shop_store.entries_for_order(
            order.order_id) if e.kind.value == "payment_credit"]
    finally:
        await stack.close()
