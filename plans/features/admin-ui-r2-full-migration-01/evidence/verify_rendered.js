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
  const summary = { base: BASE, particleSelect: {}, sizes: [], contrast: {}, screenshots: [] };
  const errors = [];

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
      contextNotPoisoned: !before.live2dPoison && !opened.live2dPoison && opened.webgl2Ok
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
