#!/usr/bin/env python3
"""ADMIN-UI-R2-CORRECTIVE-03 candidate evidence probe.

Runs the real web/ worktree through the loopback fixture (no production, no
external effects) in headless Chromium/SwiftShader and records DOM/canvas/
phase/frame measurements + compact JPEG screenshots for R03-01..R03-05.
R03-06 live Telegram / production is explicitly NOT_VERIFIED when candidate
is not deployed; this probe never touches Telegram or production.
"""
import argparse
import base64
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-03-8c8486e36e3d-9d15a463')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-03/evidence'
PORT = 9475
BASE = f'http://127.0.0.1:{PORT}/web/'
API = f'http://127.0.0.1:{PORT}'
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
HOOK = """(() => {
  window.__probe = { snapshotCalls: 0, decrypt: [], comps: [], glCreated: 0, glLost: 0 };
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    const ctx = orig.call(this, type, opts);
    if (ctx && type === 'webgl2' && !ctx.__probeTracked) {
      ctx.__probeTracked = true;
      window.__probe.glCreated++;
      try {
        const ext = ctx.getExtension('WEBGL_lose_context');
        if (ext && !ext.__probeWrapped) {
          ext.__probeWrapped = true;
          const ol = ext.loseContext.bind(ext);
          let done = false;
          ext.loseContext = function() {
            if (!done) { done = true; window.__probe.glLost++; }
            return ol();
          };
        }
      } catch (e) {}
    }
    return ctx;
  };
  window.__probe.listeners = { window: {}, document: {} };
  window.__probe.rafPending = 0;
  (function trackListeners() {
    function wrap(t, key) {
      if (!t || typeof t.addEventListener !== 'function') return;
      var counts = window.__probe.listeners[key];
      var add = t.addEventListener, rem = t.removeEventListener;
      t.addEventListener = function(type) {
        counts[type] = (counts[type] || 0) + 1;
        return add.apply(this, arguments);
      };
      t.removeEventListener = function(type) {
        if (counts[type] > 0) counts[type]--;
        return rem.apply(this, arguments);
      };
    }
    try { wrap(window, 'window'); wrap(document, 'document'); } catch (e) {}
    try {
      var origRaf = window.requestAnimationFrame.bind(window);
      var origCaf = window.cancelAnimationFrame.bind(window);
      var pending = new Map();
      window.requestAnimationFrame = function(cb) {
        var id = origRaf(function(ts) {
          if (pending.delete(id)) window.__probe.rafPending = Math.max(0, window.__probe.rafPending - 1);
          return cb(ts);
        });
        pending.set(id, cb);
        window.__probe.rafPending++;
        return id;
      };
      window.cancelAnimationFrame = function(id) {
        if (pending.delete(id)) window.__probe.rafPending = Math.max(0, window.__probe.rafPending - 1);
        return origCaf(id);
      };
    } catch (e) {}
  })();
  window.__perf = { long: [], frames: [], stop: false };
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) window.__perf.long.push({ start: Math.round(e.startTime), dur: Math.round(e.duration) });
    }).observe({ entryTypes: ['longtask'] });
  } catch (e) {}
})();"""


def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        return urllib.request.urlopen(req, timeout=8).read().decode()
    except Exception as e:
        return str(e)


def reset():
    return post('/__test/reset', {})


def fault(**kw):
    return post('/__test/fault', kw)


def shot(page, name, locator=None, quality=78):
    path = EV / 'shots' / name
    try:
        if locator is not None:
            locator.screenshot(path=str(path), type='jpeg', quality=quality)
        else:
            page.screenshot(path=str(path), type='jpeg', quality=quality)
        return str(path)
    except Exception as e:
        return f'ERROR: {e}'


def boot(page, route=''):
    page.goto(BASE + route, wait_until='domcontentloaded')
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=25000)
    page.wait_for_timeout(3200)


def hb_metrics(page):
    return page.evaluate("""() => {
      const pre = document.querySelector('.hb-ascii');
      const wrap = document.querySelector('.hb-wrap--ascii');
      const seg = document.querySelector('[data-status-seg="heartbeat"]');
      if (!pre) return null;
      const rows = (pre.textContent || '').split('\\n');
      const leftCols = rows.length > 15 ? rows[0].length : 46;
      const split = rows.length > 15 ? rows[0].length : 46;
      const waveChars = /[─│╭╮╰╯╷┴]/;
      let leftInk = 0, waveInk = 0, rightInk = 0, digitBlocks = 0;
      rows.forEach((line, idx) => {
        for (let i = 0; i < Math.min(split, line.length); i++) {
          const ch = line[i];
          if (ch && ch !== ' ' && ch !== '·') { leftInk++; if (waveChars.test(ch)) waveInk++; }
        }
        for (let i = split; i < line.length; i++) {
          const ch = line[i];
          if (ch && ch !== ' ') { rightInk++; if (ch === '█') digitBlocks++; }
        }
      });
      const e = NeuralASCII.coordinator.entries().find(x => x.name === 'heartbeat');
      const pr = pre.getBoundingClientRect();
      const wr = wrap ? wrap.getBoundingClientRect() : null;
      const sr = seg ? seg.getBoundingClientRect() : null;
      return {
        t: e ? e.t : null, rows: rows.length, cols: Math.max(...rows.map(l => l.length)),
        leftInk, waveInk, rightInk, digitBlocks,
        compact: rows.length > 15,
        fits: pre.scrollWidth <= pre.clientWidth + 1,
        preW: Math.round(pr.width), wrapW: wr ? Math.round(wr.width) : null,
        segW: sr ? Math.round(sr.width) : null,
        state: wrap ? String(wrap.className) : null,
        preText: pre.textContent,
        coord: e ? { name: e.name, fps: e.fps, t: e.t, visible: e.visible } : null
      };
    }""")


def bar_inventory(page):
    return page.evaluate("""() => {
      const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
      const bars = [...document.querySelectorAll('.nc-ascii.nc-progress, [role="progressbar"]')]
        .filter(vis).map((e) => {
          const r = e.getBoundingClientRect();
          return { tag: e.tagName, cls: String(e.className).slice(0, 70),
                   role: e.getAttribute('role'), state: e.getAttribute('data-state'),
                   text: (e.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 130),
                   sw: e.scrollWidth, cw: e.clientWidth, w: Math.round(r.width), h: Math.round(r.height) };
        });
      const legacy = [...document.querySelectorAll('.progress, .ctl-progress__track')].filter(vis).length;
      const legacyDom = document.querySelectorAll('.progress, .ctl-progress__track').length;
      const gauges = [...document.querySelectorAll('.nc-gauge-details, [data-neural-gauge], .nc-ascii-recipe')]
        .filter(vis).map((e) => ({ cls: String(e.className).slice(0, 60), text: (e.innerText || '').trim().slice(0, 60) }));
      return { bars, legacyVisible: legacy, legacyDom, gauges,
               overflowX: document.documentElement.scrollWidth > window.innerWidth + 2 };
    }""")


def overlay_stats(page, sel=None):
    return page.evaluate("""(sel) => {
      const out = document.querySelector('.nc-scroll-overlay');
      if (!out) return null;
      const r = out.getBoundingClientRect();
      const w = Math.max(2, Math.min(480, Math.round(r.width || 2)));
      const h = Math.max(2, Math.min(360, Math.round(r.height || 2)));
      const c = document.createElement('canvas');
      c.width = w; c.height = h;
      const ctx = c.getContext('2d');
      let stats = null;
      try {
        ctx.drawImage(out, 0, 0, w, h);
        const d = ctx.getImageData(0, 0, w, h).data;
        let any = 0, bright = 0, regionAny = 0, regionBright = 0, regionN = 0;
        const reg = sel ? document.querySelector(sel) : null;
        const rr = reg ? reg.getBoundingClientRect() : null;
        const sx = w / Math.max(1, r.width), sy = h / Math.max(1, r.height);
        for (let y = 0; y < h; y++) {
          for (let x = 0; x < w; x++) {
            const a = d[(y * w + x) * 4 + 3];
            if (a > 10) any++;
            if (a > 110) bright++;
            if (rr) {
              const px = x / sx + r.left, py = y / sy + r.top;
              if (px >= rr.left - 2 && px <= rr.right + 2 &&
                  py >= rr.top - 2 && py <= rr.bottom + 2) {
                regionN++;
                if (a > 10) regionAny++;
                if (a > 110) regionBright++;
              }
            }
          }
        }
        const n = w * h;
        stats = {
          anyPct: +(any / n * 100).toFixed(2),
          brightPct: +(bright / n * 100).toFixed(2),
          regionPct: regionN ? +(regionAny / regionN * 100).toFixed(2) : null,
          regionBrightPct: regionN ? +(regionBright / regionN * 100).toFixed(2) : null,
          regionPixels: regionN
        };
      } catch (e) { stats = { error: String(e) }; }
      return {
        vis: out.style.visibility, clip: out.style.clipPath,
        rect: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)],
        stats: stats
      };
    }""", sel)


def wait_real_snapshots(page, min_real=1, timeout=12000):
    try:
        page.wait_for_function("""(minReal) => {
          const sc = NeuralScene.current;
          if (!sc || !sc._scrollCache || !sc._scrollSnapshotEls) return false;
          let real = 0;
          sc._scrollCache.forEach((v, k) => { if (sc._scrollSnapshotEls.has(k)) real++; });
          return real >= minReal;
        }""", arg=min_real, timeout=timeout)
        return True
    except Exception:
        return False


def wait_real_for(page, sel, timeout=15000):
    try:
        page.wait_for_function("""(sel) => {
          const sc = NeuralScene.current;
          if (!sc || !sc._scrollCache || !sc._scrollSnapshotEls) return false;
          const el = document.querySelector(sel);
          if (!el) return false;
          return sc._scrollCache.has(el) && sc._scrollSnapshotEls.has(el);
        }""", arg=sel, timeout=timeout)
        return True
    except Exception:
        return False


def scroll_state(page):
    return page.evaluate("""() => {
      const sc = NeuralScene.current;
      const out = document.querySelector('.nc-scroll-overlay');
      const main = document.querySelector('main.scroll-area');
      const cache = [];
      if (sc && sc._scrollCache) sc._scrollCache.forEach((v, k) => {
        cache.push({ cls: String(k.className || '').slice(0, 40), w: v.width, h: v.height,
                     real: !!(sc._scrollSnapshotEls && sc._scrollSnapshotEls.has(k)) });
      });
      const blocks = (sc && sc._scrollBlocks || []).map(b => String((b.el && b.el.className) || '').slice(0, 40));
      return {
        top: main ? Math.round(main.scrollTop) : null,
        scrollHeight: main ? main.scrollHeight : null,
        clientHeight: main ? main.clientHeight : null,
        vis: out ? out.style.visibility : null,
        clip: out ? out.style.clipPath : null,
        cacheSize: sc && sc._scrollCache ? sc._scrollCache.size : null,
        cachePixels: sc && sc._scrollCachePixels != null ? sc._scrollCachePixels : null,
        realCount: cache.filter(x => x.real).length,
        cache: cache.slice(0, 14), blocks: blocks.slice(0, 16),
        pendingPrewarm: !!(sc && sc._scrollCaptureTimer),
        snapshotBusy: !!(sc && sc._scrollCapturing),
        settling: !!(sc && sc._scrollSettling)
      };
    }""")


