'use strict';
/* R05-FX executable contracts (corrective spec 05 §4):
 * FX-01 Particle Scroll: preparation priority around the working band in both
 * directions, content-wide block index without per-scroll tree rebuild,
 * theme/font/value/height invalidation, selection/secret/header holes,
 * same-frame drawn-only masks + immediate DOM fallback, tuned visible assembly
 * and reduced-motion preservation.
 * FX-02 Particle Select scope menu: real opaque list owns data/geometry/search/
 * focus; passive surface-only ParticleSelect draws transient particles only
 * (no panel replica/frame/background/duplicated text), follows active row on
 * hover/keyboard/scroll, tracks panel geometry after layout, cleans up on
 * Escape/outside/route/rapid reopen, and survives Android sheet portal geometry.
 * Run: node tests/js/r05_fx_effects_test.js
 * Expected marker: R05-FX-EFFECTS-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const SCENE = read('web/static/neural/neural-scene.js');
const CONSOLE_SRC = read('web/static/neural/neural-console.js');
const CSS = read('web/static/neural/neural.css');
const APP = read('web/app.js');
const INDEX = read('web/index.html');
const PROV = read('web/static/neural/vendor/canvas-ui/PROVENANCE.md');
const SELECT_SRC = read('web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts');
const SELECT_BUNDLE = read('web/static/neural/vendor/canvas-ui.js');
const SCROLL_SRC = read('web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts');

function loadScene() {
  const marker = '  root.NeuralScene = {';
  const sandbox = {
    console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8ClampedArray, Float32Array, Uint8Array, Promise, Map, WeakMap, Set, WeakSet,
    setTimeout: () => 0, clearTimeout: () => {},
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

// ── FX-01: preparation, indexing, invalidation and same-frame masks ───────
const buildStart = SCENE.indexOf('Scene.prototype._buildScrollBlocks = function');
const buildEnd = SCENE.indexOf('Scene.prototype._ensureScrollBlocksForViewport = function');
const buildBlock = SCENE.slice(buildStart, buildEnd + 1600);
assert.ok(buildBlock.indexOf('var margin = ch * 1.25') < 0 &&
  buildBlock.indexOf('r.bottom < sr.top - margin') < 0 &&
  SCENE.indexOf('this._scrollBlocksDirty = false;') >= 0,
  'FX-01 block index covers route content once; no viewport-margin truncation');
assert.ok(buildBlock.indexOf('if (!this._scrollBlocksDirty && (this._scrollBlocks || []).length) return false;') >= 0 &&
  !/Scene\.prototype\._ensureScrollBlocksForViewport = function[\s\S]{0,500}shifted/.test(SCENE),
  'FX-01 scroll frames reuse the block index instead of rebuilding the tree');
const candStart = SCENE.indexOf('Scene.prototype._scrollCandidateBlocksForPrewarm = function');
const candEnd = SCENE.indexOf('Scene.prototype._cancelScrollPrewarm = function');
const cand = SCENE.slice(candStart, candEnd);
assert.ok(cand.indexOf('fxCoreZoneRects') >= 0 &&
  cand.indexOf('dTop') >= 0 && cand.indexOf('dBottom') >= 0 &&
  cand.indexOf('inTop') >= 0 && cand.indexOf('inBottom') >= 0 &&
  cand.indexOf('directional') >= 0 &&
  cand.indexOf('sr.top - ch * 1.7') >= 0 && cand.indexOf('sr.bottom + ch * 1.7') >= 0,
  'R05B prewarm prioritizes current two-zone intersections then next lines in movement direction');
const evictStart = SCENE.indexOf('Scene.prototype._scrollCacheLayout = function');
const evictEnd = SCENE.indexOf('Scene.prototype._scrollCacheStore = function');
const evictSrc = SCENE.slice(evictStart, evictEnd);
assert.ok(evictStart >= 0 && evictEnd > evictStart &&
  evictSrc.indexOf('inBand') >= 0 && evictSrc.indexOf('b.dist - a.dist') >= 0 &&
  SCENE.indexOf('cdist > evictable[0].dist') >= 0 &&
  SCENE.indexOf('Rejected by the heavy cache cap') >= 0,
  'FX-01 cache cap evicts farthest rows first and never evicts the active band for a farther candidate');
assert.ok(SCENE.indexOf('this._scheduleScrollPrewarm(0);') >= 0 &&
  /_scrollSettleTimer = setTimeout\(function \(\) \{[\s\S]{0,200}\}, 130\)/.test(SCENE) &&
  /_scrollHideTimer = setTimeout\(function \(\) \{[\s\S]{0,500}\}, 500\)/.test(SCENE) &&
  SCENE.indexOf('if (this._scrollSettling === false) return;') >= 0 &&
  SCENE.indexOf('_scheduleScrollPrewarm(8)') >= 0,
  'R05B quiet 130ms/hard 500ms settle handoff; prewarm still avoids active scroll frames');
assert.ok(SCENE.indexOf('Scene.prototype._scheduleScrollStyleInvalidation = function') >= 0 &&
  SCENE.indexOf("document.fonts.addEventListener('loadingdone'") >= 0 &&
  SCENE.indexOf("document.fonts.ready") >= 0 &&
  SCENE.indexOf('prefers-color-scheme: dark') >= 0 &&
  SCENE.indexOf('data-font-scale') >= 0 &&
  /detachScroll = function[\s\S]{0,2600}_scrollThemeMo\.disconnect/.test(SCENE) &&
  /detachScroll = function[\s\S]{0,3200}_scrollFontHandler/.test(SCENE),
  'FX-01 font/size/theme/scheme changes invalidate prepared snapshots with cleanup');
const exStart = SCENE.indexOf('var SCROLL_EXCLUDE = [');
const exEnd = SCENE.indexOf('function _rectVisibleIn', exStart);
const exBlock = SCENE.slice(exStart, exEnd);
for (const sel of ['.nc-scope-select-effect', '#scope-panel', '.scope-panel',
  '.main-header', '.nc-statusbar', '.app-sidebar']) {
  assert.ok(exBlock.indexOf(sel) >= 0, 'FX-01 scroll exclusion keeps native layer: ' + sel);
}
assert.ok(SCENE.indexOf('selRange.intersectsNode(el)') >= 0 &&
  SCENE.indexOf('window.getSelection()') >= 0 &&
  SCENE.indexOf('var drawn = [];') >= 0 &&
  SCENE.indexOf('var drawnOk = false;') >= 0 &&
  SCENE.indexOf('if (drawnOk) drawn.push(op);') >= 0 &&
  SCENE.indexOf('_fxConfirmScrollFrame') >= 0 &&
  SCENE.indexOf('if (!ctx) {') >= 0 &&
  SCENE.indexOf('this._clearScrollMasks();') >= 0 &&
  SCENE.indexOf('this._hideScrollOverlay();') >= 0,
  'R05B selected text/secret/controls stay native; masks only after drawn frame confirmation; ctx failure restores DOM');
assert.ok(/size: 2\.0/.test(SCENE) && /fade: 1\.0/.test(SCENE) &&
  /settle: 0\.5/.test(SCENE) && /lagLimit: 12/.test(SCENE) &&
  /spread: 26/.test(SCENE) && /stagger: 0\.22/.test(SCENE),
  'FX-01 tuned original Canvas UI options preserve anchored scatter/lag mechanics');
assert.ok(SCENE.indexOf("this.root.setAttribute('data-scroll-effect', '1')") >= 0 &&
  SCENE.indexOf("this.root.removeAttribute('data-scroll-effect')") >= 0 &&
  !/\.app-shell\[data-scroll-effect="1"\] \.nc-bg canvas/.test(CSS) &&
  !/\.app-shell\[data-scroll-effect="1"\] \.nc-vhs-output/.test(CSS) &&
  CSS.indexOf('data-scroll-effect="1"') < 0,
  'FX-01/BG2 scroll frontier keeps resting background/VHS exposure without global brightness jumps');
assert.ok(SCROLL_SRC.indexOf('uniform float uAlphaMask') >= 0 &&
  SELECT_SRC.indexOf('createParticleSelect') >= 0 &&
  SCENE.indexOf('_setInternalMode') >= 0 &&
  SCENE.indexOf("if (this.reduced || this._mode() === 'off') return;") >= 0 &&
  !/localStorage/.test(SCENE) && !/nc-top-quality|neuralQuality/.test(INDEX + APP),
  'FX-01 original Canvas UI engine, reduced motion and no quality selector preserved');

// Runtime priority check: intersecting band first, then nearest both sides.
{
  const { Scene } = loadScene();
  const s = new Scene({});
  s.vendor.scrollHost = {};
  s._scrollSnapshotEls = new Set();
  s._scrollSnapshotFailed = new Set();
  s._fxFailures = new Map();
  s._fxKeys = new WeakMap();
  s._fxFrame = { scrollTop: 0, z: Scene.scrollZones(800) };
  s._fxScrollDir = 0;
  const mk = (name, top, bottom) => ({ isConnected: true, getBoundingClientRect: () => ({
    top, bottom, left: 0, right: 100, width: 100, height: bottom - top }) });
  const elBelowFar = mk('below-far', 1300, 1400);
  const elAboveNear = mk('above-near', 500, 590);
  const elBand = mk('band', 660, 760);
  const elBelowNear = mk('below-near', 900, 980);
  s.vendor.scrollHost.getBoundingClientRect = () => ({
    top: 0, bottom: 800, left: 0, right: 1000, width: 1000, height: 800 });
  s.vendor.scrollHost.clientHeight = 800;
  const recOf = (el) => ({ el, key: s._fxKeyEntry(el, 'text').key, role: 'text',
    noHeavy: false });
  s._scrollBlocks = [recOf(elBelowFar), recOf(elAboveNear), recOf(elBand), recOf(elBelowNear)];
  const order = s._scrollCandidateBlocksForPrewarm().map((r) =>
    r.el.getBoundingClientRect().top);
  assert.strictEqual(order[0], 660, 'R05B block intersecting the lower edge zone is prepared first');
  assert.ok(order.indexOf(900) < order.indexOf(1300),
    'R05B next upcoming line below zone is prepared before distant blocks');
  assert.ok(order.indexOf(500) < order.indexOf(1300),
    'R05B block near the opposite zone is also prepared for reverse scroll');
}

// ── FX-02: real opaque scope menu + passive surface-only particles ───────
assert.ok(CONSOLE_SRC.indexOf('function createScopeEffect') >= 0 &&
  CONSOLE_SRC.indexOf('overlay: true') >= 0 &&
  CONSOLE_SRC.indexOf('passive: true') >= 0 &&
  CONSOLE_SRC.indexOf('setFocusRect') >= 0 &&
  CONSOLE_SRC.indexOf('eff.instance.pulse()') >= 0 &&
  CONSOLE_SRC.indexOf('function scopeActiveRow') >= 0 &&
  CONSOLE_SRC.indexOf('function scopeRowFocusRect') >= 0 &&
  CONSOLE_SRC.indexOf('rowsByKey[decKey]') >= 0 &&
  CONSOLE_SRC.indexOf("dec.setAttribute('data-scope-key', row.value)") >= 0,
  'FX-02 decorative scope layer follows active row by stable ID, not index');
assert.ok(CONSOLE_SRC.indexOf("panel.addEventListener('pointermove'") >= 0 &&
  CONSOLE_SRC.indexOf("panel.addEventListener('pointerleave'") >= 0 &&
  CONSOLE_SRC.indexOf("document.addEventListener('scroll', eff.onAnyScroll") >= 0 &&
  CONSOLE_SRC.indexOf('visualViewport.addEventListener') >= 0 &&
  CONSOLE_SRC.indexOf('orientationchange') >= 0 &&
  CONSOLE_SRC.indexOf('eff.instance.relayout()') >= 0 &&
  CONSOLE_SRC.indexOf("panel.addEventListener('keydown', eff.onPanelKeyDown") >= 0 &&
  /removeScopeWatchers[\s\S]{0,1500}onPanelPointerMove/.test(CONSOLE_SRC) &&
  /removeScopeWatchers[\s\S]{0,1700}onPanelKeyDown/.test(CONSOLE_SRC) &&
  /removeScopeWatchers[\s\S]{0,1900}onAnyScroll/.test(CONSOLE_SRC),
  'FX-02 hover/keyboard/scroll/resize/visualViewport continue after 800ms watcher window; cleanup removes all');
assert.ok(APP.indexOf('scopeFocusKey:') >= 0 &&
  APP.indexOf('_normalizeScopeFocus: function (resetToSelected)') >= 0 &&
  APP.indexOf("scopeSearch: function () {") >= 0 &&
  APP.indexOf("scopeOptions: function () {") >= 0 &&
  APP.indexOf("this.scopeFocusKey = opts[idx] ? String(opts[idx].key) : '';") >= 0 &&
  APP.indexOf("this.scopeFocusKey = opts[next] ? String(opts[next].key) : '';") >= 0 &&
  APP.indexOf("if (this.scopeOpen && this.scopeFocusKey) {") >= 0 &&
  /data-scope-focus-key="scopeFocusKey"/.test(INDEX) &&
  /:class="\{ active: isScopeSelected\(o\) \|\| \(scopeFocus === idx && scopeFocusKey === o\.key\) \}"/.test(INDEX) &&
  CONSOLE_SRC.indexOf("var focusKey = panel.getAttribute('data-scope-focus-key');") >= 0 &&
  CONSOLE_SRC.indexOf("eff.root.setAttribute('data-scope-active-key',") >= 0 &&
  CONSOLE_SRC.indexOf("eff.onPanelInput = function () {") >= 0 &&
  CONSOLE_SRC.indexOf("panel.addEventListener('input', eff.onPanelInput") >= 0,
  'FX-02 stable keyed scope focus: selected/visible normalization, single active row, input clears hover');
{
  const normStart = APP.indexOf('      _normalizeScopeFocus: function (resetToSelected) {');
  const normEnd = APP.indexOf('      // ═══ T-1127', normStart);
  const moveStart = APP.indexOf('      scopeMove: function (delta) {');
  const moveEnd = APP.indexOf('      pickScope: function (o) {', moveStart);
  assert.ok(normStart >= 0 && normEnd > normStart && moveStart >= 0 && moveEnd > moveStart,
    'focus normalization and navigation methods are extractable');
  const normSrc = APP.slice(normStart, normEnd).trim().replace(/,$/, '');
  const moveSrc = APP.slice(moveStart, moveEnd).trim().replace(/,$/, '');
  const box = {};
  vm.createContext(box);
  vm.runInContext('this.__m = { ' + normSrc + ', ' + moveSrc + ' };', box);
  const mk = (keys) => keys.map((key) => ({ key }));
  const ctx = {
    scopeOpen: true, scopeOptions: mk(['global', '-1001987654321', '-1001987654410', '-1001987654413']),
    scopeFocus: -1, scopeFocusKey: '', selectedKey: '-1001987654410', picked: [], toggled: false,
    isScopeSelected(o) { return o.key === this.selectedKey; },
    pickScope(o) { this.picked.push(o.key); },
    toggleScope() { this.toggled = true; }
  };
  ctx._normalizeScopeFocus = box.__m._normalizeScopeFocus;
  ctx.scopeMove = box.__m.scopeMove;
  ctx.scopePickFocused = box.__m.scopePickFocused;
  const activeKeys = () => ctx.scopeOptions.filter((o, i) =>
    ctx.isScopeSelected(o) || (ctx.scopeFocus === i && ctx.scopeFocusKey === o.key)).map((o) => o.key);
  ctx._normalizeScopeFocus(true);
  assert.strictEqual(ctx.scopeFocusKey, '-1001987654410', 'open focuses selected stable key');
  assert.deepStrictEqual(activeKeys(), ['-1001987654410'], 'single active selected row');
  // Broad filter keeps selected visible among 25 rows; stale full-list index 11 must not point to chat13.
  ctx.scopeOptions = mk(['global', '-1001987654410', '-1001987654413']);
  ctx._normalizeScopeFocus(true);
  assert.strictEqual(ctx.scopeFocusKey, '-1001987654410', 'broad filter keeps focus on selected stable key');
  assert.deepStrictEqual(activeKeys(), ['-1001987654410'], 'broad filter has one active selected row');
  // Narrow 2-row filter also keeps key valid (previously empty because stale index out of range).
  ctx.scopeOptions = mk(['global', '-1001987654410']);
  ctx._normalizeScopeFocus(true);
  assert.strictEqual(ctx.scopeFocusKey, '-1001987654410', 'narrow filter where selected visible keeps focus key');
  // Filter hides selected: normalize to first visible row, never an unrelated stale index.
  ctx.scopeOptions = mk(['global', '-1001987654413']);
  ctx._normalizeScopeFocus(true);
  assert.strictEqual(ctx.scopeFocusKey, 'global', 'filter hiding selected falls back to first visible row');
  assert.deepStrictEqual(activeKeys(), ['global'], 'only first visible row is active when selected hidden');
  // Expand/clear restores selected key.
  ctx.scopeOptions = mk(['global', '-1001987654321', '-1001987654410', '-1001987654413']);
  ctx._normalizeScopeFocus(true);
  assert.strictEqual(ctx.scopeFocusKey, '-1001987654410', 'clear/expand restores selected focus key');
  // Explicit keyboard navigation updates key and Enter picks that stable key.
  ctx.scopeMove(1);
  assert.strictEqual(ctx.scopeFocusKey, '-1001987654413', 'arrow navigation updates focus by stable key');
  ctx.scopePickFocused();
  assert.deepStrictEqual(ctx.picked, ['-1001987654413'], 'Enter uses focused key');
  ctx.picked = [];
  ctx._normalizeScopeFocus(true);
  ctx.scopePickFocused();
  assert.deepStrictEqual(ctx.picked, ['-1001987654410'], 'Enter uses normalized selected key');
  // Empty list has no focus key.
  ctx.scopeOptions = [];
  ctx._normalizeScopeFocus(true);
  assert.strictEqual(ctx.scopeFocusKey, '', 'empty filter has no focus key');
  assert.strictEqual(ctx.scopeFocus, -1, 'empty filter has no focus index');
}
{
  const arStart = CONSOLE_SRC.indexOf('    function scopeActiveRow(snap, hoverKey) {');
  const arEnd = CONSOLE_SRC.indexOf('    function scopeRowFocusRect(snap, row) {', arStart);
  assert.ok(arStart >= 0 && arEnd > arStart, 'scopeActiveRow is extractable');
  const box = {};
  vm.createContext(box);
  vm.runInContext(CONSOLE_SRC.slice(arStart, arEnd) + '\nthis.__scopeActiveRow = scopeActiveRow;', box);
  const mkRow = (key, selected, active) => ({
    value: key,
    el: {
      getAttribute: (a) => a === 'aria-selected' ? String(!!selected) : null,
      classList: { contains: (c) => c === 'active' && !!active }
    },
    rect: [0, 0, 10, 10]
  });
  const globalRow = mkRow('global', false, true);
  const master = mkRow('-1001987654322', true, true);
  const next = mkRow('-1001987654401', false, true);
  const chat1 = mkRow('-1001987654321', false, false);
  const baseSnap = {
    rows: [globalRow, chat1, master, next],
    activeKey: '-1001987654322', focusKey: '-1001987654322'
  };
  assert.strictEqual(box.__scopeActiveRow(baseSnap, null), master,
    'selected aria-selected stable key beats stale .active non-selected global row');
  assert.strictEqual(box.__scopeActiveRow({ ...baseSnap, focusKey: '-1001987654401' }, null), next,
    'explicit keyboard focus key moves particles while selection stays stored');
  assert.strictEqual(box.__scopeActiveRow(baseSnap, '-1001987654321'), chat1,
    'explicit hover follows the hovered row');
  assert.strictEqual(box.__scopeActiveRow({ ...baseSnap, rows: [master, globalRow, chat1, next], activeKey: '-1001987654322', focusKey: '-1001987654401' }, null), next,
    'filtered/reordered rows resolve by stable key, not array index');
  assert.strictEqual(box.__scopeActiveRow({ ...baseSnap, activeKey: null, focusKey: '' }, null), master,
    'selected row without activeKey still resolves by aria-selected');
  assert.strictEqual(box.__scopeActiveRow({ rows: [], activeKey: null, focusKey: '' }, null), null,
    'empty filtered list has no active row');
}
assert.ok(CONSOLE_SRC.indexOf('copyScopePopupStyle') >= 0 &&
  CONSOLE_SRC.indexOf("pop.style.background = 'transparent'") >= 0 &&
  CONSOLE_SRC.indexOf("eff.styleKey = 'surface-only'") >= 0 &&
  CONSOLE_SRC.indexOf('pop.style.boxShadow = \'none\'') >= 0,
  'FX-02 decorative layer cannot copy a second frame/backdrop');
assert.ok(/openPalette: function \(seed, invoker\) \{[\s\S]{0,260}if \(this\.scopeOpen\) this\.closeScope\(\);/.test(APP) &&
  /openConnectionEditor: function \(conn, ev\) \{[\s\S]{0,260}if \(this\.scopeOpen\) \{[\s\S]{0,160}this\.scopeFocusKey = '';[\s\S]{0,80}\}/.test(APP),
  'FX-02 palette/modal opening closes a scope portal instead of stacking under overlay');
assert.ok(APP.indexOf('_onScopeOutside') >= 0 &&
  APP.indexOf("document.addEventListener('pointerdown', _onScopeOutside, true)") >= 0 &&
  APP.indexOf("document.removeEventListener('pointerdown', _onScopeOutside, true)") >= 0 &&
  APP.indexOf("'.palette-panel, #scope-panel';") < 0 &&
  APP.indexOf("'.palette-panel';") >= 0,
  'FX-02 outside tap closes the real menu and the scope panel is not a Decrypt trigger');
assert.ok(/if \(el\.matches && el\.matches\('#scope-panel, \.scope-panel, \.nc-scope-select-effect'\)\) \{/.test(SCENE) &&
  SCENE.indexOf("target.closest('#scope-panel, .scope-panel, .nc-scope-select-effect')") >= 0,
  'FX-02 Particle Scroll/Decrypt never masks or overlays the scope list');
assert.ok(/#scope-panel \{\s*\n\s*background-color: #101216 !important;/.test(CSS) &&
  /\.nc-scope-select-effect \{\s*\n\s*position: fixed;[\s\S]{0,160}overflow: hidden;/.test(CSS) &&
  /\.nc-scope-select-effect \.cui-ps-popup \{[\s\S]{0,300}background: transparent !important;/.test(CSS) &&
  /\.nc-scope-select-effect \.cui-ps-host \{ opacity: 0 !important; \}/.test(CSS),
  'FX-02 one opaque real panel, clipped passive overlay, transparent hidden decorative frame');
for (const [name, src] of [['source', SELECT_SRC], ['bundle', SELECT_BUNDLE]]) {
  assert.ok(src.indexOf('const surfaceOnly = Boolean(config.overlay && config.passive)') >= 0 &&
    src.indexOf('let native = htmlInCanvasAvailable && !surfaceOnly') >= 0 &&
    src.indexOf('if (surfaceOnly) return null;') >= 0 &&
    src.indexOf('const panelVisible = !surfaceOnly && panelReady') >= 0 &&
    src.indexOf('function focusGridBounds()') >= 0 &&
    src.indexOf('setFocusRect(rect)') >= 0 &&
    src.indexOf('pulse()') >= 0 &&
    src.indexOf('focusMode ? valueRect.x + valueRect.w / 2 : hostX + PAD + pw / 2') >= 0 &&
    src.indexOf('surfaceOnly && focusGridBounds()') >= 0 &&
    /if \(surfaceOnly\) \{\s*\n\s*phase = "closed";/.test(src) &&
    /if \(surfaceOnly\) \{\s*\n\s*output\.style\.display = "none";/.test(src),
    'FX-02 ' + name + ' surface-only ParticleSelect: particles only, no panel pass/text/replica frame, focus row grid, immediate close');
  assert.ok(src.indexOf('config.overlay ? 0 : 1') >= 0 &&
    src.indexOf('function relayout()') >= 0 &&
    src.indexOf('if (!config.passive) {') >= 0 &&
    src.indexOf('function effectsDisabled()') >= 0,
    'FX-02 ' + name + ' preserves native select overlay/relayout/reduced-motion contracts');
}
assert.ok(PROV.indexOf('R05-FX') >= 0 &&
  PROV.indexOf('surface-only') >= 0 &&
  /ParticleSelectVanilla\.ts\.r05\.patch/.test(PROV),
  'FX-02 vendored adapter provenance records R05 surface-only patch and rebuild');

console.log('R05-FX-EFFECTS-OK');
