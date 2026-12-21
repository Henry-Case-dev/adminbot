#!/usr/bin/env python3
"""R05-PERF rendered startup/status probe (loopback fixture, real web/ files).

Same dataset/network/profile for before and after. Emulated Chromium (headless),
not native Telegram. No production/Telegram/secrets/chat content.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import socket
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
SCRIPTS = HERE.parent
EVIDENCE = HERE.parents[1]
ROOT_DEFAULT = HERE.parents[5]
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage",
        "--disable-background-networking", "--disable-component-update"]

INIT_SCRIPT = r"""(() => {
  const P = window.__r05 = {
    marks: {}, api: [], longtasks: [], errors: [], ghostFrames: 0,
    firstGhostMutation: null, firstGhostExists: null, appReady: null,
    vueReady: null, summaryUsable: null, summaryDomState: null,
    effectsFirstFrame: null, brainPoster: null, brainAtlas: null,
    navStart: performance.now(),
  };
  function mark(name, extra) {
    if (P.marks[name] == null) P.marks[name] = performance.now();
    if (extra) P.marks[name + 'Detail'] = extra;
  }
  P.mark = mark;
  try {
    sessionStorage.setItem('adminbot.initData',
      'auth_date=' + Math.floor(Date.now()/1000) +
      '&query_id=AAHr05perf&user=' + encodeURIComponent(JSON.stringify(
        {id: 5885953495, first_name: 'Preview', username: 'preview_admin'})) +
      '&hash=review');
  } catch (e) {}
  try {
    new PerformanceObserver(function (list) {
      list.getEntries().forEach(function (e) {
        P.longtasks.push({start: e.startTime, duration: e.duration, name: e.name});
      });
    }).observe({entryTypes: ['longtask']});
  } catch (e) {}
  try {
    window.addEventListener('error', function (ev) {
      P.errors.push({ts: performance.now(), message: String(ev.message || ev.type || 'error')});
    }, true);
    window.addEventListener('unhandledrejection', function (ev) {
      P.errors.push({ts: performance.now(), message: 'rejection: ' + String(ev.reason)});
    });
  } catch (e) {}
  const origFetch = window.fetch && window.fetch.bind(window);
  if (origFetch) {
    window.fetch = function (input, init) {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      const path = url.split('?')[0];
      const rec = {path: path, url: url, method: (init && init.method) || 'GET',
                   start: performance.now(), end: null, status: null, ok: null,
                   aborted: false, error: null};
      P.api.push(rec);
      if (path === '/api/status/summary') mark('summaryStart', rec.start);
      if (path === '/api/status') mark('fullStart', rec.start);
      if (path === '/api/me') mark('authStart', rec.start);
      if (init && init.signal) {
        try {
          if (init.signal.aborted) rec.aborted = true;
          init.signal.addEventListener('abort', function () { rec.aborted = true; }, {once: true});
        } catch (e) {}
      }
      return origFetch(input, init).then(function (r) {
        rec.end = performance.now();
        rec.status = r.status;
        rec.ok = r.ok;
        if (path === '/api/status/summary') mark('summaryResponse', rec.end);
        if (path === '/api/status') mark('fullResponse', rec.end);
        if (path === '/api/me') mark('authResponse', rec.end);
        return r;
      }).catch(function (e) {
        rec.end = performance.now();
        rec.ok = false;
        rec.error = String(e && (e.name || e.message) || e);
        if (path === '/api/status/summary') mark('summaryResponseError', rec.end);
        if (path === '/api/status') mark('fullResponseError', rec.end);
        throw e;
      });
    };
  }
  function watchGhost() {
    if (P._ghostObserved) return;
    const el = document.querySelector('[data-boot-ghost]');
    if (!el) return;
    P._ghostObserved = true;
    P.firstGhostExists = performance.now();
    mark('ghostElement', P.firstGhostExists);
    try {
      new MutationObserver(function () {
        P.ghostFrames++;
        if (P.firstGhostMutation == null) {
          P.firstGhostMutation = performance.now();
          mark('ghostFirstFrame', P.firstGhostMutation);
        }
      }).observe(el, {childList: true, characterData: true, subtree: true});
    } catch (e) {}
  }
  function watchApp() {
    try {
      if (!P.vueReady && document.body && document.body.classList.contains('app-ready')) {
        P.vueReady = performance.now();
        mark('appReady', P.vueReady);
      }
      const app = document.getElementById('app');
      if (!P.vueReady && app && app.getAttribute('data-vue-ready') === '1') {
        P.vueReady = performance.now();
        mark('vueReady', P.vueReady);
      }
      if (!P._summaryStateObserved) {
        const sum = document.querySelector('[data-summary-state]');
        if (sum) {
          const state = sum.getAttribute('data-summary-state');
          const kpi = sum.querySelector('.nc-kpi__value');
          const ver = kpi ? String(kpi.textContent || '').trim() : '';
          if (state && state !== 'loading' && ver && ver !== '—') {
            P._summaryStateObserved = true;
            P.summaryDomState = state;
            P.summaryUsable = performance.now();
            mark('summaryUsable', P.summaryUsable);
          } else if (state && state !== P._lastSummaryState) {
            P._lastSummaryState = state;
            mark('summaryState:' + state, performance.now());
          }
        }
      }
      if (!P.effectsFirstFrame && window.NeuralScene && typeof window.NeuralScene.stats === 'function') {
        const st = window.NeuralScene.stats();
        if (st) {
          if (!P.effectsInit) {
            P.effectsInit = performance.now();
            mark('effectsInit', P.effectsInit);
          }
          if (st.frames > 0 && !P.effectsFirstFrame) {
            P.effectsFirstFrame = performance.now();
            mark('effectsFirstFrame', P.effectsFirstFrame);
          }
          if (st.brainTiming) {
            if (!P.brainPoster && st.brainTiming.posterLoadedAt) {
              P.brainPoster = st.brainTiming.posterLoadedAt;
              mark('brainPoster', P.brainPoster);
            }
            if (!P.brainAtlas && st.brainTiming.atlasLoadedAt) {
              P.brainAtlas = st.brainTiming.atlasLoadedAt;
              mark('brainAtlas', P.brainAtlas);
            }
          }
        }
      }
      if (!P._ghostObserved) watchGhost();
      if (!P._paintRead && performance.getEntriesByType) {
        const paints = performance.getEntriesByType('paint');
        if (paints.length) {
          P._paintRead = true;
          paints.forEach(function (e) { P.marks[e.name] = e.startTime; });
        }
      }
    } catch (e) {}
    requestAnimationFrame(watchApp);
  }
  requestAnimationFrame(watchApp);
})();"""



def web_fingerprint(root):
    """Stable sha256 of the served web files for before/after identity."""
    root = pathlib.Path(root)
    files = [
        "web/app.js", "web/index.html", "web/static/boot-ghost.js",
        "web/static/telegram-init.js", "web/static/app.css",
        "web/static/neural/neural.css", "web/static/neural/neural-scene.js",
        "web/static/vendor/tailwind.css",
    ]
    out = {}
    for rel in files:
        p = root / rel
        try:
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        except Exception:
            out[rel] = None
    return out


def host_state():
    try:
        la = [round(x, 2) for x in os.getloadavg()]
    except Exception:
        la = None
    return {"loadavg": la, "cpu_count": os.cpu_count()}

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait_port(url, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return True
        except Exception:
            time.sleep(0.1)
    return False


def post_json(url, body=None, timeout=10):
    req = urllib.request.Request(url, data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def pct(values, p):
    if not values:
        return None
    v = sorted(values)
    idx = min(len(v) - 1, max(0, int(round((p / 100.0) * (len(v) - 1)))))
    return round(v[idx], 2)


def summarize(runs):
    keys = ['navToHtmlFirstByte', 'navToFirstPaint', 'navToGhostFirstFrame',
            'navToAppReady', 'navToAuth', 'navToSummaryResponse',
            'navToSummaryUsable', 'navToFullResponse', 'navToEffectsInit',
            'navToEffectsFirstFrame', 'navToBrainPoster', 'navToBrainAtlas',
            'summaryToFullMs', 'gotoExternalMs']
    out = {}
    for k in keys:
        vals = [r.get('marks', {}).get(k) for r in runs if r.get('marks', {}).get(k) is not None]
        # gotoExternalMs stored top-level
        if k == 'gotoExternalMs':
            vals = [r.get(k) for r in runs if r.get(k) is not None]
        if vals:
            out[k] = {"n": len(vals), "p50": pct(vals, 50), "p90": pct(vals, 90),
                      "worst": round(max(vals), 2), "min": round(min(vals), 2)}
    outs = [r.get('summaryState') for r in runs if r.get('summaryState')]
    if outs:
        from collections import Counter
        out['summaryState'] = dict(Counter(outs))
    out['apiCounts'] = {}
    for r in runs:
        for rec in r.get('api', []):
            p = rec.get('path')
            out['apiCounts'][p] = out['apiCounts'].get(p, 0) + 1
    return out


def collect_runtime(page):
    return page.evaluate(r"""() => {
      const P = window.__r05 || {marks: {}};
      const nav = performance.getEntriesByType('navigation')[0] || {};
      const paints = {};
      performance.getEntriesByType('paint').forEach(e => { paints[e.name] = e.startTime; });
      const res = performance.getEntriesByType('resource').map(e => ({
        name: e.name.replace(location.origin, ''),
        initiatorType: e.initiatorType,
        start: Math.round((e.startTime || 0) * 100) / 100,
        responseStart: Math.round((e.responseStart || 0) * 100) / 100,
        duration: Math.round((e.duration || 0) * 100) / 100,
        transferSize: e.transferSize || 0,
        encodedBodySize: e.encodedBodySize || 0,
        decodedBodySize: e.decodedBodySize || 0,
        cache: e.transferSize === 0 && e.decodedBodySize > 0 ? 'cache' : 'network',
      }));
      const timing = {
        navigationStart: 0,
        requestStart: nav.requestStart,
        responseStart: nav.responseStart,
        responseEnd: nav.responseEnd,
        domInteractive: nav.domInteractive,
        domContentLoaded: nav.domContentLoadedEventEnd,
        load: nav.loadEventEnd,
        duration: nav.duration,
        transferSize: nav.transferSize,
        encodedBodySize: nav.encodedBodySize,
        decodedBodySize: nav.decodedBodySize,
      };
      const lt = P.longtasks || [];
      const ltTotal = lt.reduce((a, e) => a + e.duration, 0);
      const scene = window.NeuralScene && window.NeuralScene.stats
        ? window.NeuralScene.stats() : null;
      const vm = window.__adminbotVm || null;
      const sum = document.querySelector('[data-summary-state]');
      return {
        href: location.href,
        title: document.title,
        appReady: !!(document.body && document.body.classList.contains('app-ready')),
        ghostStopped: !!(window.BootGhost && window.BootGhost.isStopped && window.BootGhost.isStopped()),
        ghostFrames: P.ghostFrames || 0,
        summaryDomState: sum ? sum.getAttribute('data-summary-state') : null,
        summaryText: sum ? (sum.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 700) : '',
        summaryVersion: (() => { const el = document.querySelector('.nc-kpi__value'); return el ? el.textContent.trim() : null; })(),
        marks: P.marks || {},
        api: P.api || [],
        longtasks: lt,
        longtaskCount: lt.length,
        longtaskTotalMs: Math.round(ltTotal * 100) / 100,
        longtaskMaxMs: lt.length ? Math.round(Math.max(...lt.map(e => e.duration)) * 100) / 100 : 0,
        paints: paints,
        navigation: timing,
        resources: res,
        errors: P.errors || [],
        effects: scene,
        vmStatus: vm ? {
          statusLoading: vm.statusLoading,
          statusRefreshing: vm.statusRefreshing,
          statusPartial: vm.statusPartial,
          statusDetailBusy: vm.statusDetailBusy,
          statusDetailError: vm.statusDetailError,
          statusError: vm.statusError,
          statusSummaryAt: vm.statusSummaryAt,
          statusFullAt: vm.statusFullAt,
        } : null,
        pathAndHash: location.pathname + location.hash,
      };
    }""")


def resolve_marks(doc):
    m = dict(doc.get('marks') or {})
    nav = doc.get('navigation') or {}
    paints = doc.get('paints') or {}
    out = {}
    if nav.get('responseStart') is not None:
        out['navToHtmlFirstByte'] = nav['responseStart']
    if paints.get('first-contentful-paint') is not None:
        out['navToFirstPaint'] = paints['first-contentful-paint']
    elif paints.get('first-paint') is not None:
        out['navToFirstPaint'] = paints['first-paint']
    if m.get('ghostFirstFrame') is not None:
        out['navToGhostFirstFrame'] = m['ghostFirstFrame']
    for key, mark in [('navToAppReady', 'appReady'), ('navToAuth', 'authResponse'),
                      ('navToSummaryResponse', 'summaryResponse'),
                      ('navToSummaryUsable', 'summaryUsable'),
                      ('navToFullResponse', 'fullResponse'),
                      ('navToEffectsInit', 'effectsInit'),
                      ('navToEffectsFirstFrame', 'effectsFirstFrame'),
                      ('navToBrainPoster', 'brainPoster'),
                      ('navToBrainAtlas', 'brainAtlas')]:
        if m.get(mark) is not None:
            out[key] = m[mark]
    if m.get('fullResponse') is not None and m.get('summaryUsable') is not None:
        out['summaryToFullMs'] = m['fullResponse'] - m['summaryUsable']
    return {k: round(v, 2) for k, v in out.items()}


def make_context(browser, viewport, dpr, throttle, cache_disabled):
    ctx = browser.new_context(viewport=viewport, device_scale_factor=dpr,
                              is_mobile=(viewport['width'] <= 500),
                              has_touch=(viewport['width'] <= 500),
                              locale='ru-RU', timezone_id='Europe/Moscow')
    ctx.add_init_script(INIT_SCRIPT)
    ctx.add_cookies([{"name": "fixture_role", "value": "global", "url": "http://127.0.0.1"}])
    page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.setCacheDisabled", {"cacheDisabled": cache_disabled})
    if throttle:
        cdp.send("Network.emulateNetworkConditions", {
            "offline": False, "latency": 100,
            "downloadThroughput": int(10 * 1024 * 1024 / 8),
            "uploadThroughput": int(5 * 1024 * 1024 / 8),
            "connectionType": "cellular3g",
        })
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
    return ctx, page, cdp


def run_once(browser, base, viewport, dpr, throttle, cache_disabled,
             path='#/status', wait_full=True, wait_idle_ms=2500, max_wait=25000):
    ctx, page, cdp = make_context(browser, viewport, dpr, throttle, cache_disabled)
    external = {"gotoExternalMs": None, "responseFirstByteMs": None}
    t0 = time.perf_counter()
    try:
        resp = page.goto(base + "?fixture_role=global" + path, wait_until="commit", timeout=max_wait)
        external["gotoExternalMs"] = round((time.perf_counter() - t0) * 1000, 2)
        if resp:
            try:
                external["responseStatus"] = resp.status
            except Exception:
                pass
        # wait for load or timeout, then for runtime conditions
        try:
            page.wait_for_load_state("load", timeout=max_wait)
        except Exception:
            external["loadTimeout"] = True
        deadline = time.time() + max_wait / 1000.0
        while time.time() < deadline:
            st = page.evaluate("""() => {
              const P = window.__r05 || {};
              const s = document.querySelector('[data-summary-state]');
              const sum = s ? s.getAttribute('data-summary-state') : null;
              const fullDone = P.marks && (P.marks.fullResponse != null || P.marks.fullResponseError != null);
              const sumDone = P.marks && (P.marks.summaryResponse != null || P.marks.summaryResponseError != null);
              return {sum: sum, fullDone: !!fullDone, sumDone: !!sumDone,
                      appReady: !!(document.body && document.body.classList.contains('app-ready')),
                      usable: P.summaryUsable != null};
            }""")
            if st['appReady'] and st['sumDone']:
                if not wait_full or st['fullDone']:
                    if st['usable'] or (st['sum'] and st['sum'] != 'loading'):
                        break
            time.sleep(0.1)
        # small settle to capture effects/brain/atlas and pending UI updates
        page.wait_for_timeout(wait_idle_ms)
        doc = collect_runtime(page)
        doc["rawMarks"] = doc.get("marks") or {}
        doc["marks"] = resolve_marks(doc)
        doc["external"] = external
        doc["summaryState"] = doc.get("summaryDomState") or (
            (page.evaluate("() => document.querySelector('[data-summary-state]') ? document.querySelector('[data-summary-state]').getAttribute('data-summary-state') : null")))
        doc["longtaskTotalMs"] = doc.get("longtaskTotalMs")
        doc["viewport"] = viewport
        doc["dpr"] = dpr
        doc["throttle"] = "rtt100ms/10Mbps" if throttle else "local"
        doc["cache"] = "disabled" if cache_disabled else "enabled"
        return ctx, page, doc
    except Exception as e:
        doc = {"error": str(e), "viewport": viewport, "dpr": dpr,
               "throttle": bool(throttle), "cache": "disabled" if cache_disabled else "enabled",
               "external": external}
        return ctx, page, doc


def run_normal_series(browser, base, viewport, dpr, throttle, counts, shots_dir, label):
    cold = []
    warm = []
    # cold: fresh context each run (no HTTP cache)
    for i in range(counts['cold']):
        _t = time.time()
        print(f"[{label}] cold {i+1}/{counts['cold']} start", flush=True)
        ctx, page, doc = run_once(browser, base, viewport, dpr, throttle, True, wait_idle_ms=1200)
        if i == counts['cold'] - 1 or i == 0:
            try:
                page.screenshot(path=str(shots_dir / f"{label}_cold_{i}_final.jpg"), type="jpeg", quality=75)
            except Exception:
                pass
        doc['run'] = i; doc['series'] = 'cold'
        cold.append(doc)
        ctx.close()
        print(f"[{label}] cold {i+1} done in {time.time()-_t:.1f}s marks={doc.get('marks')}", flush=True)
    # warm: one context primed once; warmup page closed; each measured page
    # gets the context's single init script and is closed after the run.
    if counts['warm']:
        wctx, wpage, wcdp = make_context(browser, viewport, dpr, throttle, False)
        try:
            wpage.goto(base + "?fixture_role=global#/status", wait_until="load", timeout=45000)
            wpage.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=45000)
            wpage.wait_for_timeout(1200)
        except Exception:
            pass
        try:
            wpage.close()
        except Exception:
            pass
        for i in range(counts['warm']):
            _t = time.time()
            print(f"[{label}] warm {i+1}/{counts['warm']} start", flush=True)
            p2 = wctx.new_page()
            cdp2 = wctx.new_cdp_session(p2)
            cdp2.send("Network.enable")
            cdp2.send("Network.setCacheDisabled", {"cacheDisabled": False})
            if throttle:
                cdp2.send("Network.emulateNetworkConditions", {
                    "offline": False, "latency": 100,
                    "downloadThroughput": int(10 * 1024 * 1024 / 8),
                    "uploadThroughput": int(5 * 1024 * 1024 / 8),
                    "connectionType": "cellular3g"})
            t0 = time.perf_counter()
            rec = {"run": i, "series": "warm", "viewport": viewport, "dpr": dpr,
                   "throttle": "rtt100ms/10Mbps" if throttle else "local", "cache": "enabled"}
            try:
                p2.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=25000)
                rec["gotoExternalMs"] = round((time.perf_counter() - t0) * 1000, 2)
                try:
                    p2.wait_for_load_state("load", timeout=25000)
                except Exception:
                    rec["loadTimeout"] = True
                deadline = time.time() + 25
                while time.time() < deadline:
                    st = p2.evaluate("""() => {
                      const P = window.__r05 || {};
                      const s = document.querySelector('[data-summary-state]');
                      return {sum: s ? s.getAttribute('data-summary-state') : null,
                              fullDone: !!(P.marks && P.marks.fullResponse != null),
                              sumDone: !!(P.marks && P.marks.summaryResponse != null),
                              appReady: !!(document.body && document.body.classList.contains('app-ready')),
                              usable: P.summaryUsable != null};
                    }""")
                    if st['appReady'] and st['sumDone'] and st['fullDone'] and st['usable']:
                        break
                    time.sleep(0.1)
                p2.wait_for_timeout(1800)
                doc = collect_runtime(p2)
                doc["rawMarks"] = doc.get("marks") or {}
                doc["marks"] = resolve_marks(doc)
                doc["external"] = {"gotoExternalMs": rec.get("gotoExternalMs")}
                doc["summaryState"] = doc.get("summaryDomState")
                doc["viewport"] = viewport; doc["dpr"] = dpr
                doc["throttle"] = rec["throttle"]; doc["cache"] = "enabled"
                rec.update(doc)
                if i == 0 or i == counts['warm'] - 1:
                    try:
                        p2.screenshot(path=str(shots_dir / f"{label}_warm_{i}_final.jpg"), type="jpeg", quality=75)
                    except Exception:
                        pass
            except Exception as e:
                rec["error"] = str(e)
            rec["run"] = i; rec["series"] = "warm"
            warm.append(rec)
            p2.close()
            print(f"[{label}] warm {i+1} done in {time.time()-_t:.1f}s marks={rec.get('marks')} err={rec.get('error')}", flush=True)
        wctx.close()
    return cold, warm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--label", default="before")
    ap.add_argument("--out", default=None)
    ap.add_argument("--shots", default=None)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--cold", type=int, default=10)
    ap.add_argument("--warm", type=int, default=10)
    ap.add_argument("--throttle", type=int, default=1)
    ap.add_argument("--scenarios", type=int, default=0)
    ap.add_argument("--quick", type=int, default=0)
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out) if args.out else (EVIDENCE / "raw" / f"perf_{args.label}.json")
    shots = pathlib.Path(args.shots) if args.shots else (EVIDENCE / "shots")
    shots.mkdir(parents=True, exist_ok=True)
    port = args.port or free_port()
    fixture = SCRIPTS / "fixture_server.py"
    proc = subprocess.Popen([sys.executable, str(fixture), "--root", str(root), "--port", str(port)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}/web/"
    try:
        if not wait_port(base, 15):
            raise SystemExit("fixture did not start")
        result = {
            "label": args.label,
            "root": str(root),
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "browser": "Chromium (Playwright headless, SwiftShader)",
            "os": "Linux container",
            "viewport_primary": {"width": 390, "height": 844},
            "dpr_primary": 2,
            "network": "CDP emulation RTT 100ms, 10Mbps down / 5Mbps up" if args.throttle else "local loopback",
            "quality_mode": "automatic maximum (no user selector)",
            "client": "emulated headless Chromium; not native Telegram",
            "data": "loopback fixture synthetic production-shaped dataset (same before/after)",
            "series": {},
            "scenarios": {},
            "web_hashes": web_fingerprint(root),
            "warm_methodology": "same browser context primed once; warmup page closed before measured runs; each measured page closed after run; single context init script",
            "host_start": host_state(),
        }
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path="/usr/bin/chromium",
                                         args=ARGS)
            try:
                if args.quick:
                    ctx, page, doc = run_once(browser, base, {"width": 390, "height": 844}, 2,
                                              bool(args.throttle), True, wait_idle_ms=1800)
                    result["quick"] = doc
                    try:
                        page.screenshot(path=str(shots / f"{args.label}_quick.jpg"), type="jpeg", quality=80)
                    except Exception:
                        pass
                    ctx.close()
                else:
                    for name, viewport, dpr in [("mobile", {"width": 390, "height": 844}, 2),
                                                ("desktop", {"width": 1440, "height": 900}, 1)]:
                        counts = {"cold": args.cold, "warm": args.warm}
                        cold, warm = run_normal_series(browser, base, viewport, dpr,
                                                       bool(args.throttle), counts, shots, args.label + "_" + name)
                        result["series"][name] = {
                            "viewport": viewport, "dpr": dpr,
                            "cold": cold, "warm": warm,
                            "summary": {"cold": summarize(cold), "warm": summarize(warm)},
                        }
                result["fixture_state"] = None
                result["host_end"] = host_state()
            finally:
                browser.close()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps({k: v.get("summary") for k, v in result.get("series", {}).items()},
                         ensure_ascii=False, indent=2))
        if args.quick:
            print(json.dumps({"marks": result["quick"].get("marks"),
                              "errors": result["quick"].get("errors"),
                              "api": [a.get("path") for a in result["quick"].get("api", [])],
                              "summaryState": result["quick"].get("summaryState")}, ensure_ascii=False, indent=2))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
