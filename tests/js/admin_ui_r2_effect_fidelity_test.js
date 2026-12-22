'use strict';
/* ADMIN-UI-R2-EFFECT-FIDELITY-CORRECTIVE-02 — executable contracts for the
 * owner corrective reopen (Q01-Q02, V01-V02, S01-S02, D01-D03, P01, B01-B04,
 * T01, U01-U02, E01-E02/R01).
 *
 * Run: node tests/js/admin_ui_r2_effect_fidelity_test.js
 * Expected marker: ADMIN-UI-R2-EFFECT-FIDELITY-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const zlib = require('zlib');
const crypto = require('crypto');
const ROOT = path.join(__dirname, '..', '..');
const SCENE = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-scene.js'), 'utf8');
const CSS = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural.css'), 'utf8');
const INDEX = fs.readFileSync(path.join(ROOT, 'web/index.html'), 'utf8');
const APP = fs.readFileSync(path.join(ROOT, 'web/app.js'), 'utf8');
const CONSOLE_SRC = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-console.js'), 'utf8');
const VENDOR_SRC = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-vendor.js'), 'utf8');
const VHS_SRC = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/canvas-ui/src/VHSVanilla.ts'), 'utf8');
const SCROLL_SRC = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts'), 'utf8');
const DECRYPT_SRC = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/canvas-ui/src/DecryptRevealVanilla.ts'), 'utf8');
const SELECT_SRC = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts'), 'utf8');
const BUNDLE = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/canvas-ui.js'), 'utf8');
const GEN = fs.readFileSync(path.join(ROOT, 'tools/neural_brain_render.mjs'), 'utf8');
const PROV = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/canvas-ui/PROVENANCE.md'), 'utf8');

function loadScene() {
  const marker = '  root.NeuralScene = {';
  assert.ok(SCENE.includes(marker));
  const sandbox = {
    console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8ClampedArray, Float32Array, Promise, Map, WeakMap, Set, WeakSet,
    setTimeout: (fn) => { return 0; }, clearTimeout: () => {},
    performance: { now: () => 0 },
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

function makeAutoScene(Scene) {
  const s = new Scene({});
  s.visible = true;
  s.reduced = false;
  s._internalMode = null;
  s._autoMode = 'full';
  s._frameWarmupUntil = 0;
  s._sceneStartedAt = 0;
  s.frameTimes = [];
  s.effectTimes = [];
  s._budget = { thread: 0, vhs: 0, scroll: 0, decrypt: 0 };
  s._reasons = [];
  s._budgetChangedAt = 0;
  s._autoCooldownUntil = 0;
  s.slowSince = 0;
  s.fastSince = 0;
  s.sceneTime = 5;
  s.stats = {};
  s._emitSystemMode = () => {};
  s._resizeTargets = () => {};
  s._resizeVhs = () => {};
  s._applyVhs = () => {};
  s._renderStatic = () => {};
  s._updateVhsSourceIfNeeded = () => {};
  s._invalidateScrollCache = () => {};
  s._applyMode = () => {};
  return s;
}

function png(file) {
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
    assert.strictEqual(raw[y * stride], 0);
    rows.push(raw.slice(y * stride + 1, (y + 1) * stride));
  }
  return { w, h, rows };
}

// ── Q01: no visible effect/quality selector or preference ────────────────
assert.ok(!/nc-top-quality|<neural-select[^>]*Эффекты|Качество эффектов/.test(INDEX),
  'Q01 no quality selector markup in HTML');
assert.ok(INDEX.indexOf('Эффекты:') < 0 && INDEX.indexOf('neuralQuality') < 0,
  'Q01 no effects readout or preference binding in HTML');
assert.ok(!/neuralQualityOptions|setNeuralQuality/.test(APP),
  'Q01 computed options and setter removed from app.js');
assert.ok(/localStorage\.removeItem\('neural\.quality'\)/.test(APP) &&
  /localStorage\.removeItem\('neural\.vhs'\)/.test(APP) &&
  !/localStorage\.setItem\('neural\.(quality|vhs)'/.test(APP),
  'Q01 legacy keys are narrowly ignored/deleted, never written');
assert.ok(!/localStorage\.(getItem|setItem)\('neural\.(quality|vhs)'/.test(APP) &&
  !/localStorage\.(getItem|setItem)\('neural\.(quality|vhs)'/.test(SCENE),
  'Q01 old preferences cannot affect startup');
assert.ok(CSS.indexOf('.nc-top-quality') < 0 &&
  CSS.indexOf('.neural-vhs-off') < 0 &&
  CSS.indexOf('.nc-drawer-actions') < 0,
  'Q01 removed selector containers and dead preference CSS fully removed');
assert.ok(APP.indexOf('neural-quality-change') < 0 &&
  CONSOLE_SRC.indexOf('neural-system-mode-change') >= 0 &&
  SCENE.indexOf('neural-system-mode-change') >= 0,
  'Q01 internal mode notifications remain wired to subscribers');
assert.ok(!/качество эффектов|полные эффекты|лёгкие эффекты|без анимаций/i.test(
  INDEX.replace(/<!--[\s\S]*?-->/g, '')),
  'Q01 no first-run effect prompt or visible mode menu');
assert.ok(!/localStorage|prompt\(|confirm\(/.test(SCENE),
  'Q01 scene itself never uses user preference storage or dialogs');

// ── Q02: automatic maximum-safe configuration + stable budgets ───────────
assert.ok(SCENE.indexOf('this._autoMode = \'full\'') >= 0,
  'Q02 default internal mode is maximum available profile');
assert.ok(SCENE.indexOf('this._detectCaps()') >= 0 &&
  /webgl2:/.test(SCENE) && /canvas2d:/.test(SCENE) &&
  /htmlInCanvas:/.test(SCENE) && /canvasUi:/.test(SCENE) && /capture:/.test(SCENE),
  'Q02 feature detection covers WebGL2, Canvas2D, HTML-in-Canvas, vendor and capture');
assert.ok(/this\._drawBrainNoise/.test(SCENE) &&
  /if \(this\.reduced\) return 'off'/.test(SCENE) &&
  /setAttribute\('data-reduced'/.test(SCENE),
  'Q02 reduced-motion remains a system accessibility path');
assert.ok(/Slow.*\/ \*?|slowSince/.test(SCENE) &&
  /if \(dt > 0 && dt < 600/.test(SCENE) &&
  /p75/.test(SCENE) && /_applyBudgetLevel/.test(SCENE) &&
  /performance recovered/.test(SCENE),
  'Q02 stable sustained-window adaptation with recovery and launch/decode filtering');

{
  const { Scene } = loadScene();
  // Default auto policy = full; internal override only; reduced = off.
  const s = makeAutoScene(Scene);
  assert.strictEqual(s._mode(), 'full', 'Q02 default effective mode is full/max');
  s.reduced = true;
  assert.strictEqual(s._mode(), 'off', 'Q02 OS reduced motion forces static');
  s.reduced = false;
  s._setInternalMode('light');
  assert.strictEqual(s._mode(), 'light', 'Q02 internal diagnostic override works');
  s._setInternalMode(null);
  assert.strictEqual(s._mode(), 'full', 'Q02 auto restores full');

  // Single launch/decode hitch or short burst does not demote.
  const s2 = makeAutoScene(Scene);
  s2.frameTimes = new Array(40).fill(17).concat([220]);
  s2.effectTimes = new Array(20).fill(1);
  s2._autoTune(2000, 17);
  assert.deepStrictEqual(s2._budget, { thread: 0, vhs: 0, scroll: 0, decrypt: 0 });
  assert.strictEqual(s2._autoMode, 'full', 'Q02 isolated hitch does not demote');

  // Sustained slow window escalates per-layer budgets before light profile.
  const s3 = makeAutoScene(Scene);
  s3.frameTimes = new Array(40).fill(34);
  s3.effectTimes = new Array(20).fill(3);
  s3._autoTune(3000, 34);
  s3._autoTune(4600, 34);
  assert.strictEqual(s3._budget.thread, 1, 'Q02 sustained slow reduces thread budget');
  assert.strictEqual(s3._budget.vhs, 1, 'Q02 VHS budget reduced independently');
  assert.ok(s3._reasons.length >= 1 && /sustained/.test(s3._reasons[0].text),
    'Q02 budget reason recorded for engineering evidence');
  assert.strictEqual(s3.sceneTime, 5, 'Q02 phase preserved across budget changes');

  // Recovery returns to full after sustained fast window.
  const s4 = makeAutoScene(Scene);
  s4._budget = { thread: 1, vhs: 1, scroll: 1, decrypt: 0 };
  s4._autoMode = 'light';
  s4.frameTimes = new Array(40).fill(16);
  s4.effectTimes = new Array(20).fill(2);
  s4._autoTune(10000, 16);
  assert.strictEqual(s4._budget.thread, 1, 'Q02 recovery needs a sustained fast window');
  s4._autoTune(19000, 16);
  assert.strictEqual(s4._budget.thread, 0, 'Q02 fast recovery restores thread budget');
  assert.strictEqual(s4._budget.vhs, 0, 'Q02 fast recovery restores VHS budget');
  assert.strictEqual(s4._autoMode, 'full', 'Q02 fast recovery restores full profile after hysteresis');

  // Continuous real-frame recovery: sustained fast frames from light/budget 2
  // must reach full through the real intermediate 4s budget branch.
  const s4c = makeAutoScene(Scene);
  s4c._budget = { thread: 2, vhs: 2, scroll: 2, decrypt: 2 };
  s4c._autoMode = 'light';
  s4c._frameWarmupUntil = 0;
  s4c._autoCooldownUntil = 0;
  let fullAt = null;
  let budgetZeroAt = null;
  for (let f = 0; f < 2100; f++) {
    const ms = f * 16.7;
    s4c.frameTimes = s4c.frameTimes || [];
    s4c.frameTimes.push(16.7);
    if (s4c.frameTimes.length > 120) s4c.frameTimes.shift();
    s4c.effectTimes = s4c.effectTimes || [];
    s4c.effectTimes.push(1.5);
    if (s4c.effectTimes.length > 60) s4c.effectTimes.shift();
    s4c._autoTune(ms, 16.7);
    if (budgetZeroAt == null && f > 100 && s4c._budget.thread === 0 &&
        s4c._budget.vhs === 0 && s4c._budget.scroll === 0 && s4c._budget.decrypt === 0) {
      budgetZeroAt = ms;
    }
    if (fullAt == null && s4c._autoMode === 'full') fullAt = ms;
  }
  assert.ok(budgetZeroAt != null && budgetZeroAt < 12000,
    'Q02 continuous fast frames restore budgets after cooldown: ' + budgetZeroAt);
  assert.ok(fullAt != null, 'Q02 continuous fast frames reach full recovery');
  assert.strictEqual(s4c._autoMode, 'full', 'Q02 effective mode recovered to full');
  assert.deepStrictEqual(s4c._budget, { thread: 0, vhs: 0, scroll: 0, decrypt: 0 });

  // Scroll budget shifts preserve prewarmed safe snapshots (no mid-scroll wipe).
  const s4s = makeAutoScene(Scene);
  const cachedSnap = { width: 10, height: 10 };
  s4s._scrollCache = new Map([['block', cachedSnap]]);
  s4s._scrollCachePixels = 100;
  s4s.vendor = { scrollEngine: { setOptions: () => {} } };
  let invalidated = 0;
  s4s._invalidateScrollCache = () => { invalidated++; };
  s4s._applyBudgetLevel('scroll', 2, 'test');
  assert.strictEqual(invalidated, 0, 'Q02 scroll budget change preserves prewarmed cache');
  assert.strictEqual(s4s._scrollCache.get('block'), cachedSnap,
    'Q02 cached snapshot reused after scroll budget change');

  // All layers documented in stats.
  const s5 = makeAutoScene(Scene);
  s5.stats = {};
  s5.threadOk = true;
  s5.vendor = { vhs: {}, scrollEngine: {}, revealItems: [] };
  s5._scrollCache = new Map();
  s5._updateStats(16, true);
  assert.ok(s5.stats.layers && s5.stats.layers.thread && s5.stats.layers.vhs &&
    s5.stats.layers.scroll && s5.stats.layers.decrypt && s5.stats.layers.brain &&
    s5.stats.layers.select, 'Q02 engineering stats report each layer');
}

// ── V01/V02: original VHS shader over live safe geometry ─────────────────
assert.ok(VHS_SRC.indexOf('export function createVHS') >= 0 &&
  VHS_SRC.indexOf('resolutionScale?: number') >= 0 &&
  VHS_SRC.indexOf('invalidateSource') >= 0 &&
  BUNDLE.indexOf('invalidateSource') >= 0 &&
  BUNDLE.indexOf('resolutionScale') >= 0,
  'V01 original Canvas UI VHS shader with minimal transparent adapter hooks');
assert.ok(SCENE.indexOf('_prepareVhsField') >= 0 &&
  SCENE.indexOf('_drawVhsSignal') >= 0 &&
  SCENE.indexOf('createVHS') >= 0 &&
  /wave:\s*0\.9/.test(SCENE) && /jitter:\s*0\.22/.test(SCENE) &&
  /crease:\s*0\.12/.test(SCENE) && /switching:\s*0\.05/.test(SCENE) &&
  /aberration:\s*1\.6/.test(SCENE) && /scanlines:\s*0\.08/.test(SCENE),
  'V01 shader params include wave/jitter/crease/switching/grain/chroma/scanlines');
assert.ok(SCENE.indexOf('_collectVhsGeometry') < 0 &&
  SCENE.indexOf('_paintVhsBrainPatch') < 0 &&
  SCENE.indexOf('_vhsEls') < 0 &&
  !/if \(it\.bw > 0\)/.test(SCENE) &&
  !/rgb\(229, 231, 235\)/.test(SCENE),
  'V01 VHS uses the live background field, never stale layout geometry or invented outlines');
assert.ok(SCENE.indexOf('var field = (this._vhsFieldValid && this._vhsFieldCanvas)') >= 0 &&
  SCENE.indexOf('ctx.drawImage(field, 0, 0, targetW, targetH)') >= 0 &&
  SCENE.indexOf('this._prepareVhsField(ms, false)') >= 0 &&
  SCENE.indexOf("this._vhsFieldValid = true") >= 0,
  'V01 same-tick offscreen field copy feeds the VHS signal with safe fallback');
assert.ok(SCENE.indexOf("this.vendor.vhs.invalidateSource()") >= 0 &&
  SCENE.indexOf("this.vendor.vhs.resize()") >= 0 &&
  /_vhsResolutionScale/.test(SCENE),
  'V01 engine texture/source refreshes without recreating the context or resetting phase');
assert.ok(!/animation:\s*nc-(grain|tracking)/.test(CSS) &&
  CSS.indexOf('@keyframes nc-grain') < 0 && CSS.indexOf('@keyframes nc-tracking') < 0 &&
  CSS.indexOf('.nc-vhs__track { display: none !important; }') >= 0,
  'V02 looping CSS grain/tracking band is not the implementation');
assert.ok(/\.nc-vhs-output[\s\S]{0,220}opacity:\s*0\.30/.test(CSS) &&
  /\.nc-vhs\.has-engine::before[\s\S]{0,120}display:\s*none/.test(CSS),
  'V02 original shader output is the primary path; CSS fallback is static only');
assert.ok(CSS.indexOf('vhs-grain.png') < 0 &&
  CSS.indexOf('background-image: var(--nc-vhs-grain, none)') >= 0 &&
  /background-size:\s*100% 100%/.test(CSS) && /background-repeat:\s*no-repeat/.test(CSS) &&
  SCENE.indexOf('_syncVhsGrainFallback') >= 0,
  'V02 fallback uses one generated full-screen static grain layer, no CSS tiling');

// ── S01/S02: real scroller geometry, frontier + prewarm + original shader ─
assert.ok(SCROLL_SRC.indexOf('coverAlpha?: boolean') >= 0 &&
  SCROLL_SRC.indexOf('uniform float uAlphaMask') >= 0 &&
  SCROLL_SRC.indexOf('uCover * coverA') >= 0,
  'S01 raster cover preserves transparent holes for native controls');
assert.ok(SCENE.indexOf('main.scroll-area, .nc-main') >= 0 &&
  SCENE.indexOf('function scrollZones(height)') >= 0 &&
  SCENE.indexOf('function scrollStrength(y, z)') >= 0 &&
  SCENE.indexOf('function touchesZone(rect, top, z)') >= 0,
  'R05B real scroll host and two-zone edge geometry (band formula + pad)');
assert.ok(SCENE.indexOf('function indexTextParts(root, scroller, put)') >= 0 &&
  SCENE.indexOf('FX_SPATIAL_STEP = 128') >= 0 &&
  SCENE.indexOf('FX_LINE_CONTAINER_SELECTOR') >= 0 &&
  SCENE.indexOf('fxElementHasChildText') >= 0,
  'R05B long content split by rows/targets into 128px spatial index, not neutral strips');
assert.ok(/_prewarmScrollNext/.test(SCENE) &&
  /chooseScrollRaster/.test(SCENE) &&
  /_buildScrollBlocks/.test(SCENE) &&
  /_invalidateScrollCache/.test(SCENE) &&
  /SCROLL_EXCLUDE/.test(SCENE) &&
  /scrollParts: true/.test(SCENE),
  'R05B prewarmed heavy cache with immediate fast fallback and bounded invalidation');
assert.ok(/destination-out/.test(SCENE) &&
  /_settleScrollNow/.test(SCENE) &&
  /_hideScrollOverlay/.test(SCENE) &&
  /_scrollRowTarget[\s\S]{0,420}this\._scrollSettling/.test(SCENE),
  'R05B safe holes, clean settle handoff and settle-state target');
assert.ok(!/window\.addEventListener\('scroll'[\s\S]{0,120}preventDefault/.test(SCENE) &&
  /scroller\.addEventListener\('scroll', onScroll, \{ passive: true \}\)/.test(SCENE),
  'S02 no JavaScript scroll hijack; passive listeners only');

{
  const { Scene } = loadScene();
  const s = new Scene({});
  s.vendor = { scrollHost: null };
  s._scrollSettling = false;
  s.reduced = false;
  s.vendor.scrollHost = { clientHeight: 800, scrollTop: 200 };
  s._fxFrame = { scrollTop: 200, z: Scene.scrollZones(800) };
  assert.strictEqual(s._scrollRowTarget(200), 0.5, 'R05B top edge starts scattered at 0.5');
  assert.strictEqual(s._scrollRowTarget(200 + 800), 0.5, 'R05B bottom edge starts scattered at 0.5');
  assert.strictEqual(s._scrollRowTarget(200 + 400), 1, 'R05B center stays assembled');
  const mid = s._scrollRowTarget(200 + 40);
  assert.ok(mid > 0.5 && mid < 1, 'R05B progressive transition inside edge zone: ' + mid);
  s._scrollSettling = true;
  assert.strictEqual(s._scrollRowTarget(200 + 800), 1,
    'R05B settle target assembles visible content cleanly');
}

// ── D01/D02/D03: meaningful local decrypt transition + arbitration ────────
assert.ok(SCENE.indexOf('_drawRevealFallbackSource') >= 0 &&
  SCENE.indexOf('_pickRevealElement') >= 0 &&
  /_localArea/.test(SCENE) &&
  /clamp\(320 \+ Math\.sqrt\(r0\.width \* r0\.height\) \* 0\.36, 360, 520\)/.test(SCENE) &&
  SCENE.indexOf('_collectRevealSectionTargets') >= 0 &&
  SCENE.indexOf('_revealComposition') >= 0,
  'D01 local semantic area/composition, immediate structural source and 360-520ms duration');
assert.ok(SCENE.indexOf("ctx.fillStyle = '#08090b'") >= 0 &&
  SCENE.indexOf('REVEAL_INPUT_SELECTOR') >= 0 &&
  SCENE.indexOf('.model-task-drawer__head') >= 0 &&
  SCENE.indexOf('.palette-panel') >= 0 &&
  SCENE.indexOf('NeuralVendor.snapshot(target') < 0 &&
  SCENE.indexOf('elapsed > 260') < 0,
  'D01/D02 opaque cipher source, structured content bars, dialog shells and no delayed snapshot overlay');
assert.ok(SCENE.indexOf('item.inputSafe') >= 0 &&
  APP.indexOf('inputSafe: dialogShell') >= 0 &&
  SCENE.indexOf('REVEAL_INPUT_SELECTOR') >= 0,
  'D02 dialog input-safe reveal without global typing skip or filter holes');
assert.ok(SCENE.indexOf('setReveal') >= 0 &&
  DECRYPT_SRC.indexOf('setReveal') >= 0 &&
  DECRYPT_SRC.indexOf('invalidateSource') >= 0 &&
  !/createDecryptReveal[\s\S]{0,400}pointermove/.test(SCENE),
  'D01 original shader explicit progress; no synthetic pointer moves');
assert.ok(/vendor\.revealItems/.test(SCENE) &&
  /rectsIntersect/.test(SCENE) &&
  /_cancelRevealTransitions\(false, region[^)]*\)/.test(SCENE) &&
  /styleRectFor\(crNow\)/.test(SCENE) && /rectsIntersect/.test(SCENE),
  'D02 regional arbitration tracks instances/rects instead of a global kill switch');
assert.ok(SCENE.indexOf('_lastRevealTarget === target && nowMs0 - (this._lastRevealAt || 0) < 900') >= 0,
  'D01 repeated watches/polls cannot replay transition over working content');
assert.ok(/item\._guardTimer/.test(SCENE) &&
  /wrappedCleanup/.test(SCENE) &&
  /_onEscape/.test(SCENE) &&
  /item\._moveListener/.test(SCENE),
  'D02 guard timers, Escape and scroll/resize cleanup prevent stale masks');

// ── P01: Particle Select preserved on real native selects ────────────────
assert.ok(CONSOLE_SRC.indexOf('createParticleSelect') >= 0 &&
  SELECT_SRC.indexOf('export function createParticleSelect') >= 0 &&
  BUNDLE.indexOf('createParticleSelect') >= 0,
  'P01 original Canvas UI ParticleSelect remains the real adapter engine');
assert.ok(CONSOLE_SRC.indexOf("mode: 'particle'") >= 0 &&
  CONSOLE_SRC.indexOf('spawnButtonBurst') >= 0 &&
  SCENE.indexOf('selectBurst') >= 0,
  'P01 particle mode and local button impulse retained');
assert.ok(CONSOLE_SRC.indexOf('neural-modules-ready') >= 0 &&
  CONSOLE_SRC.indexOf('enhanceSelects') >= 0 &&
  INDEX.indexOf('<select') >= 0,
  'P01 selects still mount after removal of quality selector');

// ── B01-B04: first-screen brain, material, noise field, lifecycle ────────
assert.ok(/class="nc-brain__poster"[\s\S]{0,220}prisma-static\.png\?v=8/.test(INDEX) &&
  /fetchpriority="high"/.test(INDEX) &&
  /class="nc-brain__status"/.test(INDEX),
  'B01 early poster img and honest failure fallback are in the first working shell');
assert.ok(SCENE.indexOf('_attachBrainPoster') >= 0 &&
  /delay = \(STATIC_READY \|\| STATIC_FAILED\) \? 30 : 450/.test(SCENE) &&
  /BRAIN_TIMING\.firstDrawnAt/.test(SCENE) &&
  /data-brain-ready/.test(SCENE),
  'B01 poster drawn independently before lazy atlas; timing instrumented');
assert.ok(/\.nc-brain img\.nc-brain__poster/.test(CSS) &&
  /\.nc-brain\[data-brain-ready\] img\.nc-brain__poster/.test(CSS) &&
  /\.nc-brain__noise[\s\S]{0,260}opacity:\s*0\.92/.test(CSS),
  'B01/B03 stable brain box, poster handoff and light cold noise field');
assert.ok(/cbRidge/.test(GEN) && /verts\.push\(\[x, y, z, rr, 0\.08 \* Math\.max\(0, cp\), cbRidge\]\)/.test(GEN) &&
  /opaque black pixels/.test(GEN),
  'B02 cerebellum vertex has 6 components and generator rejects opaque black frames');
assert.ok(GEN.indexOf('a < 0.04') < 0 &&
  /boxBlur\(smallA/.test(GEN) &&
  /haloField/.test(GEN) &&
  /dash/.test(GEN) && /palette\(/.test(GEN) &&
  /smoothStep\(0\.54, 0\.88/.test(GEN) &&
  /targetW = FW \* 0\.70/.test(GEN),
  'B02 generator uses multi-scale alpha falloff, groove-preserving palette and angled volume');
assert.ok(/y\s*=\s*-0\.18 - 0\.52/.test(GEN) && /longitudinal fissure/i.test(GEN) &&
  !/STEM|stemStart|stemVerts/.test(GEN),
  'B02 rounded underside without stem and explicit midline fissure');
assert.ok(GEN.indexOf('OUT_EVIDENCE') >= 0 &&
  fs.existsSync(path.join(ROOT, 'plans/features/admin-ui-r2-corrective-02/evidence/brain')));

{
  const still = png(path.join(ROOT, 'web/static/neural/brain/prisma-static.png'));
  assert.deepStrictEqual([still.w, still.h], [320, 280]);
  let partial = 0, opaque = 0, transparent = 0, borderOpaque = 0;
  let minX = still.w, maxX = 0, minY = still.h, maxY = 0;
  for (let y = 0; y < still.h; y++) {
    for (let x = 0; x < still.w; x++) {
      const a = still.rows[y][x * 4 + 3];
      if (a === 0) transparent++;
      else if (a === 255) opaque++;
      else partial++;
      if (a > 8) {
        if (x < minX) minX = x; if (x > maxX) maxX = x;
        if (y < minY) minY = y; if (y > maxY) maxY = y;
        if (x === 0 || y === 0 || x === still.w - 1 || y === still.h - 1) borderOpaque++;
      }
    }
  }
  assert.ok(partial > 400 && partial < 12000,
    'B02 soft irregular edge has a real partial-alpha band: ' + partial);
  assert.ok(opaque > 10000, 'B02 solid brain body remains opaque: ' + opaque);
  assert.strictEqual(borderOpaque, 0, 'B02 atlas cell padding prevents neighbor bleed');
  const countBlackOpaque = (rows, w, h, x0, y0) => {
    let n = 0;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const r = rows[y0 + y], o = (x0 + x) * 4;
        if (r[o + 3] === 255 && r[o] < 12 && r[o + 1] < 12 && r[o + 2] < 12) n++;
      }
    }
    return n;
  };
  assert.strictEqual(countBlackOpaque(still.rows, 320, 280, 0, 0), 0,
    'B02 zero opaque pure-black pixels in static poster');
  const bw = (maxX - minX + 1) / still.w, bh = (maxY - minY + 1) / still.h;
  assert.ok(bw >= 0.50 && bw <= 0.78 && bh >= 0.42 && bh <= 0.72,
    'B02 object fills useful brain window proportion: ' + bw.toFixed(2) + 'x' + bh.toFixed(2));
  const atlas = png(path.join(ROOT, 'web/static/neural/brain/prisma-atlas.png'));
  assert.deepStrictEqual([atlas.w, atlas.h], [2560, 2240]);
  const seen = new Set();
  for (let fi = 0; fi < 64; fi++) {
    const col = fi % 8, row = Math.floor(fi / 8);
    const h = crypto.createHash('sha256');
    for (let y = 0; y < 280; y++) {
      h.update(atlas.rows[row * 280 + y].slice(col * 320 * 4, (col + 1) * 320 * 4));
    }
    seen.add(h.digest('hex'));
  }
  assert.strictEqual(seen.size, 64, 'B04 all 64 atlas frames unique');
  for (let fi = 0; fi < 64; fi++) {
    const col = fi % 8, row = Math.floor(fi / 8);
    assert.strictEqual(countBlackOpaque(atlas.rows, 320, 280, col * 320, row * 280), 0,
      'B02/B04 zero opaque pure-black pixels in atlas frame ' + fi);
  }
}
assert.ok(SCENE.indexOf('BRAIN_FPS = 8') >= 0 &&
  SCENE.indexOf('BRAIN_CYCLE_SECONDS = 8') >= 0 &&
  SCENE.indexOf('this.sceneTime % 7.3') < 0,
  'B04 single 8s / 8fps cycle without repetitive 7.3s flash');

// ── T01: Thread light visibility + recipe preservation ───────────────────
assert.ok(/--nc-bg-opacity:\s*0\.78/.test(CSS) &&
  /\.card,[\s\S]{0,700}background-color:\s*rgba\(16, 19, 23, 0\.80\)/.test(CSS) &&
  /\.nc-bg::after[\s\S]{0,260}rgba\(8, 9, 11, 0\.30\)/.test(CSS),
  'T01 Thread light is no longer buried under opaque fills/gradients');
assert.ok(/this\._renderGL\(this\.sceneTime\)/.test(SCENE) &&
  /uPhase/.test(SCENE) && /120/.test(SCENE),
  'T01 Thread recipe/scheduler cycle remains intact');

// ── U01/U02 / E01-E02: targeted UI/data/launch contracts ─────────────────
assert.ok(/--nc-rail:\s*#8f9bae/.test(CSS) &&
  /--nc-rail:\s*#c2c5ca/.test(CSS) &&
  /border-top:\s*1px solid #454c58/.test(CSS) &&
  /\.card \.card[\s\S]{0,520}background-color:\s*rgba\(22, 26, 31, 0\.68\)/.test(CSS),
  'U01 frame rails toned and card hierarchy separated');
assert.ok(/\.module-group \.module-list[\s\S]{0,260}repeat\(auto-fit, minmax\(min\(100%, 220px\), 1fr\)\)/.test(CSS),
  'U01 module grid uses available width evenly');
assert.ok(/permsoc-nochat[\s\S]{0,260}padding:\s*12px 14px/.test(CSS) &&
  /data-permsoc-pick-chat/.test(INDEX) &&
  /activeTab === 'permsoc' && !isChatContext\(\)/.test(INDEX),
  'U02 PERMsoc global scope compact state without false role denial');
assert.ok(/cognitionGraphLoading/.test(APP) &&
  /_cogGraphBusy/.test(APP) &&
  /data-cog-retry/.test(INDEX) &&
  /cogStatus\.kind !== 'not_loaded'/.test(INDEX.replace(/\s+/g, ' ')),
  'U02 cognitive map single-flight, single loading row and explicit retry');
assert.ok(/\.nc-home-hero \.nc-brain \{ order: 0 !important; min-height: 222px; \}/.test(CSS),
  'U01 mobile keeps brain after important status data');
assert.ok(/median|performance\.now|nowMs\(\)/.test(SCENE) &&
  /firstDrawnAt/.test(SCENE) &&
  /data-gl-lost/.test(SCENE) &&
  /hidden/.test(SCENE) && /off/.test(SCENE),
  'E01/E02/R01 launch timing, hidden/reduced and context-loss lifecycle remain instrumented');

// ── A-SRC provenance / reproducible build / original engines ─────────────
assert.ok(/004b8332a4cc63b49a0d56c62a5f34e1245c75ee/.test(PROV) &&
  /MIT \+ Commons Clause/.test(PROV),
  'A-SRC Canvas UI upstream revision and license are preserved');
assert.ok(/esbuild web\/static\/neural\/vendor\/canvas-ui\/src\/index\.ts --bundle --format=iife/.test(
  PROV) || /esbuild/.test(PROV),
  'A-SRC reproducible bundle build documentation exists');
for (const [name, src, marker] of [
  ['VHS', VHS_SRC, 'float noise (vec2 v)'],
  ['ParticleScroll', SCROLL_SRC, 'uniform sampler2D uRowTex'],
  ['DecryptReveal', DECRYPT_SRC, 'uPointer'],
  ['ParticleSelect', SELECT_SRC, 'createParticleSelect'],
]) {
  assert.ok(src.indexOf(marker) >= 0, 'A-SRC original algorithm retained: ' + name);
}
assert.ok(VENDOR_SRC.indexOf('SENSITIVE_SELECTOR') >= 0 &&
  VENDOR_SRC.indexOf('drawSnapshotTo') >= 0 &&
  VENDOR_SRC.indexOf('createParticleScroll') >= 0 &&
  VENDOR_SRC.indexOf('createParticleSelect') >= 0,
  'A-SRC adapters still expose the original engines and safe local capture');

console.log('ADMIN-UI-R2-EFFECT-FIDELITY-OK');
