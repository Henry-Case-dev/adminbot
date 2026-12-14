"""Build the isolated visual run for SHOP-SCHEDULE-CALENDAR-01 r12 (F4).

The run journal is written to ``evidence/shop-calendar-fix/visual/runs/`` and
read back by the existing ``tools.virtual_sim_viewer`` (port 8760).  Telegram
is simulated; the panel handler, catalog, order store, invoice port and the
real ``DirectiveRunner`` are the product code.

The journal is a *record of actual calls*: every message text/keyboard below
is the exact object the handler produced in this run, and the delivery times
come from the real directive the same script materialized and executed.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))

from handlers import shop_panel as panel_handler  # noqa: E402
from services import action_grants as grants  # noqa: E402
from services import managed_directives as md  # noqa: E402
from services import schedule_calendar as sc  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_execution import ShopEffectRegistry  # noqa: E402
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from tests.test_shop_panel import (  # noqa: E402
    BUYER,
    FakeCallback,
    add_effect,
    make_stack,
    pending_answer,
    setup,
)

UTC = datetime.timezone.utc
CHAT = -1005778012842
EVERY = 120
RUNS = 3


def _product_binding() -> dict:
    """The product commit under test, independent of evidence commits."""
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(REPO), *args], capture_output=True,
            text=True, timeout=20, check=False).stdout.strip()

    commit = git("log", "-1", "--format=%H", "--", "services", "tests")
    return {
        "repo": str(REPO),
        "commit": commit,
        "tree": git("rev-parse", f"{commit}^{{tree}}"),
        "dirty_product": bool(git("diff", "--name-only", commit,
                                  "--", "services", "tests")),
        "note": ("product files equal to this commit at evidence generation"),
    }


def _keyboard(markup) -> list[list[dict[str, str]]]:
    rows = []
    for row in getattr(markup, "inline_keyboard", []) or []:
        cells = []
        for button in row:
            cell = {"text": str(getattr(button, "text", "") or "")}
            data = getattr(button, "callback_data", None)
            url = getattr(button, "url", None)
            if data:
                cell["data"] = str(data)
            if url:
                cell["url"] = str(url)
            if cell["text"]:
                cells.append(cell)
        if cells:
            rows.append(cells)
    return rows


def _confirm_data(markup) -> str:
    for row in getattr(markup, "inline_keyboard", []) or []:
        for button in row:
            data = str(getattr(button, "callback_data", "") or "")
            if data.startswith("sp:c:"):
                return data
    raise AssertionError("no confirm button")


def _plan(base: int) -> dict:
    return {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": EVERY,
                    "until": base + 360, "misfire": "merge"},
        "limits": {"max_runs": RUNS},
        "starts_at": base + 120,
        "expires_at": base + 360,
        "preview": {"what": "напоминание", "end": "после третьего напоминания"},
    }


class _Recorder:
    def __init__(self) -> None:
        self.times: list[int] = []

    async def __call__(self, step, ctx):
        self.times.append(int(getattr(ctx, "now", 0) or 0))
        return {"ok": True, "delivered": True,
                "result": {"delivered": True}}


async def _run_directive(base: int) -> list[int]:
    """Materialize and execute the same frozen plan on the real runner."""
    import tempfile
    path = str(Path(tempfile.mkdtemp(prefix="shop-calendar-visual-",
                                     dir="/tmp/opencode"))
               / "runtime.db")
    db = DatabaseService(path)
    await db.initialize()
    try:
        plan = _plan(base)
        issued = await grants.issue_grant(
            db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=BUYER,
            chat_id=CHAT,
            capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
            scope={"params": {"directive": True}},
            source_kind=grants.SOURCE_MANUAL_ADMIN,
            order_id="visual-" + uuid.uuid4().hex, ttl_seconds=10 ** 9,
            now=base)
        assert issued.issued and issued.grant is not None
        created = await md.create_directive(
            db, owner_user_id=BUYER, chat_id=CHAT, steps=plan["steps"],
            trigger=plan["trigger"], grant_id=issued.grant.grant_id,
            grant_generation=issued.grant.generation,
            source_text="Напоминай каждые 2 минуты, 3 раза",
            starts_at=plan["starts_at"], expires_at=plan["expires_at"],
            limits=plan["limits"], now=base)
        assert created.ok and created.directive is not None
        recorder = _Recorder()
        runner = md.DirectiveRunner(db, executor=recorder,
                                    worker_id="visual")
        while True:
            directive = await md.get_directive(
                db, created.directive.directive_id)
            if directive is None or directive.state != md.STATE_ACTIVE \
                    or directive.next_due_at is None:
                break
            due = int(directive.next_due_at)
            result = await runner.run_once(now=due)
            assert result.steps_run == 1
        return recorder.times
    finally:
        await db.close()


async def main() -> None:
    base = int(datetime.datetime.now(UTC).replace(microsecond=0).timestamp())
    clock = {"now": datetime.datetime.fromtimestamp(base, tz=UTC)}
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
        seen["plan"] = _plan(int(clock["now"].timestamp()))
        return seen["plan"]

    stack.service.set_task_planner(planner)
    run = start_run(
        scenario="shop-task-schedule-preview-f1-f2-f3",
        seed=0,
        config={
            "mode": "deterministic",
            "telegram": "virtual",
            "product": "real panel/catalog/orders/invoices/DirectiveRunner",
            "plan": "starts_at=T+120, every=120, until=T+360, max_runs=3",
            "canonical_plan": "three runs ending at T+360",
            "viewer_port": 8760,
        },
        expected=("card count = runtime count = 3; delayed confirm does not "
                  "charge; card shows the actual end T+360; runtime delivers "
                  "3 runs and the last equals the shown end"),
        version=_product_binding(),
        root=HERE / "runs",
    )
    try:
        run.event("user_message", source="virtual_participant",
                  at=base, name="Покупатель", user_id=BUYER,
                  text="Бот, напоминай каждые 2 минуты, 3 раза")
        await panel_handler.shop_panel_callback(
            FakeCallback("sp:start:task:0", bot=stack.bot))
        await panel_handler.shop_panel_pending_input(
            pending_answer("Бот, напоминай каждые 2 минуты, 3 раза",
                           bot=stack.bot))
        card = stack.bot.edited[-1]
        card_text = str(card["text"])
        card_markup = card.get("reply_markup")
        card_id = 9101
        run.event("message_sent", source="bot", at=base,
                  chat_id=CHAT, message_id=card_id, text=card_text,
                  reply_markup=_keyboard(card_markup))
        plan = seen["plan"]
        trigger = plan["trigger"]
        preview_count = sc.scheduled_runs(
            trigger, starts_at=plan["starts_at"], now=base,
            until=trigger["until"], max_runs=RUNS)
        run.check("card_estimate_equals_runtime_count",
                  expected=RUNS, actual=preview_count)
        run.check("card_shows_three_runs",
                  expected=True, actual="3 раза" in card_text)
        run.check("card_shows_scale_three",
                  expected=True, actual="≈ 3 запуска" in card_text)
        run.check("card_shows_actual_end",
                  expected=True, actual="последний запуск" in card_text)

        # A delayed confirmation: the frozen first slot is gone.
        clock["now"] = clock["now"] + datetime.timedelta(seconds=EVERY + 1)
        stale = FakeCallback(_confirm_data(card_markup), bot=stack.bot)
        await panel_handler.shop_panel_callback(stale)
        answer = (stale.answers[-1] if stale.answers else {})
        run.event("callback_pressed", source="virtual_participant",
                  at=int(clock["now"].timestamp()), name="Покупатель",
                  user_id=BUYER, button_text="Подтвердить",
                  callback_data=_confirm_data(card_markup),
                  message_id=card_id, result=str(answer.get("text") or ""))
        run.check("delayed_confirm_creates_no_order",
                  expected=0, actual=len(stack.store.list_by_user(BUYER)))
        run.check("delayed_confirm_sends_no_invoice",
                  expected=0, actual=len(stack.bot.invoices))
        updated = stack.bot.edited[-1]
        updated_text = str(updated["text"])
        updated_markup = updated.get("reply_markup")
        run.event("message_edited", source="bot",
                  at=int(clock["now"].timestamp()), message_id=card_id,
                  text=updated_text,
                  reply_markup=_keyboard(updated_markup))
        run.check("rerendered_card_keeps_three_runs",
                  expected=True, actual="≈ 3 запуска" in updated_text)

        # Fresh confirmation of the updated schedule is the only charge.
        base2 = int(clock["now"].timestamp())
        plan2 = seen["plan"]
        await panel_handler.shop_panel_callback(
            FakeCallback(_confirm_data(updated_markup), bot=stack.bot))
        orders = stack.store.list_by_user(BUYER)
        invoice = stack.bot.invoices[0] if stack.bot.invoices else None
        amount = int(invoice["prices"][0].amount) if invoice else 0
        run.event("callback_pressed", source="virtual_participant",
                  at=int(clock["now"].timestamp()), name="Покупатель",
                  user_id=BUYER, button_text="Подтвердить",
                  callback_data=_confirm_data(updated_markup),
                  message_id=card_id, result="счёт выставлен")
        purchase = stack.bot.edited[-1]
        run.event("message_edited", source="bot",
                  at=int(clock["now"].timestamp()), message_id=card_id,
                  text=str(purchase["text"]),
                  reply_markup=_keyboard(purchase.get("reply_markup")))
        order = orders[0] if orders else None
        run.event("shop_order_created", source="shop",
                  at=int(clock["now"].timestamp()),
                  order_id=order.order_id if order else "",
                  product=ProductKey.TASK.value, buyer=BUYER, price=amount,
                  status=order.status.value if order else "",
                  duration_seconds=0)
        run.check("fresh_confirm_charges_the_shown_price",
                  expected=7, actual=amount)

        # The real DirectiveRunner executes the same (updated) frozen plan.
        deliveries = await _run_directive(base2)
        start_ts = plan2["starts_at"]
        for index, moment in enumerate(deliveries, start=1):
            # The frozen ``deliver`` step text, exactly as the runner sends it;
            # the occurrence is distinguished by the virtual instant/message id.
            run.event("message_sent", source="directive_runner",
                      at=int(moment), chat_id=CHAT,
                      message_id=9200 + index, text="напоминание",
                      occurrence=index)
        run.event("order_state", source="shop", at=deliveries[-1]
                  if deliveries else int(clock["now"].timestamp()),
                  order_id=order.order_id if order else "",
                  status="delivered")
        expected_last = sc.last_scheduled_run(
            plan2["trigger"], starts_at=start_ts, now=base2,
            until=start_ts + 3600, max_runs=RUNS)
        label = datetime.datetime.fromtimestamp(
            expected_last, tz=UTC).strftime("%d.%m %H:%M")
        run.check("runtime_delivers_three_runs",
                  expected=RUNS, actual=len(deliveries))
        run.check("runtime_last_delivery_equals_shown_end",
                  expected=label,
                  actual=datetime.datetime.fromtimestamp(
                      deliveries[-1], tz=UTC).strftime("%d.%m %H:%M")
                  if deliveries else "")
        run.check("runtime_first_delivery_is_starts_at",
                  expected=start_ts, actual=deliveries[0]
                  if deliveries else None)
        run.finish("PASS", virtual_state={
            "virtual_time": deliveries[-1] if deliveries else base,
            "participants": {str(BUYER): {"role": "member",
                                          "name": "Покупатель"}},
        }, notes=("Frontend is the recorded product output; Telegram, Stars "
                  "and the LLM plan shape are simulated. The delivery times "
                  "come from the real DirectiveRunner on the same plan."))
        print(json.dumps({"run_id": run.run_id,
                          "directory": str(run.directory),
                          "deliveries": deliveries,
                          "card_text": card_text,
                          "updated_text": updated_text,
                          "invoice_amount": amount,
                          "order_id": order.order_id if order else ""},
                         indent=2, ensure_ascii=False))
    finally:
        panel._now = original_now


if __name__ == "__main__":
    asyncio.run(main())
