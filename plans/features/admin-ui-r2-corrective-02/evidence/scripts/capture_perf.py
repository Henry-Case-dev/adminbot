#!/usr/bin/env python3
"""Launch (5 cold + 5 warm), idle 30s, context-loss/hidden, 50 transitions evidence."""
import subprocess, time, sys, json, pathlib, statistics, urllib.request
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
RAW = EV / 'raw'; LOGS = EV / 'logs'; SHOTS = EV / 'shots'
for d in (RAW, LOGS, SHOTS): d.mkdir(parents=True, exist_ok=True)
PORT = 8925
BASE = f'http://127.0.0.1:{PORT}/web/'
srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open(LOGS / 'perf_fixture_server.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(1.2)
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']

INIT_MARKS = """(function () {
  window.__bootMarks = {};
  function mark(k) { if (window.__bootMarks[k] == null) window.__bootMarks[k] = Math.round(performance.now()); }
  function scan() {
    var sp = document.querySelector('[data-boot-loading]');
    if (sp) mark('splash');
    if (document.body && document.body.classList.contains('app-ready')) mark('appReady');
    var app = document.querySelector('#app');
    var shell = document.querySelector('.app-shell');
    if (shell && app && app.getAttribute('data-vue-ready') === '1' &&
        getComputedStyle(app).display !== 'none' && shell.getBoundingClientRect().height > 0) mark('shell');
    var sum = document.querySelector('.nc-home-summary');
    if (sum && sum.getBoundingClientRect().height > 0) {
      mark('summaryShell');
      if (sum.innerText.indexOf('2.58.') >= 0 || sum.innerText.indexOf('запуск') >= 0) mark('summaryData');
    }
    var brain = document.querySelector('.nc-brain');
    if (brain && brain.getAttribute('data-brain-ready')) mark('brainVisible');
    if (window.NeuralScene && window.NeuralScene.current) mark('scene');
    if (window.NeuralASCII && window.NeuralASCII.coordinator) mark('asciiCoord');
    if (window.__bootMarks.appReady && window.__bootMarks.brainVisible && window.__bootMarks.summaryData) return;
    if (performance.now() < 9000) requestAnimationFrame(scan);
  }
  requestAnimationFrame(scan);
})();"""

def metrics_summary(samples):
    keys = ['splash', 'appReady', 'shell', 'summaryShell', 'summaryData', 'brainVisible', 'scene']
    out = {}
    for k in keys:
      vals = sorted(s[k] for s in samples if s.get(k) != None)
      if vals:
        out[k] = {'n': len(vals), 'median': round(statistics.median(vals), 1),
                  'min': min(vals), 'max': max(vals)}
    return out

report = {}
try:
  with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
    cold = []; warm = []
    # Cold: fresh context per run
    for i in range(5):
      c = browser.new_context(viewport={'width': 1440, 'height': 900})
      c.add_init_script(INIT_MARKS)
      pg = c.new_page()
      errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
      pg.goto(BASE, wait_until='domcontentloaded')
      pg.wait_for_timeout(2600)
      marks = pg.evaluate("""() => {
        const m = window.__bootMarks || {};
        const st = window.NeuralScene && NeuralScene.stats ? NeuralScene.stats() : null;
        const nav = performance.getEntriesByType('navigation')[0];
        return {marks: m, dcl: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
                responseEnd: nav ? Math.round(nav.responseEnd) : null,
                brainTiming: st && st.brainTiming, effective: st && st.effective,
                frames: st && st.frames, budgets: st && st.budget, reasons: st && st.reasons};
      }""")
      # first action: click open sidebar nav Modules (if visible) or keyboard focus and Enter; measure real click->hash
      t0 = time.perf_counter()
      try:
        btn = pg.locator('.app-sidebar .sidebar-link', has_text='Модули')
        if btn.count() == 0:
          btn = pg.locator('button', has_text='Модули')
        btn.first.click(timeout=2000)
        pg.wait_for_function("() => location.hash.indexOf('#/modules') === 0", timeout=5000)
        action_ms = round((time.perf_counter() - t0) * 1000, 1)
      except Exception as e:
        action_ms = None; marks['actionError'] = str(e)
      marks['firstActionMsWall'] = action_ms
      marks['errors'] = errs
      cold.append(marks)
      c.close()
    # Warm: one context, reload same page 5 times (cache warm after run 0)
    c = browser.new_context(viewport={'width': 1440, 'height': 900})
    c.add_init_script(INIT_MARKS)
    for i in range(5):
      pg = c.new_page()
      pg.goto(BASE, wait_until='domcontentloaded')
      pg.wait_for_timeout(3300)
      marks = pg.evaluate("""() => {
        const m = window.__bootMarks || {};
        const st = window.NeuralScene && NeuralScene.stats ? NeuralScene.stats() : null;
        const nav = performance.getEntriesByType('navigation')[0];
        return {marks: m, dcl: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
                responseEnd: nav ? Math.round(nav.responseEnd) : null,
                brainTiming: st && st.brainTiming, effective: st && st.effective,
                frames: st && st.frames, budgets: st && st.budget, reasons: st && st.reasons};
      }""")
      t0 = time.perf_counter()
      try:
        btn = pg.locator('.app-sidebar .sidebar-link', has_text='Модули')
        if btn.count() == 0:
          btn = pg.locator('button', has_text='Модули')
        btn.first.click(timeout=2000)
        pg.wait_for_function("() => location.hash.indexOf('#/modules') === 0", timeout=5000)
        marks['firstActionMsWall'] = round((time.perf_counter() - t0) * 1000, 1)
      except Exception as e:
        marks['firstActionMsWall'] = None; marks['actionError'] = str(e)
      warm.append(marks)
      pg.close()
    c.close()
    report['launch'] = {
      'cold': cold, 'warm': warm,
      'cold_summary': metrics_summary([x.get('marks', {}) for x in cold]),
      'warm_summary': metrics_summary([x.get('marks', {}) for x in warm]),
      'environment': 'headless Chromium / SwiftShader WebGL2, local loopback fixture, 1440x900 DPR1'
    }

    # ── Idle 30 s VHS/brain/thread + lifecycle inventory ────────────────
    c = browser.new_context(viewport={'width': 1440, 'height': 900})
    c.add_init_script(INIT_MARKS)
    pg = c.new_page()
    pg.goto(BASE, wait_until='domcontentloaded'); pg.wait_for_timeout(2200)
    # Scroll heartbeat into view to confirm ASCII/status works during idle too
    idle_before = pg.evaluate("""() => {
      const st = NeuralScene.stats();
      return {t: performance.now(), frames: st.frames, p95: st.p95Ms, budget: st.budget,
              effective: st.effective, reasons: st.reasons.length,
              vhsHash: (() => { const v=document.querySelector('.nc-vhs-output'); return v ? v.width+'x'+v.height : null; })()};
    }""")
    idle_frames = []
    for i in range(6):
      pg.wait_for_timeout(5000)
      idle_frames.append(pg.evaluate("""() => {
        const st = NeuralScene.stats(); const sc = NeuralScene.current;
        return {t: Math.round(performance.now()), frames: st.frames, p95: st.p95Ms, avg: st.avgMs,
                effect: st.effectMs, budget: st.budget, effective: st.effective,
                autoMode: st.autoMode, reasons: st.reasons.slice(-4),
                brainFrame: sc.brainFrame, vhsEngine: !!sc.vendor.vhs,
                vhsW: sc.vendor.vhsOutput && sc.vendor.vhsOutput.width,
                scrollEngine: !!sc.vendor.scrollEngine,
                ascii: window.NeuralASCII && NeuralASCII.coordinator ? NeuralASCII.coordinator.entries() : null};
      }"""))
    # canvas / overlay inventory
    inv = pg.evaluate("""() => ({
      canvases: [...document.querySelectorAll('canvas')].map(c=>({cls:c.className, w:c.width, h:c.height})),
      overlays: {decrypt: document.querySelectorAll('.nc-decrypt-overlay').length, scroll: document.querySelectorAll('.nc-scroll-overlay').length},
      vhsOutput: !!document.querySelector('.nc-vhs-output'),
      sceneCount: window.__sceneInstances || 1,
      asciiEntries: window.NeuralASCII ? NeuralASCII.coordinator.entries() : []
    })""")
    report['idle_30s'] = {'before': idle_before, 'frames': idle_frames, 'inventory_after': inv}
    pg.screenshot(path=str(SHOTS / 'idle_30s_1440.png'))

    # ── Hidden visibility + WebGL context loss/restore ──────────────────
    hidden = pg.evaluate("""() => {
      const sc = NeuralScene.current;
      const origHidden = Object.getOwnPropertyDescriptor(Document.prototype, 'hidden');
      const origState = Object.getOwnPropertyDescriptor(Document.prototype, 'visibilityState');
      let out = {};
      try {
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
        document.dispatchEvent(new Event('visibilitychange'));
      } catch (e) { out.err = String(e); }
      out.hidden = {visible: sc.visible, running: sc.running, raf: !!sc.raf};
      try {
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
        document.dispatchEvent(new Event('visibilitychange'));
      } catch (e) {}
      out.restored = {visible: sc.visible, running: sc.running};
      return out;
    }""")
    report['hidden_lifecycle'] = hidden
    ctxloss = pg.evaluate("""async () => {
      const sc = NeuralScene.current;
      const out = {};
      try {
        const gl = sc.gl;
        const lose = gl && gl.getExtension('WEBGL_lose_context');
        if (lose) {
          lose.loseContext();
          await new Promise(r => setTimeout(r, 350));
          out.lostAttr = document.querySelector('.app-shell').getAttribute('data-gl-lost');
          out.threadOk = sc.threadOk;
          out.domReadable = !!document.querySelector('.nc-home-summary');
          lose.restoreContext();
          await new Promise(r => setTimeout(r, 1100));
          out.restoredAttr = document.querySelector('.app-shell').getAttribute('data-gl-lost');
          out.threadOkAfter = sc.threadOk;
          out.glBackend = sc.stats.backend;
          out.domStillReadable = !!document.querySelector('.nc-home-summary');
          out.hasErrors = !!document.querySelector('.nc-problem[data-state="error"]');
        } else { out.noExtension = true; }
      } catch (e) { out.error = String(e); }
      return out;
    }""")
    report['context_loss'] = ctxloss
    # VHS output context loss/restore (adapter path)
    vhsloss = pg.evaluate("""async () => {
      const sc = NeuralScene.current; const out = sc.vendor.vhsOutput;
      if (!out) return {noOutput:true};
      const gl = out.getContext('webgl2');
      const lose = gl && gl.getExtension('WEBGL_lose_context');
      if (!lose) return {noExtension:true};
      lose.loseContext();
      await new Promise(r => setTimeout(r, 200));
      lose.restoreContext();
      await new Promise(r => setTimeout(r, 900));
      return {vhsEngine: !!sc.vendor.vhs, hasEngineClass: out.parentElement && out.parentElement.className,
              newOutputConnected: !!sc.vendor.vhsOutput && sc.vendor.vhsOutput.isConnected,
              vhsW: sc.vendor.vhsOutput && sc.vendor.vhsOutput.width};
    }""")
    report['vhs_context_loss'] = vhsloss

    # ── 50 route transitions cleanup ────────────────────────────────────
    before_trans = pg.evaluate("""() => ({canvasCount: document.querySelectorAll('canvas').length,
      overlays: document.querySelectorAll('.nc-decrypt-overlay, .nc-scroll-overlay').length,
      ascii: NeuralASCII.coordinator.entries().length, items: NeuralScene.current.vendor.revealItems.length})""")
    t0 = time.time()
    for i in range(50):
      pg.evaluate("(h) => { location.hash = h; }", ['#/modules', '#/ai', '#/memory', '#/access'][i % 4])
      pg.wait_for_timeout(18)
    pg.wait_for_timeout(800)
    after_trans = pg.evaluate("""() => ({canvasCount: document.querySelectorAll('canvas').length,
      overlays: document.querySelectorAll('.nc-decrypt-overlay, .nc-scroll-overlay').length,
      ascii: NeuralASCII.coordinator.entries().length, items: NeuralScene.current.vendor.revealItems.length,
      pending: (NeuralScene.current.vendor.revealPending||[]).length,
      sceneRootStill: !!NeuralScene.current.root.isConnected,
      cogsMapLoadRows: document.querySelectorAll('[data-cog-skeleton]').length})""")
    report['transitions_50'] = {'before': before_trans, 'after': after_trans,
      'elapsed_ms': round((time.time() - t0) * 1000)}
    c.close()
    browser.close()
finally:
  try: srv.terminate()
  except Exception: pass
(RAW / 'perf_lifecycle.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
print('perf capture done')
