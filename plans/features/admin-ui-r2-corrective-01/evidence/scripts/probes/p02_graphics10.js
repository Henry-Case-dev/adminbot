'use strict';
/* P02: delayed graphics/atlas (10 s) must not block shell/actions; after
 * arrival canvas-ui, html2canvas, atlas and enhanced selects all work. */
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.FIXTURE_BASE || 'http://127.0.0.1:8895';
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const b = await chromium.launch({ executablePath: '/usr/bin/chromium', headless: true,
    args: ['--no-sandbox', '--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--disable-dev-shm-usage'] });
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  p.on('console', m => { if (m.type() === 'error') errs.push(m.text().slice(0, 200)); });
  await p.route(/(canvas-ui\.js|html2canvas\.min\.js|prisma-atlas\.png)/, async route => {
    await sleep(10000); route.continue();
  });
  const t0 = Date.now();
  await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
  await p.waitForSelector('[data-boot-loading]', { state: 'attached', timeout: 3000 });
  await p.waitForFunction(() => document.body.classList.contains('app-ready'), { timeout: 8000 });
  const shellMs = Date.now() - t0;
  const early = await p.evaluate(() => ({
    appReady: document.body.classList.contains('app-ready'),
    splashVisible: getComputedStyle(document.querySelector('[data-boot-loading]')).display !== 'none',
    homeSummary: !!document.querySelector('.nc-home-summary'),
    canvasUI: !!window.CanvasUI, capture: !!window.html2canvas,
    atlasReady: !!window.NeuralScene?.current?.atlasReady,
    enhancedNative: document.querySelectorAll('.nc-native-select-root').length,
    selects: document.querySelectorAll('select').length
  }));
  // Real action while graphics/atlas are still pending: navigate + type search.
  await p.evaluate(() => {
    const el = [...document.querySelectorAll('.sidebar-link')].find(e =>
      e.offsetWidth && (e.textContent || '').includes('Модули'));
    if (el) el.click();
  });
  await p.waitForSelector('.module-search', { timeout: 5000 });
  await p.locator('.module-search').fill('саммар');
  await sleep(150);
  const action = await p.evaluate(() => ({
    hash: location.hash,
    value: document.querySelector('.module-search')?.value,
    shown: document.querySelectorAll('.module-card').length,
    title: document.querySelector('.module-card .module-title')?.innerText,
    canvasUI: !!window.CanvasUI, capture: !!window.html2canvas,
    atlasReady: !!window.NeuralScene?.current?.atlasReady
  }));
  // Wait until all delayed graphics and the atlas have arrived.
  await p.waitForFunction(() =>
    !!window.CanvasUI && !!window.html2canvas &&
    !!window.NeuralScene?.current?.atlasReady, { timeout: 18000 }).catch(() => {});
  await sleep(300);
  const afterModules = await p.evaluate(() => ({
    hash: location.hash, canvasUI: !!window.CanvasUI, capture: !!window.html2canvas,
    atlasReady: !!window.NeuralScene?.current?.atlasReady,
    enhancedNative: document.querySelectorAll('.nc-native-select-root').length,
    nativeSelects: document.querySelectorAll('select').length
  }));
  // Return to Status to verify enhanced selects and atlas rendering after arrival.
  await p.evaluate(() => {
    const el = [...document.querySelectorAll('.sidebar-link')].find(e =>
      e.offsetWidth && (e.textContent || '').includes('Статус'));
    if (el) el.click();
  });
  await p.waitForSelector('.nc-home-summary', { timeout: 5000 });
  await sleep(600);
  const afterHome = await p.evaluate(() => ({
    canvasUI: !!window.CanvasUI, capture: !!window.html2canvas,
    atlasReady: !!window.NeuralScene?.current?.atlasReady,
    enhancedNative: document.querySelectorAll('.nc-native-select-root').length,
    nativeSelects: document.querySelectorAll('select').length,
    scene: window.NeuralScene?.stats ? window.NeuralScene.stats() : null
  }));
  const out = { shellMs, tReady: Date.now() - t0, early, action, afterModules, afterHome, errs };
  fs.writeFileSync(path.resolve(__dirname, '..', '..', 'raw', 'p02_graphics_delay10s.json'),
    JSON.stringify(out, null, 2));
  console.log(JSON.stringify(out, null, 2));
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
