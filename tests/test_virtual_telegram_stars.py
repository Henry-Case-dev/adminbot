"""Deterministic virtual Telegram Stars economy + real payment handlers.

The simulator owns the external Stars state (balances, invoices, charges,
refund history); Adminbot owns its journal/orders.  Tests compare both, never
using one as the other's expected value.
"""
from __future__ import annotations

import pytest

from services import shop_catalog
from services.shop_catalog import ProductKey
from services.shop_store import TelegramRefundAPI, reconcile_refunds_async
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    VirtualParticipant,
    DEFAULT_OWNER,
    DEFAULT_TARGET,
    UnsupportedTelegramMethod,
    VirtualStarsError,
    admit_virtual_payment,
    build_stack,
    moderation_target,
    open_virtual_invoice,
    virtual_precheckout,
    virtual_refund,
    virtual_star_balance,
)
from tests.test_virtual_telegram_sim_vote import _fixed_people, _policy

PRICE = 100
TERM = 600


async def _paid_moderation(stack):
    return await open_virtual_invoice(
        stack, ProductKey.MODERATION, price=PRICE,
        buyer=DEFAULT_BUYER, duration_seconds=TERM,
        target=moderation_target(target_user_id=DEFAULT_TARGET,
                                 duration_seconds=TERM),
        vote_policy=_policy(capability="mute",
                            target_user_id=DEFAULT_TARGET,
                            duration_seconds=TERM))


