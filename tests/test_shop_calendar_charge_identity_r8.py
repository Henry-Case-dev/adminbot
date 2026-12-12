"""SHOP-SCHEDULE-CALENDAR-01 r8 — accepted-charge identity/idempotency.

N1 (Reviewer, runtime-confirmed on r7): a malformed duplicate of an already
accepted charge (same order + same telegram charge id, but foreign payer /
wrong currency / wrong amount) was raised by the verifier and then persisted
by ``_record_confirmed_unmatched`` as a new ``late_payment_credit`` with a
refund outbox row. The reconciler refunded the ORIGINAL payer and moved the
order to ``refunded`` while the delivered job stayed referenced.

These tests bind the canonical contract at the real reverse provider/payment
path: an accepted charge is immutable. A malformed duplicate produces no
ledger, outbox, refund, order, payment, execution_ref, job or grant change;
a valid duplicate stays an idempotent replay; a genuinely new extra charge
still gets its own refund once while the accepted payment is preserved.

Only the external Telegram refund call is simulated (the real reconciler and
``TelegramRefundAPI`` resolve the target; the fake bot records the call).
"""
from __future__ import annotations

import pytest

import tests.test_shop_calendar_reverse_consumer as rc
import tests.test_shop_moderation_intake as ti
from services.shop_store import TelegramRefundAPI, reconcile_refunds_async
from services.stars_payments import SuccessfulPaymentData

REVERSE_BUYER = rc.REVERSE_BUYER
FOREIGN_PAYER = 7999


def _snapshot(stack, order_id: str) -> dict:
    """Every money/identity fact that must not move on a refused duplicate."""
    order = stack.orders.store.get(order_id)
    ledger = sorted(
        (
            entry.kind.value, int(entry.amount_xtr),
            int(entry.balance_effect_xtr), entry.charge_id,
            bool(entry.requires_refund), str(entry.refund_state or ""),
            entry.payer_user_id, entry.idempotency_key,
        )
        for entry in stack.shop_store.entries_for_order(order_id))
    outbox = sorted(
        (entry.kind.value, entry.charge_id, int(entry.amount_xtr),
         str(entry.refund_state or ""), entry.payer_user_id)
        for entry in stack.shop_store.outbox_entries())
    return {
        "ledger": ledger,
        "outbox": outbox,
        "balance": stack.shop_store.balance_xtr(),
        "order_status": order.status.value,
        "order_financial_state": order.financial_state.value,
        "order_version": order.version,
        "payment": (None if order.payment is None else (
            order.payment.charge_id, int(order.payment.amount_xtr),
            order.payment.currency, int(order.payment.payer_user_id))),
        "execution_ref": order.execution_ref,
        "jobs": list(stack.service.execution_queue.jobs),
        "grants": list(stack.grants.issued),
    }


def _durable(snapshot: dict) -> dict:
    """Reopen drops the in-memory fake queue/grant ports; keep the durable."""
    return {key: value for key, value in snapshot.items()
            if key not in ("jobs", "grants")}


async def _accepted(tmp_path, *, action_price: int = 30,
                    charge: str = "charge-accepted"):
    stack = await rc._confirmed_reverse(
        tmp_path, action_price=action_price)
    order = await rc._approved_order(stack)
    result = await rc._pay_and_reconcile(stack, order, charge=charge)
    assert result["payment"].outcome == "credited", result["payment"]
    assert result["jobs"] == 1
    assert result["refund_calls"] == []
    return stack, order


async def _replay(stack, order, *, payer: int, charge: str,
                  amount: int | None = None, currency: str = "XTR",
                  payload: str | None = None):
    payload = payload if payload is not None \
        else stack.bot.invoices[-1]["payload"]
    return await stack.service.handle_successful_payment(
        payer_user_id=int(payer), chat_id=ti.CHAT, currency=currency,
        total_amount=int(order.quote.actual_price_xtr
                         if amount is None else amount),
        invoice_payload=payload, charge_id=charge,
        paid_at=ti.NOW, now=ti.NOW)


async def _reconcile(stack) -> list[dict]:
    calls = []

    async def _refund(**kwargs):
        calls.append(dict(kwargs))
        return True

    stack.bot.refund_star_payment = _refund
    api = TelegramRefundAPI(stack.bot, stack.shop_store)
    await reconcile_refunds_async(
        stack.shop_store, stack.orders, api, now=ti.NOW)
    return calls


def _reopen(tmp_path):
    stack = ti._stack(
        tmp_path, price=75, llm_payload=rc.UNMUTE_JSON,
        bot=ti.FakeBot(statuses={ti.TARGET: "restricted"}))
    rc._catalog_values(stack, action_price=30)
    rc._seed_contributions(stack)
    rc._install_claim_provider(stack)
    return stack


