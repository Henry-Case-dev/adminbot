#!/usr/bin/env python3
"""Rendered corrective probes for Admin/Mini App shop copy and consent UI.

Runs the real worktree's shop templates and app.js in Chromium. Only API
responses are fixtures; upload, catalog-stale and checkout handlers remain
the real frontend code. The image upload response represents a server-issued
asset reference and is not sent to Telegram or a product backend.
"""
from __future__ import annotations

import importlib.util
import base64
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import zlib

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
subprocess.run(['git', '-C', str(ROOT), 'diff', '--exit-code', '--quiet', 'HEAD', '--', 'web'], check=True)
HARNESS = ROOT / "evidence/shop-visual-admin-tma/harness/render_shop.py"
SPEC = importlib.util.spec_from_file_location("render_shop", HARNESS)
assert SPEC and SPEC.loader
H = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = H
SPEC.loader.exec_module(H)

OUT = Path(__file__).resolve().parent / 'stale-checkout'
SCREENS = OUT / "screens"
SCREENS.mkdir(parents=True, exist_ok=True)
STATE = {"upload": None, "checkout": None, "stale": False,
         "stale_attempts": 0}
ORIGINAL_API = H._api_payload


def png_avatar_probe():
    """A small, visibly non-empty image so the preview is observable."""
    width = height = 64
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            circle = (x - 31) ** 2 + (y - 31) ** 2 < 18 ** 2
            row.extend((238, 190, 92) if circle else (35, 76, 128))
        rows.append(bytes(row))

    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows)))
            + chunk(b"IEND", b""))


def api_payload(method, url, headers, post_data):
    path = url.split("?")[0]
    if path.endswith('/api/me') and not STATE['owner']:
        return 200, dict(H.M.ME_JSON, is_global_admin=False, role_name='member', permissions={})
    if path.endswith('/api/shop/describe'):
        STATE['descriptions'].append(json.loads(post_data))
        amount = 35 if STATE['confirmations'] else 25
        price = f'{amount} ⭐️'
        return 200, {'status': 'preview', 'session_id': 'probe-session', 'preview': {
            'fingerprint': f'offer-{amount}', 'price_xtr': amount, 'price_text': price,
            'free': False, 'conditions': f'Голосование за ограничение на час. Стоимость {price}.',
            'tier_id': 'hour', 'duration_seconds': 3600,
            'duration_options': [{'seconds': 3600, 'tier_id': 'hour', 'label': '1 ч', 'price_text': price}]}}
    if path.endswith('/api/shop/confirm'):
        STATE['confirmations'].append(json.loads(post_data))
        return 200, {'status': 'unavailable', 'session_id': 'probe-session', 'preview': {},
                     'message': 'Стоимость изменилась. Звёзды не списаны.'}
    if path.endswith("/api/shop/balance"):
        return 200, {
            "ok": True, "credits": 12, "credits_available": True,
            "free": {"available": True, "status": "available",
                     "remaining": 2, "note": ""},
            "packages": {"size": 5, "price_xtr": 25,
                         "price_label": "25 ★", "can_purchase": True},
            "note": "Купленные генерации не сгорают.",
        }
    if path.endswith(("/api/shop/catalog", "/api/shop/admin/overview")):
        status, payload = ORIGINAL_API(method, url, headers, post_data)
        if status == 200:
            payload.update(owner_privilege=STATE['owner'], is_global_admin=STATE['owner'])
            for product in payload.get("products", []):
                if product['key'] == 'personality' and STATE['stale_attempts']:
                    product['tiers'][0] = H._tier('t-30m', '30 минут', 1800, 17)
                    product.update(revision='rev-2', config_revision='rev-2', tier_min_xtr=17,
                                   price_label='от 17 ★', storefront_price_label='от 17 ★')
                if product.get('key') == 'image_generation':
                    product.update(price_xtr=25, price_label='25 ★', storefront_price_label='25 ★', free=False)
                if product.get("key") == "avatar":
                    product.update({
                        "executor_available": True,
                        "admin_run_available": True,
                        "purchasable": True,
                        "availability": {
                            "state": "available", "reasons": [],
                            "reason_labels": [], "note": "",
                        },
                    })
        return status, payload
    if path.endswith("/api/shop/admin/avatar/upload") and method == "POST":
        body = json.loads(post_data or "{}")
        if (body.get("filename") != "selected-avatar.png"
                or body.get("mime") != "image/png"
                or not body.get("data_base64")):
            return 422, {"detail": "Недопустимое изображение."}
        STATE["upload"] = {
            "filename": body["filename"],
            "asset_id": "probe-asset-1",
            "data_base64": body["data_base64"],
        }
        return 200, {
            "ok": True, "asset_id": "probe-asset-1",
            "mime": "image/png", "filename": body["filename"],
            "target": {"asset_id": "probe-asset-1",
                       "description": body["filename"],
                       "mime_type": "image/png"},
            "note": "Изображение сохранено. Передайте asset_id в оформлении аватара для проверки реального исполнителя.",
        }
    if path.endswith("/api/shop/checkout") and method == "POST":
        body = json.loads(post_data or "{}")
        STATE["checkout"] = body
        if STATE["stale"]:
            STATE['stale_attempts'] += 1
            return 200, {
                "status": "stale",
                "message": "Цена изменилась. Обновите предложение. "
                           "Звёзды не списаны.",
            }
        target = body.get("target") or {}
        if (body.get("kind") == "admin"
                and target.get("asset_id") == "probe-asset-1"):
            return 200, {"status": "authorized_unpaid", "order_id": "probe"}
        return 422, {"status": "target_required",
                     "message": "Изображение не выбрано."}
    return ORIGINAL_API(method, url, headers, post_data)


