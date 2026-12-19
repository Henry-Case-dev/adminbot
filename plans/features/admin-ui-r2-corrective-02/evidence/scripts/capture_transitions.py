#!/usr/bin/env python3
"""Normal-speed transition/scroll trace (no screenshot blocking during timing)."""
import subprocess, time, sys, json, pathlib, base64
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'; RAW = EV / 'raw'; LOGS = EV / 'logs'
PORT = 8936
BASE = f'http://127.0.0.1:{PORT}/web/'
srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open(LOGS / 'transitions_fixture_server.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(1.1)
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
report = {}
try:
  with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
    ctx = b.new_context(viewport={'width': 1440, 'height': 900})
    pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(BASE, wait_until='domcontentloaded'); pg.wait_for_timeout(3000)
    cdp = ctx.new_cdp_session(pg)
    def cdp_shot(name):
      try:
        data = cdp.send('Page.captureScreenshot', {'format': 'jpeg', 'quality': 78})
        (SHOTS / name).write_bytes(base64.b64decode(data['data']))
      except Exception as e:
        pass
    # instrument overlay lifecycle in-page
    pg.evaluate("""() => {
      window.__decEvents = [];
      const t0 = performance.now();
      const obs = new MutationObserver((ms) => {
        for (const m of ms) {
          for (const n of m.addedNodes) {
            if (n.nodeType === 1 && n.classList && n.classList.contains('nc-decrypt-overlay')) {
              const r = n.getBoundingClientRect();
              window.__decEvents.push({type:'add', t: Math.round(performance.now()-t0), w: Math.round(r.width), h: Math.round(r.height)});
            }
          }
          for (const n of m.removedNodes) {
            if (n.nodeType === 1 && n.classList && n.classList.contains('nc-decrypt-overlay')) {
              window.__decEvents.push({type:'remove', t: Math.round(performance.now()-t0)});
            }
          }
        }
      });
      obs.observe(document.querySelector('.app-shell'), {childList:true, subtree:true});
    }""")
    routes = ['#/modules', '#/ai', '#/memory', '#/access', '#/permsoc']
    route_data = []
    for r in routes:
      epoch = pg.evaluate("() => performance.now()")
      pg.evaluate("(h) => { location.hash = h; }", r)
      pg.wait_for_timeout(120)
      cdp_shot(f'decrypt_cdp_{r.strip("#/").replace("/","_")}_120ms.jpg')
      pg.wait_for_timeout(680)
      evs = pg.evaluate("(t0) => window.__decEvents.filter(e => e.t >= t0 - performance.now()).map(e => ({...e, t: Math.round(e.t)}))", epoch)
      # better: slice by last events count since route change
      route_data.append({'route': r, 'events': pg.evaluate("""() => {
        const ev = window.__decEvents || [];
        // find last add/remove pair(s) since previous route by timestamp
        return ev.slice(-8);
      }"""), 'overlays_end': pg.evaluate("() => document.querySelectorAll('.nc-decrypt-overlay').length"),
        'target': pg.evaluate("() => { const sc=NeuralScene.current; const t=sc && sc._lastRevealTarget; if(!t) return null; const r=t.getBoundingClientRect(); return {cls:String(t.className||'').slice(0,40), w:Math.round(r.width), h:Math.round(r.height)}; }")})
      pg.wait_for_timeout(250)
    report['decrypt_routes'] = route_data

    # scroll trace with fixed document rows crossing the visible frontier band
    pg.evaluate("() => { location.hash = '#/'; }"); pg.wait_for_timeout(1200)
    trace = pg.evaluate("""() => new Promise(resolve => {
      const m = document.querySelector('main.scroll-area');
      m.scrollTop = 0;
      const sc = NeuralScene.current;
      const samples = [];
      const fixedRows = [800, 900, 1000, 1100, 1200, 1300, 1400];
      const t0 = performance.now();
      let top = 0;
      const step = () => {
        const el = performance.now() - t0;
        if (el < 3200) {
          const phase = el < 1700 ? 1 : -1;
          top = Math.max(0, Math.min(1100, top + phase * 36));
          m.scrollTop = top;
          if (samples.length < 1200) {
            const out = sc.vendor.scrollOutput;
            const src = sc.vendor.scrollSource;
            let alpha = 0, total = 0;
            if (src && (samples.length % 8 === 0)) {
              const d = src.getContext('2d').getImageData(0,0,src.width,src.height).data;
              total = src.width * src.height;
              for (let i=3;i<d.length;i+=4) if (d[i] > 0) alpha++;
            }
            const rows = {};
            for (const y of fixedRows) rows[y] = Math.round(sc._scrollRowTarget(y) * 100) / 100;
            const fractional = Object.values(rows).filter(v => v > 0.01 && v < 0.99);
            samples.push({t: Math.round(el), top: Math.round(m.scrollTop), dir: phase,
              vis: out ? out.style.visibility : null,
              settling: sc._scrollSettling,
              targetTop: Math.round(sc._scrollRowTarget(m.scrollTop + 100) * 100) / 100,
              targetMid: rows[1000] != null ? rows[1000] : null,
              targetMidFractional: rows[900] != null ? rows[900] : null,
              targetBottom: rows[1300] != null ? rows[1300] : null,
              rowTargets: rows,
              fractionalRows: fractional.length,
              coreAlpha: total ? alpha / total : null,
              srcAlpha: total ? alpha : null, srcTotal: total || null});
          }
          requestAnimationFrame(step);
        } else {
          setTimeout(() => {
            const out = sc.vendor.scrollOutput;
            resolve({samples: samples, fixedRows: fixedRows,
              fractionalSamples: samples.filter(s => s.fractionalRows > 0).length,
              end: {top: m.scrollTop, vis: out ? out.style.visibility : null, settling: sc._scrollSettling}});
          }, 700);
        }
      };
      requestAnimationFrame(step);
    })""")
    report['scroll_trace'] = trace
    # reverse/Home jump: set scrollTop big jump; ensure new state clean at settle
    pg.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop = m.scrollHeight; }")
    pg.wait_for_timeout(700)
    report['scroll_jump_end'] = pg.evaluate("""() => { const m=document.querySelector('main.scroll-area'); const sc=NeuralScene.current; const out=sc.vendor.scrollOutput; return {top:m.scrollTop, max:m.scrollHeight-m.clientHeight, vis:out&&out.style.visibility, settling:sc._scrollSettling}; }""")
    # 50 rapid transitions cleanup recheck
    for i in range(50):
      pg.evaluate("(h) => { location.hash = h; }", ['#/modules','#/ai','#/memory','#/access'][i%4])
      pg.wait_for_timeout(15)
    pg.wait_for_timeout(1200)
    report['rapid50'] = pg.evaluate("""() => ({overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
      scrollOverlays: document.querySelectorAll('.nc-scroll-overlay').length,
      items: NeuralScene.current.vendor.revealItems.length,
      pending: (NeuralScene.current.vendor.revealPending||[]).length,
      ascii: NeuralASCII.coordinator.entries().length})""")
    report['errors'] = errs
    b.close()
finally:
  try: srv.terminate()
  except Exception: pass
(RAW / 'transitions_capture.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
print('transitions capture done')
