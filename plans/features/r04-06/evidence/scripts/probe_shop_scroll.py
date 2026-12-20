#!/usr/bin/env python3
"""R04-06 Shop Particle Scroll before/after rendered probe.

Serves real web/ from --root over the isolated loopback fixture (synthetic data
only; no production/Telegram/secrets/CRN/random/chat). Measures Shop storefront
content-shaped capture, active masks/source, cold/warm/recovery and quality
levels 0/1/2/0; captures safe frames/shots. Used with a before tree (prior
commit web/) and the fixed candidate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
SCRIPTS = HERE.parent
EV = HERE.parents[1]
REPO = HERE.parents[5]
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]
ALL_WIDTHS = [(320, 640, True), (360, 740, True), (390, 844, True),
              (412, 915, True), (640, 800, False), (768, 1024, False),
              (1024, 768, False), (1366, 900, False), (1432, 900, False),
              (1440, 700, False), (1600, 900, False)]
HOOK = """(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    return orig.call(this, type, opts);
  };
})();"""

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
    cache.push({cls: String(el.className || '').slice(0, 44),
      shape: s.__ncContentShape || null, w: s.width, h: s.height});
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
    blocks: (sc._scrollBlocks || []).map(b => ({cls: String((b.el && b.el.className) || '').slice(0, 44),
      stripOnly: !!b.stripOnly})).slice(0, 16),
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
    cardVisible: !!(firstCard && firstCard.getBoundingClientRect().width > 1),
    maskedCardFound: !!maskedCard,
    maskedCardFill: mcardCs ? mcardCs.webkitTextFillColor : null,
    maskedCardPointer: mcardCs ? mcardCs.pointerEvents : null,
    maskedCardVisible: !!(maskedCard && maskedCard.getBoundingClientRect().width > 1),
    headBtnFill: btnCs ? btnCs.webkitTextFillColor : null,
    headBtnColor: btnCs ? btnCs.color : null,
    headBtnMasked: !!(headBtn && headBtn.hasAttribute('data-nc-scroll-mask')),
    headBtnVisibility: btnCs ? btnCs.visibility : null,
    headBtnPointer: btnCs ? btnCs.pointerEvents : null,
    docOverflow: document.documentElement.scrollWidth > innerWidth + 1,
    mainOverflow: main ? main.scrollWidth > main.clientWidth + 1 : null,
    budget: sc._budget ? Object.assign({}, sc._budget) : null,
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
        const d = Math.abs((r.top + r.height / 2) - targetY);
        if (d < bestD) { bestD = d; best = c; }
      }
      const br = best.getBoundingClientRect();
      const delta = (br.top + br.height / 2) - targetY;
      m.scrollTop = Math.max(0, Math.min(m.scrollHeight - m.clientHeight, m.scrollTop + delta));
    }
  }
  if (args.level != null && sc._applyBudgetLevel) sc._applyBudgetLevel('scroll', args.level, 'r04-06-shop-probe');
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


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_port(url, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return True
        except Exception:
            time.sleep(0.12)
    return False


def post_json(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode() or "{}")


def check_metrics(m, *, active=False, initial=False, cold=False):
    errs = []
    if not m or m.get("error"):
        return ["error:" + str((m or {}).get("error"))]
    if active:
        if m.get("overlayVisible") in ("hidden", "", None):
            errs.append("overlay hidden")
        if m.get("overlayClip") not in ("none", ""):
            errs.append("overlay clip " + str(m.get("overlayClip")))
        if m.get("masks", 0) < 1:
            errs.append("no masks")
        if not (0 < m.get("nonzeroPct", 0)):
            errs.append("empty source")
        if m.get("opaquePct", 0) != 0:
            errs.append("opaque backing")
        if m.get("fullWidthOpaqueRowsPct", 100) >= 5:
            errs.append("full-width opaque row")
        if m.get("maxAlphaRunPx", 9999) >= 130:
            errs.append("wide alpha run")
        if m.get("maskedInputs", 0) != 0:
            errs.append("masked inputs")
    if initial:
        if m.get("cardsCached", 0) < 4:
            errs.append("cards not cached as snapshots")
        if m.get("headBalanceCached", 0) < 1:
            errs.append("head/balance not cached")
        if not (m.get("titleAlpha") and m["titleAlpha"]["nonzero"] > 0):
            errs.append("card title not in raster")
        if not (m.get("priceAlpha") and m["priceAlpha"]["nonzero"] > 0):
            errs.append("card price not in raster")
        if m.get("headButtonAlpha") is None or m.get("headButtonAlpha", {}).get("nonzero", 1) != 0:
            errs.append("native header/balance button not excluded from raster")
        if m.get("fullWidthOpaqueRowsPct", 100) >= 5:
            errs.append("full-width opaque backing")
    if cold:
        if m.get("masks", 0) != 0 or m.get("nonzeroPct", 0) != 0:
            errs.append("cold layer not empty")
        if m.get("cacheShapes", {}).get("snapshot", 0) != 0:
            errs.append("stale snapshot remained in cold cache")
        if m.get("cardFill") in ("rgba(0, 0, 0, 0)", "transparent", None):
            errs.append("live card text not restored in cold cache")
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(REPO))
    ap.add_argument("--out", default=str(EV))
    ap.add_argument("--tag", default="after")
    ap.add_argument("--widths", default="")
    ap.add_argument("--commit", default="")
    ap.add_argument("--no-frames", action="store_true")
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out).resolve()
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "shots").mkdir(parents=True, exist_ok=True)
    (out / "frames").mkdir(parents=True, exist_ok=True)
    selected = ALL_WIDTHS
    if args.widths:
        wanted = {int(x) for x in args.widths.split(",") if x.strip()}
        selected = [w for w in ALL_WIDTHS if w[0] in wanted]
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    fixture = SCRIPTS / "fixture_server.py"
    srv = subprocess.Popen([sys.executable, str(fixture), "--port", str(port), "--root", str(root)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    commit = args.commit
    if not commit:
        try:
            commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                                    capture_output=True, text=True).stdout.strip()
        except Exception:
            commit = ""
    report = {
        "probe": "R04-06 Shop Particle Scroll rendered probe",
        "tag": args.tag,
        "base_commit": commit,
        "root": str(root),
        "web_index_sha256": hashlib.sha256((root / "web/index.html").read_bytes()).hexdigest(),
        "neural_scene_sha256": hashlib.sha256((root / "web/static/neural/neural-scene.js").read_bytes()).hexdigest(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "environment": "headless Chromium/SwiftShader over loopback synthetic fixture; real web/; not live Telegram",
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "widths": {}, "checks": [], "ok": True,
    }
    def check(name, cond, detail=None):
        if not cond:
            report["ok"] = False
        report["checks"].append({"name": name, "pass": bool(cond), "detail": detail})
    try:
        if not wait_port(base + "/web/", 15):
            raise RuntimeError("fixture did not start")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)
            for w, h, mobile in selected:
                post_json(base + "/__test/reset")
                ctx = browser.new_context(viewport={"width": w, "height": h},
                                          device_scale_factor=1, has_touch=mobile, is_mobile=mobile)
                ctx.add_init_script(HOOK)
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)))
                page.on("console", lambda m: errs.append(m.text[:200])
                        if m.type == "error" and "favicon" not in m.text else None)
                res = {"width": w, "height": h, "errors": errs}
                try:
                    page.goto(base + "/web/?fixture_role=global#/shop", wait_until="domcontentloaded")
                    page.wait_for_function(
                        "() => document.body && document.body.classList.contains('app-ready')",
                        timeout=30000)
                    page.wait_for_function(
                        "() => document.querySelectorAll('.shop-card').length >= 4", timeout=15000)
                    page.evaluate("window.__measureShop = " + MEASURE)
                    try:
                        page.wait_for_function(
                            """() => { const sc=window.NeuralScene && NeuralScene.current;
                              if (!sc || !sc._scrollCache) return false;
                              const blocks=(sc._scrollBlocks||[]).filter(b=>b&&!b.stripOnly&&b.el);
                              if (!blocks.length) return false;
                              let cards=0, hb=0;
                              for (const b of blocks) {
                                const s=sc._scrollCache.get(b.el);
                                if (!s || s.__ncContentShape !== 'snapshot') return false;
                                if (b.el.matches && b.el.matches('.shop-card')) cards++;
                                if (b.el.matches && b.el.matches('.shop-head, .shop-balance')) hb++;
                              }
                              return cards >= 1 && hb >= 1; }""", timeout=10000)
                    except Exception:
                        res["snapshot_wait_timeout"] = True
                    page.wait_for_timeout(200)
                    init = page.evaluate(MEASURE)
                    res["initial"] = init
                    ce = check_metrics(init, initial=True)
                    check(f"Shop {w}: warm cache captures card/head/balance content", not ce, ce)
                    if w in (320, 390, 1440) and not args.no_frames:
                        page.screenshot(path=str(out / "shots" / f"shop_{args.tag}_{w}_initial.jpg"),
                                        type="jpeg", quality=80)
                    # sequential real wheel scroll frames for representative widths
                    if w in (320, 390, 1440) and not args.no_frames:
                        box = page.evaluate("() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect(); return {x:r.left+r.width/2, y:r.top+r.height*0.55}; }")
                        page.mouse.move(box["x"], box["y"])
                        frames = []
                        for k in range(3):
                            page.mouse.wheel(0, 140 if mobile else 160)
                            page.wait_for_timeout(160)
                            st = page.evaluate(MEASURE)
                            page.screenshot(path=str(out / "frames" / f"shop_{args.tag}_{w}_frame_{k+1}.jpg"),
                                            type="jpeg", quality=80)
                            frames.append({"k": k + 1, "top": st.get("top"),
                                           "masks": st.get("masks"),
                                           "nonzeroPct": st.get("nonzeroPct"),
                                           "fullWidthOpaqueRowsPct": st.get("fullWidthOpaqueRowsPct"),
                                           "overlay": st.get("overlayVisible"),
                                           "shapes": st.get("cacheShapes")})
                        res["frames"] = frames
                    # active content-shaped layer
                    page.evaluate(HOLD, {"centerCard": True})
                    page.wait_for_timeout(220)
                    active = page.evaluate(HOLD, {})
                    res["active"] = active
                    ae = check_metrics(active, active=True)
                    if active.get("maskedCardFound") and active.get("maskedCardFill") == "rgba(0, 0, 0, 0)":
                        pass
                    elif active.get("masks", 0) >= 1 and active.get("maskedClasses"):
                        ae.append("masked card missing/opaque")
                    if active.get("headBtnFill") and active.get("headBtnColor") and \
                       active["headBtnFill"].replace(" ", "") != active["headBtnColor"].replace(" ", "") and \
                       active.get("headBtnMasked") is False:
                        ae.append("nested header button masked")
                    if active.get("headButtonAlpha") is not None and active["headButtonAlpha"]["nonzero"] != 0:
                        ae.append("nested button raster double")
                    check(f"Shop {w}: active content-shaped masks/source", not ae, ae)
                    if w in (320, 390, 1440) and not args.no_frames:
                        page.screenshot(path=str(out / "shots" / f"shop_{args.tag}_{w}_active.jpg"),
                                        type="jpeg", quality=80)
                    # settle
                    page.evaluate("""() => { const sc=window.NeuralScene.current;
                      if (window.__prevSettle) sc._settleScrollNow = window.__prevSettle;
                      if (sc._settleScrollNow) sc._settleScrollNow(); }""")
                    page.wait_for_timeout(650)
                    settled = page.evaluate(MEASURE)
                    res["settled"] = settled
                    check(f"Shop {w}: settle hides overlay/clears masks",
                          settled.get("overlayVisible") in ("hidden", "", None) and settled.get("masks") == 0,
                          {"overlay": settled.get("overlayVisible"), "masks": settled.get("masks")})
                    # cold cache + live readable
                    cold = page.evaluate("""() => { const sc=window.NeuralScene.current; const m=document.querySelector('main.scroll-area');
                      if (sc._invalidateScrollCache) sc._invalidateScrollCache();
                      if (sc._buildScrollBlocks) sc._buildScrollBlocks();
                      m.scrollTop += 50;
                      if (sc._updateScrollSource) sc._updateScrollSource(true);
                      return window.__measureShop(); }""")
                    res["cold"] = cold
                    ce2 = check_metrics(cold, cold=True)
                    check(f"Shop {w}: cold cache leaves live DOM readable, no stale layer", not ce2, ce2)
                    # settle/prewarm recovery
                    page.evaluate("""() => { const sc=window.NeuralScene.current;
                      if (window.__prevSettle) sc._settleScrollNow = window.__prevSettle;
                      if (sc._settleScrollNow) sc._settleScrollNow(); }""")
                    try:
                        page.wait_for_function("""() => { const sc=window.NeuralScene && NeuralScene.current;
                          if (!sc || !sc._scrollCache) return false;
                          const blocks=(sc._scrollBlocks||[]).filter(b=>b&&!b.stripOnly&&b.el&&b.el.isConnected);
                          if (!blocks.length) return false;
                          let cards=0, hb=0;
                          for (const b of blocks) {
                            const s=sc._scrollCache.get(b.el);
                            if (!s || s.__ncContentShape !== 'snapshot') return false;
                            if (b.el.matches && b.el.matches('.shop-card')) cards++;
                            if (b.el.matches && b.el.matches('.shop-head, .shop-balance')) hb++;
                          }
                          return cards >= 1 && hb >= 1; }""", timeout=12000)
                    except Exception:
                        res["recover_wait_timeout"] = True
                    page.wait_for_timeout(200)
                    page.evaluate(HOLD, {"centerCard": True})
                    page.wait_for_timeout(220)
                    recovered = page.evaluate(HOLD, {})
                    res["recovered"] = recovered
                    re = check_metrics(recovered, active=True)
                    check(f"Shop {w}: cold+settle prewarm recovers content-shaped layer", not re, re)
                    if w in (320, 390, 1440) and not args.no_frames:
                        page.screenshot(path=str(out / "shots" / f"shop_{args.tag}_{w}_recovered.jpg"),
                                        type="jpeg", quality=80)
                    # quality levels 0/1/2/0
                    page.evaluate("() => { const sc=window.NeuralScene.current; window.__origAutoTune = sc._autoTune; sc._autoTune = function(){}; }")
                    qprof = []
                    for lvl in (0, 1, 2, 0):
                        stq = page.evaluate(HOLD, {"level": lvl})
                        qprof.append({k: stq.get(k) for k in ("w", "h", "nonzeroPct", "opaquePct",
                                                                "fullWidthOpaqueRowsPct", "maxAlphaRunPx",
                                                                "masks", "overlayVisible", "overlayClip",
                                                                "maskedClasses", "budget")})
                        qe = check_metrics(stq, active=True)
                        check(f"Shop {w}: quality level {lvl} keeps visible content shape", not qe, qe)
                        if w == 390 and not args.no_frames and lvl in (0, 1, 2):
                            page.screenshot(path=str(out / "shots" / f"shop_{args.tag}_{w}_q{lvl}.jpg"),
                                            type="jpeg", quality=80)
                    res["quality"] = qprof
                    page.evaluate("() => { const sc=window.NeuralScene.current; if (window.__origAutoTune) { sc._autoTune = window.__origAutoTune; window.__origAutoTune = null; } }")
                    # mutation inside masked card invalidates stale layer
                    mut = page.evaluate("""() => { const masked = [...document.querySelectorAll('.shop-card[data-nc-scroll-mask]')];
                      if (!masked.length) return {found: false};
                      const card = masked[0];
                      const title = card.querySelector('.shop-card__title');
                      if (!title) return {found: false, card: String(card.className || '')};
                      window.__mutCard = card; window.__mutTitle = title;
                      window.__mutBefore = title.textContent;
                      title.textContent = (title.textContent || '') + ' TEST';
                      return {found: true, before: window.__mutBefore, after: title.textContent,
                              maskedCount: masked.length}; }""")
                    page.wait_for_timeout(280)
                    mut_after = page.evaluate("""() => ({liveText: window.__mutTitle ? window.__mutTitle.textContent : null,
                      masked: !!(window.__mutCard && window.__mutCard.hasAttribute('data-nc-scroll-mask')),
                      fill: window.__mutTitle ? getComputedStyle(window.__mutTitle).webkitTextFillColor : null})""")
                    res["mutation"] = {"before": mut, "after": mut_after}
                    check(f"Shop {w}: mutation invalidates stale card layer, new text readable",
                          mut.get("found") and "TEST" in (mut_after.get("liveText") or "") and
                          not mut_after.get("masked") and
                          mut_after.get("fill") not in ("rgba(0, 0, 0, 0)", "transparent", None),
                          {"before": mut, "after": mut_after})
                    check(f"Shop {w}: no page/console errors", not errs, errs[:3])
                except Exception as exc:
                    import traceback
                    res["fatal"] = traceback.format_exc()
                    check(f"Shop {w}: run completed", False, str(exc))
                report["widths"][str(w)] = res
                ctx.close()
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            srv.kill()
    report["passed"] = sum(1 for c in report["checks"] if c["pass"])
    report["total"] = len(report["checks"])
    (out / "raw" / f"shop_scroll_{args.tag}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({"tag": args.tag, "ok": report["ok"], "passed": report["passed"],
                      "total": report["total"],
                      "failed": [c for c in report["checks"] if not c["pass"]][:10]},
                     ensure_ascii=False, indent=1))
    return 0 if report["ok"] or args.tag == "before" else 1


if __name__ == "__main__":
    sys.exit(main())
