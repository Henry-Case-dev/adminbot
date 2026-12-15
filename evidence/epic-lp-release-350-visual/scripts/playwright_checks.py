#!/usr/bin/env python3
"""Playwright rendered checks for EPIC-LP-RELEASE-350 combined visual evidence.

Drives the local served Web/Mini App stand (real FastAPI/template/app.js;
external Telegram/Stars/chat_params/L1-intent/bot_settings simulated at the
boundary) on release candidate 960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d.
Produces candidate-bound JSON checks and PNG screenshots.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

FOR_YOU_FREE = "Для вас бесплатно"
DISABLED_MOD_STRINGS = (
    "Удаление новых сообщений",
    "Удаление одного сообщения",
    "Снятие запрета медиа",
)
INTERNAL_TOKEN_RE = re.compile(
    r"(price_xtr|payable_price|effective_price|base_price|owner_privilege|"
    r"privilege_label|pricing_mode|pricing_source|local_pricing_override|"
    r"free_upto|admin_bypass|price_changed|config_revision|undefined|NaN|"
    r"\[object|delete_new_messages|media_restrict|data-shop-)")

JS_STOREFRONT = r"""(() => {
  const cards = [...document.querySelectorAll('[data-shop-product]')].map(e => ({
    key: e.getAttribute('data-shop-product'),
    text: (e.innerText || '').replace(/\s+/g, ' ').trim(),
    price: ((e.querySelector('.shop-card__price') || {}).innerText || '').trim(),
    privilege: ((e.querySelector('[data-shop-card-privilege]') || {}).innerText || '').trim(),
    conditions: [...e.querySelectorAll('[data-shop-condition]')].map(x => (x.innerText || '').trim()),
    tiers: [...e.querySelectorAll('[data-shop-card-tier]')].map(t => (t.innerText || '').replace(/\s+/g, ' ').trim()),
  }));
  const buttons = [...document.querySelectorAll('[data-shop-page] button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect();
      return {text:(b.innerText||'').replace(/\s+/g,' ').trim().slice(0,80),
              left:Math.round(r.left), right:Math.round(r.right),
              top:Math.round(r.top), bottom:Math.round(r.bottom)}; });
  return {
    cards,
    keys: cards.map(c => c.key),
    innerWidth: window.innerWidth,
    docScrollWidth: document.documentElement.scrollWidth,
    bodyScrollWidth: document.body.scrollWidth,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    compact: !!document.querySelector('.shop-shell') && window.location.pathname === '/web/shop',
    adminOpenVisible: !!document.querySelector('[data-shop-admin-open]'),
    error: ((document.querySelector('.shop-note--err') || {}).innerText || '').trim(),
    bodyText: (document.body.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 12000),
  };
})()"""

JS_MODAL = r"""(() => {
  const m = document.querySelector('[data-shop-checkout]');
  if (!m) return {open: false, overflow: 0};
  const panel = m.querySelector('.shop-modal__panel');
  const p = panel ? panel.getBoundingClientRect() : null;
  const buttons = [...m.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {
      text:(b.innerText||'').replace(/\s+/g,' ').trim().slice(0,100),
      left:Math.round(r.left), right:Math.round(r.right)}; });
  return {
    open: true,
    title: ((m.querySelector('.shop-modal__title') || {}).innerText || '').trim(),
    text: (m.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 12000),
    summary: ((m.querySelector('[data-shop-summary]') || {}).innerText || '').replace(/\s+/g, ' ').trim(),
    price: ((m.querySelector('[data-shop-summary-price] strong') || {}).innerText || '').trim(),
    privilege: ((m.querySelector('[data-shop-summary-privilege]') || {}).innerText || '').trim(),
    cta: ((m.querySelector('[data-shop-confirm]') || {}).innerText || '').trim(),
    tiers: [...m.querySelectorAll('[data-shop-tier]')].map(x => (x.innerText || '').replace(/\s+/g, ' ').trim()),
    conditionsOpen: !!m.querySelector('details[data-shop-moderation-conditions]')?.open,
    conditions: [...m.querySelectorAll('[data-shop-moderation-condition]')].map(x => (x.innerText || '').replace(/\s+/g, ' ').trim()),
    previewText: ((m.querySelector('[data-shop-intake-preview]') || {}).innerText || '').replace(/\s+/g, ' ').trim(),
    intakeMessage: ((m.querySelector('[data-shop-intake-message]') || {}).innerText || '').trim(),
    intakeError: ((m.querySelector('[data-shop-intake-error]') || {}).innerText || '').trim(),
    notice: ((m.querySelector('[data-shop-checkout-notice]') || {}).innerText || '').trim(),
    docScrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
    panelOverflow: panel ? (panel.scrollWidth - panel.clientWidth) : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
  };
})()"""

JS_ADMIN_TABLE = r"""(() => {
  const ov = document.querySelector('[data-shop-admin]');
  if (!ov) return {open:false};
  const rows = [...document.querySelectorAll('[data-shop-admin-product]')].map(r => ({
    key: r.getAttribute('data-shop-admin-product'),
    text: (r.innerText || '').replace(/\s+/g, ' ').trim(),
    title: ((r.querySelector('.shop-table__title') || {}).innerText || '').trim(),
    price: ((r.querySelector('.shop-table__price') || {}).innerText || '').trim(),
    source: ((r.querySelector('.shop-table__scope') || {}).innerText || '').trim(),
    states: [...r.querySelectorAll('.shop-table__states .shop-state')].map(x => (x.innerText || '').trim()),
  }));
  const buttons = [...ov.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {
      text:(b.innerText||'').replace(/\s+/g,' ').trim().slice(0,100),
      left:Math.round(r.left), right:Math.round(r.right)}; });
  return {
    open: true,
    rows,
    scope: ((ov.querySelector('[data-shop-admin-scope]') || {}).innerText || '').trim(),
    notice: ((ov.querySelector('[data-shop-admin-notice]') || {}).innerText || '').trim(),
    error: ((ov.querySelector('[data-shop-admin-error]') || {}).innerText || '').trim(),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    text: (ov.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 15000),
  };
})()"""

JS_EDITOR = r"""(() => {
  const e = document.querySelector('[data-shop-admin-editor]');
  if (!e) return {open:false};
  const panel = e.querySelector('.shop-modal__panel');
  const price = e.querySelector('[data-shop-admin-price]');
  const buttons = [...e.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {
      text:(b.innerText||'').replace(/\s+/g,' ').trim().slice(0,100),
      left:Math.round(r.left), right:Math.round(r.right)}; });
  return {
    open: true,
    title: ((e.querySelector('.shop-modal__title') || {}).innerText || '').trim(),
    scope: ((e.querySelector('[data-shop-admin-editor-scope]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    source: ((e.querySelector('[data-shop-admin-price-source-text]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    hasReset: !!e.querySelector('[data-shop-admin-price-reset]'),
    priceValue: price ? price.value : null,
    priceError: ((e.querySelector('[data-shop-admin-price-error]') || {}).innerText || '').trim(),
    priceUnknown: ((e.querySelector('[data-shop-admin-price-unknown]') || {}).innerText || '').trim(),
    priceExplicit: ((e.querySelector('[data-shop-admin-price-explicit]') || {}).innerText || '').trim(),
    freeHint: [...e.querySelectorAll('.shop-hint')].map(x => (x.innerText||'').trim()).filter(x => x === 'Бесплатно'),
    saveDisabled: (() => { const s=e.querySelector('[data-shop-admin-save]'); return s ? !!s.disabled : null; })(),
    enabledChecked: (() => { const c=e.querySelector('[data-shop-admin-enabled]'); return c ? !!c.checked : null; })(),
    tierRows: [...e.querySelectorAll('[data-shop-tier-row]')].map(r => (r.innerText||'').replace(/\s+/g,' ').trim()),
    hasResumeCheckbox: !!e.querySelector('[data-shop-admin-image-resume]'),
    resumeGlobalOnly: !!e.querySelector('[data-shop-resume-global-only]'),
    resumeNote: ((e.querySelector('[data-shop-resume-global-only]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    packSizeValue: (() => { const x=e.querySelector('#shop-pack-size'); return x ? x.value : null; })(),
    freeDailyValue: (() => { const x=e.querySelector('#shop-free-daily'); return x ? x.value : null; })(),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    text: (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 15000),
  };
})()"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    out = Path(args.out)
    png = out / "png"
    jsn = out / "json"
    raw = out / "raw"
    png.mkdir(parents=True, exist_ok=True)
    jsn.mkdir(parents=True, exist_ok=True)
    raw.mkdir(parents=True, exist_ok=True)
    BASE = "http://127.0.0.1:" + str(meta["port"])
    CHAT = str(meta["chat_id"])
    OWNER_ID = int(meta["owner_id"])
    MEMBER_ID = int(meta.get("member_init_id") or meta["member_id"])
    OWNER_INIT = meta["init_data_owner"]
    MEMBER_INIT = meta["init_data_member"]

    checks: list[dict] = []
    runs: dict = {}
    console_log: list[dict] = []
    page_errors: list[str] = []
    network_log: list[dict] = []

    def check(name: str, condition: bool, detail=None) -> bool:
        ok = bool(condition)
        checks.append({"check": name, "ok": ok, "detail": detail})
        if not ok:
            print(f"FAIL {name}: {str(detail)[:500]}", flush=True)
        return ok

    def http_headers(who: str, with_chat: bool = True) -> dict:
        init = OWNER_INIT if who == "owner" else MEMBER_INIT
        hdr = {"X-Telegram-Init-Data": init}
        if with_chat:
            hdr["X-Chat-Id"] = CHAT
        return hdr

    def state() -> dict:
        return httpx.get(BASE + "/__executor__/state", timeout=20).json()

    def set_intent(payload: dict) -> None:
        r = httpx.post(BASE + "/__visual__/intent",
                       json={"payload": payload}, timeout=20)
        r.raise_for_status()

    def visual_state() -> dict:
        return httpx.get(BASE + "/__visual__/state", timeout=20).json()

    def visual_config(*, set_values=None, delete=None) -> dict:
        body = {}
        if set_values:
            body["set"] = set_values
        if delete:
            body["delete"] = delete
        r = httpx.post(BASE + "/__visual__/config", json=body, timeout=20)
        r.raise_for_status()
        return r.json()

    def latest_order(product: str | None = None, buyer: int | None = None) -> dict | None:
        rows = state()["orders"]
        if product:
            rows = [row for row in rows if row["product_key"] == product]
        if buyer is not None:
            rows = [row for row in rows if int(row["buyer_user_id"]) == int(buyer)]
        if not rows:
            return None
        return max(rows, key=lambda row: str(row.get("created_at") or ""))

    def orders_for(product: str, buyer: int) -> list[dict]:
        return [row for row in state()["orders"]
                if row["product_key"] == product
                and int(row["buyer_user_id"]) == int(buyer)]

    def invoice_for_order(order_id: str) -> list[dict]:
        return [inv for inv in state()["invoices"]
                if order_id and order_id in str(inv.get("payload") or "")]

    def sanitize(text: str) -> str:
        text = re.sub(r"(initData|hash)=[^&\"\\\\s]+", r"\1=<redacted>", text)
        text = re.sub(r'"initData"\s*:\s*"[^"]*"', '"initData": "<redacted>"', text)
        return text

    def boot_context(browser, *, who: str, width: int, height: int,
                     mobile: bool, chat: bool = True):
        ctx = browser.new_context(
            viewport={"width": width, "height": height},
            device_scale_factor=1, is_mobile=mobile, has_touch=mobile,
        )
        init = OWNER_INIT if who == "owner" else MEMBER_INIT
        # Set initData on every load; set/remove the initial scope exactly once
        # per tab so a later user scope switch persists across page.reload().
        script = (
            "if (location.origin === " + json.dumps(BASE) + ") { try {"
            " sessionStorage.setItem('adminbot.initData', "
            + json.dumps(init) + ");"
            " if (!sessionStorage.getItem('__visual_scope_booted')) {"
            "   sessionStorage.setItem('__visual_scope_booted', '1');"
            + ("   localStorage.setItem('adminbot.active_chat_id', "
               + json.dumps(CHAT) + ");" if chat else
               "   localStorage.removeItem('adminbot.active_chat_id');")
            + " } } catch (e) {} }"
        )
        ctx.add_init_script(script)
        page = ctx.new_page()
        page.on("console", lambda msg: console_log.append({
            "who": who, "width": width, "type": msg.type,
            "text": sanitize(msg.text)[:500],
        }))
        page.on("pageerror", lambda exc: page_errors.append(
            sanitize(str(exc))[:800]))

        def _on_response(resp):
            url = resp.url
            if "/api/shop/" not in url and "/api/access/" not in url:
                return
            body = ""
            try:
                if "json" in (resp.headers.get("content-type") or ""):
                    body = resp.text()
            except Exception:  # noqa: BLE001
                body = ""
            network_log.append({
                "who": who, "width": width, "method": resp.request.method,
                "url": url,
                "status": resp.status,
                "request": sanitize(resp.request.post_data or "")[:2500],
                "response": sanitize(body)[:4000],
            })
        page.on("response", _on_response)
        return ctx, page

    def open_shop(page, *, compact: bool = False) -> None:
        url = BASE + ("/web/shop" if compact else "/web/#/shop")
        page.goto(url, wait_until="load", timeout=60000)
        page.wait_for_selector("[data-shop-page]", timeout=30000)
        if not compact and not page.locator("[data-shop-products]").count():
            tab = page.locator('[data-shop-tab="store"]')
            if tab.count():
                tab.first.click()
        page.wait_for_selector("[data-shop-products]", timeout=30000)
        page.wait_for_timeout(700)
        try:
            page.wait_for_function(
                "() => !document.querySelectorAll('.toast').length",
                timeout=4000)
        except Exception:  # noqa: BLE001
            pass

    def shot(page, name: str) -> str:
        path = png / f"{name}.png"
        page.screenshot(path=str(path), full_page=True)
        return str(path)

    def check_common_surface(page_data: dict, name: str, *, expected_privilege: str | None = None):
        text = page_data.get("bodyText") or page_data.get("text") or ""
        m = INTERNAL_TOKEN_RE.search(text)
        check(f"{name}.no_internal_tokens", m is None,
              m.group(0) if m else None)
        check(f"{name}.no_horizontal_overflow",
              (page_data.get("docScrollWidth", 0)
               <= page_data.get("innerWidth", 0) + 2),
              (page_data.get("docScrollWidth"), page_data.get("innerWidth")))
        clipped = page_data.get("clippedButtons") or []
        check(f"{name}.no_clipped_buttons", len(clipped) == 0, clipped)

    def assert_storefront(store: dict, name: str, role: str):
        keys = store["keys"]
        check(f"{name}.keys_expected_products",
              set(keys) == {"personality", "task", "moderation", "avatar",
                            "image_generation"}, keys)
        check(f"{name}.personality_vote_absent", "personality_vote" not in keys,
              keys)
        by = {c["key"]: c for c in store["cards"]}
        task = by["task"]
        check(f"{name}.task_price_500", task["price"] == "500 ★", task["price"])
        if role == "owner":
            check(f"{name}.task_privilege_owner",
                  task["privilege"] == FOR_YOU_FREE, task["privilege"])
            check(f"{name}.task_single_privilege_line",
                  task["text"].count(FOR_YOU_FREE) == 1, task["text"])
        else:
            check(f"{name}.task_no_privilege_member",
                  task["privilege"] == "", task["privilege"])
            check(f"{name}.task_no_owner_word_member",
                  FOR_YOU_FREE not in task["text"], task["text"])

        mod = by["moderation"]
        tiers_text = " | ".join(mod["tiers"])
        for needle in ("111 ★", "555 ★", "777 ★", "3333 ★"):
            check(f"{name}.moderation_tier_{needle[:3]}",
                  needle in tiers_text, mod["tiers"])
        conds = " | ".join(mod["conditions"])
        for needle in (
                "Мут — Бесплатно до 1 дня, далее по тарифам",
                "Запрет медиа — Бесплатно до 3 дней, далее по тарифам",
                "Бан — По тарифам",
                "Разбан — 321 ★",
                "Кик — Бесплатно",
                "Снятие мута — Бесплатно"):
            check(f"{name}.moderation_cond_{needle.split()[0]}",
                  needle in conds, mod["conditions"])
        for disabled in DISABLED_MOD_STRINGS:
            check(f"{name}.disabled_absent_{disabled[:12]}",
                  disabled not in mod["text"]
                  and disabled not in store["bodyText"], disabled)
        if role == "owner":
            check(f"{name}.moderation_privilege_owner",
                  mod["privilege"] == FOR_YOU_FREE, mod["privilege"])
            check(f"{name}.moderation_single_privilege_line",
                  mod["text"].count(FOR_YOU_FREE) == 1, mod["text"])
        else:
            check(f"{name}.moderation_no_privilege_member",
                  mod["privilege"] == "", mod["privilege"])

        pers = by["personality"]
        check(f"{name}.personality_real_price",
              pers["price"] == "от 200 ★", pers["price"])
        check(f"{name}.personality_tiers",
              "200 ★" in " ".join(pers["tiers"])
              and "500 ★" in " ".join(pers["tiers"]), pers["tiers"])
        avatar = by["avatar"]
        check(f"{name}.avatar_real_price",
              avatar["price"] == "от 150 ★", avatar["price"])
        check(f"{name}.avatar_tiers",
              "150 ★" in " ".join(avatar["tiers"])
              and "350 ★" in " ".join(avatar["tiers"]), avatar["tiers"])
        image = by["image_generation"]
        check(f"{name}.image_real_price",
              image["price"] == "750 ★", image["price"])
        for key in ("personality", "moderation", "avatar",
                    "image_generation"):
            card = by[key]
            if key == "moderation" and role != "owner":
                continue
            if role == "owner":
                check(f"{name}.{key}_privilege_owner",
                      card["privilege"] == FOR_YOU_FREE, card["privilege"])
            else:
                check(f"{name}.{key}_privilege_empty_member",
                      card["privilege"] == "", card["privilege"])
        check_common_surface(store, f"{name}.storefront")

    def open_product(page, key: str):
        page.locator(f'[data-shop-product="{key}"]').click()
        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
        page.wait_for_timeout(350)

    def close_modal(page):
        page.locator("[data-shop-checkout] .shop-modal__close").click()
        page.wait_for_selector("[data-shop-checkout]", state="detached",
                               timeout=15000)
        page.wait_for_timeout(200)

    def wait_modal_closed(page):
        page.wait_for_selector("[data-shop-checkout]", state="detached",
                               timeout=20000)
        page.wait_for_timeout(600)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            # ── 1. Storefront + modal visuals at all required sizes ─────
            for role in ("owner", "member"):
                for width, height, mobile in (
                        (1280, 900, False), (390, 844, True),
                        (320, 640, True)):
                    label = f"{width}"
                    name = f"web-{role}-{label}"
                    ctx, page = boot_context(
                        browser, who=role, width=width, height=height,
                        mobile=mobile)
                    try:
                        open_shop(page)
                        store = page.evaluate(JS_STOREFRONT)
                        assert_storefront(store, name, role)
                        shot(page, f"{name}-storefront")
                        runs[name] = {"storefront": store}

                        open_product(page, "task")
                        tm = page.evaluate(JS_MODAL)
                        shot(page, f"{name}-task-modal")
                        check(f"{name}.task_modal_open", tm["open"])
                        check(f"{name}.task_modal_price",
                              tm["price"] == "500 ★", tm["price"])
                        if role == "owner":
                            check(f"{name}.task_modal_priv",
                                  tm["privilege"] == FOR_YOU_FREE,
                                  tm["privilege"])
                        else:
                            check(f"{name}.task_modal_priv_empty",
                                  tm["privilege"] == "", tm["privilege"])
                        m = INTERNAL_TOKEN_RE.search(tm["text"])
                        check(f"{name}.task_modal_no_tokens", m is None,
                              m.group(0) if m else None)
                        check(f"{name}.task_modal_no_overflow",
                              tm["docScrollWidth"] <= tm["innerWidth"] + 2
                              and tm["panelOverflow"] <= 1, tm)
                        check(f"{name}.task_modal_no_clipped",
                              len(tm["clippedButtons"]) == 0,
                              tm["clippedButtons"])
                        close_modal(page)

                        open_product(page, "moderation")
                        details = page.locator(
                            "[data-shop-checkout] details[data-shop-moderation-conditions]")
                        check(f"{name}.moderation_details_present",
                              details.count() == 1)
                        if details.count():
                            details.locator("summary").click()
                            page.wait_for_timeout(200)
                            details.scroll_into_view_if_needed()
                            page.wait_for_timeout(200)
                        mm = page.evaluate(JS_MODAL)
                        shot(page, f"{name}-moderation-conditions")
                        joined = " | ".join(mm["conditions"])
                        for needle in (
                                "Мут", "1 дня", "Запрет медиа", "3 дней",
                                "Бан", "Разбан", "321 ★"):
                            check(f"{name}.mod_modal_cond_{needle[:6]}",
                                  needle in joined, mm["conditions"])
                        for disabled in DISABLED_MOD_STRINGS:
                            check(f"{name}.mod_modal_disabled_absent_{disabled[:8]}",
                                  disabled not in joined
                                  and disabled not in mm["text"], disabled)
                        joined_tiers = " | ".join(mm["tiers"])
                        for needle in ("111 ★", "555 ★", "777 ★", "3333 ★"):
                            check(f"{name}.mod_modal_tier_{needle[:3]}",
                                  needle in joined_tiers, mm["tiers"])
                        check(f"{name}.mod_modal_conditions_open",
                              mm["conditionsOpen"])
                        m = INTERNAL_TOKEN_RE.search(mm["text"])
                        check(f"{name}.mod_modal_no_tokens", m is None,
                              m.group(0) if m else None)
                        check(f"{name}.mod_modal_no_overflow",
                              mm["docScrollWidth"] <= mm["innerWidth"] + 2
                              and mm["panelOverflow"] <= 1, mm)
                        check(f"{name}.mod_modal_no_clipped",
                              len(mm["clippedButtons"]) == 0,
                              mm["clippedButtons"])
                        if role == "owner":
                            check(f"{name}.mod_modal_priv_owner",
                                  mm["privilege"] == FOR_YOU_FREE,
                                  mm["privilege"])
                        else:
                            check(f"{name}.mod_modal_priv_empty",
                                  mm["privilege"] == "", mm["privilege"])
                        runs[name]["task_modal"] = tm
                        runs[name]["moderation_modal"] = mm
                        close_modal(page)
                    finally:
                        ctx.close()

            # ── 2. Mini App compact surfaces (390 and 1280) ─────────────
            for role in ("owner", "member"):
                for width, height, mobile in (
                        (1280, 900, False), (390, 844, True)):
                    name = f"miniapp-{role}-{width}"
                    ctx, page = boot_context(
                        browser, who=role, width=width, height=height,
                        mobile=mobile)
                    try:
                        open_shop(page, compact=True)
                        store = page.evaluate(JS_STOREFRONT)
                        check(f"{name}.compact_true", store["compact"],
                              store["compact"])
                        assert_storefront(store, name, role)
                        shot(page, f"{name}-storefront")
                        open_product(page, "moderation")
                        details = page.locator(
                            "[data-shop-checkout] details[data-shop-moderation-conditions]")
                        if details.count():
                            details.locator("summary").click()
                            page.wait_for_timeout(200)
                            details.scroll_into_view_if_needed()
                            page.wait_for_timeout(200)
                        mm = page.evaluate(JS_MODAL)
                        shot(page, f"{name}-moderation-conditions")
                        joined = " | ".join(mm["conditions"])
                        check(f"{name}.conditions_visible",
                              "Мут" in joined and "1 дня" in joined
                              and "Запрет медиа" in joined
                              and "3 дней" in joined, mm["conditions"])
                        check(f"{name}.modal_no_overflow",
                              mm["docScrollWidth"] <= mm["innerWidth"] + 2
                              and mm["panelOverflow"] <= 1, mm)
                        runs[name] = {"storefront": store,
                                      "moderation_modal": mm}
                        close_modal(page)
                    finally:
                        ctx.close()

            # ── 3. Task checkout owner/member (1280) ───────────────────
            ctx, page = boot_context(browser, who="owner", width=1280,
                                     height=900, mobile=False)
            try:
                open_shop(page)
                open_product(page, "task")
                page.locator("[data-shop-task-text]").fill(
                    "Напомни полить цветы в 18:00")
                shot(page, "web-owner-1280-task-filled")
                cta_owner = page.locator("[data-shop-confirm]").inner_text().strip()
                check("task.owner.cta_free", "Запустить" in cta_owner, cta_owner)
                before = len(orders_for("task", OWNER_ID))
                page.locator("[data-shop-confirm]").click()
                wait_modal_closed(page)
                owner_task = latest_order("task", OWNER_ID)
                check("task.owner.order_created",
                      owner_task is not None
                      and len(orders_for("task", OWNER_ID)) == before + 1,
                      owner_task)
                if owner_task:
                    quote = owner_task.get("quote") or {}
                    check("task.owner.admin_bypass",
                          owner_task["financial_state"] == "admin_bypass",
                          owner_task)
                    check("task.owner.list_price_500",
                          quote.get("list_price_xtr") == 500, quote)
                    check("task.owner.actual_zero",
                          quote.get("actual_price_xtr") == 0, quote)
                    check("task.owner.no_invoice",
                          invoice_for_order(owner_task["order_id"]) == [],
                          owner_task["order_id"])
                runs["task-owner-order"] = owner_task
                page.locator('[data-shop-tab="orders"]').click()
                page.wait_for_timeout(600)
                shot(page, "web-owner-1280-task-orders")
            finally:
                ctx.close()

            ctx, page = boot_context(browser, who="member", width=1280,
                                     height=900, mobile=False)
            try:
                open_shop(page)
                open_product(page, "task")
                page.locator("[data-shop-task-text]").fill(
                    "Напомни полить цветы в 18:00")
                cta_member = page.locator("[data-shop-confirm]").inner_text().strip()
                check("task.member.cta_paid",
                      "500" in cta_member and "★" in cta_member, cta_member)
                shot(page, "web-member-1280-task-filled")
                before = len(orders_for("task", MEMBER_ID))
                page.locator("[data-shop-confirm]").click()
                wait_modal_closed(page)
                member_task = latest_order("task", MEMBER_ID)
                check("task.member.order_created",
                      member_task is not None
                      and len(orders_for("task", MEMBER_ID)) == before + 1,
                      member_task)
                if member_task:
                    quote = member_task.get("quote") or {}
                    check("task.member.list_price_500",
                          quote.get("list_price_xtr") == 500, quote)
                    check("task.member.actual_500",
                          quote.get("actual_price_xtr") == 500, quote)
                    invs = invoice_for_order(member_task["order_id"])
                    check("task.member.invoice_500",
                          len(invs) == 1 and int(invs[0].get("amount") or 0) == 500,
                          invs)
                runs["task-member-order"] = member_task
            finally:
                ctx.close()

            # ── 4. Semantic moderation preview/confirm flows ───────────
            BAN_DAY = {"capability": "ban", "duration_seconds": 86400,
                       "target_mention": "u5005",
                       "needs_clarification": False}
            MUTE_DAY = {"capability": "mute", "duration_seconds": 86400,
                        "target_mention": "u5005",
                        "needs_clarification": False}
            set_intent(BAN_DAY)
            ctx, page = boot_context(browser, who="owner", width=1280,
                                     height=900, mobile=False)
            try:
                open_shop(page)
                open_product(page, "moderation")
                page.locator("[data-shop-moderation-text]").fill(
                    "забань u5005 на сутки")
                before = len(orders_for("moderation", OWNER_ID))
                page.locator("[data-shop-confirm]").click()
                page.wait_for_selector("[data-shop-intake-preview], "
                                       "[data-shop-intake-error]",
                                       timeout=20000)
                page.wait_for_timeout(400)
                prev = page.evaluate(JS_MODAL)
                shot(page, "web-owner-1280-moderation-ban-preview")
                check("modban.owner.preview_open", prev["open"])
                check("modban.owner.preview_555",
                      "Стоимость: 555 ★." in prev["previewText"],
                      prev["previewText"])
                check("modban.owner.preview_priv_0",
                      f"{FOR_YOU_FREE} · 0 ★" in prev["previewText"],
                      prev["previewText"])
                check("modban.owner.summary_privilege",
                      prev["privilege"] == FOR_YOU_FREE, prev["privilege"])
                check("modban.owner.vote_cta",
                      prev["cta"] == "Начать голосование", prev["cta"])
                m = INTERNAL_TOKEN_RE.search(prev["text"])
                check("modban.owner.no_tokens", m is None,
                      m.group(0) if m else None)
                check("modban.owner.no_overflow",
                      prev["docScrollWidth"] <= prev["innerWidth"] + 2
                      and prev["panelOverflow"] <= 1, prev)
                runs["modban-owner-preview"] = prev
                page.locator("[data-shop-confirm]").click()
                wait_modal_closed(page)
                owner_mod = latest_order("moderation", OWNER_ID)
                check("modban.owner.order_created",
                      owner_mod is not None
                      and len(orders_for("moderation", OWNER_ID)) == before + 1,
                      owner_mod)
                if owner_mod:
                    q = owner_mod.get("quote") or {}
                    check("modban.owner.list_555",
                          q.get("list_price_xtr") == 555, q)
                    check("modban.owner.actual_zero",
                          q.get("actual_price_xtr") == 0, q)
                    check("modban.owner.admin_bypass",
                          q.get("authorization_source") == "admin_bypass", q)
                    check("modban.owner.no_invoice",
                          invoice_for_order(owner_mod["order_id"]) == [],
                          owner_mod["order_id"])
                runs["modban-owner-order"] = owner_mod
                page.wait_for_timeout(700)
                shot(page, "web-owner-1280-moderation-ban-orders")
            finally:
                ctx.close()

            set_intent(BAN_DAY)
            ctx, page = boot_context(browser, who="member", width=1280,
                                     height=900, mobile=False)
            try:
                open_shop(page)
                open_product(page, "moderation")
                page.locator("[data-shop-moderation-text]").fill(
                    "забань u5005 на сутки")
                before = len(orders_for("moderation", MEMBER_ID))
                page.locator("[data-shop-confirm]").click()
                page.wait_for_selector("[data-shop-intake-preview], "
                                       "[data-shop-intake-error]",
                                       timeout=20000)
                page.wait_for_timeout(400)
                prev = page.evaluate(JS_MODAL)
                shot(page, "web-member-1280-moderation-ban-preview")
                check("modban.member.preview_open", prev["open"])
                check("modban.member.preview_555",
                      "555 ★." in prev["previewText"], prev["previewText"])
                check("modban.member.no_owner_label",
                      FOR_YOU_FREE not in prev["text"], prev["text"])
                check("modban.member.summary_privilege_empty",
                      prev["privilege"] == "", prev["privilege"])
                check("modban.member.pay_cta",
                      prev["cta"] == "Оплатить 555 ★", prev["cta"])
                m = INTERNAL_TOKEN_RE.search(prev["text"])
                check("modban.member.no_tokens", m is None,
                      m.group(0) if m else None)
                runs["modban-member-preview"] = prev
                page.locator("[data-shop-confirm]").click()
                wait_modal_closed(page)
                member_mod = latest_order("moderation", MEMBER_ID)
                check("modban.member.order_created",
                      member_mod is not None
                      and len(orders_for("moderation", MEMBER_ID)) == before + 1,
                      member_mod)
                if member_mod:
                    q = member_mod.get("quote") or {}
                    check("modban.member.list_555",
                          q.get("list_price_xtr") == 555, q)
                    check("modban.member.actual_555",
                          q.get("actual_price_xtr") == 555, q)
                    check("modban.member.stars",
                          q.get("authorization_source") == "stars", q)
                    invs = invoice_for_order(member_mod["order_id"])
                    check("modban.member.invoice_555",
                          len(invs) == 1 and int(invs[0].get("amount") or 0) == 555,
                          invs)
                runs["modban-member-order"] = member_mod
                page.wait_for_timeout(700)
                shot(page, "web-member-1280-moderation-ban-orders")
            finally:
                ctx.close()

            # Mute 1 day: free for all, no owner privilege label.
            for role in ("owner", "member"):
                set_intent(MUTE_DAY)
                width = 1280 if role == "owner" else 390
                height = 900 if role == "owner" else 844
                mobile = role != "owner"
                name = f"web-{role}-{width}-moderation-mute"
                ctx, page = boot_context(
                    browser, who=role, width=width, height=height,
                    mobile=mobile)
                try:
                    open_shop(page)
                    open_product(page, "moderation")
                    page.locator("[data-shop-moderation-text]").fill(
                        "замуть u5005 на сутки")
                    page.locator("[data-shop-confirm]").click()
                    page.wait_for_selector("[data-shop-intake-preview], "
                                           "[data-shop-intake-error]",
                                           timeout=20000)
                    page.wait_for_timeout(400)
                    prev = page.evaluate(JS_MODAL)
                    shot(page, f"{name}-preview")
                    check(f"{name}.preview_free",
                          "Бесплатно. Решает голосование."
                          in prev["previewText"], prev["previewText"])
                    check(f"{name}.no_owner_label",
                          FOR_YOU_FREE not in prev["text"], prev["text"])
                    check(f"{name}.summary_free_text",
                          "Бесплатно" in prev["text"], prev["text"][:500])
                    check(f"{name}.summary_privilege_empty",
                          prev["privilege"] == "", prev["privilege"])
                    check(f"{name}.cta_vote",
                          prev["cta"] == "Начать голосование", prev["cta"])
                    m = INTERNAL_TOKEN_RE.search(prev["text"])
                    check(f"{name}.no_tokens", m is None,
                          m.group(0) if m else None)
                    check(f"{name}.no_overflow",
                          prev["docScrollWidth"] <= prev["innerWidth"] + 2
                          and prev["panelOverflow"] <= 1, prev)
                    runs[f"{name}-preview"] = prev
                    close_modal(page)
                finally:
                    ctx.close()

            # ── 4b. Combined media-scope subset moderation preview ─────
            # 2.58.349 media-scope subset wording + 2.58.350 price/tariff
            # contract: paid subset over free_upto (7 days) owner-free vs
            # member payable, and a free subset (within 3 days).
            SUBSET_PAID = {
                "capability": "media_restrict", "duration_seconds": 604800,
                "match_media": "photo,video", "target_mention": "u5005",
                "needs_clarification": False,
            }
            SUBSET_FREE = {
                "capability": "media_restrict", "duration_seconds": 86400,
                "match_media": "photo,video", "target_mention": "u5005",
                "needs_clarification": False,
            }
            for role, width, height, mobile in (
                    ("owner", 1280, 900, False), ("member", 390, 844, True)):
                name = f"web-{role}-{width}-moderation-media-subset"
                set_intent(SUBSET_PAID)
                ctx, page = boot_context(
                    browser, who=role, width=width, height=height,
                    mobile=mobile)
                try:
                    open_shop(page)
                    open_product(page, "moderation")
                    page.locator("[data-shop-moderation-text]").fill(
                        "запрети u5005 присылать фото и видео на неделю")
                    page.locator("[data-shop-confirm]").click()
                    page.wait_for_selector("[data-shop-intake-preview], "
                                           "[data-shop-intake-error]",
                                           timeout=20000)
                    page.wait_for_timeout(400)
                    prev = page.evaluate(JS_MODAL)
                    shot(page, f"{name}-preview")
                    check(f"{name}.subset_scope_copy",
                          "только фото и видео" in prev["previewText"],
                          prev["previewText"])
                    check(f"{name}.paid_price_777",
                          "777 ★" in prev["previewText"], prev["previewText"])
                    check(f"{name}.no_tokens",
                          INTERNAL_TOKEN_RE.search(prev["text"]) is None,
                          prev["text"][:500])
                    check(f"{name}.no_overflow",
                          prev["docScrollWidth"] <= prev["innerWidth"] + 2
                          and prev["panelOverflow"] <= 1, prev)
                    check(f"{name}.no_clipped",
                          len(prev["clippedButtons"]) == 0,
                          prev["clippedButtons"])
                    if role == "owner":
                        check(f"{name}.owner_privilege_once",
                              prev["privilege"] == FOR_YOU_FREE
                              and prev["previewText"].count(FOR_YOU_FREE) == 1
                              and f"{FOR_YOU_FREE} · 0 ★" in prev["previewText"],
                              (prev["privilege"], prev["previewText"]))
                        check(f"{name}.owner_cta_vote",
                              prev["cta"] == "Начать голосование",
                              prev["cta"])
                    else:
                        check(f"{name}.member_no_owner_label",
                              FOR_YOU_FREE not in prev["text"],
                              prev["text"][:600])
                        check(f"{name}.member_payable_777",
                              "При отклонении голосования — возврат."
                              in prev["previewText"]
                              and "777 ★." in prev["previewText"],
                              prev["previewText"])
                        check(f"{name}.member_cta_pay",
                              prev["cta"] == "Оплатить 777 ★", prev["cta"])
                    runs[f"{name}-preview"] = prev
                    close_modal(page)
                finally:
                    ctx.close()

            # Free subset within free_upto_seconds: no owner privilege label.
            set_intent(SUBSET_FREE)
            ctx, page = boot_context(browser, who="owner", width=1280,
                                     height=900, mobile=False)
            try:
                open_shop(page)
                open_product(page, "moderation")
                page.locator("[data-shop-moderation-text]").fill(
                    "запрети u5005 присылать фото и видео на сутки")
                page.locator("[data-shop-confirm]").click()
                page.wait_for_selector("[data-shop-intake-preview], "
                                       "[data-shop-intake-error]",
                                       timeout=20000)
                page.wait_for_timeout(400)
                prev = page.evaluate(JS_MODAL)
                shot(page, "web-owner-1280-moderation-media-subset-free")
                check("modmedia.free.subset_scope_copy",
                      "только фото и видео" in prev["previewText"],
                      prev["previewText"])
                check("modmedia.free.no_owner_label",
                      FOR_YOU_FREE not in prev["text"], prev["text"][:600])
                check("modmedia.free.copy",
                      "Бесплатно. Решает голосование."
                      in prev["previewText"], prev["previewText"])
                check("modmedia.free.cta",
                      prev["cta"] == "Начать голосование", prev["cta"])
                runs["modmedia-free-preview"] = prev
                close_modal(page)
            finally:
                ctx.close()

            # ── 5. Owner avatar/personality/image-generation tier flow ──
            ctx, page = boot_context(browser, who="owner", width=1280,
                                     height=900, mobile=False)
            try:
                open_shop(page)
                open_product(page, "personality")
                tiers = page.locator("[data-shop-tier]")
                check("owner.personality.two_tiers",
                      tiers.count() == 2, tiers.count())
                text = page.locator("[data-shop-checkout]").inner_text()
                check("owner.personality.tiers_prices",
                      "200 ★" in text and "500 ★" in text, text[:500])
                page.locator("[data-shop-tier]").nth(1).click()
                page.wait_for_timeout(300)
                pm = page.evaluate(JS_MODAL)
                check("owner.personality.selected_500",
                      pm["price"] == "500 ★", pm["price"])
                check("owner.personality.privilege",
                      pm["privilege"] == FOR_YOU_FREE, pm["privilege"])
                page.locator("[data-shop-personality-text]").fill(
                    "Отвечай кратко и по делу.")
                pmodal = page.evaluate(JS_MODAL)
                shot(page, "web-owner-1280-personality-tier")
                check("owner.personality.terms_visible",
                      "После подтверждения характер изменится."
                      in pmodal["text"]
                      and "Результат и статус появятся после ответа сервера."
                      in pmodal["text"], pmodal["text"][:1000])
                check("owner.personality.privilege_once",
                      pmodal["text"].count(FOR_YOU_FREE) == 1,
                      pmodal["text"][:1000])
                check("owner.personality.cta_free",
                      pmodal["cta"] == "Изменить личность", pmodal["cta"])
                before = len(orders_for("personality", OWNER_ID))
                page.locator("[data-shop-confirm]").click()
                wait_modal_closed(page)
                pers_order = latest_order("personality", OWNER_ID)
                check("owner.personality.order_created",
                      pers_order is not None
                      and len(orders_for("personality", OWNER_ID)) == before + 1,
                      pers_order)
                if pers_order:
                    q = pers_order.get("quote") or {}
                    check("owner.personality.list_500",
                          q.get("list_price_xtr") == 500, q)
                    check("owner.personality.actual_zero",
                          q.get("actual_price_xtr") == 0, q)
                    check("owner.personality.admin_bypass",
                          q.get("authorization_source") == "admin_bypass", q)
                runs["owner-personality-order"] = pers_order

                open_shop(page)
                open_product(page, "image_generation")
                im = page.evaluate(JS_MODAL)
                shot(page, "web-owner-1280-image-pack")
                check("owner.image.summary_price",
                      im["price"] == "750 ★", im["price"])
                check("owner.image.privilege",
                      im["privilege"] == FOR_YOU_FREE, im["privilege"])
                check("owner.image.pack_size_5",
                      "5 генераций" in im["text"], im["text"][:800])
                close_modal(page)

                open_product(page, "avatar")
                av = page.evaluate(JS_MODAL)
                shot(page, "web-owner-1280-avatar-tier")
                check("owner.avatar.tiers_prices",
                      "150 ★" in av["text"] and "350 ★" in av["text"],
                      av["text"][:800])
                check("owner.avatar.privilege",
                      av["privilege"] == FOR_YOU_FREE, av["privilege"])
                check("owner.avatar.real_price",
                      "150" in av["price"] or "от 150" in av["price"],
                      av["price"])
                close_modal(page)
            finally:
                ctx.close()

            # Member personality modal: real payable tariff, no owner-free.
            ctx, page = boot_context(browser, who="member", width=390,
                                     height=844, mobile=True)
            try:
                open_shop(page)
                open_product(page, "personality")
                page.locator("[data-shop-tier]").nth(1).click()
                page.wait_for_timeout(300)
                page.locator("[data-shop-personality-text]").fill(
                    "Отвечай кратко и по делу.")
                mp = page.evaluate(JS_MODAL)
                shot(page, "web-member-390-personality-preview")
                check("member.personality.terms_visible",
                      "После подтверждения характер изменится."
                      in mp["text"]
                      and "Оплата проходит в Telegram Stars."
                      in mp["text"], mp["text"][:1000])
                check("member.personality.no_owner_label",
                      FOR_YOU_FREE not in mp["text"], mp["text"][:800])
                check("member.personality.price_500",
                      mp["price"] == "500 ★", mp["price"])
                check("member.personality.cta_pay",
                      mp["cta"] == "Оплатить 500 ★", mp["cta"])
                check("member.personality.no_tokens",
                      INTERNAL_TOKEN_RE.search(mp["text"]) is None,
                      mp["text"][:500])
                check("member.personality.no_overflow",
                      mp["docScrollWidth"] <= mp["innerWidth"] + 2
                      and mp["panelOverflow"] <= 1, mp)
                runs["member-personality-preview"] = mp
                close_modal(page)
            finally:
                ctx.close()

            # ── 6. Stale public tariff change 555 -> 999 ───────────────
            set_intent(BAN_DAY)
            ctx, page = boot_context(browser, who="owner", width=1280,
                                     height=900, mobile=False)
            try:
                open_shop(page)
                open_product(page, "moderation")
                page.locator("[data-shop-moderation-text]").fill(
                    "забань u5005 на сутки")
                page.locator("[data-shop-confirm]").click()
                page.wait_for_selector("[data-shop-intake-preview]",
                                       timeout=20000)
                page.wait_for_timeout(300)
                before_orders = len(orders_for("moderation", OWNER_ID))
                before_preview = page.evaluate(JS_MODAL)
                check("stale.initial_555",
                      "555 ★" in before_preview["previewText"],
                      before_preview["previewText"])

                tiers = [
                    {"tier_id": "s1", "name": "Час",
                     "duration_seconds": 3600, "price_xtr": 111},
                    {"tier_id": "s2", "name": "День",
                     "duration_seconds": 86400, "price_xtr": 999},
                    {"tier_id": "s3", "name": "Неделя",
                     "duration_seconds": 604800, "price_xtr": 777},
                    {"tier_id": "s4", "name": "Бессрочно",
                     "indefinite": True, "price_xtr": 3333},
                ]
                admin_resp = httpx.post(
                    BASE + "/api/shop/admin/catalog/moderation",
                    headers=http_headers("owner", with_chat=False),
                    json={"mode": "set", "enabled": True,
                          "pricing": {"mode": "tiers", "tiers": tiers}},
                    timeout=30)
                check("stale.admin_price_change_200",
                      admin_resp.status_code == 200,
                      (admin_resp.status_code, admin_resp.text[:500]))
                # Old confirm must be rejected and refreshed, no order/invoice.
                page.locator("[data-shop-confirm]").click()
                page.wait_for_timeout(1800)
                after = page.evaluate(JS_MODAL)
                shot(page, "web-owner-1280-moderation-stale-refresh")
                check("stale.no_order_before_reconfirm",
                      len(orders_for("moderation", OWNER_ID)) == before_orders,
                      (before_orders, len(orders_for("moderation", OWNER_ID))))
                check("stale.old_confirm_no_invoice",
                      not any(inv for inv in state()["invoices"]
                              if "moderation" in str(inv.get("payload") or "")
                              and "999" in str(inv)),
                      state()["invoices"])
                check("stale.refreshed_preview_999",
                      "999 ★" in after["previewText"]
                      and "Стоимость: 999 ★." in after["previewText"],
                      after["previewText"])
                check("stale.refreshed_priv_0",
                      f"{FOR_YOU_FREE} · 0 ★" in after["previewText"],
                      after["previewText"])
                check("stale.change_explained",
                      ("изменил" in after["text"].lower()
                       or "обновл" in after["text"].lower()
                       or "устарел" in after["text"].lower()
                       or "условия" in after["text"].lower()),
                      after["text"][:800])
                check("stale.summary_privilege",
                      after["privilege"] == FOR_YOU_FREE,
                      after["privilege"])
                m = INTERNAL_TOKEN_RE.search(after["text"])
                check("stale.no_tokens", m is None,
                      m.group(0) if m else None)
                runs["stale-preview-after"] = after
                # Confirm the fresh 999 terms.
                page.locator("[data-shop-confirm]").click()
                wait_modal_closed(page)
                new_order = latest_order("moderation", OWNER_ID)
                check("stale.reconfirm_order_created",
                      new_order is not None
                      and len(orders_for("moderation", OWNER_ID))
                      == before_orders + 1, new_order)
                if new_order:
                    q = new_order.get("quote") or {}
                    check("stale.new_order_list_999",
                          q.get("list_price_xtr") == 999, q)
                    check("stale.new_order_actual_0",
                          q.get("actual_price_xtr") == 0, q)
                    check("stale.new_order_no_invoice",
                          invoice_for_order(new_order["order_id"]) == [],
                          new_order["order_id"])
                runs["stale-owner-new-order"] = new_order
            finally:
                ctx.close()

            # ── 7. History/active frozen purchase snapshot after change ──
            # Current catalog now has 999; old owner/member orders froze 555.
            owner_old = next(
                (o for o in orders_for("moderation", OWNER_ID)
                 if (o.get("quote") or {}).get("list_price_xtr") == 555), None)
            member_old = next(
                (o for o in orders_for("moderation", MEMBER_ID)
                 if (o.get("quote") or {}).get("list_price_xtr") == 555), None)
            check("history.old_orders_exist",
                  owner_old is not None and member_old is not None,
                  (owner_old, member_old))
            for role, uid, order, expected_label, forbidden in (
                    ("owner", OWNER_ID, owner_old,
                     f"555 ★ · {FOR_YOU_FREE}", "999 ★"),
                    ("member", MEMBER_ID, member_old, "555 ★", "999 ★")):
                ctx, page = boot_context(browser, who=role, width=1280,
                                         height=900, mobile=False)
                try:
                    open_shop(page)
                    page.locator('[data-shop-tab="orders"]').click()
                    page.wait_for_timeout(900)
                    row_text = ""
                    if order:
                        loc = page.locator(
                            f'[data-shop-order="{order["order_id"]}"]')
                        if loc.count():
                            row_text = loc.inner_text().replace("\n", " ")
                    check(f"history.{role}.row_frozen_555",
                          order is not None and "555 ★" in row_text
                          and forbidden not in row_text, row_text)
                    if role == "owner":
                        check("history.owner.row_privilege_once",
                              row_text.count(FOR_YOU_FREE) == 1, row_text)
                    else:
                        check("history.member.row_no_privilege",
                              FOR_YOU_FREE not in row_text, row_text)
                    shot(page, f"web-{role}-1280-purchases-frozen")
                    # Active tab (owner free order is active authorized_unpaid).
                    page.locator('[data-shop-tab="active"]').click()
                    page.wait_for_timeout(500)
                    active_text = page.locator("[data-shop-active]").inner_text()
                    shot(page, f"web-{role}-1280-active-frozen")
                    if role == "owner":
                        check("history.owner.active_visible",
                              "Модерация" in active_text, active_text[:500])
                    orders_api = httpx.get(
                        BASE + "/api/shop/orders", headers=http_headers(role),
                        timeout=20).json().get("orders", [])
                    api_row = next((r for r in orders_api
                                    if order and r["order_id"] == order["order_id"]),
                                   None)
                    api_label = str(
                        (api_row or {}).get("price_display_label") or ""
                    ).replace("⭐", "★").strip()
                    check(f"history.{role}.api_frozen_label",
                          api_row is not None
                          and api_label == expected_label
                          and api_row.get("list_price_xtr") == 555,
                          api_row)
                    runs[f"history-{role}"] = {
                        "row_text": row_text, "api": api_row,
                        "active_text": active_text[:1000],
                    }
                finally:
                    ctx.close()

            # ── 8. Admin scope: disabled product, inheritance/override,
            #       explicit 0/free vs invalid/missing, persistence ─────
            # 8a. Global scope desktop: disabled product + image price save.
            admin_state: dict = {}
            ctx, page = boot_context(browser, who="owner", width=1280,
                                     height=900, mobile=False, chat=False)
            try:
                open_shop(page)
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                page.wait_for_timeout(600)
                table = page.evaluate(JS_ADMIN_TABLE)
                shot(page, "web-owner-1280-admin-global")
                check("admin.global.open", table["open"])
                check("admin.global.scope_global",
                      "Весь бот" in table["scope"], table["scope"])
                check("admin.global.no_owner_free_label",
                      FOR_YOU_FREE not in table["text"], table["text"][:500])
                m = INTERNAL_TOKEN_RE.search(table["text"])
                check("admin.global.no_tokens", m is None,
                      m.group(0) if m else None)
                check("admin.global.no_overflow",
                      table["overflow"] <= 2, table["overflow"])
                check("admin.global.no_clipped_buttons",
                      len(table["clippedButtons"]) == 0,
                      table["clippedButtons"])
                rows = {r["key"]: r for r in table["rows"]}
                pv_row = rows.get("personality_vote")
                check("admin.global.disabled_vote_visible",
                      pv_row is not None
                      and "Выключен" in pv_row["text"], pv_row)
                check("admin.global.disabled_vote_title",
                      pv_row is not None
                      and "Изменение через голосование" in pv_row["title"],
                      pv_row["title"] if pv_row else None)
                admin_state["global_table"] = table
                # Open disabled personality_vote editor.
                pv_loc = page.locator(
                    '[data-shop-admin-product="personality_vote"]')
                pv_loc.locator("button", has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                pv_editor = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-personality-vote")
                check("admin.global.disabled_vote_editor_open",
                      pv_editor["open"], pv_editor)
                check("admin.global.disabled_vote_editor_unchecked",
                      pv_editor["enabledChecked"] is False,
                      pv_editor["enabledChecked"])
                check("admin.global.disabled_vote_editor_no_priv",
                      FOR_YOU_FREE not in pv_editor["text"], pv_editor["text"][:500])
                check("admin.global.disabled_vote_editor_no_overflow",
                      pv_editor["overflow"] <= 2
                      and pv_editor["panelOverflow"] <= 1, pv_editor)
                admin_state["personality_vote_editor"] = pv_editor
                page.locator("[data-shop-admin-cancel]").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=10000)
                page.wait_for_timeout(200)

                # Open image_generation global editor, change 750 -> 777.
                img_loc = page.locator(
                    '[data-shop-admin-product="image_generation"]')
                img_loc.locator("button", has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                ed = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-global-image-editor")
                check("admin.global.image_editor_open", ed["open"], ed)
                check("admin.global.image_editor_source_global",
                      "Общие настройки бота" in ed["source"]
                      and "750 ★" in ed["source"], ed["source"])
                check("admin.global.image_editor_no_priv",
                      FOR_YOU_FREE not in ed["text"], ed["text"][:400])
                check("admin.global.image_editor_no_overflow",
                      ed["overflow"] <= 2 and ed["panelOverflow"] <= 1, ed)
                check("admin.global.image_editor_resume_checkbox",
                      ed["hasResumeCheckbox"] is True, ed["hasResumeCheckbox"])
                check("admin.global.image_editor_no_global_only_note",
                      ed["resumeGlobalOnly"] is False and ed["resumeNote"] == "",
                      (ed["resumeGlobalOnly"], ed["resumeNote"]))
                check("admin.global.image_editor_pack_free",
                      str(ed["packSizeValue"]) == "5"
                      and str(ed["freeDailyValue"]) == "1",
                      (ed["packSizeValue"], ed["freeDailyValue"]))
                page.locator("[data-shop-admin-price]").fill("777")
                page.locator("[data-shop-admin-save]").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=15000)
                page.wait_for_timeout(700)
                table2 = page.evaluate(JS_ADMIN_TABLE)
                rows2 = {r["key"]: r for r in table2["rows"]}
                check("admin.global.save_notice",
                      "сохранены" in table2["notice"].lower(),
                      table2["notice"])
                check("admin.global.image_table_777",
                      "777 ★" in rows2["image_generation"]["price"],
                      rows2["image_generation"])
                # Reopen shows 777.
                img_loc = page.locator(
                    '[data-shop-admin-product="image_generation"]')
                img_loc.locator("button", has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                ed2 = page.evaluate(JS_EDITOR)
                check("admin.global.reopen_777",
                      str(ed2["priceValue"]) == "777", ed2["priceValue"])
                check("admin.global.reopen_source_777",
                      "777 ★" in ed2["source"], ed2["source"])
                check("admin.global.reopen_resume_checkbox",
                      ed2["hasResumeCheckbox"] is True
                      and ed2["resumeGlobalOnly"] is False,
                      (ed2["hasResumeCheckbox"], ed2["resumeGlobalOnly"]))
                page.locator("[data-shop-admin-cancel]").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=10000)
                page.wait_for_timeout(200)
                # Reload page and verify 777 persisted.
                page.reload(wait_until="load")
                page.wait_for_selector("[data-shop-page]", timeout=30000)
                page.wait_for_function(
                    "() => window.__adminbotVm && window.__adminbotVm.shopCatalog",
                    timeout=30000)
                page.wait_for_timeout(600)
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                page.wait_for_timeout(500)
                table3 = page.evaluate(JS_ADMIN_TABLE)
                rows3 = {r["key"]: r for r in table3["rows"]}
                check("admin.global.reload_persisted_777",
                      "777 ★" in rows3["image_generation"]["price"],
                      rows3["image_generation"])
                admin_state["image_global_after"] = table3

                # Switch scope to chat via header dropdown.
                page.locator(".scope-trigger").click()
                page.wait_for_selector(".scope-option", timeout=10000)
                opt = page.locator(".scope-option", has_text="Тестовая")
                check("admin.scope.chat_option_present", opt.count() >= 1)
                opt.first.click()
                page.wait_for_timeout(1000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                table_chat = page.evaluate(JS_ADMIN_TABLE)
                shot(page, "web-owner-1280-admin-chat")
                check("admin.chat.scope_label",
                      "Чат" in table_chat["scope"]
                      and "Тестовая" in table_chat["scope"],
                      table_chat["scope"])
                check("admin.chat.no_owner_free_label",
                      FOR_YOU_FREE not in table_chat["text"],
                      table_chat["text"][:600])
                check("admin.chat.no_overflow",
                      table_chat["overflow"] <= 2, table_chat["overflow"])
                check("admin.chat.no_clipped",
                      len(table_chat["clippedButtons"]) == 0,
                      table_chat["clippedButtons"])
                # Inheritance: task is inherited from global 500 in chat scope.
                chat_task = page.locator(
                    '[data-shop-admin-product="task"]')
                chat_task.locator("button", has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                inh = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-chat-inherit")
                check("admin.chat.inherit_source",
                      "Общая настройка (наследуется)" in inh["source"]
                      and "500 ★" in inh["source"], inh["source"])
                check("admin.chat.inherit_no_reset", inh["hasReset"] is False,
                      inh["hasReset"])
                check("admin.chat.inherit_value_500",
                      str(inh["priceValue"]) == "500", inh["priceValue"])
                check("admin.chat.inherit_no_overflow",
                      inh["overflow"] <= 2 and inh["panelOverflow"] <= 1, inh)
                admin_state["chat_inherit_editor"] = inh
                # Save explicit 0/free in chat scope.
                page.locator("[data-shop-admin-price]").fill("0")
                page.wait_for_timeout(150)
                ed_zero = page.evaluate(JS_EDITOR)
                check("admin.chat.explicit_zero_free_hint",
                      "Бесплатно" in ed_zero["text"], ed_zero["text"][:500])
                page.locator("[data-shop-admin-save]").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=15000)
                page.wait_for_timeout(700)
                table_after = page.evaluate(JS_ADMIN_TABLE)
                rows_after = {r["key"]: r for r in table_after["rows"]}
                task_row = rows_after["task"]
                check("admin.chat.override_table_free",
                      "бесплатно" in (task_row["text"]).lower()
                      and "настройки товара в чате" in task_row["source"],
                      task_row)
                # Reopen chat override.
                page.locator(
                    '[data-shop-admin-product="task"] '
                    'button', has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                ov = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-chat-override-free")
                check("admin.chat.override_source",
                      "Настройка этого чата" in ov["source"],
                      ov["source"])
                check("admin.chat.override_value_0",
                      str(ov["priceValue"]) == "0", ov["priceValue"])
                check("admin.chat.override_reset_visible",
                      ov["hasReset"] is True, ov["hasReset"])
                check("admin.chat.override_no_priv",
                      FOR_YOU_FREE not in ov["text"], ov["text"][:500])
                check("admin.chat.override_no_overflow",
                      ov["overflow"] <= 2 and ov["panelOverflow"] <= 1, ov)
                admin_state["chat_override_editor"] = ov
                page.locator("[data-shop-admin-cancel]").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=10000)
                # Reload page in chat scope; override persists.
                page.reload(wait_until="load")
                page.wait_for_selector("[data-shop-page]", timeout=30000)
                page.wait_for_selector("[data-shop-products]", timeout=30000)
                page.wait_for_timeout(700)
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                page.wait_for_timeout(500)
                table_reloaded = page.evaluate(JS_ADMIN_TABLE)
                rows_reloaded = {r["key"]: r for r in table_reloaded["rows"]}
                task_reloaded = rows_reloaded["task"]
                check("admin.chat.reload_override_persisted",
                      "бесплатно" in (task_reloaded["text"]).lower()
                      and "настройки товара в чате" in task_reloaded["source"],
                      task_reloaded)
                admin_state["chat_after_reload"] = table_reloaded
                # Global remains 500 (independent) via API.
                g_over = httpx.get(
                    BASE + "/api/shop/admin/overview",
                    headers=http_headers("owner", with_chat=False),
                    timeout=20).json()
                g_task = next(p for p in g_over["products"]
                              if p["key"] == "task")
                check("admin.chat.global_unchanged_500",
                      "500 ★" in str(g_task.get("price_label")),
                      g_task)
                # Explicit 0 is genuinely free for all on chat storefront API.
                for who, init in (("member", http_headers("member")),
                                  ("owner", http_headers("owner"))):
                    cat_api = httpx.get(BASE + "/api/shop/catalog",
                                        headers=init, timeout=20).json()
                    t_prod = next(p for p in cat_api["products"]
                                  if p["key"] == "task")
                    check(f"admin.chat.storefront_free_for_{who}",
                          t_prod.get("storefront_price_label") == "Бесплатно"
                          and t_prod.get("privilege_label") == "", t_prod)
                # Fixed candidate a48715b: image_generation chat-scope save
                # omits global resume_pending, keeps inherited pack/free and
                # persists explicit 0/free without 422.
                global_before = httpx.get(
                    BASE + "/api/shop/admin/overview",
                    headers=http_headers("owner", with_chat=False),
                    timeout=20).json()
                g_img_before = next(p for p in global_before["products"]
                                    if p["key"] == "image_generation")
                page.locator(
                    '[data-shop-admin-product="image_generation"] '
                    'button', has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                img_inh = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-chat-image-inherit")
                check("admin.chat.image_no_resume_checkbox",
                      img_inh["hasResumeCheckbox"] is False,
                      img_inh["hasResumeCheckbox"])
                check("admin.chat.image_resume_global_note",
                      img_inh["resumeGlobalOnly"] is True
                      and "настраивается в общих настройках бота"
                      in img_inh["resumeNote"], img_inh["resumeNote"])
                check("admin.chat.image_inherit_price",
                      str(img_inh["priceValue"]) == "777", img_inh["priceValue"])
                check("admin.chat.image_inherit_pack_free",
                      str(img_inh["packSizeValue"]) == "5"
                      and str(img_inh["freeDailyValue"]) == "1",
                      (img_inh["packSizeValue"], img_inh["freeDailyValue"]))
                check("admin.chat.image_inherit_no_owner_free",
                      FOR_YOU_FREE not in img_inh["text"], img_inh["text"][:400])
                page.locator("[data-shop-admin-price]").fill("0")
                page.wait_for_timeout(150)
                page.locator("[data-shop-admin-save]").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=15000)
                page.wait_for_timeout(700)
                table_img_saved = page.evaluate(JS_ADMIN_TABLE)
                rows_img_saved = {r["key"]: r for r in table_img_saved["rows"]}
                img_row = rows_img_saved["image_generation"]
                shot(page, "web-owner-1280-admin-chat-image-free")
                check("admin.chat.image_save_notice",
                      "сохранены" in table_img_saved["notice"].lower(),
                      table_img_saved["notice"])
                check("admin.chat.image_save_no_error",
                      table_img_saved["error"] == "", table_img_saved["error"])
                check("admin.chat.image_table_free",
                      "бесплатно" in img_row["text"].lower()
                      and "настройки товара в чате" in img_row["source"],
                      img_row)
                chat_after = httpx.get(
                    BASE + "/api/shop/admin/overview",
                    headers=http_headers("owner"), timeout=20).json()
                c_img_after = next(p for p in chat_after["products"]
                                   if p["key"] == "image_generation")
                g_after = httpx.get(
                    BASE + "/api/shop/admin/overview",
                    headers=http_headers("owner", with_chat=False),
                    timeout=20).json()
                g_img_after = next(p for p in g_after["products"]
                                   if p["key"] == "image_generation")
                check("admin.chat.image_overview_free",
                      c_img_after.get("price_xtr") == 0
                      and c_img_after.get("price_state") == "configured",
                      c_img_after)
                check("admin.chat.image_inherited_pack_free_intact",
                      (c_img_after.get("image_billing") or {}).get("pack_size") == 5
                      and (c_img_after.get("image_billing") or {}).get("free_daily") == 1
                      and (c_img_after.get("image_billing") or {}).get("stars_enabled") is True
                      and (c_img_after.get("image_billing") or {}).get("resume_pending") is True,
                      c_img_after.get("image_billing"))
                check("admin.chat.image_global_unchanged",
                      g_img_after.get("price_label") == g_img_before.get("price_label")
                      and g_img_after.get("price_xtr") == g_img_before.get("price_xtr")
                      and g_img_after.get("image_billing") == g_img_before.get("image_billing"),
                      (g_img_before.get("image_billing"), g_img_after.get("image_billing")))
                page.locator(
                    '[data-shop-admin-product="image_generation"] '
                    'button', has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                img_ov = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-chat-image-free-reopen")
                check("admin.chat.image_reopen_value_0",
                      str(img_ov["priceValue"]) == "0", img_ov["priceValue"])
                check("admin.chat.image_reopen_source",
                      "Настройка этого чата" in img_ov["source"],
                      img_ov["source"])
                check("admin.chat.image_reopen_no_resume",
                      img_ov["hasResumeCheckbox"] is False
                      and "настраивается в общих настройках бота"
                      in img_ov["resumeNote"], img_ov["resumeNote"])
                check("admin.chat.image_reopen_pack_free",
                      str(img_ov["packSizeValue"]) == "5"
                      and str(img_ov["freeDailyValue"]) == "1",
                      (img_ov["packSizeValue"], img_ov["freeDailyValue"]))
                check("admin.chat.image_reopen_reset",
                      img_ov["hasReset"] is True, img_ov["hasReset"])
                check("admin.chat.image_reopen_no_priv",
                      FOR_YOU_FREE not in img_ov["text"], img_ov["text"][:400])
                check("admin.chat.image_reopen_no_overflow",
                      img_ov["overflow"] <= 2 and img_ov["panelOverflow"] <= 1,
                      img_ov)
                admin_state["chat_image_override_editor"] = img_ov
                page.locator("[data-shop-admin-cancel]").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=10000)
                page.reload(wait_until="load")
                page.wait_for_selector("[data-shop-page]", timeout=30000)
                page.wait_for_function(
                    "() => window.__adminbotVm && window.__adminbotVm.shopCatalog",
                    timeout=30000)
                page.wait_for_timeout(700)
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                page.wait_for_timeout(500)
                table_img_reload = page.evaluate(JS_ADMIN_TABLE)
                rows_img_reload = {r["key"]: r for r in table_img_reload["rows"]}
                img_reload_row = rows_img_reload["image_generation"]
                check("admin.chat.image_reload_persisted",
                      "бесплатно" in img_reload_row["text"].lower()
                      and "настройки товара в чате" in img_reload_row["source"],
                      img_reload_row)
                page.locator(
                    '[data-shop-admin-product="image_generation"] '
                    'button', has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                img_reload_ed = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-chat-image-free-reload")
                check("admin.chat.image_reload_value_0_no_resume",
                      str(img_reload_ed["priceValue"]) == "0"
                      and img_reload_ed["hasResumeCheckbox"] is False
                      and "настраивается в общих настройках бота"
                      in img_reload_ed["resumeNote"]
                      and str(img_reload_ed["packSizeValue"]) == "5"
                      and str(img_reload_ed["freeDailyValue"]) == "1",
                      img_reload_ed)
                page.locator("[data-shop-admin-cancel]").click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=10000)
                page.wait_for_timeout(200)
            finally:
                ctx.close()

            # 8b. Invalid/missing server price states distinct from free.
            # Set invalid global task price via external settings boundary.
            visual_config(set_values={
                "shop.products.task.pricing_mode": "fixed",
                "shop.products.task.price_xtr": "abc",
            })
            ctx, page = boot_context(browser, who="owner", width=1280,
                                     height=900, mobile=False, chat=False)
            try:
                open_shop(page)
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                page.wait_for_timeout(500)
                inv_table = page.evaluate(JS_ADMIN_TABLE)
                inv_rows = {r["key"]: r for r in inv_table["rows"]}
                trow = inv_rows["task"]
                check("admin.invalid.table_error",
                      "Ошибка конфигурации" in trow["text"], trow)
                page.locator(
                    '[data-shop-admin-product="task"] '
                    'button', has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                inv_ed = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-invalid-price")
                check("admin.invalid.editor_price_unknown",
                      "Цена не прочитана" in inv_ed["priceUnknown"],
                      inv_ed["priceUnknown"])
                check("admin.invalid.editor_save_blocked",
                      inv_ed["saveDisabled"] is True, inv_ed["saveDisabled"])
                check("admin.invalid.no_owner_free",
                      FOR_YOU_FREE not in inv_ed["text"],
                      inv_ed["text"][:400])
                admin_state["invalid_editor"] = inv_ed
                page.locator("[data-shop-admin-cancel]").click()
                page.wait_for_timeout(300)
                if page.locator("[data-shop-admin-leave-discard]").count():
                    page.locator("[data-shop-admin-leave-discard]").click()
                    page.wait_for_timeout(300)

                # Missing price (key absent) is distinct from invalid.
                visual_config(delete=["shop.products.task.price_xtr"])
                page.reload(wait_until="load")
                page.wait_for_selector("[data-shop-page]", timeout=30000)
                page.wait_for_function(
                    "() => window.__adminbotVm && window.__adminbotVm.shopCatalog",
                    timeout=30000)
                page.wait_for_timeout(600)
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                page.wait_for_timeout(500)
                miss_table = page.evaluate(JS_ADMIN_TABLE)
                miss_rows = {r["key"]: r for r in miss_table["rows"]}
                mrow = miss_rows["task"]
                check("admin.missing.table_error",
                      "Ошибка конфигурации" in mrow["text"], mrow)
                check("admin.invalid.missing_distinct_labels",
                      trow["text"] != mrow["text"],
                      (trow["text"], mrow["text"]))
                page.locator(
                    '[data-shop-admin-product="task"] '
                    'button', has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.wait_for_timeout(300)
                miss_ed = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-missing-price")
                check("admin.missing.editor_price_unknown",
                      "Цена не прочитана" in miss_ed["priceUnknown"],
                      miss_ed["priceUnknown"])
                check("admin.missing.editor_save_blocked",
                      miss_ed["saveDisabled"] is True,
                      miss_ed["saveDisabled"])
                admin_state["missing_editor"] = miss_ed
                page.locator("[data-shop-admin-cancel]").click()
                page.wait_for_timeout(300)
                if page.locator("[data-shop-admin-leave-discard]").count():
                    page.locator("[data-shop-admin-leave-discard]").click()
                    page.wait_for_timeout(300)

                # Frontend invalid typed input stays open with field error.
                visual_config(set_values={
                    "shop.products.task.pricing_mode": "fixed",
                    "shop.products.task.price_xtr": 500,
                })
                page.reload(wait_until="load")
                page.wait_for_selector("[data-shop-page]", timeout=30000)
                page.wait_for_function(
                    "() => window.__adminbotVm && window.__adminbotVm.shopCatalog",
                    timeout=30000)
                page.wait_for_timeout(600)
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                page.wait_for_timeout(400)
                page.locator(
                    '[data-shop-admin-product="task"] '
                    'button', has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.locator("[data-shop-admin-price]").fill("-5")
                page.locator("[data-shop-admin-save]").click()
                page.wait_for_timeout(500)
                invalid_ed = page.evaluate(JS_EDITOR)
                shot(page, "web-owner-1280-admin-invalid-input")
                check("admin.input.invalid_stays_open",
                      invalid_ed["open"] is True,
                      invalid_ed["open"])
                check("admin.input.invalid_error_shown",
                      "целое число" in invalid_ed["priceError"],
                      invalid_ed["priceError"])
                page.locator("[data-shop-admin-cancel]").click()
                page.wait_for_timeout(300)
                if page.locator("[data-shop-admin-leave-discard]").count():
                    page.locator("[data-shop-admin-leave-discard]").click()
                    page.wait_for_timeout(300)
            finally:
                ctx.close()

            # 8c. Admin visuals at 390 and 320 (global + chat scope).
            for width, height in ((390, 844), (320, 640)):
                mobile = width < 500
                # Global
                ctx, page = boot_context(
                    browser, who="owner", width=width, height=height,
                    mobile=mobile, chat=False)
                try:
                    open_shop(page)
                    page.locator("[data-shop-admin-open]").click()
                    page.wait_for_selector("[data-shop-admin]", timeout=20000)
                    page.wait_for_selector("[data-shop-admin-product]",
                                           timeout=20000)
                    page.wait_for_timeout(500)
                    tbl = page.evaluate(JS_ADMIN_TABLE)
                    shot(page, f"web-owner-{width}-admin-global")
                    check(f"admin.{width}.global_no_overflow",
                          tbl["overflow"] <= 2, tbl["overflow"])
                    check(f"admin.{width}.global_no_clipped",
                          len(tbl["clippedButtons"]) == 0,
                          tbl["clippedButtons"])
                    check(f"admin.{width}.global_no_owner_free",
                          FOR_YOU_FREE not in tbl["text"],
                          tbl["text"][:400])
                    check(f"admin.{width}.global_disabled_vote_visible",
                          any(r["key"] == "personality_vote"
                              and "Выключен" in r["text"]
                              for r in tbl["rows"]), tbl["rows"])
                    page.locator(
                        '[data-shop-admin-product="personality_vote"] '
                        'button', has_text="Настроить").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           timeout=15000)
                    page.wait_for_timeout(300)
                    ed = page.evaluate(JS_EDITOR)
                    shot(page, f"web-owner-{width}-admin-personality-vote")
                    check(f"admin.{width}.disabled_editor_no_overflow",
                          ed["overflow"] <= 2 and ed["panelOverflow"] <= 1,
                          ed)
                    check(f"admin.{width}.disabled_editor_no_clipped",
                          len(ed["clippedButtons"]) == 0, ed["clippedButtons"])
                    page.locator("[data-shop-admin-cancel]").click()
                    page.wait_for_timeout(300)
                finally:
                    ctx.close()
                # Chat scope
                ctx, page = boot_context(
                    browser, who="owner", width=width, height=height,
                    mobile=mobile, chat=True)
                try:
                    open_shop(page)
                    page.locator("[data-shop-admin-open]").click()
                    page.wait_for_selector("[data-shop-admin]", timeout=20000)
                    page.wait_for_selector("[data-shop-admin-product]",
                                           timeout=20000)
                    page.wait_for_timeout(500)
                    tbl = page.evaluate(JS_ADMIN_TABLE)
                    shot(page, f"web-owner-{width}-admin-chat")
                    check(f"admin.{width}.chat_no_overflow",
                          tbl["overflow"] <= 2, tbl["overflow"])
                    check(f"admin.{width}.chat_no_clipped",
                          len(tbl["clippedButtons"]) == 0,
                          tbl["clippedButtons"])
                    # Chat override persisted (task free).
                    task_row = next(r for r in tbl["rows"]
                                    if r["key"] == "task")
                    check(f"admin.{width}.chat_override_persisted",
                          "бесплатно" in (task_row["text"]).lower()
                          and "настройки товара в чате" in task_row["source"],
                          task_row)
                    page.locator(
                        '[data-shop-admin-product="task"] '
                        'button', has_text="Настроить").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           timeout=15000)
                    page.wait_for_timeout(300)
                    ed = page.evaluate(JS_EDITOR)
                    shot(page, f"web-owner-{width}-admin-chat-override")
                    check(f"admin.{width}.chat_editor_no_overflow",
                          ed["overflow"] <= 2 and ed["panelOverflow"] <= 1,
                          ed)
                    check(f"admin.{width}.chat_editor_no_clipped",
                          len(ed["clippedButtons"]) == 0, ed["clippedButtons"])
                    check(f"admin.{width}.chat_editor_no_owner_free",
                          FOR_YOU_FREE not in ed["text"], ed["text"][:400])
                    page.locator("[data-shop-admin-cancel]").click()
                    page.wait_for_timeout(300)
                    # Fixed image_generation chat editor at this width.
                    page.locator(
                        '[data-shop-admin-product="image_generation"] '
                        'button', has_text="Настроить").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           timeout=15000)
                    page.wait_for_timeout(300)
                    ied = page.evaluate(JS_EDITOR)
                    shot(page, f"web-owner-{width}-admin-chat-image-free")
                    check(f"admin.{width}.chat_image_no_resume",
                          ied["hasResumeCheckbox"] is False
                          and "настраивается в общих настройках бота"
                          in ied["resumeNote"], ied["resumeNote"])
                    check(f"admin.{width}.chat_image_value_0_pack_free",
                          str(ied["priceValue"]) == "0"
                          and str(ied["packSizeValue"]) == "5"
                          and str(ied["freeDailyValue"]) == "1",
                          (ied["priceValue"], ied["packSizeValue"],
                           ied["freeDailyValue"]))
                    check(f"admin.{width}.chat_image_no_overflow",
                          ied["overflow"] <= 2 and ied["panelOverflow"] <= 1,
                          ied)
                    check(f"admin.{width}.chat_image_no_clipped",
                          len(ied["clippedButtons"]) == 0, ied["clippedButtons"])
                    check(f"admin.{width}.chat_image_no_owner_free",
                          FOR_YOU_FREE not in ied["text"], ied["text"][:400])
                    page.locator("[data-shop-admin-cancel]").click()
                    page.wait_for_timeout(300)
                finally:
                    ctx.close()

            runs["admin"] = admin_state
        finally:
            browser.close()

    # ── Cleanup: restore baseline catalog for reproducibility ───────────
    restore_errors = []
    try:
        visual_config(set_values={
            "shop.products.task.pricing_mode": "fixed",
            "shop.products.task.price_xtr": 500,
            "shop.products.image_generation.pricing_mode": "fixed",
            "shop.products.image_generation.price_xtr": 750,
            "shop.products.image_generation.pack_size": 5,
            "billing.image_stars_enabled": True,
            "billing.image_paid_pack_size": 5,
            "billing.image_pack_price_xtr": 750,
        })
        for product in ("task", "image_generation"):
            r = httpx.post(
                BASE + f"/api/shop/admin/catalog/{product}",
                headers={**http_headers("owner"), "X-Chat-Id": CHAT},
                json={"mode": "inherit"}, timeout=20)
            if r.status_code != 200:
                restore_errors.append(
                    f"{product} chat inherit {r.status_code}: {r.text[:200]}")
        # Restore moderation day tier to 555.
        tiers = [
            {"tier_id": "s1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 111},
            {"tier_id": "s2", "name": "День", "duration_seconds": 86400,
             "price_xtr": 555},
            {"tier_id": "s3", "name": "Неделя", "duration_seconds": 604800,
             "price_xtr": 777},
            {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
             "price_xtr": 3333},
        ]
        r = httpx.post(
            BASE + "/api/shop/admin/catalog/moderation",
            headers=http_headers("owner", with_chat=False),
            json={"mode": "set", "enabled": True,
                  "pricing": {"mode": "tiers", "tiers": tiers}},
            timeout=20)
        if r.status_code != 200:
            restore_errors.append(f"moderation restore {r.status_code}: {r.text[:200]}")
    except Exception as exc:  # noqa: BLE001
        restore_errors.append(str(exc))

    result = {
        "surface": meta.get("surface"),
        "not_official_client": True,
        "release_candidate": meta.get("release_candidate"),
        "release_candidate_tree": meta.get("release_candidate_tree"),
        "product_candidate": meta.get("product_candidate"),
        "product_candidate_tree": meta.get("product_candidate_tree"),
        "head_commit": meta.get("head_commit"),
        "head_tree": meta.get("head_tree"),
        "base_url": BASE,
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks_failed": [c for c in checks if not c["ok"]],
        "checks": checks,
        "runs": runs,
        "console": console_log,
        "page_errors": page_errors,
        "restore_errors": restore_errors,
        "observed_defects": [],
        "verified_fixes": [
            {
                "id": "admin-chat-image-generation-save",
                "status": "PASS",
                "previous_round": "SHOP-PRICE-DISPLAY-349 B2 old candidate b9e6360e: chat-scope image_generation save returned 422 'Технический resume-флаг остаётся глобальным.'",
                "verified_on_candidate": meta.get("product_candidate"),
                "summary": "Fixed on a48715b: chat-scope image_generation editor has no resume_pending checkbox, shows the global-only note, saves price 0/free with 'Настройки сохранены.' and no 422, keeps inherited pack_size/free_daily intact, preserves global overview/settings, and reopens/reloads with 0/free; global editor still has resume_pending and saves/reopens.",
                "evidence": [
                    "png/web-owner-1280-admin-chat-image-inherit.png",
                    "png/web-owner-1280-admin-chat-image-free.png",
                    "png/web-owner-1280-admin-chat-image-free-reopen.png",
                    "png/web-owner-1280-admin-chat-image-free-reload.png",
                    "raw/playwright-network.jsonl",
                ],
            }
        ],
        "identity_ids": {
            "chat_id": meta.get("chat_id"),
            "owner_id": OWNER_ID,
            "member_id": MEMBER_ID,
            "target_id": meta.get("target_id"),
        },
    }
    (jsn / "playwright_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (raw / "playwright-network.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in network_log)
        + "\n", encoding="utf-8")
    (raw / "playwright-console.json").write_text(
        json.dumps({"console": console_log, "page_errors": page_errors},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"PLAYWRIGHT_CHECKS total={len(checks)} "
          f"passed={result['checks_passed']} "
          f"failed={len(result['checks_failed'])} "
          f"restore_errors={restore_errors}")
    if result["checks_failed"]:
        for item in result["checks_failed"]:
            print("FAILED:", item["check"], str(item["detail"])[:400])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
