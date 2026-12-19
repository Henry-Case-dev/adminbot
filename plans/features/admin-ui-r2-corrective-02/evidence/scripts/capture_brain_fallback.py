#!/usr/bin/env python3
"""B01 first-screen brain poster/delayed atlas/failure/retry evidence."""
import subprocess, time, sys, json, pathlib, urllib.request
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'; RAW = EV / 'raw'; LOGS = EV / 'logs'
PORT = 8942
BASE = f'http://127.0.0.1:{PORT}/web/'
srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open(LOGS / 'brain_fixture_server.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(1.1)
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
def fault(**kw):
  req = urllib.request.Request(f'http://127.0.0.1:{PORT}/__test/fault', data=json.dumps(kw).encode(),
                               headers={'Content-Type': 'application/json'}, method='POST')
  return urllib.request.urlopen(req, timeout=5).read().decode()
def brain_info(pg):
  return pg.evaluate("""() => {
    const b = document.querySelector('.nc-brain');
    const poster = document.querySelector('.nc-brain img.nc-brain__poster');
    const cv = document.querySelector('.nc-brain canvas[data-neural-brain]');
    const noise = document.querySelector('.nc-brain__noise');
    let canvasAlpha = null;
    if (cv) { const d = cv.getContext('2d').getImageData(0,0,cv.width,cv.height).data; let a=0; for (let i=3;i<d.length;i+=4) if (d[i]>8) a++; canvasAlpha = a; }
    const st = window.NeuralScene && NeuralScene.stats ? NeuralScene.stats() : null;
    return {ready: b && b.getAttribute('data-brain-ready'), error: b && b.getAttribute('data-brain-error'),
      poster: poster ? {complete: poster.complete, nw: poster.naturalWidth, vis: getComputedStyle(poster).visibility, op: getComputedStyle(poster).opacity} : null,
      canvasAlpha, noise: noise ? {w: noise.width, h: noise.height} : null,
      brainTiming: st && st.brainTiming, statusVisible: !!document.querySelector('.nc-brain__status') && getComputedStyle(document.querySelector('.nc-brain__status')).display !== 'none',
      brainRect: (() => { const r=b.getBoundingClientRect(); return {w:Math.round(r.width),h:Math.round(r.height)}; })()};
  }""")
report = {}
try:
  with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
    # 1) Delayed atlas: poster must be visible and drawn immediately; atlas handoff later
    fault(brain_atlas_delay_ms=4500, brain_atlas_http=0, brain_static_http=0)
    c = b.new_context(viewport={'width': 1440, 'height': 900})
    pg = c.new_page(); pg.goto(BASE, wait_until='domcontentloaded')
    pg.wait_for_timeout(900)
    early = brain_info(pg)
    pg.locator('.nc-home-brain-frame').screenshot(path=str(SHOTS / 'brain_delayed_atlas_early.jpg'), type='jpeg', quality=78)
    pg.wait_for_timeout(5000)
    late = brain_info(pg)
    pg.locator('.nc-home-brain-frame').screenshot(path=str(SHOTS / 'brain_delayed_atlas_late.jpg'), type='jpeg', quality=78)
    report['delayed_atlas'] = {'early': early, 'late': late}
    c.close()
    # 2) Poster failed, atlas ok -> static canvas from atlas, no error status
    fault(brain_atlas_delay_ms=0, brain_static_http=404, brain_atlas_http=0)
    c = b.new_context(viewport={'width': 1440, 'height': 900})
    pg = c.new_page(); pg.goto(BASE, wait_until='domcontentloaded'); pg.wait_for_timeout(3200)
    report['poster_failed_atlas_ok'] = brain_info(pg)
    c.close()
    # 3) Both failed -> honest error + retry; then clear and retry succeeds
    fault(brain_atlas_delay_ms=0, brain_static_http=404, brain_atlas_http=404)
    c = b.new_context(viewport={'width': 1440, 'height': 900})
    pg = c.new_page(); pg.goto(BASE, wait_until='domcontentloaded'); pg.wait_for_timeout(2200)
    err = brain_info(pg)
    pg.locator('.nc-home-brain-frame').screenshot(path=str(SHOTS / 'brain_error_state.jpg'), type='jpeg', quality=78)
    fault(brain_static_http=0, brain_atlas_http=0)
    try: pg.locator('[data-brain-retry]').click(timeout=2500)
    except Exception: pass
    pg.wait_for_timeout(2600)
    rec = brain_info(pg)
    pg.locator('.nc-home-brain-frame').screenshot(path=str(SHOTS / 'brain_retry_recovered.jpg'), type='jpeg', quality=78)
    report['both_failed_retry'] = {'error': err, 'recovered': rec}
    c.close()
    b.close()
finally:
  try: srv.terminate()
  except Exception: pass
(RAW / 'brain_fallback_capture.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
print('brain fallback capture done')
