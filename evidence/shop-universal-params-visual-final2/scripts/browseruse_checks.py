# Executed inside MCP Browser Use ``browser_exec`` (own Chromium, not
# Playwright).  Expects globals BASE, OUT, INIT_OWNER, CHAT_ID, PHASE injected
# by the caller; uses browser_exec helpers (new_tab/goto_url/js/cdp/
# capture_screenshot) and the local isolated stand on BASE.

import json
import os
import time
import urllib.request

SIZES = [(1280, 900, False), (390, 844, True), (320, 640, True)]
PNG_DIR = os.path.join(OUT, "png")
RAW_DIR = os.path.join(OUT, "raw")
JSON_DIR = os.path.join(OUT, "json")
for _d in (PNG_DIR, RAW_DIR, JSON_DIR):
    os.makedirs(_d, exist_ok=True)
STATE_PATH = os.path.join(RAW_DIR, "browseruse-state.json")
if os.path.exists(STATE_PATH):
    _state = json.load(open(STATE_PATH, encoding="utf-8"))
else:
    _state = {"checks": [], "findings": [], "screenshots": [],
              "observations": {}}


def _save_state():
    open(STATE_PATH, "w", encoding="utf-8").write(
        json.dumps(_state, ensure_ascii=False, indent=2))


def check(name, ok, detail=None):
    ok = bool(ok)
    _state["checks"].append({"check": name, "ok": ok,
                             "detail": None if ok else detail})
    if not ok:
        print("CHECK-FALSE", name, str(detail)[:600])
    return ok


def finding(fid, severity, surface, summary, detail=None):
    _state["findings"].append({
        "id": fid, "severity": severity, "surface": surface,
        "summary": summary, "detail": detail})
    print("FINDING", fid, summary)


def shot(name):
    path = os.path.join(PNG_DIR, f"browseruse-{name}.png")
    result = capture_screenshot(path)
    rel = os.path.relpath(path, OUT)
    if rel not in _state["screenshots"]:
        _state["screenshots"].append(rel)
    return {"path": rel, "result": str(result)[:300]}


def wait_js(expr, timeout=25.0, interval=0.25):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = js(expr)
            if last:
                return True
        except Exception:
            pass
        time.sleep(interval)
    print("WAIT_TIMEOUT", expr[:120], str(last)[:200])
    return False


def goto(url, wait=2.5):
    try:
        goto_url(url)
    except Exception:
        js("location.href = " + json.dumps(url))
        wait_for_load()
    time.sleep(wait)


def set_size(width, height, mobile):
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,
        deviceScaleFactor=1, mobile=bool(mobile))
    try:
        cdp("Emulation.setTouchEmulationEnabled", enabled=bool(mobile))
    except Exception:
        pass
    time.sleep(0.4)


