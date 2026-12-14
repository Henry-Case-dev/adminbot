#!/usr/bin/env python3
"""Independent Playwright re-run for SHOP-CHECKOUT-ESCAPE-FIX-01.

Exact candidate 0b9a2004 (fix ec74be9).  Checks both entry points
``/web/#/shop`` and compact ``/web/shop`` at 360/390/1280:

  * Escape closes checkout (real keyboard event);
  * X, backdrop, «Отмена» close it;
  * repeated Escape is harmless (no double-close error);
  * Escape with no modal is a no-op and does not lose the storefront;
  * no shop non-200, no toast, no console/page error, no horizontal overflow.

Writes pw/json/playwright-escape.json and pw/png/*.png.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

from playwright.sync_api import sync_playwright

E = Path(__file__).resolve().parents[1]          # .../independent
META_PATH = Path(sys.argv[1])
META = json.load(open(META_PATH, encoding='utf-8'))
BASE = 'http://127.0.0.1:' + str(META['port'])
CHAT = str(META['chat_id'])
FIX = 'ec74be9dba162c6e4adab0d2d8b2d309e8238bbd'
BASE_RELEASE = 'e190000bc0ab459788bec7780d1e787c75f63ad5'

INSTRUMENT = r'''
(function(){
  if(window.__exInstr) return; window.__exInstr=true;
  window.__apiLog=[]; window.__toastLog=[]; window.__consoleErrors=[];
  try{
    var of=window.fetch;
    window.fetch=function(input,init){
      var url=(typeof input==='string')?input:((input&&input.url)||'');
      return of.apply(this,arguments).then(function(r){
        try{window.__apiLog.push({ms:Date.now(),url:url,status:r.status});}catch(e){}
        return r;
      }).catch(function(e){
        try{window.__apiLog.push({ms:Date.now(),url:url,status:'ERR',
          err:(e&&e.name)||String(e)});}catch(_){}
        throw e;
      });
    };
  }catch(e){}
  try{
    var seen=new WeakSet();
    var obs=new MutationObserver(function(){
      document.querySelectorAll('.toast').forEach(function(n){
        if(seen.has(n))return; seen.add(n);
        window.__toastLog.push({ms:Date.now(),text:(n.innerText||'').trim(),cls:String(n.className||'')});
      });
    });
    var start=function(){obs.observe(document.documentElement,{childList:true,subtree:true});};
    if(document.documentElement)start();
    else document.addEventListener('DOMContentLoaded',start);
  }catch(e){}
})();
'''

JS_STATE = '''(()=>({
  open:!!document.querySelector('[data-shop-checkout]'),
  cards:document.querySelectorAll('[data-shop-product]').length,
  compact:!!document.querySelector('[data-shop-page]'),
  adminShell:!!document.querySelector('[data-shop-admin]'),
  docScrollWidth:document.documentElement.scrollWidth,
  bodyScrollWidth:document.body.scrollWidth,
  innerWidth:innerWidth,
  shopError:(document.querySelector('[data-shop-error]')||{}).innerText||'',
  shopNotice:(document.querySelector('[data-shop-notice]')||{}).innerText||'',
  hash:location.hash,
  pathname:location.pathname
}))()'''


def J(page, expr):
    return page.evaluate(expr)


def shot(page, name):
    page.screenshot(path=str(E / 'pw' / 'png' / name), full_page=False)


def api(page):
    return J(page, "(window.__apiLog||[]).map(x=>Object.assign({},x))")


def shop_calls(page):
    return [c for c in api(page)
            if str(c.get('url', '')).startswith('/api/shop')]


def cancels(page):
    return [c for c in shop_calls(page)
            if str(c.get('url', '')).rstrip('/').endswith('/api/shop/cancel')]


def toasts(page):
    return J(page, "(window.__toastLog||[]).map(x=>Object.assign({},x))")


def open_page(browser, width, height, mobile, path):
    ctx = browser.new_context(viewport={'width': width, 'height': height},
                              device_scale_factor=1,
                              is_mobile=mobile, has_touch=mobile)
    page = ctx.new_page()
    console_errors = []
    http_errors = []
    page.on('console', lambda msg: console_errors.append(
        {'type': msg.type, 'text': msg.text}) if msg.type == 'error' else None)
    page.on('pageerror', lambda exc: console_errors.append(
        {'type': 'pageerror', 'text': str(exc)}))
    page.on('response', lambda resp: http_errors.append(
        {'url': resp.url, 'status': resp.status})
        if resp.status >= 400 else None)
    page.add_init_script(
        "if(location.origin===" + json.dumps(BASE) + "){" +
        "try{sessionStorage.setItem('adminbot.initData'," +
        json.dumps(META['init_data_member']) + ");" +
        "localStorage.setItem('adminbot.active_chat_id'," +
        json.dumps(CHAT) + ");}catch(e){}}")
    page.add_init_script(INSTRUMENT)
    page.goto(BASE + path, wait_until='load')
    page.wait_for_timeout(3200)
    return ctx, page, console_errors, http_errors


def wait_open(page):
    page.wait_for_selector('[data-shop-checkout]', state='visible',
                           timeout=5000)
    return J(page, "!!document.querySelector('[data-shop-checkout]')")


def wait_closed(page, ms=700):
    page.wait_for_timeout(ms)
    return not J(page, "!!document.querySelector('[data-shop-checkout]')")


def close_if_open(page):
    if J(page, "!!document.querySelector('[data-shop-checkout]')"):
        page.locator('[data-shop-checkout] .shop-modal__close').first.click()
        page.wait_for_timeout(350)


def open_checkout(page):
    page.locator('[data-shop-product="avatar"]').first.click()
    return wait_open(page)


def run(browser, surface, width, height):
    path = '/web/#/shop' if surface == 'main' else '/web/shop'
    rec = {
        'surface': surface, 'path': path, 'width': width, 'height': height,
        'role': 'member', 'user_id': META['member_identity'],
        'checks': {}, 'errors': [],
    }
    ctx, page, console_errors, http_errors = open_page(
        browser, width, height, mobile=(surface == 'compact' or width < 1280),
        path=path)
    try:
        rec['state_initial'] = J(page, JS_STATE)
        rec['cards'] = rec['state_initial']['cards']
        rec['compact'] = rec['state_initial']['compact']
        rec['adminShell'] = rec['state_initial']['adminShell']
        shot(page, f'pw-{surface}-{width}-storefront.png')
        if not rec['cards']:
            rec['errors'].append('no product cards')
            return rec

        # 1. Escape closes a genuinely open checkout.
        rec['checks']['esc_modal_before'] = open_checkout(page)
        calls_before_esc = len(cancels(page))
        shot(page, f'pw-{surface}-{width}-esc-before.png')
        page.keyboard.press('Escape')
        rec['checks']['esc_closed'] = wait_closed(page)
        rec['checks']['esc_cancel_calls_delta'] = len(cancels(page)) - calls_before_esc
        shot(page, f'pw-{surface}-{width}-esc-after.png')
        close_if_open(page)

        # 2. X.
        rec['checks']['x_modal_before'] = open_checkout(page)
        page.locator('[data-shop-checkout] .shop-modal__close').first.click()
        rec['checks']['x_closed'] = wait_closed(page)
        shot(page, f'pw-{surface}-{width}-x-after.png')
        close_if_open(page)

        # 3. Backdrop (@click.self).
        rec['checks']['overlay_modal_before'] = open_checkout(page)
        page.mouse.click(3, 3)
        rec['checks']['overlay_closed'] = wait_closed(page)
        shot(page, f'pw-{surface}-{width}-overlay-after.png')
        close_if_open(page)

        # 4. «Отмена».
        rec['checks']['cancel_modal_before'] = open_checkout(page)
        page.locator('[data-shop-checkout] .shop-modal__foot button').filter(
            has_text='Отмена').first.click()
        rec['checks']['cancel_closed'] = wait_closed(page)
        shot(page, f'pw-{surface}-{width}-cancel-after.png')
        close_if_open(page)

        # 5. Repeated Escape: open, two presses without waiting, must close
        #    once and leave no error/toast/second cancel side effect.
        rec['checks']['double_esc_modal_before'] = open_checkout(page)
        calls_before_double = len(cancels(page))
        page.keyboard.down('Escape')
        page.keyboard.up('Escape')
        page.keyboard.down('Escape')
        page.keyboard.up('Escape')
        rec['checks']['double_esc_closed'] = wait_closed(page, ms=900)
        rec['checks']['double_esc_cancel_calls_delta'] = (
            len(cancels(page)) - calls_before_double)
        rec['checks']['double_esc_no_toast'] = len(toasts(page)) == 0
        close_if_open(page)

        # 6. Escape with no modal is a no-op and does not lose the storefront.
        page.keyboard.press('Escape')
        page.wait_for_timeout(350)
        state_no_modal = J(page, JS_STATE)
        rec['checks']['esc_without_modal_keeps_storefront'] = (
            not state_no_modal['open'] and state_no_modal['cards'] > 0)
        rec['checks']['esc_without_modal_path'] = {
            'pathname': state_no_modal['pathname'],
            'hash': state_no_modal['hash'],
        }

        rec['state_final'] = J(page, JS_STATE)
        rec['shopCalls'] = shop_calls(page)
        rec['shopNon200'] = [c for c in rec['shopCalls']
                             if c.get('status') != 200]
        rec['shopAborts'] = [c for c in rec['shopCalls']
                             if c.get('status') == 'ERR'
                             and c.get('err') == 'AbortError']
        rec['toasts'] = toasts(page)
        rec['consoleErrors'] = list(console_errors)
        rec['httpErrors'] = list(http_errors)
        shot(page, f'pw-{surface}-{width}-final.png')
    except Exception:
        rec['traceback'] = traceback.format_exc()
    finally:
        ctx.close()

    checks = rec.get('checks', {})
    required = (
        'esc_modal_before', 'esc_closed',
        'x_modal_before', 'x_closed',
        'overlay_modal_before', 'overlay_closed',
        'cancel_modal_before', 'cancel_closed',
        'double_esc_modal_before', 'double_esc_closed',
        'double_esc_no_toast',
        'esc_without_modal_keeps_storefront',
    )
    state = rec.get('state_final') or {}
    # A generic "Failed to load resource" console entry is not itself a
    # product error: the full app's background /api/chat_lore/chats read is
    # 503 in this isolated stand (no chat_lore store), exactly as in the
    # exact-70 stand.  Shop non-200 and real JS page errors still fail.
    fatal_console = [
        e for e in (rec.get('consoleErrors') or [])
        if e.get('type') == 'pageerror'
        or 'Failed to load resource' not in str(e.get('text', ''))
    ]
    rec['fatalConsoleErrors'] = fatal_console
    rec['knownNonShopHttpErrors'] = [
        e for e in (rec.get('httpErrors') or [])
        if '/api/shop' not in str(e.get('url', ''))
    ]
    rec['shopHttpErrors'] = [
        e for e in (rec.get('httpErrors') or [])
        if '/api/shop' in str(e.get('url', ''))
    ]
    rec['ok'] = (
        all(bool(checks.get(k)) for k in required)
        and not rec.get('shopNon200')
        and not rec.get('toasts')
        and not fatal_console
        and not rec.get('shopHttpErrors')
        and not rec.get('errors')
        and not rec.get('traceback')
        and int(state.get('docScrollWidth') or 0)
        <= int(state.get('innerWidth') or 0)
        and checks.get('esc_cancel_calls_delta') == 0
        and checks.get('double_esc_cancel_calls_delta') == 0
    )
    return rec


def main() -> int:
    results = {
        'task': 'SHOP-CHECKOUT-ESCAPE-FIX-01 independent re-run',
        'fix_commit': FIX,
        'fix_tree': META.get('fix_tree'),
        'candidate': META['candidate'],
        'candidate_tree': META['candidate_tree'],
        'base_release': BASE_RELEASE,
        'stand': BASE,
        'driver': 'playwright',
        'runs': [],
    }
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for surface in ('main', 'compact'):
            for width, height in ((360, 800), (390, 844), (1280, 900)):
                results['runs'].append(run(browser, surface, width, height))
        browser.close()

    results['all_ok'] = all(r.get('ok') for r in results['runs'])
    (E / 'pw' / 'json' / 'playwright-escape.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({
        'all_ok': results['all_ok'],
        'runs': [{
            'surface': r['surface'], 'width': r['width'],
            'ok': r.get('ok'),
            'esc': r.get('checks', {}).get('esc_closed'),
            'x': r.get('checks', {}).get('x_closed'),
            'backdrop': r.get('checks', {}).get('overlay_closed'),
            'cancel': r.get('checks', {}).get('cancel_closed'),
            'double_esc': r.get('checks', {}).get('double_esc_closed'),
            'esc_noop': r.get('checks', {}).get('esc_without_modal_keeps_storefront'),
            'overflow': (r.get('state_final') or {}).get('docScrollWidth', 0) > (r.get('state_final') or {}).get('innerWidth', 0),
            'shopNon200': r.get('shopNon200'),
            'toasts': r.get('toasts'),
            'consoleErrors': r.get('consoleErrors'),
            'traceback': bool(r.get('traceback')),
        } for r in results['runs']],
    }, ensure_ascii=False, indent=2))
    return 0 if results['all_ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
