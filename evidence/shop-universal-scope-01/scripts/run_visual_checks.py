#!/usr/bin/env python3
"""Candidate-bound rendered checks for SHOP-UNIVERSAL-SCOPE-01.

Starts the isolated local stand (real FastAPI/Web/Mini App code; external
boundaries simulated) and drives real admin UI actions with Playwright:
desktop 1280, mobile 390 and narrow 320, owner and member. Produces JSON
checks, meta and PNG screenshots under evidence/shop-universal-scope-01.
"""
from __future__ import annotations

import argparse
import json
import os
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
    r"price_xtr|payable_price|local_pricing_override)")
FOR_YOU_FREE = "Для вас бесплатно"

JS_SCOPE = r"""(() => {
  const root = document.querySelector('[data-shop-task-scope]');
  if (!root) return {present: false};
  const selects = [...root.querySelectorAll('select')]
    .filter(s => { const r=s.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(s => {
      const r = s.getBoundingClientRect();
      return {left: Math.round(r.left), right: Math.round(r.right),
              value: s.value, disabled: !!s.disabled,
              label: s.getAttribute('aria-label') || ''};
    });
  const buttons = [...root.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {
      text: (b.innerText||'').replace(/\s+/g,' ').trim().slice(0,80),
      left: Math.round(r.left), right: Math.round(r.right)}; });
  return {
    present: true,
    loading: !!root.querySelector('[data-shop-task-scope-loading]'),
    error: ((root.querySelector('[data-shop-task-scope-error]') || {}).innerText || '').trim(),
    scopeText: ((root.querySelector('[data-shop-task-scope-scope]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    tabs: [...root.querySelectorAll('[data-shop-task-scope-tab]')].map(b => ({
      id: b.getAttribute('data-shop-task-scope-tab'),
      text: (b.innerText||'').trim(),
      selected: b.getAttribute('aria-selected') === 'true',
    })),
    toolCount: root.querySelectorAll('[data-shop-task-scope-tool]').length,
    toolGroups: root.querySelectorAll('[data-shop-task-scope-tool-group]').length,
    paramGroups: root.querySelectorAll('[data-shop-task-scope-param-group]').length,
    moduleCount: root.querySelectorAll('[data-shop-task-scope-module]').length,
    moduleAreas: root.querySelectorAll('[data-shop-task-scope-module-area]').length,
    hasReset: !!root.querySelector('[data-shop-task-scope-reset]'),
    sendMessageValue: (() => {
      const sel = root.querySelector('[data-shop-task-scope-tool="send_message"] select');
      return sel ? sel.value : null;
    })(),
    summaryModuleValue: (() => {
      const sel = root.querySelector('[data-shop-task-scope-module="summary"] select[data-shop-task-scope-module-write]');
      return sel ? sel.value : null;
    })(),
    gates: {
      read: (() => { const s=root.querySelector('[data-shop-task-scope-gate="read"]'); return s ? s.value : null; })(),
      write: (() => { const s=root.querySelector('[data-shop-task-scope-gate="write"]'); return s ? s.value : null; })(),
    },
    selects,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    clippedSelects: selects.filter(s => s.left < -1 || s.right > window.innerWidth + 1),
    scopeOverflow: root.scrollWidth - root.clientWidth,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: (() => {
      const p = root.closest('.shop-modal__panel');
      return p ? p.scrollWidth - p.clientWidth : 0;
    })(),
    text: (root.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 6000),
  };
})()"""

JS_EDITOR_OVERFLOW = r"""(() => {
  const e = document.querySelector('[data-shop-admin-editor]');
  if (!e) return {open:false};
  const panel = e.querySelector('.shop-modal__panel');
  const buttons = [...e.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {
      text: (b.innerText||'').replace(/\s+/g,' ').trim().slice(0,80),
      left: Math.round(r.left), right: Math.round(r.right)}; });
  return {
    open: true,
    title: ((e.querySelector('.shop-modal__title') || {}).innerText || '').trim(),
    scope: ((e.querySelector('[data-shop-admin-editor-scope]') || {}).innerText || '').replace(/\s+/g,' ').trim(),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    clippedButtons: buttons.filter(b => b.left < -1 || b.right > window.innerWidth + 1),
    text: (e.innerText || '').replace(/\s+/g,' ').trim().slice(0, 8000),
  };
})()"""

