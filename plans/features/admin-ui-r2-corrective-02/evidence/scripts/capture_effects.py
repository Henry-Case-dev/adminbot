#!/usr/bin/env python3
"""Candidate visual/functional evidence capture for ADMIN-UI-R2-EFFECT-FIDELITY-CORRECTIVE-02.
Runs local fixture server + real app files in headless Chromium (SwiftShader software GL).
Writes screenshots/video/raw JSON under plans/features/admin-ui-r2-corrective-02/evidence/.
"""
import subprocess, time, sys, json, os, shutil, base64, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'; RAW = EV / 'raw'; VIDEO = EV / 'video'; LOGS = EV / 'logs'
for d in (SHOTS, RAW, VIDEO, LOGS): d.mkdir(parents=True, exist_ok=True)
PORT = 8901
BASE = f'http://127.0.0.1:{PORT}/web/'
srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open(LOGS / 'fixture_server.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(1.2)
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage',
        '--autoplay-policy=no-user-gesture-required']

def shot(page, name):
    page.screenshot(path=str(SHOTS / name))

def collect_stats(page):
    return page.evaluate("""() => {
      const sc = window.NeuralScene && NeuralScene.current;
      const st = window.NeuralScene && NeuralScene.stats ? NeuralScene.stats() : null;
      const vhs = document.querySelector('.nc-vhs');
      const vhsOut = document.querySelector('.nc-vhs-output');
      const brain = document.querySelector('.nc-brain');
      const poster = document.querySelector('img.nc-brain__poster');
      const main = document.querySelector('main.scroll-area');
      return {
        stats: st,
        shellClass: document.querySelector('.app-shell') && document.querySelector('.app-shell').className,
        dataQuality: document.querySelector('.app-shell') && document.querySelector('.app-shell').getAttribute('data-quality'),
        dataReduced: document.querySelector('.app-shell') && document.querySelector('.app-shell').getAttribute('data-reduced'),
        vhsClass: vhs && vhs.className,
        vhsOut: vhsOut ? {w: vhsOut.width, h: vhsOut.height, display: getComputedStyle(vhsOut).display, opacity: getComputedStyle(vhsOut).opacity} : null,
        vhsSrc: sc && sc.vendor && sc.vendor.vhsSource ? {w: sc.vendor.vhsSource.width, h: sc.vendor.vhsSource.height} : null,
        brainReady: brain && brain.getAttribute('data-brain-ready'),
        brainError: brain && brain.getAttribute('data-brain-error'),
        posterComplete: poster ? {complete: poster.complete, nw: poster.naturalWidth, nh: poster.naturalHeight} : null,
        scrollEngine: !!(sc && sc.vendor && sc.vendor.scrollEngine),
        main: main ? {scrollTop: main.scrollTop, scrollHeight: main.scrollHeight, clientHeight: main.clientHeight} : null,
        overlays: {
          decrypt: document.querySelectorAll('.nc-decrypt-overlay').length,
          scroll: document.querySelectorAll('.nc-scroll-overlay').length
        },
        qualitySelectors: document.querySelectorAll('.nc-top-quality, .nc-drawer-actions').length,
        hasEffectsText: document.body.innerText.indexOf('Эффекты') >= 0,
        legacyKeys: {quality: localStorage.getItem('neural.quality'), vhs: localStorage.getItem('neural.vhs')}
      };
    }""")

def set_hash(page, h, wait=60):
    page.evaluate("(h) => { location.hash = h; }", h)
    page.wait_for_timeout(wait)

def route_stats(page):
    return page.evaluate("""() => {
      const sc = NeuralScene.current;
      const items = sc && sc.vendor ? sc.vendor.revealItems : [];
      return {
        items: items.length,
        overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
        target: sc && sc._lastRevealTarget ? {
          cls: String(sc._lastRevealTarget.className || '').slice(0, 60),
          rect: (() => { const r = sc._lastRevealTarget.getBoundingClientRect(); return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}; })()
        } : null,
        itemsRects: items.map(i => i.rect ? {l: Math.round(i.rect.left), t: Math.round(i.rect.top), r: Math.round(i.rect.right), b: Math.round(i.rect.bottom)} : null)
      };
    }""")

