'use strict';
/* ADMIN-UI-R2-CORRECTIVE-04 (owner spec 04) executable contracts:
 * R04-01 Particle Scroll content-shaped raster, transparent gaps, glyph-only
 * suppression, smooth bounded dispersion core, per-frame coordinate
 * consistency, affected-snapshot invalidation, cache-miss live DOM and
 * preserved Canvas UI provenance.
 * Run: node tests/js/admin_ui_r2_corrective_04_test.js
 * Expected: ADMIN-UI-R2-CORRECTIVE-04-OK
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
const SCROLL_SRC = read('web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts');
const SCROLL_BUNDLE = read('web/static/neural/vendor/canvas-ui.js');
const PROV = read('web/static/neural/vendor/canvas-ui/PROVENANCE.md');
const R04_PATCH = read('plans/features/r04-01/evidence/provenance/canvas-ui-ParticleScrollVanilla.ts.r04.patch');

function loadScene() {
  const marker = '  root.NeuralScene = {';
  const sandbox = {
    console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8ClampedArray, Float32Array, Uint8Array, Promise, Map, WeakMap, Set, WeakSet,
    setTimeout: () => 0, clearTimeout: () => {}, performance: { now: () => 0 },
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    document: { hidden: false, addEventListener() {}, removeEventListener() {},
      querySelector() { return null; }, querySelectorAll() { return []; },
      createElement() { return { style: {}, getContext() { return null; },
        setAttribute() {}, appendChild() {} }; } },
    window: null,
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(SCENE.replace(marker, '  root.__TestScene = Scene;\n' + marker),
    sandbox, { filename: 'neural-scene.js' });
  return { sandbox, Scene: sandbox.__TestScene };
}

// ── Content-shaped capture: no opaque rectangle backing ──────────────────
{
  const snapStart = VENDOR.indexOf('function snapshot(');
  const snapEnd = VENDOR.indexOf('function drawSnapshotTo(');
  const snapBody = VENDOR.slice(snapStart, snapEnd);
  assert.ok(VENDOR.indexOf('contentOnly') >= 0 &&
    VENDOR.indexOf('backgroundColor: contentOnly ? null') >= 0 &&
    snapBody.indexOf('contentOnly') >= 0 &&
    snapBody.indexOf('SENSITIVE_SELECTOR') >= 0 &&
    snapBody.indexOf('document.head.appendChild') < 0,
    'R05B snapshot contentOnly uses transparent background and keeps isolated clone');
  assert.ok(VENDOR.indexOf('stripContentOnlyClone') >= 0 &&
    VENDOR.indexOf("background-color', 'transparent', 'important'") >= 0 &&
    VENDOR.indexOf("background-image', 'none', 'important'") >= 0 &&
    VENDOR.indexOf("border-color', 'transparent', 'important'") >= 0 &&
    VENDOR.indexOf('scrollParts') >= 0 &&
    VENDOR.indexOf('fxLayer') >= 0 &&
    VENDOR.indexOf('fxTextAll') >= 0 &&
    VENDOR.indexOf('isContentOnlyIgnoredNode') >= 0 &&
    VENDOR.indexOf("tagC === 'IMG'") >= 0 &&
    VENDOR.indexOf('.nc-ascii, .nc-ascii-recipe, .nc-ascii-spinner') < 0,
    'R05B content-only clone strips Decrypt surfaces/borders and supports per-layer Scroll scrollParts (ASCII kept)');
  assert.ok(VENDOR.indexOf('data-nc-snap-target') >= 0 &&
    VENDOR.indexOf('data-nc-scroll-mask') >= 0 &&
    VENDOR.indexOf('clearMarker()') >= 0,
    'R04-01 snapshot locates cloned target without relying on ignored sibling offsets');
  const capStart = SCENE.indexOf('function fxMeasureNodeLines(');
  const capEnd = SCENE.indexOf('Scene.prototype._scrollBlockGeneration = function');
  const cap = SCENE.slice(capStart, capEnd);
  assert.ok(cap.indexOf('#0e1014') < 0 && cap.indexOf('fillText') >= 0 &&
    cap.indexOf('fxDrawTextParts') >= 0 &&
    cap.indexOf('fxDrawElementFill') >= 0 &&
    cap.indexOf('fxDrawSvgShape') >= 0 &&
    cap.indexOf('fxDrawAsciiElement') >= 0 &&
    cap.indexOf("snap.__ncContentShape = role === 'text' ? 'fast' : 'fast-' + role") >= 0,
    'R05B fast raster paints measured text/shape/vector/ascii geometry, never a backing fill');
  assert.ok(SCENE.indexOf('contentOnly: true, scrollParts: true,') >= 0 &&
    SCENE.indexOf("canvas.__ncContentShape = 'snapshot'") >= 0 &&
    SCENE.indexOf('canvas.__ncCaptureScale = capScale') >= 0 &&
    SCENE.indexOf('canvas.__ncCssYOffset = 0') >= 0 &&
    SCENE.indexOf('canvas.__ncEpoch = epoch') >= 0 &&
    SCENE.indexOf('canvas.__ncGen = blockGen') >= 0 &&
    SCENE.indexOf('canvas.__ncInk = true') >= 0 &&
    SCENE.indexOf('canvas.__ncCoverage = cov') >= 0,
    'R05B cached snapshots use per-layer content-only capture with scale/epoch/gen/ink/coverage metadata');
  assert.ok(SCENE.indexOf('#0e1014') < 0,
    'R05B both scroll capture paths never fill the #0e1014 matte rectangle');
}

// ── Content shape, suppression and dispersion separated ──────────────────
{
  const updStart = SCENE.indexOf('Scene.prototype._updateScrollSource = function');
  const updEnd = SCENE.indexOf('Scene.prototype._fxConfirmScrollFrame = function');
  const upd = SCENE.slice(updStart, updEnd);
  assert.ok(upd.indexOf('0e1014') < 0 && upd.indexOf('ctx.clip(') < 0 &&
    upd.indexOf('strokeRect') < 0 && upd.indexOf('drawImage(op.snap') >= 0,
    'R05B source paints only content-shaped rasters at live coordinates without scissor/backing');
  assert.ok(upd.indexOf('globalCompositeOperation = \'destination-out\'') >= 0 &&
    upd.indexOf('if (overlayVisible)') >= 0 && upd.indexOf('data-nc-scroll-mask') < 0 &&
    SCENE.indexOf('_fxConfirmScrollFrame') >= 0 &&
    SCENE.indexOf('data-nc-scroll-mask') >= 0,
    'R05B native holes remain punched; masks are applied only in confirmed render callback');
  assert.ok(upd.indexOf('chooseScrollRaster') >= 0 &&
    upd.indexOf("exact.__ncContentShape === 'snapshot'") >= 0 &&
    upd.indexOf('_invalidateScrollBlock(el)') >= 0,
    'R05B stale/fallback cache layers are rejected and affected snapshots invalidated');
  assert.ok(SCENE.indexOf('function chooseScrollRaster(scene, el, rect, exact, role)') >= 0 &&
    SCENE.indexOf('s.__ncEpoch === scene.vendor.scrollEpoch') >= 0 &&
    SCENE.indexOf('s.__ncGen === scene._scrollBlockGeneration(el)') >= 0 &&
    SCENE.indexOf('s.__ncInk === true') >= 0 &&
    SCENE.indexOf('Math.abs(s.__ncCssW - rect.width) <= 1') >= 0 &&
    SCENE.indexOf('Math.abs(s.__ncCssH - rect.height) <= 1') >= 0,
    'R05B exact/fast raster selection checks epoch, generation, ink and geometry; misses keep live DOM');
  assert.ok(/out\.style\.clipPath = 'none'/.test(SCENE) &&
    !/out\.style\.clipPath = 'inset\(/.test(SCENE) &&
    SCENE.indexOf('var z = scrollZones(height);') >= 0,
    'R05B removes the viewport-wide frontier clip line while using two-zone math');
  assert.ok(SCENE.indexOf('surfClientLeft') >= 0 &&
    SCENE.indexOf('surfClientTop') >= 0 &&
    upd.indexOf('(op.r.left - surfClientLeft)') >= 0 &&
    upd.indexOf('(op.r.top - surfClientTop - yOff)') >= 0 &&
    upd.indexOf('out.style.top = surfDocTop') >= 0,
    'R05B absolute content surface origin is subtracted once with fractional coordinates');
  assert.ok(SCENE.indexOf('_fxZoneRects') >= 0 &&
    SCENE.indexOf('touchesZone(r, viewTop, z)') >= 0 &&
    SCENE.indexOf('effectRect.top') < 0 && SCENE.indexOf('effectRect.bottom') < 0,
    'R05B effects are limited to both bounded scroller edge zones');
}

// ── Shader: transparent content coverage, bounded core, smooth crossfade ──
{
  assert.ok(SCROLL_SRC.indexOf('uAlphaMask > 0.5') >= 0 &&
    SCROLL_SRC.indexOf('float rawP = 4.0 * p2 * (1.0 - p2);') >= 0 &&
    SCROLL_SRC.indexOf('float h5 = hash(c2 + vec2(11.3, 4.7));') >= 0 &&
    SCROLL_SRC.indexOf('float solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, tShape));') >= 0 &&
    SCROLL_SRC.indexOf('outColor = vec4(tex.rgb, tex.a * solid * inBounds);') >= 0 &&
    SCROLL_SRC.indexOf('vec2 c2 = cell;') >= 0 &&
    SCROLL_SRC.indexOf('float p2 = p;') >= 0,
    'R05B base pass keeps content-shaped pixels with 18% reference floor and document cells');
  assert.ok(SCROLL_SRC.indexOf('uCover * coverA') >= 0 &&
    SCROLL_SRC.indexOf('uniform float uAlphaMask') >= 0 &&
    SCROLL_SRC.indexOf('float a = vAlpha * mask * tex.a * (1.0 - vSolid);') >= 0 &&
    SCROLL_SRC.indexOf('float rawP = 4.0 * p * (1.0 - p);') >= 0 &&
    SCROLL_SRC.indexOf('solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, t));') >= 0,
    'R05B particle pass cross-fades under assembled coverage with 18% floor and legacy path');
  assert.ok(SCROLL_SRC.indexOf('docCell') < 0 &&
    SCROLL_SRC.indexOf('beforeFrame?: () => ParticleScrollPreparedFrame | null') >= 0 &&
    SCROLL_SRC.indexOf('elements.beforeFrame()') >= 0 &&
    SCROLL_BUNDLE.indexOf('uAlphaMask > 0.5') >= 0 &&
    SCROLL_BUNDLE.indexOf('vSolid') >= 0,
    'R04-01 observable shader/bundle updated consistently; beforeFrame retained');
  assert.ok(/R04-01 additive adapter/.test(PROV) &&
    /b73a983b28c19da8d2084a08668f40bea38c8da3ddd0d4cd7f364df3e74e76df/.test(PROV) &&
    R04_PATCH.indexOf('R04-01 content-shape raster') >= 0 &&
    R04_PATCH.indexOf('--- web/static/neural/vendor/canvas-ui/original/ParticleScrollVanilla.ts') >= 0,
    'R04-01 provenance patch and rebuilt bundle hash documented');
}

// ── DOM suppression: real glyph fill only; backgrounds/controls stay native
{
  assert.ok(CSS.indexOf('[data-nc-scroll-mask-text="1"]') >= 0 &&
    CSS.indexOf('[data-nc-scroll-mask-line="1"]') >= 0 &&
    CSS.indexOf('[data-nc-scroll-mask-fill="1"]') >= 0 &&
    CSS.indexOf('[data-nc-scroll-mask-graphic="1"]') >= 0 &&
    CSS.indexOf('svg [data-nc-scroll-mask-fill="1"]') >= 0 &&
    CSS.indexOf('svg [data-nc-scroll-mask-line="1"]') >= 0 &&
    !/html\[data-neural-ui\] \[data-nc-scroll-mask\]\s*\{/.test(CSS),
    'R05B suppression is split per reproduced layer (text/line/fill/graphic/svg), not container-wide');
  for (const sel of ['input', 'textarea', 'select', '.secret-field', '.shop-price',
    '.log-panel', '.nc-problem', '[role="dialog"]', 'canvas']) {
    assert.ok(VENDOR.indexOf(sel) >= 0 || SCENE.indexOf(sel) >= 0,
      'R05B native control/private/hole remains in FX_PRIVATE/SENSITIVE: ' + sel);
  }
  assert.ok(VENDOR.indexOf('fxLayer') >= 0 && VENDOR.indexOf('scrollParts') >= 0 &&
    SCENE.indexOf("FX_SAFE_CANVAS_SELECTOR") >= 0,
    'R05B safe SVG/ASCII/canvas graphics are handled by layer/source adapters, not arbitrary canvas');
}

// ── Per-frame consistency, resize, fractional scroll, invalidation ───────
{
  const updStart = SCENE.indexOf('Scene.prototype._updateScrollSource = function');
  const updEnd = SCENE.indexOf('Scene.prototype._scrollRowTarget = function');
  const upd = SCENE.slice(updStart, updEnd);
  assert.ok(upd.indexOf('scroller.getBoundingClientRect()') >= 0 &&
    upd.indexOf('Math.abs(srNow.left - vpNow.rawLeft) > 0.01') >= 0 &&
    upd.indexOf('Math.round(heightNow) !== Math.round(vpNow.height)') >= 0 &&
    upd.indexOf('var topNow = Number(scroller.scrollTop) || 0;') >= 0 &&
    upd.indexOf('var dprNow = window.devicePixelRatio || 1;') >= 0 &&
    upd.indexOf('sameScrollFrame(existing, this)') >= 0 &&
    upd.indexOf('layoutRevision: this.layoutRevision') >= 0,
    'R05B one prepared geometry snapshot reads scrollTop/rect/DPR/layoutRevision per frame');
  assert.ok(SCENE.indexOf('new ResizeObserver(function ()') >= 0 &&
    SCENE.indexOf('visualViewport.addEventListener(\'resize\'') >= 0 &&
    SCENE.indexOf('window.addEventListener(\'orientationchange\'') >= 0 &&
    SCENE.indexOf('_scrollRo.disconnect') >= 0 &&
    SCENE.indexOf('_scrollVisualViewportHandler') >= 0,
    'R04-01 Telegram/keyboard/size changes invalidate layout and clean up observers');
  assert.ok(SCENE.indexOf('Scene.prototype._invalidateScrollBlock') >= 0 &&
    /for \(var ai = 0; ai < affected\.length; ai\+\+\) \{\s*self\._invalidateScrollBlock\(affected\[ai\]\);/.test(SCENE) &&
    SCENE.indexOf('self._invalidateScrollCache()') >= 0 &&
    SCENE.indexOf('_invalidateScrollBlock(affected') >= 0 &&
    SCENE.indexOf("ttag === 'INPUT'") >= 0,
    'R04-01 mutations invalidate affected snapshots immediately; html2canvas caret style is ignored');
  assert.ok(/node0\.closest[\s\S]{0,180}nc-ascii[\s\S]{0,120}continue;/.test(SCENE),
    'R04-01 animated native ASCII text updates never invalidate scroll cache/rebuild timer');
  assert.ok(SCENE.indexOf('_clearScrollMasks()') >= 0 &&
    SCENE.indexOf('_scrollOverlayVisible = false') >= 0 &&
    /_showScrollOverlay = function \(\) \{[\s\S]{0,300}_scrollOverlayVisible = true/.test(SCENE) &&
    /_hideScrollOverlay = function \(\) \{[\s\S]{0,300}_clearScrollMasks\(\)/.test(SCENE),
    'R04-01 settle/hide fully releases visible layer and restores native DOM text');
}

// ── B-1 controls/layout and B-2 in-flight capture generation contracts ────
{
  const prov = VENDOR.slice(VENDOR.indexOf('function stripContentOnlyClone'),
    VENDOR.indexOf('var snapshotSeq = 0;'));
  assert.ok(prov.indexOf('hideShapeNode') >= 0 &&
    prov.indexOf("visibility', 'hidden', 'important'") >= 0 &&
    prov.indexOf("opacity', '0', 'important'") >= 0 &&
    prov.indexOf("display', 'none'") < 0 &&
    prov.indexOf('button, a[href]') >= 0 &&
    prov.indexOf('stripShape(cnode, true)') >= 0,
    'B-1 content-only clone hides excluded/control descendants in place (layout preserved, no removal shift)');
  const snapBlock = VENDOR.slice(VENDOR.indexOf('function snapshot('),
    VENDOR.indexOf('function drawSnapshotTo('));
  assert.ok(snapBlock.indexOf('n.closest(\'[data-nc-snap-target="\' + targetMarker + \'"]\')') >= 0 &&
    /closest\([^\n]*targetMarker[^\n]*\)\) return false/.test(snapBlock),
    'B-1 ignoreElements does not remove target descendants; onclone hides them without shifting siblings');
  assert.ok(SCENE.indexOf('function indexTextParts(root, scroller, put)') >= 0 &&
    SCENE.indexOf("SCROLL_EXCLUDE, SCROLL_HOLE_SELECTOR") >= 0 &&
    SCENE.indexOf('function chooseScrollRaster') >= 0,
    'R05B final-target traversal owns labels/icons/lines separately while private holes remain native');
  assert.ok(CSS.indexOf('button:not([data-nc-scroll-mask])') < 0 &&
    CSS.indexOf('[data-nc-scroll-mask-text="1"]') >= 0 &&
    CSS.indexOf('[data-nc-scroll-mask-fill="1"]') >= 0,
    'R05B old nested-button CSS restore removed with split per-layer masks');
  assert.ok(SCENE.indexOf('_scrollBlockGeneration = function') >= 0 &&
    SCENE.indexOf('_bumpScrollBlockGeneration = function') >= 0 &&
    SCENE.indexOf('var blockGen = this._scrollBlockGeneration(el)') >= 0 &&
    SCENE.indexOf('if (blockGen !== self._scrollBlockGeneration(el)) return null;') >= 0 &&
    /_invalidateScrollBlock = function \(el\) \{[\s\S]{0,160}_bumpScrollBlockGeneration\(el\)/.test(SCENE),
    'B-2 per-block capture generation invalidates in-flight snapshots on affected-block mutation');
  assert.ok(SCENE.indexOf('var captureSeq = (this._scrollCaptureSeq || 0) + 1;') >= 0 &&
    /if \(captureSeq !== self\._scrollCaptureSeq\) return;/.test(SCENE) &&
    /if \(blockGen !== self\._scrollBlockGeneration\(el\)\) \{/.test(SCENE) &&
    /_scrollBlockGen = typeof WeakMap === 'function' \? new WeakMap\(\) : null;/.test(SCENE),
    'B-2 prewarm discards stale completions, never marks them captured/failed, and resets block generations');
}

// ── Runtime VM checks: usability gating and per-block invalidation ───────
{
  const { sandbox, Scene } = loadScene();
  sandbox.NeuralVendor = { hasCapture: () => true };
  const s = new Scene({});
  s.vendor = { scrollEpoch: 0 };
  s._scrollBlockGen = new WeakMap();
  s._fxRuns = new WeakMap();
  const elx = {};
  const snap = { width: 100, height: 60, __ncContentShape: 'snapshot',
    __ncCssW: 100, __ncCssH: 60, __ncEpoch: 0, __ncGen: 0, __ncInk: true,
    __ncRole: 'text', __ncKey: 'fx:1:text' };
  const fast = { width: 100, height: 60, __ncContentShape: 'fast',
    __ncCssW: 100, __ncCssH: 60, __ncEpoch: 0, __ncGen: 0, __ncInk: true,
    __ncRole: 'text', __ncKey: 'fx:1:text' };
  const snapA = Object.assign({}, snap, { __ncEl: elx });
  const fastA = Object.assign({}, fast, { __ncEl: elx });
  assert.strictEqual(Scene.chooseScrollRaster(s, elx, { width: 100, height: 60 }, snapA, 'text'), snapA,
    'R05B valid exact snapshot accepted');
  assert.strictEqual(Scene.chooseScrollRaster(s, elx, { width: 110, height: 60 }, snapA, 'text'), null,
    'R05B resized element rejects stale raster');
  const empty = Object.assign({}, snapA, { __ncInk: false });
  assert.strictEqual(Scene.chooseScrollRaster(s, elx, { width: 100, height: 60 }, empty, 'text'), null,
    'R05B empty/incomplete raster rejected');
  s._fxRuns.set(elx, { text: fastA });
  const stale = Object.assign({}, snapA, { __ncGen: 99 });
  assert.strictEqual(Scene.chooseScrollRaster(s, elx, { width: 100, height: 60 }, stale, 'text'), fastA,
    'R05B valid fast raster is fallback when exact generation is stale');
  const attrs = new Map([['data-nc-scroll-mask', '1'], ['data-nc-scroll-mask-text', '1']]);
  const el = {
    getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    setAttribute(k, v) { attrs.set(k, v); },
    removeAttribute(k) { attrs.delete(k); },
    getBoundingClientRect() { return { left: 0, top: 0, width: 100, height: 60 }; },
  };
  s._fxKeys = new WeakMap();
  const entry = s._fxKeyEntry(el, 'text');
  Object.assign(snapA, { __ncEl: el, __ncKey: entry.key });
  s._scrollCache = new Map([[entry.key, snapA]]);
  s._scrollCachePixels = 6000;
  s._fxMaskLayers = new Map([[el, { text: '1' }]]);
  s._scrollMaskedEls = [el];
  s._invalidateScrollBlock(el);
  assert.ok(!attrs.has('data-nc-scroll-mask') && !attrs.has('data-nc-scroll-mask-text') &&
    !s._scrollCache.has(entry.key) && s._scrollSourceDirty === true,
    'R04-01 affected-block invalidation removes snapshot and unmasks native DOM');
  // R05B two-zone edge geometry is active in both directions.
  s._scrollSettling = false;
  s.vendor = { scrollHost: { clientHeight: 800, scrollTop: 200 } };
  s._fxFrame = { scrollTop: 200, z: Scene.scrollZones(800) };
  assert.strictEqual(s._scrollRowTarget(200), 0.5, 'R05B top edge starts at 0.5');
  assert.strictEqual(s._scrollRowTarget(200 + 800), 0.5, 'R05B bottom edge starts at 0.5');
  assert.strictEqual(s._scrollRowTarget(200 + 400), 1, 'R05B center assembled');
  const mid = s._scrollRowTarget(200 + 40);
  assert.ok(mid > 0.5 && mid < 1, 'R05B progressive transition inside top zone');
}

// ── Runtime deterministic async race: stale in-flight capture discarded ──
(async function asyncRaceRegression() {
  const { sandbox, Scene } = loadScene();
  sandbox.devicePixelRatio = 1;
  let resolvers = [];
  sandbox.NeuralVendor = {
    hasCapture: () => true,
    snapshot: function () {
      return new Promise(function (resolve) { resolvers.push(resolve); });
    }
  };
  const s = new Scene({});
  s.reduced = false;
  s._internalMode = 'full';
  s._scrollSettling = true;
  s.vendor.scrollHost = {};
  s.vendor.scrollEngine = {};
  s.vendor.scrollEpoch = 0;
  s._scrollCache = new Map();
  s._scrollCachePixels = 0;
  s._scrollSnapshotEls = new Set();
  s._scrollSnapshotFailed = new Set();
  s._fxFailures = new Map();
  s._fxKeys = new WeakMap();
  s._fxMaskLayers = new Map();
  s._scrollBlockGen = new WeakMap();
  s._scrollCaptureSeq = 0;
  s._scrollCapturing = false;
  s._scrollSourceDirty = false;
  s._updateScrollSource = function () {};
  s._scheduleScrollPrewarm = function () {};
  s._evictScrollCache = function () {};
  const card = { isConnected: true,
    getBoundingClientRect: function () { return { left: 0, top: 0, width: 100, height: 80 }; } };
  const rec = { key: s._fxKeyEntry(card, 'text').key, el: card, role: 'text',
    noHeavy: false, textParts: [], textAll: false };
  s._scrollCandidateBlocksForPrewarm = function () { return [rec]; };
  s._prewarmScrollNext();
  assert.strictEqual(resolvers.length, 1, 'B-2 race: initial capture started');
  const gen0 = s._scrollBlockGeneration(card);
  s._invalidateScrollBlock(card);
  assert.ok(s._scrollBlockGeneration(card) > gen0, 'B-2 race: mutation bumps block generation');
  resolvers[0]({ width: 100, height: 100, __ncContentShape: 'snapshot' });
  await new Promise(function (r) { setImmediate(r); });
  await new Promise(function (r) { setImmediate(r); });
  assert.ok(!s._scrollCache.has(rec.key), 'B-2 race: stale in-flight canvas not stored');
  assert.ok(!s._scrollSnapshotEls.has(rec.key), 'B-2 race: stale canvas not marked snapshotEls');
  assert.strictEqual(s._scrollCapturing, false, 'B-2 race: capturing flag released after discard');
  s._prewarmScrollNext();
  assert.strictEqual(resolvers.length, 2, 'B-2 race: affected block re-captured');
  const fresh = { width: 100, height: 100, __ncContentShape: 'snapshot' };
  resolvers[1](fresh);
  await new Promise(function (r) { setImmediate(r); });
  await new Promise(function (r) { setImmediate(r); });
  assert.strictEqual(s._scrollCache.get(rec.key), fresh, 'B-2 race: fresh capture stored after invalidation');
  assert.ok(s._scrollSnapshotEls.has(rec.key), 'B-2 race: fresh capture marked snapshotEls');
  console.log('ADMIN-UI-R2-CORRECTIVE-04-OK');
})().catch(function (e) {
  console.error(e);
  process.exit(1);
});
