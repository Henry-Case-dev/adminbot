#!/usr/bin/env python3
"""Capture real candidate card texts and render them locally (non-official UI).

This is a deterministic visual fixture for the group checkout continuation
states.  It runs the real Dispatcher/panel/Direct wiring with a fixed model
boundary, captures the exact rendered text and inline-keyboard labels, and
renders a clearly labelled local Telegram-style transcript with Playwright at
360x1024 and 1024x768.  It is NOT the official Telegram client and NOT a
real-model run.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import shutil
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import tests.test_shop_natural_personality_group_2026_12_15 as t

OUT_DIR = Path(__file__).resolve().parent
DESCRIPTION = (
    "Ты жизнерадостная молодая учительница музыки: говори легко, "
    "шути, мягко подкалывай собеседников и проявляй инициативу в разговоре.")


def _plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", str(text or ""))).strip()


def _card_state(stack, needle: str) -> dict:
    entries = t._recent_cards(stack)
    for item in reversed(entries):
        if needle in item.get("text", ""):
            return item
    raise AssertionError(f"card not found: {needle}")


async def capture() -> list[dict]:
    states: list[dict] = []

    async def fresh(tmp: Path, llm):
        from handlers import direct_chat as direct_module
        from handlers import shop_panel as panel_handler
        from handlers import shop_votes as shop_votes_handler
        from services import shop_panel as panel
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        direct_module.setup_direct_chat(None, None, None)
        stack = await t._stack(tmp)
        t._wire_direct(stack, llm)
        return stack

    tmp = Path(tempfile.mkdtemp(prefix="shop-visual-", dir="/tmp"))
    try:
        # 1) Prompt state
        stack = await fresh(tmp / "prompt", t._FakeL1(t._personality_continue(DESCRIPTION)))
        try:
            session, _panel = await t._open_shop_personality(stack)
            prompt_card = _card_state(stack, "каким я должен стать")
            prompt_text = _plain(prompt_card["text"])
            prompt_buttons = [
                str(getattr(b, "text", ""))
                for row in getattr(prompt_card.get("reply_markup"),
                                   "inline_keyboard", ()) or ()
                for b in row
            ]
            states.append({
                "id": "prompt-waiting",
                "title": "Групповой чат: бот ждёт описание личности",
                "messages": [
                    {"author": "Олег", "side": "user",
                     "text": "Всем привет, что нового?"},
                    {"author": "Бот", "side": "bot",
                     "text": prompt_text, "buttons": prompt_buttons},
                ],
            })
        finally:
            await stack.close()

        # 2) Plain description -> content confirmation
        stack = await fresh(tmp / "confirm", t._FakeL1(t._personality_continue(DESCRIPTION)))
        try:
            session, _panel = await t._open_shop_personality(stack)
            await stack.feed(message=t._message(DESCRIPTION, t.BUYER, 200))
            confirm_card = _card_state(stack, "Меняем личность на эту?")
            confirm_text = _plain(confirm_card["text"])
            confirm_buttons = [
                str(getattr(b, "text", ""))
                for row in getattr(confirm_card.get("reply_markup"),
                                   "inline_keyboard", ()) or ()
                for b in row
            ]
            fresh_session = t.panel_handler._sessions.by_token_any(session.token)
            assert fresh_session is not None
            assert fresh_session.stage == "awaiting_content_confirm"
            states.append({
                "id": "content-confirm",
                "title": "Групповой чат: обычное сообщение продолжило оформление",
                "messages": [
                    {"author": "Олег", "side": "user",
                     "text": "Всем привет, что нового?"},
                    {"author": "Владелец", "side": "user",
                     "text": DESCRIPTION},
                    {"author": "Бот", "side": "bot",
                     "text": confirm_text, "buttons": confirm_buttons},
                ],
            })
        finally:
            await stack.close()

        # 3) Unrelated buyer text stays an ordinary Writer reply
        stack = await fresh(
            tmp / "unrelated",
            t._FakeL1(t._ordinary_reply(), text="Норм, сам как?"))
        try:
            session, _panel = await t._open_shop_personality(stack)
            await stack.feed(message=t._message("как сам вообще?", t.BUYER, 301))
            prompt_card = _card_state(stack, "каким я должен стать")
            prompt_text = _plain(prompt_card["text"])
            prompt_buttons = [
                str(getattr(b, "text", ""))
                for row in getattr(prompt_card.get("reply_markup"),
                                   "inline_keyboard", ()) or ()
                for b in row
            ]
            assert any("Норм, сам как?" in str(m.get("text") or "")
                       for m in stack.session.messages)
            states.append({
                "id": "unrelated-reply",
                "title": "Групповой чат: посторонняя реплика получила обычный ответ",
                "messages": [
                    {"author": "Бот", "side": "bot",
                     "text": prompt_text, "buttons": prompt_buttons},
                    {"author": "Владелец", "side": "user",
                     "text": "как сам вообще?"},
                    {"author": "Бот", "side": "bot",
                     "text": "Норм, сам как?"},
                ],
            })
        finally:
            await stack.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return states


def build_html(state: dict) -> str:
    rows = []
    for msg in state["messages"]:
        buttons = msg.get("buttons") or []
        btns = ""
        if buttons:
            btns = '<div class="keyboard">' + "".join(
                f'<span class="kbtn">{html.escape(str(label))}</span>'
                for label in buttons) + "</div>"
        rows.append(f'''
      <div class="msg {msg["side"]}">
        <div class="author">{html.escape(msg["author"])}</div>
        <div class="bubble">{html.escape(msg["text"])}{btns}</div>
      </div>''')
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(state["title"])}</title>
<style>
  :root {{
    color-scheme: light;
    --bg: #eef1f5; --panel: #ffffff; --header: #f7f8fa; --line: #dfe3e8;
    --user: #d9fdd3; --bot: #ffffff; --ink: #1b1f24; --muted: #5c6672;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; padding: 0; background: var(--bg); color: var(--ink); }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
    "Helvetica Neue", Arial, sans-serif; font-size: 16px; line-height: 1.4; }}
  .chat {{ width: min(720px, 100%); margin: 0 auto; min-height: 100vh;
    background: var(--panel); display: flex; flex-direction: column; }}
  header {{ background: var(--header); border-bottom: 1px solid var(--line);
    padding: 14px 16px; }}
  header h1 {{ margin: 0; font-size: 16px; font-weight: 600; }}
  header p {{ margin: 4px 0 0; font-size: 12px; line-height: 1.35;
    color: var(--muted); }}
  main {{ flex: 1; padding: 14px 12px 24px; display: flex;
    flex-direction: column; gap: 10px; }}
  .msg {{ display: flex; flex-direction: column; max-width: 90%; }}
  .msg.user {{ align-self: flex-end; align-items: flex-end; }}
  .msg.bot {{ align-self: flex-start; align-items: flex-start; }}
  .author {{ font-size: 12px; color: var(--muted); margin: 0 4px 3px; }}
  .bubble {{ border: 1px solid var(--line); border-radius: 14px;
    padding: 9px 12px; font-size: 15px; line-height: 1.4;
    overflow-wrap: anywhere; word-break: break-word; white-space: pre-wrap;
    max-width: 100%; box-shadow: 0 1px 0 rgba(16,24,40,0.04); }}
  .msg.user .bubble {{ background: var(--user); }}
  .msg.bot .bubble {{ background: var(--bot); }}
  .keyboard {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
  .kbtn {{ display: inline-block; border: 1px solid #c9d2dc;
    background: #f8fafc; border-radius: 8px; padding: 5px 9px;
    font-size: 14px; line-height: 1.25; color: var(--ink); }}
  @media (max-width: 400px) {{
    header {{ padding: 12px; }}
    main {{ padding: 12px 8px 20px; }}
    .msg {{ max-width: 96%; }}
  }}
</style>
</head>
<body>
  <div class="chat">
    <header>
      <h1>Тестовая</h1>
      <p>Локальный рендер · не официальный клиент Telegram · детерминированная фикстура (реальные тексты и кнопки кандидата)</p>
      <p>{html.escape(state["title"])}</p>
    </header>
    <main>{"".join(rows)}
    </main>
  </div>
</body>
</html>
"""


