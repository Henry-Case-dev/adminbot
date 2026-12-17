"""Independent Browser Use (MCP browser_exec) checks for SHOP-UNIVERSAL-SCOPE-01.

Executed inside the Browser Use MCP server's own Chromium process (not
Playwright): exec(open(path).read()) with helpers new_tab/goto_url/js/
click_at_xy/capture_screenshot/cdp/wait_for_element/wait_for_load in scope.
Reads stand meta from BU_META and writes results/screenshots under BU_OUT.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

META_PATH = Path(os.environ.get(
    "BU_META", "/tmp/opencode/shop-universal-scope-visual/stand-bu/meta.json"))
OUT = Path(os.environ.get(
    "BU_OUT",
    "/scratch/worktrees/b09e23f3a1543f6e/SHOP-UNIVERSAL-SCOPE-VISUAL"
    "/evidence/shop-universal-scope-visual"))
PNG = OUT / "png"
JSON = OUT / "json"
RAW = OUT / "raw"
for p in (PNG, JSON, RAW):
    p.mkdir(parents=True, exist_ok=True)

META = json.loads(META_PATH.read_text(encoding="utf-8"))
BASE = "http://127.0.0.1:" + str(META["port"])
CHAT = str(META["chat_id"])
OWNER_INIT = META["init_data_owner"]
MEMBER_INIT = META["init_data_member"]
SETTING_KEY = "shop.task_scope.policy"
TASK_PRICE_MISSING = "Цена настроена некорректно"
TASK_PRICE_ERROR = "Цена настроена некорректно. Нужна настройка администратора."
GLOBAL_ONLY_NOTE = "Общая настройка бота: в отдельном чате не меняется."
DISABLED_TEST_REASON = ("Товар выключен — тестовый запуск недоступен. "
                        "Включите его в настройках.")
CHAT_GROUP_ONLY_NOTE = ("В группе только общие настройки бота — в отдельном "
                        "чате они не меняются.")
CHAT_GROUP_MIXED_NOTE = ("В чате меняются только параметры, доступные для "
                         "отдельного чата; общие настройки остаются "
                         "заблокированными.")
INTERNAL_TOKEN_RE = re.compile(
    r"(undefined|NaN|\[object Object\]|data-shop-|__visual__|"
    r"price_xtr|payable_price|local_pricing_override|task_scope_invalid|"
    r"ScopeConfigError|Traceback)")

CHECKS: list[dict] = []
LOG: list[str] = []
RUNS: dict = {}
FINDINGS: list[dict] = []


def log(msg: str) -> None:
    line = f"{datetime.datetime.now(datetime.timezone.utc).isoformat()} {msg}"
    LOG.append(line)
    print(msg, flush=True)


def check(name: str, cond: bool, detail=None) -> bool:
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok, "detail": None if ok else detail})
    if not ok:
        log(f"FAIL {name}: {str(detail)[:400]}")
    return ok


def finding(name: str, detail, severity: str = "P3") -> None:
    FINDINGS.append({"id": name, "severity": severity, "detail": detail})
    log(f"FINDING {name}: {str(detail)[:300]}")


def http_json(path: str, method: str = "GET", body=None,
              headers: dict | None = None):
    data = None
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed = json.loads(raw)
        except Exception:  # noqa: BLE001
            parsed = raw
        return exc.code, parsed


def headers(who: str, chat: bool = True) -> dict:
    hdr = {"X-Telegram-Init-Data": OWNER_INIT if who == "owner" else MEMBER_INIT}
    if chat:
        hdr["X-Chat-Id"] = CHAT
    return hdr


def stand_state() -> dict:
    return http_json("/__visual__/state")[1]


def visual_config(*, set_values=None, delete=None) -> None:
    body = {}
    if set_values:
        body["set"] = set_values
    if delete:
        body["delete"] = delete
    status, _ = http_json("/__visual__/config", "POST", body)
    if status != 200:
        raise RuntimeError(f"visual_config failed {status}")


def has_token(text: str):
    m = INTERNAL_TOKEN_RE.search(str(text or ""))
    return m.group(0) if m else None


def wait_absent(selector: str, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not js("!!document.querySelector(" + json.dumps(selector) + ")"):
            return True
        time.sleep(0.15)
    return False


def wait_present(selector: str, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if js("!!document.querySelector(" + json.dumps(selector) + ")"):
            return True
        time.sleep(0.15)
    return False


def click_sel(selector: str) -> None:
    js("(() => { const e = document.querySelector(" + json.dumps(selector)
       + "); if (e) e.scrollIntoView({block:'center', inline:'center'}); })()")
    time.sleep(0.18)
    box = js("(() => { const e = document.querySelector("
             + json.dumps(selector) + "); if (!e) return null;"
             " const r = e.getBoundingClientRect();"
             " return {x: r.left + r.width/2, y: r.top + r.height/2,"
             " w: r.width, h: r.height}; })()")
    if not box or box.get("w", 0) <= 0 or box.get("h", 0) <= 0:
        raise RuntimeError(f"click target missing/zero: {selector} {box}")
    click_at_xy(float(box["x"]), float(box["y"]))
    time.sleep(0.25)


def set_input(selector: str, text: str) -> bool:
    ok = js("(() => { const e = document.querySelector("
            + json.dumps(selector) + "); if (!e) return false; e.focus();"
            " const setter = Object.getOwnPropertyDescriptor("
            "window.HTMLInputElement.prototype, 'value').set;"
            " try { setter.call(e, " + json.dumps(text) + "); }"
            " catch (err) { e.value = " + json.dumps(text) + "; }"
            " e.dispatchEvent(new Event('input',{bubbles:true}));"
            " e.dispatchEvent(new Event('change',{bubbles:true})); return true; })()")
    time.sleep(0.2)
    return bool(ok)


def set_select(selector: str, value: str) -> bool:
    ok = js("(() => { const e = document.querySelector("
            + json.dumps(selector) + "); if (!e) return false; e.value = "
            + json.dumps(value) + ";"
            " e.dispatchEvent(new Event('change',{bubbles:true})); return true; })()")
    time.sleep(0.15)
    return bool(ok)


def set_viewport(width: int, height: int, mobile: bool) -> None:
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,
        deviceScaleFactor=1, mobile=mobile, screenWidth=width,
        screenHeight=height)
    time.sleep(0.15)


def safe_goto(url: str) -> None:
    try:
        goto_url(url)
    except Exception as exc:  # noqa: BLE001
        text = str(exc).lower()
        if "beforeunload" in text or "javascript dialog" in text or "dialog" in text:
            try:
                cdp("Page.handleJavaScriptDialog", accept=True)
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.25)
            goto_url(url)
        else:
            raise


def open_page(role: str = "owner", width: int = 1280, height: int = 900,
              mobile: bool = False, chat: bool = True,
              path: str = "/web/#/shop") -> None:
    set_viewport(width, height, mobile)
    bootstrap = "/web/" if path == "/web/shop" else "/web/shop"
    safe_goto(BASE + bootstrap)
    wait_for_load()
    init = OWNER_INIT if role == "owner" else MEMBER_INIT
    js("(() => { try { sessionStorage.setItem('adminbot.initData', "
       + json.dumps(init) + ");"
       + (" localStorage.setItem('adminbot.active_chat_id', "
          + json.dumps(CHAT) + ");" if chat else
          " localStorage.removeItem('adminbot.active_chat_id');")
       + " } catch (e) {} })()")
    safe_goto(BASE + path)
    wait_for_load()
    wait_present("[data-shop-products]", 25)
    time.sleep(0.7)
    for _ in range(8):
        if not js("!!document.querySelector('.toast')"):
            break
        time.sleep(0.4)


def reload_shop(chat: bool = True) -> None:
    safe_goto(BASE + "/web/shop")
    wait_for_load()
    safe_goto(BASE + "/web/#/shop")
    wait_for_load()
    wait_present("[data-shop-products]", 25)
    time.sleep(0.6)


def shot(name: str) -> str:
    path = PNG / f"browseruse-{name}.png"
    capture_screenshot(str(path))
    log(f"screenshot {path.name}")
    return str(path)


JS_SCOPE = r"""(() => {
  const root = document.querySelector('[data-shop-task-scope]');
  if (!root) return {present: false};
  const visible = el => { const r = el.getBoundingClientRect(); return r.width>0 && r.height>0; };
  const selects = [...root.querySelectorAll('select')].filter(visible).map(s => {
    const r = s.getBoundingClientRect();
    return {left: Math.round(r.left), right: Math.round(r.right),
            value: s.value, disabled: !!s.disabled,
            label: s.getAttribute('aria-label') || ''};
  });
  const buttons = [...root.querySelectorAll('button')].filter(visible).map(b => {
    const r = b.getBoundingClientRect();
    return {text: (b.innerText||'').replace(/\s+/g,' ').trim().slice(0,80),
            left: Math.round(r.left), right: Math.round(r.right)};
  });
  const paramRow = key => {
    const r = root.querySelector('[data-shop-task-scope-param="' + key + '"]');
    if (!r) return null;
    const rd = r.querySelector('[data-shop-task-scope-param-read]');
    const wr = r.querySelector('[data-shop-task-scope-param-write]');
    const notes = [...r.querySelectorAll('[data-shop-task-scope-param-scope-note]')];
    return {text: (r.innerText||'').replace(/\s+/g,' ').trim(),
            keyInText: (r.innerText||'').includes(key),
            subs: [...r.querySelectorAll('.shop-task-scope-sub')].map(x => (x.innerText||'').replace(/\s+/g,' ').trim()),
            notes: notes.map(x => (x.innerText||'').replace(/\s+/g,' ').trim()),
            noteIds: notes.map(x => x.id || ''),
            readDisabled: rd ? !!rd.disabled : null,
            writeDisabled: wr ? !!wr.disabled : null,
            readValue: rd ? rd.value : null, writeValue: wr ? wr.value : null,
            readTitle: rd ? rd.getAttribute('title') : null,
            writeTitle: wr ? wr.getAttribute('title') : null,
            writeAriaDescribedby: wr ? wr.getAttribute('aria-describedby') : null,
            readAriaDescribedby: rd ? rd.getAttribute('aria-describedby') : null};
  };
  const paramGroupRow = id => {
    const g = root.querySelector('[data-shop-task-scope-param-group="' + id + '"]');
    if (!g) return null;
    const rd = g.querySelector('select[data-shop-task-scope-param-group-read]');
    const wr = g.querySelector('select[data-shop-task-scope-param-group-write]');
    const notes = [...g.querySelectorAll('[data-shop-task-scope-param-group-note]')];
    return {text: (g.innerText||'').replace(/\s+/g,' ').trim(),
            readDisabled: rd ? !!rd.disabled : null,
            writeDisabled: wr ? !!wr.disabled : null,
            readValue: rd ? rd.value : null,
            writeValue: wr ? wr.value : null,
            writeTitle: wr ? wr.getAttribute('title') : null,
            notes: notes.map(x => (x.innerText||'').replace(/\s+/g,' ').trim())};
  };
  const moduleRow = id => {
    const r = root.querySelector('[data-shop-task-scope-module="' + id + '"]');
    if (!r) return null;
    const rd = r.querySelector('[data-shop-task-scope-module-read]');
    const wr = r.querySelector('[data-shop-task-scope-module-write]');
    return {text: (r.innerText||'').replace(/\s+/g,' ').trim(),
            readDisabled: rd ? !!rd.disabled : null,
            writeDisabled: wr ? !!wr.disabled : null,
            readValue: rd ? rd.value : null, writeValue: wr ? wr.value : null};
  };
  const gateInfo = gate => {
    const s = root.querySelector('[data-shop-task-scope-gate="' + gate + '"]');
    if (!s) return null;
    return {value: s.value, disabled: !!s.disabled,
            options: [...s.options].map(o => ({value: o.value, text: o.textContent.trim()}))};
  };
  const val = sel => { const s = root.querySelector(sel); return s ? s.value : null; };
  const txt = sel => { const s = root.querySelector(sel); return s ? (s.innerText||'').replace(/\s+/g,' ').trim() : ''; };
  const paramsBox = root.querySelector('[data-shop-task-scope-params]');
  const panel = root.closest('.shop-modal__panel');
  const group = root.querySelector('[data-shop-task-scope-param-group="flags_module_summary"]');
  return {
    present: true,
    loading: !!root.querySelector('[data-shop-task-scope-loading]'),
    error: txt('[data-shop-task-scope-error]'),
    sectionTitle: (() => {
      const t = [...root.children].find(c => c.classList && c.classList.contains('shop-section-head__title'));
      return t ? (t.innerText||'').trim() : '';
    })(),
    scopeText: txt('[data-shop-task-scope-scope]'),
    hasReset: !!root.querySelector('[data-shop-task-scope-reset]'),
    tabs: [...root.querySelectorAll('[data-shop-task-scope-tab]')].map(b => ({
      id: b.getAttribute('data-shop-task-scope-tab'),
      text: (b.innerText||'').trim(),
      selected: b.getAttribute('aria-selected') === 'true'})),
    toolCount: root.querySelectorAll('[data-shop-task-scope-tool]').length,
    toolGroups: root.querySelectorAll('[data-shop-task-scope-tool-group]').length,
    paramGroups: root.querySelectorAll('[data-shop-task-scope-param-group]').length,
    paramRows: root.querySelectorAll('[data-shop-task-scope-param]').length,
    moduleCount: root.querySelectorAll('[data-shop-task-scope-module]').length,
    moduleAreas: root.querySelectorAll('[data-shop-task-scope-module-area]').length,
    gates: {read: gateInfo('read'), write: gateInfo('write')},
    sendMessageValue: val('[data-shop-task-scope-tool="send_message"] select'),
    externalReadGroupValue: val('[data-shop-task-scope-tool-group="external_read"] select'),
    summaryModuleValue: val('[data-shop-task-scope-module="summary"] select[data-shop-task-scope-module-write]'),
    summaryParamGroupWriteValue: val('[data-shop-task-scope-param-group="flags_module_summary"] select[data-shop-task-scope-param-group-write]'),
    modelsMainGroup: paramGroupRow('models_main'),
    memoryRandomGroup: paramGroupRow('memory_random'),
    summaryParamGroup: paramGroupRow('flags_module_summary'),
    individualParam: paramRow('flags.summary_enabled'),
    criticalParam: paramRow('keys.llm_api_key'),
    globalOnlyParam: paramRow('models.llm_model_name'),
    randomGlobalOnlyParam: paramRow('random.primary_provider'),
    emptyStates: [...root.querySelectorAll('[data-shop-task-scope-empty]')].map(e => ({
      text: (e.innerText||'').trim(), role: e.getAttribute('role') || '',
      visible: visible(e)})),
    paramKeyLeaks: [...root.querySelectorAll('[data-shop-task-scope-param]')]
      .map(r => ({key: r.getAttribute('data-shop-task-scope-param') || '',
                  leak: (r.innerText||'').includes(r.getAttribute('data-shop-task-scope-param') || '')}))
      .filter(x => x.leak).map(x => x.key),
    criticalModule: moduleRow('embeddings'),
    paramsListText: paramsBox ? (paramsBox.innerText||'').replace(/\s+/g,' ').trim() : null,
    groupToggle: group ? (() => {
      const t = group.querySelector('.shop-task-scope-toggle');
      return t ? {expanded: t.getAttribute('aria-expanded'),
                  rows: group.querySelectorAll('[data-shop-task-scope-param]').length}
               : null;
    })() : null,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    clippedSelects: selects.filter(s => s.left < -1 || s.right > window.innerWidth + 1),
    scopeOverflow: root.scrollWidth - root.clientWidth,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    bodyScrollable: (() => {
      const body = panel ? panel.querySelector('.shop-modal__body') : null;
      return body ? {scrollHeight: body.scrollHeight, clientHeight: body.clientHeight,
                     scrollTop: body.scrollTop} : null;
    })(),
    text: (root.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 12000)};
})()"""

JS_EDITOR = r"""(() => {
  const e = document.querySelector('[data-shop-admin-editor]');
  if (!e) return {open: false};
  const panel = e.querySelector('.shop-modal__panel');
  const visible = el => { const r = el.getBoundingClientRect(); return r.width>0 && r.height>0; };
  const buttons = [...e.querySelectorAll('button')].filter(visible).map(b => {
    const r = b.getBoundingClientRect();
    return {text: (b.innerText||'').replace(/\s+/g,' ').trim().slice(0,80),
            left: Math.round(r.left), right: Math.round(r.right)};
  });
  const save = e.querySelector('[data-shop-admin-save]');
  return {open: true,
    title: ((e.querySelector('.shop-modal__title') || {}).innerText || '').trim(),
    scope: ((e.querySelector('[data-shop-admin-editor-scope]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    error: ((e.querySelector('[data-shop-admin-error]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    notice: ((e.querySelector('[data-shop-admin-notice]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    saveDisabled: save ? !!save.disabled : null,
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    text: (e.innerText || '').replace(/\s+/g,' ').trim().slice(0, 12000)};
})()"""

JS_STOREFRONT = r"""(() => {
  const page = document.querySelector('[data-shop-page]');
  if (!page) return {open: false};
  const cards = [...document.querySelectorAll('[data-shop-product]')].map(e => ({
    key: e.getAttribute('data-shop-product'),
    price: ((e.querySelector('.shop-card__price') || {}).innerText || '').trim(),
    privilege: ((e.querySelector('[data-shop-card-privilege]') || {}).innerText || '').trim(),
    text: (e.innerText || '').replace(/\s+/g,' ').trim()}));
  const visible = el => { const r=el.getBoundingClientRect(); return r.width>0 && r.height>0; };
  const buttons = [...document.querySelectorAll('[data-shop-page] button')].filter(visible).map(b => {
    const r=b.getBoundingClientRect();
    return {text:(b.innerText||'').trim().slice(0,60), left:Math.round(r.left), right:Math.round(r.right)};
  });
  return {open: true,
    compact: window.location.pathname === '/web/shop',
    keys: cards.map(c => c.key), cards,
    adminOpenVisible: !!document.querySelector('[data-shop-admin-open]'),
    adminShellPresent: !!document.querySelector('[data-shop-admin]'),
    editorPresent: !!document.querySelector('[data-shop-admin-editor]'),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    error: ((document.querySelector('.shop-note--err') || {}).innerText || '').trim(),
    bodyText: (document.body.innerText || '').replace(/\s+/g,' ').trim().slice(0,6000)};
})()"""

JS_CHECKOUT = r"""(() => {
  const m = document.querySelector('[data-shop-checkout]');
  if (!m) return {open: false};
  const panel = m.querySelector('.shop-modal__panel');
  const visible = el => { const r = el.getBoundingClientRect(); return r.width>0 && r.height>0; };
  const buttons = [...m.querySelectorAll('button')].filter(visible).map(b => {
    const r=b.getBoundingClientRect();
    return {text:(b.innerText||'').trim().slice(0,80), left:Math.round(r.left), right:Math.round(r.right)};
  });
  const confirm = m.querySelector('[data-shop-confirm]');
  return {open: true,
    text: (m.innerText || '').replace(/\s+/g,' ').trim().slice(0,5000),
    confirmText: confirm ? (confirm.innerText||'').trim() : null,
    confirmDisabled: confirm ? !!confirm.disabled : null,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1)};
})()"""


def open_task_scope() -> None:
    if not js("!!document.querySelector('[data-shop-admin]')"):
        click_sel("[data-shop-admin-open]")
        wait_present("[data-shop-admin-product]", 20)
        time.sleep(0.3)
    click_sel('[data-shop-admin-product="task"] button')
    wait_present("[data-shop-admin-editor]", 20)
    deadline = time.time() + 25
    while time.time() < deadline:
        state = js("(() => { const r=document.querySelector('[data-shop-task-scope]');"
                   " return r && !r.querySelector('[data-shop-task-scope-loading]')"
                   " && (r.querySelector('[data-shop-task-scope-tools]')"
                   " || r.querySelector('[data-shop-task-scope-params]')"
                   " || r.querySelector('[data-shop-task-scope-modules]')"
                   " || r.querySelector('[data-shop-task-scope-error]')); })()")
        if state:
            break
        time.sleep(0.2)
    time.sleep(0.3)


def close_editor() -> None:
    if js("!!document.querySelector('[data-shop-admin-editor]')"):
        click_sel("[data-shop-admin-cancel]")
        if not wait_absent("[data-shop-admin-editor]", 10):
            if js("!!document.querySelector('[data-shop-admin-leave-discard]')"):
                click_sel("[data-shop-admin-leave-discard]")
                wait_absent("[data-shop-admin-editor]", 10)
        time.sleep(0.25)


def save_editor() -> str:
    click_sel("[data-shop-admin-save]")
    wait_absent("[data-shop-admin-editor]", 20)
    time.sleep(0.6)
    if wait_present("[data-shop-admin-notice]", 8):
        return js("(() => { const n=document.querySelector('[data-shop-admin-notice]');"
                  " return n ? n.innerText.trim() : ''; })()")
    return ""


def scope_common(name: str, data: dict) -> None:
    check(f"{name}.present", data.get("present") is True, data)
    check(f"{name}.not_loading", not data.get("loading"), data.get("loading"))
    check(f"{name}.no_error", data.get("error") == "", data.get("error"))
    check(f"{name}.section_title",
          data.get("sectionTitle") == "Доступные возможности",
          data.get("sectionTitle"))
    check(f"{name}.tabs",
          {t["id"] for t in data.get("tabs") or []}
          == {"tools", "params", "modules"}, data.get("tabs"))
    check(f"{name}.no_doc_overflow",
          data.get("docOverflow", 99) <= 2, data.get("docOverflow"))
    check(f"{name}.no_panel_overflow",
          data.get("panelOverflow", 99) <= 1
          and data.get("scopeOverflow", 99) <= 1,
          (data.get("panelOverflow"), data.get("scopeOverflow")))
    check(f"{name}.no_clipped_controls",
          not data.get("clippedButtons") and not data.get("clippedSelects"),
          (data.get("clippedButtons"), data.get("clippedSelects")))
    tok = has_token(data.get("text") or "")
    check(f"{name}.no_internal_tokens", tok is None, tok)
    ed = js(JS_EDITOR)
    check(f"{name}.editor_no_overflow",
          ed.get("overflow", 99) <= 2 and ed.get("panelOverflow", 99) <= 1,
          (ed.get("overflow"), ed.get("panelOverflow")))
    RUNS[name] = {"scope": data, "editor": ed}


try:
    cdp("Page.handleJavaScriptDialog", accept=True)
except Exception:  # noqa: BLE001
    pass
log(f"BROWSER_USE_START candidate={META.get('product_candidate')} "
    f"tree={META.get('product_candidate_tree')} base={BASE}")
try:
    new_tab(BASE + "/web/")
    wait_for_load()
except Exception as exc:  # noqa: BLE001
    log(f"new_tab note: {exc}")
log(f"browser_info={page_info()}")
api_scope0 = http_json("/api/shop/admin/task-scope", headers=headers("owner", False))[1]
param_desc = {p["key"]: (p.get("description") or "")
              for p in api_scope0["catalog"]["params"]}

# ── 1. Owner 1280 global scope ────────────────────────────────────────────
open_page(role="owner", width=1280, height=900, mobile=False, chat=False)
store = js(JS_STOREFRONT)
check("bu-owner-1280.storefront",
      "task" in store["keys"] and store["adminOpenVisible"] is True, store)
open_task_scope()
sc = js(JS_SCOPE)
shot("owner-1280-task-scope-global-tools")
scope_common("bu-global-1280", sc)
check("bu-global-1280.scope_label",
      "Общая настройка" in sc["scopeText"], sc["scopeText"])
check("bu-global-1280.no_reset", sc["hasReset"] is False, sc["hasReset"])
check("bu-global-1280.gates_default",
      sc["gates"]["read"]["value"] == ""
      and sc["gates"]["write"]["value"] == ""
      and [o["value"] for o in sc["gates"]["read"]["options"]]
      == ["", "allow", "deny"]
      and sc["gates"]["read"]["options"][0]["text"] == "По умолчанию",
      sc["gates"])
check("bu-global-1280.tools_loaded",
      sc["toolCount"] >= 20 and sc["toolGroups"] >= 3, sc)

click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.3)
sp = js(JS_SCOPE)
check("bu-global-1280.param_groups_loaded", sp["paramGroups"] >= 100,
      sp["paramGroups"])
check("bu-global-1280.group_controls_global_enabled",
      sp["modelsMainGroup"] is not None
      and sp["modelsMainGroup"]["writeDisabled"] is False
      and not sp["modelsMainGroup"]["notes"]
      and not sp["modelsMainGroup"]["writeTitle"]
      and sp["memoryRandomGroup"] is not None
      and sp["memoryRandomGroup"]["writeDisabled"] is False
      and not sp["memoryRandomGroup"]["notes"],
      {"models": sp["modelsMainGroup"], "memory": sp["memoryRandomGroup"]})
check("bu-global-1280.group_collapsed",
      sp["groupToggle"] and sp["groupToggle"]["expanded"] == "false"
      and sp["groupToggle"]["rows"] == 0, sp["groupToggle"])
click_sel('[data-shop-task-scope-param-group="flags_module_summary"] .shop-task-scope-toggle')
time.sleep(0.25)
sp2 = js(JS_SCOPE)
check("bu-global-1280.group_expanded",
      sp2["groupToggle"]["expanded"] == "true"
      and sp2["groupToggle"]["rows"] >= 1, sp2["groupToggle"])
check("bu-global-1280.expanded_group_no_key_leak",
      not sp2["paramKeyLeaks"], sp2["paramKeyLeaks"])
click_sel('[data-shop-task-scope-param-group="flags_module_summary"] .shop-task-scope-toggle')
time.sleep(0.25)
sp3 = js(JS_SCOPE)
check("bu-global-1280.group_collapsed_again",
      sp3["groupToggle"]["expanded"] == "false"
      and sp3["groupToggle"]["rows"] == 0, sp3["groupToggle"])

set_input("[data-shop-task-scope-search]", "models.llm_model_name")
time.sleep(0.35)
gglob = js(JS_SCOPE)
gp = gglob["globalOnlyParam"]
check("bu-global-1280.global_only_global_editable",
      gp is not None and gp["readDisabled"] is False
      and gp["writeDisabled"] is False
      and not gp["notes"] and not gp["writeTitle"], gp)
check("bu-global-1280.global_only_key_hidden_description",
      gp is not None and gp["keyInText"] is False
      and "models.llm_model_name" not in gp["text"]
      and param_desc.get("models.llm_model_name")
      and param_desc["models.llm_model_name"] in gp["text"], gp)

set_input("[data-shop-task-scope-search]", "llm_api_key")
time.sleep(0.35)
crit = js(JS_SCOPE)
shot("owner-1280-task-scope-params-critical")
cp = crit["criticalParam"]
check("bu-global-1280.critical_param_locked",
      cp is not None and cp["readDisabled"] is True
      and cp["writeDisabled"] is True
      and "Недоступно в поручениях." in cp["text"]
      and "Недоступно в поручениях." in cp["notes"], cp)
check("bu-global-1280.critical_param_key_hidden_description",
      cp is not None and cp["keyInText"] is False
      and "keys.llm_api_key" not in cp["text"]
      and param_desc.get("keys.llm_api_key")
      and param_desc["keys.llm_api_key"] in cp["text"], cp)

set_input("[data-shop-task-scope-search]", "bu_no_such_item_98765")
time.sleep(0.35)
empty = js(JS_SCOPE)
shot("owner-1280-task-scope-params-empty-search")
check("bu-global-1280.empty_search_params",
      empty["paramRows"] == 0 and empty["paramGroups"] == 0
      and any(e["visible"] and e["role"] == "status"
              and e["text"] == "Ничего не найдено"
              for e in empty["emptyStates"]),
      {"rows": empty["paramRows"], "empty": empty["emptyStates"]})
set_input("[data-shop-task-scope-search]", "")
time.sleep(0.25)
restored = js(JS_SCOPE)
check("bu-global-1280.empty_query_groups_visible",
      restored["paramGroups"] >= 100 and not restored["emptyStates"], restored)

click_sel('[data-shop-task-scope-tab="tools"]')
time.sleep(0.25)
set_input("[data-shop-task-scope-search]", "bu_no_such_tool_98765")
time.sleep(0.35)
et = js(JS_SCOPE)
shot("owner-1280-task-scope-tools-empty-search")
check("bu-global-1280.empty_search_tools",
      et["toolCount"] == 0 and et["toolGroups"] == 0
      and any(e["visible"] and e["role"] == "status"
              and e["text"] == "Ничего не найдено"
              for e in et["emptyStates"]), et)
set_input("[data-shop-task-scope-search]", "")
time.sleep(0.25)
etr = js(JS_SCOPE)
check("bu-global-1280.empty_query_tools_visible",
      etr["toolCount"] >= 20 and etr["toolGroups"] >= 3
      and not etr["emptyStates"], etr)

click_sel('[data-shop-task-scope-tab="modules"]')
time.sleep(0.3)
set_input("[data-shop-task-scope-search]", "bu_no_such_module_98765")
time.sleep(0.35)
em = js(JS_SCOPE)
shot("owner-1280-task-scope-modules-empty-search")
check("bu-global-1280.empty_search_modules",
      em["moduleCount"] == 0 and em["moduleAreas"] == 0
      and any(e["visible"] and e["role"] == "status"
              and e["text"] == "Ничего не найдено"
              for e in em["emptyStates"]), em)
set_input("[data-shop-task-scope-search]", "")
time.sleep(0.25)
click_sel('[data-shop-task-scope-tab="modules"]')
time.sleep(0.25)
sm = js(JS_SCOPE)
shot("owner-1280-task-scope-modules-critical")
check("bu-global-1280.modules_loaded",
      sm["moduleCount"] >= 15 and sm["moduleAreas"] >= 3, sm)
check("bu-global-1280.critical_module_locked",
      sm["criticalModule"] is not None
      and sm["criticalModule"]["writeDisabled"] is True
      and sm["criticalModule"]["readDisabled"] is False
      and "недоступно для изменения" in sm["criticalModule"]["text"],
      sm["criticalModule"])

# Apply global changes
click_sel('[data-shop-task-scope-tab="tools"]')
time.sleep(0.25)
set_select('[data-shop-task-scope-tool="send_message"] select', "deny")
set_select('[data-shop-task-scope-tool-group="external_read"] select', "allow")
set_select('[data-shop-task-scope-gate="read"]', "allow")
set_select('[data-shop-task-scope-gate="write"]', "allow")
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.25)
set_input("[data-shop-task-scope-search]", "flags.summary_enabled")
time.sleep(0.3)
ip = js(JS_SCOPE)["individualParam"]
check("bu-global-1280.individual_param_key_hidden",
      ip is not None and ip["keyInText"] is False
      and "flags.summary_enabled" not in ip["text"]
      and param_desc.get("flags.summary_enabled")
      and param_desc["flags.summary_enabled"] in ip["text"]
      and not ip["notes"], ip)
set_select('[data-shop-task-scope-param="flags.summary_enabled"] select[data-shop-task-scope-param-read]', "allow")
set_select('[data-shop-task-scope-param="flags.summary_enabled"] select[data-shop-task-scope-param-write]', "deny")
set_input("[data-shop-task-scope-search]", "")
time.sleep(0.25)
set_select('[data-shop-task-scope-param-group="flags_module_summary"] select[data-shop-task-scope-param-group-write]', "deny")
set_select('[data-shop-task-scope-param-group="models_main"] select[data-shop-task-scope-param-group-write]', "deny")
click_sel('[data-shop-task-scope-tab="modules"]')
time.sleep(0.25)
set_select('[data-shop-task-scope-module="summary"] select[data-shop-task-scope-module-write]', "deny")
set_select('[data-shop-task-scope-module-area="autonomy"] select[data-shop-task-scope-module-area-write]', "allow")
notice = save_editor()
check("bu-global-1280.save_notice", notice == "Настройки сохранены.", notice)
shot("owner-1280-task-scope-saved-notice")
state = stand_state()
policy = state["values"].get(SETTING_KEY) or {}
check("bu-global-1280.policy_saved",
      (policy.get("tools") or {}).get("send_message") == "deny"
      and (policy.get("tool_groups") or {}).get("external_read") == "allow"
      and policy.get("read_access") == "allow"
      and policy.get("write_access") == "allow"
      and (policy.get("params_read") or {}).get("flags.summary_enabled") == "allow"
      and (policy.get("params_write") or {}).get("flags.summary_enabled") == "deny"
      and (policy.get("param_groups_write") or {}).get("flags_module_summary") == "deny"
      and (policy.get("param_groups_write") or {}).get("models_main") == "deny"
      and (policy.get("modules_write") or {}).get("summary") == "deny"
      and (policy.get("module_areas_write") or {}).get("autonomy") == "allow",
      policy)
api = http_json("/api/shop/admin/task-scope", headers=headers("owner", False))[1]
tools = {t["name"]: t for t in api["catalog"]["tools"]}
params = {p["key"]: p for p in api["catalog"]["params"]}
pgroups = {g["id"]: g for g in api["catalog"]["param_groups"]}
mods = {m["id"]: m for m in api["catalog"]["modules"]}
areas = {a["id"]: a for a in api["catalog"]["module_areas"]}
check("bu-global-1280.api_effective",
      tools["send_message"]["effective_state"] == "deny"
      and params["flags.summary_enabled"]["effective_read"] == "allow"
      and params["flags.summary_enabled"]["effective_write"] == "deny"
      and pgroups["flags_module_summary"]["effective_write"] == "deny"
      and pgroups["models_main"]["effective_write"] == "deny"
      and pgroups["models_main"]["chat_write_available"] is False
      and pgroups["memory_random"]["chat_write_available"] is True
      and pgroups["memory_random"]["chat_write_mixed"] is True
      and mods["summary"]["effective_write"] == "deny"
      and areas["autonomy"]["effective_write"] == "allow"
      and api["policy"]["gates"]["read_access"]["effective"] == "allow"
      and api["policy"]["gates"]["write_access"]["effective"] == "allow",
      {"tool": tools["send_message"], "param": params["flags.summary_enabled"],
       "area": areas["autonomy"], "gates": api["policy"]["gates"]})
open_task_scope()
ro = js(JS_SCOPE)
check("bu-global-1280.reopen_values",
      ro["sendMessageValue"] == "deny"
      and ro["externalReadGroupValue"] == "allow"
      and ro["gates"]["read"]["value"] == "allow"
      and ro["gates"]["write"]["value"] == "allow", ro)
shot("owner-1280-task-scope-reopen")
scope_common("bu-global-1280-reopen", ro)
close_editor()
reload_shop(chat=False)
open_task_scope()
rl = js(JS_SCOPE)
check("bu-global-1280.reload_values",
      rl["sendMessageValue"] == "deny"
      and rl["externalReadGroupValue"] == "allow"
      and rl["gates"]["read"]["value"] == "allow"
      and rl["gates"]["write"]["value"] == "allow", rl)
shot("owner-1280-task-scope-reload")
close_editor()

# ── 2. Owner 1280 chat scope override/reset ───────────────────────────────
open_page(role="owner", width=1280, height=900, mobile=False, chat=True)
open_task_scope()
ci = js(JS_SCOPE)
shot("owner-1280-task-scope-chat-inherit")
check("bu-chat-1280.inherit_label",
      "Наследуется общая настройка" in ci["scopeText"], ci["scopeText"])
check("bu-chat-1280.inherit_values",
      ci["sendMessageValue"] == "" and ci["externalReadGroupValue"] == ""
      and ci["gates"]["read"]["value"] == ""
      and ci["gates"]["write"]["value"] == ""
      and ci["gates"]["read"]["options"][0]["text"] == "Наследуется"
      and ci["hasReset"] is False, ci)
scope_common("bu-chat-1280-inherit", ci)
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.25)
set_input("[data-shop-task-scope-search]", "models.llm_model_name")
time.sleep(0.3)
cg = js(JS_SCOPE)
gp = cg["globalOnlyParam"]
shot("owner-1280-task-scope-chat-global-only-disabled")
check("bu-chat-1280.global_only_write_disabled",
      gp is not None and gp["readDisabled"] is False
      and gp["writeDisabled"] is True, gp)
check("bu-chat-1280.global_only_scope_note",
      gp is not None and GLOBAL_ONLY_NOTE in gp["notes"]
      and GLOBAL_ONLY_NOTE in gp["text"]
      and gp["writeTitle"] == GLOBAL_ONLY_NOTE
      and gp["writeAriaDescribedby"] in gp["noteIds"], gp)
check("bu-chat-1280.global_only_key_hidden_description",
      gp is not None and gp["keyInText"] is False
      and "models.llm_model_name" not in gp["text"]
      and param_desc.get("models.llm_model_name")
      and param_desc["models.llm_model_name"] in gp["text"], gp)

set_input("[data-shop-task-scope-search]", "random.primary_provider")
time.sleep(0.3)
rg = js(JS_SCOPE)
rp = rg["randomGlobalOnlyParam"]
shot("owner-1280-task-scope-chat-random-global-only")
check("bu-chat-1280.random_global_only_note",
      rp is not None and rp["writeDisabled"] is True
      and GLOBAL_ONLY_NOTE in rp["notes"]
      and GLOBAL_ONLY_NOTE in rp["text"]
      and rp["writeTitle"] == GLOBAL_ONLY_NOTE
      and rp["writeAriaDescribedby"] in rp["noteIds"]
      and rp["keyInText"] is False, rp)

set_input("[data-shop-task-scope-search]", "flags.summary_enabled")
time.sleep(0.3)
ip = js(JS_SCOPE)["individualParam"]
check("bu-chat-1280.per_chat_param_editable_no_note",
      ip is not None and ip["readDisabled"] is False
      and ip["writeDisabled"] is False
      and not ip["notes"] and not ip["writeTitle"]
      and not ip["writeAriaDescribedby"]
      and ip["keyInText"] is False, ip)

set_input("[data-shop-task-scope-search]", "llm_api_key")
time.sleep(0.3)
cc = js(JS_SCOPE)
cp = cc["criticalParam"]
check("bu-chat-1280.critical_param_still_locked",
      cp is not None and cp["readDisabled"] is True
      and cp["writeDisabled"] is True
      and "Недоступно в поручениях." in cp["text"]
      and "Недоступно в поручениях." in cp["notes"]
      and cp["keyInText"] is False
      and "keys.llm_api_key" not in cp["text"], cp)
set_input("[data-shop-task-scope-search]", "")
time.sleep(0.2)
grp = js(JS_SCOPE)
mmg = grp["modelsMainGroup"]
mrg = grp["memoryRandomGroup"]
sgrp = grp["summaryParamGroup"]
shot("owner-1280-task-scope-chat-group-notes")
check("bu-chat-1280.models_main_group_blocked_note",
      mmg is not None and mmg["writeDisabled"] is True
      and mmg["writeValue"] == ""
      and mmg["notes"] == [CHAT_GROUP_ONLY_NOTE]
      and mmg["writeTitle"] == CHAT_GROUP_ONLY_NOTE
      and CHAT_GROUP_ONLY_NOTE in mmg["text"], mmg)
check("bu-chat-1280.memory_random_group_mixed_note",
      mrg is not None and mrg["writeDisabled"] is False
      and mrg["notes"] == [CHAT_GROUP_MIXED_NOTE]
      and mrg["writeTitle"] == CHAT_GROUP_MIXED_NOTE
      and CHAT_GROUP_MIXED_NOTE in mrg["text"], mrg)
check("bu-chat-1280.all_perchat_group_no_note",
      sgrp is not None and sgrp["writeDisabled"] is False
      and not sgrp["notes"] and not sgrp["writeTitle"], sgrp)
check("bu-chat-1280.group_controls_no_overflow",
      grp["docOverflow"] <= 2 and grp["panelOverflow"] <= 1
      and not grp["clippedButtons"] and not grp["clippedSelects"], grp)
click_sel('[data-shop-task-scope-tab="tools"]')
time.sleep(0.25)
set_select('[data-shop-task-scope-tool="send_message"] select', "allow")
set_select('[data-shop-task-scope-tool-group="external_read"] select', "deny")
set_select('[data-shop-task-scope-gate="read"]', "deny")
set_select('[data-shop-task-scope-gate="write"]', "allow")
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.25)
set_input("[data-shop-task-scope-search]", "flags.summary_enabled")
time.sleep(0.3)
set_select('[data-shop-task-scope-param="flags.summary_enabled"] select[data-shop-task-scope-param-read]', "deny")
set_select('[data-shop-task-scope-param="flags.summary_enabled"] select[data-shop-task-scope-param-write]', "allow")
set_input("[data-shop-task-scope-search]", "")
time.sleep(0.25)
set_select('[data-shop-task-scope-param-group="flags_module_summary"] select[data-shop-task-scope-param-group-write]', "allow")
set_select('[data-shop-task-scope-param-group="memory_random"] select[data-shop-task-scope-param-group-write]', "allow")
click_sel('[data-shop-task-scope-tab="modules"]')
time.sleep(0.25)
set_select('[data-shop-task-scope-module="summary"] select[data-shop-task-scope-module-write]', "allow")
set_select('[data-shop-task-scope-module-area="autonomy"] select[data-shop-task-scope-module-area-write]', "deny")
notice = save_editor()
check("bu-chat-1280.save_notice", notice == "Настройки сохранены.", notice)
state = stand_state()
chat_policy = ((state["chat_overrides"].get(CHAT) or {})
               .get("overrides") or {}).get(SETTING_KEY)
check("bu-chat-1280.override_saved",
      (chat_policy or {}).get("tools", {}).get("send_message") == "allow"
      and (chat_policy or {}).get("tool_groups", {}).get("external_read") == "deny"
      and (chat_policy or {}).get("read_access") == "deny"
      and (chat_policy or {}).get("write_access") == "allow"
      and (chat_policy or {}).get("params_read", {}).get("flags.summary_enabled") == "deny"
      and (chat_policy or {}).get("params_write", {}).get("flags.summary_enabled") == "allow"
      and (chat_policy or {}).get("param_groups_write", {}).get("flags_module_summary") == "allow"
      and (chat_policy or {}).get("param_groups_write", {}).get("memory_random") == "allow"
      and (chat_policy or {}).get("modules_write", {}).get("summary") == "allow"
      and (chat_policy or {}).get("module_areas_write", {}).get("autonomy") == "deny",
      chat_policy)
api_chat = http_json("/api/shop/admin/task-scope", headers=headers("owner", True))[1]
ctools = {t["name"]: t for t in api_chat["catalog"]["tools"]}
cparams = {p["key"]: p for p in api_chat["catalog"]["params"]}
cmods = {m["id"]: m for m in api_chat["catalog"]["modules"]}
careas = {a["id"]: a for a in api_chat["catalog"]["module_areas"]}
check("bu-chat-1280.api_effective",
      ctools["send_message"]["effective_state"] == "allow"
      and ctools["send_message"]["global_state"] == "deny"
      and ctools["send_message"]["chat_state"] == "allow"
      and cparams["flags.summary_enabled"]["effective_write"] == "allow"
      and cparams["flags.summary_enabled"]["global_write"] == "deny"
      and cparams["models.llm_model_name"]["effective_read"] == "deny"
      and cparams["models.llm_model_name"]["effective_read_reason"] == "read_access_denied"
      and cparams["models.llm_model_name"]["global_read"] == "allow"
      and cmods["summary"]["effective_write"] == "allow"
      and cmods["summary"]["global_write"] == "deny"
      and careas["autonomy"]["effective_write"] == "deny"
      and careas["autonomy"]["global_write"] == "allow",
      {"tool": ctools["send_message"],
       "param": cparams["flags.summary_enabled"],
       "gate_param": cparams["models.llm_model_name"],
       "area": careas["autonomy"]})
cpgroups = {g["id"]: g for g in api_chat["catalog"]["param_groups"]}
check("bu-chat-1280.api_f1_group_truth",
      cparams["models.llm_model_name"]["effective_write"] == "deny"
      and cparams["models.llm_model_name"]["effective_write_reason"] == "not_per_chat"
      and cparams["random.primary_provider"]["effective_write"] == "deny"
      and cparams["random.primary_provider"]["effective_write_reason"] == "not_per_chat"
      and cparams["memory.random_uses_conversation_variant"]["effective_write"] == "allow"
      and cpgroups["models_main"]["chat_write_available"] is False
      and cpgroups["models_main"]["chat_write_mixed"] is False
      and cpgroups["models_main"]["effective_write"] == "deny"
      and cpgroups["memory_random"]["chat_write_available"] is True
      and cpgroups["memory_random"]["chat_write_mixed"] is True
      and cpgroups["memory_random"]["effective_write"] == "mixed",
      {"models": cparams["models.llm_model_name"],
       "random": cparams["random.primary_provider"],
       "memory": cparams["memory.random_uses_conversation_variant"],
       "groups": {k: cpgroups.get(k) for k in ("models_main", "memory_random")}})
api_gl = http_json("/api/shop/admin/task-scope",
                   headers=headers("owner", False))[1]
gtools = {t["name"]: t for t in api_gl["catalog"]["tools"]}
gmods = {m["id"]: m for m in api_gl["catalog"]["modules"]}
check("bu-chat-1280.global_unchanged",
      gtools["send_message"]["effective_state"] == "deny"
      and gmods["summary"]["effective_write"] == "deny"
      and api_gl["policy"]["gates"]["read_access"]["effective"] == "allow"
      and api_gl["policy"]["gates"]["write_access"]["effective"] == "allow",
      {"tool": gtools["send_message"], "gates": api_gl["policy"]["gates"]})
open_task_scope()
co = js(JS_SCOPE)
shot("owner-1280-task-scope-chat-override")
check("bu-chat-1280.reopen_override",
      "Настройка этого чата" in co["scopeText"]
      and co["hasReset"] is True
      and co["sendMessageValue"] == "allow"
      and co["gates"]["read"]["value"] == "deny"
      and co["gates"]["write"]["value"] == "allow", co)
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.25)
cop = js(JS_SCOPE)
check("bu-chat-1280.reopen_group_controls",
      cop["modelsMainGroup"]["writeDisabled"] is True
      and cop["modelsMainGroup"]["writeValue"] == ""
      and CHAT_GROUP_ONLY_NOTE in cop["modelsMainGroup"]["notes"]
      and cop["memoryRandomGroup"]["writeValue"] == "allow"
      and CHAT_GROUP_MIXED_NOTE in cop["memoryRandomGroup"]["notes"],
      {"models": cop["modelsMainGroup"], "memory": cop["memoryRandomGroup"]})
close_editor()
reload_shop(chat=True)
open_task_scope()
cr = js(JS_SCOPE)
check("bu-chat-1280.reload_persisted",
      "Настройка этого чата" in cr["scopeText"]
      and cr["hasReset"] is True
      and cr["sendMessageValue"] == "allow", cr)
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.25)
crp = js(JS_SCOPE)
check("bu-chat-1280.reload_group_controls",
      crp["modelsMainGroup"]["writeDisabled"] is True
      and crp["modelsMainGroup"]["writeValue"] == ""
      and CHAT_GROUP_ONLY_NOTE in crp["modelsMainGroup"]["notes"]
      and crp["memoryRandomGroup"]["writeValue"] == "allow"
      and CHAT_GROUP_MIXED_NOTE in crp["memoryRandomGroup"]["notes"],
      {"models": crp["modelsMainGroup"], "memory": crp["memoryRandomGroup"]})
api_gl_before = http_json("/api/shop/admin/task-scope",
                          headers=headers("owner", False))[1]
close_editor()
st_f1, body_f1 = http_json(
    "/api/shop/admin/catalog/task", "POST",
    {"task_scope": {"version": 1,
                    "param_groups_write": {"models_main": "allow",
                                           "memory_random": "allow"}}},
    headers=headers("owner", True))
check("bu-chat-1280.f1_api_saved_group_allow", st_f1 == 200,
      {"status": st_f1, "body": str(body_f1)[:300]})
reload_shop(chat=True)
open_task_scope()
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.3)
f1s = js(JS_SCOPE)
shot("owner-1280-task-scope-chat-models-main-allow-saved")
check("bu-chat-1280.f1_saved_group_ui_truthful",
      f1s["modelsMainGroup"]["writeDisabled"] is True
      and f1s["modelsMainGroup"]["writeValue"] == ""
      and f1s["modelsMainGroup"]["writeTitle"] == CHAT_GROUP_ONLY_NOTE
      and f1s["modelsMainGroup"]["notes"] == [CHAT_GROUP_ONLY_NOTE]
      and f1s["memoryRandomGroup"]["writeDisabled"] is False
      and f1s["memoryRandomGroup"]["writeValue"] == "allow"
      and CHAT_GROUP_MIXED_NOTE in f1s["memoryRandomGroup"]["notes"],
      {"models": f1s["modelsMainGroup"], "memory": f1s["memoryRandomGroup"]})
state = stand_state()
f1_policy = ((state["chat_overrides"].get(CHAT) or {})
             .get("overrides") or {}).get(SETTING_KEY)
check("bu-chat-1280.f1_policy_stored_allow",
      (f1_policy or {}).get("param_groups_write", {}).get("models_main") == "allow"
      and (f1_policy or {}).get("param_groups_write", {}).get("memory_random") == "allow",
      f1_policy)
api_f1 = http_json("/api/shop/admin/task-scope", headers=headers("owner", True))[1]
f1params = {p["key"]: p for p in api_f1["catalog"]["params"]}
f1groups = {g["id"]: g for g in api_f1["catalog"]["param_groups"]}
check("bu-chat-1280.f1_effective_truthful",
      f1params["models.llm_model_name"]["effective_write"] == "deny"
      and f1params["models.llm_model_name"]["effective_write_reason"] == "not_per_chat"
      and f1params["random.primary_provider"]["effective_write"] == "deny"
      and f1params["random.primary_provider"]["effective_write_reason"] == "not_per_chat"
      and f1params["memory.random_uses_conversation_variant"]["effective_write"] == "allow"
      and f1groups["models_main"]["effective_write"] == "deny"
      and f1groups["models_main"]["chat_write_available"] is False
      and f1groups["memory_random"]["effective_write"] == "mixed"
      and f1groups["memory_random"]["chat_write_mixed"] is True,
      {"params": {k: f1params.get(k) for k in (
          "models.llm_model_name", "random.primary_provider",
          "memory.random_uses_conversation_variant")},
       "groups": {k: f1groups.get(k) for k in ("models_main", "memory_random")}})
api_gl_after = http_json("/api/shop/admin/task-scope",
                         headers=headers("owner", False))[1]
check("bu-chat-1280.f1_no_global_leak",
      api_gl_after["policy"]["global"] == api_gl_before["policy"]["global"]
      and api_gl_after["catalog"]["param_groups"] == api_gl_before["catalog"]["param_groups"]
      and api_gl_after["catalog"]["params"] == api_gl_before["catalog"]["params"],
      {"before": api_gl_before["policy"]["global"],
       "after": api_gl_after["policy"]["global"]})
click_sel("[data-shop-task-scope-reset]")
time.sleep(0.2)
notice = save_editor()
check("bu-chat-1280.reset_notice", notice == "Настройки сохранены.", notice)
state = stand_state()
chat_over = ((state["chat_overrides"].get(CHAT) or {})
             .get("overrides") or {})
check("bu-chat-1280.reset_removed", SETTING_KEY not in chat_over,
      list(chat_over.keys()))
api_chat2 = http_json("/api/shop/admin/task-scope", headers=headers("owner", True))[1]
ctools2 = {t["name"]: t for t in api_chat2["catalog"]["tools"]}
reset_params = {p["key"]: p for p in api_chat2["catalog"]["params"]}
reset_groups = {g["id"]: g for g in api_chat2["catalog"]["param_groups"]}
check("bu-chat-1280.reset_inherits",
      ctools2["send_message"]["effective_state"] == "deny"
      and ctools2["send_message"]["chat_state"] is None
      and api_chat2["scope"]["has_chat_override"] is False
      and reset_params["models.llm_model_name"]["effective_write"] == "deny"
      and reset_params["models.llm_model_name"]["effective_write_reason"] == "not_per_chat"
      and reset_params["random.primary_provider"]["effective_write"] == "deny"
      and reset_params["memory.random_uses_conversation_variant"]["effective_write"] == "allow"
      and reset_groups["models_main"]["chat_write_available"] is False
      and reset_groups["memory_random"]["chat_write_mixed"] is True,
      {"tool": ctools2["send_message"], "scope": api_chat2["scope"],
       "params": {k: reset_params.get(k) for k in (
           "models.llm_model_name", "random.primary_provider",
           "memory.random_uses_conversation_variant")},
       "groups": {k: reset_groups.get(k) for k in ("models_main", "memory_random")}})
open_task_scope()
crs = js(JS_SCOPE)
shot("owner-1280-task-scope-chat-reset")
check("bu-chat-1280.reset_ui",
      "Наследуется общая настройка" in crs["scopeText"]
      and crs["hasReset"] is False and crs["sendMessageValue"] == "", crs)
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.25)
crsp = js(JS_SCOPE)
check("bu-chat-1280.reset_group_controls",
      crsp["modelsMainGroup"]["writeDisabled"] is True
      and crsp["modelsMainGroup"]["writeValue"] == ""
      and CHAT_GROUP_ONLY_NOTE in crsp["modelsMainGroup"]["notes"]
      and crsp["memoryRandomGroup"]["writeDisabled"] is False
      and crsp["memoryRandomGroup"]["writeValue"] == ""
      and CHAT_GROUP_MIXED_NOTE in crsp["memoryRandomGroup"]["notes"],
      {"models": crsp["modelsMainGroup"], "memory": crsp["memoryRandomGroup"]})
close_editor()

# ── 3. Owner mobile 390/320 layouts + 390 chat save/reload/reset ─────────
for width, height in ((390, 844), (320, 640)):
    open_page(role="owner", width=width, height=height, mobile=True, chat=False)
    open_task_scope()
    sc = js(JS_SCOPE)
    shot(f"owner-{width}-task-scope-global-tools")
    scope_common(f"bu-global-{width}", sc)
    check(f"bu-global-{width}.tools_loaded",
          sc["toolCount"] >= 20 and sc["toolGroups"] >= 3, sc)
    scroll = js("(() => { const r=document.querySelector('[data-shop-task-scope]');"
                " const p=r.closest('.shop-modal__panel');"
                " const b=p.querySelector('.shop-modal__body');"
                " if (!b) return null; b.scrollTop = b.scrollHeight;"
                " const s=document.querySelector('[data-shop-admin-save]');"
                " const c=document.querySelector('[data-shop-admin-cancel]');"
                " const sr=s?s.getBoundingClientRect():null;"
                " const cr=c?c.getBoundingClientRect():null;"
                " return {scrollHeight:b.scrollHeight, clientHeight:b.clientHeight,"
                " scrollTop:b.scrollTop,"
                " saveVisible:!!(sr && sr.top>=-1 && sr.bottom<=window.innerHeight+1),"
                " cancelVisible:!!(cr && cr.top>=-1 && cr.bottom<=window.innerHeight+1)}; })()")
    check(f"bu-global-{width}.long_scroll_and_footer",
          scroll and scroll["scrollHeight"] > scroll["clientHeight"]
          and scroll["scrollTop"] > 0
          and scroll["saveVisible"] and scroll["cancelVisible"], scroll)
    click_sel('[data-shop-task-scope-tab="params"]')
    time.sleep(0.3)
    sp = js(JS_SCOPE)
    check(f"bu-global-{width}.param_groups", sp["paramGroups"] >= 100,
          sp["paramGroups"])
    set_input("[data-shop-task-scope-search]", "models.llm_model_name")
    time.sleep(0.3)
    mgp = js(JS_SCOPE)["globalOnlyParam"]
    check(f"bu-global-{width}.global_only_key_hidden_editable",
          mgp is not None and mgp["keyInText"] is False
          and mgp["writeDisabled"] is False and not mgp["notes"], mgp)
    set_input("[data-shop-task-scope-search]", "zzzz_empty_mobile")
    time.sleep(0.3)
    mempty = js(JS_SCOPE)
    shot(f"owner-{width}-task-scope-params-empty-search")
    check(f"bu-global-{width}.empty_search_params",
          any(e["visible"] and e["role"] == "status"
              and e["text"] == "Ничего не найдено"
              for e in mempty["emptyStates"])
          and mempty["docOverflow"] <= 2, mempty)
    set_input("[data-shop-task-scope-search]", "")
    time.sleep(0.25)
    js("(() => { const r=document.querySelector('[data-shop-task-scope-params]');"
       " if (r) r.scrollIntoView({block:'start'}); })()")
    time.sleep(0.25)
    shot(f"owner-{width}-task-scope-params-visible")
    click_sel('[data-shop-task-scope-tab="modules"]')
    time.sleep(0.3)
    sm = js(JS_SCOPE)
    shot(f"owner-{width}-task-scope-modules")
    check(f"bu-global-{width}.critical_module_marker",
          sm["criticalModule"] is not None
          and sm["criticalModule"]["writeDisabled"] is True
          and "недоступно для изменения" in sm["criticalModule"]["text"],
          sm["criticalModule"])
    check(f"bu-global-{width}.modules_no_overflow",
          sm["docOverflow"] <= 2 and sm["panelOverflow"] <= 1
          and not sm["clippedButtons"] and not sm["clippedSelects"], sm)
    close_editor()

open_page(role="owner", width=390, height=844, mobile=True, chat=True)
open_task_scope()
ci = js(JS_SCOPE)
shot("owner-390-task-scope-chat-inherit")
check("bu-chat-390.inherit",
      "Наследуется общая настройка" in ci["scopeText"], ci["scopeText"])
scope_common("bu-chat-390", ci)
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.25)
g390 = js(JS_SCOPE)
check("bu-chat-390.group_notes",
      g390["modelsMainGroup"]["writeDisabled"] is True
      and CHAT_GROUP_ONLY_NOTE in g390["modelsMainGroup"]["notes"]
      and g390["memoryRandomGroup"]["writeDisabled"] is False
      and CHAT_GROUP_MIXED_NOTE in g390["memoryRandomGroup"]["notes"]
      and g390["docOverflow"] <= 2 and g390["panelOverflow"] <= 1,
      {"models": g390["modelsMainGroup"], "memory": g390["memoryRandomGroup"]})
shot("owner-390-task-scope-chat-group-notes")
set_input("[data-shop-task-scope-search]", "models.llm_model_name")
time.sleep(0.3)
c390 = js(JS_SCOPE)
c390p = c390["globalOnlyParam"]
shot("owner-390-task-scope-chat-global-only")
check("bu-chat-390.global_only_note",
      c390p is not None and c390p["writeDisabled"] is True
      and GLOBAL_ONLY_NOTE in c390p["notes"]
      and GLOBAL_ONLY_NOTE in c390p["text"]
      and c390p["writeTitle"] == GLOBAL_ONLY_NOTE
      and c390p["writeAriaDescribedby"] in c390p["noteIds"]
      and c390p["keyInText"] is False
      and c390["docOverflow"] <= 2 and c390["panelOverflow"] <= 1, c390p)
set_input("[data-shop-task-scope-search]", "")
time.sleep(0.2)
click_sel('[data-shop-task-scope-tab="tools"]')
time.sleep(0.2)
set_select('[data-shop-task-scope-tool="get_parameters"] select', "deny")
notice = save_editor()
check("bu-chat-390.save_notice", notice == "Настройки сохранены.", notice)
state = stand_state()
chat_policy = ((state["chat_overrides"].get(CHAT) or {})
               .get("overrides") or {}).get(SETTING_KEY)
check("bu-chat-390.override_saved",
      (chat_policy or {}).get("tools", {}).get("get_parameters") == "deny",
      chat_policy)
reload_shop(chat=True)
open_task_scope()
cr = js(JS_SCOPE)
check("bu-chat-390.reload_persisted",
      "Настройка этого чата" in cr["scopeText"] and cr["hasReset"] is True, cr)
scope_common("bu-chat-390-reload", cr)
click_sel("[data-shop-task-scope-reset]")
time.sleep(0.2)
notice = save_editor()
check("bu-chat-390.reset_notice", notice == "Настройки сохранены.", notice)
state = stand_state()
check("bu-chat-390.reset_removed",
      SETTING_KEY not in ((state["chat_overrides"].get(CHAT) or {})
                          .get("overrides") or {}),
      list(((state["chat_overrides"].get(CHAT) or {})
            .get("overrides") or {}).keys()))

open_page(role="owner", width=320, height=640, mobile=True, chat=True)
open_task_scope()
ci = js(JS_SCOPE)
check("bu-chat-320.inherit",
      "Наследуется общая настройка" in ci["scopeText"], ci["scopeText"])
scope_common("bu-chat-320", ci)
click_sel('[data-shop-task-scope-tab="params"]')
time.sleep(0.25)
g320 = js(JS_SCOPE)
check("bu-chat-320.group_notes",
      g320["modelsMainGroup"]["writeDisabled"] is True
      and CHAT_GROUP_ONLY_NOTE in g320["modelsMainGroup"]["notes"]
      and g320["memoryRandomGroup"]["writeDisabled"] is False
      and CHAT_GROUP_MIXED_NOTE in g320["memoryRandomGroup"]["notes"]
      and g320["docOverflow"] <= 2 and g320["panelOverflow"] <= 1
      and not g320["clippedButtons"] and not g320["clippedSelects"],
      {"models": g320["modelsMainGroup"], "memory": g320["memoryRandomGroup"]})
shot("owner-320-task-scope-chat-group-notes")
set_input("[data-shop-task-scope-search]", "random.primary_provider")
time.sleep(0.3)
c320 = js(JS_SCOPE)
rp = c320["randomGlobalOnlyParam"]
shot("owner-320-task-scope-chat-global-only")
check("bu-chat-320.global_only_note",
      rp is not None and rp["writeDisabled"] is True
      and GLOBAL_ONLY_NOTE in rp["notes"]
      and GLOBAL_ONLY_NOTE in rp["text"]
      and rp["writeTitle"] == GLOBAL_ONLY_NOTE
      and rp["writeAriaDescribedby"] in rp["noteIds"]
      and rp["keyInText"] is False
      and c320["docOverflow"] <= 2 and c320["panelOverflow"] <= 1
      and not c320["clippedButtons"] and not c320["clippedSelects"], rp)

# ── 4. Member full web + compact Mini App all sizes ──────────────────────
for width, height, mobile in ((1280, 900, False), (390, 844, True),
                              (320, 640, True)):
    open_page(role="member", width=width, height=height, mobile=mobile, chat=True)
    store = js(JS_STOREFRONT)
    shot(f"member-{width}-storefront")
    check(f"bu-member-{width}.storefront",
          "task" in store["keys"] and store["open"], store)
    check(f"bu-member-{width}.no_admin_controls",
          store["adminOpenVisible"] is False
          and store["adminShellPresent"] is False
          and store["editorPresent"] is False, store)
    check(f"bu-member-{width}.no_overflow",
          store["overflow"] <= 2 and not store["clippedButtons"], store)
    check(f"bu-member-{width}.no_tokens",
          has_token(store["bodyText"]) is None, store["bodyText"][:500])
for role in ("owner", "member"):
    for width, height, mobile in ((1280, 900, False), (390, 844, True),
                                  (320, 640, True)):
        open_page(role=role, width=width, height=height, mobile=mobile,
                  chat=True, path="/web/shop")
        store = js(JS_STOREFRONT)
        shot(f"miniapp-{role}-{width}-storefront")
        check(f"bu-miniapp-{role}-{width}.compact",
              store["compact"] is True, store["compact"])
        check(f"bu-miniapp-{role}-{width}.no_admin",
              store["adminOpenVisible"] is False
              and store["adminShellPresent"] is False, store)
        check(f"bu-miniapp-{role}-{width}.task_present",
              "task" in store["keys"], store["keys"])
        check(f"bu-miniapp-{role}-{width}.no_overflow",
              store["overflow"] <= 2 and not store["clippedButtons"], store)
        check(f"bu-miniapp-{role}-{width}.no_tokens",
              has_token(store["bodyText"]) is None, store["bodyText"][:500])

for chat in (False, True):
    st, body = http_json("/api/shop/admin/task-scope", headers=headers("member", chat))
    check(f"bu-member.api_denied_{'chat' if chat else 'global'}", st == 403,
          {"status": st, "body": str(body)[:250]})
    check(f"bu-member.api_denied_no_catalog_{'chat' if chat else 'global'}",
          "catalog" not in json.dumps(body, ensure_ascii=False),
          str(body)[:250])
st, body = http_json("/api/shop/admin/catalog/task", "POST",
                     {"task_scope": {"version": 1}}, headers=headers("member", True))
check("bu-member.api_save_denied", st == 403, {"status": st, "body": str(body)[:250]})

# ── 5. Invalid policy state rendered (actual server state) ───────────────
visual_config(set_values={SETTING_KEY: {"version": 1,
                                         "tools": {"send_message": "maybe"}}})
try:
    for width, height, mobile in ((1280, 900, False), (390, 844, True)):
        open_page(role="owner", width=width, height=height, mobile=mobile, chat=False)
        open_task_scope()
        inv = js(JS_SCOPE)
        shot(f"owner-{width}-task-scope-invalid-error")
        check(f"bu-invalid-{width}.error",
              inv["error"] == "Сохранённая область поручений повреждена: "
              "исполнение поручений остановлено до исправления.", inv["error"])
        check(f"bu-invalid-{width}.no_controls",
              inv["toolCount"] == 0 and inv["paramGroups"] == 0
              and inv["moduleCount"] == 0, inv)
        check(f"bu-invalid-{width}.no_overflow",
              inv["docOverflow"] <= 2 and inv["panelOverflow"] <= 1
              and not inv["clippedButtons"], inv)
        check(f"bu-invalid-{width}.no_tokens",
              has_token(inv["text"]) is None, inv["text"][:500])
        close_editor()
finally:
    visual_config(delete=[SETTING_KEY])

# ── 6. API 422/403 + UI safe feedback (fetch boundary simulated) ─────────
st, body = http_json("/api/shop/admin/catalog/task", "POST",
                     {"task_scope": {"version": 1,
                                     "tools": {"send_message": "maybe"}}},
                     headers=headers("owner", True))
check("bu-api.422_invalid_policy",
      st == 422 and isinstance(body, dict)
      and isinstance(body.get("detail"), dict)
      and body["detail"].get("code") == "task_scope_invalid",
      {"status": st, "body": str(body)[:300]})
check("bu-api.422_no_raw_stack",
      "Traceback" not in json.dumps(body, ensure_ascii=False), str(body)[:300])

for label, status, detail, expected in (
        ("422", 422, {"detail": {"code": "task_scope_invalid",
                                 "message": "Некорректная область поручений."}},
         "Некорректная область поручений."),
        ("403", 403, {"detail": "Недостаточно прав для записи этой области."},
         "Недостаточно прав для записи этой области.")):
    open_page(role="owner", width=1280, height=900, mobile=False, chat=False)
    open_task_scope()
    js("(() => { window.__buOrigFetch = window.fetch;"
       " window.fetch = function(url, opts) {"
       "   const u = String(url || '');"
       "   if (u.indexOf('/api/shop/admin/catalog/task') !== -1 && opts"
       "       && String(opts.method || '').toUpperCase() === 'POST') {"
       "     return Promise.resolve(new Response(" + json.dumps(json.dumps(detail, ensure_ascii=False)) + ","
       "       {status: " + str(status) + ", headers: {'Content-Type': 'application/json'}}));"
       "   }"
       "   return window.__buOrigFetch.apply(this, arguments);"
       " }; })()")
    set_select('[data-shop-task-scope-tool="send_message"] select', "deny")
    click_sel("[data-shop-admin-save]")
    wait_present("[data-shop-admin-error]", 15)
    time.sleep(0.25)
    ed = js(JS_EDITOR)
    sc_err = js(JS_SCOPE)
    shot(f"owner-1280-task-scope-save-{label}-error")
    check(f"bu-save-{label}.safe_message", ed["error"] == expected, ed)
    check(f"bu-save-{label}.draft_kept",
          ed["open"] is True and sc_err["sendMessageValue"] == "deny",
          {"open": ed["open"], "value": sc_err["sendMessageValue"]})
    check(f"bu-save-{label}.no_tokens",
          "{" not in ed["error"] and has_token(ed["text"]) is None,
          ed["text"][:500])
    check(f"bu-save-{label}.no_overflow",
          ed["overflow"] <= 2 and ed["panelOverflow"] <= 1
          and not ed["clippedButtons"], ed)
    js("(() => { if (window.__buOrigFetch) window.fetch = window.__buOrigFetch; })()")

# ── 7. Task price truthfulness / unavailable states (fix round) ──────────
def bu_orders_count(role: str) -> int:
    st, body = http_json("/api/shop/orders", headers=headers(role, True))
    return len((body or {}).get("orders") or []) if st == 200 else -1


def bu_api_price_blocked(label: str) -> dict:
    cats = {}
    for role in ("owner", "member"):
        st, cat = http_json("/api/shop/catalog", headers=headers(role, True))
        t = next(p for p in (cat or {}).get("products", []) if p.get("key") == "task")
        cats[role] = t
        check(f"bu-{label}.{role}.catalog_invalid_price",
              t.get("price_state") == "invalid"
              and t.get("price_xtr") is None
              and t.get("privilege_label") == ""
              and t.get("payable_price_xtr") is None
              and t.get("purchasable") is False
              and t.get("storefront_price_label") == "Недоступно"
              and (t.get("availability") or {}).get("state") == "not_configured"
              and "invalid_price" in ((t.get("availability") or {}).get("reasons") or []),
              t)
        before = bu_orders_count(role)
        status, body = http_json(
            "/api/shop/checkout", "POST",
            {"product_key": "task", "target": {"text": "Напомни полить цветы"},
             "kind": "user"}, headers=headers(role, True))
        check(f"bu-{label}.{role}.checkout_refused",
              status == 200 and isinstance(body, dict)
              and body.get("status") == "not_configured"
              and body.get("reason") == "invalid_price",
              {"status": status, "body": body})
        check(f"bu-{label}.{role}.no_order_created",
              bu_orders_count(role) == before, bu_orders_count(role))
    keys = ("price_state", "price_xtr", "storefront_price_label",
            "privilege_label", "payable_price_xtr", "purchasable")
    check(f"bu-{label}.owner_member_parity",
          {k: cats["owner"].get(k) for k in keys}
          == {k: cats["member"].get(k) for k in keys}, cats)
    return cats


# API truthfulness for missing / invalid price
visual_config(delete=["shop.products.task.price_xtr"])
bu_api_price_blocked("missing")
visual_config(set_values={"shop.products.task.price_xtr": "abc"})
bu_api_price_blocked("invalid")
# Explicit 0 free API
visual_config(set_values={"shop.products.task.price_xtr": 0})
for role in ("owner", "member"):
    st, cat = http_json("/api/shop/catalog", headers=headers(role, True))
    t = next(p for p in (cat or {}).get("products", []) if p.get("key") == "task")
    check(f"bu-zero.{role}.catalog_free",
          t.get("price_state") == "configured" and t.get("price_xtr") == 0
          and t.get("storefront_price_label") == "Бесплатно"
          and t.get("privilege_label") == ""
          and t.get("payable_price_xtr") == 0
          and t.get("purchasable") is True, t)
# Valid paid API
visual_config(set_values={"shop.products.task.price_xtr": 500})
for role in ("owner", "member"):
    st, cat = http_json("/api/shop/catalog", headers=headers(role, True))
    t = next(p for p in (cat or {}).get("products", []) if p.get("key") == "task")
    expected_priv = "Для вас бесплатно" if role == "owner" else ""
    check(f"bu-paid.{role}.catalog",
          t.get("price_state") == "configured" and t.get("price_xtr") == 500
          and t.get("storefront_price_label") == "500 ★"
          and t.get("privilege_label") == expected_priv
          and t.get("purchasable") is True, t)


def check_blocked_state(label: str, role: str, width: int,
                        shoot: bool) -> None:
    name = f"bu-{label}-{role}-{width}"
    store = js(JS_STOREFRONT)
    card = next(c for c in store["cards"] if c["key"] == "task")
    check(f"{name}.card_truthful",
          card["price"] == "Недоступно"
          and card["privilege"] == ""
          and "Для вас бесплатно" not in card["text"]
          and TASK_PRICE_ERROR in card["text"], card)
    check(f"{name}.store_no_overflow",
          store["overflow"] <= 2 and not store["clippedButtons"]
          and has_token(store["bodyText"]) is None, store)
    click_sel('[data-shop-product="task"]')
    wait_present("[data-shop-checkout]", 15)
    time.sleep(0.3)
    m = js(JS_CHECKOUT)
    if shoot:
        shot(f"{label}-{role}-{width}-task-checkout")
    check(f"{name}.checkout_reason_truthful",
          m["confirmDisabled"] is True
          and m["confirmText"] == "Покупка недоступна"
          and TASK_PRICE_ERROR in m["text"]
          and "Для вас бесплатно" not in m["text"]
          and "Бесплатно" not in m["text"]
          and m["docOverflow"] <= 2 and m["panelOverflow"] <= 1
          and not m["clippedButtons"]
          and has_token(m["text"]) is None, m)
    click_sel("[data-shop-checkout] .shop-modal__close")
    wait_absent("[data-shop-checkout]", 10)
    time.sleep(0.2)


for role in ("owner", "member"):
    for width, height, mobile in ((1280, 900, False), (390, 844, True),
                                  (320, 640, True)):
        open_page(role=role, width=width, height=height, mobile=mobile, chat=True)

        # Missing price
        visual_config(delete=["shop.products.task.price_xtr"])
        reload_shop(chat=True)
        check_blocked_state(
            "missing", role, width,
            shoot=(width == 1280 or (role == "member" and width == 390)
                   or (role == "owner" and width == 320)))
        if width == 390:
            open_page(role=role, width=width, height=height, mobile=mobile,
                      chat=True, path="/web/shop")
            check_blocked_state("missing-miniapp-card", role, width, False)
            # card helper expects checkout; compact store opened then checked inside:
            s2 = js(JS_STOREFRONT)
            check(f"bu-missing-{role}-390.miniapp_no_admin",
                  s2["compact"] is True and s2["adminOpenVisible"] is False
                  and s2["adminShellPresent"] is False, s2)

        # Invalid price
        visual_config(set_values={"shop.products.task.price_xtr": "abc"})
        reload_shop(chat=True)
        check_blocked_state(
            "invalid-price", role, width,
            shoot=(width == 1280 or (role == "member" and width == 320)))
        if width == 390:
            open_page(role=role, width=width, height=height, mobile=mobile,
                      chat=True, path="/web/shop")
            check_blocked_state("invalid-miniapp", role, width, False)

        # Explicit 0 free
        visual_config(set_values={"shop.products.task.price_xtr": 0})
        reload_shop(chat=True)
        name = f"bu-zero-{role}-{width}"
        store = js(JS_STOREFRONT)
        card = next(c for c in store["cards"] if c["key"] == "task")
        check(f"{name}.card_free",
              card["price"] == "Бесплатно" and card["privilege"] == ""
              and "Для вас бесплатно" not in card["text"], card)
        click_sel('[data-shop-product="task"]')
        wait_present("[data-shop-checkout]", 15)
        time.sleep(0.25)
        set_input("[data-shop-task-text]", "Напомни полить цветы")
        time.sleep(0.25)
        m = js(JS_CHECKOUT)
        if width == 1280 or (role == "owner" and width == 390):
            shot(f"zero-{role}-{width}-task-checkout")
        check(f"{name}.checkout_free_cta",
              "Бесплатно" in m["text"]
              and "Для вас бесплатно" not in m["text"]
              and TASK_PRICE_ERROR not in m["text"]
              and m["confirmDisabled"] is False
              and m["confirmText"] == "Запустить поручение"
              and m["docOverflow"] <= 2 and m["panelOverflow"] <= 1
              and not m["clippedButtons"], m)
        click_sel("[data-shop-checkout] .shop-modal__close")
        wait_absent("[data-shop-checkout]", 10)
        time.sleep(0.2)

        # Valid paid price
        visual_config(set_values={"shop.products.task.price_xtr": 500})
        reload_shop(chat=True)
        name = f"bu-paid-{role}-{width}"
        store = js(JS_STOREFRONT)
        card = next(c for c in store["cards"] if c["key"] == "task")
        if role == "owner":
            check(f"{name}.card_paid_privilege",
                  card["price"] == "500 ★"
                  and card["privilege"] == "Для вас бесплатно"
                  and card["text"].count("Для вас бесплатно") == 1, card)
        else:
            check(f"{name}.card_paid_member",
                  card["price"] == "500 ★" and card["privilege"] == ""
                  and "Для вас бесплатно" not in card["text"], card)
        click_sel('[data-shop-product="task"]')
        wait_present("[data-shop-checkout]", 15)
        time.sleep(0.25)
        set_input("[data-shop-task-text]", "Напомни полить цветы")
        time.sleep(0.25)
        m = js(JS_CHECKOUT)
        if width == 1280:
            shot(f"paid-{role}-{width}-task-checkout")
        if role == "owner":
            check(f"{name}.checkout_paid_privilege",
                  "500 ★" in m["text"] and "Для вас бесплатно" in m["text"]
                  and TASK_PRICE_ERROR not in m["text"]
                  and m["confirmDisabled"] is False
                  and m["confirmText"] == "Запустить поручение"
                  and m["docOverflow"] <= 2 and m["panelOverflow"] <= 1
                  and not m["clippedButtons"], m)
        else:
            check(f"{name}.checkout_paid_member",
                  "500 ★" in m["text"] and "Для вас бесплатно" not in m["text"]
                  and m["confirmDisabled"] is False, m)
        click_sel("[data-shop-checkout] .shop-modal__close")
        wait_absent("[data-shop-checkout]", 10)
        time.sleep(0.2)

# Explicit administrative launch unaffected by invalid price
visual_config(delete=["shop.products.task.price_xtr"])
try:
    open_page(role="owner", width=1280, height=900, mobile=False, chat=True)
    click_sel("[data-shop-admin-open]")
    wait_present("[data-shop-admin-product]", 20)
    time.sleep(0.3)
    row_text = js("(() => { const r=document.querySelector("
                  "'[data-shop-admin-product=\"task\"]');"
                  " return r ? r.innerText.replace(/\\s+/g,' ').trim() : ''; })()")
    check("bu-admin-launch.config_error_visible",
          "Ошибка конфигурации" in row_text
          and "Покупка недоступна" in row_text, row_text)
    shot("owner-1280-task-admin-invalid-config")
    click_sel('[data-shop-admin-product="task"] [data-shop-admin-test]')
    wait_present("[data-shop-checkout]", 15)
    time.sleep(0.3)
    m = js(JS_CHECKOUT)
    check("bu-admin-launch.checkout_reason",
          "При административном запуске Stars не списываются." in m["text"]
          and TASK_PRICE_ERROR in m["text"]
          and "Для вас бесплатно" not in m["text"], m)
    set_input("[data-shop-task-text]", "Напомни полить цветы")
    time.sleep(0.25)
    m2 = js(JS_CHECKOUT)
    shot("owner-1280-task-admin-explicit-launch")
    check("bu-admin-launch.cta_enabled",
          m2["confirmDisabled"] is False
          and m2["confirmText"] == "Запустить поручение"
          and m2["docOverflow"] <= 2 and m2["panelOverflow"] <= 1
          and not m2["clippedButtons"]
          and has_token(m2["text"]) is None, m2)
    click_sel("[data-shop-checkout] .shop-modal__close")
    wait_absent("[data-shop-checkout]", 10)
    # Enabled personality admin test still opens checkout/banner.
    p_enabled = js("(() => { const b=document.querySelector("
                   "'[data-shop-admin-product=\"personality\"] [data-shop-admin-test]');"
                   " return b ? !b.disabled : null; })()")
    check("bu-admin-launch.personality_test_enabled", p_enabled is True, p_enabled)
    click_sel('[data-shop-admin-product="personality"] [data-shop-admin-test]')
    wait_present("[data-shop-checkout]", 15)
    time.sleep(0.3)
    pm = js(JS_CHECKOUT)
    shot("owner-1280-personality-admin-test")
    check("bu-admin-launch.personality_checkout_banner",
          "При административном запуске Stars не списываются." in pm["text"]
          and "Переписать личность" in pm["text"]
          and pm["docOverflow"] <= 2 and pm["panelOverflow"] <= 1
          and not pm["clippedButtons"], pm)
    click_sel("[data-shop-checkout] .shop-modal__close")
    wait_absent("[data-shop-checkout]", 10)
finally:
    visual_config(set_values={"shop.products.task.price_xtr": 500})

# Disabled task product: hidden storefront, reason visible in admin
visual_config(set_values={"shop.products.task.enabled": False})
try:
    for role in ("owner", "member"):
        for width, height, mobile in ((1280, 900, False), (390, 844, True),
                                      (320, 640, True)):
            open_page(role=role, width=width, height=height, mobile=mobile,
                      chat=True)
            store = js(JS_STOREFRONT)
            check(f"bu-disabled-{role}-{width}.task_hidden",
                  "task" not in store["keys"], store["keys"])
            check(f"bu-disabled-{role}-{width}.no_error",
                  store["error"] == "" and store["overflow"] <= 2
                  and not store["clippedButtons"], store)
            if role == "member":
                check(f"bu-disabled-member-{width}.no_admin_leak",
                      store["adminOpenVisible"] is False
                      and store["adminShellPresent"] is False, store)
            if role == "owner":
                click_sel("[data-shop-admin-open]")
                wait_present("[data-shop-admin-product]", 20)
                time.sleep(0.3)
                info = js("(() => { const r=document.querySelector("
                          "'[data-shop-admin-product=\"task\"]');"
                          " if (!r) return null;"
                          " const b=r.querySelector('[data-shop-admin-test]');"
                          " const bl=r.querySelector('[data-shop-admin-blocked]');"
                          " return {text:(r.innerText||'').replace(/\\s+/g,' ').trim(),"
                          " disabled: b ? !!b.disabled : null,"
                          " title: b ? (b.getAttribute('title')||'') : '',"
                          " blocked: bl ? (bl.innerText||'').replace(/\\s+/g,' ').trim() : '',"
                          " blockedVisible: !!(bl && bl.getBoundingClientRect().width>0),"
                          " overflow: document.documentElement.scrollWidth - window.innerWidth}; })()")
                name = f"bu-disabled-admin-{width}"
                if width == 1280:
                    shot("owner-1280-task-disabled-admin-row")
                check(f"{name}.row_states_reason",
                      info is not None and "Выключен" in info["text"]
                      and "Покупка недоступна" in info["text"]
                      and DISABLED_TEST_REASON in info["text"]
                      and info["overflow"] <= 2, info)
                check(f"{name}.test_button_disabled_reason",
                      info is not None and info["disabled"] is True
                      and info["title"] == DISABLED_TEST_REASON
                      and info["blocked"] == DISABLED_TEST_REASON
                      and info["blockedVisible"] is True, info)
                if width == 1280:
                    rows = js("(() => [...document.querySelectorAll("
                              "'[data-shop-admin-product]')].map(r => {"
                              " const b=r.querySelector('[data-shop-admin-test]');"
                              " return {key:r.getAttribute('data-shop-admin-product'),"
                              " disabled:b?!!b.disabled:null,"
                              " title:b?(b.getAttribute('title')||''):'',"
                              " text:(r.innerText||'').replace(/\\s+/g,' ').trim(),"
                              " reasons:[...r.querySelectorAll('[data-shop-admin-blocked],"
                              "[data-shop-admin-test-reason],[data-shop-admin-need-chat]')]"
                              ".map(x=>(x.innerText||'').replace(/\\s+/g,' ').trim())}; }))()")
                    bad_disabled = [r for r in rows if r["disabled"] is True
                                    and (not r["title"] or not r["reasons"]
                                         or not any(x in r["text"] for x in r["reasons"]))]
                    bad_enabled = [r for r in rows if r["disabled"] is False
                                   and r["reasons"]]
                    check("bu-disabled-admin.all_disabled_have_reason",
                          not bad_disabled, bad_disabled or rows)
                    check("bu-disabled-admin.no_enabled_blocked_reason",
                          not bad_enabled, bad_enabled or rows)
                    by_key = {r["key"]: r for r in rows}
                    check("bu-disabled-admin.task_vote_disabled",
                          all(by_key.get(k, {}).get("disabled") is True
                              and DISABLED_TEST_REASON in by_key.get(k, {}).get("title", "")
                              for k in ("task", "personality_vote")),
                          {k: by_key.get(k) for k in ("task", "personality_vote")})
                    check("bu-disabled-admin.personality_enabled",
                          by_key.get("personality", {}).get("disabled") is False
                          and not by_key.get("personality", {}).get("reasons"),
                          by_key.get("personality"))
                    # Guarded/protected invocation writes visible admin notice.
                    js("(() => { const r=document.querySelector("
                       "'[data-shop-admin-product=\"task\"]');"
                       " const b=r && r.querySelector('[data-shop-admin-test]');"
                       " if (b) { b.disabled=false; b.click(); } })()")
                    time.sleep(0.4)
                    guarded = js("(() => { const n=document.querySelector("
                                 "'[data-shop-admin-notice]');"
                                 " return {checkout: !!document.querySelector("
                                 "'[data-shop-checkout]'),"
                                 " notice: n ? (n.innerText||'').replace(/\\s+/g,' ').trim() : '',"
                                 " visible: !!(n && n.getBoundingClientRect().width>0)}; })()")
                    shot("owner-1280-task-disabled-guarded-notice")
                    check("bu-disabled-admin.guarded_click_notice",
                          guarded["checkout"] is False
                          and guarded["visible"] is True
                          and DISABLED_TEST_REASON in guarded["notice"], guarded)
finally:
    visual_config(set_values={"shop.products.task.enabled": True})

visual_config(delete=[SETTING_KEY])

try:
    events = drain_events()
except Exception as exc:  # noqa: BLE001
    log(f"drain_events failed: {exc}")
    events = []


def _redact_events(obj):
    if isinstance(obj, dict):
        out = {}
        for key, value in obj.items():
            if str(key).lower() in ("x-telegram-init-data", "authorization",
                                    "cookie", "set-cookie", "x-api-key"):
                out[key] = "<redacted>"
            else:
                out[key] = _redact_events(value)
        return out
    if isinstance(obj, list):
        return [_redact_events(v) for v in obj]
    if isinstance(obj, str):
        value = re.sub(
            r'auth_date=[^&\s"\']+&query_id=[^&\s"\']+&user=[^&\s"\']+&hash=[0-9a-fA-F]+',
            "<redacted-initdata>", obj)
        value = re.sub(r"hash=[0-9a-fA-F]{32,}", "hash=<redacted>", value)
        return value
    return obj


events = _redact_events(events)

result = {
    "driver": "independent MCP Browser Use Chromium (browser_exec); NOT Playwright; NOT official Telegram client",
    "browser_use_exec": True,
    "not_official_client": True,
    "candidate_product": META.get("product_candidate"),
    "candidate_tree": META.get("product_candidate_tree"),
    "evidence_base_head": META.get("evidence_base_head"),
    "ui_file_blobs_at_candidate": META.get("ui_file_blobs_at_candidate"),
    "base_url": BASE,
    "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "browser_info": page_info(),
    "checks_total": len(CHECKS),
    "checks_passed": sum(1 for c in CHECKS if c["ok"]),
    "checks_failed": [c for c in CHECKS if not c["ok"]],
    "checks": CHECKS,
    "runs": RUNS,
    "findings": FINDINGS,
    "events_tail": events[-30:] if isinstance(events, list) else events,
    "identity_ids": {"chat_id": META.get("chat_id"),
                     "owner_id": META.get("owner_id"),
                     "member_id": META.get("member_id"),
                     "target_id": META.get("target_id")},
}
(JSON / "browseruse_checks.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
(RAW / "browseruse-log.txt").write_text("\n".join(LOG) + "\n",
                                        encoding="utf-8")
(RAW / "browseruse-events.json").write_text(
    json.dumps(events, ensure_ascii=False, indent=2, default=str),
    encoding="utf-8")
(RAW / "browseruse-meta.json").write_text(
    json.dumps({k: v for k, v in META.items()
                if k not in ("init_data_owner", "init_data_member")},
               ensure_ascii=False, indent=2), encoding="utf-8")
print(f"BROWSER_USE_DONE total={len(CHECKS)} passed={result['checks_passed']} "
      f"failed={len(result['checks_failed'])} findings={len(FINDINGS)}")
if result["checks_failed"]:
    for item in result["checks_failed"]:
        print("FAILED:", item["check"], str(item["detail"])[:300])
