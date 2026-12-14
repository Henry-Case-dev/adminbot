#!/usr/bin/env python3
# EXECUTED VIA BROWSER-USE browser_exec (independent driver, not Playwright).
# SHOP-CHECKOUT-ESCAPE-FIX-01 independent re-run on candidate 0b9a2004.
# Both entry points, 360/390/1280. Evidence only.
import os, json, time, traceback
from pathlib import Path

os.environ['BH_OWNER'] = 'shop347escape'
META = '/scratch/shop-checkout-escape-fix-347/run/executor_meta.json'
E = Path('/scratch/shop-checkout-escape-fix-347/wt/evidence/shop-checkout-escape-fix-347/independent')
m = json.load(open(META))
BASE = 'http://127.0.0.1:47962'
CHAT = str(m['chat_id'])
INIT = m['init_data_member']
rec = {
    'task': 'SHOP-CHECKOUT-ESCAPE-FIX-01 independent Browser Use re-run',
    'driver': 'browser-use',
    'fix_commit': 'ec74be9dba162c6e4adab0d2d8b2d309e8238bbd',
    'fix_tree': m.get('fix_tree'),
    'candidate': m['candidate'],
    'candidate_tree': m['candidate_tree'],
    'base_release': 'e190000bc0ab459788bec7780d1e787c75f63ad5',
    'base': BASE,
    'runs': [],
}

INSTRUMENT = r'''
(function(){
  if(window.__exInstr) return; window.__exInstr=true;
  window.__apiLog=[]; window.__toastLog=[]; window.__jsErrors=[];
  try{
    window.addEventListener('error', function(e){
      window.__jsErrors.push({kind:'error',message:String((e&&e.message)||''),
        source:String((e&&e.filename)||''),line:(e&&e.lineno)||0});
    });
    window.addEventListener('unhandledrejection', function(e){
      window.__jsErrors.push({kind:'unhandledrejection',
        message:String((e&&e.reason&&(e.reason.message||e.reason))||'')});
    });
  }catch(e){}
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
        window.__toastLog.push({ms:Date.now(),text:(n.innerText||'').trim(),
          cls:String(n.className||'')});
      });
    });
    var start=function(){obs.observe(document.documentElement,{childList:true,subtree:true});};
    if(document.documentElement)start();
    else document.addEventListener('DOMContentLoaded',start);
  }catch(e){}
})();
'''


def note(msg):
    (E / 'logs' / 'bu-escape.log').open('a').write(str(msg) + '\n')


def shot(name):
    capture_screenshot(str(E / 'bu' / 'png' / name))
    note('SHOT ' + name)


def J(expr):
    return js(expr)


def find_xy(sel, text=None, idx=0):
    expr = ('(()=>{let a=[...document.querySelectorAll(%s)].filter(e=>{'
            'const r=e.getBoundingClientRect();return r.width>0&&r.height>0});'
            % json.dumps(sel))
    if text is not None:
        expr += ('a=a.filter(e=>e.innerText.trim()===%s);' % json.dumps(text))
    expr += ('const e=a[%d];if(!e)return null;'
             'e.scrollIntoView({block:"center",inline:"center"});'
             'const r=e.getBoundingClientRect();'
             'return [r.x+r.width/2,r.y+r.height/2,r.width,r.height]})()' % idx)
    return J(expr)


def click(sel, label, text=None, idx=0, wait=0.6):
    time.sleep(0.25)
    pos = find_xy(sel, text=text, idx=idx)
    if not pos:
        note('CLICK-MISS ' + label)
        return False
    x, y, w, h = pos
    click_at_xy(x, y)
    note('CLICK %s at=(%.1f,%.1f)' % (label, x, y))
    time.sleep(wait)
    return True


def press_escape():
    cdp('Input.dispatchKeyEvent', type='keyDown', key='Escape',
        code='Escape', windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)
    cdp('Input.dispatchKeyEvent', type='keyUp', key='Escape',
        code='Escape', windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)


