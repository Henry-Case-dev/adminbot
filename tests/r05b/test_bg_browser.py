"""R05B-BG representative real-browser background frames (isolated fixture).

Loads real neural.css/neural-scene.js/CanvasUI in headless Chromium and checks:
- WebGL background, Canvas2D fallback and VHS signal frames pass BG3 periodicity
  and motion/contrast measurements;
- VHS signal is independent of DOM/private cards (no stale rectangle source);
- Canvas2D upscale uses high smoothing;
- static fallback grain is one full-screen generated layer, not tiled, and is
  hidden while the engine is active;
- data-scroll-effect toggling keeps background/VHS exposure unchanged.
Skipped when Playwright/Chromium is unavailable.
"""
from __future__ import annotations

import base64
import http.server
import os
import socket
import tempfile
import threading
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

from tests.r05b.bg_measurement import (  # noqa: E402
    assess_frames,
    contrast_motion_metrics,
    edge_profile,
    luminance,
    scan_periods,
)

SHORT_TMP = "/tmp/opencode" if Path("/tmp/opencode").is_dir() else "/tmp"
os.environ["TMPDIR"] = SHORT_TMP
os.environ["TMP"] = SHORT_TMP
os.environ["TEMP"] = SHORT_TMP
tempfile.tempdir = SHORT_TMP
ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).resolve().parent / "fixture" / "bg_fixture.html"
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]
HOOK = """(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2' || type === 'webgl') {
      opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    }
    return orig.call(this, type, opts);
  };
})();"""


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path in ("/", "/bg_fixture.html"):
            fp = FIXTURE
        elif path.startswith("/static/"):
            fp = ROOT / "web" / path.lstrip("/")
        else:
            fp = ROOT / path.lstrip("/")
        try:
            fp = fp.resolve()
            if path.startswith("/static/") and (ROOT / "web" / "static").resolve() not in fp.parents and fp != (ROOT / "web" / "static").resolve():
                raise OSError("forbidden")
            data = fp.read_bytes()
        except OSError:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".png": "image/png",
            ".woff2": "font/woff2",
        }.get(fp.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _launch_browser(pw):
    try:
        return pw.chromium.launch(args=ARGS)
    except Exception:
        for path in ("/usr/bin/chromium",
                     "/scratch/cache/xdg/ms-playwright/chromium-1259/chrome-linux64/chrome"):
            if Path(path).exists():
                return pw.chromium.launch(executable_path=path, args=ARGS)
        pytest.skip("Chromium недоступен")


@pytest.fixture(scope="module")
def bg_page():
    port = _free_port()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    url = f"http://127.0.0.1:{port}/bg_fixture.html"
    try:
        with sync_playwright() as pw:
            browser = _launch_browser(pw)
            ctx = browser.new_context(viewport={"width": 400, "height": 400},
                                      device_scale_factor=1)
            ctx.add_init_script(HOOK)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text[:300])
                    if m.type == "error" else None)
            page.goto(url, wait_until="load")
            page.wait_for_function("() => !!(window.__bg && window.NeuralScene && window.CanvasUI)",
                                   timeout=20000)
            info = page.evaluate("() => window.__bg.init()")
            yield page, info, errors
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()


def _decode(payload):
    raw = np.frombuffer(base64.b64decode(payload["data"]), dtype=np.uint8)
    h, w = int(payload["h"]), int(payload["w"])
    rgba = raw.reshape((h, w, 4))
    return rgba[:, :, :3].copy()


def _capture_phases(page, method, n=12):
    frames = []
    for i in range(n):
        t = 0.25 + i * 0.9
        p = page.evaluate(f"(t) => window.__bg.{method}(t)", t)
        frames.append(_decode(p))
    return np.stack(frames)


def _assert_clean_frames(frames, label, dpr=1.0):
    out = assess_frames(frames, dpr=dpr)
    assert out["contrast_motion"]["contrast_ok"], (label, out["contrast_motion"])
    assert out["contrast_motion"]["motion_ok"], (label, out["contrast_motion"])
    assert out["ok"], (label, out["issues"])
    return out


