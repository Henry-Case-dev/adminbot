#!/usr/bin/env python3
"""Capture baseline/candidate compare pairs with the SAME fixture payload,
route, viewport, crop and waits for ADMIN-UI-R2-CORRECTIVE-03 evidence.

Serves the candidate fixture_server.py against either checkout with --root;
never touches production/Telegram/user profiles.
"""
import argparse
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-03-8c8486e36e3d-9d15a463')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-03/evidence'
DEFAULT_BASE = pathlib.Path(
    '/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
PAIRS = [
    'status_1440', 'status_lower_1440', 'loading_1440',
    'decrypt_ai_settled', 'scroll_1440', 'memory_320', 'heartbeat_320',
]


def post(api, path, body=None):
    req = urllib.request.Request(api + path, data=json.dumps(body or {}).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    urllib.request.urlopen(req, timeout=8).read()


def shot(page, path, locator=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if locator is not None:
        locator.screenshot(path=str(path), type='jpeg', quality=78)
    else:
        page.screenshot(path=str(path), type='jpeg', quality=78)


def boot(page, base, timeout=25000, wait=3200):
    page.goto(base, wait_until='domcontentloaded')
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=timeout)
    page.wait_for_timeout(wait)


def capture_all(web_root, fixture_script, port, prefix):
    api = 'http://127.0.0.1:%d' % port
    srv = subprocess.Popen(
        [sys.executable, str(fixture_script), '--port', str(port), '--root', str(web_root)],
        stdout=open('/tmp/opencode/compare_fixture_%s.log' % prefix, 'w'),
        stderr=subprocess.STDOUT)
    time.sleep(1.2)
    base = api + '/web/'
    out = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
            for name in PAIRS:
                post(api, '/__test/reset')
                path = EV / 'compare' / ('%s_%s.jpg' % (prefix, name))
                if name in ('status_1440', 'status_lower_1440', 'decrypt_ai_settled', 'scroll_1440'):
                    ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
                    page = ctx.new_page()
                    if name == 'status_1440':
                        boot(page, base)
                        page.evaluate("() => { const m=document.querySelector('main.scroll-area'); if (m) m.scrollTop = 0; }")
                        page.wait_for_timeout(500)
                        shot(page, path)
                    elif name == 'status_lower_1440':
                        boot(page, base)
                        loc = page.locator('[data-status-seg="server"]')
                        if loc.count():
                            loc.first.scroll_into_view_if_needed()
                        page.wait_for_timeout(400)
                        shot(page, path)
                    elif name == 'decrypt_ai_settled':
                        boot(page, base)
                        page.evaluate("() => { location.hash = '#/memory'; }")
                        page.wait_for_timeout(1600)
                        page.evaluate("() => { location.hash = '#/ai'; }")
                        page.wait_for_timeout(2000)
                        shot(page, path)
                    else:
                        boot(page, base)
                        page.evaluate("() => { const m=document.querySelector('main.scroll-area'); if (m) m.scrollTop = 0; }")
                        page.wait_for_timeout(1100)
                        rect = page.evaluate("() => { const r=document.querySelector('main.scroll-area').getBoundingClientRect(); return {x:r.left+8,y:r.top+r.height*0.5}; }")
                        page.mouse.move(rect['x'], rect['y'])
                        for _ in range(14):
                            page.mouse.wheel(0, 110)
                            page.wait_for_timeout(45)
                        shot(page, path)
                    ctx.close()
                elif name == 'loading_1440':
                    post(api, '/__test/fault', {'summary_delay_ms': 15000, 'status_delay_ms': 15000})
                    ctx = browser.new_context(viewport={'width': 1440, 'height': 900},
                                              reduced_motion='reduce', device_scale_factor=1)
                    page = ctx.new_page()
                    page.goto(base, wait_until='domcontentloaded')
                    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)
                    page.wait_for_timeout(350)
                    shot(page, path)
                    ctx.close()
                elif name == 'memory_320':
                    ctx = browser.new_context(viewport={'width': 320, 'height': 720},
                                              has_touch=True, is_mobile=True, device_scale_factor=1)
                    page = ctx.new_page()
                    page.goto(base, wait_until='domcontentloaded')
                    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=22000)
                    page.wait_for_timeout(2200)
                    page.evaluate("() => { location.hash = '#/memory'; }")
                    page.wait_for_timeout(2200)
                    shot(page, path)
                    ctx.close()
                elif name == 'heartbeat_320':
                    ctx = browser.new_context(viewport={'width': 320, 'height': 700},
                                              has_touch=True, is_mobile=True, device_scale_factor=1)
                    page = ctx.new_page()
                    boot(page, base, timeout=25000, wait=3200)
                    loc = page.locator('[data-status-seg="heartbeat"]')
                    if loc.count():
                        loc.first.scroll_into_view_if_needed()
                    page.wait_for_timeout(800)
                    shot(page, path, loc.first if loc.count() else None)
                    ctx.close()
                out[name] = str(path.relative_to(EV))
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--baseline-root', default=str(DEFAULT_BASE))
    ap.add_argument('--port', type=int, default=9494)
    args = ap.parse_args()
    fixture = EV / 'scripts' / 'fixture_server.py'
    res = {'baseline': capture_all(pathlib.Path(args.baseline_root), fixture, args.port, 'baseline'),
           'candidate': capture_all(ROOT, fixture, args.port + 1, 'candidate')}
    (EV / 'raw' / 'compare_capture.json').write_text(
        json.dumps(res, ensure_ascii=False, indent=1) + '\n')
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
