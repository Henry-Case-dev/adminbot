"""SHOP-SCHEDULE-CALENDAR-01 r10 — accepted-charge replay identity before
grant/enqueue.

Exact counterexample (runtime-confirmed on candidate ``9d5b27d3``): after an
accepted payment whose first durable enqueue failed (real emergency stop), a
redelivered ``successful_payment`` with the same charge id, a payload that
fails signature verification, and a foreign payer reached the decode-failure
recovery branch.  That branch replayed by charge id alone and issued a second
``ActionGrant``, a ``task_jobs`` row and a managed action for the malformed
update.  The r8 identity guard only covered successfully decoded payloads.

These tests drive the real Telegram handler -> ``ShopPaymentService`` -> real
``ActionGrantsPort`` / ``TaskJobExecutionQueue`` on one SQLite database.  The
execution state is read back with an independent read-only SQLite connection,
never from the product objects under test.  Invalid identity must produce no
grant, job or managed action; a valid accepted replay must still recover
exactly once; unknown and cancelled orders must stay non-executable.
"""
from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest

from handlers import shop as shop_handler
from services import action_grants
from services.shop_catalog import ProductKey
from services.stars_payments import encode_invoice_payload
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    SECRET,
)
from tests.test_shop_acceptance_virtual_e2e import PRICES, make_stack

FOREIGN_PAYER = 7999
CHARGE = "charge:r10-accepted"
ENQUEUE_FAILED_REPLY = (
    "Платёж подтверждён и записан, но запуск не начался. "
    "Напиши /paysupport.")


