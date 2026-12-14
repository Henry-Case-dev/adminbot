#!/usr/bin/env python3
# EXECUTED VIA BROWSER-USE browser_exec (independent driver, not Playwright).
# SHOP-EXACT70-WEB-BU-01 r347 — independent Browser Use run, member role.
# Evidence only. Records every click, screenshot, toast and /api status.
import os, json, time, traceback
from pathlib import Path

os.environ['BH_OWNER'] = 'shop347'
META = '/scratch/shop-exact70-web-bu-347/run/executor_meta.json'
E = Path('/workspace/adminbot/evidence/shop-exact70-web-bu-347')
m = json.load(open(META))
BASE = 'http://127.0.0.1:47951'
CHAT = str(m['chat_id'])
INIT = m['init_data_member']
rec = {'role': 'member', 'user_id': m['member_identity'], 'chat_id': CHAT,
       'base': BASE, 'candidate': m['candidate'], 'candidate_tree': m['candidate_tree'],
       'code_commit': m['code_commit'], 'driver': 'browser-use',
       'clicks': [], 'runs': []}


def note(msg):
    (E / 'logs' / 'bu-member-run.log').open('a').write(str(msg) + '\n')


def shot(name):
    p = str(E / 'png' / name)
    capture_screenshot(p)
    note('SHOT ' + name)
    return name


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


def click(sel, label, text=None, idx=0):
    time.sleep(0.3)
    pos = find_xy(sel, text=text, idx=idx)
    if not pos:
        rec['clicks'].append({'label': label, 'selector': sel,
                              'text': text, 'found': False})
        note('CLICK-MISS ' + label)
        return False
    x, y, w, h = pos
    click_at_xy(x, y)
    rec['clicks'].append({'label': label, 'selector': sel, 'text': text,
                          'found': True, 'x': x, 'y': y, 'w': w, 'h': h})
    note('CLICK %s sel=%s text=%s at=(%.1f,%.1f)' % (label, sel, text, x, y))
    time.sleep(0.7)
    return True


def press_escape():
    try:
        cdp('Input.dispatchKeyEvent', type='keyDown', key='Escape',
            code='Escape', windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)
        cdp('Input.dispatchKeyEvent', type='keyUp', key='Escape',
            code='Escape', windowsVirtualKeyCode=27, nativeVirtualKeyCode=27)
        note('KEY Escape via CDP')
        return True
    except Exception as exc:
        note('KEY Escape CDP failed: %s' % exc)
        return False


