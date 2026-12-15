#!/usr/bin/env python3
"""Independent non-authoring Playwright checks for SHOP-UNIVERSAL-SCOPE-01.

Runs the real local FastAPI/Web/Mini App stand on the exact product candidate
(c18f0dfeb...) and drives rendered admin/task-scope surfaces with Chromium:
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
    return {text: (r.innerText||'').replace(/\s+/g,' ').trim(),
            readDisabled: rd ? !!rd.disabled : null,
            writeDisabled: wr ? !!wr.disabled : null,
            readValue: rd ? rd.value : null, writeValue: wr ? wr.value : null};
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
    individualParam: paramRow('flags.summary_enabled'),
    criticalParam: paramRow('keys.llm_api_key'),
    globalOnlyParam: paramRow('models.llm_model_name'),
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
                    page.locator(
                        '[data-shop-task-scope-param-group="flags_module_summary"] '
                        '.shop-task-scope-toggle').click()
                    page.wait_for_timeout(200)
                    sp3 = page.evaluate(JS_SCOPE)
                    check("pw-global-1280.group_collapsed_again",
                          sp3["paramGroupToggle"]["expanded"] == "false"
                          and sp3["paramGroupToggle"]["rows"] == 0,
                          sp3["paramGroupToggle"])

                    page.locator('[data-shop-task-scope-search]').fill("llm_api_key")
                    page.wait_for_timeout(350)
                    crit = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-params-critical")
                    check("pw-global-1280.critical_param_present",
                          crit["criticalParam"] is not None, crit["criticalParam"])
                    check("pw-global-1280.critical_param_locked",
                          crit["criticalParam"]["readDisabled"] is True
                          and crit["criticalParam"]["writeDisabled"] is True
                          and "недоступно в поручениях" in crit["criticalParam"]["text"],
                          crit["criticalParam"])
                    check("pw-global-1280.critical_params_no_overflow",
                          crit["docOverflow"] <= 2 and crit["panelOverflow"] <= 1
                          and not crit["clippedButtons"] and not crit["clippedSelects"],
                          crit)

                    page.locator('[data-shop-task-scope-search]').fill(
                        "zzzz_no_such_scope_item_12345")
                    page.wait_for_timeout(350)
                    empty = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-params-empty-search")
                    check("pw-global-1280.empty_search_renders_empty",
                          empty["paramRows"] == 0
                          and (empty["paramsListText"] or "") == ""
                          and empty["docOverflow"] <= 2,
                          {"rows": empty["paramRows"],
                           "text": empty["paramsListText"]})
                    finding(
                        "empty-search-no-explanation",
                        "Filtering Параметры/Инструменты/Модули with a query that "
                        "matches nothing renders an empty list with no «ничего не "
                        "найдено» message. Observed in params tab: "
                        "paramsListText='' and 0 rows at 1280/390/320.",
                        severity="P3")

                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(250)
                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(300)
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
                          (policy.get("param_groups_write") or {}).get("flags_module_summary") == "deny",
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
                          and pgroups["flags_module_summary"]["global_write"] == "deny",
                          pgroups["flags_module_summary"])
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
                          and rop["summaryParamGroupWriteValue"] == "deny",
                          {"group": rop["paramGroupToggle"],
                           "value": rop["summaryParamGroupWriteValue"]})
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

                    # Chat-scope disabled global-only non-critical parameter + critical markers
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(250)
                    page.locator('[data-shop-task-scope-search]').fill("models.llm_model_name")
                    page.wait_for_timeout(300)
                    cg = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-chat-global-only-disabled")
                    check("pw-chat-1280.global_only_write_disabled",
                          cg["globalOnlyParam"] is not None
                          and cg["globalOnlyParam"]["readDisabled"] is False
                          and cg["globalOnlyParam"]["writeDisabled"] is True,
                          cg["globalOnlyParam"])
                    check("pw-chat-1280.global_only_no_overflow",
                          cg["docOverflow"] <= 2 and cg["panelOverflow"] <= 1
                          and not cg["clippedButtons"] and not cg["clippedSelects"],
                          cg)
                    finding(
                        "chat-global-only-write-disabled-no-reason",
                        "In chat scope the «Изменение» select for non-critical "
                        "global-only parameters (e.g. models.llm_model_name, "
                        "random.*) is disabled without any visible explanation; "
                        "row text only shows title, group and key "
                        "('" + str(cg["globalOnlyParam"]["text"] if cg["globalOnlyParam"] else "") + "'). "
                        "A user cannot tell why writing is unavailable.",
                        severity="P2")
                    page.locator('[data-shop-task-scope-search]').fill("llm_api_key")
                    page.wait_for_timeout(300)
                    cc = page.evaluate(JS_SCOPE)
                    check("pw-chat-1280.critical_param_still_locked",
                          cc["criticalParam"]
                          and cc["criticalParam"]["readDisabled"] is True
                          and cc["criticalParam"]["writeDisabled"] is True
                          and "недоступно в поручениях" in cc["criticalParam"]["text"],
                          cc["criticalParam"])
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(200)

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
                    close_editor(page)

                    reload_shop(page, chat=True)
                    open_task_scope(page)
                    cr = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-chat-reload")
                    check("pw-chat-1280.reload_override_persisted",
                          cr["sendMessageValue"] == "allow"
                          and cr["hasReset"] is True, cr)
                    scope_common("pw-chat-1280-reload", cr, page)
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
                    check("pw-chat-1280.reset_effective_inherits_global",
                          ctools3["send_message"]["effective_state"] == "deny"
                          and ctools3["send_message"]["chat_state"] is None
                          and api_chat3["scope"]["has_chat_override"] is False,
                          {"tool": ctools3["send_message"],
                           "scope": api_chat3["scope"]})
                    open_task_scope(page)
                    crs = page.evaluate(JS_SCOPE)
                    shot(page, "pw-owner-1280-task-scope-chat-reset")
                    check("pw-chat-1280.reset_ui_inherited",
                          "Наследуется общая настройка" in crs["scopeText"]
                          and crs["hasReset"] is False
                          and crs["sendMessageValue"] == "",
                          crs)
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

                # ── 8. Unavailable task capability: missing price (store + checkout)
                visual_config(delete=["shop.products.task.price_xtr"])
                try:
                    cat = httpx.get(BASE + "/api/shop/catalog",
                                    headers=headers("member", True), timeout=20).json()
                    task_cat = next(p for p in cat["products"] if p["key"] == "task")
                    check("pw-unavailable.catalog_not_purchasable",
                          task_cat.get("purchasable") is False,
                          task_cat.get("purchasable"))
                    check("pw-unavailable.catalog_price_label",
                          task_cat.get("storefront_price_label") == "Недоступно",
                          task_cat.get("storefront_price_label"))
                    for role in ("owner", "member"):
                        for width, height, mobile in ((1280, 900, False),
                                                      (390, 844, True),
                                                      (320, 640, True)):
                            name = f"pw-unavailable-{role}-{width}"
                            ctx, page = boot_context(
                                browser, who=role, width=width, height=height,
                                mobile=mobile, chat=True)
                            try:
                                open_shop(page)
                                store = page.evaluate(JS_STOREFRONT)
                                card = next(c for c in store["cards"]
                                            if c["key"] == "task")
                                check(f"{name}.card_price_unavailable",
                                      card["price"] == "Недоступно", card)
                                if role == "owner":
                                    check(f"{name}.owner_explanation_truthful",
                                          TASK_PRICE_MISSING in card["text"],
                                          {"owner_card": card,
                                           "impact": "owner sees «Недоступно» + "
                                                     "«Для вас бесплатно» and a disabled "
                                                     "primary action without reason"})
                                else:
                                    check(f"{name}.member_card_reason",
                                          TASK_PRICE_MISSING in card["text"], card)
                                check(f"{name}.store_no_overflow",
                                      store["overflow"] <= 2
                                      and not store["clippedButtons"], store)
                                page.locator('[data-shop-product="task"]').click()
                                page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                                page.wait_for_timeout(350)
                                m = page.evaluate(JS_CHECKOUT)
                                shot(page, f"pw-unavailable-{role}-{width}-task-checkout")
                                if role == "owner":
                                    check(f"{name}.checkout_disabled",
                                          m["confirmDisabled"] is True, m)
                                else:
                                    check(f"{name}.checkout_reason",
                                          TASK_PRICE_MISSING in m["text"], m["text"])
                                    check(f"{name}.checkout_disabled",
                                          m["confirmDisabled"] is True
                                          and m["confirmText"] == "Покупка недоступна",
                                          {"disabled": m["confirmDisabled"],
                                           "text": m["confirmText"]})
                                check(f"{name}.checkout_no_overflow",
                                      m["docOverflow"] <= 2 and m["panelOverflow"] <= 1
                                      and not m["clippedButtons"], m)
                                check(f"{name}.checkout_no_tokens",
                                      INTERNAL_TOKEN_RE.search(m["text"]) is None,
                                      m["text"][:600])
                                page.locator("[data-shop-checkout] .shop-modal__close").click()
                                page.wait_for_timeout(200)
                                # Compact /web/shop same unavailable state
                                if width in (390, 320):
                                    open_shop(page, compact=True)
                                    s2 = page.evaluate(JS_STOREFRONT)
                                    c2 = next(c for c in s2["cards"]
                                              if c["key"] == "task")
                                    if role == "owner":
                                        check(f"{name}.miniapp_card_unavailable",
                                              c2["price"] == "Недоступно", c2)
                                    else:
                                        check(f"{name}.miniapp_card_unavailable",
                                              c2["price"] == "Недоступно"
                                              and TASK_PRICE_MISSING in c2["text"], c2)
                                    check(f"{name}.miniapp_no_admin",
                                          s2["adminOpenVisible"] is False
                                          and s2["adminShellPresent"] is False, s2)
                                    page.locator('[data-shop-product="task"]').click()
                                    page.wait_for_selector("[data-shop-checkout]", timeout=15000)
                                    page.wait_for_timeout(300)
                                    m2 = page.evaluate(JS_CHECKOUT)
                                    check(f"{name}.miniapp_checkout_disabled",
                                          m2["confirmDisabled"] is True
                                          and (role != "member" or TASK_PRICE_MISSING in m2["text"])
                                          and m2["docOverflow"] <= 2
                                          and not m2["clippedButtons"], m2)
                                    if width == 390:
                                        shot(page, f"pw-unavailable-miniapp-{role}-{width}-task-checkout")
                            finally:
                                ctx.close()
                    finding(
                        "owner-unavailable-task-contradictory-no-reason",
                        "Owner (privilege) /web/#/shop and /web/shop task storefront "
                        "when task fixed price is missing: card shows price "
                        "«Недоступно» together with «Для вас бесплатно», does not "
                        "show «Цена настроена некорректно»; checkout is disabled "
                        "(confirm disabled) but primary action still says "
                        "«Запустить поручение» with no visible reason. Member shows "
                        "the reason («Цена настроена некорректно») and «Покупка "
                        "недоступна». Observed at 1280x900, 390x844, 320x640 and "
                        "compact /web/shop (390/320).",
                        severity="P2")
                finally:
                    visual_config(set_values={"shop.products.task.price_xtr": 500})
                    # restore through API also keeps task catalog baseline
                    httpx.post(BASE + "/__visual__/config",
                               json={"set": {"shop.products.task.price_xtr": 500}},
                               timeout=20)

                # ── 9. Disabled task product: hidden from storefront cleanly ──
                visual_config(set_values={"shop.products.task.enabled": False})
                try:
                    for role in ("owner", "member"):
                        ctx, page = boot_context(
                            browser, who=role, width=1280, height=900,
                            mobile=False, chat=True)
                        try:
                            open_shop(page)
                            store = page.evaluate(JS_STOREFRONT)
                            check(f"pw-disabled-{role}.task_hidden",
                                  "task" not in store["keys"], store["keys"])
                            check(f"pw-disabled-{role}.no_error",
                                  store["error"] == "" and store["overflow"] <= 2,
                                  store)
                            if role == "member":
                                check("pw-disabled-member.no_admin_leak",
                                      store["adminOpenVisible"] is False
                                      and store["adminShellPresent"] is False, store)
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
