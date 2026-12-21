#!/usr/bin/env python3
"""R04-06 combined rendered probe on the integrated 2.58.374 live-fix candidate.

Own loopback fixture (synthetic data only; no production/Telegram/secrets)
serves the REAL web/ files. Verifies R04-01..05 coexist across widths,
transitions and 20 lifecycle cycles; writes safe raw JSON + screenshots.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve()
SCRIPTS = HERE.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from probe_shop_scroll import (  # noqa: E402
    MEASURE as SHOP_MEASURE, HOLD as SHOP_HOLD, check_metrics as shop_check_metrics,
)
EV = HERE.parents[1]
REPO = HERE.parents[5]
ARGS = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"]
WIDTHS = [320, 360, 390, 412, 640, 768, 1024, 1366, 1432, 1440, 1600]
TRANSITION_COLS = {599: 70, 600: 70, 639: 75, 640: 75, 641: 76, 1023: 123,
                   1024: 54, 1025: 54, 1431: 71, 1432: 71, 1433: 72}
HEIGHTS = {320: 640, 360: 740, 390: 844, 412: 915, 640: 800, 768: 1024,
           1024: 768, 1366: 900, 1432: 900, 1440: 900, 1600: 1000}

INIT_HOOK = r"""(() => {
  // preserve WebGL2 drawing buffer so the probe can inspect source alpha safely
  try {
    const origGet = HTMLCanvasElement.prototype.getContext;
    window.__p6 = {contexts: 0, canvasesCreated: 0, rafPending: 0,
      listeners: new Map(), timers: new Map(), api: [], errors: []};
    HTMLCanvasElement.prototype.getContext = function(type, opts) {
      if (type === 'webgl2' || type === 'webgl') {
        opts = Object.assign({}, opts || {}, {preserveDrawingBuffer: true});
        if (!this.__p6Ctx) { this.__p6Ctx = type; window.__p6.contexts++; }
      }
      return origGet.call(this, type, opts);
    };
    const origCreate = document.createElement.bind(document);
    document.createElement = function(tag, opts) {
      const el = origCreate(tag, opts);
      if (String(tag).toLowerCase() === 'canvas') window.__p6.canvasesCreated++;
      return el;
    };
    const origAdd = EventTarget.prototype.addEventListener;
    const origRem = EventTarget.prototype.removeEventListener;
    const keyOf = (t, type, fn, opts) => {
      try {
        const tid = t === window ? 'window' : t === document ? 'document' :
          (t && t.tagName ? t.tagName + (t.id ? '#' + t.id : '') : 'other');
        const cap = !!(opts && (typeof opts === 'object' ? opts.capture : opts));
        return tid + ':' + type + ':' + cap;
      } catch (e) { return 'other:' + type; }
    };
    EventTarget.prototype.addEventListener = function(type, fn, opts) {
      try {
        window.__p6.listeners.set(keyOf(this, type, fn, opts),
          (window.__p6.listeners.get(keyOf(this, type, fn, opts)) || 0) + 1);
      } catch (e) {}
      return origAdd.call(this, type, fn, opts);
    };
    EventTarget.prototype.removeEventListener = function(type, fn, opts) {
      try {
        const k = keyOf(this, type, fn, opts);
        const n = (window.__p6.listeners.get(k) || 0) - 1;
        if (n > 0) window.__p6.listeners.set(k, n); else window.__p6.listeners.delete(k);
      } catch (e) {}
      return origRem.call(this, type, fn, opts);
    };
    const origRaf = window.requestAnimationFrame.bind(window);
    const origCancel = window.cancelAnimationFrame.bind(window);
    const rafIds = new Set();
    window.requestAnimationFrame = function(cb) {
      let id;
      id = origRaf(function(ts) { rafIds.delete(id); return cb(ts); });
      rafIds.add(id);
      window.__p6.rafPending = rafIds.size;
      return id;
    };
    window.cancelAnimationFrame = function(id) {
      rafIds.delete(id);
      window.__p6.rafPending = rafIds.size;
      return origCancel(id);
    };
    const origSetTimeout = window.setTimeout.bind(window);
    const origClearTimeout = window.clearTimeout.bind(window);
    const origSetInterval = window.setInterval.bind(window);
    const origClearInterval = window.clearInterval.bind(window);
    const tids = new Set(); const iids = new Set();
    window.setTimeout = function(fn, ms) {
      let id;
      id = origSetTimeout(function() { tids.delete(id); return typeof fn === 'function' ? fn.apply(this, arguments) : null; }, ms);
      tids.add(id); window.__p6.timers.set('timeout', tids.size); return id;
    };
    window.clearTimeout = function(id) { tids.delete(id); window.__p6.timers.set('timeout', tids.size); return origClearTimeout(id); };
    window.setInterval = function(fn, ms) { const id = origSetInterval(fn, ms); iids.add(id); window.__p6.timers.set('interval', iids.size); return id; };
    window.clearInterval = function(id) { iids.delete(id); window.__p6.timers.set('interval', iids.size); return origClearInterval(id); };
    const origFetch = window.fetch.bind(window);
    window.fetch = function(input, init) {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      let xchat = null;
      try {
        if (init && init.headers) {
          if (typeof init.headers.get === 'function') xchat = init.headers.get('X-Chat-Id');
          else if (init.headers['X-Chat-Id'] != null) xchat = init.headers['X-Chat-Id'];
        }
      } catch (e) {}
      const rec = {path: url.split('?')[0], query: url.includes('?') ? url.split('?')[1] : '',
                   method: (init && init.method) || 'GET', xchat: xchat,
                   t0: performance.now(), t1: null, status: null, ok: null, aborted: false};
      window.__p6.api.push(rec);
      if (init && init.signal) {
        try {
          if (init.signal.aborted) rec.aborted = true;
          init.signal.addEventListener('abort', () => { rec.aborted = true; }, {once: true});
        } catch (e) {}
      }
      return origFetch(input, init).then(r => {
        rec.t1 = performance.now(); rec.status = r.status; rec.ok = r.ok; return r;
      }).catch(e => { rec.t1 = performance.now(); rec.ok = false; throw e; });
    };
  } catch (e) { window.__p6InitError = String(e); }
})();"""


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


def get_json(url, headers=None, timeout=15):
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def get_raw(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, dict(r.headers), r.read()


def fault(page, api):
    # helper kept server-side only; page gets fresh state on navigation
    pass


class Checker:
    def __init__(self):
        self.checks = []
        self.ok = True

    def check(self, name, cond, detail=None):
        cond = bool(cond)
        if not cond:
            self.ok = False
        self.checks.append({"name": name, "pass": cond, "detail": detail})
        return cond


def boot(page, base, path="#/status", wait_ready=True):
    page.goto(base + "?fixture_role=global" + path, wait_until="domcontentloaded")
    if wait_ready:
        page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
    page.wait_for_timeout(250)


HB_METRICS = r"""() => {
  const pre = document.querySelector('.hb-ascii');
  const wrap = document.querySelector('.hb-wrap--ascii');
  const seg = document.querySelector('[data-status-seg="heartbeat"]');
  const vm = window.__adminbotVm || {};
  if (!pre) return {error: 'no .hb-ascii'};
  const rows = (pre.textContent || '').split('\n');
  const cs = getComputedStyle(pre);
  const span = document.createElement('span');
  span.style.cssText = 'position:absolute;left:-9999px;top:0;visibility:hidden;white-space:pre;padding:0;margin:0;border:0;display:inline-block;font-style:'+(cs.fontStyle||'normal')+';font-weight:'+(cs.fontWeight||'normal')+';font-size:'+cs.fontSize+';font-family:'+cs.fontFamily+';letter-spacing:'+(cs.letterSpacing||'normal')+';font-feature-settings:'+(cs.fontFeatureSettings||'normal')+';font-variant-ligatures:'+(cs.fontVariantLigatures||'normal')+';font-kerning:'+(cs.fontKerning||'normal')+';font-variant-emoji:'+(cs.fontVariantEmoji||'normal')+';text-rendering:'+(cs.textRendering||'auto')+';';
  document.body.appendChild(span);
  const glyphs = ['│','─','█','▄','▀','╭','╮','╰','╯','╷','┴','·',' ','—','0','%'];
  const widths = {};
  for (const g of glyphs) {
    span.textContent = g;
    let w = span.getBoundingClientRect().width;
    if (!(w > 0)) { span.textContent = g.repeat(10); w = span.getBoundingClientRect().width / 10; }
    widths[g] = w;
  }
  span.remove();
  const ws = Object.values(widths).filter(v => v > 0);
  const measuredCell = ws.length ? +Math.max(...ws).toFixed(6) : null;
  const vmCell = Number(vm.neuralHbChPx) > 0 ? Number(vm.neuralHbChPx) : null;
  const badgeEls = seg ? [...seg.querySelectorAll('.badge')] : [];
  const health = seg ? seg.querySelector('.health-status-line') : null;
  const healthVisible = !!(health && health.getBoundingClientRect().width > 0 && getComputedStyle(health).display !== 'none');
  const main = document.querySelector('main.scroll-area');
  return {
    rows: rows.length, cols: Math.max(0, ...rows.map(l => l.length)),
    lens: [...new Set(rows.map(l => l.length))],
    text: pre.textContent || '',
    fits: pre.scrollWidth <= pre.clientWidth + 1,
    preSW: pre.scrollWidth, preCW: pre.clientWidth,
    glyphSpread: ws.length ? +(Math.max(...ws) - Math.min(...ws)).toFixed(3) : null,
    measuredCell: measuredCell,
    vmCell: vmCell,
    vmEqual: vm.neuralHbChEqual,
    computedTextRendering: cs.textRendering,
    computedFontVariantEmoji: cs.fontVariantEmoji,
    opts: vm.heartbeatAsciiOpts ? JSON.parse(JSON.stringify(vm.heartbeatAsciiOpts)) : null,
    value: vm.heartbeatAsciiOpts ? vm.heartbeatAsciiOpts.value : null,
    state: vm.hbState || null,
    badgeCount: badgeEls.length,
    badgeText: badgeEls.length ? (badgeEls[0].textContent || '').trim() : null,
    healthVisible: healthVisible,
    statusCpu: vm.statusSys ? vm.statusSys.cpu : null,
    statusBarsText: (document.querySelector('.status-server__bars') || {}).textContent || null,
    docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    mainOverflow: main ? main.scrollWidth > main.clientWidth + 1 : null,
    wrapTransform: wrap ? getComputedStyle(wrap).transform : null,
    preTransform: cs.transform,
    fontFamily: cs.fontFamily,
  };
}"""


def hb_layout_errors(m):
    errs = []
    rows = (m.get("text") or "").split("\n")
    cols = m.get("cols", 0)
    compact = m.get("rows") == 28
    if not compact and m.get("rows") != 15:
        errs.append("rows " + str(m.get("rows")))
    if any(len(l) != cols for l in rows):
        errs.append("line widths differ")
    if compact:
        if rows[15] != "─" * cols:
            errs.append("divider row 15")
        label = "CPU %"
        ls = max(0, (cols - len(label)) // 2)
        if rows[16][ls:ls + len(label)] != label or rows[16].strip() != label:
            errs.append("label CPU %")
        digit_rows = range(18, 23); sep_row = 23; heart_rows = range(24, 27); margin_row = 27
        panel = lambda r: rows[r]
    else:
        panel_w = 20; panel_x = cols - panel_w; divider_x = panel_x - 2
        if divider_x < 0 or any(rows[r][divider_x] != "│" for r in range(1, 14)):
            errs.append("wide divider")
        if rows[2][panel_x:].strip() != "CPU %":
            errs.append("wide header")
        digit_rows = range(4, 9); sep_row = 9; heart_rows = range(10, 13); margin_row = 14
        panel = lambda r: rows[r][panel_x:]
    if panel(sep_row).strip():
        errs.append("separator row not empty")
    if panel(margin_row).strip():
        errs.append("bottom margin not empty")
    for r in digit_rows:
        if any(ch in panel(r) for ch in "▄▀│╭╮╰╯─╷┴·%A-Za-z"):
            errs.append("digit row glyphs %d" % r)
    for r in heart_rows:
        if any(ch in panel(r) for ch in "╭╮╰╯─│╷┴·%A-Za-z0123456789"):
            errs.append("heart row glyphs %d" % r)
    if min(heart_rows) - max(digit_rows) < 2:
        errs.append("no reserved empty row")
    all_digits = "".join(panel(r) for r in digit_rows)
    if m.get("value") is None:
        if "—" not in all_digits:
            errs.append("missing dash")
    elif "█" not in all_digits:
        errs.append("no block digits")
    return errs


SCROLL_SOURCE_METRICS = r"""() => {
  const sc = window.NeuralScene && window.NeuralScene.current;
  const src = sc && sc.vendor ? sc.vendor.scrollSource : null;
  if (!src) return {error: 'no scrollSource'};
  try {
    const w = src.width, h = src.height;
    const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
    const ctx = cv.getContext('2d');
    ctx.drawImage(src, 0, 0);
    const d = ctx.getImageData(0, 0, w, h).data;
    let nonzero = 0, opaque = 0, fullWidthOpaqueRows = 0, maxRun = 0;
    for (let y = 0; y < h; y++) {
      let rowOpaque = 0, run = 0;
      for (let x = 0; x < w; x++) {
        const a = d[(y * w + x) * 4 + 3];
        if (a > 0) { nonzero++; if (a > 200) rowOpaque++; if (a > 40) { run++; if (run > maxRun) maxRun = run; } else run = 0; }
        else run = 0;
      }
      if (rowOpaque > 200) opaque++;
      if (rowOpaque >= Math.floor(w * 0.95)) fullWidthOpaqueRows++;
    }
    return {w, h, nonzeroPct: +(100 * nonzero / (w * h)).toFixed(3),
            opaquePct: +(100 * opaque / (w * h)).toFixed(3),
            fullWidthOpaqueRowsPct: +(100 * fullWidthOpaqueRows / h).toFixed(3),
            maxAlphaRun: maxRun};
  } catch (e) { return {error: String(e)}; }
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(REPO))
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--out", default=str(EV))
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out).resolve()
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "shots").mkdir(parents=True, exist_ok=True)
    (out / "frames").mkdir(parents=True, exist_ok=True)
    port = args.port or free_port()
    base = f"http://127.0.0.1:{port}"
    api = base
    fixture = SCRIPTS / "fixture_server.py"
    srv = subprocess.Popen([sys.executable, str(fixture), "--port", str(port), "--root", str(root)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ck = Checker()
    report = {
        "probe": "R04-06 combined rendered probe (ADMIN-UI-R2-CORRECTIVE-04)",
        "base_commit": __import__("subprocess").run(["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True, text=True).stdout.strip(),
        "product_version": "2.58.374",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "environment": "headless Chromium/SwiftShader over loopback synthetic fixture; real web/ files; not live Telegram",
        "root": str(root),
        "fixture_sha256": __import__("hashlib").sha256(fixture.read_bytes()).hexdigest(),
        "widths": WIDTHS,
        "sections": {}, "checks": ck.checks, "ok": False,
    }
    fatal = None
    try:
        if not wait_port(base + "/web/", 15):
            raise RuntimeError("fixture server did not start")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)

            # ── 1. Width/transition sweep: status/scroll/heartbeat/random/scope ──
            widths_res = []
            for w in WIDTHS:
                h = HEIGHTS.get(w, 900)
                req_ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
                req_ctx.add_init_script(INIT_HOOK)
                page = req_ctx.new_page()
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)))
                page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
                post_json(api + "/__test/reset")
                boot(page, base, "#/status")
                page.wait_for_function("() => !!document.querySelector('.hb-ascii')", timeout=15000)
                page.wait_for_timeout(500)
                hb = page.evaluate(HB_METRICS)
                hb_errs = hb_layout_errors(hb) if hb and not hb.get("error") else ["missing"]
                # wait map ready (independent from summary)
                try:
                    page.wait_for_function("""() => { const s=document.querySelector('[data-cog-map]');
                      return !!(s && s.getAttribute('data-cog-state')==='ready'); }""", timeout=12000)
                except Exception:
                    pass
                map_m = page.evaluate("""() => {
                  const s=document.querySelector('[data-cog-map]');
                  const c=s?s.querySelector('.cognition-graph'):null;
                  const r=c?c.getBoundingClientRect():null;
                  const toasts=[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length;
                  const vm=window.__adminbotVm||{};
                  return {state:s?s.getAttribute('data-cog-state'):null,
                    canvasH:r?Math.round(r.height):0, canvasW:r?Math.round(r.width):0,
                    toasts:toasts, nodes:vm._cogView&&vm._cogView.nodes?vm._cogView.nodes.length:null,
                    edges:vm._cogView&&vm._cogView.edges?vm._cogView.edges.length:null,
                    mapDetail:vm.cogMapDetail||null,
                    coreMarkers:document.querySelectorAll('[data-cog-core-map]').length,
                    loadMore:!!document.querySelector('[data-cog-load-more]'),
                    mapCalls:(window.__p6.api||[]).filter(x=>x.path==='/api/memory/cognitive-map').map(x=>({query:x.query||''})),
                    summaryState:(document.querySelector('.nc-home-summary')||{}).getAttribute
                      ? document.querySelector('.nc-home-summary').getAttribute('data-summary-state'):null};
                }""")
                # open scope panel
                scope = page.evaluate("""() => {
                  const t=document.querySelector('.scope-trigger'); if (!t) return {error:'no trigger'};
                  t.click(); return {clicked:true};
                }""")
                page.wait_for_timeout(260)
                scope_m = page.evaluate("""() => {
                  const panel=document.querySelector('#scope-panel');
                  const eff=document.querySelector('.nc-scope-select-effect');
                  const root=eff?eff.querySelector('.cui-ps'):null;
                  const popup=eff?eff.querySelector('.cui-ps-popup'):null;
                  const pb=panel?panel.getBoundingClientRect():null;
                  const eb=popup?popup.getBoundingClientRect():null;
                  const rows=[];
                  if(panel && eff) {
                    const dec=[...eff.querySelectorAll('.cui-ps-option')].filter(e=>e.getBoundingClientRect().width>0);
                    const real=[...panel.querySelectorAll('.scope-option')];
                    const n=Math.min(dec.length, real.length);
                    for(let i=0;i<n;i++){
                      const a=real[i].getBoundingClientRect(), b=dec[i].getBoundingClientRect();
                      rows.push({i, dx:+Math.abs(a.left-b.left).toFixed(2), dy:+Math.abs(a.top-b.top).toFixed(2),
                                 dw:+Math.abs(a.width-b.width).toFixed(2), dh:+Math.abs(a.height-b.height).toFixed(2)});
                    }
                  }
                  return {
                    panel: pb?[pb.left,pb.top,pb.width,pb.height].map(v=>+v.toFixed(2)):null,
                    effect: eb?[eb.left,eb.top,eb.width,eb.height].map(v=>+v.toFixed(2)):null,
                    panelEffectDiff: (pb&&eb)?+Math.max(Math.abs(pb.left-eb.left),Math.abs(pb.top-eb.top),Math.abs(pb.width-eb.width),Math.abs(pb.height-eb.height)).toFixed(2):null,
                    rowsMaxDiff: rows.length?+Math.max(...rows.map(r=>Math.max(r.dx,r.dy,r.dw,r.dh))).toFixed(2):null,
                    rowsMeasured: rows.length,
                    rootParent: eff&&eff.parentElement?eff.parentElement.tagName:null,
                    rootCount: document.querySelectorAll('.nc-scope-select-effect').length,
                    panelRole: panel?panel.getAttribute('role'):null,
                    visibleListboxes: [...document.querySelectorAll('[role="listbox"]')].filter(e=>{const r=e.getBoundingClientRect(); const cs=getComputedStyle(e); return r.width>1 && r.height>1 && cs.display!=='none' && cs.visibility!=='hidden';}).length,
                    allListboxes: document.querySelectorAll('[role="listbox"]').length,
                    decorativeRoles: eff?eff.querySelectorAll('[role]').length:0,
                    effectInputs: eff?eff.querySelectorAll('input,textarea').length:0,
                    effectInert: eff?eff.querySelector('.cui-ps')?.hasAttribute('inert')||false:false,
                    visibility: eff?getComputedStyle(eff).visibility:null,
                    canvasVisible: !!(eff && eff.querySelector('canvas')),
                  };
                }""")
                scope_ok = (scope_m.get("rootCount") == 1 and scope_m.get("rootParent") == "BODY"
                            and scope_m.get("panelEffectDiff") is not None and scope_m.get("panelEffectDiff") <= 2
                            and scope_m.get("rowsMaxDiff") is not None and scope_m.get("rowsMaxDiff") <= 2
                            and scope_m.get("panelRole") == "listbox" and scope_m.get("visibleListboxes") == 1
                            and scope_m.get("decorativeRoles") == 0 and scope_m.get("effectInputs") == 0)
                # close scope cleanly (focus search + Escape)
                page.evaluate("() => { const i=document.querySelector('#scope-panel input'); if (i) { i.focus(); i.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true})); } }")
                try:
                    page.wait_for_function("() => !document.querySelector('.nc-scope-select-effect') && !document.querySelector('#scope-panel')", timeout=3000)
                except Exception:
                    pass
                page.wait_for_timeout(120)
                scope_after = page.evaluate("() => ({roots:document.querySelectorAll('.nc-scope-select-effect').length, panel:!!document.querySelector('#scope-panel')})")
                # random settings route
                page.evaluate("() => { location.hash = '#/modules/random/settings'; }")
                page.wait_for_function("() => !!document.querySelector('[data-random-summary]')", timeout=12000)
                page.wait_for_timeout(600)
                rand_m = page.evaluate("""() => {
                  const q=s=>document.querySelector(s); const qa=s=>[...document.querySelectorAll(s)];
                  const root=q('[data-random-summary]'); const main=q('main.scroll-area');
                  const rows=qa('[data-random-provider-summary]').map(e=>({id:e.getAttribute('data-random-provider-summary'),
                    clipped:e.scrollWidth>e.clientWidth+1, w:Math.round(e.getBoundingClientRect().width)}));
                  const lfdr=q('[data-random-check-lfdr]');
                  return {
                    ready: root?root.getAttribute('data-random-status-kind'):null,
                    summaryLines: qa('[data-random-summary-line]').length,
                    providerRows: rows, providerRowsClipped: rows.filter(r=>r.clipped).map(r=>r.id),
                    lfdrEnabled: lfdr?(!lfdr.disabled && lfdr.getBoundingClientRect().width>0):false,
                    lfdrText: lfdr?(lfdr.innerText||'').trim():'',
                    warning: (q('[data-random-fallback-empty-warning]')||{}).innerText||'',
                    preview: (q('[data-random-chain-preview]')||{}).innerText||'',
                    cards: qa('[data-random-provider]').map(e=>e.getAttribute('data-random-provider')),
                    docOverflow: document.documentElement.scrollWidth > window.innerWidth+1,
                    mainOverflow: main?main.scrollWidth>main.clientWidth+1:null,
                    secretInputsWithValue: qa('input[type="password"]').filter(i=>i.value).length,
                  };
                }""")
                errs_final = [e for e in errs if not any(x in e for x in ('favicon', 'Failed to load resource: the server responded with a status of 404'))]
                res = {"width": w, "height": h, "heartbeat": hb, "heartbeatErrors": hb_errs,
                       "map": map_m, "scope": scope_m, "scope_after": scope_after,
                       "random": rand_m, "errors": errs_final[:5]}
                widths_res.append(res)
                ck.check(f"{w}: no horizontal overflow status", not hb.get("docOverflow") and not hb.get("mainOverflow"), {"doc": hb.get("docOverflow"), "main": hb.get("mainOverflow")})
                hb_metrics_ok = (hb.get("glyphSpread") is not None and hb.get("glyphSpread") <= 0.05 and
                                 hb.get("vmCell") is not None and hb.get("measuredCell") is not None and
                                 abs(hb["vmCell"] - hb["measuredCell"]) < 0.01 and
                                 hb.get("computedTextRendering") == "geometricprecision" and
                                 hb.get("vmEqual") is True)
                ck.check(f"{w}: heartbeat fits and geometry valid", hb.get("fits") and not hb_errs and hb_metrics_ok and hb.get("badgeCount") == 1 and not hb.get("healthVisible"),
                         {"fits": hb.get("fits"), "rows": hb.get("rows"), "cols": hb.get("cols"), "errs": hb_errs, "spread": hb.get("glyphSpread"), "vmCell": hb.get("vmCell"), "measuredCell": hb.get("measuredCell"), "textRendering": hb.get("computedTextRendering"), "badge": hb.get("badgeCount")})
                ck.check(f"{w}: heartbeat value/pulse consistent", hb.get("value") == hb.get("statusCpu") and hb.get("state") == "healthy",
                         {"value": hb.get("value"), "cpu": hb.get("statusCpu"), "state": hb.get("state")})
                ck.check(f"{w}: map core ready with canvas/subset marker/load-more", map_m.get("state") == "ready" and map_m.get("canvasH", 0) > 0 and map_m.get("nodes", 0) >= 10 and map_m.get("mapDetail") == "core" and map_m.get("coreMarkers", 0) >= 1 and map_m.get("loadMore") is True and not map_m.get("toasts") and any("detail=core" in c.get("query","") for c in (map_m.get("mapCalls") or [])), map_m)
                ck.check(f"{w}: scope effect anchored to panel/rows", scope_ok, scope_m)
                ck.check(f"{w}: scope closes cleanly", scope_after.get("roots") == 0 and not scope_after.get("panel"), scope_after)
                ck.check(f"{w}: random ready cards no overflow", rand_m.get("ready") == "ready" and rand_m.get("summaryLines") == 3 and not rand_m.get("providerRowsClipped") and rand_m.get("lfdrEnabled") and set(rand_m.get("cards") or []) >= {"ibm_quantum", "anu", "lfdr"} and not rand_m.get("docOverflow") and not rand_m.get("mainOverflow"), rand_m)
                ck.check(f"{w}: no page errors", not errs_final, errs_final[:3])
                if w in (390, 1440):
                    page.screenshot(path=str(out / "shots" / f"combined_random_{w}.jpg"), type="jpeg", quality=80)
                req_ctx.close()

            report["sections"]["widths"] = widths_res
            ck.check("widths sweep includes transitions 640/1024/1432", all(w in WIDTHS for w in (640, 1024, 1432)))

            # ── 1b. Heartbeat transition pairs around 640/1024/1432 ──
            trans_res = []
            post_json(api + "/__test/reset")
            tctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            tctx.add_init_script(INIT_HOOK)
            tpage = tctx.new_page(); terrs = []
            tpage.on("pageerror", lambda e: terrs.append(str(e)))
            tpage.on("console", lambda m: terrs.append(m.text[:200]) if m.type == "error" else None)
            boot(tpage, base, "#/status")
            tpage.wait_for_function("() => !!document.querySelector('.hb-ascii')", timeout=15000)
            tpage.wait_for_timeout(700)
            tpage.evaluate("() => { window.__hbEl = document.querySelector('.hb-ascii'); }")
            for tw, exp_cols in TRANSITION_COLS.items():
                tpage.set_viewport_size({"width": tw, "height": 900})
                tpage.wait_for_timeout(450)
                tm = tpage.evaluate(HB_METRICS)
                same_el = tpage.evaluate("() => document.querySelector('.hb-ascii') === window.__hbEl")
                compact = tm.get("cols", 0) < 72
                t_ok = (tm.get("fits") and not tm.get("docOverflow") and not tm.get("mainOverflow") and
                        tm.get("cols") == exp_cols and ((tm.get("rows") == 28) == compact) and same_el and
                        tm.get("glyphSpread") is not None and tm.get("glyphSpread") <= 0.05 and
                        tm.get("vmCell") is not None and tm.get("measuredCell") is not None and
                        abs(tm["vmCell"] - tm["measuredCell"]) < 0.01 and
                        tm.get("computedTextRendering") == "geometricprecision" and tm.get("vmEqual") is True)
                trans_res.append({"width": tw, "expectedCols": exp_cols, "sameElement": same_el,
                                  "heartbeat": {k: tm.get(k) for k in ("rows", "cols", "fits", "glyphSpread",
                                                                         "vmCell", "measuredCell", "vmEqual",
                                                                         "computedTextRendering", "computedFontVariantEmoji",
                                                                         "docOverflow", "mainOverflow")}})
                ck.check(f"transition {tw}: cols={exp_cols} compact/fits/same-element/text-rendering", t_ok, trans_res[-1])
            ck.check("transition pairs: no page errors", not terrs, terrs[:3])
            tctx.close()
            report["sections"]["transitions"] = trans_res

            # ── 2. R04-01 Particle Scroll content shape + settle ──
            scroll_res = {}
            for w, h, mobile in [(1440, 900, False), (390, 844, True), (320, 640, True)]:
                post_json(api + "/__test/reset")
                ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, has_touch=mobile)
                ctx.add_init_script(INIT_HOOK)
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)))
                page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
                boot(page, base, "#/status")
                page.wait_for_function("() => !!document.querySelector('.hb-ascii')", timeout=15000)
                try:
                    page.wait_for_function("() => { const s=document.querySelector('[data-cog-map]'); return !!(s && s.getAttribute('data-cog-state')==='ready'); }", timeout=15000)
                except Exception:
                    pass
                page.wait_for_timeout(400)
                page.wait_for_function("""() => { const sc=window.NeuralScene && NeuralScene.current;
                  if(!sc||!sc._scrollCache) return false; let n=0;
                  sc._scrollCache.forEach(s=>{ if(s.__ncContentShape==='snapshot') n++; }); return n >= 2; }""", timeout=30000)
                page.evaluate("() => { const m=document.querySelector('main.scroll-area'); if(m) m.scrollTop=2; }")
                page.wait_for_timeout(120)
                # Freeze settle only for the active-frame diagnostic capture, like prior R04-01 probe.
                page.evaluate("""() => { const sc=window.NeuralScene.current; if(!sc) return;
                  if(!window.__prevSettle) window.__prevSettle=sc._settleScrollNow;
                  if(sc._scrollSettleTimer){clearTimeout(sc._scrollSettleTimer);sc._scrollSettleTimer=0;}
                  if(sc._scrollHideTimer){clearTimeout(sc._scrollHideTimer);sc._scrollHideTimer=0;}
                  sc._scrollSettling=false; if(sc._showScrollOverlay) sc._showScrollOverlay(); }""")
                page.wait_for_timeout(260)
                active = page.evaluate("""() => { const sc=window.NeuralScene.current;
                  const out=document.querySelector('.nc-scroll-overlay'); const main=document.querySelector('main.scroll-area');
                  return {scrollTop:+main.scrollTop.toFixed(2),
                    overlayVisible: out?out.style.visibility:null,
                    overlayClip: out?out.style.clipPath:null,
                    overlayRect: out?(()=>{const r=out.getBoundingClientRect();return [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]})():null,
                    masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
                    maskedInputs: document.querySelectorAll('[data-nc-scroll-mask] input,[data-nc-scroll-mask] textarea,[data-nc-scroll-mask] select').length,
                    cacheShapes: Array.from(sc._scrollCache.values()).reduce((m,s)=>{const k=s.__ncContentShape||'legacy';m[k]=(m[k]||0)+1;return m;},{}),
                    cacheCount: sc._scrollCache.size,
                  }; }""")
                src_m = page.evaluate(SCROLL_SOURCE_METRICS)
                page.screenshot(path=str(out / "shots" / f"combined_scroll_active_{w}.jpg"), type="jpeg", quality=80)
                page.evaluate("() => { const sc=window.NeuralScene.current; if(sc && window.__prevSettle){ sc._settleScrollNow=window.__prevSettle; window.__prevSettle=null; } }")
                # real wheel scroll down/up and capture frames
                page.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=180; }")
                page.wait_for_timeout(220)
                frames = []
                for i in range(3):
                    page.mouse.move(200 if mobile else 700, 420)
                    page.mouse.wheel(0, 90)
                    page.wait_for_timeout(140)
                    frames.append(page.evaluate("""() => { const out=document.querySelector('.nc-scroll-overlay'); const m=document.querySelector('main.scroll-area');
                      return {top:Math.round(m.scrollTop), overlayVisible:out?out.style.visibility:null,
                              masks:document.querySelectorAll('[data-nc-scroll-mask]').length}; }"""))
                    if i == 1:
                        page.screenshot(path=str(out / "frames" / f"combined_scroll_{w}_frame.jpg"), type="jpeg", quality=80)
                try:
                    page.wait_for_function("""() => { const out=document.querySelector('.nc-scroll-overlay');
                      const vis=out?out.style.visibility:null;
                      return (vis==='hidden'||vis===''||vis==null) &&
                        document.querySelectorAll('[data-nc-scroll-mask]').length===0; }""",
                      timeout=5000)
                except Exception:
                    pass
                page.wait_for_timeout(100)
                settled = page.evaluate("""() => { const out=document.querySelector('.nc-scroll-overlay');
                  return {top:Math.round(document.querySelector('main.scroll-area').scrollTop),
                    overlayVisible: out?out.style.visibility:null,
                    masks: document.querySelectorAll('[data-nc-scroll-mask]').length,
                    maskedInputs: document.querySelectorAll('[data-nc-scroll-mask] input,[data-nc-scroll-mask] textarea,[data-nc-scroll-mask] select').length}; }""")
                page.screenshot(path=str(out / "shots" / f"combined_scroll_settled_{w}.jpg"), type="jpeg", quality=80)
                scroll_res[str(w)] = {"active": active, "source": src_m, "frames": frames, "settled": settled, "errors": errs[:5]}
                snap_cnt = active["cacheShapes"].get("snapshot", 0)
                ck.check(f"scroll {w}: content-shaped snapshots cached", snap_cnt >= 1 and active["cacheShapes"].get("legacy", 0) == 0, active["cacheShapes"])
                ck.check(f"scroll {w}: overlay has no rectangular clipPath and content-only source", active["overlayClip"] in ("none", "") and isinstance(src_m, dict) and not src_m.get("error") and src_m.get("nonzeroPct", 100) < 25 and src_m.get("fullWidthOpaqueRowsPct", 100) < 5, {"clip": active["overlayClip"], "source": src_m})
                ck.check(f"scroll {w}: masks applied only while active; native inputs stay unmasked", active["masks"] >= 1 and active["maskedInputs"] == 0, active)
                ck.check(f"scroll {w}: settle clears overlay/masks", settled["overlayVisible"] in ("hidden", "", None) and settled["masks"] == 0, settled)
                ck.check(f"scroll {w}: no page errors", not errs, errs[:3])
                ctx.close()
            report["sections"]["scroll"] = scroll_res

            # ── 2b. Shop storefront content-shaped scroll + quality (N1 fix) ──
            shop_res = {}
            for sw, sh, smobile in [(320, 640, True), (390, 844, True), (1440, 700, False)]:
                post_json(api + "/__test/reset")
                sctx = browser.new_context(viewport={"width": sw, "height": sh}, device_scale_factor=1,
                                           has_touch=smobile, is_mobile=smobile)
                sctx.add_init_script(INIT_HOOK)
                spage = sctx.new_page(); serrs = []
                spage.on("pageerror", lambda e: serrs.append(str(e)))
                spage.on("console", lambda m: serrs.append(m.text[:200]) if m.type == "error" else None)
                spage.goto(base + "/web/?fixture_role=global#/shop", wait_until="domcontentloaded")
                spage.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
                spage.wait_for_function("() => document.querySelectorAll('.shop-card').length >= 4", timeout=15000)
                spage.evaluate("window.__measureShop = " + SHOP_MEASURE)
                try:
                    spage.wait_for_function("""() => { const sc=window.NeuralScene && NeuralScene.current;
                      if (!sc || !sc._scrollCache) return false;
                      const total=document.querySelectorAll('.shop-card').length; let cards=0, hb=0;
                      sc._scrollCache.forEach((s,el)=>{ if(s.__ncContentShape!=='snapshot') return;
                        if(el.matches && el.matches('.shop-card')) cards++;
                        if(el.matches && el.matches('.shop-head, .shop-balance')) hb++; });
                      return cards >= total && hb >= 1; }""", timeout=10000)
                except Exception:
                    pass
                spage.wait_for_timeout(200)
                sinit = spage.evaluate(SHOP_MEASURE)
                sie = shop_check_metrics(sinit, initial=True)
                ck.check(f"shop {sw}: warm cache captures cards/head/balance content", not sie, {"errors": sie, "cache": sinit.get("cacheShapes"), "cardsCached": sinit.get("cardsCached"), "headBalanceCached": sinit.get("headBalanceCached"), "titleAlpha": sinit.get("titleAlpha"), "priceAlpha": sinit.get("priceAlpha"), "headButtonAlpha": sinit.get("headButtonAlpha")})
                spage.evaluate(SHOP_HOLD, {"centerCard": True})
                spage.wait_for_timeout(250)
                sactive = spage.evaluate(SHOP_HOLD, {})
                sae = shop_check_metrics(sactive, active=True)
                if not (sactive.get("maskedCardFound") and sactive.get("maskedCardFill") == "rgba(0, 0, 0, 0)"):
                    sae.append("masked card missing/opaque")
                if sactive.get("maskedCardPointer") == "none" or not sactive.get("maskedCardVisible"):
                    sae.append("masked card not native interactive")
                if sactive.get("headBtnFill") and sactive.get("headBtnColor") and \
                   sactive["headBtnFill"].replace(" ", "") != sactive["headBtnColor"].replace(" ", "") and \
                   sactive.get("headBtnMasked") is False:
                    sae.append("nested header/balance button masked")
                if sactive.get("headButtonAlpha") is not None and sactive["headButtonAlpha"]["nonzero"] != 0:
                    sae.append("nested button raster double")
                ck.check(f"shop {sw}: active content-shaped masks/source; nested buttons native", not sae,
                         {"errors": sae, "active": {k: sactive.get(k) for k in ("overlayVisible", "overlayClip", "masks", "maskedClasses", "nonzeroPct", "opaquePct", "fullWidthOpaqueRowsPct", "maxAlphaRunPx", "maskedCardFill", "headBtnFill", "headBtnColor", "headButtonAlpha")}})
                spage.screenshot(path=str(out / "shots" / f"combined_shop_{sw}_active.jpg"), type="jpeg", quality=80)
                spage.evaluate("""() => { const sc=window.NeuralScene.current;
                  if (window.__prevSettle) sc._settleScrollNow = window.__prevSettle;
                  if (sc._settleScrollNow) sc._settleScrollNow(); }""")
                spage.wait_for_timeout(600)
                ssettled = spage.evaluate(SHOP_MEASURE)
                ck.check(f"shop {sw}: settle hides overlay/clears masks",
                         ssettled.get("overlayVisible") in ("hidden", "", None) and ssettled.get("masks") == 0,
                         {"overlay": ssettled.get("overlayVisible"), "masks": ssettled.get("masks")})
                scold = spage.evaluate("""() => { const sc=window.NeuralScene.current; const m=document.querySelector('main.scroll-area');
                  if (sc._invalidateScrollCache) sc._invalidateScrollCache();
                  if (sc._buildScrollBlocks) sc._buildScrollBlocks();
                  m.scrollTop += 50;
                  if (sc._updateScrollSource) sc._updateScrollSource(true);
                  return window.__measureShop(); }""")
                sce = shop_check_metrics(scold, cold=True)
                ck.check(f"shop {sw}: cold cache live readable, no stale layer", not sce,
                         {"errors": sce, "cold": {k: scold.get(k) for k in ("masks", "overlayVisible", "cacheShapes", "nonzeroPct", "cardFill")}})
                spage.evaluate("""() => { const sc=window.NeuralScene.current;
                  if (window.__prevSettle) sc._settleScrollNow = window.__prevSettle;
                  if (sc._settleScrollNow) sc._settleScrollNow(); }""")
                try:
                    spage.wait_for_function("""() => { const sc=window.NeuralScene && NeuralScene.current;
                      if (!sc || !sc._scrollCache) return false;
                      const total=document.querySelectorAll('.shop-card').length; let cards=0, hb=0;
                      sc._scrollCache.forEach((s,el)=>{ if(!s||s.__ncContentShape!=='snapshot'||!el||!el.isConnected) return;
                        if(el.matches && el.matches('.shop-card')) cards++;
                        if(el.matches && el.matches('.shop-head, .shop-balance')) hb++; });
                      return cards >= total && hb >= 1; }""", timeout=12000)
                except Exception:
                    pass
                spage.wait_for_timeout(200)
                spage.evaluate(SHOP_HOLD, {"centerCard": True})
                spage.wait_for_timeout(200)
                srec = spage.evaluate(SHOP_HOLD, {})
                sre = shop_check_metrics(srec, active=True)
                ck.check(f"shop {sw}: cold+settle prewarm recovers content layer", not sre,
                         {"errors": sre, "recovered": {k: srec.get(k) for k in ("overlayVisible", "masks", "nonzeroPct", "fullWidthOpaqueRowsPct", "cacheShapes")}})
                spage.evaluate("() => { const sc=window.NeuralScene.current; window.__origAutoTune = sc._autoTune; sc._autoTune = function(){}; }")
                sq = []
                for lvl in (0, 1, 2, 0):
                    stq = spage.evaluate(SHOP_HOLD, {"level": lvl})
                    qe = shop_check_metrics(stq, active=True)
                    ck.check(f"shop {sw}: quality level {lvl} keeps visible content shape", not qe,
                             {"errors": qe, "level": lvl, "nonzeroPct": stq.get("nonzeroPct"), "fullWidthOpaqueRowsPct": stq.get("fullWidthOpaqueRowsPct"), "masks": stq.get("masks"), "overlay": stq.get("overlayVisible"), "w": stq.get("w"), "h": stq.get("h")})
                    sq.append({k: stq.get(k) for k in ("w", "h", "nonzeroPct", "opaquePct", "fullWidthOpaqueRowsPct", "maxAlphaRunPx", "masks", "overlayVisible", "overlayClip")})
                spage.evaluate("() => { const sc=window.NeuralScene.current; if (window.__origAutoTune) { sc._autoTune = window.__origAutoTune; window.__origAutoTune = null; } }")
                ck.check(f"shop {sw}: no page errors", not serrs, serrs[:3])
                shop_res[str(sw)] = {"initial": sinit, "active": sactive, "settled": ssettled,
                                      "cold": scold, "recovered": srec, "quality": sq,
                                      "errors": serrs[:4]}
                sctx.close()
            report["sections"]["shop"] = shop_res

            # ── 3. R04-04 QRNG interactions + R04-05 map/summary states + cancel ──
            inter = {}
            # LfDR check success + card coherence
            post_json(api + "/__test/reset")
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            boot(page, base, "#/modules/random/settings")
            page.wait_for_function("() => { const e=document.querySelector('[data-random-summary]'); return !!e && e.getAttribute('data-random-status-kind')==='ready'; }", timeout=12000)
            page.locator("[data-random-provider-details] > summary").first.click()
            page.locator("[data-random-check-lfdr]").first.click()
            page.wait_for_function("() => { const e=document.querySelector('[data-random-check-lfdr-result]'); return !!(e && (e.innerText||'').indexOf('Подключение работает') >= 0); }", timeout=8000)
            page.wait_for_function("() => { const r=document.querySelector('[data-random-provider-summary=\"lfdr\"]'); if(!r) return false; const t=r.innerText||''; return t.indexOf('доступ проверен') >= 0 && t.indexOf('не проверено') < 0; }", timeout=8000)
            lfdr_res = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              return {badge:norm(q('[data-random-provider="lfdr"] [data-random-provider-badge]')?.innerText),
                state:norm(q('[data-random-provider="lfdr"] [data-random-provider-state]')?.innerText),
                result:norm(q('[data-random-check-lfdr-result]')?.innerText),
                summaryRow:norm(q('[data-random-provider-summary="lfdr"]')?.innerText),
                card:norm(q('[data-random-provider="lfdr"]')?.innerText)};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_random_lfdr_1440.jpg"), type="jpeg", quality=80)
            inter["lfdr_success"] = lfdr_res
            ck.check("qnr: LfDR check works and stays coherent", "доступ проверен" in lfdr_res["badge"] and "не проверено" not in lfdr_res["badge"] and "доступ проверен" in lfdr_res["summaryRow"] and "Подключение работает" in lfdr_res["result"] and not ("не проверено" in lfdr_res["card"] and "доступ проверен" in lfdr_res["card"]), lfdr_res)
            # explicit local mode immediate update
            post_json(api + "/__test/reset")
            page.goto(base + "?fixture_role=global#/modules/random/settings", wait_until="domcontentloaded")
            page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=25000)
            page.wait_for_function("() => { const e=document.querySelector('[data-random-summary]'); return !!e && e.getAttribute('data-random-status-kind')==='ready'; }", timeout=12000)
            page.locator("[data-random-advanced] > summary").first.click()
            page.locator("[data-random-prng-mode]").select_option("pseudorandom")
            page.wait_for_function("() => { const l=document.querySelector('[data-random-summary-line=\"1\"]'); return !!(l && (l.innerText||'').indexOf('Выбран локальный режим') >= 0); }", timeout=8000)
            page.wait_for_timeout(250)
            local_res = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              return {line1:norm(q('[data-random-summary-line="1"]')?.innerText),
                line3:norm(q('[data-random-summary-line="3"]')?.innerText),
                now:norm(q('[data-random-summary-effective]')?.innerText),
                chain:norm(q('[data-random-chain-actual]')?.innerText),
                badge:norm(q('[data-random-summary-state]')?.innerText)};
            }""")
            inter["explicit_local"] = local_res
            ck.check("qnr: explicit local mode updates immediately without IBM alarm", local_res["line1"].startswith("Выбран локальный режим.") and local_res["chain"].endswith("локальный (режим выбран)") and "IBM Quantum" not in local_res["now"], local_res)
            inter["errors"] = errs[:5]
            ck.check("qnr: no page errors in random interactions", not errs, errs[:3])
            ctx.close()

            # map success: core prefix -> Show More full adds only (R04-05 live-fix)
            post_json(api + "/__test/reset")
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            boot(page, base, "#/status")
            page.wait_for_function("() => { const s=document.querySelector('[data-cog-map]'); return !!(s && s.getAttribute('data-cog-state')==='ready'); }", timeout=15000)
            page.wait_for_timeout(400)
            ok_core = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
              const canvas=s?.querySelector('.cognition-graph'); const r=canvas?canvas.getBoundingClientRect():null;
              const g=vm.cognitionGraphData||{};
              return {state:s?s.getAttribute('data-cog-state'):null,
                detail:vm.cogMapDetail||null, coreActive:!!vm.cogMapCoreActive, fullAvail:!!vm.cogMapFullAvailable,
                nodes:(g.nodes||[]).map(n=>n.id), edges:(g.edges||[]).map(e=>e.id),
                viewNodes:vm._cogView?.nodes?.length, viewEdges:vm._cogView?.edges?.length,
                coreMarkers:document.querySelectorAll('[data-cog-core-map]').length,
                loadMore:!!document.querySelector('[data-cog-load-more]'),
                shown:(g.shownOf&&g.shownOf.totals)||null,
                canvasW:r?Math.round(r.width):0, canvasH:r?Math.round(r.height):0,
                summaryState:(document.querySelector('.nc-home-summary')||{}).getAttribute?.('data-summary-state'),
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length,
                mapCalls:(window.__p6.api||[]).filter(x=>x.path==='/api/memory/cognitive-map').map(x=>({query:x.query||'',status:x.status,aborted:x.aborted}))};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_map_core_1440.jpg"), type="jpeg", quality=80)
            inter["map_core"] = ok_core
            ck.check("cogmap: initial detail=core ready with marker/load-more/subset counts/no toast",
                     ok_core["state"] == "ready" and ok_core["detail"] == "core" and ok_core["coreActive"] and ok_core["fullAvail"] and
                     len(ok_core["nodes"]) > 0 and len(ok_core["edges"]) > 0 and ok_core["coreMarkers"] >= 1 and ok_core["loadMore"] and
                     ok_core["canvasH"] > 0 and ok_core["toasts"] == 0 and ok_core["summaryState"] == "success" and
                     len(ok_core["mapCalls"]) == 1 and "detail=core" in ok_core["mapCalls"][0]["query"], ok_core)
            # click Show More -> one detail=full request, adds only
            page.locator("[data-cog-load-more]").first.click()
            page.wait_for_function("""() => { const vm=window.__adminbotVm||{}; const s=document.querySelector('[data-cog-map]');
              return !!(s && s.getAttribute('data-cog-state')==='ready' && vm.cogMapDetail==='full' && !vm.cognitionGraphLoading); }""", timeout=20000)
            page.wait_for_timeout(400)
            ok_map = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
              const kpis=[...document.querySelectorAll('.nc-kpi')].length;
              const canvas=s?.querySelector('.cognition-graph'); const r=canvas?canvas.getBoundingClientRect():null;
              const g=vm.cognitionGraphData||{};
              return {state:s?s.getAttribute('data-cog-state'):null, detail:vm.cogMapDetail||null,
                nodes:(g.nodes||[]).map(n=>n.id), edges:(g.edges||[]).map(e=>e.id),
                viewNodes:vm._cogView?.nodes?.length, viewEdges:vm._cogView?.edges?.length,
                coreMarkers:document.querySelectorAll('[data-cog-core-map]').length,
                loadMore:!!document.querySelector('[data-cog-load-more]'),
                shown:(g.shownOf&&g.shownOf.totals)||null,
                canvasW:r?Math.round(r.width):0, canvasH:r?Math.round(r.height):0, kpis,
                summaryState:(document.querySelector('.nc-home-summary')||{}).getAttribute?.('data-summary-state'),
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length,
                mapCalls:(window.__p6.api||[]).filter(x=>x.path==='/api/memory/cognitive-map').map(x=>({query:x.query||'',status:x.status,aborted:x.aborted}))};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_map_success_1440.jpg"), type="jpeg", quality=80)
            inter["map_success"] = ok_map
            core_nodes = set(ok_core["nodes"]); core_edges = set(ok_core["edges"])
            full_nodes = set(ok_map["nodes"]); full_edges = set(ok_map["edges"])
            ck.check("cogmap: Show More loads detail=full adding only (core strict subset)",
                     ok_map["state"] == "ready" and ok_map["detail"] == "full" and ok_map["coreMarkers"] == 0 and not ok_map["loadMore"] and
                     len(full_nodes) > len(core_nodes) and len(full_edges) > len(core_edges) and
                     core_nodes <= full_nodes and core_edges <= full_edges and
                     ok_map["canvasH"] > 0 and ok_map["toasts"] == 0 and ok_map["summaryState"] == "success" and
                     len(ok_map["mapCalls"]) == 2 and "detail=full" in ok_map["mapCalls"][1]["query"],
                     {"core": {"nodes": len(core_nodes), "edges": len(core_edges), "detail": ok_core["detail"]},
                      "full": {"nodes": len(full_nodes), "edges": len(full_edges), "detail": ok_map["detail"]},
                      "missing_nodes": len(core_nodes - full_nodes), "missing_edges": len(core_edges - full_edges),
                      "mapCalls": ok_map["mapCalls"], "markers": ok_map["coreMarkers"], "loadMore": ok_map["loadMore"]})
            # legacy filter works without renderer_failed
            filter_ok = page.evaluate("""() => {
              const selects=[...document.querySelectorAll('[data-cog-legacy-search] select')];
              if (!selects.length) return {found:false};
              return {found:true, count:selects.length, old:window.__adminbotVm?._cogView?.nodes?.length||0};
            }""")
            if filter_ok.get("found"):
                page.locator("[data-cog-legacy-search] select").first.select_option(index=1)
                page.wait_for_timeout(800)
            filter_after = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
              return {state:s?s.getAttribute('data-cog-state'):null, nodes:vm._cogView?.nodes?.length,
                      rendererFailed:!!(vm._cogView&&vm._cogView.rendererFailed)}; }""")
            inter["filter"] = {"before": filter_ok, "after": filter_after}
            ck.check("cogmap: legacy filter updates view without renderer failure", filter_after.get("state") == "ready" and not filter_after.get("rendererFailed"), filter_after)
            # fullscreen open/close
            fs_ok = page.evaluate("""() => { const b=[...document.querySelectorAll('[data-cog-map] button')].find(x=>/Полный экран/i.test(x.innerText||''));
              if(!b) return {found:false}; b.click(); return {found:true}; }""")
            page.wait_for_timeout(500)
            fs_open = page.evaluate("() => ({full:!!document.querySelector('.status-graph-full'), canvas:!!document.querySelector('.status-graph-full canvas')})")
            if page.locator("[data-cog-close]").count():
                page.locator("[data-cog-close]").first.click()
            else:
                page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            fs_close = page.evaluate("() => ({full:!!document.querySelector('.status-graph-full')})")
            inter["fullscreen"] = {"before": fs_ok, "open": fs_open, "close": fs_close}
            ck.check("cogmap: fullscreen opens and closes", fs_ok.get("found") and fs_open.get("full") and fs_open.get("canvas") and not fs_close.get("full"), inter["fullscreen"])
            inter["map_errors"] = errs[:5]
            ck.check("cogmap: no page errors in success interactions", not errs, errs[:3])
            ctx.close()

            # map error 503 local + retry
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"cog_http": 503})
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            boot(page, base, "#/status")
            page.wait_for_function("() => { const s=document.querySelector('[data-cog-map]'); return !!(s && ['error','timeout','unavailable'].includes(s.getAttribute('data-cog-state'))); }", timeout=15000)
            page.wait_for_timeout(400)
            err_state = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]');
              const c=s?s.querySelector('.cognition-graph'):null; const r=c?c.getBoundingClientRect():null;
              const eb=s?s.querySelector('[data-cog-load-error]'):null;
              return {state:s?s.getAttribute('data-cog-state'):null,
                canvasH:r?Math.round(r.height):0,
                errorText:(eb?eb.innerText:'').trim().replace(/\\s+/g,' '),
                retry:!!(s&&s.querySelector('[data-cog-load-retry],[data-cog-retry]')),
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).map(x=>(x.textContent||'').trim()),
                summaryState:(document.querySelector('.nc-home-summary')||{}).getAttribute?.('data-summary-state'),
                overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
                mapCalls:(window.__p6.api||[]).filter(x=>x.path==='/api/memory/cognitive-map').length,
              };
            }""")
            page.screenshot(path=str(out / "shots" / "combined_map_error_390.jpg"), type="jpeg", quality=80)
            post_json(api + "/__test/fault", {"cog_http": 0})
            retry_btn = page.locator("[data-cog-load-retry], [data-cog-retry]").first
            if retry_btn.count():
                retry_btn.click()
            else:
                page.locator("[data-cog-map]").get_by_text("Повторить").first.click()
            page.wait_for_function("() => { const s=document.querySelector('[data-cog-map]'); return !!(s && s.getAttribute('data-cog-state')==='ready'); }", timeout=15000)
            page.wait_for_timeout(300)
            retry_state = page.evaluate("""() => ({state:(document.querySelector('[data-cog-map]')||{}).getAttribute?.('data-cog-state'),
              mapCalls:(window.__p6.api||[]).filter(x=>x.path==='/api/memory/cognitive-map').length,
              toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length})""")
            inter["map_error"] = {"error": err_state, "retry": retry_state, "errors": errs[:5]}
            ck.check("cogmap 390: 503 shows compact local error, no global toast, empty canvas collapsed", err_state["state"] != "ready" and err_state["canvasH"] == 0 and bool(err_state["errorText"]) and err_state["retry"] and not err_state["toasts"] and not err_state["overflowX"], err_state)
            ck.check("cogmap 390: retry creates exactly one current request and restores map", retry_state["state"] == "ready" and retry_state["mapCalls"] == err_state["mapCalls"] + 1 and retry_state["toasts"] == 0, retry_state)
            ck.check("cogmap 390: error flow has no unexpected page errors", not [e for e in errs if '503' not in e and 'Failed to load resource' not in e], errs[:3])
            ctx.close()

            # summary error 503 + retry, map stays independent
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"summary_http": 503})
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            boot(page, base, "#/status")
            page.wait_for_function("() => { const el=document.querySelector('[data-status-error]'); return !!el && !!el.innerText.trim(); }", timeout=15000)
            page.wait_for_timeout(250)
            sum_err = page.evaluate("""() => { const el=document.querySelector('[data-status-error]'); const retry=document.querySelector('[data-status-error-retry]');
              const r=document.querySelector('.nc-home-summary'); const vm=window.__adminbotVm||{};
              return {state:r?r.getAttribute('data-summary-state'):null, vmState:vm.statusSummaryState||null,
                statusError:vm.statusError||null,
                text:(el?el.innerText.trim().replace(/\\s+/g,' '):'').slice(0,300),
                retryVisible:!!(retry && retry.offsetWidth && retry.offsetHeight),
                mapState:(document.querySelector('[data-cog-map]')||{}).getAttribute?.('data-cog-state'),
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_summary_error_390.jpg"), type="jpeg", quality=80)
            post_json(api + "/__test/fault", {"summary_http": 0})
            page.locator("[data-status-error-retry]").first.click(timeout=3000)
            page.wait_for_function("() => { const k=document.querySelector('.nc-kpis'); return !!k && k.offsetHeight > 0; }", timeout=15000)
            page.wait_for_timeout(400)
            sum_retry = page.evaluate("""() => ({state:(document.querySelector('.nc-home-summary')||{}).getAttribute?.('data-summary-state'),
              mapState:(document.querySelector('[data-cog-map]')||{}).getAttribute?.('data-cog-state'),
              kpisVisible:!!document.querySelector('.nc-kpis'),
              toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length})""")
            inter["summary_error"] = {"error": sum_err, "retry": sum_retry}
            ck.check("summary 390: 503 error state with retry, no toast", bool(sum_err["text"]) and sum_err["retryVisible"] and sum_err["toasts"] == 0, sum_err)
            ck.check("summary 390: retry restores success without toast", sum_retry["state"] in ("success", "partial") and sum_retry["kpisVisible"] and sum_retry["toasts"] == 0, sum_retry)
            ctx.close()

            # leave cancels map request; late 503 ignored
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"cog_delay_ms": 1800, "cog_http": 503})
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            boot(page, base, "#/status")
            page.wait_for_function("() => !!document.querySelector('[data-cog-map]')", timeout=12000)
            page.evaluate("() => { location.hash = '#/modules'; }")
            page.wait_for_timeout(3200)
            leave = page.evaluate("""() => { const vm=window.__adminbotVm||{};
              const calls=(window.__p6.api||[]).filter(x=>x.path==='/api/memory/cognitive-map');
              return {activeTab:vm.activeTab, cogLoadError:vm.cogLoadError??null,
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).map(x=>(x.textContent||'').trim()),
                mapCalls:calls.map(c=>({status:c.status, aborted:c.aborted, done:c.t1!=null})),
                fullOpen:!!document.querySelector('.status-graph-full')};
            }""")
            inter["leave_cancel"] = leave
            ck.check("cogmap: leaving Status aborts in-flight map and ignores late 503 toast", leave["activeTab"] == "modules" and not leave["toasts"] and not leave["cogLoadError"] and all(c["aborted"] or not c["done"] for c in leave["mapCalls"]), leave)
            ctx.close()
            post_json(api + "/__test/fault", {"cog_delay_ms": 0, "cog_http": 0})

            # ── 3b. R04-04 live-fix: cold Random summary-only + immediate LfDR UI ──
            r0404 = {}
            t0 = time.time()
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"status_delay_ms": 25000, "status_http": 0,
                                              "summary_delay_ms": 0, "summary_http": 0})
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            page.goto(base + "/web/?fixture_role=global#/modules/random/settings", wait_until="domcontentloaded")
            page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
            page.wait_for_function("() => { const e=document.querySelector('[data-random-summary]'); return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }", timeout=15000)
            ready_ms = round((time.time() - t0) * 1000, 1)
            page.wait_for_timeout(300)
            cold = page.evaluate("""() => { const q=s=>document.querySelector(s); const qa=s=>[...document.querySelectorAll(s)];
              const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              const api=(window.__p6.api||[]);
              return {kind:(q('[data-random-summary]')||{}).getAttribute?.('data-random-status-kind'),
                stateLabel:norm(q('[data-random-summary-state]')?.innerText),
                lines:qa('[data-random-summary-line]').map(e=>norm(e.innerText)),
                rows:qa('[data-random-provider-summary]').map(e=>norm(e.innerText)),
                warningVisible:!!q('[data-random-fallback-empty-warning]'),
                lfdrEnabled:!!(q('[data-random-check-lfdr]') && !q('[data-random-check-lfdr]').disabled),
                summaryCalls:api.filter(x=>x.path==='/api/status/summary').length,
                statusCalls:api.filter(x=>x.path==='/api/status').map(x=>({status:x.status,done:x.t1!=null,aborted:x.aborted})),
                docOverflow:document.documentElement.scrollWidth>innerWidth+1};
            }""")
            r0404["cold"] = {"ready_ms": ready_ms, **cold}
            status_done = [x for x in cold["statusCalls"] if x.get("done") and not x.get("aborted")]
            ck.check("r0404 cold Random: ready from summary only, no full /api/status wait",
                     cold["kind"] == "ready" and len(cold["lines"]) == 3 and all(cold["lines"]) and
                     len(cold["rows"]) == 3 and cold["lfdrEnabled"] and cold["warningVisible"] and
                     cold["summaryCalls"] >= 1 and not status_done and ready_ms < 12000 and not cold["docOverflow"],
                     {"ready_ms": ready_ms, **cold})
            page.screenshot(path=str(out / "shots" / "combined_r0404_cold_summary_1440.jpg"), type="jpeg", quality=80)
            # open provider details; then verify immediate LfDR result while background summary is delayed
            page.locator("[data-random-provider-details] > summary").first.click()
            before_random = page.evaluate("""() => { const r=(window.__adminbotVm||{}).statusData?.random||{};
              return {selected:r.selected_source, effective:r.effective_source, primary:r.primary_provider,
                blocker:r.blocker, fallback_order:r.fallback_order,
                providers:(r.providers||[]).map(p=>({id:p.id, state:p.state, reserve:p.reserve,
                  last_refill_at:p.last_refill_at, last_refill_length:p.last_refill_length,
                  last_check:p.last_check?{healthy:p.last_check.healthy, checked_at:p.last_check.checked_at,
                    latency_ms:p.last_check.latency_ms, deposited:p.last_check.deposited, persisted:p.last_check.persisted}:null}))};
            }""")
            post_json(api + "/__test/fault", {"summary_delay_ms": 3500, "status_delay_ms": 25000})
            t_click = time.time()
            page.locator("[data-random-check-lfdr]").first.click()
            page.wait_for_function("() => { const e=document.querySelector('[data-random-check-lfdr-result]'); return !!(e && (e.innerText||'').indexOf('Подключение работает') >= 0); }", timeout=8000)
            lfdr_ms = round((time.time() - t_click) * 1000, 1)
            page.wait_for_function("""() => { const r=document.querySelector('[data-random-provider-summary="lfdr"]'); if(!r) return false; const t=r.innerText||''; return t.indexOf('доступ проверен') >= 0 && t.indexOf('не проверено') < 0; }""", timeout=3000)
            page.wait_for_timeout(120)
            immediate = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              const vm=window.__adminbotVm||{};
              return {badge:norm(q('[data-random-provider="lfdr"] [data-random-provider-badge]')?.innerText),
                state:norm(q('[data-random-provider="lfdr"] [data-random-provider-state]')?.innerText),
                lastCheck:norm(q('[data-random-lfdr-last-check]')?.innerText),
                result:norm(q('[data-random-check-lfdr-result]')?.innerText),
                summaryRow:norm(q('[data-random-provider-summary="lfdr"]')?.innerText),
                card:norm(q('[data-random-provider="lfdr"]')?.innerText),
                refreshing:!!(vm.statusRefreshing || vm.statusLoading || vm.statusDetailBusy),
                statusKind:q('[data-random-summary]')?.getAttribute('data-random-status-kind')};
            }""")
            r0404["lfdr_immediate"] = {"ms": lfdr_ms, **immediate}
            ck.check("r0404 LfDR: immediate coherent success state while background summary still pending",
                     lfdr_ms < 2000 and immediate["refreshing"] is True and
                     "доступ проверен" in immediate["badge"] and "не проверено" not in immediate["badge"] and
                     "доступ проверен" in immediate["summaryRow"] and "доступ проверен" in immediate["state"] and
                     "доступ проверен" in immediate["lastCheck"] and "Подключение работает" in immediate["result"] and
                     "не проверено" not in immediate["card"] and "не настроен" not in immediate["card"],
                     r0404["lfdr_immediate"])
            page.screenshot(path=str(out / "shots" / "combined_r0404_lfdr_immediate_1440.jpg"), type="jpeg", quality=80)
            # allow delayed background summary to complete, verify coherence + pool invariance
            page.wait_for_timeout(3800)
            after_bg = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              const vm=window.__adminbotVm||{}; const r=vm.statusData?.random||{};
              return {badge:norm(q('[data-random-provider="lfdr"] [data-random-provider-badge]')?.innerText),
                state:norm(q('[data-random-provider="lfdr"] [data-random-provider-state]')?.innerText),
                summaryRow:norm(q('[data-random-provider-summary="lfdr"]')?.innerText),
                kind:q('[data-random-summary]')?.getAttribute('data-random-status-kind'),
                lines:[...document.querySelectorAll('[data-random-summary-line]')].map(e=>norm(e.innerText)),
                selected:r.selected_source, effective:r.effective_source, primary:r.primary_provider, blocker:r.blocker,
                providers:(r.providers||[]).map(p=>({id:p.id, state:p.state, reserve:p.reserve,
                  last_refill_at:p.last_refill_at, last_refill_length:p.last_refill_length,
                  last_check:p.last_check?{healthy:p.last_check.healthy, checked_at:p.last_check.checked_at,
                    latency_ms:p.last_check.latency_ms, deposited:p.last_check.deposited, persisted:p.last_check.persisted}:null}))};
            }""")
            r0404["after_background"] = after_bg
            pool_before = {p["id"]: p for p in before_random["providers"]}
            pool_after = {p["id"]: p for p in after_bg["providers"]}
            pool_ok = True
            for pid in ("ibm_quantum", "anu", "lfdr"):
                b, a = pool_before.get(pid, {}), pool_after.get(pid, {})
                if (b.get("reserve"), b.get("last_refill_at"), b.get("last_refill_length")) != (a.get("reserve"), a.get("last_refill_at"), a.get("last_refill_length")):
                    pool_ok = False
            lfdr_after = pool_after.get("lfdr", {}).get("last_check") or {}
            ck.check("r0404 LfDR: background summary stays coherent; pools/refills unchanged, deposited=false",
                     after_bg["kind"] == "ready" and "доступ проверен" in after_bg["badge"] and
                     "доступ проверен" in after_bg["summaryRow"] and "не проверено" not in after_bg["badge"] and
                     pool_ok and lfdr_after.get("healthy") is True and lfdr_after.get("deposited") is False and
                     lfdr_after.get("persisted") is True and before_random["selected"] == after_bg["selected"] and
                     before_random["effective"] == after_bg["effective"] and before_random["blocker"] == after_bg["blocker"],
                     {"after": after_bg, "pool_ok": pool_ok, "before": before_random})
            # durable reload coherent; no config writes
            st = json.loads(urllib.request.urlopen(api + "/__test/state", timeout=10).read().decode())
            posts = [x for x in st.get("requests", []) if x.get("method") == "POST"]
            lfdr_posts = [x for x in posts if x.get("path") == "/api/random/test"]
            cfg_posts = [x for x in posts if x.get("path") == "/api/config"]
            post_json(api + "/__test/fault", {"summary_delay_ms": 0, "status_delay_ms": 0})
            page.reload(wait_until="domcontentloaded")
            page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
            page.wait_for_function("() => { const e=document.querySelector('[data-random-summary]'); return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }", timeout=15000)
            page.wait_for_function("""() => { const r=document.querySelector('[data-random-provider-summary="lfdr"]'); if(!r) return false; const t=r.innerText||''; return t.indexOf('доступ проверен') >= 0 && t.indexOf('не проверено') < 0; }""", timeout=5000)
            if not page.locator("[data-random-provider-details]").first.evaluate("el => !!el.open"):
                page.locator("[data-random-provider-details] > summary").first.click()
            page.wait_for_timeout(250)
            reloaded = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              return {badge:norm(q('[data-random-provider="lfdr"] [data-random-provider-badge]')?.innerText),
                summaryRow:norm(q('[data-random-provider-summary="lfdr"]')?.innerText),
                kind:q('[data-random-summary]')?.getAttribute('data-random-status-kind')};
            }""")
            r0404["reload"] = reloaded
            ck.check("r0404 LfDR: durable reload coherent; one real check request, zero config writes",
                     "доступ проверен" in reloaded["badge"] and "доступ проверен" in reloaded["summaryRow"] and
                     reloaded["kind"] == "ready" and len(lfdr_posts) == 1 and
                     str((lfdr_posts[0].get("body") or {}).get("provider")) == "lfdr" and not cfg_posts,
                     {"reloaded": reloaded, "lfdr_posts": len(lfdr_posts), "config_posts": len(cfg_posts)})
            r0404["errors"] = errs[:5]
            ck.check("r0404 live-fix flow: no page errors", not errs, errs[:3])
            ctx.close()

            # R04-04 cold summary failure + retry on Random (full status delayed)
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"summary_http": 503, "status_delay_ms": 25000})
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            page.goto(base + "/web/?fixture_role=global#/modules/random/settings", wait_until="domcontentloaded")
            page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
            page.wait_for_function("() => { const e=document.querySelector('[data-random-summary]'); return !!(e && e.getAttribute('data-random-status-kind')==='error'); }", timeout=15000)
            page.wait_for_timeout(250)
            err_state = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              const e=q('[data-random-summary]'); const api=(window.__p6.api||[]);
              return {kind:e?.getAttribute('data-random-status-kind'), state:norm(q('[data-random-summary-state]')?.innerText),
                lines:[...document.querySelectorAll('[data-random-summary-line]')].map(x=>norm(x.innerText)),
                retry:!!q('[data-random-status-retry]'),
                summaryCalls:api.filter(x=>x.path==='/api/status/summary').length,
                statusDone:api.filter(x=>x.path==='/api/status' && x.t1!=null && !x.aborted).length,
                overflow:document.documentElement.scrollWidth>innerWidth+1};
            }""")
            post_json(api + "/__test/fault", {"summary_http": 0})
            page.locator("[data-random-status-retry]").first.click()
            page.wait_for_function("() => { const e=document.querySelector('[data-random-summary]'); return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }", timeout=15000)
            page.wait_for_timeout(250)
            retry_state = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              return {kind:q('[data-random-summary]')?.getAttribute('data-random-status-kind'),
                lines:[...document.querySelectorAll('[data-random-summary-line]')].map(x=>norm(x.innerText)),
                rows:[...document.querySelectorAll('[data-random-provider-summary]')].length,
                statusDone:(window.__p6.api||[]).filter(x=>x.path==='/api/status' && x.t1!=null && !x.aborted).length}; }""")
            r0404["summary_error"] = {"error": err_state, "retry": retry_state, "errors": errs[:4]}
            ck.check("r0404 cold summary 503: honest error+retry without full status wait",
                     err_state["kind"] == "error" and any("503" in l for l in err_state["lines"]) and err_state["retry"] and
                     err_state["statusDone"] == 0 and not err_state["overflow"] and err_state["summaryCalls"] >= 1,
                     err_state)
            ck.check("r0404 cold summary retry: ready 3 lines/rows, still no completed full status",
                     retry_state["kind"] == "ready" and len(retry_state["lines"]) == 3 and retry_state["rows"] == 3 and retry_state["statusDone"] == 0,
                     retry_state)
            ctx.close()

            # ── 3b2. R04-04 live 2.58.373 summary-fix: deferred/full contract,
            # isolated summary reliability under blocked shared DB + scope switches ──
            r0404_373 = {}
            post_json(api + "/__test/reset")
            sum_global = get_json(api + "/api/status/summary",
                                  {"Cookie": "fixture_role=global"})
            sum_chat = get_json(api + "/api/status/summary",
                                {"Cookie": "fixture_role=global",
                                 "X-Chat-Id": "-1001987654321"})
            sum_limited = get_json(api + "/api/status/summary",
                                   {"Cookie": "fixture_role=limited"})
            full_global = get_json(api + "/api/status",
                                   {"Cookie": "fixture_role=global"})
            full_chat = get_json(api + "/api/status",
                                 {"Cookie": "fixture_role=global",
                                  "X-Chat-Id": "-1001987654321"})

            def _summary_contract_ok(body, scope):
                rnd = body.get("random") or {}
                f = rnd.get("field") or {}
                u = rnd.get("uses") or {}
                return (body.get("projection") == "summary" and
                        rnd.get("enabled") is True and rnd.get("available") is True and
                        rnd.get("diagnostics_deferred") is True and
                        f.get("state") == "deferred" and f.get("deferred") is True and
                        f.get("ready") is False and f.get("scope") == scope and
                        "primary" not in f and "observations" not in f and
                        u.get("deferred") is True and u.get("enabled") is None and
                        (u.get("events") or []) == [] and u.get("scope") == scope and
                        rnd.get("recent_draws_scope") == scope and
                        len(rnd.get("providers") or []) == 3 and
                        rnd.get("provider_reserve") == {"ibm_quantum": 0, "anu": 1053, "lfdr": 1023} and
                        rnd.get("forecast") is not None)

            def _full_contract_ok(body, scope, obs, cells, maps):
                rnd = body.get("random") or {}
                f = rnd.get("field") or {}
                u = rnd.get("uses") or {}
                ev = (u.get("events") or [{}])[0]
                return ("diagnostics_deferred" not in rnd and
                        "projection" not in body and
                        f.get("ready") is True and f.get("state") == "no_data" and
                        f.get("scope") == scope and f.get("maps") == maps and
                        (f.get("primary") or {}).get("observations") == obs and
                        (f.get("primary") or {}).get("cells") == cells and
                        u.get("enabled") is True and u.get("deferred") in (None, False) and
                        u.get("scope") == scope and len(u.get("events") or []) >= 1 and
                        (ev.get("details") or {}).get("purpose") == "fixture_use_" + scope and
                        rnd.get("recent_draws_scope") == scope)

            r0404_373["api_contract"] = {
                "summary_global": sum_global.get("random"),
                "summary_chat": sum_chat.get("random"),
                "summary_limited": sum_limited.get("random"),
                "full_global": {k: (full_global.get("random") or {}).get(k)
                                for k in ("field", "uses", "recent_draws_scope")},
                "full_chat": {k: (full_chat.get("random") or {}).get(k)
                              for k in ("field", "uses", "recent_draws_scope")},
            }
            ck.check("r0404 summaryfix API: global summary defers heavy field/uses, keeps essential random",
                     _summary_contract_ok(sum_global, "global"), r0404_373["api_contract"]["summary_global"])
            ck.check("r0404 summaryfix API: chat summary scoped deferred field/uses (no global leak)",
                     _summary_contract_ok(sum_chat, "chat"), r0404_373["api_contract"]["summary_chat"])
            ck.check("r0404 summaryfix API: limited/restricted summary scoped without data leak",
                     _summary_contract_ok(sum_limited, "restricted"), r0404_373["api_contract"]["summary_limited"])
            ck.check("r0404 summaryfix API: full global status keeps real field/uses",
                     _full_contract_ok(full_global, "global", 21, 3, 2), r0404_373["api_contract"]["full_global"])
            ck.check("r0404 summaryfix API: full chat status keeps real scoped field/uses",
                     _full_contract_ok(full_chat, "chat", 6, 2, 1), r0404_373["api_contract"]["full_chat"])

            # UI phase A: cold Status summary shows deferred uses honestly; full
            # then yields real field/uses. Phase B: a field-unavailable full +
            # same-scope summary refresh shows deferred field honestly, preserves
            # confirmed full uses, and restores real field on next full.
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"status_delay_ms": 8000,
                                              "vitality_quantum": True})
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            boot(page, base, "#/status")
            page.wait_for_function("""() => { const vm=window.__adminbotVm||{};
              const r=vm.statusData&&vm.statusData.random;
              return !!(r && r.diagnostics_deferred===true); }""", timeout=15000)
            page.wait_for_timeout(250)
            page.evaluate("""() => { const root=document.querySelector('[data-random-source]');
              if (!root) return;
              const det=root.querySelector('details[data-random-details]'); if (det) det.open=true;
              const b=[...root.querySelectorAll('button')]
                .find(x=>/Применения/.test(x.innerText||'')); if (b && !/Скрыть/.test(b.innerText||'')) b.click(); }""")
            page.wait_for_timeout(200)
            deferred_ui = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              const root=q('[data-random-source]'); const uses=root?root.querySelector('[data-random-uses]'):null;
              const vm=window.__adminbotVm||{};
              const api=(window.__p6.api||[]);
              return {usesText:norm(uses?uses.innerText:''),
                usesPending:!!(uses && norm(uses.innerText).indexOf('Лента применений загрузится вместе с полной сводкой статуса.')>=0),
                randomFieldReady:!!(vm.statusData?.random?.field?.ready),
                randomUsesDeferred:vm.statusData?.random?.uses?.deferred===true,
                randomFieldScope:vm.statusData?.random?.field?.scope||null,
                randomUsesScope:vm.statusData?.random?.uses?.scope||null,
                diagnosticsDeferred:vm.statusData?.random?.diagnostics_deferred===true,
                statusPartial:!!vm.statusPartial, statusDetailBusy:!!vm.statusDetailBusy,
                summaryCalls:api.filter(x=>x.path==='/api/status/summary').length,
                fullDone:api.filter(x=>x.path==='/api/status' && x.t1!=null && !x.aborted).length};
            }""")
            r0404_373["deferred_ui"] = deferred_ui
            ck.check("r0404 summaryfix UI: cold Status summary shows honest deferred uses before full status",
                     deferred_ui["usesPending"] and
                     "Пока нет событий" not in deferred_ui["usesText"] and
                     not deferred_ui["randomFieldReady"] and deferred_ui["randomUsesDeferred"] and
                     deferred_ui["randomFieldScope"] == "global" and deferred_ui["randomUsesScope"] == "global" and
                     deferred_ui["diagnosticsDeferred"] and deferred_ui["summaryCalls"] >= 1,
                     deferred_ui)
            page.screenshot(path=str(out / "shots" / "combined_r0404_summary_deferred_1440.jpg"), type="jpeg", quality=80)
            page.wait_for_function("""() => { const vm=window.__adminbotVm||{};
              const r=vm.statusData&&vm.statusData.random;
              return !!(r && r.field && r.field.ready===true && r.uses &&
                        typeof r.uses.enabled==='boolean' && vm.statusPartial===false &&
                        document.querySelector('[data-quantum-field]')); }""", timeout=15000)
            page.wait_for_timeout(300)
            full_ui = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              const root=q('[data-random-source]'); const uses=root?root.querySelector('[data-random-uses]'):null;
              const field=q('[data-quantum-field]'); const vm=window.__adminbotVm||{};
              const r=vm.statusData?.random||{}; const api=(window.__p6.api||[]);
              return {fieldState:field?field.getAttribute('data-quantum-field-state'):null,
                fieldText:norm(field?field.innerText:''),
                usesText:norm(uses?uses.innerText:''),
                usesPending:!!(uses && norm(uses.innerText).indexOf('загрузится вместе с полной сводкой')>=0),
                randomFieldReady:r.field?.ready, randomFieldScope:r.field?.scope,
                fieldObservations:r.field?.primary?.observations, fieldCells:r.field?.primary?.cells,
                fieldMaps:r.field?.maps,
                usesEnabled:r.uses?.enabled, usesDeferred:r.uses?.deferred??null,
                usesScope:r.uses?.scope, usesEvents:(r.uses?.events||[]).length,
                usesPurpose:r.uses?.events?.[0]?.details?.purpose||null,
                diagnosticsDeferred:r.diagnostics_deferred===true,
                statusPartial:!!vm.statusPartial,
                fullDone:api.filter(x=>x.path==='/api/status' && x.t1!=null && !x.aborted).length};
            }""")
            r0404_373["full_ui"] = full_ui
            ck.check("r0404 summaryfix UI: full status renders real field/uses and clears deferred",
                     full_ui["fieldState"] != "deferred" and
                     "Наблюдений 21 · ячеек 3 · карт 2" in full_ui["fieldText"] and
                     not full_ui["usesPending"] and
                     full_ui["randomFieldReady"] is True and full_ui["randomFieldScope"] == "global" and
                     full_ui["fieldObservations"] == 21 and full_ui["fieldCells"] == 3 and full_ui["fieldMaps"] == 2 and
                     full_ui["usesEnabled"] is True and full_ui["usesDeferred"] in (None, False) and
                     full_ui["usesScope"] == "global" and full_ui["usesEvents"] == 1 and
                     full_ui["usesPurpose"] == "fixture_use_global" and
                     not full_ui["diagnosticsDeferred"] and not full_ui["statusPartial"] and
                     full_ui["fullDone"] >= 1, full_ui)
            page.screenshot(path=str(out / "shots" / "combined_r0404_summary_full_1440.jpg"), type="jpeg", quality=80)
            # Phase B: full field unavailable, then same-scope summary refresh deferred field + preserved uses
            post_json(api + "/__test/fault", {"status_delay_ms": 0, "field_unavailable": True})
            prev_at = page.evaluate("() => window.__adminbotVm.statusSummaryAt || 0")
            page.evaluate("() => { window.__adminbotVm.loadStatus({manual:true}); return true; }")
            page.wait_for_function("""() => { const vm=window.__adminbotVm||{};
              const f=document.querySelector('[data-quantum-field]');
              return !!(vm.statusPartial===false && f && f.getAttribute('data-quantum-field-state')==='unavailable'); }""", timeout=8000)
            field_unavailable_ui = page.evaluate("""() => { const f=document.querySelector('[data-quantum-field]');
              const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              const vm=window.__adminbotVm||{};
              return {state:f?f.getAttribute('data-quantum-field-state'):null,
                text:norm(f?f.innerText:''), randomFieldReady:vm.statusData?.random?.field?.ready,
                intentsPresent:!!vm.statusData?.intents}; }""")
            r0404_373["field_unavailable_ui"] = field_unavailable_ui
            ck.check("r0404 summaryfix UI: field-unavailable full snapshot renders honest unavailable state",
                     field_unavailable_ui["state"] == "unavailable" and
                     "Поле недоступно — данные журнала не прочитаны" in field_unavailable_ui["text"] and
                     field_unavailable_ui["randomFieldReady"] is False and field_unavailable_ui["intentsPresent"],
                     field_unavailable_ui)
            post_json(api + "/__test/fault", {"field_unavailable": False, "status_delay_ms": 3000})
            prev_summary_at = page.evaluate("() => window.__adminbotVm.statusSummaryAt || 0")
            page.evaluate("() => { window.__adminbotVm.loadStatus({manual:true}); return true; }")
            page.wait_for_function("(prev) => (window.__adminbotVm.statusSummaryAt||0) > prev",
                                   arg=prev_summary_at, timeout=5000)
            page.wait_for_timeout(200)
            preserve_ui = page.evaluate("""() => { const vm=window.__adminbotVm||{}; const r=vm.statusData?.random||{};
              const f=document.querySelector('[data-quantum-field]');
              const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              return {fieldState:f?f.getAttribute('data-quantum-field-state'):null,
                fieldText:norm(f?f.innerText:''),
                fieldReady:r.field?.ready, fieldScope:r.field?.scope,
                fieldDeferred:r.field?.deferred===true,
                usesEnabled:r.uses?.enabled, usesScope:r.uses?.scope,
                usesEvents:(r.uses?.events||[]).length,
                diagnosticsDeferred:r.diagnostics_deferred===true,
                statusPartial:!!vm.statusPartial, statusDetailBusy:!!vm.statusDetailBusy};
            }""")
            r0404_373["same_scope_deferred_field"] = preserve_ui
            ck.check("r0404 summaryfix UI: same-scope summary refresh shows deferred field honestly while preserving confirmed full uses",
                     preserve_ui["fieldState"] == "deferred" and
                     "Поле загрузится вместе с полной сводкой статуса" in preserve_ui["fieldText"] and
                     preserve_ui["fieldReady"] is False and preserve_ui["fieldDeferred"] and
                     preserve_ui["usesEnabled"] is True and preserve_ui["usesScope"] == "global" and
                     preserve_ui["usesEvents"] == 1, preserve_ui)
            page.wait_for_function("""() => { const vm=window.__adminbotVm||{};
              const f=document.querySelector('[data-quantum-field]');
              return !!(vm.statusData && vm.statusPartial===false && vm.statusData.random &&
                        vm.statusData.random.field && vm.statusData.random.field.ready===true &&
                        f && f.getAttribute('data-quantum-field-state')!=='deferred'); }""", timeout=12000)
            page.wait_for_timeout(250)
            after_refresh = page.evaluate("""() => { const vm=window.__adminbotVm||{}; const r=vm.statusData?.random||{};
              const f=document.querySelector('[data-quantum-field]');
              const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
              return {fieldState:f?f.getAttribute('data-quantum-field-state'):null,
                fieldText:norm(f?f.innerText:''),
                fieldReady:r.field?.ready, usesEnabled:r.uses?.enabled,
                usesEvents:(r.uses?.events||[]).length, statusPartial:!!vm.statusPartial}; }""")
            r0404_373["after_same_scope_full"] = after_refresh
            ck.check("r0404 summaryfix UI: full after same-scope refresh restores real field and stays coherent",
                     after_refresh["fieldReady"] is True and
                     "Наблюдений 21 · ячеек 3 · карт 2" in after_refresh["fieldText"] and
                     after_refresh["usesEnabled"] is True and after_refresh["usesEvents"] == 1 and
                     not after_refresh["statusPartial"], after_refresh)
            r0404_373["ui_errors"] = errs[:5]
            ck.check("r0404 summaryfix UI deferred/full: no page errors", not errs, errs[:3])
            ctx.close()
            post_json(api + "/__test/fault", {"field_unavailable": False,
                                              "vitality_quantum": False})

            # Cold Random reliability under blocked shared DB (full /api/status
            # hangs) on repeated cold reloads and UI scope switches.
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"shared_db_blocked": True, "status_delay_ms": 0,
                                              "status_http": 0, "summary_http": 0,
                                              "summary_delay_ms": 0})
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            Reloads = []
            for i in range(5):
                t0 = time.time()
                if i == 0:
                    page.goto(base + "/web/?fixture_role=global#/modules/random/settings",
                              wait_until="domcontentloaded")
                else:
                    page.reload(wait_until="domcontentloaded")
                page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)
                page.wait_for_function("() => { const e=document.querySelector('[data-random-summary]'); return !!(e && e.getAttribute('data-random-status-kind')==='ready'); }", timeout=7000)
                elapsed = round((time.time() - t0) * 1000, 1)
                page.wait_for_timeout(120)
                info = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
                  const vm=window.__adminbotVm||{}; const api=(window.__p6.api||[]);
                  const r=vm.statusData?.random||{};
                  const sums=api.filter(x=>x.path==='/api/status/summary');
                  return {kind:q('[data-random-summary]')?.getAttribute('data-random-status-kind'),
                    lines:[...document.querySelectorAll('[data-random-summary-line]')].map(x=>norm(x.innerText)),
                    rows:document.querySelectorAll('[data-random-provider-summary]').length,
                    lfdrEnabled:!!(q('[data-random-check-lfdr]') && !q('[data-random-check-lfdr]').disabled),
                    fieldScope:r.field?.scope||null, usesScope:r.uses?.scope||null,
                    recentScope:r.recent_draws_scope||null,
                    diagnosticsDeferred:r.diagnostics_deferred===true,
                    activeChatId:vm.activeChatId??null,
                    summaryCalls:sums.length,
                    lastSummaryXchat:sums.length?sums[sums.length-1].xchat:null,
                    fullCalls:api.filter(x=>x.path==='/api/status').length,
                    fullDone:api.filter(x=>x.path==='/api/status' && x.t1!=null && !x.aborted).length,
                    posts:api.filter(x=>(x.method||'GET')!=='GET').length};
                }""")
                Reloads.append({"run": i + 1, "elapsed_ms": elapsed, **info})
            r0404_373["blocked_db_reloads"] = Reloads
            ck.check("r0404 summaryfix reliability: 5 cold Random reloads under blocked shared DB all ready fast, no full status/POST/errors",
                     all(r["kind"] == "ready" and len(r["lines"]) == 3 and all(r["lines"]) and r["rows"] == 3 and
                         r["lfdrEnabled"] and r["diagnosticsDeferred"] and
                         r["fieldScope"] == "global" and r["usesScope"] == "global" and
                         r["recentScope"] == "global" and r["elapsed_ms"] < 7000 and
                         r["fullDone"] == 0 and r["posts"] == 0 for r in Reloads) and
                     all(r["fullCalls"] == 0 for r in Reloads),
                     Reloads)
            # real UI scope switches global <-> chat on Random page
            switches = []
            for i in range(6):
                target_chat = (i % 2 == 0)
                target_key = "-1001987654321" if target_chat else "global"
                target_scope = "chat" if target_chat else "global"
                t0 = time.time()
                page.evaluate("() => { const t=document.querySelector('.scope-trigger'); if (t) t.click(); }")
                page.wait_for_function("() => !!document.querySelector('#scope-panel')", timeout=4000)
                page.evaluate("""(key) => { const el=document.querySelector('#scope-panel .scope-option[data-scope-key="' + key + '"]'); if (el) el.click(); }""", target_key)
                page.wait_for_function("""(exp) => { const vm=window.__adminbotVm||{};
                  const r=vm.statusData&&vm.statusData.random;
                  const e=document.querySelector('[data-random-summary]');
                  const wantChat = exp.scope === 'chat';
                  const activeOk = wantChat ? String(vm.activeChatId) === String(exp.chat) : vm.activeChatId === null;
                  return !!(activeOk && e && e.getAttribute('data-random-status-kind')==='ready' &&
                    r && r.diagnostics_deferred===true && r.field && r.field.scope===exp.scope &&
                    r.uses && r.uses.scope===exp.scope && r.recent_draws_scope===exp.scope); }""",
                    arg={"scope": target_scope, "chat": target_key}, timeout=7000)
                elapsed = round((time.time() - t0) * 1000, 1)
                page.wait_for_timeout(120)
                info = page.evaluate("""() => { const q=s=>document.querySelector(s); const norm=x=>String(x==null?'':x).replace(/\\s+/g,' ').trim();
                  const vm=window.__adminbotVm||{}; const r=vm.statusData?.random||{};
                  const api=(window.__p6.api||[]);
                  const sums=api.filter(x=>x.path==='/api/status/summary');
                  return {kind:q('[data-random-summary]')?.getAttribute('data-random-status-kind'),
                    lines:[...document.querySelectorAll('[data-random-summary-line]')].map(x=>norm(x.innerText)),
                    rows:document.querySelectorAll('[data-random-provider-summary]').length,
                    activeChatId:vm.activeChatId??null,
                    fieldScope:r.field?.scope||null, usesScope:r.uses?.scope||null,
                    fieldReady:r.field?.ready===true, usesEnabled:r.uses?.enabled,
                    recentScope:r.recent_draws_scope||null,
                    diagnosticsDeferred:r.diagnostics_deferred===true,
                    summaryCalls:sums.length,
                    lastSummaryXchat:sums.length?sums[sums.length-1].xchat:null,
                    fullCalls:api.filter(x=>x.path==='/api/status').length,
                    fullDone:api.filter(x=>x.path==='/api/status' && x.t1!=null && !x.aborted).length,
                    posts:api.filter(x=>(x.method||'GET')!=='GET').length};
                }""")
                switches.append({"i": i + 1, "target": target_scope,
                                 "targetChat": target_key if target_chat else None,
                                 "elapsed_ms": elapsed, **info})
            r0404_373["blocked_db_scope_switches"] = switches
            ck.check("r0404 summaryfix reliability: 6 UI scope switches under blocked shared DB all ready scoped, no stale/global leak/full status/POST",
                     all(s["kind"] == "ready" and len(s["lines"]) == 3 and all(s["lines"]) and s["rows"] == 3 and
                         s["fieldScope"] == s["target"] and s["usesScope"] == s["target"] and
                         s["recentScope"] == s["target"] and s["diagnosticsDeferred"] and
                         not s["fieldReady"] and s["usesEnabled"] is None and
                         s["elapsed_ms"] < 7000 and s["fullCalls"] == 0 and s["fullDone"] == 0 and s["posts"] == 0 and
                         (str(s["lastSummaryXchat"]) == str(s["targetChat"]) if s["target"] == "chat"
                          else s["lastSummaryXchat"] in (None, "")) for s in switches),
                     switches)
            r0404_373["reliability_errors"] = errs[:5]
            ck.check("r0404 summaryfix reliability: no page errors under blocked shared DB/scope switches",
                     not errs, errs[:3])
            ctx.close()
            post_json(api + "/__test/fault", {"shared_db_blocked": False, "status_delay_ms": 0,
                                              "vitality_quantum": False, "field_unavailable": False})
            report["sections"]["r0404_summaryfix"] = r0404_373

            # ── 3b3. R04-05 live 2.58.374 preload-fix: versioned immutable
            # preload before app.js, cold map core <=8s under slow full status,
            # core/full subset, and honest vis failure ──
            r0405_pre = {}
            post_json(api + "/__test/reset")
            # 1) Direct rendered HTML/static cache pipeline checks
            html_status, html_headers, html_bytes = get_raw(api + "/web/")
            html_text = html_bytes.decode("utf-8", errors="replace")
            vis_hash = hashlib.sha256(
                (root / "web/static/vendor/vis-network/vis-network.min.js").read_bytes()
            ).hexdigest()[:12]
            vis_re = re.search(
                r'/static/vendor/vis-network/vis-network\.min\.js\?v=([^&"\']+)&h=([0-9a-f]{12})',
                html_text)
            vis_url = vis_re.group(0) if vis_re else None
            app_re = re.search(r'/web/app\.js\?v=([^&"\']+)&h=([0-9a-f]{12})', html_text)
            app_url = app_re.group(0) if app_re else None
            app_hash = hashlib.sha256((root / "web/app.js").read_bytes()).hexdigest()[:12]
            preload_pos = html_text.find('data-cog-vis-preload')
            head_rel = html_text.find('rel="preload" as="script"')
            app_pos = html_text.find('/web/app.js?v=')
            static_info = {
                "html_status": html_status,
                "html_cache": html_headers.get("Cache-Control") or html_headers.get("cache-control"),
                "vis_url": vis_url,
                "vis_hash_expected": vis_hash,
                "app_url": app_url,
                "app_hash_expected": app_hash,
                "preload_pos": preload_pos,
                "head_rel_pos": head_rel,
                "app_pos": app_pos,
                "placeholder_left": "__APP_VERSION__" in html_text,
                "preload_before_app": bool(preload_pos >= 0 and app_pos > preload_pos),
            }
            if vis_url:
                vst, vhd, vbody = get_raw(api + vis_url)
                vcache = vhd.get("Cache-Control") or vhd.get("cache-control")
                static_info["vis_http"] = vst
                static_info["vis_cache"] = vcache
                static_info["vis_bytes"] = len(vbody)
                static_info["vis_body_hash"] = hashlib.sha256(vbody).hexdigest()[:12]
                plain_url = "/static/vendor/vis-network/vis-network.min.js?v=%s" % "2.58.374"
                wrong_url = vis_url.replace("h=" + vis_hash, "h=000000000000")
                try:
                    pst, phd, _ = get_raw(api + plain_url)
                    static_info["plain_cache"] = phd.get("Cache-Control") or phd.get("cache-control")
                    static_info["plain_http"] = pst
                except Exception as ePlain:
                    static_info["plain_error"] = str(ePlain)
                try:
                    wst, whd, _ = get_raw(api + wrong_url)
                    static_info["wrong_cache"] = whd.get("Cache-Control") or whd.get("cache-control")
                    static_info["wrong_http"] = wst
                except Exception as eWrong:
                    static_info["wrong_error"] = str(eWrong)
            if app_url:
                ast, ahd, abody = get_raw(api + app_url)
                static_info["app_http"] = ast
                static_info["app_cache"] = ahd.get("Cache-Control") or ahd.get("cache-control")
                static_info["app_bytes"] = len(abody)
            r0405_pre["static"] = static_info
            ck.check("r0405 preloadfix static: versioned+hash vis preload before app.js, exact immutable cache, wrong/plain no-store",
                     vis_url is not None and vis_re.group(1) == "2.58.374" and vis_re.group(2) == vis_hash and
                     not static_info["placeholder_left"] and static_info["preload_before_app"] and
                     static_info.get("vis_http") == 200 and static_info.get("vis_bytes", 0) > 600000 and
                     "immutable" in (static_info.get("vis_cache") or "") and
                     "max-age=31536000" in (static_info.get("vis_cache") or "") and
                     "no-store" in (static_info.get("wrong_cache") or "") and
                     "no-store" in (static_info.get("plain_cache") or "") and
                     "no-store" in (static_info.get("html_cache") or "") and
                     app_url is not None and app_re.group(1) == "2.58.374" and app_re.group(2) == app_hash and
                     "immutable" in (static_info.get("app_cache") or ""),
                     static_info)

            # 2) Cold Status map with full /api/status delayed 20s and vis delayed
            # 15s after full status started (reproduces live-373 unless preload early)
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"status_delay_ms": 20000,
                                              "vis_delay_after_status_ms": 15000,
                                              "vis_http": 0})
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            t_map0 = time.time()
            page.goto(base + "/web/?fixture_role=global#/status", wait_until="domcontentloaded")
            page.wait_for_function("""() => { const s=document.querySelector('[data-cog-map]');
              return !!(s && s.getAttribute('data-cog-state')==='ready' && s.querySelector('.cognition-graph canvas')); }""",
              timeout=8000)
            map_ready_ms = round((time.time() - t_map0) * 1000, 1)
            page_ready_ms = page.evaluate("() => +performance.now().toFixed(1)")
            page.wait_for_timeout(250)
            cold_core = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
              const g=vm.cognitionGraphData||{}; const canvas=s?.querySelector('.cognition-graph canvas');
              const r=canvas?canvas.getBoundingClientRect():null;
              const pre=document.querySelector('link[rel="preload"][as="script"][href*="/static/vendor/vis-network/vis-network.min.js"]');
              const preHref=pre?pre.getAttribute('href'):null;
              const scripts=[...document.querySelectorAll('script[src*="/static/vendor/vis-network/vis-network.min.js"]')]
                .map(x=>x.getAttribute('src'));
              const visRes=performance.getEntriesByType('resource')
                .filter(e=>/vis-network\\.min\\.js/.test(e.name))
                .map(e=>({name:e.name,start:+e.startTime.toFixed(1),end:+(e.responseEnd||0).toFixed(1),
                          status:e.responseStatus||null,transfer:e.transferSize||0}));
              const api=(window.__p6.api||[]);
              const statusReq=api.find(x=>x.path==='/api/status');
              const mapCalls=api.filter(x=>x.path==='/api/memory/cognitive-map')
                .map(x=>({query:x.query||'',status:x.status,done:x.t1!=null,aborted:x.aborted}));
              window.__corePreloadIds=new Set((g.nodes||[]).map(n=>n.id));
              window.__corePreloadEdgeIds=new Set((g.edges||[]).map(e=>e.id));
              return {state:s?s.getAttribute('data-cog-state'):null, detail:vm.cogMapDetail||null,
                nodes:(g.nodes||[]).map(n=>n.id), edges:(g.edges||[]).map(e=>e.id),
                viewNodes:vm._cogView?.nodes?.length, viewEdges:vm._cogView?.edges?.length,
                coreMarkers:document.querySelectorAll('[data-cog-core-map]').length,
                loadMore:!!document.querySelector('[data-cog-load-more]'),
                totals:(g.shownOf&&g.shownOf.totals)||null,
                canvasH:r?Math.round(r.height):0, canvasW:r?Math.round(r.width):0,
                preloadHref:preHref, scriptSrcs:scripts, visResources:visRes,
                statusReq: statusReq ? {start:+statusReq.t0.toFixed(1), done:statusReq.t1!=null,
                                        aborted:!!statusReq.aborted} : null,
                statusPartial:!!vm.statusPartial, statusFullAt:vm.statusFullAt||0,
                summaryState:(document.querySelector('.nc-home-summary')||{}).getAttribute?.('data-summary-state'),
                statusError:!!vm.statusError,
                mapCalls:mapCalls,
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length,
                overflow:document.documentElement.scrollWidth>innerWidth+1};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_r0405_preload_cold_core_1440.jpg"),
                            type="jpeg", quality=80)
            r0405_pre["cold_delayed_status_core"] = {
                "ready_ms": map_ready_ms, "page_ready_ms": page_ready_ms, **cold_core}
            ck.check("r0405 preloadfix cold Status (full status delayed 20s, vis delay 15s after status): map core ready <=8s, 1 versioned vis request before full status",
                     map_ready_ms <= 8000 and page_ready_ms <= 8000 and
                     cold_core["state"] == "ready" and cold_core["detail"] == "core" and
                     len(cold_core["nodes"]) > 0 and len(cold_core["edges"]) > 0 and
                     cold_core["coreMarkers"] >= 1 and cold_core["loadMore"] and
                     cold_core["canvasH"] > 0 and cold_core["summaryState"] in ("success", "partial") and
                     not cold_core.get("statusError") and
                     cold_core["preloadHref"] == vis_url and
                     cold_core["scriptSrcs"] == [vis_url] and
                     len(cold_core["visResources"]) == 1 and
                     cold_core["visResources"][0]["name"].endswith(vis_url) and
                     cold_core["visResources"][0]["end"] > 0 and
                     (cold_core["statusReq"] is None or
                      cold_core["visResources"][0]["start"] < cold_core["statusReq"]["start"]) and
                     len(cold_core["mapCalls"]) == 1 and "detail=core" in cold_core["mapCalls"][0]["query"] and
                     cold_core["toasts"] == 0 and not cold_core["overflow"],
                     r0405_pre["cold_delayed_status_core"])
            state_after_core = get_json(api + "/__test/state")
            vis_log = state_after_core.get("vis_log") or []
            vis_req_versions = [v for v in vis_log if "v=2.58.374&h=" in (v.get("query") or "")]
            r0405_pre["vis_log_core"] = vis_log
            ck.check("r0405 preloadfix server: exactly one vis request with version/h, started before full status, no unversioned/no-store duplicate",
                     len(vis_log) == 1 and len(vis_req_versions) == 1 and
                     vis_log[0].get("path") == "/static/vendor/vis-network/vis-network.min.js" and
                     vis_log[0].get("status_already_started") is False and
                     int(vis_log[0].get("delay_ms") or 0) == 0,
                     vis_log)
            # Show More while full status is still slow: core strict subset of full
            page.locator("[data-cog-load-more]").first.click()
            page.wait_for_function("""() => { const vm=window.__adminbotVm||{}; const s=document.querySelector('[data-cog-map]');
              return !!(s && s.getAttribute('data-cog-state')==='ready' && vm.cogMapDetail==='full' && !vm.cognitionGraphLoading); }""",
              timeout=15000)
            page.wait_for_timeout(350)
            cold_full = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
              const g=vm.cognitionGraphData||{}; const nodes=(g.nodes||[]).map(n=>n.id); const edges=(g.edges||[]).map(e=>e.id);
              const fullIds=new Set(nodes), fullEdgeIds=new Set(edges);
              let missN=0, missE=0;
              window.__corePreloadIds.forEach(id=>{ if(!fullIds.has(id)) missN++; });
              window.__corePreloadEdgeIds.forEach(id=>{ if(!fullEdgeIds.has(id)) missE++; });
              const api=(window.__p6.api||[]);
              return {state:s?s.getAttribute('data-cog-state'):null, detail:vm.cogMapDetail||null,
                nodes:nodes.length, edges:edges.length, missingNodes:missN, missingEdges:missE,
                addedNodes:nodes.length-window.__corePreloadIds.size,
                addedEdges:edges.length-window.__corePreloadEdgeIds.size,
                coreMarkers:document.querySelectorAll('[data-cog-core-map]').length,
                loadMore:!!document.querySelector('[data-cog-load-more]'),
                totals:(g.shownOf&&g.shownOf.totals)||null,
                mapCalls:api.filter(x=>x.path==='/api/memory/cognitive-map')
                  .map(x=>({query:x.query||'',status:x.status,done:x.t1!=null,aborted:x.aborted})),
                visScripts:[...document.querySelectorAll('script[src*="/static/vendor/vis-network/vis-network.min.js"]')].length,
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length,
                overflow:document.documentElement.scrollWidth>innerWidth+1};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_r0405_preload_cold_full_1440.jpg"),
                            type="jpeg", quality=80)
            r0405_pre["cold_delayed_status_full"] = cold_full
            ck.check("r0405 preloadfix cold Status Show More: core strict subset of full, additions only, load-more gone, no duplicate vis request",
                     cold_full["state"] == "ready" and cold_full["detail"] == "full" and
                     cold_full["nodes"] > len(cold_core["nodes"]) and cold_full["edges"] > len(cold_core["edges"]) and
                     cold_full["missingNodes"] == 0 and cold_full["missingEdges"] == 0 and
                     cold_full["addedNodes"] > 0 and cold_full["addedEdges"] > 0 and
                     cold_full["coreMarkers"] == 0 and not cold_full["loadMore"] and
                     cold_full["visScripts"] == 1 and len(cold_full["mapCalls"]) == 2 and
                     "detail=core" in cold_full["mapCalls"][0]["query"] and
                     "detail=full" in cold_full["mapCalls"][1]["query"] and
                     cold_full["toasts"] == 0 and not cold_full["overflow"],
                     cold_full)
            state_after_full = get_json(api + "/__test/state")
            vis_after_full = state_after_full.get("vis_log") or []
            r0405_pre["vis_log_after_full"] = vis_after_full
            ck.check("r0405 preloadfix: no additional vis-network request after map/full",
                     len(vis_after_full) == 1, vis_after_full)
            r0405_pre["cold_errors"] = errs[:5]
            ck.check("r0405 preloadfix cold flow: no page errors", not errs, errs[:3])
            ctx.close()

            # 3) vis-network failure -> honest renderer_failed, no canvas, data kept
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"vis_http": 500, "status_delay_ms": 0})
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            boot(page, base, "#/status")
            page.wait_for_function("""() => { const vm=window.__adminbotVm||{}; const s=document.querySelector('[data-cog-map]');
              return !!(vm.cognitionMapVisMissing===true && s && s.getAttribute('data-cog-state')==='renderer_failed'); }""",
              timeout=12000)
            page.wait_for_timeout(250)
            vis_fail = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
              const g=vm.cognitionGraphData||{};
              const api=(window.__p6.api||[]);
              return {state:s?s.getAttribute('data-cog-state'):null,
                canvases:s?s.querySelectorAll('.cognition-graph canvas').length:null,
                text:s?(s.innerText||'').trim().replace(/\\s+/g,' ').slice(0,500):'',
                visMissing:vm.cognitionMapVisMissing===true, nodes:(g.nodes||[]).length,
                edges:(g.edges||[]).length,
                mapCalls:api.filter(x=>x.path==='/api/memory/cognitive-map')
                  .map(x=>({query:x.query||'',status:x.status})),
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length,
                overflow:document.documentElement.scrollWidth>innerWidth+1};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_r0405_vis_failure_1440.jpg"),
                            type="jpeg", quality=80)
            r0405_pre["vis_failure"] = vis_fail
            errs_fail = [e for e in errs if "500" not in e and "Failed to load resource" not in e]
            r0405_pre["vis_failure_errors"] = errs_fail[:5]
            ck.check("r0405 preloadfix vis failure: honest renderer_failed/no canvas/visible message, data core kept, 1 map request, no toast/overflow",
                     vis_fail["state"] == "renderer_failed" and vis_fail["canvases"] == 0 and
                     vis_fail["visMissing"] and vis_fail["nodes"] > 0 and vis_fail["edges"] > 0 and
                     "визуализация недоступна" in vis_fail["text"] and
                     len(vis_fail["mapCalls"]) == 1 and "detail=core" in vis_fail["mapCalls"][0]["query"] and
                     vis_fail["toasts"] == 0 and not vis_fail["overflow"] and not errs_fail,
                     {"ui": vis_fail, "errors": errs_fail[:3], "disabled_console": errs[:3]})
            ctx.close()
            post_json(api + "/__test/fault", {"vis_http": 0, "vis_delay_after_status_ms": 0,
                                              "status_delay_ms": 0})
            report["sections"]["r0405_preloadfix"] = r0405_pre

            # ── 3c. R04-05 live-like core/full subset + load-more (800/2400 full) ──
            post_json(api + "/__test/reset")
            post_json(api + "/__test/fault", {"cog_live_like": True})
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            boot(page, base, "#/status")
            page.wait_for_function("() => { const s=document.querySelector('[data-cog-map]'); return !!(s && s.getAttribute('data-cog-state')==='ready'); }", timeout=30000)
            page.wait_for_timeout(600)
            like_core = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
              const g=vm.cognitionGraphData||{}; const c=s?.querySelector('.cognition-graph'); const r=c?c.getBoundingClientRect():null;
              window.__coreIds = new Set((g.nodes||[]).map(n=>n.id));
              window.__coreEdgeIds = new Set((g.edges||[]).map(e=>e.id));
              return {state:s?.getAttribute('data-cog-state'), detail:vm.cogMapDetail,
                nodes:(g.nodes||[]).length, edges:(g.edges||[]).length,
                coreMarkers:document.querySelectorAll('[data-cog-core-map]').length,
                loadMore:!!document.querySelector('[data-cog-load-more]'),
                totals:(g.shownOf&&g.shownOf.totals)||null,
                canvasH:r?Math.round(r.height):0,
                mapCalls:(window.__p6.api||[]).filter(x=>x.path==='/api/memory/cognitive-map').map(x=>({query:x.query||'',status:x.status})),
                overflow:document.documentElement.scrollWidth>innerWidth+1,
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_map_live_like_core_1440.jpg"), type="jpeg", quality=80)
            page.locator("[data-cog-load-more]").first.click()
            page.wait_for_function("""() => { const vm=window.__adminbotVm||{}; const s=document.querySelector('[data-cog-map]');
              return !!(s && s.getAttribute('data-cog-state')==='ready' && vm.cogMapDetail==='full' && !vm.cognitionGraphLoading); }""", timeout=30000)
            page.wait_for_timeout(500)
            like_full = page.evaluate("""() => { const s=document.querySelector('[data-cog-map]'); const vm=window.__adminbotVm||{};
              const g=vm.cognitionGraphData||{}; const c=s?.querySelector('.cognition-graph'); const r=c?c.getBoundingClientRect():null;
              const nodes=(g.nodes||[]).map(n=>n.id); const edges=(g.edges||[]).map(e=>e.id);
              const fullIds=new Set(nodes), fullEdgeIds=new Set(edges);
              let missN=0, missE=0;
              window.__coreIds.forEach(id=>{ if(!fullIds.has(id)) missN++; });
              window.__coreEdgeIds.forEach(id=>{ if(!fullEdgeIds.has(id)) missE++; });
              return {state:s?.getAttribute('data-cog-state'), detail:vm.cogMapDetail,
                nodes:nodes.length, edges:edges.length,
                missingNodes:missN, missingEdges:missE,
                addedNodes:nodes.length-window.__coreIds.size, addedEdges:edges.length-window.__coreEdgeIds.size,
                coreMarkers:document.querySelectorAll('[data-cog-core-map]').length,
                loadMore:!!document.querySelector('[data-cog-load-more]'),
                totals:(g.shownOf&&g.shownOf.totals)||null,
                canvasH:r?Math.round(r.height):0,
                mapCalls:(window.__p6.api||[]).filter(x=>x.path==='/api/memory/cognitive-map').map(x=>({query:x.query||'',status:x.status})),
                overflow:document.documentElement.scrollWidth>innerWidth+1,
                toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length};
            }""")
            page.screenshot(path=str(out / "shots" / "combined_map_live_like_full_1440.jpg"), type="jpeg", quality=80)
            inter["r0405_live_like"] = {"core": like_core, "full": like_full, "errors": errs[:4]}
            ck.check("r0405 live-like: core=420 subset prefix ready, marker/load-more, totals honest",
                     like_core["state"] == "ready" and like_core["detail"] == "core" and like_core["nodes"] == 420 and
                     0 < like_core["edges"] <= 900 and like_core["coreMarkers"] >= 1 and like_core["loadMore"] and
                     like_core["totals"] == {"nodes": 128323, "edges": 111565} and like_core["canvasH"] > 0 and
                     len(like_core["mapCalls"]) == 1 and "detail=core" in like_core["mapCalls"][0]["query"] and
                     like_core["toasts"] == 0 and not like_core["overflow"], like_core)
            ck.check("r0405 live-like: Show More loads full 800/2400, zero removed, only additions",
                     like_full["state"] == "ready" and like_full["detail"] == "full" and like_full["nodes"] == 800 and
                     like_full["edges"] == 2400 and like_full["missingNodes"] == 0 and like_full["missingEdges"] == 0 and
                     like_full["addedNodes"] > 0 and like_full["addedEdges"] > 0 and like_full["coreMarkers"] == 0 and
                     not like_full["loadMore"] and like_full["totals"] == {"nodes": 128323, "edges": 111565} and
                     len(like_full["mapCalls"]) == 2 and "detail=full" in like_full["mapCalls"][1]["query"] and
                     like_full["toasts"] == 0 and not like_full["overflow"], like_full)
            ck.check("r0405 live-like: no page errors", not errs, errs[:3])
            ctx.close()
            post_json(api + "/__test/fault", {"cog_live_like": False})

            report["sections"]["r0404_livefix"] = r0404
            # ── 4. 20 open/scroll/return cycles + lifecycle counters ──
            post_json(api + "/__test/reset")
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            boot(page, base, "#/status")
            page.wait_for_function("() => !!document.querySelector('.hb-ascii')", timeout=15000)
            page.wait_for_timeout(1200)

            def lifecycle():
                return page.evaluate("""() => { const p=window.__p6||{};
                  let ctxs=0; document.querySelectorAll('canvas').forEach(c=>{ if(c.__p6Ctx) ctxs++; });
                  let globalListeners=0;
                  p.listeners.forEach((v,k)=>{ if(k.startsWith('window:')||k.startsWith('document:')) globalListeners+=v; });
                  const calls=(p.api||[]);
                  return {liveCanvases:document.querySelectorAll('canvas').length,
                    liveCanvasCtx:ctxs, contextsCreatedAll:p.contexts||0, canvasesCreatedAll:p.canvasesCreated||0,
                    globalListeners:globalListeners, rafPending:p.rafPending||0,
                    timeouts:p.timers?.get('timeout')||0, intervals:p.timers?.get('interval')||0,
                    mapCalls:calls.filter(x=>x.path==='/api/memory/cognitive-map').length,
                    summaryCalls:calls.filter(x=>x.path==='/api/status/summary').length,
                    scopeRoots:document.querySelectorAll('.nc-scope-select-effect').length,
                    toasts:[...document.querySelectorAll('.toast')].filter(x=>x.offsetWidth||x.offsetHeight).length};
                }""")
            before = lifecycle()
            cycles = []
            for i in range(20):
                page.evaluate("() => { location.hash = '#/status'; }")
                page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=10000)
                page.wait_for_timeout(180)
                page.evaluate("() => { const m=document.querySelector('main.scroll-area'); if(m) m.scrollTop = 260 + (document.querySelector('main.scroll-area').scrollTop % 400); }")
                page.wait_for_timeout(100)
                page.evaluate("() => { location.hash = '#/modules'; }")
                page.wait_for_timeout(180)
                if i in (0, 9, 19):
                    cycles.append({"cycle": i + 1, "metrics": lifecycle()})
            page.wait_for_timeout(1200)
            after = lifecycle()
            inter["lifecycle"] = {"before": before, "samples": cycles, "after": after, "errors": errs[:5]}
            ck.check("lifecycle 20 cycles: no live canvas/context accumulation", after["liveCanvases"] <= before["liveCanvases"] + 1 and after["liveCanvasCtx"] <= before["liveCanvasCtx"] + 1, {"before": before, "after": after})
            ck.check("lifecycle 20 cycles: no global listener/timer/raf growth", after["globalListeners"] <= before["globalListeners"] + 2 and after["intervals"] <= before["intervals"] + 1 and after["rafPending"] <= before["rafPending"] + 2, {"before": before, "after": after})
            ck.check("lifecycle 20 cycles: no scope roots/toasts and map cache reuse", after["scopeRoots"] == 0 and after["toasts"] == 0 and after["mapCalls"] <= before["mapCalls"] + 2, {"before": before, "after": after})
            ck.check("lifecycle 20 cycles: no page errors", not errs, errs[:3])
            ctx.close()

            # 20 scope open/close cycles (R04-03 lifecycle)
            post_json(api + "/__test/reset")
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page(); errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            boot(page, base, "#/status")
            page.wait_for_timeout(800)
            root_samples = []
            for i in range(20):
                page.evaluate("() => { const t=document.querySelector('.scope-trigger'); if(t) t.click(); }")
                page.wait_for_timeout(160)
                roots = page.evaluate("() => document.querySelectorAll('.nc-scope-select-effect').length")
                page.evaluate("() => { const inp=document.querySelector('#scope-panel input'); if (inp) { inp.focus(); inp.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true})); } else { const t=document.querySelector('.scope-trigger'); if(t) t.click(); } }")
                try:
                    page.wait_for_function("() => document.querySelectorAll('.nc-scope-select-effect').length===0 && !document.querySelector('#scope-panel')", timeout=2500)
                except Exception:
                    pass
                roots_after = page.evaluate("() => document.querySelectorAll('.nc-scope-select-effect').length")
                root_samples.append({"cycle": i + 1, "open": roots, "closed": roots_after})
            page.wait_for_timeout(300)
            scope_life = page.evaluate("""() => ({roots:document.querySelectorAll('.nc-scope-select-effect').length,
              canvases:document.querySelectorAll('canvas').length,
              lists:document.querySelectorAll('[role="listbox"]').length,
              panel:!!document.querySelector('#scope-panel')})""")
            inter["scope_lifecycle"] = {"samples": root_samples, "final": scope_life, "errors": errs[:5]}
            ck.check("scope 20 open/close cycles: single root, closed clean, no leaks", all(s["open"] <= 1 and s["closed"] == 0 for s in root_samples) and scope_life["roots"] == 0 and not scope_life["panel"] and not errs, {"final": scope_life, "errors": errs[:3]})
            ctx.close()

            report["sections"]["interactions"] = inter
            browser.close()
    except Exception as exc:
        import traceback
        fatal = traceback.format_exc()
        report["fatal"] = fatal
        ck.ok = False
        print(fatal, file=sys.stderr)
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            srv.kill()
    report["sections"].setdefault("interactions", {})
    report["ok"] = ck.ok and fatal is None
    report["checks_total"] = len(ck.checks)
    report["checks_passed"] = sum(1 for c in ck.checks if c["pass"])
    report["checks_failed"] = [c for c in ck.checks if not c["pass"]]
    (out / "raw" / "combined_probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({"ok": report["ok"], "passed": report["checks_passed"], "total": report["checks_total"],
                      "failed": report["checks_failed"][:12]}, ensure_ascii=False, indent=1))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
