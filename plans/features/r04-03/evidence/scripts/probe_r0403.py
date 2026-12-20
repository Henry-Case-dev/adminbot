#!/usr/bin/env python3
"""R04-03 Particle Select evidence probe (before/after, loopback fixture only).

Serves real web/ files from --root through the reviewer fixture and records
actual geometry/row alignment/focus/selection/lifecycle measurements + compact
JPEG shots/frames. No production, Telegram, network or secrets.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

REPO = pathlib.Path(__file__).resolve().parents[5]
DEFAULT_FIXTURE = REPO / 'plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py'
WIDTHS = [
    (320, 700, True),
    (390, 844, True),
    (768, 1024, False),
    (1024, 768, False),
    (1440, 900, False),
]
HOOK = """(() => {
  window.__probe = { glCreated: 0, glLost: 0 };
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    const ctx = orig.call(this, type, opts);
    if (ctx && type === 'webgl2' && !ctx.__r0403Tracked) {
      ctx.__r0403Tracked = true;
      window.__probe.glCreated++;
      try {
        const ext = ctx.getExtension('WEBGL_lose_context');
        if (ext && !ext.__r0403Tracked) {
          ext.__r0403Tracked = true;
          const old = ext.loseContext.bind(ext);
          let done = false;
          ext.loseContext = function() { if (!done) { done = true; window.__probe.glLost++; } return old(); };
        }
      } catch (e) {}
    }
    return ctx;
  };
})();"""

STATS_JS = """(samplePixels) => {
  const rectOf = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return [+r.left.toFixed(2), +r.top.toFixed(2), +r.width.toFixed(2), +r.height.toFixed(2)]; };
  const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); const cs = getComputedStyle(el); return r.width > 1 && r.height > 1 && cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity || '1') > 0; };
  const panel = document.querySelector('#scope-panel');
  const effect = document.querySelector('.nc-scope-select-effect');
  const canvas = effect && effect.querySelector('.cui-ps-canvas');
  const trig = document.querySelector('.scope-trigger');
  const out = {
    route: location.hash,
    trigger: trig ? rectOf(trig) : null,
    triggerName: document.querySelector('.scope-name') ? document.querySelector('.scope-name').textContent.trim() : null,
    activeKey: (document.querySelector('.scope-wrap') || panel || {}).getAttribute
      ? ((document.querySelector('.scope-wrap') || panel).getAttribute('data-scope-active-key')) : null,
    focus: document.activeElement ? (document.activeElement.className || document.activeElement.tagName) : null,
    focusIsTrigger: !!(document.activeElement && document.activeElement.classList && document.activeElement.classList.contains('scope-trigger')),
    panel: null,
    effect: null,
    rows: null,
    oneInteractiveList: [...document.querySelectorAll('[role="listbox"]')].filter(vis).length,
  };
  if (panel) {
    const pcs = getComputedStyle(panel);
    out.panel = {
      present: true,
      visible: vis(panel),
      rect: rectOf(panel),
      placement: panel.getAttribute('data-placement'),
      style: panel.getAttribute('style'),
      position: pcs.position,
      options: [...panel.querySelectorAll('.scope-option')].map((o) => {
        const title = o.querySelector('.scope-option__title');
        return {
          key: o.getAttribute('data-scope-key'),
          title: title ? title.textContent.trim() : (o.textContent || '').trim().slice(0, 80),
          selected: o.getAttribute('aria-selected') === 'true',
          role: o.getAttribute('role'),
          rect: rectOf(o),
          titleRect: title ? rectOf(title) : null,
        };
      }),
      searchPresent: !!panel.querySelector('input[type="search"]'),
      searchValue: panel.querySelector('input[type="search"]') ? panel.querySelector('input[type="search"]').value : null,
    };
  } else {
    out.panel = { present: false, visible: false };
  }
  const decOpts = effect ? [...effect.querySelectorAll('.cui-ps-option')] : [];
  if (effect) {
    const pop = effect.querySelector('.cui-ps-popup');
    const host = effect.querySelector('.cui-ps-host');
    const ps = effect.querySelector('.cui-ps');
    out.effect = {
      present: true,
      rootCount: document.querySelectorAll('.nc-scope-select-effect').length,
      rect: rectOf(effect),
      canvasRect: rectOf(canvas),
      canvasDisplay: canvas ? getComputedStyle(canvas).display : null,
      canvasPixels: canvas ? [canvas.width, canvas.height] : null,
      hostTag: host ? host.tagName : null,
      popupRect: rectOf(pop),
      popupRole: pop ? pop.getAttribute('role') : null,
      popupAriaHidden: pop ? pop.getAttribute('aria-hidden') : null,
      rootAriaHidden: effect.getAttribute('aria-hidden'),
      rootInert: effect.hasAttribute('inert'),
      triggerRole: effect.querySelector('.cui-ps-trigger') ? effect.querySelector('.cui-ps-trigger').getAttribute('role') : null,
      triggerTabindex: effect.querySelector('.cui-ps-trigger') ? effect.querySelector('.cui-ps-trigger').tabIndex : null,
      triggerPointerEvents: effect.querySelector('.cui-ps-trigger') ? getComputedStyle(effect.querySelector('.cui-ps-trigger')).pointerEvents : null,
      openAttr: ps ? ps.hasAttribute('data-open') : null,
      decRoleCount: effect.querySelectorAll('[role="listbox"], [role="option"], [role="combobox"]').length,
      decInputs: effect.querySelectorAll('input, textarea, [contenteditable="true"]').length,
      decOptions: decOpts.map((o) => ({
        text: (o.textContent || '').trim(),
        selected: o.getAttribute('aria-selected') === 'true',
        role: o.getAttribute('role'),
        rect: rectOf(o),
        textRect: rectOf(o.querySelector('.cui-ps-text')),
      })),
    };
    // Canvas alpha counts by region without changing product state.
    if (samplePixels && canvas && canvas.width > 0 && canvas.height > 0) {
      try {
        const c = document.createElement('canvas');
        c.width = Math.min(canvas.width, 520);
        c.height = Math.min(canvas.height, 520);
        const sx = c.width / canvas.width, sy = c.height / canvas.height;
        const ctx = c.getContext('2d');
        ctx.drawImage(canvas, 0, 0, c.width, c.height);
        const d = ctx.getImageData(0, 0, c.width, c.height).data;
        const cr = canvas.getBoundingClientRect();
        const region = (rr) => {
          if (!rr || cr.width <= 0 || cr.height <= 0) return null;
          const x0 = Math.max(0, Math.floor((rr[0] - cr.left) / cr.width * c.width));
          const y0 = Math.max(0, Math.floor((rr[1] - cr.top) / cr.height * c.height));
          const x1 = Math.min(c.width, Math.ceil((rr[0] + rr[2] - cr.left) / cr.width * c.width));
          const y1 = Math.min(c.height, Math.ceil((rr[1] + rr[3] - cr.top) / cr.height * c.height));
          let any = 0, bright = 0, total = 0;
          for (let y = Math.max(0, y0); y < y1; y++) {
            for (let x = Math.max(0, x0); x < x1; x++) {
              total++;
              const a = d[(y * c.width + x) * 4 + 3];
              if (a > 10) any++;
              if (a > 100) bright++;
            }
          }
          return { any, bright, total };
        };
        let any = 0, bright = 0;
        for (let i = 3; i < d.length; i += 4) { if (d[i] > 10) any++; if (d[i] > 100) bright++; }
        out.effect.pixels = {
          any, bright, sampled: c.width * c.height,
          inPanel: panel ? region(rectOf(panel)) : null,
          inTrigger: trig ? region(rectOf(trig)) : null,
        };
      } catch (e) { out.effect.pixels = { error: String(e) }; }
    }
  } else {
    out.effect = { present: false, rootCount: 0 };
  }
  const pr = panel ? rectOf(panel) : null;
  const er = out.effect.rect;
  if (pr && er) {
    out.panelEffectDiff = {
      left: +(er[0] - pr[0]).toFixed(2),
      top: +(er[1] - pr[1]).toFixed(2),
      width: +(er[2] - pr[2]).toFixed(2),
      height: +(er[3] - pr[3]).toFixed(2),
      maxAbs: +Math.max(Math.abs(er[0] - pr[0]), Math.abs(er[1] - pr[1]), Math.abs(er[2] - pr[2]), Math.abs(er[3] - pr[3])).toFixed(2),
    };
  }
  if (panel) {
    const real = [...panel.querySelectorAll('.scope-option')];
    const dec = decOpts;
    let maxDiff = 0;
    const rows = real.map((o, i) => {
      const r = o.getBoundingClientRect();
      const title = o.querySelector('.scope-option__title');
      const tr = title ? title.getBoundingClientRect() : r;
      const d = dec[i];
      const row = {
        key: o.getAttribute('data-scope-key'),
        title: title ? title.textContent.trim() : (o.textContent || '').trim().slice(0, 80),
        realSelected: o.getAttribute('aria-selected') === 'true',
        realRect: [+r.left.toFixed(2), +r.top.toFixed(2), +r.width.toFixed(2), +r.height.toFixed(2)],
        decSelected: d ? d.getAttribute('aria-selected') === 'true' : null,
        decText: d ? d.textContent.trim() : null,
        rowDiff: null,
        titleDiff: null,
      };
      if (d && d.getBoundingClientRect) {
        const dr = d.getBoundingClientRect();
        row.rowDiff = {
          left: +(dr.left - r.left).toFixed(2), top: +(dr.top - r.top).toFixed(2),
          width: +(dr.width - r.width).toFixed(2), height: +(dr.height - r.height).toFixed(2),
        };
        maxDiff = Math.max(maxDiff, Math.abs(dr.left - r.left), Math.abs(dr.top - r.top));
        const t = d.querySelector('.cui-ps-text');
        if (t) {
          const dt = t.getBoundingClientRect();
          row.titleDiff = {
            left: +(dt.left - tr.left).toFixed(2), top: +(dt.top - tr.top).toFixed(2),
            width: +(dt.width - tr.width).toFixed(2), height: +(dt.height - tr.height).toFixed(2),
          };
          maxDiff = Math.max(maxDiff, Math.abs(dt.left - tr.left), Math.abs(dt.top - tr.top));
        }
      }
      return row;
    });
    out.rows = { count: real.length, decCount: dec.length, maxAbsDiff: +maxDiff.toFixed(2), rows };
  }
  return out;
}"""

PIXELS_JS = """() => {
  const c = document.querySelector('.nc-scope-select-effect .cui-ps-canvas');
  if (!c || !c.width || !c.height) return 0;
  try {
    const cv = document.createElement('canvas');
    cv.width = Math.min(c.width, 260); cv.height = Math.min(c.height, 260);
    const x = cv.getContext('2d'); x.drawImage(c, 0, 0, cv.width, cv.height);
    const d = x.getImageData(0, 0, cv.width, cv.height).data;
    let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 10) n++;
    return n;
  } catch (e) { return 0; }
}"""


FRAME_SAMPLER_JS = """() => {
  window.__openSamples = [];
  window.__openPixels = null;
  window.__openFirstData = null;
  const t0 = performance.now();
  const sampleCanvas = () => {
    const c = document.querySelector('.nc-scope-select-effect .cui-ps-canvas');
    if (!c || !c.width || !c.height) return 0;
    try {
      const cv = document.createElement('canvas');
      cv.width = Math.min(c.width, 260); cv.height = Math.min(c.height, 260);
      const x = cv.getContext('2d');
      x.drawImage(c, 0, 0, cv.width, cv.height);
      const d = x.getImageData(0, 0, cv.width, cv.height).data;
      let any = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 10) any++;
      if (any > 0 && !window.__openPixels) {
        const panel = document.querySelector('#scope-panel');
        const trig = document.querySelector('.scope-trigger');
        const cr = c.getBoundingClientRect();
        const region = (rr) => {
          if (!rr || cr.width <= 0 || cr.height <= 0) return null;
          const r0 = rr.left, r1 = rr.top, r2 = rr.width, r3 = rr.height;
          const x0 = Math.max(0, Math.floor((r0 - cr.left) / cr.width * cv.width));
          const y0 = Math.max(0, Math.floor((r1 - cr.top) / cr.height * cv.height));
          const x1 = Math.min(cv.width, Math.ceil((r0 + r2 - cr.left) / cr.width * cv.width));
          const y1 = Math.min(cv.height, Math.ceil((r1 + r3 - cr.top) / cr.height * cv.height));
          let a = 0, b = 0, total = 0;
          for (let y = Math.max(0, y0); y < y1; y++) for (let x = Math.max(0, x0); x < x1; x++) {
            total++;
            const al = d[(y * cv.width + x) * 4 + 3];
            if (al > 10) a++; if (al > 100) b++;
          }
          return { any: a, bright: b, total };
        };
        let bright = 0;
        for (let i = 3; i < d.length; i += 4) if (d[i] > 100) bright++;
        window.__openPixels = {
          any, bright, sampled: cv.width * cv.height,
          inPanel: panel ? region(panel.getBoundingClientRect()) : null,
          inTrigger: trig ? region(trig.getBoundingClientRect()) : null,
        };
        try { window.__openFirstData = c.toDataURL('image/png'); } catch (e) {}
      }
      return any;
    } catch (e) { return 0; }
  };
  document.querySelector('.scope-trigger').click();
  let frames = 0;
  function step() {
    const any = sampleCanvas();
    const dt = Math.round(performance.now() - t0);
    window.__openSamples.push({ dt, any });
    frames++;
    if (frames < 45 && dt < 2500) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}"""

OPEN_SAMPLER_JS = FRAME_SAMPLER_JS


def post(api, path, body):
    req = urllib.request.Request(api + path, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        return urllib.request.urlopen(req, timeout=8).read().decode()
    except Exception as e:
        return str(e)


def wait_server(base, timeout=12):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(base, timeout=1).read(32)
            return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError('fixture did not start: ' + base)


def shot(page, path, quality=76):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(path), type='jpeg', quality=quality)
        return str(path)
    except Exception as e:
        return 'ERROR: %s' % e


def stats(page, pixels=False):
    return page.evaluate(STATS_JS, pixels)


def open_frame(page, ev, tag, width):
    """Open scope, capture at the first visible rAF + frame screenshot."""
    import base64
    page.evaluate(OPEN_SAMPLER_JS)
    got_frame = False
    try:
        page.wait_for_function("() => !!window.__openFirstData", timeout=2600)
        got_frame = True
    except Exception:
        pass
    shot(page, ev / 'frames' / f'{tag}_{width}_open.jpg')
    page.wait_for_timeout(1500)
    frame = page.evaluate("""() => ({
      samples: window.__openSamples || [],
      pixels: window.__openPixels,
      firstData: window.__openFirstData,
    })""")
    data_url = frame.pop('firstData', None)
    if data_url and data_url.startswith('data:image/png;base64,'):
        raw = base64.b64decode(data_url.split(',', 1)[1])
        (ev / 'frames' / f'{tag}_{width}_open_canvas.png').write_bytes(raw)
        frame['canvas_frame'] = f'frames/{tag}_{width}_open_canvas.png'
    samples = frame.get('samples') or []
    frame['visibleFrames'] = sum(1 for x in samples if (x.get('any') or 0) > 0)
    frame['maxAny'] = max([(x.get('any') or 0) for x in samples] or [0])
    frame['firstAnyAt'] = next((x.get('dt') for x in samples if (x.get('any') or 0) > 0), None)
    frame.pop('samples', None)
    frame['got_frame'] = got_frame
    return frame


def boot(page, base, route=''):
    page.goto(base + route, wait_until='domcontentloaded')
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=25000)
    page.wait_for_timeout(2800)


def open_scope(page):
    page.evaluate("() => { const t = document.querySelector('.scope-trigger'); if (t) t.click(); }")


def wait_effect_visible(page, timeout=1800):
    try:
        page.wait_for_function(PIXELS_JS, timeout=timeout)
        return True
    except Exception:
        return False


def mobile_scenario(page, base, tag, ev, width, height):
    """Acceptance scenario on a phone-sized context (320/390)."""
    res = {}
    boot(page, base)
    open_scope(page)
    page.wait_for_timeout(160)
    res['open_mid'] = stats(page)
    page.wait_for_timeout(600)
    res['open_settled'] = stats(page)

    # choose second chat (Мастерская in the fixture), reopen
    opt = page.locator('#scope-panel .scope-option').filter(has_text='Мастерская')
    if opt.count() == 0:
        opt = page.locator('#scope-panel .scope-option').nth(1)
    opt.first.click()
    page.wait_for_timeout(350)
    res['after_pick'] = stats(page)
    open_scope(page)
    page.wait_for_timeout(200)
    res['reopened'] = stats(page)
    shot(page, ev / 'shots' / f'{tag}_{width}_reopened.jpg')

    # filter, clear (no reopen restart)
    before_root = page.evaluate("() => { const e=document.querySelector('.nc-scope-select-effect'); return e ? (window.__r0403Root = e, true) : false; }")
    page.fill('#scope-panel input[type="search"]', 'Тест')
    page.wait_for_timeout(220)
    res['filtered'] = stats(page)
    res['filtered_same_root'] = page.evaluate("() => document.querySelector('.nc-scope-select-effect') === window.__r0403Root")
    shot(page, ev / 'shots' / f'{tag}_{width}_filtered.jpg')
    page.fill('#scope-panel input[type="search"]', '')
    page.wait_for_timeout(220)
    res['cleared'] = stats(page)
    res['cleared_same_root'] = page.evaluate("() => document.querySelector('.nc-scope-select-effect') === window.__r0403Root")

    # keyboard: focus search + viewport height change (keyboard-like) + orientation-like resize
    page.locator('#scope-panel input[type="search"]').focus()
    page.wait_for_timeout(80)
    page.set_viewport_size({'width': width, 'height': max(320, int(height * 0.62))})
    page.wait_for_timeout(350)
    res['keyboard_height'] = stats(page)
    shot(page, ev / 'shots' / f'{tag}_{width}_keyboard.jpg')
    page.set_viewport_size({'width': height, 'height': width})
    page.wait_for_timeout(350)
    res['orientation'] = stats(page)
    page.set_viewport_size({'width': width, 'height': height})
    page.wait_for_timeout(350)
    res['restored_viewport'] = stats(page)

    # Escape restores focus to header trigger
    page.locator('#scope-panel input[type="search"]').focus()
    page.keyboard.press('Escape')
    page.wait_for_timeout(250)
    res['escape'] = stats(page)
    page.wait_for_timeout(1200)
    res['escape_after_animation'] = stats(page)

    # Back closes and returns focus
    open_scope(page)
    page.wait_for_timeout(200)
    res['before_back'] = stats(page)
    page.evaluate("() => { if (window.__adminbotVm && typeof window.__adminbotVm.goBack === 'function') window.__adminbotVm.goBack(); else document.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true})); }")
    page.wait_for_timeout(250)
    res['back'] = stats(page)
    page.wait_for_timeout(1300)
    res['back_after_animation'] = stats(page)

    # Enter from real search/keyboard selects focused option
    open_scope(page)
    page.wait_for_timeout(200)
    page.locator('#scope-panel input[type="search"]').focus()
    page.keyboard.press('ArrowDown')
    page.keyboard.press('Enter')
    page.wait_for_timeout(280)
    res['enter_pick'] = stats(page)

    # rapid 10x reopen/close: old animation/observers must be canceled
    max_roots = 0
    for _ in range(10):
        open_scope(page)
        page.wait_for_timeout(45)
        roots = page.evaluate("() => document.querySelectorAll('.nc-scope-select-effect').length")
        max_roots = max(max_roots, roots)
        page.evaluate("() => { const i=document.querySelector('#scope-panel input'); if (i) { i.focus(); i.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true})); } }")
        page.wait_for_timeout(45)
    page.wait_for_timeout(1400)
    res['rapid'] = {
      'max_roots_during': max_roots,
      'state': stats(page),
      'gl': page.evaluate("() => window.__probe"),
    }

    # section change cancels effect and closes panel
    open_scope(page)
    page.wait_for_timeout(200)
    res['before_route'] = stats(page)
    page.evaluate("() => { location.hash = '#/ai'; }")
    page.wait_for_timeout(600)
    res['route_change'] = stats(page)
    return res


def desktop_scenario(page, base, tag, ev, width, height):
    res = {}
    boot(page, base)
    open_scope(page)
    page.wait_for_timeout(160)
    res['open_mid'] = stats(page)
    page.wait_for_timeout(600)
    res['open_settled'] = stats(page)

    # reopen after selecting second chat
    opt = page.locator('#scope-panel .scope-option').filter(has_text='Мастерская')
    if opt.count() == 0:
        opt = page.locator('#scope-panel .scope-option').nth(1)
    opt.first.click()
    page.wait_for_timeout(300)
    res['after_pick'] = stats(page)
    open_scope(page)
    page.wait_for_timeout(200)
    res['reopened'] = stats(page)
    shot(page, ev / 'shots' / f'{tag}_{width}_reopened.jpg')

    # filter/clear and keyboard geometry
    page.evaluate("() => { const e=document.querySelector('.nc-scope-select-effect'); window.__r0403Root = e; }")
    page.fill('#scope-panel input[type="search"]', 'Тест')
    page.wait_for_timeout(220)
    res['filtered'] = stats(page)
    res['filtered_same_root'] = page.evaluate("() => document.querySelector('.nc-scope-select-effect') === window.__r0403Root")
    page.fill('#scope-panel input[type="search"]', '')
    page.wait_for_timeout(220)
    res['cleared'] = stats(page)
    res['cleared_same_root'] = page.evaluate("() => document.querySelector('.nc-scope-select-effect') === window.__r0403Root")

    # viewport height change + resize; geometry must follow panel (dropdown top/bottom/edge)
    page.set_viewport_size({'width': width, 'height': 360})
    page.wait_for_timeout(350)
    res['short_viewport'] = stats(page)
    page.set_viewport_size({'width': width, 'height': height})
    page.wait_for_timeout(350)
    res['restored_viewport'] = stats(page)

    # Escape / Back
    page.locator('#scope-panel input[type="search"]').focus()
    page.keyboard.press('Escape')
    page.wait_for_timeout(220)
    res['escape'] = stats(page)
    page.wait_for_timeout(1200)
    res['escape_after_animation'] = stats(page)

    open_scope(page)
    page.wait_for_timeout(200)
    page.evaluate("() => { if (window.__adminbotVm && typeof window.__adminbotVm.goBack === 'function') window.__adminbotVm.goBack(); }")
    page.wait_for_timeout(240)
    res['back'] = stats(page)
    page.wait_for_timeout(1300)
    res['back_after_animation'] = stats(page)

    # rapid 10x
    max_roots = 0
    for _ in range(10):
        open_scope(page)
        page.wait_for_timeout(45)
        roots = page.evaluate("() => document.querySelectorAll('.nc-scope-select-effect').length")
        max_roots = max(max_roots, roots)
        page.evaluate("() => { const i=document.querySelector('#scope-panel input'); if (i) { i.focus(); i.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true})); } }")
        page.wait_for_timeout(45)
    page.wait_for_timeout(1400)
    res['rapid'] = {
      'max_roots_during': max_roots,
      'state': stats(page),
      'gl': page.evaluate("() => window.__probe"),
    }
    # route change
    open_scope(page)
    page.wait_for_timeout(200)
    page.evaluate("() => { location.hash = '#/ai'; }")
    page.wait_for_timeout(600)
    res['route_change'] = stats(page)
    return res


def width_run(pw_browser, base, tag, ev, width, height, mobile, prefs=None):
    ctx_args = dict(viewport={'width': width, 'height': height}, device_scale_factor=1,
                    has_touch=mobile, is_mobile=mobile)
    if prefs:
        ctx_args['reduced_motion'] = prefs
    ctx = pw_browser.new_context(**ctx_args)
    page = ctx.new_page()
    page.add_init_script(HOOK)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    try:
        post(base.rstrip('/')[:-4] if base.endswith('/web/') else base, '/__test/reset', {})
    except Exception:
        pass
    out = {}
    try:
        boot(page, base)
        out['initial'] = stats(page)
        frame = open_frame(page, ev, tag, width)
        out['open_frame'] = frame
        out['effect_visible'] = bool(frame.get('visibleFrames'))
        out['open_mid'] = stats(page)
        if frame.get('pixels'):
            out['open_mid'].setdefault('effect', {})['pixels'] = frame['pixels']
        page.wait_for_timeout(600)
        out['open_settled'] = stats(page)
        shot(page, ev / 'shots' / f'{tag}_{width}_open_settled.jpg')
        if mobile:
            out['scenario'] = mobile_scenario(page, base, tag, ev, width, height)
        else:
            out['scenario'] = desktop_scenario(page, base, tag, ev, width, height)
    except Exception as e:
        out['error'] = str(e)
    out['page_errors'] = errors
    ctx.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=str(REPO))
    ap.add_argument('--port', type=int, default=9517)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--out', default=str(REPO / 'plans/features/r04-03/evidence'))
    ap.add_argument('--fixture', default=str(DEFAULT_FIXTURE))
    ap.add_argument('--no-spawn', action='store_true')
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    ev = pathlib.Path(args.out).resolve()
    (ev / 'raw').mkdir(parents=True, exist_ok=True)
    (ev / 'shots').mkdir(parents=True, exist_ok=True)
    (ev / 'frames').mkdir(parents=True, exist_ok=True)
    base = f'http://127.0.0.1:{args.port}/web/'
    proc = None
    if not args.no_spawn:
        proc = subprocess.Popen(
            [sys.executable, args.fixture, '--port', str(args.port), '--root', str(root)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_server(base)
    report = {
        'tag': args.tag,
        'root': str(root),
        'port': args.port,
        'widths': {},
        'reduced_motion': {},
        'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--no-sandbox', '--use-gl=angle',
                                               '--use-angle=swiftshader',
                                               '--enable-unsafe-swiftshader',
                                               '--disable-dev-shm-usage'])
            report['browser_version'] = browser.version
            for (w, h, mobile) in WIDTHS:
                print(f'[{args.tag}] width {w}x{h} mobile={mobile}', flush=True)
                report['widths'][str(w)] = width_run(browser, base, args.tag, ev, w, h, mobile)
            # reduced motion: no particle effect layer, real list works
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1,
                                      has_touch=True, is_mobile=True, reduced_motion='reduce')
            pg = ctx.new_page()
            pg.add_init_script(HOOK)
            boot(pg, base)
            open_scope(pg)
            pg.wait_for_timeout(300)
            report['reduced_motion']['390'] = {
                'state': stats(pg),
                'option_count': pg.locator('#scope-panel .scope-option').count(),
            }
            shot(pg, ev / 'shots' / f'{args.tag}_390_reduced.jpg')
            ctx.close()
            browser.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
    out = ev / 'raw' / f'probe_{args.tag}.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print('wrote', out)


if __name__ == '__main__':
    main()
