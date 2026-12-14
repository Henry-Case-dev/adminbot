#!/usr/bin/env python3
"""J1 preview on the exact 255a8d14 candidate with the real product L1.

A buyer opens /shop, starts a task draft, and answers the bot's description
request with one ordinary natural message (no reply, no callback, no
mention).  The real Direct Chat L1 must choose ``relation=continue``, the real
task-plan compiler must freeze the three-run plan, and the real panel renders
the paid-task preview.  The free and deadline preview surfaces are produced by
the same candidate ``services.shop_panel.preview_view`` (the exact function the
live panel calls) so their copy is captured on this candidate as well.

Run through run_with_env.py on the authorized host.  Product code is never
modified.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common as C  # noqa: E402

PERIOD = 120
RUNS = 3

TEXT_TASK = (
    "Бот, дай поручение: через две минуты напомни «Проверь заявки», "
    "повторяй каждые две минуты до шестой минуты включительно — всего три раза."
)
PAID_NEEDLES = (
    "Оплата звёздами Telegram",
    "Звёзды спишутся при оплате счёта",
    "/paysupport",
)
PAID_FORBIDDEN = ("При ошибке или отмене", "не списываются")


async def _plan_compiler(llm, stack, call_sink):
    """Real product plan compiler with the scenario's controlled clock."""
    from services.shop_task_plan import (
        PlanClarificationRequired,
        TaskPlanUnavailable,
        compile_plan_outcome,
    )

    async def compile_(*, order, text: str):
        outcome = await compile_plan_outcome(
            llm=llm, order=order, text=text, tools=None,
            now=int(stack.clock["now"]), timezone="UTC", roster=None)
        call_sink.append({
            "text": text,
            "reason": outcome.reason,
            "attempts": outcome.attempts,
            "repaired": outcome.repaired,
            "plan": C.json_safe(outcome.plan),
            "clarification": (
                {"parameter": outcome.clarification.parameter,
                 "question": outcome.clarification.question}
                if outcome.clarification is not None else None),
        })
        if outcome.clarification is not None:
            raise PlanClarificationRequired(outcome.clarification)
        if outcome.plan is None:
            raise TaskPlanUnavailable(outcome.reason)
        return outcome.plan

    return compile_


def _plan_counts(plan: dict) -> tuple[int, list[int]]:
    from services import schedule_calendar
    trigger = dict(plan.get("trigger") or {})
    limits = dict(plan.get("limits") or {})
    starts = plan.get("starts_at")
    now = int(plan.get("_now") or 0)
    window = schedule_calendar.scheduled_run_window(
        trigger, starts_at=starts, now=now,
        until=trigger.get("until"), max_runs=limits.get("max_runs"))
    first = window.get("first")
    last = window.get("last")
    count = int(window.get("count") or 0)
    every = int(trigger.get("every") or 0)
    slots = []
    if first is not None and count and every:
        slots = [int(first) + i * every for i in range(count)]
        if last is not None:
            slots = [slot for slot in slots if slot <= int(last)]
    return count, slots


def _offer(*, price_xtr: int) -> SimpleNamespace:
    from services.shop_catalog import PriceState, ProductScope
    return SimpleNamespace(
        scope=ProductScope.CHAT, duration_seconds=0, price_xtr=price_xtr,
        price_state=PriceState.CONFIGURED, authorization_options=(),
        indefinite=False, tier=None, conflict=None,
        effective=SimpleNamespace(revision="r1"))


def _panel_session(text: str):
    from services.shop_catalog import ProductKey
    from services.shop_panel_store import PanelSession
    return PanelSession(
        token="evidence-255a-preview",
        chat_id=C.CHAT, user_id=C.BUYER,
        product_key=ProductKey.TASK, duration_seconds=0,
        stage="preview", description=text)


def _keyboard(view) -> list[list[dict[str, str]]]:
    rows = []
    for row in view.rows:
        cells = []
        for button in row:
            cell = {"text": button.text}
            if button.data:
                cell["data"] = button.data
            if button.url:
                cell["url"] = button.url
            cells.append(cell)
        if cells:
            rows.append(cells)
    return rows