def test_real_background_and_vhs_frames_pass_bg3(bg_page):
    page, info, errors = bg_page
    assert info["threadOk"], f"WebGL2 Thread Light must render in fixture: {info}"
    assert info["engine"], f"VHS engine should initialize in fixture: {info}"
    gl_frames = _capture_phases(page, "captureGL")
    r_gl = _assert_clean_frames(gl_frames, "webgl-thread")
    assert r_gl["phases"][0]["axes"]["x"]["max_ratio"] < 1.5 or not r_gl["issues"]

    vhs_frames = _capture_phases(page, "captureVhsSignal")
    _assert_clean_frames(vhs_frames, "vhs-signal")
    # Live field copy itself is non-empty and changes with animation phase.
    field_a = _decode(page.evaluate("() => window.__bg.captureField(0.75)"))
    field_b = _decode(page.evaluate("() => window.__bg.captureField(3.75)"))
    assert float(luminance(field_a).std()) > 2.0, "field copy must not be empty"
    assert float(np.abs(luminance(field_a) - luminance(field_b)).mean()) > 0.2, \
        "field copy must move with the background"
    # The field contributes visibly to the VHS signal (not invisible), and a
    # DOM/private card added after the fact must not change the signal at all.
    with_field = _decode(page.evaluate("() => window.__bg.captureVhsSignal(1.75, false)"))
    without_field = _decode(page.evaluate("() => window.__bg.captureVhsSignal(1.75, true)"))
    assert float(luminance(without_field).std()) > 1.0, "safe fallback signal must be non-empty"
    field_contribution = float(np.abs(luminance(with_field) - luminance(without_field)).mean())
    assert field_contribution > 0.35, f"field contribution too weak: {field_contribution}"
    a = page.evaluate("() => window.__bg.captureVhsWithDom(1.75, false)")
    b = page.evaluate("() => window.__bg.captureVhsWithDom(1.75, true)")
    assert a["fieldValid"] is True and b["fieldValid"] is True
    assert a["data"] == b["data"], "DOM/private card must not enter or shift VHS signal"
    assert errors == []


def test_canvas2d_fallback_uses_high_smoothing_and_stays_clean(bg_page):
    page, _, errors = bg_page
    frames = []
    records = None
    for i in range(12):
        t = 0.25 + i * 0.9
        payload = page.evaluate("(t) => window.__bg.capture2D(t)", t)
        if records is None:
            records = payload
        frames.append(_decode(payload))
    assert records["draws"], "2D fallback must draw composed buffer"
    assert any(d["smooth"] is True and d["quality"] == "high" for d in records["draws"]), records
    out = _assert_clean_frames(np.stack(frames), "canvas2d-fallback")
    assert out["ok"]
    # Hatch character remains visible (not blurred into a flat field).
    assert contrast_motion_metrics(np.stack(frames))["contrast_std"] > 4.0
    assert errors == []


def test_static_fallback_grain_and_engine_hiding(bg_page):
    page, info, errors = bg_page
    # Working engine: pseudo-element grain must be display:none (no second grain).
    eng = page.evaluate("() => window.__bg.engineVisibility()")
    if eng["hasEngineClass"]:
        assert eng["display"] == "none" and eng["beforeDisplay"] == "none", eng
        assert eng["cssVar"] == "", "no second fallback grain generated with engine"
    # Fallback: one full-screen generated layer, no 96/128 repeat.
    fb = page.evaluate("() => window.__bg.grainFallback()")
    assert fb["hasEngineClass"] is False
    assert fb["grainW"] == 400 and fb["grainH"] == 400, fb
    assert fb["backgroundImage"].startswith('url("data:image/png;base64,'), fb
    assert fb["backgroundSize"] == "100% 100%" and fb["backgroundRepeat"] == "no-repeat", fb
    assert fb["display"] != "none" and fb["opacity"] != "0", fb
    pix = page.evaluate("() => window.__bg.grainFallbackPixels()")
    assert pix is not None
    frame = _decode(pix)
    assert frame.shape == (400, 400, 3)
    gray = luminance(frame)
    assert float(gray.std()) > 5.0, float(gray.std())
    for axis in ("x", "y"):
        scan = scan_periods(edge_profile(gray, axis), dpr=1.0)
        assert not scan["flagged"], (axis, scan["flagged"][:3])
    # Reload/re-init returns to engine visibility, and resize regenerates grain.
    same = page.evaluate("() => window.__bg.resizeGrain()")
    assert same["sameAfterNoResize"] is True, same
    page.set_viewport_size({"width": 440, "height": 400})
    page.wait_for_timeout(80)
    fb2 = page.evaluate("""() => {
      window.__bg.scene._syncVhsGrainFallback();
      return {w: window.__bg.scene._vhsGrainW, h: window.__bg.scene._vhsGrainH};
    }""")
    assert fb2["w"] == 440, fb2
    page.set_viewport_size({"width": 400, "height": 400})
    assert errors == []


def test_scroll_effect_toggle_has_no_global_exposure_jump(bg_page):
    page, _, errors = bg_page
    off = page.evaluate("() => window.__bg.scrollEffectStyles(false)")
    on = page.evaluate("() => window.__bg.scrollEffectStyles(true)")
    off2 = page.evaluate("() => window.__bg.scrollEffectStyles(false)")
    assert on["attr"] == "1" and off2["attr"] is None
    assert off["bgOpacity"] == on["bgOpacity"] == off2["bgOpacity"], (off, on, off2)
    assert off["bgFilter"] == on["bgFilter"] == off2["bgFilter"], (off, on, off2)
    if off["vhsOpacity"] is not None:
        assert off["vhsOpacity"] == on["vhsOpacity"] == off2["vhsOpacity"], (off, on, off2)
    assert errors == []
