"""Rendered Telegram view for SHOP-TASK-SHORTFALL-R11.

The product surfaces touched by the fix are two backend-produced Telegram
texts: the buyer failure notice and the "Мои покупки" status line. Both are
rendered through the project's existing virtual-chat renderer at a narrow
(320 px) and a wide (1280 px) viewport, with the text produced by the real
functions and a real failed order from the R11 execution path (not a mockup).

The script also fails loudly on horizontal overflow, so the screenshots are a
layout check, not only a picture.
"""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from services import managed_directives as md
from services.shop_panel import purchases_text, task_failure_notice_text
from tests.support.grant_clock import grant_clock
from tests.test_shop_personality_task_effects import NOW
from tests.test_shop_task_run_shortfall_r11 import (
    BASE,
    FIRST,
    LAST,
    _materialize,
    _paid_stack,
    _promise_plan,
    _runner,
    RecordingExecutor,
)
from tools.virtual_sim_viewer.render import _STYLE, render_item

HERE = Path(__file__).resolve().parent
BUYER_TEXT = "Бот, напоминай мне каждые 2 минуты, пока не пройдёт 6 минут"


async def _real_texts() -> list[tuple[str, str]]:
    """Run the R11 path and return the actual product texts."""
    with tempfile.TemporaryDirectory(prefix="r11-render-") as raw:
        stack = await _paid_stack(Path(raw))
        try:
            order, directive = await _materialize(
                stack, plan=_promise_plan(explicit_start=True,
                                          max_runs=False),
                creation_ts=BASE)
            executor = RecordingExecutor()
            worker, runner = await _runner(stack, executor)
            try:
                await runner.run_due(now=FIRST + 121)   # first slot skipped
                await runner.run_due(now=LAST)          # one real send
            finally:
                worker.close()
            final = await md.get_directive(stack.db, directive.directive_id)
            print(f"render: directive state={final.state} "
                  f"completed={md.completed_run_count(final)} "
                  f"promised={md.promised_run_count(final)} "
                  f"sends={len(executor.calls)}")
            live = stack.store.get(order.order_id)
            texts = [
                ("Мои покупки (фактический заказ)", purchases_text([live])),
                ("Уведомление о неполном выполнении (оплачено, ручная сверка)",
                 task_failure_notice_text(paid=True, attention=True,
                                          partial=True)),
                ("Уведомление о невыполнении (бесплатно)",
                 task_failure_notice_text(paid=False, attention=False)),
                ("Уведомление о невыполнении (возврат оформляется)",
                 task_failure_notice_text(paid=True, attention=False)),
            ]
            return texts
        finally:
            await stack.aclose()


def _page_html(texts: list[tuple[str, str]]) -> str:
    items = [render_item(dict(seq=1, category="incoming", author="Покупатель",
                              text=BUYER_TEXT), {})]
    for seq, (label, text) in enumerate(texts, start=2):
        items.append(render_item(dict(seq=seq, category="bot",
                                      type="message_sent",
                                      message_id=f"m{seq}", text=text), {}))
    return ('<meta charset=utf-8><style>' + _STYLE +
            '</style><div class="wrap">' + "".join(items) + "</div>")


def main() -> None:
    with grant_clock(NOW):
        texts = asyncio.run(_real_texts())
    for label, text in texts:
        print(f"render: {label}:\n{text}\n")
    html = _page_html(texts)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path="/usr/bin/chromium")
        try:
            for width in (320, 1280):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.set_content(html)
                overflow = page.evaluate(
                    'Array.from(document.querySelectorAll("div,span"))'
                    '.filter(x=>x.clientWidth && x.scrollWidth>x.clientWidth+1)'
                    '.map(x=>x.className)')
                scroll = page.evaluate(
                    'document.documentElement.scrollWidth')
                path = HERE / f"notice-{width}.png"
                page.screenshot(path=str(path), full_page=True)
                page.close()
                print(f"render: width={width} scrollWidth={scroll} "
                      f"viewport={width} overflow={overflow}")
                assert not overflow, f"horizontal overflow at {width}: {overflow}"
                assert scroll <= width, f"page wider than {width}: {scroll}"
        finally:
            browser.close()


if __name__ == "__main__":
    main()
