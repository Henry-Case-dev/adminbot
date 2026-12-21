#!/usr/bin/env python3
"""R05-FX-01 Particle Scroll rendered probe (before/after, loopback fixture).

Uses real web/ files over synthetic data. Measures preparation timing/cache,
short wheel before preparation and prepared, continuous slow scroll both ways
through a control line, fast scroll, selection/input holes, fixed layer
comparison, light/reduced modes, late data/height invalidation and lifecycle.
"""
from __future__ import annotations
import argparse, base64, json, pathlib, socket, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
EV = HERE.parents[1]
REPO = HERE.parents[5]
FIXTURE = HERE.parent / 'fixture_server.py'
CHROME_DEFAULT = '/scratch/cache/xdg/ms-playwright/chromium-1259/chrome-linux64/chrome'
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']

INIT_HOOK = r"""(() => {
  try {
    const orig = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type, opts) {
      if (type === 'webgl2' || type === 'webgl' || type === '2d') {
        opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
      }
      return orig.call(this, type, opts);
    };
  } catch (e) {}
  try {
    if (window.WebGL2RenderingContext) {
      const da = WebGL2RenderingContext.prototype.drawArrays;
      window.__fxGL = { points: 0, draws: 0, totalPoints: 0, totalDraws: 0 };
      WebGL2RenderingContext.prototype.drawArrays = function(mode, first, count) {
        try {
          if (this.canvas && this.canvas.classList && this.canvas.classList.contains('nc-scroll-overlay')) {
            window.__fxGL.draws++;
            window.__fxGL.totalDraws++;
            if (mode === this.POINTS) { window.__fxGL.points = count; window.__fxGL.totalPoints += count; }
          }
        } catch (e) {}
        return da.apply(this, arguments);
      };
    }
  } catch (e) {}
  try {
    let nv;
    window.__fxSnapshotLog = [];
    Object.defineProperty(window, 'NeuralVendor', {
      configurable: true,
      get() { return nv; },
      set(v) {
        nv = v;
        if (v && typeof v.snapshot === 'function' && !v.__fxWrapped) {
          v.__fxWrapped = true;
          const orig = v.snapshot;
          v.snapshot = function(el, opts) {
            const t = performance.now();
            const rec = { cls: String((el && el.className) || '').slice(0, 60), start: +t.toFixed(0), dur: null };
            window.__fxSnapshotLog.push(rec);
            const p = orig.call(v, el, opts);
            p.then(() => { rec.dur = +(performance.now() - t).toFixed(0); },
                   () => { rec.dur = -1; });
            return p;
          };
        }
      }
    });
  } catch (e) {}
  try {
    window.__fxLong = { count: 0, max: 0 };
    if (typeof PerformanceObserver === 'function') {
      new PerformanceObserver((list) => {
        for (const e of list.getEntries()) {
          window.__fxLong.count++;
          if (e.duration > window.__fxLong.max) window.__fxLong.max = Math.round(e.duration);
        }
      }).observe({ entryTypes: ['longtask'] });
    }
  } catch (e) {}
})();"""

HELPERS_JS = r"""(opts) => {
  opts = opts || {};
  const sc = window.NeuralScene && window.NeuralScene.current;
  const main = document.querySelector('main.scroll-area, .nc-main');
  const out = document.querySelector('.nc-scroll-overlay');
  const src = sc && sc.vendor ? sc.vendor.scrollSource : null;
  if (!sc || !main) return { error: 'no scene/main' };
  const R = (e) => { if (!e) return null; const r = e.getBoundingClientRect(); return [+r.left.toFixed(1), +r.top.toFixed(1), +r.right.toFixed(1), +r.bottom.toFixed(1), +r.width.toFixed(1), +r.height.toFixed(1)]; };
  const mr = main.getBoundingClientRect();
  const hdr = document.querySelector('.main-header, header.header-sticky');
  const foot = document.querySelector('.nc-statusbar');
  const hr = hdr ? hdr.getBoundingClientRect() : null;
  const fr = foot ? foot.getBoundingClientRect() : null;
  const visTop = Math.max(mr.top, hr ? Math.min(hr.bottom, mr.bottom) : mr.top);
  const visBottom = Math.min(mr.bottom, fr ? Math.max(fr.top, mr.top) : mr.bottom);
  let cacheSnapshot = 0, cacheFallback = 0, cachePixels = 0;
  if (sc._scrollCache) sc._scrollCache.forEach((s, el) => {
    if (s.__ncContentShape === 'snapshot') cacheSnapshot++;
    else if (s.__ncContentShape === 'fallback') cacheFallback++;
  });
  const effectRect = sc._scrollEffectRect || null;
  const blocks = sc._scrollBlocks || [];
  let bandBlocks = 0, bandUsable = 0, maskedCount = 0;
  const masked = [...document.querySelectorAll('[data-nc-scroll-mask]')];
  maskedCount = masked.length;
  for (const b of blocks) {
    if (!b || b.stripOnly || !b.el || !b.el.isConnected) continue;
    const r = b.el.getBoundingClientRect();
    if (!effectRect || !(r.bottom < effectRect.top || r.top > effectRect.bottom)) {
      if (effectRect) bandBlocks++;
      if (effectRect) {
        const snap = sc._scrollCache ? sc._scrollCache.get(b.el) : null;
        if (snap && sc._scrollSnapUsable(b.el, snap, r)) bandUsable++;
      }
    }
  }
  let srcSample = null;
  if (src && src.width && src.height) {
    try {
      const cw = 120, ch = Math.max(1, Math.round(cw * src.height / src.width));
      const c = document.createElement('canvas'); c.width = cw; c.height = ch;
      const x = c.getContext('2d'); x.drawImage(src, 0, 0, cw, ch);
      const d = x.getImageData(0, 0, cw, ch).data;
      let nz = 0, op = 0;
      for (let i = 3; i < d.length; i += 4) { if (d[i] > 8) nz++; if (d[i] > 200) op++; }
      srcSample = { w: src.width, h: src.height, nonzeroPct: +(100 * nz / (cw * ch)).toFixed(2), opaquePct: +(100 * op / (cw * ch)).toFixed(2) };
    } catch (e) { srcSample = { error: String(e) }; }
  }
  const ctrl = window.__fxControlEl && window.__fxControlEl.isConnected ? window.__fxControlEl : null;
  const cr = ctrl ? ctrl.getBoundingClientRect() : null;
  let target = null;
  if (ctrl && cr) {
    const docY = cr.top + (main.scrollTop || 0) - mr.top;
    try { target = sc._scrollRowTarget(docY); } catch (e) {}
  }
  let maskedInputs = 0, visibleText = 0, transparentText = 0;
  for (const m of masked) {
    maskedInputs += m.querySelectorAll('input,textarea,select').length;
  }
  const visBlocks = blocks.filter(b => b && !b.stripOnly && b.el && b.el.isConnected && b.el.getBoundingClientRect().bottom > mr.top && b.el.getBoundingClientRect().top < mr.bottom);
  for (const b of visBlocks) {
    const el = b.el;
    const r = el.getBoundingClientRect();
    if (r.bottom <= mr.top || r.top >= mr.bottom) continue;
    // sample a text element inside each visible block
    const t = el.querySelector('.card-title, .module-title, .model-role-card__title, .model-connection-row__name, h2, h3, strong, .test-title');
    if (!t) continue;
    const cs = getComputedStyle(t);
    visibleText++;
    if (cs.webkitTextFillColor && cs.webkitTextFillColor.replace(/\s/g, '') === 'rgba(0,0,0,0)') transparentText++;
  }
  return {
    route: location.hash,
    scrollHost: main ? (main.className || '').slice(0, 60) : null,
    scrollTop: +(main.scrollTop || 0).toFixed(1),
    scrollHeight: main.scrollHeight, clientHeight: main.clientHeight,
    visibleRect: [+mr.left.toFixed(1), +visTop.toFixed(1), +mr.right.toFixed(1), +visBottom.toFixed(1)],
    header: hr ? [+hr.left.toFixed(1), +hr.top.toFixed(1), +hr.right.toFixed(1), +hr.bottom.toFixed(1)] : null,
    footer: fr ? [+fr.left.toFixed(1), +fr.top.toFixed(1), +fr.right.toFixed(1), +fr.bottom.toFixed(1)] : null,
    effective: sc._mode(), budget: sc._budget, reasons: sc._reasons.slice(-4),
    autoMode: sc._autoMode,
    engine: !!(sc.vendor && sc.vendor.scrollEngine),
    scrollHostIsMain: !!(sc.vendor && sc.vendor.scrollHost === main),
    band: sc._scrollBandHeight(), point: sc._scrollPoint(), spreadMargin: sc._scrollSpreadMargin ? sc._scrollSpreadMargin() : null,
    effectRect, overlay: out ? { vis: out.style.visibility, clip: out.style.clipPath, rect: R(out), z: out ? getComputedStyle(out).zIndex : null } : null,
    overlayVisible: !!sc._scrollOverlayVisible,
    settling: !!sc._scrollSettling,
    scrollEffectAttr: sc.root ? sc.root.getAttribute('data-scroll-effect') : null,
    cache: { snapshots: cacheSnapshot, fallback: cacheFallback, pixels: sc._scrollCachePixels || 0, size: sc._scrollCache ? sc._scrollCache.size : 0 },
    blocks: blocks.length, bandBlocks, bandUsable, masks: maskedCount, maskedInputs,
    maskedClasses: masked.slice(0, 6).map(e => String(e.className || '').slice(0, 50)),
    source: srcSample,
    control: ctrl ? { text: (ctrl.textContent || '').trim().slice(0, 50), rect: R(ctrl), target: target != null ? +target.toFixed(3) : null } : null,
    visibleTextBlocks: visibleText, transparentTextBlocks: transparentText,
    gl: window.__fxGL ? { points: window.__fxGL.points, draws: window.__fxGL.draws, totalPoints: window.__fxGL.totalPoints, totalDraws: window.__fxGL.totalDraws } : null,
    scrollState: sc._scrollSettling ? 'settling' : 'active',
  };
}"""