def press_escape_twice():
    cdp('Input.dispatchKeyEvent', type='keyDown', key='Escape',
        code='Escape', windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)
    cdp('Input.dispatchKeyEvent', type='keyUp', key='Escape',
        code='Escape', windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)
    cdp('Input.dispatchKeyEvent', type='keyDown', key='Escape',
        code='Escape', windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)
    cdp('Input.dispatchKeyEvent', type='keyUp', key='Escape',
        code='Escape', windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)


def state():
    return J('''(()=>({
      open:!!document.querySelector('[data-shop-checkout]'),
      cards:document.querySelectorAll('[data-shop-product]').length,
      compact:!!document.querySelector('[data-shop-page]'),
      adminShell:!!document.querySelector('[data-shop-admin]'),
      docScrollWidth:document.documentElement.scrollWidth,
      bodyScrollWidth:document.body.scrollWidth,
      innerWidth:innerWidth,
      shopError:(document.querySelector('[data-shop-error]')||{}).innerText||'',
      shopNotice:(document.querySelector('[data-shop-notice]')||{}).innerText||'',
      pathname:location.pathname, hash:location.hash
    }))()''')


def api():
    return J("(window.__apiLog||[]).map(x=>Object.assign({},x))")


def toasts():
    return J("(window.__toastLog||[]).map(x=>Object.assign({},x))")


def js_errors():
    return J("(window.__jsErrors||[]).map(x=>Object.assign({},x))")


def shop_calls(calls):
    return [c for c in calls if str(c.get('url', '')).startswith('/api/shop')]


def cancel_count():
    return len([c for c in shop_calls(api())
                if str(c.get('url', '')).rstrip('/').endswith('/api/shop/cancel')])


def open_checkout():
    click('[data-shop-product="avatar"]', 'open-avatar', wait=0.7)
    try:
        return J("!!document.querySelector('[data-shop-checkout]')")
    except Exception:
        return False


def closed(ms=700):
    time.sleep(ms / 1000.0)
    return not J("!!document.querySelector('[data-shop-checkout]')")


def close_if_open():
    if J("!!document.querySelector('[data-shop-checkout]')"):
        click('[data-shop-checkout] .shop-modal__close', 'force-x', wait=0.4)


