# Independent MCP Browser Use (browser_exec, own Chromium, NOT Playwright)
# combined rendered visual acceptance for LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01.
# Executed inside browser_exec; helpers new_tab/goto_url/js/cdp/capture_screenshot/
# wait_for_load/list_tabs/switch_tab are provided by the browser_exec namespace.
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:48012"
META_PATH = "/tmp/opencode/lp-combined-354-final-visual-accept-01/bu/meta.json"
OUT = Path("/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01/evidence/lp-combined-354-final-visual-accept-01")
PNG = OUT / "png"
JSON_DIR = OUT / "json"
RAW = OUT / "raw"
CHECKS_DIR = OUT / "checks"
for p in (PNG, JSON_DIR, RAW, CHECKS_DIR):
    p.mkdir(parents=True, exist_ok=True)

FORBIDDEN = (
    "price_xtr", "payable_price", "owner_privilege", "privilege_label",
    "pricing_mode", "free_upto", "admin_bypass", "zero_price", "stars_paid",
    "authorized_unpaid", "display_status", "product_key", "order_id",
    "chat_id", "sp:", "data-shop-", "undefined", "NaN", "[object",
    "delivered", "executing", "awaiting_payment", "refund_pending",
    "task_scope_invalid", "ScopeConfigError", "Traceback",
)
KEY = "prompts.checkup_system_prompt"
SETTING_KEY = "shop.task_scope.policy"
LOCAL = "ЛОКАЛЬНАЯ ВЕРСИЯ (BROWSER USE)\nОБЪЁМ: не больше {max_symbols} символов."
LOCAL2 = "ЛОКАЛЬНАЯ ВЕРСИЯ 2 (BROWSER USE)\nОБЪЁМ: не больше {max_symbols} символов."
EXTERNAL = "ВНЕШНЯЯ ВЕРСИЯ (BROWSER USE)\nОБЪЁМ: не больше {max_symbols} символов."