JS_STOREFRONT = r"""(() => {
  const page = document.querySelector('[data-shop-page]');
  if (!page) return {open:false};
  const cards = [...document.querySelectorAll('[data-shop-product]')].map(e => ({
    key: e.getAttribute('data-shop-product'),
    price: ((e.querySelector('.shop-card__price') || {}).innerText || '').trim(),
    privilege: ((e.querySelector('[data-shop-card-privilege]') || {}).innerText || '').trim(),
    text: (e.innerText || '').replace(/\s+/g,' ').trim(),
  }));
  return {
    open: true,
    compact: !!document.querySelector('.shop-shell') && window.location.pathname === '/web/shop',
    keys: cards.map(c => c.key),
    cards,
    adminOpenVisible: !!document.querySelector('[data-shop-admin-open]'),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    error: ((document.querySelector('.shop-note--err') || {}).innerText || '').trim(),
    bodyText: (document.body.innerText || '').replace(/\s+/g,' ').trim().slice(0, 4000),
  };
})()"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", default=47981, type=int)
    ap.add_argument("--stand-root", default="/tmp/opencode/shop-universal-scope-01-stand")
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
        deadline = time.time() + 60
        while time.time() < deadline and not meta_path.exists():
            if stand.poll() is not None:
                raise RuntimeError(
                    "stand exited: " + (stand.stdout.read() if stand.stdout else ""))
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
        console_log: list[dict] = []
        page_errors: list[str] = []
        network_log: list[dict] = []

        def check(name: str, condition: bool, detail=None) -> bool:
            ok = bool(condition)
            checks.append({"check": name, "ok": ok, "detail": detail})
            if not ok:
                print(f"FAIL {name}: {str(detail)[:500]}", flush=True)
            return ok

        def headers(who: str, chat: bool = True) -> dict:
            init = OWNER_INIT if who == "owner" else MEMBER_INIT
            hdr = {"X-Telegram-Init-Data": init}
            if chat:
                hdr["X-Chat-Id"] = CHAT
            return hdr

        def visual_state() -> dict:
            return httpx.get(BASE + "/__visual__/state",
                             timeout=20).json()

        def scope_api(who: str, chat: bool) -> dict:
            return httpx.get(BASE + "/api/shop/admin/task-scope",
                             headers=headers(who, chat), timeout=20).json()

        def sanitize(text: str) -> str:
            text = re.sub(r"(initData|hash)=[^&\"\\s]+",
                          r"\1=<redacted>", text)
            text = re.sub(r'"initData"\s*:\s*"[^"]*"',
                          '"initData": "<redacted>"', text)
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
                " if (!sessionStorage.getItem('__scope_booted')) {"
                "   sessionStorage.setItem('__scope_booted', '1');"
                + ("   localStorage.setItem('adminbot.active_chat_id', "
                   + json.dumps(CHAT) + ");" if chat else
                   "   localStorage.removeItem('adminbot.active_chat_id');")
                + " } } catch (e) {} }")
            ctx.add_init_script(script)
            page = ctx.new_page()
            page.on("console", lambda msg: console_log.append({
                "who": who, "width": width, "type": msg.type,
                "text": sanitize(msg.text)[:500]}))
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
                    "who": who, "width": width,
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
            if not compact:
                page.wait_for_selector("[data-shop-products]", timeout=30000)
            page.wait_for_timeout(500)
            try:
                page.wait_for_function(
                    "() => !document.querySelectorAll('.toast').length",
                    timeout=3000)
            except Exception:
                pass

        def open_task_scope(page):
            if not page.locator("[data-shop-admin]").count():
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]",
                                       timeout=20000)
            page.locator('[data-shop-admin-product="task"] button',
                         has_text="Настроить").click()
            page.wait_for_selector("[data-shop-admin-editor]", timeout=20000)
            page.wait_for_selector("[data-shop-task-scope]", timeout=20000)
            page.wait_for_function(
                "() => { const r=document.querySelector('[data-shop-task-scope]');"
                " return r && !r.querySelector('[data-shop-task-scope-loading]')"
                " && (r.querySelector('[data-shop-task-scope-tools]')"
                " || r.querySelector('[data-shop-task-scope-error]')); }",
                timeout=30000)
            page.wait_for_timeout(300)

        def shot(page, name: str) -> str:
            path = png_dir / f"{name}.png"
            page.screenshot(path=str(path), full_page=True)
            return str(path)

        def viewport_shot(page, name: str) -> str:
            path = png_dir / f"{name}.png"
            page.screenshot(path=str(path), full_page=False)
            return str(path)

        def common_scope_checks(name: str, data: dict, page):
            check(f"{name}.present", data.get("present") is True, data)
            check(f"{name}.no_loading", not data.get("loading"), data.get("loading"))
            check(f"{name}.no_error", data.get("error") == "", data.get("error"))
            check(f"{name}.tools_loaded",
                  data.get("toolCount", 0) >= 20
                  and data.get("toolGroups", 0) >= 3, data)
            check(f"{name}.tabs_present",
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
            ed = page.evaluate(JS_EDITOR_OVERFLOW)
            check(f"{name}.editor_no_overflow",
                  ed.get("overflow", 99) <= 2
                  and ed.get("panelOverflow", 99) <= 1,
                  (ed.get("overflow"), ed.get("panelOverflow")))
            runs[name] = {"scope": data, "editor": ed}

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                # ── 1. Owner desktop 1280: full save/reopen/reload/apply ──
                ctx, page = boot_context(
                    browser, who="owner", width=1280, height=900,
                    mobile=False, chat=False)
                try:
                    open_shop(page)
                    store = page.evaluate(JS_STOREFRONT)
                    check("owner-1280.storefront",
                          "task" in store["keys"]
                          and store["adminOpenVisible"] is True, store)
                    open_task_scope(page)
                    sc = page.evaluate(JS_SCOPE)
                    shot(page, "web-owner-1280-task-scope-tools")
                    common_scope_checks("owner-1280", sc, page)
                    check("owner-1280.scope_global",
                          "Общая настройка" in sc["scopeText"],
                          sc["scopeText"])
                    # Deny send_message tool + expand/search params tab.
                    page.locator(
                        '[data-shop-task-scope-tool="send_message"] select'
                    ).select_option("deny")
                    page.wait_for_timeout(150)
                    page.locator('[data-shop-task-scope-tab="params"]').click()
                    page.wait_for_timeout(300)
                    page.locator(
                        '[data-shop-task-scope-param-group="flags_module_summary"] '
                        'select[data-shop-task-scope-param-group-write]'
                    ).select_option("deny")
                    page.wait_for_timeout(150)
                    sc_params_groups = page.evaluate(JS_SCOPE)
                    shot(page, "web-owner-1280-task-scope-params-groups")
                    check("owner-1280.param_groups_loaded",
                          sc_params_groups["paramGroups"] >= 20,
                          sc_params_groups["paramGroups"])
                    page.locator('[data-shop-task-scope-search]').fill("summary")
                    page.wait_for_timeout(350)
                    sc_params = page.evaluate(JS_SCOPE)
                    shot(page, "web-owner-1280-task-scope-params-search")
                    check("owner-1280.params_search_found",
                          "summary" in (sc_params["text"] or "").lower(),
                          (sc_params["text"] or "")[:800])
                    page.locator('[data-shop-task-scope-search]').fill("")
                    page.wait_for_timeout(250)
                    # Modules tab write deny summary module.
                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(300)
                    sc_mod = page.evaluate(JS_SCOPE)
                    shot(page, "web-owner-1280-task-scope-modules")
                    check("owner-1280.modules_loaded",
                          sc_mod["moduleCount"] >= 15
                          and sc_mod["moduleAreas"] >= 3, sc_mod)
                    page.locator(
                        '[data-shop-task-scope-module="summary"] '
                        'select[data-shop-task-scope-module-write]'
                    ).select_option("deny")
                    page.wait_for_timeout(150)
                    # Save global scope.
                    page.locator("[data-shop-admin-save]").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           state="detached", timeout=20000)
                    page.wait_for_timeout(700)
                    state = visual_state()
                    policy = state["values"].get(SETTING_KEY) or {}
                    check("owner-1280.global_saved_tool",
                          (policy.get("tools") or {}).get("send_message")
                          == "deny", policy)
                    check("owner-1280.global_saved_param_group",
                          (policy.get("param_groups_write") or {}).get(
                              "flags_module_summary") == "deny", policy)
                    check("owner-1280.global_saved_module",
                          (policy.get("modules_write") or {}).get("summary")
                          == "deny", policy)
                    api = scope_api("owner", False)
                    tools = {t["name"]: t for t in api["catalog"]["tools"]}
                    check("owner-1280.api_effective_global_scope",
                          api["scope"]["kind"] == "global"
                          and tools["send_message"]["effective_state"] == "deny"
                          and tools["send_message"]["global_state"] == "deny",
                          api["scope"])
                    # Reopen shows saved values.
                    open_task_scope(page)
                    reopened = page.evaluate(JS_SCOPE)
                    check("owner-1280.reopen_tool_deny",
                          reopened["sendMessageValue"] == "deny",
                          reopened["sendMessageValue"])
                    page.locator('[data-shop-task-scope-tab="modules"]').click()
                    page.wait_for_timeout(250)
                    reopened_mod = page.evaluate(JS_SCOPE)
                    check("owner-1280.reopen_module_deny",
                          reopened_mod["summaryModuleValue"] == "deny",
                          reopened_mod["summaryModuleValue"])
                    shot(page, "web-owner-1280-task-scope-reopen")
                    page.locator("[data-shop-admin-cancel]").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           state="detached", timeout=15000)
                    # Reload and reopen again.
                    page.reload(wait_until="load")
                    page.wait_for_selector("[data-shop-page]", timeout=30000)
                    page.wait_for_timeout(600)
                    open_task_scope(page)
                    reloaded = page.evaluate(JS_SCOPE)
                    check("owner-1280.reload_tool_deny",
                          reloaded["sendMessageValue"] == "deny",
                          reloaded["sendMessageValue"])
                    shot(page, "web-owner-1280-task-scope-reload")
                    page.locator("[data-shop-admin-cancel]").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           state="detached", timeout=15000)
                finally:
                    ctx.close()

                # ── 2. Owner desktop/chat scope: override + reset ────────
                ctx, page = boot_context(
                    browser, who="owner", width=1280, height=900,
                    mobile=False, chat=True)
                try:
                    open_shop(page)
                    open_task_scope(page)
                    sc = page.evaluate(JS_SCOPE)
                    check("chat-1280.inherits_global",
                          "Наследуется общая настройка" in sc["scopeText"],
                          sc["scopeText"])
                    check("chat-1280.inherit_tool_empty",
                          sc["sendMessageValue"] == "",
                          sc["sendMessageValue"])
                    page.locator(
                        '[data-shop-task-scope-tool="send_message"] select'
                    ).select_option("allow")
                    page.wait_for_timeout(150)
                    shot(page, "web-owner-1280-task-scope-chat-edit")
                    page.locator("[data-shop-admin-save]").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           state="detached", timeout=20000)
                    page.wait_for_timeout(700)
                    state = visual_state()
                    chat_raw_overrides = ((state["chat_overrides"].get(CHAT)
                                           or {}).get("overrides") or {})
                    chat_policy = chat_raw_overrides.get(SETTING_KEY)
                    check("chat-1280.override_saved",
                          (chat_policy or {}).get("tools", {}).get(
                              "send_message") == "allow", chat_policy)
                    check("chat-1280.scope_only_no_pricing_override",
                          "shop.products.task.enabled"
                          not in chat_raw_overrides, chat_raw_overrides)
                    api_chat = scope_api("owner", True)
                    tools = {t["name"]: t
                             for t in api_chat["catalog"]["tools"]}
                    check("chat-1280.effective_allow_in_chat",
                          tools["send_message"]["effective_state"] == "allow"
                          and tools["send_message"]["global_state"] == "deny"
                          and tools["send_message"]["chat_state"] == "allow",
                          tools["send_message"])
                    api_global = scope_api("owner", False)
                    g_tools = {t["name"]: t
                               for t in api_global["catalog"]["tools"]}
                    check("chat-1280.global_stays_deny",
                          g_tools["send_message"]["effective_state"] == "deny",
                          g_tools["send_message"])
                    # Reopen, reload, then reset override.
                    open_task_scope(page)
                    reopened = page.evaluate(JS_SCOPE)
                    check("chat-1280.reopen_override_allow",
                          reopened["sendMessageValue"] == "allow",
                          reopened["sendMessageValue"])
                    check("chat-1280.reset_visible",
                          reopened["hasReset"] is True, reopened["hasReset"])
                    shot(page, "web-owner-1280-task-scope-chat-override")
                    page.locator("[data-shop-admin-cancel]").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           state="detached", timeout=15000)
                    page.reload(wait_until="load")
                    page.wait_for_selector("[data-shop-page]", timeout=30000)
                    page.wait_for_timeout(600)
                    open_task_scope(page)
                    after_reload = page.evaluate(JS_SCOPE)
                    check("chat-1280.reload_override_persisted",
                          after_reload["sendMessageValue"] == "allow",
                          after_reload["sendMessageValue"])
                    page.locator("[data-shop-task-scope-reset]").click()
                    page.wait_for_timeout(200)
                    page.locator("[data-shop-admin-save]").click()
                    page.wait_for_selector("[data-shop-admin-editor]",
                                           state="detached", timeout=20000)
                    page.wait_for_timeout(700)
                    state = visual_state()
                    chat_overrides = ((state["chat_overrides"].get(CHAT) or {})
                                      .get("overrides") or {})
                    check("chat-1280.reset_removed_override",
                          SETTING_KEY not in chat_overrides, chat_overrides)
                    api_chat2 = scope_api("owner", True)
                    tools2 = {t["name"]: t
                              for t in api_chat2["catalog"]["tools"]}
                    check("chat-1280.reset_effective_inherits_global_deny",
                          tools2["send_message"]["effective_state"] == "deny"
                          and api_chat2["scope"][
                              "has_chat_override"] is False,
                          api_chat2["scope"])
                finally:
                    ctx.close()

                # ── 3. Owner mobile 390 + narrow 320 layouts and save ────
                for width, height in ((390, 844), (320, 640)):
                    ctx, page = boot_context(
                        browser, who="owner", width=width, height=height,
                        mobile=True, chat=True)
                    try:
                        open_shop(page)
                        open_task_scope(page)
                        sc = page.evaluate(JS_SCOPE)
                        shot(page, f"web-owner-{width}-task-scope-tools")
                        common_scope_checks(f"owner-{width}", sc, page)
                        page.locator("[data-shop-task-scope-tools]").scroll_into_view_if_needed()
                        page.wait_for_timeout(250)
                        viewport_shot(
                            page, f"web-owner-{width}-task-scope-tools-visible")
                        page.locator(
                            '[data-shop-task-scope-tab="params"]').click()
                        page.wait_for_timeout(250)
                        sc_params = page.evaluate(JS_SCOPE)
                        shot(page, f"web-owner-{width}-task-scope-params")
                        page.locator("[data-shop-task-scope-params]").scroll_into_view_if_needed()
                        page.wait_for_timeout(250)
                        viewport_shot(
                            page, f"web-owner-{width}-task-scope-params-visible")
                        check(f"owner-{width}.param_groups_loaded",
                              sc_params["paramGroups"] >= 20,
                              sc_params["paramGroups"])
                        check(f"owner-{width}.params_no_overflow",
                              sc_params["docOverflow"] <= 2
                              and sc_params["panelOverflow"] <= 1,
                              (sc_params["docOverflow"],
                               sc_params["panelOverflow"]))
                        page.locator(
                            '[data-shop-task-scope-tab="modules"]').click()
                        page.wait_for_timeout(250)
                        sc_modules = page.evaluate(JS_SCOPE)
                        shot(page, f"web-owner-{width}-task-scope-modules")
                        check(f"owner-{width}.modules_no_overflow",
                              sc_modules["docOverflow"] <= 2
                              and sc_modules["panelOverflow"] <= 1,
                              (sc_modules["docOverflow"],
                               sc_modules["panelOverflow"]))
                        # Save a chat override on 390 to exercise mobile save.
                        if width == 390:
                            page.locator(
                                '[data-shop-task-scope-tab="tools"]').click()
                            page.wait_for_timeout(200)
                            page.locator(
                                '[data-shop-task-scope-tool="get_parameters"] select'
                            ).select_option("deny")
                            page.wait_for_timeout(150)
                            page.locator("[data-shop-admin-save]").click()
                            page.wait_for_selector(
                                "[data-shop-admin-editor]",
                                state="detached", timeout=20000)
                            page.wait_for_timeout(600)
                            state = visual_state()
                            chat_policy = ((state["chat_overrides"].get(
                                CHAT) or {}).get("overrides") or {}).get(
                                    SETTING_KEY)
                            check("owner-390.mobile_chat_save",
                                  (chat_policy or {}).get("tools", {}).get(
                                      "get_parameters") == "deny",
                                  chat_policy)
                            page.reload(wait_until="load")
                            page.wait_for_selector("[data-shop-page]",
                                                   timeout=30000)
                            page.wait_for_timeout(600)
                            open_task_scope(page)
                            after = page.evaluate(JS_SCOPE)
                            check("owner-390.mobile_reopen_no_overflow",
                                  after["docOverflow"] <= 2
                                  and after["panelOverflow"] <= 1, after)
                            page.locator(
                                '[data-shop-task-scope-tab="tools"]').click()
                            page.wait_for_timeout(200)
                            val = page.locator(
                                '[data-shop-task-scope-tool="send_message"] select'
                            ).input_value()
                            check("owner-390.mobile_inherit_global_deny",
                                  val == "", val)
                            saved_val = page.locator(
                                '[data-shop-task-scope-tool="get_parameters"] select'
                            ).input_value()
                            check("owner-390.mobile_reload_persisted",
                                  saved_val == "deny", saved_val)
                            page.locator(
                                '[data-shop-task-scope-tool="get_parameters"] select'
                            ).select_option("")
                            page.wait_for_timeout(100)
                            page.locator("[data-shop-admin-save]").click()
                            page.wait_for_selector(
                                "[data-shop-admin-editor]",
                                state="detached", timeout=20000)
                            page.wait_for_timeout(500)
                        else:
                            page.locator("[data-shop-admin-cancel]").click()
                            page.wait_for_selector(
                                "[data-shop-admin-editor]",
                                state="detached", timeout=15000)
                    finally:
                        ctx.close()

                # ── 4. Member storefront/admin denial across sizes ───────
                for width, height, mobile in (
                        (1280, 900, False), (390, 844, True),
                        (320, 640, True)):
                    ctx, page = boot_context(
                        browser, who="member", width=width, height=height,
                        mobile=mobile, chat=True)
                    try:
                        open_shop(page)
                        store = page.evaluate(JS_STOREFRONT)
                        shot(page, f"web-member-{width}-storefront")
                        check(f"member-{width}.storefront",
                              "task" in store["keys"] and store["open"],
                              store)
                        check(f"member-{width}.no_admin_open",
                              store["adminOpenVisible"] is False, store)
                        check(f"member-{width}.no_overflow",
                              store["overflow"] <= 2, store["overflow"])
                        check(f"member-{width}.no_error",
                              store["error"] == "", store["error"])
                    finally:
                        ctx.close()
                for chat in (True, False):
                    resp = httpx.get(
                        BASE + "/api/shop/admin/task-scope",
                        headers=headers("member", chat), timeout=20)
                    check(f"member.api_denied_{'chat' if chat else 'global'}",
                          resp.status_code == 403, resp.status_code)

                # ── 5. Mini App compact storefront (owner/member 390) ────
                for role in ("owner", "member"):
                    ctx, page = boot_context(
                        browser, who=role, width=390, height=844,
                        mobile=True, chat=True)
                    try:
                        open_shop(page, compact=True)
                        store = page.evaluate(JS_STOREFRONT)
                        shot(page, f"miniapp-{role}-390-storefront")
                        check(f"miniapp-{role}.compact",
                              store["compact"] is True, store["compact"])
                        check(f"miniapp-{role}.no_admin_shell",
                              store["adminOpenVisible"] is False, store)
                        check(f"miniapp-{role}.task_present",
                              "task" in store["keys"], store["keys"])
                        check(f"miniapp-{role}.no_overflow",
                              store["overflow"] <= 2, store["overflow"])
                    finally:
                        ctx.close()

                check("console.no_page_errors", not page_errors, page_errors)
                check("console.no_scope_errors",
                      not any("task_scope" in e for e in page_errors),
                      page_errors)
            finally:
                browser.close()

        summary = {
            "candidate_head": meta["head_commit"],
            "candidate_tree": meta["head_tree"],
            "surface": meta["surface"],
            "not_official_client": True,
            "checks_total": len(checks),
            "checks_passed": sum(1 for c in checks if c["ok"]),
            "checks_failed": sum(1 for c in checks if not c["ok"]),
            "checks": checks,
            "runs": runs,
            "console": console_log[-120:],
            "page_errors": page_errors,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        (json_dir / "playwright_scope_checks.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8")
        (raw_dir / "playwright_network.jsonl").write_text(
            "\n".join(json.dumps(item, ensure_ascii=False)
                      for item in network_log), encoding="utf-8")
        (raw_dir / "playwright_console.json").write_text(
            json.dumps(console_log, ensure_ascii=False, indent=2),
            encoding="utf-8")
        (raw_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({
            "total": summary["checks_total"],
            "passed": summary["checks_passed"],
            "failed": summary["checks_failed"],
            "head": summary["candidate_head"],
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
