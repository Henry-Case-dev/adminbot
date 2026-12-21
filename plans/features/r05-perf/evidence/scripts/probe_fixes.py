#!/usr/bin/env python3
"""R05-PERF blocker-fix verification probe.

Covers:
  B1: leaving Status before delayed summary settles (at 1 s / 2 s) cancels the
      secondary queue/timers and starts no Status loaders/effects/cognition
      timer on Modules; re-entry works; 20 tab cycles stay stable.
  B2: brain host/poster/canvas keep the reserved 320x280 box from pre-summary
      loading through summary and atlas animation at 320/390/768/1280/1440;
      poster and canvas boxes match; no brain-sourced layout shift.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
import urllib.request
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
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


INIT = r"""(() => {
  const P = window.__fix = {api: [], errors: [], shifts: [], intervals: {},
    timers: {}, ghostFrames: 0, summaryUsable: null, sceneStarted: null,
    atlasLoaded: null, leaveMark: null};
  try {
    sessionStorage.setItem('adminbot.initData',
      'auth_date=' + Math.floor(Date.now()/1000) +
      '&query_id=AAHfix&user=' + encodeURIComponent(JSON.stringify(
        {id: 5885953495, first_name: 'Preview', username: 'preview_admin'})) + '&hash=review');
  } catch (e) {}
  try {
    const si = window.setInterval.bind(window), ci = window.clearInterval.bind(window);
    window.setInterval = function (fn, ms) {
      const id = si(fn, ms);
      P.intervals[id] = ms;
      return id;
    };
    window.clearInterval = function (id) {
      delete P.intervals[id];
      return ci(id);
    };
    new PerformanceObserver(function (l) {
      l.getEntries().forEach(function (e) {
        const sources = (e.sources || []).map(function (s) {
          const node = s.node || null;
          let cls = '';
          try {
            if (node) {
              cls = String(node.className || '') + ' ' +
                ((node.closest && node.closest('.nc-brain')) ? 'IN_BRAIN' : '');
            }
          } catch (e2) {}
          return {
            tag: node && node.tagName ? node.tagName : null,
            cls: cls.trim(),
            inBrain: !!(node && node.closest && node.closest('.nc-brain')),
            prev: s.previousRect || null,
            curr: s.currentRect || null
          };
        });
        P.shifts.push({
          t: e.startTime, value: e.value, hadRecentInput: e.hadRecentInput,
          sources: sources
        });
      });
    }).observe({type: 'layout-shift', buffered: true});
    window.addEventListener('error', function (ev) {
      P.errors.push(String(ev.message || ev.type));
    }, true);
    window.addEventListener('unhandledrejection', function (ev) {
      P.errors.push('reject:' + String(ev.reason));
    });
  } catch (e) {}
  const of = window.fetch && window.fetch.bind(window);
  if (of) {
    window.fetch = function (input, init) {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      const path = url.split('?')[0];
      const rec = {
        path: path, url: url, start: performance.now(), end: null,
        status: null, ok: null, aborted: false, error: null
      };
      P.api.push(rec);
      if (init && init.signal) {
        try {
          if (init.signal.aborted) rec.aborted = true;
          init.signal.addEventListener('abort', function () {
            rec.aborted = true;
          }, {once: true});
        } catch (e) {}
      }
      return of(input, init).then(function (r) {
        rec.end = performance.now();
        rec.status = r.status;
        rec.ok = r.ok;
        return r;
      }).catch(function (e) {
        rec.end = performance.now();
        rec.ok = false;
        rec.error = String(e && (e.name || e.message) || e);
        throw e;
      });
    };
  }
  function watch() {
    try {
      const s = document.querySelector('[data-summary-state]');
      const v = s && s.querySelector('.nc-kpi__value');
      if (!P.summaryUsable && s && s.getAttribute('data-summary-state') !== 'loading'
          && v && String(v.textContent || '').trim() !== '—') {
        P.summaryUsable = performance.now();
      }
      if (!P.sceneStarted && window.NeuralScene && window.NeuralScene.stats
          && window.NeuralScene.stats()) {
        P.sceneStarted = performance.now();
      }
      if (!P.atlasLoaded && window.NeuralScene && window.NeuralScene.stats) {
        const st = window.NeuralScene.stats();
        if (st && st.brainTiming && st.brainTiming.atlasLoadedAt) {
          P.atlasLoaded = performance.now();
        }
      }
      const g = document.querySelector('[data-boot-ghost]');
      if (g && !P._ghostObs) {
        P._ghostObs = true;
        new MutationObserver(function () { P.ghostFrames++; })
          .observe(g, {childList: true, subtree: true, characterData: true});
      }
    } catch (e) {}
    requestAnimationFrame(watch);
  }
  requestAnimationFrame(watch);
})();"""


def new_page(browser, base, w=390, h=844, dpr=2, mobile=True):
    ctx = browser.new_context(viewport={"width": w, "height": h},
                              device_scale_factor=dpr,
                              is_mobile=mobile, has_touch=mobile,
                              locale="ru-RU", timezone_id="Europe/Moscow")
    ctx.add_init_script(INIT)
    ctx.add_cookies([{"name": "fixture_role", "value": "global",
                      "url": base.split("/web")[0]}])
    page = ctx.new_page()
    return ctx, page


RECT_JS = r"""() => {
  const q = s => document.querySelector(s);
  const r = e => {
    if (!e) return null;
    const x = e.getBoundingClientRect();
    return {x: Math.round(x.x), y: Math.round(x.y),
            docY: Math.round(x.y + (window.scrollY || 0)),
            w: Math.round(x.width), h: Math.round(x.height),
            wRaw: Math.round(x.width * 100) / 100,
            hRaw: Math.round(x.height * 100) / 100};
  };
  const st = window.NeuralScene && window.NeuralScene.stats
    ? window.NeuralScene.stats() : null;
  const host = q('.nc-brain');
  const poster = q('img.nc-brain__poster');
  const canvas = q('canvas[data-neural-brain]');
  const summary = q('[data-summary-state]');
  const csHost = host ? getComputedStyle(host) : null;
  const csPoster = poster ? getComputedStyle(poster) : null;
  const csCanvas = canvas ? getComputedStyle(canvas) : null;
  return {
    t: Math.round(performance.now() * 10) / 10,
    scrollY: Math.round(window.scrollY || 0),
    summaryState: summary ? summary.getAttribute('data-summary-state') : null,
    host: r(host), poster: r(poster), canvas: r(canvas),
    brainReady: host ? host.getAttribute('data-brain-ready') : null,
    hasScene: !!(window.NeuralScene && st),
    frames: st ? st.frames : 0,
    atlasLoadedAt: st && st.brainTiming ? st.brainTiming.atlasLoadedAt : null,
    posterComplete: !!(poster && poster.complete && poster.naturalWidth > 0),
    posterNatural: poster ? [poster.naturalWidth, poster.naturalHeight] : null,
    canvasAttr: canvas ? {w: canvas.width, h: canvas.height} : null,
    hostPad: csHost ? csHost.padding : null,
    posterPos: csPoster ? csPoster.position : null,
    canvasPos: csCanvas ? csCanvas.position : null,
    posterOpacity: csPoster ? csPoster.opacity : null,
    posterVisibility: csPoster ? csPoster.visibility : null,
    grid: !!q('.status-grid'),
  };
}"""


def capture(page):
    return page.evaluate(RECT_JS)


def size_tuple(stage):
    if not stage:
        return None
    return {k: {"w": stage[k]["w"], "h": stage[k]["h"],
                "wRaw": stage[k]["wRaw"], "hRaw": stage[k]["hRaw"]}
            for k in ("host", "poster", "canvas") if stage.get(k)}



def capture_brain_frames(browser, base, api, shots, label):
    """Save poster-before-animation and animated brain frames per width."""
    widths = [(320, 640, 2, True), (390, 844, 2, True), (768, 1024, 2, True),
              (1280, 900, 1, False), (1440, 900, 1, False)]
    out = {}
    for w, h, dpr, mob in widths:
        post(api + "/__test/reset")
        post(api + "/__test/fault", {"summary_delay_ms": 1800})
        ctx, page = new_page(browser, base, w, h, dpr, mob)
        rec = {"summary": None, "animation": None}
        try:
            page.goto(base + "?fixture_role=global#/status",
                      wait_until="commit", timeout=30000)
            page.wait_for_function(
                "() => document.body && document.body.classList.contains('app-ready')",
                timeout=20000)
            try:
                page.wait_for_function(
                    """() => { const s=document.querySelector('[data-summary-state]');
                      const st=window.NeuralScene && window.NeuralScene.stats
                        ? window.NeuralScene.stats() : null;
                      return s && s.getAttribute('data-summary-state') !== 'loading'
                        && !(st && st.frames > 0); }""",
                    timeout=12000)
            except Exception:
                pass
            try:
                p = shots / f"fix_{label}_brain_{w}_summary.jpg"
                page.locator(".nc-brain").screenshot(path=str(p),
                                                     type="jpeg", quality=75)
                rec["summary"] = str(p.relative_to(EVIDENCE))
            except Exception as e:
                rec["summary_error"] = str(e)[:200]
            try:
                page.wait_for_function(
                    """() => { const st=window.NeuralScene && window.NeuralScene.stats
                        ? window.NeuralScene.stats() : null;
                      return !!(st && st.brainTiming && st.brainTiming.atlasLoadedAt); }""",
                    timeout=15000)
                page.wait_for_timeout(250)
                p = shots / f"fix_{label}_brain_{w}_animation.jpg"
                page.locator(".nc-brain").screenshot(path=str(p),
                                                     type="jpeg", quality=75)
                rec["animation"] = str(p.relative_to(EVIDENCE))
            except Exception as e:
                rec["animation_error"] = str(e)[:200]
        except Exception as e:
            rec["error"] = str(e)[:200]
        finally:
            ctx.close()
        out[str(w)] = rec
    return out

def brain_check(browser, base, api, shots, label):
    widths = [(320, 640, 2, True), (390, 844, 2, True), (768, 1024, 2, True),
              (1280, 900, 1, False), (1440, 900, 1, False)]
    out = {}
    for w, h, dpr, mob in widths:
        post(api + "/__test/reset")
        # Delay summary so the pre-summary loading stage is observable.
        post(api + "/__test/fault", {"summary_delay_ms": 1800})
        ctx, page = new_page(browser, base, w, h, dpr, mob)
        errors_before = []
        page.goto(base + "?fixture_role=global#/status",
                  wait_until="commit", timeout=30000)
        page.wait_for_function(
            "() => document.body && document.body.classList.contains('app-ready')",
            timeout=20000)
        page.wait_for_function(
            "() => !!document.querySelector('.nc-brain canvas[data-neural-brain]')",
            timeout=10000)
        page.wait_for_timeout(120)
        loading = capture(page)
        try:
            page.wait_for_function(
                """() => { const s=document.querySelector('[data-summary-state]');
                  return s && s.getAttribute('data-summary-state') !== 'loading'; }""",
                timeout=12000)
        except Exception:
            pass
        page.wait_for_timeout(20)
        summary = capture(page)
        try:
            page.wait_for_function(
                """() => { const st=window.NeuralScene && window.NeuralScene.stats
                    ? window.NeuralScene.stats() : null;
                  return !!(st && st.frames > 0); }""",
                timeout=15000)
        except Exception:
            pass
        scene = capture(page)
        try:
            page.wait_for_function(
                """() => { const st=window.NeuralScene && window.NeuralScene.stats
                    ? window.NeuralScene.stats() : null;
                  return !!(st && st.brainTiming && st.brainTiming.atlasLoadedAt); }""",
                timeout=15000)
        except Exception:
            pass
        page.wait_for_timeout(250)
        after = capture(page)
        shifts = page.evaluate("() => (window.__fix && window.__fix.shifts) || []")
        errs = page.evaluate("() => (window.__fix && window.__fix.errors) || []")
        stages = {"loading": loading, "summary": summary,
                  "scene": scene, "animation": after}
        sizes = {name: size_tuple(st) for name, st in stages.items()}
        def delta(a, b):
            return {k: (round(b[k] - a[k], 2) if isinstance(a.get(k), (int, float))
                        and isinstance(b.get(k), (int, float)) else None)
                    for k in ("w", "h", "wRaw", "hRaw")}
        deltas = {
            "loading_to_summary": {k: delta(sizes["loading"][k], sizes["summary"][k])
                                   for k in ("host", "poster", "canvas")},
            "loading_to_scene": {k: delta(sizes["loading"][k], sizes["scene"][k])
                                 for k in ("host", "poster", "canvas")},
            "loading_to_animation": {k: delta(sizes["loading"][k], sizes["animation"][k])
                                     for k in ("host", "poster", "canvas")},
            "summary_to_animation": {k: delta(sizes["summary"][k], sizes["animation"][k])
                                     for k in ("host", "poster", "canvas")},
        }
        brain_shifts = [s for s in shifts
                        if any(src.get("inBrain") for src in (s.get("sources") or []))]
        content_shifts = [s for s in shifts if not s.get("hadRecentInput")]
        out[str(w)] = {
            "viewport": {"w": w, "h": h, "dpr": dpr, "mobile": mob},
            "stages": stages,
            "sizes": sizes,
            "deltas": deltas,
            "poster_canvas_match": {
                stage: bool(sizes[stage] and sizes[stage]["poster"]["wRaw"]
                            == sizes[stage]["canvas"]["wRaw"]
                            and sizes[stage]["poster"]["hRaw"]
                            == sizes[stage]["canvas"]["hRaw"])
                for stage in sizes
            },
            "box_size_stable": bool(
                all(deltas["loading_to_animation"][k]["w"] == 0
                    and deltas["loading_to_animation"][k]["h"] == 0
                    for k in ("host", "poster", "canvas"))
            ),
            "layout_shifts": shifts,
            "brain_layout_shifts": brain_shifts,
            "content_reflow_shifts": content_shifts,
            "errors": errs,
        }
        ctx.close()
    return out


def leave_scenario(browser, base, api, delay_leave_ms, wait_ms=9500):
    post(api + "/__test/reset")
    post(api + "/__test/fault", {"summary_delay_ms": 6000})
    ctx, page = new_page(browser, base)
    nav0 = time.perf_counter()
    page.goto(base + "?fixture_role=global#/status",
              wait_until="commit", timeout=30000)
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=20000)
    page.wait_for_timeout(delay_leave_ms)
    pre_leave = page.evaluate(r"""() => {
      const vm = window.__adminbotVm || {};
      const s = document.querySelector('[data-summary-state]');
      return {
        tab: vm.activeTab,
        summaryState: s ? s.getAttribute('data-summary-state') : null,
        summaryResult: vm.statusSummaryResult || '',
        queue: (vm._statusSecondaryQueue || []).length,
        timer: !!vm._statusSecondaryFlushTimer,
        loading: !!vm.statusLoading,
        apiCount: (window.__fix.api || []).length,
        perfNow: Math.round(performance.now())
      };
    }""")
    # Mark the leave instant on the browser clock, then navigate via the real UI.
    page.evaluate("() => { window.__fix.leaveMark = performance.now(); }")
    try:
        page.click("[data-drawer-trigger]", timeout=3000)
        page.wait_for_timeout(120)
        page.get_by_role("button", name="Модули", exact=True).first.click(timeout=3000)
    except Exception:
        page.evaluate("() => window.__adminbotVm.setTab('modules')")
    page.wait_for_timeout(250)
    leave_mark = page.evaluate("() => window.__fix.leaveMark || 0")
    after_leave = page.evaluate(r"""() => {
      const vm = window.__adminbotVm || {};
      return {
        tab: vm.activeTab,
        queue: (vm._statusSecondaryQueue || []).length,
        timer: !!vm._statusSecondaryFlushTimer,
        flushing: !!vm._statusSecondaryFlushing,
        apiCount: (window.__fix.api || []).length
      };
    }""")
    leave_t_ms = round((time.perf_counter() - nav0) * 1000, 1)
    elapsed = (time.perf_counter() - nav0) * 1000
    page.wait_for_timeout(int(max(0, wait_ms - elapsed)))
    state = page.evaluate(r"""() => {
      const vm = window.__adminbotVm || {};
      const st = window.NeuralScene && window.NeuralScene.stats
        ? window.NeuralScene.stats() : null;
      const api = window.__fix.api || [];
      return {
        tab: vm.activeTab,
        queue: (vm._statusSecondaryQueue || []).length,
        timer: !!vm._statusSecondaryFlushTimer,
        flushing: !!vm._statusSecondaryFlushing,
        cognitionTimer: !!vm.cognitionTimer,
        statusTimer: !!vm.statusTimer,
        neuralStarted: !!st,
        neuralFrames: st ? st.frames : 0,
        canvases: document.querySelectorAll('canvas').length,
        intervals: Object.assign({}, window.__fix.intervals || {}),
        api: api.map(a => ({
          path: a.path, start: Math.round(a.start),
          end: a.end == null ? null : Math.round(a.end),
          status: a.status, aborted: a.aborted, error: a.error
        })),
        errors: (window.__fix.errors || []),
        sceneStart: window.__fix.sceneStarted || null,
        summaryUsable: window.__fix.summaryUsable || null,
        leaveMark: window.__fix.leaveMark || 0
      };
    }""")
    post_leave_api = [a for a in state["api"]
                      if (a["start"] or 0) > leave_mark + 100]
    # Re-enter Status with no fault: normal summary + secondary loaders resume.
    post(api + "/__test/fault", {"summary_delay_ms": 0})
    try:
        page.click("[data-drawer-trigger]", timeout=3000)
        page.wait_for_timeout(100)
        page.get_by_role("button", name="Статус", exact=True).first.click(timeout=3000)
    except Exception:
        page.evaluate("() => window.__adminbotVm.setTab('status')")
    page.wait_for_function(
        """() => { const s=document.querySelector('[data-summary-state]');
          return s && s.getAttribute('data-summary-state') !== 'loading'; }""",
        timeout=12000)
    page.wait_for_timeout(1800)
    reentered = page.evaluate(r"""() => {
      const vm = window.__adminbotVm || {};
      const st = window.NeuralScene && window.NeuralScene.stats
        ? window.NeuralScene.stats() : null;
      const q = s => document.querySelector(s);
      const api = window.__fix.api || [];
      const s = q('[data-summary-state]');
      return {
        tab: vm.activeTab,
        summaryState: s ? s.getAttribute('data-summary-state') : null,
        grid: !!q('.status-grid'),
        queue: (vm._statusSecondaryQueue || []).length,
        timer: !!vm._statusSecondaryFlushTimer,
        flushing: !!vm._statusSecondaryFlushing,
        cognitionTimer: !!vm.cognitionTimer,
        neuralStarted: !!st,
        neuralFrames: st ? st.frames : 0,
        graphRequested: api.some(a => a.path === '/api/memory/cognitive-map'),
        logsRequested: api.some(a => a.path === '/api/status/logs'),
        experienceRequested: api.some(a => a.path === '/api/memory/lessons'),
        errors: (window.__fix.errors || []),
      };
    }""")
    ctx.close()
    return {
        "delay_leave_ms": delay_leave_ms,
        "leave_at_ms": leave_t_ms,
        "leave_mark": leave_mark,
        "pre_leave": pre_leave,
        "after_leave": after_leave,
        "post_leave_api_count": len(post_leave_api),
        "post_leave_api": post_leave_api[:40],
        "waited": {k: state[k] for k in (
            "tab", "queue", "timer", "flushing", "cognitionTimer",
            "statusTimer", "neuralStarted", "neuralFrames", "canvases",
            "intervals", "errors")},
        "reentered": reentered
    }


def cycle20(browser, base, api):
    post(api + "/__test/reset")
    post(api + "/__test/fault", {"summary_delay_ms": 0})
    ctx, page = new_page(browser, base)
    page.goto(base + "?fixture_role=global#/status",
              wait_until="commit", timeout=30000)
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=20000)
    page.wait_for_function(
        """() => { const s=document.querySelector('[data-summary-state]');
          return s && s.getAttribute('data-summary-state') !== 'loading'; }""",
        timeout=12000)
    page.wait_for_timeout(1000)
    initial = page.evaluate(r"""() => ({
      tab: (window.__adminbotVm || {}).activeTab,
      canvases: document.querySelectorAll('canvas').length,
      intervals: Object.keys(window.__fix.intervals || {}).length,
      intervalsMap: Object.assign({}, window.__fix.intervals || {}),
      domNodes: document.querySelectorAll('*').length
    })""")
    for i in range(20):
        try:
            page.click("[data-drawer-trigger]", timeout=3000)
            page.wait_for_timeout(60)
            page.get_by_role("button", name="Модули", exact=True).first.click(timeout=3000)
            page.wait_for_timeout(120)
            page.click("[data-drawer-trigger]", timeout=3000)
            page.wait_for_timeout(60)
            page.get_by_role("button", name="Статус", exact=True).first.click(timeout=3000)
            page.wait_for_timeout(180)
        except Exception:
            page.evaluate("() => { window.__adminbotVm.setTab('modules'); }")
            page.wait_for_timeout(120)
            page.evaluate("() => { window.__adminbotVm.setTab('status'); }")
            page.wait_for_timeout(180)
    page.wait_for_timeout(1200)
    status_final = page.evaluate(r"""() => {
      const vm = window.__adminbotVm || {};
      const st = window.NeuralScene && window.NeuralScene.stats
        ? window.NeuralScene.stats() : null;
      return {
        tab: vm.activeTab,
        canvases: document.querySelectorAll('canvas').length,
        intervals: Object.keys(window.__fix.intervals || {}).length,
        intervalsMap: Object.assign({}, window.__fix.intervals || {}),
        domNodes: document.querySelectorAll('*').length,
        cognitionTimer: !!vm.cognitionTimer,
        statusTimer: !!vm.statusTimer,
        queue: (vm._statusSecondaryQueue || []).length,
        timer: !!vm._statusSecondaryFlushTimer,
        flushing: !!vm._statusSecondaryFlushing,
        statusPromise: !!(vm._statusPromise),
        neuralFrames: st ? st.frames : 0,
        errors: (window.__fix.errors || []),
        apiCount: (window.__fix.api || []).length
      };
    }""")
    # Leave to Modules once more and confirm no deferred Status work wakes up.
    page.evaluate("() => { window.__fix.leaveMark = performance.now(); "
                  "window.__adminbotVm.setTab('modules'); }")
    page.wait_for_timeout(8500)
    leave_final = page.evaluate(r"""() => {
      const vm = window.__adminbotVm || {};
      const st = window.NeuralScene && window.NeuralScene.stats
        ? window.NeuralScene.stats() : null;
      const mark = window.__fix.leaveMark || 0;
      const late = (window.__fix.api || []).filter(a => (a.start || 0) > mark + 100);
      return {
        tab: vm.activeTab,
        queue: (vm._statusSecondaryQueue || []).length,
        timer: !!vm._statusSecondaryFlushTimer,
        flushing: !!vm._statusSecondaryFlushing,
        cognitionTimer: !!vm.cognitionTimer,
        statusTimer: !!vm.statusTimer,
        neuralFrames: st ? st.frames : 0,
        intervals: Object.keys(window.__fix.intervals || {}).length,
        intervalsMap: Object.assign({}, window.__fix.intervals || {}),
        lateApi: late.map(a => ({path: a.path, start: Math.round(a.start)})),
        errors: (window.__fix.errors || []),
      };
    }""")
    ctx.close()
    return {"initial": initial, "status_final": status_final,
            "leave_final": leave_final}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--label", default="after")
    ap.add_argument("--out", default=None)
    ap.add_argument("--shots", default=None)
    ap.add_argument("--skip-leave", action="store_true")
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out) if args.out else (
        EVIDENCE / "raw" / f"fix_{args.label}.json")
    shots = pathlib.Path(args.shots) if args.shots else (EVIDENCE / "shots")
    shots.mkdir(parents=True, exist_ok=True)
    port = pp.free_port()
    proc = pp.subprocess.Popen(
        [sys.executable, str(SCRIPTS / "fixture_server.py"),
         "--root", str(root), "--port", str(port)],
        stdout=pp.subprocess.DEVNULL, stderr=pp.subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}/web/"
    api = f"http://127.0.0.1:{port}"
    try:
        if not pp.wait_port(base, 15):
            raise SystemExit("fixture did not start")
        res = {
            "label": args.label,
            "root": str(root),
            "web_hashes": pp.web_fingerprint(root),
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "client": "emulated headless Chromium; not native Telegram",
            "network": "local loopback (fault delays via fixture)",
        }
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True,
                                   executable_path="/usr/bin/chromium",
                                   args=pp.ARGS)
            try:
                res["brain"] = brain_check(b, base, api, shots, args.label)
                res["brain_frames"] = capture_brain_frames(
                    b, base, api, shots, args.label)
                if not args.skip_leave:
                    res["leave_1s"] = leave_scenario(b, base, api, 1000)
                    res["leave_2s"] = leave_scenario(b, base, api, 2000)
                    res["cycle20"] = cycle20(b, base, api)
            finally:
                b.close()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2))
        summary = {
            "label": res["label"],
            "root": res["root"],
            "web_hashes": res["web_hashes"],
            "brain_box_stable": {w: v["box_size_stable"]
                                 for w, v in res["brain"].items()},
            "brain_poster_canvas_match": {
                w: v["poster_canvas_match"] for w, v in res["brain"].items()},
            "brain_layout_shift_sources": {
                w: len(v["brain_layout_shifts"]) for w, v in res["brain"].items()},
        }
        if "leave_1s" in res:
            summary["leave"] = {
                k: {
                    "post_leave_api_count": res[k]["post_leave_api_count"],
                    "waited": res[k]["waited"],
                    "reentered": res[k]["reentered"],
                } for k in ("leave_1s", "leave_2s")}
            summary["cycle20"] = res["cycle20"]
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
