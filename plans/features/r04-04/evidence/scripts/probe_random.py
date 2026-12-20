#!/usr/bin/env python3
"""R04-04 rendered probe: settings → Случайность (loopback fixture, no prod).

Captures the real candidate/baseline web/ files at 320..1600 CSS px with the
same production-like example combo fixture values (never hardcoded in UI).
Run from repo root:
  python plans/features/r04-04/evidence/scripts/probe_random.py \
      --root <checkout> --label after --out evidence/raw/rendered_after.json
"""
import argparse
import json
import pathlib
import subprocess
import sys
import time
import urllib.request
import urllib.parse

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
REPO = HERE.parents[5]
EV = REPO / "plans/features/r04-04/evidence"
WIDTHS = [320, 360, 390, 412, 768, 1024, 1366, 1440, 1600]
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]


def wait_port(url, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return True
        except Exception:
            time.sleep(0.15)
    return False


def metrics(page):
    return page.evaluate("""() => {
      const q = (s) => document.querySelector(s);
      const qa = (s) => Array.from(document.querySelectorAll(s));
      const box = (el) => {
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return {x: Math.round(r.x), y: Math.round(r.y),
                w: Math.round(r.width), h: Math.round(r.height),
                sw: el.scrollWidth, cw: el.clientWidth,
                clippedX: el.scrollWidth > el.clientWidth + 1};
      };
      const main = q('main.scroll-area');
      const summary = q('[data-random-summary]');
      const rows = qa('[data-random-provider-summary]').map((el) => ({
        id: el.getAttribute('data-random-provider-summary'),
        box: box(el),
        name: box(el.querySelector('.random-provider-row__name')),
        state: box(el.querySelector('.random-provider-row__state')),
        reserve: box(el.querySelector('.random-provider-row__reserve')),
        text: (el.innerText || '').replace(/\\s+/g, ' ').trim(),
      }));
      const lines = qa('[data-random-summary-line]').map((el) => ({
        n: el.getAttribute('data-random-summary-line'),
        text: (el.innerText || '').trim(),
        box: box(el),
      }));
      const keys = q('[data-random-provider-details]');
      const diag = q('[data-random-diagnostics]');
      const lfdrBtn = q('[data-random-check-lfdr]');
      const warn = q('[data-random-fallback-empty-warning]');
      const preview = q('[data-random-chain-preview]');
      return {
        viewport: {w: window.innerWidth, h: window.innerHeight,
                   dpr: window.devicePixelRatio},
        doc: {sw: document.documentElement.scrollWidth,
              cw: document.documentElement.clientWidth},
        main: main ? {sw: main.scrollWidth, cw: main.clientWidth} : null,
        appReady: !!document.body.classList.contains('app-ready'),
        summaryBox: box(summary),
        summaryLines: lines,
        providerRows: rows,
        providerRowsOverflow: rows.filter((r) => r.box && r.box.clippedX).map((r) => r.id),
        keysOpen: !!(keys && keys.open),
        diagnosticsOpen: !!(diag && diag.open),
        keysPresent: !!keys,
        diagPresent: !!diag,
        lfdrButton: lfdrBtn ? {disabled: lfdrBtn.disabled,
                               text: (lfdrBtn.innerText || '').trim(),
                               visible: lfdrBtn.getBoundingClientRect().width > 0} : null,
        warning: warn ? (warn.innerText || '').trim() : '',
        preview: preview ? (preview.innerText || '').trim() : '',
        bodyText: (summary ? summary.innerText : '').replace(/\\s+/g, ' ').trim().slice(0, 1200),
        actionButtons: qa('[data-random-summary-actions] button').map((b) => ({
          text: (b.innerText || '').trim(), disabled: b.disabled,
          box: box(b),
        })),
      };
    }""")


def _post_json(url, body=None):
    req = urllib.request.Request(
        url, data=json.dumps(body or {}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read().decode() or "{}")


def _wait_ready(page):
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=25000)
    page.wait_for_function(
        "() => !!document.querySelector('[data-random-summary]')",
        timeout=10000)
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return e && e.getAttribute('data-random-status-kind')==='ready'; }",
        timeout=12000)
    page.wait_for_timeout(300)


