#!/usr/bin/env python3
# EXECUTED VIA BROWSER-USE browser_exec (independent driver, not Playwright).
# SHOP-EXACT70-WEB-BU-01 r2 — independent Browser Use run, member role.
# Evidence only. Records every click, screenshot, toast and /api status.
# Phase is selected by env SHOP_BU_PHASE: "a" (390/360) or "b" (320/1280).
import os, json, time, traceback
from pathlib import Path

os.environ['BH_OWNER'] = 'shop347r2'
E = Path('/scratch/worktrees/b09e23f3a1543f6e/SHOP-EXACT70-WEB-BU-01-r2/evidence/shop-exact70-web-bu-347-r2')
META = '/tmp/opencode/shop-exact70-r2/run/executor_meta.json'
m = json.load(open(META))
BASE = 'http://127.0.0.1:' + str(m['port'])
CHAT = str(m['chat_id'])
INIT = m['init_data_member']
PHASE = os.environ.get('SHOP_BU_PHASE', 'a')
rec = {'role': 'member', 'user_id': m['member_identity'], 'chat_id': CHAT,
       'base': BASE, 'candidate': m['candidate'], 'candidate_tree': m['candidate_tree'],
       'code_commit': m['code_commit'], 'driver': 'browser-use',
       'phase': PHASE, 'clicks': [], 'runs': []}


