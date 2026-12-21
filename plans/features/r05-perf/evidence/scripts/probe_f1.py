#!/usr/bin/env python3
"""Round2 F1 verification: refresh during deferred Status work, hidden restore."""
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

INIT = r"""(() => {
  const P = window.__rec = {
    api: [], errors: [], intervals: {}, leaves: {}, summary: {},
    fetchDelays: {}, hidden: false, clickAt: null, navStart: performance.now()
  };
  try {
    sessionStorage.setItem('adminbot.initData',
      'auth_date=' + Math.floor(Date.now() / 1000) +
      '&query_id=AAHf1&user=' + encodeURIComponent(JSON.stringify(
        {id: 5885953495, first_name: 'Preview', username: 'preview_admin'})) +
      '&hash=review');
  } catch (e) {}
  try {
    const si = window.setInterval.bind(window), ci = window.clearInterval.bind(window);
    window.setInterval = function (fn, ms) {
      const id = si(fn, ms); P.intervals[id] = ms; return id;
    };
    window.clearInterval = function (id) { delete P.intervals[id]; return ci(id); };
    window.addEventListener('error', function (ev) {
      P.errors.push({ts: performance.now(), message: String(ev.message || ev.type || 'error')});
    }, true);
    window.addEventListener('unhandledrejection', function (ev) {
      P.errors.push({ts: performance.now(), message: 'rejection: ' + String(ev.reason)});
    });
  } catch (e) {}
  P.setHidden = function (hidden) {
    try {
      Object.defineProperty(document, 'hidden', {
        configurable: true, get: function () { return hidden; }
      });
      document.dispatchEvent(new Event('visibilitychange'));
    } catch (e) {}
  };
  const of = window.fetch && window.fetch.bind(window);
  if (of) {
    window.fetch = function (input, init) {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      const path = url.split('?')[0];
      const rec = {
        path: path, url: url, method: (init && init.method) || 'GET',
        start: performance.now(), end: null, status: null, ok: null,
        aborted: false, error: null
      };
      P.api.push(rec);
      if (init && init.signal) {
        try {
          if (init.signal.aborted) rec.aborted = true;
          init.signal.addEventListener('abort', function () { rec.aborted = true; }, {once: true});
        } catch (e) {}
      }
      return of(input, init).then(function (r) {
        rec.end = performance.now(); rec.status = r.status; rec.ok = r.ok; return r;
      }).catch(function (e) {
        rec.end = performance.now(); rec.ok = false;
        rec.error = String(e && (e.name || e.message) || e); throw e;
      });
    };
  }
  function watch() {
    try {
      const s = document.querySelector('[data-summary-state]');
      if (s) {
        const st = s.getAttribute('data-summary-state');
        const v = s.querySelector('.nc-kpi__value');
        if (st && st !== 'loading' && !P.summary.usableAt
            && v && String(v.textContent || '').trim() !== '—') {
          P.summary.usableAt = performance.now();
          P.summary.state = st;
        }
      }
    } catch (e) {}
    requestAnimationFrame(watch);
  }
  requestAnimationFrame(watch);
})();"""


def post(url, body=None, timeout=10):
    req = urllib.request.Request(url, data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def new_page(browser, base, ric_delay=0):
    ctx = browser.new_context(viewport={"width": 390, "height": 844},
                              device_scale_factor=2, is_mobile=True, has_touch=True,
                              locale="ru-RU", timezone_id="Europe/Moscow")
    ctx.add_init_script(INIT)
    if ric_delay:
        ctx.add_init_script(r"""(() => {
          if (typeof window.requestIdleCallback === 'function') {
            window.requestIdleCallback = function (fn, opts) {
              return setTimeout(function () {
                fn({didTimeout: false, timeRemaining: function () { return 50; }});
              }, %d);
            };
          }
        })();""" % int(ric_delay))
    ctx.add_cookies([{"name": "fixture_role", "value": "global",
                      "url": base.split("/web")[0]}])
    page = ctx.new_page()
    failed = []
    page.on("response", lambda r: failed.append({"status": r.status, "url": r.url})
            if r.status >= 400 else None)
    page.on("pageerror", lambda e: failed.append(
        {"status": 0, "url": "pageerror", "error": str(e)}))
    page.on("requestfailed", lambda r: failed.append(
        {"status": 0, "url": r.url, "error": str(r.failure)}))
    return ctx, page, failed


def wait_ready(page, timeout=20000):
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')",
        timeout=timeout)


