#!/usr/bin/env python3
"""Supplementary owner admin 320 check (candidate's 320 admin status fix)."""
import json
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

E = Path(__file__).resolve().parents[1]
META = json.load(open(sys.argv[1], encoding='utf-8'))
BASE = 'http://127.0.0.1:' + str(META['port'])
CHAT = str(META['chat_id'])
INSTR = r'''(function(){if(window.__exInstr)return;window.__exInstr=true;window.__toastLog=[];
try{var seen=new WeakSet();var obs=new MutationObserver(function(){document.querySelectorAll('.toast').forEach(function(n){
if(seen.has(n))return;seen.add(n);window.__toastLog.push({ms:Date.now(),text:(n.innerText||'').trim(),cls:String(n.className||'')});});});
var start=function(){obs.observe(document.documentElement,{childList:true,subtree:true});};
if(document.documentElement)start();else document.addEventListener('DOMContentLoaded',start);}catch(e){}})();'''

TABS = ['products', 'votes', 'history', 'orders', 'actions', 'finance', 'settings']
CONTENT = {
    'products': '[data-shop-admin-products]', 'votes': '[data-shop-admin-votes]',
    'history': '[data-shop-admin-history]', 'orders': '[data-shop-admin-orders]',
    'actions': '[data-shop-admin-actions]', 'finance': '[data-shop-admin-finance]',
    'settings': '[data-shop-admin-settings]',
}

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={'width': 320, 'height': 720},
                        device_scale_factor=1, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    page.add_init_script("if(location.origin===" + json.dumps(BASE) + "){try{sessionStorage.setItem('adminbot.initData'," + json.dumps(META['init_data_owner']) + ");localStorage.setItem('adminbot.active_chat_id'," + json.dumps(CHAT) + ");}catch(e){}}")
    page.add_init_script(INSTR)
    page.goto(BASE + '/web/#/shop', wait_until='load')
    page.wait_for_timeout(3200)
    rec = {'width': 320, 'height': 720, 'tabs': {}, 'bootToasts': [],
           'candidate': META['candidate'], 'candidate_tree': META['candidate_tree'],
           'code_commit': META['code_commit']}
    page.screenshot(path=str(E / 'png' / 'pw-owner-320-storefront.png'))
    page.locator('[data-shop-admin-open]').first.click()
    page.wait_for_timeout(2500)
    rec['adminOpened'] = page.evaluate("!!document.querySelector('[data-shop-admin]')")
    rec['adminScope'] = page.evaluate("(document.querySelector('[data-shop-admin-scope]')||{}).innerText||''")
    for key in TABS:
        page.locator(f'[data-shop-admin-tab="{key}"]').first.click()
        page.wait_for_timeout(1600 if key in ('orders', 'votes', 'history') else 900)
        rec['tabs'][key] = page.evaluate('''(()=>{const box=document.querySelector(%s);
          const active=[...document.querySelectorAll('[data-shop-admin-tab]')].filter(b=>b.getAttribute('aria-selected')==='true').map(b=>b.getAttribute('data-shop-admin-tab'));
          return {contentPresent:!!box, activeTabs:active,
            docScrollWidth:document.documentElement.scrollWidth, innerWidth:innerWidth,
            bodyScrollWidth:document.body.scrollWidth,
            adminError:(document.querySelector('[data-shop-admin-error]')||{}).innerText||'',
            adminNotice:(document.querySelector('[data-shop-admin-notice]')||{}).innerText||'',
            ordersError:(document.querySelector('[data-shop-admin-orders-error]')||{}).innerText||'',
            votesError:(document.querySelector('[data-shop-votes-error]')||{}).innerText||'',
            timersError:(document.querySelector('[data-shop-timers-error]')||{}).innerText||''};})()''' % json.dumps(CONTENT[key]))
        page.screenshot(path=str(E / 'png' / f'pw-owner-320-admin-{key}.png'))
    rec['toasts'] = page.evaluate("(window.__toastLog||[]).map(x=>x.text)")
    rec['statusRow'] = page.evaluate('''(()=>{const s=document.querySelector('[data-shop-admin-settings]');
      if(!s)return null; const rows=[...s.querySelectorAll('.shop-kv__row')].map(r=>({text:r.innerText,w:r.scrollWidth,cw:r.clientWidth}));
      return {scrollWidth:s.scrollWidth, clientWidth:s.clientWidth, rows:rows.slice(0,4)};})()''')
    ctx.close(); b.close()

(E / 'json' / 'playwright-owner-320.json').write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(rec, ensure_ascii=False, indent=2))
