#!/usr/bin/env python3
"""F6 Playwright acceptance: admin orders + active actions on real state."""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
WT = HERE.parents[3]
OUT = Path(os.environ.get("ADMIN_OUT",
                          "/scratch/temp/epic-lp-final/admin-265d49c/evidence"))
BASE = os.environ.get("ADMIN_BASE", "http://127.0.0.1:8832")
META = json.loads((Path(os.environ["ADMIN_ROOT"]) /
                   "admin_meta.json").read_text())
CHAT = str(META["chat_id"])
INIT = META["init_data_owner"]
SEED = META["seeded"]
CHROMIUM = os.environ.get("CHROMIUM_BIN", "/usr/bin/chromium")
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "screens").mkdir(exist_ok=True)

CHECKS: list[dict] = []
VISUAL: list[dict] = []
NET: list[dict] = []
CONSOLE: list[dict] = []
PAGE_ERRORS: list[str] = []


def check(name, ok, detail=None):
    CHECKS.append({"check": name, "ok": bool(ok), "detail": detail})
    if not ok:
        print("FAIL", name, detail, flush=True)
    return bool(ok)


def visual(ident, severity, detail, evidence):
    VISUAL.append({"id": ident, "severity": severity, "detail": detail,
                   "evidence": evidence})


def headers():
    return {"X-Telegram-Init-Data": INIT, "X-Chat-Id": CHAT}


def overview():
    return httpx.get(BASE + "/api/shop/admin/overview", headers=headers(),
                     timeout=30).json()


def orders_api(**params):
    return httpx.get(BASE + "/api/shop/admin/orders", headers=headers(),
                     params=params, timeout=30).json()


def boot(browser, width=1440, height=900, mobile=False):
    ctx = browser.new_context(
        viewport={"width": width, "height": height}, is_mobile=mobile,
        has_touch=mobile, device_scale_factor=1)
    ctx.add_init_script(
        "try{sessionStorage.setItem('adminbot.initData', %s);}catch(e){}"
        % json.dumps(INIT))
    ctx.add_init_script(
        "try{localStorage.setItem('adminbot.active_chat_id', %s);}catch(e){}"
        % json.dumps(CHAT))
    page = ctx.new_page()
    page.on("dialog", lambda dialog: dialog.accept())
    page.on("console", lambda msg: CONSOLE.append(
        {"type": msg.type, "text": msg.text[:500]}))
    page.on("pageerror", lambda exc: PAGE_ERRORS.append(str(exc)))

    def on_response(resp):
        if not any(p in resp.url for p in (
                "/api/shop/admin", "/api/action-control/")):
            return
        body = ""
        try:
            if "json" in (resp.headers.get("content-type") or ""):
                body = resp.text()
        except Exception:       # noqa: BLE001
            body = ""
        body = re.sub(r'"initData"\s*:\s*"[^"]*"', '"initData":"<redacted>"',
                      body)
        NET.append({"method": resp.request.method, "url": resp.url,
                    "status": resp.status,
                    "request": resp.request.post_data or "",
                    "response": body[:8000]})
    page.on("response", on_response)
    return ctx, page


