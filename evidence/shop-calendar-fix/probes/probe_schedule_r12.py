"""Exact-candidate runtime probe for SHOP-SCHEDULE-CALENDAR-01 r12 (F1/F2/F3).

Drives the real panel handler, catalog, order store, invoice port and the real
``DirectiveRunner`` against the checked-out candidate.  Only Telegram delivery
and payment confirmation are simulated (the same explicit test ports the
project already uses); no product mechanism is replaced.

Print JSON to stdout.  Not part of the product or test suite.
"""
from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace

REPO = Path(os.environ["SHOP_CALENDAR_REPO"])
sys.path.insert(0, str(REPO))

from handlers import shop_panel as panel_handler  # noqa: E402
from services import action_grants as grants  # noqa: E402
from services import managed_directives as md  # noqa: E402
from services import schedule_calendar as sc  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services import shop_service  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_execution import ShopEffectRegistry  # noqa: E402
from services.shop_task_plan import count_scheduled_runs  # noqa: E402
from tests.test_shop_panel import (  # noqa: E402
    BUYER,
    FakeCallback,
    add_effect,
    make_stack,
    pending_answer,
    setup,
)

UTC = datetime.timezone.utc
EVERY = 120
RUNS = 3


def _identity() -> dict:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(REPO), *args], capture_output=True,
            text=True, timeout=20, check=False).stdout.strip()

    def sha(path: str) -> str:
        return hashlib.sha256(
            (REPO / path).read_bytes()).hexdigest()

    status = git("status", "--porcelain")
    dirty = [line for line in status.splitlines()
             if "evidence/" not in line]
    return {
        "repo": str(REPO),
        "commit": git("rev-parse", "HEAD"),
        "tree": git("rev-parse", "HEAD^{tree}"),
        "parent": git("rev-parse", "HEAD^"),
        "dirty_product": dirty,
        "hashes": {
            name: sha(name) for name in (
                "services/schedule_calendar.py",
                "services/shop_service.py",
                "services/shop_panel.py",
                "tests/test_shop_calendar_schedule_contract_r12.py",
            )
        },
        "python": sys.version.split()[0],
    }


def _exact_plan(base: int) -> dict:
    return {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": EVERY,
                    "until": base + 360, "misfire": "merge"},
        "limits": {"max_runs": RUNS},
        "starts_at": base + 120,
        "expires_at": base + 360,
        "preview": {"what": "напоминание", "end": "после третьего напоминания"},
    }


def _confirm_data(edited: dict) -> str:
    markup = edited.get("reply_markup")
    assert markup is not None
    for row in markup.inline_keyboard:
        for button in row:
            data = button.callback_data
            if data and data.startswith("sp:c:"):
                return data
    raise AssertionError("no confirm button")


async def scenario_panel() -> dict:
    clock = {"now": datetime.datetime.now(UTC).replace(microsecond=0)}
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    stack = setup(make_stack(
        effects=effects, now_fn=lambda: clock["now"],
        values={"shop.products.task.enabled": True,
                "shop.products.task.price_xtr": 7}))
    original_now = panel._now
    panel._now = lambda: clock["now"]
    seen = {"plan": None}

    async def planner(*, order, text):
        plan = _exact_plan(int(clock["now"].timestamp()))
        seen["plan"] = plan
        return plan

    stack.service.set_task_planner(planner)
    try:
        await panel_handler.shop_panel_callback(
            FakeCallback("sp:start:task:0", bot=stack.bot))
        await panel_handler.shop_panel_pending_input(
            pending_answer("Напоминай каждые 2 минуты, 3 раза",
                           bot=stack.bot))
        card = stack.bot.edited[-1]
        card_text = str(card["text"])
        plan = seen["plan"]
        trigger = plan["trigger"]
        base_ts = int(plan["starts_at"]) - 120
        preview_count = sc.scheduled_runs(
            trigger, starts_at=plan["starts_at"], now=base_ts,
            until=trigger["until"], max_runs=RUNS)
        validator_count = count_scheduled_runs(
            trigger, starts_at=plan["starts_at"], now=base_ts,
            until=trigger["until"], max_runs=RUNS)

        clock["now"] = clock["now"] + datetime.timedelta(seconds=EVERY + 1)
        stale = FakeCallback(_confirm_data(card), bot=stack.bot)
        await panel_handler.shop_panel_callback(stale)
        orders_after_stale = len(stack.store.list_by_user(BUYER))
        invoices_after_stale = len(stack.bot.invoices)
        updated = stack.bot.edited[-1]
        stale_answer = (stale.answers[-1] if stale.answers else {})

        await panel_handler.shop_panel_callback(
            FakeCallback(_confirm_data(updated), bot=stack.bot))
        orders = stack.store.list_by_user(BUYER)
        invoice = (stack.bot.invoices[0] if stack.bot.invoices else None)
        return {
            "preview_text": card_text,
            "preview_count": int(preview_count),
            "validator_count": int(validator_count),
            "shown_bound_3": "3 раза" in card_text,
            "shown_estimate_3": "≈ 3 запуска" in card_text,
            "shown_actual_end": "последний запуск" in card_text,
            "stale_confirm": {
                "alert": bool(stale_answer.get("show_alert")),
                "text": str(stale_answer.get("text") or ""),
                "orders": orders_after_stale,
                "invoices": invoices_after_stale,
                "rerendered_end": "последний запуск" in str(
                    updated["text"]),
            },
            "fresh_confirm": {
                "orders": len(orders),
                "invoice_amount": (
                    int(invoice["prices"][0].amount)
                    if invoice is not None else None),
                "order_status": str(orders[0].status.value) if orders else "",
                "frozen_plan_starts_at": (
                    int(orders[0].quote.terms["target"]["plan"]["starts_at"])
                    if orders else None),
            },
        }
    finally:
        panel._now = original_now