@pytest.mark.asyncio
async def test_invoice_creation_does_not_move_stars(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        result = await _paid_moderation(stack)
        assert result.invoice is not None
        invoice = stack.session.invoice_by_payload(result.invoice.payload)
        assert invoice is not None
        assert invoice.currency == "XTR"
        assert invoice.total_amount == PRICE
        assert invoice.created_at == int(stack.clock["now"])
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_invalid_invoice_is_explicit_not_auto_true(tmp_path):
    stack = await build_stack(tmp_path, price=PRICE)
    try:
        with pytest.raises(VirtualStarsError):
            stack.session.create_virtual_invoice(
                chat_id=-100, message_id=1, title="x", description="x",
                payload="p", currency="USD", total_amount=10)
        with pytest.raises(VirtualStarsError):
            stack.session.create_virtual_invoice(
                chat_id=-100, message_id=1, title="x", description="x",
                payload="p", currency="XTR", total_amount=0)

        class _SendPaymentForm:
            pass

        with pytest.raises(UnsupportedTelegramMethod):
            await stack.session.make_request(stack.bot, _SendPaymentForm())
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_positive_precheckout_is_not_payment(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        decision = await virtual_precheckout(stack, result.invoice,
                                             DEFAULT_BUYER)
        assert decision["answered"] is True
        assert decision["timely"] is True
        assert decision["ok"] is True
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_successful_payment_charges_once_and_executes(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        payment = await admit_virtual_payment(stack, result.invoice,
                                              DEFAULT_BUYER)
        assert payment.currency == "XTR"
        assert payment.total_amount == PRICE
        assert payment.telegram_payment_charge_id
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        assert virtual_star_balance(stack, stack.session.bot_id) == 100
        # The real handler/executor queues the order and publishes the vote.
        await stack.run_shop_worker()
        votes = stack.vote_store.list_for_order(result.order.order_id)
        assert votes, "the real executor did not publish the vote"
        # Exact one external charge and one recorded payment fact.
        assert len([tx for tx in stack.session.star_history
                    if tx.amount > 0]) == 1
        entry = stack.shop_store.charge_entry(
            payment.telegram_payment_charge_id)
        assert entry is not None
        assert entry.amount_xtr == PRICE
        # Delivering the same successful_payment again is a replay, not money.
        await stack.feed(message=stack.session.make_successful_payment_message(
            payment, DEFAULT_BUYER))
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        assert virtual_star_balance(stack, stack.session.bot_id) == 100
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_negative_and_late_precheckout_do_not_charge(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        negative = await virtual_precheckout(
            stack, result.invoice, DEFAULT_BUYER, amount=PRICE - 1)
        assert negative["ok"] is False
        late = await virtual_precheckout(
            stack, result.invoice, DEFAULT_BUYER, timely=False)
        assert late["timely"] is False
        no_answer = await virtual_precheckout(
            stack, result.invoice, DEFAULT_BUYER, answer=False)
        assert no_answer["answered"] is False
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_insufficient_balance_does_not_charge(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: PRICE - 1})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        with pytest.raises(VirtualStarsError):
            await admit_virtual_payment(stack, result.invoice, DEFAULT_BUYER)
        assert virtual_star_balance(stack, DEFAULT_BUYER) == PRICE - 1
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_refund_restores_balances_and_is_not_double_applied(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        payment = await admit_virtual_payment(stack, result.invoice,
                                              DEFAULT_BUYER)
        charge = payment.telegram_payment_charge_id
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        assert await virtual_refund(stack, charge) is True
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
        refunds = [tx for tx in stack.session.star_history
                   if tx.transaction_type == "refund"]
        assert len(refunds) == 1
        assert refunds[0].id == charge
        assert refunds[0].receiver_user_id == DEFAULT_BUYER
        # Repeating the external refund is idempotent: no second balance move.
        assert await virtual_refund(stack, charge) is True
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert len([tx for tx in stack.session.star_history
                    if tx.transaction_type == "refund"]) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_star_transactions_and_bot_balance_are_external(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        payment = await admit_virtual_payment(stack, result.invoice,
                                              DEFAULT_BUYER)
        charge = payment.telegram_payment_charge_id
        page = await stack.bot.get_star_transactions(limit=10)
        txs = list(page.transactions)
        assert len(txs) >= 1
        incoming = [tx for tx in txs if int(tx.amount) > 0]
        assert incoming and incoming[0].id == charge
        assert incoming[0].source is not None
        assert int(incoming[0].source.user.id) == DEFAULT_BUYER
        assert await virtual_refund(stack, charge) is True
        page = await stack.bot.get_star_transactions(limit=10)
        refunds = [tx for tx in page.transactions if int(tx.amount) < 0]
        assert refunds and refunds[0].id == charge
        assert refunds[0].receiver is not None
        assert int(refunds[0].receiver.user.id) == DEFAULT_BUYER
        balance = await stack.bot.get_my_star_balance()
        assert int(balance.amount) == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_refund_outbox_uses_real_port_and_virtual_history(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        payment = await admit_virtual_payment(stack, result.invoice,
                                              DEFAULT_BUYER)
        charge = payment.telegram_payment_charge_id
        # A negative final vote creates the real refund outbox row.
        await stack.run_shop_worker()
        vote = stack.vote_store.list_for_order(result.order.order_id)[-1]
        from services import shop_votes as votes_mod
        await stack.cast(vote.vote_id, DEFAULT_OWNER, votes_mod.OPTION_NO)
        stack.advance(TERM + 1)
        await stack.run_vote_worker()
        api = TelegramRefundAPI(stack.bot, stack.shop_store)
        await reconcile_refunds_async(
            stack.shop_store, stack.orders, api,
            now=stack.now, star_port=stack.bot)
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
        assert any(tx.transaction_type == "refund"
                   for tx in stack.session.star_history)
    finally:
        await stack.close()


async def _settle_vote(stack, order, *, yes=2, no=0, after_publish=None):
    from services import shop_votes as votes_mod
    await stack.run_shop_worker()
    vote = stack.vote_store.list_for_order(order.order_id)[-1]
    if after_publish is not None:
        after_publish()
    voters = [11, 12, 13, 30000, 5006]
    index = 0
    for _ in range(int(yes)):
        await stack.cast(vote.vote_id, voters[index], votes_mod.OPTION_YES)
        index += 1
    for _ in range(int(no)):
        await stack.cast(vote.vote_id, voters[index], votes_mod.OPTION_NO)
        index += 1
    poll = stack.session.polls.get(vote.poll_id or "")
    if poll:
        closes = int(poll.get("closes_at") or 0)
        stack.advance(max(1, closes - int(stack.clock["now"]) + 1))
    for _ in range(20):
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        if row is not None and row.state in ("decided", "executed", "failed"):
            break
    return stack.vote_store.get(vote.vote_id), vote


@pytest.mark.asyncio
async def test_execution_error_after_paid_vote_refunds(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        payment = await admit_virtual_payment(stack, result.invoice,
                                              DEFAULT_BUYER)
        # The external restriction API fails during effect apply.
        row, vote = await _settle_vote(
            stack, result.order, yes=2, no=0,
            after_publish=lambda: setattr(
                stack.session, "bot_can_restrict", False))
        assert row is not None
        assert stack.vote_store.get(vote.vote_id).result.get("approved") is True
        api = TelegramRefundAPI(stack.bot, stack.shop_store)
        from services.shop_store import reconcile_refunds_async
        await reconcile_refunds_async(
            stack.shop_store, stack.orders, api,
            now=stack.now, star_port=stack.bot)
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
        assert any(tx.transaction_type == "refund"
                   for tx in stack.session.star_history)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_cancel_before_payment_does_not_charge(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        # The user closes the payment window after a positive precheckout.
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
        assert not [tx for tx in stack.session.star_history if tx.amount > 0]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_two_independent_payments_have_different_charge_ids(tmp_path):
    buyer2 = 7010
    people = _fixed_people() + [
        VirtualParticipant(buyer2, "member", first_name="Второй",
                           username="buyer2")]
    stack = await build_stack(
        tmp_path, price=PRICE, participants=people,
        member_count=len(people) + 1,
        star_balances={DEFAULT_BUYER: 1000, buyer2: 1000})
    try:
        first = await _paid_moderation(stack)
        second = await open_virtual_invoice(
            stack, ProductKey.MODERATION, price=PRICE, buyer=buyer2,
            duration_seconds=TERM,
            target=moderation_target(target_user_id=5006,
                                     duration_seconds=TERM),
            vote_policy=_policy(capability="mute", target_user_id=5006,
                                duration_seconds=TERM))
        await virtual_precheckout(stack, first.invoice, DEFAULT_BUYER)
        pay1 = await admit_virtual_payment(stack, first.invoice, DEFAULT_BUYER)
        await virtual_precheckout(stack, second.invoice, buyer2)
        pay2 = await admit_virtual_payment(stack, second.invoice, buyer2)
        assert pay1.telegram_payment_charge_id \
            != pay2.telegram_payment_charge_id
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        assert virtual_star_balance(stack, buyer2) == 900
        assert virtual_star_balance(stack, stack.session.bot_id) == 200
        assert len([tx for tx in stack.session.star_history
                    if tx.amount > 0]) == 2
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_invalid_confirmed_payment_refunds_real_payer(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        payment = stack.session.record_unmatched_charge(
            charge_id="orphan-charge-1", payer=DEFAULT_BUYER,
            amount=PRICE, invoice_payload="damaged-payload")
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        await stack.feed(message=stack.session.make_successful_payment_message(
            payment, DEFAULT_BUYER))
        api = TelegramRefundAPI(stack.bot, stack.shop_store)
        from services.shop_store import reconcile_refunds_async
        await reconcile_refunds_async(
            stack.shop_store, stack.orders, api,
            now=stack.now, star_port=stack.bot)
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
        assert any(tx.id == "orphan-charge-1"
                   and tx.transaction_type == "refund"
                   for tx in stack.session.star_history)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restart_preserves_external_economy(tmp_path):
    from tests.support.vote_simulation import restart
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    stack2 = None
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        payment = await admit_virtual_payment(stack, result.invoice,
                                              DEFAULT_BUYER)
        charge = payment.telegram_payment_charge_id
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        stack2 = await restart(stack)
        # External Telegram state (balances/history/invoice) survives.
        assert virtual_star_balance(stack2, DEFAULT_BUYER) == 900
        assert virtual_star_balance(stack2, stack2.session.bot_id) == 100
        assert any(tx.id == charge for tx in stack2.session.star_history)
        assert stack2.shop_store.charge_entry(charge) is not None
        # Re-delivering the same payment after restart is still a replay.
        saved = stack2.session.make_successful_payment_message(
            payment, DEFAULT_BUYER)
        await stack2.feed(message=saved)
        assert virtual_star_balance(stack2, DEFAULT_BUYER) == 900
    finally:
        if stack2 is not None:
            await stack2.close()
        else:
            await stack.close()


@pytest.mark.asyncio
async def test_lost_refund_response_is_actual_refund_without_double(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        payment = await admit_virtual_payment(stack, result.invoice,
                                              DEFAULT_BUYER)
        charge = payment.telegram_payment_charge_id
        stack.session.refund_mode = "lost_response"
        assert await virtual_refund(stack, charge) is False
        # The money actually moved even though Adminbot saw a network error.
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert virtual_star_balance(stack, stack.session.bot_id) == 0
        assert len([tx for tx in stack.session.star_history
                    if tx.transaction_type == "refund"]) == 1
        stack.session.refund_mode = "ok"
        assert await virtual_refund(stack, charge) is True
        assert len([tx for tx in stack.session.star_history
                    if tx.transaction_type == "refund"]) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_free_purchase_has_no_virtual_payment(tmp_path):
    stack = await build_stack(
        tmp_path, price=0, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await open_virtual_invoice(
            stack, ProductKey.MODERATION, price=0,
            buyer=DEFAULT_BUYER, duration_seconds=TERM,
            target=moderation_target(target_user_id=DEFAULT_TARGET,
                                     duration_seconds=TERM),
            vote_policy=_policy(capability="mute",
                                target_user_id=DEFAULT_TARGET,
                                duration_seconds=TERM))
        assert result.invoice is None
        assert result.free_result is not None
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 1000
        assert not stack.session.star_history
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_duplicate_actual_charge_is_refunded_without_second_effect(tmp_path):
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        first = await admit_virtual_payment(stack, result.invoice,
                                            DEFAULT_BUYER)
        await stack.run_shop_worker()
        votes_before = len(stack.vote_store.list_for_order(
            result.order.order_id))
        # A second actual Telegram charge with the same payload, new charge id.
        second = await admit_virtual_payment(
            stack, result.invoice, DEFAULT_BUYER,
            charge_id="tg-charge-duplicate", allow_duplicate_charge=True)
        assert second.telegram_payment_charge_id \
            != first.telegram_payment_charge_id
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 800
        assert virtual_star_balance(stack, stack.session.bot_id) == 200
        from services.shop_store import (
            TelegramRefundAPI, reconcile_refunds_async)
        api = TelegramRefundAPI(stack.bot, stack.shop_store)
        await reconcile_refunds_async(
            stack.shop_store, stack.orders, api,
            now=stack.now, star_port=stack.bot)
        assert virtual_star_balance(stack, DEFAULT_BUYER) == 900
        assert virtual_star_balance(stack, stack.session.bot_id) == 100
        refunds = [tx for tx in stack.session.star_history
                   if tx.transaction_type == "refund"]
        assert any(tx.id == "tg-charge-duplicate" for tx in refunds)
        # No second vote/effect for the extra charge.
        assert len(stack.vote_store.list_for_order(
            result.order.order_id)) == votes_before
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_reconcile_distinguishes_equal_payments_by_charge_id(tmp_path):
    from services.shop_store import reconcile_star_transactions
    from tests.support.vote_simulation import SECRET
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        first = await admit_virtual_payment(stack, result.invoice,
                                            DEFAULT_BUYER)
        # A second real charge with the same amount/payload but another id.
        stack.session.record_unmatched_charge(
            charge_id="tg-charge-extra", payer=DEFAULT_BUYER,
            amount=PRICE, invoice_payload=first.invoice_payload)
        report = await reconcile_star_transactions(
            stack.shop_store, stack.bot, secret=SECRET, limit=1,
            max_pages=10)
        assert report.matched_credits == 1
        assert [entry["transaction_id"]
                for entry in report.unrecorded_credits] == ["tg-charge-extra"]
        assert report.truncated is False
    finally:
        await stack.close()

    from services.shop_store import reconcile_star_transactions
    stack = await build_stack(
        tmp_path, price=PRICE, participants=_fixed_people(),
        member_count=len(_fixed_people()) + 1,
        star_balances={DEFAULT_BUYER: 1000})
    try:
        result = await _paid_moderation(stack)
        await virtual_precheckout(stack, result.invoice, DEFAULT_BUYER)
        payment = await admit_virtual_payment(stack, result.invoice,
                                              DEFAULT_BUYER)
        assert payment.telegram_payment_charge_id
        page = await stack.bot.get_star_transactions(offset=0, limit=1)
        assert len(page.transactions) == 1
        from services.shop_store import reconcile_star_transactions
        from tests.support.vote_simulation import SECRET
        report = await reconcile_star_transactions(
            stack.shop_store, stack.bot, secret=SECRET, limit=1,
            max_pages=10)
        assert report.checked >= 1
        assert report.matched_credits >= 1
        assert report.truncated is False
    finally:
        await stack.close()
