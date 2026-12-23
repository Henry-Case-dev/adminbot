'use strict';
/* SHOP-PRIVATE-WINDOWS-2026-12-23 — web intake preview truth and choices. */
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
let captured = null;
global.Vue = { createApp: function (opts) {
  captured = opts;
  return { component() {}, provide() {}, use() {}, mount() {} };
} };
global.window = { location: { hash: '' }, addEventListener() {}, Telegram: null,
  confirm: function () { return true; } };
global.window.CogVisual = require(path.join(ROOT, 'web', 'static', 'cog-visual.js'));
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement(tag) { return { tagName: tag, className: '', value: '', style: {},
    setAttribute() {}, focus() {}, select() {}, remove() {} }; },
  body: { appendChild(el) { return el; }, removeChild(el) { return el; } },
  execCommand() { return true; },
};
Object.defineProperty(global, 'navigator', { configurable: true,
  value: { clipboard: { writeText: async function () { throw new Error('no'); } } } });
global.sessionStorage = { _s: {}, getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); }, removeItem(k) { delete this._s[k]; } };
global.localStorage = { _s: {}, getItem(k) { return this._s[k] == null ? null : this._s[k]; },
  setItem(k, v) { this._s[k] = String(v); }, removeItem(k) { delete this._s[k]; } };
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch'); };
require(path.join(ROOT, 'web', 'app.js'));
assert(captured, 'Vue.createApp was not called');
const m = captured.methods;

function ctx(preview, status) {
  return {
    activeChatId: -100, shopIntakeBusy: false, shopCheckoutBusy: false,
    shopCheckoutProduct: { key: 'moderation', title: 'Модерация' },
    shopCheckoutKind: 'user',
    shopCatalog: { checkout: { state: 'open' }, owner_privilege: false },
    shopIntake: { status: status || 'preview', session_id: 'sess',
                  preview: preview, message: 'msg' },
    shopIntakeIsFree: m.shopIntakeIsFree,
    shopIntakeCanConfirm: m.shopIntakeCanConfirm,
    shopIntakeCtaLabel: m.shopIntakeCtaLabel,
    shopIntakeChoices: m.shopIntakeChoices,
    shopIntakeHasChoices: m.shopIntakeHasChoices,
    shopIntakeSelectChoice: m.shopIntakeSelectChoice,
    shopIntakeNote: m.shopIntakeNote,
    shopActionLabel: m.shopActionLabel,
    shopIsFree: m.shopIsFree,
    shopOwnerFreeApplies: m.shopOwnerFreeApplies,
    shopPackSize: function () { return null; },
  };
}

for (const bad of [{}, { price_xtr: 'abc' }, { free: false, price_xtr: 0 }]) {
  const c = ctx(bad);
  assert.strictEqual(m.shopIntakeCanConfirm.call(c), false, JSON.stringify(bad));
  assert.strictEqual(m.shopIntakeIsFree.call(c), false, JSON.stringify(bad));
  assert.strictEqual(m.shopIntakeCtaLabel.call(c), 'Обновить', JSON.stringify(bad));
}
let c = ctx({ free: true, price_xtr: 0, fingerprint: 'fp' });
assert.strictEqual(m.shopIntakeCanConfirm.call(c), true);
assert.strictEqual(m.shopIntakeIsFree.call(c), true);
assert.strictEqual(m.shopIntakeCtaLabel.call(c), 'Начать голосование');
c = ctx({ free: false, price_xtr: 15, fingerprint: 'fp' });
assert.strictEqual(m.shopIntakeCanConfirm.call(c), true);
assert.strictEqual(m.shopIntakeIsFree.call(c), false);
assert.strictEqual(m.shopIntakeCtaLabel.call(c), 'Оплатить 15 ★');
assert.ok(m.shopIntakeNote.call(c).includes('Откроется счёт Telegram Stars'));

