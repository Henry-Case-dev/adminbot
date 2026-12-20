"""R04-01 browser regression: masked control labels/native holes and in-flight stale capture.

Uses the isolated R04-01 evidence test page (real neural.css/card classes over
the fixed contrasting pattern) in headless Chromium/SwiftShader. Skipped when
Playwright or Chromium is unavailable in the test container.
"""
from __future__ import annotations
import json
import pathlib
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
SERVER = ROOT / "plans/features/r04-01/evidence/scripts/fixture_server.py"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]
HOOK = """(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    return orig.call(this, type, opts);
  };
})();"""


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture()
def fixture_page():
    port = _free_port()
    srv = subprocess.Popen(
        [sys.executable, str(SERVER), "--port", str(port), "--root", str(ROOT)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    url = f"http://127.0.0.1:{port}/test_page.html"
    for _ in range(80):
        try:
            urllib.request.urlopen(url, timeout=1).read(64)
            break
        except Exception:
            time.sleep(0.05)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
            ctx.add_init_script(HOOK)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text[:300]) if m.type == "error" else None)
            page.goto(url, wait_until="load")
            page.wait_for_function(
                "() => window.__r04 && window.NeuralScene && window.NeuralVendor && "
                "window.NeuralVendor.hasCapture && window.NeuralVendor.hasCanvasUI", timeout=20000)
            init = page.evaluate("() => window.__r04.init()")
            assert init["hasEngine"] and init["hasCapture"] and init["hasCanvasUI"]
            try:
                page.wait_for_function(
                    "() => { const sc=window.__r04.scene; let n=0; "
                    "sc._scrollCache.forEach(s => { if (s.__ncContentShape === 'snapshot') n++; }); return n >= 4; }",
                    timeout=12000)
            except Exception:
                pass
            page.wait_for_timeout(250)
            yield page, errors
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            srv.kill()


