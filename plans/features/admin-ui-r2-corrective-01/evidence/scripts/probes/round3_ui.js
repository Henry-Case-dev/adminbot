'use strict';
/* Round-3 corrective probe: U08 visible typography floor ≥12px across routes
 * and dialogs; U05 health strip reason/headers synchronization; P04 stale
 * warning (not danger-red) state; overflow and coarse-touch regressions.
 * Writes raw/round3_ui.json and shots/round3_ui_*.png. */
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.FIXTURE_BASE || 'http://127.0.0.1:8895';
const EVIDENCE = path.resolve(__dirname, '..', '..');
const SHOTS = path.join(EVIDENCE, 'shots');
const RAW = path.join(EVIDENCE, 'raw');
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function post(p, body) {
  const r = await fetch(BASE + p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  return r.json();
}

const scanTypography = () => {
  const els = [...document.querySelectorAll('body *')];
  let count = 0; let min = 99;
  const low = [];
  for (const e of els) {
    if (e.children.length) continue;
    if (!e.offsetWidth || !e.offsetHeight) continue;
    const txt = (e.innerText || '').trim();
    if (!txt) continue;
    const cs = getComputedStyle(e);
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) continue;
    const r = e.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    if (e.closest('.sr-only')) continue;
    if (cs.position === 'absolute' && (parseFloat(cs.left) < -5000 || parseFloat(cs.top) < -5000)) continue;
    const fs = parseFloat(cs.fontSize);
    if (!isFinite(fs)) continue;
    count++;
    if (fs < min) min = fs;
    if (fs < 11.99) {
      low.push({
        fs: +fs.toFixed(2), tag: e.tagName, cls: String(e.className || '').slice(0, 70),
        txt: txt.slice(0, 50), parent: String(e.parentElement && e.parentElement.className || '').slice(0, 60)
      });
    }
  }
  return { count, min: +min.toFixed(2), lowCount: low.length, low: low.slice(0, 40) };
};

const overflowCheck = () => {
  const de = document.documentElement, main = document.querySelector('.nc-main');
  const bad = [...document.querySelectorAll('.nc-main *')].filter(e => {
    if (!e.offsetWidth || !e.offsetHeight) return false;
    const r = e.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) return false;
    if (e.closest('.viz-heat,[style*="overflow-x:auto"],pre,.matrix-table,.shop-table-wrap,.workspace-tabs--scroll')) return false;
    if (getComputedStyle(e).position === 'fixed') return false;
    let scrollX = false;
    for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if ((cs.overflowX === 'auto' || cs.overflowX === 'scroll') && a.scrollWidth > a.clientWidth + 1) { scrollX = true; break; }
    }
    if (scrollX) return false;
    return r.right > innerWidth + 1.5 || r.left < -1.5;
  }).slice(0, 6).map(e => ({
    tag: e.tagName, cls: String(e.className).slice(0, 55),
    left: Math.round(e.getBoundingClientRect().left), right: Math.round(e.getBoundingClientRect().right),
    w: Math.round(e.getBoundingClientRect().width)
  }));
  return {
    vw: innerWidth,
    doc: de.scrollWidth - innerWidth,
    body: document.body.scrollWidth - innerWidth,
    main: main ? main.scrollWidth - main.clientWidth : null,
    bad
  };
};

