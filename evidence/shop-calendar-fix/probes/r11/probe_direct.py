"""Direct service-level assertions for the r11 read-error branches.

Complements probe.py: the handler only returns None, so this checks the
PaymentHandlingResult fields (outcome/durable/reason) the reviewer asked for.
No product or test files are modified.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

REPO = Path(os.environ["SHOP_R11_REPO"])
sys.path.insert(0, str(REPO))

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


def raw(path, sql, params=()):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, params)]
    finally:
        conn.close()


def counts(stack):
    return {
        "ledger": raw(stack.path, "SELECT kind,order_id FROM shop_ledger"),
        "grants": raw(stack.path, "SELECT grant_id FROM action_grants"),
        "jobs": raw(stack.path, "SELECT job_id FROM task_jobs"),
        "managed": raw(stack.path, "SELECT action_ref FROM action_managed_actions"),
    }


async def paid_image_order(stack):
    result = await stack.service.start_purchase(
        ProductKey.IMAGE_GENERATION, user_id=DEFAULT_BUYER,
        chat_id=DEFAULT_CHAT, now=stack.now)
    return result.order, result.invoice


async def call(stack, *, amount, payload, charge, payer=DEFAULT_BUYER):
    return await stack.service.handle_successful_payment(
        payer_user_id=payer, chat_id=DEFAULT_CHAT, currency="XTR",
        total_amount=int(amount), invoice_payload=payload,
        charge_id=charge, paid_at=stack.now, now=stack.now)


async def main():
    root = Path(tempfile.mkdtemp(prefix="shop-r11-direct-",
                                 dir="/tmp/opencode/shop-r11-exec"))
    out = {}

    # missing secret
    stack = await make_stack(root / "missing-secret")
    try:
        order, invoice = await paid_image_order(stack)
        before = counts(stack)
        original_secret = stack.service._require_secret
        original_entry = stack.shop_store.charge_entry
        stack.service._require_secret = lambda: (_ for _ in ()).throw(
            PaymentConfigError("probe"))
        stack.shop_store.charge_entry = lambda _c: (_ for _ in ()).throw(
            RuntimeError("probe read failure"))
        try:
            res = await call(stack, amount=invoice.amount_xtr,
                             payload=invoice.payload,
                             charge="charge:direct-secret")
        finally:
            stack.service._require_secret = original_secret
            stack.shop_store.charge_entry = original_entry
        out["missing_secret"] = {
            "outcome": res.outcome, "durable": res.durable,
            "reason": res.reason, "enqueued": res.enqueued,
            "state_unchanged": counts(stack) == before,
            "pass": res.outcome == "payment_unrecorded"
            and res.durable is False and res.enqueued is False
            and res.reason == "charge_lookup_unavailable"
            and counts(stack) == before,
        }
    finally:
        await stack.close()

    # order not found (valid signature)
    stack = await make_stack(root / "order-not-found")
    try:
        before = counts(stack)
        amount = PRICES[ProductKey.IMAGE_GENERATION]
        payload = encode_invoice_payload(
            order_id="direct-missing-order", nonce="direct",
            amount_xtr=amount, secret=SECRET)
        original_entry = stack.shop_store.charge_entry
        stack.shop_store.charge_entry = lambda _c: (_ for _ in ()).throw(
            RuntimeError("probe read failure"))
        try:
            res = await call(stack, amount=amount, payload=payload,
                             charge="charge:direct-missing")
        finally:
            stack.shop_store.charge_entry = original_entry
        out["order_not_found"] = {
            "outcome": res.outcome, "durable": res.durable,
            "reason": res.reason, "enqueued": res.enqueued,
            "state_unchanged": counts(stack) == before,
            "pass": res.outcome == "payment_unrecorded"
            and res.durable is False and res.enqueued is False
            and res.reason == "charge_lookup_unavailable"
            and counts(stack) == before,
        }
    finally:
        await stack.close()

    # existing order, valid payload, charge-fact read error
    stack = await make_stack(root / "valid-payload")
    try:
        order, invoice = await paid_image_order(stack)
        before = counts(stack)
        original_entry = stack.shop_store.charge_entry
        stack.shop_store.charge_entry = lambda _c: (_ for _ in ()).throw(
            RuntimeError("probe read failure"))
        try:
            res = await call(stack, amount=invoice.amount_xtr,
                             payload=invoice.payload,
                             charge="charge:direct-valid")
        finally:
            stack.shop_store.charge_entry = original_entry
        out["valid_payload_duplicate"] = {
            "outcome": res.outcome, "durable": res.durable,
            "reason": res.reason, "enqueued": res.enqueued,
            "state_unchanged": counts(stack) == before,
            "pass": res.outcome == "payment_unrecorded"
            and res.durable is False and res.enqueued is False
            and res.reason == "charge_lookup_unavailable"
            and counts(stack) == before,
        }
        # normal new payment after the injected failure
        normal = await call(stack, amount=invoice.amount_xtr,
                            payload=invoice.payload,
                            charge="charge:direct-normal")
        after = counts(stack)
        out["normal_new_payment"] = {
            "outcome": normal.outcome, "durable": normal.durable,
            "enqueued": normal.enqueued, "job_id": normal.job_id,
            "grants": len(after["grants"]), "jobs": len(after["jobs"]),
            "managed": len(after["managed"]),
            "pass": normal.outcome == "credited" and normal.durable is True
            and normal.enqueued is True
            and len(after["grants"]) == 1 and len(after["jobs"]) == 1
            and len(after["managed"]) == 1
            and raw(stack.path, "SELECT execution_ref FROM shop_orders "
                                "WHERE order_id=?", (order.order_id,))[0][
                                    "execution_ref"] == normal.job_id,
        }
    finally:
        await stack.close()

    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
