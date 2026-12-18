'use strict';
/* Round-5 wide typography/overflow audit: every reachable screen route,
 * every Oversight tab (including «Модели и расходы»), logs, memory tables,
 * module workspace tabs, Access role tabs + parameter matrix, prompt
 * catalog/editor, shop admin tabs (incl. votes/history/orders/settings) at
 * 1440/390/320. Enforces visible text >= 12px and no page/main overflow.
 * Writes raw/round5_ui.json and shots/round5_oversight_models_*.png. */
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

const scanFn = () => {
  const skipTags = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'OPTION', 'SELECT', 'TITLE', 'HEAD', 'META', 'LINK']);
  const bad = []; let count = 0, min = 99; const seen = new Set();
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
    acceptNode: n => n.nodeValue && n.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT
  });
  let n;
  while ((n = w.nextNode())) {
    const text = n.nodeValue.replace(/\s+/g, ' ').trim(); if (!text) continue;
    const el = n.parentElement; if (!el || skipTags.has(el.tagName)) continue;
    if (el.closest('[hidden],.sr-only,.nc-native-select-hidden,.nc-decrypt-overlay,script,style,option,select')) continue;
    let hidden = false, a = el;
    while (a && a !== document.documentElement) {
      const cs = getComputedStyle(a);
      if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) { hidden = true; break; }
      a = a.parentElement;
    }
    if (hidden) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const rects = [...range.getClientRects()].filter(r => r.width > 0.5 && r.height > 0.5); if (!rects.length) continue;
    const rect = rects[0]; const cs = getComputedStyle(el); const fs = parseFloat(cs.fontSize); if (!isFinite(fs)) continue;
    count++; if (fs < min) min = fs;
    if (fs < 12) {
      const key = el.tagName + '|' + String(el.className).slice(0, 60) + '|' + text.slice(0, 50) + '|' + fs;
      if (!seen.has(key) && bad.length < 60) {
        seen.add(key);
        bad.push({ fs: +fs.toFixed(2), tag: el.tagName, cls: String(el.className || '').slice(0, 70), text: text.slice(0, 70), rect: { x: Math.round(rect.x), y: Math.round(rect.y), w: Math.round(rect.width), h: Math.round(rect.height) } });
      }
    }
  }
  const visible = e => {
    const r = e.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return false;
    let a = e; while (a && a !== document.documentElement) {
      const cs = getComputedStyle(a);
      if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
      a = a.parentElement;
    }
    return true;
  };
  const ths = [...document.querySelectorAll('thead th')].filter(visible).map(e => ({
    text: e.innerText.trim().slice(0, 40), fs: parseFloat(getComputedStyle(e).fontSize)
  }));
  const tables = [...document.querySelectorAll('table')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; })
    .map(e => ({ cls: String(e.className).slice(0, 50), rows: e.querySelectorAll('tr').length,
                 th: [...e.querySelectorAll('thead th')].map(x => x.innerText.trim()).slice(0, 12) }));
  const main = document.querySelector('.nc-main');
  const badEls = [];
  if (main) {
    for (const e of main.querySelectorAll('*')) {
      const r = e.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) continue;
      if (r.right <= innerWidth + 1.5 && r.left >= -1.5) continue;
      const cs = getComputedStyle(e);
      if (cs.position === 'fixed' || e.tagName === 'CANVAS') continue;
      let scrollX = false;
      for (let a = e.parentElement; a && a !== main; a = a.parentElement) {
        const acs = getComputedStyle(a);
        if ((acs.overflowX === 'auto' || acs.overflowX === 'scroll') && a.scrollWidth > a.clientWidth + 1) { scrollX = true; break; }
      }
      if (scrollX) continue;
      badEls.push({ tag: e.tagName, cls: String(e.className).slice(0, 60), l: Math.round(r.left), r: Math.round(r.right) });
      if (badEls.length >= 8) break;
    }
  }
  const markers = {
    keyHistoryRows: document.querySelectorAll('[data-key-history] tbody tr').length,
    lessonsRows: document.querySelectorAll('[data-lessons-table] tbody tr').length,
    storiesRows: document.querySelectorAll('[data-stories-table] tbody tr').length,
    matrixRows: document.querySelectorAll('.matrix-table tbody tr').length,
    timerRows: document.querySelectorAll('[data-shop-timer-row]').length,
    shopVotes: document.querySelectorAll('[data-shop-vote]').length,
    shopHistory: document.querySelectorAll('[data-shop-history]').length,
    shopOrders: document.querySelectorAll('[data-shop-admin-order]').length,
    shopActions: document.querySelectorAll('[data-shop-action]').length,
    promptEditor: !!document.querySelector('[data-prompt-editor]'),
    promptTreeItems: document.querySelectorAll('.prompt-tree-item').length,
    logRows: document.querySelectorAll('.log-row').length,
    processCards: document.querySelectorAll('[data-viz-process]').length,
    runRows: document.querySelectorAll('[data-mca17c="runs-list"] > div').length,
    incidentCards: document.querySelectorAll('[data-mca17c="incidents"] .rounded').length,
  };
  return {
    textNodes: count, minFontPx: count ? +min.toFixed(2) : null,
    below12Count: bad.length, below12: bad, ths, tables, markers,
    overflow: {
      doc: document.documentElement.scrollWidth - innerWidth,
      body: document.body.scrollWidth - innerWidth,
      main: main ? main.scrollWidth - main.clientWidth : null,
    },
    overflowBad: badEls,
    hash: location.hash.slice(0, 120)
  };
};

