"""Playwright rendered check for the r12 task-schedule visual (F4).

Drives the existing read-only virtual simulator viewer on loopback and records
what the page actually shows at desktop/mobile widths, including horizontal
overflow.  No product code, no test code, no run journal is modified.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8761"
HERE = Path(__file__).resolve().parent
SCREENS = HERE / "screens"
RUN = sorted((HERE / "runs").glob("vtsim-*"), key=lambda p: p.stat().st_mtime)[-1].name

facts: dict = {"base": BASE, "run": RUN, "checks": {}, "screens": [],
               "console_errors": []}


def shot(page, name: str) -> None:
    path = SCREENS / name
    page.screenshot(path=str(path), full_page=False)
    facts["screens"].append(str(path.relative_to(HERE)))


def overflow(page) -> dict:
    return page.evaluate(
        "() => ({scrollWidth: document.documentElement.scrollWidth,"
        " clientWidth: document.documentElement.clientWidth,"
        " innerWidth: window.innerWidth,"
        " bodyScrollWidth: document.body.scrollWidth})")


def text(page) -> str:
    return page.locator("body").inner_text()


def main() -> None:
    SCREENS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for label, width, height in (
                    ("desktop-1280", 1280, 900),
                    ("desktop-1024", 1024, 800),
                    ("mobile-390", 390, 844),
                    ("mobile-320", 320, 720)):
                page = browser.new_page(
                    viewport={"width": width, "height": height})
                page.on("console", lambda msg: facts["console_errors"].append(
                    msg.text) if msg.type == "error" else None)
                page.goto(f"{BASE}/runs/{RUN}/", wait_until="load")
                page.wait_for_selector("#transcript .item", timeout=15000)
                body = text(page)
                delivery_count = page.evaluate(
                    "() => [...document.querySelectorAll('#transcript .item')]"
                    ".filter(e => e.innerText.trim().endsWith('напоминание')).length")
                facts["checks"][label] = {
                    "simulation_marker": "СИМУЛЯЦИЯ" in body,
                    "not_real_telegram": "не реальный Telegram" in body,
                    "scale_three": "≈ 3 запуска" in body,
                    "runs_three": "3 раза" in body,
                    "actual_end": "последний запуск" in body,
                    "stale_confirm_no_charge": "Звёзды не списаны" in body,
                    "invoice_seven": "7 ⭐" in body,
                    "three_deliveries": delivery_count == 3,
                    "verdict_pass": "Пройдено" in body,
                    "checks_ok": body.count("✓") >= 9,
                    "overflow": overflow(page),
                    "overflow_x_free": overflow(page)["scrollWidth"]
                    <= overflow(page)["clientWidth"],
                }
                shot(page, f"run-{label}.png")
                # Keyboard buttons must be reachable without horizontal scroll.
                if width <= 390:
                    page.evaluate(
                        "() => { const k = document.querySelector('.kbd');"
                        " if (k) k.scrollIntoView({block:'center'}); }")
                    shot(page, f"run-{label}-keyboard.png")
                page.close()

            index = browser.new_page(viewport={"width": 1280, "height": 900})
            index.goto(f"{BASE}/", wait_until="load")
            facts["checks"]["index"] = {
                "run_listed": "shop task schedule preview" in text(index).lower(),
                "overflow_x_free": overflow(index)["scrollWidth"]
                <= overflow(index)["clientWidth"],
            }
            shot(index, "index-1280.png")
            index.close()
        finally:
            browser.close()
    (HERE / "playwright-facts.json").write_text(
        json.dumps(facts, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    print(json.dumps(facts, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
