'use strict';
/* SHOP-CONFIG-SIMPLIFICATION-01 — JS contract for free payment modes. */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

let captured = null;
global.Vue = {
  createApp(opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
global.window = {
  location: { hash: '', pathname: '/' },
  addEventListener() {}, Telegram: null,
  confirm() { return true; },
};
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
  configurable: true, value: { clipboard: { writeText: async function () {} } },
});
global.sessionStorage = {
  _s: {}, getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); }, removeItem(k) { delete this._s[k]; },
};
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch'); };

require(path.join(__dirname, '..', '..', 'web', 'app.js'));
const methods = captured.methods;

function ctx(extra) {
  const c = {
    activeChatId: -100,
    accessChats: [],
    activeChatTitleLabel: 'Тестовая',
    scopeEpoch: 4,
    shopAdminEpoch: 1,
    shopAdminDraft: null,
    shopAdminDraftOriginal: '',
    shopAdminNotice: '',
    shopAdminLeavePrompt: null,
    shopAdminSaveAbort: null,
    shopAdminOverview: null,
    shopSelected: {},
    loadShop: async function () {},
    loadShopAdminOverview: async function () {},
    api: async function () { return { ok: true }; },
  };
  Object.keys(methods).forEach(function (name) {
    if (typeof methods[name] === 'function' && !(name in c)) {
      c[name] = methods[name];
    }
  });
  return Object.assign(c, extra || {});
}

const html = fs.readFileSync(
  path.join(__dirname, '..', '..', 'web', 'index.html'), 'utf8');

// HTML contract: availability, payment mode, saved tariffs block and note.
assert.ok(html.includes('Услуга доступна'));
assert.ok(html.includes('data-shop-admin-payment-mode'));
assert.ok(html.includes('Режим оплаты'));
assert.ok(html.includes('Сохраненные тарифы'));
assert.ok(html.includes('Тарифы сохранены и временно не применяются.'));
assert.ok(html.includes('Все разрешенные действия бесплатны. Сохраненные тарифы и цены не изменяются.'));
assert.ok(!html.includes('Сейчас действует глобальное правило'));
assert.ok(html.includes('data-shop-global-payment-mode'));
assert.ok(html.includes('Общий режим оплаты'));
assert.ok(html.includes('Сохраненные цены и тарифы не изменяются.'));

// Global editor: free mode with saved tiers preserves raw tier values and can
// save with no tariff requirement.
{
  const c = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c, {
    key: 'personality', title: 'Личность', enabled: true,
    pricing_mode: 'free', pricing_source: 'global_product',
    payment_mode: 'free', payment_override: 'free',
    saved_pricing_mode: 'tiers',
    has_tiers: true, tiers_raw_present: true, tiers_supported: true,
    saved_price_xtr: null, global_payment_mode: 'services',
    price_state: 'configured', price_xtr: 0,
    tiers: [
      { id: 'h', name: 'Час', duration_seconds: 3600, price_xtr: 100,
        effective_price_xtr: 0, effective_free: true, enabled: true, order: 0 },
      { id: 'd', name: 'День', duration_seconds: 86400, price_xtr: 500,
        effective_price_xtr: 0, effective_free: true, enabled: true, order: 1 },
    ],
  });
  const d = c.shopAdminDraft;
  assert.strictEqual(d.paymentMode, 'free');
  assert.strictEqual(d.pricingMode, 'tiers');
  assert.strictEqual(d.tiers.length, 2);
  assert.strictEqual(d.tiers[0].price_xtr, 100);
  assert.strictEqual(methods.shopAdminValidateDraft.call(c, d), '');
  assert.strictEqual(methods.shopAdminSaveReady.call(c), true);
  // Switching to paid does not alter saved tariffs in the draft/body.
  methods.shopAdminSetPaymentMode.call(c, 'paid');
  assert.strictEqual(d.paymentMode, 'paid');
  const body = methods.shopAdminBuildSaveBody.call(c, d);
  assert.strictEqual(body.payment_mode, 'paid');
  assert.strictEqual(body.pricing, undefined,
    'mode toggle alone does not rewrite saved tier grid');
  assert.strictEqual(d.tiers[0].price_xtr, 100);
}

