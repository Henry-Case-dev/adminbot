'use strict';
/* EPIC-LP-UX-CONSISTENCY-01 — one price/star presentation and honest stale
 * feedback on the Mini App storefront and semantic checkout.
 *
 * F-STAR: the canonical star glyph is U+2605 (★) on both server and client;
 * the preview card, tier grid and CTA must all show one canonical amount +
 * U+2605, including when legacy/stored server text still contains U+2B50 (⭐).
 * F-STALE: a server stale response carries the concrete reason and, for a
 * paid offer, the no-debit fact. The UI must show that message instead of
 * replacing it with the generic "Условия предложения изменились…" text.
 * F2: an owner-free storefront must not promise a Stars payment surface.
 *
 * Exercises the real web/app.js view-model methods in a stubbed Vue
 * environment (same loader as tests/js/shop_checkout_offer_summary_test.js).
 *
 * Run: node tests/js/shop_offer_presentation_ux_test.js
 */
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

const APP_JS = process.env.SHOP_APP_JS
  || path.join(__dirname, '..', '..', 'web', 'app.js');
require(APP_JS);
assert(captured, 'Vue.createApp не был вызван');
const methods = captured.methods;

function product() {
  return {
    key: 'moderation', title: 'Модерация', has_tiers: true,
    pricing_mode: 'tiers', executor_available: true,
    availability: { state: 'available', reasons: [] },
  };
}

function preview(priceText, free, fingerprint, conditions) {
  var amount = free ? 0 : Number(String(priceText).replace(/[^\d.]/g, ''));
  var text = conditions || (free
    ? 'Заткнуть u5005 на час?\n\nБесплатно. Решает голосование.'
    : 'Заткнуть u5005 на час?\n\n' + priceText
      + '. При отклонении голосования — возврат.');
  return {
    status: 'preview',
    session_id: 'sess-ux',
    preview: {
      fingerprint: fingerprint || 'fp-1',
      conditions: text,
      price_text: priceText,
      price_xtr: amount,
      effective_price_xtr: amount,
      free: free,
      tier_id: 'd1',
      duration_seconds: 3600,
      duration_options: [
        { seconds: 3600, tier_id: 'd1', price_text: priceText, label: '1 ч' },
      ],
      buttons: [{ id: 'confirm', label: free
        ? 'Начать голосование' : ('Оплатить ' + priceText) }],
    },
  };
}

assert.strictEqual(methods.shopPriceLabel.call({}, {
  pricing_mode: 'fixed', price_xtr: 25, price_state: 'configured',
  storefront_price_label: '25 ⭐️',
}), '25 ★', 'серверная цена с presentation selector нормализуется');

