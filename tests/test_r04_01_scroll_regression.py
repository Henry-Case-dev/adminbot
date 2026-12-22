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
        btnMasked: btn.hasAttribute('data-nc-scroll-mask'),
        btnLayerAttrs: [...btn.attributes].filter(a => a.name.indexOf('mask') >= 0)
          .map(a => a.name + '=' + a.value),
        btnClicks: window.__btnClicks || 0,
      };
    }""")
    assert st["maskedCount"] >= 1, st
    # R05B: public action labels participate as terminal ink targets, while
    # the button stays a real interactive native element (click works once).
    assert st["btnText"] == "Нажать"
    assert st["btnMasked"] and any("data-nc-scroll-mask-" in a for a in st["btnLayerAttrs"]), st
    assert st["btnFill"].replace(" ", "") in ("rgba(0,0,0,0)", "transparent"), st
    assert st["btnAlpha"]["nonzero"] > 0, "action label participates in source raster"
    page.locator("[data-test-btn]").click()
    assert page.evaluate("() => window.__btnClicks") == 1, "masked button remains clickable"
    assert st["secretFill"].replace(" ", "") == "rgb(233,235,239)", st
    assert st["secretAlpha"]["nonzero"] == 0, "secret input hole remains transparent in content raster"
    assert not page.evaluate("() => document.querySelector('[data-secret]').hasAttribute('data-nc-scroll-mask')")
    # sibling after the ignored input must be captured at its live rect (no layout shift)
    assert st["afterAlpha"]["nonzero"] > 0, st
    assert st["afterFill"].replace(" ", "") == "rgba(0,0,0,0)", st
    # the content after ignored input must align with its live box, not an earlier hole
    align = page.evaluate("""() => {
      const after = document.querySelector('[data-after]');
      const sc = window.__r04.scene;
      let snap = null;
      if (sc._scrollCache) sc._scrollCache.forEach(function (c) {
        if (c && c.__ncEl === after && (!snap || c.__ncContentShape === 'snapshot')) snap = c;
      });
      if (!snap && sc._fxRuns) {
        const map = sc._fxRuns.get(after);
        snap = map && (map.text || Object.values(map)[0]);
      }
      if (!snap) return null;
      const ar = after.getBoundingClientRect();
      const sx = snap.width / ar.width, sy = snap.height / ar.height;
      const d = snap.getContext('2d').getImageData(0, 0, snap.width, snap.height).data;
      let nz = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
      return {nz, w: snap.width, h: snap.height,
        cssW: snap.__ncCssW, cssH: snap.__ncCssH, ink: snap.__ncInk,
        epochOk: snap.__ncEpoch === sc.vendor.scrollEpoch,
        genOk: snap.__ncGen === sc._scrollBlockGeneration(after),
        shape: snap.__ncContentShape,
        btnLiveFill: getComputedStyle(document.querySelector('[data-test-btn]')).webkitTextFillColor};
    }""")
    assert align and align["nz"] > 0 and align["ink"] is True, align
    assert align["epochOk"] and align["genOk"], align
    assert abs(align["cssW"] - page.evaluate("() => document.querySelector('[data-after]').getBoundingClientRect().width")) <= 1.5, align
    assert abs(align["cssH"] - page.evaluate("() => document.querySelector('[data-after]').getBoundingClientRect().height")) <= 1.5, align
    assert errors == []


def test_in_flight_stale_snapshot_discarded_and_recaptured(fixture_page):
    page, errors = fixture_page
    page.evaluate("""() => {
      const sc = window.__r04.scene;
      const target = document.querySelector('[data-card="0"] [data-cpu="0"]');
      window.__race = {target, calls: 0, pending: false, oldRef: null, newRef: null,
        oldText: target.textContent};
      const orig = window.NeuralVendor.snapshot;
      window.NeuralVendor.snapshot = function(el, opts) {
        if (el === target && window.__race.calls === 0) {
          window.__race.calls++;
          return orig.call(this, el, opts).then(function(c) {
            window.__race.pending = true;
            window.__race.oldRef = c;
            return new Promise(function(res) {
              window.__race.resolve = function() {
                target.textContent = 'CPU 99.9%';
                window.__race.mutated = true;
                setTimeout(function() { res(c); }, 120);
              };
            });
          });
        }
        if (el === target) window.__race.calls++;
        const p = orig.apply(this, arguments);
        if (el === target) p.then(function(c) { window.__race.newRef = c; });
        return p;
      };
      sc._scrollSettling = true;
      sc._invalidateScrollBlock(target);
      window.__race.genInvalidated = sc._scrollBlockGeneration(target);
      sc._scheduleScrollPrewarm(0);
    }""")
    page.wait_for_function("() => window.__race && window.__race.pending", timeout=20000)
    page.evaluate("() => window.__race.resolve()")
    page.wait_for_timeout(200)
    mid = page.evaluate("""() => {
      const sc = window.__r04.scene, target = window.__race.target;
      const key = sc._fxKeyEntry(target, 'text').key;
      const cached = sc._scrollCache.get(key);
      return {liveText: target.textContent,
        cacheIsOldRef: cached === window.__race.oldRef,
        inSnapshotEls: !!(sc._scrollSnapshotEls && sc._scrollSnapshotEls.has(key)),
        gen: sc._scrollBlockGeneration(target)};
    }""")
    assert mid["liveText"] == "CPU 99.9%"
    assert mid["cacheIsOldRef"] is False, "stale in-flight canvas must not be stored"
    assert mid["inSnapshotEls"] is False, "stale in-flight canvas must not be marked captured"
    assert mid["gen"] > 0
    try:
        page.wait_for_function("""() => {
          const sc = window.__r04.scene, target = window.__race.target;
          const key = sc._fxKeyEntry(target, 'text').key;
      const cached = sc._scrollCache.get(key);
          return !!(cached && cached.__ncContentShape === 'snapshot' && cached === window.__race.newRef);
        }""", timeout=12000)
    except Exception:
        pass
    after = page.evaluate("""() => {
      const sc = window.__r04.scene, target = window.__race.target;
      const key = sc._fxKeyEntry(target, 'text').key;
      const cached = sc._scrollCache.get(key);
      return {liveText: target.textContent,
        cacheShape: cached && cached.__ncContentShape,
        cacheIsOldRef: cached === window.__race.oldRef,
        cacheIsNewRef: cached === window.__race.newRef,
        inSnapshotEls: !!(sc._scrollSnapshotEls && sc._scrollSnapshotEls.has(key))};
    }""")
    assert after["liveText"] == "CPU 99.9%"
    assert after["cacheIsOldRef"] is False
    assert after["cacheShape"] == "snapshot" and after["cacheIsNewRef"] is True, after
    assert after["inSnapshotEls"] is True
    assert errors == []