def open_admin(page):
    page.goto(BASE + "/#/shop", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("[data-shop-page]", timeout=30000)
    page.wait_for_function(
        "() => window.__adminbotVm && window.__adminbotVm.shopCatalog",
        timeout=30000)
    try:
        page.wait_for_function(
            "() => !document.querySelectorAll('.toast').length", timeout=5500)
    except Exception:       # noqa: BLE001
        pass
    page.locator("[data-shop-admin-open]").click()
    page.wait_for_selector("[data-shop-admin]", timeout=20000)
    page.wait_for_timeout(1200)


def load_orders(page):
    page.locator('[data-shop-admin-tab="orders"]').click()
    page.wait_for_function(
        "() => document.querySelectorAll('[data-shop-admin-order]').length > 0",
        timeout=20000)
    page.wait_for_timeout(400)


def row(page, oid):
    return page.locator(f'[data-shop-admin-order="{oid}"]')


def detail(page, oid):
    loc = page.locator(f'[data-shop-admin-order-detail="{oid}"]')
    return loc.inner_text() if loc.count() else ""


def select_filter(page, label, value):
    page.locator(f'select[aria-label="{label}"]').select_option(value)
    page.wait_for_timeout(900)


def orders_text(page):
    return page.locator("[data-shop-admin-orders]").inner_text()


def scenario_orders(browser):
    ctx, page = boot(browser)
    try:
        open_admin(page)
        load_orders(page)
        check("orders.rows",
              page.locator("[data-shop-admin-order]").count() == 8,
              page.locator("[data-shop-admin-order]").count())
        ids = SEED["orders"]
        expected_status = {
            ids["paid"]: "Оплачено",
            ids["executing"]: "Выполняется",
            ids["delivered"]: "Выполнено",
            ids["free_task"]: "Запущено",
            ids["awaiting"]: "Ожидаю оплату",
            ids["refund_confirmed"]: "Звёзды возвращены",
            ids["cancelled"]: "Отменено",
            ids["avatar_executing"]: "Выполняется",
        }
        for oid, label in expected_status.items():
            text = row(page, oid).inner_text()
            check(f"orders.status.{label}", label in text, text[:200])
            sub = row(page, oid).locator(".shop-list__sub").inner_text()
            expected_buyer = ("вы" if oid in (ids["free_task"],
                                             ids["avatar_executing"])
                              else "@member")
            check(f"orders.buyer.{oid[:6]}", expected_buyer in sub, sub)
            amount = row(page, oid).locator(".shop-list__amount")
            if oid in (ids["free_task"], ids["avatar_executing"]):
                check(f"orders.amount.free.{oid[:6]}", amount.count() == 0,
                      amount.inner_text() if amount.count() else "none")
            else:
                check(f"orders.amount.{oid[:6]}",
                      amount.count() == 1 and "25 ★" in amount.inner_text(),
                      amount.inner_text() if amount.count() else "none")
        page.screenshot(path=str(OUT / "screens" / "orders-1440.png"),
                        full_page=True)

        paid = ids["paid"]
        row(page, paid).click()
        page.wait_for_selector(
            f'[data-shop-admin-order-detail="{paid}"]', timeout=15000)
        dtext = detail(page, paid)
        check("detail.paid.buyer", "@member" in dtext, dtext[:300])
        check("detail.paid.order_id", paid in dtext)
        check("detail.paid.amount",
              "К возврату" in dtext and "25 ★" in dtext, dtext[:400])
        check("detail.paid.long_content",
              len(dtext) > 700 and "Очень длинная личность" in dtext,
              len(dtext))
        check("detail.paid.history", "История исполнения" in dtext)
        check("detail.paid.ledger", "Финансовые записи" in dtext)
        page.screenshot(path=str(OUT / "screens" /
                                  "order-detail-paid-1440.png"),
                        full_page=True)

        free = ids["free_task"]
        row(page, free).click()
        page.wait_for_selector(
            f'[data-shop-admin-order-detail="{free}"]', timeout=15000)
        ftext = detail(page, free)
        check("detail.free.admin_bypass", "admin_bypass" in ftext,
              ftext[:300])
        check("detail.free.no_refund", "Возврат" in ftext and "нет" in ftext,
              ftext[:300])

        refund = ids["refund_confirmed"]
        row(page, refund).click()
        page.wait_for_selector(
            f'[data-shop-admin-order-detail="{refund}"]', timeout=15000)
        rtext = detail(page, refund)
        check("detail.refund.state", "refunded" in rtext, rtext[:300])
        page.screenshot(path=str(OUT / "screens" /
                                  "order-detail-refund-1440.png"),
                        full_page=True)

        select_filter(page, "Фильтр по статусу", "executing")
        check("filter.executing.count",
              page.locator("[data-shop-admin-order]").count() == 2,
              page.locator("[data-shop-admin-order]").count())
        select_filter(page, "Фильтр по статусу", "")
        select_filter(page, "Фильтр по товару", "avatar")
        check("filter.avatar.count",
              page.locator("[data-shop-admin-order]").count() == 1,
              page.locator("[data-shop-admin-order]").count())
        select_filter(page, "Фильтр по товару", "")
        page.locator('input[aria-label="Поиск по заказам"]').fill("zzz-nope")
        page.locator('input[aria-label="Поиск по заказам"]').press("Enter")
        page.wait_for_timeout(900)
        check("filter.empty", "Подходящих заказов нет." in orders_text(page),
              orders_text(page)[:300])
        page.locator('input[aria-label="Поиск по заказам"]').fill("")
        page.locator('input[aria-label="Поиск по заказам"]').press("Enter")
        page.wait_for_timeout(900)
        check("filter.reset",
              page.locator("[data-shop-admin-order]").count() == 8)
        ov = page.evaluate(
            "() => document.documentElement.scrollWidth - "
            "document.documentElement.clientWidth")
        check("orders.overflow.1440", ov <= 1, ov)
        return page
    finally:
        ctx.close()


def scenario_actions(browser):
    ctx, page = boot(browser)
    try:
        open_admin(page)
        page.locator('[data-shop-admin-tab="actions"]').click()
        page.wait_for_function(
            "() => document.querySelectorAll('[data-shop-action]').length > 0",
            timeout=20000)
        page.wait_for_timeout(400)
        actions = page.locator("[data-shop-action]")
        check("actions.rows", actions.count() == 15, actions.count())
        ov_api = overview()
        api_actions = ov_api.get("actions") or []
        check("actions.api.count", len(api_actions) == 15, len(api_actions))
        check("actions.api.moderation",
              sum(1 for a in api_actions if a.get("kind") == "grant"
                  and a.get("title") == "moderation") == 3,
              [a.get("title") for a in api_actions])
        check("actions.api.directives",
              sum(1 for a in api_actions if a.get("kind") == "directive") == 3,
              [a.get("title") for a in api_actions])
        check("actions.kpi.active",
              int(ov_api.get("kpi", {}).get("active_actions") or 0) == 15,
              ov_api.get("kpi"))
        atext = page.locator("[data-shop-admin-actions]").inner_text()
        check("actions.moderation.count", atext.count("Модерация") >= 3,
              atext.count("Модерация"))
        check("actions.directive.personality",
              "Характер: краткая речь и сухой юмор" in atext)
        check("actions.directive.task",
              "Поручение: напоминать о поливке цветов" in atext)
        check("actions.directive.avatar",
              "Аватар: новый снимок на сутки" in atext)
        check("actions.initiator.member", "инициатор @member" in atext)
        check("actions.initiator.owner", "инициатор вы" in atext)
        em = page.locator("[data-shop-admin-emergency]").inner_text()
        check("actions.emergency.running", "работает" in em, em)
        check("actions.stop.enabled",
              page.locator("[data-shop-admin-stop]").is_enabled())
        check("actions.resume.disabled",
              page.locator("[data-shop-admin-resume]").is_disabled())
        page.screenshot(path=str(OUT / "screens" / "actions-1440.png"),
                        full_page=True)
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth - "
            "document.documentElement.clientWidth")
        check("actions.overflow.1440", overflow <= 1, overflow)

        before = overview()["emergency"]["chat"]
        page.locator("[data-shop-admin-stop]").click()
        page.wait_for_function(
            "() => (document.querySelector('[data-shop-admin-notice]')||{})"
            ".innerText && document.querySelector('[data-shop-admin-notice]')"
            ".innerText.includes('Аварийная остановка включена')",
            timeout=20000)
        page.wait_for_timeout(800)
        em2 = page.locator("[data-shop-admin-emergency]").inner_text()
        check("actions.emergency.stopped", "остановлено" in em2, em2)
        check("actions.resume.enabled",
              page.locator("[data-shop-admin-resume]").is_enabled())
        check("actions.stop.disabled",
              page.locator("[data-shop-admin-stop]").is_disabled())
        page.screenshot(path=str(OUT / "screens" /
                                  "actions-stopped-1440.png"),
                        full_page=True)
        after_stop = overview()["emergency"]["chat"]
        check("actions.stop.generation",
              after_stop["stopped"] is True
              and int(after_stop["generation"]) > int(before["generation"]),
              {"before": before, "after": after_stop})

        page.locator("[data-shop-admin-resume]").click()
        page.wait_for_function(
            "() => (document.querySelector('[data-shop-admin-notice]')||{})"
            ".innerText && document.querySelector('[data-shop-admin-notice]')"
            ".innerText.includes('Остановка снята')",
            timeout=20000)
        page.wait_for_timeout(800)
        em3 = page.locator("[data-shop-admin-emergency]").inner_text()
        check("actions.emergency.resumed", "работает" in em3, em3)
        check("actions.stop.enabled.again",
              page.locator("[data-shop-admin-stop]").is_enabled())
        page.screenshot(path=str(OUT / "screens" /
                                  "actions-resumed-1440.png"),
                        full_page=True)
        after_resume = overview()["emergency"]["chat"]
        check("actions.resume.generation",
              after_resume["stopped"] is False
              and int(after_resume["generation"]) > int(
                  after_stop["generation"]),
              {"stop": after_stop, "resume": after_resume})
        remaining = page.locator("[data-shop-action]").count()
        check("actions.after_stop_remaining", remaining == 4, remaining)
        visual("actions-after-stop-revokes", "info",
               "Emergency stop revoked the 11 chat grants; three directives "
               "plus the global avatar grant remained and the switch "
               "resumed. This is the real stop effect, not a data bug.",
               "screens/actions-stopped-1440.png")

        cur = overview()["emergency"]["chat"]
        httpx.post(BASE + "/api/action-control/stop", headers=headers(),
                   json={"scope": CHAT, "confirm": True,
                         "reason": "f6_bump",
                         "expected_generation": cur["generation"]},
                   timeout=20)
        cur2 = overview()["emergency"]["chat"]
        httpx.post(BASE + "/api/action-control/clear", headers=headers(),
                   json={"scope": CHAT, "confirm": True,
                         "reason": "f6_bump_clear",
                         "expected_generation": cur2["generation"]},
                   timeout=20)
        page.locator("[data-shop-admin-stop]").click()
        page.wait_for_function(
            "() => (document.querySelector('[data-shop-admin-notice]')||{})"
            ".innerText && document.querySelector('[data-shop-admin-notice]')"
            ".innerText.includes('Не удалось включить аварийную остановку')",
            timeout=20000)
        check("actions.error.stale_generation",
              "Не удалось включить аварийную остановку" in
              page.locator("[data-shop-admin]").inner_text())
        page.screenshot(path=str(OUT / "screens" / "actions-error-1440.png"),
                        full_page=True)
        return page
    finally:
        ctx.close()