H._api_payload = api_payload
H.OUT = str(OUT)
H.SHOTS = str(SCREENS)
os.makedirs(H.SHOTS, exist_ok=True)
results = []
server = H._start_server()

try:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for name, width, height, mobile in (
                ("desktop", 1440, 900, False),
                ("mobile", 390, 844, True),
            ):
                STATE.update(upload=None, checkout=None, stale=False, stale_attempts=0,
                             owner=False, descriptions=[], confirmations=[])
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    is_mobile=mobile, has_touch=mobile,
                )
                context.add_init_script(H.M.TMA_STUB)
                context.add_init_script(
                    "localStorage.setItem('adminbot.active_chat_id', '%s')"
                    % H.CHAT_ID)
                errors = []
                context.route("**/api/**", lambda route: H._fulfill(route, {"failures": errors}))
                page = context.new_page()
                page.on('pageerror', lambda exc: errors.append(str(exc)))
                page.set_default_timeout(6000)
                page.goto("http://127.0.0.1:%d/web/index.html#/shop" % H.PORT,
                          wait_until="load")
                page.locator("[data-shop-page]").wait_for()

                # Ordinary storefront: the selected package size comes from
                # the balance endpoint, independent of the purchased balance.
                page.locator("[data-shop-product='image_generation']").click()
                page.locator("[data-shop-pack-size]").wait_for()
                package = page.locator("[data-shop-pack-size]").inner_text()
                assert package.strip() == "5 генераций в пакете", package
                assert page.locator('[data-shop-confirm]').inner_text() == 'Купить 5 генераций за 25 ★'
                assert not page.locator('[data-shop-admin-open]').count()
                page.screenshot(path=str(SCREENS / (name + "-package-checkout.png")))
                page.locator("[data-shop-checkout] .shop-modal__close").click()

                # The Mini App has no local upload seam. It explains the chat
                # action and leaves checkout disabled without a real reference.
                page.locator("[data-shop-product='avatar']").click()
                avatar_text = page.locator("[data-shop-checkout]").inner_text()
                assert "Пришлите фотографию в чат" in avatar_text
                assert page.locator("[data-shop-avatar-input]").count() == 0
                assert page.locator("[data-shop-confirm]").is_disabled()
                page.screenshot(path=str(SCREENS / (name + "-member-avatar.png")))
                page.locator("[data-shop-checkout] .shop-modal__close").click()

                # Admin selects and uploads an image through the real file
                # input and then opens the actual administrative confirmation.
                STATE['owner'] = True
                page.reload()
                page.locator("[data-shop-product='avatar']").wait_for()
                assert 'Stars' not in page.locator('.shop-head').inner_text()
                assert 'Бесплатно' in page.locator("[data-shop-product='avatar']").inner_text()
                page.locator("[data-shop-admin-open]").click()
                page.locator("[data-shop-admin-tab='products']").wait_for()
                avatar_row = page.locator("[data-shop-admin-product='avatar']")
                avatar_row.locator(".shop-table__actions button").nth(0).click()
                page.locator("[data-shop-admin-editor]").wait_for()
                page.locator('[data-shop-admin-avatar-upload]').set_input_files({
                    'name': 'invalid.png', 'mimeType': 'image/png', 'buffer': b'invalid'})
                assert page.locator('[data-shop-avatar-error]').inner_text() == 'Недопустимое изображение.'
                page.locator('[data-shop-admin-cancel]').click()
                avatar_row.locator('[data-shop-admin-test]').click()
                assert page.locator('[data-shop-confirm]').is_disabled()
                assert not page.locator('[data-shop-avatar-preview]').count()
                page.locator('[data-shop-checkout] .shop-modal__close').click()
                avatar_row.locator('.shop-table__actions button').first.click()
                page.locator("[data-shop-admin-avatar-upload]").set_input_files({
                    "name": "selected-avatar.png", "mimeType": "image/png",
                    "buffer": png_avatar_probe(),
                })
                page.get_by_text("Загружено: selected-avatar.png").wait_for()
                page.screenshot(path=str(SCREENS / (name + "-avatar-uploaded.png")))
                page.locator("[data-shop-admin-cancel]").click()
                avatar_row.locator("[data-shop-admin-test]").click()
                page.locator("[data-shop-checkout]").wait_for()
                confirm_text = page.locator("[data-shop-checkout]").inner_text()
                assert "selected-avatar.png" in confirm_text
                assert "Аватар изменится во всех чатах" in confirm_text
                scope_warning = page.locator("[data-shop-avatar-scope]")
                assert scope_warning.is_visible()
                preview_image = page.locator("[data-shop-avatar-preview]")
                assert preview_image.is_visible(), "uploaded image preview is missing"
                assert preview_image.get_attribute("src") == (
                    "data:image/png;base64," + STATE["upload"]["data_base64"])
                assert preview_image.evaluate("img => img.complete && img.naturalWidth > 0"), (
                    "preview does not render the uploaded image content")
                assert preview_image.evaluate("img => img.naturalWidth >= 64"), (
                    "preview must render the actual image, not a 1px placeholder")
                assert base64.b64decode(STATE['upload']['data_base64']) == png_avatar_probe()
                assert scope_warning.evaluate("el => !!(el.compareDocumentPosition("
                    "document.querySelector('[data-shop-confirm]')) & 4)"), (
                    "all-chats warning must appear before the consequential CTA")
                assert "ожидаю оплат" not in confirm_text.lower()
                assert "владель" not in confirm_text.lower()
                assert not page.locator("[data-shop-confirm]").is_disabled()
                assert page.locator('[data-shop-confirm]').inner_text() == 'Установить аватар'
                boxes = [loc.bounding_box() for loc in (preview_image, scope_warning, page.locator('[data-shop-confirm]'))]
                assert all(0 <= b['x'] and b['x'] + b['width'] <= width and 0 <= b['y'] and b['y'] + b['height'] <= height for b in boxes), boxes
                assert boxes[0]['width'] >= 64 and boxes[0]['y'] < boxes[1]['y'] < boxes[2]['y']
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(SCREENS / (name + "-avatar-confirm.png")))
                page.locator("[data-shop-confirm]").click()
                page.locator("[data-shop-checkout]").wait_for(state="detached")
                assert STATE["checkout"]
                assert STATE["checkout"]["target"]["asset_id"] == "probe-asset-1"
                assert STATE["checkout"]["target"]["description"] == "selected-avatar.png"
                avatar_checkout = dict(STATE["checkout"])
                page.locator("[data-shop-checkout]").wait_for(state="detached")

                # Ordinary checkout: show the server's stale-price reason,
                # rather than inferring new terms from the old card.
                # The confirmed admin run returns to the storefront and opens
                # the purchases tab. Return to the catalog through the real
                # user navigation before opening the ordinary checkout.
                page.locator("[data-shop-tab='store']").click()
                page.locator("[data-shop-product='avatar']").click()
                assert page.locator('[data-shop-confirm]').is_disabled()
                assert not page.locator('[data-shop-avatar-preview]').count()
                STATE['owner'] = False
                page.reload()
                page.locator("[data-shop-product='personality']").click()
                page.locator("[data-shop-personality-text]").fill(
                    "спокойный ведущий с короткими ответами")
                STATE["stale"] = True
                old_cta = page.locator('[data-shop-confirm]').inner_text()
                assert old_cta == 'Оплатить 10 ★', old_cta
                page.locator("[data-shop-confirm]").click()
                stale_notice = page.locator("[data-shop-notice]")
                stale_notice.wait_for()
                assert not page.locator('[data-shop-confirm]').count()
                stale_text = stale_notice.inner_text()
                assert stale_text == (
                    "Цена изменилась. Обновите предложение. Звёзды не списаны."), stale_text
                card = page.locator("[data-shop-product='personality']")
                card.filter(has_text='17 ★').wait_for()
                page.screenshot(path=str(SCREENS / (name + "-stale-offer.png")))
                card.click()
                new_cta = page.locator('[data-shop-confirm]').inner_text()
                assert new_cta == 'Оплатить 17 ★', new_cta
                assert not page.locator('[data-shop-confirm]').is_disabled()
                assert STATE['stale_attempts'] == 1
                page.screenshot(path=str(SCREENS / (name + '-reopened.png')))
                STATE['stale'] = False
                page.locator('[data-shop-checkout] .shop-modal__close').click()
                page.locator("[data-shop-product='moderation']").click()
                page.locator('[data-shop-moderation-text]').fill('Давайте на час выключим Лёше звук')
                confirm = page.locator('[data-shop-confirm]')
                notice = page.locator('[data-shop-checkout-notice]')
                confirm.click()
                page.locator('[data-shop-intake-preview]').wait_for()
                assert confirm.inner_text() == 'Оплатить 25 ★'
                confirm.click()
                page.locator('[data-shop-intake-preview]').filter(has_text='35 ★').wait_for()
                assert notice.inner_text() == 'Стоимость изменилась. Звёзды не списаны.'
                assert confirm.inner_text() == 'Оплатить 35 ★'
                assert '⭐' not in page.locator('[data-shop-checkout]').inner_text()
                assert STATE['confirmations'] == [{'session_id':'probe-session', 'fingerprint':'offer-25'}]
                first, refreshed = STATE['descriptions']
                assert refreshed == dict(first, session_id='probe-session')
                assert not errors, errors
                page.screenshot(path=str(SCREENS / (name + '-refreshed.png')))

                results.append({
                    "viewport": {"width": width, "height": height,
                                 "mobile": mobile},
                    "package_text": package.strip(),
                    'preview_warning_button': boxes,
                    'confirmations': STATE['confirmations'],
                    'refreshed': page.locator('[data-shop-checkout]').inner_text(),
                    "member_avatar_text": avatar_text,
                    "member_avatar_has_file_picker": False,
                    "avatar_confirm_text": confirm_text,
                    "avatar_checkout_asset_id": avatar_checkout["target"]["asset_id"],
                    "stale_server_message": stale_text,
                    'checkout_before_and_after_reopen': [old_cta, new_cta],
                    'stale_attempts': STATE['stale_attempts'],
                    "screens": sorted(path.name for path in SCREENS.glob(
                        name + "-*.png")),
                })
                context.close()
        finally:
            browser.close()
finally:
    server.shutdown()
    server.server_close()

report = {
    "base": "664c74dcdb53e40eb9d547a6b0f6049799ea44fc",
    "candidate": subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
    "tree": subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD^{tree}"], text=True).strip(),
    "scope": "Admin/Mini App shop, avatar upload confirmation, package size, stale price",
    "renderer": "Playwright Python Chromium",
    "api_boundary": "local deterministic fixtures; no Telegram or product backend",
    "preserved_preexisting_observation": {
        "status": 403,
        "request": "GET /api/config/keys/status",
        "detail": "нет доступа к чату",
        "scope": "Member 7002 boot toast at 390 and 320 on 4933ce454cc4b79def568a03c5eba73fca02b4b6. Historical observation only.",
        "reference": "evidence/shop-avatar-review-final5/REVIEW.md#F5",
        "changed_by_probe": False,
    },
    "results": results,
}
(OUT / "rendered.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
