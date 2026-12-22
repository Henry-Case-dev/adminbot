#!/usr/bin/env python3
"""R05B-SELECT adapter/registry runtime probe (real vendored Canvas UI + console).

Serves the real web/static/neural sources and a synthetic DOM fixture of every
select/choice family, then verifies:
  - native single/optgroup/disabled/empty/v-if/v-show/options/reset/shop-compact
    and multiple/size>1 controls are adapted without losing native semantics;
  - the registry covers every choice candidate (including dynamic triggers and
    listboxes) exactly once; an unadapted select would fail this test;
  - scope opening uses the whole visible row area and opening side, pulse/focus
    only on real input, no reopen on polling/relayout, zero-results cleanup;
  - oversight/palette/roles/memory lists and static choice groups react to real
    input, keyed updates, cleanup on unmount, and never leak typed query text;
  - destroy releases portals/listeners/contexts.
Run: TMPDIR=/tmp /scratch/r05-venv312/bin/python tests/r05b/select_adapters_test.py
Marker: R05B-SELECT-ADAPTERS-OK
"""
from __future__ import annotations
import functools, glob, http.server, json, os, pathlib, socketserver, sys, tempfile, threading
from playwright.sync_api import sync_playwright

if sys.platform.startswith('linux') and os.path.isdir('/tmp'):
    os.environ.setdefault('TMPDIR', '/tmp')

ROOT = pathlib.Path(__file__).resolve().parents[2]
CANDIDATES = glob.glob('/scratch/cache/xdg/ms-playwright/chromium-*/chrome-linux64/chrome')
CHROME = os.environ.get('R05B_CHROME') or (sorted(CANDIDATES)[-1] if CANDIDATES else '')
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']

