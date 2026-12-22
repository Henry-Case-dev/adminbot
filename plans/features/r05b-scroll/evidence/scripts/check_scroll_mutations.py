#!/usr/bin/env python3
"""S6 reviewer self-check for R05B-SCROLL addendum §2.3.

Runs two behavioural checks (S2 no-letters graphics, S1 anchored geometry)
against the candidate and two disposable test copies of web/:
  * no_graphics: only text layers are indexed (graphic/fill/line dropped) -> S2 must fail;
  * stale_frame: beforeFrame/_updateScrollSource serves a previous prepared
    frame from another scroll position -> S1 must fail.
Product copy must pass both. Artifacts stay as compact JSON (no product edits).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[4]
R0401_FIXTURE_SERVER = ROOT / "plans/features/r04-01/evidence/scripts/fixture_server.py"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]
HOOK = """(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    return orig.call(this, type, opts);
  };
})();"""


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def make_mutant(name: str, base: pathlib.Path) -> pathlib.Path:
    dest = pathlib.Path(tempfile.mkdtemp(prefix=f"r05b-{name}-", dir="/tmp/opencode"))
    shutil.copytree(base / "web", dest / "web")
    scene = dest / "web/static/neural/neural-scene.js"
    text = scene.read_text()
    if name == "no_graphics":
        old = "      var entry = sceneSelf._fxKeyEntry(el, role);\n      if (recordsByKey.has(entry.key)) return recordsByKey.get(entry.key);"
        new = ("      var entry = sceneSelf._fxKeyEntry(el, role);\n"
               "      if (role !== 'text') return null; // S6 mutation: graphics layers disabled\n"
               "      if (recordsByKey.has(entry.key)) return recordsByKey.get(entry.key);")
        assert old in text, "no_graphics anchor not found"
        scene.write_text(text.replace(old, new, 1))
    elif name == "stale_frame":
        old = "    var existing = this._fxPreparedFrame;\n    if (!force && existing && existing.valid &&"
        new = ("    var existing = this._fxPreparedFrame;\n"
               "    if (existing && existing.valid && existing.host) return existing; // S6 mutation: stale frame\n"
               "    if (!force && existing && existing.valid &&")
        assert old in text, "stale_frame anchor not found"
        text = text.replace(old, new, 1)
        old_same = "  function sameScrollFrame(prepared, scene) {\n    var host = scene.vendor.scrollHost;"
        new_same = "  function sameScrollFrame(prepared, scene) {\n    return true; // S6 mutation: accept stale frame\n    var host = scene.vendor.scrollHost;"
        assert old_same in text, "sameScrollFrame anchor not found"
        scene.write_text(text.replace(old_same, new_same, 1))
    else:
        raise ValueError(name)
    return dest


def run_checks(root: pathlib.Path, label: str) -> dict:
    port = free_port()
    srv = subprocess.Popen(
        [sys.executable, str(R0401_FIXTURE_SERVER), "--port", str(port), "--root", str(root)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    url = f"http://127.0.0.1:{port}/test_page.html"
    for _ in range(120):
        try:
            urllib.request.urlopen(url, timeout=1).read(64)
            break
        except Exception:
            time.sleep(0.05)
    result = {"label": label}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
            ctx.add_init_script(HOOK)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url, wait_until="load")
            page.wait_for_function(
                "() => window.__r04 && NeuralScene && NeuralVendor && NeuralVendor.hasCapture()",
                timeout=20000)
            page.evaluate("() => window.__r04.init()")
            page.wait_for_timeout(500)
            # S2: hide letters, keep layout + controls; button fill/line must move.
            page.evaluate("""() => {
              const style = document.createElement('style');
              style.textContent = '.test-title,.test-line,.test-big,.test-mono,.test-link,.test-btn' +
                '{color:transparent!important;-webkit-text-fill-color:transparent!important;text-shadow:none!important;}';
              document.head.appendChild(style);
            }""")
            page.evaluate("(t) => window.__r04.holdPhase(t)", 700)
            page.wait_for_timeout(300)
            s2 = page.evaluate("""() => {
              const sc = window.__r04.scene;
              const btn = document.querySelector('[data-test-btn]');
              const out = document.querySelector('.nc-scroll-overlay');
              const src = sc.vendor.scrollSource;
              const or = out.getBoundingClientRect(), r = btn.getBoundingClientRect();
              const sx = src.width / Math.max(1, or.width), sy = src.height / Math.max(1, or.height);
              const x0 = Math.max(0, Math.floor((r.left - or.left) * sx));
              const y0 = Math.max(0, Math.floor((r.top - or.top) * sy));
              const x1 = Math.min(src.width, Math.ceil((r.right - or.left) * sx));
              const y1 = Math.min(src.height, Math.ceil((r.bottom - or.top) * sy));
              let nz = 0;
              if (x1 > x0 && y1 > y0) {
                const d = src.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
                for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
              }
              const roles = sc._scrollBlocks.filter(r => r.el === btn).map(r => r.role);
              const attrs = [...btn.attributes].filter(a => a.name.indexOf('mask') >= 0).map(a => a.name);
              return {roles, attrs, nz, overlay: out.style.visibility,
                ok: roles.includes('fill') && roles.includes('line') &&
                    attrs.includes('data-nc-scroll-mask-fill') &&
                    attrs.includes('data-nc-scroll-mask-line') && nz > 0};
            }""")
            # S1/S3: after a scroll delta, the prepared geometry must match.
            page.evaluate("() => window.__r04.restoreSettle()")
            page.evaluate("""async () => {
              const m = document.querySelector('main.scroll-area');
              m.scrollTop = 250;
              m.dispatchEvent(new Event('scroll'));
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
            }""")
            s1 = page.evaluate("""() => {
              const sc = window.__r04.scene;
              const m = document.querySelector('main.scroll-area');
              const prep = sc._fxPreparedFrame;
              const out = document.querySelector('.nc-scroll-overlay');
              const mr = m.getBoundingClientRect();
              const overlayDelta = prep ? out.getBoundingClientRect().top - mr.top : null;
              const expectedDelta = prep ? prep.surfaceDocTop - m.scrollTop : null;
              return {top: m.scrollTop, prepTop: prep && prep.top,
                overlayDelta, expectedDelta,
                ok: !!(prep && Math.abs(prep.top - m.scrollTop) <= 0.75 &&
                  Math.abs(overlayDelta - expectedDelta) <= 1.0)};
            }""")
            result["s2"] = s2
            result["s1"] = s1
            result["errors"] = errors
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            srv.kill()
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=str(ROOT))
    ap.add_argument("--json-out", default="")
    args = ap.parse_args()
    base = pathlib.Path(args.base).resolve()
    mutations = []
    try:
        product = run_checks(base, "product")
        assert product["s2"]["ok"], product
        assert product["s1"]["ok"], product
        assert not product["errors"], product
        mutations.append(run_checks(make_mutant("no_graphics", base), "no_graphics"))
        mutations.append(run_checks(make_mutant("stale_frame", base), "stale_frame"))
        assert mutations[0]["s2"]["ok"] is False, "S2 check did not catch disabled graphics layers"
        assert mutations[1]["s1"]["ok"] is False, "S1 check did not catch a stale prepared frame"
        out = {
            "product": product,
            "mutants": mutations,
            "verdict": {
                "product_s2": product["s2"]["ok"],
                "product_s1": product["s1"]["ok"],
                "no_graphics_fails_s2": not mutations[0]["s2"]["ok"],
                "stale_frame_fails_s1": not mutations[1]["s1"]["ok"],
            },
        }
        text = json.dumps(out, ensure_ascii=False, indent=2)
        if args.json_out:
            pathlib.Path(args.json_out).write_text(text + "\n")
        print(text)
        print("R05B-SCROLL-MUTATIONS-OK")
    finally:
        # Temp copies are created inside /tmp/opencode; remove them cleanly.
        for path in pathlib.Path("/tmp/opencode").glob("r05b-no_graphics-*"):
            shutil.rmtree(path, ignore_errors=True)
        for path in pathlib.Path("/tmp/opencode").glob("r05b-stale_frame-*"):
            shutil.rmtree(path, ignore_errors=True)


if __name__ == "__main__":
    main()
