'use strict';
/* SHOP-CHECKOUT-UX-LIFECYCLE-01 — UX copy and active-services JS contract.
 *
 * Exercises the real web/app.js view-model methods:
 *   * one product metadata source (explainer/how_to/examples);
 *   * server-canonical active state and one canonical deadline/countdown;
 *   * distinct human identity/detail on active obligations and global scope;
 *   * clear "what happens on next click" checkout note.
 *
 * Run: node tests/js/shop_checkout_lifecycle_ux_test.js
 */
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
global.window = {
  location: { hash: '' }, addEventListener() {}, Telegram: null,
  confirm: function () { return true; },
};
global.window.CogVisual = require(path.join(ROOT, 'web', 'static',
  'cog-visual.js'));
global.document = {
  addEventListener() {},
  getElementById() { return null; },
  createElement(tag) {
    return { tagName: tag, className: '', value: '', style: {},
      setAttribute() {}, focus() {}, select() {}, remove() {} };
  },
  body: { appendChild(el) { return el; }, removeChild(el) { return el; } },
  execCommand() { return true; },
};
Object.defineProperty(global, 'navigator', {
  configurable: true,
  value: { clipboard: { writeText: async function () { throw new Error('no'); } } },
});
global.sessionStorage = { _s: {}, getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); }, removeItem(k) { delete this._s[k]; } };
global.localStorage = { _s: {}, getItem(k) { return this._s[k] == null ? null : this._s[k]; },
  setItem(k, v) { this._s[k] = String(v); }, removeItem(k) { delete this._s[k]; } };
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(ROOT, 'web', 'app.js'));
assert(captured, 'Vue.createApp was not called');
const methods = captured.methods;

function ctx(over) {
  return Object.assign({
    shopOrderIsActive: methods.shopOrderIsActive,
    shopOrderEndMs: methods.shopOrderEndMs,
    shopOrderStatusLabel: methods.shopOrderStatusLabel,
  }, over || {});
}

// ── product metadata / storefront intro ─────────────────────────────────
assert.strictEqual(methods.shopProductDescription.call({}, {
  key: 'personality', summary: 'old', explainer: 'Новое объяснение личности',
}), 'Новое объяснение личности', 'explainer из серверных метаданных имеет приоритет');
assert.strictEqual(methods.shopProductDescription.call({}, {
  key: 'task', summary: 'Кратко о поручении',
}), 'Кратко о поручении', 'without explainer uses server summary');
assert.ok(methods.shopProductDescription.call({}, { key: 'moderation' }).includes('голос'));
assert.strictEqual(methods.shopProductHowTo.call({}, { how_to: 'Опиши задачу' }),
  'Опиши задачу');
assert.deepStrictEqual(methods.shopProductExamples.call({}, {
  examples: ['раз', '  ', 3, 'два'],
}), ['раз', 'два']);
const intro = methods.shopStorefrontIntro.call({});
assert.ok(intro.includes('Выбери услугу'));
assert.ok(intro.includes('стоимость'));

// ── server-canonical active state ───────────────────────────────────────
const activeOrder = {
  active: true, active_state: 'active', display_status: 'delivered',
  product_title: 'Личность', detail: 'Пират',
  active_until: '2026-12-22T05:39:00+00:00', created_at: '2026-12-15T05:39:00+00:00',
  duration_seconds: 7 * 86400,
};
const stoppedOrder = Object.assign({}, activeOrder, { active: false, active_state: 'inactive' });
assert.strictEqual(methods.shopOrderIsActive.call(ctx(), activeOrder, Date.parse('2026-12-16T00:00:00Z')), true);
assert.strictEqual(methods.shopOrderIsActive.call(ctx(), stoppedOrder, Date.parse('2026-12-16T00:00:00Z')), false,
  'серверный inactive не становится активным по локальному сроку');
const legacyOrder = { display_status: 'paid', created_at: '2026-12-15T00:00:00Z', duration_seconds: 3600 };
assert.strictEqual(methods.shopOrderIsActive.call(ctx(), legacyOrder, Date.parse('2026-12-15T00:30:00Z')), true);
assert.strictEqual(methods.shopOrderIsActive.call(ctx(), legacyOrder, Date.parse('2026-12-15T02:00:00Z')), false);

