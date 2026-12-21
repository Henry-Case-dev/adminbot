#!/usr/bin/env python3
"""R05-PERF status/state recovery scenarios on loopback fixture (real web/)."""
from __future__ import annotations
import argparse, json, pathlib, sys, time, urllib.request
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
SCRIPTS = HERE.parent
EVIDENCE = HERE.parents[1]
ROOT_DEFAULT = HERE.parents[5]
sys.path.insert(0, str(SCRIPTS))
import probe_perf as pp  # noqa: E402


def post(url, body=None, timeout=10):
    req = urllib.request.Request(url, data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def get_json(url, timeout=10):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def new_page(browser, base, viewport=None, dpr=2):
    viewport = viewport or {"width": 390, "height": 844}
    ctx = browser.new_context(viewport=viewport, device_scale_factor=dpr,
                              is_mobile=viewport["width"] <= 500,
                              has_touch=viewport["width"] <= 500,
                              locale="ru-RU", timezone_id="Europe/Moscow")
    ctx.add_init_script(pp.INIT_SCRIPT)
    ctx.add_cookies([{"name": "fixture_role", "value": "global", "url": base.split("/web")[0]}])
    page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return ctx, page, errors


def wait_ready(page, timeout=15000):
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=timeout)


def wait_summary_usable(page, timeout=10000):
    page.wait_for_function("""() => {
      const s = document.querySelector('[data-summary-state]');
      if (!s) return false;
      const st = s.getAttribute('data-summary-state');
      const v = s.querySelector('.nc-kpi__value');
      return !!(st && st !== 'loading' && v && String(v.textContent||'').trim() !== '—');
    }""", timeout=timeout)


def summary_times(page):
    return page.evaluate("""() => {
      const P = window.__r05 || {marks:{}};
      return {marks: P.marks, api: P.api || []};
    }""")


def ui_state(page):
    return page.evaluate(r"""() => {
      const q = (s) => document.querySelector(s);
      const qa = (s) => Array.from(document.querySelectorAll(s));
      const norm = (el) => el ? (el.innerText || '').replace(/\s+/g, ' ').trim() : '';
      const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect();
        return !!(r.width > 1 && r.height > 1) && getComputedStyle(el).visibility !== 'hidden'; };
      const sum = q('[data-summary-state]');
      const vm = window.__adminbotVm || null;
      return {
        appReady: !!(document.body && document.body.classList.contains('app-ready')),
        summaryState: sum ? sum.getAttribute('data-summary-state') : null,
        summaryText: norm(sum).slice(0, 800),
        kpisVisible: vis(q('.nc-kpis')),
        summaryVersion: norm(q('.nc-kpi__value')),
        waitVisible: vis(q('.nc-wait')),
        staleVisible: vis(q('[data-status-stale]')),
        staleText: norm(q('[data-status-stale]')),
        detailErrorVisible: vis(q('[data-status-detail-error]')),
        detailErrorText: norm(q('[data-status-detail-error]')),
        detailLoadingVisible: vis(q('[data-status-detail-loading]')),
        statusErrorVisible: vis(q('[data-status-error]')),
        statusErrorText: norm(q('[data-status-error]')),
        problemVisible: vis(q('.nc-problem')),
        statusLineVisible: vis(q('.nc-status-line')),
        gridVisible: vis(q('.status-grid')),
        footerStatusVisible: vis(q('.nc-statusbar > span:first-child')),
        refreshDisabled: q('[data-status-refresh]') ? q('[data-status-refresh]').disabled : null,
        staleRetry: !!q('[data-status-stale-retry]'),
        statusErrorRetry: !!q('[data-status-error-retry]'),
        detailRetry: !!q('[data-status-detail-retry]'),
        vm: vm ? {
          activeTab: vm.activeTab, activeChatId: vm.activeChatId,
          statusLoading: vm.statusLoading, statusRefreshing: vm.statusRefreshing,
          statusPartial: vm.statusPartial, statusDetailBusy: vm.statusDetailBusy,
          statusDetailError: vm.statusDetailError, statusError: vm.statusError,
          statusSummaryAt: vm.statusSummaryAt, statusFullAt: vm.statusFullAt,
          statusSummaryAttemptAt: vm.statusSummaryAttemptAt,
          statusSummaryResult: vm.statusSummaryResult,
          statusDetailAttemptAt: vm.statusDetailAttemptAt,
          statusDetailResult: vm.statusDetailResult,
        } : null,
      };
    }""")


