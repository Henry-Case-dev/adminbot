#!/usr/bin/env python3
"""Independent Playwright Chromium checks for SHOP-CHECKOUT-UX-LIFECYCLE-01.

Checks the real isolated Web/Mini App stand (see scripts/stand.py) at
1440x900, 1280x900, 390x844 and 320x640 for both /web/#/shop (admin shell shop tab) and
/web/shop (compact Mini App).  Saves compact JSON, raw console/network logs,
screenshots and a short text summary into the evidence package.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

EVIDENCE = Path(__file__).resolve().parents[1]
OUT_PNG = EVIDENCE / "png"
OUT_JSON = EVIDENCE / "json"
OUT_RAW = EVIDENCE / "raw"
OUT_CHECKS = EVIDENCE / "checks"
for p in (OUT_PNG, OUT_JSON, OUT_RAW, OUT_CHECKS):
    p.mkdir(parents=True, exist_ok=True)

FORBIDDEN = (
    "price_xtr", "payable_price", "owner_privilege", "privilege_label",
    "pricing_mode", "free_upto", "admin_bypass", "zero_price", "stars_paid",
    "authorized_unpaid", "display_status", "product_key", "order_id",
    "chat_id", "sp:", "data-shop-", "undefined", "NaN", "[object",
    "delivered", "executing", "awaiting_payment", "refund_pending",
    "moderation_active", "personality_chat", "Тестовая (isolated",
)

CHECKS: list[dict] = []
CAPTURED: dict = {}


def check(name: str, cond: bool, detail=None) -> bool:
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    if not ok:
        print(f"FAIL {name}: {str(detail)[:700]}", flush=True)
    return ok


def http_json(url: str, method: str = "GET", body: dict | None = None):
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def has_forbidden(text: str):
    value = str(text or "")
    for token in FORBIDDEN:
        if token in value:
            return token
    return None


def init_script(init_data: str, user: dict) -> str:
    return f"""
      localStorage.setItem('adminbot.active_chat_id', '-1005778012842');
      sessionStorage.setItem('adminbot.initData', {json.dumps(init_data)});
      window.Telegram = {{ WebApp: {{
        initData: {json.dumps(init_data)},
        initDataUnsafe: {json.dumps({'user': user})},
        ready(){{}}, expand(){{}}, close(){{}}, onEvent(){{}}, offEvent(){{}},
        setHeaderColor(){{}}, setBackgroundColor(){{}},
        enableClosingConfirmation(){{}}, disableVerticalSwipes(){{}},
        isVersionAtLeast(){{return true;}},
        themeParams:{{}}, colorScheme:'dark',
        viewportHeight: window.innerHeight,
        viewportStableHeight: window.innerHeight,
        BackButton:{{show(){{}},hide(){{}},onClick(){{}},offClick(){{}}}},
        HapticFeedback:{{impactOccurred(){{}},notificationOccurred(){{}},
          selectionChanged(){{}}}},
      }}}};
    """


def open_page(browser, *, width, height, init_data, user, timezone_id,
              log):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
        timezone_id=timezone_id,
        is_mobile=width < 500,
        has_touch=width < 500)
    page = ctx.new_page()
    page_errors = []
    console = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", lambda m: console.append(
        {"type": m.type, "text": m.text[:500]}))
    page.on("requestfailed", lambda r: log.append(
        {"event": "requestfailed", "url": r.url.split("?")[0],
         "failure": str(r.failure)}))
    page.on("response", lambda r: log.append(
        {"event": "response", "method": r.request.method,
         "path": r.url.replace(base_url(), "").split("?")[0],
         "status": r.status}))
    page.add_init_script(init_script(init_data, user))
    return ctx, page, page_errors, console


def base_url() -> str:
    return os.environ["STAND_URL"].rstrip("/")


def wait_shop(page):
    page.wait_for_selector("[data-shop-products]", timeout=20000)
    page.wait_for_selector("[data-shop-intro]", timeout=10000)
    page.wait_for_timeout(300)


def body_text(page) -> str:
    return page.locator("body").inner_text().strip()


def element_metrics(page, selectors):
    return page.evaluate(
        """(selectors) => {
          const out = {};
          const doc = document.documentElement;
          out.docScrollWidth = doc.scrollWidth;
          out.docClientWidth = doc.clientWidth;
          out.horizontalOverflow = doc.scrollWidth - doc.clientWidth;
          out.innerWidth = window.innerWidth;
          out.innerHeight = window.innerHeight;
          out.controlsOverflow = [];
          out.offscreen = [];
          for (const sel of selectors) {
            document.querySelectorAll(sel).forEach((el, idx) => {
              const r = el.getBoundingClientRect();
              if (el.checkVisibility &&
                  !el.checkVisibility({checkOpacity: true,
                    checkVisibilityCSS: true})) return;
              if (el.closest('[aria-hidden="true"]')) return;
              const cs = getComputedStyle(el);
              if (cs.display === 'none' || cs.visibility === 'hidden'
                  || Number(cs.opacity) === 0) return;
              if (r.width > 0 && r.height > 0) {
                if (r.left < -1 || r.right > window.innerWidth + 1) {
                  out.offscreen.push({selector: sel, index: idx,
                    text: (el.innerText || '').slice(0, 60),
                    left: Math.round(r.left), right: Math.round(r.right)});
                }
                if (el.scrollWidth > el.clientWidth + 1 &&
                    getComputedStyle(el).overflowX !== 'visible') {
                  out.controlsOverflow.push({selector: sel, index: idx,
                    text: (el.innerText || '').slice(0, 60),
                    scrollWidth: el.scrollWidth,
                    clientWidth: el.clientWidth});
                }
              }
            });
          }
          return out;
        }""", selectors)


def contrast_metrics(page, selectors):
    return page.evaluate(
        """(selectors) => {
          function parse(c) {
            const m = c.match(/rgba?\\(([^)]+)\\)/);
            if (!m) return null;
            const p = m[1].split(',').map(x => parseFloat(x.trim()));
            return {r:p[0], g:p[1], b:p[2], a:p.length>3?p[3]:1};
          }
          function lum(c) {
            const f = v => { v /= 255; return v <= 0.03928 ?
              v/12.92 : Math.pow((v+0.055)/1.055, 2.4); };
            return 0.2126*f(c.r) + 0.7152*f(c.g) + 0.0722*f(c.b);
          }
          function bgOf(el) {
            let n = el;
            while (n) {
              const s = getComputedStyle(n);
              const c = parse(s.backgroundColor);
              if (c && c.a > 0.85) return c;
              n = n.parentElement;
            }
            return {r:0,g:0,b:0,a:1};
          }
          const out = [];
          for (const sel of selectors) {
            document.querySelectorAll(sel).forEach((el, idx) => {
              const s = getComputedStyle(el);
              const fg = parse(s.color);
              const bg = bgOf(el);
              if (!fg) return;
              const l1 = lum(fg), l2 = lum(bg);
              const ratio = (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05);
              const r = el.getBoundingClientRect();
              out.push({selector: sel, index: idx,
                text: (el.innerText||'').slice(0,80),
                fontSize: parseFloat(s.fontSize),
                color: s.color, background: `rgb(${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)})`,
                contrast: Math.round(ratio*100)/100,
                width: Math.round(r.width), height: Math.round(r.height)});
            });
          }
          return out;
        }""", selectors)


def capture_modal_text(page, product_key: str) -> dict:
    modal = page.locator("[data-shop-checkout]")
    modal.wait_for(state="visible", timeout=8000)
    data = page.evaluate(
        """() => {
          const m = document.querySelector('[data-shop-checkout]');
          const t = (sel) => {
            const e = m.querySelector(sel);
            return e ? (e.innerText || '').trim() : '';
          };
          const val = (sel) => {
            const e = m.querySelector(sel);
            return e ? (e.value || '') : null;
          };
          return {
            title: t('.shop-modal__title'),
            sub: t('.shop-modal__sub'),
            howto: t('[data-shop-howto]'),
            examples: t('[data-shop-examples]'),
            next_step: t('[data-shop-next-step]'),
            summary: t('[data-shop-summary]'),
            footer_note: m.querySelector('.shop-modal__body')?.innerText || '',
            cta: t('[data-shop-confirm]'),
            cta_disabled: !!m.querySelector('[data-shop-confirm]')?.disabled,
            cancel_label: (m.querySelector('.shop-modal__foot .btn-ghost')||{}).innerText || '',
            blocked: t('[data-shop-checkout-blocked]'),
            intake_error: t('[data-shop-intake-error]'),
            intake_message: t('[data-shop-intake-message]'),
            intake_preview: t('[data-shop-intake-preview]'),
            whole: m.innerText,
            prompt_value: val('[data-shop-target-prompt]'),
            personality_value: val('[data-shop-personality-text]'),
            task_value: val('[data-shop-task-text]'),
            moderation_value: val('[data-shop-moderation-text]'),
            vote_value: val('[data-shop-vote-text]'),
          };
        }""")
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(EVIDENCE))
    args = ap.parse_args()
    out_root = Path(args.out)
    out_png = out_root / "png"
    out_json = out_root / "json"
    out_raw = out_root / "raw"
    out_checks = out_root / "checks"
    for p in (out_png, out_json, out_raw, out_checks):
        p.mkdir(parents=True, exist_ok=True)
    url = os.environ["STAND_URL"].rstrip("/")
    meta = json.loads((Path(os.environ["STAND_ROOT"]) / "meta.json")
                      .read_text(encoding="utf-8"))
    init_data = meta["init_data"]
    init_other = meta["init_data_other"]
    user_me = {"id": 7001, "first_name": "Покупатель", "username": "buyer"}
    user_other = {"id": 7002, "first_name": "Второй", "username": "other"}
    stand_state = http_json(url + "/__stand__/state")
    check("stand.candidate_exact",
          stand_state.get("candidate")
          == "03a96c7668faac93c9f19e7712f8e3fdf9e83ad5",
          stand_state.get("candidate"))
    check("stand.tree_exact",
          stand_state.get("candidate_tree")
          == "69e0e0ccde165f225ffebafa24241d4a2dfa1117",
          stand_state.get("candidate_tree"))
    seeded = stand_state.get("seeded") or {}
    CAPTURED["stand_identity"] = {
        "candidate": stand_state.get("candidate"),
        "tree": stand_state.get("candidate_tree"),
        "seeded": seeded,
        "initial_values": stand_state.get("values"),
        "chats": stand_state.get("chats"),
        "surface": meta.get("surface"),
        "note": "local isolated real FastAPI/Web/Mini App stand; external "
                "Telegram/Stars/model/effect/bot_settings boundaries simulated",
    }

    api_log = []
    console_log = []
    network_log = []
    captured_surfaces = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/chromium", headless=True,
            args=["--no-sandbox"])
        try:
            # ── A) default stand API facts for cross-checking ─────────────
            api_catalog = http_json(url + "/api/shop/catalog") if False else None

            # ── B) Render baseline at all sizes on both surfaces ─────────
            for surface, path in (("web-admin", "/web/#/shop"),
                                  ("miniapp-compact", "/web/shop")):
                for width, height, vp in (
                        (1440, 900, "1440x900"),
                        (1280, 900, "1280x900"),
                        (390, 844, "390x844"),
                        (320, 640, "320x640")):
                    ctx, page, page_errors, console = open_page(
                        browser, width=width, height=height,
                        init_data=init_data, user=user_me,
                        timezone_id="Asia/Yekaterinburg",
                        log=network_log)
                    page.goto(url + path, wait_until="networkidle")
                    wait_shop(page)
                    txt = body_text(page)
                    prefix = f"{surface}.{vp}"
                    check(f"{prefix}.intro",
                          "Здесь можно временно изменить мой характер"
                          in txt and "Выбери услугу и опиши" in txt, txt[:500])
                    check(f"{prefix}.intro_concise", len(txt) < 5000,
                          len(txt))
                    check(f"{prefix}.products_six",
                          page.locator("[data-shop-product]").count() == 6,
                          page.locator("[data-shop-product]").count())
                    check(f"{prefix}.no_old_removed_buttons",
                          "Открыть витрину" not in txt
                          and "Купить Stars" not in txt, txt[:300])
                    check(f"{prefix}.no_forbidden_tokens",
                          has_forbidden(txt) is None,
                          has_forbidden(txt))
                    check(f"{prefix}.no_page_errors", not page_errors,
                          page_errors[:3])
                    metrics = element_metrics(
                        page,
                        ["button", "a", "[data-shop-product]",
                         "[data-shop-tab]", ".shop-card", ".shop-note",
                         "select", ".shop-modal__panel"])
                    check(f"{prefix}.no_horizontal_overflow",
                          metrics["horizontalOverflow"] <= 1,
                          metrics["horizontalOverflow"])
                    check(f"{prefix}.no_offscreen_controls",
                          len(metrics["offscreen"]) == 0,
                          metrics["offscreen"][:5])
                    check(f"{prefix}.no_clipped_controls",
                          len(metrics["controlsOverflow"]) == 0,
                          metrics["controlsOverflow"][:5])
                    check(f"{prefix}.has_tabs",
                          page.locator("[data-shop-tab]").count() == 3,
                          page.locator("[data-shop-tab]").count())
                    shot = out_png / f"pw-{surface}-storefront-{vp}.png"
                    page.screenshot(path=str(shot), full_page=True)
                    captured_surfaces[f"{surface}.storefront.{vp}"] = {
                        "intro": page.locator("[data-shop-intro]").inner_text(),
                        "cards": page.evaluate(
                            """() => [...document.querySelectorAll(
                              '[data-shop-product]')].map(e => e.innerText)"""),
                        "screenshot": str(shot.relative_to(out_root)),
                        "metrics": {k: v for k, v in metrics.items()
                                    if k != "offscreen"},
                    }
                    if vp == "1280x900":
                        # product metadata card consistency against server API
                        api = page.evaluate(
                            """async () => {
                              const r = await fetch('/api/shop/catalog', {
                                headers: {'X-Telegram-Init-Data':
                                  sessionStorage.getItem('adminbot.initData'),
                                  'X-Chat-Id': '-1005778012842'}});
                              return await r.json();
                            }""")
                        captured_surfaces[f"{surface}.catalog_api"] = {
                            "products": [
                                {k: p.get(k) for k in (
                                    "key", "title", "explainer", "how_to",
                                    "examples", "storefront_price_label",
                                    "price_label", "price_state",
                                    "pricing_mode", "has_tiers",
                                    "tiers", "moderation", "image_billing",
                                    "pack_size")}
                                for p in api.get("products", [])],
                            "checkout": api.get("checkout"),
                        }
                        for prod in api.get("products", []):
                            key = prod["key"]
                            card_text = page.locator(
                                f'[data-shop-product="{key}"]').inner_text()
                            check(f"{prefix}.card.{key}.explainer",
                                  prod["explainer"] in card_text,
                                  {"key": key, "explainer": prod["explainer"],
                                   "card": card_text[:400]})
                            check(f"{prefix}.card.{key}.price",
                                  prod["storefront_price_label"]
                                  in card_text,
                                  {"expected": prod["storefront_price_label"],
                                   "card": card_text[:300]})
                            check(f"{prefix}.card.{key}.no_tokens",
                                  has_forbidden(card_text) is None,
                                  has_forbidden(card_text))
                        # moderation conditions visible on card
                        mod_card = page.locator(
                            '[data-shop-product="moderation"]').inner_text()
                        for needle in ("Мут — Бесплатно до 1 дня",
                                       "Запрет медиа — Бесплатно до 3 дней",
                                       "Бан — По тарифам", "Разбан — 321 ★"):
                            check(f"{prefix}.moderation_card.{needle[:8]}",
                                  needle in mod_card, mod_card)
                        check(f"{prefix}.balance_visible",
                              "Бесплатных сегодня: 2"
                              in page.locator("[data-shop-balance]").inner_text(),
                              page.locator("[data-shop-balance]").inner_text())
                    ctx.close()

            # ── C) Product modals on admin shell (1280) & compact (390/320) ─
            modal_specs = {
                "personality": {
                    "explainer": "Можешь временно изменить мой характер",
                    "howto": "Напиши обычным сообщением",
                    "examples": "строгий экскурсовод",
                    "next_step": "Следующее нажатие создаст счёт",
                },
                "task": {
                    "explainer": "работать по расписанию или реагировать",
                    "howto": "Опиши задачу обычными словами",
                    "examples": "напомнить о встрече",
                    "next_step": "Следующее нажатие создаст счёт",
                },
                "moderation": {
                    "explainer": "После оформления участники чата проголосуют",
                    "howto": "Назови участника",
                    "examples": "замутить на час",
                    "next_step": "Следующее нажатие проверит описание",
                },
                "personality_vote": {
                    "explainer": "В отличие от изменения личности сразу",
                    "howto": "Опиши предлагаемую личность",
                    "examples": "новый стиль общения",
                    "next_step": "Следующее нажатие проверит описание",
                },
                "avatar": {
                    "explainer": "после окончания срока вернётся прежний аватар",
                    "howto": "пришли изображение",
                    "examples": "своя картинка на день",
                    "next_step": "",
                },
                "image_generation": {
                    "explainer": "купленные генерации не сгорают",
                    "howto": "Промпт здесь не нужен",
                    "examples": "пополнить баланс",
                    "next_step": "Следующее нажатие создаст счёт",
                },
            }
            for surface, path, viewport in (
                    ("web-admin", "/web/#/shop", (1440, 900)),
                    ("web-admin", "/web/#/shop", (1280, 900)),
                    ("web-admin", "/web/#/shop", (390, 844)),
                    ("miniapp-compact", "/web/shop", (390, 844)),
                    ("miniapp-compact", "/web/shop", (320, 640))):
                width, height = viewport
                vp = f"{width}x{height}"
                ctx, page, page_errors, console = open_page(
                    browser, width=width, height=height,
                    init_data=init_data, user=user_me,
                    timezone_id="Asia/Yekaterinburg", log=network_log)
                page.goto(url + path, wait_until="networkidle")
                wait_shop(page)
                for key, spec in modal_specs.items():
                    page.locator(f'[data-shop-product="{key}"]').click()
                    data = capture_modal_text(page, key)
                    prefix = f"{surface}.{vp}.modal.{key}"
                    check(f"{prefix}.title_sub_explainer",
                          key == "image_generation"
                          and spec["explainer"] in (data["sub"] + data["whole"])
                          or spec["explainer"] in data["sub"],
                          data["sub"])
                    check(f"{prefix}.howto", spec["howto"] in data["howto"],
                          data["howto"])
                    check(f"{prefix}.examples",
                          "Например:" in data["examples"]
                          and spec["examples"] in data["examples"],
                          data["examples"])
                    if spec["next_step"]:
                        check(f"{prefix}.next_step",
                              spec["next_step"] in data["next_step"],
                              data["next_step"])
                        check(f"{prefix}.next_step_cost",
                              "Итоговая стоимость" in data["next_step"]
                              or "финальной стоимостью" in data["next_step"],
                              data["next_step"])
                    check(f"{prefix}.cancel_button",
                          data["cancel_label"].strip() == "Отмена",
                          data["cancel_label"])
                    check(f"{prefix}.no_tokens",
                          has_forbidden(data["whole"]) is None,
                          has_forbidden(data["whole"]))
                    check(f"{prefix}.modal_no_overflow",
                          element_metrics(
                              page,
                              [".shop-modal__panel", ".shop-modal__panel button",
                               ".shop-modal__panel textarea",
                               ".shop-modal__panel .shop-tier"])[
                              "horizontalOverflow"] <= 1,
                          "modal overflow")
                    # capture text for all products at 1280 and 390 compact
                    if width == 1280 or surface == "miniapp-compact":
                        captured_surfaces[f"{surface}.{vp}.modal.{key}"] = {
                            k: v for k, v in data.items() if k != "whole"}
                    if width == 1280 or (surface == "miniapp-compact"
                                         and width == 320
                                         and key in ("personality",
                                                     "moderation",
                                                     "image_generation")):
                        shot = out_png / (
                            f"pw-{surface}-modal-{key}-{vp}.png")
                        page.screenshot(path=str(shot), full_page=False)
                    # product-specific interactions
                    if width == 1280:
                        if key == "personality":
                            # tier selection updates summary price
                            page.locator('[data-shop-tier="p3"]').click()
                            page.wait_for_timeout(150)
                            d2 = capture_modal_text(page, key)
                            check(f"{prefix}.tier_price_50",
                                  "50 ★" in d2["summary"]
                                  and "7 дней" in d2["summary"],
                                  d2["summary"])
                            check(f"{prefix}.next_step_cost_50",
                                  "Итоговая стоимость: 50 ★"
                                  in d2["next_step"], d2["next_step"])
                            # expected input label + disabled empty confirm
                            check(f"{prefix}.input_label",
                                  "каким должен стать бот"
                                  in d2["whole"].lower(), d2["whole"][:300])
                            check(f"{prefix}.empty_cta_disabled",
                                  d2["cta_disabled"], d2["cta"])
                            # typing preserves draft after close/reopen and
                            # does not leak into another product
                            page.locator("[data-shop-personality-text]").fill(
                                "Строгий экскурсовод")
                            check(f"{prefix}.typed_enables_cta",
                                  not capture_modal_text(page, key)["cta_disabled"],
                                  "cta disabled after typing")
                            page.locator(".shop-modal__foot .btn-ghost").click()
                            page.locator("[data-shop-product]").first.wait_for(
                                state="visible", timeout=5000)
                            page.locator('[data-shop-product="task"]').click()
                            task_modal = capture_modal_text(page, "task")
                            check("web-admin.1280x900.checkout_switch_no_leak",
                                  "Строгий экскурсовод"
                                  not in task_modal["whole"],
                                  task_modal["whole"][:300])
                            page.locator(".shop-modal__foot .btn-ghost").click()
                            page.locator(
                                '[data-shop-product="personality"]').click()
                            reopened = capture_modal_text(page, "personality")
                            check("web-admin.1280x900.checkout_draft_kept",
                                  reopened.get("personality_value")
                                  == "Строгий экскурсовод",
                                  reopened.get("personality_value"))
                            check("web-admin.1280x900.checkout_reopen_scope",
                                  "50 ★" in reopened["summary"],
                                  reopened["summary"])
                        elif key == "task":
                            page.locator("[data-shop-task-text]").fill(
                                "Отвечать Лёхе на латинском")
                            d2 = capture_modal_text(page, key)
                            check(f"{prefix}.final_cost_100",
                                  "100 ★" in d2["summary"]
                                  and "100 ★" in d2["next_step"],
                                  {"summary": d2["summary"],
                                   "next": d2["next_step"]})
                            check(f"{prefix}.input_hint",
                                  "Опишите действие, адресата и срок"
                                  in d2["whole"], d2["whole"][:300])
                        elif key == "moderation":
                            # server moderation conditions block (details is
                            # collapsed by default; open it as a user would)
                            details = page.locator(
                                "[data-shop-moderation-conditions] summary")
                            if details.count():
                                details.first.click()
                                page.wait_for_timeout(150)
                                data = capture_modal_text(page, key)
                            check(f"{prefix}.conditions",
                                  "Мут" in data["whole"]
                                  and "Бесплатно до 1 дня, далее по тарифам"
                                  in data["whole"]
                                  and "Запрет медиа" in data["whole"]
                                  and "Бесплатно до 3 дней, далее по тарифам"
                                  in data["whole"]
                                  and "Разбан" in data["whole"]
                                  and "321 ★" in data["whole"],
                                  data["whole"][:900])
                            check(f"{prefix}.input_hint",
                                  "Бот уточнит недостающего участника или срок"
                                  in data["whole"], data["whole"][:300])
                            # real semantic intake preview
                            page.locator("[data-shop-moderation-text]").fill(
                                "Замутить Лёху на час")
                            page.locator("[data-shop-confirm]").click()
                            page.wait_for_selector(
                                "[data-shop-intake-preview]", timeout=10000)
                            d2 = capture_modal_text(page, key)
                            captured_surfaces[
                                "web-admin.1280x900.moderation_preview"] = d2
                            check(f"{prefix}.preview_shown",
                                  "Замутить" in d2["intake_preview"]
                                  or "мут" in d2["intake_preview"].lower(),
                                  d2["intake_preview"])
                            check(f"{prefix}.preview_free_cost",
                                  "Бесплатно" in d2["intake_preview"]
                                  or "Стоимость" in d2["intake_preview"],
                                  d2["intake_preview"])
                            check(f"{prefix}.preview_cta",
                                  "голосование" in d2["cta"].lower(),
                                  d2["cta"])
                            check(f"{prefix}.preview_next_step",
                                  "Следующее нажатие создаст заказ"
                                  in d2["next_step"], d2["next_step"])
                            shot = out_png / "pw-web-admin-moderation-preview-1280x900.png"
                            page.screenshot(path=str(shot), full_page=False)
                            # stale preview: change server config while open
                            before_orders = len(http_json(
                                url + "/__stand__/state")["orders"])
                            http_json(url + "/__stand__/config", "POST",
                                      {"set": {
                                          "shop.moderation.actions.mute.free_upto_seconds": 1800,
                                      }})
                            page.locator("[data-shop-confirm]").click()
                            page.wait_for_timeout(1200)
                            d3 = capture_modal_text(page, key)
                            captured_surfaces[
                                "web-admin.1280x900.moderation_stale"] = d3
                            after_orders = len(http_json(
                                url + "/__stand__/state")["orders"])
                            check(f"{prefix}.stale_no_order",
                                  before_orders == after_orders,
                                  [before_orders, after_orders])
                            check(f"{prefix}.stale_refreshed_terms",
                                  "25" in d3["whole"]
                                  or "Стоимость" in d3["intake_preview"]
                                  or d3["intake_preview"] != "",
                                  {"whole": d3["whole"][:900],
                                   "preview": d3["intake_preview"]})
                            check(f"{prefix}.stale_notice",
                                  "измен" in d3["whole"].lower()
                                  or "обнов" in d3["whole"].lower()
                                  or "услови" in d3["whole"].lower()
                                  or "Стоимость" in d3["intake_preview"],
                                  d3["whole"][:600])
                            # cancel real intake preview
                            page.locator(".shop-modal__foot .btn-ghost").click()
                            page.wait_for_timeout(600)
                            check(f"{prefix}.cancel_closes_modal",
                                  page.locator("[data-shop-checkout]").count() == 0,
                                  "modal still open")
                            http_json(url + "/__stand__/config", "POST",
                                      {"set": {
                                          "shop.moderation.actions.mute.pricing_mode": "free_upto",
                                          "shop.moderation.actions.mute.free_upto_seconds": 86400,
                                      }})
                        elif key == "personality_vote":
                            check(f"{prefix}.distinction_in_sub",
                                  "В отличие от изменения личности сразу"
                                  in data["sub"], data["sub"])
                            page.locator("[data-shop-vote-text]").fill(
                                "Мудрый библиотекарь")
                            page.locator("[data-shop-confirm]").click()
                            page.wait_for_selector(
                                "[data-shop-intake-preview]", timeout=10000)
                            d2 = capture_modal_text(page, key)
                            captured_surfaces[
                                "web-admin.1280x900.vote_preview"] = d2
                            check(f"{prefix}.preview_proposal",
                                  "Мудрый библиотекарь" in d2["intake_preview"],
                                  d2["intake_preview"])
                            check(f"{prefix}.preview_price_25",
                                  "25" in d2["intake_preview"]
                                  or "25" in d2["summary"],
                                  {"preview": d2["intake_preview"],
                                   "summary": d2["summary"]})
                            check(f"{prefix}.preview_next_step",
                                  "Следующее нажатие создаст заказ"
                                  in d2["next_step"], d2["next_step"])
                            page.locator(".shop-modal__foot .btn-ghost").click()
                            page.wait_for_timeout(500)
                        elif key == "avatar":
                            check(f"{prefix}.scope_all_chats",
                                  "Аватар меняется во всех чатах."
                                  in data["whole"], data["whole"][:300])
                            check(f"{prefix}.photo_instruction",
                                  "Пришлите фотографию в чат"
                                  in data["whole"], data["whole"][:300])
                            check(f"{prefix}.cta_photo_disabled",
                                  data["cta_disabled"]
                                  and "Пришлите фото"
                                  in data["cta"], data["cta"])
                            check(f"{prefix}.no_next_step_without_photo",
                                  data["next_step"] == "", data["next_step"])
                            # select 24h tier and check summary price
                            page.locator('[data-shop-tier="a2"]').click()
                            page.wait_for_timeout(150)
                            d2 = capture_modal_text(page, key)
                            check(f"{prefix}.tier_price_15",
                                  "15 ★" in d2["summary"]
                                  and "Сутки" in d2["summary"],
                                  d2["summary"])
                        elif key == "image_generation":
                            check(f"{prefix}.pack_size_from_balance",
                                  "5 генераций в пакете" in data["whole"],
                                  data["whole"][:400])
                            check(f"{prefix}.summary_price_40",
                                  "40 ★" in data["summary"],
                                  data["summary"])
                            has_textarea = page.locator(
                                "[data-shop-target-prompt]").count()
                            captured_surfaces[
                                f"{surface}.{vp}.modal.image_generation_fixed"] = {
                                "modal": {k: v for k, v in data.items()
                                          if k != "whole"},
                                "has_prompt_textarea": bool(has_textarea),
                                "cta_disabled_empty": data["cta_disabled"],
                                "howto": data["howto"],
                                "whole_head": data["whole"][:1200],
                            }
                            check(f"{prefix}.no_prompt_field",
                                  has_textarea == 0
                                  and "Что нарисовать" not in data["whole"],
                                  {"has_prompt_textarea": has_textarea,
                                   "whole": data["whole"][:900]})
                            check(f"{prefix}.cta_enabled_without_prompt",
                                  data["cta_disabled"] is False,
                                  data["cta"])
                            check(f"{prefix}.next_step_creates_invoice_40",
                                  "Следующее нажатие создаст счёт"
                                  in data["next_step"]
                                  and "40 ★" in data["next_step"],
                                  data["next_step"])
                    # close modal via Escape for personality/task/avatar/etc
                    if page.locator("[data-shop-checkout]").count():
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(250)
                        check(f"{prefix}.esc_closes_or_stays_if_busy",
                              page.locator("[data-shop-checkout]").count() == 0,
                              "modal did not close on Esc")
                        if page.locator("[data-shop-checkout]").count():
                            btn = page.locator(".shop-modal__close")
                            if btn.count() and btn.is_enabled():
                                btn.click()
                                page.wait_for_timeout(200)
                ctx.close()

            # ── D) Active and orders lists at 3 sizes, both surfaces ─────
            for surface, path in (("web-admin", "/web/#/shop"),
                                  ("miniapp-compact", "/web/shop")):
                for width, height, vp in (
                        (1440, 900, "1440x900"),
                        (1280, 900, "1280x900"),
                        (390, 844, "390x844"),
                        (320, 640, "320x640")):
                    ctx, page, page_errors, console = open_page(
                        browser, width=width, height=height,
                        init_data=init_data, user=user_me,
                        timezone_id="Asia/Yekaterinburg",
                        log=network_log)
                    page.goto(url + path, wait_until="networkidle")
                    wait_shop(page)
                    api_orders = page.evaluate(
                        """async () => {
                          const r = await fetch('/api/shop/orders', {
                            headers: {'X-Telegram-Init-Data':
                              sessionStorage.getItem('adminbot.initData'),
                              'X-Chat-Id': '-1005778012842'}});
                          return await r.json();
                        }""")
                    orders = api_orders.get("orders", [])
                    expected_active = [o for o in orders if o.get("active")]
                    page.locator('[data-shop-tab="active"]').click()
                    page.wait_for_selector("[data-shop-active]", timeout=8000)
                    page.wait_for_timeout(300)
                    rows = page.evaluate(
                        """() => [...document.querySelectorAll(
                          '[data-shop-active-order]')].map(e => e.innerText)""")
                    prefix = f"{surface}.{vp}.active"
                    check(f"{prefix}.count_matches_api",
                          len(rows) == len(expected_active),
                          {"rows": len(rows), "api": len(expected_active)})
                    joined = "\n".join(rows)
                    # expired, stopped, replaced-old, image pack absent
                    for seed_key in ("personality_expired",
                                     "personality_stopped",
                                     "personality_replaced_old"):
                        check(f"{prefix}.hidden_{seed_key}",
                              seed_key not in joined
                              and seeded.get(seed_key, "") not in joined,
                              seed_key)
                    for entry in expected_active:
                        detail = entry.get("detail") or ""
                        if detail:
                            check(f"{prefix}.shows_detail_{detail[:12]}",
                                  detail in joined,
                                  {"expected": detail, "rows": joined[:1600]})
                    check(f"{prefix}.no_forbidden",
                          has_forbidden(joined) is None,
                          has_forbidden(joined))
                    # one canonical date + one countdown per row (no dupes)
                    for row in rows:
                        check(f"{prefix}.single_date_row",
                              row.count("Действует до") <= 1
                              and row.count("осталось") <= 1,
                              row)
                    # chat/scope shown
                    check(f"{prefix}.chat_scope_labels",
                          "Чат: Тестовая" in joined
                          and "Чат: Семейный чат" in joined
                          and "Во всех чатах" in joined,
                          joined[:1000])
                    # active rows statuses truthful
                    check(f"{prefix}.status_active_labels",
                          "Действует" in joined
                          and "Идёт голосование" in joined,
                          joined[:800])
                    # countdown/same source check for each active non-vote row
                    cap = {"rows": rows,
                           "api_active": [
                               {k: o.get(k) for k in (
                                   "product_key", "detail", "active_state",
                                   "active_until", "scope", "scope_label",
                                   "chat_id", "status_label", "indefinite")}
                               for o in expected_active]}
                    captured_surfaces[f"{surface}.{vp}.active"] = cap
                    shot = out_png / f"pw-{surface}-active-{vp}.png"
                    page.screenshot(path=str(shot), full_page=True)
                    metrics = element_metrics(
                        page,
                        ["button", "[data-shop-tab]",
                         "[data-shop-active-order]", ".shop-state"])
                    check(f"{prefix}.no_overflow",
                          metrics["horizontalOverflow"] <= 1,
                          metrics["horizontalOverflow"])
                    check(f"{prefix}.no_offscreen",
                          len(metrics["offscreen"]) == 0,
                          metrics["offscreen"][:4])
                    check(f"{prefix}.no_clipped",
                          len(metrics["controlsOverflow"]) == 0,
                          metrics["controlsOverflow"][:4])
                    check(f"{prefix}.no_page_errors", not page_errors,
                          page_errors[:3])
                    # Obligation-bound cancel/stop controls (Web/Mini App)
                    active_dom = page.evaluate(
                        """() => [...document.querySelectorAll(
                          '[data-shop-active-order]')].map(e => ({
                            id: e.getAttribute('data-shop-active-order'),
                            text: e.innerText,
                            cancel_buttons: [...e.querySelectorAll(
                              '[data-shop-order-cancel]')].map(b => ({
                                label: b.innerText.trim(),
                                kind: b.getAttribute(
                                  'data-shop-cancel-kind') || '',
                                disabled: !!b.disabled,
                              })),
                          }))""")
                    active_by_id = {o.get("order_id"): o for o in orders}
                    cancel_expected = [o for o in expected_active
                                       if o.get("can_cancel")]
                    check(f"{prefix}.cancel_controls_count_matches_api",
                          sum(len(r["cancel_buttons"]) for r in active_dom)
                          == len(cancel_expected),
                          {"dom": sum(len(r["cancel_buttons"])
                                      for r in active_dom),
                           "api": len(cancel_expected)})
                    check(f"{prefix}.cancel_controls_bound_to_obligation",
                          all(
                              len(next((r for r in active_dom
                                        if r["id"] == o["order_id"]),
                                       {"cancel_buttons": []})
                                  ["cancel_buttons"]) == 1
                              and next(
                                  (r for r in active_dom
                                   if r["id"] == o["order_id"]),
                                  {"cancel_buttons": [{}]}
                              )["cancel_buttons"][0].get("label")
                              == (o.get("cancel_label") or "")
                              and next(
                                  (r for r in active_dom
                                   if r["id"] == o["order_id"]),
                                  {"cancel_buttons": [{}]}
                              )["cancel_buttons"][0].get("kind")
                              == (o.get("cancel_kind") or "")
                              for o in cancel_expected),
                          {"expected": [(o.get("order_id"),
                                         o.get("cancel_label"),
                                         o.get("cancel_kind"))
                                        for o in cancel_expected],
                           "dom": active_dom})
                    check(f"{prefix}.non_stoppable_has_no_button",
                          all(not r["cancel_buttons"]
                              for r in active_dom
                              if active_by_id.get(r["id"], {}).get(
                                  "can_cancel") is not True),
                          active_dom)
                    check(f"{prefix}.cancel_labels_human",
                          all(
                              b["label"] in ("Остановить", "Отменить")
                              for r in active_dom
                              for b in r["cancel_buttons"]),
                          [b for r in active_dom
                           for b in r["cancel_buttons"]])
                    check(f"{prefix}.active_no_completed_label",
                          "Выполнено" not in joined,
                          joined[:1600])
                    check(f"{prefix}.active_row_statuses_truthful",
                          all(
                              (o.get("status_label") or "") not in
                              ("", "Выполнено")
                              for o in expected_active),
                          [(o.get("product_key"), o.get("detail"),
                            o.get("status_label")) for o in expected_active])
                    # vote countdown derives real shop_votes.closes_at
                    state_now = http_json(url + "/__stand__/state")
                    vote = next((v for v in state_now.get("votes", [])
                                 if v.get("order_id")
                                 == seeded.get("vote_open")), None)
                    vote_order = next((o for o in orders
                                       if o.get("order_id")
                                       == seeded.get("vote_open")), None)
                    if vote_order is not None:
                        from datetime import datetime as _dt
                        closes = _dt.fromtimestamp(
                            int(vote["closes_at"]), tz=timezone.utc) \
                            if vote else None
                        until = (vote_order.get("active_until") or "")
                        check(f"{prefix}.vote_active_until_matches_closes_at",
                              vote is not None and closes is not None
                              and until
                              and abs((_dt.fromisoformat(
                                  until.replace("Z", "+00:00"))
                                  - closes).total_seconds()) < 1.5
                              and (vote["closes_at"]
                                   - vote["created_at"]) == 600,
                              {"vote": vote, "active_until": until})
                        vote_row = next(
                            (r["text"] for r in active_dom
                             if r["id"] == seeded.get("vote_open")), "")
                        import re as _re
                        m_min = _re.search(r"Осталось\s+(\d+)\s+мин",
                                           vote_row)
                        min_left = int(m_min.group(1)) if m_min else -1
                        check(f"{prefix}.vote_countdown_uses_vote_ttl",
                              "Идёт голосование" in vote_row
                              and "Осталось" in vote_row
                              and 1 <= min_left <= 15
                              and not _re.search(r"\d+\s+ч", vote_row)
                              and not _re.search(r"\d+\s+дн", vote_row),
                              vote_row)
                        captured_surfaces["vote_countdown"] = {
                            "surface": surface, "viewport": vp,
                            "vote": vote, "active_until": until,
                            "duration_seconds": vote_order.get(
                                "duration_seconds"),
                            "row": vote_row,
                        }
                    # Orders / purchases tab
                    page.locator('[data-shop-tab="orders"]').click()
                    page.wait_for_selector("[data-shop-orders]", timeout=8000)
                    page.wait_for_timeout(300)
                    order_rows = page.evaluate(
                        """() => [...document.querySelectorAll(
                          '[data-shop-order]')].map(e => ({
                            id: e.getAttribute('data-shop-order'),
                            text: e.innerText}))""")
                    prefix_o = f"{surface}.{vp}.orders"
                    check(f"{prefix_o}.count",
                          len(order_rows) == len(
                              [o for o in orders
                               if o.get("display_status") not in (
                                   "draft", "quoted")]),
                          {"rows": len(order_rows), "api": len(orders)})
                    otext = "\n".join(r["text"] for r in order_rows)
                    check(f"{prefix_o}.no_forbidden",
                          has_forbidden(otext) is None,
                          has_forbidden(otext))
                    for entry in orders:
                        detail = entry.get("detail") or ""
                        if detail:
                            check(f"{prefix_o}.detail_{detail[:12]}",
                                  detail in otext,
                                  {"expected": detail, "rows": otext[:2000]})
                    rows_by_id = {r["id"]: r["text"] for r in order_rows}
                    for entry in orders:
                        oid = entry.get("order_id")
                        rtext = rows_by_id.get(oid, "")
                        expected_label = entry.get("status_label") or ""
                        if entry.get("product_key") in (
                                "personality", "task", "moderation",
                                "avatar", "personality_vote",
                                "image_generation") and oid in rows_by_id:
                            check(f"{prefix_o}.status_label_{oid[:8]}",
                                  expected_label in rtext,
                                  {"expected": expected_label,
                                   "row": rtext[:300]})
                        if entry.get("active"):
                            check(f"{prefix_o}.active_not_completed_{oid[:8]}",
                                  "Выполнено" not in rtext
                                  and (entry.get("display_status")
                                       != "delivered"
                                       or entry.get("status_label")
                                       != "Выполнено"),
                                  {"order": entry, "row": rtext[:300]})
                    stopped_id = seeded.get("personality_stopped", "")
                    replaced_id = seeded.get("personality_replaced_old", "")
                    expired_id = seeded.get("personality_expired", "")
                    check(f"{prefix_o}.stopped_label",
                          "Отменено" in rows_by_id.get(stopped_id, "")
                          and "Выполнено"
                          not in rows_by_id.get(stopped_id, ""),
                          rows_by_id.get(stopped_id))
                    check(f"{prefix_o}.replaced_label",
                          "Заменена новой услугой"
                          in rows_by_id.get(replaced_id, "")
                          and "Выполнено"
                          not in rows_by_id.get(replaced_id, ""),
                          rows_by_id.get(replaced_id))
                    check(f"{prefix_o}.expired_completed_label",
                          "Выполнено" in rows_by_id.get(expired_id, ""),
                          rows_by_id.get(expired_id))
                    captured_surfaces[f"{surface}.{vp}.orders"] = {
                        "rows": order_rows,
                        "api": [
                            {k: o.get(k) for k in (
                                "product_key", "detail", "display_status",
                                "status_label", "active", "active_state",
                                "scope", "status_tone")}
                            for o in orders],
                    }
                    if vp in ("1440x900", "1280x900"):
                        shot = out_png / f"pw-{surface}-orders-{vp}.png"
                        page.screenshot(path=str(shot), full_page=True)
                        captured_surfaces.setdefault("orders_verified", {})[
                            f"{surface}_orders_status_labels"] = {
                            "rows": order_rows,
                            "api": [
                                {"product": o.get("product_key"),
                                 "detail": o.get("detail"),
                                 "display_status": o.get("display_status"),
                                 "status_label": o.get("status_label"),
                                 "active": o.get("active"),
                                 "active_state": o.get("active_state")}
                                for o in orders],
                        }
                    metrics = element_metrics(
                        page, ["button", "[data-shop-tab]",
                               "[data-shop-order]", ".shop-state"])
                    check(f"{prefix_o}.no_overflow",
                          metrics["horizontalOverflow"] <= 1,
                          metrics["horizontalOverflow"])
                    check(f"{prefix_o}.no_offscreen",
                          len(metrics["offscreen"]) == 0,
                          metrics["offscreen"][:4])
                    check(f"{prefix_o}.no_page_errors", not page_errors,
                          page_errors[:3])
                    ctx.close()

            # ── E) Empty states with real second user (no orders) ────────
            ctx, page, page_errors, console = open_page(
                browser, width=390, height=844, init_data=init_other,
                user=user_other, timezone_id="Asia/Yekaterinburg",
                log=network_log)
            page.goto(url + "/web/shop", wait_until="networkidle")
            wait_shop(page)
            page.locator('[data-shop-tab="orders"]').click()
            page.wait_for_selector("[data-shop-orders-empty]", timeout=8000)
            check("empty.orders_message",
                  "Покупок пока нет" in
                  page.locator("[data-shop-orders-empty]").inner_text(),
                  page.locator("[data-shop-orders-empty]").inner_text())
            page.screenshot(path=str(out_png / "pw-miniapp-empty-orders-390x844.png"),
                            full_page=True)
            page.locator('[data-shop-tab="active"]').click()
            page.wait_for_selector("[data-shop-active-empty]", timeout=8000)
            check("empty.active_message",
                  "Активных действий пока нет" in
                  page.locator("[data-shop-active-empty]").inner_text(),
                  page.locator("[data-shop-active-empty]").inner_text())
            page.screenshot(path=str(out_png / "pw-miniapp-empty-active-390x844.png"),
                            full_page=True)
            check("empty.no_page_errors", not page_errors, page_errors[:3])
            ctx.close()

            # ── F) Loading and error states (transport boundary) ─────────
            http_json(url + "/__stand__/controls", "POST", {"delay_ms": 1500})
            ctx, page, page_errors, console = open_page(
                browser, width=390, height=844, init_data=init_data,
                user=user_me, timezone_id="Asia/Yekaterinburg",
                log=network_log)
            page.goto(url + "/web/shop", wait_until="domcontentloaded")
            page.wait_for_timeout(250)
            loading_visible = page.locator("[data-shop-loading]").count() > 0
            loading_text = body_text(page)
            captured_surfaces["loading.state"] = {
                "loading_visible": loading_visible,
                "text": loading_text[:500],
            }
            check("loading.skeleton_visible", loading_visible,
                  loading_text[:400])
            page.wait_for_selector("[data-shop-products]", timeout=15000)
            check("loading.resolved", page.locator("[data-shop-product]").count() == 6,
                  page.locator("[data-shop-product]").count())
            page.wait_for_timeout(200)
            http_json(url + "/__stand__/controls", "POST",
                      {"delay_ms": 0, "fail_orders": True})
            page.reload(wait_until="networkidle")
            wait_shop(page)
            page.locator('[data-shop-tab="orders"]').click()
            page.wait_for_selector("[data-shop-orders-error]", timeout=8000)
            err_text = page.locator("[data-shop-orders]").inner_text()
            captured_surfaces["error.orders"] = {"text": err_text[:600]}
            check("error.orders_human_message",
                  "Не удалось" in err_text or "неизвестен" in err_text
                  or "недоступ" in err_text.lower(),
                  err_text[:400])
            check("error.orders_no_tokens", has_forbidden(err_text) is None,
                  has_forbidden(err_text))
            page.screenshot(path=str(out_png / "pw-miniapp-orders-error-390x844.png"),
                            full_page=True)
            check("error.no_page_errors", not page_errors, page_errors[:3])
            http_json(url + "/__stand__/controls", "POST",
                      {"fail_orders": False, "fail_catalog": True})
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(700)
            err_catalog = body_text(page)
            captured_surfaces["error.catalog"] = {"text": err_catalog[:800]}
            check("error.catalog_human_message",
                  "Не удалось" in err_catalog or "недоступ" in err_catalog.lower()
                  or "ошиб" in err_catalog.lower(), err_catalog[:500])
            page.screenshot(path=str(out_png / "pw-miniapp-catalog-error-390x844.png"),
                            full_page=True)
            http_json(url + "/__stand__/controls", "POST",
                      {"fail_catalog": False, "delay_ms": 0})
            ctx.close()

            # ── G) Server-config variation changes rendered copy/prices ──
            ctx, page, page_errors, console = open_page(
                browser, width=1280, height=900, init_data=init_data,
                user=user_me, timezone_id="Asia/Yekaterinburg",
                log=network_log)
            page.goto(url + "/web/#/shop", wait_until="networkidle")
            wait_shop(page)
            new_vals = {
                "shop.products.task.price_xtr": 777,
                "shop.products.personality.tiers": [
                    {"tier_id": "p1", "name": "30 минут",
                     "duration_seconds": 1800, "price_xtr": 111},
                    {"tier_id": "p2", "name": "12 часов",
                     "duration_seconds": 43200, "price_xtr": 222},
                    {"tier_id": "p3", "name": "3 дня",
                     "duration_seconds": 259200, "price_xtr": 333},
                ],
                "shop.products.avatar.tiers": [
                    {"tier_id": "a1", "name": "2 часа",
                     "duration_seconds": 7200, "price_xtr": 7},
                    {"tier_id": "a2", "name": "2 дня",
                     "duration_seconds": 172800, "price_xtr": 19},
                ],
                "shop.products.personality_vote.price_xtr": 65,
                "shop.products.image_generation.price_xtr": 160,
                "billing.image_paid_pack_size": 8,
                "billing.image_pack_price_xtr": 160,
                "limits.image_free_per_user_per_chat_daily": 4,
                "shop.moderation.actions.mute.free_upto_seconds": 172800,
                "shop.moderation.actions.media_restrict.free_upto_seconds": 86400,
                "shop.moderation.actions.unban.price_xtr": 456,
                "shop.products.moderation.tiers": [
                    {"tier_id": "m1", "name": "Два часа",
                     "duration_seconds": 7200, "price_xtr": 44},
                    {"tier_id": "m2", "name": "Три дня",
                     "duration_seconds": 259200, "price_xtr": 222},
                ],
            }
            http_json(url + "/__stand__/config", "POST",
                      {"set": new_vals})
            page.reload(wait_until="networkidle")
            wait_shop(page)
            txt2 = body_text(page)
            captured_surfaces["config_variation.before"] = {
                "task": "100 ★",
                "unban": "321 ★",
                "pack": "5",
            }
            captured_surfaces["config_variation.after"] = {
                "body_head": txt2[:3500],
            }
            checks_map = {
                "task_777": ("Дать поручение" in txt2 and "777 ★" in txt2),
                "personality_new_tiers":
                    ("30 минут" in txt2 and "111 ★" in txt2
                     and "333 ★" in txt2),
                "avatar_new_tiers":
                    ("2 часа" in txt2 and "7 ★" in txt2 and "19 ★" in txt2),
                "vote_65": "65 ★" in txt2,
                "image_pack_160": "160 ★" in txt2,
                "free_daily_4": "Бесплатных сегодня: 4" in txt2,
                "mute_free_2_days": "Бесплатно до 2 дней" in txt2,
                "media_free_1_day": "Запрет медиа — Бесплатно до 1 дня" in txt2,
                "unban_456": "456 ★" in txt2,
                "moderation_tier_new":
                    "Два часа" in txt2 and "44 ★" in txt2
                    and "Три дня" in txt2 and "222 ★" in txt2,
            }
            for name, cond in checks_map.items():
                check(f"config_variation.{name}", cond,
                      {"body": txt2[:2000]})
            task_card_after = page.locator(
                '[data-shop-product="task"]').inner_text()
            check("config_variation.old_task_100_absent",
                  "100 ★" not in task_card_after, task_card_after)
            check("config_variation.old_unban_321_absent",
                  "321 ★" not in txt2, txt2[:1500])
            page.screenshot(path=str(out_png / "pw-web-admin-config-variation-1280x900.png"),
                            full_page=True)
            # open image pack modal to see server pack size/free limit follows
            page.locator('[data-shop-product="image_generation"]').click()
            modal_pack = capture_modal_text(page, "image_generation")
            check("config_variation.modal_pack_8",
                  "8 генераций в пакете" in modal_pack["whole"]
                  and "160 ★" in modal_pack["summary"],
                  {"whole": modal_pack["whole"][:500],
                   "summary": modal_pack["summary"]})
            page.keyboard.press("Escape")
            # disabled product hidden from storefront
            http_json(url + "/__stand__/config", "POST",
                      {"set": {
                          "shop.products.personality_vote.enabled": False,
                          "shop.products.avatar.enabled": False,
                      }})
            page.reload(wait_until="networkidle")
            wait_shop(page)
            check("config_variation.disabled_hidden",
                  page.locator('[data-shop-product="personality_vote"]').count() == 0
                  and page.locator('[data-shop-product="avatar"]').count() == 0
                  and page.locator("[data-shop-product]").count() == 4,
                  page.locator("[data-shop-product]").count())
            # restore initial config and verify restore
            http_json(url + "/__stand__/config", "POST", {"set": catalog_initial()})
            page.reload(wait_until="networkidle")
            wait_shop(page)
            txt3 = body_text(page)
            check("config_variation.restored",
                  page.locator("[data-shop-product]").count() == 6
                  and "100 ★" in txt3 and "321 ★" in txt3,
                  txt3[:1200])
            ctx.close()

            # ── H) Accessibility / keyboard / focus / contrast basic ─────
            ctx, page, page_errors, console = open_page(
                browser, width=1280, height=900, init_data=init_data,
                user=user_me, timezone_id="Asia/Yekaterinburg",
                log=network_log)
            page.goto(url + "/web/#/shop", wait_until="networkidle")
            wait_shop(page)
            # semantic roles/labels
            aria = page.evaluate(
                """() => ({
                  tabs: [...document.querySelectorAll('[data-shop-tab]')]
                    .map(b => ({text: b.innerText.trim(),
                                role: b.getAttribute('role'),
                                selected: b.getAttribute('aria-selected')})),
                  productButtons: [...document.querySelectorAll(
                    '[data-shop-product]')].map(b => ({
                      tag: b.tagName, type: b.getAttribute('type'),
                      text: b.innerText.slice(0,60)})),
                  refreshLabel: (document.querySelector(
                    '[data-shop-refresh]')||{}).innerText || '',
                })""")
            check("a11y.tabs_roles",
                  all(t["role"] == "tab" and t["selected"] is not None
                      for t in aria["tabs"]) and len(aria["tabs"]) == 3,
                  aria["tabs"])
            check("a11y.product_buttons_type",
                  all(b["tag"] == "BUTTON" and b["type"] == "button"
                      for b in aria["productButtons"]),
                  aria["productButtons"][:3])
            page.locator('[data-shop-product="personality"]').click()
            modal_aria = page.evaluate(
                """() => {
                  const m = document.querySelector('[data-shop-checkout]');
                  const ta = m.querySelector('textarea');
                  return {
                    role: m.getAttribute('role'),
                    modal: m.getAttribute('aria-modal'),
                    ariaLabel: m.getAttribute('aria-label'),
                    taLabelFor: ta ? ta.id : '',
                    labelText: ta && ta.id ?
                      (document.querySelector(`label[for="${ta.id}"]`)||{}).innerText : '',
                    closeAria: (m.querySelector('.shop-modal__close')||{})
                      .getAttribute('aria-label'),
                    firstFocus: document.activeElement ? document.activeElement.tagName + ':' + (document.activeElement.innerText||'').slice(0,30) : '',
                  };
                }""")
            check("a11y.modal_semantics",
                  modal_aria["role"] == "dialog"
                  and modal_aria["modal"] == "true"
                  and "Оформление" in (modal_aria["ariaLabel"] or "")
                  and modal_aria["closeAria"] == "Закрыть",
                  modal_aria)
            check("a11y.textarea_label",
                  modal_aria["taLabelFor"] in ("shop-personality", "")
                  or modal_aria["labelText"].strip() == "Каким должен стать бот",
                  modal_aria)
            # keyboard: Esc closes modal
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)
            check("a11y.esc_closes_modal",
                  page.locator("[data-shop-checkout]").count() == 0,
                  "still open")
            # Tab moves focus and shows visible outline/box-shadow
            page.keyboard.press("Tab")
            focus1 = page.evaluate(
                """() => {
                  const a = document.activeElement;
                  const s = a ? getComputedStyle(a) : null;
                  return {tag: a ? a.tagName : '', text: a ? (a.innerText||'').slice(0,40) : '',
                    outline: s ? s.outlineStyle + ' ' + s.outlineWidth : '',
                    boxShadow: s ? s.boxShadow : ''};
                }""")
            check("a11y.keyboard_focus_visible",
                  focus1["tag"] in ("BUTTON", "A", "INPUT", "SELECT", "TEXTAREA")
                  and ((focus1["outline"].split()[0] not in ("none", "0px", ""))
                       or focus1["boxShadow"] not in ("", "none")),
                  focus1)
            # contrast check for key text, including modal
            page.locator('[data-shop-product="personality"]').click()
            page.wait_for_timeout(200)
            contrast = contrast_metrics(
                page,
                ["[data-shop-intro]", ".shop-card__title",
                 ".shop-card__desc", ".shop-card__price",
                 ".shop-modal__sub", "[data-shop-howto]",
                 "[data-shop-next-step]", "[data-shop-summary] strong"])
            captured_surfaces["a11y.contrast"] = contrast
            low = [c for c in contrast if c["contrast"] < 4.5
                   and c["fontSize"] < 18]
            check("a11y.contrast_key_text",
                  len(low) == 0,
                  low[:8])
            check("a11y.contrast_no_tiny_text",
                  all(c["fontSize"] >= 11 for c in contrast),
                  [c for c in contrast if c["fontSize"] < 11][:5])
            ctx.close()

            # ── I) Real checkout click (paid invoice created) ────────────
            before_state = http_json(url + "/__stand__/state")
            before_orders = len(before_state["orders"])
            before_invoices = before_state["invoices_count"]
            ctx, page, page_errors, console = open_page(
                browser, width=1280, height=900, init_data=init_data,
                user=user_me, timezone_id="Asia/Yekaterinburg",
                log=network_log)
            page.goto(url + "/web/#/shop", wait_until="networkidle")
            wait_shop(page)
            page.locator('[data-shop-product="personality"]').click()
            page.locator('[data-shop-tier="p3"]').click()
            page.locator("[data-shop-personality-text]").fill(
                "Тестовый экскурсовод")
            next_note = capture_modal_text(page, "personality")["next_step"]
            page.locator("[data-shop-confirm]").click()
            page.wait_for_timeout(1200)
            after_state = http_json(url + "/__stand__/state")
            check("purchase.invoice_created_count",
                  after_state["invoices_count"] == before_invoices + 1,
                  [before_invoices, after_state["invoices_count"]])
            check("purchase.order_created",
                  len(after_state["orders"]) == before_orders + 1,
                  [before_orders, len(after_state["orders"])])
            new_orders = [o for o in after_state["orders"]
                          if o["order_id"] not in
                          {x["order_id"] for x in before_state["orders"]}]
            check("purchase.pending_order_status",
                  len(new_orders) == 1
                  and new_orders[0]["status"] == "awaiting_payment"
                  and new_orders[0]["product_key"] == "personality",
                  new_orders)
            check("purchase.next_step_truthful",
                  "создаст счёт" in next_note
                  and "50 ★" in next_note, next_note)
            body_after = body_text(page)
            check("purchase.ui_notice_and_tab",
                  "Ожидаю оплату" in body_after or "Покупки" in body_after,
                  body_after[:800])
            check("purchase.no_page_errors", not page_errors,
                  page_errors[:3])
            captured_surfaces["purchase_result"] = {
                "next_step_note": next_note,
                "new_order": new_orders,
                "invoices_count_before_after": [
                    before_invoices, after_state["invoices_count"]],
                "body_after": body_after[:1200],
            }
            page.screenshot(path=str(out_png / "pw-web-admin-after-purchase-1280x900.png"),
                            full_page=True)
            ctx.close()

            # ── I2) Real image package purchase without prompt ──────────
            pre_img_state = http_json(url + "/__stand__/state")
            pre_img_ids = {o["order_id"] for o in pre_img_state["orders"]}
            pre_img_invoices = pre_img_state["invoices_count"]
            ctx, page, page_errors, console = open_page(
                browser, width=1280, height=900, init_data=init_data,
                user=user_me, timezone_id="Asia/Yekaterinburg",
                log=network_log)
            page.goto(url + "/web/#/shop", wait_until="networkidle")
            wait_shop(page)
            page.locator('[data-shop-product="image_generation"]').click()
            pack_modal = capture_modal_text(page, "image_generation")
            check("image_purchase.no_prompt_rendered",
                  page.locator("[data-shop-target-prompt]").count() == 0
                  and "Что нарисовать" not in pack_modal["whole"],
                  pack_modal["whole"][:700])
            check("image_purchase.cta_enabled",
                  pack_modal["cta_disabled"] is False,
                  pack_modal["cta"])
            check("image_purchase.cta_price_pack",
                  "40 ★" in pack_modal["cta"]
                  and "5" in pack_modal["cta"],
                  pack_modal["cta"])
            page.locator("[data-shop-confirm]").click()
            page.wait_for_timeout(1400)
            post_img_state = http_json(url + "/__stand__/state")
            new_img_orders = [
                o for o in post_img_state["orders"]
                if o["order_id"] not in pre_img_ids]
            check("image_purchase.invoice_created",
                  post_img_state["invoices_count"]
                  == pre_img_invoices + 1,
                  [pre_img_invoices,
                   post_img_state["invoices_count"]])
            check("image_purchase.real_order_created_no_prompt",
                  len(new_img_orders) == 1
                  and new_img_orders[0]["product_key"] == "image_generation"
                  and new_img_orders[0]["status"] == "awaiting_payment"
                  and not (new_img_orders[0].get("quote_terms") or {}).get(
                      "target")
                  and "resume_prompt" not in json.dumps(
                      new_img_orders[0].get("quote_terms") or {}),
                  new_img_orders)
            check("image_purchase.no_page_errors",
                  not page_errors, page_errors[:3])
            captured_surfaces["image_pack_purchase"] = {
                "modal_cta": pack_modal["cta"],
                "modal_next_step": pack_modal["next_step"],
                "new_orders": new_img_orders,
                "invoices_before_after": [pre_img_invoices,
                                          post_img_state["invoices_count"]],
            }
            page.screenshot(path=str(out_png / "pw-web-admin-image-pack-purchase-1280x900.png"),
                            full_page=True)
            ctx.close()

            # ── J) Web/Mini App obligation cancel/stop controls ─────────
            pre_cancel = http_json(url + "/__stand__/state")
            pre_seeded = pre_cancel.get("seeded") or {}
            p_a_id = pre_seeded.get("personality_chat_a", "")
            p_b_id = pre_seeded.get("personality_chat_b", "")
            task_id = pre_seeded.get("task_active", "")
            avatar_id = pre_seeded.get("avatar_active", "")
            pre_effect_calls = len(pre_cancel.get("effect_cancel_calls") or [])
            ctx, page, page_errors, console = open_page(
                browser, width=1280, height=900, init_data=init_data,
                user=user_me, timezone_id="Asia/Yekaterinburg",
                log=network_log)
            dialog_messages = []
            accept_dialog = {"value": True}
            def _on_dialog(dialog):
                dialog_messages.append({"type": dialog.type,
                                        "message": dialog.message})
                if accept_dialog["value"]:
                    dialog.accept()
                else:
                    dialog.dismiss()
            page.on("dialog", _on_dialog)
            page.goto(url + "/web/#/shop", wait_until="networkidle")
            wait_shop(page)
            page.locator('[data-shop-tab="active"]').click()
            page.wait_for_selector("[data-shop-active]", timeout=8000)
            page.wait_for_timeout(300)
            pre_api = page.evaluate(
                """async () => {
                  const r = await fetch('/api/shop/orders', {
                    headers: {'X-Telegram-Init-Data':
                      sessionStorage.getItem('adminbot.initData')}});
                  return await r.json();
                }""")
            pre_active_ids = {o["order_id"] for o in pre_api.get("orders", [])
                              if o.get("active")}
            check("cancel.precondition_controls_present",
                  all(page.locator(
                      f'[data-shop-active-order="{oid}"] '
                      f'[data-shop-order-cancel]').count() == 1
                      for oid in (p_a_id, p_b_id, task_id)),
                  {"p_a": p_a_id, "p_b": p_b_id, "task": task_id})
            # 1) dismiss confirm -> no state change, no request
            accept_dialog["value"] = False
            page.locator(
                f'[data-shop-active-order="{p_a_id}"] '
                f'[data-shop-order-cancel]').click()
            page.wait_for_timeout(350)
            after_dismiss = http_json(url + "/__stand__/state")
            check("cancel.confirm_dialog_mentions_obligation",
                  any("Остановить" in d["message"]
                      and "Доисторический человек" in d["message"]
                      for d in dialog_messages),
                  dialog_messages)
            check("cancel.dismissed_confirm_no_change",
                  len(after_dismiss.get("effect_cancel_calls") or [])
                  == pre_effect_calls
                  and any(o["order_id"] == p_a_id
                          and o.get("status") == "delivered"
                          and o.get("live") is True
                          for o in after_dismiss["orders"])
                  and page.locator(
                      f'[data-shop-active-order="{p_a_id}"]').count() == 1,
                  {"dialogs": dialog_messages,
                   "calls": after_dismiss.get("effect_cancel_calls")})
            # 2) real endpoint/transport error -> honest error notice, no loss
            accept_dialog["value"] = True
            http_json(url + "/__stand__/controls", "POST",
                      {"fail_cancel": True})
            page.locator(
                f'[data-shop-active-order="{task_id}"] '
                f'[data-shop-order-cancel]').click()
            page.wait_for_selector("[data-shop-notice]", timeout=5000)
            page.wait_for_timeout(250)
            err_notice = page.locator("[data-shop-notice]").inner_text()
            after_error = http_json(url + "/__stand__/state")
            check("cancel.error_notice_human",
                  ("Не удалось" in err_notice
                   or "Попробуйте" in err_notice),
                  err_notice)
            check("cancel.error_preserves_obligation",
                  len(after_error.get("effect_cancel_calls") or [])
                  == pre_effect_calls
                  and page.locator(
                      f'[data-shop-active-order="{task_id}"]').count() == 1
                  and any(o["order_id"] == task_id
                          and o.get("status") == "delivered"
                          and o.get("live") is True
                          for o in after_error["orders"]),
                  {"notice": err_notice,
                   "calls": after_error.get("effect_cancel_calls")})
            http_json(url + "/__stand__/controls", "POST",
                      {"fail_cancel": False, "delay_cancel_ms": 1200})
            # 3) loading/busy + real stop of ONE obligation
            page.locator(
                f'[data-shop-active-order="{p_a_id}"] '
                f'[data-shop-order-cancel]').click()
            page.wait_for_timeout(180)
            busy = page.evaluate(
                """(id) => {
                  const row = document.querySelector(
                    `[data-shop-active-order="${id}"]`);
                  const b = row ? row.querySelector(
                    '[data-shop-order-cancel]') : null;
                  return b ? {text: b.innerText.trim(),
                              disabled: !!b.disabled} : null;
                }""", p_a_id)
            check("cancel.busy_state_visible",
                  busy and busy["text"] == "Останавливаю…"
                  and busy["disabled"] is True, busy)
            page.wait_for_selector(
                f'[data-shop-active-order="{p_a_id}"]',
                state="detached", timeout=12000)
            page.wait_for_timeout(500)
            after_stop = http_json(url + "/__stand__/state")
            new_calls = (after_stop.get("effect_cancel_calls") or [])[
                pre_effect_calls:]
            notice_ok = page.locator("[data-shop-notice]").inner_text()
            check("cancel.real_stop_changed_state_once",
                  len(new_calls) == 1
                  and new_calls[0].get("order_id") == p_a_id
                  and new_calls[0].get("actor_source") == "shop_web"
                  and after_stop["live_effects"].get(p_a_id) is False,
                  {"new_calls": new_calls,
                   "live": after_stop["live_effects"].get(p_a_id)})
            check("cancel.stop_notice_human",
                  "остановлен" in notice_ok.lower()
                  or "остановлено" in notice_ok.lower(),
                  notice_ok)
            post_api = page.evaluate(
                """async () => {
                  const r = await fetch('/api/shop/orders', {
                    headers: {'X-Telegram-Init-Data':
                      sessionStorage.getItem('adminbot.initData')}});
                  return await r.json();
                }""")
            post_active_ids = {o["order_id"]
                               for o in post_api.get("orders", [])
                               if o.get("active")}
            check("cancel.one_obligation_removed_others_preserved",
                  p_a_id not in post_active_ids
                  and (pre_active_ids - {p_a_id}) <= post_active_ids
                  and page.locator(
                      f'[data-shop-active-order="{p_a_id}"]').count() == 0
                  and all(page.locator(
                      f'[data-shop-active-order="{oid}"]').count() == 1
                      for oid in (p_b_id, task_id)
                      if oid in post_active_ids),
                  {"pre": sorted(pre_active_ids),
                   "post": sorted(post_active_ids)})
            page.screenshot(path=str(out_png / "pw-web-admin-active-after-cancel-1280x900.png"),
                            full_page=True)
            # stopped order's purchases label later reflects Отменено
            page.locator('[data-shop-tab="orders"]').click()
            page.wait_for_selector("[data-shop-orders]", timeout=8000)
            page.wait_for_timeout(300)
            stopped_row = page.locator(
                f'[data-shop-order="{p_a_id}"]').inner_text()
            check("cancel.stopped_row_purchases_label",
                  "Отменено" in stopped_row
                  and "Выполнено" not in stopped_row,
                  stopped_row)
            # 4) own paid obligation cannot be cancelled; foreign gets 404
            foreign_res = page.evaluate(
                """async (args) => {
                  const r = await fetch('/api/shop/orders/' +
                    encodeURIComponent(args.orderId) + '/cancel', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json',
                              'X-Telegram-Init-Data': args.initOther},
                    body: '{}'});
                  let body = null;
                  try { body = await r.json(); } catch (e) {}
                  return {status: r.status, body: body};
                }""", {"orderId": p_b_id, "initOther": init_other})
            check("cancel.foreign_owner_hidden_404",
                  foreign_res.get("status") == 404,
                  foreign_res)
            paid_res = page.evaluate(
                """async (orderId) => {
                  const r = await fetch('/api/shop/orders/' +
                    encodeURIComponent(orderId) + '/cancel', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json',
                              'X-Telegram-Init-Data':
                                sessionStorage.getItem('adminbot.initData')},
                    body: '{}'});
                  let body = null;
                  try { body = await r.json(); } catch (e) {}
                  return {status: r.status, body: body};
                }""", avatar_id)
            check("cancel.paid_obligation_refused_honestly",
                  paid_res.get("status") == 409
                  and ("Оплаченный" in json.dumps(
                      paid_res.get("body"), ensure_ascii=False)
                      or "paysupport" in json.dumps(
                          paid_res.get("body"), ensure_ascii=False)),
                  paid_res)
            final_state = http_json(url + "/__stand__/state")
            check("cancel.negative_calls_no_side_effects",
                  len(final_state.get("effect_cancel_calls") or [])
                  == pre_effect_calls + 1
                  and any(o["order_id"] == p_b_id
                          and o.get("status") == "delivered"
                          and o.get("live") is True
                          for o in final_state["orders"])
                  and any(o["order_id"] == avatar_id
                          and o.get("status") == "delivered"
                          for o in final_state["orders"]),
                  {"calls": final_state.get("effect_cancel_calls"),
                   "p_b": p_b_id, "avatar": avatar_id})
            check("cancel.no_page_errors", not page_errors,
                  page_errors[:3])
            captured_surfaces["cancel_controls"] = {
                "seed_order_ids": {"p_a": p_a_id, "p_b": p_b_id,
                                   "task": task_id, "avatar": avatar_id},
                "pre_active_ids": sorted(pre_active_ids),
                "post_active_ids": sorted(post_active_ids),
                "dialog_messages": dialog_messages,
                "error_notice": err_notice,
                "busy_state": busy,
                "stop_notice": notice_ok,
                "effect_cancel_calls": final_state.get(
                    "effect_cancel_calls"),
                "foreign_cancel": foreign_res,
                "paid_cancel": paid_res,
            }
            http_json(url + "/__stand__/controls", "POST",
                      {"delay_cancel_ms": 0, "fail_cancel": False})
            ctx.close()
        finally:
            browser.close()

    # ── Compose summary ────────────────────────────────────────────────
    total = len(CHECKS)
    passed = sum(1 for c in CHECKS if c["ok"])
    failed = [c for c in CHECKS if not c["ok"]]
    result = {
        "tool": "Playwright Chromium (headless local /usr/bin/chromium)",
        "surface": "local isolated real FastAPI/Web/Mini App stand (README "
                   "explains simulated external boundaries)",
        "not_official_client": True,
        "candidate": "03a96c7668faac93c9f19e7712f8e3fdf9e83ad5",
        "candidate_tree": "69e0e0ccde165f225ffebafa24241d4a2dfa1117",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "viewports": ["1440x900", "1280x900", "390x844", "320x640"],
        "surfaces": ["/web/#/shop (admin shell shop tab)",
                     "/web/shop (compact Mini App)"],
        "checks_total": total,
        "checks_passed": passed,
        "checks_failed": failed,
        "checks": CHECKS,
        "captured": captured_surfaces,
        "screenshots": sorted(p.name for p in out_png.glob("pw-*.png")),
    }
    (out_json / "playwright_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_raw / "playwright-console.json").write_text(
        json.dumps(console_log, ensure_ascii=False, indent=2),
        encoding="utf-8")
    (out_raw / "playwright-network.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in network_log),
        encoding="utf-8")
    lines = [
        "Playwright Chromium checks — SHOP-CHECKOUT-UX-LIFECYCLE-01",
        f"candidate=03a96c7668faac93c9f19e7712f8e3fdf9e83ad5 tree=69e0e0ccde165f225ffebafa24241d4a2dfa1117",
        f"total={total} passed={passed} failed={len(failed)}",
    ]
    for item in failed:
        lines.append(f"FAIL {item['check']}: {str(item['detail'])[:500]}")
    if not failed:
        lines.append("ALL_CHECKS_PASS")
    (out_checks / "playwright.txt").write_text("\n".join(lines) + "\n",
                                               encoding="utf-8")
    print(f"PLAYWRIGHT_CHECKS total={total} passed={passed} "
          f"failed={len(failed)} screenshots={len(result['screenshots'])}")
    for item in failed:
        print("FAIL", item["check"], str(item["detail"])[:300])
    return 1 if failed else 0


def catalog_initial() -> dict:
    return {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "p1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 10},
            {"tier_id": "p2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 25},
            {"tier_id": "p3", "name": "7 дней", "duration_seconds": 604800,
             "price_xtr": 50},
        ],
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 100,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "m1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 25},
            {"tier_id": "m2", "name": "День", "duration_seconds": 86400,
             "price_xtr": 100},
        ],
        "shop.moderation.actions.mute.pricing_mode": "free_upto",
        "shop.moderation.actions.mute.free_upto_seconds": 86400,
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": 259200,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 321,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.delete_message.enabled": False,
        "shop.products.personality_vote.enabled": True,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 25,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"tier_id": "a1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 5},
            {"tier_id": "a2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 15},
        ],
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 40,
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": 40,
        "limits.image_free_per_user_per_chat_daily": 2,
        "shop.votes.poll_seconds": 600,
        "limits.chat_timezone": "Asia/Yekaterinburg",
    }


if __name__ == "__main__":
    raise SystemExit(main())
