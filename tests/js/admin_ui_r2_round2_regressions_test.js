'use strict';
/* ADMIN-UI-R2-CORRECTIVE-02 round-2 regressions for independent verification
 * findings (A-B02/B03/B04, A-Q02, A-S01, A-D01/D02, ASCII-01..12, U02, touch,
 * VHS source tune). Run: node tests/js/admin_ui_r2_round2_regressions_test.js
 * Expected marker: ADMIN-UI-R2-ROUND2-REGRESSIONS-OK
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const zlib = require('zlib');
const crypto = require('crypto');
const assert = require('assert');
const ROOT = process.env.ADMINBOT_TEST_ROOT || path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const SCENE = read('web/static/neural/neural-scene.js');
const CSS = read('web/static/neural/neural.css');
const INDEX = read('web/index.html');
const APP = read('web/app.js');
const ASCII_JS = read('web/static/neural/neural-ascii.js');
const CONSOLE_JS = read('web/static/neural/neural-console.js');
const BUNDLE = read('web/static/neural/vendor/ascii-rest.js');
const GEN = read('tools/neural_brain_render.mjs');
const PROV_CANVAS = read('web/static/neural/vendor/canvas-ui/PROVENANCE.md');
const PROV_ASCII = read('web/static/neural/vendor/ascii-rest/PROVENANCE.md');

function loadScene() {
  const marker = '  root.NeuralScene = {';
  const sandbox = {
    console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8ClampedArray, Float32Array, Uint8Array, Promise, Map, WeakMap, Set, WeakSet,
    setTimeout: () => 0, clearTimeout: () => {}, performance: { now: () => 0 },
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    document: { hidden: false, addEventListener() {}, removeEventListener() {},
      querySelector() { return null; }, querySelectorAll() { return []; },
      createElement() { return { style: {}, getContext() { return null; }, setAttribute() {}, appendChild() {} }; } },
    window: null,
  };
  sandbox.window = sandbox; sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(SCENE.replace(marker, '  root.__TestScene = Scene;\n' + marker), sandbox, { filename: 'neural-scene.js' });
  return { sandbox, Scene: sandbox.__TestScene };
}
function makeScene(Scene) {
  const s = new Scene({});
  s.visible = true; s.reduced = false; s._internalMode = null; s._autoMode = 'full';
  s._frameWarmupUntil = 0; s._sceneStartedAt = 0; s.frameTimes = []; s.effectTimes = [];
  s._budget = { thread: 0, vhs: 0, scroll: 0, decrypt: 0 }; s._reasons = [];
  s._budgetChangedAt = 0; s._autoCooldownUntil = 0; s.slowSince = 0; s.fastSince = 0;
  s.sceneTime = 5; s.stats = {}; s._emitSystemMode = () => {};
  s._resizeTargets = () => {}; s._resizeVhs = () => {}; s._applyVhs = () => {};
  s._renderStatic = () => {}; s._updateVhsSourceIfNeeded = () => {};
  s.vendor = s.vendor || {};
  return s;
}
function png(file) {
  const b = fs.readFileSync(path.join(ROOT, file));
  let pos = 8, w = 0, h = 0; const idat = [];
  while (pos < b.length) {
    const len = b.readUInt32BE(pos); const type = b.slice(pos + 4, pos + 8).toString('ascii');
    const data = b.slice(pos + 8, pos + 8 + len);
    if (type === 'IHDR') { w = data.readUInt32BE(0); h = data.readUInt32BE(4); }
    if (type === 'IDAT') idat.push(data);
    pos += 12 + len;
  }
  const raw = zlib.inflateSync(Buffer.concat(idat)); const stride = w * 4 + 1; const rows = [];
  for (let y = 0; y < h; y++) rows.push(raw.slice(y * stride + 1, (y + 1) * stride));
  return { w, h, rows };
}

// ── 1. Prisma brain: NaN/vertex fix, zero opaque black, full silhouette, noise
assert.ok(/cbRidge/.test(GEN) &&
  /verts\.push\(\[x, y, z, rr, 0\.08 \* Math\.max\(0, cp\), cbRidge\]\)/.test(GEN) &&
  /opaque black pixels/.test(GEN),
  'A-B02/B03 cerebellum vertex has ridge component and generator rejects black opaque pixels');
assert.ok(SCENE.indexOf("data[o] = data[o + 1] = data[o + 2] = data[o + 3] = 0") >= 0 &&
  SCENE.indexOf('signal < 0.135') >= 0 &&
  /\.nc-brain__noise[\s\S]{0,220}inset:\s*0\s*!important/.test(CSS) &&
  CSS.indexOf('inset: 16px') < 0, 'A-B03 sparse fine cold noise field without dark inset box');
{
  const still = png('web/static/neural/brain/prisma-static.png');
  const atlas = png('web/static/neural/brain/prisma-atlas.png');
  const count = (rows, x0, y0) => {
    let black = 0, partial = 0, opaque = 0, lower = 0, minX = 320, maxX = 0, minY = 280, maxY = 0;
    for (let y = 0; y < 280; y++) for (let x = 0; x < 320; x++) {
      const r = rows[y0 + y], o = (x0 + x) * 4, a = r[o + 3];
      if (a > 8) {
        if (x < minX) minX = x; if (x > maxX) maxX = x;
        if (y < minY) minY = y; if (y > maxY) maxY = y;
        if (y > 150 && a === 255) lower++;
      }
      if (a === 255) {
        opaque++;
        if (r[o] < 12 && r[o + 1] < 12 && r[o + 2] < 12) black++;
      } else if (a > 8) partial++;
    }
    return { black, partial, opaque, lower, minX, maxX, minY, maxY };
  };
  const st = count(still.rows, 0, 0);
  assert.strictEqual(st.black, 0, 'A-B02/B03 zero opaque pure-black static poster pixels');
  assert.ok(st.partial > 400 && st.opaque > 10000, 'A-B02 soft alpha edge + solid body');
  assert.ok(st.lower > 1500, 'A-B02 full rounded lower brain volume has colored opaque pixels: ' + st.lower);
  assert.ok((st.maxX - st.minX + 1) / 320 >= 0.5 && (st.maxY - st.minY + 1) / 280 >= 0.42,
    'A-B02 full rounded silhouette bbox');
  const seen = new Set();
  for (let fi = 0; fi < 64; fi++) {
    const col = fi % 8, row = Math.floor(fi / 8);
    const c = count(atlas.rows, col * 320, row * 280);
    assert.strictEqual(c.black, 0, 'A-B02/B04 frame ' + fi + ' zero opaque black pixels');
    const h = crypto.createHash('sha256');
    for (let y = 0; y < 280; y++) h.update(atlas.rows[row * 280 + y].slice(col * 1280, (col + 1) * 1280));
    seen.add(h.digest('hex'));
  }
  assert.strictEqual(seen.size, 64, 'A-B04 64 unique frames');
}
{
  const { Scene } = loadScene();
  const s = makeScene(Scene);
  const data = new Uint8ClampedArray(192 * 160 * 4);
  s.noiseCanvas = { width: 192, height: 160 };
  s.noiseCtx = { createImageData: (w, h) => ({ width: w, height: h, data }),
    putImageData: () => {} };
  s._drawBrainNoise(1.25, true);
  let nonzero = 0, sumRGB = 0, maxRGB = 0, opaqueCount = 0;
  for (let i = 0; i < data.length; i += 4) {
    const a = data[i + 3];
    if (a > 0) nonzero++;
    if (a > 240) opaqueCount++;
    const sRGB = data[i] + data[i + 1] + data[i + 2];
    sumRGB += sRGB; if (sRGB > maxRGB) maxRGB = sRGB;
  }
  const n = data.length / 4;
  assert.ok(nonzero > 100 && nonzero / n < 0.85, 'A-B03 sparse noise not all-pixel nonzero: ' + (nonzero / n).toFixed(2));
  assert.ok(sumRGB / n < 130 && maxRGB <= 420, 'A-B03 controlled cold low-contrast noise field');
  assert.ok(opaqueCount < n * 0.25, 'A-B03 no heavy opaque cloud plate');
}

// ── 2. Q02 continuous recovery + scroll cache preserve/split strips
{
  const { Scene } = loadScene();
  const s = makeScene(Scene);
  s._budget = { thread: 2, vhs: 2, scroll: 2, decrypt: 2 };
  s._autoMode = 'light';
  let fullAt = null;
  for (let f = 0; f < 2100; f++) {
    const ms = f * 16.7;
    s.frameTimes.push(16.7); if (s.frameTimes.length > 120) s.frameTimes.shift();
    s.effectTimes.push(1.5); if (s.effectTimes.length > 60) s.effectTimes.shift();
    s._autoTune(ms, 16.7);
    if (fullAt == null && s._autoMode === 'full') fullAt = ms;
  }
  assert.ok(fullAt != null && s._mode() === 'full',
    'A-Q02 continuous fast frames recover light -> full');
  assert.deepStrictEqual(s._budget, { thread: 0, vhs: 0, scroll: 0, decrypt: 0 });

  const s2 = makeScene(Scene);
  const snap = { width: 10, height: 10 };
  s2._scrollCache = new Map([['k', snap]]);
  s2._scrollCachePixels = 100;
  s2.vendor = { scrollEngine: { setOptions() {} } };
  let invalidated = 0;
  s2._invalidateScrollCache = () => { invalidated++; };
  s2._applyBudgetLevel('scroll', 2, 'test');
  assert.strictEqual(invalidated, 0, 'A-Q02 scroll budget shift preserves prewarmed cache');
  assert.strictEqual(s2._scrollCache.get('k'), snap);
  assert.ok(SCENE.indexOf('surfaceOnly: true') >= 0 && SCENE.indexOf('walkStrips') >= 0 &&
    SCENE.indexOf('No safe child strips: capture the long block itself') >= 0,
    'A-S01/S02 stripOnly long parents split into real child strips');
}

// ── 3. Decrypt: opaque structured cipher, input-safe dialogs, snapshot timing
{
  const { Scene } = loadScene();
  // opaque fallback fill + no holes for route reveals; explicit holes for dialogs
  function runFallback(inputSafe) {
    const calls = [];
    const ctx = {
      setTransform() {}, clearRect() {}, save() {}, restore() {}, beginPath() {},
      rect() {}, clip() {}, strokeRect(...a) { calls.push(['stroke', this.globalCompositeOperation, this.fillStyle]); },
      fillRect(x, y, w, h) {
        calls.push([this.globalCompositeOperation, this.fillStyle, x, y, w, h]);
      },
      drawImage() {},
      globalCompositeOperation: 'source-over', globalAlpha: 1, fillStyle: '', strokeStyle: '', lineWidth: 1,
    };
    const src = { width: 0, height: 0, getContext: () => ctx };
    const input = { getBoundingClientRect: () => ({ left: 110, top: 70, right: 310, bottom: 110, width: 200, height: 40 }) };
    const target = {
      getBoundingClientRect: () => ({ left: 100, top: 100, right: 500, bottom: 300, width: 400, height: 200 }),
      querySelectorAll: (sel) => (inputSafe && sel.indexOf('input') >= 0 ? [input] : []),
      childNodes: [], children: [],
    };
    const obj = { _styleForScroll: () => ({ bg: 'rgba(16, 18, 22, 0.8)', border: '', bw: 0 }) };
    Scene.prototype._drawRevealFallbackSource.call(obj, src, target,
      { left: 100, top: 100, right: 500, bottom: 300, width: 400, height: 200 }, 1, inputSafe);
    return calls;
  }
  const routeCalls = runFallback(false);
  assert.strictEqual(routeCalls[0][1], '#08090b', 'A-D01 opaque cipher base is painted first');
  assert.ok(routeCalls[0][4] >= 300 && routeCalls[0][5] >= 150, 'A-D01 base fills whole local target');
  assert.ok(!routeCalls.some((c) => c[0] === 'destination-out'), 'A-D01 route cipher has no native text holes');
  const dialogCalls = runFallback(true);
  const erase = dialogCalls.find((c) => c[0] === 'destination-out');
  assert.ok(erase && erase[1] === '#000', 'A-D02 input-safe dialog punches opaque input hole');
  assert.ok(SCENE.indexOf('totalDur - 45') >= 0 && SCENE.indexOf('elapsed > 260') < 0,
    'A-D01 snapshot refinement not discarded at 260ms');
  assert.ok(SCENE.indexOf('.model-task-drawer__head') >= 0 &&
    SCENE.indexOf('.palette-panel') >= 0 &&
    APP.indexOf('inputSafe: dialogShell') >= 0 &&
    APP.indexOf('dialogShell') >= 0,
    'A-D02 palette shell + model-task drawer header reveal with input-safe typing');

  // focus event keeps input-safe shell; typing/copy still cancels regionally.
  const { Scene: S2 } = loadScene();
  let cleared = 0;
  const item = { inputSafe: true, _cleaned: false, rect: { left: 0, top: 0, right: 100, bottom: 100 },
    target: { contains: () => true } };
  const scene = {
    vendor: { revealItems: [item], revealPending: [], revealCleanups: [] },
    _revealTarget: null, _transitionOwner: 'decrypt',
    _clearRevealItem: () => { cleared++; },
  };
  S2.prototype._cancelRevealTransitions.call(scene, false,
    { left: 0, top: 0, right: 100, bottom: 100 }, { focusOnly: true, inputEl: {} });
  assert.strictEqual(cleared, 0, 'A-D02 opening focus does not kill input-safe dialog reveal');
  S2.prototype._cancelRevealTransitions.call(scene, false,
    { left: 0, top: 0, right: 100, bottom: 100 }, { focusOnly: false, inputEl: {} });
  assert.strictEqual(cleared, 1, 'A-D02 actual input/copy still cancels regionally');
}

// ── 4. VHS source tune
assert.ok(/if \(it\.bw > 0\)/.test(SCENE) &&
  SCENE.indexOf('rgb(229, 231, 235)') >= 0 &&
  /globalAlpha = 0\.34/.test(SCENE),
  'A-V01 no invented bright borderless outlines; hatch amplitude reduced');

// ── 5. ASCII coordinator timebase + phase continuity + widgets
{
  const listeners = {};
  let rafQ = [], rafId = 1, nowVal = 0;
  const ctx = {
    console, Math, Date, Number, String, Array, Object, Boolean, JSON, Uint8Array, RegExp, Error,
    performance: { now: () => nowVal },
    requestAnimationFrame: (fn) => { rafQ.push({ id: rafId, fn }); return rafId++; },
    cancelAnimationFrame: (id) => { rafQ = rafQ.filter((x) => x.id !== id); },
    IntersectionObserver: class { constructor(cb) { this.cb = cb; } observe() {} unobserve() {} disconnect() {} },
    document: {
      hidden: false,
      addEventListener: (t, fn) => { listeners[t] = (listeners[t] || []).concat(fn); },
      removeEventListener: () => {},
      querySelector: () => null,
      getComputedStyle: () => ({ fontSize: '12px' }),
    },
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  };
  ctx.window = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(BUNDLE, ctx, { filename: 'ascii-rest.js' });
  vm.runInContext(ASCII_JS, ctx, { filename: 'neural-ascii.js' });
  const el = { tagName: 'PRE', textContent: '', clientWidth: 500,
    parentElement: { clientWidth: 500 } };
  const stop = ctx.NeuralASCII.mount(el, 'heartbeat',
    { series: [0.2, 0.5], value: 50, label: 'CPU', unit: '%', state: 'healthy' },
    { fps: 25 });
  function step(t) {
    nowVal = t;
    const q = rafQ.slice(); rafQ = [];
    for (const x of q) x.fn(t);
  }
  const t0 = performance.now ? 0 : 0;
  for (let i = 0; i < 36; i++) step(i * 83); // 12.1 Hz rAF like software capture
  const e1 = ctx.NeuralASCII.coordinator.entries().find((x) => x.name === 'heartbeat');
  assert.ok(e1 && e1.t > 2.4 && e1.t < 3.4,
    'ASCII-01/02 logical t tracks wall time at low rAF: ' + (e1 && e1.t));
  const tBefore = e1.t;
  stop.update({ series: [0.2, 0.5], value: 50, label: 'CPU', unit: '%', state: 'healthy' });
  const e2 = ctx.NeuralASCII.coordinator.entries().find((x) => x.name === 'heartbeat');
  assert.strictEqual(e2.t, tBefore, 'ASCII-02 same-options refresh preserves phase');
  stop.update({ series: [0.2, 0.5], value: 67, label: 'CPU', unit: '%', state: 'healthy' });
  const e3 = ctx.NeuralASCII.coordinator.entries().find((x) => x.name === 'heartbeat');
  assert.ok(Math.abs(e3.t - tBefore) < 1e-9, 'ASCII-02 options update preserves continuous phase');
  step(37 * 83);
  const e4 = ctx.NeuralASCII.coordinator.entries().find((x) => x.name === 'heartbeat');
  assert.ok(e4.t > tBefore, 'ASCII-02 coord keeps advancing after options update');
  stop();
  assert.ok(!/steps > 1 \? frameMs \/ 1000 : dt \/ 1000/.test(ASCII_JS),
    'ASCII-01 old double-timebase removed');
  assert.ok(/renderRecipe: function \(\) \{\s*var el = this\.\$refs\.el;/.test(CONSOLE_JS) &&
    !/renderRecipe: function \(\) \{\s*this\.cleanup\(\);/.test(CONSOLE_JS) &&
    /if \(this\._handle && this\._handle\.update[\s\S]{0,240}this\._handle\.update\(opts\);\s*return;/.test(CONSOLE_JS),
    'ASCII-02/09 console preserves mount handle/phase across options refresh');

  // gauge spring frame sequence from previous real value to new value
  const gauge = ctx.AsciiRest.pieces.gauge.default(
    { label: 'Процессор', unit: '%', min: 0, max: 100, value: 72, fromValue: 23 });
  const frames = [0, 0.1, 0.2, 0.35, 0.5, 0.8, 1.2].map((t) => gauge(t));
  assert.ok(new Set(frames).size >= 5, 'ASCII-07 gauge spring animates distinct frames');
  assert.notStrictEqual(frames[0], frames[frames.length - 1], 'ASCII-07 gauge settles to new value');
  const uptime = ctx.AsciiRest.pieces['uptime-bar'].default;
  const buckets = [];
  for (let i = 0; i < 288; i++) buckets.push({ ts: Date.now() - (288 - i) * 300000,
    status: i < 40 ? null : (i % 29 === 0 ? 'down' : 'up') });
  const upTxt = uptime({ buckets, label: 'Бот', cols: 32 })(0);
  assert.ok(upTxt.indexOf('неизвестно: 40') >= 0 && upTxt.indexOf('288') >= 0 &&
    upTxt.indexOf('32') >= 0 && upTxt.indexOf('60 из 60') < 0,
    'ASCII-07/08 uptime aggregates all real intervals, counts unknown honestly');
  for (const line of upTxt.split('\n')) assert.strictEqual(line.length, 32,
    'ASCII-08 responsive uptime width exactly fits host');
}

// ── 6. UI/data/accessibility
assert.ok(/\.nc-ai-loading \.nc-ascii-recipe,[\s\S]{0,450}max-height:\s*none/.test(CSS) &&
  /\.nc-map-skeleton \.nc-ascii-recipe[\s\S]{0,120}max-height:\s*none/.test(CSS) &&
  /\.nc-module-loading \.nc-ascii-recipe[\s\S]{0,120}max-height:\s*none/.test(CSS),
  'ASCII-07 skeleton shimmer no longer clipped');
assert.ok(APP.indexOf('state: \'error\'') >= 0 &&
  APP.indexOf("if (this.cogLoadError && !this.cognitionGraphData)") >= 0 &&
  APP.indexOf('e.status === 503) {\n            this.cogLoadError = null') < 0 &&
  APP.indexOf('this._cogGraphBusyChat === chatId && this._cogGraphBusyGen === gen') >= 0,
  'U02 cognitive map error state for 503/500/network + owner-token stale race guard');
assert.ok(APP.indexOf('if (!this.cogLoadError') < 0 &&
  /_armHeartbeatTipOutside/.test(APP) && /onHeartbeatTouch/.test(APP) &&
  INDEX.indexOf('@touchstart.passive="onHeartbeatTouch()"') >= 0 &&
  INDEX.indexOf('onHeartbeatMouseLeave') >= 0,
  'ASCII-03/08 one-tap heartbeat tooltip with outside/Esc close');
assert.ok(INDEX.indexOf('class="spinner') < 0 &&
  /memoryYearCoverageLoading[\s\S]{0,220}recipe="spinners"/.test(INDEX) &&
  /\.boot-splash__retry[\s\S]{0,90}min-height:\s*44px/.test(CSS) &&
  /@media \(pointer: coarse\) \{[\s\S]{0,2000}html\[data-neural-ui\] button[\s\S]{0,2000}min-height:\s*44px/.test(CSS),
  'ASCII-06/07/U01 legacy spinner markup removed, boot retry and coarse actions >=44px');
assert.ok(APP.indexOf('sameRecent') >= 0 &&
  APP.indexOf('last.v === realValue') >= 0 &&
  /statusUptimeBuckets: function[\s\S]{0,900}unknown/.test(APP) &&
  APP.indexOf('status: norm') >= 0 &&
  /statusUptimeAria: function[\s\S]{0,900}up \+ degraded \* 0\.5/.test(APP),
  'ASCII-02/07 no double telemetry sample per poll; uptime unknown buckets preserved/aria consistent');
assert.ok(CSS.indexOf('.nc-top-quality') < 0 && CSS.indexOf('.neural-vhs-off') < 0 &&
  CSS.indexOf('.nc-drawer-actions') < 0,
  'Q01/N5 dead CSS selectors removed');
assert.ok(PROV_CANVAS.indexOf('unchanged upstream Vanilla engine') < 0 &&
  PROV_CANVAS.indexOf('ParticleSelectVanilla') >= 0 &&
  PROV_ASCII.indexOf('import') >= 0,
  'Evidence provenance wording corrected for ParticleSelect patch and ASCII import normalization');
console.log('ADMIN-UI-R2-ROUND2-REGRESSIONS-OK');
