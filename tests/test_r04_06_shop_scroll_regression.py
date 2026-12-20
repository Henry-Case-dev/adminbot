"""R04-06 Shop Particle Scroll regression (320/390/1440).

Verifies on the real web/ Shop storefront + isolated loopback fixture that
Particle Scroll captures real card/header/balance content (nonzero source,
transparent gaps/no full-width backing), masks content-shaped blocks while
leaving nested native buttons/links visible/interactive, and recovers across
cold cache/prewarm and automatic quality levels 0/1/2/0. Skipped when
Playwright/Chromium is unavailable.
"""
from __future__ import annotations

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
SERVER = ROOT / "plans/features/r04-06/evidence/scripts/fixture_server.py"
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


@pytest.fixture(scope="module")
def shop_server():
    port = _free_port()
    srv = subprocess.Popen(
        [sys.executable, str(SERVER), "--port", str(port), "--root", str(ROOT)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    url = f"http://127.0.0.1:{port}/web/"
    for _ in range(100):
        try:
            urllib.request.urlopen(url, timeout=1).read(64)
            break
        except Exception:
            time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            srv.kill()


MEASURE = r"""() => {
  const sc = window.NeuralScene && window.NeuralScene.current;
  const src = sc && sc.vendor ? sc.vendor.scrollSource : null;
  const out = document.querySelector('.nc-scroll-overlay');
  const main = document.querySelector('main.scroll-area');
  if (!src) return {error: 'no scrollSource'};
  const w = src.width, h = src.height;
  let nonzero = 0, opaque = 0, full = 0, maxRun = 0;
  try {
    const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
    const cx = cv.getContext('2d'); cx.drawImage(src, 0, 0);
    const d = cx.getImageData(0, 0, w, h).data;
    for (let y = 0; y < h; y++) {
      let ro = 0, run = 0;
      for (let x = 0; x < w; x++) {
        const a = d[(y * w + x) * 4 + 3];
        if (a > 0) { nonzero++; if (a > 200) ro++; if (a > 40) { run++; if (run > maxRun) maxRun = run; } else run = 0; }
        else run = 0;
      }
      if (ro > 200) opaque++;
      if (ro >= Math.floor(w * 0.95)) full++;
    }
  } catch (e) { return {error: String(e)}; }
  function cacheRegion(canvas, el) {
    const r = el.getBoundingClientRect();
    const sr = sc._scrollCacheSize || null;
    const snap = sc._scrollCache.get(el);
    return null;
  }
  function alphaRegion(snap, target, host) {
    if (!snap || !target || !host) return null;
    const sr = host.getBoundingClientRect(), tr = target.getBoundingClientRect();
    if (!(sr.width > 1 && sr.height > 1 && tr.width > 1 && tr.height > 1)) return null;
    const sx = snap.width / sr.width, sy = snap.height / sr.height;
    const x0 = Math.max(0, Math.floor((tr.left - sr.left) * sx));
    const y0 = Math.max(0, Math.floor((tr.top - sr.top) * sy));
    const x1 = Math.min(snap.width, Math.ceil((tr.right - sr.left) * sx));
    const y1 = Math.min(snap.height, Math.ceil((tr.bottom - sr.top) * sy));
    if (x1 <= x0 || y1 <= y0) return {pixels: 0, nonzero: 0};
    const cv = document.createElement('canvas'); cv.width = snap.width; cv.height = snap.height;
    const cx = cv.getContext('2d'); cx.drawImage(snap, 0, 0);
    const d = cx.getImageData(x0, y0, x1 - x0, y1 - y0).data;
    let nz = 0;
    for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
    return {pixels: (x1 - x0) * (y1 - y0), nonzero: nz};
  }
  const maskedEls = [...document.querySelectorAll('[data-nc-scroll-mask]')];
  const cards = [...document.querySelectorAll('.shop-card')];
  const cache = [];
  sc._scrollCache.forEach((s, el) => {
    cache.push({cls: String(el.className || '').slice(0, 40),
      shape: s.__ncContentShape || null, w: s.width, h: s.height,
      cssW: s.__ncCssW, cssH: s.__ncCssH});
  });
  const firstCard = cards[0] || null;
  const cardSnap = firstCard ? sc._scrollCache.get(firstCard) : null;
  const price = firstCard ? firstCard.querySelector('.shop-card__price') : null;
  const title = firstCard ? firstCard.querySelector('.shop-card__title') : null;
  const headBtn = document.querySelector('.shop-head button, .shop-balance button');
  const headBlock = headBtn ? headBtn.closest('.shop-head, .shop-balance') : null;
  const blockSnap = headBlock ? sc._scrollCache.get(headBlock) : null;
  const maskedCard = maskedEls.find(e => e.matches && e.matches('.shop-card')) || null;
  const cardCs = firstCard ? getComputedStyle(firstCard) : null;
  const mcardCs = maskedCard ? getComputedStyle(maskedCard) : null;
  const btnCs = headBtn ? getComputedStyle(headBtn) : null;
  return {
    w, h, nonzeroPct: +(100 * nonzero / (w * h)).toFixed(3),
    opaquePct: +(100 * opaque / (w * h)).toFixed(3),
    fullWidthOpaqueRowsPct: +(100 * full / h).toFixed(3),
    maxAlphaRunPx: maxRun,
    top: main ? +main.scrollTop.toFixed(1) : null,
    scrollHeight: main ? main.scrollHeight : null,
    clientHeight: main ? main.clientHeight : null,
    overlayVisible: out ? out.style.visibility : null,
    overlayClip: out ? out.style.clipPath : null,
    overlayRect: out ? (() => { const r = out.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })() : null,
    masks: maskedEls.length,
    maskedClasses: maskedEls.slice(0, 8).map(e => String(e.className || '').slice(0, 60)),
    maskedInputs: document.querySelectorAll('[data-nc-scroll-mask] input,[data-nc-scroll-mask] textarea,[data-nc-scroll-mask] select').length,
    cacheShapes: cache.reduce((m, c) => { const k = c.shape || 'legacy'; m[k] = (m[k] || 0) + 1; return m; }, {}),
    cacheCount: cache.length,
    cardCount: cards.length,
    cardsCached: cache.filter(c => /shop-card/.test(c.cls) && c.shape === 'snapshot').length,
    headBalanceCached: cache.filter(c => /shop-(head|balance)/.test(c.cls) && c.shape === 'snapshot').length,
    titleAlpha: alphaRegion(cardSnap, title, firstCard),
    priceAlpha: alphaRegion(cardSnap, price, firstCard),
    headButtonAlpha: alphaRegion(blockSnap, headBtn, headBlock),
    cardFill: cardCs ? cardCs.webkitTextFillColor : null,
    cardColor: cardCs ? cardCs.color : null,
    cardMasked: !!(firstCard && firstCard.hasAttribute('data-nc-scroll-mask')),
    cardPointer: cardCs ? cardCs.pointerEvents : null,
    maskedCardFound: !!maskedCard,
    maskedCardFill: mcardCs ? mcardCs.webkitTextFillColor : null,
    maskedCardPointer: mcardCs ? mcardCs.pointerEvents : null,
    maskedCardVisible: !!(maskedCard && maskedCard.getBoundingClientRect().width > 1),
    headBtnFill: btnCs ? btnCs.webkitTextFillColor : null,
    headBtnColor: btnCs ? btnCs.color : null,
    headBtnMasked: !!(headBtn && headBtn.hasAttribute('data-nc-scroll-mask')),
    headBtnVisibility: btnCs ? btnCs.visibility : null,
    cardVisible: !!(firstCard && firstCard.getBoundingClientRect().width > 1),
    docOverflow: document.documentElement.scrollWidth > innerWidth + 1,
    mainOverflow: main ? main.scrollWidth > main.clientWidth + 1 : null,
    errors: (window.__p6Errors || []).slice(0, 4),
  };
}"""

HOLD = r"""(args) => {
  args = args || {};
  const sc = window.NeuralScene && window.NeuralScene.current;
  const m = document.querySelector('main.scroll-area');
  if (!sc || !m) return {error: 'no scene/scroller'};
  if (args.top != null) m.scrollTop = args.top;
  if (args.centerCard) {
    const cards = [...document.querySelectorAll('.shop-card')];
    const effect = sc._scrollEffectRect || {top: innerHeight * 0.76, bottom: innerHeight * 0.76 + 160};
    const targetY = (effect.top + effect.bottom) / 2;
    if (cards.length && m.scrollHeight > m.clientHeight + 6) {
      let best = null, bestD = Infinity;
      for (const c of cards) {
        const r = c.getBoundingClientRect();
        const d = Math.abs((r.top + r.height / 2) - (m.getBoundingClientRect().top + 200));
        if (d < bestD) { bestD = d; best = c; }
      }
      const br = best.getBoundingClientRect();
      const mr = m.getBoundingClientRect();
      const delta = (br.top + br.height / 2) - (mr.top + mr.height * 0.55);
      m.scrollTop = Math.max(0, Math.min(m.scrollHeight - m.clientHeight, m.scrollTop + delta));
    }
  }
  if (args.level != null && sc._applyBudgetLevel) sc._applyBudgetLevel('scroll', args.level, 'r04-06-shop-test');
  if (!window.__prevSettle) window.__prevSettle = sc._settleScrollNow;
  if (sc._scrollSettleTimer) { clearTimeout(sc._scrollSettleTimer); sc._scrollSettleTimer = 0; }
  if (sc._scrollHideTimer) { clearTimeout(sc._scrollHideTimer); sc._scrollHideTimer = 0; }
  sc._scrollSettling = false;
  if (sc._showScrollOverlay) sc._showScrollOverlay();
  try { if (sc._ensureScrollBlocksForViewport) sc._ensureScrollBlocksForViewport(); } catch (e) {}
  sc._updateScrollSource(true);
  if (sc.vendor.scrollEngine && sc.vendor.scrollEngine.poke) {
    try { sc.vendor.scrollEngine.poke(); } catch (e) {}
  }
  return window.__measureShop();
}"""


def _boot_shop(page, base):
    page.goto(base + "/web/?fixture_role=global#/shop", wait_until="domcontentloaded")
    page.wait_for_function(
        "() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
    page.wait_for_function(
        "() => document.querySelectorAll('.shop-card').length >= 4", timeout=15000)
    page.evaluate("window.__measureShop = " + MEASURE)
    try:
        page.wait_for_function(
            """() => { const sc=window.NeuralScene && NeuralScene.current;
              if (!sc || !sc._scrollCache) return false; const total=document.querySelectorAll('.shop-card').length;
              let cards=0, hb=0;
              sc._scrollCache.forEach((s, el) => { if (s.__ncContentShape !== 'snapshot') return;
                if (el.matches && el.matches('.shop-card')) cards++;
                if (el.matches && el.matches('.shop-head, .shop-balance')) hb++; });
              return cards >= total && hb >= 1; }""", timeout=12000)
    except Exception:
        pass
    page.wait_for_timeout(200)


@pytest.fixture()
def shop_browser():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=ARGS)
        try:
            yield browser
        finally:
            browser.close()


@pytest.mark.parametrize("width,height,mobile", [(320, 640, True), (390, 844, True), (1440, 700, False)])
def test_shop_storefront_content_shape_masks_and_quality(shop_server, shop_browser, width, height, mobile):
    ctx = shop_browser.new_context(viewport={"width": width, "height": height},
                                   device_scale_factor=1, has_touch=mobile, is_mobile=mobile)
    ctx.add_init_script(HOOK)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
    try:
        _boot_shop(page, shop_server)
        page.evaluate("window.__measureShop = " + MEASURE)
        init = page.evaluate(MEASURE)
        assert init.get("cardCount", 0) >= 4, init
        assert init["cacheShapes"].get("snapshot", 0) >= 4, init
        assert init["cacheShapes"].get("legacy", 0) == 0, init
        assert init["cardsCached"] >= 4, init
        assert init["headBalanceCached"] >= 1, ("shop header/balance content captured", init)
        assert init["titleAlpha"] and init["titleAlpha"]["nonzero"] > 0, init["titleAlpha"]
        assert init["priceAlpha"] and init["priceAlpha"]["nonzero"] > 0, init["priceAlpha"]
        assert init["headButtonAlpha"] is not None and init["headButtonAlpha"]["nonzero"] == 0, \
            ("nested header/balance button stays native (no raster double)", init["headButtonAlpha"])
        assert init["fullWidthOpaqueRowsPct"] < 5 and init["docOverflow"] is False and init["mainOverflow"] is False, init

        # Active content-shaped layer over Shop cards.
        page.evaluate(HOLD, {"centerCard": True})
        page.wait_for_timeout(250)
        active = page.evaluate(HOLD, {})
        assert active["overlayVisible"] == "visible" and active["overlayClip"] in ("none", ""), active
        assert active["masks"] >= 1 and any("shop-card" in c for c in active["maskedClasses"]), active
        assert active["nonzeroPct"] > 0 and active["opaquePct"] == 0, active
        assert active["fullWidthOpaqueRowsPct"] < 5 and active["maxAlphaRunPx"] < 130, active
        assert active["maskedInputs"] == 0, active
        assert active["maskedCardFound"] is True, active
        assert active["maskedCardFill"].replace(" ", "") == "rgba(0,0,0,0)", active
        assert active["maskedCardPointer"] != "none" and active["maskedCardVisible"], active
        assert active["headBtnFill"].replace(" ", "") == active["headBtnColor"].replace(" ", ""), \
            ("nested button text stays native under masked block", active["headBtnFill"], active["headBtnColor"])
        assert active["headBtnMasked"] is False and active["headBtnVisibility"] != "hidden", active
        assert active["titleAlpha"]["nonzero"] > 0 and active["priceAlpha"]["nonzero"] > 0, active
        assert active["headButtonAlpha"]["nonzero"] == 0, "native button hole remains empty in raster"

        # Settle clears overlay/masks; cache stays content-shaped.
        page.evaluate("""() => { const sc=window.NeuralScene.current;
          if (window.__prevSettle) sc._settleScrollNow = window.__prevSettle;
          if (sc._settleScrollNow) sc._settleScrollNow(); }""")
        page.wait_for_timeout(700)
        settled = page.evaluate(MEASURE)
        assert settled["overlayVisible"] in ("hidden", "", None) and settled["masks"] == 0, settled

        # Cold cache: live DOM readable, no stale layer; then prewarm recovers.
        cold = page.evaluate("""() => { const sc=window.NeuralScene.current; const m=document.querySelector('main.scroll-area');
          if (sc._invalidateScrollCache) sc._invalidateScrollCache();
          if (sc._buildScrollBlocks) sc._buildScrollBlocks();
          m.scrollTop += 50;
          if (sc._updateScrollSource) sc._updateScrollSource(true);
          return window.__measureShop(); }""")
        assert cold["masks"] == 0 and cold["nonzeroPct"] == 0, cold
        assert cold["cacheShapes"].get("snapshot", 0) == 0 and cold["cacheShapes"].get("legacy", 0) == 0, cold
        assert cold["cardFill"].replace(" ", "") not in ("rgba(0,0,0,0)", "transparent"), cold
        page.evaluate("""() => { const sc=window.NeuralScene.current;
          if (window.__prevSettle) sc._settleScrollNow = window.__prevSettle;
          if (sc._settleScrollNow) sc._settleScrollNow(); }""")
        try:
            page.wait_for_function("""() => { const sc=window.NeuralScene && NeuralScene.current;
              if (!sc || !sc._scrollCache) return false; const total=document.querySelectorAll('.shop-card').length;
              let cards=0, hb=0;
              sc._scrollCache.forEach((s, el) => { if (!s || s.__ncContentShape !== 'snapshot' || !el || !el.isConnected) return;
                if (el.matches && el.matches('.shop-card')) cards++;
                if (el.matches && el.matches('.shop-head, .shop-balance')) hb++; });
              return cards >= total && hb >= 1; }""", timeout=12000)
        except Exception:
            pass
        page.wait_for_timeout(200)
        page.evaluate(HOLD, {"centerCard": True})
        page.wait_for_timeout(200)
        recovered = page.evaluate(HOLD, {})
        assert recovered["nonzeroPct"] > 0 and recovered["fullWidthOpaqueRowsPct"] < 5, recovered
        assert recovered["masks"] >= 1, recovered

        # Quality levels 0/1/2/0 keep visible content shape.
        page.evaluate("() => { const sc=window.NeuralScene.current; window.__origAutoTune = sc._autoTune; sc._autoTune = function(){}; }")
        qprof = []
        for lvl in (0, 1, 2, 0):
            stq = page.evaluate(HOLD, {"level": lvl})
            qprof.append(stq)
            assert stq["overlayVisible"] not in ("hidden", None), (lvl, stq)
            assert stq["masks"] >= 1, (lvl, stq)
            assert stq["nonzeroPct"] > 0 and stq["fullWidthOpaqueRowsPct"] < 5, (lvl, stq)
        page.evaluate("() => { const sc=window.NeuralScene.current; if (window.__origAutoTune) { sc._autoTune = window.__origAutoTune; window.__origAutoTune = null; } }")
        assert not errors, errors[:4]
    finally:
        ctx.close()
