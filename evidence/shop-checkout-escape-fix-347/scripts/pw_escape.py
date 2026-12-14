#!/usr/bin/env python3
"""Rendered Escape regression for SHOP-CHECKOUT-ESCAPE-FIX-01 (2.58.347).

Non-authoring local Playwright run against the isolated stand built from the
fix worktree. For both entry points -- full ``/web/#/shop`` and compact
``/web/shop`` -- at 360x800, 390x844 and 1280x900 it opens the real checkout
modal and verifies:

  * Escape closes it;
  * X closes it;
  * backdrop (``@click.self``) closes it;
  * the «Отмена» button closes it;
  * each action started from a genuinely open modal;
  * no horizontal overflow and no shop HTTP non-200.

No product code is modified. State lives in the throw-away stand root.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

E = Path(__file__).resolve().parents[1]
META = json.load(open(sys.argv[1], encoding='utf-8'))
BASE = 'http://127.0.0.1:' + str(META['port'])
CHAT = str(META['chat_id'])

INSTRUMENT = r'''
(function(){
  if(window.__exInstr) return; window.__exInstr=true;
  window.__apiLog=[]; window.__toastLog=[];
  try{
    var of=window.fetch;
    window.fetch=function(input,init){
      var url=(typeof input==='string')?input:((input&&input.url)||'');
      return of.apply(this,arguments).then(function(r){
        try{window.__apiLog.push({ms:Date.now(),url:url,status:r.status});}catch(e){}
        return r;
      }).catch(function(e){
        try{window.__apiLog.push({ms:Date.now(),url:url,status:'ERR',err:(e&&e.name)||String(e)});}catch(_){}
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
  innerWidth:innerWidth,
  shopError:(document.querySelector('[data-shop-error]')||{}).innerText||''
}))()'''


def J(page, expr):
    return page.evaluate(expr)


def shot(page, name):
    page.screenshot(path=str(E / 'png' / name), full_page=False)


def shop_calls(page):
    calls = J(page, "(window.__apiLog||[]).map(x=>Object.assign({},x))")
    return [c for c in calls if str(c.get('url', '')).startswith('/api/shop')]


def open_page(browser, width, height, mobile, path):
    ctx = browser.new_context(viewport={'width': width, 'height': height},
                              device_scale_factor=1,
                              is_mobile=mobile, has_touch=mobile)
    page = ctx.new_page()
    page.add_init_script(
        "if(location.origin===" + json.dumps(BASE) + "){" +
        "try{sessionStorage.setItem('adminbot.initData'," +
        json.dumps(META['init_data_member']) + ");" +
        "localStorage.setItem('adminbot.active_chat_id'," +
        json.dumps(CHAT) + ");}catch(e){}}")
    page.add_init_script(INSTRUMENT)
    page.goto(BASE + path, wait_until='load')
    page.wait_for_timeout(3200)
    return ctx, page


def wait_open(page):
    page.wait_for_selector('[data-shop-checkout]', state='visible',
                           timeout=5000)


def wait_closed(page):
    page.wait_for_timeout(600)
    return not J(page, "!!document.querySelector('[data-shop-checkout]')")


def open_checkout(page):
    page.locator('[data-shop-product="avatar"]').first.click()
    wait_open(page)
    return J(page, "!!document.querySelector('[data-shop-checkout]')")


def force_close(page):
    if J(page, "!!document.querySelector('[data-shop-checkout]')"):
        page.locator('[data-shop-checkout] .shop-modal__close').first.click()
        page.wait_for_timeout(400)


def run(browser, surface, width, height):
    path = '/web/#/shop' if surface == 'main' else '/web/shop'
    rec = {
        'surface': surface, 'path': path, 'width': width, 'height': height,
        'role': 'member', 'user_id': META['member_identity'],
        'checks': {},
    }
    ctx, page = open_page(browser, width, height,
                          mobile=(surface == 'compact' or width < 1280),
                          path=path)
    try:
        rec['state_initial'] = J(page, JS_STATE)
        rec['cards'] = rec['state_initial']['cards']
        rec['compact'] = rec['state_initial']['compact']
        rec['adminShell'] = rec['state_initial']['adminShell']
        shot(page, f'pw-{surface}-{width}-storefront.png')
        if not rec['cards']:
            rec['error'] = 'no product cards'
            return rec

        # 1. Escape
        rec['checks']['esc_modal_before'] = open_checkout(page)
        shot(page, f'pw-{surface}-{width}-esc-before.png')
        page.keyboard.press('Escape')
        rec['checks']['esc_closed'] = wait_closed(page)
        shot(page, f'pw-{surface}-{width}-esc-after.png')
        force_close(page)

        # 2. X
        rec['checks']['x_modal_before'] = open_checkout(page)
        page.locator('[data-shop-checkout] .shop-modal__close').first.click()
        rec['checks']['x_closed'] = wait_closed(page)

        # 3. Backdrop (@click.self)
        rec['checks']['overlay_modal_before'] = open_checkout(page)
        page.mouse.click(3, 3)
        rec['checks']['overlay_closed'] = wait_closed(page)
        force_close(page)

        # 4. «Отмена»
        rec['checks']['cancel_modal_before'] = open_checkout(page)
        page.locator('[data-shop-checkout] .shop-modal__foot button').filter(
            has_text='Отмена').first.click()
        rec['checks']['cancel_closed'] = wait_closed(page)
        force_close(page)

        # Escape with no modal must be a no-op, not a route change.
        page.keyboard.press('Escape')
        page.wait_for_timeout(300)
        rec['checks']['esc_without_modal_keeps_storefront'] = (
            not J(page, "!!document.querySelector('[data-shop-checkout]')")
            and J(page, "document.querySelectorAll('[data-shop-product]').length") > 0)

        rec['state_final'] = J(page, JS_STATE)
        rec['shopCalls'] = shop_calls(page)
        rec['shopNon200'] = [c for c in rec['shopCalls']
                             if c.get('status') != 200]
        rec['toasts'] = J(page, "(window.__toastLog||[]).map(x=>Object.assign({},x))")
        shot(page, f'pw-{surface}-{width}-final.png')
    finally:
        ctx.close()
    rec['ok'] = (
        all(bool(rec['checks'].get(k)) for k in (
            'esc_modal_before', 'esc_closed',
            'x_modal_before', 'x_closed',
            'overlay_modal_before', 'overlay_closed',
            'cancel_modal_before', 'cancel_closed',
            'esc_without_modal_keeps_storefront'))
        and not rec['shopNon200']
        and (rec['state_final']['docScrollWidth']
             <= rec['state_final']['innerWidth']))
    return rec


def main() -> int:
    results = {
        'fix_commit': META['candidate'],
        'fix_tree': META['candidate_tree'],
        'base_commit': 'e190000bc0ab459788bec7780d1e787c75f63ad5',
        'stand': BASE,
        'runs': [],
    }
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for surface in ('main', 'compact'):
            for width, height in ((360, 800), (390, 844), (1280, 900)):
                results['runs'].append(run(browser, surface, width, height))
        browser.close()

    (E / 'json' / 'playwright-escape.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if all(r.get('ok') for r in results['runs']) else 1


if __name__ == '__main__':
    sys.exit(main())
