"""PREPAY-F1 — web/Mini App TASK checkout asks before charging.

The Telegram panel and legacy ``/shop buy`` ask/re-run are covered by
``tests/test_shop_prepay_clarify_2026_12_04.py``.  This file proves the same
product contract on the real FastAPI route:

* a missing parameter returns a typed question with **zero** orders and
  **zero** invoices;
* a complete request still quotes/invoices;
* the answer (merged into ``target.text`` and re-submitted) recompiles and only
  then reaches quote/invoice;
* the successful plan is frozen and the paid ``TaskEffect`` reuses it without
  a second compile (no ``task_parameters_required`` refund);
* without the shared planner the web TASK checkout closes with an honest
  instruction and creates no order/invoice, instead of charging and refunding.
"""
from __future__ import annotations

import types
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from handlers import shop as handlers_shop
from services.shop_catalog import MappingSettings, ShopCatalog
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import TaskEffect
from services.shop_task_plan import (
    CLARIFICATION_PARAMETERS,
    PlanClarification,
    PlanClarificationRequired,
)
from services.stars_payments import encode_invoice_payload
from tests.test_shop_web import (
    CHAT_ID,
    SECRET,
    TEST_TOKEN,
    USER_ID,
    WEB_TASK_PLAN,
    _Harness,
    _TaskPlannerStub,
    headers,
)
from web.api import deps as deps_mod


def _paid_task_catalog() -> ShopCatalog:
    """A configured paid TASK: the review's amount_xtr=50 reproducer."""
    return ShopCatalog(settings=MappingSettings({
        "shop.products.task.price_xtr": 50,
    }))


def _harness(monkeypatch, *, planner, catalog=None):
    monkeypatch.setattr(
        deps_mod, "settings", types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    h = _Harness(catalog=catalog)
    if planner is not None:
        h.service.set_task_planner(planner)
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    return h


def _checkout(client, *, text: str, product_key: str = "task",
              duration_seconds: int | None = 0):
    target = {"text": text} if text is not None else None
    return client.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": product_key,
              "duration_seconds": duration_seconds,
              "target": target})


# ---------------------------------------------------------------------------
# 1. Every closed needs kind asks with zero orders / zero invoices
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("parameter", sorted(CLARIFICATION_PARAMETERS))
def test_web_task_needs_returns_question_without_order_or_invoice(
        monkeypatch, parameter):
    planner = _TaskPlannerStub([
        PlanClarificationRequired(PlanClarification(
            parameter, f"Нужен параметр {parameter}?")),
    ])
    h = _harness(monkeypatch, planner=planner,
                 catalog=_paid_task_catalog())
    with TestClient(h.app()) as client:
        resp = _checkout(client, text="передай это Лёше")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "clarification_required", body
    assert body["parameter"] == parameter
    assert f"Нужен параметр {parameter}?" in body["question"]
    assert "order_id" not in body
    assert "invoice_link" not in body
    assert h.service.orders.store.list_by_user(USER_ID) == []
    assert h.bot.invoices == []
    assert len(planner.calls) == 1
    assert planner.calls[0]["chat_id"] == CHAT_ID
    assert planner.calls[0]["buyer_user_id"] == USER_ID


# ---------------------------------------------------------------------------
# 2. No planner: close the web TASK checkout, never charge
# ---------------------------------------------------------------------------
def test_web_task_without_planner_closes_without_order_or_invoice(monkeypatch):
    h = _harness(monkeypatch, planner=None, catalog=_paid_task_catalog())
    with TestClient(h.app()) as client:
        resp = _checkout(client, text="передай это Лёше")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "plan_unavailable", body
    assert body["reason"] == "planner_unavailable"
    assert "чат" in body["message"].lower()
    assert h.service.orders.store.list_by_user(USER_ID) == []
    assert h.bot.invoices == []