// Free mode with absent tariffs is valid and never blocks saving.
{
  const c = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'fixed', payment_source: 'global_product',
    payment_mode: 'paid', payment_override: 'paid',
    saved_pricing_mode: 'tiers', has_tiers: false,
    tiers_raw_present: false, tiers_supported: true,
    global_payment_mode: 'services', price_state: 'configured', price_xtr: 0,
    tiers: [],
    actions: [
      { key: 'mute', title: 'Мут', kind: 'duration',
        duration_policy: 'tiers', pricing_source: 'global_action',
        pricing_mode: 'free', price_state: 'configured', price_xtr: 0 },
      { key: 'kick', title: 'Кик', kind: 'one_shot',
        duration_policy: 'fixed_only', pricing_source: 'global_action',
        pricing_mode: 'free', price_state: 'configured', price_xtr: 0,
        enabled: true, needs_action_price: false },
    ],
  });
  const d = c.shopAdminDraft;
  assert.strictEqual(d.tiers.length, 0);
  methods.shopAdminSetPaymentMode.call(c, 'free');
  assert.strictEqual(methods.shopAdminValidateDraft.call(c, d), '');
  assert.strictEqual(methods.shopAdminSaveReady.call(c), true);
  const body = methods.shopAdminBuildSaveBody.call(c, d);
  assert.strictEqual(body.payment_mode, 'free');
  assert.strictEqual(body.pricing, undefined);
}

// Chat scope exposes inherit; free caption; validation still rejects corrupt.
{
  const c = ctx();
  methods.shopAdminOpenEditor.call(c, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', pricing_source: 'global_product',
    price_xtr: 100, price_state: 'configured', price_state_raw: 'paid',
    tiers_supported: false, local_pricing_override: false,
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services',
  });
  assert.strictEqual(c.shopAdminDraft.paymentMode, 'inherit');
  const modes = methods.shopAdminPaymentModes.call(c);
  assert.deepStrictEqual(modes.map(m => m.value), ['inherit', 'paid', 'free']);
  methods.shopAdminSetPaymentMode.call(c, 'free');
  const body = methods.shopAdminBuildSaveBody.call(c, c.shopAdminDraft);
  assert.strictEqual(body.payment_mode, 'free');
  c.shopAdminDraft.priceXtr = -5;
  methods.shopAdminMarkPriceTouched.call(c);
  assert.ok(/Цена/.test(methods.shopAdminValidateDraft.call(c, c.shopAdminDraft)));
}

