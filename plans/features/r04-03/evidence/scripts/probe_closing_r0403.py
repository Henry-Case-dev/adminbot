#!/usr/bin/env python3
"""R04-03 pick/close anchor probe: label-width reflow must not move closing effect.

Runs all required widths 320/360/390/412/768/1024/1366/1440 plus Android
WebView emulation (390, DPR 2.625, non-native DIV host). Captures closing rAF
samples, canvas pixel regions vs pre-selection panel/list rows, and frame PNG.
"""
from __future__ import annotations
import argparse, base64, json, pathlib, subprocess, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import probe_r0403 as P
from playwright.sync_api import sync_playwright

WIDTHS = [
    (320, 700, True), (360, 780, True), (390, 844, True), (412, 915, True),
    (768, 1024, False), (1024, 768, False), (1366, 768, False), (1440, 900, False),
]
ANDROID_UA = ('Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/156.0 Mobile Safari/537.36')

CLOSE_SAMPLER_JS = """() => {
  window.__closeSamples = [];
  window.__closePixels = null;
  window.__closeData = null;
  const panel0 = document.querySelector('#scope-panel');
  window.__closePanelRect = panel0 ? (() => { const r=panel0.getBoundingClientRect(); return [r.left,r.top,r.width,r.height]; })() : null;
  const t0 = performance.now();
  const sampleCanvas = (canvas) => {
    if (!canvas || !canvas.width || !canvas.height) return { any: 0, regionAny: 0 };
    try {
      const cv = document.createElement('canvas');
      cv.width = Math.min(canvas.width, 200); cv.height = Math.min(canvas.height, 200);
      const x = cv.getContext('2d'); x.drawImage(canvas, 0, 0, cv.width, cv.height);
      const d = x.getImageData(0, 0, cv.width, cv.height).data;
      let any = 0;
      for (let i = 3; i < d.length; i += 4) if (d[i] > 10) any++;
      let regionAny = 0;
      const pr = window.__closePanelRect;
      if (any > 0 && pr) {
        const cr = canvas.getBoundingClientRect();
        if (cr.width > 0 && cr.height > 0) {
          const x0 = Math.max(0, Math.floor((pr[0]-cr.left)/cr.width*cv.width));
          const y0 = Math.max(0, Math.floor((pr[1]-cr.top)/cr.height*cv.height));
          const x1 = Math.min(cv.width, Math.ceil((pr[0]+pr[2]-cr.left)/cr.width*cv.width));
          const y1 = Math.min(cv.height, Math.ceil((pr[1]+pr[3]-cr.top)/cr.height*cv.height));
          for (let y = Math.max(0,y0); y < y1; y++) for (let xx = Math.max(0,x0); xx < x1; xx++) {
            if (d[(y*cv.width+xx)*4+3] > 10) regionAny++;
          }
        }
      }
      return { any, regionAny };
    } catch (e) { return { any: 0, regionAny: 0 }; }
  };
  let frames = 0;
  function step() {
    const effect = document.querySelector('.nc-scope-select-effect');
    const panel = document.querySelector('#scope-panel');
    const canvas = effect && effect.querySelector('.cui-ps-canvas');
    const trig = document.querySelector('.scope-trigger');
    const wrap = document.querySelector('.scope-wrap');
    const pix = !panel ? sampleCanvas(canvas) : { any: 0, regionAny: 0 };
    const er = effect ? effect.getBoundingClientRect() : null;
    const tr = trig ? trig.getBoundingClientRect() : null;
    const wr = wrap ? wrap.getBoundingClientRect() : null;
    const decRows = effect ? [...effect.querySelectorAll('.cui-ps-option')].map((o) => {
      const r = o.getBoundingClientRect(); const t = o.querySelector('.cui-ps-text');
      const q = t ? t.getBoundingClientRect() : r;
      return [r.left,r.top,r.width,r.height,q.left,q.top,q.width,q.height];
    }) : null;
    if (!panel && pix.any > 0 && !window.__closePixels) window.__closePixels = pix;
    if (!panel && pix.any > 0 && !window.__closeData) {
      try { window.__closeData = canvas.toDataURL('image/png'); } catch (e) {}
    }
    window.__closeSamples.push({
      dt: Math.round(performance.now() - t0),
      panel: !!panel,
      effect: er ? [er.left, er.top, er.width, er.height] : null,
      trigger: tr ? [tr.left, tr.top, tr.width, tr.height] : null,
      wrap: wr ? [wr.left, wr.top, wr.width, wr.height] : null,
      any: pix.any, regionAny: pix.regionAny,
      decRows
    });
    frames++;
    if (frames < 55 && performance.now() - t0 < 1500) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}"""