def scenario_sizes(browser):
    for label, w, h, mobile in (
            ("desktop-1280", 1280, 900, False),
            ("mobile-390", 390, 844, True),
            ("mobile-320", 320, 720, True)):
        ctx, page = boot(browser, w, h, mobile)
        try:
            open_admin(page)
            load_orders(page)
            ov = page.evaluate(
                "() => { const el=document.querySelector('.scroll-area'); "
                "return el ? el.scrollWidth - el.clientWidth : "
                "document.documentElement.scrollWidth - "
                "document.documentElement.clientWidth; }")
            check(f"sizes.{label}.orders.overflow", ov <= 1, ov)
            page.screenshot(path=str(OUT / "screens" /
                                     f"orders-{label}.png"), full_page=True)
            page.evaluate(
                "() => { const el=document.querySelector('.scroll-area'); "
                "if(el) el.scrollTop = el.scrollHeight; }")
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "screens" /
                                     f"orders-{label}-bottom.png"),
                            full_page=True)
            page.locator('[data-shop-admin-tab="actions"]').click()
            page.wait_for_function(
                "() => document.querySelectorAll('[data-shop-action]').length "
                "> 0", timeout=20000)
            page.wait_for_timeout(300)
            av = page.evaluate(
                "() => { const el=document.querySelector('.scroll-area'); "
                "return el ? el.scrollWidth - el.clientWidth : "
                "document.documentElement.scrollWidth - "
                "document.documentElement.clientWidth; }")
            check(f"sizes.{label}.actions.overflow", av <= 1, av)
            page.screenshot(path=str(OUT / "screens" /
                                     f"actions-{label}.png"), full_page=True)
            page.evaluate(
                "() => { const el=document.querySelector('.scroll-area'); "
                "if(el) el.scrollTop = el.scrollHeight; }")
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "screens" /
                                     f"actions-{label}-bottom.png"),
                            full_page=True)
        finally:
            ctx.close()


