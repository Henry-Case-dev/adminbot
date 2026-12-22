"""R05B-SCROLL addendum §2.3 browser acceptance checks (S1-S5).

Uses the existing isolated R04-01 fixture page (real neural.css/neural-scene/
Canvas UI bundle) and the R04-06 app fixture server for Status/Modules/Analytics
routes. Headless Chromium + SwiftShader only; no production/Telegram/network.
S6 mutation check lives in plans/features/r05b-scroll/evidence/scripts.
"""
from __future__ import annotations

import datetime as dt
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
R0401_SERVER = ROOT / "plans/features/r04-01/evidence/scripts/fixture_server.py"
R0406_SERVER = ROOT / "plans/features/r04-06/evidence/scripts/fixture_server.py"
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


def _start_server(script: pathlib.Path, path: str):
    port = _free_port()
    srv = subprocess.Popen(
        [sys.executable, str(script), "--port", str(port), "--root", str(ROOT)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    url = f"http://127.0.0.1:{port}{path}"
    for _ in range(120):
        try:
            urllib.request.urlopen(url, timeout=1).read(64)
            break
        except Exception:
            time.sleep(0.05)
    return srv, url


def _stop_server(srv):
    srv.terminate()
    try:
        srv.wait(timeout=3)
    except Exception:
        srv.kill()


@pytest.fixture()
def r04_page():
    srv, url = _start_server(R0401_SERVER, "/test_page.html")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800},
                                      device_scale_factor=1)
            ctx.add_init_script(HOOK)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text[:300]) if m.type == "error" else None)
            page.goto(url, wait_until="load")
            page.wait_for_function(
                "() => window.__r04 && window.NeuralScene && window.NeuralVendor && "
                "window.NeuralVendor.hasCapture && window.NeuralVendor.hasCanvasUI",
                timeout=20000)
            yield page, errors
            browser.close()
    finally:
        _stop_server(srv)


@pytest.fixture()
def app_page():
    srv, url = _start_server(R0406_SERVER, "/web/?fixture_role=global")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                      device_scale_factor=1)
            ctx.add_init_script(HOOK)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text[:300]) if m.type == "error" else None)
            today = dt.date.today()
            buckets = []
            for d in range(14):
                day = (today - dt.timedelta(days=d)).isoformat()
                buckets.append({"d": day, "h": d % 24, "c": (d * 7) % 13,
                                "errs": 1 if d == 3 else 0})
            payload = {"available": True, "timezone": "Europe/Moscow",
                       "buckets": buckets,
                       "total": sum(b["c"] for b in buckets), "errors_total": 1}
            page.route("**/api/analytics/viz/activity*",
                       lambda r: r.fulfill(status=200,
                                           content_type="application/json",
                                           body=json.dumps(payload)))
            page.goto(url, wait_until="domcontentloaded")
            yield page, errors, url
            browser.close()
    finally:
        _stop_server(srv)


ALPHA_JS = """(el) => {
  const sc = NeuralScene.current || window.__r04.scene;
  const out = document.querySelector('.nc-scroll-overlay');
  const src = sc.vendor && sc.vendor.scrollSource;
  if (!el || !out || !src) return {nz: 0, p: 0, missing: true};
  const or = out.getBoundingClientRect(), r = el.getBoundingClientRect();
  const sx = src.width / Math.max(1, or.width), sy = src.height / Math.max(1, or.height);
  const x0 = Math.max(0, Math.floor((r.left - or.left) * sx));
  const y0 = Math.max(0, Math.floor((r.top - or.top) * sy));
  const x1 = Math.min(src.width, Math.ceil((r.right - or.left) * sx));
  const y1 = Math.min(src.height, Math.ceil((r.bottom - or.top) * sy));
  if (x1 <= x0 || y1 <= y0) return {nz: 0, p: 0, box: [x0, y0, x1, y1]};
  const d = src.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
  let nz = 0;
  for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
  return {nz, p: (x1 - x0) * (y1 - y0), box: [x0, y0, x1, y1]};
}"""


