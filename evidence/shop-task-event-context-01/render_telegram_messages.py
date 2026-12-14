#!/usr/bin/env python3
"""Render the captured event message and delivered result at 360/1024 px.

The HTML is a deterministic Telegram-style presentation of the ACTUAL text
produced by the candidate's product path (captured in deterministic-run.json).
It is explicitly labelled as a deterministic fixture; no rendering is claimed
to be the official Telegram client.
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def build_html(run_data: dict) -> str:
    event = run_data["event_message"]
    delivered = run_data["execution"]["delivered"][0]
    event_text = html.escape(event["text"])
    answer_text = html.escape(delivered["text"])
    label = html.escape(run_data.get("label_ru") or
                        "Детерминированная фикстура")
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ответ поручения на сообщение события</title>
<style>
  :root {{
    color-scheme: light;
    --bg: #eef1f5;
    --panel: #ffffff;
    --header: #f7f8fa;
    --line: #dfe3e8;
    --user: #d9fdd3;
    --bot: #ffffff;
    --ink: #1b1f24;
    --muted: #5c6672;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; padding: 0; background: var(--bg); color: var(--ink); }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
      "Helvetica Neue", Arial, sans-serif;
    font-size: 16px;
    line-height: 1.4;
    min-height: 100vh;
    padding: 0;
  }}
  .chat {{
    width: min(720px, 100%);
    margin: 0 auto;
    min-height: 100vh;
    background: var(--panel);
    display: flex;
    flex-direction: column;
  }}
  header {{
    background: var(--header);
    border-bottom: 1px solid var(--line);
    padding: 14px 16px;
  }}
  header h1 {{ margin: 0; font-size: 16px; font-weight: 600; }}
  header p {{ margin: 4px 0 0; font-size: 12px; line-height: 1.35; color: var(--muted); }}
  main {{ flex: 1; padding: 14px 12px 24px; display: flex; flex-direction: column; gap: 10px; }}
  .msg {{ display: flex; flex-direction: column; max-width: 88%; }}
  .msg.user {{ align-self: flex-end; align-items: flex-end; }}
  .msg.bot {{ align-self: flex-start; align-items: flex-start; }}
  .author {{ font-size: 12px; color: var(--muted); margin: 0 4px 3px; }}
  .bubble {{
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 9px 12px;
    font-size: 16px;
    line-height: 1.4;
    overflow-wrap: anywhere;
    word-break: break-word;
    white-space: pre-wrap;
    max-width: 100%;
    box-shadow: 0 1px 0 rgba(16, 24, 40, 0.04);
  }}
  .msg.user .bubble {{ background: var(--user); }}
  .msg.bot .bubble {{ background: var(--bot); }}
  .meta {{ font-size: 11px; color: var(--muted); margin: 4px 4px 0; }}
  @media (max-width: 400px) {{
    header {{ padding: 12px 12px; }}
    main {{ padding: 12px 8px 20px; }}
    .msg {{ max-width: 94%; }}
  }}
</style>
</head>
<body>
  <div class="chat">
    <header>
      <h1>Тестовая</h1>
      <p>{label}</p>
    </header>
    <main>
      <div class="msg user" id="event-msg">
        <div class="author">{html.escape(event.get("author_label") or "Участник")}</div>
        <div class="bubble" id="event-text">{event_text}</div>
      </div>
      <div class="msg bot" id="reply-msg">
        <div class="author">Бот</div>
        <div class="bubble" id="reply-text">{answer_text}</div>
      </div>
    </main>
  </div>
</body>
</html>
"""


def render(input_path: Path, out_dir: Path) -> dict:
    data = json.loads(input_path.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    document = build_html(data)
    results = {"mode": data.get("mode"),
               "not_a_semantic_model_run": True,
               "source_binding": data.get("source_binding"),
               "viewports": {}}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True, executable_path="/usr/bin/chromium",
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            for width, height in ((360, 720), (1024, 720)):
                page = browser.new_page(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1)
                page.set_content(document, wait_until="load")
                metrics = page.evaluate(
                    """() => {
                      const root = document.documentElement;
                      const body = document.body;
                      const bubbles = [...document.querySelectorAll('.bubble')];
                      return {
                        viewportWidth: window.innerWidth,
                        viewportHeight: window.innerHeight,
                        innerWidth: window.innerWidth,
                        docScrollWidth: root.scrollWidth,
                        bodyScrollWidth: body.scrollWidth,
                        docScrollHeight: root.scrollHeight,
                        horizontalOverflow: root.scrollWidth > window.innerWidth || body.scrollWidth > window.innerWidth,
                        bubbles: bubbles.map(el => {
                          const r = el.getBoundingClientRect();
                          const s = getComputedStyle(el);
                          return {
                            id: el.id,
                            text: el.textContent,
                            left: r.left, right: r.right,
                            width: r.width, height: r.height,
                            fontSize: parseFloat(s.fontSize),
                            color: s.color,
                            background: s.backgroundColor,
                            overflowX: el.scrollWidth > el.clientWidth + 1,
                            verticallyClipped: el.scrollHeight > el.clientHeight + 1,
                            withinViewport: r.left >= -1 && r.right <= window.innerWidth + 1,
                          };
                        }),
                      };
                    }"""
                )
                event_text = metrics["bubbles"][0]["text"]
                reply_text = metrics["bubbles"][1]["text"]
                checks = {
                    "no_horizontal_overflow": not metrics["horizontalOverflow"],
                    "event_text_exact": event_text == data["event_message"]["text"],
                    "reply_text_exact": reply_text == data["execution"]["delivered"][0]["text"],
                    "bubbles_within_viewport": all(b["withinViewport"] for b in metrics["bubbles"]),
                    "no_bubble_overflow": not any(b["overflowX"] or b["verticallyClipped"]
                                                  for b in metrics["bubbles"]),
                    "readable_font_size": all(b["fontSize"] >= 14 for b in metrics["bubbles"]),
                }
                shot = out_dir / f"telegram-event-reply-{width}.png"
                page.screenshot(path=str(shot), full_page=True)
                html_path = out_dir / f"telegram-event-reply-{width}.html"
                html_path.write_text(document, encoding="utf-8")
                results["viewports"][str(width)] = {
                    "screenshot": shot.name,
                    "html": html_path.name,
                    "metrics": metrics,
                    "checks": checks,
                    "all_ok": all(checks.values()),
                }
                page.close()
        finally:
            browser.close()
    results["all_ok"] = all(v["all_ok"] for v in results["viewports"].values())
    (out_dir / "rendered-checks.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = render(Path(args.input).resolve(), Path(args.out).resolve())
    print(json.dumps({
        "all_ok": result["all_ok"],
        "viewports": {k: {"all_ok": v["all_ok"], "checks": v["checks"],
                          "screenshot": v["screenshot"]}
                      for k, v in result["viewports"].items()},
    }, ensure_ascii=False, indent=2))
    return 0 if result["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
