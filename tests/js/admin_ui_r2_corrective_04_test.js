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
    upd.indexOf('_scrollCacheRemove(el)') >= 0,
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
  assert.ok(SCENE.indexOf('_clearScrollMasks()') >= 0 &&
    SCENE.indexOf('_scrollOverlayVisible = false') >= 0 &&
    /_showScrollOverlay = function \(\) \{[\s\S]{0,300}_scrollOverlayVisible = true/.test(SCENE) &&
    /_hideScrollOverlay = function \(\) \{[\s\S]{0,300}_clearScrollMasks\(\)/.test(SCENE),
    'R04-01 settle/hide fully releases visible layer and restores native DOM text');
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

console.log('ADMIN-UI-R2-CORRECTIVE-04-OK');
