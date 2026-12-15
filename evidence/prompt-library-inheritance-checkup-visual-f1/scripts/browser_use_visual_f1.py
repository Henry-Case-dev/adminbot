# Independent MCP Browser Use (own Chromium) rendered verification for
# PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1. Executed through browser_exec.
# Non-author evidence tooling only; no product/test/workflow edits.
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:47861"
OWNER_ID = 700000001
CHAT_A = -100500101
CHAT_B = -100500202
CHAT_C = -100500303
KEY = "prompts.checkup_system_prompt"
SECOND_KEY = "prompts.summary_narrator_system_prompt"
TOKEN = "123456:VISUAL-STAND-LOCAL-TOKEN-NOT-A-SECRET"
EVIDENCE = "/scratch/worktrees/b09e23f3a1543f6e/PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1/evidence/prompt-library-inheritance-checkup-visual-f1"
SHOTS = EVIDENCE + "/shots"
CHECK_DIR = EVIDENCE + "/checks"

GLOBAL_TEXT = (
    "СИСТЕМНАЯ РОЛЬ И ЗАДАЧА:\n"
    "Ты — диагностический помощник Adminbot. Исследуй реальные причины "
    "сбоя по доступным инструментам и источнику, затем дай итоговый ответ "
    "по действующему пользовательскому промпту.\n\n"
    "ПРАВИЛА ДИАГНОСТИКИ:\n"
    "1. Сначала проверь фактическое состояние и журналы, не выдумывай.\n"
    "2. Опирайся на прочитанный код, метрики и события.\n"
    "3. Не выводи сырые технические структуры как ответ.\n\n"
    "ИТОГ: ответь пользователю обычным текстом по форме, которую задаёт "
    "действующий промпт."
)
# We will assert the seeded prompt against the actual candidate module via
# server config later; the editor bytes check uses the live API value.
LOCAL_A = (
    "ЛОКАЛЬНАЯ ВЕРСИЯ ЧАТА A\n"
    "Собственная редакция чата для проверки наследования.\n"
    "Стиль и форма — по действующему промпту.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
LOCAL_A_2 = (
    "ЛОКАЛЬНАЯ ВЕРСИЯ ЧАТА A (ИЗМЕНЕНА В ДРУГОМ ОКНЕ)\n"
    "Проверка конфликта без частичной записи.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
LOCAL_B = (
    "ЛОКАЛЬНАЯ ВЕРСИЯ ЧАТА B\n"
    "Независимый чат со своей редакцией.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
NEW_OWN_C = (
    "НОВАЯ СОБСТВЕННАЯ ВЕРСИЯ ЧАТА C\n"
    "Создана из редактора после наследования.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
NEW_OWN_C_2 = (
    "ПОВТОРНАЯ СОБСТВЕННАЯ ВЕРСИЯ ЧАТА C\n"
    "Создана из редактора после восстановления и повторного наследования.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)


def make_init_data():
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAVisualStandBU",
        "user": json.dumps({"id": int(OWNER_ID), "first_name": "Owner",
                            "username": "stand_owner"},
                           separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


INIT = make_init_data()


def api(method, path, body=None, chat_id=None, params=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"X-Telegram-Init-Data": INIT}
    if chat_id is not None:
        headers["X-Chat-Id"] = str(chat_id)
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            payload = json.loads(raw) if raw else {}
        except Exception:
            payload = {"raw": raw.decode("utf-8", "replace")[:500]}
        return e.code, payload


def reset():
    status, _ = api("POST", "/__stand__/reset")
    if status != 200:
        raise RuntimeError("stand reset failed: %s" % status)


def config(chat_id=None):
    status, cfg = api("GET", "/api/config", chat_id=chat_id)
    if status != 200:
        raise RuntimeError("config failed: %s %s" % (status, cfg))
    return cfg


def prompt_item(chat_id=None, key=KEY):
    for it in config(chat_id).get("items") or []:
        if it.get("key") == key:
            return it
    raise KeyError(key)


def chat_save(chat_id, key, value, expected_updated_at=None):
    cfg = config(chat_id)
    if expected_updated_at is None:
        expected_updated_at = cfg["updated_at"]
    status, out = api("POST", "/api/config", body={
        "items": [{"key": key, "value": value}],
        "updated_at": expected_updated_at}, chat_id=chat_id)
    if status != 200:
        raise RuntimeError("save_chat failed: %s %s" % (status, out))
    return out


def versions(key=KEY, chat_id=None):
    status, out = api("GET", "/api/prompts/" + key + "/versions",
                      chat_id=chat_id)
    if status != 200:
        raise RuntimeError("versions failed: %s %s" % (status, out))
    return out


def stand_state():
    status, out = api("GET", "/__stand__/state")
    if status != 200:
        raise RuntimeError("state failed: %s" % status)
    return out


def sha_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


class Checks:
    def __init__(self, viewport):
        self.items = []
        self.viewport = viewport

    def add(self, name, ok, details=""):
        self.items.append({"name": name, "ok": bool(ok),
                           "details": str(details)[:900]})
        if not ok:
            print("BU-FAIL:", name, str(details)[:400])
        return bool(ok)


# ── browser helpers ────────────────────────────────────────────────────────

def sleep(sec):
    time.sleep(sec)


def wait_fn(fn, timeout=20.0, interval=0.2):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            last = fn()
            if last:
                return last
        except Exception as exc:
            last = exc
        sleep(interval)
    return last


def rect_of(expr):
    code = """(() => {
      try {
        const el = %s;
        if (!el) return null;
        el.scrollIntoView({block: 'center', inline: 'nearest',
                           behavior: 'instant'});
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        const vleft = Math.max(r.left, 0);
        const vright = Math.min(r.right, window.innerWidth);
        const vtop = Math.max(r.top, 0);
        const vbottom = Math.min(r.bottom, window.innerHeight);
        const x = (vleft + vright) / 2, y = (vtop + vbottom) / 2;
        const hit = document.elementFromPoint(x, y);
        return {x: x, y: y,
                left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                w: r.width, h: r.height,
                visibleW: Math.max(0, vright - vleft),
                hitSelf: !!(hit && (hit === el || el.contains(hit))),
                visible: (r.width > 0 && r.height > 0
                          && cs.display !== 'none' && cs.visibility !== 'hidden')};
      } catch (e) { return null; }
    })()""" % expr
    return js(code)


def click_expr(expr):
    r = rect_of(expr)
    if not r or not r.get("visible"):
        raise RuntimeError("element not clickable: %s -> %r" % (expr, r))
    sleep(0.15)
    r = rect_of(expr)
    if not r or not r.get("hitSelf"):
        raise RuntimeError("element not hittable: %s -> %r" % (expr, r))
    click_at_xy(r["x"], r["y"])
    sleep(0.4)
    return r


def click_sel(sel):
    return click_expr("document.querySelector(%s)" % json.dumps(sel))


def eval_snapshot():
    return js("""(() => {
        const ed = document.querySelector('[data-prompt-editor]');
        if (!ed) return {err: 'no editor'};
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
        const dismiss = inline ? inline.querySelector(
          '[data-pv-inline-result-dismiss]') : null;
        const eff = ed.querySelector('[data-pv-effective] pre');
        const hbtn = document.querySelector('[data-prompt-history-toggle]');
        const rect = (el) => {
          if (!el) return null;
          const r = el.getBoundingClientRect();
          const cs = getComputedStyle(el);
          return {left: +r.left.toFixed(1), right: +r.right.toFixed(1),
                  top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1),
                  w: +r.width.toFixed(1), h: +r.height.toFixed(1),
                  visible: !!(r.width > 0 && r.height > 0
                    && cs.display !== 'none' && cs.visibility !== 'hidden')};
        };
        return {
          state: state ? (state.textContent || '').trim() : null,
          text: ta ? ta.value : null,
          textLen: ta ? ta.value.length : 0,
          dirty: !!dirty,
          dirtyText: dirty ? dirty.textContent.trim() : '',
          inherit: btn ? {
            text: (btn.textContent || '').replace(/\\s+/g, ' ').trim(),
            disabled: !!btn.disabled,
            visible: rect(btn).visible,
            insideX: (() => { const r = btn.getBoundingClientRect();
              return r.left >= -1 && r.right <= window.innerWidth + 1; })(),
            rect: rect(btn),
          } : null,
          save: save ? {disabled: !!save.disabled, rect: rect(save)} : null,
          discard: discard ? {disabled: !!discard.disabled,
                              rect: rect(discard)} : null,
          historyBtn: hbtn ? {rect: rect(hbtn)} : null,
          scope: scope ? scope.textContent.trim() : null,
          scopeTrigger: (() => { const t = document.querySelector('.scope-trigger');
            return t ? {rect: rect(t)} : null; })(),
          title: card ? ((card.querySelector('.pv-title') || {}).textContent || '').trim() : null,
          key: (() => { const k = ed.querySelector('[data-pv-key]');
            return k ? k.getAttribute('data-pv-key') : null; })(),
          sourceText: meta ? meta.innerText.replace(/\\s+/g, ' ').trim() : '',
          metaSource: (() => { const m = document.querySelector('[data-meta-source]');
            return m ? m.textContent.trim() : ''; })(),
          inline: inline ? {
            text: (inline.innerText || '').replace(/\\s+/g, ' ').trim(),
            role: inline.getAttribute('role') || '',
            live: inline.getAttribute('aria-live') || '',
            visible: (() => {
              const r = inline.getBoundingClientRect();
              const cs = getComputedStyle(inline);
              return !!(r.width > 0 && r.height > 0
                && cs.display !== 'none' && cs.visibility !== 'hidden'
                && r.top >= -1 && r.bottom <= window.innerHeight + 1);
            })(),
            insideX: (() => {
              const r = inline.getBoundingClientRect();
              return r.left >= -1 && r.right <= window.innerWidth + 1;
            })(),
            clipped: inline.scrollWidth > inline.clientWidth + 1
              || inline.scrollHeight > inline.clientHeight + 1,
            rect: rect(inline),
            dismiss: dismiss ? {
              ariaLabel: dismiss.getAttribute('aria-label') || '',
              title: dismiss.getAttribute('title') || '',
              rect: rect(dismiss),
            } : null,
          } : null,
          panelOpen: !!document.querySelector('[data-pv-panel]'),
          effectiveDetail: eff ? (eff.textContent || '') : '',
          hscroll: document.documentElement.scrollWidth - window.innerWidth,
          innerW: window.innerWidth,
          innerH: window.innerHeight,
        };
    })()""")


def snapshot():
    return eval_snapshot()


def wait_state(text, timeout=20.0):
    found = wait_fn(lambda: (
        (js("""(() => {
            const el = document.querySelector(
              '[data-prompt-editor] [data-pv-state]');
            return el ? (el.textContent || '') : '';
        })()""") or "").find(text) >= 0), timeout=timeout)
    if not found:
        raise RuntimeError("state not reached: %s (current=%r)" % (
            text, js("(() => { const el=document.querySelector('[data-prompt-editor] [data-pv-state]'); return el ? el.textContent : null; })()")))
    sleep(0.35)


def install_diagnostics():
    cdp("Page.addScriptToEvaluateOnNewDocument", source="""
      window.__buErrors = window.__buErrors || [];
      window.addEventListener('error', function (e) {
        window.__buErrors.push('error:' + (e.message || e.type));
      });
      window.addEventListener('unhandledrejection', function (e) {
        window.__buErrors.push('rejection:' + String(e.reason));
      });
    """)


def install_confirm_stub():
    js("""(() => {
      window.__buConfirms = [];
      window.__buConfirmPolicy = window.__buConfirmPolicy || [];
      window.confirm = function (msg) {
        window.__buConfirms.push(String(msg));
        var p = window.__buConfirmPolicy || [];
        for (var i = 0; i < p.length; i++) {
          if (String(msg).indexOf(p[i].contains) >= 0) {
            return !!p[i].accept;
          }
        }
        return true;
      };
      return true;
    })()""")


def set_confirm_policy(policy):
    js("""(() => {
      window.__buConfirmPolicy = %s;
      window.__buConfirms = [];
      return true;
    })()""" % json.dumps(policy, ensure_ascii=False))


def confirms_list():
    return js("window.__buConfirms || []") or []


def boot_editor(chat_id, key=KEY):
    # Leave any previous local draft through the real discard control so the
    # product's beforeunload guard does not block the next isolated scenario.
    try:
        if js("document.readyState === 'complete' && "
               "!!document.querySelector('[data-prompt-editor]') "
               "&& !!document.querySelector('[data-pv-discard]:not([disabled])')"):
            click_sel("[data-pv-discard]")
            sleep(0.35)
    except Exception:
        pass
    try:
        goto_url(BASE + "/web/#/")
    except Exception as exc:
        if "beforeunload" in str(exc) or "JavaScript" in str(exc):
            try:
                cdp("Page.handleJavaScriptDialog", accept=True)
            except Exception:
                pass
            sleep(0.35)
            goto_url(BASE + "/web/#/")
        else:
            raise
    wait_for_load()
    # Wait briefly for app boot shell; then inject isolated signed initData and
    # reload so the real app performs authenticated API requests.
    wait_fn(lambda: js("document.readyState === 'complete'"), timeout=15)
    js("""(() => {
      const init = %s;
      sessionStorage.setItem('initParams', JSON.stringify({tgWebAppData: init}));
      sessionStorage.setItem('adminbot.initData', init);
      localStorage.setItem('adminbot.active_chat_id', %s);
      return true;
    })()""" % (json.dumps(INIT), json.dumps(str(chat_id))))
    js("location.reload(); 'reloading'")
    wait_for_load()
    ok = wait_fn(lambda: js(
        "!!(window.__adminbotVm && window.__adminbotVm.me "
        "&& window.__adminbotVm.modules && window.__adminbotVm.modules.length > 0)"),
        timeout=25)
    if not ok:
        raise RuntimeError("app did not boot after initData reload")
    js("""(() => {
      const key = %s;
      const vm = window.__adminbotVm;
      let found = null;
      for (const m of (vm.modules || [])) {
        const items = vm.workspacePromptItems(m) || [];
        const it = items.find((x) => x.key === key)
          || items.find((x) => x.stage === key);
        if (it) { found = {m, it}; break; }
      }
      if (!found) return {err: 'prompt key not found'};
      const slug = vm.routeSlugOf(found.m);
      const route = '#/ai/prompts/' + slug
        + (found.it.stage ? '/' + found.it.stage : '')
        + '/' + encodeURIComponent(found.it.key);
      vm.navigateTo(route);
      return {route, slug, key: found.it.key};
    })()""" % json.dumps(key))
    wait_fn(lambda: js(
        "!!document.querySelector('[data-prompt-editor] [data-pv-key]')"),
        timeout=20)
    wait_fn(lambda: js(
        """(() => {
          const card = document.querySelector('[data-prompt-editor] [data-pv-key]');
          const st = document.querySelector('[data-prompt-editor] [data-pv-state]');
          return !!(card && card.getAttribute('data-pv-key') === %s && st
            && !((st.textContent || '').includes('Проверяем состояние')));
        })()""" % json.dumps(key)), timeout=20)
    sleep(0.5)
    install_confirm_stub()


def pick_scope(text):
    trigger_expr = ("[...document.querySelectorAll('.scope-trigger')]"
                    ".find((el) => { const r = el.getBoundingClientRect(); "
                    "return r.width > 0 && r.height > 0; })")
    # A transient toast can overlap the top-bar trigger on mobile; wait for
    # the real control to become hittable (toast auto-dismisses).
    deadline = time.time() + 8
    hit = False
    while time.time() < deadline:
        r = rect_of(trigger_expr)
        if r and r.get("visible") and r.get("hitSelf"):
            hit = True
            break
        sleep(0.3)
    if not hit:
        raise RuntimeError("scope trigger not hittable: %r" % (rect_of(trigger_expr),))
    click_expr(trigger_expr)
    wait_fn(lambda: js("!!document.querySelector('#scope-panel')"), timeout=10)
    sleep(0.25)
    expr = ("[...document.querySelectorAll('.scope-option')]"
            ".find((e) => (e.textContent || '').includes(%s))"
            % json.dumps(text))
    click_expr(expr)
    sleep(0.9)


def type_textarea(text, replace=True):
    js("""(() => {
      const ta = document.querySelector('[data-prompt-editor] textarea');
      if (!ta) return false;
      ta.scrollIntoView({block: 'center'});
      ta.focus();
      const len = ta.value.length;
      if (%s) ta.setSelectionRange(0, len);
      else ta.setSelectionRange(len, len);
      return true;
    })()""" % ("true" if replace else "false"))
    sleep(0.15)
    cdp("Input.insertText", text=text)
    sleep(0.3)


def history_open():
    if not js("!!document.querySelector('[data-pv-panel]')"):
        click_sel("[data-prompt-history-toggle]")
        wait_fn(lambda: js("!!document.querySelector('[data-pv-panel]')"),
                timeout=15)
        sleep(0.45)
    # Dismiss sticky server result so it cannot cover controls.
    if js("!!document.querySelector('[data-pv-result-dismiss]')"):
        click_sel("[data-pv-result-dismiss]")
        sleep(0.2)


def history_snapshot():
    return js("""(() => {
      const p = document.querySelector('[data-pv-panel]');
      if (!p) return {open: false};
      const active = p.querySelector('[data-pv-panel-active]');
      const toggle = p.querySelector('[data-pv-events-toggle]');
      const body = p.querySelector('[data-pv-view-body]');
      return {
        open: true,
        active: active ? (active.textContent || '').trim() : '',
        panelLabel: p.getAttribute('aria-label') || '',
        rows: [...p.querySelectorAll('[data-prompt-history-revision]')]
          .map((x) => x.getAttribute('data-prompt-history-revision')),
        eventsToggle: toggle ? toggle.textContent.trim() : null,
        detailBody: body ? body.textContent : null,
      };
    })()""")


def history_close():
    if js("!!document.querySelector('[data-pv-panel]')"):
        btn = js("!!document.querySelector('[data-pv-panel-close]')")
        if btn:
            click_sel("[data-pv-panel-close]")
            sleep(0.3)


def show_history_events():
    if not js("!!document.querySelector('[data-pv-events]')"):
        click_sel("[data-pv-events-toggle]")
        wait_fn(lambda: js("!!document.querySelector('[data-pv-events]')"),
                timeout=10)
        sleep(0.35)
    return js("""(() => {
      const e = document.querySelector('[data-pv-events]');
      return e ? e.innerText.replace(/\\s+/g, ' ').trim() : '';
    })()""") or ""


def shot(name):
    path = SHOTS + "/" + name
    capture_screenshot(path)
    return path


def click_history_revision(rev):
    expr = ("[...document.querySelectorAll('[data-prompt-history-revision]')]"
            ".find((x) => x.getAttribute('data-prompt-history-revision') === %s)"
            % json.dumps(rev))
    click_expr(expr)
    wait_fn(lambda: js("!!document.querySelector('[data-pv-detail]')"),
            timeout=15)
    wait_fn(lambda: js("!!document.querySelector('[data-pv-view-body]')"),
            timeout=15)
    sleep(0.3)


def run_flow(mode):
    width, height = (1440, 900) if mode == "desktop" else (390, 844)
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,
        deviceScaleFactor=1, mobile=(mode != "desktop"))
    if mode != "desktop":
        cdp("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
    install_diagnostics()
    c = Checks(mode)
    checks = c.add
    observations = {}

    # ── F-1 closure ────────────────────────────────────────────────────────
    reset()
    chat_save(CHAT_A, KEY, LOCAL_A)
    chat_save(CHAT_B, KEY, LOCAL_B)
    global_item = prompt_item(None)
    global_value = global_item["value"]
    global_versions0 = versions(KEY, None)
    global_rev0 = global_versions0.get("effective_revision_id")
    global_hash0 = global_versions0.get("effective_content_hash")
    checks("%s: seeded global prompt equals candidate owner bytes" % mode,
           len(global_value) == 3462
           and sha_text(global_value) ==
           "3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052",
           {"len": len(global_value), "sha": sha_text(global_value)[:16]})

    boot_editor(CHAT_C, KEY)
    wait_state("Наследуется глобальная версия")
    m0 = snapshot()
    checks("%s: chat C inherited initial status/source/no inherit button" % mode,
           m0["state"] == "Наследуется глобальная версия"
           and m0["inherit"] is None
           and m0["text"] == global_value
           and "Значение наследуется из глобальной конфигурации" in m0["sourceText"]
           and m0["key"] == KEY,
           {"state": m0["state"], "len": m0["textLen"]})
    checks("%s: desktop/mobile no horizontal overflow client" % mode,
           m0["hscroll"] <= 1, m0["hscroll"])
    shot("bu_f1_%s_inherited_c.png" % mode)

    # Create own version through the existing editor (real typing + click).
    type_textarea(NEW_OWN_C, replace=True)
    sleep(0.2)
    md = snapshot()
    checks("%s: F1 edit makes editor dirty and save enabled" % mode,
           md["text"] == NEW_OWN_C and md["dirty"] and md["save"]
           and not md["save"]["disabled"],
           {"dirty": md["dirty"], "save": md["save"]})
    click_sel("[data-pv-save]")
    wait_state("Действует собственная версия чата", timeout=12)
    sleep(0.7)
    m1 = snapshot()
    v1 = versions(KEY, CHAT_C)
    own_rev = v1.get("effective_revision_id")
    checks("%s: F1 immediate status own chat version after save (no reload)" % mode,
           m1["state"] == "Действует собственная версия чата", m1["state"])
    checks("%s: F1 immediate inherit button visible/enabled after save" % mode,
           bool(m1["inherit"])
           and "Наследовать глобальную версию" in m1["inherit"]["text"]
           and not m1["inherit"]["disabled"]
           and m1["inherit"]["visible"] and m1["inherit"]["insideX"],
           m1["inherit"])
    checks("%s: F1 immediate text/dirty/source/scope correct after save" % mode,
           m1["text"] == NEW_OWN_C and not m1["dirty"]
           and "Локальное переопределение для этой области" in m1["sourceText"]
           and "настройки чата" in m1["sourceText"]
           and "Этот чат" in (m1["scope"] or "")
           and "чат без переопределения" in (m1["scope"] or ""),
           {"len": m1["textLen"], "dirty": m1["dirty"],
            "source": m1["sourceText"][:140], "scope": m1["scope"]})
    checks("%s: F1 server oracle chat override saved" % mode,
           v1.get("effective_origin") == "chat_override"
           and v1.get("effective_status") == "matched"
           and prompt_item(CHAT_C).get("value") == NEW_OWN_C
           and own_rev and own_rev != global_rev0,
           {"origin": v1.get("effective_origin"),
            "status": v1.get("effective_status"), "rev": own_rev})
    if mode == "mobile":
        checks("%s: F1 mobile inherit/save touch targets >=43px" % mode,
               m1["inherit"]["rect"]["h"] >= 43
               and m1["save"]["rect"]["h"] >= 43,
               {"inherit_h": m1["inherit"]["rect"]["h"],
                "save_h": m1["save"]["rect"]["h"]})
    checks("%s: F1 no horizontal overflow after own save" % mode,
           m1["hscroll"] <= 1, m1["hscroll"])
    shot("bu_f1_%s_own_save.png" % mode)

    # History immediate: new own revision + detail bytes.
    history_open()
    h1 = history_snapshot()
    checks("%s: F1 history immediate active chat version + new revision" % mode,
           "локальная версия чата" in (h1.get("active") or "")
           and own_rev in (h1.get("rows") or []),
           {"active": h1.get("active"), "rows": h1.get("rows")})
    click_history_revision(own_rev)
    h1d = history_snapshot()
    checks("%s: F1 history detail exact saved own bytes" % mode,
           h1d.get("detailBody") == NEW_OWN_C,
           "len=%s" % len(h1d.get("detailBody") or ""))
    shot("bu_f1_%s_own_save_history.png" % mode)
    history_close()

    # Inherit global immediately from the freshly refreshed card.
    set_confirm_policy([{"contains": "Наследовать глобальную версию?",
                         "accept": True}])
    click_sel("[data-pv-inherit-global]")
    wait_state("Наследуется глобальная версия")
    sleep(0.8)
    mi = snapshot()
    vin = versions(KEY, CHAT_C)
    item_inh = prompt_item(CHAT_C)
    st_inh = stand_state()
    cfs = confirms_list()
    checks("%s: F1 inherit click showed one inherit confirm" % mode,
           len(cfs) == 1 and "Наследовать глобальную версию?" in cfs[0],
           cfs)
    checks("%s: F1 inherited state/source/no button/global text exact" % mode,
           mi["state"] == "Наследуется глобальная версия"
           and mi["inherit"] is None
           and mi["text"] == global_value and not mi["dirty"]
           and "Значение наследуется из глобальной конфигурации" in mi["sourceText"],
           {"state": mi["state"], "len": mi["textLen"],
            "source": mi["sourceText"][:140]})
    checks("%s: F1 API oracle override removed/global effective/history kept" % mode,
           KEY not in st_inh["chat_profiles"][str(CHAT_C)]["overrides_keys"]
           and item_inh.get("chat_source") != "chat"
           and vin.get("effective_origin") == "global"
           and vin.get("effective_content_hash") == global_hash0
           and own_rev in {r["revision_id"] for r in (vin.get("revisions") or [])}
           and any(e.get("kind") == "chat_inherit_reset"
                   and e.get("revision_id") == own_rev
                   for e in (vin.get("activations") or [])),
           {"origin": vin.get("effective_origin"),
            "rows": [r.get("revision_id") for r in (vin.get("revisions") or [])],
            "events": [e.get("kind") for e in (vin.get("activations") or [])]})
    checks("%s: F1 global prompt untouched by inherit" % mode,
           prompt_item(CHAT_C).get("global_value") == global_value
           and versions(KEY, None).get("effective_revision_id") == global_rev0,
           global_rev0)
    shot("bu_f1_%s_inherit_global.png" % mode)

    # Restore prior local version from history (chat override only).
    history_open()
    h2 = history_snapshot()
    clicks = cfs
    evtxt = show_history_events()
    checks("%s: F1 history after inherit keeps own revision + event label" % mode,
           own_rev in (h2.get("rows") or [])
           and "глобальная версия" in (h2.get("active") or "")
           and "переход к наследованию" in evtxt,
           {"active": h2.get("active"), "events": evtxt[:200]})
    click_history_revision(own_rev)
    h2d = history_snapshot()
    checks("%s: F1 history detail shows own bytes before restore" % mode,
           h2d.get("detailBody") == NEW_OWN_C, len(h2d.get("detailBody") or ""))
    set_confirm_policy([{"contains": "Применить эту версию", "accept": True}])
    click_sel("[data-pv-row-activate]")
    wait_state("Действует собственная версия чата")
    sleep(0.8)
    mr = snapshot()
    vres = versions(KEY, CHAT_C)
    rollback = next((e for e in (vres.get("activations") or [])
                     if e.get("kind") == "manual_rollback"
                     and e.get("revision_id") == own_rev), None)
    checks("%s: F1 restored own status/text/inherit/source/dirty" % mode,
           mr["state"] == "Действует собственная версия чата"
           and mr["text"] == NEW_OWN_C and bool(mr["inherit"])
           and not mr["dirty"]
           and "Локальное переопределение для этой области" in mr["sourceText"],
           {"state": mr["state"], "len": mr["textLen"],
            "dirty": mr["dirty"]})
    checks("%s: F1 restore is chat override only, global untouched" % mode,
           vres.get("effective_origin") == "chat_override"
           and prompt_item(CHAT_C).get("value") == NEW_OWN_C
           and versions(KEY, None).get("effective_revision_id") == global_rev0
           and prompt_item(CHAT_C).get("global_value") == global_value
           and bool(rollback)
           and rollback.get("source_label") == "восстановлена сохранённая версия",
           {"origin": vres.get("effective_origin"),
            "label": rollback.get("source_label") if rollback else None})
    shot("bu_f1_%s_restored.png" % mode)
    observations["history_panel_header_chat_c"] = js("""(() => {
      const p = document.querySelector('.pv-panel');
      const b = document.querySelector('[data-pv-panel-close]');
      const s = document.querySelector('[data-pv-panel-scope]');
      const t = document.querySelector('.pv-panel__title');
      if (!p || !b) return null;
      const rp = p.getBoundingClientRect(), rb = b.getBoundingClientRect();
      const rs = s ? s.getBoundingClientRect() : null;
      const rt = t ? t.getBoundingClientRect() : null;
      return {viewport: [innerWidth, innerHeight],
              panel: [rp.left, rp.right, rp.width],
              close: [rb.left, rb.right, rb.width,
                      Math.max(0, Math.min(rb.right, innerWidth) - Math.max(rb.left, 0))],
              scope_label: s ? (s.textContent || '').trim() : null,
              scope_width: rs ? rs.width : null,
              title_width: rt ? rt.width : null,
              title_height: rt ? rt.height : null};
    })()""")
    history_close()

    # Own version again after inheriting once more.
    set_confirm_policy([{"contains": "Наследовать глобальную версию?",
                         "accept": True}])
    click_sel("[data-pv-inherit-global]")
    wait_state("Наследуется глобальная версия")
    sleep(0.5)
    type_textarea(NEW_OWN_C_2, replace=True)
    sleep(0.2)
    click_sel("[data-pv-save]")
    wait_state("Действует собственная версия чата", timeout=12)
    sleep(0.7)
    m2 = snapshot()
    v2 = versions(KEY, CHAT_C)
    own_rev2 = v2.get("effective_revision_id")
    checks("%s: F1 own version again immediate correct state" % mode,
           m2["state"] == "Действует собственная версия чата"
           and bool(m2["inherit"]) and m2["text"] == NEW_OWN_C_2
           and not m2["dirty"]
           and "Локальное переопределение для этой области" in m2["sourceText"]
           and v2.get("effective_origin") == "chat_override"
           and own_rev2 and own_rev2 != own_rev
           and prompt_item(CHAT_C).get("value") == NEW_OWN_C_2,
           {"state": m2["state"], "rev": own_rev2})
    shot("bu_f1_%s_own_again.png" % mode)

    # Global scope: status/copy/no reset button/global bytes exact.
    pick_scope("Весь бот")
    wait_state("Действует глобальная версия")
    mg = snapshot()
    inherit_count = js("document.querySelectorAll('[data-pv-inherit-global]').length") or 0
    body_text = js("document.body.innerText") or ""
    checks("%s: F1 global scope status/bytes/no inherit/reset button" % mode,
           mg["state"] == "Действует глобальная версия"
           and mg["text"] == global_value and sha_text(mg["text"]) == sha_text(global_value)
           and inherit_count == 0 and mg["inherit"] is None
           and "Наследовать глобальную версию" not in body_text,
           {"state": mg["state"], "inherit_count": inherit_count,
            "len": mg["textLen"]})
    shot("bu_f1_%s_global.png" % mode)

    # ── F-2 closure: 409 inline alert on active editor, history closed ─────
    reset()
    chat_save(CHAT_A, KEY, LOCAL_A)
    boot_editor(CHAT_A, KEY)
    wait_state("Действует собственная версия чата")
    type_textarea("\nМОЙ ЧЕРНОВИК", replace=False)
    sleep(0.25)
    mdraft = snapshot()
    checks("%s: F2 dirty draft setup shown" % mode,
           mdraft["dirty"] and "МОЙ ЧЕРНОВИК" in (mdraft["text"] or ""),
           {"dirty": mdraft["dirty"]})
    chat_save(CHAT_A, KEY, LOCAL_A_2)
    v_before = versions(KEY, CHAT_A)
    events_before = [e.get("kind") for e in (v_before.get("activations") or [])]
    global_before = versions(KEY, None).get("effective_content_hash")
    set_confirm_policy([
        {"contains": "Наследовать глобальную версию?", "accept": True},
        {"contains": "Действующий текст промпта изменён", "accept": False},
        {"contains": "Есть несохранённые изменения", "accept": False},
    ])
    click_sel("[data-pv-inherit-global]")
    wait_fn(lambda: js("!!document.querySelector('[data-pv-inline-result]')"),
            timeout=10)
    sleep(1.0)
    m409 = snapshot()
    il = m409["inline"]
    cfs409 = confirms_list()
    checks("%s: F2 409 keeps local state/draft/history closed" % mode,
           m409["state"] == "Действует собственная версия чата"
           and "МОЙ ЧЕРНОВИК" in (m409["text"] or "")
           and m409["dirty"] and m409["inherit"] is not None
           and not m409["panelOpen"]
           and "Локальное переопределение" in m409["sourceText"],
           {"state": m409["state"], "dirty": m409["dirty"],
            "panelOpen": m409["panelOpen"]})
    checks("%s: F2 409 inline role=alert visible/not clipped inside viewport" % mode,
           bool(il) and il["role"] == "alert" and il["live"] == "assertive"
           and il["visible"] and il["insideX"] and not il["clipped"]
           and il["rect"]["h"] > 0,
           il)
    checks("%s: F2 409 inline alert actionable message" % mode,
           bool(il) and "Конфликт" in il["text"]
           and "переопределение чата изменено в другом окне" in il["text"]
           and "Данные обновлены" in il["text"]
           and "проверьте черновик и повторите" in il["text"]
           and "не изменилось" in il["text"],
           (il or {}).get("text", "")[:300])
    checks("%s: F2 409 dismiss accessible/touch target" % mode,
           bool(il) and il.get("dismiss")
           and il["dismiss"]["ariaLabel"] == "Скрыть сообщение"
           and il["dismiss"]["title"] == "Скрыть сообщение"
           and (il["dismiss"]["rect"]["h"] >= 43 if mode == "mobile" else
                il["dismiss"]["rect"]["h"] >= 20),
           (il or {}).get("dismiss"))
    checks("%s: F2 409 only inherit confirm, no extra replace dialog" % mode,
           len(cfs409) == 1
           and "Наследовать глобальную версию?" in cfs409[0]
           and not any("Действующий текст промпта изменён" in x
                       for x in cfs409),
           cfs409)
    checks("%s: F2 409 effective server text refreshed, draft not in server" % mode,
           LOCAL_A_2 in (m409["effectiveDetail"] or "")
           and "МОЙ ЧЕРНОВИК" not in (m409["effectiveDetail"] or ""),
           "eff_len=%s" % len(m409["effectiveDetail"] or ""))
    v_after = versions(KEY, CHAT_A)
    events_after = [e.get("kind") for e in (v_after.get("activations") or [])]
    checks("%s: F2 409 server override unchanged/no partial write" % mode,
           prompt_item(CHAT_A).get("value") == LOCAL_A_2
           and KEY in stand_state()["chat_profiles"][str(CHAT_A)]["overrides_keys"]
           and v_after.get("effective_origin") == "chat_override"
           and v_after.get("effective_content_hash") == sha_text(LOCAL_A_2)[:12]
           and events_after == events_before
           and versions(KEY, None).get("effective_content_hash") == global_before,
           {"origin": v_after.get("effective_origin"),
            "events_same": events_after == events_before})
    checks("%s: F2 409 no horizontal overflow" % mode,
           m409["hscroll"] <= 1, m409["hscroll"])
    shot("bu_f2_%s_409_alert.png" % mode)

    # Dismiss, draft preserved; discard restores server text.
    click_sel("[data-pv-inline-result-dismiss]")
    sleep(0.3)
    mdis = snapshot()
    checks("%s: F2 dismiss hides alert, keeps draft/state" % mode,
           mdis["inline"] is None and not mdis["panelOpen"]
           and "МОЙ ЧЕРНОВИК" in (mdis["text"] or "") and mdis["dirty"]
           and mdis["state"] == "Действует собственная версия чата",
           {"inline": mdis["inline"], "dirty": mdis["dirty"]})
    click_sel("[data-pv-discard]")
    sleep(0.4)
    mdisc = snapshot()
    checks("%s: F2 discard restores server text and clears dirty" % mode,
           mdisc["text"] == LOCAL_A_2 and not mdisc["dirty"]
           and mdisc["state"] == "Действует собственная версия чата",
           {"dirty": mdisc["dirty"], "len": mdisc["textLen"]})
    shot("bu_f2_%s_409_discarded.png" % mode)

    # 404 with unsaved draft and history closed (desktop) or mobile.
    type_textarea("\nЧЕРНОВИК ПРИ 404", replace=False)
    sleep(0.25)
    st = api("DELETE", "/api/config/chat/" + KEY, chat_id=CHAT_A,
             params={"expected_updated_at": config(CHAT_A)["updated_at"]})
    if st[0] != 200:
        raise RuntimeError("404 setup external inherit failed: %s" % (st,))
    v_before404 = versions(KEY, CHAT_A)
    events_before404 = [e.get("kind") for e in (v_before404.get("activations") or [])]
    set_confirm_policy([
        {"contains": "Наследовать глобальную версию?", "accept": True},
        {"contains": "Действующий текст промпта изменён", "accept": False},
        {"contains": "Есть несохранённые изменения", "accept": False},
    ])
    # Ensure history closed before click.
    history_close()
    click_sel("[data-pv-inherit-global]")
    wait_state("Наследуется глобальная версия")
    wait_fn(lambda: js("!!document.querySelector('[data-pv-inline-result]')"),
            timeout=10)
    sleep(0.8)
    m404 = snapshot()
    il404 = m404["inline"]
    cfs404 = confirms_list()
    v_after404 = versions(KEY, CHAT_A)
    checks("%s: F2 404 with draft ends inherited, preserves draft, inline alert" % mode,
           m404["state"] == "Наследуется глобальная версия"
           and "ЧЕРНОВИК ПРИ 404" in (m404["text"] or "")
           and m404["dirty"] and not m404["panelOpen"]
           and bool(il404) and il404["role"] == "alert"
           and il404["visible"] and "уже отсутствует" in il404["text"]
           and "чат наследует глобальную версию" in il404["text"]
           and m404["effectiveDetail"] == global_value,
           {"state": m404["state"], "dirty": m404["dirty"],
            "inline": (il404 or {}).get("text", "")[:160]})
    checks("%s: F2 404 only inherit confirm/no extra server events" % mode,
           len(cfs404) == 1
           and [e.get("kind") for e in (v_after404.get("activations") or [])]
           == events_before404
           and v_after404.get("effective_origin") == "global",
           {"confirms": cfs404,
            "events": [e.get("kind") for e in (v_after404.get("activations") or [])]})
    shot("bu_f2_%s_404_draft.png" % mode)
    if il404:
        click_sel("[data-pv-inline-result-dismiss]")
        sleep(0.25)
    checks("%s: F2 404 inline alert dismissible" % mode,
           snapshot()["inline"] is None, "dismissed")

    # Chat B independence after external state: switch scope on UI.
    if mode == "desktop":
        reset()
        chat_save(CHAT_A, KEY, LOCAL_A)
        chat_save(CHAT_B, KEY, LOCAL_B)
        boot_editor(CHAT_A, KEY)
        wait_state("Действует собственная версия чата")
        pick_scope("чат B")
        wait_state("Действует собственная версия чата")
        mb = snapshot()
        checks("%s: chat B independent local prompt via scope switch" % mode,
               mb["text"] == LOCAL_B and mb["key"] == KEY
               and "чат B" in (mb["scope"] or "")
               and bool(mb["inherit"]),
               {"len": mb["textLen"], "scope": mb["scope"]})
        shot("bu_f2_%s_chat_b.png" % mode)
        pick_scope("чат A")
        wait_state("Действует собственная версия чата")
        ma = snapshot()
        checks("%s: switching back to chat A restores its own prompt" % mode,
               ma["text"] == LOCAL_A and "чат A" in (ma["scope"] or ""),
               {"len": ma["textLen"], "scope": ma["scope"]})

    # Diagnostics: no uncaught page errors accumulated.
    errs = js("window.__buErrors || []") or []
    checks("%s: no uncaught page errors on normal paths" % mode,
           not errs, errs)

    total = len(c.items)
    failed = [x for x in c.items if not x["ok"]]
    out = {
        "mode": "independent MCP Browser Use browser_exec, own Chromium "
                "(not Playwright), isolated real-app stand",
        "candidate_source_commit": "23bfdfccfc0fed478d4ca7fde7fb059ec2981d68",
        "evidence_branch_head": "19b3e74cd0b0469b862f1256c08ece72e6cedba6",
        "viewport": "%dx%d" % (width, height),
        "observations": observations,
        "checks": c.items,
        "total_checks": total,
        "failed_checks": len(failed),
        "failures": failed,
    }
    path = CHECK_DIR + "/browser-use-%s.json" % mode
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print("BU-%s CHECKS=%d FAILED=%d" % (mode.upper(), total, len(failed)))
    for x in failed:
        print("BU-FAIL:", x["name"], x["details"][:300])


if __name__ == "__main__":
    run_flow(MODE)
