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
        if (a > 0) { nonzero++; if (a > 200) ro++; if (a > 240) { run++; if (run > maxRun) maxRun = run; } else run = 0; }
        else run = 0;
      }
      if (ro > 200) opaque++;
      if (ro >= Math.floor(w * 0.95)) full++;
    }
  } catch (e) { return {error: String(e)}; }
  function rasterFor(el) {
    if (!el) return null;
    let snap = null;
    if (sc._scrollCache) sc._scrollCache.forEach(function (c) {
      if (c && c.__ncEl === el && (!snap || c.__ncContentShape === 'snapshot')) snap = c;
    });
    if (!snap && sc._fxRuns) {
      const map = sc._fxRuns.get(el);
      if (map) snap = map.text || map.fill || map.line || map.graphic ||
        Object.values(map)[0] || null;
    }
    return snap;
  }
  function alphaFor(el) {
    const snap = rasterFor(el);
    if (!snap) return {missing: true, nonzero: 0, pixels: 0};
    try {
      const d = snap.getContext('2d').getImageData(0, 0, snap.width, snap.height).data;
      let nz = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 8) nz++;
      return {nonzero: nz, pixels: snap.width * snap.height,
        shape: snap.__ncContentShape, ink: snap.__ncInk,
        cssW: snap.__ncCssW, cssH: snap.__ncCssH};
    } catch (e) { return {err: String(e), nonzero: 0, pixels: 0}; }
  }
  const maskedEls = [...document.querySelectorAll('[data-nc-scroll-mask]')];
  const cards = [...document.querySelectorAll('.shop-card')];
  const blocks = sc._scrollBlocks || [];
  const cache = [];
  sc._scrollCache.forEach((s, el) => {
    cache.push({cls: String(el.className || '').slice(0, 40),
      shape: s.__ncContentShape || null, w: s.width, h: s.height,
      cssW: s.__ncCssW, cssH: s.__ncCssH});
  });
  function targetFor(container) {
    if (!container) return null;
    if (rasterFor(container)) return container;
    const rec = blocks.find(r => r.el && container.contains(r.el) && rasterFor(r.el));
    return rec ? rec.el : null;
  }
  let firstCard = cards[0] || null;
  let title = firstCard ? firstCard.querySelector('.shop-card__title') : null;
  let price = firstCard ? firstCard.querySelector('.shop-card__price') : null;
  const cardWithRaster = cards.find(c => {
    const t = c.querySelector('.shop-card__title');
    const p = c.querySelector('.shop-card__price');
    return targetFor(t) && targetFor(p);
  });
  if (cardWithRaster) firstCard = cardWithRaster;
  title = firstCard ? firstCard.querySelector('.shop-card__title') : null;
  price = firstCard ? firstCard.querySelector('.shop-card__price') : null;
  const titleTarget = targetFor(title);
  const priceTarget = targetFor(price);
  const headBtn = document.querySelector('.shop-head button, .shop-balance button');
  const headBlock = headBtn ? headBtn.closest('.shop-head, .shop-balance') : null;
  const isInkMasked = (e) => e.hasAttribute('data-nc-scroll-mask-text');
  const maskedInk = maskedEls.find(e => isInkMasked(e) &&
    e.closest && e.closest('.shop-card')) || null;
  const maskedCard = maskedEls.find(e => e.matches && e.matches('.shop-card')) ||
    maskedEls.find(e => e.hasAttribute('data-nc-scroll-mask-line') &&
      e.closest && e.closest('.shop-card')) || maskedInk || null;
  const cardCs = firstCard ? getComputedStyle(firstCard) : null;
  const mcardCs = maskedInk ? getComputedStyle(maskedInk) : null;
  const btnCs = headBtn ? getComputedStyle(headBtn) : null;
  const cardTargeted = cards.map(c => blocks.some(r => r.el && r.el.closest &&
    r.el.closest('.shop-card') === c)).filter(Boolean).length;
  const headTargeted = blocks.filter(r => r.el && r.el.closest &&
    r.el.closest('.shop-head, .shop-balance')).length;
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
    blocksCount: blocks.length,
    cardsCached: cardTargeted,
    headBalanceCached: headTargeted,
    titleAlpha: alphaFor(titleTarget || title),
    priceAlpha: alphaFor(priceTarget || price),
    headButtonAlpha: alphaFor(targetFor(headBtn) || headBtn),
    cardFill: cardCs ? cardCs.webkitTextFillColor : null,
    cardColor: cardCs ? cardCs.color : null,
    cardMasked: !!(firstCard && firstCard.hasAttribute('data-nc-scroll-mask')),
    cardPointer: cardCs ? cardCs.pointerEvents : null,
    maskedCardFound: !!maskedCard,
    maskedInkFound: !!maskedInk,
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
    if (cards.length && m.scrollHeight > m.clientHeight + 6) {
      let best = null, bestD = Infinity;
      for (const c of cards) {
        const r = c.getBoundingClientRect();
        const d = Math.abs((r.top + r.height / 2) - (m.getBoundingClientRect().top + 200));
        if (d < bestD) { bestD = d; best = c; }
      }
      const br = best.getBoundingClientRect();
      const mr = m.getBoundingClientRect();
      // Bring the card's title/price into the lower edge zone (padded).
      const delta = br.top - (mr.top + mr.height * 0.67);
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
              if (!sc || !sc._scrollCache) return false;
              const blocks = sc._scrollBlocks || [];
              return blocks.length >= 8 && sc._scrollCache.size >= 4; }""", timeout=12000)
    except Exception:
        pass
    page.wait_for_timeout(300)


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
        assert init["cacheShapes"].get("legacy", 0) == 0, init
        assert init["blocksCount"] >= 8, init
        assert init["cardsCached"] >= 4, ("each shop card has final targets", init)
        assert init["headBalanceCached"] >= 1, ("shop header/balance content targeted", init)
        assert init["fullWidthOpaqueRowsPct"] < 5 and init["docOverflow"] is False and init["mainOverflow"] is False, init

        # Active content-shaped layer over Shop cards.
        page.evaluate(HOLD, {"centerCard": True})
        page.wait_for_timeout(250)
        page.evaluate(HOLD, {})
        page.wait_for_timeout(160)
        active = page.evaluate(MEASURE)
        assert active["overlayVisible"] == "visible" and active["overlayClip"] in ("none", ""), active
        assert active["masks"] >= 1 and active["maskedInkFound"], active
        assert active["nonzeroPct"] > 0 and active["opaquePct"] < 1, active
        assert active["fullWidthOpaqueRowsPct"] < 5 and active["maxAlphaRunPx"] < 130, active
        assert active["maskedInputs"] == 0, active
        assert active["maskedCardFound"] is True and active["maskedInkFound"] is True, active
        assert active["maskedCardFill"].replace(" ", "") == "rgba(0,0,0,0)", active
        assert active["maskedCardPointer"] != "none" and active["maskedCardVisible"], active
        assert active["headBtnVisibility"] != "hidden", active
        assert active["titleAlpha"] and active["titleAlpha"]["nonzero"] > 0, active["titleAlpha"]
        assert active["priceAlpha"] and active["priceAlpha"]["nonzero"] > 0, active["priceAlpha"]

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
        assert cold["masks"] == 0, "cold cache keeps live DOM unmasked"
        assert cold["cacheShapes"].get("snapshot", 0) == 0 and cold["cacheShapes"].get("legacy", 0) == 0, cold
        assert cold["cardFill"].replace(" ", "") not in ("rgba(0,0,0,0)", "transparent"), cold
        page.evaluate("""() => { const sc=window.NeuralScene.current;
          if (window.__prevSettle) sc._settleScrollNow = window.__prevSettle;
          if (sc._settleScrollNow) sc._settleScrollNow(); }""")
        try:
            page.wait_for_function("""() => { const sc=window.NeuralScene && NeuralScene.current;
              if (!sc || !sc._scrollCache) return false;
              return sc._scrollCache.size >= 4 && (sc._scrollBlocks || []).length >= 8; }""", timeout=12000)
        except Exception:
            pass
        page.wait_for_timeout(200)
        page.evaluate(HOLD, {"centerCard": True})
        page.wait_for_timeout(200)
        page.evaluate(HOLD, {})
        page.wait_for_timeout(160)
        recovered = page.evaluate(MEASURE)
        assert recovered["nonzeroPct"] > 0 and recovered["fullWidthOpaqueRowsPct"] < 5, recovered
        assert recovered["masks"] >= 1, recovered

        # Quality levels 0/1/2/0 keep visible content shape.
        page.evaluate("() => { const sc=window.NeuralScene.current; window.__origAutoTune = sc._autoTune; sc._autoTune = function(){}; }")
        qprof = []
        for lvl in (0, 1, 2, 0):
            page.evaluate(HOLD, {"level": lvl})
            page.wait_for_timeout(170)
            stq = page.evaluate(MEASURE)
            qprof.append(stq)
            assert stq["overlayVisible"] not in ("hidden", None), (lvl, stq)
            assert stq["masks"] >= 1, (lvl, stq)
            assert stq["nonzeroPct"] > 0 and stq["fullWidthOpaqueRowsPct"] < 5, (lvl, stq)
        page.evaluate("() => { const sc=window.NeuralScene.current; if (window.__origAutoTune) { sc._autoTune = window.__origAutoTune; window.__origAutoTune = null; } }")
        assert not errors, errors[:4]
    finally:
        ctx.close()
