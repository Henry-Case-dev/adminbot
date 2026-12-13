#!/usr/bin/env python3
"""Independent Playwright rendered check for SHOP-EXEC-AVATAR-01.

Runs against the candidate worktree's real web app on an isolated stand
(`rendered_server.py`, real shop service/order store, fake Telegram/Stars).
Covers owner 1280, member 390/320, no-image, checkout error, hidden quoted
order, purchases and admin upload. Saves screenshots + JSON under evidence.

This is an independent executor artifact; it does not reuse the Builder probe
assertions.
"""
from __future__ import annotations

import argparse
import json
import traceback
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8853"
ROOT = Path("/tmp/opencode/shop-avatar-r3/backend")
AVATAR = Path("/scratch/worktrees/b09e23f3a1543f6e/"
              "EPIC-LIVING-PERSONALITY-2ef6a0d1792c-659721a2/"
              "evidence/shop-avatar-fix-r3/fixtures/avatar.png")


def boot(ctx, init: str, chat_id: int) -> None:
    ctx.add_init_script(
        "try{sessionStorage.setItem('adminbot.initData', %s);"
        "localStorage.setItem('adminbot.active_chat_id', %s);}catch(e){}"
        % (json.dumps(init), json.dumps(str(chat_id))))


def open_shop(page, base: str) -> None:
    page.goto(base + "/#/shop", wait_until="networkidle", timeout=90000)
    page.wait_for_selector("[data-shop-page]", timeout=30000)
    page.wait_for_function(
        "() => window.__adminbotVm && window.__adminbotVm.shopCheckoutProduct"
        " !== null || document.querySelector('[data-shop-page]')",
        timeout=30000)
    page.wait_for_timeout(900)


def api_orders(base: str, init: str, chat_id: int) -> list[dict]:
    r = httpx.get(base + "/api/shop/orders", headers={
        "X-Telegram-Init-Data": init, "X-Chat-Id": str(chat_id)}, timeout=20)
    r.raise_for_status()
    return r.json().get("orders", [])


