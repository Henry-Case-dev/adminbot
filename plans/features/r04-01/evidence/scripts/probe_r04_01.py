#!/usr/bin/env python3
"""R04-01 evidence probe: isolated Particle Scroll content-shape/pattern fixture.

Runs the real web/ files of a worktree (candidate or baseline) in headless
Chromium/SwiftShader against the evidence test page (real neural.css/card
classes, transparent gaps over a fixed contrasting pattern), captures the
diagnostic layers (DOM, content raster, base pass, particles, final),
sequential frames, pixel measurements and interactive/cache/responsive flows.
No production, Telegram, network or user data is touched.
"""
from __future__ import annotations
import argparse, base64, hashlib, json, pathlib, struct, subprocess, sys, time, zlib
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
EVIDENCE = HERE.parent
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
HOOK = """(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    return orig.call(this, type, opts);
  };
})();"""

def read_png(path_or_bytes):
    b = pathlib.Path(path_or_bytes).read_bytes() if not isinstance(path_or_bytes, (bytes, bytearray)) else path_or_bytes
    assert b[:8] == b'\x89PNG\r\n\x1a\n'
    p = 8; w = h = bit = ct = 0; idat = []
    while p < len(b):
        ln = struct.unpack('>I', b[p:p+4])[0]; typ = b[p+4:p+8]; data = b[p+8:p+8+ln]; p += 12 + ln
        if typ == b'IHDR':
            w, h, bit, ct = struct.unpack('>IIBB', data[:10])
        elif typ == b'IDAT':
            idat.append(data)
        elif typ == b'IEND':
            break
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[ct]
    raw = zlib.decompress(b''.join(idat))
    stride = w * ch
    out = bytearray(h * stride)
    pos = 0
    for y in range(h):
        f = raw[pos]; pos += 1
        row = raw[pos:pos+stride]; pos += stride
        base = y * stride
        for x in range(stride):
            a = out[base + x - ch] if x >= ch else 0
            bb = out[base - stride + x] if y > 0 else 0
            c = out[base - stride + x - ch] if (y > 0 and x >= ch) else 0
            v = row[x]
            if f == 1: v = (v + a) & 255
            elif f == 2: v = (v + bb) & 255
            elif f == 3: v = (v + ((a + bb) >> 1)) & 255
            elif f == 4:
                pp = a + bb - c; pa = abs(pp - a); pb = abs(pp - bb); pc = abs(pp - c)
                v = (v + (a if pa <= pb and pa <= pc else (bb if pb <= pc else c))) & 255
            out[base + x] = v
    return {'w': w, 'h': h, 'ch': ch, 'data': bytes(out)}

def save_dataurl(path, data):
    if not data or ',' not in data:
        return None
    path.write_bytes(base64.b64decode(data.split(',', 1)[1]))
    return str(path)

def png_metrics(im):
    w, h, ch, d = im['w'], im['h'], im['ch'], im['data']
    if ch != 4:
        return {'w': w, 'h': h, 'ch': ch}
    a = d[3::4]
    n = w * h
    nz = sum(1 for v in a if v > 8)
    full = sum(1 for v in a if v > 200)
    # max consecutive alpha>8 run per row
    max_run = 0; max_row = 0; full_rows = 0
    for y in range(h):
        row = a[y*w:(y+1)*w]
        run = best = 0
        for v in row:
            if v > 8:
                run += 1
                if run > best: best = run
            else:
                run = 0
        if best > max_run: max_run, max_row = best, y
        if sum(1 for v in row if v > 8) > 0.95 * w: full_rows += 1
    return {'w': w, 'h': h, 'ch': ch, 'nonzeroPct': round(nz / n * 100, 3),
            'opaquePct': round(full / n * 100, 3),
            'maxAlphaRunPx': max_run, 'maxAlphaRunY': max_row,
            'fullWidthOpaqueRowsPct': round(full_rows / h * 100, 2),
            'meanAlpha': round(sum(a) / n / 255, 5)}

def alpha_region(im, box):
    w, h, d = im['w'], im['h'], im['data']
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    x0 = max(0, x0); y0 = max(0, y0); x1 = min(w, x1); y1 = min(h, y1)
    if x1 <= x0 or y1 <= y0: return {'pixels': 0, 'nonzeroPct': 0, 'meanAlpha': 0}
    n = 0; nz = 0; s = 0
    for y in range(y0, y1):
        base = y * w * 4
        for x in range(x0, x1):
            v = d[base + x*4 + 3]; s += v; n += 1
            if v > 8: nz += 1
    return {'pixels': n, 'nonzeroPct': round(nz / max(1, n) * 100, 3),
            'meanAlpha': round(s / max(1, n), 3)}

def diff_region(a, b, box):
    w, h = a['w'], a['h']; x0, y0, x1, y1 = [int(round(v)) for v in box]
    x0 = max(0, x0); y0 = max(0, y0); x1 = min(w, x1); y1 = min(h, y1)
    if x1 <= x0 or y1 <= y0: return {'pixels': 0, 'mean': 0, 'max': 0, 'changedPct': 0}
    da, db = a['data'], b['data']; ca, cb = a['ch'], b['ch']
    n = 0; s = 0; mx = 0; changed = 0
    for y in range(y0, y1):
        ba = y * w * ca; bb = y * b['w'] * cb
        for x in range(x0, x1):
            ia = ba + x * ca; ib = bb + x * cb
            dd = abs(da[ia] - db[ib]) + abs(da[ia+1] - db[ib+1]) + abs(da[ia+2] - db[ib+2])
            s += dd; n += 1
            if dd > mx: mx = dd
            if dd > 24: changed += 1
    return {'pixels': n, 'mean': round(s / max(1, n) / 3, 3), 'max': mx,
            'changedPct': round(changed / max(1, n) * 100, 3)}

