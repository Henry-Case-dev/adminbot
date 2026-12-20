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
  const snapBody = VENDOR.slice(snapStart, snapStart + 5000);
  assert.ok(VENDOR.indexOf('contentOnly') >= 0 &&
    VENDOR.indexOf('backgroundColor: contentOnly ? null') >= 0 &&
    snapBody.indexOf('contentOnly') >= 0 &&
    snapBody.indexOf('SENSITIVE_SELECTOR') >= 0 &&
    snapBody.indexOf('document.head.appendChild') < 0,
    'R04-01 snapshot contentOnly uses transparent background and keeps isolated clone');
  assert.ok(VENDOR.indexOf('stripContentOnlyClone') >= 0 &&
    VENDOR.indexOf("background-color', 'transparent', 'important'") >= 0 &&
    VENDOR.indexOf("background-image', 'none', 'important'") >= 0 &&
    VENDOR.indexOf("border-color', 'transparent', 'important'") >= 0 &&
    VENDOR.indexOf('isContentOnlyIgnoredNode') >= 0 &&
    VENDOR.indexOf("tagC === 'IMG'") >= 0 &&
    VENDOR.indexOf('.nc-ascii, .nc-ascii-recipe, .nc-ascii-spinner') >= 0,
    'R04-01 content-only clone strips surfaces/borders/media and keeps native media/ASCII');
  assert.ok(VENDOR.indexOf('data-nc-snap-target') >= 0 &&
    VENDOR.indexOf('data-nc-scroll-mask') >= 0 &&
    VENDOR.indexOf('clearMarker()') >= 0,
    'R04-01 snapshot locates cloned target without relying on ignored sibling offsets');
  const capStart = SCENE.indexOf('Scene.prototype._captureScrollBlock = function');
  const capEnd = SCENE.indexOf('Scene.prototype._captureScrollBlockSnapshot = function');
  const cap = SCENE.slice(capStart, capEnd);
  assert.ok(cap.indexOf('ctx.fillRect') < 0 && cap.indexOf('ctx.strokeRect') < 0 &&
    cap.indexOf('#0e1014') < 0 && cap.indexOf('fillText') >= 0 &&
    cap.indexOf("snap.__ncContentShape = 'fallback'") >= 0,
    'R04-01 fallback paints real text glyphs only, never a rectangle/backing fill');
  assert.ok(SCENE.indexOf('contentOnly: true') >= 0 &&
    SCENE.indexOf("canvas.__ncContentShape = 'snapshot'") >= 0 &&
    SCENE.indexOf('canvas.__ncCaptureScale = scale') >= 0 &&
    SCENE.indexOf('canvas.__ncCssYOffset = 1.0 / Math.max(0.25, scale)') >= 0,
    'R04-01 cached snapshots use content-only capture with scale/alignment metadata');
  assert.ok(SCENE.indexOf('#0e1014') < 0,
    'R04-01 both scroll capture paths no longer fill the #0e1014 matte rectangle');
}

