#!/usr/bin/env python3
"""Supplemental focused checks: JPEG upload success + upload error state."""
from __future__ import annotations
import json, os, time
from pathlib import Path
from playwright.sync_api import sync_playwright

EVIDENCE = Path(__file__).resolve().parents[1]
PNG_DIR = EVIDENCE / "png"; JSON_DIR = EVIDENCE / "json"; CHECKS_DIR = EVIDENCE / "checks"; RAW_DIR = EVIDENCE / "raw"
for d in (PNG_DIR, JSON_DIR, CHECKS_DIR, RAW_DIR): d.mkdir(parents=True, exist_ok=True)
BASE = os.environ.get("STAND_URL", "http://127.0.0.1:48061").rstrip("/")
META = json.loads(Path(os.environ.get("STAND_META", "/tmp/opencode/lp-final-ui-visual-2.58.356/pw/meta.json")).read_text(encoding="utf-8"))
OWNER_ID = int(META["owner_id"]); CHAT_A = int(META["chats"][0]["chat_id"]); OWNER_INIT = META["init_data_owner"]
JPEG = RAW_DIR / "avatar-test.jpg"; BAD = RAW_DIR / "avatar-invalid.png"

checks = []; shots = []; page_errors = []; console_errors = []
def check(name, ok, detail=None):
    ok = bool(ok); checks.append({"check": name, "ok": ok, "detail": None if ok else detail})
    if not ok: print(f"FAIL {name}: {str(detail)[:600]}", flush=True)
    return ok

def init_script():
    return (
        "try { sessionStorage.setItem('adminbot.initData', " + json.dumps(OWNER_INIT) + "); "
        "sessionStorage.setItem('initParams', JSON.stringify({tgWebAppData: " + json.dumps(OWNER_INIT) + "})); "
        "window.Telegram = { WebApp: { initData: " + json.dumps(OWNER_INIT) + ", "
        "initDataUnsafe: {user: {id: " + str(OWNER_ID) + "}}, "
        "ready(){}, expand(){}, close(){}, onEvent(){}, offEvent(){}, setHeaderColor(){}, "
        "setBackgroundColor(){}, enableClosingConfirmation(){}, disableVerticalSwipes(){}, "
        "isVersionAtLeast(){return true;}, themeParams:{}, colorScheme:'dark', "
        "viewportHeight: innerHeight, viewportStableHeight: innerHeight, "
        "BackButton:{show(){},hide(){},onClick(){},offClick(){}}, "
        "HapticFeedback:{impactOccurred(){},notificationOccurred(){},selectionChanged(){}} } }; "
        "localStorage.setItem('adminbot.active_chat_id', " + json.dumps(str(CHAT_A)) + "); } catch (e) {}"
    )

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path="/usr/bin/chromium", headless=True, args=["--no-sandbox"])
    try:
        for width, height in ((1440, 900), (390, 844)):
            vp = f"{width}x{height}"
            ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1,
                                      timezone_id="Asia/Yekaterinburg", is_mobile=width < 500, has_touch=width < 500)
            ctx.add_init_script(init_script())
            page = ctx.new_page(); pe = []; ce = []
            page.on("pageerror", lambda e: pe.append(str(e)[:500]))
            page.on("console", lambda m: ce.append(m.text[:500]) if m.type == "error" else None)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                page.wait_for_selector("[data-shop-products]", timeout=30000)
                page.wait_for_selector("[data-shop-intro]", timeout=30000)
                page.wait_for_timeout(400)
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector('[data-shop-admin-product="avatar"]', timeout=20000)
                page.locator('[data-shop-admin-product="avatar"] button', has_text="Настроить").click()
                page.wait_for_selector("[data-shop-admin-editor]", timeout=15000)
                page.locator("#shop-avatar-upload").set_input_files(str(JPEG))
                page.wait_for_function("""() => {
                  const e = document.querySelector('[data-shop-admin-editor]');
                  return !!(e && (e.innerText || '').includes('Изображение загружено: avatar-test.jpg'));
                }""", timeout=20000)
                page.wait_for_timeout(250)
                ed_text = page.locator("[data-shop-admin-editor]").text_content() or ""
                mime = page.evaluate("() => (window.__adminbotVm.shopTargets && window.__adminbotVm.shopTargets.avatar && window.__adminbotVm.shopTargets.avatar.avatar_mime) || ''")
                check(f"supp.{vp}.jpeg_upload_loaded_human",
                      "Изображение загружено: avatar-test.jpg" in ed_text
                      and "Изображение аватара" in ed_text
                      and "avat_" not in ed_text and "asset_id" not in ed_text
                      and "Передайте asset_id" not in ed_text and "Изображение для проверки" not in ed_text,
                      {"text": ed_text[:700], "mime": mime})
                check(f"supp.{vp}.jpeg_mime_recognized", mime == "image/jpeg", mime)
                shot = PNG_DIR / f"pw-owner-avatar-upload-jpeg-{vp}.png"; page.screenshot(path=str(shot), full_page=True); shots.append(str(shot.relative_to(EVIDENCE)))
                page.locator("#shop-avatar-upload").set_input_files(str(BAD))
                page.wait_for_selector("[data-shop-avatar-error]", timeout=20000)
                page.wait_for_timeout(250)
                err = page.locator("[data-shop-avatar-error]").text_content() or ""
                ed_err = page.locator("[data-shop-admin-editor]").text_content() or ""
                check(f"supp.{vp}.upload_error_human_visible",
                      ("Нужен JPEG или PNG." in err or "Недопустимое изображение." in err)
                      and "Изображение загружено:" not in ed_err
                      and "avat_" not in ed_err and "asset_id" not in ed_err
                      and "Передайте asset_id" not in ed_err and "Изображение для проверки" not in ed_err,
                      {"error": err[:400], "editor": ed_err[:700]})
                check(f"supp.{vp}.upload_error_clears_success_status",
                      not page.evaluate("() => !!(window.__adminbotVm.shopAdminAvatarUpload)"),
                      page.evaluate("() => window.__adminbotVm.shopAdminAvatarUpload"))
                shot2 = PNG_DIR / f"pw-owner-avatar-upload-error-{vp}.png"; page.screenshot(path=str(shot2), full_page=True); shots.append(str(shot2.relative_to(EVIDENCE)))
                check(f"supp.{vp}.no_page_errors", not pe, pe[:5])
                check(f"supp.{vp}.no_console_errors", not [c for c in ce if "Failed to load resource" not in c], ce[:5])
            finally:
                page_errors.extend(pe); console_errors.extend([c for c in ce if "Failed to load resource" not in c])
                ctx.close()
    finally:
        browser.close()

res = {"driver": "playwright-chromium supplemental", "base": BASE, "candidate": META.get("product_candidate"),
       "candidate_tree": META.get("product_candidate_tree"), "checks": checks,
       "passed": sum(1 for c in checks if c["ok"]), "failed": sum(1 for c in checks if not c["ok"]),
       "screenshots": shots, "page_errors": page_errors, "console_errors": console_errors}
(JSON_DIR / "playwright_supplemental_checks.json").write_text(json.dumps(res, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
lines=[f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}" + ("" if c["ok"] else f" :: {json.dumps(c['detail'], ensure_ascii=False)[:400]}") for c in checks]
lines.append(f"TOTAL={len(checks)} PASS={res['passed']} FAIL={res['failed']}")
(CHECKS_DIR / "playwright-supplemental.txt").write_text("\n".join(lines)+"\n", encoding="utf-8")
print(lines[-1])
raise SystemExit(0 if res["failed"] == 0 else 1)