def scenario_slow_full(browser, base, api_base, shots, label, wait_timeout=True):
    post(api_base + "/__test/reset")
    post(api_base + "/__test/fault", {"status_delay_ms": 25000})
    ctx, page, errors = new_page(browser, base)
    t0 = time.perf_counter()
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    wait_summary_usable(page)
    summary_ready_at = round((time.perf_counter() - t0) * 1000, 1)
    page.wait_for_timeout(800)
    mid = ui_state(page)
    shots.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(shots / f"{label}_slow_full_summary.jpg"), type="jpeg", quality=78)
    # navigation remains available while full /api/status is stalled
    nav_ok = False
    try:
        page.click("[data-drawer-trigger]", timeout=3000)
        page.wait_for_timeout(200)
        nav_ok = page.locator(".app-drawer.open").count() > 0
        page.keyboard.press("Escape")
    except Exception as e:
        mid["navError"] = str(e)
    # Wait for local detail timeout (20s) and recovery when delay removed
    out = {"summary_ready_at_ms": summary_ready_at, "mid": mid,
           "nav_ok": nav_ok, "errors": errors}
    if wait_timeout:
        try:
            page.wait_for_selector("[data-status-detail-error]", state="visible", timeout=26000)
        except Exception as e:
            out["detailTimeoutError"] = str(e)
        out["afterTimeout"] = ui_state(page)
        out["timeoutAtMs"] = round((time.perf_counter() - t0) * 1000, 1)
        page.screenshot(path=str(shots / f"{label}_slow_full_timeout.jpg"), type="jpeg", quality=78)
        post(api_base + "/__test/fault", {"status_delay_ms": 0, "status_http": 0})
        try:
            page.click("[data-status-detail-retry]", timeout=5000)
            page.wait_for_function("""() => {
              const vm = window.__adminbotVm || {};
              const e = document.querySelector('[data-status-detail-error]');
              return (!e || !e.innerText.trim()) && vm.statusFullAt > 0 && !vm.statusDetailBusy;
            }""", timeout=12000)
            wait_summary_usable(page)
            out["recovered"] = ui_state(page)
        except Exception as e:
            out["recoveryError"] = str(e)
            out["recovered"] = ui_state(page)
    ctx.close()
    return out


def scenario_detail_failure(browser, base, api_base, shots, label):
    post(api_base + "/__test/reset")
    post(api_base + "/__test/fault", {"status_http": 503})
    ctx, page, errors = new_page(browser, base)
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    wait_summary_usable(page)
    page.wait_for_selector("[data-status-detail-error]", state="visible", timeout=12000)
    out = {"beforeRetry": ui_state(page), "errors": errors}
    page.screenshot(path=str(shots / f"{label}_detail_error.jpg"), type="jpeg", quality=78)
    post(api_base + "/__test/fault", {"status_http": 0})
    page.click("[data-status-detail-retry]")
    page.wait_for_function("""() => {
      const vm = window.__adminbotVm || {};
      const e = document.querySelector('[data-status-detail-error]');
      return (!e || !e.innerText.trim()) && vm.statusFullAt > 0 && !vm.statusDetailBusy;
    }""", timeout=12000)
    wait_summary_usable(page)
    out["afterRetry"] = ui_state(page)
    ctx.close()
    return out


def scenario_summary_failure(browser, base, api_base, shots, label):
    post(api_base + "/__test/reset")
    post(api_base + "/__test/fault", {"summary_http": 503})
    ctx, page, errors = new_page(browser, base)
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    page.wait_for_selector("[data-status-error]", state="visible", timeout=12000)
    out = {"beforeRetry": ui_state(page), "errors": errors}
    page.screenshot(path=str(shots / f"{label}_summary_error.jpg"), type="jpeg", quality=78)
    post(api_base + "/__test/fault", {"summary_http": 0})
    page.click("[data-status-error-retry]")
    wait_summary_usable(page)
    page.wait_for_timeout(300)
    out["afterRetry"] = ui_state(page)
    ctx.close()
    return out


def scenario_stale_refresh(browser, base, api_base, shots, label):
    post(api_base + "/__test/reset")
    ctx, page, errors = new_page(browser, base)
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    wait_summary_usable(page)
    page.wait_for_timeout(500)
    post(api_base + "/__test/fault", {"summary_http": 503})
    page.click("[data-status-refresh]")
    page.wait_for_selector("[data-status-stale]", state="visible", timeout=12000)
    out = {"stale": ui_state(page), "errors": errors}
    page.screenshot(path=str(shots / f"{label}_stale_summary.jpg"), type="jpeg", quality=78)
    post(api_base + "/__test/fault", {"summary_http": 0})
    page.click("[data-status-stale-retry]")
    page.wait_for_function("""() => {
      const e=document.querySelector('[data-status-stale]');
      return !e;
    }""", timeout=12000)
    wait_summary_usable(page)
    out["afterRecovery"] = ui_state(page)
    ctx.close()
    return out


