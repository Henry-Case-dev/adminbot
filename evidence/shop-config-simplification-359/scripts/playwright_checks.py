#!/usr/bin/env python3
"""Rendered web acceptance for SHOP-CONFIG-SIMPLIFICATION-01 (2.58.359)."""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

EVIDENCE = Path(__file__).resolve().parents[1]
PNG_DIR = EVIDENCE / "png"
JSON_DIR = EVIDENCE / "json"
CHECKS_DIR = EVIDENCE / "checks"
for _d in (PNG_DIR, JSON_DIR, CHECKS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

BASE = os.environ.get("STAND_URL", "http://127.0.0.1:48041").rstrip("/")
META_PATH = Path(os.environ.get(
    "STAND_META", "/tmp/opencode/shop-cfg-359/pw/meta.json"))
META = json.loads(META_PATH.read_text(encoding="utf-8"))
OWNER_ID = int(META["owner_id"])
BUYER_ID = int(META["buyer_id"])
CHATS = META["chats"]
CHAT_A = int(CHATS[0]["chat_id"])
CHAT_B = int(CHATS[1]["chat_id"])
OWNER_INIT = META["init_data_owner"]
BUYER_INIT = META["init_data_buyer"]

CHECKS: list[dict] = []
SHOTS: list[str] = []
CAPTURED: dict = {}
PAGE_ERRORS: list[dict] = []
CONSOLE_ERRORS: list[dict] = []


def sanitize(text: str) -> str:
    text = str(text or "")
    return re.sub(r"(initData|hash|tgWebAppData)=[^&\"\s]+", r"\1=<redacted>", text)


def check(name: str, ok, detail=None) -> bool:
    ok = bool(ok)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    if not ok:
        print(f"FAIL {name}: {str(detail)[:700]}", flush=True)
    return ok


def api_call(method: str, path: str, *, init=OWNER_INIT, chat_id=None,
             body=None, timeout=30):
    headers = {"X-Telegram-Init-Data": init}
    if chat_id is not None:
        headers["X-Chat-Id"] = str(chat_id)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else {}
        except Exception:
            payload = {"raw": raw.decode("utf-8", "replace")[:300]}
        return exc.code, payload


def init_script(init: str, chat_id, *, global_scope=False) -> str:
    uid = OWNER_ID if init == OWNER_INIT else BUYER_ID
    script = (
        "try { sessionStorage.setItem('adminbot.initData', " + json.dumps(init) + "); "
        "sessionStorage.setItem('initParams', JSON.stringify({tgWebAppData: " + json.dumps(init) + "})); "
        "window.Telegram = { WebApp: { initData: " + json.dumps(init) + ", "
        "initDataUnsafe: {user: {id: " + str(uid) + "}}, "
        "ready(){}, expand(){}, close(){}, onEvent(){}, offEvent(){}, "
        "setHeaderColor(){}, setBackgroundColor(){}, enableClosingConfirmation(){}, "
        "disableVerticalSwipes(){}, isVersionAtLeast(){return true;}, themeParams:{}, "
        "colorScheme:'dark', viewportHeight: innerHeight, viewportStableHeight: innerHeight, "
        "BackButton:{show(){},hide(){},onClick(){},offClick(){}}, "
        "HapticFeedback:{impactOccurred(){},notificationOccurred(){},selectionChanged(){}} } }; ")
    if chat_id is not None and not global_scope:
        script += ("localStorage.setItem('adminbot.active_chat_id', "
                   + json.dumps(str(chat_id)) + "); ")
    else:
        script += "localStorage.removeItem('adminbot.active_chat_id'); "
    script += "} catch (e) {}"
    return script


def open_ctx(browser, *, init, chat_id, width, height, mobile=None,
             global_scope=False):
    ctx = browser.new_context(
        viewport={"width": width, "height": height}, device_scale_factor=1,
        timezone_id="Asia/Yekaterinburg",
        is_mobile=bool(mobile if mobile is not None else width < 500),
        has_touch=bool(mobile if mobile is not None else width < 500))
    ctx.add_init_script(init_script(init, chat_id, global_scope=global_scope))
    page = ctx.new_page()
    p_errors: list[str] = []
    c_errors: list[dict] = []
    page.on("pageerror", lambda e: p_errors.append(sanitize(str(e))[:500]))
    page.on("console", lambda m: c_errors.append(
        {"type": m.type, "text": sanitize(m.text)[:400]})
        if m.type == "error" else None)
    return ctx, page, p_errors, c_errors


def record_errors(label, p_errors, c_errors):
    for e in p_errors:
        PAGE_ERRORS.append({"label": label, "error": e})
    for e in c_errors:
        if "Failed to load resource" in e["text"]:
            continue
        CONSOLE_ERRORS.append({"label": label, **e})


def shot(page, name: str, full_page=True):
    path = PNG_DIR / f"pw-{name}.png"
    page.screenshot(path=str(path), full_page=full_page)
    rel = str(path.relative_to(EVIDENCE))
    if rel not in SHOTS:
        SHOTS.append(rel)
    return rel


def wait_app(page, timeout=30000):
    page.wait_for_function(
        "() => window.__adminbotVm && window.__adminbotVm.me "
        "&& window.__adminbotVm.accessChats "
        "&& window.__adminbotVm.accessChats.length > 0", timeout=timeout)
    page.wait_for_timeout(500)


def wait_shop(page, timeout=30000):
    page.wait_for_selector("[data-shop-products]", timeout=timeout)
    page.wait_for_selector("[data-shop-intro]", timeout=timeout)
    page.wait_for_timeout(350)


def open_admin(page):
    if page.locator("[data-shop-admin]").count() == 0:
        page.locator("[data-shop-admin-open]").click()
        page.wait_for_selector("[data-shop-admin]", timeout=20000)
    page.wait_for_selector('[data-shop-admin-product="moderation"]',
                           timeout=20000)
    page.wait_for_timeout(250)


def tariff_snapshot(page):
    return page.eval_on_selector_all(
        '[data-shop-admin-editor] [data-shop-tier-row]',
        """els => els.map(e => ({
            id: e.getAttribute('data-shop-tier-row'),
            name: e.querySelector('[data-shop-tier-name]').value,
            duration: e.querySelector('[data-shop-tier-duration]').value,
            price: e.querySelector('[data-shop-tier-price]').value
        }))""")


def open_moderation_editor(page):
    page.locator('[data-shop-admin-product="moderation"] button',
                 has_text="Настроить").click()
    page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
    page.wait_for_timeout(250)
    return page.locator("[data-shop-admin-editor]")


def save_editor(page):
    page.locator("[data-shop-admin-save]").click()
    page.wait_for_selector("[data-shop-admin-editor]",
                           state="detached", timeout=20000)
    page.wait_for_timeout(400)


def reload_admin(page, *, chat_id, global_scope=False):
    page.reload(wait_until="load")
    wait_app(page)
    wait_shop(page)
    open_admin(page)


def main() -> int:
    hst, health = api_call("GET", "/__stand__/health")
    check("identity.health_200", hst == 200, health)
    check("identity.version_2_58_359", health.get("version") == "2.58.359",
          health.get("version"))
    check("identity.not_official",
          "NOT official Telegram" in (health.get("surface") or ""),
          health.get("surface"))
    CAPTURED["health"] = {
        k: ("<redacted synthetic>" if "init_data" in k else v)
        for k, v in health.items()}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium",
                                     headless=True, args=["--no-sandbox"])
        try:
            # ── Owner global scope: paid tariffs -> free -> reload -> paid ──
            ctx, page, pe, ce = open_ctx(
                browser, init=OWNER_INIT, chat_id=None,
                width=1440, height=900, global_scope=True)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load",
                          timeout=60000)
                wait_app(page)
                wait_shop(page)
                open_admin(page)
                shot(page, "owner-admin-global-mode-paid-1440")

                ed = open_moderation_editor(page)
                ed_text = ed.inner_text()
                check("editor.availability_label",
                      "Услуга доступна" in ed_text, ed_text[:500])
                check("editor.payment_mode_block",
                      "режим оплаты" in ed_text.lower())
                check("editor.saved_tariffs_block",
                      "Сохраненные тарифы" in ed_text)
                check("editor.no_repeated_global_hint",
                      "Сейчас действует глобальное правило" not in ed_text)
                check("editor.global_has_no_inherit",
                      ed.locator(
                        '[data-shop-admin-payment-mode-option="inherit"]'
                      ).count() == 0)
                # Create an additional paid tariff through the real editor UI.
                row_count0 = ed.locator("[data-shop-tier-row]").count()
                ed.locator("[data-shop-admin-tier-add]").click()
                rows = ed.locator("[data-shop-tier-row]")
                check("tariffs.row_added",
                      rows.count() == row_count0 + 1, rows.count())
                last = rows.last
                last.locator("[data-shop-tier-name]").fill("Проверка 3ч")
                last.locator("[data-shop-tier-duration]").fill("3")
                last.locator("select").select_option("hours")
                last.locator("[data-shop-tier-price]").fill("333")
                before_save = tariff_snapshot(page)
                check("tariffs.created_paid_row",
                      any(r["name"] == "Проверка 3ч"
                          and r["duration"] == "3" and r["price"] == "333"
                          for r in before_save), before_save)
                save_editor(page)

                # Reopen and verify the created paid grid persisted.
                ed = open_moderation_editor(page)
                snap_paid = tariff_snapshot(page)
                check("tariffs.paid_roundtrip",
                      any(r["name"] == "Проверка 3ч"
                          and r["price"] == "333" for r in snap_paid),
                      snap_paid)
                # One-switch full free mode.
                ed.locator(
                    '[data-shop-admin-payment-mode-option="free"]').click()
                page.wait_for_selector("[data-shop-admin-service-free-note]",
                                       timeout=5000)
                free_note = page.locator(
                    "[data-shop-admin-service-free-note]").inner_text()
                caption = page.locator(
                    "[data-shop-admin-saved-tariffs-caption]").inner_text()
                check("free.note_exact",
                      "Все разрешенные действия бесплатны. Сохраненные "
                      "тарифы не изменяются." in free_note, free_note)
                check("free.caption_exact",
                      "Тарифы сохранены и временно не применяются." in caption,
                      caption)
                snap_after_toggle = tariff_snapshot(page)
                check("free.tariffs_untouched_in_draft",
                      snap_after_toggle == snap_paid,
                      {"before": snap_paid, "after": snap_after_toggle})
                shot(page, "owner-moderation-free-editor-1440")
                save_editor(page)

                # Reload: mode and saved tariff block persist.
                reload_admin(page, chat_id=None, global_scope=True)
                prod_row = page.locator(
                    '[data-shop-admin-product="moderation"]')
                row_text = prod_row.inner_text()
                check("free.overview_label", "Бесплатно" in row_text,
                      row_text[:500])
                ed = open_moderation_editor(page)
                checked = ed.locator(
                    '[data-shop-admin-payment-mode-option="free"]'
                ).get_attribute("aria-checked")
                check("free.reload_mode_persisted", checked == "true", checked)
                check("free.reload_caption",
                      ed.locator(
                        "[data-shop-admin-saved-tariffs-caption]"
                      ).count() == 1)
                snap_reload = tariff_snapshot(page)
                check("free.reload_tariffs_preserved",
                      snap_reload == snap_paid,
                      {"before": snap_paid, "after": snap_reload})
                # Mobile rendered view of the same free editor.
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(300)
                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth - "
                    "document.documentElement.clientWidth")
                check("free.editor_mobile_no_horizontal_overflow",
                      overflow <= 1, overflow)
                shot(page, "owner-moderation-free-editor-390")
                page.locator(
                    "[data-shop-admin-editor] .shop-modal__close").click()
                page.wait_for_timeout(200)
                if page.locator("[data-shop-admin-leave-discard]").count():
                    page.locator("[data-shop-admin-leave-discard]").click()
                page.set_viewport_size({"width": 1440, "height": 900})
                page.wait_for_timeout(250)

                # Return to paid: saved tariffs restore without re-entry.
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=8000)
                ed = open_moderation_editor(page)
                ed.locator(
                    '[data-shop-admin-payment-mode-option="paid"]').click()
                save_editor(page)
                reload_admin(page, chat_id=None, global_scope=True)
                ed = open_moderation_editor(page)
                checked = ed.locator(
                    '[data-shop-admin-payment-mode-option="paid"]'
                ).get_attribute("aria-checked")
                check("paid.return_mode_persisted", checked == "true",
                      checked)
                snap_restored = tariff_snapshot(page)
                check("paid.tariffs_restored",
                      snap_restored == snap_paid,
                      {"before": snap_paid, "after": snap_restored})
                page.locator(
                    "[data-shop-admin-editor] .shop-modal__close").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=8000)
                check("owner_global.no_page_errors", not pe, pe[:5])
                record_errors("owner-global", pe, ce)
            finally:
                ctx.close()

            # ── Free moderation service back on for buyer order scenario ──
            st, _ = api_call("POST", "/api/shop/admin/catalog/moderation",
                             init=OWNER_INIT, chat_id=None,
                             body={"payment_mode": "free"})
            check("api.service_free_save_200", st == 200, st)

            # ── Ordinary participant: storefront + free arbitrary term ───
            for width, height, tag in ((1440, 900, "1440"), (390, 844, "390")):
                ctx, page, pe, ce = open_ctx(
                    browser, init=BUYER_INIT, chat_id=CHAT_A,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/shop", wait_until="load",
                              timeout=60000)
                    wait_app(page)
                    wait_shop(page)
                    mod_card = page.locator(
                        '[data-shop-product="moderation"]')
                    card_text = mod_card.inner_text()
                    check(f"buyer.{tag}.card_simple_free",
                          "Бесплатно" in card_text
                          and "25 ★" not in card_text
                          and "100 ★" not in card_text,
                          card_text[:500])
                    check(f"buyer.{tag}.admin_absent",
                          page.locator("[data-shop-admin]").count() == 0)
                    shot(page, f"buyer-storefront-free-{tag}")
                    if tag == "1440":
                        mod_card.click()
                        page.wait_for_selector("[data-shop-checkout]",
                                               timeout=10000)
                        page.wait_for_timeout(300)
                        open_text = page.locator(
                            "[data-shop-checkout]").inner_text()
                        check("buyer.free_checkout_no_saved_tariff_grid",
                              page.locator(
                                  "[data-shop-checkout] [data-shop-tiers]"
                              ).count() == 0
                              and "Проверка 3ч" not in open_text
                              and "333 ★" not in open_text,
                              open_text[:800])
                        page.locator("[data-shop-moderation-text]").fill(
                            "замути @u5006 на 15 минут")
                        page.locator("[data-shop-confirm]").click()
                        page.wait_for_selector("[data-shop-intake-preview]",
                                               timeout=20000)
                        page.wait_for_timeout(250)
                        preview_text = page.locator(
                            "[data-shop-checkout]").inner_text()
                        check("buyer.free_intake_preview_besplatno",
                              "Бесплатно" in preview_text
                              and "15 минут" in preview_text
                              and "★" not in preview_text,
                              preview_text[:800])
                        check("buyer.free_preview_no_saved_tariffs",
                              page.locator(
                                  "[data-shop-checkout] [data-shop-tiers]"
                              ).count() == 0
                              and "Проверка 3ч" not in preview_text
                              and "333 ★" not in preview_text
                              and "Час" not in page.locator(
                                  "[data-shop-checkout] "
                                  "[data-shop-summary-tier-name]"
                              ).all_inner_texts(),
                              preview_text[:900])
                        shot(page, "buyer-free-moderation-preview-1440")
                        # Confirm once more: actual free vote/order starts.
                        page.locator("[data-shop-confirm]").click()
                        page.wait_for_function(
                            "() => !document.querySelector('[data-shop-checkout]')",
                            timeout=20000)
                        page.wait_for_timeout(500)
                        st, orders = api_call(
                            "GET", "/api/shop/orders", init=BUYER_INIT,
                            chat_id=CHAT_A)
                        order_list = (orders.get("orders")
                                      if isinstance(orders, dict) else orders)
                        mod_orders = [
                            o for o in (order_list or [])
                            if o.get("product_key") == "moderation"]
                        latest = mod_orders[0] if mod_orders else None
                        check("buyer.free_order_created",
                              st == 200 and latest is not None, orders)
                        if latest is not None:
                            amount = (latest.get("amount_xtr")
                                      if latest.get("amount_xtr")
                                      is not None else
                                      latest.get("display_price_xtr"))
                            check("buyer.free_order_zero_actual",
                                  amount in (0, None)
                                  or latest.get("amount_label")
                                  in ("Бесплатно", None),
                                  latest)
                            check("buyer.free_order_term_15m",
                                  latest.get("duration_seconds") == 900,
                                  latest.get("duration_seconds"))
                        st2, stand = api_call("GET", "/__stand__/state")
                        check("buyer.free_order_stand_fact",
                              st2 == 200 and any(
                                  o.get("product_key") == "moderation"
                                  and (o.get("quote_duration_seconds") == 900)
                                  for o in stand.get("orders", [])),
                              [o for o in stand.get("orders", [])
                               if o.get("product_key") == "moderation"])
                        CAPTURED["free_order"] = {
                            "orders": mod_orders[:3],
                            "stand_moderation": [
                                o for o in stand.get("orders", [])
                                if o.get("product_key") == "moderation"],
                        }
                    check(f"buyer.{tag}.no_page_errors", not pe, pe[:5])
                    record_errors(f"buyer-{tag}", pe, ce)
                finally:
                    ctx.close()

            # ── Direct non-intake free service: rendered duration controls ──
            st, _ = api_call("POST", "/api/shop/admin/catalog/personality",
                             init=OWNER_INIT, chat_id=None,
                             body={"payment_mode": "free"})
            check("personality.free_mode_save_200", st == 200, st)
            ctx, page, pe, ce = open_ctx(
                browser, init=BUYER_INIT, chat_id=CHAT_A,
                width=1440, height=900)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load",
                          timeout=60000)
                wait_app(page)
                wait_shop(page)
                card = page.locator('[data-shop-product="personality"]')
                check("personality.card_simple_free",
                      "Бесплатно" in card.inner_text()
                      and "10 ★" not in card.inner_text(),
                      card.inner_text()[:500])
                card.click()
                page.wait_for_selector("[data-shop-checkout]", timeout=10000)
                page.wait_for_timeout(300)
                checkout = page.locator("[data-shop-checkout]")
                check("personality.free_checkout_no_tariff_grid",
                      checkout.locator("[data-shop-tiers]").count() == 0,
                      checkout.inner_text()[:700])
                check("personality.free_duration_controls_visible",
                      checkout.locator("[data-shop-free-duration]").count() == 1
                      and checkout.locator(
                          "[data-shop-free-duration-indefinite]").count() == 0,
                      checkout.inner_text()[:700])
                page.locator("[data-shop-personality-text]").fill(
                    "Спокойнее и добрее")
                page.locator("[data-shop-free-duration-value]").fill("45")
                page.locator("[data-shop-free-duration-unit]").select_option(
                    "minutes")
                summary_text = checkout.locator(
                    "[data-shop-summary]").inner_text()
                check("personality.free_summary_no_saved_tariff",
                      "Тариф" not in summary_text
                      and "45 мин" in summary_text
                      and "Бесплатно" in summary_text,
                      summary_text)
                shot(page, "buyer-free-personality-duration-checkout-1440")
                page.locator("[data-shop-confirm]").click()
                page.wait_for_selector("[data-shop-checkout]",
                                       state="detached", timeout=20000)
                page.wait_for_timeout(500)
                st, orders = api_call(
                    "GET", "/api/shop/orders", init=BUYER_INIT,
                    chat_id=CHAT_A)
                order_list = (orders.get("orders")
                              if isinstance(orders, dict) else orders)
                pers = [o for o in (order_list or [])
                        if o.get("product_key") == "personality"]
                latest = pers[0] if pers else None
                check("personality.free_order_arbitrary_45m",
                      st == 200 and latest is not None
                      and latest.get("duration_seconds") == 2700,
                      latest)
                st2, stand = api_call("GET", "/__stand__/state")
                check("personality.free_order_stand_fact",
                      st2 == 200 and any(
                          o.get("product_key") == "personality"
                          and o.get("quote_duration_seconds") == 2700
                          for o in stand.get("orders", [])),
                      [o for o in stand.get("orders", [])
                       if o.get("product_key") == "personality"])
                CAPTURED["free_personality_order"] = {
                    "orders": pers[:3],
                    "stand_personality": [
                        o for o in stand.get("orders", [])
                        if o.get("product_key") == "personality"],
                }
                check("personality.no_page_errors", not pe, pe[:5])
                record_errors("buyer-free-personality", pe, ce)
            finally:
                ctx.close()
            st, _ = api_call("POST", "/api/shop/admin/catalog/personality",
                             init=OWNER_INIT, chat_id=None,
                             body={"payment_mode": "paid"})
            check("personality.paid_mode_restore_200", st == 200, st)

            # ── Global shop free mode + member storefront ────────────────
            ctx, page, pe, ce = open_ctx(
                browser, init=OWNER_INIT, chat_id=None,
                width=1440, height=900, global_scope=True)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load",
                          timeout=60000)
                wait_app(page)
                wait_shop(page)
                open_admin(page)
                gp = page.locator("[data-shop-global-payment-mode]")
                check("global_mode.control_visible", gp.count() == 1)
                gp.locator(
                    '[data-shop-global-payment-option="free"]').click()
                page.wait_for_function(
                    "() => document.querySelector("
                    "'[data-shop-global-payment-option=\"free\"]')"
                    ".getAttribute('aria-checked') === 'true'",
                    timeout=10000)
                page.wait_for_timeout(500)
                state_text = page.locator(
                    "[data-shop-global-payment-state]").inner_text()
                check("global_mode.free_ui_note",
                      "Весь магазин бесплатен" in state_text, state_text)
                shot(page, "owner-global-shop-free-1440")
                page.reload(wait_until="load")
                wait_app(page)
                wait_shop(page)
                open_admin(page)
                gp = page.locator("[data-shop-global-payment-mode]")
                checked = gp.locator(
                    '[data-shop-global-payment-option="free"]'
                ).get_attribute("aria-checked")
                check("global_mode.free_reload", checked == "true", checked)
                # Saved service tariffs are still in the editor under global free.
                ed = open_moderation_editor(page)
                check("global_mode.saved_tariffs_kept",
                      tariff_snapshot(page) == snap_paid,
                      {"before": snap_paid, "after": tariff_snapshot(page)})
                check("global_mode.free_note_present",
                      ed.locator(
                        "[data-shop-admin-global-free-note]").count() == 1)
                page.locator(
                    "[data-shop-admin-editor] .shop-modal__close").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=8000)
                record_errors("owner-global-free", pe, ce)
            finally:
                ctx.close()

            # Chat editor inheriting globally/global-shop free service shows
            # the free note and remains saveable without a local override.
            ctx, page, pe, ce = open_ctx(
                browser, init=OWNER_INIT, chat_id=CHAT_B,
                width=1440, height=900)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load",
                          timeout=60000)
                wait_app(page)
                wait_shop(page)
                open_admin(page)
                ed = open_moderation_editor(page)
                check("global_free_inherited_editor.free_note",
                      ed.locator(
                          "[data-shop-admin-service-free-note]").count() == 1)
                save_btn = page.locator("[data-shop-admin-save]")
                check("global_free_inherited_editor.save_ready",
                      save_btn.count() == 1 and save_btn.is_enabled())
                page.locator(
                    "[data-shop-admin-editor] .shop-modal__close").click()
                record_errors("owner-global-free-chat-inherit", pe, ce)
            finally:
                ctx.close()

            ctx, page, pe, ce = open_ctx(
                browser, init=BUYER_INIT, chat_id=CHAT_A,
                width=1440, height=900)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load",
                          timeout=60000)
                wait_app(page)
                wait_shop(page)
                prices = page.eval_on_selector_all(
                    "[data-shop-product] .shop-card__price",
                    "els => els.map(e => (e.innerText || '').trim())")
                check("global_mode.member_all_free",
                      prices and all("Бесплатно" in p for p in prices),
                      prices)
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(300)
                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth - "
                    "document.documentElement.clientWidth")
                check("global_mode.member_mobile_overflow", overflow <= 1,
                      overflow)
                shot(page, "buyer-storefront-global-free-390")
                record_errors("buyer-global-free", pe, ce)
            finally:
                ctx.close()

            # Switch global mode back to per-service and apply chat override.
            st, _ = api_call("POST", "/api/shop/admin/settings/payment-mode",
                             init=OWNER_INIT, body={"mode": "services"})
            check("global_mode.back_services_200", st == 200, st)
            st, _ = api_call("POST", "/api/shop/admin/catalog/moderation",
                             init=OWNER_INIT, chat_id=None,
                             body={"payment_mode": "paid"})
            check("api.service_paid_save_200", st == 200, st)

            # Chat-scope service override: inherit initially, then free.
            ctx, page, pe, ce = open_ctx(
                browser, init=OWNER_INIT, chat_id=CHAT_A,
                width=1440, height=900)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load",
                          timeout=60000)
                wait_app(page)
                wait_shop(page)
                open_admin(page)
                ed = open_moderation_editor(page)
                check("chat_override.inherit_option_exists",
                      ed.locator(
                        '[data-shop-admin-payment-mode-option="inherit"]'
                      ).count() == 1)
                ed.locator(
                    '[data-shop-admin-payment-mode-option="free"]').click()
                save_editor(page)
                page.reload(wait_until="load")
                wait_app(page)
                wait_shop(page)
                open_admin(page)
                ed = open_moderation_editor(page)
                checked = ed.locator(
                    '[data-shop-admin-payment-mode-option="free"]'
                ).get_attribute("aria-checked")
                check("chat_override.free_reload", checked == "true",
                      checked)
                check("chat_override.tariffs_kept",
                      tariff_snapshot(page) == snap_paid)
                # Explicit inherit must override a legacy chat free marker and
                # return the chat to the paid global service mode.
                ed.locator(
                    '[data-shop-admin-payment-mode-option="inherit"]').click()
                save_editor(page)
                page.reload(wait_until="load")
                wait_app(page)
                wait_shop(page)
                open_admin(page)
                ed = open_moderation_editor(page)
                checked = ed.locator(
                    '[data-shop-admin-payment-mode-option="inherit"]'
                ).get_attribute("aria-checked")
                check("chat_override.inherit_reload", checked == "true",
                      checked)
                check("chat_override.inherit_tariffs_kept",
                      tariff_snapshot(page) == snap_paid)
                # Restore chat free for the buyer-scope checks below.
                ed.locator(
                    '[data-shop-admin-payment-mode-option="free"]').click()
                save_editor(page)
                page.reload(wait_until="load")
                wait_app(page)
                wait_shop(page)
                open_admin(page)
                ed = open_moderation_editor(page)
                checked = ed.locator(
                    '[data-shop-admin-payment-mode-option="free"]'
                ).get_attribute("aria-checked")
                check("chat_override.free_restored", checked == "true",
                      checked)
                page.locator(
                    "[data-shop-admin-editor] .shop-modal__close").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=8000)
                record_errors("owner-chat-override", pe, ce)
            finally:
                ctx.close()

            # Buyer in overridden chat sees free; buyer in another chat paid.
            for chat_id, expect_free, label in (
                    (CHAT_A, True, "chat_free"),
                    (CHAT_B, False, "other_chat_paid")):
                ctx, page, pe, ce = open_ctx(
                    browser, init=BUYER_INIT, chat_id=chat_id,
                    width=1280, height=900)
                try:
                    page.goto(BASE + "/web/#/shop", wait_until="load",
                              timeout=60000)
                    wait_app(page)
                    wait_shop(page)
                    card = page.locator(
                        '[data-shop-product="moderation"]').inner_text()
                    price_text = page.locator(
                        '[data-shop-product="moderation"] .shop-card__price'
                    ).inner_text()
                    if expect_free:
                        check(f"chat_scope.{label}",
                              price_text.strip() == "Бесплатно"
                              and "25 ★" not in card,
                              {"price": price_text, "card": card[:500]})
                    else:
                        check(f"chat_scope.{label}",
                              price_text.strip() != "Бесплатно"
                              and "★" in price_text,
                              {"price": price_text, "card": card[:500]})
                    shot(page, f"buyer-{label}-1280")
                    record_errors(f"buyer-{label}", pe, ce)
                finally:
                    ctx.close()
        finally:
            browser.close()

    verdict = all(c["ok"] for c in CHECKS) and not PAGE_ERRORS and not CONSOLE_ERRORS
    out = {
        "verdict": "PASS" if verdict else "FAIL",
        "checks": CHECKS,
        "screenshots": SHOTS,
        "page_errors": PAGE_ERRORS,
        "console_errors": CONSOLE_ERRORS,
        "captured": CAPTURED,
        "base": BASE,
        "candidate": META.get("product_candidate"),
        "version": META.get("product_version") or "2.58.359",
    }
    (JSON_DIR / "playwright_checks.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    lines = [f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}"
             + ("" if c["ok"] else f" :: {c['detail']}")
             for c in CHECKS]
    lines.append(f"verdict={out['verdict']} checks={len(CHECKS)} "
                 f"failed={sum(not c['ok'] for c in CHECKS)} "
                 f"page_errors={len(PAGE_ERRORS)} "
                 f"console_errors={len(CONSOLE_ERRORS)}")
    (CHECKS_DIR / "playwright.txt").write_text("\n".join(lines) + "\n",
                                                encoding="utf-8")
    print("\n".join(lines[-5:]))
    return 0 if verdict else 1


if __name__ == "__main__":
    raise SystemExit(main())
