"""SHOP-INTERFACE-LIFECYCLE-01 rev50 — admin-free order status vs price.

An ``ADMIN_BYPASS`` authorization waives payment only.  It must not rename the
lifecycle status to an owner role label or hide the real queued/executing/
completed/cancelled/failed state.  The actual price stays ``Бесплатно`` and is
rendered separately by the existing price renderer.
"""
from __future__ import annotations

import pytest

from services import shop_panel as panel
from services.shop_catalog import (
    AuthorizationSource,
    OfferContext,
    ProductKey,
    ViewerContext,
)
from services.shop_execution import ShopEffectRegistry
from services.shop_orders import FinancialState, OrderStatus
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    OTHER,
    FakeAccess,
    add_effect,
    make_stack,
    setup,
    settings_values,
)


def _admin_stack():
    effects = ShopEffectRegistry()
    add_effect(effects)
    return setup(make_stack(
        effects=effects, values=settings_values(),
        access=FakeAccess(admin=True)))


async def _authorized(stack, user_id=BUYER):
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=user_id, chat_id=CHAT,
        duration_seconds=3600)
    order = result.order
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert order.financial_state is FinancialState.ADMIN_BYPASS
    return order


def _awaiting(stack, user_id):
    draft = stack.orders.create_draft(
        buyer_user_id=user_id, product_key=ProductKey.PERSONALITY,
        chat_id=CHAT, now=NOW)
    context = OfferContext(
        chat_id=CHAT,
        viewer=ViewerContext(user_id=user_id, is_global_admin=True,
                             global_admin_acl=True))
    quoted = stack.orders.freeze_quote(
        draft.order_id, context=context, expected_version=draft.version,
        idempotency_key=f"q:{draft.order_id}", duration_seconds=3600,
        now=NOW, catalog=stack.catalog)
    return stack.orders.begin_checkout(
        quoted.order_id, expected_version=quoted.version,
        idempotency_key=f"chk:{draft.order_id}", now=NOW)


def test_admin_bypass_pending_keeps_lifecycle_status_and_price():
    stack = _admin_stack()
    awaiting = _awaiting(stack, BUYER)
    assert awaiting.status is OrderStatus.AWAITING_PAYMENT
    assert awaiting.quote.authorization_source is \
        AuthorizationSource.ADMIN_BYPASS
    assert panel.status_text(awaiting, now=NOW) == "Ожидаю оплату"
    purchases = panel.purchases_text([awaiting])
    assert "Ожидаю оплату" in purchases
    assert "Для вас бесплатно" in purchases
    assert "10 ★" in purchases
    assert "владельца" not in purchases


@pytest.mark.asyncio
async def test_admin_bypass_stages_show_real_status_not_owner_label():
    stack = _admin_stack()
    authorized = await _authorized(stack)
    status = panel.status_text(authorized, now=NOW)
    assert status == "Запущено"
    assert "владельца" not in status
    # Authorization is not completion.
    assert not status.startswith("Действует")
    assert status != "Выполнено"
    assert panel.order_price_text(authorized) == "10 ★ · Для вас бесплатно"
    assert panel.order_card_view(authorized).text.count("Запущено") == 1
    assert "владельца" not in panel.order_card_view(authorized).text

    executing = stack.orders.start_execution(
        authorized.order_id, expected_version=authorized.version,
        idempotency_key="exec", now=NOW)
    assert panel.status_text(executing, now=NOW) == "Выполняю поручение"
    assert "Для вас бесплатно" in panel.purchases_text([executing])
    assert "Выполняю поручение" in panel.purchases_text([executing])

    delivered = stack.orders.mark_delivered(
        executing.order_id, expected_version=executing.version,
        idempotency_key="deliver", execution_ref="directive:1", now=NOW)
    delivered_status = panel.status_text(delivered, now=NOW)
    assert delivered_status.startswith("Действует до")
    assert "владельца" not in delivered_status
    delivered_list = panel.purchases_text([delivered])
    assert "Для вас бесплатно" in delivered_list
    assert "владельца" not in delivered_list
    # The list renders at wall-clock now: an elapsed term is completed, a
    # current one is active; both are real lifecycle states, never a role.
    assert ("Выполнено" in delivered_list
            or "Действует до" in delivered_list)

    failing = await _authorized(stack)
    running = stack.orders.start_execution(
        failing.order_id, expected_version=failing.version,
        idempotency_key="exec-fail", now=NOW)
    failed = stack.orders.mark_failed(
        running.order_id, expected_version=running.version,
        idempotency_key="fail", failure_reason="boom", now=NOW)
    assert panel.status_text(failed, now=NOW) == "Не получилось."
    assert "Для вас бесплатно" in panel.purchases_text([failed])

    cancelled_order = await _authorized(stack)
    cancelled = stack.orders.cancel(
        cancelled_order.order_id, expected_version=cancelled_order.version,
        idempotency_key="cancel", reason="rev50", now=NOW)
    assert panel.status_text(cancelled, now=NOW) == "Отменено"
    assert "Для вас бесплатно" in panel.purchases_text([cancelled])


@pytest.mark.asyncio
async def test_owner_and_global_admin_bypass_render_identically():
    stack = _admin_stack()
    owner_order = await _authorized(stack, BUYER)
    admin_order = await _authorized(stack, OTHER)
    owner_status = panel.status_text(owner_order, now=NOW)
    admin_status = panel.status_text(admin_order, now=NOW)
    assert owner_status == admin_status == "Запущено"
    assert "владельца" not in owner_status
    owner_text = panel.purchases_text([owner_order])
    admin_text = panel.purchases_text([admin_order])
    assert owner_text == admin_text
    assert "Для вас бесплатно" in owner_text
    assert panel.order_price_text(owner_order) == \
        panel.order_price_text(admin_order) == "10 ★ · Для вас бесплатно"