// Ordinary storefront/free rendering and no stale tariff prices.
{
  const c = ctx();
  const freeProduct = {
    key: 'personality', pricing_mode: 'free', payment_mode: 'free',
    payment_source: 'global_shop_free', storefront_price_label: 'Бесплатно',
    price_label: 'Бесплатно', price_state: 'configured', price_xtr: 0,
    has_tiers: true, tiers_supported: true, default_duration_seconds: 3600,
    supports_indefinite: false, availability: { state: 'available' },
    tiers: [{ id: 'h', name: 'Час', duration_seconds: 3600, price_xtr: 100,
              effective_price_xtr: 0, effective_free: true }],
  };
  assert.strictEqual(methods.shopStorefrontPriceLabel.call(c, freeProduct), 'Бесплатно');
  assert.strictEqual(methods.shopProductPriceLabel.call(c, freeProduct), 'Бесплатно');
  assert.strictEqual(methods.shopStorefrontTiers.call(c, freeProduct).length, 0);
  assert.strictEqual(methods.shopCheckoutTierOptions.call(c, freeProduct).length, 0);
  // Even with an active server preview carrying saved-looking options, free
  // moderation checkout hides the tariff picker and does not reuse the saved
  // tier name; the summary still shows the actual preview term and free price.
  const freeModeration = Object.assign({}, freeProduct, { key: 'moderation' });
  c.shopCheckoutProduct = freeModeration;
  c.shopIntake = {
    status: 'preview', session_id: 'sess',
    preview: {
      duration_seconds: 900, tier_id: '', free: true, price_xtr: 0,
      price_text: 'Бесплатно', fingerprint: 'fp',
      duration_options: [{
        seconds: 3600, tier_id: 'h', price_text: '100 ★',
        public_price_xtr: 100, effective_price_xtr: 0,
        effective_free: true, label: '1 час',
      }],
    },
  };
  assert.strictEqual(methods.shopCheckoutTierOptions.call(c, freeModeration).length, 0);
  const summary = methods.shopCheckoutSummaryTier.call(c);
  assert.strictEqual(summary.name, '');
  assert.ok(/15/.test(summary.durationLabel));
  assert.strictEqual(summary.priceLabel, 'Бесплатно');
  assert.strictEqual(methods.shopPriceLabel.call(c, freeProduct, null), 'Бесплатно');
  // Free arbitrary duration UI helpers for non-intake tiered products.
  assert.strictEqual(methods.shopFreeDurationRequired.call(c, freeProduct), true);
  methods.shopInitFreeDuration.call(c, freeProduct);
  c.shopFreeDurationValue = 45;
  c.shopFreeDurationUnit = 'minutes';
  assert.strictEqual(methods.shopFreeDurationSeconds.call(c), 2700);
  assert.strictEqual(methods.shopFreeDurationError.call(c, freeProduct), '');
  assert.strictEqual(methods.shopFreeDurationLabel.call(c, freeProduct), '45 мин.');
  // The stale paid tariff selected on open must not appear in the free
  // checkout summary next to the arbitrary free duration.
  c.shopCheckoutProduct = freeProduct;
  c.shopCheckoutTier = { name: 'Час', durationLabel: '1 ч.' };
  assert.strictEqual(methods.shopCheckoutSummaryTier.call(c), null);
  c.shopFreeDurationIndefinite = true;
  assert.strictEqual(methods.shopFreeDurationLabel.call(c, freeProduct), 'бессрочно');
  c.shopFreeDurationIndefinite = false;
  c.shopFreeDurationValue = '';
  assert.ok(methods.shopFreeDurationError.call(c, freeProduct));
}

// Chat inherit under a globally free service without a tariff grid:
// effective free must be recognized for validation/notes/save.
{
  const c = ctx();
  methods.shopAdminOpenEditor.call(c, {
    key: 'moderation', title: 'Модерация', enabled: true, scope: 'chat',
    pricing_mode: 'free', pricing_source: 'global_product',
    payment_mode: 'free', payment_override: 'inherit',
    global_payment_mode: 'services', payment_source: 'global_payment_mode',
    saved_pricing_mode: 'free', has_tiers: false, tiers_raw_present: false,
    tiers_supported: true, supports_indefinite: true,
    price_state: 'configured', price_xtr: 0, tiers: [], actions: [],
  });
  const d = c.shopAdminDraft;
  assert.strictEqual(d.paymentMode, 'inherit');
  assert.strictEqual(d.effectivePaymentMode, 'free');
  assert.strictEqual(methods.shopAdminIsFreeDraft.call(c, d), true);
  assert.strictEqual(methods.shopAdminValidateDraft.call(c, d), '');
  assert.strictEqual(methods.shopAdminSaveReady.call(c), true);
  const body = methods.shopAdminBuildSaveBody.call(c, d);
  assert.strictEqual(body.payment_mode, undefined,
    'unchanged inherited setting is not frozen into a chat override');
  // Template uses the effective free helper for both free notes.
  const noteCount = (html.match(/shopAdminIsFreeDraft\(shopAdminDraft\)/g) || []).length;
  assert.ok(noteCount >= 2,
    'free service note and saved-tariffs caption use effective free state');
}

console.log('SHOP-CONFIG-SIMPLIFICATION-JS-OK');