@pytest.mark.asyncio
@pytest.mark.parametrize("variant,payer,amount,currency", [
    ("foreign_payer", FOREIGN_PAYER, None, "XTR"),
    ("wrong_currency", REVERSE_BUYER, None, "USD"),
    ("wrong_amount", REVERSE_BUYER, 251, "XTR"),
])
async def test_malformed_duplicate_of_accepted_charge_is_zero_mutation(
        tmp_path, variant, payer, amount, currency):
    """N1 class: no new ledger/outbox/refund/order/job fact, incl. reopen."""
    with rc._Patches():
        stack, order = await _accepted(tmp_path)
        order_id = order.order_id
        try:
            before = _snapshot(stack, order_id)
            result = await _replay(
                stack, order, payer=payer, charge="charge-accepted",
                amount=amount, currency=currency)
            assert result.outcome not in (
                "credited", "late_payment", "unsolicited_payment",
                "duplicate_charge"), result
            assert _snapshot(stack, order_id) == before

            calls = await _reconcile(stack)
            assert calls == []
            assert _snapshot(stack, order_id) == before
            calls = await _reconcile(stack)
            assert calls == []
            assert _snapshot(stack, order_id) == before

            durable_before = _durable(before)
            payload = stack.bot.invoices[-1]["payload"]
            ti._close(stack)
            stack = None
            reopened = _reopen(tmp_path)
            try:
                calls = await _reconcile(reopened)
                assert calls == []
                after = _durable(_snapshot(reopened, order_id))
                assert after == durable_before
                assert reopened.orders.store.get(order_id).status.value == "paid"
            finally:
                ti._close(reopened)
        finally:
            if stack is not None:
                ti._close(stack)


@pytest.mark.asyncio
async def test_valid_replay_after_price_and_revision_change_is_immutable(
        tmp_path):
    """A valid accepted replay stays replayed after material/claim changes."""
    with rc._Patches():
        stack, order = await _accepted(tmp_path)
        order_id = order.order_id
        try:
            rc._set_action_price(stack, 300)
            stack.shop_store._conn.execute(
                "UPDATE shop_service_claims SET revision=revision+1 "
                "WHERE holder_order_id=?", ("contrib-order-50",))
            stack.shop_store._conn.commit()
            before = _snapshot(stack, order_id)
            result = await _replay(
                stack, order, payer=REVERSE_BUYER,
                charge="charge-accepted")
            assert result.outcome == "replayed", result
            assert _snapshot(stack, order_id) == before
            assert await _reconcile(stack) == []

            durable_before = _durable(before)
            payload = stack.bot.invoices[-1]["payload"]
            ti._close(stack)
            stack = None
            reopened = _reopen(tmp_path)
            try:
                replay = await _replay(
                    reopened, reopened.orders.store.get(order_id),
                    payer=REVERSE_BUYER, charge="charge-accepted",
                    payload=payload)
                assert replay.outcome == "replayed", replay
                assert await _reconcile(reopened) == []
                assert _durable(_snapshot(reopened, order_id)) == durable_before
            finally:
                ti._close(reopened)
        finally:
            if stack is not None:
                ti._close(stack)


@pytest.mark.asyncio
async def test_true_extra_new_charge_refunds_its_own_charge_once(tmp_path):
    """A genuinely new charge still refunds itself; accepted money stays."""
    with rc._Patches():
        stack, order = await _accepted(tmp_path)
        order_id = order.order_id
        try:
            accepted = _snapshot(stack, order_id)
            result = await _replay(
                stack, order, payer=REVERSE_BUYER, charge="charge-extra")
            assert result.outcome == "duplicate_charge", result
            assert result.refund_pending is True

            after = _snapshot(stack, order_id)
            assert after["order_status"] == accepted["order_status"] == "paid"
            assert after["payment"] == accepted["payment"]
            assert after["execution_ref"] == accepted["execution_ref"]
            assert after["jobs"] == accepted["jobs"]
            assert after["balance"] == accepted["balance"]
            extra = [row for row in after["ledger"]
                     if row[3] == "charge-extra"]
            assert len(extra) == 1
            assert extra[0][0] == "duplicate_charge"
            assert extra[0][1] == 250
            assert extra[0][2] == 0  # no second balance effect
            assert [row for row in after["outbox"]
                    if row[1] == "charge-extra"]

            calls = await _reconcile(stack)
            assert len(calls) == 1, calls
            assert calls[0]["telegram_payment_charge_id"] == "charge-extra"
            assert calls[0]["user_id"] == REVERSE_BUYER
            assert await _reconcile(stack) == []

            final = _snapshot(stack, order_id)
            assert final["payment"] == accepted["payment"]
            assert final["execution_ref"] == accepted["execution_ref"]
            assert final["order_status"] == "paid"
            assert [row for row in final["outbox"]
                    if row[1] == "charge-accepted"] == []
        finally:
            ti._close(stack)


@pytest.mark.asyncio
async def test_unmatched_recovery_path_refuses_accepted_charge(tmp_path):
    """The recovery/unmatched owner also refuses an accepted charge."""
    with rc._Patches():
        stack, order = await _accepted(tmp_path)
        try:
            before = _snapshot(stack, order.order_id)
            payment = SuccessfulPaymentData(
                payer_user_id=FOREIGN_PAYER, currency="XTR",
                total_amount=int(order.quote.actual_price_xtr),
                invoice_payload="ignored",
                telegram_payment_charge_id="charge-accepted",
                paid_at=ti.NOW)
            result = stack.service._record_confirmed_unmatched(
                order=stack.orders.store.get(order.order_id),
                payment=payment, reason="forced-accepted-duplicate")
            assert result.outcome == "duplicate_replay", result
            assert result.durable is True
            assert _snapshot(stack, order.order_id) == before
            assert await _reconcile(stack) == []
        finally:
            ti._close(stack)
