#!/usr/bin/env python3
"""R04-05 rendered probe: before/after timings, states and screenshots.

Runs the REAL web/ checkout (baseline or candidate) against an isolated local
fixture (no production, no Telegram) with representative large cognitive-map
payloads produced by the real builder on a synthetic representative DB.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]
WIDTHS = [(320, 640), (390, 844), (768, 1024), (1024, 768), (1440, 900)]

INIT_HOOK = r"""(() => {
  window.__probe = {
    t0: performance.now(),
    api: [],
    listeners: {window: {}, document: {}},
    errors: [],
  };
  const origFetch = window.fetch.bind(window);
  window.fetch = function(input, init) {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    const rec = {url: url, t0: performance.now(), t1: null, ms: null,
                 ok: null, status: null, error: null, aborted: false};
    window.__probe.api.push(rec);
    if (init && init.signal) {
      try {
        if (init.signal.aborted) rec.aborted = true;
        init.signal.addEventListener('abort', () => { rec.aborted = true; }, {once: true});
      } catch (e) {}
    }
    return origFetch(input, init).then(function(resp) {
      rec.t1 = performance.now();
      rec.ms = +(rec.t1 - rec.t0).toFixed(1);
      rec.ok = resp.ok;
      rec.status = resp.status;
      return resp;
    }).catch(function(err) {
      rec.t1 = performance.now();
      rec.ms = +(rec.t1 - rec.t0).toFixed(1);
      rec.ok = false;
      rec.error = String(err && err.message || err);
      throw err;
    });
  };
})();"""


def post(api, path, body=None):
    req = urllib.request.Request(api + path,
                                 data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        return json.loads(urllib.request.urlopen(req, timeout=10).read().decode())
    except Exception as exc:
        return {"error": str(exc)}


def get_json(api, path):
    try:
        return json.loads(urllib.request.urlopen(api + path, timeout=10).read().decode())
    except Exception as exc:
        return {"error": str(exc)}


def reset(api):
    return post(api, "/__test/reset", {})


def fault(api, **kw):
    return post(api, "/__test/fault", kw)


def boot(page, base, wait_ready=True):
    page.goto(base, wait_until="domcontentloaded")
    if wait_ready:
        page.wait_for_function(
            "() => document.body && document.body.classList.contains('app-ready')",
            timeout=60000)
        return t(page)
    return t(page)


def t(page):
    return page.evaluate("() => +performance.now().toFixed(1)")


def wait_for(page, fn, arg=None, timeout=12000):
    page.wait_for_function(fn, arg=arg, timeout=timeout)
    return t(page)


def summary_metrics(page):
    return page.evaluate("""() => {
      const root = document.querySelector('.nc-home-summary');
      const kpis = [...document.querySelectorAll('.nc-kpi')];
      const errKpi = kpis.find(k => /Ошибк/i.test(k.textContent || ''));
      const warnKpi = kpis.find(k => /Предупреждени/i.test(k.textContent || ''));
      const toasts = [...document.querySelectorAll('.toast')].map(x => ({
        text: (x.textContent || '').trim(), kind: x.className,
        visible: !!(x.offsetWidth || x.offsetHeight),
        rect: (() => { const r = x.getBoundingClientRect();
          return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })()
      }));
      const detailErr = document.querySelector('.nc-detail-note');
      const logErr = document.querySelector('[data-log-counts-error]');
      const errVal = errKpi ? (errKpi.querySelector('.nc-kpi__value') || {}).textContent : null;
      const warnVal = warnKpi ? (warnKpi.querySelector('.nc-kpi__value') || {}).textContent : null;
      return {
        summaryState: root ? root.getAttribute('data-summary-state') : null,
        statusLine: (document.querySelector('.nc-status-line') || {}).innerText || '',
        errVal: errVal ? errVal.trim() : null,
        warnVal: warnVal ? warnVal.trim() : null,
        errKpiText: errKpi ? errKpi.innerText.trim().replace(/\\s+/g, ' ') : null,
        detailNote: detailErr ? detailErr.innerText.trim().replace(/\\s+/g, ' ') : null,
        logCountsError: logErr ? logErr.innerText.trim().replace(/\\s+/g, ' ') : null,
        toasts: toasts,
        toastVisible: toasts.some(x => x.visible),
        summaryVisible: !!root,
        kpisVisible: kpis.length > 0,
        overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
      };
    }""")


def map_metrics(page, full=False):
    return page.evaluate("""(full) => {
      const scope = document.querySelector(full ? '.status-graph-full' : '[data-cog-map]');
      const stateEl = scope ? scope.querySelector('[data-cog-state]') : null;
      const canvas = scope ? scope.querySelector('.cognition-graph') : null;
      const errEl = scope ? scope.querySelector('[data-cog-load-error]') : null;
      const retry = scope ? scope.querySelector('[data-cog-load-retry], [data-cog-retry]') : null;
      const r = canvas ? canvas.getBoundingClientRect() : null;
      const cs = canvas ? getComputedStyle(canvas) : null;
      const visCanvas = scope ? scope.querySelectorAll('.cognition-graph canvas').length : 0;
      const toasts = [...document.querySelectorAll('.toast')].filter(x => x.offsetWidth || x.offsetHeight)
        .map(x => (x.textContent || '').trim());
      const vm = window.__adminbotVm || null;
      const nodes = vm && vm._cogView ? (vm._cogView.nodes || []).length : null;
      const edges = vm && vm._cogView ? (vm._cogView.edges || []).length : null;
      return {
        found: !!scope,
        state: scope ? scope.getAttribute('data-cog-state') : null,
        innerState: stateEl ? stateEl.getAttribute('data-cog-state') : null,
        text: errEl ? errEl.innerText.trim().replace(/\\s+/g, ' ') : null,
        retryVisible: !!(retry && retry.offsetWidth && retry.offsetHeight),
        canvasHidden: canvas ? (canvas.hidden || (cs && cs.display === 'none')) : null,
        canvasH: r ? Math.round(r.height) : null,
        canvasW: r ? Math.round(r.width) : null,
        visCanvases: visCanvas,
        toastVisible: toasts.length > 0,
        toasts: toasts,
        errorObj: vm && vm.cogLoadError ? vm.cogLoadError.message : null,
        graphDataNodes: vm && vm.cognitionGraphData ? (vm.cognitionGraphData.nodes || []).length : null,
        viewNodes: nodes, viewEdges: edges,
        busy: !!(vm && vm._cogGraphBusy),
        loading: !!(vm && vm.cognitionGraphLoading),
        scopeText: scope ? (scope.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 500) : null,
        activeTab: vm ? vm.activeTab : null,
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
        overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
      };
    }""", full)


def shots_dir_capture(page, out_dir, name, scroll_sel=None):
    if scroll_sel:
        try:
            page.locator(scroll_sel).first.scroll_into_view_if_needed(timeout=4000)
            page.wait_for_timeout(120)
        except Exception:
            pass
    p = Path(out_dir) / "shots" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(p), type="jpeg", quality=58)
    return str(p.relative_to(out_dir))


def map_success_ready(page, timeout=60000):
    return wait_for(page, """() => {
      const sc = document.querySelector('[data-cog-map]');
      if (!sc) return false;
      const st = sc.getAttribute('data-cog-state');
      const g = sc.querySelector('.cognition-graph');
      const vis = g && g.querySelector('canvas');
      return st === 'ready' && !!vis && !g.hidden;
    }""", timeout=timeout)


def map_error_ready(page, timeout=30000):
    return wait_for(page, """() => {
      const sc = document.querySelector('[data-cog-map]');
      if (!sc) return false;
      const st = sc.getAttribute('data-cog-state');
      if (st !== 'error' && st !== 'not_loaded') return false;
      const err = sc.querySelector('[data-cog-load-error]');
      return !!err && !!err.innerText.trim();
    }""", timeout=timeout)


def log_counts_ready(page, timeout=6000):
    return wait_for(page, """() => {
      const kpis = [...document.querySelectorAll('.nc-kpi')];
      const k = kpis.find(x => /Ошибк/i.test(x.textContent || ''));
      if (!k) return false;
      const v = k.querySelector('.nc-kpi__value');
      const txt = v ? (v.textContent || '').trim() : '';
      const err = document.querySelector('[data-log-counts-error]');
      return txt !== '—' && txt !== '' || !!err;
    }""", timeout=timeout)


def api_snapshot(api):
    st = get_json(api, "/__test/state")
    log = st.get("api_log") or []
    return {
        "api_log_tail": log[-40:],
        "map_requests": [x for x in log if x.get("path") == "/api/memory/cognitive-map"],
        "status_requests": [x for x in log if x.get("path") in
                            ("/api/status", "/api/status/summary")],
        "logs_requests": [x for x in log if x.get("path") == "/api/status/logs"],
        "vis_log": st.get("vis_log") or [],
        "status_full_started_at": st.get("status_full_started_at"),
        "total_api_gets": len(log),
    }


def client_probe(page):
    return page.evaluate("""() => {
      const p = window.__probe;
      const map = (p.api || []).filter(x => x.url.indexOf('/api/memory/cognitive-map') >= 0);
      const summary = (p.api || []).filter(x => x.url.indexOf('/api/status/summary') >= 0);
      const full = (p.api || []).filter(x => /\\/api\\/status(\\?|$)/.test(x.url));
      const logs = (p.api || []).filter(x => x.url.indexOf('/api/status/logs') >= 0);
      const all = p.api || [];
      const firstMapIdx = all.findIndex(x => x.url.indexOf('/api/memory/cognitive-map') >= 0);
      let visRes = [];
      let preloadHref = null;
      let scriptSrcs = [];
      try {
        visRes = performance.getEntriesByType('resource')
          .filter(e => /vis-network\\.min\\.js/.test(e.name))
          .map(e => ({ name: e.name,
            start_ms: Math.round(e.startTime),
            response_start_ms: Math.round(e.responseStart || 0),
            response_end_ms: Math.round(e.responseEnd || 0),
            duration_ms: Math.round(e.duration || 0),
            transfer: e.transferSize || 0,
            status: e.responseStatus || null }));
        const pre = document.querySelector(
          'link[rel="preload"][as="script"][href*="/static/vendor/vis-network/vis-network.min.js"]');
        preloadHref = pre ? pre.getAttribute('href') : null;
        scriptSrcs = [...document.querySelectorAll(
          'script[src*="/static/vendor/vis-network/vis-network.min.js"]')]
          .map(x => x.getAttribute('src'));
      } catch (eVis) {}
      return {
        apiCount: all.length,
        mapCalls: map,
        mapCount: map.length,
        mapCallIndex: firstMapIdx,
        pathsBeforeFirstMap: firstMapIdx >= 0
          ? all.slice(0, firstMapIdx).map(x => x.url) : [],
        summaryCalls: summary,
        fullCalls: full,
        logCalls: logs,
        visResources: visRes,
        visPreloadHref: preloadHref,
        visScriptSrcs: scriptSrcs,
        errors: p.errors || [],
      };
    }""")


def run_success(browser, base, api, out, results):
    reset(api)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    page.on("pageerror", lambda e: results.setdefault("pageerrors", []).append(str(e)))
    t0 = time.perf_counter()
    t_ready = boot(page, base)
    t_summary = wait_for(page, "() => !!document.querySelector('.nc-kpis') && document.querySelector('.nc-kpis').offsetHeight > 0")
    t_counts = log_counts_ready(page)
    t_map = map_success_ready(page)
    page.wait_for_timeout(350)
    core_metrics = map_metrics(page)
    core_client = client_probe(page)
    core_server = api_snapshot(api)
    load_more = {"visible": False}
    try:
        lm = page.locator("[data-cog-map] [data-cog-load-more]")
        if lm.count() > 0 and lm.first.is_visible():
            load_more["note"] = page.locator("[data-cog-core-map]").first.inner_text()
            load_more["label_before"] = lm.first.inner_text()
            load_more["core_screenshot_1440"] = shots_dir_capture(
                page, out, "success_core_1440.jpg", "[data-cog-map]")
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(160)
            load_more["core_screenshot_390"] = shots_dir_capture(
                page, out, "success_core_390.jpg", "[data-cog-map]")
            page.set_viewport_size({"width": 1440, "height": 900})
            page.wait_for_timeout(160)
            before_calls = len((client_probe(page).get("mapCalls") or []))
            t_click = t(page)
            lm.first.click(timeout=4000)
            t_full = wait_for(page, """() => {
              const vm = window.__adminbotVm;
              const sc = document.querySelector('[data-cog-map]');
              return !!(vm && vm.cogMapDetail === 'full'
                && vm._cogGraphLoadedDetail === 'full'
                && vm._cogGraphBusy === false
                && vm.cognitionGraphLoading === false
                && sc && sc.getAttribute('data-cog-state') === 'ready'
                && sc.querySelector('.cognition-graph canvas'));
            }""", timeout=60000)
            page.wait_for_timeout(350)
            load_more.update({
                "visible": True, "click_to_full_ms": round(t_full - t_click, 1),
                "calls_before": before_calls,
                "calls_after": len((client_probe(page).get("mapCalls") or [])),
                "map": map_metrics(page), "client": client_probe(page),
                "server": api_snapshot(api),
            })
    except Exception as exc:
        load_more["error"] = str(exc)
    m = map_metrics(page)
    s = summary_metrics(page)
    cp = client_probe(page)
    srv = api_snapshot(api)
    # search / filters / fullscreen on loaded map
    inter = {}
    try:
        if page.locator("[data-cog-omni-input]").count():
            page.locator("[data-cog-omni-input]").fill("Факт")
            page.wait_for_timeout(60)
            inter["localRowsImmediate"] = page.locator("[data-cog-omni-item]").count()
            page.wait_for_timeout(650)
            rows = page.locator("[data-cog-omni-item]").count()
            inter["omniboxRows"] = rows
            if rows:
                inter["searchRowText"] = page.locator("[data-cog-omni-item]").first.inner_text()
                page.locator("[data-cog-omni-item]").first.dispatch_event("mousedown")
                page.wait_for_timeout(300)
                inter["afterSelectNotice"] = page.locator(".cog-omni__status").inner_text()
        # filters in legacy fallback are tested separately
        page.locator("[data-cog-open-full]").click()
        page.wait_for_timeout(500)
        inter["fullscreenOpen"] = page.locator(".status-graph-full").count() > 0
        inter["fullscreenCanvas"] = page.locator(".status-graph-full .cognition-graph canvas").count() > 0
        if page.locator("[data-cog-close]").count():
            page.locator("[data-cog-close]").click()
            page.wait_for_timeout(350)
            inter["fullscreenClosed"] = page.locator(".status-graph-full").count() == 0
    except Exception as exc:
        inter["error"] = str(exc)
    results["success"] = {
        "timings_ms": {
            "app_ready": t_ready,
            "summary_visible": t_summary,
            "log_counts_ready": t_counts,
            "map_ready": t_map,
            "summary_after_ready": round(t_summary - t_ready, 1),
            "map_after_ready": round(t_map - t_ready, 1),
            "wall_total_ms": round((time.perf_counter() - t0) * 1000, 1),
        },
        "core": {"map": core_metrics, "client": core_client,
                 "server": core_server},
        "load_more": load_more,
        "map": m, "summary": s, "client": cp, "server": srv,
        "interactions": inter,
    }
    results["success"]["screenshots"] = {}
    # success screenshots at widths
    for w, h in WIDTHS:
        page.set_viewport_size({"width": w, "height": h})
        page.wait_for_timeout(220)
        results["success"]["screenshots"][f"{w}"] = shots_dir_capture(
            page, out, f"success_map_{w}.jpg", "[data-cog-map]")
        results["success"][f"map_{w}"] = map_metrics(page)
    # short frames sequence at 1440 after reload
    page.set_viewport_size({"width": 1440, "height": 900})
    ctx.close()
    return results


def run_summary_partial(browser, base, api, out, results):
    reset(api)
    fault(api, status_delay_ms=20000)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    t_ready = boot(page, base)
    t_summary = wait_for(page, "() => !!document.querySelector('.nc-kpis') && document.querySelector('.nc-kpis').offsetHeight > 0")
    state_early = summary_metrics(page)
    t_counts = None
    counts_early_ready = False
    try:
        t_counts = log_counts_ready(page, timeout=2600)
        counts_early_ready = True
    except Exception:
        counts_early_ready = False
    state_after_wait = summary_metrics(page)
    results["summary_partial"] = {
        "timings_ms": {
            "app_ready": t_ready,
            "summary_visible": t_summary,
            "summary_after_ready": round(t_summary - t_ready, 1),
            "log_counts_ready_early": t_counts,
            "log_counts_after_summary_ms": (
                round(t_counts - t_summary, 1) if t_counts is not None else None),
            "counts_ready_within_2_6s_of_summary": counts_early_ready,
        },
        "early": state_early,
        "after_wait": state_after_wait,
        "client": client_probe(page),
        "server": api_snapshot(api),
        "screenshots": {},
    }
    # capture partial summary across widths while full details remain delayed
    for w, h in WIDTHS:
        page.set_viewport_size({"width": w, "height": h})
        page.wait_for_timeout(160)
        results["summary_partial"]["screenshots"][f"{w}"] = shots_dir_capture(
            page, out, f"partial_summary_{w}.jpg", ".nc-home-summary")
        results["summary_partial"][f"state_{w}"] = summary_metrics(page)
    ctx.close()


def run_summary_error(browser, base, api, out, results):
    reset(api)
    fault(api, summary_http=503)
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    boot(page, base)
    t_err = wait_for(page, """() => {
      const el = document.querySelector('[data-status-error]');
      return !!el && !!el.innerText.trim();
    }""", timeout=10000)
    page.wait_for_timeout(200)
    err = page.evaluate("""() => {
      const el = document.querySelector('[data-status-error]');
      const retry = document.querySelector('[data-status-error-retry]');
      const vm = window.__adminbotVm || {};
      return {
        text: el ? el.innerText.trim().replace(/\\s+/g, ' ') : null,
        retryVisible: !!(retry && retry.offsetWidth && retry.offsetHeight),
        summaryState: vm.statusSummaryState || null,
        statusError: vm.statusError || null,
        toasts: [...document.querySelectorAll('.toast')].filter(x => x.offsetWidth)
          .map(x => (x.textContent || '').trim()),
      };
    }""")
    shot = shots_dir_capture(page, out, "summary_error_390.jpg", ".nc-home-summary")
    fault(api, summary_http=0)
    try:
        page.locator("[data-status-error-retry]").first.click(timeout=2500)
        t_ok = wait_for(page, """() => {
          const k = document.querySelector('.nc-kpis');
          return !!k && k.offsetHeight > 0;
        }""", timeout=20000)
    except Exception as exc:
        t_ok = None
        err["retry_error"] = str(exc)
    page.wait_for_timeout(250)
    results["summary_error"] = {
        "timings_ms": {"error_ready": t_err, "retry_ready": t_ok},
        "error": err, "screenshot": shot,
        "after_retry": summary_metrics(page),
        "client": client_probe(page),
    }
    ctx.close()


def run_log_counts_error(browser, base, api, out, results):
    reset(api)
    fault(api, logs_http=503)
    ctx = browser.new_context(viewport={"width": 1024, "height": 768})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    boot(page, base)
    wait_for(page, "() => !!document.querySelector('.nc-kpis')")
    page.wait_for_timeout(700)
    before = summary_metrics(page)
    has_retry = page.locator("[data-log-counts-retry]").count() > 0
    shot = shots_dir_capture(page, out, "log_counts_error_1024.jpg", ".nc-home-summary")
    fault(api, logs_http=0)
    retry_ok = None
    if has_retry:
        try:
            page.locator("[data-log-counts-retry]").first.click(timeout=2000)
            retry_ok = log_counts_ready(page, timeout=6000)
        except Exception as exc:
            before["retry_error"] = str(exc)
    page.wait_for_timeout(250)
    results["log_counts_error"] = {
        "before": before, "has_local_retry": has_retry,
        "screenshot": shot, "after_retry": summary_metrics(page),
        "retry_ready": retry_ok,
        "client": client_probe(page),
    }
    ctx.close()


def run_map_error(browser, base, api, out, results, code=503, widths=True):
    reset(api)
    fault(api, cog_http=code)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    boot(page, base)
    t_err = map_error_ready(page, timeout=25000)
    page.wait_for_timeout(250)
    m = map_metrics(page)
    s = summary_metrics(page)
    cp = client_probe(page)
    srv = api_snapshot(api)
    key = f"error_{code}"
    results[key] = {
        "timings_ms": {"map_error_ready": t_err},
        "map": m, "summary": s, "client": cp, "server": srv,
        "screenshots": {},
    }
    if widths:
        for w, h in WIDTHS:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(170)
            results[key]["screenshots"][f"{w}"] = shots_dir_capture(
                page, out, f"error{code}_map_{w}.jpg", "[data-cog-map]")
            results[key][f"map_{w}"] = map_metrics(page)
    # retry exactly one current request after clearing fault
    fault(api, cog_http=0)
    before = len(api_snapshot(api)["map_requests"])
    try:
        page.locator("[data-cog-map] [data-cog-load-retry]").first.click(timeout=3000)
        page.locator("[data-cog-map] [data-cog-load-retry]").first.click(timeout=1000)
    except Exception:
        pass
    try:
        t_ok = wait_for(page, """() => {
          const sc = document.querySelector('[data-cog-map]');
          return sc && sc.getAttribute('data-cog-state') === 'ready'
            && !!sc.querySelector('.cognition-graph canvas');
        }""", timeout=25000)
        results[key]["retry_ready"] = t_ok
    except Exception as exc:
        results[key]["retry_error"] = str(exc)
    page.wait_for_timeout(350)
    results[key]["retry"] = {
        "map_requests_before_click": before,
        "map_requests_after": len(api_snapshot(api)["map_requests"]),
        "map": map_metrics(page), "summary": summary_metrics(page),
        "client": client_probe(page),
    }
    ctx.close()


def run_timeout(browser, base, api, out, results, width=1440, height=900):
    reset(api)
    fault(api, cog_delay_ms=8300)
    ctx = browser.new_context(viewport={"width": width, "height": height})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    boot(page, base)
    t_err = map_error_ready(page, timeout=60000)
    page.wait_for_timeout(250)
    key = f"timeout_{width}"
    results[key] = {
        "timings_ms": {"map_error_ready": t_err},
        "map": map_metrics(page), "summary": summary_metrics(page),
        "client": client_probe(page), "server": api_snapshot(api),
    }
    results[key]["screenshot"] = shots_dir_capture(
        page, out, f"timeout{width}_map.jpg", "[data-cog-map]")
    ctx.close()


def run_offline(browser, base, api, out, results):
    reset(api)
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    page.route("**/api/memory/cognitive-map*", lambda route: route.abort())
    boot(page, base)
    t_err = map_error_ready(page, timeout=25000)
    page.wait_for_timeout(200)
    results["offline"] = {
        "timings_ms": {"map_error_ready": t_err},
        "map": map_metrics(page), "summary": summary_metrics(page),
        "client": client_probe(page),
    }
    results["offline"]["screenshot"] = shots_dir_capture(
        page, out, "offline390_map.jpg", "[data-cog-map]")
    # recover network and press retry once; exactly one new request
    page.unroute("**/api/memory/cognitive-map*")
    try:
        page.locator("[data-cog-map] [data-cog-load-retry]").first.click(timeout=3000)
    except Exception:
        pass
    try:
        wait_for(page, """() => {
          const sc = document.querySelector('[data-cog-map]');
          return sc && sc.getAttribute('data-cog-state') === 'ready'
            && !!sc.querySelector('.cognition-graph canvas');
        }""", timeout=25000)
    except Exception as exc:
        results["offline"]["retry_error"] = str(exc)
    page.wait_for_timeout(300)
    results["offline"]["recovered"] = {
        "map": map_metrics(page), "client": client_probe(page),
    }
    ctx.close()


def run_leave_error(browser, base, api, out, results):
    reset(api)
    fault(api, cog_http=503, cog_delay_ms=3000)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    boot(page, base)
    # wait map fetch starts, then leave to another section before response
    try:
        wait_for(page, """() => (window.__probe.api || []).some(
          x => x.url.indexOf('/api/memory/cognitive-map') >= 0)""", timeout=8000)
    except Exception:
        pass
    page.evaluate("() => { location.hash = '#/modules'; }")
    page.wait_for_timeout(3600)
    results["leave_error"] = {
        "map": map_metrics(page),
        "summary": summary_metrics(page),
        "client": client_probe(page),
        "activeSection": page.evaluate("() => (window.__adminbotVm || {}).activeTab || null"),
        "toastVisible": page.locator(".toast").count(),
    }
    results["leave_error"]["screenshot"] = shots_dir_capture(
        page, out, "leave_modules_no_toast.jpg", None)
    ctx.close()


def run_rapid_retry_and_cycles(browser, base, api, out, results):
    reset(api)
    fault(api, cog_http=503)
    ctx = browser.new_context(viewport={"width": 1024, "height": 768})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    # listener tracking on page
    page.on("pageerror", lambda e: results.setdefault("pageerrors", []).append(str(e)))
    boot(page, base)
    map_error_ready(page, timeout=15000)
    fault(api, cog_http=0)
    before = len(api_snapshot(api)["map_requests"])
    retry = page.locator("[data-cog-map] [data-cog-load-retry]").first
    try:
        retry.click()
        retry.click(timeout=500)
        retry.click(timeout=500)
    except Exception:
        pass
    try:
        map_success_ready(page, timeout=25000)
    except Exception as exc:
        results["rapid_retry_error"] = str(exc)
    page.wait_for_timeout(300)
    after = len(api_snapshot(api)["map_requests"])
    results["rapid_retry"] = {
        "map_requests_delta": after - before,
        "map": map_metrics(page),
        "client": client_probe(page),
    }
    # 20 route cycles status <-> modules and settle
    for i in range(20):
        page.evaluate("() => { location.hash = '#/modules'; }")
        page.wait_for_timeout(18)
        page.evaluate("() => { location.hash = '#/'; }")
        page.wait_for_timeout(18)
    page.wait_for_timeout(600)
    map_success_ready(page, timeout=20000)
    page.wait_for_timeout(200)
    results["cycles20"] = {
        "map": map_metrics(page), "summary": summary_metrics(page),
        "client": client_probe(page),
        "server": api_snapshot(api),
    }
    ctx.close()


def run_chat_scope(browser, base, api, out, results):
    reset(api)
    ctx = browser.new_context(viewport={"width": 768, "height": 1024})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    boot(page, base)
    map_success_ready(page, timeout=15000)
    initial = map_metrics(page)
    # switch to first chat via vm.activeChatId (same public selector path
    # would trigger the existing watcher); use UI scope if available else vm.
    try:
        page.evaluate("""() => {
          const vm = window.__adminbotVm;
          if (vm) vm.activeChatId = -1001;
        }""")
        page.wait_for_timeout(300)
        t_chat = wait_for(page, """() => {
          const vm = window.__adminbotVm;
          return vm && vm.activeChatId === -1001
            && vm.cognitionGraphData
            && vm.cognitionGraphData.scope
            && vm.cognitionGraphData.scope.mode === 'chat'
            && vm._cogGraphBusy === false;
        }""", timeout=25000)
        page.wait_for_timeout(250)
        chat_state = map_metrics(page)
        # rapid switch to chat2 then back to global
        page.evaluate("""() => {
          const vm = window.__adminbotVm;
          if (vm) { vm.activeChatId = -1002; }
        }""")
        page.wait_for_timeout(20)
        page.evaluate("""() => {
          const vm = window.__adminbotVm;
          if (vm) { vm.activeChatId = null; }
        }""")
        page.wait_for_timeout(500)
        results["chat_scope"] = {
            "initial": initial,
            "chat": {"timings_ms": {"chat_ready": t_chat}, "map": chat_state},
            "client": client_probe(page),
            "server": api_snapshot(api),
        }
    except Exception as exc:
        results["chat_scope"] = {"error": str(exc), "initial": initial,
                                 "client": client_probe(page)}
    ctx.close()


def run_filters_legacy(browser, base, api, out, results):
    reset(api)
    fault(api, cog_search_enabled=False)
    ctx = browser.new_context(viewport={"width": 1024, "height": 768})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    boot(page, base)
    map_success_ready(page, timeout=25000)
    info = {}
    try:
        info["legacySearch"] = page.locator("[data-cog-legacy-search]").count() > 0
        selects = page.locator("[data-cog-legacy-search] select")
        info["filterSelects"] = selects.count()
        if selects.count():
            selects.first.select_option(index=1)
            page.wait_for_timeout(350)
            info["afterFilter"] = {"map": map_metrics(page),
                                   "text": page.locator("[data-cog-map]").inner_text()[:600]}
            info["viewercounters"] = page.locator("[data-cog-view-counters]").count() > 0
        page.locator("[data-cog-map] .graph-search__input").fill("к")
        page.locator("[data-cog-map] .graph-search button", has_text="Найти").click()
        page.wait_for_timeout(300)
        info["searchStatus"] = (page.locator("[data-cog-map] .graph-search span.text-xs")
                                .last.inner_text())
    except Exception as exc:
        info["error"] = str(exc)
    results["filters_legacy"] = info
    ctx.close()


def run_slow_status_cold(browser, base, api, out, results):
    """Production-like cold Status: full /api/status delayed 20s AND vis asset
    server-side delayed 15s only if requested after full status started. The
    early preload must finish vis before that window so map core is ready <=8s.
    """
    reset(api)
    fault(api, status_delay_ms=20000, vis_delay_after_status_ms=15000)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    page.on("pageerror", lambda e: results.setdefault("pageerrors", []).append(str(e)))
    t0 = time.perf_counter()
    t_ready = boot(page, base)
    map_ready = None
    map_timeout = None
    t_map = None
    try:
        t_map = map_success_ready(page, timeout=9000)
    except Exception as exc:
        map_timeout = repr(exc)
    page.wait_for_timeout(200)
    state = map_metrics(page)
    cp = client_probe(page)
    srv = api_snapshot(api)
    shot = shots_dir_capture(page, out, "slow_status_cold_1440.jpg", "[data-cog-map]")
    within_budget = bool(t_map is not None and t_map <= 8000)
    results["slow_status_cold"] = {
        "timings_ms": {
            "app_ready": t_ready,
            "map_ready": t_map,
            "wall_total_ms": round((time.perf_counter() - t0) * 1000, 1),
        },
        "within_8000ms": within_budget,
        "map_timeout": map_timeout,
        "map": state,
        "client": cp,
        "server": srv,
        "screenshot": shot,
        "ok": within_budget,
    }
    ctx.close()


def run_vis_failure(browser, base, api, out, results):
    reset(api)
    fault(api, vis_http=500)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(INIT_HOOK)
    page = ctx.new_page()
    boot(page, base)
    wait_for(page, """() => {
      const vm = window.__adminbotVm;
      return !!(vm && vm.cognitionMapVisMissing === true);
    }""", timeout=20000)
    page.wait_for_timeout(200)
    state = map_metrics(page)
    results["vis_failure"] = {
        "map": state,
        "client": client_probe(page),
        "server": api_snapshot(api),
        "honest_no_canvas": bool(
            state.get("visCanvases") == 0
            and state.get("state") in ("renderer_failed", "not_loaded", "error")
            and bool(state.get("scopeText"))),
        "screenshot": shots_dir_capture(page, out, "vis_failure_1440.jpg",
                                        "[data-cog-map]"),
    }
    results["vis_failure"]["ok"] = bool(
        results["vis_failure"]["honest_no_canvas"])
    ctx.close()


def main():
    global WIDTHS
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=9487)
    ap.add_argument("--payload-dir", default="/tmp/opencode/probe_payloads")
    ap.add_argument("--scenarios", default="all")
    ap.add_argument("--merge", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    (out / "shots").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["R0405_COG_PAYLOAD_DIR"] = args.payload_dir
    srv = subprocess.Popen(
        [sys.executable, str(HERE / "fixture_server.py"), "--port", str(args.port),
         "--root", args.root],
        stdout=open(f"/tmp/opencode/fixture_{args.label}.log", "w"),
        stderr=subprocess.STDOUT, env=env)
    time.sleep(1.0)
    base = f"http://127.0.0.1:{args.port}/web/"
    api = f"http://127.0.0.1:{args.port}"
    results = {"label": args.label, "root": args.root,
               "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "scenario_runs": {}}
    if args.merge and (out / "report.json").exists():
        try:
            prev = json.loads((out / "report.json").read_text(encoding="utf-8"))
            results = prev
            results.setdefault("scenario_runs", {})
            results["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        except Exception:
            pass
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium", args=ARGS)
            results["browser"] = browser.version
            scenarios = {
                "success": lambda: run_success(browser, base, api, out, results),
                "partial": lambda: run_summary_partial(browser, base, api, out, results),
                "summary_error": lambda: run_summary_error(browser, base, api, out, results),
                "log_counts_error": lambda: run_log_counts_error(browser, base, api, out, results),
                "error": lambda: run_map_error(browser, base, api, out, results, 503),
                "error500": lambda: run_map_error(browser, base, api, out, results, 500, widths=False),
                "timeout": lambda: run_timeout(browser, base, api, out, results, 1440, 900),
                "timeout_mobile": lambda: run_timeout(browser, base, api, out, results, 390, 844),
                "offline": lambda: run_offline(browser, base, api, out, results),
                "leave": lambda: run_leave_error(browser, base, api, out, results),
                "retry_cycles": lambda: run_rapid_retry_and_cycles(browser, base, api, out, results),
                "chat": lambda: run_chat_scope(browser, base, api, out, results),
                "filters": lambda: run_filters_legacy(browser, base, api, out, results),
                "slow_status": lambda: run_slow_status_cold(browser, base, api, out, results),
                "vis_failure": lambda: run_vis_failure(browser, base, api, out, results),
            }
            want = list(scenarios) if args.scenarios == "all" else args.scenarios.split(",")
            for name in want:
                started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                results.pop(f"{name}_exception", None)
                try:
                    scenarios[name]()
                    results["scenario_runs"][name] = {"at": started, "state": "ok"}
                except Exception as exc:
                    results[f"{name}_exception"] = repr(exc)
                    results["scenario_runs"][name] = {"at": started,
                                                       "state": "exception"}
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
    (out / "report.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"label": args.label, "out": str(out),
                      "keys": list(results.keys())}, ensure_ascii=False))


if __name__ == "__main__":
    main()
