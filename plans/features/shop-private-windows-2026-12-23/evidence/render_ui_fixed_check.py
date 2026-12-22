import json
import socket
import sys
import threading
import time
from types import SimpleNamespace

from pathlib import Path as _Path
WORKTREE = str(_Path(__file__).resolve().parents[4])
sys.path.insert(0, WORKTREE)
sys.path.insert(0, WORKTREE + "/tests")

import uvicorn
from playwright.sync_api import sync_playwright

import handlers.shop as handlers_shop
import web.api.deps as deps_mod
from services.shop_catalog import MappingSettings, ShopCatalog
from tests.test_shop_web import (
    _Harness, _VoteProvider, _Cache, make_init_data, TEST_TOKEN, USER_ID,
    CHAT_ID, _provider,
)


def _fixed_catalog():
    values = {
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
        ],
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 75,
        "shop.products.personality_vote.price_xtr": 4,
    }
    return ShopCatalog(settings=MappingSettings(values))


def _tiered_catalog():
    values = {
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
        ],
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.tiers": [
            {"tier_id": "mod-hour", "name": "Перевести дух",
             "duration_seconds": 3600, "price_xtr": 75, "order": 0},
            {"tier_id": "mod-three", "name": "Три дня",
             "duration_seconds": 3 * 86400, "price_xtr": 120, "order": 1},
        ],
        "shop.products.personality_vote.price_xtr": 4,
    }
    return ShopCatalog(settings=MappingSettings(values))


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def run_scenario(label, catalog):
    deps_mod.settings = SimpleNamespace(API_TOKEN=TEST_TOKEN)
    h = _Harness(catalog=catalog, provider=_VoteProvider(True))
    handlers_shop._shop_service = h.service
    port = _free_port()
    cache = _Cache()
    cache.pg = None
    app = h.app(cache)
    config = uvicorn.Config(app, host="127.0.0.1", port=port,
                            log_level="error", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started, "uvicorn did not start"
    init_data = make_init_data(USER_ID)
    results = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path="/usr/bin/chromium",
                args=["--no-sandbox", "--disable-dev-shm-usage"])
            for viewport_name, width, height in (
                    ("desktop", 1280, 900), ("mobile", 390, 844)):
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1)
                context.add_init_script(
                    "try { sessionStorage.setItem('adminbot.initData', %s); }"
                    " catch (e) {}"
                    "try { localStorage.setItem('adminbot.active_chat_id', %s); }"
                    " catch (e) {}" % (
                        json.dumps(init_data), json.dumps(str(CHAT_ID))))
                page = context.new_page()
                errors = []
                failed = []
                requests = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda m: errors.append(m.text)
                        if m.type == "error" else None)
                page.on("requestfailed",
                        lambda r: failed.append((r.url, r.failure)))
                page.on("request", lambda r: requests.append((r.method,
                                                              r.url)))
                page.route(
                    "**/api/access/chats",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps([{
                            "chat_id": CHAT_ID, "title": "Тестовая",
                            "photo_file_id": None, "is_active": True,
                            "access": "user"}])))
                page.goto(f"http://127.0.0.1:{port}/web/shop",
                          wait_until="networkidle")
                page.wait_for_selector("[data-shop-products]", timeout=15000)
                card = page.locator('[data-shop-product="moderation"]')
                card_text = card.inner_text()
                card.click()
                page.wait_for_selector("[data-shop-checkout]", timeout=10000)
                page.wait_for_timeout(250)
                modal = page.locator("[data-shop-checkout]")
                blocked_nodes = page.locator(
                    "[data-shop-checkout] [data-shop-checkout-blocked]")
                blocked = (blocked_nodes.first.inner_text().strip()
                           if blocked_nodes.count() else "")
                confirm = page.locator("[data-shop-confirm]")
                tier_nodes = page.locator(
                    "[data-shop-checkout] [data-shop-tier]")
                tier_count = tier_nodes.count()
                tier_texts = [tier_nodes.nth(i).inner_text().strip()
                              for i in range(min(tier_count, 4))]
                if label == "tiered" and tier_count > 1:
                    tier_nodes.nth(1).click()
                    page.wait_for_timeout(150)
                desc = page.locator("[data-shop-moderation-text]")
                desc.fill("Бот, ограничь Алину на три дня")
                page.wait_for_timeout(250)
                cta = confirm.inner_text().strip()
                disabled = confirm.is_disabled()
                overflow = page.evaluate(
                    "() => ({doc: document.documentElement.scrollWidth - "
                    "window.innerWidth, modal: (() => { const m = "
                    "document.querySelector('[data-shop-checkout] .shop-modal__panel');"
                    " return m ? m.scrollWidth - m.clientWidth : 0; })()})")
                # No order/invoice should be created by just opening the card.
                orders = page.evaluate(
                    "() => fetch('/api/shop/orders', {headers: "
                    "{'X-Telegram-Init-Data': sessionStorage.getItem('adminbot.initData') || '',"
                    "'X-Chat-Id': String(localStorage.getItem('adminbot.active_chat_id') || '')}})"
                    ".then(r => r.json()).then(j => (j.orders || []).length)")
                result = {
                    "scenario": label,
                    "viewport": viewport_name,
                    "card": card_text.replace("\n", " | "),
                    "blocked": blocked,
                    "cta": cta,
                    "disabled": disabled,
                    "tiers": tier_texts,
                    "overflow": overflow,
                    "orders": orders,
                    "errors": errors,
                    "failed": failed,
                }
                results.append(result)
                context.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
    return results


def main():
    all_results = []
    for label, catalog in (("fixed", _fixed_catalog()),
                           ("tiered", _tiered_catalog())):
        all_results.extend(run_scenario(label, catalog))
    ok = True
    for r in all_results:
        if r["errors"] or r["failed"]:
            ok = False
        if r["overflow"]["doc"] > 1 or r["overflow"]["modal"] > 1:
            ok = False
        if r["disabled"]:
            ok = False
        if "Выберите тариф" in r["blocked"]:
            ok = False
        if r["scenario"] == "fixed":
            if r["blocked"] or r["tiers"]:
                ok = False
        else:
            if len(r["tiers"]) < 2 or r["blocked"]:
                ok = False
    print(json.dumps({"ok": ok, "results": all_results}, ensure_ascii=False,
                     indent=2))
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
