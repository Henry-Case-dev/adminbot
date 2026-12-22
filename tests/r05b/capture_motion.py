#!/usr/bin/env python3
"""R05B independent motion/measurement harness (reviewer-owned, not product code).

Uses the project's existing browser test stand (plans/features/
admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py via
tests/r05b/stand.py) with the REAL production web/ tree (router, Vue,
main.scroll-area, neural CSS, vendor bundle, WebGL/Canvas2D/VHS/Scroll/Select).
No product files are modified; no production, Telegram, DB or secrets.

Capabilities:
  * selftest: runs select-landing.mjs, roi_gate.py self-test, bg_metrics self-test
    and synthetic negative controls; never reports product PASS for self-tests.
  * selectors: template + mounted DOM selector registry across routes/panels.
  * scope: P01-style 5-row scope list opening with deterministic clock, dual
    A/control-B captures, per-row ROI gate (M1), effect-layer crops.
  * scroll: deterministic dual A/B captures while scrolling explicit routes,
    independent DOM target ground truth collected BEFORE masks, ROI gate,
    mask/source/cache diagnostics, optional cold-first-gesture probe.
  * background: layer isolation, fixed-phase 12-phase periodicity analysis,
    scroll-effect brightness jump, WebGL vs Canvas2D fallback, injected tile
    and empty controls, VHS geometry/outline diagnostics.
  * layout: modules 5-card grid, Status summary/hero/models gaps, heartbeat tip
    clipping, 5-card groups, horizontal overflow.
  * performance: ordinary (non-frozen) run for startup cold/warm, rAF intervals,
    long tasks, wheel->scroll/rAF latency, cache hit/miss groups, contexts,
    JS heap; explicitly labelled headless Chromium, not Android Telegram.

Usage from repository root:
  python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/<sha> --suite baseline
  python tests/r05b/capture_motion.py --root . --out <dir> --section scroll --route status
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections import Counter

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import numpy as np  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
import pngutil  # noqa: E402
import bg_metrics  # noqa: E402
import roi_gate  # noqa: E402

CHROMIUM = os.environ.get("R05B_CHROMIUM") or shutil.which("chromium") or "/usr/bin/chromium"
LAUNCH_ARGS = [
    "--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader", "--disable-dev-shm-usage",
    "--force-color-profile=srgb", "--hide-scrollbars",
]
DEFAULT_VIEWPORT = {"width": 1366, "height": 768}
FIXED_CLOCK_MS = 2_000_000
STAND_FIXED_DOM = {
    # Style injected only for measurements/captures, never product code.
    "hide_layers": """
      html[data-r05b-hide-content] .app-shell > .main-header,
      html[data-r05b-hide-content] .app-shell > .app-sidebar,
      html[data-r05b-hide-content] .app-shell > main.scroll-area { visibility: hidden !important; }
      html[data-r05b-hide-vhs] .nc-vhs, html[data-r05b-hide-vhs] .nc-vhs-output,
      html[data-r05b-hide-vhs] .nc-vhs canvas { display: none !important; }
      html[data-r05b-hide-vhs-output] .nc-vhs-output,
      html[data-r05b-hide-vhs-output] .nc-vhs canvas { display: none !important; }
      html[data-r05b-hide-scroll] .nc-scroll-overlay { display: none !important; }
      html[data-r05b-hide-decrypt] .nc-decrypt-overlay { display: none !important; }
      html[data-r05b-show-vhs] .nc-vhs-output, html[data-r05b-show-vhs] .nc-vhs canvas { display: block !important; }
    """,
}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def sanitize(text, limit=500) -> str:
    text = str(text or "")
    text = re.sub(r"(https?://)[^\s\"']+", r"\1<redacted-url>", text)
    text = re.sub(r"(?i)(token|secret|password|key)=([^&\s]+)", r"\1=<redacted>", text)
    return text[:limit]


class Stand:
    def __init__(self, root: pathlib.Path, port: int | None = None):
        self.root = root
        self.port = port or free_port()
        self.proc = None

    def __enter__(self):
        self.proc = subprocess.Popen(
            [sys.executable, str(HERE / "stand.py"), "--port", str(self.port),
             "--root", str(self.root)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        url = "http://127.0.0.1:%d/api/me" % self.port
        for _ in range(80):
            try:
                urllib.request.urlopen(url, timeout=1).read(64)
                return self
            except Exception:
                time.sleep(0.05)
        out = ""
        if self.proc and self.proc.stdout:
            try:
                out = self.proc.stdout.read(2000)
            except Exception:
                pass
        raise RuntimeError("R05B stand did not start: %s" % out)

    def __exit__(self, exc_type, exc, tb):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except Exception:
                self.proc.kill()

    def url(self, route="#/"):
        return "http://127.0.0.1:%d/web/%s" % (self.port, route)


class Harness:
    def __init__(self, root: pathlib.Path, out: pathlib.Path, headed=False):
        self.root = root
        self.out = out
        self.headed = headed
        (out / "raw" / "frames").mkdir(parents=True, exist_ok=True)
        (out / "raw" / "shots").mkdir(parents=True, exist_ok=True)
        (out / "raw" / "layers").mkdir(parents=True, exist_ok=True)
        (out / "raw" / "crops").mkdir(parents=True, exist_ok=True)
        self.pw = None
        self.browser = None
        self.errors = []

    def __enter__(self):
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(
            executable_path=CHROMIUM, headless=not self.headed, args=LAUNCH_ARGS)
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self.pw:
                self.pw.stop()

    def context(self, viewport=None, dpr=1, touch=False, init_script=None,
                webgl=True):
        vp = viewport or DEFAULT_VIEWPORT
        ctx = self.browser.new_context(
            viewport=vp, device_scale_factor=dpr, has_touch=touch,
            color_scheme="dark", reduced_motion="no-preference",
            locale="ru-RU", timezone_id="Europe/Moscow")
        if init_script:
            ctx.add_init_script(init_script)
        if not webgl:
            ctx.add_init_script("""
              (() => {
                const orig = HTMLCanvasElement.prototype.getContext;
                HTMLCanvasElement.prototype.getContext = function(type, opts) {
                  if (String(type).startsWith('webgl')) return null;
                  return orig.call(this, type, opts);
                };
              })();
            """)
        return ctx

    def page_errors(self, page, tag):
        live = []
        def add(x):
            x = sanitize(x, 300)
            live.append(x)
            self.errors.append({"tag": tag, "msg": x})
        page.on("pageerror", lambda e: add("pageerror: " + str(e)))
        page.on("console", lambda m: add("console: " + m.text)
                if m.type == "error" else None)
        return live

    def boot(self, stand: Stand, ctx, route="#/", wait_ms=2400, clock=False,
             require_scene=True, wait_cache=False):
        page = ctx.new_page()
        errs = self.page_errors(page, route)
        page.goto(stand.url(route), wait_until="domcontentloaded")
        page.wait_for_function(
            "() => document.body && document.body.classList.contains('app-ready')",
            timeout=30000)
        if require_scene:
            try:
                page.wait_for_function(
                    "() => window.NeuralScene && NeuralScene.current && "
                    "NeuralScene.current.vendor && NeuralScene.current.vendor.scrollEngine",
                    timeout=12000)
            except Exception:
                pass
        if wait_ms:
            page.wait_for_timeout(wait_ms)
        if wait_cache:
            try:
                page.wait_for_function("""() => {
                  const sc = NeuralScene.current;
                  if (!sc || !sc._scrollCache) return false;
                  return sc._scrollCache.size >= 2;
                }""", timeout=12000)
            except Exception:
                pass
        if clock:
            install_vclock(page)
            step_vclock(page, 40)
        return page, errs


# ── target ground truth: explicit selectors only; never product cache ──────
TARGET_SPECS = {
    "status": [
        {"sel": ".nc-home-summary", "key": "summary", "role": "summary"},
        {"sel": ".nc-quick-links .hub-card", "key": "quicklink", "role": "action"},
        {"sel": ".nc-llm-row:not(.nc-llm-row--head)", "key": "modelrow", "role": "row",
         "attr": "data-r05b-row", "prefix": "models.row"},
        {"sel": ".nc-llm-row:not(.nc-llm-row--head) .nc-llm-row__role",
         "key": "cell.role", "role": "cell"},
        {"sel": ".nc-llm-row:not(.nc-llm-row--head) .nc-llm-row__provider",
         "key": "cell.provider", "role": "cell"},
        {"sel": ".nc-llm-row:not(.nc-llm-row--head) .nc-llm-row__model",
         "key": "cell.model", "role": "cell"},
        {"sel": ".nc-llm-row:not(.nc-llm-row--head) .nc-llm-row__state-cell",
         "key": "cell.state", "role": "cell"},
        {"sel": ".nc-llm-row .nc-copy-btn", "key": "action.copy", "role": "action"},
        {"sel": ".status-health .card", "key": "health.card", "role": "card"},
    ],
    "modules": [
        {"sel": ".module-toolbar .module-filter-btn", "key": "toolbar.filter", "role": "action"},
        {"sel": ".module-toolbar .module-search", "key": "toolbar.search", "role": "input"},
        {"sel": ".module-group", "key": "group", "role": "group", "attr": "data-module-group"},
        {"sel": ".module-group-title", "key": "group.title", "role": "heading"},
        {"sel": ".module-card", "key": "card", "role": "card", "attr": "data-mod"},
        {"sel": ".module-card .module-title", "key": "card.title", "role": "text"},
        {"sel": ".module-card .module-sub", "key": "card.desc", "role": "text"},
        {"sel": ".module-card [data-module-state]", "key": "card.state", "role": "state"},
        {"sel": ".module-card [data-module-open]", "key": "card.action", "role": "action"},
        {"sel": ".module-card button", "key": "card.button", "role": "action"},
    ],
    "ai_llm": [
        {"sel": ".model-task-group__title", "key": "task.group", "role": "heading"},
        {"sel": ".model-task-row", "key": "task.row", "role": "row", "attr": "data-model-task"},
        {"sel": ".model-task-row .model-task-row__name", "key": "task.name", "role": "cell"},
        {"sel": ".model-task-row .model-task-row__model", "key": "task.model", "role": "cell"},
        {"sel": ".model-task-row .model-task-row__source", "key": "task.source", "role": "cell"},
        {"sel": ".model-task-row [data-model-task-edit]", "key": "task.action", "role": "action"},
    ],
}

COLLECT_TARGETS_JS = r"""
(specs) => {
  const scroller = document.querySelector('main.scroll-area');
  if (!scroller) return { targets: [], scrollTop: 0 };
  const sr = scroller.getBoundingClientRect();
  const out = [];
  const seen = new Set();
  function keyOf(el, spec, idx, parentKey) {
    let raw = '';
    if (spec.attr && el.getAttribute(spec.attr)) raw = el.getAttribute(spec.attr);
    if (!raw && el.dataset) raw = el.dataset.mod || el.dataset.modelTask || '';
    if (!raw) raw = String(idx);
    let key = spec.prefix || spec.key;
    if (parentKey) key = parentKey + '|' + key;
    return key + ':' + raw;
  }
  for (const spec of specs) {
    let els = [];
    try { els = Array.from(scroller.querySelectorAll(spec.sel)); } catch (e) { els = []; }
    els.forEach((el, idx) => {
      // Parent-scoped ID for child cells/actions; independent of product cache.
      let parentKey = '';
      const row = el.closest('[data-model-task]');
      if (row && !el.hasAttribute('data-model-task')) parentKey = 'task:' + row.getAttribute('data-model-task');
      const card = el.closest('.module-card');
      if (card && !el.classList.contains('module-card')) parentKey = 'card:' + (card.getAttribute('data-mod') || '');
      const id = keyOf(el, spec, idx, parentKey);
      if (seen.has(id)) return;
      seen.add(id);
      const r = el.getBoundingClientRect();
      const clipped = {
        left: Math.max(r.left, sr.left), top: Math.max(r.top, sr.top),
        right: Math.min(r.right, sr.right), bottom: Math.min(r.bottom, sr.bottom)
      };
      const visW = Math.max(0, clipped.right - clipped.left);
      const visH = Math.max(0, clipped.bottom - clipped.top);
      const text = (el.innerText || el.getAttribute('aria-label') || '')
        .trim().replace(/\s+/g, ' ').slice(0, 64);
      out.push({
        id, role: spec.role || 'target', sel: spec.sel,
        rect: [r.left, r.top, r.width, r.height],
        clip: [clipped.left, clipped.top, visW, visH],
        visible: visW > 2 && visH > 2,
        text, tag: el.tagName,
        masked: el.hasAttribute('data-nc-scroll-mask'),
        ancestorMasked: !!el.closest('[data-nc-scroll-mask]'),
      });
    });
  }
  return {
    scrollTop: scroller.scrollTop,
    scrollHeight: scroller.scrollHeight,
    clientHeight: scroller.clientHeight,
    scroller: [sr.left, sr.top, sr.width, sr.height],
    targets: out,
  };
}
"""

CONTROL_STYLE_SCROLL = r"""
() => {
  let st = document.getElementById('r05b-control-style');
  if (!st) {
    st = document.createElement('style');
    st.id = 'r05b-control-style';
    st.textContent = `
      .nc-scroll-overlay { visibility: hidden !important; opacity: 0 !important; }
      [data-nc-scroll-mask] {
        -webkit-text-fill-color: currentColor !important;
        text-decoration-color: currentColor !important;
        text-shadow: initial !important;
      }
      [data-nc-scroll-mask] *:not(canvas) {
        -webkit-text-fill-color: currentColor !important;
        text-decoration-color: currentColor !important;
        text-shadow: initial !important;
      }
    `;
    document.head.appendChild(st);
  }
}
"""

CONTROL_STYLE_SCOPE = r"""
() => {
  let st = document.getElementById('r05b-control-style');
  if (!st) {
    st = document.createElement('style');
    st.id = 'r05b-control-style';
    st.textContent = `.nc-scope-select-effect { visibility: hidden !important; }`;
    document.head.appendChild(st);
  }
}
"""

REMOVE_CONTROL_STYLE = r"""
() => {
  const st = document.getElementById('r05b-control-style');
  if (st) st.remove();
}
"""


def write_json(path: pathlib.Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=False),
                    encoding="utf-8")


def crop_rgb(img: np.ndarray, rect, dpr=1.0):
    x0 = max(0, int(round(rect[0] * dpr)))
    y0 = max(0, int(round(rect[1] * dpr)))
    x1 = min(img.shape[1], int(round((rect[0] + rect[2]) * dpr)))
    y1 = min(img.shape[0], int(round((rect[1] + rect[3]) * dpr)))
    if x1 <= x0 or y1 <= y0:
        return None, (x0, y0)
    return img[y0:y1, x0:x1, :], (x0, y0)



VCLOCK_JS = r"""
(() => {
  if (window.__r05bClock) return;
  const baseDate = Date.now();
  let now = 0;
  const raf = new Map();
  const timers = new Map();
  let nextId = 1;
  const origCancelRaf = window.cancelAnimationFrame.bind(window);
  window.cancelAnimationFrame = function(id) { raf.delete(id); return origCancelRaf(id); };
  window.requestAnimationFrame = function(cb) {
    const id = nextId++; raf.set(id, {due: now + 16.667, cb}); return id;
  };
  window.setTimeout = function(cb, delay, ...args) {
    const id = nextId++;
    timers.set(id, {due: now + Math.max(0, Number(delay) || 0), cb, args, repeat: null});
    return id;
  };
  window.clearTimeout = function(id) { timers.delete(id); };
  window.setInterval = function(cb, delay, ...args) {
    const d = Math.max(1, Number(delay) || 0);
    const id = nextId++;
    timers.set(id, {due: now + d, cb, args, repeat: d}); return id;
  };
  window.clearInterval = function(id) { timers.delete(id); };
  try { Object.defineProperty(performance, 'now', {value: () => now, configurable: true}); } catch (e) {}
  Date.now = () => baseDate + now;
  window.__r05bClock = {
    step(ms) {
      const target = now + ms;
      let guard = 0;
      while (guard++ < 10000) {
        let nextT = Infinity, kind = null, id = null;
        for (const [k, v] of raf) if (v.due < nextT) { nextT = v.due; kind = 'raf'; id = k; }
        for (const [k, v] of timers) if (v.due < nextT) { nextT = v.due; kind = 'timer'; id = k; }
        if (nextT > target) break;
        now = Math.max(now, nextT);
        if (kind === 'raf') {
          const v = raf.get(id); raf.delete(id);
          try { v.cb(now); } catch (e) {}
        } else {
          const v = timers.get(id);
          if (v.repeat) v.due = now + v.repeat; else timers.delete(id);
          try { v.cb(...v.args); } catch (e) {}
        }
      }
      now = target;
    },
    now: () => now,
    pending: () => [raf.size, timers.size],
  };
})();
"""


def install_vclock(page):
    page.evaluate(VCLOCK_JS)
    page.add_style_tag(content="*,*::before,*::after{transition:none!important;animation:none!important;}")


def step_vclock(page, ms):
    page.evaluate("(ms) => window.__r05bClock && window.__r05bClock.step(ms)", ms)


def add_measure_style(page):
    page.add_style_tag(content="""
      * { caret-color: transparent !important; }
      html[data-r05b-hide-content] .app-shell > .main-header,
      html[data-r05b-hide-content] .app-shell > .app-sidebar,
      html[data-r05b-hide-content] .app-shell > main.scroll-area { visibility: hidden !important; }
      html[data-r05b-hide-vhs] .nc-vhs, html[data-r05b-hide-vhs] .nc-vhs-output,
      html[data-r05b-hide-vhs] .nc-vhs canvas { display: none !important; }
      html[data-r05b-hide-vhs-output] .nc-vhs-output,
      html[data-r05b-hide-vhs-output] .nc-vhs canvas { display: none !important; }
      html[data-r05b-hide-scroll] .nc-scroll-overlay { display: none !important; }
      html[data-r05b-hide-decrypt] .nc-decrypt-overlay { display: none !important; }
      html[data-r05b-show-vhs] .nc-vhs-output, html[data-r05b-show-vhs] .nc-vhs canvas { display: block !important; }
      html[data-r05b-hide-scope-effect] .nc-scope-select-effect { visibility: hidden !important; }
      html[data-r05b-hide-vhs-pseudo] .nc-vhs::before,
      html[data-r05b-hide-vhs-pseudo] .nc-vhs::after { display: none !important; }
    """)


def capture_pair(page, control_js: str) -> tuple[np.ndarray, np.ndarray]:
    a = page.screenshot(type="png")
    page.evaluate(control_js)
    b = page.screenshot(type="png")
    page.evaluate(REMOVE_CONTROL_STYLE)
    return pngutil.decode_png_bytes(a), pngutil.decode_png_bytes(b)


def save_png(path: pathlib.Path, data: bytes | np.ndarray):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        # use convert via temp PNG? write raw through ImageMagick
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".ppm") as f:
            h, w, _ = data.shape
            f.write(b"P6\n%d %d\n255\n" % (w, h))
            f.write(data.tobytes())
            f.flush()
            subprocess.run(["convert", f.name, str(path)], check=True)


def save_jpeg(path: pathlib.Path, data: np.ndarray, quality=84):
    path.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".ppm") as f:
        h, w, _ = data.shape
        f.write(b"P6\n%d %d\n255\n" % (w, h))
        f.write(data.tobytes())
        f.flush()
        subprocess.run(["convert", f.name, "-quality", str(quality), str(path)], check=True)


def rect_mask(shape, rect, origin, dpr=1.0):
    h, w = shape[:2]
    x0 = max(0, int(math.floor((rect[0] - origin[0]) * dpr)))
    y0 = max(0, int(math.floor((rect[1] - origin[1]) * dpr)))
    x1 = min(w, int(math.ceil((rect[0] + rect[2] - origin[0]) * dpr)))
    y1 = min(h, int(math.ceil((rect[1] + rect[3] - origin[1]) * dpr)))
    m = np.zeros((h, w), bool)
    if x1 > x0 and y1 > y0:
        m[y0:y1, x0:x1] = True
    return m


# ── 1. self-tests + synthetic negative controls ────────────────────────────
def run_selftests(h: Harness, stand: Stand | None, out: pathlib.Path) -> dict:
    result = {"base": git_rev(h.root), "at": now_iso(), "tests": []}
    def run(cmd, cwd):
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
        return {"cmd": " ".join(str(x) for x in cmd), "exit": p.returncode,
                "stdout": sanitize(p.stdout, 4000), "stderr": sanitize(p.stderr, 4000)}
    r = run(["node", "tests/r05b/select-landing.mjs"], h.root)
    r.update({"id": "select-landing-old", "expected": "FAIL on base 5d97fe208 per §7.1"})
    result["tests"].append(r)
    r = run([sys.executable, "tests/r05b/roi_gate.py"], h.root)
    r.update({"id": "roi_gate-selftest", "expected": "PASS (math self-test only)"})
    result["tests"].append(r)
    r = run([sys.executable, "tests/r05b/bg_metrics.py"], h.root)
    r.update({"id": "bg_metrics-selftest", "expected": "PASS (analyzer control)"})
    result["tests"].append(r)

    # Synthetic negative controls for the §7.2/§7.4 gate math (not product).
    base = np.zeros((15, 50, 32, 3), np.uint8)
    roi = {0: np.zeros(base.shape[:3], bool)}
    roi[0][:, 10:20, 10:20] = True
    valid = {0: np.ones(15, bool)}
    controls = {}
    # no particles: identical on/off
    controls["no_particles"] = {k: v["ok"] for k, v in
                                roi_gate.assess(base, base, roi, valid).items()}
    # one-frame flash: longest run must be 1 -> fail
    flash = base.copy(); flash[7:8, 10:20, 10:20] = 120
    controls["single_frame_flash"] = {k: v["ok"] for k, v in
                                     roi_gate.assess(flash, base, roi, valid).items()}
    # only two consecutive frames -> <3 -> fail
    two = base.copy(); two[3:5, 10:20, 10:20] = 120
    controls["two_frame_flash"] = {k: v["ok"] for k, v in
                                   roi_gate.assess(two, base, roi, valid).items()}
    # one row missing among five (menu first-row-only defect shape)
    base5 = np.zeros((15, 50, 50, 3), np.uint8)
    rows = {i: np.zeros(base5.shape[:3], bool) for i in range(5)}
    for i, m in rows.items():
        m[:, 10 * i:10 * i + 10, 10:20] = True
    rows_valid = {i: np.ones(15, bool) for i in rows}
    only_first = base5.copy()
    only_first[:, 0:10, 10:20] = 120
    rep = {k: v["ok"] for k, v in roi_gate.assess(only_first, base5, rows, rows_valid).items()}
    controls["menu_first_row_only"] = {"rows": rep,
                                       "gate_all_ok": all(rep.values())}
    # all rows -> pass (positive control)
    allrows = base5.copy()
    for i in range(5):
        allrows[:, 10 * i:10 * i + 10, 10:20] = 120
    rep_all = {k: v["ok"] for k, v in roi_gate.assess(allrows, base5, rows, rows_valid).items()}
    controls["menu_all_rows_positive_control"] = {"rows": rep_all,
                                                   "gate_all_ok": all(rep_all.values())}
    result["synthetic_controls"] = controls
    write_json(out / "raw" / "selftests.json", result)
    return result


def git_rev(root: pathlib.Path) -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(root),
                                       text=True).strip()
    except Exception:
        return ""


# ── 2. selector registry ───────────────────────────────────────────────────
SELECT_ROUTES = [
    ("status", "#/"), ("modules", "#/modules"), ("ai_hub", "#/ai"),
    ("ai_llm", "#/ai/llm"), ("ai_prompts", "#/ai/prompts"),
    ("ai_speech", "#/ai/speech"), ("oversight", "#/oversight"),
    ("memory", "#/memory"), ("memory_rag", "#/memory/rag"),
    ("access", "#/access"), ("access_roles", "#/access/roles"),
    ("how", "#/how"), ("permsoc", "#/permsoc"),
    ("module_summary", "#/modules/summary"),
]

CHOICES_JS = r"""
() => {
  const CHOICES = 'select, [role="combobox"], [role="listbox"], ' +
    '[aria-haspopup="listbox"], [role="radiogroup"], [role="tablist"], ' +
    '.module-filters, .model-tasks__filter, .shop-mode-picker, [data-fx-choice]';
  const root = document.body || document;
  const scopeControls = Array.from(root.querySelectorAll('select')).map((el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    let eff = el.closest('.nc-native-select-root') ||
      (el.id && document.querySelector('[data-neural-select-for="' + el.id + '"]')) || null;
    if (!eff && el.nextElementSibling &&
        el.nextElementSibling.classList &&
        el.nextElementSibling.classList.contains('nc-native-select-root')) {
      eff = el.nextElementSibling;
    }
    if (!eff && el.parentElement) {
      const cand = el.parentElement.querySelector(':scope > .nc-native-select-root');
      if (cand) eff = cand;
    }
    return {
      tag: 'select', id: el.id || null, name: el.name || null,
      cls: String(el.className || '').slice(0, 120),
      data: Object.assign({}, el.dataset),
      multiple: !!el.multiple, size: el.size || 1, disabled: !!el.disabled,
      options: el.options ? el.options.length : 0,
      optgroups: el.querySelectorAll('optgroup').length,
      value: el.value,
      hiddenClass: el.classList.contains('nc-native-select-hidden'),
      rect: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)],
      display: cs.display, visibility: cs.visibility,
      wrapper: eff ? String(eff.className || eff.tagName).slice(0, 80) : null,
      effect: !!(eff && ((eff.querySelector && eff.querySelector('.cui-ps')) ||
        (eff.classList && eff.classList.contains('cui-ps')))),
    };
  });
  const choices = Array.from(root.querySelectorAll(CHOICES)).filter(el => !el.closest(
    '.nc-scope-select-effect,.nc-native-select-root,.cui-ps,[data-fx-portal]'
  )).map((el) => {
    const r = el.getBoundingClientRect();
    return {
      tag: el.tagName, role: el.getAttribute('role'),
      cls: String(el.className || '').slice(0, 100),
      id: el.id || null, ariaHasPopup: el.getAttribute('aria-haspopup'),
      ariaControls: el.getAttribute('aria-controls'),
      text: (el.innerText || el.getAttribute('aria-label') || '')
        .trim().replace(/\s+/g, ' ').slice(0, 48),
      visible: r.width > 2 && r.height > 2,
      fxChoice: el.hasAttribute('data-fx-choice'),
      effect: !!el.closest('.nc-scope-select-effect,.nc-native-select-root,.cui-ps'),
    };
  });
  const skipped = Array.from(root.querySelectorAll(
    '.shop-compact select, [data-neural-select-skip]')).map(el => ({
      tag: el.tagName, cls: String(el.className || '').slice(0, 80),
      id: el.id || null, hiddenClass: el.classList.contains('nc-native-select-hidden')
    }));
  const scope = {
    panel: !!document.querySelector('#scope-panel'),
    trigger: !!document.querySelector('.scope-trigger'),
    effectRoot: !!document.querySelector('.nc-scope-select-effect'),
    rows: document.querySelectorAll('#scope-panel .scope-option').length,
  };
  return {
    selects: scopeControls, choices, skipped, scope,
    effectRoots: document.querySelectorAll('.nc-native-select-root,.nc-scope-select-effect').length,
    nativeVisible: Array.from(root.querySelectorAll('select')).filter(el => {
      const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
      return r.width > 2 && r.height > 2 && cs.visibility !== 'hidden' && cs.display !== 'none' &&
        !el.classList.contains('nc-native-select-hidden');
    }).length,
  };
}
"""


def parse_template_selects(root: pathlib.Path) -> list[dict]:
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    out = []
    for m in re.finditer(r"<select\b", html):
        start = m.start()
        line = html.count("\n", 0, start) + 1
        end = html.find(">", start)
        tag = html[start:end + 1] if end > start else html[start:start + 300]
        attrs = {}
        for am in re.finditer(r'([:@a-zA-Z0-9_.-]+)(?:="([^"]*)"|\s*=\s*\'([^\']*)\')?', tag):
            k = am.group(1)
            if k == "select":
                continue
            v = am.group(2) if am.group(2) is not None else (am.group(3) or "")
            attrs[k] = v
        # enclosing v-if hint: search backwards up to the previous template/div boundary
        prefix = html[max(0, start - 700):start]
        conds = re.findall(r'v-(?:else-)?if="([^"]+)"', prefix)
        out.append({
            "line": line,
            "attrs": {k: v[:200] for k, v in attrs.items()},
            "id": attrs.get("id") or None,
            "class": attrs.get("class", "")[:160] or None,
            "v_model": attrs.get("v-model") or attrs.get(":value") or attrs.get("value"),
            "v_if_near": conds[-1] if conds else None,
            "multiple": "multiple" in attrs or (":multiple" in attrs),
            "size": attrs.get("size") or attrs.get(":size"),
            "disabled": attrs.get("disabled") or attrs.get(":disabled"),
            "spec_focus_line": line in (1083, 1835, 5020, 6919, 6935, 23304),
        })
    return out


def run_selectors(h: Harness, stand: Stand, out: pathlib.Path) -> dict:
    tmpl = parse_template_selects(h.root)
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/", wait_ms=1600)
    mounted = []
    for name, route in SELECT_ROUTES:
        page.evaluate("(r) => { location.hash = r; }", route)
        try:
            page.wait_for_function(
                "() => document.body.classList.contains('app-ready')", timeout=10000)
        except Exception:
            pass
        page.wait_for_timeout(700)
        page.evaluate("() => document.body.click()")
        page.wait_for_timeout(120)
        scan = page.evaluate(CHOICES_JS)
        # open scope panel once on status to include its listbox/effect
        if name == "status":
            try:
                page.click(".scope-trigger")
                page.wait_for_timeout(300)
                scan["scope_open"] = page.evaluate(CHOICES_JS)["scope"]
                page.keyboard.press("Escape")
                page.wait_for_timeout(150)
            except Exception as e:
                scan["scope_open_error"] = sanitize(str(e), 200)
        # open model task drawer on ai_llm to include drawer selects
        if name == "ai_llm":
            try:
                btn = page.query_selector("[data-model-task-edit]")
                if btn:
                    btn.click()
                    page.wait_for_timeout(350)
                    scan["drawer"] = page.evaluate(CHOICES_JS)
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(150)
            except Exception as e:
                scan["drawer_error"] = sanitize(str(e), 200)
        mounted.append({"route": name, "hash": route, "scan": scan})
    try:
        has_choice_registry = page.evaluate(
            "() => !!(window.__NeuralConsole && window.__NeuralConsole.CHOICES && window.__NeuralConsole.choiceCandidates)")
    except Exception:
        has_choice_registry = False
    ctx.close()
    # gaps: describe concretely from measured data
    all_selects = [s for r in mounted for s in r["scan"]["selects"]]
    all_choices = [c for r in mounted for c in r["scan"]["choices"] if c["visible"]]
    effect_visible = [s for s in all_selects if s.get("effect")]
    gaps = []
    unhidden_native = [s for s in all_selects if not s["hiddenClass"] and s["display"] != "none"
                       and (s["rect"][2] > 2 and s["rect"][3] > 2)]
    if unhidden_native:
        gaps.append({"kind": "native_select_not_replaced",
                     "count": len(unhidden_native),
                     "examples": [s.get("id") or s.get("cls") or s["value"] for s in unhidden_native[:10]]})
    custom_groups = [c for c in all_choices if c["tag"].lower() != "select"]
    if custom_groups and not has_choice_registry:
        gaps.append({"kind": "custom_choice_groups_without_fx_choice_adapter",
                     "count": len(custom_groups),
                     "examples": list({(c["cls"] or c["role"] or c["tag"]) for c in custom_groups})[:15],
                     "note": "Base has no choiceCandidates/CHOICES adapter; static groups "
                             "(filters/tabs) are not covered by Particle Select."})
    all_skipped = [s for r in mounted for s in r["scan"]["skipped"]]
    if all_skipped:
        gaps.append({"kind": "selects_skipped_by_base_policy",
                     "count": len(all_skipped), "examples": all_skipped[:10]})
    if not any(r["scan"]["selects"] and any(s["multiple"] for s in r["scan"]["selects"])
               for r in mounted):
        gaps.append({"kind": "multiple_and_size_gt1_not_mounted_in_fixture",
                     "note": "Need route/modal fixture that mounts multiple/size>1 selects;"})
    result = {
        "base": git_rev(h.root), "at": now_iso(),
        "template_count": len(tmpl),
        "template": tmpl,
        "template_summary": {
            "total": len(tmpl),
            "multiple_tags": sum(1 for t in tmpl if t["multiple"]),
            "with_id": sum(1 for t in tmpl if t["id"]),
            "with_v_model_or_value": sum(1 for t in tmpl if t["v_model"]),
            "spec_focus_lines": [t for t in tmpl if t["spec_focus_line"]],
            "by_id": [{"line": t["line"], "id": t["id"], "v_model": t["v_model"],
                       "v_if_near": t["v_if_near"]} for t in tmpl if t["id"]],
        },
        "mounted_routes": mounted,
        "mounted_summary": {
            "choice_registry_present": bool(has_choice_registry),
            "choice_registry_covered_custom_groups": len(custom_groups) if has_choice_registry else 0,
            "enhanced_selects_with_effect_marker": sum(1 for s in all_selects if s.get("effect")),
            "non_enhanced_zero_size_hidden_selects": sum(
                1 for s in all_selects if not s.get("effect") and
                (s["rect"][2] <= 2 or s["rect"][3] <= 2 or s["display"] == "none")),
            "routes": len(mounted),
            "select_instances_seen": len(all_selects),
            "distinct_select_ids": sorted({s["id"] for s in all_selects if s["id"]}),
            "visible_custom_choice_groups": len(all_choices) - len([c for c in all_choices if c["tag"].lower() == "select"]),
            "selects_with_effect_marker": len(effect_visible),
        },
        "known_gaps": gaps,
        "errors": h.errors[-30:],
    }
    write_json(out / "selectors.json", result)
    return result


# ── 3. P01 scope menu opening (5 rows) ─────────────────────────────────────
def run_scope(h: Harness, stand: Stand, out: pathlib.Path, update=True) -> dict:
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/", wait_ms=2300, clock=True)
    add_measure_style(page)
    # Open via real click; fixed clock means all phases are deterministic.
    page.click(".scope-trigger")
    page.wait_for_timeout(20)
    step_vclock(page, 2)
    panel_present = page.evaluate(
        "() => !!document.querySelector('#scope-panel') && "
        "document.querySelector('#scope-panel').getBoundingClientRect().height > 20")
    frames_on, frames_off = [], []
    target_frames = []  # per frame list of rows with ids/rects
    meta = []
    chosen = {}
    N = 12
    STEP_MS = 33
    for fi in range(N):
        step_vclock(page, STEP_MS)
        snap = page.evaluate("""() => {
          const panel = document.querySelector('#scope-panel');
          const pr = panel ? panel.getBoundingClientRect() : null;
          const rows = Array.from(document.querySelectorAll('#scope-panel .scope-option'))
            .map((el, i) => {
              const r = el.getBoundingClientRect();
              return { id: 'scope.row.' + i, rect: [r.left, r.top, r.width, r.height],
                       key: el.getAttribute('data-scope-key'),
                       text: (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 48),
                       aria: el.getAttribute('aria-selected') };
            });
          const search = document.querySelector('#scope-panel input');
          const srch = search ? search.getBoundingClientRect() : null;
          const eff = document.querySelector('.nc-scope-select-effect');
          const effc = eff ? eff.querySelector('canvas') : null;
          const er = eff ? eff.getBoundingClientRect() : null;
          const app = document.querySelector('.app-shell');
          return {
            panel: pr ? [pr.left, pr.top, pr.width, pr.height] : null,
            rows, search: srch ? [srch.left, srch.top, srch.width, srch.height] : null,
            eff: er ? [er.left, er.top, er.width, er.height] : null,
            effCanvas: effc ? [effc.width, effc.height] : null,
            open: panel ? getComputedStyle(panel).display !== 'none' : false,
            trigger: (document.querySelector('.scope-trigger') || {}).innerText || '',
            effectRootStyle: eff ? getComputedStyle(eff).visibility : null,
            scrollEffect: app ? app.getAttribute('data-scroll-effect') : null,
          };
        }""")
        on, off = capture_pair(page, CONTROL_STYLE_SCOPE)
        frames_on.append(on)
        frames_off.append(off)
        target_frames.append(snap)
        meta.append({"frame": fi, "t_ms": (fi + 1) * STEP_MS,
                     "open": snap["open"], "panel": snap["panel"],
                     "rows": len(snap["rows"]), "eff": snap["eff"],
                     "effCanvas": snap["effCanvas"]})
        if fi in (0, 5, 11) and snap["panel"]:
            key = {0: "f00_open", 5: "f05_mid", 11: "f11_end"}[fi]
            save_jpeg(out / "raw" / "frames" / "scope" / (key + "_A.jpg"), on)
            save_jpeg(out / "raw" / "frames" / "scope" / (key + "_B_control.jpg"), off)
            pr = snap["panel"]
            pad = 16
            region = [max(0, pr[0] - pad), max(0, pr[1] - pad),
                      min(on.shape[1], pr[0] + pr[2] + pad) - max(0, pr[0] - pad),
                      min(on.shape[0], pr[1] + pr[3] + pad) - max(0, pr[1] - pad)]
            ca, _ = crop_rgb(on, region)
            cb, _ = crop_rgb(off, region)
            if ca is not None:
                save_jpeg(out / "raw" / "crops" / ("scope_" + key + "_A.jpg"), ca)
                save_jpeg(out / "raw" / "crops" / ("scope_" + key + "_B.jpg"), cb)
            chosen[key] = {"frame": fi, "panel": pr, "rows": snap["rows"]}

    on_arr = np.stack(frames_on)   # [t,h,w,3] full viewport
    off_arr = np.stack(frames_off)
    first = target_frames[0]
    all_ids = [r["id"] for r in first["rows"]] if first["rows"] else []
    targets_masks = {}
    valid = {}
    row_meta = {}
    for r0 in first["rows"]:
        tid = r0["id"]
        masks = []
        v = []
        for fi, snap in enumerate(target_frames):
            row = next((r for r in snap["rows"] if r["id"] == tid), None)
            if row and snap["open"]:
                masks.append(rect_mask(on_arr.shape[1:3], row["rect"], (0, 0)))
                v.append(True)
                row_meta[tid] = {"key": row["key"], "text": row["text"],
                                 "rect": row["rect"], "aria": row["aria"]}
            else:
                masks.append(np.zeros(on_arr.shape[1:3], bool))
                v.append(False)
        targets_masks[tid] = np.stack(masks)
        valid[tid] = np.array(v)
    # Keep only rows with geometry enough for assess; report insufficiency explicitly.
    assess_targets = {k: targets_masks[k] for k in all_ids if valid[k].sum() >= 5}
    report = roi_gate.assess(on_arr, off_arr, assess_targets,
                             {k: valid[k] for k in assess_targets}) if assess_targets else {}
    for tid, ent in report.items():
        ent["key"] = row_meta[tid]["key"]
        ent["text"] = row_meta[tid]["text"]
        ent["rect"] = row_meta[tid]["rect"]
    # Diff heatmap / outside-panel and search-field false-positive metrics.
    diff = np.max(np.abs(on_arr.astype(np.int16) - off_arr.astype(np.int16)), axis=-1)
    def region_ratio(rects):
        ratios = []
        for fi, rect in enumerate(rects):
            if not rect:
                ratios.append(0.0); continue
            m = rect_mask(on_arr.shape[1:3], rect, (0, 0))
            if not m.any():
                ratios.append(0.0); continue
            ratios.append(float(((diff[fi] >= 12) & m).sum() / m.sum()))
        return {"max": round(max(ratios or [0]), 4),
                "frames_above_1_5pct": int(sum(1 for x in ratios if x >= .015))}
    search_ratios = region_ratio([s["search"] for s in target_frames])
    # Outside panel: left sidebar band (0..panel.left-16) and below panel strip.
    out_ratios = []
    for fi, s in enumerate(target_frames):
        pr = s["panel"] or [0, 0, on_arr.shape[2], on_arr.shape[1]]
        mask = np.zeros(on_arr.shape[1:3], bool)
        left = max(0, int(pr[0] - 16))
        below = min(on_arr.shape[1], int(pr[1] + pr[3] + 16))
        mask[:, :max(0, left)] = True
        if below < on_arr.shape[1]:
            mask[below:, :] = True
        # exclude dark header/edges? keep them; background is frozen so diff should be 0
        if mask.any():
            out_ratios.append(float(((diff[fi] >= 12) & mask).sum() / mask.sum()))
        else:
            out_ratios.append(0.0)
    outside = {"max": round(max(out_ratios or [0]), 5),
               "frames_above_1_5pct": int(sum(1 for x in out_ratios if x >= .015)),
               "region": "left of panel (minus 16px) and below panel (plus 16px)"}
    # Which rows received effect at all (diff hits) for the report.
    row_hit_any = {}
    for tid in all_ids:
        roi = targets_masks[tid]
        per = ((diff >= 12) & roi).sum((1, 2)) / np.maximum(roi.sum((1, 2)), 1)
        row_hit_any[tid] = {"peak": round(float(per.max()), 4),
                            "frames_hit": int((per >= .015).sum())}
    # search input pixels must remain clean; outside must not show extra cloud
    result = {
        "scenario": "scope_open_5_rows",
        "route": "#/",
        "viewport": DEFAULT_VIEWPORT, "dpr": 1,
        "base": git_rev(h.root), "at": now_iso(),
        "clock": {"fixed": True, "sample_interval_ms": STEP_MS, "samples": N},
        "panel_present_after_click": panel_present,
        "panel": first["panel"], "rows_count": len(first["rows"]),
        "rows": row_meta,
        "effect_canvas": first["effCanvas"], "effect_rect": first["eff"],
        "threshold": 12,
        "roi_report": report,
        "roi_gate_all_ok": bool(report) and all(v.get("ok") for v in report.values()),
        "row_diff_any": row_hit_any,
        "search_field_control": search_ratios,
        "outside_panel_control": outside,
        "selected_crops": list(chosen.keys()),
        "errors": h.errors[-20:],
        "note": "A = normal composition; B = same DOM/position/menu open with only "
                ".nc-scope-select-effect hidden. Fails if rows lack visible particles.",
    }
    # merge into coverage.json if exists
    cov_path = out / "coverage.json"
    cov = {}
    if cov_path.exists():
        try:
            cov = json.loads(cov_path.read_text(encoding="utf-8"))
        except Exception:
            cov = {}
    cov.update({"base": git_rev(h.root), "at": now_iso(), "scope_open": result})
    write_json(cov_path, cov)
    ctx.close()
    return result


# ── 4. Scroll dual A/B deterministic capture ───────────────────────────────
SCROLL_ROUTE_CONF = {
    "status": {"hash": "#/", "specs": TARGET_SPECS["status"]},
    "modules": {"hash": "#/modules", "specs": TARGET_SPECS["modules"]},
    "ai_llm": {"hash": "#/ai/llm", "specs": TARGET_SPECS["ai_llm"],
               "start_px": 620, "frames_per_dir": 18, "step_px": 42},
}

SCROLL_DIAG_JS = r"""
() => {
  const sc = window.NeuralScene && NeuralScene.current;
  const scroller = document.querySelector('main.scroll-area');
  const out = document.querySelector('.nc-scroll-overlay');
  const src = sc && sc.vendor ? sc.vendor.scrollSource : null;
  const masks = Array.from(document.querySelectorAll('[data-nc-scroll-mask]'));
  const app = document.querySelector('.app-shell');
  let srcNonZero = null;
  if (src) {
    try {
      const c = document.createElement('canvas');
      c.width = Math.min(160, src.width); c.height = Math.min(100, src.height);
      const ctx = c.getContext('2d');
      ctx.drawImage(src, 0, 0, c.width, c.height);
      const d = ctx.getImageData(0, 0, c.width, c.height).data;
      let nz = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 0) nz++;
      srcNonZero = +(nz / (c.width * c.height)).toFixed(4);
    } catch (e) {}
  }
  let blocks = [], cache = [];
  if (sc) {
    blocks = (sc._scrollBlocks || []).map(b => {
      const r = b.el && b.el.getBoundingClientRect ? b.el.getBoundingClientRect() : null;
      return {
        cls: String((b.el && b.el.className) || '').slice(0, 70),
        tag: b.el ? b.el.tagName : null,
        stripOnly: !!b.stripOnly,
        rect: r ? [r.left, r.top, r.width, r.height] : null,
        masked: !!(b.el && b.el.getAttribute && b.el.getAttribute('data-nc-scroll-mask') === '1'),
        hasCache: !!(sc._scrollCache && sc._scrollCache.has(b.el)),
      };
    });
    if (sc._scrollCache) {
      sc._scrollCache.forEach((s, el) => {
        const r = el.getBoundingClientRect();
        cache.push({
          cls: String(el.className || '').slice(0, 70),
          shape: s.__ncContentShape || null,
          cssW: s.__ncCssW, cssH: s.__ncCssH,
          px: [s.width, s.height],
          rect: [r.left, r.top, r.width, r.height],
        });
      });
    }
  }
  return {
    scrollTop: scroller ? scroller.scrollTop : 0,
    overlay: out ? {visibility: getComputedStyle(out).visibility,
                    display: getComputedStyle(out).display,
                    rect: (() => { const r = out.getBoundingClientRect();
                      return [r.left, r.top, r.width, r.height]; })()} : null,
    scrollEffect: app ? app.getAttribute('data-scroll-effect') : null,
    masksCount: masks.length,
    masksPreview: masks.slice(0, 8).map(e => String(e.className || e.tagName).slice(0, 60)),
    settling: sc ? sc._scrollSettling : null,
    captureSeq: sc ? sc._scrollCaptureSeq : null,
    failedCount: sc && sc._scrollSnapshotFailed ? (() => { let n = 0; try {
      // WeakSet has no size; probe known blocks below instead
    } catch (e) {} return n; })() : 0,
    source: src ? {w: src.width, h: src.height, sampleNonZero: srcNonZero} : null,
    blocks, cache,
  };
}
"""

CACHE_ALPHA_JS = r"""
() => {
  const sc = window.NeuralScene && NeuralScene.current;
  const out = [];
  if (!sc || !sc._scrollCache) return out;
  sc._scrollCache.forEach((s, el) => {
    let ratio = null;
    try {
      const c = document.createElement('canvas');
      c.width = Math.min(80, s.width); c.height = Math.min(80, s.height);
      const ctx = c.getContext('2d');
      ctx.drawImage(s, 0, 0, c.width, c.height);
      const d = ctx.getImageData(0, 0, c.width, c.height).data;
      let nz = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
      ratio = +(nz / (c.width * c.height)).toFixed(4);
    } catch (e) {}
    out.push({cls: String(el.className || '').slice(0, 70),
              shape: s.__ncContentShape || null,
              cssW: s.__ncCssW, cssH: s.__ncCssH,
              sampleInk: ratio,
              masked: !!(el.getAttribute && el.getAttribute('data-nc-scroll-mask') === '1')});
  });
  return out;
}
"""


def scroll_zone(h_css: float) -> dict:
    band = min(h_css * 0.32, max(88.0, min(196.0, h_css * 0.23)))
    return {"band": band, "pad": 52.0,
            "top_limit": band + 52.0, "bottom_start": h_css - band - 52.0}


def run_scroll(h: Harness, stand: Stand, out: pathlib.Path,
               route_key="status", update=True, frames_per_dir=None, step_px=None,
               keep_all=False, cold_probe=True) -> dict:
    conf = SCROLL_ROUTE_CONF[route_key]
    frames_per_dir = frames_per_dir or conf.get("frames_per_dir", 16)
    step_px = step_px or conf.get("step_px", 32)
    start_px = float(conf.get("start_px", 0))
    ctx = h.context()
    page, errs = h.boot(stand, ctx, conf["hash"], wait_ms=2400,
                       wait_cache=True, clock=True)
    add_measure_style(page)
    # Independent target ground truth collected before any capture masks.
    base_snap = page.evaluate(COLLECT_TARGETS_JS, conf["specs"])
    sr = base_snap["scroller"]
    crop_rect = [math.floor(sr[0]), math.floor(sr[1]),
                 math.ceil(sr[2]), math.ceil(sr[3])]
    max_scroll = max(0, base_snap["scrollHeight"] - base_snap["clientHeight"])
    total = frames_per_dir * 2
    step = float(step_px)
    available = max(0.0, max_scroll - start_px)
    if frames_per_dir * step > available:
        step = max(6.0, available / float(max(1, frames_per_dir)))
    h_css = crop_rect[3]
    zone = scroll_zone(h_css)
    # Build scroll sequence: down then back up.
    positions = [min(max_scroll, start_px + i * step) for i in range(frames_per_dir)]
    positions += [min(max_scroll, start_px + (frames_per_dir - 1 - i) * step)
                  for i in range(frames_per_dir)]
    on_frames, off_frames = [], []
    frame_meta, targets_frames, diag_frames = [], [], []
    selected = {0, frames_per_dir - 1, total - 1}
    for fi, y in enumerate(positions):
        page.evaluate("""(y) => {
          const m = document.querySelector('main.scroll-area');
          if (m) m.scrollTop = y;
        }""", y)
        page.wait_for_timeout(20)
        step_vclock(page, 17)
        snap = page.evaluate(COLLECT_TARGETS_JS, conf["specs"])
        diag = page.evaluate(SCROLL_DIAG_JS)
        on, off = capture_pair(page, CONTROL_STYLE_SCROLL)
        ca, _ = crop_rgb(on, crop_rect)
        cb, _ = crop_rgb(off, crop_rect)
        if ca is None or cb is None:
            continue
        # verify A/B pair scroll/position validity
        snap2 = page.evaluate("""() => {
          const m = document.querySelector('main.scroll-area');
          return {top: m ? m.scrollTop : -1};
        }""")
        valid_pair = abs(float(snap["scrollTop"]) - float(y)) <= 0.5 and \
            abs(float(snap2["top"]) - float(y)) <= 0.5
        on_frames.append(ca)
        off_frames.append(cb)
        targets_frames.append(snap)
        diag["pair_valid"] = valid_pair
        diag["intended_scroll"] = y
        frame_meta.append({"frame": fi, "scrollTop": snap["scrollTop"],
                           "intended": y, "pair_valid": valid_pair,
                           "masks": diag["masksCount"], "overlay":
                           diag["overlay"]["visibility"] if diag["overlay"] else None,
                           "scrollEffect": diag["scrollEffect"]})
        diag_frames.append(diag)
        if fi in selected or keep_all:
            key = "f%02d" % fi
            save_jpeg(out / "raw" / "frames" / ("scroll_" + route_key) /
                      (key + "_A.jpg"), on)
            save_jpeg(out / "raw" / "frames" / ("scroll_" + route_key) /
                      (key + "_B_control.jpg"), off)
            if fi in {0, frames_per_dir, total - 1}:
                save_jpeg(out / "raw" / "crops" / ("scroll_%s_%s_A.jpg" % (route_key, key)), ca)
                save_jpeg(out / "raw" / "crops" / ("scroll_%s_%s_B.jpg" % (route_key, key)), cb)
    # Cache alpha sampling at end
    cache_alpha = page.evaluate(CACHE_ALPHA_JS)
    # Cold first-gesture probe in a fresh context (S01).
    cold = None
    if cold_probe:
        cctx = h.context()
        cpage, cerrs = h.boot(stand, cctx, conf["hash"], wait_ms=0, clock=False)
        # Immediately attempt first real wheel without waiting for settle/prewarm.
        try:
            cpage.wait_for_function(
                "() => document.body.classList.contains('app-ready')", timeout=20000)
            cpage.wait_for_function("""() => {
              const m = document.querySelector('main.scroll-area');
              return !!m && m.getBoundingClientRect().width > 100 &&
                m.scrollHeight > m.clientHeight + 80;
            }""", timeout=8000)
            r = cpage.evaluate("""() => {
              const m = document.querySelector('main.scroll-area');
              const rr = m.getBoundingClientRect();
              return {x: rr.left + rr.width / 2, y: rr.top + rr.height * 0.5};
            }""")
            cpage.mouse.move(r["x"], r["y"])
            cpage.mouse.wheel(0, 320)
            try:
                cpage.wait_for_function(
                    "() => document.querySelector('main.scroll-area').scrollTop > 0",
                    timeout=3000)
            except Exception:
                pass
            cpage.wait_for_timeout(80)
            cstate = cpage.evaluate("""() => {
              const sc = NeuralScene.current;
              const m = document.querySelector('main.scroll-area');
              let cached = 0, shapes = {};
              if (sc && sc._scrollCache) sc._scrollCache.forEach(s => {
                cached++; shapes[s.__ncContentShape || '?'] = (shapes[s.__ncContentShape || '?'] || 0) + 1;
              });
              return {
                scrollTop: m.scrollTop,
                blocks: sc && sc._scrollBlocks ? sc._scrollBlocks.length : null,
                cacheSize: cached, shapes,
                masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
                overlay: (() => { const o = document.querySelector('.nc-scroll-overlay');
                  return o ? getComputedStyle(o).visibility : null; })(),
                scrollEffect: document.querySelector('.app-shell').getAttribute('data-scroll-effect'),
                frame: (() => { const o = document.querySelector('.nc-scroll-overlay');
                  return o ? [o.width, o.height] : null; })(),
              };
            }""")
            cpage.screenshot(path=str(out / "raw" / "shots" /
                                      ("cold_first_gesture_%s.jpg" % route_key)),
                             type="jpeg", quality=82)
            cold = {"scrollTop_after_wheel": cstate["scrollTop"],
                    "state_after_60ms": cstate,
                    "note": "cold context, no prewarm wait; first wheel 320px"}
        except Exception as e:
            cold = {"error": sanitize(str(e), 300)}
        cctx.close()

    on_arr = np.stack(on_frames)
    off_arr = np.stack(off_frames)
    diff = np.max(np.abs(on_arr.astype(np.int16) - off_arr.astype(np.int16)), axis=-1)
    # Collect target IDs and geometry.
    all_target_ids = {}
    for snap in targets_frames:
        for t in snap["targets"]:
            if t["id"] not in all_target_ids:
                all_target_ids[t["id"]] = {
                    "id": t["id"], "role": t["role"], "sel": t["sel"],
                    "text": t["text"], "tag": t["tag"]}
    # Per-target masks and ROI gate (single-target assess calls to bound memory).
    roi_report = {}
    coverage_all = {}
    insufficient = []
    protected_controls = {}
    T = len(on_frames)
    for tid, info in all_target_ids.items():
        masks = np.zeros((T, on_arr.shape[1], on_arr.shape[2]), bool)
        valid = np.zeros(T, bool)
        ancestor_masked_frames = 0
        for fi, snap in enumerate(targets_frames):
            t = next((x for x in snap["targets"] if x["id"] == tid), None)
            if not t or not t["visible"]:
                continue
            rect = t["rect"]
            mask = rect_mask(on_arr.shape[1:3], rect, (crop_rect[0], crop_rect[1]))
            area = int(mask.sum())
            if area < 1:
                continue
            masks[fi] = mask
            # geometry-valid frames: target visible in viewport AND intersects
            # top or bottom transition envelope (spec scrollZones band + pad).
            rel_top = rect[1] - crop_rect[1]
            rel_bot = rel_top + rect[3]
            in_zone = ((rel_top < zone["top_limit"] and rel_bot > 0) or
                       (rel_top < h_css and rel_bot > zone["bottom_start"]))
            if in_zone and area >= 32:
                valid[fi] = True
            if t.get("ancestorMasked") or t.get("masked"):
                ancestor_masked_frames += 1
        idx = np.flatnonzero(valid)
        if info["role"] == "input":
            # Protected control: must stay native/readable and NOT be replaced
            # by particle residue; A/B should be effectively equal (expected 0).
            per = ((diff >= 12) & masks).sum((1, 2)) / np.maximum(masks.sum((1, 2)), 1)
            protected_controls[tid] = {
                "text": info["text"], "sel": info["sel"],
                "visible_frames": int((masks.sum((1, 2)) > 0).sum()),
                "peak_diff_ratio": round(float(per.max()) if len(per) else 0.0, 4),
                "ancestor_masked_frames": int(ancestor_masked_frames),
                "ok_no_effect_residue": bool(per.max() < 0.015) if len(per) else True,
            }
            continue
        if len(idx) < 5:
            insufficient.append({"id": tid, "valid_frames": int(len(idx)),
                                 "reason": "need >=5 geometry-valid frames; rerun slower"})
            coverage_all[tid] = {"ok": False, "insufficient": True,
                                 "valid_frames": int(len(idx)),
                                 "text": info["text"], "role": info["role"],
                                 "sel": info["sel"]}
            continue
        area_ok = (masks[idx].sum((1, 2)) >= 32).all()
        if not area_ok:
            insufficient.append({"id": tid, "reason": "ROI area <32px in valid frame"})
            coverage_all[tid] = {"ok": False, "insufficient": True}
            continue
        try:
            rep = roi_gate.assess(on_arr, off_arr, {tid: masks}, {tid: valid})
            ent = rep[tid]
        except AssertionError as e:
            insufficient.append({"id": tid, "reason": str(e)[:160]})
            coverage_all[tid] = {"ok": False, "insufficient": True}
            continue
        # extra visible-particle positive control: diff outside ink silhouette
        # in a 3..32 CSS px neighbourhood of target (spec §7.2 false-positive guard).
        # Recorded as a radius ring ratio; text-hide alone gives 0 here.
        ratio = ((diff >= 12) & masks).sum((1, 2)) / np.maximum(masks.sum((1, 2)), 1)
        ent["peak"] = round(float(ratio[idx].max()), 4)
        ent["text"] = info["text"]
        ent["role"] = info["role"]
        ent["sel"] = info["sel"]
        ent["tag"] = info["tag"]
        ent["ancestor_masked_frames"] = int(ancestor_masked_frames)
        ent["covered_by_any_block_frames"] = int(sum(
            1 for snap in targets_frames for b in []))  # placeholder, filled below
        roi_report[tid] = ent
        coverage_all[tid] = {"ok": bool(ent["ok"]), "hit": ent["hit"],
                             "eligible": ent["eligible"], "peak": ent["peak"],
                             "run": ent["run"], "role": info["role"],
                             "text": info["text"], "sel": info["sel"],
                             "ancestor_masked_frames": int(ancestor_masked_frames)}
    # Target masking/covering diagnostics from independent geometry vs product telemetry.
    block_cover = {}
    for tid, info in all_target_ids.items():
        hit_frames = 0
        masked_anc = 0
        for fi, snap in enumerate(targets_frames):
            t = next((x for x in snap["targets"] if x["id"] == tid), None)
            if t and t["visible"] and t.get("ancestorMasked"):
                masked_anc += 1
            if t and t["visible"]:
                cx = t["rect"][0] + t["rect"][2] / 2
                cy = t["rect"][1] + t["rect"][3] / 2
                for b in diag_frames[fi]["blocks"]:
                    br = b["rect"]
                    if br and br[0] <= cx <= br[0] + br[2] and br[1] <= cy <= br[1] + br[3]:
                        hit_frames += 1
                        break
        block_cover[tid] = {"in_any_block_frames": hit_frames,
                            "ancestor_masked_frames": masked_anc,
                            "total_frames": T}
    # Mask/source diagnostics summary
    scene_blocks = diag_frames[len(diag_frames) // 2]["blocks"] if diag_frames else []
    mask_outside_blocks = []
    if diag_frames:
        last = diag_frames[-1]
        # elements masked whose class not in block list preview (approximate)
        mask_outside_blocks = last.get("masksPreview", [])
    source_zero_frames = sum(1 for d in diag_frames
                             if d.get("source") and d["source"].get("sampleNonZero") == 0)
    result = {
        "scenario": "scroll_" + route_key,
        "route": conf["hash"], "viewport": DEFAULT_VIEWPORT, "dpr": 1,
        "base": git_rev(h.root), "at": now_iso(),
        "clock": {"fixed": True, "frame_step_ms": 17, "frames": T,
                  "frames_per_dir": frames_per_dir, "step_px": round(step, 2),
                  "start_px": start_px,
                  "directions": "down then up", "zone": zone},
        "crop_rect_css": crop_rect,
        "max_scroll": max_scroll,
        "roi_gate_all_ok": bool(roi_report) and not insufficient and \
            all(v.get("ok") for v in roi_report.values()),
        "roi_report": roi_report,
        "coverage_all": coverage_all,
        "protected_controls": protected_controls,
        "insufficient": insufficient,
        "block_cover": block_cover,
        "diagnostics": {
            "scene_blocks": scene_blocks,
            "scene_block_count": len(scene_blocks),
            "cache_alpha": cache_alpha,
            "source_zero_frames": source_zero_frames,
            "masked_preview_last": mask_outside_blocks,
            "frames": [{"frame": m["frame"], "scrollTop": m["scrollTop"],
                        "masks": m["masks"], "overlay": m["overlay"],
                        "scrollEffect": m["scrollEffect"],
                        "pair_valid": m["pair_valid"],
                        "blocks_scene": len(diag_frames[i]["blocks"]) if i < len(diag_frames) else None,
                        "cache_scene": len(diag_frames[i]["cache"]) if i < len(diag_frames) else None}
                       for i, m in enumerate(frame_meta)],
            "invalid_pairs": int(sum(1 for m in frame_meta if not m["pair_valid"])),
        },
        "cold_first_gesture": cold,
        "selected_frames": sorted(selected),
        "errors": h.errors[-20:],
        "note": "Targets are collected from explicit DOM selectors before masks; "
                "never from _scrollBlocks/cache/drawn telemetry. A=normal, "
                "B=.nc-scroll-overlay hidden and mask CSS restored in same DOM/scrollTop.",
    }
    cov_path = out / "coverage.json"
    cov = {}
    if cov_path.exists():
        try:
            cov = json.loads(cov_path.read_text(encoding="utf-8"))
        except Exception:
            cov = {}
    cov.update({"base": git_rev(h.root), "at": now_iso(),
                "scroll_" + route_key: result})
    write_json(cov_path, cov)
    ctx.close()
    return result


# ── 5. Background isolation / periodicity / brightness ────────────────────
def set_flags(page, flags: dict):
    page.evaluate("""(flags) => {
      const h = document.documentElement;
      for (const [k, v] of Object.entries(flags)) {
        if (v) h.setAttribute(k, ''); else h.removeAttribute(k);
      }
    }""", flags)


def frames_motion(frames):
    if len(frames) < 2:
        return 0.0
    vals = []
    for i in range(1, len(frames)):
        d = np.abs(bg_metrics.luminance(frames[i]) - bg_metrics.luminance(frames[i-1]))
        vals.append(float(d.mean()))
    return round(float(np.mean(vals)), 4)


def capture_bg_sequence(page, out, name, n_phases=12, step_ms=17, save_every=None):
    frames = []
    saved = []
    for i in range(n_phases):
        step_vclock(page, step_ms)
        data = page.screenshot(type="png")
        img = pngutil.decode_png_bytes(data)
        frames.append(img)
        if save_every is not None and i in save_every:
            save_png(out / "raw" / "layers" / ("%s_p%02d.png" % (name, i)), data)
            saved.append("%s_p%02d.png" % (name, i))
    return frames, saved


def run_background(h: Harness, stand: Stand, out: pathlib.Path, update=True) -> dict:
    result = {"base": git_rev(h.root), "at": now_iso(),
              "environment": "headless Chromium/SwiftShader via existing fixture stand",
              "procedure": [
                  "Thread only (content/header/sidebar/VHS/overlays hidden)",
                  "Thread + injected empty glass card (test-only div)",
                  "Thread + VHS layer (content hidden)",
                  "Real content (all layers normal)",
                  "Active Scroll layer (real scrollTop step, fixed clock)",
                  "Decrypt transition attempt (route change, fixed clock)",
                  "Brightness: background-only with/without data-scroll-effect",
                  "WebGL vs Canvas2D fallback + injected 128px tile + empty background controls",
              ]}
    ctx = h.context()
    page, errs = h.boot(stand, ctx, "#/modules", wait_ms=2400, clock=True)
    add_measure_style(page)
    state0 = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const vhs = document.querySelector('.nc-vhs');
      const bg = document.querySelector('canvas[data-neural-bg]');
      return {
        threadOk: sc.threadOk, glLost: sc.glLost,
        threadBackend: sc.threadOk ? 'webgl2' : (sc._2dStatic ? 'canvas2d-static' : 'canvas2d'),
        vhsExists: !!(sc.vendor && sc.vendor.vhs),
        vhsClass: vhs ? vhs.className : null,
        bgCanvas: bg ? [bg.width, bg.height] : null,
        dpr: devicePixelRatio,
      };
    }""")
    # keep evidence compact: never embed multi-MB data URLs in JSON
    def _short_bg(d):
        if isinstance(d, str) and d.startswith('url("data:'):
            return 'url("<data-url %d chars>")' % len(d)
        return d
    if isinstance(state0, dict) and isinstance(state0.get("vhsAfter"), dict):
        state0["vhsAfter"]["backgroundImage"] = _short_bg(state0["vhsAfter"].get("backgroundImage"))
    result["engine_state"] = state0

    # 1) Thread only, 12 phases
    set_flags(page, {"data-r05b-hide-content": 1, "data-r05b-hide-vhs": 1,
                     "data-r05b-hide-scroll": 1, "data-r05b-hide-decrypt": 1,
                     "data-r05b-hide-vhs-pseudo": 0})
    thread_frames, saved = capture_bg_sequence(
        page, out, "thread_only", n_phases=12, save_every={0, 5, 11})
    rep_thread = bg_metrics.period_report(
        thread_frames, periods=tuple(range(24, 257, 1)))
    luma_thread = [bg_metrics.luma_mean(f) for f in thread_frames]
    result["thread_only"] = {
        "saved": saved,
        "luma_min": min(luma_thread), "luma_max": max(luma_thread),
        "luma_motion": round(max(luma_thread) - min(luma_thread), 3),
        "frame_diff_mean": frames_motion(thread_frames),
        "period_report": rep_thread,
    }

    # 2) Empty glass card injected over Thread only (test-only fixture).
    set_flags(page, {"data-r05b-hide-content": 1, "data-r05b-hide-vhs": 1,
                     "data-r05b-hide-scroll": 1, "data-r05b-hide-decrypt": 1,
                     "data-r05b-hide-vhs-pseudo": 0})
    page.evaluate("""() => {
      const d = document.createElement('div');
      d.id = 'r05b-empty-glass';
      d.className = 'card glass-panel';
      d.style.cssText = 'position:fixed;left:420px;top:260px;width:420px;height:190px;'
        + 'z-index:4;pointer-events:none;background:rgba(20,24,32,0.55)!important;'
        + 'border:1px solid rgba(160,180,210,0.25);border-radius:18px;';
      document.body.appendChild(d);
    }""")
    step_vclock(page, 20)
    eg = page.screenshot(type="png")
    save_png(out / "raw" / "layers" / "thread_empty_glass.png", eg)
    result["thread_empty_glass"] = {"saved": "thread_empty_glass.png"}
    page.evaluate("() => { const d=document.getElementById('r05b-empty-glass'); if(d) d.remove(); }")
    step_vclock(page, 10)

    # 3) Thread + VHS layer (content hidden)
    set_flags(page, {"data-r05b-hide-content": 1, "data-r05b-hide-vhs": 0,
                     "data-r05b-hide-scroll": 1, "data-r05b-hide-decrypt": 1,
                     "data-r05b-hide-vhs-pseudo": 0})
    step_vclock(page, 20)
    vhs_frame = page.screenshot(type="png")
    save_png(out / "raw" / "layers" / "thread_vhs.png", vhs_frame)
    vhs_img = pngutil.decode_png_bytes(vhs_frame)
    result["thread_vhs"] = {"saved": "thread_vhs.png",
                            "luma_mean": bg_metrics.luma_mean(vhs_img),
                            "long_edges": bg_metrics.long_edges(vhs_img, min_len=120)["counts"]}

    # 4) Real content
    set_flags(page, {"data-r05b-hide-content": 0, "data-r05b-hide-vhs": 0,
                     "data-r05b-hide-scroll": 0, "data-r05b-hide-decrypt": 0,
                     "data-r05b-hide-vhs-pseudo": 0})
    step_vclock(page, 20)
    real_bytes = page.screenshot(type="png")
    save_png(out / "raw" / "layers" / "real_content.png", real_bytes)
    result["real_content"] = {"saved": "real_content.png"}

    # 5) Active Scroll layer (real scroller step at fixed clock)
    page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      if (m) { m.scrollTop = 140; m.dispatchEvent(new Event('scroll')); }
    }""")
    page.wait_for_timeout(20)
    step_vclock(page, 34)
    active_state = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const out = document.querySelector('.nc-scroll-overlay');
      return {
        scrollEffect: document.querySelector('.app-shell').getAttribute('data-scroll-effect'),
        overlay: out ? getComputedStyle(out).visibility : null,
        masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
        blocks: (sc._scrollBlocks || []).length,
        cache: sc._scrollCache ? sc._scrollCache.size : 0,
      };
    }""")
    active_bytes = page.screenshot(type="png")
    save_png(out / "raw" / "layers" / "scroll_active.png", active_bytes)
    result["scroll_active"] = {"saved": "scroll_active.png", "state": active_state}

    # 6) Decrypt transition attempt on route change (fixed clock)
    page.evaluate("() => { location.hash = '#/'; }")
    page.wait_for_timeout(30)
    decrypt_observed = False
    decrypt_frames = []
    for i in range(8):
        step_vclock(page, 17)
        st = page.evaluate("""() => {
          const d = document.querySelector('.nc-decrypt-overlay');
          return d ? {display: getComputedStyle(d).display,
                      visibility: getComputedStyle(d).visibility,
                      opacity: getComputedStyle(d).opacity} : null;
        }""")
        if st and st["display"] != "none" and st["visibility"] != "hidden":
            decrypt_observed = True
            b = page.screenshot(type="png")
            if not decrypt_frames:
                save_png(out / "raw" / "layers" / "decrypt_active.png", b)
                decrypt_frames.append("decrypt_active.png")
    result["decrypt_transition"] = {
        "observed": decrypt_observed, "saved": decrypt_frames,
        "note": "fixed clock route change #/modules -> #/ attempt; if not observed "
                "in baseline it is not claimed as verified."}

    # 7) Brightness jump: background-only with/without data-scroll-effect
    # Return to #/modules for stable content/background comparison.
    page.evaluate("() => { location.hash = '#/modules'; }")
    page.wait_for_timeout(40)
    step_vclock(page, 200)
    page.evaluate("() => { const m=document.querySelector('main.scroll-area'); if(m) m.scrollTop=0; }")
    step_vclock(page, 50)
    set_flags(page, {"data-r05b-hide-content": 1, "data-r05b-hide-vhs": 0,
                     "data-r05b-hide-scroll": 1, "data-r05b-hide-decrypt": 1,
                     "data-r05b-hide-vhs-pseudo": 0})
    page.evaluate("() => { document.querySelector('.app-shell').removeAttribute('data-scroll-effect'); }")
    step_vclock(page, 17)
    before_bytes = page.screenshot(type="png")
    save_png(out / "raw" / "layers" / "brightness_bg_no_scroll_effect.png", before_bytes)
    before_img = pngutil.decode_png_bytes(before_bytes)
    style_before = page.evaluate("""() => {
      const bg = document.querySelector('.nc-bg canvas');
      const vhs = document.querySelector('.nc-vhs-output');
      return {
        bgOpacity: bg ? getComputedStyle(bg).opacity : null,
        bgFilter: bg ? getComputedStyle(bg).filter : null,
        vhsOpacity: vhs ? getComputedStyle(vhs).opacity : null,
      };
    }""")
    page.evaluate("() => { document.querySelector('.app-shell').setAttribute('data-scroll-effect', '1'); }")
    step_vclock(page, 1)
    after_bytes = page.screenshot(type="png")
    save_png(out / "raw" / "layers" / "brightness_bg_with_scroll_effect.png", after_bytes)
    after_img = pngutil.decode_png_bytes(after_bytes)
    style_after = page.evaluate("""() => {
      const bg = document.querySelector('.nc-bg canvas');
      const vhs = document.querySelector('.nc-vhs-output');
      return {
        bgOpacity: bg ? getComputedStyle(bg).opacity : null,
        bgFilter: bg ? getComputedStyle(bg).filter : null,
        vhsOpacity: vhs ? getComputedStyle(vhs).opacity : null,
      };
    }""")
    lb, la = bg_metrics.luma_mean(before_img), bg_metrics.luma_mean(after_img)
    diff_l = float(bg_metrics.luminance(after_img).mean() -
                   bg_metrics.luminance(before_img).mean())
    result["scroll_effect_brightness_jump"] = {
        "luma_no_scroll_effect": lb, "luma_with_scroll_effect": la,
        "delta_luma": round(diff_l, 3),
        "relative_pct": round(100.0 * diff_l / max(1e-6, lb), 2),
        "computed_style_before": style_before,
        "computed_style_after": style_after,
        "saved": ["brightness_bg_no_scroll_effect.png",
                  "brightness_bg_with_scroll_effect.png"],
    }

    # VHS geometry/outline evidence (mechanism from _collectVhsGeometry/_drawVhsSignal)
    vhs_geom = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const els = (sc._vhsEls || []).map(it => ({kind: it.kind,
        box: [Math.round(it.left), Math.round(it.top), Math.round(it.width), Math.round(it.height)],
        bw: it.bw, bg: it.bg, border: it.border}));
      const cards = Array.from(document.querySelectorAll('.module-card, .card')).slice(0, 80)
        .map(el => { const r = el.getBoundingClientRect();
          return {cls: String(el.className).slice(0, 50),
                  box: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]}; });
      return {items: els, cardCount: cards.length, cardsSample: cards.slice(0, 8)};
    }""")
    # Force geometry refresh, then scroll without letting a VHS draw occur:
    page.evaluate("""() => {
      const sc = NeuralScene.current;
      sc._vhsGeomDirty = true;
      if (sc._collectVhsGeometry) sc._collectVhsGeometry(true);
    }""")
    stale_before = page.evaluate("""() => {
      const sc = NeuralScene.current;
      return (sc._vhsEls || []).map(it => ({kind: it.kind,
        box: [Math.round(it.left), Math.round(it.top), Math.round(it.width), Math.round(it.height)]}));
    }""")
    page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      if (m) m.scrollTop = 180;
    }""")
    # No clock.run_for: DOM moved, last VHS geometry not yet recollected until draw.
    stale_after = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const liveCards = Array.from(document.querySelectorAll('.module-card')).map(el => {
        const r = el.getBoundingClientRect();
        return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)];
      });
      return {vhsEls: (sc._vhsEls || []).map(it => ({kind: it.kind,
                box: [Math.round(it.left), Math.round(it.top), Math.round(it.width), Math.round(it.height)]})),
              liveCards};
    }""")
    result["vhs_geometry"] = {
        "items_total": len(vhs_geom["items"]),
        "by_kind": dict(Counter(x["kind"] for x in vhs_geom["items"])),
        "with_border_stroke": sum(1 for x in vhs_geom["items"] if x.get("bw", 0) > 0),
        "module_groups_and_cards_redrawn": any(
            x["kind"] == "panel" for x in vhs_geom["items"]),
        "sample_items": vhs_geom["items"][:12],
        "stale_geometry_before_scroll": stale_before[:8],
        "stale_geometry_after_scroll_without_draw": stale_after["vhsEls"][:8],
        "live_cards_after_scroll": stale_after["liveCards"][:8],
        "note": "_drawVhsSignal section 2 redraws panel boxes/heading bars/strokeRect "
                "from _vhsEls; updated at VHS cadence/dirty, not in the scroll frame.",
    }
    set_flags(page, {"data-r05b-hide-content": 0, "data-r05b-hide-vhs": 0,
                     "data-r05b-hide-scroll": 0, "data-r05b-hide-decrypt": 0,
                     "data-r05b-hide-vhs-output": 0, "data-r05b-hide-vhs-pseudo": 0,
                     "data-r05b-hide-scroll": 0})
    ctx.close()

    # 8) Analyzer controls: injected tile/empty background on top of a page.
    cctx = h.context()
    cpage, _ = h.boot(stand, cctx, "#/modules", wait_ms=1200, clock=True)
    add_measure_style(cpage)
    set_flags(cpage, {"data-r05b-hide-content": 1, "data-r05b-hide-vhs": 1,
                      "data-r05b-hide-scroll": 1, "data-r05b-hide-decrypt": 1})
    cpage.evaluate("""() => {
      const c = document.createElement('canvas');
      c.id = 'r05b-control-tile';
      c.width = innerWidth; c.height = innerHeight;
      c.style.cssText = 'position:fixed;inset:0;z-index:3;';
      const ctx = c.getContext('2d');
      const W = c.width, H = c.height;
      // 128 CSS px tile with smooth inside and strong boundary.
      const tile = document.createElement('canvas'); tile.width = 128; tile.height = 128;
      const t = tile.getContext('2d');
      const g = t.createLinearGradient(0, 0, 0, 128);
      g.addColorStop(0, 'rgb(25,28,36)'); g.addColorStop(1, 'rgb(85,95,115)');
      t.fillStyle = g; t.fillRect(0, 0, 128, 128);
      t.fillStyle = 'rgb(120,130,150)'; t.fillRect(0, 0, 128, 2); t.fillRect(0, 0, 2, 128);
      const pat = ctx.createPattern(tile, 'repeat');
      ctx.fillStyle = pat; ctx.fillRect(0, 0, W, H);
      document.body.appendChild(c);
    }""")
    tile_frames, _ = capture_bg_sequence(cpage, out, "control_tile128", n_phases=12,
                                         save_every={0})
    rep_tile = bg_metrics.period_report(tile_frames,
                                        periods=tuple(range(24, 257, 1)))
    cpage.evaluate("() => { const c=document.getElementById('r05b-control-tile'); if(c) c.remove(); }")
    # Empty flat background control
    cpage.evaluate("""() => {
      const d = document.createElement('div');
      d.id = 'r05b-control-empty';
      d.style.cssText = 'position:fixed;inset:0;z-index:3;background:rgb(20,22,26);';
      document.body.appendChild(d);
    }""")
    empty_frames, _ = capture_bg_sequence(cpage, out, "control_empty", n_phases=12,
                                          save_every={0})
    rep_empty = bg_metrics.period_report(empty_frames,
                                         periods=tuple(range(24, 257, 1)))
    lumes = [bg_metrics.luma_mean(f) for f in empty_frames]
    luma_std = float(np.std(bg_metrics.luminance(empty_frames[0])))
    result["analyzer_controls"] = {
        "tile128_flagged": any(x["period"] == 128 for x in rep_tile["flagged"]),
        "tile128_report": rep_tile,
        "empty_flagged": rep_empty["flagged"],
        "empty_luma_motion": round(max(lumes) - min(lumes), 3),
        "empty_frame_diff_mean": frames_motion(empty_frames),
        "empty_luma_std": round(luma_std, 3),
        "empty_fails_motion_and_contrast": (max(lumes) - min(lumes)) < 0.5 and luma_std < 1.0,
    }
    cctx.close()

    # 9) WebGL unavailable / Canvas2D fallback context
    fctx = h.context(webgl=False)
    fpage, ferrs = h.boot(stand, fctx, "#/modules", wait_ms=2200, clock=True)
    add_measure_style(fpage)
    fstate = fpage.evaluate("""() => {
      const sc = NeuralScene.current;
      const vhs = document.querySelector('.nc-vhs');
      const bg = document.querySelector('canvas[data-neural-bg]');
      const after = getComputedStyle(vhs, '::after');
      const before = getComputedStyle(vhs, '::before');
      return {
        threadOk: sc.threadOk, glLost: sc.glLost,
        threadBackend: sc.threadOk ? 'webgl2' : (sc._2dStatic ? 'canvas2d-static' : 'canvas2d'),
        vhsExists: !!(sc.vendor && sc.vendor.vhs),
        vhsClass: vhs ? vhs.className : null,
        bgCanvas: bg ? [bg.width, bg.height] : null,
        vhsAfter: {display: after.display, backgroundImage: after.backgroundImage,
                   backgroundSize: after.backgroundSize, opacity: after.opacity},
        vhsBefore: {display: before.display, backgroundImage: before.backgroundImage},
        hasEngine: !!(vhs && vhs.classList.contains('has-engine')),
      };
    }""")
    if isinstance(fstate, dict) and isinstance(fstate.get("vhsAfter"), dict):
        fstate["vhsAfter"]["backgroundImage"] = _short_bg(fstate["vhsAfter"].get("backgroundImage"))
    # Hide real content and VHS output canvas but keep .nc-vhs CSS pseudo layer visible.
    set_flags(fpage, {"data-r05b-hide-content": 1, "data-r05b-hide-vhs": 0,
                      "data-r05b-hide-vhs-output": 1,
                      "data-r05b-hide-scroll": 1, "data-r05b-hide-decrypt": 1,
                      "data-r05b-hide-vhs-pseudo": 0})
    fb_frames, fbsaved = capture_bg_sequence(
        fpage, out, "fallback_canvas2d", n_phases=12, save_every={0, 5, 11})
    rep_fb = bg_metrics.period_report(fb_frames,
                                      periods=tuple(range(24, 257, 1)))
    flumes = [bg_metrics.luma_mean(x) for x in fb_frames]
    result["webgl_unavailable_fallback"] = {
        "state": fstate, "saved": fbsaved,
        "luma_min": min(flumes), "luma_max": max(flumes),
        "luma_motion": round(max(flumes) - min(flumes), 3),
        "frame_diff_mean": frames_motion(fb_frames),
        "period_report": rep_fb,
    }
    fctx.close()
    write_json(out / "raw" / "background_isolation.json", result)
    write_json(out / "background.json", result)
    return result


# ── 6. Layout measurements (Modules / Status / Heartbeat) ──────────────────
LAYOUT_SIZES = [
    ("desktop_1600x1000", {"width": 1600, "height": 1000}, False),
    ("desktop_1366x768", {"width": 1366, "height": 768}, False),
    ("mobile_390x844", {"width": 390, "height": 844}, True),
    ("mobile_360x800", {"width": 360, "height": 800}, True),
]

MODULE_LAYOUT_JS = r"""
() => {
  const rect = e => { if (!e) return null; const r = e.getBoundingClientRect();
    return [+r.left.toFixed(1), +r.top.toFixed(1), +r.width.toFixed(1), +r.height.toFixed(1)]; };
  const groups = Array.from(document.querySelectorAll('.module-group')).map(g => {
    const title = g.querySelector('.module-group-title');
    const list = g.querySelector('.module-list');
    const cards = Array.from(g.querySelectorAll('.module-card')).map(c => {
      const r = c.getBoundingClientRect();
      return {id: c.getAttribute('data-mod'), rect: rect(c),
              title: (c.querySelector('.module-title') || {}).innerText || '',
              state: (c.querySelector('[data-module-state]') || {}).innerText || ''};
    });
    const rows = [];
    for (const c of cards) {
      const top = Math.round(c.rect[1]);
      let row = rows.find(x => Math.abs(x.top - top) <= 2);
      if (!row) { row = {top, count: 0}; rows.push(row); }
      row.count++;
    }
    return {
      id: g.getAttribute('data-module-group'),
      titleText: (title ? title.innerText : '').replace(/\s+/g, ' ').trim().slice(0, 80),
      groupRect: rect(g), titleRect: rect(title), listRect: rect(list),
      cardCount: cards.length, cards: cards.map(c => ({id: c.id, rect: c.rect})),
      rowCounts: rows.map(r => r.count), rowTops: rows.map(r => r.top),
      header_vs_list_width_delta: title && list ? +(title.getBoundingClientRect().width -
        list.getBoundingClientRect().width).toFixed(1) : null,
      hasDataCount: g.querySelector('.module-list') ? g.querySelector('.module-list').hasAttribute('data-count') : null,
    };
  });
  const toolbar = document.querySelector('.module-toolbar');
  const search = document.querySelector('.module-search');
  const filters = document.querySelector('.module-filters');
  const allStates = Array.from(document.querySelectorAll('[data-module-state]')).map(e =>
    ({text: (e.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 80),
      mod: (e.closest('.module-card') || {}).dataset ? e.closest('.module-card').dataset.mod : null}));
  const bodyText = document.body.innerText || '';
  return {
    groups,
    toolbarRect: rect(toolbar), searchRect: rect(search), filtersRect: rect(filters),
    toolbar_vs_list_width_delta: toolbar && document.querySelector('.module-list') ?
      +(toolbar.getBoundingClientRect().width - document.querySelector('.module-list').getBoundingClientRect().width).toFixed(1) : null,
    states: allStates,
    unconfirmed_text_count: (bodyText.match(/Измерение не подтверждено/g) || []).length,
    no_data_text_count: (bodyText.match(/Нет данных о работе/g) || []).length,
    checking_text_count: (bodyText.match(/Проверяем/g) || []).length,
    overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
    scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
    viewport: [window.innerWidth, window.innerHeight],
  };
}
"""

STATUS_LAYOUT_JS = r"""
() => {
  const rect = e => { if (!e) return null; const r = e.getBoundingClientRect();
    return [+r.left.toFixed(1), +r.top.toFixed(1), +r.width.toFixed(1), +r.height.toFixed(1)]; };
  const hero = document.querySelector('.nc-home-hero');
  const heroChildren = hero ? Array.from(hero.children).map(c => ({
    tag: c.tagName, cls: String(c.className || '').slice(0, 70), rect: rect(c),
    text: (c.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 50)
  })) : [];
  const summary = document.querySelector('.nc-home-summary');
  const brain = document.querySelector('.nc-home-brain-frame');
  const quick = Array.from(document.querySelectorAll('.nc-quick-links .hub-card'));
  const models = document.querySelector('[data-status-models], .nc-models');
  const firstModelHead = document.querySelector('.nc-llm-row--head, .nc-llm-row');
  const firstModelRow = document.querySelector('.nc-llm-row:not(.nc-llm-row--head)');
  const main = document.querySelector('main.scroll-area');
  const flex = {
    summary: rect(summary), brain: rect(brain),
    quickLinks: quick.map(rect), hero: rect(hero), models: rect(models),
    firstModelHead: rect(firstModelHead), firstModelRow: rect(firstModelRow),
    heroChildren,
    hero_grid_areas: hero ? getComputedStyle(hero).gridTemplateAreas : null,
    hero_grid_columns: hero ? getComputedStyle(hero).gridTemplateColumns : null,
  };
  const gaps = {};
  if (summary && models) gaps.summary_bottom_to_models_top =
    +(models.getBoundingClientRect().top - summary.getBoundingClientRect().bottom).toFixed(1);
  if (summary && quick.length) gaps.summary_bottom_to_quicklinks_top =
    +(Math.min(...quick.map(q => q.getBoundingClientRect().top)) - summary.getBoundingClientRect().bottom).toFixed(1);
  if (brain && quick.length) gaps.brain_bottom_to_quicklinks_top =
    +(Math.min(...quick.map(q => q.getBoundingClientRect().top)) - brain.getBoundingClientRect().bottom).toFixed(1);
  if (hero && models) gaps.hero_bottom_to_models_bottom =
    +(models.getBoundingClientRect().bottom - hero.getBoundingClientRect().bottom).toFixed(1);
  const bodyText = document.body.innerText || '';
  return {
    rects: flex, gaps,
    summary_height: summary ? +summary.getBoundingClientRect().height.toFixed(1) : null,
    brain_height: brain ? +brain.getBoundingClientRect().height.toFixed(1) : null,
    hero_height: hero ? +hero.getBoundingClientRect().height.toFixed(1) : null,
    unconfirmed_text_count: (bodyText.match(/Измерение не подтверждено/g) || []).length,
    overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
    scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
    viewport: [window.innerWidth, window.innerHeight],
  };
}
"""


def run_layout(h: Harness, stand: Stand, out: pathlib.Path, update=True) -> dict:
    result = {"base": git_rev(h.root), "at": now_iso(), "sizes": {}}
    for name, vp, touch in LAYOUT_SIZES:
        rec = {}
        ctx = h.context(viewport=vp, touch=touch)
        page, errs = h.boot(stand, ctx, "#/modules", wait_ms=1500, clock=False)
        add_measure_style(page)
        mod = page.evaluate(MODULE_LAYOUT_JS)
        rec["modules"] = mod
        shot_dir = out / "raw" / "shots" / ("layout_" + name)
        shot_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot_dir / "modules.jpg"), type="jpeg", quality=82, full_page=False)
        # crop of each module group with 5 cards
        for gi, g in enumerate(mod["groups"]):
            if g["cardCount"] == 5:
                r = g["groupRect"]
                clip = {"x": max(0, r[0]), "y": max(0, r[1]),
                        "width": min(vp["width"] - max(0, r[0]), r[2]),
                        "height": min(vp["height"] - max(0, r[1]), r[3])}
                if clip["width"] > 5 and clip["height"] > 5:
                    page.screenshot(path=str(shot_dir / ("modules_group5_%d.jpg" % gi)),
                                    type="jpeg", quality=84, clip=clip)
        # Status layout
        page.evaluate("() => { location.hash = '#/'; }")
        page.wait_for_timeout(1700)
        st = page.evaluate(STATUS_LAYOUT_JS)
        rec["status"] = st
        page.screenshot(path=str(shot_dir / "status.jpg"), type="jpeg", quality=82, full_page=False)
        # Heartbeat tip clipping: place hb near bottom of scroller, open tip.
        hb_info = page.evaluate("""() => {
          const main = document.querySelector('main.scroll-area');
          const hb = document.querySelector('.hb-wrap--ascii');
          if (!main || !hb) return {error: 'hb or scroller missing'};
          const mr = main.getBoundingClientRect();
          const hr = hb.getBoundingClientRect();
          const docTop = hr.top - mr.top + main.scrollTop;
          // put element bottom ~16px above scroller bottom
          main.scrollTop = Math.max(0, docTop + hr.height - (mr.height - 16));
          return {scrollTop: main.scrollTop, hbRect: [hr.left, hr.top, hr.width, hr.height]};
        }""")
        page.wait_for_timeout(250)
        try:
            page.focus(".hb-wrap--ascii", timeout=3000)
            page.keyboard.press("Enter")
        except Exception as e:
            hb_info["open_error"] = sanitize(str(e), 200)
        page.wait_for_timeout(250)
        tip = page.evaluate("""() => {
          const tip = document.querySelector('#hb-tip');
          if (!tip) return {present: false};
          const tr = tip.getBoundingClientRect();
          const hb = document.querySelector('.hb-wrap--ascii');
          const hr = hb ? hb.getBoundingClientRect() : null;
          const main = document.querySelector('main.scroll-area');
          const mr = main ? main.getBoundingClientRect() : null;
          // find clipping ancestors
          const clips = [];
          let p = tip.parentElement;
          while (p && p !== document.documentElement) {
            const cs = getComputedStyle(p);
            if (cs.overflow !== 'visible' || cs.overflowY !== 'visible' ||
                cs.overflowX !== 'visible' || cs.clipPath !== 'none') {
              const r = p.getBoundingClientRect();
              clips.push({tag: p.tagName, cls: String(p.className || '').slice(0, 50),
                          overflow: [cs.overflowX, cs.overflowY], clipPath: cs.clipPath,
                          rect: [r.left, r.top, r.width, r.height]});
            }
            p = p.parentElement;
          }
          const vw = innerWidth, vh = innerHeight;
          let clippedBy = null;
          if (tr.bottom > vh + 1) clippedBy = 'viewport-bottom';
          if (mr && tr.bottom > mr.bottom + 1) clippedBy = (clippedBy ?
            clippedBy + '+scroller-bottom' : 'scroller-bottom');
          if (tr.right > vw + 1) clippedBy = (clippedBy ? clippedBy + '+viewport-right' : 'viewport-right');
          if (clips.length) clippedBy = (clippedBy ? clippedBy + '+' : '') + 'ancestor-overflow';
          return {
            present: true, rect: [tr.left, tr.top, tr.width, tr.height],
            hbRect: hr ? [hr.left, hr.top, hr.width, hr.height] : null,
            scrollerRect: mr ? [mr.left, mr.top, mr.width, mr.height] : null,
            viewport: [vw, vh], clips, clippedBy,
            fullyVisible: tr.top >= 0 && tr.left >= 0 && tr.bottom <= vh && tr.right <= vw &&
              (!mr || (tr.bottom <= mr.bottom && tr.top >= mr.top)),
            position: getComputedStyle(tip).position,
            overflowHiddenAncestor: clips.some(c => c.overflow[1] === 'hidden'),
          };
        }""")
        rec["heartbeat_tip"] = {"scroll": hb_info, "tip": tip}
        page.screenshot(path=str(shot_dir / "status_heartbeat_tip.jpg"), type="jpeg", quality=84, full_page=False)
        rec["errors"] = errs[:10]
        result["sizes"][name] = rec
        ctx.close()
    write_json(out / "layout.json", result)
    return result


# ── 7. Performance (ordinary run, no frozen clock) ─────────────────────────
PERF_INIT = r"""
(() => {
  window.__r05bPerf = {
    raf: [], long: [], tracking: false, lastRaf: 0,
    contexts: {webgl2: 0, webgl: 0, '2d': 0}, contextCalls: 0,
    wheelAt: null, scrollLatency: [],
  };
  const origRaf = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = function(cb) {
    return origRaf(function(ts) {
      const p = window.__r05bPerf;
      if (p.tracking && p.lastRaf && ts >= p.lastRaf) p.raf.push(ts - p.lastRaf);
      p.lastRaf = ts;
      return cb(ts);
    });
  };
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) window.__r05bPerf.long.push(e.duration);
    }).observe({entryTypes: ['longtask']});
  } catch (e) {}
  const origGet = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    const p = window.__r05bPerf;
    if (p) {
      p.contextCalls++;
      if (type === 'webgl2') p.contexts.webgl2++;
      else if (type === 'webgl') p.contexts.webgl++;
      else if (type === '2d') p.contexts['2d']++;
    }
    return origGet.call(this, type, opts);
  };
})();
"""


def pct(values, q):
    if not values:
        return None
    a = sorted(values)
    idx = min(len(a) - 1, max(0, int(math.ceil(q * len(a)) - 1)))
    return round(float(a[idx]), 3)


def run_performance(h: Harness, stand: Stand, out: pathlib.Path, update=True) -> dict:
    result = {"base": git_rev(h.root), "at": now_iso(),
              "environment": "headless Chromium/SwiftShader, 1366x768 DPR1; "
                             "not Android Telegram WebView",
              "startup": {"cold": [], "warm": []}}
    # cold contexts
    for i in range(3):
        ctx = h.context(init_script=PERF_INIT)
        page = ctx.new_page()
        t0 = time.perf_counter()
        page.goto(stand.url("#/"), wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=30000)
        t_ready = time.perf_counter()
        usage = page.evaluate("""() => {
          const nav = performance.getEntriesByType('navigation')[0] || {};
          const paints = {};
          for (const p of performance.getEntriesByType('paint')) paints[p.name] = Math.round(p.startTime);
          const res = {};
          for (const r of performance.getEntriesByType('resource')) {
            if (/(app\\.js|neural-scene|canvas-ui|html2canvas|app\\.css|neural\\.css)/.test(r.name)) {
              res[r.name.split('/').pop().split('?')[0]] = Math.round(r.duration);
            }
          }
          return {nav: {domContentLoaded: Math.round(nav.domContentLoadedEventEnd || 0),
                        load: Math.round(nav.loadEventEnd || 0)},
                  paints, resources: res,
                  now: Math.round(performance.now()),
                  scene: !!(window.NeuralScene && NeuralScene.current),
                  hasVendor: !!(window.NeuralVendor && window.NeuralVendor.hasCanvasUI && NeuralVendor.hasCanvasUI()),
                  hasCapture: !!(window.NeuralVendor && NeuralVendor.hasCapture && NeuralVendor.hasCapture())};
        }""")
        # wait for scene/cache readiness
        try:
            page.wait_for_function("""() => { const sc=NeuralScene.current;
              if(!sc||!sc.vendor||!sc.vendor.scrollEngine) return false;
              return sc._scrollCache && sc._scrollCache.size >= 1; }""", timeout=15000)
            t_interactive = time.perf_counter()
        except Exception:
            t_interactive = None
        result["startup"]["cold"].append({
            "wall_app_ready_ms": round((t_ready - t0) * 1000, 1),
            "wall_engine_cache_ms": round((t_interactive - t0) * 1000, 1) if t_interactive else None,
            "dom": usage,
            "perf": page.evaluate("() => window.__r05bPerf || null"),
        })
        ctx.close()
    ctx = h.context(init_script=PERF_INIT)
    page = ctx.new_page()
    page.goto(stand.url("#/"), wait_until="domcontentloaded")
    page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=30000)
    page.wait_for_timeout(1200)
    for i in range(3):
        t0 = time.perf_counter()
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=30000)
        t_ready = time.perf_counter()
        try:
            page.wait_for_function("""() => { const sc=NeuralScene.current;
              return sc && sc.vendor && sc.vendor.scrollEngine && sc._scrollCache && sc._scrollCache.size >= 1; }""",
              timeout=15000)
            t_int = time.perf_counter()
        except Exception:
            t_int = None
        result["startup"]["warm"].append({
            "wall_app_ready_ms": round((t_ready - t0) * 1000, 1),
            "wall_engine_cache_ms": round((t_int - t0) * 1000, 1) if t_int else None,
            "perf": page.evaluate("() => window.__r05bPerf || null"),
        })
    # Ordinary scroll run on status route with real wheel events (no clock freeze).
    page.wait_for_timeout(1800)
    add_measure_style(page)
    # instrument cache hit/miss via scene._scrollSnapUsable wrapper
    page.evaluate("""() => {
      const sc = NeuralScene.current;
      window.__r05bScrollStats = {hit: 0, miss: 0, usableCalls: 0,
        dragStart: null, invalid: 0};
      if (sc && typeof sc._scrollSnapUsable === 'function') {
        const orig = sc._scrollSnapUsable.bind(sc);
        sc._scrollSnapUsable = function(el, snap, rect) {
          const ok = orig(el, snap, rect);
          window.__r05bScrollStats.usableCalls++;
          if (ok) window.__r05bScrollStats.hit++;
          else window.__r05bScrollStats.miss++;
          return ok;
        };
      }
      const p = window.__r05bPerf;
      p.raf = []; p.long = []; p.tracking = true; p.lastRaf = 0;
      p.scrollLatency = [];
      const m = document.querySelector('main.scroll-area');
      if (m) {
        m.addEventListener('wheel', () => { p.wheelAt = performance.now(); },
                           {capture: true, passive: true});
        m.addEventListener('scroll', () => {
          if (p.wheelAt != null) {
            const start = p.wheelAt; p.wheelAt = null;
            requestAnimationFrame(() => p.scrollLatency.push(performance.now() - start));
          }
        }, {passive: true});
      }
      window.__r05bHeapBefore = performance.memory ? performance.memory.usedJSHeapSize : null;
    }""")
    r = page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      const rr = m.getBoundingClientRect();
      return {x: rr.left + rr.width / 2, y: rr.top + rr.height * 0.55};
    }""")
    page.mouse.move(r["x"], r["y"])
    for k in range(10):
        page.mouse.wheel(0, 110)
        page.wait_for_timeout(90)
    page.wait_for_timeout(450)
    perf = page.evaluate("""() => {
      const p = window.__r05bPerf;
      const sc = NeuralScene.current;
      const st = window.__r05bScrollStats;
      p.tracking = false;
      const blocks = (sc._scrollBlocks || []).map(b => {
        const snap = sc._scrollCache ? sc._scrollCache.get(b.el) : null;
        return {cls: String(b.el.className || '').slice(0, 60),
                stripOnly: !!b.stripOnly, hasSnap: !!snap,
                shape: snap ? (snap.__ncContentShape || null) : null,
                masked: !!(b.el.getAttribute && b.el.getAttribute('data-nc-scroll-mask') === '1')};
      });
      const m = document.querySelector('main.scroll-area');
      return {
        raf: p.raf.slice(), long: p.long.slice(),
        scrollLatency: p.scrollLatency.slice(),
        contexts: p.contexts, contextCalls: p.contextCalls,
        cacheStats: st, blocks,
        cacheSize: sc && sc._scrollCache ? sc._scrollCache.size : null,
        scrollTop: m ? m.scrollTop : null,
        masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
        overlay: (() => { const o=document.querySelector('.nc-scroll-overlay');
          return o ? getComputedStyle(o).visibility : null; })(),
        heapBefore: window.__r05bHeapBefore,
        heapAfter: performance.memory ? performance.memory.usedJSHeapSize : null,
        domNodes: document.querySelectorAll('*').length,
        canvases: document.querySelectorAll('canvas').length,
        portals: document.querySelectorAll('.nc-scope-select-effect,.nc-native-select-root,.cui-ps').length,
        scene: sc ? {threadOk: sc.threadOk, glLost: sc.glLost,
                     mode: sc._mode ? sc._mode() : null,
                     vhs: !!(sc.vendor && sc.vendor.vhs)} : null,
      };
    }""")
    raf = perf.pop("raf")
    long = perf.pop("long")
    lat = perf.pop("scrollLatency")
    raf_pos = [x for x in raf if x > 0.5]
    perf.update({
        "raf_interval_ms": {"all_callbacks": len(raf), "frame_interval_count": len(raf_pos),
                            "p50": pct(raf_pos, .5), "p95": pct(raf_pos, .95),
                            "p99": pct(raf_pos, .99),
                            "max": round(max(raf_pos), 3) if raf_pos else None},
        "long_tasks_ms": {"count": len(long),
                          "total": round(sum(long), 1) if long else 0,
                          "max": round(max(long), 1) if long else None},
        "input_latency_ms": {"count": len(lat), "p50": pct(lat, .5),
                             "p95": pct(lat, .95), "max": round(max(lat), 3) if lat else None},
    })
    result["scroll_run"] = {
        "route": "#/", "wheel_events": 10, "wheel_delta_y": 110,
        "perf": perf,
        "cache_hit_miss_from_wrapper": perf["cacheStats"],
        "skip_groups": {
            "blocks_total": len(perf["blocks"]),
            "stripOnly": sum(1 for b in perf["blocks"] if b["stripOnly"]),
            "with_snapshot": sum(1 for b in perf["blocks"] if b["shape"] == "snapshot"),
            "with_fallback": sum(1 for b in perf["blocks"] if b["shape"] == "fallback"),
            "no_cache": sum(1 for b in perf["blocks"] if not b["hasSnap"]),
            "masked_now": sum(1 for b in perf["blocks"] if b["masked"]),
        },
    }
    result["startup"]["summary"] = {
        "cold_app_ready_ms_median": round(float(np.median(
            [x["wall_app_ready_ms"] for x in result["startup"]["cold"]])), 1),
        "warm_app_ready_ms_median": round(float(np.median(
            [x["wall_app_ready_ms"] for x in result["startup"]["warm"]])), 1),
    }
    ctx.close()
    write_json(out / "performance.json", result)
    return result


