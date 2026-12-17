#!/usr/bin/env python3
"""Local isolated Telegram-surface simulator check for release 2.58.356.

Drives the real product handlers/services through the existing virtual
Telegram simulator and renders the run with the existing read-only viewer.
No official Telegram client, no live Telegram, no real Stars/LLM calls.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1]
WORKTREE = EVIDENCE.parents[1]
sys.path.insert(0, str(WORKTREE))
os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
RAW_RUNS = EVIDENCE / "raw" / "telegram-sim-runs"
RENDER_DIR = EVIDENCE / "raw" / "telegram-render"
JSON_DIR = EVIDENCE / "json"
for _d in (RAW_RUNS, RENDER_DIR, JSON_DIR):
    _d.mkdir(parents=True, exist_ok=True)
os.environ["ADMINBOT_VISUAL_EVIDENCE_ROOT"] = str(RAW_RUNS)

import pytest  # noqa: E402,F401  (test module helpers import pytest)
from handlers import shop_panel as panel_handler  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from tests.test_shop_visual_now import (  # noqa: E402
    _buttons,
    _data,
    _last_edit,
    _last_sent,
    _panel_dispatcher,
    _press,
    _send_command,
    _send_text,
    _start,
    make_visual_stack,
)
from tests.test_shop_acceptance_virtual_e2e import (  # noqa: E402
    DEFAULT_BUYER,
    PRICES,
)
from tools.virtual_sim_viewer.model import load_view  # noqa: E402
from tools.virtual_sim_viewer.render import render_run  # noqa: E402

STAR = "★"
LEGACY = "⭐"


def reset_panel_state() -> None:
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


def glyph_check(name: str, text: str, buttons=(), checks=None) -> None:
    labels = [str(b.text) for b in buttons]
    blob = "\n".join([str(text or ""), *labels])
    ok = STAR in blob and LEGACY not in blob
    if checks is not None:
        checks.append({"check": name, "ok": bool(ok),
                       "text": str(text or "")[:700],
                       "buttons": labels})
    if not ok:
        raise AssertionError(f"{name}: canonical star check failed: {blob[:900]}")


async def main() -> int:
    reset_panel_state()
    run = _start("lp356-tg-shop-star-prices")
    checks: list[dict] = []
    views: dict[str, dict] = {}
    tmp = Path(tempfile.mkdtemp(prefix="lp356-tg-star-"))
    stack = await make_visual_stack(tmp)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 100)
        home = _last_sent(stack)
        home_id = home["message_id"]
        views["home"] = {"text": home["text"],
                         "buttons": [b.text for b in _buttons(home)]}
        for product, data in {
            ProductKey.TASK: "sp:p:task",
            ProductKey.MODERATION: "sp:p:moderation",
            ProductKey.AVATAR: "sp:p:avatar",
            ProductKey.IMAGE_GENERATION: "sp:p:image_generation",
        }.items():
            await _press(run, dispatcher, stack, home, data,
                         DEFAULT_BUYER, home_id)
            card = _last_edit(stack)
            views[f"card_{product.value}"] = {
                "text": card["text"],
                "buttons": [b.text for b in _buttons(card)]}
            # Price/card/button surfaces use canonical U+2605 only.
            glyph_check(f"telegram.card.{product.value}",
                        card["text"], _buttons(card), checks)
            back = next((item for item in _data(card)
                         if item.startswith("sp:home")), None)
            if back:
                await _press(run, dispatcher, stack, card, back,
                             DEFAULT_BUYER, home_id)

        # Real personality checkout path through content -> tariff -> preview.
        await _press(run, dispatcher, stack, home, "sp:per",
                     DEFAULT_BUYER, home_id)
        choice = _last_edit(stack)
        start = next(item for item in _data(choice)
                     if item.startswith("sp:start:personality:"))
        await _press(run, dispatcher, stack, choice, start,
                     DEFAULT_BUYER, home_id)
        await _send_text(run, stack, "доброжелательный библиотекарь",
                         DEFAULT_BUYER, 201)
        content = _last_edit(stack)
        token = panel_handler._sessions.get(
            stack.session.chat_id, DEFAULT_BUYER).token
        await _press(run, dispatcher, stack, content, f"sp:cc:{token}",
                     DEFAULT_BUYER, home_id)
        duration = _last_edit(stack)
        term = next(item for item in _data(duration)
                    if item.startswith(f"sp:nd:{token}:"))
        await _press(run, dispatcher, stack, duration, term,
                     DEFAULT_BUYER, home_id)
        preview = _last_edit(stack)
        views["personality_preview"] = {
            "text": preview["text"],
            "buttons": [b.text for b in _buttons(preview)]}
        glyph_check("telegram.personality.preview",
                    preview["text"], _buttons(preview), checks)
        if f"{PRICES[ProductKey.PERSONALITY]} {STAR}" not in preview["text"]:
            raise AssertionError("expected canonical personality price in preview")
        verdict = "PASS"
        run.check("canonical_star_in_telegram_cards_and_preview",
                  expected=True, actual=True)
        run.finish(verdict, virtual_state=stack.session.export_state())
    finally:
        await stack.close()
        reset_panel_state()

    loaded = load_view(run.run_id, root=RAW_RUNS)
    html = render_run(loaded, "http://127.0.0.1:8760")
    html_path = RENDER_DIR / f"{run.run_id}.html"
    html_path.write_text(html, encoding="utf-8")
    manifest = {
        "runs": [{
            "run_id": run.run_id,
            "scenario": "lp356-tg-shop-star-prices",
            "verdict": "PASS",
            "html": str(html_path.relative_to(EVIDENCE)),
            "visible_probes": [
                f"{PRICES[ProductKey.PERSONALITY]} {STAR}",
                "Стоимость:",
                "Разбан",
                "Пакет",
            ],
        }]
    }
    (JSON_DIR / "rendered_runs.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    result = {
        "run_id": run.run_id,
        "scenario": "lp356-tg-shop-star-prices",
        "verdict": "PASS",
        "checks": checks,
        "views": views,
        "simulator": "tests/support/virtual_telegram_sim.py + tests/support/virtual_telegram_log.py",
        "viewer": "tools/virtual_sim_viewer/render.py",
        "canonical_glyph": STAR,
        "legacy_glyph_absent": LEGACY not in (
            html + "".join(v.get("text", "") for v in views.values())
        ),
        "note": "Local isolated virtual Telegram simulator/viewer; NOT official Telegram / NOT production.",
    }
    (JSON_DIR / "telegram_star_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({"run_id": run.run_id, "verdict": "PASS",
                      "views": list(views)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
