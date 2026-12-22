'use strict';
/* R05B-SELECT registry/template/adaptation contracts (spec §4.3 P3).
 * Static registry completeness plus runtime assertions are in
 * tests/r05b/select_adapters_test.py. This test fails if a new select/choice
 * control is added without a registry owner or if select-type skips return.
 * Run: node tests/r05b/select_registry_test.js
 * Marker: R05B-SELECT-REGISTRY-OK
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const CONSOLE = read('web/static/neural/neural-console.js');
const INDEX = read('web/index.html');
const SHOP = read('web/shop.html');
const SELECT_SRC = read('web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts');
const BUNDLE = read('web/static/neural/vendor/canvas-ui.js');
const PROV = read('web/static/neural/vendor/canvas-ui/PROVENANCE.md');

// CHIOCES registry is the canonical control selector list.
const choicesBlock = CONSOLE.slice(CONSOLE.indexOf('var CHOICES = ['),
  CONSOLE.indexOf('function choiceCandidates', CONSOLE.indexOf('var CHOICES = [')));
for (const sel of ["'select'", "'[role=\"combobox\"]'", "'[role=\"listbox\"]'",
  "'[aria-haspopup=\"listbox\"]'", "'[role=\"radiogroup\"]'", "'[role=\"tablist\"]'",
  "'.module-filters'", "'.model-tasks__filter'", "'.shop-mode-picker'", "'[data-fx-choice]'"]) {
  assert.ok(choicesBlock.indexOf(sel) >= 0, 'CHOICES missing ' + sel);
}
assert.ok(CONSOLE.indexOf('function choiceCandidates(root)') >= 0 &&
  CONSOLE.indexOf('.nc-scope-select-effect,.nc-native-select-root,.cui-ps,[data-fx-portal]') >= 0,
  'choiceCandidates excludes decorative portals, native replacements and cui-ps');
assert.ok(CONSOLE.indexOf('root.__NeuralConsole = {') >= 0 &&
  /choiceCandidates:\s*choiceCandidates/.test(CONSOLE),
  'choiceCandidates exposed for reviewer/registry verification');

// No unmotivated select-type skips; every native select family is adapted.
const skipped = CONSOLE.slice(CONSOLE.indexOf('function isSkipped(sel)'),
  CONSOLE.indexOf('function isSelectVisible(sel)'));
assert.ok(skipped.indexOf(".closest('.shop-compact')") < 0 &&
  skipped.indexOf('data-neural-select-skip') < 0 &&
  skipped.indexOf('sel.multiple') < 0,
  'isSkipped does not exclude shop-compact, legacy skip marker or multiple');
assert.ok(CONSOLE.indexOf('function attachMulti(sel)') >= 0 &&
  CONSOLE.indexOf("sel.setAttribute('data-neural-select-multi', '1')") >= 0 &&
  CONSOLE.indexOf("sel.classList.add('nc-native-select-multi')") >= 0 &&
  CONSOLE.indexOf('sel.multiple || (sel.size && sel.size > 1)') >= 0 &&
  CONSOLE.indexOf('function initSingleInstance(rec)') >= 0 &&
  CONSOLE.indexOf('if (!isSelectVisible(sel)) return;') >= 0,
  'single/multiple/size>1/native visibility-separated select adapters present');
assert.ok(CONSOLE.indexOf('sel.setAttribute(\'data-neural-select-enhanced\', \'1\')') >= 0 &&
  CONSOLE.indexOf("sel.classList.add('nc-native-select-hidden')") >= 0 &&
  CONSOLE.indexOf('if (!rec.instance) {') >= 0,
  'original select hidden only after successful ParticleSelect init');
assert.ok(CONSOLE.indexOf('onChange: function (v) { pick(rec, v); }') >= 0 &&
  CONSOLE.indexOf('dispatchEvent(new Event(\'change\'') >= 0 &&
  CONSOLE.indexOf('defineSelectorHooks') >= 0 &&
  CONSOLE.indexOf('onDocReset') >= 0,
  'native handlers/v-model/reset/value hooks preserved');

// Template coverage: all <select> tags + every choice group class is matched
// by CHOICES or by a named passive list/static adapter spec.
const allTemplates = [[INDEX, 'web/index.html'], [SHOP, 'web/shop.html']];
const selectTags = (INDEX.match(/<select\b/g) || []).length + (SHOP.match(/<select\b/g) || []).length;
assert.ok(selectTags >= 110, 'template select census unexpectedly shrank: ' + selectTags);
assert.ok(INDEX.indexOf('data-neural-select-skip') < 0, 'legacy skip marker removed from template');
assert.ok(!/<select\b[^>]*\bmultiple\b/.test(INDEX + SHOP) || CONSOLE.indexOf('function attachMulti') >= 0,
  'multiple select template has adapter');
for (const panelSel of ["id: 'oversight'", "id: 'palette'", "id: 'roles'",
  "id: 'memorySearch'", "id: 'memoryResults'"]) {
  assert.ok(CONSOLE.indexOf(panelSel) >= 0, 'list adapter spec missing ' + panelSel);
}
assert.ok(CONSOLE.indexOf('function createListAdapter(panel, spec, trigger)') >= 0 &&
  CONSOLE.indexOf("rowSelector: '.oversight-mobile-option'") >= 0 &&
  CONSOLE.indexOf("rowSelector: '.palette-row'") >= 0 &&
  CONSOLE.indexOf("rowSelector: '.roles-item'") >= 0 &&
  CONSOLE.indexOf("rowSelector: '.cog-omni__row'") >= 0 &&
  CONSOLE.indexOf("rowSelector: '.cog-search-results__item'") >= 0,
  'common list adapter configured for scope/oversight/palette/roles/memory lists');
assert.ok(CONSOLE.indexOf('function createStaticChoice(group)') >= 0 &&
  CONSOLE.indexOf('function staticActiveItem(group)') >= 0 &&
  CONSOLE.indexOf('function pulseStaticChoice(ad, item)') >= 0,
  'static choice group adapter present (tabs/filters/mode pickers)');
assert.ok(INDEX.indexOf(':data-oversight-key="t.id"') >= 0 &&
  INDEX.indexOf('aria-controls="oversight-mobile-panel"') >= 0 &&
  INDEX.indexOf('id="oversight-mobile-panel"') >= 0 &&
  INDEX.indexOf(':data-roles-key="role.role_name"') >= 0 &&
  INDEX.indexOf('data-fx-choice') >= 0,
  'template marks provide stable keys/aria-controls/data-fx-choice');
assert.ok(CONSOLE.indexOf('choiceOwners') >= 0 &&
  CONSOLE.indexOf('listAdapters') >= 0 &&
  CONSOLE.indexOf('staticChoices') >= 0 &&
  CONSOLE.indexOf('function assignListTrigger(ad, trigger)') >= 0 &&
  CONSOLE.indexOf('function cleanupChoiceNodesIn(node)') >= 0 &&
  CONSOLE.indexOf('function destroyAllChoices()') >= 0 &&
  /function processMutations[\s\S]{0,6000}cleanupChoiceNodesIn\(rem\)/.test(CONSOLE) &&
  /function processMutations[\s\S]{0,6000}scheduleScan\(\)/.test(CONSOLE) &&
  /function scan\(\)[\s\S]{0,900}syncChoiceRegistry\(\)/.test(CONSOLE) &&
  /function destroyAll\(\)[\s\S]{0,1400}destroyAllChoices\(\)/.test(CONSOLE),
  'registry scans/mutations/cleanup/destroyAll cover all controls');

// Scope P1: full visible opening area, split phases, no early row focus,
// open-side geometry, real-input focus/pulse only.
assert.ok(CONSOLE.indexOf('function listOpeningRect(snap)') >= 0 &&
  CONSOLE.indexOf('function openingSide(trigger, panel)') >= 0 &&
  CONSOLE.indexOf('function prepareScopePanel(eff, panel)') >= 0 &&
  CONSOLE.indexOf('function openScopePanel(eff, prep)') >= 0 &&
  CONSOLE.indexOf('function syncScopeFocus(eff, prep)') >= 0 &&
  CONSOLE.indexOf('function onScopeOpenComplete(eff, gen)') >= 0,
  'scope panel split into prepare/open/focus/complete hooks');
const openBlock = CONSOLE.slice(CONSOLE.indexOf('function openScopePanel(eff, prep)'),
  CONSOLE.indexOf('function syncScopePanel(eff, panel)'));
assert.ok(openBlock.indexOf('var area = listOpeningRect(prep.snap)') >= 0 &&
  openBlock.indexOf('eff.opening = true') >= 0 &&
  openBlock.indexOf('eff.pendingFocus = null') >= 0 &&
  openBlock.indexOf('openingSide(eff.trig, prep.snap.rect)') >= 0 &&
  openBlock.indexOf('eff.instance.setFocusRect(area)') >= 0 &&
  openBlock.indexOf('eff.instance.open()') >= 0 &&
  openBlock.indexOf('setFocusRect(prep.focusRect)') < 0,
  'scope opens over whole visible list area and configured side');
const prepBlock = CONSOLE.slice(CONSOLE.indexOf('function prepareScopePanel(eff, panel)'),
  CONSOLE.indexOf('function openScopePanel(eff, prep)'));
assert.ok(prepBlock.indexOf('setFocusRect') < 0 && prepBlock.indexOf('.open()') < 0,
  'prepare phase has no early setFocusRect/open');
assert.ok(/function onScopeOpenComplete[\s\S]{0,800}eff\.opening = false/.test(CONSOLE) &&
  /function onScopeOpenComplete[\s\S]{0,500}eff\.panel\.isConnected/.test(CONSOLE) &&
  /function onScopeOpenComplete[\s\S]{0,500}eff\.pendingFocus/.test(CONSOLE) &&
  CONSOLE.indexOf('var area = listOpeningRect(prep.snap)') >= 0,
  'open completion checks generation/panel and preserves last real input');
assert.ok(CONSOLE.indexOf('panel.addEventListener(\'pointerdown\', eff.onPanelPointerDown') >= 0 &&
  CONSOLE.indexOf('function syncScopeFocus(eff, prep)') >= 0 &&
  CONSOLE.indexOf('eff.inputPending = true;') >= 0 &&
  CONSOLE.indexOf('closeScopeEffect(eff, true)') >= 0,
  'real-input focus/pulse gating and zero-result cleanup present');
assert.ok(/query\/filter typing updates rows\/layout keyed/i.test(CONSOLE) &&
  /function createListAdapter[\s\S]{0,5000}var t = ev && ev\.target;/.test(CONSOLE) &&
  CONSOLE.indexOf('ev.target.value') < 0,
  'typed keys/query text are never read or copied into the effect');

// Vendor P2: all three localized fixes + completion callback + immediate close.
for (const [name, src] of [['source', SELECT_SRC], ['bundle', BUNDLE]]) {
  assert.ok(src.indexOf('side = config.side === "top" ? -1 : 1;') >= 0,
    name + ': overlay measure side honors config.side');
  assert.ok(src.indexOf('if (surfaceOnly && focusRect) {') >= 0 &&
    src.indexOf('const edge = side > 0 ? valueRect.y : valueRect.y + valueRect.h;') >= 0 &&
    src.indexOf('const depth = Math.min(42, valueRect.h * 0.32);') >= 0,
    name + ': surfaceOnly origin geometry present');
  assert.ok(src.indexOf('if (wasHome[i] && !surfaceOnly) {') >= 0,
    name + ': MODE_IN clamp disabled for surfaceOnly');
  assert.ok(src.indexOf('onOpenComplete?: (() => void) | null;') >= 0 ||
    src.indexOf('onOpenComplete') >= 0,
    name + ': technical open completion callback');
  assert.ok(src.indexOf('openCompletePending') >= 0 &&
    src.indexOf('function notifyOpenComplete()') >= 0 &&
    src.indexOf('notifyOpenComplete();') >= 0 &&
    src.indexOf('openCompletePending = false;') >= 0,
    name + ': callback fired once on opening->open/no-motion and suppressed for pulse');
  assert.ok(src.indexOf('if (surfaceOnly) {') >= 0 &&
    /function closeMenu\([^)]*\)[\s\S]{0,2600}if \(raf\) \{[\s\S]{0,160}cancelAnimationFrame\(raf\)/.test(src),
    name + ': surfaceOnly close cleanup cancels animation/output tail');
  assert.ok(src.indexOf('openStartT') >= 0 &&
    /function relayout\(\)[\s\S]{0,900}preserve|function relayout\(\)[\s\S]{0,1200}elapsed/.test(src),
    name + ': relayout preserves opening phase without restart');
  assert.ok(src.indexOf('const passiveFactor') >= 0 || src.indexOf('surfaceOnly ? 0.62 : 1') >= 0,
    name + ': passive particle intensity tuned');
  assert.ok(src.indexOf('0.015 + 0.15 * dist') >= 0,
    name + ': passive opening delays distributed by distance');
}
assert.ok(PROV.indexOf('R05B') >= 0 && PROV.indexOf('surfaceOnly') >= 0,
  'PROVENANCE records R05B ParticleSelect changes');

console.log('R05B-SELECT-REGISTRY-OK');
