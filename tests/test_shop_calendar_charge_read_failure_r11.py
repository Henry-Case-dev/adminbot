"""SHOP-SCHEDULE-CALENDAR-01 r11 — fail closed on charge-fact read error.

Reviewer F3 (r10): ``_existing_charge_fact`` swallowed *any* exception and
returned ``None``, conflating "no payment fact" with "the durable lookup
failed". In the decode-failure branch this let a confirmed replay of an
already accepted charge fall into ``_record_confirmed_unmatched``: the
defense-in-depth guard ``_charge_already_accepted`` reads through the same
helper, failed again, treated the charge as *not accepted*, and wrote an
``unsolicited_payment`` ledger row with ``requires_refund=1`` and a balance
effect for money that was already accepted.

Expected property: a charge-fact read error must fail closed. The service
returns ``payment_unrecorded`` / ``durable=False``, writes no ledger /
outbox / job / grant / managed action, and never reports a fictitious
success. The accepted payment stays untouched and a later valid replay
still recovers exactly once.

These tests drive the real Telegram handler -> ``ShopPaymentService`` ->
real ``ActionGrantsPort`` / ``TaskJobExecutionQueue`` on one SQLite
database. The only fixture is the Telegram transport object and a read
failure injected at the real ``SQLiteShopStore.charge_entry`` boundary
(the product mechanism is not replaced). Execution state is read back with
an independent read-only SQLite connection, never from product objects.
"""
from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest

from handlers import shop as shop_handler
from services import action_grants
from services.shop_catalog import ProductKey
from services.shop_grants import ActionGrantsPort
from services.shop_runtime import TaskJobExecutionQueue
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.stars_payments import encode_invoice_payload
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    SECRET,
)
from tests.test_shop_acceptance_virtual_e2e import PRICES, make_stack

FOREIGN_PAYER = 7999
CHARGE = "charge:r11-accepted"
ENQUEUE_FAILED_REPLY = (
    "Платёж подтверждён и записан, но запуск не начался. "
    "Напиши /paysupport.")
PAYMENT_UNRECORDED_REPLY = (
    "Оплата получена, но подтверждение не удалось сохранить. "
    "Напиши /paysupport — платёж нужно проверить вручную.")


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


