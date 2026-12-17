#!/usr/bin/env python3
"""Rendered UI verification for MODERATION-AUTHORITY-PRIORITY-01.

Serves the real web/index.html + web/app.js + web/static from this worktree
using the accepted shop visual harness infrastructure, with API fixtures that
reflect the new global/chat priority switch and its persisted state.  The real
FastAPI/backend persistence contract is covered by the paired pytest suite.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HARNESS = os.path.join(REPO, "evidence", "shop-visual-admin-tma",
                       "harness", "render_shop.py")
SHOTS = os.path.join(HERE, "shots")
os.makedirs(SHOTS, exist_ok=True)

spec = importlib.util.spec_from_file_location("shop_visual_harness", HARNESS)
h = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(h)

CHAT = h.CHAT_ID
STATE = {"global": True, "chat_overrides": {}, "calls": []}


def _moderation(product):
    return product.get("moderation") if product.get("key") == "moderation" else None


def sync_state():
    fixture = h._fixture_state()
    for cid, products in fixture["products"].items():
        for product in products:
            mod = _moderation(product)
            if not mod:
                continue
            effective = STATE["chat_overrides"].get(cid, STATE["global"])
            mod["authority_priority"] = bool(effective)
            mod["authority_priority_inherited"] = bool(
                cid is not None and cid not in STATE["chat_overrides"])
            mod["can_edit_authority_priority"] = True
            mod["allow_admin_moderation"] = False
            mod["can_edit_admin_moderation"] = True
            mod["admin_moderation_scope_supported"] = True


# Initialize fixture products with the default-ON authority metadata.
fixture = h._fixture_state()
for cid, products in fixture["products"].items():
    for product in products:
        mod = _moderation(product)
        if mod is not None:
            mod["can_edit_authority_priority"] = True
            mod["authority_priority_inherited"] = cid is not None
            mod["authority_priority"] = True
sync_state()

_orig_apply = h._apply_product_save


def patched_apply(key, chat_id, body):
    product = _orig_apply(key, chat_id, body)
    if key == "moderation" and product is not None:
        if body.get("authority_priority_reset") and chat_id is not None:
            STATE["chat_overrides"].pop(chat_id, None)
        elif "authority_priority" in body:
            if chat_id is None:
                STATE["global"] = bool(body["authority_priority"])
            else:
                STATE["chat_overrides"][chat_id] = bool(
                    body["authority_priority"])
        sync_state()
    return product


h._apply_product_save = patched_apply

_orig_api_payload = h._api_payload


def recording_api_payload(method, url, headers, post_data):
    if "/api/shop/admin/catalog/" in url and method == "POST":
        try:
            parsed = json.loads(post_data or "{}")
        except Exception:
            parsed = {"_raw": post_data}
        STATE["calls"].append({
            "path": url.split("?")[0], "chat_id_header": headers.get("x-chat-id"),
            "body": parsed,
        })
    return _orig_api_payload(method, url, headers, post_data)


h._api_payload = recording_api_payload


def body(page):
    return page.evaluate(
        "() => ({scrollWidth: document.documentElement.scrollWidth, "
        "innerWidth: window.innerWidth, "
        "overflow: document.documentElement.scrollWidth > window.innerWidth + 1})")


def open_admin_moderation(page):
    page.goto("http://127.0.0.1:%d/web/index.html#/shop" % h.PORT,
              wait_until="load")
    page.wait_for_selector("[data-shop-page]", timeout=20000)
    page.click("[data-shop-admin-open]")
    page.wait_for_selector("[data-shop-admin-tab='products']", timeout=15000)
    page.wait_for_timeout(300)
    page.click("[data-shop-admin-product='moderation'] .shop-table__actions button")
    page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
    page.wait_for_selector("[data-shop-admin-authority-priority-field]")
    page.locator("[data-shop-admin-authority-priority-field]").scroll_into_view_if_needed()
    page.wait_for_timeout(250)


def field_state(page):
    return page.evaluate(r"""() => {
      const field = document.querySelector('[data-shop-admin-authority-priority-field]');
      const cb = document.querySelector('[data-shop-admin-authority-priority]');
      const reset = document.querySelector('[data-shop-admin-authority-priority-reset]');
      const src = document.querySelector('[data-shop-admin-authority-priority-source]');
      const label = cb ? cb.closest('label') : null;
      const rect = field ? field.getBoundingClientRect() : null;
      return {
        checked: cb ? !!cb.checked : null,
        disabled: cb ? !!cb.disabled : null,
        label: label ? label.textContent.replace(/\s+/g, ' ').trim() : '',
        description: field ? field.textContent.replace(/\s+/g, ' ').trim() : '',
        source: src ? src.textContent.replace(/\s+/g, ' ').trim() : '',
        resetVisible: !!reset,
        fieldRect: rect ? {x: Math.round(rect.x), y: Math.round(rect.y),
                           w: Math.round(rect.width), h: Math.round(rect.height)} : null,
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
        allowAdminPresent: !!document.querySelector('[data-shop-admin-allow-admin-moderation]'),
      };
    }""")


def click_save(page):
    page.click("[data-shop-admin-save]")
    page.wait_for_selector("[data-shop-admin-editor]", state="detached",
                           timeout=15000)
    page.wait_for_timeout(250)


def reopen_moderation(page):
    page.wait_for_selector("[data-shop-admin-product='moderation']")
    page.click("[data-shop-admin-product='moderation'] .shop-table__actions button")
    page.wait_for_selector("[data-shop-admin-authority-priority-field]")
    page.locator("[data-shop-admin-authority-priority-field]").scroll_into_view_if_needed()
    page.wait_for_timeout(250)


def select_scope(page, title):
    page.click(".scope-trigger")
    page.wait_for_selector("#scope-panel", timeout=10000)
    for option in page.query_selector_all("#scope-panel .scope-option"):
        if title in (option.inner_text() or ""):
            option.click()
            page.wait_for_function(
                "(t) => { const el = document.querySelector('.scope-trigger');"
                " return !!el && (((el.getAttribute('title') || '') + ' ' +"
                " (el.textContent || '')).includes(t)); }",
                arg=title, timeout=10000)
            try:
                page.wait_for_load_state("networkidle", timeout=10000)
            except Exception:
                pass
            page.wait_for_timeout(600)
            return
    raise AssertionError("scope option missing: %s" % title)


def scenario(browser, name, width, height, mobile):
    result = {"name": name, "width": width, "height": height,
              "checks": {}, "failures": [], "console": [], "calls": []}
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              is_mobile=mobile, has_touch=mobile,
                              device_scale_factor=1)
    ctx.add_init_script(h.M.TMA_STUB)
    ctx.add_init_script(
        "() => localStorage.setItem('adminbot.active_chat_id', '%s')" % CHAT)
    ctx.route("**/api/**", lambda route: _fulfill(route, result))
    page = ctx.new_page()
    page.on("console", lambda m: result["console"].append(
        "%s: %s" % (m.type, m.text[:200])) if m.type == "error" else None)
    page.on("pageerror", lambda e: result["failures"].append(
        "pageerror: " + str(e)[:300]))
    try:
        # 1. Chat scope: default inherited ON, independent allow-admin switch.
        open_admin_moderation(page)
        st = field_state(page)
        result["checks"]["chat_initial"] = st
        result["checks"]["page_initial"] = body(page)
        assert st["checked"] is True, st
        assert st["disabled"] is False, st
        assert "Приоритет над администраторами" in st["label"], st
        assert "Восстанавливать действующие ограничения" in st["description"], st
        assert "администратор изменил или снял их вручную" in st["description"], st
        assert st["source"] == "Общая настройка (наследуется).", st
        assert st["allowAdminPresent"] is True, st
        assert result["checks"]["page_initial"]["overflow"] is False
        page.screenshot(path=os.path.join(SHOTS, name + "-chat-inherited.png"))

        # 2. Disable for this chat -> source note changes, save minimal body.
        page.uncheck("[data-shop-admin-authority-priority]")
        page.wait_for_timeout(150)
        st = field_state(page)
        result["checks"]["chat_toggled_off"] = st
        assert st["checked"] is False
        assert st["source"] == "После сохранения появится настройка этого чата.", st
        click_save(page)
        saved_call = STATE["calls"][-1]
        result["calls"].append(saved_call)
        assert saved_call["body"].get("authority_priority") is False, saved_call
        assert "pricing" not in saved_call["body"], saved_call
        assert "enabled" not in saved_call["body"], saved_call
        assert "allow_admin_moderation" not in saved_call["body"], saved_call

        # 3. Reopen: persisted OFF, own-chat source, reset action available.
        reopen_moderation(page)
        st = field_state(page)
        result["checks"]["chat_reopened_off"] = st
        assert st["checked"] is False, st
        assert st["source"] == "Настройка этого чата.", st
        assert st["resetVisible"] is True, st
        page.screenshot(path=os.path.join(SHOTS, name + "-chat-override.png"))

        # 4. Return chat to global inheritance; reopen proves default follows.
        page.once("dialog", lambda dialog: dialog.accept())
        page.click("[data-shop-admin-authority-priority-reset]")
        page.wait_for_selector("[data-shop-admin-editor]", state="detached",
                               timeout=15000)
        page.wait_for_timeout(250)
        reset_call = STATE["calls"][-1]
        result["calls"].append(reset_call)
        assert reset_call["body"].get("authority_priority_reset") is True, reset_call
        assert "pricing" not in reset_call["body"], reset_call
        reopen_moderation(page)
        st = field_state(page)
        result["checks"]["chat_reset_reopened"] = st
        assert st["checked"] is True, st
        assert st["source"] == "Общая настройка (наследуется).", st
        assert st["resetVisible"] is False, st

        # 5. Global scope: common switch OFF persists and chat inherits it.
        if page.query_selector("[data-shop-admin-editor]"):
            page.click("[data-shop-admin-cancel]")
            page.wait_for_selector("[data-shop-admin-editor]", state="detached",
                                   timeout=10000)
        select_scope(page, "Весь бот")
        reopen_moderation(page)
        st = field_state(page)
        result["checks"]["global_initial"] = st
        assert st["checked"] is True, st
        assert st["source"] == "Общая настройка бота.", st
        page.uncheck("[data-shop-admin-authority-priority]")
        page.wait_for_timeout(150)
        st = field_state(page)
        assert st["source"] == "После сохранения изменится общая настройка бота.", st
        click_save(page)
        global_call = STATE["calls"][-1]
        result["calls"].append(global_call)
        assert global_call["body"].get("authority_priority") is False, global_call
        assert "pricing" not in global_call["body"], global_call
        assert "enabled" not in global_call["body"], global_call
        reopen_moderation(page)
        st = field_state(page)
        result["checks"]["global_reopened_off"] = st
        assert st["checked"] is False, st
        assert st["source"] == "Общая настройка бота.", st
        assert st["resetVisible"] is False, st
        result["checks"]["page_global"] = body(page)
        assert result["checks"]["page_global"]["overflow"] is False
        page.screenshot(path=os.path.join(SHOTS, name + "-global-off.png"))

        # 6. Back to chat: global OFF is inherited, no local override.
        if page.query_selector("[data-shop-admin-editor]"):
            page.click("[data-shop-admin-cancel]")
            page.wait_for_selector("[data-shop-admin-editor]", state="detached",
                                   timeout=10000)
        select_scope(page, "Тестовая")
        reopen_moderation(page)
        st = field_state(page)
        result["checks"]["chat_inherits_global_off"] = st
        assert st["checked"] is False, st
        assert st["source"] == "Общая настройка (наследуется).", st
        assert st["resetVisible"] is False, st

        # 7. Non-authorized chat admin sees the control disabled honestly.
        sync_state()
        for prod in fixture["products"][CHAT]:
            if prod.get("key") == "moderation":
                prod["moderation"]["can_edit_authority_priority"] = False
        if page.query_selector("[data-shop-admin-editor]"):
            page.click("[data-shop-admin-cancel]")
            page.wait_for_selector("[data-shop-admin-editor]", state="detached",
                                   timeout=10000)
        page.reload(wait_until="load")
        page.wait_for_selector("[data-shop-page]", timeout=15000)
        page.click("[data-shop-admin-open]")
        page.wait_for_selector("[data-shop-admin-tab='products']", timeout=15000)
        page.wait_for_timeout(400)
        reopen_moderation(page)
        st = field_state(page)
        result["checks"]["chat_readonly"] = st
        assert st["disabled"] is True, st
        assert "Изменять может только владелец проекта" in st["description"], st
        page.screenshot(path=os.path.join(SHOTS, name + "-chat-readonly.png"))
    except AssertionError as exc:
        result["failures"].append("assert: " + str(exc)[:500])
    except Exception as exc:  # noqa: BLE001
        result["failures"].append("scenario: " + repr(exc)[:500])
    finally:
        if result["console"]:
            result["failures"].append(
                "console errors: %s" % "; ".join(result["console"])[:400])
        ctx.close()
    return result


def _fulfill(route, result):
    try:
        status, payload = h._api_payload(
            route.request.method.upper(), route.request.url,
            {k.lower(): v for k, v in (route.request.headers or {}).items()},
            route.request.post_data)
    except Exception as exc:  # noqa: BLE001
        result["failures"].append("api %s: %r" % (route.request.url, exc))
        status, payload = 500, {"error": str(exc)}
    route.fulfill(status=status, content_type="application/json",
                  body=json.dumps(payload, ensure_ascii=False))


def main():
    from playwright.sync_api import sync_playwright

    httpd = h._start_server()
    results = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                for name, width, height, mobile in (
                        ("desktop-1440", 1440, 900, False),
                        ("narrow-1024", 1024, 768, False),
                        ("mobile-390", 390, 844, True),
                        ("mobile-320", 320, 700, True),
                        ("landscape-844", 844, 390, True)):
                    # reset persisted fixture state per viewport
                    STATE.update({"global": True, "chat_overrides": {},
                                  "calls": []})
                    sync_state()
                    for prod in h._fixture_state()["products"][CHAT]:
                        if prod.get("key") == "moderation":
                            prod["moderation"][
                                "can_edit_authority_priority"] = True
                    results.append(scenario(browser, name, width, height,
                                            mobile))
            finally:
                browser.close()
    finally:
        httpd.shutdown()
    report = {"candidate": os.environ.get("CANDIDATE", ""),
              "results": results}
    with open(os.path.join(HERE, "visual_report.json"), "w",
              encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    failures = sum(len(r["failures"]) for r in results)
    print("viewports:", len(results), "failures:", failures)
    for r in results:
        if r["failures"]:
            print(r["name"], r["failures"])
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
