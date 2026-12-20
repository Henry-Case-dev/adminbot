#!/usr/bin/env python3
"""R04-01 real app fixture smoke (Status route, real web/ files + R03 fixture).

Verifies the content-shape scroll pipeline on the actual Vue admin Status page
with the existing loopback R03 fixture (synthetic data, no production/Telegram).
"""
from __future__ import annotations
import argparse, base64, json, pathlib, subprocess, sys, time
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from probe_r04_01 import read_png, png_metrics
EVIDENCE = HERE.parent
REPO = HERE.parents[4]
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
HOOK = """(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    return orig.call(this, type, opts);
  };
})();"""

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=str(REPO))
    ap.add_argument('--port', type=int, default=9610)
    args = ap.parse_args()
    out = EVIDENCE
    (out / 'shots').mkdir(parents=True, exist_ok=True)
    (out / 'frames').mkdir(parents=True, exist_ok=True)
    (out / 'layers').mkdir(parents=True, exist_ok=True)
    fixture = pathlib.Path(args.root).resolve() / 'plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py'
    srv = subprocess.Popen([sys.executable, str(fixture), '--port', str(args.port), '--root', args.root],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(1.1)
    report = {'viewport': [1440, 900],
              'emulation': 'headless Chromium/SwiftShader; real web/ Status fixture; not live Telegram',
              'desktop': {}, 'mobile': {}, 'errors': []}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)
            for mode, vp, touch in [('desktop', {'width': 1440, 'height': 900}, False),
                                    ('mobile', {'width': 390, 'height': 844}, True)]:
                ctx = browser.new_context(viewport=vp, device_scale_factor=1, has_touch=touch)
                ctx.add_init_script(HOOK)
                page = ctx.new_page()
                errs = []
                page.on('pageerror', lambda e: errs.append(str(e)))
                page.on('console', lambda m: errs.append(m.text[:300]) if m.type == 'error' else None)
                page.goto(f'http://127.0.0.1:{args.port}/web/#/status', wait_until='domcontentloaded')
                page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
                page.wait_for_timeout(3000)
                try:
                    page.wait_for_function("""() => { const sc=window.NeuralScene && NeuralScene.current;
                      if(!sc||!sc._scrollCache) return false; let n=0;
                      sc._scrollCache.forEach(s=>{ if(s.__ncContentShape==='snapshot') n++; }); return n >= 3; }""", timeout=16000)
                except Exception:
                    pass
                page.wait_for_timeout(250)
                st0 = page.evaluate("""() => { const sc=window.NeuralScene.current; const main=document.querySelector('main.scroll-area');
                  const items=[]; sc._scrollCache && sc._scrollCache.forEach((s,el)=>{ const r=el.getBoundingClientRect();
                    items.push({cls:String(el.className||'').slice(0,48), shape:s.__ncContentShape, top:Math.round(r.top), bottom:Math.round(r.bottom), w:s.width, h:s.height}); });
                  return {scrollTop:Math.round(main.scrollTop), clientH:main.clientHeight, scrollH:main.scrollHeight,
                    cache:items, blocks:(sc._scrollBlocks||[]).length,
                    overlay:document.querySelector('.nc-scroll-overlay')?{vis:document.querySelector('.nc-scroll-overlay').style.visibility,
                      clip:document.querySelector('.nc-scroll-overlay').style.clipPath,
                      rect:(()=>{const r=document.querySelector('.nc-scroll-overlay').getBoundingClientRect(); return [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]})()}:null}; }""")
                # find a cached snapshot block whose vertical range can intersect the band
                # scroll a tiny amount to trigger a real scroll event and hold the real scroll path
                page.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=2; }")
                page.wait_for_timeout(120)
                # temporarily freeze the settle timer only for the fixed diagnostic capture (like test page)
                page.evaluate("""() => { const sc=window.NeuralScene.current; if(!window.__realPrevSettle) window.__realPrevSettle=sc._settleScrollNow;
                  if(sc._scrollSettleTimer){clearTimeout(sc._scrollSettleTimer);sc._scrollSettleTimer=0;}
                  if(sc._scrollHideTimer){clearTimeout(sc._scrollHideTimer);sc._scrollHideTimer=0;}
                  sc._scrollSettling=false; if(sc._showScrollOverlay) sc._showScrollOverlay(); }""")
                page.wait_for_timeout(220)
                st1 = page.evaluate("""() => { const sc=window.NeuralScene.current; const main=document.querySelector('main.scroll-area');
                  const out=document.querySelector('.nc-scroll-overlay');
                  return {scrollTop:+main.scrollTop.toFixed(2), overlayVisible:out&&out.style.visibility,
                    overlayClip:out&&out.style.clipPath, overlayRect:out?(function(){const r=out.getBoundingClientRect();return [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]})():null,
                    masked:Array.from(document.querySelectorAll('[data-nc-scroll-mask]')).map(e=>{const r=e.getBoundingClientRect();return {cls:String(e.className||'').slice(0,48),top:Math.round(r.top),bottom:Math.round(r.bottom)};}),
                    cacheShapes:Array.from(sc._scrollCache.values()).reduce((m,s)=>{const k=s.__ncContentShape||'legacy';m[k]=(m[k]||0)+1;return m;},{}),
                    maskedInputs:Array.from(document.querySelectorAll('[data-nc-scroll-mask] input,[data-nc-scroll-mask] textarea,[data-nc-scroll-mask] select')).map(e=>({tag:e.tagName,fill:getComputedStyle(e).webkitTextFillColor})).slice(0,4),
                    sourceSize: sc.vendor.scrollSource ? [sc.vendor.scrollSource.width, sc.vendor.scrollSource.height] : null}; }""")
                src = page.evaluate("() => { const s=NeuralScene.current.vendor.scrollSource; return s ? s.toDataURL('image/png') : null; }")
                src_metrics = None
                if src:
                    spath = out / 'layers' / f'real_{mode}_source.png'
                    spath.write_bytes(base64.b64decode(src.split(',', 1)[1]))
                    src_metrics = png_metrics(read_png(spath))
                page.screenshot(path=str(out / 'shots' / f'real_{mode}_status_active.jpg'), type='jpeg', quality=82)
                # real wheel movement on the same fixture
                page.evaluate("() => { const sc=window.NeuralScene.current; if(window.__realPrevSettle) sc._settleScrollNow=window.__realPrevSettle; }")
                page.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=0; }")
                page.wait_for_timeout(800)
                r = page.evaluate("() => { const r=document.querySelector('main.scroll-area').getBoundingClientRect(); return {x:r.left+r.width/2,y:r.top+r.height*0.55}; }")
                page.mouse.move(r['x'], r['y'])
                wheel = []
                for k in range(6):
                    if touch:
                        page.mouse.wheel(0, 80)
                    else:
                        page.mouse.wheel(0, 110)
                    page.wait_for_timeout(150)
                    ws = page.evaluate("""() => { const sc=window.NeuralScene.current; const out=document.querySelector('.nc-scroll-overlay');
                      return {top:Math.round(document.querySelector('main.scroll-area').scrollTop), overlayVisible:out?out.style.visibility:null,
                        masks:document.querySelectorAll('[data-nc-scroll-mask]').length}; }""")
                    wheel.append(ws)
                    if k in (1, 3, 5):
                        page.screenshot(path=str(out / 'frames' / f'real_{mode}_scroll_{k}.jpg'), type='jpeg', quality=82)
                page.wait_for_timeout(1300)
                settled = page.evaluate("""() => { const out=document.querySelector('.nc-scroll-overlay');
                  return {top:Math.round(document.querySelector('main.scroll-area').scrollTop), overlayVisible:out?out.style.visibility:null,
                    masks:document.querySelectorAll('[data-nc-scroll-mask]').length,
                    maskedInputs:Array.from(document.querySelectorAll('[data-nc-scroll-mask] input,[data-nc-scroll-mask] textarea,[data-nc-scroll-mask] select')).length}; }""")
                page.screenshot(path=str(out / 'shots' / f'real_{mode}_status_settled.jpg'), type='jpeg', quality=82)
                report[mode] = {'initial': st0, 'active': st1, 'source': src_metrics, 'wheel': wheel, 'settled': settled}
                report['errors'].extend([f'{mode}: {e}' for e in errs[:5]])
                ctx.close()
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            srv.kill()
    (out / 'raw' / 'probe_real_app.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({'desktop': {k: report['desktop'].get(k) for k in ('active', 'settled')},
                      'mobile': {k: report['mobile'].get(k) for k in ('active', 'settled')},
                      'errors': report['errors']}, ensure_ascii=False, indent=1))

if __name__ == '__main__':
    main()
