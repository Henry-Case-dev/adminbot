'use strict';
/* R05B-BG executable contracts (corrective spec 05 §5 BG1–BG3).
 * BG1: VHS signal uses the live background field copied same-tick into an
 * offscreen buffer at VHS cadence; no DOM/private/self capture, no stale
 * geometry rectangles/brain backing, safe fallback signal, preserved shader.
 * BG2: Canvas2D upscale smoothing high, staggered halftone dots in HATCH_FS,
 * one generated full-screen static fallback grain layer (recreated only on
 * resize, hidden with the engine), no global scroll-effect brightness jumps.
 * Run: node tests/js/r05b_bg_test.js
 * Expected marker: R05B-BG-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const SCENE = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-scene.js'), 'utf8');
const CSS = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural.css'), 'utf8');
const TOOL = fs.readFileSync(path.join(ROOT, 'tools/neural_vhs_grain.mjs'), 'utf8');

function makeCtx2d() {
  return {
    imageSmoothingEnabled: false,
    imageSmoothingQuality: '',
    globalAlpha: 1,
    globalCompositeOperation: 'source-over',
    fillStyle: '', strokeStyle: '', lineWidth: 1,
    _stack: [],
    clears: 0, strokes: 0, fills: 0, draws: [],
    save() { this._stack.push({ a: this.globalAlpha, c: this.globalCompositeOperation }); },
    restore() {
      const s = this._stack.pop();
      if (s) { this.globalAlpha = s.a; this.globalCompositeOperation = s.c; }
    },
    setTransform() {},
    clearRect() { this.clears++; },
    beginPath() {}, moveTo() {}, lineTo() {}, stroke() { this.strokes++; },
    fillRect() { this.fills++; },
    drawImage(src, x, y, w, h) {
      this.draws.push({ src, x, y, w, h, alpha: this.globalAlpha,
        comp: this.globalCompositeOperation, smooth: this.imageSmoothingEnabled,
        quality: this.imageSmoothingQuality });
    },
    createImageData(w, h) {
      return { width: w, height: h, data: new Uint8ClampedArray(w * h * 4) };
    },
    putImageData(img) { this.lastImage = img; },
  };
}

function makeFakeCanvas(w, h) {
  const c = {
    width: w || 0, height: h || 0, style: {},
    _ctx2d: null, _createdCtx: 0, toDataURLCalls: 0,
    classList: (function () {
      const set = new Set();
      return { add: (x) => set.add(x), remove: (x) => set.delete(x),
        contains: (x) => set.has(x), _set: set };
    })(),
    getContext(type) {
      if (type !== '2d') return null;
      if (!this._ctx2d) { this._ctx2d = makeCtx2d(); this._createdCtx++; }
      return this._ctx2d;
    },
    toDataURL() {
      this.toDataURLCalls++;
      return 'data:image/png;base64,FAKE' + this.width + 'x' + this.height;
    },
    setAttribute() {}, appendChild() {}, querySelector() { return null; },
    getBoundingClientRect() { return { left: 0, top: 0, width: this.width, height: this.height }; },
  };
  return c;
}

function loadScene() {
  const marker = '  root.NeuralScene = {';
  assert.ok(SCENE.includes(marker), 'NeuralScene export marker exists');
  const sandbox = {
    console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8Array, Uint8ClampedArray, Float32Array, Promise, Map, WeakMap, Set, WeakSet,
    setTimeout: () => 0, clearTimeout: () => {},
    performance: { now: () => 0 },
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    document: {
      hidden: false,
      addEventListener() {}, removeEventListener() {},
      querySelector() { return null; }, querySelectorAll() { return []; },
      createElement(tag) {
        const c = makeFakeCanvas(0, 0);
        (sandbox.__created || (sandbox.__created = [])).push({ tag, canvas: c });
        return c;
      },
      documentElement: {},
    },
    window: null,
  };
  sandbox.window = sandbox;
  sandbox.window.innerWidth = 320;
  sandbox.window.innerHeight = 180;
  sandbox.window.devicePixelRatio = 1;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(SCENE.replace(marker, '  root.__TestScene = Scene;\n' + marker),
    sandbox, { filename: 'neural-scene.js' });
  return { sandbox, Scene: sandbox.__TestScene };
}

function makeVhsScene(Scene) {
  const s = new Scene({});
  s.root = { querySelector() { return null; } };
  s.cssW = 1000; s.cssH = 600; s.visible = true; s.reduced = false;
  s._internalMode = 'full';
  s._mode = function () { return 'full'; };
  s._budget = { thread: 0, vhs: 0, scroll: 0, decrypt: 0 };
  s.vendor = {
    vhs: { invalidateSource() { this.invalidated = (this.invalidated || 0) + 1; } },
    vhsSource: null, vhsOutput: null, vhsBusy: false, vhsTimer: null,
    scrollEngine: null, revealItems: [], revealPending: [],
  };
  s.glLost = false;
  s.bgCanvas = makeFakeCanvas(720, 432);
  return s;
}

// ── BG1: source contract ─────────────────────────────────────────────────
assert.ok(SCENE.indexOf('_drawVhsSignal') >= 0 &&
  SCENE.indexOf('_prepareVhsField') >= 0 &&
  SCENE.indexOf('_syncVhsGrainFallback') >= 0,
  'BG1 VHS field helpers exist');
assert.ok(SCENE.indexOf('_collectVhsGeometry') < 0 &&
  SCENE.indexOf('_paintVhsBrainPatch') < 0 &&
  SCENE.indexOf('_vhsEls') < 0 &&
  SCENE.indexOf('_vhsGeomDirty') < 0 &&
  SCENE.indexOf('_vhsGeomAt') < 0 &&
  SCENE.indexOf('_onAnyScrollVhs') < 0 &&
  SCENE.indexOf('vhsObserver') < 0 &&
  !/if \(it\.bw > 0\)/.test(SCENE) &&
  SCENE.indexOf('rgb(229, 231, 235)') < 0 &&
  SCENE.indexOf('html2canvas(document') < 0 &&
  SCENE.indexOf('snapshot(this.root') < 0,
  'BG1 stale DOM geometry walk, brain backing patch and observers are removed');
assert.ok(SCENE.indexOf('var field = (this._vhsFieldValid && this._vhsFieldCanvas)') >= 0 &&
  SCENE.indexOf('ctx.drawImage(field, 0, 0, targetW, targetH)') >= 0 &&
  SCENE.indexOf('ctx.globalAlpha = 0.32;') >= 0 &&
  SCENE.indexOf('field !== canvas') >= 0 &&
  SCENE.indexOf('field !== this.vendor.vhsOutput') >= 0 &&
  SCENE.indexOf('!this.glLost') >= 0,
  'BG1 VHS draws existing field with safe alpha and skips self/output/glLost');
{
  const tick = SCENE.slice(SCENE.indexOf('Scene.prototype._tick = function'),
    SCENE.indexOf('Scene.prototype._applyBudgetLevel = function'));
  const pRender = tick.indexOf('this._renderGL(this.sceneTime)');
  const pPrep = tick.indexOf('this._prepareVhsField(ms, false)');
  const pVhs = tick.indexOf('this._updateVhsSourceIfNeeded(ms)');
  assert.ok(pRender >= 0 && pRender < pPrep && pPrep < pVhs,
    'BG1 background field copy happens same tick after background render before VHS update');
  const stat = SCENE.slice(SCENE.indexOf('Scene.prototype._renderStatic = function'),
    SCENE.indexOf('Scene.prototype._resetScheduler = function'));
  assert.ok(stat.indexOf('this._prepareVhsField(this._tickMs || nowMs(), true)') >= 0,
    'BG1 static/resize render also prepares the field copy');
}
// Real executable offscreen copy: cadence, smoothing, selection and fallback.
{
  const { Scene } = loadScene();
  const s = makeVhsScene(Scene);
  const src = s.bgCanvas;
  assert.strictEqual(s._prepareVhsField(100, false), true, 'first capture runs');
  assert.ok(s._vhsFieldCanvas && s._vhsFieldCanvas !== src &&
    s._vhsFieldCanvas !== s.vendor.vhsSource && s._vhsFieldCanvas !== s.vendor.vhsOutput,
    'capture uses a distinct offscreen buffer');
  const dims = s._vhsSignalSize();
  assert.strictEqual(s._vhsFieldCanvas.width, dims.w);
  assert.strictEqual(s._vhsFieldCanvas.height, dims.h);
  let draws = s._vhsFieldCtx.draws;
  assert.strictEqual(draws.length, 1, 'field copied once');
  assert.strictEqual(draws[0].src, src);
  assert.strictEqual(draws[0].smooth, true);
  assert.strictEqual(draws[0].quality, 'high');
  assert.strictEqual(s._vhsFieldValid, true);
  assert.strictEqual(s._prepareVhsField(150, false), false, 'cadence suppresses extra copy');
  assert.strictEqual(s._vhsFieldCtx.draws.length, 1);
  assert.strictEqual(s._prepareVhsField(230, false), true, 'copy refreshes at VHS cadence');
  assert.strictEqual(s._vhsFieldCtx.draws.length, 2);
  s.glLost = true;
  assert.strictEqual(s._prepareVhsField(400, true), false, 'lost GPU clears field source');
  assert.strictEqual(s._vhsFieldValid, false);
}
// _drawVhsSignal uses field or safe fallback and never captures itself.
{
  const { Scene } = loadScene();
  const s = makeVhsScene(Scene);
  const src = s.bgCanvas;
  assert.strictEqual(s._prepareVhsField(100, true), true);
  const outCanvas = makeFakeCanvas(640, 360);
  s.vendor.vhsOutput = makeFakeCanvas(640, 360);
  s._drawVhsSignal(outCanvas, 640, 360, 1.5);
  const ctx = outCanvas.getContext('2d');
  assert.ok(ctx.draws.some(d => d.src === s._vhsFieldCanvas && d.alpha === 0.32 &&
    d.w === s._vhsSignalSize().w && d.h === s._vhsSignalSize().h),
  'BG1 signal draws captured field at 0.32');
  assert.ok(ctx.fills > 0 && ctx.strokes > 0,
    'BG1 hatch/dashes/interference signal remains present');
  // Self-capture guard: field === canvas or vhsOutput must never be drawn.
  const selfCanvas = makeFakeCanvas(640, 360);
  s._vhsFieldValid = false;
  s.bgCanvas = selfCanvas;
  s._drawVhsSignal(selfCanvas, 640, 360, 2.0);
  assert.strictEqual(selfCanvas.getContext('2d').draws.length, 0,
    'VHS signal never draws itself');
  assert.ok(selfCanvas.getContext('2d').fills > 0,
    'self-guard still emits safe fallback signal');
  const lostCanvas = makeFakeCanvas(640, 360);
  s.glLost = true;
  s.bgCanvas = src;
  s._drawVhsSignal(lostCanvas, 640, 360, 2.0);
  assert.strictEqual(lostCanvas.getContext('2d').draws.length, 0,
    'glLost skips field draw');
  // No field at all: fallback signal remains non-empty.
  s.glLost = false;
  s.bgCanvas = null;
  const emptyCanvas = makeFakeCanvas(640, 360);
  s._drawVhsSignal(emptyCanvas, 640, 360, 2.0);
  assert.strictEqual(emptyCanvas.getContext('2d').draws.length, 0);
  assert.ok(emptyCanvas.getContext('2d').fills > 0 && emptyCanvas.getContext('2d').strokes > 0,
    'unavailable field uses safe visual signal');
}

// ── BG2: _render2d smoothing, HATCH_FS stagger, grain fallback, jumps ─────
{
  const { Scene } = loadScene();
  const s = makeVhsScene(Scene);
  const bg = makeFakeCanvas(660, 420);
  s.bgCanvas = bg;
  s._ctx2d = makeCtx2d();
  s._buf = makeFakeCanvas(0, 0);
  s._bufCtx = {
    createImageData: (w, h) => ({ width: w, height: h, data: new Uint8ClampedArray(w * h * 4) }),
    putImageData() {},
  };
  s._2dMaxCells = 5000;
  s._2dCost = 24;
  s._render2d(0, false);
  const d = s._ctx2d.draws;
  assert.strictEqual(d.length, 1, 'BG2 fallback draws composed buffer once');
  assert.strictEqual(d[0].smooth, true, 'BG2 fallback smoothing enabled');
  assert.strictEqual(d[0].quality, 'high', 'BG2 fallback uses high smoothing quality');
  assert.strictEqual(d[0].src, s._buf);
  assert.ok(d[0].w === bg.width && d[0].h === bg.height,
    'BG2 fallback stretches to bgCanvas dimensions');
  assert.ok(!/_render2d = function[\s\S]{0,3000}imageSmoothingEnabled = false/.test(SCENE),
    'BG2 old disabled smoothing output removed');
}
{
  const hatchStart = SCENE.indexOf('var HATCH_FS = [');
  const hatchEnd = SCENE.indexOf("].join('\\n');", hatchStart);
  const hatch = SCENE.slice(hatchStart, hatchEnd);
  assert.ok(hatch.indexOf('vec2 dots = p / 9.0;') >= 0 &&
    hatch.indexOf('dots.x += 0.5 * mod(floor(dots.y), 2.0);') >= 0 &&
    hatch.indexOf('vec2 q = fract(dots) - 0.5;') >= 0 &&
    hatch.indexOf('* 0.5);') >= 0 &&
    hatch.indexOf('fract((p.x + p.y) * freq') >= 0 &&
    hatch.indexOf('fract((p.x - p.y) * freq') >= 0 &&
    hatch.indexOf('hash(floor(p / 2.0))') >= 0,
    'BG2/B3 staggered halftone rows, reduced hd contribution, both diagonals and grain kept');
}
// Generated full-screen static fallback grain: deterministic non-tiled layer,
// viewport sized, recreated only on resize, never with has-engine.
{
  const { sandbox, Scene } = loadScene();
  const box = {
    style: { props: {}, setProperty(k, v) { this.props[k] = v; } },
    classList: (function () { const s = new Set(); return {
      add: (x) => s.add(x), remove: (x) => s.delete(x), contains: (x) => s.has(x) }; })(),
  };
  const root = { querySelector(sel) { return sel === '.nc-vhs' ? box : null; } };
  const s = new Scene(root);
  s.root = root; s.cssW = 320; s.cssH = 180; s.visible = true;
  s._syncVhsGrainFallback();
  assert.strictEqual(s._vhsGrainW, 320);
  assert.strictEqual(s._vhsGrainH, 180);
  assert.ok(/^url\("data:image\/png;base64,FAKE320x180"\)$/.test(box.style.props['--nc-vhs-grain']),
    'BG2 fallback sets one full-viewport generated layer');
  const created = sandbox.__created || [];
  assert.strictEqual(created.length, 1, 'one canvas generated for fallback layer');
  const c = created[0].canvas;
  assert.strictEqual(c.width, 320);
  assert.strictEqual(c.height, 180);
  const img = c._ctx2d.lastImage;
  assert.ok(img && img.data && img.data.length === 320 * 180 * 4);
  let nonZeroAlpha = 0, opaqueAlpha = 0, minV = 255, maxV = 0;
  for (let i = 0; i < img.data.length; i += 4) {
    const a = img.data[i + 3];
    if (a > 0) nonZeroAlpha++;
    if (a >= 10 && a <= 44) opaqueAlpha++;
    minV = Math.min(minV, img.data[i]);
    maxV = Math.max(maxV, img.data[i]);
  }
  assert.ok(nonZeroAlpha > 0 && opaqueAlpha > 0 && nonZeroAlpha < img.data.length / 4,
    'BG2 generated grain has sparse transparent/grainy pixels');
  assert.ok(minV >= 150 && maxV <= 255 && maxV - minV > 30,
    'BG2 generated grain brightness range matches generator');
  const callsBefore = c.toDataURLCalls;
  s._syncVhsGrainFallback();
  s._syncVhsGrainFallback();
  assert.strictEqual(c.toDataURLCalls, callsBefore,
    'BG2 grain layer is not recreated without resize');
  assert.strictEqual((sandbox.__created || []).length, 1);
  sandbox.window.innerWidth = 400;
  s._syncVhsGrainFallback();
  assert.strictEqual(s._vhsGrainW, 400);
  assert.ok((sandbox.__created || []).length >= 2,
    'BG2 grain layer is recreated on resize');
  const countAfterResize = (sandbox.__created || []).length;
  box.classList.add('has-engine');
  sandbox.window.innerWidth = 500;
  s._syncVhsGrainFallback();
  assert.strictEqual((sandbox.__created || []).length, countAfterResize,
    'BG2 no fallback grain generation/update while engine is active');
  assert.ok(SCENE.indexOf("seed = (seed * 1103515245 + 12345) & 0x7fffffff") >= 0 &&
    SCENE.indexOf('var v = 150 + Math.round(rnd() * 105);') >= 0 &&
    SCENE.indexOf("d[o + 3] = rnd() < 0.55 ? Math.round(10 + rnd() * 34) : 0;") >= 0 &&
    TOOL.indexOf('const v = 150 + Math.round(rnd() * 105)') >= 0 &&
    TOOL.indexOf("rgba[o + 3] = rnd() < 0.55 ? Math.round(10 + rnd() * 34) : 0;") >= 0,
    'BG2 runtime grain reuses the existing generator distribution');
}
{
  assert.strictEqual((CSS.match(/vhs-grain\.png/g) || []).length, 0,
    'BG2 CSS no longer tiles vhs-grain.png');
  assert.ok(CSS.indexOf('background-image: var(--nc-vhs-grain, none)') >= 0 &&
    (CSS.match(/background-image:\s*var\(--nc-vhs-grain/g) || []).length === 1 &&
    CSS.indexOf('background-size: 100% 100%') >= 0 &&
    CSS.indexOf('background-repeat: no-repeat') >= 0,
    'BG2 one canonical generated full-screen grain declaration');
  assert.ok(!/background-size:\s*(96|128)px/.test(CSS),
    'BG2 old 96/128px repeat periods removed');
  assert.ok(/html\[data-neural-ui\] \.nc-vhs\.has-engine::before,[\s\S]{0,160}display:\s*none !important/.test(CSS),
    'BG2 CSS grain/pseudos hidden with working engine');
  assert.ok(!/\.app-shell\[data-scroll-effect="1"\]\s+\.nc-bg canvas/.test(CSS) &&
    !/\.app-shell\[data-scroll-effect="1"\]\s+\.nc-vhs-output/.test(CSS) &&
    CSS.indexOf('data-scroll-effect="1"') < 0,
    'BG2 no global background/VHS brightness/opacity jump on scroll-effect transitions');
  assert.ok(SCENE.indexOf("this.root.setAttribute('data-scroll-effect', '1')") >= 0 &&
    SCENE.indexOf("this.root.removeAttribute('data-scroll-effect')") >= 0,
    'BG2 scroll-effect state marker still set/restored without global CSS exposure jump');
}
console.log('R05B-BG-OK');
