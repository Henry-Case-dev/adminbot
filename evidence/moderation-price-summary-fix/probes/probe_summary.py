"""COMPOSITION-F1 builder probe — every visible consent price is current.

Adapted from the accepted composition probe.  The whole real FastAPI app
(real ShopModerationIntake/OrderService/SQLite + real PostgreSQL ConfigCache/
scoped chat price) is exercised through the rendered UI; only the Telegram
transport and the intent payload are doubles.  This probe adds an independent
oracle that reads *all* price-bearing surfaces at the consent point:

  * the "Тариф" duration grid prices;
  * summary "Тариф"/"Срок"/"Цена тарифа";
  * summary "Стоимость";
  * the preview text;
  * the confirm CTA.

The old (stale) snapshot price must not appear in any of them once the server
preview says 75 / Бесплатно.  RED on the pre-fix app.js: grid + summary keep
"50" while the preview/CTA say 75/Бесплатно.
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
BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8917")
os.environ.setdefault("CANDIDATE_DIR", str(RUN / "candidate"))
sys.path.insert(0, str(RUN))
import harness  # noqa: E402

CHAT = harness.CHAT_ID
ADMIN = harness.ADMIN_ID
BUYER = harness.USER_ID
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
    if not any(k in url for k in ("/api/shop/describe", "/api/shop/confirm",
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


def _text(page, selector: str):
    loc = page.locator(selector)
    return loc.inner_text().strip() if loc.count() else None


def _all_text(page, selector: str) -> list[str]:
    return [t.strip() for t in page.locator(selector).all_inner_texts()]


def read_checkout(page) -> dict:
    """Independent oracle: read every price-bearing surface on the consent."""
    return {
        "preview": _text(page, "[data-shop-intake-preview]"),
        "tier_names": _all_text(page, "[data-shop-tiers] .shop-tier__name"),
        "tier_prices": _all_text(page, "[data-shop-tiers] .shop-tier__price"),
        "summary_name": _text(page, "[data-shop-summary-tier-name]"),
        "summary_duration": _text(page, "[data-shop-summary-tier-duration]"),
        "summary_price": _text(page, "[data-shop-summary-tier-price]"),
        "summary_total": _text(page, "[data-shop-summary-total]"),
        "summary_text": _text(page, "[data-shop-summary]"),
        "checkout_text": _text(page, "[data-shop-checkout]"),
        "cta": _text(page, "[data-shop-confirm]"),
        "error": _text(page, "[data-shop-intake-error]"),
    }


def amount(text):
    if not text:
        return None
    if "бесплат" in text.lower():
        return 0
    match = re.search(r"\d+", text)
    return int(match.group()) if match else None


def assert_current(label: str, data: dict, expected: int) -> None:
    """All displayed price fields must equal one current server amount."""
    expected_free = expected == 0
    expected_word = "Бесплатно" if expected_free else (str(expected) + " ⭐")
    tier_amounts = [amount(t) for t in data["tier_prices"]]
    summary_amounts = {
        "Цена тарифа": amount(data["summary_price"]),
        "Стоимость": amount(data["summary_total"]),
    }
    preview_ok = bool(data["preview"]) and (
        ("бесплат" in data["preview"].lower()) if expected_free
        else (str(expected) in data["preview"]))
    if expected_free:
        cta_ok = bool(data["cta"]) and amount(data["cta"]) in (None, 0) \
            and "оплат" not in (data["cta"] or "").lower()
    else:
        cta_ok = amount(data["cta"]) == expected
    amounts_ok = all(a == expected for a in tier_amounts) \
        and all(a == expected for a in summary_amounts.values())
    check(label + "_preview_current", preview_ok, expected_word,
          data["preview"])
    check(label + "_grid_current", amounts_ok and bool(tier_amounts),
          {"tier_prices": [expected_word] * max(1, len(tier_amounts))},
          {"tier_names": data["tier_names"],
           "tier_prices": data["tier_prices"],
           "tier_amounts": tier_amounts})
    check(label + "_summary_current", amounts_ok,
          {"tariff": expected_word, "total": expected_word},
          {"name": data["summary_name"],
           "duration": data["summary_duration"],
           "tariff": data["summary_price"],
           "total": data["summary_total"]})
    check(label + "_cta_current", cta_ok, expected_word, data["cta"])
    when = "После запуска" if expected_free else "После оплаты"
    check(label + "_when_current",
          when in (data["summary_text"] or ""), when,
          data["summary_text"])
    footer = ("Бесплатный запуск не требует оплаты Stars."
              if expected_free else "Оплата проходит в Telegram Stars.")
    check(label + "_footer_current",
          footer in (data["checkout_text"] or ""), footer,
          (data["checkout_text"] or "")[-200:])
    # Explicitly reject the old snapshot amount in every price field.
    stale_hits = []
    if expected != 50:
        for field in ("summary_price", "summary_total"):
            if data.get(field) and amount(data[field]) == 50:
                stale_hits.append(field + "=50")
        for price in data["tier_prices"]:
            if amount(price) == 50:
                stale_hits.append("grid=50")
    check(label + "_no_stale_50", not stale_hits, [], stale_hits)


def overflow(page) -> dict:
    return page.evaluate(
        "() => ({sw:document.documentElement.scrollWidth,"
        "cw:document.documentElement.clientWidth,iw:window.innerWidth})")


def shot_summary(page, name: str) -> None:
    """Screenshot with the whole summary block in view (its row is below the
    internal modal fold at the default viewport)."""
    try:
        page.locator("[data-shop-summary]").scroll_into_view_if_needed(
            timeout=5000)
        page.wait_for_timeout(200)
    except Exception:
        pass
    page.screenshot(path=str(SHOTS / name), full_page=False)


def case_desktop_50_to_75(browser) -> None:
    check("setup_reset_inherit_50", admin_reset_api()["status"] == 200, 200, None)
    admin_ctx, admin = new_context(browser, ADMIN, tag="admin1")
    buyer_ctx, buyer = new_context(browser, BUYER, tag="buyer1")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        base = buyer_preview(buyer)
        assert_current("desktop_50_initial", base, 50)
        buyer.screenshot(path=str(SHOTS / "desktop-buyer-preview-50.png"),
                         full_page=True)

        saved = set_tier_price(admin, 75)
        check("admin_ui_save_75", "сохран" in saved["notice"].lower(), "saved",
              saved)

        ob = len(orders(BUYER)); iv = invoice_count()
        stale = buyer_confirm(buyer, expect_error=True)
        check("stale_75_explains_change",
              "изменил" in (stale.get("error") or "").lower()
              or "обновите" in (stale.get("error") or "").lower(),
              "terms changed", stale.get("error"))
        check("stale_75_zero_effect",
              len(orders(BUYER)) == ob and invoice_count() == iv,
              {"orders_delta": 0, "invoices_delta": 0},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        assert_current("desktop_stale_75", stale, 75)
        shot_summary(buyer, "desktop-buyer-stale-75.png")

        buyer_confirm(buyer, min_orders=ob + 1)
        o = orders(BUYER)[ob:]
        quote = json.loads(o[0]["quote_json"] or "{}") if o else {}
        check("fresh_75_one_order_one_invoice",
              len(o) == 1 and invoice_count() == iv + 1
              and int(quote.get("actual_price_xtr") or 0) == 75,
              {"orders_delta": 1, "invoices_delta": 1,
               "actual_price_xtr": 75},
              {"orders_delta": len(o),
               "invoices_delta": invoice_count() - iv,
               "actual_price_xtr": quote.get("actual_price_xtr")})
        buyer.screenshot(path=str(SHOTS / "desktop-buyer-purchased-75.png"),
                         full_page=True)
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def case_desktop_50_to_free(browser) -> None:
    admin_reset_api()
    admin_ctx, admin = new_context(browser, ADMIN, tag="admin2")
    buyer_ctx, buyer = new_context(browser, BUYER, tag="buyer2")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        base = buyer_preview(buyer)
        assert_current("desktop_paid_initial", base, 50)

        saved = set_tier_price(admin, 0)
        check("admin_ui_save_0", "сохран" in saved["notice"].lower(),
              "saved", saved)

        ob = len(orders(BUYER)); iv = invoice_count()
        stale = buyer_confirm(buyer, expect_error=True)
        check("stale_free_explains_change",
              "изменил" in (stale.get("error") or "").lower()
              or "обновите" in (stale.get("error") or "").lower(),
              "terms changed", stale.get("error"))
        check("stale_free_zero_effect",
              len(orders(BUYER)) == ob and invoice_count() == iv,
              {"orders_delta": 0, "invoices_delta": 0},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        assert_current("desktop_stale_free", stale, 0)
        shot_summary(buyer, "desktop-buyer-stale-free.png")

        buyer_confirm(buyer, min_orders=ob + 1)
        o = orders(BUYER)[ob:]
        quote = json.loads(o[0]["quote_json"] or "{}") if o else {}
        check("fresh_free_one_order_zero_invoice",
              len(o) == 1 and invoice_count() == iv
              and int(quote.get("actual_price_xtr") or 0) == 0
              and not (o[0].get("payment_json") or ""),
              {"orders_delta": 1, "invoices_delta": 0,
               "actual_price_xtr": 0},
              {"orders_delta": len(o),
               "invoices_delta": invoice_count() - iv,
               "actual_price_xtr": quote.get("actual_price_xtr"),
               "payment_json": o[0].get("payment_json") if o else None})
        buyer.screenshot(path=str(SHOTS / "desktop-buyer-purchased-free.png"),
                         full_page=True)
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def case_stable_50(browser) -> None:
    admin_reset_api()
    buyer_ctx, buyer = new_context(browser, BUYER, tag="buyer3")
    try:
        data = buyer_preview(buyer)
        assert_current("desktop_stable_50", data, 50)
        ob = len(orders(BUYER)); iv = invoice_count()
        buyer_confirm(buyer, min_orders=ob + 1)
        o = orders(BUYER)[ob:]
        check("stable_50_one_order_one_invoice",
              len(o) == 1 and invoice_count() == iv + 1,
              {"orders_delta": 1, "invoices_delta": 1},
              {"orders_delta": len(o),
               "invoices_delta": invoice_count() - iv})
        # Duplicate identical confirm is refused; no second order.
        sid = fp = None
        for w in wire:
            body = w.get("body") or {}
            if w["url"].endswith("/api/shop/describe") and \
                    (body.get("preview") or {}).get("fingerprint"):
                sid = body.get("session_id") or sid
                fp = body["preview"]["fingerprint"]
        if sid and fp:
            http("/api/shop/confirm", BUYER,
                 {"session_id": sid, "fingerprint": fp})
        check("stable_50_replay_no_extra",
              len(orders(BUYER)) == ob + 1 and invoice_count() == iv + 1,
              {"orders_delta": 1, "invoices_delta": 1},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        buyer.screenshot(path=str(SHOTS / "desktop-buyer-stable-50.png"),
                         full_page=True)
    finally:
        buyer_ctx.close()


def case_mobile(browser) -> None:
    admin_reset_api()
    admin_ctx, admin = new_context(browser, ADMIN, width=390, height=844,
                                   mobile=True, tag="adminm")
    buyer_ctx, buyer = new_context(browser, BUYER, width=390, height=844,
                                   mobile=True, tag="buyerm")
    try:
        set_scope(admin, CHAT)
        open_editor(admin)
        set_tier_price(admin, 75)
        admin.reload(wait_until="domcontentloaded")
        open_editor(admin)
        check("mobile_admin_reopen_75",
              "75" in admin.locator("[data-shop-tier-price]").first.input_value(),
              "75", None)
        admin.screenshot(path=str(SHOTS / "mobile-admin-75.png"),
                         full_page=True)

        data = buyer_preview(buyer)
        assert_current("mobile_stale_75", data, 75)
        ov = overflow(buyer)
        check("mobile_no_overflow", ov["sw"] <= ov["cw"] + 1 and ov["iw"] == 390,
              {"iw": 390}, ov)
        shot_summary(buyer, "mobile-buyer-75.png")
        ob = len(orders(BUYER)); iv = invoice_count()
        buyer_confirm(buyer, min_orders=ob + 1)
        check("mobile_fresh_75_one_order_one_invoice",
              len(orders(BUYER)) == ob + 1 and invoice_count() == iv + 1,
              {"orders_delta": 1, "invoices_delta": 1},
              {"orders_delta": len(orders(BUYER)) - ob,
               "invoices_delta": invoice_count() - iv})
        buyer.screenshot(path=str(SHOTS / "mobile-buyer-purchased-75.png"),
                         full_page=True)
    finally:
        admin_ctx.close()
        buyer_ctx.close()


def main() -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            case_desktop_50_to_75(browser)
            case_desktop_50_to_free(browser)
            case_stable_50(browser)
            case_mobile(browser)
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
