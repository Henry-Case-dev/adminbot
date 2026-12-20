#!/usr/bin/env python3
"""Verify existing ghost/R04/R03/brain effects remain initialized after deferral."""
from __future__ import annotations
import argparse, json, pathlib, sys, time
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright
HERE = pathlib.Path(__file__).resolve()
SCRIPTS = HERE.parent
EVIDENCE = HERE.parents[1]
ROOT_DEFAULT = HERE.parents[5]
sys.path.insert(0, str(SCRIPTS))
import probe_perf as pp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--label", default="after")
    ap.add_argument("--out", default=None)
    ap.add_argument("--shots", default=None)
    args = ap.parse_args()
    out = pathlib.Path(args.out) if args.out else (EVIDENCE / "raw" / f"effects_{args.label}.json")
    shots = pathlib.Path(args.shots) if args.shots else (EVIDENCE / "shots")
    shots.mkdir(parents=True, exist_ok=True)
    port = pp.free_port()
    proc = pp.subprocess.Popen([sys.executable, str(SCRIPTS / "fixture_server.py"), "--root", str(args.root), "--port", str(port)],
                               stdout=pp.subprocess.DEVNULL, stderr=pp.subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}/web/"
    try:
        if not pp.wait_port(base, 15):
            raise SystemExit("fixture did not start")
        res = {"label": args.label, "captured_at": datetime.now(timezone.utc).isoformat(),
               "client": "emulated headless Chromium; not native Telegram",
               "network": "local loopback", "viewport": {"width": 390, "height": 844}, "dpr": 2}
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True, executable_path="/usr/bin/chromium", args=pp.ARGS)
            try:
                ctx, page, cdp = pp.make_context(b, {"width": 390, "height": 844}, 2, False, True)
                failed = []
                page.on("response", lambda r: failed.append((r.status, r.url)) if r.status >= 400 else None)
                console_errors = []
                page.on("pageerror", lambda e: console_errors.append(str(e)))
                page.goto(base + "?fixture_role=global#/status", wait_until="commit", timeout=30000)
                page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)
                page.wait_for_function("() => { const s=document.querySelector('[data-summary-state]'); return s && s.getAttribute('data-summary-state') !== 'loading'; }", timeout=10000)
                # Wait for atlas animation handoff (poster first).
                page.wait_for_function("""() => {
                  const st = window.NeuralScene && window.NeuralScene.stats ? window.NeuralScene.stats() : null;
                  return !!(st && st.brainTiming && st.brainTiming.atlasLoadedAt);
                }""", timeout=15000)
                page.wait_for_timeout(1200)
                res["state"] = page.evaluate(r"""() => {
                  const st = window.NeuralScene && window.NeuralScene.stats ? window.NeuralScene.stats() : null;
                  const q=(s)=>document.querySelector(s);
                  const rect=(el)=>{ if(!el) return null; const r=el.getBoundingClientRect();
                    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)}; };
                  const host=q('.nc-brain');
                  const poster=q('img.nc-brain__poster');
                  const brainC=q('canvas[data-neural-brain]');
                  const grid=q('.status-grid');
                  const res = (performance.getEntriesByType('resource') || [])
                    .filter(e => /prisma-(static|atlas)\.png/.test(e.name))
                    .map(e => ({name:e.name.split('/').pop().split('?')[0], start:Math.round(e.startTime),
                                duration:Math.round(e.duration), transferSize:e.transferSize,
                                decodedBodySize:e.decodedBodySize, cache: e.transferSize===0?'cache':'network'}));
                  return {
                    ghostStopped: !!(window.BootGhost && window.BootGhost.isStopped && window.BootGhost.isStopped()),
                    ghostFrames: (window.__r05 && window.__r05.ghostFrames) || 0,
                    summaryState: q('[data-summary-state]') ? q('[data-summary-state]').getAttribute('data-summary-state') : null,
                    statusGridReady: !!grid,
                    brainReady: host ? host.getAttribute('data-brain-ready') : null,
                    brainHostRect: rect(host), posterRect: rect(poster), canvasRect: rect(brainC),
                    posterComplete: !!(poster && poster.complete && poster.naturalWidth > 0),
                    scene: st,
                    brainResources: res,
                    vhsCanvas: !!q('.nc-vhs canvas, .nc-vhs-output'),
                    scrollOverlay: !!q('.nc-scroll-overlay'),
                    decryptCanvas: !!q('.nc-decrypt-overlay'),
                    particleSelectCanvas: !!q('.cui-ps-canvas, .cui-ps-host'),
                    heartbeats: document.querySelectorAll('.hb-ascii').length,
                    asciiWidgets: document.querySelectorAll('neural-ascii').length,
                  };
                }""")
                res["failed_requests"] = failed
                res["page_errors"] = console_errors
                page.screenshot(path=str(shots / f"{args.label}_effects_status.jpg"), type="jpeg", quality=80)
                ctx.close()
            finally:
                b.close()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2))
        print(json.dumps(res, ensure_ascii=False, indent=2)[:4000])
    finally:
        proc.terminate()
        try: proc.wait(timeout=3)
        except Exception: proc.kill()


if __name__ == "__main__":
    main()