def run_one(browser, base, tag, ev, width, height, mobile, android=False, index=0):
    ctx_args = dict(viewport={'width': width, 'height': height}, device_scale_factor=1,
                    has_touch=mobile, is_mobile=mobile)
    if android:
        ctx_args.update(device_scale_factor=2.625, user_agent=ANDROID_UA)
    ctx = browser.new_context(**ctx_args)
    page = ctx.new_page(); page.add_init_script(P.HOOK)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    key = 'android' if android else str(width)
    out = {'width': width, 'height': height, 'mobile': mobile, 'android': android}
    try:
        P.boot(page, base)
        P.open_scope(page)
        page.wait_for_selector('#scope-panel', timeout=4000)
        P.wait_effect_visible(page, timeout=1800)
        page.wait_for_timeout(900)
        before = P.stats(page)
        out['before'] = before
        out['host_tag'] = page.evaluate("() => document.querySelector('.nc-scope-select-effect .cui-ps-host')?.tagName")
        out['effect_parent'] = page.evaluate("() => document.querySelector('.nc-scope-select-effect')?.parentElement?.tagName")
        page.evaluate(CLOSE_SAMPLER_JS)
        opt = page.locator('#scope-panel .scope-option').filter(has_text='Мастерская')
        if opt.count() == 0:
            opt = page.locator('#scope-panel .scope-option').nth(1)
        opt.first.click()
        got_frame = False
        try:
            page.wait_for_function("() => !!window.__closeData", timeout=2400)
            got_frame = True
        except Exception:
            pass
        P.shot(page, ev / 'shots' / f'closing_{tag}_{key}.jpg')
        page.wait_for_timeout(1500)
        data = page.evaluate("""() => ({
          samples: window.__closeSamples || [],
          pixels: window.__closePixels,
          firstData: window.__closeData,
          afterRoots: document.querySelectorAll('.nc-scope-select-effect').length,
          afterPanel: !!document.querySelector('#scope-panel'),
          triggerName: document.querySelector('.scope-name')?.textContent.trim() || null,
          activeKey: document.querySelector('.scope-wrap')?.getAttribute('data-scope-active-key'),
        })""")
        data_url = data.pop('firstData', None)
        if data_url and data_url.startswith('data:image/png;base64,'):
            fp = ev / 'frames' / f'closing_{tag}_{key}_canvas.png'
            fp.write_bytes(base64.b64decode(data_url.split(',', 1)[1]))
            data['canvas_frame'] = f'frames/closing_{tag}_{key}_canvas.png'
        data['got_frame'] = got_frame
        samples = data.get('samples') or []
        before_panel = (before.get('panel') or {}).get('rect')
        before_rows = []
        for r in (before.get('rows') or {}).get('rows', []):
            rr = r.get('realRect') or [0,0,0,0]
            tr = None
            # recompute title rects are in panel options; use realRect for row match
            before_rows.append(rr)
        # samples after pick (panel false or sample after first panel-false)
        closing = []
        seen_close = False
        for s in samples:
            if not s.get('panel'):
                seen_close = True
            if seen_close:
                closing.append(s)
        vis = [s for s in closing if (s.get('any') or 0) > 0]
        max_geom = 0.0
        geom_detail = None
        for s in closing:
            er = s.get('effect')
            if not er or not before_panel:
                continue
            diff = max(abs(er[i] - before_panel[i]) for i in range(4))
            if diff > max_geom:
                max_geom = diff
                geom_detail = {'dt': s.get('dt'), 'effect': er, 'diff': diff}
        first_close = closing[0] if closing else None
        first_vis = vis[0] if vis else None
        row_max = None
        row_detail = None
        if first_vis and first_vis.get('decRows') and before_rows:
            dec = first_vis['decRows']
            vals = []
            for i, r in enumerate(before_rows):
                if i >= len(dec):
                    vals.append(999)
                    continue
                d = dec[i]
                vals += [abs(d[0] - r[0]), abs(d[1] - r[1]), abs(d[2] - r[2]), abs(d[3] - r[3])]
            row_max = max(vals) if vals else None
            row_detail = {'before_rows': before_rows[:3], 'dec_rows': dec[:3]}
        trig_before = before.get('trigger')
        trig_after = (first_close or {}).get('trigger') if first_close else None
        trig_shift = None
        if trig_before and trig_after:
            trig_shift = {
                'dx': round(trig_after[0] - trig_before[0], 2),
                'dw': round(trig_after[2] - trig_before[2], 2),
                'before': trig_before, 'after': trig_after
            }
        data['closing_samples_count'] = len(closing)
        data['closing_visible_frames'] = len(vis)
        data['closing_first_visible_dt'] = first_vis.get('dt') if first_vis else None
        data['closing_first_snapshot'] = first_vis
        data['closing_pixels'] = data.get('pixels')
        data['closing_max_region_any'] = max([(s.get('regionAny') or 0) for s in closing] or [0])
        data['closing_max_any'] = max([(s.get('any') or 0) for s in closing] or [0])
        data['closing_geometry_max_abs'] = round(max_geom, 2)
        data['closing_geometry_detail'] = geom_detail
        data['closing_row_max_abs'] = round(row_max, 2) if row_max is not None else None
        data['closing_row_detail'] = row_detail
        data['trigger_reflow'] = trig_shift
        data['before_panel'] = before_panel
        data['closing_samples'] = closing[:40]
        data.pop('samples', None)
        data['before'] = {k: before.get(k) for k in ('panel', 'effect', 'trigger', 'rows', 'oneInteractiveList')}
        out.update(data)
    except Exception as e:
        out['error'] = str(e)
    out['page_errors'] = errors
    ctx.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=str(P.REPO))
    ap.add_argument('--tag', required=True)
    ap.add_argument('--port', type=int, default=9520)
    ap.add_argument('--out', default=str(P.REPO / 'plans/features/r04-03/evidence'))
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    ev = pathlib.Path(args.out).resolve()
    (ev / 'raw').mkdir(parents=True, exist_ok=True)
    (ev / 'shots').mkdir(parents=True, exist_ok=True)
    (ev / 'frames').mkdir(parents=True, exist_ok=True)
    base = f'http://127.0.0.1:{args.port}/web/'
    proc = subprocess.Popen([sys.executable, str(P.DEFAULT_FIXTURE), '--port', str(args.port),
                             '--root', str(root)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    P.wait_server(base)
    report = {'tag': args.tag, 'root': str(root), 'widths': {}, 'android': None}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--no-sandbox', '--use-gl=angle',
                                               '--use-angle=swiftshader',
                                               '--enable-unsafe-swiftshader',
                                               '--disable-dev-shm-usage'])
            report['browser_version'] = browser.version
            for w, h, mobile in WIDTHS:
                print(f'[closing {args.tag}] {w}x{h} mobile={mobile}', flush=True)
                P.post(base[:base.rfind('/web')], '/__test/reset', {})
                report['widths'][str(w)] = run_one(browser, base, args.tag, ev, w, h, mobile)
            print(f'[closing {args.tag}] android 390', flush=True)
            P.post(base[:base.rfind('/web')], '/__test/reset', {})
            report['android'] = run_one(browser, base, args.tag, ev, 390, 844, True, android=True)
            browser.close()
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except Exception: proc.kill()
    out = ev / 'raw' / f'closing_{args.tag}.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print('wrote', out)

if __name__ == '__main__':
    main()
