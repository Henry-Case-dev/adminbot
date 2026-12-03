"""EPIC-SHOP-01 union: shop execution worker + real ``services.action_grants``.

This test is skipped in the shop-only branch (grants candidate is not merged).
It is executed in a throwaway union worktree with the approved
``services/action_grants.py`` from ``08da2f337``; the grants module is never
committed into this branch. The migration order stays ``51 -> 52 (grants) ->
53 (shop)``.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.asyncio

action_grants = pytest.importorskip("services.action_grants")

from services.database import DatabaseService  # noqa: E402
from services.shop_catalog import (  # noqa: E402
    MappingSettings,
    ProductKey,
    ShopCatalog,
)
from services.shop_context import (  # noqa: E402
    AccessSnapshot,
    ShopContextProvider,
    SlotState,
    ViewerContext,
)
from services.shop_execution import (  # noqa: E402
    ShopEffectRegistry,
    ShopOrderExecuteWorker,
)
from services.shop_grants import ActionGrantsPort  # noqa: E402
from services.shop_orders import (  # noqa: E402
    FinancialState,
    OrderService,
    OrderStatus,
)
from services.shop_runtime import TaskJobExecutionQueue  # noqa: E402
from services.shop_service import ShopPaymentService  # noqa: E402
from services.shop_store import SQLiteShopStore  # noqa: E402
from services.stars_payments import encode_invoice_payload  # noqa: E402
from tests.support.grant_clock import grant_clock  # noqa: E402

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
BUYER = 7001
SECRET = b"union-shop-secret-0123456789abcdef"


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    """Pin the grants wall-clock seam to the calendar ``NOW`` used above.

    The order/grant timestamps are fixed at ``NOW``; without this the real
    clock (any date after ``NOW + duration``) would expire every grant before
    it can be consumed.
    """
    with grant_clock(NOW):
        yield


class FakeBot:
    def __init__(self):
        self.invoices = []

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/invoice/test"

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return {"invoice_id": "fake"}

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        del query_id, kwargs


class Access:
    async def snapshot(self, user_id, chat_id):
        return AccessSnapshot(True, ViewerContext(user_id=user_id))


class Slot:
    async def slot_state(self, **_kwargs):
        return SlotState(True)


class Vote:
    async def available(self, chat_id):
        return True


async def _stack(tmp_path):
    path = str(tmp_path / "union.db")
    # In the shop-only branch there is no v52 migration step, but the real
    # release assembly applies it before v53. Create the grants schema first
    # (as v52 would) so the v53-without-grants startup guard passes.
    import sqlite3
    conn = sqlite3.connect(path)
    for ddl in action_grants.ACTION_GRANTS_DDL_SQLITE:
        conn.execute(ddl)
    for ddl in action_grants.ACTION_GRANTS_INDEX_DDL:
        conn.execute(ddl)
    conn.commit()
    conn.close()
    db = DatabaseService(path)
    await db.initialize()
    await action_grants.init_schema(db)
    store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.personality.price_xtr": 100,
    }))
    orders = OrderService(store, catalog, reservation_ttl=timedelta(minutes=15))
    grants = ActionGrantsPort(db)
    assert grants.available is True
    effects = ShopEffectRegistry()
    calls = []

    async def handler(order, *, grant_id, job_id, action_key):
        calls.append((order.order_id, grant_id, job_id, action_key))
        return f"real:{order.order_id}"
    effects.register(ProductKey.PERSONALITY, handler)
    provider = ShopContextProvider(
        catalog=catalog, access_port=Access(), slot_port=Slot(),
        vote_port=Vote(), effects=effects, now_fn=lambda: NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=FakeBot(),
        execution_queue=TaskJobExecutionQueue(db, grants), grant_port=grants,
        secret=SECRET, now_fn=lambda: NOW, context_provider=provider)
    worker = ShopOrderExecuteWorker(
        store=store, orders=orders, grants=grants, effects=effects, db=db,
        poll_seconds=0.05, batch=3, timeout_seconds=5, stale_seconds=1,
        now_fn=lambda: NOW)
    return db, store, orders, grants, service, worker, calls


async def _paid_job(db, service):
    result = await service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600, now=NOW)
    order = result.order
    payload = encode_invoice_payload(
        order_id=order.order_id, nonce=order.quote.nonce,
        amount_xtr=order.quote.actual_price_xtr, secret=SECRET)
    paid = await service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
        total_amount=order.quote.actual_price_xtr, invoice_payload=payload,
        charge_id=f"charge:{order.order_id}", paid_at=NOW, now=NOW)
    assert paid.enqueued is True
    return order.order_id, paid.job_id


async def test_union_real_grants_issue_consume_and_execute(tmp_path):
    db, store, orders, grants, service, worker, calls = await _stack(tmp_path)
    try:
        order_id, job_id = await _paid_job(db, service)
        results = await worker.tick()
        assert results[0].executed is True
        assert len(calls) == 1
        assert store.get(order_id).status is OrderStatus.DELIVERED
        # Real grants consumption is durable and idempotent.
        grant_id = calls[0][1]
        again = await grants.consume_for_action(grant_id, calls[0][3])
        assert again.ok is True and again.already_consumed is True
        job = await worker._jobs.get(job_id)
        assert job["status"] == "completed"
    finally:
        await db.close()
        store.close()


async def test_union_emergency_stop_blocks_effect_and_refunds(tmp_path):
    db, store, orders, grants, service, worker, calls = await _stack(tmp_path)
    try:
        order_id, job_id = await _paid_job(db, service)
        stop = await action_grants.engage_emergency_stop(
            db, scope_key="global", reason="union_test",
            actor_user_id=1, admin_verified=True, now=NOW.timestamp())
        assert stop.stopped is True
        results = await worker.tick()
        assert results[0].status == "failed"
        assert calls == []
        fresh = store.get(order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        assert (await worker._jobs.get(job_id))["status"] == "failed"
    finally:
        await db.close()
        store.close()


async def _job_grant_id(worker, job_id: str) -> str:
    import json
    job = await worker._jobs.get(job_id)
    payload = json.loads(job["payload"])
    return str(payload["grant_id"])


async def test_union_revoked_grant_blocks_effect_and_refunds(tmp_path):
    """A real revoked grant denies the managed effect and refunds the order."""
    db, store, orders, grants, service, worker, calls = await _stack(tmp_path)
    try:
        order_id, job_id = await _paid_job(db, service)
        grant_id = await _job_grant_id(worker, job_id)
        revoked = await action_grants.revoke_grant(
            db, grant_id, reason="union_revoked", actor_user_id=1)
        assert revoked is True
        results = await worker.tick()
        assert results[0].status == "failed"
        assert calls == []
        fresh = store.get(order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        assert (await worker._jobs.get(job_id))["status"] == "failed"
    finally:
        await db.close()
        store.close()


async def test_union_gate_denies_unknown_managed_action(tmp_path):
    """The real gate fails closed for an unregistered/foreign managed action."""
    db, store, orders, grants, service, worker, calls = await _stack(tmp_path)
    try:
        ok, reason = await action_grants.managed_action_gate(
            db, "unknown-job", scope_key=f"chat:{CHAT}")
        assert ok is False
        assert reason
        consume = await action_grants.consume_for_action(
            db, "unknown-grant", "shop:none")
        assert consume.ok is False
        assert calls == []
    finally:
        await db.close()
        store.close()
