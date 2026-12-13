#!/usr/bin/env python3
"""SHOP-EXEC-AVATAR-01 — rendered web check for the avatar payload seam.

Runs against the real ``web.app.create_app`` backend bootstrapped by
``evidence/epic-lp-final-release/rendered/_exec/real_backend.py`` (isolated
SQLite, fake Telegram/Stars boundary). It proves:

* member Mini App: no local file picker, chat-image instruction, disabled CTA,
  no POST, no order, no active row;
* member narrow 320: no horizontal overflow, CTA inside the viewport;
* owner without an uploaded image: no run, no payment state, no POST;
* owner admin test path: real uploaded ``asset_id`` is sent, the order is
  authorized and shows «Запущено», not «Ожидаю оплату».

No real Telegram, Stars, production DB or network effect is used.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright


def api_orders(base: str, init: str, chat_id: str) -> list[dict]:
    r = httpx.get(base + "/api/shop/orders", headers={
        "X-Telegram-Init-Data": init, "X-Chat-Id": chat_id}, timeout=20)
    return r.json().get("orders", [])


def boot(ctx, init: str, chat_id: str) -> None:
    ctx.add_init_script(
        "try{sessionStorage.setItem('adminbot.initData', %s);"
        "localStorage.setItem('adminbot.active_chat_id', %s);}catch(e){}"
        % (json.dumps(init), json.dumps(chat_id)))


def open_shop(page, base: str) -> None:
    page.goto(base + "/#/shop", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("[data-shop-page]", timeout=30000)
    page.wait_for_function(
        "() => window.__adminbotVm && window.__adminbotVm.shopCatalog",
        timeout=30000)
    page.wait_for_timeout(600)


def shot(page, screens: Path, name: str) -> None:
    page.screenshot(path=str(screens / name), full_page=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--avatar", required=True)
    ap.add_argument("--screens", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    base = args.base.rstrip("/")
    root = Path(args.root)
    screens = Path(args.screens)
    screens.mkdir(parents=True, exist_ok=True)
    meta = json.loads((root / "executor_meta.json").read_text())
    chat_id = str(meta["chat_id"])
    result: dict = {"base": base, "chat_id": chat_id}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/chromium", args=["--no-sandbox"])

        # ── member: truthful checkout, no fake payload ─────────────────
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844}, is_mobile=True,
            has_touch=True)
        boot(ctx, meta["init_data_member"], chat_id)
        page = ctx.new_page()
        reqs: list[dict] = []
        page.on("request", lambda r: reqs.append({
            "method": r.method, "url": r.url,
            "post": (r.post_data or "")[:800]})
            if r.method == "POST" and "/api/shop" in r.url else None)
        open_shop(page, base)
        page.locator('[data-shop-product="avatar"]').click()
        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
        page.wait_for_timeout(300)
        modal = page.locator("[data-shop-checkout]")
        cta = page.locator("[data-shop-confirm]")
        member = {
            "file_inputs": modal.locator('input[type="file"]').count(),
            "modal_text": modal.inner_text(),
            "cta": cta.inner_text().strip(),
            "cta_disabled": cta.is_disabled(),
        }
        shot(page, screens, "member-avatar-checkout-390.png")
        cta.click(force=True)
        page.wait_for_timeout(1200)
        member["post_requests"] = reqs
        member["orders_after_click"] = api_orders(
            base, meta["init_data_member"], chat_id)
        page.locator("[data-shop-checkout] .btn-ghost").first.click()
        page.wait_for_timeout(600)
        page.locator("[data-shop-tab='orders']").click()
        page.wait_for_timeout(1000)
        member["purchases"] = page.locator("[data-shop-order]").count()
        page.locator("[data-shop-tab='active']").click()
        page.wait_for_timeout(800)
        member["active"] = page.locator("[data-shop-active]").inner_text()
        shot(page, screens, "member-purchases-390.png")
        result["member"] = member
        ctx.close()

        # ── member 320: layout and CTA inside the viewport ─────────────
        ctx = browser.new_context(
            viewport={"width": 320, "height": 720}, is_mobile=True,
            has_touch=True)
        boot(ctx, meta["init_data_member"], chat_id)
        page = ctx.new_page()
        open_shop(page, base)
        page.locator('[data-shop-product="avatar"]').click()
        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
        page.wait_for_timeout(300)
        result["member_320"] = page.evaluate("""() => {
          const modal = document.querySelector('[data-shop-checkout]');
          const cta = document.querySelector('[data-shop-confirm]');
          const r = cta.getBoundingClientRect();
          return {
            overflow: document.documentElement.scrollWidth > window.innerWidth,
            cta: cta.innerText.trim(), cta_disabled: cta.disabled,
            cta_left: r.left, cta_right: r.right, cta_width: r.width,
            cta_height: r.height, viewport: window.innerWidth,
            text: modal.innerText,
          };
        }""")
        shot(page, screens, "member-avatar-checkout-320.png")
        ctx.close()

        # ── owner: no image -> no order; uploaded asset -> valid run ───
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        boot(ctx, meta["init_data_owner"], chat_id)
        page = ctx.new_page()
        reqs2: list[dict] = []
        page.on("request", lambda r: reqs2.append({
            "method": r.method, "url": r.url,
            "post": (r.post_data or "")[:800]})
            if r.method == "POST" and "/api/shop" in r.url else None)
        open_shop(page, base)
        page.locator("[data-shop-admin-open]").click()
        page.wait_for_selector('[data-shop-admin-product="avatar"]',
                               timeout=15000)
        page.wait_for_timeout(500)
        row = page.locator('[data-shop-admin-product="avatar"]')
        row.get_by_text("Тестировать").click()
        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
        page.wait_for_timeout(400)
        cta0 = page.locator("[data-shop-confirm]")
        owner_invalid = {
            "cta": cta0.inner_text().strip(),
            "cta_disabled": cta0.is_disabled(),
            "modal_text": page.locator("[data-shop-checkout]").inner_text(),
        }
        shot(page, screens, "owner-avatar-no-image-1280.png")
        owner_invalid["post_requests"] = list(reqs2)
        owner_invalid["orders_after_invalid"] = api_orders(
            base, meta["init_data_owner"], chat_id)
        page.locator("[data-shop-checkout] .btn-ghost").first.click()
        page.wait_for_timeout(500)
        row = page.locator('[data-shop-admin-product="avatar"]')
        row.get_by_text("Настроить").click()
        page.wait_for_selector("[data-shop-admin-avatar-upload]",
                               timeout=15000)
        page.set_input_files("[data-shop-admin-avatar-upload]", args.avatar)
        page.wait_for_function(
            "() => window.__adminbotVm && "
            "!window.__adminbotVm.shopAdminAvatarBusy && "
            "window.__adminbotVm.shopAdminAvatarUpload", timeout=20000)
        page.wait_for_timeout(400)
        uploaded = {
            "asset_id": page.evaluate(
                "() => (window.__adminbotVm.shopAdminAvatarUpload||{}).asset_id"),
            "editor_text": page.locator("[data-shop-admin-editor]").inner_text(),
        }
        shot(page, screens, "owner-avatar-upload-1280.png")
        page.locator("[data-shop-admin-cancel]").click()
        page.wait_for_timeout(400)
        if page.locator("[data-shop-admin-leave]").count():
            page.locator("[data-shop-admin-leave-discard]").click()
            page.wait_for_timeout(400)
        row = page.locator('[data-shop-admin-product="avatar"]')
        row.get_by_text("Тестировать").click()
        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
        page.wait_for_timeout(400)
        cta = page.locator("[data-shop-confirm]")
        owner_valid = {
            "cta": cta.inner_text().strip(),
            "cta_disabled": cta.is_disabled(),
            "modal_text": page.locator("[data-shop-checkout]").inner_text(),
        }
        shot(page, screens, "owner-avatar-checkout-1280.png")
        cta.click()
        page.wait_for_timeout(2500)
        owner_valid["post_requests"] = list(reqs2)
        owner_valid["notice"] = (
            page.locator("[data-shop-notice]").inner_text()
            if page.locator("[data-shop-notice]").count() else "")
        page.locator("[data-shop-tab='orders']").click()
        page.wait_for_timeout(1200)
        owner_valid["purchases"] = [
            r.inner_text().replace("\n", " | ")
            for r in page.locator("[data-shop-order]").all()]
        owner_valid["orders_after_valid"] = api_orders(
            base, meta["init_data_owner"], chat_id)
        shot(page, screens, "owner-purchases-1280.png")
        result["owner_upload"] = uploaded
        result["owner_invalid"] = owner_invalid
        result["owner_valid"] = owner_valid
        ctx.close()
        browser.close()

    # ── independent API reproducer: filename-only payload ─────────────
    invalid = httpx.post(
        base + "/api/shop/checkout",
        headers={"X-Telegram-Init-Data": meta["init_data_member"],
                 "X-Chat-Id": chat_id},
        json={"product_key": "avatar", "duration_seconds": 3600,
              "target": {"description": "avatar.png", "mime_type": "image/png"}},
        timeout=30).json()
    result["api_member_filename_only"] = {
        "response": invalid,
        "orders": api_orders(base, meta["init_data_member"], chat_id),
    }

    checks = {
        "member_no_file_input": result["member"]["file_inputs"] == 0,
        "member_cta_disabled": result["member"]["cta_disabled"] is True,
        "member_cta_names_chat": result["member"]["cta"] == "Пришлите фото в чат",
        "member_no_post": result["member"]["post_requests"] == [],
        "member_no_orders": result["member"]["orders_after_click"] == [],
        "member_no_purchases": result["member"]["purchases"] == 0,
        "member_no_active": "Активных действий пока нет" in result["member"]["active"],
        "member_320_no_overflow": result["member_320"]["overflow"] is False,
        "member_320_cta_inside": (
            result["member_320"]["cta_left"] >= 0
            and result["member_320"]["cta_right"] <= result["member_320"]["viewport"]),
        "owner_invalid_cta_disabled": result["owner_invalid"]["cta_disabled"] is True,
        "owner_invalid_cta_label": (
            result["owner_invalid"]["cta"] == "Изображение не выбрано"),
        "owner_invalid_no_post": result["owner_invalid"]["post_requests"] == [],
        "owner_invalid_no_order": result["owner_invalid"]["orders_after_invalid"] == [],
        "owner_upload_real_asset": str(
            result["owner_upload"]["asset_id"] or "").startswith("avat_"),
        "owner_valid_cta_enabled": result["owner_valid"]["cta_disabled"] is False,
        "owner_valid_cta_label": result["owner_valid"]["cta"] == "Установить аватар",
        "owner_valid_sends_asset": any(
            str(result["owner_upload"]["asset_id"]) in r["post"]
            for r in result["owner_valid"]["post_requests"]
            if "/api/shop/checkout" in r["url"]),
        "owner_valid_authorized": any(
            o.get("status") == "authorized_unpaid"
            for o in result["owner_valid"]["orders_after_valid"]),
        "owner_valid_shows_started": any(
            "Запущено" in p for p in result["owner_valid"]["purchases"]),
        "owner_no_false_awaiting": not any(
            "Ожидаю оплату" in p for p in result["owner_valid"]["purchases"]),
        "api_refuses_filename": (
            result["api_member_filename_only"]["response"].get("status")
            == "target_required"
            and result["api_member_filename_only"]["response"].get("reason")
            == "avatar_image_required"),
        "api_no_order": result["api_member_filename_only"]["orders"] == [],
    }
    result["checks"] = checks
    result["verdict"] = "PASS" if all(checks.values()) else "FAIL"
    Path(args.out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"verdict": result["verdict"], "checks": checks},
                     ensure_ascii=False, indent=2))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
