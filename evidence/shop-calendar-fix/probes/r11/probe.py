"""Independent runtime probes for SHOP-SCHEDULE-CALENDAR-01 r11.

Not part of the product or test suite. Drives the real handler/service on the
existing acceptance stack (real SQLite, grants, task queue) and reads durable
state through a separate read-only SQLite connection.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

REPO = Path(os.environ["SHOP_R11_REPO"])
sys.path.insert(0, str(REPO))

import pytest  # noqa: E402

from handlers import shop as shop_handler  # noqa: E402
from services import action_grants  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.stars_payments import (  # noqa: E402
    PaymentConfigError,
    encode_invoice_payload,
)
from tests.support.vote_simulation import (  # noqa: E402
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    SECRET,
)
from tests.test_shop_acceptance_virtual_e2e import PRICES, make_stack  # noqa: E402

FOREIGN_PAYER = 7999
PAYMENT_UNRECORDED_REPLY = (
    "Оплата получена, но подтверждение не удалось сохранить. "
    "Напишите /paysupport — платёж нужно проверить вручную.")


def raw(path: str, sql: str, params: tuple = ()) -> list[dict]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, params)]
    finally:
        conn.close()


def snapshot(stack, order_id: str) -> dict:
    return {
        "order": raw(
            stack.path,
            "SELECT order_id,status,financial_state,execution_ref,"
            "payment_charge_id,version FROM shop_orders WHERE order_id=?",
            (order_id,)),
        "ledger": raw(
            stack.path,
            "SELECT kind,amount_xtr,balance_effect_xtr,requires_refund,"
            "payer_user_id,charge_id,refund_state FROM shop_ledger "
            "WHERE order_id=? ORDER BY created_at,rowid", (order_id,)),
        "unknown_ledger": raw(
            stack.path,
            "SELECT kind,charge_id,requires_refund FROM shop_ledger "
            "WHERE order_id LIKE 'unknown:%' ORDER BY created_at,rowid"),
        "grants": raw(stack.path,
                      "SELECT grant_id,idempotency_key,order_id,revision,"
                      "state FROM action_grants ORDER BY issued_at"),
        "jobs": raw(stack.path,
                    "SELECT job_id,coalesce_key,status FROM task_jobs "
                    "ORDER BY created_at"),
        "managed": raw(stack.path,
                       "SELECT action_ref,grant_id,state,scope_key "
                       "FROM action_managed_actions ORDER BY action_ref"),
        "outbox": raw(stack.path,
                      "SELECT kind,charge_id,refund_state FROM shop_refund_outbox "
                      "ORDER BY rowid") if _has_table(
                          stack.path, "shop_refund_outbox") else [],
    }


def _has_table(path: str, name: str) -> bool:
    return bool(raw(path, "SELECT name FROM sqlite_master WHERE type='table' "
                          "AND name=?", (name,)))


def tamper(payload: str) -> str:
    parts = payload.split("|")
    assert len(parts) == 5
    parts[4] = ("A" if parts[4][0] != "A" else "B") + parts[4][1:]
    return "|".join(parts)


class FakeMessage:
    def __init__(self, *, user_id: int, amount: int, payload: str,
                 charge: str, date) -> None:
        self.bot = None
        self.from_user = SimpleNamespace(id=int(user_id))
        self.chat = SimpleNamespace(id=int(DEFAULT_CHAT))
        self.date = date
        self.successful_payment = SimpleNamespace(
            currency="XTR", total_amount=int(amount),
            invoice_payload=payload, telegram_payment_charge_id=charge,
            provider_payment_charge_id=None)
        self.replies: list[str] = []

    async def answer(self, text, **_kwargs) -> None:
        self.replies.append(text)


async def drive(stack, *, user_id=DEFAULT_BUYER, amount: int, payload: str,
                charge: str) -> FakeMessage:
    shop_handler.setup_shop(stack.service)
    message = FakeMessage(user_id=user_id, amount=amount, payload=payload,
                          charge=charge, date=stack.now)
    await shop_handler.shop_successful_payment(message)
    return message


async def paid_image_order(stack):
    result = await stack.service.start_purchase(
        ProductKey.IMAGE_GENERATION, user_id=DEFAULT_BUYER,
        chat_id=DEFAULT_CHAT, now=stack.now)
    assert result.invoice is not None, result
    return result.order, result.invoice


async def accepted_without_execution(stack, order, invoice) -> str:
    scope = f"chat:{DEFAULT_CHAT}"
    stop = await action_grants.engage_emergency_stop(
        stack.db, scope_key=scope, admin_verified=True,
        reason="r11-runtime-probe", now=stack.now.timestamp())
    try:
        msg = await drive(stack, amount=int(invoice.amount_xtr),
                          payload=invoice.payload, charge="charge:probe-accepted")
        assert len(msg.replies) == 1, msg.replies
        row = raw(stack.path,
                  "SELECT status,execution_ref FROM shop_orders WHERE order_id=?",
                  (order.order_id,))[0]
        assert row["status"] == "paid" and row["execution_ref"] is None, row
    finally:
        ok = await action_grants.clear_emergency_stop(
            stack.db, scope_key=scope, admin_verified=True,
            expected_generation=stop.generation, now=stack.now.timestamp())
        assert ok
    return "charge:probe-accepted"


async def scenario_parallel(workspace: Path) -> dict:
    stack = await make_stack(workspace)
    try:
        order, invoice = await paid_image_order(stack)
        charge = await accepted_without_execution(stack, order, invoice)
        before = snapshot(stack, order.order_id)
        assert before["grants"] == [] and before["jobs"] == []
        assert before["managed"] == []
        assert [r["kind"] for r in before["ledger"]] == ["payment_credit"]

        async def replay(i):
            return await stack.service.handle_successful_payment(
                payer_user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
                currency="XTR", total_amount=int(invoice.amount_xtr),
                invoice_payload=invoice.payload, charge_id=charge,
                paid_at=stack.now, now=stack.now)

        results = await asyncio.gather(replay(1), replay(2),
                                       return_exceptions=True)
        after = snapshot(stack, order.order_id)
        third = await replay(3)
        fourth = await replay(4)
        final = snapshot(stack, order.order_id)
        revision = int(order.quote.revision)
        job_id = final["order"][0]["execution_ref"]
        return {
            "scenario": "parallel_valid_replay_after_accepted_no_exec",
            "gather_results": [repr(r) for r in results],
            "third": repr(third), "fourth": repr(fourth),
            "grants": final["grants"], "jobs": final["jobs"],
            "managed": final["managed"], "execution_ref": job_id,
            "ledger": final["ledger"], "outbox": final["outbox"],
            "expected_grant_idempotency":
                f"shop-order:{order.order_id}:r{revision}",
            "expected_job_coalesce": f"shop_order:{order.order_id}",
            "pass": (
                len(final["grants"]) == 1
                and len(final["jobs"]) == 1
                and len(final["managed"]) == 1
                and job_id == final["jobs"][0]["job_id"]
                and final["grants"][0]["idempotency_key"]
                == f"shop-order:{order.order_id}:r{revision}"
                and final["jobs"][0]["coalesce_key"]
                == f"shop_order:{order.order_id}"
                and final["ledger"] == before["ledger"]
                and final["outbox"] == []
                and final["managed"][0]["action_ref"] == job_id
                and after == final),
        }
    finally:
        await stack.close()


async def scenario_malformed_only(workspace: Path) -> dict:
    stack = await make_stack(workspace)
    try:
        order, invoice = await paid_image_order(stack)
        charge = await accepted_without_execution(stack, order, invoice)
        before = snapshot(stack, order.order_id)

        first = await drive(stack, user_id=FOREIGN_PAYER,
                            amount=int(invoice.amount_xtr),
                            payload=tamper(invoice.payload), charge=charge)
        second = await drive(stack, user_id=FOREIGN_PAYER,
                             amount=int(invoice.amount_xtr),
                             payload=tamper(invoice.payload), charge=charge)
        after_malformed = snapshot(stack, order.order_id)
        support = await stack.service.paysupport_text(
            order_id=order.order_id, requesting_user_id=DEFAULT_BUYER)
        recovered = await drive(stack, amount=int(invoice.amount_xtr),
                                payload=invoice.payload, charge=charge)
        recovered_state = snapshot(stack, order.order_id)
        return {
            "scenario": "malformed_only_accepted_charge_recovery",
            "first_replies": first.replies,
            "second_replies": second.replies,
            "after_malformed": after_malformed,
            "unchanged_after_malformed": after_malformed == before,
            "paysupport_text": support,
            "recovered_replies": recovered.replies,
            "recovered_grants": len(recovered_state["grants"]),
            "recovered_jobs": len(recovered_state["jobs"]),
            "recovered_managed": len(recovered_state["managed"]),
            "recovered_execution_ref":
                recovered_state["order"][0]["execution_ref"],
            "pass": (
                first.replies == [] and second.replies == []
                and after_malformed == before
                and "Заказ " in support
                and "Подтверждено Stars" in support
                and len(recovered_state["grants"]) == 1
                and len(recovered_state["jobs"]) == 1
                and len(recovered_state["managed"]) == 1
                and recovered_state["order"][0]["execution_ref"]
                == recovered_state["jobs"][0]["job_id"]),
        }
    finally:
        await stack.close()


async def scenario_read_errors(workspace: Path) -> dict:
    out = {}

    # (1) missing payload secret + charge-fact read error
    stack = await make_stack(workspace / "missing-secret")
    try:
        order, invoice = await paid_image_order(stack)
        before = snapshot(stack, order.order_id)
        original_entry = stack.shop_store.charge_entry
        original_secret = stack.service._require_secret

        def no_secret():
            raise PaymentConfigError("probe: missing secret")

        def broken(_charge):
            raise RuntimeError("probe: charge_entry read failure")

        stack.service._require_secret = no_secret
        stack.shop_store.charge_entry = broken
        try:
            msg = await drive(stack, amount=int(invoice.amount_xtr),
                              payload=invoice.payload, charge="charge:probe-secret")
        finally:
            stack.service._require_secret = original_secret
            stack.shop_store.charge_entry = original_entry
        after = snapshot(stack, order.order_id)
        out["missing_secret"] = {
            "replies": msg.replies, "unchanged": after == before,
            "grants": after["grants"], "jobs": after["jobs"],
            "pass": msg.replies == [PAYMENT_UNRECORDED_REPLY]
            and after == before,
        }
    finally:
        await stack.close()

    # (2) valid signed payload, order not found + charge-fact read error
    stack = await make_stack(workspace / "order-not-found")
    try:
        amount = PRICES[ProductKey.IMAGE_GENERATION]
        payload = encode_invoice_payload(
            order_id="probe-missing-order", nonce="probe-nonce",
            amount_xtr=amount, secret=SECRET)
        original_entry = stack.shop_store.charge_entry

        def broken(_charge):
            raise RuntimeError("probe: charge_entry read failure")

        stack.shop_store.charge_entry = broken
        try:
            msg = await drive(stack, amount=amount, payload=payload,
                              charge="charge:probe-missing")
        finally:
            stack.shop_store.charge_entry = original_entry
        all_ledger = raw(stack.path,
                         "SELECT kind,order_id,requires_refund FROM shop_ledger")
        out["order_not_found"] = {
            "replies": msg.replies, "ledger": all_ledger,
            "grants": raw(stack.path, "SELECT grant_id FROM action_grants"),
            "jobs": raw(stack.path, "SELECT job_id FROM task_jobs"),
            "pass": msg.replies == [PAYMENT_UNRECORDED_REPLY]
            and all_ledger == []
            and raw(stack.path, "SELECT grant_id FROM action_grants") == []
            and raw(stack.path, "SELECT job_id FROM task_jobs") == [],
        }
    finally:
        await stack.close()

    # (3) valid payload for an existing order + charge-fact read error
    stack = await make_stack(workspace / "valid-payload")
    try:
        order, invoice = await paid_image_order(stack)
        before = snapshot(stack, order.order_id)
        original_entry = stack.shop_store.charge_entry

        def broken(_charge):
            raise RuntimeError("probe: charge_entry read failure")

        stack.shop_store.charge_entry = broken
        try:
            msg = await drive(stack, amount=int(invoice.amount_xtr),
                              payload=invoice.payload, charge="charge:probe-valid")
        finally:
            stack.shop_store.charge_entry = original_entry
        after = snapshot(stack, order.order_id)
        out["valid_payload_duplicate"] = {
            "replies": msg.replies, "unchanged": after == before,
            "pass": msg.replies == [PAYMENT_UNRECORDED_REPLY]
            and after == before,
        }

        # (4) normal new payment is unaffected by the fail-closed branch
        normal = await drive(stack, amount=int(invoice.amount_xtr),
                             payload=invoice.payload, charge="charge:probe-normal")
        normal_state = snapshot(stack, order.order_id)
        out["normal_new_payment"] = {
            "replies": normal.replies,
            "grants": len(normal_state["grants"]),
            "jobs": len(normal_state["jobs"]),
            "managed": len(normal_state["managed"]),
            "execution_ref": normal_state["order"][0]["execution_ref"],
            "ledger_kinds": [r["kind"] for r in normal_state["ledger"]],
            "pass": len(normal_state["grants"]) == 1
            and len(normal_state["jobs"]) == 1
            and len(normal_state["managed"]) == 1
            and normal_state["order"][0]["execution_ref"]
            == normal_state["jobs"][0]["job_id"]
            and [r["kind"] for r in normal_state["ledger"]] == ["payment_credit"]
            and bool(normal.replies),
        }
    finally:
        await stack.close()

    return out


async def main() -> None:
    root = Path(tempfile.mkdtemp(
        prefix="shop-r11-runtime-", dir="/tmp/opencode/shop-r11-exec"))
    result = {}
    for name, fn in (
            ("parallel", scenario_parallel),
            ("malformed_only", scenario_malformed_only),
            ("read_errors", scenario_read_errors)):
        try:
            result[name] = await fn(root / name)
        except Exception as exc:  # noqa: BLE001
            result[name] = {"scenario": name, "pass": False,
                            "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    asyncio.run(main())
