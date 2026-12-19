#!/usr/bin/env python3
"""Round-3 corrective verification capture for the remaining independent
round-2 blockers (U02 timeout/network/scope switch, mobile responsive skeleton,
duplicate error UI) against the real candidate web/ via local fixture and
headless Chromium/SwiftShader. Writes only evidence/raw/round3_capture.json and
shots/; no production/network writes.
"""
import subprocess, time, sys, json, os, shutil, pathlib, urllib.request, urllib.parse, base64
from playwright.sync_api import sync_playwright
sys.stdout.reconfigure(line_buffering=True)

ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'; RAW = EV / 'raw'; VIDEO = EV / 'video'; FRAMES = EV / 'frames'
for d in (SHOTS, RAW, VIDEO, FRAMES): d.mkdir(parents=True, exist_ok=True)
PORT = 8973
BASE = f'http://127.0.0.1:{PORT}/web/'
API = f'http://127.0.0.1:{PORT}'
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage',
        '--autoplay-policy=no-user-gesture-required']


def chat_of_url(url):
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    vals = q.get('chat_id')
    return vals[0] if vals else None

def post(path, body=None):
    data = json.dumps(body or {}).encode()
    req = urllib.request.Request(API + path, data=data,
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        return urllib.request.urlopen(req, timeout=5).read().decode()
    except Exception as e:
        return str(e)

def reset():
    return post('/__test/reset')
def fault(**kw):
    return post('/__test/fault', kw)
def shot(page, name, locator=None):
    path = str(SHOTS / name)
    if locator is not None:
        locator.screenshot(path=path, type='jpeg', quality=78)
    else:
        page.screenshot(path=path, type='jpeg', quality=78)
def ready(page, hash_route=''):
    page.goto(BASE + hash_route, wait_until='domcontentloaded')
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)

COG_READ = """() => {
  const map = document.querySelector('[data-cog-map]');
  const errEls = Array.from(document.querySelectorAll('[data-cog-load-error]'))
    .filter(e => e.getBoundingClientRect().width > 0)
    .map(e => e.innerText.replace(/\\s+/g, ' ').trim());
  const retryEls = Array.from(document.querySelectorAll('[data-cog-load-retry]'))
    .filter(e => e.getBoundingClientRect().width > 0)
    .map(e => e.innerText.trim());
  const skeleton = document.querySelector('[data-cog-skeleton]');
  const vm = window.__adminbotVm || {};
  const st = vm.cognitionGraphData || null;
  return {
    mapState: map ? map.getAttribute('data-cog-state') : null,
    errorCount: errEls.length, errors: errEls, retryCount: retryEls.length, retryLabels: retryEls,
    error: errEls[0] || null,
    skeleton: !!skeleton && skeleton.getBoundingClientRect().height > 0,
    skeletonText: skeleton ? skeleton.innerText.replace(/\\s+/g, ' ').trim().slice(0, 100) : null,
    busy: vm._cogGraphBusy === true, loading: vm.cognitionGraphLoading === true,
    busyChat: vm._cogGraphBusyChat == null ? null : vm._cogGraphBusyChat,
    busyGen: vm._cogGraphBusyGen == null ? null : vm._cogGraphBusyGen,
    gen: vm._cogChatGen, chatId: vm.activeChatId == null ? null : vm.activeChatId,
    data: !!st, nodes: st && st.nodes ? st.nodes.length : 0,
    titles: st && st.nodes ? st.nodes.map(n => n.title) : null,
    scope: st ? st.scope : null,
    hasCanvas: !!(map && map.querySelector('canvas')),
    mapText: (map || document.body).innerText.replace(/\\s+/g, ' ').slice(0, 320),
  };
}"""

def pick_chat(page, title):
    page.locator('.scope-trigger').click(timeout=4000)
    page.wait_for_selector('#scope-panel', timeout=4000)
    page.locator('#scope-panel .scope-option').filter(has_text=title).first.click(timeout=3000)
    page.wait_for_timeout(250)

def wait_decrypt_idle(page, timeout=5000):
    try:
        page.wait_for_function("""() => {
          const sc = window.NeuralScene && NeuralScene.current;
          return !document.querySelector('.nc-decrypt-overlay') &&
            (!sc || !sc.vendor || (sc.vendor.revealItems || []).length === 0);
        }""", timeout=timeout)
    except Exception:
        pass
    page.wait_for_timeout(150)