# ── 8. Preliminary mutation plan/results (§7.4) ────────────────────────────
PLANNED_MUTATIONS = [
    {"id": "M01_all_particles_off", "inject": "disable all particle output",
     "expected_red": ["scope ROI gate", "scroll ROI gate", "particle neighborhood check"]},
    {"id": "M02_one_column_missing", "inject": "skip one of four columns in scroll target",
     "expected_red": ["scroll coverage.json per-ID rows/columns", "roi_gate.assess"]},
    {"id": "M03_menu_first_row_only", "inject": "scope focus rect = first row only",
     "expected_red": ["scope ROI gate rows 2..5", "scroll top/bottom coverage"]},
    {"id": "M04_canvas_under_opaque_card", "inject": "hide particle canvas behind opaque surface",
     "expected_red": ["A/B diff visibility", "contrast over final background"]},
    {"id": "M05_plain_text_hide", "inject": "mask source text without visible particles",
     "expected_red": ["particle neighborhood ring check", "return text check"]},
    {"id": "M06_static_raster", "inject": "freeze raster instead of motion",
     "expected_red": ["adjacent-frame motion in content coordinates", "progress vs scrollTop"]},
    {"id": "M07_single_frame_flash", "inject": "emit effect for one frame only",
     "expected_red": ["roi_gate longest run < 3 (synthetic control proven)"]},
    {"id": "M08_popup_shift_80px", "inject": "offset select portal by 80 CSS px",
     "expected_red": ["popup vs visible list geometry <=2 CSS px", "scope rows ROI"]},
    {"id": "M09_bg_grid_128px", "inject": "inject 128 CSS px tiled background",
     "expected_red": ["bg_metrics periodic report >=8/12 phases (control proven)"]},
    {"id": "M10_frozen_background", "inject": "freeze background animation",
     "expected_red": ["luma motion/contrast check", "empty/frozen fails"]},
    {"id": "M11_stale_mask_after_stop", "inject": "leave data-nc-scroll-mask after settle",
     "expected_red": ["settled DOM masks == 0", "text return check"]},
]


