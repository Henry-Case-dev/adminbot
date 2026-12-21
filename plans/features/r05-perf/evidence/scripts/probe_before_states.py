#!/usr/bin/env python3
"""Tolerant before/after observation of status warning/retry states."""
from __future__ import annotations
import argparse, json, pathlib, sys, time, urllib.request
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright
HERE = pathlib.Path(__file__).resolve()
SCRIPTS = HERE.parent
EVIDENCE = HERE.parents[1]
ROOT_DEFAULT = HERE.parents[5]
sys.path.insert(0, str(SCRIPTS))
import probe_perf as pp


def post(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode() or "{}")


def new_page(browser, base):
    ctx = browser.new_context(viewport={"width": 390, "height": 844},
                              device_scale_factor=2, is_mobile=True, has_touch=True,
                              locale="ru-RU", timezone_id="Europe/Moscow")
    ctx.add_init_script(pp.INIT_SCRIPT)
    ctx.add_cookies([{"name": "fixture_role", "value": "global", "url": base.split("/web")[0]}])
    page = ctx.new_page()
    return ctx, page


def wait_ready(page):
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)


def wait_summary(page):
    page.wait_for_function("""() => {
      const s=document.querySelector('[data-summary-state]');
      if (!s) return false;
      const v=s.querySelector('.nc-kpi__value');
      return !!(s.getAttribute('data-summary-state') && v && String(v.textContent||'').trim() !== '—');
    }""", timeout=20000)


def snap(page):
    return page.evaluate(r"""() => {
      const q=(s)=>document.querySelector(s);
      const qa=(s)=>Array.from(document.querySelectorAll(s));
      const norm=(e)=>e?(e.innerText||'').replace(/\s+/g,' ').trim():'';
      const vis=(e)=>{if(!e)return false;const r=e.getBoundingClientRect();
        return r.width>1&&r.height>1&&getComputedStyle(e).display!=='none'&&getComputedStyle(e).visibility!=='hidden';};
      return {
        summaryState: q('[data-summary-state]') ? q('[data-summary-state]').getAttribute('data-summary-state') : null,
        statusLine: norm(q('.nc-status-line')),
        statusLineVisible: vis(q('.nc-status-line')),
        problem: norm(q('.nc-problem')),
        problemVisible: vis(q('.nc-problem')),
        staleLine: norm(q('[data-status-stale]')),
        staleVisible: vis(q('[data-status-stale]')),
        detailError: norm(q('[data-status-detail-error]')),
        legacyDetailError: (() => {
          const el = qa('.nc-detail-note').find(e => /Подробности статуса/.test(e.innerText||''));
          return el ? norm(el) : '';
        })(),
        legacyDetailErrorVisible: (() => {
          const el = qa('.nc-detail-note').find(e => /Подробности статуса/.test(e.innerText||''));
          return vis(el);
        })(),
        statusError: norm(q('[data-status-error]')),
        statusErrorVisible: vis(q('[data-status-error]')),
        statusLastOk: norm(q('[data-status-last-ok]')),
        gridVisible: vis(q('.status-grid')),
        kpisVisible: vis(q('.nc-kpis')),
        footerStatus: norm(q('.nc-statusbar > span:first-child')),
        footerStatusVisible: vis(q('.nc-statusbar > span:first-child')),
        refreshDisabled: q('[data-status-refresh]') ? q('[data-status-refresh]').disabled
          : (q('.nc-home-summary__actions button') ? q('.nc-home-summary__actions button').disabled : null),
        warningCount: [q('.nc-status-line'), q('.nc-problem'), q('[data-status-error]'), q('[data-status-stale]'), q('.nc-statusbar > span:first-child')]
          .filter(vis).length,
        statusText: norm(q('[data-summary-state]')).slice(0, 900),
      };
    }""")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--label", default="before")
    ap.add_argument("--out", default=None)
    ap.add_argument("--shots", default=None)
    ap.add_argument("--full-timeout", action="store_true")
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out) if args.out else (EVIDENCE / "raw" / f"states_{args.label}.json")
    shots = pathlib.Path(args.shots) if args.shots else (EVIDENCE / "shots")
    shots.mkdir(parents=True, exist_ok=True)
    port = pp.free_port()
    proc = pp.subprocess.Popen([sys.executable, str(SCRIPTS / "fixture_server.py"), "--root", str(root), "--port", str(port)],
                               stdout=pp.subprocess.DEVNULL, stderr=pp.subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}/web/"
    api = f"http://127.0.0.1:{port}"
    try:
        if not pp.wait_port(base, 15):
            raise SystemExit("fixture did not start")
        res = {"label": args.label, "root": str(root), "captured_at": datetime.now(timezone.utc).isoformat(),
               "viewport": {"width": 390, "height": 844}, "dpr": 2,
               "client": "emulated headless Chromium; not native Telegram",
               "network": "local loopback (fixture delay/HTTP faults)", "states": {}}
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True, executable_path="/usr/bin/chromium", args=pp.ARGS)
            try:
                # stale summary refresh
                post(api + "/__test/reset")
                ctx, page = new_page(b, base)
                page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
                wait_ready(page); wait_summary(page); page.wait_for_timeout(600)
                post(api + "/__test/fault", {"summary_http": 503})
                btn = page.locator('.nc-home-summary__actions button, [data-status-refresh]').first
                if btn.is_enabled():
                    btn.click()
                page.wait_for_timeout(1200)
                res["states"]["stale_refresh"] = snap(page)
                page.screenshot(path=str(shots / f"{args.label}_stale_refresh.jpg"), type="jpeg", quality=78)
                ctx.close()

                # detail failure (summary ok, full 503)
                post(api + "/__test/reset")
                post(api + "/__test/fault", {"status_http": 503})
                ctx, page = new_page(b, base)
                page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
                wait_ready(page); wait_summary(page); page.wait_for_timeout(1200)
                res["states"]["detail_failure"] = snap(page)
                page.screenshot(path=str(shots / f"{args.label}_detail_failure.jpg"), type="jpeg", quality=78)
                ctx.close()

                # summary total failure
                post(api + "/__test/reset")
                post(api + "/__test/fault", {"summary_http": 503})
                ctx, page = new_page(b, base)
                page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
                wait_ready(page); page.wait_for_timeout(1200)
                res["states"]["summary_failure"] = snap(page)
                page.screenshot(path=str(shots / f"{args.label}_summary_failure.jpg"), type="jpeg", quality=78)
                ctx.close()

                # slow full: summary visible, refresh button disabled?
                post(api + "/__test/reset")
                post(api + "/__test/fault", {"status_delay_ms": 25000})
                ctx, page = new_page(b, base)
                page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
                wait_ready(page); wait_summary(page); page.wait_for_timeout(800)
                res["states"]["slow_full_mid"] = snap(page)
                page.screenshot(path=str(shots / f"{args.label}_slow_full_mid.jpg"), type="jpeg", quality=78)
                if args.full_timeout:
                    page.wait_for_timeout(20500)
                    res["states"]["slow_full_timeout"] = snap(page)
                    page.screenshot(path=str(shots / f"{args.label}_slow_full_timeout.jpg"), type="jpeg", quality=72)
                ctx.close()
            finally:
                b.close()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2))
        print(json.dumps(res["states"], ensure_ascii=False, indent=2)[:3000])
    finally:
        proc.terminate()
        try: proc.wait(timeout=3)
        except Exception: proc.kill()


if __name__ == "__main__":
    main()
