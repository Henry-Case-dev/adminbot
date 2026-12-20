#!/usr/bin/env python3
"""R04-03 Android WebView emulation probe: non-native div host + DPR 2.625."""
from __future__ import annotations
import argparse, json, pathlib, subprocess, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import probe_r0403 as P
from playwright.sync_api import sync_playwright

ANDROID_UA = ('Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/156.0 Mobile Safari/537.36')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=str(P.REPO))
    ap.add_argument('--tag', required=True)
    ap.add_argument('--port', type=int, default=9519)
    ap.add_argument('--out', default=str(P.REPO / 'plans/features/r04-03/evidence'))
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    ev = pathlib.Path(args.out).resolve()
    port = args.port
    base = f'http://127.0.0.1:{port}/web/'
    proc = subprocess.Popen([sys.executable, str(P.DEFAULT_FIXTURE), '--port', str(port),
                             '--root', str(root)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    P.wait_server(base)
    out = {'root': str(root), 'tag': args.tag, 'ua': ANDROID_UA, 'dpr': 2.625}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--no-sandbox', '--use-gl=angle',
                                               '--use-angle=swiftshader',
                                               '--enable-unsafe-swiftshader',
                                               '--disable-dev-shm-usage'])
            ctx = browser.new_context(viewport={'width': 390, 'height': 844},
                                      device_scale_factor=2.625, has_touch=True,
                                      is_mobile=True, user_agent=ANDROID_UA)
            page = ctx.new_page(); page.add_init_script(P.HOOK)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            P.boot(page, base)
            out['html_in_canvas_available'] = page.evaluate(
                "() => { const c=document.createElement('canvas'); return typeof c.getContext('2d').drawElementImage==='function'; }")
            out['initial'] = P.stats(page)
            frame = P.open_frame(page, ev, 'android_' + args.tag, 390)
            out['open_frame'] = frame
            out['effect_visible'] = bool(frame.get('visibleFrames'))
            out['open_mid'] = P.stats(page)
            if frame.get('pixels'):
                out['open_mid'].setdefault('effect', {})['pixels'] = frame['pixels']
            out['host_tag'] = page.evaluate("() => document.querySelector('.nc-scope-select-effect .cui-ps-host')?.tagName")
            page.wait_for_timeout(900)
            out['open_settled'] = P.stats(page)
            # pick second chat / reopen / filter / clear
            opt = page.locator('#scope-panel .scope-option').filter(has_text='Мастерская')
            if opt.count() == 0: opt = page.locator('#scope-panel .scope-option').nth(1)
            opt.first.tap(); page.wait_for_timeout(320)
            out['after_tap'] = P.stats(page)
            P.open_scope(page); page.wait_for_timeout(220)
            out['reopened'] = P.stats(page)
            P.shot(page, ev / 'shots' / f'{args.tag}_android_390_reopened.jpg')
            page.fill('#scope-panel input[type="search"]', 'Тест'); page.wait_for_timeout(220)
            out['filtered'] = P.stats(page)
            page.fill('#scope-panel input[type="search"]', ''); page.wait_for_timeout(220)
            out['cleared'] = P.stats(page)
            page.locator('#scope-panel input[type="search"]').focus()
            page.keyboard.press('Escape'); page.wait_for_timeout(300)
            out['escape'] = P.stats(page)
            page.wait_for_timeout(1300)
            out['escape_after_animation'] = P.stats(page)
            out['page_errors'] = errors
            ctx.close(); browser.close()
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except Exception: proc.kill()
    (ev / 'raw' / f'probe_android_{args.tag}.json').write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + '\n')
    print('wrote', ev / 'raw' / f'probe_android_{args.tag}.json', 'host', out.get('host_tag'),
          'diff', (out['open_mid'].get('panelEffectDiff') or {}).get('maxAbs'),
          'rows', (out['open_mid'].get('rows') or {}).get('maxAbsDiff'),
          'pixels', out['open_mid'].get('effect', {}).get('pixels'))

if __name__ == '__main__':
    main()
