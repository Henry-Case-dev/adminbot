# Independent MCP Browser Use (browser_exec, own Chromium, NOT Playwright)
# rendered checks for LP-FINAL-UI-VISUAL-356-01.
# Executed inside browser_exec; helpers new_tab/goto_url/js/cdp/
# capture_screenshot/wait_for_load/list_tabs/upload_file are provided.
import base64
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:48062"
META_PATH = "/tmp/opencode/lp-final-ui-visual-2.58.356/bu/meta.json"
OUT = Path("/scratch/worktrees/b09e23f3a1543f6e/LP-FINAL-UI-VISUAL-356/evidence/lp-final-ui-visual-2.58.356")
PNG = OUT / "png"
JSON_DIR = OUT / "json"
RAW = OUT / "raw"
CHECKS_DIR = OUT / "checks"
for p in (PNG, JSON_DIR, RAW, CHECKS_DIR):
    p.mkdir(parents=True, exist_ok=True)
AVATAR_PNG = RAW / "avatar-test.png"
AVATAR_PNG.write_bytes(base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="))
KEY = "prompts.checkup_system_prompt"


def bu_main():
    checks = []
    shots = []
    page_errors = []
    console_errors = []
    observations = {}
    meta = json.load(open(META_PATH, encoding="utf-8"))
    owner = meta["init_data_owner"]
    buyer = meta["init_data_buyer"]
    chats = meta["chats"]
    CHAT_A = int(chats[0]["chat_id"])
    CHAT_LONG = int(next(c for c in chats
                         if str(c["title"]).startswith("Очень длинное название"))["chat_id"])
    TITLE_LONG = next(str(c["title"]) for c in chats
                      if str(c["title"]).startswith("Очень длинное название"))

    def check(name, cond, detail=None):
        ok = bool(cond)
        checks.append({"check": name, "ok": ok,
                       "detail": None if ok else detail})
        if not ok:
            print("BU-FAIL", name, str(detail)[:500], flush=True)
        return ok

    def api(method, path, *, init=owner, chat_id=None, body=None):
        url = BASE + path
        headers = {"X-Telegram-Init-Data": init}
        if chat_id is not None:
            headers["X-Chat-Id"] = str(chat_id)
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method,
                                     headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw)
            except Exception:
                return exc.code, {"raw": raw.decode("utf-8", "replace")[:300]}

    def wait_js(expr, timeout=15.0):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if js(expr):
                    return True
            except Exception:
                pass
            time.sleep(0.18)
        return False

    def set_size(width, height):
        cdp("Emulation.setDeviceMetricsOverride", width=int(width),
            height=int(height), deviceScaleFactor=1, mobile=bool(width < 500))
        time.sleep(0.25)

    def go(url):
        goto_url(url)
        try:
            wait_for_load(timeout=18.0)
        except Exception:
            pass
        time.sleep(0.65)

    def shot(name, full=False):
        path = PNG / f"bu-{name}.png"
        capture_screenshot(str(path), full=bool(full))
        shots.append(path.name)
        return str(path)

    def set_storage_src(init, chat_id, uid):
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
            HapticFeedback:{impactOccurred(){},notificationOccurred(){},
              selectionChanged(){}} } };
          %s
          window.__buErrors = [];
          window.__buConsoleErrors = [];
        """ % (
            json.dumps(init), json.dumps(init), json.dumps(init), int(uid),
            ("localStorage.setItem('adminbot.active_chat_id', %s);"
             % json.dumps(str(chat_id))) if chat_id is not None
            else "localStorage.removeItem('adminbot.active_chat_id');")

    def set_storage(init, chat_id, uid):
        go(BASE + "/__stand__/blank")
        js("(() => { try { %s return true; } catch (e) { return false; } })()"
           % set_storage_src(init, chat_id, uid))

    def wait_member_app():
        return wait_js("!!(window.__adminbotVm && window.__adminbotVm.me "
                       "&& window.__adminbotVm.accessChats "
                       "&& window.__adminbotVm.accessChats.length > 0)", 20)

    def wait_owner_app():
        return wait_js("!!(window.__adminbotVm && window.__adminbotVm.me "
                       "&& window.__adminbotVm.modules "
                       "&& window.__adminbotVm.modules.length > 0)", 20)

    def wait_shop():
        return wait_js("!!document.querySelector('[data-shop-products]') "
                       "&& !!document.querySelector('[data-shop-intro]')", 18)

    def open_prompt():
        js("""(() => {
          const key = %s; const vm = window.__adminbotVm;
          let found = null;
          for (const m of (vm.modules || [])) {
            const items = vm.workspacePromptItems(m) || [];
            const it = items.find((x) => x.key === key) || items.find((x) => x.stage === key);
            if (it) { found = {m, it}; break; }
          }
          if (!found) return false;
          const slug = vm.routeSlugOf(found.m);
          vm.navigateTo('#/ai/prompts/' + slug
            + (found.it.stage ? '/' + found.it.stage : '')
            + '/' + encodeURIComponent(found.it.key));
          return true;
        })()""" % json.dumps(KEY))
        return wait_js("!!document.querySelector('[data-prompt-editor] [data-pv-key]') "
                       "&& !!(document.querySelector('[data-pv-state]')||{}).textContent "
                       "&& !document.querySelector('[data-pv-state]').textContent.includes('Проверяем состояние')", 20)

    def latest_errors():
        e = js("window.__buErrors || []") or []
        c = js("window.__buConsoleErrors || []") or []
        return e, c

    def seed_memory_fixture():
        now = int(time.time())
        st, out = api("POST", "/__stand__/memory_fixture", body={
            "log": [
                {"chat_id": CHAT_LONG, "run_at": now - 60, "kind": "skipped",
                 "cluster_id": None, "tokens": 0, "status": "budget_skip"},
                {"chat_id": CHAT_A, "run_at": now - 120, "kind": "skipped",
                 "cluster_id": 7, "tokens": 0, "status": "budget_skip"},
                {"chat_id": CHAT_A, "run_at": now - 180, "kind": "skipped",
                 "cluster_id": None, "tokens": 0, "status": "gate_disabled"},
                {"chat_id": CHAT_A, "run_at": now - 240, "kind": "run",
                 "cluster_id": None, "tokens": 0, "status": "ok"},
                {"chat_id": CHAT_A, "run_at": now - 300, "kind": "deep_skip",
                 "cluster_id": None, "tokens": 0, "status": "budget_skip"},
            ],
            "nostalgia": [
                {"chat_id": CHAT_A, "ts": now - 60, "kind": "golden",
                 "status": "sent", "meta": {"reason": "sent", "mode": "golden"}},
                {"chat_id": CHAT_A, "ts": now - 120, "kind": "year_back",
                 "status": "skipped", "meta": {"reason": "unchanged",
                                                "mode": "year_back"}},
                {"chat_id": CHAT_LONG, "ts": now - 180, "kind": "none",
                 "status": "budget_skip", "meta": {"reason": "gate_nostalgia"}},
            ],
        })
        return st, out

    # Install request/console capture for all subsequent documents in this tab.
    try:
        cdp("Page.addScriptToEvaluateOnNewDocument", source=r"""
