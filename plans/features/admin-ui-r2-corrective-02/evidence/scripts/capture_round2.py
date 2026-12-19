#!/usr/bin/env python3
"""Round-2 independent-verification corrective evidence capture.
Uses the real candidate web/ via local fixture + headless Chromium/SwiftShader.
Writes raw/round2_capture.json, updated shots/video and temporary frames only
under this evidence directory; no production/network writes.
"""
import subprocess, time, sys, json, os, shutil, base64, pathlib, urllib.request, hashlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'; RAW = EV / 'raw'; VIDEO = EV / 'video'; FRAMES = EV / 'frames'
for d in (SHOTS, RAW, VIDEO, FRAMES): d.mkdir(parents=True, exist_ok=True)
PORT = 8960
BASE = f'http://127.0.0.1:{PORT}/web/'
API = f'http://127.0.0.1:{PORT}'
ARGS = ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader', '--disable-dev-shm-usage',
        '--autoplay-policy=no-user-gesture-required']
HOOK = """(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    return orig.call(this, type, opts);
  };
})();"""

def fault(**kw):
    req = urllib.request.Request(API + '/__test/fault', data=json.dumps(kw).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try: return urllib.request.urlopen(req, timeout=5).read().decode()
    except Exception as e: return str(e)

def reset():
    req = urllib.request.Request(API + '/__test/reset', data=b'{}',
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try: return urllib.request.urlopen(req, timeout=5).read().decode()
    except Exception as e: return str(e)

def shot(page, name, locator=None):
    path = str(SHOTS / name)
    if locator is not None:
        locator.screenshot(path=path, type='jpeg', quality=78)
    else:
        page.screenshot(path=path, type='jpeg', quality=78)

def ready(page, hash_route=''):
    page.goto(BASE + hash_route, wait_until='domcontentloaded')
    page.wait_for_function("() => document.body && document.body.classList.contains('app-ready')", timeout=20000)

def refresh(page):
    page.evaluate("() => { const b = document.querySelector('.nc-home-summary__head button'); if (b) b.click(); }")
    try:
        page.wait_for_function("() => !window.__adminbotVm.statusRefreshing", timeout=10000)
    except Exception:
        pass
    page.wait_for_timeout(350)

def install_reveal_recorder(page):
    page.evaluate("""() => {
      window.__revFrames = [];
      if (!window.__revHooked) {
        window.__revHooked = true;
        const orig = window.NeuralVendor.createDecryptReveal;
        window.NeuralVendor.createDecryptReveal = function(elements, opts) {
          const inst = orig.apply(this, arguments);
          if (inst && inst.setReveal) {
            const os = inst.setReveal.bind(inst);
            let lastStep = -1;
            let pending = false;
            function capture(prog) {
              try {
                const oc = elements.output;
                const sc = document.createElement('canvas');
                sc.width = Math.min(600, oc.width); sc.height = Math.min(400, oc.height);
                const sx = sc.getContext('2d'); sx.drawImage(oc, 0, 0, sc.width, sc.height);
                const d = sx.getImageData(0, 0, sc.width, sc.height).data;
                let full = 0, zero = 0, semi = 0, sum = 0;
                for (let i = 0; i < d.length; i += 4) {
                  const a = d[i + 3]; sum += a;
                  if (a === 0) zero++; else if (a >= 250) full++; else semi++;
                }
                const n = d.length / 4;
                if (zero === n) return; // not painted yet
                let src = null;
                try {
                  const s = elements.source;
                  const sd = s.getContext('2d').getImageData(0, 0, s.width, s.height).data;
                  let sz = 0, ssm = 0, sfu = 0;
                  for (let i = 3; i < sd.length; i += 4) {
                    const a = sd[i];
                    if (a === 0) sz++; else if (a >= 250) sfu++; else ssm++;
                  }
                  const sn = sd.length / 4;
                  src = { w: s.width, h: s.height, zero: +(sz / sn).toFixed(2),
                          semi: +(ssm / sn).toFixed(2), full: +(sfu / sn).toFixed(2) };
                } catch (e2) {}
                window.__revFrames.push({
                  prog: +prog.toFixed(2),
                  target: String(elements.content.className || '').slice(0, 70),
                  outW: oc.width, outH: oc.height,
                  full: +(full / n).toFixed(2), semi: +(semi / n).toFixed(2),
                  zero: +(zero / n).toFixed(2), meanA: +(sum / n / 255).toFixed(2),
                  src,
                  png: oc.toDataURL('image/jpeg', 0.82)
                });
              } catch (e) {
                window.__revFrames.push({ prog: +prog.toFixed(2), err: String(e) });
              }
            }
            inst.setReveal = function(prog, x, y, mr) {
              const r = os(prog, x, y, mr);
              const step = Math.floor(prog * 8 + 1e-6);
              if (step !== lastStep) {
                lastStep = step;
                const p0 = prog;
                requestAnimationFrame(() => requestAnimationFrame(() => capture(p0)));
              }
              return r;
            };
          }
          return inst;
        };
      }
    }""")

def flush_rev_frames(page, tag, keep_progs=None):
    frames = page.evaluate("() => { const f = window.__revFrames || []; window.__revFrames = []; return f; }")
    meta = []
    for i, f in enumerate(frames):
        m = {k: v for k, v in f.items() if k != 'png'}
        if f.get('png') and (keep_progs is None or any(abs(f.get('prog', -1) - p) < 0.07 for p in keep_progs)):
            path = SHOTS / f'round2_decrypt_{tag}_{i:02d}_p{int(round(f["prog"] * 100)):02d}.jpg'
            path.write_bytes(base64.b64decode(f['png'].split(',', 1)[1]))
            m['file'] = path.name
        meta.append(m)
    return {'frames': meta, 'distinctProgress': sorted(set(f.get('prog') for f in meta))}

def compress_video(src, dst, crf=36):
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-i', str(src),
           '-vf', 'scale=1280:-2:flags=lanczos', '-c:v', 'libvpx-vp9',
           '-b:v', '0', '-crf', str(crf), '-row-mt', '1', '-an', str(dst)]
    subprocess.run(cmd, check=True, timeout=120)

def canvas_stats_js():
    return """() => {
      const bc = document.querySelector('canvas[data-neural-brain]');
      const nc = document.querySelector('.nc-brain__noise');
      const out = { brainReady: (document.querySelector('.nc-brain') || {}).getAttribute ? document.querySelector('.nc-brain').getAttribute('data-brain-ready') : null };
      if (bc && bc.width) {
        const c = document.createElement('canvas'); c.width = bc.width; c.height = bc.height;
        const x = c.getContext('2d'); x.drawImage(bc, 0, 0);
        const d = x.getImageData(0, 0, c.width, c.height).data;
        let black = 0, opaque = 0, partial = 0, lower = 0, alphaPx = 0;
        for (let y = 0; y < c.height; y++) for (let xx = 0; xx < c.width; xx++) {
          const i = (y * c.width + xx) * 4, a = d[i + 3];
          if (a > 8) { alphaPx++; if (y > 150 && a === 255) lower++; }
          if (a === 255) { opaque++; if (d[i] < 12 && d[i + 1] < 12 && d[i + 2] < 12) black++; }
          else if (a > 8) partial++;
        }
        out.brain = { w: c.width, h: c.height, black, opaque, partial, lower, alphaPx };
      }
      if (nc && nc.width) {
        const x = nc.getContext('2d'); const d = x.getImageData(0, 0, nc.width, nc.height).data;
        let nz = 0, sumA = 0, sumRGB = 0, maxRGB = 0;
        for (let i = 0; i < d.length; i += 4) {
          const a = d[i + 3]; if (a > 0) nz++; sumA += a;
          const s = d[i] + d[i + 1] + d[i + 2]; sumRGB += s; if (s > maxRGB) maxRGB = s;
        }
        const n = d.length / 4;
        out.noise = { w: nc.width, h: nc.height, nonzeroFrac: +(nz / n).toFixed(3),
          meanAlpha: +(sumA / n).toFixed(1), meanRGBsum: +(sumRGB / n).toFixed(1), maxRGBsum: maxRGB };
      }
      const st = window.NeuralScene && NeuralScene.stats ? NeuralScene.stats() : null;
      out.scene = st ? { effective: st.effective, budget: st.budget, autoMode: st.autoMode,
        reasons: (st.reasons || []).slice(-4), layers: st.layers } : null;
      return out;
    }"""

srv = subprocess.Popen([sys.executable, str(EV / 'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open('/tmp/opencode/round2_fixture.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(1.2)
report = {}
tmpdir = pathlib.Path('/tmp/opencode/round2_video'); shutil.rmtree(tmpdir, ignore_errors=True); tmpdir.mkdir(parents=True)
try:
  with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
    # ══ A. Desktop main capture ═══════════════════════════════════════════
    reset()
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    ctx.add_init_script(HOOK)
    page = ctx.new_page(); errs = []; page.on('pageerror', lambda e: errs.append(str(e)))
    ready(page)
    page.wait_for_timeout(2800)
    report['home'] = page.evaluate(canvas_stats_js())
    shot(page, 'home_1440.jpg')
    page.locator('.nc-home-brain-frame').screenshot(path=str(SHOTS / 'brain_window_1440_a.jpg'), type='jpeg', quality=78)
    page.wait_for_timeout(900)
    page.locator('.nc-home-brain-frame').screenshot(path=str(SHOTS / 'brain_window_1440_b.jpg'), type='jpeg', quality=78)
    report['home_after_pose'] = page.evaluate(canvas_stats_js())
    # VHS source debug (composited on dark) + hidden/visible compare
    try:
      vj = page.evaluate("""() => {
        const sc = NeuralScene.current; if (!sc || !sc.vendor || !sc.vendor.vhsSource) return null;
        const src = sc.vendor.vhsSource; const c = document.createElement('canvas'); c.width=src.width; c.height=src.height;
        const x = c.getContext('2d'); x.fillStyle='#0a0d12'; x.fillRect(0,0,c.width,c.height); x.drawImage(src,0,0);
        const d = x.getImageData(0,0,c.width,c.height).data; let sum=0; for(let i=0;i<d.length;i+=4) sum += d[i]+d[i+1]+d[i+2];
        return {w:src.width,h:src.height,meanRGBsum:+(sum/(d.length/4)).toFixed(1), png:c.toDataURL('image/jpeg',0.82)};
      }""")
      if vj and vj.get('png'):
        (SHOTS / 'vhs_source_debug_1440.jpg').write_bytes(base64.b64decode(vj['png'].split(',',1)[1]))
        report['vhs_source'] = {k:v for k,v in vj.items() if k!='png'}
    except Exception as e:
      report['vhs_source_error'] = str(e)
    page.evaluate("() => { const v=document.querySelector('.nc-vhs'); if(v) v.style.display='none'; }")
    page.wait_for_timeout(120); shot(page, 'home_1440_vhs_hidden.jpg')
    page.evaluate("() => { const v=document.querySelector('.nc-vhs'); if(v) v.style.display=''; }")
    page.wait_for_timeout(120); shot(page, 'home_1440_vhs_visible.jpg')
    # Heartbeat timing + controller phase continuity across real status refresh
    page.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed(); page.wait_for_timeout(350)
    shot(page, 'heartbeat_1440_initial.jpg')
    hb_before = page.evaluate("""() => new Promise(resolve => {
      const out = []; const t0 = performance.now();
      const tick = () => { const e = NeuralASCII.coordinator.entries().find(x=>x.name==='heartbeat');
        out.push({wall: performance.now(), t: e ? e.t : null, visible: e ? e.visible : null});
        if (out.length < 12) requestAnimationFrame(tick); else resolve(out); };
      requestAnimationFrame(tick);
    })""")
    # wait ~2s wall then trace slope
    page.wait_for_timeout(2000)
    hb_slope_entries = page.evaluate("""() => new Promise(resolve => {
      const out = []; const t0 = performance.now();
      const tick = () => { const e = NeuralASCII.coordinator.entries().find(x=>x.name==='heartbeat');
        out.push({wall: performance.now(), t: e ? e.t : null});
        if (performance.now() - t0 < 1600) requestAnimationFrame(tick); else resolve(out); };
      requestAnimationFrame(tick);
    })""")
    rates = []
    for i in range(1, len(hb_slope_entries)):
      dw = (hb_slope_entries[i]['wall'] - hb_slope_entries[i-1]['wall']) / 1000.0
      dt = (hb_slope_entries[i]['t'] or 0) - (hb_slope_entries[i-1]['t'] or 0)
      if dw > 0.04 and hb_slope_entries[i]['t'] is not None: rates.append(dt / dw)
    report['heartbeat_timing'] = {'slopeAvg': round(sum(rates)/max(1,len(rates)), 3),
      'samples': len(hb_slope_entries), 'first': hb_slope_entries[:2], 'last': hb_slope_entries[-2:]}
    hb_pre = page.evaluate("""() => { const e=NeuralASCII.coordinator.entries().find(x=>x.name==='heartbeat'); const pre=document.querySelector('.hb-ascii'); return {t:e?e.t:null, text:pre?pre.textContent:null, series:window.__adminbotVm.hbSeries}; }""")
    refresh(page)
    page.wait_for_timeout(200)
    hb_post = page.evaluate("""() => { const e=NeuralASCII.coordinator.entries().find(x=>x.name==='heartbeat'); const pre=document.querySelector('.hb-ascii'); return {t:e?e.t:null, text:pre?pre.textContent:null, series:window.__adminbotVm.hbSeries}; }""")
    report['heartbeat_phase_continuity'] = {'beforeT': hb_pre['t'], 'afterT': hb_post['t'],
      'tDelta': (hb_post['t'] - hb_pre['t']) if hb_pre['t'] is not None and hb_post['t'] is not None else None,
      'textChanged': hb_pre['text'] != hb_post['text'], 'seriesLen': len(hb_post['series'] or [])}
    # Uptime header/server section
    try: page.locator('[data-status-uptime]').scroll_into_view_if_needed()
    except Exception: pass
    page.wait_for_timeout(500)
    report['uptime_1440'] = page.evaluate("""() => {
      const w=document.querySelector('[data-status-uptime]'); const pre=w&&w.querySelector('pre');
      return w?{aria:w.getAttribute('aria-label'), preCw:pre.clientWidth, preSw:pre.scrollWidth,
        preW:pre.getBoundingClientRect().width, cw:w.getBoundingClientRect().width, sw:w.scrollWidth,
        cols:pre?Math.max(...pre.textContent.split('\\n').map(l=>l.length)):null,
        lines:pre?pre.textContent.split('\\n').slice(0,6):null, appAria:window.__adminbotVm.statusUptimeAria,
        buckets:window.__adminbotVm.statusUptimeBuckets.length, rawBuckets:(window.__adminbotVm.statusData.uptime.buckets||[]).length}:null;
    }""")
    shot(page, 'uptime_bar_1440.jpg', page.locator('[data-status-uptime]'))
    # Gauge spring from real CPU change
    page.locator('.nc-gauge-details summary').click(); page.wait_for_timeout(400)
    gb = page.evaluate("() => ({from:window.__adminbotVm.heartbeatCpuPrevious, value:window.__adminbotVm.statusSys.cpu, series:window.__adminbotVm.hbSeries})")
    fault(server_cpu_percent=72.4); refresh(page)
    gf = []
    for _ in range(20):
      gf.append(page.evaluate("() => { const pre=document.querySelector('.nc-gauge-details pre'); return {t:Math.round(performance.now()), text:pre?pre.textContent:null}; }"))
      page.wait_for_timeout(100)
    report['gauge_spring'] = {'before': gb, 'frames': len(gf), 'distinctFrames': len(set(x['text'] for x in gf)),
      'changed': len(set(x['text'] for x in gf)) > 1, 'series': page.evaluate("() => window.__adminbotVm.hbSeries"),
      'fromAfter': page.evaluate("() => window.__adminbotVm.heartbeatCpuPrevious")}
    shot(page, 'round2_gauge_spring.jpg', page.locator('.nc-gauge-details'))
    # Critical unavailable state (desktop 72x15 heart rows)
    fault(status_problem=True); refresh(page); page.wait_for_timeout(350)
    hearts = []
    for _ in range(16):
      hearts.append(page.evaluate("() => { const pre=document.querySelector('.hb-ascii'); const l=pre?pre.textContent.split('\\n'):[]; return {heart:l.slice(10,13).join('\\n'), state:window.__adminbotVm.hbState, cls:document.querySelector('.hb-wrap--ascii')?.className}; }"))
      page.wait_for_timeout(110)
    report['heartbeat_critical'] = {'state': hearts[0]['state'], 'cls': hearts[0]['cls'],
      'samples': len(hearts), 'distinctHeartFrames': len(set(x['heart'] for x in hearts))}
    shot(page, 'heartbeat_1440_critical.jpg', page.locator('[data-status-seg="heartbeat"]'))
    fault(status_problem=False, server_cpu_percent=23.4); refresh(page); page.wait_for_timeout(350)
    report['heartbeat_recovered'] = page.evaluate("() => ({state:window.__adminbotVm.hbState, cls:document.querySelector('.hb-wrap--ascii')?.className, reason:window.__adminbotVm.hbReason})")
    shot(page, 'heartbeat_1440_recovered.jpg', page.locator('[data-status-seg="heartbeat"]'))
    report['errors_main'] = errs[:10]
    ctx.close()

    # ══ B. Skeleton loading geometry ══════════════════════════════════════
    reset(); fault(summary_delay_ms=3200, status_delay_ms=3200)
    c2 = browser.new_context(viewport={'width': 1440, 'height': 900})
    p2 = c2.new_page(); ready(p2, '#/ai'); p2.wait_for_timeout(600)
    report['skeleton'] = p2.evaluate("""() => {
      const pre=document.querySelector('.nc-ai-loading .nc-ascii-recipe'); if(!pre) return {missing:true};
      const cs=getComputedStyle(pre); const lines=pre.textContent.split('\\n'); const lh=parseFloat(cs.lineHeight);
      const vis=Math.floor(pre.clientHeight/lh); const visText=lines.slice(0,vis).join('\\n');
      return {fontSize:cs.fontSize, lineHeight:lh, clientHeight:pre.clientHeight, scrollHeight:pre.scrollHeight,
        overflow:cs.overflow, maxHeight:cs.maxHeight, totalLines:lines.length, visibleLines:vis,
        allShimmer:/[░▒▓·]/.test(pre.textContent), visibleShimmer:/[░▒▓·]/.test(visText),
        shimmerRowIdx:lines.findIndex(l=>/[░▒▓·]/.test(l))};
    }""")
    shot(p2, 'round2_skeleton_ai_1440.jpg')
    try: p2.locator('.nc-ai-loading').screenshot(path=str(SHOTS / 'skeleton_ai_crop_1440.jpg'), type='jpeg', quality=78)
    except Exception: pass
    c2.close(); fault(summary_delay_ms=0, status_delay_ms=0)

    # ══ C. Scroll: valid trace, cache/strips, video + phases ══════════════
    reset()
    c3 = browser.new_context(viewport={'width': 1440, 'height': 900})
    c3.add_init_script(HOOK)
    p3 = c3.new_page(); ready(p3); p3.wait_for_timeout(2600)
    # valid raw trace on fixed document rows during controlled in-page scroll
    report['scroll_trace'] = p3.evaluate("""() => new Promise(resolve => {
      const m=document.querySelector('main.scroll-area'); m.scrollTop=0; const sc=NeuralScene.current;
      const samples=[]; const fixedRows=[800,900,1000,1100,1200,1300,1400]; const t0=performance.now();
      let top=0;
      const step=()=>{
        const el=performance.now()-t0;
        if(el<2600){ const phase=el<1350?1:-1; top=Math.max(0,Math.min(900, top+phase*32)); m.scrollTop=top;
          if(samples.length<900){ const out=sc.vendor.scrollOutput; const src=sc.vendor.scrollSource; let alpha=0,total=0;
            if(src && (samples.length%8===0)){ const d=src.getContext('2d').getImageData(0,0,src.width,src.height).data; total=src.width*src.height; for(let i=3;i<d.length;i+=4) if(d[i]>0) alpha++; }
            const rows={}; for(const y of fixedRows) rows[y]=Math.round(sc._scrollRowTarget(y)*100)/100;
            const frac=Object.values(rows).filter(v=>v>0.01&&v<0.99);
            samples.push({t:Math.round(el), top:Math.round(m.scrollTop), dir:phase, vis:out?out.style.visibility:null, settling:sc._scrollSettling,
              targetMid: rows[1000], targetFrac: rows[900], targetBottom: rows[1300], rowTargets:rows, fractionalRows:frac.length,
              srcAlpha: total?alpha:null, srcTotal: total||null});
          }
          requestAnimationFrame(step);
        } else setTimeout(()=>{ resolve({fixedRows, samples, fractionalSamples:samples.filter(s=>s.fractionalRows>0).length,
            visibleSamples:samples.filter(s=>s.vis==='visible').length}); }, 700);
      };
      requestAnimationFrame(step);
    })""")
    # widget blocks/strips + cache preserve + source snapshot
    p3.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=1500; m.dispatchEvent(new Event('scroll')); }")
    p3.wait_for_timeout(1200)
    p3.evaluate("() => { const m=document.querySelector('main.scroll-area'); m.scrollTop=2500; m.dispatchEvent(new Event('scroll')); }")
    p3.wait_for_timeout(2800)
    report['scroll_widgets'] = p3.evaluate("""() => {
      const sc=NeuralScene.current; const m=document.querySelector('main.scroll-area');
      const before=sc._scrollCache.size;
      const blocks=(sc._scrollBlocks||[]).map(b=>({cls:String(b.el.className||'').slice(0,70), stripOnly:!!b.stripOnly,
        surfaceOnly:!!b.surfaceOnly, h:Math.round(b.el.getBoundingClientRect().height), cached:sc._scrollCache.has(b.el)}));
      sc._applyBudgetLevel('scroll', 2, 'evidence budget probe');
      const after=sc._scrollCache.size;
      const src=sc.vendor.scrollSource; let srcStats=null;
      if(src){ const d=src.getContext('2d').getImageData(0,0,src.width,src.height).data; let nz=0; for(let i=3;i<d.length;i+=4) if(d[i]>0) nz++; srcStats={w:src.width,h:src.height,nonzeroFrac:+(nz/(d.length/4)).toFixed(2)}; }
      return {top:Math.round(m.scrollTop), blocks, stripOnly:blocks.filter(b=>b.stripOnly), cachedCount:before,
        cacheAfterBudgetShift:after, budgetLevel:sc._budget.scroll, srcStats};
    }""")
    # scroll source snapshot debug jpeg
    try:
      sj = p3.evaluate("""() => { const sc=NeuralScene.current; const src=sc.vendor.scrollSource; if(!src) return null;
        const c=document.createElement('canvas'); c.width=Math.min(800,src.width); c.height=Math.min(600,src.height);
        const x=c.getContext('2d'); x.fillStyle='#0a0d12'; x.fillRect(0,0,c.width,c.height); x.drawImage(src,0,0,c.width,c.height);
        return c.toDataURL('image/jpeg',0.82); }""")
      if sj: (SHOTS / 'round2_scroll_source_status2500.jpg').write_bytes(base64.b64decode(sj.split(',',1)[1]))
    except Exception as e: report['scroll_source_error'] = str(e)
    rep_s = p3.evaluate("""() => { const sc=NeuralScene.current; const out=sc.vendor.scrollOutput; return {settledVis:out&&out.style.visibility, settling:sc._scrollSettling, overlays:document.querySelectorAll('.nc-scroll-overlay').length}; }""")
    report['scroll_settled'] = rep_s
    shot(p3, 'scroll_settled_1440.jpg')
    c3.close()
    # Separate normal-speed wheel video through status down and reverse.
    reset()
    vdir_scroll = tmpdir / 'scroll'; shutil.rmtree(vdir_scroll, ignore_errors=True)
    c3v = browser.new_context(viewport={'width': 1440, 'height': 900}, record_video_dir=str(vdir_scroll),
                              record_video_size={'width': 1440, 'height': 900})
    p3v = c3v.new_page(); ready(p3v); p3v.wait_for_timeout(2400)
    scroll_actions = []
    def safe_point(pg):
      return pg.evaluate("""() => {
        const main=document.querySelector('main.scroll-area, .nc-main'); if(!main) return {x:700,y:500};
        const r=main.getBoundingClientRect();
        const bad=(q)=>{ if(!q||q===main) return false;
          if(q.matches&&q.matches('.sfeed-viewport,.ribbon-viewport,.cui-ps-popup,.app-drawer,[role="dialog"],.modal-backdrop,pre,code,textarea,input,select')) return true;
          try{const cs=getComputedStyle(q); if(/(auto|scroll)/.test(cs.overflowY)&&q.scrollHeight>q.clientHeight+4) return true;}catch(e){}
          return false; };
        for(let y=r.top+24;y<r.bottom-24;y+=36){ for(let x=r.left+20;x<r.right-20;x+=56){
          const el=document.elementFromPoint(x,y); if(!el||!main.contains(el)) continue;
          if(el.closest&&el.closest('a,button,input,select,textarea,[role="button"],summary,.cui-ps,.side-feed,.cognition-ribbons,.ribbon')) continue;
          let q=el,nested=false; while(q&&q!==main){ if(bad(q)){nested=true;break;} q=q.parentElement; }
          if(!nested) return {x, y};
        }}
        return {x:Math.round(r.left+r.width*0.5), y:Math.round(r.top+r.height*0.5)};
      }""")
    for direction, count in [(1, 16), (-1, 12)]:
      for i in range(count):
        pt = safe_point(p3v); p3v.mouse.move(pt['x'], pt['y']); p3v.mouse.wheel(0, direction * 120); p3v.wait_for_timeout(90)
        scroll_actions.append({'dir': direction, 'i': i, 'wallMs': p3v.evaluate("() => Math.round(performance.now())"),
          'top': p3v.evaluate("() => Math.round(document.querySelector('main.scroll-area').scrollTop)"),
          'vis': p3v.evaluate("() => NeuralScene.current.vendor.scrollOutput?.style.visibility"),
          'clip': p3v.evaluate("() => NeuralScene.current.vendor.scrollOutput?.style.clipPath")})
      if direction < 0: p3v.wait_for_timeout(350)
    p3v.wait_for_timeout(800)
    report['scroll_wheel_actions'] = scroll_actions
    c3v.close()
    vids = list(vdir_scroll.glob('*.webm'))
    if vids:
      try: compress_video(vids[0], VIDEO / 'candidate_scroll_normal_speed_1440.webm', 36)
      except Exception as e: report['scroll_video_error'] = str(e)

    # ══ D. Decrypt Reveal routes + dialogs with opacity/frames ════════════
    reset()
    c4 = browser.new_context(viewport={'width': 1440, 'height': 900})
    c4.add_init_script(HOOK)
    p4 = c4.new_page(); errs4 = []; p4.on('pageerror', lambda e: errs4.append(str(e)))
    ready(p4); p4.wait_for_timeout(2800)
    install_reveal_recorder(p4)
    # route to Memory via real sidebar click
    p4.locator('.sidebar-link', has_text='Память').first.click()
    p4.wait_for_timeout(900)
    report['decrypt_memory'] = flush_rev_frames(p4, 'memory', keep_progs=[])
    report['decrypt_memory']['settled'] = p4.evaluate("() => ({overlays:document.querySelectorAll('.nc-decrypt-overlay').length, items:NeuralScene.current.vendor.revealItems.length})")
    shot(p4, 'round2_decrypt_memory_clear_1440.jpg')
    # palette shell via keyboard
    p4.evaluate("() => { window.__revFrames = []; }")
    p4.keyboard.press('Control+k'); p4.wait_for_timeout(700)
    report['decrypt_palette'] = flush_rev_frames(p4, 'palette', keep_progs=[])
    report['decrypt_palette']['open'] = p4.evaluate("() => ({palette:!!document.querySelector('.palette-panel'), active:document.activeElement?.id, inputRect:(()=>{const i=document.querySelector('#palette-input'); if(!i) return null; const r=i.getBoundingClientRect(); return {w:Math.round(r.width),h:Math.round(r.height)};})(), overlays:document.querySelectorAll('.nc-decrypt-overlay').length})")
    p4.keyboard.type('модул'); p4.wait_for_timeout(150)
    report['decrypt_palette']['typing'] = p4.evaluate("() => ({value:document.querySelector('#palette-input')?.value, overlays:document.querySelectorAll('.nc-decrypt-overlay').length, results:document.querySelectorAll('.palette-row').length})")
    p4.keyboard.press('Escape'); p4.wait_for_timeout(500)
    report['decrypt_palette']['closed'] = p4.evaluate("() => ({palette:!!document.querySelector('.palette-panel'), overlays:document.querySelectorAll('.nc-decrypt-overlay').length, items:NeuralScene.current.vendor.revealItems.length})")
    # model task drawer via real flow AI -> LLM -> Настроить
    p4.locator('.sidebar-link', has_text='ИИ').first.click(); p4.wait_for_timeout(700)
    p4.locator('button', has_text='Открыть →').first.click(); p4.wait_for_timeout(1200)
    p4.evaluate("() => { window.__revFrames = []; }")
    btn = p4.locator('.model-task-row button', has_text='Настроить').first
    report['model_drawer_button'] = btn.count()
    if btn.count():
      btn.click(); p4.wait_for_timeout(280)
      dr_open = p4.evaluate("() => ({dialog:!!document.querySelector('.model-task-drawer__panel'), items:NeuralScene.current.vendor.revealItems.length, overlays:document.querySelectorAll('.nc-decrypt-overlay').length})")
      p4.wait_for_timeout(550)
      report['decrypt_model_drawer'] = flush_rev_frames(p4, 'model_drawer', keep_progs=[])
      report['decrypt_model_drawer']['dialog'] = dr_open
      p4.keyboard.press('Escape'); p4.wait_for_timeout(500)
    # 50 rapid route transitions cleanup
    p4.evaluate("() => { window.__revFrames = []; }")
    for i in range(50):
      p4.evaluate("(h) => { location.hash = h; }", ['#/modules','#/ai','#/memory','#/access'][i % 4])
      p4.wait_for_timeout(15)
    p4.wait_for_timeout(900)
    report['decrypt_rapid50'] = p4.evaluate("() => ({overlays:document.querySelectorAll('.nc-decrypt-overlay').length, scrollOverlays:document.querySelectorAll('.nc-scroll-overlay').length, items:NeuralScene.current.vendor.revealItems.length, pending:(NeuralScene.current.vendor.revealPending||[]).length, ascii:NeuralASCII.coordinator.entries().length})")
    report['errors_decrypt'] = errs4[:10]
    c4.close()
    # Separate normal-speed recording of route + palette + model drawer dialog reveals.
    reset()
    vdir_dec = tmpdir / 'decrypt'; shutil.rmtree(vdir_dec, ignore_errors=True)
    c4v = browser.new_context(viewport={'width': 1440, 'height': 900}, record_video_dir=str(vdir_dec),
                              record_video_size={'width': 1440, 'height': 900})
    p4v = c4v.new_page(); ready(p4v); p4v.wait_for_timeout(2200)
    p4v.locator('.sidebar-link', has_text='Память').first.click(); p4v.wait_for_timeout(1100)
    p4v.keyboard.press('Control+k'); p4v.wait_for_timeout(420)
    p4v.keyboard.type('модул', delay=35); p4v.wait_for_timeout(280)
    p4v.keyboard.press('Escape'); p4v.wait_for_timeout(450)
    p4v.locator('.sidebar-link', has_text='ИИ').first.click(); p4v.wait_for_timeout(700)
    p4v.locator('button', has_text='Открыть →').first.click(); p4v.wait_for_timeout(1100)
    dvbtn = p4v.locator('.model-task-row button', has_text='Настроить').first
    if dvbtn.count():
      dvbtn.click(); p4v.wait_for_timeout(850)
      p4v.keyboard.press('Escape'); p4v.wait_for_timeout(450)
    c4v.close()
    vids = list(vdir_dec.glob('*.webm'))
    if vids:
      try: compress_video(vids[0], VIDEO / 'round2_decrypt_dialogs_1440.webm', 36)
      except Exception as e: report['decrypt_video_error'] = str(e)

    # ══ E. Cognitive map 503/500/retry + stale owner race ═════════════════
    reset()
    c5 = browser.new_context(viewport={'width': 1440, 'height': 900}); p5 = c5.new_page()
    cog_state = {'code': 503}
    def cog_route(route):
      code = cog_state['code']
      if code:
        route.fulfill(status=code, content_type='application/json', body=json.dumps({'detail': 'fixture error'}))
      else:
        route.continue_()
    p5.route('**/api/memory/cognitive-map*', cog_route)
    ready(p5); p5.wait_for_timeout(2300)
    def cog_read():
      return p5.evaluate("""() => ({error:(document.querySelector('[data-cog-load-error]')||{}).innerText||null,
        retry:!!document.querySelector('[data-cog-load-retry]'), skeleton:!!document.querySelector('[data-cog-skeleton]'),
        state:document.querySelector('[data-cog-map]')?.getAttribute('data-cog-state'),
        busy:window.__adminbotVm?._cogGraphBusy, loading:window.__adminbotVm?.cognitionGraphLoading,
        data:!!window.__adminbotVm?.cognitionGraphData})""")
    report['cog_503'] = cog_read()
    try: p5.locator('[data-cog-map]').scroll_into_view_if_needed()
    except Exception: pass
    p5.wait_for_timeout(200)
    shot(p5, 'round2_cog_503_1440.jpg')
    cog_state['code'] = 500
    try: p5.locator('[data-cog-load-retry]').click()
    except Exception: pass
    p5.wait_for_timeout(1600)
    report['cog_500'] = cog_read()
    try: p5.locator('[data-cog-map]').scroll_into_view_if_needed()
    except Exception: pass
    p5.wait_for_timeout(200)
    shot(p5, 'cog_map_error_1440.jpg')
    cog_state['code'] = 0
    try: p5.locator('[data-cog-load-retry]').click()
    except Exception: pass
    p5.wait_for_timeout(1600)
    report['cog_recovered'] = cog_read(); shot(p5, 'cog_map_recovered_1440.jpg')
    c5.close()

    # ══ F. Mobile 390 + 320: touch tooltip, targets, uptime, overflow ════
    for vp, tag in [((390, 844), '390'), ((320, 720), '320')]:
      reset()
      c6 = browser.new_context(viewport={'width': vp[0], 'height': vp[1]}, has_touch=True, is_mobile=True)
      p6 = c6.new_page(); errs6 = []; p6.on('pageerror', lambda e: errs6.append(str(e)))
      ready(p6); p6.wait_for_timeout(1800)
      p6.locator('[data-status-seg="heartbeat"]').scroll_into_view_if_needed(); p6.wait_for_timeout(350)
      shot(p6, f'home_{tag}.jpg')
      tip = {}
      p6.locator('.hb-wrap--ascii').tap(); p6.wait_for_timeout(180)
      tip['firstTapOpen'] = p6.evaluate("() => !!document.querySelector('#hb-tip')")
      shot(p6, f'round2_heartbeat_tooltip_{tag}.jpg')
      p6.touchscreen.tap(8, 8); p6.wait_for_timeout(180)
      tip['outsideTapClose'] = not p6.evaluate("() => !!document.querySelector('#hb-tip')")
      p6.locator('.hb-wrap--ascii').tap(); p6.wait_for_timeout(150)
      tip['reopen'] = p6.evaluate("() => !!document.querySelector('#hb-tip')")
      p6.locator('.hb-wrap--ascii').tap(); p6.wait_for_timeout(150)
      tip['secondTapClose'] = not p6.evaluate("() => !!document.querySelector('#hb-tip')")
      p6.locator('.hb-wrap--ascii').tap(); p6.wait_for_timeout(100)
      p6.keyboard.press('Escape'); p6.wait_for_timeout(120)
      tip['escClose'] = not p6.evaluate("() => !!document.querySelector('#hb-tip')")
      try: p6.locator('[data-status-uptime]').scroll_into_view_if_needed()
      except Exception: pass
      p6.wait_for_timeout(350)
      up = p6.evaluate("""() => { const w=document.querySelector('[data-status-uptime]'); const pre=w&&w.querySelector('pre');
        return w?{preCw:pre.clientWidth,preSw:pre.scrollWidth,preW:pre.getBoundingClientRect().width,cw:w.getBoundingClientRect().width,sw:w.scrollWidth,
          cols:pre?Math.max(...pre.textContent.split('\\n').map(l=>l.length)):null,lines:pre?pre.textContent.split('\\n').slice(0,5):null}:null; }""")
      shot(p6, f'uptime_bar_{tag}.jpg', p6.locator('[data-status-uptime]'))
      targets = p6.evaluate("""() => {
        const els=[...document.querySelectorAll('button,[role="button"],summary,a.btn-ghost,.cui-ps-trigger,.scope-trigger,.mem-filter-btn,.module-filter-btn,a.mem-link,.module-parent-chip')]
          .filter(e=>{const r=e.getBoundingClientRect(); const cs=getComputedStyle(e); return r.width>0&&r.height>0&&cs.visibility!=='hidden'&&cs.display!=='none';});
        const bad=[]; for(const e of els){ const r=e.getBoundingClientRect(); if(r.height<43.5||r.width<43.5)
          bad.push({tag:e.tagName, cls:String(e.className).slice(0,40), text:(e.innerText||e.getAttribute('aria-label')||'').replace(/\\s+/g,' ').slice(0,24), w:Math.round(r.width), h:Math.round(r.height)}); }
        return {total:els.length, badCount:bad.length, bad:bad.slice(0,10), overflow:document.documentElement.scrollWidth>innerWidth+1};
      }""")
      report[f'mobile_{tag}'] = {'touchTip': tip, 'uptime': up, 'targets': targets, 'errors': errs6[:5]}
      if tag == '390':
        # critical compact heart also static
        fault(status_problem=True); refresh(p6); p6.wait_for_timeout(350)
        hearts6 = []
        for _ in range(10):
          hearts6.append(p6.evaluate("() => { const pre=document.querySelector('.hb-ascii'); const l=pre?pre.textContent.split('\\n'):[]; return l.slice(23,26).join('\\n'); }"))
          p6.wait_for_timeout(120)
        report['mobile_390']['criticalCompactHeartDistinct'] = len(set(hearts6))
        fault(status_problem=False)
      c6.close()

    # ══ G. Analytics coverage ASCII spinner + no legacy .spinner ═════════
    reset()
    c7 = browser.new_context(viewport={'width': 1440, 'height': 900}); p7 = c7.new_page()
    c7.add_init_script("""(() => {
      const of = window.fetch;
      const orig = of.bind(window);
      let delayed = false;
      window.fetch = function(input, init) {
        const u = String(input && input.url ? input.url : input);
        if (!delayed && u.indexOf('/api/direct/turn-diagnostics') >= 0) {
          delayed = true;
          return new Promise((resolve, reject) => setTimeout(() => orig(input, init).then(resolve, reject), 2800));
        }
        return orig(input, init);
      };
    })()""")
    ready(p7); p7.wait_for_timeout(600)
    # choose chat in scope so coverage status loads on home
    try:
      p7.locator('.scope-trigger').click(); p7.wait_for_selector('#scope-panel', timeout=3000)
      opt = p7.locator('#scope-panel .scope-option').filter(has_text='Тестовая').first
      if opt.count(): opt.click()
      else: p7.locator('#scope-panel .scope-option').nth(1).click()
    except Exception:
      pass
    p7.wait_for_timeout(900)
    cov = p7.evaluate("""() => {
      const sec=document.querySelector('[data-retrieval-coverage-status]');
      const asc=sec?sec.querySelector('.nc-ascii-spinner'):null;
      const css=[...document.querySelectorAll('.spinner')].filter(e=>{const r=e.getBoundingClientRect(); return r.width>0&&r.height>0;});
      return {section:!!sec, asciiSpinner:!!asc, asciiText:asc?asc.textContent:null,
        loading:window.__adminbotVm.memoryYearCoverageLoading,
        visibleLegacySpinner:css.length, legacySpinnerInfo:css.slice(0,3).map(e=>({cls:e.className,w:Math.round(e.getBoundingClientRect().width),h:Math.round(e.getBoundingClientRect().height)}))};
    }""")
    wave_frames = []
    if p7.locator('[data-retrieval-coverage-status] .nc-ascii-spinner').count():
      try: p7.locator('[data-retrieval-coverage-status]').scroll_into_view_if_needed()
      except Exception: pass
      p7.wait_for_timeout(250)
      for _ in range(8):
        wave_frames.append(p7.evaluate("() => document.querySelector('[data-retrieval-coverage-status] .nc-ascii-spinner')?.textContent || ''"))
        p7.wait_for_timeout(110)
      shot(p7, 'round2_coverage_ascii_spinner.jpg', p7.locator('[data-retrieval-coverage-status]'))
    report['coverage_spinner'] = {'probe': cov, 'distinctWaveFrames': len(set(wave_frames)), 'samples': len(wave_frames)}
    report['legacy_spinner_dom_count'] = p7.evaluate("() => document.querySelectorAll('.spinner').length")
    c7.close()
    browser.close()
finally:
  try: srv.terminate()
  except Exception: pass

(RAW / 'round2_capture.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
print(json.dumps({k: report[k] for k in report if k in ('home','heartbeat_timing','heartbeat_phase_continuity','uptime_1440','gauge_spring','heartbeat_critical','skeleton','scroll_widgets','decrypt_memory','decrypt_palette','decrypt_model_drawer','decrypt_rapid50','cog_503','cog_500','cog_recovered','mobile_390','mobile_320','coverage_spinner')}, ensure_ascii=False, indent=1)[:12000])