const endMs = methods.shopOrderEndMs.call(ctx(), activeOrder);
assert.strictEqual(endMs, Date.parse(activeOrder.active_until),
  'единый канонический срок берётся из active_until');
const remaining = methods.shopOrderRemainingLabel.call(ctx(), activeOrder,
  Date.parse('2026-12-21T05:39:00Z'));
assert.ok(remaining.includes('1 дн') && remaining.includes('24 ч') || remaining.includes('1 дн'),
  'остаток считается от того же canonical end: ' + remaining);
assert.strictEqual(methods.shopOrderRemainingLabel.call(ctx(), stoppedOrder,
  Date.parse('2026-12-16T00:00:00Z')), '');
assert.strictEqual(methods.shopOrderEndLabel.call(ctx(), activeOrder,
  Date.parse('2026-12-16T00:00:00Z')).length > 0, true);
assert.strictEqual(methods.shopOrderEndLabel.call(ctx(), stoppedOrder,
  Date.parse('2026-12-16T00:00:00Z')), '', 'истёкшее/остановленное не показывает срок');

assert.strictEqual(methods.shopOrderActiveStatusLabel.call(ctx(), activeOrder), 'Действует');
assert.strictEqual(methods.shopOrderActiveStatusLabel.call(ctx(),
  Object.assign({}, activeOrder, { indefinite: true })), 'Действует бессрочно');
assert.strictEqual(methods.shopOrderActiveStatusLabel.call(ctx(), {
  active_state: 'pending', display_status: 'paid', status_label: 'Оплачено',
}), 'Оплачено');
assert.strictEqual(methods.shopOrderDetail.call({}, activeOrder), 'Пират');
assert.strictEqual(methods.shopOrderDetail.call({}, { detail: '' }), '');
const scopeCtx = { activeChatId: -100, chatTitleFor: function () { return 'Тестовая'; } };
assert.strictEqual(methods.shopOrderScopeLabel.call(scopeCtx, { scope: 'global' }),
  'Во всех чатах');

// ── checkout next-step note (static and intake) ─────────────────────────
const intakeCtx = {
  shopCheckoutProduct: { key: 'moderation', title: 'Модерация' },
  shopCheckoutBlockedReason: function () { return ''; },
  shopUsesIntake: function () { return true; },
  shopIntakeCanConfirm: function () { return true; },
  shopIntakeIsFree: function () { return false; },
};
let note = methods.shopCheckoutNextStepNote.call(intakeCtx);
assert.ok(note.includes('создаст заказ') && note.includes('Счёт придёт'));
intakeCtx.shopIntakeCanConfirm = function () { return false; };
note = methods.shopCheckoutNextStepNote.call(intakeCtx);
assert.ok(note.includes('проверит описание') && note.includes('заказ ещё не создаётся'));
const directCtx = {
  shopCheckoutProduct: { key: 'personality', title: 'Личность' },
  shopCheckoutBlockedReason: function () { return ''; },
  shopUsesIntake: function () { return false; },
  shopCheckoutKind: 'user',
  shopOwnerFreeApplies: function () { return false; },
  shopIsFree: function () { return false; },
  shopCheckoutPriceLabel: function () { return '10 ★'; },
};
note = methods.shopCheckoutNextStepNote.call(directCtx);
assert.ok(note.includes('создаст счёт') && note.includes('10 ★'));
directCtx.shopIsFree = function () { return true; };
note = methods.shopCheckoutNextStepNote.call(directCtx);
assert.ok(note.includes('запустит услугу') && note.includes('10 ★'));

// ── shared templates carry the same UX on full and compact pages ────────
const index = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const shop = fs.readFileSync(path.join(ROOT, 'web', 'shop.html'), 'utf8');
for (const marker of ['data-shop-intro', 'data-shop-next-step',
  'data-shop-howto', 'data-shop-examples', 'shopStorefrontIntro()',
  'shopOrderRemainingLabel(o)', 'shopOrderActiveStatusLabel(o)',
  'shopOrderDetail(o)']) {
  assert.ok(index.includes(marker), 'index.html missing ' + marker);
}
assert.ok(shop.includes('<!-- shop:store -->') && shop.includes('<!-- shop:checkout -->'),
  'compact shop page uses the shared store/checkout templates');

console.log('SHOP-CHECKOUT-LIFECYCLE-UX-OK');