function ctx(intake, catalog, mode) {
  return {
    activeChatId: -1005778012842,
    activeTab: 'shop',
    shopMode: mode || 'store',
    shopCatalog: catalog || {
      owner_privilege: false,
      is_global_admin: false,
      checkout: { state: 'open' },
      products: [],
    },
    shopCheckoutProduct: product(),
    shopCheckoutKind: 'user',
    shopCheckoutBusy: '',
    shopCheckoutTier: null,
    shopIntakeBusy: false,
    shopIntake: intake,
    shopIntakeError: '',
    shopNotice: '',
    shopNoticeKind: 'info',
    shopLoading: false,
    shopError: '',
    shopSelected: {},
    shopTargets: {},
    shopSetNotice: function (msg, kind) {
      this.shopNotice = String(msg || '');
      this.shopNoticeKind = kind || 'info';
    },
    shopTargetDraft: function () {
      return { request: 'заткнуть u5005 на час' };
    },
    shopPackSize: function () { return null; },
    shopUpdateTarget: methods.shopUpdateTarget,
    shopUsesIntake: methods.shopUsesIntake,
    shopTierOptions: methods.shopTierOptions,
    shopSelectedTier: methods.shopSelectedTier,
    shopTierPriceLabel: methods.shopTierPriceLabel,
    shopIsFree: methods.shopIsFree,
    shopOwnerPrivilege: methods.shopOwnerPrivilege,
    shopCheckoutTierOptions: methods.shopCheckoutTierOptions,
    shopTierIsSelected: methods.shopTierIsSelected,
    shopCheckoutPriceLabel: methods.shopCheckoutPriceLabel,
    shopCheckoutSummaryTier: methods.shopCheckoutSummaryTier,
    shopCheckoutSummaryLabel: methods.shopCheckoutSummaryLabel,
    shopCheckoutFooterNote: methods.shopCheckoutFooterNote,
    shopCheckoutCtaLabel: methods.shopCheckoutCtaLabel,
    shopIntakeCtaLabel: methods.shopIntakeCtaLabel,
    shopIntakeIsFree: methods.shopIntakeIsFree,
    shopIntakeCanConfirm: methods.shopIntakeCanConfirm,
    shopIntakeConfirmBody: methods.shopIntakeConfirmBody,
    shopIntakeStatusMessage: methods.shopIntakeStatusMessage,
    shopIntakePreviewText: methods.shopIntakePreviewText,
    shopIntakeTierViews: methods.shopIntakeTierViews,
    shopIntakeCurrentOption: methods.shopIntakeCurrentOption,
    shopConfirmIntake: methods.shopConfirmIntake,
    shopRefreshIntakePreview: methods.shopRefreshIntakePreview,
    shopStorefrontSubtitle: methods.shopStorefrontSubtitle,
    shopStorefrontPriceLabel: methods.shopStorefrontPriceLabel,
    shopStorefrontPrivilegeLabel: methods.shopStorefrontPrivilegeLabel,
    shopCheckoutBadgeLabel: methods.shopCheckoutBadgeLabel,
    shopCheckoutBadgeTone: methods.shopCheckoutBadgeTone,
    loadShopOrders: async function () {},
  };
}

function priceLabels(c) {
  var p = c.shopCheckoutProduct;
  var tiers = methods.shopCheckoutTierOptions.call(c, p);
  var summary = methods.shopCheckoutSummaryTier.call(c);
  return tiers.map(function (t) { return t.priceLabel; }).concat([
    methods.shopCheckoutPriceLabel.call(c),
    summary ? summary.priceLabel : '',
  ]);
}

// ── F-STAR: preview, tier grid and CTA share one amount + one glyph ──────
{
  const c = ctx(preview('25 ⭐', false));
  const tiers = methods.shopCheckoutTierOptions.call(c, c.shopCheckoutProduct);
  assert.deepStrictEqual(tiers.map(function (t) { return t.priceLabel; }),
    ['25 ★'], 'сетка тарифов показывает 25 ★');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), '25 ★');
  assert.strictEqual(methods.shopCheckoutSummaryTier.call(c).priceLabel,
    '25 ★');
  assert.strictEqual(methods.shopCheckoutCtaLabel.call(c), 'Оплатить 25 ★',
    'CTA использует ту же цену и тот же глиф');
  const text = methods.shopIntakePreviewText.call(c);
  assert.ok(text.indexOf('25 ★') >= 0, 'текст предпросмотра: ' + text);
  assert.ok(text.indexOf('\u2b50') < 0, 'в предпросмотре нет U+2B50');
  priceLabels(c).forEach(function (label) {
    assert.ok(String(label).indexOf('\u2b50') < 0,
      'ни один видимый ценник не содержит U+2B50: ' + label);
  });
  const selector = ctx(preview('25 ⭐️', false));
  assert.strictEqual(methods.shopIntakePreviewText.call(selector)
    .indexOf('25 ★') >= 0, true,
  'условия показывают один глиф и при emoji presentation selector');
}

// ── F-STAR: a free card stays one explicit word, no glyph drift ──────────
{
  const c = ctx(preview('Бесплатно', true));
  assert.deepStrictEqual(
    methods.shopCheckoutTierOptions.call(c, c.shopCheckoutProduct)
      .map(function (t) { return t.priceLabel; }),
    ['Бесплатно']);
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), 'Бесплатно');
  assert.strictEqual(methods.shopCheckoutCtaLabel.call(c),
    'Начать голосование');
  assert.ok(methods.shopIntakePreviewText.call(c).indexOf('\u2b50') < 0);
}