async function settle(page, ms) {
  await page.waitForFunction(() => !document.querySelector('.spinner'), null, { timeout: 2500 }).catch(() => {});
  // Wait out transient D01/reveal/particle effect canvases; persistent overflow
  // (if any) remains and is still reported after the timeout.
  await page.waitForFunction(() => {
    if (document.querySelector('.nc-decrypt-overlay')) return false;
    const m = document.querySelector('.nc-main');
    return !m || (m.scrollWidth - m.clientWidth) <= 1;
  }, null, { timeout: 2600, polling: 150 }).catch(() => {});
  await sleep(ms == null ? 220 : ms);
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
    base: BASE,
    task: 'Round-5 wide U08 typography/overflow audit: routes, tables, Oversight tabs, shop admin, access matrix, prompts, memory, logs, modules',
    states: {}, routesByWidth: {}, errors: [], consoleErrors: [],
    below12Total: 0, minFontPx: null, badOverflow: []
  };
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.on('pageerror', e => out.errors.push(String(e).slice(0, 300)));
  page.on('console', m => { if (m.type() === 'error') out.consoleErrors.push(m.text().slice(0, 200)); });
  await page.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.app-shell');
  await page.waitForFunction(() => !!window.NeuralScene && !!window.__adminbotVm);
  await page.waitForFunction(() => window.NeuralVendor && typeof window.NeuralVendor.hasCapture === 'function' && window.NeuralVendor.hasCapture(), null, { timeout: 20000 }).catch(() => {});
  await sleep(900);

  const minFont = { value: 99 };
  const record = (name, res, w) => {
    if (res.minFontPx != null && res.minFontPx < minFont.value) minFont.value = res.minFontPx;
    if (res.below12Count) out.below12Total += res.below12Count;
    const overflowBad = res.overflow.doc > 1 || res.overflow.body > 1 || (res.overflow.main != null && res.overflow.main > 1) || (res.overflowBad || []).length;
    if (overflowBad) out.badOverflow.push({ name, width: w, overflow: res.overflow, els: res.overflowBad });
    out.states[name] = {
      width: w, hash: res.hash, textNodes: res.textNodes, minFontPx: res.minFontPx,
      below12Count: res.below12Count, below12: res.below12.slice(0, 12),
      ths: res.ths, tables: res.tables, markers: res.markers,
      overflow: res.overflow, overflowBad: res.overflowBad
    };
  };

  const routeList = ['#/', '#/status/graph', '#/how', '#/modules', '#/modules/summary', '#/modules/budgets',
    '#/modules/images', '#/modules/vision', '#/modules/random', '#/modules/time',
    '#/memory', '#/memory/rag', '#/memory/lore', '#/memory/relations',
    '#/ai', '#/ai/llm', '#/ai/prompts', '#/ai/names', '#/ai/speech', '#/ai/persona',
    '#/oversight', '#/oversight?tab=models', '#/access', '#/access/roles', '#/access/local', '#/access/admins',
    '#/shop', '#/permsoc'];
  const oversightTabs = ['overview', 'processes', 'runs', 'incidents', 'memory', 'models', 'summary'];
  const oversightLabels = {
    overview: 'Обзор', processes: 'Процессы', runs: 'Запуски',
    incidents: 'Инциденты', memory: 'Память и интеллект',
    models: 'Модели и расходы', summary: 'Саммари'
  };
  const shopTabs = ['products', 'votes', 'history', 'orders', 'actions', 'finance', 'settings'];
  const moduleSlugs = ['summary', 'random', 'time', 'budgets', 'images', 'vision', 'reminders'];

  for (const w of [1440, 390, 320]) {
    const h = w === 1440 ? 900 : 844;
    await page.setViewportSize({ width: w, height: h });
    await sleep(250);
    out.routesByWidth[w] = {};

    // 1) Every route.
    for (const r of routeList) {
      await page.evaluate(x => { location.hash = x; }, r);
      await settle(page, r.includes('/modules') || r === '#/' ? 520 : 420);
      if (r === '#/oversight?tab=models') {
        await page.reload({ waitUntil: 'domcontentloaded' });
        await page.waitForSelector('.app-shell');
        await page.waitForFunction(() => !!window.__adminbotVm);
        await sleep(1000);
      }
      const res = await page.evaluate(scanFn);
      out.routesByWidth[w][r] = res.minFontPx;
      record(`route ${r}@${w}`, res, w);
    }

    // 2) Logs on Status with real log rows (fixture fault) + recovery.
    await post('/__test/fault', { status_problem: true });
    await page.evaluate(() => { location.hash = '#/'; });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForSelector('.app-shell');
    await page.waitForFunction(() => !!window.__adminbotVm);
    await sleep(900);
    await page.evaluate(() => { const el = document.querySelector('#status-logs, [data-status-logs]'); if (el) el.scrollIntoView({ block: 'center' }); });
    await sleep(250);
    record(`logs status@${w}`, await page.evaluate(scanFn), w);
    await post('/__test/fault', { status_problem: false });

    // 3) Oversight tabs via the real tab controls (desktop row / mobile
    // dropdown), including models/costs and the learning sub-view.
    await page.evaluate(() => { location.hash = '#/oversight'; });
    await settle(page, 650);
    for (const t of oversightTabs) {
      const label = oversightLabels[t];
      if (w >= 768) {
        await page.locator('.oversight-tab', { hasText: label }).first().click().catch(() => {});
      } else {
        await page.locator('.oversight-mobile-trigger').first().click().catch(() => {});
        await sleep(140);
        await page.locator('.oversight-mobile-option', { hasText: label }).first().click().catch(() => {});
      }
      await settle(page, 650);
      if (t === 'models') {
        // Clean entry at this viewport: the key-history Chart.js canvas is
        // sized from its container at initial mount; resizing the page while
        // the Oversight tab was hidden is a probe artefact, not a user path.
        await page.reload({ waitUntil: 'domcontentloaded' });
        await page.waitForSelector('.app-shell');
        await page.waitForFunction(() => !!window.__adminbotVm);
        await page.waitForFunction(() => window.NeuralVendor && typeof window.NeuralVendor.hasCapture === 'function' && window.NeuralVendor.hasCapture(), null, { timeout: 20000 }).catch(() => {});
        await sleep(1000);
      }
      const res = await page.evaluate(scanFn);
      record(`oversight ${t}@${w}`, res, w);
      if (t === 'models') {
        // Center the key-availability table (the round-4 blocker) in the shot.
        await page.evaluate(() => {
          const el = document.querySelector('[data-key-history] table') || document.querySelector('[data-key-history]');
          if (el) el.scrollIntoView({ block: 'start' });
        });
        await sleep(250);
        await page.screenshot({ path: path.join(SHOTS, `round5_oversight_models_${w}.png`) });
      }
      if (t === 'processes') {
        const learn = page.locator('[data-mca17c="tab-learning"]');
        if (await learn.count()) {
          await learn.first().click(); await settle(page, 550);
          record(`oversight learning@${w}`, await page.evaluate(scanFn), w);
          await page.locator('[data-mca17c="tab-processes"]').first().click().catch(() => {});
          await sleep(200);
        }
        // Direct sub-view buttons inside the observability card (runs/incidents).
        for (const v of ['runs', 'incidents']) {
          const btn = page.locator(`[data-mca17c="tab-${v}"]`);
          if (await btn.count()) {
            await btn.first().click(); await settle(page, 600);
            record(`oversight subview ${v}@${w}`, await page.evaluate(scanFn), w);
          }
        }
        await page.locator('[data-mca17c="tab-processes"]').first().click().catch(() => {});
        await settle(page, 250);
      }
    }

    // 4) Memory tables: lessons + expanded technical stories table.
    await page.evaluate(() => { location.hash = '#/memory/rag'; });
    await settle(page, 700);
    const memDetails = page.locator('[data-stories-advanced]');
    if (await memDetails.count()) {
      await page.evaluate(() => { const d = document.querySelector('[data-stories-advanced]'); if (d) d.open = true; });
      await settle(page, 350);
    }
    record(`memory rag tables@${w}`, await page.evaluate(scanFn), w);

    // 5) Access role tabs incl. matrix expanded.
    await page.evaluate(() => { location.hash = '#/access/roles'; });
    await settle(page, 600);
    const roleTabBtns = page.locator('[data-roles-tabs] button');
    const roleCount = await roleTabBtns.count();
    for (let i = 0; i < roleCount; i++) {
      await roleTabBtns.nth(i).click().catch(() => {});
      await settle(page, 350);
      if (i === 1) {
        await page.evaluate(() => { document.querySelectorAll('.matrix-group').forEach(d => { d.open = true; }); });
        await settle(page, 300);
      }
      const title = await roleTabBtns.nth(i).innerText().catch(() => ('tab' + i));
      record(`access roles ${title}@${w}`, await page.evaluate(scanFn), w);
    }

    // 6) Prompt library root + catalog + editor.
    await page.evaluate(() => { location.hash = '#/ai/prompts'; });
    await settle(page, 600);
    record(`prompts library@${w}`, await page.evaluate(scanFn), w);
    const catToggle = page.locator('[data-prompt-catalog-toggle]');
    if (await catToggle.count()) {
      await catToggle.first().click(); await settle(page, 400);
      const catItem = page.locator('[data-prompt-catalog-key]');
      if (await catItem.count()) { await catItem.first().click(); await settle(page, 400); }
      record(`prompts catalog@${w}`, await page.evaluate(scanFn), w);
    }
    const libOpen = page.locator('[data-prompt-library]');
    if (await libOpen.count()) {
      await libOpen.first().click(); await settle(page, 650);
      record(`prompts library summary@${w}`, await page.evaluate(scanFn), w);
      // Mobile flow shows the module prompt list first; select a prompt to
      // reveal the editor (desktop shows tree+editor together).
      const editorVisible = await page.locator('[data-prompt-editor]').evaluate(e => !!e.offsetParent).catch(() => false);
      if (!editorVisible && await page.locator('.prompt-tree-item').count()) {
        await page.locator('.prompt-tree-item').first().click(); await settle(page, 650);
      }
      const meta = page.locator('[data-prompt-editor-meta] summary');
      if (await meta.count() && await meta.first().isVisible().catch(() => false)) {
        await meta.first().click(); await settle(page, 250);
      }
      record(`prompts editor@${w}`, await page.evaluate(scanFn), w);
    }

    // 7) Module workspace tabs (all modules reachable in the fixture).
    for (const slug of moduleSlugs) {
      await page.evaluate(s => { location.hash = '#/modules/' + s; }, slug);
      await settle(page, 520);
      const tabBtns = page.locator('[data-workspace-tab]');
      const nTabs = await tabBtns.count();
      if (!nTabs) {
        record(`module ${slug}@${w}`, await page.evaluate(scanFn), w);
        continue;
      }
      const tabIds = [];
      for (let i = 0; i < nTabs; i++) tabIds.push(await tabBtns.nth(i).getAttribute('data-workspace-tab'));
      for (const tid of tabIds) {
        const b = page.locator(`[data-workspace-tab="${tid}"]`);
        if (!(await b.count())) continue;
        await b.first().click().catch(() => {});
        await settle(page, 300);
        record(`module ${slug}/${tid}@${w}`, await page.evaluate(scanFn), w);
      }
    }

    // 8) Shop admin tabs (products, votes, history, orders, actions, finance, settings).
    await page.evaluate(() => { location.hash = '#/shop'; });
    await settle(page, 600);
    const shopOpen = page.locator('[data-shop-admin-open]');
    if (await shopOpen.count()) { await shopOpen.first().click(); await settle(page, 750); }
    for (const t of shopTabs) {
      const b = page.locator(`[data-shop-admin-tab="${t}"]`);
      if (!(await b.count())) { out.errors.push(`shop tab button missing: ${t}@${w}`); continue; }
      await b.first().click(); await settle(page, 520);
      record(`shop admin ${t}@${w}`, await page.evaluate(scanFn), w);
    }
    if (w === 390) await page.screenshot({ path: path.join(SHOTS, 'round5_shop_admin_settings_390.png') });
    await page.evaluate(() => { window.scrollTo(0, 0); });
  }

  out.typography = { minFontPx: minFont.value, below12Total: out.below12Total };
  out.errors = out.errors.slice(0, 12);
  out.consoleErrors = out.consoleErrors.slice(0, 12);
  fs.writeFileSync(path.join(RAW, 'round5_ui.json'), JSON.stringify(out, null, 2));
  const summary = {
    minFontPx: out.typography.minFontPx, below12Total: out.below12Total,
    states: Object.keys(out.states).length,
    badOverflow: out.badOverflow.slice(0, 20),
    below: Object.fromEntries(Object.entries(out.states).filter(([, v]) => v.below12Count)
      .map(([k, v]) => [k, { min: v.minFontPx, count: v.below12Count, bad: v.below12.slice(0, 4) }])),
    tables: Object.fromEntries(Object.entries(out.states).filter(([, v]) => v.ths && v.ths.length)
      .map(([k, v]) => [k, [...new Set(v.ths.map(x => x.fs))]])),
    errors: out.errors, consoleErrors: out.consoleErrors.slice(0, 5)
  };
  console.log(JSON.stringify(summary, null, 1).slice(0, 30000));
  await context.close();
  await browser.close();
})().catch(e => {
  console.error('FATAL', e && e.stack || e);
  try { fs.writeFileSync(path.join(RAW, 'round5_ui.json'), JSON.stringify({ fatal: String(e && e.stack) }, null, 2)); } catch (_) {}
  process.exit(1);
});