RECORDER_START_JS = r"""() => {
  const sc = window.NeuralScene && window.NeuralScene.current;
  if (!sc) return false;
  window.__fxRec = { frames: [], run: true, t0: performance.now(), maxFrames: 800 };
  const main = document.querySelector('main.scroll-area, .nc-main');
  const sample = () => {
    if (!window.__fxRec || !window.__fxRec.run) return;
    const out = document.querySelector('.nc-scroll-overlay');
    const masked = document.querySelectorAll('[data-nc-scroll-mask]').length;
    const src = sc.vendor && sc.vendor.scrollSource;
    let nz = -1;
    if (src && src.width && src.height) {
      try {
        const c = document.createElement('canvas'); c.width = 80; c.height = Math.max(1, Math.round(80 * src.height / src.width));
        const x = c.getContext('2d'); x.drawImage(src, 0, 0, c.width, c.height);
        const d = x.getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 8) n++;
        nz = +(100 * n / (c.width * c.height)).toFixed(2);
      } catch (e) {}
    }
    const ctrl = window.__fxControlEl && window.__fxControlEl.isConnected ? window.__fxControlEl : null;
    let ct = null, cy = null, tgt = null;
    if (ctrl) {
      const r = ctrl.getBoundingClientRect();
      cy = +r.top.toFixed(1); ct = +(r.bottom).toFixed(1);
      const mr = main.getBoundingClientRect();
      try { tgt = +sc._scrollRowTarget(r.top + (main.scrollTop || 0) - mr.top).toFixed(3); } catch (e) {}
    }
    window.__fxRec.frames.push({
      t: +(performance.now() - window.__fxRec.t0).toFixed(1),
      top: +(main.scrollTop || 0).toFixed(1),
      vis: out ? out.style.visibility : null,
      ov: !!sc._scrollOverlayVisible,
      masks: masked,
      srcPct: nz,
      settling: !!sc._scrollSettling,
      ctrlY: cy, ctrlB: ct, target: tgt,
      points: window.__fxGL ? window.__fxGL.points : null,
      attr: sc.root ? sc.root.getAttribute('data-scroll-effect') : null,
    });
    if (window.__fxRec.frames.length < window.__fxRec.maxFrames) requestAnimationFrame(sample);
  };
  requestAnimationFrame(sample);
  return true;
}"""

RECORDER_STOP_JS = r"""() => {
  const r = window.__fxRec || { frames: [] };
  r.run = false;
  window.__fxRec = null;
  return r.frames;
}"""

PREP_JS = r"""(sample) => {
  const sc = window.NeuralScene && window.NeuralScene.current;
  if (!sc) return null;
  const main = document.querySelector('main.scroll-area, .nc-main');
  const hdr = document.querySelector('.main-header, header.header-sticky');
  const foot = document.querySelector('.nc-statusbar');
  const mr = main ? main.getBoundingClientRect() : null;
  const hr = hdr ? hdr.getBoundingClientRect() : null;
  const fr = foot ? foot.getBoundingClientRect() : null;
  const visTop = mr ? Math.max(mr.top, hr ? Math.min(hr.bottom, mr.bottom) : mr.top) : 0;
  const visBottom = mr ? Math.min(mr.bottom, fr ? Math.max(fr.top, mr.top) : mr.bottom) : 0;
  let snap = 0, fb = 0;
  sc._scrollCache.forEach((s) => { if (s.__ncContentShape === 'snapshot') snap++; else if (s.__ncContentShape === 'fallback') fb++; });
  const er = sc._scrollEffectRect || { top: visTop + (visBottom - visTop) * 0.76, bottom: visBottom };
  let band = 0, usable = 0;
  for (const b of (sc._scrollBlocks || [])) {
    if (!b || b.stripOnly || !b.el || !b.el.isConnected) continue;
    const r = b.el.getBoundingClientRect();
    if (!(r.bottom < er.top || r.top > er.bottom)) {
      band++;
      const s = sc._scrollCache.get(b.el);
      if (s && sc._scrollSnapUsable(b.el, s, r)) usable++;
    }
  }
  const log = (window.__fxSnapshotLog || []).slice(-12);
  const long = window.__fxLong || { count: 0, max: 0 };
  return {
    t: +(performance.now() - (window.__fxPrepT0 || 0)).toFixed(0),
    snapshots: snap, fallbacks: fb, cachePixels: sc._scrollCachePixels || 0,
    blocks: (sc._scrollBlocks || []).length, band, usable,
    effectRect: sc._scrollEffectRect, bandHeight: sc._scrollBandHeight(), point: sc._scrollPoint(),
    effective: sc._mode(), reasons: sc._reasons.slice(-3),
    snapshotLog: log, longTasks: { count: long.count, max: long.max },
    settling: !!sc._scrollSettling,
  };
}"""