// ── F-STALE: paid stale reason + no-debit survives into the notice ───────
(async function () {
  const reason = 'Цена изменилась. Обновите предпросмотр и подтвердите ' +
    'заново — звёзды не списаны. Изменилось: стоимость.';
  const fresh = preview('35 ⭐', false, 'fp-2').preview;

  const c = ctx(preview('25 ⭐', false, 'fp-1'));
  c.api = async function () {
    return {
      status: 'unavailable', session_id: 'sess-ux',
      message: reason, preview: fresh,
    };
  };
  await methods.shopConfirmIntake.call(c);
  assert.strictEqual(c.shopNotice, reason,
    'показывается конкретная причина сервера, а не generic-текст');
  assert.ok(/звёзды не списаны/.test(c.shopNotice),
    'платное предложение сообщает, что звёзды не списаны');
  assert.strictEqual(c.shopIntake.status, 'preview');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(c), '35 ★',
    'обновлённый предпросмотр показывает новую цену в том же глифе');
  assert.strictEqual(methods.shopCheckoutSummaryTier.call(c).priceLabel,
    '35 ★');

  const refresh = ctx(preview('25 ⭐', false, 'fp-1'));
  refresh.api = async function () {
    return {
      status: 'preview', session_id: 'sess-ux',
      message: reason, preview: fresh,
    };
  };
  assert.strictEqual(
    await methods.shopRefreshIntakePreview.call(refresh), true);
  assert.strictEqual(refresh.shopNotice, reason,
    'refresh показывает конкретную причину сервера');

  const fallback = ctx(preview('25 ⭐', false, 'fp-1'));
  fallback.api = async function () {
    return { status: 'preview', session_id: 'sess-ux', preview: fresh };
  };
  assert.strictEqual(
    await methods.shopRefreshIntakePreview.call(fallback), true);
  assert.ok(/Условия предложения изменились/.test(fallback.shopNotice),
    'generic-текст остаётся только запасным вариантом');
  assert.ok(!/звёзды не списаны/i.test(fallback.shopNotice),
    'generic-текст не выдумывает no-debit, если сервер его не прислал');

  // ── F-STALE: empty-preview refresh keeps the concrete server refusal ────
  const emptyPreview = ctx(preview('25 ⭐', false, 'fp-1'));
  emptyPreview.api = async function (url) {
    if (url === '/api/shop/confirm') {
      return {
        status: 'unavailable', session_id: 'sess-ux',
        message: reason, preview: {},
      };
    }
    return { status: 'preview', session_id: 'sess-ux', preview: fresh };
  };
  await methods.shopConfirmIntake.call(emptyPreview);
  assert.strictEqual(emptyPreview.shopNotice, reason,
    'пустой preview после stale не теряет конкретную причину');
  assert.ok(/звёзды не списаны/.test(emptyPreview.shopNotice));
  assert.strictEqual(emptyPreview.shopIntake.status, 'preview');
  assert.strictEqual(
    methods.shopCheckoutPriceLabel.call(emptyPreview), '35 ★');

  for (const failed of [false, true]) {
    const switched = ctx(preview('25 ⭐', false));
    let resume;
    switched.api = () => new Promise((resolve, reject) => {
      resume = () => failed ? reject(new Error('network')) : resolve(preview('35 ⭐', false));
    });
    const pending = switched.shopRefreshIntakePreview(reason);
    methods.shopOpenProduct.call(switched, { key: 'avatar' });
    resume();
    await pending;
    assert.strictEqual(switched.shopIntake, null, 'late refresh replaced the next card');
    assert.strictEqual(switched.shopNotice, '');
    assert.strictEqual(switched.shopIntakeError, '');
  }

  // ── not_owner / expired / catch states stay honest and non-financial ────
  const freeStart = ctx(preview('Бесплатно', true), {
    owner_privilege: true,
    is_global_admin: false,
    checkout: { state: 'open' },
    products: [],
  });
  freeStart.api = async function () {
    return { status: 'not_owner', message: '' };
  };
  await methods.shopStartIntake.call(freeStart);
  assert.strictEqual(freeStart.shopIntake.message, 'Сеанс не найден.');

  const freeExpired = ctx(preview('Бесплатно', true), {
    owner_privilege: true,
    is_global_admin: false,
    checkout: { state: 'open' },
    products: [],
  });
  freeExpired.api = async function () {
    return { status: 'expired', message: '' };
  };
  await methods.shopStartIntake.call(freeExpired);
  assert.strictEqual(freeExpired.shopIntake.message,
    'Предложение устарело. Опишите действие заново.');

  assert.strictEqual(
    methods.shopIntakeStatusMessage.call(ctx(null), {
      status: 'not_owner' }, true),
    'Сеанс не найден.');
  assert.strictEqual(
    methods.shopIntakeStatusMessage.call(ctx(null), {
      status: 'expired' }, true),
    'Предложение устарело. Опишите действие заново.');

  const paidCatch = ctx(preview('25 ⭐', false));
  paidCatch.api = async function () {
    const err = new Error('request failed');
    err.status = 500;
    err.detail = 'Сервер отклонил подтверждение.';
    throw err;
  };
  await methods.shopConfirmIntake.call(paidCatch);
  assert.strictEqual(paidCatch.shopIntakeError,
    'Сервер отклонил подтверждение.', 'деталь ошибки сервера видна');

  const paidCatchNoDetail = ctx(preview('25 ⭐', false));
  paidCatchNoDetail.api = async function () {
    const err = new Error('request failed');
    err.status = 500;
    throw err;
  };
  await methods.shopConfirmIntake.call(paidCatchNoDetail);
  assert.strictEqual(paidCatchNoDetail.shopIntakeError,
    'Не удалось подтвердить. Звёзды не списаны.',
    'платная ошибка сохраняет no-debit');

  const freeCatch = ctx(preview('Бесплатно', true));
  freeCatch.api = async function () {
    const err = new Error('request failed');
    err.status = 500;
    throw err;
  };
  await methods.shopConfirmIntake.call(freeCatch);
  assert.strictEqual(freeCatch.shopIntakeError,
    'Не удалось подтвердить. Попробуйте ещё раз.');
  assert.ok(!/звёзд|оплат|счёт|счет/i.test(freeCatch.shopIntakeError),
    'бесплатная ошибка не обещает оплату');
})().catch(function (err) {
  console.error(err);
  process.exit(1);
});

