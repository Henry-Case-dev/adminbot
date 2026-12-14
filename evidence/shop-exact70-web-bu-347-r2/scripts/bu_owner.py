#!/usr/bin/env python3
# EXECUTED VIA BROWSER-USE browser_exec (independent driver, not Playwright).
# SHOP-EXACT70-WEB-BU-01 r2 — independent Browser Use run, owner role.
import os, json, time, traceback
from pathlib import Path

os.environ['BH_OWNER'] = 'shop347r2'
E = Path('/scratch/worktrees/b09e23f3a1543f6e/SHOP-EXACT70-WEB-BU-01-r2/evidence/shop-exact70-web-bu-347-r2')
META = '/tmp/opencode/shop-exact70-r2/run/executor_meta.json'
m = json.load(open(META))
BASE = 'http://127.0.0.1:' + str(m['port'])
CHAT = str(m['chat_id'])
INIT = m['init_data_owner']
rec = {'role': 'owner', 'user_id': m['owner_id'], 'chat_id': CHAT,
       'base': BASE, 'candidate': m['candidate'], 'candidate_tree': m['candidate_tree'],
       'code_commit': m['code_commit'], 'driver': 'browser-use',
       'viewport': [1280, 900], 'clicks': [], 'tabs': {}}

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


def note(msg):
    (E / 'logs' / 'bu-owner-run.log').open('a').write(str(msg) + '\n')


def shot(name):
    capture_screenshot(str(E / 'png' / name))
    note('SHOT ' + name)


def J(expr):
    return js(expr)


def find_xy(sel, substring=None, idx=0):
    expr = ('(()=>{let a=[...document.querySelectorAll(%s)].filter(e=>{'
            'const r=e.getBoundingClientRect();return r.width>0&&r.height>0});'
            % json.dumps(sel))
    if substring is not None:
        expr += ('a=a.filter(e=>e.innerText.indexOf(%s)>=0);'
                 % json.dumps(substring))
    expr += ('const e=a[%d];if(!e)return null;'
             'e.scrollIntoView({block:"center",inline:"center"});'
             'const r=e.getBoundingClientRect();'
             'return [r.x+r.width/2,r.y+r.height/2,r.width,r.height]})()' % idx)
    return J(expr)


