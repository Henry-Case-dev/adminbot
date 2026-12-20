'use strict';
/* R05-ROUTE: status model rows show role/provider/model/result/time,
 * technical reason is click/keyboard expandable (phone included), local
 * conflict vs provider failure classes are distinguished, and the effective
 * slots snapshot is reachable in Models. Run: node tests/js/r05_route_ui_test.js */
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
global.window = { location: { hash: '' }, addEventListener() {},
  innerWidth: 390, Telegram: null, confirm: function () { return true; } };
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement() { return { style: {}, setAttribute() {}, remove() {} }; },
  body: { appendChild() {}, removeChild() {} },
  querySelector() { return null; },
};
Object.defineProperty(global, 'navigator', {
  configurable: true, value: { clipboard: { writeText: async function () {} } } });
global.sessionStorage = { getItem() { return null; }, setItem() {},
  removeItem() {} };
global.localStorage = { getItem() { return null; }, setItem() {},
  removeItem() {} };
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch'); };
require(path.join(ROOT, 'web', 'app.js'));
const methods = captured.methods || {};
const INDEX = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const CSS = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'neural.css'), 'utf8');

// Template / responsive markup contract.
assert.ok(INDEX.indexOf('data-label="Роль"') >= 0 &&
  INDEX.indexOf('data-label="Провайдер"') >= 0 &&
  INDEX.indexOf('data-label="Модель"') >= 0 &&
  INDEX.indexOf('data-label="Результат"') >= 0 &&
  INDEX.indexOf('data-label="Проверено"') >= 0,
  'status model rows label role/provider/model/result/time');
assert.ok(INDEX.indexOf(':aria-expanded="m.expanded') >= 0 &&
  INDEX.indexOf(':aria-controls="m.detailId"') >= 0 &&
  INDEX.indexOf('@click="toggleNeuralLlmRow(m.key)"') >= 0,
  'technical reason button is keyboard/click accessible');
assert.ok(INDEX.indexOf('class="nc-llm-row__detail"') >= 0 &&
  INDEX.indexOf('Проверить назначение подключения') >= 0,
  'detail panel and assignment link exist');
assert.ok(INDEX.indexOf('data-model-effective-slots') >= 0 &&
  INDEX.indexOf('effectiveSlots.revision') >= 0 &&
  INDEX.indexOf('effectiveSlotSourceLabel(s.source)') >= 0,
  'effective slots snapshot is rendered after save/reopen');
assert.ok(/@media \(max-width: 640px\)[\s\S]*\.nc-llm-row__field::before/.test(CSS),
  'phone layout uses stacked labelled rows');
assert.ok(CSS.indexOf('min-height: 44px') >= 0,
  'touch target min height present');
assert.ok(/\.nc-llm-row__state\s*\{[^}]*min-height:\s*44px/.test(CSS),
  'status result button is a 44px touch target at every width');
assert.ok(/\.model-effective-slots summary\s*\{[^}]*min-height:\s*44px/.test(CSS),
  'effective-slots summary is a 44px touch target at every width');

// Business logic via real methods.
const healthLabel = methods.healthLabel;
assert.strictEqual(healthLabel({ status: 'pending', ok: null }), 'Не проверено');
assert.strictEqual(healthLabel({
  status: 'unsupported_capability', ok: false, synthetic: true,
  capability_denied: true, error_code: 'embedding_only_endpoint' }),
  'Проверьте назначение подключения');
assert.strictEqual(healthLabel({ status: 'error', ok: false,
  error_category: 'auth' }), 'Нет доступа');
assert.strictEqual(healthLabel({ status: 'error', ok: false,
  error_category: 'insufficient_user_quota' }), 'Лимит');
assert.strictEqual(healthLabel({ status: 'error', ok: false,
  error_category: 'server_error' }), 'Сервис недоступен');
assert.strictEqual(healthLabel({ status: 'error', ok: false,
  error_category: 'unsupported_capability' }), 'Несовместимость API');
assert.notStrictEqual(methods.healthBadge({
  ok: true, status: 'ok', synthetic: true }), 'badge-ok');
assert.strictEqual(methods.healthBadge({
  ok: false, status: 'unsupported_capability', synthetic: true,
  capability_denied: true }), 'badge-warn');

