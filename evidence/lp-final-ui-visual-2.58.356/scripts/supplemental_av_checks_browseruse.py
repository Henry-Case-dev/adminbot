# Independent MCP Browser Use supplemental checks: JPEG upload success + error state.
import json, time
from pathlib import Path

BASE = "http://127.0.0.1:48062"
META_PATH = "/tmp/opencode/lp-final-ui-visual-2.58.356/bu/meta.json"
OUT = Path("/scratch/worktrees/b09e23f3a1543f6e/LP-FINAL-UI-VISUAL-356/evidence/lp-final-ui-visual-2.58.356")
PNG = OUT / "png"; JSON_DIR = OUT / "json"; RAW = OUT / "raw"; CHECKS_DIR = OUT / "checks"
for p in (PNG, JSON_DIR, RAW, CHECKS_DIR): p.mkdir(parents=True, exist_ok=True)
JPEG = RAW / "avatar-test.jpg"; BAD = RAW / "avatar-invalid.png"

def bu_supp():
    meta = json.load(open(META_PATH, encoding="utf-8"))
    owner = meta["init_data_owner"]; OWNER_ID = int(meta["owner_id"])
    CHAT_A = int(meta["chats"][0]["chat_id"])
    checks = []; shots = []; page_errors = []; console_errors = []

    def check(name, cond, detail=None):
        ok = bool(cond); checks.append({"check": name, "ok": ok, "detail": None if ok else detail})
        if not ok: print("BU-SUPP-FAIL", name, str(detail)[:500], flush=True)
        return ok

    def wait_js(expr, timeout=15.0):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if js(expr): return True
            except Exception: pass
            time.sleep(0.18)
        return False

    def set_size(width, height):
        cdp("Emulation.setDeviceMetricsOverride", width=int(width), height=int(height), deviceScaleFactor=1, mobile=bool(width < 500))
        time.sleep(0.25)

    def go(url):
        goto_url(url)
        try: wait_for_load(timeout=18.0)
        except Exception: pass
        time.sleep(0.65)

    def shot(name):
        path = PNG / f"bu-{name}.png"; capture_screenshot(str(path), full=True); shots.append(path.name); return str(path)

    def set_storage_src(chat_id, uid):
        return """
          sessionStorage.setItem('adminbot.initData', %s);
          sessionStorage.setItem('initParams', JSON.stringify({tgWebAppData: %s}));
          window.Telegram = { WebApp: { initData: %s,
            initDataUnsafe: {user: {id: %d}}, ready(){}, expand(){}, close(){},
            onEvent(){}, offEvent(){}, setHeaderColor(){}, setBackgroundColor(){},
            enableClosingConfirmation(){}, disableVerticalSwipes(){},
            isVersionAtLeast(){return true;}, themeParams:{}, colorScheme:'dark',
            viewportHeight: innerHeight, viewportStableHeight: innerHeight,
            BackButton:{show(){},hide(){},onClick(){},offClick(){}},
            HapticFeedback:{impactOccurred(){},notificationOccurred(){},selectionChanged(){}} } };
          localStorage.setItem('adminbot.active_chat_id', %s);
          window.__buErrors = []; window.__buConsoleErrors = [];
        """ % (json.dumps(owner), json.dumps(owner), json.dumps(owner), int(uid), json.dumps(str(chat_id)))

    def set_storage(chat_id, uid):
        go(BASE + "/__stand__/blank")
        js("(() => { try { %s return true; } catch (e) { return false; } })()" % set_storage_src(chat_id, uid))

    def latest_errors():
        return (js("window.__buErrors || []") or [], js("window.__buConsoleErrors || []") or [])

    try:
        cdp("Page.addScriptToEvaluateOnNewDocument", source=r"""
window.__buErrors = [];
window.__buConsoleErrors = [];
window.addEventListener('error', function(e){ try { window.__buErrors.push(String((e && (e.message || e.error)) || e)); } catch (_e) {} });
window.addEventListener('unhandledrejection', function(e){ try { window.__buErrors.push('rejection:' + String(e && e.reason)); } catch (_e) {} });
(function(){ var orig = console.error; console.error = function(){
  try { window.__buConsoleErrors.push(Array.prototype.map.call(arguments, function(x){ return typeof x === 'string' ? x : String(x); }).join(' ')); } catch (_e) {}
  return orig.apply(console, arguments);
}; })();
""")
    except Exception as exc:
        print("capture inject note", exc)

    new_tab("about:blank")
    try: wait_for_load()
    except Exception: pass
    try: cdp("Page.bringToFront")
    except Exception: pass
    for width, height in ((1440, 900), (390, 844)):
        vp = f"{width}x{height}"
        set_size(width, height); set_storage(CHAT_A, OWNER_ID)
        go(BASE + "/web/#/shop")
        check(f"bu.supp.{vp}.shop_ready", wait_js("!!document.querySelector('[data-shop-products]') && !!document.querySelector('[data-shop-intro]')", 20))
        js("(() => { const e=document.querySelector('[data-shop-admin-open]'); if(e) e.click(); return !!e; })()")
        check(f"bu.supp.{vp}.admin_opened", wait_js("!!document.querySelector('[data-shop-admin]')", 18))
        wait_js("!!document.querySelector('[data-shop-admin-product=\"avatar\"]')", 15)
        js("(() => { const row=document.querySelector('[data-shop-admin-product=\"avatar\"]'); if(!row) return false; const b=[...row.querySelectorAll('button')].find(x=>x.innerText.includes('Настроить')); if(b) b.click(); return !!b; })()")
        check(f"bu.supp.{vp}.editor_opened", wait_js("!!document.querySelector('[data-shop-admin-editor]')", 12))
        try: cdp("Page.bringToFront")
        except Exception: pass
        try: upload_file("#shop-avatar-upload", str(JPEG))
        except Exception as exc: print("upload jpeg note", type(exc).__name__, str(exc)[:300])
        check(f"bu.supp.{vp}.jpeg_uploaded_state",
              wait_js("(() => { const e=document.querySelector('[data-shop-admin-editor]'); return !!(e && (e.textContent||'').includes('Изображение загружено: avatar-test.jpg')); })()", 20))
        ed_text = js("(document.querySelector('[data-shop-admin-editor]')||{}).textContent || ''") or ""
        mime = js("(window.__adminbotVm && window.__adminbotVm.shopTargets && window.__adminbotVm.shopTargets.avatar && window.__adminbotVm.shopTargets.avatar.avatar_mime) || ''") or ""
        check(f"bu.supp.{vp}.jpeg_loaded_human_no_ids",
              "Изображение загружено: avatar-test.jpg" in ed_text and "Изображение аватара" in ed_text
              and "avat_" not in ed_text and "asset_id" not in ed_text
              and "Передайте asset_id" not in ed_text and "Изображение для проверки" not in ed_text,
              {"text": ed_text[:700], "mime": mime})
        check(f"bu.supp.{vp}.jpeg_mime_recognized", mime == "image/jpeg", mime)
        shot(f"owner-avatar-upload-jpeg-{vp}")
        try: upload_file("#shop-avatar-upload", str(BAD))
        except Exception as exc: print("upload bad note", type(exc).__name__, str(exc)[:300])
        check(f"bu.supp.{vp}.upload_error_visible",
              wait_js("!!(document.querySelector('[data-shop-avatar-error]') && (document.querySelector('[data-shop-avatar-error]').textContent||'').trim())", 20))
        time.sleep(0.25)
        err = js("((document.querySelector('[data-shop-avatar-error]')||{}).textContent || '').trim()") or ""
        ed_err = js("(document.querySelector('[data-shop-admin-editor]')||{}).textContent || ''") or ""
        check(f"bu.supp.{vp}.upload_error_human_no_ids",
              ("Нужен JPEG или PNG." in err or "Недопустимое изображение." in err)
              and "Изображение загружено:" not in ed_err
              and "avat_" not in ed_err and "asset_id" not in ed_err
              and "Передайте asset_id" not in ed_err and "Изображение для проверки" not in ed_err,
              {"error": err[:400], "editor": ed_err[:700]})
        check(f"bu.supp.{vp}.upload_error_clears_success_status",
              not js("!!window.__adminbotVm.shopAdminAvatarUpload"), js("window.__adminbotVm.shopAdminAvatarUpload"))
        shot(f"owner-avatar-upload-error-{vp}")
        pe, ce = latest_errors()
        check(f"bu.supp.{vp}.no_page_errors", not pe, pe[:4])
        check(f"bu.supp.{vp}.no_console_errors", not [c for c in ce if "Failed to load resource" not in c], ce[:4])
        page_errors += pe; console_errors += [c for c in ce if "Failed to load resource" not in c]

    result = {"driver": "MCP Browser Use supplemental (own Chromium)", "base": BASE,
              "candidate": meta.get("product_candidate"), "candidate_tree": meta.get("product_candidate_tree"),
              "checks": checks, "passed": sum(1 for c in checks if c["ok"]),
              "failed": sum(1 for c in checks if not c["ok"]), "screenshots": shots,
              "page_errors": page_errors, "console_errors": console_errors}
    (JSON_DIR / "browseruse_supplemental_checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    lines=[f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}" + ("" if c["ok"] else f" :: {json.dumps(c['detail'], ensure_ascii=False)[:400]}") for c in checks]
    lines.append(f"TOTAL={len(checks)} PASS={result['passed']} FAIL={result['failed']}")
    (CHECKS_DIR / "browseruse-supplemental.txt").write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(lines[-1])

bu_supp()