def life_stats(page):
    return page.evaluate("""() => {
      const sc = NeuralScene.current;
      const st = sc && sc.getStats ? sc.getStats() : {};
      return {
        listeners: JSON.parse(JSON.stringify(window.__probe.listeners)),
        rafPending: window.__probe.rafPending,
        glCreated: window.__probe.glCreated, glLost: window.__probe.glLost,
        glActive: window.__probe.glCreated - window.__probe.glLost,
        canvases: document.querySelectorAll('canvas').length,
        overlays: document.querySelectorAll('.nc-vendor-overlay').length,
        revealItems: sc ? sc.vendor.revealItems.length : null,
        scrollEngine: !!(sc && sc.vendor.scrollEngine),
        vhs: !!(sc && sc.vendor.vhs),
        autoMode: st.autoMode, effective: st.effective, budget: st.budget
      };
    }""")


def save_decrypt_frames(frames, prefix):
    if not frames:
        return []
    sizes = [len(x[2]) for x in frames]
    n = len(frames)
    base = sizes[0] if sizes else 0
    change = 0
    for i in range(1, n):
        if abs(sizes[i] - base) > max(2500, base * 0.05):
            change = i
            break
    tail = list(range(change, n)) or list(range(n))
    cipher = max(tail, key=lambda i: sizes[i])
    picks = []
    for pi in (cipher, min(n - 1, cipher + 2), n - 1):
        if pi not in picks:
            picks.append(pi)
    for idx, pi in enumerate(picks):
        (EV / 'frames' / f'{prefix}_{idx}.jpg').write_bytes(frames[pi][2])
    return [{'index': pi, 'bytes': sizes[pi]} for pi in picks]


def gather_screencast(page, setup, wait_ms, max_keep=8):
    cdp = page.context.new_cdp_session(page)
    frames = []

    def on_frame(ev):
        try:
            frames.append((len(frames), ev.get('metadata', {}).get('timestamp'), base64.b64decode(ev['data'])))
        except Exception:
            pass
        try:
            cdp.send('Page.screencastFrameAck', {'sessionId': ev['sessionId']})
        except Exception:
            pass

    cdp.on('Page.screencastFrame', on_frame)
    cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': 74, 'maxWidth': 1440,
                                      'maxHeight': 900, 'everyNthFrame': 1})
    setup()
    page.wait_for_timeout(wait_ms)
    try:
        cdp.send('Page.stopScreencast')
    except Exception:
        pass
    return frames