def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p

def post_json(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body or {}).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode() or '{}')

def measure(page):
    return page.evaluate(HELPERS_JS, {})

STOP_POLLS_JS = """() => {
  const vm = window.__adminbotVm;
  if (!vm) return;
  if (typeof vm.stopStatusPolling === 'function') vm.stopStatusPolling();
  if (typeof vm.stopCognitionPolling === 'function') vm.stopCognitionPolling();
  if (typeof vm.stopStoriesPolling === 'function') vm.stopStoriesPolling();
  if (typeof vm.stopDossierFeedPolling === 'function') vm.stopDossierFeedPolling();
}"""

def stop_polls(page):
    try:
        page.evaluate(STOP_POLLS_JS)
    except Exception:
        pass

_BOOT_SEQ = [0]
def boot(page, base, route, flags):
    _BOOT_SEQ[0] += 1
    post_json(base, '/__test/reset', {})
    post_json(base, '/__test/fault', flags or {})
    page.goto(base + '/?fixture_role=global&fxboot=' + str(_BOOT_SEQ[0]) + route, wait_until='domcontentloaded')
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
    return page

ROUTE_SPECS = [
    {'name': 'status', 'route': '#/', 'flags': {}, 'ready': ".status-health", 'wait': ".status-graph",
     'control': [".status-health .card-title", ".status-health .nc-row__value", ".status-health strong", ".status-health .nc-h2",
                 ".status-graph .card-title", ".status-graph strong"]},
    {'name': 'ai', 'route': '#/ai/llm', 'flags': {'long_connections': True}, 'ready': "[data-model-connections] .model-connection-row",
     'wait': ".model-center, [data-model-role]",
     'control': [".model-connection-row__name", ".model-role-card__title", ".model-task-row__label", ".model-connections__title"]},
    {'name': 'modules', 'route': '#/modules', 'flags': {'long_modules': True}, 'ready': ".module-card",
     'control': [".module-card .module-title", ".module-group-title", ".module-card-phrase"]},
]

PREPARE_CONTROL_JS = r"""(selList) => {
  const sc = window.NeuralScene && window.NeuralScene.current;
  const main = document.querySelector('main.scroll-area, .nc-main');
  if (!sc || !main) return null;
  const sr = main.getBoundingClientRect();
  const vh = Math.max(1, main.clientHeight || sr.height);
  const line = sr.top + vh * sc._scrollPoint();
  const band = sc._scrollBandHeight();
  const bandTop = line, bandBottom = line + band;
  const maxScroll = Math.max(0, main.scrollHeight - main.clientHeight);
  const curTop = main.scrollTop || 0;
  const bad = '.status-logs, .log-panel, .log-row, .nc-ascii, neural-ascii, .module-toolbar, .model-toolbar, .nc-home-brain-frame, .cognition-graph, canvas';
  const goodEl = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    if (el.closest && el.closest(bad)) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 18 || r.height < 7 || r.height > 80) return false;
    let own = '';
    if (el.childNodes) for (const cn of el.childNodes) {
      if (cn.nodeType === 3) own += cn.nodeValue || '';
    }
    own = own.replace(/\s+/g, ' ').trim();
    if (own.length < 4 || own.length > 160) return false;
    if (el.children && el.children.length > 6) return false;
    return true;
  };
  const candidates = [];
  const addFrom = (root) => {
    if (!root || !root.querySelectorAll) return;
    const els = root.querySelectorAll('h1,h2,h3,h4,h5,strong,b,span,div,p,summary,dt,dd,label');
    for (const el of els) {
      if (goodEl(el)) candidates.push(el);
      if (candidates.length > 350) break;
    }
  };
  for (const b of (sc._scrollBlocks || [])) {
    if (!b || b.stripOnly || !b.el || !b.el.isConnected) continue;
    const br = b.el.getBoundingClientRect();
    if (br.width < 40 || br.height < 20) continue;
    if (br.bottom < sr.top - 60 || br.top > sr.bottom + vh * 2.0) continue;
    addFrom(b.el);
  }
  const ordered = [];
  for (const sel of selList) {
    for (const el of document.querySelectorAll(sel)) {
      if (goodEl(el)) ordered.push(el);
    }
  }
  for (const el of candidates) ordered.push(el);
  let chosen = null, chosenStart = null;
  for (const el of ordered) {
    const r = el.getBoundingClientRect();
    const docTop = curTop + (r.top - sr.top);
    const rawStart = docTop - ((bandBottom + 24) - sr.top);
    if (rawStart < 4) continue;
    if (rawStart > maxScroll - (band + 100)) continue;
    chosen = el; chosenStart = Math.round(rawStart); break;
  }
  if (!chosen) {
    for (const el of ordered) {
      const r = el.getBoundingClientRect();
      const docTop = curTop + (r.top - sr.top);
      let st = Math.round(docTop - ((bandBottom + 24) - sr.top));
      st = Math.max(0, Math.min(maxScroll, st));
      if (maxScroll > band) { chosen = el; chosenStart = st; break; }
    }
  }
  if (!chosen) return { error: 'no control candidate', selList, candidates: candidates.length };
  window.__fxControlEl = chosen;
  window.__fxControlDocTop = curTop + (chosen.getBoundingClientRect().top - sr.top);
  if (!window.__fxControlEl.hasAttribute('data-fx-control')) {
    window.__fxControlEl.setAttribute('data-fx-control', '1');
  }
  return {
    text: (chosen.textContent || '').trim().slice(0, 80),
    selector: selList.find((s) => chosen.matches && chosen.matches(s)) || null,
    cls: String(chosen.className || '').slice(0, 60),
    docTop: +window.__fxControlDocTop.toFixed(1),
    startTop: chosenStart, maxScroll,
    line: +line.toFixed(1), bandTop: +bandTop.toFixed(1), bandBottom: +bandBottom.toFixed(1),
  };
}"""


def start_screencast(page):
    try:
        cdp = page.context.new_cdp_session(page)
        frames = []
        def onf(p):
            frames.append(p.get('data'))
            try:
                cdp.send('Page.screencastFrameAck', {'sessionId': p['sessionId']})
            except Exception:
                pass
        cdp.on('Page.screencastFrame', onf)
        cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': 62,
                                         'everyNthFrame': 1, 'maxWidth': 900, 'maxHeight': 560})
        return cdp, frames
    except Exception:
        return None, []

def stop_screencast(page, cdp, frames, label, name, direction):
    saved = []
    try:
        if cdp is not None:
            cdp.send('Page.stopScreencast')
    except Exception:
        pass
    try:
        if cdp is not None:
            cdp.detach()
    except Exception:
        pass
    sel = frames if len(frames) <= 14 else [frames[int(i * (len(frames) - 1) / 13)] for i in range(14)]
    for i, data in enumerate(sel):
        try:
            (EV / 'frames' / f'{label}_{name}_{direction}_{i}.jpg').write_bytes(base64.b64decode(data))
            saved.append(f'{label}_{name}_{direction}_{i}.jpg')
        except Exception:
            pass
    return saved