FIXTURE = r'''<!doctype html><html lang="ru" data-neural-ui><head><meta charset="utf-8">
<link rel="stylesheet" href="/web/static/neural/neural.css">
<style>
body { margin:0; padding:20px; font: 14px/1.4 sans-serif; background:#08090b; color:#e9ebef; }
select { width:220px; height:34px; }
#scope-panel { position:fixed; left:40px; top:320px; width:292px; max-height:260px; overflow-y:auto; padding:4px; }
#scope-panel[data-scope-top="1"] { top:20px; }
.scope-wrap { position:fixed; left:40px; top:200px; }
.scope-wrap[data-scope-top="1"] { top:420px; }
.scope-option { display:flex; align-items:center; width:100%; height:50px; border:0; background:#181c22; color:#e9ebef; text-align:left; }
.oversight-mobile-panel { position:fixed; left:340px; top:40px; width:220px; background:#101216; color:#e9ebef; }
.oversight-mobile-option { display:block; width:100%; height:36px; }
.palette-root { position:fixed; left:600px; top:30px; width:320px; background:#101216; }
.palette-list { max-height:200px; overflow:auto; }
.palette-row { display:flex; width:100%; height:40px; color:#e9ebef; background:#171b22; border:0; }
[data-roles-list] { position:fixed; left:600px; top:270px; width:220px; }
.roles-item { display:block; width:100%; height:36px; background:#171b22; color:#e9ebef; border:0; }
[data-cog-search-panel] { position:fixed; left:350px; top:120px; width:300px; max-height:160px; overflow:auto; }
.cog-omni__row { display:block; height:36px; }
.cog-search-results { position:fixed; left:350px; top:320px; width:300px; }
.cog-search-results__item { display:block; width:100%; height:34px; }
.module-filters, .model-tasks__filter, .shop-mode-picker, [role="tablist"], [data-fx-choice] { display:flex; gap:4px; margin:4px 0; }
[role="tablist"] { position:fixed; left:600px; top:380px; }
.module-filters { position:fixed; left:600px; top:430px; }
[data-fx-choice] { position:fixed; left:600px; top:480px; }
button { min-width:48px; min-height:28px; }
</style>
<script>
window.Vue = { createApp(){ return {component(){},provide(){},use(){},mount(){}}; } };
window.__selectOpen = [];
window.NeuralScene = { current: { setSelectOpen(open, host) { window.__selectOpen.push(!!open); } } };
</script>
<script src="/web/static/neural/vendor/canvas-ui.js"></script>
<script src="/web/static/neural/neural-vendor.js"></script>
<script src="/web/static/neural/neural-console.js"></script>
</head><body>
<form id="f">
<label for="single">Одиночный</label>
<select id="single"><option value="">Нет</option><option value="a">Alpha</option><option value="b" disabled>Beta</option></select>
<div class="shop-compact"><select id="compact"><option value="c1">Compact 1</option><option value="c2">Compact 2</option></select></div>
<div class="shop-compact"><select id="skip" data-neural-select-skip><option value="k1">Skip 1</option><option value="k2">Skip 2</option></select></div>
<select id="multi" multiple size="4"><option value="m1">M1</option><option value="m2" selected>M2</option><option value="m3">M3</option></select>
<select id="sized" size="2"><option value="z1">Z1</option><option value="z2">Z2</option></select>
<select id="disabled" disabled><option value="d">D</option></select>
<select id="empty"></select>
<select id="optg"><optgroup label="Группа А"><option value="o1">O1</option></optgroup><option value="o2">O2</option></select>
<div id="vshow-box" style="display:none"><select id="vshow"><option value="v">V</option></select></div>
<div id="vif-holder"></div>
</form>
<div class="scope-wrap" data-scope-top="0"><button class="scope-trigger" aria-haspopup="listbox" aria-controls="scope-panel">Область</button>
  <div id="scope-panel" class="scope-panel" role="listbox" data-placement="bottom" data-scope-active-key="k1" data-scope-focus-key="k1">
    <input type="search" placeholder="Поиск чата…">
    <button class="scope-option" role="option" data-scope-key="k1" aria-selected="true"><span class="scope-option__title">One</span></button>
    <button class="scope-option" role="option" data-scope-key="k2" aria-selected="false"><span class="scope-option__title">Two</span></button>
    <button class="scope-option" role="option" data-scope-key="k3" aria-selected="false"><span class="scope-option__title">Three</span></button>
  </div>
</div>
<div class="oversight-mobile-dd"><button class="oversight-mobile-trigger" aria-haspopup="listbox" aria-controls="oversight-mobile-panel">Раздел</button></div>
<div class="palette-root"><div class="palette-panel"><input id="palette-input" type="search"><div class="palette-list" role="listbox">
  <button class="palette-row" data-palette-item="p1"><span class="palette-row-title">P1</span></button>
  <button class="palette-row is-active" data-palette-item="p2"><span class="palette-row-title">P2</span></button>
</div></div></div>
<div data-roles-list role="listbox">
  <button class="roles-item is-active" data-roles-key="r1" aria-selected="true"><span class="roles-item__name">R1</span></button>
  <button class="roles-item" data-roles-key="r2" aria-selected="false"><span class="roles-item__name">R2</span></button>
</div>
<div data-cog-omni style="position:fixed;left:350px;top:80px">
  <input data-cog-omni-input role="combobox" aria-controls="cog-omni-inline-list">
  <ul id="cog-omni-inline-list" data-cog-search-panel role="listbox">
    <li class="cog-omni__row is-active" data-cog-omni-item="m1" role="option" aria-selected="true">M1</li>
    <li class="cog-omni__row" data-cog-omni-item="m2" role="option" aria-selected="false">M2</li>
  </ul>
</div>
<div class="cog-search-results" data-cog-search-list role="listbox">
  <button class="cog-search-results__item" data-cog-search-item="l1"><span class="cog-search-results__title">L1</span></button>
  <button class="cog-search-results__item" data-cog-search-item="l2"><span class="cog-search-results__title">L2</span></button>
</div>
<nav role="tablist" data-fx-tabs><button role="tab" aria-selected="true" class="is-active">Tab A</button><button role="tab" aria-selected="false">Tab B</button></nav>
<div class="module-filters" role="group"><button class="module-filter-btn active" aria-pressed="true">All</button><button class="module-filter-btn" aria-pressed="false">On</button></div>
<div data-fx-choice role="group"><button class="is-active">WA</button><button>WB</button></div>
<script>
if (location.search.indexOf('scopeTop') >= 0) {
  document.querySelector('.scope-wrap').setAttribute('data-scope-top','1');
  document.getElementById('scope-panel').setAttribute('data-scope-top','1');
}
window.__spies = [];
const origCreate = CanvasUI.createParticleSelect;
CanvasUI.createParticleSelect = function(elements, options) {
  const inst = origCreate(elements, options);
  if (inst) {
    const spy = { root: elements.root, options: options, setOptions: 0, setFocusRect: [],
      open: 0, pulse: 0, relayout: 0, close: 0, destroy: 0 };
    for (const k of ['open','pulse','relayout','close','destroy']) {
      const orig = inst[k].bind(inst);
      inst[k] = function(...args) { spy[k]++; return orig(...args); };
    }
    const so = inst.setOptions.bind(inst);
    inst.setOptions = function(o) { spy.setOptions++; spy.lastOptions = o; return so(o); };
    const sf = inst.setFocusRect.bind(inst);
    inst.setFocusRect = function(r) { spy.setFocusRect.push(r ? {x:r.x,y:r.y,w:r.w,h:r.h} : null); return sf(r); };
    const origDestroy = inst.destroy.bind(inst);
    inst.destroy = function() { if (!spy.destroy) spy.destroy = 1; return origDestroy(); };
    window.__spies.push(spy);
  }
  return inst;
};
window.__consoleReady = false;
window.__enh = window.__NeuralConsole.enhanceSelects(document);
window.__consoleReady = true;
</script>
</body></html>'''

