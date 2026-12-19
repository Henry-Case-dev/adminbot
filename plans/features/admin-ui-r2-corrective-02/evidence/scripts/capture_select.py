#!/usr/bin/env python3
"""P01 real-console Particle Select regression (scope + native select + keyboard/cancel/single change)."""
import subprocess, time, sys, json, pathlib
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'; RAW = EV / 'raw'; LOGS = EV / 'logs'
PORT = 8931
BASE = f'http://127.0.0.1:{PORT}/web/'
srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open(LOGS / 'select_fixture_server.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(1.1)
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
def vis_chain_js():
    return """(el) => { let n=el; while(n && n.nodeType===1){ const cs=getComputedStyle(n); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)===0) return false; n=n.parentElement;} return !!el.getBoundingClientRect().width; }"""
report = {}
try:
  with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
    ctx = b.new_context(viewport={'width': 1440, 'height': 900})
    pg = ctx.new_page()
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(BASE, wait_until='domcontentloaded'); pg.wait_for_timeout(2600)

    # 1) Real native select on Oversight (sort selector), enhanced by ParticleSelect
    pg.evaluate("() => { location.hash = '#/oversight'; }"); pg.wait_for_timeout(1100)
    prep = pg.evaluate("""() => {
      const sel = document.querySelector('.oversight-sort select, select');
      if (!sel) return {missing:true};
      window.__chg = 0; window.__input = 0; window.__sel = sel; window.__before = sel.value;
      sel.addEventListener('change', () => { window.__chg++; });
      sel.addEventListener('input', () => { window.__input++; });
      const root = document.querySelector('.nc-native-select-root');
      const trig = root && root.querySelector('.cui-ps-trigger');
      return {nativeVis: getComputedStyle(sel).display, opts: sel.options.length,
              value: sel.value, root: !!root, trigger: !!trig,
              triggerRect: trig && trig.getBoundingClientRect().toJSON(),
              triggerLabel: trig && trig.getAttribute('aria-label'),
              triggerTab: trig && trig.getAttribute('tabindex'),
              rootRect: root && root.getBoundingClientRect().toJSON()};
    }""")
    report['oversight_select_initial'] = prep
    if prep.get('trigger'):
      trig = pg.locator('.nc-native-select-root .cui-ps-trigger').first
      trig.click(); pg.wait_for_timeout(2200)
      pg.screenshot(path=str(SHOTS / 'select_oversight_open_1440.jpg'), type='jpeg', quality=78)
      report['oversight_open'] = pg.evaluate("""() => {
        const root = document.querySelector('.nc-native-select-root');
        const pop = root && root.querySelector('.cui-ps-popup');
        const stage = root && root.querySelector('.cui-ps-stage');
        const canvas = root && root.querySelector('.cui-ps-canvas');
        const trig = root && root.querySelector('.cui-ps-trigger');
        const r = pop && pop.getBoundingClientRect();
        const visible = (el) => { if(!el) return false; let n=el; while(n&&n.nodeType===1){const cs=getComputedStyle(n); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)===0) return false; n=n.parentElement;} return !!(el&&el.getBoundingClientRect().width); };
        return {popup:!!pop, popupVisible:visible(pop), stage:!!stage, canvas:!!canvas, canvasVisible:visible(canvas),
                options: pop ? pop.querySelectorAll('.cui-ps-option').length : 0,
                optionTexts: pop ? [...pop.querySelectorAll('.cui-ps-option')].map(o=>o.innerText.trim()) : [],
                groups: pop ? pop.querySelectorAll('.cui-ps-group-label').length : 0,
                popupRect: r && {l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom)},
                withinViewport: r ? (r.left>=0 && r.right<=innerWidth && r.top>=0 && r.bottom<=innerHeight) : null,
                triggerAria: trig && trig.getAttribute('aria-expanded'),
                trigRect: trig && trig.getBoundingClientRect().toJSON()};
      }""")
      # cancel with Escape: no change event, popup hidden, focus returns
      pg.keyboard.press('Escape'); pg.wait_for_timeout(450)
      pg.screenshot(path=str(SHOTS / 'select_oversight_closed_1440.jpg'), type='jpeg', quality=78)
      report['oversight_escape'] = pg.evaluate("""() => {
        const pop = document.querySelector('.cui-ps-popup');
        const visible = (el) => { let n=el; while(n&&n.nodeType===1){const cs=getComputedStyle(n); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)===0) return false; n=n.parentElement;} return !!(el&&el.getBoundingClientRect().width); };
        return {chg: window.__chg, input: window.__input, before: window.__before, after: window.__sel.value,
                popupVisible: visible(pop), activeTag: document.activeElement && document.activeElement.tagName,
                activeClass: document.activeElement && document.activeElement.className,
                triggerAria: document.querySelector('.nc-native-select-root .cui-ps-trigger')?.getAttribute('aria-expanded')};
      }""")
      # reopen and choose next option by keyboard: exactly one change, focus returns, value updates
      trig.click(); pg.wait_for_timeout(700)
      pg.keyboard.press('ArrowDown'); pg.wait_for_timeout(80); pg.keyboard.press('Enter'); pg.wait_for_timeout(550)
      report['oversight_choose'] = pg.evaluate("""() => {
        const pop = document.querySelector('.cui-ps-popup');
        const visible = (el) => { let n=el; while(n&&n.nodeType===1){const cs=getComputedStyle(n); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)===0) return false; n=n.parentElement;} return !!(el&&el.getBoundingClientRect().width); };
        return {chg: window.__chg, input: window.__input, before: window.__before, after: window.__sel.value,
                popupVisible: visible(pop), focusClass: String(document.activeElement && document.activeElement.className || ''),
                focusInRoot: !!(document.activeElement && document.activeElement.closest && document.activeElement.closest('.nc-native-select-root'))};
      }""")
      pg.screenshot(path=str(SHOTS / 'select_oversight_chosen_1440.jpg'), type='jpeg', quality=78)

    # 2) Memory filters (two selects) edge/keyboard (fresh page, real route)
    pg.close()
    pg = ctx.new_page()
    pg.goto(BASE + '#/memory/rag', wait_until='domcontentloaded'); pg.wait_for_timeout(2000)
    try:
      pg.wait_for_selector('.nc-native-select-root .cui-ps-trigger', state='attached', timeout=8000)
    except Exception:
      pass
    pg.evaluate("() => { const el=document.querySelector('.nc-native-select-root .cui-ps-trigger'); const m=document.querySelector('main.scroll-area'); if (el && m) { const r=el.getBoundingClientRect(); const mr=m.getBoundingClientRect(); m.scrollTop += Math.max(0, r.top - mr.top - 160); } }")
    # The first two memory selects live inside the collapsed "Расширенный поиск"
    # details; expand it through the real summary click to reach an enabled visible select.
    try:
      det = pg.locator('details:has(.nc-native-select-root) > summary').first
      if det.count():
        det.click(timeout=4000)
        pg.wait_for_timeout(400)
    except Exception:
      pass
    pg.wait_for_timeout(300)
    mem_trig = pg.locator('.nc-native-select-root .cui-ps-trigger').first
    try: mem_trig.scroll_into_view_if_needed(timeout=4000)
    except Exception: pass
    pg.wait_for_timeout(500)
    mem_trigger_info = pg.evaluate("""() => {
      const roots=[...document.querySelectorAll('.nc-native-select-root')];
      return {n: roots.length, hash: location.hash,
        vis: roots.map(r=>{const e=r.querySelector('.cui-ps-trigger'); return e?{rect:e.getBoundingClientRect().toJSON(), disp:getComputedStyle(e).display, vis:getComputedStyle(e).visibility, disabled: !!e.disabled, detailsOpen: r.closest('details') ? r.closest('details').open : null}:null;})};
    }""")
    report['memory_precheck'] = mem_trigger_info
    if mem_trig.count():
      try:
        mem_trig.click(timeout=4000)
      except Exception:
        pg.evaluate("() => { const el=document.querySelector('.nc-native-select-root .cui-ps-trigger'); if (el) el.click(); }")
      pg.wait_for_timeout(700)
      pg.screenshot(path=str(SHOTS / 'select_memory_open_1440.jpg'), type='jpeg', quality=78)
      report['memory_open'] = pg.evaluate("""() => {
        const visible = (el) => { if(!el) return false; let n=el; while(n&&n.nodeType===1){const cs=getComputedStyle(n); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)===0) return false; n=n.parentElement;} return !!(el&&el.getBoundingClientRect().width); };
        const roots=[...document.querySelectorAll('.nc-native-select-root')];
        const openRoot=roots.find(r=>visible(r.querySelector('.cui-ps-popup')));
        const p=openRoot&&openRoot.querySelector('.cui-ps-popup');
        const r=p&&p.getBoundingClientRect();
        return {visiblePopups:roots.filter(r=>visible(r.querySelector('.cui-ps-popup'))).length,
                options:p?p.querySelectorAll('.cui-ps-option').length:0,
                optionTexts:p?[...p.querySelectorAll('.cui-ps-option')].map(o=>o.innerText.trim()):[],
                rect:r&&{l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom)},
                withinViewport: r?(r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight):null,
                groups: p?p.querySelectorAll('.cui-ps-group').length:0,
                triggerAria: openRoot?openRoot.querySelector('.cui-ps-trigger')?.getAttribute('aria-expanded'):null};
      }""")
      pg.keyboard.press('Escape'); pg.wait_for_timeout(300)

    # 3) Scope selector mobile 390 open/close + no overflow
    c2 = b.new_context(viewport={'width': 390, 'height': 844})
    m = c2.new_page()
    m.goto(BASE, wait_until='domcontentloaded'); m.wait_for_timeout(2400)
    m.locator('.scope-trigger').click(); m.wait_for_timeout(2200)
    m.screenshot(path=str(SHOTS / 'select_scope_mobile_390_open.jpg'), type='jpeg', quality=78)
    report['scope_mobile_390'] = m.evaluate("""() => {
      const root=document.querySelector('.nc-scope-select-effect')||document;
      const pop=root.querySelector('.cui-ps-popup'); const r=pop&&pop.getBoundingClientRect();
      const visible = (el) => { if(!el) return false; let n=el; while(n&&n.nodeType===1){const cs=getComputedStyle(n); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)===0) return false; n=n.parentElement;} return !!(el&&el.getBoundingClientRect().width); };
      const nativePanel=document.querySelector('#scope-panel');
      const nr=nativePanel&&nativePanel.getBoundingClientRect();
      return {popup:!!pop, visible:visible(pop), effectHostOpacity: (()=>{const h=pop&&pop.parentElement; return h?getComputedStyle(h).opacity:null;})(),
              scopePanelVisible: !!(nativePanel && visible(nativePanel)), scopePanelRect: nr?{l:Math.round(nr.left),t:Math.round(nr.top),r:Math.round(nr.right),b:Math.round(nr.bottom)}:null,
              options: pop?pop.querySelectorAll('.cui-ps-option').length:0,
              rect:r&&{l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom)},
              withinViewport: r?(r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight):null,
              overflow: document.documentElement.scrollWidth>innerWidth+1};
    }""")
    m.keyboard.press('Escape'); m.wait_for_timeout(350)
    report['scope_mobile_escape'] = m.evaluate("""() => {
      const root=document.querySelector('.nc-scope-select-effect')||document;
      const pop=root.querySelector('.cui-ps-popup');
      const visible = (el) => { let n=el; while(n&&n.nodeType===1){const cs=getComputedStyle(n); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)===0) return false; n=n.parentElement;} return !!(el&&el.getBoundingClientRect().width); };
      return {popupVisible: visible(pop), scopeOpen: !!document.querySelector('#scope-panel'), overflow: document.documentElement.scrollWidth>innerWidth+1};
    }""")
    c2.close()
    report['errors'] = errs
    b.close()
finally:
  try: srv.terminate()
  except Exception: pass
(RAW / 'select_capture.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
print('select capture done')