def render(states: list[dict]) -> dict:
    results = {"not_official_telegram": True, "mode": "deterministic-fixture",
               "states": {}}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True, executable_path="/usr/bin/chromium",
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            for state in states:
                sid = state["id"]
                document = build_html(state)
                html_path = OUT_DIR / f"{sid}.html"
                html_path.write_text(document, encoding="utf-8")
                state_result = {"html": html_path.name, "viewports": {}}
                for width, height in ((360, 1024), (1024, 768)):
                    page = browser.new_page(
                        viewport={"width": width, "height": height},
                        device_scale_factor=1)
                    page.set_content(document, wait_until="load")
                    metrics = page.evaluate(
                        """() => {
                          const root = document.documentElement;
                          const body = document.body;
                          const bubbles = [...document.querySelectorAll('.bubble')];
                          const kbtns = [...document.querySelectorAll('.kbtn')];
                          return {
                            viewportWidth: window.innerWidth,
                            docScrollWidth: root.scrollWidth,
                            bodyScrollWidth: body.scrollWidth,
                            horizontalOverflow: root.scrollWidth > window.innerWidth || body.scrollWidth > window.innerWidth,
                            innerText: document.body.innerText,
                            bubbles: bubbles.map(el => {
                              const r = el.getBoundingClientRect();
                              const s = getComputedStyle(el);
                              return {
                                text: el.textContent,
                                left: r.left, right: r.right, width: r.width,
                                fontSize: parseFloat(s.fontSize),
                                overflowX: el.scrollWidth > el.clientWidth + 1,
                                withinViewport: r.left >= -1 && r.right <= window.innerWidth + 1,
                              };
                            }),
                            buttons: kbtns.map(el => {
                              const r = el.getBoundingClientRect();
                              return {text: el.textContent, left: r.left, right: r.right,
                                      withinViewport: r.left >= -1 && r.right <= window.innerWidth + 1};
                            }),
                          };
                        }"""
                    )
                    actual_buttons = [b["text"] for b in metrics["buttons"]]
                    expected_buttons = [
                        str(label) for msg in state["messages"]
                        for label in (msg.get("buttons") or ())
                    ]
                    checks = {
                        "no_horizontal_overflow": not metrics["horizontalOverflow"],
                        "bubbles_within_viewport": all(
                            b["withinViewport"] for b in metrics["bubbles"]),
                        "no_bubble_overflow": not any(
                            b["overflowX"] for b in metrics["bubbles"]),
                        "buttons_within_viewport": all(
                            b["withinViewport"] for b in metrics["buttons"]),
                        "buttons_exact": actual_buttons == expected_buttons,
                        "readable_font_size": all(
                            b["fontSize"] >= 14 for b in metrics["bubbles"]),
                        "no_internal_tokens": not any(
                            token in metrics["innerText"]
                            for token in ("sp:", "token=", "callback_data")),
                        "messages_exact": all(
                            html.unescape(re.sub(r"<[^>]+>", "", msg["text"]).strip())
                            in metrics["innerText"]
                            for msg in state["messages"]),
                    }
                    shot = OUT_DIR / f"{sid}-{width}.png"
                    page.screenshot(path=str(shot), full_page=True)
                    state_result["viewports"][str(width)] = {
                        "screenshot": shot.name,
                        "checks": checks,
                        "all_ok": all(checks.values()),
                    }
                    page.close()
                results["states"][sid] = state_result
        finally:
            browser.close()
    results["all_ok"] = all(
        v["all_ok"] for s in results["states"].values()
        for v in s["viewports"].values())
    (OUT_DIR / "rendered-checks.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return results


def main() -> int:
    states = asyncio.run(capture())
    (OUT_DIR / "captured-states.json").write_text(
        json.dumps(states, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    result = render(states)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