def http_json(path, data=None, headers=None):
    url = BASE + path
    req = urllib.request.Request(
        url, method="POST" if data is not None else "GET")
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    body = json.dumps(data).encode("utf-8") if data is not None else None
    with urllib.request.urlopen(req, data=body, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def setup_auth(open_new_tab=False):
    if open_new_tab:
        new_tab(BASE + "/web/")
        time.sleep(2.0)
    goto(BASE + "/web/", wait=2.0)
    js("sessionStorage.setItem('adminbot.initData', "
       + json.dumps(INIT_OWNER) + ");"
       " localStorage.setItem('adminbot.active_chat_id', "
       + json.dumps(str(CHAT_ID)) + "); true")
    cdp("Page.reload", ignoreCache=True)
    time.sleep(3.0)
    wait_js("document.title.includes('AdminBot')", 10)
    check("auth.boot_title",
          "AdminBot" in str(js("document.title")), js("document.title"))


def open_shop_admin():
    goto(BASE + "/web/#/shop", wait=2.2)
    wait_js("!!document.querySelector('[data-shop-page]')", 20)
    if not js("!!document.querySelector('[data-shop-admin]')"):
        js("(() => { const b=document.querySelector("
           "'[data-shop-admin-open]'); if (b) b.click(); return !!b; })()")
        wait_js("!!document.querySelector('[data-shop-admin-product]')", 20)
    if not js("!!document.querySelector("
              "'[data-shop-admin-product=\"task\"]')"):
        js("(() => { const t=document.querySelector("
           "'[data-shop-admin-tab=\"products\"]'); if (t) t.click();"
           " return !!t; })()")
        wait_js("!!document.querySelector("
                "'[data-shop-admin-product=\"task\"]')", 15)
    time.sleep(0.5)


def close_editor():
    if js("!!document.querySelector('[data-shop-admin-editor]')"):
        js("(() => { const b=document.querySelector("
           "'[data-shop-admin-editor] [data-shop-admin-cancel]');"
           " if (b) b.click(); return !!b; })()")
        wait_js("!document.querySelector('[data-shop-admin-editor]')", 15)


def open_task_scope_params():
    js("(() => { const box=document.querySelector("
       "'[data-shop-admin-product=\"task\"]'); if (!box) return false;"
       " const b=[...box.querySelectorAll('button')].find("
       "x => (x.innerText||'').includes('Настроить'));"
       " if (b) b.click(); return !!b; })()")
    wait_js("(() => { const r=document.querySelector("
            "'[data-shop-task-scope]'); return !!r && "
            "!r.querySelector('[data-shop-task-scope-loading]') && "
            "(!!r.querySelector('[data-shop-task-scope-tools]') || "
            "!!r.querySelector('[data-shop-task-scope-error]')); })()", 25)
    js("(() => { const b=document.querySelector("
       "'[data-shop-task-scope-tab=\"params\"]'); if (b) b.click();"
       " return !!b; })()")
    time.sleep(0.4)
    js("(() => { const el=document.querySelector("
       "'[data-shop-task-scope-search]'); if (!el) return false;"
       " const set=Object.getOwnPropertyDescriptor("
       "window.HTMLInputElement.prototype,'value').set;"
       " set.call(el,'пошёл'); el.dispatchEvent(new Event('input',"
       "{bubbles:true})); el.dispatchEvent(new Event('change',"
       "{bubbles:true})); return true; })()")
    time.sleep(0.8)


JS_TASK_ROW = """(() => {
  const root=document.querySelector('[data-shop-task-scope]');
  if (!root) return {present:false};
  const row=root.querySelector(
    '[data-shop-task-scope-param="flags.slavik_catchall_enabled"]');
  const val=el=>((el&&el.innerText)||'').replace(/\\s+/g,' ').trim();
  if (!row) return {present:true, row:{present:false}};
  const r=row.getBoundingClientRect();
  const name=row.querySelector('.shop-task-scope-name');
  const subs=[...row.querySelectorAll('.shop-task-scope-sub')].map(val);
  const selects=[...row.querySelectorAll('select')].map(s=>{
    const b=s.getBoundingClientRect();
    return {left:Math.round(b.left), right:Math.round(b.right)};
  });
  return {present:true,
    row:{present:true,
      text:val(row),
      titleText:name?String(name.childNodes[0]&&name.childNodes[0].textContent||'').trim():'',
      subs:subs,
      left:Math.round(r.left), right:Math.round(r.right),
      rowOverflow:row.scrollWidth-row.clientWidth,
      nameOverflow:name?name.scrollWidth-name.clientWidth:0,
      clippedSelects:selects.filter(s=>s.left < -1 || s.right > window.innerWidth+1)
    },
    docOverflow:document.documentElement.scrollWidth-window.innerWidth,
    scopeOverflow:root.scrollWidth-root.clientWidth};
})()"""


def check_task_scope(width, height, mobile):
    label = f"{width}x{height}"
    set_size(width, height, mobile)
    open_shop_admin()
    open_task_scope_params()
    data = js(JS_TASK_ROW)
    _state["observations"][f"task_scope.{label}"] = data
    row = data.get("row") or {}
    check(f"task_scope.{label}.row_present",
          data.get("present") and row.get("present"), data)
    check(f"task_scope.{label}.title_visible",
          "Славик: ответ «пошёл нахуй»" in row.get("titleText", ""), row)
    check(f"task_scope.{label}.description_visible",
          any("Отправлять «пошёл нахуй»" in s
              for s in row.get("subs") or []), row)
    check(f"task_scope.{label}.no_raw_key_as_primary",
          "flags.slavik_catchall_enabled" not in row.get("text", "")
          and "flags.slavik_catchall_enabled"
          not in row.get("titleText", ""), row)
    check(f"task_scope.{label}.no_clipping_or_overflow",
          row.get("rowOverflow", 99) <= 1
          and row.get("nameOverflow", 99) <= 1
          and row.get("right", 99999) <= width + 1
          and data.get("docOverflow", 99) <= 2
          and data.get("scopeOverflow", 99) <= 1
          and not row.get("clippedSelects"), data)
    js("(() => { const row=document.querySelector("
       "'[data-shop-task-scope-param=\"flags.slavik_catchall_enabled\"]');"
       " if (row) row.scrollIntoView({block:'center'}); return !!row; })()")
    time.sleep(0.3)
    shot(f"{width}-task-scope-param")
    close_editor()


JS_SETTINGS = """(() => {
  const body=(document.body.innerText||'').replace(/\\s+/g,' ').trim();
  const inp=document.querySelector('[data-config-search] input');
  const empty=document.querySelector('[data-empty-search]');
  const groups=[...document.querySelectorAll('[data-config-group]')].map(g=>({
    id:g.getAttribute('data-config-group'),
    cards:g.querySelectorAll('.card.p-4').length,
    hasCatchall:(g.innerText||'').includes('Славик: ответ «пошёл нахуй»')}));
  const cards=[...document.querySelectorAll('.card.p-4')];
  const card=cards.find(c=>(c.innerText||'').includes(
    'Славик: ответ «пошёл нахуй»'));
  let catchInfo={present:false};
  if (card) {
    const r=card.getBoundingClientRect();
    const titleEl=[...card.querySelectorAll('.text-sm.font-semibold')]
      .find(e=>(e.innerText||'').trim()==='Славик: ответ «пошёл нахуй»');
    const titleText=titleEl?(titleEl.innerText||'').trim():'';
    const pg=card.closest('[data-config-group]');
    catchInfo={present:true,
      titleText:titleText,
      titleContainsRawKey:titleText.includes('flags.slavik_catchall_enabled'),
      cardText:(card.innerText||'').replace(/\\s+/g,' ').trim().slice(0,800),
      cardHasDescription:(card.innerText||'').includes('Отправлять «пошёл нахуй»'),
      cardHasRawKey:(card.innerText||'').includes('flags.slavik_catchall_enabled'),
      groupId:pg?pg.getAttribute('data-config-group'):null,
      left:Math.round(r.left), right:Math.round(r.right),
      cardOverflow:card.scrollWidth-card.clientWidth,
      titleOverflow:titleEl?titleEl.scrollWidth-titleEl.clientWidth:0,
      allInViewport:r.left>=-1 && r.right<=window.innerWidth+1};
  }
  return {
    hasSearch: !!inp,
    searchValue: inp?inp.value:'',
    titlePresent: body.includes('Славик: ответ «пошёл нахуй»'),
    rawKeyPresent: body.includes('flags.slavik_catchall_enabled'),
    empty: empty?{present:true,role:empty.getAttribute('role'),
      ariaLive:empty.getAttribute('aria-live'),
      text:(empty.innerText||'').replace(/\\s+/g,' ').trim()}:{present:false},
    groups:groups,
    catchall:catchInfo,
    docOverflow: document.documentElement.scrollWidth-window.innerWidth,
    tail: body.slice(-700)};
})()"""


def set_search(value):
    js("(() => { const el=document.querySelector("
       "'[data-config-search] input'); if (!el) return false;"
       " const set=Object.getOwnPropertyDescriptor("
       "window.HTMLInputElement.prototype,'value').set;"
       " set.call(el," + json.dumps(value) + ");"
       " el.dispatchEvent(new Event('input',{bubbles:true}));"
       " el.dispatchEvent(new Event('change',{bubbles:true}));"
       " return true; })()")
    time.sleep(0.9)


def expand_catch_details():
    js(r"""(() => {
      const cards=[...document.querySelectorAll('.card.p-4')];
      const card=cards.find(c=>(c.innerText||'').includes(
        'Славик: ответ «пошёл нахуй»'));
      if (!card) return false;
      const d=card.querySelector('details');
      if (d && !d.open) d.open=true;
      return true;
    })()""")
    time.sleep(0.25)


def check_settings_permsoc(width, height, mobile):
    label = f"{width}x{height}"
    set_size(width, height, mobile)
    goto(BASE + "/web/#/permsoc", wait=3.0)
    wait_js("!!document.querySelector('[data-config-search] input')", 25)
    time.sleep(0.6)
    before = js(JS_SETTINGS)
    expand_catch_details()
    before_expanded = js(JS_SETTINGS)
    js("(() => { const card=[...document.querySelectorAll('.card.p-4')]"
       ".find(c=>(c.innerText||'').includes('Славик: ответ «пошёл нахуй»'));"
       " if (card) card.scrollIntoView({block:'center'}); return !!card; })()")
    time.sleep(0.3)
    shot(f"{width}-settings-permsoc-nosearch")
    set_search("пошёл")
    expand_catch_details()
    after = js(JS_SETTINGS)
    _state["observations"][f"settings_permsoc.{label}"] = {
        "before": before, "before_expanded": before_expanded,
        "after": after}
    catch = after.get("catchall") or {}
    check(f"settings_permsoc.{label}.loaded",
          after.get("hasSearch") and after.get("searchValue") == "пошёл",
          after)
    check(f"settings_permsoc.{label}.no_overflow",
          after.get("docOverflow", 99) <= 2, after.get("docOverflow"))
    check(f"settings_permsoc.{label}.present_without_search",
          before.get("titlePresent") is True
          and (before.get("catchall") or {}).get("present") is True
          and (before_expanded.get("catchall") or {}).get(
              "cardHasDescription") is True,
          {"before": before.get("catchall"),
           "expanded": (before_expanded.get("catchall") or {}).get("cardText")})
    check(f"settings_permsoc.{label}.present_after_search",
          after.get("titlePresent") is True
          and catch.get("present") is True
          and catch.get("groupId") == "slavik",
          {"catchall": catch, "groups": after.get("groups")})
    check(f"settings_permsoc.{label}.description_visible",
          catch.get("cardHasDescription") is True, catch)
    check(f"settings_permsoc.{label}.no_raw_key_primary",
          catch.get("titleContainsRawKey") is False
          and catch.get("titleText") == "Славик: ответ «пошёл нахуй»",
          catch)
    check(f"settings_permsoc.{label}.no_clipping_or_overflow",
          catch.get("cardOverflow", 99) <= 1
          and catch.get("titleOverflow", 99) <= 1
          and catch.get("allInViewport") is True
          and catch.get("right", 99999) <= width + 1,
          catch)
    check(f"settings_permsoc.{label}.no_empty_owner_shells",
          all(g.get("cards", 0) > 0 for g in after.get("groups") or [])
          and any(g.get("hasCatchall") for g in after.get("groups") or []),
          after.get("groups"))
    check(f"settings_permsoc.{label}.no_empty_status_when_results",
          after.get("empty", {}).get("present") is False,
          after.get("empty"))
    js("(() => { const card=[...document.querySelectorAll('.card.p-4')]"
       ".find(c=>(c.innerText||'').includes('Славик: ответ «пошёл нахуй»'));"
       " if (card) card.scrollIntoView({block:'center'}); return !!card; })()")
    time.sleep(0.3)
    shot(f"{width}-settings-permsoc-search")
    set_search("нет-совпадений-zzz")
    empty_search = js(JS_SETTINGS)
    _state["observations"][f"settings_permsoc_empty.{label}"] = empty_search
    check(f"settings_permsoc.{label}.empty_search_accessible",
          empty_search.get("empty", {}).get("present") is True
          and empty_search.get("empty", {}).get("role") == "status"
          and empty_search.get("empty", {}).get("ariaLive") == "polite"
          and "Ничего не найдено" in empty_search.get(
              "empty", {}).get("text", "")
          and "нет-совпадений-zzz" in empty_search.get(
              "empty", {}).get("text", ""),
          empty_search.get("empty"))
    check(f"settings_permsoc.{label}.empty_search_hides_shells",
          len(empty_search.get("groups") or []) == 0
          and empty_search.get("titlePresent") is False
          and empty_search.get("docOverflow", 99) <= 2,
          {"groups": empty_search.get("groups"),
           "docOverflow": empty_search.get("docOverflow")})
    js("(() => { const el=document.querySelector('[data-config-search]');"
       " if (el) el.scrollIntoView({block:'start'}); return !!el; })()")
    time.sleep(0.3)
    shot(f"{width}-settings-permsoc-empty-search")


def wait_state_override(key, expected, timeout=10.0):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            state = http_json("/__visual__/state")
            doc = (state.get("chat_overrides") or {}).get(str(CHAT_ID)) or {}
            last = (doc.get("overrides") or {}).get(key)
            if last is expected:
                return True, last
        except Exception:
            pass
        time.sleep(0.35)
    return False, last


def wait_toggle_settled(selector_js, key, expected, timeout=15.0):
    """Wait for both persisted override and UI checkbox to settle, then wait
    for the post-save loadConfig refresh to finish before next click."""
    end = time.time() + timeout
    last_state = None
    last_ui = None
    ok_until = None
    while time.time() < end:
        try:
            state = http_json("/__visual__/state")
            doc = (state.get("chat_overrides") or {}).get(str(CHAT_ID)) or {}
            last_state = (doc.get("overrides") or {}).get(key)
            last_ui = js("(() => { const el=" + selector_js + ";"
                         " return el ? el.checked : null; })()")
            if last_state is expected and last_ui is expected:
                if ok_until is None:
                    ok_until = time.time() + 1.5
                elif time.time() >= ok_until:
                    return True, last_state, last_ui
            else:
                ok_until = None
        except Exception:
            ok_until = None
        time.sleep(0.35)
    return False, last_state, last_ui


def check_existing_toggles():
    set_size(1280, 900, False)
    goto(BASE + "/web/#/permsoc", wait=3.0)
    wait_js("!!document.querySelector('[data-config-search] input')", 25)
    time.sleep(0.8)
    # Owner summary toggle: existing Костик toggle (flags.kostik_enabled)
    owner = js("""(() => {
      const el=document.querySelector('input[aria-label="Включить Костик"]');
      if (!el) return {present:false};
      return {present:true, checked:el.checked, disabled:el.disabled};
    })()""")
    _state["observations"]["owner_toggle_initial"] = owner
    check("toggles.owner_kostik_present",
          owner.get("present") is True and owner.get("disabled") is False,
          owner)
    if owner.get("present") and not owner.get("disabled"):
        before = owner.get("checked")
        js("document.querySelector("
           "'input[aria-label=\"Включить Костик\"]').click(); true")
        ok, override, after_ui = wait_toggle_settled(
            "document.querySelector('input[aria-label=\"Включить Костик\"]')",
            "flags.kostik_enabled", not before)
        _state["observations"]["owner_toggle_after"] = {
            "before": before, "after_ui": after_ui, "override": override}
        check("toggles.owner_kostik_persists",
              ok and after_ui is not before, _state["observations"][
                  "owner_toggle_after"])
        js("document.querySelector("
           "'input[aria-label=\"Включить Костик\"]').click(); true")
        ok2, override2, after_ui2 = wait_toggle_settled(
            "document.querySelector('input[aria-label=\"Включить Костик\"]')",
            "flags.kostik_enabled", before)
        check("toggles.owner_kostik_restored",
              ok2 and after_ui2 is before,
              {"override": override2, "ui": after_ui2, "expected": before})
    # Existing boolean card toggle flags.olya_caption_enabled
    key = "flags.olya_caption_enabled"
    initial = js("""(() => {
      const el=document.querySelector(
        '.card.p-4 input[data-cfg-key="flags.olya_caption_enabled"]');
      if (!el) return {present:false};
      return {present:true, checked:el.checked, disabled:el.disabled};
    })()""")
    _state["observations"]["card_toggle_initial"] = initial
    check("toggles.card_bool_present",
          initial.get("present") is True
          and initial.get("disabled") is False, initial)
    if initial.get("present") and not initial.get("disabled"):
        before = initial.get("checked")
        card_js = ("document.querySelector('.card.p-4 "
                   "input[data-cfg-key=\"flags.olya_caption_enabled\"]')")
        js(card_js + ".click(); true")
        ok, override, after_ui = wait_toggle_settled(
            card_js, key, not before)
        _state["observations"]["card_toggle_after"] = {
            "key": key, "before": before, "after_ui": after_ui,
            "override": override}
        check("toggles.card_bool_persists",
              ok and after_ui is not before, _state["observations"][
                  "card_toggle_after"])
        js(card_js + ".click(); true")
        ok2, override2, after_ui2 = wait_toggle_settled(
            card_js, key, before)
        check("toggles.card_bool_restored",
              ok2 and after_ui2 is before,
              {"override": override2, "ui": after_ui2, "expected": before})


JS_ACTIVE = """(() => {
  const root=document.querySelector('[data-shop-admin]');
  if (!root) return {open:false};
  const cards=[...root.querySelectorAll('[data-shop-action]')].map(c=>{
    const sched=c.querySelector('[data-shop-action-schedule]');
    const r=c.getBoundingClientRect();
    return {id:c.getAttribute('data-shop-action'),
      text:(c.innerText||'').replace(/\\s+/g,' ').trim(),
      scheduleText:sched?(sched.innerText||'').replace(/\\s+/g,' ').trim():'',
      left:Math.round(r.left), right:Math.round(r.right),
      cardOverflow:c.scrollWidth-c.clientWidth};});
  const empty=root.querySelector('.shop-empty');
  const buttons=[...root.querySelectorAll('button')].filter(b=>{
    const r=b.getBoundingClientRect(); return r.width>0 && r.height>0;
  }).map(b=>{const r=b.getBoundingClientRect(); return {
    text:(b.innerText||'').trim(), left:Math.round(r.left),
    right:Math.round(r.right)};});
  return {open:true, cards:cards,
    emptyText: empty?(empty.innerText||'').replace(/\\s+/g,' ').trim():'',
    docOverflow: document.documentElement.scrollWidth-window.innerWidth,
    clippedButtons: buttons.filter(b=>b.left < -1 || b.right > window.innerWidth+1)};
})()"""


def open_admin_actions():
    close_editor()
    js("(() => { const b=document.querySelector("
       "'[data-shop-admin-tab=\"actions\"]'); if (b) b.click();"
       " return !!b; })()")
    time.sleep(0.8)


def check_actions_empty(width, height, mobile):
    label = f"{width}x{height}"
    set_size(width, height, mobile)
    open_shop_admin()
    open_admin_actions()
    data = js(JS_ACTIVE)
    _state["observations"][f"active_empty.{label}"] = data
    check(f"active_empty.{label}.state",
          data.get("open") and not data.get("cards")
          and "Активных управляемых действий нет"
          in data.get("emptyText", "") and not data.get("clippedButtons"),
          data)
    check(f"active_empty.{label}.no_overflow",
          data.get("docOverflow", 99) <= 2, data)
    js("(() => { const el=document.querySelector('[data-shop-admin]');"
       " if (el) el.scrollIntoView({block:'start'}); return !!el; })()")
    time.sleep(0.2)
    shot(f"{width}-active-actions-empty")


def check_actions_active(width, height, mobile):
    label = f"{width}x{height}"
    set_size(width, height, mobile)
    open_shop_admin()
    open_admin_actions()
    data = js(JS_ACTIVE)
    _state["observations"][f"active.{label}"] = data
    cards = data.get("cards") or []
    text = " | ".join(c.get("text", "") for c in cards)
    timed = next((c for c in cards if "Порядок: однократно"
                  in c.get("text", "")), {})
    cond = next((c for c in cards if "Порядок: по условию"
                 in c.get("text", "")), {})
    check(f"active.{label}.two_cards",
          len(cards) == 2 and timed and cond, text)
    check(f"active.{label}.no_overflow_or_clipping",
          data.get("docOverflow", 99) <= 2
          and not data.get("clippedButtons")
          and all(c.get("cardOverflow", 99) <= 1 for c in cards), data)
    check(f"active.{label}.no_raw_kind",
          "parameter_override" not in text, text)
    check(f"active.{label}.human_target_label",
          "цель настройка «Модуль саммари включён»" in text, text)
    check(f"active.{label}.timed_recurrence_and_end",
          "Порядок: однократно" in timed.get("text", "")
          and "Окончание: " in timed.get("text", "")
          and "UTC" in timed.get("text", ""), timed)
    check(f"active.{label}.condition_recurrence_and_end",
          "Порядок: по условию" in cond.get("text", "")
          and "Окончание: до выполнения условия" in cond.get("text", ""),
          cond)
    check(f"active.{label}.schedule_line_present",
          "Порядок:" in timed.get("scheduleText", "")
          and "Окончание:" in timed.get("scheduleText", "")
          and "Порядок:" in cond.get("scheduleText", "")
          and "Окончание:" in cond.get("scheduleText", ""),
          {"timed": timed.get("scheduleText"),
           "cond": cond.get("scheduleText")})
    js("(() => { const a=document.querySelector('[data-shop-action]');"
       " if (a) a.scrollIntoView({block:'center'}); return !!a; })()")
    time.sleep(0.3)
    shot(f"{width}-active-actions")
    js("(() => { const a=[...document.querySelectorAll('[data-shop-action]')]"
       ".pop(); if (a) a.scrollIntoView({block:'center'}); return !!a; })()")
    time.sleep(0.3)
    shot(f"{width}-active-actions-cards")


def check_obligations_labels(phase_name):
    data = http_json("/__visual__/obligations")
    _state["observations"][f"obligations.{phase_name}"] = data
    entries = data.get("entries") or []
    block = data.get("render_block") or ""
    if phase_name == "before_seed":
        check("obligations.before_seed.empty",
              not entries and not (data.get("history") or [])
              and "parameter_override" not in block,
              {"entries": len(entries),
               "history": len(data.get("history") or []), "block": block})
    elif phase_name == "active":
        timed = next((e for e in entries
                      if e.get("recurrence_label") == "однократно"), {})
        cond = next((e for e in entries
                     if e.get("recurrence_label") == "по условию"), {})
        check("obligations.active.human_labels",
              len(entries) == 2
              and all("настройка «Модуль саммари включён»"
                      in e.get("target_label", "") for e in entries)
              and cond.get("end_label") == "до выполнения условия"
              and cond.get("indefinite") is False
              and timed.get("end_label")
              and "UTC" in timed.get("end_label", "")
              and all("parameter_override" not in e.get("target_label", "")
                      for e in entries),
              [{k: e.get(k) for k in ("target_label", "recurrence_label",
                                      "end_label")} for e in entries])
        check("obligations.active.render_block",
              "до выполнения условия" in block
              and "настройка «Модуль саммари включён»" in block
              and "parameter_override" not in block, block)
    else:
        hist = data.get("history") or []
        check("obligations.cancelled.history_human",
              not entries and len(hist) == 2
              and all(h.get("state") == "отменено" for h in hist)
              and all("настройка «Модуль саммари включён»"
                      in h.get("target", "") for h in hist)
              and all("parameter_override" not in h.get("target", "")
                      for h in hist),
              hist)


def check_telegram_html(width, height, mobile):
    set_size(width, height, mobile)
    goto(BASE + "/__visual__/telegram.html", wait=1.0)
    info = js("""(() => {
      const body=(document.body.innerText||'');
      return {sections: document.querySelectorAll('section[data-case]').length,
        simBanner: body.includes('СИМУЛЯЦИЯ'),
        monday: body.includes('21.12.2026, понедельник'),
        kostik: body.includes('17 декабря, 18:08 по-нашему'),
        condition: body.includes('до первого сообщения от участника «Славик»'),
        conditionRestore: body.includes('После выполнения условия настройка снова включится.'),
        cancel: body.includes('снова включена в этом чате'),
        overlapShort: body.includes('Срок: 1 час, после окончания срока настройка снова выключится.'),
        oldOverlapWrong: body.includes('Срок: 1 час. После окончания срока настройка снова включится.'),
        oldWrongDate: body.includes('23 ноября'),
        rawKey: body.includes('flags.'),
        rawUserId: body.includes('55001'),
        oldCancel: body.includes('Больше не придёт'),
        rawSeconds: body.includes('604800'),
        overflow: document.documentElement.scrollWidth-window.innerWidth,
        sample: body.slice(0, 600)};
    })()""")
    _state["observations"][f"telegram.{width}"] = info
    check(f"telegram.{width}.rendered_fixed_copy",
          info.get("sections") == 12 and info.get("simBanner")
          and info.get("monday") and info.get("kostik")
          and info.get("condition") and info.get("conditionRestore")
          and info.get("cancel") and info.get("overlapShort"), info)
    check(f"telegram.{width}.no_old_defects_or_leaks",
          info.get("oldWrongDate") is False
          and info.get("oldOverlapWrong") is False
          and info.get("rawKey") is False
          and info.get("rawUserId") is False
          and info.get("oldCancel") is False
          and info.get("rawSeconds") is False, info)
    check(f"telegram.{width}.no_overflow",
          info.get("overflow", 99) <= 2, info.get("overflow"))
    js("window.scrollTo(0, 0); true")
    time.sleep(0.2)
    shot(f"{width}-telegram-render")
    if width == 1280:
        full_h = js("document.body.scrollHeight")
        js("document.querySelector('[data-case=\"params_condition_until_slava\"]')"
           ".scrollIntoView({block:'start'}); true")
        time.sleep(0.3)
        shot(f"{width}-telegram-condition")
        js("document.querySelector('[data-case=\"params_buyer_cancel_visibility\"]')"
           ".scrollIntoView({block:'start'}); true")
        time.sleep(0.3)
        shot(f"{width}-telegram-cancel-visibility")


def check_miniapp():
    set_size(390, 844, True)
    goto(BASE + "/web/shop", wait=2.2)
    wait_js("!!document.querySelector('[data-shop-page]')", 20)
    info = js("""(() => ({
      text:(document.body.innerText||'').replace(/\\s+/g,' ').trim().slice(0,800),
      admin: !!document.querySelector('[data-shop-admin]'),
      search: !!document.querySelector('[data-config-search]'),
      overflow: document.documentElement.scrollWidth-window.innerWidth}))()""")
    _state["observations"]["miniapp.390"] = info
    check("miniapp.compact_no_admin_catalog",
          info.get("admin") is False and info.get("search") is False, info)
    check("miniapp.no_overflow", info.get("overflow", 99) <= 2, info)
    shot("390-miniapp-storefront")


def cancel_and_check():
    set_size(1280, 900, False)
    open_shop_admin()
    open_admin_actions()
    js("window.confirm = () => true; true")
    for _ in range(4):
        clicked = js("(() => { const b=document.querySelector("
                     "'[data-shop-action] [data-shop-admin-cancel]');"
                     " if (!b) return false; b.click(); return true; })()")
        if not clicked:
            break
        time.sleep(1.2)
    data = js(JS_ACTIVE)
    _state["observations"]["active_after_cancel"] = data
    check("cancel.empty_after_ui_cancel",
          not data.get("cards")
          and "Активных управляемых действий нет"
          in data.get("emptyText", ""), data)
    js("(() => { const el=document.querySelector('[data-shop-admin] .shop-empty');"
       " if (el) el.scrollIntoView({block:'center'}); return !!el; })()")
    time.sleep(0.2)
    shot("1280-active-actions-after-cancel")
    check_obligations_labels("cancelled")
    state = http_json("/__visual__/state")
    doc = (state.get("chat_overrides") or {}).get(str(CHAT_ID)) or {}
    ov = doc.get("overrides") or {}
    holders = ((ov.get("shop.parameter_overrides") or {})
               .get("holders") or [])
    check("cancel.holders_removed_base_intact",
          holders == [] and ov.get("flags.summary_enabled") is True,
          {"holders": holders, "base": ov.get("flags.summary_enabled")})


def phase_empty():
    setup_auth(open_new_tab=True)
    check_obligations_labels("before_seed")
    for width, height, mobile in SIZES:
        check_task_scope(width, height, mobile)
        check_settings_permsoc(width, height, mobile)
        check_actions_empty(width, height, mobile)
    check_existing_toggles()
    check_telegram_html(1280, 900, False)
    check_telegram_html(390, 844, True)
    check_miniapp()


def phase_active():
    check_obligations_labels("active")
    for width, height, mobile in SIZES:
        check_actions_active(width, height, mobile)
    check_telegram_html(1280, 900, False)


def phase_cancel():
    cancel_and_check()


def write_result():
    _save_state()
    result = {
        "driver": "MCP Browser Use browser_exec (own Chromium; not Playwright)",
        "candidate_commit": "6a361b5a7af315ca217dd63d2ce9698789f29a47",
        "candidate_tree": "ae5bfbdd7efbfa93e8621c905f943b0c082c0e7a",
        "surface": ("local isolated served Web/Mini App stand + local "
                    "simulation-viewer HTML for real-model Telegram text"),
        "not_official_client": True,
        "checks_total": len(_state["checks"]),
        "checks_passed": sum(1 for c in _state["checks"] if c["ok"]),
        "checks_failed": sum(1 for c in _state["checks"] if not c["ok"]),
        "checks": _state["checks"],
        "findings": _state["findings"],
        "screenshots": sorted(set(_state["screenshots"])),
        "screenshots_count": len(set(_state["screenshots"])),
        "observations": _state["observations"],
    }
    open(os.path.join(JSON_DIR, "browseruse_checks.json"), "w",
         encoding="utf-8").write(
        json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({
        "total": result["checks_total"],
        "passed": result["checks_passed"],
        "failed": result["checks_failed"],
        "findings": [f["id"] for f in result["findings"]],
        "screenshots": result["screenshots_count"],
    }, ensure_ascii=False))


if PHASE == "empty":
    phase_empty()
    write_result()
elif PHASE == "active":
    phase_active()
    write_result()
elif PHASE == "cancel":
    phase_cancel()
    write_result()
else:
    print("unknown phase", PHASE)
