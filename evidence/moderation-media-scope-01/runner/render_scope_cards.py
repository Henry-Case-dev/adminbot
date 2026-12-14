#!/usr/bin/env python3
"""Candidate-bound local Telegram-style render of actual product texts/buttons.

This is a local HTML/Chromium reconstruction, not the official Telegram client.
Every card/result string and button label comes from the real product path on
the candidate commit: panel handler -> durable intake preview, and the real
vote lifecycle -> executor -> public result message.  Only Telegram transport
and the model payload are frozen by the existing test harnesses.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_grants
from services import shop_moderation_intent as mi
from services.database import DatabaseService
from services.direct_l1 import parse_l1_plan
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import ActionGrantsVotePort, ShopVoteLifecycle
from services.shop_votes import ShopVoteStore
from tests.test_moderation_production_fix import (
    OrdersAdapter,
    StatefulBot,
    _make_vote,
)
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    _INTAKE_STORES,
    FakeMessage,
    make_intake,
    make_stack,
)

OUT = Path(__file__).resolve().parents[1]
NOW = 1_700_000_000
HOUR = 3600
TARGET = 555


def _values() -> dict:
    return {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 172800, "price_xtr": 75, "label": "2 дня"},
        ],
    }


def _payload() -> str:
    return json.dumps({
        "capability": "media_restrict",
        "duration_seconds": 3600,
        "indefinite": False,
        "cadence": None,
        "match_media": None,
        "effect_duration_seconds": None,
        "schedule": None,
        "target_ref": "reply",
        "target_username": "u6003",
        "target_mention": None,
        "reason": None,
        "needs_clarification": False,
        "question": None,
    })


def _plan(match_media: str) -> dict:
    return {
        "action": "reply",
        "request_kind": "managed_service",
        "service_id": "moderation",
        "service_params": {
            "description": "запретить @u6003 присылать медиа на час",
            "duration_seconds": 3600,
            "action": "mute",
            "target_username": "u6003",
            "target_label": None,
            "target_ref": None,
            "relation": "new",
            "indefinite": False,
            "schedule": None,
            "match_media": match_media,
            "effect_duration_seconds": None,
        },
    }


def _reply(stack):
    reply = FakeMessage("сообщение цели", user_id=6003, message_id=301,
                        chat_id=CHAT)
    reply.from_user.first_name = "Сергей"
    reply.from_user.username = "u6003"
    return FakeMessage("запретить @u6003 присылать медиа на час",
                       bot=stack.bot, message_id=1008,
                       reply_to_message=reply)


def _last_view(stack) -> dict:
    for batch in (stack.bot.edited, stack.bot.sent):
        for item in reversed(batch):
            if item.get("reply_markup") is not None and item.get("text"):
                return dict(item)
    for batch in (stack.bot.edited, stack.bot.sent):
        for item in reversed(batch):
            if item.get("text"):
                return dict(item)
    return {}


def _buttons(item: dict) -> list[dict]:
    markup = item.get("reply_markup")
    keyboard = getattr(markup, "inline_keyboard", None) or ()
    return [{"text": str(button.text),
             "data": str(getattr(button, "callback_data", "") or "")}
            for row in keyboard for button in row]


async def capture_panel_cards() -> list[dict]:
    cards: list[dict] = []
    for name, match_media, kind in (
            ("photo-only-preview", "photo",
             "карточка предпросмотра: только фото"),
            ("photo-video-preview", "photo_video",
             "карточка предпросмотра: фото и видео"),
            ("whole-media-preview", "",
             "карточка предпросмотра: все медиа")):
        stack = make_stack(effects=_effects(), values=_values(),
                           usernames={6003: "u6003"})
        panel_handler.reset_shop_panel_state()
        panel_handler.setup_shop_panel(stack.service)
        make_intake(stack, payload=_payload())
        try:
            plan = parse_l1_plan(json.dumps(_plan(match_media)))
            assert plan is not None
            assert await panel_handler.execute_service_request(
                plan, _reply(stack)) is True
            session = panel_handler._sessions.get(CHAT, BUYER)
            assert session is not None and session.stage == "intake_preview"
            stored = stack.intake_store.session(session.intake_session_id)
            assert stored is not None and stored.state == "preview"
            view = _last_view(stack)
            assert view.get("text"), "panel rendered no preview text"
            cards.append({
                "name": name,
                "kind": kind,
                "text": str(view["text"]),
                "buttons": [b["text"] for b in _buttons(view)],
                "preview_action": stored.preview.get("action"),
                "intent_match_media": stored.intent.get("match_media", ""),
                "source": "real panel handler + durable intake preview",
            })
        finally:
            while _INTAKE_STORES:
                _INTAKE_STORES[-1].close()
                _INTAKE_STORES.pop()
            panel_handler._panel_service = None
            panel_handler.reset_shop_panel_state()
            shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    return cards


async def capture_results() -> list[dict]:
    tmp = tempfile.TemporaryDirectory(prefix="media-scope-render-")
    path = str(Path(tmp.name) / "scope-render.db")
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    clock = {"now": NOW}
    store = SQLiteShopStore(path)
    vote_store = ShopVoteStore(path, now_fn=lambda: int(clock["now"]))
    bot = StatefulBot()
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=OrdersAdapter(store), bot=bot,
        grants=ActionGrantsVotePort(db), db=db,
        now_fn=lambda: int(clock["now"]))
    results: list[dict] = []
    try:
        bot.seed_member()
        stack = type("Stack", (), {})()
        stack.path, stack.db, stack.store = path, db, store
        stack.vote_store, stack.bot = vote_store, bot
        stack.lifecycle, stack.clock = lifecycle, clock
        _order, vote = await _make_vote(
            stack, vote_id="render-photo", capability="media_restrict",
            duration=HOUR, match_media="photo")
        ok = await lifecycle._apply_moderation(
            vote, {"approved": True, "yes": 3, "no": 0},
            int(clock["now"]))
        assert ok, "photo-only restriction did not execute"
        sent = [dict(call[1]) for call in bot.calls
                if call[0] == "send" and call[1].get("text")]
        assert sent, "lifecycle sent no public result"
        results.append({
            "name": "photo-only-result",
            "kind": "фактическое сообщение результата: запрет только фото",
            "text": str(sent[-1]["text"]),
            "buttons": [],
            "source": "real vote lifecycle + executor + factual result",
        })
    finally:
        vote_store.close()
        store.close()
        await db.close()
        tmp.cleanup()
    return results


def safe_telegram_html(text: str) -> str:
    escaped = html.escape(str(text or ""))
    for tag in ("b", "strong", "i", "em", "u", "s", "code", "pre"):
        escaped = re.sub(rf"&lt;{tag}&gt;", f"<{tag}>", escaped)
        escaped = re.sub(rf"&lt;/{tag}&gt;", f"</{tag}>", escaped)
    return escaped.replace("\n", "<br>")


def _star_fallback(markup: str) -> str:
    # The container has no color-emoji font; draw the product's star glyph in
    # a local fallback style so the reconstruction has no missing-glyph box.
    return markup.replace(
        "⭐", '<span class="star" aria-label="звезда">★</span>')


def page_html(item: dict) -> str:
    text = _star_fallback(safe_telegram_html(item.get("text") or ""))
    rows = "".join(
        f'<div class="btn">{_star_fallback(html.escape(str(label)))}</div>'
        for label in (item.get("buttons") or []))
    keyboard = f'<div class="keyboard">{rows}</div>' if rows else ""
    return f'''<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #0e1621; color: #e9edf2;
         font-family: -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }}
  .wrap {{ padding: 24px; display: flex; justify-content: center; }}
  .chat {{ width: min(100%, 720px); }}
  .meta {{ color: #7f91a4; font-size: 12px; margin-bottom: 14px;
           overflow-wrap: anywhere; }}
  .msg {{ background: #182533; border-radius: 14px; padding: 12px 14px;
          box-shadow: 0 2px 8px rgba(0,0,0,.25); }}
  .author {{ color: #6ab3f3; font-size: 13px; font-weight: 600;
             margin-bottom: 6px; }}
  .text {{ white-space: normal; overflow-wrap: anywhere;
           font-size: 15px; line-height: 1.45; }}
  .text b {{ color: #ffffff; }}
  .star {{ color: #f5c542; }}
  .keyboard {{ margin-top: 10px; display: grid; gap: 6px; }}
  .btn {{ background: #2b5278; border-radius: 9px; padding: 10px 12px;
          text-align: center; font-size: 14px; line-height: 1.25; }}
</style></head><body><div class="wrap"><div class="chat">
  <div class="meta">Тестовая · {html.escape(str(item.get("kind") or ""))} ·
    локальная реконструкция, не официальный клиент</div>
  <div class="msg"><div class="author">Adminbot</div>
    <div class="text">{text}</div>{keyboard}
  </div>
</div></div></body></html>'''


async def render_pngs(items: list[dict]) -> list[dict]:
    from playwright.async_api import async_playwright
    checks: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path="/usr/bin/chromium", args=["--no-sandbox"])
        try:
            for item in items:
                for width, height in ((360, 1024), (1024, 1024)):
                    page = await browser.new_page(
                        viewport={"width": width, "height": height},
                        device_scale_factor=2)
                    await page.set_content(page_html(item))
                    overflow = await page.evaluate(
                        "() => Math.max(document.documentElement.scrollWidth,"
                        " document.body.scrollWidth) > window.innerWidth")
                    body_text = await page.inner_text("body")
                    out = OUT / "screens" / f"{item['name']}-{width}x{height}.png"
                    await page.screenshot(path=str(out), full_page=True)
                    checks.append({
                        "name": item["name"], "viewport": f"{width}x{height}",
                        "file": str(out.relative_to(ROOT)),
                        "bytes": out.stat().st_size,
                        "horizontal_overflow": bool(overflow),
                        "contains_expected_text": (
                            str(item.get("expected_snippet") or "")
                            in body_text
                            if item.get("expected_snippet") else True),
                    })
                    await page.close()
        finally:
            await browser.close()
    return checks


async def main() -> None:
    cards = await capture_panel_cards()
    results = await capture_results()
    items = cards + results
    # independent expectations, not product output as its own oracle
    expected = {
        "photo-only-preview": "только фото",
        "photo-video-preview": "только фото и видео",
        "whole-media-preview": "отправлять медиа",
        "photo-only-result": "Запрет только фото",
    }
    for item in items:
        item["expected_snippet"] = expected[item["name"]]
        assert expected[item["name"]] in str(item["text"]).lower() or (
            expected[item["name"]] in str(item["text"]))
    (OUT / "rendered_cards.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    checks = await render_pngs(items)
    (OUT / "rendered_checks.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    assert all(not check["horizontal_overflow"] for check in checks), checks
    assert all(check["contains_expected_text"] for check in checks), checks
    print(json.dumps({"items": len(items), "checks": checks},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