def _always_raising(_charge_id: str):
    raise RuntimeError("simulated charge_entry read failure")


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
    nothing executable exists yet. The stop is a production control API, not
    a fake grant/queue implementation.
    """
    scope = f"chat:{DEFAULT_CHAT}"
    stop = await action_grants.engage_emergency_stop(
        stack.db, scope_key=scope, admin_verified=True,
        reason="r11-charge-read-regression", now=stack.now.timestamp())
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
async def test_acceptance_stack_uses_real_grants_queue_and_sqlite(tmp_path):
    """F2: the acceptance path is real, not a substitute stack.

    ``handlers/shop.py::shop_successful_payment`` must reach the real
    ``ShopPaymentService`` -> real ``ActionGrantsPort`` /
    ``TaskJobExecutionQueue`` over the same SQLite file the independent
    oracle reads. This guards against the evidence gap where a fake
    grant/queue would make the replay checks prove nothing.
    """
    stack = await make_stack(tmp_path)
    try:
        assert isinstance(stack.service, ShopPaymentService)
        assert isinstance(stack.service.grants, ActionGrantsPort)
        assert isinstance(
            stack.service.execution_queue, TaskJobExecutionQueue)
        assert isinstance(stack.service.orders.store, SQLiteShopStore)
        assert stack.service.orders.store is stack.shop_store
        tables = {row["name"] for row in _raw(
            stack.path,
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"action_grants", "task_jobs", "action_managed_actions",
                "shop_orders", "shop_ledger"} <= tables, tables
        # The durable charge lookup boundary is the real store method.
        assert callable(getattr(stack.shop_store, "charge_entry"))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_read_error_on_accepted_replay_fails_closed(tmp_path):
    """A read error on an accepted charge must never fabricate a refund."""
    stack = await make_stack(tmp_path)
    try:
        order, invoice = await _paid_image_order(stack)
        amount = int(invoice.amount_xtr)
        order_id = order.order_id
        await _accepted_without_execution(stack, order, invoice)
        before = _snapshot(stack, order_id)
        assert before["order"]["status"] == "paid"
        assert before["order"]["execution_ref"] is None
        assert [row["kind"] for row in before["ledger"]] == ["payment_credit"]
        assert before["grants"] == []
        assert before["jobs"] == []
        assert before["managed"] == []

        original = stack.shop_store.charge_entry
        stack.shop_store.charge_entry = _always_raising
        try:
            malformed = await _drive_payment(
                stack, user_id=FOREIGN_PAYER, amount=amount,
                payload=_tamper_signature(invoice.payload))
        finally:
            stack.shop_store.charge_entry = original

        # Fail closed: no fabricated refundable financial fact anywhere,
        # including the synthetic `unknown:<charge>` bucket.
        assert _ledger(stack, f"unknown:{CHARGE}") == []
        assert _snapshot(stack, order_id) == before
        assert malformed.replies == [PAYMENT_UNRECORDED_REPLY], malformed.replies

        # The accepted fact is preserved and a valid replay still recovers.
        recovered = await _drive_payment(
            stack, amount=amount, payload=invoice.payload)
        assert recovered.replies == [], recovered.replies
        after = _snapshot(stack, order_id)
        assert len(after["grants"]) == 1, after
        assert len(after["jobs"]) == 1, after
        assert len(after["managed"]) == 1, after
        assert after["order"]["execution_ref"] == after["jobs"][0]
        assert after["ledger"] == before["ledger"]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_repeated_read_error_in_unmatched_guard_fails_closed(tmp_path):
    """The ``_charge_already_accepted`` guard must not swallow a re-read error.

    First lookup succeeds (no fact); the guard's second lookup raises. The
    service must not turn that into an ``unsolicited_payment`` with a refund
    obligation, because the charge may already be accepted.
    """
    stack = await make_stack(tmp_path)
    try:
        charge = "charge:r11-guard-read-error"
        amount = PRICES[ProductKey.IMAGE_GENERATION]
        payload = encode_invoice_payload(
            order_id="r11-missing-order", nonce="r11-guard",
            amount_xtr=amount, secret=SECRET)
        original = stack.shop_store.charge_entry
        calls = {"n": 0}

        def flaky(charge_id: str):
            calls["n"] += 1
            if calls["n"] == 1:
                return original(charge_id)
            raise RuntimeError("simulated charge_entry read failure")

        stack.shop_store.charge_entry = flaky
        try:
            malformed = await _drive_payment(
                stack, amount=amount,
                payload=_tamper_signature(payload), charge=charge)
        finally:
            stack.shop_store.charge_entry = original

        assert calls["n"] >= 2, calls
        assert _ledger(stack, f"unknown:{charge}") == []
        assert _grant_ids(stack) == []
        assert _job_ids(stack) == []
        assert _managed_refs(stack) == []
        assert malformed.replies == [PAYMENT_UNRECORDED_REPLY], malformed.replies
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_accepted_replay_with_unverified_payload_is_duplicate_notify_false(
        tmp_path):
    """The verified branch returns an idempotent ``duplicate_replay``.

    No second reply (``notify=False``), no grant/job/managed action and no
    ledger mutation for an accepted charge whose payload cannot be verified.
    """
    stack = await make_stack(tmp_path)
    try:
        order, invoice = await _paid_image_order(stack)
        amount = int(invoice.amount_xtr)
        await _accepted_without_execution(stack, order, invoice)
        before = _snapshot(stack, order.order_id)

        result = await stack.service.handle_successful_payment(
            payer_user_id=FOREIGN_PAYER, chat_id=DEFAULT_CHAT,
            currency="XTR", total_amount=amount,
            invoice_payload=_tamper_signature(invoice.payload),
            charge_id=CHARGE, paid_at=stack.now)

        assert result.outcome == "duplicate_replay", result
        assert result.notify is False, result
        assert result.durable is True, result
        assert result.enqueued is False, result
        assert result.reason == "accepted_charge_payload_unverified", result
        assert _snapshot(stack, order.order_id) == before
    finally:
        await stack.close()