def _snapshot(page):
    return page.evaluate("""() => {
      const q=(s)=>document.querySelector(s);
      const norm=(x)=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
      const root=q('[data-random-summary]');
      return {
        statusKind: root ? root.getAttribute('data-random-status-kind') : null,
        lines: Array.from(document.querySelectorAll('[data-random-summary-line]'))
          .map(e=>norm(e.innerText)),
        badge: norm(q('[data-random-summary-state]')?.innerText),
        now: norm(q('[data-random-summary-effective]')?.innerText),
        reason: norm(q('[data-random-now-reason]')?.innerText),
        chain: norm(q('[data-random-chain-actual]')?.innerText),
        forecast: norm(q('[data-random-forecast]')?.innerText),
        rows: Array.from(document.querySelectorAll('[data-random-provider-summary]'))
          .map(e=>norm(e.innerText)),
        retry: !!q('[data-random-status-retry]'),
        lfdrCard: norm(q('[data-random-provider="lfdr"]')?.innerText),
        lfdrBadge: norm(q('[data-random-provider="lfdr"] [data-random-provider-badge]')?.innerText),
        lfdrState: norm(q('[data-random-provider="lfdr"] [data-random-provider-state]')?.innerText),
        lfdrLastCheck: norm(q('[data-random-lfdr-last-check]')?.innerText),
        lfdrResult: norm(q('[data-random-check-lfdr-result]')?.innerText),
        lfdrSummaryRow: norm(q('[data-random-provider-summary="lfdr"]')?.innerText),
      };
    }""")


