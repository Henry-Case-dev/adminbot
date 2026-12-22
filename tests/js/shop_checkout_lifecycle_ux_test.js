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
assert.ok(note.includes('создаст заказ') && note.includes('Откроется счёт Telegram Stars'));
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

// ── image package needs no prompt; explicit metadata drives prompt input ──
const packageProduct = {
  key: 'image_generation', requires_target: false, requires_prompt: false,
};
assert.strictEqual(methods.shopRequiresPrompt.call({}, packageProduct),
  false, 'пакет генераций не требует prompt');
const packageCtx = {
  shopCheckoutProduct: packageProduct,
  shopCheckoutBlockedReason: function () { return ''; },
  shopUsesIntake: function () { return false; },
  shopCheckoutKind: 'user',
  shopNeedsUserInput: methods.shopNeedsUserInput,
  shopRequiresPrompt: methods.shopRequiresPrompt,
  shopImagePromptError: methods.shopImagePromptError,
  shopTargetPayload: methods.shopTargetPayload,
  shopTargetDraft: methods.shopTargetDraft,
  shopTargets: { image_generation: { prompt: '' } },
};
assert.strictEqual(methods.shopNeedsUserInput.call(packageCtx, packageProduct),
  false, 'пакет не ждёт пользовательского ввода');
assert.strictEqual(methods.shopTargetPayload.call(packageCtx, packageProduct),
  null, 'пакет уходит без prompt');
assert.strictEqual(methods.shopCheckoutDisabled.call(packageCtx), false,
  'пакет можно купить без prompt');
assert.strictEqual(methods.shopImagePromptError.call(packageCtx, packageProduct),
  '', 'пакет не показывает ошибку prompt');
const promptProduct = {
  key: 'image_generation', requires_target: false, requires_prompt: true,
};
assert.strictEqual(methods.shopRequiresPrompt.call({}, promptProduct), true);
assert.strictEqual(methods.shopNeedsUserInput.call(packageCtx, promptProduct),
  true, 'позиция с requires_prompt ждёт prompt');
assert.ok(/Опишите/.test(methods.shopImagePromptError.call(
  packageCtx, promptProduct)), 'позиция с requires_prompt валидирует prompt');
const markerIndex = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
assert.ok(markerIndex.includes('shopRequiresPrompt(shopCheckoutProduct)'),
  'prompt-поле управляется server metadata');
assert.ok(markerIndex.includes('shopOrderCanCancel(o)')
  && markerIndex.includes('data-shop-order-cancel'),
  'кнопка отмены привязана к обязательству');

// ── per-order cancel/stop: confirm, loading, errors and hidden state ─────
(async function () {
  assert.strictEqual(methods.shopOrderCanCancel.call({}, { order_id: 'x' }),
    false, 'заказ без can_cancel не показывает кнопку');
  assert.strictEqual(methods.shopOrderCanCancel.call({}, {
    order_id: 'x', can_cancel: true }), true);
  const order = {
    order_id: 'ord-1', product_title: 'Личность', detail: 'Пират',
    can_cancel: true, cancel_kind: 'stop', cancel_label: 'Остановить',
  };
  assert.strictEqual(methods.shopOrderCancelLabel.call({}, order),
    'Остановить');
  const calls = [];
  let loads = 0;
  let notice = null;
  const ctx = {
    shopCancelBusy: '',
    shopOrderDetail: methods.shopOrderDetail,
    shopOrderCanCancel: methods.shopOrderCanCancel,
    shopOrderCancelLabel: methods.shopOrderCancelLabel,
    shopOrderCancelPendingLabel: methods.shopOrderCancelPendingLabel,
    shopSetNotice: function (text, kind) { notice = { text: text, kind: kind }; },
    loadShopOrders: async function () { loads += 1; },
    api: async function (url, opts) {
      calls.push({ url: url, opts: opts, busy: ctx.shopCancelBusy });
      return { ok: true, message: 'Действие остановлено.' };
    },
  };
  window.confirm = function () { return false; };
  await methods.shopCancelOrder.call(ctx, order);
  assert.strictEqual(calls.length, 0, 'отказ в confirm не отправляет запрос');
  window.confirm = function () { return true; };
  await methods.shopCancelOrder.call(ctx, order);
  assert.strictEqual(calls.length, 1);
  assert.strictEqual(calls[0].url, '/api/shop/orders/ord-1/cancel');
  assert.strictEqual(calls[0].opts.method, 'POST');
  assert.strictEqual(calls[0].busy, 'ord-1',
    'во время запроса кнопка в состоянии выполнения');
  assert.strictEqual(ctx.shopCancelBusy, '', 'состояние сбрасывается после ответа');
  assert.strictEqual(loads, 1, 'список обновляется после успеха');
  assert.strictEqual(notice.kind, 'ok');

  ctx.api = async function () {
    const err = new Error('Заказ уже изменился.');
    err.status = 409;
    throw err;
  };
  await methods.shopCancelOrder.call(ctx, order);
  assert.strictEqual(notice.kind, 'warn');
  assert.ok(/изменился/i.test(notice.text));
  assert.strictEqual(ctx.shopCancelBusy, '');
  assert.strictEqual(loads, 2, 'конфликт обновляет список');

  let blockedCalls = 0;
  ctx.api = async function () { blockedCalls += 1; };
  await methods.shopCancelOrder.call(ctx,
    Object.assign({}, order, { can_cancel: false }));
  assert.strictEqual(blockedCalls, 0,
    'неотменяемое обязательство не вызывает API');
  console.log('SHOP-CHECKOUT-LIFECYCLE-CANCEL-OK');
})().catch(function (err) {
  console.error(err);
  process.exit(1);
});