def row_profile_diff(a, b, threshold=24):
    w, h = a['w'], a['h']; da, db = a['data'], b['data']; ca, cb = a['ch'], b['ch']
    rows = []; max_pct = 0; max_y = 0
    for y in range(h):
        ba = y * w * ca; bb = y * b['w'] * cb; changed = 0; s = 0
        for x in range(w):
            ia = ba + x * ca; ib = bb + x * cb
            dd = abs(da[ia] - db[ib]) + abs(da[ia+1] - db[ib+1]) + abs(da[ia+2] - db[ib+2])
            if dd > threshold: changed += 1
            s += dd
        pct = changed / w * 100
        if pct > max_pct: max_pct, max_y = pct, y
        if pct > 50: rows.append({'y': y, 'changedPct': round(pct, 2), 'meanDiff': round(s / w / 3, 2)})
    return {'maxRowChangedPct': round(max_pct, 2), 'maxRowY': max_y,
            'commonLineRows': rows[:24], 'commonLineCount': len(rows)}

def particles_near_glyphs(points_im, source_im, rect, max_dist=64):
    # source/points share overlay rect pixel space; sample coarse source glyph cells
    pw, ph, pd = points_im['w'], points_im['h'], points_im['data']
    sw, sh, sd = source_im['w'], source_im['h'], source_im['data']
    cell = 4
    gw, gh = (sw + cell - 1) // cell, (sh + cell - 1) // cell
    glyph = bytearray(gw * gh)
    for y in range(0, sh, 2):
        base = y * sw * 4
        gy = y // cell
        for x in range(0, sw, 2):
            if sd[base + x*4 + 3] > 8:
                glyph[gy * gw + (x // cell)] = 1
    parts = []; in_gap = 0; total = 0; near = 0
    # downscale search grid radius in cells
    rad = max_dist // cell
    for y in range(0, ph, 2):
        base = y * pw * 4
        for x in range(0, pw, 2):
            if pd[base + x*4 + 3] > 8:
                total += 1
                gx = x * sw / max(1, pw) / cell; gy = y * sh / max(1, ph) / cell
                ok = False
                for dy in range(-rad, rad+1, 4):
                    yy = int(gy) + dy
                    if yy < 0 or yy >= gh: continue
                    off = yy * gw
                    for dx in range(-rad, rad+1, 4):
                        xx = int(gx) + dx
                        if 0 <= xx < gw and glyph[off + xx]:
                            ok = True; break
                    if ok: break
                if ok: near += 1
    return {'sampledParticlePixels': total,
            'nearGlyphPct': round(near / max(1, total) * 100, 2)}

def map_box(box, rect, im):
    # screen box -> image pixel box using overlay canvas CSS rect
    l, t, w, h = rect
    sx = im['w'] / max(1, w); sy = im['h'] / max(1, h)
    return [(box[0]-l)*sx, (box[1]-t)*sy, (box[2]-l)*sx, (box[3]-t)*sy]

def bright_in(im, box, threshold=150):
    w, h, ch, d = im['w'], im['h'], im['ch'], im['data']
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    x0 = max(0, x0); y0 = max(0, y0); x1 = min(w, x1); y1 = min(h, y1)
    n = 0; total = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            i = (y * w + x) * ch
            total += 1
            if d[i] > threshold and d[i+1] > threshold and d[i+2] > threshold:
                n += 1
    return {'brightPx': n, 'pixels': total}

def centroid_compare(dom_im, source_im, box, rect):
    mp = map_box(box, rect, source_im)
    w, h, d = source_im['w'], source_im['h'], source_im['data']
    x0, y0, x1, y1 = [int(round(v)) for v in mp]
    x0 = max(0, x0); y0 = max(0, y0); x1 = min(w, x1); y1 = min(h, y1)
    scx = scy = sn = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            if d[(y * w + x) * 4 + 3] > 8:
                scx += x; scy += y; sn += 1
    dw, dh, dc, dd = dom_im['w'], dom_im['h'], dom_im['ch'], dom_im['data']
    dx0, dy0, dx1, dy1 = [int(round(v)) for v in box]
    dx0 = max(0, dx0); dy0 = max(0, dy0); dx1 = min(dw, dx1); dy1 = min(dh, dy1)
    dcx = dcy = dn = 0
    for y in range(dy0, dy1):
        for x in range(dx0, dx1):
            i = (y * dw + x) * dc
            if dd[i] > 150 and dd[i+1] > 150 and dd[i+2] > 150:
                dcx += x; dcy += y; dn += 1
    if not sn or not dn:
        return {'sourcePx': sn, 'domPx': dn, 'deltaPx': None}
    fx = source_im['w'] / max(1, rect[2]); fy = source_im['h'] / max(1, rect[3])
    scx_s = rect[0] + (scx / sn) / fx; scy_s = rect[1] + (scy / sn) / fy
    dcx_s = dcx / dn; dcy_s = dcy / dn
    return {'sourcePx': sn, 'domPx': dn,
            'sourceCentroidScreen': [round(scx_s, 2), round(scy_s, 2)],
            'domCentroidScreen': [round(dcx_s, 2), round(dcy_s, 2)],
            'deltaPx': [round(scx_s - dcx_s, 2), round(scy_s - dcy_s, 2)]}

def analyze_frame(dom_im, final_im, base_im, points_im, source_im, state, label, out_dir):
    rect = state['overlayRect'] or [0, 0, dom_im['w'], dom_im['h']]
    cards = state['cards']; gaps = state['gaps']; h = dom_im['h']; w = dom_im['w']
    masked = state.get('masked') or []
    # gap boxes clipped to viewport and away from active masked cards (lateral/particle allowance)
    gap_boxes = []; far_gap_boxes = []
    for g in gaps:
        y0 = max(0, g['top']); y1 = min(h, g['bottom'])
        if y1 - y0 < 8: continue
        box = (0, y0, w, y1)
        gap_boxes.append(box)
        near_active = False
        for m in masked:
            if not (m['bottom'] < g['top'] - 48 or m['top'] > g['bottom'] + 48):
                near_active = True
        if not near_active:
            far_gap_boxes.append(box)
    res = {
        'label': label,
        'source': png_metrics(source_im),
        'base': png_metrics(base_im),
        'points': png_metrics(points_im),
        'finalVsDom': diff_region(dom_im, final_im, (0, 0, w, h)),
        'rowProfile': row_profile_diff(dom_im, final_im),
        'gapAlphaSource': [alpha_region(source_im, map_box(b, rect, source_im)) for b in gap_boxes[:4]],
        'gapAlphaBase': [alpha_region(base_im, map_box(b, rect, base_im)) for b in gap_boxes[:4]],
        'farGapDiff': [diff_region(dom_im, final_im, b) for b in far_gap_boxes[:4]],
        'allGapDiff': [diff_region(dom_im, final_im, b) for b in gap_boxes[:8]],
        'pointsNearGlyphs': particles_near_glyphs(points_im, source_im, rect),
        'overlayRect': rect,
        'masked': masked,
        'cardsInViewport': [c for c in cards if c['bottom'] > 0 and c['top'] < h],
        'gapsInViewport': [g for g in gaps if g['bottom'] > 0 and g['top'] < h],
    }
    # dominant full-card rectangle signal in source/base: alpha inside active card box vs its gaps
    active_boxes = []
    for m in masked:
        y0 = max(0, m['top']); y1 = min(h, m['bottom'])
        if y1 - y0 > 8:
            active_boxes.append(map_box((0, y0, w, y1), rect, source_im))
    res['activeSourceAlpha'] = [alpha_region(source_im, b) for b in active_boxes[:3]]
    res['activeBaseAlpha'] = [alpha_region(base_im, b) for b in active_boxes[:3]]
    ctrl = state.get('controls') or {}
    btn = ctrl.get('button'); after = ctrl.get('after'); secret = ctrl.get('secret')
    if btn and btn.get('rect'):
        box = btn['rect']
        res['controls'] = {
            'button': {
                'fill': btn.get('fill'), 'color': btn.get('color'), 'text': btn.get('text'),
                'activeBright': bright_in(final_im, box), 'domBright': bright_in(dom_im, box),
                'activeVsDom': diff_region(dom_im, final_im, box),
                'sourceAlpha': alpha_region(source_im, map_box(box, rect, source_im)),
            }
        }
        if after and after.get('rect'):
            res['controls']['after'] = {
                'fill': after.get('fill'),
                'sourceAlpha': alpha_region(source_im, map_box(after['rect'], rect, source_im)),
                'activeBright': bright_in(final_im, after['rect']), 'domBright': bright_in(dom_im, after['rect']),
                'alignment': centroid_compare(dom_im, source_im, after['rect'], rect),
            }
        if secret and secret.get('rect'):
            res['controls']['secret'] = {
                'fill': secret.get('fill'),
                'sourceAlpha': alpha_region(source_im, map_box(secret['rect'], rect, source_im)),
            }
    return res

def run_probe(args):
    out_dir = pathlib.Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'shots').mkdir(exist_ok=True)
    (out_dir / 'frames').mkdir(exist_ok=True)
    (out_dir / 'layers').mkdir(exist_ok=True)
    port = args.port
    srv = subprocess.Popen([sys.executable, str(HERE / 'fixture_server.py'),
                            '--port', str(port), '--root', str(args.root)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(0.8)
    report = {'label': args.label, 'root': str(args.root), 'viewport': [1280, 800],
              'emulation': 'headless Chromium/SwiftShader software WebGL; no hardware GPU/Telegram',
              'scenarios': {}, 'measures': {}}
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)
            ctx = browser.new_context(viewport={'width': 1280, 'height': 800}, device_scale_factor=1)
            ctx.add_init_script(HOOK)
            page = ctx.new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
            page.goto(f'http://127.0.0.1:{port}/test_page.html', wait_until='load')
            page.wait_for_function("() => window.NeuralScene && window.NeuralVendor && window.NeuralVendor.hasCapture && window.NeuralVendor.hasCanvasUI", timeout=20000)
            page.wait_for_timeout(350)
            init = page.evaluate("() => window.__r04.init()")
            report['init'] = init
            if not init.get('hasEngine'):
                raise RuntimeError('scroll engine unavailable: %r' % (init,))
            # wait for warm snapshots
            try:
                page.wait_for_function("""() => { const sc=window.__r04.scene; if(!sc||!sc._scrollCache) return false;
                  let n=0; sc._scrollCache.forEach(s=>{ if(s.__ncContentShape==='snapshot'||s.__ncContentShape==null) n++; });
                  return n >= 4; }""", timeout=12000)
            except Exception:
                pass
            page.wait_for_timeout(300)
            state0 = page.evaluate("() => window.__r04.state()")
            report['warm'] = {'cache': state0['cache'], 'shapes': state0['cacheShapes'],
                              'cachePixels': state0['cachePixels'], 'blocks': state0['blocks']}
            shots = out_dir / 'shots'; frames = out_dir / 'frames'; layers = out_dir / 'layers'
            # pick scroll top placing card 4 at band centre
            info = page.evaluate("""() => { const sc=window.__r04.scene; const main=document.querySelector('main.scroll-area');
              const r=main.getBoundingClientRect(); const cards=Array.from(document.querySelectorAll('.card'));
              const c=cards[4].getBoundingClientRect(); const point=sc._scrollPoint?sc._scrollPoint():0.76;
              const band=sc._scrollBandHeight?sc._scrollBandHeight():160;
              const bandTop = r.top + r.height * point;
              const docTop = c.top + main.scrollTop;
              return {scrollTop: Math.max(0, docTop - bandTop + 80), scroller:[r.left,r.top,r.width,r.height],
                bandTop, docTop, band}; }""")
            fixed_top = info['scrollTop']
            report['fixedTop'] = info
            # fixed active phase first (capture layers before any long Python PNG work)
            page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
            page.wait_for_timeout(520)
            st = page.evaluate("() => window.__r04.state()")
            report['scenarios']['fixedPhase'] = st
            layers_cap = page.evaluate("() => window.__r04.captureLayers()")
            final_bytes = page.screenshot()
            (shots / f'{args.label}_fixed_final.png').write_bytes(final_bytes)
            # DOM baseline screenshot at same fixed top (overlay hidden, masks removed)
            page.evaluate("() => window.__r04.hideOverlayForDom()")
            page.wait_for_timeout(90)
            dom_bytes = page.screenshot()
            (shots / f'{args.label}_fixed_dom.png').write_bytes(dom_bytes)
            src_im = base_im = points_im = None
            if layers_cap.get('source'):
                save_dataurl(layers / f'{args.label}_fixed_source.png', layers_cap['source'])
                src_im = read_png(layers / f'{args.label}_fixed_source.png')
            draws = layers_cap.get('draws') or []
            base_draw = next((d for d in draws if d['mode'] in (4, 5)), None)
            point_draw = next((d for d in draws if d['mode'] == 0), None)
            if base_draw:
                save_dataurl(layers / f'{args.label}_fixed_base.png', base_draw['data'])
                base_im = read_png(layers / f'{args.label}_fixed_base.png')
            if point_draw:
                save_dataurl(layers / f'{args.label}_fixed_points.png', point_draw['data'])
                points_im = read_png(layers / f'{args.label}_fixed_points.png')
            dom_im = read_png(dom_bytes)
            final_im = read_png(final_bytes)
            report['measures'].setdefault('fixed', {})
            if src_im and base_im and points_im:
                report['measures']['fixed'] = analyze_frame(dom_im, final_im, base_im, points_im, src_im, st, args.label, out_dir)
            report['measures']['fixed']['drawsAvailable'] = bool(draws)
            report['measures']['fixed']['overlayClip'] = st.get('overlayClip')
            report['measures']['fixed']['overlayVisible'] = st.get('overlayVisible')
            report['measures']['fixed']['masks'] = len(st.get('masked') or [])
            report['measures']['fixed']['sourceSize'] = layers_cap.get('sourceSize')
            report['measures']['fixed']['overlaySize'] = layers_cap.get('overlaySize')
            report['measures']['fixed']['drawModes'] = [d['mode'] for d in draws]
            # sequential hold-phase frames at successive scroll steps (block crossing band)
            seq = []
            for k, off in enumerate([-160, -80, 0, 80, 160]):
                page.evaluate("(t) => window.__r04.holdPhase(t)", max(0, fixed_top + off))
                page.wait_for_timeout(240)
                fps = page.screenshot(type='jpeg', quality=82)
                p = frames / f'{args.label}_seq_{k}.jpg'; p.write_bytes(fps)
                s = page.evaluate("() => window.__r04.state()")
                seq.append({'k': k, 'top': s['top'], 'masked': s['masked'], 'overlayVisible': s['overlayVisible'],
                            'cacheShapes': s['cacheShapes'], 'sourceSize': s['sourceSize']})
            report['scenarios']['sequential'] = seq
            # settle + sharp single copy
            page.evaluate("() => { window.__r04.restoreSettle(); }")
            page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
            page.wait_for_timeout(120)
            page.evaluate("() => { const sc=window.__r04.scene; window.__r04.restoreSettle(); if(sc._settleScrollNow) sc._settleScrollNow(); }")
            page.wait_for_timeout(650)
            settled_state = page.evaluate("() => window.__r04.state()")
            settled_bytes = page.screenshot()
            (shots / f'{args.label}_settled.png').write_bytes(settled_bytes)
            settled_im = read_png(settled_bytes)
            # DOM reference at same scroll (hide overlay if still visible)
            page.evaluate("() => window.__r04.hideOverlayForDom()")
            page.wait_for_timeout(80)
            dom2_bytes = page.screenshot()
            dom2_im = read_png(dom2_bytes)
            report['measures']['settled'] = {
                'state': {k: settled_state.get(k) for k in ('top','overlayVisible','masked','settling','cacheShapes')},
                'vsDom': diff_region(dom2_im, settled_im, (0, 0, 1280, 800)),
                'textFill': page.evaluate("() => getComputedStyle(document.querySelector('[data-card=\"4\"] .test-big')).webkitTextFillColor"),
            }
            # CPU update during active scroll
            page.evaluate("() => window.__r04.restoreSettle()")
            page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
            page.wait_for_timeout(160)
            before_state = page.evaluate("() => window.__r04.state()")
            before_hash = page.evaluate("""() => { const sc=window.__r04.scene; const c=document.querySelector('[data-card="4"]'); const s=sc._scrollCache.get(c); return s && s.toDataURL ? s.toDataURL('image/png').slice(-80) : null; }""")
            page.evaluate("() => window.__r04.setCpu(4, 'CPU 99.9%')")
            page.wait_for_timeout(180)
            cpu_state = page.evaluate("() => window.__r04.state()")
            cpu_fill = page.evaluate("() => getComputedStyle(document.querySelector('[data-card=\"4\"] .test-big')).webkitTextFillColor")
            cpu_text = page.evaluate("() => document.querySelector('[data-card=\"4\"] .test-big').textContent")
            # force settle/warm recapture and compare snapshot hash after
            page.evaluate("() => { const sc=window.__r04.scene; window.__r04.restoreSettle(); if(sc._settleScrollNow) sc._settleScrollNow(); }")
            page.wait_for_timeout(500)
            try:
                page.wait_for_function("""() => { const sc=window.__r04.scene; const c=document.querySelector('[data-card="4"]'); const s=sc._scrollCache.get(c); return !!(s && s.__ncContentShape === 'snapshot'); }""", timeout=6000)
            except Exception:
                pass
            after_hash = page.evaluate("""() => { const sc=window.__r04.scene; const c=document.querySelector('[data-card="4"]'); const s=sc._scrollCache.get(c); return s && s.toDataURL ? s.toDataURL('image/png').slice(-80) : null; }""")
            report['scenarios']['cpuUpdate'] = {
                'beforeState': {k: before_state.get(k) for k in ('top','overlayVisible','overlayClip','settling','cacheShapes')},
                'beforeMasks': len(before_state.get('masked') or []),
                'state': {k: cpu_state.get(k) for k in ('top','overlayVisible','overlayClip','settling','cacheShapes')},
                'textFill': cpu_fill, 'text': cpu_text,
                'beforeSnapshotTail': before_hash, 'afterSnapshotTail': after_hash,
                'snapshotChanged': before_hash != after_hash,
                'masksAfterUpdate': len(cpu_state.get('masked') or [])}
            # deterministic in-flight capture race (old promise resolves after data mutation)
            race_installed = page.evaluate("""() => {
              const sc=window.__r04.scene; const card=document.querySelector('[data-card="4"]');
              if (typeof sc._invalidateScrollBlock !== 'function') return false;
              window.__race={card, calls:0, pending:false, resolved:false, oldRef:null, newRef:null,
                oldText:card.querySelector('.test-big').textContent};
              const orig=window.NeuralVendor.snapshot;
              window.__race.prevSnapshot=orig;
              window.NeuralVendor.snapshot=function(el, opts){
                if (el === card && window.__race.calls === 0) {
                  window.__race.calls++;
                  return orig.call(this, el, opts).then(function(c){
                    window.__race.pending=true; window.__race.oldRef=c;
                    return new Promise(function(res){
                      window.__race.resolve=function(){
                        card.querySelector('.test-big').textContent='CPU 77.7%';
                        window.__race.mutated=true;
                        setTimeout(function(){ window.__race.resolved=true; res(c); }, 120);
                      };
                    });
                  });
                }
                if (el === card) window.__race.calls++;
                const p = orig.apply(this, arguments);
                if (el === card) p.then(function(c){ window.__race.newRef=c; });
                return p;
              };
              sc._scrollSettling=true;
              sc._invalidateScrollBlock(card);
              window.__race.genInvalidated = typeof sc._scrollBlockGeneration === 'function' ? sc._scrollBlockGeneration(card) : null;
              sc._scheduleScrollPrewarm(0);
              return true;
            }""")
            try:
                if not race_installed:
                    raise RuntimeError('skipped: baseline has no _invalidateScrollBlock')
                page.wait_for_function("() => window.__race && window.__race.pending", timeout=20000)
                page.evaluate("() => window.__race.resolve()")
                page.wait_for_timeout(180)
                race_mid = page.evaluate("""() => { const sc=window.__r04.scene; const card=window.__race.card;
                  const cached=sc._scrollCache.get(card);
                  return {liveText:card.querySelector('.test-big').textContent, oldText:window.__race.oldText,
                    mutated:!!window.__race.mutated, cacheIsOldRef:cached===window.__race.oldRef,
                    inSnapshotEls:!!(sc._scrollSnapshotEls && sc._scrollSnapshotEls.has(card)),
                    cacheShape:cached&&cached.__ncContentShape, gen:(typeof sc._scrollBlockGeneration === 'function' ? sc._scrollBlockGeneration(card) : null)}; }""")
                try:
                    page.wait_for_function("""() => { const sc=window.__r04.scene; const card=window.__race.card;
                      const c=sc._scrollCache.get(card);
                      return !!(c && c.__ncContentShape==='snapshot' && window.__race.newRef && c===window.__race.newRef); }""", timeout=12000)
                except Exception:
                    pass
                race_after = page.evaluate("""() => { const sc=window.__r04.scene; const card=window.__race.card;
                  const cached=sc._scrollCache.get(card);
                  return {liveText:card.querySelector('.test-big').textContent,
                    cacheShape:cached&&cached.__ncContentShape,
                    cacheIsOldRef:cached===window.__race.oldRef,
                    cacheIsNewRef:cached===window.__race.newRef,
                    inSnapshotEls:!!(sc._scrollSnapshotEls && sc._scrollSnapshotEls.has(card)),
                    gen:(typeof sc._scrollBlockGeneration === 'function' ? sc._scrollBlockGeneration(card) : null), calls:window.__race.calls,
                    newSnapAvailable:!!window.__race.newRef}; }""")
                report['scenarios']['inFlightMutation'] = {
                    'genInvalidated': page.evaluate("() => window.__race.genInvalidated"),
                    'mid': race_mid, 'after': race_after}
            except Exception as eRace:
                report['scenarios']['inFlightMutation'] = {'error': str(eRace)}
            try:
                page.evaluate("() => { if (window.__race && window.__race.prevSnapshot) window.NeuralVendor.snapshot = window.__race.prevSnapshot; }")
            except Exception:
                pass
            # interactions: click button / secret input / selection while overlay active, header/footer untouched
            page.evaluate("() => window.__r04.restoreSettle()")
            page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
            page.wait_for_timeout(180)
            inter_pre = page.evaluate("() => window.__r04.state()")
            secret_fill = page.locator('[data-secret]').evaluate("e => getComputedStyle(e).webkitTextFillColor")
            log_fill = page.locator('[data-log]').evaluate("e => getComputedStyle(e).webkitTextFillColor")
            sel_text = page.evaluate("""() => { const el=document.querySelector('[data-title="4"]'); const r=document.createRange(); r.selectNodeContents(el); const s=getSelection(); s.removeAllRanges(); s.addRange(r); return s.toString(); }""")
            click_err = None
            try:
                page.locator('[data-test-btn]').click(timeout=5000)
            except Exception as eClick:
                click_err = str(eClick)[:200]
            # header/footer must stay untouched while active effect is visible
            inter_bytes = page.screenshot()
            (shots / f'{args.label}_interactions.png').write_bytes(inter_bytes)
            inter_state = page.evaluate("() => ({clicks: window.__btnClicks, masks: document.querySelectorAll('[data-nc-scroll-mask]').length})")
            # reference DOM screenshot at same state (hide only)
            page.evaluate("() => window.__r04.hideOverlayForDom()")
            page.wait_for_timeout(80)
            inter_dom = page.screenshot()
            # restore active effect, then exercise the native secret input (focus/input
            # is the existing regional cancellation path; value must remain native)
            page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
            page.wait_for_timeout(160)
            fill_err = None
            inp = page.locator('[data-secret]')
            try:
                inp.fill('секрет-проверка', timeout=4000)
            except Exception as eFill:
                fill_err = str(eFill)[:200]
            after_input_state = page.evaluate("() => window.__r04.state()")
            inter_state2 = page.evaluate("() => ({clicks: window.__btnClicks, secret: document.querySelector('[data-secret]') ? document.querySelector('[data-secret]').value : null, masks: document.querySelectorAll('[data-nc-scroll-mask]').length})")
            inter_im = read_png(inter_bytes); inter_dom_im = read_png(inter_dom)
            report['scenarios']['interactions'] = {
                'preMasks': len(inter_pre.get('masked') or []),
                'preMaskedCards': inter_pre.get('masked'),
                'secretTextFill': secret_fill, 'logTextFill': log_fill,
                'selectedText': sel_text, 'state': inter_state, 'stateAfterInput': inter_state2,
                'clickError': click_err, 'fillError': fill_err,
                'afterInputOverlay': after_input_state.get('overlayVisible'),
                'afterInputMasks': len(after_input_state.get('masked') or []),
                'headerDiff': diff_region(inter_im, inter_dom_im, (0, 0, 1280, 44)),
                'footerDiff': diff_region(inter_im, inter_dom_im, (0, 772, 1280, 800)),
            }
            # structural substitution: replace active card content (new text/height) while active
            page.evaluate("() => window.__r04.restoreSettle()")
            page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
            page.wait_for_timeout(160)
            page.evaluate("""() => {
              const c=document.querySelector('[data-card="4"] .test-inner');
              c.innerHTML='<h2 class="test-title">Блок 5 — обновлённая структура</h2><div class="test-line">Новый текст после структурной подмены, другая высота блока.</div><div class="test-big">CPU 88.8%</div>'; }""")
            page.wait_for_timeout(260)
            struct_state = page.evaluate("() => window.__r04.state()")
            struct_fill = page.evaluate("() => getComputedStyle(document.querySelector('[data-card=\"4\"] .test-big')).webkitTextFillColor")
            struct_text = page.evaluate("() => document.querySelector('[data-card=\"4\"] .test-big').textContent")
            struct_bytes = page.screenshot(type='jpeg', quality=82)
            (shots / f'{args.label}_structural.jpg').write_bytes(struct_bytes)
            report['scenarios']['structural'] = {'state': struct_state, 'textFill': struct_fill, 'text': struct_text,
                                                'masks': len(struct_state.get('masked') or [])}
            # recovery prewarm after settle
            page.evaluate("() => { const sc=window.__r04.scene; window.__r04.restoreSettle(); if(sc._settleScrollNow) sc._settleScrollNow(); }")
            page.wait_for_timeout(500)
            try:
                page.wait_for_function("""() => { const sc=window.__r04.scene; if(!sc||!sc._scrollCache) return false;
                  const c=document.querySelector('[data-card="4"]'); const s=sc._scrollCache.get(c);
                  return !!(s && s.__ncContentShape === 'snapshot'); }""", timeout=6000)
            except Exception:
                pass
            rec_state = page.evaluate("() => window.__r04.state()")
            page.evaluate("() => window.__r04.restoreSettle()")
            page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
            page.wait_for_timeout(180)
            rec_active = page.evaluate("() => window.__r04.state()")
            report['scenarios']['recovered'] = {'cacheShapes': rec_state['cacheShapes'], 'cache': rec_state['cache'],
                'activeMasks': len(rec_active.get('masked') or []),
                'activeMasked': rec_active.get('masked'),
                'activeOverlay': rec_active.get('overlayVisible')}
            # auto quality budget profiles
            qprof = []
            for lvl in (0, 1, 2, 0):
                page.evaluate("(l) => { const sc=window.__r04.scene; if(sc._applyBudgetLevel) sc._applyBudgetLevel('scroll', l, 'r04-probe'); }", lvl)
                page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
                page.wait_for_timeout(160)
                stq = page.evaluate("() => window.__r04.state()")
                layersq = page.evaluate("() => window.__r04.captureLayers()")
                srcq = None
                if layersq.get('source'):
                    pth = layers / f'{args.label}_q{lvl}_source.png'
                    save_dataurl(pth, layersq['source'])
                    srcq = png_metrics(read_png(pth))
                qprof.append({'level': lvl, 'sourceSize': layersq.get('sourceSize'), 'masks': len(stq.get('masked') or []),
                              'source': srcq, 'overlayVisible': stq.get('overlayVisible')})
            report['scenarios']['qualityProfiles'] = qprof
            # wheel slow/inertia/reverse frames
            page.evaluate("() => { const sc=window.__r04.scene; window.__r04.restoreSettle(); sc._scrollSettling=true; }")
            page.evaluate("(t) => { document.querySelector('main.scroll-area').scrollTop = t; }", 0)
            page.wait_for_timeout(900)
            pt = page.evaluate("() => { const r=document.querySelector('main.scroll-area').getBoundingClientRect(); return {x:r.left+r.width/2,y:r.top+r.height*0.55}; }")
            page.mouse.move(pt['x'], pt['y'])
            wheel_frames = []
            for k in range(8):
                page.mouse.wheel(0, 55)
                page.wait_for_timeout(170)
                stw = page.evaluate("() => window.__r04.state()")
                b = page.screenshot(type='jpeg', quality=82)
                fp = frames / f'{args.label}_wheel_down_{k}.jpg'; fp.write_bytes(b)
                wheel_frames.append({'k': k, 'top': stw['top'], 'overlayVisible': stw['overlayVisible'],
                                     'masks': len(stw['masked']), 'cacheShapes': stw['cacheShapes']})
            # reverse
            reverse_frames = []
            for k in range(4):
                page.mouse.wheel(0, -70)
                page.wait_for_timeout(170)
                stw = page.evaluate("() => window.__r04.state()")
                b = page.screenshot(type='jpeg', quality=82); (frames / f'{args.label}_wheel_up_{k}.jpg').write_bytes(b)
                reverse_frames.append({'k': k, 'top': stw['top'], 'overlayVisible': stw['overlayVisible'],
                                       'masks': len(stw['masked'])})
            # scripted inertia/momentum after wheel
            page.evaluate("""() => new Promise(resolve => {
              const main=document.querySelector('main.scroll-area'); let v=22; let n=0;
              function step(){ main.scrollTop = Math.min(main.scrollHeight-main.clientHeight, main.scrollTop+v);
                v*=0.88; n++; if(n<28 && v>0.4) requestAnimationFrame(step); else resolve(); }
              requestAnimationFrame(step);
            })""")
            page.wait_for_timeout(900)
            inertia_state = page.evaluate("() => window.__r04.state()")
            page.wait_for_timeout(700)
            post_inertia = page.evaluate("() => window.__r04.state()")
            report['scenarios']['wheel'] = {'down': wheel_frames, 'reverse': reverse_frames,
                                            'inertiaState': {'top': inertia_state.get('top'), 'overlayVisible': inertia_state.get('overlayVisible'), 'masks': len(inertia_state.get('masked') or []), 'settling': inertia_state.get('settling')},
                                            'settledAfterInertia': {'top': post_inertia.get('top'), 'overlayVisible': post_inertia.get('overlayVisible'), 'masks': len(post_inertia.get('masked') or []), 'settling': post_inertia.get('settling')}}
            # responsive widths and transitions
            resp = []
            widths = [320, 360, 390, 412, 639, 640, 641, 768, 1023, 1024, 1025, 1366, 1431, 1432, 1433, 1440, 1600]
            for wv in widths:
                hgt = 844 if wv <= 412 else (768 if wv <= 1024 else 900)
                page.set_viewport_size({'width': wv, 'height': hgt})
                page.wait_for_timeout(180)
                page.evaluate("() => { const sc=window.__r04.scene; if(sc._scrollResize) sc._scrollResize(); }")
                page.wait_for_timeout(120)
                t = 420
                page.evaluate("(t) => window.__r04.holdPhase(t)", t)
                page.wait_for_timeout(120)
                sr = page.evaluate("""() => { const sc=window.__r04.scene; const main=document.querySelector('main.scroll-area'); const out=document.querySelector('.nc-scroll-overlay');
                  const r=main.getBoundingClientRect(); const or=out.getBoundingClientRect();
                  return {innerW:innerWidth,innerH:innerHeight,overflowX:document.documentElement.scrollWidth>document.documentElement.clientWidth,
                    mainOverflowX:main.scrollWidth>main.clientWidth, scroller:[+r.left.toFixed(1),+r.top.toFixed(1),+r.width.toFixed(1),+r.height.toFixed(1)],
                    overlay:[+or.left.toFixed(1),+or.top.toFixed(1),+or.width.toFixed(1),+or.height.toFixed(1)],
                    overlayClip:out.style.clipPath, overlayVis:out.style.visibility, masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
                    effectRect:sc._scrollEffectRect?[Math.round(sc._scrollEffectRect.left),Math.round(sc._scrollEffectRect.top),Math.round(sc._scrollEffectRect.right),Math.round(sc._scrollEffectRect.bottom)]:null,
                    sourceSize:sc.vendor&&sc.vendor.scrollSource?[sc.vendor.scrollSource.width,sc.vendor.scrollSource.height]:null,
                    cacheShapes:Array.from(sc._scrollCache.values()).reduce((m,s)=>{const k=s.__ncContentShape||'legacy';m[k]=(m[k]||0)+1;return m;},{})}; }""")
                sr['width'] = wv; sr['height'] = hgt; resp.append(sr)
                if wv in (320, 390, 768, 1024, 1432, 1440):
                    page.screenshot(path=str(shots / f'{args.label}_resp_{wv}.jpg'), type='jpeg', quality=82)
            report['scenarios']['responsive'] = resp
            # one warm mobile capture after the width transition (fresh snapshots)
            page.evaluate("() => { const sc=window.__r04.scene; window.__r04.restoreSettle(); sc._scrollSettling=true; }")
            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_timeout(200)
            page.evaluate("() => { const sc=window.__r04.scene; sc._scrollSettling=true; if(sc._scrollResize) sc._scrollResize(); if(sc._scheduleScrollPrewarm) sc._scheduleScrollPrewarm(30); }")
            try:
                page.wait_for_function("""() => { const sc=window.__r04.scene; if(!sc||!sc._scrollCache) return false;
                  let n=0; sc._scrollCache.forEach(s=>{ if(s.__ncContentShape==='snapshot') n++; }); return n >= 4; }""", timeout=10000)
            except Exception:
                pass
            try:
                mtop = page.evaluate("""() => { const sc=window.__r04.scene; const main=document.querySelector('main.scroll-area');
                  const r=main.getBoundingClientRect(); const c=document.querySelectorAll('.card')[4].getBoundingClientRect();
                  const point=sc._scrollPoint?sc._scrollPoint():0.78; const band=sc._scrollBandHeight?sc._scrollBandHeight():120;
                  const bandCenter=r.top+r.height*point+band*0.5; const docCenter=c.top+main.scrollTop+c.height*0.5;
                  return Math.max(0, docCenter-bandCenter); }""")
                page.evaluate("(t) => window.__r04.holdPhase(t)", mtop)
                page.wait_for_timeout(280)
                mlayers = page.evaluate("() => window.__r04.captureLayers()")
                mstate = page.evaluate("() => window.__r04.state()")
                page.screenshot(path=str(shots / f'{args.label}_resp_390_warm.jpg'), type='jpeg', quality=82)
                msrc = None
                if mlayers.get('source'):
                    save_dataurl(layers / f'{args.label}_resp390_source.png', mlayers['source'])
                    msrc = png_metrics(read_png(layers / f'{args.label}_resp390_source.png'))
                report['scenarios']['responsiveWarm'] = {
                    'state': {'top': mstate['top'], 'overlayVisible': mstate['overlayVisible'],
                              'overlayClip': mstate['overlayClip'], 'overlayRect': mstate['overlayRect'],
                              'masks': len(mstate['masked']), 'cacheShapes': mstate['cacheShapes'],
                              'sourceSize': mlayers.get('sourceSize')},
                    'source': msrc,
                    'drawModes': [d['mode'] for d in (mlayers.get('draws') or [])],
                }
            except Exception as eMW:
                report['scenarios']['responsiveWarm'] = {'error': str(eMW)}
            page.set_viewport_size({'width': 1280, 'height': 800})
            # excluded fixed zones / reduced motion separate context
            rctx = browser.new_context(viewport={'width': 1280, 'height': 800}, device_scale_factor=1,
                                       reduced_motion='reduce')
            rctx.add_init_script(HOOK)
            rp = rctx.new_page()
            rp.goto(f'http://127.0.0.1:{port}/test_page.html', wait_until='load')
            rp.wait_for_function("() => window.NeuralScene && window.NeuralVendor && window.NeuralVendor.hasCanvasUI", timeout=20000)
            rinit = rp.evaluate("() => window.__r04.init()")
            rp.wait_for_timeout(400)
            rp.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=420; }")
            rp.wait_for_timeout(250)
            report['scenarios']['reducedMotion'] = rp.evaluate("""() => { const sc=window.__r04.scene; const out=document.querySelector('.nc-scroll-overlay');
              return {engine:!!(sc&&sc.vendor&&sc.vendor.scrollEngine),
                overlayPresent:!!out, overlayVisible:out?out.style.visibility:null,
                masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
                mode:sc&&sc._mode?sc._mode():null}; }""")
            report['scenarios']['reducedMotion']['init'] = rinit
            rctx.close()
            # cold/first-capture (no cached valid layer; live DOM remains)
            page.evaluate("(t) => { const m=document.querySelector('main.scroll-area'); m.scrollTop=t; }", fixed_top)
            page.wait_for_timeout(80)
            page.evaluate("""() => { const sc=window.__r04.scene; sc._invalidateScrollCache(); sc._scrollSettling=false; if(sc._showScrollOverlay) sc._showScrollOverlay(); sc._updateScrollSource(true); }""")
            page.wait_for_timeout(50)
            cold_state = page.evaluate("() => window.__r04.state()")
            page.evaluate("(t) => window.__r04.holdPhase(t)", fixed_top)
            page.wait_for_timeout(60)
            cold_layers = page.evaluate("() => window.__r04.captureLayers()")
            cold_src = None
            if cold_layers.get('source'):
                save_dataurl(layers / f'{args.label}_cold_source.png', cold_layers['source'])
                cold_src = read_png(layers / f'{args.label}_cold_source.png')
            cold_bytes = page.screenshot(type='jpeg', quality=82)
            (shots / f'{args.label}_cold.jpg').write_bytes(cold_bytes)
            report['scenarios']['cold'] = {'state': cold_state,
                'source': png_metrics(cold_src) if cold_src else None,
                'masks': len(cold_state.get('masked') or []),
                'liveTextFill': page.evaluate("() => getComputedStyle(document.querySelector('[data-card=\"4\"] .test-big')).webkitTextFillColor")}
            # verification that cold/cache work left the live DOM readable
            report['scenarios']['liveDomReadable'] = page.evaluate("""() => {
              const c=document.querySelector('[data-card="4"] .test-big');
              const title=document.querySelector('[data-card="4"] .test-title');
              return {masked: document.querySelectorAll('[data-nc-scroll-mask]').length,
                textFill: getComputedStyle(c).webkitTextFillColor,
                visibleText: !!document.querySelector('[data-card="4"] .test-title') &&
                  getComputedStyle(title).webkitTextFillColor !== 'rgba(0, 0, 0, 0)'}; }""")
            report['errors'] = errors
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            srv.kill()
    raw_path = EVIDENCE / 'raw' / ('probe_%s.json' % args.label)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({'label': args.label, 'raw': str(raw_path),
                      'errors': errors[:5],
                      'fixed': report.get('measures', {}).get('fixed'),
                      'settled': report.get('measures', {}).get('settled')}, ensure_ascii=False, indent=1))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--out-dir', default=str(EVIDENCE))
    ap.add_argument('--label', default='candidate')
    ap.add_argument('--port', type=int, default=9591)
    run_probe(ap.parse_args())

if __name__ == '__main__':
    main()
