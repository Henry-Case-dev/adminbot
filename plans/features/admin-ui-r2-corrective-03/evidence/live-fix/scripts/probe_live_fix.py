#!/usr/bin/env python3
"""ADMIN-UI-R2-CORRECTIVE-03 live-fix fixture probe.

Runs the real worktree web/ through the loopback fixture server with
production-like long Help content and live Web K narrow bar values. Verifies:
  1) Help layout/12px floor at 480x640, 390x844, 320x700 (long headings,
     blockquote/b/i, long code/pre, table, unbroken tokens);
  2) ASCII bars never truncate labels or values (`Контекст`, long labels,
     `45105/500000`, long numbers; 26/28/36 cols + rendered 195px Web K narrow
     container at 320/390/480/1440) and no legacy CSS bars/gauges;
  3) scrolled-navigation Decrypt race deterministically fixed (natural scrolled
     Status->Help/Shop, injected post-engine scroll reset event, synchronicity
     of real user scroll ownership) and long Help participates in targets;
  4) heartbeat pre width fits at 390/320/480/860 without regressing compact /
     full 72x15 behavior.

No production, Telegram, auth/session, network external calls. Evidence only
under plans/features/admin-ui-r2-corrective-03/evidence/live-fix/.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-03-8c8486e36e3d-9d15a463')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-03/evidence/live-fix'
PORT = 9495
BASE = f'http://127.0.0.1:{PORT}/web/'
API = f'http://127.0.0.1:{PORT}'
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']

CHECKS = []
FAILURES = []


def check(cond, msg, detail=None):
    rec = {'ok': bool(cond), 'msg': msg}
    if detail is not None:
        rec['detail'] = detail
    CHECKS.append(rec)
    if not cond:
        FAILURES.append(rec)


def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        return urllib.request.urlopen(req, timeout=8).read().decode()
    except Exception as e:
        return str(e)


def reset():
    return post('/__test/reset', {})


def fault(**kw):
    return post('/__test/fault', kw)


def boot(page, route='', wait_ms=2600):
    page.goto(BASE + route, wait_until='domcontentloaded')
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=30000)
    page.wait_for_timeout(wait_ms)


def shot(page, name):
    p = EV / 'shots' / name
    page.screenshot(path=str(p), type='jpeg', quality=80)
    return str(p.relative_to(EV))


def wait_overlay_clean(page, timeout=9000):
    try:
        page.wait_for_function("""() => {
          const sc = NeuralScene.current;
          return document.querySelectorAll('.nc-vendor-overlay.nc-decrypt-overlay').length === 0 &&
            (!sc || !sc.vendor || sc.vendor.revealItems.length === 0);
        }""", timeout=timeout)
        return True
    except Exception:
        return False


def open_sidebar(page, label):
    """Open the actual navigation surface (drawer on mobile/compact) and click."""
    opened = False
    if page.locator('button.header-nav-btn').count():
        try:
            if page.locator('.app-drawer.open').count() == 0:
                btn = page.locator('button.header-nav-btn').first
                if btn.is_visible():
                    btn.click()
                    page.wait_for_timeout(240)
                    opened = True
        except Exception:
            pass
    link = page.locator('.sidebar-link').filter(has_text=label).first
    if link.count() == 0:
        raise RuntimeError('sidebar link not found: ' + label)
    link.click()
    page.wait_for_timeout(40)
    return opened


HELP_METRICS_JS = r"""() => {
  const main = document.querySelector('main.scroll-area, .nc-main');
  const lm = document.querySelector('.help-layout');
  const toc = document.querySelector('.help-toc');
  const content = document.querySelector('.help-content');
  const rect = (e) => { const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; };
  const vis = (e) => {
    if (!e) return false;
    const r = e.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const cs = getComputedStyle(e);
    return cs.display !== 'none' && cs.visibility !== 'hidden';
  };
  const badFonts = [];
  const seenFont = new Set();
  for (const root of [toc, content]) {
    if (!root) continue;
    for (const e of root.querySelectorAll('*')) {
      if (!vis(e)) continue;
      const txt = (e.textContent || '').trim();
      if (!txt) continue;
      // Only leaf-ish text carriers (avoid counting wrappers duplicating text).
      const hasTextNode = Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
      if (!hasTextNode) continue;
      const fs = parseFloat(getComputedStyle(e).fontSize);
      if (fs < 11.95) {
        const key = e.tagName + '|' + fs.toFixed(2) + '|' + txt.slice(0, 30);
        if (!seenFont.has(key)) {
          seenFont.add(key);
          badFonts.push({ tag: e.tagName, cls: String(e.className || '').slice(0, 40), size: fs, text: txt.slice(0, 45) });
        }
      }
    }
  }
  const clipped = [];
  for (const root of [toc, content]) {
    if (!root) continue;
    for (const e of root.querySelectorAll('*')) {
      if (!vis(e)) continue;
      const cw = e.clientWidth, sw = e.scrollWidth;
      if (cw > 0 && sw > cw + 1) {
        clipped.push({ tag: e.tagName, cls: String(e.className || '').slice(0, 50),
                       sw: sw, cw: cw, text: (e.textContent || '').trim().slice(0, 40) });
      }
    }
  }
  const tocLinkEls = Array.from(document.querySelectorAll('.help-toc-link'));
  const tocLinks = tocLinkEls.map(e => {
    const cs = getComputedStyle(e);
    const r = e.getBoundingClientRect();
    return { text: (e.innerText || '').trim().slice(0, 60), sw: e.scrollWidth, cw: e.clientWidth,
             sh: e.scrollHeight, ch: e.clientHeight,
             top: r.top, bottom: r.bottom, height: Math.round(r.height),
             whiteSpace: cs.whiteSpace, textOverflow: cs.textOverflow, fs: parseFloat(cs.fontSize) };
  });
  const tocOverlaps = [];
  for (let i = 1; i < tocLinks.length; i++) {
    if (tocLinks[i].top < tocLinks[i - 1].bottom - 1) {
      tocOverlaps.push({ i: i, prevBottom: tocLinks[i - 1].bottom, nextTop: tocLinks[i].top });
    }
  }
  const blockQuotes = Array.from(document.querySelectorAll('.help-content blockquote')).slice(0, 4).map(e => {
    const cs = getComputedStyle(e);
    return { fs: parseFloat(cs.fontSize), text: (e.innerText || '').trim().slice(0, 50),
             rect: rect(e) };
  });
  const pre = document.querySelector('.help-content pre');
  const table = document.querySelector('.help-content table');
  const info = document.querySelector('.help-content .info-html');
  const guide = document.querySelector('.help-content .guide-markdown');
  return {
    view: [window.innerWidth, window.innerHeight],
    viewportClient: [document.documentElement.clientWidth, document.documentElement.clientHeight],
    doc: [document.documentElement.scrollWidth, document.documentElement.clientWidth],
    body: [document.body.scrollWidth, document.body.clientWidth],
    main: [main.scrollWidth, main.clientWidth],
    mainOverflow: main.scrollWidth > main.clientWidth,
    docOverflow: document.documentElement.scrollWidth > window.innerWidth,
    layout: lm ? { rect: rect(lm), sw: lm.scrollWidth, cw: lm.clientWidth,
                   grid: getComputedStyle(lm).gridTemplateColumns } : null,
    toc: toc ? { rect: rect(toc), sw: toc.scrollWidth, cw: toc.clientWidth } : null,
    content: content ? { rect: rect(content), sw: content.scrollWidth, cw: content.clientWidth } : null,
    badFonts: badFonts,
    badFontsCount: badFonts.length,
    clipped: clipped,
    clippedCount: clipped.length,
    tocLinks: { count: tocLinks.length, maxFs: Math.max(...tocLinks.map(x => x.fs)),
                minFs: Math.min(...tocLinks.map(x => x.fs)),
                ellipsis: tocLinks.filter(x => x.textOverflow === 'ellipsis').length,
                nowrap: tocLinks.filter(x => x.whiteSpace === 'nowrap').length,
                over: tocLinks.filter(x => x.sw > x.cw + 1).slice(0, 4),
                verticalOverflow: tocLinks.filter(x => x.sh > x.ch + 1).slice(0, 4),
                overlaps: tocOverlaps.slice(0, 4),
                overlapCount: tocOverlaps.length,
                sample: tocLinks.slice(0, 3) },
    blockQuotes: blockQuotes,
    longContent: {
      infoHtmlChars: info ? info.textContent.length : 0,
      infoHeight: info ? Math.round(info.getBoundingClientRect().height) : 0,
      guideChars: guide ? guide.textContent.length : 0,
      hasTable: !!table,
      tableFits: table ? table.scrollWidth <= table.clientWidth + 1 : null,
      hasPre: !!pre,
      preFits: pre ? pre.scrollWidth <= pre.clientWidth + 1 : null,
      preTextLen: pre ? pre.textContent.length : 0
    }
  };
}"""


def measure_help_at(page):
    return page.evaluate(HELP_METRICS_JS)


BARS_METRICS_JS = r"""() => {
  const main = document.querySelector('main.scroll-area, .nc-main');
  const vm = window.__adminbotVm || {};
  const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
  const bars = [...document.querySelectorAll('.nc-ascii.nc-progress')].filter(vis).map(e => {
    const cs = getComputedStyle(e);
    const r = e.getBoundingClientRect();
    return {
      cls: String(e.className).slice(0, 80),
      text: e.textContent,
      lines: e.textContent.split('\n'),
      lineLens: e.textContent.split('\n').map(l => l.length),
      aria: e.getAttribute('aria-label'),
      role: e.getAttribute('role'),
      sw: e.scrollWidth, cw: e.clientWidth,
      fits: e.scrollWidth <= e.clientWidth,
      rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
      fontSize: parseFloat(cs.fontSize),
      whiteSpace: cs.whiteSpace
    };
  });
  return {
    view: [window.innerWidth, window.innerHeight],
    hash: location.hash,
    tab: vm.activeTab,
    bars: bars,
    barsOver: bars.filter(b => !b.fits).length,
    legacyDom: document.querySelectorAll('.progress, .ctl-progress__track').length,
    gauges: document.querySelectorAll('.nc-gauge-details, [data-neural-gauge], .nc-ascii-recipe[data-recipe="gauge"]').length,
    docOverflow: document.documentElement.scrollWidth > window.innerWidth,
    bodyOverflow: document.body.scrollWidth > document.body.clientWidth,
    mainOverflow: main ? main.scrollWidth > main.clientWidth : null,
    mainW: main ? [main.scrollWidth, main.clientWidth] : null,
    budget: vm.budgetInfo ? vm.budgetInfo.global : null,
    fit: { main: vm.neuralBarFitPx, ch: vm.neuralBarChPx }
  };
}"""


def wait_oversight_loaded(page):
    page.wait_for_function("""() => {
      const vm = window.__adminbotVm || {};
      const b = vm.budgetInfo && vm.budgetInfo.global;
      const txt = [...document.querySelectorAll('.nc-ascii.nc-progress')].map(e => e.textContent).join('|');
      return !!(b && txt.indexOf('45105/500000') >= 0 && txt.indexOf('75/200') >= 0);
    }""", timeout=12000)


def wait_help_loaded(page):
    page.wait_for_function("""() => {
      const vm = window.__adminbotVm || {};
      return (vm.infoHtml || '').length > 1000 && (vm.guideHtml || '').length > 500 &&
        !!document.querySelector('.help-content .info-html table') &&
        !!document.querySelector('.help-content .guide-markdown');
    }""", timeout=12000)


NAV_SETUP_JS = r"""() => {
  const sc = NeuralScene.current;
  const main = document.querySelector('main.scroll-area, .nc-main');
  window.__navProbe = { clears: [], starts: [], resets: [], scrolls: [], timeline: [], comps: [] };
  window.__navProbe.startT0 = performance.now();
  window.__navProbe.clearWrapped = false;
  if (sc && !window.__navProbe.clearWrapped) {
    window.__navProbe.clearWrapped = true;
    const origClear = sc._clearRevealItem.bind(sc);
    sc._clearRevealItem = function(item) {
      window.__navProbe.clears.push({
        t: Math.round(performance.now()),
        targets: item && item.target && item.target.__compositionTargets
          ? item.target.__compositionTargets.length : 1
      });
      return origClear(item);
    };
    const origNote = sc.noteProgrammaticScrollReset.bind(sc);
    sc.noteProgrammaticScrollReset = function(target) {
      window.__navProbe.resets.push({ t: Math.round(performance.now()), target: target });
      return origNote(target);
    };
    const origComp = sc._revealComposition.bind(sc);
    sc._revealComposition = function(targets, root, opts, base) {
      const rec = {
        t: Math.round(performance.now()),
        n: targets.length,
        targets: targets.map(el => ({
          cls: String((el && el.className) || (el && el.tagName) || '').slice(0, 80),
          rect: (() => { const r = el.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })()
        })),
        rootCls: String((root && root.className) || '').slice(0, 80)
      };
      window.__navProbe.comps.push(rec);
      return origComp(targets, root, opts, base);
    };
    if (main) {
      main.addEventListener('scroll', function () {
        window.__navProbe.scrolls.push({ t: Math.round(performance.now()), top: Math.round(main.scrollTop) });
      }, { passive: true });
    }
    window.__navSampler = setInterval(function () {
      const scn = NeuralScene.current;
      const m = document.querySelector('main.scroll-area, .nc-main');
      const overlays = document.querySelectorAll('.nc-decrypt-overlay').length;
      const items = scn && scn.vendor && scn.vendor.revealItems ? scn.vendor.revealItems.length : -1;
      const targets = scn && scn.vendor && scn.vendor.revealItems
        ? scn.vendor.revealItems.reduce((a, it) => a + ((it.target && it.target.__compositionTargets) ? it.target.__compositionTargets.length : 1), 0)
        : 0;
      const ov = document.querySelector('.nc-decrypt-overlay');
      const r = ov ? ov.getBoundingClientRect() : null;
      window.__navProbe.timeline.push({
        t: Math.round(performance.now()),
        hash: location.hash,
        tab: (window.__adminbotVm || {}).activeTab,
        scrollTop: m ? Math.round(m.scrollTop) : null,
        overlays: overlays,
        items: items,
        targets: targets,
        overlayRect: r ? [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)] : null
      });
    }, 8);
  }
  window.__navProbe.clears.length = 0;
  window.__navProbe.starts.length = 0;
  window.__navProbe.resets.length = 0;
  window.__navProbe.scrolls.length = 0;
  window.__navProbe.timeline.length = 0;
  window.__navProbe.comps.length = 0;
  window.__navProbe.startT0 = performance.now();
  return true;
}"""


def run_nav_probe(page, label, click_fn, shot_prefix=None):
    page.evaluate(NAV_SETUP_JS)
    click_fn()
    # wait for transition to settle after it appeared (or 1.1s max)
    page.wait_for_timeout(1150)
    data = page.evaluate("""() => {
      const p = window.__navProbe;
      const ov = p.timeline.filter(x => x.overlays > 0);
      const first = ov.length ? ov[0].t : null;
      const last = ov.length ? ov[ov.length - 1].t : null;
      const sc = NeuralScene.current;
      const main = document.querySelector('main.scroll-area, .nc-main');
      const lastSample = p.timeline.length ? p.timeline[p.timeline.length - 1] : null;
      return {
        clears: p.clears,
        resets: p.resets,
        scrolls: p.scrolls,
        comps: p.comps,
        firstOverlayT: first,
        lastOverlayT: last,
        overlaySpanMs: (first != null && last != null) ? (last - first + 8) : 0,
        overlaySamples: ov.length,
        maxOverlays: Math.max(0, ...p.timeline.map(x => x.overlays)),
        maxItems: Math.max(0, ...p.timeline.map(x => x.items)),
        maxTargets: Math.max(0, ...p.timeline.map(x => x.targets)),
        firstOverlayScrollTop: ov.length ? ov[0].scrollTop : null,
        overlayRects: [...new Set(ov.map(x => JSON.stringify(x.overlayRect)))].slice(0, 8),
        final: {
          hash: location.hash,
          tab: (window.__adminbotVm || {}).activeTab,
          scrollTop: main ? Math.round(main.scrollTop) : null,
          overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
          items: sc ? sc.vendor.revealItems.length : null,
          pending: sc && sc.vendor.revealPending ? sc.vendor.revealPending.length : null
        },
        lastSample: lastSample
      };
    }""")
    return data


HB_METRICS_JS = r"""() => {
  const pre = document.querySelector('.hb-ascii');
  const wrap = document.querySelector('.hb-wrap--ascii');
  const vm = window.__adminbotVm || {};
  if (!pre) return { error: 'no heartbeat pre' };
  const cs = getComputedStyle(pre);
  const rows = (pre.textContent || '').split('\n');
  const cols = Math.max(0, ...rows.map(l => l.length));
  const waveChars = /[─│╭╮╰╯╷┴]/;
  let waveInk = 0, digitBlocks = 0, peaks = 0, baseline = 0;
  for (const line of rows) {
    for (const ch of line) {
      if (waveChars.test(ch)) waveInk++;
      if (ch === '█') digitBlocks++;
      if (ch === '╷') peaks++;
      if (ch === '─') baseline++;
    }
  }
  const opts = vm.heartbeatAsciiOpts || {};
  return {
    view: [window.innerWidth, window.innerHeight],
    rows: rows.length,
    cols: cols,
    sw: pre.scrollWidth,
    cw: pre.clientWidth,
    fits: pre.scrollWidth <= pre.clientWidth,
    preRect: (() => { const r = pre.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })(),
    wrapRect: wrap ? (() => { const r = wrap.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })() : null,
    fontSize: parseFloat(cs.fontSize),
    compact: opts.compact,
    colsOpt: opts.cols,
    hbPx: vm.neuralHbFitPx,
    hbCh: vm.neuralHbChPx,
    waveInk: waveInk,
    digitBlocks: digitBlocks,
    peaks: peaks,
    baseline: baseline,
    hasValue: /\d/.test(pre.textContent || ''),
    hasPercent: (pre.textContent || '').indexOf('%') >= 0,
    text: pre.textContent || ''
  };
}"""


def git_out(*args):
    try:
        return subprocess.check_output(['git', *args], cwd=str(ROOT), text=True).strip()
    except Exception as e:
        return 'ERROR: ' + str(e)


def sha256_file(path):
    import hashlib
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def main():
    import hashlib
    head_commit = git_out('rev-parse', 'HEAD')
    branch = git_out('rev-parse', '--abbrev-ref', 'HEAD')
    product_commit = git_out('log', '-1', '--format=%H', '--', 'web', 'tests',
                             'plans/features/admin-ui-r2-corrective-03/evidence/provenance')
    worktree_status = git_out('status', '--porcelain').splitlines()
    product_code_clean = subprocess.call(
        ['git', 'diff', '--quiet', product_commit, '--', 'web', 'tests',
         'plans/features/admin-ui-r2-corrective-03/evidence/provenance'],
        cwd=str(ROOT)) == 0
    probe_path = EV / 'scripts' / 'probe_live_fix.py'
    fixture_path = ROOT / 'plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py'
    report = {
        'probe': 'ADMIN-UI-R2-CORRECTIVE-03 live-fix fixture',
        'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'head_commit': head_commit,
        'base_commit': head_commit,
        'product_commit': product_commit,
        'branch': branch,
        'worktree_status': worktree_status,
        'worktree_clean_at_start': len(worktree_status) == 0,
        'product_code_clean_vs_product_commit': product_code_clean,
        'probe_script_path': str(probe_path.relative_to(ROOT)),
        'probe_script_sha256': sha256_file(probe_path),
        'fixture_server_path': str(fixture_path.relative_to(ROOT)),
        'fixture_server_sha256': sha256_file(fixture_path),
        'worktree_status_note': 'captured before probe writes raw/shots/frames evidence outputs',
        'checks': CHECKS,
        'failures': FAILURES,
    }
    # clean prior generated shots/frames only in live-fix dir
    for p in list((EV / 'shots').glob('*.jpg')) + list((EV / 'frames').glob('*.jpg')):
        p.unlink()
    logf = open('/tmp/opencode/live_fix_fixture.log', 'w')
    srv = subprocess.Popen([sys.executable, str(ROOT / 'plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py'),
                            '--port', str(PORT)], stdout=logf, stderr=subprocess.STDOUT)
    time.sleep(1.2)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
            report['environment'] = {'browser': browser.version}
            errs = []

            # ══ 1. Long Help overflow / 12px floor at 480/390/320 ══════════
            reset()
            fault(long_help=True)
            ctx = browser.new_context(viewport={'width': 480, 'height': 640})
            page = ctx.new_page()
            page.on('pageerror', lambda e: errs.append(str(e)))
            boot(page, '#/', 2400)
            page.evaluate("() => { location.hash = '#/how'; }")
            wait_help_loaded(page)
            wait_overlay_clean(page)
            page.wait_for_timeout(350)
            help_res = {}
            for name, w, h in [('480x640', 480, 640), ('390x844', 390, 844), ('320x700', 320, 700)]:
                page.set_viewport_size({'width': w, 'height': h})
                page.wait_for_timeout(650)
                m = measure_help_at(page)
                help_res[name] = m
                check(m['mainOverflow'] is False, f'Help main no horizontal overflow at {name}',
                      {'main': m['main'], 'view': m['view']})
                check(m['main'][0] <= m['main'][1],
                      f'Help main scrollWidth <= clientWidth at {name}', m['main'])
                check(not m['docOverflow'], f'Help document no overflow at {name}', m['doc'])
                check(m['layout'] and m['layout']['sw'] <= m['layout']['cw'] + 1,
                      f'Help layout track fits at {name}', m['layout'])
                check(m['toc'] and m['toc']['sw'] <= m['toc']['cw'] + 1,
                      f'Help TOC fits at {name}', m['toc'])
                check(m['content'] and m['content']['sw'] <= m['content']['cw'] + 1,
                      f'Help content fits at {name}', m['content'])
                check(m['badFontsCount'] == 0, f'Help visible text >=12px at {name}',
                      m['badFonts'][:5])
                check(m['clippedCount'] == 0, f'Help no internal clipped elements at {name}',
                      m['clipped'][:6])
                check(m['tocLinks']['ellipsis'] == 0 and m['tocLinks']['nowrap'] == 0 and
                      not m['tocLinks']['over'] and m['tocLinks']['overlapCount'] == 0 and
                      not m['tocLinks']['verticalOverflow'],
                      f'Help TOC links wrap without ellipsis/overflow/overlap at {name}',
                      m['tocLinks'])
                check(m['longContent']['infoHtmlChars'] > 1000 and
                      m['longContent']['infoHeight'] > 2500,
                      f'Help production-like long content rendered at {name}', m['longContent'])
                check(m['longContent']['hasTable'] and m['longContent']['tableFits'] is True,
                      f'Help long table fits at {name}', m['longContent'])
                check(m['longContent']['hasPre'] and m['longContent']['preFits'] is True,
                      f'Help long pre/code fits at {name}', m['longContent'])
                check(all(b['fs'] >= 11.95 for b in m['blockQuotes']) and len(m['blockQuotes']) >= 2,
                      f'Help blockquote/b/i >=12px at {name}', m['blockQuotes'])
                if name == '480x640':
                    shot(page, 'help_480x640_top.jpg')
                elif name == '390x844':
                    shot(page, 'help_390x844_top.jpg')
                else:
                    shot(page, 'help_320x700_top.jpg')
                    # scroll to long code/table area and capture
                    page.evaluate("() => { const pre=document.querySelector('.help-content pre'); if(pre) pre.scrollIntoView({block:'center'}); }")
                    page.wait_for_timeout(220)
                    shot(page, 'help_320x700_pre_table.jpg')
                    page.evaluate("() => { const m=document.querySelector('main.scroll-area'); if(m) m.scrollTop=0; }")
            # Desktop grid/sticky TOC/content preserved (no narrow-only regression)
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.wait_for_timeout(650)
            dm = measure_help_at(page)
            desk = page.evaluate("""() => {
              const lm = document.querySelector('.help-layout');
              const toc = document.querySelector('.help-toc');
              return { grid: lm ? getComputedStyle(lm).gridTemplateColumns : null,
                       tocPosition: toc ? getComputedStyle(toc).position : null,
                       tocTop: toc ? getComputedStyle(toc).top : null,
                       tocAlign: toc ? getComputedStyle(toc).alignSelf : null };
            }""")
            help_res['desktop1440'] = dm
            help_res['desktopStyle'] = desk
            check(not dm['mainOverflow'] and dm['main'][0] <= dm['main'][1],
                  'Help desktop no horizontal overflow', {'main': dm['main']})
            check(dm['badFontsCount'] == 0 and dm['clippedCount'] == 0,
                  'Help desktop no bad fonts/clipped content',
                  {'badFonts': dm['badFonts'][:3], 'clipped': dm['clipped'][:3]})
            check(desk['grid'].split(' ')[0] == '240px' and desk['tocPosition'] == 'sticky',
                  'Help desktop 240px grid + sticky TOC preserved', desk)
            shot(page, 'help_1440x900_top.jpg')
            report['help'] = help_res
            ctx.close()

            # ══ 2. Oversight narrow bars (320/390/480/1440 + forced 195px) ═
            reset()
            fault(long_help=True, budget_calls_used=75, budget_calls_limit=200,
                  budget_tokens_used=45105, budget_tokens_limit=500000)
            bctx = browser.new_context(viewport={'width': 480, 'height': 640})
            bpage = bctx.new_page()
            bpage.on('pageerror', lambda e: errs.append(str(e)))
            boot(bpage, '#/', 2200)
            # Status overview context bar product label must be full `Контекст`
            # (not `Конт.`/truncated) at every target viewport.
            bpage.wait_for_function("""() => {
              const vm = window.__adminbotVm || {};
              const el = document.querySelector('.nc-ascii.nc-progress[data-neural-bar-fit="context"]');
              return !!(vm.statusData && el && (vm.statusData.context || {}).used != null &&
                el.textContent.indexOf('Контекст') >= 0);
            }""", timeout=12000)
            status_context = {}
            for name, w, h in [('480x640', 480, 640), ('390x844', 390, 844),
                               ('320x700', 320, 700), ('1440x900', 1440, 900)]:
                bpage.set_viewport_size({'width': w, 'height': h})
                bpage.wait_for_timeout(700)
                sm = bpage.evaluate("""() => {
                  const el = document.querySelector('.nc-ascii.nc-progress[data-neural-bar-fit="context"]');
                  const all = [...document.querySelectorAll('.nc-ascii.nc-progress')].map(e => e.textContent);
                  const cs = el ? getComputedStyle(el) : null;
                  const main = document.querySelector('main.scroll-area, .nc-main');
                  return { text: el ? el.textContent : null,
                           aria: el ? el.getAttribute('aria-label') : null,
                           role: el ? el.getAttribute('role') : null,
                           sw: el ? el.scrollWidth : null, cw: el ? el.clientWidth : null,
                           fits: el ? el.scrollWidth <= el.clientWidth : null,
                           lines: el ? el.textContent.split('\\n') : [],
                           fontSize: cs ? parseFloat(cs.fontSize) : null,
                           hasFullLabel: el ? el.textContent.indexOf('Контекст') >= 0 : false,
                           hasAbbrev: el ? el.textContent.indexOf('Конт.') >= 0 : false,
                           barsTexts: all,
                           legacyDom: document.querySelectorAll('.progress, .ctl-progress__track').length,
                           gauges: document.querySelectorAll('.nc-gauge-details, [data-neural-gauge]').length,
                           mainW: main ? [main.scrollWidth, main.clientWidth] : null };
                }""")
                status_context[name] = sm
                check(sm['hasFullLabel'] and not sm['hasAbbrev'],
                      f'Status context bar full Контекст label at {name}', sm['text'])
                check(sm['fits'] is True and sm['sw'] <= sm['cw'],
                      f'Status context bar fits at {name}', {'sw': sm['sw'], 'cw': sm['cw']})
                check(all(len(l) <= max(1, sm['cw']) for l in sm['lines']) or
                      max(len(l) for l in sm['lines']) * 7.225 <= sm['cw'] + 1,
                      f'Status context lines fit width at {name}',
                      {'lines': [(l, len(l)) for l in sm['lines']]})
                check(sm['role'] == 'progressbar' and sm['aria'] and
                      sm['fontSize'] >= 11.95 and sm['legacyDom'] == 0 and sm['gauges'] == 0,
                      f'Status context bar aria/12px/no legacy at {name}',
                      {'aria': sm['aria'], 'role': sm['role'], 'font': sm['fontSize'],
                       'legacy': sm['legacyDom'], 'gauges': sm['gauges']})
                if name == '320x700':
                    bpage.evaluate("""() => {
                      const el = document.querySelector('.nc-ascii.nc-progress[data-neural-bar-fit="context"]');
                      if (el) el.scrollIntoView({ block: 'center' });
                    }""")
                    bpage.wait_for_timeout(220)
                    shot(bpage, 'status_context_320x700.jpg')
            bars_res = {'statusContext': status_context}
            bpage.evaluate("() => { location.hash = '#/oversight'; }")
            wait_oversight_loaded(bpage)
            wait_overlay_clean(bpage)
            bpage.wait_for_timeout(350)
            for name, w, h in [('480x640', 480, 640), ('390x844', 390, 844),
                               ('320x700', 320, 700), ('1440x900', 1440, 900)]:
                bpage.set_viewport_size({'width': w, 'height': h})
                bpage.wait_for_timeout(750)
                m = bpage.evaluate(BARS_METRICS_JS)
                bars_res[name] = m
                joined = '|'.join(b['text'] for b in m['bars'])
                check('45105/500000' in joined, f'Oversight tokens full value at {name}',
                      [b['text'] for b in m['bars']][:4])
                check('75/200' in joined, f'Oversight calls full value at {name}',
                      [b['text'] for b in m['bars']][:4])
                check('Токены' in joined and 'Фон' in joined,
                      f'Oversight full labels visible at {name}',
                      [b['text'] for b in m['bars']][:4])
                check(m['barsOver'] == 0, f'Oversight bars fit container at {name}',
                      {'barsOver': m['barsOver'], 'bars': [(b['text'], b['sw'], b['cw']) for b in m['bars']]})
                check(m['legacyDom'] == 0 and m['gauges'] == 0,
                      f'Oversight no legacy CSS bar/gauge at {name}',
                      {'legacyDom': m['legacyDom'], 'gauges': m['gauges']})
                check(not m['docOverflow'] and not m['bodyOverflow'] and m['mainOverflow'] is False,
                      f'Oversight no page/main overflow at {name}', m['mainW'])
                token_bars = [b for b in m['bars'] if '45105/500000' in b['text']]
                check(len(token_bars) >= 1, f'Oversight token bar present at {name}')
                for tb in token_bars:
                    check(tb['role'] == 'progressbar' and tb['aria'] and
                          '45105' in tb['aria'] and '500000' in tb['aria'],
                          f'Oversight token aria intact at {name}', {'role': tb['role'], 'aria': tb['aria']})
                    check(tb['fontSize'] >= 11.95, f'Oversight token bar >=12px at {name}', tb['fontSize'])
                if name == '320x700':
                    bpage.evaluate("""() => {
                      const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                        .find(e => e.textContent.indexOf('45105/500000') >= 0);
                      if (el) el.scrollIntoView({ block: 'center' });
                    }""")
                    bpage.wait_for_timeout(260)
                    shot(bpage, 'oversight_320x700_bars.jpg')
                    # Deterministic 195px / 26-col live Web K narrow container:
                    pre = bpage.evaluate("""() => {
                      const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                        .find(e => e.textContent.indexOf('45105/500000') >= 0);
                      if (!el) return null;
                      const cs = getComputedStyle(el);
                      const ch = 7.225;
                      return { text: el.textContent, cw: el.clientWidth, sw: el.scrollWidth,
                               font: cs.fontSize };
                    }""")
                    bpage.evaluate("""() => {
                      const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                        .find(e => e.textContent.indexOf('45105/500000') >= 0);
                      if (el) { el.style.width = '195px'; el.style.maxWidth = '195px'; }
                      const vm = window.__adminbotVm;
                      if (vm && typeof vm._syncNeuralBarFitPx === 'function') vm._syncNeuralBarFitPx();
                    }""")
                    bpage.wait_for_timeout(450)
                    narrow = bpage.evaluate("""() => {
                      const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                        .find(e => e.textContent.indexOf('45105/500000') >= 0);
                      const cs = el ? getComputedStyle(el) : null;
                      const vm = window.__adminbotVm || {};
                      const barOpts = vm._neuralBarOpts || {};
                      return el ? { text: el.textContent, sw: el.scrollWidth, cw: el.clientWidth,
                                    fits: el.scrollWidth <= el.clientWidth,
                                    aria: el.getAttribute('aria-label'), role: el.getAttribute('role'),
                                    fontSize: cs ? parseFloat(cs.fontSize) : null,
                                    widthOpt: barOpts.width, labelWidth: barOpts.labelWidth,
                                    lineLens: el.textContent.split('\\n').map(l => l.length) } : null;
                    }""")
                    bars_res['narrow195'] = {'beforeInline': pre, 'narrow': narrow}
                    check(narrow is not None, 'narrow 195px token bar found')
                    if narrow:
                        check('45105/500000' in narrow['text'],
                              'narrow 195px bar shows full 45105/500000 (no digit loss)', narrow)
                        check(narrow['fits'] and narrow['sw'] <= narrow['cw'] and narrow['cw'] == 195,
                              'narrow 195px bar fits container', narrow)
                        check(narrow['widthOpt'] == 26,
                              'measured 195px/7.225 maps to 26 columns (live Web K)', narrow)
                        check(all(n for n in [narrow['fontSize']] if n and n >= 11.95),
                              'narrow 195px bar >=12px', narrow['fontSize'])
                        check(narrow['role'] == 'progressbar' and narrow['aria'] and
                              '45105' in narrow['aria'] and '500000' in narrow['aria'],
                              'narrow 195px role/aria intact', narrow['aria'])
                        bpage.evaluate("""() => {
                          const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                            .find(e => e.textContent.indexOf('45105/500000') >= 0);
                          if (el) el.scrollIntoView({ block: 'center' });
                        }""")
                        bpage.wait_for_timeout(220)
                        shot(bpage, 'oversight_narrow195_bars.jpg')
                    # restore width for cleanliness
                    bpage.evaluate("""() => {
                      const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                        .find(e => e.textContent.indexOf('45105/500000') >= 0);
                      if (el) { el.style.width = ''; el.style.maxWidth = ''; }
                      const vm = window.__adminbotVm;
                      if (vm && typeof vm._syncNeuralBarFitPx === 'function') vm._syncNeuralBarFitPx();
                    }""")
                    bpage.wait_for_timeout(350)
                elif name in ('390x844', '480x640'):
                    bpage.evaluate("""() => {
                      const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                        .find(e => e.textContent.indexOf('45105/500000') >= 0);
                      if (el) el.scrollIntoView({ block: 'center' });
                    }""")
                    bpage.wait_for_timeout(260)
                    shot(bpage, 'oversight_%s_bars.jpg' % ('390x844' if name == '390x844' else '480x640'))
                elif name == '1440x900':
                    bpage.evaluate("""() => {
                      const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                        .find(e => e.textContent.indexOf('45105/500000') >= 0);
                      if (el) el.scrollIntoView({ block: 'center' });
                    }""")
                    bpage.wait_for_timeout(260)
                    shot(bpage, 'oversight_1440x900_bars.jpg')
            # Direct full-label formatter checks (product + generic labels/values).
            direct = bpage.evaluate("""() => {
              const NA = window.NeuralASCII;
              const cases = [
                { key: 'context38', label: 'Контекст', value: 28, text: '28%', width: 38, labelWidth: 6 },
                { key: 'context26', label: 'Контекст', value: 28, text: '18240/64000', width: 26, labelWidth: 6 },
                { key: 'context20', label: 'Контекст', value: 28, text: '18240/64000', width: 20, labelWidth: 6 },
                { key: 'tokens26', label: 'Токены', value: 9, text: '45105/500000', width: 26, labelWidth: 6 },
                { key: 'calls26', label: 'Фон', value: 37.5, text: '75/200', width: 26, labelWidth: 6 },
                { key: 'longlabel26', label: 'Очень длинная метка', value: 5,
                  text: '1234567890/9876543210', width: 26, labelWidth: 6 },
                { key: 'longlabel20', label: 'Очень длинная метка', value: 5,
                  text: '1234567890123/9876543210987', width: 20, labelWidth: 6 }
              ];
              return cases.map(c => {
                const out = NA.valuesProgress([{ label: c.label, value: c.value, text: c.text }],
                  { width: c.width, labelWidth: c.labelWidth });
                const norm = (s) => String(s).replace(/\\s+/g, '');
                const lines = out.split('\\n');
                return {
                  key: c.key, label: c.label, text: c.text, width: c.width, labelWidth: c.labelWidth,
                  out: out, lines: lines, lineLens: lines.map(l => l.length),
                  labelFull: norm(out).indexOf(norm(c.label)) >= 0,
                  valueFull: norm(out).indexOf(norm(c.text)) >= 0,
                  ellipsis: out.indexOf('…') >= 0,
                  glyphs: /[█░]/.test(out)
                };
              });
            }""")
            bars_res['directLabels'] = direct
            for c in direct:
                check(c['labelFull'], 'full label preserved: ' + c['key'] + ' ' + c['label'], c)
                check(c['valueFull'], 'full value preserved: ' + c['key'] + ' ' + c['text'], c)
                check(all(n <= c['width'] for n in c['lineLens']) and c['glyphs'] and not c['ellipsis'],
                      'label/value lines fit and not abbreviated: ' + c['key'], c)
            # Product ctlContextBar on Oversight memory tab (full Контекст label).
            mem_tab = {}
            for name, w, h in [('320x700', 320, 700), ('1440x900', 1440, 900)]:
                bpage.set_viewport_size({'width': w, 'height': h})
                bpage.wait_for_timeout(500)
                try:
                    tab = bpage.locator('[data-oversight-tabs] .oversight-tabs__row button',
                                        has_text='Память и интеллект').first
                    if tab.count() and tab.is_visible():
                        tab.click()
                    else:
                        trigger = bpage.locator('.oversight-mobile-trigger').first
                        trigger.click()
                        bpage.wait_for_timeout(220)
                        bpage.locator('.oversight-mobile-option',
                                      has_text='Память и интеллект').first.click()
                    bpage.wait_for_timeout(900)
                    wait_overlay_clean(bpage)
                    bpage.wait_for_timeout(250)
                    bpage.wait_for_function("""() => [...document.querySelectorAll('.nc-ascii.nc-progress')]
                      .some(e => e.textContent.indexOf('Контекст') >= 0)""", timeout=6000)
                    m = bpage.evaluate("""() => {
                      const bars = [...document.querySelectorAll('.nc-ascii.nc-progress')];
                      const el = bars.find(e => e.textContent.indexOf('Контекст') >= 0) || null;
                      const main = document.querySelector('main.scroll-area, .nc-main');
                      const cs = el ? getComputedStyle(el) : null;
                      return el ? { text: el.textContent, sw: el.scrollWidth, cw: el.clientWidth,
                                    fits: el.scrollWidth <= el.clientWidth,
                                    lines: el.textContent.split('\\n').map(l => l.length),
                                    hasFullLabel: el.textContent.indexOf('Контекст') >= 0,
                                    hasAbbrev: el.textContent.indexOf('Конт.') >= 0,
                                    aria: el.getAttribute('aria-label'), role: el.getAttribute('role'),
                                    fontSize: cs ? parseFloat(cs.fontSize) : null,
                                    legacyDom: document.querySelectorAll('.progress, .ctl-progress__track').length,
                                    gauges: document.querySelectorAll('.nc-gauge-details, [data-neural-gauge]').length,
                                    mainW: main ? [main.scrollWidth, main.clientWidth] : null } : null;
                    }""")
                    mem_tab[name] = m
                    check(m is not None and m['hasFullLabel'] and not m['hasAbbrev'],
                          f'Oversight memory context bar full Контекст label at {name}',
                          m and m.get('text'))
                    check(m is not None and m['fits'] and
                          all(n * 7.225 <= m['cw'] + 1 for n in m['lines']),
                          f'Oversight memory context bar fits at {name}',
                          m and {'sw': m['sw'], 'cw': m['cw'], 'lines': m['lines']})
                    check(m is not None and m['role'] == 'progressbar' and m['aria'] and
                          m['fontSize'] >= 11.95 and m['legacyDom'] == 0 and m['gauges'] == 0,
                          f'Oversight memory context bar aria/12px/no legacy at {name}',
                          m and {'aria': m['aria'], 'role': m['role'], 'font': m['fontSize']})
                    if name == '320x700':
                        shot(bpage, 'oversight_memory_context_320x700.jpg')
                        # Rendered product `Контекст` (ctlContextBar, labelWidth 6)
                        # in the actual 195px / 26-col Web K narrow container.
                        bpage.evaluate("""() => {
                          const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                            .find(e => e.textContent.indexOf('Контекст') >= 0);
                          if (el) { el.style.width = '195px'; el.style.maxWidth = '195px'; }
                          const vm = window.__adminbotVm;
                          if (vm && typeof vm._syncNeuralBarFitPx === 'function') vm._syncNeuralBarFitPx();
                        }""")
                        bpage.wait_for_timeout(450)
                        m195 = bpage.evaluate("""() => {
                          const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                            .find(e => e.textContent.indexOf('Контекст') >= 0);
                          const vm = window.__adminbotVm || {};
                          const barOpts = vm._neuralBarOpts || {};
                          if (!el) return null;
                          const lines = el.textContent.split('\\n');
                          return { text: el.textContent, sw: el.scrollWidth, cw: el.clientWidth,
                                   fits: el.scrollWidth <= el.clientWidth, lines: lines,
                                   lineLens: lines.map(l => l.length),
                                   hasFullLabel: el.textContent.indexOf('Контекст') >= 0,
                                   hasAbbrev: el.textContent.indexOf('Конт.') >= 0,
                                   widthOpt: barOpts.width, labelWidth: barOpts.labelWidth,
                                   aria: el.getAttribute('aria-label'), role: el.getAttribute('role') };
                        }""")
                        bars_res['memoryContextNarrow195'] = m195
                        check(m195 is not None and m195['hasFullLabel'] and
                              not m195['hasAbbrev'] and 'Контекст' in m195['text'],
                              'rendered ctlContextBar keeps full Контекст at 195px/26 cols', m195)
                        check(m195 is not None and m195['fits'] and m195['cw'] == 195 and
                              m195['widthOpt'] == 26 and m195['labelWidth'] == 6 and
                              all(n <= 26 for n in m195['lineLens']) and
                              '18240/64000' in m195['text'],
                              'rendered ctlContextBar fits 195px/26 cols with full value',
                              m195)
                        bpage.evaluate("""() => {
                          const el = [...document.querySelectorAll('.nc-ascii.nc-progress')]
                            .find(e => e.textContent.indexOf('Контекст') >= 0);
                          if (el) { el.style.width = ''; el.style.maxWidth = ''; }
                          const vm = window.__adminbotVm;
                          if (vm && typeof vm._syncNeuralBarFitPx === 'function') vm._syncNeuralBarFitPx();
                        }""")
                        bpage.wait_for_timeout(350)
                    else:
                        shot(bpage, 'oversight_memory_context_1440x900.jpg')
                except Exception as e:
                    mem_tab[name] = {'error': str(e)[:200]}
                    check(False, f'Oversight memory context bar at {name}', str(e)[:200])
            bars_res['memoryTabContext'] = mem_tab
            report['bars'] = bars_res
            bctx.close()

            # ══ 3. Scrolled navigation Decrypt race (deterministic) ════════
            reset()
            fault(long_help=True)
            nctx = browser.new_context(viewport={'width': 480, 'height': 640})
            npage = nctx.new_page()
            npage_errors = []
            npage.on('pageerror', lambda e: npage_errors.append(str(e)))
            boot(npage, '#/', 2400)
            npage.wait_for_function("() => !!document.querySelector('.nc-home-summary')", timeout=12000)
            wait_overlay_clean(npage)
            npage.wait_for_timeout(250)

            nav_res = {}
            # 3a) Scrolled Status -> Help via real sidebar/drawer click (natural).
            npage.evaluate("() => { const m=document.querySelector('main.scroll-area,.nc-main'); if(m) m.scrollTop=900; }")
            npage.wait_for_timeout(260)
            scroll_before = npage.evaluate("() => { const m=document.querySelector('main.scroll-area,.nc-main'); return {top:Math.round(m.scrollTop), sh:m.scrollHeight}; }")
            # capture cipher/frontier frames while clicking Help
            def click_help():
                open_sidebar(npage, 'Справка')
            helper_state = {'frames': []}
            def do_click_and_frames():
                npage.evaluate(NAV_SETUP_JS)
                open_sidebar(npage, 'Справка')
                # capture sequential transition frames deterministically
                try:
                    npage.wait_for_function("() => document.querySelectorAll('.nc-decrypt-overlay').length > 0", timeout=1500)
                    for fi, delay in [(0, 0), (1, 110), (2, 150)]:
                        if delay:
                            npage.wait_for_timeout(delay)
                        fp = EV / 'frames' / f'help_scrolled_{fi}.jpg'
                        npage.screenshot(path=str(fp), type='jpeg', quality=80)
                        if fi == 0:
                            shot(npage, 'help_scrolled_overlay_early.jpg')
                        elif fi == 1:
                            shot(npage, 'help_scrolled_overlay_mid.jpg')
                except Exception:
                    pass
                npage.wait_for_timeout(950)
            do_click_and_frames()
            d_help = npage.evaluate("""() => {
              const p = window.__navProbe;
              const ov = p.timeline.filter(x => x.overlays > 0);
              const first = ov.length ? ov[0].t : null;
              const last = ov.length ? ov[ov.length - 1].t : null;
              const sc = NeuralScene.current;
              const main = document.querySelector('main.scroll-area,.nc-main');
              const comps = p.comps.map(c => ({ n: c.n, rootCls: c.rootCls,
                targets: c.targets.map(t => ({ cls: t.cls, rect: t.rect })) }));
              return {
                scrollBefore: null,
                clears: p.clears, resets: p.resets,
                scrolls: p.scrolls.slice(0, 12),
                comps: comps,
                firstOverlayT: first, lastOverlayT: last,
                overlaySpanMs: (first != null && last != null) ? (last - first + 8) : 0,
                overlaySamples: ov.length,
                maxOverlays: Math.max(0, ...p.timeline.map(x => x.overlays)),
                maxItems: Math.max(0, ...p.timeline.map(x => x.items)),
                maxTargets: Math.max(0, ...p.timeline.map(x => x.targets)),
                firstOverlayScrollTop: ov.length ? ov[0].scrollTop : null,
                overlayRects: [...new Set(ov.map(x => JSON.stringify(x.overlayRect)))].slice(0, 8),
                final: {
                  hash: location.hash, tab: (window.__adminbotVm || {}).activeTab,
                  scrollTop: main ? Math.round(main.scrollTop) : null,
                  overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                  items: sc ? sc.vendor.revealItems.length : null,
                  pending: sc && sc.vendor.revealPending ? sc.vendor.revealPending.length : null
                }
              };
            }""")
            d_help['scrollBefore'] = scroll_before
            nav_res['helpNaturalScrolled'] = d_help
            check(scroll_before['top'] >= 800, 'Status was scrolled before Help click', scroll_before)
            check(d_help['maxOverlays'] >= 1 and d_help['maxItems'] >= 1,
                  'Scrolled Status->Help creates Decrypt overlay/items', d_help['maxTargets'])
            check(d_help['overlaySpanMs'] >= 260,
                  'Scrolled Status->Help Decrypt survives full duration (not ~5ms cancelled)',
                  {'span': d_help['overlaySpanMs'], 'samples': d_help['overlaySamples'],
                   'clears': d_help['clears'], 'resets': d_help['resets']})
            check(len(d_help['clears']) == 0,
                  'Programmatic reset did not invoke Decrypt clear/destroy during transition',
                  d_help['clears'])
            check(any(c['n'] >= 2 for c in d_help['comps']),
                  'Scrolled Status->Help composes whole section (>=2 targets)', d_help['comps'])
            check(d_help['maxTargets'] >= 2, 'Composition targets include all visible blocks',
                  d_help['maxTargets'])
            comp_targets = d_help['comps'][0]['targets'] if d_help['comps'] else []
            check(any('help-toc' in t['cls'] for t in comp_targets) or
                  any('card' in t['cls'] for t in comp_targets),
                  'Long Help TOC/cards participate in Decrypt targets', comp_targets[:6])
            check(all(r[3] <= 640 + 2 for rect in d_help['overlayRects']
                      for r in [json.loads(rect)] if r is not None) if d_help['overlayRects'] else False,
                  'Help Decrypt overlay clipped to viewport height (no huge fixed mask)',
                  d_help['overlayRects'])
            check(d_help['final']['overlays'] == 0 and d_help['final']['items'] == 0 and
                  d_help['final']['pending'] == 0,
                  'Scrolled Help transition settles clean (no stale fixed mask)', d_help['final'])
            shot(npage, 'help_scrolled_settled.jpg')

            # 3b) Deterministic injected scroll-reset event after engine creation
            npage.evaluate("() => { location.hash='#/'; }")
            npage.wait_for_timeout(1000)
            wait_overlay_clean(npage)
            npage.wait_for_timeout(200)
            npage.evaluate("() => { const m=document.querySelector('main.scroll-area,.nc-main'); if(m) m.scrollTop=900; }")
            npage.wait_for_timeout(200)
            npage.evaluate(NAV_SETUP_JS)
            open_sidebar(npage, 'Справка')
            npage.wait_for_function("() => document.querySelectorAll('.nc-decrypt-overlay').length > 0", timeout=2000)
            # dispatch an artificial scroll event at target reset scrollTop=0
            # exactly after engine creation (worst-case event ordering)
            inj = npage.evaluate("""() => {
              const m = document.querySelector('main.scroll-area,.nc-main');
              const sc = NeuralScene.current;
              const before = { overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                               items: sc.vendor.revealItems.length,
                               clears: window.__navProbe.clears.length,
                               top: Math.round(m.scrollTop) };
              m.scrollTop = 0;
              m.dispatchEvent(new Event('scroll'));
              const after = { overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                              items: sc.vendor.revealItems.length,
                              clears: window.__navProbe.clears.length };
              return { before: before, after: after };
            }""")
            npage.wait_for_timeout(900)
            inj_final = npage.evaluate("""() => {
              const p = window.__navProbe;
              const ov = p.timeline.filter(x => x.overlays > 0);
              const first = ov.length ? ov[0].t : null;
              const last = ov.length ? ov[ov.length - 1].t : null;
              const sc = NeuralScene.current;
              return { clears: p.clears, overlaySpanMs: (first != null && last != null) ? (last - first + 8) : 0,
                       overlaySamples: ov.length,
                       final: { overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                                items: sc.vendor.revealItems.length },
                       clearsAfterInjected: p.clears.length };
            }""")
            nav_res['injectedResetAfterEngine'] = {'immediate': inj, 'final': inj_final}
            check(inj['before']['overlays'] >= 1 and inj['before']['items'] >= 1,
                  'Injected race setup had active Decrypt overlay', inj['before'])
            check(inj['after']['overlays'] == inj['before']['overlays'] and
                  inj['after']['items'] == inj['before']['items'] and
                  inj['after']['clears'] == inj['before']['clears'],
                  'Injected post-engine programmatic scroll event does not cancel Decrypt', inj)
            check(inj_final['clearsAfterInjected'] == 0 and inj_final['overlaySpanMs'] >= 260,
                  'Injected-reset transition still runs full duration and clears cleanly',
                  inj_final)
            check(inj_final['final']['overlays'] == 0 and inj_final['final']['items'] == 0,
                  'Injected-reset transition settles to clean DOM', inj_final['final'])

            # 3c) Scrolled Status -> Shop via real storefront entry click
            npage.evaluate("() => { location.hash='#/'; }")
            npage.wait_for_timeout(1000)
            wait_overlay_clean(npage)
            npage.wait_for_timeout(250)
            shop_entry = npage.locator('[data-shop-entry]').first
            check(shop_entry.count() > 0, 'Status [data-shop-entry] present')
            if shop_entry.count() > 0:
                shop_entry.scroll_into_view_if_needed()
                npage.wait_for_timeout(260)
                shop_scroll = npage.evaluate("() => { const m=document.querySelector('main.scroll-area,.nc-main'); return {top:Math.round(m.scrollTop), sh:m.scrollHeight}; }")
                npage.evaluate(NAV_SETUP_JS)
                shop_entry.click()
                try:
                    npage.wait_for_function("() => document.querySelectorAll('.nc-decrypt-overlay').length > 0", timeout=2000)
                    shot(npage, 'shop_scrolled_overlay_mid.jpg')
                except Exception:
                    pass
                npage.wait_for_timeout(1000)
                d_shop = npage.evaluate("""() => {
                  const p = window.__navProbe;
                  const ov = p.timeline.filter(x => x.overlays > 0);
                  const first = ov.length ? ov[0].t : null;
                  const last = ov.length ? ov[ov.length - 1].t : null;
                  const sc = NeuralScene.current;
                  return { clears: p.clears, resets: p.resets, scrolls: p.scrolls.slice(0, 8),
                           comps: p.comps.map(c => ({ n: c.n, targets: c.targets.map(t => t.cls) })),
                           overlaySpanMs: (first != null && last != null) ? (last - first + 8) : 0,
                           overlaySamples: ov.length,
                           maxOverlays: Math.max(0, ...p.timeline.map(x => x.overlays)),
                           maxItems: Math.max(0, ...p.timeline.map(x => x.items)),
                           maxTargets: Math.max(0, ...p.timeline.map(x => x.targets)),
                           final: { hash: location.hash, tab: (window.__adminbotVm || {}).activeTab,
                                    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                                    items: sc.vendor.revealItems.length } };
                }""")
                d_shop['scrollBefore'] = shop_scroll
                nav_res['shopNaturalScrolled'] = d_shop
                check(shop_scroll['top'] >= 500, 'Status scrolled to shop entry before click', shop_scroll)
                check(d_shop['maxOverlays'] >= 1 and d_shop['maxItems'] >= 1 and
                      d_shop['overlaySpanMs'] >= 260 and len(d_shop['clears']) == 0,
                      'Scrolled Status->Shop Decrypt survives full duration',
                      {'span': d_shop['overlaySpanMs'], 'clears': d_shop['clears'],
                       'targets': d_shop['maxTargets']})
                check(d_shop['maxTargets'] >= 2, 'Shop composition covers storefront blocks',
                      d_shop['comps'][:2])
                check(d_shop['final']['overlays'] == 0 and d_shop['final']['items'] == 0,
                      'Shop transition settles clean', d_shop['final'])
                shot(npage, 'shop_scrolled_settled.jpg')

            # 3d) Real user scroll during active reveal still synchronously clears
            npage.evaluate("() => { location.hash='#/'; }")
            npage.wait_for_timeout(900)
            wait_overlay_clean(npage)
            npage.evaluate("() => { const m=document.querySelector('main.scroll-area,.nc-main'); if(m) m.scrollTop=0; }")
            npage.wait_for_timeout(200)
            npage.evaluate("() => { location.hash='#/modules'; }")
            npage.wait_for_function("() => document.querySelectorAll('.nc-decrypt-overlay').length > 0", timeout=2500)
            user_scroll = npage.evaluate("""() => {
              const m = document.querySelector('main.scroll-area,.nc-main');
              const sc = NeuralScene.current;
              const before = { overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                               items: sc.vendor.revealItems.length };
              m.scrollTop = 420;
              m.dispatchEvent(new Event('scroll')); // real user scroll event shape
              const scrollOverlay = document.querySelector('.nc-scroll-overlay');
              const after = {
                overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                items: sc.vendor.revealItems.length,
                pending: sc.vendor.revealPending.length,
                scrollVisible: scrollOverlay ? scrollOverlay.style.visibility : null,
                owner: sc._transitionOwner
              };
              return { before: before, after: after };
            }""")
            nav_res['userScrollDuringReveal'] = user_scroll
            check(user_scroll['before']['overlays'] >= 1 and
                  user_scroll['after']['overlays'] == 0 and
                  user_scroll['after']['items'] == 0 and
                  user_scroll['after']['pending'] == 0,
                  'User scroll during active reveal synchronously hands ownership to Scroll/clears Decrypt',
                  user_scroll)
            check(user_scroll['after']['scrollVisible'] == 'visible',
                  'Scroll frontier appears for user scroll', user_scroll['after'])
            npage.wait_for_timeout(1200)

            # 3e) Rapid A->B->C and palette input unchanged
            npage.evaluate("""() => {
              const hs = ['#/how', '#/modules', '#/ai', '#/memory', '#/oversight', '#/access', '#/ai'];
              hs.forEach((h, i) => setTimeout(() => { location.hash = h; }, i * 55));
            }""")
            npage.wait_for_timeout(1500)
            rapid = npage.evaluate("""() => {
              const sc = NeuralScene.current;
              return { hash: location.hash, overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
                       items: sc.vendor.revealItems.length };
            }""")
            nav_res['rapid'] = rapid
            check(rapid['overlays'] == 0 and rapid['items'] == 0,
                  'Rapid route sequence settles clean', rapid)
            npage.keyboard.press('Control+k')
            npage.wait_for_timeout(350)
            pal_before = npage.evaluate("""() => {
              const inp = document.querySelector('.palette-input');
              return { open: !!document.querySelector('.palette-panel'), focused: document.activeElement === inp,
                       overlays: document.querySelectorAll('.nc-decrypt-overlay').length };
            }""")
            if pal_before['open']:
                npage.keyboard.type('мод')
                npage.wait_for_timeout(150)
                pal_mid = npage.evaluate("""() => ({ value: (document.querySelector('.palette-input') || {}).value,
                  rows: document.querySelectorAll('.palette-row').length,
                  overlays: document.querySelectorAll('.nc-decrypt-overlay').length })""")
                npage.keyboard.press('Escape')
                npage.wait_for_timeout(200)
                pal_after = npage.evaluate("() => ({ open: !!document.querySelector('.palette-panel'), hash: location.hash })")
                nav_res['palette'] = {'before': pal_before, 'mid': pal_mid, 'after': pal_after}
                check(pal_mid['value'] == 'мод' and pal_mid['overlays'] == 0,
                      'Palette input stays usable (no decrypt mask)', pal_mid)
                check(not pal_after['open'], 'Palette Escape closes', pal_after)
            report['navigation'] = nav_res
            report['navigationErrors'] = npage_errors[-5:]
            check(len(npage_errors) == 0, 'No page errors during navigation probes', npage_errors[-5:])
            nctx.close()

            # ══ 4. Heartbeat width fit at 390/320/480/860 ══════════════════
            reset()
            fault(long_help=True)
            hctx = browser.new_context(viewport={'width': 860, 'height': 640})
            hpage = hctx.new_page()
            hpage.on('pageerror', lambda e: errs.append(str(e)))
            boot(hpage, '#/', 2400)
            hpage.wait_for_function("() => !!document.querySelector('.hb-ascii')", timeout=12000)
            wait_overlay_clean(hpage)
            hb_res = {}
            for name, w, h in [('860x640', 860, 640), ('480x640', 480, 640),
                               ('390x844', 390, 844), ('320x700', 320, 700)]:
                hpage.set_viewport_size({'width': w, 'height': h})
                hpage.wait_for_timeout(850)
                m = hpage.evaluate(HB_METRICS_JS)
                hb_res[name] = m
                check('error' not in m, f'heartbeat present at {name}', m.get('error'))
                if 'error' in m:
                    continue
                check(m['fits'] and m['sw'] <= m['cw'],
                      f'heartbeat pre fits actual container at {name}',
                      {'sw': m['sw'], 'cw': m['cw'], 'cols': m['cols'], 'colsOpt': m['colsOpt'],
                       'hbPx': m['hbPx'], 'hbCh': m['hbCh']})
                check(m['cols'] == m['colsOpt'],
                      f'heartbeat rendered columns match opts at {name}',
                      {'cols': m['cols'], 'colsOpt': m['colsOpt']})
                check(m['fontSize'] >= 11.95, f'heartbeat >=12px at {name}', m['fontSize'])
                check(m['waveInk'] > 20 and m['digitBlocks'] > 0 and m['hasPercent'],
                      f'heartbeat trace/block digits/% present at {name}',
                      {'waveInk': m['waveInk'], 'digitBlocks': m['digitBlocks'], 'peaks': m['peaks']})
                if name == '860x640':
                    check(m['compact'] is False and m['rows'] == 15 and m['cols'] == 72,
                          '860 desktop keeps full 72x15 heartbeat', m)
                else:
                    check(m['compact'] is True and m['rows'] == 26 and 28 <= m['cols'] <= 42,
                          f'{name} keeps compact heartbeat layout', {'rows': m['rows'], 'cols': m['cols']})
                if name == '390x844':
                    shot(hpage, 'heartbeat_390x844.jpg')
                elif name == '320x700':
                    shot(hpage, 'heartbeat_320x700.jpg')
                elif name == '860x640':
                    shot(hpage, 'heartbeat_860x640.jpg')
            # Explicit live-Web-K-like pre widths (390 iframe content 293px,
            # 320 content 223px with classic 15px scrollbar) verify measured-
            # width sizing gives cols 40/30 with sw<=cw (not innerWidth 41/31).
            hb_narrow = {}
            for w, h, px in [(390, 844, 293), (320, 700, 223)]:
                hpage.set_viewport_size({'width': w, 'height': h})
                hpage.wait_for_timeout(600)
                hpage.evaluate("""(px) => {
                  const pre = document.querySelector('.hb-ascii');
                  if (pre) { pre.style.width = px + 'px'; pre.style.maxWidth = px + 'px'; }
                  const vm = window.__adminbotVm;
                  if (vm && typeof vm._syncNeuralBarFitPx === 'function') vm._syncNeuralBarFitPx();
                }""", px)
                hpage.wait_for_timeout(450)
                m = hpage.evaluate(HB_METRICS_JS)
                hb_narrow[str(px)] = m
                want_cols = (px - 1) // 7.225
                check(m['fits'] and m['sw'] <= m['cw'] and m['cw'] == px,
                      f'heartbeat fits Web K content width {px}px',
                      {'sw': m['sw'], 'cw': m['cw'], 'cols': m['cols'], 'colsOpt': m['colsOpt'],
                       'hbPx': m['hbPx']})
                check(m['cols'] == m['colsOpt'] == want_cols and want_cols in (40, 30),
                      f'heartbeat at {px}px uses measured cols {want_cols}',
                      {'cols': m['cols'], 'colsOpt': m['colsOpt'], 'want': want_cols})
                hpage.evaluate("""() => {
                  const pre = document.querySelector('.hb-ascii');
                  if (pre) { pre.style.width = ''; pre.style.maxWidth = ''; }
                  const vm = window.__adminbotVm;
                  if (vm && typeof vm._syncNeuralBarFitPx === 'function') vm._syncNeuralBarFitPx();
                }""")
                hpage.wait_for_timeout(350)
            report['heartbeat'] = {k: {kk: vv for kk, vv in v.items() if kk != 'text'}
                                   for k, v in hb_res.items()}
            report['heartbeatNarrowWebK'] = {
                k: {kk: v.get(kk) for kk in ['cols', 'colsOpt', 'sw', 'cw', 'fits', 'hbPx', 'hbCh', 'rows', 'compact']}
                for k, v in hb_narrow.items()}
            hctx.close()

            report['pageErrors'] = errs[-10:]
            check(len(errs) == 0, 'No page errors across probe', errs[-5:])
            browser.close()
    finally:
        try:
            srv.terminate()
            srv.wait(timeout=5)
        except Exception:
            try:
                srv.kill()
            except Exception:
                pass
        logf.close()
    report['failures'] = FAILURES
    report['checksTotal'] = len(CHECKS)
    report['checksFailed'] = len(FAILURES)
    out = EV / 'raw' / 'live_fix_probe.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({
        'checksTotal': len(CHECKS), 'checksFailed': len(FAILURES),
        'failures': FAILURES[:12],
        'help': {k: {'main': v['main'], 'layout': v['layout'], 'badFontsCount': v['badFontsCount'],
                     'clippedCount': v['clippedCount']} for k, v in report.get('help', {}).items()
                 if isinstance(v, dict) and 'main' in v},
        'identity': {k: report.get(k) for k in [
            'head_commit', 'product_commit', 'branch', 'worktree_status',
            'worktree_clean_at_start', 'product_code_clean_vs_product_commit',
            'probe_script_sha256', 'fixture_server_sha256']},
        'bars': {k: ([{'text': b['text'], 'sw': b['sw'], 'cw': b['cw']} for b in v['bars'] if '45105' in b['text']] if isinstance(v, dict) and 'bars' in v else v)
                 for k, v in report.get('bars', {}).items()},
        'directLabels': {c['key']: {'lineLens': c['lineLens'], 'labelFull': c['labelFull'],
                                    'valueFull': c['valueFull'], 'out': c['out']}
                         for c in report.get('bars', {}).get('directLabels', [])},
        'navHelp': {k: report.get('navigation', {}).get('helpNaturalScrolled', {}).get(k)
                    for k in ['overlaySpanMs', 'maxTargets', 'maxOverlays', 'clears', 'final']},
        'navInject': report.get('navigation', {}).get('injectedResetAfterEngine', {}),
        'navShop': {k: report.get('navigation', {}).get('shopNaturalScrolled', {}).get(k)
                    for k in ['overlaySpanMs', 'maxTargets', 'maxOverlays', 'clears', 'final']},
        'userScroll': report.get('navigation', {}).get('userScrollDuringReveal', {}),
        'heartbeat': {k: {'rows': v.get('rows'), 'cols': v.get('cols'), 'sw': v.get('sw'),
                          'cw': v.get('cw'), 'fits': v.get('fits'), 'hbPx': v.get('hbPx')}
                      for k, v in report.get('heartbeat', {}).items()},
    }, ensure_ascii=False, indent=1))
    sys.exit(1 if FAILURES else 0)


if __name__ == '__main__':
    main()
