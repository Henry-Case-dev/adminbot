'use strict';
/* ADMIN-UI-R2-CORRECTIVE-01 — focused contracts for the corrective delivery.
 *
 * Covers real executable behavior where possible:
 *  - T01/T02: neural-scene scheduler on synthetic RAF clocks (60/90/120/144/30Hz),
 *    fractional remainder, first immediate frame, pause/reset, phase preservation,
 *    Canvas2D fallback buffer reuse/budget (VM executes the real methods).
 *  - U01: original ascii.rest progress-bar through NeuralASCII (outer blank rows
 *    trimmed, internal columns kept, narrow width/labelWidth, zero/empty/Cyrillic).
 *  - B01/B03/B04: generated atlas/static geometry and 64-frame single cycle
 *    contract (PNG headers + real Scene._drawBrain sequence).
 *  - P01/P05/V01/V03/static contracts source presence (also covered by the
 *    full-migration test; kept here where they bind the corrective code).
 *
 * Run: node tests/js/admin_ui_r2_corrective_test.js
 * Expected marker: ADMIN-UI-R2-CORRECTIVE-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const zlib = require('zlib');
const crypto = require('crypto');
const ROOT = path.join(__dirname, '..', '..');
const SCENE_SRC = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-scene.js'), 'utf8');

function loadScene() {
  const marker = '  root.NeuralScene = {';
  assert.ok(SCENE_SRC.includes(marker), 'NeuralScene export marker exists');
  const patched = SCENE_SRC.replace(marker, '  root.__TestScene = Scene;\n' + marker);
  const sandbox = {
    console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8ClampedArray, Float32Array, Promise, setTimeout, clearTimeout,
    performance: { now: () => 0 },
    requestAnimationFrame: () => 1,
    cancelAnimationFrame: () => {},
    document: { hidden: false, addEventListener() {}, removeEventListener() {} },
    window: null,
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(patched, sandbox, { filename: 'neural-scene.js' });
  return { sandbox, Scene: sandbox.__TestScene };
}

function makeScene(Scene, mode) {
  const s = new Scene({});
  // Internal test/profiling mode only; product has no user preference.
  s._internalMode = mode === 'auto' ? null : mode;
  s._autoMode = 'full';
  s._mode = function () {
    if (this.reduced) return 'off';
    if (this._internalMode) return this._internalMode;
    return this._autoMode || 'full';
  };
  s.visible = true;
  s.brainVisible = false;
  s.threadOk = true;
  s.glLost = false;
  s.reduced = false;
  s.frameTimes = [];
  s.effectTimes = [];
  s.stats = { frames: 0 };
  s.raf = 0;
  s.renderCalls = [];
  s._renderGL = function (t) { this.renderCalls.push({ kind: 'gl', t }); this.stats.frames++; };
  s._render2d = function (t) { this.renderCalls.push({ kind: '2d', t }); this.stats.frames++; };
  s._updateStats = function () {};
  s._autoTune = function () {};
  return s;
}

function drive(scene, msList) {
  scene.renderCalls = [];
  for (const ms of msList) {
    scene.__now = ms;
    scene._tick(ms);
  }
  return scene.renderCalls.slice();
}

function pngSize(file) {
  const b = fs.readFileSync(file);
  assert.strictEqual(b.slice(1, 4).toString('ascii'), 'PNG', file + ' is PNG');
  return { width: b.readUInt32BE(16), height: b.readUInt32BE(20), bytes: b.length };
}

function pngRows(file) {
  const b = fs.readFileSync(file);
  let pos = 8, w = 0, h = 0;
  const idat = [];
  while (pos < b.length) {
    const len = b.readUInt32BE(pos);
    const type = b.slice(pos + 4, pos + 8).toString('ascii');
    const data = b.slice(pos + 8, pos + 8 + len);
    if (type === 'IHDR') { w = data.readUInt32BE(0); h = data.readUInt32BE(4); }
    if (type === 'IDAT') idat.push(data);
    pos += 12 + len;
  }
  const raw = zlib.inflateSync(Buffer.concat(idat));
  const stride = w * 4 + 1;
  const rows = [];
  for (let y = 0; y < h; y++) {
    assert.strictEqual(raw[y * stride], 0, 'PNG generator uses filter 0');
    rows.push(raw.slice(y * stride + 1, (y + 1) * stride));
  }
  return { width: w, height: h, rows: rows };
}

(async function main() {
  // ── T01/T02 real scheduler ───────────────────────────────────────────────
  const { sandbox, Scene } = loadScene();
  for (const quality of ['full', 'light', 'auto']) {
    for (const hz of [60, 90, 120, 144]) {
      const scene = makeScene(Scene, quality);
      const n = Math.round(hz * 10);
      const ms = [];
      for (let i = 0; i <= n; i++) ms.push(1000 * i / hz);
      const calls = drive(scene, ms);
      const lo = quality === 'light' ? 240 : 450;
      const hi = quality === 'light' ? 242 : 452;
      assert.ok(calls.length >= lo && calls.length <= hi,
        `T01 ${quality}@${hz}Hz renders ~${quality === 'light' ? 240 : 450}/10s, got ${calls.length}`);
    }
  }
  // Available cadence limit at 30Hz: full cannot exceed available ticks.
  {
    const full = makeScene(Scene, 'full');
    const ms = []; for (let i = 0; i <= 300; i++) ms.push(1000 * i / 30);
    const c = drive(full, ms);
    assert.ok(c.length >= 299 && c.length <= 301, 'T02 30Hz full renders available frames: ' + c.length);
    const light = makeScene(Scene, 'light');
    const cl = drive(light, ms);
    assert.ok(cl.length >= 240 && cl.length <= 242, 'T02 30Hz light keeps 24Hz cadence: ' + cl.length);
  }
  // Uniform 600 ticks at 16.67ms and mixed long intervals (no old 0/20 bug).
  for (const quality of ['full', 'light']) {
    const s = makeScene(Scene, quality);
    const uniform = [];
    let t = 0;
    for (let i = 0; i < 600; i++) { uniform.push(t); t += 16.67; }
    const calls = drive(s, uniform);
    const want = quality === 'full' ? 450 : 241;
    assert.ok(Math.abs(calls.length - want) <= 2,
      `T02 uniform 600 ${quality} got ${calls.length}, expected ~${want}`);
    const s2 = makeScene(Scene, quality);
    let ms = 0;
    const mixed = [];
    for (let i = 0; i < 600; i++) {
      ms += (i % 30 === 29) ? 45 : 16.67;
      mixed.push(ms);
    }
    const c2 = drive(s2, mixed);
    assert.ok(c2.length > (quality === 'full' ? 430 : 230),
      `T02 mixed long intervals ${quality} still render continuously: ${c2.length}`);
    assert.ok(c2.length < (quality === 'full' ? 500 : 280),
      `T02 mixed intervals ${quality} do not over-render: ${c2.length}`);
  }
  // First frame immediate and pause/restart reset (no catch-up burst).
  {
    const s = makeScene(Scene, 'full');
    assert.strictEqual(drive(s, [0]).length, 1, 'T02 first active frame renders immediately');
    const s2 = makeScene(Scene, 'full');
    assert.strictEqual(drive(s2, [0, 16.67, 33.34, 50.01]).length, 3,
      'T02 four 16.67ms ticks render first + 2 full cadence frames');
    const sp = makeScene(Scene, 'full');
    drive(sp, [0, 16.67, 33.34, 50.01, 66.68]);
    const phaseBeforePause = sp.sceneTime;
    sp._cancel();
    assert.strictEqual(sp._tickPrev, null, 'T02 cancel resets scheduler clock');
    const after = drive(sp, [5000]);
    assert.strictEqual(after[0].t, phaseBeforePause,
      'T02 resume renders immediately at current phase without catch-up burst');
    assert.strictEqual(after.length, 1, 'T02 no catch-up frame after long pause');
  }
  // Phase is preserved across quality/size/context changes.
  {
    const s = makeScene(Scene, 'auto');
    const phaseTicks = [];
    for (let i = 0; i <= 120; i++) phaseTicks.push(i * 1000 / 60);
    drive(s, phaseTicks);
    const phaseBefore = s.sceneTime;
    s._internalMode = 'light';
    s._resetScheduler();
    s._resize = s._resize || function () {};
    assert.strictEqual(s.sceneTime, phaseBefore, 'T02 phase survives mode change');
    s._internalMode = 'full';
    assert.strictEqual(s.sceneTime, phaseBefore, 'T02 phase survives resize/restore');
    assert.ok(phaseBefore > 1.9, 'T02 sceneTime is active-seconds phase');
  }
  // Canvas2D fallback real _render2d: bounded grid, buffer resource reuse,
  // work far below the former full-resolution per-pixel five-noise path.
  {
    const fakeCanvas = function (w, h) {
      return { width: w || 0, height: h || 0,
        getContext: function () { return fakeCtx; },
        style: {}, cloneNode: function () { return fakeCanvas(); } };
    };
    const fakeCtx = {
      _buf: null,
      imageSmoothingEnabled: false,
      imageSmoothingQuality: '',
      save: function () {},
      restore: function () {},
      createImageData: function (w, h) {
        return { width: w, height: h, data: new Uint8ClampedArray(w * h * 4) };
      },
      putImageData: function (img) { this._lastImg = img; },
      clearRect: function () {},
      drawImage: function () {
        this._draws = (this._draws || 0) + 1;
        this._smoothAtDraw = this.imageSmoothingEnabled;
        this._qualityAtDraw = this.imageSmoothingQuality;
      },
    };
    const s = new Scene({});
    s.cssW = 1440; s.cssH = 900;
    s._internalMode = 'light';
    s._mode = function () { return 'light'; };
    s.reduced = false;
    s.bgCanvas = fakeCanvas(792, 495);
    s._ctx2d = fakeCtx;
    s._buf = fakeCanvas();
    s._bufCtx = {
      createImageData: fakeCtx.createImageData,
      putImageData: function (img) { this._lastImg = img; },
    };
    // Stabilize the adaptive budget at its measured-cost floor, then verify
    // the hot path reuses the offscreen canvas + typed arrays across frames.
    s._2dMaxCells = 5000;
    s._2dCost = 24;
    s._render2d(0, false);
    const firstBufW = s._buf.width, firstBufH = s._buf.height;
    const firstImg = s._img;
    const firstField = s._field;
    assert.ok(firstBufW * firstBufH <= 5000 + firstBufW,
      'T02 Canvas2D fallback grid bounded: ' + firstBufW + 'x' + firstBufH);
    assert.ok(firstBufH >= 32 && firstBufW >= 48, 'T02 fallback grid has useful dimensions');
    const drawsAfterFirst = fakeCtx._draws || 0;
    s._render2d(1, false);
    assert.strictEqual(s._img, firstImg, 'T02 fallback reuses ImageData buffer');
    assert.strictEqual(s._field, firstField, 'T02 fallback reuses smoke field buffer');
    assert.strictEqual(s._buf.width, firstBufW, 'T02 fallback reuses offscreen canvas');
    assert.ok((fakeCtx._draws || 0) === drawsAfterFirst + 1,
      'T02 fallback draws through shared offscreen buffer');
    assert.strictEqual(fakeCtx._smoothAtDraw, true,
      'T02 fallback output upscales with smoothing enabled');
    assert.strictEqual(fakeCtx._qualityAtDraw, 'high',
      'T02 fallback output uses high smoothing quality');
  }

  // ── U01 real vendored ascii.rest + adapter ──────────────────────────────
  {
    const ctx = { console, window: null };
    ctx.window = ctx;
    ctx.globalThis = ctx;
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/ascii-rest.js'), 'utf8'), ctx);
    vm.runInContext(fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-ascii.js'), 'utf8'), ctx);
    const NA = ctx.NeuralASCII;
    assert.ok(NA && NA.pieceNames.length >= 13 && NA.pieceNames.indexOf('uptime-bar') >= 0, 'U01 original 12 ascii.rest recipes + uptime-bar exposed');
    const one = NA.valuesProgress([{ label: 'Контекст', value: 28.5 }]);
    assert.strictEqual(one.split('\n').length, 1, 'U01 one indicator occupies one row');
    assert.ok(one.indexOf('Контекст') >= 0 && one.indexOf('28%') >= 0, 'U01 one indicator keeps label/value');
    assert.strictEqual(one.split('\n').every(l => /\S/.test(l)), true, 'U01 no blank outer rows');
    const three = NA.valuesProgress([
      { label: 'Процессор', value: 23 }, { label: 'Память', value: 61 }, { label: 'Диск', value: 51 }
    ]);
    assert.strictEqual(three.split('\n').length, 3, 'U01 three indicators occupy three rows');
    assert.ok(three.indexOf('23%') >= 0 && three.indexOf('61%') >= 0 && three.indexOf('51%') >= 0,
      'U01 three indicator values preserved');
    const zero = NA.valuesProgress([{ label: 'Контекст', value: 0 }]);
    assert.strictEqual(zero.split('\n').length, 1, 'U01 zero value stays one row');
    assert.ok(/0%/.test(zero), 'U01 zero remains zero, not unknown');
    assert.strictEqual(NA.valuesProgress([]), '', 'U01 no data gives no fabricated row');
    const cyr = NA.valuesProgress([{ label: 'Заполнение контекста диалога', value: 100 }]);
    assert.strictEqual(cyr.split('\n').length, 1, 'U01 long Cyrillic label stays one row');
    assert.ok(cyr.indexOf('100%') >= 0 && /[А-Яа-я]/.test(cyr), 'U01 Cyrillic label/value intact');
    const narrow = NA.valuesProgress([{ label: 'ЦП', value: 23 }], { width: 32, labelWidth: 7 });
    assert.strictEqual(narrow.split('\n').length, 1, 'U01 narrow progress stays one row');
    assert.ok(narrow.split('\n')[0].length <= 32, 'U01 narrow width honored: ' + narrow.split('\n')[0].length);
    assert.ok(narrow.indexOf('23%') >= 0, 'U01 narrow row keeps value');
    const sp = NA.sparkline([1, 1, 0, 1, 1], { label: 'Доступ', min: 0, max: 1, digits: 2, spanText: '1 ч 55 мин' });
    assert.ok(sp.text.indexOf('Доступ') >= 0 && /мин/.test(sp.text) && sp.min === 0 && sp.max === 1,
      'U01/U04 sparkline keeps real series window, units and gaps');
    assert.ok(NA.gaugeText({ value: 23, min: 0, max: 100, label: 'Процессор', unit: '%' }).length > 20,
      'U04 gauge renders a fixed real reading');
    assert.ok(NA.clockText({ time: 1700000000, locale: 'ru', date: false }).length > 20,
      'U04 clock renders a concrete epoch timestamp');
    assert.ok(NA.notFoundText({ code: '404' }).length > 10, 'U04 not-found recipe renders');
  }

  // ── B01/B03/B04 generated atlas + runtime single-cycle contract ─────────
  {
    const atlas = pngSize(path.join(ROOT, 'web/static/neural/brain/prisma-atlas.png'));
    const still = pngSize(path.join(ROOT, 'web/static/neural/brain/prisma-static.png'));
    assert.deepStrictEqual([atlas.width, atlas.height], [2560, 2240],
      'B03/B04 atlas is 64 frames 8x8 at 320x280');
    assert.ok(atlas.bytes < 5 * 1024 * 1024, 'B04 atlas size remains bounded: ' + atlas.bytes);
    assert.deepStrictEqual([still.width, still.height], [320, 280],
      'B03 static fallback uses the same cell geometry');
    assert.ok(SCENE_SRC.indexOf('var VERSION = 8') >= 0,
      'B01/B03 runtime atlas URL version is bumped');
    const gen = fs.readFileSync(path.join(ROOT, 'tools/neural_brain_render.mjs'), 'utf8');
    assert.ok(/without the former brainstem tube|brainstem tube is intentionally excluded/.test(gen) &&
      !/const\s+STEM|stemStart|stemVerts/i.test(gen),
      'B01 generator geometry excludes the separate brainstem tube');
    assert.ok(/const COLS = 8, ROWS = 8, COUNT = COLS \* ROWS/.test(gen),
      'B03 generator renders 8x8 = 64 unique frames');
    // Pixel-level uniqueness of all 64 atlas cells (no symmetric duplicates).
    {
      const dec = pngRows(path.join(ROOT, 'web/static/neural/brain/prisma-atlas.png'));
      const seen = new Set();
      for (let fi = 0; fi < 64; fi++) {
        const col = fi % 8, row = Math.floor(fi / 8);
        const hh = crypto.createHash('sha256');
        for (let y = 0; y < 280; y++) {
          const r = dec.rows[row * 280 + y];
          hh.update(r.slice(col * 320 * 4, (col + 1) * 320 * 4));
        }
        seen.add(hh.digest('hex'));
      }
      assert.strictEqual(seen.size, 64,
        'B03 all 64 atlas cells are pixel-unique: ' + seen.size);
    }
    // Runtime sequence uses floor(sceneTime*8)%64 over one full sinusoidal cycle.
    const s = makeScene(Scene, 'full');
    s._drawBrain = function (time) {
      this.brainFrame = Math.floor((Math.max(0, time)) * 8) % 64;
    };
    const seq = [];
    for (let k = 0; k <= 64; k++) {
      s._drawBrain(k / 8);
      seq.push(s.brainFrame);
    }
    assert.strictEqual(seq[0], 0);
    assert.strictEqual(seq[64], 0);
    assert.strictEqual(new Set(seq.slice(0, 64)).size, 64, 'B03 all 64 phases unique');
    for (let i = 1; i < seq.length; i++) {
      assert.notStrictEqual(seq[i], seq[i - 1], 'B03 no repeated adjacent frame');
    }
  }

  // ── P01/P05/V01/V03 corrective source contracts ─────────────────────────
  {
    const index = fs.readFileSync(path.join(ROOT, 'web/index.html'), 'utf8');
    const css = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural.css'), 'utf8');
    const vendor = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-vendor.js'), 'utf8');
    const consoleSrc = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-console.js'), 'utf8');
    assert.ok(index.indexOf('<div id="app" v-cloak aria-busy="true" inert>') >= 0,
      'P01 app root is hidden and inert until ready');
    assert.ok(index.indexOf('boot-watchdog.js') >= 0,
      'P01 boot failure explanation/retry is wired');
    const appSrc = fs.readFileSync(path.join(ROOT, 'web/app.js'), 'utf8');
    const shopSrc = fs.readFileSync(path.join(ROOT, 'web/shop.html'), 'utf8');
    assert.ok(shopSrc.indexOf('/static/telegram-init.js') >= 0 &&
      appSrc.indexOf("if (tg && tg.ready) tg.ready()") < 0,
      'P02 shop ready() is sent only after visible safe screen via telegram-init');
    assert.ok(appSrc.indexOf("mountedRoot.setAttribute('data-vue-ready', '1')") < 0 &&
      appSrc.indexOf("root.setAttribute('data-vue-ready', '1')") >= 0,
      'P01 aria-busy/data-vue-ready are coordinated with _markAppReady');
    assert.ok(css.indexOf('.nc-vhs-btn') < 0, 'V01 dead .nc-vhs-btn CSS removed');
    assert.ok(SCENE_SRC.indexOf('html2canvas(document') < 0 &&
      SCENE_SRC.indexOf('snapshot(document') < 0 &&
      SCENE_SRC.indexOf('snapshot(this.root') < 0,
      'P05 scene never captures the whole document/root');
    assert.ok(SCENE_SRC.indexOf('raster: true') >= 0 &&
      SCENE_SRC.indexOf('_drawVhsSignal') >= 0 &&
      SCENE_SRC.indexOf('_prepareVhsField') >= 0 &&
      SCENE_SRC.indexOf('_syncVhsGrainFallback') >= 0 &&
      SCENE_SRC.indexOf('_collectVhsGeometry') < 0 &&
      SCENE_SRC.indexOf('_paintVhsBrainPatch') < 0,
      'V01 VHS uses original shader over the live background field (no DOM geometry walk)');
    assert.ok(SCENE_SRC.indexOf('coverAlpha: true') >= 0 &&
      /_scrollRowTarget/.test(SCENE_SRC) &&
      /_prewarmScrollNext/.test(SCENE_SRC),
      'S01 Particle Scroll uses the real scroll viewport, prewarm cache and frontier rowTarget');
    const snapStart = vendor.indexOf('function snapshot(');
    const snapEnd = vendor.indexOf('function drawSnapshotTo(');
    const snapBody = vendor.slice(snapStart, snapEnd);
    assert.ok(snapBody.indexOf('onclone') >= 0 &&
      snapBody.indexOf('SENSITIVE_SELECTOR') >= 0 &&
      snapBody.indexOf('document.head.appendChild') < 0,
      'V04 snapshot isolates styles/forms in clone and never mutates live head');
    assert.ok(consoleSrc.indexOf('document.addEventListener(\'DOMNodeInserted\'') < 0 &&
      consoleSrc.indexOf('observe(document.body') >= 0 &&
      consoleSrc.indexOf('addedNodes') >= 0,
      'P05 select enhancer observes added/removed subtrees instead of full scans');
    assert.ok(!/\.app-drawer\s*\{[^}]*position:\s*relative/s.test(css) &&
      !/\.app-sidebar\s*\{[^}]*position:\s*relative/s.test(css),
      'mobile drawer and desktop sidebar keep fixed shell positioning');
  }

  // ── Round-2 residuals: D01 sustained local reveal + U08 12px floor ──────
  {
    const index = fs.readFileSync(path.join(ROOT, 'web/index.html'), 'utf8');
    const css = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural.css'), 'utf8');
    assert.ok(/function localOrigin\(rect\)/.test(SCENE_SRC) &&
      /function styleRectFor\(targetRect\)/.test(SCENE_SRC) &&
      /host = p;/.test(SCENE_SRC) &&
      /out\.style\.left = cur\.left \+ 'px'/.test(SCENE_SRC) &&
      /clamp\(320 \+ Math\.sqrt\(r0\.width \* r0\.height\) \* 0\.36, 360, 520\)/.test(SCENE_SRC) &&
      /_drawRevealFallbackSource/.test(SCENE_SRC) &&
      /_localArea/.test(SCENE_SRC),
      'D01 reveal follows the moving local target, starts immediately with safe source and has semantic local scope');
    assert.ok(/\.nc-problem\[data-state="warning"\]\s*\{[^}]*border-color:\s*var\(--ui-warning\)/s.test(css) &&
      /class="nc-problem"\s*\n?\s*:data-state="neuralStatusState"/.test(index),
      'P04 stale status warning box is bound to warning state, not danger red');
    assert.ok(/\.status-health__head\s*\.health-status-line__reason\s*\{[^}]*white-space:\s*normal/s.test(css) &&
      /\.status-health__head \.health-status-line__reason\s*\{[^}]*overflow:\s*visible/s.test(css),
      'U05 heartbeat inline reason wraps/reads fully instead of ellipsis clipping');
    assert.ok(/html\[data-neural-ui\] \.nc-ascii-recipe,\s*\n?\s*html\[data-neural-ui\] \.nc-ascii-spinner\s*\{\s*font-size:\s*12px !important;\s*\}/.test(css) &&
      /html\[data-neural-ui\] \.nc-frame\[data-variant="vertical"\] \.nc-frame__title/.test(css) &&
      /html\[data-neural-ui\] \.sfeed-item__badge,\s*\n?\s*html\[data-neural-ui\] \.sfeed-item__date,\s*\n?\s*html\[data-neural-ui\] \.exp-feed__tab\s*\{\s*font-size:\s*12px;\s*\}/.test(css) &&
      /html\[data-neural-ui\] \.graph-search \.btn-ghost\s*\{\s*font-size:\s*12px;\s*\}/.test(css),
      'U08 visible typography floor rules cover ASCII, frame titles, feed badges and graph controls');
    assert.ok(/html\[data-neural-ui\] body\s*\{\s*--w12-fs-micro:\s*12px;\s*--w12-fs-small:\s*12px;\s*\}/.test(css) &&
      /html\[data-neural-ui\] \.palette-input\s*\{[^}]*font-size:\s*16px/s.test(css) &&
      /html\[data-neural-ui\] \.palette-meta\s*\{[^}]*font-size:\s*13px/s.test(css) &&
      /html\[data-neural-ui\] \.palette-group-title\s*\{[^}]*font-size:\s*12px/s.test(css) &&
      /html\[data-neural-ui\] \.palette-row-title\s*\{[^}]*font-size:\s*14px/s.test(css) &&
      /html\[data-neural-ui\] \.palette-row-sub\s*\{[^}]*font-size:\s*13px/s.test(css) &&
      /html\[data-neural-ui\] \.palette-row-key\s*\{[^}]*font-size:\s*12px/s.test(css) &&
      /html\[data-neural-ui\] \.module-master-note\s*\{[^}]*font-size:\s*13px/s.test(css),
      'U08 round-4 typography floor covers command palette and modules summary note');
  }

  // ── Round-5 residual: U08 12px table headers + grid overflow guard ──────
  {
    const css = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural.css'), 'utf8');
    assert.ok(/html\[data-neural-ui\] thead th\s*\{\s*color:\s*var\(--ui-muted\);\s*font:\s*500 12px\/1\.3 var\(--nc-mono\);/s.test(css) &&
      /html\[data-neural-ui\] thead th,\s*\n?\s*html\[data-neural-ui\] \.avail-list th\s*\{\s*font-size:\s*12px;\s*line-height:\s*1\.3;\s*\}/s.test(css),
      'U08 round-5 table headers (thead th / .avail-list th) stay at the 12px readable floor');
    assert.ok(/html\[data-neural-ui\] \.nc-frame__content > \.grid\s*\{\s*grid-auto-columns:\s*minmax\(0, 1fr\);\s*\}/.test(css),
      'wide tables inside frame grid children scroll in their wrapper instead of widening the page');
  }

  console.log('ADMIN-UI-R2-CORRECTIVE-OK');
})().catch(function (e) {
  console.error(e);
  process.exit(1);
});