def wait_summary(page, timeout=15000):
    page.wait_for_function("""() => {
      const s = document.querySelector('[data-summary-state]');
      const v = s && s.querySelector('.nc-kpi__value');
      return !!(s && s.getAttribute('data-summary-state') !== 'loading'
        && v && String(v.textContent || '').trim() !== '—');
    }""", timeout=timeout)


def vm_state(page):
    return page.evaluate(r"""() => {
      const vm = window.__adminbotVm || {};
      const st = window.NeuralScene && window.NeuralScene.stats
        ? window.NeuralScene.stats() : null;
      const s = document.querySelector('[data-summary-state]');
      const orig = window.__rec || {api: []};
      return {
        tab: vm.activeTab, route: vm.route, chat: vm.activeChatId,
        summaryState: s ? s.getAttribute('data-summary-state') : null,
        summaryResult: vm.statusSummaryResult || '',
        queue: (vm._statusSecondaryQueue || []).length,
        timer: !!vm._statusSecondaryFlushTimer,
        flushing: !!vm._statusSecondaryFlushing,
        suspended: (vm._statusSecondarySuspended || []).length,
        viewTask: !!vm._statusSecondaryViewTask,
        viewRan: !!vm._statusSecondaryViewRan,
        statusToken: vm._statusToken || 0,
        secGen: vm._statusSecondaryGen || 0,
        viewToken: vm._statusViewToken || 0,
        clearReason: vm._statusSecondaryClearReason || '',
        cognitionTimer: !!vm.cognitionTimer,
        statusTimer: !!vm.statusTimer,
        neuralStarted: !!st,
        neuralFrames: st ? st.frames : 0,
        canvases: document.querySelectorAll('canvas').length,
        intervals: Object.assign({}, (window.__rec && window.__rec.intervals) || {}),
        errors: (orig.errors || []),
        hiddenFlag: !!document.hidden,
      };
    }""")


def mark_index(page, name):
    return page.evaluate("""(name) => {
      const P = window.__rec;
      P.leaves[name + 'Idx'] = (P.api || []).length;
      P.leaves[name + 'Mark'] = performance.now();
    }""", name)


def api_since_index(page, idx):
    return page.evaluate(r"""([idx]) => {
      return ((window.__rec || {}).api || []).slice(idx).map(x => ({
        path: x.path, method: x.method, start: Math.round(x.start),
        end: x.end == null ? null : Math.round(x.end),
        status: x.status, aborted: x.aborted, error: x.error
      }));
    }""", [idx])


def path_counts(api):
    counts = {}
    for a in api:
        p = a.get("path")
        counts[p] = counts.get(p, 0) + 1
    return counts


def grid_present(page):
    return page.evaluate("() => !!document.querySelector('.status-grid')")