def rec_stats(frames):
    if not frames:
        return None
    ts = [f.get('t', 0) for f in frames]
    diffs = [ts[i] - ts[i - 1] for i in range(1, len(ts)) if ts[i] > ts[i - 1]]
    if not diffs:
        return {'n': len(frames), 'avgMs': None, 'p95Ms': None, 'maxMs': None, 'misses32': 0}
    ds = sorted(diffs)
    return {
        'n': len(frames),
        'avgMs': round(sum(diffs) / len(diffs), 1),
        'p95Ms': round(ds[min(len(ds) - 1, int(len(ds) * 0.95))], 1),
        'maxMs': round(ds[-1], 1),
        'misses32': sum(1 for d in diffs if d > 32),
        'effectFrames': sum(1 for f in frames if f.get('masks', 0) > 0 and f.get('srcPct', 0) > 0),
        'activeOverlayFrames': sum(1 for f in frames if f.get('vis') == 'visible'),
        'settlingFrames': sum(1 for f in frames if f.get('settling')),
    }

def wait_prepared(page, timeout_ms=7000):
    """Wait until the route layout stops oscillating (late data and the one-shot
    ASCII scramble fit), the scroller has settled, and a fresh usable snapshot
    covers the current band. If a previously captured block became stale, a
    settle update invalidates it and queues a fresh prewarm naturally."""
    t0 = time.time()
    prev_sig = None
    stable_since = None
    last = None
    forced = False
    while True:
        info = page.evaluate("""() => {
          const sc=NeuralScene.current; const main=document.querySelector('main.scroll-area, .nc-main');
          if(!sc||!sc._scrollCache||!main) return null;
          const sig=main.scrollHeight + '|' + [...main.querySelectorAll('.card, .status-grid > .card, .nc-home-summary, .nc-home-hero, .module-group, .model-connection-row')]
            .map(e=>{const r=e.getBoundingClientRect(); return Math.round(r.top)+','+Math.round(r.height);}).join(';');
          const er=sc._scrollEffectRect; let usable=0;
          if (er) sc._scrollCache.forEach((s,el)=>{ if(!el.isConnected) return; const r=el.getBoundingClientRect();
            if (!(r.bottom<er.top||r.top>er.bottom) && s.__ncContentShape==='snapshot' && sc._scrollSnapUsable(el,s,r)) usable++; });
          return {sig:sig, usable:usable, snapshots:sc._scrollCache.size, settling:!!sc._scrollSettling, capturing:!!sc._scrollCapturing};
        }""")
        now = time.time()
        if info:
            last = info
            if info['sig'] != prev_sig:
                prev_sig = info['sig']; stable_since = now
            stable_ms = (now - stable_since) * 1000
            if stable_ms >= 1400 and info.get('settling') and not info.get('capturing') and info.get('usable', 0) > 0:
                return {'ok': True, 'ms': round((now - t0) * 1000), **info}
            # Layout is stable and settled, but the cached raster was captured
            # before the late ASCII fit: ask the settled engine to refresh it.
            if stable_ms >= 800 and info.get('settling') and not info.get('capturing') and info.get('usable', 0) == 0 and not forced:
                forced = True
                page.evaluate("""() => { const sc=NeuralScene.current; if(!sc) return;
                  sc._updateScrollSource(true);
                  if (sc._scrollSettling === true && sc._scheduleScrollPrewarm) sc._scheduleScrollPrewarm(10);
                }""")
            if (now - t0) * 1000 >= timeout_ms:
                return {'ok': False, 'ms': round((now - t0) * 1000), **(info or {})}
            if forced and (now - t0) * 1000 >= timeout_ms:
                return {'ok': False, 'ms': round((now - t0) * 1000), **(info or {})}
        elif (now - t0) * 1000 >= timeout_ms:
            return {'ok': False, 'ms': round((now - t0) * 1000)}
        page.wait_for_timeout(140)

def choose_and_position(page, spec):
    info = page.evaluate(PREPARE_CONTROL_JS, spec['control'])
    if not info or info.get('error'):
        return info
    page.evaluate("(t) => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = t; }", info['startTop'])
    page.wait_for_timeout(120)
    return info

def prep_timeline(page, base, spec, label, route_name, timeout_ms=8000):
    samples = []
    t0 = time.time()
    last_sample = -1
    page.evaluate("() => { window.__fxPrepT0 = performance.now(); }")
    first_band = None
    while True:
        elapsed = (time.time() - t0) * 1000
        st = page.evaluate(PREP_JS, {})
        if st:
            samples.append(st)
            if first_band is None and st.get('usable', 0) > 0:
                first_band = elapsed
            if st.get('usable', 0) > 0 and elapsed >= 800:
                break
            if elapsed >= timeout_ms:
                break
        page.wait_for_timeout(400)
    return {'samples': samples, 'firstUsableMs': None if first_band is None else round(first_band),
            'totalMs': round((time.time() - t0) * 1000)}