def _raw(db_path: str, sql: str, params: tuple = ()) -> list[dict]:
    """Read the product's durable state from outside the product objects."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, params)]
    finally:
        conn.close()


def _grant_ids(stack) -> list[str]:
    return [row["grant_id"] for row in _raw(
        stack.path, "SELECT grant_id FROM action_grants ORDER BY issued_at")]


def _job_ids(stack) -> list[str]:
    return [row["job_id"] for row in _raw(
        stack.path, "SELECT job_id FROM task_jobs ORDER BY created_at")]


def _managed_refs(stack) -> list[str]:
    return [row["action_ref"] for row in _raw(
        stack.path,
        "SELECT action_ref FROM action_managed_actions ORDER BY action_ref")]


def _order_row(stack, order_id: str) -> dict:
    rows = _raw(
        stack.path,
        "SELECT order_id, status, financial_state, execution_ref, "
        "payment_charge_id, version FROM shop_orders WHERE order_id=?",
        (order_id,))
    assert len(rows) == 1, rows
    return rows[0]


def _ledger(stack, order_id: str) -> list[dict]:
    return _raw(
        stack.path,
        "SELECT kind, amount_xtr, balance_effect_xtr, requires_refund, "
        "payer_user_id, charge_id FROM shop_ledger WHERE order_id=? "
        "ORDER BY created_at, rowid",
        (order_id,))


def _snapshot(stack, order_id: str) -> dict:
    return {
        "order": _order_row(stack, order_id),
        "ledger": _ledger(stack, order_id),
        "grants": _grant_ids(stack),
        "jobs": _job_ids(stack),
        "managed": _managed_refs(stack),
    }


def _tamper_signature(payload: str) -> str:
    """Keep the five-part shape but corrupt the HMAC signature."""
    parts = payload.split("|")
    assert len(parts) == 5, payload
    signature = parts[4]
    parts[4] = ("A" if signature[0] != "A" else "B") + signature[1:]
    return "|".join(parts)


class _FakePaymentMessage:
    """Only the Telegram transport object is a fixture; the handler is real."""

    def __init__(self, *, user_id: int, chat_id: int, currency: str,
                 amount: int, payload: str, charge: str, date) -> None:
        self.from_user = SimpleNamespace(id=int(user_id))
        self.chat = SimpleNamespace(id=int(chat_id))
        message = self

        class _Bot:
            id = 4242

            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status="member", is_member=True)

            async def send_message(self, **kwargs):
                message.replies.append(str(kwargs.get("text") or ""))
                return SimpleNamespace(message_id=len(message.replies))

        self.bot = _Bot()
        self.date = date
        self.successful_payment = SimpleNamespace(
            currency=currency,
            total_amount=int(amount),
            invoice_payload=payload,
            telegram_payment_charge_id=charge,
            provider_payment_charge_id=None,
        )
        self.replies: list[str] = []

    async def answer(self, text, **_kwargs) -> None:
        self.replies.append(text)


async def _drive_payment(stack, *, user_id: int = DEFAULT_BUYER,
                         currency: str = "XTR", amount: int,
                         payload: str, charge: str = CHARGE):
    shop_handler.setup_shop(stack.service)
    message = _FakePaymentMessage(
        user_id=user_id, chat_id=DEFAULT_CHAT, currency=currency,
        amount=amount, payload=payload, charge=charge, date=stack.now)
    await shop_handler.shop_successful_payment(message)
    return message


async def _paid_image_order(stack):
    result = await stack.service.start_purchase(
        ProductKey.IMAGE_GENERATION, user_id=DEFAULT_BUYER,
        chat_id=DEFAULT_CHAT, now=stack.now)
    assert result.order.status.value == "awaiting_payment"
    assert result.invoice is not None
    return result.order, result.invoice


async def _accepted_without_execution(stack, order, invoice) -> None:
    """Accept the charge while the real grant port is stopped, then clear it.

    This is the real recovery precondition: the payment fact is durable but
    nothing executable exists yet.  The stop is a production control API, not
    a fake grant/queue implementation.
    """
    scope = f"chat:{DEFAULT_CHAT}"
    stop = await action_grants.engage_emergency_stop(
        stack.db, scope_key=scope, admin_verified=True,
        reason="r10-regression-accepted-replay", now=stack.now.timestamp())
    try:
        message = await _drive_payment(
            stack, amount=int(invoice.amount_xtr), payload=invoice.payload)
        assert message.replies == [ENQUEUE_FAILED_REPLY], message.replies
        row = _order_row(stack, order.order_id)
        assert row["status"] == "paid", row
        assert row["execution_ref"] is None, row
        assert _grant_ids(stack) == []
        assert _job_ids(stack) == []
        assert _managed_refs(stack) == []
    finally:
        cleared = await action_grants.clear_emergency_stop(
            stack.db, scope_key=scope, admin_verified=True,
            expected_generation=stop.generation,
            now=stack.now.timestamp())
        assert cleared


@pytest.mark.asyncio
@pytest.mark.parametrize("variant", [
    "tampered_payload_foreign_payer",
    "foreign_payer",
    "wrong_amount",
    "wrong_currency",
    "wrong_nonce",
    "foreign_order",
])
async def test_invalid_replay_of_accepted_charge_never_grants_or_enqueues(
        tmp_path, variant):
    """The r8 gap: a malformed accepted replay reaches grant/enqueue."""
    stack = await make_stack(tmp_path)
    try:
        order, invoice = await _paid_image_order(stack)
        amount = int(invoice.amount_xtr)
        assert amount == PRICES[ProductKey.IMAGE_GENERATION]
        order_id = order.order_id
        await _accepted_without_execution(stack, order, invoice)
        before = _snapshot(stack, order_id)
        assert before["order"]["status"] == "paid"
        assert before["order"]["execution_ref"] is None
        assert before["grants"] == []
        assert before["jobs"] == []
        assert before["managed"] == []
        assert len(before["ledger"]) == 1
        assert before["ledger"][0]["kind"] == "payment_credit"
        assert before["ledger"][0]["payer_user_id"] == DEFAULT_BUYER

        user_id, currency, total, payload = (
            DEFAULT_BUYER, "XTR", amount, invoice.payload)
        if variant == "tampered_payload_foreign_payer":
            user_id = FOREIGN_PAYER
            payload = _tamper_signature(invoice.payload)
        elif variant == "foreign_payer":
            user_id = FOREIGN_PAYER
        elif variant == "wrong_amount":
            total = amount + 1
        elif variant == "wrong_currency":
            currency = "USD"
        elif variant == "wrong_nonce":
            payload = encode_invoice_payload(
                order_id=order_id, nonce="r10-stale-nonce",
                amount_xtr=amount, secret=SECRET)
        elif variant == "foreign_order":
            payload = encode_invoice_payload(
                order_id="r10-missing-order", nonce="r10-foreign-nonce",
                amount_xtr=amount, secret=SECRET)
        else:      # pragma: no cover - parametrization guard
            raise AssertionError(variant)

        malformed = await _drive_payment(
            stack, user_id=user_id, currency=currency, amount=total,
            payload=payload)
        assert malformed.replies == [], malformed.replies
        assert _snapshot(stack, order_id) == before

        # The same malformed update is still refused on repeat.
        repeated = await _drive_payment(
            stack, user_id=user_id, currency=currency, amount=total,
            payload=payload)
        assert repeated.replies == [], repeated.replies
        assert _snapshot(stack, order_id) == before

        # The valid accepted replay still recovers exactly one executable.
        recovered = await _drive_payment(
            stack, amount=amount, payload=invoice.payload)
        assert recovered.replies == [], recovered.replies
        after = _snapshot(stack, order_id)
        assert len(after["grants"]) == 1, after
        assert len(after["jobs"]) == 1, after
        assert len(after["managed"]) == 1, after
        assert after["order"]["status"] == "paid"
        assert after["order"]["execution_ref"] == after["jobs"][0]
        assert after["ledger"] == before["ledger"]

        # A duplicate of the valid replay stays idempotent.
        duplicate = await _drive_payment(
            stack, amount=amount, payload=invoice.payload)
        assert duplicate.replies == [], duplicate.replies
        assert _snapshot(stack, order_id) == after
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_unknown_and_cancelled_orders_never_grant_or_enqueue(tmp_path):
    """Controls: non-order and terminal-order charges stay non-executable."""
    stack = await make_stack(tmp_path)
    try:
        # Unknown order: a correctly signed payload for a missing order.
        unknown_charge = "charge:r10-unknown"
        unknown_payload = encode_invoice_payload(
            order_id="r10-missing-order", nonce="r10-unknown-nonce",
            amount_xtr=PRICES[ProductKey.IMAGE_GENERATION], secret=SECRET)
        unknown = await _drive_payment(
            stack, amount=PRICES[ProductKey.IMAGE_GENERATION],
            payload=unknown_payload, charge=unknown_charge)
        assert unknown.replies, unknown.replies
        assert _grant_ids(stack) == []
        assert _job_ids(stack) == []
        assert _managed_refs(stack) == []
        unknown_ledger = _ledger(stack, f"unknown:{unknown_charge}")
        assert [row["kind"] for row in unknown_ledger] == [
            "unsolicited_payment"]
        assert unknown_ledger[0]["requires_refund"] == 1

        # Cancelled order: a real order, cancelled before the charge arrives.
        order, invoice = await _paid_image_order(stack)
        stack.orders.cancel(
            order.order_id, expected_version=order.version,
            idempotency_key="r10-cancel", reason="buyer_closed",
            now=stack.now)
        cancelled_charge = "charge:r10-cancelled"
        cancelled = await _drive_payment(
            stack, amount=int(invoice.amount_xtr), payload=invoice.payload,
            charge=cancelled_charge)
        assert cancelled.replies, cancelled.replies
        assert _grant_ids(stack) == []
        assert _job_ids(stack) == []
        assert _managed_refs(stack) == []
        cancelled_order = _order_row(stack, order.order_id)
        assert cancelled_order["status"] == "cancelled", cancelled_order
        assert cancelled_order["execution_ref"] is None, cancelled_order
        cancelled_ledger = _ledger(stack, order.order_id)
        assert [row["kind"] for row in cancelled_ledger] == [
            "late_payment_credit"]
        assert cancelled_ledger[0]["requires_refund"] == 1
    finally:
        await stack.close()
