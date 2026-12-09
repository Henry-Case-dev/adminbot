"""Paid purchases on the virtual Telegram stand use the real Dispatcher.

Regression for TELEGRAM-VIRTUAL-SIM-01: ``purchase`` used to call
``ShopPaymentService.handle_successful_payment`` directly.  That is a useful
integration test of the service, but not the full user path.  These tests pin
the mechanism: a paid purchase must create a real invoice, answer the real
``pre_checkout_query`` handler, perform the independent external Stars charge
and deliver a real ``successful_payment`` message through
``dispatcher.feed_update`` to the handler registered by ``setup_shop``.

The production services and handlers are the real ones; only the Telegram
transport/Stars world is simulated.  The observation wrapper delegates to the
original method, so it observes the call rather than replacing it.
"""
from __future__ import annotations

import traceback

import pytest
from aiogram.types import SuccessfulPayment

from services.shop_catalog import ProductKey
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_TARGET,
    VirtualStarsError,
    build_stack,
    moderation_target,
    purchase,
    virtual_star_balance,
)
from tests.test_virtual_telegram_sim_vote import _fixed_people, _policy

PRICE = 75
TERM = 600


def _target():
    return moderation_target(target_user_id=DEFAULT_TARGET,
                             duration_seconds=TERM)


def _document():
    return _policy(capability="mute", target_user_id=DEFAULT_TARGET,
                   duration_seconds=TERM)


@pytest.mark.asyncio
async def test_purchase_payment_reaches_real_handler_via_dispatcher(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1)
    try:
        observed: list[dict] = []
        original = stack.service.handle_successful_payment

        async def _observed(**kwargs):
            files = [frame.filename.replace("\\", "/")
                     for frame in traceback.extract_stack()]
            observed.append({"files": files, "kwargs": kwargs})
            return await original(**kwargs)

        stack.service.handle_successful_payment = _observed

        order = await purchase(
            stack, ProductKey.MODERATION, price=PRICE, buyer=DEFAULT_BUYER,
            duration_seconds=TERM, target=_target(), vote_policy=_document())

        # Exactly one real handler invocation, and its call stack is the
        # Dispatcher -> handlers/shop.py route, not a direct test call.
        assert len(observed) == 1, observed
        files = observed[0]["files"]
        assert any(name.endswith("handlers/shop.py") for name in files), files
        assert any("dispatcher" in name for name in files), files
        assert stack.precheckout_updates == 1
        assert stack.successful_payment_updates == 1

        # The external charge is real and the product recorded the same charge.
        charge_id = observed[0]["kwargs"]["charge_id"]
        assert charge_id
        assert stack.shop_store.charge_entry(charge_id) is not None
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000 - PRICE
        assert virtual_star_balance(stack, stack.session.bot_id) == PRICE
        assert len([tx for tx in stack.session.star_history
                    if tx.amount > 0]) == 1

        # The order is queued by the handler, but not executed yet.
        assert stack.vote_store.list_for_order(order.order_id) == []
        await stack.run_shop_worker()
        assert stack.vote_store.list_for_order(order.order_id)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_purchase_replayed_payment_update_does_not_charge_again(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1)
    try:
        order = await purchase(
            stack, ProductKey.MODERATION, price=PRICE, buyer=DEFAULT_BUYER,
            duration_seconds=TERM, target=_target(), vote_policy=_document())
        charge = next(tx for tx in stack.session.star_history if tx.amount > 0)
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000 - PRICE

        payment = SuccessfulPayment(
            currency="XTR", total_amount=PRICE,
            invoice_payload=str(charge.invoice_payload),
            telegram_payment_charge_id=str(charge.id),
            provider_payment_charge_id=f"provider-{charge.id}",
            is_recurring=False, is_first_recurring=False)
        await stack.feed(
            message=stack.session.make_successful_payment_message(
                payment, DEFAULT_BUYER))

        # The replay reached the handler through the Dispatcher but moved no
        # money and did not create a second charge fact.
        assert stack.successful_payment_updates == 2
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000 - PRICE
        assert virtual_star_balance(stack, stack.session.bot_id) == PRICE
        assert len([tx for tx in stack.session.star_history
                    if tx.amount > 0]) == 1
        assert stack.shop_store.charge_entry(str(charge.id)) is not None
        assert stack.vote_store.list_for_order(order.order_id) == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_purchase_without_external_balance_is_explicit_failure(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1, star_balances={})
    try:
        with pytest.raises(VirtualStarsError):
            await purchase(
                stack, ProductKey.MODERATION, price=PRICE,
                buyer=DEFAULT_BUYER, duration_seconds=TERM,
                target=_target(), vote_policy=_document())
        # No fake success: no positive external transaction, no handler run.
        assert not [tx for tx in stack.session.star_history if tx.amount > 0]
        assert stack.successful_payment_updates == 0
        assert stack.purchases == []
    finally:
        await stack.close()
