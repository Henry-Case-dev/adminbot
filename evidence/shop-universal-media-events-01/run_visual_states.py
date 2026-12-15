#!/usr/bin/env python3
"""Capture real panel clarification/confirmation cards and render locally.

The card text and button labels come from the real product functions/handler
on the candidate tree: panel.clarification_view + shop_panel_pending_input
with a bare photo answer. The HTML/PNG is a local Telegram-style
reconstruction, clearly labelled as not the official Telegram client.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from handlers import shop_panel as panel_handler  # noqa: E402
from services import media_download  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_execution import ShopEffectRegistry  # noqa: E402
from tests.test_shop_panel import (  # noqa: E402
    BUYER, CHAT, NOW, PNG_BYTES, FakeMessage, add_effect,
    make_stack, settings_values,
)

OUT = Path(__file__).resolve().parent / "results"
QUESTION = "Какую фотографию отправлять?"
DESCRIPTION = "Отправляй фотографию в ответ на сообщения Славика"


class _Planner:
    def __init__(self):
        self.calls = []

    async def __call__(self, *, order, text):
        self.calls.append({
            "text": str(text or ""),
            "media_refs": [dict(item) for item in (
                getattr(order, "media_refs", None) or ())],
        })
        return {
            "steps": [{"action": "deliver", "text": "ok"}],
            "trigger": {"kind": "event", "event": "message"},
            "limits": {"max_runs": 1},
            "expires_at": int(NOW.timestamp()) + 10 * 365 * 86400,
            "starts_at": None,
            "targets": {},
            "preview": {"what": "фото", "who": "в этом чате",
                        "when": "по событию", "end": "один запуск"},
        }


def _last_card(stack) -> dict:
    for batch in (stack.bot.edited, stack.bot.sent):
        for item in reversed(batch):
            if item.get("reply_markup") is not None and item.get("text"):
                return dict(item)
    return {}


def _buttons(item: dict) -> list[str]:
    markup = item.get("reply_markup")
    keyboard = getattr(markup, "inline_keyboard", None) or ()
    return [str(button.text) for row in keyboard for button in row]


def _view_buttons(view: panel.PanelView) -> list[str]:
    return [button.text for row in view.rows for button in row]


async def capture(commit: str, base_commit: str, tree: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="media-visual-") as tmp:
        os.environ["IMAGE_ARTIFACT_DIR"] = str(Path(tmp) / "artifacts")
        calls = []

        async def fake_download(bot_arg, file_id, destination, **kwargs):
            calls.append(str(file_id))
            Path(destination).write_bytes(PNG_BYTES)

        original_download = media_download.download_api_file_to_path
        media_download.download_api_file_to_path = fake_download
        panel_handler._panel_service = None
        panel_handler.reset_shop_panel_state()
        effects = ShopEffectRegistry()
        add_effect(effects, ProductKey.TASK)
        stack = make_stack(effects=effects, values=settings_values())
        panel_handler.setup_shop_panel(stack.service)
        try:
            session = await panel_handler._sessions.run_async(
                "create", chat_id=CHAT, user_id=BUYER,
                product_key=ProductKey.TASK, duration_seconds=3600,
                stage="awaiting_clarification", panel_message_id=640,
                panel_message_from_bot=True)
            session.description = DESCRIPTION
            session.session_message_id = 641
            panel.set_session_task_plan_error(
                session, kind="clarification", parameter="media",
                question=QUESTION)
            await panel_handler._sessions.run_async("save", session)
            offer = None
            try:
                _view, offer, _error = await panel.preview_for_session(
                    stack.service, session, task_plan=None)
            except Exception:
                offer = None
            clar_view = panel.clarification_view(session, offer, QUESTION)
            clarification = {
                "name": "media-clarification",
                "kind": "карточка уточнения: планировщик запросил медиа",
                "text": clar_view.text,
                "buttons": _view_buttons(clar_view),
                "source": "panel.clarification_view (real product function)",
            }

            planner = _Planner()
            stack.service.set_task_planner(planner)
            message = FakeMessage(
                None, user_id=BUYER, chat_id=CHAT, bot=stack.bot,
                message_id=702,
                photo=[SimpleNamespace(file_id="visual-clar-photo",
                                       file_unique_id="visual-u",
                                       width=64, height=64)])
            await panel_handler.shop_panel_pending_input(message)
            fresh = panel_handler._sessions.by_token(
                session.token, CHAT, BUYER)
            assert fresh is not None and fresh.stage == "preview", fresh
            assert len(planner.calls) == 1, planner.calls
            assert planner.calls[0]["media_refs"], planner.calls
            card = _last_card(stack)
            assert card.get("text"), "confirmation card was not rendered"
            confirmation = {
                "name": "media-confirmation",
                "kind": "карточка подтверждения после ответа фотографией",
                "text": str(card["text"]),
                "buttons": _buttons(card),
                "source": "shop_panel_pending_input + preview render "
                          "(real product handler)",
            }
            binding = {
                "candidate_commit": str(commit),
                "base_commit": str(base_commit),
                "candidate_tree": str(tree),
                "file_sha256": {
                    rel: hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
                    for rel in (
                        "handlers/shop_panel.py",
                        "services/shop_panel.py",
                        "services/media_references.py",
                    )
                },
            }
            return {
                "mode": "controlled-deterministic-panel-capture",
                "not_a_semantic_model_run": True,
                "not_official_telegram_client": True,
                "label_ru": (
                    "Локальная реконструкция интерфейса Telegram (не "
                    "официальный клиент). Виртуальный Telegram, "
                    "детерминированный прогон."),
                "source_binding": binding,
                "cards": [clarification, confirmation],
                "capture": {
                    "owner_id": BUYER,
                    "chat_id": CHAT,
                    "planner_calls": len(planner.calls),
                    "media_ref_asset_ids": [
                        item.get("asset_id") for item in
                        planner.calls[0]["media_refs"]],
                    "download_calls": len(calls),
                    "steps": ["clarification", "bare photo answer",
                              "confirmation preview"],
                },
            }
        finally:
            media_download.download_api_file_to_path = original_download
            stack.store.close()
            panel_handler._panel_service = None
            panel_handler.reset_shop_panel_state()


def safe_telegram_html(text: str) -> str:
    escaped = html.escape(str(text or ""))
    for tag in ("b", "strong", "i", "em", "u", "s", "code", "pre"):
        escaped = re.sub(rf"&lt;{tag}&gt;", f"<{tag}>", escaped)
        escaped = re.sub(rf"&lt;/{tag}&gt;", f"</{tag}>", escaped)
    return escaped.replace("\n", "<br>")


def _star_fallback(markup: str) -> str:
    # The container has no color-emoji font; use local glyph fallbacks only
    # for the reconstruction, never changing the captured product strings.
    return (markup.replace(
        "⭐", '<span class="star" aria-label="звезда">★</span>')
        .replace("📋", '<span aria-label="список">▤</span>')
        .replace("❓", '<span aria-label="вопрос">?</span>'))


def page_html(item: dict, binding: dict) -> str:
    text = _star_fallback(safe_telegram_html(item.get("text") or ""))
    labels = item.get("buttons") or []
    rows = []
    if labels:
        # Two buttons per row when the product keyboard is a 2-column row.
        for index in range(0, len(labels), 2):
            chunk = labels[index:index + 2]
            rows.append('<div class="btnrow">' + "".join(
                f'<div class="btn">{_star_fallback(html.escape(str(label)))}</div>'
                for label in chunk) + "</div>")
    keyboard = f'<div class="keyboard">{"".join(rows)}</div>' if rows else ""
    candidate = str(binding.get("candidate_commit") or "")[:12]
    label = html.escape(
        "Локальная реконструкция интерфейса Telegram (не официальный "
        "клиент). Виртуальный Telegram, детерминированный прогон."
        + (f" Кандидат: {candidate}." if candidate else ""))
    return f'''<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #eef1f5; color: #1b1f24;
         font-family: -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }}
  .wrap {{ padding: 16px; display: flex; justify-content: center; }}
  .chat {{ width: min(100%, 720px); }}
  header {{ background: #f7f8fa; border: 1px solid #dfe3e8;
           border-radius: 12px; padding: 12px 14px; margin-bottom: 12px; }}
  header h1 {{ margin: 0; font-size: 16px; font-weight: 600; }}
  header p {{ margin: 4px 0 0; font-size: 12px; color: #5c6672;
             line-height: 1.35; }}
  .meta {{ color: #5c6672; font-size: 12px; margin: 0 2px 8px;
           overflow-wrap: anywhere; }}
  .msg {{ background: #ffffff; border: 1px solid #dfe3e8; border-radius: 14px;
         padding: 12px 14px; box-shadow: 0 1px 0 rgba(16,24,40,.04); }}
  .author {{ color: #2b6cb0; font-size: 13px; font-weight: 600;
            margin-bottom: 6px; }}
  .text {{ white-space: normal; overflow-wrap: anywhere; font-size: 15px;
          line-height: 1.45; }}
  .text b {{ color: #111827; }}
  .star {{ color: #b7791f; }}
  .keyboard {{ margin-top: 10px; display: grid; gap: 6px; }}
  .btnrow {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 6px; }}
  .btnrow:has(.btn:only-child) {{ grid-template-columns: 1fr; }}
  .btn {{ background: #e8f1fb; border: 1px solid #c7dcf4;
         border-radius: 9px; padding: 10px 12px; text-align: center;
         font-size: 14px; line-height: 1.25; overflow-wrap: anywhere; }}
  @media (max-width: 400px) {{
    .wrap {{ padding: 12px; }}
    .text {{ font-size: 15px; }}
  }}
</style></head><body><div class="wrap"><div class="chat">
  <header><h1>Тестовая</h1><p>{label}</p></header>
  <div class="meta">{html.escape(str(item.get("kind") or ""))}</div>
  <div class="msg"><div class="author">Adminbot</div>
    <div class="text" id="card-text">{text}</div>{keyboard}
  </div>
</div></div></body></html>'''


def render(data: dict) -> dict:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    binding = data.get("source_binding") or {}
    results = {
        "mode": data.get("mode"),
        "not_a_semantic_model_run": True,
        "not_official_telegram_client": True,
        "source_binding": binding,
        "labels": {
            "clarification": "Пришлите фотографию",
            "confirmation": "Подтвердить",
        },
        "viewports": {},
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True, executable_path="/usr/bin/chromium",
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            for card in data["cards"]:
                name = card["name"]
                document = page_html(card, binding)
                html_path = OUT / f"{name}.html"
                html_path.write_text(document, encoding="utf-8")
                for width, height in ((360, 1024), (1024, 1024)):
                    page = browser.new_page(
                        viewport={"width": width, "height": height},
                        device_scale_factor=1)
                    page.set_content(document, wait_until="load")
                    metrics = page.evaluate(
                        """() => {
                          const root = document.documentElement;
                          const text = document.getElementById('card-text');
                          const btns = [...document.querySelectorAll('.btn')];
                          return {
                            viewportWidth: window.innerWidth,
                            docScrollWidth: root.scrollWidth,
                            bodyScrollWidth: document.body.scrollWidth,
                            horizontalOverflow: root.scrollWidth > window.innerWidth
                              || document.body.scrollWidth > window.innerWidth,
                            text: text ? text.textContent : '',
                            textWithinViewport: (() => {
                              if (!text) return false;
                              const r = text.getBoundingClientRect();
                              return r.left >= -1 && r.right <= window.innerWidth + 1;
                            })(),
                            buttons: btns.map(el => {
                              const r = el.getBoundingClientRect();
                              return {text: el.textContent, width: r.width,
                                      left: r.left, right: r.right,
                                      withinViewport: r.left >= -1
                                        && r.right <= window.innerWidth + 1};
                            }),
                          };
                        }""")
                    shot = OUT / f"{name}-{width}.png"
                    page.screenshot(path=str(shot), full_page=True)
                    expected = results["labels"][
                        "clarification" if name == "media-clarification"
                        else "confirmation"]
                    labels = card.get("buttons") or []
                    checks = {
                        "no_horizontal_overflow":
                            not metrics["horizontalOverflow"],
                        "text_within_viewport":
                            metrics["textWithinViewport"],
                        "expected_copy_present":
                            expected in (metrics["text"] + " " + " ".join(
                                b["text"] for b in metrics["buttons"])),
                        "button_labels_exact":
                            [b["text"] for b in metrics["buttons"]] == labels,
                        "buttons_within_viewport": all(
                            b["withinViewport"] for b in metrics["buttons"]),
                        "clarification_has_no_confirm":
                            (not any("Подтвердить" in label or "Оплатить" in label
                                     for label in labels)
                             if name == "media-clarification" else True),
                        "confirmation_has_confirm":
                            (any("Подтвердить" in label for label in labels)
                             if name == "media-confirmation" else True),
                    }
                    results["viewports"][f"{name}-{width}"] = {
                        "screenshot": shot.name,
                        "html": html_path.name,
                        "metrics": metrics,
                        "checks": checks,
                        "all_ok": all(checks.values()),
                    }
                    page.close()
        finally:
            browser.close()
    for card in data["cards"]:
        results.setdefault("cards", []).append({
            "name": card["name"],
            "kind": card["kind"],
            "text": card["text"],
            "buttons": card["buttons"],
            "source": card["source"],
        })
    results["all_ok"] = all(
        item["all_ok"] for item in results["viewports"].values())
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", default="")
    parser.add_argument("--base-commit", default="")
    parser.add_argument("--tree", default="")
    args = parser.parse_args()
    data = asyncio.run(capture(args.commit, args.base_commit, args.tree))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "visual-states.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    rendered = render(data)
    (OUT / "visual-states-checks.json").write_text(
        json.dumps(rendered, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    summary = {
        "all_ok": rendered["all_ok"],
        "states": {
            key: {"all_ok": value["all_ok"],
                  "checks": value["checks"],
                  "screenshot": value["screenshot"]}
            for key, value in rendered["viewports"].items()},
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if rendered["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