def scenario_refresh_during_idle(browser, base, api, shots, label, delay_idle=True):
    post(api + "/__test/reset")
    post(api + "/__test/fault", {"summary_delay_ms": 0})
    ctx, page, failed = new_page(browser, base, ric_delay=1200 if delay_idle else 0)
    out = {}
    try:
        page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
        wait_ready(page)
        wait_summary(page)
        page.wait_for_function("""() => {
          const vm = window.__adminbotVm;
          return vm && (vm._statusSecondaryQueue || []).length === 0
            && !!vm._statusSecondaryFlushing;
        }""", timeout=5000)
        out["pre_click"] = vm_state(page)
        mark_index(page, "refresh")
        page.click("[data-status-refresh]", timeout=5000)
        page.wait_for_timeout(300)
        out["after_click"] = vm_state(page)
        idx = page.evaluate("() => window.__rec.leaves.refreshIdx")
        page.wait_for_timeout(3000)
        post_state = vm_state(page)
        api_after = api_since_index(page, idx)
        out["after_3s"] = post_state
        out["api_after_click"] = api_after
        out["api_counts_after_click"] = path_counts(api_after)
        out["checks"] = {
            "summaryState": post_state["summaryState"],
            "grid": grid_present(page),
            "neuralStarted": post_state["neuralStarted"],
            "neuralFrames": post_state["neuralFrames"],
            "cognitionTimer": post_state["cognitionTimer"],
            "statusTimer": post_state["statusTimer"],
            "graphRequested": any(a["path"] == "/api/memory/cognitive-map" for a in api_after),
            "logsRequested": any(a["path"] == "/api/status/logs" for a in api_after),
            "lessonsRequested": any(a["path"] == "/api/memory/lessons" for a in api_after),
            "cognitionRequested": any(a["path"] == "/api/memory/cognition/status" for a in api_after),
            "viewTask": post_state["viewTask"],
            "viewRan": post_state["viewRan"],
            "errors": post_state["errors"],
        }
        c = out["checks"]
        out["passed"] = bool(
            c["summaryState"] == "success" and c["grid"] and c["neuralStarted"]
            and c["neuralFrames"] > 0 and c["cognitionTimer"] and c["statusTimer"]
            and c["graphRequested"] and c["logsRequested"] and c["lessonsRequested"]
            and c["cognitionRequested"] and c["viewTask"] and c["viewRan"]
            and not c["errors"])
        page.screenshot(path=str(shots / f"f1_{label}_refresh_during_idle.jpg"),
                        type="jpeg", quality=75)
        out["failed"] = failed
    except Exception as e:
        out["error"] = str(e); out["failed"] = failed; out["passed"] = False
    finally:
        ctx.close()
    return out


def scenario_refresh_during_summary(browser, base, api, shots, label):
    post(api + "/__test/reset")
    post(api + "/__test/fault", {"summary_delay_ms": 1800})
    ctx, page, failed = new_page(browser, base)
    out = {}
    try:
        page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
        wait_ready(page)
        page.wait_for_timeout(120)
        page.wait_for_function("""() => {
          const vm = window.__adminbotVm || {};
          return vm._statusPromise && vm._statusPhase === 'summary' && !!vm.statusLoading;
        }""", timeout=5000)
        out["pre_refresh"] = vm_state(page)
        page.evaluate("() => window.__adminbotVm.refreshNeuralStatus()")
        page.wait_for_timeout(200)
        out["after_refresh_call"] = vm_state(page)
        wait_summary(page, timeout=12000)
        page.wait_for_timeout(3000)
        post_state = vm_state(page)
        api_all = page.evaluate("() => (window.__rec.api || []).map(x => ({path:x.path, status:x.status, aborted:x.aborted, error:x.error}))")
        out["summary_api_count"] = sum(1 for a in api_all if a["path"] == "/api/status/summary")
        out["checks"] = {
            "summaryState": post_state["summaryState"],
            "grid": grid_present(page),
            "neuralStarted": post_state["neuralStarted"],
            "neuralFrames": post_state["neuralFrames"],
            "cognitionTimer": post_state["cognitionTimer"],
            "statusTimer": post_state["statusTimer"],
            "graphRequested": any(a["path"] == "/api/memory/cognitive-map" for a in api_all),
            "cognitionRequested": any(a["path"] == "/api/memory/cognition/status" for a in api_all),
            "viewRan": post_state["viewRan"],
            "errors": post_state["errors"],
        }
        c = out["checks"]
        out["passed"] = bool(
            c["summaryState"] == "success" and c["grid"] and c["neuralStarted"]
            and c["neuralFrames"] > 0 and c["cognitionTimer"] and c["graphRequested"]
            and c["cognitionRequested"] and c["viewRan"] and not c["errors"]
            and out["summary_api_count"] <= 1)
        page.screenshot(path=str(shots / f"f1_{label}_refresh_during_summary.jpg"),
                        type="jpeg", quality=75)
        out["failed"] = failed
    except Exception as e:
        out["error"] = str(e); out["failed"] = failed; out["passed"] = False
    finally:
        ctx.close()
    return out