def test_s1_anchored_surface_and_rapid_reverse(r04_page):
    page, errors = r04_page
    pre = page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      return {scrollH: m.scrollHeight, clientH: m.clientHeight};
    }""")
    init = page.evaluate("() => window.__r04.init()")
    assert init["hasEngine"] and init["hasCapture"]
    page.wait_for_timeout(500)
    # Adding the anchored surface must not change the scroll height.
    post = page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      const out = document.querySelector('.nc-scroll-overlay');
      return {scrollH: m.scrollHeight, clientH: m.clientHeight,
              position: getComputedStyle(out).position};
    }""")
    assert post["scrollH"] == pre["scrollH"], (pre, post)
    assert post["position"] == "absolute"
    # Synchronous native anchoring: the overlay and a card must move together
    # even before the next animation frame (the fixed-canvas defect).
    native = page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      const out = document.querySelector('.nc-scroll-overlay');
      const card = document.querySelector('[data-card="4"]');
      const o1 = out.getBoundingClientRect(), c1 = card.getBoundingClientRect();
      m.scrollTop = 700;
      const o2 = out.getBoundingClientRect(), c2 = card.getBoundingClientRect();
      return {dOut: o2.top - o1.top, dCard: c2.top - c1.top, top: m.scrollTop};
    }""")
    assert abs(native["dOut"] - native["dCard"]) <= 0.5, native
    # Rapid scroll reversal with real scroll events + frames (S1).
    frames = page.evaluate("""async () => {
      const m = document.querySelector('main.scroll-area');
      const sc = window.__r04.scene;
      const out = document.querySelector('.nc-scroll-overlay');
      const samples = [];
      const seq = [350, 900, 1350, 700, 260, 820, 1240, 540, 180, 760];
      for (const pos of seq) {
        m.scrollTop = pos;
        m.dispatchEvent(new Event('scroll'));
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        const prep = sc._fxPreparedFrame;
        const conf = sc._fxConfirmedFrame;
        const mr = m.getBoundingClientRect();
        samples.push({
          pos: m.scrollTop,
          prepTop: prep && prep.top,
          prepLeft: prep && prep.left,
          prepEpoch: prep && prep.epoch,
          prepLayout: prep && prep.layoutRevision,
          layout: sc.layoutRevision,
          prepSurfTop: prep && prep.surfaceDocTop,
          overlayTopDelta: prep ? (out.getBoundingClientRect().top - mr.top) : null,
          expectedOverlayDelta: prep ? (prep.surfaceDocTop - m.scrollTop) : null,
          masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
          headerMask: document.querySelector('.test-header').hasAttribute('data-nc-scroll-mask'),
          footerMask: document.querySelector('.test-footer').hasAttribute('data-nc-scroll-mask'),
          visible: out.style.visibility,
          confOk: !conf || Math.abs(conf.top - m.scrollTop) <= 0.75
        });
      }
      return samples;
    }""")
    for fr in frames:
        assert fr["prepTop"] is not None
        assert abs(fr["prepTop"] - fr["pos"]) <= 0.75, fr
        assert fr["prepEpoch"] is not None and fr["prepLayout"] == fr["layout"], fr
        assert abs(fr["overlayTopDelta"] - fr["expectedOverlayDelta"]) <= 1.0, fr
        assert fr["visible"] == "visible" or fr["masks"] == 0, fr
        assert fr["headerMask"] is False and fr["footerMask"] is False, fr
        assert fr["confOk"], fr
    # Source raster must be non-empty and opaque-card-free in active frames.
    active = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const src = sc.vendor.scrollSource;
      const d = src.getContext('2d').getImageData(0, 0, src.width, src.height).data;
      let nz = 0, opaque = 0, total = 0;
      for (let i = 3; i < d.length; i += 4) { total++; if (d[i] > 8) nz++; if (d[i] > 250) opaque++; }
      return {nz, opaque, total, overlay: document.querySelector('.nc-scroll-overlay').style.visibility,
              masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
              misses: sc._fxMetrics.misses};
    }""")
    assert active["nz"] > 0 and active["masks"] > 0, active
    assert active["opaque"] < active["total"] * 0.5, active
    # Idle settle returns to clean native DOM.
    page.wait_for_timeout(800)
    settled = page.evaluate("""() => ({
      overlay: document.querySelector('.nc-scroll-overlay').style.visibility,
      masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
      effect: document.querySelector('.app-shell').hasAttribute('data-scroll-effect')
    })""")
    assert settled["overlay"] == "hidden" and settled["masks"] == 0, settled
    assert errors == []


S2_INJECT = """() => {
  const sc = window.__r04.scene;
  const style = document.createElement('style');
  style.id = 's2-no-letters';
  style.textContent = '.test-title,.test-line,.test-big,.test-mono,.test-link,.test-btn,.s2-hide-text' +
    '{color:transparent!important;-webkit-text-fill-color:transparent!important;text-shadow:none!important;}';
  document.head.appendChild(style);
  function makeGroup(tag) {
    const g = document.createElement('div');
    g.setAttribute('data-s2-group', tag);
    g.style.cssText = 'display:flex;flex-wrap:wrap;gap:8px;align-items:center;width:100%;margin:8px 0;';
    g.innerHTML =
      '<div data-s2="line" style="width:150px;height:26px;border:2px solid rgb(0,255,0);background:transparent"></div>' +
      '<div data-s2="fill" style="width:110px;height:16px;background:rgb(255,0,0)"></div>' +
      '<div data-s2="grad" style="width:150px;height:12px;background:linear-gradient(90deg, rgb(0,120,255), rgb(255,200,0))"></div>' +
      '<div data-s2="radial" style="width:18px;height:18px;background:radial-gradient(circle, rgb(255,255,0), rgb(0,0,0))"></div>' +
      '<span data-s2="toggle" class="ctl-toggle__track" style="display:block;width:44px;height:24px;background:rgb(0,128,0);border:2px solid rgb(255,255,0)"></span>' +
      '<button data-s2="cell" type="button" class="viz-heat__cell viz-heat__cell--l4" style="display:block;width:24px;height:24px;background-color:rgb(139,111,232)"></button>' +
      '<svg data-s2="svg" width="36" height="36" viewBox="0 0 24 24" style="display:block"><circle cx="10" cy="10" r="8" fill="#ff00ff"></circle><path d="M3 21 L21 3" fill="none" stroke="#00ffff" stroke-width="2"></path></svg>' +
      '<canvas data-s2="canvas" data-fx-safe-canvas width="40" height="28" style="display:block"></canvas>' +
      '<canvas data-s2="privcanvas" width="40" height="28" style="display:block"></canvas>' +
      '<button data-s2="btn" type="button" class="s2-hide-text" style="background:rgb(20,40,60);border:2px solid rgb(200,200,255);padding:4px 8px">Нажать</button>' +
      '<div data-s2="hiddentext" class="s2-hide-text" style="width:160px;height:20px;font:15px/20px system-ui,sans-serif">Скрытые буквы</div>';
    const cv = g.querySelector('[data-s2="canvas"]');
    const cx = cv.getContext('2d'); cx.fillStyle = '#00ff00'; cx.fillRect(4, 4, 32, 20);
    const pv = g.querySelector('[data-s2="privcanvas"]');
    const px = pv.getContext('2d'); px.fillStyle = '#00ffff'; px.fillRect(0, 0, 40, 28);
    return g;
  }
  document.querySelector('[data-card="0"] .test-inner').appendChild(makeGroup('top'));
  document.querySelector('[data-card="6"] .test-inner').appendChild(makeGroup('bottom'));
  sc._invalidateScrollCache();
  sc._layoutScrollViewport();
  sc._buildScrollBlocks();
  return true;
}"""