const clar = ctx({
  target_options: [{ id: '1', label: 'Алина (@a)' },
                   { id: '2', label: 'Алина (@b)' }],
}, 'clarification');
const groups = m.shopIntakeChoices.call(clar);
assert.strictEqual(groups.length, 1);
assert.strictEqual(groups[0].kind, 'target');
assert.deepStrictEqual(groups[0].options.map(o => o.id), ['1', '2']);
clar.shopOfferEpoch = 0;
clar.shopIntakeError = '';
const calls = [];
clar.api = async function (url, opts) {
  calls.push({ url: url, body: JSON.parse(opts.body) });
  return { status: 'preview', session_id: 'sess',
           preview: { free: false, price_xtr: 15, fingerprint: 'fp' } };
};
(async function () {
  await m.shopIntakeSelectChoice.call(clar, 'target', groups[0].options[0]);
  assert.deepStrictEqual(calls[0], {
    url: '/api/shop/select-target',
    body: { session_id: 'sess', target_user_id: 1 },
  });
  clar.shopIntakeBusy = false;
  clar.shopIntake = {
    status: 'clarification', session_id: 'sess',
    preview: { duration_mode_options: [
      { id: 'exact', label: 'Ровно 400 дней' },
      { id: 'indefinite', label: 'Бессрочно' }] },
  };
  await m.shopIntakeSelectChoice.call(
    clar, 'mode', { kind: 'mode', id: 'exact' });
  assert.deepStrictEqual(calls[1], {
    url: '/api/shop/select-term-mode',
    body: { session_id: 'sess', mode: 'exact' },
  });
  console.log('SHOP-INTAKE-SAFETY-OK');
})().catch(function (err) { console.error(err); process.exit(1); });

// Fixed-price moderation has no tier grid: empty moderation.shared_tiers must
// not force tier selection or block checkout. A real tier grid still works.
(function fixedAndTieredModeration() {
  const fixed = {
    key: 'moderation', title: 'Модерация',
    pricing_mode: 'fixed', price_state: 'configured', price_xtr: 75,
    has_tiers: false, tiers: [], tiers_raw_present: false,
    moderation: { shared_tiers: [], has_shared_tier_grid: false,
                  display_actions: [] },
    availability: { state: 'available' },
  };
  const ctx = function (p) {
    return {
      shopCatalog: { checkout: { state: 'open', paid: true, free: true } },
      shopCheckoutProduct: p, shopCheckoutTier: null,
      shopIntake: null, shopIntakeBusy: false,
      shopOwnerFreeApplies: function () { return false; },
      shopIsFree: function () { return false; },
      shopOwnerFreeDurationRequired: function () { return false; },
      shopFreeDurationRequired: function () { return false; },
      shopPackSize: function () { return null; },
      shopProductAvailabilityOf: function () { return { blocking: false }; },
      shopSelectedTier: function () { return this.shopCheckoutTier || null; },
      shopPriceLabel: m.shopPriceLabel,
    };
  };
  const c = ctx(fixed);
  assert.strictEqual(m.shopPriceLabel.call(c, fixed), '75 ★');
  assert.strictEqual(m.shopProductPriceLabel.call(c, fixed), '75 ★');
  assert.strictEqual(m.shopCheckoutBlocked.call(c, fixed), '');
  const tiered = Object.assign({}, fixed, {
    pricing_mode: 'tiers', price_xtr: null, has_tiers: true,
    tiers: [{ id: 'h1', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, effective_price_xtr: 10,
              enabled: true, available: true }],
    moderation: {
      has_shared_tier_grid: true,
      shared_tiers: [{ tier_id: 'h1', name: 'Час', duration_seconds: 3600,
                       price_xtr: 10, effective_price_xtr: 10,
                       enabled: true, available: true }],
      display_actions: [],
    },
  });
  const tc = ctx(tiered);
  assert.strictEqual(m.shopPriceLabel.call(tc, tiered), '10 ★');
  assert.strictEqual(m.shopProductPriceLabel.call(tc, tiered), 'Выберите тариф');
  tc.shopCheckoutTier = { id: 'h1', name: 'Час', duration_seconds: 3600,
                          price_xtr: 10, effective_price_xtr: 10,
                          enabled: true, available: true };
  assert.strictEqual(m.shopProductPriceLabel.call(tc, tiered), '10 ★');
  // Legacy fixed payload without the new flag still resolves its fixed price.
  const legacyFixed = Object.assign({}, fixed, {
    moderation: { shared_tiers: [] },
  });
  assert.strictEqual(m.shopProductPriceLabel.call(ctx(legacyFixed), legacyFixed),
                     '75 ★');
  assert.strictEqual(m.shopCheckoutBlocked.call(ctx(legacyFixed), legacyFixed),
                     '');
})();