def run_route(page, base, spec, label):
    name = spec['name']
    flags = dict(spec.get('flags') or {})
    boot(page, base, spec['route'], flags)
    page.wait_for_function("(sel) => !!document.querySelector(sel)", arg=spec['ready'], timeout=20000)
    page.wait_for_timeout(120)
    stop_polls(page)
    # reset instrumentation after route boot
    page.evaluate("() => { window.__fxControlEl = null; if (window.__fxSnapshotLog) window.__fxSnapshotLog = []; if (window.__fxLong) { window.__fxLong.count=0; window.__fxLong.max=0; } if (window.__fxGL) { window.__fxGL.points=0; window.__fxGL.draws=0; window.__fxGL.totalPoints=0; window.__fxGL.totalDraws=0; } }")
    res = {'route': spec['route'], 'name': name, 'errors': []}
    # --- Cold/short gesture before prep: single wheel right after first content ---
    cold = {}
    try:
        page.evaluate(RECORDER_START_JS)
        box = page.locator('main.scroll-area, .nc-main').bounding_box()
        if box:
            page.mouse.move(box['x'] + min(box['width'] * 0.5, 400), box['y'] + min(box['height'] * 0.5, 250))
            page.mouse.wheel(0, 120)
        page.wait_for_timeout(650)
        frames = page.evaluate(RECORDER_STOP_JS)
        cold = {'framesN': len(frames), 'frames': frames, 'state': measure(page)}
        page.wait_for_timeout(250)
        page.screenshot(path=str(EV / 'frames' / f'{label}_{name}_cold_short.jpg'), type='jpeg', quality=72)
        cold['state2'] = measure(page)
    except Exception as e:
        cold = {'error': str(e)}
    res['coldShortWheel'] = cold
    # --- Preparation timeline ---
    res['prep'] = prep_timeline(page, base, spec, label, name, timeout_ms=7500)
    prep_state = measure(page)
    res['preparedState'] = prep_state
    # --- Prepared short wheel ---
    page.wait_for_timeout(300)
    pre2 = measure(page)
    try:
        page.evaluate(RECORDER_START_JS)
        box = page.locator('main.scroll-area, .nc-main').bounding_box()
        if box:
            page.mouse.move(box['x'] + min(box['width'] * 0.5, 400), box['y'] + min(box['height'] * 0.5, 240))
            page.mouse.wheel(0, 140)
        page.wait_for_timeout(900)
        frames = page.evaluate(RECORDER_STOP_JS)
        post = measure(page)
        res['preparedShortWheel'] = {'pre': pre2, 'frames': frames, 'state': post,
            'activeMaskFrames': sum(1 for f in frames if f.get('masks', 0) > 0 and f.get('srcPct', 0) > 0),
            'visibleOverlayFrames': sum(1 for f in frames if f.get('vis') == 'visible')}
        page.screenshot(path=str(EV / 'frames' / f'{label}_{name}_prepared_short.jpg'), type='jpeg', quality=72)
    except Exception as e:
        res['preparedShortWheel'] = {'error': str(e)}
    page.wait_for_timeout(300)
    res['waitPrepared'] = wait_prepared(page, timeout_ms=5000)
    # --- Choose control line and slow scroll down / reverse through band ---
    cinfo = choose_and_position(page, spec)
    res['control'] = cinfo
    if cinfo and not cinfo.get('error'):
        res['waitAtControl'] = wait_prepared(page, timeout_ms=6000)
        stop_polls(page)
        try:
            page.wait_for_function("""() => { const sc=NeuralScene.current; const c=window.__fxControlEl; if(!sc||!c) return false;
              let blk=c;
              while (blk && blk !== document.body) {
                if (sc._scrollBlocks && sc._scrollBlocks.some(b => b.el === blk)) break;
                blk = blk.parentElement;
              }
              if (!blk || blk === document.body) return true;
              const r=blk.getBoundingClientRect();
              const s=sc._scrollCache ? sc._scrollCache.get(blk) : null;
              if (s && sc._scrollSnapUsable(blk, s, r)) return true;
              return !s && false; }""", timeout=3500)
        except Exception:
            pass
        page.wait_for_timeout(140)
    slow = {}
    try:
        if cinfo and not cinfo.get('error'):
            try:
                page.wait_for_function("""() => { const sc=NeuralScene.current; const c=window.__fxControlEl; if(!sc||!c) return false;
                  let blk=c;
                  while (blk && blk !== document.body) {
                    if (sc._scrollBlocks && sc._scrollBlocks.some(b => b.el === blk)) break;
                    blk = blk.parentElement;
                  }
                  if (!blk || blk === document.body) return true;
                  const r=blk.getBoundingClientRect();
                  const s=sc._scrollCache ? sc._scrollCache.get(blk) : null;
                  if (s && sc._scrollSnapUsable(blk, s, r)) return true;
                  // Ensure the control line's own block is waiting on ready snapshot; timeout quickly.
                  return !s && false; }""", timeout=2500)
            except Exception:
                pass
            page.wait_for_timeout(160)
            rec = page.evaluate(RECORDER_START_JS)
            cdp, scframes = start_screencast(page)
            start_top = page.evaluate("() => document.querySelector('main.scroll-area, .nc-main').scrollTop")
            step = max(8, int(((cinfo['bandBottom'] - cinfo['line']) + 55) / 10))
            frames_d = []
            for i in range(12):
                page.evaluate("(t) => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = t; }", start_top + i * step)
                page.wait_for_timeout(35)
                frames_d.append(measure(page))
            rec_frames = page.evaluate(RECORDER_STOP_JS)
            saved_d = stop_screencast(page, cdp, scframes, label, name, 'slow_down')
            slow['down'] = {'step': step, 'startTop': start_top, 'states': frames_d, 'recFr': rec_frames,
                            'framesSaved': saved_d,
                            'masksMax': max(s.get('masks', 0) for s in frames_d),
                            'srcPctMax': max((s.get('source') or {}).get('nonzeroPct', 0) for s in frames_d),
                            'effectFrames': sum(1 for s in frames_d if s.get('masks', 0) > 0 and (s.get('source') or {}).get('nonzeroPct', 0) > 0),
                            'settlingFrames': sum(1 for s in frames_d[1:] if s.get('settling')),
                            'frameStats': rec_stats(rec_frames)}
            rev_start = page.evaluate("() => document.querySelector('main.scroll-area, .nc-main').scrollTop")
            rec = page.evaluate(RECORDER_START_JS)
            cdp, scframes = start_screencast(page)
            frames_r = []
            for i in range(1, 13):
                page.evaluate("(t) => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = t; }", max(0, rev_start - i * step))
                page.wait_for_timeout(35)
                frames_r.append(measure(page))
            rec_r = page.evaluate(RECORDER_STOP_JS)
            saved_r = stop_screencast(page, cdp, scframes, label, name, 'reverse')
            slow['reverse'] = {'step': step, 'startTop': rev_start, 'states': frames_r, 'recFr': rec_r,
                               'framesSaved': saved_r,
                               'masksMax': max(s.get('masks', 0) for s in frames_r),
                               'srcPctMax': max((s.get('source') or {}).get('nonzeroPct', 0) for s in frames_r),
                               'effectFrames': sum(1 for s in frames_r if s.get('masks', 0) > 0 and (s.get('source') or {}).get('nonzeroPct', 0) > 0),
                               'settlingFrames': sum(1 for s in frames_r[1:] if s.get('settling')),
                               'frameStats': rec_stats(rec_r)}
            page.wait_for_timeout(800)
            page.evaluate("(t) => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = t; }", max(0, start_top))
            page.wait_for_timeout(180)
            try:
                page.evaluate(RECORDER_START_JS)
                box = page.locator('main.scroll-area, .nc-main').bounding_box()
                wheel_states = []
                if box:
                    page.mouse.move(box['x'] + min(box['width'] * 0.5, 320), box['y'] + min(box['height'] * 0.5, 240))
                    for wi in range(8):
                        page.mouse.wheel(0, 34)
                        page.wait_for_timeout(55)
                        wheel_states.append(measure(page))
                wheel_rec = page.evaluate(RECORDER_STOP_JS)
                page.wait_for_timeout(1200)
                after_wheel = measure(page)
                slow['wheel'] = {'states': wheel_states, 'recFr': wheel_rec, 'after': after_wheel,
                                 'settlingFrames': sum(1 for s in wheel_states[1:] if s.get('settling')),
                                 'effectFrames': sum(1 for s in wheel_states if s.get('masks', 0) > 0 and (s.get('source') or {}).get('nonzeroPct', 0) > 0),
                                 'frameStats': rec_stats(wheel_rec)}
            except Exception as eW:
                slow['wheel'] = {'error': str(eW)}
    except Exception as e:
        slow = {'error': str(e)}
    res['slowScroll'] = slow
    # --- Fast scroll jump ---
    try:
        page.wait_for_timeout(650)
        before_fast = measure(page)
        maxScroll = page.evaluate("() => { const m=document.querySelector('main.scroll-area, .nc-main'); return Math.max(0, m.scrollHeight - m.clientHeight); }")
        target = max(0, min(maxScroll, (before_fast.get('scrollTop') or 0) + (before_fast.get('clientHeight') or 700) * 2.2))
        page.evaluate(RECORDER_START_JS)
        page.evaluate("(t) => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = t; }", target)
        page.wait_for_timeout(260)
        fast_states = [measure(page)]
        page.screenshot(path=str(EV / 'frames' / f'{label}_{name}_fast.jpg'), type='jpeg', quality=70)
        page.wait_for_timeout(500)
        fast_states.append(measure(page))
        fast_rec = page.evaluate(RECORDER_STOP_JS)
        res['fastScroll'] = {'target': target, 'states': fast_states, 'recFr': fast_rec,
                             'anyBlankVisible': any((s.get('visibleTextBlocks', 0) > 0 and s.get('transparentTextBlocks', 0) >= s.get('visibleTextBlocks', 0) and s.get('masks', 0) == 0) for s in fast_states)}
    except Exception as e:
        res['fastScroll'] = {'error': str(e)}
    # --- Selection exclusion / input holes ---
    try:
        page.wait_for_timeout(400)
        sel = page.evaluate("""() => {
          const sc=NeuralScene.current; const main=document.querySelector('main.scroll-area, .nc-main');
          const er=sc._scrollEffectRect || {top: innerHeight*0.76, bottom: innerHeight};
          let target=null;
          for (const el of document.querySelectorAll('.card, .module-card, .model-connection-row, .model-role-card, .hub-card')) {
            const r=el.getBoundingClientRect();
            if (r.width<40 || r.height<20) continue;
            if (r.bottom < er.top || r.top > er.bottom) continue;
            target=el; break;
          }
          if (!target) return {error:'no block in band'};
          const tn=null;
          const walker=document.createTreeWalker(target, NodeFilter.SHOW_TEXT);
          let node=null;
          while ((node=walker.nextNode())) { if (node.nodeValue && node.nodeValue.trim().length>6) break; }
          if (!node) return {error:'no text'};
          const range=document.createRange(); range.selectNodeContents(node);
          const s=window.getSelection(); s.removeAllRanges(); s.addRange(range);
          return {text:s.toString().slice(0,60), cls:String(target.className).slice(0,50)};
        }""")
        if sel and not sel.get('error'):
            page.evaluate("() => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop += 18; }")
            page.wait_for_timeout(140)
            sel_state = measure(page)
            sel['selected'] = page.evaluate("""() => {
              const s=window.getSelection(); if(!s||!s.rangeCount) return '';
              const n=s.getRangeAt(0).startContainer;
              const el=n.nodeType===1?n:n.parentElement;
              window.__fxSelectionMasked = !!(el && el.closest && el.closest('[data-nc-scroll-mask]'));
              return s.toString().slice(0,60);
            }""")
            sel['selectionMasked'] = page.evaluate("() => !!window.__fxSelectionMasked")
            sel['state'] = sel_state
            page.evaluate("() => { if (window.getSelection) window.getSelection().removeAllRanges(); }")
        res['selection'] = sel
    except Exception as e:
        res['selection'] = {'error': str(e)}
    # --- Effect vs no-effect fixed layers at same scrollTop (screenshot comparison input) ---
    try:
        page.wait_for_timeout(250)
        st_before = measure(page)
        # force overlay active at same position
        page.evaluate("""() => { const sc=NeuralScene.current; if(!sc) return;
          if (sc._scrollSettleTimer) { clearTimeout(sc._scrollSettleTimer); sc._scrollSettleTimer=0; }
          if (sc._scrollHideTimer) { clearTimeout(sc._scrollHideTimer); sc._scrollHideTimer=0; }
          sc._scrollSettling=false; sc._showScrollOverlay(); sc._updateScrollSource(true);
          if (sc.vendor.scrollEngine && sc.vendor.scrollEngine.invalidateSource) sc.vendor.scrollEngine.invalidateSource();
          if (sc.vendor.scrollEngine && sc.vendor.scrollEngine.poke) sc.vendor.scrollEngine.poke();
        }""")
        page.wait_for_timeout(260)
        eff_state = measure(page)
        page.screenshot(path=str(EV / 'frames' / f'{label}_{name}_fixed_effect.png'))
        page.evaluate("""() => { const sc=NeuralScene.current; sc._scrollOverlayVisible=false; sc._hideScrollOverlay();
          document.querySelectorAll('[data-nc-scroll-mask]').forEach(e => e.removeAttribute('data-nc-scroll-mask'));
          if (sc._scrollSettleTimer) clearTimeout(sc._scrollSettleTimer);
          if (sc._scrollHideTimer) clearTimeout(sc._scrollHideTimer);
          sc._scrollSettling = true; }""")
        page.wait_for_timeout(120)
        noeff_state = measure(page)
        page.screenshot(path=str(EV / 'frames' / f'{label}_{name}_fixed_noeffect.png'))
        res['fixedLayers'] = {'effect': eff_state, 'noeffect': noeff_state,
                              'sameScrollTop': eff_state.get('scrollTop') == noeff_state.get('scrollTop'),
                              'headerUnmasked': all(not (m.get('maskedClasses') or []) for m in [eff_state])}
    except Exception as e:
        res['fixedLayers'] = {'error': str(e)}
    # --- Late data, theme/font invalidation, height, tab/route ---
    try:
        late = {}
        page.wait_for_timeout(200)
        # Position a block with a prepared snapshot inside the effect band and
        # force the active overlay mask, then mutate its value (late data).
        pos = None
        if cinfo and not cinfo.get('error'):
            pos = cinfo.get('startTop', 0) + 5 * max(8, int(((cinfo['bandBottom'] - cinfo['line']) + 55) / 10))
        setup = page.evaluate("""(pos) => {
          const sc=NeuralScene.current; const main=document.querySelector('main.scroll-area, .nc-main');
          if (pos != null) main.scrollTop = pos;
          if (sc._scrollSettleTimer) { clearTimeout(sc._scrollSettleTimer); sc._scrollSettleTimer=0; }
          if (sc._scrollHideTimer) { clearTimeout(sc._scrollHideTimer); sc._scrollHideTimer=0; }
          sc._scrollSettling=false; sc._showScrollOverlay(); sc._updateScrollSource(true);
          if (sc.vendor.scrollEngine && sc.vendor.scrollEngine.poke) sc.vendor.scrollEngine.poke();
          return {top: main.scrollTop, masks: document.querySelectorAll('[data-nc-scroll-mask]').length};
        }""", pos)
        page.wait_for_timeout(150)
        late['setup'] = page.evaluate("""() => {
          const sc=NeuralScene.current; const main=document.querySelector('main.scroll-area, .nc-main');
          const masked=[...document.querySelectorAll('[data-nc-scroll-mask]')];
          if (!masked.length) return {error:'no masked block', top:main.scrollTop, snapshots: sc._scrollCache.size};
          const el=masked[0];
          window.__fxLateEl=el;
          const t=el.querySelector('.card-title, .module-title, .model-role-card__title, .model-connection-row__name, h2, h3, strong, span, div');
          if (!t) return {error:'no text target'};
          const before = (t.textContent || '').trim().slice(0, 60);
          t.textContent = before + ' 99';
          return {cls:String(el.className).slice(0,60), before:before, after:(t.textContent||'').trim().slice(0,60)};
        }""")
        page.wait_for_timeout(160)
        late['afterMutation'] = measure(page)
        late['mutationTargetMasked'] = page.evaluate("() => !!(window.__fxLateEl && window.__fxLateEl.hasAttribute('data-nc-scroll-mask'))")
        late['textFillAfterMutation'] = page.evaluate("""() => { const el=window.__fxLateEl; if(!el) return null;
          const t=el.querySelector('.card-title, .module-title, .model-role-card__title, .model-connection-row__name, h2, h3, strong, span, div');
          return t ? getComputedStyle(t).webkitTextFillColor : null; }""")
        late['cacheAfterMutation'] = measure(page).get('cache')
        # Return to the settled state naturally (a forced active overlay cannot
        # prewarm while scrolling); then a theme/font-size style change on html
        # must invalidate the prepared cache and trigger fresh captures.
        page.evaluate("() => { const sc=NeuralScene.current; if(!sc) return; if (sc._scrollSettling !== true) sc._settleScrollNow(); }")
        page.wait_for_timeout(650)
        log_before = page.evaluate("() => (window.__fxSnapshotLog || []).length")
        page.evaluate("() => { document.documentElement.classList.add('fx-theme-probe'); document.documentElement.style.setProperty('--fx-probe', '1'); }")
        deadline = time.time() + 3.0
        log_after = log_before
        while time.time() < deadline:
            page.wait_for_timeout(140)
            log_after = page.evaluate("() => (window.__fxSnapshotLog || []).length")
            if log_after > log_before:
                break
        page.wait_for_timeout(180)
        late['afterThemeChange'] = measure(page)
        late['themeSnapshotLogBefore'] = log_before
        late['themeSnapshotLogAfter'] = page.evaluate("() => (window.__fxSnapshotLog || []).length")
        page.evaluate("() => { document.documentElement.classList.remove('fx-theme-probe'); document.documentElement.style.removeProperty('--fx-probe'); }")
        # height change
        page.set_viewport_size({'width': 1440, 'height': 820})
        page.wait_for_timeout(260)
        late['afterResize'] = measure(page)
        page.set_viewport_size({'width': 1440, 'height': 900})
        page.wait_for_timeout(260)
        late['afterResizeBack'] = measure(page)
        # tab/route switch and back
        page.evaluate("() => { location.hash = '#/modules'; }")
        page.wait_for_timeout(320)
        late['afterRoute'] = measure(page)
        page.evaluate("() => { location.hash = %r; }" % spec['route'])
        page.wait_for_timeout(520)
        late['afterReturn'] = measure(page)
        res['lateData'] = late
    except Exception as e:
        res['lateData'] = {'error': str(e)}
    return res