S2_INSPECT = """({tag}) => {
  const sc = window.__r04.scene;
  const group = document.querySelector('[data-s2-group="' + tag + '"]');
  const out = document.querySelector('.nc-scroll-overlay');
  const src = sc.vendor.scrollSource;
  const or = out.getBoundingClientRect();
  const sx = src.width / Math.max(1, or.width), sy = src.height / Math.max(1, or.height);
  function alpha(el) {
    const r = el.getBoundingClientRect();
    const x0 = Math.max(0, Math.floor((r.left - or.left) * sx));
    const y0 = Math.max(0, Math.floor((r.top - or.top) * sy));
    const x1 = Math.min(src.width, Math.ceil((r.right - or.left) * sx));
    const y1 = Math.min(src.height, Math.ceil((r.bottom - or.top) * sy));
    if (x1 <= x0 || y1 <= y0) return 0;
    const d = src.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
    let nz = 0;
    for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
    return nz;
  }
  const result = {overlay: out.style.visibility, items: {}};
  for (const name of ['line', 'fill', 'grad', 'radial', 'toggle', 'cell', 'btn', 'hiddentext', 'privcanvas']) {
    const el = group.querySelector('[data-s2="' + name + '"]');
    result.items[name] = {
      roles: sc._scrollBlocks.filter(r => r.el === el).map(r => r.role),
      attrs: [...el.attributes].filter(a => a.name.indexOf('mask') >= 0).map(a => a.name + '=' + a.value),
      alpha: alpha(el),
      rect: (() => { const r = el.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })()
    };
  }
  const svg = group.querySelector('[data-s2="svg"]');
  const shapes = [...svg.querySelectorAll('circle,path')].map(s => ({
    tag: s.tagName,
    roles: sc._scrollBlocks.filter(r => r.el === s).map(r => r.role),
    attrs: [...s.attributes].filter(a => a.name.indexOf('mask') >= 0).map(a => a.name + '=' + a.value)
  }));
  const cam = group.querySelector('[data-s2="canvas"]');
  result.items.canvas = {
    roles: sc._scrollBlocks.filter(r => r.el === cam).map(r => r.role),
    attrs: [...cam.attributes].filter(a => a.name.indexOf('mask') >= 0).map(a => a.name + '=' + a.value),
    alpha: alpha(cam)
  };
  result.svgShapes = shapes;
  return result;
}"""


@pytest.mark.parametrize("zone", ["top", "bottom"])
def test_s2_no_letters_graphics_both_zones(r04_page, zone):
    page, errors = r04_page
    page.evaluate("() => window.__r04.init()")
    page.wait_for_timeout(350)
    page.evaluate(S2_INJECT)
    page.wait_for_timeout(250)
    target_top = page.evaluate("""({tag}) => {
      const sc = window.__r04.scene;
      const m = document.querySelector('main.scroll-area');
      const group = document.querySelector('[data-s2-group="' + tag + '"]');
      const mr = m.getBoundingClientRect();
      const gr = group.getBoundingClientRect();
      const band = Math.min(m.clientHeight * 0.32, Math.max(88, Math.min(196, m.clientHeight * 0.23)));
      const relTop = gr.top - mr.top;
      const desired = tag === 'top' ? 28 : (m.clientHeight - band + 14);
      m.scrollTop += relTop - desired;
      return m.scrollTop;
    }""", {"tag": zone})
    page.evaluate("(t) => window.__r04.holdPhase(t)", target_top)
    page.wait_for_timeout(300)
    res = page.evaluate(S2_INSPECT, {"tag": zone})
    assert res["overlay"] == "visible", res
    for name, expected_roles in {
        "line": {"line"}, "fill": {"fill"}, "grad": {"fill"}, "radial": {"fill"},
        "toggle": {"fill", "line"}, "cell": {"fill"}, "btn": {"fill", "line"},
        "canvas": {"graphic"},
    }.items():
        item = res["items"][name]
        assert expected_roles.issubset(set(item["roles"])), (zone, name, item)
        assert item["alpha"] > 0, (zone, name, item)
        if "fill" in expected_roles:
            assert ("data-nc-scroll-mask-fill=1" in item["attrs"]) or ("data-nc-scroll-mask-fill=all" in item["attrs"]), (zone, name, item)
        if "line" in expected_roles:
            assert "data-nc-scroll-mask-line=1" in item["attrs"], (zone, name, item)
        if "graphic" in expected_roles:
            assert "data-nc-scroll-mask-graphic=1" in item["attrs"], (zone, name, item)
    # Hidden letters: no ink and no text mask.
    hidden = res["items"]["hiddentext"]
    assert hidden["alpha"] == 0 and not any("mask-text" in a for a in hidden["attrs"]), hidden
    # Arbitrary canvas is never read/captured.
    priv = res["items"]["privcanvas"]
    assert priv["roles"] == [] and priv["alpha"] == 0 and priv["attrs"] == [], priv
    # SVG circle fill + path stroke are independent layers.
    assert any(s["tag"].lower() == "circle" and "fill" in s["roles"] and "data-nc-scroll-mask-fill=1" in s["attrs"] for s in res["svgShapes"]), res
    assert any(s["tag"].lower() == "path" and "line" in s["roles"] and "data-nc-scroll-mask-line=1" in s["attrs"] for s in res["svgShapes"]), res
    # Fixed header/footer are outside the effect.
    fixed = page.evaluate("""() => ({
      header: document.querySelector('.test-header').hasAttribute('data-nc-scroll-mask'),
      footer: document.querySelector('.test-footer').hasAttribute('data-nc-scroll-mask')
    })""")
    assert fixed == {"header": False, "footer": False}
    assert errors == []


