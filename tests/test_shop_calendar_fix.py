"""SHOP-SCHEDULE-CALENDAR-01 fix — pre-purchase scale estimate + indefinite term.

Focused regression for the concrete acceptance failure C2: a long/intensive
task (e.g. hourly for a year) must show the canonical scale estimate on the
pre-purchase card, not only in the durable post-purchase ``targets.preview``.
The count is computed by the same ``schedule_calendar.estimate_runs`` the
runtime uses; the panel never invents a cap, quota or price.

Also records the actual existing indefinite lifetime contract: the directive
store already persists a truly open-ended schedule as ``indefinite`` with a
``NULL`` expiry (no huge sentinel), and it survives restart/controlled-clock
runs and cancellation. The shop planner/product path for selling such a task
is a separate owner slice; the panel/effect forward-compatible marker is
covered here without inventing a phrase table.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio

from handlers import shop_panel as panel_handler
from services import action_grants as grants
from services import managed_directives as md
from services import schedule_calendar as sc
from services import shop_panel as panel
from services import shop_task_effect as task_effect
from services.database import DatabaseService
from services.shop_catalog import PriceState, ProductKey, ProductScope
from services.shop_panel_store import PanelSession
from services.shop_task_plan import parse_plan
from tests.test_managed_directives import Recorder

START = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "calendar-fix.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


def _offer(*, indefinite: bool = False) -> SimpleNamespace:
    """Minimal real Offer surface used by ``preview_view`` (no fake pricing)."""
    return SimpleNamespace(
        scope=ProductScope.CHAT,
        duration_seconds=0,
        price_xtr=0,
        price_state=PriceState.CONFIGURED,
        authorization_options=(),
        indefinite=indefinite,
        tier=None,
        conflict=None,
        effective=SimpleNamespace(revision="r1"),
    )


def _session(*, description: str = "Каждый час публикуй курс в течение года"):
    return PanelSession(
        token="calendar-fix", chat_id=-1005778012842, user_id=7001,
        product_key=ProductKey.TASK, duration_seconds=0, stage="preview",
        description=description)


def _validated_plan(*, every: int = 3600, duration: int = 365 * 86400):
    raw = {
        "steps": [{"action": "deliver", "text": "тик"}],
        "trigger": {"kind": "interval", "every": int(every)},
        "starts_at": START,
        "expires_at": START + int(duration),
        "preview": {"what": "тик", "when": "расписание"},
    }
    plan = parse_plan(raw, allowed_tools=set(), now=START, timezone="UTC")
    assert plan is not None
    return plan


def _confirm_data(edited: dict) -> str:
    markup = edited.get("reply_markup")
    assert markup is not None
    for row in markup.inline_keyboard:
        for button in row:
            data = button.callback_data
            if data and data.startswith("sp:c:"):
                return data
    raise AssertionError("no confirm button")


# ── canonical estimate contract ──────────────────────────────────────────

def test_hourly_year_estimate_is_the_canonical_calendar_count():
    plan = _validated_plan()
    estimate = sc.estimate_runs(
        plan["trigger"], starts_at=plan["starts_at"],
        expires_at=plan["expires_at"])
    assert estimate["count"] == 8760
    assert "8760" in estimate["label"]


def test_indefinite_estimate_is_open_ended_not_a_sentinel_count():
    estimate = sc.estimate_runs(
        {"kind": "interval", "every": 3600}, starts_at=START,
        expires_at=None, indefinite=True)
    assert estimate["count"] == 0
    assert estimate["indefinite"] is True
    assert "бессрочно" in estimate["label"].lower()
    assert "9999999999" not in str(estimate)


def test_unbounded_interval_is_not_silently_counted_as_one_run():
    estimate = sc.estimate_runs(
        {"kind": "interval", "every": 3600}, starts_at=START,
        expires_at=None)
    assert estimate["count"] == 0
    assert estimate["indefinite"] is True


def test_max_runs_bound_is_finite_not_indefinite():
    estimate = sc.estimate_runs(
        {"kind": "interval", "every": 3600}, starts_at=START,
        expires_at=None, max_runs=3)
    assert estimate["count"] == 3
    assert not estimate.get("indefinite")
    calendar = sc.estimate_runs(
        {"kind": "calendar", "freq": "daily", "at": "09:00", "tz": "UTC",
         "anchor_date": "2026-01-01"}, starts_at=START, expires_at=None,
        max_runs=4)
    assert calendar["count"] == 4
    assert not calendar.get("indefinite")


# ── pre-purchase panel card ───────────────────────────────────────────────

def test_pre_purchase_heavy_plan_shows_local_calendar_scale_estimate():
    plan = _validated_plan()
    view = panel.preview_view(_session(), _offer(), task_plan=plan)
    assert "Срок поручения: каждый час" in view.text
    assert "Объём: ≈ 8760 запусков по расписанию" in view.text
    # Explicit informed consent: the estimate is tied to the shown plan.
    assert "оценка объёма выше относится к этому плану" in view.text
    # No invented cap/quota/price.
    assert "не более" not in view.text.lower()
    assert "Стоимость: Бесплатно" in view.text


def test_calendar_estimate_uses_the_chat_local_calendar():
    raw = {
        "steps": [{"action": "deliver", "text": "тик"}],
        "trigger": {"kind": "calendar", "freq": "daily", "at": "09:00",
                    "anchor_date": "2026-01-01"},
        "starts_at": START,
        "expires_at": START + 10 * 86400,
        "preview": {"what": "тик"},
    }
    plan = parse_plan(raw, allowed_tools=set(), now=START, timezone="UTC")
    assert plan is not None
    view = panel.preview_view(_session(), _offer(), task_plan=plan)
    assert "Объём: ≈ 10 запусков по календарю чата" in view.text
    assert "зависит от момента запуска" in view.text


def test_changed_term_updates_estimate_and_confirmation_fingerprint():
    session = _session()
    offer = _offer()
    week = _validated_plan()
    year = _validated_plan(duration=365 * 86400 + 7 * 86400)
    panel.set_session_task_plan(session, week)
    first_text = panel.preview_view(session, offer, task_plan=week).text
    first_fp = panel.confirmation_fingerprint(session, offer)
    panel.set_session_task_plan(session, year)
    second_text = panel.preview_view(session, offer, task_plan=year).text
    second_fp = panel.confirmation_fingerprint(session, offer)
    assert "≈ 8760 запусков" in first_text
    assert "≈ 8928 запусков" in second_text
    assert first_fp != second_fp


def test_indefinite_plan_renders_open_ended_term_without_fake_count():
    plan = {
        "steps": [{"action": "deliver", "text": "тик"}],
        "trigger": {"kind": "interval", "every": 3600},
        "indefinite": True,
        "preview": {"what": "тик"},
    }
    view = panel.preview_view(_session(), _offer(indefinite=True),
                             task_plan=plan)
    assert "Срок поручения: каждый час, бессрочно до отмены" in view.text
    assert "Масштаб:" not in view.text
    assert "бессрочно — до твоей отмены" in view.text


def test_one_off_plan_has_no_scale_line():
    plan = {
        "steps": [{"action": "deliver", "text": "тик"}],
        "trigger": {"kind": "at", "at": START + 60},
        "expires_at": START + 3600,
        "preview": {"what": "тик"},
    }
    view = panel.preview_view(_session(description="Напомни"), _offer(),
                             task_plan=plan)
    assert "Масштаб:" not in view.text


# ── durable preview (post-purchase) stays consistent ─────────────────────

def test_durable_preview_matches_the_pre_purchase_estimate():
    plan = _validated_plan()
    quote = SimpleNamespace(
        terms={"target": {"text": "тик"}, "plan": plan},
        duration_seconds=0, actual_price_xtr=0, frozen_at=None)
    order = SimpleNamespace(quote=quote)
    view = task_effect.preview(order, plan)
    assert "8760" in view.get("estimate", "")
    assert "Бессрочно" not in view["end_condition"]


def test_durable_preview_marks_indefinite_without_a_sentinel():
    plan = {
        "steps": [{"action": "deliver", "text": "тик"}],
        "trigger": {"kind": "interval", "every": 3600},
        "indefinite": True,
        "preview": {"what": "тик"},
    }
    quote = SimpleNamespace(
        terms={"target": {"text": "тик"}, "plan": plan},
        duration_seconds=0, actual_price_xtr=0, frozen_at=None)
    order = SimpleNamespace(quote=quote)
    view = task_effect.preview(order, plan)
    assert view["end_condition"] == "Бессрочно, до отмены"
    assert "estimate" not in view
    assert "отмена" in view["conditions"].lower()


# ── existing indefinite lifetime contract (directive store) ──────────────

@pytest.mark.asyncio
async def test_indefinite_daily_directive_survives_restart_cancel_and_idempotency(
        db):
    issued = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=501,
        chat_id=-1001234567890,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-indefinite-calendar", ttl_seconds=None, now=START)
    assert issued.issued and issued.grant is not None
    grant = issued.grant
    assert grant.expires_at is None
    trigger = {"kind": "calendar", "freq": "daily", "at": "09:00",
               "tz": "UTC", "anchor_date": "2026-01-01"}
    # The open-ended obligation is created now but its first occurrence is
    # deliberately beyond the old 90-day boundary; the term must still be live.
    start_at = START + 200 * 86400
    result = await md.create_directive(
        db, owner_user_id=grant.owner_user_id, chat_id=grant.chat_id,
        steps=[{"action": "noop"}], trigger=trigger,
        grant_id=grant.grant_id, grant_generation=grant.generation,
        starts_at=start_at, indefinite=True,
        idempotency_key="indefinite-idem",
        source_text="бессрочно до отмены", now=START)
    assert result.ok and result.directive is not None
    directive = result.directive
    assert directive.indefinite is True
    assert directive.expires_at is None
    assert directive.next_due_at is not None
    assert int(directive.next_due_at) > START + 90 * 86400

    cursor = await db.db.execute(
        "SELECT expires_at, indefinite FROM %s WHERE directive_id=?"
        % md.ACTION_DIRECTIVES_TABLE, (directive.directive_id,))
    row = dict(await cursor.fetchone())
    assert row["expires_at"] is None
    assert int(row["indefinite"]) == 1

    # Idempotent retry returns the same durable row, not a second one.
    again = await md.create_directive(
        db, owner_user_id=grant.owner_user_id, chat_id=grant.chat_id,
        steps=[{"action": "noop"}], trigger=trigger,
        grant_id=grant.grant_id, grant_generation=grant.generation,
        starts_at=start_at, indefinite=True,
        idempotency_key="indefinite-idem",
        source_text="бессрочно до отмены", now=START)
    assert again.ok and again.directive is not None
    assert again.directive.directive_id == directive.directive_id

    # A controlled-clock occurrence far beyond the old 90-day boundary still
    # runs on time: the term is open-ended, not a sentinel date.
    run_at = int(directive.next_due_at)
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="clock-a")
    outcome = await runner.run_once(now=run_at)
    assert outcome.steps_run == 1
    live = await md.get_directive(db, directive.directive_id)
    assert live.state == md.STATE_ACTIVE
    assert int(live.next_due_at) > run_at

    # A fresh runner at the same instant (restart) does not re-run.
    restarted = md.DirectiveRunner(
        db, executor=Recorder(), worker_id="clock-b")
    replayed = await restarted.run_once(now=run_at)
    assert replayed.steps_run == 0

    # Cancellation is the real end condition.
    cancelled = await md.cancel_directive(
        db, directive.directive_id, now=run_at + 1)
    assert cancelled.ok
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_CANCELLED
    assert final.next_due_at is None
    after = await restarted.run_once(now=run_at + 86400)
    assert after.steps_run == 0


# ── full pre-purchase panel path ─────────────────────────────────────────

@pytest.fixture(autouse=True)
def _isolate_panel_state():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    yield
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()


def _panel_stack():
    from tests.test_shop_panel import add_effect, make_stack, setup
    from services.shop_execution import ShopEffectRegistry
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    return setup(make_stack(
        effects=effects,
        values={"shop.products.task.enabled": True,
                "shop.products.task.price_xtr": 0}))


@pytest.mark.asyncio
async def test_panel_full_path_shows_estimate_then_confirms_shown_plan():
    from tests.test_shop_panel import (BUYER, FakeCallback,
                                       pending_answer)
    stack = _panel_stack()
    plan = _validated_plan()
    calls = {"n": 0}

    async def planner(*, order, text):
        calls["n"] += 1
        return plan

    stack.service.set_task_planner(planner)
    await panel_handler.shop_panel_callback(
        FakeCallback("sp:start:task:0", bot=stack.bot))
    await panel_handler.shop_panel_pending_input(
        pending_answer("Каждый час публикуй курс в течение года",
                       bot=stack.bot))
    preview = stack.bot.edited[-1]
    assert "Объём: ≈ 8760 запусков" in preview["text"]
    assert calls["n"] == 1
    await panel_handler.shop_panel_callback(
        FakeCallback(_confirm_data(preview), bot=stack.bot))
    orders = stack.store.list_by_user(BUYER)
    assert len(orders) == 1
    # The exact shown plan is frozen into the order target.
    frozen = orders[0].quote.terms["target"]["plan"]
    assert frozen["expires_at"] == plan["expires_at"]


@pytest.mark.asyncio
async def test_confirm_cannot_charge_a_plan_compiled_after_the_shown_card():
    from tests.test_shop_panel import (BUYER, FakeCallback,
                                       pending_answer)
    stack = _panel_stack()
    plan = _validated_plan()
    calls = {"n": 0}

    async def planner(*, order, text):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient preview compile failure")
        return plan

    stack.service.set_task_planner(planner)
    await panel_handler.shop_panel_callback(
        FakeCallback("sp:start:task:0", bot=stack.bot))
    await panel_handler.shop_panel_pending_input(
        pending_answer("Каждый час публикуй курс в течение года",
                       bot=stack.bot))
    first = stack.bot.edited[-1]
    assert "Масштаб:" not in first["text"]
    assert calls["n"] == 1
    # The clicked card did not show the heavy plan. The confirm click compiles
    # it, must re-render the estimate and must not create the order yet.
    first_confirm = FakeCallback(_confirm_data(first), bot=stack.bot)
    await panel_handler.shop_panel_callback(first_confirm)
    assert stack.store.list_by_user(BUYER) == []
    assert first_confirm.answers[-1]["show_alert"] is True
    assert "обновились" in first_confirm.answers[-1]["text"] or \
        "подтвердите ещё раз" in first_confirm.answers[-1]["text"].lower()
    updated = stack.bot.edited[-1]
    assert "Объём: ≈ 8760 запусков" in updated["text"]
    # Only the now-shown heavy plan can be confirmed.
    await panel_handler.shop_panel_callback(
        FakeCallback(_confirm_data(updated), bot=stack.bot))
    orders = stack.store.list_by_user(BUYER)
    assert len(orders) == 1
    assert orders[0].quote.terms["target"]["plan"]["expires_at"] == \
        plan["expires_at"]
