#!/usr/bin/env python3
"""Independent Browser Use scenario for MODERATION-RELEASE-INTEGRATION-01 (349).

This script drives a real browser tab through the real product web/Mini App
stand for candidate 574df719d. It is the independent second driver (Browser
Use / browser_exec helpers, NOT Playwright): it opens a tab, sets the isolated
test WebApp initData/active chat in the origin storage, navigates to the real
shop route, clicks the task product and confirm controls with real pointer
events, enters the natural task text, waits for the canonical
task_schedule_unreachable refusal, captures DOM/API/state and screenshots.

How to run inside Browser Use `browser_exec` (Code Mode):

    path = "/scratch/worktrees/b09e23f3a1543f6e/MODERATION-RELEASE-INTEGRATION-349-EXEC/evidence/moderation-release-integration-349/scripts/browser_use_web_scenario.py"
    ns = {"__name__": "mod349_bu_scenario"}
    exec(compile(open(path, encoding="utf-8").read(), path, "exec"), ns)
    print(ns["run_scenario"]())

Expected base URL is the isolated stand started by scripts/web_stand.py
(default http://127.0.0.1:48450). Writes only under
evidence/moderation-release-integration-349/web/browser_use/.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path

BASE = os.environ.get("MOD349_BU_BASE", "http://127.0.0.1:48450").rstrip("/")
ROOT = Path(os.environ.get("MOD349_BU_ROOT", "/tmp/opencode/mod-349-web-root"))
OUT_DIR = Path(os.environ.get(
    "MOD349_BU_OUT",
    "/scratch/worktrees/b09e23f3a1543f6e/MODERATION-RELEASE-INTEGRATION-349-EXEC/"
    "evidence/moderation-release-integration-349/web/browser_use"))
META_PATH = ROOT / "executor_meta.json"

FORBIDDEN = [
    "task_schedule_unreachable", "schedule_unreachable", "offer_unavailable",
    "order_id", "session_id", "payload", "invoice", "authorized_unpaid",
    "awaiting_payment", "admin_bypass", "max_runs", "starts_at", "expires_at",
    "fingerprint", "callback_data", "NULL", "None", "json",
]
HEX_ID = re.compile(r"\b[0-9a-f]{16,}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-"
                    r"[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)

INSTRUMENT_JS = r"""
(function(){
  if (window.__buInstr) return;
  window.__buInstr = true;
  try {
    sessionStorage.setItem('adminbot.initData', __INIT__);
    localStorage.setItem('adminbot.active_chat_id', __CHAT__);
  } catch (e) {}
  window.__apiLog = [];
  window.__toastLog = [];
  window.__respLog = [];
  try {
    var of = window.fetch;
    window.fetch = function(input, init) {
      var url = (typeof input === 'string') ? input : ((input && input.url) || '');
      return of.apply(this, arguments).then(function(r) {
        try {
          if (url.indexOf('/api/shop/') === 0) {
            var clone = r.clone();
            clone.text().then(function(t) {
              try { window.__respLog.push({ms: Date.now(), url: url,
                status: r.status, body: String(t).slice(0, 6000)}); } catch (e) {}
            }).catch(function() {});
          }
        } catch (e) {}
        try { window.__apiLog.push({ms: Date.now(), url: url, status: r.status}); } catch (e) {}
        return r;
      }).catch(function(e) {
        try { window.__apiLog.push({ms: Date.now(), url: url, status: 'ERR',
          err: (e && e.name) || String(e)}); } catch (_) {}
        throw e;
      });
    };
  } catch (e) {}
  try {
    var seen = new WeakSet();
    var obs = new MutationObserver(function() {
      document.querySelectorAll('.toast').forEach(function(n) {
        if (seen.has(n)) return;
        seen.add(n);
        window.__toastLog.push({ms: Date.now(),
          text: (n.innerText || '').trim(), cls: String(n.className || '')});
      });
    });
    var start = function() { obs.observe(document.documentElement,
      {childList: true, subtree: true}); };
    if (document.documentElement) start();
    else document.addEventListener('DOMContentLoaded', start);
  } catch (e) {}
})();
"""

DOM_JS = r"""
(() => {
  const vw = innerWidth;
  const visible = (el) => {
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return s.display !== 'none' && s.visibility !== 'hidden'
      && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
  };
  const rectOf = (el) => {
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
            width: r.width, height: r.height};
  };
  const overflowNodes = [];
  for (const el of document.querySelectorAll('body *')) {
    if (!visible(el)) continue;
    if (el.closest('details:not([open])')) continue;
    const style = getComputedStyle(el);
    if (style.position === 'fixed') continue;
    const r = el.getBoundingClientRect();
    if (r.right > vw + 1 || r.left < -1) {
      overflowNodes.push({tag: el.tagName.toLowerCase(),
        cls: String(el.className || ''),
        text: (el.textContent || '').trim().slice(0, 80),
        left: Math.round(r.left), right: Math.round(r.right),
        width: Math.round(r.width)});
      if (overflowNodes.length >= 30) break;
    }
  }
  const modal = document.querySelector('[data-shop-checkout]');
  const notice = document.querySelector('[data-shop-checkout-notice]');
  const confirm = document.querySelector('[data-shop-confirm]');
  const panel = modal ? modal.querySelector('.shop-modal__panel') : null;
  const buttons = modal ? [...modal.querySelectorAll('button')].map(el => {
    const r = rectOf(el);
    return {text: (el.innerText || '').trim(), type: el.getAttribute('type'),
      disabled: !!el.disabled, visible: visible(el),
      clipped: el.scrollWidth > el.clientWidth + 1
        || el.scrollHeight > el.clientHeight + 1,
      right: Math.round(r.right), left: Math.round(r.left),
      width: Math.round(r.width)};
  }) : [];
  return {
    vw, vh: innerHeight,
    userAgent: navigator.userAgent,
    docScrollWidth: document.documentElement.scrollWidth,
    docClientWidth: document.documentElement.clientWidth,
    bodyScrollWidth: document.body.scrollWidth,
    pageOverflow: document.documentElement.scrollWidth
      > document.documentElement.clientWidth + 1,
    bodyOverflow: document.body.scrollWidth
      > document.documentElement.clientWidth + 1,
    overflowNodes,
    modalOpen: !!modal,
    modalAria: modal ? modal.getAttribute('aria-label') : null,
    modalTitle: modal ? (modal.querySelector('.shop-modal__title') || {}).innerText || '' : '',
    modalText: modal ? (modal.innerText || '').trim() : '',
    noticeText: notice ? (notice.innerText || '').trim() : '',
    noticeClass: notice ? String(notice.className || '') : '',
    noticeRole: notice ? notice.getAttribute('role') : null,
    confirmLabel: confirm ? (confirm.innerText || '').trim() : null,
    confirmDisabled: confirm ? !!confirm.disabled : null,
    fileInputCount: modal ? modal.querySelectorAll('input[type=file]').length : 0,
    buttons,
    modalScrollWidth: modal ? modal.scrollWidth : null,
    modalClientWidth: modal ? modal.clientWidth : null,
    panelScrollWidth: panel ? panel.scrollWidth : null,
    panelClientWidth: panel ? panel.clientWidth : null,
    modalRect: modal ? rectOf(modal) : null,
    panelRect: panel ? rectOf(panel) : null,
    bodyText: document.body.innerText,
    toasts: (window.__toastLog || []).slice(),
    apiLog: (window.__apiLog || []).slice(),
    respLog: (window.__respLog || []).slice(),
  };
})()
"""


def _eval_json(expression: str):
    value = js(expression)  # noqa: F821 - Browser Use helper
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def _center(selector: str) -> dict:
    value = _eval_json(
        "JSON.stringify((() => { const el = document.querySelector(%s);"
        " if (!el) return null; el.scrollIntoView({block:'center',"
        " inline:'center'}); const r = el.getBoundingClientRect();"
        " return {x: r.left + r.width/2, y: r.top + r.height/2,"
        " left: r.left, right: r.right, top: r.top, bottom: r.bottom,"
        " vw: innerWidth, vh: innerHeight}; })())"
        % json.dumps(selector))
    if not value:
        raise RuntimeError(f"selector not found for click: {selector}")
    time.sleep(0.15)
    # Re-read after scrollIntoView.
    value = _eval_json(
        "JSON.stringify((() => { const el = document.querySelector(%s);"
        " if (!el) return null; const r = el.getBoundingClientRect();"
        " return {x: r.left + r.width/2, y: r.top + r.height/2,"
        " left: r.left, right: r.right, top: r.top, bottom: r.bottom,"
        " vw: innerWidth, vh: innerHeight}; })())"
        % json.dumps(selector))
    if not value or value["x"] <= 0 or value["y"] <= 0 \
            or value["x"] >= value["vw"] or value["y"] >= value["vh"]:
        raise RuntimeError(f"element not clickable in viewport: {selector} {value}")
    return value


def _click_real(selector: str) -> None:
    center = _center(selector)
    click_at_xy(center["x"], center["y"])  # noqa: F821 - Browser Use helper


def _run_surface(meta: dict, *, surface: str, width: int, height: int,
                 mobile: bool) -> dict:
    path = "/web/#/shop" if surface == "main" else "/web/shop"
    rec = {
        "surface": surface, "path": path, "width": width, "height": height,
        "mobile_emulation": bool(mobile),
        "role": "member", "user_id": meta["member_identity"],
        "checks": {}, "failures": [],
    }
    new_tab("about:blank")  # noqa: F821 - Browser Use helper
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height,  # noqa: F821
        deviceScaleFactor=1, mobile=bool(mobile),
        screenWidth=width, screenHeight=height)
    if mobile:
        cdp("Emulation.setTouchEmulationEnabled", enabled=True,  # noqa: F821
            maxTouchPoints=1)
    else:
        cdp("Emulation.setTouchEmulationEnabled", enabled=False)  # noqa: F821
    init_script = INSTRUMENT_JS.replace(
        "__INIT__", json.dumps(meta["init_data_member"])
    ).replace("__CHAT__", json.dumps(str(meta["chat_id"])))
    cdp("Page.addScriptToEvaluateOnNewDocument", source=init_script)  # noqa: F821
    goto_url(BASE + path)  # noqa: F821
    wait_for_element('[data-shop-product="task"]', timeout=30, visible=True)  # noqa: F821
    time.sleep(0.8)
    try:
        js("document.querySelectorAll('.toast').forEach(function(n){"  # noqa: F821
           " n.remove(); }); 'ok'")
    except Exception:
        pass
    storefront = _eval_json(
        "JSON.stringify({count: document.querySelectorAll('[data-shop-product]').length,"
        " taskPrice: (document.querySelector('[data-shop-product=\"task\"] "
        ".shop-card__price') || {}).innerText || '',"
        " taskText: (document.querySelector('[data-shop-product=\"task\"]')"
        " || {}).innerText || '',"
        " compact: !!document.querySelector('[data-shop-page]'),"
        " storedInit: !!sessionStorage.getItem('adminbot.initData'),"
        " storedChat: localStorage.getItem('adminbot.active_chat_id'),"
        " instrumented: !!window.__buInstr})")
    rec["storefront"] = storefront

    _click_real('[data-shop-product="task"]')
    wait_for_element("[data-shop-checkout]", timeout=15, visible=True)  # noqa: F821
    time.sleep(0.3)
    wait_for_element("[data-shop-task-text]", timeout=10, visible=True)  # noqa: F821
    fill_input("[data-shop-task-text]",  # noqa: F821
               "Напоминай каждые 2 минуты, 3 раза")
    time.sleep(0.2)
    task_value = js(  # noqa: F821
        "document.querySelector('[data-shop-task-text]').value")
    rec["task_text_input_value"] = task_value
    js("window.__respLog = []; window.__apiLog = []; 'ok'")  # noqa: F821
    _click_real("[data-shop-confirm]")
    wait_for_element("[data-shop-checkout-notice]", timeout=20, visible=True)  # noqa: F821
    time.sleep(0.8)
    dom = _eval_json("JSON.stringify(" + DOM_JS + ")")
    if not isinstance(dom, dict):
        raise RuntimeError(f"DOM capture failed: {type(dom)} {dom!r}")
    visible = dom["bodyText"]
    notice = dom["noticeText"]
    checkout_resp = None
    for item in reversed(dom["respLog"]):
        if str(item.get("url", "")).endswith("/api/shop/checkout"):
            checkout_resp = item
            break
    resp_json = None
    if checkout_resp:
        try:
            resp_json = json.loads(checkout_resp.get("body") or "{}")
        except Exception:
            resp_json = None
    order_id = (resp_json or {}).get("order_id")
    state_after = _get_json(BASE + "/__executor__/state")
    planner = _get_json(BASE + "/__executor__/planner")
    order_row = next((o for o in state_after.get("orders", [])
                      if o.get("order_id") == order_id), None) if order_id else None
    invoices_after = state_after.get("invoices", [])
    ledger_for_order = ((state_after.get("ledger") or {}).get(order_id, [])
                        if order_id else [])
    forbidden_hits = [
        tok for tok in FORBIDDEN
        if re.search(r"(?<![\w])" + re.escape(tok) + r"(?![\w])", visible, re.I)]
    if "{" in visible or "}" in visible:
        forbidden_hits.append("json-brace")
    hex_hits = HEX_ID.findall(visible)
    expected_phrases = [
        "Срок расписания уже не совпадает с планом",
        "успевает 1 из 3 запусков",
        "Подтвердите обновлённое расписание",
        "звёзды не списаны",
    ]
    checks = {
        "storage_and_instrumentation_active": (
            storefront.get("storedInit") is True
            and storefront.get("storedChat") == str(meta["chat_id"])
            and storefront.get("instrumented") is True),
        "catalog_task_paid": ("7 ★" in str(storefront.get("taskPrice") or "")
                              or "7 ★" in str(storefront.get("taskText") or "")),
        "task_text_input_exact": (
            task_value == "Напоминай каждые 2 минуты, 3 раза"),
        "checkout_modal_open": dom["modalOpen"] is True,
        "checkout_response_200": bool(
            checkout_resp and checkout_resp.get("status") == 200),
        "response_status_offer_unavailable": (
            (resp_json or {}).get("status") == "offer_unavailable"),
        "response_reason_schedule_unreachable": (
            (resp_json or {}).get("reason") == "schedule_unreachable"),
        "notice_visible": bool(notice),
        "notice_expected_phrases": all(p in notice for p in expected_phrases),
        "notice_not_generic_only": (
            "Покупка не начата. Попробуйте ещё раз." not in notice),
        "notice_role_status": dom["noticeRole"] == "status",
        "modal_still_open_after_refusal": dom["modalOpen"] is True,
        "confirm_enabled_after_refusal": dom["confirmDisabled"] is False,
        "no_internal_tokens": not forbidden_hits,
        "no_service_hex_ids": not hex_hits,
        "no_page_overflow": not dom["pageOverflow"],
        "no_body_overflow": not dom["bodyOverflow"],
        "no_overflow_nodes": not dom["overflowNodes"],
        "no_clipped_buttons": all(not b["clipped"] for b in dom["buttons"]),
        "modal_within_viewport_width": bool(
            dom["modalRect"]
            and dom["modalRect"]["right"] <= width + 1
            and dom["modalRect"]["left"] >= -1),
        "no_horizontal_modal_scroll": bool(
            dom["modalScrollWidth"] is not None
            and dom["modalScrollWidth"] <= dom["modalClientWidth"] + 1
            and dom["panelScrollWidth"] <= dom["panelClientWidth"] + 1),
        "response_message_matches_notice": bool(
            resp_json and resp_json.get("message") == notice),
        "order_created_quoted_not_invoiced": bool(
            order_row is not None
            and order_row.get("status") == "quoted"
            and order_row.get("payment") is None
            and not ledger_for_order
            and order_id not in {
                str(inv.get("order_id") or inv.get("payload") or "")
                for inv in invoices_after}),
        "planner_called_with_request": any(
            c.get("text") == "Напоминай каждые 2 минуты, 3 раза"
            for c in (planner.get("calls") or [])),
        "no_boot_shop_non200": all(
            c.get("status") == 200 for c in dom["apiLog"]
            if str(c.get("url", "")).startswith("/api/shop")),
    }
    rec.update({
        "storefront": storefront,
        "notice_text": notice,
        "notice_class": dom["noticeClass"],
        "modal_text": dom["modalText"],
        "checkout_response": checkout_resp,
        "checkout_response_json": resp_json,
        "planner_at_capture": planner,
        "state_after": {
            "order_id": order_id,
            "order_row": order_row,
            "invoices_count": len(invoices_after),
            "ledger_for_order": ledger_for_order,
            "balance_xtr": state_after.get("balance_xtr"),
        },
        "dom": {
            "vw": dom["vw"], "vh": dom["vh"],
            "userAgent": dom["userAgent"],
            "docScrollWidth": dom["docScrollWidth"],
            "docClientWidth": dom["docClientWidth"],
            "bodyScrollWidth": dom["bodyScrollWidth"],
            "overflowNodes": dom["overflowNodes"],
            "buttons": dom["buttons"],
            "confirmLabel": dom["confirmLabel"],
            "confirmDisabled": dom["confirmDisabled"],
            "modalRect": dom["modalRect"],
            "modalScrollWidth": dom["modalScrollWidth"],
            "modalClientWidth": dom["modalClientWidth"],
            "panelScrollWidth": dom["panelScrollWidth"],
            "panelClientWidth": dom["panelClientWidth"],
            "forbidden_hits": forbidden_hits,
            "service_hex_ids": hex_hits,
            "toasts": dom["toasts"],
            "apiLog": dom["apiLog"],
            "respLog": dom["respLog"],
            "visibleText": visible,
        },
        "checks": checks,
    })
    rec["failures"] = [k for k, v in checks.items() if not v]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    vp_path = OUT_DIR / f"task-schedule-unreachable-{surface}-{width}-viewport.png"
    full_path = OUT_DIR / f"task-schedule-unreachable-{surface}-{width}-full.png"
    capture_screenshot(path=str(vp_path), full=False)  # noqa: F821
    capture_screenshot(path=str(full_path), full=True)  # noqa: F821
    rec["screenshots"] = {
        "viewport": str(vp_path),
        "full": str(full_path),
        "viewport_bytes": vp_path.stat().st_size
        if vp_path.exists() else None,
        "full_bytes": full_path.stat().st_size if full_path.exists() else None,
    }
    return rec


def run_scenario() -> dict:
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    if meta.get("candidate") != "574df719dcb18626f828e258c708552105e5e026":
        raise SystemExit("unexpected Browser Use stand candidate")
    if meta.get("app_version") != "2.58.348":
        raise SystemExit("unexpected Browser Use stand version")
    if meta.get("dirty_product_files"):
        raise SystemExit("product worktree dirty during Browser Use stand start")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    runs = []
    for surface, width, height, mobile in (
            ("main", 1280, 900, False),
            ("main", 390, 844, True),
            ("compact", 390, 844, True)):
        try:
            runs.append(_run_surface(
                meta, surface=surface, width=width, height=height,
                mobile=mobile))
        except Exception as exc:
            import traceback
            runs.append({
                "surface": surface, "width": width, "height": height,
                "failures": ["exception"],
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc()[:2000],
            })
    final_state = _get_json(BASE + "/__executor__/state")
    planner = _get_json(BASE + "/__executor__/planner")
    failures = [{"surface": r.get("surface"), "width": r.get("width"),
                 "failures": r.get("failures")} for r in runs if r.get("failures")]
    aggregate = {
        "all_runs_pass": not failures,
        "invoices_total": len(final_state.get("invoices", [])),
        "orders_all_quoted": all(
            o.get("status") == "quoted" and o.get("payment") is None
            for o in final_state.get("orders", [])),
        "ledger_empty_for_all_orders": all(
            not entries for entries in (final_state.get("ledger") or {}).values()),
        "balance_xtr": final_state.get("balance_xtr"),
        "planner_calls": planner.get("calls", []),
    }
    summary = {
        "schema": "moderation-release-integration-349/web-browser-use/v1",
        "driver": "Browser Use browser_exec/browser_screenshot (own Chromium temp profile)",
        "candidate": meta["candidate"],
        "candidate_tree": meta["candidate_tree"],
        "code_commit": meta["code_commit"],
        "code_tree": meta["code_tree"],
        "version": meta["app_version"],
        "base_url": BASE,
        "not_real_telegram": True,
        "surface": ("web/Mini App buyer error state for task_schedule_unreachable "
                    "on representative main 1280/390 and compact 390"),
        "identities": {
            "chat_id": meta["chat_id"],
            "owner_id": meta["owner_id"],
            "member_identity": meta["member_identity"],
        },
        "stand": {
            "catalog_task_for_member": meta["catalog_task_for_member"],
            "task_planner_fixture": meta["task_planner_fixture"],
        },
        "aggregate": aggregate,
        "runs": runs,
        "failures": failures,
        "verdict": "PASS" if (
            not failures and aggregate["invoices_total"] == 0
            and aggregate["orders_all_quoted"]
            and aggregate["ledger_empty_for_all_orders"]) else "FAIL",
    }
    (OUT_DIR / "results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return {
        "verdict": summary["verdict"],
        "runs": [{"surface": r.get("surface"), "width": r.get("width"),
                  "failures": r.get("failures"),
                  "notice": r.get("notice_text"),
                  "screenshots": r.get("screenshots")} for r in runs],
        "aggregate": aggregate,
        "results_file": str(OUT_DIR / "results.json"),
    }
