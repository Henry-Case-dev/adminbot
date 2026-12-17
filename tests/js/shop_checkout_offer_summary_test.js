'use strict';
/* COMPOSITION-F1 — checkout consent shows the current SERVER offer.

 * The bug: the stale catalog snapshot that opened the checkout modal kept
 * rendering "Цена тарифа/Стоимость = 50" while the intake preview and the CTA
 * already showed the current server price (75 or Бесплатно). Every visible
 * material price at the consent point must come from the current preview.
 *
 * Exercises the real web/app.js view-model methods in a stubbed Vue
 * environment (same loader as tests/js/shop_ui_test.js).
 *
 * Run: node tests/js/shop_checkout_offer_summary_test.js
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return {
      component() {}, provide() {}, use() {}, mount() {},
    };
  },
};
global.window = {
  location: { hash: '' }, addEventListener() {}, Telegram: null,
  confirm: function () { return true; },
};
global.window.CogVisual = require(path.join(__dirname, '..', '..', 'web',
  'static', 'cog-visual.js'));
global.document = {
  addEventListener() {},
  getElementById() { return null; },
  createElement(tag) {
    return {
      tagName: tag, className: '', value: '', style: {},
      setAttribute() {}, focus() {}, select() {}, remove() {},
    };
  },
  body: { appendChild(el) { return el; }, removeChild(el) { return el; } },
  execCommand() { return true; },
};
Object.defineProperty(global, 'navigator', {
  configurable: true,
  value: { clipboard: { writeText: async function () { throw new Error('no clipboard'); } } },
});
global.sessionStorage = {
  _s: {},
  getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

// Optional override lets the RED run bind the same assertions to the frozen
// pre-fix app.js without touching the worktree source.
const APP_JS = process.env.SHOP_APP_JS
  || path.join(__dirname, '..', '..', 'web', 'app.js');
require(APP_JS);
assert(captured, 'Vue.createApp не был вызван');
const methods = captured.methods;

// The snapshot that opened the modal: one moderation tier "1 день" at 50.
function snapshotProduct() {
  return {
    key: 'moderation',
    title: 'Модерация',
    has_tiers: true,
    pricing_mode: 'tiers',
    tiers: [{ id: 'd1', name: '1 день', duration_seconds: 86400,
              price_xtr: 50, effective_price_xtr: 50, selectable: true }],
  };
}

function tier(price) {
  return {
    id: 'd1', serverId: 'd1', name: '1 день', durationLabel: '1 дн.',
    duration_seconds: 86400, price_xtr: price, effective_price_xtr: price,
    priceLabel: price + ' ★', free: price === 0, selectable: true,
  };
}

function preview(priceText, free, durationOptions) {
  return {
    status: 'preview',
    session_id: 'sess-f1',
    preview: {
      fingerprint: 'fp-f1',
      conditions: 'Условия карточки',
      price_text: priceText,
      price_xtr: free ? 0 : Number(String(priceText).replace(/[^\d.]/g, '')),
      effective_price_xtr: free ? 0 : Number(String(priceText).replace(/[^\d.]/g, '')),
      free: free,
      tier_id: 'd1',
      duration_seconds: 86400,
      duration_options: durationOptions || [{
        seconds: 86400, tier_id: 'd1', price_text: priceText, label: '1 сут',
      }],
      buttons: [{ id: 'confirm', label: free
        ? 'Запустить голосование' : ('Оплатить ' + priceText) }],
    },
  };
}

function ctx(product, intake) {
  var c = {
    activeChatId: -1005778012842,
    activeTab: 'shop',
    shopCatalog: { owner_privilege: false },
    shopCheckoutProduct: product,
    shopCheckoutKind: 'user',
    shopCheckoutBusy: '',
    shopIntakeBusy: false,
    shopIntake: intake,
    shopIntakeError: '',
    shopSelected: {},
    shopTargets: {},
    shopTargetDraft: methods.shopTargetDraft,
    shopUsesIntake: methods.shopUsesIntake,
    shopTierOptions: methods.shopTierOptions,
    shopSelectedTier: methods.shopSelectedTier,
    shopCheckoutTier: methods.shopSelectedTier.call(
      { shopSelected: {}, shopTierOptions: methods.shopTierOptions }, product),
    shopTierPriceLabel: methods.shopTierPriceLabel,
    shopIsFree: methods.shopIsFree,
    shopCheckoutTierOptions: methods.shopCheckoutTierOptions,
    shopTierIsSelected: methods.shopTierIsSelected,
    shopCheckoutPriceLabel: methods.shopCheckoutPriceLabel,
    shopCheckoutSummaryTier: methods.shopCheckoutSummaryTier,
    shopCheckoutSummaryLabel: methods.shopCheckoutSummaryLabel,
    shopCheckoutFooterNote: methods.shopCheckoutFooterNote,
    shopUpdateTarget: methods.shopUpdateTarget,
    shopOpenProduct: methods.shopOpenProduct,
    shopResetCheckoutOffer: methods.shopResetCheckoutOffer,
  };
  return c;
}

// ── A. 50 → 75: every visible price must be 75, never the old 50 ─────────
{
  const product = snapshotProduct();
  const c = ctx(product, preview('75 ⭐', false));
  const tiers = methods.shopCheckoutTierOptions.call(c, product);
  assert.deepStrictEqual(tiers.map(function (t) { return t.priceLabel; }),
    ['75 ★'], 'тайл-сетка берёт цену из серверного предпросмотра');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), '75 ★',
    '«Стоимость» = текущая серверная цена');
  const summary = methods.shopCheckoutSummaryTier.call(c);
  assert.strictEqual(summary.priceLabel, '75 ★',
    '«Цена тарифа» = текущая серверная цена');
  assert.strictEqual(summary.name, '1 день',
    'название тарифа сохраняется, но не подменяет цену');
  assert.strictEqual(summary.durationLabel, '1 дн.');
  assert.strictEqual(methods.shopTierIsSelected.call(c, product, tiers[0]),
    true, 'выбран именно текущий серверный тариф');
  assert.strictEqual(tiers[0].priceLabel.indexOf('50'), -1,
    'старая цена 50 нигде не показывается');
  assert.strictEqual(methods.shopCheckoutSummaryLabel.call(c), 'После оплаты',
    'платное предложение сообщает об оплате');
  assert.ok(/Telegram Stars/.test(methods.shopCheckoutFooterNote.call(c)),
    'пояснение платного предложения говорит об оплате Stars');
}

// ── B. 50 → Бесплатно: no stale 50, explicit free everywhere ─────────────
{
  const product = snapshotProduct();
  const c = ctx(product, preview('Бесплатно', true));
  const tiers = methods.shopCheckoutTierOptions.call(c, product);
  assert.deepStrictEqual(tiers.map(function (t) { return t.priceLabel; }),
    ['Бесплатно'], 'сетка показывает бесплатный текущий тариф');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), 'Бесплатно');
  const summary = methods.shopCheckoutSummaryTier.call(c);
  assert.strictEqual(summary.priceLabel, 'Бесплатно');
  assert.strictEqual(tiers[0].priceLabel.indexOf('50'), -1,
    'старая платная цена 50 не остаётся на бесплатном предложении');
  assert.strictEqual(methods.shopCheckoutSummaryLabel.call(c), 'После запуска',
    'бесплатное предложение не обещает оплату');
  assert.ok(/результат и статус/i.test(
    methods.shopCheckoutFooterNote.call(c))
    && /Покупки/.test(methods.shopCheckoutFooterNote.call(c)),
    'пояснение бесплатного предложения сообщает применимый результат');
  assert.ok(!/Stars|оплат|звёзд/i.test(
    methods.shopCheckoutFooterNote.call(c)),
    'бесплатное предложение не содержит финансового шума');
}

// ── C. Unchanged 50 stays 50 (no new barrier) ────────────────────────────
{
  const product = snapshotProduct();
  const c = ctx(product, preview('50 ⭐', false));
  assert.deepStrictEqual(
    methods.shopCheckoutTierOptions.call(c, product)
      .map(function (t) { return t.priceLabel; }),
    ['50 ★']);
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), '50 ★');
  assert.strictEqual(methods.shopCheckoutSummaryTier.call(c).priceLabel,
    '50 ★');
}

// ── D. No preview → unchanged snapshot behaviour ─────────────────────────
{
  const product = snapshotProduct();
  const c = ctx(product, null);
  assert.deepStrictEqual(
    methods.shopCheckoutTierOptions.call(c, product)
      .map(function (t) { return t.priceLabel; }),
    ['50 ★'], 'без предпросмотра витрина не меняется');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), '50 ★');
  assert.strictEqual(methods.shopCheckoutSummaryTier.call(c).priceLabel,
    '50 ★');
}

// ── E. Editing the request invalidates the stale preview ─────────────────
{
  const product = snapshotProduct();
  const c = ctx(product, preview('75 ⭐', false));
  methods.shopUpdateTarget.call(c, product, 'request', 'новое описание');
  assert.strictEqual(c.shopIntake, null,
    'правка текста сбрасывает старый предпросмотр/цену');
}

// ── F. Switching product invalidates the previous offer ──────────────────
{
  const product = snapshotProduct();
  const c = ctx(product, preview('75 ⭐', false));
  const other = { key: 'personality', title: 'Личность', pricing_mode: 'fixed',
                  price_xtr: 20 };
  methods.shopOpenProduct.call(c, other);
  assert.strictEqual(c.shopCheckoutProduct.key, 'personality');
  assert.strictEqual(c.shopIntake, null,
    'смена товара не переносит чужой предпросмотр');
}

// ── G. Scope switch discards the open offer ──────────────────────────────
{
  const calls = [];
  const c = ctx(snapshotProduct(), preview('75 ⭐', false));
  c.shopAdminOnScopeChange = function () { calls.push('admin'); };
  c.loadShop = function () { calls.push('load'); };
  c.isGlobalAdmin = false;
  c.memeCardVisible = function () { return false; };
  c.initiativeDiagVisible = function () { return false; };
  c._cogInvalidateForChatSwitch = function () {};
  captured.watch.activeChatId.call(c);
  assert.strictEqual(c.shopCheckoutProduct, null,
    'смена чата закрывает оффер прошлого чата');
  assert.strictEqual(c.shopIntake, null,
    'предпросмотр прошлого чата не переезжает в новый scope');
  assert.deepStrictEqual(calls, ['load'], 'витрина перечитывается в новом scope');
}

// ── H. A late preview from the previous scope is discarded ───────────────
(async function () {
  const product = snapshotProduct();
  const c = ctx(product, null);
  let release;
  c.api = function () {
    return new Promise(function (resolve) { release = resolve; });
  };
  c.shopSetNotice = function () {};
  c.shopCheckoutKind = 'user';
  c.shopTargetDraft = function () { return { request: 'заткнуть на день' }; };
  const pending = methods.shopStartIntake.call(c);
  c.activeChatId = -1000000001;   // user switched chat mid-request
  release(preview('75 ⭐', false));
  await pending;
  assert.strictEqual(c.shopIntake, null,
    'поздний предпросмотр другого чата не показывается');

  // ── I. A late confirm from the previous scope does not rewrite the card ─
  const c2 = ctx(snapshotProduct(), preview('75 ⭐', false));
  let release2;
  c2.api = function () {
    return new Promise(function (resolve) { release2 = resolve; });
  };
  c2.shopSetNotice = function () {};
  c2.loadShopOrders = function () {};
  c2.shopCloseCheckout = function () {};
  c2.shopConfirmIntake = methods.shopConfirmIntake;
  c2.shopIntakeCanConfirm = methods.shopIntakeCanConfirm;
  c2.shopIntakeConfirmBody = methods.shopIntakeConfirmBody;
  c2.shopIsFree = methods.shopIsFree;
  c2.shopIntakeIsFree = methods.shopIntakeIsFree;
  c2.shopIntakeStatusMessage = methods.shopIntakeStatusMessage;
  const confirmPending = methods.shopConfirmIntake.call(c2);
  c2.activeChatId = -1000000001;
  release2({ status: 'purchased', message: 'ok' });
  await confirmPending;
  assert.strictEqual(c2.shopIntake.status, 'preview',
    'поздний ответ подтверждения другого чата не подменяет карточку');
  assert.strictEqual(c2.shopCheckoutProduct.key, 'moderation');

  console.log('SHOP-CHECKOUT-OFFER-SUMMARY-OK');
})().catch(function (err) {
  console.error(err);
  process.exit(1);
});