def _deadline_plan(base_ts: int) -> dict:
    return {
        "steps": [{"action": "deliver", "text": "Проверь заявки"}],
        "trigger": {"kind": "interval", "every": PERIOD,
                    "until": base_ts + RUNS * PERIOD, "misfire": "skip"},
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--work", required=True)
    args = parser.parse_args()
    evidence = Path(args.evidence).resolve()
    work = Path(args.work).resolve()
    evidence.mkdir(parents=True, exist_ok=True)

    report: dict = {
        "scenario": "J1 preview (paid live L1 + free/deadline product views)",
        "candidate_commit": C.EXPECTED_COMMIT,
        "candidate_tree": C.EXPECTED_TREE,
        "verdict": "FAIL",
        "error": "",
        "checks": [],
        "turns": [],
        "plan_compiles": [],
        "visual_entries": [],
        "model_calls": [],
    }
    stack = None
    try:
        identity = C.guard()
        report["identity"] = identity
        from tests.support.virtual_semantic import (
            build_product_llm, load_product_config_cache, model_identity,
        )
        from tests.support.virtual_telegram_log import start_run

        cache = await load_product_config_cache()
        report["config_cache_loaded"] = bool(cache)
        client = build_product_llm()
        llm = C.RecordingLLM(client)
        report["model"] = model_identity(client)
        base = C.utc_now()
        base_ts = int(base.timestamp())
        report["base_epoch"] = base_ts
        report["base_iso"] = base.isoformat()
        service_plans: list = []
        stack = await C.build_live_stack(
            work, participants=C.participants(), llm=llm, now=base,
            service_plan_sink=service_plans)
        run = start_run(
            scenario="shop-j1-preview-255a",
            seed=255,
            config={"buyer": C.BUYER, "text": TEXT_TASK,
                    "model": report["model"]},
            expected=("plain natural text continues the open task draft; real "
                      "L1 relation=continue; paid preview has truthful copy"),
            version=C.run_metadata({"commit": C.EXPECTED_COMMIT}),
            root=evidence / "runs")
        run.attach_session(stack.session)
        stack.run_log = run
        shift = C.install_time_shift()
        compiler = await _plan_compiler(llm, stack, report["plan_compiles"])
        stack.service.set_task_planner(compiler)
        planner = C.panel_session
        checks = report["checks"]

        # ---- open /shop and start the task draft -------------------------
        await C.send_user(stack, C.BUYER, "/shop", run_log=run)
        home_text = C.last_bot_text(stack)
        C.contains(checks, "j1_shop_window_opened", "Магазин", home_text)
        product = C.find_button(stack, "sp:p:task")
        C.expect(checks, "j1_task_product_button", expected=True,
                 actual=product is not None)
        if product is None:
            raise RuntimeError("no task product button on the /shop window")
        await C.click(stack, C.BUYER, product[1], message_id=product[0],
                      run_log=run)
        start = C.find_button(stack, "sp:start:task")
        C.expect(checks, "j1_task_start_button", expected=True,
                 actual=start is not None)
        if start is None:
            raise RuntimeError("no task start button on the product card")
        await C.click(stack, C.BUYER, start[1], message_id=start[0],
                      run_log=run)
        draft = planner()
        C.expect(checks, "j1_draft_awaiting_description",
                 expected="awaiting_description",
                 actual=getattr(draft, "stage", ""))

        # ---- one ordinary natural message, no reply/mention --------------
        C.advance_direct_clock(shift)
        llm.turn = "draft_preview"
        before = len(llm.calls)
        before_msgs = len(stack.session.messages)
        await C.send_user(stack, C.BUYER, TEXT_TASK, run_log=run)
        plan = C.plan_from_calls(llm.calls, start=before)
        fresh = planner()
        writer = C.writer_calls(llm.calls, start=before)
        report["turns"].append({
            "name": "draft_plain_natural",
            "text": TEXT_TASK,
            "l1_plan": plan,
            "l1_relation": str((plan.get("service_params") or {}).get(
                "relation") or ""),
            "writer_calls": len(writer),
            "stage_after": getattr(fresh, "stage", ""),
            "description": getattr(fresh, "description", ""),
        })
        C.expect(checks, "j1_real_l1_called", expected=True,
                 actual=bool(plan))
        C.expect(checks, "j1_relation_continue", expected="continue",
                 actual=str((plan.get("service_params") or {}).get(
                     "relation") or ""))
        C.expect(checks, "j1_stage_preview", expected="preview",
                 actual=getattr(fresh, "stage", ""))
        C.expect(checks, "j1_description_saved", expected=TEXT_TASK,
                 actual=getattr(fresh, "description", ""))

        from services import shop_panel as panel_mod
        task_plan = dict(panel_mod.session_task_plan(fresh) or {})
        planned = dict(task_plan)
        planned["_now"] = int(stack.clock["now"])
        count, slots = _plan_counts(planned) if task_plan else (0, [])
        report["task_plan"] = C.json_safe(task_plan)
        report["planned_runs"] = count
        report["planned_slots"] = slots
        C.expect(checks, "j1_task_plan_three_runs", expected=3,
                 actual=count)

        card = C.card_snapshot(C.entry_by_message_id(
            stack, int(getattr(fresh, "session_message_id", 0) or 0)))
        report["paid_preview"] = card
        text = str(card.get("text") or "")
        for needle in PAID_NEEDLES:
            C.contains(checks, f"j1_paid_contains:{needle}", needle, text)
        for needle in PAID_FORBIDDEN:
            C.missing(checks, f"j1_paid_not_contains:{needle}", needle, text)
        C.contains(checks, "j1_paid_price", "Стоимость: 50 ⭐", text)
        C.contains(checks, "j1_paid_scale", "Масштаб: ≈ 3 запуска", text)
        C.expect(checks, "j1_no_order_before_confirm", expected=0,
                 actual=len(stack.orders.store.list_by_user(C.BUYER)))
        C.expect(checks, "j1_no_invoice_before_confirm", expected=0,
                 actual=len(stack.session.invoices))
        if card:
            report["visual_entries"].append({
                "name": "paid_preview_live_j1",
                "source": "real L1 + real panel on candidate",
                "kind": "message_edited",
                "message_id": card.get("message_id"),
                "text": card.get("text"),
                "keyboard": card.get("keyboard"),
            })

        # ---- free preview: same candidate preview_view, zero price -------
        free_view = panel_mod.preview_view(
            _panel_session(TEXT_TASK), _offer(price_xtr=0),
            task_plan=task_plan,
            now=datetime.fromtimestamp(base_ts, tz=timezone.utc))
        free_text = free_view.text
        report["free_preview"] = {"text": free_text,
                                  "keyboard": _keyboard(free_view)}
        lowered = free_text.lower()
        C.contains(checks, "j1_free_price", "Стоимость: Бесплатно",
                   free_text)
        for word in ("оплат", "звёзд", "списыва", "/paysupport", "возврат"):
            C.missing(checks, f"j1_free_not_contains:{word}", word, lowered)
        report["visual_entries"].append({
            "name": "free_preview_candidate",
            "source": "candidate services.shop_panel.preview_view (zero price)",
            "kind": "message_edited", "message_id": None,
            "text": free_text, "keyboard": _keyboard(free_view),
        })

        # ---- deadline preview: until-only estimate, no exact claim -------
        deadline_plan = _deadline_plan(base_ts)
        deadline_end = datetime.fromtimestamp(
            base_ts + RUNS * PERIOD, tz=timezone.utc).strftime("%H:%M")
        deadline_view = panel_mod.preview_view(
            _panel_session(
                f"Бот, напоминай каждые 2 минуты до {deadline_end}"),
            _offer(price_xtr=50), task_plan=deadline_plan,
            now=datetime.fromtimestamp(base_ts, tz=timezone.utc))
        deadline_text = deadline_view.text
        report["deadline_plan"] = C.json_safe(deadline_plan)
        report["deadline_preview"] = {"text": deadline_text,
                                      "keyboard": _keyboard(deadline_view)}
        C.contains(checks, "j1_deadline_term", "Срок: каждые 2 минуты, до ",
                   deadline_text)
        C.missing(checks, "j1_deadline_no_exact_three_claim",
                  "Срок: каждые 2 минуты, 3 раза", deadline_text)
        if "Масштаб:" in deadline_text:
            C.contains(checks, "j1_deadline_approx", "≈ ", deadline_text)
            C.contains(checks, "j1_deadline_caveat",
                       "точное число зависит от момента запуска",
                       deadline_text)
        report["visual_entries"].append({
            "name": "deadline_preview_candidate",
            "source": "candidate services.shop_panel.preview_view (until-only)",
            "kind": "message_edited", "message_id": None,
            "text": deadline_text, "keyboard": _keyboard(deadline_view),
        })

        report["model_calls"] = llm.calls
        failed = [item for item in checks if not item["ok"]]
        report["verdict"] = "PASS" if not failed else "FAIL"
        report["failed_checks"] = failed
    except Exception as exc:      # noqa: BLE001 - evidence captures failure
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
    finally:
        if stack is not None:
            await C.close_stack(stack)
        C.dump(evidence / "report.json", report)
        visual = report.get("visual_entries") or []
        C.dump(evidence / "visual_entries_j1.json", visual)
        C.dump(evidence / "model_calls.json", report.get("model_calls") or [])
        print(json.dumps({"verdict": report["verdict"],
                          "error": report["error"],
                          "checks": len(report["checks"]),
                          "failed": len(report.get("failed_checks") or [])},
                         ensure_ascii=False))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