def test_web_task_without_description_asks_content(monkeypatch):
    planner = _TaskPlannerStub([])
    h = _harness(monkeypatch, planner=planner,
                 catalog=_paid_task_catalog())
    with TestClient(h.app()) as client:
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "task", "duration_seconds": 0})
    body = resp.json()
    assert body["status"] == "clarification_required", body
    assert body["parameter"] == "content"
    assert h.service.orders.store.list_by_user(USER_ID) == []
    assert h.bot.invoices == []
    assert planner.calls == []


# ---------------------------------------------------------------------------
# 3. Answer recompiles -> quote/invoice -> frozen plan reused by TaskEffect
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_web_task_answer_recompiles_then_freezes_and_reuses_plan(
        monkeypatch):
    planner = _TaskPlannerStub([
        PlanClarificationRequired(PlanClarification(
            "time", "На когда напомнить?")),
        WEB_TASK_PLAN,
    ])
    h = _harness(monkeypatch, planner=planner,
                 catalog=_paid_task_catalog())
    answered = "напомни о встрече\n\nУточнение: завтра в 18:00"
    with TestClient(h.app()) as client:
        first = _checkout(client, text="напомни о встрече")
        assert first.json()["status"] == "clarification_required"
        assert h.service.orders.store.list_by_user(USER_ID) == []
        assert h.bot.invoices == []

        second = _checkout(client, text=answered)
    body = second.json()
    assert body["status"] == "invoice_created", body
    assert body["amount_xtr"] == 50
    orders = h.service.orders.store.list_by_user(USER_ID)
    assert len(orders) == 1
    order = orders[0]
    assert order.quote.terms["target"]["plan"] == WEB_TASK_PLAN
    assert len(h.bot.invoices) == 1
    assert planner.calls[0]["text"] == "напомни о встрече"
    assert planner.calls[1]["text"] == answered

    now = datetime.now(timezone.utc)
    payload = encode_invoice_payload(
        order_id=order.order_id, nonce=order.quote.nonce,
        amount_xtr=order.quote.actual_price_xtr, secret=SECRET)
    paid = await h.service.handle_successful_payment(
        payer_user_id=USER_ID, chat_id=CHAT_ID, currency="XTR",
        total_amount=order.quote.actual_price_xtr,
        invoice_payload=payload, charge_id="web-prepay-1",
        paid_at=now, now=now)
    assert paid.outcome in ("credited", "replayed"), paid
    assert paid.enqueued is True, paid
    fresh = h.service.orders.store.get(order.order_id)
    assert fresh.status in (OrderStatus.PAID, OrderStatus.EXECUTING)
    assert fresh.financial_state is not FinancialState.REFUND_PENDING

    class _ForbiddenCompiler:
        def __init__(self):
            self.calls = 0

        async def __call__(self, *, order, text):
            self.calls += 1
            raise AssertionError("a frozen web plan must not be recompiled")

    compiler = _ForbiddenCompiler()
    effect = TaskEffect(db=None, compiler=compiler)
    plan = await effect._resolve_plan(fresh, "напомни о встрече")
    assert plan == WEB_TASK_PLAN
    assert compiler.calls == 0


# ---------------------------------------------------------------------------
# 4. A complete web TASK request still reaches the real invoice
# ---------------------------------------------------------------------------
def test_web_task_complete_request_still_invoices(monkeypatch):
    planner = _TaskPlannerStub([WEB_TASK_PLAN])
    h = _harness(monkeypatch, planner=planner,
                 catalog=_paid_task_catalog())
    with TestClient(h.app()) as client:
        resp = _checkout(client, text="напомни о встрече завтра")
    body = resp.json()
    assert body["status"] == "invoice_created", body
    assert body["amount_xtr"] == 50
    assert len(h.bot.invoices) == 1
    orders = h.service.orders.store.list_by_user(USER_ID)
    assert len(orders) == 1
    assert orders[0].quote.terms["target"]["plan"] == WEB_TASK_PLAN
    assert len(planner.calls) == 1
