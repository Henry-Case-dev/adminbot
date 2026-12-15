"""Independent MCP Browser Use (browser_exec own Chromium) checks.

Executed *inside* the MCP browser-use session via browser_exec; not Playwright.
Helpers (new_tab/goto_url/js/cdp/capture_screenshot/etc.) are provided by the
browser_exec namespace.  Drives the same real isolated stand on port 47987
(see scripts/stand.py) and writes independent JSON/PNG/raw files to the
evidence package.
"""
import json
import os
import time
import urllib.request
from pathlib import Path

META_PATH = "/tmp/opencode/shop-scl-f1/stand-bu/meta.json"
BASE = "http://127.0.0.1:47987"
OUT = Path("/scratch/worktrees/b09e23f3a1543f6e/SHOP-CHECKOUT-UX-LIFECYCLE-VISUAL-F1/evidence/shop-checkout-ux-lifecycle-visual-f1")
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
)


def bu_main():
    checks = []
    captured = {}
    log = []
    screenshots = []
    meta = json.load(open(META_PATH, encoding="utf-8"))
    init_data = meta["init_data"]
    init_other = meta["init_data_other"]

    def check(name, cond, detail=None):
        ok = bool(cond)
        checks.append({"check": name, "ok": ok,
                       "detail": None if ok else detail})
        if not ok:
            print("FAIL", name, str(detail)[:500], flush=True)
        return ok

    def log_event(kind, **data):
        log.append({"at": time.time(), "kind": kind, **data})

    def forbid(text):
        value = str(text or "")
        for token in FORBIDDEN:
            if token in value:
                return token
        return None

    def set_timezone(tz):
        try:
            cdp("Emulation.setTimezoneOverride", timezoneId=tz)
            return True
        except Exception as exc:
            log_event("timezone_error", error=str(exc)[:200])
            return False

    def set_size(width, height):
        cdp("Emulation.setDeviceMetricsOverride", width=int(width),
            height=int(height), deviceScaleFactor=1,
            mobile=bool(width < 500))
        time.sleep(0.2)

    def wait_js(expr, timeout=10.0):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if js(expr):
                    return True
            except Exception:
                pass
            time.sleep(0.15)
        return False

    def go(url):
        goto_url(url)
        try:
            wait_for_load(timeout=15.0)
        except Exception:
            pass
        time.sleep(0.5)

    def shot(name, full=False):
        path = PNG / f"bu-{name}.png"
        capture_screenshot(str(path), full=bool(full))
        screenshots.append(path.name)
        log_event("screenshot", path=path.name)
        return path

    def set_storage(init_value):
        go(BASE + "/__stand__/blank")
        js("localStorage.setItem('adminbot.active_chat_id',"
           "'-1005778012842');"
           f"sessionStorage.setItem('adminbot.initData', {json.dumps(init_value)});"
           "'ok'")
        log_event("storage_set", user=("buyer" if init_value == init_data
                                       else "other"))

    def api_get(path):
        with urllib.request.urlopen(BASE + path, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def api_post(path, body):
        req = urllib.request.Request(
            BASE + path, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def body_text():
        return js("document.body.innerText || ''")

    def click_sel(sel):
        return js(f"(() => {{ const e=document.querySelector("
                  f"{json.dumps(sel)}); if(!e) return false; e.click(); "
                  f"return true; }})()")

    def fill_text(sel, value):
        return js(f"""(() => {{
          const e = document.querySelector({json.dumps(sel)});
          if (!e) return false;
          const proto = e.tagName === 'TEXTAREA'
            ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
          const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
          setter.call(e, {json.dumps(value)});
          e.dispatchEvent(new Event('input', {{bubbles: true}}));
          return true;
        }})()""")

    def modal_snapshot():
        return js("""(() => {
          const m = document.querySelector('[data-shop-checkout]');
          if (!m) return null;
          const t = (sel) => {
            const e = m.querySelector(sel);
            return e ? (e.innerText || '').trim() : '';
          };
          const val = (sel) => {
            const e = m.querySelector(sel);
            return e ? (e.value || '') : null;
          };
          const cta = m.querySelector('[data-shop-confirm]');
          const cancel = m.querySelector('.shop-modal__foot .btn-ghost');
          return {
            title: t('.shop-modal__title'),
            sub: t('.shop-modal__sub'),
            howto: t('[data-shop-howto]'),
            examples: t('[data-shop-examples]'),
            next_step: t('[data-shop-next-step]'),
            summary: t('[data-shop-summary]'),
            cta: cta ? cta.innerText.trim() : '',
            cta_disabled: cta ? !!cta.disabled : null,
            cancel: cancel ? cancel.innerText.trim() : '',
            intake_preview: t('[data-shop-intake-preview]'),
            intake_error: t('[data-shop-intake-error]'),
            whole: m.innerText,
            prompt_value: val('[data-shop-target-prompt]'),
            personality_value: val('[data-shop-personality-text]'),
          };
        })()""")

    def metrics():
        return js("""(() => {
          const doc = document.documentElement;
          const off = [], clip = [];
          document.querySelectorAll('button, a, input, select, textarea',
            ).forEach((el) => {
            if (el.checkVisibility && !el.checkVisibility(
                {checkOpacity: true, checkVisibilityCSS: true})) return;
            if (el.closest('[aria-hidden="true"]')) return;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden'
                || Number(cs.opacity) === 0) return;
            const r = el.getBoundingClientRect();
            if (r.width > 0 && r.height > 0
                && (r.left < -1 || r.right > window.innerWidth + 1)) {
              off.push({text: (el.innerText||'').slice(0,40),
                        left: Math.round(r.left), right: Math.round(r.right)});
            }
            if (el.scrollWidth > el.clientWidth + 1
                && cs.overflowX !== 'visible') {
              clip.push({text: (el.innerText||'').slice(0,40),
                         sw: el.scrollWidth, cw: el.clientWidth});
            }
          });
          return {
            overflow: doc.scrollWidth - doc.clientWidth,
            offscreen: off, clipped: clip,
            errors: Array.isArray(window.__buErrors)
              ? window.__buErrors.slice(0,5) : null,
          };
        })()""")

    def contrast():
        return js("""(() => {
          function parse(c) {
            const m = c.match(/rgba?\\(([^)]+)\\)/);
            if (!m) return null;
            const p = m[1].split(',').map(x => parseFloat(x.trim()));
            return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1};
          }
          function lum(c) {
            const f = v => { v /= 255; return v <= 0.03928 ?
              v/12.92 : Math.pow((v+0.055)/1.055, 2.4); };
            return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b);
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
          const sels = ['[data-shop-intro]', '.shop-card__title',
            '.shop-card__desc', '.shop-card__price', '.shop-modal__sub',
            '[data-shop-howto]', '[data-shop-next-step]',
            '[data-shop-summary] strong'];
          const out = [];
          for (const sel of sels) {
            document.querySelectorAll(sel).forEach((el) => {
              const s = getComputedStyle(el);
              const fg = parse(s.color), bg = bgOf(el);
              if (!fg) return;
              const l1 = lum(fg), l2 = lum(bg);
              out.push({selector: sel, text: (el.innerText||'').slice(0,50),
                fontSize: parseFloat(s.fontSize),
                contrast: Math.round(((Math.max(l1,l2)+0.05)/
                  (Math.min(l1,l2)+0.05))*100)/100});
            });
          }
          return out;
        })()""")

    # Find or open our own tab and attach error listener before navigation.
    tabs = list_tabs(include_chrome=False)
    own = None
    for item in tabs:
        if "127.0.0.1:47987" in str(item.get("url") or ""):
            own = item
            break
    if own is None:
        tab_id = new_tab(BASE + "/__stand__/blank")
    else:
        switch_tab(own.get("target_id") or own.get("tab_id") or own)
        tab_id = own.get("target_id")
    log_event("tab_ready", tab_id=str(tab_id))
    try:
        cdp("Page.addScriptToEvaluateOnNewDocument",
            source="window.__buErrors=[];"
                   "window.addEventListener('error',function(e){"
                   "window.__buErrors.push('error:'+(e.message||String(e.error)));});"
                   "window.addEventListener('unhandledrejection',function(e){"
                   "window.__buErrors.push('rejection:'+String(e.reason));});")
    except Exception as exc:
        log_event("listener_error", error=str(exc)[:200])
    set_timezone("Asia/Yekaterinburg")
    set_storage(init_data)

    state0 = api_get("/__stand__/state")
    check("bu.stand_candidate",
          state0.get("candidate") == "03a96c7668faac93c9f19e7712f8e3fdf9e83ad5",
          state0.get("candidate"))
    check("bu.stand_tree",
          state0.get("candidate_tree")
          == "69e0e0ccde165f225ffebafa24241d4a2dfa1117",
          state0.get("candidate_tree"))
    captured["stand_identity"] = {
        "candidate": state0.get("candidate"),
        "tree": state0.get("candidate_tree"),
        "seeded": state0.get("seeded"),
    }

    # ── 1) Storefront both surfaces at all three viewports ─────────────
    for surface, path in (("bu-web-admin", "/web/#/shop"),
                          ("bu-miniapp", "/web/shop")):
        for width, height, vp in ((1440, 900, "1440x900"),
                                  (1280, 900, "1280x900"),
                                  (390, 844, "390x844"),
                                  (320, 640, "320x640")):
            set_size(width, height)
            go(BASE + path)
            ok_products = wait_js(
                "document.querySelectorAll('[data-shop-product]').length===6",
                12)
            check(f"{surface}.{vp}.products_six", ok_products,
                  js("document.body.innerText.slice(0,500)"))
            txt = body_text()
            check(f"{surface}.{vp}.intro",
                  "Здесь можно временно изменить мой характер" in txt
                  and "Выбери услугу и опиши" in txt, txt[:600])
            check(f"{surface}.{vp}.no_forbidden", forbid(txt) is None,
                  forbid(txt))
            # API cross-check card explainers and server prices
            api = js("""(async () => {
              const r = await fetch('/api/shop/catalog', {
                headers: {'X-Telegram-Init-Data':
                  sessionStorage.getItem('adminbot.initData'),
                  'X-Chat-Id': '-1005778012842'}});
              return await r.json();
            })()""")
            captured[f"{surface}.{vp}.catalog_products"] = [
                {k: p.get(k) for k in ("key", "title", "explainer",
                                       "storefront_price_label", "how_to")}
                for p in api.get("products", [])]
            for prod in api.get("products", []):
                key = prod["key"]
                card = js(
                    "(() => { const e=document.querySelector("
                    f"'[data-shop-product=\"{key}\"]'); return e ? "
                    "e.innerText : ''; })()")
                check(f"{surface}.{vp}.card.{key}.explainer",
                      prod["explainer"] in card,
                      {"expected": prod["explainer"], "card": card[:400]})
                check(f"{surface}.{vp}.card.{key}.price",
                      prod["storefront_price_label"] in card,
                      {"expected": prod["storefront_price_label"],
                       "card": card[:300]})
            mod_card = js(
                "document.querySelector('[data-shop-product=\"moderation\"]').innerText")
            check(f"{surface}.{vp}.moderation_conditions",
                  "Бесплатно до 1 дня" in mod_card
                  and "Бесплатно до 3 дней" in mod_card
                  and "321 ★" in mod_card, mod_card[:900])
            bal = js(
                "document.querySelector('[data-shop-balance]').innerText")
            check(f"{surface}.{vp}.balance_free_limit",
                  "Бесплатных сегодня: 2" in bal, bal)
            met = metrics()
            check(f"{surface}.{vp}.no_overflow",
                  met["overflow"] <= 1, met["overflow"])
            check(f"{surface}.{vp}.no_offscreen",
                  len(met["offscreen"]) == 0, met["offscreen"][:4])
            check(f"{surface}.{vp}.no_clipped",
                  len(met["clipped"]) == 0, met["clipped"][:4])
            check(f"{surface}.{vp}.no_page_errors",
                  not met["errors"], met["errors"])
            shot(f"{surface}-storefront-{vp}", full=True)
            captured[f"{surface}.{vp}.storefront"] = {
                "intro": js(
                    "document.querySelector('[data-shop-intro]').innerText"),
                "cards": js("""[...document.querySelectorAll(
                  '[data-shop-product]')].map(e => e.innerText)"""),
                "metrics": met,
            }

    # ── 2) Product modals (all products at 1280 admin + 320 miniapp) ───
    specs = {
        "personality": ("Можешь временно изменить мой характер",
                        "Напиши обычным сообщением",
                        "строгий экскурсовод",
                        "Следующее нажатие создаст счёт"),
        "task": ("работать по расписанию или реагировать",
                 "Опиши задачу обычными словами", "напомнить о встрече",
                 "Следующее нажатие создаст счёт"),
        "moderation": ("После оформления участники чата проголосуют",
                       "Назови участника", "замутить на час",
                       "Следующее нажатие проверит описание"),
        "personality_vote": ("В отличие от изменения личности сразу",
                             "Опиши предлагаемую личность",
                             "новый стиль общения",
                             "Следующее нажатие проверит описание"),
        "avatar": ("после окончания срока вернётся прежний аватар",
                   "пришли изображение", "своя картинка на день", ""),
        "image_generation": ("купленные генерации не сгорают",
                             "Промпт здесь не нужен", "пополнить баланс",
                             "Следующее нажатие создаст счёт"),
    }
    for surface, path, width, height, vp in (
            ("bu-web-admin", "/web/#/shop", 1440, 900, "1440x900"),
            ("bu-web-admin", "/web/#/shop", 1280, 900, "1280x900"),
            ("bu-miniapp", "/web/shop", 390, 844, "390x844"),
            ("bu-miniapp", "/web/shop", 320, 640, "320x640")):
        set_size(width, height)
        go(BASE + path)
        wait_js("document.querySelectorAll('[data-shop-product]').length===6",
                12)
        for key, (exp, howto, example, nxt) in specs.items():
            click_sel(f'[data-shop-product="{key}"]')
            wait_js("!!document.querySelector('[data-shop-checkout]')", 6)
            data = modal_snapshot()
            pref = f"{surface}.{vp}.modal.{key}"
            check(f"{pref}.opened", bool(data), "modal not open")
            if not data:
                continue
            check(f"{pref}.explainer",
                  exp in (data["sub"] + data["whole"]), data["sub"])
            check(f"{pref}.howto", howto in data["howto"], data["howto"])
            check(f"{pref}.examples",
                  "Например:" in data["examples"]
                  and example in data["examples"], data["examples"])
            if nxt:
                check(f"{pref}.next_step", nxt in data["next_step"],
                      data["next_step"])
            check(f"{pref}.cancel_button", data["cancel"] == "Отмена",
                  data["cancel"])
            check(f"{pref}.no_forbidden",
                  forbid(data["whole"]) is None, forbid(data["whole"]))
            captured[f"{pref}"] = data
            if key == "moderation":
                # conditions details collapsed until opened
                js("(() => { const s=document.querySelector("
                   "'[data-shop-moderation-conditions] summary'); "
                   "if(s) s.click(); })()")
                time.sleep(0.2)
                data2 = modal_snapshot()
                check(f"{pref}.conditions_expand",
                      "Бесплатно до 1 дня, далее по тарифам"
                      in data2["whole"]
                      and "321 ★" in data2["whole"], data2["whole"][:900])
                captured[f"{pref}.expanded"] = data2
            if key == "personality" and width == 1280:
                click_sel('[data-shop-tier="p3"]')
                time.sleep(0.2)
                d2 = modal_snapshot()
                check(f"{pref}.tier_price_50",
                      "50 ★" in d2["summary"]
                      and "Итоговая стоимость: 50 ★" in d2["next_step"],
                      {"summary": d2["summary"], "next": d2["next_step"]})
                check(f"{pref}.empty_cta_disabled", d2["cta_disabled"],
                      d2["cta"])
                fill_text("[data-shop-personality-text]", "Строгий экскурсовод")
                time.sleep(0.2)
                check(f"{pref}.typed_cta_enabled",
                      not modal_snapshot()["cta_disabled"], "still disabled")
                shot(f"{surface}-modal-personality-{vp}", full=False)
            if key == "image_generation":
                probe = {
                    "howto": data["howto"],
                    "has_prompt_textarea":
                        js("!!document.querySelector("
                           "'[data-shop-target-prompt]')"),
                    "cta": data["cta"],
                    "cta_disabled_empty": data["cta_disabled"],
                    "next_step": data["next_step"],
                }
                captured[f"{pref}.verified"] = probe
                check(f"{pref}.pack_size_5",
                      "5 генераций в пакете" in data["whole"],
                      data["whole"][:400])
                check(f"{pref}.price_40", "40 ★" in data["summary"],
                      data["summary"])
                check(f"{pref}.no_prompt_field",
                      not probe["has_prompt_textarea"]
                      and "Что нарисовать" not in data["whole"],
                      probe)
                check(f"{pref}.cta_enabled_without_prompt",
                      data["cta_disabled"] is False,
                      data["cta"])
                check(f"{pref}.next_step_invoice_40",
                      "Следующее нажатие создаст счёт" in data["next_step"]
                      and "40 ★" in data["next_step"],
                      data["next_step"])
                shot(f"{surface}-modal-image_generation-{vp}", full=False)
            if key == "avatar":
                check(f"{pref}.all_chats",
                      "Аватар меняется во всех чатах." in data["whole"],
                      data["whole"][:300])
                check(f"{pref}.cta_photo_disabled",
                      data["cta_disabled"] and "Пришлите фото" in data["cta"],
                      data["cta"])
            if key == "moderation":
                shot(f"{surface}-modal-moderation-{vp}", full=False)
            # close via footer Cancel
            click_sel(".shop-modal__foot .btn-ghost")
            wait_js("!document.querySelector('[data-shop-checkout]')", 5)
            check(f"{pref}.cancel_closes",
                  not js("!!document.querySelector('[data-shop-checkout]')"),
                  "modal stayed open")

    # ── 3) Moderation real preview + stale? (on admin 1280) ────────────
    set_size(1280, 900)
    go(BASE + "/web/#/shop")
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
    click_sel('[data-shop-product="moderation"]')
    wait_js("!!document.querySelector('[data-shop-checkout]')", 6)
    fill_text("[data-shop-moderation-text]", "Замутить Лёху на час")
    click_sel("[data-shop-confirm]")
    ok_preview = wait_js(
        "!!document.querySelector('[data-shop-intake-preview]')", 12)
    check("bu.moderation_preview_rendered", ok_preview,
          modal_snapshot())
    if ok_preview:
        pv = modal_snapshot()
        captured["bu.moderation_preview"] = pv
        check("bu.moderation_preview_conditions",
              "Замутить" in pv["intake_preview"].lower()
              or "мут" in pv["intake_preview"].lower(),
              pv["intake_preview"])
        check("bu.moderation_preview_cost",
              "Бесплатно" in pv["intake_preview"]
              or "Стоимость" in pv["intake_preview"],
              pv["intake_preview"])
        check("bu.moderation_preview_next",
              "Следующее нажатие создаст заказ" in pv["next_step"],
              pv["next_step"])
        check("bu.moderation_preview_no_forbidden",
              forbid(pv["whole"]) is None, forbid(pv["whole"]))
        shot("bu-web-admin-moderation-preview-1280x900", full=False)
    click_sel(".shop-modal__foot .btn-ghost")
    wait_js("!document.querySelector('[data-shop-checkout]')", 5)

    # ── 4) Active and orders at 3 sizes both surfaces ──────────────────
    for surface, path in (("bu-web-admin", "/web/#/shop"),
                          ("bu-miniapp", "/web/shop")):
        for width, height, vp in ((1440, 900, "1440x900"),
                                  (1280, 900, "1280x900"),
                                  (390, 844, "390x844"),
                                  (320, 640, "320x640")):
            set_size(width, height)
            go(BASE + path)
            wait_js("document.querySelectorAll('[data-shop-product]').length===6",
                    12)
            api_orders = js("""(async () => {
              const r = await fetch('/api/shop/orders', {
                headers: {'X-Telegram-Init-Data':
                  sessionStorage.getItem('adminbot.initData')}});
              return await r.json();
            })()""")
            orders = api_orders.get("orders", [])
            active_api = [o for o in orders if o.get("active")]
            click_sel('[data-shop-tab="active"]')
            wait_js("!!document.querySelector('[data-shop-active]')", 8)
            time.sleep(0.3)
            active_dom = js("""[...document.querySelectorAll(
              '[data-shop-active-order]')].map(e => ({
                id: e.getAttribute('data-shop-active-order'),
                text: e.innerText,
                cancel_buttons: [...e.querySelectorAll(
                  '[data-shop-order-cancel]')].map(b => ({
                    label: b.innerText.trim(),
                    kind: b.getAttribute('data-shop-cancel-kind') || '',
                    disabled: !!b.disabled})),
              }))""")
            rows = [r["text"] for r in active_dom]
            pref = f"{surface}.{vp}.active"
            check(f"{pref}.count_matches", len(rows) == len(active_api),
                  {"rows": len(rows), "api": len(active_api)})
            joined = "\n".join(rows)
            check(f"{pref}.no_forbidden", forbid(joined) is None,
                  forbid(joined))
            for entry in active_api:
                detail = entry.get("detail") or ""
                if detail:
                    check(f"{pref}.detail_{detail[:12]}",
                          detail in joined,
                          {"expected": detail, "rows": joined[:1600]})
            check(f"{pref}.scope_labels",
                  "Чат: Тестовая" in joined
                  and "Чат: Семейный чат" in joined
                  and "Во всех чатах" in joined, joined[:1200])
            check(f"{pref}.single_date_per_row",
                  all(r.count("Действует до") <= 1
                      and r.count("осталось") <= 1 for r in rows),
                  rows)
            check(f"{pref}.status_labels",
                  "Действует" in joined and "Идёт голосование" in joined,
                  joined[:800])
            check(f"{pref}.no_completed_in_active",
                  "Выполнено" not in joined, joined[:1200])
            check(f"{pref}.hidden_expired_stopped_replaced",
                  all(x not in joined for x in (
                      "Василиса Премудрая", "Робот-учитель",
                      "Старый сторож")), joined[:1600])
            active_by_id = {o.get("order_id"): o for o in active_api}
            cancel_expected = [o for o in active_api
                               if o.get("can_cancel")]
            check(f"{pref}.cancel_controls_bound",
                  sum(len(r["cancel_buttons"]) for r in active_dom)
                  == len(cancel_expected)
                  and all(
                      len(next((r for r in active_dom
                                if r["id"] == o["order_id"]),
                               {"cancel_buttons": []})["cancel_buttons"])
                      == 1
                      and next(
                          r for r in active_dom
                          if r["id"] == o["order_id"]
                      )["cancel_buttons"][0]["label"]
                      == (o.get("cancel_label") or "")
                      and next(
                          r for r in active_dom
                          if r["id"] == o["order_id"]
                      )["cancel_buttons"][0]["kind"]
                      == (o.get("cancel_kind") or "")
                      for o in cancel_expected)
                  and all(
                      not r["cancel_buttons"]
                      for r in active_dom
                      if active_by_id.get(r["id"], {}).get("can_cancel")
                      is not True),
                  {"expected": [(o.get("order_id"), o.get("cancel_label"),
                                 o.get("cancel_kind"))
                                for o in cancel_expected],
                   "dom": active_dom})
            state_votes = api_get("/__stand__/state")
            seeded_now = state_votes.get("seeded") or {}
            vote = next((v for v in state_votes.get("votes", [])
                         if v.get("order_id") == seeded_now.get("vote_open")),
                        None)
            vote_order = next((o for o in active_api
                               if o.get("order_id")
                               == seeded_now.get("vote_open")), None)
            if vote_order is not None:
                from datetime import datetime as _dt, timezone as _tz
                until = vote_order.get("active_until") or ""
                closes = _dt.fromtimestamp(int(vote["closes_at"]),
                                           tz=_tz.utc) if vote else None
                check(f"{pref}.vote_active_until_closes_at",
                      vote is not None and closes is not None and until
                      and abs((_dt.fromisoformat(
                          until.replace("Z", "+00:00")) - closes
                              ).total_seconds()) < 1.5
                      and vote["closes_at"] - vote["created_at"] == 600,
                      {"vote": vote, "until": until})
                vote_row = next((r["text"] for r in active_dom
                                 if r["id"] == seeded_now.get("vote_open")),
                                "")
                import re as _re
                mm = _re.search(r"Осталось\s+(\d+)\s+мин", vote_row)
                mins = int(mm.group(1)) if mm else -1
                check(f"{pref}.vote_countdown_minutes",
                      "Идёт голосование" in vote_row
                      and "Осталось" in vote_row
                      and 1 <= mins <= 15
                      and not _re.search(r"\d+\s+ч", vote_row)
                      and not _re.search(r"\d+\s+дн", vote_row), vote_row)
                captured["bu.vote_countdown"] = {
                    "vote": vote, "until": until, "row": vote_row}
            met = metrics()
            check(f"{pref}.no_overflow", met["overflow"] <= 1,
                  met["overflow"])
            check(f"{pref}.no_offscreen", len(met["offscreen"]) == 0,
                  met["offscreen"][:4])
            check(f"{pref}.no_page_errors", not met["errors"],
                  met["errors"])
            captured[f"{pref}"] = {
                "rows": rows,
                "active_dom": active_dom,
                "api_active": [
                    {k: o.get(k) for k in (
                        "product_key", "detail", "active_state",
                        "active_until", "scope", "status_label",
                        "can_cancel", "cancel_kind", "cancel_label")}
                    for o in active_api],
            }
            shot(f"{surface}-active-{vp}", full=True)

            click_sel('[data-shop-tab="orders"]')
            wait_js("!!document.querySelector('[data-shop-orders]')", 8)
            time.sleep(0.3)
            order_dom = js("""[...document.querySelectorAll(
              '[data-shop-order]')].map(e => ({
                id: e.getAttribute('data-shop-order'),
                text: e.innerText}))""")
            order_rows = [r["text"] for r in order_dom]
            pref_o = f"{surface}.{vp}.orders"
            check(f"{pref_o}.count",
                  len(order_rows) == len([
                      o for o in orders
                      if o.get("display_status") not in ("draft", "quoted")]),
                  {"rows": len(order_rows), "api": len(orders)})
            otext = "\n".join(order_rows)
            check(f"{pref_o}.no_forbidden", forbid(otext) is None,
                  forbid(otext))
            for entry in orders:
                detail = entry.get("detail") or ""
                if detail:
                    check(f"{pref_o}.detail_{detail[:12]}",
                          detail in otext,
                          {"expected": detail, "text": otext[:1800]})
            rows_by_id = {r["id"]: r["text"] for r in order_dom}
            for entry in orders:
                oid = entry.get("order_id")
                rtext = rows_by_id.get(oid, "")
                expected_label = entry.get("status_label") or ""
                if oid in rows_by_id and entry.get("product_key") in (
                        "personality", "task", "moderation", "avatar",
                        "personality_vote", "image_generation"):
                    check(f"{pref_o}.status_label_{oid[:8]}",
                          expected_label in rtext,
                          {"expected": expected_label, "row": rtext[:300]})
                if entry.get("active"):
                    check(f"{pref_o}.active_not_completed_{oid[:8]}",
                          "Выполнено" not in rtext,
                          {"order": entry, "row": rtext[:300]})
            seeded_o = (api_get("/__stand__/state").get("seeded") or {})
            check(f"{pref_o}.truthful_terminal_labels",
                  "Отменено" in rows_by_id.get(
                      seeded_o.get("personality_stopped", ""), "")
                  and "Заменена новой услугой" in rows_by_id.get(
                      seeded_o.get("personality_replaced_old", ""), "")
                  and "Выполнено" in rows_by_id.get(
                      seeded_o.get("personality_expired", ""), ""),
                  {k: rows_by_id.get(seeded_o.get(k, ""), "")
                   for k in ("personality_stopped",
                             "personality_replaced_old",
                             "personality_expired")})
            captured[f"{pref_o}.verified"] = {
                "rows": order_rows,
                "api": [
                    {k: o.get(k) for k in (
                        "product_key", "detail", "display_status",
                        "status_label", "active", "active_state")}
                    for o in orders],
            }
            met = metrics()
            check(f"{pref_o}.no_overflow", met["overflow"] <= 1,
                  met["overflow"])
            check(f"{pref_o}.no_page_errors", not met["errors"],
                  met["errors"])
            if width in (1440, 1280) or (
                    surface == "bu-miniapp" and width in (390, 320)):
                shot(f"{surface}-orders-{vp}", full=True)

    # ── 5) Config variation follows server ─────────────────────────────
    set_size(1280, 900)
    go(BASE + "/web/#/shop")
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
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
            {"tier_id": "a1", "name": "2 часа", "duration_seconds": 7200,
             "price_xtr": 7},
            {"tier_id": "a2", "name": "2 дня", "duration_seconds": 172800,
             "price_xtr": 19},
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
    api_post("/__stand__/config", {"set": new_vals})
    go(BASE + "/web/?cfg=" + str(int(time.time())) + "#/shop")
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
    txt2 = body_text()
    check("bu.config.task_777", "777 ★" in txt2, txt2[:1500])
    check("bu.config.personality_tiers",
          "30 минут" in txt2 and "111 ★" in txt2
          and "333 ★" in txt2, txt2[:1500])
    check("bu.config.avatar_tiers",
          "2 часа" in txt2 and "19 ★" in txt2, txt2[:1500])
    check("bu.config.vote_65", "65 ★" in txt2, txt2[:1200])
    check("bu.config.image_160", "160 ★" in txt2, txt2[:1200])
    check("bu.config.free_daily_4", "Бесплатных сегодня: 4" in txt2,
          txt2[:1200])
    check("bu.config.mute_2_days", "Бесплатно до 2 дней" in txt2,
          txt2[:1500])
    check("bu.config.media_1_day", "Бесплатно до 1 дня" in txt2,
          txt2[:1500])
    check("bu.config.unban_456", "456 ★" in txt2, txt2[:1500])
    check("bu.config.moderation_tiers",
          "Два часа" in txt2 and "44 ★" in txt2
          and "Три дня" in txt2 and "222 ★" in txt2, txt2[:2000])
    task_card = js(
        "document.querySelector('[data-shop-product=\"task\"]').innerText")
    check("bu.config.old_task_100_gone", "100 ★" not in task_card, task_card)
    click_sel('[data-shop-product="image_generation"]')
    wait_js("!!document.querySelector('[data-shop-checkout]')", 6)
    pack_modal = modal_snapshot()
    check("bu.config.pack_modal_8",
          "8 генераций в пакете" in pack_modal["whole"]
          and "160 ★" in pack_modal["summary"],
          pack_modal["whole"][:500])
    captured["bu.config_variation"] = {
        "body_head": txt2[:3000], "pack_modal": pack_modal}
    shot("bu-web-admin-config-variation-1280x900", full=True)
    click_sel(".shop-modal__foot .btn-ghost")
    # restore initial config from meta
    api_post("/__stand__/config", {"set": meta["initial_values"]})
    go(BASE + "/web/?restore=" + str(int(time.time())) + "#/shop")
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
    check("bu.config.restored",
          "100 ★" in body_text() and "321 ★" in body_text(),
          body_text()[:1000])

    # ── 6) Empty state with real second user ───────────────────────────
    set_size(390, 844)
    set_storage(init_other)
    go(BASE + "/web/shop")
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
    click_sel('[data-shop-tab="orders"]')
    wait_js("!!document.querySelector('[data-shop-orders-empty]')", 8)
    check("bu.empty.orders",
          "Покупок пока нет" in js(
              "document.querySelector('[data-shop-orders-empty]').innerText"),
          js("document.body.innerText.slice(0,500)"))
    click_sel('[data-shop-tab="active"]')
    wait_js("!!document.querySelector('[data-shop-active-empty]')", 8)
    check("bu.empty.active",
          "Активных действий пока нет" in js(
              "document.querySelector('[data-shop-active-empty]').innerText"),
          js("document.body.innerText.slice(0,500)"))
    shot("bu-miniapp-empty-390x844", full=True)
    set_storage(init_data)

    # ── 7) Error state (transport boundary) ────────────────────────────
    api_post("/__stand__/controls", {"fail_orders": True})
    go(BASE + "/web/shop?err=" + str(int(time.time())))
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
    click_sel('[data-shop-tab="orders"]')
    wait_js("!!document.querySelector('[data-shop-orders-error]')", 8)
    err_text = js(
        "document.querySelector('[data-shop-orders]').innerText")
    check("bu.error.orders_human",
          "Не удалось" in err_text or "неизвестен" in err_text,
          err_text[:500])
    check("bu.error.orders_no_forbidden", forbid(err_text) is None,
          forbid(err_text))
    shot("bu-miniapp-orders-error-390x844", full=True)
    api_post("/__stand__/controls", {"fail_orders": False})

    # ── 8) Accessibility basic ─────────────────────────────────────────
    set_size(1280, 900)
    go(BASE + "/web/#/shop")
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
    roles = js("""(() => ({
      tabs: [...document.querySelectorAll('[data-shop-tab]')]
        .map(b => ({role: b.getAttribute('role'),
                    selected: b.getAttribute('aria-selected')})),
      productButtons: [...document.querySelectorAll('[data-shop-product]')]
        .map(b => ({tag: b.tagName, type: b.getAttribute('type')})),
    }))()""")
    check("bu.a11y.tabs_roles",
          len(roles["tabs"]) == 3
          and all(t["role"] == "tab" and t["selected"] is not None
                  for t in roles["tabs"]), roles)
    check("bu.a11y.product_buttons",
          all(b["tag"] == "BUTTON" and b["type"] == "button"
              for b in roles["productButtons"]), roles["productButtons"])
    click_sel('[data-shop-product="personality"]')
    wait_js("!!document.querySelector('[data-shop-checkout]')", 6)
    modal_aria = js("""(() => {
      const m = document.querySelector('[data-shop-checkout]');
      const ta = m.querySelector('textarea');
      return {role: m.getAttribute('role'),
              modal: m.getAttribute('aria-modal'),
              label: m.getAttribute('aria-label'),
              closeAria: (m.querySelector('.shop-modal__close')||{})
                .getAttribute('aria-label'),
              taId: ta ? ta.id : ''};
    })()""")
    check("bu.a11y.modal_semantics",
          modal_aria["role"] == "dialog"
          and modal_aria["modal"] == "true"
          and "Оформление" in (modal_aria["label"] or "")
          and modal_aria["closeAria"] == "Закрыть", modal_aria)
    contrast_vals = contrast()
    captured["bu.a11y.contrast"] = contrast_vals
    low = [c for c in contrast_vals if c["contrast"] < 4.5
           and c["fontSize"] < 18]
    check("bu.a11y.contrast", len(low) == 0, low[:8])
    press_key("Escape")
    wait_js("!document.querySelector('[data-shop-checkout]')", 5)
    check("bu.a11y.esc_closes",
          not js("!!document.querySelector('[data-shop-checkout]')"),
          "modal open after Esc")

    # ── 9) Real paid purchase click (invoice + order created) ──────────
    before = api_get("/__stand__/state")
    click_sel('[data-shop-product="personality"]')
    wait_js("!!document.querySelector('[data-shop-checkout]')", 6)
    click_sel('[data-shop-tier="p3"]')
    time.sleep(0.2)
    fill_text("[data-shop-personality-text]", "Тестовый экскурсовод")
    time.sleep(0.2)
    note = modal_snapshot()["next_step"]
    click_sel("[data-shop-confirm]")
    wait_js("!document.querySelector('[data-shop-checkout]')", 8)
    time.sleep(0.5)
    after = api_get("/__stand__/state")
    new_orders = [o for o in after["orders"]
                  if o["order_id"] not in
                  {x["order_id"] for x in before["orders"]}]
    check("bu.purchase.invoice_created",
          after["invoices_count"] == before["invoices_count"] + 1,
          [before["invoices_count"], after["invoices_count"]])
    check("bu.purchase.order_created",
          len(new_orders) == 1
          and new_orders[0]["status"] == "awaiting_payment",
          new_orders)
    check("bu.purchase.next_step_truthful",
          "создаст счёт" in note and "50 ★" in note, note)
    captured["bu.purchase"] = {
        "next_step": note, "new_orders": new_orders,
        "invoices_before_after": [before["invoices_count"],
                                  after["invoices_count"]],
    }
    shot("bu-web-admin-after-purchase-1280x900", full=True)

    # ── 9b) Real image package purchase (no prompt) ─────────────────────
    pre_img = api_get("/__stand__/state")
    pre_img_ids = {o["order_id"] for o in pre_img["orders"]}
    go(BASE + "/web/?img=" + str(int(time.time())) + "#/shop")
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
    click_sel('[data-shop-product="image_generation"]')
    wait_js("!!document.querySelector('[data-shop-checkout]')", 6)
    img_modal = modal_snapshot()
    check("bu.image_purchase.no_prompt_field",
          not js("!!document.querySelector('[data-shop-target-prompt]')")
          and "Что нарисовать" not in img_modal["whole"],
          img_modal["whole"][:700])
    check("bu.image_purchase.cta_enabled",
          img_modal["cta_disabled"] is False, img_modal["cta"])
    check("bu.image_purchase.next_step_40",
          "Следующее нажатие создаст счёт" in img_modal["next_step"]
          and "40 ★" in img_modal["next_step"], img_modal["next_step"])
    click_sel("[data-shop-confirm]")
    time.sleep(1.4)
    post_img = api_get("/__stand__/state")
    new_img_orders = [o for o in post_img["orders"]
                      if o["order_id"] not in pre_img_ids]
    check("bu.image_purchase.invoice_created",
          post_img["invoices_count"] == pre_img["invoices_count"] + 1,
          [pre_img["invoices_count"], post_img["invoices_count"]])
    check("bu.image_purchase.order_created_no_prompt",
          len(new_img_orders) == 1
          and new_img_orders[0]["product_key"] == "image_generation"
          and new_img_orders[0]["status"] == "awaiting_payment"
          and not (new_img_orders[0].get("quote_terms") or {}).get("target")
          and "resume_prompt" not in json.dumps(
              new_img_orders[0].get("quote_terms") or {}),
          new_img_orders)
    captured["bu.image_purchase"] = {
        "cta": img_modal["cta"], "next_step": img_modal["next_step"],
        "new_orders": new_img_orders,
        "invoices_before_after": [pre_img["invoices_count"],
                                  post_img["invoices_count"]],
    }
    shot("bu-web-admin-image-pack-purchase-1280x900", full=True)

    # ── 10) Web/Mini App obligation cancel/stop controls ────────────────
    set_size(1280, 900)
    go(BASE + "/web/#/shop?cancel=" + str(int(time.time())))
    wait_js("document.querySelectorAll('[data-shop-product]').length===6", 12)
    click_sel('[data-shop-tab="active"]')
    wait_js("!!document.querySelector('[data-shop-active]')", 8)
    time.sleep(0.3)
    js("window.__buDialogs=[]; window.__buConfirmAccept=false; "
       "window.confirm=function(m){window.__buDialogs.push(String(m)); "
       "return !!window.__buConfirmAccept;};")
    pre_cancel_state = api_get("/__stand__/state")
    seed_c = pre_cancel_state.get("seeded") or {}
    p_a_id = seed_c.get("personality_chat_a", "")
    p_b_id = seed_c.get("personality_chat_b", "")
    task_id = seed_c.get("task_active", "")
    avatar_id = seed_c.get("avatar_active", "")
    pre_effect_calls = len(pre_cancel_state.get("effect_cancel_calls") or [])
    pre_orders_js = js("""(async () => {
      const r = await fetch('/api/shop/orders', {
        headers: {'X-Telegram-Init-Data':
          sessionStorage.getItem('adminbot.initData')}});
      return await r.json();
    })()""")
    pre_active_ids = sorted(o["order_id"]
                            for o in pre_orders_js.get("orders", [])
                            if o.get("active"))
    check("bu.cancel.precondition_controls",
          all(js(f"!!document.querySelector('[data-shop-active-order=\"{oid}\"] "
                 f"[data-shop-order-cancel]')")
              for oid in (p_a_id, p_b_id, task_id)), pre_active_ids)
    # dismiss confirm -> no state change
    js(f"document.querySelector('[data-shop-active-order=\"{p_a_id}\"] "
       f"[data-shop-order-cancel]').click(); 'clicked'")
    time.sleep(0.35)
    dialogs_dismiss = js("window.__buDialogs.slice()")
    after_dismiss = api_get("/__stand__/state")
    check("bu.cancel.confirm_mentions_obligation",
          any("Остановить" in d and "Доисторический человек" in d
              for d in dialogs_dismiss), dialogs_dismiss)
    check("bu.cancel.dismiss_no_change",
          len(after_dismiss.get("effect_cancel_calls") or [])
          == pre_effect_calls
          and js(f"!!document.querySelector('[data-shop-active-order=\"{p_a_id}\"]')")
          and any(o["order_id"] == p_a_id and o.get("live")
                  for o in after_dismiss["orders"]),
          {"dialogs": dialogs_dismiss,
           "calls": after_dismiss.get("effect_cancel_calls")})
    # error path
    js("window.__buConfirmAccept=true; 'ok'")
    api_post("/__stand__/controls", {"fail_cancel": True})
    js(f"document.querySelector('[data-shop-active-order=\"{task_id}\"] "
       f"[data-shop-order-cancel]').click(); 'clicked'")
    wait_js("!!document.querySelector('[data-shop-notice]')", 6)
    time.sleep(0.25)
    err_notice = js("(document.querySelector('[data-shop-notice]')||{}).innerText || ''")
    after_error = api_get("/__stand__/state")
    check("bu.cancel.error_notice_human",
          "Не удалось" in err_notice or "Попробуйте" in err_notice,
          err_notice)
    check("bu.cancel.error_preserves_obligation",
          len(after_error.get("effect_cancel_calls") or [])
          == pre_effect_calls
          and js(f"!!document.querySelector('[data-shop-active-order=\"{task_id}\"]')")
          and any(o["order_id"] == task_id and o.get("live")
                  for o in after_error["orders"]),
          {"notice": err_notice,
           "calls": after_error.get("effect_cancel_calls")})
    # loading + real stop of one obligation
    api_post("/__stand__/controls",
             {"fail_cancel": False, "delay_cancel_ms": 1200})
    js(f"document.querySelector('[data-shop-active-order=\"{p_a_id}\"] "
       f"[data-shop-order-cancel]').click(); 'clicked'")
    time.sleep(0.18)
    busy = js(f"""(() => {{
      const row = document.querySelector(
        '[data-shop-active-order="{p_a_id}"]');
      const b = row && row.querySelector('[data-shop-order-cancel]');
      return b ? {{text: b.innerText.trim(), disabled: !!b.disabled}} : null;
    }})()""")
    check("bu.cancel.busy_state_visible",
          busy and busy["text"] == "Останавливаю…"
          and busy["disabled"] is True, busy)
    wait_js(f"!document.querySelector('[data-shop-active-order=\"{p_a_id}\"]')",
            12)
    time.sleep(0.5)
    after_stop = api_get("/__stand__/state")
    new_calls = (after_stop.get("effect_cancel_calls") or [])[
        pre_effect_calls:]
    notice_ok = js("(document.querySelector('[data-shop-notice]')||{}).innerText || ''")
    check("bu.cancel.real_stop_changed_state_once",
          len(new_calls) == 1
          and new_calls[0].get("order_id") == p_a_id
          and new_calls[0].get("actor_source") == "shop_web"
          and after_stop["live_effects"].get(p_a_id) is False,
          {"new_calls": new_calls,
           "live": after_stop["live_effects"].get(p_a_id)})
    check("bu.cancel.stop_notice_human",
          "остановлен" in notice_ok.lower()
          or "остановлено" in notice_ok.lower(), notice_ok)
    post_orders_js = js("""(async () => {
      const r = await fetch('/api/shop/orders', {
        headers: {'X-Telegram-Init-Data':
          sessionStorage.getItem('adminbot.initData')}});
      return await r.json();
    })()""")
    post_active_ids = sorted(o["order_id"]
                             for o in post_orders_js.get("orders", [])
                             if o.get("active"))
    check("bu.cancel.one_removed_others_preserved",
          p_a_id not in post_active_ids
          and set(pre_active_ids) - {p_a_id} <= set(post_active_ids)
          and not js(f"!!document.querySelector('[data-shop-active-order=\"{p_a_id}\"]')")
          and all(js(f"!!document.querySelector('[data-shop-active-order=\"{oid}\"]')")
                  for oid in (p_b_id, task_id)
                  if oid in post_active_ids),
          {"pre": pre_active_ids, "post": post_active_ids})
    shot("bu-web-admin-active-after-cancel-1280x900", full=True)
    click_sel('[data-shop-tab="orders"]')
    wait_js("!!document.querySelector('[data-shop-orders]')", 8)
    time.sleep(0.3)
    stopped_row = js(f"""(() => {{
      const e = document.querySelector('[data-shop-order="{p_a_id}"]');
      return e ? e.innerText : '';
    }})()""")
    check("bu.cancel.stopped_row_purchases_label",
          "Отменено" in stopped_row and "Выполнено" not in stopped_row,
          stopped_row)
    foreign_res = js("""(async () => {
      const orderId = %s;
      const initOther = %s;
      const r = await fetch('/api/shop/orders/' +
        encodeURIComponent(orderId) + '/cancel', {
        method: 'POST',
        headers: {'Content-Type': 'application/json',
                  'X-Telegram-Init-Data': initOther},
        body: '{}'});
      let body = null;
      try { body = await r.json(); } catch (e) {}
      return {status: r.status, body: body};
    })()""" % (json.dumps(p_b_id), json.dumps(init_other)))
    check("bu.cancel.foreign_owner_hidden_404",
          foreign_res.get("status") == 404, foreign_res)
    paid_res = js("""(async () => {
      const orderId = %s;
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
    })()""" % json.dumps(avatar_id))
    check("bu.cancel.paid_refused_honestly",
          paid_res.get("status") == 409
          and ("Оплаченный" in json.dumps(paid_res.get("body"),
                                          ensure_ascii=False)
               or "paysupport" in json.dumps(paid_res.get("body"),
                                             ensure_ascii=False)),
          paid_res)
    final_state = api_get("/__stand__/state")
    check("bu.cancel.negative_no_side_effects",
          len(final_state.get("effect_cancel_calls") or [])
          == pre_effect_calls + 1
          and any(o["order_id"] == p_b_id and o.get("live")
                  for o in final_state["orders"])
          and any(o["order_id"] == avatar_id
                  and o.get("status") == "delivered"
                  for o in final_state["orders"]),
          {"calls": final_state.get("effect_cancel_calls")})
    captured["bu.cancel_controls"] = {
        "seed_order_ids": {"p_a": p_a_id, "p_b": p_b_id,
                           "task": task_id, "avatar": avatar_id},
        "pre_active_ids": pre_active_ids,
        "post_active_ids": post_active_ids,
        "dialogs": dialogs_dismiss,
        "error_notice": err_notice,
        "busy_state": busy,
        "stop_notice": notice_ok,
        "effect_cancel_calls": final_state.get("effect_cancel_calls"),
        "foreign_cancel": foreign_res,
        "paid_cancel": paid_res,
    }
    api_post("/__stand__/controls",
             {"delay_cancel_ms": 0, "fail_cancel": False})

    total = len(checks)
    passed = sum(1 for c in checks if c["ok"])
    failed = [c for c in checks if not c["ok"]]
    result = {
        "tool": "MCP Browser Use browser_exec (own local Chromium, not "
                "Playwright)",
        "surface": "local isolated real FastAPI/Web/Mini App stand",
        "not_official_client": True,
        "candidate": "03a96c7668faac93c9f19e7712f8e3fdf9e83ad5",
        "candidate_tree": "69e0e0ccde165f225ffebafa24241d4a2dfa1117",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "viewports": ["1440x900", "1280x900", "390x844", "320x640"],
        "surfaces": ["/web/#/shop (admin shell shop tab)",
                     "/web/shop (compact Mini App)"],
        "checks_total": total,
        "checks_passed": passed,
        "checks_failed": failed,
        "checks": checks,
        "captured": captured,
        "screenshots": sorted(screenshots),
    }
    (JSON_DIR / "browseruse_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (RAW / "browseruse-log.txt").write_text(
        json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    (RAW / "browseruse-events.json").write_text(
        json.dumps([{"kind": c["check"], "ok": c["ok"],
                     "detail": c["detail"]} for c in checks],
                   ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "Independent MCP Browser Use checks — SHOP-CHECKOUT-UX-LIFECYCLE-01",
        "candidate=03a96c7668faac93c9f19e7712f8e3fdf9e83ad5 tree=69e0e0ccde165f225ffebafa24241d4a2dfa1117",
        f"total={total} passed={passed} failed={len(failed)}",
    ]
    for item in failed:
        lines.append(f"FAIL {item['check']}: {str(item['detail'])[:500]}")
    if not failed:
        lines.append("ALL_CHECKS_PASS")
    (CHECKS_DIR / "browseruse.txt").write_text("\n".join(lines) + "\n",
                                               encoding="utf-8")
    print(f"BROWSERUSE_CHECKS total={total} passed={passed} "
          f"failed={len(failed)} screenshots={len(screenshots)}", flush=True)
    for item in failed:
        print("FAIL", item["check"], str(item["detail"])[:400], flush=True)
    return result


BU_RESULT = bu_main()
