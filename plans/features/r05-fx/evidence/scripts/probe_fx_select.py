#!/usr/bin/env python3
"""R05-FX-02 rendered probe: real web/ + loopback synthetic fixture.

Records scope menu geometry/readability, passive particle layer coverage,
hover/selection following, scroll/resize/filter/keyboard/cleanup and Android
sheet behavior. Use --root to compare base worktree vs candidate.
"""
from __future__ import annotations
import argparse, base64, json, pathlib, socket, subprocess, sys, time, traceback, urllib.request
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
})();"""

MEASURE_JS = r"""(opts) => {
  opts = opts || {};
  const panel = document.querySelector('#scope-panel');
  const eff = document.querySelector('.nc-scope-select-effect');
  const cv = eff && eff.querySelector('.cui-ps-canvas');
  const host = eff && eff.querySelector('.cui-ps-host');
  const pop = eff && eff.querySelector('.cui-ps-popup');
  const rect = (e) => { if (!e) return null; const q = e.getBoundingClientRect(); return [+q.left.toFixed(2), +q.top.toFixed(2), +q.width.toFixed(2), +q.height.toFixed(2)]; };
  const vis = (e) => { if (!e) return null; const cs = getComputedStyle(e); return { display: cs.display, visibility: cs.visibility, opacity: cs.opacity, bg: cs.backgroundColor, z: cs.zIndex, overflow: cs.overflow, position: cs.position }; };
  const bgAlpha = (s) => {
    if (!s) return null;
    if (s === 'transparent') return 0;
    const m = /rgba?\(([^)]+)\)/.exec(s);
    if (!m) return null;
    const p = m[1].split(',').map(x => parseFloat(x));
    return p.length > 3 ? p[3] : 1;
  };
  const rows = [];
  let maxRowDiff = 0;
  let maxTitleDiff = 0;
  let decRows = [];
  let hoveredKey = null;
  if (eff) decRows = [...eff.querySelectorAll('.cui-ps-option')];
  if (panel) {
    const real = [...panel.querySelectorAll('.scope-option')];
    for (let i = 0; i < real.length; i++) {
      const o = real[i];
      const r = o.getBoundingClientRect();
      if (!(r.width > 1 && r.height > 1)) continue;
      const title = o.querySelector('.scope-option__title');
      const sub = o.querySelector('.scope-option > span:not(.scope-initial):not(.badge) > span:not(.scope-option__title)');
      const badge = o.querySelector('.badge');
      const key = o.getAttribute('data-scope-key');
      const tr = title ? title.getBoundingClientRect() : r;
      const tcs = title ? getComputedStyle(title) : null;
      const scs = sub ? getComputedStyle(sub) : null;
      const inVp = r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
      let isHover = false;
      try { isHover = o.matches(':hover'); } catch (eHov) {}
      if (isHover) hoveredKey = key;
      const row = {
        key: key, text: (title && title.textContent || '').trim().slice(0, 90),
        selected: o.getAttribute('aria-selected') === 'true',
        activeClass: o.classList && o.classList.contains('active'),
        hovered: isHover,
        rect: rect(o), titleRect: rect(title),
        titleFill: tcs ? tcs.webkitTextFillColor : null,
        titleColor: tcs ? tcs.color : null,
        titleMasked: title ? title.hasAttribute('data-nc-scroll-mask') : false,
        subtitle: sub ? (sub.textContent || '').trim().slice(0, 60) : '',
        subtitleRect: rect(sub), subtitleColor: scs ? scs.color : null,
        subtitleDisplay: scs ? scs.display : null,
        badgeVisible: !!(badge && badge.getBoundingClientRect().width > 1),
        inViewport: inVp,
      };
      const dec = decRows.find(d => d.getAttribute('data-scope-key') === key) || decRows[i];
      if (dec) {
        const dr = dec.getBoundingClientRect();
        const dt = dec.querySelector('.cui-ps-text');
        const dtr = dt ? dt.getBoundingClientRect() : dr;
        row.decRect = rect(dec);
        row.decKey = dec.getAttribute('data-scope-key');
        row.decTitleRect = rect(dt);
        row.rowDiff = Math.max(Math.abs(dr.left - r.left), Math.abs(dr.top - r.top),
          Math.abs(dr.width - r.width), Math.abs(dr.height - r.height));
        row.titleDiff = Math.max(Math.abs(dtr.left - tr.left), Math.abs(dtr.top - tr.top));
        maxRowDiff = Math.max(maxRowDiff, row.rowDiff);
        maxTitleDiff = Math.max(maxTitleDiff, row.titleDiff);
      }
      rows.push(row);
    }
  }
  const input = panel ? panel.querySelector('input[type="search"]') : null;
  const inpR = input ? input.getBoundingClientRect() : null;
  const hit = (r) => {
    if (!r || !r.width || !r.height) return null;
    const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return el ? (el.tagName + '.' + String(el.className || '').split(' ').slice(0, 2).join('.')) : null;
  };
  const selectedRow = rows.find(r => r.selected) || null;
  const focusKey = panel ? panel.getAttribute('data-scope-focus-key') : null;
  const focusedRow = focusKey ? rows.find(r => r.key === focusKey) || null : null;
  let domActiveRow = null;
  if (hoveredKey != null) domActiveRow = rows.find(r => r.key === hoveredKey) || null;
  if (!domActiveRow && focusedRow && selectedRow && focusedRow.key !== selectedRow.key) domActiveRow = focusedRow;
  if (!domActiveRow) domActiveRow = selectedRow;
  if (!domActiveRow) domActiveRow = focusedRow;
  if (!domActiveRow) domActiveRow = rows.find(r => r.activeClass && !r.selected) || null;
  if (!domActiveRow) domActiveRow = rows.find(r => r.activeClass) || null;
  if (!domActiveRow) domActiveRow = rows[0] || null;
  const domActiveKey = domActiveRow ? domActiveRow.key : null;
  const expectKey = opts.expectKey != null ? String(opts.expectKey)
    : (opts.hoverKey != null ? String(opts.hoverKey) : domActiveKey);
  const targetRow = expectKey != null ? rows.find(r => r.key === expectKey) || null : null;
  let pixels = null;
  if (cv && cv.width && cv.height && getComputedStyle(cv).display !== 'none') {
    try {
      const c = document.createElement('canvas');
      c.width = cv.width; c.height = cv.height;
      const x = c.getContext('2d');
      x.drawImage(cv, 0, 0);
      const d = x.getImageData(0, 0, c.width, c.height).data;
      const cr = cv.getBoundingClientRect();
      const sx = cr.width / c.width, sy = cr.height / c.height;
      const panelRect = panel ? panel.getBoundingClientRect() : null;
      const tr = targetRow ? targetRow.rect : null;
      const tLeft = tr ? tr[0] : 0, tTop = tr ? tr[1] : 0;
      const tRight = tr ? tr[0] + tr[2] : 0, tBottom = tr ? tr[1] + tr[3] : 0;
      let n = 0, minx = c.width, miny = c.height, maxx = -1, maxy = -1;
      let overlapTargetPx = 0, outsideTargetPx = 0, outsidePanelPx = 0;
      let lowerHalf = 0;
      const mid = c.height / 2;
      const pxs = [], pys = [];
      let sumX = 0, sumY = 0;
      for (let y = 0; y < c.height; y++) {
        for (let xx = 0; xx < c.width; xx++) {
          const a = d[(y * c.width + xx) * 4 + 3];
          if (a > 10) {
            n++;
            if (xx < minx) minx = xx; if (xx > maxx) maxx = xx;
            if (y < miny) miny = y; if (y > maxy) maxy = y;
            if (y >= mid) lowerHalf++;
            const cssX = cr.left + xx * sx, cssY = cr.top + y * sy;
            pxs.push(cssX); pys.push(cssY); sumX += cssX; sumY += cssY;
            if (panelRect && (cssX < panelRect.left - 2 || cssX > panelRect.right + 2 ||
                cssY < panelRect.top - 2 || cssY > panelRect.bottom + 2)) outsidePanelPx++;
            if (targetRow) {
              // Strict row bounds: no artificial 34px margin. Particles may
              // drift a few px outside during the upstream impulse; record the
              // per-row distribution openly instead of hiding it in a margin.
              if (cssX >= tLeft && cssX <= tRight && cssY >= tTop && cssY <= tBottom) overlapTargetPx++;
              else outsideTargetPx++;
            }
          }
        }
      }
      const bbox = n ? [+(cr.left + minx * sx).toFixed(2), +(cr.top + miny * sy).toFixed(2),
        +(cr.left + (maxx + 1) * sx).toFixed(2), +(cr.top + (maxy + 1) * sy).toFixed(2)] : null;
      const bboxCenterY = bbox ? +((bbox[1] + bbox[3]) / 2).toFixed(2) : null;
      const bboxCenterX = bbox ? +((bbox[0] + bbox[2]) / 2).toFixed(2) : null;
      let nearestRowKey = null, nearestRowGap = null;
      if (bboxCenterY != null && rows.length) {
        for (const r of rows) {
          if (!r.rect || r.rect[3] <= 0) continue;
          const rb = r.rect[1] + r.rect[3];
          const gap = Math.abs(bboxCenterY - rb);
          if (nearestRowGap == null || gap < nearestRowGap) {
            nearestRowGap = gap; nearestRowKey = r.key;
          }
        }
      }
      const overlapRows = [];
      if (n && rows.length) {
        for (const r of rows) {
          if (!r.rect || r.rect[3] <= 0) continue;
          const l = r.rect[0], t = r.rect[1], rr = l + r.rect[2], bb = t + r.rect[3];
          let cnt = 0;
          for (let k = 0; k < pxs.length; k++) {
            if (pxs[k] >= l && pxs[k] <= rr && pys[k] >= t && pys[k] <= bb) cnt++;
          }
          if (cnt > 0) overlapRows.push([r.key, cnt]);
        }
        overlapRows.sort((a, b) => b[1] - a[1]);
      }
      const targetBottom = tr ? tBottom : null;
      pixels = {
        sampled: c.width * c.height, count: n,
        bboxCss: bbox, bbox: bbox,
        bboxCenterX: bboxCenterX, bboxCenterY: bboxCenterY,
        centroidCss: n ? [+(sumX / n).toFixed(2), +(sumY / n).toFixed(2)] : null,
        lowerHalf, overlapTargetPx: overlapTargetPx,
        overlapTargetRatio: n ? +(overlapTargetPx / n).toFixed(3) : 0,
        overlapRows: overlapRows.slice(0, 6),
        dominantRowKey: overlapRows.length ? overlapRows[0][0] : null,
        outsideTargetPx: outsideTargetPx, outsidePanelPx: outsidePanelPx,
        targetKey: expectKey,
        targetRowRect: targetRow ? [tr[0], tr[1], tr[0] + tr[2], tr[1] + tr[3]] : null,
        targetRowHeight: targetRow ? tr[3] : null,
        targetBottomGapPx: (bboxCenterY != null && targetBottom != null)
          ? +Math.abs(bboxCenterY - targetBottom).toFixed(2) : null,
        bottomEdgeNearestRowKey: nearestRowKey,
        bottomEdgeNearestGapPx: nearestRowGap != null ? +nearestRowGap.toFixed(2) : null,
        targetRow: targetRow ? [tr[0], tr[1], tr[0] + tr[2], tr[1] + tr[3]] : null,
      };
    } catch (e) { pixels = { error: String(e) }; }
  }
  const pr = rect(panel);
  const er = rect(eff);
  let panelEffectDiff = null;
  if (pr && er) panelEffectDiff = +Math.max(Math.abs(pr[0]-er[0]), Math.abs(pr[1]-er[1]),
    Math.abs(pr[2]-er[2]), Math.abs(pr[3]-er[3])).toFixed(2);
  return {
    route: location.hash,
    panel: pr, panelStyle: vis(panel), panelBgAlpha: panel ? bgAlpha(getComputedStyle(panel).backgroundColor) : null,
    panelScroll: panel ? [panel.scrollTop, panel.scrollHeight, panel.clientHeight] : null,
    panelPlacement: panel ? panel.getAttribute('data-placement') : null,
    effect: er, effectStyle: vis(eff), panelEffectDiff,
    effectActiveKey: eff ? eff.getAttribute('data-scope-active-key') : null,
    focusKey: focusKey, hoveredKey: hoveredKey,
    selectedKey: selectedRow ? selectedRow.key : null,
    selectedRect: selectedRow ? selectedRow.rect : null,
    selectedKeys: rows.filter(r => r.selected).map(r => r.key),
    activeClassKeys: rows.filter(r => r.activeClass).map(r => r.key),
    unselectedActiveKeys: rows.filter(r => r.activeClass && !r.selected).map(r => r.key),
    domActiveKey: domActiveKey,
    domActiveRect: domActiveRow ? domActiveRow.rect : null,
    hostTag: host ? host.tagName : null, hostStyle: vis(host),
    popupStyle: vis(pop), popupRect: rect(pop),
    canvas: rect(cv), canvasDisplay: cv ? getComputedStyle(cv).display : null,
    canvasPixels: cv ? [cv.width, cv.height] : null,
    pixels,
    roots: document.querySelectorAll('.nc-scope-select-effect').length,
    canvases: document.querySelectorAll('.cui-ps-canvas').length,
    decryptOverlays: document.querySelectorAll('.nc-decrypt-overlay').length,
    scrollOverlays: document.querySelectorAll('.nc-scroll-overlay').length,
    scrollMasks: document.querySelectorAll('[data-nc-scroll-mask]').length,
    rowsCount: rows.length, rows,
    maxRowDiff: +maxRowDiff.toFixed(2), maxTitleDiff: +maxTitleDiff.toFixed(2),
    decKeys: decRows.map(d => d.getAttribute('data-scope-key')).filter(k => k != null),
    keySetsEqual: JSON.stringify([...new Set(decRows.map(d => d.getAttribute('data-scope-key')).filter(k => k != null))].sort()) ===
      JSON.stringify([...new Set(rows.map(r => r.key))].sort()),
    emptyVisible: !!(panel && rows.length === 0 && /Ничего не найдено/.test(panel.textContent || '')),
    input: panel ? { rect: rect(input), value: input ? input.value : null,
      focused: document.activeElement === input } : null,
    inputTopAt: hit(inpR),
    focus: document.activeElement ? document.activeElement.tagName + '.' + String(document.activeElement.className || '').slice(0, 30) : null,
    activeVue: (() => { const vm = window.__adminbotVm || (window.__adminbotApp && window.__adminbotApp.__vue__) || null; return vm ? { chatId: vm.activeChatId == null ? null : String(vm.activeChatId), scopeOpen: !!vm.scopeOpen, scopeSearch: vm.scopeSearch, scopeFocus: vm.scopeFocus } : null; })(),
  };
}"""

CAPTURE_JS = r"""(opts) => {
  const out = [];
  const t0 = performance.now();
  const read = () => {
    const panel = document.querySelector('#scope-panel');
    const eff = document.querySelector('.nc-scope-select-effect');
    const cv = eff && eff.querySelector('.cui-ps-canvas');
    let img = null, alpha = 0, bbox = null;
    if (cv && cv.width && cv.height && getComputedStyle(cv).display !== 'none') {
      try {
        const c = document.createElement('canvas'); c.width = cv.width; c.height = cv.height;
        const x = c.getContext('2d'); x.drawImage(cv, 0, 0);
        const d = x.getImageData(0, 0, c.width, c.height).data;
        const cr = cv.getBoundingClientRect();
        const sx = cr.width / c.width, sy = cr.height / c.height;
        let minx = c.width, miny = c.height, maxx = -1, maxy = -1;
        for (let y = 0; y < c.height; y++) for (let xx = 0; xx < c.width; xx++) {
          if (d[(y * c.width + xx) * 4 + 3] > 10) { alpha++; if (xx < minx) minx = xx; if (xx > maxx) maxx = xx; if (y < miny) miny = y; if (y > maxy) maxy = y; }
        }
        if (alpha) bbox = [+(cr.left + minx * sx).toFixed(1), +(cr.top + miny * sy).toFixed(1),
          +(cr.left + (maxx + 1) * sx).toFixed(1), +(cr.top + (maxy + 1) * sy).toFixed(1)];
        if (opts && opts.image) img = c.toDataURL('image/png');
      } catch (e) {}
    }
    const panelR = panel ? (() => { const r = panel.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })() : null;
    const host = eff && eff.querySelector('.cui-ps-host');
    const pop = eff && eff.querySelector('.cui-ps-popup');
    return { t: +(performance.now() - t0).toFixed(0), canvasDisplay: cv ? getComputedStyle(cv).display : null,
      alpha, bbox, img, canvasRect: cv ? (() => { const r = cv.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(v => +v.toFixed(1)); })() : null,
      panel: panelR, hostTag: host ? host.tagName : null, hostOpacity: host ? getComputedStyle(host).opacity : null,
      popupBg: pop ? getComputedStyle(pop).backgroundColor : null,
      panelBg: panel ? getComputedStyle(panel).backgroundColor : null,
      searchVisible: !!(panel && panel.querySelector('input[type="search"]') && panel.querySelector('input[type="search"]').getBoundingClientRect().width > 1),
      subtitleVisible: !!(panel && [...panel.querySelectorAll('.scope-option > span:not(.scope-initial):not(.badge) > span:not(.scope-option__title)')].some(s => s.getBoundingClientRect().width > 1 && s.textContent.trim() && getComputedStyle(s).display !== 'none')),
      rows: panel ? [...panel.querySelectorAll('.scope-option')].slice(0, 6).map(o => {
        const t = o.querySelector('.scope-option__title');
        return { key: o.getAttribute('data-scope-key'), selected: o.getAttribute('aria-selected') === 'true',
          titleFill: t ? getComputedStyle(t).webkitTextFillColor : null };
      }) : [] };
  };
  const frames = [read()];
  let n = 0;
  return new Promise((resolve) => {
    function step() {
      frames.push(read());
      n++;
      const last = frames[frames.length - 1];
      if (n >= (opts && opts.frames || 8) || last.canvasDisplay === 'none' && frames.some(f => f.alpha > 0)) { resolve(frames); return; }
      requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  });
}"""

def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p

def post_json(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body or {}).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode() or '{}')

_BOOT_SEQ = [0]
def boot(page, base, route='#/ai', flags=None, role='global'):
    _BOOT_SEQ[0] += 1
    post_json(base, '/__test/reset', {})
    f = {'long_chats': True}
    if flags: f.update(flags)
    post_json(base, '/__test/fault', f)
    page.goto(base + '/?fixture_role=' + role + '&fxb=' + str(_BOOT_SEQ[0]) + route, wait_until='domcontentloaded')
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
    page.wait_for_timeout(700)

def close_scope(page):
    try:
        page.evaluate("""() => {
          const p=document.querySelector('#scope-panel');
          if (!p) return;
          const i=p.querySelector('input[type=search]');
          if (i) { i.focus(); i.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true, cancelable:true})); }
          else { const t=document.querySelector('.scope-trigger'); if(t) t.click(); }
        }""")
    except Exception:
        pass
    page.wait_for_timeout(140)
    try:
        page.wait_for_function("() => !document.querySelector('.nc-scope-select-effect') && !document.querySelector('#scope-panel')", timeout=2500)
    except Exception:
        pass
    try:
        page.evaluate("""() => {
          const p=document.querySelector('#scope-panel');
          if (p) { const t=document.querySelector('.scope-trigger'); if(t) t.click(); }
        }""")
        page.wait_for_timeout(120)
    except Exception:
        pass

def open_scope(page):
    page.evaluate("() => { const t=document.querySelector('.scope-trigger'); if (t) t.click(); }")

def wait_scope_ready(page, timeout=5000):
    """Wait until the real panel is open and the passive effect portal has
    received its first geometry sync (rAF may lag under SwiftShader)."""
    try:
        page.wait_for_function("""() => {
          const p = document.querySelector('#scope-panel');
          const e = document.querySelector('.nc-scope-select-effect');
          if (!p || !e) return false;
          const pr = p.getBoundingClientRect(), er = e.getBoundingClientRect();
          return Math.abs(pr.left - er.left) <= 2 && Math.abs(pr.top - er.top) <= 2 &&
            Math.abs(pr.width - er.width) <= 2 && Math.abs(pr.height - er.height) <= 2;
        }""", timeout=timeout)
    except Exception:
        pass

def wait_canvas_clear(page, timeout=4000):
    try:
        page.wait_for_function("""() => {
          const eff=document.querySelector('.nc-scope-select-effect');
          if (!eff) return true;
          const cv=eff.querySelector('.cui-ps-canvas');
          if (!cv || getComputedStyle(cv).display === 'none' || !cv.width || !cv.height) return true;
          try {
            const c=document.createElement('canvas'); c.width=Math.min(cv.width,180); c.height=Math.min(cv.height,180);
            const x=c.getContext('2d'); x.drawImage(cv,0,0,c.width,c.height);
            const d=x.getImageData(0,0,c.width,c.height).data;
            for (let i=3;i<d.length;i+=4) if (d[i]>10) return false;
            return true;
          } catch (e) { return false; }
        }""", timeout=timeout)
    except Exception:
        pass

def measure(page, opts=None):
    return page.evaluate(MEASURE_JS, opts or {})

def save_frames(frames, label, width, prefix='open'):
    n = 0
    for f in frames:
        if isinstance(f, dict) and f.get('img'):
            raw = base64.b64decode(f['img'].split(',', 1)[1])
            (EV / 'frames').mkdir(parents=True, exist_ok=True)
            (EV / 'frames' / f'{label}_scope_{width}_{prefix}_{n}.png').write_bytes(raw)
            f['img'] = True
            n += 1
        elif isinstance(f, dict):
            f['img'] = False
    return n

def run_label(root: pathlib.Path, label: str, port: int):
    (EV / 'raw').mkdir(parents=True, exist_ok=True)
    (EV / 'shots').mkdir(parents=True, exist_ok=True)
    (EV / 'frames').mkdir(parents=True, exist_ok=True)
    base = f'http://127.0.0.1:{port}'
    srv = subprocess.Popen([sys.executable, str(FIXTURE), '--port', str(port), '--root', str(root)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = {
        'probe': 'R05-FX-02 Particle Select rendered probe', 'label': label,
        'root': str(root), 'timestamp': datetime.now(timezone.utc).isoformat(),
        'environment': 'headless Chromium/SwiftShader loopback synthetic fixture; real web/ files; not live Telegram',
        'widths': {}, 'checks': {}, 'errors': [],
    }
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + '/web/', timeout=1).read(16); break
            except Exception:
                time.sleep(0.08)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROME_DEFAULT, args=ARGS)
            # Main desktop page reused across widths/transitions.
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
            ctx.add_init_script(INIT_HOOK)
            page = ctx.new_page()
            errs = []
            page.on('pageerror', lambda e: errs.append(str(e)))
            page.on('console', lambda m: errs.append(m.text[:200]) if m.type == 'error' else None)
            boot(page, base, '#/ai')

            widths = [(1440, 900), (1366, 900), (1024, 768), (768, 1024), (412, 915), (390, 844), (360, 740), (320, 640)]
            for w, h in widths:
                page.set_viewport_size({'width': w, 'height': h})
                page.wait_for_timeout(180)
                close_scope(page)
                open_scope(page)
                # Capture opening timeline frames synchronously in page.
                frames = page.evaluate(CAPTURE_JS, {'frames': 10, 'image': w in (1440, 390)})
                nfr = save_frames(frames, label, w, 'open')
                wait_canvas_clear(page, 4000)
                page.wait_for_timeout(80)
                calm = measure(page)
                if w in (1440, 390, 768, 320):
                    page.screenshot(path=str(EV / 'shots' / f'{label}_scope_{w}_calm.jpg'), type='jpeg', quality=78)
                hover = None
                try:
                    rows = page.locator('#scope-panel .scope-option')
                    if rows.count() >= 3:
                        box = rows.nth(2).bounding_box()
                        if box:
                            page.mouse.move(box['x'] + box['width'] * 0.5, box['y'] + box['height'] * 0.5)
                            page.wait_for_timeout(80)
                            hover = measure(page, {'hoverKey': page.evaluate("""() => {
                              const p=document.querySelector('#scope-panel'); if(!p) return null;
                              const hovered=[...p.querySelectorAll('.scope-option')].find(o=>o.matches(':hover'));
                              return hovered ? hovered.getAttribute('data-scope-key') : null;
                            }""")})
                            wait_canvas_clear(page, 4000)
                            hover_calm = measure(page)
                        else: hover_calm = None
                    else:
                        hover_calm = None
                except Exception as eH:
                    hover = {'error': str(eH)}; hover_calm = None
                # filter / selection / focus / empty / one-row for key widths
                flow = {}
                if w in (390, 1440):
                    inp = page.locator('#scope-panel input[type=search]')
                    inp.fill('Рабочий чат 1')
                    wait_canvas_clear(page, 4000)
                    page.wait_for_timeout(120)
                    flow['filtered_1'] = measure(page)
                    inp.fill('Рабочий чат 10')
                    wait_canvas_clear(page, 4000)
                    page.wait_for_timeout(120)
                    flow['one_row'] = measure(page)
                    page.screenshot(path=str(EV / 'shots' / f'{label}_scope_{w}_filtered.jpg'), type='jpeg', quality=78)
                    inp.fill('нет-такого-чата')
                    page.wait_for_timeout(200)
                    flow['empty_search'] = measure(page)
                    inp.fill('')
                    wait_canvas_clear(page, 4000)
                    page.wait_for_timeout(120)
                    flow['cleared'] = measure(page)
                    # inner scroll after the 800ms follow window, then hover visible row
                    page.wait_for_timeout(900)
                    page.evaluate("() => { const p=document.querySelector('#scope-panel'); if(p) p.scrollTop=420; }")
                    page.wait_for_timeout(220)
                    flow['scrolled'] = measure(page)
                    # hover a visible row near panel middle using elementFromPoint scan
                    pt = page.evaluate("""() => {
                      const p=document.querySelector('#scope-panel'); if(!p) return null;
                      const pr=p.getBoundingClientRect();
                      for(let y=pr.top+80; y<pr.bottom-30; y+=16){
                        const el=document.elementFromPoint(pr.left+pr.width*0.55,y);
                        const o=el&&el.closest?el.closest('.scope-option'):null;
                        if(o&&o.getBoundingClientRect().top>=pr.top+4&&o.getBoundingClientRect().bottom<=pr.bottom-4){
                          const r=o.getBoundingClientRect(); return {x:r.left+r.width*0.5,y:r.top+r.height*0.5,key:o.getAttribute('data-scope-key')};
                        }
                      }
                      return null;
                    }""")
                    if pt:
                        page.mouse.move(pt['x'], pt['y']); page.wait_for_timeout(100)
                        flow['scrolled_hover'] = measure(page, {'hoverKey': pt['key']})
                        wait_canvas_clear(page, 4000)
                        flow['scrolled_hover_calm'] = measure(page)
                    # keyboard ArrowDown from search -> focus remains + active row follows focus
                    # Park the pointer outside the panel first so a stale hover
                    # row cannot mask the keyboard-focused row.
                    page.mouse.move(2, 2)
                    page.wait_for_timeout(80)
                    page.evaluate("""() => { const p=document.querySelector('#scope-panel'); if (p) p.scrollTop = 0; }""")
                    page.wait_for_timeout(100)
                    inp.focus()
                    page.keyboard.press('ArrowDown')
                    page.wait_for_timeout(140)
                    kkey = page.evaluate("""() => { const p=document.querySelector('#scope-panel'); if(!p) return null;
                      const o=[...p.querySelectorAll('.scope-option')].find(x=>x.classList.contains('active') && x.getAttribute('aria-selected') !== 'true');
                      return o ? o.getAttribute('data-scope-key') : null; }""")
                    flow['keyboard_down_key'] = kkey
                    flow['keyboard_down'] = measure(page, {'hoverKey': kkey})
                    # selection click keeps same menu and closes; test after flow separately
                    # close and test outside click + escape + rapid reopen
                    page.keyboard.press('Escape')
                    try:
                        page.wait_for_function("() => !document.querySelector('#scope-panel') && !document.querySelector('.nc-scope-select-effect')", timeout=2500)
                    except Exception:
                        pass
                    flow['after_escape'] = page.evaluate("""() => ({panel:!!document.querySelector('#scope-panel'), roots:document.querySelectorAll('.nc-scope-select-effect').length, canvases:document.querySelectorAll('.cui-ps-canvas').length, focus:document.activeElement?document.activeElement.className:null})""")
                    open_scope(page); page.wait_for_timeout(160)
                    page.mouse.click(2, 2)
                    try:
                        page.wait_for_function("() => !document.querySelector('#scope-panel') && !document.querySelector('.nc-scope-select-effect')", timeout=1200)
                    except Exception:
                        pass
                    flow['after_outside_click'] = page.evaluate("""() => ({panel:!!document.querySelector('#scope-panel'), roots:document.querySelectorAll('.nc-scope-select-effect').length, focus:document.activeElement?document.activeElement.className:null})""")
                    open_scope(page); page.wait_for_timeout(120)
                    page.evaluate("() => location.hash='#/modules'"); page.wait_for_timeout(260)
                    flow['after_route'] = page.evaluate("""() => ({route:location.hash, panel:!!document.querySelector('#scope-panel'), roots:document.querySelectorAll('.nc-scope-select-effect').length})""")
                    page.evaluate("() => location.hash='#/ai'"); page.wait_for_timeout(500)
                selected_flow = None
                # 20 rapid open/close cycles only on 1440
                cycles = None
                if w == 1440:
                    page.wait_for_timeout(300)
                    cyc = []
                    for k in range(20):
                        open_scope(page)
                        page.wait_for_timeout(18)
                        page.evaluate("""() => { const i=document.querySelector('#scope-panel input[type=search]');
                          if(i) i.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true})); }""")
                        page.wait_for_timeout(18)
                        cyc.append(page.evaluate("""() => ({panel:!!document.querySelector('#scope-panel'), roots:document.querySelectorAll('.nc-scope-select-effect').length, canvases:document.querySelectorAll('.cui-ps-canvas').length})"""))
                    page.wait_for_timeout(700)
                    after_cycles = page.evaluate("""() => ({panel:!!document.querySelector('#scope-panel'), roots:document.querySelectorAll('.nc-scope-select-effect').length, canvases:document.querySelectorAll('.cui-ps-canvas').length, styleTags:document.querySelectorAll('#cui-particle-select-style').length})""")
                    cycles = {'samples': cyc, 'after': after_cycles}
                    # Select another chat through the real menu, verify close and reopen selection focus.
                    try:
                        close_scope(page)
                        open_scope(page); page.wait_for_timeout(180)
                        page.locator('#scope-panel .scope-option[data-scope-key="-1001987654322"]').click()
                        page.wait_for_timeout(500)
                        sel_state = page.evaluate("""() => { const vm=window.__adminbotVm; return {chatId: vm? (vm.activeChatId==null?null:String(vm.activeChatId)):null, open: !!(vm&&vm.scopeOpen), panel: !!document.querySelector('#scope-panel'), roots: document.querySelectorAll('.nc-scope-select-effect').length, focus: document.activeElement?document.activeElement.className:null}; }""")
                        open_scope(page); page.wait_for_timeout(120)
                        reopen_state = measure(page)
                        wait_canvas_clear(page, 4000)
                        page.wait_for_timeout(120)
                        calm_sel = measure(page)
                        # restore global through the same menu
                        close_scope(page)
                        open_scope(page); page.wait_for_timeout(180)
                        page.locator('#scope-panel .scope-option[data-scope-key="global"]').click()
                        page.wait_for_timeout(400)
                        selected_flow = {'afterPick': sel_state, 'reopen': reopen_state, 'calm': calm_sel}
                        close_scope(page)
                    except Exception as eSel:
                        selected_flow = {'error': str(eSel)}
                # fix width reset for next iteration; close panel if still open
                close_scope(page)
                # reduced width cleanup
                page.keyboard.press('Escape')
                out['widths'][str(w)] = {
                    'height': h, 'framesSaved': nfr, 'openingFrames': [{k: f[k] for k in ('t','canvasDisplay','alpha','bbox','canvasRect','panel','hostTag','hostOpacity','popupBg','panelBg','searchVisible','subtitleVisible')} for f in frames],
                    'calm': calm, 'hover': hover, 'hoverCalm': hover_calm, 'flow': flow, 'cycles': cycles,
                    'selectedFlow': selected_flow,
                }
                if w == 1440:
                    # close everything before resizing flow loops next widths
                    pass
            out['errors'] = errs[:20]
            ctx.close()

            # Mobile touch / Android sheet verification.
            ctx2 = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1, has_touch=True, is_mobile=True)
            ctx2.add_init_script(INIT_HOOK)
            p2 = ctx2.new_page(); e2 = []
            p2.on('pageerror', lambda e: e2.append(str(e)))
            boot(p2, base, '#/ai')
            open_scope(p2); wait_scope_ready(p2); p2.wait_for_timeout(80)
            fr2 = p2.evaluate(CAPTURE_JS, {'frames': 8, 'image': True})
            save_frames(fr2, label, 390, 'android')
            wait_canvas_clear(p2, 4000)
            p2.wait_for_timeout(80)
            m2 = measure(p2)
            p2.screenshot(path=str(EV / 'shots' / f'{label}_scope_android_390.jpg'), type='jpeg', quality=78)
            # trigger area alpha check during pulse
            open_trig = p2.evaluate("""() => { const t=document.querySelector('.scope-trigger'); const r=t.getBoundingClientRect(); return [r.left,r.top,r.right,r.bottom]; }""")
            out['android_sheet'] = {'frames': [{k: f[k] for k in ('t','canvasDisplay','alpha','bbox','canvasRect','panel','hostTag','popupBg','panelBg')} for f in fr2],
                                    'calm': m2, 'triggerRect': open_trig, 'errors': e2[:5]}
            close_scope(p2); ctx2.close()

            # DPR 2 + zoom 125% (approximate browser zoom via CSS zoom on html) on desktop.
            ctx3 = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
            ctx3.add_init_script(INIT_HOOK)
            p3 = ctx3.new_page(); boot(p3, base, '#/ai')
            open_scope(p3); wait_scope_ready(p3); p3.wait_for_timeout(120)
            m3 = measure(p3)
            wait_canvas_clear(p3, 4000)
            m3c = measure(p3)
            p3.screenshot(path=str(EV / 'shots' / f'{label}_scope_dpr2_390.jpg'), type='jpeg', quality=78)
            close_scope(p3); ctx3.close()

            ctx4 = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
            ctx4.add_init_script(INIT_HOOK)
            p4 = ctx4.new_page(); boot(p4, base, '#/ai')
            try:
                cdp4 = ctx4.new_cdp_session(p4)
                cdp4.send('Emulation.setPageScaleFactor', {'pageScaleFactor': 1.25})
            except Exception:
                pass
            p4.wait_for_timeout(200)
            open_scope(p4); wait_scope_ready(p4); p4.wait_for_timeout(150)
            m4 = measure(p4)
            wait_canvas_clear(p4, 4000)
            m4c = measure(p4)
            try:
                m4c['visualViewportScale'] = p4.evaluate("() => window.visualViewport ? window.visualViewport.scale : null")
            except Exception:
                pass
            p4.screenshot(path=str(EV / 'shots' / f'{label}_scope_zoom125_1440.jpg'), type='jpeg', quality=78)
            close_scope(p4); ctx4.close()
            out['dpr2'] = {'open': m3, 'calm': m3c}
            out['zoom125'] = {'open': m4, 'calm': m4c}

            # Deterministic selected/reopen/hover/keyboard/filter/empty/Android cases.
            # Every particle check uses strict target-row overlap and nearest-row
            # association derived from real DOM row bounds (no 34px margin, no
            # self-fulfilling activeRowKey).
            sel_cases = {}
            def _brief(m):
                pp = (m or {}).get('pixels') or {}
                return {
                    'selectedKey': (m or {}).get('selectedKey'),
                    'selectedRect': (m or {}).get('selectedRect'),
                    'activeClassKeys': (m or {}).get('activeClassKeys'),
                    'unselectedActiveKeys': (m or {}).get('unselectedActiveKeys'),
                    'focusKey': (m or {}).get('focusKey'),
                    'hoveredKey': (m or {}).get('hoveredKey'),
                    'domActiveKey': (m or {}).get('domActiveKey'),
                    'domActiveRect': (m or {}).get('domActiveRect'),
                    'effectActiveKey': (m or {}).get('effectActiveKey'),
                    'rowsKeys': [r.get('key') for r in (m or {}).get('rows', [])],
                    'keySetsEqual': (m or {}).get('keySetsEqual'),
                    'rowsCount': (m or {}).get('rowsCount'),
                    'emptyVisible': (m or {}).get('emptyVisible'),
                    'panelBgAlpha': (m or {}).get('panelBgAlpha'),
                    'panelEffectDiff': (m or {}).get('panelEffectDiff'),
                    'maxRowDiff': (m or {}).get('maxRowDiff'),
                    'maxTitleDiff': (m or {}).get('maxTitleDiff'),
                    'canvasDisplay': (m or {}).get('canvasDisplay'),
                    'roots': (m or {}).get('roots'),
                    'placement': (m or {}).get('panelPlacement'),
                    'pixels': pp,
                    'vue': (m or {}).get('activeVue'),
                }
            try:
                # Desktop 1440 selected cases.
                sctx = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
                sctx.add_init_script(INIT_HOOK)
                sp = sctx.new_page(); serrs = []
                sp.on('pageerror', lambda e: serrs.append(str(e)))
                sp.on('console', lambda m: serrs.append('console:' + m.text[:160]) if m.type == 'error' else None)
                boot(sp, base, '#/ai')
                def _open_clean_select(page_obj, key, filt=None):
                    close_scope(page_obj)
                    open_scope(page_obj); wait_scope_ready(page_obj); wait_canvas_clear(page_obj, 4000)
                    if filt:
                        inp = page_obj.locator('#scope-panel input[type=search]')
                        inp.fill(filt); page_obj.wait_for_timeout(180); wait_canvas_clear(page_obj, 4000)
                    page_obj.locator(f'#scope-panel .scope-option[data-scope-key="{key}"]').click()
                    page_obj.wait_for_timeout(480)
                # 1) global select/reopen
                _open_clean_select(sp, 'global')
                sp.mouse.move(100, 500); sp.wait_for_timeout(60)
                open_scope(sp); wait_scope_ready(sp); sp.wait_for_timeout(160)
                mg = measure(sp, {'expectKey': 'global'})
                sp.screenshot(path=str(EV / 'shots' / f'{label}_scope_reopen_global_1440.jpg'), type='jpeg', quality=78)
                wait_canvas_clear(sp, 4000)
                sel_cases['global_1440'] = _brief(mg)
                # 2) Мастерская reopen + hover + leave + keyboard
                _open_clean_select(sp, '-1001987654322')
                sp.mouse.move(100, 500); sp.wait_for_timeout(60)
                open_scope(sp); wait_scope_ready(sp); sp.wait_for_timeout(160)
                mm = measure(sp, {'expectKey': '-1001987654322'})
                sp.screenshot(path=str(EV / 'shots' / f'{label}_scope_reopen_master_1440.jpg'), type='jpeg', quality=78)
                wait_canvas_clear(sp, 4000)
                sel_cases['master_1440'] = _brief(mm)
                # hover a different visible row while Master stays selected
                hkey = '-1001987654321'
                hb = sp.locator(f'#scope-panel .scope-option[data-scope-key="{hkey}"]').bounding_box()
                if hb:
                    sp.mouse.move(hb['x'] + hb['width'] * 0.5, hb['y'] + hb['height'] * 0.5)
                    sp.wait_for_timeout(180)
                mh = measure(sp, {'expectKey': hkey})
                sel_cases['master_hover_1440'] = _brief(mh)
                wait_canvas_clear(sp, 4000)
                sp.mouse.move(100, 500); sp.wait_for_timeout(180)
                mback = measure(sp, {'expectKey': '-1001987654322'})
                sel_cases['master_leave_1440'] = _brief(mback)
                wait_canvas_clear(sp, 4000)
                # keyboard ArrowDown moves focus from selected to next row
                sp.evaluate("""() => { const p=document.querySelector('#scope-panel'); if (p) p.scrollTop = 0; }""")
                sp.wait_for_timeout(90)
                sp.locator('#scope-panel input[type=search]').focus()
                sp.keyboard.press('ArrowDown'); sp.wait_for_timeout(180)
                kk = sp.evaluate("""() => { const p=document.querySelector('#scope-panel'); return p ? p.getAttribute('data-scope-focus-key') : null; }""")
                mk = measure(sp, {'expectKey': kk})
                sel_cases['master_keyboard_1440'] = _brief(mk)
                sel_cases['master_keyboard_1440']['focusKeyExpected'] = kk
                wait_canvas_clear(sp, 4000)
                # 3) chat10 select via filter, reopen, then filter + selected particle
                _open_clean_select(sp, '-1001987654410', filt='Рабочий чат 10')
                sp.mouse.move(100, 500); sp.wait_for_timeout(60)
                open_scope(sp); wait_scope_ready(sp); sp.wait_for_timeout(160)
                mc = measure(sp, {'expectKey': '-1001987654410'})
                sp.screenshot(path=str(EV / 'shots' / f'{label}_scope_reopen_chat10_1440.jpg'), type='jpeg', quality=78)
                wait_canvas_clear(sp, 4000)
                sel_cases['chat10_1440'] = _brief(mc)
                # narrow filter while chat10 selected (2 rows; focus key stays chat10)
                inp = sp.locator('#scope-panel input[type=search]')
                inp.fill('Рабочий чат 10'); sp.wait_for_timeout(220); wait_canvas_clear(sp, 4000)
                mf = measure(sp, {'expectKey': '-1001987654410'})
                sel_cases['chat10_filter_1440'] = _brief(mf)
                gb = sp.locator('#scope-panel .scope-option[data-scope-key="global"]').bounding_box()
                if gb:
                    sp.mouse.move(gb['x'] + gb['width'] * 0.5, gb['y'] + gb['height'] * 0.5)
                    sp.wait_for_timeout(160)
                fb = sp.locator('#scope-panel .scope-option[data-scope-key="-1001987654410"]').bounding_box()
                if fb:
                    sp.mouse.move(fb['x'] + fb['width'] * 0.5, fb['y'] + fb['height'] * 0.5)
                    sp.wait_for_timeout(180)
                mfh = measure(sp, {'expectKey': '-1001987654410'})
                sel_cases['chat10_filter_hover_1440'] = _brief(mfh)
                sp.screenshot(path=str(EV / 'shots' / f'{label}_scope_filter_selected_chat10_1440.jpg'), type='jpeg', quality=78)
                wait_canvas_clear(sp, 4000)
                sp.mouse.move(100, 500); sp.wait_for_timeout(120)
                # clear filter: selected chat10 stays keyed focus and single active
                inp.fill(''); sp.wait_for_timeout(220); wait_canvas_clear(sp, 4000)
                mclr = measure(sp, {'expectKey': '-1001987654410'})
                sel_cases['chat10_filter_cleared_1440'] = _brief(mclr)
                # broad filter 'Рабочий чат' keeps 25 rows (stale index 11 was chat13 in old bug)
                inp.fill('Рабочий чат'); sp.wait_for_timeout(240); wait_canvas_clear(sp, 4000)
                mb = measure(sp, {'expectKey': '-1001987654410'})
                sel_cases['chat10_filter_broad_1440'] = _brief(mb)
                # switch hover to another row then back to selected chat10 to
                # trigger a fresh pulse on the broad filtered layout
                gb2 = sp.locator('#scope-panel .scope-option[data-scope-key="global"]').bounding_box()
                if gb2:
                    sp.mouse.move(gb2['x'] + gb2['width'] * 0.5, gb2['y'] + gb2['height'] * 0.5)
                    sp.wait_for_timeout(160)
                fb2 = sp.locator('#scope-panel .scope-option[data-scope-key="-1001987654410"]').bounding_box()
                if fb2:
                    sp.mouse.move(fb2['x'] + fb2['width'] * 0.5, fb2['y'] + fb2['height'] * 0.5)
                    sp.wait_for_timeout(180)
                mbh = measure(sp, {'expectKey': '-1001987654410'})
                sel_cases['chat10_filter_broad_hover_1440'] = _brief(mbh)
                sp.screenshot(path=str(EV / 'shots' / f'{label}_scope_filter_broad_chat10_1440.jpg'), type='jpeg', quality=78)
                wait_canvas_clear(sp, 4000)
                sp.mouse.move(100, 500); sp.wait_for_timeout(150)
                # keyboard ArrowDown on broad filtered list updates focus key from selected chat10
                inp.focus(); sp.keyboard.press('ArrowDown'); sp.wait_for_timeout(180)
                kfb = sp.evaluate("""() => { const p=document.querySelector('#scope-panel'); return p ? p.getAttribute('data-scope-focus-key') : null; }""")
                mbk = measure(sp, {'expectKey': kfb})
                sel_cases['chat10_filter_broad_keyboard_1440'] = _brief(mbk)
                sel_cases['chat10_filter_broad_keyboard_1440']['focusKeyExpected'] = kfb
                wait_canvas_clear(sp, 4000)
                # filter hiding selected chat10: focus normalizes to first visible row (global)
                inp.fill('Рабочий чат 20'); sp.wait_for_timeout(240); wait_canvas_clear(sp, 4000)
                mhide = measure(sp, {'expectKey': 'global'})
                sel_cases['chat10_filter_hidden_selected_1440'] = _brief(mhide)
                # clearing restores selected chat10 and single active row
                inp.fill(''); sp.wait_for_timeout(240); wait_canvas_clear(sp, 4000)
                mrest = measure(sp, {'expectKey': '-1001987654410'})
                sel_cases['chat10_filter_restored_1440'] = _brief(mrest)
                sel_cases['errors'] = serrs[:10]
                sctx.close()

                # Android bottom sheet: select chat10 via filter, reopen selected row.
                actx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1,
                                           has_touch=True, is_mobile=True)
                actx.add_init_script(INIT_HOOK)
                ap = actx.new_page(); aerrs = []
                ap.on('pageerror', lambda e: aerrs.append(str(e)))
                ap.on('console', lambda m: aerrs.append('console:' + m.text[:160]) if m.type == 'error' else None)
                boot(ap, base, '#/ai')
                _open_clean_select(ap, '-1001987654410', filt='Рабочий чат 10')
                ap.mouse.move(2, 2); ap.wait_for_timeout(60)
                open_scope(ap); wait_scope_ready(ap); ap.wait_for_timeout(160)
                ma = measure(ap, {'expectKey': '-1001987654410'})
                ap.screenshot(path=str(EV / 'shots' / f'{label}_scope_reopen_chat10_android_390.jpg'), type='jpeg', quality=78)
                wait_canvas_clear(ap, 4000)
                sel_cases['chat10_android_390'] = _brief(ma)
                sel_cases['chat10_android_390']['errors'] = aerrs[:5]
                actx.close()

                # Limited role: empty search has zero rows, opaque real panel, no particles.
                ectx = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
                ectx.add_init_script(INIT_HOOK)
                ep = ectx.new_page(); eerrs = []
                ep.on('pageerror', lambda e: eerrs.append(str(e)))
                ep.on('console', lambda m: eerrs.append('console:' + m.text[:160]) if m.type == 'error' else None)
                boot(ep, base, '#/ai', role='limited')
                ep.wait_for_function("() => !!document.querySelector('.scope-trigger')", timeout=15000)
                open_scope(ep)
                try:
                    ep.wait_for_function("() => !!document.querySelector('#scope-panel')", timeout=6000)
                except Exception:
                    open_scope(ep)
                    ep.wait_for_function("() => !!document.querySelector('#scope-panel')", timeout=6000)
                wait_scope_ready(ep); wait_canvas_clear(ep, 4000)
                ei = ep.locator('#scope-panel input[type=search]')
                ei.fill('нет-такого-чата', timeout=8000); ep.wait_for_timeout(220); wait_canvas_clear(ep, 4000)
                me = measure(ep)
                ep.screenshot(path=str(EV / 'shots' / f'{label}_scope_limited_empty.jpg'), type='jpeg', quality=78)
                ei.fill('', timeout=8000); ep.wait_for_timeout(240); wait_canvas_clear(ep, 4000)
                mec = measure(ep)
                sel_cases['limited_empty_1440'] = {'empty': _brief(me), 'restored': _brief(mec)}
                sel_cases['limited_empty_1440']['errors'] = eerrs[:5]
                ectx.close()
            except Exception as eSelCases:
                sel_cases['error'] = str(eSelCases)
                sel_cases['traceback'] = traceback.format_exc()[-3000:]
            out['selectionCases'] = sel_cases
            browser.close()
    finally:
        srv.terminate()
        try: srv.wait(timeout=3)
        except Exception: srv.kill()
    # Checks (structural, not self-graded visual PASS for baseline)
    ch = out['checks']
    w1440 = out['widths'].get('1440', {})
    w390 = out['widths'].get('390', {})
    allw = out['widths']
    both = lambda fn: all(fn(v) for v in allw.values())
    ch['roots_single'] = all(v['calm'].get('roots') == 1 and v['calm'].get('effect') for v in allw.values())
    ch['panel_opaque'] = all((v['calm'].get('panelBgAlpha') is not None and v['calm']['panelBgAlpha'] >= 0.999) for v in allw.values())
    ch['panel_effect_geometry_le2'] = all((v['calm'].get('panelEffectDiff') is not None and v['calm']['panelEffectDiff'] <= 2.0) for v in allw.values())
    ch['row_geometry_le2'] = all((v['calm'].get('maxRowDiff', 99) <= 2.0 and v['calm'].get('maxTitleDiff', 99) <= 2.0) for v in allw.values())
    ch['search_and_subtitle_readable'] = all(v['calm'].get('input', {}).get('rect') and v['calm']['input']['rect'][2] > 20 and any(r.get('subtitle') == 'Глобальные настройки' and (r.get('subtitleDisplay') != 'none') for r in v['calm'].get('rows', [])) for v in allw.values())
    ch['canvas_hidden_calm'] = all(v['calm'].get('canvasDisplay') in ('none', None) for v in allw.values())
    ch['frame_host_not_replica'] = all(f.get('hostTag') == 'DIV' for v in allw.values() for f in v['openingFrames'])
    def frame_not_far_fill(f):
        if not f or not f.get('alpha') or not f.get('bbox') or not f.get('panel'):
            return True
        b = f['bbox']; pan = f['panel']
        bh = b[3] - b[1]; bw = b[2] - b[0]
        return (bh <= 160 and bw <= pan[2] + 40 and
                b[1] >= pan[1] - 20 and b[3] <= pan[1] + pan[3] + 20)
    ch['frame_no_far_panel_fill'] = all(frame_not_far_fill(f) for v in allw.values() for f in v['openingFrames'][:3])
    def px(d):
        p = (d or {}).get('pixels') or {}
        return p if isinstance(p, dict) else {}
    def particle_match_measure(m, key, max_gap=10.0):
        p = px(m)
        return bool(
            p.get('count', 0) > 0 and
            p.get('overlapTargetPx', 0) > 0 and
            p.get('overlapTargetRatio', 0) >= 0.2 and
            p.get('targetBottomGapPx') is not None and
            p.get('targetBottomGapPx') <= max_gap and
            p.get('outsidePanelPx', 0) == 0)
    def brief_match(b, key):
        p = (b or {}).get('pixels') or {}
        try:
            return bool(str((b or {}).get('effectActiveKey')) == str(key) and
                        p.get('count', 0) > 0 and
                        p.get('overlapTargetPx', 0) > 0 and
                        p.get('overlapTargetRatio', 0) >= 0.2 and
                        p.get('targetBottomGapPx') is not None and
                        p.get('targetBottomGapPx') <= 10.0 and
                        p.get('outsidePanelPx', 0) == 0)
        except Exception:
            return False
    def rect_fit(r, cap=2.0):
        if not r: return False
        return max(abs(r[0]), abs(r[1]), abs(r[2]), abs(r[3])) <= cap
    def geom_ok(b):
        dr = (b or {}).get('domActiveRect')
        sr = (b or {}).get('selectedRect')
        diff = 99.0
        if dr and sr:
            diff = max(abs(dr[0]-sr[0]), abs(dr[1]-sr[1]), abs(dr[2]-sr[2]), abs(dr[3]-sr[3]))
        return bool(b and b.get('panelEffectDiff') is not None and b['panelEffectDiff'] <= 2.0 and
                    b.get('maxRowDiff', 99) <= 2.0 and b.get('maxTitleDiff', 99) <= 2.0 and
                    diff <= 2.0 and b.get('keySetsEqual'))
    hv = w1440.get('hover') or {}
    hover_key = hv.get('hoveredKey') or px(hv).get('targetKey')
    ch['hover_follows_row'] = bool(hv) and str(hv.get('effectActiveKey')) == str(hover_key) and particle_match_measure(hv, hover_key)
    ch['hover_no_chat_switch'] = all(((v.get('calm') or {}).get('activeVue') or {}).get('chatId') == ((v.get('hover') or {}).get('activeVue') or {}).get('chatId') for v in allw.values() if v.get('hover') and not v['hover'].get('error'))
    kb = ((w1440.get('flow') or {}).get('keyboard_down') or {})
    kb_key = kb.get('focusKey') or (w1440.get('flow') or {}).get('keyboard_down_key')
    ch['keyboard_follows_active'] = bool(kb) and str(kb.get('effectActiveKey')) == str(kb_key) and particle_match_measure(kb, kb_key)
    sf = w1440.get('selectedFlow') or {}
    sf_reopen = sf.get('reopen') or {}
    ch['select_reopen_active_row'] = (bool(sf) and not sf.get('error') and
        (sf.get('afterPick') or {}).get('chatId') == '-1001987654322' and
        not (sf.get('afterPick') or {}).get('panel') and
        sf_reopen.get('selectedKey') == '-1001987654322' and
        sf_reopen.get('activeClassKeys') == ['-1001987654322'] and
        str(sf_reopen.get('effectActiveKey')) == '-1001987654322' and
        particle_match_measure(sf_reopen, '-1001987654322') and
        (sf.get('calm') or {}).get('canvasDisplay') in ('none', None))
    ch['escape_cleanup'] = (w1440.get('flow', {}).get('after_escape', {}).get('roots') == 0 and not w1440.get('flow', {}).get('after_escape', {}).get('panel'))
    ch['outside_cleanup'] = (w1440.get('flow', {}).get('after_outside_click', {}).get('roots') == 0 and not w1440.get('flow', {}).get('after_outside_click', {}).get('panel'))
    ch['route_cleanup'] = (w1440.get('flow', {}).get('after_route', {}).get('roots') == 0 and not w1440.get('flow', {}).get('after_route', {}).get('panel'))
    ch['cycle_cleanup'] = (w1440.get('cycles') or {}).get('after', {}).get('roots') == 0 and (w1440.get('cycles') or {}).get('after', {}).get('canvases') == 0 and (w1440.get('cycles') or {}).get('after', {}).get('styleTags', 0) <= 1
    ch['no_decrypt_or_scroll_mask_on_menu'] = all(v['calm'].get('decryptOverlays') == 0 and v['calm'].get('scrollMasks') == 0 for v in allw.values())
    ch['android_sheet_aligned'] = (out.get('android_sheet', {}).get('calm', {}).get('panelEffectDiff', 99) <= 2.0 and out.get('android_sheet', {}).get('calm', {}).get('maxRowDiff', 99) <= 2.0)
    ch['dpr2_aligned'] = (out.get('dpr2', {}).get('calm', {}).get('panelEffectDiff', 99) <= 2.0)
    ch['zoom125_aligned'] = (out.get('zoom125', {}).get('calm', {}).get('panelEffectDiff', 99) <= 2.0)
    sc = out.get('selectionCases') or {}
    sc_err = sc.get('error') or (sc.get('errors') or []) or (sc.get('chat10_android_390') or {}).get('errors') or (sc.get('limited_empty_1440') or {}).get('errors')
    ch['selected_global_reopen'] = (not sc.get('error') and
        (sc.get('global_1440') or {}).get('selectedKey') == 'global' and
        (sc.get('global_1440') or {}).get('activeClassKeys') == ['global'] and
        not (sc.get('global_1440') or {}).get('unselectedActiveKeys') and
        (sc.get('global_1440') or {}).get('focusKey') == 'global' and
        str((sc.get('global_1440') or {}).get('effectActiveKey')) == 'global' and
        brief_match(sc.get('global_1440'), 'global') and geom_ok(sc.get('global_1440')))
    ch['selected_master_reopen'] = (not sc.get('error') and
        (sc.get('master_1440') or {}).get('selectedKey') == '-1001987654322' and
        (sc.get('master_1440') or {}).get('activeClassKeys') == ['-1001987654322'] and
        not (sc.get('master_1440') or {}).get('unselectedActiveKeys') and
        (sc.get('master_1440') or {}).get('focusKey') == '-1001987654322' and
        str((sc.get('master_1440') or {}).get('effectActiveKey')) == '-1001987654322' and
        brief_match(sc.get('master_1440'), '-1001987654322') and geom_ok(sc.get('master_1440')))
    ch['selected_chat10_reopen'] = (not sc.get('error') and
        (sc.get('chat10_1440') or {}).get('selectedKey') == '-1001987654410' and
        (sc.get('chat10_1440') or {}).get('activeClassKeys') == ['-1001987654410'] and
        not (sc.get('chat10_1440') or {}).get('unselectedActiveKeys') and
        (sc.get('chat10_1440') or {}).get('focusKey') == '-1001987654410' and
        str((sc.get('chat10_1440') or {}).get('effectActiveKey')) == '-1001987654410' and
        brief_match(sc.get('chat10_1440'), '-1001987654410') and geom_ok(sc.get('chat10_1440')))
    ch['selected_master_hover_leave'] = (not sc.get('error') and
        (sc.get('master_hover_1440') or {}).get('selectedKey') == '-1001987654322' and
        (sc.get('master_hover_1440') or {}).get('hoveredKey') == '-1001987654321' and
        str((sc.get('master_hover_1440') or {}).get('effectActiveKey')) == '-1001987654321' and
        brief_match(sc.get('master_hover_1440'), '-1001987654321') and
        (sc.get('master_leave_1440') or {}).get('selectedKey') == '-1001987654322' and
        str((sc.get('master_leave_1440') or {}).get('effectActiveKey')) == '-1001987654322' and
        brief_match(sc.get('master_leave_1440'), '-1001987654322'))
    ch['selected_master_keyboard'] = (not sc.get('error') and
        (sc.get('master_keyboard_1440') or {}).get('selectedKey') == '-1001987654322' and
        (sc.get('master_keyboard_1440') or {}).get('focusKey') == (sc.get('master_keyboard_1440') or {}).get('focusKeyExpected') and
        (sc.get('master_keyboard_1440') or {}).get('focusKey') not in (None, '', '-1001987654322') and
        str((sc.get('master_keyboard_1440') or {}).get('effectActiveKey')) == str((sc.get('master_keyboard_1440') or {}).get('focusKey')) and
        brief_match(sc.get('master_keyboard_1440'), (sc.get('master_keyboard_1440') or {}).get('focusKey')))
    cf = sc.get('chat10_filter_1440') or {}
    cfh = sc.get('chat10_filter_hover_1440') or {}
    ch['selected_chat10_filter'] = (not sc.get('error') and
        cf.get('selectedKey') == '-1001987654410' and
        cf.get('activeClassKeys') == ['-1001987654410'] and
        not cf.get('unselectedActiveKeys') and
        cf.get('focusKey') == '-1001987654410' and
        cf.get('rowsKeys') == ['global', '-1001987654410'] and
        cf.get('effectActiveKey') == '-1001987654410' and geom_ok(cf) and
        brief_match(cfh, '-1001987654410') and
        cfh.get('focusKey') == '-1001987654410')
    broad = sc.get('chat10_filter_broad_1440') or {}
    broadh = sc.get('chat10_filter_broad_hover_1440') or {}
    ch['selected_chat10_broad_filter'] = (not sc.get('error') and
        broad.get('selectedKey') == '-1001987654410' and
        broad.get('activeClassKeys') == ['-1001987654410'] and
        not broad.get('unselectedActiveKeys') and
        broad.get('focusKey') == '-1001987654410' and
        broad.get('effectActiveKey') == '-1001987654410' and
        broad.get('rowsCount', 0) >= 12 and
        '-1001987654413' in (broad.get('rowsKeys') or []) and
        geom_ok(broad) and
        broadh.get('selectedKey') == '-1001987654410' and
        broadh.get('activeClassKeys') == ['-1001987654410'] and
        not broadh.get('unselectedActiveKeys') and
        broadh.get('focusKey') == '-1001987654410' and
        brief_match(broadh, '-1001987654410'))
    bkey = sc.get('chat10_filter_broad_keyboard_1440') or {}
    ch['selected_chat10_broad_keyboard'] = (not sc.get('error') and
        bkey.get('selectedKey') == '-1001987654410' and
        bkey.get('focusKey') == bkey.get('focusKeyExpected') and
        bkey.get('focusKey') not in (None, '', '-1001987654410') and
        bkey.get('effectActiveKey') == str(bkey.get('focusKey')) and
        set(bkey.get('activeClassKeys') or []) == {'-1001987654410', str(bkey.get('focusKey'))} and
        (bkey.get('unselectedActiveKeys') or []) == [str(bkey.get('focusKey'))] and
        brief_match(bkey, bkey.get('focusKey')))
    hsel = sc.get('chat10_filter_hidden_selected_1440') or {}
    ch['selected_chat10_hidden_filter'] = (not sc.get('error') and
        hsel.get('selectedKey') is None and
        hsel.get('focusKey') == 'global' and
        hsel.get('activeClassKeys') == ['global'] and
        (hsel.get('unselectedActiveKeys') or []) == ['global'] and
        hsel.get('effectActiveKey') == 'global' and
        hsel.get('panelEffectDiff') is not None and hsel['panelEffectDiff'] <= 2.0 and
        hsel.get('maxRowDiff', 99) <= 2.0 and hsel.get('maxTitleDiff', 99) <= 2.0 and
        hsel.get('keySetsEqual') is True)
    clr = sc.get('chat10_filter_cleared_1440') or {}
    rest = sc.get('chat10_filter_restored_1440') or {}
    ch['selected_chat10_filter_restore'] = (not sc.get('error') and
        all((x.get('selectedKey') == '-1001987654410' and
             x.get('activeClassKeys') == ['-1001987654410'] and
             not x.get('unselectedActiveKeys') and
             x.get('focusKey') == '-1001987654410' and
             x.get('effectActiveKey') == '-1001987654410' and
             x.get('rowsCount', 0) > 20 and geom_ok(x))
            for x in (clr, rest)))
    le = sc.get('limited_empty_1440') or {}
    lem = le.get('empty') or {}
    ler = le.get('restored') or {}
    ch['limited_empty_search'] = (not sc.get('error') and
        lem.get('rowsCount') == 0 and lem.get('emptyVisible') is True and
        (lem.get('panelBgAlpha') or 0) >= 0.999 and lem.get('canvasDisplay') in ('none', None) and
        lem.get('roots') == 1 and not ((lem.get('pixels') or {}).get('count', 0)) and
        ler.get('rowsCount', 0) > 0 and (ler.get('panelBgAlpha') or 0) >= 0.999 and
        ler.get('canvasDisplay') in ('none', None, 'block'))
    aa = sc.get('chat10_android_390') or {}
    ch['android_sheet_selected_reopen'] = (not sc.get('error') and
        aa.get('placement') == 'sheet' and aa.get('selectedKey') == '-1001987654410' and
        aa.get('activeClassKeys') == ['-1001987654410'] and
        not aa.get('unselectedActiveKeys') and aa.get('focusKey') == '-1001987654410' and
        str(aa.get('effectActiveKey')) == '-1001987654410' and
        brief_match(aa, '-1001987654410') and geom_ok(aa))
    ch['selection_cases_no_errors'] = not sc_err
    ch['no_errors'] = not out['errors'] and not out.get('android_sheet', {}).get('errors') and not sc_err
    out['schema'] = 2
    (EV / 'raw' / f'{label}_fx_select.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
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
