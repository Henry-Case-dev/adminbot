#!/usr/bin/env python3
"""Non-author combined rendered visual acceptance (Playwright Chromium).

Runs the real candidate app on the isolated local combined stand
(scripts/stand.py; external PG/Telegram/Stars/LLM boundaries simulated).
Evidence tooling only. NOT official Telegram client, NOT production.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

EVIDENCE = Path(__file__).resolve().parents[1]
PNG_DIR = EVIDENCE / "png"
JSON_DIR = EVIDENCE / "json"
RAW_DIR = EVIDENCE / "raw"
CHECKS_DIR = EVIDENCE / "checks"
for _d in (PNG_DIR, JSON_DIR, RAW_DIR, CHECKS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

BASE = os.environ.get("STAND_URL", "http://127.0.0.1:48011").rstrip("/")
META_PATH = Path(os.environ.get(
    "STAND_META", "/tmp/opencode/lp-combined-354-final-visual-accept-01/pw/meta.json"))
META = json.loads(META_PATH.read_text(encoding="utf-8"))
OWNER_ID = int(META["owner_id"])
BUYER_ID = int(META["buyer_id"])
OTHER_ID = int(META["other_id"])
CHATS = META["chats"]
CHAT_A = int(CHATS[0]["chat_id"])
CHAT_B = int(CHATS[1]["chat_id"])
CHAT_C = int(CHATS[2]["chat_id"])
CHAT_P1 = int(CHATS[3]["chat_id"])
CHAT_P2 = int(CHATS[4]["chat_id"])
CHAT_P3 = int(CHATS[5]["chat_id"])
CHAT_P4 = int(CHATS[6]["chat_id"])
CHAT_P5 = int(CHATS[7]["chat_id"])
CHAT_P6 = int(CHATS[8]["chat_id"])
TITLE_A = CHATS[0]["title"]
TITLE_B = CHATS[1]["title"]
TITLE_C = CHATS[2]["title"]
OWNER_INIT = META["init_data_owner"]
BUYER_INIT = META["init_data_buyer"]
OTHER_INIT = META["init_data_other"]
WORKTREE = Path(META["worktree"])
KEY = "prompts.checkup_system_prompt"
SETTING_KEY = "shop.task_scope.policy"

FORBIDDEN = (
    "price_xtr", "payable_price", "owner_privilege", "privilege_label",
    "pricing_mode", "free_upto", "admin_bypass", "zero_price", "stars_paid",
    "authorized_unpaid", "display_status", "product_key", "order_id",
    "chat_id", "sp:", "data-shop-", "undefined", "NaN", "[object",
    "delivered", "executing", "awaiting_payment", "refund_pending",
    "moderation_active", "personality_chat", "task_scope_invalid",
    "ScopeConfigError", "Traceback",
)
INTERNAL_RE = re.compile(
    r"(undefined|NaN|\[object Object\]|data-shop-|__stand__|price_xtr|"
    r"payable_price|task_scope_invalid|ScopeConfigError|Traceback)")

CHECKS: list[dict] = []
CAPTURED: dict = {}
ALL_FINDINGS: list[dict] = []
CONSOLE_ERRORS: list[dict] = []
PAGE_ERRORS: list[str] = []
NETWORK_LOG: list[dict] = []
SHOTS: list[str] = []


def check(name: str, ok, detail=None) -> bool:
    ok = bool(ok)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    if not ok:
        print(f"FAIL {name}: {str(detail)[:800]}", flush=True)
    return ok


def finding(fid: str, severity: str, surface: str, summary: str, detail=None):
    ALL_FINDINGS.append({"id": fid, "severity": severity, "surface": surface,
                         "summary": summary, "detail": detail})
    print(f"FINDING {fid} [{severity}] {summary}", flush=True)


def sanitize(text: str) -> str:
    text = str(text or "")
    text = re.sub(r"(initData|hash|tgWebAppData)=[^&\"\s]+", r"\1=<redacted>", text)
    text = re.sub(r'"initData"\s*:\s*"[^"]*"', '"initData": "<redacted>"', text)
    text = re.sub(r"hash=[0-9a-fA-F]{32,}", "hash=<redacted>", text)
    return text


def has_forbidden(text: str):
    val = str(text or "")
    for token in FORBIDDEN:
        if token in val:
            return token
    return None


def api_call(method: str, path: str, *, init=OWNER_INIT, chat_id=None,
             body=None, timeout=30):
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
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else {}
        except Exception:
            payload = {"raw": raw.decode("utf-8", "replace")[:300]}
        return exc.code, payload


def stand_state() -> dict:
    st, body = api_call("GET", "/__stand__/state")
    if st != 200:
        raise RuntimeError(f"stand state failed: {st} {body}")
    return body


def stand_control(body: dict):
    st, out = api_call("POST", "/__stand__/controls", body=body)
    if st != 200:
        raise RuntimeError(f"stand controls failed: {st} {out}")
    return out


def stand_config(body: dict):
    st, out = api_call("POST", "/__stand__/config", body=body)
    if st != 200:
        raise RuntimeError(f"stand config failed: {st} {out}")
    return out


def config_item(chat_id, key):
    st, cfg = api_call("GET", "/api/config", chat_id=chat_id)
    if st != 200:
        raise RuntimeError(f"config failed: {st} {cfg}")
    for it in cfg.get("items") or []:
        if it.get("key") == key:
            return it
    raise KeyError(key)


def config_chat(chat_id, key, value, *, expected=None):
    if expected is None:
        st, cfg = api_call("GET", "/api/config", chat_id=chat_id)
        expected = cfg.get("updated_at")
    return api_call("POST", "/api/config", chat_id=chat_id, body={
        "items": [{"key": key, "value": value}],
        "updated_at": expected})


def _delete_prompt(chat_id, key, token):
    url = BASE + "/api/config/chat/" + key + "?expected_updated_at=" + \
        urllib.parse.quote(str(token or ""))
    req = urllib.request.Request(url, method="DELETE", headers={
        "X-Telegram-Init-Data": OWNER_INIT, "X-Chat-Id": str(chat_id)})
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


def ensure_prompt_inherited(chat_id):
    for _ in range(3):
        st, cfg = api_call("GET", "/api/config", chat_id=chat_id)
        item = next((i for i in (cfg.get("items") or [])
                     if i.get("key") == KEY), None)
        if item and item.get("chat_source") != "chat":
            return True
        st2, out = _delete_prompt(chat_id, KEY, cfg.get("updated_at"))
        if st2 in (200, 404, 409):
            continue
    return config_item(chat_id, KEY).get("chat_source") != "chat"


def module_checkup_prompt() -> str:
    sys.path.insert(0, str(WORKTREE))
    from services.checkup_prompts import CHECKUP_SYSTEM_PROMPT
    return CHECKUP_SYSTEM_PROMPT


GLOBAL_TEXT = module_checkup_prompt()
GLOBAL_SHA = hashlib.sha256(GLOBAL_TEXT.encode("utf-8")).hexdigest()

LOCAL_PROMPT = (
    "ЛОКАЛЬНАЯ ВЕРСИЯ ЧАТА (COMBINED VISUAL)\n"
    "Собственная редакция чата для проверки наследования.\n"
    "Стиль и форма — по действующему промпту.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
EXTERNAL_PROMPT = (
    "ВНЕШНЯЯ РЕДАКЦИЯ ЧАТА (ДРУГОЕ ОКНО)\n"
    "Проверка конфликта без частичной записи.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)


def init_script(init: str, chat_id, *, global_scope=False) -> str:
    script = (
        "try { sessionStorage.setItem('adminbot.initData', " + json.dumps(init) + "); "
        "sessionStorage.setItem('initParams', JSON.stringify({tgWebAppData: " + json.dumps(init) + "})); "
        "window.Telegram = { WebApp: { initData: " + json.dumps(init) + ", "
        "initDataUnsafe: {user: {id: " + str(OWNER_ID if init == OWNER_INIT else BUYER_ID if init == BUYER_INIT else OTHER_ID) + "}}, "
        "ready(){}, expand(){}, close(){}, onEvent(){}, offEvent(){}, "
        "setHeaderColor(){}, setBackgroundColor(){}, enableClosingConfirmation(){}, "
        "disableVerticalSwipes(){}, isVersionAtLeast(){return true;}, themeParams:{}, "
        "colorScheme:'dark', viewportHeight: innerHeight, viewportStableHeight: innerHeight, "
        "BackButton:{show(){},hide(){},onClick(){},offClick(){}}, "
        "HapticFeedback:{impactOccurred(){},notificationOccurred(){},selectionChanged(){}} } }; ")
    if chat_id is not None and not global_scope:
        script += ("localStorage.setItem('adminbot.active_chat_id', "
                   + json.dumps(str(chat_id)) + "); ")
    else:
        script += "localStorage.removeItem('adminbot.active_chat_id'); "
    script += "} catch (e) {}"
    return script


def open_ctx(browser, *, init, chat_id, width, height, mobile=None,
             global_scope=False):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
        timezone_id="Asia/Yekaterinburg",
        is_mobile=bool(mobile if mobile is not None else width < 500),
        has_touch=bool(mobile if mobile is not None else width < 500))
    ctx.add_init_script(init_script(init, chat_id, global_scope=global_scope))
    page = ctx.new_page()
    p_errors: list[str] = []
    c_errors: list[dict] = []
    page.on("pageerror", lambda e: p_errors.append(sanitize(str(e))[:800]))
    page.on("console", lambda m: c_errors.append({
        "type": m.type, "text": sanitize(m.text)[:500]}) if m.type == "error" else None)
    page.on("response", lambda r: NETWORK_LOG.append({
        "driver": "playwright", "status": r.status, "method": r.request.method,
        "path": r.url.replace(BASE, "").split("?")[0],
        "request": sanitize(r.request.post_data or "")[:1000]})
        if r.status >= 400 or "/api/" in r.url else None)
    page.on("requestfailed", lambda r: NETWORK_LOG.append({
        "driver": "playwright", "event": "requestfailed",
        "url": r.url.replace(BASE, "")[:160],
        "failure": str(r.failure)}))
    return ctx, page, p_errors, c_errors


def record_errors(label, p_errors, c_errors, allowable=()):
    for e in p_errors:
        PAGE_ERRORS.append({"label": label, "error": e})
    for e in c_errors:
        if any(tok in e["text"] for tok in allowable):
            continue
        CONSOLE_ERRORS.append({"label": label, **e})


def shot(page, name: str, full_page=True):
    path = PNG_DIR / f"pw-{name}.png"
    page.screenshot(path=str(path), full_page=full_page)
    rel = str(path.relative_to(EVIDENCE))
    if rel not in SHOTS:
        SHOTS.append(rel)
    return rel


def wait_app(page, timeout=30000):
    page.wait_for_function(
        "() => window.__adminbotVm && window.__adminbotVm.me "
        "&& window.__adminbotVm.modules && window.__adminbotVm.modules.length > 0",
        timeout=timeout)
    page.wait_for_timeout(350)


def wait_shop(page, timeout=30000):
    page.wait_for_selector("[data-shop-products]", timeout=timeout)
    page.wait_for_selector("[data-shop-intro]", timeout=timeout)
    page.wait_for_timeout(400)


LAYOUT_JS = r"""(selectors) => {
  const doc = document.documentElement;
  const out = {
    innerWidth: window.innerWidth, innerHeight: window.innerHeight,
    horizontalOverflow: doc.scrollWidth - doc.clientWidth,
    offscreen: [], clipped: [],
  };
  for (const sel of selectors) {
    document.querySelectorAll(sel).forEach((el) => {
      if (el.checkVisibility && !el.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})) return;
      if (el.closest('[aria-hidden="true"]')) return;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return;
      if (r.left < -1 || r.right > window.innerWidth + 1) {
        out.offscreen.push({selector: sel, text: (el.innerText||'').slice(0,70),
          left: Math.round(r.left), right: Math.round(r.right)});
      }
      if (el.scrollWidth > el.clientWidth + 1 && cs.overflowX !== 'visible') {
        out.clipped.push({selector: sel, text: (el.innerText||'').slice(0,70),
          scrollWidth: el.scrollWidth, clientWidth: el.clientWidth});
      }
    });
  }
  return out;
}"""


def layout_metrics(page, selectors=("button", "a", "[data-shop-tab]", "[data-shop-product]",
                                    "input", "select", ".shop-card", ".shop-note")):
    return page.evaluate(LAYOUT_JS, list(selectors))


def check_layout(prefix, page, selectors=("button", "a", "input", "select"),
                 allow_hscroll=2, allow_clipped=False):
    m = layout_metrics(page, selectors)
    check(f"{prefix}.no_horizontal_overflow", m["horizontalOverflow"] <= allow_hscroll,
          m["horizontalOverflow"])
    check(f"{prefix}.no_offscreen_controls", len(m["offscreen"]) == 0,
          m["offscreen"][:5])
    if not allow_clipped:
        check(f"{prefix}.no_clipped_controls", len(m["clipped"]) == 0,
              m["clipped"][:5])
    return m


JS_MODAL = r"""(() => {
  const m = document.querySelector('[data-shop-checkout]');
  if (!m) return {open: false};
  const t = (sel) => { const e = m.querySelector(sel); return e ? (e.innerText || '').replace(/\s+/g,' ').trim() : ''; };
  const val = (sel) => { const e = m.querySelector(sel); return e ? e.value : null; };
  const panel = m.querySelector('.shop-modal__panel');
  return {
    open: true,
    title: t('.shop-modal__title'), sub: t('.shop-modal__sub'),
    howto: t('[data-shop-howto]'), examples: t('[data-shop-examples]'),
    next_step: t('[data-shop-next-step]'), summary: t('[data-shop-summary]'),
    cta: t('[data-shop-confirm]'),
    cta_disabled: !!((m.querySelector('[data-shop-confirm]')||{}).disabled),
    blocked: t('[data-shop-checkout-blocked]'),
    intake_error: t('[data-shop-intake-error]'),
    intake_message: t('[data-shop-intake-message]'),
    intake_preview: t('[data-shop-intake-preview]'),
    prompt_value: val('[data-shop-target-prompt]'),
    personality_value: val('[data-shop-personality-text]'),
    task_value: val('[data-shop-task-text]'),
    moderation_value: val('[data-shop-moderation-text]'),
    vote_value: val('[data-shop-vote-text]'),
    cancel_label: t('.shop-modal__foot .btn-ghost'),
    whole: (m.innerText || '').replace(/\s+/g, ' ').trim(),
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    dialogRole: m.getAttribute('role') || '',
    ariaModal: m.getAttribute('aria-modal') || '',
  };
})()"""


def modal_capture(page):
    page.locator("[data-shop-checkout]").wait_for(state="visible", timeout=8000)
    return page.evaluate(JS_MODAL)


def close_shop_modal(page):
    if page.locator("[data-shop-checkout]").count():
        page.locator(".shop-modal__foot .btn-ghost").first.click()
        page.wait_for_timeout(350)


JS_SHOP_ACTIVE = r"""(() => ({
  rows: [...document.querySelectorAll('[data-shop-active-order]')].map(e => ({
    id: e.getAttribute('data-shop-active-order'),
    text: e.innerText,
    cancel_buttons: [...e.querySelectorAll('[data-shop-order-cancel]')].map(b => ({
      label: b.innerText.trim(),
      kind: b.getAttribute('data-shop-cancel-kind') || '',
      disabled: !!b.disabled,
    })),
  })),
}))()"""

JS_PROMPT = r"""(() => {
  const ed = document.querySelector('[data-prompt-editor]');
  if (!ed) return {err: 'no editor'};
  const card = ed.querySelector('.pv');
  const ta = ed.querySelector('textarea');
  const btn = ed.querySelector('[data-pv-inherit-global]');
  const save = ed.querySelector('[data-pv-save]');
  const discard = ed.querySelector('[data-pv-discard]');
  const hist = ed.querySelector('[data-prompt-history-toggle]');
  const state = ed.querySelector('[data-pv-state]');
  const scope = card ? card.querySelector('[data-pv-scope]') : null;
  const notice = ed.querySelector('[data-pv-notice]');
  const dirty = card ? card.querySelector('[data-pv-dirty]') : null;
  const meta = document.querySelector('[data-prompt-meta]');
  const inline = ed.querySelector('[data-pv-inline-result]')
    || document.querySelector('[data-pv-inline-result]');
  const inlineDismiss = inline ? inline.querySelector('[data-pv-inline-result-dismiss]') : null;
  const rect = (el) => { if (!el) return null; const r = el.getBoundingClientRect();
    return {x:+r.x.toFixed(1), y:+r.y.toFixed(1), w:+r.width.toFixed(1),
      h:+r.height.toFixed(1), top:+r.top.toFixed(1), bottom:+r.bottom.toFixed(1),
      left:+r.left.toFixed(1), right:+r.right.toFixed(1)}; };
  return {
    state: state ? state.textContent.trim() : null,
    scope: scope ? scope.textContent.trim() : null,
    text: ta ? ta.value : null,
    textLen: ta ? ta.value.length : 0,
    inherit: btn ? {text: btn.textContent.trim(), disabled: !!btn.disabled, rect: rect(btn)} : null,
    save: save ? {text: save.textContent.trim(), disabled: !!save.disabled, rect: rect(save)} : null,
    discard: discard ? {text: discard.textContent.trim(), disabled: !!discard.disabled, rect: rect(discard)} : null,
    history: hist ? {text: hist.textContent.replace(/\s+/g,' ').trim(), rect: rect(hist)} : null,
    notice: notice ? notice.textContent.trim() : null,
    sourceText: meta ? meta.innerText.replace(/\s+/g, ' ').trim() : '',
    inline: inline ? {
      text: (inline.innerText || '').replace(/\s+/g, ' ').trim(),
      role: inline.getAttribute('role') || '',
      live: inline.getAttribute('aria-live') || '',
      visible: (() => { const r = inline.getBoundingClientRect(); const cs = getComputedStyle(inline);
        return !!(r.width > 0 && r.height > 0 && cs.display !== 'none' && cs.visibility !== 'hidden'
          && r.top >= -1 && r.bottom <= window.innerHeight + 1); })(),
      insideX: (() => { const r = inline.getBoundingClientRect(); return r.left >= -1 && r.right <= window.innerWidth + 1; })(),
      clipped: inline.scrollWidth > inline.clientWidth + 1 || inline.scrollHeight > inline.clientHeight + 1,
      rect: rect(inline),
      dismiss: inlineDismiss ? {ariaLabel: inlineDismiss.getAttribute('aria-label') || '',
        title: inlineDismiss.getAttribute('title') || '', rect: rect(inlineDismiss)} : null,
    } : null,
    panelOpen: !!document.querySelector('[data-pv-panel]'),
    effectiveDetail: (ed.querySelector('[data-pv-effective] pre') || {}).textContent || '',
    dirty: !!dirty, dirtyText: dirty ? dirty.textContent.trim() : '',
    taAria: ta ? (ta.getAttribute('aria-label') || '') : '',
    hscroll: document.documentElement.scrollWidth - window.innerWidth,
    vw: window.innerWidth, vh: window.innerHeight,
    activeChat: window.__adminbotVm ? window.__adminbotVm.activeChatId : null,
    promptKey: card ? card.getAttribute('data-pv-key') : null,
  };
})()"""


def open_prompt(page, key=KEY):
    route = page.evaluate("""(key) => {
      const vm = window.__adminbotVm;
      let found = null;
      for (const m of (vm.modules || [])) {
        const items = vm.workspacePromptItems(m) || [];
        const it = items.find((x) => x.key === key) || items.find((x) => x.stage === key);
        if (it) { found = {m, it}; break; }
      }
      if (!found) return {err: 'prompt key not found in modules', key};
      const slug = vm.routeSlugOf(found.m);
      const route = '#/ai/prompts/' + slug
        + (found.it.stage ? '/' + found.it.stage : '')
        + '/' + encodeURIComponent(found.it.key);
      vm.navigateTo(route);
      return {route, slug, key: found.it.key};
    }""", key)
    if route.get("err"):
        raise RuntimeError(str(route))
    page.wait_for_selector("[data-prompt-editor] [data-pv-key]", timeout=20000)
    page.wait_for_function("""(key) => {
        const card = document.querySelector('[data-prompt-editor] [data-pv-key]');
        const st = document.querySelector('[data-prompt-editor] [data-pv-state]');
        return card && card.getAttribute('data-pv-key') === key && st
          && !((st.textContent || '').includes('Проверяем состояние'));
      }""", arg=key, timeout=20000)
    page.wait_for_timeout(350)
    return route


def prompt_wait_state(page, text, timeout=20000):
    page.wait_for_function("""(want) => {
        const el = document.querySelector('[data-prompt-editor] [data-pv-state]');
        return !!(el && (el.textContent || '').includes(want));
      }""", arg=text, timeout=timeout)
    page.wait_for_timeout(750)


def pick_scope_ui(page, text):
    page.click(".scope-trigger")
    page.wait_for_selector("#scope-panel", timeout=10000)
    page.wait_for_timeout(250)
    page.locator(".scope-option", has_text=text).first.click()
    page.wait_for_timeout(900)


JS_HISTORY = r"""(() => {
  const p = document.querySelector('[data-pv-panel]');
  if (!p) return {open: false};
  const active = p.querySelector('[data-pv-panel-active]');
  const body = p.querySelector('[data-pv-view-body]');
  return {open: true,
    active: active ? (active.textContent || '').trim() : '',
    rows: [...p.querySelectorAll('[data-prompt-history-revision]')].map(x => x.getAttribute('data-prompt-history-revision')),
    eventsOpen: !!p.querySelector('[data-pv-events]'),
    detailBody: body ? body.textContent : null};
})()"""


def open_history(page):
    if page.locator("[data-pv-panel]").count() == 0:
        page.click("[data-prompt-history-toggle]")
        page.wait_for_selector("[data-pv-panel]", timeout=15000)
        page.wait_for_timeout(450)
    dismiss = page.locator("[data-pv-result-dismiss]")
    if dismiss.count():
        dismiss.first.click()
        page.wait_for_timeout(200)


def close_history(page):
    if page.locator("[data-pv-panel]").count():
        btn = page.locator("[data-pv-panel-close]")
        if btn.count():
            btn.first.click()
            page.wait_for_timeout(250)


def show_history_events(page):
    if page.locator("[data-pv-events]").count() == 0:
        page.locator("[data-pv-events-toggle]").scroll_into_view_if_needed()
        page.click("[data-pv-events-toggle]")
        page.wait_for_selector("[data-pv-events]", timeout=10000)
        page.wait_for_timeout(350)
    return page.evaluate("() => document.querySelector('[data-pv-events]').innerText.replace(/\\s+/g, ' ')")


JS_PERMSOC = r"""(() => {
  const inp = document.querySelector('[data-config-search] input');
  const body = (document.body.innerText || '').replace(/\s+/g,' ').trim();
  const groups = [...document.querySelectorAll('[data-config-group]')].map(g => ({
    id: g.getAttribute('data-config-group'),
    cards: g.querySelectorAll('.card.p-4').length,
    hasCatchall: (g.innerText || '').includes('Славик: ответ «пошёл нахуй»'),
  }));
  const empty = document.querySelector('[data-empty-search]');
  const titleEl = [...document.querySelectorAll('.text-sm.font-semibold')]
    .find(e => (e.innerText || '').trim() === 'Славик: ответ «пошёл нахуй»');
  const catchCard = titleEl ? titleEl.closest('.card.p-4') : null;
  let catchInfo = {present: false};
  if (catchCard) {
    const r = catchCard.getBoundingClientRect();
    const titleText = titleEl ? (titleEl.innerText || '').trim() : '';
    catchInfo = {
      present: true, titleText,
      titleContainsRawKey: titleText.includes('flags.slavik_catchall_enabled'),
      cardText: (catchCard.innerText || '').replace(/\s+/g,' ').trim().slice(0, 900),
      cardHasRawKey: (catchCard.innerText || '').includes('flags.slavik_catchall_enabled'),
      cardHasDescription: (catchCard.innerText || '').includes('Отправлять «пошёл нахуй»'),
      groupId: catchCard.closest('[data-config-group]') ? catchCard.closest('[data-config-group]').getAttribute('data-config-group') : null,
      left: Math.round(r.left), right: Math.round(r.right),
      width: Math.round(r.width), height: Math.round(r.height),
      cardOverflow: catchCard.scrollWidth - catchCard.clientWidth,
      titleOverflow: titleEl ? titleEl.scrollWidth - titleEl.clientWidth : 0,
      allInViewport: r.left >= -1 && r.right <= window.innerWidth + 1,
    };
  }
  return {
    activeTab: !!document.querySelector('[data-config-search]'),
    hasSearch: !!inp, searchValue: inp ? inp.value : '',
    titlePresent: body.includes('Славик: ответ «пошёл нахуй»'),
    rawKeyPresent: body.includes('flags.slavik_catchall_enabled'),
    empty: empty ? {present: true, role: empty.getAttribute('role'),
      ariaLive: empty.getAttribute('aria-live'),
      text: (empty.innerText || '').replace(/\s+/g,' ').trim()} : {present: false},
    groups, catchall: catchInfo,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
  };
})()"""


def expand_permsoc_details(page):
    page.evaluate("""(() => {
      const titleEl = [...document.querySelectorAll('.text-sm.font-semibold')]
        .find(e => (e.innerText || '').trim() === 'Славик: ответ «пошёл нахуй»');
      if (!titleEl) return false;
      const card = titleEl.closest('.card.p-4');
      if (!card) return false;
      card.querySelectorAll('details').forEach(d => { d.open = true; });
      return true;
    })()""")
    page.wait_for_timeout(200)


JS_SCOPE = r"""(() => {
  const root = document.querySelector('[data-shop-task-scope]');
  if (!root) return {present: false};
  const visible = el => { const r = el.getBoundingClientRect(); return r.width>0 && r.height>0; };
  const selects = [...root.querySelectorAll('select')].filter(visible).map(s => {
    const r = s.getBoundingClientRect(); return {left:Math.round(r.left), right:Math.round(r.right), value:s.value, disabled:!!s.disabled, ariaLabel:s.getAttribute('aria-label')||''}; });
  const buttons = [...root.querySelectorAll('button')].filter(visible).map(b => {
    const r = b.getBoundingClientRect(); return {text:(b.innerText||'').replace(/\s+/g,' ').trim().slice(0,80), left:Math.round(r.left), right:Math.round(r.right)}; });
  const value = sel => { const s = root.querySelector(sel); return s ? s.value : null; };
  const textOf = sel => { const s = root.querySelector(sel); return s ? (s.innerText||'').replace(/\s+/g,' ').trim() : ''; };
  const paramRow = key => {
    const r = root.querySelector('[data-shop-task-scope-param="' + key + '"]');
    if (!r) return null;
    const rd = r.querySelector('[data-shop-task-scope-param-read]');
    const wr = r.querySelector('[data-shop-task-scope-param-write]');
    const notes = [...r.querySelectorAll('[data-shop-task-scope-param-scope-note]')];
    return {text:(r.innerText||'').replace(/\s+/g,' ').trim(),
      keyInText:(r.innerText||'').includes(key),
      notes:notes.map(x => (x.innerText||'').replace(/\s+/g,' ').trim()),
      readDisabled: rd ? !!rd.disabled : null, writeDisabled: wr ? !!wr.disabled : null,
      readValue: rd ? rd.value : null, writeValue: wr ? wr.value : null,
      readTitle: rd ? rd.getAttribute('title') : null, writeTitle: wr ? wr.getAttribute('title') : null,
      writeAriaDescribedby: wr ? wr.getAttribute('aria-describedby') : null};
  };
  const paramGroupRow = id => {
    const g = root.querySelector('[data-shop-task-scope-param-group="' + id + '"]');
    if (!g) return null;
    const rd = g.querySelector('select[data-shop-task-scope-param-group-read]');
    const wr = g.querySelector('select[data-shop-task-scope-param-group-write]');
    const notes = [...g.querySelectorAll('[data-shop-task-scope-param-group-note]')];
    return {text:(g.innerText||'').replace(/\s+/g,' ').trim(),
      readDisabled: rd ? !!rd.disabled : null, writeDisabled: wr ? !!wr.disabled : null,
      readValue: rd ? rd.value : null, writeValue: wr ? wr.value : null,
      writeTitle: wr ? wr.getAttribute('title') : null,
      notes:notes.map(x => (x.innerText||'').replace(/\s+/g,' ').trim())};
  };
  const moduleRow = id => {
    const r = root.querySelector('[data-shop-task-scope-module="' + id + '"]');
    if (!r) return null;
    const rd = r.querySelector('[data-shop-task-scope-module-read]');
    const wr = r.querySelector('[data-shop-task-scope-module-write]');
    return {text:(r.innerText||'').replace(/\s+/g,' ').trim(),
      readDisabled: rd ? !!rd.disabled : null, writeDisabled: wr ? !!wr.disabled : null,
      readValue: rd ? rd.value : null, writeValue: wr ? wr.value : null};
  };
  const gateInfo = gate => {
    const s = root.querySelector('[data-shop-task-scope-gate="' + gate + '"]');
    if (!s) return null;
    return {value:s.value, disabled:!!s.disabled,
      options:[...s.options].map(o => ({value:o.value, text:o.textContent.trim()}))};
  };
  const panel = root.closest('.shop-modal__panel');
  return {
    present:true, loading:!!root.querySelector('[data-shop-task-scope-loading]'),
    error:textOf('[data-shop-task-scope-error]'),
    sectionTitle:(() => { const t=[...root.children].find(c=>c.classList&&c.classList.contains('shop-section-head__title')); return t?(t.innerText||'').trim():''; })(),
    scopeText:textOf('[data-shop-task-scope-scope]'),
    hasReset:!!root.querySelector('[data-shop-task-scope-reset]'),
    tabs:[...root.querySelectorAll('[data-shop-task-scope-tab]')].map(b=>({id:b.getAttribute('data-shop-task-scope-tab'), text:(b.innerText||'').trim(), selected:b.getAttribute('aria-selected')==='true'})),
    toolCount:root.querySelectorAll('[data-shop-task-scope-tool]').length,
    toolGroups:root.querySelectorAll('[data-shop-task-scope-tool-group]').length,
    paramGroups:root.querySelectorAll('[data-shop-task-scope-param-group]').length,
    paramRows:root.querySelectorAll('[data-shop-task-scope-param]').length,
    moduleCount:root.querySelectorAll('[data-shop-task-scope-module]').length,
    moduleAreas:root.querySelectorAll('[data-shop-task-scope-module-area]').length,
    gates:{read:gateInfo('read'), write:gateInfo('write')},
    sendMessageValue:value('[data-shop-task-scope-tool="send_message"] select'),
    externalReadGroupValue:value('[data-shop-task-scope-tool-group="external_read"] select'),
    summaryModuleValue:value('[data-shop-task-scope-module="summary"] select[data-shop-task-scope-module-write]'),
    summaryParamGroupWriteValue:value('[data-shop-task-scope-param-group="flags_module_summary"] select[data-shop-task-scope-param-group-write]'),
    modelsMainGroup:paramGroupRow('models_main'), memoryRandomGroup:paramGroupRow('memory_random'),
    summaryParamGroup:paramGroupRow('flags_module_summary'),
    individualParam:paramRow('flags.summary_enabled'),
    criticalParam:paramRow('keys.llm_api_key'),
    globalOnlyParam:paramRow('models.llm_model_name'),
    randomGlobalOnlyParam:paramRow('random.primary_provider'),
    emptyStates:[...root.querySelectorAll('[data-shop-task-scope-empty]')].map(e=>({text:(e.innerText||'').trim(), role:e.getAttribute('role')||'', visible:visible(e)})),
    criticalModule:moduleRow('embeddings'),
    clippedButtons:buttons.filter(b=>b.left<-1||b.right>window.innerWidth+1),
    clippedSelects:selects.filter(s=>s.left<-1||s.right>window.innerWidth+1),
    scopeOverflow:root.scrollWidth-root.clientWidth,
    docOverflow:document.documentElement.scrollWidth-window.innerWidth,
    panelOverflow:panel?panel.scrollWidth-panel.clientWidth:0,
    text:(root.innerText||'').replace(/\s+/g,' ').trim().slice(0,14000),
  };
})()"""

JS_EDITOR = r"""(() => {
  const e = document.querySelector('[data-shop-admin-editor]');
  if (!e) return {open:false};
  const panel = e.querySelector('.shop-modal__panel');
  const save = e.querySelector('[data-shop-admin-save]');
  return {open:true,
    title:((e.querySelector('.shop-modal__title')||{}).innerText||'').trim(),
    scope:((e.querySelector('[data-shop-admin-editor-scope]')||{}).innerText||'').replace(/\s+/g,' ').trim(),
    error:((e.querySelector('[data-shop-admin-error]')||{}).innerText||'').replace(/\s+/g,' ').trim(),
    notice:((e.querySelector('[data-shop-admin-notice]')||{}).innerText||'').replace(/\s+/g,' ').trim(),
    saveDisabled:save?!!save.disabled:null,
    overflow:document.documentElement.scrollWidth-window.innerWidth,
    panelOverflow:panel?panel.scrollWidth-panel.clientWidth:0,
    text:(e.innerText||'').replace(/\s+/g,' ').trim().slice(0,9000),
  };
})()"""


def open_task_scope(page, compact=False):
    if compact:
        target = BASE + "/web/shop"
        if page.url.startswith(target):
            page.reload(wait_until="load", timeout=60000)
        else:
            page.goto(target, wait_until="load", timeout=60000)
        wait_shop(page)
    else:
        target = BASE + "/web/#/shop"
        if page.url.startswith(target):
            page.reload(wait_until="load", timeout=60000)
        else:
            page.goto(target, wait_until="load", timeout=60000)
        wait_shop(page)
    if not page.locator("[data-shop-admin]").count():
        page.locator("[data-shop-admin-open]").click()
        page.wait_for_selector("[data-shop-admin]", timeout=20000)
        page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
    page.locator('[data-shop-admin-product="task"] button', has_text="Настроить").click()
    page.wait_for_selector("[data-shop-admin-editor]", timeout=20000)
    page.wait_for_selector("[data-shop-task-scope]", timeout=20000)
    page.wait_for_function("""() => { const r=document.querySelector('[data-shop-task-scope]');
      return r && !r.querySelector('[data-shop-task-scope-loading]')
        && (r.querySelector('[data-shop-task-scope-tools]')
         || r.querySelector('[data-shop-task-scope-params]')
         || r.querySelector('[data-shop-task-scope-modules]')
         || r.querySelector('[data-shop-task-scope-error]')); }""", timeout=30000)
    page.wait_for_timeout(300)


def close_editor(page):
    if page.locator("[data-shop-admin-editor]").count():
        page.locator("[data-shop-admin-cancel]").click()
        try:
            page.wait_for_selector("[data-shop-admin-editor]", state="detached", timeout=8000)
        except Exception:
            if page.locator("[data-shop-admin-leave-discard]").count():
                page.locator("[data-shop-admin-leave-discard]").click()
                page.wait_for_selector("[data-shop-admin-editor]", state="detached", timeout=8000)
        page.wait_for_timeout(250)


def save_editor(page):
    page.locator("[data-shop-admin-save]").click()
    page.wait_for_selector("[data-shop-admin-editor]", state="detached", timeout=20000)
    page.wait_for_timeout(500)
    notice = ""
    if page.locator("[data-shop-admin-notice]").count():
        notice = page.locator("[data-shop-admin-notice]").inner_text().strip()
    return {"notice": notice}


JS_SLEEP_HISTORY = r"""(() => {
  const rows = [...document.querySelectorAll('[data-history-row], .module-history__row')].map(r => ({
    text: (r.innerText || '').replace(/\s+/g,' ').trim(),
    code: r.getAttribute('data-history-status') || '',
  }));
  const filter = document.querySelector('#module-history-filter');
  return {
    rows,
    rowCount: rows.length,
    filter: filter ? {value: filter.value, options: [...filter.options].map(o=>({value:o.value, text:o.textContent.trim()}))} : null,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
  };
})()"""


def main():
    args_ns = argparse.ArgumentParser()
    args_ns.add_argument("--out", default=str(EVIDENCE))
    args = args_ns.parse_args()
    out = Path(args.out).resolve()

    # ── Identity / API oracle checks ────────────────────────────────────
    hst, health = api_call("GET", "/__stand__/health")
    check("identity.health_200", hst == 200, health)
    check("identity.candidate_exact",
          health.get("candidate") == "c14067c2da9160f0bd863d94dc60af9224dfd406",
          health.get("candidate"))
    check("identity.candidate_tree",
          health.get("candidate_tree") == "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
          health.get("candidate_tree"))
    check("identity.version_2_58_354", health.get("version") == "2.58.354",
          health.get("version"))
    check("identity.not_official_marked",
          "NOT official Telegram" in (health.get("surface") or "")
          and "NOT production" in (health.get("surface") or ""),
          health.get("surface"))
    health_safe = {k: ("<redacted synthetic initData>" if "init_data" in k else v)
                   for k, v in health.items()}
    CAPTURED["health"] = health_safe

    st_g, cfg_g = api_call("GET", "/api/config", chat_id=None)
    check("prompt.global_config_ok", st_g == 200, cfg_g)
    g_item = next((i for i in (cfg_g.get("items") or []) if i.get("key") == KEY), None)
    check("prompt.checkup_global_present", g_item is not None, "missing")
    check("prompt.checkup_global_bytes_equal_module",
          g_item is not None and g_item.get("value") == GLOBAL_TEXT
          and hashlib.sha256((g_item.get("value") or "").encode()).hexdigest() == GLOBAL_SHA,
          {"len": len(g_item.get("value") or "") if g_item else None,
           "sha": hashlib.sha256((g_item.get("value") or "").encode()).hexdigest()[:16]})
    CAPTURED["checkup_prompt"] = {"len": len(GLOBAL_TEXT), "sha256": GLOBAL_SHA}

    cfg_a_st, cfg_a = api_call("GET", "/api/config", chat_id=CHAT_A)
    check("permsoc.api_config_chat_ok", cfg_a_st == 200, cfg_a)
    item_slavik = next((i for i in (cfg_a.get("items") or [])
                        if i.get("key") == "flags.slavik_catchall_enabled"), None)
    check("permsoc.catchall_api_item_present", item_slavik is not None, "missing")
    check("permsoc.catchall_api_human_title_description",
          item_slavik is not None
          and item_slavik.get("title") == "Славик: ответ «пошёл нахуй»"
          and "Отправлять «пошёл нахуй»" in (item_slavik.get("description") or "")
          and item_slavik.get("permsoc_owner") == "slavik",
          item_slavik)

    ts_st, ts = api_call("GET", "/api/shop/admin/task-scope", chat_id=CHAT_A)
    check("task_scope.api_owner_chat_ok", ts_st == 200 and ts.get("ok") is True, ts)
    check("task_scope.api_catalog_tools_params_modules",
          len((ts.get("catalog") or {}).get("tools") or []) >= 20
          and len((ts.get("catalog") or {}).get("params") or []) >= 100
          and len((ts.get("catalog") or {}).get("modules") or []) >= 10,
          {"tools": len((ts.get("catalog") or {}).get("tools") or []),
           "params": len((ts.get("catalog") or {}).get("params") or []),
           "modules": len((ts.get("catalog") or {}).get("modules") or [])})
    ts_buyer_st, ts_buyer = api_call("GET", "/api/shop/admin/task-scope",
                                     init=BUYER_INIT, chat_id=CHAT_A)
    check("task_scope.member_api_403", ts_buyer_st == 403,
          {"status": ts_buyer_st, "body": str(ts_buyer)[:300]})
    check("task_scope.member_api_no_leak",
          "catalog" not in json.dumps(ts_buyer, ensure_ascii=False)
          and "shop.task_scope.policy" not in json.dumps(ts_buyer, ensure_ascii=False)
          and "send_message" not in json.dumps(ts_buyer, ensure_ascii=False),
          ts_buyer)
    ts_buyer_save_st, _ = api_call(
        "POST", "/api/shop/admin/catalog/task", init=BUYER_INIT,
        chat_id=CHAT_A, body={"task_scope": {"version": 1}})
    check("task_scope.member_save_403", ts_buyer_save_st == 403, ts_buyer_save_st)
    r422_st, r422 = api_call(
        "POST", "/api/shop/admin/catalog/task", chat_id=CHAT_A,
        body={"task_scope": {"version": 1, "tools": {"send_message": "maybe"}}})
    check("task_scope.api_422_invalid_policy_safe",
          r422_st == 422 and isinstance(r422.get("detail"), dict)
          and r422["detail"].get("code") == "task_scope_invalid"
          and "Traceback" not in json.dumps(r422, ensure_ascii=False),
          {"status": r422_st, "body": str(r422)[:400]})
    r422p_st, r422p = api_call(
        "POST", "/api/shop/admin/catalog/personality", chat_id=CHAT_A,
        body={"task_scope": {"version": 1}})
    check("task_scope.api_422_wrong_product",
          r422p_st == 422
          and isinstance(r422p.get("detail"), dict)
          and r422p["detail"].get("code") == "task_scope_invalid",
          {"status": r422p_st, "body": str(r422p)[:400]})

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            ost, orders_payload = api_call("GET", "/api/shop/orders",
                                           init=BUYER_INIT, chat_id=CHAT_A)
            check("shop.api_orders_200", ost == 200, orders_payload)
            orders = orders_payload.get("orders") or []
            active_orders = [o for o in orders if o.get("active")]
            seeded = stand_state().get("seeded") or {}
            CAPTURED["shop_seeded"] = seeded
            check("shop.seeded_active_services",
                  len(active_orders) >= 3,
                  [o.get("product_key") for o in active_orders])

            WIDTHS = [(1440, 900, "/web/#/shop", "web"),
                      (1280, 900, "/web/#/shop", "web"),
                      (390, 844, "/web/#/shop", "web"),
                      (320, 640, "/web/#/shop", "web"),
                      (1440, 900, "/web/shop", "miniapp"),
                      (1280, 900, "/web/shop", "miniapp"),
                      (390, 844, "/web/shop", "miniapp"),
                      (320, 640, "/web/shop", "miniapp")]

            for width, height, path, surface_name in WIDTHS:
                vp = f"{width}x{height}"
                label = f"{surface_name}.{vp}"
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=BUYER_INIT, chat_id=CHAT_A,
                    width=width, height=height)
                try:
                    page.goto(BASE + path, wait_until="load", timeout=60000)
                    wait_shop(page)
                    if surface_name == "web":
                        active_chat = page.evaluate("() => window.__adminbotVm.activeChatId")
                    else:
                        active_chat = page.evaluate("""() => {
                          const s = document.querySelector('.shop-field select');
                          return s ? s.value : null;
                        }""")
                    check(f"{label}.active_chat",
                          str(active_chat) == str(CHAT_A), active_chat)
                    intro = page.locator("[data-shop-intro]").inner_text()
                    check(f"{label}.intro_human_explainer",
                          "Здесь можно" in intro and len(intro) > 40, intro)
                    count = page.locator("[data-shop-product]").count()
                    check(f"{label}.six_products", count == 6, count)
                    storefront_text = page.locator("[data-shop-page]").inner_text()
                    check(f"{label}.no_forbidden_storefront",
                          has_forbidden(storefront_text) is None,
                          has_forbidden(storefront_text))
                    if surface_name == "miniapp":
                        check(f"{label}.no_admin_shell",
                              page.locator("[data-shop-admin-open]").count() == 0,
                              "admin open visible")
                    check_layout(label, page,
                                 ("button", "a", "[data-shop-tab]", "[data-shop-product]",
                                  ".shop-card", ".shop-note"))
                    check(f"{label}.normal_no_page_errors", not p_errors, p_errors[:3])
                    record_errors(label, p_errors, c_errors)
                    if (width in (1440, 390) and surface_name == "web") or width == 390:
                        shot(page, f"{label.replace('/','_')}-storefront")

                    if surface_name == "web" and width in (1440, 390):
                        for key in ("personality", "task", "moderation",
                                    "personality_vote", "avatar", "image_generation"):
                            page.locator(f'[data-shop-product="{key}"]').click()
                            data = modal_capture(page)
                            pref = f"{label}.modal.{key}"
                            check(f"{pref}.dialog_semantics",
                                  data["dialogRole"] == "dialog" and data["ariaModal"] == "true",
                                  {k: data.get(k) for k in ("dialogRole", "ariaModal")})
                            next_required = key != "avatar"
                            check(f"{pref}.title_howto_next",
                                  bool(data["title"]) and bool(data["howto"])
                                  and bool(data["summary"])
                                  and (bool(data["next_step"]) if next_required
                                       else data["next_step"] == ""),
                                  {k: data.get(k) for k in ("title", "howto", "next_step", "summary")})
                            check(f"{pref}.no_forbidden_modal",
                                  has_forbidden(data["whole"]) is None,
                                  has_forbidden(data["whole"]))
                            check(f"{pref}.no_modal_overflow",
                                  data["panelOverflow"] <= 1, data["panelOverflow"])
                            if key == "image_generation":
                                check(f"{pref}.no_prompt_field",
                                      data["prompt_value"] is None
                                      and "Что нарисовать" not in data["whole"],
                                      data["whole"][:400])
                                check(f"{pref}.cta_enabled_pack_price",
                                      data["cta_disabled"] is False
                                      and "5" in data["cta"] and "40" in data["cta"],
                                      data["cta"])
                            if width == 1440 and key in ("personality", "image_generation", "moderation"):
                                shot(page, f"{label.replace('/','_')}-modal-{key}")
                            close_shop_modal(page)
                            check(f"{pref}.closed_on_cancel",
                                  page.locator("[data-shop-checkout]").count() == 0,
                                  "modal still open")
                    elif surface_name == "web" and width in (1280, 320):
                        for key in ("personality", "image_generation"):
                            page.locator(f'[data-shop-product="{key}"]').click()
                            data = modal_capture(page)
                            pref = f"{label}.modal.{key}"
                            check(f"{pref}.explainer_present",
                                  bool(data["title"]) and bool(data["howto"])
                                  and bool(data["next_step"]), data["whole"][:300])
                            check(f"{pref}.no_modal_overflow",
                                  data["panelOverflow"] <= 1, data["panelOverflow"])
                            close_shop_modal(page)

                    page.locator('[data-shop-tab="active"]').click()
                    page.wait_for_selector("[data-shop-active]", timeout=8000)
                    page.wait_for_timeout(300)
                    active_dom = page.evaluate(JS_SHOP_ACTIVE)
                    rows = active_dom["rows"]
                    check(f"{label}.active_count_matches_api",
                          len(rows) == len(active_orders),
                          {"dom": len(rows), "api": len(active_orders)})
                    joined = "\n".join(r["text"] for r in rows)
                    for seed_key in ("personality_expired", "personality_stopped",
                                     "personality_replaced_old"):
                        check(f"{label}.active_hidden_{seed_key}",
                              seeded.get(seed_key, "") not in joined
                              and seed_key not in joined, seed_key)
                    check(f"{label}.active_no_forbidden",
                          has_forbidden(joined) is None, has_forbidden(joined))
                    check(f"{label}.active_truthful_status_labels",
                          "Действует" in joined and "Идёт голосование" in joined
                          and "Выполнено" not in joined, joined[:700])
                    check(f"{label}.active_chat_scope_labels",
                          f"Чат: {TITLE_A}" in joined and f"Чат: {TITLE_B}" in joined
                          and "Во всех чатах" in joined, joined[:1200])
                    for row in rows:
                        check(f"{label}.active_single_date_{row['id'][:8]}",
                              row["text"].count("Действует до") <= 1
                              and row["text"].count("осталось") <= 1,
                              row["text"])
                    active_by_id = {o.get("order_id"): o for o in active_orders}
                    cancel_expected = [o for o in active_orders if o.get("can_cancel")]
                    check(f"{label}.cancel_count_matches_api",
                          sum(len(r["cancel_buttons"]) for r in rows) == len(cancel_expected),
                          {"dom": sum(len(r["cancel_buttons"]) for r in rows),
                           "api": len(cancel_expected)})
                    check(f"{label}.cancel_bound_per_obligation",
                          all(
                              len(next((r for r in rows if r["id"] == o["order_id"]),
                                       {"cancel_buttons": []})["cancel_buttons"]) == 1
                              and next((r for r in rows if r["id"] == o["order_id"]),
                                       {"cancel_buttons": [{}]})["cancel_buttons"][0].get("label")
                              == (o.get("cancel_label") or "")
                              and next((r for r in rows if r["id"] == o["order_id"]),
                                       {"cancel_buttons": [{}]})["cancel_buttons"][0].get("kind")
                              == (o.get("cancel_kind") or "")
                              for o in cancel_expected),
                          {"expected": [(o.get("order_id"), o.get("cancel_label"),
                                         o.get("cancel_kind")) for o in cancel_expected],
                           "dom": rows})
                    check(f"{label}.cancel_non_stoppable_none",
                          all(not r["cancel_buttons"] for r in rows
                              if active_by_id.get(r["id"], {}).get("can_cancel") is not True),
                          rows)
                    check(f"{label}.cancel_labels_human",
                          all(b["label"] in ("Остановить", "Отменить")
                              for r in rows for b in r["cancel_buttons"]),
                          [b for r in rows for b in r["cancel_buttons"]])
                    state_now = stand_state()
                    vote = next((v for v in state_now.get("votes", [])
                                 if v.get("order_id") == seeded.get("vote_open")), None)
                    vote_order = next((o for o in orders
                                       if o.get("order_id") == seeded.get("vote_open")), None)
                    if vote_order is not None and vote is not None:
                        closes = datetime.fromtimestamp(int(vote["closes_at"]), tz=timezone.utc)
                        until = vote_order.get("active_until") or ""
                        check(f"{label}.vote_matches_closes_at",
                              bool(until) and abs((datetime.fromisoformat(
                                  until.replace("Z", "+00:00")) - closes).total_seconds()) < 1.5
                              and (vote["closes_at"] - vote["created_at"]) == 600,
                              {"vote": vote, "active_until": until})
                        vote_row = next((r["text"] for r in rows
                                         if r["id"] == seeded.get("vote_open")), "")
                        m_min = re.search(r"Осталось\s+(\d+)\s+мин", vote_row)
                        min_left = int(m_min.group(1)) if m_min else -1
                        check(f"{label}.vote_countdown_human_ttl",
                              "Идёт голосование" in vote_row and "Осталось" in vote_row
                              and 1 <= min_left <= 15
                              and not re.search(r"\d+\s+ч", vote_row)
                              and not re.search(r"\d+\s+дн", vote_row), vote_row)
                    check_layout(label + ".active", page,
                                 ("button", "[data-shop-tab]", "[data-shop-active-order]", ".shop-state"))
                    if width in (1440, 390) and surface_name == "web":
                        shot(page, f"{label.replace('/','_')}-active")
                    CAPTURED[f"{label}.active"] = {
                        "rows": rows,
                        "api_active": [{k: o.get(k) for k in (
                            "product_key", "detail", "active_state", "active_until",
                            "scope", "scope_label", "chat_id", "status_label",
                            "indefinite", "can_cancel", "cancel_label", "cancel_kind")}
                            for o in active_orders]}

                    page.locator('[data-shop-tab="orders"]').click()
                    page.wait_for_selector("[data-shop-orders]", timeout=8000)
                    page.wait_for_timeout(300)
                    order_rows = page.evaluate("""() => [...document.querySelectorAll('[data-shop-order]')]
                      .map(e => ({id: e.getAttribute('data-shop-order'), text: e.innerText}))""")
                    otext = "\n".join(r["text"] for r in order_rows)
                    check(f"{label}.orders_no_forbidden",
                          has_forbidden(otext) is None, has_forbidden(otext))
                    rows_by_id = {r["id"]: r["text"] for r in order_rows}
                    for entry in orders:
                        oid = entry.get("order_id")
                        rtext = rows_by_id.get(oid, "")
                        if oid in rows_by_id:
                            label_exp = entry.get("status_label") or ""
                            check(f"{label}.order_status_{oid[:8]}",
                                  label_exp in rtext,
                                  {"expected": label_exp, "row": rtext[:260]})
                            if entry.get("active"):
                                check(f"{label}.order_active_not_completed_{oid[:8]}",
                                      "Выполнено" not in rtext,
                                      {"status": entry.get("display_status"),
                                       "label": entry.get("status_label"),
                                       "row": rtext[:260]})
                    for seed_key, expect_text in (
                            ("personality_stopped", "Отменено"),
                            ("personality_replaced_old", "Заменена новой услугой"),
                            ("personality_expired", "Выполнено")):
                        oid = seeded.get(seed_key, "")
                        row_text = rows_by_id.get(oid, "")
                        check(f"{label}.orders_{seed_key}_label",
                              expect_text in row_text, row_text or f"id {oid} missing")
                    check_layout(label + ".orders", page,
                                 ("button", "[data-shop-tab]", "[data-shop-order]", ".shop-state"))
                    if width in (1440, 390) and surface_name == "web":
                        shot(page, f"{label.replace('/','_')}-orders")
                    CAPTURED[f"{label}.orders"] = {
                        "rows": order_rows,
                        "api": [{k: o.get(k) for k in (
                            "product_key", "detail", "display_status", "status_label",
                            "active", "active_state", "scope")} for o in orders]}
                    check(f"{label}.no_page_errors", not p_errors, p_errors[:3])
                    record_errors(label, p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                finally:
                    ctx.close()

            # Empty states (other user)
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=OTHER_INIT, chat_id=CHAT_A, width=390, height=844)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                wait_shop(page)
                page.locator('[data-shop-tab="orders"]').click()
                page.wait_for_selector("[data-shop-orders-empty]", timeout=8000)
                check("shop.empty.orders_message",
                      "Покупок пока нет" in page.locator("[data-shop-orders-empty]").inner_text(),
                      page.locator("[data-shop-orders-empty]").inner_text())
                page.locator('[data-shop-tab="active"]').click()
                page.wait_for_selector("[data-shop-active-empty]", timeout=8000)
                check("shop.empty.active_message",
                      "Активных действий пока нет"
                      in page.locator("[data-shop-active-empty]").inner_text(),
                      page.locator("[data-shop-active-empty]").inner_text())
                shot(page, "shop-empty-states-390x844")
                check("shop.empty.no_page_errors", not p_errors, p_errors[:3])
                record_errors("shop.empty", p_errors, c_errors,
                              allowable=("Failed to load resource",))
            finally:
                ctx.close()

            # Loading/error states
            stand_control({"delay_ms": 1300})
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=BUYER_INIT, chat_id=CHAT_A, width=390, height=844)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(250)
                check("shop.loading.state_visible",
                      page.locator("[data-shop-loading]").count() > 0,
                      page.locator("body").inner_text()[:300])
                wait_shop(page, timeout=20000)
                check("shop.loading.resolves_products",
                      page.locator("[data-shop-product]").count() == 6,
                      page.locator("[data-shop-product]").count())
                shot(page, "shop-loading-resolved-390x844")
                stand_control({"delay_ms": 0})
                stand_control({"fail_orders": True})
                page.locator('[data-shop-tab="orders"]').click()
                page.wait_for_selector("[data-shop-orders-error]", timeout=10000)
                err_text = page.locator("[data-shop-orders]").inner_text()
                check("shop.error.orders_human",
                      "Не удалось" in err_text or "Повторите" in err_text, err_text)
                shot(page, "shop-error-orders-390x844")
                stand_control({"fail_orders": False, "fail_catalog": True})
                page.reload(wait_until="load")
                page.wait_for_selector("[data-shop-error]", timeout=15000)
                err_cat = page.locator("[data-shop-error]").inner_text()
                check("shop.error.catalog_human",
                      "временно" in err_cat.lower()
                      or "Повторите" in err_cat
                      or "повторите" in err_cat.lower()
                      or "Не удалось" in err_cat, err_cat)
                stand_control({"fail_catalog": False})
                page.reload(wait_until="load")
                wait_shop(page)
                check("shop.error.recovery",
                      page.locator("[data-shop-product]").count() == 6,
                      page.locator("[data-shop-product]").count())
                check("shop.loading_error.no_page_errors", not p_errors, p_errors[:3])
                record_errors("shop.loading_error", p_errors, c_errors,
                              allowable=("Failed to load resource",))
            finally:
                stand_control({"delay_ms": 0, "fail_orders": False, "fail_catalog": False})
                ctx.close()

            # Stale moderation preview
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=BUYER_INIT, chat_id=CHAT_A, width=1280, height=900)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                wait_shop(page)
                page.locator('[data-shop-product="moderation"]').click()
                modal_capture(page)
                page.locator("[data-shop-moderation-text]").fill("Замутить Лёху на час")
                page.locator("[data-shop-confirm]").click()
                page.wait_for_selector("[data-shop-intake-preview]", timeout=10000)
                d1 = modal_capture(page)
                check("shop.stale.preview_shown",
                      "Замутить" in d1["intake_preview"]
                      or "мут" in d1["intake_preview"].lower(), d1["intake_preview"])
                before_orders = len(stand_state()["orders"])
                stand_config({"set": {"shop.moderation.actions.mute.free_upto_seconds": 1800}})
                page.locator("[data-shop-confirm]").click()
                page.wait_for_timeout(1200)
                d2 = modal_capture(page)
                after_orders = len(stand_state()["orders"])
                check("shop.stale.no_order_created", before_orders == after_orders,
                      [before_orders, after_orders])
                check("shop.stale.refreshed_or_notice",
                      d2["intake_preview"] != d1["intake_preview"]
                      or "измен" in d2["whole"].lower()
                      or "обнов" in d2["whole"].lower()
                      or "Стоимость" in d2["intake_preview"],
                      {"preview": d2["intake_preview"], "whole": d2["whole"][:500]})
                shot(page, "shop-stale-moderation-1280x900")
                close_shop_modal(page)
                stand_config({"set": {
                    "shop.moderation.actions.mute.pricing_mode": "free_upto",
                    "shop.moderation.actions.mute.free_upto_seconds": 86400}})
                check("shop.stale.no_page_errors", not p_errors, p_errors[:3])
                record_errors("shop.stale", p_errors, c_errors,
                              allowable=("Failed to load resource",))
            finally:
                ctx.close()

            # Participant independence
            ctx_b, page_b, pe_b, ce_b = open_ctx(
                browser, init=BUYER_INIT, chat_id=CHAT_A, width=1280, height=900)
            ctx_o, page_o, pe_o, ce_o = open_ctx(
                browser, init=OTHER_INIT, chat_id=CHAT_A, width=390, height=844)
            try:
                page_b.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                wait_shop(page_b)
                page_b.locator('[data-shop-product="personality"]').click()
                modal_capture(page_b)
                page_b.locator("[data-shop-personality-text]").fill("Мой личный черновик")
                page_b.wait_for_timeout(250)
                before_b_modal = modal_capture(page_b)
                before_state = stand_state()
                before_orders_b = [o["order_id"] for o in before_state["orders"]]
                page_o.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                wait_shop(page_o)
                page_o.locator('[data-shop-tab="active"]').click()
                page_o.wait_for_timeout(400)
                after_b_modal = modal_capture(page_b)
                after_state = stand_state()
                check("shop.participant.buyer_draft_preserved",
                      before_b_modal["personality_value"] == "Мой личный черновик"
                      and after_b_modal["personality_value"] == "Мой личный черновик"
                      and after_b_modal["open"] is True,
                      {"before": before_b_modal["personality_value"],
                       "after": after_b_modal["personality_value"]})
                check("shop.participant.other_empty_active",
                      page_o.locator("[data-shop-active-empty]").count() == 1,
                      page_o.locator("body").inner_text()[:300])
                check("shop.participant.no_orders_created",
                      sorted(o["order_id"] for o in after_state["orders"])
                      == sorted(before_orders_b),
                      {"before": len(before_orders_b),
                       "after": len(after_state["orders"])})
                foreign_st, foreign_body = api_call(
                    "POST", f"/api/shop/orders/{active_orders[0]['order_id']}/cancel",
                    init=OTHER_INIT, chat_id=CHAT_A, body={})
                check("shop.participant.foreign_cancel_404", foreign_st == 404,
                      {"status": foreign_st, "body": foreign_body})
                check("shop.participant.buyer_no_page_errors", not pe_b, pe_b[:3])
                check("shop.participant.other_no_page_errors", not pe_o, pe_o[:3])
                record_errors("shop.participant.buyer", pe_b, ce_b,
                              allowable=("Failed to load resource",))
                record_errors("shop.participant.other", pe_o, ce_o,
                              allowable=("Failed to load resource",))
                close_shop_modal(page_b)
            finally:
                ctx_b.close(); ctx_o.close()

            # Cancel/stop controls
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=BUYER_INIT, chat_id=CHAT_A, width=1280, height=900)
            try:
                dialog_messages = []
                accept = {"value": True}
                def _on_dialog(d):
                    dialog_messages.append({"type": d.type, "message": d.message})
                    d.accept() if accept["value"] else d.dismiss()
                page.on("dialog", _on_dialog)
                page.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                wait_shop(page)
                page.locator('[data-shop-tab="active"]').click()
                page.wait_for_selector("[data-shop-active]", timeout=8000)
                page.wait_for_timeout(350)
                pre = stand_state()
                p_a_id = seeded.get("personality_chat_a", "")
                p_b_id = seeded.get("personality_chat_b", "")
                task_id = seeded.get("task_active", "")
                avatar_id = seeded.get("avatar_active", "")
                pre_calls = len(pre.get("effect_cancel_calls") or [])
                accept["value"] = False
                page.locator(f'[data-shop-active-order="{p_a_id}"] [data-shop-order-cancel]').click()
                page.wait_for_timeout(350)
                after_dismiss = stand_state()
                check("shop.cancel.confirm_mentions_obligation",
                      any("Остановить" in d["message"]
                          and "Доисторический человек" in d["message"]
                          for d in dialog_messages), dialog_messages)
                check("shop.cancel.dismiss_no_change",
                      len(after_dismiss.get("effect_cancel_calls") or []) == pre_calls
                      and after_dismiss["live_effects"].get(p_a_id) is True
                      and page.locator(f'[data-shop-active-order="{p_a_id}"]').count() == 1,
                      {"calls": after_dismiss.get("effect_cancel_calls")})
                accept["value"] = True
                stand_control({"fail_cancel": True})
                page.locator(f'[data-shop-active-order="{task_id}"] [data-shop-order-cancel]').click()
                page.wait_for_selector("[data-shop-notice]", timeout=5000)
                page.wait_for_timeout(250)
                err_notice = page.locator("[data-shop-notice]").inner_text()
                after_error = stand_state()
                check("shop.cancel.error_notice_human",
                      "Не удалось" in err_notice or "Попробуйте" in err_notice,
                      err_notice)
                check("shop.cancel.error_preserves_obligation",
                      len(after_error.get("effect_cancel_calls") or []) == pre_calls
                      and after_error["live_effects"].get(task_id) is True
                      and page.locator(f'[data-shop-active-order="{task_id}"]').count() == 1,
                      {"notice": err_notice,
                       "calls": after_error.get("effect_cancel_calls")})
                shot(page, "shop-cancel-error-1280x900")
                stand_control({"fail_cancel": False, "delay_cancel_ms": 1000})
                page.locator(f'[data-shop-active-order="{p_a_id}"] [data-shop-order-cancel]').click()
                page.wait_for_timeout(180)
                busy = page.evaluate("""(id) => {
                  const row = document.querySelector('[data-shop-active-order="' + id + '"]');
                  const b = row ? row.querySelector('[data-shop-order-cancel]') : null;
                  return b ? {text: b.innerText.trim(), disabled: !!b.disabled} : null;
                }""", p_a_id)
                check("shop.cancel.busy_state_visible",
                      busy and busy["text"] == "Останавливаю…"
                      and busy["disabled"] is True, busy)
                page.wait_for_selector(f'[data-shop-active-order="{p_a_id}"]',
                                       state="detached", timeout=12000)
                page.wait_for_timeout(700)
                after_stop = stand_state()
                new_calls = (after_stop.get("effect_cancel_calls") or [])[pre_calls:]
                notice_ok = page.locator("[data-shop-notice]").inner_text()
                check("shop.cancel.real_stop_once_bound",
                      len(new_calls) == 1 and new_calls[0].get("order_id") == p_a_id
                      and new_calls[0].get("actor_source") == "shop_web"
                      and after_stop["live_effects"].get(p_a_id) is False,
                      {"new_calls": new_calls,
                       "live": after_stop["live_effects"].get(p_a_id)})
                check("shop.cancel.stop_notice_human",
                      "остановлен" in notice_ok.lower()
                      or "остановлено" in notice_ok.lower(), notice_ok)
                check("shop.cancel.others_preserved",
                      page.locator(f'[data-shop-active-order="{p_a_id}"]').count() == 0
                      and page.locator(f'[data-shop-active-order="{p_b_id}"]').count() == 1
                      and page.locator(f'[data-shop-active-order="{task_id}"]').count() == 1,
                      {"p_b": page.locator(f'[data-shop-active-order="{p_b_id}"]').count(),
                       "task": page.locator(f'[data-shop-active-order="{task_id}"]').count()})
                shot(page, "shop-active-after-cancel-1280x900")
                page.locator('[data-shop-tab="orders"]').click()
                page.wait_for_selector("[data-shop-orders]", timeout=8000)
                page.wait_for_timeout(300)
                stopped_row = page.locator(f'[data-shop-order="{p_a_id}"]').inner_text()
                check("shop.cancel.purchases_shows_cancelled",
                      "Отменено" in stopped_row and "Выполнено" not in stopped_row,
                      stopped_row)
                paid_st, paid_body = api_call(
                    "POST", f"/api/shop/orders/{avatar_id}/cancel",
                    init=BUYER_INIT, chat_id=CHAT_A, body={})
                check("shop.cancel.paid_avatar_refused_409",
                      paid_st == 409
                      and ("Оплаченный" in json.dumps(paid_body, ensure_ascii=False)
                           or "paysupport" in json.dumps(paid_body, ensure_ascii=False)),
                      {"status": paid_st, "body": paid_body})
                final = stand_state()
                check("shop.cancel.negative_no_side_effects",
                      len(final.get("effect_cancel_calls") or []) == pre_calls + 1
                      and final["live_effects"].get(p_b_id) is True,
                      final.get("effect_cancel_calls"))
                check("shop.cancel.no_page_errors", not p_errors, p_errors[:3])
                record_errors("shop.cancel", p_errors, c_errors,
                              allowable=("Failed to load resource",))
            finally:
                stand_control({"delay_cancel_ms": 0, "fail_cancel": False})
                ctx.close()

            # Image generation package purchase
            pre_img = stand_state()
            pre_ids = {o["order_id"] for o in pre_img["orders"]}
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=BUYER_INIT, chat_id=CHAT_A, width=1280, height=900)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                wait_shop(page)
                page.locator('[data-shop-product="image_generation"]').click()
                pack = modal_capture(page)
                check("shop.image_pack.no_prompt_field",
                      page.locator("[data-shop-target-prompt]").count() == 0
                      and "Что нарисовать" not in pack["whole"], pack["whole"][:500])
                check("shop.image_pack.cta_enabled_pack_terms",
                      pack["cta_disabled"] is False and "5" in pack["cta"]
                      and "40" in pack["cta"], pack["cta"])
                shot(page, "shop-image-pack-modal-1280x900")
                page.locator("[data-shop-confirm]").click()
                page.wait_for_timeout(1400)
                post_img = stand_state()
                new_orders = [o for o in post_img["orders"] if o["order_id"] not in pre_ids]
                check("shop.image_pack.real_order_created_no_prompt",
                      len(new_orders) == 1
                      and new_orders[0]["product_key"] == "image_generation"
                      and new_orders[0]["status"] == "awaiting_payment"
                      and not (new_orders[0].get("quote_terms") or {}).get("target")
                      and (new_orders[0].get("quote_terms") or {}).get("pack_size") == 5
                      and "resume_prompt" not in json.dumps(
                          new_orders[0].get("quote_terms") or {}),
                      new_orders)
                check("shop.image_pack.invoice_created",
                      post_img["invoices_count"] == pre_img["invoices_count"] + 1,
                      [pre_img["invoices_count"], post_img["invoices_count"]])
                body_after = page.locator("body").inner_text()
                check("shop.image_pack.ui_feedback",
                      "Ожидаю оплату" in body_after or "Покупки" in body_after,
                      body_after[:500])
                check("shop.image_pack.no_page_errors", not p_errors, p_errors[:3])
                record_errors("shop.image_pack", p_errors, c_errors,
                              allowable=("Failed to load resource",))
                CAPTURED["shop_image_pack"] = {
                    "modal_cta": pack["cta"], "new_order": new_orders}
            finally:
                ctx.close()

            # ═══════════════ PROMPT LIBRARY / ADMIN ═══════════════════
            prompt_chat_titles = {CHAT_P1: "Учебный чат 1", CHAT_P2: "Учебный чат 2",
                                  CHAT_P3: "Учебный чат 3", CHAT_P4: "Учебный чат 4"}
            prompt_rows = list(zip(((1440, 900), (1280, 900), (390, 844), (320, 640)),
                                   (CHAT_P1, CHAT_P2, CHAT_P3, CHAT_P4)))
            for (width, height), pchat in prompt_rows:
                vp = f"{width}x{height}"
                label = f"prompt.{vp}"
                ensure_prompt_inherited(pchat)
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=OWNER_INIT, chat_id=pchat,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/", wait_until="load", timeout=60000)
                    wait_app(page)
                    open_prompt(page, KEY)
                    prompt_wait_state(page, "Наследуется глобальная версия")
                    m0 = page.evaluate(JS_PROMPT)
                    check(f"{label}.inherited_initial",
                          m0["state"] == "Наследуется глобальная версия"
                          and m0["text"] == GLOBAL_TEXT
                          and hashlib.sha256((m0["text"] or "").encode()).hexdigest() == GLOBAL_SHA
                          and m0["inherit"] is None,
                          {"state": m0["state"], "len": m0["textLen"],
                           "sha": hashlib.sha256((m0["text"] or "").encode()).hexdigest()[:16]})
                    check(f"{label}.version_card_scope",
                          "чат" in (m0["scope"] or "").lower()
                          or "Рабочая группа" in (m0["scope"] or ""),
                          m0["scope"])
                    check_layout(label + ".inherited", page,
                                 ("button", "[data-pv-state]", "[data-pv-scope]",
                                  "[data-prompt-editor] textarea", "input"))
                    if width in (1440, 390):
                        shot(page, f"{label}-prompt-inherited")
                    page.evaluate("""(txt) => { const ta = document.querySelector(
                        '[data-prompt-editor] textarea'); ta.value = txt;
                        ta.dispatchEvent(new Event('input', {bubbles: true})); }""",
                        LOCAL_PROMPT)
                    page.wait_for_timeout(250)
                    md = page.evaluate(JS_PROMPT)
                    check(f"{label}.draft_dirty",
                          md["dirty"] and not md["save"]["disabled"],
                          {"dirty": md["dirty"], "save": md["save"]})
                    page.click("[data-pv-save]")
                    prompt_wait_state(page, "Действует собственная версия чата", timeout=12000)
                    page.wait_for_timeout(700)
                    m1 = page.evaluate(JS_PROMPT)
                    v1 = api_call("GET", f"/api/prompts/{KEY}/versions", chat_id=pchat)[1]
                    own_rev = v1.get("effective_revision_id")
                    check(f"{label}.own_save_immediate_status",
                          m1["state"] == "Действует собственная версия чата",
                          m1["state"])
                    check(f"{label}.own_save_immediate_inherit_button",
                          bool(m1["inherit"])
                          and "Наследовать глобальную версию" in m1["inherit"]["text"]
                          and not m1["inherit"]["disabled"], m1["inherit"])
                    check(f"{label}.own_save_immediate_text_dirty_source",
                          m1["text"] == LOCAL_PROMPT and not m1["dirty"]
                          and "Локальное переопределение" in m1["sourceText"],
                          {"len": m1["textLen"], "dirty": m1["dirty"],
                           "source": m1["sourceText"][:160]})
                    check(f"{label}.own_save_server_oracle",
                          v1.get("effective_origin") == "chat_override"
                          and v1.get("effective_status") == "matched"
                          and bool(own_rev)
                          and config_item(pchat, KEY).get("value") == LOCAL_PROMPT,
                          {"origin": v1.get("effective_origin"),
                           "status": v1.get("effective_status"), "rev": own_rev})
                    check_layout(label + ".own_save", page,
                                 ("button", "[data-pv-state]", "[data-pv-scope]",
                                  "[data-prompt-editor] textarea", "input"))
                    if width in (1440, 390):
                        shot(page, f"{label}-prompt-own-save")
                    open_history(page)
                    h1 = page.evaluate(JS_HISTORY)
                    check(f"{label}.history_active_chat_label",
                          "локальная версия чата" in (h1.get("active") or ""), h1)
                    check(f"{label}.history_lists_own_revision",
                          own_rev in (h1.get("rows") or []), h1)
                    if own_rev in (h1.get("rows") or []):
                        page.click(f'[data-prompt-history-revision="{own_rev}"]')
                        page.wait_for_selector("[data-pv-detail]", timeout=15000)
                        page.wait_for_function(
                            "() => !!document.querySelector('[data-pv-view-body]')",
                            timeout=15000)
                        page.wait_for_timeout(250)
                        hd = page.evaluate(JS_HISTORY)
                        check(f"{label}.history_detail_own_bytes",
                              hd.get("detailBody") == LOCAL_PROMPT,
                              "len=%s" % len(hd.get("detailBody") or ""))
                        if width in (1440, 390):
                            shot(page, f"{label}-prompt-history-detail")
                    close_history(page)
                    page.on("dialog", lambda d: d.accept())
                    page.click("[data-pv-inherit-global]")
                    prompt_wait_state(page, "Наследуется глобальная версия",
                                      timeout=12000)
                    page.wait_for_timeout(700)
                    m2 = page.evaluate(JS_PROMPT)
                    v2 = api_call("GET", f"/api/prompts/{KEY}/versions", chat_id=pchat)[1]
                    check(f"{label}.inherit_ui_global",
                          m2["state"] == "Наследуется глобальная версия"
                          and m2["inherit"] is None
                          and m2["text"] == GLOBAL_TEXT
                          and hashlib.sha256((m2["text"] or "").encode()).hexdigest() == GLOBAL_SHA
                          and "наследуется из глобальной" in m2["sourceText"].lower(),
                          {"state": m2["state"], "len": m2["textLen"],
                           "source": m2["sourceText"][:160]})
                    check(f"{label}.inherit_global_api",
                          v2.get("effective_origin") == "global"
                          and v2.get("effective_status") == "matched"
                          and config_item(pchat, KEY).get("chat_source") != "chat",
                          {"origin": v2.get("effective_origin"),
                           "status": v2.get("effective_status")})
                    check(f"{label}.inherit_keeps_history_and_global",
                          own_rev in {r.get("revision_id")
                                      for r in (v2.get("revisions") or [])}
                          and any(e.get("kind") == "chat_inherit_reset"
                                  for e in (v2.get("activations") or []))
                          and config_item(pchat, KEY).get("global_value") == GLOBAL_TEXT,
                          {"revisions": len(v2.get("revisions") or []),
                           "events": [e.get("kind")
                                      for e in (v2.get("activations") or [])]})
                    open_history(page)
                    h2 = page.evaluate(JS_HISTORY)
                    evtxt = show_history_events(page)
                    check(f"{label}.history_inherit_entry_visible",
                          "переход к наследованию" in evtxt
                          and own_rev in (h2.get("rows") or []),
                          {"events": evtxt[:300], "rows": h2.get("rows")})
                    if width in (1440, 390):
                        shot(page, f"{label}-prompt-inherit-history")
                    if own_rev in (h2.get("rows") or []):
                        page.click(f'[data-prompt-history-revision="{own_rev}"]')
                        page.wait_for_selector("[data-pv-detail]", timeout=15000)
                        page.wait_for_function(
                            "() => !!document.querySelector('[data-pv-view-body]')",
                            timeout=15000)
                        page.wait_for_timeout(250)
                        page.click("[data-pv-row-activate]")
                        prompt_wait_state(page, "Действует собственная версия чата",
                                          timeout=12000)
                        page.wait_for_timeout(700)
                        mr = page.evaluate(JS_PROMPT)
                        v3 = {}
                        for _w in range(20):
                            v3 = api_call("GET", f"/api/prompts/{KEY}/versions",
                                          chat_id=pchat)[1]
                            if (v3.get("effective_origin") == "chat_override"
                                    and config_item(pchat, KEY).get("value") == LOCAL_PROMPT):
                                break
                            page.wait_for_timeout(150)
                        ci = config_item(pchat, KEY)
                        check(f"{label}.restore_local_ui_global",
                              mr["state"] == "Действует собственная версия чата"
                              and mr["text"] == LOCAL_PROMPT
                              and bool(mr["inherit"]) and not mr["dirty"],
                              mr["state"])
                        check(f"{label}.restore_local_api_global_untouched",
                              v3.get("effective_origin") == "chat_override"
                              and ci.get("value") == LOCAL_PROMPT
                              and ci.get("global_value") == GLOBAL_TEXT
                              and any(e.get("kind") == "manual_rollback"
                                      and e.get("revision_id") == own_rev
                                      for e in (v3.get("activations") or [])),
                              {"origin": v3.get("effective_origin"),
                               "value_len": len(ci.get("value") or "")})
                        if width in (1440, 390):
                            shot(page, f"{label}-prompt-restored")
                    close_history(page)
                    pick_scope_ui(page, "Весь бот")
                    prompt_wait_state(page, "Действует глобальная версия")
                    mg = page.evaluate(JS_PROMPT)
                    check(f"{label}.global_scope_exact_no_inherit",
                          mg["state"] == "Действует глобальная версия"
                          and mg["text"] == GLOBAL_TEXT
                          and hashlib.sha256((mg["text"] or "").encode()).hexdigest() == GLOBAL_SHA
                          and mg["inherit"] is None
                          and page.locator("[data-pv-inherit-global]").count() == 0
                          and "Наследовать глобальную версию"
                          not in page.locator("body").inner_text(),
                          {"state": mg["state"], "len": mg["textLen"],
                           "inheritCount": page.locator("[data-pv-inherit-global]").count()})
                    check_layout(label + ".global", page,
                                 ("button", "[data-pv-state]", "[data-pv-scope]",
                                  "[data-prompt-editor] textarea", "input"))
                    if width in (1440, 390):
                        shot(page, f"{label}-prompt-global")
                    pick_scope_ui(page, prompt_chat_titles[pchat])
                    prompt_wait_state(page, "Действует собственная версия чата")
                    mback = page.evaluate(JS_PROMPT)
                    check(f"{label}.scope_switch_back_preserves_own",
                          mback["text"] == LOCAL_PROMPT
                          and mback["state"] == "Действует собственная версия чата",
                          {"state": mback["state"], "len": mback["textLen"]})
                    page.reload(wait_until="load")
                    wait_app(page)
                    open_prompt(page, KEY)
                    prompt_wait_state(page, "Действует собственная версия чата")
                    mre = page.evaluate(JS_PROMPT)
                    check(f"{label}.reload_reopen_persists_own",
                          mre["text"] == LOCAL_PROMPT and not mre["dirty"],
                          {"state": mre["state"], "len": mre["textLen"]})
                    check(f"{label}.no_page_errors", not p_errors, p_errors[:3])
                    record_errors(label, p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                    CAPTURED[f"{label}"] = {
                        "own_rev": own_rev, "global_sha": GLOBAL_SHA,
                        "global_len": len(GLOBAL_TEXT), "final_state": mre["state"]}
                finally:
                    ctx.close()

            # Prompt 409 conflicts: save conflict banner + inherit inline alert
            for (width, height), pchat in (((1440, 900), CHAT_P5),
                                           ((390, 844), CHAT_P6)):
                label = f"prompt409.{width}x{height}"
                ensure_prompt_inherited(pchat)
                config_chat(pchat, KEY, LOCAL_PROMPT)
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=OWNER_INIT, chat_id=pchat,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/", wait_until="load", timeout=60000)
                    wait_app(page)
                    open_prompt(page, KEY)
                    prompt_wait_state(page, "Действует собственная версия чата")
                    page.evaluate("""() => { const ta = document.querySelector(
                        '[data-prompt-editor] textarea');
                      ta.value = ta.value + '\\nМОЙ ЧЕРНОВИК';
                      ta.dispatchEvent(new Event('input', {bubbles: true})); }""")
                    page.wait_for_timeout(300)
                    md = page.evaluate(JS_PROMPT)
                    check(f"{label}.draft_ready",
                          md["dirty"] and "МОЙ ЧЕРНОВИК" in (md["text"] or ""),
                          md["dirty"])
                    st_ext = config_chat(pchat, KEY, EXTERNAL_PROMPT)[0]
                    check(f"{label}.external_edit_applied", st_ext == 200, st_ext)
                    page.click("[data-pv-save]")
                    page.wait_for_timeout(900)
                    m = page.evaluate(JS_PROMPT)
                    conflict_banner = (page.locator("[data-prompt-conflict]").inner_text()
                                       if page.locator("[data-prompt-conflict]").count() else "")
                    save_notice = m.get("notice") or ""
                    check(f"{label}.save_conflict_feedback",
                          ("изменилась" in conflict_banner.lower()
                           or "изменилась" in save_notice.lower()
                           or "Конфликт" in save_notice),
                          {"banner": conflict_banner, "notice": save_notice})
                    check(f"{label}.save_conflict_draft_preserved",
                          "МОЙ ЧЕРНОВИК" in (m["text"] or "")
                          and m["dirty"] is True
                          and m["state"] == "Действует собственная версия чата"
                          and not m["panelOpen"],
                          {"state": m["state"], "dirty": m["dirty"],
                           "panelOpen": m["panelOpen"]})
                    item_after = config_item(pchat, KEY)
                    check(f"{label}.server_external_edit_not_overwritten",
                          item_after.get("value") == EXTERNAL_PROMPT,
                          {"value_tail": (item_after.get("value") or "")[:80]})
                    shot(page, f"{label}-prompt-save-conflict")
                    if (page.locator("[data-pv-discard]").count()
                            and not page.locator("[data-pv-discard]").is_disabled()):
                        page.locator("[data-pv-discard]").click()
                        page.wait_for_timeout(400)
                    else:
                        page.evaluate("() => window.__adminbotVm.discardPromptDraft()")
                        page.wait_for_timeout(300)
                    m3 = page.evaluate(JS_PROMPT)
                    check(f"{label}.discard_restores_external",
                          m3["text"] == EXTERNAL_PROMPT and not m3["dirty"],
                          {"len": m3["textLen"], "dirty": m3["dirty"]})
                    # Inherit-conflict inline alert path (F-2)
                    page.evaluate("""() => { const ta = document.querySelector(
                        '[data-prompt-editor] textarea');
                      ta.value = ta.value + '\\nЧЕРНОВИК 2';
                      ta.dispatchEvent(new Event('input', {bubbles: true})); }""")
                    page.wait_for_timeout(300)
                    st_ext2 = config_chat(pchat, KEY, EXTERNAL_PROMPT + " 2")[0]
                    check(f"{label}.external_edit2_applied", st_ext2 == 200, st_ext2)
                    page.on("dialog", lambda d: d.accept())
                    page.click("[data-pv-inherit-global]")
                    try:
                        page.wait_for_selector("[data-pv-inline-result]", timeout=8000)
                    except Exception:
                        pass
                    page.wait_for_timeout(600)
                    mi = page.evaluate(JS_PROMPT)
                    check(f"{label}.inherit_inline_alert_role",
                          mi["inline"] is not None and mi["inline"]["visible"]
                          and mi["inline"]["role"] == "alert"
                          and mi["inline"]["live"] == "assertive"
                          and ("Конфликт" in mi["inline"]["text"]
                               or "другом окне" in mi["inline"]["text"])
                          and not mi["inline"]["clipped"]
                          and mi["inline"]["insideX"], mi["inline"])
                    check(f"{label}.inherit_conflict_keeps_draft_state",
                          "ЧЕРНОВИК 2" in (mi["text"] or "")
                          and mi["dirty"] is True
                          and mi["state"] == "Действует собственная версия чата",
                          {"state": mi["state"], "dirty": mi["dirty"]})
                    item2 = config_item(pchat, KEY)
                    check(f"{label}.inherit_conflict_server_not_deleted",
                          item2.get("value") == EXTERNAL_PROMPT + " 2"
                          and item2.get("chat_source") == "chat",
                          {"tail": (item2.get("value") or "")[-20:]})
                    shot(page, f"{label}-prompt-inherit-409-inline")
                    if mi["inline"] and mi["inline"]["dismiss"]:
                        check(f"{label}.dismiss_accessible",
                              mi["inline"]["dismiss"]["ariaLabel"] == "Скрыть сообщение",
                              mi["inline"]["dismiss"])
                        page.locator("[data-pv-inline-result-dismiss]").first.click()
                        page.wait_for_timeout(250)
                        mi2 = page.evaluate(JS_PROMPT)
                        check(f"{label}.dismiss_hides_keeps_draft",
                              mi2["inline"] is None
                              and "ЧЕРНОВИК 2" in (mi2["text"] or ""),
                              {"inline": mi2["inline"], "dirty": mi2["dirty"]})
                        page.locator("[data-pv-discard]").click()
                        page.wait_for_timeout(350)
                        mi3 = page.evaluate(JS_PROMPT)
                        check(f"{label}.discard_after_inherit_conflict",
                              mi3["text"] == EXTERNAL_PROMPT + " 2"
                              and not mi3["dirty"],
                              {"len": mi3["textLen"], "dirty": mi3["dirty"]})
                    check(f"{label}.no_page_errors", not p_errors, p_errors[:3])
                    record_errors(label, p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                    CAPTURED[label] = {
                        "inline": mi["inline"],
                        "alertText": mi["inline"]["text"] if mi["inline"] else None}
                finally:
                    ensure_prompt_inherited(pchat)
                    ctx.close()

            # ═══════════════ SETTINGS / PERMsoc ═══════════════════════
            for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 640)):
                vp = f"{width}x{height}"
                label = f"permsoc.{vp}"
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=OWNER_INIT, chat_id=CHAT_A,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/permsoc", wait_until="load", timeout=60000)
                    wait_app(page)
                    page.wait_for_selector("[data-config-search] input", timeout=15000)
                    page.wait_for_timeout(900)
                    expand_permsoc_details(page)
                    before = page.evaluate(JS_PERMSOC)
                    catch = before.get("catchall") or {}
                    check(f"{label}.catchall_visible_without_search",
                          before.get("titlePresent") is True
                          and catch.get("present") is True
                          and catch.get("cardHasDescription") is True,
                          {"title": before.get("titlePresent"), "catch": catch})
                    check(f"{label}.catchall_no_raw_key_primary",
                          catch.get("titleContainsRawKey") is False
                          and catch.get("titleText") == "Славик: ответ «пошёл нахуй»",
                          catch.get("cardText"))
                    check(f"{label}.no_overflow_clipping",
                          before.get("docOverflow", 99) <= 2
                          and catch.get("cardOverflow", 99) <= 1
                          and catch.get("titleOverflow", 99) <= 1
                          and catch.get("allInViewport") is True
                          and catch.get("right", 99999) <= width + 1,
                          {k: catch.get(k) for k in (
                              "left", "right", "width", "cardOverflow",
                              "titleOverflow", "allInViewport")})
                    search_input = page.locator("[data-config-search] input")
                    search_input.fill("пошёл")
                    page.wait_for_timeout(700)
                    expand_permsoc_details(page)
                    after = page.evaluate(JS_PERMSOC)
                    check(f"{label}.search_finds_catchall",
                          after.get("titlePresent") is True
                          and (after.get("catchall") or {}).get("present") is True
                          and (after.get("catchall") or {}).get("groupId") == "slavik",
                          after.get("catchall"))
                    if width in (1440, 390):
                        shot(page, f"{label}-permsoc-search")
                    search_input.fill("нет-совпадений-zzz")
                    page.wait_for_timeout(700)
                    empty = page.evaluate(JS_PERMSOC)
                    check(f"{label}.empty_search_accessible",
                          empty.get("empty", {}).get("present") is True
                          and empty.get("empty", {}).get("role") == "status"
                          and empty.get("empty", {}).get("ariaLive") == "polite"
                          and "Ничего не найдено" in empty.get("empty", {}).get("text", "")
                          and "нет-совпадений-zzz" in empty.get("empty", {}).get("text", ""),
                          empty.get("empty"))
                    check(f"{label}.empty_search_hides_shells",
                          len(empty.get("groups") or []) == 0
                          and empty.get("titlePresent") is False
                          and empty.get("docOverflow", 99) <= 2,
                          {"groups": empty.get("groups"),
                           "overflow": empty.get("docOverflow")})
                    shot(page, f"{label}-permsoc-empty-search")
                    search_input.fill("")
                    page.wait_for_timeout(500)
                    check(f"{label}.no_page_errors", not p_errors, p_errors[:3])
                    record_errors(label, p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                    CAPTURED[label] = {"before": before, "after": after,
                                       "empty": empty}
                finally:
                    ctx.close()

            # ═══════════════ ADMIN TASK SCOPE EDITOR ══════════════════
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=OWNER_INIT, chat_id=None, width=1280, height=900,
                global_scope=True)
            try:
                open_task_scope(page)
                sc = page.evaluate(JS_SCOPE)
                check("task_scope.global.loaded",
                      sc["present"] is True and not sc["loading"]
                      and sc["error"] == ""
                      and sc["sectionTitle"] == "Доступные возможности",
                      {"error": sc["error"], "title": sc["sectionTitle"]})
                check("task_scope.global.label_no_reset",
                      "Общая настройка" in sc["scopeText"]
                      and sc["hasReset"] is False, sc["scopeText"])
                check("task_scope.global.tabs",
                      {t["id"] for t in sc["tabs"]} == {"tools", "params", "modules"},
                      sc["tabs"])
                check("task_scope.global.tools_loaded",
                      sc["toolCount"] >= 20 and sc["toolGroups"] >= 3,
                      {"tools": sc["toolCount"], "groups": sc["toolGroups"]})
                check("task_scope.global.gates_default",
                      sc["gates"]["read"]["value"] == ""
                      and sc["gates"]["write"]["value"] == ""
                      and [o["value"] for o in sc["gates"]["read"]["options"]]
                      == ["", "allow", "deny"], sc["gates"])
                check("task_scope.global.no_clipped_overflow",
                      sc["docOverflow"] <= 2 and sc["panelOverflow"] <= 1
                      and sc["scopeOverflow"] <= 1
                      and not sc["clippedButtons"] and not sc["clippedSelects"],
                      {"doc": sc["docOverflow"], "panel": sc["panelOverflow"],
                       "buttons": sc["clippedButtons"][:3],
                       "selects": sc["clippedSelects"][:3]})
                check("task_scope.global.no_internal_tokens",
                      INTERNAL_RE.search(sc["text"]) is None,
                      INTERNAL_RE.search(sc["text"]).group(0)
                      if INTERNAL_RE.search(sc["text"]) else None)
                shot(page, "task-scope-global-tools-1280x900")
                page.locator('[data-shop-task-scope-tab="params"]').click()
                page.wait_for_timeout(300)
                sp = page.evaluate(JS_SCOPE)
                check("task_scope.global.param_groups_loaded",
                      sp["paramGroups"] >= 100, sp["paramGroups"])
                page.locator('[data-shop-task-scope-search]').fill("llm_api_key")
                page.wait_for_timeout(350)
                crit = page.evaluate(JS_SCOPE)["criticalParam"]
                check("task_scope.global.critical_param_locked",
                      crit is not None and crit["readDisabled"] is True
                      and crit["writeDisabled"] is True
                      and "Недоступно в поручениях." in (crit["text"] or "")
                      and "Недоступно в поручениях." in (crit["notes"] or []),
                      crit)
                check("task_scope.global.critical_key_hidden",
                      crit is not None and crit["keyInText"] is False
                      and "keys.llm_api_key" not in (crit["text"] or ""), crit)
                shot(page, "task-scope-global-critical-1280x900")
                page.locator('[data-shop-task-scope-search]').fill("zzzz_no_such_scope_item")
                page.wait_for_timeout(350)
                empty_sc = page.evaluate(JS_SCOPE)
                check("task_scope.global.empty_search_accessible",
                      any(e["visible"] and e["role"] == "status"
                          and e["text"] == "Ничего не найдено"
                          for e in empty_sc["emptyStates"])
                      and empty_sc["docOverflow"] <= 2, empty_sc["emptyStates"])
                page.locator('[data-shop-task-scope-search]').fill("")
                page.wait_for_timeout(300)
                page.locator('[data-shop-task-scope-tab="modules"]').click()
                page.wait_for_timeout(300)
                sm = page.evaluate(JS_SCOPE)
                check("task_scope.global.critical_module_locked",
                      sm["criticalModule"] is not None
                      and sm["criticalModule"]["writeDisabled"] is True
                      and sm["criticalModule"]["readDisabled"] is False
                      and "недоступно для изменения"
                      in (sm["criticalModule"]["text"] or ""),
                      sm["criticalModule"])
                page.locator('[data-shop-task-scope-tab="tools"]').click()
                page.wait_for_timeout(250)
                page.locator('[data-shop-task-scope-tool="send_message"] select').select_option("deny")
                page.locator('[data-shop-task-scope-tool-group="external_read"] select').select_option("allow")
                page.locator('[data-shop-task-scope-gate="read"]').select_option("allow")
                page.locator('[data-shop-task-scope-gate="write"]').select_option("allow")
                page.wait_for_timeout(150)
                page.locator('[data-shop-task-scope-tab="params"]').click()
                page.wait_for_timeout(250)
                page.locator('[data-shop-task-scope-search]').fill("flags.summary_enabled")
                page.wait_for_timeout(300)
                page.locator('[data-shop-task-scope-param="flags.summary_enabled"] '
                             'select[data-shop-task-scope-param-read]').select_option("allow")
                page.locator('[data-shop-task-scope-param="flags.summary_enabled"] '
                             'select[data-shop-task-scope-param-write]').select_option("deny")
                page.wait_for_timeout(150)
                page.locator('[data-shop-task-scope-search]').fill("")
                page.wait_for_timeout(250)
                saved = save_editor(page)
                check("task_scope.global.save_notice",
                      saved["notice"] == "Настройки сохранены.", saved)
                state_gl = stand_state()
                policy = (state_gl.get("values") or {}).get(SETTING_KEY) or {}
                check("task_scope.global.policy_saved",
                      (policy.get("tools") or {}).get("send_message") == "deny"
                      and (policy.get("tool_groups") or {}).get("external_read") == "allow"
                      and policy.get("read_access") == "allow"
                      and policy.get("write_access") == "allow"
                      and (policy.get("params_read") or {}).get("flags.summary_enabled") == "allow"
                      and (policy.get("params_write") or {}).get("flags.summary_enabled") == "deny",
                      policy)
                shot(page, "task-scope-global-saved-1280x900")
                open_task_scope(page)
                sr = page.evaluate(JS_SCOPE)
                check("task_scope.global.reload_persisted",
                      sr["sendMessageValue"] == "deny"
                      and sr["gates"]["read"]["value"] == "allow"
                      and sr["gates"]["write"]["value"] == "allow", sr)
                close_editor(page)
                check("task_scope.global.no_page_errors", not p_errors, p_errors[:3])
                record_errors("task_scope.global", p_errors, c_errors,
                              allowable=("Failed to load resource",))
            finally:
                ctx.close()

            # Chat scope inherit -> override -> reload/reopen -> reset
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=OWNER_INIT, chat_id=CHAT_A, width=1280, height=900)
            try:
                open_task_scope(page)
                ci = page.evaluate(JS_SCOPE)
                chat_eff0 = api_call("GET", "/api/shop/admin/task-scope",
                                     chat_id=CHAT_A)[1]
                chat_tools0 = {t["name"]: t for t in
                               (chat_eff0.get("catalog") or {}).get("tools", [])}
                check("task_scope.chat.inherits_global_label",
                      "Наследуется общая настройка" in ci["scopeText"]
                      and ci["hasReset"] is False
                      and chat_tools0.get("send_message", {}).get("effective_state") == "deny"
                      and chat_eff0.get("scope", {}).get("has_chat_override") is False,
                      {"scope": ci["scopeText"], "send": ci["sendMessageValue"],
                       "effective": chat_tools0.get("send_message")})
                page.locator('[data-shop-task-scope-tab="params"]').click()
                page.wait_for_timeout(250)
                cg = page.evaluate(JS_SCOPE)
                check("task_scope.chat.global_only_group_disabled_note",
                      cg["modelsMainGroup"]["writeDisabled"] is True
                      and cg["modelsMainGroup"]["writeValue"] == ""
                      and "В группе только общие настройки бота"
                      in " ".join(cg["modelsMainGroup"]["notes"] or [])
                      and cg["memoryRandomGroup"]["writeDisabled"] is False
                      and "В чате меняются только параметры, доступные для отдельного чата"
                      in " ".join(cg["memoryRandomGroup"]["notes"] or []),
                      {"models": cg["modelsMainGroup"],
                       "memory": cg["memoryRandomGroup"]})
                page.locator('[data-shop-task-scope-search]').fill("models.llm_model_name")
                page.wait_for_timeout(300)
                mgp = page.evaluate(JS_SCOPE)["globalOnlyParam"]
                check("task_scope.chat.global_only_param_locked_note",
                      mgp is not None and mgp["writeDisabled"] is True
                      and "Общая настройка бота: в отдельном чате не меняется."
                      in (mgp["notes"] or []), mgp)
                shot(page, "task-scope-chat-global-only-1280x900")
                page.locator('[data-shop-task-scope-search]').fill("")
                page.wait_for_timeout(250)
                page.locator('[data-shop-task-scope-tab="tools"]').click()
                page.wait_for_timeout(250)
                page.locator('[data-shop-task-scope-tool="send_message"] select').select_option("allow")
                page.locator('[data-shop-task-scope-gate="read"]').select_option("deny")
                page.locator('[data-shop-task-scope-gate="write"]').select_option("allow")
                page.wait_for_timeout(150)
                saved_c = save_editor(page)
                check("task_scope.chat.save_notice",
                      saved_c["notice"] == "Настройки сохранены.", saved_c)
                state_ch = stand_state()
                chat_over = ((state_ch.get("chat_profiles") or {})
                             .get(str(CHAT_A)) or {}).get("overrides") or {}
                check("task_scope.chat.override_stored",
                      (chat_over.get(SETTING_KEY) or {}).get("tools", {})
                      .get("send_message") == "allow"
                      and (chat_over.get(SETTING_KEY) or {}).get("read_access") == "deny",
                      chat_over.get(SETTING_KEY))
                gl_after = api_call("GET", "/api/shop/admin/task-scope")[1]
                check("task_scope.chat.global_unchanged",
                      (gl_after.get("policy", {}).get("global", {}).get("tools", {})
                       or {}).get("send_message") == "deny"
                      and (gl_after.get("policy", {}).get("global", {})
                           or {}).get("read_access") == "allow",
                      gl_after.get("policy", {}).get("global"))
                open_task_scope(page)
                co = page.evaluate(JS_SCOPE)
                check("task_scope.chat.reopen_override",
                      "Настройка этого чата" in co["scopeText"]
                      and co["hasReset"] is True
                      and co["sendMessageValue"] == "allow",
                      {"scope": co["scopeText"], "reset": co["hasReset"],
                       "send": co["sendMessageValue"]})
                shot(page, "task-scope-chat-override-1280x900")
                close_editor(page)
                open_task_scope(page)
                cr = page.evaluate(JS_SCOPE)
                check("task_scope.chat.reload_override_persisted",
                      cr["sendMessageValue"] == "allow"
                      and cr["hasReset"] is True, cr)
                page.locator("[data-shop-task-scope-reset]").click()
                page.wait_for_timeout(200)
                saved_r = save_editor(page)
                check("task_scope.chat.reset_save_notice",
                      saved_r["notice"] == "Настройки сохранены.", saved_r)
                state_r = stand_state()
                over_r = ((state_r.get("chat_profiles") or {})
                          .get(str(CHAT_A)) or {}).get("overrides") or {}
                check("task_scope.chat.reset_removed_override",
                      SETTING_KEY not in over_r, list(over_r.keys()))
                open_task_scope(page)
                crs = page.evaluate(JS_SCOPE)
                chat_eff_r = api_call("GET", "/api/shop/admin/task-scope",
                                      chat_id=CHAT_A)[1]
                chat_tools_r = {t["name"]: t for t in
                                (chat_eff_r.get("catalog") or {}).get("tools", [])}
                check("task_scope.chat.reset_ui_inherited",
                      "Наследуется общая настройка" in crs["scopeText"]
                      and crs["hasReset"] is False
                      and chat_tools_r.get("send_message", {}).get("effective_state") == "deny"
                      and chat_eff_r.get("scope", {}).get("has_chat_override") is False,
                      {"scope": crs["scopeText"], "send": crs["sendMessageValue"],
                       "effective": chat_tools_r.get("send_message")})
                shot(page, "task-scope-chat-reset-inherited-1280x900")
                close_editor(page)
                check("task_scope.chat.no_page_errors", not p_errors, p_errors[:3])
                record_errors("task_scope.chat", p_errors, c_errors,
                              allowable=("Failed to load resource",))
            finally:
                ctx.close()

            # Task scope mobile/narrow layouts
            for width, height in ((390, 844), (320, 640)):
                vp = f"{width}x{height}"
                label = f"task_scope.{vp}"
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=OWNER_INIT, chat_id=None, width=width,
                    height=height, global_scope=True)
                try:
                    open_task_scope(page)
                    sc = page.evaluate(JS_SCOPE)
                    check(f"{label}.loaded_no_overflow",
                          sc["present"] is True and sc["error"] == ""
                          and sc["docOverflow"] <= 2 and sc["panelOverflow"] <= 1
                          and not sc["clippedButtons"] and not sc["clippedSelects"],
                          {"error": sc["error"], "doc": sc["docOverflow"],
                           "panel": sc["panelOverflow"],
                           "buttons": sc["clippedButtons"][:3],
                           "selects": sc["clippedSelects"][:3]})
                    check(f"{label}.tools_present_human",
                          sc["toolCount"] >= 20
                          and INTERNAL_RE.search(sc["text"]) is None,
                          {"tools": sc["toolCount"]})
                    shot(page, f"{label}-task-scope-tools")
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(300)
                    page.locator('[data-shop-task-scope-search]').fill("models.llm_model_name")
                    page.wait_for_timeout(300)
                    mgp = page.evaluate(JS_SCOPE)["globalOnlyParam"]
                    check(f"{label}.global_only_editable_global",
                          mgp is not None and mgp["writeDisabled"] is False
                          and mgp["keyInText"] is False, mgp)
                    page.locator('[data-shop-task-scope-search]').fill("zzzz_empty_mobile")
                    page.wait_for_timeout(300)
                    me = page.evaluate(JS_SCOPE)
                    check(f"{label}.empty_search_params",
                          any(e["visible"] and e["role"] == "status"
                              and e["text"] == "Ничего не найдено"
                              for e in me["emptyStates"])
                          and me["docOverflow"] <= 2, me["emptyStates"])
                    shot(page, f"{label}-task-scope-empty-search")
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(250)
                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(250)
                    sm = page.evaluate(JS_SCOPE)
                    check(f"{label}.critical_module_locked",
                          sm["criticalModule"] is not None
                          and sm["criticalModule"]["writeDisabled"] is True,
                          sm["criticalModule"])
                    check(f"{label}.no_page_errors", not p_errors, p_errors[:3])
                    record_errors(label, p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                finally:
                    ctx.close()

            # scope_invalid actual server state
            stand_config({"set": {SETTING_KEY: {
                "version": 1, "tools": {"send_message": "maybe"}}}})
            try:
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=OWNER_INIT, chat_id=None, width=390,
                    height=844, global_scope=True)
                try:
                    open_task_scope(page)
                    inv = page.evaluate(JS_SCOPE)
                    check("task_scope.invalid.server_error_visible",
                          inv["error"] == ("Сохранённая область поручений повреждена: "
                                           "исполнение поручений остановлено до исправления."),
                          inv["error"])
                    check("task_scope.invalid.no_controls",
                          inv["toolCount"] == 0 and inv["paramGroups"] == 0
                          and inv["moduleCount"] == 0, inv)
                    shot(page, "task-scope-invalid-390x844")
                    record_errors("task_scope.invalid", p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                finally:
                    ctx.close()
            finally:
                stand_config({"delete": [SETTING_KEY]})

            # API 422/403 draft preservation (boundary simulation)
            for label, status_code, detail in (
                    ("422", 422, {"detail": {"code": "task_scope_invalid",
                                             "message": "Некорректная область поручений."}}),
                    ("403", 403, {"detail": "Недостаточно прав для записи этой области."})):
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=OWNER_INIT, chat_id=None, width=1280,
                    height=900, global_scope=True)
                try:
                    open_task_scope(page)
                    def _make_fail(_status=status_code, _detail=detail):
                        def _fail(route):
                            if route.request.method == "POST" and \
                                    "/api/shop/admin/catalog/task" in route.request.url:
                                route.fulfill(
                                    status=int(_status),
                                    content_type="application/json",
                                    body=json.dumps(_detail, ensure_ascii=False))
                            else:
                                route.continue_()
                        return _fail
                    page.route("**/api/shop/**", _make_fail())
                    page.locator('[data-shop-task-scope-tool="send_message"] select').select_option("deny")
                    page.wait_for_timeout(120)
                    page.locator("[data-shop-admin-save]").click()
                    page.wait_for_selector("[data-shop-admin-error]", timeout=15000)
                    page.wait_for_timeout(250)
                    ed = page.evaluate(JS_EDITOR)
                    sc_err = page.evaluate(JS_SCOPE)
                    expected = detail["detail"] if isinstance(detail["detail"], str) \
                        else detail["detail"]["message"]
                    check(f"task_scope.save{label}.safe_message",
                          ed["error"] == expected, ed)
                    check(f"task_scope.save{label}.draft_kept_editor_open",
                          ed["open"] is True
                          and sc_err["sendMessageValue"] == "deny",
                          {"open": ed["open"],
                           "value": sc_err["sendMessageValue"]})
                    check(f"task_scope.save{label}.no_raw_json_tokens",
                          "task_scope_invalid" not in ed["error"]
                          and "{" not in ed["error"]
                          and INTERNAL_RE.search(ed["text"]) is None,
                          ed["text"][:500])
                    check(f"task_scope.save{label}.no_overflow",
                          ed["overflow"] <= 2 and ed["panelOverflow"] <= 1, ed)
                    shot(page, f"task-scope-save-{label}-error-1280x900")
                    page.unroute("**/api/shop/**")
                    close_editor(page)
                    record_errors(f"task_scope.save{label}", p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                finally:
                    ctx.close()

            # member UI/storefront
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=BUYER_INIT, chat_id=CHAT_A, width=390, height=844)
            try:
                page.goto(BASE + "/web/shop", wait_until="load", timeout=60000)
                wait_shop(page)
                check("member.miniapp.storefront",
                      page.locator("[data-shop-product]").count() == 6
                      and page.locator("[data-shop-admin]").count() == 0,
                      {"products": page.locator("[data-shop-product]").count(),
                       "admin": page.locator("[data-shop-admin]").count()})
                shot(page, "member-miniapp-storefront-390x844")
                record_errors("member.miniapp", p_errors, c_errors,
                              allowable=("Failed to load resource",))
            finally:
                ctx.close()

            # ═══════════════ SYSTEM / DREAM / DIAGNOSTICS ══════════════
            now = int(time.time())
            st_mem, mem_fix = api_call("POST", "/__stand__/memory_fixture", body={
                "log": [
                    {"chat_id": CHAT_A, "run_at": now - 600, "kind": "skipped",
                     "status": "gate_disabled"},
                    {"chat_id": CHAT_A, "run_at": now - 900, "kind": "skipped",
                     "status": "gate_override"},
                    {"chat_id": CHAT_A, "run_at": now - 1200, "kind": "run",
                     "status": "ok"},
                    {"chat_id": CHAT_A, "run_at": now - 300, "kind": "deep_skip",
                     "status": "budget_skip", "cluster_id": 77,
                     "source_ids": [1, 2]},
                    {"chat_id": CHAT_A, "run_at": now - 1500, "kind": "skipped",
                     "status": "budget_skip", "cluster_id": None},
                ]})
            check("dream.fixture_seeded",
                  st_mem == 200 and mem_fix.get("ok") is True, mem_fix)
            ds_st, ds = api_call("GET", "/api/memory/deep-sleep", chat_id=CHAT_A)
            check("dream.api_deep_sleep_ok", ds_st == 200, ds)
            check("dream.api_last_attempt_budget_skip",
                  ds.get("last_attempt_result") == "budget_skip",
                  {k: ds.get(k) for k in ("last_attempt_result",
                                          "paradigms_reason", "paradigms_status",
                                          "log")})
            for width, height in ((1440, 900), (1280, 900), (390, 844), (320, 640)):
                vp = f"{width}x{height}"
                label = f"dream.{vp}"
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=OWNER_INIT, chat_id=CHAT_A,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/", wait_until="load", timeout=60000)
                    wait_app(page)
                    page.wait_for_selector("[data-status-sleep]", timeout=15000)
                    page.wait_for_function("""() => {
                        const p=document.querySelector('[data-status-sleep]');
                        return p && p.innerText.includes('Сон / Глубокий сон')
                          && !p.innerText.includes('Нет данных о сне');
                    }""", timeout=15000)
                    page.wait_for_timeout(500)
                    stat_text = page.locator("[data-status-sleep]").inner_text()
                    check(f"{label}.status_sleep_panel_visible",
                          "Обычный сон" in stat_text and "Глубокий сон" in stat_text,
                          stat_text[:400])
                    check(f"{label}.status_sleep_budget_label_human",
                          "пропущено по бюджету" in stat_text
                          and "budget_skip" not in stat_text, stat_text[:800])
                    ribbons = page.locator("body").inner_text()
                    check(f"{label}.paradigms_last_attempt_human",
                          "пропущено по бюджету" in ribbons
                          and "gate_disabled" not in ribbons, ribbons[:1200])
                    check_layout(label + ".status", page,
                                 ("button", "[data-status-sleep]", ".ribbon"))
                    if width in (1440, 390):
                        shot(page, f"{label}-dream-status")
                    page.goto(BASE + "/web/#/modules/sleep/history",
                              wait_until="load", timeout=60000)
                    wait_app(page)
                    page.wait_for_timeout(1800)
                    page.wait_for_selector("#module-history-filter", timeout=15000)
                    hist = page.evaluate(JS_SLEEP_HISTORY)
                    joined = "\n".join(r["text"] for r in hist["rows"])
                    check(f"{label}.history_rows_loaded", hist["rowCount"] >= 4,
                          hist["rowCount"])
                    check(f"{label}.history_gate_disabled_label",
                          "сон выключен для этого чата" in joined
                          and "gate_disabled" not in joined, joined[:800])
                    check(f"{label}.history_gate_override_label",
                          "ручной запуск поверх рубильника" in joined
                          and "gate_override" not in joined, joined[:800])
                    check(f"{label}.history_budget_skip_label",
                          "пропущено: дневной лимит" in joined
                          and "budget_skip" not in joined, joined[:800])
                    opts = {o["value"]: o["text"]
                            for o in (hist["filter"] or {}).get("options", [])}
                    check(f"{label}.history_filter_labels_human",
                          opts.get("gate_disabled") == "сон выключен для этого чата"
                          and opts.get("budget_skip") == "пропущено: дневной лимит",
                          opts)
                    page.select_option("#module-history-filter", "gate_disabled")
                    page.wait_for_timeout(500)
                    filt = page.evaluate(JS_SLEEP_HISTORY)
                    check(f"{label}.history_filter_gate_narrows",
                          filt["rowCount"] >= 1
                          and all("сон выключен для этого чата" in r["text"]
                                  for r in filt["rows"]), filt["rows"])
                    check_layout(label + ".history", page,
                                 ("button", "select", "input", "[data-history-row]"),
                                 allow_clipped=True)
                    if width in (1440, 390):
                        shot(page, f"{label}-dream-history")
                    page.goto(BASE + "/web/#/modules/sleep",
                              wait_until="load", timeout=60000)
                    wait_app(page)
                    page.wait_for_timeout(1500)
                    sleep_text = page.locator("body").inner_text()
                    check(f"{label}.module_sleep_log_label_human",
                          "сон выключен для этого чата" in sleep_text
                          and "пропущено: дневной лимит" in sleep_text
                          and "gate_disabled" not in sleep_text
                          and "budget_skip" not in sleep_text, sleep_text[:1200])
                    page.goto(BASE + "/web/#/memory",
                              wait_until="load", timeout=60000)
                    wait_app(page)
                    page.wait_for_selector("[data-memory-diagnostics]", timeout=15000)
                    diag = page.locator("[data-memory-diagnostics]")
                    diag.locator("summary").click()
                    page.wait_for_timeout(350)
                    diag_text = diag.inner_text()
                    check(f"{label}.memory_diagnostics_panel",
                          "Диагностика / расширенный режим" in diag_text
                          and "Факты:" in diag_text
                          and "Убеждения активные:" in diag_text,
                          diag_text[:700])
                    check_layout(label + ".memory", page,
                                 ("button", "a", "input", "select"))
                    if width in (1440, 390):
                        shot(page, f"{label}-memory-diagnostics")
                    check(f"{label}.no_page_errors", not p_errors, p_errors[:3])
                    record_errors(label, p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                finally:
                    ctx.close()

            # ── F-01 fixed probe: save -> reload -> edit -> save ──────────
            ensure_prompt_inherited(CHAT_C)
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=OWNER_INIT, chat_id=CHAT_C, width=1280, height=900)
            try:
                page.goto(BASE + "/web/#/", wait_until="load", timeout=60000)
                wait_app(page)
                open_prompt(page, KEY)
                prompt_wait_state(page, "Наследуется глобальная версия")
                before_ops_1 = {tuple(x) for x in
                                stand_state().get("prompt_operation_ids", [])}
                page.evaluate("""(txt) => { const ta = document.querySelector(
                    '[data-prompt-editor] textarea'); ta.value = txt;
                    ta.dispatchEvent(new Event('input', {bubbles: true})); }""",
                    LOCAL_PROMPT)
                page.wait_for_timeout(300)
                page.click("[data-pv-save]")
                prompt_wait_state(page, "Действует собственная версия чата", timeout=12000)
                page.wait_for_timeout(800)
                first_val = config_item(CHAT_C, KEY).get("value")
                v_first = api_call("GET", f"/api/prompts/{KEY}/versions",
                                   chat_id=CHAT_C)[1]
                rev1 = v_first.get("effective_revision_id")
                ops_state_1 = stand_state().get("prompt_operation_ids", [])
                chat_ops_1 = [tuple(x) for x in ops_state_1
                              if len(x) >= 3 and x[1] == "chat" and x[2] == CHAT_C]
                new_ops_1 = [x for x in chat_ops_1 if x not in before_ops_1]
                first_op_id = new_ops_1[-1][0] if new_ops_1 else None
                check("f01.first_save_applied",
                      first_val == LOCAL_PROMPT and bool(rev1),
                      {"len": len(first_val or ""), "rev": rev1})
                check("f01.first_operation_id_page_nonce",
                      len(new_ops_1) == 1 and bool(first_op_id)
                      and bool(re.match(r"^op-[a-z0-9]+-1$", first_op_id or "")),
                      {"new_ops": new_ops_1, "first_op_id": first_op_id})
                # Reload page -> new page nonce; edit same prompt and save V2
                page.reload(wait_until="load")
                wait_app(page)
                open_prompt(page, KEY)
                prompt_wait_state(page, "Действует собственная версия чата")
                second_text = LOCAL_PROMPT + "\nПОВТОРНАЯ ПРАВКА ПОСЛЕ RELOAD"
                before_ops_2 = {tuple(x) for x in
                                stand_state().get("prompt_operation_ids", [])}
                page.evaluate("""(txt) => { const ta = document.querySelector(
                    '[data-prompt-editor] textarea'); ta.value = txt;
                    ta.dispatchEvent(new Event('input', {bubbles: true})); }""",
                    second_text)
                page.wait_for_timeout(350)
                page.click("[data-pv-save]")
                prompt_wait_state(page, "Действует собственная версия чата", timeout=12000)
                page.wait_for_timeout(900)
                after_val = config_item(CHAT_C, KEY).get("value")
                after_state = page.evaluate(JS_PROMPT)
                v_after = api_call("GET", f"/api/prompts/{KEY}/versions",
                                   chat_id=CHAT_C)[1]
                rev2 = v_after.get("effective_revision_id")
                revs_after = {r.get("revision_id")
                              for r in (v_after.get("revisions") or [])}
                ops_state_2 = stand_state().get("prompt_operation_ids", [])
                chat_ops_2 = [tuple(x) for x in ops_state_2
                              if len(x) >= 3 and x[1] == "chat" and x[2] == CHAT_C]
                new_ops_2 = [x for x in chat_ops_2 if x not in before_ops_2]
                second_op_id = new_ops_2[-1][0] if new_ops_2 else None
                ok_second = (after_val == second_text
                             and after_state.get("text") == second_text
                             and after_state.get("state") == "Действует собственная версия чата"
                             and after_state.get("dirty") is False)
                check("f01.second_save_applied_after_reload",
                      ok_second,
                      {"len_after": len(after_val or ""),
                       "expected_len": len(second_text),
                       "ui_state": after_state.get("state"),
                       "ui_text_len": len(after_state.get("text") or ""),
                       "dirty": after_state.get("dirty"),
                       "tail_after": (after_val or "")[-60:]})
                check("f01.second_save_created_new_revision",
                      bool(rev2) and rev2 != rev1 and rev1 in revs_after
                      and rev2 in revs_after,
                      {"rev1": rev1, "rev2": rev2,
                       "revisions": sorted(revs_after)})
                nonce1 = (first_op_id or "").split("-")[1] if first_op_id else ""
                nonce2 = (second_op_id or "").split("-")[1] if second_op_id else ""
                check("f01.operation_id_nonce_unique_across_reload",
                      bool(first_op_id) and bool(second_op_id)
                      and first_op_id != second_op_id
                      and bool(re.match(r"^op-[a-z0-9]+-1$", second_op_id or ""))
                      and nonce1 and nonce2 and nonce1 != nonce2,
                      {"first_op_id": first_op_id,
                       "second_op_id": second_op_id,
                       "new_ops_2": new_ops_2})
                if not ok_second or not (bool(rev2) and rev2 != rev1):
                    finding(
                        "F-01", "high", "prompt library/admin save after reload",
                        "Save after page reload did not apply/advance revision",
                        {"chat_id": CHAT_C,
                         "first_save_len": len(first_val or ""),
                         "second_save_len": len(after_val or ""),
                         "expected_len": len(second_text),
                         "rev1": rev1, "rev2": rev2,
                         "ui_state": after_state.get("state")})
                CAPTURED["f01_reload_save"] = {
                    "first_len": len(first_val or ""),
                    "second_len": len(after_val or ""),
                    "expected_second_len": len(second_text),
                    "rev1": rev1, "rev2": rev2,
                    "first_op_id": first_op_id, "second_op_id": second_op_id,
                    "ui_state": after_state.get("state"),
                    "ui_text_len": len(after_state.get("text") or ""),
                    "ok_second": ok_second,
                }
                shot(page, "combined-reload-save-probe")
                check("f01.no_page_errors", not p_errors, p_errors[:3])
                record_errors("f01", p_errors, c_errors,
                              allowable=("Failed to load resource",))
            finally:
                ctx.close()

            # ── UI handling of server 409 operation_id_conflict ───────────
            for width, height in ((1440, 900), (390, 844)):
                label = f"opid409.{width}x{height}"
                ensure_prompt_inherited(CHAT_B)
                ctx, page, p_errors, c_errors = open_ctx(
                    browser, init=OWNER_INIT, chat_id=CHAT_B,
                    width=width, height=height)
                try:
                    page.goto(BASE + "/web/#/", wait_until="load", timeout=60000)
                    wait_app(page)
                    open_prompt(page, KEY)
                    prompt_wait_state(page, "Наследуется глобальная версия")
                    before_val = config_item(CHAT_B, KEY).get("value")
                    draft = "ЧЕРНОВИК ПРИ 409 OPERATION_ID_CONFLICT"
                    page.evaluate("""(txt) => { const ta = document.querySelector(
                        '[data-prompt-editor] textarea');
                      ta.value = txt;
                      ta.dispatchEvent(new Event('input', {bubbles: true})); }""",
                        draft)
                    page.wait_for_timeout(300)
                    def _make_op_conflict():
                        def _fail(route):
                            if route.request.method == "POST" and \
                                    "/api/config" in route.request.url:
                                route.fulfill(
                                    status=409,
                                    content_type="application/json",
                                    body=json.dumps({"detail": {
                                        "code": "operation_id_conflict",
                                        "message": ("Изменения не сохранены: "
                                                    "идентификатор операции уже "
                                                    "использован с другим содержимым. "
                                                    "Повторите сохранение."),
                                        "applied": []}}, ensure_ascii=False))
                            else:
                                route.continue_()
                        return _fail
                    page.route("**/api/config", _make_op_conflict())
                    page.click("[data-pv-save]")
                    page.wait_for_timeout(900)
                    m = page.evaluate(JS_PROMPT)
                    toasts = page.evaluate("() => (window.__adminbotVm && window.__adminbotVm.toasts || []).map(t => t.text)")
                    notice_text = (m.get("notice") or "")
                    toast_joined = " | ".join(str(x) for x in toasts)
                    check(f"{label}.explicit_error_no_false_success",
                          "Сохранено" not in toast_joined
                          and ("Не сохранено" in toast_joined
                               or "Сохранение не удалось" in notice_text)
                          and not any(str(x).startswith("Сохранено")
                                      for x in toasts),
                          {"toasts": toasts, "notice": notice_text})
                    check(f"{label}.explicit_error_names_prompt",
                          ("Не сохранено" in toast_joined
                           and "Системный промпт чекапа" in toast_joined)
                          or "черновик" in notice_text.lower(),
                          {"notice": notice_text, "toasts": toasts})
                    check(f"{label}.draft_preserved_no_write",
                          m.get("text") == draft and m.get("dirty") is True
                          and config_item(CHAT_B, KEY).get("value") == before_val,
                          {"dirty": m.get("dirty"),
                           "text_len": len(m.get("text") or ""),
                           "server_changed": config_item(CHAT_B, KEY).get("value") != before_val})
                    check(f"{label}.not_treated_as_cas_version_conflict",
                          not (m.get("conflictBanner") or "")
                          and not m.get("panelOpen"),
                          {"banner": m.get("conflictBanner"),
                           "panelOpen": m.get("panelOpen")})
                    shot(page, f"{label}-operation_id_conflict")
                    page.unroute("**/api/config")
                    if m.get("discard") and not page.locator("[data-pv-discard]").is_disabled():
                        page.locator("[data-pv-discard]").click()
                        page.wait_for_timeout(300)
                    check(f"{label}.no_page_errors", not p_errors, p_errors[:3])
                    record_errors(label, p_errors, c_errors,
                                  allowable=("Failed to load resource",))
                    CAPTURED[label] = {
                        "toasts": toasts, "notice": notice_text,
                        "draft_len": len(m.get("text") or ""),
                        "dirty": m.get("dirty"),
                        "server_unchanged": config_item(CHAT_B, KEY).get("value") == before_val}
                finally:
                    ctx.close()

            # ═══════════════ COMBINED SEAM ROUTING ════════════════════
            ctx, page, p_errors, c_errors = open_ctx(
                browser, init=OWNER_INIT, chat_id=CHAT_A, width=1280, height=900)
            try:
                page.goto(BASE + "/web/#/shop", wait_until="load", timeout=60000)
                wait_shop(page)
                page.locator('[data-shop-product="personality"]').click()
                modal_capture(page)
                close_shop_modal(page)

                def spa_nav(route, selector, wait_ms=900):
                    page.evaluate("r => window.__adminbotVm.navigateTo(r)", route)
                    page.wait_for_selector(selector, timeout=20000)
                    page.wait_for_timeout(wait_ms)
                spa_nav("#/ai/prompts",
                        "[data-prompt-library-grid], [data-prompt-library-modules], [data-config-search]",
                        1500)
                check("seam.prompt_hub_rendered",
                      page.locator("body").inner_text().strip() != ""
                      and (page.locator("[data-prompt-library]").count() > 0
                           or page.locator("[data-prompt-library-modules]").count() > 0),
                      page.locator("body").inner_text()[:300])
                open_prompt(page, KEY)
                prompt_wait_state(page, "Наследуется глобальная версия",
                                  timeout=15000)
                check("seam.prompt_editor_from_spa",
                      page.locator("[data-prompt-editor] [data-pv-key]").count() > 0,
                      "no editor")
                spa_nav("#/permsoc", "[data-config-search] input", 1500)
                check("seam.permsoc_from_spa",
                      page.locator("[data-config-search] input").count() == 1,
                      "no permsoc search")
                spa_nav("#/modules/sleep/history", "#module-history-filter", 1800)
                check("seam.sleep_history_from_spa",
                      page.locator("#module-history-filter").count() == 1,
                      "no sleep filter")
                spa_nav("#/memory", "[data-memory-diagnostics]", 1500)
                check("seam.memory_from_spa",
                      page.locator("[data-memory-diagnostics]").count() == 1,
                      "no diagnostics")
                spa_nav("#/", "[data-status-sleep]", 1500)
                check("seam.status_from_spa",
                      page.locator("[data-status-sleep]").count() == 1,
                      "no status sleep")
                spa_nav("#/shop", "[data-shop-products]", 1200)
                check("seam.back_to_shop",
                      page.locator("[data-shop-product]").count() == 6
                      and page.locator("[data-shop-checkout]").count() == 0
                      and page.locator("[data-pv-panel]").count() == 0,
                      {"products": page.locator("[data-shop-product]").count(),
                       "shop_modal": page.locator("[data-shop-checkout]").count(),
                       "pv_panel": page.locator("[data-pv-panel]").count()})
                check("seam.no_overlay_blocking",
                      page.evaluate("""() => {
                        const el = document.querySelector('[data-shop-product]');
                        const r = el.getBoundingClientRect();
                        const top = document.elementFromPoint(
                          r.left + r.width/2, r.top + r.height/2);
                        return !!(top && (top === el || el.contains(top)));
                      }"""), "product covered by overlay")
                page.reload(wait_until="load")
                wait_shop(page)
                check("seam.reload_shop",
                      page.locator("[data-shop-product]").count() == 6,
                      page.locator("[data-shop-product]").count())
                page.goto(BASE + "/web/#/", wait_until="load", timeout=60000)
                wait_app(page)
                open_prompt(page, KEY)
                prompt_wait_state(page, "Наследуется глобальная версия")
                pick_scope_ui(page, "Учебный чат 1")
                prompt_wait_state(page, "Действует собственная версия чата",
                                  timeout=12000)
                mc = page.evaluate(JS_PROMPT)
                check("seam.scope_switch_chat_p1_state",
                      mc["text"] == LOCAL_PROMPT and mc["activeChat"] == CHAT_P1,
                      {"chat": mc["activeChat"], "state": mc["state"]})
                check("seam.no_page_errors", not p_errors, p_errors[:3])
                record_errors("seam", p_errors, c_errors,
                              allowable=("Failed to load resource",))
                shot(page, "combined-seam-prompt-chat-p1")
            finally:
                ctx.close()

        finally:
            browser.close()

    # ── Summary ─────────────────────────────────────────────────────────
    total = len(CHECKS)
    passed = sum(1 for c in CHECKS if c["ok"])
    failed = [c for c in CHECKS if not c["ok"]]
    result = {
        "tool": ("Playwright Chromium headless (/usr/bin/chromium), "
                 "local isolated real candidate app stand"),
        "not_official_client": True,
        "surface": ("local isolated real candidate app stand; external "
                    "PG/Telegram/Stars/LLM boundaries simulated; NOT official "
                    "Telegram client / NOT production"),
        "candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
        "candidate_tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        "version": "2.58.354",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "viewports": ["1440x900", "1280x900", "390x844", "320x640"],
        "surfaces": ["/web/#/shop", "/web/shop", "/web/#/ai/prompts/...",
                     "/web/#/permsoc", "/web/#/shop admin task-scope",
                     "/web/#/", "/web/#/modules/sleep",
                     "/web/#/modules/sleep/history", "/web/#/memory"],
        "checks_total": total,
        "checks_passed": passed,
        "checks_failed": failed,
        "findings": ALL_FINDINGS,
        "page_errors": PAGE_ERRORS,
        "console_errors": CONSOLE_ERRORS,
        "screenshots": SHOTS,
        "screenshots_count": len(SHOTS),
        "checks": CHECKS,
        "captured": CAPTURED,
    }
    (out / "json" / "playwright_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "checks" / "playwright.txt").write_text(
        f"checks_total={total} passed={passed} failed={len(failed)} "
        f"png={len(SHOTS)} page_errors={len(PAGE_ERRORS)} "
        f"console_errors={len(CONSOLE_ERRORS)} findings={len(ALL_FINDINGS)}\n"
        + "".join(f"FAIL {c['check']}: {str(c['detail'])[:500]}\n"
                  for c in failed),
        encoding="utf-8")
    (out / "raw" / "playwright-network.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in NETWORK_LOG) + "\n",
        encoding="utf-8")
    print(json.dumps({
        "total": total, "passed": passed, "failed": len(failed),
        "png": len(SHOTS), "findings": len(ALL_FINDINGS),
        "page_errors": len(PAGE_ERRORS),
        "console_errors": len(CONSOLE_ERRORS),
        "candidate": result["candidate"],
    }, ensure_ascii=False))
    return 0 if not failed and not PAGE_ERRORS and not CONSOLE_ERRORS else 1


if __name__ == "__main__":
    raise SystemExit(main())