def scenario_slow_full_refresh(browser, base, api_base, shots, label):
    post(api_base + "/__test/reset")
    post(api_base + "/__test/fault", {"status_delay_ms": 25000})
    ctx, page, errors = new_page(browser, base)
    reqs = []
    page.on("request", lambda r: reqs.append((r.method, r.url, r.headers.get("x-chat-id"))))
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    wait_summary_usable(page)
    page.wait_for_timeout(500)
    state1 = ui_state(page)
    reqs.clear()
    # Trigger a fresh summary while the old full is still stalled.
    page.click("[data-status-refresh]")
    page.wait_for_timeout(1200)
    state2 = ui_state(page)
    data = summary_times(page)
    out = {"before": state1, "afterRefresh": state2,
           "requests": [r[1].replace(base.split("/web")[0], "") for r in reqs],
           "api": [{k: a.get(k) for k in ("path", "start", "end", "status", "aborted", "error")}
                   for a in data.get("api", []) if a.get("path") in ("/api/status", "/api/status/summary")],
           "errors": errors}
    page.screenshot(path=str(shots / f"{label}_slow_full_refresh.jpg"), type="jpeg", quality=78)
    ctx.close()
    return out


def scenario_db_busy(browser, base, api_base, shots, label):
    post(api_base + "/__test/reset")
    post(api_base + "/__test/fault", {"shared_db_blocked": True})
    ctx, page, errors = new_page(browser, base)
    t0 = time.perf_counter()
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    wait_summary_usable(page)
    at = round((time.perf_counter() - t0) * 1000, 1)
    page.wait_for_timeout(500)
    out = {"summary_usable_at_ms": at, "state": ui_state(page), "errors": errors}
    page.screenshot(path=str(shots / f"{label}_db_busy.jpg"), type="jpeg", quality=78)
    post(api_base + "/__test/fault", {"shared_db_blocked": False})
    ctx.close()
    return out


def scenario_legacy_no_summary(browser, base, api_base, shots, label):
    post(api_base + "/__test/reset")
    post(api_base + "/__test/fault", {"summary_http": 404})
    ctx, page, errors = new_page(browser, base)
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    wait_summary_usable(page, timeout=15000)
    page.wait_for_timeout(400)
    out = {"state": ui_state(page), "errors": errors}
    ctx.close()
    return out


def scenario_scope_and_leave(browser, base, api_base, shots, label):
    post(api_base + "/__test/reset")
    post(api_base + "/__test/fault", {"summary_delay_ms": 2500, "status_delay_ms": 2500})
    ctx, page, errors = new_page(browser, base)
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    page.wait_for_function("() => (window.__adminbotVm && window.__adminbotVm.accessChats && window.__adminbotVm.accessChats.length >= 2)", timeout=10000)
    # initial summary is still delayed; clear delay for the new scope request,
    # then switch scope so the old in-flight summary must be cancelled.
    post(api_base + "/__test/fault", {"summary_delay_ms": 0, "status_delay_ms": 0})
    page.evaluate("() => window.__adminbotVm.setActiveChat(-1001987654322)")
    page.wait_for_timeout(350)
    mid = ui_state(page)
    wait_summary_usable(page, timeout=12000)
    page.wait_for_timeout(300)
    after_scope = ui_state(page)
    data1 = summary_times(page)
    # Start another delayed status load on the chat scope and leave Status while
    # it is in flight; leaving must cancel (not timeout) old requests.
    post(api_base + "/__test/fault", {"summary_delay_ms": 2500, "status_delay_ms": 2500})
    page.click("[data-status-refresh]")
    page.wait_for_timeout(250)
    page.click("[data-drawer-trigger]")
    page.wait_for_timeout(120)
    try:
        page.get_by_role("button", name="Модули", exact=True).first.click(timeout=3000)
    except Exception:
        page.evaluate("() => window.__adminbotVm.setTab('modules')")
    page.wait_for_timeout(400)
    left = ui_state(page)
    data2 = summary_times(page)
    post(api_base + "/__test/fault", {"summary_delay_ms": 0, "status_delay_ms": 0})
    page.click("[data-drawer-trigger]")
    page.wait_for_timeout(100)
    try:
        page.get_by_role("button", name="Статус", exact=True).first.click(timeout=3000)
    except Exception:
        page.evaluate("() => window.__adminbotVm.setTab('status')")
    wait_summary_usable(page, timeout=12000)
    page.wait_for_timeout(300)
    reentered = ui_state(page)
    out = {"afterScopeSwitchMid": mid, "afterScopeSwitch": after_scope,
           "left": left, "reentered": reentered,
           "statusApi1": [{k: a.get(k) for k in ("path","start","end","status","aborted","error")}
                          for a in data1.get("api", []) if a.get("path") in ("/api/status","/api/status/summary")],
           "statusApi2": [{k: a.get(k) for k in ("path","start","end","status","aborted","error")}
                          for a in data2.get("api", []) if a.get("path") in ("/api/status","/api/status/summary")],
           "errors": errors}
    ctx.close()
    return out