def scenario_refresh_during_detail(browser, base, api, shots, label):
    post(api + "/__test/reset")
    post(api + "/__test/fault", {"status_delay_ms": 2500})
    ctx, page, failed = new_page(browser, base)
    out = {}
    try:
        page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
        wait_ready(page)
        wait_summary(page)
        page.wait_for_timeout(350)
        out["pre_click"] = vm_state(page)
        mark_index(page, "refresh")
        page.click("[data-status-refresh]", timeout=5000)
        page.wait_for_timeout(300)
        out["after_click"] = vm_state(page)
        idx = page.evaluate("() => window.__rec.leaves.refreshIdx")
        page.wait_for_timeout(4000)
        post_state = vm_state(page)
        api_after = api_since_index(page, idx)
        out["after_wait"] = post_state
        out["api_after_click"] = api_after
        old_full_aborted = page.evaluate("""() => {
          const mark = (window.__rec.leaves.refreshMark || 0);
          return ((window.__rec.api || []).some(a =>
            a.path === '/api/status' && a.aborted && (a.end || a.start || 0) >= mark));
        }""")
        api_all = page.evaluate("""() => (window.__rec.api || []).map(x => ({
          path: x.path, status: x.status, aborted: x.aborted, error: x.error
        }))""")
        out["checks"] = {
            "summaryState": post_state["summaryState"],
            "grid": grid_present(page),
            "neuralStarted": post_state["neuralStarted"],
            "neuralFrames": post_state["neuralFrames"],
            "cognitionTimer": post_state["cognitionTimer"],
            "graphRequested": any(a["path"] == "/api/memory/cognitive-map" for a in api_all),
            "cognitionRequested": any(a["path"] == "/api/memory/cognition/status" for a in api_all),
            "oldFullAborted": old_full_aborted,
            "viewRan": post_state["viewRan"],
            "errors": post_state["errors"],
        }
        c = out["checks"]
        out["passed"] = bool(
            c["summaryState"] in ("success", "partial") and c["grid"]
            and c["neuralStarted"] and c["neuralFrames"] > 0 and c["cognitionTimer"]
            and c["graphRequested"] and c["cognitionRequested"] and c["oldFullAborted"]
            and c["viewRan"] and not c["errors"])
        page.screenshot(path=str(shots / f"f1_{label}_refresh_during_detail.jpg"),
                        type="jpeg", quality=75)
        out["failed"] = failed
    except Exception as e:
        out["error"] = str(e); out["failed"] = failed; out["passed"] = False
    finally:
        ctx.close()
    return out


def scenario_refresh_after_effects(browser, base, api, shots, label):
    post(api + "/__test/reset")
    post(api + "/__test/fault", {"summary_delay_ms": 0})
    ctx, page, failed = new_page(browser, base)
    out = {}
    try:
        page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
        wait_ready(page)
        wait_summary(page)
        page.wait_for_function("""() => {
          const st = window.NeuralScene && window.NeuralScene.stats
            ? window.NeuralScene.stats() : null;
          const vm = window.__adminbotVm || {};
          return !!(st && st.frames > 0 && vm.cognitionTimer && vm._statusSecondaryViewRan);
        }""", timeout=12000)
        pre = vm_state(page)
        out["pre_click"] = pre
        mark_index(page, "refresh")
        page.click("[data-status-refresh]", timeout=5000)
        page.wait_for_timeout(2500)
        post_state = vm_state(page)
        idx = page.evaluate("() => window.__rec.leaves.refreshIdx")
        api_after = api_since_index(page, idx)
        out["after_wait"] = post_state
        out["api_after_click"] = api_after
        core_ms = (900, 12000, 15000, 30000, 45000)
        before_core = sorted(v for v in pre["intervals"].values() if v in core_ms)
        after_core = sorted(v for v in post_state["intervals"].values() if v in core_ms)
        out["checks"] = {
            "summaryState": post_state["summaryState"],
            "grid": grid_present(page),
            "neuralStarted": post_state["neuralStarted"],
            "neuralFramesBefore": pre["neuralFrames"],
            "neuralFramesAfter": post_state["neuralFrames"],
            "framesAdvanced": post_state["neuralFrames"] > pre["neuralFrames"],
            "cognitionTimer": post_state["cognitionTimer"],
            "statusTimer": post_state["statusTimer"],
            "viewRan": post_state["viewRan"],
            "coreIntervalsBefore": before_core,
            "coreIntervalsAfter": after_core,
            "noDuplicateIntervals": before_core == after_core,
            "errors": post_state["errors"],
        }
        c = out["checks"]
        out["passed"] = bool(
            c["summaryState"] == "success" and c["grid"] and c["neuralStarted"]
            and c["framesAdvanced"] and c["cognitionTimer"] and c["statusTimer"]
            and c["viewRan"] and c["noDuplicateIntervals"] and not c["errors"])
        page.screenshot(path=str(shots / f"f1_{label}_refresh_after_effects.jpg"),
                        type="jpeg", quality=75)
        out["failed"] = failed
    except Exception as e:
        out["error"] = str(e); out["failed"] = failed; out["passed"] = False
    finally:
        ctx.close()
    return out


