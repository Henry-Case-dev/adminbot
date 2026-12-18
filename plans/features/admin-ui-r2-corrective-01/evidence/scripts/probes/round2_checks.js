'use strict';
/* Round-1 verification corrective probe: boot/ready timing, hidden/off RAF
 * loops, status health alignment, compact selects, narrow sparkline, U06
 * no-toggle state, touch/typography. Writes raw/round2_checks.json. */
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.FIXTURE_BASE || 'http://127.0.0.1:8895';
const OUT = path.resolve(__dirname, '..', '..', 'raw', 'round2_checks.json');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const TG_STUB = `(function(){
  window.__tgReadyCalls = window.__tgReadyCalls || [];
  function noop(){}
  window.Telegram = { WebApp: {
    ready: function(){
      var s = document.querySelector('[data-boot-loading]');
      window.__tgReadyCalls.push({t: Math.round(performance.now()),
        appReady: !!(document.body && document.body.classList.contains('app-ready')),
        splashDisplay: s ? getComputedStyle(s).display : null});
    },
    expand: noop, setHeaderColor: noop, setBackgroundColor: noop, setBottomBarColor: noop,
    onEvent: noop, offEvent: noop,
    BackButton: {hide:noop, show:noop, onClick:noop, offClick:noop},
    themeParams: {}, safeAreaInset:{top:0,bottom:0,left:0,right:0},
    contentSafeAreaInset:{top:0,bottom:0,left:0,right:0},
    viewportStableHeight: 844, viewportHeight: 844
  }};
})();`;

