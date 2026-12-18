'use strict';
/* Reproducible rendered regression check for ADMIN-UI-R2-FULL-MIGRATION-01.
 * Requires a local fixture server serving the candidate web/ files.
 *   BASE=http://127.0.0.1:8899 OUT=plans/features/admin-ui-r2-full-migration-01/evidence \
 *   NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
 *     node plans/features/admin-ui-r2-full-migration-01/evidence/verify_rendered.js
 */
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');
const BASE = process.env.BASE || 'http://127.0.0.1:8899';
const OUT = process.env.OUT || path.join(__dirname);
const SHOTS = path.join(OUT, 'screenshots');
fs.mkdirSync(SHOTS, { recursive: true });

function lum(rgb) {
  const c = rgb.map(function (v) {
    var s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
function contrastRatio(a, b) {
  var l1 = lum(a), l2 = lum(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}
function blend(fg, bg) {
  var a = fg[3] == null ? 1 : fg[3];
  return [
    fg[0] * a + bg[0] * (1 - a),
    fg[1] * a + bg[1] * (1 - a),
    fg[2] * a + bg[2] * (1 - a)
  ];
}

(async function main() {
  const browser = await chromium.launch({
    executablePath: '/usr/bin/chromium', headless: true,
    args: ['--no-sandbox', '--use-gl=swiftshader']
  });
  const summary = {
    base: BASE, candidateVersion: '2.58.366',
    particleSelect: {}, staticMode: {}, statusFault: {}, sparkline: {},
    formsAndSelects: {}, staticSelect: {}, modalContainment: {},
    sizes: [], contrast: {}, screenshots: []
  };
  const errors = [];
  async function resetFixture() {
    const res = await fetch(BASE + '/__test/reset', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}'
    });
    if (!res.ok) throw new Error('fixture reset failed ' + res.status);
  }
  async function waitDecrypt(page) {
    for (var di = 0; di < 40; di++) {
      var busy = await page.evaluate(function () {
        return document.querySelectorAll('.nc-decrypt-overlay').length > 0;
      });
      if (!busy) break;
      await page.waitForTimeout(150);
    }
  }

  // ── 1. ParticleSelect original WebGL engine + context safety ───────────
  {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    page.on('pageerror', function (e) { errors.push('pageerror: ' + e.message); });
    page.on('console', function (m) { if (m.type() === 'error') errors.push('console: ' + m.text().split('\n')[0]); });
    await page.addInitScript(function () {
      window.__psCanvas = null;
      window.__ctxTrace = [];
      const orig = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type) {
        var res = null;
        try { res = orig.apply(this, arguments); } catch (e) {}
        if (this.className && String(this.className).indexOf('cui-ps') >= 0) {
          window.__ctxTrace.push({ type: type, ok: !!res, live: this === window.__psCanvas });
        }
        return res;
      };
      document.addEventListener('DOMContentLoaded', function () {
        var obs = new MutationObserver(function () {
          var c = document.querySelector('.nc-top-quality .cui-ps-canvas');
          if (c && !window.__psCanvas) window.__psCanvas = c;
        });
        obs.observe(document.documentElement, { childList: true, subtree: true });
      });
    });
    await page.goto(BASE + '/web/?fault=0#/', { waitUntil: 'networkidle' });
    await page.waitForSelector('.nc-kpis', { timeout: 15000 }).catch(function () {});
    await page.waitForTimeout(1800);
    // wait for decrypt overlay to finish
    for (var i = 0; i < 40; i++) {
      var busy = await page.evaluate(function () { return document.querySelectorAll('.nc-decrypt-overlay').length > 0; });
      if (!busy) break;
      await page.waitForTimeout(150);
    }
    var before = await page.evaluate(function () {
      return {
        liveCanvas: !!window.__psCanvas,
        live2dPoison: window.__ctxTrace.some(function (x) { return x.live && x.type === '2d'; }),
        trace: window.__ctxTrace.filter(function (x) { return x.live; })
      };
    });
    await page.locator('.nc-top-quality .cui-ps-trigger').click();
    await page.waitForTimeout(350);
    var opened = await page.evaluate(function () {
      var root = document.querySelector('.nc-top-quality');
      var canvas = root.querySelector('.cui-ps-canvas');
      var cs = getComputedStyle(canvas);
      return {
        display: cs.display,
        width: canvas.width,
        height: canvas.height,
        options: root.querySelectorAll('.cui-ps-option').length,
        open: root.querySelector('.cui-ps').hasAttribute('data-open'),
        webgl2Ok: window.__ctxTrace.some(function (x) { return x.live && x.type === 'webgl2' && x.ok; }),
        live2dPoison: window.__ctxTrace.some(function (x) { return x.live && x.type === '2d'; })
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'particle-select-open-1440.png') });
    // choose the first option (Авто) to exercise close trajectory and settle
    await page.locator('.nc-top-quality .cui-ps-option').first().click();
    await page.waitForTimeout(180);
    var closing = await page.evaluate(function () {
      var canvas = document.querySelector('.nc-top-quality .cui-ps-canvas');
      var cs = getComputedStyle(canvas);
      return { display: cs.display, width: canvas.width, height: canvas.height };
    });
    await page.waitForTimeout(500);
    summary.particleSelect = {
      before: before, opened: opened, closing: closing,
      canvasShownOnOpen: opened.display === 'block' && opened.width > 0 && opened.height > 0,
      canvasShownOnClose: closing.display === 'block' && closing.width > 0,
      contextNotPoisoned: !before.live2dPoison && !opened.live2dPoison && opened.webgl2Ok,
      liveElementContext: {
        webgl2Acquired: opened.webgl2Ok,
        has2dContextOnLiveElement: before.live2dPoison || opened.live2dPoison
      }
    };
    // contrast sample on actual status summary
    var contrast = await page.evaluate(function () {
      function parseColor(c) {
        var m = String(c || '').match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)/);
        if (!m) return null;
        return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
      }
      function blend(fg, bg) {
        var a = fg[3] == null ? 1 : fg[3];
        return [
          fg[0] * a + bg[0] * (1 - a),
          fg[1] * a + bg[1] * (1 - a),
          fg[2] * a + bg[2] * (1 - a)
        ];
      }
      function effectiveBg(el) {
        var stack = [];
        var node = el;
        while (node && node.nodeType === 1) {
          if (node.classList && node.classList.contains('nc-page-frame')) {
            stack.push([18, 20, 23, 0.94]); // inner contour matte fill
            break;
          }
          var bg = parseColor(getComputedStyle(node).backgroundColor);
          if (bg && bg[3] > 0) stack.push(bg);
          node = node.parentElement;
        }
        var out = [8, 9, 11];
        for (var j = stack.length - 1; j >= 0; j--) out = blend(stack[j], out);
        return out;
      }
      var cases = [
        ['.nc-kpi__label', 500, 11],
        ['.nc-kpi__value', 600, 22],
        ['.nc-row__label', 400, 13],
        ['.nc-row__value', 400, 13],
        ['.nc-mono-small', 400, 11]
      ];
      var samples = [];
      cases.forEach(function (c) {
        var el = document.querySelector(c[0]);
        if (!el) return;
        var cs = getComputedStyle(el);
        var fg = parseColor(cs.color);
        if (!fg) return;
        var bg = effectiveBg(el);
        var comp = blend([fg[0], fg[1], fg[2], fg[3]], bg);
        var ratio = 0;
        (function (fgc, bgc) {
          function l(rgb) {
            var v = rgb.map(function (x) {
              var s = x / 255;
              return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
            });
            return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
          }
          var a = l(fgc), b = l(bgc);
          ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
        })(comp, bg);
        samples.push({
          selector: c[0], color: cs.color, fontWeight: cs.fontWeight,
          fontSize: cs.fontSize, bg: 'rgb(' + bg.map(Math.round).join(',') + ')',
          ratio: Number(ratio.toFixed(2)), passes: ratio >= 4.5
        });
      });
      return samples;
    });
    summary.contrast = { samples: contrast, failures: contrast.filter(function (x) { return !x.passes; }) };
    await page.screenshot({ path: path.join(SHOTS, 'home-1440.png') });
    summary.screenshots.push('home-1440.png', 'particle-select-open-1440.png');
    await context.close();
  }

  // ── 1b. True static «Без анимаций» mode + clean restore + 288-sample spark
  {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    page.on('pageerror', function (e) { errors.push('off pageerror: ' + e.message); });
    page.on('console', function (m) {
      if (m.type() === 'error') errors.push('off console: ' + m.text().split('\n')[0]);
    });
    await page.addInitScript(function () {
      window.__psTrace = [];
      window.__psRafCount = 0;
      var origCtx = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type) {
        var res = null;
        try { res = origCtx.apply(this, arguments); } catch (e) {}
        if (this.className && String(this.className).indexOf('cui-ps') >= 0) {
          window.__psTrace.push({ type: type, ok: !!res, cls: String(this.className) });
        }
        return res;
      };
      var origRaf = window.requestAnimationFrame;
      window.requestAnimationFrame = function (cb) {
        try {
          if (String((new Error()).stack || '').indexOf('canvas-ui.js') >= 0) {
            window.__psRafCount++;
          }
        } catch (e) {}
        return origRaf.call(window, cb);
      };
    });
    const sparkNow = Math.floor(Date.now() / 1000);
    const longSparkSamples = [];
    for (var lsi = 0; lsi < 288; lsi++) {
      var sparkFail = [0, 2, 9, 17, 270].indexOf(lsi) >= 0;
      longSparkSamples.push({
        ts: sparkNow - (288 - lsi) * 300,
        ok: !sparkFail,
        http_status: sparkFail ? 504 : 200
      });
    }
    await page.route('**/api/status/key-history', async function (route) {
      await route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({
          version: 1, generated_at: new Date().toISOString(),
          providers: [{
            module_id: 'chat', module_title: 'Основной диалог',
            provider: 'openai', model: 'gpt-4.1',
            samples: longSparkSamples
          }]
        })
      });
    });
    await page.goto(BASE + '/web/?fault=0#/', { waitUntil: 'networkidle' });
    await page.waitForSelector('.nc-home-hero', { timeout: 15000 });
    await waitDecrypt(page);
    await page.waitForTimeout(1200);
    var spark = await page.evaluate(function () {
      var text = (document.querySelector('.nc-spark-wrap pre') || {}).innerText || '';
      var barLine = text.split('\n').filter(function (line) {
        return line.indexOf('Доступ') >= 0;
      })[0] || '';
      var bars = barLine.match(/[▁▂▃▄▅▆▇█]/g) || [];
      return {
        label: (document.querySelector('.nc-spark-wrap .nc-mono-small') || {}).innerText || '',
        text: text,
        displayedBars: bars.length,
        lowBars: bars.filter(function (b) { return b === '▁'; }).length,
        highBars: bars.filter(function (b) { return b === '█'; }).length
      };
    });
    summary.sparkline = {
      label: spark.label, text: spark.text,
      samplesTotal: 288,
      displayedBars: spark.displayedBars,
      lowBars: spark.lowBars,
      highBars: spark.highBars,
      containsEnglishKeys: /\bkeys\b/.test(spark.label + '\n' + spark.text),
      containsFalseSecondsAgo: /s ago/.test(spark.text),
      containsEnglishHeaders: /\bmin\b|\bmax\b/.test(spark.text),
      truthfulRussianSpan: spark.text.indexOf('2 ч 55 мин назад') >= 0 &&
        spark.text.indexOf('сейчас') >= 0 &&
        spark.label.indexOf('Доступность ключа/провайдера') >= 0 &&
        spark.label.indexOf('шаг 5 мин') >= 0,
      displayedWindowLabel: spark.label.indexOf('на графике 35 из 36 за 2 ч 55 мин') >= 0 &&
        spark.label.indexOf('всего 283 из 288') >= 0 &&
        spark.label.indexOf('23 ч 55 мин') < 0 &&
        spark.text.indexOf('23 ч 55 мин') < 0,
      barsMatchDisplayedWindow: spark.displayedBars === 36 &&
        spark.lowBars === 1 && spark.highBars === 35,
      originalBarsPreserved: /[▁▂▃▄▅▆▇█]/.test(spark.text)
    };
    await page.screenshot({ path: path.join(SHOTS, 'status-spark-1440.png') });
    summary.screenshots.push('status-spark-1440.png');
    await page.locator('.nc-top-quality .cui-ps-trigger').click();
    await page.waitForSelector('.nc-top-quality .cui-ps-option');
    await page.locator('.nc-top-quality .cui-ps-option', { hasText: 'Без анимаций' }).click();
    await page.waitForTimeout(900);
    var offBefore = await page.evaluate(function () {
      return {
        quality: document.querySelector('.app-shell').getAttribute('data-quality'),
        frames: window.NeuralScene.stats().frames,
        scrollOverlays: document.querySelectorAll('.nc-scroll-overlay').length,
        decryptOverlays: document.querySelectorAll('.nc-decrypt-overlay').length,
        vhsOutput: !!document.querySelector('.nc-vhs-output'),
        vhsBoxAnimation: getComputedStyle(document.querySelector('.nc-vhs'), '::after').animationName,
        vhsTrackAnimation: getComputedStyle(document.querySelector('.nc-vhs__track')).animationName,
        vhsVisibility: getComputedStyle(document.querySelector('.nc-vhs')).visibility,
        cssAnimationCount: document.getAnimations().length,
        canvasCount: document.querySelectorAll('canvas').length
      };
    });
    await page.evaluate(function () {
      var m = document.querySelector('.nc-main'); if (m) m.scrollTop = 620;
    });
    await page.waitForTimeout(650);
    await page.evaluate(function () {
      var m = document.querySelector('.nc-main'); if (m) m.scrollTop = 0;
    });
    await page.waitForTimeout(350);
    // interactions remain usable in static mode: scope search/open + close
    await page.locator('.scope-trigger').click();
    await page.waitForSelector('#scope-panel');
    await page.locator('#scope-panel input[type=search]').fill('Тест');
    await page.waitForTimeout(150);
    var staticScopeFiltered = await page.locator('#scope-panel .scope-option').count();
    await page.keyboard.press('Escape');
    await page.waitForTimeout(150);
    var offAfter = await page.evaluate(function () {
      return {
        frames: window.NeuralScene.stats().frames,
        scrollOverlays: document.querySelectorAll('.nc-scroll-overlay').length,
        decryptOverlays: document.querySelectorAll('.nc-decrypt-overlay').length,
        canvasCount: document.querySelectorAll('canvas').length,
        cssAnimationCount: document.getAnimations().length,
        scopePanelClosed: !document.querySelector('#scope-panel')
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'quality-off-1440.png') });
    var psBeforeOffOpen = await page.evaluate(function () {
      return {
        raf: window.__psRafCount,
        trace: window.__psTrace.length,
        anims: document.getAnimations().length
      };
    });
    await page.locator('.nc-top-quality .cui-ps-trigger').click();
    await page.waitForSelector('.nc-top-quality .cui-ps-option');
    await page.waitForTimeout(250);
    var offSelectMenu = await page.evaluate(function (before) {
      var root = document.querySelector('.nc-top-quality');
      var canvas = root.querySelector('.cui-ps-canvas');
      var popup = root.querySelector('.cui-ps-popup');
      var rect = popup.getBoundingClientRect();
      return {
        open: !!root.querySelector('.cui-ps[data-open]'),
        popupVisible: rect.width > 0 && rect.height > 0 &&
          getComputedStyle(popup).opacity !== '0',
        optionCount: root.querySelectorAll('.cui-ps-option').length,
        listboxRole: popup.getAttribute('role'),
        canvasDisplay: getComputedStyle(canvas).display,
        canvasWidth: canvas.width,
        hostDisplay: getComputedStyle(root.querySelector('.cui-ps-host')).display,
        rafDelta: window.__psRafCount - before.raf,
        traceDelta: window.__psTrace.length - before.trace,
        animationCount: document.getAnimations().length
      };
    }, psBeforeOffOpen);
    await page.screenshot({ path: path.join(SHOTS, 'static-select-off-1440.png') });
    await page.locator('.nc-top-quality .cui-ps-option', { hasText: 'Авто' }).first().click();
    await page.waitForTimeout(1600);
    var restoredA = await page.evaluate(function () {
      return {
        quality: document.querySelector('.app-shell').getAttribute('data-quality'),
        frames: window.NeuralScene.stats().frames,
        scrollOverlays: document.querySelectorAll('.nc-scroll-overlay').length,
        vhsOutput: !!document.querySelector('.nc-vhs-output'),
        vhsBoxAnimation: getComputedStyle(document.querySelector('.nc-vhs'), '::after').animationName
      };
    });
    await page.waitForTimeout(900);
    restoredA.framesLater = await page.evaluate(function () {
      return window.NeuralScene.stats().frames;
    });
    await page.screenshot({ path: path.join(SHOTS, 'quality-restored-1440.png') });
    await page.locator('.nc-top-quality .cui-ps-trigger').click();
    await page.waitForSelector('.nc-top-quality .cui-ps-option');
    await page.waitForTimeout(350);
    var restoredSelectOpen = await page.evaluate(function () {
      var root = document.querySelector('.nc-top-quality');
      var canvas = root.querySelector('.cui-ps-canvas');
      return {
        open: !!root.querySelector('.cui-ps[data-open]'),
        canvasDisplay: getComputedStyle(canvas).display,
        canvasWidth: canvas.width,
        hostDisplay: getComputedStyle(root.querySelector('.cui-ps-host')).display,
        webgl2Traced: window.__psTrace.some(function (x) {
          return x.type === 'webgl2' && x.ok;
        })
      };
    });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
    summary.staticMode = {
      offBefore: offBefore, offAfter: offAfter, staticScopeFiltered: staticScopeFiltered,
      offSelectMenu: offSelectMenu, restoredSelectOpen: restoredSelectOpen,
      frameDeltaWhileOffAndScrolling: offAfter.frames - offBefore.frames,
      canvasCountDelta: offAfter.canvasCount - offBefore.canvasCount,
      restored: restoredA,
      framesResumedAfterRestore: restoredA.framesLater > restoredA.frames,
      staticSelectMenuOk: offSelectMenu.open && offSelectMenu.popupVisible &&
        offSelectMenu.optionCount >= 2 && offSelectMenu.listboxRole === 'listbox' &&
        offSelectMenu.canvasDisplay === 'none' && offSelectMenu.rafDelta === 0 &&
        offSelectMenu.traceDelta === 0 && offSelectMenu.animationCount === 0,
      restoredSelectAnimated: restoredSelectOpen.open &&
        restoredSelectOpen.canvasDisplay === 'block' && restoredSelectOpen.canvasWidth > 0 &&
        restoredSelectOpen.hostDisplay === 'block' && restoredSelectOpen.webgl2Traced,
      ok: offBefore.quality === 'off' && offBefore.scrollOverlays === 0 &&
        offBefore.decryptOverlays === 0 && !offBefore.vhsOutput &&
        offBefore.vhsBoxAnimation === 'none' && offBefore.vhsTrackAnimation === 'none' &&
        offBefore.vhsVisibility === 'hidden' && offBefore.cssAnimationCount === 0 &&
        offAfter.frames === offBefore.frames && offAfter.scrollOverlays === 0 &&
        offAfter.decryptOverlays === 0 && offAfter.canvasCount === offBefore.canvasCount &&
        offAfter.cssAnimationCount === 0 && offAfter.scopePanelClosed && staticScopeFiltered >= 1 &&
        restoredA.quality === 'auto' && restoredA.scrollOverlays >= 1 &&
        restoredA.vhsOutput && restoredA.vhsBoxAnimation !== 'none' &&
        restoredA.framesLater > restoredA.frames
    };
    summary.screenshots.push('quality-off-1440.png', 'static-select-off-1440.png',
      'quality-restored-1440.png');
    await context.close();
  }

  // ── 1c. /api/status error/stale/unknown honesty + Refresh recovery ──────
  {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    var localErrors = [];
    page.on('pageerror', function (e) { localErrors.push('pageerror: ' + e.message); });
    page.on('console', function (m) {
      if (m.type() === 'error' && m.text().indexOf('503') < 0) {
        localErrors.push('console: ' + m.text().split('\n')[0]);
      }
    });
    var fail503 = true;
    await page.route('**/api/status', async function (route) {
      if (fail503) {
        await route.fulfill({
          status: 503, contentType: 'application/json',
          body: JSON.stringify({ detail: 'status unavailable' })
        });
      } else {
        await route.continue();
      }
    });
    await page.goto(BASE + '/web/?fault=0#/', { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('.nc-status-line', { timeout: 15000 });
    await page.waitForTimeout(1500);
    var firstLoad503 = await page.evaluate(function () {
      var line = document.querySelector('.nc-status-line');
      var bar = document.querySelector('.nc-statusbar [data-problem]');
      var btn = document.querySelector('.nc-home-summary .nc-btn');
      return {
        statusLineText: line ? line.innerText : '',
        statusLineState: line ? line.getAttribute('data-state') : null,
        frameState: (document.querySelector('.nc-page-frame') || {}).dataset ? document.querySelector('.nc-page-frame').dataset.state : null,
        statusbarProblem: bar ? bar.getAttribute('data-problem') : null,
        statusbarState: bar ? bar.getAttribute('data-state') : null,
        statusbarAria: bar ? bar.getAttribute('aria-label') : '',
        problemText: (document.querySelector('.nc-problem') || {}).innerText || '',
        refreshDisabled: btn ? btn.disabled : null,
        kpiCount: document.querySelectorAll('.nc-kpi').length
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'status-error-503-1440.png') });
    fail503 = false;
    await page.locator('.nc-home-summary .nc-btn').click();
    await page.waitForFunction(function () {
      var l = document.querySelector('.nc-status-line');
      return l && l.getAttribute('data-state') === 'ok';
    }, null, { timeout: 10000 });
    await page.waitForTimeout(500);
    var recovered = await page.evaluate(function () {
      var line = document.querySelector('.nc-status-line');
      var bar = document.querySelector('.nc-statusbar [data-problem]');
      return {
        statusLineState: line ? line.getAttribute('data-state') : null,
        frameState: document.querySelector('.nc-page-frame').dataset.state,
        statusbarProblem: bar ? bar.getAttribute('data-problem') : null,
        kpiCount: document.querySelectorAll('.nc-kpi').length
      };
    });
    fail503 = true;
    await page.locator('.nc-home-summary .nc-btn').click();
    await page.waitForFunction(function () {
      var l = document.querySelector('.nc-status-line');
      return l && l.getAttribute('data-state') !== 'ok';
    }, null, { timeout: 10000 });
    await page.waitForTimeout(500);
    var staleAfterSuccess = await page.evaluate(function () {
      var line = document.querySelector('.nc-status-line');
      var bar = document.querySelector('.nc-statusbar [data-problem]');
      return {
        statusLineText: line ? line.innerText : '',
        statusLineState: line ? line.getAttribute('data-state') : null,
        frameState: document.querySelector('.nc-page-frame').dataset.state,
        statusbarProblem: bar ? bar.getAttribute('data-problem') : null,
        statusbarState: bar ? bar.getAttribute('data-state') : null,
        statusbarAria: bar ? bar.getAttribute('aria-label') : '',
        problemText: (document.querySelector('.nc-problem') || {}).innerText || '',
        staleNote: (document.querySelector('.nc-stale-note') || {}).innerText || '',
        kpiCount: document.querySelectorAll('.nc-kpi').length
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'status-stale-1440.png') });
    fail503 = false;
    await page.locator('.nc-home-summary .nc-btn').click();
    await page.waitForFunction(function () {
      var l = document.querySelector('.nc-status-line');
      return l && l.getAttribute('data-state') === 'ok';
    }, null, { timeout: 10000 });
    await page.waitForTimeout(400);
    var recoveredAgain = await page.evaluate(function () {
      var line = document.querySelector('.nc-status-line');
      var bar = document.querySelector('.nc-statusbar [data-problem]');
      return {
        statusLineState: line ? line.getAttribute('data-state') : null,
        frameState: document.querySelector('.nc-page-frame').dataset.state,
        statusbarProblem: bar ? bar.getAttribute('data-problem') : null
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'status-recovered-1440.png') });
    summary.statusFault = {
      firstLoad503: firstLoad503, recovered: recovered,
      staleAfterSuccess: staleAfterSuccess, recoveredAgain: recoveredAgain,
      errors: localErrors,
      ok: firstLoad503.statusLineState !== 'ok' && firstLoad503.frameState !== 'normal' &&
        firstLoad503.statusbarProblem === '1' && firstLoad503.refreshDisabled === false &&
        /Статус недоступен/.test(firstLoad503.statusLineText) &&
        recovered.statusLineState === 'ok' && recovered.frameState === 'normal' &&
        recovered.statusbarProblem === '0' && recovered.kpiCount === 4 &&
        staleAfterSuccess.statusLineState !== 'ok' && staleAfterSuccess.frameState !== 'normal' &&
        staleAfterSuccess.statusbarProblem === '1' && staleAfterSuccess.kpiCount === 4 &&
        /устарел/i.test(staleAfterSuccess.statusLineText) &&
        /последние подтверждённые данные/i.test(staleAfterSuccess.statusLineText) &&
        staleAfterSuccess.statusbarAria.length > 0 &&
        recoveredAgain.statusLineState === 'ok' && recoveredAgain.frameState === 'normal' &&
        recoveredAgain.statusbarProblem === '0' && localErrors.length === 0
    };
    summary.screenshots.push('status-error-503-1440.png', 'status-stale-1440.png',
      'status-recovered-1440.png');
    await context.close();
  }

  // ── 1d. Shared ASCII controls, ParticleSelect on real selectors, scope ──
  {
    await resetFixture();
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    var localErrors = [];
    page.on('pageerror', function (e) { localErrors.push('pageerror: ' + e.message); });
    page.on('console', function (m) {
      if (m.type() === 'error') localErrors.push('console: ' + m.text().split('\n')[0]);
    });
    await page.addInitScript(function () {
      window.__psTrace = [];
      var orig = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type) {
        var res = null;
        try { res = orig.apply(this, arguments); } catch (e) {}
        if (this.className && String(this.className).indexOf('cui-ps') >= 0) {
          window.__psTrace.push({ type: type, ok: !!res, cls: String(this.className) });
        }
        return res;
      };
    });
    const modelRoutingFixture = {
      text_routing: { slots: [] },
      connections: [
        { id: 'conn-1', name: 'Свой резерв', provider: 'openai',
          model: 'gpt-4.1-mini', base_url: 'https://model.example/v1',
          has_key: true, key_last4: '1234', in_use_by: ['factcheck.analysis'] }
      ],
      text_tasks: [
        { id: 'factcheck.analysis', label: 'Проверка фактов',
          description: 'Проверка утверждений по источникам', group: 'Проверка и качество',
          role: 'service', source: 'inherited', supports_reserve: true, reserve_reason: '',
          choices: [
            { id: 'service.primary', label: 'Основная модель',
              provider: 'openai', model: 'gpt-4.1', base_url: '' }
          ],
          assignment: null,
          chain: [{ provider: 'openai', model: 'gpt-4.1' }] }
      ]
    };
    await page.route('**/api/model-routing', async function (route) {
      await route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify(modelRoutingFixture)
      });
    });
    await page.goto(BASE + '/web/?fault=0#/', { waitUntil: 'networkidle' });
    await page.waitForSelector('.app-shell', { timeout: 15000 });
    await page.waitForTimeout(1000);
    // scope selector keeps search/avatars and triggers original ParticleSelect shell
    await page.locator('.scope-trigger').click();
    await page.waitForSelector('#scope-panel');
    await page.waitForTimeout(220);
    var scopeOpen = await page.evaluate(function () {
      var effectCanvas = document.querySelector('.nc-scope-select-effect .cui-ps-canvas');
      return {
        panelOptions: document.querySelectorAll('#scope-panel .scope-option').length,
        hasSearch: !!document.querySelector('#scope-panel input[type=search]'),
        avatarOrInitialCount: document.querySelectorAll('#scope-panel .scope-option img, #scope-panel .scope-option .scope-initial').length,
        effectOpen: !!document.querySelector('.nc-scope-select-effect .cui-ps[data-open]'),
        canvasShown: effectCanvas ? (getComputedStyle(effectCanvas).display === 'block' && effectCanvas.width > 0) : false,
        webgl2Acquired: window.__psTrace.some(function (x) { return x.type === 'webgl2' && x.ok; })
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'scope-particle-open-1440.png') });
    await page.locator('#scope-panel input[type=search]').fill('Тест');
    await page.waitForTimeout(150);
    var scopeFiltered = await page.locator('#scope-panel .scope-option').count();
    await page.locator('#scope-panel .scope-option', { hasText: 'Тестовая' }).click();
    await page.waitForFunction(function () {
      return (document.querySelector('.scope-trigger') || {}).innerText.indexOf('Тестовая') >= 0;
    }, null, { timeout: 5000 });
    await page.waitForTimeout(500);
    var scopeSelected = await page.evaluate(function () {
      return {
        trigger: (document.querySelector('.scope-trigger') || {}).innerText || '',
        activeChatStored: localStorage.getItem('adminbot.active_chat_id'),
        panelClosed: !document.querySelector('#scope-panel')
      };
    });
    // shop moderation editor: pixel controls + ParticleSelect selection -> real POST
    await page.locator('[data-shop-entry]').click();
    await page.waitForSelector('[data-shop-products]', { timeout: 10000 });
    await page.locator('[data-shop-admin-open]').click();
    await page.waitForSelector('[data-shop-admin-product]', { timeout: 10000 });
    await page.locator('[data-shop-admin-product="personality"] [data-shop-admin-open-editor]').click();
    await page.waitForFunction(function () {
      var e = document.querySelector('[data-shop-admin-editor]');
      return e && !e.querySelector('[data-shop-admin-skeleton]') && e.querySelector('[data-shop-admin-method-price="immediate"]');
    }, null, { timeout: 10000 });
    await page.waitForTimeout(500);
    var personalityControls = await page.evaluate(function () {
      var e = document.querySelector('[data-shop-admin-editor]');
      var cbs = Array.from(e.querySelectorAll('input[type=checkbox]')).filter(function (i) {
        return getComputedStyle(i).opacity !== '0' && !i.classList.contains('sr-only');
      });
      var tracks = Array.from(e.querySelectorAll('.shop-switch__track'));
      var trackAfter = tracks[0] ? getComputedStyle(tracks[0], '::after') : null;
      return {
        visibleCheckboxes: cbs.length,
        badNativeCheckboxes: cbs.filter(function (i) {
          var cs = getComputedStyle(i);
          return cs.appearance !== 'none' || cs.borderRadius !== '0px';
        }).length,
        checkedSvgCount: cbs.filter(function (i) {
          return i.checked && getComputedStyle(i).backgroundImage.indexOf('data:image/svg+xml') >= 0;
        }).length,
        switchTrackRadius: tracks[0] ? getComputedStyle(tracks[0]).borderRadius : null,
        switchThumbRadius: trackAfter ? trackAfter.borderRadius : null
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'shop-editor-1440.png') });
    await page.locator('[data-shop-admin-cancel]').click().catch(function () {});
    await page.waitForTimeout(300);
    await page.locator('[data-shop-admin-product="moderation"] [data-shop-admin-open-editor]').click();
    await page.waitForFunction(function () {
      var e = document.querySelector('[data-shop-admin-editor]');
      return e && !e.querySelector('[data-shop-admin-skeleton]') && e.querySelector('[data-shop-admin-long-action="mute"]');
    }, null, { timeout: 10000 });
    await page.waitForTimeout(700);
    var moderationControls = await page.evaluate(function () {
      var e = document.querySelector('[data-shop-admin-editor]');
      var vis = function (el) {
        var r = el.getBoundingClientRect();
        return r.width > 2 && r.height > 2;
      };
      var logicalVis = function (s) {
        if (s.classList.contains('nc-native-select-hidden')) {
          var root = s.nextElementSibling;
          if (!root || !root.classList.contains('nc-native-select-root')) return false;
          var rr = root.getBoundingClientRect();
          return rr.width > 2 && rr.height > 2 && getComputedStyle(root).display !== 'none';
        }
        return vis(s);
      };
      var selects = Array.from(e.querySelectorAll('select')).filter(logicalVis);
      var roots = Array.from(document.querySelectorAll('.nc-native-select-root')).filter(vis);
      var cbs = Array.from(e.querySelectorAll('input[type=checkbox]')).filter(function (i) {
        return vis(i) && !i.classList.contains('sr-only') && getComputedStyle(i).opacity !== '0';
      });
      return {
        visibleSelects: selects.length,
        enhancedSelects: selects.filter(function (s) {
          return s.classList.contains('nc-native-select-hidden');
        }).length,
        visibleParticleRoots: roots.length,
        badNativeCheckboxes: cbs.filter(function (i) {
          var cs = getComputedStyle(i);
          return cs.appearance !== 'none' || cs.borderRadius !== '0px';
        }).length,
        checkedSvgCount: cbs.filter(function (i) {
          return i.checked && getComputedStyle(i).backgroundImage.indexOf('data:image/svg+xml') >= 0;
        }).length,
        rootPointerEvents: roots[0] ? getComputedStyle(roots[0]).pointerEvents : null,
        triggerPointerEvents: roots[0] ? getComputedStyle(roots[0].querySelector('.cui-ps-trigger')).pointerEvents : null
      };
    });
    // open the moderation editor long-action mute ParticleSelect trigger
    var firstTrigger = page.locator(
      '[data-shop-admin-editor] [data-shop-admin-long-mode="mute"] + .nc-native-select-root .cui-ps-trigger'
    ).first();
    await firstTrigger.click();
    await page.waitForTimeout(300);
    var mainSelectOpen = await page.evaluate(function () {
      var root = Array.from(document.querySelectorAll('.nc-native-select-root')).find(function (r) {
        return r.querySelector('.cui-ps[data-open]');
      });
      if (!root) return { open: false };
      var canvas = root.querySelector('.cui-ps-canvas');
      return {
        open: true,
        optionCount: root.querySelectorAll('.cui-ps-option').length,
        listboxRole: (root.querySelector('.cui-ps-popup') || {}).getAttribute ? root.querySelector('.cui-ps-popup').getAttribute('role') : null,
        canvasShown: !!canvas && getComputedStyle(canvas).display === 'block' && canvas.width > 0,
        webgl2Acquired: window.__psTrace.some(function (x) { return x.type === 'webgl2' && x.ok; })
      };
    });
    await page.locator('.nc-native-select-root .cui-ps-option', { hasText: /^Бесплатно$/ }).first().click().catch(async function () {
      await page.evaluate(function () {
        var root = Array.from(document.querySelectorAll('.nc-native-select-root')).find(function (r) {
          return r.querySelector('.cui-ps[data-open]');
        });
        var opt = root && Array.from(root.querySelectorAll('.cui-ps-option')).find(function (o) {
          return o.innerText.trim() === 'Бесплатно';
        });
        if (opt) opt.click();
      });
    });
    await page.waitForTimeout(450);
    // make third moderation tariff indefinite via its real ParticleSelect selector
    await page.evaluate(function () {
      var row = document.querySelector('[data-shop-tier-row="t-forever"]');
      if (row) row.scrollIntoView({ block: 'center' });
    });
    await page.waitForTimeout(350);
    // Fixture defaults can already be indefinite; switch to finite first so
    // the following real pick produces a genuine pricing change in the POST.
    var tForeverCurrent = await page.locator(
      '[data-shop-tier-row="t-forever"] [data-shop-tier-duration-mode]'
    ).inputValue();
    if (tForeverCurrent === 'indefinite') {
      await page.locator(
        '[data-shop-tier-row="t-forever"] [data-shop-tier-duration-mode] + .nc-native-select-root .cui-ps-trigger'
      ).click();
      await page.waitForFunction(function () {
        return !!document.querySelector('[data-shop-tier-row="t-forever"] .nc-native-select-root .cui-ps[data-open]');
      }, null, { timeout: 5000 });
      await page.waitForTimeout(250);
      await page.evaluate(function () {
        var sel = document.querySelector('[data-shop-tier-row="t-forever"] [data-shop-tier-duration-mode]');
        var root = sel && sel.nextElementSibling;
        var opt = root && Array.from(root.querySelectorAll('.cui-ps-option')).find(function (o) {
          return o.innerText.trim() === 'Конечный срок';
        });
        if (opt) opt.click();
      });
      await page.waitForTimeout(350);
      await page.evaluate(function () {
        var row = document.querySelector('[data-shop-tier-row="t-forever"]');
        if (row) row.scrollIntoView({ block: 'center' });
      });
      await page.waitForTimeout(250);
    }
    var tForeverRect = await page.evaluate(function () {
      var s = document.querySelector('[data-shop-tier-row="t-forever"] [data-shop-tier-duration-mode]');
      var root = s && s.nextElementSibling &&
        s.nextElementSibling.classList.contains('nc-native-select-root')
        ? s.nextElementSibling : null;
      var r = (root || s).getBoundingClientRect();
      return { left: r.left, top: r.top, width: r.width, height: r.height };
    });
    await page.mouse.click(tForeverRect.left + tForeverRect.width / 2,
      tForeverRect.top + tForeverRect.height / 2);
    await page.waitForTimeout(350);
    await page.evaluate(function (rect) {
      var root = Array.from(document.querySelectorAll('.nc-native-select-root')).find(function (r) {
        var rr = r.getBoundingClientRect();
        return Math.abs(rr.left - rect.left) < 3 && Math.abs(rr.top - rect.top) < 3;
      });
      var opt = root && Array.from(root.querySelectorAll('.cui-ps-option')).find(function (o) {
        return o.innerText.trim() === 'Бессрочно';
      });
      if (opt) opt.click();
    }, tForeverRect);
    await page.waitForTimeout(450);
    var editState = await page.evaluate(function () {
      var mute = document.querySelector('[data-shop-admin-long-mode="mute"]');
      var forever = document.querySelector('[data-shop-tier-row="t-forever"] [data-shop-tier-duration-mode]');
      return {
        muteMode: mute ? mute.value : null,
        foreverMode: forever ? forever.value : null,
        draftMute: (window.__adminbotVm.shopAdminDraft.longActions || []).find(function (a) {
          return a.key === 'mute';
        }).mode
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'shop-moderation-editor-1440.png') });
    var savePost = null;
    page.on('request', function (r) {
      if (r.method() === 'POST' && r.url().indexOf('/api/shop/admin/catalog/moderation') >= 0) {
        savePost = { url: r.url(), body: JSON.parse(r.postData() || '{}') };
      }
    });
    await page.locator('[data-shop-admin-save]').click();
    await page.waitForTimeout(1500);
    var mutePayload = savePost && savePost.body && savePost.body.action_pricing &&
      savePost.body.action_pricing.mute && savePost.body.action_pricing.mute.mode;
    var foreverPayload = savePost && savePost.body && savePost.body.pricing &&
      Array.isArray(savePost.body.pricing.tiers) &&
      (savePost.body.pricing.tiers.find(function (t) { return t.id === 't-forever'; }) || {}).indefinite;
    await page.screenshot({ path: path.join(SHOTS, 'shop-moderation-saved-1440.png') });
    // filter select on oversight (auto-enhanced dynamic route)
    await page.goto(BASE + '/web/?fault=0#/oversight', { waitUntil: 'networkidle' });
    await page.waitForSelector('.app-shell', { timeout: 15000 });
    await page.waitForTimeout(1200);
    var filterSelect = await page.evaluate(function () {
      var logicalVis = function (s) {
        if (s.classList.contains('nc-native-select-hidden')) {
          var root = s.nextElementSibling;
          if (!root || !root.classList.contains('nc-native-select-root')) return false;
          var rr = root.getBoundingClientRect();
          return rr.width > 2 && rr.height > 2 && getComputedStyle(root).display !== 'none';
        }
        var r = s.getBoundingClientRect();
        return r.width > 2 && r.height > 2;
      };
      var selects = Array.from(document.querySelectorAll('select')).filter(logicalVis);
      var roots = Array.from(document.querySelectorAll('.nc-native-select-root')).filter(function (r) {
        var rect = r.getBoundingClientRect();
        return rect.width > 2 && rect.height > 2 && getComputedStyle(r).display !== 'none';
      });
      return {
        visibleSelects: selects.length,
        enhanced: selects.filter(function (s) { return s.classList.contains('nc-native-select-hidden'); }).length,
        visibleParticleRoots: roots.length
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'oversight-filters-1440.png') });
    // model/provider selection: representative routing snapshot renders the
    // real task editor with native selects/radios enhanced by the shared adapter.
    await page.goto(BASE + '/web/?fault=0#/ai/llm', { waitUntil: 'networkidle' });
    await page.waitForSelector('.app-shell', { timeout: 15000 });
    await page.waitForSelector('[data-model-task-edit]', { timeout: 10000 });
    await page.waitForTimeout(500);
    await page.locator('[data-model-task-edit]').first().click();
    await page.waitForSelector('[data-model-task-editor]', { timeout: 5000 });
    await page.waitForTimeout(500);
    var modelRadios = await page.evaluate(function () {
      var radios = Array.from(document.querySelectorAll('[data-model-task-editor] input[type=radio]'));
      return radios.map(function (i) {
        var cs = getComputedStyle(i);
        return {
          value: i.value, checked: i.checked, appearance: cs.appearance,
          borderRadius: cs.borderRadius,
          checkedSvg: i.checked ? getComputedStyle(i).backgroundImage.indexOf('data:image/svg+xml') >= 0 : null
        };
      });
    });
    // switch to own model mode -> model/provider selects appear
    await page.locator('[data-model-task-editor] input[type=radio]').last().check({ force: true });
    await page.waitForTimeout(350);
    var modelControls = await page.evaluate(function () {
      var drawer = document.querySelector('[data-model-task-editor]');
      var logicalVis = function (s) {
        if (s.classList.contains('nc-native-select-hidden')) {
          var root = s.nextElementSibling;
          if (!root || !root.classList.contains('nc-native-select-root')) return false;
          var rr = root.getBoundingClientRect();
          return rr.width > 2 && rr.height > 2 && getComputedStyle(root).display !== 'none';
        }
        var r = s.getBoundingClientRect();
        return r.width > 2 && r.height > 2;
      };
      var selects = Array.from(drawer.querySelectorAll('select')).filter(logicalVis);
      var roots = Array.from(document.querySelectorAll('.nc-native-select-root')).filter(function (r) {
        var rr = r.getBoundingClientRect();
        return rr.width > 2 && rr.height > 2 && getComputedStyle(r).display !== 'none';
      });
      const primarySel = drawer.querySelector('[data-model-task-primary]');
      const primaryRoot = primarySel && primarySel.nextElementSibling;
      const primaryTrigger = primaryRoot && primaryRoot.querySelector('.cui-ps-trigger');
      const trigger = primaryTrigger;
      return {
        visibleSelects: selects.length,
        enhanced: selects.filter(function (s) { return s.classList.contains('nc-native-select-hidden'); }).length,
        visibleParticleRoots: roots.length,
        primaryRootInDialog: !!(primaryRoot && drawer.contains(primaryRoot)),
        primaryRootAfterSelect: !!(primaryRoot && primarySel.nextElementSibling === primaryRoot),
        triggerInDialog: !!(trigger && drawer.contains(trigger)),
        triggerRole: trigger ? trigger.getAttribute('role') : null,
        triggerHasPopup: trigger ? trigger.getAttribute('aria-haspopup') : null,
        triggerControls: trigger ? trigger.getAttribute('aria-controls') : null,
        triggerExpanded: trigger ? trigger.getAttribute('aria-expanded') : null,
        triggerAccessibleName: trigger ? (trigger.getAttribute('aria-labelledby') ||
          trigger.getAttribute('aria-label') || '') : null,
        nativeSelectAriaHidden: primarySel ? primarySel.getAttribute('aria-hidden') : null,
        nativeSelectTabindex: primarySel ? primarySel.getAttribute('tabindex') : null
      };
    });

    // Label click must focus the visible combobox, not the hidden native select.
    await page.locator('[data-model-task-editor] label.model-task-drawer__field')
      .filter({ has: page.locator('[data-model-task-primary]') })
      .locator('span').first().click();
    var labelFocus = await page.evaluate(function () {
      var sel = document.querySelector('[data-model-task-primary]');
      var root = sel && sel.nextElementSibling;
      var trigger = root && root.querySelector('.cui-ps-trigger');
      var active = document.activeElement;
      return {
        activeIsVisibleTrigger: active === trigger,
        activeIsNativeSelect: active === sel,
        activeTag: active ? active.tagName : null,
        activeRole: active ? active.getAttribute('role') : null
      };
    });

    // Tab/Shift+Tab order inside the dialog follows natural DOM order.
    await page.locator('[data-model-task-editor] input[type=radio]').last().focus();
    await page.keyboard.press('Tab');
    var tabAfterFirst = await page.evaluate(function () {
      var a = document.activeElement;
      var root = a && a.closest ? a.closest('.nc-native-select-root') : null;
      var sel = root ? root.previousElementSibling : null;
      return {
        inDialog: !!(a && a.closest && a.closest('[data-model-task-editor]')),
        role: a ? a.getAttribute('role') : null,
        className: a ? String(a.className || '') : '',
        associated: sel && sel.getAttribute('data-model-task-primary') !== null ? 'primary' :
          (sel && sel.getAttribute('data-model-task-reserve') !== null ? 'reserve' : null)
      };
    });
    await page.keyboard.press('Tab');
    var tabAfterSecond = await page.evaluate(function () {
      var a = document.activeElement;
      var root = a && a.closest ? a.closest('.nc-native-select-root') : null;
      var sel = root ? root.previousElementSibling : null;
      return {
        inDialog: !!(a && a.closest && a.closest('[data-model-task-editor]')),
        role: a ? a.getAttribute('role') : null,
        className: a ? String(a.className || '') : '',
        associated: sel && sel.getAttribute('data-model-task-primary') !== null ? 'primary' :
          (sel && sel.getAttribute('data-model-task-reserve') !== null ? 'reserve' : null)
      };
    });
    await page.keyboard.press('Shift+Tab');
    var shiftTabBack = await page.evaluate(function () {
      var a = document.activeElement;
      var root = a && a.closest ? a.closest('.nc-native-select-root') : null;
      var sel = root ? root.previousElementSibling : null;
      return {
        inDialog: !!(a && a.closest && a.closest('[data-model-task-editor]')),
        role: a ? a.getAttribute('role') : null,
        associated: sel && sel.getAttribute('data-model-task-primary') !== null ? 'primary' :
          (sel && sel.getAttribute('data-model-task-reserve') !== null ? 'reserve' : null)
      };
    });
    var focusOrder = { labelFocus: labelFocus, tab1: tabAfterFirst, tab2: tabAfterSecond, shiftTab: shiftTabBack };

    await page.locator('[data-model-task-primary] + .nc-native-select-root .cui-ps-trigger').first().click();
    await page.waitForTimeout(280);
    var modelSelectOpen = await page.evaluate(function () {
      var root = Array.from(document.querySelectorAll('.nc-native-select-root')).find(function (r) {
        return r.querySelector('.cui-ps[data-open]');
      });
      if (!root) return { open: false };
      return {
        open: true,
        options: Array.from(root.querySelectorAll('.cui-ps-option')).map(function (o) {
          return o.innerText.trim();
        }),
        groups: Array.from(root.querySelectorAll('.cui-ps-group')).map(function (g) {
          return {
            role: g.getAttribute('role'),
            label: g.getAttribute('aria-label'),
            heading: (g.querySelector('.cui-ps-group-label') || {}).textContent || '',
            headingVisible: !!(g.querySelector('.cui-ps-group-label') &&
              g.querySelector('.cui-ps-group-label').getBoundingClientRect().height > 0),
            options: Array.from(g.querySelectorAll('.cui-ps-option')).map(function (o) {
              return o.innerText.trim();
            })
          };
        }),
        canvasShown: getComputedStyle(root.querySelector('.cui-ps-canvas')).display === 'block'
      };
    });
    await page.screenshot({ path: path.join(SHOTS, 'model-task-select-groups-1440.png') });
    await page.evaluate(function () {
      var root = Array.from(document.querySelectorAll('.nc-native-select-root')).find(function (r) {
        return r.querySelector('.cui-ps[data-open]');
      });
      var opt = root && Array.from(root.querySelectorAll('.cui-ps-option')).find(function (o) {
        return o.innerText.indexOf('gpt-4.1-mini') >= 0;
      });
      if (opt) opt.click();
    });
    await page.waitForTimeout(450);
    var modelSelected = await page.evaluate(function () {
      var sel = document.querySelector('[data-model-task-primary]');
      var d = window.__adminbotVm && window.__adminbotVm.modelTaskDraft;
      return { selectValue: sel ? sel.value : null, draftPrimary: d ? d.primary : null };
    });
    var programmaticSync = await page.evaluate(function () {
      var sel = document.querySelector('[data-model-task-primary]');
      var root = sel && sel.nextElementSibling;
      var trigger = root && root.querySelector('.cui-ps-trigger');
      var current = root && root.querySelector('[data-current]');
      var service = Array.from(sel.options).find(function (o) { return o.value === 'service.primary'; });
      var conn = Array.from(sel.options).find(function (o) { return o.value === 'connection:conn-1'; });
      var steps = [];
      if (service) {
        sel.value = service.value;
        steps.push({
          step: 'value',
          nativeValue: sel.value,
          triggerText: trigger ? trigger.innerText.trim() : '',
          currentText: current ? current.textContent : ''
        });
      }
      if (conn) {
        sel.selectedIndex = conn.index;
        steps.push({
          step: 'selectedIndex',
          nativeValue: sel.value,
          triggerText: trigger ? trigger.innerText.trim() : '',
          currentText: current ? current.textContent : ''
        });
      }
      if (service) {
        service.selected = true;
        steps.push({
          step: 'optionSelected',
          nativeValue: sel.value,
          triggerText: trigger ? trigger.innerText.trim() : '',
          currentText: current ? current.textContent : ''
        });
      }
      if (conn) {
        sel.selectedIndex = conn.index;
      }
      return steps;
    });
    await page.screenshot({ path: path.join(SHOTS, 'model-task-editor-1440.png') });
    summary.formsAndSelects = {
      scopeOpen: scopeOpen, scopeFiltered: scopeFiltered, scopeSelected: scopeSelected,
      personalityControls: personalityControls, moderationControls: moderationControls,
      mainSelectOpen: mainSelectOpen, editState: editState,
      savePost: savePost ? { url: savePost.url, action_pricing: savePost.body.action_pricing,
        tiers: savePost.body.pricing && savePost.body.pricing.tiers } : null,
      filterSelect: filterSelect,
      modelRadios: modelRadios, modelControls: modelControls,
      modelFocusOrder: focusOrder, modelSelectOpen: modelSelectOpen,
      modelSelected: modelSelected, programmaticSync: programmaticSync,
      errors: localErrors,
      ok: scopeOpen.panelOptions >= 2 && scopeOpen.hasSearch &&
        scopeOpen.avatarOrInitialCount >= 2 && scopeOpen.effectOpen && scopeOpen.canvasShown &&
        scopeOpen.webgl2Acquired && scopeFiltered >= 1 &&
        scopeSelected.trigger.indexOf('Тестовая') >= 0 && scopeSelected.panelClosed &&
        personalityControls.badNativeCheckboxes === 0 &&
        personalityControls.checkedSvgCount >= 1 &&
        personalityControls.switchTrackRadius === '0px' &&
        personalityControls.switchThumbRadius === '0px' &&
        moderationControls.visibleSelects >= 1 &&
        moderationControls.enhancedSelects === moderationControls.visibleSelects &&
        moderationControls.visibleParticleRoots >= 1 &&
        moderationControls.badNativeCheckboxes === 0 &&
        moderationControls.checkedSvgCount >= 1 &&
        moderationControls.rootPointerEvents === 'none' &&
        moderationControls.triggerPointerEvents === 'auto' &&
        mainSelectOpen.open && mainSelectOpen.optionCount >= 3 &&
        mainSelectOpen.listboxRole === 'listbox' && mainSelectOpen.canvasShown &&
        mainSelectOpen.webgl2Acquired &&
        editState.muteMode === 'free' && editState.draftMute === 'free' &&
        editState.foreverMode === 'indefinite' &&
        mutePayload === 'free' && foreverPayload === true &&
        filterSelect.visibleSelects >= 1 &&
        filterSelect.enhanced === filterSelect.visibleSelects &&
        filterSelect.visibleParticleRoots >= 1 &&
        modelRadios.length === 2 &&
        modelRadios.every(function (r) {
          return r.appearance === 'none' && r.borderRadius === '0px' &&
            (!r.checked || r.checkedSvg);
        }) &&
        modelControls.visibleSelects >= 1 &&
        modelControls.enhanced === modelControls.visibleSelects &&
        modelControls.visibleParticleRoots >= 1 &&
        modelSelectOpen.open && modelSelectOpen.canvasShown &&
        modelSelectOpen.options.some(function (o) { return o.indexOf('gpt-4.1-mini') >= 0; }) &&
        modelControls.primaryRootInDialog && modelControls.primaryRootAfterSelect &&
        modelControls.triggerInDialog && modelControls.triggerRole === 'combobox' &&
        modelControls.triggerHasPopup === 'listbox' && !!modelControls.triggerControls &&
        modelControls.triggerExpanded === 'false' &&
        !!modelControls.triggerAccessibleName &&
        modelControls.nativeSelectAriaHidden === 'true' &&
        modelControls.nativeSelectTabindex === '-1' &&
        focusOrder.labelFocus.activeIsVisibleTrigger &&
        !focusOrder.labelFocus.activeIsNativeSelect &&
        focusOrder.labelFocus.activeRole === 'combobox' &&
        focusOrder.tab1.inDialog && focusOrder.tab1.role === 'combobox' &&
        focusOrder.tab1.associated === 'primary' &&
        focusOrder.tab2.inDialog && focusOrder.tab2.role === 'combobox' &&
        focusOrder.tab2.associated === 'reserve' &&
        focusOrder.shiftTab.inDialog && focusOrder.shiftTab.role === 'combobox' &&
        focusOrder.shiftTab.associated === 'primary' &&
        modelSelectOpen.groups.length === 2 &&
        modelSelectOpen.groups[0].role === 'group' &&
        modelSelectOpen.groups[0].heading === 'Модели и группы' &&
        modelSelectOpen.groups[0].headingVisible &&
        modelSelectOpen.groups[0].options.some(function (o) { return o.indexOf('gpt-4.1') >= 0; }) &&
        modelSelectOpen.groups[1].role === 'group' &&
        modelSelectOpen.groups[1].heading === 'Дополнительные подключения' &&
        modelSelectOpen.groups[1].headingVisible &&
        modelSelectOpen.groups[1].options.some(function (o) { return o.indexOf('gpt-4.1-mini') >= 0; }) &&
        modelSelected.selectValue === 'connection:conn-1' &&
        modelSelected.draftPrimary === 'connection:conn-1' &&
        programmaticSync.length === 3 &&
        programmaticSync[0].step === 'value' &&
        programmaticSync[0].nativeValue === 'service.primary' &&
        programmaticSync[0].triggerText.indexOf('gpt-4.1') >= 0 &&
        programmaticSync[1].step === 'selectedIndex' &&
        programmaticSync[1].nativeValue === 'connection:conn-1' &&
        programmaticSync[1].triggerText.indexOf('gpt-4.1-mini') >= 0 &&
        programmaticSync[2].step === 'optionSelected' &&
        programmaticSync[2].nativeValue === 'service.primary' &&
        programmaticSync[2].triggerText.indexOf('gpt-4.1') >= 0 &&
        localErrors.length === 0
    };
    summary.screenshots.push('scope-particle-open-1440.png', 'shop-editor-1440.png',
      'shop-moderation-editor-1440.png', 'shop-moderation-saved-1440.png',
      'oversight-filters-1440.png', 'model-task-select-groups-1440.png',
      'model-task-editor-1440.png');
    await context.close();
  }

  // ── 1e. Off/reduced static menu for enhanced native select adapter ──────
  {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    var staticErrors = [];
    page.on('pageerror', function (e) { staticErrors.push('pageerror: ' + e.message); });
    page.on('console', function (m) {
      if (m.type() === 'error') staticErrors.push('console: ' + m.text().split('\n')[0]);
    });
    await page.addInitScript(function () {
      try { localStorage.setItem('neural.quality', 'off'); } catch (e) {}
      window.__psTrace = [];
      window.__psRafCount = 0;
      var origCtx = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type) {
        var res = null;
        try { res = origCtx.apply(this, arguments); } catch (e) {}
        if (this.className && String(this.className).indexOf('cui-ps') >= 0) {
          window.__psTrace.push({ type: type, ok: !!res, cls: String(this.className) });
        }
        return res;
      };
      var origRaf = window.requestAnimationFrame;
      window.requestAnimationFrame = function (cb) {
        try {
          if (String((new Error()).stack || '').indexOf('canvas-ui.js') >= 0) {
            window.__psRafCount++;
          }
        } catch (e) {}
        return origRaf.call(window, cb);
      };
    });
    await page.goto(BASE + '/web/?fault=0#/oversight', { waitUntil: 'networkidle' });
    await page.waitForSelector('.app-shell', { timeout: 15000 });
    await page.waitForSelector('.nc-native-select-root .cui-ps-trigger', { timeout: 10000 });
    await page.waitForTimeout(800);
    const beforeStaticMenu = await page.evaluate(function () {
      return {
        quality: document.querySelector('.app-shell').getAttribute('data-quality'),
        raf: window.__psRafCount,
        trace: window.__psTrace.length,
        anims: document.getAnimations().length
      };
    });
    await page.locator('.nc-native-select-root .cui-ps-trigger').first().click();
    await page.waitForSelector('.nc-native-select-root .cui-ps[data-open] .cui-ps-option', { timeout: 5000 });
    await page.waitForTimeout(250);
    const staticSelectOpen = await page.evaluate(function (before) {
      var root = Array.from(document.querySelectorAll('.nc-native-select-root')).find(function (r) {
        return r.querySelector('.cui-ps[data-open]');
      });
      if (!root) return { open: false };
      var sel = root.previousElementSibling;
      var canvas = root.querySelector('.cui-ps-canvas');
      var popup = root.querySelector('.cui-ps-popup');
      var rect = popup.getBoundingClientRect();
      return {
        open: true,
        popupVisible: rect.width > 0 && rect.height > 0 &&
          getComputedStyle(popup).opacity !== '0',
        optionCount: root.querySelectorAll('.cui-ps-option').length,
        listboxRole: popup.getAttribute('role'),
        canvasDisplay: getComputedStyle(canvas).display,
        canvasWidth: canvas.width,
        hostDisplay: getComputedStyle(root.querySelector('.cui-ps-host')).display,
        rafDelta: window.__psRafCount - before.raf,
        traceDelta: window.__psTrace.length - before.trace,
        webgl2Traces: window.__psTrace.filter(function (x) { return x.type === 'webgl2' && x.ok; }).length,
        animationCount: document.getAnimations().length,
        nativeTag: sel ? sel.tagName : null,
        nativeValueBefore: sel ? sel.value : null,
        triggerBefore: root.querySelector('.cui-ps-trigger').innerText.trim()
      };
    }, beforeStaticMenu);
    await page.screenshot({ path: path.join(SHOTS, 'static-main-select-off-1440.png') });
    const pickedStatic = await page.evaluate(function () {
      var root = Array.from(document.querySelectorAll('.nc-native-select-root')).find(function (r) {
        return r.querySelector('.cui-ps[data-open]');
      });
      if (!root) return { ok: false };
      var sel = root.previousElementSibling;
      var options = Array.from(root.querySelectorAll('.cui-ps-option'));
      var target = options.find(function (o) {
        return o.getAttribute('aria-selected') !== 'true' &&
          o.getAttribute('aria-disabled') !== 'true';
      }) || options[0];
      var text = target ? target.innerText.trim() : '';
      if (target) target.click();
      return {
        pickedText: text,
        nativeValue: sel ? sel.value : null,
        triggerText: root.querySelector('.cui-ps-trigger').innerText.trim(),
        openClosed: !root.querySelector('.cui-ps[data-open]')
      };
    });
    await page.waitForTimeout(300);
    summary.staticSelect = {
      before: beforeStaticMenu,
      open: staticSelectOpen,
      picked: pickedStatic,
      errors: staticErrors,
      ok: beforeStaticMenu.quality === 'off' &&
        beforeStaticMenu.anims === 0 &&
        staticSelectOpen.open && staticSelectOpen.popupVisible &&
        staticSelectOpen.optionCount >= 2 &&
        staticSelectOpen.listboxRole === 'listbox' &&
        staticSelectOpen.canvasDisplay === 'none' &&
        staticSelectOpen.rafDelta === 0 &&
        staticSelectOpen.traceDelta === 0 &&
        staticSelectOpen.webgl2Traces === 0 &&
        staticSelectOpen.animationCount === 0 &&
        pickedStatic.pickedText &&
        pickedStatic.triggerText === pickedStatic.pickedText &&
        pickedStatic.openClosed &&
        staticErrors.length === 0
    };
    summary.screenshots.push('static-main-select-off-1440.png');
    await context.close();
  }

  // ── 1f. Fixed modal stacking, select containment, focus containment ─────
  summary.modalContainment = { modelTask: [], shop: {}, existing: {}, ok: false };
  {
    const modalErrors = [];
    async function waitModelTaskReady(page) {
      await page.waitForSelector('[data-model-task-editor]', { timeout: 6000 });
      await page.waitForFunction(function () {
        var p = document.querySelector('[data-model-task-primary]');
        var r = p && p.nextElementSibling;
        return !!(r && r.matches('.nc-native-select-root')
          && r.querySelector('.cui-ps-trigger'));
      }, null, { timeout: 8000 });
      await page.waitForTimeout(250);
    }
    const modelWidths = [
      { name: '320', width: 320, height: 568, mobile: true },
      { name: '360', width: 360, height: 640, mobile: true },
      { name: '390', width: 390, height: 844, mobile: true },
      { name: '430', width: 430, height: 932, mobile: true },
      { name: '768', width: 768, height: 1024, mobile: false },
      { name: '1024', width: 1024, height: 768, mobile: false },
      { name: '1280', width: 1280, height: 800, mobile: false },
      { name: '1440', width: 1440, height: 900, mobile: false }
    ];
    for (var mi = 0; mi < modelWidths.length; mi++) {
      var msz = modelWidths[mi];
      await resetFixture();
      var mctx = await browser.newContext({
        viewport: { width: msz.width, height: msz.height },
        isMobile: msz.mobile, hasTouch: msz.mobile
      });
      var mpage = await mctx.newPage();
      var widthErrors = [];
      mpage.on('pageerror', function (e) { widthErrors.push('pageerror: ' + e.message); });
      mpage.on('console', function (m) {
        if (m.type() === 'error') widthErrors.push('console: ' + m.text().split('\n')[0]);
      });
      await mpage.goto(BASE + '/web/?fault=0#/ai/llm', { waitUntil: 'networkidle' });
      await mpage.waitForSelector('[data-model-task="factcheck.analysis"] [data-model-task-edit]', { timeout: 10000 });
      await mpage.locator('[data-model-task="factcheck.analysis"] [data-model-task-edit]').click();
      await waitModelTaskReady(mpage);

      var mModal = await mpage.evaluate(function () {
        var ed = document.querySelector('[data-model-task-editor]');
        var panel = ed.querySelector('.model-task-drawer__panel');
        var header = document.querySelector('.main-header');
        var title = ed.querySelector('.model-task-drawer__title');
        var close = ed.querySelector('[aria-label="Закрыть"]');
        var hit = function (el) {
          var r = el.getBoundingClientRect();
          var e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return e ? {
            tag: e.tagName,
            cls: String(e.className || '').slice(0, 50),
            inHeader: !!e.closest('.main-header'),
            inEditor: !!e.closest('[data-model-task-editor]')
          } : null;
        };
        var active = document.activeElement;
        return {
          panelRect: panel.getBoundingClientRect().toJSON(),
          headerRect: header.getBoundingClientRect().toJSON(),
          titleHit: hit(title),
          closeHit: hit(close),
          titleHitInEditor: !!(hit(title) && hit(title).inEditor && !hit(title).inHeader),
          closeHitInEditor: !!(hit(close) && hit(close).inEditor && !hit(close).inHeader),
          activeInsideDialog: !!(active && active.closest
            && active.closest('[data-model-task-editor] [role="dialog"]')),
          mainZ: getComputedStyle(document.querySelector('main.scroll-area')).zIndex,
          frameIsolation: getComputedStyle(document.querySelector('.nc-page-frame')).isolation,
          bgZ: getComputedStyle(document.querySelector('.nc-bg')).zIndex,
          panelZ: getComputedStyle(ed).zIndex
        };
      });

      // Focus starts inside + Tab/Shift+Tab wrap both directions.
      await mpage.locator('[data-model-task-reset]').focus();
      await mpage.keyboard.press('Tab');
      await mpage.waitForTimeout(60);
      var tabFromLast = await mpage.evaluate(function () {
        var a = document.activeElement;
        return {
          inDialog: !!(a && a.closest && a.closest('[data-model-task-editor] [role="dialog"]')),
          isFirst: !!(a && a.getAttribute('aria-label') === 'Закрыть'),
          tag: a ? a.tagName : null,
          aria: a ? a.getAttribute('aria-label') : null
        };
      });
      await mpage.locator('[data-model-task-editor] [aria-label="Закрыть"]').focus();
      await mpage.keyboard.press('Shift+Tab');
      await mpage.waitForTimeout(60);
      var shiftFromFirst = await mpage.evaluate(function () {
        var a = document.activeElement;
        var reset = document.querySelector('[data-model-task-reset]');
        return {
          inDialog: !!(a && a.closest && a.closest('[data-model-task-editor] [role="dialog"]')),
          isLast: !!(a && reset && a === reset),
          tag: a ? a.tagName : null,
          dataReset: !!(a && a.hasAttribute && a.hasAttribute('data-model-task-reset'))
        };
      });

      // Popup geometry/overflow at this width.
      await mpage.locator('[data-model-task-primary] + .nc-native-select-root .cui-ps-trigger').click();
      await mpage.waitForFunction(function () {
        return !!document.querySelector('[data-model-task-primary] + .nc-native-select-root .cui-ps[data-open]');
      }, null, { timeout: 5000 });
      await mpage.waitForTimeout(350);
      var mPopup = await mpage.evaluate(function () {
        var s = document.querySelector('[data-model-task-primary]');
        var root = s.nextElementSibling;
        var popup = root.querySelector('.cui-ps-popup');
        var panel = document.querySelector('.model-task-drawer__panel');
        var stage = root.querySelector('.cui-ps-stage');
        var canvas = root.querySelector('.cui-ps-canvas');
        var pr = popup.getBoundingClientRect();
        var sr = stage ? stage.getBoundingClientRect() : null;
        var cr = canvas ? canvas.getBoundingClientRect() : null;
        var opts = Array.from(popup.querySelectorAll('.cui-ps-option')).map(function (o) {
          var r = o.getBoundingClientRect();
          return {
            text: o.innerText.trim(),
            left: r.left, right: r.right, top: r.top, bottom: r.bottom,
            withinX: r.left >= -0.5 && r.right <= innerWidth + 0.5,
            withinY: r.top >= -0.5 && r.bottom <= innerHeight + 0.5
          };
        });
        return {
          vw: innerWidth, vh: innerHeight,
          popupRect: { x: pr.x, y: pr.y, right: pr.right, bottom: pr.bottom, w: pr.width, h: pr.height },
          fitsHorizontally: pr.left >= -0.5 && pr.right <= innerWidth + 0.5,
          fitsViewport: pr.left >= -0.5 && pr.right <= innerWidth + 0.5
            && pr.top >= -0.5 && pr.bottom <= innerHeight + 0.5,
          panelClientWidth: panel.clientWidth,
          panelScrollWidth: panel.scrollWidth,
          docClientWidth: document.documentElement.clientWidth,
          docScrollWidth: document.documentElement.scrollWidth,
          optionsWithinViewport: opts.every(function (o) { return o.withinX && o.withinY; }),
          optionCount: opts.length,
          maxOptionRight: Math.max.apply(null, opts.map(function (o) { return o.right; })),
          stageContainsPopup: !!(sr && sr.left <= pr.left + 0.5 && sr.right >= pr.right - 0.5
            && sr.top <= pr.top + 0.5 && sr.bottom >= pr.bottom - 0.5),
          canvasContained: !!(sr && cr && cr.left >= sr.left - 0.5 && cr.right <= sr.right + 0.5
            && cr.top >= sr.top - 0.5 && cr.bottom <= sr.bottom + 0.5),
          popupScrollable: popup.scrollHeight > popup.clientHeight,
          popupScrollHeight: popup.scrollHeight,
          popupClientHeight: popup.clientHeight
        };
      });
      await mpage.keyboard.press('End');
      await mpage.waitForTimeout(120);
      var lastReachable = await mpage.evaluate(function () {
        var s = document.querySelector('[data-model-task-primary]');
        var root = s.nextElementSibling;
        var popup = root.querySelector('.cui-ps-popup');
        var opts = Array.from(popup.querySelectorAll('.cui-ps-option'));
        var last = opts[opts.length - 1];
        var highlighted = popup.querySelector('[data-highlighted]');
        var pr = popup.getBoundingClientRect();
        var lr = last ? last.getBoundingClientRect() : null;
        return {
          highlightedIsLast: !!(last && highlighted === last),
          lastVisibleInPopup: !!(lr && lr.top >= pr.top - 0.5 && lr.bottom <= pr.bottom + 0.5),
          lastRect: lr ? { top: lr.top, bottom: lr.bottom } : null,
          popupRect: { top: pr.top, bottom: pr.bottom }
        };
      });
      if (msz.name === '320' || msz.name === '390' || msz.name === '1440') {
        await mpage.screenshot({ path: path.join(SHOTS, 'model-task-popup-' + msz.name + '.png') });
        summary.screenshots.push('model-task-popup-' + msz.name + '.png');
      }
      // Escape closes only the open select menu; second Escape closes drawer.
      await mpage.keyboard.press('Escape');
      await mpage.waitForTimeout(250);
      var afterPopupEsc = await mpage.evaluate(function () {
        return {
          popupClosed: !document.querySelector('[data-model-task-primary] + .nc-native-select-root .cui-ps[data-open]'),
          editorStillOpen: !!document.querySelector('[data-model-task-editor]')
        };
      });
      if (msz.name === '320' || msz.name === '390' || msz.name === '1440') {
        await mpage.screenshot({ path: path.join(SHOTS, 'model-task-editor-' + msz.name + '.png') });
        summary.screenshots.push('model-task-editor-' + msz.name + '.png');
      }
      await mpage.keyboard.press('Escape');
      await mpage.waitForTimeout(300);
      var afterEditorEsc = await mpage.evaluate(function () {
        var invoker = document.querySelector('[data-model-task="factcheck.analysis"] [data-model-task-edit]');
        return {
          closed: !document.querySelector('[data-model-task-editor]'),
          focusRestored: !!(invoker && document.activeElement === invoker)
        };
      });
      // Reopen and close via real pointer click on ✕.
      await mpage.locator('[data-model-task="factcheck.analysis"] [data-model-task-edit]').click();
      await waitModelTaskReady(mpage);
      var closeClickError = null;
      try {
        await mpage.locator('[data-model-task-editor] [aria-label="Закрыть"]').click({ timeout: 2500 });
      } catch (eClose) { closeClickError = String(eClose.message || eClose).split('\n')[0]; }
      await mpage.waitForTimeout(150);
      var afterEditorClick = await mpage.evaluate(function () {
        var invoker = document.querySelector('[data-model-task="factcheck.analysis"] [data-model-task-edit]');
        return {
          closed: !document.querySelector('[data-model-task-editor]'),
          focusRestored: !!(invoker && document.activeElement === invoker)
        };
      });
      summary.modalContainment.modelTask.push({
        width: msz.name, modal: mModal, focus: { tabFromLast: tabFromLast, shiftFromFirst: shiftFromFirst },
        popup: mPopup, lastReachable: lastReachable,
        afterPopupEsc: afterPopupEsc, afterEditorEsc: afterEditorEsc,
        afterEditorClick: afterEditorClick, closeClickError: closeClickError,
        errors: widthErrors
      });
      await mctx.close();
    }

    // Shop moderation editor/modal (320/390/1440) and its enhanced select.
    var shopWidths = [
      { name: '320', width: 320, height: 568, mobile: true },
      { name: '390', width: 390, height: 844, mobile: true },
      { name: '1440', width: 1440, height: 900, mobile: false }
    ];
    async function openShopModeration(page, alreadyAdmin) {
      if (!alreadyAdmin) {
        await page.locator('[data-shop-admin-open]').click();
        await page.waitForSelector('[data-shop-admin-product]', { timeout: 10000 });
      }
      await page.locator('[data-shop-admin-product="moderation"] [data-shop-admin-open-editor]').click();
      await page.waitForFunction(function () {
        var e = document.querySelector('[data-shop-admin-editor]');
        return !!(e && !e.querySelector('[data-shop-admin-skeleton]')
          && e.querySelector('[data-shop-admin-long-action="mute"]'));
      }, null, { timeout: 8000 });
      await page.waitForFunction(function () {
        var s = document.querySelector('select[data-shop-admin-long-mode="mute"]');
        var r = s && s.nextElementSibling;
        return !!(r && r.matches('.nc-native-select-root')
          && r.querySelector('.cui-ps-trigger'));
      }, null, { timeout: 8000 });
      await page.waitForTimeout(300);
    }
    for (var si2 = 0; si2 < shopWidths.length; si2++) {
      var ssz = shopWidths[si2];
      await resetFixture();
      var sctx = await browser.newContext({
        viewport: { width: ssz.width, height: ssz.height },
        isMobile: ssz.mobile, hasTouch: ssz.mobile
      });
      var spage = await sctx.newPage();
      var shopErrors = [];
      spage.on('pageerror', function (e) { shopErrors.push('pageerror: ' + e.message); });
      spage.on('console', function (m) {
        if (m.type() === 'error') shopErrors.push('console: ' + m.text().split('\n')[0]);
      });
      await spage.goto(BASE + '/web/?fault=0#/shop', { waitUntil: 'networkidle' });
      await spage.waitForSelector('[data-shop-admin-open]', { timeout: 10000 });
      await openShopModeration(spage);
      var sModal = await spage.evaluate(function () {
        var e = document.querySelector('[data-shop-admin-editor]');
        var panel = e.querySelector('.shop-modal__panel');
        var header = document.querySelector('.main-header');
        var close = e.querySelector('[data-shop-admin-close]');
        var hit = function (el) {
          var r = el.getBoundingClientRect();
          var p = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return p ? {
            tag: p.tagName,
            cls: String(p.className || '').slice(0, 50),
            inHeader: !!p.closest('.main-header'),
            inEditor: !!p.closest('[data-shop-admin-editor]')
          } : null;
        };
        var active = document.activeElement;
        return {
          panelRect: panel.getBoundingClientRect().toJSON(),
          headerRect: header.getBoundingClientRect().toJSON(),
          closeRect: close.getBoundingClientRect().toJSON(),
          closeHit: hit(close),
          closeHitInEditor: !!(hit(close) && hit(close).inEditor && !hit(close).inHeader),
          activeInsideDialog: !!(active && active.closest
            && active.closest('[data-shop-admin-editor], [data-shop-admin-editor] [role="dialog"]')),
          panelClientWidth: panel.clientWidth,
          panelScrollWidth: panel.scrollWidth,
          outerClientWidth: e.clientWidth,
          outerScrollWidth: e.scrollWidth
        };
      });
      var sFocus = await spage.evaluate(function () {
        var dlg = document.querySelector('[data-shop-admin-editor]');
        var list = Array.from(dlg.querySelectorAll('button, [href], input, select, textarea, summary, [tabindex]:not([tabindex="-1"])'))
          .filter(function (n) {
            if (n.disabled) return false;
            var r = n.getBoundingClientRect();
            var cs = getComputedStyle(n);
            return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
          });
        window.__shopFirst = list[0] || null;
        window.__shopLast = list[list.length - 1] || null;
        if (window.__shopFirst) window.__shopFirst.focus();
        return {
          count: list.length,
          firstTag: window.__shopFirst ? window.__shopFirst.tagName : null,
          firstAria: window.__shopFirst ? window.__shopFirst.getAttribute('aria-label') : null,
          lastTag: window.__shopLast ? window.__shopLast.tagName : null,
          lastText: window.__shopLast ? String(window.__shopLast.innerText || '').trim().slice(0, 40) : null
        };
      });
      await spage.keyboard.press('Shift+Tab');
      await spage.waitForTimeout(60);
      var shopShiftFirst = await spage.evaluate(function () {
        return {
          wrappedToLast: !!window.__shopLast && document.activeElement === window.__shopLast,
          inDialog: !!(document.activeElement && document.activeElement.closest
            && document.activeElement.closest('[data-shop-admin-editor]'))
        };
      });
      await spage.evaluate(function () { if (window.__shopLast) window.__shopLast.focus(); });
      await spage.keyboard.press('Tab');
      await spage.waitForTimeout(60);
      var shopTabLast = await spage.evaluate(function () {
        return {
          wrappedToFirst: !!window.__shopFirst && document.activeElement === window.__shopFirst,
          inDialog: !!(document.activeElement && document.activeElement.closest
            && document.activeElement.closest('[data-shop-admin-editor]'))
        };
      });
      await spage.locator('select[data-shop-admin-long-mode="mute"] + .nc-native-select-root .cui-ps-trigger').click();
      await spage.waitForFunction(function () {
        return !!document.querySelector('select[data-shop-admin-long-mode="mute"] + .nc-native-select-root .cui-ps[data-open]');
      }, null, { timeout: 5000 });
      await spage.waitForTimeout(350);
      var sPopup = await spage.evaluate(function () {
        var root = document.querySelector('select[data-shop-admin-long-mode="mute"] + .nc-native-select-root');
        var popup = root.querySelector('.cui-ps-popup');
        var panel = document.querySelector('[data-shop-admin-editor] .shop-modal__panel');
        var stage = root.querySelector('.cui-ps-stage');
        var canvas = root.querySelector('.cui-ps-canvas');
        var pr = popup.getBoundingClientRect();
        var sr = stage ? stage.getBoundingClientRect() : null;
        var cr = canvas ? canvas.getBoundingClientRect() : null;
        var opts = Array.from(popup.querySelectorAll('.cui-ps-option')).map(function (o) {
          var r = o.getBoundingClientRect();
          return { left: r.left, right: r.right, top: r.top, bottom: r.bottom };
        });
        return {
          popupRect: { x: pr.x, y: pr.y, right: pr.right, bottom: pr.bottom, w: pr.width, h: pr.height },
          fitsHorizontally: pr.left >= -0.5 && pr.right <= innerWidth + 0.5,
          fitsViewport: pr.left >= -0.5 && pr.right <= innerWidth + 0.5
            && pr.top >= -0.5 && pr.bottom <= innerHeight + 0.5,
          panelClientWidth: panel.clientWidth,
          panelScrollWidth: panel.scrollWidth,
          docClientWidth: document.documentElement.clientWidth,
          docScrollWidth: document.documentElement.scrollWidth,
          optionsWithinViewport: opts.length > 0 && opts.every(function (o) {
            return o.left >= -0.5 && o.right <= innerWidth + 0.5
              && o.top >= -0.5 && o.bottom <= innerHeight + 0.5;
          }),
          optionCount: opts.length,
          stageContainsPopup: !!(sr && sr.left <= pr.left + 0.5 && sr.right >= pr.right - 0.5
            && sr.top <= pr.top + 0.5 && sr.bottom >= pr.bottom - 0.5),
          canvasContained: !!(sr && cr && cr.left >= sr.left - 0.5 && cr.right <= sr.right + 0.5
            && cr.top >= sr.top - 0.5 && cr.bottom <= sr.bottom + 0.5)
        };
      });
      await spage.screenshot({ path: path.join(SHOTS, 'shop-moderation-editor-' + ssz.name + '.png') });
      await spage.screenshot({ path: path.join(SHOTS, 'shop-moderation-popup-' + ssz.name + '.png') });
      summary.screenshots.push('shop-moderation-editor-' + ssz.name + '.png',
        'shop-moderation-popup-' + ssz.name + '.png');
      await spage.keyboard.press('Escape');
      await spage.waitForTimeout(250);
      var sAfterPopupEsc = await spage.evaluate(function () {
        return {
          popupClosed: !document.querySelector('select[data-shop-admin-long-mode="mute"] + .nc-native-select-root .cui-ps[data-open]'),
          editorStillOpen: !!document.querySelector('[data-shop-admin-editor]')
        };
      });
      // Close via real pointer click on ✕ (must not be intercepted by header).
      var shopCloseError = null;
      try {
        await spage.locator('[data-shop-admin-editor] [data-shop-admin-close]').click({ timeout: 2500 });
      } catch (eShopClose) {
        shopCloseError = String(eShopClose.message || eShopClose).split('\n')[0];
      }
      await spage.waitForTimeout(150);
      var shopAfterClick = await spage.evaluate(function () {
        var invoker = document.querySelector('[data-shop-admin-product="moderation"] [data-shop-admin-open-editor]');
        return {
          closed: !document.querySelector('[data-shop-admin-editor]'),
          focusRestored: !!(invoker && document.activeElement === invoker)
        };
      });
      // Reopen and close via Escape through the shared back-stack.
      await openShopModeration(spage, true);
      await spage.keyboard.press('Escape');
      await spage.waitForTimeout(300);
      var shopAfterEsc = await spage.evaluate(function () {
        var invoker = document.querySelector('[data-shop-admin-product="moderation"] [data-shop-admin-open-editor]');
        return {
          closed: !document.querySelector('[data-shop-admin-editor]'),
          focusRestored: !!(invoker && document.activeElement === invoker),
          leavePrompt: !!document.querySelector('[data-shop-admin-leave]')
        };
      });
      summary.modalContainment.shop[ssz.name] = {
        modal: sModal, focus: { info: sFocus, shiftFromFirst: shopShiftFirst, tabFromLast: shopTabLast },
        popup: sPopup, afterPopupEsc: sAfterPopupEsc,
        afterClickClose: shopAfterClick, afterEscClose: shopAfterEsc,
        closeClickError: shopCloseError, errors: shopErrors
      };
      await sctx.close();
    }

    // Existing dialog inside the same frame/main (shop checkout modal).
    var existingWidths = [
      { name: '320', width: 320, height: 568, mobile: true },
      { name: '390', width: 390, height: 844, mobile: true },
      { name: '1440', width: 1440, height: 900, mobile: false }
    ];
    for (var ei = 0; ei < existingWidths.length; ei++) {
      var esz = existingWidths[ei];
      await resetFixture();
      var ectx = await browser.newContext({
        viewport: { width: esz.width, height: esz.height },
        isMobile: esz.mobile, hasTouch: esz.mobile
      });
      var epage = await ectx.newPage();
      var editErrors = [];
      epage.on('pageerror', function (e) { editErrors.push('pageerror: ' + e.message); });
      epage.on('console', function (m) {
        if (m.type() === 'error') editErrors.push('console: ' + m.text().split('\n')[0]);
      });
      await epage.goto(BASE + '/web/?fault=0#/shop', { waitUntil: 'networkidle' });
      await epage.waitForSelector('[data-shop-product="moderation"]', { timeout: 10000 });
      await epage.locator('[data-shop-product="moderation"]').click();
      await epage.waitForSelector('[data-shop-checkout]', { timeout: 6000 });
      await epage.waitForTimeout(300);
      var eInfo = await epage.evaluate(function () {
        var d = document.querySelector('[data-shop-checkout]');
        var panel = d.querySelector('.shop-modal__panel');
        var header = document.querySelector('.main-header');
        var close = d.querySelector('[aria-label="Закрыть оформление"], .shop-modal__close');
        var active = document.activeElement;
        var hit = function (el) {
          if (!el) return null;
          var r = el.getBoundingClientRect();
          var p = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return p ? {
            tag: p.tagName,
            inHeader: !!p.closest('.main-header'),
            inDialog: !!p.closest('[data-shop-checkout]')
          } : null;
        };
        var focusables = Array.from(d.querySelectorAll('button, [href], input, select, textarea, summary, [tabindex]:not([tabindex="-1"])'))
          .filter(function (n) {
            if (n.disabled) return false;
            var r = n.getBoundingClientRect();
            var cs = getComputedStyle(n);
            return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
          });
        window.__checkoutFirst = focusables[0] || null;
        window.__checkoutLast = focusables[focusables.length - 1] || null;
        if (window.__checkoutFirst) window.__checkoutFirst.focus();
        return {
          panelRect: panel.getBoundingClientRect().toJSON(),
          headerBottom: header.getBoundingClientRect().bottom,
          closeHit: hit(close),
          closeVisible: !!(close && close.getBoundingClientRect().width > 0),
          activeInsideDialog: !!(active && active.closest && active.closest('[data-shop-checkout]')),
          panelClientWidth: panel.clientWidth,
          panelScrollWidth: panel.scrollWidth,
          focusableCount: focusables.length
        };
      });
      await epage.keyboard.press('Shift+Tab');
      await epage.waitForTimeout(60);
      var eShift = await epage.evaluate(function () {
        return {
          wrappedToLast: !!window.__checkoutLast && document.activeElement === window.__checkoutLast,
          inDialog: !!(document.activeElement && document.activeElement.closest
            && document.activeElement.closest('[data-shop-checkout]'))
        };
      });
      await epage.evaluate(function () { if (window.__checkoutLast) window.__checkoutLast.focus(); });
      await epage.keyboard.press('Tab');
      await epage.waitForTimeout(60);
      var eTab = await epage.evaluate(function () {
        return {
          wrappedToFirst: !!window.__checkoutFirst && document.activeElement === window.__checkoutFirst,
          inDialog: !!(document.activeElement && document.activeElement.closest
            && document.activeElement.closest('[data-shop-checkout]'))
        };
      });
      await epage.keyboard.press('Escape');
      await epage.waitForFunction(function () {
        return !document.querySelector('[data-shop-checkout]');
      }, null, { timeout: 4000 }).catch(function () {});
      var eEsc = await epage.evaluate(function () {
        return {
          closed: !document.querySelector('[data-shop-checkout]'),
          focusRestored: !!(document.activeElement
            && document.activeElement.matches
            && document.activeElement.matches('[data-shop-product="moderation"]'))
        };
      });
      summary.modalContainment.existing[esz.name] = {
        modal: eInfo, focus: { shiftFromFirst: eShift, tabFromLast: eTab },
        afterEsc: eEsc, errors: editErrors
      };
      await ectx.close();
    }

    var modelOk = summary.modalContainment.modelTask.every(function (x) {
      return x.modal.titleHitInEditor && x.modal.closeHitInEditor &&
        x.modal.activeInsideDialog && x.modal.mainZ === 'auto' &&
        x.modal.frameIsolation === 'auto' &&
        x.focus.tabFromLast.inDialog && x.focus.tabFromLast.isFirst &&
        x.focus.shiftFromFirst.inDialog && x.focus.shiftFromFirst.isLast &&
        x.popup.fitsHorizontally && x.popup.fitsViewport &&
        x.popup.panelClientWidth === x.popup.panelScrollWidth &&
        x.popup.docClientWidth === x.popup.docScrollWidth &&
        x.popup.optionsWithinViewport && x.popup.stageContainsPopup &&
        x.popup.canvasContained &&
        x.lastReachable.highlightedIsLast && x.lastReachable.lastVisibleInPopup &&
        x.afterPopupEsc.popupClosed && x.afterPopupEsc.editorStillOpen &&
        x.afterEditorEsc.closed && x.afterEditorEsc.focusRestored &&
        x.afterEditorClick.closed && x.afterEditorClick.focusRestored &&
        x.closeClickError === null && x.errors.length === 0;
    }) && summary.modalContainment.modelTask.length === modelWidths.length;
    var shopOk = Object.keys(summary.modalContainment.shop).length === shopWidths.length &&
      Object.keys(summary.modalContainment.shop).every(function (k) {
        var x = summary.modalContainment.shop[k];
        return x.modal.closeHitInEditor && x.modal.activeInsideDialog &&
          x.modal.panelClientWidth === x.modal.panelScrollWidth &&
          x.modal.outerClientWidth === x.modal.outerScrollWidth &&
          x.focus.shiftFromFirst.wrappedToLast && x.focus.shiftFromFirst.inDialog &&
          x.focus.tabFromLast.wrappedToFirst && x.focus.tabFromLast.inDialog &&
          x.popup.fitsHorizontally && x.popup.fitsViewport &&
          x.popup.panelClientWidth === x.popup.panelScrollWidth &&
          x.popup.docClientWidth === x.popup.docScrollWidth &&
          x.popup.optionsWithinViewport && x.popup.stageContainsPopup &&
          x.popup.canvasContained &&
          x.afterPopupEsc.popupClosed && x.afterPopupEsc.editorStillOpen &&
          x.afterClickClose.closed && x.afterClickClose.focusRestored &&
          x.afterEscClose.closed && x.afterEscClose.focusRestored &&
          !x.afterEscClose.leavePrompt &&
          x.closeClickError === null && x.errors.length === 0;
      });
    var existingOk = Object.keys(summary.modalContainment.existing).length === existingWidths.length &&
      Object.keys(summary.modalContainment.existing).every(function (k) {
        var x = summary.modalContainment.existing[k];
        return x.modal.closeVisible && x.modal.closeHit && x.modal.closeHit.inDialog &&
          !x.modal.closeHit.inHeader && x.modal.activeInsideDialog &&
          x.modal.panelClientWidth === x.modal.panelScrollWidth &&
          x.focus.shiftFromFirst.wrappedToLast && x.focus.shiftFromFirst.inDialog &&
          x.focus.tabFromLast.wrappedToFirst && x.focus.tabFromLast.inDialog &&
          x.afterEsc.closed && x.afterEsc.focusRestored &&
          x.errors.length === 0;
      });
    summary.modalContainment.modelTaskOk = modelOk;
    summary.modalContainment.shopOk = shopOk;
    summary.modalContainment.existingOk = existingOk;
    summary.modalContainment.errors = modalErrors;
    summary.modalContainment.ok = modelOk && shopOk && existingOk && modalErrors.length === 0;
  }

  // ── 2. Responsive sizes + 320 clipping ──────────────────────────────────
  var sizes = [
    { name: '320', width: 320, height: 568, mobile: true },
    { name: '360', width: 360, height: 640, mobile: true },
    { name: '390', width: 390, height: 844, mobile: true },
    { name: '430', width: 430, height: 932, mobile: true },
    { name: '768', width: 768, height: 1024, mobile: false },
    { name: '1024', width: 1024, height: 768, mobile: false },
    { name: '1280', width: 1280, height: 800, mobile: false },
    { name: '1920', width: 1920, height: 1080, mobile: false },
    { name: '844x390-landscape', width: 844, height: 390, mobile: true },
    { name: '667x375-landscape', width: 667, height: 375, mobile: true }
  ];
  for (var si = 0; si < sizes.length; si++) {
    var sz = sizes[si];
    var context = await browser.newContext({
      viewport: { width: sz.width, height: sz.height },
      isMobile: sz.mobile, hasTouch: sz.mobile
    });
    var page = await context.newPage();
    page.on('pageerror', function (e) { errors.push(sz.name + ' pageerror: ' + e.message); });
    await page.goto(BASE + '/web/?fault=0#/', { waitUntil: 'networkidle' });
    await page.waitForSelector('.nc-kpis', { timeout: 12000 }).catch(function () {});
    await page.waitForTimeout(600);
    for (var di = 0; di < 40; di++) {
      var decryptBusy = await page.evaluate(function () {
        return document.querySelectorAll('.nc-decrypt-overlay').length > 0;
      });
      if (!decryptBusy) break;
      await page.waitForTimeout(150);
    }
    await page.waitForTimeout(300);
    var m = await page.evaluate(function () {
      var main = document.querySelector('main.scroll-area');
      var content = document.querySelector('.nc-frame__content');
      var frame = document.querySelector('.nc-page-frame');
      var scope = document.querySelector('.scope-trigger');
      var update = document.querySelector('.nc-home-summary .nc-btn');
      var header = document.querySelector('.main-header');
      var scopeRect = scope ? scope.getBoundingClientRect() : null;
      var updateRect = update ? update.getBoundingClientRect() : null;
      var contentRect = content ? content.getBoundingClientRect() : null;
      var rowVal = document.querySelector('.nc-row__value');
      var rowRect = rowVal ? rowVal.getBoundingClientRect() : null;
      var clipped = [];
      for (var i = 0; i < frame.querySelectorAll('*').length; i++) {
        var el = frame.querySelectorAll('*')[i];
        var r = el.getBoundingClientRect();
        if (r.width < 2 || r.height < 2) continue;
        if (r.right > innerWidth + 1) {
          // ignore content inside intentional horizontal scroll containers
          var p = el.parentElement, scrollable = false;
          while (p && p !== frame) {
            var ox = getComputedStyle(p).overflowX;
            if (ox === 'auto' || ox === 'scroll') { scrollable = true; break; }
            p = p.parentElement;
          }
          if (!scrollable) clipped.push({ tag: el.tagName, cls: String(el.className || '').slice(0, 60), right: Math.round(r.right) });
          if (clipped.length >= 5) break;
        }
      }
      return {
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        bodyOverflow: document.body.scrollWidth - innerWidth,
        mainClient: main.clientWidth, mainScroll: main.scrollWidth,
        contentClient: content.clientWidth, contentScroll: content.scrollWidth,
        frameWithin: frame.getBoundingClientRect().right <= innerWidth + 1,
        headerOverflow: header.scrollWidth - header.clientWidth,
        scopeVisible: !!scopeRect && scopeRect.width > 0 && scopeRect.height > 0,
        scopeWidth: scopeRect ? Math.round(scopeRect.width) : 0,
        scopeText: scope ? scope.innerText.replace(/\s+/g, ' ').trim() : '',
        updateRight: updateRect ? Math.round(updateRect.right) : null,
        updateClipped: !!updateRect && updateRect.right > innerWidth + 1,
        rowRight: rowRect ? Math.round(rowRect.right) : null,
        clipped: clipped
      };
    });
    summary.sizes.push(Object.assign({ name: sz.name }, m));
    if (sz.name === '320' || sz.name === '360') {
      var shotPath = path.join(SHOTS, 'home-' + sz.name + '.png');
      await page.screenshot({ path: shotPath });
      summary.screenshots.push('home-' + sz.name + '.png');
    }
    await context.close();
  }
  await browser.close();

  summary.ok = errors.length === 0 &&
    summary.particleSelect.canvasShownOnOpen &&
    summary.particleSelect.canvasShownOnClose &&
    summary.particleSelect.contextNotPoisoned &&
    summary.sparkline.truthfulRussianSpan &&
    summary.sparkline.displayedWindowLabel &&
    summary.sparkline.barsMatchDisplayedWindow &&
    !summary.sparkline.containsEnglishKeys &&
    !summary.sparkline.containsFalseSecondsAgo &&
    !summary.sparkline.containsEnglishHeaders &&
    summary.sparkline.originalBarsPreserved &&
    summary.staticMode.ok && summary.staticMode.staticSelectMenuOk &&
    summary.staticMode.restoredSelectAnimated &&
    summary.staticSelect.ok &&
    summary.statusFault.ok &&
    summary.formsAndSelects.ok &&
    summary.modalContainment.ok &&
    summary.contrast.failures.length === 0 &&
    summary.sizes.every(function (x) {
      return x.docOverflow <= 0 && x.bodyOverflow <= 0 &&
        x.mainClient >= x.mainScroll && x.contentClient >= x.contentScroll &&
        x.headerOverflow <= 0 && x.scopeVisible && x.scopeWidth >= 60 &&
        !!x.scopeText && !x.updateClipped && x.clipped.length === 0 &&
        (x.name !== '320' || (x.scopeWidth >= 60 && x.updateRight <= 320));
    });
  summary.errors = errors;
  fs.writeFileSync(path.join(OUT, 'rendered-summary.json'), JSON.stringify(summary, null, 2));
  console.log(JSON.stringify(summary, null, 2));
  if (!summary.ok) process.exit(1);
})().catch(function (e) {
  console.error(e);
  process.exit(1);
});
