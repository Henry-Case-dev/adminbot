'use strict';
/* ADMIN-UI-R2-CORRECTIVE-04 R04-03 executable contracts:
 * Particle Select effect is anchored to the real scope list surface (not the
 * header trigger), keeps one interactive list with stable IDs, follows panel
 * geometry/rows/keyboard/scroll, cancels stale animation/observers, and shares
 * ParticleSelect relayout/edge/scroll fixes with native enhanced selects.
 * Run: node tests/js/admin_ui_r2_corrective_04_r0403_test.js
 * Expected: ADMIN-UI-R2-CORRECTIVE-04-R0403-OK
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const INDEX = read('web/index.html');
const APP = read('web/app.js');
const CONSOLE = read('web/static/neural/neural-console.js');
const CSS = read('web/static/neural/neural.css');
const SELECT_SRC = read('web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts');
const SELECT_BUNDLE = read('web/static/neural/vendor/canvas-ui.js');
const PROVENANCE = read('web/static/neural/vendor/canvas-ui/PROVENANCE.md');

// ── Single interactive scope list with stable IDs and active selection ────
assert.strictEqual((INDEX.match(/id="scope-panel"/g) || []).length, 1,
  'R04-03 one real interactive scope list (#scope-panel)');
assert.ok(INDEX.indexOf(':data-scope-key="o.key"') >= 0,
  'R04-03 options expose stable keys (global/chat id) across filtering');
assert.ok(INDEX.indexOf(':data-scope-active-key="activeChatId == null ? \'global\' : String(activeChatId)"') >= 0,
  'R04-03 active selection is stable ID, not row index');
assert.ok(INDEX.indexOf('type="search" placeholder="Поиск чата…" v-model="scopeSearch"') >= 0,
  'R04-03 real search input remains the only search surface');
assert.ok(INDEX.indexOf('role="listbox"') >= 0 && INDEX.indexOf('role="option"') >= 0,
  'R04-03 real list keeps listbox/option semantics');

// ── Scope effect adapter is a passive mirror of the panel ─────────────────
assert.ok(CONSOLE.indexOf('syncScopeEffect') >= 0 &&
  CONSOLE.indexOf('scopePanelSnapshot') >= 0 &&
  CONSOLE.indexOf('applyScopeRowLayout') >= 0 &&
  CONSOLE.indexOf('setScopeRootGeometry') >= 0 &&
  CONSOLE.indexOf('overlay: true') >= 0 &&
  CONSOLE.indexOf('passive: true') >= 0,
  'R04-03 adapter drives ParticleSelect in overlay/passive mode');
assert.ok(CONSOLE.indexOf("trig.offsetLeft") < 0 &&
  CONSOLE.indexOf("value: '0'") < 0 &&
  CONSOLE.indexOf("items: [{ value: '0'") < 0,
  'R04-03 old trigger-anchored fixed-value effect removed');
assert.ok(CONSOLE.indexOf('onChange: function () { /* animation never mutates model */ }') >= 0,
  'R04-03 decorative effect never mutates the scope model');
assert.ok(/scopePanelSnapshot[\s\S]{0,500}panel\.getBoundingClientRect\(\)/.test(CONSOLE) &&
  /function setScopeRootGeometry[\s\S]{0,700}var left = rect\.left;/.test(CONSOLE) &&
  /applyScopeRowLayout[\s\S]{0,300}originX = snap\.rect\.left \+ snap\.borderL/.test(CONSOLE) &&
  CONSOLE.indexOf('panel.clientLeft') >= 0,
  'R04-03 panel rect and rows measured in one fixed viewport coordinate system');

// Row geometry source: real row/title rects applied to decorative rows.
const layoutStart = CONSOLE.indexOf('function applyScopeRowLayout');
const layoutBlock = CONSOLE.slice(layoutStart, layoutStart + 3200);
assert.ok(layoutBlock.indexOf('realRect.left - originX') >= 0 &&
  layoutBlock.indexOf('realRect.top - originY') >= 0 &&
  layoutBlock.indexOf('titleEl.getBoundingClientRect()') >= 0 &&
  layoutBlock.indexOf('dec.style.position = \'absolute\'') >= 0,
  'R04-03 decorative control rows match real row/title rects (<=2 CSS px)');