// ── F2: owner-free storefront has no Stars/payment promise ───────────────
{
  const owner = ctx(null, {
    owner_privilege: true,
    is_global_admin: false,
    checkout: { state: 'open' },
    products: [],
  });
  assert.strictEqual(methods.shopStorefrontSubtitle.call(owner),
    'Возможности бота');
  assert.strictEqual(methods.shopCheckoutBadgeLabel.call(owner), 'Доступно');
  assert.strictEqual(methods.shopCheckoutBadgeTone.call(owner), 'badge-ok');
  assert.ok(!/Stars|Оплат|звёзд|счёт/i.test(
    methods.shopStorefrontSubtitle.call(owner)
    + ' ' + methods.shopCheckoutBadgeLabel.call(owner)),
  'owner-free витрина не обещает оплату');

  const paidProduct = {
    key: 'personality', pricing_mode: 'fixed', price_xtr: 10,
    price_state: 'configured', price_state_raw: 'configured',
  };
  assert.strictEqual(
    methods.shopStorefrontPriceLabel.call(owner, paidProduct), '10 ★',
    'владельцу карточка показывает реальную цену');
  assert.strictEqual(
    methods.shopStorefrontPrivilegeLabel.call(owner, paidProduct),
    'Для вас бесплатно', 'владельцу показывается компактная привилегия');

  const member = ctx(null, {
    owner_privilege: false,
    checkout: { state: 'open' },
    products: [],
  });
  assert.strictEqual(methods.shopStorefrontSubtitle.call(member),
    'Возможности бота за Telegram Stars');
  assert.strictEqual(methods.shopCheckoutBadgeLabel.call(member),
    'Оплата доступна');
  assert.strictEqual(
    methods.shopStorefrontPriceLabel.call(member, paidProduct), '10 ★',
    'участник видит реальную цену');

  const admin = ctx(null, {
    owner_privilege: true,
    checkout: { state: 'open' },
    products: [],
  }, 'admin');
  assert.strictEqual(methods.shopCheckoutBadgeLabel.call(admin),
    'Оплата доступна', 'админский экран сохраняет своё честное состояние');
}

console.log('SHOP-OFFER-PRESENTATION-UX-OK');