def scenario_refresh_natural_trials(browser, base, api):
    delays = [100, 100, 100, 100, 120, 120, 150, 150]
    results = {}
    all_pass = True
    for trial, delay in enumerate(delays):
        post(api + "/__test/reset")
        post(api + "/__test/fault", {"summary_delay_ms": 0})
        ctx, page, failed = new_page(browser, base)
        rec = {"trial": trial, "delay_ms": delay}
        try:
            page.goto(base + "?fixture_role=global#/status",
                      wait_until="commit", timeout=30000)
            wait_ready(page)
            wait_summary(page)
            page.evaluate("""(delay) => {
              setTimeout(function () {
                const btn = document.querySelector('[data-status-refresh]');
                if (btn) btn.click();
                else (window.__adminbotVm || {}).refreshNeuralStatus();
              }, delay);
            }""", delay)
            page.wait_for_timeout(2000)
            st = vm_state(page)
            rec["state"] = st
            rec["checks"] = {
                "neuralStarted": st["neuralStarted"],
                "frames": st["neuralFrames"],
                "cognitionTimer": st["cognitionTimer"],
                "viewTask": st["viewTask"],
                "viewRan": st["viewRan"],
                "errors": st["errors"],
            }
            rec["passed"] = bool(
                st["summaryState"] == "success" and st["neuralStarted"]
                and st["neuralFrames"] > 0 and st["cognitionTimer"]
                and st["viewTask"] and st["viewRan"] and not st["errors"])
            rec["failed"] = failed
        except Exception as e:
            rec["error"] = str(e); rec["passed"] = False; rec["failed"] = failed
        finally:
            ctx.close()
        results[f"{trial}_{delay}"] = rec
        if not rec.get("passed"):
            all_pass = False
    return {"trials": results, "passed_count": sum(1 for r in results.values() if r.get("passed")),
            "total": len(results), "passed": all_pass}