def run_label(root: pathlib.Path, label: str, port: int):
    (EV / 'raw').mkdir(parents=True, exist_ok=True)
    (EV / 'frames').mkdir(parents=True, exist_ok=True)
    (EV / 'shots').mkdir(parents=True, exist_ok=True)
    base = f'http://127.0.0.1:{port}'
    srv = subprocess.Popen([sys.executable, str(FIXTURE), '--port', str(port), '--root', str(root)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = {'probe': 'R05-FX-01 Particle Scroll rendered probe', 'label': label, 'root': str(root),
           'timestamp': datetime.now(timezone.utc).isoformat(),
           'environment': 'headless Chromium/SwiftShader over loopback synthetic fixture; real web/ files; not live Telegram',
           'routes': {}, 'checks': {}, 'errors': []}
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + '/web/', timeout=1).read(16); break
            except Exception:
                time.sleep(0.08)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROME_DEFAULT, args=ARGS)
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page()
            errs = []
            page.on('pageerror', lambda e: errs.append(str(e)))
            page.on('console', lambda m: errs.append(m.text[:200]) if m.type == 'error' else None)
            for spec in ROUTE_SPECS:
                res = run_route(page, base, spec, label)
                out['routes'][spec['name']] = res
            # 20 scroll settle cycles on status for accumulation check
            boot(page, base, '#/status', {})
            page.wait_for_function("() => !!document.querySelector('.status-health')", timeout=15000)
            page.wait_for_timeout(2200)
            cycles = []
            for i in range(20):
                page.evaluate("() => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = (m.scrollTop + 180) % Math.max(200, m.scrollHeight - m.clientHeight - 10); }")
                page.wait_for_timeout(90)
                cycles.append(measure(page))
            page.wait_for_timeout(1500)
            out['lifecycle20'] = {'samples': cycles, 'after': page.evaluate("""() => { const sc=NeuralScene.current; return {overlays:document.querySelectorAll('.nc-scroll-overlay').length, canvases:document.querySelectorAll('canvas').length, masks:document.querySelectorAll('[data-nc-scroll-mask]').length, engines:!!(sc&&sc.vendor&&sc.vendor.scrollEngine), attr: sc&&sc.root?sc.root.getAttribute('data-scroll-effect'):null, long: window.__fxLong}; }""")}
            # reduced motion context
            rctx = browser.new_context(viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
            rctx.add_init_script(INIT_HOOK)
            rp = rctx.new_page(); rerrs = []
            rp.on('pageerror', lambda e: rerrs.append(str(e)))
            boot(rp, base, '#/status', {})
            rp.wait_for_function("() => !!document.querySelector('.status-health')", timeout=15000)
            stop_polls(rp)
            rp.wait_for_timeout(500)
            rp.evaluate("() => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = 320; }")
            rp.wait_for_timeout(350)
            rm = measure(rp)
            rp.screenshot(path=str(EV / 'frames' / f'{label}_status_reduced.jpg'), type='jpeg', quality=72)
            out['reducedMotion'] = {'state': rm, 'errors': rerrs[:5]}
            rctx.close()
            # light mode on status after boot: keep visible assembly in light,
            # then restore full quality and verify the same behaviour.
            lctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            lctx.add_init_script(INIT_HOOK)
            lp = lctx.new_page()
            boot(lp, base, '#/status', {})
            lp.wait_for_function("() => !!document.querySelector('.status-health')", timeout=15000)
            stop_polls(lp)
            lwait0 = wait_prepared(lp, timeout_ms=7000)
            before_light = measure(lp)
            lp.evaluate("() => { const sc=NeuralScene.current; if(sc && sc._setInternalMode) sc._setInternalMode('light'); }")
            lp.wait_for_timeout(350)
            # Quality modes can re-run decorative ASCII recipes; wait for the
            # resulting layout to stabilise and the settled cache to refresh.
            lwait1 = wait_prepared(lp, timeout_ms=7000)
            stop_polls(lp)
            light_states = []
            ltop0 = lp.evaluate("() => document.querySelector('main.scroll-area, .nc-main').scrollTop")
            for i in range(12):
                lp.evaluate("(t) => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = t; }", ltop0 + (i + 1) * 18)
                lp.wait_for_timeout(35)
                light_states.append(measure(lp))
            light_state = {
                'pre': before_light, 'states': light_states,
                'effective': (light_states[-1] if light_states else {}).get('effective'),
                'masksMax': max((s.get('masks') or 0) for s in light_states) if light_states else 0,
                'srcPctMax': max(((s.get('source') or {}).get('nonzeroPct') or 0) for s in light_states) if light_states else 0,
                'effectFrames': sum(1 for s in light_states if (s.get('masks') or 0) > 0 and ((s.get('source') or {}).get('nonzeroPct') or 0) > 0),
                'waitPrepared': lwait0,
                'waitPreparedLight': lwait1,
            }
            lp.screenshot(path=str(EV / 'frames' / f'{label}_status_light.jpg'), type='jpeg', quality=72)
            lp.evaluate("() => { const sc=NeuralScene.current; if(sc && sc._setInternalMode) sc._setInternalMode(null); }")
            lp.wait_for_timeout(350)
            lwait2 = wait_prepared(lp, timeout_ms=7000)
            stop_polls(lp)
            # scroll within the same prepared card back up and verify restored full quality
            ltop1 = lp.evaluate("() => document.querySelector('main.scroll-area, .nc-main').scrollTop")
            restored_states = []
            for i in range(10):
                lp.evaluate("(t) => { const m=document.querySelector('main.scroll-area, .nc-main'); m.scrollTop = t; }", max(0, ltop1 - (i + 1) * 16))
                lp.wait_for_timeout(35)
                restored_states.append(measure(lp))
            restored = {
                'states': restored_states,
                'effective': (restored_states[-1] if restored_states else {}).get('effective'),
                'masksMax': max((s.get('masks') or 0) for s in restored_states) if restored_states else 0,
                'srcPctMax': max(((s.get('source') or {}).get('nonzeroPct') or 0) for s in restored_states) if restored_states else 0,
                'effectFrames': sum(1 for s in restored_states if (s.get('masks') or 0) > 0 and ((s.get('source') or {}).get('nonzeroPct') or 0) > 0),
                'waitPrepared': lwait2,
            }
            out['lightMode'] = {'before': before_light, 'light': light_state, 'restored': restored}
            lctx.close()
            # Android-like touch scroll in a mobile viewport via CDP touch events.
            tctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1,
                                       has_touch=True, is_mobile=True)
            tctx.add_init_script(INIT_HOOK)
            tp = tctx.new_page(); terrs = []
            tp.on('pageerror', lambda e: terrs.append(str(e)))
            boot(tp, base, '#/status', {})
            tp.wait_for_function("() => !!document.querySelector('.status-health')", timeout=15000)
            stop_polls(tp)
            try:
                twait = wait_prepared(tp, timeout_ms=7000)
                stop_polls(tp)
                tp.evaluate(RECORDER_START_JS)
                tcdp = tctx.new_cdp_session(tp)
                # Manual swipe (CDP synthesizeScrollGesture with touch source is
                # ignored in headless Chromium; dispatchTouchEvent is real touch).
                tcdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': 195, 'y': 600}]})
                for ty in range(580, 240, -30):
                    tcdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': 195, 'y': ty}]})
                    tp.wait_for_timeout(18)
                tcdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
                tp.wait_for_timeout(220)
                t_state = measure(tp)
                t_rec = tp.evaluate(RECORDER_STOP_JS)
                tp.screenshot(path=str(EV / 'frames' / f'{label}_status_touch_390.jpg'), type='jpeg', quality=72)
                tp.wait_for_timeout(900)
                t_after = measure(tp)
                out['mobileTouch'] = {'waitPrepared': twait, 'state': t_state, 'frames': t_rec, 'after': t_after,
                                      'frameStats': rec_stats(t_rec), 'errors': terrs[:5]}
            except Exception as eT:
                out['mobileTouch'] = {'error': str(eT), 'errors': terrs[:5]}
            tctx.close()
            out['errors'] = errs[:20]
            ctx.close()
            browser.close()
    finally:
        srv.terminate()
        try: srv.wait(timeout=3)
        except Exception: srv.kill()
    # checks
    ch = out['checks']
    routes = out['routes']
    def frames_effect(fr):
        return sum(1 for f in fr if f.get('masks', 0) > 0 and f.get('srcPct', 0) > 0)
    ch['engine_registered_all_routes'] = all(r.get('preparedState', {}).get('engine') and r.get('preparedState', {}).get('scrollHostIsMain') for r in routes.values())
    ch['prep_band_useful'] = all((r.get('prep') or {}).get('firstUsableMs') is not None for r in routes.values())
    ch['prepared_short_wheel_effect'] = all((r.get('preparedShortWheel') or {}).get('activeMaskFrames', 0) >= 1 for r in routes.values())
    ch['slow_down_multi_frame_effect'] = all((r.get('slowScroll', {}).get('down', {}) or {}).get('effectFrames', 0) >= 3 for r in routes.values())
    ch['reverse_multi_frame_effect'] = all((r.get('slowScroll', {}).get('reverse', {}) or {}).get('effectFrames', 0) >= 3 for r in routes.values())
    ch['slow_no_settle_between_steps'] = all(((r.get('slowScroll', {}).get('down', {}) or {}).get('settlingFrames', 99) == 0 and ((r.get('slowScroll', {}).get('wheel', {}) or {}).get('settlingFrames', 99) == 0)) for r in routes.values())
    ch['fast_no_blank'] = all(not ((r.get('fastScroll') or {}).get('anyBlankVisible')) for r in routes.values())
    ch['selection_unmasked_preserved'] = all(bool((r.get('selection') or {}).get('error')) or (bool((r.get('selection') or {}).get('selected')) and not (r.get('selection') or {}).get('selectionMasked', True)) for r in routes.values())
    ch['late_data_unmasked_immediate'] = all(not (r.get('lateData', {}) or {}).get('mutationTargetMasked', True) for r in routes.values())
    ch['fixed_layers_same_scroll'] = all((r.get('fixedLayers') or {}).get('sameScrollTop') for r in routes.values())
    ch['lifecycle_no_accumulation'] = (out.get('lifecycle20', {}).get('after', {}).get('overlays') == 1 and out.get('lifecycle20', {}).get('after', {}).get('engines') and not out['lifecycle20']['after'].get('masks') and not out['lifecycle20']['after'].get('attr'))
    ch['reduced_motion_off'] = (out.get('reducedMotion', {}).get('state', {}).get('effective') == 'off' and not (out.get('reducedMotion', {}).get('state', {}).get('engine')))
    ch['theme_change_invalidates'] = all((r.get('lateData', {}) or {}).get('themeSnapshotLogAfter', 0) > (r.get('lateData', {}) or {}).get('themeSnapshotLogBefore', 0) for r in routes.values())
    lm = out.get('lightMode', {})
    ch['light_still_visible_assembly'] = ((lm.get('light', {}).get('effectFrames', 0) >= 3 and lm.get('light', {}).get('srcPctMax', 0) > 0) and lm.get('restored', {}).get('effective') == 'full' and lm.get('restored', {}).get('effectFrames', 0) >= 3)
    ch['no_page_errors'] = not out['errors'] and not out.get('reducedMotion', {}).get('errors')
    mt = out.get('mobileTouch') or {}
    ch['mobile_touch_visible_effect'] = bool(mt) and not mt.get('error') and (mt.get('state', {}).get('effective') in ('full','light')) and ((mt.get('state', {}).get('masks', 0) >= 1) or (mt.get('state', {}).get('source', {}) or {}).get('nonzeroPct', 0) > 0 or (mt.get('frameStats', {}) or {}).get('effectFrames', 0) >= 1)
    (EV / 'raw' / f'{label}_fx_scroll.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({'label': label, 'checks': ch, 'errors': out['errors']}, ensure_ascii=False))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=str(REPO))
    ap.add_argument('--label', default='after')
    ap.add_argument('--port', type=int, default=0)
    args = ap.parse_args()
    run_label(pathlib.Path(args.root).resolve(), args.label, args.port or free_port())

if __name__ == '__main__':
    main()