// ── Content shape, suppression and dispersion separated ──────────────────
{
  const updStart = SCENE.indexOf('Scene.prototype._updateScrollSource = function');
  const updEnd = SCENE.indexOf('Scene.prototype._scrollRowTarget = function');
  const upd = SCENE.slice(updStart, updEnd);
  assert.ok(upd.indexOf('0e1014') < 0 && upd.indexOf('ctx.clip(') < 0 &&
    upd.indexOf('strokeRect') < 0 && upd.indexOf('drawImage(op.snap') >= 0,
    'R04-01 source paints only content-shaped snapshots at live coordinates without scissor/backing');
  assert.ok(upd.indexOf('globalCompositeOperation = \'destination-out\'') >= 0 &&
    upd.indexOf('data-nc-scroll-mask') >= 0 &&
    upd.indexOf('if (overlayVisible)') >= 0,
    'R04-01 native holes remain punched and suppression applies only while overlay visible');
  assert.ok(upd.indexOf('_scrollSnapUsable') >= 0 &&
    upd.indexOf("snap.__ncContentShape === 'snapshot'") >= 0 &&
    upd.indexOf('_invalidateScrollBlock(el)') >= 0,
    'R04-01 stale/fallback cache layers are rejected and affected snapshots invalidated');
  assert.ok(SCENE.indexOf('Scene.prototype._scrollSnapUsable') >= 0 &&
    SCENE.indexOf("if (hasCapture) return false") >= 0 &&
    SCENE.indexOf('Math.abs(rect.width - snap.__ncCssW) > 1.0') >= 0 &&
    SCENE.indexOf('Math.abs(rect.height - snap.__ncCssH) > 1.0') >= 0,
    'R04-01 cache miss/fallback with capture available keeps live DOM; size mismatch rejected');
  assert.ok(/out\.style\.clipPath = 'none'/.test(SCENE) &&
    !/out\.style\.clipPath = 'inset\(/.test(SCENE) &&
    SCENE.indexOf('var clipTop = Math.max(0, Math.round(line));') >= 0,
    'R04-01 removes the viewport-wide frontier clip line while keeping band math');
  assert.ok(SCENE.indexOf('_scrollSpreadMargin') >= 0 &&
    SCENE.indexOf('outLeft: outLeft, outWidth: outWidth, margin: margin') >= 0 &&
    upd.indexOf('(op.r.left - vp.outLeft)') >= 0 &&
    upd.indexOf('op.r.top - vp.top - yOff') >= 0,
    'R04-01 lateral dust margin and snapshot-coordinate mapping share the frame viewport');
  assert.ok(SCENE.indexOf('_scrollEffectRect') >= 0 &&
    SCENE.indexOf('effectRect.top') >= 0 && SCENE.indexOf('effectRect.bottom') >= 0,
    'R04-01 effects are limited to a bounded band around the scroller frontier');
}

