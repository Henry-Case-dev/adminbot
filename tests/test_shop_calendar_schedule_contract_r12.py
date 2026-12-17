"""SHOP-SCHEDULE-CALENDAR-01 r12 — F1/F2/F3 user-facing schedule contract.

Independent re-review of r11 (``evidence/shop-calendar-review-final/REVIEW.md``)
found that the runtime narrow contract passed while the buyer-facing schedule
did not:

* **F1** — an exact plan ``starts_at=T+120, every=120, until=T+360,
  max_runs=3`` showed «3 раза» but «≈2 запуска»: the presentation estimate
  skipped the ``starts_at`` slot the durable runtime executes.
* **F2** — the same plan was accepted and paid, then failed at
  materialization with ``task_schedule_unreachable`` (0 deliveries, refund
  pending) because no confirmation-time reachability check existed.
* **F3** — a count-bounded plan stored a much later ``until`` than its last
  actual run and the card showed no actual end.

These tests bind the pre-purchase card, the confirmation guard and the real
directive grid to one canonical count/estimate.  They use the real panel,
catalog, orders/invoices, SQLite and ``DirectiveRunner``; only the planner
result is a deterministic typed fixture (its shape is the frozen plan under
test, not the behavior).
"""
from __future__ import annotations

import datetime
import uuid
from types import SimpleNamespace

import pytest
import pytest_asyncio

from handlers import shop_panel as panel_handler
from services import action_grants as grants
from services import managed_directives as md
from services import schedule_calendar as sc
from services import shop_panel as panel
from services import shop_service
from services.database import DatabaseService
from services.shop_catalog import (
    OfferContext,
    PriceState,
    ProductKey,
    ProductScope,
    ViewerContext,
)
from services.shop_execution import ShopEffectRegistry
from services.shop_orders import OrderStatus
from services.shop_panel_store import PanelSession
from tests.test_shop_panel import (
    BUYER,
    FakeCallback,
    add_effect,
    make_stack,
    pending_answer,
    setup,
)

UTC = datetime.timezone.utc

EXACT_EVERY = 120
EXACT_RUNS = 3


def _exact_plan(base_ts: int) -> dict:
    """The exact r5 shape from the review: T+120 / every 120 / until T+360."""
    return {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": EXACT_EVERY,
                    "until": base_ts + 360, "misfire": "merge"},
        "limits": {"max_runs": EXACT_RUNS},
        "starts_at": base_ts + 120,
        "expires_at": base_ts + 360,
        "preview": {"what": "напоминание", "end": "после третьего напоминания"},
    }


def _offer(*, duration: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        scope=ProductScope.CHAT, duration_seconds=duration, price_xtr=7,
        price_state=PriceState.CONFIGURED, authorization_options=(),
        indefinite=False, tier=None, conflict=None,
        effective=SimpleNamespace(revision="r1"))


def _session(*, description: str = "Напоминай каждые 2 минуты, 3 раза"):
    return PanelSession(
        token="schedule-contract", chat_id=-1005778012842, user_id=BUYER,
        product_key=ProductKey.TASK, duration_seconds=0, stage="preview",
        description=description)


def _grid(trigger: dict, *, now: int, starts_at: int | None = None,
          until: int | None = None, max_runs: int | None = None
          ) -> tuple[int, int | None, int | None]:
    """Independent runtime-grid oracle built from the pre-existing slots.

    It deliberately does not call the new canonical helper: the expected
    count/end comes from the same public grid primitives ``DirectiveRunner``
    uses, so a shared implementation bug cannot satisfy its own test.
    """
    kind = str(trigger.get("kind") or "")
    limit = min([value for value in (until, trigger.get("until"))
                 if value is not None], default=None)
    cap = int(max_runs) if max_runs else None
    if kind == "interval":
        every = None if trigger.get("weekdays") else max(
            1, int(trigger.get("every") or 1))
        anchor = int(starts_at) if starts_at is not None else int(now)
        not_before = (int(starts_at) if starts_at is not None
                      and int(starts_at) > int(now) else int(now) + 1)
        slot = sc.first_interval_slot(trigger, not_before=not_before,
                                      anchor=anchor)

        def advance(value):
            return sc.next_interval_slot(trigger, after=int(value),
                                         anchor=anchor)
    elif kind == "calendar":
        every = None
        not_before = int(now) if starts_at is None \
            else max(int(now), int(starts_at))
        slot = sc.first_occurrence(trigger, not_before=not_before)

        def advance(value):
            return sc.next_occurrence(trigger, int(value))
    else:
        return 0, None, None
    count, first, last = 0, None, None
    while slot is not None and (limit is None or int(slot) <= int(limit)):
        if cap is not None and count >= cap:
            break
        count += 1
        first = int(slot) if first is None else first
        last = int(slot)
        slot = advance(slot)
    return count, first, last