async function waitGraphics(page) {
  await page.waitForFunction(() => window.NeuralVendor && typeof window.NeuralVendor.hasCapture === 'function' && window.NeuralVendor.hasCapture(), null, { timeout: 20000 }).catch(() => {});
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.mkdirSync(RAW, { recursive: true });
  await post('/__test/reset', {});
  const browser = await chromium.launch({
    executablePath: '/usr/bin/chromium', headless: true,
    args: ['--no-sandbox', '--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
  });
  const out = {
    base: BASE, task: 'Round-3 U08 typography floor / U05 health / P04 stale verification',
    typography: { routes: {}, dialogs: {}, below12Total: 0, minFontPx: null },
    overflow: {}, health: {}, stale: {}, touch: {}, errors: [], consoleErrors: []
  };
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.on('pageerror', e => out.errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') out.consoleErrors.push(m.text()); });
  await page.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.app-shell');
  await page.waitForFunction(() => !!window.NeuralScene);
  await waitGraphics(page);
  await sleep(900);

  const routes = ['#/', '#/modules', '#/modules/summary', '#/memory', '#/ai', '#/ai/llm', '#/ai/prompts',
    '#/ai/speech', '#/analytics', '#/oversight', '#/access', '#/shop', '#/permsoc'];

  // U08 typography floor + responsive overflow across routes and widths.
  const minFont = { value: 99 };
  const below12 = [];
  for (const w of [1440, 390, 320]) {
    const h = w <= 430 ? 844 : 900;
    await page.setViewportSize({ width: w, height: h });
    out.typography.routes[w] = {};
    out.overflow[w] = {};
    for (const r of routes) {
      await page.evaluate(r => { location.hash = r; }, r);
      await sleep(600);
      const typo = await page.evaluate(scanTypography);
      const ovf = await page.evaluate(overflowCheck);
      out.typography.routes[w][r] = { count: typo.count, min: typo.min, lowCount: typo.lowCount };
      if (typo.min < minFont.value) minFont.value = typo.min;
      if (typo.lowCount) {
        out.typography.below12Total += typo.lowCount;
        for (const x of typo.low) if (below12.length < 80) below12.push(Object.assign({ where: w + ' ' + r }, x));
      }
      out.overflow[w][r] = ovf;
    }
    // Command palette (teleported to body): open hint + typed results.
    await page.evaluate(() => { location.hash = '#/'; });
    await sleep(600);
    await page.keyboard.press('Control+k');
    await page.waitForSelector('.palette-panel');
    await sleep(400);
    const palOpen = await page.evaluate(scanTypography);
    await page.locator('.palette-input').fill('мод');
    await sleep(400);
    const palTyped = await page.evaluate(scanTypography);
    await page.keyboard.press('Escape');
    await sleep(250);
    out.typography.palette = out.typography.palette || {};
    out.typography.palette[w] = {
      open: { count: palOpen.count, min: palOpen.min, lowCount: palOpen.lowCount },
      typed: { count: palTyped.count, min: palTyped.min, lowCount: palTyped.lowCount }
    };
    for (const [label, typo] of [['paletteOpen', palOpen], ['paletteTyped', palTyped]]) {
      if (typo.min < minFont.value) minFont.value = typo.min;
      if (typo.lowCount) {
        out.typography.below12Total += typo.lowCount;
        for (const x of typo.low) if (below12.length < 80) below12.push(Object.assign({ where: w + ' ' + label }, x));
      }
    }
  }

  // Dialog typography via real open flows at 1440.
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.evaluate(() => { location.hash = '#/memory'; }); await sleep(650);
  await page.locator('.mem-item').first().click(); await sleep(300);
  const memTypo = await page.evaluate(scanTypography);
  out.typography.dialogs.memoryRecord = { count: memTypo.count, min: memTypo.min, lowCount: memTypo.lowCount, low: memTypo.low };
  if (memTypo.min < minFont.value) minFont.value = memTypo.min;
  out.typography.below12Total += memTypo.lowCount;
  for (const x of memTypo.low) if (below12.length < 80) below12.push(Object.assign({ where: '1440 memoryRecordDialog' }, x));
  await page.keyboard.press('Escape'); await sleep(300);

  await page.evaluate(() => { location.hash = '#/'; }); await sleep(700);
  await page.evaluate(() => { const el = document.querySelector('.sfeed-item'); if (el) el.click(); }); await sleep(300);
  const statusTypo = await page.evaluate(scanTypography);
  out.typography.dialogs.statusRecord = { count: statusTypo.count, min: statusTypo.min, lowCount: statusTypo.lowCount, low: statusTypo.low };
  if (statusTypo.min < minFont.value) minFont.value = statusTypo.min;
  out.typography.below12Total += statusTypo.lowCount;
  for (const x of statusTypo.low) if (below12.length < 80) below12.push(Object.assign({ where: '1440 statusRecordDialog' }, x));
  await page.keyboard.press('Escape'); await sleep(300);

  await page.evaluate(() => { location.hash = '#/ai/llm'; }); await sleep(700);
  await page.locator('[data-model-task-edit="factcheck.analysis"]').click().catch(() => {}); await sleep(300);
  const modelTypo = await page.evaluate(scanTypography);
  out.typography.dialogs.modelDrawer = { count: modelTypo.count, min: modelTypo.min, lowCount: modelTypo.lowCount, low: modelTypo.low };
  if (modelTypo.min < minFont.value) minFont.value = modelTypo.min;
  out.typography.below12Total += modelTypo.lowCount;
  for (const x of modelTypo.low) if (below12.length < 80) below12.push(Object.assign({ where: '1440 modelDrawer' }, x));
  await page.keyboard.press('Escape'); await sleep(300);
  if (await page.locator('[data-model-task-editor]').count()) {
    await page.locator('[data-model-task-cancel]').click().catch(() => {}); await sleep(250);
  }

  await page.evaluate(() => { location.hash = '#/shop'; }); await sleep(700);
  await page.locator('[data-shop-admin-open]').click().catch(() => {}); await sleep(300);
  await page.locator('[data-shop-admin-product="image_generation"] [data-shop-admin-open-editor]').click().catch(() => {}); await sleep(500);
  const shopTypo = await page.evaluate(scanTypography);
  out.typography.dialogs.shopEditor = { count: shopTypo.count, min: shopTypo.min, lowCount: shopTypo.lowCount, low: shopTypo.low };
  if (shopTypo.min < minFont.value) minFont.value = shopTypo.min;
  out.typography.below12Total += shopTypo.lowCount;
  for (const x of shopTypo.low) if (below12.length < 80) below12.push(Object.assign({ where: '1440 shopEditor' }, x));
  out.typography.minFontPx = minFont.value;
  out.typography.below12 = below12;

  // U05 health strip: synchronized headers/data, full heartbeat reason, no clip.
  await page.evaluate(() => { location.hash = '#/'; }); await sleep(800);
  await page.evaluate(() => { const h = document.querySelector('[data-status-health]'); if (h) h.scrollIntoView({ block: 'center' }); });
  await sleep(350);
  out.health = await page.evaluate(() => {
    const segs = [...document.querySelectorAll('[data-status-seg]')].map(s => {
      const head = s.querySelector('.status-health__head');
      const line = s.querySelector('.health-status-line');
      const reason = s.querySelector('.health-status-line__reason');
      const firstBody = s.querySelector('.hb-wrap, .space-y-2, .text-xs.space-y-1\\.5, .status-health__bot-actions');
      const hr = head && head.getBoundingClientRect();
      const br = firstBody && firstBody.getBoundingClientRect();
      return {
        seg: s.getAttribute('data-status-seg'),
        headH: hr ? Math.round(hr.height) : null,
        headTop: hr ? Math.round(hr.top) : null,
        bodyTop: br ? Math.round(br.top) : null,
        lineText: line ? line.innerText.replace(/\s+/g, ' ').trim() : null,
        reasonText: reason ? reason.innerText.trim() : null,
        reasonFull: reason ? {
          sw: reason.scrollWidth, cw: reason.clientWidth,
          sh: reason.scrollHeight, ch: reason.clientHeight,
          rectW: Math.round(reason.getBoundingClientRect().width),
          rectH: Math.round(reason.getBoundingClientRect().height)
        } : null,
        lineOverflow: line ? { sw: line.scrollWidth, cw: line.clientWidth, sh: line.scrollHeight, ch: line.clientHeight } : null,
        headOverflow: head ? { sw: head.scrollWidth, cw: head.clientWidth } : null
      };
    });
    return { segs };
  });
  await page.screenshot({ path: path.join(SHOTS, 'round3_ui_health_strip.png') });

  // P04 stale telemetry: warning semantics, warning-toned problem box; then recovery.
  await post('/__test/fault', { status_stale: true });
  await page.evaluate(() => window.__adminbotVm.refreshNeuralStatus());
  await sleep(900);
  out.stale = await page.evaluate(() => {
    const p = document.querySelector('.nc-problem');
    const frame = document.querySelector('.nc-page-frame');
    const statusLine = document.querySelector('.nc-status-line');
    const label = document.querySelector('[data-health-inline="bot"] .health-status-line__label');
    const cs = p ? getComputedStyle(p) : null;
    return {
      state: window.__adminbotVm.neuralStatusState,
      statusLabel: window.__adminbotVm.neuralStatusLabel,
      problemPresent: !!p,
      problemState: p ? p.getAttribute('data-state') : null,
      problemText: p ? p.innerText.replace(/\s+/g, ' ').trim().slice(0, 180) : '',
      borderColor: cs ? cs.borderTopColor : null,
      backgroundColor: cs ? cs.backgroundColor : null,
      color: cs ? cs.color : null,
      frameState: frame ? frame.getAttribute('data-state') : null,
      lineState: statusLine ? statusLine.getAttribute('data-state') : null,
      labelColor: label ? getComputedStyle(label).color : null
    };
  });
  await page.evaluate(() => { const p = document.querySelector('.nc-problem'); if (p) p.scrollIntoView({ block: 'center' }); });
  await sleep(200);
  await page.screenshot({ path: path.join(SHOTS, 'round3_ui_stale_warning.png') });
  await post('/__test/fault', { status_stale: false });
  await page.evaluate(() => window.__adminbotVm.refreshNeuralStatus());
  await sleep(900);
  out.stale.recovered = await page.evaluate(() => ({
    state: window.__adminbotVm.neuralStatusState,
    problemPresent: !!document.querySelector('.nc-problem'),
    frameState: document.querySelector('.nc-page-frame')?.getAttribute('data-state'),
    label: window.__adminbotVm.neuralStatusLabel
  }));

  // Coarse pointer touch baseline on 390 after typography bumps.
  await context.close();
  const tc = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 });
  const tp = await tc.newPage();
  tp.on('pageerror', e => out.errors.push(String(e)));
  await tp.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
  await tp.waitForSelector('.app-shell');
  await sleep(1000);
  for (const route of ['#/', '#/modules', '#/memory']) {
    await tp.evaluate(r => { location.hash = r; }, route);
    await sleep(650);
    out.touch[route] = await tp.evaluate(() => {
      const els = [...document.querySelectorAll('button,a,input,textarea,select,summary,[role=button],[role=switch]')]
        .filter(e => {
          if (!e.offsetWidth || !e.offsetHeight) return false;
          const cs = getComputedStyle(e);
          if (cs.visibility === 'hidden' || cs.display === 'none') return false;
          if (e.matches('select.nc-native-select-hidden')) return false;
          if (e.type === 'checkbox' || e.type === 'radio') return false;
          return true;
        });
      const small = [];
      for (const e of els) {
        const r = e.getBoundingClientRect();
        if (r.width < 8 || r.height < 8) continue;
        const raw = (e.innerText || e.getAttribute('aria-label') || e.getAttribute('title') || '').trim().replace(/\s+/g, ' ').slice(0, 30);
        const h = Math.round(r.height), w = Math.round(r.width);
        if (h < 44 || (w < 44 && (e.tagName === 'BUTTON' || e.tagName === 'A'))) {
          if (small.length < 20) small.push({ tag: e.tagName, cls: String(e.className).slice(0, 45), txt: raw, w, h });
        }
      }
      const heights = els.map(e => Math.round(e.getBoundingClientRect().height)).filter(h => h >= 8);
      return {
        count: els.length, minH: heights.length ? Math.min(...heights) : null, small,
        doc: document.documentElement.scrollWidth - innerWidth,
        main: document.querySelector('.nc-main') ? document.querySelector('.nc-main').scrollWidth - document.querySelector('.nc-main').clientWidth : null
      };
    });
  }
  await tc.close();

  out.errors = out.errors.slice(0, 10);
  out.consoleErrors = out.consoleErrors.slice(0, 10);
  fs.writeFileSync(path.join(RAW, 'round3_ui.json'), JSON.stringify(out, null, 2));
  console.log(JSON.stringify({
    typography: { minFontPx: out.typography.minFontPx, below12Total: out.typography.below12Total, below12: out.typography.below12.slice(0, 10) },
    overflowProblems: Object.fromEntries(Object.entries(out.overflow).map(([w, rs]) => [w, Object.fromEntries(Object.entries(rs).filter(([, v]) => v.doc || v.body || v.main || v.bad.length))])),
    health: out.health, stale: out.stale, touch: out.touch, errors: out.errors, consoleErrors: out.consoleErrors
  }, null, 1));
  await browser.close();
})().catch(e => {
  console.error('FATAL', e && e.stack || e);
  process.exit(1);
});