def state(base: str) -> dict:
    return httpx.get(base + "/__executor__/state", timeout=20).json()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--avatar", default=str(AVATAR))
    ap.add_argument("--screens", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    base = args.base.rstrip("/")
    meta = json.loads((Path(args.root) / "executor_meta.json").read_text())
    chat_id = int(meta["chat_id"])
    screens = Path(args.screens)
    screens.mkdir(parents=True, exist_ok=True)
    result: dict = {"base": base, "chat_id": chat_id, "checks": {},
                    "errors": [], "console_errors": []}

    def check(name: str, value: bool, detail=None) -> None:
        result["checks"][name] = {"pass": bool(value), "detail": detail}

    def shot(page, name: str) -> None:
        page.screenshot(path=str(screens / name), full_page=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/chromium",
                                    args=["--no-sandbox"])

        # ---------------- member 390: no fake upload / hidden quote -------
        ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                  is_mobile=True, has_touch=True)
        boot(ctx, meta["init_data_member"], chat_id)
        page = ctx.new_page()
        posts: list[dict] = []
        page.on("request", lambda r: posts.append({
            "method": r.method, "url": r.url,
            "post": (r.post_data or "")[:1200]})
            if r.method == "POST" and "/api/shop" in r.url else None)
        page.on("console", lambda m: result["console_errors"].append(
            {"type": m.type, "text": m.text})
            if m.type == "error" else None)
        page.on("pageerror", lambda e: result["console_errors"].append(
            {"type": "pageerror", "text": str(e)}))
        try:
            open_shop(page, base)
            page.locator("[data-shop-tab='orders']").click()
            page.wait_for_timeout(1200)
            member_orders = {
                "rows": page.locator("[data-shop-order]").count(),
                "text": page.locator("[data-shop-orders]").inner_text(),
            }
            page.locator("[data-shop-tab='active']").click()
            page.wait_for_timeout(900)
            member_active = {
                "text": page.locator("[data-shop-active]").inner_text(),
                "tab_counts": page.locator(".shop-tab__count").all_inner_texts(),
            }
            check("member_quoted_hidden_from_purchases",
                  member_orders["rows"] == 0
                  and "Покупок пока нет" in member_orders["text"],
                  member_orders)
            check("member_active_empty_no_count",
                  "Активных действий пока нет" in member_active["text"]
                  and member_active["tab_counts"] == [], member_active)
            check("member_no_raw_quoted",
                  "quoted" not in page.locator("body").inner_text().lower())

            page.locator("[data-shop-tab='store']").click()
            page.wait_for_timeout(500)
            page.locator('[data-shop-product="avatar"]').click()
            page.wait_for_selector("[data-shop-checkout]", timeout=15000)
            page.wait_for_timeout(500)
            modal = page.locator("[data-shop-checkout]")
            cta = page.locator("[data-shop-confirm]")
            member_modal = {
                "text": modal.inner_text(),
                "file_inputs": modal.locator('input[type="file"]').count(),
                "cta": cta.inner_text().strip(),
                "cta_disabled": cta.is_disabled(),
            }
            shot(page, "member-390-avatar-checkout.png")
            posts.clear()
            cta.click(force=True)
            page.wait_for_timeout(1200)
            member_api = api_orders(base, meta["init_data_member"], chat_id)
            check("member_no_file_picker",
                  member_modal["file_inputs"] == 0, member_modal["file_inputs"])
            check("member_cta_disabled_chat_photo",
                  member_modal["cta_disabled"]
                  and member_modal["cta"] == "Пришлите фото в чат",
                  member_modal["cta"])
            check("member_instruction_send_photo",
                  "Пришлите фотографию в чат" in member_modal["text"]
                  and "Здесь файл выбрать нельзя" in member_modal["text"]
                  and "Аватар меняется во всех чатах" in member_modal["text"],
                  member_modal["text"])
            check("member_no_checkout_post", posts == [], posts)
            check("member_no_order_after_click", member_api == [], member_api)
            result["member"] = {"modal": member_modal, "orders": member_api}
            page.locator("[data-shop-checkout] .btn-ghost").first.click()
            page.wait_for_timeout(400)
        except Exception:       # noqa: BLE001
            result["errors"].append("member390: " + traceback.format_exc())
            shot(page, "member-390-error.png")
        ctx.close()

        # ---------------- member 320: narrow layout ----------------------
        ctx = browser.new_context(viewport={"width": 320, "height": 720},
                                  is_mobile=True, has_touch=True)
        boot(ctx, meta["init_data_member"], chat_id)
        page = ctx.new_page()
        try:
            open_shop(page, base)
            page.locator('[data-shop-product="avatar"]').click()
            page.wait_for_selector("[data-shop-checkout]", timeout=15000)
            # Wait out a pre-existing background config-403 toast (stand-only;
            # not part of the avatar surface) so the screenshot shows the
            # affected state itself.
            page.wait_for_timeout(6500)
            narrow = page.evaluate("""() => {
              const modal = document.querySelector('[data-shop-checkout]');
              const cta = document.querySelector('[data-shop-confirm]');
              const r = cta.getBoundingClientRect();
              return {
                doc_width: document.documentElement.scrollWidth,
                inner_width: window.innerWidth,
                body_width: document.body.scrollWidth,
                cta_left: r.left, cta_right: r.right,
                cta_width: r.width, cta_height: r.height,
                cta: cta.innerText.trim(), cta_disabled: cta.disabled,
                file_inputs: modal.querySelectorAll('input[type=file]').length,
                text: modal.innerText,
              };
            }""")
            shot(page, "member-320-avatar-checkout.png")
            check("member_320_no_horizontal_overflow",
                  narrow["doc_width"] <= narrow["inner_width"]
                  and narrow["body_width"] <= narrow["inner_width"], narrow)
            check("member_320_cta_inside_viewport",
                  0 <= narrow["cta_left"] and narrow["cta_right"]
                  <= narrow["inner_width"] and narrow["cta_width"] > 40,
                  narrow)
            check("member_320_no_file_picker", narrow["file_inputs"] == 0)
            result["member_320"] = narrow
        except Exception:       # noqa: BLE001
            result["errors"].append("member320: " + traceback.format_exc())
            shot(page, "member-320-error.png")
        ctx.close()

        # ---------------- owner 1280: no image, error, upload, valid -----
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        boot(ctx, meta["init_data_owner"], chat_id)
        page = ctx.new_page()
        posts2: list[dict] = []
        page.on("request", lambda r: posts2.append({
            "method": r.method, "url": r.url,
            "post": (r.post_data or "")[:2000]})
            if r.method == "POST" and "/api/shop" in r.url else None)
        page.on("console", lambda m: result["console_errors"].append(
            {"type": m.type, "text": m.text})
            if m.type == "error" else None)
        page.on("pageerror", lambda e: result["console_errors"].append(
            {"type": "pageerror", "text": str(e)}))
        try:
            open_shop(page, base)
            page.locator("[data-shop-admin-open]").click()
            page.wait_for_selector('[data-shop-admin-product="avatar"]',
                                   timeout=15000)
            page.wait_for_timeout(600)
            row = page.locator('[data-shop-admin-product="avatar"]')
            row.get_by_text("Тестировать").click()
            page.wait_for_selector("[data-shop-checkout]", timeout=15000)
            page.wait_for_timeout(500)
            cta0 = page.locator("[data-shop-confirm]")
            owner_invalid = {
                "text": page.locator("[data-shop-checkout]").inner_text(),
                "cta": cta0.inner_text().strip(),
                "cta_disabled": cta0.is_disabled(),
            }
            shot(page, "owner-1280-no-image.png")
            posts2.clear()
            cta0.click(force=True)
            page.wait_for_timeout(900)
            check("owner_no_image_cta_disabled",
                  owner_invalid["cta_disabled"]
                  and owner_invalid["cta"] == "Изображение не выбрано",
                  owner_invalid["cta"])
            check("owner_no_image_instruction",
                  "Загрузите изображение в настройках товара" in owner_invalid["text"],
                  owner_invalid["text"])
            check("owner_no_image_no_post", posts2 == [], posts2)
            owner_before = len(api_orders(base, meta["init_data_owner"],
                                          chat_id))
            check("owner_no_image_no_order", owner_before == 0,
                  {"orders": owner_before})
            result["owner_invalid"] = owner_invalid
            page.locator("[data-shop-checkout] .btn-ghost").first.click()
            page.wait_for_timeout(500)

            # real admin upload through the rendered editor
            row = page.locator('[data-shop-admin-product="avatar"]')
            row.get_by_text("Настроить").click()
            page.wait_for_selector("[data-shop-admin-avatar-upload]",
                                   timeout=15000)
            page.set_input_files("[data-shop-admin-avatar-upload]",
                                 args.avatar)
            page.wait_for_function(
                "() => window.__adminbotVm && "
                "!window.__adminbotVm.shopAdminAvatarBusy && "
                "(window.__adminbotVm.shopAdminAvatarUpload||{}).asset_id",
                timeout=30000)
            page.wait_for_timeout(500)
            asset_id = page.evaluate(
                "() => (window.__adminbotVm.shopAdminAvatarUpload||{})"
                ".asset_id || ''")
            editor_text = page.locator("[data-shop-admin-editor]").inner_text()
            shot(page, "owner-1280-admin-upload.png")
            check("admin_upload_real_asset",
                  str(asset_id).startswith("avat_")
                  and asset_id in editor_text, {"asset_id": asset_id})
            page.locator("[data-shop-admin-cancel]").click()
            page.wait_for_timeout(500)
            if page.locator("[data-shop-admin-leave]").count():
                page.locator("[data-shop-admin-leave-discard]").click()
                page.wait_for_timeout(500)

            row = page.locator('[data-shop-admin-product="avatar"]')
            row.get_by_text("Тестировать").click()
            page.wait_for_selector("[data-shop-checkout]", timeout=15000)
            page.wait_for_timeout(500)
            cta = page.locator("[data-shop-confirm]")
            owner_valid = {
                "text": page.locator("[data-shop-checkout]").inner_text(),
                "cta": cta.inner_text().strip(),
                "cta_disabled": cta.is_disabled(),
            }
            check("owner_valid_cta_enabled",
                  not owner_valid["cta_disabled"]
                  and owner_valid["cta"] == "Установить аватар",
                  owner_valid["cta"])
            check("owner_valid_shows_uploaded_image",
                  "Изображение загружено в настройках товара"
                  in owner_valid["text"], owner_valid["text"])
            shot(page, "owner-1280-valid-checkout.png")

            # checkout error state: external failure must not look like success
            before = len(state(base)["orders"])
            page.route("**/api/shop/checkout", lambda route: route.fulfill(
                status=500, content_type="application/json",
                body='{"detail":"executor forced failure"}'))
            posts2.clear()
            cta.click()
            page.wait_for_timeout(2000)
            err_notice = (page.locator("[data-shop-notice]").inner_text()
                          if page.locator("[data-shop-notice]").count() else "")
            after_err = len(state(base)["orders"])
            shot(page, "owner-1280-checkout-error.png")
            check("checkout_error_no_false_success",
                  "запущен" not in err_notice.lower()
                  and "Запущено" not in page.locator("body").inner_text(),
                  err_notice)
            check("checkout_error_no_order_created",
                  after_err == before, {"before": before, "after": after_err})
            result["owner_error"] = {"notice": err_notice,
                                     "orders_before": before,
                                     "orders_after": after_err}
            page.unroute("**/api/shop/checkout")
            page.wait_for_timeout(300)

            # valid checkout after removing the failure
            posts2.clear()
            if page.locator("[data-shop-checkout]").count() == 0:
                row = page.locator('[data-shop-admin-product="avatar"]')
                row.get_by_text("Тестировать").click()
                page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                page.wait_for_timeout(400)
            cta = page.locator("[data-shop-confirm]")
            cta.click()
            page.wait_for_timeout(2500)
            valid_notice = (page.locator("[data-shop-notice]").inner_text()
                            if page.locator("[data-shop-notice]").count()
                            else "")
            owner_api = api_orders(base, meta["init_data_owner"], chat_id)
            check("owner_valid_sends_real_asset", any(
                asset_id in p["post"] for p in posts2
                if p["url"].endswith("/api/shop/checkout")), posts2)
            check("owner_valid_authorized", any(
                o.get("status") == "authorized_unpaid" for o in owner_api),
                owner_api)
            check("owner_no_false_awaiting",
                  not any("Ожидаю оплату" in (o.get("status_label") or "")
                          or o.get("display_status") == "awaiting_payment"
                          for o in owner_api), owner_api)

            if page.locator("[data-shop-checkout]").count():
                page.locator("[data-shop-checkout] .btn-ghost").first.click()
                page.wait_for_timeout(400)
            page.locator("[data-shop-tab='orders']").click()
            page.wait_for_timeout(1400)
            purchases = [r.inner_text().replace("\n", " | ")
                         for r in page.locator("[data-shop-order]").all()]
            check("owner_purchases_started_label",
                  any("Запущено" in p for p in purchases)
                  and not any("Ожидаю оплату" in p for p in purchases),
                  purchases)
            shot(page, "owner-1280-purchases.png")
            result["owner_valid"] = {
                "asset_id": asset_id, "modal": owner_valid,
                "notice": valid_notice, "purchases": purchases,
                "orders": owner_api,
            }
        except Exception:       # noqa: BLE001
            result["errors"].append("owner: " + traceback.format_exc())
            shot(page, "owner-1280-error.png")
        ctx.close()

        # ---------------- API negative controls (live stand) -------------
        try:
            before_orders = state(base)["orders"]
            neg = {}
            for name, target in [
                ("description", {"description": "avatar.png",
                                 "mime_type": "image/png"}),
                ("avatar_name", {"avatar_name": "avatar.png"}),
            ]:
                r = httpx.post(base + "/api/shop/checkout", headers={
                    "X-Telegram-Init-Data": meta["init_data_member"],
                    "X-Chat-Id": str(chat_id)},
                    json={"product_key": "avatar", "duration_seconds": 3600,
                          "target": target}, timeout=30)
                neg[name] = {"status": r.status_code, "body": r.json()}
            after_orders = state(base)["orders"]
            check("api_name_only_refused",
                  all(v["body"].get("status") == "target_required"
                      and v["body"].get("reason") == "avatar_image_required"
                      for v in neg.values()), neg)
            check("api_name_only_no_order",
                  len(after_orders) == len(before_orders),
                  {"before": len(before_orders), "after": len(after_orders)})

            # Arbitrary client file_id: this stand has no avatar preflight.
            r = httpx.post(base + "/api/shop/checkout", headers={
                "X-Telegram-Init-Data": meta["init_data_member"],
                "X-Chat-Id": str(chat_id)},
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "target": {"file_id": "arbitrary-not-resolved"}},
                timeout=30)
            arbitrary = {"status": r.status_code, "body": r.json()}
            check("api_arbitrary_file_id_refused_before_invoice",
                  arbitrary["body"].get("status") != "invoice_created", arbitrary)
            result["api_arbitrary_file_id"] = arbitrary
            result["api_negative"] = neg
        except Exception:       # noqa: BLE001
            result["errors"].append("api: " + traceback.format_exc())

        browser.close()

    result["verdict"] = "PASS" if (
        all(v["pass"] for v in result["checks"].values())
        and not result["errors"]) else "FAIL"
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    print(json.dumps({"verdict": result["verdict"],
                      "checks": result["checks"],
                      "errors": result["errors"]}, ensure_ascii=False,
                     indent=2))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