def geom_js():
    return """() => {
      const pre = arguments[0];
      return null;
    }"""

GEOM = """(sel) => {
  const pre = document.querySelector(sel);
  if (!pre) return { missing: true };
  const r = pre.getBoundingClientRect();
  const pr = pre.parentElement.getBoundingClientRect();
  const lines = pre.textContent.split('\\n');
  const cs = getComputedStyle(pre);
  const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
  const box = pre.closest('.nc-map-skeleton, .nc-ai-loading, .nc-module-loading, .nc-palette-loading') || pre.parentElement;
  return {
    vw: innerWidth, vh: innerHeight,
    lines: lines.length,
    colsMax: Math.max(...lines.map(l => l.length)),
    colsMin: Math.min(...lines.map(l => l.length)),
    lineWidths: [...new Set(lines.map(l => l.length))],
    fontSize: cs.fontSize, lineHeight: lh, maxHeight: cs.maxHeight, overflow: cs.overflow,
    sw: pre.scrollWidth, cw: pre.clientWidth, sh: pre.scrollHeight, ch: pre.clientHeight,
    rect: { x: Math.round(r.x), w: Math.round(r.width), h: Math.round(r.height), right: Math.round(r.right), left: Math.round(r.left) },
    parent: { x: Math.round(pr.x), w: Math.round(pr.width), right: Math.round(pr.right) },
    clippedHoriz: pre.scrollWidth > pre.clientWidth + 1,
    clippedVert: pre.scrollHeight > pre.clientHeight + 1,
    parentOverflow: r.right > pr.right + 1.5 || r.left < pr.left - 1.5,
    viewportOverflow: r.right > innerWidth + 1.5 || r.left < -1.5,
    docOverflow: document.documentElement.scrollWidth > innerWidth + 2,
    boxOverflow: box ? box.scrollWidth > box.clientWidth + 1 : null,
    visibleRows: Math.max(0, Math.round(pre.clientHeight / lh)),
    visibleShimmer: /[░▒▓·]/.test(lines.slice(0, Math.max(1, Math.round(pre.clientHeight / lh))).join('\\n')),
    allShimmer: /[░▒▓·]/.test(pre.textContent),
    overlayItems: (window.NeuralScene && NeuralScene.current && NeuralScene.current.vendor)
      ? (NeuralScene.current.vendor.revealItems || []).length : 0,
    overlayDom: document.querySelectorAll('.nc-decrypt-overlay').length,
  };
}"""

def compress_video(src, dst, crf=36):
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-i', str(src),
           '-vf', 'scale=1280:-2:flags=lanczos', '-c:v', 'libvpx-vp9',
           '-b:v', '0', '-crf', str(crf), '-row-mt', '1', '-an', str(dst)]
    subprocess.run(cmd, check=True, timeout=180)

srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open('/tmp/opencode/round3_fixture.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(1.2)
report = {'captured_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
          'previous_candidate_head': '95ac044cb51c3bd2013baeb67d314a2e11343f51'}
tmpdir = pathlib.Path('/tmp/opencode/round3_video'); shutil.rmtree(tmpdir, ignore_errors=True); tmpdir.mkdir(parents=True)
try:
  with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)

    # ══ A. Cognitive map: 503/500/retry, network abort, timeout, scope ══════
    report['cog'] = {}
    # A1. 503 -> 500 -> recovery, single error+retry UI
    print('STAGE A1', flush=True)
    reset(); fault(cog_http=503)
    c = browser.new_context(viewport={'width': 1440, 'height': 900}); page = c.new_page()
    errs = []; page.on('pageerror', lambda e: errs.append(str(e)))
    ready(page)
    page.wait_for_selector('[data-cog-load-error]', state='visible', timeout=10000)
    page.wait_for_timeout(350)
    page.evaluate("() => document.querySelector('[data-cog-map]')?.scrollIntoView({block:'center'})")
    page.wait_for_timeout(250)
    r503 = page.evaluate(COG_READ)
    shot(page, 'round2_cog_503_1440.jpg')
    fault(cog_http=500)
    page.locator('[data-cog-load-retry]').first.click()
    page.wait_for_function("() => (window.__adminbotVm?.cogLoadError?.message||'').indexOf('500') >= 0", timeout=6000)
    page.wait_for_timeout(350)
    r500 = page.evaluate(COG_READ)
    shot(page, 'cog_map_error_1440.jpg')
    fault(cog_http=0)
    page.locator('[data-cog-load-retry]').first.click()
    page.wait_for_function("() => !!window.__adminbotVm?.cognitionGraphData?.nodes?.length", timeout=10000)
    page.wait_for_timeout(700)
    rrec = page.evaluate(COG_READ)
    shot(page, 'cog_map_recovered_1440.jpg')
    report['cog']['http503_500_recovered'] = {'http503': r503, 'http500': r500, 'recovered': rrec, 'errors': errs[:4]}
    c.close()

    print('STAGE A2', flush=True)
    # A2. network abort -> Russian reason, retry works
    reset()
    c = browser.new_context(viewport={'width': 1440, 'height': 900}); page = c.new_page()
    page.route('**/api/memory/cognitive-map*', lambda route: route.abort())
    ready(page)
    page.wait_for_selector('[data-cog-load-error]', state='visible', timeout=10000)
    page.wait_for_timeout(350)
    net_err = page.evaluate(COG_READ)
    page.unroute('**/api/memory/cognitive-map*')
    page.locator('[data-cog-load-retry]').first.click()
    page.wait_for_function("() => !!window.__adminbotVm?.cognitionGraphData?.nodes?.length", timeout=10000)
    page.wait_for_timeout(600)
    net_rec = page.evaluate(COG_READ)
    shot(page, 'round3_cog_network_recovered_1440.jpg')
    report['cog']['networkAbort'] = {'errorState': net_err, 'recovered': net_rec}
    c.close()

    print('STAGE A3', flush=True)
    # A3. hung request -> bounded timeout -> visible error+retry -> recovery
    reset(); fault(cog_delay_ms=30000)
    c = browser.new_context(viewport={'width': 1440, 'height': 900}); page = c.new_page()
    req_times = []
    page.on('request', lambda req: req_times.append(time.time()) if '/api/memory/cognitive-map' in req.url else None)
    ready(page)
    page.wait_for_selector('[data-cog-load-error]', state='visible', timeout=16000)
    t_err = time.time()
    timeout_state = page.evaluate(COG_READ)
    page.evaluate("() => document.querySelector('[data-cog-map]')?.scrollIntoView({block:'center'})")
    page.wait_for_timeout(200)
    shot(page, 'round3_cog_timeout_error_1440.jpg')
    fault(cog_delay_ms=0)
    page.locator('[data-cog-load-retry]').first.click()
    page.wait_for_function("() => !!window.__adminbotVm?.cognitionGraphData?.nodes?.length", timeout=8000)
    page.wait_for_timeout(700)
    timeout_rec = page.evaluate(COG_READ)
    shot(page, 'round3_cog_timeout_recovered_1440.jpg')
    report['cog']['timeout'] = {
      'requestSeen': bool(req_times),
      'timeoutMsExpected': 8000,
      'elapsedRequestToErrorMs': round((t_err - req_times[0]) * 1000) if req_times else None,
      'errorState': timeout_state, 'recovered': timeout_rec,
    }
    c.close()

    print('STAGE A4', flush=True)
    # A4. global -> first chat immediate request + owner tokens + clear/replace + cache/remount
    reset(); fault(cog_delay_by_chat={'global': 60, '-1001987654321': 1800})
    c = browser.new_context(viewport={'width': 1440, 'height': 900}); page = c.new_page()
    scope_reqs = []; scope_failed = []
    page.on('request', lambda req: scope_reqs.append({
      'url': req.url, 'chat': chat_of_url(req.url), 't': time.time()
    }) if '/api/memory/cognitive-map' in req.url else None)
    page.on('requestfailed', lambda req: scope_failed.append({
      'url': req.url, 'chat': chat_of_url(req.url)
    }) if '/api/memory/cognitive-map' in req.url else None)
    ready(page)
    page.wait_for_function("() => !!window.__adminbotVm?.cognitionGraphData?.nodes?.length", timeout=8000)
    page.wait_for_timeout(250)
    global_state = page.evaluate(COG_READ)
    page.locator('.scope-trigger').click(timeout=4000)
    page.wait_for_selector('#scope-panel', timeout=4000)
    opt = page.locator('#scope-panel .scope-option').filter(has_text='Тестовая').first
    t_pick = time.time()
    opt.click(timeout=3000)
    page.wait_for_timeout(350)
    mid = page.evaluate(COG_READ)
    # wait for chat request start event and measure
    t_wait = time.time()
    while not any(r['chat'] == '-1001987654321' for r in scope_reqs) and time.time() - t_wait < 2.5:
        page.wait_for_timeout(30)
    chat_req = next((r for r in scope_reqs if r['chat'] == '-1001987654321'), None)
    page.wait_for_function("() => { const d=window.__adminbotVm?.cognitionGraphData; return !!(d && d.nodes && d.nodes[0] && /ЧАТ|CHAT1/.test((d.nodes[0].title||'') + (d.scope?.chatId||''))); }", timeout=8000)
    page.wait_for_timeout(700)
    final = page.evaluate(COG_READ)
    shot(page, 'round3_scope_switch_chat_1440.jpg')
    reqs_after_loaded = len(scope_reqs)
    # cache/remount/return: no duplicate request within fresh window
    page.evaluate("() => { location.hash = '#/modules'; }"); page.wait_for_timeout(350)
    page.evaluate("() => { location.hash = '#/'; }")
    try:
        page.wait_for_function("() => !!(window.__adminbotVm && window.__adminbotVm.cognitionNetwork && document.querySelector('[data-cog-map] canvas'))", timeout=6000)
    except Exception:
        pass
    page.wait_for_timeout(300)
    remount_state = page.evaluate(COG_READ)
    reqs_after_remount = len(scope_reqs)
    # explicit refresh/retry works after fault removed
    fault(cog_delay_by_chat={})
    try:
        page.locator('[data-cog-map] button[aria-label="Обновить карту"]').first.click(timeout=2500)
    except Exception:
        page.evaluate("() => window.__adminbotVm.loadCognitionGraph({force:true})")
    page.wait_for_timeout(1200)
    refresh_state = page.evaluate(COG_READ)
    report['cog']['scopeSwitch'] = {
      'global': global_state,
      'midWhileChatPending': mid,
      'pickToRequestMs': round((chat_req['t'] - t_pick) * 1000) if chat_req else None,
      'requests': [{'chat': r['chat'], 'tRelMs': round((r['t'] - t_pick) * 1000)} for r in scope_reqs],
      'failed': scope_failed,
      'final': final,
      'remountState': remount_state,
      'requestsAfterLoaded': reqs_after_loaded,
      'requestsAfterRemount': reqs_after_remount,
      'freshCacheReused': reqs_after_remount == reqs_after_loaded,
      'refreshState': refresh_state,
    }
    c.close()

    print('STAGE A5', flush=True)
    # A5. two-chat delayed race + abort stale chat1 + chat2 owner preserved
    reset(); fault(cog_delay_by_chat={'global': 50, '-1001987654321': 3000, '-1001987654322': 5000})
    c = browser.new_context(viewport={'width': 1440, 'height': 900}); page = c.new_page()
    page.add_init_script("""(() => {
      window.__r3fetch = [];
      const of = window.fetch;
      window.fetch = function(input, init) {
        const rec = { url: String(input && input.url ? input.url : input), aborted: false, done: false, error: null };
        window.__r3fetch.push(rec);
        if (init && init.signal) {
          if (init.signal.aborted) rec.aborted = true;
          else init.signal.addEventListener('abort', () => { rec.aborted = true; });
        }
        return of.apply(this, arguments).then(r => { rec.done = true; return r; },
          e => { rec.error = String(e); throw e; });
      };
    })()""")
    race_reqs = []; race_failed = []
    page.on('request', lambda req: race_reqs.append({
      'url': req.url, 'chat': chat_of_url(req.url), 't': time.time()
    }) if '/api/memory/cognitive-map' in req.url else None)
    page.on('requestfailed', lambda req: race_failed.append({
      'url': req.url, 'chat': chat_of_url(req.url)
    }) if '/api/memory/cognitive-map' in req.url else None)
    ready(page); print('A5 ready', flush=True)
    page.wait_for_function("() => !!window.__adminbotVm?.cognitionGraphData?.nodes?.length", timeout=8000)
    print('A5 global loaded', flush=True)
    page.wait_for_timeout(200)
    pick_chat(page, 'Тестовая'); print('A5 picked chat1', flush=True)
    t_wait = time.time()
    while not any(r['chat'] == '-1001987654321' for r in race_reqs) and time.time() - t_wait < 2.0:
        page.wait_for_timeout(25)
    print('A5 requests1', race_reqs, flush=True)
    pick_chat(page, 'Мастерская'); print('A5 picked chat2', flush=True)
    page.wait_for_timeout(450)
    mid_race = page.evaluate(COG_READ); print('A5 mid', mid_race.get('busyChat'), mid_race.get('data'), flush=True)
    page.wait_for_timeout(300)
    after_abort = page.evaluate(COG_READ)
    fetch_log_mid = page.evaluate("() => (window.__r3fetch || []).filter(r => r.url.indexOf('/api/memory/cognitive-map') >= 0)")
    print('A5 after abort', race_failed, fetch_log_mid, flush=True)
    failed_now = list(race_failed)
    page.wait_for_function("() => { const d=window.__adminbotVm?.cognitionGraphData; return !!(d && d.nodes && d.nodes[0] && /CHAT2/.test(d.nodes[0].title||'')); }", timeout=12000)
    print('A5 chat2 loaded', flush=True)
    page.wait_for_timeout(600)
    final_race = page.evaluate(COG_READ)
    fetch_log = page.evaluate("() => (window.__r3fetch || []).filter(r => r.url.indexOf('/api/memory/cognitive-map') >= 0)")
    shot(page, 'round3_scope_race_chat2_1440.jpg')
    report['cog']['twoChatRace'] = {
      'mid': mid_race, 'afterAbort': after_abort, 'final': final_race,
      'requests': [{'chat': r['chat']} for r in race_reqs],
      'failed': failed_now,
      'fetchLogMid': fetch_log_mid,
      'fetchLog': fetch_log,
    }
    c.close()

    print('STAGE B start', flush=True)
    # ══ B. Responsive skeleton geometry at 1440/768/390/320 ════════════════
    report['skeleton'] = {}
    SKELS = [
      ('map', '#/', '[data-cog-skeleton] .nc-ascii-recipe'),
      ('ai', '#/ai', '.nc-ai-loading .nc-ascii-recipe'),
      ('modules', '#/modules', '.nc-module-loading .nc-ascii-recipe:nth-of-type(2)'),
      ('palette', '#/palette', '[data-palette-loading] .nc-ascii-recipe:nth-of-type(2)'),
    ]
    for w, h, tag in [(1440, 900, '1440'), (768, 1024, '768'), (390, 844, '390'), (320, 720, '320')]:
      report['skeleton'][tag] = {}
      print('STAGE B viewport', tag, flush=True)
      reset(); fault(config_delay_ms=18000, summary_delay_ms=18000, status_delay_ms=18000, cog_delay_ms=18000)
      if tag in ('390', '320'):
        c = browser.new_context(viewport={'width': w, 'height': h}, has_touch=True, is_mobile=True)
      else:
        c = browser.new_context(viewport={'width': w, 'height': h})
      page = c.new_page()
      page.goto(BASE, wait_until='domcontentloaded')
      page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)
      page.wait_for_selector(SKELS[0][2], timeout=8000)
      for kind, hash_route, sel in SKELS:
        print('STAGE B', tag, kind, flush=True)
        if kind == 'palette':
          page.wait_for_timeout(350)
          page.keyboard.press('Control+k')
          page.wait_for_selector(sel, timeout=5000)
        elif kind != 'map':
          page.evaluate("(h) => { location.hash = h; }", hash_route)
          page.wait_for_selector(sel, timeout=8000)
        page.wait_for_timeout(350)  # allow ResizeObserver/fit recompute
        geom = page.evaluate(GEOM, sel)
        page.wait_for_timeout(650)
        wait_decrypt_idle(page, 2500)
        geom['afterCleanup'] = page.evaluate(GEOM, sel)
        if kind == 'ai' and tag == '1440':
          shot(page, 'round2_skeleton_ai_1440.jpg')
          try:
            page.locator('.nc-ai-loading').screenshot(path=str(SHOTS / 'skeleton_ai_crop_1440.jpg'), type='jpeg', quality=78)
          except Exception:
            pass
        shot(page, f'r3_skeleton_{kind}_{tag}.jpg')
        report['skeleton'][tag][kind] = geom
        if kind == 'palette':
          page.keyboard.press('Escape')
          page.wait_for_timeout(150)
      c.close()
    # Restore short delays for remaining tests
    print('STAGE B done', flush=True)
    reset()

    print('STAGE C start', flush=True)
    # ══ C. Decrypt neutral target / input hole verification ════════════════
    reset()
    c = browser.new_context(viewport={'width': 1440, 'height': 900}); page = c.new_page()
    page.add_init_script("""(() => {
      window.__r3rev = { picks: [], reveals: [] };
      window.addEventListener('DOMContentLoaded', () => {});
    })()""")
    ready(page); page.wait_for_timeout(1800)
    page.evaluate("""() => {
      const sc = window.NeuralScene && NeuralScene.current;
      if (!sc) return;
      const op = sc._pickRevealElement.bind(sc);
      sc._pickRevealElement = function(el) {
        const out = op(el);
        window.__r3rev.picks.push({
          input: el && (el.tagName + '.' + String(el.className || '').slice(0, 60)),
          target: out && (out.tagName + '.' + String(out.className || '').slice(0, 80)),
          hasInput: out && out.querySelector ? !!out.querySelector('input,textarea,select,[contenteditable="true"]') : null
        });
        return out;
      };
      const orv = sc.reveal.bind(sc);
      sc.reveal = function(el, opts) {
        const out = orv(el, opts);
        const it = (sc.vendor.revealItems || []).slice(-1)[0];
        window.__r3rev.reveals.push({
          input: el && (el.tagName + '.' + String(el.className || '').slice(0, 60)),
          target: it && it.target ? (it.target.tagName + '.' + String(it.target.className || '').slice(0, 80)) : null,
          inputSafe: it ? !!it.inputSafe : null
        });
        return out;
      };
    }""")
    page.locator('.sidebar-link', has_text='Память').first.click()
    page.wait_for_timeout(350)
    try:
        page.wait_for_function("() => { const sc=NeuralScene.current; const it=(sc.vendor.revealItems||[])[0]; return !!(it && it.out && it.out.width > 0); }", timeout=2000)
    except Exception:
        pass
    page.wait_for_timeout(120)
    mem_active = page.evaluate("""() => {
      const sc = NeuralScene.current; const it = (sc.vendor.revealItems || [])[0];
      const inp = document.querySelector('.mem-search-card input');
      const r = it && it.target ? it.target.getBoundingClientRect() : null;
      const ir = inp ? inp.getBoundingClientRect() : null;
      const srcCanvas = it && it.src;
      let alphaZero = null, srcW = null, srcH = null;
      if (srcCanvas && srcCanvas.width) {
        try { const d = srcCanvas.getContext('2d').getImageData(0,0,srcCanvas.width,srcCanvas.height).data;
          let z=0; for (let i=3;i<d.length;i+=4) if (d[i]===0) z++;
          srcW = srcCanvas.width; srcH = srcCanvas.height;
          alphaZero = +(z/(d.length/4)).toFixed(3); } catch(e){}
      }
      return {
        revealTarget: it && it.target ? (it.target.tagName + '.' + String(it.target.className || '').slice(0, 90)) : null,
        inputSafe: it ? !!it.inputSafe : null,
        targetRect: r ? [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)] : null,
        inputRect: ir ? [Math.round(ir.left),Math.round(ir.top),Math.round(ir.width),Math.round(ir.height)] : null,
        alphaZeroFrac: alphaZero, srcW: srcW, srcH: srcH,
        overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
        picks: window.__r3rev.picks.slice(), reveals: window.__r3rev.reveals.slice()
      };
    }""")
    try:
        shot(page, 'round3_decrypt_memory_target_1440.jpg')
    except Exception:
        pass
    # typing works immediately even after reveal finishes
    wait_decrypt_idle(page, 3500)
    inp = page.locator('.mem-search-card input').first
    inp.click()
    inp.fill('свод')
    page.wait_for_timeout(250)
    typed = page.evaluate("""() => ({ value: document.querySelector('.mem-search-card input')?.value,
      overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
      items: (NeuralScene.current.vendor.revealItems || []).length,
      results: document.querySelectorAll('[data-memory-list] .mem-item').length })""")
    # Analytics Processes tab target
    try:
      page.locator('.sidebar-link', has_text='Аналитика').first.click(); page.wait_for_timeout(800)
      tabp = page.locator('button, .oversight-tab, [role="tab"]').filter(has_text='Процессы').first
      if tabp.count():
        tabp.click(); page.wait_for_timeout(350)
        proc_active = page.evaluate("""() => {
          const sc = NeuralScene.current; const items = sc.vendor.revealItems || [];
          const it = items[0];
          return {
            overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
            items: items.map(x => ({ target: x.target ? (x.target.tagName + '.' + String(x.target.className || '').slice(0, 80)) : null,
              inputSafe: !!x.inputSafe, hasInput: !!(x.target && x.target.querySelector && x.target.querySelector('input,textarea,select')) })),
            picks: window.__r3rev.picks.slice(-4), reveals: window.__r3rev.reveals.slice(-4)
          };
        }""")
        wait_decrypt_idle(page, 3500)
        proc_typed = page.evaluate("""() => { const i=document.querySelector('[data-mca17c="processes"] input, .card input.field.w-48'); if(!i) return {missing:true};
          i.focus(); const before=i.value; i.value='свод'; i.dispatchEvent(new Event('input',{bubbles:true})); return {value:i.value, focused:document.activeElement===i, overlays:document.querySelectorAll('.nc-decrypt-overlay').length}; }""")
      else:
        proc_active = {'missing': True}; proc_typed = None
    except Exception as e:
      proc_active = {'error': str(e)}; proc_typed = None
    report['decryptTargets'] = {'memory': mem_active, 'memoryTyped': typed,
                                'processes': proc_active, 'processesTyped': proc_typed}
    c.close()

    print('STAGE D start', flush=True)
    # ══ D. Refresh normal-speed Decrypt video for updated neutral targets ═══
    reset()
    vd = tmpdir / 'video'; shutil.rmtree(vd, ignore_errors=True)
    cv = browser.new_context(viewport={'width': 1440, 'height': 900}, record_video_dir=str(vd),
                             record_video_size={'width': 1440, 'height': 900})
    pv = cv.new_page()
    ready(pv); pv.wait_for_timeout(1800)
    print('D home ready', flush=True)
    pv.locator('.sidebar-link', has_text='Память').first.click(); pv.wait_for_timeout(1200)
    print('D memory done', flush=True)
    pv.keyboard.press('Control+k'); pv.wait_for_timeout(600)
    print('D palette open', flush=True)
    pv.keyboard.type('модул', delay=35); pv.wait_for_timeout(250)
    pv.keyboard.press('Escape'); pv.wait_for_timeout(450)
    pv.locator('.sidebar-link', has_text='ИИ').first.click(); pv.wait_for_timeout(700)
    print('D ai hub', flush=True)
    pv.locator('button', has_text='Открыть →').first.click(); pv.wait_for_timeout(1000)
    print('D llm page', flush=True)
    dvbtn = pv.locator('.model-task-row button', has_text='Настроить').first
    if dvbtn.count():
      dvbtn.click(); pv.wait_for_timeout(800)
      pv.keyboard.press('Escape'); pv.wait_for_timeout(450)
    print('D before close', flush=True)
    cv.close()
    print('D closed', flush=True)
    vids = list(vd.glob('*.webm'))
    if vids:
      try:
        compress_video(vids[0], VIDEO / 'round2_decrypt_dialogs_1440.webm', 36)
        report['decryptVideoRecaptured'] = True
      except Exception as e:
        report['decryptVideoError'] = str(e)

    # ══ E. Clean home error/skeleton screenshots already captured above ════
    browser.close()
finally:
  try: srv.terminate()
  except Exception: pass
  try: srv.wait(timeout=5)
  except Exception:
    try: srv.kill()
    except Exception: pass
(RAW / 'round3_capture.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
print(json.dumps(report['cog'], ensure_ascii=False, indent=1)[:9000])
print('SKELETON:', json.dumps({tag: {k: {kk: v[kk] for kk in ('lines','colsMax','sw','cw','clippedHoriz','parentOverflow','viewportOverflow','docOverflow','boxOverflow','visibleRows','visibleShimmer','overlayItems','overlayDom')} for k,v in kinds.items()} for tag,kinds in report['skeleton'].items()}, ensure_ascii=False, indent=1))
print('DECRYPT TARGETS:', json.dumps(report.get('decryptTargets'), ensure_ascii=False, indent=1)[:3000])