def _expect(trigger: dict, *, now: int, starts_at=None, until=None,
            max_runs=None) -> int:
    return _grid(trigger, now=int(now), starts_at=starts_at, until=until,
                 max_runs=max_runs)[0]


def _task_effects() -> ShopEffectRegistry:
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    return effects


# ── F1: one count for card, confirmation and runtime ─────────────────────
def test_exact_plan_estimate_includes_the_starts_at_slot():
    now = int(datetime.datetime.now(UTC).timestamp())
    plan = _exact_plan(now)
    trigger = plan["trigger"]
    expected = _expect(trigger, now=now, starts_at=plan["starts_at"],
                       until=trigger["until"], max_runs=EXACT_RUNS)
    assert expected == EXACT_RUNS
    estimate = sc.estimate_runs(
        trigger, starts_at=plan["starts_at"],
        expires_at=plan["expires_at"], max_runs=EXACT_RUNS, now=now)
    assert estimate["count"] == expected
    # The same function must not promise more than the runtime after a slot
    # was consumed; parity holds in both directions.
    late = now + 2 * EXACT_EVERY
    assert sc.estimate_runs(
        trigger, starts_at=plan["starts_at"],
        expires_at=plan["expires_at"], max_runs=EXACT_RUNS, now=late
    )["count"] == EXACT_RUNS - 1


def test_exact_plan_card_shows_the_same_count_as_the_runtime():
    now = int(datetime.datetime.now(UTC).timestamp())
    plan = _exact_plan(now)
    view = panel.preview_view(_session(), _offer(), task_plan=plan)
    assert "Срок поручения: каждые 2 минуты, 3 раза" in view.text
    assert "Объём: ≈ 3 запуска по расписанию" in view.text
    assert "≈ 2 запуска" not in view.text
    assert "точное число зависит от момента запуска" in view.text


# ── F2: confirmation-time reachability before any charge ─────────────────
def test_plan_is_stale_once_the_promised_runs_no_longer_fit():
    now = int(datetime.datetime.now(UTC).timestamp())
    plan = _exact_plan(now)
    assert panel.task_plan_is_current(plan, now=now) is True
    # The first slot is still ahead: the whole promise fits.
    assert panel.task_plan_is_current(plan, now=now + 119) is True
    # The frozen first slot stays due until the next grid occurrence.
    assert panel.task_plan_is_current(plan, now=now + EXACT_EVERY + 1) is True
    assert panel.task_plan_is_current(plan, now=now + 2 * EXACT_EVERY) is False


@pytest.mark.parametrize('limits', [{}, {'max_runs': 1}])
def test_last_slot_is_confirmable_only_through_inclusive_end(limits):
    base = int(datetime.datetime.now(UTC).timestamp())
    plan = _exact_plan(base)
    end = plan['trigger']['until']
    plan.update(starts_at=end, limits=limits)
    assert panel.task_plan_is_current(plan, now=end)
    assert shop_service._task_schedule_gap(plan, now=end) is None
    assert not panel.task_plan_is_current(plan, now=end + 1)
    assert shop_service._task_schedule_gap(plan, now=end + 1) == (1, 0)


def test_plan_is_current_for_a_count_only_schedule_after_any_delay():
    # A plan without an explicit deadline is anchored at activation, so a
    # delayed payment cannot truncate it and must stay confirmable.
    now = int(datetime.datetime.now(UTC).timestamp())
    plan = {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": EXACT_EVERY},
        "limits": {"max_runs": EXACT_RUNS},
        "preview": {"what": "напоминание"},
    }
    assert panel.task_plan_is_current(plan, now=now + 10 * 86400) is True


def _service_clock(stack):
    """The checkout instant: the public seam when present, else the base one."""
    reader = getattr(stack.service, "now", None) or stack.service._now
    return reader()


@pytest.mark.asyncio
async def test_service_refuses_unreachable_plan_before_any_invoice():
    stack = setup(make_stack(
        effects=_task_effects(),
        values={"shop.products.task.enabled": True,
                "shop.products.task.price_xtr": 7}))
    base = int(_service_clock(stack).timestamp())
    plan = _exact_plan(base)
    purchase_at = datetime.datetime.fromtimestamp(
        base + 2 * EXACT_EVERY, tz=UTC)
    exc_type = getattr(shop_service, "TaskScheduleUnreachable", None)
    with pytest.raises(Exception) as info:
        await stack.service.start_purchase(
            ProductKey.TASK, user_id=BUYER, chat_id=-1005778012842,
            duration_seconds=0, target={"text": "напоминание"},
            task_plan=plan, order_id="schedule-unreachable",
            now=purchase_at)
    assert exc_type is not None, "no pre-payment reachability guard"
    assert isinstance(info.value, exc_type)
    assert int(info.value.promised) == EXACT_RUNS
    assert int(info.value.available) == EXACT_RUNS - 1
    # Nothing was charged, quoted or queued before the refusal.
    assert stack.bot.invoices == []
    assert stack.store.get("schedule-unreachable") is None
    assert stack.store.list_by_user(BUYER) == []
    message = panel.checkout_error_text(info.value)
    assert "2 из 3" in message and "звёзды не списаны" in message.lower()