def test_s3_cold_delay_reverse_section_switch_and_clean_dom(r04_page):
    page, errors = r04_page
    page.evaluate("() => window.__r04.init()")
    page.evaluate("""() => {
      const sc = window.__r04.scene;
      const orig = window.NeuralVendor.snapshot;
      window.__s3 = {released: false, oldCanvas: null, calls: 0};
      window.NeuralVendor.snapshot = function(el, opts) {
        const p = orig.call(this, el, opts);
        window.__s3.calls++;
        window.__s3.target = el;
        return p.then(canvas => new Promise(resolve => {
          window.__s3.oldCanvas = canvas;
          window.__s3.resolve = () => resolve(canvas);
        }));
      };
      const target = document.querySelector('[data-card="0"] [data-cpu="0"]');
      sc._scrollSettling = true;
      sc._scheduleScrollPrewarm(0);
      window.__s3.target = target;
    }""")
    page.wait_for_function("() => window.__s3 && window.__s3.resolve", timeout=15000)
    # Cold scroll immediately while heavy capture is still pending; reverse.
    cold = page.evaluate("""async () => {
      const m = document.querySelector('main.scroll-area');
      const sc = window.__r04.scene;
      const samples = [];
      for (const pos of [700, 250, 950]) {
        m.scrollTop = pos;
        m.dispatchEvent(new Event('scroll'));
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        const out = document.querySelector('.nc-scroll-overlay');
        const src = sc.vendor.scrollSource;
        let nz = 0;
        const d = src.getContext('2d').getImageData(0, 0, src.width, src.height).data;
        for (let i = 3; i < d.length; i += 4) if (d[i] > 8) { nz++; if (nz > 50) break; }
        samples.push({pos: m.scrollTop, nz, masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
          prep: sc._fxPreparedFrame && sc._fxPreparedFrame.top,
          overlay: out.style.visibility, fast: sc._fxMetrics.fast, misses: sc._fxMetrics.misses});
      }
      return samples;
    }""")
    for s in cold:
        assert s["nz"] > 50, s
        assert s["prep"] is not None and abs(s["prep"] - s["pos"]) <= 0.75, s
    # Section switch before the old snapshot resolves: attachScroll resets epoch.
    switched = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const m = document.querySelector('main.scroll-area');
      sc.attachScroll();
      return {epoch: sc.vendor.scrollEpoch, blocks: (sc._scrollBlocks || []).length, top: m.scrollTop};
    }""")
    assert switched["blocks"] > 0
    # Resolve the stale old capture; it must be ignored.
    page.evaluate("() => window.__s3.resolve()")
    page.wait_for_timeout(250)
    stale = page.evaluate("""() => {
      const sc = window.__r04.scene;
      let hasOld = false;
      sc._scrollCache.forEach(c => { if (c === window.__s3.oldCanvas) hasOld = true; });
      return {hasOld, cache: sc._scrollCache.size, failed: sc._scrollSnapshotFailed.size};
    }""")
    assert stale["hasOld"] is False, stale
    # Settle -> clean native DOM (restore real settle path if holdPhase was used).
    page.evaluate("() => { const sc=window.__r04.scene; sc._settleScrollNow = function(){}; }")
    page.evaluate("() => { const sc=window.__r04.scene; if (sc._scrollSettleTimer) { clearTimeout(sc._scrollSettleTimer); sc._scrollSettleTimer=0; } if (sc._scrollHideTimer) { clearTimeout(sc._scrollHideTimer); sc._scrollHideTimer=0; } sc._scrollSettling = true; sc._settleScrollNow(); }")
    page.wait_for_timeout(800)
    clean = page.evaluate("""() => ({
      overlay: document.querySelector('.nc-scroll-overlay').style.visibility,
      masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
      effect: document.querySelector('.app-shell').hasAttribute('data-scroll-effect')
    })""")
    assert clean["overlay"] == "hidden" and clean["masks"] == 0, clean
    assert errors == []


def test_s4_live_data_resize_font_and_dpr(r04_page):
    page, errors = r04_page
    page.evaluate("() => window.__r04.init()")
    page.wait_for_timeout(350)
    page.evaluate("(t) => window.__r04.holdPhase(t)", 100)
    page.wait_for_timeout(250)
    base = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const el = document.querySelector('[data-cpu="0"]');
      return {rev: sc.layoutRevision, masked: el.hasAttribute('data-nc-scroll-mask-text'),
              blocks: (sc._scrollBlocks || []).length};
    }""")
    assert base["masked"] and base["blocks"] > 0, base
    # Live data mutation: affected block unmasks immediately, then rebuilds.
    page.evaluate("() => window.__r04.setCpu(0, 'CPU 99.9%')")
    page.wait_for_timeout(120)
    mid = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const el = document.querySelector('[data-cpu="0"]');
      return {text: el.textContent, masked: el.hasAttribute('data-nc-scroll-mask-text'),
              overlay: document.querySelector('.nc-scroll-overlay').style.visibility};
    }""")
    assert mid["text"] == "CPU 99.9%" and mid["masked"] is False, mid
    page.wait_for_timeout(350)
    after_data = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const el = document.querySelector('[data-cpu="0"]');
      const rec = (sc._scrollBlocks || []).find(r => r.el === el && r.role === 'text');
      return {rev: sc.layoutRevision, masked: el.hasAttribute('data-nc-scroll-mask-text'),
              hasRec: !!rec, fast: !!(sc._fxRunGet && sc._fxRunGet(el, 'text'))};
    }""")
    assert after_data["rev"] > base["rev"] and after_data["masked"] and after_data["hasRec"], after_data
    # Wrapped label + font-size change.
    wrap = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const el = document.createElement('div');
      el.className = 'test-line'; el.setAttribute('data-wrap', 'live');
      el.style.cssText = 'width:220px;font:15px/21px system-ui,sans-serif;color:#e9ebef';
      el.textContent = 'Очень длинная подпись с переносами для проверки базовой линии и переноса строк';
      document.querySelector('[data-card="0"] .test-inner').appendChild(el);
      sc._invalidateScrollCache(); sc._layoutScrollViewport(); sc._buildScrollBlocks();
      const rec = (sc._scrollBlocks || []).find(r => r.el === el && r.role === 'text');
      const s1 = rec && sc._captureScrollBlock(el, rec);
      el.style.font = '19px/25px system-ui,sans-serif';
      sc._invalidateScrollBlock(el);
      const rec2 = (sc._scrollBlocks || []).find(r => r.el === el && r.role === 'text');
      const s2 = rec2 && sc._captureScrollBlock(el, rec2);
      return {h1: s1 && s1.height, h2: s2 && s2.height, w: s1 && s1.width,
              recParts: rec && rec.textParts.length, rec2Parts: rec2 && rec2.textParts.length};
    }""")
    assert wrap["recParts"] >= 1 and wrap["rec2Parts"] >= 1, wrap
    assert wrap["h2"] and wrap["h1"] and wrap["h2"] > wrap["h1"], wrap
    # Viewport resize updates layoutRevision, surface width/height, blocks and masks.
    page.set_viewport_size({"width": 900, "height": 700})
    page.wait_for_timeout(500)
    resized = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const m = document.querySelector('main.scroll-area');
      const out = document.querySelector('.nc-scroll-overlay');
      const r = out.getBoundingClientRect();
      const prep = sc._fxPreparedFrame;
      return {rev: sc.layoutRevision, blocks: (sc._scrollBlocks || []).length,
              client: [m.clientWidth, m.clientHeight], outW: Math.round(r.width),
              outH: Math.round(r.height), srcW: sc.vendor.scrollSource.width,
              prepW: prep && prep.width, prepH: prep && prep.height,
              surfH: prep && prep.surfaceHeight, scrollH: m.scrollHeight,
              masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
              overlay: out.style.visibility, outPos: getComputedStyle(out).position};
    }""")
    assert resized["rev"] > after_data["rev"] and resized["blocks"] > 0, resized
    assert resized["outW"] == resized["client"][0] or abs(resized["outW"] - resized["client"][0]) <= 1, resized
    assert resized["prepW"] == resized["client"][0], resized
    assert resized["outPos"] == "absolute" and resized["scrollH"] >= resized["surfH"], resized
    # Theme/font attribute invalidation bumps layoutRevision and rebuilds cache.
    pre_rev = resized["rev"]
    page.evaluate("() => document.documentElement.setAttribute('data-font-scale', '1.2')")
    page.wait_for_timeout(450)
    font = page.evaluate("""() => {
      const sc = window.__r04.scene;
      return {rev: sc.layoutRevision, blocks: (sc._scrollBlocks || []).length,
              cache: sc._scrollCache.size, overlay: document.querySelector('.nc-scroll-overlay').style.visibility};
    }""")
    assert font["rev"] > pre_rev and font["blocks"] > 0, font
    assert errors == []
    # DPR 2 geometry contract on a dedicated context of the same browser.
    url = page.url.split("#")[0]
    ctx2 = page.context.browser.new_context(viewport={"width": 1280, "height": 800},
                                            device_scale_factor=2)
    ctx2.add_init_script(HOOK)
    p2 = ctx2.new_page()
    errs2 = []
    p2.on("pageerror", lambda e: errs2.append(str(e)))
    p2.goto(url, wait_until="load")
    p2.wait_for_function(
        "() => window.__r04 && NeuralScene && NeuralVendor && NeuralVendor.hasCapture()",
        timeout=20000)
    p2.evaluate("() => window.__r04.init()")
    p2.wait_for_timeout(350)
    p2.evaluate("(t) => window.__r04.holdPhase(t)", 700)
    p2.wait_for_timeout(300)
    dpr = p2.evaluate("""() => {
      const sc = window.__r04.scene;
      const out = document.querySelector('.nc-scroll-overlay');
      const prep = sc._fxPreparedFrame;
      return {dpr: window.devicePixelRatio, prepDpr: prep && prep.dpr,
              surfW: prep && prep.surfaceWidth, surfH: prep && prep.surfaceHeight,
              outBuf: [out.width, out.height], outCss: [out.clientWidth, out.clientHeight],
              masks: document.querySelectorAll('[data-nc-scroll-mask]').length};
    }""")
    assert dpr["dpr"] == 2 and dpr["prepDpr"] == 2, dpr
    assert abs(dpr["outBuf"][0] - dpr["surfW"] * 2) <= 2, dpr
    assert abs(dpr["outBuf"][1] - dpr["surfH"] * 2) <= 2, dpr
    assert errs2 == []
    ctx2.close()