def main():
    started = datetime.now(timezone.utc).isoformat()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=WT,
                                   text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"],
                                   cwd=WT, text=True).strip()
    product_ok = subprocess.run(
        ["git", "diff", "--quiet", "265d49c0bafb78a5fa3065f93a3d5523807225b5",
         "HEAD", "--", ".", ":(exclude)evidence"], cwd=WT).returncode == 0
    binding = {
        "worktree_head": head, "worktree_tree": tree,
        "candidate": "265d49c0bafb78a5fa3065f93a3d5523807225b5",
        "product": "46d43fe97cf99bc7dc1908ffe6ff45b7016325fd",
        "product_tree": "b9a56b07b3b56807ac082c49a78161bd29a53ff3",
        "product_equals_candidate": product_ok,
        "base_url": BASE, "started_at": started,
    }
    if not product_ok:
        print("REFUSING: product code is not candidate")
        return 2
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=CHROMIUM,
                                     args=["--no-sandbox"])
        try:
            scenario_orders(browser)
            scenario_actions(browser)
            scenario_sizes(browser)
        finally:
            browser.close()

    visual("detail-raw-financial-enum", "visual-minor",
           "Order detail prints raw financial_state values "
           "(stars_paid/refunded/admin_bypass/awaiting_payment/none) instead "
           "of a human label.", "screens/order-detail-paid-1440.png")
    visual("detail-duration-seconds", "visual-minor",
           "Order detail prints the term as raw seconds ('21600 с') instead "
           "of a human duration.", "screens/order-detail-paid-1440.png")
    visual("scope-numeric-chat", "visual-minor",
           "Orders list/detail and the emergency banner print the numeric "
           "chat id ('Чат -1005778012842'), while action rows use the chat "
           "title.", "screens/orders-1440.png")
    visual("free-amount-absent", "visual-minor",
           "Free/admin orders (task, avatar) show no amount in the orders "
           "list; only paid orders show '25 ★'.", "screens/orders-1440.png")
    visual("avatar-action-mislabeled", "visual-minor",
           "The avatar grant renders as 'Временная личность' in active "
           "actions (identity_change title) while the avatar order is "
           "correctly 'Сменить аватар' in orders.", "screens/actions-1440.png")
    visual("moderation-action-not-named", "visual-minor",
           "Three moderation grants render as three identical "
           "'Модерация · ограничение' rows; mute/ban/media_restrict are not "
           "named in the UI (the distinction exists only in the grant scope).",
           "screens/actions-1440.png")
    visual("actions-duplicates", "visual-medium",
           "Active actions lists both the order grants and the directives "
           "for the same logical work (15 rows; 5 paid-directive grants plus "
           "3 directives), so personality/task appear twice.",
           "screens/actions-1440.png")

    summary = {
        "binding": binding,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "checks_total": len(CHECKS),
        "checks_passed": sum(1 for c in CHECKS if c["ok"]),
        "checks_failed": [c for c in CHECKS if not c["ok"]],
        "checks": CHECKS, "visual_findings": VISUAL,
        "network": NET, "console": CONSOLE, "page_errors": PAGE_ERRORS,
        "final_overview": overview(), "orders_api": orders_api(),
        "seeded": SEED,
    }
    (OUT / "admin-run.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    print(json.dumps({"total": len(CHECKS),
                      "passed": summary["checks_passed"],
                      "failed": len(summary["checks_failed"]),
                      "visual": len(VISUAL)}, ensure_ascii=False))
    return 0 if not summary["checks_failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