def bu_main():
    checks = []
    observations = {}
    screenshots = []
    log = []
    meta = json.load(open(META_PATH, encoding="utf-8"))
    owner = meta["init_data_owner"]
    buyer = meta["init_data_buyer"]
    other = meta["init_data_other"]
    chats = meta["chats"]
    CHAT_A = int(chats[0]["chat_id"])
    CHAT_B = int(chats[1]["chat_id"])
    CHAT_C = int(chats[2]["chat_id"])
    P1, P2, P3, P4, P5, P6 = [int(chats[i]["chat_id"]) for i in range(3, 9)]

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
            data = json.dumps(body).encode("utf-8")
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

    def wait_js(expr, timeout=12.0):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if js(expr):
                    return True
            except Exception:
                pass
            time.sleep(0.15)
        return False

    def set_size(width, height):
        cdp("Emulation.setDeviceMetricsOverride", width=int(width),
            height=int(height), deviceScaleFactor=1, mobile=bool(width < 500))
        time.sleep(0.25)

    def go(url):
        goto_url(url)
        try:
            wait_for_load(timeout=15.0)
        except Exception:
            pass
        time.sleep(0.55)

    def shot(name, full=False):
        path = PNG / f"bu-{name}.png"
        capture_screenshot(str(path), full=bool(full))
        screenshots.append(path.name)
        return path

    def click_sel(sel):
        return js("(() => { const e=document.querySelector(%s); if(!e) return false; e.click(); return true; })()" % json.dumps(sel))

    def fill_text(sel, value):
        return js("""(() => {
          const e = document.querySelector(%s);
          if (!e) return false;
          const proto = e.tagName === 'TEXTAREA'
            ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
          const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
          setter.call(e, %s);
          e.dispatchEvent(new Event('input', {bubbles: true}));
          e.dispatchEvent(new Event('change', {bubbles: true}));
          return true;
        })()""" % (json.dumps(sel), json.dumps(value)))

    def set_select(sel, value):
        return js("""(() => {
          const e = document.querySelector(%s);
          if (!e) return false;
          e.value = %s;
          e.dispatchEvent(new Event('change', {bubbles: true}));
          return e.value === %s;
        })()""" % (json.dumps(sel), json.dumps(value), json.dumps(value)))

    def set_storage(init, chat_id, *, global_scope=False):
        go(BASE + "/__stand__/blank")
        js("""(() => {
          sessionStorage.setItem('adminbot.initData', %s);
          sessionStorage.setItem('initParams', JSON.stringify({tgWebAppData: %s}));
          %s
          window.__buErrors = [];
          window.__buConsoleErrors = [];
          return true;
        })()""" % (
            json.dumps(init), json.dumps(init),
            "localStorage.removeItem('adminbot.active_chat_id');" if
            (chat_id is None or global_scope)
            else "localStorage.setItem('adminbot.active_chat_id', %s);" % json.dumps(str(chat_id))))

    def metrics(extra_ignore=None):
        return js("""(() => {
          const doc = document.documentElement;
          const off = [], clip = [];
          document.querySelectorAll('button, a, input, select, textarea').forEach((el) => {
            if (el.checkVisibility && !el.checkVisibility(
                {checkOpacity:true, checkVisibilityCSS:true})) return;
            if (el.closest('[aria-hidden="true"]')) return;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden'
                || Number(cs.opacity) === 0) return;
            const r = el.getBoundingClientRect();
            if (r.width > 0 && r.height > 0 && (r.left < -1 || r.right > innerWidth + 1)) {
              off.push({text: (el.innerText||'').slice(0,40),
                        left: Math.round(r.left), right: Math.round(r.right)});
            }
            if (el.scrollWidth > el.clientWidth + 1 && cs.overflowX !== 'visible') {
              clip.push({text: (el.innerText||'').slice(0,40),
                         sw: el.scrollWidth, cw: el.clientWidth});
            }
          });
          return {overflow: doc.scrollWidth - doc.clientWidth,
                  offscreen: off, clipped: clip,
                  errors: Array.isArray(window.__buErrors) ? window.__buErrors.slice(0,5) : null,
                  consoleErrors: Array.isArray(window.__buConsoleErrors) ? window.__buConsoleErrors.slice(0,5) : null};
        })()""")

    def forbid(text):
        val = str(text or "")
        for token in FORBIDDEN:
            if token in val:
                return token
        return None

    def wait_app():
        return wait_js("window.__adminbotVm && window.__adminbotVm.me && window.__adminbotVm.modules && window.__adminbotVm.modules.length > 0", 20)

    def wait_shop():
        return wait_js("document.querySelectorAll('[data-shop-product]').length === 6 && !!document.querySelector('[data-shop-intro]')", 15)

    def api_state():
        return api("GET", "/__stand__/state")[1]

    def item(chat_id, key=KEY):
        st, cfg = api("GET", "/api/config", chat_id=chat_id)
        return next((i for i in (cfg.get("items") or []) if i.get("key") == key), None)

    def ensure_inherited(chat_id, key=KEY):
        for _ in range(3):
            st, cfg = api("GET", "/api/config", chat_id=chat_id)
            it = next((i for i in (cfg.get("items") or []) if i.get("key") == key), None)
            if it and it.get("chat_source") != "chat":
                return True
            token = urllib.parse.quote(str(cfg.get("updated_at") or ""))
            url = BASE + "/api/config/chat/" + key + "?expected_updated_at=" + token
            req = urllib.request.Request(url, method="DELETE", headers={
                "X-Telegram-Init-Data": owner, "X-Chat-Id": str(chat_id)})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    r.read()
            except Exception:
                pass
        it = item(chat_id, key)
        return bool(it and it.get("chat_source") != "chat")

    def save_chat(chat_id, value, key=KEY, override_token=None):
        st, cfg = api("GET", "/api/config", chat_id=chat_id)
        token = cfg.get("updated_at") if override_token is None else override_token
        return api("POST", "/api/config", chat_id=chat_id, body={
            "items": [{"key": key, "value": value}], "updated_at": token})

    def open_prompt(key=KEY):
        js("""(() => {
          const key = %s;
          const vm = window.__adminbotVm;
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
        })()""" % json.dumps(key))
        return wait_js("!!document.querySelector('[data-prompt-editor] [data-pv-key]') && !!(document.querySelector('[data-pv-state]')||{}).textContent && !document.querySelector('[data-pv-state]').textContent.includes('Проверяем состояние')", 18)

    def prompt_snapshot():
        return js("""(() => {
          const ed = document.querySelector('[data-prompt-editor]');
          if (!ed) return {err:'no editor'};
          const card = ed.querySelector('.pv');
          const ta = ed.querySelector('textarea');
          const btn = ed.querySelector('[data-pv-inherit-global]');
          const save = ed.querySelector('[data-pv-save]');
          const discard = ed.querySelector('[data-pv-discard]');
          const state = ed.querySelector('[data-pv-state]');
          const scope = card ? card.querySelector('[data-pv-scope]') : null;
          const dirty = card ? card.querySelector('[data-pv-dirty]') : null;
          const meta = document.querySelector('[data-prompt-meta]');
          const inline = ed.querySelector('[data-pv-inline-result]')
            || document.querySelector('[data-pv-inline-result]');
          const notice = ed.querySelector('[data-pv-notice]');
          return {
            state: state ? state.textContent.trim() : null,
            scope: scope ? scope.textContent.trim() : null,
            text: ta ? ta.value : null,
            textLen: ta ? ta.value.length : 0,
            inherit: btn ? {text:btn.textContent.trim(), disabled:!!btn.disabled} : null,
            save: save ? {disabled:!!save.disabled} : null,
            discard: discard ? {disabled:!!discard.disabled} : null,
            dirty: !!dirty,
            sourceText: meta ? meta.innerText.replace(/\\s+/g,' ').trim() : '',
            notice: notice ? notice.textContent.trim() : '',
            conflictBanner: (() => { const e=document.querySelector('[data-prompt-conflict]');
              return e ? e.innerText.replace(/\\s+/g,' ').trim() : ''; })(),
            inline: inline ? {text:(inline.innerText||'').replace(/\\s+/g,' ').trim(),
              role:inline.getAttribute('role')||'', live:inline.getAttribute('aria-live')||'',
              visible:(() => { const r=inline.getBoundingClientRect();
                return r.width>0 && r.height>0 && r.bottom <= innerHeight+1; })()} : null,
            panelOpen: !!document.querySelector('[data-pv-panel]'),
            activeChat: window.__adminbotVm ? window.__adminbotVm.activeChatId : null,
          };
        })()""")

    def pick_scope(text):
        click_sel(".scope-trigger")
        wait_js("!!document.querySelector('#scope-panel')", 8)
        time.sleep(0.25)
        js("""(() => {
          const text = %s;
          const opt = [...document.querySelectorAll('.scope-option')]
            .find(e => (e.innerText||'').includes(text));
          if (!opt) return false; opt.click(); return true;
        })()""" % json.dumps(text))
        time.sleep(0.9)

    # tab + global error/console listeners before navigation
    tabs = list_tabs(include_chrome=False)
    for item_tab in tabs:
        if "127.0.0.1:48012" in str(item_tab.get("url") or ""):
            try:
                close_tab(item_tab.get("target_id") or item_tab.get("tab_id") or item_tab)
            except Exception:
                try:
                    close_tab()
                except Exception:
                    pass
    tab_id = new_tab(BASE + "/__stand__/blank")
    log.append({"kind": "tab", "id": str(tab_id)})
    try:
        cdp("Page.addScriptToEvaluateOnNewDocument",
            source="(function(){window.__buErrors=[];window.__buConsoleErrors=[];"
                   "window.addEventListener('error',function(e){window.__buErrors.push('error:'+(e.message||String(e.error)));});"
                   "window.addEventListener('unhandledrejection',function(e){window.__buErrors.push('rejection:'+String(e.reason));});"
                   "var ce=console.error;console.error=function(){window.__buConsoleErrors.push(Array.from(arguments).map(String).join(' ').slice(0,200));return ce.apply(console,arguments);};})();")
    except Exception as exc:
        log.append({"kind": "listener_error", "error": str(exc)[:200]})
    try:
        cdp("Emulation.setTimezoneOverride", timezoneId="Asia/Yekaterinburg")
    except Exception:
        pass

    hst, health = api("GET", "/__stand__/health")
    check("bu.stand_candidate",
          health.get("candidate") == "c14067c2da9160f0bd863d94dc60af9224dfd406",
          health.get("candidate"))
    check("bu.stand_tree",
          health.get("candidate_tree") == "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
          health.get("candidate_tree"))
    check("bu.stand_version", health.get("version") == "2.58.354", health.get("version"))
    observations["identity"] = {"candidate": health.get("candidate"),
                                "tree": health.get("candidate_tree"),
                                "version": health.get("version")}

    # Global checkup prompt bytes / PERMsoc item via API
    g_item = item(None)
    GLOBAL_TEXT = (g_item or {}).get("value") or ""
    GLOBAL_SHA = hashlib.sha256(GLOBAL_TEXT.encode("utf-8")).hexdigest()
    check("bu.prompt_checkup_global_present",
          bool(GLOBAL_TEXT) and len(GLOBAL_TEXT) > 1000,
          len(GLOBAL_TEXT))
    slavik_item = item(CHAT_A, "flags.slavik_catchall_enabled")
    check("bu.permsoc_catchall_api",
          slavik_item is not None
          and slavik_item.get("title") == "Славик: ответ «пошёл нахуй»"
          and "Отправлять «пошёл нахуй»" in (slavik_item.get("description") or ""),
          slavik_item)

    orders_state = api_state()
    orders = api("GET", "/api/shop/orders", init=buyer, chat_id=CHAT_A)[1].get("orders") or []
    active_orders = [o for o in orders if o.get("active")]
    seeded = orders_state.get("seeded") or {}
    observations["shop_seeded"] = seeded
    check("bu.shop_seeded_active", len(active_orders) >= 3,
          [o.get("product_key") for o in active_orders])

    # ── 1. Shop Web/MiniApp storefront + active/orders + modals all 4 sizes
    for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 640)):
        vp = f"{width}x{height}"
        set_size(width, height)
        set_storage(buyer, CHAT_A)
        go(BASE + "/web/#/shop")
        ok_shop = wait_shop()
        check(f"bu.shop.web.{vp}.loaded", ok_shop,
              body_text()[:300] if False else js("document.body.innerText.slice(0,300)"))
        intro = js("(document.querySelector('[data-shop-intro]')||{}).innerText || ''")
        check(f"bu.shop.web.{vp}.intro", "Здесь можно" in intro, intro)
        check(f"bu.shop.web.{vp}.six_products",
              js("document.querySelectorAll('[data-shop-product]').length") == 6)
        check(f"bu.shop.web.{vp}.no_forbidden",
              forbid(js("document.body.innerText")) is None,
              forbid(js("document.body.innerText")))
        m = metrics()
        check(f"bu.shop.web.{vp}.no_overflow", m["overflow"] <= 2, m)
        check(f"bu.shop.web.{vp}.no_offscreen_controls",
              not [x for x in m["offscreen"] if "История" not in x.get("text", "")],
              m["offscreen"][:4])
        check(f"bu.shop.web.{vp}.no_clipped_controls", not m["clipped"], m["clipped"][:4])
        # modal image pack no prompt + CTA
        click_sel('[data-shop-product="image_generation"]')
        wait_js("!!document.querySelector('[data-shop-checkout]')", 8)
        modal = js("""(() => { const m=document.querySelector('[data-shop-checkout]');
          const t=s=>{const e=m.querySelector(s); return e?(e.innerText||'').trim():''};
          return {title:t('.shop-modal__title'), howto:t('[data-shop-howto]'),
            next:t('[data-shop-next-step]'), summary:t('[data-shop-summary]'),
            cta:t('[data-shop-confirm]'), ctaDisabled:!!m.querySelector('[data-shop-confirm]').disabled,
            promptCount:document.querySelectorAll('[data-shop-target-prompt]').length,
            whole:m.innerText}; })()""")
        check(f"bu.shop.web.{vp}.image_modal_no_prompt",
              modal.get("promptCount") == 0 and "Что нарисовать" not in modal.get("whole", ""),
              modal.get("whole", "")[:300])
        check(f"bu.shop.web.{vp}.image_modal_cta",
              modal.get("ctaDisabled") is False and "5" in modal.get("cta", "")
              and "40" in modal.get("cta", ""), modal.get("cta"))
        click_sel(".shop-modal__foot .btn-ghost")
        time.sleep(0.35)
        # active tab
        click_sel('[data-shop-tab="active"]')
        wait_js("!!document.querySelector('[data-shop-active]')", 8)
        time.sleep(0.3)
        active_rows = js("""[...document.querySelectorAll('[data-shop-active-order]')]
          .map(e => ({id:e.getAttribute('data-shop-active-order'), text:e.innerText,
            buttons:[...e.querySelectorAll('[data-shop-order-cancel]')].map(b=>({
              label:b.innerText.trim(), kind:b.getAttribute('data-shop-cancel-kind')||''}))}))""")
        joined = "\n".join(r["text"] for r in active_rows)
        check(f"bu.shop.web.{vp}.active_rows_match_api",
              len(active_rows) == len(active_orders),
              {"dom": len(active_rows), "api": len(active_orders)})
        check(f"bu.shop.web.{vp}.active_truthful_labels",
              "Действует" in joined and "Идёт голосование" in joined
              and "Выполнено" not in joined, joined[:500])
        check(f"bu.shop.web.{vp}.cancel_bound",
              all(len(next((r for r in active_rows if r["id"] == o["order_id"]),
                           {"buttons": []})["buttons"]) == (1 if o.get("can_cancel") else 0)
                  for o in active_orders),
              {"expected": [(o.get("order_id"), o.get("can_cancel"),
                             o.get("cancel_label")) for o in active_orders],
               "dom": active_rows})
        check(f"bu.shop.web.{vp}.active_no_forbidden",
              forbid(joined) is None, forbid(joined))
        # orders tab
        click_sel('[data-shop-tab="orders"]')
        wait_js("!!document.querySelector('[data-shop-orders]')", 8)
        time.sleep(0.3)
        order_text = js("document.querySelector('[data-shop-orders]').innerText")
        check(f"bu.shop.web.{vp}.orders_labels",
              "Отменено" in order_text
              and "Заменена новой услугой" in order_text
              and "Выполнено" in order_text
              and forbid(order_text) is None, order_text[:600])
        if width in (1440, 390):
            shot(f"shop-web-{vp}-active-orders")
        # MiniApp compact
        set_storage(buyer, CHAT_A)
        go(BASE + "/web/shop")
        wait_shop()
        check(f"bu.shop.miniapp.{vp}.six_products",
              js("document.querySelectorAll('[data-shop-product]').length") == 6)
        check(f"bu.shop.miniapp.{vp}.no_admin_shell",
              js("document.querySelectorAll('[data-shop-admin-open]').length") == 0)
        check(f"bu.shop.miniapp.{vp}.no_forbidden",
              forbid(js("document.body.innerText")) is None,
              forbid(js("document.body.innerText")))
        mm = metrics()
        check(f"bu.shop.miniapp.{vp}.no_overflow", mm["overflow"] <= 2, mm)
        check(f"bu.shop.miniapp.{vp}.no_offscreen_controls",
              not [x for x in mm["offscreen"] if "История" not in x.get("text", "")],
              mm["offscreen"][:4])
        if width in (1440, 390):
            shot(f"shop-miniapp-{vp}-storefront")

    # Error/empty states browser use
    set_size(390, 844)
    set_storage(other, CHAT_A)
    go(BASE + "/web/#/shop")
    wait_shop()
    click_sel('[data-shop-tab="orders"]')
    wait_js("!!document.querySelector('[data-shop-orders-empty]')", 8)
    check("bu.shop.empty_orders",
          "Покупок пока нет" in js("document.querySelector('[data-shop-orders-empty]').innerText"))
    click_sel('[data-shop-tab="active"]')
    wait_js("!!document.querySelector('[data-shop-active-empty]')", 8)
    check("bu.shop.empty_active",
          "Активных действий пока нет" in js("document.querySelector('[data-shop-active-empty]').innerText"))
    api("POST", "/__stand__/controls", body={"fail_orders": True})
    set_storage(buyer, CHAT_A)
    go(BASE + "/web/#/shop")
    wait_shop()
    click_sel('[data-shop-tab="orders"]')
    wait_js("!!document.querySelector('[data-shop-orders-error]')", 10)
    err = js("(document.querySelector('[data-shop-orders]')||{}).innerText || ''")
    check("bu.shop.error_orders_human", "Не удалось" in err or "Повторите" in err, err)
    api("POST", "/__stand__/controls", body={"fail_orders": False})
    shot("shop-error-orders-390x844")

    # ── 2. Prompt library/admin all 4 widths (unique chat per width) ──
    for (width, height), pchat in (((1440, 900), P1), ((1280, 900), P2),
                                   ((390, 844), P3), ((320, 640), P4)):
        vp = f"{width}x{height}"
        set_size(width, height)
        ensure_inherited(pchat)
        set_storage(owner, pchat)
        go(BASE + "/web/#/")
        wait_app()
        check(f"bu.prompt.{vp}.editor_open", open_prompt(KEY), "editor not open")
        time.sleep(1.1)
        s0 = prompt_snapshot()
        check(f"bu.prompt.{vp}.inherited_initial",
              s0["state"] == "Наследуется глобальная версия"
              and s0["text"] == GLOBAL_TEXT
              and hashlib.sha256((s0["text"] or "").encode()).hexdigest() == GLOBAL_SHA
              and s0["inherit"] is None,
              {"state": s0.get("state"), "len": s0.get("textLen")})
        fill_text("[data-prompt-editor] textarea", LOCAL)
        time.sleep(0.3)
        check(f"bu.prompt.{vp}.draft_dirty",
              prompt_snapshot().get("dirty") is True)
        click_sel("[data-pv-save]")
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Действует собственная версия чата')", 12)
        time.sleep(0.8)
        s1 = prompt_snapshot()
        v1 = api("GET", f"/api/prompts/{KEY}/versions", chat_id=pchat)[1]
        own_rev = v1.get("effective_revision_id")
        check(f"bu.prompt.{vp}.own_save_immediate",
              s1["state"] == "Действует собственная версия чата"
              and s1["text"] == LOCAL and not s1["dirty"]
              and s1["inherit"] is not None
              and "Наследовать глобальную версию" in s1["inherit"]["text"]
              and v1.get("effective_origin") == "chat_override"
              and item(pchat, KEY).get("value") == LOCAL,
              {"state": s1.get("state"), "dirty": s1.get("dirty"),
               "origin": v1.get("effective_origin")})
        if width in (1440, 390):
            shot(f"prompt-{vp}-own-save")
        # history own revision + detail bytes
        click_sel("[data-prompt-history-toggle]")
        wait_js("!!document.querySelector('[data-pv-panel]')", 15)
        time.sleep(0.5)
        h = js("""(() => { const p=document.querySelector('[data-pv-panel]');
          return {active:(p.querySelector('[data-pv-panel-active]')||{}).textContent||'',
            rows:[...p.querySelectorAll('[data-prompt-history-revision]')].map(x=>x.getAttribute('data-prompt-history-revision'))}; })()""")
        check(f"bu.prompt.{vp}.history_active_own",
              "локальная версия чата" in h.get("active", "")
              and own_rev in (h.get("rows") or []), h)
        if own_rev in (h.get("rows") or []):
            click_sel(f'[data-prompt-history-revision="{own_rev}"]')
            wait_js("!!document.querySelector('[data-pv-view-body]')", 12)
            time.sleep(0.3)
            detail = js("(document.querySelector('[data-pv-view-body]')||{}).textContent || ''")
            check(f"bu.prompt.{vp}.history_detail_bytes", detail == LOCAL,
                  "len=%s" % len(detail))
        if width in (1440, 390):
            shot(f"prompt-{vp}-history")
        click_sel("[data-pv-panel-close]")
        time.sleep(0.3)
        # inherit global (confirm override)
        js("window.confirm = function(){ return true; }; 'ok'")
        click_sel("[data-pv-inherit-global]")
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Наследуется глобальная версия')", 12)
        time.sleep(0.8)
        s2 = prompt_snapshot()
        it2 = item(pchat, KEY)
        v2 = api("GET", f"/api/prompts/{KEY}/versions", chat_id=pchat)[1]
        check(f"bu.prompt.{vp}.inherit_global_ok",
              s2["state"] == "Наследуется глобальная версия"
              and s2["text"] == GLOBAL_TEXT
              and s2["inherit"] is None
              and it2.get("chat_source") != "chat"
              and it2.get("global_value") == GLOBAL_TEXT
              and v2.get("effective_origin") == "global"
              and own_rev in {r.get("revision_id") for r in (v2.get("revisions") or [])},
              {"state": s2.get("state"), "origin": v2.get("effective_origin"),
               "chat_source": it2.get("chat_source")})
        # restore prior local revision as chat override
        click_sel("[data-prompt-history-toggle]")
        wait_js("!!document.querySelector('[data-pv-panel]')", 15)
        time.sleep(0.4)
        click_sel(f'[data-prompt-history-revision="{own_rev}"]')
        wait_js("!!document.querySelector('[data-pv-view-body]')", 12)
        time.sleep(0.3)
        click_sel("[data-pv-row-activate]")
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Действует собственная версия чата')", 12)
        time.sleep(0.8)
        s3 = prompt_snapshot()
        it3 = item(pchat, KEY)
        check(f"bu.prompt.{vp}.restore_local_ok",
              s3["state"] == "Действует собственная версия чата"
              and s3["text"] == LOCAL and not s3["dirty"]
              and it3.get("value") == LOCAL
              and it3.get("global_value") == GLOBAL_TEXT,
              {"state": s3.get("state"), "len": len(it3.get("value") or "")})
        click_sel("[data-pv-panel-close]")
        time.sleep(0.25)
        # global scope: no inherit button, exact bytes
        pick_scope("Весь бот")
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Действует глобальная версия')", 12)
        time.sleep(0.6)
        sg = prompt_snapshot()
        check(f"bu.prompt.{vp}.global_scope_no_inherit",
              sg["state"] == "Действует глобальная версия"
              and sg["text"] == GLOBAL_TEXT
              and sg["inherit"] is None
              and js("document.querySelectorAll('[data-pv-inherit-global]').length") == 0,
              {"state": sg.get("state"), "inherit": sg.get("inherit")})
        if width in (1440, 390):
            shot(f"prompt-{vp}-global")
        # page errors check
        errs = js("window.__buErrors || []") or []
        check(f"bu.prompt.{vp}.no_page_errors", not errs, errs[:3])

    # ── 2b. F-01 fixed in rendered UI: save -> reload -> edit -> save ──
    seen_f01_ops = set()
    for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 640)):
        vp = f"{width}x{height}"
        set_size(width, height)
        ensure_inherited(CHAT_B)
        set_storage(owner, CHAT_B)
        go(BASE + "/web/#/")
        wait_app()
        open_prompt(KEY)
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Наследуется глобальная версия')", 12)
        time.sleep(1.1)
        before_ops_1 = {tuple(x) for x in api_state().get("prompt_operation_ids", [])}
        fill_text("[data-prompt-editor] textarea", LOCAL)
        time.sleep(0.3)
        click_sel("[data-pv-save]")
        v1_text = LOCAL
        for _w in range(40):
            if item(CHAT_B, KEY).get("value") == v1_text:
                break
            time.sleep(0.2)
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Действует собственная версия чата')", 12)
        time.sleep(0.8)
        v1 = api("GET", f"/api/prompts/{KEY}/versions", chat_id=CHAT_B)[1]
        rev1 = v1.get("effective_revision_id")
        ops_1 = [tuple(x) for x in api_state().get("prompt_operation_ids", [])
                 if len(x) >= 3 and x[1] == "chat" and x[2] == CHAT_B]
        new_ops_1 = [x for x in ops_1 if x not in before_ops_1]
        first_op = new_ops_1[-1][0] if new_ops_1 else None
        check(f"bu.f01.{vp}.first_save_applied",
              item(CHAT_B, KEY).get("value") == v1_text and bool(rev1),
              {"len": len(item(CHAT_B, KEY).get("value") or ""), "rev": rev1})
        check(f"bu.f01.{vp}.first_operation_id_nonce",
              len(new_ops_1) == 1 and bool(first_op)
              and bool(re.match(r"^op-[a-z0-9]+-1$", first_op or ""))
              and first_op not in seen_f01_ops,
              {"new_ops": new_ops_1, "first_op": first_op})
        if first_op:
            seen_f01_ops.add(first_op)
        # full page reload (new document / new JS page nonce), edit same prompt, save V2
        go(BASE + "/__stand__/blank")
        go(BASE + "/web/#/")
        wait_app()
        open_prompt(KEY)
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Действует собственная версия чата')", 12)
        time.sleep(1.1)
        before_ops_2 = {tuple(x) for x in api_state().get("prompt_operation_ids", [])}
        v2_text = LOCAL + "\nПОВТОРНАЯ ПРАВКА ПОСЛЕ RELOAD"
        fill_text("[data-prompt-editor] textarea", v2_text)
        time.sleep(0.35)
        click_sel("[data-pv-save]")
        for _w in range(50):
            if item(CHAT_B, KEY).get("value") == v2_text:
                break
            time.sleep(0.2)
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Действует собственная версия чата')", 12)
        time.sleep(0.9)
        snap2 = prompt_snapshot()
        v2 = api("GET", f"/api/prompts/{KEY}/versions", chat_id=CHAT_B)[1]
        rev2 = v2.get("effective_revision_id")
        revs2 = {r.get("revision_id") for r in (v2.get("revisions") or [])}
        ops_2 = [tuple(x) for x in api_state().get("prompt_operation_ids", [])
                 if len(x) >= 3 and x[1] == "chat" and x[2] == CHAT_B]
        new_ops_2 = [x for x in ops_2 if x not in before_ops_2]
        second_op = new_ops_2[-1][0] if new_ops_2 else None
        nonce1 = (first_op or "").split("-")[1] if first_op else ""
        nonce2 = (second_op or "").split("-")[1] if second_op else ""
        check(f"bu.f01.{vp}.second_save_applied_after_reload",
              item(CHAT_B, KEY).get("value") == v2_text
              and snap2.get("text") == v2_text
              and snap2.get("state") == "Действует собственная версия чата"
              and snap2.get("dirty") is False,
              {"len": len(item(CHAT_B, KEY).get("value") or ""),
               "expected_len": len(v2_text),
               "ui_state": snap2.get("state"), "dirty": snap2.get("dirty"),
               "ui_len": len(snap2.get("text") or "")})
        check(f"bu.f01.{vp}.second_save_new_revision",
              bool(rev2) and rev2 != rev1 and rev1 in revs2 and rev2 in revs2,
              {"rev1": rev1, "rev2": rev2, "revs": sorted(revs2)})
        check(f"bu.f01.{vp}.operation_id_nonce_unique_across_reload",
              bool(first_op) and bool(second_op) and first_op != second_op
              and bool(re.match(r"^op-[a-z0-9]+-1$", second_op or ""))
              and nonce1 and nonce2 and nonce1 != nonce2
              and second_op not in seen_f01_ops,
              {"first_op": first_op, "second_op": second_op,
               "new_ops_2": new_ops_2})
        if second_op:
            seen_f01_ops.add(second_op)
        if width in (1440, 390):
            shot(f"f01-reload-save-{vp}")
        errs = js("window.__buErrors || []") or []
        check(f"bu.f01.{vp}.no_page_errors", not errs, errs[:3])

    # ── 2c. UI handling of server 409 operation_id_conflict ─────────
    for width, height in ((1440, 900), (390, 844)):
        vp = f"{width}x{height}"
        set_size(width, height)
        ensure_inherited(CHAT_C)
        set_storage(owner, CHAT_C)
        go(BASE + "/web/#/")
        wait_app()
        open_prompt(KEY)
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Наследуется глобальная версия')", 12)
        time.sleep(1.1)
        before_v = item(CHAT_C, KEY).get("value")
        draft = "ЧЕРНОВИК ПРИ 409 OPERATION_ID_CONFLICT (BU)"
        fill_text("[data-prompt-editor] textarea", draft)
        time.sleep(0.3)
        js("""(() => {
          window.__origFetch = window.fetch;
          window.fetch = function(url, opts) {
            if (String(url).indexOf('/api/config') >= 0
                && opts && String(opts.method || 'GET').toUpperCase() === 'POST') {
              return Promise.resolve(new Response(JSON.stringify({
                detail: {code: 'operation_id_conflict',
                  message: 'Изменения не сохранены: идентификатор операции уже использован с другим содержимым. Повторите сохранение.',
                  applied: []}}), {status: 409, headers: {'Content-Type': 'application/json'}}));
            }
            return window.__origFetch.apply(this, arguments);
          };
          return true;
        })()""")
        click_sel("[data-pv-save]")
        time.sleep(1.0)
        m = prompt_snapshot()
        toasts = js("(window.__adminbotVm && window.__adminbotVm.toasts || []).map(t => t.text)") or []
        joined_toasts = " | ".join(str(x) for x in toasts)
        notice_text = m.get("notice") or ""
        check(f"bu.opid409.{vp}.explicit_error_no_false_success",
              "Сохранено" not in joined_toasts
              and ("Не сохранено" in joined_toasts
                   or "Сохранение не удалось" in notice_text),
              {"toasts": toasts, "notice": notice_text})
        check(f"bu.opid409.{vp}.draft_preserved_no_write",
              m.get("text") == draft and m.get("dirty") is True
              and item(CHAT_C, KEY).get("value") == before_v,
              {"dirty": m.get("dirty"),
               "text_len": len(m.get("text") or ""),
               "server_unchanged": item(CHAT_C, KEY).get("value") == before_v})
        check(f"bu.opid409.{vp}.not_cas_version_conflict",
              not (m.get("conflictBanner") or "") and not m.get("panelOpen"),
              {"banner": m.get("conflictBanner"),
               "panelOpen": m.get("panelOpen")})
        shot(f"opid409-{vp}")
        js("window.fetch = window.__origFetch; true")
        if m.get("discard") and not m.get("discard", {}).get("disabled"):
            click_sel("[data-pv-discard]")
            time.sleep(0.3)
        errs = js("window.__buErrors || []") or []
        check(f"bu.opid409.{vp}.no_page_errors", not errs, errs[:3])

    # 409 conflict on unique chats P5/P6 (desktop/mobile)
    for (width, height), pchat in (((1440, 900), P5), ((390, 844), P6)):
        vp = f"{width}x{height}"
        set_size(width, height)
        ensure_inherited(pchat)
        save_chat(pchat, LOCAL)
        set_storage(owner, pchat)
        go(BASE + "/web/#/")
        wait_app()
        open_prompt(KEY)
        wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Действует собственная версия чата')", 12)
        time.sleep(1.0)
        fill_text("[data-prompt-editor] textarea", LOCAL + "\nМОЙ ЧЕРНОВИК")
        time.sleep(0.3)
        save_chat(pchat, EXTERNAL)
        click_sel("[data-pv-save]")
        time.sleep(1.0)
        m = prompt_snapshot()
        check(f"bu.prompt409.{vp}.save_conflict_feedback",
              ("изменилась" in (m.get("conflictBanner") or "").lower()
               or "изменилась" in (m.get("notice") or "").lower()
               or "Конфликт" in (m.get("notice") or "")),
              {"banner": m.get("conflictBanner"), "notice": m.get("notice")})
        check(f"bu.prompt409.{vp}.draft_preserved",
              "МОЙ ЧЕРНОВИК" in (m.get("text") or "") and m.get("dirty") is True,
              {"dirty": m.get("dirty")})
        check(f"bu.prompt409.{vp}.server_not_overwritten",
              item(pchat, KEY).get("value") == EXTERNAL,
              {"len": len(item(pchat, KEY).get("value") or "")})
        click_sel("[data-pv-discard]")
        time.sleep(0.4)
        # inherit-conflict inline role=alert
        fill_text("[data-prompt-editor] textarea", EXTERNAL + "\nЧЕРНОВИК 2")
        time.sleep(0.3)
        save_chat(pchat, EXTERNAL + " 2")
        js("window.confirm = function(){ return true; }; 'ok'")
        click_sel("[data-pv-inherit-global]")
        wait_js("!!document.querySelector('[data-pv-inline-result]')", 8)
        time.sleep(0.4)
        js("(() => { const e=document.querySelector('[data-pv-inline-result]'); if(e) e.scrollIntoView({block:'center'}); return true; })()")
        time.sleep(0.25)
        mi = prompt_snapshot()
        il = mi.get("inline") or {}
        check(f"bu.prompt409.{vp}.inline_alert_role",
              il.get("role") == "alert" and il.get("live") == "assertive"
              and il.get("visible") is True
              and ("Конфликт" in (il.get("text") or "")
                   or "другом окне" in (il.get("text") or "")),
              il)
        check(f"bu.prompt409.{vp}.inline_keeps_draft_state",
              "ЧЕРНОВИК 2" in (mi.get("text") or "") and mi.get("dirty") is True
              and mi.get("state") == "Действует собственная версия чата",
              {"state": mi.get("state"), "dirty": mi.get("dirty")})
        check(f"bu.prompt409.{vp}.server_override_kept",
              item(pchat, KEY).get("value") == EXTERNAL + " 2"
              and item(pchat, KEY).get("chat_source") == "chat")
        click_sel("[data-pv-inline-result-dismiss]")
        time.sleep(0.3)
        check(f"bu.prompt409.{vp}.dismiss_hides_keeps_draft",
              prompt_snapshot().get("inline") is None
              and "ЧЕРНОВИК 2" in (prompt_snapshot().get("text") or ""))
        shot(f"prompt409-{vp}-inline")
        ensure_inherited(pchat)

    # ── 3. PERMsoc catalog all 4 widths ──────────────────────────────
    for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 640)):
        vp = f"{width}x{height}"
        set_size(width, height)
        set_storage(owner, CHAT_A)
        go(BASE + "/web/#/permsoc")
        wait_app()
        wait_js("!!document.querySelector('[data-config-search] input')", 12)
        time.sleep(0.7)
        js("""(() => { const t=[...document.querySelectorAll('.text-sm.font-semibold')]
          .find(e=>(e.innerText||'').trim()==='Славик: ответ «пошёл нахуй»');
          if (!t) return false; const c=t.closest('.card.p-4');
          if (c) c.querySelectorAll('details').forEach(d=>d.open=true); return !!c; })()""")
        time.sleep(0.25)
        info = js("""(() => {
          const t=[...document.querySelectorAll('.text-sm.font-semibold')]
            .find(e=>(e.innerText||'').trim()==='Славик: ответ «пошёл нахуй»');
          const c=t?t.closest('.card.p-4'):null;
          const r=c?c.getBoundingClientRect():null;
          return {title:!!t, card:!!c,
            desc: !!(c && (c.innerText||'').includes('Отправлять «пошёл нахуй»')),
            rawTitle: !!(t && (t.innerText||'').includes('flags.slavik_catchall_enabled')),
            overflow: document.documentElement.scrollWidth-innerWidth,
            cardOverflow: c?c.scrollWidth-c.clientWidth:null,
            inView: r?r.left>=-1 && r.right<=innerWidth+1:false};
        })()""")
        check(f"bu.permsoc.{vp}.visible_human",
              info.get("title") and info.get("card") and info.get("desc")
              and info.get("rawTitle") is False,
              info)
        check(f"bu.permsoc.{vp}.layout",
              info.get("overflow",99) <= 2 and info.get("cardOverflow",99) <= 1
              and info.get("inView") is True, info)
        fill_text("[data-config-search] input", "пошёл")
        time.sleep(0.7)
        after = js("(document.body.innerText||'').includes('Славик: ответ «пошёл нахуй»')")
        check(f"bu.permsoc.{vp}.search_finds", after)
        fill_text("[data-config-search] input", "нет-совпадений-zzz")
        time.sleep(0.7)
        empty = js("""(() => { const e=document.querySelector('[data-empty-search]');
          return e ? {role:e.getAttribute('role'), live:e.getAttribute('aria-live'),
            text:(e.innerText||'').trim()} : null; })()""")
        check(f"bu.permsoc.{vp}.empty_search",
              empty is not None and empty.get("role") == "status"
              and empty.get("live") == "polite"
              and "Ничего не найдено" in empty.get("text", "")
              and "нет-совпадений-zzz" in empty.get("text", ""), empty)
        if width in (1440, 390):
            shot(f"permsoc-{vp}-empty-search")
            fill_text("[data-config-search] input", "пошёл")
            time.sleep(0.7)
            shot(f"permsoc-{vp}-search")
        errs = js("window.__buErrors || []") or []
        check(f"bu.permsoc.{vp}.no_page_errors", not errs, errs[:3])

    # ── 4. Admin task scope global + chat scope + member API + 422 ───
    set_size(1440, 900)
    set_storage(owner, None, global_scope=True)
    go(BASE + "/web/#/shop")
    wait_shop()
    click_sel("[data-shop-admin-open]")
    wait_js("!!document.querySelector('[data-shop-admin-product=\"task\"]')", 12)
    click_sel('[data-shop-admin-product="task"] button')
    wait_js("!!document.querySelector('[data-shop-task-scope]') && !document.querySelector('[data-shop-task-scope-loading]')", 12)
    time.sleep(0.4)
    sc = js("""(() => { const r=document.querySelector('[data-shop-task-scope]');
      return {scope:(r.querySelector('[data-shop-task-scope-scope]')||{}).innerText||'',
        tools:r.querySelectorAll('[data-shop-task-scope-tool]').length,
        reset:!!r.querySelector('[data-shop-task-scope-reset]'),
        overflow: document.documentElement.scrollWidth-innerWidth,
        panelOverflow:(r.closest('.shop-modal__panel')||{}).scrollWidth-(r.closest('.shop-modal__panel')||{}).clientWidth,
        text:r.innerText.slice(0,4000)}; })()""")
    check("bu.task_scope.global.loaded",
          sc.get("tools", 0) >= 20 and "Общая настройка" in sc.get("scope", "")
          and sc.get("reset") is False, sc)
    check("bu.task_scope.global.no_overflow",
          sc.get("overflow",99) <= 2 and sc.get("panelOverflow",99) <= 1, sc)
    shot("task-scope-global-tools-1440x900")
    click_sel('[data-shop-task-scope-tab="params"]')
    time.sleep(0.35)
    fill_text("[data-shop-task-scope-search]", "llm_api_key")
    time.sleep(0.35)
    crit = js("""(() => { const r=document.querySelector('[data-shop-task-scope-param="keys.llm_api_key"]');
      if (!r) return null; const rd=r.querySelector('[data-shop-task-scope-param-read]');
      const wr=r.querySelector('[data-shop-task-scope-param-write]');
      return {text:r.innerText, readDisabled:rd?!!rd.disabled:null, writeDisabled:wr?!!wr.disabled:null,
        keyInText:r.innerText.includes('keys.llm_api_key')}; })()""")
    check("bu.task_scope.global.critical_lock",
          crit is not None and crit.get("readDisabled") is True
          and crit.get("writeDisabled") is True and crit.get("keyInText") is False
          and "Недоступно в поручениях." in (crit.get("text") or ""), crit)
    fill_text("[data-shop-task-scope-search]", "zzzz_no_such")
    time.sleep(0.35)
    empty_scope = js("""[...document.querySelectorAll('[data-shop-task-scope-empty]')]
      .some(e => (e.innerText||'').trim()==='Ничего не найдено' && e.getBoundingClientRect().width>0)""")
    check("bu.task_scope.global.empty_search", empty_scope)
    fill_text("[data-shop-task-scope-search]", "")
    time.sleep(0.3)
    click_sel('[data-shop-task-scope-tab="tools"]')
    time.sleep(0.3)
    set_select('[data-shop-task-scope-tool="send_message"] select', "deny")
    set_select('[data-shop-task-scope-gate="read"]', "allow")
    set_select('[data-shop-task-scope-gate="write"]', "allow")
    time.sleep(0.2)
    click_sel("[data-shop-admin-save]")
    wait_js("!document.querySelector('[data-shop-admin-editor]')", 15)
    time.sleep(0.5)
    state_gl = api_state()
    policy = (state_gl.get("values") or {}).get(SETTING_KEY) or {}
    check("bu.task_scope.global.saved",
          (policy.get("tools") or {}).get("send_message") == "deny"
          and policy.get("read_access") == "allow"
          and policy.get("write_access") == "allow", policy)
    # chat scope override + reset
    set_storage(owner, CHAT_A)
    go(BASE + "/web/#/shop")
    wait_shop()
    click_sel("[data-shop-admin-open]")
    wait_js("!!document.querySelector('[data-shop-admin-product=\"task\"]')", 12)
    click_sel('[data-shop-admin-product="task"] button')
    wait_js("!!document.querySelector('[data-shop-task-scope]') && !document.querySelector('[data-shop-task-scope-loading]')", 12)
    time.sleep(0.4)
    ci = js("""(() => { const r=document.querySelector('[data-shop-task-scope]');
      return {scope:(r.querySelector('[data-shop-task-scope-scope]')||{}).innerText||'',
        reset:!!r.querySelector('[data-shop-task-scope-reset]'),
        send:(r.querySelector('[data-shop-task-scope-tool="send_message"] select')||{}).value}; })()""")
    check("bu.task_scope.chat.inherited_label",
          "Наследуется общая настройка" in ci.get("scope", "")
          and ci.get("reset") is False, ci)
    set_select('[data-shop-task-scope-tool="send_message"] select', "allow")
    time.sleep(0.2)
    click_sel("[data-shop-admin-save]")
    wait_js("!document.querySelector('[data-shop-admin-editor]')", 15)
    time.sleep(0.5)
    st_ch = api_state()
    chat_over = ((st_ch.get("chat_profiles") or {}).get(str(CHAT_A)) or {}).get("overrides") or {}
    check("bu.task_scope.chat.override_saved",
          (chat_over.get(SETTING_KEY) or {}).get("tools", {}).get("send_message") == "allow",
          chat_over.get(SETTING_KEY))
    # reopen and reset
    click_sel("[data-shop-admin-open]")
    wait_js("!!document.querySelector('[data-shop-admin-product=\"task\"]')", 12)
    click_sel('[data-shop-admin-product="task"] button')
    wait_js("!!document.querySelector('[data-shop-task-scope]') && !document.querySelector('[data-shop-task-scope-loading]')", 12)
    time.sleep(0.4)
    co = js("""(() => { const r=document.querySelector('[data-shop-task-scope]');
      return {reset:!!r.querySelector('[data-shop-task-scope-reset]'),
        scope:(r.querySelector('[data-shop-task-scope-scope]')||{}).innerText||'',
        send:(r.querySelector('[data-shop-task-scope-tool="send_message"] select')||{}).value}; })()""")
    check("bu.task_scope.chat.reopen_override",
          "Настройка этого чата" in co.get("scope", "")
          and co.get("reset") is True and co.get("send") == "allow", co)
    shot("task-scope-chat-override-1440x900")
    click_sel("[data-shop-task-scope-reset]")
    time.sleep(0.2)
    click_sel("[data-shop-admin-save]")
    wait_js("!document.querySelector('[data-shop-admin-editor]')", 15)
    time.sleep(0.5)
    st_r = api_state()
    over_r = ((st_r.get("chat_profiles") or {}).get(str(CHAT_A)) or {}).get("overrides") or {}
    check("bu.task_scope.chat.reset_removed", SETTING_KEY not in over_r, list(over_r.keys()))
    # member 403/no leak + 422 safe
    st_mem, mem = api("GET", "/api/shop/admin/task-scope", init=buyer, chat_id=CHAT_A)
    check("bu.task_scope.member_403_no_leak",
          st_mem == 403 and "catalog" not in json.dumps(mem, ensure_ascii=False)
          and "send_message" not in json.dumps(mem, ensure_ascii=False), mem)
    st_422, b422 = api("POST", "/api/shop/admin/catalog/task", chat_id=CHAT_A,
                       body={"task_scope": {"version": 1, "tools": {"send_message": "maybe"}}})
    check("bu.task_scope.api_422_safe",
          st_422 == 422 and isinstance(b422.get("detail"), dict)
          and b422["detail"].get("code") == "task_scope_invalid", b422)

    # task scope mobile/narrow layout
    for width, height in ((390, 844), (320, 640)):
        vp = f"{width}x{height}"
        set_size(width, height)
        set_storage(owner, None, global_scope=True)
        go(BASE + "/web/#/shop")
        wait_shop()
        click_sel("[data-shop-admin-open]")
        wait_js("!!document.querySelector('[data-shop-admin-product=\"task\"]')", 12)
        click_sel('[data-shop-admin-product="task"] button')
        wait_js("!!document.querySelector('[data-shop-task-scope]') && !document.querySelector('[data-shop-task-scope-loading]')", 12)
        time.sleep(0.4)
        mm = js("""(() => { const r=document.querySelector('[data-shop-task-scope]');
          return {overflow:document.documentElement.scrollWidth-innerWidth,
            panelOverflow:(r.closest('.shop-modal__panel')||{}).scrollWidth-(r.closest('.shop-modal__panel')||{}).clientWidth,
            tools:r.querySelectorAll('[data-shop-task-scope-tool]').length}; })()""")
        check(f"bu.task_scope.{vp}.layout",
              mm.get("overflow",99) <= 2 and mm.get("panelOverflow",99) <= 1
              and mm.get("tools",0) >= 20, mm)
        shot(f"task-scope-{vp}-tools")

    # ── 5. Dream status labels + diagnostics ─────────────────────────
    now = int(time.time())
    st_fix, fix = api("POST", "/__stand__/memory_fixture", body={"log": [
        {"chat_id": CHAT_A, "run_at": now - 600, "kind": "skipped", "status": "gate_disabled"},
        {"chat_id": CHAT_A, "run_at": now - 900, "kind": "skipped", "status": "gate_override"},
        {"chat_id": CHAT_A, "run_at": now - 1200, "kind": "run", "status": "ok"},
        {"chat_id": CHAT_A, "run_at": now - 300, "kind": "deep_skip", "status": "budget_skip",
         "cluster_id": 77, "source_ids": [1, 2]},
        {"chat_id": CHAT_A, "run_at": now - 1500, "kind": "skipped", "status": "budget_skip",
         "cluster_id": None},
    ]})
    check("bu.dream.fixture_seeded", st_fix == 200 and fix.get("ok") is True, fix)
    for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 640)):
        vp = f"{width}x{height}"
        set_size(width, height)
        set_storage(owner, CHAT_A)
        go(BASE + "/web/#/")
        wait_app()
        wait_js("!!document.querySelector('[data-status-sleep]')", 12)
        time.sleep(0.7)
        stat = js("(document.querySelector('[data-status-sleep]')||{}).innerText || ''")
        check(f"bu.dream.{vp}.status_panel",
              "Обычный сон" in stat and "Глубокий сон" in stat
              and "пропущено по бюджету" in stat and "budget_skip" not in stat,
              stat[:400])
        go(BASE + "/web/#/modules/sleep/history")
        wait_app()
        wait_js("!!document.querySelector('#module-history-filter')", 12)
        time.sleep(1.4)
        hist = js("""(() => {
          const rows=[...document.querySelectorAll('[data-history-row], .module-history__row')]
            .map(r=>(r.innerText||'').replace(/\\s+/g,' ').trim());
          const f=document.querySelector('#module-history-filter');
          return {rows, options:f?[...f.options].map(o=>({v:o.value,t:o.textContent.trim()})):[],
            overflow:document.documentElement.scrollWidth-innerWidth}; })()""")
        joined = "\n".join(hist.get("rows") or [])
        check(f"bu.dream.{vp}.history_labels",
              "сон выключен для этого чата" in joined
              and "ручной запуск поверх рубильника" in joined
              and "пропущено: дневной лимит" in joined
              and "gate_disabled" not in joined and "budget_skip" not in joined,
              joined[:500])
        opts = {o["v"]: o["t"] for o in hist.get("options") or []}
        check(f"bu.dream.{vp}.history_filter_options",
              opts.get("gate_disabled") == "сон выключен для этого чата"
              and opts.get("budget_skip") == "пропущено: дневной лимит", opts)
        set_select("#module-history-filter", "gate_disabled")
        time.sleep(0.45)
        filtered = js("""[...document.querySelectorAll('[data-history-row], .module-history__row')]
          .map(r=>(r.innerText||''))""")
        check(f"bu.dream.{vp}.history_filter_narrows",
              len(filtered) >= 1 and all("сон выключен для этого чата" in t for t in filtered),
              filtered[:3])
        if width == 320:
            o01 = js("""(() => {
              const b=[...document.querySelectorAll('button')]
                .find(e => (e.innerText||'').trim() === 'История');
              if (!b) return null;
              const r=b.getBoundingClientRect(); const p=b.parentElement;
              return {left: Math.round(r.left), right: Math.round(r.right),
                vw: innerWidth, overflowX: p ? getComputedStyle(p).overflowX : null,
                parentScrollable: p ? p.scrollWidth > p.clientWidth : false,
                parentScrollLeft: p ? p.scrollLeft : null,
                docOverflow: document.documentElement.scrollWidth - innerWidth};
            })()""")
            if o01:
                o01["text"] = "История"
            check("bu.o01.320x640.residual_unchanged",
                  o01 is not None and o01.get("right", 0) > o01.get("vw", 320)
                  and o01.get("overflowX") == "auto"
                  and o01.get("parentScrollable") is True
                  and o01.get("docOverflow") == 0,
                  o01)
            observations["o01_320"] = o01
        if width in (1440, 390):
            shot(f"dream-{vp}-history")
        go(BASE + "/web/#/memory")
        wait_app()
        wait_js("!!document.querySelector('[data-memory-diagnostics]')", 12)
        click_sel("[data-memory-diagnostics] summary")
        time.sleep(0.35)
        diag = js("(document.querySelector('[data-memory-diagnostics]')||{}).innerText || ''")
        check(f"bu.dream.{vp}.memory_diagnostics",
              "Диагностика / расширенный режим" in diag and "Факты:" in diag
              and "Убеждения активные:" in diag, diag[:500])
        if width in (1440, 390):
            shot(f"memory-diagnostics-{vp}")
        errs = js("window.__buErrors || []") or []
        c_errs = js("window.__buConsoleErrors || []") or []
        check(f"bu.dream.{vp}.no_errors", not errs, errs[:3])
        observations.setdefault("console_errors", []).extend(
            [{"viewport": vp, "error": str(x)} for x in c_errs[:3]])

    # ── 6. Combined seam routing + reload + scope switch ─────────────
    set_size(1280, 900)
    set_storage(owner, CHAT_A)
    go(BASE + "/web/#/shop")
    wait_shop()
    js("window.__adminbotVm.navigateTo('#/ai/prompts')")
    time.sleep(1.4)
    check("bu.seam.prompt_hub",
          js("!!document.querySelector('[data-prompt-library-grid], [data-prompt-library-modules], [data-config-search]')"))
    open_prompt(KEY)
    time.sleep(0.8)
    check("bu.seam.prompt_editor",
          js("!!document.querySelector('[data-prompt-editor] [data-pv-key]')"))
    for route, sel in (("#/permsoc", "[data-config-search] input"),
                       ("#/modules/sleep/history", "#module-history-filter"),
                       ("#/memory", "[data-memory-diagnostics]"),
                       ("#/", "[data-status-sleep]"),
                       ("#/shop", "[data-shop-products]")):
        js("window.__adminbotVm.navigateTo(%s)" % json.dumps(route))
        ok = wait_js("!!document.querySelector(%s)" % json.dumps(sel), 12)
        check(f"bu.seam.route_{route}", ok, route)
    check("bu.seam.back_shop_no_overlay",
          js("document.querySelectorAll('[data-shop-product]').length") == 6
          and js("document.querySelectorAll('[data-shop-checkout]').length") == 0
          and js("document.querySelectorAll('[data-pv-panel]').length") == 0)
    go(BASE + "/web/#/shop")
    wait_shop()
    check("bu.seam.reload_shop",
          js("document.querySelectorAll('[data-shop-product]').length") == 6)
    # scope switch prompt to chat P1 own
    set_storage(owner, CHAT_A)
    go(BASE + "/web/#/")
    wait_app()
    open_prompt(KEY)
    time.sleep(1.0)
    pick_scope("Учебный чат 1")
    wait_js("(document.querySelector('[data-pv-state]')||{}).textContent && document.querySelector('[data-pv-state]').textContent.includes('Действует собственная версия чата')", 12)
    time.sleep(0.4)
    ps = prompt_snapshot()
    check("bu.seam.scope_switch_p1",
          ps.get("text") == LOCAL and ps.get("activeChat") == P1,
          {"chat": ps.get("activeChat"), "state": ps.get("state")})
    shot("combined-seam-prompt-p1")
    errs = js("window.__buErrors || []") or []
    check("bu.seam.no_page_errors", not errs, errs[:3])
    observations["console_errors"] = observations.get("console_errors", [])

    total = len(checks)
    passed = sum(1 for c in checks if c["ok"])
    failed = [c for c in checks if not c["ok"]]
    out = {
        "tool": "independent MCP Browser Use browser_exec, own Chromium (not Playwright), local isolated real candidate app stand",
        "not_official_client": True,
        "candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
        "candidate_tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        "version": "2.58.354",
        "viewports": ["1440x900", "1280x900", "390x844", "320x640"],
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "checks_total": total,
        "checks_passed": passed,
        "checks_failed": failed,
        "screenshots": screenshots,
        "screenshots_count": len(screenshots),
        "observations": observations,
        "checks": checks,
    }
    (JSON_DIR / "browseruse_checks.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (CHECKS_DIR / "browseruse.txt").write_text(
        f"checks_total={total} passed={passed} failed={len(failed)} "
        f"png={len(screenshots)}\n"
        + "".join(f"FAIL {c['check']}: {str(c['detail'])[:500]}\n" for c in failed),
        encoding="utf-8")
    (RAW / "browseruse-log.txt").write_text(
        json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "total": total, "passed": passed, "failed": len(failed),
        "png": len(screenshots),
        "failures": [c["check"] for c in failed],
    }, ensure_ascii=False))
    return out


result = bu_main()