INSTRUMENT = r'''
(function(){
  if(window.__exInstr) return; window.__exInstr=true;
  window.__apiLog=[]; window.__toastLog=[];
  try{
    var of=window.fetch;
    window.fetch=function(input,init){
      var url=(typeof input==='string')?input:((input&&input.url)||'');
      var t0=Date.now();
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


def modal_state():
    return J('''(()=>{const m=document.querySelector('[data-shop-checkout]');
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
        modalScrollWidth:m.scrollWidth,
        innerWidth:innerWidth};})()''')


def storefront_state():
    return J('''(()=>{const cards=[...document.querySelectorAll('[data-shop-product]')]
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
      return {cards:cards, count:cards.length,
        innerWidth:innerWidth,
        docScrollWidth:document.documentElement.scrollWidth,
        bodyScrollWidth:document.body.scrollWidth,
        shopError:(document.querySelector('[data-shop-error]')||{}).innerText||'',
        shopNotice:(document.querySelector('[data-shop-notice]')||{}).innerText||'',
        compact:!!document.querySelector('[data-shop-page]'),
        adminOpenBtn:!!document.querySelector('[data-shop-admin-open]')};})()''')


def api_log():
    return J("(window.__apiLog||[]).map(x=>Object.assign({},x))")


def toast_log():
    return J("(window.__toastLog||[]).map(x=>Object.assign({},x))")


def attribute_toasts(toasts, calls):
    out = []
    for t in toasts or []:
        near = [c for c in calls if isinstance(c.get('ms'), int)
                and 0 <= t['ms'] - c['ms'] <= 2500
                and (c.get('status') in (401, 403, 500, 503)
                     or c.get('status') == 'ERR')]
        out.append({'toast': t, 'candidate_calls': near[-3:]})
    return out


def run_width(w, h, path, tag):
    r = {'width': w, 'height': h, 'path': path, 'tag': tag}
    tab = new_tab('about:blank')
    try:
        cdp('Emulation.setDeviceMetricsOverride', width=w, height=h,
            deviceScaleFactor=1, mobile=(w < 500))
        script = ('if(location.origin==' + json.dumps(BASE) + '){try{'
                  'sessionStorage.setItem("adminbot.initData",' + json.dumps(INIT) + ');'
                  'localStorage.setItem("adminbot.active_chat_id",' + json.dumps(CHAT) + ');'
                  '}catch(e){}}')
        cdp('Page.addScriptToEvaluateOnNewDocument', source=script)
        cdp('Page.addScriptToEvaluateOnNewDocument', source=INSTRUMENT)
        goto_url(BASE + path)
        wait_for_load()
        time.sleep(3.0)
        sf = storefront_state()
        r['storefront'] = sf
        r['bootApi'] = api_log()
        boot_toasts = toast_log()
        r['bootToasts'] = boot_toasts
        r['bootToastAttribution'] = attribute_toasts(boot_toasts, r['bootApi'])
        r['bootShopNon200'] = [c for c in r['bootApi']
                               if str(c.get('url', '')).startswith('/api/shop')
                               and c.get('status') != 200]
        shot('bu-member-%d-%s-storefront.png' % (w, tag))
        note('STOREFRONT %d %s %s' % (w, tag, json.dumps(sf, ensure_ascii=False)[:1500]))

        if not sf['count']:
            r['no_cards'] = True
            return r

        # avatar modal
        click('[data-shop-product="avatar"]', 'member-avatar-card-' + tag)
        time.sleep(0.7)
        r['avatar_modal'] = modal_state()
        shot('bu-member-%d-%s-avatar.png' % (w, tag))
        click('[data-shop-checkout] [data-shop-confirm]',
              'avatar-confirm-disabled-' + tag)
        time.sleep(0.6)
        r['avatar_after_confirm'] = {
            'modal': modal_state(),
            'shopCalls': [c for c in api_log()
                          if '/api/shop/' in str(c.get('url', ''))],
        }
        # Escape (real CDP key)
        press_escape()
        time.sleep(0.6)
        r['after_esc_open'] = J(
            "!!document.querySelector('[data-shop-checkout]')")
        if r['after_esc_open']:
            click('[data-shop-checkout] .shop-modal__close',
                  'avatar-x-close-' + tag)
            time.sleep(0.5)
        r['after_x_open'] = J(
            "!!document.querySelector('[data-shop-checkout]')")
        # backdrop
        click('[data-shop-product="avatar"]', 'member-avatar-reopen-' + tag)
        time.sleep(0.5)
        J("(()=>{const m=document.querySelector('[data-shop-checkout]');"
          "if(m)m.click();return true})()")
        time.sleep(0.5)
        r['after_overlay_open'] = J(
            "!!document.querySelector('[data-shop-checkout]')")
        # cancel
        click('[data-shop-product="avatar"]', 'member-avatar-reopen2-' + tag)
        time.sleep(0.5)
        click('[data-shop-checkout] .shop-modal__foot button',
              'avatar-cancel-' + tag, text='Отмена')
        time.sleep(0.5)
        r['after_cancel_open'] = J(
            "!!document.querySelector('[data-shop-checkout]')")

        # task free checkout semantics
        click('[data-shop-product="task"]', 'member-task-card-' + tag)
        time.sleep(0.7)
        r['task_modal'] = modal_state()
        shot('bu-member-%d-%s-task.png' % (w, tag))
        click('[data-shop-checkout] .shop-modal__foot button',
              'task-cancel-' + tag, text='Отмена')
        time.sleep(0.5)

        # personality paid checkout semantics
        click('[data-shop-product="personality"]', 'member-personality-card-' + tag)
        time.sleep(0.7)
        r['personality_modal'] = modal_state()
        shot('bu-member-%d-%s-personality.png' % (w, tag))
        click('[data-shop-checkout] .shop-modal__foot button',
              'personality-cancel-' + tag, text='Отмена')
        time.sleep(0.6)

        final_toasts = toast_log()
        r['final'] = {
            'toastsNow': J("(document.querySelector('.toast-wrap')||{}).innerText||''"),
            'shopError': J("(document.querySelector('[data-shop-error]')||{}).innerText||''"),
            'shopNotice': J("(document.querySelector('[data-shop-notice]')||{}).innerText||''"),
            'apiLog': api_log(),
            'toastLog': final_toasts,
            'newToastsAfterBoot': final_toasts[len(boot_toasts):],
            'modalOpen': J("!!document.querySelector('[data-shop-checkout]')"),
            'docScrollWidth': J('document.documentElement.scrollWidth'),
            'innerWidth': J('innerWidth'),
        }
        r['shopCalls'] = [c for c in r['final']['apiLog']
                          if '/api/shop/' in str(c.get('url', ''))]
        r['shopNon200'] = [c for c in r['shopCalls']
                           if c.get('status') != 200]
        shot('bu-member-%d-%s-final.png' % (w, tag))
    except Exception:
        r['traceback'] = traceback.format_exc()
        note('TRACEBACK ' + r['traceback'])
        try:
            shot('bu-member-%d-%s-FAILURE.png' % (w, tag))
        except Exception:
            pass
    finally:
        close_tab(tab)
    return r


for w, h in ((390, 844), (320, 720)):
    rec['runs'].append(run_width(w, h, '/web/#/shop', 'main'))
    rec['runs'].append(run_width(w, h, '/web/shop', 'compact'))

(E / 'json' / 'bu-member-run.json').write_text(
    json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')
print('BU_MEMBER_DONE', json.dumps(
    [{'w': r['width'], 'tag': r['tag'],
      'cards': len(r.get('storefront', {}).get('cards', [])),
      'prices': {c['key']: c['price'] for c in r.get('storefront', {}).get('cards', [])},
      'compact': (r.get('storefront') or {}).get('compact'),
      'overflow': ((r.get('storefront') or {}).get('docScrollWidth') or 0) > ((r.get('storefront') or {}).get('innerWidth') or 0),
      'bootToasts': [t['text'] for t in (r.get('bootToasts') or [])],
      'bootShopNon200': r.get('bootShopNon200'),
      'avatarConfirmDisabled': (r.get('avatar_modal') or {}).get('confirmDisabled'),
      'avatarFileInput': (r.get('avatar_modal') or {}).get('fileInput'),
      'escClosed': r.get('after_esc_open') is False,
      'xClosed': r.get('after_x_open') is False,
      'overlayClosed': r.get('after_overlay_open') is False,
      'cancelClosed': r.get('after_cancel_open') is False,
      'task': (r.get('task_modal') or {}).get('summary'),
      'personality': (r.get('personality_modal') or {}).get('summary'),
      'newToasts': [t['text'] for t in ((r.get('final') or {}).get('newToastsAfterBoot') or [])],
      'shopNon200': r.get('shopNon200'),
      'traceback': bool(r.get('traceback'))} for r in rec['runs']],
    ensure_ascii=False))
