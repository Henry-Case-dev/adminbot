#!/usr/bin/env python3
"""R04-02 before-baseline probe (base 382df005, product 2.58.370).

Extracts only web/ from the base commit into a temp dir (never touches
production/Telegram) and records pre-fix heartbeat geometry/copy at
390/320/1440/860 for the before/after evidence table.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[5]
EV = ROOT / "plans/features/r04-02/evidence"
FIXTURE = ROOT / "plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py"
BASE_COMMIT = "382df005505f8198b5255a1c8a0d6b2a32d0d422"
TMP = pathlib.Path("/tmp/opencode/r04_02_baseline")
PORT = 9551
BASE = f"http://127.0.0.1:{PORT}/web/"
API = f"http://127.0.0.1:{PORT}"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]


def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        return urllib.request.urlopen(req, timeout=8).read().decode()
    except Exception as e:
        return str(e)


METRICS = r"""() => {
  const pre = document.querySelector('.hb-ascii');
  const wrap = document.querySelector('.hb-wrap--ascii');
  const seg = document.querySelector('[data-status-seg="heartbeat"]');
  const vm = window.__adminbotVm || {};
  if (!pre) return { error: 'no heartbeat pre' };
  const rows = (pre.textContent || '').split('\n');
  const cs = getComputedStyle(pre);
  const pr = pre.getBoundingClientRect();
  const sr = seg ? seg.getBoundingClientRect() : null;
  const badge = seg ? seg.querySelector('.badge') : null;
  const health = seg ? seg.querySelector('.health-status-line') : null;
  return {
    view: [window.innerWidth, window.innerHeight],
    rows: rows.length,
    cols: Math.max(0, ...rows.map((l) => l.length)),
    text: pre.textContent || '',
    sw: pre.scrollWidth, cw: pre.clientWidth,
    preRect: [Math.round(pr.x), Math.round(pr.y), Math.round(pr.width), Math.round(pr.height)],
    segRect: sr ? [Math.round(sr.x), Math.round(sr.y), Math.round(sr.width), Math.round(sr.height)] : null,
    fontSize: parseFloat(cs.fontSize),
    lineHeightPx: parseFloat(cs.lineHeight),
    hbPx: vm.neuralHbFitPx, hbCh: vm.neuralHbChPx,
    opts: vm.heartbeatAsciiOpts ? JSON.parse(JSON.stringify(vm.heartbeatAsciiOpts)) : null,
    value: vm.heartbeatAsciiOpts ? vm.heartbeatAsciiOpts.value : null,
    state: vm.hbState || null, reason: vm.hbReason || null,
    tip: vm.heartbeatTip ? JSON.parse(JSON.stringify(vm.heartbeatTip)) : null,
    badge: badge ? (badge.textContent || '').trim() : null,
    headText: seg ? (seg.querySelector('.status-health__head') || {}).innerText || '' : '',
    healthText: health ? (health.innerText || '').trim().replace(/\s+/g, ' ') : '',
    docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    statusBarsText: (document.querySelector('.status-server__bars') || {}).textContent || '',
    statusSysCpu: vm.statusSys ? vm.statusSys.cpu : null,
  };
}"""


def geometry_summary(m):
    rows = (m.get("text") or "").split("\n")
    cols = m.get("cols", 0)
    compact = m.get("rows") == 26
    out = {"compact26": compact}
    if compact:
        out.update({
            "topR": 16, "digitRows": [18, 22], "heartRows": [23, 25],
            "separatorRow": None, "bottomMarginRow": None,
            "labelRow": rows[16] if len(rows) > 16 else "",
            "heartGapRows": 0,
            "heartMaxRow": 25, "totalRows": len(rows),
        })
    elif len(rows) > 14:
        out.update({
            "row2": rows[2] if len(rows) > 2 else "",
            "dividerX": 49, "cpuAt": rows[2].find("CPU"), "pctAt": rows[2].find("%"),
            "digitRows": [4, 8], "heartRows": [10, 12], "separatorRow": 9,
            "totalRows": len(rows),
        })
    try:
        out["unusedRightPx"] = round(float(m["hbPx"]) - cols * float(m["hbCh"]), 2)
    except Exception:
        out["unusedRightPx"] = None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9551)
    args = ap.parse_args()
    global PORT, BASE, API
    PORT, BASE, API = args.port, f"http://127.0.0.1:{args.port}/web/", f"http://127.0.0.1:{args.port}"
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    arch = subprocess.check_output(["git", "archive", BASE_COMMIT, "web"], cwd=str(ROOT))
    subprocess.run(["tar", "-x", "-C", str(TMP)], input=arch, check=True)
    report = {
        "probe": "R04-02 before baseline", "base_commit": BASE_COMMIT,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "baseline_web_index_sha256": hashlib.sha256((TMP / "web/index.html").read_bytes()).hexdigest(),
        "baseline_app_sha256": hashlib.sha256((TMP / "web/app.js").read_bytes()).hexdigest(),
        "baseline_ascii_bundle_sha256": hashlib.sha256((TMP / "web/static/neural/vendor/ascii-rest.js").read_bytes()).hexdigest(),
        "baseline_heartbeat_ts_sha256": hashlib.sha256((TMP / "web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts").read_bytes()).hexdigest(),
    }
    logf = open("/tmp/opencode/r04_02_before_fixture.log", "w")
    srv = subprocess.Popen([sys.executable, str(FIXTURE), "--port", str(PORT),
                            "--root", str(TMP)], stdout=logf, stderr=subprocess.STDOUT)
    time.sleep(1.2)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/chromium", args=ARGS)
            ctx = b.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(BASE + "#/", wait_until="domcontentloaded")
            page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
            page.wait_for_function("() => !!document.querySelector('.hb-ascii')", timeout=15000)
            page.wait_for_timeout(2200)
            post("/__test/fault", {"server_cpu_percent": 51.1, "server_mem_percent": 61, "server_disk_percent": 51})
            page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
            page.wait_for_timeout(700)
            captures = {}
            for name, w, h in [("1440x900", 1440, 900), ("860x640", 860, 640), ("390x844", 390, 844), ("320x700", 320, 700)]:
                page.set_viewport_size({"width": w, "height": h})
                page.wait_for_timeout(750)
                page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
                page.wait_for_timeout(400)
                m = page.evaluate(METRICS)
                m["geometry"] = geometry_summary(m)
                m.pop("text", None)
                # keep text snippet for layout evidence in raw (no PII)
                captures[name] = m
                page.locator('[data-status-seg="heartbeat"]').screenshot(
                    path=str(EV / "shots" / f"r0402_before_heartbeat_{name.split('x')[0]}.jpg"),
                    type="jpeg", quality=78)
            # capture one full pre text at 390 for geometry raw
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(700)
            m390 = page.evaluate(METRICS)
            captures["390_text"] = m390.get("text")
            report["captures"] = captures
            report["pageErrors"] = errors[-5:]
            b.close()
    finally:
        try:
            srv.terminate(); srv.wait(timeout=5)
        except Exception:
            try: srv.kill()
            except Exception: pass
        logf.close()
        shutil.rmtree(TMP, ignore_errors=True)
    (EV / "raw" / "before_baseline.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: (v.get("geometry") if isinstance(v, dict) else None)
                      for k, v in report["captures"].items() if k != "390_text"},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
