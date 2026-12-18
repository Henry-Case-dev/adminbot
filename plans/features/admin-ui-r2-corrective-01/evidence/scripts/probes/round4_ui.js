'use strict';
/* Round-4 corrective probe: robust visible typography floor ≥12px across
 * routes (incl. #/modules/summary), command palette (open/typed/empty),
 * dialogs, and dynamic overlays/menus/portals at 1440/390/320.
 * Writes raw/round4_ui.json and shots/round4_*.png. */
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.FIXTURE_BASE || 'http://127.0.0.1:8895';
const EVIDENCE = path.resolve(__dirname, '..', '..');
let out;
const SHOTS = path.join(EVIDENCE, 'shots');
const RAW = path.join(EVIDENCE, 'raw');
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function post(p, body) {
  const r = await fetch(BASE + p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  return r.json();
}

function scanFn(rootSel) {
  const skipTags = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'OPTION', 'SELECT', 'TITLE', 'HEAD', 'META', 'LINK']);
  let rootEl;
  if (rootSel) {
    const all = [...document.querySelectorAll(rootSel)];
    rootEl = all.reverse().find(e => {
      const r = e.getBoundingClientRect();
      if (r.width < 10 || r.height < 10) return false;
      let a = e;
      while (a && a !== document.documentElement) {
        const cs = getComputedStyle(a);
        if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
        a = a.parentElement;
      }
      return true;
    }) || null;
  } else {
    rootEl = document.body;
  }
  if (!rootEl) return { missing: true };
  const bad = [];
  let count = 0, min = 99, belowTotal = 0;
  const seen = new Set();
  const w = document.createTreeWalker(rootEl, NodeFilter.SHOW_TEXT, {
    acceptNode: n => n.nodeValue && n.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT
  });
  let n;
  while ((n = w.nextNode())) {
    const text = n.nodeValue.replace(/\s+/g, ' ').trim();
    if (!text) continue;
    const el = n.parentElement;
    if (!el || skipTags.has(el.tagName)) continue;
    if (el.closest('[hidden],.sr-only,.nc-native-select-hidden,.nc-decrypt-overlay,script,style,option,select')) continue;
    let hidden = false, a = el;
    while (a && a !== document.documentElement) {
      const cs = getComputedStyle(a);
      if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) { hidden = true; break; }
      a = a.parentElement;
    }
    if (hidden) continue;
    const range = document.createRange();
    range.selectNodeContents(n);
    const rects = [...range.getClientRects()].filter(r => r.width > 0.5 && r.height > 0.5);
    if (!rects.length) continue;
    const rect = rects[0];
    const cs = getComputedStyle(el);
    const fs = parseFloat(cs.fontSize);
    if (!isFinite(fs)) continue;
    count++;
    if (fs < min) min = fs;
    if (fs < 12) {
      belowTotal++;
      const key = el.tagName + '|' + String(el.className).slice(0, 60) + '|' + text.slice(0, 60) + '|' + fs;
      if (!seen.has(key) && bad.length < 80) {
        seen.add(key);
        bad.push({
          fs: +fs.toFixed(2), tag: el.tagName, cls: String(el.className || '').slice(0, 70),
          text: text.slice(0, 70),
          rect: { x: Math.round(rect.x), y: Math.round(rect.y), w: Math.round(rect.width), h: Math.round(rect.height) }
        });
      }
    }
  }
  const r = rootEl.getBoundingClientRect();
  return {
    textNodes: count, minFontPx: count ? +min.toFixed(2) : null,
    below12Count: belowTotal, below12Unique: bad.length, below12: bad,
    rootClass: String(rootEl.className || '').slice(0, 60),
    rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
    overflow: {
      doc: document.documentElement.scrollWidth - innerWidth,
      body: document.body.scrollWidth - innerWidth,
      main: document.querySelector('.nc-main') ? document.querySelector('.nc-main').scrollWidth - document.querySelector('.nc-main').clientWidth : null,
      root: rootEl.scrollWidth - rootEl.clientWidth
    }
  };
}