window.__buFetch = [];
window.__buErrors = [];
window.__buConsoleErrors = [];
(function(){
  var orig = window.fetch;
  if (orig) {
    window.fetch = function(input) {
      try { window.__buFetch.push(String((input && input.url) || input)); } catch (_e) {}
      return orig.apply(this, arguments);
    };
  }
})();
window.addEventListener('error', function(e){
  try { window.__buErrors.push(String((e && (e.message || e.error)) || e)); } catch (_e) {}
});
window.addEventListener('unhandledrejection', function(e){
  try { window.__buErrors.push('rejection:' + String(e && e.reason)); } catch (_e) {}
});
(function(){
  var orig = console.error;
  console.error = function(){
    try {
      window.__buConsoleErrors.push(
        Array.prototype.map.call(arguments, function(x){
          return typeof x === 'string' ? x : String(x);
        }).join(' '));
    } catch (_e) {}
    return orig.apply(console, arguments);
  };
})();
""")
    except Exception as exc:
        print("capture inject note", exc)

    hst, health = api("GET", "/__stand__/health")
    check("bu.identity.health_200", hst == 200, health)
    check("bu.identity.candidate_exact",
          health.get("candidate") == meta.get("product_candidate"),
          {"health": health.get("candidate"), "meta": meta.get("product_candidate")})
    check("bu.identity.version_2_58_356", health.get("version") == "2.58.356",
          health.get("version"))
    seed_memory_fixture()

    try:
        tabs = list_tabs(include_chrome=False)
        for tab in tabs:
            url = str(tab.get("url") or "")
            if BASE in url or "file://" + str(OUT) in url:
                try:
                    close_tab(tab.get("targetId") or tab.get("target_id") or tab)
                except Exception:
                    try:
                        close_tab()
                    except Exception:
                        pass
    except Exception as exc:
        print("tab cleanup note:", exc)
    new_tab("about:blank")
    try:
        wait_for_load()
    except Exception:
        pass

    # ── 1. Ordinary member boot ──────────────────────────────────────────
    for width, height in ((1280, 900), (390, 844)):
        vp = f"{width}x{height}"
        set_size(width, height)
        set_storage(buyer, CHAT_A, 7001)
        go(BASE + "/web/#/")
        ok = wait_member_app()
        time.sleep(0.9)
        check(f"bu.member.{vp}.boot_ready", ok)
        fetch = js("window.__buFetch || []") or []
        paths = [str(u).replace(BASE, "").split("?")[0] for u in fetch]
        check(f"bu.member.{vp}.no_admin_config_requests",
              "/api/config/keys/status" not in paths
              and "/api/config" not in paths, paths)
        admin_only = ["/api/analytics/viz/activity", "/api/oversight/dossier_feed",
                      "/api/vision/state", "/api/factcheck/temporal/runs",
                      "/api/persona/self-model"]
        check(f"bu.member.{vp}.no_admin_only_status_requests",
              not any(p.startswith(a) for p in paths for a in admin_only),
              paths)
        toasts = js("(window.__adminbotVm.toasts || []).map(t => ({text:t.text, kind:t.kind}))") or []
        body = js("document.body.innerText") or ""
        check(f"bu.member.{vp}.no_false_access_toast",
              not any("Доступ запрещ" in str(t.get("text") or "")
                      or "Нет доступа" in str(t.get("text") or "")
                      for t in toasts)
              and "Доступ запрещён" not in body,
              {"toasts": toasts, "body": body[:400]})
        pe, ce = latest_errors()
        check(f"bu.member.{vp}.no_page_errors", not pe, pe[:4])
        check(f"bu.member.{vp}.is_not_admin",
              js("window.__adminbotVm.isGlobalAdmin === false"))
        shot(f"member-boot-{vp}", full=True)
        js("window.__adminbotVm.navigateTo('#/shop')")
        check(f"bu.member.{vp}.storefront_loaded", wait_shop())
        check(f"bu.member.{vp}.storefront_no_admin",
              js("document.querySelectorAll('[data-shop-product]').length >= 4 "
                 "&& document.querySelectorAll('[data-shop-admin]').length === 0"))
        shop_text = js("document.body.innerText") or ""
        check(f"bu.member.{vp}.storefront_canonical_star",
              "★" in shop_text and "⭐" not in shop_text, shop_text[:500])
        js("(() => { const e=document.querySelector('[data-shop-product=\"moderation\"]'); if(e) e.click(); return !!e; })()")
        check(f"bu.member.{vp}.checkout_opened",
              wait_js("!!document.querySelector('[data-shop-checkout]')", 10))
        time.sleep(0.3)
        modal = js("(document.querySelector('[data-shop-checkout]')||{}).innerText || ''") or ""
        check(f"bu.member.{vp}.checkout_paid_footer_kept",
              "Telegram Stars" in modal
              and "закрытие окна оплаты не считается покупкой" in modal
              and "★" in modal and "⭐" not in modal, modal[:600])
        js("(() => { const e=document.querySelector('[data-shop-checkout] .shop-modal__body'); if(e) e.scrollTop=e.scrollHeight; return true; })()")
        time.sleep(0.15)
        shot(f"member-checkout-{vp}", full=True)
        page_errors += pe
        console_errors += [c for c in ce if "Failed to load resource" not in c]

    # ── 2. Owner web price surfaces + avatar admin upload flow ───────────
    for width, height in ((1440, 900), (390, 844)):
        vp = f"{width}x{height}"
        set_size(width, height)
        set_storage(owner, CHAT_A, 700000001)
        go(BASE + "/web/#/shop")
        ok = wait_shop()
        check(f"bu.owner.{vp}.storefront_loaded", ok)
        shop_text = js("document.body.innerText") or ""
        prices = js("[...document.querySelectorAll('[data-shop-product] .shop-card__price')].map(e => (e.innerText||'').trim())") or []
        check(f"bu.owner.{vp}.storefront_canonical_star",
              "★" in shop_text and "⭐" not in shop_text
              and any("★" in p for p in prices), {"prices": prices})
        js("(() => { const e=document.querySelector('[data-shop-product=\"moderation\"]'); if(e) e.click(); return !!e; })()")
        check(f"bu.owner.{vp}.checkout_opened",
              wait_js("!!document.querySelector('[data-shop-checkout]')", 10))
        time.sleep(0.25)
        modal = js("(document.querySelector('[data-shop-checkout]')||{}).innerText || ''") or ""
        check(f"bu.owner.{vp}.checkout_canonical_and_human_footer",
              "★" in modal and "⭐" not in modal
              and "После запуска результат и статус появятся в разделе «Покупки»." in modal
              and "ответа сервера" not in modal, modal[:700])
        shot(f"owner-checkout-{vp}", full=True)
        js("(() => { const e=document.querySelector('[data-shop-checkout] .shop-modal__close'); if(e) e.click(); return !!e; })()")
        wait_js("!document.querySelector('[data-shop-checkout]')", 8)
        js("(() => { const e=document.querySelector('[data-shop-admin-open]'); if(e) e.click(); return !!e; })()")
        check(f"bu.owner.{vp}.admin_opened",
              wait_js("!!document.querySelector('[data-shop-admin]')", 18))
        wait_js("!!document.querySelector('[data-shop-admin-product=\"avatar\"]')", 15)
        js("(() => { const row=document.querySelector('[data-shop-admin-product=\"avatar\"]'); if(!row) return false; const b=[...row.querySelectorAll('button')].find(x=>x.innerText.includes('Настроить')); if(b) b.click(); return !!b; })()")
        check(f"bu.owner.{vp}.editor_opened",
              wait_js("!!document.querySelector('[data-shop-admin-editor]')", 12))
        ed_text = js("(document.querySelector('[data-shop-admin-editor]')||{}).textContent || ''") or ""
        check(f"bu.owner.{vp}.avatar_label_human",
              "Изображение аватара" in ed_text
              and "Изображение для проверки" not in ed_text, ed_text[:500])
        try:
            upload_file("#shop-avatar-upload", str(AVATAR_PNG))
        except Exception as exc:
            print("upload note", type(exc).__name__, str(exc)[:300])
        check(f"bu.owner.{vp}.avatar_uploaded_state",
              wait_js("(() => { const e=document.querySelector('[data-shop-admin-editor]'); "
                      "return !!(e && (e.textContent||'').includes("
                      "'Изображение загружено: avatar-test.png')); })()", 20))
        ed_text = js("(document.querySelector('[data-shop-admin-editor]')||{}).textContent || ''") or ""
        check(f"bu.owner.{vp}.avatar_saved_state_human_no_ids",
              "Изображение загружено: avatar-test.png" in ed_text
              and "avat_" not in ed_text and "asset_id" not in ed_text, ed_text[:700])
        js("(() => { const e=document.querySelector('#shop-avatar-upload'); if(e) e.scrollIntoView({block:'center'}); return true; })()")
        time.sleep(0.15)
        shot(f"owner-avatar-upload-{vp}", full=True)
        js("(() => { const e=document.querySelector('[data-shop-admin-editor] .shop-modal__close'); if(e) e.click(); return !!e; })()")
        time.sleep(0.25)
        js("(() => { const e=document.querySelector('[data-shop-admin-leave-discard]'); if(e) e.click(); return true; })()")
        wait_js("!document.querySelector('[data-shop-admin-editor]')", 8)
        js("(() => { const row=document.querySelector('[data-shop-admin-product=\"avatar\"]'); "
           "if(!row) return false; const b=row.querySelector('[data-shop-admin-test]'); "
           "if(b) b.click(); return !!b; })()")
        check(f"bu.owner.{vp}.avatar_checkout_opened",
              wait_js("!!document.querySelector('[data-shop-checkout]')", 10))
        time.sleep(0.25)
        av_modal = js("(document.querySelector('[data-shop-checkout]')||{}).innerText || ''") or ""
        check(f"bu.owner.{vp}.avatar_checkout_flow_human",
              "avatar-test.png" in av_modal
              and "После запуска результат и статус появятся в разделе «Покупки»." in av_modal
              and "ответа сервера" not in av_modal and "⭐" not in av_modal,
              av_modal[:700])
        check(f"bu.owner.{vp}.avatar_preview_present",
              js("document.querySelectorAll('[data-shop-avatar-preview]').length === 1"))
        js("(() => { const e=document.querySelector('[data-shop-checkout] .shop-modal__body'); if(e) e.scrollTop=e.scrollHeight; return true; })()")
        time.sleep(0.15)
        shot(f"owner-avatar-checkout-{vp}", full=True)
        pe, ce = latest_errors()
        check(f"bu.owner.{vp}.no_page_errors", not pe, pe[:4])
        page_errors += pe

    # ── 3. History panel header with long chat title ─────────────────────
    for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 640)):
        vp = f"{width}x{height}"
        set_size(width, height)
        set_storage(owner, CHAT_LONG, 700000001)
        go(BASE + "/web/#/")
        check(f"bu.history.{vp}.app_ready", wait_owner_app())
        check(f"bu.history.{vp}.prompt_open", open_prompt())
        js("(() => { const e=document.querySelector('[data-prompt-history-toggle]'); if(e) e.click(); return !!e; })()")
        check(f"bu.history.{vp}.panel_open",
              wait_js("!!document.querySelector('[data-pv-panel]')", 15))
        time.sleep(0.35)
        hm = js("""(() => {
          const p=document.querySelector('[data-pv-panel]');
          const h=p.querySelector('.pv-panel__head');
          const t=p.querySelector('.pv-panel__title');
          const s=p.querySelector('[data-pv-panel-scope]');
          const c=p.querySelector('[data-pv-panel-close]');
          const r=(e)=>{if(!e)return null;const x=e.getBoundingClientRect();return {l:x.left,r:x.right,t:x.top,b:x.bottom,w:x.width,h:x.height};};
          return {vw:innerWidth,vh:innerHeight,panel:r(p),head:r(h),title:r(t),scope:r(s),close:r(c),
            scopeText:s?s.textContent.trim():'', closeText:c?c.textContent.trim():'',
            closeVisible:!!(c&&c.checkVisibility&&c.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})),
            titleH:t?t.getBoundingClientRect().height:0,
            overflow:document.documentElement.scrollWidth-innerWidth};
        })()""") or {}
        p = hm.get("panel") or {}
        c = hm.get("close") or {}
        check(f"bu.history.{vp}.panel_in_viewport",
              bool(p) and p["l"] >= -1 and p["r"] <= width + 1
              and p["t"] >= -1 and p["b"] <= height + 1, p)
        check(f"bu.history.{vp}.close_visible",
              bool(c) and hm.get("closeVisible")
              and "Закрыть" in str(hm.get("closeText"))
              and c["w"] >= 36 and c["h"] >= 30
              and c["l"] >= p.get("l", 0) - 1 and c["r"] <= p.get("r", width) + 1,
              {"close": c, "panel": p, "visible": hm.get("closeVisible")})
        check(f"bu.history.{vp}.long_chat_title_scope",
              "Очень длинное название" in str(hm.get("scopeText")),
              hm.get("scopeText"))
        check(f"bu.history.{vp}.no_overflow_and_title_constrained",
              hm.get("overflow", 99) <= 1 and hm.get("titleH", 99) <= 64,
              {"overflow": hm.get("overflow"), "titleH": hm.get("titleH")})
        shot(f"history-long-title-{vp}", full=True)
        js("(() => { const e=document.querySelector('[data-pv-panel-close]'); if(e) e.click(); return !!e; })()")
        check(f"bu.history.{vp}.close_click_closes",
              wait_js("!document.querySelector('[data-pv-panel]')", 8))
        pe, ce = latest_errors()
        check(f"bu.history.{vp}.no_page_errors", not pe, pe[:4])

    # ── 4. Sleep history 320x640 + humanized workspace overviews ─────────
    cdp("Emulation.setDeviceMetricsOverride", width=320, height=640,
        deviceScaleFactor=1, mobile=True)
    set_size(320, 640)
    set_storage(owner, CHAT_A, 700000001)
    go(BASE + "/web/#/modules/sleep/history")
    check("bu.sleep.320x640.filter_loaded",
          wait_js("!!document.querySelector('#module-history-filter')", 18))
    time.sleep(0.35)
    hs = js("""(() => {
      const rows=[...document.querySelectorAll('[data-module-history-row], .module-history__row')].map(r=>({
        text:(r.innerText||'').replace(/\\s+/g,' ').trim(), code:r.getAttribute('data-history-status')||''}));
      const f=document.querySelector('#module-history-filter');
      const fw=document.querySelector('.module-history__filter');
      const card=document.querySelector('.module-history');
      const rr=(e)=>{if(!e)return null;const x=e.getBoundingClientRect();return {l:x.left,r:x.right,t:x.top,b:x.bottom,w:x.width,h:x.height};};
      return {rows, options:f?[...f.options].map(o=>({value:o.value,text:o.textContent.trim()})):[],
        filter:rr(f), wrap:rr(fw), card:rr(card),
        overflow:document.documentElement.scrollWidth-innerWidth,
        body:document.body.innerText};
    })()""") or {}
    text = hs.get("body", "")
    check("bu.sleep.320x640.legacy_skip_label",
          "пропущено: сон был выключен (старая запись)" in text
          and any(r.get("code") == "legacy_gate_skip" for r in hs.get("rows", [])),
          [r.get("text") for r in hs.get("rows", [])])
    check("bu.sleep.320x640.real_budget_and_gate_labels",
          "пропущено: дневной лимит" in text
          and "сон выключен для этого чата" in text, text[:900])
    opts = hs.get("options", [])
    check("bu.sleep.320x640.filter_human_labels",
          any(o.get("value") == "ok" and o.get("text") == "успешно" for o in opts)
          and any(o.get("value") == "legacy_gate_skip"
                  and "сон был выключен" in o.get("text", "") for o in opts),
          opts)
    check("bu.sleep.320x640.chat_humanized",
          "чат: " + TITLE_LONG in text
          and str(CHAT_LONG) not in " ".join(r.get("text", "") for r in hs.get("rows", [])),
          [r.get("text") for r in hs.get("rows", [])])
    check("bu.sleep.320x640.no_overflow",
          hs.get("overflow", 99) <= 1
          and (hs.get("filter") or {}).get("l", -99) >= -1
          and (hs.get("filter") or {}).get("r", 9999) <= 321,
          {"overflow": hs.get("overflow"), "filter": hs.get("filter")})
    check("bu.sleep.320x640.filter_stacked",
          (hs.get("wrap") or {}).get("t", 0) <= (hs.get("filter") or {}).get("t", 0)
          and (hs.get("filter") or {}).get("w", 9999)
              <= (hs.get("card") or {}).get("w", 0) + 1,
          {"wrap": hs.get("wrap"), "filter": hs.get("filter"), "card": hs.get("card")})
    js("(() => { const e=document.querySelector('#module-history-filter'); if(e) e.scrollIntoView({block:'center'}); return true; })()")
    time.sleep(0.15)
    shot("sleep-history-320x640", full=True)
    js("(() => { const d=document.querySelector('[data-module-history-diagnostics]'); "
       "if(!d) return false; const s=d.querySelector('summary'); if(s) s.click(); return !!s; })()")
    time.sleep(0.25)
    raw_text = js("(document.querySelector('[data-module-history-diagnostics]')||{}).innerText || ''") or ""
    check("bu.sleep.320x640.raw_diagnostics",
          "kind: skipped" in raw_text
          and f"chat_id: {CHAT_LONG}" in raw_text
          and "status: budget_skip" in raw_text
          and "origin: legacy_gate_skip" in raw_text, raw_text[:800])

    set_size(1440, 900)
    set_storage(owner, CHAT_A, 700000001)
    go(BASE + "/web/#/modules/sleep")
    check("bu.overview.sleep.ready",
          wait_js("""(() => { const e=document.querySelector('[data-overview-history-now]');
            return !!(e && (e.innerText||'').includes(
              'пропущено: сон был выключен (старая запись)')); })()""", 20))
    dnow = js("(document.querySelector('[data-overview-history-now]')||{}).innerText || ''") or ""
    check("bu.overview.sleep.humanized_now",
          "пропуск" in dnow
          and "пропущено: сон был выключен (старая запись)" in dnow
          and "чат: " + TITLE_LONG in dnow
          and str(CHAT_LONG) not in dnow, dnow[:800])
    shot("sleep-overview-humanized", full=True)
    go(BASE + "/web/#/modules/nostalgia/overview")
    check("bu.overview.nostalgia.ready",
          wait_js("""(() => { const e=document.querySelector('[data-overview-history-now]');
            return !!(e && (e.innerText||'').includes('отправлено')); })()""", 20))
    nnow = js("(document.querySelector('[data-overview-history-now]')||{}).innerText || ''") or ""
    check("bu.overview.nostalgia.humanized_now",
          "золотое воспоминание" in nnow and "отправлено" in nnow
          and "sent" not in nnow and "golden" not in nnow
          and str(CHAT_A) not in nnow, nnow[:800])
    shot("nostalgia-overview-humanized", full=True)
    pe, ce = latest_errors()
    page_errors += pe
    console_errors += [c for c in ce if "Failed to load resource" not in c]
    check("bu.overview.no_page_errors", not pe, pe[:4])
    check("bu.overview.no_console_errors",
          not [c for c in ce if "Failed to load resource" not in c], ce[:4])

    # ── 5. Telegram simulator viewer (independent own Chromium) ──────────
    manifest = json.loads((JSON_DIR / "rendered_runs.json").read_text(encoding="utf-8"))
    for item in manifest.get("runs", []):
        html_path = (OUT / item["html"]).resolve()
        url = "file://" + str(html_path)
        for label, width, height in (("desktop1440", 1440, 900), ("mobile390", 390, 844)):
            set_size(width, height)
            go(url)
            vm = js("""(() => {
              const t=document.querySelector('#transcript');
              const clone=t?t.cloneNode(true):null;
              if(clone) clone.querySelectorAll('details.tech, details.msg-raw').forEach(e=>e.remove());
              const kbd=[...document.querySelectorAll('#transcript .kbd-btn')].map(el=>{
                const r=el.getBoundingClientRect();
                return {text:(el.innerText||'').trim(), l:r.left, r:r.right,
                  clipped: el.scrollWidth>el.clientWidth+1 || el.scrollHeight>el.clientHeight+1};
              });
              return {overflow:document.documentElement.scrollWidth-innerWidth,
                text:clone?clone.innerText:'',
                kbd,
                badge:(document.querySelector('.badge.sim')||{}).innerText||'',
                banner:(document.querySelector('.sim-banner')||{}).innerText||'',
                verdict:(document.querySelector('#verdict-badge')||{}).innerText||'',
                count:document.querySelectorAll('#transcript .item').length,
                buErrors:window.__buErrors||[], buConsoleErrors:window.__buConsoleErrors||[]};
            })()""") or {}
            prefix = f"bu.viewer.{label}"
            check(prefix + ".no_overflow", vm.get("overflow", 99) <= 1, vm.get("overflow"))
            check(prefix + ".simulation_badge",
                  "не реальный Telegram" in str(vm.get("badge"))
                  and "виртуальный чат" in str(vm.get("banner")))
            check(prefix + ".verdict_pass",
                  "PASS" in str(vm.get("verdict")) or "Пройдено" in str(vm.get("verdict")),
                  vm.get("verdict"))
            check(prefix + ".messages_rendered", vm.get("count", 0) >= 5, vm.get("count"))
            text = str(vm.get("text") or "")
            check(prefix + ".canonical_star",
                  "★" in text and "⭐" not in text,
                  {"has_star": "★" in text, "has_legacy": "⭐" in text})
            kbd = vm.get("kbd") or []
            check(prefix + ".buttons_canonical_star",
                  any("★" in b.get("text", "") for b in kbd)
                  and all("⭐" not in b.get("text", "") for b in kbd)
                  and all(not b.get("clipped") for b in kbd), kbd)
            check(prefix + ".no_page_errors", not vm.get("buErrors"), vm.get("buErrors"))
            check(prefix + ".no_console_errors",
                  not [c for c in (vm.get("buConsoleErrors") or [])
                       if "Failed to load resource" not in c],
                  vm.get("buConsoleErrors"))
            shot(f"viewer-{item['scenario']}-{label}", full=True)

    result = {
        "driver": "MCP Browser Use browser_exec (own Chromium, independent of Playwright)",
        "base": BASE,
        "candidate": meta.get("product_candidate"),
        "candidate_tree": meta.get("product_candidate_tree"),
        "checks": checks,
        "passed": sum(1 for c in checks if c["ok"]),
        "failed": sum(1 for c in checks if not c["ok"]),
        "screenshots": shots,
        "page_errors": page_errors,
        "console_errors": console_errors,
        "observations": observations,
    }
    (JSON_DIR / "browseruse_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}"
             + ("" if c["ok"] else f" :: {json.dumps(c['detail'], ensure_ascii=False)[:350]}")
             for c in checks]
    lines.append(f"TOTAL={len(checks)} PASS={result['passed']} FAIL={result['failed']}")
    (CHECKS_DIR / "browseruse.txt").write_text("\n".join(lines) + "\n",
                                               encoding="utf-8")
    print(f"BU_TOTAL={len(checks)} PASS={result['passed']} FAIL={result['failed']}")


bu_main()
