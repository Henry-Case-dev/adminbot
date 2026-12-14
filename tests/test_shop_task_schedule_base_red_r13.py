"""SHOP-SCHEDULE-CALENDAR-01 r13 — behavioral RED on candidate parent 70a34a62.

The r12 review (F2-B) rejected its base RED because three of the failures were
harness errors (``estimate_runs(..., now=)` TypeError, missing
``panel._now``, missing ``TaskScheduleUnreachable`` after an unspecified base
exception) rather than observed user-facing behavior.  This file is written so
that *every* assertion runs on the parent and fails with a product statement:

* the card's scale line is «≈ 2 запуска» although the runtime will run three;
* a frozen plan stays confirmable after its first slot was consumed;
* the term has no actual end at all;
* the paid web ``create_invoice`` path creates an invoice for an unreachable
  schedule instead of refusing before the charge.

Run this file on ``70a34a62`` (expected: all fail) and on the r13 candidate
(expected: all pass).  It never imports a candidate-only symbol at module
scope, so a missing symbol cannot masquerade as a behavioral RED.
"""
from __future__ import annotations

import datetime

import pytest

from services import shop_panel as panel
from services.shop_catalog import OfferContext, ProductKey
from services.shop_orders import invoice_sent
from tests.test_shop_personality_task_effects import (
    CHAT,
    NOW,
    Stack,
    settings_values,
)

UTC = datetime.timezone.utc
EVERY = 120
RUNS = 3


def _now() -> int:
    return int(datetime.datetime.now(UTC).replace(microsecond=0).timestamp())


def _exact_plan(base: int) -> dict:
    return {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": EVERY,
                    "until": base + 360, "misfire": "merge"},
        "limits": {"max_runs": RUNS},
        "starts_at": base + 120,
        "expires_at": base + 360,
        "preview": {"what": "напоминание"},
    }


def _offer():
    return type("Offer", (), {"duration_seconds": 0})()


def test_card_estimate_counts_the_slot_the_runtime_will_execute():
    plan = _exact_plan(_now())
    # The base signature (offer, plan) is valid on both commits: no candidate
    # keyword is smuggled into the RED input.
    body = panel._task_scale_text(_offer(), plan)
    assert body is not None
    assert "≈ 3 запуска" in body, body
    assert "≈ 2 запуска" not in body, body


def test_frozen_plan_is_not_confirmable_after_its_first_slot_is_consumed():
    base = _now()
    plan = _exact_plan(base)
    assert panel.task_plan_is_current(plan, now=base + EVERY + 1) is True
    assert panel.task_plan_is_current(plan, now=base + 2 * EVERY) is False


def test_term_states_the_actual_scheduled_end():
    base = _now()
    term = panel.task_plan_term(_exact_plan(base))
    assert term is not None
    assert "последний запуск по расписанию" in term, term


@pytest.mark.asyncio
async def test_paid_web_invoice_refuses_a_schedule_it_cannot_deliver(tmp_path):
    stack = await Stack(tmp_path, values=settings_values(task=7)).init()
    try:
        base = int(NOW.timestamp())
        plan = _exact_plan(base)
        target = {"text": "напоминание", "plan": plan}
        context = OfferContext(chat_id=CHAT, viewer=None, target=target)
        draft = stack.orders.create_draft(
            buyer_user_id=7001, product_key=ProductKey.TASK,
            chat_id=CHAT, now=NOW)
        quoted = stack.orders.freeze_quote(
            draft.order_id, context=context, expected_version=draft.version,
            idempotency_key="r13-red-quote", duration_seconds=0, now=NOW)
        awaiting = stack.orders.begin_checkout(
            quoted.order_id, expected_version=quoted.version,
            idempotency_key="r13-red-checkout", now=NOW)
        # One slot is already gone; the paid web path must refuse before it
        # creates an invoice, not charge and fail afterwards.
        stale_at = datetime.datetime.fromtimestamp(
            base + 2 * EVERY, tz=UTC)
        sent_invoices: list = []

        async def _record_invoice(**kwargs):
            sent_invoices.append(kwargs)
            return {"invoice_id": "fake"}

        stack.bot.send_invoice = _record_invoice
        try:
            await stack.service.create_invoice(
                awaiting.order_id, context=context,
                expected_version=awaiting.version,
                idempotency_key="r13-red-invoice", send=True,
                now=stale_at)
        except Exception as exc:      # noqa: BLE001 — the RED is the outcome
            assert exc.__class__.__name__ == "TaskScheduleUnreachable", exc
        else:
            pytest.fail(
                "stale paid web quote created an invoice instead of "
                "refusing before charge")
        # F2-M1 (calendar review): the refusal is not a failed invoice
        # attempt — no invoice exists, nothing was recorded as sent, no
        # charge/ledger fact appeared, and the order keeps its status and
        # version so the buyer can re-confirm an updated schedule.
        assert sent_invoices == []
        stored = stack.store.get(awaiting.order_id)
        assert stored.status is awaiting.status
        assert stored.version == awaiting.version
        assert not invoice_sent(stored)
        assert stored.payment is None
        assert stack.store.entries_for_order(awaiting.order_id) == []
    finally:
        await stack.aclose()
