#!/usr/bin/env python3
"""Independent non-authoring Playwright checks for SHOP-UNIVERSAL-SCOPE-01.

Runs the real local FastAPI/Web/Mini App stand on the exact product candidate
(91b0a412...) and drives rendered admin/task-scope surfaces with Chromium:
owner + ordinary member, /web/#/shop and /web/shop, 1280x900, 390x844,
320x640. External boundaries (Telegram/Stars/chat_params/L1-intent/
bot_settings) are simulated by the stand; the tested UI/router/service code is
real. NOT the official Telegram client.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

SETTING_KEY = "shop.task_scope.policy"
INTERNAL_TOKEN_RE = re.compile(
    r"(undefined|NaN|\[object Object\]|data-shop-|__visual__|"
    r"price_xtr|payable_price|local_pricing_override|task_scope_invalid|"
    r"ScopeConfigError|Traceback)")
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
  const areaRow = id => {
    const r = root.querySelector('[data-shop-task-scope-module-area="' + id + '"]');
    if (!r) return null;
    const rd = r.querySelector('[data-shop-task-scope-module-area-read]');
    const wr = r.querySelector('[data-shop-task-scope-module-area-write]');
    return {text: (r.innerText||'').replace(/\s+/g,' ').trim(),
            readDisabled: rd ? !!rd.disabled : null,
            writeDisabled: wr ? !!wr.disabled : null,
            readValue: rd ? rd.value : null, writeValue: wr ? wr.value : null};
  };
  const gateSelect = gate => root.querySelector('[data-shop-task-scope-gate="' + gate + '"]');
  const gateInfo = gate => {
    const s = gateSelect(gate);
    if (!s) return null;
    return {value: s.value, disabled: !!s.disabled,
            options: [...s.options].map(o => ({value: o.value, text: o.textContent.trim()}))};
  };
  const value = sel => { const s = root.querySelector(sel); return s ? s.value : null; };
  const textOf = sel => { const s = root.querySelector(sel); return s ? (s.innerText||'').replace(/\s+/g,' ').trim() : ''; };
  const paramsBox = root.querySelector('[data-shop-task-scope-params]');
  const toolsBox = root.querySelector('[data-shop-task-scope-tools]');
  const modulesBox = root.querySelector('[data-shop-task-scope-modules]');
  const panel = root.closest('.shop-modal__panel');
  return {
    present: true,
    loading: !!root.querySelector('[data-shop-task-scope-loading]'),
    error: textOf('[data-shop-task-scope-error]'),
    sectionTitle: (() => {
      const t = [...root.children].find(c => c.classList && c.classList.contains('shop-section-head__title'));
      return t ? (t.innerText||'').trim() : '';
    })(),
    scopeText: textOf('[data-shop-task-scope-scope]'),
    hasReset: !!root.querySelector('[data-shop-task-scope-reset]'),
    tabs: [...root.querySelectorAll('[data-shop-task-scope-tab]')].map(b => ({
      id: b.getAttribute('data-shop-task-scope-tab'),
      text: (b.innerText||'').trim(),
      selected: b.getAttribute('aria-selected') === 'true',
    })),
    toolCount: root.querySelectorAll('[data-shop-task-scope-tool]').length,
    toolGroups: root.querySelectorAll('[data-shop-task-scope-tool-group]').length,
    paramGroups: root.querySelectorAll('[data-shop-task-scope-param-group]').length,
    paramRows: root.querySelectorAll('[data-shop-task-scope-param]').length,
    moduleCount: root.querySelectorAll('[data-shop-task-scope-module]').length,
    moduleAreas: root.querySelectorAll('[data-shop-task-scope-module-area]').length,
    gates: {read: gateInfo('read'), write: gateInfo('write')},
    sendMessageValue: value('[data-shop-task-scope-tool="send_message"] select'),
    externalReadGroupValue: value('[data-shop-task-scope-tool-group="external_read"] select'),
    summaryModuleValue: value('[data-shop-task-scope-module="summary"] select[data-shop-task-scope-module-write]'),
    summaryParamGroupWriteValue: value('[data-shop-task-scope-param-group="flags_module_summary"] select[data-shop-task-scope-param-group-write]'),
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
    systemArea: areaRow('system'),
    communicationArea: areaRow('communication'),
    toolsListText: toolsBox ? (toolsBox.innerText||'').replace(/\s+/g,' ').trim() : null,
    paramsListText: paramsBox ? (paramsBox.innerText||'').replace(/\s+/g,' ').trim() : null,
    modulesListText: modulesBox ? (modulesBox.innerText||'').replace(/\s+/g,' ').trim() : null,
    paramGroupToggle: (() => {
      const g = root.querySelector('[data-shop-task-scope-param-group="flags_module_summary"]');
      if (!g) return null;
      const t = g.querySelector('.shop-task-scope-toggle');
      return t ? {expanded: t.getAttribute('aria-expanded'),
                  rows: g.querySelectorAll('[data-shop-task-scope-param]').length,
                  text: (g.innerText||'').replace(/\s+/g,' ').trim()} : null;
    })(),
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    clippedSelects: selects.filter(s => s.left < -1 || s.right > window.innerWidth + 1),
    scopeOverflow: root.scrollWidth - root.clientWidth,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    bodyScrollable: (() => {
      const body = root.closest('.shop-modal__panel')
        ? root.closest('.shop-modal__panel').querySelector('.shop-modal__body')
        : null;
      return body ? {scrollHeight: body.scrollHeight, clientHeight: body.clientHeight,
                     scrollTop: body.scrollTop} : null;
    })(),
    text: (root.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 12000),
  };
})()"""

JS_EDITOR = r"""(() => {
  const e = document.querySelector('[data-shop-admin-editor]');
  if (!e) return {open: false};
  const panel = e.querySelector('.shop-modal__panel');
  const visible = el => { const r = el.getBoundingClientRect(); return r.width>0 && r.height>0; };
  const buttons = [...e.querySelectorAll('button')].filter(visible).map(b => {
    const r = b.getBoundingClientRect();
    return {text: (b.innerText||'').replace(/\s+/g,' ').trim().slice(0,80),
            left: Math.round(r.left), right: Math.round(r.right),
            top: Math.round(r.top), bottom: Math.round(r.bottom)};
  });
  const save = e.querySelector('[data-shop-admin-save]');
  return {
    open: true,
    title: ((e.querySelector('.shop-modal__title') || {}).innerText || '').trim(),
    scope: ((e.querySelector('[data-shop-admin-editor-scope]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    error: ((e.querySelector('[data-shop-admin-error]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    notice: ((e.querySelector('[data-shop-admin-notice]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    saveDisabled: save ? !!save.disabled : null,
    saveVisibleInViewport: save ? (() => { const r=save.getBoundingClientRect(); return r.top >= -1 && r.bottom <= window.innerHeight + 1; })() : null,
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    text: (e.innerText || '').replace(/\s+/g,' ').trim().slice(0, 12000),
  };
})()"""