@pytest.mark.asyncio
async def test_web_style_free_quote_cannot_execute_unreachable_plan():
    """The web/Mini App path freezes its own quote, then authorizes free."""
    stack = setup(make_stack(
        effects=_task_effects(),
        values={"shop.products.task.enabled": True,
                "shop.products.task.price_xtr": 0}))
    base = int(_service_clock(stack).timestamp())
    plan = _exact_plan(base)
    draft = stack.orders.create_draft(
        buyer_user_id=BUYER, product_key=ProductKey.TASK,
        chat_id=-1005778012842, now=stack.service._now())
    quoted = stack.orders.freeze_quote(
        draft.order_id,
        context=OfferContext(
            chat_id=-1005778012842,
            viewer=ViewerContext(user_id=BUYER),
            target={"text": "напоминание", "plan": plan}),
        expected_version=draft.version, idempotency_key="web-quote",
        duration_seconds=0, now=stack.service._now())
    assert quoted.quote is not None
    purchase_at = datetime.datetime.fromtimestamp(
        base + 2 * EXACT_EVERY, tz=UTC)
    with pytest.raises(Exception) as info:
        await stack.service.authorize_free(
            quoted.order_id, user_id=BUYER,
            expected_version=quoted.version,
            idempotency_key="web-authorize", now=purchase_at)
    assert isinstance(info.value, shop_service.TaskScheduleUnreachable)
    assert stack.queue.orders == []
    assert stack.grants.issued == []
    assert stack.store.get(quoted.order_id).status is not OrderStatus.AUTHORIZED_UNPAID


@pytest.mark.asyncio
async def test_confirm_after_delay_rerenders_without_charging(monkeypatch):
    clock = {"now": datetime.datetime.now(UTC).replace(microsecond=0)}
    effects = _task_effects()
    stack = setup(make_stack(
        effects=effects, now_fn=lambda: clock["now"],
        values={"shop.products.task.enabled": True,
                "shop.products.task.price_xtr": 7}))
    monkeypatch.setattr(panel, "_now", lambda: clock["now"])
    calls = {"n": 0}

    async def planner(*, order, text):
        calls["n"] += 1
        return _exact_plan(int(clock["now"].timestamp()))

    stack.service.set_task_planner(planner)
    await panel_handler.shop_panel_callback(
        FakeCallback("sp:start:task:0", bot=stack.bot))
    await panel_handler.shop_panel_pending_input(
        pending_answer("Напоминай каждые 2 минуты, 3 раза", bot=stack.bot))
    card = stack.bot.edited[-1]
    assert "Срок поручения: каждые 2 минуты, 3 раза" in card["text"]
    assert "Объём: ≈ 3 запуска" in card["text"]
    assert stack.store.list_by_user(BUYER) == []

    # The user waits past the frozen first slot, then confirms. The card shown
    # no longer matches the executable grid: re-render, do not charge.
    clock["now"] += datetime.timedelta(seconds=2 * EXACT_EVERY)
    stale_confirm = FakeCallback(_confirm_data(card), bot=stack.bot)
    await panel_handler.shop_panel_callback(stale_confirm)
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    assert stale_confirm.answers[-1]["show_alert"] is True
    answer = stale_confirm.answers[-1]["text"].lower()
    assert "обновились" in answer or "подтвердите" in answer
    updated = stack.bot.edited[-1]
    assert "Объём: ≈ 3 запуска" in updated["text"]
    assert calls["n"] >= 2

    # Only the updated card can be paid, and that charge is the shown price.
    await panel_handler.shop_panel_callback(
        FakeCallback(_confirm_data(updated), bot=stack.bot))
    orders = stack.store.list_by_user(BUYER)
    assert len(orders) == 1
    assert int(orders[0].quote.actual_price_xtr) == 7
    assert len(stack.bot.invoices) == 1
    assert int(stack.bot.invoices[0]["prices"][0].amount) == 7