def scenario_hidden(browser, base, api, shots, label, when="before_summary"):
    post(api + "/__test/reset")
    post(api + "/__test/fault", {"summary_delay_ms": 2500 if when == "before_summary" else 0})
    ctx, page, failed = new_page(browser, base)
    out = {"when": when}
    try:
        page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
        wait_ready(page)
        if when == "before_summary":
            page.wait_for_timeout(450)
        else:
            wait_summary(page)
            page.wait_for_timeout(1500)
        out["pre_hidden"] = vm_state(page)
        mark_index(page, "hidden")
        page.evaluate("() => window.__rec.setHidden(true)")
        page.wait_for_timeout(500)
        idx = page.evaluate("() => window.__rec.leaves.hiddenIdx")
        out["hidden_500ms"] = vm_state(page)
        out["hidden_api"] = api_since_index(page, idx)
        page.wait_for_timeout(600)
        mark_index(page, "visible")
        page.evaluate("() => window.__rec.setHidden(false)")
        try:
            wait_summary(page, timeout=12000)
        except Exception as e:
            out["wait_summary_error"] = str(e)[:200]
        page.wait_for_timeout(2400)
        vis_idx = page.evaluate("() => window.__rec.leaves.visibleIdx")
        vis_state = vm_state(page)
        vis_api = api_since_index(page, vis_idx)
        counts = path_counts(vis_api)
        out["restored"] = vis_state
        out["restore_api"] = vis_api
        out["restore_api_counts"] = counts
        out["restore_checks"] = {
            "summaryState": vis_state["summaryState"],
            "grid": grid_present(page),
            "neuralStarted": vis_state["neuralStarted"],
            "neuralFrames": vis_state["neuralFrames"],
            "cognitionTimer": vis_state["cognitionTimer"],
            "statusTimer": vis_state["statusTimer"],
            "queue": vis_state["queue"], "timer": vis_state["timer"],
            "flushing": vis_state["flushing"],
            "errors": vis_state["errors"],
            "hidden_api_count": len(out["hidden_api"]),
            "cognitionStatus": counts.get("/api/memory/cognition/status", 0),
            "memoryStats": counts.get("/api/memory/stats", 0),
            "memoryTimeline": counts.get("/api/memory/timeline", 0),
            "beliefs": counts.get("/api/memory/dream/beliefs", 0),
            "deepSleep": counts.get("/api/memory/deep-sleep", 0),
            "persona": counts.get("/api/persona", 0),
            "logs": counts.get("/api/status/logs", 0),
            "experienceFunnel": counts.get("/api/oversight/experience/funnel", 0),
        }
        rc = out["restore_checks"]
        out["passed"] = bool(
            rc["hidden_api_count"] == 0 and rc["summaryState"] == "success"
            and rc["grid"] and rc["neuralStarted"] and rc["neuralFrames"] > 0
            and rc["cognitionTimer"] and rc["statusTimer"]
            and rc["queue"] == 0 and not rc["timer"] and not rc["flushing"]
            and not rc["errors"]
            and rc["cognitionStatus"] <= 1 and rc["memoryStats"] <= 1
            and rc["memoryTimeline"] <= 1 and rc["beliefs"] <= 2
            and rc["deepSleep"] <= 1 and rc["persona"] <= 1
            and rc["logs"] <= 2 and rc["experienceFunnel"] <= 3)
        page.screenshot(path=str(shots / f"f1_{label}_hidden_{when}_restored.jpg"),
                        type="jpeg", quality=75)
        out["failed"] = failed
    except Exception as e:
        out["error"] = str(e); out["failed"] = failed; out["passed"] = False
    finally:
        ctx.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--label", default="after")
    ap.add_argument("--out", default=None)
    ap.add_argument("--shots", default=None)
    ap.add_argument("--skip-hidden", action="store_true")
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out) if args.out else (
        EVIDENCE / "raw" / f"f1_{args.label}.json")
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
            "scenarios": {},
        }
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True,
                                   executable_path="/usr/bin/chromium",
                                   args=pp.ARGS)
            try:
                res["scenarios"]["refresh_during_idle"] = scenario_refresh_during_idle(
                    b, base, api, shots, args.label, True)
                res["scenarios"]["refresh_during_summary"] = scenario_refresh_during_summary(
                    b, base, api, shots, args.label)
                res["scenarios"]["refresh_during_detail"] = scenario_refresh_during_detail(
                    b, base, api, shots, args.label)
                res["scenarios"]["refresh_after_effects"] = scenario_refresh_after_effects(
                    b, base, api, shots, args.label)
                res["scenarios"]["refresh_natural_trials"] = scenario_refresh_natural_trials(
                    b, base, api)
                if not args.skip_hidden:
                    res["scenarios"]["hidden_before_summary"] = scenario_hidden(
                        b, base, api, shots, args.label, "before_summary")
                    res["scenarios"]["hidden_after_summary"] = scenario_hidden(
                        b, base, api, shots, args.label, "after_summary")
            finally:
                b.close()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2))
        summary = {
            "label": res["label"],
            "root": res["root"],
            "web_hashes": res["web_hashes"],
            "results": {
                k: (v.get("passed") if k != "refresh_natural_trials"
                    else {"passed": v.get("passed"),
                          "passed_count": v.get("passed_count"),
                          "total": v.get("total")})
                for k, v in res["scenarios"].items()
            },
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
