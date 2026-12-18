'use strict';
/* Round-3 corrective probe: D01 sustained local Decrypt reveal on dialogs
 * (memory/status record, shop editor, model-task drawer) and route/tab
 * flows, including enter-animation tracking, lifetime, rect match, progress
 * monotonicity, mid-phase screenshots and cancellation paths.
 * Writes raw/round3_d01.json and shots/round3_d01_*.png. */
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

async function instrument(page) {
  await page.evaluate(() => {
    if (window.__r3Setup) return;
    window.__r3Setup = true;
    window.__r3 = null;
    window.__r3WrapDec = function () {
      if (!window.NeuralVendor || window.NeuralVendor.__r3Dec) return;
      const ov = window.NeuralVendor.createDecryptReveal;
      window.NeuralVendor.createDecryptReveal = function () {
        const eng = ov.apply(this, arguments);
        if (eng && typeof eng.setReveal === 'function' && !eng.setReveal.__r3) {
          const orig = eng.setReveal;
          eng.setReveal = function (p, x, y, r) {
            if (window.__r3 && window.__r3.progress.length < 120) {
              window.__r3.progress.push({ t: +(performance.now()).toFixed(1), p: +Number(p).toFixed(3) });
            }
            return orig.apply(this, arguments);
          };
          eng.setReveal.__r3 = true;
        }
        return eng;
      };
      window.NeuralVendor.__r3Dec = true;
    };
  });
}

