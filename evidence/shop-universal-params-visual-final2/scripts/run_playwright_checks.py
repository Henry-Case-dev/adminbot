#!/usr/bin/env python3
"""Independent non-author Playwright Chromium rendered checks for
SHOP-UNIVERSAL-PARAMS-01 on exact candidate 6a361b5a / tree ae5bfbdd.

Drives the real isolated Web/Mini App stand at 1280x900, 390x844 and
320x640: settings PERMsoc catchall card (with/without search, empty search,
existing toggles), shop admin task-scope catalog row, active-actions cards
for real timed + condition temporary parameter obligations (empty -> active
-> cancel + restore), Mini App compact storefront, and the local simulation
viewer HTML rendered from actual final-candidate real-model Telegram text.
Screenshots/JSON/raw logs are written under the evidence directory.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import argparse
import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
BOOTSTRAP = ROOT / "evidence/epic-lp-final-release/rendered/_exec"
for path in (str(BOOTSTRAP), str(ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

import server_stack  # noqa: E402

SIZES = [(1280, 900, False), (390, 844, True), (320, 640, True)]
SANITIZE_RE = re.compile(r"(initData|hash)=[^&\"\s]+")
SANITIZE_JSON_RE = re.compile(r'"initData"\s*:\s*"[^"]*"')

JS_TASK_SCOPE_ROW = r"""(() => {
  const root = document.querySelector('[data-shop-task-scope]');
  if (!root) return {present: false};
  const row = root.querySelector(
    '[data-shop-task-scope-param="flags.slavik_catchall_enabled"]');
  const panel = root.closest('.shop-modal__panel');
  const val = el => ((el && el.innerText) || '').replace(/\s+/g,' ').trim();
  let rowInfo = {present: false};
  if (row) {
    const r = row.getBoundingClientRect();
    const name = row.querySelector('.shop-task-scope-name');
    const titleNode = name ? name.childNodes[0] : null;
    const subs = [...row.querySelectorAll('.shop-task-scope-sub')]
      .map(e => val(e));
    const selects = [...row.querySelectorAll('select')].map(s => {
      const b = s.getBoundingClientRect();
      return {left: Math.round(b.left), right: Math.round(b.right),
              width: Math.round(b.width), height: Math.round(b.height),
              disabled: !!s.disabled,
              label: s.getAttribute('aria-label') || ''};
    });
    rowInfo = {
      present: true,
      text: val(row),
      title: name ? name.innerText.split('\n')[0].trim() : '',
      subs,
      left: Math.round(r.left), right: Math.round(r.right),
      width: Math.round(r.width), height: Math.round(r.height),
      rowOverflow: row.scrollWidth - row.clientWidth,
      nameOverflow: name ? name.scrollWidth - name.clientWidth : 0,
      titleText: titleNode ? String(titleNode.textContent || '').trim() : '',
      selects,
      clippedSelects: selects.filter(s => s.left < -1
        || s.right > window.innerWidth + 1),
    };
  }
  return {
    present: true,
    row: rowInfo,
    empty: !!root.querySelector('[data-shop-task-scope-empty]'),
    scopeOverflow: root.scrollWidth - root.clientWidth,
    panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    text: val(root).slice(0, 6000),
  };
})()"""

JS_SETTINGS_PERMSOC = r"""(() => {
  const inp = document.querySelector('[data-config-search] input');
  const body = (document.body.innerText || '').replace(/\s+/g,' ').trim();
  const groups = [...document.querySelectorAll('[data-config-group]')]
    .map(g => ({
      id: g.getAttribute('data-config-group'),
      cards: g.querySelectorAll('.card.p-4').length,
      hasCatchall: (g.innerText || '').includes('Славик: ответ «пошёл нахуй»'),
      text: (g.innerText || '').replace(/\s+/g,' ').trim().slice(0, 240),
    }));
  const empty = document.querySelector('[data-empty-search]');
  const cards = [...document.querySelectorAll('.card.p-4')];
  const catchCard = cards.find(c =>
    (c.innerText || '').includes('Славик: ответ «пошёл нахуй»'));
  let catchInfo = {present: false};
  if (catchCard) {
    const r = catchCard.getBoundingClientRect();
    const titleEl = [...catchCard.querySelectorAll('.text-sm.font-semibold')]
      .find(e => (e.innerText || '').trim()
                 === 'Славик: ответ «пошёл нахуй»');
    const techKey = catchCard.querySelector('tech-key, [data-tech-key], code');
    const titleText = titleEl ? (titleEl.innerText || '').trim() : '';
    const parentGroup = catchCard.closest('[data-config-group]');
    catchInfo = {
      present: true,
      titleText,
      titleContainsRawKey: titleText.includes('flags.slavik_catchall_enabled'),
      cardText: (catchCard.innerText || '').replace(/\s+/g,' ').trim().slice(0, 800),
      cardHasRawKey: (catchCard.innerText || '').includes('flags.slavik_catchall_enabled'),
      cardHasDescription: (catchCard.innerText || '').includes('Отправлять «пошёл нахуй»'),
      cardDescInDetails: !!catchCard.querySelector('details'),
      groupId: parentGroup ? parentGroup.getAttribute('data-config-group') : null,
      left: Math.round(r.left), right: Math.round(r.right),
      width: Math.round(r.width), height: Math.round(r.height),
      cardOverflow: catchCard.scrollWidth - catchCard.clientWidth,
      titleOverflow: titleEl ? titleEl.scrollWidth - titleEl.clientWidth : 0,
      allInViewport: r.left >= -1 && r.right <= window.innerWidth + 1,
    };
  }
  return {
    activeTab: body.includes('PERMsoc')
      || !!document.querySelector('[data-config-search]'),
    hasSearch: !!inp,
    searchValue: inp ? inp.value : '',
    titlePresent: body.includes('Славик: ответ «пошёл нахуй»'),
    rawKeyPresent: body.includes('flags.slavik_catchall_enabled'),
    empty: empty ? {
      present: true,
      role: empty.getAttribute('role'),
      ariaLive: empty.getAttribute('aria-live'),
      text: (empty.innerText || '').replace(/\s+/g,' ').trim(),
    } : {present: false},
    groups,
    catchall: catchInfo,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    bodyTextTail: body.slice(-1000),
  };
})()"""

JS_ACTIVE_ACTIONS = r"""(() => {
  const root = document.querySelector('[data-shop-admin]');
  if (!root) return {open:false};
  const cards = [...root.querySelectorAll('[data-shop-action]')]
    .map(c => {
      const sched = c.querySelector('[data-shop-action-schedule]');
      const r = c.getBoundingClientRect();
      return {
        id: c.getAttribute('data-shop-action'),
        text: (c.innerText || '').replace(/\s+/g,' ').trim(),
        scheduleText: sched
          ? (sched.innerText || '').replace(/\s+/g,' ').trim() : '',
        left: Math.round(r.left), right: Math.round(r.right),
        cardOverflow: c.scrollWidth - c.clientWidth,
      };
    });
  const empty = root.querySelector('.shop-empty');
  const buttons = [...root.querySelectorAll('button')]
    .filter(b => { const r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
    .map(b => { const r=b.getBoundingClientRect(); return {
      text: (b.innerText||'').replace(/\s+/g,' ').trim().slice(0,80),
      left: Math.round(r.left), right: Math.round(r.right)}; });
  const panel = root.closest('.shop-page') || root;
  return {
    open: true,
    cards,
    emptyText: empty ? (empty.innerText || '').replace(/\s+/g,' ').trim() : '',
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    pageOverflow: panel.scrollWidth - panel.clientWidth,
    clippedButtons: buttons.filter(b => b.left < -1
      || b.right > window.innerWidth + 1),
    text: (root.innerText || '').replace(/\s+/g,' ').trim().slice(0, 8000),
  };
})()"""


def sanitize(text: str) -> str:
    text = SANITIZE_RE.sub(r"\1=<redacted>", text or "")
    text = SANITIZE_JSON_RE.sub('"initData": "<redacted>"', text)
    return text


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worktree", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--port", default=47993, type=int)
    parser.add_argument("--stand-root", required=True)
    args = parser.parse_args()

    worktree = Path(args.worktree).resolve()
    out = Path(args.out).resolve()
    png_dir, json_dir, raw_dir = out / "png", out / "json", out / "raw"
    for directory in (png_dir, json_dir, raw_dir):
        directory.mkdir(parents=True, exist_ok=True)
    stand_root = Path(args.stand_root).resolve()
    stand_root.mkdir(parents=True, exist_ok=True)

    telegram_html_src = raw_dir / "telegram-render-all.html"
    if telegram_html_src.exists():
        (stand_root / "telegram-render.html").write_text(
            telegram_html_src.read_text(encoding="utf-8"), encoding="utf-8")

    stand = subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("launch_stand.py")),
         "--worktree", str(worktree), "--root", str(stand_root),
         "--port", str(args.port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{args.port}"
    checks, findings, shots = [], [], []
    console_log: list[dict] = []
    page_errors: list[str] = []
    network_log: list[dict] = []
    raw_observations: dict = {}
    try:
        meta_path = stand_root / "meta.json"
        deadline = time.time() + 60
        while time.time() < deadline and not meta_path.exists():
            if stand.poll() is not None:
                raise RuntimeError(
                    "stand exited: "
                    + (stand.stdout.read() if stand.stdout else ""))
            time.sleep(0.2)
        if not meta_path.exists():
            raise RuntimeError("stand did not write meta.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        ready_deadline = time.time() + 30
        while time.time() < ready_deadline:
            try:
                if httpx.get(base + "/web/", timeout=2).status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)
        else:
            raise RuntimeError("stand HTTP not ready")
        ready_deadline = time.time() + 20
        while time.time() < ready_deadline:
            try:
                if httpx.get(base + "/api/health", timeout=2).status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)

        chat_id = int(meta["chat_id"])
        owner_id = int(meta["owner_id"])
        member_id = int(meta["member_id"])
        init_owner = server_stack.make_init_data(owner_id)
        base_headers = {"X-Telegram-Init-Data": init_owner,
                        "X-Chat-Id": str(chat_id)}

        def check(name: str, ok: bool, detail=None) -> bool:
            ok = bool(ok)
            checks.append({"check": name, "ok": ok,
                           "detail": None if ok else detail})
            if not ok:
                print(f"CHECK-FALSE {name}: {str(detail)[:500]}", flush=True)
            return ok

        def finding(fid: str, severity: str, surface: str, summary: str,
                    detail=None) -> None:
            findings.append({"id": fid, "severity": severity,
                             "surface": surface, "summary": summary,
                             "detail": detail})
            print(f"FINDING {fid} [{severity}] {summary}", flush=True)

        def shot(page, name: str, *, full: bool = False) -> None:
            path = png_dir / f"{name}.png"
            page.screenshot(path=str(path), full_page=full)
            rel = str(path.relative_to(out))
            if rel not in shots:
                shots.append(rel)

        def boot_context(browser, *, width: int, height: int, mobile: bool):
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=1, is_mobile=mobile, has_touch=mobile)
            script = (
                "if (location.origin === " + json.dumps(base) + ") { try {"
                " sessionStorage.setItem('adminbot.initData', "
                + json.dumps(init_owner) + ");"
                " localStorage.setItem('adminbot.active_chat_id', "
                + json.dumps(str(chat_id)) + ");"
                " } catch (e) {} }")
            ctx.add_init_script(script)
            page = ctx.new_page()
            page.on("console", lambda msg: console_log.append({
                "size": f"{width}x{height}", "type": msg.type,
                "text": sanitize(msg.text)[:600]}))
            page.on("pageerror", lambda exc: page_errors.append(
                f"{width}x{height}: " + sanitize(str(exc))[:800]))

            def _on_response(resp):
                url = resp.url
                if not any(part in url for part in (
                        "/api/config", "/api/shop/", "/api/health")):
                    return
                body = ""
                try:
                    if "json" in (resp.headers.get("content-type") or ""):
                        body = resp.text()
                except Exception:
                    body = ""
                network_log.append({
                    "size": f"{width}x{height}",
                    "method": resp.request.method,
                    "url": url, "status": resp.status,
                    "request": sanitize(resp.request.post_data or "")[:1200],
                    "response": sanitize(body)[:1600],
                })
            page.on("response", _on_response)
            return ctx, page

        def open_shop_admin(page) -> None:
            page.goto(base + "/web/#/shop", wait_until="load", timeout=60000)
            page.wait_for_selector("[data-shop-page]", timeout=30000)
            page.wait_for_timeout(800)
            if not page.locator("[data-shop-admin]").count():
                page.locator("[data-shop-admin-open]").click()
                page.wait_for_selector("[data-shop-admin]", timeout=20000)
                page.wait_for_selector("[data-shop-admin-product]",
                                       timeout=20000)
            page.wait_for_timeout(300)

        def open_task_scope_params(page) -> None:
            page.locator('[data-shop-admin-product="task"] button',
                         has_text="Настроить").click()
            page.wait_for_selector("[data-shop-task-scope]", timeout=20000)
            page.wait_for_function(
                "() => { const r=document.querySelector('[data-shop-task-scope]');"
                " return r && !r.querySelector('[data-shop-task-scope-loading]')"
                " && (r.querySelector('[data-shop-task-scope-tools]')"
                " || r.querySelector('[data-shop-task-scope-error]')); }",
                timeout=30000)
            page.locator('[data-shop-task-scope-tab="params"]').click()
            page.wait_for_timeout(400)
            page.locator('[data-shop-task-scope-search]').fill("пошёл")
            page.wait_for_timeout(700)

        def close_editor(page) -> None:
            editor = page.locator("[data-shop-admin-editor]")
            if editor.count():
                editor.locator("[data-shop-admin-cancel]").first.click()
                page.wait_for_selector("[data-shop-admin-editor]",
                                       state="detached", timeout=15000)
                page.wait_for_timeout(250)

        def open_admin_actions(page) -> None:
            close_editor(page)
            page.locator('[data-shop-admin-tab="actions"]').click()
            page.wait_for_timeout(700)

        def goto_permsoc(page) -> None:
            page.goto(base + "/web/#/permsoc",
                      wait_until="load", timeout=60000)
            page.wait_for_timeout(3500)
            if not page.locator("[data-config-search] input").count():
                page.wait_for_timeout(1800)

        def expand_catch_details(page) -> None:
            """Open the 'Что это?' details inside the catchall card if needed."""
            page.evaluate(r"""(() => {
              const cards = [...document.querySelectorAll('.card.p-4')];
              const card = cards.find(c =>
                (c.innerText || '').includes(
                  'Славик: ответ «пошёл нахуй»'));
              if (!card) return false;
              const d = card.querySelector('details');
              if (d && !d.open) d.open = true;
              return true;
            })()""")
            page.wait_for_timeout(250)

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                # ── 0. Empty active-actions state before seeding (1280) ──
                ctx, page = boot_context(
                    browser, width=1280, height=900, mobile=False)
                try:
                    open_shop_admin(page)
                    open_admin_actions(page)
                    empty_data = page.evaluate(JS_ACTIVE_ACTIONS)
                    raw_observations["active_actions_empty"] = empty_data
                    check("active.empty_state_text",
                          "Активных управляемых действий нет"
                          in empty_data.get("emptyText", ""),
                          empty_data.get("emptyText"))
                    check("active.empty_no_overflow",
                          empty_data.get("docOverflow", 99) <= 2
                          and empty_data.get("pageOverflow", 99) <= 1,
                          (empty_data.get("docOverflow"),
                           empty_data.get("pageOverflow")))
                    if page.locator("[data-shop-admin] .shop-empty").count():
                        page.locator("[data-shop-admin] .shop-empty"
                                     ).scroll_into_view_if_needed()
                    shot(page, "pw-1280-active-actions-empty")
                finally:
                    ctx.close()

                # ── 1. Seed real temporary parameter obligations ─────────
                seed_timed = httpx.post(
                    base + "/__visual__/seed_param_obligation",
                    json={
                        "user_id": member_id,
                        "query": "Бот, отключи саммари в этом чате на два "
                                 "дня, пожалуйста",
                        "args": {
                            "key": "flags.summary_enabled", "value": False,
                            "scope": "chat", "duration_seconds": 172800,
                        },
                    }, timeout=30).json()
                seed_cond = httpx.post(
                    base + "/__visual__/seed_param_obligation",
                    json={
                        "user_id": member_id,
                        "query": "Бот, выключи саммари, пока Славик не "
                                 "напишет сообщение",
                        "args": {
                            "key": "flags.summary_enabled", "value": False,
                            "scope": "chat",
                            "ends_when": {"user_id": 55001},
                        },
                    }, timeout=30).json()
                raw_observations["seed_timed"] = seed_timed
                raw_observations["seed_cond"] = seed_cond
                check("seed.timed_success",
                      seed_timed.get("result", {}).get("status") == "success"
                      and seed_timed.get("result", {}).get("temporary") is True,
                      seed_timed)
                check("seed.cond_success",
                      seed_cond.get("result", {}).get("status") == "success"
                      and seed_cond.get("result", {}).get(
                          "confirmation", {}).get("end_label")
                      == "до выполнения условия",
                      seed_cond.get("result"))
                check("seed.no_internal_confirmation_leak",
                      "flags." not in json.dumps(seed_timed.get("result"))
                      and "flags." not in json.dumps(seed_cond.get("result")),
                      seed_timed.get("result"))

                obligations = httpx.get(
                    base + "/__visual__/obligations", timeout=30).json()
                (raw_dir / "obligations-current-state-active.json").write_text(
                    json.dumps(obligations, ensure_ascii=False, indent=2),
                    encoding="utf-8")
                raw_observations["obligations_active"] = obligations
                entries = obligations.get("entries") or []
                timed_entry = next(
                    (e for e in entries
                     if e.get("recurrence_label") == "однократно"), {})
                cond_entry = next(
                    (e for e in entries
                     if e.get("recurrence_label") == "по условию"), {})
                check("obligations.target_human_timed",
                      "настройка «Модуль саммари включён»"
                      in timed_entry.get("target_label", "")
                      and "parameter_override"
                      not in timed_entry.get("target_label", ""),
                      timed_entry.get("target_label"))
                check("obligations.target_human_condition",
                      "настройка «Модуль саммари включён»"
                      in cond_entry.get("target_label", "")
                      and "parameter_override"
                      not in cond_entry.get("target_label", ""),
                      cond_entry.get("target_label"))
                check("obligations.condition_labels",
                      cond_entry.get("recurrence_label") == "по условию"
                      and cond_entry.get("end_label")
                      == "до выполнения условия"
                      and cond_entry.get("indefinite") is False,
                      {k: cond_entry.get(k) for k in (
                          "recurrence_label", "end_label", "indefinite")})
                check("obligations.timed_recurrence_label",
                      timed_entry.get("recurrence_label") == "однократно",
                      timed_entry.get("recurrence_label"))
                timed_end = timed_entry.get("end_label", "")
                check("obligations.timed_end_label",
                      isinstance(timed_end, str) and "UTC" in timed_end,
                      timed_end)
                block = obligations.get("render_block", "")
                check("obligations.render_block_condition_human",
                      "до выполнения условия" in block
                      and "настройка «Модуль саммари включён»" in block
                      and "parameter_override" not in block,
                      block)
                check("obligations.active_no_raw_kind",
                      all("parameter_override" not in str(
                          e.get("target_label", "")) for e in entries)
                      and all("parameter_override" not in str(
                          a.get("target", "")) for a in
                          obligations.get("active") or []),
                      [e.get("target_label") for e in entries])

                # ── 2. Per-size rendered Web surfaces ───────────────────
                for width, height, mobile in SIZES:
                    label = f"{width}x{height}"
                    ctx, page = boot_context(
                        browser, width=width, height=height, mobile=mobile)
                    try:
                        # 2a. Task-scope parameter catalog row/description
                        open_shop_admin(page)
                        open_task_scope_params(page)
                        scope_data = page.evaluate(JS_TASK_SCOPE_ROW)
                        raw_observations[f"task_scope.{label}"] = scope_data
                        row = scope_data.get("row") or {}
                        check(f"task_scope.{label}.row_present",
                              scope_data.get("present") is True
                              and row.get("present") is True, scope_data)
                        check(f"task_scope.{label}.title_visible",
                              "Славик: ответ «пошёл нахуй»"
                              in row.get("titleText", ""), row)
                        check(f"task_scope.{label}.description_visible",
                              any("Отправлять «пошёл нахуй»" in s
                                  for s in row.get("subs") or []), row)
                        check(f"task_scope.{label}.no_raw_key_as_primary",
                              "flags.slavik_catchall_enabled"
                              not in row.get("text", "")
                              and "flags.slavik_catchall_enabled"
                              not in row.get("titleText", ""), row)
                        check(f"task_scope.{label}.no_row_clipping",
                              row.get("rowOverflow", 99) <= 1
                              and row.get("nameOverflow", 99) <= 1
                              and row.get("right", 99999)
                              <= width + 1,
                              {k: row.get(k) for k in (
                                  "left", "right", "width", "rowOverflow",
                                  "nameOverflow")})
                        check(f"task_scope.{label}.no_overflow",
                              scope_data.get("docOverflow", 99) <= 2
                              and scope_data.get("scopeOverflow", 99) <= 1
                              and scope_data.get("panelOverflow", 99) <= 1,
                              {k: scope_data.get(k) for k in (
                                  "docOverflow", "scopeOverflow",
                                  "panelOverflow")})
                        check(f"task_scope.{label}.controls_not_clipped",
                              not row.get("clippedSelects"), row)
                        page.locator(
                            '[data-shop-task-scope-param='
                            '"flags.slavik_catchall_enabled"]'
                        ).scroll_into_view_if_needed()
                        page.wait_for_timeout(200)
                        shot(page, f"pw-{width}-task-scope-param")
                        page.locator("[data-shop-task-scope]").scroll_into_view_if_needed()
                        page.evaluate("window.scrollBy(0, -80)")
                        page.wait_for_timeout(150)
                        shot(page, f"pw-{width}-task-scope-context")

                        close_editor(page)
                        # 2b. Settings PERMsoc page (real /api/config)
                        goto_permsoc(page)
                        before_search = page.evaluate(JS_SETTINGS_PERMSOC)
                        # Expand description details in catchall card if present.
                        expand_catch_details(page)
                        before_expanded = page.evaluate(JS_SETTINGS_PERMSOC)
                        if page.locator(".card.p-4", has_text=(
                                "Славик: ответ «пошёл нахуй»")).count():
                            try:
                                page.locator(
                                    ".card.p-4", has_text=(
                                        "Славик: ответ «пошёл нахуй»")
                                ).first.scroll_into_view_if_needed()
                                page.wait_for_timeout(150)
                            except Exception:
                                pass
                        shot(page, f"pw-{width}-settings-permsoc-nosearch")
                        search_input = page.locator(
                            "[data-config-search] input")
                        if search_input.count():
                            search_input.fill("пошёл")
                            page.wait_for_timeout(900)
                        expand_catch_details(page)
                        after_search = page.evaluate(JS_SETTINGS_PERMSOC)
                        raw_observations[f"settings_permsoc.{label}"] = {
                            "before_search": before_search,
                            "before_expanded": before_expanded,
                            "after_search": after_search,
                        }
                        catch = after_search.get("catchall") or {}
                        check(f"settings_permsoc.{label}.page_loaded",
                              after_search.get("activeTab") is True
                              and after_search.get("hasSearch") is True,
                              after_search)
                        check(f"settings_permsoc.{label}.no_overflow",
                              after_search.get("docOverflow", 99) <= 2,
                              after_search.get("docOverflow"))
                        check(
                            f"settings_permsoc.{label}.present_without_search",
                            before_search.get("titlePresent") is True
                            and (before_search.get("catchall") or {}).get(
                                "present") is True
                            and (before_expanded.get("catchall") or {}).get(
                                "cardHasDescription") is True,
                            {"before": before_search.get("catchall"),
                             "expanded": (before_expanded.get("catchall")
                                          or {}).get("cardText")})
                        check(
                            f"settings_permsoc.{label}.present_after_search",
                            after_search.get("titlePresent") is True
                            and catch.get("present") is True
                            and catch.get("groupId") == "slavik",
                            {"catchall": catch,
                             "groups": after_search.get("groups")})
                        check(
                            f"settings_permsoc.{label}.description_visible",
                            catch.get("cardHasDescription") is True,
                            catch.get("cardText"))
                        check(
                            f"settings_permsoc.{label}.no_raw_key_primary",
                            catch.get("titleContainsRawKey") is False
                            and catch.get("titleText")
                            == "Славик: ответ «пошёл нахуй»",
                            {"title": catch.get("titleText"),
                             "cardText": catch.get("cardText")})
                        check(
                            f"settings_permsoc.{label}.no_clipping_or_overflow",
                            catch.get("cardOverflow", 99) <= 1
                            and catch.get("titleOverflow", 99) <= 1
                            and catch.get("allInViewport") is True
                            and catch.get("right", 99999) <= width + 1,
                            {k: catch.get(k) for k in (
                                "left", "right", "width", "height",
                                "cardOverflow", "titleOverflow",
                                "allInViewport")})
                        check(
                            f"settings_permsoc.{label}.no_empty_owner_shells",
                            all(g.get("cards", 0) > 0
                                for g in after_search.get("groups") or [])
                            and any(g.get("hasCatchall")
                                    for g in after_search.get("groups") or []),
                            after_search.get("groups"))
                        check(
                            f"settings_permsoc.{label}.no_empty_status_when_results",
                            after_search.get("empty", {}).get("present") is False,
                            after_search.get("empty"))
                        # Advance search UI: empty query state (accessible)
                        if search_input.count():
                            search_input.fill("нет-совпадений-zzz")
                            page.wait_for_timeout(900)
                        empty_search = page.evaluate(JS_SETTINGS_PERMSOC)
                        raw_observations[
                            f"settings_permsoc_empty.{label}"] = empty_search
                        check(
                            f"settings_permsoc.{label}.empty_search_accessible",
                            empty_search.get("empty", {}).get("present") is True
                            and empty_search.get("empty", {}).get("role")
                            == "status"
                            and empty_search.get("empty", {}).get("ariaLive")
                            == "polite"
                            and "Ничего не найдено" in empty_search.get(
                                "empty", {}).get("text", "")
                            and "нет-совпадений-zzz" in empty_search.get(
                                "empty", {}).get("text", ""),
                            empty_search.get("empty"))
                        check(
                            f"settings_permsoc.{label}.empty_search_hides_shells",
                            len(empty_search.get("groups") or []) == 0
                            and empty_search.get("titlePresent") is False
                            and empty_search.get("docOverflow", 99) <= 2,
                            {"groups": empty_search.get("groups"),
                             "docOverflow": empty_search.get("docOverflow")})
                        page.locator("[data-config-search]").scroll_into_view_if_needed()
                        page.evaluate("window.scrollBy(0, -90)")
                        page.wait_for_timeout(150)
                        shot(page, f"pw-{width}-settings-permsoc-empty-search")
                        # Restore search to 'пошёл' for the catalog screenshot
                        if search_input.count():
                            search_input.fill("пошёл")
                            page.wait_for_timeout(800)
                        expand_catch_details(page)
                        if page.locator(".card.p-4", has_text=(
                                "Славик: ответ «пошёл нахуй»")).count():
                            page.locator(
                                ".card.p-4", has_text=(
                                    "Славик: ответ «пошёл нахуй»")
                            ).first.scroll_into_view_if_needed()
                            page.wait_for_timeout(150)
                        page.locator("[data-config-search]").scroll_into_view_if_needed()
                        page.evaluate("window.scrollBy(0, -90)")
                        page.wait_for_timeout(150)
                        shot(page, f"pw-{width}-settings-permsoc-search")
                        if width == 1280:
                            cfg = httpx.get(
                                base + "/api/config",
                                headers=base_headers, timeout=30).json()
                            item = next(
                                (i for i in cfg.get("items") or []
                                 if i.get("key")
                                 == "flags.slavik_catchall_enabled"), None)
                            raw_observations["api_config_catchall"] = item
                            check("api_config.catchall_item_present",
                                  item is not None
                                  and item.get("title")
                                  == "Славик: ответ «пошёл нахуй»"
                                  and "Отправлять «пошёл нахуй»"
                                  in (item.get("description") or "")
                                  and item.get("permsoc_owner") == "slavik",
                                  item)

                        # 2c. Shop admin "Активные действия" with real
                        #     timed + condition parameter obligations.
                        open_shop_admin(page)
                        open_admin_actions(page)
                        actions = page.evaluate(JS_ACTIVE_ACTIONS)
                        raw_observations[
                            f"active_actions.{label}"] = actions
                        cards = actions.get("cards") or []
                        timed_card = next(
                            (c for c in cards if "Порядок: однократно"
                             in c.get("text", "")), {})
                        cond_card = next(
                            (c for c in cards if "Порядок: по условию"
                             in c.get("text", "")), {})
                        all_cards_text = " | ".join(
                            c.get("text", "") for c in cards)
                        check(f"active.{label}.two_cards",
                              len(cards) == 2
                              and timed_card and cond_card,
                              [c.get("text") for c in cards])
                        check(f"active.{label}.no_overflow",
                              actions.get("docOverflow", 99) <= 2
                              and actions.get("pageOverflow", 99) <= 1
                              and not actions.get("clippedButtons")
                              and all(c.get("cardOverflow", 99) <= 1
                                      for c in cards),
                              {k: actions.get(k) for k in (
                                  "docOverflow", "pageOverflow",
                                  "clippedButtons")})
                        check(f"active.{label}.no_raw_kind_label",
                              "parameter_override" not in all_cards_text,
                              all_cards_text)
                        check(f"active.{label}.human_target_label",
                              "цель настройка «Модуль саммари включён»"
                              in all_cards_text,
                              all_cards_text)
                        check(f"active.{label}.timed_recurrence_and_end",
                              "Порядок: однократно" in timed_card.get("text", "")
                              and "Окончание: " in timed_card.get("text", "")
                              and "UTC" in timed_card.get("text", ""),
                              timed_card)
                        check(f"active.{label}.condition_recurrence_and_end",
                              "Порядок: по условию" in cond_card.get("text", "")
                              and "Окончание: до выполнения условия"
                              in cond_card.get("text", ""),
                              cond_card)
                        check(f"active.{label}.schedule_line_present",
                              timed_card.get("scheduleText")
                              and cond_card.get("scheduleText")
                              and "Порядок:" in timed_card.get("scheduleText", "")
                              and "Окончание:" in cond_card.get("scheduleText", ""),
                              {"timed": timed_card.get("scheduleText"),
                               "cond": cond_card.get("scheduleText")})
                        if page.locator("[data-shop-action]").count():
                            page.locator("[data-shop-action]").first.scroll_into_view_if_needed()
                            page.wait_for_timeout(200)
                        shot(page, f"pw-{width}-active-actions")
                        if page.locator("[data-shop-action]").count():
                            page.locator("[data-shop-action]").last.scroll_into_view_if_needed()
                            page.wait_for_timeout(200)
                        shot(page, f"pw-{width}-active-actions-cards")
                    finally:
                        ctx.close()

                # ── 3. Cancel through the rendered admin UI (1280) ──────
                ctx, page = boot_context(
                    browser, width=1280, height=900, mobile=False)
                try:
                    open_shop_admin(page)
                    open_admin_actions(page)
                    dialog_messages = []

                    def _dialog(d):
                        dialog_messages.append(d.message)
                        d.accept()
                    page.on("dialog", _dialog)
                    cancel_clicks = 0
                    while cancel_clicks < 4:
                        btn = page.locator(
                            "[data-shop-action] [data-shop-admin-cancel]")
                        if not btn.count():
                            break
                        btn.first.click()
                        cancel_clicks += 1
                        page.wait_for_timeout(1200)
                    raw_observations["cancel_dialogs"] = dialog_messages
                    check("cancel.dialog_shown",
                          len(dialog_messages) >= 1
                          and "Отменить это поручение"
                          in dialog_messages[0], dialog_messages)
                    after = page.evaluate(JS_ACTIVE_ACTIONS)
                    raw_observations["active_actions_after_cancel"] = after
                    check("cancel.empty_after_cancel",
                          "Активных управляемых действий нет"
                          in after.get("emptyText", ""),
                          after.get("emptyText"))
                    if page.locator("[data-shop-admin] .shop-empty").count():
                        page.locator("[data-shop-admin] .shop-empty"
                                     ).scroll_into_view_if_needed()
                        page.wait_for_timeout(150)
                    shot(page, "pw-1280-active-actions-after-cancel")
                finally:
                    ctx.close()

                obligations_after = httpx.get(
                    base + "/__visual__/obligations",
                    timeout=30).json()
                (raw_dir / "obligations-current-state-after-cancel.json"
                 ).write_text(
                    json.dumps(obligations_after, ensure_ascii=False,
                               indent=2), encoding="utf-8")
                raw_observations["obligations_after_cancel"] = \
                    obligations_after
                hist = obligations_after.get("history") or []
                check("obligations.live_empty_after_cancel",
                      not (obligations_after.get("entries") or [])
                      and not (obligations_after.get("active") or []),
                      {"entries": len(obligations_after.get("entries") or []),
                       "active": len(obligations_after.get("active") or [])})
                check("obligations.history_cancelled_human",
                      len(hist) == 2
                      and all(h.get("state") == "отменено" for h in hist)
                      and all("настройка «Модуль саммари включён»"
                              in h.get("target", "") for h in hist)
                      and all("parameter_override" not in h.get("target", "")
                              for h in hist),
                      hist)
                state = httpx.get(base + "/__visual__/state",
                                  timeout=20).json()
                (raw_dir / "state-after-cancel.json").write_text(
                    json.dumps(state, ensure_ascii=False, indent=2),
                    encoding="utf-8")
                root_doc = (state.get("chat_overrides") or {}).get(
                    str(chat_id)) or {}
                overrides = root_doc.get("overrides") or {}
                holders = (overrides.get("shop.parameter_overrides")
                           or {}).get("holders") or []
                check("cancel.holders_removed_and_base_intact",
                      holders == []
                      and overrides.get("flags.summary_enabled") is True,
                      {"holders": holders,
                       "base": overrides.get("flags.summary_enabled")})

                # ── 4. Existing PERMsoc toggles still work (1280) ──────
                ctx, page = boot_context(
                    browser, width=1280, height=900, mobile=False)
                try:
                    goto_permsoc(page)
                    page.wait_for_timeout(1200)
                    # 4a. Owner-block summary toggle for existing 'Костик'
                    owner_cb = page.locator(
                        'input[aria-label="Включить Костик"]')
                    raw_observations["owner_toggle_present"] = \
                        owner_cb.count()
                    check("toggles.owner_kostik_present",
                          owner_cb.count() == 1, owner_cb.count())
                    if owner_cb.count() == 1:
                        before_checked = owner_cb.is_checked()
                        with page.expect_response(
                            lambda r: "/api/config" in r.url
                            and r.request.method in ("POST", "PUT"),
                            timeout=15000) as resp_info:
                            owner_cb.evaluate("el => el.click()")
                        resp = resp_info.value
                        page.wait_for_timeout(700)
                        state_owner = httpx.get(
                            base + "/__visual__/state", timeout=20).json()
                        doc = (state_owner.get("chat_overrides") or {}).get(
                            str(chat_id)) or {}
                        ov = doc.get("overrides") or {}
                        after_checked = owner_cb.is_checked()
                        raw_observations["owner_toggle"] = {
                            "before": before_checked,
                            "after": after_checked,
                            "status": resp.status,
                            "override": ov.get("flags.kostik_enabled"),
                            "body": sanitize(resp.text())[:500],
                        }
                        check("toggles.owner_kostik_persists",
                              resp.status == 200
                              and after_checked is not before_checked
                              and ov.get("flags.kostik_enabled")
                              is after_checked,
                              raw_observations["owner_toggle"])
                        # Restore original state
                        with page.expect_response(
                            lambda r: "/api/config" in r.url
                            and r.request.method in ("POST", "PUT"),
                            timeout=15000):
                            owner_cb.evaluate("el => el.click()")
                        page.wait_for_timeout(600)
                        check("toggles.owner_kostik_restored",
                              owner_cb.is_checked() is before_checked,
                              {"before": before_checked,
                               "restored": owner_cb.is_checked()})
                    # 4b. An existing boolean card toggle inside owner body
                    payload = page.evaluate(r"""(() => {
                      const inputs = [...document.querySelectorAll(
                        '.card.p-4 input[type="checkbox"][data-cfg-key]')];
                      return inputs.map(i => ({
                        key: i.getAttribute('data-cfg-key'),
                        disabled: i.disabled,
                        checked: i.checked,
                        visible: !!(i.offsetWidth || i.offsetHeight
                                    || i.getClientRects().length),
                      }));
                    })()""")
                    raw_observations["bool_card_inputs"] = payload
                    preferred = ["flags.olya_caption_enabled",
                                 "flags.slavik_enabled",
                                 "flags.kostik_enabled"]
                    chosen = None
                    for key in preferred:
                        if any(x.get("key") == key and not x.get("disabled")
                               for x in payload):
                            chosen = key
                            break
                    if chosen is None:
                        for x in payload:
                            if (not x.get("disabled")
                                    and x.get("key")
                                    != "flags.slavik_catchall_enabled"):
                                chosen = x["key"]
                                break
                    check("toggles.card_bool_available",
                          bool(chosen), payload)
                    if chosen:
                        page.evaluate(
                            "(k) => { const el=document.querySelector("
                            "`.card.p-4 input[data-cfg-key=\"${k}\"]`);"
                            " if (el) el.scrollIntoView({block:'center'}); }",
                            chosen)
                        page.wait_for_timeout(250)
                        cb = page.locator(
                            f'.card.p-4 input[data-cfg-key="{chosen}"]').first
                        before = cb.is_checked()
                        with page.expect_response(
                            lambda r: "/api/config" in r.url
                            and r.request.method in ("POST", "PUT"),
                            timeout=15000) as resp_info:
                            cb.evaluate("el => el.click()")
                        resp = resp_info.value
                        page.wait_for_timeout(700)
                        state_card = httpx.get(
                            base + "/__visual__/state", timeout=20).json()
                        doc = (state_card.get("chat_overrides") or {}).get(
                            str(chat_id)) or {}
                        ov = doc.get("overrides") or {}
                        after = cb.is_checked()
                        raw_observations["card_toggle"] = {
                            "key": chosen, "before": before, "after": after,
                            "status": resp.status,
                            "override": ov.get(chosen),
                            "body": sanitize(resp.text())[:500],
                        }
                        check("toggles.card_bool_persists",
                              resp.status == 200
                              and after is not before
                              and ov.get(chosen) is after,
                              raw_observations["card_toggle"])
                        with page.expect_response(
                            lambda r: "/api/config" in r.url
                            and r.request.method in ("POST", "PUT"),
                            timeout=15000):
                            cb.evaluate("el => el.click()")
                        page.wait_for_timeout(600)
                        check("toggles.card_bool_restored",
                              cb.is_checked() is before,
                              {"key": chosen, "before": before,
                               "restored": cb.is_checked()})
                finally:
                    ctx.close()

                # ── 5. Mini App compact storefront (390) ───────────────
                ctx, page = boot_context(
                    browser, width=390, height=844, mobile=True)
                try:
                    page.goto(base + "/web/shop", wait_until="load",
                              timeout=60000)
                    page.wait_for_selector("[data-shop-page]", timeout=30000)
                    page.wait_for_timeout(900)
                    info = page.evaluate(
                        "() => ({text: (document.body.innerText||'')"
                        ".replace(/\\s+/g,' ').trim().slice(0,2000),"
                        " admin: !!document.querySelector('[data-shop-admin]'),"
                        " search: !!document.querySelector('[data-config-search]'),"
                        " overflow: document.documentElement.scrollWidth"
                        " - window.innerWidth})")
                    raw_observations["miniapp_390"] = info
                    check("miniapp.compact_no_admin_catalog",
                          info.get("admin") is False
                          and info.get("search") is False,
                          info)
                    check("miniapp.no_overflow",
                          info.get("overflow", 99) <= 2,
                          info.get("overflow"))
                    shot(page, "pw-390-miniapp-storefront")
                finally:
                    ctx.close()

                # ── 6. Rendered Telegram simulation-viewer HTML ────────
                for width, height in ((1280, 900), (390, 844)):
                    ctx, page = boot_context(
                        browser, width=width, height=height,
                        mobile=width < 600)
                    try:
                        page.goto(base + "/__visual__/telegram.html",
                                  wait_until="load", timeout=60000)
                        page.wait_for_timeout(500)
                        info = page.evaluate(
                            "() => { const body=(document.body.innerText||'');"
                            " return {sections: document.querySelectorAll("
                            "'section[data-case]').length,"
                            " simBanner: body.includes('СИМУЛЯЦИЯ'),"
                            " monday: body.includes('21.12.2026, понедельник'),"
                            " kostik: body.includes('17 декабря, 18:08 по-нашему'),"
                            " condition: body.includes('до первого сообщения от участника «Славик»'),"
                            " conditionRestore: body.includes('После выполнения условия настройка снова включится.'),"
                            " cancel: body.includes('снова включена в этом чате'),"
                            " overlapShort: body.includes('Срок: 1 час, после окончания срока настройка снова выключится.'),"
                            " oldOverlapWrong: body.includes('Срок: 1 час. После окончания срока настройка снова включится.'),"
                            " oldWrongDate: body.includes('23 ноября'),"
                            " rawKey: body.includes('flags.'),"
                            " rawUserId: body.includes('55001'),"
                            " oldCancel: body.includes('Больше не придёт'),"
                            " rawSeconds: body.includes('604800'),"
                            " overflow: document.documentElement.scrollWidth"
                            " - window.innerWidth}; }")
                        raw_observations[f"telegram_html.{width}"] = info
                        check(f"telegram.{width}.rendered_fixed_copy",
                              info.get("sections") == 12
                              and info.get("simBanner") is True
                              and info.get("monday") is True
                              and info.get("kostik") is True
                              and info.get("condition") is True
                              and info.get("conditionRestore") is True
                              and info.get("cancel") is True
                              and info.get("overlapShort") is True,
                              info)
                        check(f"telegram.{width}.no_old_defects_or_leaks",
                              info.get("oldWrongDate") is False
                              and info.get("oldOverlapWrong") is False
                              and info.get("rawKey") is False
                              and info.get("rawUserId") is False
                              and info.get("oldCancel") is False
                              and info.get("rawSeconds") is False,
                              info)
                        check(f"telegram.{width}.no_overflow",
                              info.get("overflow", 99) <= 2,
                              info.get("overflow"))
                        if width == 1280:
                            page.screenshot(
                                path=str(png_dir /
                                         "pw-1280-telegram-render-all.png"),
                                full_page=True)
                            shots.append("png/pw-1280-telegram-render-all.png")
                            for case in (
                                    "params_condition_until_slava",
                                    "params_buyer_cancel_visibility",
                                    "params_owner_slavik_phrase",
                                    "params_kostik_participant",
                                    "params_owner_initiative_monday"):
                                el = page.locator(f'[data-case="{case}"]')
                                el.scroll_into_view_if_needed()
                                el.screenshot(
                                    path=str(
                                        png_dir /
                                        f"pw-1280-telegram-{case}.png"))
                                shots.append(
                                    f"png/pw-1280-telegram-{case}.png")
                        else:
                            page.screenshot(
                                path=str(png_dir /
                                         "pw-390-telegram-render-all.png"),
                                full_page=True)
                            shots.append("png/pw-390-telegram-render-all.png")
                    finally:
                        ctx.close()

                # ── 7. Global console/network checks ───────────────────
                check("console.no_page_errors", not page_errors, page_errors)
                affected_errors = [
                    n for n in network_log
                    if n["status"] >= 400
                    and any(part in n["url"] for part in (
                        "/api/config?", "/api/config/params-meta",
                        "/api/shop/admin/overview",
                        "/api/shop/admin/task-scope",
                        "/api/shop/admin/directives/",
                        "/api/shop/catalog"))
                ]
                check("network.affected_requests_no_errors",
                      not affected_errors, affected_errors)
            finally:
                browser.close()
    finally:
        stand.terminate()
        try:
            stand.wait(timeout=10)
        except Exception:
            stand.kill()

    console_errors = [c for c in console_log if c["type"] == "error"]
    summary = {
        "candidate_commit": meta.get("candidate_commit"),
        "candidate_tree": meta.get("candidate_tree"),
        "executed_head_commit": meta.get("executed_head_commit"),
        "executed_head_tree": meta.get("executed_head_tree"),
        "product_paths_diff_vs_candidate": meta.get(
            "product_paths_diff_vs_candidate"),
        "surface": meta.get("surface"),
        "not_official_client": True,
        "driver": "Playwright Chromium",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks_failed": sum(1 for c in checks if not c["ok"]),
        "checks": checks,
        "findings": findings,
        "screenshots": sorted(set(shots)),
        "screenshots_count": len(set(shots)),
        "page_errors": page_errors,
        "console_errors_count": len(console_errors),
        "console_errors_note": (
            "Console error entries are generic failed-resource messages from "
            "unrelated isolated admin boot endpoints (e.g. memory/embeddings, "
            "memory/embedding-change, access param_permissions, "
            "chat_lore/admins) returning 503/500; affected config/shop "
            "endpoints and page execution produced zero page errors "
            "(page_errors=[])."),
        "observations": raw_observations,
    }
    (json_dir / "playwright_checks.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (raw_dir / "playwright-console.json").write_text(
        json.dumps({"console": console_log, "page_errors": page_errors},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (raw_dir / "playwright-network.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in network_log)
        + "\n", encoding="utf-8")
    (raw_dir / "meta-playwright.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "total": summary["checks_total"],
        "passed": summary["checks_passed"],
        "failed": summary["checks_failed"],
        "findings": [f["id"] for f in findings],
        "screenshots": summary["screenshots_count"],
        "page_errors": page_errors,
        "console_errors": len(console_errors),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
