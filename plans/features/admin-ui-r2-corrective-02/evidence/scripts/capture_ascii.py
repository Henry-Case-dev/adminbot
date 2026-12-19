#!/usr/bin/env python3
"""ASCII-01..12 evidence capture: real heartbeat telemetry/series + boot ghost."""
import subprocess, time, sys, json, os, pathlib, urllib.request, shutil, base64
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'; RAW = EV / 'raw'; VIDEO = EV / 'video'; LOGS = EV / 'logs'
for d in (SHOTS, RAW, VIDEO, LOGS): d.mkdir(parents=True, exist_ok=True)
PORT = 8922
BASE = f'http://127.0.0.1:{PORT}/web/'
API = f'http://127.0.0.1:{PORT}'
srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open(LOGS / 'ascii_fixture_server.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(1.2)
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']

def fault(**kw):
    req = urllib.request.Request(API + '/__test/fault', data=json.dumps(kw).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        return urllib.request.urlopen(req, timeout=5).read().decode()
    except Exception as e:
        return str(e)

report = {}
try:
  with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)

    # ── Heartbeat normal-speed video + real data/state changes ──────────
    vd = pathlib.Path('/tmp/opencode/ev_video_hb'); shutil.rmtree(vd, ignore_errors=True)
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, record_video_dir=str(vd),
                              record_video_size={'width': 1440, 'height': 900})
    page = ctx.new_page()
    errs = []; page.on('pageerror', lambda e: errs.append(str(e)))
    page.goto(BASE, wait_until='domcontentloaded')
    page.wait_for_timeout(2600)
    page.evaluate("() => document.querySelector('[data-status-seg=\"heartbeat\"]').scrollIntoView({block:'center'})")
    page.wait_for_timeout(600)
    hb_start = page.evaluate("""() => {
      const hb = document.querySelector('.hb-ascii');
      const wrap = document.querySelector('.hb-wrap--ascii');
      return {text: hb ? hb.textContent : '', len: hb ? hb.textContent.length : 0,
              wrapClass: wrap && wrap.className,
              aria: wrap && wrap.getAttribute('aria-label'),
              badge: document.querySelector('[data-health-inline="heartbeat"]') && document.querySelector('[data-health-inline="heartbeat"]').innerText.trim(),
              series: null};
    }""")
    page.screenshot(path=str(SHOTS / 'heartbeat_1440_initial.png'))
    # background animation over >=10s with real fixture telemetry updates
    samples = []
    t0 = time.time()
    schedule = [(2.0, {'server_cpu_percent': 67.5, 'server_mem_percent': 72, 'server_disk_percent': 55}),
                (5.0, {'server_cpu_percent': 41.2, 'server_mem_percent': 64, 'server_disk_percent': 53}),
                (8.0, {'status_problem': True}),
                (11.0, {'status_problem': False, 'server_cpu_percent': 28.8})]
    si = 0
    while time.time() - t0 < 13.5:
      elapsed = time.time() - t0
      if si < len(schedule) and elapsed >= schedule[si][0]:
        fault(**schedule[si][1]); si += 1
        # click the real summary refresh button to fetch real API state
        try:
          page.locator('.nc-home-summary button', has_text='Обновить').click(timeout=1500)
        except Exception:
          pass
        page.wait_for_timeout(700)
      if elapsed > 0.5 and (not samples or elapsed - samples[-1]['t'] > 1.0):
        info = page.evaluate("""() => {
          const hb = document.querySelector('.hb-ascii');
          const wrap = document.querySelector('.hb-wrap--ascii');
          const sc = window.NeuralScene && NeuralScene.current;
          return {text: hb ? hb.textContent : '', wrapClass: wrap && wrap.className,
                  badge: document.querySelector('[data-health-inline="heartbeat"]') && document.querySelector('[data-health-inline="heartbeat"]').innerText.trim(),
                  tooltip: (() => { const t=document.querySelector('#hb-tip'); return t ? t.innerText.trim() : null; })(),
                  entries: window.NeuralASCII && NeuralASCII.coordinator ? NeuralASCII.coordinator.entries() : []};
        }""")
        info['t'] = round(elapsed, 2)
        info['textHash'] = hash(info['text'])
        samples.append(info)
        if elapsed >= 1.0 and len([s for s in samples if s['t'] >= 1]) == 1:
          page.screenshot(path=str(SHOTS / 'heartbeat_1440_early.png'))
        if elapsed >= 3.0 and si >= 2 and not any(s.get('shot') for s in samples):
          page.screenshot(path=str(SHOTS / 'heartbeat_1440_active.png'))
          samples[-1]['shot'] = True
        if si >= 3 and any('hb-critical' in s.get('wrapClass','') for s in samples) and not report.get('hb_critical_shot'):
          page.screenshot(path=str(SHOTS / 'heartbeat_1440_critical.png'))
          report['hb_critical_shot'] = True
      page.wait_for_timeout(350)
    page.wait_for_timeout(1200)
    page.screenshot(path=str(SHOTS / 'heartbeat_1440_recovered.png'))
    # Check distinct real series via Vue not exposed: infer from distinct rendered texts/badge/state
    # plus inspect network /api/status count (should not be 25fps per instance)
    reqs = page.evaluate("""() => performance.getEntriesByType('resource')
      .filter(e => e.name.indexOf('/api/status') >= 0).map(e => e.name)""")
    report['heartbeat'] = {
      'initial': hb_start,
      'samples': [{'t': s['t'], 'wrapClass': s.get('wrapClass'),
                   'badge': s.get('badge'), 'len': len(s.get('text','')),
                   'distinctFrameHashes': None, 'entries': s.get('entries')} for s in samples],
      'distinct_frame_texts': len(set(s.get('text','') for s in samples)),
      'text_has_cpu_unit': any('CPU' in s.get('text','') and '%' in s.get('text','') for s in samples),
      'state_classes_seen': sorted(set(s.get('wrapClass') for s in samples if s.get('wrapClass'))),
      'api_status_requests': len(reqs),
      'errors': errs
    }
    page.close(); ctx.close()
    vids = list(vd.glob('*.webm'))
    if vids: shutil.copy2(vids[0], VIDEO / 'heartbeat_candidate_normal_speed_1440.webm')

    # ── Heartbeat stale/no-data + recovery ──────────────────────────────
    fault(status_problem=False, status_stale=True, server_cpu_percent=31.5)
    c = browser.new_context(viewport={'width': 1440, 'height': 900})
    pg = c.new_page()
    pg.goto(BASE, wait_until='domcontentloaded'); pg.wait_for_timeout(2500)
    pg.evaluate("() => document.querySelector('[data-status-seg=\"heartbeat\"]').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(500)
    stale = pg.evaluate("""() => {
      const hb=document.querySelector('.hb-ascii'); const wrap=document.querySelector('.hb-wrap--ascii');
      return {wrapClass:wrap&&wrap.className, text:hb?hb.textContent:'',
        hasDash:hb?hb.textContent.indexOf('—')>=0:false,
        badge:document.querySelector('[data-health-inline=\"heartbeat\"]')&&document.querySelector('[data-health-inline=\"heartbeat\"]').innerText.trim(),
        aria:wrap&&wrap.getAttribute('aria-label')};
    }""")
    pg.screenshot(path=str(SHOTS / 'heartbeat_1440_stale.png'))
    # recover via real summary refresh
    fault(status_stale=False, status_problem=False, server_cpu_percent=35.0)
    try: pg.locator('.nc-home-summary button', has_text='Обновить').click(timeout=1500)
    except Exception: pass
    pg.wait_for_timeout(1300)
    recovered = pg.evaluate("""() => {
      const hb=document.querySelector('.hb-ascii'); const wrap=document.querySelector('.hb-wrap--ascii');
      return {wrapClass:wrap&&wrap.className, text:hb?hb.textContent:'', hasDash:hb?hb.textContent.indexOf('—')>=0:false,
        badge:document.querySelector('[data-health-inline=\"heartbeat\"]')&&document.querySelector('[data-health-inline=\"heartbeat\"]').innerText.trim()};
    }""")
    pg.screenshot(path=str(SHOTS / 'heartbeat_1440_stale_recovered.png'))
    report['heartbeat_stale'] = {'stale': stale, 'recovered': recovered}
    c.close()

    # ── Reduced motion heartbeat static + boot ghost static ─────────────
    fault(status_stale=False, status_problem=False, server_cpu_percent=23.4)
    c = browser.new_context(viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
    pg = c.new_page()
    pg.goto(BASE, wait_until='domcontentloaded'); pg.wait_for_timeout(2600)
    pg.evaluate("() => document.querySelector('[data-status-seg=\"heartbeat\"]').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(400)
    hb1 = pg.locator('.hb-ascii').inner_text(); pg.wait_for_timeout(350); hb2 = pg.locator('.hb-ascii').inner_text()
    report['heartbeat_reduced'] = {'same': hb1 == hb2, 'len': len(hb1),
      'entries': pg.evaluate("() => NeuralASCII.coordinator.entries()")}
    pg.screenshot(path=str(SHOTS / 'heartbeat_1440_reduced.png'))
    c.close()

    # ── Hidden / remount cleanup (20 status/modules switches) ───────────
    c = browser.new_context(viewport={'width': 1440, 'height': 900})
    pg = c.new_page()
    pg.goto(BASE, wait_until='domcontentloaded'); pg.wait_for_timeout(2300)
    before = pg.evaluate("() => ({entries: NeuralASCII.coordinator.entries().length, running: NeuralASCII.coordinator.running()})")
    for i in range(20):
      pg.evaluate("(h) => { location.hash = h; }", '#/modules' if i % 2 == 0 else '#/')
      pg.wait_for_timeout(60)
    pg.wait_for_timeout(600)
    after = pg.evaluate("() => ({entries: NeuralASCII.coordinator.entries().length, running: NeuralASCII.coordinator.running(), active: NeuralASCII.coordinator.entries().filter(e=>e.visible).length})")
    # simulate hidden/visibility pause via property override (real handler path)
    hidden = pg.evaluate("""() => {
      const orig = Object.getOwnPropertyDescriptor(Document.prototype, 'hidden');
      try {
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
        document.dispatchEvent(new Event('visibilitychange'));
      } catch (e) {}
      const runningHidden = NeuralASCII.coordinator.running();
      try {
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
        document.dispatchEvent(new Event('visibilitychange'));
      } catch (e) {}
      return {runningHidden, runningAfter: NeuralASCII.coordinator.running()};
    }""")
    report['heartbeat_lifecycle'] = {'before': before, 'after_20_switches': after, 'hidden': hidden}
    c.close()

    # ── Boot ghost: cold slow network + frames + visibility-only-ghost ──
    def boot_probe(vp=(1440, 900), latency=0, reduced=False, tag='1440', abort_app=False, video=False):
      vdir = pathlib.Path('/tmp/opencode/ev_video_boot_' + tag)
      if video: shutil.rmtree(vdir, ignore_errors=True)
      c = browser.new_context(viewport={'width': vp[0], 'height': vp[1]},
                              reduced_motion='reduce' if reduced else 'no-preference',
                              **({'record_video_dir': str(vdir), 'record_video_size': {'width': vp[0], 'height': vp[1]}} if video else {}))
      if latency:
        cdp = c.new_cdp_session  # noqa
      pg = c.new_page()
      if latency:
        client = c.new_cdp_session(pg)
        client.send('Network.enable')
        client.send('Network.emulateNetworkConditions', {
            'offline': False, 'latency': latency, 'downloadThroughput': 3000000, 'uploadThroughput': 1000000})
      pg.add_init_script("""(function () { window.__bootMarks = {}; document.addEventListener('DOMContentLoaded', function () {
        window.__bootMarks.dcl = performance.now();
        var obs = new MutationObserver(function () {
          if (document.body && document.body.classList.contains('app-ready') && !window.__bootMarks.ready) {
            window.__bootMarks.ready = performance.now();
          }
        });
        if (document.body) obs.observe(document.body, { attributes: true, attributeFilter: ['class'] });
      }); })();""")
      if abort_app:
        flag = {'aborted': False}
        def handler(route):
          if not flag['aborted']:
            flag['aborted'] = True
            route.abort()
          else:
            route.continue_()
        pg.route('**/web/app.js*', handler)
      pg.goto(BASE, wait_until='commit', timeout=60000)
      try:
        pg.wait_for_selector('[data-boot-ghost]', state='attached', timeout=12000)
      except Exception:
        pass
      frames = []
      # sample early splash while still loading (if any)
      for i in range(8):
        try:
          info = pg.evaluate("""() => {
            const sp = document.querySelector('[data-boot-loading]');
            const g = document.querySelector('[data-boot-ghost]');
            if (!sp || getComputedStyle(sp).display === 'none') return {visible:false};
            const r = g ? g.getBoundingClientRect() : null;
            const sr = document.querySelector('.boot-splash__sr');
            const fb = document.querySelector('[data-boot-fallback]');
            return {visible:true, ghost: g ? g.textContent : '', ghostRect: r ? {w:Math.round(r.width),h:Math.round(r.height),l:Math.round(r.left),t:Math.round(r.top)} : null,
              srRect: sr ? {w:Math.round(sr.getBoundingClientRect().width),h:Math.round(sr.getBoundingClientRect().height)} : null,
              srClip: sr ? getComputedStyle(sr).clip : null,
              fallbackHidden: fb ? fb.hidden : null,
              fallbackVisible: fb ? (getComputedStyle(fb).display !== 'none' && !fb.hidden) : null,
              bodyReady: !!(document.body && document.body.classList.contains('app-ready')),
              overflow: document.documentElement.scrollWidth > innerWidth + 1,
              ghostRunning: window.BootGhost && BootGhost.isRunning ? BootGhost.isRunning() : null};
          }""")
        except Exception as e:
          info = {'visible': False, 'error': str(e)}
        frames.append({'i': i, **info})
        if i == 0 and info.get('visible'):
          pg.screenshot(path=str(SHOTS / f'boot_ghost_{tag}_a.png'))
        if i == 2 and info.get('visible'):
          pg.screenshot(path=str(SHOTS / f'boot_ghost_{tag}_b.png'))
        pg.wait_for_timeout(220 if latency else 90)
        if info.get('bodyReady') and i >= 1:
          break
      hidden = None
      if tag == 'slow1440':
        hidden = pg.evaluate("""() => {
          const out = {};
          try {
            Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
            Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
            document.dispatchEvent(new Event('visibilitychange'));
          } catch (e) { out.err = String(e); }
          out.runningHidden = window.BootGhost && BootGhost.isRunning ? BootGhost.isRunning() : null;
          try {
            Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
            Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
            document.dispatchEvent(new Event('visibilitychange'));
          } catch (e) {}
          out.runningResumed = window.BootGhost && BootGhost.isRunning ? BootGhost.isRunning() : null;
          return out;
        }""")
      # wait for ready or error fallback
      try:
        pg.wait_for_function("() => (document.body && document.body.classList.contains('app-ready')) || (document.querySelector('[data-boot-fallback]') && !document.querySelector('[data-boot-fallback]').hidden)", timeout=12000)
      except Exception:
        pass
      end = pg.evaluate("""() => ({
        marks: window.__bootMarks,
        ready: !!(document.body && document.body.classList.contains('app-ready')),
        splashDisplay: document.querySelector('[data-boot-loading]') ? getComputedStyle(document.querySelector('[data-boot-loading]')).display : null,
        fallback: (() => { const f=document.querySelector('[data-boot-fallback]'); return f ? {hidden:f.hidden, text:f.innerText.trim()} : null; })(),
        ghostRunning: window.BootGhost && BootGhost.isRunning ? BootGhost.isRunning() : null,
        ghostStopped: window.BootGhost && BootGhost.isStopped ? BootGhost.isStopped() : null,
        retry: (() => { const b=document.querySelector('.boot-splash__retry'); return b ? {text:b.innerText.trim(), visible: !!(b.getBoundingClientRect().width>0)} : null; })(),
        hbExists: !!document.querySelector('.hb-ascii')
      })""")
      if abort_app and end.get('fallback'):
        pg.screenshot(path=str(SHOTS / f'boot_error_{tag}.png'))
        # late success: click retry after route abort is used up
        try:
          pg.locator('.boot-splash__retry').click(timeout=2000)
          pg.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=15000)
          pg.wait_for_timeout(400)
        except Exception as e:
          end['retry_error'] = str(e)
        end['after_retry'] = pg.evaluate("""() => ({
          ready: !!(document.body && document.body.classList.contains('app-ready')),
          splashDisplay: document.querySelector('[data-boot-loading]') ? getComputedStyle(document.querySelector('[data-boot-loading]')).display : null,
          ghostRunning: window.BootGhost && BootGhost.isRunning ? BootGhost.isRunning() : null,
          ghostStopped: window.BootGhost && BootGhost.isStopped ? BootGhost.isStopped() : null
        })""")
      if tag in ('slow1440', 'fast1440', '390', 'err1440'):
        pg.screenshot(path=str(SHOTS / f'boot_after_{tag}{"_error" if abort_app else ""}.png'))
      pg.close(); c.close()
      if video:
        vids = list(vdir.glob('*.webm'))
        if vids:
          shutil.copy2(vids[0], VIDEO / f'boot_ghost_{tag}.webm')
      return {'frames': frames, 'end': end, 'hidden': hidden}

    report['boot_slow_1440'] = boot_probe((1440, 900), latency=650, tag='slow1440', video=True)
    report['boot_fast_1440'] = boot_probe((1440, 900), latency=0, tag='fast1440', video=True)
    report['boot_reduced_1440'] = boot_probe((1440, 900), latency=650, reduced=True, tag='reduced1440')
    report['boot_error_1440'] = boot_probe((1440, 900), latency=0, tag='err1440', abort_app=True)
    report['boot_mobile_390'] = boot_probe((390, 844), latency=500, tag='390')
    report['boot_mobile_320'] = boot_probe((320, 720), latency=500, tag='320')

    browser.close()
finally:
  try: srv.terminate()
  except Exception: pass

(RAW / 'ascii_capture.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
print('ascii capture done')
