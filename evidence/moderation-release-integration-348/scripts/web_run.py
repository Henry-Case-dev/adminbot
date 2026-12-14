#!/usr/bin/env python3
"""Candidate-bound Playwright render of the web/Mini App schedule refusal state.

Drives the real product web app served by scripts/web_stand.py from the exact
candidate worktree. Only the external Telegram/Stars/settings-storage boundary
and the task planner (LLM) are simulated. Captures screenshots, DOM, network
responses and independent state reads for the member at 320/390/1280 plus the
compact Mini App page at 390.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1]
WEB = OUT / "web"
PNG = WEB / "png"
JSON = WEB / "json"
HTML = WEB / "html"
CHROMIUM = "/usr/bin/chromium"
FORBIDDEN = [
    "task_schedule_unreachable", "schedule_unreachable", "offer_unavailable",
    "order_id", "session_id", "payload", "invoice", "authorized_unpaid",
    "awaiting_payment", "admin_bypass", "max_runs", "starts_at", "expires_at",
    "fingerprint", "callback_data", "NULL", "None", "json",
]
HEX_ID = re.compile(r"\b[0-9a-f]{16,}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-"
                    r"[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)

INSTRUMENT = r"""
(function(){
  if(window.__exInstr) return; window.__exInstr=true;
  window.__apiLog=[]; window.__toastLog=[]; window.__respLog=[];
  try{
    var of=window.fetch;
    window.fetch=function(input,init){
      var url=(typeof input==='string')?input:((input&&input.url)||'');
      return of.apply(this,arguments).then(function(r){
        try{
          if(url.indexOf('/api/shop/')===0){
            var clone=r.clone();
            clone.text().then(function(t){
              try{window.__respLog.push({ms:Date.now(),url:url,status:r.status,
                body:String(t).slice(0,6000)});}catch(e){}
            }).catch(function(){});
          }
        }catch(e){}
        try{window.__apiLog.push({ms:Date.now(),url:url,status:r.status});}catch(e){}
        return r;
      }).catch(function(e){
        try{window.__apiLog.push({ms:Date.now(),url:url,status:'ERR',err:(e&&e.name)||String(e)});}catch(_){}
        throw e;
      });
    };
  }catch(e){}
  try{
    var seen=new WeakSet();
    var obs=new MutationObserver(function(){
      document.querySelectorAll('.toast').forEach(function(n){
        if(seen.has(n))return; seen.add(n);
        window.__toastLog.push({ms:Date.now(),text:(n.innerText||'').trim(),cls:String(n.className||'')});
      });
    });
    var start=function(){obs.observe(document.documentElement,{childList:true,subtree:true});};
    if(document.documentElement)start();
    else document.addEventListener('DOMContentLoaded',start);
  }catch(e){}
})();
"""

DOM_JS = r"""
() => {
  const vw = innerWidth;
  const visible = (el) => {
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return s.display !== 'none' && s.visibility !== 'hidden'
      && parseFloat(s.opacity || '1') > 0 && r.width > 0 && r.height > 0;
  };
  const rectOf = (el) => { const r = el.getBoundingClientRect(); return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height}; };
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
  const modalRect = modal ? rectOf(modal) : null;
  const panelRect = panel ? rectOf(panel) : null;
  return {
    vw,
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
    modalRect,
    panelRect,
    bodyText: document.body.innerText,
    toasts: (window.__toastLog || []).map(x => Object.assign({}, x)),
    apiLog: (window.__apiLog || []).map(x => Object.assign({}, x)),
    respLog: (window.__respLog || []).map(x => Object.assign({}, x)),
  };
}
"""


def boot_ctx(browser, *, meta, width, height, mobile):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1, is_mobile=mobile, has_touch=mobile)
    init = meta["init_data_member"]
    chat = str(meta["chat_id"])
    ctx.add_init_script(
        "if(location.origin.startsWith('http://127.0.0.1')){"
        "try{sessionStorage.setItem('adminbot.initData', %s);"
        "localStorage.setItem('adminbot.active_chat_id', %s);}catch(e){}}"
        % (json.dumps(init), json.dumps(chat)))
    ctx.add_init_script(INSTRUMENT)
    return ctx


def run_surface(browser, base, meta, *, surface, width, height):
    mobile = width < 1000
    path = "/web/#/shop" if surface == "main" else "/web/shop"
    ctx = boot_ctx(browser, meta=meta, width=width, height=height,
                   mobile=mobile)
    page = ctx.new_page()
    rec: dict = {
        "surface": surface, "path": path, "width": width, "height": height,
        "role": "member", "user_id": meta["member_identity"],
        "checks": {}, "failures": [],
    }
    try:
        page.goto(base + path, wait_until="load", timeout=60000)
        page.wait_for_selector('[data-shop-product="task"]', timeout=30000)
        page.wait_for_timeout(800)
        try:
            page.wait_for_function(
                "() => !document.querySelectorAll('.toast').length",
                timeout=5500)
        except Exception:      # noqa: BLE001
            pass
        storefront = page.evaluate("""() => ({
          count: document.querySelectorAll('[data-shop-product]').length,
          taskPrice: (document.querySelector('[data-shop-product="task"] .shop-card__price') || {}).innerText || '',
          taskText: (document.querySelector('[data-shop-product="task"]') || {}).innerText || '',
          compact: !!document.querySelector('[data-shop-page]'),
          bodyText: document.body.innerText
        })""")
        rec["storefront"] = storefront

        page.locator('[data-shop-product="task"]').first.click()
        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
        page.wait_for_timeout(300)
        page.locator('[data-shop-task-text]').fill(
            "Напоминай каждые 2 минуты, 3 раза")
        page.wait_for_timeout(150)
        page.evaluate("() => { window.__respLog = []; }")
        page.locator("[data-shop-confirm]").click()
        page.wait_for_selector("[data-shop-checkout-notice]", timeout=20000)
        page.wait_for_timeout(500)
        dom = page.evaluate(DOM_JS)
        visible = dom["bodyText"]
        modal_text = dom["modalText"]
        notice = dom["noticeText"]

        # find /api/shop/checkout response
        checkout_resp = None
        for item in reversed(dom["respLog"]):
            if str(item.get("url", "")).endswith("/api/shop/checkout"):
                checkout_resp = item
                break
        resp_json = None
        if checkout_resp:
            try:
                resp_json = json.loads(checkout_resp.get("body") or "{}")
            except Exception:      # noqa: BLE001
                resp_json = None
        order_id = (resp_json or {}).get("order_id")

        state_after = httpx.get(base + "/__executor__/state", timeout=20).json()
        order_row = next((o for o in state_after.get("orders", [])
                          if o.get("order_id") == order_id), None) \
            if order_id else None
        invoices_after = state_after.get("invoices", [])
        ledger_for_order = (state_after.get("ledger") or {}).get(order_id, []) \
            if order_id else []
        planner = httpx.get(base + "/__executor__/planner", timeout=20).json()

        forbidden_hits = [
            tok for tok in FORBIDDEN
            if re.search(r"(?<![\w])" + re.escape(tok) + r"(?![\w])",
                         visible, re.I)]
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
            "catalog_task_paid": "7 ★" in storefront["taskPrice"]
                                or "7 ★" in storefront["taskText"],
            "checkout_modal_open": dom["modalOpen"] is True,
            "checkout_response_200": bool(checkout_resp and
                                          checkout_resp.get("status") == 200),
            "response_status_offer_unavailable": (
                (resp_json or {}).get("status") == "offer_unavailable"),
            "response_reason_schedule_unreachable": (
                (resp_json or {}).get("reason") == "schedule_unreachable"),
            "notice_visible": bool(notice),
            "notice_expected_phrases": all(p in notice
                                           for p in expected_phrases),
            "notice_not_generic_only": (
                "Покупка не начата. Попробуйте ещё раз."
                not in notice),
            "notice_role_status": dom["noticeRole"] == "status",
            "modal_still_open_after_refusal": dom["modalOpen"] is True,
            "confirm_enabled_after_refusal": (
                dom["confirmDisabled"] is False),
            "no_internal_tokens": not forbidden_hits,
            "no_service_hex_ids": not hex_hits,
            "no_page_overflow": not dom["pageOverflow"],
            "no_body_overflow": not dom["bodyOverflow"],
            "no_overflow_nodes": not dom["overflowNodes"],
            "no_clipped_buttons": all(not b["clipped"]
                                      for b in dom["buttons"]),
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
                and not invoices_after),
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
            "modal_text": modal_text,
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
                "vw": dom["vw"],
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
            },
            "checks": checks,
        })
        rec["failures"] = [k for k, v in checks.items() if not v]
        shot = PNG / f"task-schedule-unreachable-{surface}-{width}.png"
        page.screenshot(path=str(shot), full_page=False)
        rec["screenshot"] = str(shot.relative_to(OUT))
        modal = page.locator("[data-shop-checkout]")
        mshot = PNG / f"task-schedule-unreachable-{surface}-{width}-modal.png"
        modal.screenshot(path=str(mshot))
        rec["modal_screenshot"] = str(mshot.relative_to(OUT))
        if surface == "main":
            (HTML / f"task-schedule-unreachable-main-{width}.html").write_text(
                page.content(), encoding="utf-8")

        # Additional candidate-bound avatar modal capture at the same width.
        page.locator("[data-shop-checkout] .shop-modal__close").first.click()
        page.wait_for_timeout(300)
        page.locator('[data-shop-product="avatar"]').first.click()
        page.wait_for_selector("[data-shop-checkout]", timeout=15000)
        page.wait_for_timeout(300)
        avdom = page.evaluate(DOM_JS)
        av_text = avdom["modalText"]
        av_forbidden = [
            tok for tok in ("fingerprint", "callback_data", "session_id",
                            "order_id", "payload", "NULL", "None")
            if re.search(r"(?<![\w])" + re.escape(tok) + r"(?![\w])",
                         avdom["bodyText"], re.I)]
        av_checks = {
            "avatar_modal_open": avdom["modalOpen"] is True,
            "avatar_modal_expected_phrases": all(
                p in av_text for p in (
                    "Сменить аватар",
                    "Пришлите фотографию в чат или ответьте ею на сообщение "
                    "с просьбой. Здесь файл выбрать нельзя.",
                    "Аватар меняется во всех чатах.",
                    "Тариф", "Срок", "Стоимость")),
            "avatar_no_file_input": avdom["fileInputCount"] == 0,
            "avatar_confirm_disabled": avdom["confirmDisabled"] is True,
            "avatar_btn_chat_photo": (
                (avdom["confirmLabel"] or "").strip() == "Пришлите фото в чат"),
            "avatar_no_overflow": (
                not avdom["pageOverflow"] and not avdom["bodyOverflow"]
                and not avdom["overflowNodes"]
                and not any(b["clipped"] for b in avdom["buttons"])),
            "avatar_no_internal_tokens": not av_forbidden,
        }
        rec["avatar_modal"] = {
            "text": av_text,
            "summary": (avdom["modalText"] or ""),
            "confirmLabel": avdom["confirmLabel"],
            "confirmDisabled": avdom["confirmDisabled"],
            "fileInputCount": avdom["fileInputCount"],
            "forbidden_hits": av_forbidden,
            "checks": av_checks,
            "failures": [k for k, v in av_checks.items() if not v],
        }
        ashot = PNG / f"avatar-modal-{surface}-{width}.png"
        page.screenshot(path=str(ashot), full_page=False)
        rec["avatar_modal"]["screenshot"] = str(ashot.relative_to(OUT))
        rec["failures"].extend(
            "avatar:" + k for k in rec["avatar_modal"]["failures"])
    except Exception as exc:      # noqa: BLE001
        import traceback
        rec["failures"].append("exception")
        rec["error"] = f"{type(exc).__name__}: {exc}"
        rec["traceback"] = traceback.format_exc()[:2000]
    finally:
        ctx.close()
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:48448")
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    base = args.base.rstrip("/")
    root = Path(args.root)
    meta = json.loads((root / "executor_meta.json").read_text(encoding="utf-8"))
    if meta.get("candidate") != "1fa059a40d4d141e78821edc6cba1ba034c58bac":
        raise SystemExit("unexpected candidate commit")
    if meta.get("code_tree") != "6865f72d18183cf0b5cf73a5c9ef5f8f9349be77":
        raise SystemExit("unexpected code tree")
    if meta.get("app_version") != "2.58.348":
        raise SystemExit("unexpected app version")
    if meta.get("dirty_product_files"):
        raise SystemExit("product worktree dirty during stand start")
    PNG.mkdir(parents=True, exist_ok=True)
    JSON.mkdir(parents=True, exist_ok=True)
    HTML.mkdir(parents=True, exist_ok=True)
    runs: list[dict] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, executable_path=CHROMIUM,
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        chromium_version = browser.version
        for width, height in ((320, 720), (390, 844), (1280, 900)):
            runs.append(run_surface(browser, base, meta, surface="main",
                                    width=width, height=height))
        runs.append(run_surface(browser, base, meta, surface="compact",
                                width=390, height=844))
        browser.close()
    final_state = httpx.get(base + "/__executor__/state", timeout=20).json()
    planner = httpx.get(base + "/__executor__/planner", timeout=20).json()
    failures = [{"surface": r["surface"], "width": r["width"],
                 "failures": r["failures"]} for r in runs if r["failures"]]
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
        "schema": "moderation-release-integration-348/web/v1",
        "candidate": meta["candidate"],
        "candidate_tree": meta["candidate_tree"],
        "code_commit": meta["code_commit"],
        "code_tree": meta["code_tree"],
        "version": meta["app_version"],
        "browser": "Playwright Chromium " + chromium_version,
        "chromium_executable": CHROMIUM,
        "base_url": base,
        "not_real_telegram": True,
        "surface": ("web/Mini App buyer error state for task_schedule_unreachable "
                    "(main 320/390/1280, compact 390) + candidate-bound avatar modal"),
        "identities": {
            "chat_id": meta["chat_id"],
            "owner_id": meta["owner_id"],
            "member_identity": meta["member_identity"],
        },
        "stand": {
            "catalog_task_for_member": meta["catalog_task_for_member"],
            "task_planner_fixture": meta["task_planner_fixture"],
            "membership": meta["membership"],
            "avatar_wiring": "real preflight + target validator + checkout abort",
        },
        "aggregate": aggregate,
        "runs": runs,
        "failures": failures,
        "verdict": "PASS" if not failures and aggregate["invoices_total"] == 0 \
            and aggregate["orders_all_quoted"] \
            and aggregate["ledger_empty_for_all_orders"] else "FAIL",
    }
    (JSON / "results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({
        "verdict": summary["verdict"],
        "runs": [{"surface": r["surface"], "width": r["width"],
                  "failures": r["failures"],
                  "notice": r.get("notice_text"),
                  "screenshot": r.get("screenshot")} for r in runs],
        "aggregate": aggregate,
        "browser": summary["browser"],
    }, ensure_ascii=False, indent=2))
    return 0 if summary["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
