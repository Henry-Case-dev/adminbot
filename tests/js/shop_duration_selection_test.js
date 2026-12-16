'use strict';
/* COMPOSITION-F1-r3 — formal duration/tier selection and offer generations.

 * The tariff rows are not a client-side price copy and not a dead button:
 * a click submits the shown opaque fingerprint + formal tier/duration to the
 * canonical server route, and the returned preview drives every visible field.
 * Also covers F3 (current server duration for a reused tier id), F4 (free copy
 * from the current preview only) and F5 (A→B→A late response rejection).
 *
 * Run: node tests/js/shop_duration_selection_test.js
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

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

const APP_JS = process.env.SHOP_APP_JS
  || path.join(__dirname, '..', '..', 'web', 'app.js');
require(APP_JS);
assert(captured, 'Vue.createApp не был вызван');
const methods = captured.methods;

const SESSION = 'sess-r3';
const CHAT_A = -1005778012842;
const CHAT_B = -1000000001;

function snapshot() {
  return {
    key: 'moderation', title: 'Модерация', has_tiers: true,
    pricing_mode: 'tiers',
    tiers: [
      { id: 'd1', name: '1 день', duration_seconds: 86400,
        price_xtr: 50, effective_price_xtr: 50, selectable: true },
      { id: 'd2', name: '2 дня', duration_seconds: 172800,
        price_xtr: 90, effective_price_xtr: 90, selectable: true },
    ],
  };
}

function preview(overrides) {
  return Object.assign({
    status: 'preview', session_id: SESSION,
    preview: {
      fingerprint: 'fp-1', conditions: 'Условия карточки',
      price_text: '50 ⭐', price_xtr: 50, effective_price_xtr: 50,
      free: false, tier_id: 'd1', duration_seconds: 86400,
      duration_options: [
        { seconds: 86400, tier_id: 'd1', price_text: '50 ⭐', label: '1 сут' },
        { seconds: 172800, tier_id: 'd2', price_text: '90 ⭐', label: '2 сут' },
      ],
      buttons: [{ id: 'confirm', label: 'Оплатить 50 ⭐' }],
    },
  }, overrides || {});
}

function ctx(product, intake) {
  const c = {
    activeChatId: CHAT_A,
    activeTab: 'shop',
    shopCatalog: { owner_privilege: false },
    shopCheckoutProduct: product,
    shopCheckoutTier: methods.shopSelectedTier.call(
      { shopSelected: {}, shopTierOptions: methods.shopTierOptions }, product),
    shopCheckoutKind: 'user',
    shopCheckoutBusy: '',
    shopIntakeBusy: false,
    shopIntake: intake,
    shopIntakeError: '',
    shopSelected: {},
    shopTargets: {},
    shopOfferEpoch: 0,
    shopTargetDraft: methods.shopTargetDraft,
    shopUsesIntake: methods.shopUsesIntake,
    shopTierOptions: methods.shopTierOptions,
    shopSelectedTier: methods.shopSelectedTier,
    shopCheckoutTierOptions: methods.shopCheckoutTierOptions,
    shopTierIsSelected: methods.shopTierIsSelected,
    shopCheckoutPriceLabel: methods.shopCheckoutPriceLabel,
    shopCheckoutSummaryTier: methods.shopCheckoutSummaryTier,
    shopCheckoutSummaryLabel: methods.shopCheckoutSummaryLabel,
    shopCheckoutFooterNote: methods.shopCheckoutFooterNote,
    shopIsFree: methods.shopIsFree,
    shopIntakeIsFree: methods.shopIntakeIsFree,
    shopIntakeStatusMessage: methods.shopIntakeStatusMessage,
    shopSelectTier: methods.shopSelectTier,
    shopSelectOfferTier: methods.shopSelectOfferTier,
    shopOpenProduct: methods.shopOpenProduct,
    shopCloseCheckout: methods.shopCloseCheckout,
    shopOfferNewGeneration: methods.shopOfferNewGeneration,
    shopOfferIsCurrent: methods.shopOfferIsCurrent,
    shopStartIntake: methods.shopStartIntake,
    shopConfirmIntake: methods.shopConfirmIntake,
    shopIntakeCanConfirm: methods.shopIntakeCanConfirm,
    shopIntakeConfirmBody: methods.shopIntakeConfirmBody,
    shopResetCheckoutOffer: methods.shopResetCheckoutOffer,
    shopSetNotice: function () {},
    loadShopOrders: function () {},
    loadShop: function () {},
    memeCardVisible: function () { return false; },
    initiativeDiagVisible: function () { return false; },
    _cogInvalidateForChatSwitch: function () {},
  };
  return c;
}

function options(c) {
  return methods.shopCheckoutTierOptions.call(
    c, c.shopCheckoutProduct);
}

(async function () {
  // ── A. A real click round-trips formal identifiers, not a price ─────────
  {
    const product = snapshot();
    const c = ctx(product, preview());
    const d2 = options(c).find(function (t) { return t.id === 'd2'; });
    assert(d2, 'серверный тариф 2 дня отрисован');
    let sent = null;
    c.api = function (url, opts) {
      sent = { url: url, body: JSON.parse(opts.body) };
      return Promise.resolve({
        status: 'preview', session_id: SESSION, refreshed: false,
        preview: {
          fingerprint: 'fp-2', conditions: '2 дня', price_text: '90 ⭐',
          price_xtr: 90, effective_price_xtr: 90, free: false,
          tier_id: 'd2', duration_seconds: 172800,
          duration_options: [
            { seconds: 86400, tier_id: 'd1', price_text: '50 ⭐', label: '1 сут' },
            { seconds: 172800, tier_id: 'd2', price_text: '90 ⭐', label: '2 сут' },
          ],
          buttons: [{ id: 'confirm', label: 'Оплатить 90 ⭐' }],
        },
      });
    };
    await methods.shopSelectTier.call(c, product, d2);
    assert.strictEqual(sent.url, '/api/shop/duration');
    assert.deepStrictEqual(sent.body, {
      session_id: SESSION, fingerprint: 'fp-1', tier_id: 'd2',
      duration_seconds: 172800, indefinite: false,
    });
    assert.strictEqual(c.shopIntake.preview.fingerprint, 'fp-2');
    assert.strictEqual(c.shopIntake.preview.price_xtr, 90);
    assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), '90 ★');
    assert.strictEqual(methods.shopCheckoutSummaryTier.call(c).durationLabel,
      '2 дн.');
    assert.strictEqual(methods.shopCheckoutSummaryTier.call(c).priceLabel,
      '90 ★');
    assert.strictEqual(c.shopIntakeBusy, false);
    assert.deepStrictEqual(c.shopSelected, {},
      'клиент не подменяет серверный выбор локальным состоянием');
  }

  // ── B. Indefinite stays a real indefinite signal, no 0/huge duration ───
  {
    const product = snapshot();
    const p = preview();
    p.preview.tier_id = 'inf';
    p.preview.duration_seconds = null;
    p.preview.price_text = '120 ⭐';
    p.preview.price_xtr = 120;
    p.preview.effective_price_xtr = 120;
    p.preview.duration_options = [
      { seconds: null, tier_id: 'inf', price_text: '120 ⭐',
        label: 'бессрочно', indefinite: true },
    ];
    const c = ctx(product, p);
    const inf = options(c).find(function (t) { return t.indefinite; });
    assert(inf, 'бессрочный вариант отрисован');
    let sent = null;
    c.api = function (url, opts) {
      sent = JSON.parse(opts.body);
      return Promise.resolve({
        status: 'preview', session_id: SESSION,
        preview: {
          fingerprint: 'fp-inf', conditions: 'бессрочно',
          price_text: '120 ⭐', price_xtr: 120, free: false,
          tier_id: 'inf', duration_seconds: null,
          duration_options: p.preview.duration_options,
          buttons: [{ id: 'confirm', label: 'Оплатить 120 ⭐' }],
        },
      });
    };
    await methods.shopSelectTier.call(c, product, inf);
    assert.deepStrictEqual(sent, {
      session_id: SESSION, fingerprint: 'fp-1', tier_id: 'inf',
      duration_seconds: null, indefinite: true,
    });
    assert.strictEqual(c.shopIntake.preview.duration_seconds, null);
    assert.strictEqual(c.shopIntake.preview.price_xtr, 120);
  }

  // ── C. Stale card / unsupported selection: honest current card, no lie ─
  {
    const product = snapshot();
    const c = ctx(product, preview());
    const d2 = options(c).find(function (t) { return t.id === 'd2'; });
    c.api = function () {
      return Promise.resolve({
        status: 'preview', session_id: SESSION, refreshed: true,
        message: 'Условия предложения изменились. Проверьте обновлённую карточку.',
        preview: Object.assign({}, preview().preview, {
          fingerprint: 'fp-current',
        }),
      });
    };
    await methods.shopSelectTier.call(c, product, d2);
    assert.strictEqual(c.shopIntake.preview.fingerprint, 'fp-current');
    assert.ok(/изменились/.test(c.shopIntakeError),
      'честное объяснение stale-карточки сохранено');
  }
  {
    const product = snapshot();
    const c = ctx(product, preview());
    const d2 = options(c).find(function (t) { return t.id === 'd2'; });
    c.api = function () {
      return Promise.resolve({
        status: 'unavailable',
        message: 'Этот тариф больше недоступен.',
      });
    };
    await methods.shopSelectTier.call(c, product, d2);
    assert.strictEqual(c.shopIntake.preview.fingerprint, 'fp-1',
      'недоступный тариф не подменяет текущую карточку');
    assert.ok(/недоступен/.test(c.shopIntakeError));
  }

  // ── D. F3: same tier id, changed server duration wins ──────────────────
  {
    const product = snapshot();
    const p = preview();
    p.preview.tier_id = 'd1';
    p.preview.duration_seconds = 172800;
    p.preview.price_text = '90 ⭐';
    p.preview.price_xtr = 90;
    p.preview.effective_price_xtr = 90;
    p.preview.duration_options = [
      { seconds: 172800, tier_id: 'd1', price_text: '90 ⭐', label: '2 сут' },
    ];
    const c = ctx(product, p);
    const grid = options(c);
    assert.strictEqual(grid.length, 1);
    assert.strictEqual(grid[0].priceLabel, '90 ★');
    assert.strictEqual(grid[0].durationLabel, '2 дн.',
      'старый каталог 1 день не подменяет текущий срок того же tier id');
    const summary = methods.shopCheckoutSummaryTier.call(c);
    assert.strictEqual(summary.durationLabel, '2 дн.');
    assert.strictEqual(summary.priceLabel, '90 ★');
  }

  // ── E. F4: current preview free is the only copy source ────────────────
  {
    const freeSnapshot = snapshot();
    freeSnapshot.tiers[0].price_xtr = 0;
    freeSnapshot.tiers[0].effective_price_xtr = 0;
    const paidPreview = preview();
    paidPreview.preview.free = false;
    paidPreview.preview.price_text = '75 ⭐';
    paidPreview.preview.price_xtr = 75;
    const c = ctx(freeSnapshot, paidPreview);
    assert.strictEqual(methods.shopCheckoutSummaryLabel.call(c),
      'После оплаты', 'старый catalog-free не делает paid preview бесплатным');
    assert.ok(/Telegram Stars/.test(methods.shopCheckoutFooterNote.call(c)));
    assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), '75 ★');
  }
  {
    const paidSnapshot = snapshot();
    const freePreview = preview();
    freePreview.preview.free = true;
    freePreview.preview.price_text = 'Бесплатно';
    freePreview.preview.price_xtr = 0;
    const c = ctx(paidSnapshot, freePreview);
    assert.strictEqual(methods.shopCheckoutSummaryLabel.call(c),
      'После запуска');
    assert.ok(/результат и статус/i.test(
      methods.shopCheckoutFooterNote.call(c))
      && /Покупки/.test(methods.shopCheckoutFooterNote.call(c)));
    assert.ok(!/Stars|оплат|звёзд/i.test(
      methods.shopCheckoutFooterNote.call(c)));
    assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), 'Бесплатно');
  }

  // ── F. F5: A → B → A late describe/confirm cannot restore the card ─────
  {
    const product = snapshot();
    const c = ctx(product, null);
    let release;
    c.api = function () {
      return new Promise(function (resolve) { release = resolve; });
    };
    c.shopTargetDraft = function () { return { request: 'заткнуть на день' }; };
    const pending = methods.shopStartIntake.call(c);
    c.activeChatId = CHAT_B;
    captured.watch.activeChatId.call(c);       // A -> B resets the offer
    c.activeChatId = CHAT_A;
    captured.watch.activeChatId.call(c);       // B -> A must still reject
    release(preview());
    await pending;
    assert.strictEqual(c.shopIntake, null,
      'поздний A-preview после A→B→A не восстанавливает карточку');
    assert.strictEqual(c.shopCheckoutProduct, null);
  }
  {
    const product = snapshot();
    const c = ctx(product, preview());
    let release;
    c.api = function () {
      return new Promise(function (resolve) { release = resolve; });
    };
    const pending = methods.shopConfirmIntake.call(c);
    c.activeChatId = CHAT_B;
    captured.watch.activeChatId.call(c);
    c.activeChatId = CHAT_A;
    captured.watch.activeChatId.call(c);
    release({ status: 'purchased', message: 'ok', order_id: 'o1' });
    await pending;
    assert.strictEqual(c.shopIntake, null,
      'поздний A-confirm после A→B→A не восстанавливает карточку');
    assert.strictEqual(c.shopCheckoutProduct, null);
  }

  // ── F2. F5 second await: a new card opened while orders refresh must not
  //        be reset by the previous confirm completion; the committed order
  //        context stays.
  {
    const product = snapshot();
    const c = ctx(product, preview());
    let ordersStarted;
    let releaseOrders;
    const started = new Promise(function (resolve) { ordersStarted = resolve; });
    const ordersDone = new Promise(function (resolve) { releaseOrders = resolve; });
    c.loadShopOrders = function () {
      ordersStarted();
      return ordersDone;
    };
    c.api = function (url) {
      if (url === '/api/shop/confirm') {
        return Promise.resolve({
          status: 'purchased', message: 'Заказ создан.', order_id: 'o1',
          invoice_sent: true,
        });
      }
      return Promise.reject(new Error('unexpected ' + url));
    };
    const pending = methods.shopConfirmIntake.call(c);
    await started;                         // confirm applied, orders await
    const nextProduct = {
      key: 'personality', title: 'Личность', pricing_mode: 'fixed',
      price_xtr: 20, tiers: [],
    };
    methods.shopOpenProduct.call(c, nextProduct);
    const nextEpoch = c.shopOfferEpoch;
    releaseOrders();
    await pending;
    assert.ok(c.shopCheckoutProduct,
      'новый оффер во время второго await не сбрасывается старым confirm');
    assert.strictEqual(c.shopCheckoutProduct.key, 'personality',
      'новый оффер остаётся тем же товаром');
    assert.strictEqual(c.shopOfferEpoch, nextEpoch,
      'новое поколение оффера сохраняется');
    assert.strictEqual(c.shopMode, 'store',
      'подтверждённый заказ не откатывается');
    assert.strictEqual(c.shopIntakeBusy, false);
  }

  // ── G. After invalidation a fresh describe/selection still works ───────
  {
    const product = snapshot();
    const c = ctx(product, null);
    c.api = function () { return Promise.resolve(preview()); };
    c.shopTargetDraft = function () { return { request: 'заткнуть на день' }; };
    await methods.shopStartIntake.call(c);
    assert.strictEqual(c.shopIntake.status, 'preview');
    assert.strictEqual(c.shopIntakeBusy, false);
  }

  console.log('SHOP-DURATION-SELECTION-OK');
})().catch(function (err) {
  console.error(err);
  process.exit(1);
});