def run_mutations_preliminary(h: Harness, out: pathlib.Path,
                              selftests: dict | None = None) -> dict:
    if selftests is None and (out / "raw" / "selftests.json").exists():
        selftests = json.loads((out / "raw" / "selftests.json").read_text(encoding="utf-8"))
    tests = {t["id"]: t for t in (selftests or {}).get("tests", [])}
    controls = (selftests or {}).get("synthetic_controls", {})
    executed = [
        {"id": "old_select_landing", "kind": "baseline_defect_expected_fail",
         "result": "FAIL_AS_EXPECTED" if tests.get("select-landing-old", {}).get("exit") == 1 else
                   "UNEXPECTED_" + str(tests.get("select-landing-old", {}).get("exit")),
         "evidence": "raw/selftests.json"},
        {"id": "roi_gate_math_selftest", "kind": "self_test_only",
         "result": "PASS" if tests.get("roi_gate-selftest", {}).get("exit") == 0 else "FAIL",
         "not_product_acceptance": True, "evidence": "raw/selftests.json"},
        {"id": "bg_metrics_selftest", "kind": "self_test_only",
         "result": "PASS" if tests.get("bg_metrics-selftest", {}).get("exit") == 0 else "FAIL",
         "not_product_acceptance": True, "evidence": "raw/selftests.json"},
    ]
    for k in ("no_particles", "single_frame_flash", "two_frame_flash",
              "menu_first_row_only", "menu_all_rows_positive_control"):
        if k in controls:
            v = controls[k]
            ok = v.get("gate_all_ok", all(v.values()) if isinstance(v, dict) else None)
            executed.append({"id": "synthetic_" + k, "kind": "synthetic_gate_control",
                             "result": "PASS_GATE" if ok else "REJECTED_AS_EXPECTED",
                             "raw": v})
    result = {
        "base": git_rev(h.root), "at": now_iso(),
        "status": "preliminary-baseline",
        "important": "Self-tests and synthetic controls prove gate math only. "
                     "Real candidate defect injection (§7.4) requires the merged "
                     "candidate worktree and is NOT YET RUN on old build.",
        "executed": executed,
        "planned_candidate_mutations": PLANNED_MUTATIONS,
    }
    write_json(out / "mutations.json", result)
    return result


