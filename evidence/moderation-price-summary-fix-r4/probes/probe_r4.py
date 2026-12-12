"""COMPOSITION-F1-r3 builder probe — real rendered formal tier selection.

Real frozen FastAPI app + real PostgreSQL ConfigCache/scoped price + real
SQLite order/ledger + real ShopModerationIntake/ShopPaymentService/OrderService.
Only the external Telegram transport and deterministic intent payload are
doubles.  The probe drives the rendered Mini App: click a tariff row, inspect
the new server preview/price/duration/fingerprint, then explicitly confirm.

Oracle reads every price-bearing field of the consent card (all tariff rows,
"Цена тарифа", "Стоимость", "После оплаты/запуска", the Stars/free note, the
preview text and the CTA), and the real SQLite orders/invoices.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RUN = Path(__file__).resolve().parent
OUT = Path(os.environ.get("OUT_DIR", str(RUN / "artifacts" / "ui")))
SHOTS = OUT / "screens"
SHOTS.mkdir(parents=True, exist_ok=True)
BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8919")
os.environ.setdefault("CANDIDATE_DIR", str(RUN / "candidate"))
sys.path.insert(0, str(RUN))
import harness  # noqa: E402

CHAT = harness.CHAT_ID
ADMIN = harness.ADMIN_ID
BUYER = harness.USER_ID
OTHER = harness.LOCAL_ADMIN_ID
DB_PATH = harness.DB_PATH
INVOICES = harness.INVOICES_JSONL

records: list[dict] = []
console: list[str] = []
failed_req: list[str] = []
wire: list[dict] = []


def check(cid: str, ok: bool, expected, actual, **extra) -> None:
    rec = {"id": cid, "pass": bool(ok), "expected": expected,
           "actual": actual, **extra}
    records.append(rec)
    print(("PASS " if ok else "FAIL ") + cid, "|",
          json.dumps(actual, ensure_ascii=False)[:600])


def http(path: str, user_id: int, body=None, chat=CHAT, method=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={**harness.headers(user_id, chat),
                 "Content-Type": "application/json"},
        method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw[:800]


def admin_reset_api() -> dict:
    st, body = http("/api/shop/admin/catalog/moderation", ADMIN,
                    {"mode": "inherit"}, chat=CHAT)
    return {"status": st, "body": body if st != 200 else body.get("product")}


def orders(user_id: int) -> list[dict]:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(
            "SELECT order_id,status,product_key,quote_json,payment_json,"
            "authorization_ref, financial_state FROM shop_orders "
            "WHERE buyer_user_id=? ORDER BY created_at", (user_id,)).fetchall()]
    finally:
        con.close()


def invoice_count() -> int:
    if not INVOICES.exists():
        return 0
    return sum(1 for _ in INVOICES.open(encoding="utf-8"))


def init_script(init_data: str, chat_id: int, active_chat: bool = True) -> str:
    lc = ("try { localStorage.setItem('adminbot.active_chat_id', '%s'); } "
          "catch (e) {}" % chat_id) if active_chat else ""
    return f"""
      (() => {{
        try {{ sessionStorage.setItem('adminbot.initData', {json.dumps(init_data)}); }} catch (e) {{}}
        {lc}
        window.Telegram = window.Telegram || {{}};
        window.Telegram.WebApp = {{
          initData: {json.dumps(init_data)}, initDataUnsafe: {{}},
          ready: function () {{}}, expand: function () {{}},
          close: function () {{}}, enableClosingConfirmation: function () {{}},
          disableClosingConfirmation: function () {{}},
          onEvent: function () {{}}, offEvent: function () {{}},
          sendData: function () {{}}, openTelegramLink: function () {{}},
          openLink: function () {{}}, showAlert: function () {{}},
          HapticFeedback: {{ impactOccurred: function () {{}},
                            notificationOccurred: function () {{}},
                            selectionChanged: function () {{}} }},
          themeParams: {{}}, colorScheme: 'dark',
          viewportHeight: window.innerHeight,
          viewportStableHeight: window.innerHeight,
          isExpanded: true, platform: 'android', version: '7.0'
        }};
      }})();
    """


def new_context(browser, user_id: int, *, width=1440, height=1000,
                mobile=False, tag="ctx", active_chat=True):
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              device_scale_factor=3 if mobile else 1,
                              is_mobile=mobile, has_touch=mobile)
    ctx.add_init_script(init_script(harness.make_init_data(user_id), CHAT,
                                    active_chat=active_chat))
    page = ctx.new_page()
    page.on("console", lambda m: console.append(f"{tag}:{m.type}:{m.text}")
            if m.type == "error" else None)
    page.on("requestfailed", lambda r: failed_req.append(
        f"{tag}:{r.method} {r.url} {r.failure}"))
    page.on("dialog", lambda d: d.accept())
    page.on("response", lambda r: _capture(tag, r))
    return ctx, page


def _capture(tag: str, response) -> None:
    url = response.url
    if not any(k in url for k in ("/api/shop/describe", "/api/shop/duration",
                                  "/api/shop/confirm",
                                  "/api/shop/admin/catalog/",
                                  "/api/shop/catalog")):
        return
    try:
        entry = {"tag": tag, "url": url.split("?")[0], "status": response.status}
        try:
            entry["body"] = response.json()
        except Exception:
            pass
        wire.append(entry)
    except Exception:
        pass


def load_shop(page, *, want_admin=False) -> None:
    page.goto(BASE + "/web/#/shop", wait_until="domcontentloaded")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("[data-shop-page]", timeout=40000)
    if want_admin:
        page.wait_for_selector("[data-shop-admin-open]", timeout=40000)


def open_admin(page) -> None:
    load_shop(page, want_admin=True)
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-products]", timeout=40000)
    page.wait_for_function(
        "() => !document.querySelector('[data-shop-admin-loading]')",
        timeout=40000)


def set_scope(page, chat_id) -> None:
    if not page.url.startswith(BASE):
        page.goto(BASE + "/web/#/shop", wait_until="domcontentloaded")
    page.evaluate("(c) => { if (c) localStorage.setItem("
                  "'adminbot.active_chat_id', String(c)); else "
                  "localStorage.removeItem('adminbot.active_chat_id'); }",
                  chat_id)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("[data-shop-page]", timeout=40000)


def open_editor(page) -> dict:
    open_admin(page)
    scope = page.locator("[data-shop-admin-scope]").inner_text()
    row = page.locator('[data-shop-admin-product="moderation"]')
    row.get_by_role("button", name="Настроить").click()
    page.wait_for_selector("[data-shop-admin-editor]", timeout=20000)
    return {"scope": scope}


def set_tier_price(page, price: int) -> dict:
    price_input = page.locator("[data-shop-tier-price]").first
    price_input.fill(str(price))
    price_input.dispatch_event("input")
    page.wait_for_timeout(250)
    page.locator("[data-shop-admin-save]").click()
    page.wait_for_function(
        "() => !document.querySelector('[data-shop-admin-editor]')",
        timeout=30000)
    page.wait_for_selector("[data-shop-admin-notice]", timeout=20000)
    return {"notice": page.locator("[data-shop-admin-notice]").inner_text()}


def set_tier_duration_price(page, *, tier_id="d1", value=3, unit="days",
                            price=120) -> dict:
    row = page.locator('[data-shop-tier-row="%s"]' % tier_id)
    dur = row.locator("[data-shop-tier-duration]")
    dur.fill(str(value))
    dur.dispatch_event("input")
    page.wait_for_timeout(150)
    unit_sel = row.locator("select.shop-tier-unit")
    if unit_sel.count():
        unit_sel.select_option(unit)
    price_in = row.locator("[data-shop-tier-price]")
    price_in.fill(str(price))
    price_in.dispatch_event("input")
    page.wait_for_timeout(250)
    page.locator("[data-shop-admin-save]").click()
    page.wait_for_function(
        "() => !document.querySelector('[data-shop-admin-editor]')",
        timeout=30000)
    page.wait_for_selector("[data-shop-admin-notice]", timeout=20000)
    return {"notice": page.locator("[data-shop-admin-notice]").inner_text()}


def buyer_preview(page) -> dict:
    load_shop(page)
    page.click('[data-shop-product="moderation"]')
    page.wait_for_selector("[data-shop-checkout]", timeout=20000)
    page.fill("[data-shop-moderation-text]", "первого на день")
    page.locator("[data-shop-moderation-text]").dispatch_event("input")
    page.click("[data-shop-confirm]")
    page.wait_for_selector("[data-shop-intake-preview]", timeout=40000)
    return read_checkout(page)


def buyer_confirm(page, *, expect_error=False, min_orders=None) -> dict:
    page.click("[data-shop-confirm]")
    if expect_error:
        page.wait_for_selector("[data-shop-intake-error]", timeout=40000)
        page.wait_for_timeout(500)
        data = read_checkout(page)
        data["error"] = page.locator(
            "[data-shop-intake-error]").inner_text()
        return data
    deadline = time.time() + 40
    target = min_orders if min_orders is not None else len(orders(BUYER)) + 1
    while time.time() < deadline and len(orders(BUYER)) < target:
        page.wait_for_timeout(250)
    return read_checkout(page)


def click_tier(page, tier_id: str, expected_text: str) -> dict:
    page.click('[data-shop-tier="%s"]' % tier_id)
    page.wait_for_function(
        "(exp) => { const el = document.querySelector("
        "'[data-shop-summary-tier-price]'); "
        "return el && el.textContent.indexOf(exp) >= 0; }",
        arg=expected_text, timeout=40000)
    page.wait_for_timeout(300)
    return read_checkout(page)


def _text(page, selector: str):
    loc = page.locator(selector)
    return loc.inner_text().strip() if loc.count() else None


def _all_text(page, selector: str) -> list[str]:
    return [t.strip() for t in page.locator(selector).all_inner_texts()]


def read_checkout(page) -> dict:
    if page.locator("[data-shop-checkout]").count() == 0:
        return {"closed": True, "tiers": []}
    tiers = []
    els = page.locator("[data-shop-tiers] [data-shop-tier]")
    for i in range(els.count()):
        el = els.nth(i)
        dur = el.locator(".shop-tier__duration")
        tiers.append({
            "id": el.get_attribute("data-shop-tier"),
            "name": el.locator(".shop-tier__name").inner_text().strip(),
            "duration": dur.inner_text().strip() if dur.count() else "",
            "price": el.locator(".shop-tier__price").inner_text().strip(),
        })
    return {
        "preview": _text(page, "[data-shop-intake-preview]"),
        "tiers": tiers,
        "summary_name": _text(page, "[data-shop-summary-tier-name]"),
        "summary_duration": _text(page, "[data-shop-summary-tier-duration]"),
        "summary_price": _text(page, "[data-shop-summary-tier-price]"),
        "summary_total": _text(page, "[data-shop-summary-total]"),
        "summary_text": _text(page, "[data-shop-summary]"),
        "checkout_text": _text(page, "[data-shop-checkout]"),
        "cta": _text(page, "[data-shop-confirm]"),
        "error": _text(page, "[data-shop-intake-error]"),
    }


def latest_preview(tag: str) -> dict:
    last = None
    for w in wire:
        if w.get("tag") != tag:
            continue
        if w["url"].endswith(("/api/shop/describe", "/api/shop/duration",
                              "/api/shop/confirm")):
            body = w.get("body") or {}
            preview = body.get("preview") if isinstance(body, dict) else None
            if isinstance(preview, dict) and preview.get("fingerprint"):
                last = preview
    return last or {}


def amount(text):
    if not text:
        return None
    if "бесплат" in text.lower():
        return 0
    match = re.search(r"\d+", text)
    return int(match.group()) if match else None


def human_duration(seconds) -> str:
    if seconds is None:
        return ""
    try:
        value = int(seconds)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    if value % 86400 == 0:
        return f"{value // 86400} дн."
    if value % 3600 == 0:
        return f"{value // 3600} ч."
    if value % 60 == 0:
        return f"{value // 60} мин."
    return f"{value} с"


def assert_current(label: str, data: dict, preview: dict,
                   expected: int, stale: int | None = None) -> None:
    free = expected == 0
    expected_word = "Бесплатно" if free else (str(expected) + " ⭐")
    tier_id = str(preview.get("tier_id") or "")
    selected = next((t for t in data["tiers"] if t["id"] == tier_id), None)
    check(label + "_tier_rendered", selected is not None,
          {"id": tier_id}, data["tiers"])
    if selected is not None:
        check(label + "_selected_price", amount(selected["price"]) == expected,
              expected_word, selected["price"])
        duration = human_duration(preview.get("duration_seconds"))
        if duration:
            check(label + "_selected_duration", selected["duration"] == duration,
                  duration, selected["duration"])
    summary_ok = (amount(data["summary_price"]) == expected
                  and amount(data["summary_total"]) == expected)
    check(label + "_summary", summary_ok,
          {"tariff": expected_word, "total": expected_word},
          {"tariff": data["summary_price"], "total": data["summary_total"]})
    if preview.get("duration_seconds") is not None:
        check(label + "_summary_duration",
              human_duration(preview.get("duration_seconds"))
              in (data["summary_duration"] or ""),
              human_duration(preview.get("duration_seconds")),
              data["summary_duration"])
    preview_ok = bool(data["preview"]) and (
        ("бесплат" in data["preview"].lower()) if free
        else (str(expected) in data["preview"]))
    check(label + "_preview", preview_ok, expected_word, data["preview"])
    if free:
        cta_ok = bool(data["cta"]) and amount(data["cta"]) in (None, 0) \
            and "оплат" not in (data["cta"] or "").lower()
    else:
        cta_ok = amount(data["cta"]) == expected
    check(label + "_cta", cta_ok, expected_word, data["cta"])
    when = "После запуска" if free else "После оплаты"
    check(label + "_when", when in (data["summary_text"] or ""), when,
          data["summary_text"])
    footer = ("Бесплатный запуск не требует оплаты Stars."
              if free else "Оплата проходит в Telegram Stars.")
    check(label + "_footer", footer in (data["checkout_text"] or ""),
          footer, (data["checkout_text"] or "")[-200:])
    if stale is not None and expected != stale:
        stale_hits = []
        if selected is not None and amount(selected["price"]) == stale:
            stale_hits.append("grid=" + str(stale))
        if amount(data["summary_price"]) == stale:
            stale_hits.append("tariff=" + str(stale))
        if amount(data["summary_total"]) == stale:
            stale_hits.append("total=" + str(stale))
        check(label + "_no_stale", not stale_hits, [], stale_hits)


def overflow(page) -> dict:
    return page.evaluate(
        "() => ({sw:document.documentElement.scrollWidth,"
        "cw:document.documentElement.clientWidth,iw:window.innerWidth})")


def shot_summary(page, name: str) -> None:
    try:
        page.locator("[data-shop-summary]").scroll_into_view_if_needed(
            timeout=5000)
        page.wait_for_timeout(200)
    except Exception:
        pass
    page.screenshot(path=str(SHOTS / name), full_page=False)


def case_select_other_tier(browser) -> None:
    admin_reset_api()
    admin_ctx, admin = new_context(browser, ADMIN, tag="admin1")
    buyer_ctx, buyer = new_context(browser, BUYER, tag="buyer1")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        data = buyer_preview(buyer)
        preview = latest_preview("buyer1")
        assert_current("select_initial", data, preview, 50)
        buyer.screenshot(path=str(SHOTS / "desktop-buyer-tiers-50.png"),
                         full_page=True)

        ob = len(orders(BUYER)); iv = invoice_count()
        data = click_tier(buyer, "d2", "90")
        preview = latest_preview("buyer1")
        check("select_server_tier", preview.get("tier_id") == "d2"
              and int(preview.get("duration_seconds") or 0) == 172800,
              {"tier_id": "d2", "duration_seconds": 172800},
              {"tier_id": preview.get("tier_id"),
               "duration_seconds": preview.get("duration_seconds")})
        assert_current("select_other_90", data, preview, 90, stale=50)
        check("select_zero_effect",
              len(orders(BUYER)) == ob and invoice_count() == iv,
              {"orders_delta": 0, "invoices_delta": 0},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        shot_summary(buyer, "desktop-buyer-selected-90.png")

        buyer_confirm(buyer, min_orders=ob + 1)
        o = orders(BUYER)[ob:]
        quote = json.loads(o[0]["quote_json"] or "{}") if o else {}
        check("select_fresh_confirm_one_order",
              len(o) == 1 and invoice_count() == iv + 1
              and int(quote.get("actual_price_xtr") or 0) == 90
              and int(quote.get("duration_seconds") or 0) == 172800,
              {"orders_delta": 1, "invoices_delta": 1,
               "actual_price_xtr": 90, "duration_seconds": 172800},
              {"orders_delta": len(o),
               "invoices_delta": invoice_count() - iv,
               "actual_price_xtr": quote.get("actual_price_xtr"),
               "duration_seconds": quote.get("duration_seconds")})
        buyer.screenshot(path=str(SHOTS / "desktop-buyer-purchased-90.png"),
                         full_page=True)
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def case_same_id_duration_change(browser) -> None:
    admin_reset_api()
    admin_ctx, admin = new_context(browser, ADMIN, tag="admin2")
    buyer_ctx, buyer = new_context(browser, BUYER, tag="buyer2")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        data = buyer_preview(buyer)
        preview = latest_preview("buyer2")
        assert_current("same_id_initial", data, preview, 50)

        # Same stable tier id d1: server duration changes 1 day -> 3 days.
        set_tier_duration_price(admin, tier_id="d1", value=3, unit="days",
                                price=120)

        ob = len(orders(BUYER)); iv = invoice_count()
        data = click_tier(buyer, "d1", "120")
        preview = latest_preview("buyer2")
        check("same_id_current_duration",
              preview.get("tier_id") == "d1"
              and int(preview.get("duration_seconds") or 0) == 259200,
              {"tier_id": "d1", "duration_seconds": 259200},
              {"tier_id": preview.get("tier_id"),
               "duration_seconds": preview.get("duration_seconds")})
        assert_current("same_id_120", data, preview, 120, stale=50)
        check("same_id_no_old_label",
              "1 дн." not in (data["summary_duration"] or "")
              and all(t.get("duration") != "1 дн." for t in data["tiers"]
                      if t.get("id") == "d1"),
              {"d1_duration": "3 дн."},
              {"summary": data["summary_duration"], "tiers": data["tiers"]})
        check("same_id_zero_effect",
              len(orders(BUYER)) == ob and invoice_count() == iv,
              {"orders_delta": 0, "invoices_delta": 0},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        shot_summary(buyer, "desktop-buyer-same-id-120.png")

        buyer_confirm(buyer, min_orders=ob + 1)
        o = orders(BUYER)[ob:]
        quote = json.loads(o[0]["quote_json"] or "{}") if o else {}
        check("same_id_fresh_confirm_one_order",
              len(o) == 1 and invoice_count() == iv + 1
              and int(quote.get("actual_price_xtr") or 0) == 120
              and int(quote.get("duration_seconds") or 0) == 259200,
              {"orders_delta": 1, "invoices_delta": 1,
               "actual_price_xtr": 120, "duration_seconds": 259200},
              {"orders_delta": len(o),
               "invoices_delta": invoice_count() - iv,
               "actual_price_xtr": quote.get("actual_price_xtr"),
               "duration_seconds": quote.get("duration_seconds")})
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def case_free_to_paid(browser) -> None:
    admin_reset_api()
    admin_ctx, admin = new_context(browser, ADMIN, tag="admin3")
    buyer_ctx, buyer = new_context(browser, BUYER, tag="buyer3")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        set_tier_price(admin, 0)
        admin.reload(wait_until="domcontentloaded")
        open_editor(admin)

        data = buyer_preview(buyer)
        preview = latest_preview("buyer3")
        assert_current("free_to_paid_initial_free", data, preview, 0)

        # The buyer's catalog snapshot is free; the live server becomes paid.
        open_editor(admin)
        set_tier_price(admin, 75)

        ob = len(orders(BUYER)); iv = invoice_count()
        data = click_tier(buyer, "d1", "75")
        preview = latest_preview("buyer3")
        assert_current("free_to_paid_75", data, preview, 75, stale=0)
        check("free_to_paid_no_free_copy",
              "После запуска" not in (data["summary_text"] or "")
              and "Бесплатный запуск" not in (data["checkout_text"] or ""),
              {"when": "После оплаты"},
              {"summary": data["summary_text"],
               "checkout_tail": (data["checkout_text"] or "")[-200:]})
        check("free_to_paid_zero_effect",
              len(orders(BUYER)) == ob and invoice_count() == iv,
              {"orders_delta": 0, "invoices_delta": 0},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        shot_summary(buyer, "desktop-buyer-free-to-paid-75.png")

        buyer_confirm(buyer, min_orders=ob + 1)
        o = orders(BUYER)[ob:]
        quote = json.loads(o[0]["quote_json"] or "{}") if o else {}
        check("free_to_paid_fresh_confirm_one_order",
              len(o) == 1 and invoice_count() == iv + 1
              and int(quote.get("actual_price_xtr") or 0) == 75,
              {"orders_delta": 1, "invoices_delta": 1,
               "actual_price_xtr": 75},
              {"orders_delta": len(o),
               "invoices_delta": invoice_count() - iv,
               "actual_price_xtr": quote.get("actual_price_xtr")})
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def case_stale_confirm_75(browser) -> None:
    admin_reset_api()
    admin_ctx, admin = new_context(browser, ADMIN, tag="admin4")
    buyer_ctx, buyer = new_context(browser, BUYER, tag="buyer4")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        data = buyer_preview(buyer)
        preview = latest_preview("buyer4")
        assert_current("stale75_initial", data, preview, 50)
        set_tier_price(admin, 75)
        ob = len(orders(BUYER)); iv = invoice_count()
        stale = buyer_confirm(buyer, expect_error=True)
        check("stale75_zero_effect",
              len(orders(BUYER)) == ob and invoice_count() == iv,
              {"orders_delta": 0, "invoices_delta": 0},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        preview = latest_preview("buyer4")
        assert_current("stale75", stale, preview, 75, stale=50)
        shot_summary(buyer, "desktop-buyer-stale-75.png")
        buyer_confirm(buyer, min_orders=ob + 1)
        check("stale75_fresh_one_order",
              len(orders(BUYER)) == ob + 1 and invoice_count() == iv + 1,
              {"orders_delta": 1, "invoices_delta": 1},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def case_stale_confirm_free(browser) -> None:
    admin_reset_api()
    admin_ctx, admin = new_context(browser, ADMIN, tag="admin5")
    buyer_ctx, buyer = new_context(browser, BUYER, tag="buyer5")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        data = buyer_preview(buyer)
        preview = latest_preview("buyer5")
        assert_current("stalefree_initial", data, preview, 50)
        set_tier_price(admin, 0)
        ob = len(orders(BUYER)); iv = invoice_count()
        stale = buyer_confirm(buyer, expect_error=True)
        check("stalefree_zero_effect",
              len(orders(BUYER)) == ob and invoice_count() == iv,
              {"orders_delta": 0, "invoices_delta": 0},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        preview = latest_preview("buyer5")
        assert_current("stalefree", stale, preview, 0, stale=50)
        shot_summary(buyer, "desktop-buyer-stale-free.png")
        buyer_confirm(buyer, min_orders=ob + 1)
        o = orders(BUYER)[ob:]
        quote = json.loads(o[0]["quote_json"] or "{}") if o else {}
        check("stalefree_fresh_one_order_zero_invoice",
              len(o) == 1 and invoice_count() == iv
              and int(quote.get("actual_price_xtr") or 0) == 0
              and not (o[0].get("payment_json") or ""),
              {"orders_delta": 1, "invoices_delta": 0},
              {"orders_delta": len(o),
               "invoices_delta": invoice_count() - iv,
               "actual_price_xtr": quote.get("actual_price_xtr")})
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def case_mobile_selection(browser) -> None:
    admin_reset_api()
    admin_ctx, admin = new_context(browser, ADMIN, tag="adminm")
    buyer_ctx, buyer = new_context(browser, BUYER, width=390, height=844,
                                   mobile=True, tag="buyerm")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        data = buyer_preview(buyer)
        preview = latest_preview("buyerm")
        assert_current("mobile_initial", data, preview, 50)
        ob = len(orders(BUYER)); iv = invoice_count()
        data = click_tier(buyer, "d2", "90")
        preview = latest_preview("buyerm")
        assert_current("mobile_selected_90", data, preview, 90, stale=50)
        ov = overflow(buyer)
        check("mobile_no_overflow",
              ov["sw"] <= ov["cw"] + 1 and ov["iw"] == 390, {"iw": 390}, ov)
        shot_summary(buyer, "mobile-buyer-selected-90.png")
        check("mobile_zero_effect",
              len(orders(BUYER)) == ob and invoice_count() == iv,
              {"orders_delta": 0, "invoices_delta": 0},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        buyer_confirm(buyer, min_orders=ob + 1)
        o = orders(BUYER)[ob:]
        quote = json.loads(o[0]["quote_json"] or "{}") if o else {}
        check("mobile_fresh_one_order",
              len(o) == 1 and invoice_count() == iv + 1
              and int(quote.get("actual_price_xtr") or 0) == 90,
              {"orders_delta": 1, "invoices_delta": 1,
               "actual_price_xtr": 90},
              {"orders_delta": len(o),
               "invoices_delta": invoice_count() - iv,
               "actual_price_xtr": quote.get("actual_price_xtr")})
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def case_identity_and_stale_api() -> None:
    admin_reset_api()
    _, preview_body = http("/api/shop/describe", BUYER, {
        "product_key": "moderation", "text": "первого на день"})
    session_id = preview_body.get("session_id")
    fp = (preview_body.get("preview") or {}).get("fingerprint")
    check("api_preview_ready",
          preview_body.get("status") == "preview" and bool(session_id and fp),
          {"status": "preview"}, {"status": preview_body.get("status")})
    ob = len(orders(BUYER)); iv = invoice_count()
    foreign = http("/api/shop/duration", OTHER, {
        "session_id": session_id, "fingerprint": fp,
        "tier_id": "d2", "duration_seconds": 172800})[1]
    check("foreign_duration_fail_closed",
          foreign.get("status") in ("not_owner", "not_found"),
          {"status": "not_owner|not_found"}, foreign.get("status"))
    stale = http("/api/shop/duration", BUYER, {
        "session_id": session_id, "fingerprint": "deadbeef1234",
        "tier_id": "d2", "duration_seconds": 172800})[1]
    check("stale_fp_current_preview_no_effect",
          stale.get("status") == "preview"
          and (stale.get("preview") or {}).get("fingerprint") != "deadbeef1234"
          and len(orders(BUYER)) == ob and invoice_count() == iv,
          {"status": "preview", "orders_delta": 0, "invoices_delta": 0},
          {"status": stale.get("status"),
           "fingerprint": (stale.get("preview") or {}).get("fingerprint"),
           "orders_delta": len(orders(BUYER)) - ob,
           "invoices_delta": invoice_count() - iv})


def main() -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            case_select_other_tier(browser)
            case_same_id_duration_change(browser)
            case_free_to_paid(browser)
            case_stale_confirm_75(browser)
            case_stale_confirm_free(browser)
            case_mobile_selection(browser)
            case_identity_and_stale_api()
        finally:
            browser.close()
    summary = {
        "base": BASE,
        "candidate": os.environ.get("CANDIDATE_ID"),
        "total": len(records),
        "passed": sum(1 for r in records if r["pass"]),
        "failed": [r["id"] for r in records if not r["pass"]],
        "console_errors": console,
        "failed_requests": failed_req,
    }
    (OUT / "ui_results.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8")
    (OUT / "ui_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "wire.json").write_text(
        json.dumps(wire, ensure_ascii=False, indent=2), encoding="utf-8")
    print("SUMMARY", json.dumps(summary, ensure_ascii=False))
    if summary["failed"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
