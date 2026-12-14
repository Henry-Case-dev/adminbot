"""Render the SHOP-AGENTIC-EXECUTION-01 F1/F2 preview and notice surfaces.

Runs inside the candidate worktree.  The previews are the real
``services.shop_panel.preview_view`` output (paid and free task, exact
three-run plan), the partial notice is produced by a real paid order that ran
only part of its promised grid, and the purchase/status lines use the real
panel helpers.  Rendering goes through the project's existing virtual-chat
renderer at 320 and 1280 px, and the script records overflow and text facts.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
import sys

sys.path.insert(0, str(ROOT))

from services import managed_directives as md  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services.shop_catalog import (  # noqa: E402
    PriceState,
    ProductKey,
    ProductScope,
)
from services.shop_orders import FinancialState, OrderStatus  # noqa: E402
from services.shop_panel_store import PanelSession  # noqa: E402
from tests.support.grant_clock import grant_clock  # noqa: E402
from tests.test_shop_personality_task_effects import NOW  # noqa: E402
from tests.test_shop_task_run_shortfall_r11 import (  # noqa: E402
    PERIOD,
    RUNS,
    RecordingExecutor,
    _materialize,
    _paid_stack,
    _promise_plan,
    _runner,
)
from tools.virtual_sim_viewer.render import _STYLE, render_item  # noqa: E402

BASE = int(NOW.timestamp())
FIRST = BASE + PERIOD
LAST = BASE + 3 * PERIOD
BUYER_TEXT = "Бот, напоминай мне каждые 2 минуты, 3 раза"


def _offer(*, price_xtr: int | None = 7) -> SimpleNamespace:
    return SimpleNamespace(
        scope=ProductScope.CHAT, duration_seconds=0, price_xtr=price_xtr,
        price_state=PriceState.CONFIGURED, authorization_options=(),
        indefinite=False, tier=None, conflict=None,
        effective=SimpleNamespace(revision="r1"))


def _session() -> PanelSession:
    return PanelSession(
        token="evidence-preview", chat_id=-1005778012842, user_id=7001,
        product_key=ProductKey.TASK, duration_seconds=0, stage="preview",
        description=BUYER_TEXT)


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


def _item(seq: int, **kwargs) -> str:
    return render_item(dict(seq=seq, **kwargs), {})


async def _partial_scenario() -> dict:
    with tempfile.TemporaryDirectory(prefix="shop-fix-evidence-") as raw:
        stack = await _paid_stack(Path(raw))
        try:
            order, directive = await _materialize(
                stack, plan=_promise_plan(explicit_start=True,
                                          max_runs=True),
                creation_ts=BASE)
            executor = RecordingExecutor()
            worker, runner = await _runner(stack, executor)
            try:
                await runner.run_due(now=FIRST)
                await runner.run_due(now=LAST)
                final = await md.get_directive(
                    stack.db, directive.directive_id)
                failed = stack.store.get(order.order_id)
                notice = panel.task_failure_notice_text(
                    paid=True, attention=True, partial=True)
                return {
                    "order_id": order.order_id,
                    "promised": md.promised_run_count(final),
                    "completed": md.completed_run_count(final),
                    "sends": len(executor.calls),
                    "directive_state": str(final.state),
                    "order_status": str(failed.status.value),
                    "financial_state": str(failed.financial_state.value),
                    "status_text": panel.status_text(failed),
                    "notice": notice,
                    "purchases_text": panel.purchases_text([failed]),
                    "is_delivered": failed.status is OrderStatus.DELIVERED,
                    "is_refund_attention": (
                        failed.financial_state
                        is FinancialState.REFUND_ATTENTION),
                }
            finally:
                worker.close()
        finally:
            await stack.db.close()
            stack.store.close()


def _page(title: str, sections: str) -> str:
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        f"<title>{title}</title><style>{_STYLE}"
        "section{margin:18px 0}h2{font:600 15px/1.3 system-ui,sans-serif;"
        "margin:0 0 8px}.note{font:13px/1.4 system-ui,sans-serif;color:#555;"
        "margin:0 0 8px}</style></head><body><div class=\"wrap\">"
        f"{sections}</div></body></html>")


def _render(browser, name: str, sections: str, facts: dict) -> None:
    html = _page(name, sections)
    (HERE / f"{name}.html").write_text(html, encoding="utf-8")
    for width in (320, 1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.set_content(html)
        scroll = int(page.evaluate("document.documentElement.scrollWidth"))
        overflow = page.evaluate(
            'Array.from(document.querySelectorAll("div,span,h1,h2,p"))'
            '.filter(x=>x.clientWidth && x.scrollWidth>x.clientWidth+1)'
            '.map(x=>({tag:x.tagName,cls:x.className,'
            'scroll:x.scrollWidth,client:x.clientWidth}))')
        path = HERE / f"{name}-{width}.png"
        page.screenshot(path=str(path), full_page=True)
        page.close()
        facts.setdefault("viewports", {})[f"{name}-{width}"] = {
            "viewport": width,
            "scroll_width": scroll,
            "overflow": overflow,
            "no_horizontal_overflow": scroll <= width and not overflow,
            "screenshot": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        print(f"render: {name} width={width} scrollWidth={scroll} "
              f"overflow={overflow}")


def _git(*args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, text=True).strip()


def main() -> None:
    with grant_clock(NOW):
        partial = asyncio.run(_partial_scenario())

    paid = panel.preview_view(
        _session(), _offer(), task_plan=_exact_plan(),
        now=datetime.fromtimestamp(BASE, tz=timezone.utc))
    free = panel.preview_view(
        _session(), _offer(price_xtr=0), task_plan=_exact_plan(),
        now=datetime.fromtimestamp(BASE, tz=timezone.utc))
    deadline_plan = _promise_plan(explicit_start=False, max_runs=False)
    deadline = panel.preview_view(
        _session(), _offer(), task_plan=deadline_plan,
        now=datetime.fromtimestamp(BASE, tz=timezone.utc))

    paid_items = [
        _item(1, category="incoming", author="Покупатель", text=BUYER_TEXT),
        _item(2, category="bot", type="message_edited",
              message_id="preview-paid", text=paid.text,
              keyboard=_keyboard(paid)),
    ]
    free_items = [
        _item(3, category="incoming", author="Покупатель", text=BUYER_TEXT),
        _item(4, category="bot", type="message_edited",
              message_id="preview-free", text=free.text,
              keyboard=_keyboard(free)),
    ]
    deadline_items = [
        _item(9, category="incoming", author="Покупатель", text=BUYER_TEXT),
        _item(10, category="bot", type="message_edited",
              message_id="preview-deadline", text=deadline.text,
              keyboard=_keyboard(deadline)),
    ]
    notice_items = [
        _item(5, category="incoming", author="Покупатель", text=BUYER_TEXT),
        _item(6, category="bot", type="message_sent",
              message_id="partial-notice", text=partial["notice"]),
        _item(7, category="bot", type="message_sent",
              message_id="partial-status", text=partial["status_text"]),
        _item(8, category="bot", type="message_sent",
              message_id="partial-purchases",
              text=partial["purchases_text"]),
    ]

    facts = {
        "candidate_head": _git("rev-parse", "HEAD"),
        "candidate_tree": _git("rev-parse", "HEAD^{tree}"),
        "dirty": bool(_git("status", "--porcelain")),
        "paid_preview": paid.text,
        "paid_keyboard": _keyboard(paid),
        "free_preview": free.text,
        "free_keyboard": _keyboard(free),
        "deadline_preview": deadline.text,
        "deadline_keyboard": _keyboard(deadline),
        "deadline_plan": deadline_plan,
        "partial": partial,
        "copy_checks": {
            "paid_has_charge_at_confirmation": (
                "Звёзды спишутся при оплате счёта" in paid.text),
            "paid_has_prepayment_cancel": (
                "отмените оформление до неё" in paid.text),
            "paid_has_support_after_partial": (
                "/paysupport" in paid.text and "Оплату проверим" in paid.text),
            "paid_has_no_blanket_no_charge_promise": (
                "При ошибке или отмене" not in paid.text
                and "не списываются" not in paid.text),
            "paid_has_three_runs": "3 раза" in paid.text,
            "paid_has_three_run_estimate": "≈ 3 запуска" in paid.text,
            "paid_has_last_run": "последний запуск по расписанию" in paid.text,
            "free_has_no_stars": not any(
                word in free.text.lower()
                for word in ("оплат", "звёзд", "списыва", "/paysupport",
                             "возврат")),
            "deadline_term_has_no_exact_count": (
                "Срок: каждые 2 минуты, 3 раза" not in deadline.text
                and "Срок: каждые 2 минуты, до " in deadline.text),
            "deadline_estimate_is_approximate": (
                ("≈ 3 запуска" not in deadline.text)
                or "точное число зависит от момента запуска" in deadline.text),
            "partial_notice_truthful": (
                "выполнено не полностью" in partial["notice"]
                and "оплата проверяется" in partial["notice"]
                and "/paysupport" in partial["notice"]
                and "звёзды не списаны" not in partial["notice"]),
            "partial_order_not_delivered": not partial["is_delivered"],
            "partial_refund_attention": partial["is_refund_attention"],
            "partial_completed_below_promised": (
                partial["completed"] < partial["promised"]),
        },
    }

    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM",
                                           "/usr/bin/chromium"))
        try:
            _render(browser, "preview-paid",
                    "<section><h2>Платное поручение: карточка "
                    "подтверждения</h2>"
                    '<p class="note">Реальный preview_view; клавиатура '
                    "показана как в Telegram.</p><div class=\"chat-card\">"
                    + "".join(paid_items) + "</div></section>", facts)
            _render(browser, "preview-free",
                    "<section><h2>Бесплатное поручение: карточка "
                    "подтверждения</h2>"
                    '<p class="note">Реальный preview_view; оплата и '
                    "звёзды не упоминаются.</p><div class=\"chat-card\">"
                    + "".join(free_items) + "</div></section>", facts)
            _render(browser, "preview-deadline",
                    "<section><h2>Поручение со сроком: карточка "
                    "подтверждения</h2>"
                    '<p class="note">Реальный preview_view; срок назван '
                    "пользователем, число запусков приблизительное и "
                    "зависит от момента оплаты.</p><div class=\"chat-card\">"
                    + "".join(deadline_items) + "</div></section>", facts)
            _render(browser, "partial-notice",
                    "<section><h2>Оплаченное поручение выполнено не "
                    f"полностью ({partial['completed']} из "
                    f"{partial['promised']} запусков)</h2>"
                    '<p class="note">Реальный заказ: failed/refund_attention.'
                    '...</p><div class="chat-card">'
                    + "".join(notice_items) + "</div></section>", facts)
        finally:
            browser.close()

    (HERE / "rendered.json").write_text(
        json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print("render: facts written; missing checks:",
          [key for key, ok in facts["copy_checks"].items() if not ok])


if __name__ == "__main__":
    main()
