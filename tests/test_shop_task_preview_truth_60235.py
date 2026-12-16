"""SHOP-AGENTIC-EXECUTION-01 F1/F3 — truthful paid-task preview and promise.

The independent review of candidate ``60235b4a`` (evidence
``shop-agentic-60235-review/REVIEW.md``) found:

* **F1** — the paid-task preview still promised "при ошибке или отмене звёзды
  не списываются".  After payment a partial/unfulfilled execution goes to
  ``failed`` + ``refund_attention``: the stars are already taken and a refund
  needs manual review.  The preview must distinguish "payment failed / buyer
  cancelled before payment" from "the task did not complete after payment".
* **F3** — the exact-count branch was said to be unproven: an ``until`` plan
  without ``starts_at`` that promises ``max_runs=3`` could allegedly be paid
  late, counted as a one-run promise and delivered.  Through the real planner
  and effect this combination is refused: the planner rejects a count that the
  explicit deadline cannot fit (``schedule_inconsistent``), the confirmation
  guard refuses a stale accepted schedule before charging
  (``TaskScheduleUnreachable``), and the effect fails closed with
  ``task_schedule_unreachable`` if a frozen accepted plan still reaches
  materialization (defense in depth).  Only an until-only *estimate* without
  ``max_runs`` has no exact-count promise; its card says the deadline, not
  "3 раза".

The preview is rendered through the real ``preview_view``; the partial outcome
and the exact-count refusal use the real order/quote/grant/directive/settlement
path with a recording transport executor.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services import managed_directives as md
from services import shop_panel as panel
from services.shop_catalog import (
    PriceState,
    ProductKey,
    ProductScope,
)
from services.shop_execution import ShopEffectFailed
from services.shop_orders import FinancialState, OrderStatus
from services.shop_panel_store import PanelSession
from services.shop_task_effect import SCHEDULE_STALE, TaskEffect
from services.shop_task_plan import (
    REASON_SCHEDULE_INCONSISTENT,
    validate_plan,
)
from tests.test_shop_personality_task_effects import NOW
from tests.test_shop_task_run_shortfall_r11 import (
    PERIOD,
    RUNS,
    RecordingExecutor,
    _materialize,
    _paid_stack,
    _promise_plan,
    _runner,
)

BASE = int(NOW.timestamp())
FIRST = BASE + PERIOD
LAST = BASE + 3 * PERIOD


def _offer(*, price_xtr: int | None = 7) -> SimpleNamespace:
    return SimpleNamespace(
        scope=ProductScope.CHAT, duration_seconds=0, price_xtr=price_xtr,
        price_state=PriceState.CONFIGURED, authorization_options=(),
        indefinite=False, tier=None, conflict=None,
        effective=SimpleNamespace(revision="r1"))


def _session(*, description: str = "Напоминай каждые 2 минуты, 3 раза"):
    return PanelSession(
        token="preview-truth", chat_id=-1005778012842, user_id=7001,
        product_key=ProductKey.TASK, duration_seconds=0, stage="preview",
        description=description)


def _exact_plan() -> dict:
    return {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": PERIOD, "until": LAST,
                    "misfire": "merge"},
        "limits": {"max_runs": RUNS},
        "starts_at": FIRST,
        "expires_at": LAST,
        "preview": {"what": "напоминание"},
    }


# ── F1: paid vs free preview copy ────────────────────────────────────────
def test_paid_task_preview_does_not_promise_stars_are_never_taken():
    view = panel.preview_view(
        _session(), _offer(), task_plan=_exact_plan(),
        now=datetime.fromtimestamp(BASE, tz=timezone.utc))
    text = view.text
    assert "Оплата звёздами Telegram" in text
    assert "Звёзды спишутся при оплате счёта" in text
    # The pre-payment case is still stated honestly.
    assert "отмените оформление до неё" in text
    assert "списания не будет" in text
    # The post-payment partial/failed case has a real next action.
    assert "/paysupport" in text
    assert "оплату проверим" in text.lower()
    # The old blanket promise is gone; both spellings are rejected.
    assert "При ошибке или отмене" not in text
    assert "не списываются" not in text
    # No internal state/code leaks into the buyer card.
    for token in ("refund_attention", "failed", "max_runs", "trigger",
                  "directive", "order_id"):
        assert token not in text


def test_free_task_preview_has_no_payment_or_stars_copy():
    view = panel.preview_view(
        _session(), _offer(price_xtr=0), task_plan=_exact_plan(),
        now=datetime.fromtimestamp(BASE, tz=timezone.utc))
    text = view.text
    assert "Стоимость: Бесплатно" in text
    assert "Поручение запустится" in text
    lowered = text.lower()
    for word in ("оплат", "звёзд", "списыва", "/paysupport", "возврат"):
        assert word not in lowered, (word, text)


def test_paid_task_preview_shows_promised_volume_and_real_end():
    view = panel.preview_view(
        _session(), _offer(), task_plan=_exact_plan(),
        now=datetime.fromtimestamp(BASE, tz=timezone.utc))
    text = view.text
    assert "Срок поручения: каждые 2 минуты, 3 раза" in text
    assert "последний запуск по расписанию" in text
    assert "Объём: ≈ 3 запуска по расписанию" in text
    assert "точное число зависит от момента запуска" in text


# ── partial after payment: the notice matches the money fact ─────────────
@pytest.mark.asyncio
async def test_partial_execution_notice_is_truthful(tmp_path):
    stack = await _paid_stack(tmp_path)
    try:
        order, directive = await _materialize(
            stack, plan=_promise_plan(explicit_start=True, max_runs=True),
            creation_ts=BASE)
        executor = RecordingExecutor()
        worker, runner = await _runner(stack, executor)
        try:
            await runner.run_due(now=FIRST)
            await runner.run_due(now=LAST)
            # The skip policy drops at most the missed middle occurrence; the
            # exact number of completed runs is not the contract here, but it
            # is a real partial execution below the promised three.
            assert 1 <= len(executor.calls) < RUNS

            final = await md.get_directive(stack.db, directive.directive_id)
            assert final.state in (md.STATE_COMPLETED, md.STATE_EXPIRED)
            assert md.promised_run_count(final) == RUNS
            assert md.completed_run_count(final) == len(executor.calls)
            failed = stack.store.get(order.order_id)
            assert failed.status is OrderStatus.FAILED
            assert failed.financial_state is FinancialState.REFUND_ATTENTION
            assert panel.status_text(failed) == "Проверяю состояние платежа"

            notice = panel.task_failure_notice_text(
                paid=True, attention=True, partial=True)
            assert "выполнено не полностью" in notice
            assert "оплата проверяется" in notice.lower()
            assert "/paysupport" in notice
            assert "звёзды не списаны" not in notice
            assert "звёзды не списывались" not in notice
            assert "возврат звёзд оформляется" not in notice
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


# ── F3: exact max_runs + until cannot lie about the promised count ───────
def test_planner_rejects_exact_count_that_deadline_cannot_fit():
    plan = {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        # One slot, three requested runs: an unreachable promise.
        "trigger": {"kind": "interval", "every": PERIOD,
                    "until": BASE + PERIOD},
        "limits": {"max_runs": RUNS},
    }
    checked = validate_plan(
        json.dumps(plan), allowed_tools=set(), now=BASE, timezone="UTC")
    assert not checked.ok
    assert checked.reason == REASON_SCHEDULE_INCONSISTENT
    assert checked.repairable is True


@pytest.mark.asyncio
async def test_late_payment_cannot_materialize_three_runs_into_one_slot(
        tmp_path):
    """The exact-count backstop: late payment fails, it never delivers 1/3."""
    stack = await _paid_stack(tmp_path)
    try:
        # Accepted at preview time: three slots fit inside the deadline.
        plan = _promise_plan(explicit_start=False, max_runs=True)
        order, grant_id = await stack.order(
            ProductKey.TASK,
            target={"text": "напоминание", "plan": plan},
            duration=3 * PERIOD,
        )
        # Paid only after two slots were consumed: one slot remains, but the
        # card promised three. The effect must refuse to create a directive
        # rather than let settlement report a one-run promise as delivered.
        effect = TaskEffect(
            db=stack.db,
            now_fn=lambda: datetime.fromtimestamp(
                BASE + 2 * PERIOD, tz=timezone.utc))
        with pytest.raises(ShopEffectFailed) as raised:
            await effect.handler(
                order, grant_id=grant_id, job_id="job", action_key="act")
        assert raised.value.reason_code == SCHEDULE_STALE
        assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) AS c FROM action_directives")
        row = await cursor.fetchone()
        assert int(row["c"] if row is not None else 0) == 0
        assert stack.store.get(order.order_id).status is not OrderStatus.DELIVERED
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_count_only_three_runs_survives_late_payment(tmp_path):
    """Without a deadline the count is the promise and stays exactly three."""
    stack = await _paid_stack(tmp_path)
    try:
        plan = _promise_plan(explicit_start=False, max_runs=True)
        plan["trigger"].pop("until", None)
        plan.pop("expires_at", None)
        creation = BASE + 2 * PERIOD
        order, directive = await _materialize(
            stack, plan=plan, creation_ts=creation)
        assert md.promised_run_count(directive) == RUNS

        executor = RecordingExecutor()
        worker, runner = await _runner(stack, executor)
        try:
            for index in range(1, RUNS + 1):
                await runner.run_due(now=creation + index * PERIOD)
            assert len(executor.calls) == RUNS
            final = await md.get_directive(stack.db, directive.directive_id)
            assert final.state == md.STATE_COMPLETED
            assert md.requested_run_shortfall(final) is False
            delivered = stack.store.get(order.order_id)
            assert delivered.status is OrderStatus.DELIVERED
            assert delivered.financial_state is FinancialState.STARS_PAID
        finally:
            worker.close()
    finally:
        await stack.db.close()
        stack.store.close()


def test_until_only_estimate_has_no_false_three_run_claim():
    """The review's ``promised=1`` case is a deadline estimate, not 3 runs."""
    estimate_plan = _promise_plan(explicit_start=False, max_runs=False)
    term = panel.task_plan_term(estimate_plan)
    assert term is not None and "3 раза" not in term
    view = panel.preview_view(
        _session(), _offer(), task_plan=estimate_plan,
        now=datetime.fromtimestamp(BASE, tz=timezone.utc))
    assert "Срок поручения: каждые 2 минуты, до " in view.text
    # The term names the user's deadline, never an exact three-run promise.
    # Any scale line is explicitly approximate and tied to the launch moment;
    # the durable promise for this plan is the remaining grid at payment.
    assert "Срок поручения: каждые 2 минуты, 3 раза" not in view.text
    if "Масштаб:" in view.text:
        assert "≈ " in view.text
        assert "точное число зависит от момента запуска" in view.text
