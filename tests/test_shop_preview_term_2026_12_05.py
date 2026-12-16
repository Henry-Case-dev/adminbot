"""SHOP-PREVIEW-TERM-01 — task preview shows the compiled plan term.

Live acceptance F1c (2.58.307) observed ``Срок: разово`` on every task
preview although the directive was periodic.  The presentation layer read
``quote.duration_seconds`` (0 for a task tariff) instead of the structured
plan.  This module pins the presentation contract:

* an interval/calendar/event plan is rendered from the plan itself, never
  from the task tariff's zero duration;
* a genuinely one-off plan keeps the previous ``разово`` text;
* a missing plan is an honest "term is defined by the plan" state, not a
  fabricated "разово";
* prices, the confirm control and the frozen order payload are unchanged.
"""
from __future__ import annotations

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from tests.test_shop_panel import NOW, FakeCallback
from tests.test_shop_prepay_clarify_2026_12_04 import (
    ScriptedPlanner,
    _last_card,
    _open_task_preview,
    _orders,
    _task_stack,
)

NOW_TS = int(NOW.timestamp())


INTERVAL_PLAN = {
    "steps": [{"action": "deliver", "text": "тик"}],
    "trigger": {
        "kind": "interval",
        "every": 60,
        "misfire": "merge",
    },
    "limits": {"max_runs": 2},
    "expires_at": None,
    "starts_at": None,
    "targets": {},
    "preview": {"what": "ТИК", "who": "в этом чате",
                "when": "каждую минуту", "end": "2 запуска"},
}

AT_PLAN = {
    "steps": [{"action": "deliver", "text": "один раз"}],
    "trigger": {"kind": "at", "at": NOW_TS + 600},
    "limits": {"max_runs": 1},
    "expires_at": None,
    "starts_at": None,
    "targets": {},
    "preview": {"what": "один раз", "who": "в этом чате",
                "when": "через десять минут", "end": "один запуск"},
}


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    panel_handler._sessions = panel.SessionStore()
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


def _setup(stack, answers):
    planner_stub = ScriptedPlanner(answers)
    stack.service.set_task_planner(planner_stub)
    panel_handler.setup_shop_panel(stack.service)
    return planner_stub


def _labels(card) -> list[str]:
    markup = card.get("reply_markup")
    if markup is None:
        return []
    return [button.text for row in markup.inline_keyboard for button in row]


@pytest.mark.asyncio
async def test_interval_plan_term_is_rendered_and_confirm_is_unchanged():
    stack = _task_stack()
    planner_stub = _setup(stack, [INTERVAL_PLAN])
    try:
        session = await _open_task_preview(
            stack, "Присылай ТИК каждую минуту, всего два раза")
        card = _last_card(stack)
        assert "Срок поручения: каждую минуту, 2 раза" in card["text"]
        assert "Срок поручения: разово" not in card["text"]
        # Price and confirm control are the same commercial contract.
        assert "Стоимость: 50 ★" in card["text"]
        assert "Подтвердить и оплатить" in _labels(card)
        assert _orders(stack) == []

        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{session.token}", bot=stack.bot))
        orders = _orders(stack)
        assert len(orders) == 1
        assert len(stack.bot.invoices) == 1
        assert stack.bot.invoices[0]["prices"][0].amount == 50
        frozen = orders[0].quote.terms["target"]["plan"]
        assert frozen["trigger"]["kind"] == "interval"
        assert frozen["limits"]["max_runs"] == 2
        # The plan displayed before payment is the one frozen at confirmation.
        assert len(planner_stub.calls) == 1
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_one_off_plan_keeps_previous_term_text():
    stack = _task_stack()
    _setup(stack, [AT_PLAN, AT_PLAN])
    try:
        await _open_task_preview(stack, "Напомни один раз через десять минут")
        card = _last_card(stack)
        assert "Срок поручения: разово" in card["text"]
        assert "по плану поручения" not in card["text"]
        assert "Стоимость: 50 ★" in card["text"]
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_missing_plan_is_an_honest_term_not_a_fake_one_off():
    stack = _task_stack()
    panel_handler.setup_shop_panel(stack.service)
    try:
        session = await _open_task_preview(stack, "Присылай ТИК каждую минуту")
        card = _last_card(stack)
        assert "Срок поручения: по плану поручения" in card["text"]
        assert "Срок поручения: разово" not in card["text"]
        assert "Стоимость: 50 ★" in card["text"]
        assert session.duration_seconds == 0
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_planner_error_is_not_cached_as_a_fake_term():
    class BrokenPlanner:
        def __init__(self):
            self.calls = 0

        async def __call__(self, *, order, text):
            self.calls += 1
            raise RuntimeError("provider down")

    stack = _task_stack()
    planner_stub = BrokenPlanner()
    stack.service.set_task_planner(planner_stub)
    panel_handler.setup_shop_panel(stack.service)
    try:
        await _open_task_preview(stack, "Присылай ТИК каждую минуту")
        card = _last_card(stack)
        assert "Срок поручения: по плану поручения" in card["text"]
        assert "Срок поручения: разово" not in card["text"]
    finally:
        stack.store.close()


def test_plan_term_helper_uses_only_structured_plan_fields():
    assert panel.task_plan_term(INTERVAL_PLAN, now=NOW) == (
        "каждую минуту, 2 раза, последний запуск по расписанию около "
        "02.12 12:02 UTC")
    assert panel.task_plan_term(AT_PLAN) is None
    daily = {
        "trigger": {"kind": "calendar", "freq": "daily", "at": "09:30"},
        "limits": {"max_runs": 3},
    }
    assert panel.task_plan_term(daily, now=NOW) == "ежедневно в 09:30, 3 раза"
    weekly_monday = {
        "trigger": {"kind": "calendar", "freq": "weekly", "weekday": 0,
                    "at": "09:30"},
        "limits": {"max_runs": 4},
    }
    assert (panel.task_plan_term(weekly_monday, now=NOW)
            == "по понедельникам в 09:30, 4 раза")
    event = {"trigger": {"kind": "event", "event": "message"},
             "limits": {}}
    assert panel.task_plan_term(event) == "по событию"
    assert panel.task_plan_is_current(INTERVAL_PLAN)
    stale = {"trigger": {"kind": "at", "at": NOW_TS}}
    assert not panel.task_plan_is_current(stale, now=NOW_TS + 1)


def test_cached_plan_is_bound_to_the_shown_text_and_term():
    session = panel.SessionStore().create(
        chat_id=-100, user_id=1, product_key=ProductKey.TASK,
        duration_seconds=0, stage="preview")
    session.description = "Присылай ТИК"
    panel.set_session_task_plan(session, INTERVAL_PLAN)
    assert panel.session_task_plan(session) == INTERVAL_PLAN
    session.description = "Присылай другой ТИК"
    assert panel.session_task_plan(session) is None


def test_sqlite_panel_store_persists_plan_without_new_columns(tmp_path):
    from services.shop_panel_store import SQLitePanelDraftStore

    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"))
    try:
        session = store.create(
            chat_id=-100, user_id=1, product_key=ProductKey.TASK,
            duration_seconds=0, stage="preview")
        session.description = "Присылай ТИК каждую минуту"
        panel.set_session_task_plan(session, INTERVAL_PLAN)
        store.save(session)

        loaded = store.by_token(session.token, -100, 1)
        assert loaded is not None
        assert panel.session_task_plan(loaded) == INTERVAL_PLAN
        # The reserved cache key never leaks into the moderation reply target.
        assert loaded.reply_target == {}
    finally:
        store.close()
