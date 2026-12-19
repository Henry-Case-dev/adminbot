#!/usr/bin/env python3
"""Targeted refresh of pre-round-2 home screenshots for release 2.58.368.

Recaptures only the stale branch-evidence images flagged by the independent
reviewer (vhs_idle_1440_0..3, idle_30s_1440, home_reduced_motion_1440) from
the current candidate web/ via the local loopback fixture and headless
Chromium/SwiftShader. Does not modify product code or existing raw captures
beyond adding raw/stale_refresh_capture.json.
"""
import json
import pathlib
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[5]
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'
RAW = EV / 'raw'
PORT = 8982
BASE = f'http://127.0.0.1:{PORT}/web/'
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage',
        '--autoplay-policy=no-user-gesture-required']


def shot(page, name):
    page.screenshot(path=str(SHOTS / name), type='jpeg', quality=78)


def state(page):
    return page.evaluate("""() => {
      const st = window.NeuralScene && NeuralScene.stats ? NeuralScene.stats() : null;
      const sc = window.NeuralScene && NeuralScene.current;
      const text = document.body ? document.body.innerText : '';
      const m = text.match(/2\\.58\\.\\d+/);
      const poster = document.querySelector('img.nc-brain__poster');
      const vhsOut = document.querySelector('.nc-vhs-output');
      return {
        visibleVersion: m ? m[0] : null,
        appReady: !!(document.body && document.body.classList.contains('app-ready')),
        effective: st && st.effective,
        reduced: st && st.reduced,
        frames: st && st.frames,
        budget: st && st.budget,
        brainReady: document.querySelector('.nc-brain') &&
          document.querySelector('.nc-brain').getAttribute('data-brain-ready'),
        posterComplete: poster ? {complete: poster.complete, nw: poster.naturalWidth} : null,
        vhsOut: vhsOut ? {w: vhsOut.width, h: vhsOut.height,
          display: getComputedStyle(vhsOut).display, opacity: getComputedStyle(vhsOut).opacity} : null,
        scrollEngine: !!(sc && sc.vendor && sc.vendor.scrollEngine),
        overlays: {
          decrypt: document.querySelectorAll('.nc-decrypt-overlay').length,
          scroll: document.querySelectorAll('.nc-scroll-overlay').length
        }
      };
    }""")


srv = subprocess.Popen(
    [sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
    stdout=open('/tmp/opencode/stale_refresh_fixture.log', 'w'),
    stderr=subprocess.STDOUT,
)
time.sleep(1.2)
report = {
    'captured_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    'product_commit': subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD']).decode().strip(),
    'app_version': '2.58.368',
    'reason': 'refresh pre-round-2 stale home screenshots flagged by independent review',
    'environment': 'headless Chromium / SwiftShader WebGL2, local loopback fixture, 1440x900 DPR1',
}
try:
  with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)

    # VHS idle frames (same cadence as original capture_effects session).
    c = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
    page = c.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(BASE, wait_until='domcontentloaded')
    page.wait_for_timeout(3200)
    frames = []
    for i, wait_ms in enumerate([0, 1200, 1200, 1200]):
      if wait_ms:
        page.wait_for_timeout(wait_ms)
      name = f'vhs_idle_1440_{i}.jpg'
      shot(page, name)
      frames.append({'t_ms': sum([0, 1200, 1200, 1200][:i + 1]), 'file': name,
                     'state': state(page)})
    report['vhs_idle'] = frames
    report['vhs_idle_errors'] = errors
    c.close()

    # Idle 30 s screenshot (matching original capture_perf wait shape).
    c = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
    page = c.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(BASE, wait_until='domcontentloaded')
    page.wait_for_timeout(2200)
    page.wait_for_timeout(30000)
    shot(page, 'idle_30s_1440.jpg')
    report['idle_30s'] = {'waited_ms': 32200, 'state': state(page), 'errors': errors}
    c.close()

    # Reduced motion context.
    c = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1,
                            reduced_motion='reduce')
    page = c.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(BASE, wait_until='domcontentloaded')
    page.wait_for_timeout(2800)
    shot(page, 'home_reduced_motion_1440.jpg')
    report['reduced_motion'] = {'waited_ms': 2800, 'state': state(page), 'errors': errors}
    c.close()
    browser.close()
finally:
  try:
    srv.terminate()
    srv.wait(timeout=5)
  except Exception:
    pass
(RAW / 'stale_refresh_capture.json').write_text(
    json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
print('stale refresh capture done')