report = {}
try:
  with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)

    # ── 1. Main desktop candidate session ────────────────────────────────
    vid_dir = pathlib.Path('/tmp/opencode/ev_video_main'); shutil.rmtree(vid_dir, ignore_errors=True)
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1,
                              record_video_dir=str(vid_dir), record_video_size={'width': 1440, 'height': 900})
    page = ctx.new_page()
    reqs = []
    page.on('request', lambda r: reqs.append(r.url))
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(BASE, wait_until='domcontentloaded')
    page.wait_for_timeout(3200)
    report['home_stats'] = collect_stats(page)
    shot(page, 'home_1440.png')

    # VHS source texture debug (safe local source, not a page screenshot)
    try:
      data_url = page.evaluate("""() => {
        const sc = NeuralScene.current;
        if (!sc || !sc.vendor || !sc.vendor.vhsSource) return null;
        return sc.vendor.vhsSource.toDataURL('image/png');
      }""")
      if data_url and ',' in data_url:
        (SHOTS / 'vhs_source_debug_1440.png').write_bytes(base64.b64decode(data_url.split(',', 1)[1]))
    except Exception as e:
      report['vhs_source_error'] = str(e)

    # VHS visible vs hidden comparison at same frame/time
    page.evaluate("() => { const v = document.querySelector('.nc-vhs'); if (v) v.dataset.origDisplay = v.style.display || ''; }")
    page.evaluate("() => { const v = document.querySelector('.nc-vhs'); if (v) v.style.display = 'none'; }")
    page.wait_for_timeout(80)
    shot(page, 'home_1440_vhs_hidden.png')
    page.evaluate("() => { const v = document.querySelector('.nc-vhs'); if (v) v.style.display = ''; }")
    page.wait_for_timeout(80)
    shot(page, 'home_1440_vhs_visible.png')

    # Brain window frames (2 poses)
    page.locator('.nc-home-brain-frame').screenshot(path=str(SHOTS / 'brain_window_1440_a.png'))
    page.wait_for_timeout(900)
    page.locator('.nc-home-brain-frame').screenshot(path=str(SHOTS / 'brain_window_1440_b.png'))

    # VHS idle frames (normal-speed trace)
    vhs_frames = []
    for i, wait_ms in enumerate([0, 1200, 1200, 1200]):
      if wait_ms: page.wait_for_timeout(wait_ms)
      name = f'vhs_idle_1440_{i}.png'
      shot(page, name)
      vhs_frames.append({'t_ms': sum([0,1200,1200,1200][:i+1]), 'file': name})
    report['vhs_idle_frames'] = vhs_frames
    report['vhs_idle_stats'] = collect_stats(page)

    # Scroll phases: move a safe hub/module block across frontier
    main_info = page.evaluate("""() => {
      const m = document.querySelector('main.scroll-area');
      return {scrollTop: m.scrollTop, scrollHeight: m.scrollHeight, clientHeight: m.clientHeight};
    }""")
    report['scroll_initial'] = main_info
    # use real wheel events for normal-speed scroll phase capture
    scroll_phases = []
    start_top = 0
    # first prewarm wait already elapsed
    page.mouse.move(800, 500)
    for i in range(5):
      page.mouse.wheel(0, 130)
      page.wait_for_timeout(90)
      name = f'scroll_phase_1440_{i}.png'
      shot(page, name)
      state = page.evaluate("""() => {
        const sc = NeuralScene.current; const out = sc.vendor.scrollOutput; const src = sc.vendor.scrollSource; const m = document.querySelector('main.scroll-area');
        let alpha = 0, total = 0;
        if (src) { const d = src.getContext('2d').getImageData(0,0,src.width,src.height).data; total=src.width*src.height; for(let i=3;i<d.length;i+=4) if(d[i]>0) alpha++; }
        return {top: m.scrollTop, vis: out && getComputedStyle(out).visibility, clip: out && out.style.clipPath,
                src: src ? {w: src.width, h: src.height, alpha, total} : null,
                settling: sc._scrollSettling, cached: sc._scrollCache ? sc._scrollCache.size : 0};
      }""")
      scroll_phases.append({'phase': i, 'file': name, **state})
    report['scroll_phases'] = scroll_phases
    # settle clean check
    page.wait_for_timeout(900)
    report['scroll_settled'] = page.evaluate("""() => {
      const sc = NeuralScene.current; const out = sc.vendor.scrollOutput;
      const m = document.querySelector('main.scroll-area');
      return {top: m.scrollTop, vis: out && out.style.visibility, settling: sc._scrollSettling,
              decryptOverlays: document.querySelectorAll('.nc-decrypt-overlay').length};
    }""")
    shot(page, 'scroll_settled_1440.png')
    # reverse direction
    page.mouse.wheel(0, -260)
    page.wait_for_timeout(160)
    report['scroll_reverse'] = page.evaluate("""() => {
      const sc = NeuralScene.current; const out = sc.vendor.scrollOutput; const m = document.querySelector('main.scroll-area');
      return {top: m.scrollTop, vis: out && getComputedStyle(out).visibility, settling: sc._scrollSettling};
    }""")
    shot(page, 'scroll_reverse_1440.png')

    # Decrypt phases on real route changes
    routes = ['#/modules', '#/ai', '#/memory', '#/access', '#/permsoc']
    report['decrypt_routes'] = []
    for r in routes:
      set_hash(page, r, 80)
      phases = []
      for label, wait_ms in [('080', 0), ('160', 80), ('260', 100), ('420', 160), ('800', 380)]:
        if wait_ms: page.wait_for_timeout(wait_ms)
        rs = route_stats(page)
        phases.append({'at': label, **rs})
        if label in ('160', '260'):
          shot(page, f'decrypt_{r.strip("#/").replace("/","_")}_{label}ms_1440.png')
      report['decrypt_routes'].append({'route': r, 'phases': phases})
      page.wait_for_timeout(800)
    report['decrypt_after_all'] = route_stats(page)

    # Modules layout metrics
    set_hash(page, '#/modules', 1200)
    modules_metrics = page.evaluate("""() => {
      const cat = document.querySelector('.module-catalog');
      const groups = [...document.querySelectorAll('.module-group')].map(g => {
        const cards = [...g.querySelectorAll('.module-card')];
        const rects = cards.map(c => c.getBoundingClientRect());
        const gRect = g.getBoundingClientRect();
        const rows = {};
        rects.forEach(r => { const k = Math.round(r.top); rows[k] = (rows[k]||0)+1; });
        return {id: g.getAttribute('data-module-group'), n: cards.length,
                rowCounts: Object.values(rows), maxRight: Math.max(...rects.map(r=>r.right)), left: gRect.left, right: gRect.right,
                widths: rects.slice(0,6).map(r=>Math.round(r.width)),
                minFont: Math.min(...cards.map(c => parseFloat(getComputedStyle(c.querySelector('.module-card-checked') || c).fontSize) || 99)),
                overflow: cards.some(c => c.scrollWidth > c.clientWidth + 1)};
      });
      const catRect = cat && cat.getBoundingClientRect();
      return {groups, cat: catRect && {left: Math.round(catRect.left), right: Math.round(catRect.right), width: Math.round(catRect.width)},
              docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
              effectiveMode: NeuralScene.stats().effective};
    }""")
    report['modules_metrics'] = modules_metrics
    shot(page, 'modules_1440.png')

    # PERMsoc global compact state
    set_hash(page, '#/permsoc', 1200)
    permsoc = page.evaluate("""() => {
      const nochat = document.querySelector('.permsoc-nochat');
      const search = document.querySelector('[data-config-search]');
      const emptySearch = document.querySelector('[data-empty-search]');
      const bodyText = document.body.innerText;
      const r = nochat && nochat.getBoundingClientRect();
      return {
        hasNochat: !!nochat, nochatH: r ? Math.round(r.height) : null,
        nochatText: nochat ? nochat.innerText.trim() : '',
        hasPickChat: !!document.querySelector('[data-permsoc-pick-chat]'),
        configSearchVisible: !!(search && search.getBoundingClientRect().height > 0),
        roleDeniedText: /скрыты для вашей роли/i.test(bodyText),
        emptySearchVisible: !!(emptySearch && emptySearch.getBoundingClientRect().height > 0),
        docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1
      };
    }""")
    report['permsoc_global'] = permsoc
    shot(page, 'permsoc_global_1440.png')

    # Cognitive map single-flight / state
    set_hash(page, '#/', 1800)
    report['cog_map'] = page.evaluate("""() => {
      const map = document.querySelector('[data-cog-map]');
      const skeleton = document.querySelector('[data-cog-skeleton]');
      const state = document.querySelector('[data-cog-state]');
      return {
        hasMap: !!map, mapState: map && map.getAttribute('data-cog-state'),
        skeletonCount: document.querySelectorAll('[data-cog-skeleton]').length,
        skeletonText: skeleton ? skeleton.innerText.trim() : '',
        stateText: state ? state.innerText.trim() : '',
        cogRequestCount: performance.getEntriesByType('resource').filter(e => e.name.indexOf('/api/memory/cognitive-map') >= 0).length
      };
    }""")

    # Particle Select: scope selector open / keyboard choose / escape
    set_hash(page, '#/modules', 1000)
    page.locator('.scope-trigger').click()
    page.wait_for_timeout(320)
    select_open = page.evaluate("""() => {
      const pop = document.querySelector('.cui-ps-popup');
      const stage = document.querySelector('.cui-ps-stage');
      const canvas = document.querySelector('.cui-ps-canvas');
      const scope = document.querySelector('#scope-panel');
      return {
        popup: !!pop, stage: !!stage, canvas: !!canvas,
        popupRect: pop ? (() => { const r = pop.getBoundingClientRect(); return {l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom)}; })() : null,
        options: pop ? pop.querySelectorAll('.cui-ps-option').length : 0,
        scopePanelOptions: scope ? scope.querySelectorAll('.scope-option').length : 0,
        triggerAria: document.querySelector('.scope-trigger') && document.querySelector('.scope-trigger').getAttribute('aria-expanded')
      };
    }""")
    report['select_scope_open'] = select_open
    shot(page, 'select_scope_open_1440.png')
    page.keyboard.press('Escape')
    page.wait_for_timeout(300)
    report['select_scope_escape'] = page.evaluate("() => ({popup: !!document.querySelector('.cui-ps-popup'), scopeOpen: !!document.querySelector('#scope-panel')})")
    shot(page, 'select_scope_closed_1440.png')
    # open and pick second chat via native scope option (keyboard-like flow on scope list)
    page.locator('.scope-trigger').click()
    page.wait_for_timeout(240)
    opts = page.locator('#scope-panel .scope-option')
    opt_count = opts.count()
    chosen = None
    if opt_count > 1:
      chosen = opts.nth(1).inner_text()[:40]
      opts.nth(1).click()
      page.wait_for_timeout(420)
    report['select_scope_chosen'] = {
      'options': opt_count, 'chosen': chosen,
      'scopeName': page.evaluate("() => { const e=document.querySelector('.scope-name'); return e?e.innerText.trim():null; }"),
      'popups': page.evaluate("() => document.querySelectorAll('.cui-ps-popup').length")
    }
    # select elements on this page (real functional Particle Select regression)
    report['native_selects'] = page.evaluate("""() => [...document.querySelectorAll('select')].slice(0,8).map(s => ({
      cls: String(s.className||'').slice(0,30), disabled: s.disabled,
      opts: s.options.length, groups: s.querySelectorAll('optgroup').length,
      root: !!s.closest('.nc-native-select-root'), cui: !!s.closest('.nc-native-select-root')?.querySelector('.cui-ps')
    }))""")

    # Rapid route transitions cleanup
    rapid_start = time.time()
    for i in range(50):
      h = ['#/modules', '#/ai', '#/memory', '#/access'][i % 4]
      page.evaluate("(h) => { location.hash = h; }", h)
      page.wait_for_timeout(15)
    page.wait_for_timeout(700)
    report['rapid_transitions_50'] = {
      'overlays': page.evaluate("() => document.querySelectorAll('.nc-decrypt-overlay').length"),
      'items': page.evaluate("() => NeuralScene.current.vendor.revealItems.length"),
      'pending': page.evaluate("() => (NeuralScene.current.vendor.revealPending||[]).length"),
      'elapsed_ms': round((time.time() - rapid_start) * 1000)
    }
    report['errors_main'] = errors
    page.close()
    ctx.close()
    # copy video
    vids = list(vid_dir.glob('*.webm'))
    if vids:
      shutil.copy2(vids[0], VIDEO / 'candidate_desktop_normal_speed_1440.webm')

    # ── 2. Q01 legacy preference matrix + reduced motion ─────────────────
    matrix = []
    profiles = [
        ('clean', {}),
        ('quality_off', {'neural.quality': 'off'}),
        ('quality_light', {'neural.quality': 'light'}),
        ('quality_full', {'neural.quality': 'full'}),
        ('vhs_off', {'neural.vhs': '0'}),
        ('combined_old', {'neural.quality': 'off', 'neural.vhs': '0'}),
    ]
    for name, prefs in profiles:
      c = browser.new_context(viewport={'width': 1440, 'height': 900})
      if prefs:
        js = ';'.join([f"localStorage.setItem({json.dumps(k)}, {json.dumps(v)})" for k, v in prefs.items()])
        c.add_init_script(f"if (window === window.top) {{ try {{ {js}; }} catch(e) {{}} }}")
      pg = c.new_page()
      pg.goto(BASE, wait_until='domcontentloaded')
      pg.wait_for_timeout(2300)
      info = pg.evaluate("""() => {
        const sc = NeuralScene.current; const st = NeuralScene.stats && NeuralScene.stats();
        return {
          effective: st && st.effective,
          vhsEngine: sc && !!sc.vendor.vhs,
          vhsClass: document.querySelector('.nc-vhs') && document.querySelector('.nc-vhs').className,
          scrollEngine: !!(sc && sc.vendor && sc.vendor.scrollEngine),
          brainReady: document.querySelector('.nc-brain') && document.querySelector('.nc-brain').getAttribute('data-brain-ready'),
          qualitySelectors: document.querySelectorAll('.nc-top-quality, .nc-drawer-actions').length,
          vhsOut: document.querySelector('.nc-vhs-output') && document.querySelector('.nc-vhs-output').width,
          legacyQuality: localStorage.getItem('neural.quality'),
          legacyVhs: localStorage.getItem('neural.vhs')
        };
      }""")
      matrix.append({'profile': name, 'prefs': prefs, **info})
      c.close()
    report['q01_matrix'] = matrix

    # Reduced motion context
    c = browser.new_context(viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
    pg = c.new_page()
    pg.goto(BASE, wait_until='domcontentloaded')
    pg.wait_for_timeout(2800)
    reduced_info = pg.evaluate("""() => {
      const sc = NeuralScene.current; const st = NeuralScene.stats && NeuralScene.stats();
      const vhsOut = document.querySelector('.nc-vhs-output');
      const p = document.querySelector('img.nc-brain__poster');
      return {
        effective: st && st.effective, reduced: st && st.reduced,
        vhsOutput: vhsOut ? {display: getComputedStyle(vhsOut).display, vis: getComputedStyle(vhsOut).visibility} : null,
        vhsClass: document.querySelector('.nc-vhs') && document.querySelector('.nc-vhs').className,
        scrollEngine: !!(sc && sc.vendor && sc.vendor.scrollEngine),
        brainReady: document.querySelector('.nc-brain') && document.querySelector('.nc-brain').getAttribute('data-brain-ready'),
        poster: p ? {complete: p.complete, nw: p.naturalWidth, visible: getComputedStyle(p).visibility, opacity: getComputedStyle(p).opacity} : null,
        qualitySelectors: document.querySelectorAll('.nc-top-quality, .nc-drawer-actions').length,
        canvasFrames: st && st.frames
      };
    }""")
    report['reduced_motion'] = reduced_info
    shot(pg, 'home_reduced_motion_1440.png')
    c.close()

    # ── 3. Mobile 390 + 320 + drawer + modules/permsoc ───────────────────
    for width, height, tag in [(390, 844, '390'), (320, 720, '320')]:
      c = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1)
      pg = c.new_page()
      pg.goto(BASE, wait_until='domcontentloaded')
      pg.wait_for_timeout(2400)
      shot(pg, f'home_{tag}.png')
      info = {'width': width, 'home': pg.evaluate("""() => ({
        qualitySelectors: document.querySelectorAll('.nc-top-quality, .nc-drawer-actions').length,
        docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        bodyOverflow: document.body.scrollWidth > window.innerWidth + 1,
        brainOrder: getComputedStyle(document.querySelector('.nc-home-brain-frame') || document.body).order,
        drawerBtn: !!document.querySelector('[data-drawer-toggle], .header-nav-btn, [data-mobile-nav]')
      })""")}
      # open drawer / modules / permsoc
      pg.evaluate("() => { location.hash = '#/modules'; }")
      pg.wait_for_timeout(900)
      shot(pg, f'modules_{tag}.png')
      info['modules'] = pg.evaluate("""() => ({
        docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        cards: document.querySelectorAll('.module-card').length,
        minFont: Math.min(...[...document.querySelectorAll('.module-card *')].map(e => parseFloat(getComputedStyle(e).fontSize) || 99).filter(x => x < 99))
      })""")
      pg.evaluate("() => { location.hash = '#/permsoc'; }")
      pg.wait_for_timeout(900)
      shot(pg, f'permsoc_{tag}.png')
      info['permsoc'] = pg.evaluate("""() => ({
        docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        nochat: !!document.querySelector('.permsoc-nochat'),
        roleDeniedText: /скрыты для вашей роли/i.test(document.body.innerText)
      })""")
      report[f'mobile_{tag}'] = info
      c.close()

    # ── 4. Scroll normal-speed video (separate context) ──────────────────
    vid_dir2 = pathlib.Path('/tmp/opencode/ev_video_scroll'); shutil.rmtree(vid_dir2, ignore_errors=True)
    c = browser.new_context(viewport={'width': 1440, 'height': 900}, record_video_dir=str(vid_dir2),
                            record_video_size={'width': 1440, 'height': 900})
    pg = c.new_page()
    pg.goto(BASE, wait_until='domcontentloaded')
    pg.wait_for_timeout(2200)
    pg.mouse.move(800, 480)
    for _ in range(10):
      pg.mouse.wheel(0, 120)
      pg.wait_for_timeout(110)
    pg.wait_for_timeout(1200)
    for _ in range(6):
      pg.mouse.wheel(0, -120)
      pg.wait_for_timeout(110)
    pg.wait_for_timeout(800)
    pg.close(); c.close()
    vids = list(vid_dir2.glob('*.webm'))
    if vids:
      shutil.copy2(vids[0], VIDEO / 'candidate_scroll_normal_speed_1440.webm')

    browser.close()
finally:
  try: srv.terminate()
  except Exception: pass

(RAW / 'effects_capture.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
print('capture done: effects_capture.json')
