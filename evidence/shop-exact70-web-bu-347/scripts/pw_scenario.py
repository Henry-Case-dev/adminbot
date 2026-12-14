#!/usr/bin/env python3
"""Playwright rendered acceptance for SHOP-EXACT70-WEB-BU-01 r347.

Independent non-authoring rendered run against the exact candidate
``6bc4810a8fa164d9918e99126fc8a754851b3302`` served from an isolated stand.

Member 7002 (external membership fact of the stand) at 390x844 and 320x720:
storefront/cards/prices, avatar modal (confirm disabled, no file input,
cancel/X/backdrop), task/personality modals, checkout Escape, boot toasts,
/api/shop non-200, horizontal overflow.  Compact ``/web/shop`` parity too.
Owner (stand OWNER_ID) at 1280x900: 7 admin tabs, real product values/prices,
product editor save + reopen persistence, honest empty/error states, toasts.

Writes JSON/PNG into evidence/shop-exact70-web-bu-347.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

E = Path('/workspace/adminbot/evidence/shop-exact70-web-bu-347')
META = json.load(open('/scratch/shop-exact70-web-bu-347/run/executor_meta.json'))
BASE = 'http://127.0.0.1:47951'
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

JS_STOREFRONT = '''(()=>{const cards=[...document.querySelectorAll('[data-shop-product]')]
  .map(e=>({key:e.getAttribute('data-shop-product'),
    title:(e.querySelector('.shop-card__title')||{}).innerText||'',
    desc:(e.querySelector('.shop-card__desc')||{}).innerText||'',
    price:(e.querySelector('.shop-card__price')||{}).innerText||'',
    tiers:[...e.querySelectorAll('[data-shop-card-tier]')].map(t=>({
      id:t.getAttribute('data-shop-card-tier'),
      name:(t.querySelector('.shop-card__tier-name')||{}).innerText||'',
      dur:(t.querySelector('.shop-card__tier-duration')||{}).innerText||'',
      price:(t.querySelector('.shop-card__tier-price')||{}).innerText||''})),
    availability:(e.querySelector('[data-shop-availability]')||{}).innerText||'',
    unavailable:e.classList.contains('is-unavailable')}));
  return {cards:cards,count:cards.length,innerWidth:innerWidth,
    docScrollWidth:document.documentElement.scrollWidth,
    bodyScrollWidth:document.body.scrollWidth,
    shopError:(document.querySelector('[data-shop-error]')||{}).innerText||'',
    shopNotice:(document.querySelector('[data-shop-notice]')||{}).innerText||'',
    adminOpenBtn:!!document.querySelector('[data-shop-admin-open]'),
    compact:!!document.querySelector('[data-shop-page]')};})()'''

JS_MODAL = '''(()=>{const m=document.querySelector('[data-shop-checkout]');
  if(!m)return {open:false};
  const b=m.querySelector('[data-shop-confirm]');
  const q=(s)=>m.querySelector(s)?m.querySelector(s).innerText.trim():null;
  return {open:true, aria:m.getAttribute('aria-label'),
    title:q('.shop-modal__title'), sub:q('.shop-modal__sub'),
    blocked:q('[data-shop-checkout-blocked]'),
    availability:q('[data-shop-checkout-availability]'),
    notice:q('[data-shop-checkout-notice]'),
    confirmDisabled:b?b.disabled:null,
    confirmLabel:b?b.innerText.trim():null,
    fileInput:!!m.querySelector('[data-shop-avatar-input]'),
    inputCount:m.querySelectorAll('input[type=file]').length,
    auditNote:q('[data-shop-avatar-scope]'),
    summary:q('[data-shop-summary]'),
    footer:q('.shop-modal__foot'),
    panelScrollWidth:(m.querySelector('.shop-modal__panel')||{}).scrollWidth,
    modalScrollWidth:m.scrollWidth,innerWidth:innerWidth};})()'''


def J(page, expr):
    return page.evaluate(expr)


def shot(page, name):
    page.screenshot(path=str(E / 'png' / name), full_page=False)
    return name


def api(page):
    return J(page, "(window.__apiLog||[]).map(x=>Object.assign({},x))")


def toasts(page):
    return J(page, "(window.__toastLog||[]).map(x=>Object.assign({},x))")


def shop_calls(calls):
    return [c for c in calls if str(c.get('url', '')).startswith('/api/shop')]


def open_page(browser, *, width, height, init_data, mobile, path):
    ctx = browser.new_context(viewport={'width': width, 'height': height},
                              device_scale_factor=1,
                              is_mobile=mobile, has_touch=mobile)
    page = ctx.new_page()
    page.add_init_script(
        "if(location.origin===" + json.dumps(BASE) + "){" +
        "try{sessionStorage.setItem('adminbot.initData'," + json.dumps(init_data) + ");"
        "localStorage.setItem('adminbot.active_chat_id'," + json.dumps(CHAT) + ");"
        "}catch(e){}}")
    page.add_init_script(INSTRUMENT)
    page.goto(BASE + path, wait_until='load')
    page.wait_for_timeout(3200)
    return ctx, page


def member_run(browser, width, height):
    rec = {'width': width, 'height': height, 'role': 'member',
           'user_id': META['member_identity'], 'path': '/web/#/shop'}
    mobile = True
    ctx, page = open_page(browser, width=width, height=height,
                          init_data=META['init_data_member'],
                          mobile=mobile, path='/web/#/shop')
    try:
        rec['storefront'] = J(page, JS_STOREFRONT)
        rec['bootApi'] = api(page)
        rec['bootToasts'] = toasts(page)
        rec['bootShopNon200'] = [c for c in shop_calls(rec['bootApi'])
                                 if c.get('status') != 200]
        shot(page, f'pw-member-{width}-storefront.png')

        # ---- Avatar modal ----
        page.locator('[data-shop-product="avatar"]').first.click()
        page.wait_for_timeout(700)
        rec['avatar_modal'] = J(page, JS_MODAL)
        shot(page, f'pw-member-{width}-avatar-modal.png')
        # press confirmation while disabled (must not write)
        page.locator('[data-shop-checkout] [data-shop-confirm]').first.click(force=True)
        page.wait_for_timeout(600)
        rec['after_disabled_confirm'] = {
            'modal': J(page, JS_MODAL),
            'shopWrites': [c for c in shop_calls(api(page))
                           if c.get('status') not in (200, None)],
        }
        # Escape by real keyboard event
        page.keyboard.press('Escape')
        page.wait_for_timeout(600)
        rec['after_esc_open'] = J(page, "!!document.querySelector('[data-shop-checkout]')")
        # X close (if Escape failed, use the X)
        if rec['after_esc_open']:
            page.locator('[data-shop-checkout] .shop-modal__close').first.click()
            page.wait_for_timeout(500)
        rec['after_x_open'] = J(page, "!!document.querySelector('[data-shop-checkout]')")
        # backdrop
        page.locator('[data-shop-product="avatar"]').first.click()
        page.wait_for_timeout(500)
        page.mouse.click(3, 3)
        page.wait_for_timeout(500)
        rec['after_overlay_open'] = J(page, "!!document.querySelector('[data-shop-checkout]')")
        # cancel
        page.locator('[data-shop-product="avatar"]').first.click()
        page.wait_for_timeout(500)
        page.locator('[data-shop-checkout] .shop-modal__foot button').filter(
            has_text='Отмена').first.click()
        page.wait_for_timeout(500)
        rec['after_cancel_open'] = J(page, "!!document.querySelector('[data-shop-checkout]')")

        # ---- Task (free) modal ----
        page.locator('[data-shop-product="task"]').first.click()
        page.wait_for_timeout(600)
        rec['task_modal'] = J(page, JS_MODAL)
        shot(page, f'pw-member-{width}-task-modal.png')
        page.locator('[data-shop-checkout] .shop-modal__foot button').filter(
            has_text='Отмена').first.click()
        page.wait_for_timeout(400)
        # ---- Personality (paid) modal ----
        page.locator('[data-shop-product="personality"]').first.click()
        page.wait_for_timeout(600)
        rec['personality_modal'] = J(page, JS_MODAL)
        shot(page, f'pw-member-{width}-personality-modal.png')
        page.locator('[data-shop-checkout] .shop-modal__foot button').filter(
            has_text='Отмена').first.click()
        page.wait_for_timeout(400)

        rec['finalApi'] = api(page)
        rec['finalToasts'] = toasts(page)
        rec['newToasts'] = rec['finalToasts'][len(rec['bootToasts']):]
        rec['shopCalls'] = shop_calls(rec['finalApi'])
        rec['shopNon200'] = [c for c in rec['shopCalls'] if c.get('status') != 200]
        rec['nonShopNon200'] = [c for c in rec['finalApi']
                                if str(c.get('url', '')).startswith('/api/')
                                and not str(c.get('url', '')).startswith('/api/shop')
                                and c.get('status') not in (200, 304)]
        rec['modalOpenFinal'] = J(page, "!!document.querySelector('[data-shop-checkout]')")
        rec['docScrollWidth'] = J(page, 'document.documentElement.scrollWidth')
        rec['innerWidth'] = J(page, 'innerWidth')
        shot(page, f'pw-member-{width}-final.png')
    finally:
        ctx.close()
    return rec


def member_compact_run(browser, width, height):
    rec = {'width': width, 'height': height, 'role': 'member-compact',
           'user_id': META['member_identity'], 'path': '/web/shop'}
    ctx, page = open_page(browser, width=width, height=height,
                          init_data=META['init_data_member'],
                          mobile=True, path='/web/shop')
    try:
        page.wait_for_timeout(1200)
        rec['storefront'] = J(page, JS_STOREFRONT)
        rec['bootApi'] = api(page)
        rec['bootToasts'] = toasts(page)
        rec['compact'] = rec['storefront'].get('compact')
        rec['hasAdminShell'] = J(
            page, "!!document.querySelector('[data-shop-admin]')")
        shot(page, f'pw-member-{width}-compact-storefront.png')
        if rec['storefront']['count']:
            page.locator('[data-shop-product="avatar"]').first.click()
            page.wait_for_timeout(600)
            rec['avatar_modal'] = J(page, JS_MODAL)
            shot(page, f'pw-member-{width}-compact-avatar.png')
            page.keyboard.press('Escape')
            page.wait_for_timeout(500)
            rec['after_esc_open'] = J(
                page, "!!document.querySelector('[data-shop-checkout]')")
            if rec['after_esc_open']:
                page.locator('[data-shop-checkout] .shop-modal__close').first.click()
                page.wait_for_timeout(400)
            rec['after_x_open'] = J(
                page, "!!document.querySelector('[data-shop-checkout]')")
            rec['finalToasts'] = toasts(page)
        rec['finalApi'] = api(page)
        rec['shopNon200'] = [c for c in shop_calls(rec['finalApi'])
                             if c.get('status') != 200]
        rec['docScrollWidth'] = J(page, 'document.documentElement.scrollWidth')
        rec['innerWidth'] = J(page, 'innerWidth')
        shot(page, f'pw-member-{width}-compact-final.png')
    finally:
        ctx.close()
    return rec


TABS = ['products', 'votes', 'history', 'orders', 'actions', 'finance',
        'settings']
TAB_CONTENT = {
    'products': '[data-shop-admin-products]',
    'votes': '[data-shop-admin-votes]',
    'history': '[data-shop-admin-history]',
    'orders': '[data-shop-admin-orders]',
    'actions': '[data-shop-admin-actions]',
    'finance': '[data-shop-admin-finance]',
    'settings': '[data-shop-admin-settings]',
}
JS_TAB = '''(()=>{const box=document.querySelector(%s);
  const active=[...document.querySelectorAll('[data-shop-admin-tab]')]
    .filter(b=>b.getAttribute('aria-selected')==='true')
    .map(b=>b.getAttribute('data-shop-admin-tab'));
  return {contentPresent:!!box,
    text:box?box.innerText.trim().slice(0,5000):'',
    activeTabs:active,
    docScrollWidth:document.documentElement.scrollWidth,
    innerWidth:innerWidth,
    adminError:(document.querySelector('[data-shop-admin-error]')||{}).innerText||'',
    adminNotice:(document.querySelector('[data-shop-admin-notice]')||{}).innerText||'',
    ordersError:(document.querySelector('[data-shop-admin-orders-error]')||{}).innerText||'',
    votesError:(document.querySelector('[data-shop-votes-error]')||{}).innerText||'',
    timersError:(document.querySelector('[data-shop-timers-error]')||{}).innerText||''};})()'''

JS_PRODUCT_ROWS = '''(()=>[...document.querySelectorAll('[data-shop-admin-product]')]
  .map(e=>({key:e.getAttribute('data-shop-admin-product'),
    title:(e.querySelector('.shop-table__title')||{}).innerText||'',
    sub:(e.querySelector('.shop-table__sub')||{}).innerText||'',
    price:(e.querySelector('.shop-table__price')||{}).innerText||'',
    source:(e.querySelector('.shop-table__scope')||{}).innerText||'',
    states:(e.querySelector('.shop-table__states')||{}).innerText||'',
    hasConfigure:!!e.querySelector('button')})))()'''


def owner_run(browser, width=1280, height=900):
    rec = {'width': width, 'height': height, 'role': 'owner',
           'user_id': META['owner_id'], 'path': '/web/#/shop'}
    ctx, page = open_page(browser, width=width, height=height,
                          init_data=META['init_data_owner'],
                          mobile=False, path='/web/#/shop')
    try:
        rec['storefront'] = J(page, JS_STOREFRONT)
        rec['bootApi'] = api(page)
        rec['bootToasts'] = toasts(page)
        shot(page, 'pw-owner-1280-storefront.png')
        page.locator('[data-shop-admin-open]').first.click()
        page.wait_for_timeout(2500)
        rec['adminOpened'] = J(page, "!!document.querySelector('[data-shop-admin]')")
        rec['adminScope'] = J(
            page, "(document.querySelector('[data-shop-admin-scope]')||{}).innerText||''")
        rec['kpis'] = J(
            page, "(document.querySelector('[data-shop-admin-kpis]')||{}).innerText||''")
        shot(page, 'pw-owner-1280-admin-overview.png')
        rec['tabs'] = {}
        for key in TABS:
            page.locator(f'[data-shop-admin-tab="{key}"]').first.click()
            page.wait_for_timeout(2200 if key in ('orders', 'votes', 'history')
                                  else 1100)
            rec['tabs'][key] = J(page, JS_TAB % json.dumps(TAB_CONTENT[key]))
            if key == 'products':
                rec['tabs'][key]['rows'] = J(page, JS_PRODUCT_ROWS)
                shot(page, 'pw-owner-1280-admin-products.png')
            elif key == 'orders':
                rec['tabs'][key]['rows'] = J(
                    page, "[...document.querySelectorAll('[data-shop-admin-order]')].map(e=>e.getAttribute('data-shop-admin-order'))")
                rec['tabs'][key]['empty'] = J(
                    page, "!!document.querySelector('[data-shop-admin-orders] .shop-empty')")
                shot(page, 'pw-owner-1280-admin-orders.png')
            elif key == 'votes':
                rec['tabs'][key]['empty'] = J(
                    page, "!!document.querySelector('[data-shop-votes-empty]')")
                shot(page, 'pw-owner-1280-admin-votes.png')
            elif key == 'settings':
                rec['tabs'][key]['timers'] = J(page, '''(()=>{const ed=document.querySelector('[data-shop-timer-editor]');
                  return {editorPresent:!!ed,
                    editorAction:ed?ed.getAttribute('data-shop-timer-editor'):null,
                    readonly:!!document.querySelector('[data-shop-timers-readonly]'),
                    rows:document.querySelectorAll('[data-shop-timer-row]').length,
                    text:(document.querySelector('[data-shop-admin-settings]')||{}).innerText||''};})()''')
                shot(page, 'pw-owner-1280-admin-settings.png')
            else:
                shot(page, f'pw-owner-1280-admin-{key}.png')

        # ---- Product editor save + reopen (real persistence) ----
        page.locator('[data-shop-admin-tab="products"]').first.click()
        page.wait_for_timeout(900)
        row = page.locator('[data-shop-admin-product="task"]').first
        row.locator('button', has_text='Настроить').first.click()
        page.wait_for_timeout(900)
        editor = {
            'open': J(page, "!!document.querySelector('[data-shop-admin-editor]')"),
            'title': J(page, "(document.querySelector('[data-shop-admin-editor] .shop-modal__title')||{}).innerText||''"),
            'scope': J(page, "(document.querySelector('[data-shop-admin-editor-scope]')||{}).innerText||''"),
            'enabled': J(page, "(document.querySelector('[data-shop-admin-enabled]')||{}).checked"),
            'priceSource': J(page, "(document.querySelector('[data-shop-admin-price-source-text]')||{}).innerText||''"),
        }
        rec['editor_before'] = editor
        shot(page, 'pw-owner-1280-editor-before.png')
        page.locator('[data-shop-admin-editor] label.shop-switch').first.click()
        page.wait_for_timeout(400)
        rec['editor_toggled_off'] = J(
            page, "(document.querySelector('[data-shop-admin-enabled]')||{}).checked")
        save = page.locator('[data-shop-admin-editor] [data-shop-admin-save]').first
        rec['saveDisabled'] = save.is_disabled()
        save.click()
        page.wait_for_timeout(2500)
        rec['after_save'] = {
            'editorOpen': J(page, "!!document.querySelector('[data-shop-admin-editor]')"),
            'notice': J(page, "(document.querySelector('[data-shop-admin-notice]')||{}).innerText||''"),
            'error': J(page, "(document.querySelector('[data-shop-admin-error]')||{}).innerText||''"),
            'rowStates': J(page, '''(()=>{const r=document.querySelector('[data-shop-admin-product="task"]');
              return r?(r.querySelector('.shop-table__states')||{}).innerText||'':null})()'''),
        }
        shot(page, 'pw-owner-1280-editor-after-save.png')
        # reopen and verify the saved disabled state
        page.locator('[data-shop-admin-product="task"] button', has_text='Настроить').first.click()
        page.wait_for_timeout(900)
        rec['editor_reopened'] = {
            'open': J(page, "!!document.querySelector('[data-shop-admin-editor]')"),
            'enabled': J(page, "(document.querySelector('[data-shop-admin-enabled]')||{}).checked"),
            'title': J(page, "(document.querySelector('[data-shop-admin-editor] .shop-modal__title')||{}).innerText||''"),
        }
        shot(page, 'pw-owner-1280-editor-reopened.png')
        # restore: toggle back on and save
        page.locator('[data-shop-admin-editor] label.shop-switch').first.click()
        page.wait_for_timeout(400)
        page.locator('[data-shop-admin-editor] [data-shop-admin-save]').first.click()
        page.wait_for_timeout(2300)
        rec['after_restore'] = {
            'notice': J(page, "(document.querySelector('[data-shop-admin-notice]')||{}).innerText||''"),
            'error': J(page, "(document.querySelector('[data-shop-admin-error]')||{}).innerText||''"),
            'rowStates': J(page, '''(()=>{const r=document.querySelector('[data-shop-admin-product="task"]');
              return r?(r.querySelector('.shop-table__states')||{}).innerText||'':null})()'''),
        }

        rec['finalApi'] = api(page)
        rec['finalToasts'] = toasts(page)
        rec['newToasts'] = rec['finalToasts'][len(rec['bootToasts']):]
        rec['shopCalls'] = shop_calls(rec['finalApi'])
        rec['shopNon200'] = [c for c in rec['shopCalls'] if c.get('status') != 200]
        rec['nonShopNon200'] = [c for c in rec['finalApi']
                                if str(c.get('url', '')).startswith('/api/')
                                and not str(c.get('url', '')).startswith('/api/shop')
                                and c.get('status') not in (200, 304)]
        rec['docScrollWidth'] = J(page, 'document.documentElement.scrollWidth')
        rec['innerWidth'] = J(page, 'innerWidth')
        shot(page, 'pw-owner-1280-final.png')
    finally:
        ctx.close()
    return rec


def main() -> int:
    results = {'candidate': META['candidate'],
               'candidate_tree': META['candidate_tree'],
               'code_commit': META['code_commit'],
               'code_tree': META['code_tree'],
               'base': BASE, 'member_runs': [], 'compact_runs': [],
               'owner': None}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for w, h in ((390, 844), (320, 720)):
            results['member_runs'].append(member_run(browser, w, h))
            results['compact_runs'].append(member_compact_run(browser, w, h))
        results['owner'] = owner_run(browser)
        browser.close()
    (E / 'json' / 'playwright-run.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')

    summary = {
        'member': [{
            'w': r['width'],
            'cards': r['storefront']['count'],
            'keys': [c['key'] for c in r['storefront']['cards']],
            'prices': {c['key']: c['price'] for c in r['storefront']['cards']},
            'bootToasts': [t['text'] for t in r['bootToasts']],
            'shopNon200': r['shopNon200'],
            'overflow': (r['docScrollWidth'] or 0) > (r['innerWidth'] or 0),
            'avatarConfirmDisabled': (r['avatar_modal'] or {}).get('confirmDisabled'),
            'avatarFileInput': (r['avatar_modal'] or {}).get('fileInput'),
            'afterEscOpen': r['after_esc_open'],
            'afterXOpen': r['after_x_open'],
            'afterOverlayOpen': r['after_overlay_open'],
            'afterCancelOpen': r['after_cancel_open'],
            'task': (r['task_modal'] or {}).get('summary'),
            'personality': (r['personality_modal'] or {}).get('summary'),
            'newToasts': [t['text'] for t in r['newToasts']],
            'nonShopNon200': r['nonShopNon200'],
        } for r in results['member_runs']],
        'compact': [{
            'w': r['width'], 'cards': r['storefront']['count'],
            'compact': r.get('compact'), 'hasAdminShell': r.get('hasAdminShell'),
            'bootToasts': [t['text'] for t in r['bootToasts']],
            'shopNon200': r['shopNon200'],
            'overflow': (r['docScrollWidth'] or 0) > (r['innerWidth'] or 0),
            'afterEscOpen': r.get('after_esc_open'),
            'afterXOpen': r.get('after_x_open'),
        } for r in results['compact_runs']],
        'owner': {
            'adminOpened': results['owner']['adminOpened'],
            'kpis': results['owner']['kpis'],
            'tabs': {k: {'content': v['contentPresent'],
                         'active': v['activeTabs'],
                         'error': v.get('adminError') or v.get('ordersError') or v.get('votesError') or v.get('timersError'),
                         'overflow': (v['docScrollWidth'] or 0) > (v['innerWidth'] or 0)}
                     for k, v in results['owner']['tabs'].items()},
            'products': [(r['key'], r['price'], r['states']) for r in
                         results['owner']['tabs']['products'].get('rows', [])],
            'ordersEmpty': results['owner']['tabs']['orders'].get('empty'),
            'votesEmpty': results['owner']['tabs']['votes'].get('empty'),
            'settingsTimers': results['owner']['tabs']['settings'].get('timers'),
            'editorBefore': results['owner']['editor_before'],
            'toggledOff': results['owner']['editor_toggled_off'],
            'saveDisabled': results['owner']['saveDisabled'],
            'afterSave': results['owner']['after_save'],
            'editorReopened': results['owner']['editor_reopened'],
            'afterRestore': results['owner']['after_restore'],
            'bootToasts': [t['text'] for t in results['owner']['bootToasts']],
            'newToasts': [t['text'] for t in results['owner']['newToasts']],
            'shopNon200': results['owner']['shopNon200'],
            'nonShopNon200': results['owner']['nonShopNon200'],
            'overflow': (results['owner']['docScrollWidth'] or 0) > (results['owner']['innerWidth'] or 0),
        },
    }
    (E / 'json' / 'playwright-summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print('PLAYWRIGHT_DONE')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