def note(msg):
    (E / 'logs' / ('bu-member-run-%s.log' % PHASE)).open('a').write(str(msg) + '\n')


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
  window.__apiLog=[]; window.__toastLog=[]; window.__respLog=[];
  try{
    var of=window.fetch;
    window.fetch=function(input,init){
      var url=(typeof input==='string')?input:((input&&input.url)||'');
      return of.apply(this,arguments).then(function(r){
        try{window.__apiLog.push({ms:Date.now(),url:url,status:r.status});}catch(e){}
        try{
          if(url.indexOf('/api/shop/')===0){
            r.clone().text().then(function(t){
              try{window.__respLog.push({ms:Date.now(),url:url,status:r.status,
                body:String(t).slice(0,4000)});}catch(e){}
            }).catch(function(){});
          }
        }catch(e){}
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


def resp_log():
    return J("(window.__respLog||[]).map(x=>Object.assign({},x))")


def toast_log():
    return J("(window.__toastLog||[]).map(x=>Object.assign({},x))")


def cancel_count():
    return len([c for c in api_log() if c.get('url') == '/api/shop/cancel'])


def attribute_toasts(toasts, calls):
    out = []
    for t in toasts or []:
        near = [c for c in calls if isinstance(c.get('ms'), int)
                and 0 <= t['ms'] - c['ms'] <= 2500
                and (c.get('status') in (401, 403, 500, 503)
                     or c.get('status') == 'ERR')]
        out.append({'toast': t, 'candidate_calls': near[-3:]})
    return out


def wait_closed(timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if not J("!!document.querySelector('[data-shop-checkout]')"):
            return True
        time.sleep(0.15)
    return False


def force_close():
    if J("!!document.querySelector('[data-shop-checkout]')"):
        click('[data-shop-checkout] .shop-modal__close', 'force-x')
        time.sleep(0.4)


def open_avatar(tag):
    got = click('[data-shop-product="avatar"]', 'member-avatar-card-' + tag)
    time.sleep(0.6)
    return got and J("!!document.querySelector('[data-shop-checkout]')")


def repeated_esc(tag):
    out = {'opened': False}
    if not click('[data-shop-product="personality_vote"]',
                 'member-vote-card-' + tag):
        return out
    time.sleep(0.7)
    out['opened'] = J("!!document.querySelector('[data-shop-checkout]')")
    if not out['opened']:
        return out
    out['filled'] = J('''(()=>{const t=document.querySelector(
      '[data-shop-checkout] [data-shop-vote-text]');if(!t)return false;
      t.value='Предложи новую личность: говори коротко и по делу.';
      t.dispatchEvent(new Event('input',{bubbles:true}));return t.value;})()''')
    click('[data-shop-checkout] [data-shop-confirm]', 'vote-confirm-' + tag)
    # wait for the real server preview (durable session)
    end = time.time() + 12
    while time.time() < end:
        if J("!!document.querySelector('[data-shop-checkout] [data-shop-intake-preview]')"):
            break
        time.sleep(0.25)
    out['preview_visible'] = J(
        "!!document.querySelector('[data-shop-checkout] [data-shop-intake-preview]')")
    out['preview_text'] = J('''(()=>{const e=document.querySelector(
      '[data-shop-checkout] [data-shop-intake-preview]');
      return e?e.innerText.trim():'';})()''')
    rs = [r for r in resp_log() if r.get('url') == '/api/shop/describe']
    out['describe'] = rs[-1] if rs else None
    out['session_id_present'] = False
    if out['describe']:
        try:
            body = json.loads(out['describe']['body'])
            out['session_id_present'] = bool(body.get('session_id'))
            out['describe_status'] = body.get('status')
        except Exception:
            out['describe_status'] = 'unparsed'
    out['cancel_before'] = cancel_count()
    press_escape()
    time.sleep(0.06)
    press_escape()
    time.sleep(1.2)
    out['closed_after_double_esc'] = not J(
        "!!document.querySelector('[data-shop-checkout]')")
    out['cancels_after_double_esc'] = cancel_count() - out['cancel_before']
    press_escape()
    time.sleep(0.5)
    out['cancels_after_idle_esc'] = cancel_count() - out['cancel_before']
    out['storefront_intact'] = J(
        "document.querySelectorAll('[data-shop-product]').length") > 0
    shot('bu-member-%s-vote-esc-after.png' % tag)
    force_close()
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
        shot('bu-member-%d-%s-%s-storefront.png' % (w, tag, PHASE))
        note('STOREFRONT %d %s %s' % (w, tag, json.dumps(sf, ensure_ascii=False)[:1500]))

        if not sf['count']:
            r['no_cards'] = True
            return r

        # avatar modal
        r['avatar_modal'] = None
        if open_avatar(tag):
            r['avatar_modal'] = modal_state()
            shot('bu-member-%d-%s-%s-avatar.png' % (w, tag, PHASE))
            click('[data-shop-checkout] [data-shop-confirm]',
                  'avatar-confirm-disabled-' + tag)
            time.sleep(0.6)
            r['avatar_after_confirm'] = {
                'modal': modal_state(),
                'shopCalls': [c for c in api_log()
                              if '/api/shop/' in str(c.get('url', ''))],
            }
        r['esc_modal_before'] = J("!!document.querySelector('[data-shop-checkout]')")
        shot('bu-member-%d-%s-%s-esc-before.png' % (w, tag, PHASE))
        press_escape()
        r['esc_closed'] = wait_closed()
        shot('bu-member-%d-%s-%s-esc-after.png' % (w, tag, PHASE))
        force_close()

        # X
        r['x_modal_before'] = open_avatar(tag + '-x')
        click('[data-shop-checkout] .shop-modal__close', 'avatar-x-close-' + tag)
        r['x_closed'] = wait_closed()
        force_close()

        # backdrop (@click.self)
        r['overlay_modal_before'] = open_avatar(tag + '-ov')
        J("(()=>{const m=document.querySelector('[data-shop-checkout]');"
          "if(m)m.click();return true})()")
        r['overlay_closed'] = wait_closed()
        force_close()

        # cancel
        r['cancel_modal_before'] = open_avatar(tag + '-c')
        click('[data-shop-checkout] .shop-modal__foot button',
              'avatar-cancel-' + tag, text='Отмена')
        r['cancel_closed'] = wait_closed()
        force_close()

        press_escape()
        time.sleep(0.3)
        r['esc_without_modal_keeps_storefront'] = (
            not J("!!document.querySelector('[data-shop-checkout]')")
            and J("document.querySelectorAll('[data-shop-product]').length") > 0)

        # task free checkout semantics
        click('[data-shop-product="task"]', 'member-task-card-' + tag)
        time.sleep(0.7)
        r['task_modal'] = modal_state()
        shot('bu-member-%d-%s-%s-task.png' % (w, tag, PHASE))
        click('[data-shop-checkout] .shop-modal__foot button',
              'task-cancel-' + tag, text='Отмена')
        time.sleep(0.5)

        # personality paid checkout semantics
        click('[data-shop-product="personality"]', 'member-personality-card-' + tag)
        time.sleep(0.7)
        r['personality_modal'] = modal_state()
        shot('bu-member-%d-%s-%s-personality.png' % (w, tag, PHASE))
        click('[data-shop-checkout] .shop-modal__foot button',
              'personality-cancel-' + tag, text='Отмена')
        time.sleep(0.6)

        # repeated Escape with a real durable intake session
        if w in (320, 390):
            r['repeated_esc'] = repeated_esc(tag)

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
        shot('bu-member-%d-%s-%s-final.png' % (w, tag, PHASE))
    except Exception:
        r['traceback'] = traceback.format_exc()
        note('TRACEBACK ' + r['traceback'])
        try:
            shot('bu-member-%d-%s-%s-FAILURE.png' % (w, tag, PHASE))
        except Exception:
            pass
    finally:
        close_tab(tab)
    return r


SIZES = {'a': ((390, 844), (360, 800)), 'b': ((320, 720), (1280, 900))}[PHASE]
for w, h in SIZES:
    rec['runs'].append(run_width(w, h, '/web/#/shop', 'main'))
    rec['runs'].append(run_width(w, h, '/web/shop', 'compact'))

(E / 'json' / ('bu-member-run-%s.json' % PHASE)).write_text(
    json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')
print('BU_MEMBER_DONE', PHASE, json.dumps(
    [{'w': r['width'], 'tag': r['tag'],
      'cards': len(r.get('storefront', {}).get('cards', [])),
      'prices': {c['key']: c['price'] for c in r.get('storefront', {}).get('cards', [])},
      'compact': (r.get('storefront') or {}).get('compact'),
      'overflow': ((r.get('storefront') or {}).get('docScrollWidth') or 0) > ((r.get('storefront') or {}).get('innerWidth') or 0),
      'bootToasts': [t['text'] for t in (r.get('bootToasts') or [])],
      'bootShopNon200': r.get('bootShopNon200'),
      'avatarConfirmDisabled': (r.get('avatar_modal') or {}).get('confirmDisabled'),
      'avatarFileInput': (r.get('avatar_modal') or {}).get('fileInput'),
      'escModalBefore': r.get('esc_modal_before'),
      'escClosed': r.get('esc_closed'),
      'xClosed': r.get('x_closed'),
      'overlayClosed': r.get('overlay_closed'),
      'cancelClosed': r.get('cancel_closed'),
      'escWithoutModal': r.get('esc_without_modal_keeps_storefront'),
      'repeatedEsc': r.get('repeated_esc'),
      'task': (r.get('task_modal') or {}).get('summary'),
      'personality': (r.get('personality_modal') or {}).get('summary'),
      'newToasts': [t['text'] for t in ((r.get('final') or {}).get('newToastsAfterBoot') or [])],
      'shopNon200': r.get('shopNon200'),
      'traceback': bool(r.get('traceback'))} for r in rec['runs']],
    ensure_ascii=False))
