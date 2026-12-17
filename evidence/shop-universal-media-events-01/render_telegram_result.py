#!/usr/bin/env python3
"""Render the captured event message + photo reply at 360/1024 px.

The HTML is a deterministic local Telegram-style reconstruction of the actual
text/photo bytes captured by the candidate's product path; it is clearly
labelled as not the official Telegram client.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def build_html(run_data: dict, photo_path: Path) -> str:
    event = run_data["event_message"]
    delivered = run_data["execution"]["delivered"][0]
    event_text = html.escape(event["text"])
    caption = html.escape(delivered["caption"])
    reply_to = int(delivered["reply_to_message_id"])
    author = html.escape(event.get("author_label") or "Участник")
    label = html.escape(run_data.get("label_ru") or
                        "Локальная реконструкция")
    image_b64 = base64.b64encode(photo_path.read_bytes()).decode()
    reply_notice = (
        f"В ответ на сообщение #{reply_to} от {author}: {event_text}")
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ответ поручения фотографией на сообщение события</title>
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
  .reply-notice {{
    font-size: 12px;
    color: var(--muted);
    margin: 0 4px 4px;
    overflow-wrap: anywhere;
  }}
  .media-bubble {{ padding: 6px; white-space: normal; }}
  .media-bubble img {{
    display: block;
    width: 100%;
    max-width: 420px;
    height: auto;
    border-radius: 10px;
  }}
  .caption {{ margin-top: 7px; padding: 0 4px 2px; white-space: pre-wrap; }}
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
        <div class="author">{author}</div>
        <div class="bubble" id="event-text">{event_text}</div>
      </div>
      <div class="msg bot" id="reply-msg">
        <div class="author">Бот</div>
        <div class="reply-notice" id="reply-notice">{html.escape(reply_notice)}</div>
        <div class="bubble media-bubble" id="reply-media">
          <img id="reply-photo" alt="Отправленная фотография" src="data:image/png;base64,{image_b64}">
          <div class="caption" id="reply-caption">{caption}</div>
        </div>
      </div>
    </main>
  </div>
</body>
</html>
"""


def render(input_path: Path, out_dir: Path) -> dict:
    data = json.loads(input_path.read_text(encoding="utf-8"))
    photo_path = input_path.parent / "reply-photo.png"
    out_dir.mkdir(parents=True, exist_ok=True)
    document = build_html(data, photo_path)
    results = {
        "mode": data.get("mode"),
        "not_a_semantic_model_run": True,
        "not_official_telegram_client": True,
        "source_binding": data.get("source_binding"),
        "viewports": {},
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True, executable_path="/usr/bin/chromium",
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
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
                      const img = document.getElementById('reply-photo');
                      const ir = img.getBoundingClientRect();
                      return {
                        viewportWidth: window.innerWidth,
                        viewportHeight: window.innerHeight,
                        docScrollWidth: root.scrollWidth,
                        bodyScrollWidth: body.scrollWidth,
                        horizontalOverflow: root.scrollWidth > window.innerWidth || body.scrollWidth > window.innerWidth,
                        image: {
                          naturalWidth: img.naturalWidth,
                          naturalHeight: img.naturalHeight,
                          width: ir.width,
                          height: ir.height,
                          left: ir.left,
                          right: ir.right,
                          withinViewport: ir.left >= -1 && ir.right <= window.innerWidth + 1,
                        },
                        bubbles: bubbles.map(el => {
                          const r = el.getBoundingClientRect();
                          const s = getComputedStyle(el);
                          return {
                            id: el.id,
                            text: el.textContent,
                            left: r.left, right: r.right,
                            width: r.width, height: r.height,
                            fontSize: parseFloat(s.fontSize),
                            overflowX: el.scrollWidth > el.clientWidth + 1,
                            verticallyClipped: el.scrollHeight > el.clientHeight + 1,
                            withinViewport: r.left >= -1 && r.right <= window.innerWidth + 1,
                          };
                        }),
                      };
                    }"""
                )
                event_bubble = next(b for b in metrics["bubbles"]
                                    if b["id"] == "event-text")
                media_bubble = next(b for b in metrics["bubbles"]
                                    if b["id"] == "reply-media")
                checks = {
                    "no_horizontal_overflow": not metrics["horizontalOverflow"],
                    "event_text_exact": event_bubble["text"] == data[
                        "event_message"]["text"],
                    "photo_loaded": metrics["image"]["naturalWidth"] > 0
                                    and metrics["image"]["naturalHeight"] > 0,
                    "photo_within_viewport": metrics["image"]["withinViewport"],
                    "reply_caption_exact": data["execution"]["caption"]
                                           in media_bubble["text"],
                    "bubbles_within_viewport": all(
                        b["withinViewport"] for b in metrics["bubbles"]),
                    "no_bubble_overflow": not any(
                        b["overflowX"] or b["verticallyClipped"]
                        for b in metrics["bubbles"]),
                    "readable_font_size": all(
                        b["fontSize"] >= 14 for b in metrics["bubbles"]),
                }
                shot = out_dir / f"telegram-event-media-{width}.png"
                page.screenshot(path=str(shot), full_page=True)
                html_path = out_dir / f"telegram-event-media-{width}.html"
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
        "viewports": {
            k: {"all_ok": v["all_ok"], "checks": v["checks"],
                "screenshot": v["screenshot"]}
            for k, v in result["viewports"].items()},
    }, ensure_ascii=False, indent=2))
    return 0 if result["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