def test_masked_controls_visible_and_clone_alignment(fixture_page):
    page, errors = fixture_page
    page.evaluate("(t) => window.__r04.holdPhase(t)", 585.4275)
    page.wait_for_timeout(350)
    st = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const card = document.querySelector('[data-card="4"]');
      const btn = document.querySelector('[data-test-btn]');
      const inp = document.querySelector('[data-secret]');
      const after = document.querySelector('[data-after]');
      const out = document.querySelector('.nc-scroll-overlay');
      const br = btn.getBoundingClientRect(), ir = inp.getBoundingClientRect(), ar = after.getBoundingClientRect();
      const or = out.getBoundingClientRect();
      function alphaIn(canvas, rect) {
        const ctx = canvas.getContext('2d');
        const sx = canvas.width / or.width, sy = canvas.height / or.height;
        const x0 = Math.max(0, Math.floor((rect.left - or.left) * sx));
        const y0 = Math.max(0, Math.floor((rect.top - or.top) * sy));
        const x1 = Math.min(canvas.width, Math.ceil((rect.right - or.left) * sx));
        const y1 = Math.min(canvas.height, Math.ceil((rect.bottom - or.top) * sy));
        if (x1 <= x0 || y1 <= y0) return {pixels: 0, nonzero: 0};
        const d = ctx.getImageData(x0, y0, x1 - x0, y1 - y0).data;
        let nz = 0;
        for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
        return {pixels: (x1 - x0) * (y1 - y0), nonzero: nz};
      }
      const src = sc.vendor.scrollSource;
      return {
        maskedCard: card.hasAttribute('data-nc-scroll-mask') || card.hasAttribute('data-nc-scroll-mask'),
        maskedCount: document.querySelectorAll('[data-nc-scroll-mask]').length,
        btnFill: getComputedStyle(btn).webkitTextFillColor,
        btnColor: getComputedStyle(btn).color,
        btnText: btn.textContent.trim(),
        secretFill: getComputedStyle(inp).webkitTextFillColor,
        afterFill: getComputedStyle(after).webkitTextFillColor,
        btnRect: [br.left, br.top, br.right, br.bottom],
        secretRect: [ir.left, ir.top, ir.right, ir.bottom],
        afterRect: [ar.left, ar.top, ar.right, ar.bottom],
        btnAlpha: alphaIn(src, br),
        secretAlpha: alphaIn(src, ir),
        afterAlpha: alphaIn(src, ar),
      };
    }""")
    assert st["maskedCount"] >= 1 and st["maskedCard"], st
    # descendant button/link controls stay native visible (not suppressed by the mask)
    assert st["btnText"] == "Нажать"
    assert st["btnFill"].replace(" ", "") == st["btnColor"].replace(" ", ""), st
    assert st["secretFill"].replace(" ", "") == "rgb(233,235,239)", st
    assert st["btnAlpha"]["nonzero"] == 0, "descendant control stays native (no raster double)"
    assert st["secretAlpha"]["nonzero"] == 0, "secret input hole remains transparent in content raster"
    # sibling after the ignored input/control must be captured at its live rect (no layout shift)
    assert st["afterAlpha"]["nonzero"] > 0, st
    assert st["afterFill"].replace(" ", "") == "rgba(0,0,0,0)", st
    # the content after ignored sibling must align with its live box, not an earlier hole
    align = page.evaluate("""() => {
      const card = document.querySelector('[data-card="4"]');
      const after = document.querySelector('[data-after]');
      const snap = window.__r04.scene._scrollCache.get(card);
      if (!snap) return null;
      const ar = after.getBoundingClientRect();
      const cr = card.getBoundingClientRect();
      const sc = window.__r04.scene;
      const sx = snap.width / cr.width, sy = snap.height / cr.height;
      const x0 = Math.max(0, Math.floor((ar.left - cr.left) * sx));
      const y0 = Math.max(0, Math.floor((ar.top - cr.top) * sy));
      const x1 = Math.min(snap.width, Math.ceil((ar.right - cr.left) * sx));
      const y1 = Math.min(snap.height, Math.ceil((ar.bottom - cr.top) * sy));
      const d = snap.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
      let nz = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
      return {nz, boxPixels: (x1 - x0) * (y1 - y0), shape: snap.__ncContentShape,
              btnLiveFill: getComputedStyle(document.querySelector('[data-test-btn]')).webkitTextFillColor};
    }""")
    assert align and align["shape"] == "snapshot" and align["nz"] > 0, align
    assert errors == []


def test_in_flight_stale_snapshot_discarded_and_recaptured(fixture_page):
    page, errors = fixture_page
    page.evaluate("""() => {
      const sc = window.__r04.scene;
      const card = document.querySelector('[data-card="4"]');
      window.__race = {card, calls: 0, pending: false, oldRef: null, newRef: null,
        oldText: card.querySelector('.test-big').textContent};
      const orig = window.NeuralVendor.snapshot;
      window.NeuralVendor.snapshot = function(el, opts) {
        if (el === card && window.__race.calls === 0) {
          window.__race.calls++;
          return orig.call(this, el, opts).then(function(c) {
            window.__race.pending = true;
            window.__race.oldRef = c;
            return new Promise(function(res) {
              window.__race.resolve = function() {
                card.querySelector('.test-big').textContent = 'CPU 99.9%';
                window.__race.mutated = true;
                setTimeout(function() { res(c); }, 120);
              };
            });
          });
        }
        if (el === card) window.__race.calls++;
        const p = orig.apply(this, arguments);
        if (el === card) p.then(function(c) { window.__race.newRef = c; });
        return p;
      };
      sc._scrollSettling = true;
      sc._invalidateScrollBlock(card);
      window.__race.genInvalidated = sc._scrollBlockGeneration(card);
      sc._scheduleScrollPrewarm(0);
    }""")
    page.wait_for_function("() => window.__race && window.__race.pending", timeout=20000)
    page.evaluate("() => window.__race.resolve()")
    page.wait_for_timeout(200)
    mid = page.evaluate("""() => {
      const sc = window.__r04.scene, card = window.__race.card;
      const cached = sc._scrollCache.get(card);
      return {liveText: card.querySelector('.test-big').textContent,
        cacheIsOldRef: cached === window.__race.oldRef,
        inSnapshotEls: !!(sc._scrollSnapshotEls && sc._scrollSnapshotEls.has(card)),
        gen: sc._scrollBlockGeneration(card)};
    }""")
    assert mid["liveText"] == "CPU 99.9%"
    assert mid["cacheIsOldRef"] is False, "stale in-flight canvas must not be stored"
    assert mid["inSnapshotEls"] is False, "stale in-flight canvas must not be marked captured"
    assert mid["gen"] > 0
    try:
        page.wait_for_function("""() => {
          const sc = window.__r04.scene, card = window.__race.card;
          const cached = sc._scrollCache.get(card);
          return !!(cached && cached.__ncContentShape === 'snapshot' && cached === window.__race.newRef);
        }""", timeout=12000)
    except Exception:
        pass
    after = page.evaluate("""() => {
      const sc = window.__r04.scene, card = window.__race.card;
      const cached = sc._scrollCache.get(card);
      return {liveText: card.querySelector('.test-big').textContent,
        cacheShape: cached && cached.__ncContentShape,
        cacheIsOldRef: cached === window.__race.oldRef,
        cacheIsNewRef: cached === window.__race.newRef,
        inSnapshotEls: !!(sc._scrollSnapshotEls && sc._scrollSnapshotEls.has(card))};
    }""")
    assert after["liveText"] == "CPU 99.9%"
    assert after["cacheIsOldRef"] is False
    assert after["cacheShape"] == "snapshot" and after["cacheIsNewRef"] is True, after
    assert after["inSnapshotEls"] is True
    assert errors == []
