#!/usr/bin/env python3
"""Playwright rendered checks and screenshots for the local Web/Mini App stand.

Labels inside JSON make the surface explicit: a local served stand (real app
code, isolated external boundaries), not an official Telegram client.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

E = Path(__file__).resolve().parents[1]
META = json.load(open(sys.argv[1], encoding="utf-8"))
BASE = "http://127.0.0.1:" + str(META["port"])
CHAT = str(META["chat_id"])
PNG = E / "png"
JSON = E / "json"

JS_STOREFRONT = r"""(() => {
  const cards = [...document.querySelectorAll('[data-shop-product]')].map(e => ({
    key: e.getAttribute('data-shop-product'),
    text: (e.innerText || '').replace(/\s+/g, ' ').trim(),
    price: (e.querySelector('.shop-card__price') || {}).innerText || '',
    privilege: (e.querySelector('[data-shop-card-privilege]') || {}).innerText || '',
    conditions: [...e.querySelectorAll('[data-shop-condition]')].map(x => (x.innerText || '').trim()),
    tiers: [...e.querySelectorAll('[data-shop-card-tier]')].map(t => (t.innerText || '').replace(/\s+/g, ' ').trim()),
  }));
  return {
    cards,
    keys: cards.map(c => c.key),
    innerWidth: window.innerWidth,
    docScrollWidth: document.documentElement.scrollWidth,
    bodyScrollWidth: document.body.scrollWidth,
    compact: !!document.querySelector('[data-shop-page]'),
    error: (document.querySelector('.shop-note--err') || {}).innerText || '',
  };
})()"""

JS_MODAL = r"""(() => {
  const m = document.querySelector('[data-shop-checkout]');
  if (!m) return {open: false};
  return {
    open: true,
    title: (m.querySelector('.shop-modal__title') || {}).innerText || '',
    summary: (m.querySelector('[data-shop-summary]') || {}).innerText || '',
    price: (m.querySelector('[data-shop-summary-price] strong') || {}).innerText || '',
    privilege: (m.querySelector('[data-shop-summary-privilege]') || {}).innerText || '',
    tiers: [...m.querySelectorAll('[data-shop-tier]')].map(x => (x.innerText || '').replace(/\s+/g, ' ').trim()),
    conditionsOpen: !!m.querySelector('details[data-shop-moderation-conditions]')?.open,
    conditions: [...m.querySelectorAll('[data-shop-moderation-condition]')].map(x => (x.innerText || '').replace(/\s+/g, ' ').trim()),
    docScrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  };
})()"""


def _new_page(browser, *, width: int, height: int, mobile: bool, init_data: str):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
        is_mobile=mobile,
        has_touch=mobile,
    )
    page = ctx.new_page()
    page.add_init_script(
        "if (location.origin === " + json.dumps(BASE) + ") { try {"
        " sessionStorage.setItem('adminbot.initData', "
        + json.dumps(init_data) + ");"
        " localStorage.setItem('adminbot.active_chat_id', "
        + json.dumps(CHAT) + ");"
        " } catch (e) {} }"
    )
    return ctx, page


def _wait_store(page):
    page.wait_for_selector("[data-shop-products]", timeout=20000)
    page.wait_for_timeout(600)


def main() -> int:
    rec = {
        "surface": "local served Web/Mini App stand (real app code; "
                   "external Telegram/Stars/chat_params simulated)",
        "not_official_client": True,
        "candidate": META["candidate"],
        "base_url": BASE,
        "runs": {},
        "checks": {},
    }
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for role, init_data in (("owner", META["init_data_owner"]),
                                ("member", META["init_data_member"])):
            for width, height, mobile, label in (
                    (1280, 900, False, "1280"),
                    (390, 844, True, "390")):
                ctx, page = _new_page(
                    browser, width=width, height=height, mobile=mobile,
                    init_data=init_data)
                page.goto(BASE + "/web/#/shop", wait_until="load")
                _wait_store(page)
                store = page.evaluate(JS_STOREFRONT)
                page.screenshot(
                    path=str(PNG / f"web-{role}-{label}-storefront.png"),
                    full_page=True)
                rec["runs"][f"web-{role}-{label}"] = {"storefront": store}

                task = next((c for c in store["cards"]
                             if c["key"] == "task"), None)
                if task is None:
                    raise AssertionError(f"task card missing for {role}")
                if role == "owner":
                    assert "500 ★" in task["price"], task
                    assert task["privilege"] == "Для вас бесплатно", task
                else:
                    assert "500 ★" in task["price"], task
                    assert task["privilege"] == "", task
                assert "500 ★" not in task.get("conditions", [])

                page.locator('[data-shop-product="task"]').click()
                page.wait_for_selector("[data-shop-checkout]", timeout=10000)
                page.wait_for_timeout(350)
                task_modal = page.evaluate(JS_MODAL)
                page.screenshot(
                    path=str(PNG / f"web-{role}-{label}-task-checkout.png"))
                rec["runs"][f"web-{role}-{label}"]["task_checkout"] = task_modal
                assert task_modal["open"] and task_modal["price"] == "500 ★"
                if role == "owner":
                    assert task_modal["privilege"] == "Для вас бесплатно"
                else:
                    assert task_modal["privilege"] == ""
                page.locator(".shop-modal__close").click()
                page.wait_for_timeout(200)

                page.locator('[data-shop-product="moderation"]').click()
                page.wait_for_selector("[data-shop-checkout]", timeout=10000)
                page.wait_for_timeout(350)
                details = page.locator(
                    "[data-shop-checkout] details[data-shop-moderation-conditions]")
                if details.count():
                    details.locator("summary").click()
                    page.wait_for_timeout(200)
                    details.scroll_into_view_if_needed()
                    page.wait_for_timeout(200)
                mod_modal = page.evaluate(JS_MODAL)
                page.screenshot(
                    path=str(PNG / f"web-{role}-{label}-moderation-conditions.png"))
                rec["runs"][f"web-{role}-{label}"]["moderation_checkout"] = mod_modal
                joined_conditions = " | ".join(mod_modal["conditions"])
                assert mod_modal["conditionsOpen"], mod_modal
                assert "Мут" in joined_conditions and "1 дня" in joined_conditions, mod_modal
                assert "Запрет медиа" in joined_conditions and "3 дней" in joined_conditions, mod_modal
                assert "Разбан" in joined_conditions and "321 ★" in joined_conditions, mod_modal
                assert "Удаление новых сообщений" not in joined_conditions
                assert "Снятие запрета медиа" not in joined_conditions
                joined_tiers = " | ".join(mod_modal["tiers"])
                for needle in ("111 ★", "555 ★", "777 ★", "3333 ★"):
                    assert needle in joined_tiers, (needle, mod_modal["tiers"])
                page.locator(".shop-modal__close").click()
                page.wait_for_timeout(200)

                # Disabled product absent; moderation conditions on card too.
                assert "personality_vote" not in store["keys"], store["keys"]
                mod_card = next(c for c in store["cards"]
                                if c["key"] == "moderation")
                cond_text = " | ".join(mod_card["conditions"])
                assert "Мут" in cond_text and "1 дня" in cond_text, mod_card
                assert "Запрет медиа" in cond_text and "3 дней" in cond_text
                assert "Удаление новых сообщений" not in cond_text
                assert store["docScrollWidth"] <= store["innerWidth"] + 2, store
                rec["checks"][f"web-{role}-{label}"] = "PASS"
                ctx.close()

            # Mini App compact page at mobile and desktop widths.
            for width, height, mobile, label in (
                    (390, 844, True, "390"),
                    (1280, 900, False, "1280")):
                ctx, page = _new_page(
                    browser, width=width, height=height, mobile=mobile,
                    init_data=init_data)
                page.goto(BASE + "/web/shop", wait_until="load")
                _wait_store(page)
                store = page.evaluate(JS_STOREFRONT)
                page.screenshot(
                    path=str(PNG / f"miniapp-{role}-{label}-storefront.png"),
                    full_page=True)
                rec["runs"][f"miniapp-{role}-{label}"] = {"storefront": store}
                assert "personality_vote" not in store["keys"], store["keys"]
                task = next(c for c in store["cards"] if c["key"] == "task")
                assert "500 ★" in task["price"], task
                if role == "owner":
                    assert task["privilege"] == "Для вас бесплатно", task
                else:
                    assert task["privilege"] == "", task
                mod_card = next(c for c in store["cards"]
                                if c["key"] == "moderation")
                assert mod_card["conditions"], mod_card
                assert store["docScrollWidth"] <= store["innerWidth"] + 2, store
                rec["checks"][f"miniapp-{role}-{label}"] = "PASS"
                ctx.close()
        browser.close()

    (JSON / "web_visual_checks.json").write_text(
        json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WEB_VISUAL_CHECKS ", json.dumps(rec["checks"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