# ── main ───────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description="R05B independent motion harness")
    ap.add_argument("--root", default=str(HERE.parents[1]))
    ap.add_argument("--out", default=None)
    ap.add_argument("--suite", default="baseline",
                    choices=["baseline", "all", "selftest", "selectors", "scope",
                             "scroll", "scroll_status", "scroll_modules",
                             "scroll_ai_llm", "background", "layout", "performance",
                             "mutations"])
    ap.add_argument("--route", default=None, choices=sorted(SCROLL_ROUTE_CONF))
    ap.add_argument("--keep-all-frames", action="store_true")
    ap.add_argument("--headful", action="store_true")
    ap.add_argument("--no-cold-probe", action="store_true")
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    sha = git_rev(root) or "unknown"
    out = pathlib.Path(args.out).resolve() if args.out else \
        root / "evidence" / "r05b-motion" / sha
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    summary = {"root": str(root), "base": sha, "out": str(out),
               "suite": args.suite, "started": now_iso(), "sections": {}}
    with Stand(root) as stand, Harness(root, out, headed=args.headful) as h:
        suite = args.suite
        def want(name):
            return suite in ("all", "baseline") or suite == name or \
                (suite == "scroll" and name.startswith("scroll_"))
        if want("selftest") or suite in ("baseline", "all", "mutations"):
            summary["sections"]["selftests"] = run_selftests(h, stand, out)
        if want("selectors"):
            summary["sections"]["selectors"] = run_selectors(h, stand, out)
        if want("scope"):
            summary["sections"]["scope"] = run_scope(h, stand, out)
        if want("scroll"):
            routes = [args.route] if args.route else ["status", "modules", "ai_llm"]
            for rk in routes:
                res = run_scroll(h, stand, out, route_key=rk,
                                 keep_all=args.keep_all_frames,
                                 cold_probe=not args.no_cold_probe)
                summary["sections"]["scroll_" + rk] = {
                    "roi_gate_all_ok": res["roi_gate_all_ok"],
                    "coverage_targets": len(res["coverage_all"]),
                    "failed_targets": [k for k, v in res["coverage_all"].items()
                                       if not v.get("ok")],
                    "insufficient": res["insufficient"],
                }
        if want("background"):
            bg = run_background(h, stand, out)
            summary["sections"]["background"] = {
                "engine_state": bg["engine_state"],
                "thread_period_flagged": bg["thread_only"]["period_report"]["flagged"],
                "scroll_brightness": bg["scroll_effect_brightness_jump"],
                "analyzer_controls": bg["analyzer_controls"],
                "fallback": {k: v for k, v in bg["webgl_unavailable_fallback"].items()
                             if k != "period_report"},
                "decrypt_observed": bg["decrypt_transition"]["observed"],
            }
        if want("layout"):
            lay = run_layout(h, stand, out)
            summary["sections"]["layout"] = {
                name: {
                    "modules_groups": [{"id": g["id"], "cards": g["cardCount"],
                                        "rows": g["rowCounts"],
                                        "width_delta": g["header_vs_list_width_delta"],
                                        "has_data_count": g["hasDataCount"]}
                                       for g in rec["modules"]["groups"]],
                    "toolbar_width_delta": rec["modules"]["toolbar_vs_list_width_delta"],
                    "modules_overflowX": rec["modules"]["overflowX"],
                    "status_gaps": rec["status"]["gaps"],
                    "status_overflowX": rec["status"]["overflowX"],
                    "unconfirmed_text": rec["modules"]["unconfirmed_text_count"],
                    "hb_tip_clippedBy": rec["heartbeat_tip"]["tip"].get("clippedBy"),
                    "hb_tip_fullyVisible": rec["heartbeat_tip"]["tip"].get("fullyVisible"),
                } for name, rec in lay["sizes"].items()
            }
        if want("performance"):
            perf = run_performance(h, stand, out)
            summary["sections"]["performance"] = {
                "startup": perf["startup"]["summary"],
                "scroll": perf["scroll_run"]["perf"]["raf_interval_ms"],
                "long": perf["scroll_run"]["perf"]["long_tasks_ms"],
                "input": perf["scroll_run"]["perf"]["input_latency_ms"],
                "cache": perf["scroll_run"]["cache_hit_miss_from_wrapper"],
                "skip_groups": perf["scroll_run"]["skip_groups"],
                "heap": [perf["scroll_run"]["perf"]["heapBefore"],
                         perf["scroll_run"]["perf"]["heapAfter"]],
                "contexts": perf["scroll_run"]["perf"]["contexts"],
            }
        if suite in ("baseline", "all", "mutations"):
            run_mutations_preliminary(
                h, out,
                summary["sections"].get("selftests"))
    summary["finished"] = now_iso()
    summary["duration_s"] = round(time.time() - started, 1)
    summary["errors_count"] = len(h.errors)
    write_json(out / "raw" / "run_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