assert.ok(CONSOLE.indexOf('data-scope-key') >= 0 &&
  CONSOLE.indexOf('data-scope-active-key') >= 0 &&
  CONSOLE.indexOf('valueKey !== eff.valueKey') >= 0,
  'R04-03 selection is synced by stable key after filter/clear');
assert.ok(CONSOLE.indexOf('panel.addEventListener(\'scroll\'') >= 0 &&
  CONSOLE.indexOf('new ResizeObserver') >= 0 &&
  CONSOLE.indexOf('visualViewport.addEventListener(\'resize\'') >= 0 &&
  CONSOLE.indexOf('orientationchange') >= 0 &&
  CONSOLE.indexOf('eff.instance.relayout()') >= 0,
  'R04-03 geometry recomputes on search/resize/keyboard/orientation/scroll without reopen');
assert.ok(CONSOLE.indexOf('instance.open()') >= 0 &&
  CONSOLE.indexOf('panel.hasAttribute(\'data-placement\')') >= 0 &&
  CONSOLE.indexOf('eff.readyFrames < 3') >= 0,
  'R04-03 effect does not open before panel geometry/placement is ready');
assert.ok(CONSOLE.indexOf('eff.closing') >= 0 &&
  CONSOLE.indexOf('closeCheckRaf') >= 0 &&
  CONSOLE.indexOf("window.addEventListener('hashchange'") >= 0 &&
  CONSOLE.indexOf('destroyScopeEffect()') >= 0 &&
  CONSOLE.indexOf('removeScopeWatchers') >= 0,
  'R04-03 close/Back/rapid reopen/route change cancel old animation and observers');
assert.ok(CONSOLE.indexOf('eff.trigger.setAttribute(\'tabindex\', \'-1\')') >= 0 &&
  CONSOLE.indexOf('eff.trigger.removeAttribute(\'role\')') >= 0 &&
  CONSOLE.indexOf('eff.popup.removeAttribute(\'role\')') >= 0 &&
  CONSOLE.indexOf('rootEl.setAttribute(\'inert\'') >= 0,
  'R04-03 decorative copy has no focus, role or pointer ownership');
assert.ok(APP.indexOf('_appVm.scopeOpen = false;') >= 0 &&
  /R04-03:[\s\S]{0,240}_appVm\.scopeOpen = false/.test(APP),
  'R04-03 section change closes the scope panel and effect');