# ── F3: the shown/summary end is the schedule's actual end ───────────────
def test_count_bounded_card_shows_its_actual_end_not_a_later_term():
    now = int(datetime.datetime.now(UTC).timestamp())
    starts = now + 120
    trigger = {"kind": "interval", "every": EXACT_EVERY,
               "until": starts + 3600, "misfire": "merge"}
    plan = {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": trigger,
        "limits": {"max_runs": EXACT_RUNS},
        "starts_at": starts,
        "expires_at": starts + 3600,
        "preview": {"what": "напоминание"},
    }
    count, _, last = _grid(
        trigger, now=now, starts_at=starts, until=starts + 3600,
        max_runs=EXACT_RUNS)
    assert count == EXACT_RUNS
    assert last == starts + EXACT_EVERY * (EXACT_RUNS - 1)
    stamp = datetime.datetime.fromtimestamp(last, tz=UTC)
    term = panel.task_plan_term(plan)
    assert f"{stamp:%d.%m %H:%M} UTC" in term
    late_stamp = datetime.datetime.fromtimestamp(starts + 3600, tz=UTC)
    assert f"{late_stamp:%d.%m %H:%M} UTC" not in term
    # A count-only plan moves with the activation instant and says so.
    count_only = {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": EXACT_EVERY},
        "limits": {"max_runs": EXACT_RUNS},
        "preview": {"what": "напоминание"},
    }
    assert "последний запуск по расписанию около" in panel.task_plan_term(
        count_only)


def test_calendar_count_bounded_card_shows_its_actual_end():
    now = int(datetime.datetime.now(UTC).timestamp())
    today = datetime.datetime.fromtimestamp(now, tz=UTC).date()
    starts = now + 86400
    trigger = {"kind": "calendar", "freq": "daily", "at": "09:00",
               "tz": "UTC", "anchor_date": today.isoformat()}
    plan = {
        "steps": [{"action": "deliver", "text": "сводка"}],
        "trigger": trigger,
        "limits": {"max_runs": 3},
        "starts_at": starts,
        "expires_at": starts + 10 * 86400,
        "preview": {"what": "сводка"},
    }
    _, _, last = _grid(trigger, now=now, starts_at=starts, max_runs=3)
    assert last is not None
    stamp = datetime.datetime.fromtimestamp(last, tz=UTC)
    term = panel.task_plan_term(plan)
    assert "ежедневно в 09:00, 3 раза" in term
    assert f"{stamp:%d.%m %H:%M} UTC" in term


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "schedule-contract.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


class _Recorder:
    def __init__(self):
        self.calls = []

    async def __call__(self, step, ctx):
        self.calls.append(ctx)
        return {"ok": True, "delivered": True,
                "result": {"delivered": True}}


@pytest.mark.asyncio
async def test_durable_grid_ends_at_the_advertised_instant(db):
    now = int(datetime.datetime.now(UTC).timestamp())
    trigger = {"kind": "interval", "every": EXACT_EVERY,
               "until": now + 3600, "misfire": "merge"}
    last = _grid(trigger, now=now, until=now + 3600,
                 max_runs=EXACT_RUNS)[2]
    grant = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=501,
        chat_id=-1001234567890,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-schedule-contract-" + uuid.uuid4().hex,
        ttl_seconds=10 ** 9, now=now)
    assert grant.issued and grant.grant is not None
    # Materialized at the same ``now`` the card was rendered for: the durable
    # grid is the advertised grid (the 121 s evidence delay is what F2 now
    # forces to re-confirm instead of paying).
    created = await md.create_directive(
        db, owner_user_id=501, chat_id=-1001234567890,
        steps=[{"action": "deliver", "text": "напоминание"}],
        trigger=trigger, grant_id=grant.grant.grant_id,
        grant_generation=grant.grant.generation,
        source_text="Напоминай каждые 2 минуты, 3 раза",
        expires_at=now + 3600, limits={"max_runs": EXACT_RUNS}, now=now)
    assert created.ok and created.directive is not None
    recorder = _Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="contract")
    delivered = []
    while True:
        directive = await md.get_directive(db, created.directive.directive_id)
        if directive is None or directive.state != md.STATE_ACTIVE \
                or directive.next_due_at is None:
            break
        due = int(directive.next_due_at)
        outcome = await runner.run_once(now=due)
        assert outcome.steps_run == 1
        delivered.append(due)
    assert delivered == [now + EXACT_EVERY, now + EXACT_EVERY * 2,
                         now + EXACT_EVERY * 3]
    assert delivered[-1] == last
    assert len(delivered) == EXACT_RUNS


def _confirm_data(edited: dict) -> str:
    markup = edited.get("reply_markup")
    assert markup is not None
    for row in markup.inline_keyboard:
        for button in row:
            data = button.callback_data
            if data and data.startswith("sp:c:"):
                return data
    raise AssertionError("no confirm button")