def click(sel, label, substring=None, idx=0, wait=0.8):
    time.sleep(0.3)
    pos = find_xy(sel, substring, idx)
    if not pos:
        rec['clicks'].append({'label': label, 'selector': sel,
                              'substring': substring, 'found': False})
        note('CLICK-MISS ' + label)
        return False
    x, y, w, h = pos
    click_at_xy(x, y)
    rec['clicks'].append({'label': label, 'selector': sel,
                          'substring': substring, 'found': True,
                          'x': x, 'y': y, 'w': w, 'h': h})
    note('CLICK %s sel=%s substr=%s at=(%.1f,%.1f)' % (label, sel, substring,
                                                       x, y))
    time.sleep(wait)
    return True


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
        window.__toastLog.push({ms:Date.now(),
          text:(n.innerText||'').trim(),cls:String(n.className||'')});
      });
    });
    var start=function(){obs.observe(document.documentElement,
      {childList:true,subtree:true});};
    if(document.documentElement)start();
    else document.addEventListener('DOMContentLoaded',start);
  }catch(e){}
})();
'''


def storefront_state():
    return J('''(()=>{
      const cards=[...document.querySelectorAll('[data-shop-product]')]
      .map(e=>({key:e.getAttribute('data-shop-product'),
        title:(e.querySelector('.shop-card__title')||{}).innerText||'',
        price:(e.querySelector('.shop-card__price')||{}).innerText||'',
        tiers:[...e.querySelectorAll('[data-shop-card-tier]')].map(t=>({
          name:(t.querySelector('.shop-card__tier-name')||{}).innerText||'',
          price:(t.querySelector('.shop-card__tier-price')||{}).innerText||''}))}));
      return {cards:cards,count:cards.length,
        docScrollWidth:document.documentElement.scrollWidth,
        innerWidth:innerWidth,
        adminOpenBtn:!!document.querySelector('[data-shop-admin-open]'),
        shopError:(document.querySelector('[data-shop-error]')||{}).innerText||''};})()''')


def tab_state(key):
    sel = TAB_CONTENT[key]
    return J('''(()=>{const box=document.querySelector(%s);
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
             % json.dumps(sel))


def product_rows():
    return J('''(()=>[...document.querySelectorAll('[data-shop-admin-product]')]
      .map(e=>({key:e.getAttribute('data-shop-admin-product'),
        title:(e.querySelector('.shop-table__title')||{}).innerText||'',
        price:(e.querySelector('.shop-table__price')||{}).innerText||'',
        source:(e.querySelector('.shop-table__scope')||{}).innerText||'',
        states:(e.querySelector('.shop-table__states')||{}).innerText||''})))()''')


def kpis():
    return J("(document.querySelector('[data-shop-admin-kpis]')||{}).innerText||''")


def api_log():
    return J("(window.__apiLog||[]).map(x=>Object.assign({},x))")


def toast_log():
    return J("(window.__toastLog||[]).map(x=>Object.assign({},x))")


tab = new_tab('about:blank')
try:
    cdp('Emulation.setDeviceMetricsOverride', width=1280, height=900,
        deviceScaleFactor=1, mobile=False)
    script = ('if(location.origin==' + json.dumps(BASE) + '){try{'
              'sessionStorage.setItem("adminbot.initData",' + json.dumps(INIT) + ');'
              'localStorage.setItem("adminbot.active_chat_id",' + json.dumps(CHAT) + ');'
              '}catch(e){}}')
    cdp('Page.addScriptToEvaluateOnNewDocument', source=script)
    cdp('Page.addScriptToEvaluateOnNewDocument', source=INSTRUMENT)
    goto_url(BASE + '/web/#/shop')
    wait_for_load()
    time.sleep(3.0)
    rec['storefront'] = storefront_state()
    rec['bootApi'] = api_log()
    rec['bootToasts'] = toast_log()
    shot('bu-owner-1280-storefront.png')
    note('STOREFRONT ' + json.dumps(rec['storefront'], ensure_ascii=False))

    click('[data-shop-admin-open]', 'open-admin', wait=2.5)
    rec['adminOpened'] = J("!!document.querySelector('[data-shop-admin]')")
    rec['adminScope'] = J("(document.querySelector('[data-shop-admin-scope]')||{}).innerText||''")
    rec['kpis'] = kpis()
    shot('bu-owner-1280-admin-overview.png')

    for key in TABS:
        ok = click('[data-shop-admin-tab="%s"]' % key, 'tab-' + key,
                   wait=2.2 if key in ('orders', 'votes', 'history') else 1.0)
        rec['tabs'][key] = {'clicked': ok, 'state': tab_state(key)}
        if key == 'products':
            rec['tabs'][key]['rows'] = product_rows()
            shot('bu-owner-1280-admin-products.png')
        elif key == 'orders':
            time.sleep(1.0)
            rec['tabs'][key]['empty'] = J(
                "!!document.querySelector('[data-shop-admin-orders] .shop-empty')")
            rec['tabs'][key]['rows'] = J(
                "[...document.querySelectorAll('[data-shop-admin-order]')].map(e=>e.getAttribute('data-shop-admin-order'))")
            shot('bu-owner-1280-admin-orders.png')
        elif key == 'votes':
            rec['tabs'][key]['empty'] = J(
                "!!document.querySelector('[data-shop-votes-empty]')")
            shot('bu-owner-1280-admin-votes.png')
        elif key == 'settings':
            time.sleep(1.2)
            rec['tabs'][key]['timers'] = J('''(()=>{const ed=document.querySelector('[data-shop-timer-editor]');
              return {editorPresent:!!ed,
                editorAction:ed?ed.getAttribute('data-shop-timer-editor'):null,
                readonly:!!document.querySelector('[data-shop-timers-readonly]'),
                rows:document.querySelectorAll('[data-shop-timer-row]').length};})()''')
            shot('bu-owner-1280-admin-settings.png')
        else:
            shot('bu-owner-1280-admin-%s.png' % key)
        note('TAB %s %s' % (key, json.dumps(rec['tabs'][key]['state'],
                                            ensure_ascii=False)[:900]))

    # ---- editor save + reopen ----
    click('[data-shop-admin-tab="products"]', 'tab-products-again', wait=1.2)
    click('[data-shop-admin-product="task"] button', 'open-task-editor',
          substring='Настроить', wait=1.0)
    rec['editor_before'] = {
        'open': J("!!document.querySelector('[data-shop-admin-editor]')"),
        'title': J("(document.querySelector('[data-shop-admin-editor] .shop-modal__title')||{}).innerText||''"),
        'scope': J("(document.querySelector('[data-shop-admin-editor-scope]')||{}).innerText||''"),
        'enabled': J("(document.querySelector('[data-shop-admin-enabled]')||{}).checked"),
        'priceSource': J("(document.querySelector('[data-shop-admin-price-source-text]')||{}).innerText||''"),
    }
    shot('bu-owner-1280-editor-before.png')
    click('[data-shop-admin-editor] label.shop-switch', 'toggle-task-enabled',
          wait=0.6)
    rec['editor_toggled'] = J(
        "(document.querySelector('[data-shop-admin-enabled]')||{}).checked")
    rec['saveDisabled'] = J(
        "(()=>{const b=document.querySelector('[data-shop-admin-editor] [data-shop-admin-save]');return b?b.disabled:null})()")
    click('[data-shop-admin-editor] [data-shop-admin-save]', 'save-task-editor',
          wait=0.3)
    # wait for the real POST + overview refresh
    time.sleep(3.0)
    rec['after_save'] = {
        'editorOpen': J("!!document.querySelector('[data-shop-admin-editor]')"),
        'notice': J("(document.querySelector('[data-shop-admin-notice]')||{}).innerText||''"),
        'error': J("(document.querySelector('[data-shop-admin-error]')||{}).innerText||''"),
        'rowStates': J('''(()=>{const r=document.querySelector('[data-shop-admin-product="task"]');
          return r?(r.querySelector('.shop-table__states')||{}).innerText||'':null})()'''),
    }
    shot('bu-owner-1280-editor-after-save.png')
    click('[data-shop-admin-product="task"] button', 'reopen-task-editor',
          substring='Настроить', wait=1.0)
    rec['editor_reopened'] = {
        'open': J("!!document.querySelector('[data-shop-admin-editor]')"),
        'enabled': J("(document.querySelector('[data-shop-admin-enabled]')||{}).checked"),
        'title': J("(document.querySelector('[data-shop-admin-editor] .shop-modal__title')||{}).innerText||''"),
    }
    shot('bu-owner-1280-editor-reopened.png')
    click('[data-shop-admin-editor] label.shop-switch', 'restore-task-enabled',
          wait=0.6)
    click('[data-shop-admin-editor] [data-shop-admin-save]', 'save-task-restore',
          wait=0.3)
    time.sleep(2.6)
    rec['after_restore'] = {
        'notice': J("(document.querySelector('[data-shop-admin-notice]')||{}).innerText||''"),
        'error': J("(document.querySelector('[data-shop-admin-error]')||{}).innerText||''"),
        'rowStates': J('''(()=>{const r=document.querySelector('[data-shop-admin-product="task"]');
          return r?(r.querySelector('.shop-table__states')||{}).innerText||'':null})()'''),
    }
    shot('bu-owner-1280-editor-restored.png')

    rec['final'] = {
        'toastsNow': J("(document.querySelector('.toast-wrap')||{}).innerText||''"),
        'toastLog': toast_log(),
        'apiLog': api_log(),
        'docScrollWidth': J('document.documentElement.scrollWidth'),
        'innerWidth': J('innerWidth'),
    }
    rec['shopCalls'] = [c for c in rec['final']['apiLog']
                        if '/api/shop/' in str(c.get('url', ''))]
    rec['shopNon200'] = [c for c in rec['shopCalls'] if c.get('status') != 200]
    rec['nonShopNon200'] = [c for c in rec['final']['apiLog']
                            if str(c.get('url', '')).startswith('/api/')
                            and not str(c.get('url', '')).startswith('/api/shop')
                            and c.get('status') not in (200, 304)]
    shot('bu-owner-1280-final.png')
except Exception:
    rec['traceback'] = traceback.format_exc()
    note('TRACEBACK ' + rec['traceback'])
    try:
        shot('bu-owner-1280-FAILURE.png')
    except Exception:
        pass
finally:
    close_tab(tab)

(E / 'json' / 'bu-owner-run.json').write_text(
    json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')
print('BU_OWNER_DONE', json.dumps({
    'adminOpened': rec.get('adminOpened'),
    'kpis': rec.get('kpis'),
    'tabs': {k: {'content': v['state']['contentPresent'],
                 'active': v['state']['activeTabs'],
                 'error': v['state'].get('adminError') or v['state'].get('ordersError') or v['state'].get('votesError') or v['state'].get('timersError'),
                 'overflow': (v['state']['docScrollWidth'] or 0) > (v['state']['innerWidth'] or 0)}
             for k, v in (rec.get('tabs') or {}).items()},
    'products': [(r['key'], r['price'], r['states']) for r in
                 ((rec.get('tabs') or {}).get('products', {}).get('rows') or [])],
    'ordersEmpty': ((rec.get('tabs') or {}).get('orders', {}) or {}).get('empty'),
    'votesEmpty': ((rec.get('tabs') or {}).get('votes', {}) or {}).get('empty'),
    'timers': ((rec.get('tabs') or {}).get('settings', {}) or {}).get('timers'),
    'editorBefore': rec.get('editor_before'),
    'toggled': rec.get('editor_toggled'),
    'afterSave': rec.get('after_save'),
    'editorReopened': rec.get('editor_reopened'),
    'afterRestore': rec.get('after_restore'),
    'bootToasts': [t['text'] for t in (rec.get('bootToasts') or [])],
    'shopNon200': rec.get('shopNon200'),
    'nonShopNon200': rec.get('nonShopNon200'),
    'traceback': bool(rec.get('traceback')),
}, ensure_ascii=False))
