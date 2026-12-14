#!/usr/bin/env python3
"""Render actual server Telegram panel texts as a labelled local HTML preview.

This is a local HTML reconstruction of the exact text/buttons returned by
``services.shop_panel.product_view`` / ``preview_view`` from the candidate
code.  It is NOT an official Telegram client screenshot.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import shop_panel as panel  # noqa: E402
from services.shop_catalog import (  # noqa: E402
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_execution import ShopEffectRegistry  # noqa: E402
from services.shop_panel_store import PanelSession  # noqa: E402
from services.shop_service import ShopProductOffer  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402
from tests.test_shop_panel import (  # noqa: E402
    FakeAccess,
    add_effect,
    make_stack,
)

E = Path(__file__).resolve().parents[1]
PNG = E / "png"
JSON = E / "json"
CHAT = -1005778012842
OWNER_ID = 1
MEMBER_ID = 7001
DAY = 86400
HOUR = 3600

MOD_VALUES = {
    "shop.products.moderation.enabled": True,
    "shop.products.moderation.tiers": [
        {"tier_id": "s1", "name": "Час", "duration_seconds": HOUR,
         "price_xtr": 111},
        {"tier_id": "s2", "name": "День", "duration_seconds": DAY,
         "price_xtr": 555},
        {"tier_id": "s3", "name": "Неделя", "duration_seconds": 7 * DAY,
         "price_xtr": 777},
        {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
         "price_xtr": 3333},
    ],
    "shop.moderation.actions.mute.pricing_mode": "free_upto",
    "shop.moderation.actions.mute.free_upto_seconds": DAY,
    "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
    "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
    "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
    "shop.moderation.actions.media_restrict.free_upto_seconds": 3 * DAY,
    "shop.moderation.actions.unmute.price_xtr": 0,
    "shop.moderation.actions.unban.price_xtr": 321,
    "shop.moderation.actions.kick.price_xtr": 0,
    "shop.moderation.actions.delete_message.enabled": False,
    "shop.moderation.actions.delete_message.price_xtr": 0,
    "shop.votes.poll_seconds": 600,
}


def _task_catalog():
    return test_catalog(
        {
            "shop.products.task.enabled": True,
            "shop.products.task.pricing_mode": "fixed",
            "shop.products.task.price_xtr": 999,
        },
        chat_id=CHAT,
        overrides={
            "shop.products.task.pricing_mode": "fixed",
            "shop.products.task.price_xtr": 500,
        },
        migration_state="applied",
    )


async def collect_cards() -> dict:
    cards = {}
    task_catalog = _task_catalog()

    for role, viewer in (
            ("owner", ViewerContext(user_id=OWNER_ID, is_global_admin=True,
                                    global_admin_acl=True)),
            ("member", ViewerContext(user_id=MEMBER_ID))):
        offer = task_catalog.evaluate(
            ProductKey.TASK,
            OfferContext(chat_id=CHAT, viewer=viewer,
                         target={"text": "Напомни полить цветы"},
                         executor_available=True))
        view = panel.product_view(ShopProductOffer(
            offer.product, offer.effective, (offer,)))
        cards[f"telegram-{role}-task"] = {
            "text": view.text,
            "buttons": [[{"text": b.text, "data": b.data} for b in row]
                        for row in view.rows],
            "source": "panel.product_view(TASK, fixed chat price 500)",
        }
        if role == "owner":
            session = PanelSession(
                token="task-500", chat_id=CHAT, user_id=OWNER_ID,
                product_key=ProductKey.TASK, duration_seconds=3600,
                stage="preview", description="Напомни полить цветы")
            pv = panel.preview_view(session, offer, viewer_user_id=OWNER_ID)
            cards["telegram-owner-task-preview"] = {
                "text": pv.text,
                "buttons": [[{"text": b.text, "data": b.data} for b in row]
                            for row in pv.rows],
                "source": "panel.preview_view(TASK owner, chat price 500)",
            }

    mod_catalog = test_catalog(
        MOD_VALUES, chat_id=CHAT, overrides={}, migration_state="applied")
    for role, admin in (("owner", True), ("member", False)):
        effects = ShopEffectRegistry()
        add_effect(effects, ProductKey.MODERATION)
        stack = make_stack(
            catalog=mod_catalog, effects=effects,
            access=FakeAccess(admin=admin),
            now_fn=lambda: datetime.now(timezone.utc))
        try:
            uid = OWNER_ID if admin else MEMBER_ID
            views = await stack.service.list_offers(
                user_id=uid, chat_id=CHAT)
            view = next(v for v in views
                        if v.product.key is ProductKey.MODERATION)
            card = panel.product_view(view)
        finally:
            stack.store.close()
        cards[f"telegram-{role}-moderation"] = {
            "text": card.text,
            "buttons": [[{"text": b.text, "data": b.data} for b in row]
                        for row in card.rows],
            "source": "panel.product_view(MODERATION, real service list_offers)",
        }

    return cards


def main() -> int:
    cards = asyncio.run(collect_cards())
    (JSON / "telegram_views.json").write_text(
        json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")

    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name, payload in cards.items():
            # Local preview font has no emoji glyph: normalize only the
            # currency symbol for readability; exact server text stays in JSON.
            body = "<br>".join(payload["text"].splitlines()).replace("⭐", "★")
            buttons = "".join(
                '<div class="row">' + "".join(
                    f'<div class="btn">{b["text"].replace("⭐", "★")}</div>'
                    for b in row)
                + "</div>" for row in payload["buttons"])
            html = f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<style>
body{{margin:0;padding:20px;background:#17212b;color:#fff;font:15px/1.4 -apple-system,Segoe UI,Roboto,Arial,sans-serif}}
.label{{max-width:640px;margin:0 auto 12px;padding:8px 10px;border-radius:8px;background:#3b2f13;color:#f6c56f;font-size:12px}}
.bubble{{max-width:640px;margin:0 auto;background:#182533;border-radius:12px;padding:12px 14px;box-shadow:0 2px 10px rgba(0,0,0,.3)}}
.text{{overflow-wrap:anywhere}}
.row{{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}}
.btn{{flex:1 1 42%;min-width:130px;padding:8px 10px;border-radius:8px;background:#2b5278;text-align:center;font-size:13px}}
</style></head><body>
<div class="label">Локальная HTML-реконструкция текста серверной Telegram-панели (не официальный клиент Telegram; ⭐ показан как ★ для локального шрифта) · {name}</div>
<div class="bubble"><div class="text">{body}</div>{buttons}</div>
</body></html>"""
            page = browser.new_page(viewport={"width": 700, "height": 900},
                                    device_scale_factor=1)
            page.set_content(html, wait_until="load")
            page.screenshot(path=str(PNG / f"{name}.png"), full_page=True)
            page.close()
        browser.close()
    print("TELEGRAM_RENDERED", len(cards))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