async def scenario_service() -> dict:
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    stack = setup(make_stack(
        effects=effects,
        values={"shop.products.task.enabled": True,
                "shop.products.task.price_xtr": 7}))
    base = int(stack.service.now().timestamp())
    plan = _exact_plan(base)
    purchase_at = datetime.datetime.fromtimestamp(base + EVERY + 1, tz=UTC)
    outcome: dict = {"raised": "", "promised": None, "available": None,
                     "orders": None, "invoices": None}
    try:
        await stack.service.start_purchase(
            ProductKey.TASK, user_id=BUYER, chat_id=-1005778012842,
            duration_seconds=0, target={"text": "напоминание"},
            task_plan=plan, order_id="probe-unreachable", now=purchase_at)
        outcome["raised"] = "none"
    except Exception as exc:  # noqa: BLE001
        outcome["raised"] = type(exc).__name__
        outcome["promised"] = getattr(exc, "promised", None)
        outcome["available"] = getattr(exc, "available", None)
        outcome["message"] = panel.checkout_error_text(exc)
    outcome["orders"] = len(stack.store.list_by_user(BUYER))
    outcome["invoices"] = len(stack.bot.invoices)
    outcome["order_row"] = stack.store.get("probe-unreachable") is not None
    return outcome


class _Recorder:
    def __init__(self) -> None:
        self.calls: list = []

    async def __call__(self, step, ctx):
        self.calls.append(ctx)
        return {"ok": True, "delivered": True,
                "result": {"delivered": True}}


def _sqlite_rows(path: str, sql: str) -> list[dict]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql)]
    finally:
        conn.close()


async def scenario_runtime() -> dict:
    now = int(datetime.datetime.now(UTC).timestamp())
    starts = now + 120
    trigger = {"kind": "interval", "every": EVERY,
               "until": starts + 3600, "misfire": "merge"}
    card_plan = {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": trigger,
        "limits": {"max_runs": RUNS},
        "starts_at": starts,
        "expires_at": starts + 3600,
        "preview": {"what": "напоминание"},
    }
    term = panel.task_plan_term(
        card_plan, now=datetime.datetime.fromtimestamp(now, tz=UTC))
    expected_last = sc.last_scheduled_run(
        trigger, starts_at=starts, now=now, until=starts + 3600,
        max_runs=RUNS)
    expected_label = datetime.datetime.fromtimestamp(
        expected_last, tz=UTC).strftime("%d.%m %H:%M")
    until_label = datetime.datetime.fromtimestamp(
        starts + 3600, tz=UTC).strftime("%d.%m %H:%M")
    path = str(Path(tempfile.mkdtemp(prefix="shop-calendar-r12-",
                                     dir="/tmp/opencode"))
               / "runtime.db")
    db = DatabaseService(path)
    await db.initialize()
    try:
        issued = await grants.issue_grant(
            db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=501,
            chat_id=-1001234567890,
            capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
            scope={"params": {"directive": True}},
            source_kind=grants.SOURCE_MANUAL_ADMIN,
            order_id="probe-schedule-" + uuid.uuid4().hex,
            ttl_seconds=10 ** 9, now=now)
        assert issued.issued and issued.grant is not None
        created = await md.create_directive(
            db, owner_user_id=501, chat_id=-1001234567890,
            steps=[{"action": "deliver", "text": "напоминание"}],
            trigger=trigger, grant_id=issued.grant.grant_id,
            grant_generation=issued.grant.generation,
            source_text="Напоминай каждые 2 минуты, 3 раза",
            starts_at=starts, expires_at=starts + 3600,
            limits={"max_runs": RUNS}, now=now)
        assert created.ok and created.directive is not None
        recorder = _Recorder()
        runner = md.DirectiveRunner(db, executor=recorder,
                                    worker_id="probe")
        delivered: list[int] = []
        while True:
            directive = await md.get_directive(
                db, created.directive.directive_id)
            if directive is None or directive.state != md.STATE_ACTIVE \
                    or directive.next_due_at is None:
                break
            due = int(directive.next_due_at)
            result = await runner.run_once(now=due)
            assert result.steps_run == 1
            delivered.append(due)
        rows = _sqlite_rows(
            path, "SELECT state, expires_at, next_due_at FROM "
                  "action_directives")
        return {
            "card_term": term,
            "expected_last": expected_last,
            "card_shows_expected_last": expected_label in term,
            "card_does_not_claim_until_as_last": (
                until_label not in term.split("последний запуск")[-1]),
            "deliveries": delivered,
            "delivery_count": len(delivered),
            "last_equals_card_end": bool(delivered)
            and delivered[-1] == expected_last,
            "first_is_starts_at": bool(delivered)
            and delivered[0] == starts,
            "directive": rows,
        }
    finally:
        await db.close()


async def main() -> None:
    result = {"identity": _identity()}
    for name, scenario in (("panel", scenario_panel),
                           ("service", scenario_service),
                           ("runtime", scenario_runtime)):
        try:
            result[name] = await scenario()
        except Exception as exc:  # noqa: BLE001
            result[name] = {"pass": False,
                            "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    asyncio.run(main())
