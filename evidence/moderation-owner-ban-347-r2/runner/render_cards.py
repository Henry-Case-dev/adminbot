#!/usr/bin/env python3
"""Render actual virtual-Telegram card text/buttons captured by the runs.

Local HTML/Chromium render only: this is not an official Telegram client.
No text or button is fabricated; every string comes from the run JSON.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path("/scratch/worktrees/b09e23f3a1543f6e/MODERATION-OWNER-BAN-ACCEPT-01-r2/evidence/moderation-owner-ban-347-r2")
FULL = json.loads((ROOT / "raw" / "full_report.json").read_text(encoding="utf-8"))
FOCUS = json.loads((ROOT / "raw" / "unban_report.json").read_text(encoding="utf-8"))


def safe_telegram_html(text: str) -> str:
    escaped = html.escape(str(text or ""))
    for tag in ("b", "strong", "i", "em", "u", "s", "code", "pre"):
        escaped = re.sub(rf"&lt;{tag}&gt;", f"<{tag}>", escaped)
        escaped = re.sub(rf"&lt;/{tag}&gt;", f"</{tag}>", escaped)
    return escaped.replace("\n", "<br>")


def page_html(item: dict) -> str:
    text = safe_telegram_html(item.get("text") or "")
    buttons = item.get("buttons") or []
    rows = "".join(
        f'<div class="btn">{html.escape(str(b.get("text") or ""))}</div>'
        for b in buttons)
    kind = item.get("kind") or "карточка"
    return f'''<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #0e1621; color: #e9edf2;
         font-family: -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }}
  .wrap {{ padding: 24px; display: flex; justify-content: center; }}
  .chat {{ width: min(100%, 720px); }}
  .meta {{ color: #7f91a4; font-size: 12px; margin-bottom: 14px; }}
  .msg {{ background: #182533; border-radius: 14px; padding: 12px 14px;
          box-shadow: 0 2px 8px rgba(0,0,0,.25); }}
  .author {{ color: #6ab3f3; font-size: 13px; font-weight: 600;
             margin-bottom: 6px; }}
  .text {{ white-space: normal; overflow-wrap: anywhere;
           font-size: 15px; line-height: 1.45; }}
  .text b {{ color: #ffffff; }}
  .keyboard {{ margin-top: 10px; display: grid; gap: 6px; }}
  .btn {{ background: #2b5278; border-radius: 9px; padding: 10px 12px;
          text-align: center; font-size: 14px; line-height: 1.25; }}
</style></head><body><div class="wrap"><div class="chat">
  <div class="meta">Виртуальная тестовая · {html.escape(str(kind))} бота · локальный рендер, не официальный клиент</div>
  <div class="msg"><div class="author">Adminbot</div>
    <div class="text">{text}</div>
    <div class="keyboard">{rows}</div>
  </div>
</div></div></body></html>'''


def find_preview(report, case_id):
    for case in report.get("cases", []):
        for key in ("preview", *case.keys()):
            value = case.get(key)
            if isinstance(value, dict) and value.get("case_id") == case_id:
                return value
    return None


def main() -> None:
    cards = []
    unban_preview = FOCUS.get("unban_preview") or {}
    cards.append({
        "name": "natural-unban-preview",
        "kind": "карточка естественного разбана",
        "text": unban_preview.get("card_text") or "",
        "buttons": unban_preview.get("card_buttons") or [],
    })
    unban_result = ((FOCUS.get("unban_executed") or {}).get(
        "public_result_message") or {})
    cards.append({
        "name": "natural-unban-result",
        "kind": "фактическое сообщение результата разбана",
        "text": unban_result.get("text") or FOCUS.get("unban_result_text") or "",
        "buttons": [],
    })
    finite = find_preview(FULL, "owner_ban_1h")
    if finite:
        cards.append({"name": "finite-ban", "kind": "карточка бана на час",
                      "text": finite.get("card_text") or "",
                      "buttons": finite.get("card_buttons") or []})
    indefinite = find_preview(FULL, "owner_ban_indefinite")
    if indefinite:
        cards.append({"name": "indefinite-ban",
                      "kind": "карточка бессрочного бана",
                      "text": indefinite.get("card_text") or "",
                      "buttons": indefinite.get("card_buttons") or []})
    no_target = None
    for case in FULL.get("cases", []):
        if "negative_no_target" in case:
            no_target = case["negative_no_target"]
            break
    if no_target:
        text = no_target.get("card_text") or ""
        if not text:
            text = " ".join(str(m.get("text") or "")
                            for m in no_target.get("replies", []))
        cards.append({"name": "no-target-question",
                      "kind": "вопрос о цели (нет цели)",
                      "text": text,
                      "buttons": no_target.get("card_buttons") or []})

    async def render() -> None:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                executable_path="/usr/bin/chromium",
                args=["--no-sandbox"])
            outdir = ROOT / "screenshots"
            outdir.mkdir(parents=True, exist_ok=True)
            for card in cards:
                for width, height in ((360, 800), (1024, 900)):
                    page = await browser.new_page(
                        viewport={"width": width, "height": height},
                        device_scale_factor=2)
                    await page.set_content(page_html(card))
                    out = outdir / f"{card['name']}-{width}.png"
                    await page.screenshot(path=str(out), full_page=True)
                    print(out, out.stat().st_size)
                    await page.close()
            await browser.close()

    asyncio.run(render())


if __name__ == "__main__":
    main()