// ── Shader: transparent content coverage, bounded core, smooth crossfade ──
{
  assert.ok(SCROLL_SRC.indexOf('uAlphaMask > 0.5') >= 0 &&
    SCROLL_SRC.indexOf('float rawP = 4.0 * p2 * (1.0 - p2);') >= 0 &&
    SCROLL_SRC.indexOf('float h5 = hash(c2 + vec2(11.3, 4.7));') >= 0 &&
    SCROLL_SRC.indexOf('float solid = smoothstep(0.86, 0.995, tShape);') >= 0 &&
    SCROLL_SRC.indexOf('outColor = vec4(tex.rgb, tex.a * solid * inBounds);') >= 0,
    'R04-01 base pass paints content-shaped assembled pixels with bounded dispersion core');
  assert.ok(SCROLL_SRC.indexOf('uCover * coverA') >= 0 &&
    SCROLL_SRC.indexOf('uniform float uAlphaMask') >= 0 &&
    SCROLL_SRC.indexOf('float a = vAlpha * mask * tex.a * (1.0 - vSolid);') >= 0 &&
    SCROLL_SRC.indexOf('float rawP = 4.0 * p * (1.0 - p);') >= 0,
    'R04-01 particle pass cross-fades under assembled coverage and retains legacy shader path');
  assert.ok(SCROLL_SRC.indexOf('docCell') < 0 &&
    SCROLL_SRC.indexOf('beforeFrame?: () => void') >= 0 &&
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
  assert.ok(/html\[data-neural-ui\] \[data-nc-scroll-mask\]\s*\{[\s\S]{0,300}-webkit-text-fill-color:\s*transparent !important;/.test(CSS) &&
    !/html\[data-neural-ui\] \[data-nc-scroll-mask\][^{]*\{[^}]*\bbackground:\s*transparent/.test(CSS) &&
    !/html\[data-neural-ui\] \[data-nc-scroll-mask\][^{]*\{[^}]*opacity:\s*0/.test(CSS),
    'R04-01 suppression hides only glyph fill, not backgrounds/glass/whole block');
  const cssBlock = CSS.slice(CSS.indexOf('html[data-neural-ui] [data-nc-scroll-mask]'));
  for (const sel of ['input', 'textarea', 'select', '.secret-field', '.shop-price',
    '.log-panel', '.nc-problem', '[role="dialog"]', 'canvas', '.nc-ascii', 'neural-ascii']) {
    assert.ok(cssBlock.indexOf(sel) >= 0,
      'R04-01 suppression exemption keeps native control/private/ASCII/hole: ' + sel);
  }
  for (const sel of ['.nc-ascii', 'NEURAL-ASCII', '.nc-ascii-recipe']) {
    assert.ok(VENDOR.indexOf(sel) >= 0,
      'R04-01 content raster keeps existing native ASCII exclusion: ' + sel);
  }
}

// ── Per-frame consistency, resize, fractional scroll, invalidation ───────
{
  const updStart = SCENE.indexOf('Scene.prototype._updateScrollSource = function');
  const updEnd = SCENE.indexOf('Scene.prototype._scrollRowTarget = function');
  const upd = SCENE.slice(updStart, updEnd);
  assert.ok(upd.indexOf('scroller.getBoundingClientRect()') >= 0 &&
    upd.indexOf('Math.abs(srNow.left - vpNow.rawLeft) > 0.01') >= 0 &&
    upd.indexOf('Math.round(scroller.clientHeight || 0) !== vpNow.height') >= 0 &&
    upd.indexOf('var topNow = Number(scroller.scrollTop) || 0;') >= 0 &&
    upd.indexOf('var dprScale = (out.width && vp.outWidth) ? out.width / vp.outWidth') >= 0,
    'R04-01 one frame reads consistent scrollTop, scroller rect, buffer/DPR and re-layouts');
  assert.ok(SCENE.indexOf('new ResizeObserver(function ()') >= 0 &&
    SCENE.indexOf('visualViewport.addEventListener(\'resize\'') >= 0 &&
    SCENE.indexOf('window.addEventListener(\'orientationchange\'') >= 0 &&
    SCENE.indexOf('_scrollRo.disconnect') >= 0 &&
    SCENE.indexOf('_scrollVisualViewportHandler') >= 0,
    'R04-01 Telegram/keyboard/size changes invalidate layout and clean up observers');
  assert.ok(SCENE.indexOf('Scene.prototype._invalidateScrollBlock') >= 0 &&
    /for \(var ai = 0; ai < affected\.length; ai\+\+\) \{\s*self\._invalidateScrollBlock\(affected\[ai\]\);/.test(SCENE) &&
    SCENE.indexOf('if (contentChanged) self._invalidateScrollCache()') >= 0 &&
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
    prov.indexOf('node === cnode') >= 0,
    'B-1 content-only clone hides excluded/control descendants in place (layout preserved, no removal shift)');
  const snapBlock = VENDOR.slice(VENDOR.indexOf('function snapshot('),
    VENDOR.indexOf('function drawSnapshotTo('));
  assert.ok(snapBlock.indexOf('n.closest(\'[data-nc-snap-target="\' + targetMarker + \'"]\')') >= 0 &&
    /closest\([^\n]*targetMarker[^\n]*\)\) return false/.test(snapBlock),
    'B-1 ignoreElements does not remove target descendants; onclone hides them without shifting siblings');
  assert.ok(SCENE.indexOf("var ctrl = node.closest && node.closest('button, a[href]');") >= 0 &&
    SCENE.indexOf('if (ctrl && ctrl !== el) return true;') >= 0,
    'B-1 fallback keeps descendant controls as native holes but captures button-root blocks');
  assert.ok(/button:not\(\[data-nc-scroll-mask\]\), a\[href\]:not\(\[data-nc-scroll-mask\]\),/.test(CSS) &&
    CSS.indexOf('-webkit-text-fill-color: currentColor !important') >= 0,
    'B-1 CSS restores native descendant button/link labels without exempting masked button-root blocks');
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
  const snap = { width: 100, height: 60, __ncContentShape: 'snapshot',
    __ncCssW: 100, __ncCssH: 60 };
  const fallback = { width: 100, height: 60, __ncContentShape: 'fallback',
    __ncCssW: 100, __ncCssH: 60 };
  assert.strictEqual(s._scrollSnapUsable({}, snap, { width: 100, height: 60 }), true,
    'R04-01 valid snapshot accepted');
  assert.strictEqual(s._scrollSnapUsable({}, fallback, { width: 100, height: 60 }), false,
    'R04-01 fallback rejected on cache miss while html2canvas capture exists');
  assert.strictEqual(s._scrollSnapUsable({}, snap, { width: 110, height: 60 }), false,
    'R04-01 resized element rejects stale snapshot');
  sandbox.NeuralVendor = { hasCapture: () => false };
  assert.strictEqual(s._scrollSnapUsable({}, fallback, { width: 100, height: 60 }), true,
    'R04-01 content-shaped fallback remains usable when capture unavailable');
  const attrs = new Map([['data-nc-scroll-mask', '1']]);
  const el = {
    getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    setAttribute(k, v) { attrs.set(k, v); },
    removeAttribute(k) { attrs.delete(k); },
  };
  s._scrollCache = new Map([[el, snap]]);
  s._scrollCachePixels = 6000;
  s._scrollMaskedEls = [el];
  s._invalidateScrollBlock(el);
  assert.ok(!attrs.has('data-nc-scroll-mask') && !s._scrollCache.has(el) &&
    s._scrollSourceDirty === true,
    'R04-01 affected-block invalidation removes snapshot and unmasks native DOM');
  // Existing R03 frontier contract remains intact.
  s._scrollSettling = false;
  s.vendor = { scrollHost: { clientHeight: 800, scrollTop: 200 } };
  s._scrollPoint = () => 0.76;
  s._scrollBandHeight = () => 160;
  assert.strictEqual(s._scrollRowTarget(200 + 300), 1, 'R04-01 above band assembled target');
  assert.strictEqual(s._scrollRowTarget(200 + 850), 0, 'R04-01 below band target');
  const mid = s._scrollRowTarget(200 + 688);
  assert.ok(mid > 0.4 && mid < 0.6, 'R04-01 progressive transition inside band');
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
  s._scrollSnapshotEls = new WeakSet();
  s._scrollSnapshotFailed = new WeakSet();
  s._scrollBlockGen = new WeakMap();
  s._scrollCaptureSeq = 0;
  s._scrollCapturing = false;
  s._scrollSourceDirty = false;
  s._updateScrollSource = function () {};
  s._scheduleScrollPrewarm = function () {};
  s._evictScrollCache = function () {};
  const card = { isConnected: true,
    getBoundingClientRect: function () { return { left: 0, top: 0, width: 100, height: 80 }; } };
  s._scrollCandidateBlocksForPrewarm = function () { return [card]; };
  s._prewarmScrollNext();
  assert.strictEqual(resolvers.length, 1, 'B-2 race: initial capture started');
  const gen0 = s._scrollBlockGeneration(card);
  s._invalidateScrollBlock(card);
  assert.ok(s._scrollBlockGeneration(card) > gen0, 'B-2 race: mutation bumps block generation');
  resolvers[0]({ width: 100, height: 100, __ncContentShape: 'snapshot' });
  await new Promise(function (r) { setImmediate(r); });
  await new Promise(function (r) { setImmediate(r); });
  assert.ok(!s._scrollCache.has(card), 'B-2 race: stale in-flight canvas not stored');
  assert.ok(!s._scrollSnapshotEls.has(card), 'B-2 race: stale canvas not marked snapshotEls');
  assert.strictEqual(s._scrollCapturing, false, 'B-2 race: capturing flag released after discard');
  s._prewarmScrollNext();
  assert.strictEqual(resolvers.length, 2, 'B-2 race: affected block re-captured');
  const fresh = { width: 100, height: 100, __ncContentShape: 'snapshot' };
  resolvers[1](fresh);
  await new Promise(function (r) { setImmediate(r); });
  await new Promise(function (r) { setImmediate(r); });
  assert.strictEqual(s._scrollCache.get(card), fresh, 'B-2 race: fresh capture stored after invalidation');
  assert.ok(s._scrollSnapshotEls.has(card), 'B-2 race: fresh capture marked snapshotEls');
  console.log('ADMIN-UI-R2-CORRECTIVE-04-OK');
})().catch(function (e) {
  console.error(e);
  process.exit(1);
});