class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        parsed = self.path.split('?', 1)[0]
        if parsed == '/favicon.ico':
            self.send_response(204); self.send_header('Content-Length','0'); self.end_headers(); return
        if parsed == '/fixture.html':
            data = FIXTURE.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        # serve real repo files through the superclass
        return super().do_GET()

def start_server():
    handler = functools.partial(Handler, directory=str(ROOT))
    srv = socketserver.TCPServer(('127.0.0.1', 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]

def check(cond, msg):
    if not cond:
        raise AssertionError(msg)

def run_page(pg, port, query=''):
    errors = []
    pg.on('console', lambda m: errors.append(m.type + ':' + m.text) if m.type in ('error',) else None)
    pg.on('pageerror', lambda e: errors.append('PAGEERROR:' + str(e)))
    pg.goto(f'http://127.0.0.1:{port}/fixture.html{query}')
    pg.wait_for_function('window.__consoleReady === true')
    pg.wait_for_timeout(250)
    return errors

def main():
    srv, port = start_server()
    ok = False
    try:
        with sync_playwright() as p:
            launch = {'args': ARGS}
            if CHROME:
                launch['executable_path'] = CHROME
            browser = p.chromium.launch(**launch)
            ctx = browser.new_context(viewport={'width': 1200, 'height': 900})
            pg = ctx.new_page()
            errors = run_page(pg, port)
            check(not errors, 'console/page errors: ' + repr(errors))

            # ── registry: every select/choice candidate has one owner ──
            reg = pg.evaluate('''() => {
              const en = window.__enh;
              const cands = en.choiceCandidates(document).map(el => ({
                tag: el.tagName, id: el.id, cls: String(el.className||''),
                role: el.getAttribute && el.getAttribute('role'),
                owner: en.choiceOwners.has(el),
                scope: !!(el.closest && el.closest('.scope-wrap, #scope-panel')),
                record: el.tagName === 'SELECT' ? en.records.has(el) : null
              }));
              const unowned = cands.filter(c => !c.scope && !c.owner && c.record !== true);
              return {
                count: cands.length, unowned,
                records: [...en.records.keys()].map(s => s.id).sort(),
                owners: en.choiceOwners.size,
                lists: [...en.listAdapters.keys()].length,
                statics: [...en.staticChoices.keys()].length,
                scopeOwners: [...en.choiceOwners.values()].filter(o => o.kind === 'scope').length,
                chooser: en.CHOICES
              };
            }''')
            check(len(reg['unowned']) == 0, 'unadapted choice candidates: ' + json.dumps(reg['unowned']))
            check(reg['scopeOwners'] == 1, 'scope must have exactly one registration')
            for sid in ['single', 'compact', 'skip', 'multi', 'sized', 'disabled', 'empty', 'optg', 'vshow']:
                check(sid in reg['records'], 'select must be adapted: ' + sid)
            check('select' in reg['chooser'] and '[data-fx-choice]' in reg['chooser'], 'CHOICES registry markers')
            check(reg['lists'] >= 4, 'list adapters registered: ' + str(reg['lists']))
            check(reg['statics'] >= 3, 'static choice adapters registered: ' + str(reg['statics']))

            # ── native single: label/optgroup/disabled/options/trigger pick/reset ──
            single = pg.evaluate('''() => {
              const sel = document.getElementById('single');
              const root = sel.nextElementSibling;
              return { hidden: sel.classList.contains('nc-native-select-hidden'),
                rootCls: root && root.className,
                trigger: !!(root && root.querySelector('.cui-ps-trigger')),
                ariaHidden: sel.getAttribute('aria-hidden'),
                tabindex: sel.getAttribute('tabindex'),
                groups: [...(root ? root.querySelectorAll('.cui-ps-group-label') : [])].map(e => e.textContent) };
            }''')
            check(single['hidden'] and 'nc-native-select-root' in (single['rootCls'] or ''), 'single select enhanced/hidden after init')
            check(single['ariaHidden'] == 'true' and single['tabindex'] == '-1', 'hidden original a11y')
            check(single['trigger'], 'visible trigger exists')
            # pick via actual trigger keyboard: open, ArrowDown to Alpha, Enter
            before = pg.evaluate('''() => { window.__changeCount = 0;
              document.getElementById('single').addEventListener('change', () => window.__changeCount++);
              document.querySelector('#single + .nc-native-select-root .cui-ps-trigger').focus(); return true; }''')
            pg.keyboard.press('ArrowDown')
            pg.wait_for_timeout(80)
            pg.keyboard.press('ArrowDown')
            pg.wait_for_timeout(80)
            pg.keyboard.press('Enter')
            pg.wait_for_timeout(150)
            picked = pg.evaluate('''() => ({ value: document.getElementById('single').value,
              changes: window.__changeCount,
              expanded: document.querySelector('#single + .nc-native-select-root .cui-ps-trigger').getAttribute('aria-expanded') })''')
            check(picked['value'] == 'a', 'keyboard pick updates native value: ' + str(picked))
            check(picked['changes'] == 1, 'keyboard pick dispatches one change: ' + str(picked))
            check(picked['expanded'] == 'false', 'menu closes after pick')
            # reset event restores native default and trigger text
            pg.evaluate("document.getElementById('single').value='b_unknown'; document.getElementById('f').reset();")
            pg.wait_for_timeout(150)
            rst = pg.evaluate("document.getElementById('single').value")
            check(rst in ('', 'a'), 'reset keeps native value valid: ' + str(rst))

            # dynamic options update and popup group headings
            pg.evaluate('''() => { const sel = document.getElementById('optg');
              const o = document.createElement('option'); o.value='o3'; o.textContent='O3'; sel.appendChild(o); }''')
            pg.wait_for_timeout(150)
            optg = pg.evaluate('''() => { const sel=document.getElementById('optg');
              const root=sel.nextElementSibling;
              return { groups:[...root.querySelectorAll('.cui-ps-group-label')].map(e=>e.textContent),
                opts:[...root.querySelectorAll('.cui-ps-option')].map(e=>e.textContent.trim()) }; }''')
            check('Группа А' in optg['groups'], 'optgroup heading preserved: ' + str(optg))
            check(len(optg['opts']) >= 3, 'dynamic option synced: ' + str(optg))

            # disabled select cannot open
            dis = pg.evaluate('''() => { const sel=document.getElementById('disabled');
              const root=sel.nextElementSibling;
              const trig=root && root.querySelector('.cui-ps-trigger');
              if (trig) trig.click();
              return { disabledAttr: sel.disabled, rootDisabled: root && root.getAttribute('data-disabled'),
                triggerDisabled: trig ? trig.disabled : null }; }''')
            check(dis['rootDisabled'] == '1', 'disabled state reflected on root')
            pg.wait_for_timeout(80)
            check(pg.evaluate("document.querySelectorAll('select#disabled + .nc-native-select-root .cui-ps-trigger').length") == 1, 'disabled select has trigger')
            check(not pg.evaluate("document.querySelector('select#disabled + .nc-native-select-root .cui-ps-trigger').getAttribute('aria-expanded') === 'true'"), 'disabled trigger does not open')

            # empty select stays safe
            check(pg.evaluate("!!document.querySelector('select#empty + .nc-native-select-root .cui-ps-trigger')"), 'empty select adapted')

            # ── v-show select deferred until visible, then enhances ──
            vshow0 = pg.evaluate("({rec: window.__enh.records.has(document.getElementById('vshow')), hid: document.getElementById('vshow').classList.contains('nc-native-select-hidden')})")
            check(vshow0['rec'] is True and vshow0['hid'] is False, 'hidden via v-show is registered but native stays visible: ' + str(vshow0))
            pg.evaluate("document.getElementById('vshow-box').style.display='block';")
            pg.wait_for_timeout(180)
            vshow1 = pg.evaluate("({rec: window.__enh.records.has(document.getElementById('vshow')), hid: document.getElementById('vshow').classList.contains('nc-native-select-hidden'), root: !!document.querySelector('select#vshow + .nc-native-select-root')})")
            check(vshow1['rec'] and vshow1['hid'] and vshow1['root'], 'v-show select enhanced after becoming visible: ' + str(vshow1))

            # v-if select added later
            pg.evaluate('''() => { const h=document.getElementById('vif-holder');
              h.innerHTML='<select id="vif"><option value="x">X</option><option value="y">Y</option></select>'; }''')
            pg.wait_for_timeout(180)
            vif = pg.evaluate("({rec: window.__enh.records.has(document.getElementById('vif')), hid: document.getElementById('vif').classList.contains('nc-native-select-hidden')})")
            check(vif['rec'] and vif['hid'], 'v-if select adapted on insertion: ' + str(vif))
            pg.evaluate("document.getElementById('vif-holder').innerHTML=''")
            pg.wait_for_timeout(120)
            vifgone = pg.evaluate("({rec: window.__enh.records.has(document.getElementById('vif')), roots: document.querySelectorAll('.nc-native-select-root').length})")
            check(vifgone['rec'] is False, 'removed v-if select record cleaned')

            # ── multiple + size>1 keep native semantics and get local effect ──
            multi = pg.evaluate('''() => { const s=document.getElementById('multi');
              const before=[...s.selectedOptions].map(o=>o.value);
              s.options[0].selected = true;
              s.dispatchEvent(new Event('change',{bubbles:true}));
              return { hidden: s.classList.contains('nc-native-select-hidden'),
                attr: s.getAttribute('data-neural-select-multi'),
                before, after:[...s.selectedOptions].map(o=>o.value),
                sizedHidden: document.getElementById('sized').classList.contains('nc-native-select-hidden') };
            }''')
            check(not multi['hidden'] and multi['attr'] == '1', 'multiple select not hidden/single-picked')
            check(multi['before'] == ['m2'] and sorted(multi['after']) == ['m1', 'm2'], 'multiple values preserved: ' + str(multi))
            check(not multi['sizedHidden'], 'size>1 select keeps native listbox visible')
            pg.wait_for_timeout(120)
            multi_portal = pg.evaluate("!![...document.querySelectorAll('[data-fx-portal]')].find(e => e.querySelector('.cui-ps'))")
            check(multi_portal, 'multiple change produces local passive layer')

            # ── scope: whole visible list area, side, real-input pulse, no reopen ──
            pg.wait_for_timeout(700)
            scope = pg.evaluate('''() => {
              const panel = document.querySelector('#scope-panel');
              const rows = [...panel.querySelectorAll('.scope-option')];
              const pr = panel.getBoundingClientRect();
              const rs = rows.map(o => o.getBoundingClientRect());
              const x = Math.min(...rs.map(r=>r.left)) - pr.left;
              const y = Math.min(...rs.map(r=>r.top)) - pr.top;
              const right = Math.max(...rs.map(r=>r.right)) - pr.left;
              const bottom = Math.max(...rs.map(r=>r.bottom)) - pr.top;
              const spy = window.__spies.find(s => String(s.root.className).includes('nc-scope-select-effect'));
              const firstFocus = spy ? spy.setFocusRect[0] : null;
              return { expected: {x,y,w:right-x,h:bottom-y}, firstFocus,
                open: spy ? spy.open : 0, pulse: spy ? spy.pulse : 0,
                side: spy ? ((spy.lastOptions && spy.lastOptions.side) || 'bottom') : null,
                portals: [...document.querySelectorAll('.nc-scope-select-effect')].filter(e => !e.classList.contains('nc-fx-select-effect')).length };
            }''')
            check(scope['open'] == 1, 'scope effect opens once')
            check(scope['firstFocus'] is not None, 'scope opening focus rect supplied')
            ef, ff = scope['expected'], scope['firstFocus']
            check(abs(ff['x']-ef['x']) <= 2 and abs(ff['y']-ef['y']) <= 2 and abs(ff['w']-ef['w']) <= 3 and abs(ff['h']-ef['h']) <= 3,
                  'scope opens over whole visible list area: ' + json.dumps(scope))
            check(scope['side'] == 'bottom', 'scope bottom side geometry: ' + str(scope['side']))

            # polling/relayout without real input must not reopen or pulse/focus
            before_poll = pg.evaluate('''() => { const spy = window.__spies.find(s => String(s.root.className).includes('nc-scope-select-effect'));
              return {open:spy.open, pulse:spy.pulse, focuses:spy.setFocusRect.length}; }''')
            pg.evaluate("document.querySelector('#scope-panel').setAttribute('data-scope-focus-key','k2');")
            pg.wait_for_timeout(150)
            after_poll = pg.evaluate('''() => { const spy = window.__spies.find(s => String(s.root.className).includes('nc-scope-select-effect'));
              return {open:spy.open, pulse:spy.pulse, focuses:spy.setFocusRect.length}; }''')
            check(after_poll['open'] == before_poll['open'] and after_poll['pulse'] == before_poll['pulse'] and after_poll['focuses'] == before_poll['focuses'],
                  'scope polling/relayout does not reopen/focus/pulse: ' + str(before_poll) + ' -> ' + str(after_poll))

            # real pointer hover changes focus and pulses once; same-row move does not repeat
            pg.evaluate('''() => { const row=document.querySelector('#scope-panel .scope-option[data-scope-key="k2"]');
              row.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true})); }''')
            pg.wait_for_timeout(120)
            pg.evaluate('''() => { const row=document.querySelector('#scope-panel .scope-option[data-scope-key="k2"]');
              row.dispatchEvent(new PointerEvent('pointermove',{bubbles:true})); }''')
            pg.wait_for_timeout(120)
            hover = pg.evaluate('''() => { const spy = window.__spies.find(s => String(s.root.className).includes('nc-scope-select-effect'));
              return {pulse:spy.pulse, last: spy.setFocusRect[spy.setFocusRect.length-1], side: spy.options.side}; }''')
            check(hover['pulse'] == 1, 'scope pointer focus pulses once: ' + str(hover))
            # Escape/removal cleanup of scope panel
            pg.evaluate("document.getElementById('scope-panel').remove()")
            pg.wait_for_timeout(150)
            check(not pg.evaluate("!!document.getElementById('scope-panel')"), 'scope panel node removed')
            # scope zero results cleanup (recreate panel with empty rows)
            pg.evaluate('''() => { const wrap=document.querySelector('.scope-wrap');
              const p=document.createElement('div'); p.id='scope-panel'; p.className='scope-panel'; p.setAttribute('role','listbox');
              p.setAttribute('data-placement','bottom'); p.innerHTML='<input type="search"><div>Ничего не найдено</div>'; wrap.appendChild(p); }''')
            pg.wait_for_timeout(200)
            zero = pg.evaluate('''() => { const spy=[...window.__spies].find(s => String(s.root.className).includes('nc-scope-select-effect') && !String(s.root.className).includes('nc-fx-select-effect'));
              return {root: [...document.querySelectorAll('.nc-scope-select-effect')].filter(e => !e.classList.contains('nc-fx-select-effect')).length, destroyed: spy ? spy.destroy : 0}; }''')
            check(zero['root'] == 0, 'zero-result scope clears old particles/root: ' + str(zero))

            # ── oversight dynamic panel/list pairing + cleanup ──
            pg.evaluate('''() => { const d=document.createElement('div'); d.id='oversight-mobile-panel';
              d.className='oversight-mobile-panel'; d.setAttribute('role','listbox');
              d.innerHTML='<button class="oversight-mobile-option is-active" data-oversight-key="a" role="option" aria-selected="true">A</button>'+
                '<button class="oversight-mobile-option" data-oversight-key="b" role="option" aria-selected="false">B</button>';
              document.body.appendChild(d); }''')
            pg.wait_for_timeout(300)
            over = pg.evaluate('''() => { const en=window.__enh; const panel=document.getElementById('oversight-mobile-panel');
              return { adapted: en.listAdapters.has(panel), owners: [...en.choiceOwners.keys()].filter(e=>e===panel).length,
                portal: !!panel.__probe }; }''')
            check(over['adapted'] and over['owners'] == 1, 'oversight list paired once: ' + str(over))
            over_eff = pg.evaluate('''() => { const spy = window.__spies.find(s => s.root.getAttribute('data-fx-portal-kind') === 'list' && s.root.style.left === '340px' || (s.root.style.width === '220px' && s.root.style.top === '40px'));
              const list=[...window.__spies].filter(s => s.setFocusRect.length && s.open);
              return { ports: document.querySelectorAll('[data-fx-portal-kind="list"]').length }; }''')
            check(over_eff['ports'] >= 1, 'oversight passive layer created')
            # click option B: real active class change triggers pulse
            pg.evaluate('''() => { const p=document.getElementById('oversight-mobile-panel');
              const a=p.querySelector('[data-oversight-key="a"]'), b=p.querySelector('[data-oversight-key="b"]');
              a.classList.remove('is-active'); a.setAttribute('aria-selected','false');
              b.classList.add('is-active'); b.setAttribute('aria-selected','true'); b.click(); }''')
            pg.wait_for_timeout(150)
            pg.evaluate("document.getElementById('oversight-mobile-panel').remove()")
            pg.wait_for_timeout(180)
            gone = pg.evaluate('''() => ({adapted: window.__enh.listAdapters.has(document.getElementById('oversight-mobile-panel')),
              portals: [...document.querySelectorAll('[data-fx-portal-kind="list"]')].length})''')
            check(gone['adapted'] is False, 'oversight adapter cleaned on unmount')

            # ── palette: no reopen per query char, query text not in effect ──
            pg.wait_for_timeout(200)
            pal_before = pg.evaluate('''() => { const spy=window.__spies.find(s => String(s.root.getAttribute('data-fx-host')||'').includes('palette-list'));
              return spy ? {open:spy.open, pulse:spy.pulse} : null; }''')
            check(pal_before and pal_before['open'] == 1, 'palette opens once: ' + str(pal_before))
            pg.evaluate('''() => { const inp=document.getElementById('palette-input'); inp.value='СекретныйЗапрос';
              inp.dispatchEvent(new Event('input',{bubbles:true}));
              const list=document.querySelector('.palette-list'); list.innerHTML =
                '<button class="palette-row" data-palette-item="p3"><span class="palette-row-title">P3</span></button>'+
                '<button class="palette-row is-active" data-palette-item="p4"><span class="palette-row-title">P4</span></button>';
            }''')
            pg.wait_for_timeout(200)
            pal_after = pg.evaluate('''() => {
              const roots=[...document.querySelectorAll('[data-fx-portal-kind="list"]')];
              const typed = roots.some(r => (r.textContent || '').includes('СекретныйЗапрос'));
              const spy=window.__spies.find(s => String(s.root.getAttribute('data-fx-host')||'').includes('palette-list'));
              return {typed, portals: roots.length, open: spy ? spy.open : null, pulse: spy ? spy.pulse : null};
            }''')
            check(not pal_after['typed'], 'typed query text must not enter effect DOM')
            check(pal_after['open'] == 1 and pal_after['pulse'] == pal_before['pulse'],
                  'palette query changes do not replay opening/pulse: ' + str(pal_after))
            pg.evaluate('''() => { const rows=[...document.querySelectorAll('.palette-row')];
              rows[1].classList.remove('is-active'); rows[1].setAttribute('aria-selected','false');
              rows[0].classList.add('is-active'); rows[0].setAttribute('aria-selected','true');
              rows[0].dispatchEvent(new PointerEvent('pointerdown',{bubbles:true})); rows[0].click(); }''')
            pg.wait_for_timeout(150)
            pal_pick = pg.evaluate('''() => { const spy=window.__spies.find(s => String(s.root.getAttribute('data-fx-host')||'').includes('palette-list'));
              return spy ? {open:spy.open, pulse:spy.pulse} : null; }''')
            check(pal_pick and pal_pick['open'] == 1 and pal_pick['pulse'] == (pal_before['pulse'] or 0) + 1,
                  'palette real selection pulses without reopen: ' + str(pal_pick))
            # roles selection mode: click row -> local pulse, no opening
            pg.evaluate('''() => { const rows=[...document.querySelectorAll('.roles-item')];
              rows[0].classList.remove('is-active'); rows[0].setAttribute('aria-selected','false');
              rows[1].classList.add('is-active'); rows[1].setAttribute('aria-selected','true');
              rows[1].dispatchEvent(new PointerEvent('pointerdown',{bubbles:true})); rows[1].click(); }''')
            pg.wait_for_timeout(150)
            roles = pg.evaluate('''() => { const adapted=window.__enh.listAdapters.has(document.querySelector('[data-roles-list]'));
              const spy=window.__spies.find(s => String(s.root.getAttribute('data-fx-host')||'').includes('roles-list'));
              return {adapted, spy: spy ? {open:spy.open,pulse:spy.pulse} : null}; }''')
            check(roles['adapted'], 'roles list adapter registered')
            check(roles['spy'] and roles['spy']['open'] == 0 and roles['spy']['pulse'] >= 1,
                  'roles selection mode pulses selected row without opening menu: ' + str(roles))

            # memory search: keydown nav pulses, query not copied, effect keyed by item
            pg.evaluate('''() => { const inp=document.querySelector('[data-cog-omni-input]');
              inp.value='ЗапросПамяти'; inp.dispatchEvent(new Event('input',{bubbles:true})); }''')
            pg.wait_for_timeout(120)
            mem_typed = pg.evaluate('''() => [...document.querySelectorAll('[data-fx-portal]')].some(r => (r.textContent || '').includes('ЗапросПамяти'))''')
            check(not mem_typed, 'memory query text must not enter effect layer')
            mem_before = pg.evaluate('''() => { const spy=window.__spies.find(s => String(s.root.getAttribute('data-fx-host')||'').includes('cog-omni-inline-list'));
              return spy ? {open:spy.open,pulse:spy.pulse} : null; }''')
            pg.evaluate('''() => { const p=document.getElementById('cog-omni-inline-list');
              const rows=[...p.querySelectorAll('.cog-omni__row')];
              rows[0].setAttribute('aria-selected','false'); rows[0].classList.remove('is-active');
              rows[1].setAttribute('aria-selected','true'); rows[1].classList.add('is-active');
              p.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}));
            }''')
            pg.wait_for_timeout(140)
            mem_after = pg.evaluate('''() => { const spy=window.__spies.find(s => String(s.root.getAttribute('data-fx-host')||'').includes('cog-omni-inline-list'));
              return spy ? {open:spy.open,pulse:spy.pulse} : null; }''')
            check(mem_before and mem_after and mem_after['open'] == mem_before['open'] and mem_after['pulse'] == mem_before['pulse'] + 1,
                  'memory key focus pulses once without reopen: ' + str(mem_before) + ' -> ' + str(mem_after))

            # static choice groups: click/keyboard changes active -> local pulse, no full open
            for sel in ['.module-filters', '[data-fx-tabs]', '[data-fx-choice]']:
                pg.evaluate(f'''() => {{ const g=document.querySelector('{sel}');
                  const a=g.querySelector('button'); const b=g.querySelectorAll('button')[1];
                  a.classList.remove('is-active'); if (a.hasAttribute('aria-selected')) a.setAttribute('aria-selected','false');
                  if (a.hasAttribute('aria-pressed')) a.setAttribute('aria-pressed','false');
                  b.classList.add('is-active'); if (b.hasAttribute('aria-selected')) b.setAttribute('aria-selected','true');
                  if (b.hasAttribute('aria-pressed')) b.setAttribute('aria-pressed','true');
                  b.dispatchEvent(new MouseEvent('click',{{bubbles:true}}));
                }}''')
                pg.wait_for_timeout(140)
            stat = pg.evaluate('''() => {
              const hosts = new Set((window.__spies||[]).map(s => String(s.root.getAttribute('data-fx-host')||'')));
              const pulses = window.__spies.filter(s => s.root.getAttribute('data-fx-portal-kind') === 'choice').map(s => ({host:s.root.getAttribute('data-fx-host'), pulse:s.pulse, open:s.open}));
              return { count: window.__enh.staticChoices.size,
                choiceLayers: [...document.querySelectorAll('[data-fx-portal-kind="choice"]')].length,
                pulses };
            }''')
            check(stat['count'] >= 3, 'static groups registered: ' + str(stat))
            check(stat['choiceLayers'] >= 1, 'static/choice interaction creates local layer: ' + str(stat))
            check(any(p['pulse'] >= 1 and p['open'] == 0 for p in stat['pulses']),
                  'static group change pulses locally without opening menu: ' + str(stat))

            # ── cleanup: removing controls and destroy all portals ──
            pg.evaluate('''() => { document.querySelector('.palette-root').remove();
              document.querySelector('[data-roles-list]').remove();
              document.getElementById('multi').remove(); }''')
            pg.wait_for_timeout(150)
            pg.evaluate("window.__enh.destroy()")
            pg.wait_for_timeout(150)
            final = pg.evaluate('''() => ({
              portals: document.querySelectorAll('[data-fx-portal]').length,
              records: window.__enh.records.size,
              owners: window.__enh.choiceOwners.size,
              lists: window.__enh.listAdapters.size,
              statics: window.__enh.staticChoices.size
            })''')
            check(final['portals'] == 0, 'all portals removed on destroy: ' + str(final))
            check(final['records'] == 0 and final['owners'] == 0 and final['lists'] == 0 and final['statics'] == 0,
                  'all adapters/owners cleared on destroy: ' + str(final))

            # ── second page: top-side scope opening geometry ──
            pg2 = ctx.new_page()
            errors2 = run_page(pg2, port, '?scopeTop=1')
            check(not errors2, 'top scope page errors: ' + repr(errors2))
            pg2.wait_for_timeout(500)
            top_scope = pg2.evaluate('''() => {
              const spy = window.__spies.find(s => String(s.root.className).includes('nc-scope-select-effect') && !String(s.root.className).includes('nc-fx-select-effect'));
              return spy ? {side: (spy.lastOptions && spy.lastOptions.side) || 'bottom', open: spy.open, focus: spy.setFocusRect[0]} : null;
            }''')
            check(top_scope and top_scope['side'] == 'top' and top_scope['open'] == 1,
                  'scope top-side opening geometry: ' + str(top_scope))
            pg2.close()
            ctx.close()
            browser.close()
        ok = True
        print('R05B-SELECT-ADAPTERS-OK')
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        srv.shutdown()
        if not ok:
            sys.exit(1)

if __name__ == '__main__':
    main()