def run_interactions(browser, base, api_base, shots, label):
    out = {}

    def new_page(width=1440, height=900):
        ctx = browser.new_context(viewport={"width": width, "height": height})
        page = ctx.new_page()
        errors = []
        reqs = []
        writes = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: (
            reqs.append(urllib.parse.urlsplit(r.url).path),
            writes.append(r.method + " " + urllib.parse.urlsplit(r.url).path)
            if r.method != "GET" else None))
        return ctx, page, errors, reqs, writes

    # 1) Explicit local mode updates summary/chain/cards immediately (no reload).
    _post_json(api_base + "/__test/reset")
    ctx, page, errors, reqs, writes = new_page()
    page.goto(base + "?fixture_role=global#/modules/random/settings",
              wait_until="domcontentloaded")
    _wait_ready(page)
    page.locator("[data-random-advanced] > summary").first.click()
    page.locator("[data-random-prng-mode]").select_option("pseudorandom")
    page.wait_for_function(
        "() => { const l=document.querySelector('[data-random-summary-line=\"1\"]');"
        " return !!(l && (l.innerText||'').indexOf('Выбран локальный режим') >= 0); }",
        timeout=8000)
    page.wait_for_timeout(250)
    snap = _snapshot(page)
    snap["errors"] = errors
    assert snap["lines"][0].startswith("Выбран локальный режим."), snap
    assert "выбран локальный режим" in snap["lines"][2], snap
    assert snap["now"].startswith("локальный генератор"), snap
    assert "IBM Quantum" not in snap["now"], snap
    assert "IBM Quantum" not in snap["reason"], snap
    assert snap["chain"].endswith("локальный (режим выбран)"), snap
    assert snap["forecast"].endswith("локальный (режим выбран)"), snap
    assert snap["badge"] == "выбран локальный режим", snap
    assert snap["errors"] == [], snap
    page.screenshot(path=str(shots / f"{label}_local_1440.jpg"),
                    type="jpeg", quality=80)
    out["explicit_local"] = snap
    ctx.close()

    # 1b) local -> quantum: honest loading, no stale local projection, then
    # ready from fast summary while full /api/status is delayed >20s; and
    # summary error/retry remains honest.
    _post_json(api_base + "/__test/reset")
    ctx, page, errors, reqs, writes = new_page()
    page.goto(base + "?fixture_role=global#/modules/random/settings",
              wait_until="domcontentloaded")
    _wait_ready(page)
    page.locator("[data-random-advanced] > summary").first.click()
    page.locator("[data-random-prng-mode]").select_option("pseudorandom")
    page.wait_for_function(
        "() => { const l=document.querySelector('[data-random-summary-line=\"1\"]');"
        " return !!(l && (l.innerText||'').indexOf('Выбран локальный режим') >= 0); }",
        timeout=8000)
    page.wait_for_function(
        "() => { const vm=window.__adminbotVm||{}; return !!(vm."
        "randomActivityView && vm.randomActivityView.explicitLocal &&"
        " !vm.statusRefreshing && !vm.statusDetailBusy && !vm._statusPromise); }",
        timeout=8000)
    _post_json(api_base + "/__test/fault", {
        "status_delay_ms": 25000, "status_http": 0,
        "summary_delay_ms": 900, "summary_http": 0})
    reqs.clear()
    writes.clear()
    page.locator("[data-random-prng-mode]").select_option("quantum")
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='loading'); }",
        timeout=5000)
    q_loading = _snapshot(page)
    q_loading["errors"] = list(errors)
    assert q_loading["statusKind"] == "loading", q_loading
    assert "Загружаем состояние случайности" in q_loading["lines"][2], q_loading
    assert "Выбран локальный режим" not in q_loading["lines"][0], q_loading
    assert "локальный" not in q_loading["badge"], q_loading
    assert "локальный" not in q_loading["now"], q_loading
    assert all("загрузка…" in r for r in q_loading["rows"]), q_loading
    assert q_loading["errors"] == [], q_loading
    assert "/api/status" not in reqs, reqs
    page.screenshot(path=str(shots / f"{label}_return_quantum_loading_1440.jpg"),
                    type="jpeg", quality=80)
    t0 = time.time()
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }",
        timeout=5000)
    q_ready_ms = int((time.time() - t0) * 1000)
    page.wait_for_timeout(250)
    q_ready = _snapshot(page)
    q_ready["errors"] = list(errors)
    assert q_ready["lines"][0].startswith("Выбран IBM Quantum."), q_ready
    assert q_ready["badge"] != "выбран локальный режим", q_ready
    assert "Фактическая цепочка: IBM Quantum" in q_ready["chain"], q_ready
    assert "локальный (режим выбран)" not in q_ready["forecast"], q_ready
    assert all("нет данных" not in r for r in q_ready["rows"]), q_ready
    assert q_ready["errors"] == [], q_ready
    assert "/api/status/summary" in reqs, reqs
    assert "/api/status" not in reqs, ("Random не должен ждать полный статус", reqs)
    page.screenshot(path=str(shots / f"{label}_return_quantum_ready_1440.jpg"),
                    type="jpeg", quality=80)
    # Error path after local->quantum: no stale local masking error; retry works.
    _post_json(api_base + "/__test/fault", {
        "status_delay_ms": 0, "status_http": 0,
        "summary_delay_ms": 0, "summary_http": 0})
    page.locator("[data-random-prng-mode]").select_option("pseudorandom")
    page.wait_for_function(
        "() => { const vm=window.__adminbotVm||{}; const l="
        "document.querySelector('[data-random-summary-line=\"1\"]');"
        " return !!(l && (l.innerText||'').indexOf('Выбран локальный режим')>=0"
        " && vm.randomActivityView && vm.randomActivityView.explicitLocal"
        " && !vm.statusRefreshing && !vm.statusDetailBusy && !vm._statusPromise); }",
        timeout=8000)
    _post_json(api_base + "/__test/fault", {"summary_http": 503,
                                             "summary_delay_ms": 0})
    page.locator("[data-random-prng-mode]").select_option("quantum")
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='error'); }",
        timeout=8000)
    q_error = _snapshot(page)
    q_error["errors"] = list(errors)
    assert q_error["retry"] is True, q_error
    assert "Не удалось получить состояние случайности" in q_error["lines"][2], q_error
    assert "Выбран локальный режим" not in q_error["lines"][0], q_error
    assert q_error["badge"] != "выбран локальный режим", q_error
    assert "локальный генератор" not in q_error["now"], q_error
    assert all("ошибка загрузки" in r for r in q_error["rows"]), q_error
    page.screenshot(path=str(shots / f"{label}_return_quantum_error_1440.jpg"),
                    type="jpeg", quality=78)
    _post_json(api_base + "/__test/fault", {"summary_http": 0})
    page.locator("[data-random-status-retry]").first.click()
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }",
        timeout=8000)
    page.wait_for_timeout(250)
    q_retry = _snapshot(page)
    q_retry["errors"] = list(errors)
    assert q_retry["lines"][0].startswith("Выбран IBM Quantum."), q_retry
    assert q_retry["errors"] == [], q_retry
    page.screenshot(path=str(shots / f"{label}_return_quantum_retry_1440.jpg"),
                    type="jpeg", quality=80)
    out["return_quantum"] = {"loading": q_loading, "ready": q_ready,
                              "ready_ms": q_ready_ms,
                              "error": q_error, "retry": q_retry,
                              "request_paths": sorted(set(reqs)),
                              "non_get_requests": [w for w in writes if w],
                              "full_status_requested": "/api/status" in reqs}
    ctx.close()

    # 1c) Cold open on Random with full /api/status delayed >20s: summary
    # carries random; page must be ready promptly without full status.
    _post_json(api_base + "/__test/reset")
    _post_json(api_base + "/__test/fault", {
        "status_delay_ms": 25000, "status_http": 0,
        "summary_delay_ms": 0, "summary_http": 0})
    ctx, page, errors, reqs, writes = new_page()
    t_goto = time.time()
    page.goto(base + "?fixture_role=global#/modules/random/settings",
              wait_until="domcontentloaded")
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=25000)
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }",
        timeout=8000)
    cold_ready_ms = int((time.time() - t_goto) * 1000)
    page.wait_for_timeout(250)
    cold_ready = _snapshot(page)
    cold_ready["errors"] = list(errors)
    assert cold_ready["lines"][0].startswith("Выбран IBM Quantum."), cold_ready
    assert cold_ready["badge"] == "псевдослучайный (локальный)", cold_ready
    assert all("нет данных" not in r and "ошибка загрузки" not in r
               for r in cold_ready["rows"]), cold_ready
    assert cold_ready["retry"] is False, cold_ready
    assert cold_ready["errors"] == [], cold_ready
    assert "/api/status/summary" in reqs, reqs
    assert "/api/status" not in reqs, ("полный статус не запрашивался", reqs)
    assert "POST /api/config" not in writes, writes
    assert "POST /api/random/ibm/smoke" not in writes, writes
    assert "POST /api/random/test" not in writes, writes
    page.screenshot(path=str(shots / f"{label}_cold_slow_full_ready_1440.jpg"),
                    type="jpeg", quality=80)
    out["cold_slow_full"] = {
        "ready_ms": cold_ready_ms, "ready": cold_ready,
        "full_status_requested": "/api/status" in reqs,
        "request_paths": sorted(set(reqs)),
        "non_get_requests": [w for w in writes if w],
    }
    ctx.close()

    # 1d) Full /api/status stays for other pages (Status tab).
    _post_json(api_base + "/__test/reset")
    _post_json(api_base + "/__test/fault", {
        "status_delay_ms": 0, "status_http": 0,
        "summary_delay_ms": 0, "summary_http": 0,
        "lfdr_test_fail": False})
    ctx, page, errors, reqs, writes = new_page()
    page.goto(base + "?fixture_role=global#/", wait_until="domcontentloaded")
    page.wait_for_function(
        "() => { const vm=window.__adminbotVm||{};"
        " return !!(document.body && document.body.classList.contains('app-ready')"
        " && vm.statusData && !vm.statusPartial && vm.statusFullAt); }",
        timeout=15000)
    page.wait_for_timeout(200)
    assert "/api/status/summary" in reqs and "/api/status" in reqs, reqs
    assert errors == [], errors
    out["full_status_other_page"] = {
        "full_status_requested": True,
        "status_partial": page.evaluate(
            "() => !!window.__adminbotVm.statusPartial"),
        "request_paths": sorted(set(reqs)),
    }
    ctx.close()

    # 2) LfDR check: immediate coherent badge/main row/state/last check
    # without waiting for status refresh; success + failure + reload durable.
    _post_json(api_base + "/__test/reset")
    _post_json(api_base + "/__test/fault", {
        "status_delay_ms": 25000, "status_http": 0,
        "summary_delay_ms": 0, "summary_http": 0,
        "lfdr_test_fail": False})
    ctx, page, errors, reqs, writes = new_page()
    page.goto(base + "?fixture_role=global#/modules/random/settings",
              wait_until="domcontentloaded")
    _wait_ready(page)
    page.locator("[data-random-provider-details] > summary").first.click()
    before = _snapshot(page)
    assert "не проверено" in before["lfdrBadge"], before
    # Delay the post-check summary refresh; result must still be immediate.
    _post_json(api_base + "/__test/fault", {
        "status_delay_ms": 25000, "summary_delay_ms": 1500})
    t_click = time.time()
    page.locator("[data-random-check-lfdr]").first.click()
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-check-lfdr-result]');"
        " const r=document.querySelector('[data-random-provider-summary=\"lfdr\"]');"
        " return !!(e && (e.innerText||'').indexOf('Подключение работает') >= 0"
        " && r && (r.innerText||'').indexOf('доступ проверен') >= 0); }",
        timeout=4000)
    result_seen_ms = int((time.time() - t_click) * 1000)
    imm = page.evaluate("""() => {
      const vm = window.__adminbotVm || {};
      const badge = document.querySelector(
        '[data-random-provider="lfdr"] [data-random-provider-badge]');
      const row = document.querySelector(
        '[data-random-provider-summary="lfdr"]');
      return { busy: !!vm.randomCheckBusy, refreshing: !!vm._statusPromise,
               badge: (badge || {}).innerText || '',
               row: (row || {}).innerText || '' };
    }""")
    after_immediate = _snapshot(page)
    after_immediate["errors"] = list(errors)
    after_immediate["busy"] = imm["busy"]
    after_immediate["refreshing"] = imm["refreshing"]
    after_immediate["result_seen_ms"] = result_seen_ms
    assert imm["busy"] is False, imm
    assert imm["refreshing"] is True, ("ожидался фоновый refresh", imm)
    assert "доступ проверен" in after_immediate["lfdrBadge"], after_immediate
    assert "не проверено" not in after_immediate["lfdrBadge"], after_immediate
    assert "не проверено" not in after_immediate["lfdrState"], after_immediate
    assert "доступ проверен" in after_immediate["lfdrState"], after_immediate
    assert "доступ проверен" in after_immediate["lfdrLastCheck"], after_immediate
    assert "не проверено" not in after_immediate["lfdrSummaryRow"], after_immediate
    assert "доступ проверен" in after_immediate["lfdrSummaryRow"], after_immediate
    assert "Подключение работает" in after_immediate["lfdrResult"], after_immediate
    assert not ("не проверено" in after_immediate["lfdrCard"]
                and "доступ проверен" in after_immediate["lfdrCard"]), after_immediate
    assert after_immediate["errors"] == [], after_immediate
    page.screenshot(path=str(shots / f"{label}_lfdr_immediate_1440.jpg"),
                    type="jpeg", quality=80)
    # Wait for background summary refresh to finish.
    page.wait_for_function(
        "() => { const vm=window.__adminbotVm||{}; return !vm._statusPromise; }",
        timeout=5000)
    page.wait_for_timeout(200)
    after = _snapshot(page)
    after["errors"] = list(errors)
    assert "доступ проверен" in after["lfdrBadge"], after
    assert "доступ проверен" in after["lfdrSummaryRow"], after
    assert "Подключение работает" in after["lfdrResult"], after
    page.screenshot(path=str(shots / f"{label}_lfdr_1440.jpg"),
                    type="jpeg", quality=80)
    # Reload: durable status check keeps same coherent labels.
    _post_json(api_base + "/__test/fault", {
        "summary_delay_ms": 0, "status_delay_ms": 0})
    page.reload(wait_until="domcontentloaded")
    _wait_ready(page)
    page.locator("[data-random-provider-details] > summary").first.click()
    page.wait_for_function(
        "() => { const r=document.querySelector('[data-random-provider-summary=\"lfdr\"]');"
        " if (!r) return false; const t=r.innerText||'';"
        " return t.indexOf('доступ проверен') >= 0 && t.indexOf('не проверено') < 0; }",
        timeout=8000)
    reloaded = _snapshot(page)
    reloaded["errors"] = list(errors)
    assert "доступ проверен" in reloaded["lfdrBadge"], reloaded
    assert "не проверено" not in reloaded["lfdrBadge"], reloaded
    assert "не проверено" not in reloaded["lfdrSummaryRow"], reloaded
    assert "доступ проверен" in reloaded["lfdrLastCheck"], reloaded
    assert reloaded["errors"] == [], reloaded
    page.screenshot(path=str(shots / f"{label}_lfdr_reload_1440.jpg"),
                    type="jpeg", quality=80)
    # Failure result: проверка не прошла + reason immediately; durable reload.
    _post_json(api_base + "/__test/fault", {
        "lfdr_test_fail": True, "summary_delay_ms": 1500,
        "status_delay_ms": 25000, "status_http": 0, "summary_http": 0})
    t_fail = time.time()
    page.locator("[data-random-check-lfdr]").first.click()
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-check-lfdr-result]');"
        " const r=document.querySelector('[data-random-provider-summary=\"lfdr\"]');"
        " return !!(e && (e.innerText||'').indexOf('ответ не прошёл проверку') >= 0"
        " && r && (r.innerText||'').indexOf('проверка не прошла') >= 0); }",
        timeout=4000)
    fail_seen_ms = int((time.time() - t_fail) * 1000)
    fail_imm = page.evaluate(
        "() => { const vm=window.__adminbotVm||{}; return {"
        " busy: !!vm.randomCheckBusy, refreshing: !!vm._statusPromise }; }")
    failure_immediate = _snapshot(page)
    failure_immediate["errors"] = list(errors)
    failure_immediate["busy"] = fail_imm["busy"]
    failure_immediate["refreshing"] = fail_imm["refreshing"]
    failure_immediate["result_seen_ms"] = fail_seen_ms
    assert fail_imm["busy"] is False, fail_imm
    assert fail_imm["refreshing"] is True, fail_imm
    assert "проверка не прошла" in failure_immediate["lfdrBadge"], failure_immediate
    assert "ответ не прошёл проверку" in failure_immediate["lfdrState"], failure_immediate
    assert "ответ LfDR не прошёл проверку" in failure_immediate["lfdrLastCheck"], failure_immediate
    assert "проверка не прошла" in failure_immediate["lfdrSummaryRow"], failure_immediate
    assert "ответ не прошёл проверку" in failure_immediate["lfdrResult"], failure_immediate
    assert failure_immediate["errors"] == [], failure_immediate
    page.screenshot(path=str(shots / f"{label}_lfdr_failure_immediate_1440.jpg"),
                    type="jpeg", quality=80)
    page.wait_for_function(
        "() => { const vm=window.__adminbotVm||{}; return !vm._statusPromise; }",
        timeout=5000)
    _post_json(api_base + "/__test/fault", {
        "summary_delay_ms": 0, "status_delay_ms": 0})
    page.reload(wait_until="domcontentloaded")
    _wait_ready(page)
    page.locator("[data-random-provider-details] > summary").first.click()
    page.wait_for_function(
        "() => { const r=document.querySelector('[data-random-provider-summary=\"lfdr\"]');"
        " if (!r) return false; const t=r.innerText||'';"
        " return t.indexOf('проверка не прошла') >= 0; }",
        timeout=8000)
    failure_reloaded = _snapshot(page)
    failure_reloaded["errors"] = list(errors)
    assert "проверка не прошла" in failure_reloaded["lfdrBadge"], failure_reloaded
    assert "ответ LfDR не прошёл проверку" in failure_reloaded["lfdrLastCheck"], failure_reloaded
    assert "проверка не прошла" in failure_reloaded["lfdrSummaryRow"], failure_reloaded
    assert failure_reloaded["errors"] == [], failure_reloaded
    page.screenshot(path=str(shots / f"{label}_lfdr_failure_reload_1440.jpg"),
                    type="jpeg", quality=78)
    assert writes.count("POST /api/random/test") == 2, writes
    assert "POST /api/config" not in writes, writes
    assert "POST /api/random/ibm/smoke" not in writes, writes
    assert "/api/status" not in reqs, ("LfDR/Random не ждёт полный статус", reqs)
    out["lfdr_immediate"] = after_immediate
    out["lfdr_success"] = after
    out["lfdr_reload"] = reloaded
    out["lfdr_failure_immediate"] = failure_immediate
    out["lfdr_failure_reload"] = failure_reloaded
    out["lfdr_non_get_requests"] = [w for w in writes if w]
    ctx.close()

    # 3) Scope switch loads chat status with honest loading, data, error/retry.
    _post_json(api_base + "/__test/reset")
    ctx, page, errors, reqs, writes = new_page()
    page.goto(base + "?fixture_role=global#/modules/random/settings",
              wait_until="domcontentloaded")
    _wait_ready(page)
    global_before = _snapshot(page)
    # Delay the fast summary response to observe the loading state on switch.
    _post_json(api_base + "/__test/fault", {
        "summary_delay_ms": 900, "summary_http": 0,
        "status_delay_ms": 25000, "status_http": 0})
    page.locator(".scope-trigger").first.click()
    page.wait_for_function("() => !!document.querySelector('#scope-panel')",
                           timeout=4000)
    page.locator(".scope-option").filter(has_text="Мастерская").first.click()
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='loading'); }",
        timeout=5000)
    loading = _snapshot(page)
    assert loading["statusKind"] == "loading", loading
    assert "Загружаем состояние случайности" in loading["lines"][2], loading
    assert any("загрузка…" in r for r in loading["rows"]), loading
    page.screenshot(path=str(shots / f"{label}_scope_loading_1440.jpg"),
                    type="jpeg", quality=78)
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }",
        timeout=9000)
    page.wait_for_timeout(250)
    chat_data = _snapshot(page)
    chat_data["errors"] = list(errors)
    assert chat_data["lines"][0].startswith("Выбран IBM Quantum."), chat_data
    assert all("нет данных" not in r for r in chat_data["rows"]), chat_data
    assert all("загрузка" not in r for r in chat_data["rows"]), chat_data
    assert "/api/status" not in reqs, ("Random scope не ждёт полный статус", reqs)
    page.screenshot(path=str(shots / f"{label}_scope_data_1440.jpg"),
                    type="jpeg", quality=80)
    # Explicit local mode inside chat scope also updates immediately (no reload).
    page.locator("[data-random-advanced] > summary").first.click()
    page.locator("[data-random-prng-mode]").select_option("pseudorandom")
    page.wait_for_function(
        "() => { const l=document.querySelector('[data-random-summary-line=\"1\"]');"
        " return !!(l && (l.innerText||'').indexOf('Выбран локальный режим') >= 0); }",
        timeout=8000)
    page.wait_for_timeout(250)
    chat_local = _snapshot(page)
    chat_local["errors"] = list(errors)
    assert chat_local["now"].startswith("локальный генератор"), chat_local
    assert chat_local["chain"].endswith("локальный (режим выбран)"), chat_local
    assert "IBM Quantum" not in chat_local["now"], chat_local
    assert chat_local["errors"] == [], chat_local
    page.screenshot(path=str(shots / f"{label}_scope_chat_local_1440.jpg"),
                    type="jpeg", quality=80)
    # Error then retry: summary_http=503; retry recovers without reload.
    _post_json(api_base + "/__test/fault", {
        "status_delay_ms": 0, "status_http": 0,
        "summary_http": 503, "summary_delay_ms": 0})
    page.locator(".scope-trigger").first.click()
    page.wait_for_function("() => !!document.querySelector('#scope-panel')",
                           timeout=4000)
    page.locator(".scope-option").filter(has_text="Весь бот").first.click()
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='error'); }",
        timeout=8000)
    error_state = _snapshot(page)
    assert error_state["retry"] is True, error_state
    assert "Не удалось получить состояние случайности" in error_state["lines"][2], error_state
    assert any("ошибка загрузки" in r for r in error_state["rows"]), error_state
    page.screenshot(path=str(shots / f"{label}_scope_error_1440.jpg"),
                    type="jpeg", quality=78)
    _post_json(api_base + "/__test/fault", {"summary_http": 0})
    page.locator("[data-random-status-retry]").first.click()
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }",
        timeout=8000)
    page.wait_for_timeout(250)
    retry_data = _snapshot(page)
    retry_data["errors"] = list(errors)
    assert retry_data["lines"][0].startswith("Выбран IBM Quantum."), retry_data
    assert retry_data["errors"] == [], retry_data
    page.screenshot(path=str(shots / f"{label}_scope_retry_1440.jpg"),
                    type="jpeg", quality=80)
    out["scope"] = {"global_before": global_before, "loading": loading,
                    "chat_data": chat_data, "chat_local": chat_local,
                    "error": error_state, "retry": retry_data,
                    "request_paths": sorted(set(reqs)),
                    "non_get_requests": [w for w in writes if w],
                    "full_status_requested": "/api/status" in reqs}
    ctx.close()

    # 4) Slow summary reload on Random: honest loading then ready (full
    # delayed >20s); summary failure -> retryable error.
    _post_json(api_base + "/__test/reset")
    _post_json(api_base + "/__test/fault", {
        "summary_delay_ms": 4000, "summary_http": 0,
        "status_delay_ms": 25000, "status_http": 0})
    ctx, page, errors, reqs, writes = new_page()
    page.goto(base + "?fixture_role=global#/modules/random/settings",
              wait_until="domcontentloaded")
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=25000)
    page.wait_for_function(
        "() => !!document.querySelector('[data-random-summary]')", timeout=10000)
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='loading'); }",
        timeout=6000)
    slow_loading = _snapshot(page)
    assert slow_loading["statusKind"] == "loading", slow_loading
    assert "Загружаем состояние случайности" in slow_loading["lines"][2], slow_loading
    assert all("загрузка…" in r for r in slow_loading["rows"]), slow_loading
    page.screenshot(path=str(shots / f"{label}_reload_slow_loading_1440.jpg"),
                    type="jpeg", quality=78)
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }",
        timeout=12000)
    page.wait_for_timeout(250)
    slow_ready = _snapshot(page)
    slow_ready["errors"] = list(errors)
    assert slow_ready["lines"][0].startswith("Выбран IBM Quantum."), slow_ready
    assert all("нет данных" not in r for r in slow_ready["rows"]), slow_ready
    assert "/api/status" not in reqs, ("Random reload не ждёт полный статус", reqs)
    page.screenshot(path=str(shots / f"{label}_reload_slow_ready_1440.jpg"),
                    type="jpeg", quality=80)
    _post_json(api_base + "/__test/fault", {
        "status_delay_ms": 0, "status_http": 0,
        "summary_http": 503, "summary_delay_ms": 0})
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=25000)
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='error'); }",
        timeout=8000)
    reload_error = _snapshot(page)
    assert reload_error["retry"] is True, reload_error
    assert "Не удалось получить состояние случайности" in reload_error["lines"][2], reload_error
    assert all("ошибка загрузки" in r for r in reload_error["rows"]), reload_error
    page.screenshot(path=str(shots / f"{label}_reload_error_1440.jpg"),
                    type="jpeg", quality=78)
    _post_json(api_base + "/__test/fault", {"summary_http": 0})
    page.locator("[data-random-status-retry]").first.click()
    page.wait_for_function(
        "() => { const e=document.querySelector('[data-random-summary]');"
        " return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }",
        timeout=8000)
    page.wait_for_timeout(250)
    reload_retry = _snapshot(page)
    reload_retry["errors"] = list(errors)
    assert reload_retry["lines"][0].startswith("Выбран IBM Quantum."), reload_retry
    page.screenshot(path=str(shots / f"{label}_reload_retry_1440.jpg"),
                    type="jpeg", quality=80)
    out["slow_reload"] = {"loading": slow_loading, "ready": slow_ready,
                           "error": reload_error, "retry": reload_retry,
                           "request_paths": sorted(set(reqs)),
                           "non_get_requests": [w for w in writes if w],
                           "full_status_requested": "/api/status" in reqs}
    ctx.close()
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--port", type=int, default=9494)
    ap.add_argument("--out", default=None)
    ap.add_argument("--shots-dir", default=None)
    ap.add_argument("--interactions", action="store_true")
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out) if args.out else EV / "raw" / f"rendered_{args.label}.json"
    shots = pathlib.Path(args.shots_dir) if args.shots_dir else (EV / "shots")
    shots.mkdir(parents=True, exist_ok=True)
    def _git(args_):
        try:
            return subprocess.check_output(["git"] + args_, cwd=str(root),
                                           text=True,
                                           stderr=subprocess.DEVNULL).strip()
        except Exception:
            return ""
    git_commit = _git(["rev-parse", "HEAD"])
    git_status = _git(["status", "--short"]).splitlines() if git_commit else []
    git_branch = _git(["branch", "--show-current"]) if git_commit else ""
    log = open("/tmp/opencode/r04_fixture.log", "w")
    srv = subprocess.Popen(
        [sys.executable, str(EV / "scripts/fixture_server.py"),
         "--port", str(args.port), "--root", str(root)],
        stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{args.port}/web/"
    if not wait_port(f"http://127.0.0.1:{args.port}/__fixture/boot.js"):
        srv.terminate()
        raise SystemExit("fixture server did not start")
    report = {
        "label": args.label,
        "root": str(root),
        "git_commit": git_commit or "base-archive-382df005505f8198b5255a1c8a0d6b2a32d0d422",
        "git_branch": git_branch or "(base archive)",
        "worktree_status": git_status,
        "fixture": "production-like example combo (IBM invalid_instance, explicit empty reserve, local fallback)",
        "widths": {},
    }
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium",
                                        args=ARGS)
            for w in WIDTHS:
                h = 900 if w >= 768 else 844
                ctx = browser.new_context(
                    viewport={"width": w, "height": h},
                    is_mobile=(w < 600), has_touch=(w < 600))
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(base + "?fixture_role=global#/modules/random/settings",
                          wait_until="domcontentloaded")
                try:
                    page.wait_for_function(
                        "() => document.body && document.body.classList.contains('app-ready')",
                        timeout=25000)
                except Exception as exc:
                    errors.append("app-ready timeout: " + str(exc))
                page.wait_for_timeout(700)
                # Ensure settings workspace tab is selected if route fell back.
                if not page.locator("[data-random-summary]").count():
                    try:
                        page.locator('[data-workspace-tab="settings"]').first.click()
                        page.wait_for_timeout(500)
                    except Exception as exc:
                        errors.append("settings click: " + str(exc))
                meas = metrics(page)
                meas["errors"] = errors
                # Screenshot main page (full viewport) and summary card.
                page.screenshot(path=str(shots / f"{args.label}_random_{w}.jpg"),
                                type="jpeg", quality=78)
                if page.locator("[data-random-summary]").count():
                    page.locator("[data-random-summary]").screenshot(
                        path=str(shots / f"{args.label}_random_summary_{w}.jpg"),
                        type="jpeg", quality=80)
                # At narrow/wide representative sizes also open key cards/diagnostics.
                if w in (390, 1440):
                    try:
                        page.locator("[data-random-provider-details] > summary").first.click()
                        page.wait_for_timeout(250)
                        page.locator("[data-random-provider-details]").scroll_into_view_if_needed()
                        page.screenshot(path=str(shots / f"{args.label}_random_keys_{w}.jpg"),
                                        type="jpeg", quality=78)
                        meas["keysOpened"] = metrics(page)
                        meas["keysOpened"]["lfdrButton"] = page.evaluate("""() => { const b=document.querySelector('[data-random-check-lfdr]'); return b ? {disabled:b.disabled, text:(b.innerText||'').trim(), visible:b.getBoundingClientRect().width>0} : null; }""")
                        page.locator("[data-random-diagnostics] > summary").first.click()
                        page.wait_for_timeout(250)
                        page.locator("[data-random-diagnostics]").scroll_into_view_if_needed()
                        page.screenshot(path=str(shots / f"{args.label}_random_diag_{w}.jpg"),
                                        type="jpeg", quality=78)
                    except Exception as exc:
                        errors.append("details: " + str(exc))
                # Draft preview / reset interaction at 390 (after only if controls exist).
                if w == 390 and page.locator("[data-random-action-configure]").count():
                    try:
                        page.locator("[data-random-action-configure]").click()
                        page.wait_for_timeout(250)
                        meas["draftPreview"] = page.evaluate(
                            "() => { const e=document.querySelector('[data-random-chain-preview]');"
                            " return e ? (e.innerText||'').trim() : ''; }")
                        page.screenshot(path=str(shots / f"{args.label}_random_draft_390.jpg"),
                                        type="jpeg", quality=78)
                    except Exception as exc:
                        errors.append("configure: " + str(exc))
                report["widths"][str(w)] = meas
                ctx.close()
            if args.interactions:
                report["interactions"] = run_interactions(
                    browser, base,
                    f"http://127.0.0.1:{args.port}", shots, args.label)
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
        log.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