JS_STOREFRONT = r"""(() => {
  const page = document.querySelector('[data-shop-page]');
  if (!page) return {open: false};
  const cards = [...document.querySelectorAll('[data-shop-product]')].map(e => ({
    key: e.getAttribute('data-shop-product'),
    price: ((e.querySelector('.shop-card__price') || {}).innerText || '').trim(),
    privilege: ((e.querySelector('[data-shop-card-privilege]') || {}).innerText || '').trim(),
    text: (e.innerText || '').replace(/\s+/g,' ').trim(),
  }));
  const visible = el => { const r=el.getBoundingClientRect(); return r.width>0 && r.height>0; };
  const buttons = [...document.querySelectorAll('[data-shop-page] button')].filter(visible).map(b => {
    const r=b.getBoundingClientRect();
    return {text:(b.innerText||'').trim().slice(0,60), left:Math.round(r.left), right:Math.round(r.right)};
  });
  return {
    open: true,
    compact: window.location.pathname === '/web/shop',
    keys: cards.map(c => c.key), cards,
    adminOpenVisible: !!document.querySelector('[data-shop-admin-open]'),
    adminShellPresent: !!document.querySelector('[data-shop-admin]'),
    editorPresent: !!document.querySelector('[data-shop-admin-editor]'),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    error: ((document.querySelector('.shop-note--err') || {}).innerText || '').trim(),
    bodyText: (document.body.innerText || '').replace(/\s+/g,' ').trim().slice(0, 6000),
  };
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
  return {
    open: true,
    title: ((m.querySelector('.shop-modal__title') || {}).innerText || '').trim(),
    text: (m.innerText || '').replace(/\s+/g,' ').trim().slice(0, 5000),
    confirmText: confirm ? (confirm.innerText||'').trim() : null,
    confirmDisabled: confirm ? !!confirm.disabled : null,
    notice: ((m.querySelector('[data-shop-note]') || {}).innerText || '').trim(),
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
  };
})()"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", default=47991, type=int)
    ap.add_argument("--stand-root", default="/tmp/opencode/shop-universal-scope-visual/pw-stand")
    args = ap.parse_args()
    worktree = Path(args.worktree).resolve()
    out = Path(args.out).resolve()
    png_dir = out / "png"
    json_dir = out / "json"
    raw_dir = out / "raw"
    for directory in (png_dir, json_dir, raw_dir):
        directory.mkdir(parents=True, exist_ok=True)
    stand_root = Path(args.stand_root)
    if stand_root.exists():
        shutil.rmtree(stand_root)
    stand_root.mkdir(parents=True, exist_ok=True)

    stand = subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("launch_stand.py")),
         "--worktree", str(worktree), "--root", str(stand_root),
         "--port", str(args.port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        meta_path = stand_root / "meta.json"
        deadline = time.time() + 90
        while time.time() < deadline and not meta_path.exists():
            if stand.poll() is not None:
                raise RuntimeError("stand exited: " + (stand.stdout.read() if stand.stdout else ""))
            time.sleep(0.2)
        if not meta_path.exists():
            raise RuntimeError("stand did not write meta.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        BASE = f"http://127.0.0.1:{args.port}"
        ready_deadline = time.time() + 30
        while time.time() < ready_deadline:
            try:
                r = httpx.get(BASE + "/web/", timeout=2)
                if r.status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)
        else:
            raise RuntimeError("stand HTTP not ready")

        CHAT = str(meta["chat_id"])
        OWNER_INIT = meta["init_data_owner"]
        MEMBER_INIT = meta["init_data_member"]
        checks: list[dict] = []
        runs: dict = {}
        findings: list[dict] = []
        console_log: list[dict] = []
        page_errors: list[str] = []
        network_log: list[dict] = []

        def check(name: str, condition: bool, detail=None) -> bool:
            ok = bool(condition)
            checks.append({"check": name, "ok": ok, "detail": detail})
            if not ok:
                print(f"FAIL {name}: {str(detail)[:500]}", flush=True)
            return ok

        def finding(name: str, detail, severity: str = "P3") -> None:
            findings.append({"id": name, "severity": severity, "detail": detail})
            print(f"FINDING {name}: {str(detail)[:400]}", flush=True)

        def headers(who: str, chat: bool = True) -> dict:
            init = OWNER_INIT if who == "owner" else MEMBER_INIT
            hdr = {"X-Telegram-Init-Data": init}
            if chat:
                hdr["X-Chat-Id"] = CHAT
            return hdr

        def visual_state() -> dict:
            return httpx.get(BASE + "/__visual__/state", timeout=20).json()

        def visual_config(*, set_values=None, delete=None) -> dict:
            body = {}
            if set_values:
                body["set"] = set_values
            if delete:
                body["delete"] = delete
            r = httpx.post(BASE + "/__visual__/config", json=body, timeout=20)
            r.raise_for_status()
            return r.json()

        def scope_api(who: str, chat: bool) -> httpx.Response:
            return httpx.get(BASE + "/api/shop/admin/task-scope",
                             headers=headers(who, chat), timeout=20)

        def sanitize(text: str) -> str:
            text = re.sub(r"(initData|hash)=[^&\"\s]+", r"\1=<redacted>", text)
            text = re.sub(r'"initData"\s*:\s*"[^"]*"', '"initData": "<redacted>"', text)
            text = re.sub(r"hash=[0-9a-fA-F]{32,}", "hash=<redacted>", text)
            return text

        def boot_context(browser, *, who: str, width: int, height: int,
                         mobile: bool, chat: bool = True):
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=1, is_mobile=mobile, has_touch=mobile)
            init = OWNER_INIT if who == "owner" else MEMBER_INIT
            script = (
                "if (location.origin === " + json.dumps(BASE) + ") { try {"
                " sessionStorage.setItem('adminbot.initData', "
                + json.dumps(init) + ");"
                + (" localStorage.setItem('adminbot.active_chat_id', "
                   + json.dumps(CHAT) + ");" if chat else
                   " localStorage.removeItem('adminbot.active_chat_id');")
                + " } catch (e) {} }")
            ctx.add_init_script(script)
            page = ctx.new_page()
            page.on("console", lambda msg: console_log.append({
                "driver": "playwright", "who": who, "width": width,
                "type": msg.type, "text": sanitize(msg.text)[:500]}))
            page.on("pageerror", lambda exc: page_errors.append(
                sanitize(str(exc))[:800]))

            def _on_response(resp):
                if "/api/shop/" not in resp.url:
                    return
                body = ""
                try:
                    if "json" in (resp.headers.get("content-type") or ""):
                        body = resp.text()
                except Exception:
                    body = ""
                network_log.append({
                    "driver": "playwright", "who": who, "width": width,
                    "method": resp.request.method, "url": resp.url,
                    "status": resp.status,
                    "request": sanitize(resp.request.post_data or "")[:2000],
                    "response": sanitize(body)[:3000],
                })
            page.on("response", _on_response)
            return ctx, page

        def open_shop(page, *, compact: bool = False) -> None:
            url = BASE + ("/web/shop" if compact else "/web/#/shop")
            page.goto(url, wait_until="load", timeout=60000)
            page.wait_for_selector("[data-shop-page]", timeout=30000)
            page.wait_for_selector("[data-shop-products]", timeout=30000)
            page.wait_for_timeout(550)
            try:
                page.wait_for_function(
                    "() => !document.querySelectorAll('.toast').length", timeout=3000)
            except Exception:
                pass

        def open_task_scope(page):
            if not page.locator("[data-shop-admin]").count():
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
            page.locator('[data-shop-admin-product="task"] button',
                         has_text="Настроить").click()
            page.wait_for_selector("[data-shop-admin-editor]", timeout=20000)
            page.wait_for_selector("[data-shop-task-scope]", timeout=20000)
            page.wait_for_function(
                "() => { const r=document.querySelector('[data-shop-task-scope]');"
                " return r && !r.querySelector('[data-shop-task-scope-loading]')"
                " && (r.querySelector('[data-shop-task-scope-tools]')"
                " || r.querySelector('[data-shop-task-scope-params]')"
                " || r.querySelector('[data-shop-task-scope-modules]')"
                " || r.querySelector('[data-shop-task-scope-error]')); }",
                timeout=30000)
            page.wait_for_timeout(300)

        def shot(page, name: str, full_page: bool = True) -> str:
            path = png_dir / f"{name}.png"
            page.screenshot(path=str(path), full_page=full_page)
            return str(path)

        def editor_open(page) -> bool:
            return page.locator("[data-shop-admin-editor]").count() > 0

        def close_editor(page) -> None:
            if not editor_open(page):
                return
            page.locator("[data-shop-admin-cancel]").click()
            try:
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=8000)
            except Exception:
                if page.locator("[data-shop-admin-leave-discard]").count():
                    page.locator("[data-shop-admin-leave-discard]").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           state="detached", timeout=8000)
                else:
                    raise
            page.wait_for_timeout(250)

        def save_editor(page, *, expect_notice: bool = True) -> dict:
            page.locator("[data-shop-admin-save]").click()
            page.wait_for_selector("[data-shop-admin-editor]",
                                   state="detached", timeout=20000)
            page.wait_for_timeout(600)
            notice = ""
            if expect_notice:
                page.wait_for_selector("[data-shop-admin-notice]", timeout=10000)
                notice = page.locator("[data-shop-admin-notice]").inner_text().strip()
            return {"notice": notice}

        def reload_shop(page, *, chat: bool = True) -> None:
            page.reload(wait_until="load")
            page.wait_for_selector("[data-shop-page]", timeout=30000)
            page.wait_for_selector("[data-shop-products]", timeout=30000)
            page.wait_for_timeout(550)

        def scope_common(name: str, data: dict, page) -> None:
            check(f"{name}.present", data.get("present") is True, data)
            check(f"{name}.not_loading", not data.get("loading"), data.get("loading"))
            check(f"{name}.no_error", data.get("error") == "", data.get("error"))
            check(f"{name}.section_title",
                  data.get("sectionTitle") == "Доступные возможности",
                  data.get("sectionTitle"))
            check(f"{name}.tabs",
                  {t["id"] for t in data.get("tabs") or []}
                  == {"tools", "params", "modules"},
                  data.get("tabs"))
            check(f"{name}.no_doc_overflow",
                  data.get("docOverflow", 99) <= 2, data.get("docOverflow"))
            check(f"{name}.no_panel_overflow",
                  data.get("panelOverflow", 99) <= 1
                  and data.get("scopeOverflow", 99) <= 1,
                  (data.get("panelOverflow"), data.get("scopeOverflow")))
            check(f"{name}.no_clipped_controls",
                  not data.get("clippedButtons")
                  and not data.get("clippedSelects"),
                  (data.get("clippedButtons"), data.get("clippedSelects")))
            m = INTERNAL_TOKEN_RE.search(data.get("text") or "")
            check(f"{name}.no_internal_tokens", m is None,
                  m.group(0) if m else None)
            ed = page.evaluate(JS_EDITOR)
            check(f"{name}.editor_no_overflow",
                  ed.get("overflow", 99) <= 2
                  and ed.get("panelOverflow", 99) <= 1,
                  (ed.get("overflow"), ed.get("panelOverflow")))
            runs[name] = {"scope": data, "editor": ed}

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                # ── 1. Owner desktop 1280: global scope UI/catalog/save ─────────
                ctx, page = boot_context(
                    browser, who="owner", width=1280, height=900,
                    mobile=False, chat=False)
                try:
                    open_shop(page)
                    store = page.evaluate(JS_STOREFRONT)
                    check("pw-owner-1280.storefront",
                          "task" in store["keys"] and store["adminOpenVisible"] is True,
                          store)
                    open_task_scope(page)
                    api0 = scope_api("owner", False).json()
                    param_desc = {p["key"]: (p.get("description") or "")
                                  for p in api0["catalog"]["params"]}
                    sc = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-global-tools")
                    scope_common("pw-global-1280", sc, page)
                    check("pw-global-1280.scope_label",
                          "Общая настройка" in sc["scopeText"], sc["scopeText"])
                    check("pw-global-1280.no_reset",
                          sc["hasReset"] is False, sc["hasReset"])
                    check("pw-global-1280.gates_default_options",
                          sc["gates"]["read"]["value"] == ""
                          and sc["gates"]["write"]["value"] == ""
                          and [o["value"] for o in sc["gates"]["read"]["options"]]
                          == ["", "allow", "deny"]
                          and sc["gates"]["read"]["options"][0]["text"] == "По умолчанию",
                          sc["gates"])
                    check("pw-global-1280.tools_loaded",
                          sc["toolCount"] >= 20 and sc["toolGroups"] >= 3, sc)
                    check("pw-global-1280.tools_require_admin_marker",
                          "нужны права администратора" in (sc["toolsListText"] or ""),
                          (sc["toolsListText"] or "")[:500])

                    # Params tab: groups, expand/collapse, critical locked item, search
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(300)
                    sp = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.param_groups_loaded",
                          sp["paramGroups"] >= 100, sp["paramGroups"])
                    mmg = sp["modelsMainGroup"]
                    mrg = sp["memoryRandomGroup"]
                    check("pw-global-1280.group_controls_global_enabled",
                          mmg is not None and mmg["writeDisabled"] is False
                          and not mmg["notes"] and not mmg["writeTitle"]
                          and mrg is not None and mrg["writeDisabled"] is False
                          and not mrg["notes"],
                          {"models_main": mmg, "memory_random": mrg})
                    toggle = sp["paramGroupToggle"]
                    check("pw-global-1280.group_collapsed_initial",
                          toggle and toggle["expanded"] == "false"
                          and toggle["rows"] == 0, toggle)
                    page.locator(
                        '[data-shop-task-scope-param-group="flags_module_summary"] '
                        '.shop-task-scope-toggle').click()
                    page.wait_for_timeout(200)
                    sp2 = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.group_expanded",
                          sp2["paramGroupToggle"]["expanded"] == "true"
                          and sp2["paramGroupToggle"]["rows"] >= 1,
                          sp2["paramGroupToggle"])
                    check("pw-global-1280.expanded_group_no_key_leak",
                          not sp2["paramKeyLeaks"], sp2["paramKeyLeaks"])
                    page.locator(
                        '[data-shop-task-scope-param-group="flags_module_summary"] '
                        '.shop-task-scope-toggle').click()
                    page.wait_for_timeout(200)
                    sp3 = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.group_collapsed_again",
                          sp3["paramGroupToggle"]["expanded"] == "false"
                          and sp3["paramGroupToggle"]["rows"] == 0,
                          sp3["paramGroupToggle"])

                    # Global-only parameter in global scope: editable, no chat-only note,
                    # human description shown, raw internal key hidden.
                    page.locator('[data-shop-task-scope-search]').fill("models.llm_model_name")
                    page.wait_for_timeout(350)
                    gonly = page.evaluate(JS_SCOPE)
                    gp = gonly["globalOnlyParam"]
                    check("pw-global-1280.global_only_global_editable",
                          gp is not None and gp["readDisabled"] is False
                          and gp["writeDisabled"] is False
                          and not gp["notes"] and not gp["writeTitle"],
                          gp)
                    check("pw-global-1280.global_only_key_hidden",
                          gp is not None and gp["keyInText"] is False
                          and "models.llm_model_name" not in (gp["text"] or ""),
                          gp)
                    check("pw-global-1280.global_only_human_description",
                          gp is not None and param_desc.get("models.llm_model_name")
                          and param_desc["models.llm_model_name"] in gp["text"],
                          {"desc": param_desc.get("models.llm_model_name"),
                           "text": gp["text"] if gp else None})

                    page.locator('[data-shop-task-scope-search]').fill("llm_api_key")
                    page.wait_for_timeout(350)
                    crit = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-params-critical")
                    cp = crit["criticalParam"]
                    check("pw-global-1280.critical_param_present",
                          cp is not None, cp)
                    check("pw-global-1280.critical_param_locked",
                          cp["readDisabled"] is True
                          and cp["writeDisabled"] is True
                          and "Недоступно в поручениях." in cp["text"]
                          and "Недоступно в поручениях." in cp["notes"],
                          cp)
                    check("pw-global-1280.critical_param_key_hidden",
                          cp["keyInText"] is False
                          and "keys.llm_api_key" not in cp["text"]
                          and param_desc.get("keys.llm_api_key")
                          and param_desc["keys.llm_api_key"] in cp["text"],
                          cp)
                    check("pw-global-1280.critical_params_no_overflow",
                          crit["docOverflow"] <= 2 and crit["panelOverflow"] <= 1
                          and not crit["clippedButtons"] and not crit["clippedSelects"],
                          crit)

                    # Empty search: accessible «Ничего не найдено», then groups restore.
                    page.locator('[data-shop-task-scope-search]').fill(
                        "zzzz_no_such_scope_item_12345")
                    page.wait_for_timeout(350)
                    empty = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-params-empty-search")
                    check("pw-global-1280.empty_search_params",
                          empty["paramRows"] == 0 and empty["paramGroups"] == 0
                          and any(e["visible"] and e["role"] == "status"
                                  and e["text"] == "Ничего не найдено"
                                  for e in empty["emptyStates"])
                          and empty["docOverflow"] <= 2,
                          {"rows": empty["paramRows"], "groups": empty["paramGroups"],
                           "empty": empty["emptyStates"]})
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(250)
                    restored = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.empty_query_groups_visible",
                          restored["paramGroups"] >= 100
                          and not restored["emptyStates"],
                          {"groups": restored["paramGroups"],
                           "empty": restored["emptyStates"]})

                    page.locator('[data-shop-task-scope-tab="tools"]').click()
                    page.wait_for_timeout(250)
                    page.locator('[data-shop-task-scope-search]').fill(
                        "zzzz_no_such_tool_12345")
                    page.wait_for_timeout(350)
                    et = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-tools-empty-search")
                    check("pw-global-1280.empty_search_tools",
                          et["toolCount"] == 0 and et["toolGroups"] == 0
                          and any(e["visible"] and e["role"] == "status"
                                  and e["text"] == "Ничего не найдено"
                                  for e in et["emptyStates"]),
                          {"tools": et["toolCount"], "groups": et["toolGroups"],
                           "empty": et["emptyStates"]})
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(250)
                    etr = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.empty_query_tools_visible",
                          etr["toolCount"] >= 20 and etr["toolGroups"] >= 3
                          and not etr["emptyStates"], etr)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)

                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(300)
                    page.locator('[data-shop-task-scope-search]').fill(
                        "zzzz_no_such_module_12345")
                    page.wait_for_timeout(350)
                    em = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-modules-empty-search")
                    check("pw-global-1280.empty_search_modules",
                          em["moduleCount"] == 0 and em["moduleAreas"] == 0
                          and any(e["visible"] and e["role"] == "status"
                                  and e["text"] == "Ничего не найдено"
                                  for e in em["emptyStates"]),
                          {"modules": em["moduleCount"], "areas": em["moduleAreas"],
                           "empty": em["emptyStates"]})
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(250)
                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(200)
                    sm = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-modules-critical")
                    check("pw-global-1280.modules_loaded",
                          sm["moduleCount"] >= 15 and sm["moduleAreas"] >= 3, sm)
                    check("pw-global-1280.critical_module_locked",
                          sm["criticalModule"] is not None
                          and sm["criticalModule"]["writeDisabled"] is True
                          and sm["criticalModule"]["readDisabled"] is False
                          and "недоступно для изменения" in sm["criticalModule"]["text"],
                          sm["criticalModule"])
                    check("pw-global-1280.modules_no_overflow",
                          sm["docOverflow"] <= 2 and sm["panelOverflow"] <= 1
                          and not sm["clippedButtons"] and not sm["clippedSelects"],
                          sm)

                    # Apply global policy changes: allow/deny tool/group/gates/param/module/area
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
                    ip = page.evaluate(JS_SCOPE)["individualParam"]
                    check("pw-global-1280.individual_param_key_hidden",
                          ip is not None and ip["keyInText"] is False
                          and "flags.summary_enabled" not in ip["text"]
                          and param_desc.get("flags.summary_enabled")
                          and param_desc["flags.summary_enabled"] in ip["text"]
                          and not ip["notes"],
                          ip)
                    page.locator(
                        '[data-shop-task-scope-param="flags.summary_enabled"] '
                        'select[data-shop-task-scope-param-read]').select_option("allow")
                    page.locator(
                        '[data-shop-task-scope-param="flags.summary_enabled"] '
                        'select[data-shop-task-scope-param-write]').select_option("deny")
                    page.wait_for_timeout(150)
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(250)
                    page.locator(
                        '[data-shop-task-scope-param-group="flags_module_summary"] '
                        'select[data-shop-task-scope-param-group-write]').select_option("deny")
                    page.locator(
                        '[data-shop-task-scope-param-group="models_main"] '
                        'select[data-shop-task-scope-param-group-write]').select_option("deny")
                    page.wait_for_timeout(150)
                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(250)
                    page.locator(
                        '[data-shop-task-scope-module="summary"] '
                        'select[data-shop-task-scope-module-write]').select_option("deny")
                    page.locator(
                        '[data-shop-task-scope-module-area="autonomy"] '
                        'select[data-shop-task-scope-module-area-write]').select_option("allow")
                    page.wait_for_timeout(150)
                    saved = save_editor(page)
                    check("pw-global-1280.save_notice",
                          saved["notice"] == "Настройки сохранены.", saved)
                    shot(page, "pw-owner-1280-task-scope-saved-notice")
                    state = visual_state()
                    policy = state["values"].get(SETTING_KEY) or {}
                    check("pw-global-1280.policy_saved_tool",
                          (policy.get("tools") or {}).get("send_message") == "deny",
                          policy)
                    check("pw-global-1280.policy_saved_tool_group",
                          (policy.get("tool_groups") or {}).get("external_read") == "allow",
                          policy)
                    check("pw-global-1280.policy_saved_gates",
                          policy.get("read_access") == "allow"
                          and policy.get("write_access") == "allow", policy)
                    check("pw-global-1280.policy_saved_individual_param",
                          (policy.get("params_read") or {}).get("flags.summary_enabled") == "allow"
                          and (policy.get("params_write") or {}).get("flags.summary_enabled") == "deny",
                          policy)
                    check("pw-global-1280.policy_saved_param_group",
                          (policy.get("param_groups_write") or {}).get("flags_module_summary") == "deny"
                          and (policy.get("param_groups_write") or {}).get("models_main") == "deny",
                          policy)
                    check("pw-global-1280.policy_saved_module",
                          (policy.get("modules_write") or {}).get("summary") == "deny",
                          policy)
                    check("pw-global-1280.policy_saved_module_area",
                          (policy.get("module_areas_write") or {}).get("autonomy") == "allow",
                          policy)

                    api = scope_api("owner", False).json()
                    tools = {t["name"]: t for t in api["catalog"]["tools"]}
                    groups = {g["id"]: g for g in api["catalog"]["tool_groups"]}
                    params = {p["key"]: p for p in api["catalog"]["params"]}
                    pgroups = {g["id"]: g for g in api["catalog"]["param_groups"]}
                    mods = {m["id"]: m for m in api["catalog"]["modules"]}
                    areas = {a["id"]: a for a in api["catalog"]["module_areas"]}
                    check("pw-global-1280.api_scope_kind",
                          api["scope"]["kind"] == "global"
                          and api["scope"]["has_global_override"] is True
                          and api["scope"]["available"] is True,
                          api["scope"])
                    check("pw-global-1280.api_effective_tool",
                          tools["send_message"]["effective_state"] == "deny"
                          and tools["send_message"]["global_state"] == "deny",
                          tools["send_message"])
                    check("pw-global-1280.api_effective_tool_group",
                          groups["external_read"]["effective_state"] == "allow"
                          and groups["external_read"]["global_state"] == "allow",
                          groups["external_read"])
                    check("pw-global-1280.api_effective_gates",
                          api["policy"]["gates"]["read_access"]["effective"] == "allow"
                          and api["policy"]["gates"]["read_access"]["global"] == "allow"
                          and api["policy"]["gates"]["write_access"]["effective"] == "allow"
                          and api["policy"]["gates"]["write_access"]["global"] == "allow",
                          api["policy"]["gates"])
                    check("pw-global-1280.api_effective_individual_param",
                          params["flags.summary_enabled"]["effective_read"] == "allow"
                          and params["flags.summary_enabled"]["global_read"] == "allow"
                          and params["flags.summary_enabled"]["effective_write"] == "deny"
                          and params["flags.summary_enabled"]["global_write"] == "deny",
                          params["flags.summary_enabled"])
                    check("pw-global-1280.api_effective_param_group",
                          pgroups["flags_module_summary"]["effective_write"] == "deny"
                          and pgroups["flags_module_summary"]["global_write"] == "deny"
                          and pgroups["models_main"]["effective_write"] == "deny"
                          and pgroups["models_main"]["global_write"] == "deny"
                          and pgroups["models_main"]["chat_write_available"] is False
                          and pgroups["memory_random"]["chat_write_available"] is True
                          and pgroups["memory_random"]["chat_write_mixed"] is True,
                          {"summary": pgroups["flags_module_summary"],
                           "models_main": pgroups["models_main"],
                           "memory_random": pgroups["memory_random"]})
                    check("pw-global-1280.api_effective_module",
                          mods["summary"]["effective_write"] == "deny"
                          and mods["summary"]["global_write"] == "deny",
                          mods["summary"])
                    check("pw-global-1280.api_effective_area",
                          areas["autonomy"]["effective_write"] == "allow"
                          and areas["autonomy"]["global_write"] == "allow",
                          areas["autonomy"])

                    # Reopen: values persist
                    open_task_scope(page)
                    ro = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.reopen_tool",
                          ro["sendMessageValue"] == "deny", ro["sendMessageValue"])
                    check("pw-global-1280.reopen_tool_group",
                          ro["externalReadGroupValue"] == "allow",
                          ro["externalReadGroupValue"])
                    check("pw-global-1280.reopen_gates",
                          ro["gates"]["read"]["value"] == "allow"
                          and ro["gates"]["write"]["value"] == "allow", ro["gates"])
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    rop = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.reopen_param_group",
                          rop["paramGroupToggle"] is not None
                          and rop["summaryParamGroupWriteValue"] == "deny"
                          and rop["modelsMainGroup"]["writeValue"] == "deny"
                          and rop["modelsMainGroup"]["writeDisabled"] is False,
                          {"group": rop["paramGroupToggle"],
                           "value": rop["summaryParamGroupWriteValue"],
                           "models_main": rop["modelsMainGroup"]})
                    page.locator('[data-shop-task-scope-search]').fill("flags.summary_enabled")
                    page.wait_for_timeout(300)
                    roi = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.reopen_individual_param",
                          roi["individualParam"]
                          and roi["individualParam"]["readValue"] == "allow"
                          and roi["individualParam"]["writeValue"] == "deny",
                          roi["individualParam"])
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(200)
                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(250)
                    rom = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-reopen")
                    check("pw-global-1280.reopen_module",
                          rom["summaryModuleValue"] == "deny",
                          rom["summaryModuleValue"])
                    scope_common("pw-global-1280-reopen", rom, page)
                    close_editor(page)

                    # Full reload and reopen
                    reload_shop(page, chat=False)
                    open_task_scope(page)
                    rl = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-reload")
                    check("pw-global-1280.reload_tool",
                          rl["sendMessageValue"] == "deny", rl["sendMessageValue"])
                    check("pw-global-1280.reload_tool_group",
                          rl["externalReadGroupValue"] == "allow",
                          rl["externalReadGroupValue"])
                    check("pw-global-1280.reload_gates",
                          rl["gates"]["read"]["value"] == "allow"
                          and rl["gates"]["write"]["value"] == "allow", rl["gates"])
                    scope_common("pw-global-1280-reload", rl, page)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    rlp = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.reload_param_group",
                          rlp["summaryParamGroupWriteValue"] == "deny"
                          and rlp["modelsMainGroup"]["writeValue"] == "deny",
                          {"summary": rlp["summaryParamGroupWriteValue"],
                           "models_main": rlp["modelsMainGroup"]})
                    close_editor(page)
                finally:
                    ctx.close()

                # ── 2. Owner desktop 1280: chat scope inheritance/override/reset ─
                ctx, page = boot_context(
                    browser, who="owner", width=1280, height=900,
                    mobile=False, chat=True)
                try:
                    open_shop(page)
                    open_task_scope(page)
                    ci = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-chat-inherit")
                    check("pw-chat-1280.inheritance_label",
                          "Наследуется общая настройка" in ci["scopeText"],
                          ci["scopeText"])
                    check("pw-chat-1280.inherit_tool_blank",
                          ci["sendMessageValue"] == "", ci["sendMessageValue"])
                    check("pw-chat-1280.inherit_tool_group_blank",
                          ci["externalReadGroupValue"] == "",
                          ci["externalReadGroupValue"])
                    check("pw-chat-1280.inherit_gates_blank",
                          ci["gates"]["read"]["value"] == ""
                          and ci["gates"]["write"]["value"] == ""
                          and ci["gates"]["read"]["options"][0]["text"] == "Наследуется",
                          ci["gates"])
                    check("pw-chat-1280.no_reset_before_override",
                          ci["hasReset"] is False, ci["hasReset"])
                    scope_common("pw-chat-1280-inherit", ci, page)
                    api_chat = scope_api("owner", True).json()
                    ctools = {t["name"]: t for t in api_chat["catalog"]["tools"]}
                    check("pw-chat-1280.api_effective_inherits",
                          ctools["send_message"]["effective_state"] == "deny"
                          and ctools["send_message"]["global_state"] == "deny"
                          and ctools["send_message"]["chat_state"] is None
                          and api_chat["scope"]["has_chat_override"] is False,
                          {"tool": ctools["send_message"], "scope": api_chat["scope"]})

                    # Chat-scope disabled global-only parameters explain why and stay
                    # locked; read/write gates, critical markers and keys-hidden hold.
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    page.locator('[data-shop-task-scope-search]').fill("models.llm_model_name")
                    page.wait_for_timeout(300)
                    cg = page.evaluate(JS_SCOPE)
                    gp = cg["globalOnlyParam"]
                    shot(page, "pw-owner-1280-task-scope-chat-global-only-disabled")
                    check("pw-chat-1280.global_only_write_disabled",
                          gp is not None and gp["readDisabled"] is False
                          and gp["writeDisabled"] is True, gp)
                    check("pw-chat-1280.global_only_scope_note_visible",
                          gp is not None and GLOBAL_ONLY_NOTE in gp["notes"]
                          and GLOBAL_ONLY_NOTE in gp["text"]
                          and gp["writeTitle"] == GLOBAL_ONLY_NOTE
                          and gp["writeAriaDescribedby"] in gp["noteIds"],
                          gp)
                    check("pw-chat-1280.global_only_key_hidden_description",
                          gp is not None and gp["keyInText"] is False
                          and "models.llm_model_name" not in gp["text"]
                          and param_desc.get("models.llm_model_name")
                          and param_desc["models.llm_model_name"] in gp["text"],
                          gp)
                    check("pw-chat-1280.global_only_no_overflow",
                          cg["docOverflow"] <= 2 and cg["panelOverflow"] <= 1
                          and not cg["clippedButtons"] and not cg["clippedSelects"],
                          cg)

                    page.locator('[data-shop-task-scope-search]').fill("random.primary_provider")
                    page.wait_for_timeout(300)
                    rg = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-chat-random-global-only")
                    rp = rg["randomGlobalOnlyParam"]
                    check("pw-chat-1280.random_global_only_note",
                          rp is not None and rp["writeDisabled"] is True
                          and GLOBAL_ONLY_NOTE in rp["notes"]
                          and GLOBAL_ONLY_NOTE in rp["text"]
                          and rp["writeTitle"] == GLOBAL_ONLY_NOTE
                          and rp["writeAriaDescribedby"] in rp["noteIds"]
                          and rp["keyInText"] is False,
                          rp)

                    page.locator('[data-shop-task-scope-search]').fill("flags.summary_enabled")
                    page.wait_for_timeout(300)
                    ip = page.evaluate(JS_SCOPE)["individualParam"]
                    check("pw-chat-1280.per_chat_param_editable_without_note",
                          ip is not None and ip["readDisabled"] is False
                          and ip["writeDisabled"] is False
                          and not ip["notes"] and not ip["writeTitle"]
                          and not ip["writeAriaDescribedby"]
                          and ip["keyInText"] is False,
                          ip)

                    page.locator('[data-shop-task-scope-search]').fill("llm_api_key")
                    page.wait_for_timeout(300)
                    cc = page.evaluate(JS_SCOPE)
                    cp = cc["criticalParam"]
                    check("pw-chat-1280.critical_param_still_locked",
                          cp is not None and cp["readDisabled"] is True
                          and cp["writeDisabled"] is True
                          and "Недоступно в поручениях." in cp["text"]
                          and "Недоступно в поручениях." in cp["notes"]
                          and cp["keyInText"] is False
                          and "keys.llm_api_key" not in cp["text"],
                          cp)
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(200)
                    grp = page.evaluate(JS_SCOPE)
                    mmg = grp["modelsMainGroup"]
                    mrg = grp["memoryRandomGroup"]
                    sgrp = grp["summaryParamGroup"]
                    page.locator('[data-shop-task-scope-param-group="models_main"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(250)
                    shot(page, "pw-owner-1280-task-scope-chat-models-main-group", full_page=False)
                    page.locator('[data-shop-task-scope-param-group="memory_random"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(250)
                    shot(page, "pw-owner-1280-task-scope-chat-memory-random-group", full_page=False)
                    check("pw-chat-1280.models_main_group_blocked_note",
                          mmg is not None and mmg["writeDisabled"] is True
                          and mmg["writeValue"] == ""
                          and mmg["notes"] == [CHAT_GROUP_ONLY_NOTE]
                          and mmg["writeTitle"] == CHAT_GROUP_ONLY_NOTE
                          and CHAT_GROUP_ONLY_NOTE in mmg["text"],
                          mmg)
                    check("pw-chat-1280.memory_random_group_mixed_note",
                          mrg is not None and mrg["writeDisabled"] is False
                          and mrg["notes"] == [CHAT_GROUP_MIXED_NOTE]
                          and mrg["writeTitle"] == CHAT_GROUP_MIXED_NOTE
                          and CHAT_GROUP_MIXED_NOTE in mrg["text"],
                          mrg)
                    check("pw-chat-1280.all_perchat_group_no_note",
                          sgrp is not None and sgrp["writeDisabled"] is False
                          and not sgrp["notes"] and not sgrp["writeTitle"], sgrp)
                    check("pw-chat-1280.group_controls_no_overflow",
                          grp["docOverflow"] <= 2 and grp["panelOverflow"] <= 1
                          and not grp["clippedButtons"]
                          and not grp["clippedSelects"], grp)

                    # Local overrides
                    page.locator('[data-shop-task-scope-tab="tools"]').click()
                    page.wait_for_timeout(250)
                    page.locator('[data-shop-task-scope-tool="send_message"] select').select_option("allow")
                    page.locator('[data-shop-task-scope-tool-group="external_read"] select').select_option("deny")
                    page.locator('[data-shop-task-scope-gate="read"]').select_option("deny")
                    page.locator('[data-shop-task-scope-gate="write"]').select_option("allow")
                    page.wait_for_timeout(120)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    page.locator('[data-shop-task-scope-search]').fill("flags.summary_enabled")
                    page.wait_for_timeout(300)
                    page.locator(
                        '[data-shop-task-scope-param="flags.summary_enabled"] '
                        'select[data-shop-task-scope-param-read]').select_option("deny")
                    page.locator(
                        '[data-shop-task-scope-param="flags.summary_enabled"] '
                        'select[data-shop-task-scope-param-write]').select_option("allow")
                    page.wait_for_timeout(120)
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(250)
                    page.locator(
                        '[data-shop-task-scope-param-group="flags_module_summary"] '
                        'select[data-shop-task-scope-param-group-write]').select_option("allow")
                    page.locator(
                        '[data-shop-task-scope-param-group="memory_random"] '
                        'select[data-shop-task-scope-param-group-write]').select_option("allow")
                    page.wait_for_timeout(120)
                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(250)
                    page.locator(
                        '[data-shop-task-scope-module="summary"] '
                        'select[data-shop-task-scope-module-write]').select_option("allow")
                    page.locator(
                        '[data-shop-task-scope-module-area="autonomy"] '
                        'select[data-shop-task-scope-module-area-write]').select_option("deny")
                    page.wait_for_timeout(120)
                    saved = save_editor(page)
                    check("pw-chat-1280.save_notice",
                          saved["notice"] == "Настройки сохранены.", saved)
                    shot(page, "pw-owner-1280-task-scope-chat-saved-notice")
                    state = visual_state()
                    chat_doc = state["chat_overrides"].get(CHAT) or {}
                    chat_over_map = chat_doc.get("overrides") or {}
                    chat_policy = chat_over_map.get(SETTING_KEY)
                    check("pw-chat-1280.override_saved",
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
                    check("pw-chat-1280.scope_only_no_pricing_override",
                          "shop.products.task.enabled" not in chat_over_map,
                          list(chat_over_map.keys()))
                    api_chat2 = scope_api("owner", True).json()
                    ctools2 = {t["name"]: t for t in api_chat2["catalog"]["tools"]}
                    cgroups2 = {g["id"]: g for g in api_chat2["catalog"]["tool_groups"]}
                    cparams2 = {p["key"]: p for p in api_chat2["catalog"]["params"]}
                    cmods2 = {m["id"]: m for m in api_chat2["catalog"]["modules"]}
                    careas2 = {a["id"]: a for a in api_chat2["catalog"]["module_areas"]}
                    cpgroups2 = {g["id"]: g for g in api_chat2["catalog"]["param_groups"]}
                    check("pw-chat-1280.api_f1_group_truth",
                          cparams2["models.llm_model_name"]["effective_write"] == "deny"
                          and cparams2["models.llm_model_name"]["effective_write_reason"] == "not_per_chat"
                          and cparams2["random.primary_provider"]["effective_write"] == "deny"
                          and cparams2["random.primary_provider"]["effective_write_reason"] == "not_per_chat"
                          and cparams2["memory.random_uses_conversation_variant"]["effective_write"] == "allow"
                          and cpgroups2["models_main"]["chat_write_available"] is False
                          and cpgroups2["models_main"]["chat_write_mixed"] is False
                          and cpgroups2["models_main"]["effective_write"] == "deny"
                          and cpgroups2["memory_random"]["chat_write_available"] is True
                          and cpgroups2["memory_random"]["chat_write_mixed"] is True
                          and cpgroups2["memory_random"]["effective_write"] == "mixed",
                          {"models": cparams2["models.llm_model_name"],
                           "random": cparams2["random.primary_provider"],
                           "memory": cparams2["memory.random_uses_conversation_variant"],
                           "groups": {k: cpgroups2.get(k) for k in ("models_main", "memory_random")}})
                    check("pw-chat-1280.api_override_effective",
                          ctools2["send_message"]["effective_state"] == "allow"
                          and ctools2["send_message"]["global_state"] == "deny"
                          and ctools2["send_message"]["chat_state"] == "allow"
                          and cgroups2["external_read"]["effective_state"] == "deny"
                          and cgroups2["external_read"]["global_state"] == "allow"
                          and cgroups2["external_read"]["chat_state"] == "deny"
                          and cparams2["flags.summary_enabled"]["effective_read"] == "deny"
                          and cparams2["flags.summary_enabled"]["global_read"] == "allow"
                          and cparams2["flags.summary_enabled"]["effective_write"] == "allow"
                          and cparams2["flags.summary_enabled"]["global_write"] == "deny"
                          and cmods2["summary"]["effective_write"] == "allow"
                          and cmods2["summary"]["global_write"] == "deny"
                          and careas2["autonomy"]["effective_write"] == "deny"
                          and careas2["autonomy"]["global_write"] == "allow"
                          and careas2["autonomy"]["chat_write"] == "deny",
                          {"tool": ctools2["send_message"],
                           "group": cgroups2["external_read"],
                           "param": cparams2["flags.summary_enabled"],
                           "module": cmods2["summary"],
                           "area": careas2["autonomy"]})
                    check("pw-chat-1280.api_gates_override",
                          api_chat2["policy"]["gates"]["read_access"]["effective"] == "deny"
                          and api_chat2["policy"]["gates"]["read_access"]["global"] == "allow"
                          and api_chat2["policy"]["gates"]["read_access"]["chat"] == "deny"
                          and api_chat2["policy"]["gates"]["write_access"]["effective"] == "allow"
                          and api_chat2["policy"]["gates"]["write_access"]["global"] == "allow"
                          and api_chat2["policy"]["gates"]["write_access"]["chat"] == "allow",
                          api_chat2["policy"]["gates"])
                    check("pw-chat-1280.api_read_gate_denies_effective_read",
                          cparams2["models.llm_model_name"]["effective_read"] == "deny"
                          and cparams2["models.llm_model_name"]["effective_read_reason"] == "read_access_denied"
                          and cparams2["models.llm_model_name"]["global_read"] == "allow",
                          cparams2["models.llm_model_name"])
                    api_gl = scope_api("owner", False).json()
                    gtools = {t["name"]: t for t in api_gl["catalog"]["tools"]}
                    gpg = {g["id"]: g for g in api_gl["catalog"]["param_groups"]}
                    gmods = {m["id"]: m for m in api_gl["catalog"]["modules"]}
                    check("pw-chat-1280.global_unchanged",
                          gtools["send_message"]["effective_state"] == "deny"
                          and gpg["flags_module_summary"]["effective_write"] == "deny"
                          and gmods["summary"]["effective_write"] == "deny"
                          and api_gl["policy"]["gates"]["write_access"]["effective"] == "allow"
                          and "chat_override" not in api_gl["policy"]["gates"]["write_access"],
                          {"tool": gtools["send_message"],
                           "gates": api_gl["policy"]["gates"]})

                    # Reopen, reload, reset override
                    open_task_scope(page)
                    co = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-chat-override")
                    check("pw-chat-1280.reopen_override_label",
                          "Настройка этого чата" in co["scopeText"], co["scopeText"])
                    check("pw-chat-1280.reopen_reset_visible",
                          co["hasReset"] is True, co["hasReset"])
                    check("pw-chat-1280.reopen_tool_override",
                          co["sendMessageValue"] == "allow", co["sendMessageValue"])
                    check("pw-chat-1280.reopen_gates_override",
                          co["gates"]["read"]["value"] == "deny"
                          and co["gates"]["write"]["value"] == "allow", co["gates"])
                    scope_common("pw-chat-1280-override", co, page)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    cop = page.evaluate(JS_SCOPE)
                    check("pw-chat-1280.reopen_group_controls",
                          cop["modelsMainGroup"]["writeDisabled"] is True
                          and cop["modelsMainGroup"]["writeValue"] == ""
                          and CHAT_GROUP_ONLY_NOTE in cop["modelsMainGroup"]["notes"]
                          and cop["memoryRandomGroup"]["writeValue"] == "allow"
                          and CHAT_GROUP_MIXED_NOTE in cop["memoryRandomGroup"]["notes"],
                          {"models": cop["modelsMainGroup"],
                           "memory": cop["memoryRandomGroup"]})
                    close_editor(page)

                    reload_shop(page, chat=True)
                    open_task_scope(page)
                    cr = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-chat-reload")
                    check("pw-chat-1280.reload_override_persisted",
                          cr["sendMessageValue"] == "allow"
                          and cr["hasReset"] is True, cr)
                    scope_common("pw-chat-1280-reload", cr, page)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    crp = page.evaluate(JS_SCOPE)
                    check("pw-chat-1280.reload_group_controls",
                          crp["modelsMainGroup"]["writeDisabled"] is True
                          and crp["modelsMainGroup"]["writeValue"] == ""
                          and CHAT_GROUP_ONLY_NOTE in crp["modelsMainGroup"]["notes"]
                          and crp["memoryRandomGroup"]["writeValue"] == "allow"
                          and CHAT_GROUP_MIXED_NOTE in crp["memoryRandomGroup"]["notes"],
                          {"models": crp["modelsMainGroup"],
                           "memory": crp["memoryRandomGroup"]})
                    api_gl_before = scope_api("owner", False).json()
                    close_editor(page)
                    # F1: API-saved chat group allow for an all-global-only group must
                    # stay truthful in UI/API and never leak into global scope.
                    r = httpx.post(BASE + "/api/shop/admin/catalog/task",
                                   headers=headers("owner", True),
                                   json={"task_scope": {
                                       "version": 1,
                                       "param_groups_write": {
                                           "models_main": "allow",
                                           "memory_random": "allow"}}},
                                   timeout=20)
                    check("pw-chat-1280.f1_api_saved_group_allow",
                          r.status_code == 200, {"status": r.status_code,
                                                 "body": r.text[:400]})
                    reload_shop(page, chat=True)
                    open_task_scope(page)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(300)
                    f1s = page.evaluate(JS_SCOPE)
                    page.locator('[data-shop-task-scope-param-group="models_main"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(250)
                    shot(page, "pw-owner-1280-task-scope-chat-models-main-allow-saved", full_page=False)
                    page.locator('[data-shop-task-scope-param-group="memory_random"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(250)
                    shot(page, "pw-owner-1280-task-scope-chat-memory-random-allow-saved", full_page=False)
                    check("pw-chat-1280.f1_saved_group_ui_truthful",
                          f1s["modelsMainGroup"]["writeDisabled"] is True
                          and f1s["modelsMainGroup"]["writeValue"] == ""
                          and f1s["modelsMainGroup"]["writeTitle"] == CHAT_GROUP_ONLY_NOTE
                          and f1s["modelsMainGroup"]["notes"] == [CHAT_GROUP_ONLY_NOTE]
                          and f1s["memoryRandomGroup"]["writeDisabled"] is False
                          and f1s["memoryRandomGroup"]["writeValue"] == "allow"
                          and CHAT_GROUP_MIXED_NOTE in f1s["memoryRandomGroup"]["notes"],
                          {"models": f1s["modelsMainGroup"],
                           "memory": f1s["memoryRandomGroup"]})
                    state = visual_state()
                    f1_policy = ((state["chat_overrides"].get(CHAT) or {})
                                 .get("overrides") or {}).get(SETTING_KEY)
                    check("pw-chat-1280.f1_policy_stored_allow",
                          (f1_policy or {}).get("param_groups_write", {}).get("models_main") == "allow"
                          and (f1_policy or {}).get("param_groups_write", {}).get("memory_random") == "allow",
                          f1_policy)
                    api_f1 = scope_api("owner", True).json()
                    f1params = {p["key"]: p for p in api_f1["catalog"]["params"]}
                    f1groups = {g["id"]: g for g in api_f1["catalog"]["param_groups"]}
                    check("pw-chat-1280.f1_effective_truthful",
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
                           "groups": {k: f1groups.get(k) for k in (
                               "models_main", "memory_random")}})
                    api_gl_after = scope_api("owner", False).json()
                    check("pw-chat-1280.f1_no_global_leak",
                          api_gl_after["policy"]["global"] == api_gl_before["policy"]["global"]
                          and api_gl_after["catalog"]["param_groups"] == api_gl_before["catalog"]["param_groups"]
                          and api_gl_after["catalog"]["params"] == api_gl_before["catalog"]["params"],
                          {"before": api_gl_before["policy"]["global"],
                           "after": api_gl_after["policy"]["global"]})
                    page.locator("[data-shop-task-scope-reset]").click()
                    page.wait_for_timeout(200)
                    saved = save_editor(page)
                    check("pw-chat-1280.reset_save_notice",
                          saved["notice"] == "Настройки сохранены.", saved)
                    state = visual_state()
                    chat_over_map2 = ((state["chat_overrides"].get(CHAT) or {})
                                      .get("overrides") or {})
                    check("pw-chat-1280.reset_removed_override",
                          SETTING_KEY not in chat_over_map2, list(chat_over_map2.keys()))
                    api_chat3 = scope_api("owner", True).json()
                    ctools3 = {t["name"]: t for t in api_chat3["catalog"]["tools"]}
                    cparams3 = {p["key"]: p for p in api_chat3["catalog"]["params"]}
                    cgroups3 = {g["id"]: g for g in api_chat3["catalog"]["param_groups"]}
                    check("pw-chat-1280.reset_effective_inherits_global",
                          ctools3["send_message"]["effective_state"] == "deny"
                          and ctools3["send_message"]["chat_state"] is None
                          and api_chat3["scope"]["has_chat_override"] is False
                          and cparams3["models.llm_model_name"]["effective_write"] == "deny"
                          and cparams3["models.llm_model_name"]["effective_write_reason"] == "not_per_chat"
                          and cparams3["random.primary_provider"]["effective_write"] == "deny"
                          and cparams3["memory.random_uses_conversation_variant"]["effective_write"] == "allow"
                          and cgroups3["models_main"]["chat_write_available"] is False
                          and cgroups3["memory_random"]["chat_write_mixed"] is True,
                          {"tool": ctools3["send_message"],
                           "scope": api_chat3["scope"],
                           "params": {k: cparams3.get(k) for k in (
                               "models.llm_model_name", "random.primary_provider",
                               "memory.random_uses_conversation_variant")},
                           "groups": {k: cgroups3.get(k) for k in (
                               "models_main", "memory_random")}})
                    open_task_scope(page)
                    crs = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-chat-reset")
                    check("pw-chat-1280.reset_ui_inherited",
                          "Наследуется общая настройка" in crs["scopeText"]
                          and crs["hasReset"] is False
                          and crs["sendMessageValue"] == "",
                          crs)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    crsp = page.evaluate(JS_SCOPE)
                    check("pw-chat-1280.reset_group_controls",
                          crsp["modelsMainGroup"]["writeDisabled"] is True
                          and crsp["modelsMainGroup"]["writeValue"] == ""
                          and CHAT_GROUP_ONLY_NOTE in crsp["modelsMainGroup"]["notes"]
                          and crsp["memoryRandomGroup"]["writeDisabled"] is False
                          and crsp["memoryRandomGroup"]["writeValue"] == ""
                          and CHAT_GROUP_MIXED_NOTE in crsp["memoryRandomGroup"]["notes"],
                          {"models": crsp["modelsMainGroup"],
                           "memory": crsp["memoryRandomGroup"]})
                    close_editor(page)
                finally:
                    ctx.close()

                # ── 3. Owner mobile 390 / narrow 320: layouts, controls, save ──
                for width, height in ((390, 844), (320, 640)):
                    ctx, page = boot_context(
                        browser, who="owner", width=width, height=height,
                        mobile=True, chat=False)
                    try:
                        open_shop(page)
                        open_task_scope(page)
                        sc = page.evaluate(JS_SCOPE)
                        shot(page, f"pw-owner-{width}-task-scope-tools")
                        scope_common(f"pw-global-{width}", sc, page)
                        page.locator("[data-shop-task-scope-tools]").scroll_into_view_if_needed()
                        page.wait_for_timeout(250)
                        shot(page, f"pw-owner-{width}-task-scope-tools-visible", full_page=False)
                        page.locator('[data-shop-task-scope-tab="params"]').click()
                        page.wait_for_timeout(300)
                        sp = page.evaluate(JS_SCOPE)
                        check(f"pw-global-{width}.param_groups_loaded",
                              sp["paramGroups"] >= 100, sp["paramGroups"])
                        page.locator('[data-shop-task-scope-search]').fill("models.llm_model_name")
                        page.wait_for_timeout(300)
                        mgp = page.evaluate(JS_SCOPE)["globalOnlyParam"]
                        check(f"pw-global-{width}.global_only_key_hidden_editable",
                              mgp is not None and mgp["keyInText"] is False
                              and mgp["writeDisabled"] is False
                              and not mgp["notes"], mgp)
                        page.locator('[data-shop-task-scope-search]').fill("zzzz_empty_mobile")
                        page.wait_for_timeout(300)
                        mempty = page.evaluate(JS_SCOPE)
                        shot(page, f"pw-owner-{width}-task-scope-params-empty-search")
                        check(f"pw-global-{width}.empty_search_params",
                              any(e["visible"] and e["role"] == "status"
                                  and e["text"] == "Ничего не найдено"
                                  for e in mempty["emptyStates"])
                              and mempty["docOverflow"] <= 2,
                              mempty)
                        page.locator('[data-shop-task-scope-search]').fill("")
                        page.wait_for_timeout(250)
                        page.locator("[data-shop-task-scope-params]").scroll_into_view_if_needed()
                        page.wait_for_timeout(250)
                        shot(page, f"pw-owner-{width}-task-scope-params-visible", full_page=False)
                        # Long list scroll to bottom + sticky footer visible.
                        scroll_info = page.evaluate(
                            "(() => { const r=document.querySelector('[data-shop-task-scope]');"
                            " const p=r.closest('.shop-modal__panel');"
                            " const b=p.querySelector('.shop-modal__body');"
                            " if (!b) return null; b.scrollTop = b.scrollHeight;"
                            " const s=document.querySelector('[data-shop-admin-save]');"
                            " const c=document.querySelector('[data-shop-admin-cancel]');"
                            " const sr=s? s.getBoundingClientRect():null;"
                            " const cr=c? c.getBoundingClientRect():null;"
                            " return {scrollTop:b.scrollTop, scrollHeight:b.scrollHeight,"
                            "  clientHeight:b.clientHeight,"
                            "  saveVisible: !!(sr && sr.top>=-1 && sr.bottom<=window.innerHeight+1),"
                            "  cancelVisible: !!(cr && cr.top>=-1 && cr.bottom<=window.innerHeight+1)}; })()")
                        check(f"pw-global-{width}.long_list_scrollable",
                              scroll_info and scroll_info["scrollHeight"] > scroll_info["clientHeight"]
                              and scroll_info["scrollTop"] > 0,
                              scroll_info)
                        check(f"pw-global-{width}.footer_visible_at_bottom",
                              scroll_info and scroll_info["saveVisible"]
                              and scroll_info["cancelVisible"], scroll_info)
                        page.wait_for_timeout(150)
                        shot(page, f"pw-owner-{width}-task-scope-params-bottom", full_page=False)
                        page.locator('[data-shop-task-scope-tab="modules"]').click()
                        page.wait_for_timeout(300)
                        sm = page.evaluate(JS_SCOPE)
                        shot(page, f"pw-owner-{width}-task-scope-modules")
                        check(f"pw-global-{width}.critical_module_marker",
                              sm["criticalModule"] is not None
                              and sm["criticalModule"]["writeDisabled"] is True
                              and "недоступно для изменения" in sm["criticalModule"]["text"],
                              sm["criticalModule"])
                        check(f"pw-global-{width}.modules_no_overflow",
                              sm["docOverflow"] <= 2 and sm["panelOverflow"] <= 1
                              and not sm["clippedButtons"] and not sm["clippedSelects"],
                              sm)
                        close_editor(page)
                    finally:
                        ctx.close()
                # 390 chat scope override save/reload/reset
                ctx, page = boot_context(
                    browser, who="owner", width=390, height=844,
                    mobile=True, chat=True)
                try:
                    open_shop(page)
                    open_task_scope(page)
                    ci = page.evaluate(JS_SCOPE)
                    check("pw-chat-390.inheritance_label",
                          "Наследуется общая настройка" in ci["scopeText"],
                          ci["scopeText"])
                    shot(page, "pw-owner-390-task-scope-chat-inherit")
                    scope_common("pw-chat-390", ci, page)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    g390 = page.evaluate(JS_SCOPE)
                    check("pw-chat-390.group_notes",
                          g390["modelsMainGroup"]["writeDisabled"] is True
                          and CHAT_GROUP_ONLY_NOTE in g390["modelsMainGroup"]["notes"]
                          and g390["memoryRandomGroup"]["writeDisabled"] is False
                          and CHAT_GROUP_MIXED_NOTE in g390["memoryRandomGroup"]["notes"]
                          and g390["docOverflow"] <= 2
                          and g390["panelOverflow"] <= 1,
                          {"models": g390["modelsMainGroup"],
                           "memory": g390["memoryRandomGroup"]})
                    page.locator('[data-shop-task-scope-param-group="models_main"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(200)
                    shot(page, "pw-owner-390-task-scope-chat-models-main-group", full_page=False)
                    page.locator('[data-shop-task-scope-param-group="memory_random"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(200)
                    shot(page, "pw-owner-390-task-scope-chat-memory-random-group", full_page=False)
                    page.locator('[data-shop-task-scope-search]').fill("models.llm_model_name")
                    page.wait_for_timeout(300)
                    c390 = page.evaluate(JS_SCOPE)
                    c390p = c390["globalOnlyParam"]
                    shot(page, "pw-owner-390-task-scope-chat-global-only")
                    check("pw-chat-390.global_only_note_visible",
                          c390p is not None and c390p["writeDisabled"] is True
                          and GLOBAL_ONLY_NOTE in c390p["notes"]
                          and GLOBAL_ONLY_NOTE in c390p["text"]
                          and c390p["writeTitle"] == GLOBAL_ONLY_NOTE
                          and c390p["writeAriaDescribedby"] in c390p["noteIds"]
                          and c390p["keyInText"] is False
                          and c390["docOverflow"] <= 2
                          and c390["panelOverflow"] <= 1, c390p)
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(200)
                    page.locator('[data-shop-task-scope-tab="tools"]').click()
                    page.wait_for_timeout(200)
                    page.locator('[data-shop-task-scope-tool="get_parameters"] select').select_option("deny")
                    page.wait_for_timeout(150)
                    saved = save_editor(page)
                    check("pw-chat-390.save_notice",
                          saved["notice"] == "Настройки сохранены.", saved)
                    state = visual_state()
                    chat_policy = ((state["chat_overrides"].get(CHAT) or {})
                                   .get("overrides") or {}).get(SETTING_KEY)
                    check("pw-chat-390.override_saved",
                          (chat_policy or {}).get("tools", {}).get("get_parameters") == "deny",
                          chat_policy)
                    reload_shop(page, chat=True)
                    open_task_scope(page)
                    cr = page.evaluate(JS_SCOPE)
                    check("pw-chat-390.reload_persisted",
                          cr["scopeText"] and "Настройка этого чата" in cr["scopeText"]
                          and cr["hasReset"] is True, cr)
                    scope_common("pw-chat-390-reload", cr, page)
                    page.locator('[data-shop-task-scope-tool="get_parameters"] select').select_option("")
                    page.wait_for_timeout(150)
                    page.locator("[data-shop-task-scope-reset]").click()
                    page.wait_for_timeout(150)
                    saved = save_editor(page)
                    check("pw-chat-390.reset_save_notice",
                          saved["notice"] == "Настройки сохранены.", saved)
                    state = visual_state()
                    chat_over_map = ((state["chat_overrides"].get(CHAT) or {})
                                     .get("overrides") or {})
                    check("pw-chat-390.reset_removed_override",
                          SETTING_KEY not in chat_over_map, list(chat_over_map.keys()))
                finally:
                    ctx.close()
                # 320 chat scope: inheritance + global-only explanation at narrow width
                ctx, page = boot_context(
                    browser, who="owner", width=320, height=640,
                    mobile=True, chat=True)
                try:
                    open_shop(page)
                    open_task_scope(page)
                    ci = page.evaluate(JS_SCOPE)
                    check("pw-chat-320.inheritance_label",
                          "Наследуется общая настройка" in ci["scopeText"],
                          ci["scopeText"])
                    scope_common("pw-chat-320", ci, page)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    g320 = page.evaluate(JS_SCOPE)
                    check("pw-chat-320.group_notes",
                          g320["modelsMainGroup"]["writeDisabled"] is True
                          and CHAT_GROUP_ONLY_NOTE in g320["modelsMainGroup"]["notes"]
                          and g320["memoryRandomGroup"]["writeDisabled"] is False
                          and CHAT_GROUP_MIXED_NOTE in g320["memoryRandomGroup"]["notes"]
                          and g320["docOverflow"] <= 2
                          and g320["panelOverflow"] <= 1
                          and not g320["clippedButtons"]
                          and not g320["clippedSelects"],
                          {"models": g320["modelsMainGroup"],
                           "memory": g320["memoryRandomGroup"]})
                    page.locator('[data-shop-task-scope-param-group="models_main"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(200)
                    shot(page, "pw-owner-320-task-scope-chat-models-main-group", full_page=False)
                    page.locator('[data-shop-task-scope-param-group="memory_random"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(200)
                    shot(page, "pw-owner-320-task-scope-chat-memory-random-group", full_page=False)
                    page.locator('[data-shop-task-scope-search]').fill("random.primary_provider")
                    page.wait_for_timeout(300)
                    c320 = page.evaluate(JS_SCOPE)
                    rp = c320["randomGlobalOnlyParam"]
                    shot(page, "pw-owner-320-task-scope-chat-global-only")
                    check("pw-chat-320.global_only_note_visible",
                          rp is not None and rp["writeDisabled"] is True
                          and GLOBAL_ONLY_NOTE in rp["notes"]
                          and GLOBAL_ONLY_NOTE in rp["text"]
                          and rp["writeTitle"] == GLOBAL_ONLY_NOTE
                          and rp["writeAriaDescribedby"] in rp["noteIds"]
                          and rp["keyInText"] is False
                          and c320["docOverflow"] <= 2
                          and c320["panelOverflow"] <= 1
                          and not c320["clippedButtons"]
                          and not c320["clippedSelects"], rp)
                finally:
                    ctx.close()

                # ── 4. Member web/Mini App: no admin editor / API 403 ───────────
                for width, height, mobile in ((1280, 900, False),
                                              (390, 844, True),
                                              (320, 640, True)):
                    ctx, page = boot_context(
                        browser, who="member", width=width, height=height,
                        mobile=mobile, chat=True)
                    try:
                        open_shop(page)
                        store = page.evaluate(JS_STOREFRONT)
                        shot(page, f"pw-member-{width}-storefront")
                        check(f"pw-member-{width}.storefront",
                              "task" in store["keys"] and store["open"], store)
                        check(f"pw-member-{width}.no_admin_controls",
                              store["adminOpenVisible"] is False
                              and store["adminShellPresent"] is False
                              and store["editorPresent"] is False, store)
                        check(f"pw-member-{width}.no_overflow",
                              store["overflow"] <= 2, store["overflow"])
                        check(f"pw-member-{width}.no_clipped",
                              not store["clippedButtons"], store["clippedButtons"])
                        check(f"pw-member-{width}.no_error",
                              store["error"] == "", store["error"])
                    finally:
                        ctx.close()
                for chat in (False, True):
                    r = httpx.get(BASE + "/api/shop/admin/task-scope",
                                  headers=headers("member", chat), timeout=20)
                    check(f"pw-member.api_denied_{'chat' if chat else 'global'}",
                          r.status_code == 403, {"status": r.status_code, "body": r.text[:300]})
                    check(f"pw-member.api_denied_no_catalog_{'chat' if chat else 'global'}",
                          "catalog" not in r.text and "shop.task_scope.policy" not in r.text,
                          r.text[:300])
                r = httpx.post(BASE + "/api/shop/admin/catalog/task",
                               headers=headers("member", True),
                               json={"task_scope": {"version": 1}}, timeout=20)
                check("pw-member.api_save_denied",
                      r.status_code == 403, {"status": r.status_code, "body": r.text[:300]})

                # ── 5. Mini App compact /web/shop: owner+member all sizes ──────
                for role in ("owner", "member"):
                    for width, height, mobile in ((1280, 900, False),
                                                  (390, 844, True),
                                                  (320, 640, True)):
                        ctx, page = boot_context(
                            browser, who=role, width=width, height=height,
                            mobile=mobile, chat=True)
                        try:
                            open_shop(page, compact=True)
                            store = page.evaluate(JS_STOREFRONT)
                            shot(page, f"pw-miniapp-{role}-{width}-storefront")
                            check(f"pw-miniapp-{role}-{width}.compact",
                                  store["compact"] is True, store["compact"])
                            check(f"pw-miniapp-{role}-{width}.no_admin_shell",
                                  store["adminOpenVisible"] is False
                                  and store["adminShellPresent"] is False, store)
                            check(f"pw-miniapp-{role}-{width}.task_present",
                                  "task" in store["keys"], store["keys"])
                            check(f"pw-miniapp-{role}-{width}.no_overflow",
                                  store["overflow"] <= 2, store["overflow"])
                            check(f"pw-miniapp-{role}-{width}.no_clipped",
                                  not store["clippedButtons"], store["clippedButtons"])
                            check(f"pw-miniapp-{role}-{width}.no_tokens",
                                  INTERNAL_TOKEN_RE.search(store["bodyText"]) is None,
                                  store["bodyText"][:500])
                        finally:
                            ctx.close()

                # ── 6. Negative/error states: scope_invalid actual server state ─
                visual_config(set_values={SETTING_KEY: {"version": 1,
                                                         "tools": {"send_message": "maybe"}}})
                try:
                    for width, height, mobile in ((1280, 900, False),
                                                  (390, 844, True),
                                                  (320, 640, True)):
                        ctx, page = boot_context(
                            browser, who="owner", width=width, height=height,
                            mobile=mobile, chat=False)
                        try:
                            open_shop(page)
                            open_task_scope(page)
                            inv = page.evaluate(JS_SCOPE)
                            shot(page, f"pw-owner-{width}-task-scope-invalid-error")
                            check(f"pw-invalid-{width}.error_visible",
                                  inv["error"] == "Сохранённая область поручений повреждена: "
                                  "исполнение поручений остановлено до исправления.",
                                  inv["error"])
                            check(f"pw-invalid-{width}.no_controls",
                                  inv["toolCount"] == 0 and inv["paramGroups"] == 0
                                  and inv["moduleCount"] == 0, inv)
                            check(f"pw-invalid-{width}.no_overflow",
                                  inv["docOverflow"] <= 2 and inv["panelOverflow"] <= 1
                                  and not inv["clippedButtons"], inv)
                            check(f"pw-invalid-{width}.no_tokens",
                                  INTERNAL_TOKEN_RE.search(inv["text"]) is None,
                                  inv["text"][:500])
                            close_editor(page)
                        finally:
                            ctx.close()
                finally:
                    visual_config(delete=[SETTING_KEY])

                # ── 7. API 422/403 safe feedback (server direct + UI rendered) ─
                r = httpx.post(BASE + "/api/shop/admin/catalog/task",
                               headers=headers("owner", True),
                               json={"task_scope": {"version": 1,
                                                    "tools": {"send_message": "maybe"}}},
                               timeout=20)
                check("pw-api.422_invalid_policy",
                      r.status_code == 422
                      and isinstance(r.json().get("detail"), dict)
                      and r.json()["detail"].get("code") == "task_scope_invalid"
                      and "message" in r.json()["detail"],
                      {"status": r.status_code, "body": r.text[:400]})
                check("pw-api.422_no_raw_stack",
                      "Traceback" not in r.text and "ScopeConfigError" not in r.text,
                      r.text[:400])
                r2 = httpx.post(BASE + "/api/shop/admin/catalog/personality",
                                headers=headers("owner", True),
                                json={"task_scope": {"version": 1}}, timeout=20)
                check("pw-api.422_wrong_product",
                      r2.status_code == 422
                      and r2.json().get("detail", {}).get("code") == "task_scope_invalid",
                      {"status": r2.status_code, "body": r2.text[:400]})

                for label, status, detail in (
                        ("422", 422, {"detail": {"code": "task_scope_invalid",
                                                 "message": "Некорректная область поручений."}}),
                        ("403", 403, {"detail": "Недостаточно прав для записи этой области."})):
                    ctx, page = boot_context(
                        browser, who="owner", width=1280, height=900,
                        mobile=False, chat=False)
                    try:
                        open_shop(page)
                        open_task_scope(page)
                        def _make_fail(_status=status, _detail=detail):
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
                        page.wait_for_timeout(200)
                        ed = page.evaluate(JS_EDITOR)
                        sc_err = page.evaluate(JS_SCOPE)
                        shot(page, f"pw-owner-1280-task-scope-save-{label}-error")
                        expected = detail["detail"] if isinstance(detail["detail"], str) \
                            else detail["detail"]["message"]
                        check(f"pw-save-{label}.safe_message",
                              ed["error"] == expected, ed)
                        check(f"pw-save-{label}.editor_stays_open_and_draft_kept",
                              ed["open"] is True and sc_err["sendMessageValue"] == "deny",
                              {"open": ed["open"], "value": sc_err["sendMessageValue"]})
                        check(f"pw-save-{label}.no_raw_json_or_tokens",
                              "task_scope_invalid" not in ed["error"]
                              and "{" not in ed["error"]
                              and INTERNAL_TOKEN_RE.search(ed["text"]) is None,
                              ed["text"][:500])
                        check(f"pw-save-{label}.no_overflow",
                              ed["overflow"] <= 2 and ed["panelOverflow"] <= 1
                              and ed["panelOverflow"] <= 1
                              and not ed["clippedButtons"], ed)
                        page.unroute("**/api/shop/**")
                    finally:
                        ctx.close()

                # ── 8. Task price truthfulness / unavailable states (fix round) ─
                def orders_count(role: str) -> int:
                    r = httpx.get(BASE + "/api/shop/orders",
                                  headers=headers(role, True), timeout=20)
                    return len((r.json() or {}).get("orders") or [])

                def assert_price_blocked_api(label: str, role: str) -> dict:
                    cat = httpx.get(BASE + "/api/shop/catalog",
                                    headers=headers(role, True), timeout=20).json()
                    t = next(p for p in cat["products"] if p["key"] == "task")
                    check(f"pw-{label}.{role}.catalog_invalid_price",
                          t.get("price_state") == "invalid"
                          and t.get("price_xtr") is None
                          and t.get("privilege_label") == ""
                          and t.get("payable_price_xtr") is None
                          and t.get("purchasable") is False
                          and t.get("storefront_price_label") == "Недоступно"
                          and (t.get("availability") or {}).get("state") == "not_configured"
                          and "invalid_price" in ((t.get("availability") or {}).get("reasons") or []),
                          t)
                    before = orders_count(role)
                    resp = httpx.post(
                        BASE + "/api/shop/checkout", headers=headers(role, True),
                        json={"product_key": "task",
                              "target": {"text": "Напомни полить цветы"},
                              "kind": "user"}, timeout=20)
                    body = resp.json() if resp.status_code == 200 else {}
                    check(f"pw-{label}.{role}.checkout_refused",
                          resp.status_code == 200
                          and body.get("status") == "not_configured"
                          and body.get("reason") == "invalid_price",
                          {"status": resp.status_code, "body": body})
                    check(f"pw-{label}.{role}.no_order_created",
                          orders_count(role) == before, orders_count(role))
                    return t

                def assert_price_blocked_ui(label: str, role: str,
                                            width: int, height: int, mobile: bool,
                                            shoot: bool = False) -> None:
                    name = f"pw-{label}-{role}-{width}"
                    ctx, page = boot_context(
                        browser, who=role, width=width, height=height,
                        mobile=mobile, chat=True)
                    try:
                        open_shop(page)
                        store = page.evaluate(JS_STOREFRONT)
                        card = next(c for c in store["cards"] if c["key"] == "task")
                        check(f"{name}.card_truthful",
                              card["price"] == "Недоступно"
                              and card["privilege"] == ""
                              and "Для вас бесплатно" not in card["text"]
                              and TASK_PRICE_ERROR in card["text"],
                              card)
                        check(f"{name}.store_no_overflow",
                              store["overflow"] <= 2
                              and not store["clippedButtons"], store)
                        check(f"{name}.store_no_tokens",
                              INTERNAL_TOKEN_RE.search(store["bodyText"]) is None,
                              store["bodyText"][:500])
                        page.locator('[data-shop-product="task"]').click()
                        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                        page.wait_for_timeout(300)
                        m = page.evaluate(JS_CHECKOUT)
                        if shoot:
                            shot(page, f"pw-{label}-{role}-{width}-task-checkout")
                        check(f"{name}.checkout_reason_truthful",
                              m["confirmDisabled"] is True
                              and m["confirmText"] == "Покупка недоступна"
                              and TASK_PRICE_ERROR in m["text"]
                              and "Для вас бесплатно" not in m["text"]
                              and "Бесплатно" not in m["text"],
                              m)
                        check(f"{name}.checkout_no_overflow",
                              m["docOverflow"] <= 2 and m["panelOverflow"] <= 1
                              and not m["clippedButtons"]
                              and INTERNAL_TOKEN_RE.search(m["text"]) is None,
                              m)
                        page.locator("[data-shop-checkout] .shop-modal__close").click()
                        page.wait_for_timeout(200)
                        if width in (390, 320):
                            open_shop(page, compact=True)
                            s2 = page.evaluate(JS_STOREFRONT)
                            c2 = next(c for c in s2["cards"] if c["key"] == "task")
                            check(f"{name}.miniapp_card_truthful",
                                  c2["price"] == "Недоступно"
                                  and c2["privilege"] == ""
                                  and "Для вас бесплатно" not in c2["text"]
                                  and TASK_PRICE_ERROR in c2["text"], c2)
                            check(f"{name}.miniapp_no_admin",
                                  s2["adminOpenVisible"] is False
                                  and s2["adminShellPresent"] is False, s2)
                            page.locator('[data-shop-product="task"]').click()
                            page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                            page.wait_for_timeout(300)
                            m2 = page.evaluate(JS_CHECKOUT)
                            check(f"{name}.miniapp_checkout_refused",
                                  m2["confirmDisabled"] is True
                                  and m2["confirmText"] == "Покупка недоступна"
                                  and TASK_PRICE_ERROR in m2["text"]
                                  and "Для вас бесплатно" not in m2["text"]
                                  and m2["docOverflow"] <= 2
                                  and not m2["clippedButtons"], m2)
                            if shoot and width == 390:
                                shot(page, f"pw-{label}-miniapp-{role}-{width}-task-checkout")
                    finally:
                        ctx.close()

                # 8a. Missing required task price — owner and member identical error
                visual_config(delete=["shop.products.task.price_xtr"])
                try:
                    cats = {role: assert_price_blocked_api("missing", role)
                            for role in ("owner", "member")}
                    check("pw-missing.owner_member_catalog_parity",
                          {k: cats["owner"].get(k) for k in (
                              "price_state", "price_xtr", "storefront_price_label",
                              "privilege_label", "payable_price_xtr", "purchasable")}
                          == {k: cats["member"].get(k) for k in (
                              "price_state", "price_xtr", "storefront_price_label",
                              "privilege_label", "payable_price_xtr", "purchasable")},
                          cats)
                    for role in ("owner", "member"):
                        for width, height, mobile in ((1280, 900, False),
                                                      (390, 844, True),
                                                      (320, 640, True)):
                            assert_price_blocked_ui(
                                "missing", role, width, height, mobile,
                                shoot=True)
                finally:
                    visual_config(set_values={"shop.products.task.price_xtr": 500})

                # 8b. Invalid required task price ("abc") — same truthful refusal
                visual_config(set_values={"shop.products.task.price_xtr": "abc"})
                try:
                    cats = {role: assert_price_blocked_api("invalid", role)
                            for role in ("owner", "member")}
                    check("pw-invalid-price.owner_member_catalog_parity",
                          {k: cats["owner"].get(k) for k in (
                              "price_state", "price_xtr", "storefront_price_label",
                              "privilege_label", "payable_price_xtr", "purchasable")}
                          == {k: cats["member"].get(k) for k in (
                              "price_state", "price_xtr", "storefront_price_label",
                              "privilege_label", "payable_price_xtr", "purchasable")},
                          cats)
                    for role in ("owner", "member"):
                        for width, height, mobile in ((1280, 900, False),
                                                      (390, 844, True),
                                                      (320, 640, True)):
                            shoot = (width == 1280 or
                                     (role == "member" and width == 390) or
                                     (role == "owner" and width == 320))
                            assert_price_blocked_ui(
                                "invalid-price", role, width, height, mobile,
                                shoot=shoot)
                finally:
                    visual_config(set_values={"shop.products.task.price_xtr": 500})

                # 8c. Explicit 0 free for everyone (no owner-free privilege note)
                visual_config(set_values={"shop.products.task.price_xtr": 0})
                try:
                    for role in ("owner", "member"):
                        cat = httpx.get(BASE + "/api/shop/catalog",
                                        headers=headers(role, True), timeout=20).json()
                        t = next(p for p in cat["products"] if p["key"] == "task")
                        check(f"pw-zero.{role}.catalog_free",
                              t.get("price_state") == "configured"
                              and t.get("price_xtr") == 0
                              and t.get("storefront_price_label") == "Бесплатно"
                              and t.get("privilege_label") == ""
                              and t.get("payable_price_xtr") == 0
                              and t.get("purchasable") is True, t)
                    for role in ("owner", "member"):
                        for width, height, mobile in ((1280, 900, False),
                                                      (390, 844, True),
                                                      (320, 640, True)):
                            name = f"pw-zero-{role}-{width}"
                            ctx, page = boot_context(
                                browser, who=role, width=width, height=height,
                                mobile=mobile, chat=True)
                            try:
                                open_shop(page)
                                store = page.evaluate(JS_STOREFRONT)
                                card = next(c for c in store["cards"]
                                            if c["key"] == "task")
                                check(f"{name}.card_free",
                                      card["price"] == "Бесплатно"
                                      and card["privilege"] == ""
                                      and "Для вас бесплатно" not in card["text"],
                                      card)
                                page.locator('[data-shop-product="task"]').click()
                                page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                                page.wait_for_timeout(250)
                                m = page.evaluate(JS_CHECKOUT)
                                check(f"{name}.checkout_free_no_privilege",
                                      "Бесплатно" in m["text"]
                                      and "Для вас бесплатно" not in m["text"]
                                      and TASK_PRICE_ERROR not in m["text"], m)
                                page.locator("[data-shop-task-text]").fill(
                                    "Напомни полить цветы")
                                page.wait_for_timeout(250)
                                m2 = page.evaluate(JS_CHECKOUT)
                                if (width == 1280) or (role == "owner" and width == 320) or \
                                        (role == "member" and width == 390):
                                    shot(page, f"pw-zero-{role}-{width}-task-checkout")
                                check(f"{name}.cta_enabled_free",
                                      m2["confirmDisabled"] is False
                                      and m2["confirmText"] == "Запустить поручение",
                                      m2)
                                check(f"{name}.no_overflow",
                                      m2["docOverflow"] <= 2
                                      and m2["panelOverflow"] <= 1
                                      and not m2["clippedButtons"]
                                      and INTERNAL_TOKEN_RE.search(m2["text"]) is None,
                                      m2)
                                page.locator("[data-shop-checkout] .shop-modal__close").click()
                                page.wait_for_timeout(200)
                                if width == 390:
                                    open_shop(page, compact=True)
                                    s2 = page.evaluate(JS_STOREFRONT)
                                    c2 = next(c for c in s2["cards"]
                                              if c["key"] == "task")
                                    check(f"{name}.miniapp_card_free",
                                          c2["price"] == "Бесплатно"
                                          and "Для вас бесплатно" not in c2["text"], c2)
                                    page.locator('[data-shop-product="task"]').click()
                                    page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                                    page.wait_for_timeout(200)
                                    page.locator("[data-shop-task-text]").fill(
                                        "Напомни полить цветы")
                                    page.wait_for_timeout(200)
                                    m3 = page.evaluate(JS_CHECKOUT)
                                    check(f"{name}.miniapp_cta_enabled_free",
                                          m3["confirmDisabled"] is False
                                          and m3["confirmText"] == "Запустить поручение",
                                          m3)
                            finally:
                                ctx.close()
                finally:
                    visual_config(set_values={"shop.products.task.price_xtr": 500})

                # 8d. Valid paid price: owner shows real price + «Для вас бесплатно»
                cats = {}
                for role in ("owner", "member"):
                    cat = httpx.get(BASE + "/api/shop/catalog",
                                    headers=headers(role, True), timeout=20).json()
                    t = next(p for p in cat["products"] if p["key"] == "task")
                    cats[role] = t
                    expected_priv = "Для вас бесплатно" if role == "owner" else ""
                    check(f"pw-paid.{role}.catalog",
                          t.get("price_state") == "configured"
                          and t.get("price_xtr") == 500
                          and t.get("storefront_price_label") == "500 ★"
                          and t.get("privilege_label") == expected_priv
                          and t.get("purchasable") is True, t)
                for role in ("owner", "member"):
                    for width, height, mobile in ((1280, 900, False),
                                                  (390, 844, True),
                                                  (320, 640, True)):
                        name = f"pw-paid-{role}-{width}"
                        ctx, page = boot_context(
                            browser, who=role, width=width, height=height,
                            mobile=mobile, chat=True)
                        try:
                            open_shop(page)
                            store = page.evaluate(JS_STOREFRONT)
                            card = next(c for c in store["cards"]
                                        if c["key"] == "task")
                            if role == "owner":
                                check(f"{name}.card_paid_privilege",
                                      card["price"] == "500 ★"
                                      and card["privilege"] == "Для вас бесплатно"
                                      and card["text"].count("Для вас бесплатно") == 1,
                                      card)
                            else:
                                check(f"{name}.card_paid_member",
                                      card["price"] == "500 ★"
                                      and card["privilege"] == ""
                                      and "Для вас бесплатно" not in card["text"],
                                      card)
                            page.locator('[data-shop-product="task"]').click()
                            page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                            page.wait_for_timeout(250)
                            page.locator("[data-shop-task-text]").fill(
                                "Напомни полить цветы")
                            page.wait_for_timeout(250)
                            m = page.evaluate(JS_CHECKOUT)
                            if (width == 1280) or (role == "owner" and width == 390):
                                shot(page, f"pw-paid-{role}-{width}-task-checkout")
                            if role == "owner":
                                check(f"{name}.checkout_paid_privilege",
                                      "500 ★" in m["text"]
                                      and "Для вас бесплатно" in m["text"]
                                      and TASK_PRICE_ERROR not in m["text"]
                                      and m["confirmDisabled"] is False
                                      and m["confirmText"] == "Запустить поручение", m)
                            else:
                                check(f"{name}.checkout_paid_member",
                                      "500 ★" in m["text"]
                                      and "Для вас бесплатно" not in m["text"]
                                      and m["confirmDisabled"] is False, m)
                            check(f"{name}.no_overflow",
                                  m["docOverflow"] <= 2
                                  and m["panelOverflow"] <= 1
                                  and not m["clippedButtons"]
                                  and INTERNAL_TOKEN_RE.search(m["text"]) is None,
                                  m)
                            page.locator("[data-shop-checkout] .shop-modal__close").click()
                            page.wait_for_timeout(200)
                        finally:
                            ctx.close()

                # 8e. Explicit administrative launch unaffected by invalid price
                visual_config(delete=["shop.products.task.price_xtr"])
                try:
                    ctx, page = boot_context(
                        browser, who="owner", width=1280, height=900,
                        mobile=False, chat=True)
                    try:
                        open_shop(page)
                        page.locator("[data-shop-admin-open]").click()
                        page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                        page.wait_for_timeout(300)
                        row = page.locator('[data-shop-admin-product="task"]')
                        row_text = row.inner_text().replace("\n", " ")
                        check("pw-admin-launch.config_error_visible",
                              "Ошибка конфигурации" in row_text
                              and "Покупка недоступна" in row_text, row_text)
                        check("pw-admin-launch.test_button_enabled",
                              row.locator("[data-shop-admin-test]").is_enabled(),
                              row_text)
                        shot(page, "pw-owner-1280-task-admin-invalid-config")
                        row.locator("[data-shop-admin-test]").click()
                        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                        page.wait_for_timeout(300)
                        m = page.evaluate(JS_CHECKOUT)
                        check("pw-admin-launch.checkout_opens_with_reason",
                              "При административном запуске Stars не списываются." in m["text"]
                              and TASK_PRICE_ERROR in m["text"]
                              and "Для вас бесплатно" not in m["text"], m)
                        page.locator("[data-shop-task-text]").fill(
                            "Напомни полить цветы")
                        page.wait_for_timeout(250)
                        m2 = page.evaluate(JS_CHECKOUT)
                        shot(page, "pw-owner-1280-task-admin-explicit-launch")
                        check("pw-admin-launch.cta_enabled",
                              m2["confirmDisabled"] is False
                              and m2["confirmText"] == "Запустить поручение",
                              m2)
                        check("pw-admin-launch.no_overflow",
                              m2["docOverflow"] <= 2 and m2["panelOverflow"] <= 1
                              and not m2["clippedButtons"]
                              and INTERNAL_TOKEN_RE.search(m2["text"]) is None, m2)
                        page.locator("[data-shop-checkout] .shop-modal__close").click()
                        page.wait_for_timeout(200)
                        # Enabled personality admin test still opens checkout/banner.
                        prow = page.locator('[data-shop-admin-product="personality"]')
                        check("pw-admin-launch.personality_test_enabled",
                              prow.locator("[data-shop-admin-test]").is_enabled(),
                              prow.inner_text())
                        prow.locator("[data-shop-admin-test]").click()
                        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                        page.wait_for_timeout(300)
                        pm = page.evaluate(JS_CHECKOUT)
                        shot(page, "pw-owner-1280-personality-admin-test")
                        check("pw-admin-launch.personality_opens_checkout_banner",
                              "При административном запуске Stars не списываются." in pm["text"]
                              and "Переписать личность" in pm["text"]
                              and pm["docOverflow"] <= 2
                              and pm["panelOverflow"] <= 1
                              and not pm["clippedButtons"], pm)
                        page.locator("[data-shop-checkout] .shop-modal__close").click()
                        page.wait_for_timeout(200)
                    finally:
                        ctx.close()
                finally:
                    visual_config(set_values={"shop.products.task.price_xtr": 500})

                # 8f. Disabled task product: hidden storefront, reason visible in admin
                visual_config(set_values={"shop.products.task.enabled": False})
                try:
                    for role in ("owner", "member"):
                        for width, height, mobile in ((1280, 900, False),
                                                      (390, 844, True),
                                                      (320, 640, True)):
                            ctx, page = boot_context(
                                browser, who=role, width=width, height=height,
                                mobile=mobile, chat=True)
                            try:
                                open_shop(page)
                                store = page.evaluate(JS_STOREFRONT)
                                check(f"pw-disabled-{role}-{width}.task_hidden",
                                      "task" not in store["keys"], store["keys"])
                                check(f"pw-disabled-{role}-{width}.no_error",
                                      store["error"] == "" and store["overflow"] <= 2
                                      and not store["clippedButtons"], store)
                                if role == "member":
                                    check(f"pw-disabled-member-{width}.no_admin_leak",
                                          store["adminOpenVisible"] is False
                                          and store["adminShellPresent"] is False, store)
                            finally:
                                ctx.close()
                    for width, height, mobile in ((1280, 900, False),
                                                  (390, 844, True),
                                                  (320, 640, True)):
                        name = f"pw-disabled-admin-{width}"
                        ctx, page = boot_context(
                            browser, who="owner", width=width, height=height,
                            mobile=mobile, chat=True)
                        try:
                            open_shop(page)
                            page.locator("[data-shop-admin-open]").click()
                            page.wait_for_selector("[data-shop-admin-product]", timeout=20000)
                            page.wait_for_timeout(300)
                            row = page.locator('[data-shop-admin-product="task"]')
                            row_text = row.inner_text().replace("\n", " ")
                            btn = row.locator("[data-shop-admin-test]")
                            blocked = row.locator("[data-shop-admin-blocked]")
                            shot(page, f"pw-owner-{width}-task-disabled-admin-row")
                            check(f"{name}.row_states_visible",
                                  "Выключен" in row_text
                                  and "Покупка недоступна" in row_text
                                  and DISABLED_TEST_REASON in row_text, row_text)
                            check(f"{name}.test_button_disabled_with_reason",
                                  btn.is_disabled() is True
                                  and btn.get_attribute("title") == DISABLED_TEST_REASON
                                  and blocked.count() == 1
                                  and blocked.inner_text().strip() == DISABLED_TEST_REASON
                                  and blocked.is_visible(),
                                  {"disabled": btn.is_disabled(),
                                   "title": btn.get_attribute("title"),
                                   "blocked": blocked.all_inner_texts()})
                            check(f"{name}.no_overflow",
                                  page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 2,
                                  page.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
                            if width == 1280:
                                rows = page.evaluate(
                                    "(() => [...document.querySelectorAll('[data-shop-admin-product]')]"
                                    ".map(r => { const b=r.querySelector('[data-shop-admin-test]');"
                                    " return {key: r.getAttribute('data-shop-admin-product'),"
                                    " disabled: b ? !!b.disabled : null,"
                                    " title: b ? (b.getAttribute('title') || '') : '',"
                                    " text: (r.innerText || '').replace(/\\s+/g,' ').trim(),"
                                    " reasons: [...r.querySelectorAll('[data-shop-admin-blocked],"
                                    "[data-shop-admin-test-reason],[data-shop-admin-need-chat]')]"
                                    ".map(x => (x.innerText || '').replace(/\\s+/g,' ').trim())}; }))()")
                                bad_disabled = [r for r in rows if r["disabled"] is True
                                                and (not r["title"] or not r["reasons"]
                                                     or not any(x in r["text"] for x in r["reasons"]))]
                                bad_enabled = [r for r in rows if r["disabled"] is False
                                               and r["reasons"]]
                                check(f"{name}.all_disabled_tests_have_visible_reason",
                                      not bad_disabled, bad_disabled or rows)
                                check(f"{name}.no_enabled_row_with_blocked_reason",
                                      not bad_enabled, bad_enabled or rows)
                                by_key = {r["key"]: r for r in rows}
                                check(f"{name}.task_and_vote_disabled_reason",
                                      all(by_key.get(k, {}).get("disabled") is True
                                          and DISABLED_TEST_REASON in by_key.get(k, {}).get("title", "")
                                          for k in ("task", "personality_vote")),
                                      {k: by_key.get(k) for k in ("task", "personality_vote")})
                                check(f"{name}.personality_test_enabled",
                                      by_key.get("personality", {}).get("disabled") is False
                                      and not by_key.get("personality", {}).get("reasons"),
                                      by_key.get("personality"))
                                # Protected refusal still has visible notice feedback.
                                page.evaluate(
                                    "(() => { const r=document.querySelector("
                                    "'[data-shop-admin-product=\"task\"]');"
                                    " const b=r && r.querySelector('[data-shop-admin-test]');"
                                    " if (b) { b.disabled=false; b.click(); } })()")
                                page.wait_for_timeout(400)
                                notice = page.locator("[data-shop-admin-notice]")
                                check(f"{name}.guarded_click_no_checkout",
                                      page.locator("[data-shop-checkout]").count() == 0,
                                      page.locator("[data-shop-checkout]").count())
                                check(f"{name}.guarded_click_visible_notice",
                                      notice.count() == 1 and notice.is_visible()
                                      and DISABLED_TEST_REASON in notice.inner_text(),
                                      notice.all_inner_texts())
                                shot(page, f"pw-owner-{width}-task-disabled-guarded-notice")
                        finally:
                            ctx.close()
                finally:
                    visual_config(set_values={"shop.products.task.enabled": True})

                # baseline global policy is still applied from flow 1; restore clean
                visual_config(delete=[SETTING_KEY])
                check("pw-console.no_page_errors", not page_errors, page_errors)
                check("pw-console.no_scope_errors",
                      not any("task_scope" in e for e in page_errors), page_errors)
            finally:
                browser.close()

        summary = {
            "driver": "Playwright Chromium (non-authoring executor)",
            "candidate_product": meta.get("product_candidate"),
            "candidate_tree": meta.get("product_candidate_tree"),
            "evidence_base_head": meta.get("evidence_base_head"),
            "ui_file_blobs_at_candidate": meta.get("ui_file_blobs_at_candidate"),
            "surface": meta["surface"],
            "not_official_client": True,
            "checks_total": len(checks),
            "checks_passed": sum(1 for c in checks if c["ok"]),
            "checks_failed": sum(1 for c in checks if not c["ok"]),
            "checks": checks,
            "runs": runs,
            "findings": findings,
            "console": console_log[-160:],
            "page_errors": page_errors,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        (json_dir / "playwright_checks.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        (raw_dir / "playwright_network.jsonl").write_text(
            "\n".join(json.dumps(item, ensure_ascii=False) for item in network_log),
            encoding="utf-8")
        (raw_dir / "playwright_console.json").write_text(
            json.dumps(console_log, ensure_ascii=False, indent=2), encoding="utf-8")
        meta_out = dict(meta)
        for key in ("init_data_owner", "init_data_member"):
            if key in meta_out:
                meta_out[key] = "<redacted>"
        (raw_dir / "meta.json").write_text(
            json.dumps(meta_out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({
            "total": summary["checks_total"],
            "passed": summary["checks_passed"],
            "failed": summary["checks_failed"],
            "findings": len(findings),
            "head": summary["candidate_product"],
        }, ensure_ascii=False))
        return 0 if summary["checks_failed"] == 0 else 1
    finally:
        stand.terminate()
        try:
            stand.wait(timeout=10)
        except Exception:
            stand.kill()


if __name__ == "__main__":
    raise SystemExit(main())