async function scan(page, rootSel) {
  return page.evaluate(scanFn, rootSel || null);
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.mkdirSync(RAW, { recursive: true });
  await post('/__test/reset', {});
  const browser = await chromium.launch({
    executablePath: '/usr/bin/chromium', headless: true,
    args: ['--no-sandbox', '--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--disable-dev-shm-usage']
  });
  out = {
    base: BASE,
    task: 'Round-4 U08 robust typography floor: routes, palette open/typed/empty, dialogs, overlays',
    routes: {}, palette: {}, dialogs: {}, overlays: {}, below12Total: 0, minFontPx: null,
    errors: [], consoleErrors: []
  };
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.on('pageerror', e => out.errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') out.consoleErrors.push(m.text()); });
  await page.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.app-shell');
  await page.waitForFunction(() => !!window.NeuralScene && !!window.__adminbotVm);
  await page.waitForFunction(() => window.NeuralVendor && typeof window.NeuralVendor.hasCapture === 'function' && window.NeuralVendor.hasCapture(), null, { timeout: 20000 }).catch(() => {});
  await sleep(900);

  const routes = ['#/', '#/modules', '#/modules/summary', '#/memory', '#/ai', '#/ai/llm',
    '#/ai/prompts', '#/ai/speech', '#/analytics', '#/oversight', '#/oversight?tab=models',
    '#/access', '#/shop', '#/permsoc'];
  const minFont = { value: 99 };
  const below = [];
  const record = (where, res) => {
    if (res.minFontPx != null && res.minFontPx < minFont.value) minFont.value = res.minFontPx;
    if (res.below12Count) {
      out.below12Total += res.below12Count;
      for (const x of res.below12) if (below.length < 120) below.push(Object.assign({ where }, x));
    }
  };

  for (const w of [1440, 390, 320]) {
    const h = w <= 430 ? 844 : 900;
    await page.setViewportSize({ width: w, height: h });
    await sleep(250);
    out.routes[w] = {};
    for (const r of routes) {
      await page.evaluate(h => { location.hash = h; }, r);
      await sleep(r === '#/modules/summary' ? 900 : 650);
      if (r === '#/oversight?tab=models') {
        // Fresh viewport mount for the key-history Chart.js canvas (avoids the
        // probe-only hidden-tab resize artefact; see round5_ui.js).
        await page.reload({ waitUntil: 'domcontentloaded' });
        await page.waitForSelector('.app-shell');
        await page.waitForFunction(() => !!window.NeuralScene && !!window.__adminbotVm);
        await page.waitForFunction(() => window.NeuralVendor && typeof window.NeuralVendor.hasCapture === 'function' && window.NeuralVendor.hasCapture(), null, { timeout: 20000 }).catch(() => {});
        await sleep(1000);
      }
      const res = await scan(page);
      out.routes[w][r] = res;
      record(`${w} ${r}`, res);
      if (r === '#/modules/summary') {
        out.modulesSummaryNotes = out.modulesSummaryNotes || {};
        out.modulesSummaryNotes[w] = await page.evaluate(() => [...document.querySelectorAll('[data-module-master-note]')].map(e => {
          const cs = getComputedStyle(e);
          const r = e.getBoundingClientRect();
          return {
            text: e.innerText.replace(/\s+/g, ' ').trim().slice(0, 140),
            fontSizePx: parseFloat(cs.fontSize),
            rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
            overflowX: e.scrollWidth - e.clientWidth
          };
        }));
        await page.screenshot({ path: path.join(SHOTS, `round4_modules_summary_${w}.png`) });
      }
    }

    // Command palette: open hint, typed group/descriptions/keys, empty state.
    await page.evaluate(() => { location.hash = '#/'; });
    await sleep(600);
    await page.keyboard.press('Control+k');
    await page.waitForSelector('.palette-panel');
    await sleep(400);
    const paletteOpen = await scan(page, '.palette-panel');
    const paletteStateOpen = await page.evaluate(() => {
      const root = document.querySelector('.palette-panel');
      const input = root && root.querySelector('[data-palette-input]');
      const r = root ? root.getBoundingClientRect() : null;
      return {
        present: !!root, inputFocused: document.activeElement === input,
        rect: r ? { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } : null,
        panelScrollW: root ? root.scrollWidth : null, panelClientW: root ? root.clientWidth : null,
        listScrollW: root && root.querySelector('.palette-list') ? root.querySelector('.palette-list').scrollWidth : null,
        listClientW: root && root.querySelector('.palette-list') ? root.querySelector('.palette-list').clientWidth : null,
        metaText: (root && root.querySelector('.palette-meta') || {}).innerText || '',
        closeText: (root && root.querySelector('.palette-close') || {}).innerText || ''
      };
    });
    await page.screenshot({ path: path.join(SHOTS, `round4_palette_open_${w}.png`) });
    await page.locator('.palette-input').fill('мод');
    await sleep(450);
    const paletteTyped = await scan(page, '.palette-panel');
    const paletteStateTyped = await page.evaluate(() => {
      const root = document.querySelector('.palette-panel');
      const rows = [...document.querySelectorAll('.palette-row')];
      const fonts = {};
      const sample = sel => {
        const el = document.querySelector(sel);
        if (!el) return null;
        const cs = getComputedStyle(el);
        return { px: parseFloat(cs.fontSize), text: (el.innerText || '').replace(/\s+/g, ' ').slice(0, 70) };
      };
      return {
        rows: rows.length,
        groups: [...document.querySelectorAll('.palette-group-title')].map(e => e.innerText.trim()),
        metaText: (root && root.querySelector('.palette-meta') || {}).innerText || '',
        fonts: {
          input: sample('.palette-input'), close: sample('.palette-close'),
          meta: sample('.palette-meta'), scope: sample('.palette-scope'),
          groupTitle: sample('.palette-group-title'), rowTitle: sample('.palette-row-title'),
          rowSub: sample('.palette-row-sub'), rowKey: sample('.palette-row-key')
        },
        cursorBefore: window.__adminbotVm.paletteCursorId || ''
      };
    });
    await page.keyboard.press('ArrowDown');
    await sleep(120);
    const cursorAfter = await page.evaluate(() => window.__adminbotVm.paletteCursorId || '');
    await page.screenshot({ path: path.join(SHOTS, `round4_palette_typed_${w}.png`) });
    await page.locator('.palette-input').fill('неттакогосовпаденияzzz');
    await sleep(400);
    const paletteEmpty = await scan(page, '.palette-panel');
    const paletteStateEmpty = await page.evaluate(() => {
      const el = document.querySelector('[data-palette-empty]');
      const cs = el ? getComputedStyle(el) : null;
      return { present: !!el, text: el ? el.innerText.replace(/\s+/g, ' ').trim().slice(0, 180) : '', fs: cs ? parseFloat(cs.fontSize) : null };
    });
    await page.screenshot({ path: path.join(SHOTS, `round4_palette_empty_${w}.png`) });
    await page.keyboard.press('Escape');
    await sleep(300);
    const paletteClosed = await page.evaluate(() => ({
      open: !!document.querySelector('.palette-panel'),
      activeIsTrigger: !!document.activeElement && (document.activeElement.hasAttribute('data-palette-open') || document.activeElement.hasAttribute('data-palette-open-drawer'))
    }));
    out.palette[`open@${w}`] = { scan: paletteOpen, state: paletteStateOpen };
    out.palette[`typed@${w}`] = { scan: paletteTyped, state: paletteStateTyped, cursorAfter, keyboardMoved: cursorAfter !== paletteStateTyped.cursorBefore };
    out.palette[`empty@${w}`] = { scan: paletteEmpty, state: paletteStateEmpty, closed: paletteClosed };
    record(`${w} palette open`, paletteOpen);
    record(`${w} palette typed`, paletteTyped);
    record(`${w} palette empty`, paletteEmpty);

    // Dialogs at each width.
    await page.evaluate(() => { location.hash = '#/memory'; });
    await page.waitForSelector('.mem-item');
    await sleep(500);
    await page.locator('.mem-item').first().click();
    await page.waitForSelector('.modal-card');
    await sleep(350);
    const mem = await scan(page, '.modal-card');
    out.dialogs[`memory@${w}`] = mem; record(`${w} memory dialog`, mem);
    await page.keyboard.press('Escape'); await sleep(350);

    await page.evaluate(() => { location.hash = '#/'; });
    await sleep(600);
    await page.evaluate(() => { const it = document.querySelector('.sfeed-item'); if (it) it.click(); });
    await page.waitForSelector('.modal-card');
    await sleep(400);
    const statusDlg = await scan(page, '.modal-card');
    out.dialogs[`statusRecord@${w}`] = statusDlg; record(`${w} status dialog`, statusDlg);
    await page.keyboard.press('Escape'); await sleep(350);

    await page.evaluate(() => { location.hash = '#/ai/llm'; });
    await page.waitForSelector('[data-model-task-edit="factcheck.analysis"]');
    await sleep(500);
    await page.locator('[data-model-task-edit="factcheck.analysis"]').click();
    await page.waitForSelector('[data-model-task-editor]');
    await sleep(350);
    const model = await scan(page, '.model-task-drawer__panel');
    out.dialogs[`model@${w}`] = model; record(`${w} model drawer`, model);
    await page.keyboard.press('Escape'); await sleep(350);
    if (await page.locator('[data-model-task-editor]').count()) {
      await page.locator('[data-model-task-cancel]').click().catch(() => {}); await sleep(200);
    }

    await page.evaluate(() => { location.hash = '#/shop'; });
    await sleep(600);
    const oa = page.locator('[data-shop-admin-open]');
    if (await oa.count()) { await oa.click(); await page.waitForSelector('[data-shop-admin-product]'); await sleep(300); }
    const ed = page.locator('[data-shop-admin-product="image_generation"] [data-shop-admin-open-editor]');
    if (await ed.count()) {
      await ed.click();
      await page.waitForSelector('[data-shop-admin-editor]');
      await sleep(450);
      const shop = await scan(page, '[data-shop-admin-editor]');
      out.dialogs[`shopEditor@${w}`] = shop; record(`${w} shop editor`, shop);
      await page.locator('[data-shop-admin-close]').click().catch(() => {}); await sleep(200);
      if (await page.locator('[data-shop-admin-leave-discard]').count()) {
        await page.locator('[data-shop-admin-leave-discard]').click().catch(() => {}); await sleep(200);
      }
    }

    // Dynamic overlays: scope panel, enhanced select menu, more/pv menu.
    await page.evaluate(() => { location.hash = '#/'; });
    await sleep(600);
    const scopeBtn = page.locator('.scope-trigger:visible').first();
    if (await scopeBtn.count()) {
      await scopeBtn.click();
      await page.waitForSelector('#scope-panel');
      await sleep(350);
      const scope = await scan(page, '#scope-panel');
      out.overlays[`scopePanel@${w}`] = scope; record(`${w} scope panel`, scope);
      if (w !== 1440) await page.screenshot({ path: path.join(SHOTS, `round4_scope_panel_${w}.png`) });
      await page.keyboard.press('Escape'); await sleep(250);
    }
    const selTrig = page.locator('.nc-native-select-root .cui-ps-trigger:visible').first();
    if (await selTrig.count()) {
      await selTrig.click();
      await page.waitForFunction(() => {
        const pop = [...document.querySelectorAll('.cui-ps-popup')].find(e => {
          const r = e.getBoundingClientRect();
          if (r.width < 10 || r.height < 10) return false;
          let a = e;
          while (a && a !== document.documentElement) {
            const cs = getComputedStyle(a);
            if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
            a = a.parentElement;
          }
          return true;
        });
        return !!pop;
      }, null, { timeout: 5000 }).catch(() => {});
      await sleep(250);
      const sel = await scan(page, '.cui-ps-popup');
      const selState = await page.evaluate(() => {
        const pop = [...document.querySelectorAll('.cui-ps-popup')].find(e => {
          const r = e.getBoundingClientRect();
          if (r.width < 10 || r.height < 10) return false;
          let a = e;
          while (a && a !== document.documentElement) {
            const cs = getComputedStyle(a);
            if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
            a = a.parentElement;
          }
          return true;
        });
        const r = pop ? pop.getBoundingClientRect() : null;
        return {
          present: !!pop, options: pop ? pop.querySelectorAll('.cui-ps-option').length : 0,
          optionFonts: pop ? [...pop.querySelectorAll('*')].map(x => parseFloat(getComputedStyle(x).fontSize)).filter(Number.isFinite) : [],
          withinViewport: !!r && r.left >= 0 && r.top >= 0 && r.right <= innerWidth + 0.5 && r.bottom <= innerHeight + 0.5,
          rect: r ? { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } : null,
          text: pop ? pop.innerText.replace(/\s+/g, ' ').trim().slice(0, 120) : ''
        };
      });
      out.overlays[`selectPopup@${w}`] = { scan: sel, state: selState };
      record(`${w} select popup`, sel);
      if (w !== 1440) await page.screenshot({ path: path.join(SHOTS, `round4_select_popup_${w}.png`) });
      await page.keyboard.press('Escape'); await sleep(250);
    }
    await page.evaluate(() => { location.hash = '#/ai/prompts'; });
    await sleep(800);
    const pvMore = page.locator('[data-pv-more-toggle]:visible').first();
    if (await pvMore.count()) {
      await pvMore.click();
      await sleep(300);
      if (await page.locator('[data-pv-more-menu]').count()) {
        const menu = await scan(page, '[data-pv-more-menu]');
        out.overlays[`pvMenu@${w}`] = menu; record(`${w} pv menu`, menu);
        await page.keyboard.press('Escape'); await sleep(200);
      }
    }
    const promptItem = page.locator('.prompt-tree-item:visible').first();
    if (await promptItem.count()) {
      await promptItem.click();
      await page.waitForSelector('[data-prompt-editor]');
      await sleep(350);
      const pMeta = page.locator('[data-prompt-editor-meta] summary:visible').first();
      if (await pMeta.count()) { await pMeta.click(); await sleep(200); }
      const prompt = await scan(page, '[data-prompt-editor]');
      out.overlays[`promptEditor@${w}`] = prompt; record(`${w} prompt editor`, prompt);
    }
  }

  out.typography = { minFontPx: minFont.value, below12Total: out.below12Total, below12: below };
  out.errors = out.errors.slice(0, 10);
  out.consoleErrors = out.consoleErrors.slice(0, 10);
  fs.writeFileSync(path.join(RAW, 'round4_ui.json'), JSON.stringify(out, null, 2));
  console.log(JSON.stringify({
    minFontPx: out.typography.minFontPx,
    below12Total: out.typography.below12Total,
    below12: out.typography.below12.slice(0, 20),
    palette: Object.fromEntries(Object.entries(out.palette).map(([k, v]) => [k, {
      min: v.scan.minFontPx, below: v.scan.below12Count, nodes: v.scan.textNodes,
      overflow: v.scan.overflow, fonts: v.state && v.state.fonts,
      rows: v.state && v.state.rows, keyboardMoved: v.keyboardMoved, closed: v.closed
    }])),
    modulesSummary: Object.fromEntries([1440, 390, 320].map(w => [w, {
      min: out.routes[w]['#/modules/summary'].minFontPx,
      below: out.routes[w]['#/modules/summary'].below12Count,
      overflow: out.routes[w]['#/modules/summary'].overflow,
      noteFs: (out.routes[w]['#/modules/summary'].below12 || []).length
    }])),
    overlays: Object.fromEntries(Object.entries(out.overlays).map(([k, v]) => [k, {
      min: (v.scan || v).minFontPx, below: (v.scan || v).below12Count,
      overflow: (v.scan || v).overflow, state: v.state || null
    }])),
    modulesSummaryNotes: out.modulesSummaryNotes,
    errors: out.errors, consoleErrors: out.consoleErrors
  }, null, 1).slice(0, 22000));
  await context.close();
  await browser.close();
})().catch(e => {
  console.error('FATAL', e && e.stack || e);
  if (out) { out.errors.push(String(e && e.stack)); try { fs.writeFileSync(path.join(RAW, 'round4_ui.json'), JSON.stringify(out, null, 2)); } catch (_) {} }
  process.exit(1);
});
