#!/usr/bin/env python3
"""Independent rendered acceptance for EPIC-LP-FINAL-RELEASE-01.

Drives the frozen candidate's real web/Mini App (real shop routers, services,
catalog, orders and SQLite state) in Playwright.  Only Telegram Stars/member
delivery, the effect queue/grants, the L1 intent transport, the task-plan
compiler and the chat directory are isolated external boundaries (labelled in
the JSON evidence).

Writes screenshots, network bodies, console/page errors, DB/order state and a
PASS/FAIL matrix.  No product file is modified.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
WT = HERE.parents[3]
OUT = Path(os.environ.get("EXEC_OUT", "/scratch/temp/epic-lp-final/web-46d43fe/rendered"))
BASE = os.environ.get("EXEC_BASE", "http://127.0.0.1:8831")
CANDIDATE = os.environ.get("EXEC_CANDIDATE", "")
TREE = os.environ.get("EXEC_TREE", "")
CHROMIUM = os.environ.get("CHROMIUM_BIN", "/usr/bin/chromium")

META = json.loads((Path(os.environ["EXEC_ROOT"]) / "executor_meta.json").read_text())
CHAT_ID = str(META["chat_id"])
OWNER_ID = int(META["owner_id"])
MEMBER_ID = int(META["member_id"])
OWNER_INIT = META["init_data_owner"]
MEMBER_INIT = META["init_data_member"]

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "screens").mkdir(exist_ok=True)

RESULTS: list[dict] = []
RECORD = {"console": [], "page_errors": [], "network": [], "requests": []}


VISUAL_FINDINGS: list[dict] = []


def check(name: str, condition: bool, detail=None) -> bool:
    RESULTS.append({"check": name, "ok": bool(condition),
                    "detail": detail})
    if not condition:
        print(f"FAIL {name}: {detail}", flush=True)
    return bool(condition)


def state() -> dict:
    return httpx.get(BASE + "/__executor__/state", timeout=20).json()


def order_rows(who: str) -> list[dict]:
    headers = headers_for(who)
    return httpx.get(BASE + "/api/shop/orders", headers=headers,
                     timeout=20).json().get("orders", [])


def headers_for(who: str, chat: str | None = CHAT_ID) -> dict:
    init = OWNER_INIT if who == "owner" else MEMBER_INIT
    out = {"X-Telegram-Init-Data": init}
    if chat is not None:
        out["X-Chat-Id"] = chat
    return out


def latest_order(product: str | None = None,
                 buyer: int | None = None) -> dict | None:
    rows = state()["orders"]
    if product:
        rows = [r for r in rows if r["product_key"] == product]
    if buyer is not None:
        rows = [r for r in rows if int(r["buyer_user_id"]) == int(buyer)]
    if not rows:
        return None
    return max(rows, key=lambda r: str(r.get("created_at") or ""))


def order_count() -> int:
    return len(state()["orders"])


def shot(page, name: str) -> str:
    path = OUT / "screens" / f"{name}.png"
    page.screenshot(path=str(path), full_page=True)
    return str(path)


def boot_context(browser, *, who: str, chat: bool = True,
                 viewport=(1280, 900), mobile=False):
    ctx = browser.new_context(
        viewport={"width": viewport[0], "height": viewport[1]},
        is_mobile=mobile, has_touch=mobile,
        device_scale_factor=1,
    )
    init = OWNER_INIT if who == "owner" else MEMBER_INIT
    boot = """
      try { sessionStorage.setItem('adminbot.initData', %s); } catch (e) {}
    """ % json.dumps(init)
    if chat:
        boot += """
      try { localStorage.setItem('adminbot.active_chat_id', %s); } catch (e) {}
        """ % json.dumps(CHAT_ID)
    ctx.add_init_script(boot)
    page = ctx.new_page()
    page.on("console", lambda msg: RECORD["console"].append(
        {"type": msg.type, "text": msg.text[:500]}))
    page.on("pageerror", lambda exc: RECORD["page_errors"].append(str(exc)))

    def _on_response(resp):
        url = resp.url
        relevant = ("/api/shop/" in url or "/api/access/" in url
                    or "/api/me" in url)
        if not relevant and resp.status < 400:
            return
        body = ""
        try:
            if "json" in (resp.headers.get("content-type") or ""):
                body = resp.text()
        except Exception:      # noqa: BLE001
            body = ""
        body = re.sub(r'(initData|hash)=[^&"\\]+', r"\1=<redacted>", body)
        body = re.sub(r'"payload"\s*:\s*"[^"]*"',
                      '"payload": "<redacted>"', body)
        item = {
            "method": resp.request.method,
            "url": url,
            "status": resp.status,
            "shim": resp.headers.get("x-executor-shim"),
            "request": re.sub(r'"initData"\s*:\s*"[^"]*"',
                              '"initData": "<redacted>"',
                              resp.request.post_data or ""),
            "response": body[:6000],
        }
        if relevant:
            RECORD["network"].append(item)
        else:
            RECORD.setdefault("boot_errors", []).append(item)
    page.on("response", _on_response)
    return ctx, page


def open_shop(page, wait_catalog=True):
    page.goto(BASE + "/#/shop", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("[data-shop-page]", timeout=30000)
    if wait_catalog:
        page.wait_for_function(
            "() => window.__adminbotVm && window.__adminbotVm.shopCatalog",
            timeout=30000)
        page.wait_for_timeout(600)
        # Non-shop admin-app boot calls (memory/config) can emit a transient
        # 403 toast in this isolated stand; wait it out so shop screenshots
        # are not polluted by an unrelated surface.  The requests themselves
        # are recorded in boot_errors.
        try:
            page.wait_for_function(
                "() => !document.querySelectorAll('.toast').length",
                timeout=5500)
        except Exception:       # noqa: BLE001
            pass


def card_text(page, key: str) -> str:
    return page.locator(f'[data-shop-product="{key}"]').inner_text()


def open_product(page, key: str):
    page.locator(f'[data-shop-product="{key}"]').click()
    page.wait_for_selector("[data-shop-checkout]", timeout=15000)
    page.wait_for_timeout(250)


def close_checkout(page):
    if page.locator("[data-shop-checkout]").count():
        page.locator("[data-shop-checkout] .shop-modal__close").click()
        page.wait_for_timeout(300)


def modal_text(page) -> str:
    return page.locator("[data-shop-checkout]").inner_text()


def cta(page) -> str:
    return page.locator("[data-shop-confirm]").inner_text().strip()


def summary_price(page) -> str:
    loc = page.locator("[data-shop-summary-price] strong")
    return loc.inner_text().strip() if loc.count() else ""


def wait_checkout_closed(page):
    page.wait_for_selector("[data-shop-checkout]", state="detached",
                           timeout=20000)


def go_orders(page):
    page.locator('[data-shop-tab="orders"]').click()
    page.wait_for_timeout(1200)


def go_active(page):
    page.locator('[data-shop-tab="active"]').click()
    page.wait_for_timeout(1000)


def orders_text(page) -> str:
    return page.locator('[data-shop-orders]').inner_text()


def refresh_orders(page):
    page.locator('[data-shop-tab="orders"]').click()
    page.wait_for_timeout(400)
    btn = page.locator('[data-shop-orders] .btn-ghost').first
    if btn.count():
        btn.click()
    page.wait_for_timeout(1200)


def order_status(page, order_id: str) -> str:
    for _ in range(3):
        loc = page.locator(f'[data-shop-order="{order_id}"]')
        if loc.count():
            return page.locator(
                f'[data-shop-order="{order_id}"] '
                f'[data-shop-order-status]').inner_text().strip()
        refresh_orders(page)
    return ""


def active_count(page) -> int:
    go_active(page)
    return page.locator('[data-shop-active] .shop-list__row').count()


# ────────────────────────────────────────────────────────────────────────
def scenario_owner_storefront(browser):
    ctx, page = boot_context(browser, who="owner", viewport=(1440, 900))
    try:
        open_shop(page)
        body = page.locator("body").inner_text()
        check("owner.storefront.cards", page.locator(
            "[data-shop-product]").count() == 6)
        check("owner.storefront.no_privilege_words",
              "привилегия владельца" not in body and "Для вас" not in body,
              body[:300])
        for key in ("personality", "task", "avatar", "moderation",
                    "personality_vote", "image_generation"):
            text = card_text(page, key)
            price = page.locator(
                f'[data-shop-product="{key}"] .shop-card__price').inner_text()
            check(f"owner.card.{key}.free", price.strip() == "Бесплатно",
                  price)
            check(f"owner.card.{key}.no_public_price",
                  not re.search(r"\b(10|25|50|100)\s*★", text), text[:200])
        check("owner.storefront.one_cost_label",
              page.locator(".shop-card__price").count() == 6)
        shot(page, "owner-storefront-1440")
        return page
    finally:
        ctx.close()


def scenario_owner_personality(browser):
    ctx, page = boot_context(browser, who="owner")
    try:
        open_shop(page)
        before = order_count()
        open_product(page, "personality")
        mtext = modal_text(page)
        check("owner.personality.summary_free",
              summary_price(page) == "Бесплатно", summary_price(page))
        check("owner.personality.no_public_price",
              not re.search(r"\b(10|25|50)\s*★", mtext), mtext[:300])
        check("owner.personality.cta",
              cta(page) == "Изменить личность", cta(page))
        check("owner.personality.no_stars_footer",
              "Stars" not in mtext and "Оплата" not in mtext, mtext[:300])
        shot(page, "owner-personality-modal")
        page.locator("[data-shop-personality-text]").fill(
            "Говори кратко и по делу.")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1200)
        order = latest_order("personality", buyer=OWNER_ID)
        check("owner.personality.order", order is not None)
        if order:
            check("owner.personality.admin_bypass",
                  order["financial_state"] == "admin_bypass", order)
            check("owner.personality.no_payment",
                  order["payment"] is None, order)
            check("owner.personality.actual_zero",
                  (order["quote"] or {}).get("actual_price_xtr") == 0, order)
            check("owner.personality.no_invoice",
                  not any(i for i in state()["invoices"]
                          if i.get("payload", "").find(order["order_id"]) >= 0),
                  "no invoice")
        check("owner.personality.order_count", order_count() == before + 1,
              (before, order_count()))
        go_orders(page)
        check("owner.personality.status_launched",
              "Запущено" in orders_text(page), orders_text(page)[:300])
        go_active(page)
        check("owner.personality.active_count",
              "Переписать личность" in page.locator(
                  "[data-shop-active]").inner_text())
        shot(page, "owner-personality-orders")
    finally:
        ctx.close()


def scenario_owner_task_generation(browser):
    ctx, page = boot_context(browser, who="owner")
    try:
        open_shop(page)
        open_product(page, "task")
        check("owner.task.cta", cta(page) == "Запустить поручение", cta(page))
        check("owner.task.free", summary_price(page) == "Бесплатно",
              summary_price(page))
        page.locator("[data-shop-task-text]").fill("Напомни полить цветы в 18:00")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(800)
        order = latest_order("task", buyer=OWNER_ID)
        check("owner.task.order", order is not None and
              order["financial_state"] == "admin_bypass", order)

        open_shop(page)
        open_product(page, "image_generation")
        check("owner.image.cta", cta(page) == "Получить пакет", cta(page))
        check("owner.image.free", summary_price(page) == "Бесплатно",
              summary_price(page))
        check("owner.image.no_public_price",
              "100" not in modal_text(page), modal_text(page)[:200])
        page.locator("[data-shop-target-prompt]").fill("Тестовый кролик")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(800)
        order = latest_order("image_generation", buyer=OWNER_ID)
        check("owner.image.order", order is not None and
              order["financial_state"] == "admin_bypass", order)
        check("owner.image.no_invoice",
              not any(i for i in state()["invoices"]), state()["invoices"])
    finally:
        ctx.close()


def scenario_owner_avatar_modal(browser):
    ctx, page = boot_context(browser, who="owner")
    try:
        open_shop(page)
        open_product(page, "avatar")
        check("owner.avatar.cta", cta(page) == "Установить аватар", cta(page))
        check("owner.avatar.free", summary_price(page) == "Бесплатно",
              summary_price(page))
        check("owner.avatar.no_public_price",
              not re.search(r"\b(5|15)\s*★", modal_text(page)),
              modal_text(page)[:300])
        shot(page, "owner-avatar-modal")
    finally:
        ctx.close()


def _intake_preview(page, product: str, text: str):
    open_product(page, product)
    field = ("[data-shop-moderation-text]" if product == "moderation"
             else "[data-shop-vote-text]")
    page.locator(field).fill(text)
    page.locator("[data-shop-confirm]").click()
    page.wait_for_selector("[data-shop-intake-preview]", timeout=30000)
    page.wait_for_timeout(400)


def scenario_owner_votes(browser):
    ctx, page = boot_context(browser, who="owner")
    try:
        open_shop(page)
        _intake_preview(page, "moderation", "Заткнуть u5005 на час")
        preview = page.locator("[data-shop-intake-preview]").inner_text()
        check("owner.moderation.preview_free", "Бесплатно" in preview, preview)
        check("owner.moderation.preview_no_public",
              not re.search(r"\b25\s*[★⭐]", preview), preview)
        check("owner.moderation.preview_no_finance_words",
              not re.search(r"Stars|оплат|возврат|Бесплатный запуск",
                            preview, re.I), preview)
        check("owner.moderation.cta",
              cta(page) == "Начать голосование", cta(page))
        shot(page, "owner-moderation-preview")
        before = order_count()
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1200)
        order = latest_order("moderation", buyer=OWNER_ID)
        check("owner.moderation.order", order is not None)
        if order:
            check("owner.moderation.admin_bypass",
                  order["financial_state"] == "admin_bypass", order)
            check("owner.moderation.no_invoice",
                  not any(order["order_id"] in (i.get("payload") or "")
                          for i in state()["invoices"]),
                  state()["invoices"])
            check("owner.moderation.no_ledger",
                  state()["ledger"].get(order["order_id"], []) == [],
                  state()["ledger"].get(order["order_id"]))
        check("owner.moderation.notice",
              "Голосование начинается." in page.locator(
                  "[data-shop-notice]").inner_text()
              if page.locator("[data-shop-notice]").count() else True,
              "notice")
        check("owner.moderation.count", order_count() == before + 1)

        open_shop(page)
        _intake_preview(page, "personality_vote",
                        "Предложи новую личность: говори коротко")
        preview = page.locator("[data-shop-intake-preview]").inner_text()
        check("owner.vote.preview_free", "Бесплатно" in preview, preview)
        check("owner.vote.no_public", not re.search(r"\b25\s*[★⭐]", preview),
              preview)
        check("owner.vote.cta", cta(page) == "Начать голосование", cta(page))
        shot(page, "owner-vote-preview")
        before = order_count()
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1000)
        order = latest_order("personality_vote", buyer=OWNER_ID)
        check("owner.vote.order", order is not None and
              order["financial_state"] == "admin_bypass", order)
        check("owner.vote.count", order_count() == before + 1)
    finally:
        ctx.close()


def scenario_member_storefront_paid(browser):
    ctx, page = boot_context(browser, who="member")
    try:
        open_shop(page)
        body = page.locator("body").inner_text()
        check("member.storefront.no_owner_words",
              "привилегия владельца" not in body and "Для вас" not in body)
        prices = {}
        for key in ("personality", "moderation", "personality_vote",
                    "image_generation", "task"):
            prices[key] = page.locator(
                f'[data-shop-product="{key}"] .shop-card__price').inner_text().strip()
        check("member.card.personality_from",
              re.match(r"от\s+10\s*★", prices["personality"]) is not None,
              prices)
        check("member.card.moderation_from",
              re.match(r"от\s+25\s*★", prices["moderation"]) is not None,
              prices)
        check("member.card.image_100", "100" in prices["image_generation"],
              prices)
        check("member.card.task_free", prices["task"] == "Бесплатно", prices)
        shot(page, "member-storefront-1440")

        open_product(page, "personality")
        # pick 6h / 25
        tiers = page.locator("[data-shop-tier]")
        target = None
        for i in range(tiers.count()):
            if "25" in tiers.nth(i).inner_text():
                target = tiers.nth(i)
                break
        check("member.personality.tier25", target is not None)
        if target:
            target.click()
            page.wait_for_timeout(400)
        check("member.personality.price25", "25" in summary_price(page),
              summary_price(page))
        check("member.personality.cta",
              cta(page) == "Оплатить 25 ★", cta(page))
        check("member.personality.stars_footer",
              "Telegram Stars" in modal_text(page), modal_text(page)[:300])
        page.locator("[data-shop-personality-text]").fill(
            "Платная личность: краткая речь.")
        before_orders = order_count()
        before_invoices = len(state()["invoices"])
        shot(page, "member-personality-modal")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1200)
        order = latest_order("personality", buyer=MEMBER_ID)
        check("member.personality.order", order is not None)
        if order:
            check("member.personality.awaiting",
                  order["status"] == "awaiting_payment", order)
            check("member.personality.no_payment",
                  order["payment"] is None, order)
        check("member.personality.invoice_count",
              len(state()["invoices"]) == before_invoices + 1)
        go_orders(page)
        check("member.personality.status_waiting",
              "Ожидаю оплату" in orders_text(page), orders_text(page)[:300])

        open_shop(page)
        open_product(page, "image_generation")
        check("member.image.pack_cta",
              cta(page) == "Купить 5 генераций за 100 ★", cta(page))
        check("member.image.price100", "100" in summary_price(page),
              summary_price(page))
        shot(page, "member-image-pack-modal")
        page.locator("[data-shop-target-prompt]").fill("Пакет генераций")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1000)
        order = latest_order("image_generation", buyer=MEMBER_ID)
        check("member.image.order", order is not None and
              order["status"] == "awaiting_payment", order)
        check("member.image.count", order_count() == before_orders + 2)
    finally:
        ctx.close()


def scenario_member_moderation_paid(browser):
    ctx, page = boot_context(browser, who="member")
    try:
        open_shop(page)
        _intake_preview(page, "moderation", "Заткнуть u5005 на час")
        preview = page.locator("[data-shop-intake-preview]").inner_text()
        check("member.moderation.price25", re.search(r"25\s*[★⭐]", preview),
              preview)
        check("member.moderation.cta", cta(page) == "Оплатить 25 ★", cta(page))
        # Record the actual server star codepoint: the self-hosted app font
        # has U+2605 but not U+2B50, so a U+2B50 price renders as a tofu box
        # in the card while the CTA shows ★.  This is a visual-scope finding,
        # not a functional failure of the checkout.
        for item in reversed(RECORD["network"]):
            if item["url"].endswith("/api/shop/describe"):
                try:
                    pv = (json.loads(item["response"]).get("preview") or {})
                except Exception:       # noqa: BLE001
                    pv = {}
                price_text = str(pv.get("price_text") or "")
                codes = [hex(ord(ch)) for ch in price_text if ch in "★⭐"]
                if codes:
                    VISUAL_FINDINGS.append({
                        "id": "intake-price-star-glyph",
                        "severity": "visual-minor",
                        "observed": price_text,
                        "codepoints": codes,
                        "evidence": "screens/member-moderation-preview.png",
                        "detail": ("Server preview price uses U+2B50 (⭐) "
                                   "while the self-hosted app font renders "
                                   "only U+2605 (★); the preview card and "
                                   "tier buttons show a missing-glyph box, "
                                   "but the CTA shows ★. One price should "
                                   "use one glyph."),
                    })
                break
        shot(page, "member-moderation-preview")
        before_invoices = len(state()["invoices"])
        before_orders = order_count()
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1200)
        order = latest_order("moderation", buyer=MEMBER_ID)
        check("member.moderation.order", order is not None)
        if order:
            check("member.moderation.awaiting",
                  order["status"] == "awaiting_payment", order)
            check("member.moderation.no_payment", order["payment"] is None,
                  order)
        check("member.moderation.invoice",
              len(state()["invoices"]) == before_invoices + 1)
        check("member.moderation.count",
              order_count() == before_orders + 1)
    finally:
        ctx.close()


def scenario_intake_unavailable(browser):
    ctx, page = boot_context(browser, who="owner")
    try:
        httpx.post(BASE + "/__executor__/intake", json={"enabled": False},
                   timeout=10)
        open_shop(page)
        open_product(page, "moderation")
        page.locator("[data-shop-moderation-text]").fill(
            "Заткнуть u5005 на час")
        page.locator("[data-shop-confirm]").click()
        page.wait_for_timeout(1800)
        text = page.locator("[data-shop-checkout]").inner_text()
        check("owner.intake_unavailable.mentioned",
              "недоступно" in text.lower() or "не удалось" in text.lower(),
              text[:400])
        check("owner.intake_unavailable.no_money_words",
              not re.search(r"Звёзд|звезд|оплат|счёт|счет|возврат|Платная",
                            text, re.I), text[:400])
        shot(page, "owner-intake-unavailable")
    finally:
        ctx.close()
        httpx.post(BASE + "/__executor__/intake", json={"enabled": True},
                   timeout=10)


def scenario_intake_unavailable_paid(browser):
    ctx, page = boot_context(browser, who="member")
    try:
        httpx.post(BASE + "/__executor__/intake", json={"enabled": False},
                   timeout=10)
        open_shop(page)
        open_product(page, "moderation")
        page.locator("[data-shop-moderation-text]").fill(
            "Заткнуть u5005 на час")
        page.locator("[data-shop-confirm]").click()
        page.wait_for_timeout(1800)
        text = page.locator("[data-shop-checkout]").inner_text()
        check("member.intake_unavailable.no_debit",
              "Звёзды не списаны" in text or "Звёзды не списывались" in text,
              text[:400])
        shot(page, "member-intake-unavailable")
    finally:
        ctx.close()
        httpx.post(BASE + "/__executor__/intake", json={"enabled": True},
                   timeout=10)


def scenario_stale_fingerprint(browser):
    """Real preview -> global price change -> old confirm must not order."""
    # change moderation global tier 1h to 40 via the real admin endpoint
    admin_body = {
        "pricing_mode": "tiers",
        "tiers": [
            {"duration_seconds": 3600, "price_xtr": 25, "label": "1 час"},
            {"duration_seconds": 86400, "price_xtr": 100, "label": "24 часа"},
        ],
    }
    url = BASE + "/api/shop/admin/catalog/moderation"
    # ensure the known 25★ starting state (previous scenarios do not change it)
    httpx.post(url, headers=headers_for("owner", chat=None), json=admin_body,
               timeout=30)
    ctx, page = boot_context(browser, who="member")
    try:
        open_shop(page)
        _intake_preview(page, "moderation", "Заткнуть u5005 на час")
        first = page.locator("[data-shop-intake-preview]").inner_text()
        check("stale.initial_price25", "25" in first, first)
        before_orders = order_count()
        before_invoices = len(state()["invoices"])
        # material change: global price 35
        httpx.post(url, headers=headers_for("owner", chat=None), json={
            "pricing_mode": "tiers",
            "tiers": [
                {"duration_seconds": 3600, "price_xtr": 35, "label": "1 час"},
                {"duration_seconds": 86400, "price_xtr": 100,
                 "label": "24 часа"},
            ],
        }, timeout=30)
        page.locator("[data-shop-confirm]").click()
        page.wait_for_timeout(2500)
        second = page.locator("[data-shop-intake-preview]").inner_text()
        check("stale.no_order_before_reconfirm", order_count() == before_orders,
              (before_orders, order_count()))
        check("stale.no_invoice_before_reconfirm",
              len(state()["invoices"]) == before_invoices)
        check("stale.fresh_preview_price35", "35" in second, second)
        notice = page.locator("[data-shop-checkout]").inner_text()
        check("stale.change_explained",
              "изменились" in notice.lower() or "обновл" in notice.lower(),
              notice[:400])
        shot(page, "member-stale-refresh")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1200)
        order = latest_order("moderation", buyer=MEMBER_ID)
        check("stale.reconfirm_order", order is not None)
        if order:
            check("stale.reconfirm_price35",
                  (order["quote"] or {}).get("actual_price_xtr") == 35, order)
    finally:
        ctx.close()
        # restore moderation price 25
        httpx.post(url, headers=headers_for("owner", chat=None), json={
            "pricing_mode": "tiers",
            "tiers": [
                {"duration_seconds": 3600, "price_xtr": 25, "label": "1 час"},
                {"duration_seconds": 86400, "price_xtr": 100,
                 "label": "24 часа"},
            ],
        }, timeout=30)


def scenario_admin_checkout(browser):
    ctx, page = boot_context(browser, who="owner")
    try:
        open_shop(page)
        page.locator("[data-shop-admin-open]").click()
        page.wait_for_selector("[data-shop-admin]", timeout=20000)
        page.wait_for_timeout(1200)
        row = page.locator('[data-shop-admin-product="personality"]')
        row.locator("[data-shop-admin-test]").click()
        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
        mtext = modal_text(page)
        check("admin_checkout.banner_once",
              mtext.count("При административном запуске Stars не списываются.") == 1,
              mtext[:500])
        check("admin_checkout.one_price",
              summary_price(page) == "Бесплатно", summary_price(page))
        check("admin_checkout.cta",
              cta(page) == "Изменить личность", cta(page))
        shot(page, "admin-checkout-personality")
        invoices_before = len(state()["invoices"])
        page.locator("[data-shop-personality-text]").fill(
            "Административный тест: краткая речь.")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1200)
        order = latest_order("personality", buyer=OWNER_ID)
        check("admin_checkout.order_admin_bypass",
              order is not None and order["financial_state"] == "admin_bypass",
              order)
        check("admin_checkout.no_fake_payment",
              order is not None and order["payment"] is None, order)
        check("admin_checkout.no_invoice",
              len(state()["invoices"]) == invoices_before)
    finally:
        ctx.close()


def scenario_session_payload(browser):
    ctx, page = boot_context(browser, who="member")
    try:
        open_shop(page)
        _intake_preview(page, "moderation", "Заткнуть u5005 на час")
        # find session id from the last describe response
        sid = None
        for item in reversed(RECORD["network"]):
            if item["url"].endswith("/api/shop/describe"):
                try:
                    sid = json.loads(item["response"]).get("session_id")
                except Exception:       # noqa: BLE001
                    pass
                break
        check("session.found", bool(sid))
        if sid:
            resp = httpx.get(
                BASE + f"/api/shop/session/{sid}",
                headers=headers_for("member"), timeout=20)
            check("session.http_ok", resp.status_code == 200, resp.status_code)
            payload = resp.json()
            preview = payload.get("preview") or {}
            for internal in ("material", "previous", "vote_rules"):
                check(f"session.no_{internal}", internal not in preview,
                      sorted(preview.keys()))
            check("session.fingerprint",
                  bool(preview.get("fingerprint")), preview.get("fingerprint"))
            check("session.policy_material_id",
                  bool(preview.get("policy_material_id")),
                  preview.get("policy_material_id"))
            (OUT / "session-payload.json").write_text(
                json.dumps(resp.json(), ensure_ascii=False, indent=2),
                encoding="utf-8")
    finally:
        ctx.close()


def scenario_execution_status(browser):
    ctx, page = boot_context(browser, who="owner")
    try:
        open_shop(page)
        # free personality already exists; make a new one for clean transition
        open_product(page, "personality")
        page.locator("[data-shop-personality-text]").fill(
            "Выполнение: статус тест.")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1000)
        order = latest_order("personality", buyer=OWNER_ID)
        check("exec.free_order", order is not None)
        if not order:
            return
        oid = order["order_id"]
        refresh_orders(page)
        check("exec.authorized_label",
              "Запущено" in order_status(page, oid), order_status(page, oid))
        active_before = active_count(page)
        check("exec.active_includes", active_before >= 1, active_before)
        httpx.post(BASE + "/__executor__/start", json={"order_id": oid},
                   timeout=20)
        refresh_orders(page)
        check("exec.executing_label",
              "Выполняется" in order_status(page, oid),
              order_status(page, oid))
        httpx.post(BASE + "/__executor__/deliver", json={"order_id": oid},
                   timeout=20)
        refresh_orders(page)
        check("exec.delivered_label",
              "Выполнено" in order_status(page, oid), order_status(page, oid))
        active_after = active_count(page)
        check("exec.active_excludes_delivered", active_after == active_before - 1,
              (active_before, active_after))
    finally:
        ctx.close()


def scenario_paid_execution(browser):
    """Paid order: real payment boundary -> executing/delivered labels."""
    ctx, page = boot_context(browser, who="member")
    try:
        open_shop(page)
        open_product(page, "personality")
        tiers = page.locator("[data-shop-tier]")
        for i in range(tiers.count()):
            if "25" in tiers.nth(i).inner_text():
                tiers.nth(i).click()
                break
        page.wait_for_timeout(300)
        page.locator("[data-shop-personality-text]").fill(
            "Платный статус: тест.")
        page.locator("[data-shop-confirm]").click()
        wait_checkout_closed(page)
        page.wait_for_timeout(1000)
        order = latest_order("personality", buyer=MEMBER_ID)
        check("paid_exec.order", order is not None and
              order["status"] == "awaiting_payment", order)
        if not order:
            return
        oid = order["order_id"]
        pay = httpx.post(BASE + "/__executor__/pay", json={"order_id": oid},
                         timeout=30).json()
        check("paid_exec.payment_boundary", pay.get("ok") is True, pay)
        refresh_orders(page)
        check("paid_exec.paid_label",
              "Оплачено" in order_status(page, oid), order_status(page, oid))
        httpx.post(BASE + "/__executor__/start", json={"order_id": oid},
                   timeout=20)
        refresh_orders(page)
        status = order_status(page, oid)
        check("paid_exec.executing_label", "Выполняется" in status, status)
        check("paid_exec.not_paid_while_executing",
              "Оплачено" not in status, status)
        httpx.post(BASE + "/__executor__/deliver", json={"order_id": oid},
                   timeout=20)
        refresh_orders(page)
        check("paid_exec.delivered_label",
              "Выполнено" in order_status(page, oid), order_status(page, oid))
        shot(page, "member-paid-execution")
    finally:
        ctx.close()


def scenario_admin_ui(browser):
    """Admin UI in global scope (the real global-save path)."""
    ctx, page = boot_context(browser, who="owner", chat=False,
                             viewport=(1440, 900))
    try:
        open_shop(page)
        page.locator("[data-shop-admin-open]").click()
        page.wait_for_selector("[data-shop-admin]", timeout=20000)
        page.wait_for_timeout(1500)
        check("admin_ui.scope_global",
              "Весь бот" in page.locator(
                  "[data-shop-admin-scope]").inner_text())
        row = page.locator('[data-shop-admin-product="personality"]')
        check("admin_ui.row_present", row.count() == 1)
        source = row.locator(".shop-table__scope").inner_text()
        check("admin_ui.inheritance_source",
              "глобаль" in source.lower(), source)
        row.locator("button", has_text="Настроить").click()
        page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
        page.wait_for_timeout(400)
        check("admin_ui.editor_scope",
              "Весь бот" in page.locator(
                  "[data-shop-admin-editor-scope]").inner_text())
        # switch to fixed 77
        page.locator('[data-shop-admin-mode="fixed"]').click()
        page.wait_for_timeout(200)
        price = page.locator("[data-shop-admin-price]")
        price.fill("77")
        page.wait_for_timeout(200)
        shot(page, "admin-editor-personality")
        page.locator("[data-shop-admin-save]").click()
        page.wait_for_timeout(1800)
        check("admin_ui.save_notice",
              "Настройки сохранены." in page.locator(
                  "[data-shop-admin]").inner_text(),
              page.locator("[data-shop-admin]").inner_text()[:400])
        # reopen and verify persisted
        row = page.locator('[data-shop-admin-product="personality"]')
        row.locator("button", has_text="Настроить").click()
        page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
        page.wait_for_timeout(400)
        val = page.locator("[data-shop-admin-price]").input_value()
        check("admin_ui.reopen_price77", val == "77", val)
        page.locator("[data-shop-admin-cancel]").click()
        page.wait_for_timeout(300)
        cat = httpx.get(BASE + "/api/shop/catalog",
                        headers=headers_for("owner", chat=None),
                        timeout=20).json()
        prod = {p["key"]: p for p in cat["products"]}["personality"]
        check("admin_ui.server_price77", prod.get("price_xtr") == 77,
              prod.get("price_xtr"))
        # error state: invalid huge price
        row = page.locator('[data-shop-admin-product="personality"]')
        row.locator("button", has_text="Настроить").click()
        page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
        page.locator("[data-shop-admin-price]").fill("-5")
        page.locator("[data-shop-admin-save]").click()
        page.wait_for_timeout(800)
        editor_open = page.locator("[data-shop-admin-editor]").count() > 0
        check("admin_ui.error_stays_open", editor_open)
        if editor_open:
            editor_text = page.locator(
                "[data-shop-admin-editor]").inner_text()
            check("admin_ui.error_shown",
                  page.locator("[data-shop-admin-price-error]").count() > 0
                  or "цен" in editor_text.lower(), editor_text[:400])
            shot(page, "admin-editor-error")
            page.locator("[data-shop-admin-cancel]").click()
            page.wait_for_timeout(400)
            if page.locator("[data-shop-admin-leave]").count():
                page.locator("[data-shop-admin-leave-discard]").click()
                page.wait_for_timeout(400)
        # empty orders tab (filters) and long values sanity
        page.locator('[data-shop-admin-tab="orders"]').click()
        page.wait_for_timeout(1200)
        check("admin_ui.orders_renders",
              page.locator("[data-shop-admin-orders]").count() == 1)
        page.locator('[data-shop-admin-tab="products"]').click()
        page.wait_for_timeout(400)
        # restore tiers via the real endpoint (cleanup of the test scope)
    finally:
        # Restore the global catalog after the save/reopen/error checks so a
        # failed assertion cannot leak a test price into later scenarios.
        try:
            httpx.post(BASE + "/api/shop/admin/catalog/personality",
                       headers=headers_for("owner", chat=None), json={
                           "pricing_mode": "tiers",
                           "tiers": [
                               {"duration_seconds": 3600, "price_xtr": 10,
                                "label": "1 час"},
                               {"duration_seconds": 21600, "price_xtr": 25,
                                "label": "6 часов"},
                               {"duration_seconds": 86400, "price_xtr": 50,
                                "label": "24 часа"},
                           ],
                       }, timeout=30)
        except Exception:       # noqa: BLE001 — cleanup is best effort
            pass
        ctx.close()


def scenario_sizes(browser):
    for label, w, h, mobile in (
            ("desktop-1440", 1440, 900, False),
            ("desktop-1280", 1280, 900, False),
            ("mobile-390-portrait", 390, 844, True),
            ("mobile-360-portrait", 360, 740, True),
            ("mobile-844-landscape", 844, 390, True)):
        ctx, page = boot_context(browser, who="member", viewport=(w, h),
                                 mobile=mobile)
        try:
            open_shop(page)
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth - "
                "document.documentElement.clientWidth")
            check(f"sizes.{label}.no_horizontal_scroll", overflow <= 1,
                  overflow)
            shot(page, f"member-storefront-{label}")
            # modal on mobile
            open_product(page, "personality")
            m_overflow = page.evaluate(
                "() => { var p=document.querySelector('[data-shop-checkout] "
                ".shop-modal__panel'); return p ? p.scrollWidth - p.clientWidth "
                ": -1; }")
            check(f"sizes.{label}.modal_no_overflow", m_overflow <= 1,
                  m_overflow)
            shot(page, f"member-personality-{label}")
        finally:
            ctx.close()


def main() -> int:
    run_started = datetime.now(timezone.utc).isoformat()
    # candidate binding
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=WT,
                                   text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"],
                                   cwd=WT, text=True).strip()
    code_ok = subprocess.run(
        ["git", "diff", "--quiet", CANDIDATE, "HEAD", "--", ".",
         ":(exclude)evidence/epic-lp-final-release"], cwd=WT).returncode == 0
    binding = {
        "worktree_head": head,
        "worktree_tree": tree,
        "candidate": CANDIDATE,
        "candidate_tree": TREE,
        "product_code_matches_candidate": code_ok,
        "started_at": run_started,
        "base_url": BASE,
        "stack": {
            "real": ["web.app.create_app", "web/api/shop.py",
                     "web/api/shop_votes.py", "ShopPaymentService",
                     "ShopModerationIntake", "OrderService",
                     "SQLiteShopStore", "ShopVoteStore",
                     "ShopConfigResolver", "ShopCatalog"],
            "isolated_boundaries": [
                "Telegram Bot API invoice/member/delivery (fake bot)",
                "Stars successful-payment result injected through the real "
                "handle_successful_payment boundary (no real spend)",
                "effect queue/grants", "L1 intent transport (frozen typed "
                "payload; no model key in this container)",
                "task-plan compiler (deterministic planner stub)",
                "test-supergroup chat directory (/api/access/* boot shim, "
                "X-Executor-Shim: access-boot)",
            ],
        },
    }
    (OUT / "candidate-binding.json").write_text(
        json.dumps(binding, ensure_ascii=False, indent=2), encoding="utf-8")
    if not code_ok:
        print("REFUSING: product code is not the frozen candidate")
        return 2

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=CHROMIUM,
                                     args=["--no-sandbox"])
        steps = [
            ("owner_storefront", scenario_owner_storefront),
            ("owner_personality", scenario_owner_personality),
            ("owner_task_generation", scenario_owner_task_generation),
            ("owner_avatar_modal", scenario_owner_avatar_modal),
            ("owner_votes", scenario_owner_votes),
            ("member_storefront_paid", scenario_member_storefront_paid),
            ("member_moderation_paid", scenario_member_moderation_paid),
            ("session_payload", scenario_session_payload),
            ("execution_status", scenario_execution_status),
            ("paid_execution", scenario_paid_execution),
            ("intake_unavailable", scenario_intake_unavailable),
            ("intake_unavailable_paid", scenario_intake_unavailable_paid),
            ("stale_fingerprint", scenario_stale_fingerprint),
            ("admin_checkout", scenario_admin_checkout),
            ("admin_ui", scenario_admin_ui),
            ("sizes", scenario_sizes),
        ]
        only = os.environ.get("EXEC_ONLY", "").strip()
        if only:
            steps = [s for s in steps if s[0] == only]
        try:
            for name, fn in steps:
                try:
                    fn(browser)
                except Exception as exc:      # noqa: BLE001 — keep matrix
                    import traceback
                    RESULTS.append({
                        "check": f"scenario.{name}.exception",
                        "ok": False,
                        "detail": f"{exc.__class__.__name__}: {exc}",
                        "traceback": traceback.format_exc()[-3000:],
                    })
                    print(f"EXCEPTION {name}: {exc}", flush=True)
                    print(traceback.format_exc()[-3000:], flush=True)
        finally:
            browser.close()

    summary = {
        "binding": binding,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "checks_total": len(RESULTS),
        "checks_passed": sum(1 for r in RESULTS if r["ok"]),
        "checks_failed": [r for r in RESULTS if not r["ok"]],
        "results": RESULTS,
        "executor_state_final": state(),
        "console": RECORD["console"],
        "page_errors": RECORD["page_errors"],
        "network": RECORD["network"],
        "boot_errors": RECORD.get("boot_errors", []),
        "visual_findings": VISUAL_FINDINGS,
        "visual_ok": not VISUAL_FINDINGS,
    }
    (OUT / "rendered-run.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"total": summary["checks_total"],
                      "passed": summary["checks_passed"],
                      "failed": len(summary["checks_failed"])},
                     ensure_ascii=False))
    return 0 if summary["checks_failed"] == [] else 1


if __name__ == "__main__":
    raise SystemExit(main())