def scenario_hidden_work(browser, base, api_base, label):
    post(api_base + "/__test/reset")
    ctx, page, errors = new_page(browser, base)
    page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
    wait_ready(page)
    wait_summary_usable(page)
    data_early = page.evaluate("""() => {
      const P = window.__r05 || {};
      const usable = P.summaryUsable || Infinity;
      const early = (P.api || []).filter(a => (a.start || Infinity) <= usable)
        .map(a => a.path);
      return {early};
    }""")
    page.wait_for_timeout(2200)
    data = page.evaluate("""() => {
      const P = window.__r05 || {};
      return {all: (P.api || []).map(a => a.path)};
    }""")
    hidden_only = ["/api/admins", "/api/roles", "/api/chat_lore/chats",
                   "/api/oversight/summary", "/api/analytics/context-budgets"]
    all_paths = data["all"]
    early_paths = data_early["early"]
    ctx.close()
    return {"early_before_usable": early_paths, "all_after": all_paths,
            "count_early": len(early_paths), "count_all": len(all_paths),
            "hidden_tab_endpoints_in_early": [p for p in early_paths if p in hidden_only],
            "hidden_tab_endpoints_in_all": [p for p in sorted(set(all_paths)) if p in hidden_only],
            "errors": errors}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--label", default="after")
    ap.add_argument("--out", default=None)
    ap.add_argument("--shots", default=None)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--set", default="all", help="comma list or all")
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out) if args.out else (EVIDENCE / "raw" / f"scenarios_{args.label}.json")
    shots = pathlib.Path(args.shots) if args.shots else (EVIDENCE / "shots")
    shots.mkdir(parents=True, exist_ok=True)
    port = args.port or pp.free_port()
    fixture = SCRIPTS / "fixture_server.py"
    proc = pp.subprocess.Popen([sys.executable, str(fixture), "--root", str(root), "--port", str(port)],
                               stdout=pp.subprocess.DEVNULL, stderr=pp.subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}/web/"
    api_base = f"http://127.0.0.1:{port}"
    try:
        if not pp.wait_port(base, 15):
            raise SystemExit("fixture did not start")
        names = ["slow_full", "detail_failure", "summary_failure", "stale_refresh",
                 "slow_full_refresh", "db_busy", "legacy_no_summary", "scope_leave",
                 "hidden_work"]
        if args.set != "all":
            names = [x for x in args.set.split(",") if x in names]
        result = {"label": args.label, "root": str(root),
                  "captured_at": datetime.now(timezone.utc).isoformat(),
                  "client": "emulated headless Chromium; not native Telegram",
                  "viewport": {"width": 390, "height": 844}, "dpr": 2,
                  "network": "local loopback (faults via fixture delays/HTTP)",
                  "data": "loopback fixture synthetic production-shaped dataset",
                  "scenarios": {}}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path="/usr/bin/chromium",
                                         args=pp.ARGS)
            try:
                if "slow_full" in names:
                    result["scenarios"]["slow_full"] = scenario_slow_full(
                        browser, base, api_base, shots, args.label, wait_timeout=True)
                if "detail_failure" in names:
                    result["scenarios"]["detail_failure"] = scenario_detail_failure(
                        browser, base, api_base, shots, args.label)
                if "summary_failure" in names:
                    result["scenarios"]["summary_failure"] = scenario_summary_failure(
                        browser, base, api_base, shots, args.label)
                if "stale_refresh" in names:
                    result["scenarios"]["stale_refresh"] = scenario_stale_refresh(
                        browser, base, api_base, shots, args.label)
                if "slow_full_refresh" in names:
                    result["scenarios"]["slow_full_refresh"] = scenario_slow_full_refresh(
                        browser, base, api_base, shots, args.label)
                if "db_busy" in names:
                    result["scenarios"]["db_busy"] = scenario_db_busy(
                        browser, base, api_base, shots, args.label)
                if "legacy_no_summary" in names:
                    result["scenarios"]["legacy_no_summary"] = scenario_legacy_no_summary(
                        browser, base, api_base, shots, args.label)
                if "scope_leave" in names:
                    result["scenarios"]["scope_leave"] = scenario_scope_and_leave(
                        browser, base, api_base, shots, args.label)
                if "hidden_work" in names:
                    result["scenarios"]["hidden_work"] = scenario_hidden_work(
                        browser, base, api_base, args.label)
            finally:
                browser.close()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps(result["scenarios"], ensure_ascii=False, indent=2)[:8000])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