async function beginRecord(page, targetSelector) {
  await instrument(page);
  await page.evaluate((sel) => {
    window.__r3WrapDec();
    window.__r3Stop = false;
    const r3 = {
      targetSel: sel, adds: [], removes: [], frames: [], progress: [],
      maxDelta: null, host: null, pickedTarget: null, pickedDesc: null,
      targetMotion: { x: 0, y: 0, w: 0, h: 0 }
    };
    window.__r3 = r3;
    const inst = window.NeuralScene && window.NeuralScene.current;
    if (inst && !inst.__r3PickWrap) {
      const origPick = inst._pickRevealElement;
      inst._pickRevealElement = function (el) {
        const t = origPick.apply(this, arguments);
        if (window.__r3) window.__r3.pickedTarget = t || null;
        return t;
      };
      inst.__r3PickWrap = true;
    }
    const isOverlay = n => n.nodeType === 1 && n.matches && n.matches('.nc-decrypt-overlay');
    const rect = e => { const q = e.getBoundingClientRect(); return { x: Math.round(q.x * 10) / 10, y: Math.round(q.y * 10) / 10, w: Math.round(q.width * 10) / 10, h: Math.round(q.height * 10) / 10 }; };
    const targetNow = () => {
      const p = window.__r3 && window.__r3.pickedTarget;
      if (p && p.isConnected) return p;
      return sel ? document.querySelector(sel) : null;
    };
    const mo = new MutationObserver(muts => {
      for (const m of muts) {
        for (const n of m.addedNodes) {
          if (isOverlay(n)) {
            const t = targetNow();
            const par = n.parentElement;
            r3.host = par ? { cls: String(par.className || '').slice(0, 120), position: getComputedStyle(par).position } : null;
            r3.adds.push({ t: +(performance.now()).toFixed(1), rect: rect(n), target: t ? rect(t) : null });
          }
        }
        for (const n of m.removedNodes) {
          if (isOverlay(n)) r3.removes.push({ t: +(performance.now()).toFixed(1) });
        }
      }
    });
    mo.observe(document.body, { childList: true, subtree: true });
    window.__r3Mo = mo;
    const minX = { x: 1e9, y: 1e9, w: 1e9, h: 1e9 }, maxX = { x: -1e9, y: -1e9, w: -1e9, h: -1e9 };
    const frame = () => {
      if (window.__r3 !== r3) return;
      const ov = document.querySelector('.nc-decrypt-overlay');
      const t = targetNow();
      if (ov && t) {
        const or = ov.getBoundingClientRect(), tr = t.getBoundingClientRect();
        const d = {
          dx: Math.abs(or.x - tr.x), dy: Math.abs(or.y - tr.y),
          dw: Math.abs(or.width - tr.width), dh: Math.abs(or.height - tr.height)
        };
        const maxD = Math.max(d.dx, d.dy, d.dw, d.dh);
        r3.maxDelta = r3.maxDelta == null ? maxD : Math.max(r3.maxDelta, maxD);
        for (const k of ['x', 'y', 'w', 'h']) {
          const v = tr[k === 'x' ? 'x' : k === 'y' ? 'y' : k === 'w' ? 'width' : 'height'];
          if (k === 'x') { minX.x = Math.min(minX.x, v); maxX.x = Math.max(maxX.x, v); }
          if (k === 'y') { minX.y = Math.min(minX.y, v); maxX.y = Math.max(maxX.y, v); }
          if (k === 'w') { minX.w = Math.min(minX.w, v); maxX.w = Math.max(maxX.w, v); }
          if (k === 'h') { minX.h = Math.min(minX.h, v); maxX.h = Math.max(maxX.h, v); }
        }
        if (r3.frames.length < 80) {
          r3.frames.push({
            t: +(performance.now()).toFixed(1),
            ov: rect(ov), target: rect(t),
            maxDelta: +maxD.toFixed(2)
          });
        }
      }
      r3.targetMotion = {
        x: +(maxX.x - minX.x).toFixed(2), y: +(maxX.y - minX.y).toFixed(2),
        w: +(maxX.w - minX.w).toFixed(2), h: +(maxX.h - minX.h).toFixed(2)
      };
      if (!window.__r3Stop) requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }, targetSelector);
}

async function endRecord(page) {
  return page.evaluate(() => {
    if (window.__r3Mo) { window.__r3Mo.disconnect(); window.__r3Mo = null; }
    window.__r3Stop = true;
    const r3 = window.__r3;
    window.__r3 = null;
    const a = r3.adds[0]; const rem = r3.removes[0];
    if (r3.pickedTarget) {
      r3.pickedDesc = r3.pickedTarget.tagName + '.' +
        String(r3.pickedTarget.className || '').split(/\s+/).slice(0, 3).join('.');
    }
    const targets = [];
    for (const ad of r3.adds) { if (ad.target && a && ad.rect) { targets.push(ad.target); const d = Math.max(Math.abs(ad.rect.x - ad.target.x), Math.abs(ad.rect.y - ad.target.y), Math.abs(ad.rect.w - ad.target.w), Math.abs(ad.rect.h - ad.target.h)); r3.maxDelta = r3.maxDelta == null ? d : Math.max(r3.maxDelta, d); } }
    for (const fr of r3.frames) if (fr.target) targets.push(fr.target);
    if (targets.length) {
      const xs = targets.map(t => t.x), ys = targets.map(t => t.y), ws = targets.map(t => t.w), hs = targets.map(t => t.h);
      r3.targetMotion = {
        x: +(Math.max(...xs) - Math.min(...xs)).toFixed(2),
        y: +(Math.max(...ys) - Math.min(...ys)).toFixed(2),
        w: +(Math.max(...ws) - Math.min(...ws)).toFixed(2),
        h: +(Math.max(...hs) - Math.min(...hs)).toFixed(2)
      };
    }
    const progress = r3.progress || [];
    let monotonic = true;
    for (let i = 1; i < progress.length; i++) {
      if (progress[i].p + 0.001 < progress[i - 1].p) monotonic = false;
    }
    const span = progress.length > 1 ? +(progress[progress.length - 1].t - progress[0].t).toFixed(1) : null;
    const pFirst = progress.length ? progress[0].p : null;
    const pLast = progress.length ? progress[progress.length - 1].p : null;
    return {
      addCount: r3.adds.length,
      removeCount: r3.removes.length,
      add: a || null,
      remove: rem ? +rem.t : null,
      lifetimeMs: a && rem ? +(rem.t - a.t).toFixed(1) : null,
      host: r3.host,
      pickedTarget: r3.pickedDesc,
      maxRectDeltaPx: r3.maxDelta == null ? null : +r3.maxDelta.toFixed(2),
      targetMotion: r3.targetMotion,
      frames: r3.frames,
      progress: { count: progress.length, monotonic, spanMs: span, first: pFirst, last: pLast },
      cleanNow: {
        overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
        owner: window.NeuralScene && window.NeuralScene.current && window.NeuralScene.current._transitionOwner
      }
    };
  });
}

async function waitGraphics(page) {
  await page.waitForFunction(() => window.NeuralVendor && typeof window.NeuralVendor.hasCapture === 'function' && window.NeuralVendor.hasCapture(), null, { timeout: 20000 }).catch(() => {});
}

async function openCase(page, name, targetSelector, openFn, shotName) {
  await beginRecord(page, targetSelector);
  await openFn();
  await page.waitForSelector('.nc-decrypt-overlay', { timeout: 2500 }).catch(() => {});
  if (shotName) {
    await sleep(70);
    await page.screenshot({ path: path.join(SHOTS, shotName) });
  }
  await sleep(650);
  const res = await endRecord(page);
  if (shotName) {
    const full = path.join(SHOTS, shotName);
    res.shot = shotName;
    res.shotBytes = fs.existsSync(full) ? fs.statSync(full).size : 0;
  }
  res.fullScreen = res.add ? (res.add.rect.w >= 1360 && res.add.rect.h >= 820) : null;
  return res;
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
    base: BASE, task: 'Round-3 D01 sustained dialog reveal verification',
    cases: {}, cancel: {}, errors: [], consoleErrors: []
  };
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.on('pageerror', e => out.errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') out.consoleErrors.push(m.text()); });
  const goto = async hash => {
    await page.goto(BASE + '/web/' + hash, { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('.app-shell');
    await page.waitForFunction(() => !!window.NeuralScene);
    await waitGraphics(page);
    await sleep(900);
  };

  // 1. Memory record dialog (real .mem-item click, .sfeed-modal enter animation)
  await goto('#/memory');
  await page.waitForSelector('.mem-item');
  await sleep(400);
  out.cases.memoryRecord = await openCase(page, 'memoryRecord', '.modal-card .modal-title',
    async () => { await page.locator('.mem-item').first().click(); },
    'round3_d01_memory_mid.png');
  out.cases.memoryRecord.dialogOpen = await page.evaluate(() => !!document.querySelector('.modal-card'));
  await page.keyboard.press('Escape'); await sleep(350);

  // 2. Status record dialog (same .sfeed-modal component, click via DOM for auto-scrolling list)
  await goto('#/');
  out.cases.statusRecord = await openCase(page, 'statusRecord', '.modal-card .modal-title',
    async () => { await page.evaluate(() => { const el = document.querySelector('.sfeed-item'); if (el) el.click(); }); },
    'round3_d01_status_mid.png');
  await page.keyboard.press('Escape'); await sleep(350);

  // 3. Shop editor
  await goto('#/shop');
  await page.locator('[data-shop-admin-open]').click().catch(() => {});
  await page.waitForSelector('[data-shop-admin-product]', { timeout: 4000 }).catch(() => {});
  await sleep(300);
  const shopCase = await openCase(page, 'shopEditor', '.shop-modal__title',
    async () => {
      await page.locator('[data-shop-admin-product="image_generation"] [data-shop-admin-open-editor]').click();
      await page.waitForSelector('[data-shop-admin-editor]');
    },
    'round3_d01_shop_mid.png');
  shopCase.sensitive = await page.evaluate(() => {
    const d = document.querySelector('[data-shop-admin-editor]');
    if (!d) return null;
    const rect = e => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; };
    const ov = document.querySelector('.nc-decrypt-overlay');
    const or = ov ? rect(ov) : null;
    const overlap = (a, b) => a && b ? !(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y) : false;
    const items = {
      inputs: [...d.querySelectorAll('input,select,textarea')].filter(e => e.offsetWidth > 2),
      prices: [...d.querySelectorAll('.shop-price,[data-price],[data-shop-admin-price]')].filter(e => e.offsetWidth > 2),
      errors: [...d.querySelectorAll('.shop-field__error,[role=alert]')].filter(e => e.offsetWidth > 2)
    };
    const res = {};
    for (const k of Object.keys(items)) {
      res[k] = items[k].map(e => ({ rect: rect(e), overlap: overlap(or, rect(e)) }));
    }
    res.overlapAny = Object.values(res).flat().some(x => x.overlap);
    res.titleRect = rect(d.querySelector('.shop-modal__title'));
    return res;
  });
  out.cases.shopEditor = shopCase;
  await page.locator('[data-shop-admin-close]').click().catch(() => {});
  await sleep(200);
  if (await page.locator('[data-shop-admin-leave-discard]').count()) {
    await page.locator('[data-shop-admin-leave-discard]').click().catch(() => {});
    await sleep(200);
  }

  // 4. Model-task drawer
  await goto('#/ai/llm');
  await page.waitForSelector('[data-model-task-edit="factcheck.analysis"]');
  const modelCase = await openCase(page, 'modelDrawer', '.model-task-drawer__title',
    async () => {
      await page.locator('[data-model-task-edit="factcheck.analysis"]').click();
      await page.waitForSelector('[data-model-task-editor]');
    },
    'round3_d01_model_mid.png');
  modelCase.panel = await page.evaluate(() => {
    const p = document.querySelector('.model-task-drawer__panel');
    if (!p) return null;
    const r = p.getBoundingClientRect();
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
  });
  modelCase.localInPanel = modelCase.add && modelCase.panel
    ? (modelCase.add.rect.x >= modelCase.panel.x - 2 &&
       modelCase.add.rect.x + modelCase.add.rect.w <= modelCase.panel.x + modelCase.panel.w + 2 &&
       modelCase.add.rect.y >= modelCase.panel.y - 2 &&
       modelCase.add.rect.y + modelCase.add.rect.h <= modelCase.panel.y + modelCase.panel.h + 2)
    : null;
  out.cases.modelDrawer = modelCase;
  await page.keyboard.press('Escape'); await sleep(350);
  if (await page.locator('[data-model-task-editor]').count()) {
    await page.locator('[data-model-task-cancel]').click().catch(() => {});
    await sleep(250);
  }

  // 5. Speech section
  await goto('#/ai/speech');
  const speechBtn = page.locator('button, a').filter({ hasText: /^Речь и стиль$/ }).first();
  const speechOpened = await speechBtn.count() > 0;
  out.cases.speech = await openCase(page, 'speech', '.speech-section .speech-row, .speech-screen .speech-row',
    async () => { if (speechOpened) await speechBtn.click(); await sleep(160); },
    null);
  out.cases.speech.opened = speechOpened;

  // 6. Workspace tab
  await goto('#/modules/summary');
  const wsBtn = page.locator('button').filter({ hasText: /^Писатель$/ }).first();
  const wsOpened = await wsBtn.count() > 0;
  out.cases.workspaceTab = await openCase(page, 'workspaceTab', '[data-workspace-stage]',
    async () => { if (wsOpened) await wsBtn.click(); await sleep(140); },
    null);
  out.cases.workspaceTab.opened = wsOpened;

  // 7. Oversight tab
  await goto('#/oversight');
  const ovBtn = page.locator('button').filter({ hasText: /^Запуски$/ }).first();
  const ovOpened = await ovBtn.count() > 0;
  out.cases.oversightTab = await openCase(page, 'oversightTab', '.nc-main .w10-section, .nc-main .oversight-panel, .nc-main .card',
    async () => { if (ovOpened) await ovBtn.click(); await sleep(140); },
    null);
  out.cases.oversightTab.opened = ovOpened;

  // 8. Route Modules reveal
  await goto('#/');
  out.cases.modulesRoute = await openCase(page, 'modulesRoute', '.module-group-title',
    async () => {
      await page.evaluate(() => {
        const el = [...document.querySelectorAll('.sidebar-link')].filter(e => e.offsetWidth)
          .find(e => (e.textContent || '').replace(/[\uE000-\uF8FF]/g, '').trim().includes('Модули'));
        if (el) el.click();
      });
    },
    null);
  await sleep(500);

  // 9. Cancellation paths
  // 9a. Copy during active local reveal cancels immediately.
  await page.evaluate(() => { location.hash = '#/'; }); await sleep(650);
  await page.evaluate(() => { location.hash = '#/modules'; });
  await page.waitForSelector('.nc-decrypt-overlay', { timeout: 2500 }).catch(() => {});
  await page.evaluate(() => {
    const el = document.querySelector('.module-group-title') || document.body;
    const range = document.createRange(); range.selectNodeContents(el);
    const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range);
    document.dispatchEvent(new ClipboardEvent('copy', { bubbles: true, cancelable: true }));
  });
  await sleep(90);
  out.cancel.copy = await page.evaluate(() => ({
    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
    owner: window.NeuralScene.current._transitionOwner
  }));

  // 9b. Input focus/typing cancels pending or active reveal, input stays usable.
  await page.evaluate(() => { location.hash = '#/'; }); await sleep(600);
  await page.evaluate(() => { location.hash = '#/modules'; });
  await page.waitForSelector('.module-search');
  await page.locator('.module-search').click();
  await page.keyboard.type('голос', { delay: 4 });
  await sleep(650);
  out.cancel.input = await page.evaluate(() => ({
    value: document.querySelector('.module-search')?.value,
    focused: document.activeElement === document.querySelector('.module-search'),
    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
    owner: window.NeuralScene.current._transitionOwner
  }));
  await page.locator('.module-search').fill('');

  // 9c. Route change cancels the old active reveal (no stale old rect).
  await page.evaluate(() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); location.hash = '#/'; });
  await sleep(700);
  await page.evaluate(() => { location.hash = '#/modules'; });
  await page.waitForSelector('.nc-decrypt-overlay', { timeout: 2500 }).catch(() => {});
  const oldRect = await page.evaluate(() => {
    const o = document.querySelector('.nc-decrypt-overlay');
    if (!o) return null;
    const r = o.getBoundingClientRect();
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
  });
  await page.evaluate(() => { location.hash = '#/ai'; });
  await sleep(120);
  const routeAt120 = await page.evaluate((old) => {
    const rects = [...document.querySelectorAll('.nc-decrypt-overlay')].map(o => {
      const r = o.getBoundingClientRect();
      return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
    });
    const oldStill = rects.some(r => old && Math.abs(r.x - old.x) <= 3 && Math.abs(r.y - old.y) <= 3 && Math.abs(r.w - old.w) <= 3);
    return { hash: location.hash, overlays: rects.length, rects, oldStill, owner: window.NeuralScene.current._transitionOwner };
  }, oldRect);
  await sleep(700);
  const routeFinal = await page.evaluate(() => ({
    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
    owner: window.NeuralScene.current._transitionOwner
  }));
  out.cancel.route = { oldRect, at120: routeAt120, final: routeFinal };

  // 9d. Closing the dialog / active scroll removes reveal and leaves no stale mask.
  await goto('#/memory');
  await page.waitForSelector('.mem-item');
  await page.locator('.mem-item').first().click();
  await page.waitForSelector('.nc-decrypt-overlay', { timeout: 2500 }).catch(() => {});
  await page.evaluate(() => window.dispatchEvent(new Event('scroll')));
  await sleep(100);
  const scrollCancel = await page.evaluate(() => ({
    dialog: !!document.querySelector('.modal-card'),
    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
    owner: window.NeuralScene.current._transitionOwner
  }));
  await page.keyboard.press('Escape'); await sleep(450);
  await page.locator('.mem-item').first().click();
  await page.waitForSelector('.nc-decrypt-overlay', { timeout: 2500 }).catch(() => {});
  await page.keyboard.press('Escape');
  await sleep(450);
  const closeCancel = await page.evaluate(() => ({
    dialog: !!document.querySelector('.modal-card'),
    overlays: document.querySelectorAll('.nc-decrypt-overlay').length,
    owner: window.NeuralScene.current._transitionOwner,
    focus: document.activeElement ? document.activeElement.tagName + '.' + String(document.activeElement.className || '').slice(0, 30) : null
  }));
  out.cancel.scrollAndClose = { scrollCancel, closeCancel };

  // 9e. Rapid transitions leave no leaked overlays and never full-screen masks.
  await page.evaluate(() => { location.hash = '#/'; }); await sleep(600);
  const routes = ['#/', '#/modules', '#/ai', '#/memory', '#/oversight', '#/access', '#/shop'];
  for (let i = 0; i < 20; i++) {
    await page.evaluate(r => { location.hash = r; }, routes[i % routes.length]);
    await sleep(i % 3 === 0 ? 40 : 90);
  }
  await sleep(900);
  out.cancel.rapid = await page.evaluate(() => {
    const sc = window.NeuralScene.current;
    const decs = [...document.querySelectorAll('.nc-decrypt-overlay')];
    const rects = decs.map(o => { const r = o.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }; });
    return {
      overlays: decs.length, owner: sc._transitionOwner,
      reveals: (sc.vendor.revealCleanups || []).length,
      overlaysArr: sc.overlays.length,
      rects,
      fullDec: rects.filter(r => r.w >= innerWidth * 0.9 && r.h >= innerHeight * 0.9).length
    };
  });

  out.errors = out.errors.slice(0, 10);
  out.consoleErrors = out.consoleErrors.slice(0, 10);
  fs.writeFileSync(path.join(RAW, 'round3_d01.json'), JSON.stringify(out, null, 2));
  console.log(JSON.stringify({
    cases: Object.fromEntries(Object.entries(out.cases).map(([k, v]) => [k, {
      addCount: v.addCount, removeCount: v.removeCount, lifetimeMs: v.lifetimeMs,
      maxRectDeltaPx: v.maxRectDeltaPx, targetMotion: v.targetMotion,
      progress: v.progress, fullScreen: v.fullScreen, host: v.host,
      shot: v.shot, shotBytes: v.shotBytes,
      localInPanel: v.localInPanel, overlapAny: v.sensitive && v.sensitive.overlapAny
    }])),
    cancel: out.cancel, errors: out.errors, consoleErrors: out.consoleErrors
  }, null, 1));
  await context.close();
  await browser.close();
})().catch(e => {
  console.error('FATAL', e && e.stack || e);
  process.exit(1);
});