async function post(p, body) {
  const r = await fetch(BASE + p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  return r.json();
}

(async () => {
  await post('/__test/reset', {});
  const browser = await chromium.launch({
    executablePath: '/usr/bin/chromium', headless: true,
    args: ['--no-sandbox', '--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
  });
  const out = { base: BASE, ready: {}, mainReady: {}, raf: {}, initialOff: {}, layout: {}, narrow: {}, modules: {}, touch: {}, typography: {}, errors: [] };

  // P02/P01: Telegram ready only after visible safe screen (shop + main).
  async function readyRun(url, delay) {
    const c = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    const p = await c.newPage();
    await p.route('**/static/vendor/telegram-web-app.js', r => r.fulfill({ status: 200, contentType: 'application/javascript', body: TG_STUB }));
    await p.route('**/api/me', async r => { await sleep(delay); await r.continue(); });
    const errs = []; p.on('pageerror', e => errs.push(String(e)));
    await p.goto(BASE + url, { waitUntil: 'domcontentloaded' });
    await sleep(350);
    const early = await p.evaluate(() => ({
      calls: window.__tgReadyCalls.slice(), appReady: document.body.classList.contains('app-ready'),
      splash: (() => { const e = document.querySelector('[data-boot-loading]'); return e ? getComputedStyle(e).display : null; })(),
      ariaBusy: document.getElementById('app') && document.getElementById('app').getAttribute('aria-busy'),
      vueReady: document.getElementById('app') && document.getElementById('app').getAttribute('data-vue-ready'),
      inert: !!(document.getElementById('app') && document.getElementById('app').hasAttribute('inert'))
    }));
    await sleep(delay + 1500);
    const late = await p.evaluate(() => ({
      calls: window.__tgReadyCalls.slice(), appReady: document.body.classList.contains('app-ready'),
      splash: (() => { const e = document.querySelector('[data-boot-loading]'); return e ? getComputedStyle(e).display : null; })(),
      ariaBusy: document.getElementById('app') && document.getElementById('app').getAttribute('aria-busy'),
      vueReady: document.getElementById('app') && document.getElementById('app').getAttribute('data-vue-ready'),
      inert: !!(document.getElementById('app') && document.getElementById('app').hasAttribute('inert'))
    }));
    await c.close(); return { early, late, errs };
  }
  out.ready = await readyRun('/web/shop.html', 1200);
  out.mainReady = await readyRun('/web/#/', 800);

  // Desktop layout: status health alignment, compact selects, no duplicate line.
  {
    const c = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const p = await c.newPage();
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(1600);
    out.layout = await p.evaluate(() => {
      const segs = [...document.querySelectorAll('[data-status-seg]')].map(e => {
        const h = e.querySelector('.status-health__head');
        const d = e.querySelector('.text-xs,.hb-wrap,.space-y-2');
        const hr = h && h.getBoundingClientRect(); const dr = d && d.getBoundingClientRect();
        return { seg: e.getAttribute('data-status-seg'), headH: hr ? Math.round(hr.height) : null,
          dataTop: dr ? Math.round(dr.top) : null,
          headText: h ? h.innerText.replace(/\s+/g, ' ').slice(0, 90) : '' };
      });
      const selects = [...document.querySelectorAll('.nc-main select')].map(s => {
        const root = s.nextElementSibling;
        const trig = root && root.querySelector('.cui-ps-trigger');
        return { aria: s.getAttribute('aria-label'), rootW: root ? Math.round(root.getBoundingClientRect().width) : null,
          trigH: trig ? Math.round(trig.getBoundingClientRect().height) : null };
      });
      const observed = document.querySelector('.status-health__observed');
      return { segs, selects, observedText: observed ? observed.innerText.replace(/\s+/g, ' ').slice(0, 120) : '',
        vhsBtnCss: [...document.styleSheets].every(ss => { try { return ![...ss.cssRules].some(r => String(r.selectorText || '').includes('.nc-vhs-btn')); } catch (e) { return true; } }) };
    });
    await c.close();
  }

  // Narrow widths: sparkline no horizontal scroll, compact frame padding, no observed overflow.
  {
    const c = await browser.newContext({ viewport: { width: 320, height: 844 } });
    const p = await c.newPage();
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(1400);
    for (const w of [320, 390]) {
      await p.setViewportSize({ width: w, height: 844 }); await sleep(500);
      out.narrow[w] = await p.evaluate(() => {
        const pre = [...document.querySelectorAll('.nc-home-summary pre')].find(e => e.innerText.includes('мин'));
        const obs = document.querySelector('.status-health__observed');
        const main = document.querySelector('.nc-main');
        const r = pre && pre.getBoundingClientRect();
        return {
          spark: pre ? { w: Math.round(r.width), sw: pre.scrollWidth, cw: pre.clientWidth,
            font: getComputedStyle(pre).fontSize, lines: pre.innerText.split('\n'),
            lineLengths: pre.innerText.split('\n').map(l => l.length),
            label: document.querySelector('.nc-spark-wrap .nc-mono-small')?.innerText || '' } : null,
          framePadding: getComputedStyle(document.querySelector('.nc-page-frame')).padding,
          docOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          mainOverflow: main ? main.scrollWidth - main.clientWidth : null,
          observed: obs ? { w: Math.round(obs.getBoundingClientRect().width), sw: obs.scrollWidth,
            right: Math.round(obs.getBoundingClientRect().right), vw: innerWidth } : null
        };
      });
    }
    await c.close();
  }

  // U06 no-toggle card state/reason + desktop/coarse typography.
  {
    const c = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    const p = await c.newPage();
    await p.goto(BASE + '/web/#/modules', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.module-card'); await sleep(800);
    out.modules = await p.evaluate(() => {
      const card = document.querySelector('.module-card[data-mod="mod_reminders"]') ||
        [...document.querySelectorAll('.module-card')].find(c => /Напоминания/.test(c.innerText || ''));
      return card ? { id: card.getAttribute('data-mod'), text: card.innerText.replace(/\s+/g, ' ').slice(0, 220),
        state: card.querySelector('[data-module-state]')?.innerText || null,
        toggle: !!card.querySelector('[data-module-global-toggle]') } : null;
    });
    out.touch = await p.evaluate(() => {
      const items = [...document.querySelectorAll('.module-filter-btn,.module-card .btn-ghost,.nc-btn,.btn-ghost,.nc-native-select-root .cui-ps-trigger,.nc-main a.mem-link,.nc-main a.underline,.nc-main a.text-violet-300')]
        .filter(e => e.offsetWidth).map(e => Math.round(e.getBoundingClientRect().height));
      return { coarse: matchMedia('(pointer: coarse)').matches, min: items.length ? Math.min(...items) : null,
        count: items.length, below44: items.filter(h => h < 44).length };
    });
    out.typography = await p.evaluate(() => {
      const sizes = {};
      [...document.querySelectorAll('.nc-page-frame *')].forEach(e => {
        if (!e.children.length && (e.textContent || '').trim()) {
          const f = parseFloat(getComputedStyle(e).fontSize) || 0;
          sizes[String(f)] = (sizes[String(f)] || 0) + 1;
        }
      });
      return { minVisibleFontPx: Math.min(...Object.keys(sizes).map(Number)), sizes };
    });
    await c.close();
  }

  // RAF loops hidden/off/reduced and resume.
  {
    const c = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const p = await c.newPage();
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(1500);
    const state = () => p.evaluate(() => {
      const sf = window.__StatusFeed; const vps = sf ? sf.viewports.slice() : [];
      const vm = window.__adminbotVm || {};
      const sc = window.NeuralScene && window.NeuralScene.current;
      const vp = document.querySelector('.sfeed-viewport');
      return { sh: vp ? vp.scrollTop : null, vpRaf: vps.filter(v => v.raf != null).length,
        hbRaf: vm.hbCanvasRaf != null, cogRaf: !!(vm._cogScene && vm._cogScene.raf != null),
        cogPaused: !!(vm._cogScene && vm._cogScene.paused),
        sceneRunning: !!(sc && sc.running),
        quality: document.querySelector('.app-shell') && document.querySelector('.app-shell').getAttribute('data-quality') };
    });
    const before = await state(); await sleep(400); const before2 = await state();
    await p.evaluate(() => { try { Object.defineProperty(document, 'hidden', { value: true, configurable: true }); } catch (e) {} document.dispatchEvent(new Event('visibilitychange')); });
    await sleep(250); const hidden1 = await state(); await sleep(800); const hidden2 = await state();
    await p.evaluate(() => { try { Object.defineProperty(document, 'hidden', { value: false, configurable: true }); } catch (e) {} document.dispatchEvent(new Event('visibilitychange')); });
    await sleep(500); const visible = await state();
    await p.evaluate(() => window.__adminbotVm.setNeuralQuality('off')); await sleep(350); const off1 = await state(); await sleep(800); const off2 = await state();
    await p.evaluate(() => window.__adminbotVm.setNeuralQuality('full')); await sleep(500); const back = await state();
    out.raf = { before, before2, hidden1, hidden2, visible, off1, off2, back };
    await c.close();
  }
  {
    const c = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    await c.addInitScript(() => { try { localStorage.setItem('neural.quality', 'off'); } catch (e) {} });
    const p = await c.newPage();
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(1400);
    const state = () => p.evaluate(() => {
      const sf = window.__StatusFeed; const vps = sf ? sf.viewports.slice() : [];
      const vm = window.__adminbotVm || {}; const sc = window.NeuralScene && window.NeuralScene.current;
      const vp = document.querySelector('.sfeed-viewport');
      return { sh: vp ? vp.scrollTop : null, vpRaf: vps.filter(v => v.raf != null).length,
        hbRaf: vm.hbCanvasRaf != null, cogRaf: !!(vm._cogScene && vm._cogScene.raf != null),
        sceneRunning: !!(sc && sc.running), quality: document.querySelector('.app-shell')?.getAttribute('data-quality') };
    });
    const s1 = await state(); await sleep(900); const s2 = await state();
    out.initialOff = { s1, s2 };
    await c.close();
  }

  // Reduced motion: initial static + mid-session pause/resume.
  {
    const stateFn = p => p.evaluate(() => {
      const sf = window.__StatusFeed; const vps = sf ? sf.viewports.slice() : [];
      const vm = window.__adminbotVm || {}; const sc = window.NeuralScene && window.NeuralScene.current;
      return { vpRaf: vps.filter(v => v.raf != null).length,
        hbRaf: vm.hbCanvasRaf != null, cogRaf: !!(vm._cogScene && vm._cogScene.raf != null),
        sceneRunning: !!(sc && sc.running), reduced: !!(sc && sc.reduced),
        reducedVm: !!vm.reducedMotion, quality: document.querySelector('.app-shell')?.getAttribute('data-quality') };
    });
    const c = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    const p = await c.newPage();
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(1300);
    const initial = await stateFn(p);
    await c.close();
    const c2 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const p2 = await c2.newPage();
    await p2.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p2.waitForSelector('.app-shell'); await sleep(1300);
    const normal = await stateFn(p2);
    await p2.emulateMedia({ reducedMotion: 'reduce' }); await sleep(500);
    const paused = await stateFn(p2);
    await p2.emulateMedia({ reducedMotion: 'no-preference' }); await sleep(600);
    const resumed = await stateFn(p2);
    out.reduced = { initial, normal, paused, resumed };
    await c2.close();
  }

  fs.writeFileSync(OUT, JSON.stringify(out, null, 2));
  console.log(JSON.stringify(out, null, 1));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