def main():
    global PORT, BASE, API
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=PORT)
    args = ap.parse_args()
    PORT = args.port
    BASE = f'http://127.0.0.1:{PORT}/web/'
    API = f'http://127.0.0.1:{PORT}'
    for d in ('shots', 'frames', 'raw'):
        (EV / d).mkdir(parents=True, exist_ok=True)
    # Capture provenance/cleanliness BEFORE removing prior screenshots so the
    # report truthfully records the clean run HEAD.
    report = {
        'probe': 'ADMIN-UI-R2-CORRECTIVE-03 candidate',
        'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'viewport': {'width': 1440, 'height': 900},
        'base_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=str(ROOT), text=True).strip(),
        'product_commit': subprocess.check_output(['git', 'log', '-1', '--format=%H', '--', 'web', 'tests'], cwd=str(ROOT), text=True).strip(),
        'worktree_status': subprocess.check_output(['git', 'status', '--short'], cwd=str(ROOT), text=True).splitlines(),
    }
    for p in list((EV / 'shots').glob('*.jpg')) + list((EV / 'frames').glob('*.jpg')):
        p.unlink()
    srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                           stdout=open('/tmp/opencode/fixture_candidate.log', 'w'), stderr=subprocess.STDOUT)
    time.sleep(1.2)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
            report['environment'] = {
                'browser': browser.version,
                'gl': None,
            }
            # ── environment ───────────────────────────────────────────────
            envctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            envctx.add_init_script(HOOK)
            envpg = envctx.new_page()
            envpg.goto(BASE, wait_until='domcontentloaded')
            envpg.wait_for_timeout(400)
            report['environment']['gl'] = envpg.evaluate("""() => {
              const c = document.createElement('canvas');
              const gl = c.getContext('webgl2');
              if (!gl) return null;
              const ext = gl.getExtension('WEBGL_debug_renderer_info');
              return { vendor: ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR),
                       renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
                       ua: navigator.userAgent, dpr: window.devicePixelRatio };
            }""")
            envctx.close()

            # ══ R03-01 / R03-02: Status, heartbeat, bars, states ══════════
            reset()
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            ctx.add_init_script(HOOK)
            page = ctx.new_page()
            errs = []
            page.on('pageerror', lambda e: errs.append(str(e)))
            boot(page)

            # heartbeat stable sequence
            page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
            page.wait_for_timeout(600)
            hb_frames = []
            for i in range(6):
                m = hb_metrics(page)
                hb_frames.append({
                    't': m['t'], 'rows': m['rows'], 'cols': m['cols'], 'leftInk': m['leftInk'],
                    'waveInk': m['waveInk'], 'rightInk': m['rightInk'], 'digitBlocks': m['digitBlocks'],
                    'textHash': hash(m['preText'])
                })
                if i < 5:
                    page.wait_for_timeout(360)
            page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
            shot(page, 'r0301_heartbeat_1440.jpg', page.locator('[data-status-seg="heartbeat"]'))
            page.locator('[data-status-health]').scroll_into_view_if_needed()
            page.wait_for_timeout(200)
            shot(page, 'r0301_health_block_1440.jpg', page.locator('[data-status-health]'))
            report['r0301'] = {'frames': hb_frames, 'initial': hb_metrics(page)}

            # poll phase continuity (real refresh button)
            t_before = hb_metrics(page)['t']
            page.locator('.nc-home-summary__actions button').scroll_into_view_if_needed()
            page.locator('.nc-home-summary__actions button').click()
            page.wait_for_timeout(600)
            after_refresh = hb_metrics(page)
            report['r0301']['poll_phase'] = {
                'before': t_before, 'after': after_refresh['t'],
                'delta': (after_refresh['t'] - t_before) if t_before is not None else None,
                'leftInk': after_refresh['leftInk'], 'value': page.evaluate("() => window.__adminbotVm && window.__adminbotVm.heartbeatAsciiOpts.value"),
            }

            # scroll away and back
            page.locator('.nc-home-summary').scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            page.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop = m.scrollHeight; }")
            page.wait_for_timeout(600)
            page.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop = 0; }")
            page.wait_for_timeout(400)
            page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
            page.wait_for_timeout(700)
            back = hb_metrics(page)
            report['r0301']['scroll_return'] = {
                't': back['t'], 'deltaFromAfterRefresh': (back['t'] - after_refresh['t']),
                'leftInk': back['leftInk'], 'waveInk': back['waveInk'], 'fits': back['fits']
            }

            # resize 1440 -> 1280 -> 1440
            t_r0 = back['t']
            page.set_viewport_size({'width': 1280, 'height': 900})
            page.wait_for_timeout(650)
            r1280 = hb_metrics(page)
            shot(page, 'r0301_heartbeat_1280.jpg', page.locator('[data-status-seg="heartbeat"]'))
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.wait_for_timeout(650)
            r1440 = hb_metrics(page)
            report['r0301']['resize'] = {
                'before': t_r0, 'at1280': {'t': r1280['t'], 'compact': r1280['compact'],
                                           'cols': r1280['cols'], 'fits': r1280['fits'], 'leftInk': r1280['leftInk']},
                'back1440': {'t': r1440['t'], 'compact': r1440['compact'], 'cols': r1440['cols'],
                             'fits': r1440['fits'], 'leftInk': r1440['leftInk']}
            }

            # scope switch (real scope panel)
            scope_res = {'attempted': False}
            try:
                page.locator('.scope-trigger').first.click()
                page.wait_for_timeout(250)
                scope_res['attempted'] = True
                scope_res['options'] = page.evaluate("() => [...document.querySelectorAll('.scope-option')].map(e => (e.innerText||'').trim().slice(0,50))")
                t_pre_scope = hb_metrics(page)['t']
                opts = page.locator('.scope-option')
                picked = None
                for i in range(opts.count()):
                    txt = (opts.nth(i).inner_text() or '').strip()
                    if txt and 'Весь бот' not in txt and 'Global' not in txt and 'Глобал' not in txt:
                        picked = (i, txt)
                        break
                if picked:
                    opts.nth(picked[0]).click()
                    page.wait_for_timeout(900)
                    page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
                    page.wait_for_timeout(300)
                    hb_scope = hb_metrics(page)
                    scope_res.update({'picked': picked[1], 'beforeT': t_pre_scope, 'afterT': hb_scope['t'],
                                      'delta': hb_scope['t'] - t_pre_scope, 'leftInk': hb_scope['leftInk'],
                                      'activeChatId': page.evaluate("() => window.__adminbotVm && window.__adminbotVm.activeChatId")})
                    # switch back to global
                    page.locator('.scope-trigger').first.click()
                    page.wait_for_timeout(200)
                    first = page.locator('.scope-option').first
                    first.click()
                    page.wait_for_timeout(700)
                else:
                    scope_res['error'] = 'no non-global option'
            except Exception as e:
                scope_res['error'] = str(e)[:200]
            report['r0301']['scope'] = scope_res

            # tooltip open/close semantics
            page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            wrap = page.locator('.hb-wrap--ascii')
            box = wrap.bounding_box()
            page.mouse.move(box['x'] + box['width'] * 0.4, box['y'] + box['height'] * 0.5)
            page.wait_for_timeout(220)
            tip_open = page.evaluate("""() => {
              const tip = document.querySelector('#hb-tip');
              const pre = document.querySelector('.hb-ascii');
              if (!tip) return { open: false };
              const tr = tip.getBoundingClientRect(), pr = pre.getBoundingClientRect(), wr = document.querySelector('.hb-wrap--ascii').getBoundingClientRect();
              return { open: true, text: (tip.innerText || '').trim().replace(/\\s+/g, ' '),
                       overlapTrace: !(tr.top >= pr.bottom - 1 || tr.bottom <= pr.top + 1 || tr.left >= pr.right || tr.right <= pr.left),
                       belowWrap: tr.top >= wr.top, tipTop: Math.round(tr.top), preBottom: Math.round(pr.bottom),
                       ariaRole: tip.getAttribute('role'), z: getComputedStyle(tip).zIndex };
            }""")
            shot(page, 'r0301_heartbeat_tooltip_1440.jpg', page.locator('[data-status-seg="heartbeat"]'))
            page.mouse.move(1200, 80)
            page.wait_for_timeout(200)
            tip_closed = page.evaluate("() => !document.querySelector('#hb-tip')")
            wrap.focus()
            page.keyboard.press('Enter')
            page.wait_for_timeout(120)
            tip_kbd = page.evaluate("() => !!document.querySelector('#hb-tip')")
            page.keyboard.press('Escape')
            page.wait_for_timeout(120)
            tip_esc = page.evaluate("() => !document.querySelector('#hb-tip')")
            page.mouse.move(900, 200)
            report['r0301']['tooltip'] = {'open': tip_open, 'closedOnLeave': tip_closed,
                                           'openOnEnter': tip_kbd, 'closedOnEscape': tip_esc}

            # stale -> honest static + recovery
            fault(status_stale=True)
            page.locator('.nc-home-summary__actions button').scroll_into_view_if_needed()
            page.locator('.nc-home-summary__actions button').click()
            page.wait_for_timeout(900)
            page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            stale = hb_metrics(page)
            stale_hb_state = page.evaluate("() => window.__adminbotVm && window.__adminbotVm.hbState")
            shot(page, 'r0301_stale_1440.jpg', page.locator('[data-status-health]'))
            fault(status_stale=False)
            page.locator('.nc-home-summary__actions button').click()
            page.wait_for_timeout(1000)
            recovered = hb_metrics(page)
            report['r0301']['stale'] = {
                'staleState': stale['state'], 'staleHbState': stale_hb_state,
                'staleWaveInk': stale['waveInk'],
                'staleDash': '—' in stale['preText'], 'staleLeftInk': stale['leftInk'],
                'recoveredState': recovered['state'], 'recoveredWaveInk': recovered['waveInk'],
                'recoveredLeftInk': recovered['leftInk'], 'phaseDelta': recovered['t'] - stale['t']
            }
            # disabled (honest static)
            fault(status_bot_state='stopped')
            page.locator('.nc-home-summary__actions button').click()
            page.wait_for_timeout(950)
            disabled = hb_metrics(page)
            report['r0301']['disabled'] = {
                'state': page.evaluate("() => window.__adminbotVm && window.__adminbotVm.hbState"),
                'wrapClass': disabled['state'], 'waveInk': disabled['waveInk'], 'leftInk': disabled['leftInk'],
                'dash': '—' in disabled['preText'] or disabled['digitBlocks'] > 0
            }
            fault(status_bot_state='')
            # error HTTP 503 + retry (fresh page: status error card, no fake data)
            fault(status_http=503, summary_http=503)
            errctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            errctx.add_init_script(HOOK)
            errpage = errctx.new_page()
            errpage.goto(BASE, wait_until='domcontentloaded')
            errpage.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)
            try:
                errpage.wait_for_function("() => document.querySelectorAll('.nc-decrypt-overlay').length === 0", timeout=8000)
            except Exception:
                pass
            errpage.wait_for_timeout(350)
            err_state = errpage.evaluate("""() => {
              const card = document.querySelector('[data-status-error]');
              const btn = document.querySelector('[data-status-error-retry]');
              const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
              return { errorVisible: vis(card),
                       errorText: card ? (card.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 180) : '',
                       retry: vis(btn), retryText: btn ? btn.innerText.trim() : '',
                       hbState: window.__adminbotVm && window.__adminbotVm.hbState,
                       statusData: !!(window.__adminbotVm && window.__adminbotVm.statusData),
                       heartBlock: vis(document.querySelector('.hb-ascii')) };
            }""")
            shot(errpage, 'r0301_error_1440.jpg')
            fault(status_http=0, summary_http=0)
            if errpage.locator('[data-status-error-retry]').count():
                errpage.locator('[data-status-error-retry]').click()
                errpage.wait_for_timeout(1300)
            retry_state = errpage.evaluate("""() => {
              const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
              return { errorVisible: vis(document.querySelector('[data-status-error]')),
                       hbState: window.__adminbotVm && window.__adminbotVm.hbState,
                       statusData: !!(window.__adminbotVm && window.__adminbotVm.statusData),
                       heartBlock: vis(document.querySelector('.hb-ascii')) };
            }""")
            report['r0301']['error'] = {'observed': err_state, 'afterRetry': retry_state}
            errctx.close()

            # R03-02 inventories (desktop)
            page.locator('.nc-home-summary').scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            shot(page, 'r0302_status_overview_1440.jpg')
            page.locator('[data-status-seg="server"]').scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            shot(page, 'r0302_status_health_1440.jpg', page.locator('[data-status-health]'))
            shot(page, 'r0302_server_1440.jpg', page.locator('[data-status-seg="server"]'))
            shot(page, 'r0302_server_full_1440.jpg')
            report['r0302'] = {
                'status_overview': bar_inventory(page),
                'server_block': page.evaluate("""() => {
                  const seg = document.querySelector('[data-status-seg="server"]');
                  if (!seg) return null;
                  const pre = seg.querySelector('.status-server__bars');
                  return { text: (seg.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 300),
                           preText: pre ? pre.textContent : '',
                           preRows: pre ? pre.textContent.split('\\n').length : 0,
                           preFits: pre ? pre.scrollWidth <= pre.clientWidth + 1 : null,
                           preSW: pre ? pre.scrollWidth : null, preCW: pre ? pre.clientWidth : null,
                           legacy: seg.querySelectorAll('.progress, .ctl-progress__track').length,
                           gauge: seg.querySelectorAll('.nc-gauge-details, [data-neural-gauge]').length,
                           uptimeText: (seg.querySelector('[data-status-uptime]')?.innerText || '').replace(/\\s+/g, ' ').trim() };
                }"""),
                'status_budgets': None,
            }
            # R03-02 over-limit: raw visible values + consistent aria/disk alert.
            fault(server_cpu_percent=123.4, server_mem_percent=130, server_disk_percent=120)
            page.locator('.nc-home-summary__actions button').scroll_into_view_if_needed()
            page.locator('.nc-home-summary__actions button').click()
            page.wait_for_timeout(1200)
            page.locator('[data-status-seg="server"]').scroll_into_view_if_needed()
            page.wait_for_timeout(250)
            shot(page, 'r0302_state_overlimit_server_1440.jpg', page.locator('[data-status-seg="server"]'))
            report['r0302']['overlimit'] = page.evaluate("""() => {
              const seg = document.querySelector('[data-status-seg="server"]');
              const pre = seg && seg.querySelector('.status-server__bars');
              const alert = document.querySelector('[data-disk-alert]');
              const rows = pre ? pre.textContent.split('\\n') : [];
              return { preText: pre ? pre.textContent : null, rows,
                       aria: pre ? pre.getAttribute('aria-label') : null,
                       diskLevel: alert ? alert.getAttribute('data-disk-alert') : null,
                       diskText: alert ? (alert.innerText || '').replace(/\\s+/g, ' ').trim() : null,
                       rowValues: rows.map(r => (r.match(/(\\d+(?:\\.\\d+)?%)/g) || [])),
                       preFits: pre ? pre.scrollWidth <= pre.clientWidth + 1 : null,
                       statusSys: window.__adminbotVm ? {
                         cpu: window.__adminbotVm.statusSys.cpu,
                         mem: window.__adminbotVm.statusSys.mem,
                         disk: window.__adminbotVm.statusSys.disk } : null };
            }""")
            fault(server_cpu_percent=23.4, server_mem_percent=61, server_disk_percent=51)
            # R03-02 missing telemetry: visible labels + named aria.
            fault(server_missing=True)
            page.locator('.nc-home-summary__actions button').scroll_into_view_if_needed()
            page.locator('.nc-home-summary__actions button').click()
            page.wait_for_timeout(1200)
            page.locator('[data-status-seg="server"]').scroll_into_view_if_needed()
            page.wait_for_timeout(250)
            shot(page, 'r0302_state_missing_server_1440.jpg', page.locator('[data-status-seg="server"]'))
            report['r0302']['missing'] = page.evaluate("""() => {
              const seg = document.querySelector('[data-status-seg="server"]');
              const pre = seg && seg.querySelector('.status-server__bars');
              return { preText: pre ? pre.textContent : null,
                       aria: pre ? pre.getAttribute('aria-label') : null,
                       diskText: (document.querySelector('.status-disk')?.innerText || '').replace(/\\s+/g, ' ').trim(),
                       hasCpu: !!(pre && /CPU/.test(pre.getAttribute('aria-label') || '')),
                       hasRam: !!(pre && /RAM/.test(pre.getAttribute('aria-label') || '')),
                       hasDisk: !!(pre && /Диск/.test(pre.getAttribute('aria-label') || '')) };
            }""")
            fault(server_missing=False)
            page.locator('.nc-home-summary__actions button').scroll_into_view_if_needed()
            page.locator('.nc-home-summary__actions button').click()
            page.wait_for_timeout(1000)
            # lower budgets/uptime detail
            try:
                page.locator('.status-budgets').scroll_into_view_if_needed()
                page.wait_for_timeout(300)
                shot(page, 'r0302_status_budgets_1440.jpg', page.locator('.status-budgets'))
                report['r0302']['status_budgets'] = bar_inventory(page)
            except Exception as e:
                report['r0302']['status_budgets'] = {'error': str(e)[:120]}

            # loading state with delayed summary/status (separate page)
            reset()
            fault(summary_delay_ms=15000, status_delay_ms=15000)
            # Reduced-motion context: the loading panel is a static UI state;
            # disabling the route transition lets us capture the initial
            # "Получаем состояние…" frame before the 3s delayed timer.
            lctx = browser.new_context(viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
            lctx.add_init_script(HOOK)
            lpage = lctx.new_page()
            lpage.goto(BASE, wait_until='domcontentloaded')
            lpage.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)
            lpage.wait_for_timeout(350)
            load_initial = lpage.evaluate("""() => {
              const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
              const texts = [...document.querySelectorAll('.nc-home-summary *')].filter(e => e.children.length === 0 && vis(e) && (e.textContent||'').trim())
                .map(e => (e.textContent || '').trim());
              const spinners = [...document.querySelectorAll('.nc-home-summary .nc-ascii-recipe, .nc-home-summary .spinner, .ctl-loading .nc-ascii-recipe')].filter(vis).length;
              const asciiSpinners = [...document.querySelectorAll('.nc-ascii-spinner')].filter(vis).length;
              const waitSpinner = [...document.querySelectorAll('.nc-wait .nc-ascii-recipe, .nc-wait .nc-ascii-spinner, .nc-wait spinner')].filter(vis).length;
              return { texts: [...new Set(texts)].slice(0, 20), spinners, asciiSpinners, waitSpinner,
                       statusCardSpinners: [...document.querySelectorAll('[data-key-strip] .nc-ascii-spinner, [data-random-source] .nc-ascii-spinner, [data-quantum-ritm] .nc-ascii-spinner')].filter(vis).length,
                       keyRows: document.querySelectorAll('[data-key-strip-rows]').length,
                       randomAbsent: (document.querySelector('[data-random-source-absent]')?.textContent || '').trim(),
                       quantumAbsent: (document.querySelector('[data-quantum-ritm-absent]')?.textContent || '').trim(),
                       refreshMarker: vis(document.querySelector('.nc-refresh-marker')),
                       skeleton: document.querySelectorAll('.nc-skeleton, .nc-kpis--placeholder').length,
                       waitText: (document.querySelector('.nc-wait__text') || {}).textContent || '' };
            }""")
            shot(lpage, 'r0302_loading_initial_1440.jpg')
            try:
                lpage.wait_for_function("() => { const e=document.querySelector('.nc-wait__text'); return e && e.textContent.indexOf('задерживается') >= 0; }", timeout=7000)
            except Exception:
                pass
            lpage.wait_for_timeout(150)
            load_delayed = lpage.evaluate("""() => {
              const el = document.querySelector('.nc-wait__text');
              const vis = (e) => { if (!e) return false; const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
              return { waitText: el ? el.textContent.trim() : '',
                       spinners: [...document.querySelectorAll('.nc-home-summary .nc-ascii-recipe')].filter(vis).length,
                       asciiSpinners: [...document.querySelectorAll('.nc-ascii-spinner')].filter(vis).length,
                       waitSpinner: [...document.querySelectorAll('.nc-wait .nc-ascii-recipe, .nc-wait .nc-ascii-spinner')].filter(vis).length,
                       statusCardSpinners: [...document.querySelectorAll('[data-key-strip] .nc-ascii-spinner, [data-random-source] .nc-ascii-spinner, [data-quantum-ritm] .nc-ascii-spinner')].filter(vis).length,
                       summary: !!(window.__adminbotVm && window.__adminbotVm.statusData),
                       error: !!(window.__adminbotVm && window.__adminbotVm.statusError),
                       detailError: (window.__adminbotVm && window.__adminbotVm.statusDetailError) || '' };
            }""")
            shot(lpage, 'r0302_loading_delayed_1440.jpg')
            report['r0302']['loading'] = {'initial': load_initial, 'delayed': load_delayed,
                'captureContext': 'reduced-motion (static loading state; avoids route decrypt overlay over the waiting panel)'}
            lctx.close()
            reset()

            # other screens inventory (same page)
            routes = [('#/ai', 'ai'), ('#/memory', 'memory'), ('#/oversight', 'analytics'),
                      ('#/modules', 'modules'), ('#/shop', 'shop'), ('#/access', 'access'),
                      ('#/permsoc', 'permsoc'), ('#/how', 'help')]
            screen_inv = {}
            for route, name in routes:
                page.evaluate("(h) => { location.hash = h; }", route)
                page.wait_for_timeout(1500)
                inv = bar_inventory(page)
                screen_inv[name] = inv
                if name in ('ai', 'memory', 'analytics', 'modules', 'shop'):
                    shot(page, f'r0302_{name}_1440.jpg')
            # analytics memory tab + models tab
            page.evaluate("() => { location.hash = '#/oversight'; }")
            page.wait_for_timeout(1200)
            for tab_name, label in [('analytics_memory', 'Память и интеллект'), ('analytics_models', 'Модели и расходы')]:
                try:
                    page.locator('[data-oversight-tabs] button', has_text=label).first.click()
                    page.wait_for_timeout(1100)
                    screen_inv[tab_name] = bar_inventory(page)
                    if tab_name == 'analytics_memory':
                        try:
                            page.locator('.nc-ascii.nc-progress').first.scroll_into_view_if_needed()
                            page.wait_for_timeout(250)
                        except Exception:
                            pass
                    shot(page, f'r0302_{tab_name}_1440.jpg')
                except Exception as e:
                    screen_inv[tab_name] = {'error': str(e)[:120]}
            # palette dialog inventory
            page.locator('.header-search-btn').click()
            page.wait_for_timeout(300)
            screen_inv['palette_dialog'] = bar_inventory(page)
            page.keyboard.press('Escape')
            page.wait_for_timeout(300)
            report['r0302']['screens'] = screen_inv
            ctx.close()

            # ── R03-01 mobile viewports ──────────────────────────────────
            mobile = {}
            reset()
            for name, w, h in [('390x844', 390, 844), ('320x700', 320, 700)]:
                mctx = browser.new_context(viewport={'width': w, 'height': h},
                                           has_touch=True, is_mobile=True, device_scale_factor=1)
                mctx.add_init_script(HOOK)
                mpage = mctx.new_page()
                boot(mpage)
                mpage.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
                mpage.wait_for_timeout(800)
                m = hb_metrics(mpage)
                mobile[name] = {'rows': m['rows'], 'cols': m['cols'], 'compact': m['compact'],
                                'fits': m['fits'], 'leftInk': m['leftInk'], 'waveInk': m['waveInk'],
                                'digitBlocks': m['digitBlocks'], 'preW': m['preW'], 'wrapW': m['wrapW'],
                                'overflowX': mpage.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 2")}
                shot(mpage, f'r0301_heartbeat_{name}.jpg', mpage.locator('[data-status-seg="heartbeat"]'))
                if name == '390x844':
                    shot(mpage, f'r0301_health_block_{name}.jpg', mpage.locator('[data-status-health]'))
                mctx.close()
            report['r0301']['mobile'] = mobile

            # ══ R03-03: Particle Scroll ═══════════════════════════════════
            reset()
            sctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            sctx.add_init_script(HOOK)
            spage = sctx.new_page()
            serrs = []
            spage.on('pageerror', lambda e: serrs.append(str(e)))
            boot(spage)
            spage.evaluate("() => { const m = document.querySelector('main.scroll-area'); if (m) m.scrollTop = 0; }")
            spage.wait_for_timeout(950)
            spage.evaluate("""() => {
              const sc = NeuralScene.current;
              window.__cacheMax = { pixels: sc._scrollCachePixels || 0,
                size: (sc._scrollCache && sc._scrollCache.size) || 0, hits: 0 };
              const orig = sc._scrollCacheStore.bind(sc);
              sc._scrollCacheStore = function(el, snap) {
                const r = orig(el, snap);
                window.__cacheMax.pixels = Math.max(window.__cacheMax.pixels, sc._scrollCachePixels || 0);
                window.__cacheMax.size = Math.max(window.__cacheMax.size, (sc._scrollCache && sc._scrollCache.size) || 0);
                window.__cacheMax.hits++;
                return r;
              };
            }""")
            init_real_ok = wait_real_snapshots(spage, 5, 15000)
            try:
                wait_real_for(spage, '.status-graph', 8000)
            except Exception:
                pass
            scroll_info = spage.evaluate("""() => {
              const sc = NeuralScene.current;
              const main = document.querySelector('main.scroll-area');
              const out = document.querySelector('.nc-scroll-overlay');
              const z = (sel) => { const el = document.querySelector(sel); return el ? getComputedStyle(el).zIndex : null; };
              return { scrollerPresent: !!main, hostMatches: !!(sc && sc.vendor.scrollHost === main),
                       scrollHeight: main.scrollHeight, clientHeight: main.clientHeight,
                       overlayZ: out ? getComputedStyle(out).zIndex : null,
                       vhsZ: z('.nc-vhs'), sidebarZ: z('.app-sidebar'), headerZ: z('.main-header'),
                       overlay: !!out, cache: sc._scrollCache ? sc._scrollCache.size : null,
                       blocks: sc._scrollBlocks ? sc._scrollBlocks.length : null,
                       overlayParent: out && out.parentElement ? String(out.parentElement.className).slice(0, 60) : null,
                       style: out ? { pointer: out.style.pointerEvents, position: out.style.position } : null };
            }""")
            report['r0303'] = {'initial': scroll_info,
                               'initialState': scroll_state(spage),
                               'initialRealSnapshots': init_real_ok}
            mrect = spage.evaluate("() => { const r = document.querySelector('main.scroll-area').getBoundingClientRect(); return { x: r.left + 8, y: r.top + r.height * 0.5 }; }")
            spage.mouse.move(mrect['x'], mrect['y'])
            # screencast around wheel scroll both directions
            def wheel_down_then_up():
                for i in range(14):
                    spage.mouse.wheel(0, 110)
                    spage.wait_for_timeout(45)
            scroll_frames = gather_screencast(spage, wheel_down_then_up, 80, max_keep=8)
            report['r0303']['midState'] = scroll_state(spage)
            report['r0303']['midBand'] = overlay_stats(spage)
            shot(spage, 'r0303_scroll_status_mid_1440.jpg')
            rev_frames = gather_screencast(spage, lambda: [spage.mouse.wheel(0, -130) or spage.wait_for_timeout(45) for _ in range(5)], 80, max_keep=4)
            report['r0303']['reverseTop'] = spage.evaluate("() => Math.round(document.querySelector('main.scroll-area').scrollTop)")
            report['r0303']['reverseOverlay'] = spage.evaluate("() => { const o=document.querySelector('.nc-scroll-overlay'); return o ? {vis:o.style.visibility, clip:o.style.clipPath} : null; }")
            saved = 0
            for idx, ts, data in scroll_frames:
                if saved < 4 and idx in (4, 6, 8, 10):
                    (EV / 'frames' / f'r0303_scroll_{saved}.jpg').write_bytes(data)
                    saved += 1
            for k, (idx, ts, data) in enumerate(rev_frames[-2:]):
                (EV / 'frames' / f'r0303_scroll_reverse_{k}.jpg').write_bytes(data)
            report['r0303']['screencast_frames'] = {
                'downCount': len(scroll_frames), 'reverseCount': len(rev_frames),
                'downSizes': [len(d) for _, _, d in scroll_frames[:12]],
                'reverseSizes': [len(d) for _, _, d in rev_frames[-5:]]
            }
            spage.wait_for_timeout(1150)
            report['r0303']['settled'] = spage.evaluate("""() => {
              const sc = NeuralScene.current;
              const out = document.querySelector('.nc-scroll-overlay');
              const main = document.querySelector('main.scroll-area');
              return { top: Math.round(main.scrollTop), visible: out ? out.style.visibility : null,
                       settling: sc._scrollSettling, cache: sc._scrollCache ? sc._scrollCache.size : null,
                       cachePixels: sc._scrollCachePixels };
            }""")
            shot(spage, 'r0303_scroll_settled_1440.jpg')
            # perf measurement without screencast (real rAF + PerformanceObserver)
            spage.evaluate("""() => {
              window.__perf = { long: [], frames: [] };
              window.__perfStop = false;
              const main = document.querySelector('main.scroll-area');
              main.scrollTop = 0;
              let dir = 1, last = 0;
              function step(now) {
                if (window.__perfStop) return;
                window.__perf.frames.push(now);
                if (now - last > 33) {
                  last = now;
                  main.scrollTop = Math.min(main.scrollHeight - main.clientHeight, Math.max(0, main.scrollTop + dir * 18));
                  if (main.scrollTop >= main.scrollHeight - main.clientHeight - 2 || main.scrollTop <= 1) dir *= -1;
                }
                requestAnimationFrame(step);
              }
              requestAnimationFrame(step);
            }""")
            spage.wait_for_timeout(2400)
            report['r0303']['perf'] = spage.evaluate("""() => {
              window.__perfStop = true;
              const f = window.__perf.frames || [], d = [];
              for (let i = 1; i < f.length; i++) d.push(f[i] - f[i - 1]);
              d.sort((a, b) => a - b);
              const sc = NeuralScene.current;
              const st = sc && sc.getStats ? sc.getStats() : {};
              return { n: d.length, avg: +(d.reduce((a, b) => a + b, 0) / Math.max(1, d.length)).toFixed(1),
                       p50: +(d[Math.floor(d.length * 0.5)] || 0).toFixed(1),
                       p95: +(d[Math.floor(d.length * 0.95)] || 0).toFixed(1),
                       max: +(d[d.length - 1] || 0).toFixed(1),
                       longTasks: (window.__perf.long || []).slice(-12),
                       autoMode: st.autoMode, effective: st.effective, reasons: (st.reasons || []).slice(-4),
                       budget: st.budget, avgMs: st.avgMs, p95Ms: st.p95Ms,
                       cache: sc._scrollCache ? sc._scrollCache.size : null,
                       cachePixels: sc._scrollCachePixels,
                       cacheMax: window.__cacheMax };
            }""")
            # Status graph/cognitive-map band with real content snapshots
            spage.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop = 0; }")
            spage.wait_for_timeout(900)
            try:
                wait_real_for(spage, '.status-graph', 15000)
            except Exception:
                pass
            spage.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop = 480; }")
            spage.wait_for_timeout(180)
            report['r0303']['statusGraphBand'] = {
                'state': scroll_state(spage),
                'band': overlay_stats(spage, '.status-graph, [data-cog-map]')
            }
            shot(spage, 'r0303_scroll_status_graph_480.jpg')
            spage.wait_for_timeout(1100)
            # other content: Memory / Analytics / Modules active scroll frames
            def scroll_route_frames(route, label, scroll_to=520, sel=None, tab_label=None):
                spage.evaluate("(h) => { location.hash = h; }", route)
                spage.wait_for_timeout(1500)
                if tab_label:
                    try:
                        spage.locator('[data-oversight-tabs] button', has_text=tab_label).first.click()
                        spage.wait_for_timeout(1100)
                    except Exception:
                        pass
                spage.evaluate("() => { const m = document.querySelector('main.scroll-area'); if(m) m.scrollTop=0; }")
                spage.wait_for_timeout(600)
                wait_real_snapshots(spage, 1, 14000)
                if sel:
                    try:
                        wait_real_for(spage, sel, 10000)
                    except Exception:
                        pass
                dims = spage.evaluate("() => { const m=document.querySelector('main.scroll-area'); return {sh:m.scrollHeight, ch:m.clientHeight}; }")
                if label == 'modules' and dims['sh'] <= dims['ch'] + 10:
                    spage.set_viewport_size({'width': 1100, 'height': 620})
                    spage.wait_for_timeout(900)
                mr = spage.evaluate("() => { const m=document.querySelector('main.scroll-area'); const r=m.getBoundingClientRect(); return { x:r.left+8, y:r.top+r.height*0.5, sh:m.scrollHeight, ch:m.clientHeight }; }")
                spage.mouse.move(mr['x'], mr['y'])
                got = {}
                def bump():
                    for _ in range(10):
                        spage.mouse.wheel(0, 110)
                        spage.wait_for_timeout(50)
                    got.update(spage.evaluate("() => { const o=document.querySelector('.nc-scroll-overlay'); const m=document.querySelector('main.scroll-area'); return {top:Math.round(m.scrollTop), vis:o?o.style.visibility:null}; }"))
                fr = gather_screencast(spage, bump, 60)
                if fr:
                    pick = max(fr, key=lambda x: len(x[2]))
                    (EV / 'frames' / f'r0303_scroll_{label}.jpg').write_bytes(pick[2])
                    report['r0303'][f'{label}frame'] = {'count': len(fr), 'bytes': len(pick[2]), 'state': got, 'scroll': mr}
                spage.evaluate("(top) => { const m = document.querySelector('main.scroll-area'); if (m) m.scrollTop = top; }", scroll_to)
                spage.wait_for_timeout(180)
                report['r0303'][label + 'Band'] = {
                    'state': scroll_state(spage),
                    'band': overlay_stats(spage, sel)
                }
                shot(spage, f'r0303_scroll_{label}_band.jpg')
                spage.wait_for_timeout(1100)
                if label == 'modules':
                    spage.set_viewport_size({'width': 1440, 'height': 900})
                    spage.wait_for_timeout(700)
            scroll_route_frames('#/memory', 'memory', scroll_to=320, sel='.mem-list')
            scroll_route_frames('#/oversight', 'analytics', scroll_to=420, sel=None,
                                tab_label='Память и интеллект')
            scroll_route_frames('#/modules', 'modules', scroll_to=200, sel=None)
            report['r0303']['cacheMaxFinal'] = spage.evaluate("() => window.__cacheMax")
            report['r0303']['errors'] = serrs[-4:]
            sctx.close()

            # mobile Status scroll band/content participation
            try:
                reset()
                mctx = browser.new_context(viewport={'width': 390, 'height': 844},
                                           has_touch=True, is_mobile=True, device_scale_factor=1)
                mctx.add_init_script(HOOK)
                mp = mctx.new_page()
                merrs = []
                mp.on('pageerror', lambda e: merrs.append(str(e)))
                boot(mp)
                mp.evaluate("() => { const m = document.querySelector('main.scroll-area'); if (m) m.scrollTop = 0; }")
                mp.wait_for_timeout(600)
                wait_real_snapshots(mp, 1, 15000)
                mp.evaluate("() => { const m = document.querySelector('main.scroll-area'); if (m) m.scrollTop = 260; }")
                mp.wait_for_timeout(220)
                report['r0303']['mobile'] = {
                    'state': scroll_state(mp),
                    'band': overlay_stats(mp),
                    'coarse': mp.evaluate("() => matchMedia('(pointer: coarse)').matches")
                }
                shot(mp, 'r0303_scroll_status_mobile_390.jpg')
                mp.wait_for_timeout(900)
                report['r0303']['mobile']['errors'] = merrs[-4:]
                mctx.close()
            except Exception as e:
                report['r0303']['mobile'] = {'error': str(e)[:200]}

            # ══ R03-04: Decrypt composition / dialogs / rapid ══════════════
            reset()
            dctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            dctx.add_init_script(HOOK)
            dpage = dctx.new_page()
            derrs = []
            dpage.on('pageerror', lambda e: derrs.append(str(e)))
            boot(dpage)
            dpage.evaluate("""() => {
              const sc = NeuralScene.current;
              window.__probe.decrypt = [];
              window.__probe.comps = [];
              window.__probe.snapshotCalls = 0;
              window.__probe.snapshotEls = [];
              const sn = NeuralVendor.snapshot;
              NeuralVendor.snapshot = function(el) {
                window.__probe.snapshotCalls++;
                if (window.__probe.snapshotEls.length < 40) {
                  window.__probe.snapshotEls.push(String((el && el.className) || el && el.tagName || '').slice(0, 44));
                }
                return sn.apply(this, arguments);
              };
              const oc = sc._revealComposition.bind(sc);
              sc._revealComposition = function(targets, root, opts, base) {
                window.__probe.comps.push({ t: Math.round(performance.now()), n: targets.length,
                  root: String(root && root.className).slice(0, 50),
                  liveNow: sc.vendor.revealItems.length,
                  targets: targets.slice(0, 24).map(function(e) {
                    var q = e.getBoundingClientRect();
                    return { cls: String((e && e.className) || (e && e.tagName) || '').slice(0, 40),
                             top: Math.round(q.top), h: Math.round(q.height),
                             w: Math.round(q.width) };
                  }) });
                return oc(targets, root, opts, base);
              };
              const orig = NeuralVendor.createDecryptReveal;
              let id = 0;
              NeuralVendor.createDecryptReveal = function(elements, opts) {
                const inst = orig.apply(this, arguments);
                const me = ++id;
                window.__probe.decrypt.push({ id: me, t: Math.round(performance.now()),
                  live: !!(opts && opts.liveReveal), w: elements.output.clientWidth, h: elements.output.clientHeight });
                if (inst && inst.setReveal) {
                  const os = inst.setReveal.bind(inst);
                  let last = -1;
                  inst.setReveal = function(pr, x, y, mr) {
                    const r = os(pr, x, y, mr);
                    const st = Math.floor(pr * 5);
                    if (st !== last) {
                      last = st;
                      const capP = pr;
                      requestAnimationFrame(function () {
                        requestAnimationFrame(function () {
                          try {
                            const oc = elements.output;
                            const c = document.createElement('canvas');
                            c.width = Math.min(360, oc.width);
                            c.height = Math.max(1, Math.round(c.width * oc.height / Math.max(1, oc.width)));
                            const sx = c.getContext('2d');
                            sx.drawImage(oc, 0, 0, c.width, c.height);
                            const d = sx.getImageData(0, 0, c.width, c.height).data;
                            let full = 0, zero = 0, sum = 0;
                            for (let i = 0; i < d.length; i += 4) {
                              const a = d[i + 3]; sum += a;
                              if (a === 0) zero++; else if (a >= 250) full++;
                            }
                            const n = d.length / 4;
                            const rec = window.__probe.decrypt.find(x => x.id === me);
                            if (rec) rec.frames.push({ p: +capP.toFixed(2), full: +(full / n).toFixed(2),
                              zero: +(zero / n).toFixed(2), meanA: +(sum / n / 255).toFixed(2) });
                          } catch (e) {}
                        });
                      });
                    }
                    return r;
                  };
                }
                window.__probe.decrypt[window.__probe.decrypt.length - 1].frames = [];
                return inst;
              };
            }""")
            # navigate memory -> ai with sequential screencast
            dpage.evaluate("() => { location.hash = '#/memory'; }")
            dpage.wait_for_timeout(1600)
            dpage.evaluate("() => { window.__probe.decrypt = []; window.__probe.comps = []; }")
            d_frames = gather_screencast(dpage, lambda: dpage.evaluate("() => { location.hash = '#/ai'; }"), 1300)
            report['r0304'] = {'aiDecrypt': dpage.evaluate("() => window.__probe.decrypt"),
                               'aiComps': dpage.evaluate("() => window.__probe.comps"),
                               'aiFrameSizes': [len(x[2]) for x in d_frames[:16]]}
            # save representative sequence frames
            if d_frames:
                sizes = [len(x[2]) for x in d_frames]
                start_i = 0
                for i in range(2, len(d_frames)):
                    if sizes[i] > 140000:
                        start_i = i; break
                cipher_i = start_i
                frontier_i = min(len(d_frames) - 1, start_i + 2)
                exact_i = len(d_frames) - 1
                for i in range(frontier_i + 1, len(d_frames)):
                    if sizes[i] < 138000:
                        exact_i = i; break
                picks = [cipher_i, frontier_i, exact_i]
                report['r0304']['framePicks'] = {'sizes': sizes, 'picks': picks}
                for n, pi in enumerate(picks):
                    (EV / 'frames' / f'r0304_decrypt_ai_{n}.jpg').write_bytes(d_frames[pi][2])
            shot(dpage, 'r0304_decrypt_settled_1440.jpg')
            # route composition inventory
            route_logs = {}
            for route, name in [('#/modules', 'modules'), ('#/ai', 'ai'), ('#/memory', 'memory'),
                                ('#/oversight', 'oversight'), ('#/access', 'access'), ('#/permsoc', 'permsoc'),
                                ('#/how', 'help'), ('#/shop', 'shop'), ('#/', 'status')]:
                dpage.evaluate("() => { window.__probe.comps = []; window.__probe.decrypt = []; }")
                dpage.evaluate("(h) => { location.hash = h; }", route)
                dpage.wait_for_timeout(2600)
                route_logs[name] = dpage.evaluate("""() => ({
                  comps: window.__probe.comps.map(c => ({ n: c.n, root: c.root, liveNow: c.liveNow,
                    targets: c.targets || [] })),
                  decryptCreated: window.__probe.decrypt.length,
                  liveOverlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                  revealItems: NeuralScene.current.vendor.revealItems.length
                })""")
            report['r0304']['routes'] = route_logs
            # polling does not retrigger
            dpage.evaluate("() => { location.hash = '#/'; }")
            dpage.wait_for_timeout(2600)
            dpage.evaluate("() => { window.__probe.comps = []; window.__probe.decrypt = []; }")
            dpage.locator('.nc-home-summary__actions button').click()
            dpage.wait_for_timeout(1400)
            report['r0304']['poll'] = dpage.evaluate("() => ({ comps: window.__probe.comps.length, decrypt: window.__probe.decrypt.length })")
            # rapid A->B->C + input usability after
            dpage.evaluate("() => { window.__probe.comps = []; window.__probe.decrypt = []; }")
            for h in ('#/ai', '#/modules', '#/memory'):
                dpage.evaluate("(h) => { location.hash = h; }", h)
                dpage.wait_for_timeout(35)
            dpage.wait_for_timeout(1600)
            rapid = dpage.evaluate("""() => ({
              comps: window.__probe.comps.map(c => c.n), created: window.__probe.decrypt.length,
              overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
              items: NeuralScene.current.vendor.revealItems.length,
              hash: location.hash
            })""")
            # input works immediately after rapid nav
            dpage.wait_for_timeout(100)
            try:
                inp = dpage.locator('main.scroll-area input[type="search"], main.scroll-area input.field').first
                if inp.count():
                    inp.click()
                    dpage.keyboard.type('проверка')
                    rapid['inputValue'] = inp.input_value()
            except Exception as e:
                rapid['inputError'] = str(e)[:120]
            report['r0304']['rapid'] = rapid
            # palette dialog composition + input hole + typing
            dpage.locator('.header-search-btn').click()
            dpage.wait_for_timeout(120)
            pal = dpage.evaluate("""() => {
              const out = document.querySelector('.nc-decrypt-overlay');
              const panel = document.querySelector('.palette-panel');
              const inp = document.querySelector('.palette-input');
              const item = NeuralScene.current.vendor.revealItems[0];
              let holeAlpha = null, solidAlpha = null;
              try {
                if (item && item.src && inp) {
                  const sr = item.src.getBoundingClientRect ? null : null;
                  const ir = inp.getBoundingClientRect();
                  const pr = panel.getBoundingClientRect();
                  const canvas = item.src;
                  const ctx = canvas.getContext('2d');
                  const sx = canvas.width / Math.max(1, pr.width);
                  const sy = canvas.height / Math.max(1, pr.height);
                  const ix = Math.round((ir.left - pr.left + ir.width / 2) * sx);
                  const iy = Math.round((ir.top - pr.top + ir.height / 2) * sy);
                  const mx = Math.round(Math.min(pr.width - 20, pr.width / 2) * sx);
                  const my = Math.round(Math.min(pr.height - 10, pr.height - 16) * sy);
                  const p1 = ctx.getImageData(Math.max(0, ix), Math.max(0, iy), 1, 1).data;
                  const p2 = ctx.getImageData(Math.max(0, mx), Math.max(0, my), 1, 1).data;
                  holeAlpha = p1[3]; solidAlpha = p2[3];
                }
              } catch (e) {}
              return { overlay: !!out, parent: out && out.parentElement ? String(out.parentElement.className).slice(0, 50) : null,
                       z: out ? getComputedStyle(out).zIndex : null,
                       paletteRootZ: (() => { const p=document.querySelector('.palette-root'); return p ? getComputedStyle(p).zIndex : null; })(),
                       rect: out ? (() => { const r = out.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })() : null,
                       panelRect: panel ? (() => { const r = panel.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })() : null,
                       live: item ? !!item.inputSafe : null, holeAlpha, solidAlpha,
                       active: document.activeElement && document.activeElement.className,
                       items: NeuralScene.current.vendor.revealItems.length };
            }""")
            dpage.keyboard.type('мод')
            dpage.wait_for_timeout(100)
            pal['typed'] = dpage.evaluate("() => document.querySelector('.palette-input') ? document.querySelector('.palette-input').value : null")
            pal['focusedWhileTyping'] = dpage.evaluate("() => document.activeElement && document.activeElement.className")
            dpage.wait_for_timeout(1000)
            pal['settled'] = dpage.evaluate("""() => ({ overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
              items: NeuralScene.current.vendor.revealItems.length,
              value: document.querySelector('.palette-input') ? document.querySelector('.palette-input').value : null,
              focused: document.activeElement && document.activeElement.className })""")
            dpage.keyboard.press('Escape')
            dpage.wait_for_timeout(350)
            pal['closed'] = dpage.evaluate("() => !document.querySelector('.palette-root') && document.querySelectorAll('.nc-decrypt-overlay').length === 0")
            report['r0304']['palette'] = pal

            # Shop route: full composition over header/tabs/notes/balance/cards.
            dpage.evaluate("() => { window.__probe.comps = []; window.__probe.decrypt = []; }")
            dpage.evaluate("() => { location.hash = '#/shop'; }")
            dpage.wait_for_timeout(2300)
            shop_settled = dpage.evaluate("""() => ({
              cards: document.querySelectorAll('.shop-card').length,
              skeleton: document.querySelectorAll('.shop-skeleton').length,
              comps: window.__probe.comps.map(c => ({ n: c.n, targets: c.targets || [] })),
              overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
              items: NeuralScene.current.vendor.revealItems.length
            })""")
            dpage.evaluate("() => { location.hash = '#/memory'; }")
            dpage.wait_for_timeout(1600)
            dpage.evaluate("() => { window.__probe.comps = []; window.__probe.decrypt = []; }")
            shop_frames = gather_screencast(dpage, lambda: dpage.evaluate("() => { location.hash = '#/shop'; }"), 1300)
            shop_picks = save_decrypt_frames(shop_frames, 'r0304_decrypt_shop')
            shot(dpage, 'r0304_shop_settled_1440.jpg')
            report['r0304']['shop'] = {
                'settledFirst': shop_settled,
                'comps': dpage.evaluate("() => window.__probe.comps.map(c => ({ n: c.n, targets: c.targets || [] }))"),
                'decryptCreated': dpage.evaluate("() => window.__probe.decrypt.length"),
                'overlays': dpage.evaluate("() => document.querySelectorAll('.nc-decrypt-overlay').length"),
                'items': dpage.evaluate("() => NeuralScene.current.vendor.revealItems.length"),
                'framePicks': shop_picks,
                'frameSizes': [len(x[2]) for x in shop_frames[:16]]
            }

            # Connection modal (AI models -> Добавить подключение): head/body/actions
            # composition, top-layer stacking above modal, native input holes.
            dpage.evaluate("() => { location.hash = '#/ai/llm'; }")
            dpage.wait_for_timeout(2300)
            dpage.evaluate("() => { window.__probe.comps = []; window.__probe.decrypt = []; }")
            conn_btn = dpage.locator('[data-model-connections] button', has_text='Добавить')
            if not conn_btn.count():
                conn_btn = dpage.get_by_role('button', name='Добавить подключение')
            if not conn_btn.count():
                conn_btn = dpage.locator('button', has_text='Добавить подключение')
            conn_mid_holder = {}
            conn_frames = []
            conn_sample_js = """() => {
              const m = document.querySelector('.model-connection-modal');
              const out = document.querySelector('.nc-decrypt-overlay');
              const inp = document.querySelector('[data-model-connection-name]');
              const items = NeuralScene.current.vendor.revealItems || [];
              const item = items[0];
              let hole = null, solid = null;
              try {
                if (item && item.src && inp && m) {
                  const c = item.src, ctx = c.getContext('2d');
                  const mr = m.getBoundingClientRect(), ir = inp.getBoundingClientRect();
                  const sx = c.width / Math.max(1, mr.width), sy = c.height / Math.max(1, mr.height);
                  const p1 = ctx.getImageData(Math.max(0, Math.round((ir.left - mr.left + ir.width / 2) * sx)),
                    Math.max(0, Math.round((ir.top - mr.top + ir.height / 2) * sy)), 1, 1).data;
                  const p2 = ctx.getImageData(Math.max(0, Math.round(10 * sx)), Math.max(0, Math.round(10 * sy)), 1, 1).data;
                  hole = p1[3]; solid = p2[3];
                }
              } catch (e) {}
              return {
                modal: !!m, modalZ: m ? getComputedStyle(m).zIndex : null,
                overlay: out ? { parent: String((out.parentElement && out.parentElement.className) || ''),
                  z: getComputedStyle(out).zIndex, cls: out.className } : null,
                comps: window.__probe.comps.map(c => ({ n: c.n, targets: c.targets || [] })),
                items: items.map(i => ({
                  inputSafe: i.inputSafe,
                  cls: String((i.target && i.target.__compositionTargets) || (i.target && i.target.className) || '').slice(0, 80)
                })),
                holeAlpha: hole, solidAlpha: solid
              };
            }"""
            if conn_btn.count():
                def open_conn_and_sample():
                    conn_btn.first.click()
                    dpage.wait_for_timeout(110)
                    shot(dpage, 'r0304_connection_modal_mid_1440.jpg')
                    conn_mid_holder['state'] = dpage.evaluate(conn_sample_js)
                conn_frames = gather_screencast(dpage, open_conn_and_sample, 900)
            conn_picks = save_decrypt_frames(conn_frames, 'r0304_decrypt_connection')
            conn_modal = conn_mid_holder.get('state') or dpage.evaluate(conn_sample_js)
            dpage.wait_for_timeout(900)
            shot(dpage, 'r0304_connection_modal_settled_1440.jpg')
            try:
                if dpage.locator('[data-model-connection-name]').count():
                    name_inp = dpage.locator('[data-model-connection-name]')
                    name_inp.click()
                    dpage.keyboard.type('Проверка')
                    dpage.wait_for_timeout(120)
                    conn_modal['typed'] = name_inp.input_value()
                    dpage.wait_for_timeout(900)
                    conn_modal['afterSettle'] = dpage.evaluate("""() => ({
                      overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                      items: NeuralScene.current.vendor.revealItems.length,
                      value: document.querySelector('[data-model-connection-name]')?.value || null })""")
                    dpage.locator('[data-model-connection-cancel]').click()
                    dpage.wait_for_timeout(350)
                    conn_modal['closed'] = dpage.evaluate("""() => (!document.querySelector('.nc-decrypt-overlay') && !document.querySelector('.model-connection-modal'))""")
            except Exception as e:
                conn_modal['inputError'] = str(e)[:160]
            report['r0304']['connectionModal'] = {
                'state': conn_modal, 'framePicks': conn_picks,
                'frameSizes': [len(x[2]) for x in conn_frames[:16]],
                'errors': derrs[-4:]
            }

            # Scroll during active route reveal: Scroll takes ownership, stale
            # decrypt overlay removed immediately, scroll continues to work.
            dpage.evaluate("() => { location.hash = '#/memory'; }")
            dpage.wait_for_timeout(1700)
            dpage.evaluate("() => { window.__probe.comps = []; window.__probe.decrypt = []; }")
            dpage.evaluate("() => { location.hash = '#/'; }")
            try:
                dpage.wait_for_function("() => document.querySelectorAll('.nc-decrypt-overlay').length > 0 && NeuralScene.current.vendor.revealItems.length > 0", timeout=2000)
            except Exception:
                pass
            reveal_before = dpage.evaluate("""() => ({
              top: Math.round(document.querySelector('main.scroll-area').scrollTop),
              decryptOverlays: document.querySelectorAll('.nc-decrypt-overlay').length,
              decryptRect: (() => { const o = document.querySelector('.nc-decrypt-overlay'); if (!o) return null;
                const r = o.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })(),
              items: NeuralScene.current.vendor.revealItems.length,
              scrollVis: document.querySelector('.nc-scroll-overlay')?.style.visibility || null,
              owner: NeuralScene.current._transitionOwner
            })""")
            shot(dpage, 'r0304_scroll_reveal_before_1440.jpg')
            dpage.evaluate("() => { const m = document.querySelector('main.scroll-area'); m.scrollTop = 420; }")
            dpage.wait_for_timeout(90)
            reveal_during = dpage.evaluate("""() => ({
              top: Math.round(document.querySelector('main.scroll-area').scrollTop),
              decryptOverlays: document.querySelectorAll('.nc-decrypt-overlay').length,
              items: NeuralScene.current.vendor.revealItems.length,
              scrollVis: document.querySelector('.nc-scroll-overlay')?.style.visibility || null,
              scrollClip: document.querySelector('.nc-scroll-overlay')?.style.clipPath || null,
              owner: NeuralScene.current._transitionOwner
            })""")
            shot(dpage, 'r0304_scroll_reveal_during_1440.jpg')
            dpage.wait_for_timeout(320)
            reveal_mid = dpage.evaluate("""() => ({
              top: Math.round(document.querySelector('main.scroll-area').scrollTop),
              decryptOverlays: document.querySelectorAll('.nc-decrypt-overlay').length,
              items: NeuralScene.current.vendor.revealItems.length,
              scrollVis: document.querySelector('.nc-scroll-overlay')?.style.visibility || null
            })""")
            dpage.wait_for_timeout(800)
            dpage.evaluate("() => { const m = document.querySelector('main.scroll-area'); m.scrollTop = 520; }")
            dpage.wait_for_timeout(120)
            reveal_after = dpage.evaluate("""() => ({
              top: Math.round(document.querySelector('main.scroll-area').scrollTop),
              decryptOverlays: document.querySelectorAll('.nc-decrypt-overlay').length,
              scrollVis: document.querySelector('.nc-scroll-overlay')?.style.visibility || null,
              scrollWorks: Math.round(document.querySelector('main.scroll-area').scrollTop) === 520
            })""")
            shot(dpage, 'r0304_scroll_reveal_after_1440.jpg')
            report['r0304']['scrollDuringReveal'] = {
                'before': reveal_before, 'during': reveal_during,
                'mid': reveal_mid, 'after': reveal_after,
                'errors': derrs[-4:]
            }
            report['r0304']['snapshotCalls'] = dpage.evaluate("() => window.__probe.snapshotCalls")
            report['r0304']['snapshotEls'] = dpage.evaluate("() => window.__probe.snapshotEls")
            report['r0304']['errors'] = derrs[-4:]
            dctx.close()

            # Long oversized table/form (visible-portion coverage + frames)
            try:
                reset()
                fault(long_rows=True)
                lctx2 = browser.new_context(viewport={'width': 1440, 'height': 900})
                lctx2.add_init_script(HOOK)
                lpage = lctx2.new_page()
                lerrs = []
                lpage.on('pageerror', lambda e: lerrs.append(str(e)))
                boot(lpage)
                lpage.evaluate("""() => {
                  window.__probe.comps = [];
                  const sc = NeuralScene.current;
                  const oc = sc._revealComposition.bind(sc);
                  sc._revealComposition = function(targets, root, opts, base) {
                    window.__probe.comps.push({ t: Math.round(performance.now()), n: targets.length,
                      targets: targets.slice(0, 24).map(function(e) {
                        var q = e.getBoundingClientRect();
                        return { cls: String((e && e.className) || (e && e.tagName) || '').slice(0, 40),
                                 top: Math.round(q.top), h: Math.round(q.height), w: Math.round(q.width) };
                      }) });
                    return oc(targets, root, opts, base);
                  };
                }""")
                # long form: config item group with 60 fields, visible at top
                lpage.evaluate("() => { location.hash = '#/ai/names'; }")
                lpage.wait_for_timeout(1500)
                lpage.evaluate("() => { location.hash = '#/'; }")
                lpage.wait_for_timeout(1500)
                lpage.evaluate("() => { window.__probe.comps = []; }")
                lf_frames = gather_screencast(lpage, lambda: lpage.evaluate("() => { location.hash = '#/ai/names'; }"), 1300)
                lf_picks = save_decrypt_frames(lf_frames, 'r0304_decrypt_longform')
                shot(lpage, 'r0304_longform_settled_1440.jpg')
                lf = lpage.evaluate("""() => {
                  const card = [...document.querySelectorAll('main .card')]
                    .map(e => ({ e, r: e.getBoundingClientRect() }))
                    .filter(x => x.r.height > 1500)
                    .sort((a, b) => b.r.height - a.r.height)[0];
                  const item = NeuralScene.current.vendor.revealItems[0];
                  return { comps: window.__probe.comps,
                    tallCard: card ? { cls: String(card.e.className).slice(0, 40),
                      top: Math.round(card.r.top), h: Math.round(card.r.height),
                      inputs: card.e.querySelectorAll('input,textarea,select').length } : null,
                    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                    items: NeuralScene.current.vendor.revealItems.length,
                    overlayRect: item && item.out ? (() => { const r = item.out.getBoundingClientRect();
                      return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })() : null };
                }""")
                # long table: 64 lesson rows, wait loaded, then re-enter to reveal cached table
                lpage.evaluate("() => { location.hash = '#/memory/rag'; }")
                try:
                    lpage.wait_for_function("() => document.querySelectorAll('[data-lessons-table] tbody tr').length >= 60", timeout=6000)
                except Exception:
                    pass
                ltable_pre = lpage.evaluate("""() => {
                  const t = document.querySelector('[data-lessons-table]');
                  const card = document.querySelector('[data-lessons]');
                  const tr = card ? card.getBoundingClientRect() : null;
                  return { rows: t ? t.querySelectorAll('tbody tr').length : 0,
                    tableH: t ? Math.round(t.getBoundingClientRect().height) : 0,
                    cardH: tr ? Math.round(tr.height) : 0, cardTop: tr ? Math.round(tr.top) : 0,
                    inputs: card ? card.querySelectorAll('input,textarea,select').length : 0 };
                }""")
                lpage.evaluate("() => { location.hash = '#/ai'; }")
                lpage.wait_for_timeout(1500)
                lpage.evaluate("() => { window.__probe.comps = []; }")
                lt_frames = gather_screencast(lpage, lambda: lpage.evaluate("() => { location.hash = '#/memory/rag'; }"), 1400)
                lt_picks = save_decrypt_frames(lt_frames, 'r0304_decrypt_longtable')
                shot(lpage, 'r0304_longtable_settled_1440.jpg')
                lt = lpage.evaluate("""() => {
                  const t = document.querySelector('[data-lessons-table]');
                  const card = document.querySelector('[data-lessons]');
                  const tr = card ? card.getBoundingClientRect() : null;
                  const item = NeuralScene.current.vendor.revealItems[0];
                  return { comps: window.__probe.comps,
                    rows: t ? t.querySelectorAll('tbody tr').length : 0,
                    tableH: t ? Math.round(t.getBoundingClientRect().height) : 0,
                    cardH: tr ? Math.round(tr.height) : 0, cardTop: tr ? Math.round(tr.top) : 0,
                    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                    items: NeuralScene.current.vendor.revealItems.length,
                    overlayRect: item && item.out ? (() => { const r = item.out.getBoundingClientRect();
                      return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })() : null };
                }""")
                # second pass: measure live overlay clipped to viewport mid-transition
                lpage.evaluate("() => { location.hash = '#/'; }")
                lpage.wait_for_timeout(1200)
                lpage.evaluate("() => { window.__probe.comps = []; }")
                lpage.evaluate("() => { location.hash = '#/ai/names'; }")
                try:
                    lpage.wait_for_function("() => document.querySelectorAll('.nc-decrypt-overlay').length > 0 && NeuralScene.current.vendor.revealItems.length > 0", timeout=2000)
                except Exception:
                    pass
                lpage.wait_for_timeout(70)
                shot(lpage, 'r0304_longform_mid_1440.jpg')
                lf_mid = lpage.evaluate("""() => {
                  const item = NeuralScene.current.vendor.revealItems[0];
                  const out = document.querySelector('.nc-decrypt-overlay');
                  const o = out ? out.getBoundingClientRect() : null;
                  const tall = [...document.querySelectorAll('main .card')]
                    .map(e => ({ r: e.getBoundingClientRect() })).filter(x => x.r.height > 1500)
                    .sort((a, b) => b.r.height - a.r.height)[0];
                  return { comps: window.__probe.comps,
                    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                    items: NeuralScene.current.vendor.revealItems.length,
                    overlayRect: o ? [Math.round(o.left), Math.round(o.top), Math.round(o.width), Math.round(o.height)] : null,
                    tallTop: tall ? Math.round(tall.r.top) : null,
                    tallH: tall ? Math.round(tall.r.height) : null,
                    viewportH: window.innerHeight };
                }""")
                lpage.wait_for_timeout(900)
                lf_mid['afterOverlays'] = lpage.evaluate("() => document.querySelectorAll('.nc-decrypt-overlay').length")
                report['r0304']['longForm'] = {
                    'comps': lf.get('comps'), 'tallCard': lf.get('tallCard'),
                    'overlays': lf.get('overlays'), 'items': lf.get('items'),
                    'overlayRect': lf.get('overlayRect'), 'mid': lf_mid,
                    'framePicks': lf_picks, 'frameSizes': [len(x[2]) for x in lf_frames[:16]]
                }
                # second pass: long table mid-transition clipped overlay
                lpage.evaluate("() => { location.hash = '#/ai'; }")
                lpage.wait_for_timeout(1200)
                lpage.evaluate("() => { window.__probe.comps = []; }")
                lpage.evaluate("() => { location.hash = '#/memory/rag'; }")
                try:
                    lpage.wait_for_function("() => document.querySelectorAll('.nc-decrypt-overlay').length > 0 && NeuralScene.current.vendor.revealItems.length > 0", timeout=2500)
                except Exception:
                    pass
                lpage.wait_for_timeout(70)
                shot(lpage, 'r0304_longtable_mid_1440.jpg')
                lt_mid = lpage.evaluate("""() => {
                  const out = document.querySelector('.nc-decrypt-overlay');
                  const o = out ? out.getBoundingClientRect() : null;
                  const card = document.querySelector('[data-lessons]');
                  const cr = card ? card.getBoundingClientRect() : null;
                  return { comps: window.__probe.comps,
                    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                    items: NeuralScene.current.vendor.revealItems.length,
                    overlayRect: o ? [Math.round(o.left), Math.round(o.top), Math.round(o.width), Math.round(o.height)] : null,
                    cardTop: cr ? Math.round(cr.top) : null,
                    cardH: cr ? Math.round(cr.height) : null,
                    viewportH: window.innerHeight };
                }""")
                lpage.wait_for_timeout(950)
                lt_mid['afterOverlays'] = lpage.evaluate("() => document.querySelectorAll('.nc-decrypt-overlay').length")
                report['r0304']['longTable'] = {
                    'pre': ltable_pre,
                    'comps': lt.get('comps'), 'rows': lt.get('rows'),
                    'tableH': lt.get('tableH'), 'cardH': lt.get('cardH'), 'cardTop': lt.get('cardTop'),
                    'overlays': lt.get('overlays'), 'items': lt.get('items'),
                    'overlayRect': lt.get('overlayRect'), 'mid': lt_mid,
                    'framePicks': lt_picks, 'frameSizes': [len(x[2]) for x in lt_frames[:16]]
                }
                report['r0304']['longErrors'] = lerrs[-4:]
                lctx2.close()
                fault(long_rows=False)
                reset()
            except Exception as e:
                report['r0304']['longError'] = str(e)[:300]
                try:
                    fault(long_rows=False)
                    reset()
                except Exception:
                    pass

            # ══ R03-05: composition, lifecycle, boot, responsive ══════════
            reset()
            ectx = browser.new_context(viewport={'width': 1440, 'height': 900})
            ectx.add_init_script(HOOK)
            epage = ectx.new_page()
            eer = []
            epage.on('pageerror', lambda e: eer.append(str(e)))
            boot(epage)
            shot(epage, 'r0305_status_composition_1440.jpg')
            comp = epage.evaluate("""() => {
              const sec = document.querySelector('.status-block.status-health');
              const card = document.querySelector('.nc-home-summary');
              const bg = document.querySelector('.nc-bg canvas');
              const vhs = document.querySelector('.nc-vhs');
              const sc = NeuralScene.current;
              const st = sc && sc.getStats ? sc.getStats() : {};
              const z = (sel) => { const el = document.querySelector(sel); return el ? getComputedStyle(el).zIndex : null; };
              return { summaryBg: card ? getComputedStyle(card).backgroundColor : null,
                       cardBg: sec ? getComputedStyle(sec).backgroundColor : null,
                       bgOpacity: bg ? getComputedStyle(bg).opacity : null,
                       vhsOpacity: (() => { const v = document.querySelector('.nc-vhs-output'); return v ? getComputedStyle(v).opacity : null; })(),
                       z: { vhs: z('.nc-vhs'), scroll: z('.nc-scroll-overlay'), sidebar: z('.app-sidebar'),
                            header: z('.main-header'), statusbar: z('.nc-statusbar'), tooltip: z('.hb-tip') },
                       autoMode: st.autoMode, effective: st.effective, budget: st.budget,
                       reasons: (st.reasons || []).slice(-4),
                       glActive: window.__probe.glCreated - window.__probe.glLost,
                       canvases: document.querySelectorAll('canvas').length,
                       overlays: document.querySelectorAll('.nc-vendor-overlay').length };
            }""")
            # lifecycle over routes + dialogs, including listener/rAF accounting
            init_life = life_stats(epage)
            routes = ['#/modules', '#/ai', '#/memory', '#/oversight', '#/access', '#/permsoc',
                      '#/how', '#/', '#/shop', '#/ai/llm', '#/memory/rag', '#/how', '#/', '#/modules']
            after_round = []
            for rnd in range(2):
                for r in routes:
                    epage.evaluate("(h) => { location.hash = h; }", r)
                    epage.wait_for_timeout(430)
                epage.wait_for_timeout(800)
                after_round.append(life_stats(epage))
            report['r0305'] = {'composition': comp,
                               'lifecycle': {'initial': init_life,
                                             'after14': after_round[0],
                                             'after28': after_round[1],
                                             'switches': len(routes) * 2},
                               'errors': eer[-4:]}
            ectx.close()

            # boot ghost normal/early and error
            bctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            bpage = bctx.new_page()
            held = []
            bpage.route('**/web/app.js*', lambda route: held.append(route))
            bpage.goto(BASE, wait_until='commit')
            bpage.wait_for_timeout(700)
            # immediate early look at splash before app-ready
            early = bpage.evaluate("""() => {
              const sp = document.querySelector('.boot-splash');
              const gh = document.querySelector('[data-boot-ghost]');
              const fb = document.querySelector('[data-boot-fallback]');
              const sr = document.querySelector('.boot-splash__sr');
              const visible = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); const cs = getComputedStyle(el); return r.width > 1 && r.height > 1 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
              return { splash: !!sp, ghostText: gh ? gh.textContent : null,
                       has404: gh ? /404/.test(gh.textContent) : null,
                       fallbackHidden: fb ? (fb.hidden || !visible(fb)) : null,
                       srVisible: sr ? visible(sr) : null,
                       bodyReady: document.body.classList.contains('app-ready') };
            }""")
            shot(bpage, 'r0305_boot_ghost_early_1440.jpg')
            try:
                bpage.unroute('**/web/app.js*')
            except Exception:
                pass
            for rq in held:
                try: rq.continue_()
                except Exception: pass
            bpage.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=22000)
            bpage.wait_for_timeout(1200)
            normal_after = bpage.evaluate("""() => ({ splashVisible: (() => { const s=document.querySelector('.boot-splash'); if(!s) return false; const cs=getComputedStyle(s); return cs.display !== 'none'; })(),
              ghostStopped: window.BootGhost ? window.BootGhost.isStopped() : null })""")
            bctx.close()
            # boot error when main bundle fails
            ectx2 = browser.new_context(viewport={'width': 1440, 'height': 900})
            epg = ectx2.new_page()
            epg.route('**/web/app.js*', lambda route: route.abort())
            epg.goto(BASE, wait_until='domcontentloaded')
            epg.wait_for_timeout(1100)
            boot_err = epg.evaluate("""() => {
              const fb = document.querySelector('[data-boot-fallback]');
              const btn = document.querySelector('.boot-splash__retry');
              const cs = fb ? getComputedStyle(fb) : null;
              return { fallbackVisible: !!(fb && !fb.hidden && cs.display !== 'none'),
                       text: fb ? (fb.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 160) : '',
                       retry: !!btn, retryText: btn ? btn.innerText.trim() : '',
                       ghostStopped: window.BootGhost ? window.BootGhost.isStopped() : null,
                       has404: (() => { const gh=document.querySelector('[data-boot-ghost]'); return gh ? /404/.test(gh.textContent) : null; })() };
            }""")
            shot(epg, 'r0305_boot_error_1440.jpg')
            ectx2.close()
            report['r0305']['boot'] = {'early': early, 'normalAfter': normal_after, 'error': boot_err}

            # reduced motion
            rctx = browser.new_context(viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
            rctx.add_init_script(HOOK)
            rpage = rctx.new_page()
            rpage.goto(BASE, wait_until='domcontentloaded')
            rpage.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)
            rpage.wait_for_timeout(2200)
            rpage.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed()
            rpage.wait_for_timeout(400)
            rm_status = rpage.evaluate("""() => { const sc=NeuralScene.current; const hb=document.querySelector('.hb-ascii'); return {
              reduced: sc ? sc.reduced : null,
              scrollOverlay: document.querySelectorAll('.nc-scroll-overlay').length,
              heartbeatRows: hb ? (hb.textContent || '').split('\\n').length : 0,
              heartbeatInk: hb ? [...(hb.textContent || '')].filter(ch => /[─│╭╮╰╯╷┴]/.test(ch)).length : 0,
              effective: sc && sc.getStats ? sc.getStats().effective : null }; }""")
            shot(rpage, 'r0305_reduced_1440.jpg', rpage.locator('[data-status-health]'))
            rpage.evaluate("() => { location.hash = '#/ai'; }")
            rpage.wait_for_timeout(1000)
            rm_ai = rpage.evaluate("""() => { const sc=NeuralScene.current; return {
              decryptOverlay: document.querySelectorAll('.nc-decrypt-overlay').length,
              revealItems: sc ? sc.vendor.revealItems.length : null,
              scrollOverlay: document.querySelectorAll('.nc-scroll-overlay').length,
              hash: location.hash, effective: sc && sc.getStats ? sc.getStats().effective : null }; }""")
            rm = dict(rm_status); rm['afterNavigate'] = rm_ai
            rctx.close()
            report['r0305']['reduced'] = rm

            # responsive checks (no overflow, bar/heartbeat fit, typography floor)
            resp = {}
            for name, w, h, mobile in [('1440x900', 1440, 900, False), ('1024x768', 1024, 768, False),
                                       ('768x1024', 768, 1024, False), ('600x800', 600, 800, False),
                                       ('390x844', 390, 844, True), ('320x700', 320, 700, True),
                                       ('844x390', 844, 390, True)]:
                xctx = browser.new_context(viewport={'width': w, 'height': h}, has_touch=mobile,
                                           is_mobile=mobile, device_scale_factor=1)
                xctx.add_init_script(HOOK)
                xp = xctx.new_page()
                boot(xp)
                xres = xp.evaluate("""() => {
                  const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
                  const pre = document.querySelector('.hb-ascii');
                  const rows = pre ? (pre.textContent || '').split('\\n') : [];
                  const srv = document.querySelector('.status-server__bars');
                  const kpi = document.querySelector('.nc-home-summary .nc-kpis');
                  const tiny = [...document.querySelectorAll('main.scroll-area *')].filter((e) => {
                    if (!vis(e) || e.children.length) return false;
                    const t = (e.textContent || '').trim();
                    if (t.length < 2) return false;
                    return parseFloat(getComputedStyle(e).fontSize) < 11.9;
                  }).length;
                  return {
                    overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
                    mainOverflowX: (() => { const m=document.querySelector('main.scroll-area'); return m ? m.scrollWidth > m.clientWidth + 2 : null; })(),
                    hb: pre ? { rows: rows.length, cols: Math.max(...rows.map(l => l.length)),
                                compact: rows.length > 15, fits: pre.scrollWidth <= pre.clientWidth + 1,
                                w: Math.round(pre.getBoundingClientRect().width) } : null,
                    serverFits: srv ? srv.scrollWidth <= srv.clientWidth + 1 : null,
                    serverW: srv ? Math.round(srv.getBoundingClientRect().width) : null,
                    kpiCols: kpi ? getComputedStyle(kpi).gridTemplateColumns : null,
                    tinyText: tiny,
                    coarse: matchMedia('(pointer: coarse)').matches
                  };
                }""")
                # sample route overflow too
                route_overflow = {}
                for r, rn in [('#/ai', 'ai'), ('#/memory', 'memory'), ('#/oversight', 'oversight'),
                              ('#/modules', 'modules'), ('#/shop', 'shop'), ('#/how', 'help')]:
                    xp.evaluate("(h) => { location.hash = h; }", r)
                    xp.wait_for_timeout(950)
                    route_overflow[rn] = xp.evaluate("""() => {
                      const nvis = [...document.querySelectorAll('.nc-ascii.nc-progress')].filter((e) => { const r=e.getBoundingClientRect(); return r.width>2&&r.height>2; });
                      return { overflowX: document.documentElement.scrollWidth > window.innerWidth + 2,
                               barsOver: nvis.filter((e) => e.scrollWidth > e.clientWidth + 1).length,
                               legacy: [...document.querySelectorAll('.progress,.ctl-progress__track')].filter((e) => { const r=e.getBoundingClientRect(); return r.width>2&&r.height>2; }).length };
                    }""")
                    if rn == 'oversight' and name in ('390x844', '320x700'):
                        xp.wait_for_timeout(450)
                        route_overflow[rn]['bars'] = xp.evaluate("""() => {
                          const nvis = [...document.querySelectorAll('.nc-ascii.nc-progress')].filter((e) => { const r=e.getBoundingClientRect(); return r.width>2&&r.height>2; });
                          return nvis.map((e) => ({ text: (e.innerText || '').trim(),
                            sw: e.scrollWidth, cw: e.clientWidth,
                            w: Math.round(e.getBoundingClientRect().width),
                            fits: e.scrollWidth <= e.clientWidth + 1 }));
                        }""")
                        route_overflow[rn]['fitPx'] = xp.evaluate("() => window.__adminbotVm ? window.__adminbotVm.neuralBarFitPx : null")
                        route_overflow[rn]['chPx'] = xp.evaluate("() => window.__adminbotVm ? window.__adminbotVm.neuralBarChPx : null")
                        shot(xp, 'r0305_oversight_%d.jpg' % w)
                xres['routes'] = route_overflow
                resp[name] = xres
                if name == '320x700':
                    xp.evaluate("() => { location.hash = '#/'; }")
                    xp.wait_for_timeout(1300)
                    shot(xp, 'r0305_status_320.jpg')
                if name == '390x844':
                    xp.evaluate("() => { location.hash = '#/'; }")
                    xp.wait_for_timeout(1300)
                    xp.locator('.nc-home-summary').scroll_into_view_if_needed()
                    xp.wait_for_timeout(300)
                    shot(xp, 'r0305_status_390.jpg')
                xctx.close()
            report['r0305']['responsive'] = resp
            # 320x720 Memory compare capture (matches baseline_memory_320 320x720)
            try:
                cmctx = browser.new_context(viewport={'width': 320, 'height': 720},
                                            has_touch=True, is_mobile=True, device_scale_factor=1)
                cmctx.add_init_script(HOOK)
                cmpage = cmctx.new_page()
                cmpage.goto(BASE, wait_until='domcontentloaded')
                cmpage.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=22000)
                cmpage.wait_for_timeout(2200)
                cmpage.evaluate("() => { location.hash = '#/memory'; }")
                cmpage.wait_for_timeout(2200)
                shot(cmpage, 'r0305_memory_320x720.jpg')
                cmctx.close()
            except Exception as e:
                report['r0305']['compareMemoryError'] = str(e)[:160]

            # R03-06 local evidence status (live Telegram/production not verified)
            report['r0306'] = {
                'local_rendered_populated_app': True,
                'viewport_matrix': list(resp.keys()),
                'live_telegram_mini_app': 'NOT_VERIFIED: candidate not deployed; production remains baseline 2.58.368; gateway/profile untouched',
                'production_smoke': 'NOT_VERIFIED: no deployment in Builder role',
                'gateway_reference': '/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-03/gateway/gateway-diagnosis.md'
            }
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            pass
    out = EV / 'raw' / 'candidate_measurements.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    print('WROTE', out, 'bytes', out.stat().st_size)
    print('shots', len(list((EV / 'shots').glob('*.jpg'))), 'frames', len(list((EV / 'frames').glob('*.jpg'))))


if __name__ == '__main__':
    main()
