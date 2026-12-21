'use strict';
/* R05B-SCROLL executable contracts (spec plans/ADMINBOT-R05B-FX-CORRECTIVE-SPEC.md §3):
 * S1 two-zone edge geometry, zone formulas, settle timing and new-delta cancel;
 * S2 shader document-cell alignment (cell/d/p), density floor (0.18), lagLimit 12,
 *    rowTarget window optimization and onFrameConfirmed callback;
 * S3/S4 final-part ownership, spatial index, fast raster fallback/cache,
 *    confirmed mask diff, error/route reset, no secret serialization,
 *    narrowed CSS mask and vendor scrollParts option;
 * R04 scroll regression contracts (native holes/controls, generation epochs).
 * Run: node tests/js/r05b_scroll_test.js
 * Expected marker: R05B-SCROLL-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const SCENE = read('web/static/neural/neural-scene.js');
const VENDOR = read('web/static/neural/neural-vendor.js');
const CSS = read('web/static/neural/neural.css');
const INDEX = read('web/index.html');
const SCROLL_SRC = read('web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts');
const SCROLL_BUNDLE = read('web/static/neural/vendor/canvas-ui.js');
const PROV = read('web/static/neural/vendor/canvas-ui/PROVENANCE.md');

function makeClock() {
  let now = 1000;
  let seq = 0;
  const timers = new Map();
  const cleared = [];
  return {
    now: () => now,
    setNow: (v) => { now = v; },
    advance: (ms) => { now += ms; },
    setTimeout: (fn, delay) => {
      const id = ++seq;
      timers.set(id, { fn, at: now + (Number(delay) || 0), delay: Number(delay) || 0 });
      return id;
    },
    clearTimeout: (id) => { if (id) { cleared.push(id); timers.delete(id); } },
    timers,
    cleared,
    runNext: () => {
      let bestId = null, best = null;
      for (const [id, t] of timers) {
        if (!best || t.at < best.at || (t.at === best.at && id < bestId)) { best = t; bestId = id; }
      }
      if (!best) return false;
      timers.delete(bestId);
      best.fn();
      return true;
    },
    pendingDelays: () => Array.from(timers.values()).map((t) => t.delay),
  };
}

function loadScene(clock) {
  const marker = '  root.NeuralScene = {';
  const raf = [];
  const doc = {
    hidden: false, addEventListener() {}, removeEventListener() {},
    querySelector() { return null; }, querySelectorAll() { return []; },
    createElement() {
      const ctx = {
        save() {}, restore() {}, beginPath() {}, rect() {}, clip() {},
        setTransform() {}, clearRect() { this.cleared = (this.cleared || 0) + 1; },
        drawImage() { this.draws = (this.draws || 0) + 1; },
        fillRect() {}, fill() {}, stroke() {}, fillText() {}, measureText() { return { width: 10 }; },
        getImageData() { return { data: new Uint8ClampedArray(4) }; },
      };
      return { style: {}, width: 1, height: 1, setAttribute() {}, appendChild() {},
        getContext(t) { return t === '2d' ? ctx : null; }, _ctx: ctx };
    },
    createRange() { return null; },
    createTreeWalker() { return null; },
    body: null,
  };
  const sandbox = {
    console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8ClampedArray, Float32Array, Uint8Array, Promise, Map, WeakMap, Set, WeakSet,
    setTimeout: clock ? clock.setTimeout : () => 0,
    clearTimeout: clock ? clock.clearTimeout : () => {},
    performance: { now: () => (clock ? clock.now() : 0) },
    requestAnimationFrame: (fn) => { raf.push(fn); return raf.length; },
    cancelAnimationFrame: () => {},
    NodeFilter: { SHOW_TEXT: 4, FILTER_ACCEPT: 1, FILTER_REJECT: 2 },
    document: doc,
    window: null,
    devicePixelRatio: 1,
    innerWidth: 1200,
    innerHeight: 900,
    getComputedStyle() {
      return {
        visibility: 'visible', opacity: '1', display: 'block', position: 'static',
        overflow: 'visible', overflowX: 'visible', overflowY: 'visible',
        backgroundColor: 'rgba(0, 0, 0, 0)', backgroundImage: 'none',
        borderTopWidth: '0', borderRightWidth: '0', borderBottomWidth: '0',
        borderLeftWidth: '0', borderTopStyle: 'none', borderRightStyle: 'none',
        borderBottomStyle: 'none', borderLeftStyle: 'none',
        borderTopColor: '', borderRightColor: '', borderBottomColor: '', borderLeftColor: '',
        borderTopLeftRadius: '0', outlineWidth: '0', outlineStyle: 'none',
        outlineColor: '', outlineOffset: '0', color: 'rgb(233,235,239)',
        webkitTextFillColor: 'rgb(233,235,239)', fontSize: '14px',
        fontWeight: '400', fontStyle: 'normal', fontFamily: 'sans-serif',
        lineHeight: '20px', letterSpacing: 'normal',
      };
    },
    getSelection() { return null; },
    matchMedia() { return { matches: false, addEventListener() {}, removeEventListener() {} }; },
    addEventListener() {}, removeEventListener() {},
    Node: { SHOW_TEXT: 4 },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  sandbox.requestAnimationFrame = (fn) => { raf.push(fn); return raf.length; };
  vm.createContext(sandbox);
  vm.runInContext(SCENE.replace(marker, '  root.__TestScene = Scene;\n' + marker),
    sandbox, { filename: 'neural-scene.js' });
  return { sandbox, Scene: sandbox.__TestScene, raf };
}

function mockRect(top, height, left = 0, width = 300) {
  return { left, top, right: left + width, bottom: top + height, width, height };
}
function makeEl(name, rect, attrValue) {
  const attrs = new Map();
  if (attrValue) attrs.set('data-fx-part', attrValue);
  return {
    name, isConnected: true, _rect: rect,
    getBoundingClientRect() { return this._rect; },
    getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    setAttribute(k, v) { attrs.set(k, v); },
    removeAttribute(k) { attrs.delete(k); },
    attrs,
    closest() { return null; },
    matches() { return false; },
    contains() { return false; },
    querySelectorAll() { return []; },
  };
}
function makeSnap(source, rect, epoch, gen, ink) {
  return {
    width: 100, height: 40,
    __ncCssW: rect.width, __ncCssH: rect.height,
    __ncCaptureScale: 1, __ncCssYOffset: 0,
    __ncEpoch: epoch, __ncGen: gen, __ncInk: ink !== false,
    getContext() { return null; },
  };
}
function makeScrollScene(clock) {
  const { sandbox, Scene, raf } = loadScene(clock);
  const s = new Scene({});
  s.reduced = false;
  s._internalMode = 'full';
  s.root = { attrs: new Map(), setAttribute(k, v) { this.attrs.set(k, v); },
    removeAttribute(k) { this.attrs.delete(k); } };
  const scroller = {
    scrollTop: 100, scrollHeight: 3000, clientHeight: 600, clientWidth: 400, clientTop: 0,
    getBoundingClientRect() { return mockRect(0, 600, 0, 400); },
    querySelectorAll() { return []; }, contains() { return true; },
    addEventListener() {}, removeEventListener() {},
  };
  const out = { style: {}, width: 400, height: 600, clientWidth: 400, clientHeight: 600,
    getContext() { return null; }, _ctx: null };
  const source = sandbox.document.createElement('canvas');
  source.width = 400; source.height = 600;
  let invalidated = 0;
  const engine = {
    invalidateSource() { invalidated++; }, poke() {}, resize() {}, destroy() {},
    setOptions() {},
    get invalidated() { return invalidated; },
  };
  s.vendor = {
    scrollHost: scroller, scrollOutput: out, scrollSource: source,
    scrollEngine: engine, scrollEpoch: 3, revealItems: [], revealPending: [],
    revealCleanups: [], revealSeq: 0, routeEpoch: 0,
  };
  s.scrollHost = scroller;
  s._layoutScrollViewport();
  s._fxFrame = { scrollTop: 100, z: Scene.scrollZones(600) };
  s._scrollSettling = false;
  s._scrollBlocks = [];
  s._fxIndex = new Map();
  s._fxTargetIds = new WeakMap();
  s._scrollSensitiveNodes = [];
  return { s, sandbox, Scene, scroller, source, engine, raf, out };
}

// ── S1: zones, strength, touch geometry and rowTarget ─────────────────────
{
  const { sandbox, Scene } = loadScene();
  for (const h of [400, 600, 800, 1200]) {
    const z = Scene.scrollZones(h);
    const band = Math.min(h * 0.32, Math.max(88, Math.min(196, h * 0.23)));
    assert.strictEqual(z.h, h);
    assert.ok(Math.abs(z.band - band) < 1e-9, 'scrollZones band formula');
    assert.strictEqual(z.pad, 52);
    assert.strictEqual(Scene.scrollStrength(0, z), 0.5);
    assert.strictEqual(Scene.scrollStrength(h, z), 0.5);
    assert.strictEqual(Scene.scrollStrength(h / 2, z), 1);
    // symmetric top/bottom, monotone inward, exact 1 beyond band
    const a = Scene.scrollStrength(z.band * 0.25, z);
    const b = Scene.scrollStrength(z.band * 0.75, z);
    assert.ok(a > 0.5 && a < b && b < 1);
    assert.strictEqual(Scene.scrollStrength(z.band, z), 1);
    assert.strictEqual(Scene.scrollStrength(h - z.band, z), 1);
    assert.ok(Math.abs(Scene.scrollStrength(z.band * 0.3, z) -
      Scene.scrollStrength(h - z.band * 0.3, z)) < 1e-12);
    // two soft edge zones with pad on both sides, center negative
    assert.strictEqual(Scene.touchesZone(mockRect(0, 30), 0, z), true);
    assert.strictEqual(Scene.touchesZone(mockRect(h - 30, 30), 0, z), true);
    assert.strictEqual(Scene.touchesZone(mockRect(-z.pad - 40, 20), 0, z), false);
    assert.strictEqual(Scene.touchesZone(mockRect(h + z.pad + 10, 20), 0, z), false);
    if (h - 2 * z.band > 2 * z.pad + 20) {
      const midTop = h / 2 - 20;
      assert.strictEqual(Scene.touchesZone(mockRect(midTop, 40), 0, z), false,
        'center window stays stable/outside zones');
    }
  }
  const s = new Scene({});
  s.reduced = false;
  s._fxFrame = { scrollTop: 100, z: Scene.scrollZones(800) };
  s._scrollSettling = false;
  assert.strictEqual(s._scrollRowTarget(100), 0.5, 'top viewport edge starts at 0.5');
  assert.strictEqual(s._scrollRowTarget(900), 0.5, 'bottom viewport edge starts at 0.5');
  assert.strictEqual(s._scrollRowTarget(500), 1, 'center assembled');
  s._scrollSettling = true;
  s._fxSettleStart = 0;
  assert.strictEqual(s._scrollRowTarget(100), 1, 'settled target returns 1');
  s.reduced = true;
  assert.strictEqual(s._scrollRowTarget(100), 1, 'reduced motion target returns 1');
  // updateScrollSource refreshes _fxFrame before the dirty early return.
  const upd = SCENE.slice(SCENE.indexOf('Scene.prototype._updateScrollSource = function'),
    SCENE.indexOf('Scene.prototype._fxConfirmScrollFrame = function'));
  const fi = upd.indexOf('this._fxFrame = { scrollTop: topNow');
  const early = upd.indexOf('if (!force && !this._scrollSourceDirty');
  assert.ok(fi > 0 && early > fi, 'fxFrame updates before dirty early return');
  assert.ok(!/_scrollPoint\s*\(/.test(SCENE) && !/_scrollEffectRect/.test(SCENE) &&
    !/_scrollBandRect/.test(SCENE) && !/_scrollBandHeight/.test(SCENE),
    'no competing single-band adapter calculation remains');
  const layoutSrc = SCENE.slice(SCENE.indexOf('Scene.prototype._layoutScrollViewport = function'),
    SCENE.indexOf('Scene.prototype._styleForScroll = function'));
  assert.ok(layoutSrc.indexOf('scrollZones(height)') >= 0 &&
    layoutSrc.indexOf('this._fxFrame = { scrollTop:') >= 0,
    'zone geometry initialized after layout/attach');
  assert.ok(SCENE.indexOf('this._fxZoneRects = {') >= 0 &&
    SCENE.indexOf('this._fxFrame = null;') >= 0 &&
    /detachScroll = function[\s\S]{0,4000}this\._fxFrame = null/.test(SCENE),
    'zone rects initialized and reset on detach');
}

// ── S1 settle timing: quiet 110-150ms, ease 180-260ms, hard <=500ms ──────
{
  const clock = makeClock();
  const { s, scroller, sandbox, engine } = makeScrollScene(clock);
  s._updateScrollSource = function () { this._scrollSourceDirty = false; return 0; };
  s._scheduleScrollPrewarm = function () {};
  s._fxLastScrollTop = 100;
  clock.setNow(2000);
  scroller.scrollTop = 150;
  s._onScroll();
  let delays = clock.pendingDelays().sort((a, b) => a - b);
  assert.ok(delays.includes(130) && delays.includes(500), 'quiet 130ms + hard 500ms timers: ' + delays);
  assert.strictEqual(s._scrollSettling, false);
  assert.strictEqual(s._scrollOverlayVisible, true);
  const firstSettle = Array.from(clock.timers.entries()).find(([, t]) => t.delay === 130);
  const firstHide = Array.from(clock.timers.entries()).find(([, t]) => t.delay === 500);
  // New actual delta cancels both timers and restarts from the new time.
  clock.advance(50);
  scroller.scrollTop = 240;
  s._onScroll();
  assert.ok(clock.cleared.includes(firstSettle[0]) && clock.cleared.includes(firstHide[0]),
    'new scroll delta cancels previous settle/hide');
  assert.ok(clock.pendingDelays().includes(130) && clock.pendingDelays().includes(500));
  // Duplicate event with same scrollTop does not extend quiet horizon.
  const before = clock.cleared.length;
  s._onScroll();
  assert.strictEqual(clock.cleared.length, before, 'no-delta event does not reset timers');
  // Quiet timer -> settle ease returns targets smoothly to 1 within 220ms.
  clock.advance(130);
  clock.runNext();
  assert.strictEqual(s._scrollSettling, true);
  assert.strictEqual(s._fxSettleDur, 220);
  // ensure fxFrame for row target
  const Scene = s.constructor;
  s._fxFrame = { scrollTop: 240, z: Scene.scrollZones(600) };
  const edgeDoc = 240 + 590;
  const t0 = s._scrollRowTarget(edgeDoc);
  assert.ok(t0 <= 0.55, 'settle start near edge target: ' + t0);
  clock.advance(110);
  const tm = s._scrollRowTarget(edgeDoc);
  assert.ok(tm > t0 && tm < 1, 'settle grows smoothly: ' + tm);
  clock.advance(120);
  assert.strictEqual(s._scrollRowTarget(edgeDoc), 1, 'settle reaches 1 in ~220ms');
  // Confirm rows assembled releases output and masks together.
  const el = makeEl('a', mockRect(520, 40), 'ink');
  el.setAttribute('data-nc-scroll-mask', '1');
  s._scrollMaskedEls = [el];
  s._scrollOverlayVisible = true;
  s._fxFinishScrollSettle();
  assert.strictEqual(s._scrollOverlayVisible, false);
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), null,
    'settle finish releases output and masks together');
}

// ── S2: shader document cells, density floor, callback, row window ────────
{
  assert.ok(SCROLL_SRC.indexOf('vec2 c2 = cell;') >= 0 &&
    SCROLL_SRC.indexOf('float d2 = d;') >= 0 &&
    SCROLL_SRC.indexOf('float p2 = p;') >= 0 &&
    SCROLL_SRC.indexOf('floor(vec2(px.x, px.y) / uDensity)') < 0,
    'S2 base mask uses document cell/p/d without losing fractional scroll');
  assert.ok(SCROLL_SRC.indexOf('float solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, tShape));') >= 0 &&
    SCROLL_SRC.indexOf('solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, t));') >= 0,
    'S2 both passes keep 18% reference shape floor; points fade with 1-vSolid');
  assert.ok(SCROLL_SRC.indexOf('1.0 - vSolid') >= 0 &&
    SCROLL_SRC.indexOf('uCover, (nativeHtml || elements.coverAlpha) ? 1 : 0') >= 0 &&
    SCROLL_SRC.indexOf('uAlphaMask, elements.coverAlpha ? 1 : 0') >= 0 &&
    SCROLL_SRC.indexOf('const rasterMode = !nativeHtml && Boolean(elements.raster)') >= 0 &&
    SCROLL_SRC.indexOf('const htmlInCanvas = nativeHtml || rasterMode') >= 0,
    'S2 native raster/coverAlpha paths preserved');
  assert.ok(SCROLL_SRC.indexOf('onFrameConfirmed?: (') >= 0 &&
    SCROLL_SRC.indexOf('beforeFrame?: () => unknown') >= 0 &&
    SCROLL_SRC.indexOf('confirmFrame(preparedFrame, true, rowsAssembled)') >= 0 &&
    SCROLL_SRC.indexOf('confirmFrame(preparedFrame, true, false)') >= 0 &&
    SCROLL_SRC.indexOf('confirmFrame(preparedFrame, false, false, "upload")') >= 0 &&
    SCROLL_SRC.indexOf('confirmFrame(preparedFrame, false, false, "context")') >= 0,
    'S2 render confirms only after successful layer draws and reports errors');
  assert.ok(SCROLL_SRC.indexOf('rowWinProgress') >= 0 &&
    SCROLL_SRC.indexOf('rowWinStart') >= 0 &&
    SCROLL_SRC.indexOf('densityChanged') >= 0 &&
    SCROLL_SRC.indexOf('p = target;') >= 0 &&
    SCROLL_SRC.indexOf('catchScale') >= 0 &&
    SCROLL_SRC.indexOf('const explicitRowTarget = typeof elements.rowTarget === "function"') >= 0 &&
    SCROLL_SRC.indexOf('if (!explicitRowTarget) {') >= 0,
    'S1 rowTarget window with margin/incoming init/speed-limited catch; standard branch retained');
  assert.ok(SCROLL_SRC.indexOf('marginRows') >= 0 &&
    SCROLL_SRC.indexOf('config.lagLimit') >= 0,
    'S1 row/source margin tied to lag limit');
  assert.ok(SCROLL_SRC.indexOf('const scrollDelta = scrollTop - lastScrollTop') >= 0 &&
    SCROLL_SRC.indexOf('render(delta, scrollDelta)') >= 0,
    'S1 speed uses actual scroll delta');
  assert.ok(SCROLL_BUNDLE.indexOf('float solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, tShape));') >= 0 &&
    SCROLL_BUNDLE.indexOf('vec2 c2 = cell;') >= 0 &&
    SCROLL_BUNDLE.indexOf('onFrameConfirmed') >= 0 &&
    SCROLL_BUNDLE.indexOf('rowWinProgress') >= 0,
    'S2 rebuilt bundle contains shader/row-window/callback changes');
  assert.ok(/lagLimit:\s*12/.test(SCENE) && SCENE.indexOf('lagLimit: 48') < 0,
    'S2 adapter lagLimit starts at 12');
  assert.ok(SCENE.indexOf('rowTarget: function (y) { return self._scrollRowTarget(y); }') >= 0 &&
    SCENE.indexOf('onFrameConfirmed: function (frameId, info)') >= 0 &&
    SCENE.indexOf('return self._fxPreparedFrame ? self._fxPreparedFrame.id : 0;') >= 0 &&
    !/point:\s*this\._scrollPoint/.test(SCENE),
    'S1/S4 adapter supplies rowTarget/beforeFrame/confirm and drops point/band competition');
}

// ── S3/S4: source contract, CSS mask scope, template marks, vendor option ─
{
  const exStart = SCENE.indexOf('var SCROLL_EXCLUDE = [');
  const exEnd = SCENE.indexOf('function _rectVisibleIn', exStart);
  const exBlock = SCENE.slice(exStart, exEnd);
  assert.ok(!exBlock.slice(0, exBlock.indexOf('REVEAL_EXCLUDE')).includes("'.module-toolbar'"),
    'S3 removes broad .module-toolbar exclusion from scroll source');
  assert.ok(SCENE.indexOf('var FX_PRIVATE = [') >= 0 &&
    SCENE.indexOf('SCROLL_EXCLUDE, SCROLL_HOLE_SELECTOR') >= 0 &&
    SCENE.indexOf("'[data-fx-private]'") >= 0 &&
    SCENE.indexOf("'[contenteditable]:not([contenteditable=\"false\"])'") >= 0 &&
    SCENE.indexOf('function indexTextParts(root, scroller, put)') >= 0 &&
    SCENE.indexOf('FX_SPATIAL_STEP = 128') >= 0 &&
    SCENE.indexOf('function touchesZone(rect, top, z)') >= 0 &&
    SCENE.indexOf('function chooseScrollRaster(scene, el, rect, exact)') >= 0 &&
    SCENE.indexOf('s.__ncEpoch === scene.vendor.scrollEpoch') >= 0 &&
    SCENE.indexOf('s.__ncGen === scene._scrollBlockGeneration(el)') >= 0 &&
    SCENE.indexOf('s.__ncInk === true') >= 0,
    'S3/S4 FX_PRIVATE, text traversal, 128px spatial index, raster selection contract');
  assert.ok(SCENE.indexOf('_fxRuns = typeof WeakMap') >= 0 &&
    SCENE.indexOf('_fxEnsureFastRaster') >= 0 &&
    SCENE.indexOf('this._fxRunStore(el, snap)') >= 0 &&
    SCENE.indexOf('_fxRunLru') >= 0 &&
    SCENE.indexOf('FX_CACHE_PIXELS') >= 0 &&
    SCENE.indexOf('scrollParts: true') >= 0 &&
    SCENE.indexOf('var ink = fxCanvasHasInk(canvas);') >= 0 &&
    SCENE.indexOf('ownText.split') < 0 &&
    SCENE.indexOf('fxMeasureNodeLines') >= 0 &&
    SCENE.indexOf('range.getClientRects()') >= 0,
    'S4 weak fast raster cache/LRU/ink/measured ranges');
  assert.ok(SCENE.indexOf('canvas.__ncCssYOffset = 0;') >= 0 &&
    SCENE.indexOf('1.0 / Math.max(0.25, scale)') < 0,
    'S4 removes unconditional 1/scale baseline shift');
  assert.ok(SCENE.indexOf('_scrollCacheStore(el, snap)') >= 0 &&
    SCENE.indexOf('_fxRecordFailure') >= 0 &&
    SCENE.indexOf('_fxFailureReady') >= 0 &&
    SCENE.indexOf('_scrollSnapshotFailed.delete(el)') >= 0 &&
    SCENE.indexOf('_fxClearFailure') >= 0,
    'S4 bounded retry of failed heavy capture and clearing stale failures');
  assert.ok(SCENE.indexOf('_fxConfirmScrollFrame') >= 0 &&
    SCENE.indexOf('pending.masks') >= 0 &&
    SCENE.indexOf('pending.epoch !== (this.vendor.scrollEpoch || 0)') >= 0 &&
    SCENE.indexOf('this._scrollBlockGeneration(el) !== m.gen') >= 0 &&
    SCENE.indexOf('data-nc-scroll-mask') >= 0 &&
    SCENE.indexOf('onFrameConfirmed: function (frameId, info)') >= 0,
    'S4 masks confirmed in render callback with epoch/generation checks');
  assert.ok(SCENE.indexOf('_fxConfirmScrollFrame') >= 0 &&
    SCENE.indexOf('info.ok === false') >= 0 &&
    SCENE.indexOf('_fxClearSourceCanvas()') >= 0 &&
    SCENE.indexOf("window.addEventListener('blur'") >= 0 &&
    SCENE.indexOf("document.addEventListener('selectionchange'") >= 0 &&
    SCENE.indexOf('_settleScrollImmediate(\'modal\')') >= 0 &&
    SCENE.indexOf('_settleScrollImmediate(\'selection\')') >= 0 &&
    SCENE.indexOf('_settleScrollImmediate(\'blur\')') >= 0 &&
    SCENE.indexOf('if (modalOpened)') >= 0,
    'S4 error/route/modal/selection/blur/visibility immediate native restore');
  assert.ok(SCENE.indexOf('function indexTextParts') >= 0 &&
    !/record\.[A-Za-z]*text\b/.test(SCENE) &&
    !/node\.data/.test(SCENE.slice(SCENE.indexOf('Scene.prototype._updateStats'),
      SCENE.indexOf('Scene.prototype.dispose'))),
    'S3 text content is never stored in records or stats diagnostics');
  assert.ok(VENDOR.indexOf('scrollParts ?') >= 0 &&
    VENDOR.indexOf('function stripContentOnlyClone(clonedDoc, targetMarker, targetPath, scrollParts)') >= 0 &&
    VENDOR.indexOf('if (!scrollParts) {') >= 0 &&
    VENDOR.indexOf('if (contentOnly) stripContentOnlyClone(clonedDoc, targetMarker, targetPath, scrollParts)') >= 0 &&
    VENDOR.indexOf('SENSITIVE_SELECTOR') >= 0 &&
    VENDOR.indexOf('[data-fx-private]') >= 0,
    'S4 vendor stripShape/isDescControl scrollParts option preserved for Decrypt');
  // CSS mask narrowed to terminal ink/line targets; old broad restore removed.
  assert.ok(CSS.indexOf('html[data-neural-ui] [data-fx-part="ink"][data-nc-scroll-mask="1"]') >= 0 &&
    CSS.indexOf('html[data-neural-ui] [data-fx-part="line"][data-nc-scroll-mask="1"]') >= 0 &&
    !/html\[data-neural-ui\] \[data-nc-scroll-mask\]\s*\{/.test(CSS) &&
    CSS.indexOf('button:not([data-nc-scroll-mask])') < 0 &&
    CSS.indexOf('-webkit-text-fill-color: transparent !important') >= 0 &&
    !/\[data-nc-scroll-mask="1"\][^{]*\{[^}]*background-color:\s*transparent/.test(CSS),
    'S4 CSS mask only terminal fx parts; old nested button restore removed');
  // Required template sections carry explicit data-fx-part marks.
  for (const sel of ['module-toolbar', 'module-card', 'module-state', 'data-fx-part="ink"',
    'nc-llm-row__model-text', 'nc-copy-btn', 'model-role-card__title',
    'model-task-row__label', 'model-task-group__title', 'nc-home-summary']) {
    assert.ok(INDEX.indexOf(sel) >= 0, 'template mark/part present: ' + sel);
  }
  assert.ok(INDEX.indexOf('data-fx-part="group"') >= 0 &&
    INDEX.indexOf('data-module-open data-fx-part="ink"') >= 0 &&
    !/<div[^>]*class="model-task-row"[^>]*data-fx-part="ink"/.test(INDEX),
    'template marks leaf parts, not row containers as inherited ink');
  assert.ok(PROV.indexOf('Particle Scroll') >= 0 &&
    SCROLL_SRC.indexOf('onFrameConfirmed') >= 0,
    'provenance documents the maintained Scroll adapter');
}

// ── S4 runtime: fast fallback, confirmed masks, generation/error/route ───
{
  const clock = makeClock();
  const { s, Scene, sandbox, source, engine } = makeScrollScene(clock);
  s._captureScrollBlock = function (el) {
    const r = el.getBoundingClientRect();
    return makeSnap(source, r, this.vendor.scrollEpoch,
      this._scrollBlockGeneration(el), true);
  };
  const el = makeEl('label', mockRect(520, 40), 'ink');
  const rec = { id: 1, el, kind: 'ink', textParts: [], y0: 620, y1: 660, headings: [] };
  s._scrollBlocks = [rec];
  s._fxSegmentIndex(rec, false);
  s._showScrollOverlay();
  s._scrollSourceDirty = true;
  const frameId = s._updateScrollSource(true);
  assert.ok(frameId > 0, 'prepared frame id returned');
  assert.strictEqual(s._fxMetrics.fast, 1, 'fast fallback raster used on first frame');
  assert.strictEqual(s._fxMetrics.misses, 0);
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), null,
    'mask is NOT applied before the engine confirms the drawn frame');
  assert.ok(s._fxPreparedFrame && s._fxPreparedFrame.id === frameId);
  assert.ok(s._fxRuns.get(el) && s._fxRuns.get(el).__ncInk === true,
    'fast raster stored in _fxRuns');
  let srcCtx = source.getContext('2d');
  const beforeDraws = srcCtx.draws || 0;
  assert.ok(beforeDraws >= 1 && engine.invalidated >= 1, 'source drawn and engine invalidated');
  s._fxConfirmScrollFrame(frameId, { ok: true, rowsAssembled: false });
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), '1',
    'confirmed frame applies mask diff');
  // Generation mismatch after confirmation removes the mask on next confirm.
  s._invalidateScrollBlock(el);
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), null,
    'block invalidation unmasks native DOM immediately');
  assert.ok(!s._fxRuns.get(el), 'block invalidation clears fast raster');
  // Frame error clears masks and hides old output.
  s._showScrollOverlay();
  s._scrollSourceDirty = true;
  const f2 = s._updateScrollSource(true);
  s._fxConfirmScrollFrame(f2, { ok: true, rowsAssembled: false });
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), '1');
  s._fxConfirmScrollFrame(f2, { ok: false, reason: 'upload' });
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), null,
    'upload/context error removes masks');
  assert.strictEqual(s._scrollOverlayVisible, false, 'error hides stale output');
  // Route reset restores native DOM immediately.
  s._showScrollOverlay();
  s._scrollSourceDirty = true;
  const f3 = s._updateScrollSource(true);
  s._fxConfirmScrollFrame(f3, { ok: true, rowsAssembled: false });
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), '1');
  s._routeEpoch();
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), null,
    'route reset restores DOM immediately');
  assert.strictEqual(s._scrollOverlayVisible, false);
  // chooseScrollRaster exact > fast fallback with epoch/gen/ink/size guards.
  const exact = makeSnap(source, el.getBoundingClientRect(), s.vendor.scrollEpoch,
    s._scrollBlockGeneration(el), true);
  const fast = makeSnap(source, el.getBoundingClientRect(), s.vendor.scrollEpoch,
    s._scrollBlockGeneration(el), true);
  s._scrollCache = new Map([[el, exact]]);
  s._fxRuns = new WeakMap([[el, fast]]);
  assert.strictEqual(Scene.chooseScrollRaster(s, el, el.getBoundingClientRect(), exact), exact);
  const staleGen = makeSnap(source, el.getBoundingClientRect(), s.vendor.scrollEpoch, 99, true);
  assert.strictEqual(Scene.chooseScrollRaster(s, el, el.getBoundingClientRect(), staleGen), fast,
    'stale exact falls back to valid fast raster');
  exact.__ncInk = false;
  const noInkFast = makeSnap(source, el.getBoundingClientRect(), s.vendor.scrollEpoch,
    s._scrollBlockGeneration(el), false);
  s._fxRuns = new WeakMap([[el, noInkFast]]);
  assert.strictEqual(Scene.chooseScrollRaster(s, el, el.getBoundingClientRect(), exact), null,
    'empty/incomplete raster is not usable');
  assert.strictEqual(Scene.chooseScrollRaster(s, el,
    mockRect(520, 40, 0, 333), makeSnap(source, mockRect(520, 40, 0, 300),
      s.vendor.scrollEpoch, s._scrollBlockGeneration(el), true)), null,
    'size-shifted raster rejected');
  // Selection/blur/visibility immediate restore hook contract.
  assert.ok(SCENE.indexOf('_settleScrollImmediate(\'selection\')') >= 0 &&
    SCENE.indexOf('_settleScrollImmediate(\'blur\')') >= 0 &&
    SCENE.indexOf("_cancelLocalTransitions('hidden')") >= 0);
}

// ── R04 scroll regression: native holes, control visibility, generation ───
{
  const V = VENDOR;
  assert.ok(V.indexOf('contentOnly') >= 0 &&
    V.indexOf('backgroundColor: contentOnly ? null') >= 0 &&
    V.indexOf('SENSITIVE_SELECTOR') >= 0 &&
    V.indexOf("background-color', 'transparent', 'important'") >= 0 &&
    V.indexOf("border-color', 'transparent', 'important'") >= 0 &&
    V.indexOf('isContentOnlyIgnoredNode') >= 0 &&
    V.indexOf('data-nc-scroll-mask') >= 0 &&
    V.indexOf('clearMarker()') >= 0,
    'R04 content-only transparent snapshot, sensitive holes and marker cleanup preserved');
  assert.ok(CSS.indexOf('data-fx-part="ink"') >= 0 &&
    !/html\[data-neural-ui\] \[data-nc-scroll-mask\][^{]*\{[^}]*opacity:\s*0/.test(CSS),
    'R04 native controls stay visible (mask only terminal fill/line)');
  const { s } = makeScrollScene(makeClock());
  const el = makeEl('card', mockRect(100, 80));
  const snap = makeSnap(null, el.getBoundingClientRect(), s.vendor.scrollEpoch,
    s._scrollBlockGeneration(el), true);
  s._scrollCache.set(el, snap);
  s._scrollCachePixels = 100 * 40;
  s._scrollMaskedEls = [el];
  el.setAttribute('data-nc-scroll-mask', '1');
  s._invalidateScrollBlock(el);
  assert.strictEqual(el.getAttribute('data-nc-scroll-mask'), null);
  assert.ok(!s._scrollCache.has(el) && s._scrollSourceDirty === true);
  // stale in-flight generation discards result and clears failure state
  s._scrollCache = new Map();
  s._scrollCachePixels = 0;
  s._fxRunLru = new Map();
  s._scrollBlockGen = new WeakMap();
  s._scrollSnapshotEls = new WeakSet();
  s._scrollSnapshotFailed = new WeakSet();
  s._fxFailures = new WeakMap();
  const gen0 = s._scrollBlockGeneration(el);
  s._bumpScrollBlockGeneration(el);
  assert.ok(s._scrollBlockGeneration(el) > gen0);
  assert.ok(s._invalidateScrollCache && s._invalidateScrollCache.toString().indexOf('_fxClearRuns') >= 0);
  assert.ok(SCENE.indexOf('this._fxRuns = typeof WeakMap') >= 0 &&
    SCENE.indexOf('_fxClearRuns') >= 0 &&
    SCENE.indexOf('_fxRunDelete(el)') >= 0,
    'R04 per-block generation + epoch invalidates fast/heavy layers');
}

console.log('R05B-SCROLL-OK');