def test_s5_errors_privacy_focus_selection_reduced_motion(r04_page):
    page, errors = r04_page
    page.evaluate("() => window.__r04.init()")
    page.wait_for_timeout(500)
    page.evaluate("(t) => window.__r04.holdPhase(t)", 700)
    page.wait_for_timeout(300)
    # Mask only public layers; secret input/log/fixed chrome stay native holes.
    active = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const inp = document.querySelector('[data-secret]');
      const log = document.querySelector('[data-log]');
      const card4 = document.querySelector('[data-card="4"]');
      const out = document.querySelector('.nc-scroll-overlay');
      const src = sc.vendor.scrollSource;
      const or = out.getBoundingClientRect();
      const sx = src.width / Math.max(1, or.width), sy = src.height / Math.max(1, or.height);
      function alphaAt(el) {
        const r = el.getBoundingClientRect();
        const x0 = Math.max(0, Math.floor((r.left - or.left) * sx));
        const y0 = Math.max(0, Math.floor((r.top - or.top) * sy));
        const x1 = Math.min(src.width, Math.ceil((r.right - or.left) * sx));
        const y1 = Math.min(src.height, Math.ceil((r.bottom - or.top) * sy));
        if (x1 <= x0 || y1 <= y0) return 0;
        const d = src.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
        let nz = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
        return nz;
      }
      return {
        overlay: out.style.visibility,
        inpMask: inp.hasAttribute('data-nc-scroll-mask'),
        inpAlpha: alphaAt(inp),
        logMask: log.hasAttribute('data-nc-scroll-mask'),
        logAlpha: alphaAt(log),
        cardMask: card4.hasAttribute('data-nc-scroll-mask'),
        secretValue: inp.value,
        masks: document.querySelectorAll('[data-nc-scroll-mask]').length
      };
    }""")
    assert active["overlay"] == "visible" and active["masks"] > 0, active
    assert active["inpMask"] is False and active["inpAlpha"] == 0, active
    assert active["logMask"] is False and active["logAlpha"] == 0, active
    assert active["secretValue"] == "секретное поле", active
    # Cached heavy card snapshot must not contain the secret input pixels.
    cache_secret = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const card = document.querySelector('[data-card="4"]');
      const inp = document.querySelector('[data-secret]');
      const line = (sc._scrollBlocks || []).find(r => r.el === card && r.role === 'line');
      if (!line) return {missing: true};
      const snap = sc._captureScrollBlock(card, line);
      if (!snap) return {noSnap: true};
      const cr = card.getBoundingClientRect(), ir = inp.getBoundingClientRect();
      const sx = snap.width / Math.max(1, cr.width), sy = snap.height / Math.max(1, cr.height);
      const x0 = Math.max(0, Math.floor((ir.left - cr.left) * sx));
      const y0 = Math.max(0, Math.floor((ir.top - cr.top) * sy));
      const x1 = Math.min(snap.width, Math.ceil((ir.right - cr.left) * sx));
      const y1 = Math.min(snap.height, Math.ceil((ir.bottom - cr.top) * sy));
      if (x1 <= x0 || y1 <= y0) return {empty: true};
      const d = snap.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
      let nz = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
      return {nz, w: snap.width, h: snap.height};
    }""")
    assert cache_secret.get("nz", 0) == 0, cache_secret
    # Click and focus/typing still work; input focus remains native.
    page.locator("[data-test-btn]").click()
    assert page.evaluate("() => window.__btnClicks") == 1
    page.locator("[data-secret]").click()
    page.keyboard.type("XYZ")
    page.wait_for_timeout(100)
    typed = page.evaluate("""() => {
      const inp = document.querySelector('[data-secret]');
      return {val: inp.value, focused: document.activeElement === inp,
              overlay: document.querySelector('.nc-scroll-overlay').style.visibility,
              masks: document.querySelectorAll('[data-nc-scroll-mask]').length};
    }""")
    assert typed["val"] == "секретное полеXYZ" and typed["focused"], typed
    # Selection restores native DOM immediately.
    page.evaluate("""() => {
      const el = document.querySelector('[data-line="4"]');
      const r = document.createRange(); r.selectNodeContents(el);
      const s = getSelection(); s.removeAllRanges(); s.addRange(r);
      document.dispatchEvent(new Event('selectionchange'));
    }""")
    page.wait_for_timeout(120)
    selected = page.evaluate("""() => ({
      overlay: document.querySelector('.nc-scroll-overlay').style.visibility,
      masks: document.querySelectorAll('[data-nc-scroll-mask]').length
    })""")
    assert selected == {"overlay": "hidden", "masks": 0}, selected
    page.evaluate("() => getSelection().removeAllRanges()")
    # Snapshot rejection leaves the fast path working and exposes no errors.
    page.evaluate("(t) => window.__r04.holdPhase(t)", 700)
    page.wait_for_timeout(200)
    page.evaluate("""() => {
      const sc = window.__r04.scene;
      window.__origSnapshot = NeuralVendor.snapshot;
      NeuralVendor.snapshot = function() { return Promise.reject(new Error('simulated reject')); };
      sc._scrollSettling = true;
      sc._scheduleScrollPrewarm(0);
    }""")
    page.evaluate("(t) => window.__r04.holdPhase(t)", 760)
    page.wait_for_timeout(350)
    rejected = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const out = document.querySelector('.nc-scroll-overlay');
      return {overlay: out.style.visibility, masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
              fails: sc._scrollSnapshotFailed.size, blocks: (sc._scrollBlocks || []).length};
    }""")
    assert rejected["blocks"] > 0 and rejected["masks"] > 0, rejected
    page.evaluate("() => { NeuralVendor.snapshot = window.__origSnapshot; }")
    # WebGL context loss clears masks/hides stale output.
    lost = page.evaluate("""() => {
      const sc = window.__r04.scene;
      const out = document.querySelector('.nc-scroll-overlay');
      const gl = out.getContext('webgl2');
      const ext = gl && gl.getExtension('WEBGL_lose_context');
      if (ext) ext.loseContext();
      return {ext: !!ext};
    }""")
    assert lost["ext"]
    page.wait_for_timeout(180)
    loss_state = page.evaluate("""() => ({
      overlay: document.querySelector('.nc-scroll-overlay').style.visibility,
      masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
      lost: !!window.__r04.scene._scrollContextLost
    })""")
    assert loss_state["overlay"] == "hidden" and loss_state["masks"] == 0 and loss_state["lost"], loss_state
    assert errors == []
    # Reduced motion context: static mode, no engine/overlay/masks.
    url = page.url.split("#")[0]
    ctx2 = page.context.browser.new_context(viewport={"width": 1280, "height": 800},
                                            device_scale_factor=1, reduced_motion="reduce")
    p2 = ctx2.new_page()
    errs2 = []
    p2.on("pageerror", lambda e: errs2.append(str(e)))
    p2.goto(url, wait_until="load")
    p2.wait_for_function("() => window.__r04 && NeuralScene && NeuralVendor", timeout=20000)
    init2 = p2.evaluate("() => window.__r04.init()")
    p2.wait_for_timeout(300)
    red = p2.evaluate("""() => {
      const sc = window.__r04.scene;
      const out = document.querySelector('.nc-scroll-overlay');
      return {engine: !!(sc.vendor && sc.vendor.scrollEngine),
              overlay: out ? out.style.visibility : null,
              masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
              reduced: sc.reduced};
    }""")
    assert red["engine"] is False and red["reduced"] is True, red
    assert red["masks"] == 0 and red["overlay"] in (None, "hidden"), red
    assert errs2 == []
    ctx2.close()


def test_real_status_modules_analytics_graphics_and_reverse(app_page):
    page, errors, url = app_page
    page.goto(url + "#/status", wait_until="domcontentloaded")
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')",
                           timeout=30000)
    page.wait_for_function(
        "() => window.NeuralScene && NeuralScene.current && (NeuralScene.current._scrollBlocks || []).length > 100",
        timeout=20000)
    page.wait_for_timeout(1200)
    status = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const heat = [...document.querySelectorAll('[data-viz-heatmap] button[data-viz-cell]')];
      const legend = document.querySelector('[data-viz-heatmap] .viz-heat__legend-cell');
      const ascii = [...document.querySelectorAll('.nc-ascii.nc-progress')].find(e => /Фон|Сон|Контекст/.test(e.textContent || ''));
      const canvas = document.querySelector('.cognition-graph canvas:not(.cog-fx), [data-cog-map] canvas:not(.cog-fx)');
      const geom = document.querySelector('.nc-geometry');
      const roles = (sc._scrollBlocks || []).reduce((m, r) => { m[r.role] = (m[r.role] || 0) + 1; return m; }, {});
      return {
        roles, heatCount: heat.length,
        heatRecs: heat[0] ? sc._scrollBlocks.filter(r => r.el === heat[0]).map(r => r.role) : [],
        legendRecs: legend ? sc._scrollBlocks.filter(r => r.el === legend).map(r => r.role) : [],
        asciiRecs: ascii ? sc._scrollBlocks.filter(r => r.el === ascii).map(r => r.role) : [],
        canvasRecs: canvas ? sc._scrollBlocks.filter(r => r.el === canvas).map(r => r.role) : [],
        geomShapeRecs: (sc._scrollBlocks || []).filter(r => r.svgShape && geom && geom.contains(r.el)).length,
        scrollH: document.querySelector('main.scroll-area').scrollHeight,
        clientH: document.querySelector('main.scroll-area').clientHeight
      };
    }""")
    assert status["heatCount"] >= 300, status
    assert "fill" in status["heatRecs"] and "fill" in status["legendRecs"], status
    assert "text" in status["asciiRecs"], status
    assert "graphic" in status["canvasRecs"], status
    assert status["geomShapeRecs"] >= 1, status
    assert set(status["roles"]).issuperset({"text", "line", "fill", "graphic"}), status
    # Keep this route check on the fast path: heavy snapshot prewarm is
    # exercised separately (R04-01 race/delay) and would compete for the
    # software-GL main thread during the rapid reverse samples.
    page.evaluate("""() => {
      const sc = NeuralScene.current;
      sc._cancelScrollPrewarm();
      sc._scheduleScrollPrewarm = function() {};
    }""")
    page.wait_for_timeout(150)
    # Scroll heatmap into a zone and check layer masks + raster alpha.
    page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      const el = document.querySelector('[data-viz-heatmap] button[data-viz-cell]');
      m.scrollTop += el.getBoundingClientRect().top - m.getBoundingClientRect().top - 90;
      m.dispatchEvent(new Event('scroll'));
    }""")
    page.wait_for_timeout(150)
    page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      m.scrollTop += 25;
      m.dispatchEvent(new Event('scroll'));
    }""")
    page.wait_for_timeout(160)
    heat = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const el = document.querySelector('[data-viz-heatmap] button[data-viz-cell]');
      const out = document.querySelector('.nc-scroll-overlay');
      const src = sc.vendor.scrollSource;
      const or = out.getBoundingClientRect(), r = el.getBoundingClientRect();
      const sx = src.width / or.width, sy = src.height / or.height;
      const x0 = Math.max(0, Math.floor((r.left - or.left) * sx));
      const y0 = Math.max(0, Math.floor((r.top - or.top) * sy));
      const x1 = Math.min(src.width, Math.ceil((r.right - or.left) * sx));
      const y1 = Math.min(src.height, Math.ceil((r.bottom - or.top) * sy));
      let nz = 0;
      if (x1 > x0 && y1 > y0) {
        const d = src.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
        for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
      }
      return {nz, attrs: [...el.attributes].filter(a => a.name.indexOf('mask') >= 0).map(a => a.name),
              bg: getComputedStyle(el).backgroundColor, headerMask: document.querySelector('.main-header').hasAttribute('data-nc-scroll-mask')};
    }""")
    assert heat["nz"] > 0 and "data-nc-scroll-mask-fill" in heat["attrs"], heat
    assert heat["headerMask"] is False, heat
    # Fast reverse on Status: rendered geometry stays with the scroller/cards.
    rev = page.evaluate("""async () => {
      const m = document.querySelector('main.scroll-area');
      const sc = NeuralScene.current;
      const out = document.querySelector('.nc-scroll-overlay');
      const base = m.scrollTop;
      const seq = [base + 500, base - 900, base + 1400, base - 300];
      const samples = [];
      for (const pos of seq) {
        m.scrollTop = Math.max(0, pos);
        m.dispatchEvent(new Event('scroll'));
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        const prep = sc._fxPreparedFrame;
        const mr = m.getBoundingClientRect();
        samples.push({top: m.scrollTop, prepTop: prep && prep.top,
          overlayDelta: prep ? out.getBoundingClientRect().top - mr.top : null,
          expectedDelta: prep ? prep.surfaceDocTop - m.scrollTop : null,
          masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
          visible: out.style.visibility});
      }
      return samples;
    }""")
    for s in rev:
        assert s["prepTop"] is not None and abs(s["prepTop"] - s["top"]) <= 0.75, s
        assert abs(s["overlayDelta"] - s["expectedDelta"]) <= 1.0, s
    # Modules: toggle track/thumb and border layers on real controls.
    page.evaluate("() => location.hash = '#/modules'")
    page.wait_for_function("() => document.querySelector('.module-card')", timeout=20000)
    page.wait_for_timeout(1000)
    modules = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const card = document.querySelector('.module-card');
      const track = document.querySelector('.ctl-toggle__track');
      const thumb = document.querySelector('.ctl-toggle__thumb');
      const recs = (el) => sc._scrollBlocks.filter(r => r.el === el).map(r => r.role);
      const m = document.querySelector('main.scroll-area');
      // put the toggle near the top edge zone
      m.scrollTop += track.getBoundingClientRect().top - m.getBoundingClientRect().top - 160;
      m.dispatchEvent(new Event('scroll'));
      return {card: recs(card), track: recs(track), thumb: recs(thumb)};
    }""")
    assert "line" in modules["card"] and set(modules["track"]) >= {"fill", "line"} and "fill" in modules["thumb"], modules
    page.wait_for_timeout(150)
    page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); m.scrollTop += 25; m.dispatchEvent(new Event('scroll')); }""")
    page.wait_for_timeout(160)
    toggle = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const t = document.querySelector('.ctl-toggle__track');
      const out = document.querySelector('.nc-scroll-overlay');
      const src = sc.vendor.scrollSource;
      const or = out.getBoundingClientRect(), r = t.getBoundingClientRect();
      const sx = src.width / or.width, sy = src.height / or.height;
      const x0 = Math.max(0, Math.floor((r.left - or.left) * sx));
      const y0 = Math.max(0, Math.floor((r.top - or.top) * sy));
      const x1 = Math.min(src.width, Math.ceil((r.right - or.left) * sx));
      const y1 = Math.min(src.height, Math.ceil((r.bottom - or.top) * sy));
      let nz = 0;
      if (x1 > x0 && y1 > y0) {
        const d = src.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
        for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
      }
      return {nz, attrs: [...t.attributes].filter(a => a.name.indexOf('mask') >= 0).map(a => a.name),
              bg: getComputedStyle(t).backgroundColor, border: getComputedStyle(t).borderTopColor};
    }""")
    assert toggle["nz"] > 0 and "data-nc-scroll-mask-fill" in toggle["attrs"] and "data-nc-scroll-mask-line" in toggle["attrs"], toggle
    assert toggle["bg"].replace(" ", "") in ("rgba(0,0,0,0)", "transparent"), toggle
    assert toggle["border"].replace(" ", "") in ("rgba(0,0,0,0)", "transparent"), toggle
    # Analytics -> Модели и расходы: safe key history canvas chart is captured/masked.
    page.evaluate("() => location.hash = '#/oversight'")
    page.wait_for_function("() => document.querySelector('.oversight-tab')", timeout=20000)
    page.wait_for_timeout(700)
    page.evaluate("""() => {
      const b = [...document.querySelectorAll('.oversight-tab')].find(b => /Модели и расходы/.test(b.textContent || ''));
      if (b) b.click();
    }""")
    page.wait_for_function("() => document.querySelector('[data-key-history]')", timeout=20000)
    # Status may have loaded keyHistory before the tab canvas existed; use the
    # ordinary refresh button so Chart.js renders into the mounted canvas.
    page.evaluate("""() => {
      const btn = document.querySelector('[data-key-history] button');
      if (btn) btn.click();
    }""")
    page.wait_for_function(
        "() => { const c = document.querySelector('canvas[data-fx-safe-canvas]'); return c && c.width > 500; }",
        timeout=12000)
    page.wait_for_timeout(500)
    chart = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const m = document.querySelector('main.scroll-area');
      const c = document.querySelector('canvas[data-fx-safe-canvas]');
      m.scrollTop += c.getBoundingClientRect().top - m.getBoundingClientRect().top - 180;
      m.dispatchEvent(new Event('scroll'));
      return {recs: sc._scrollBlocks.filter(r => r.el === c).map(r => r.role), own: [c.width, c.height]};
    }""")
    assert "graphic" in chart["recs"], chart
    page.wait_for_timeout(150)
    page.evaluate("""() => { const m=document.querySelector('main.scroll-area'); m.scrollTop += 25; m.dispatchEvent(new Event('scroll')); }""")
    page.wait_for_timeout(160)
    chart_active = page.evaluate("""() => {
      const sc = NeuralScene.current;
      const c = document.querySelector('canvas[data-fx-safe-canvas]');
      const out = document.querySelector('.nc-scroll-overlay');
      const src = sc.vendor.scrollSource;
      const or = out.getBoundingClientRect(), r = c.getBoundingClientRect();
      const sx = src.width / or.width, sy = src.height / or.height;
      const x0 = Math.max(0, Math.floor((r.left - or.left) * sx));
      const y0 = Math.max(0, Math.floor((r.top - or.top) * sy));
      const x1 = Math.min(src.width, Math.ceil((r.right - or.left) * sx));
      const y1 = Math.min(src.height, Math.ceil((r.bottom - or.top) * sy));
      let nz = 0;
      if (x1 > x0 && y1 > y0) {
        const d = src.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data;
        for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
      }
      return {nz, attrs: [...c.attributes].filter(a => a.name.indexOf('mask') >= 0).map(a => a.name),
              opacity: getComputedStyle(c).opacity};
    }""")
    assert chart_active["nz"] > 0 and "data-nc-scroll-mask-graphic" in chart_active["attrs"], chart_active
    assert chart_active["opacity"] == "0", chart_active
    assert errors == []