def run(surface, width, height):
    path = '/web/#/shop' if surface == 'main' else '/web/shop'
    r = {'surface': surface, 'path': path, 'width': width, 'height': height,
         'role': 'member', 'user_id': m['member_identity'], 'checks': {}}
    tab = new_tab('about:blank')
    try:
        cdp('Emulation.setDeviceMetricsOverride', width=width, height=height,
            deviceScaleFactor=1, mobile=(surface == 'compact' or width < 1280))
        script = ('if(location.origin==' + json.dumps(BASE) + '){try{'
                  'sessionStorage.setItem("adminbot.initData",' + json.dumps(INIT) + ');'
                  'localStorage.setItem("adminbot.active_chat_id",' + json.dumps(CHAT) + ');'
                  '}catch(e){}}')
        cdp('Page.addScriptToEvaluateOnNewDocument', source=script)
        cdp('Page.addScriptToEvaluateOnNewDocument', source=INSTRUMENT)
        goto_url(BASE + path)
        wait_for_load()
        time.sleep(3.0)
        r['state_initial'] = state()
        r['cards'] = r['state_initial']['cards']
        r['compact'] = r['state_initial']['compact']
        r['adminShell'] = r['state_initial']['adminShell']
        shot('bu-%s-%d-storefront.png' % (surface, width))

        # 1. Escape.
        r['checks']['esc_modal_before'] = open_checkout()
        c0 = cancel_count()
        shot('bu-%s-%d-esc-before.png' % (surface, width))
        press_escape()
        r['checks']['esc_closed'] = closed()
        r['checks']['esc_cancel_calls_delta'] = cancel_count() - c0
        shot('bu-%s-%d-esc-after.png' % (surface, width))
        close_if_open()

        # 2. X.
        r['checks']['x_modal_before'] = open_checkout()
        click('[data-shop-checkout] .shop-modal__close', 'x-close', wait=0.2)
        r['checks']['x_closed'] = closed()
        close_if_open()

        # 3. Backdrop (real coordinate click at 3,3 on the full-screen overlay).
        r['checks']['overlay_modal_before'] = open_checkout()
        click_at_xy(3, 3)
        r['checks']['overlay_closed'] = closed()
        close_if_open()

        # 4. «Отмена».
        r['checks']['cancel_modal_before'] = open_checkout()
        click('[data-shop-checkout] .shop-modal__foot button', 'cancel',
              text='Отмена', wait=0.2)
        r['checks']['cancel_closed'] = closed()
        close_if_open()

        # 5. Double Escape.
        r['checks']['double_esc_modal_before'] = open_checkout()
        c1 = cancel_count()
        press_escape_twice()
        r['checks']['double_esc_closed'] = closed(ms=900)
        r['checks']['double_esc_cancel_calls_delta'] = cancel_count() - c1
        close_if_open()

        # 6. Escape with no modal.
        press_escape()
        time.sleep(0.4)
        s = state()
        r['checks']['esc_without_modal_keeps_storefront'] = (
            not s['open'] and s['cards'] > 0)
        r['state_final'] = s
        r['shopCalls'] = shop_calls(api())
        r['shopNon200'] = [c for c in r['shopCalls']
                           if c.get('status') != 200]
        r['shopAborts'] = [c for c in r['shopCalls']
                           if c.get('status') == 'ERR'
                           and c.get('err') == 'AbortError']
        r['toasts'] = toasts()
        r['jsErrors'] = js_errors()
        shot('bu-%s-%d-final.png' % (surface, width))
    except Exception:
        r['traceback'] = traceback.format_exc()
        note('TRACEBACK ' + r['traceback'])
        try:
            shot('bu-%s-%d-FAILURE.png' % (surface, width))
        except Exception:
            pass
    finally:
        close_tab(tab)

    checks = r.get('checks', {})
    required = (
        'esc_modal_before', 'esc_closed',
        'x_modal_before', 'x_closed',
        'overlay_modal_before', 'overlay_closed',
        'cancel_modal_before', 'cancel_closed',
        'double_esc_modal_before', 'double_esc_closed',
        'esc_without_modal_keeps_storefront',
    )
    s = r.get('state_final') or {}
    r['ok'] = (
        all(bool(checks.get(k)) for k in required)
        and not r.get('shopNon200')
        and not r.get('toasts')
        and not r.get('jsErrors')
        and not r.get('traceback')
        and int(s.get('docScrollWidth') or 0) <= int(s.get('innerWidth') or 0)
        and checks.get('esc_cancel_calls_delta') == 0
        and checks.get('double_esc_cancel_calls_delta') == 0
    )
    return r


for surface in ('main', 'compact'):
    for width, height in ((360, 800), (390, 844), (1280, 900)):
        rec['runs'].append(run(surface, width, height))

rec['all_ok'] = all(r.get('ok') for r in rec['runs'])
(E / 'bu' / 'json' / 'bu-escape.json').write_text(
    json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')
print('BU_ESCAPE_DONE', json.dumps({
    'all_ok': rec['all_ok'],
    'runs': [{
        'surface': r['surface'], 'width': r['width'], 'ok': r.get('ok'),
        'esc': r.get('checks', {}).get('esc_closed'),
        'x': r.get('checks', {}).get('x_closed'),
        'backdrop': r.get('checks', {}).get('overlay_closed'),
        'cancel': r.get('checks', {}).get('cancel_closed'),
        'double_esc': r.get('checks', {}).get('double_esc_closed'),
        'esc_noop': r.get('checks', {}).get('esc_without_modal_keeps_storefront'),
        'shopNon200': r.get('shopNon200'),
        'toasts': r.get('toasts'),
        'jsErrors': r.get('jsErrors'),
        'overflow': (r.get('state_final') or {}).get('docScrollWidth', 0) > (r.get('state_final') or {}).get('innerWidth', 0),
        'traceback': bool(r.get('traceback')),
    } for r in rec['runs']],
}, ensure_ascii=False))
