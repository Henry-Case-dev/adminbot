#!/usr/bin/env python3
"""Deterministic simulated-Telegram panel checks on the exact candidate.

Uses the real panel handlers, real SQLite order store/catalog and the fake
Telegram transport boundary from the existing panel tests.  No production
runtime, no network, no real model.  Produces json/telegram-panel-checks.json.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "json"
OUT.mkdir(parents=True, exist_ok=True)

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services import shop_personality_effect as pe
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_orders import ACTIVE_SESSION_CANCELLED_REASON
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    FakeBot,
    FakeCallback,
    FakeEffect,
    FakeMessage,
    NOW,
    add_effect,
    flat_data,
    flat_labels,
    make_stack,
    panel_handler as _ph,
    settings_values,
    setup,
)
from handlers import shop_panel as ph


def markup_rows(message_or_kwargs):
    text = None
    kwargs = {}
    if isinstance(message_or_kwargs, tuple) and len(message_or_kwargs) == 2:
        text, kwargs = message_or_kwargs
    elif isinstance(message_or_kwargs, dict):
        kwargs = message_or_kwargs
        text = kwargs.get("text")
    else:
        if getattr(message_or_kwargs, "edited", None):
            text, kwargs = message_or_kwargs.edited[-1]
        elif getattr(message_or_kwargs, "answers", None):
            ans = message_or_kwargs.answers[-1]
            if isinstance(ans, tuple):
                text, kwargs = ans
            elif isinstance(ans, dict):
                text = ans.get("text")
                kwargs = {}
    rows = []
    markup = kwargs.get("reply_markup")
    for row in getattr(markup, "inline_keyboard", ()) or ():
        rows.append([{"text": str(getattr(b, "text", "") or ""),
                      "callback_data": str(getattr(b, "callback_data", "") or "")}
                     for b in row])
    return text, rows


async def main() -> int:
    checks = []
    def check(name, expected, actual):
        checks.append({"name": name, "expected": expected, "actual": actual,
                       "ok": expected == actual})

    values = settings_values()
    values["shop.products.personality.tiers"] = [{
        "duration_seconds": 7 * 86400, "price_xtr": 0, "label": "7 дней"}]
    effects = ShopEffectRegistry()
    add_effect(effects)
    add_effect(effects, ProductKey.TASK)
    stack = setup(make_stack(effects=effects, values=values))
    second_chat = CHAT - 1
    titles = {
        CHAT: "Очень длинное название чата — Альфа",
        second_chat: "Очень длинное название чата — Бета",
    }
    async def _get_chat(chat_id):
        return SimpleNamespace(id=int(chat_id), type="supergroup",
                               title=titles.get(int(chat_id), "Тестовая"))
    stack.bot.get_chat = _get_chat
    class LiveSetEffect(FakeEffect):
        def __init__(self, live_ids):
            super().__init__(live=True)
            self.live_ids = set(live_ids)

        async def session_live(self, order, **kwargs):
            return str(order.order_id) in self.live_ids

    pe.set_default_effect(FakeEffect(live=True))

    async def _deliver(chat_id: int, text: str):
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=chat_id,
            duration_seconds=7 * 86400,
            target={"chat_id": chat_id, "text": text}, now=NOW)
        order = stack.orders.start_execution(
            result.order.order_id, expected_version=result.order.version,
            idempotency_key=f"exec:{result.order.order_id}", now=NOW)
        return stack.orders.mark_delivered(
            order.order_id, expected_version=order.version,
            idempotency_key=f"deliver:{order.order_id}",
            execution_ref=f"directive:{order.order_id}", now=NOW)

    try:
        with mock.patch("handlers.shop_panel._now", lambda: NOW), \
                mock.patch("services.chat_clock.resolve_chat_timezone_sync",
                           lambda chat_id: (
                               ("Asia/Yekaterinburg", "chat", "")
                               if int(chat_id) in (CHAT, second_chat)
                               else ("UTC", "utc_fallback", ""))):
            order_a = await _deliver(CHAT, "Пират")
            order_b = await _deliver(second_chat, "Пират")
            # stopped and replaced obligations for purchases labels
            stopped = await _deliver(second_chat, "Робот-учитель")
            stopped = stack.orders.cancel_active_session(
                stopped.order_id, expected_version=stopped.version,
                idempotency_key="stop-session",
                reason=ACTIVE_SESSION_CANCELLED_REASON, now=NOW)
            replaced = await _deliver(CHAT, "Старый сторож")
            store = stack.store
            orig_reader = getattr(store, "replacements_for_replaced", None)
            def _repl_reader(order_id):
                if str(order_id) == str(replaced.order_id):
                    return (SimpleNamespace(state="applied",
                                            created_at=int(NOW.timestamp())),)
                return orig_reader(order_id) if callable(orig_reader) else ()
            store.replacements_for_replaced = _repl_reader
            pe.set_default_effect(LiveSetEffect({order_a.order_id,
                                                 order_b.order_id}))

            # Active personal surfaces: duplicate personalities in two chats.
            active_cb = FakeCallback("sp:active", user_id=BUYER, chat_id=BUYER,
                                     bot=stack.bot)
            await panel_handler.shop_panel_callback(active_cb)
            active_msg = stack.bot.sent[-1]
            active_text, active_rows = markup_rows(active_msg)
            active_labels = [b["text"] for row in active_rows for b in row]
            active_data = [b["callback_data"] for row in active_rows
                           for b in row if b["callback_data"]]
            check("active_duplicate_detail_count",
                  2, active_text.count("Пират"))
            check("active_chat_scope_alpha",
                  True, "Альфа" in active_text)
            check("active_chat_scope_beta",
                  True, "Бета" in active_text)
            check("active_buttons_unique",
                  True, len(active_labels) >= 2
                  and len(set(active_labels)) == len(active_labels))
            check("active_buttons_compact",
                  True, all(len(label) <= 64 for label in active_labels))
            check("active_buttons_bound_to_orders",
                  True, {f"sp:oc:{order_a.order_id}",
                         f"sp:oc:{order_b.order_id}"} <= set(active_data))
            check("active_excludes_replaced",
                  False, "Старый сторож" in active_text)
            check("active_timezone_local_17",
                  True, "17:00" in active_text)

            # Main menu shows chat scope for current chat obligations.
            home_msg = FakeMessage("/shop", bot=stack.bot, chat_id=CHAT)
            await panel_handler.shop_panel_command(home_msg)
            home_source = (home_msg.answers[-1] if home_msg.answers
                           else stack.bot.sent[-1])
            home_text, home_rows = markup_rows(home_source)
            check("main_menu_chat_scope",
                  True, "чат: Тестовая" in home_text and "Пират" in home_text)

            # Purchases: detail + same chat timezone + truthful labels.
            mine_cb = FakeCallback("sp:mine", user_id=BUYER, chat_id=CHAT,
                                   bot=stack.bot)
            await panel_handler.shop_panel_callback(mine_cb)
            mine_text, _ = markup_rows(stack.bot.sent[-1])
            check("purchases_has_detail",
                  True, "Пират" in mine_text and "Старый сторож" in mine_text)
            check("purchases_chat_scope",
                  True, "чат: Тестовая" in mine_text)
            check("purchases_timezone_local_17",
                  True, "17:00" in mine_text)
            check("purchases_stopped_label",
                  True, "Отменено" in mine_text)
            check("purchases_replaced_label",
                  True, "Заменена новой услугой" in mine_text)
            check("purchases_active_not_completed",
                  False, any("Выполнено" in line
                             for line in mine_text.splitlines()
                             if "Пират" in line))

            # Status alert uses the same canonical chat timezone.
            status_cb = FakeCallback(
                f"sp:st:{order_a.order_id}", user_id=BUYER, chat_id=CHAT,
                bot=stack.bot)
            await panel_handler.shop_panel_callback(status_cb)
            status_text = status_cb.answers[-1]["text"]
            check("status_alert_timezone_local_17",
                  True, "17:00" in status_text)

            # Grammar: no invented declension of participant names.
            moderation = SimpleNamespace(
                product_key=ProductKey.MODERATION,
                quote=SimpleNamespace(terms={
                    "params": {"action": "mute", "target_label": "Лёха"}}))
            detail = panel.order_detail(moderation)
            check("moderation_detail_no_broken_declension",
                  "мут — Лёха", detail)

            views = {
                "active": {"text": active_text, "keyboard": active_rows},
                "main_menu": {"text": home_text, "keyboard": home_rows},
                "purchases": {"text": mine_text, "keyboard": []},
                "status_alert": {"text": status_text},
                "moderation_detail": detail,
            }
        report = {
            "surface": "deterministic simulated Telegram panel (fake bot/store); NOT official Telegram client",
            "not_official_client": True,
            "candidate_commit": subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                text=True).strip(),
            "checks_total": len(checks),
            "checks_passed": sum(1 for c in checks if c["ok"]),
            "checks": checks,
            "captured_views": views,
        }
        (OUT / "telegram-panel-checks.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"passed": report["checks_passed"],
                          "total": report["checks_total"],
                          "failed": [c["name"] for c in checks if not c["ok"]]},
                         ensure_ascii=False))
        return 0 if report["checks_passed"] == report["checks_total"] else 1
    finally:
        pe.set_default_effect(None)
        try:
            stack.store.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