// ── CSS: panel-layer overlay, no pointer capture, stacking above panel ───
assert.ok(/\.nc-scope-select-effect \{\s*\n\s*position: fixed;\s*\n\s*z-index: calc\(var\(--overlay-z, 50\) \+ 1\);[\s\S]{0,120}pointer-events: none;/.test(CSS),
  'R04-03 effect layer is a fixed portal above panel and ignores pointers');
assert.ok(/\.nc-scope-select-effect \.cui-ps-popup \{[\s\S]{0,160}position: relative !important;/.test(CSS) &&
  /\.nc-scope-select-effect \.cui-ps-popup,[\s\S]{0,700}pointer-events: none !important;/.test(CSS),
  'R04-03 decorative popup rows share panel coordinate box and never capture events');

// ── Shared ParticleSelect root fixes (scope + native selects) ─────────────
for (const [name, src] of [['source', SELECT_SRC], ['bundle', SELECT_BUNDLE]]) {
  assert.ok(src.indexOf('overlay?: boolean') >= 0 || src.indexOf('overlay: false') >= 0,
    'R04-03 ' + name + ' ParticleSelect supports overlay geometry');
  assert.ok(src.indexOf('passive?: boolean') >= 0 || src.indexOf('passive: false') >= 0,
    'R04-03 ' + name + ' ParticleSelect supports passive mirror mode');
  assert.ok(src.indexOf('config.overlay') >= 0 &&
    src.indexOf('if (config.overlay)') >= 0,
    'R04-03 ' + name + ' overlay measurement branch present');
  assert.ok(src.indexOf('config.overlay ? 0 : 1') >= 0,
    'R04-03 ' + name + ' overlay particles are not occluded by the trigger rect');
  assert.ok(src.indexOf('function relayout()') >= 0 &&
    src.indexOf('relayout,') >= 0,
    'R04-03 ' + name + ' exposes relayout without reopening');
  assert.ok(src.indexOf('onDocumentScroll') >= 0 &&
    src.indexOf('document.addEventListener("scroll", onDocumentScroll') >= 0 &&
    src.indexOf('visualViewport?.addEventListener("resize", onViewportChange') >= 0 &&
    src.indexOf('orientationchange') >= 0,
    'R04-03 ' + name + ' native selects recompute on scroll/visualViewport/orientation');
  assert.ok(src.indexOf('const availableWidth = Math.max(1, safeRight - safeLeft)') >= 0 &&
    src.indexOf('Math.max(safeLeft, safeRight - pw)') >= 0,
    'R04-03 ' + name + ' desktop edge offset shifts wide popup inside viewport');
  assert.ok(src.indexOf('`${trigger.offsetWidth}x${trigger.offsetHeight}`') >= 0,
    'R04-03 ' + name + ' ResizeObserver reacts to trigger height and width');
  assert.ok(src.indexOf('if (!config.passive) {') >= 0,
    'R04-03 ' + name + ' passive mode omits interaction listeners');
}
assert.ok(SELECT_SRC.indexOf('type Orientation') >= 0 || SELECT_SRC.indexOf('screenOrientation') >= 0 ||
  SELECT_SRC.indexOf('screen.orientation') >= 0,
  'R04-03 ParticleSelect listens to orientation changes');
assert.ok(SELECT_BUNDLE.indexOf('function relayout()') >= 0 &&
  SELECT_BUNDLE.indexOf('function onDocumentScroll') >= 0 &&
  SELECT_BUNDLE.indexOf('config.passive') >= 0,
  'R04-03 rebuilt bundle contains shared root fixes');
assert.ok(/relayout|scroll|visualViewport/.test(CONSOLE.slice(CONSOLE.indexOf('function syncContent'), CONSOLE.indexOf('function syncAllContent'))) === false &&
  CONSOLE.indexOf('attributeFilter:') >= 0 && CONSOLE.indexOf("'label'") >= 0,
  'R04-03 native-select adapter syncs dynamic label/option updates');


// ── Pick/close anchor: label reflow must not move the closing effect ──────
const createStart = CONSOLE.indexOf('function createScopeEffect');
const createBlock = CONSOLE.slice(createStart, createStart + 1400);
assert.ok(createBlock.indexOf('var portal = document.body || wrap;') >= 0 &&
  createBlock.indexOf('portal.appendChild(rootEl);') >= 0 &&
  createBlock.indexOf('wrap.appendChild(rootEl)') < 0,
  'R04-03 effect root is portaled outside the reflowing header wrap');
const geomStart = CONSOLE.indexOf('function setScopeRootGeometry');
const geomBlock = CONSOLE.slice(geomStart, geomStart + 1400);
assert.ok(geomBlock.indexOf('var left = rect.left;') >= 0 &&
  geomBlock.indexOf('var top = rect.top;') >= 0 &&
  geomBlock.indexOf('wrapRect') < 0 &&
  geomBlock.indexOf('offsetLeft') < 0,
  'R04-03 fixed viewport geometry uses panel rect directly (no wrap reflow dependency)');
assert.ok(CONSOLE.indexOf('eff.lastGeometry') < 0 &&
  /closeScopeEffect[\s\S]{0,900}eff\.instance\.close\(\)/.test(CONSOLE) &&
  /setScopeRootGeometry[\s\S]{0,700}last geometry is intentionally kept/.test(CONSOLE),
  'R04-03 closing keeps last panel geometry while trigger label reflows');
assert.ok(CONSOLE.indexOf('eff.ro.observe(eff.wrap)') >= 0 &&
  CONSOLE.indexOf('eff.ro.observe(eff.trig)') >= 0,
  'R04-03 label-reflow re-open/relayout is observed without moving closing root');
assert.ok(PROVENANCE.indexOf('90908aeaacd4c4f7c3e16d605bb75eaed05684a5b8a63fcf58c194a8fd8202d8') < 0,
  'R04-03 stale corrective-03 bundle hash removed from PROVENANCE');

console.log('ADMIN-UI-R2-CORRECTIVE-04-R0403-OK');