const vm = Object.create(methods);
vm.statusData = { llm: [
  { module_id: 'llm_main', module_title: 'Основная', provider: 'nano-gpt.com',
    model: 'deepseek', purpose: 'chat',
    health: { ok: true, status: 'ok', checked_at: '2026-12-20T10:00:00Z',
      result_source: 'provider' } },
  { module_id: 'llm_fallback', module_title: 'Резерв ответов',
    provider: 'apinet.cloud', model: 'deepseek-v4.1-flash', purpose: 'chat',
    capability_denied: true,
    health: { ok: false, status: 'unsupported_capability',
      capability_denied: true, synthetic: true, checked_at: null,
      error_code: 'embedding_only_endpoint', result_source: 'config_denial' } },
] };
vm.neuralLlmExpanded = {};
vm.fmtTs = function (v) { return '20.12.2026, ' + v; };
const rows = captured.computed.neuralLlmRows.call(vm);
assert.strictEqual(rows.length, 2);
assert.strictEqual(rows[0].role, 'Основная');
assert.strictEqual(rows[0].provider, 'nano-gpt.com');
assert.strictEqual(rows[0].model, 'deepseek');
assert.strictEqual(rows[0].result, 'OK');
assert.ok(rows[0].checkedAt.indexOf('20.12.2026') >= 0);
assert.ok(rows[0].detailId.indexOf('nc-llm-detail-') === 0);
assert.strictEqual(rows[1].result, 'Проверьте назначение подключения');
assert.strictEqual(rows[1].needsAssignmentCheck, true);
assert.ok(rows[1].reasonText.indexOf('эмбеддингов') >= 0);
assert.strictEqual(rows[1].checkedAtRaw, '');
methods.toggleNeuralLlmRow.call(vm, rows[1].key);
assert.strictEqual(vm.neuralLlmExpanded[rows[1].key], true,
  'click/keyboard toggle expands technical reason');
vm.navigateTo = function (route) { vm._route = route; };
vm.selectModelSection = function (s) { vm._section = s; };
vm.$nextTick = function (fn) { fn(); };
vm.connectionSettingsOpen = {};
methods.goToModelAssignment.call(vm, rows[1]);
assert.strictEqual(vm._route, '#/ai/llm');
assert.strictEqual(vm._section, 'text');
assert.strictEqual(vm.connectionSettingsOpen.direct, true,
  'assignment link opens the answers/direct reserve editor');
methods.goToModelAssignment.call(vm, { purpose: 'embeddings', slot: 'embeddings.primary' });
assert.strictEqual(vm._section, 'embed');
assert.strictEqual(vm.connectionSettingsOpen.embeddings, true,
  'embedding conflict link opens the embeddings settings');
assert.strictEqual(methods.effectiveSlotPurposeLabel('embeddings'), 'Память');
assert.strictEqual(methods.effectiveSlotPurposeLabel('chat'), 'Ответы');
assert.strictEqual(methods.effectiveSlotSourceLabel('config'), 'настройки');
assert.strictEqual(methods.probeFailureLabel({ ok: false,
  error_code: 'embedding_only_endpoint' }), 'Проверьте назначение подключения');
assert.strictEqual(methods.probeFailureLabel({ ok: false,
  error_category: 'auth' }), 'Нет доступа');
assert.strictEqual(methods.effectiveSlotInactiveReasonLabel('overridden_by_config'),
  'заменено настройкой');
assert.strictEqual(methods.effectiveSlotInactiveReasonLabel('disabled_by_config'),
  'отключено в настройках');
assert.strictEqual(methods.connectionPurposeLabel('chat'), 'Ответы в чате');
assert.strictEqual(methods.connectionPurposeLabel('embeddings'),
  'Память (эмбеддинги)');
assert.ok(methods.healthReasonText({
  capability_denied: false,
  health: { status: 'not_configured', synthetic: true,
    result_source: 'config' },
}).indexOf('Подключение не настроено') >= 0,
  'synthetic not_configured is not reported as an embedding-only conflict');
assert.ok(methods.healthReasonText({
  capability_denied: true,
  health: { status: 'unsupported_capability', synthetic: true,
    capability_denied: true, error_code: 'embedding_only_endpoint' },
}).indexOf('эмбеддингов') >= 0,
  'local assignment conflict explains the embedding-only cause');
console.log('R05-ROUTE-UI-OK');
