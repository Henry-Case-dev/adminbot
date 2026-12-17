'use strict';
/* MODERATION-PREVIEW-SELECTOR-01 — UI contract for the owner moderation
 * editor and the single moderation price grid:
 *   * no standalone bottom preview (selector/button/technical note);
 *   * the effective preview is inline under the matching "Бесплатно до…"
 *     long action and is invalidated when the editable conditions change;
 *   * the server response (not JS) is the only price source;
 *   * one shared grid is read from moderation.shared_tiers by every consumer;
 *   * a stale server "Цена не настроена" never outlives the draft value.
 *
 * Run: node tests/js/moderation_preview_selector_test.js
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
  value: { clipboard: { writeText: async function () {} } },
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

require(path.join(__dirname, '..', '..', 'web', 'app.js'));
assert(captured, 'Vue.createApp был вызван');
const methods = captured.methods;

function previewCtx(api) {
  const ctx = {
    shopAdminDraft: {
      chatId: -100,
      tiers: [
        { id: 'h1', name: 'Час', duration_value: 1, duration_unit: 'hours',
          price_xtr: 100, enabled: true, order: 0 },
        { id: 'd1', name: 'Сутки', duration_value: 1, duration_unit: 'days',
          price_xtr: 500, enabled: true, order: 1 },
      ],
      longActions: [
        { key: 'mute', title: 'Мут', mode: 'free_upto',
          free_upto_value: 1, free_upto_unit: 'days',
          previewOpen: false, previewLoading: false, previewData: null,
          previewError: '', previewSignature: '', _previewSeq: 0 },
        { key: 'temp_ban', title: 'Бан', mode: 'tiers',
          free_upto_value: '', free_upto_unit: 'hours',
          previewOpen: false, previewLoading: false, previewData: null,
          previewError: '', previewSignature: '', _previewSeq: 0 },
      ],
    },
    api: api,
    shopAdminCanonicalTiers: methods.shopAdminCanonicalTiers,
    shopAdminFreeUptoSeconds: methods.shopAdminFreeUptoSeconds,
    shopAdminPreviewSignature: methods.shopAdminPreviewSignature,
    shopAdminLoadActionPreview: methods.shopAdminLoadActionPreview,
    shopAdminPreviewToggled: methods.shopAdminPreviewToggled,
    shopAdminPreviewsChanged: methods.shopAdminPreviewsChanged,
    shopAdminPreviewIssue: methods.shopAdminPreviewIssue,
    shopAdminPreviewIssueText: methods.shopAdminPreviewIssueText,
    shopAdminPreviewErrorMessage: methods.shopAdminPreviewErrorMessage,
    shopAdminPreviewTierPrice: methods.shopAdminPreviewTierPrice,
    shopAdminPreviewTierDuration: methods.shopAdminPreviewTierDuration,
    shopAdminDurationText: methods.shopAdminDurationText,
    shopAdminSchedulePreviewRefresh: function () { this.scheduled = true; },
    shopAdminTierSeconds: methods.shopAdminTierSeconds,
    shopAdminTierUnitLabel: methods.shopAdminTierUnitLabel,
  };
  return ctx;
}

const previewApi = (async function inlinePreview() {
  const calls = [];
  const response = {
    ok: true,
    action: { key: 'mute', pricing_mode: 'free_upto',
              price_state: 'configured', pricing_issue: null },
    shared_tiers: [
      { tier_id: 'h1', name: 'Час', duration_seconds: 3600,
        price_xtr: 100, effective_price_xtr: 0, effective_free: true,
        available: true },
      { tier_id: 'd1', name: 'Сутки', duration_seconds: 86400,
        price_xtr: 500, effective_price_xtr: 0, effective_free: true,
        available: true },
      { tier_id: 'w1', name: 'Неделя', duration_seconds: 604800,
        price_xtr: 1000, effective_price_xtr: 1000, effective_free: false,
        available: true },
    ],
  };
  const ctx = previewCtx(async function (url, opts) {
    calls.push({ url: url, opts: opts });
    return response;
  });
  const row = ctx.shopAdminDraft.longActions[0];
  await methods.shopAdminPreviewToggled.call(
    ctx, row, { target: { open: true } });
  assert.strictEqual(calls.length, 1, 'preview requests the real server');
  assert.strictEqual(calls[0].url,
    '/api/shop/admin/moderation/effective-preview');
  const body = JSON.parse(calls[0].opts.body);
  assert.strictEqual(body.action_key, 'mute');
  assert.strictEqual(body.mode, 'free_upto');
  assert.strictEqual(body.free_upto_seconds, 86400,
    'the edited free window is sent, not a preset');
  assert.strictEqual(body.tiers.length, 2,
    'the editable grid is part of the request');
  assert.strictEqual(row.previewOpen, true);
  assert.strictEqual(row.previewLoading, false);
  assert.strictEqual(row.previewData, response);
  assert.strictEqual(
    methods.shopAdminPreviewTierPrice.call(ctx, response.shared_tiers[0]),
    'Бесплатно', 'server effective free is shown as free');
  assert.strictEqual(
    methods.shopAdminPreviewTierPrice.call(ctx, response.shared_tiers[2]),
    '1000 ★', 'server effective paid value is shown as is');

  // A changed editable condition hides the old value immediately and marks
  // the open preview for a fresh server calculation.
  ctx.shopAdminDraft.tiers[1].price_xtr = 700;
  methods.shopAdminPreviewsChanged.call(ctx, ctx.shopAdminDraft);
  assert.strictEqual(row.previewData, null,
    'old prices are never shown as the current result');
  assert.strictEqual(row.previewSignature, '');
  assert.strictEqual(ctx.scheduled, true, 'an open preview is recalculated');
  assert.strictEqual(row.previewOpen, true, 'the block stays open');

  const sigBefore = methods.shopAdminPreviewSignature.call(
    ctx, ctx.shopAdminDraft);
  ctx.shopAdminDraft.longActions[0].free_upto_value = 6;
  const sigAfter = methods.shopAdminPreviewSignature.call(
    ctx, ctx.shopAdminDraft);
  assert.notStrictEqual(sigBefore, sigAfter,
    'the free window is part of the preview identity');

  // The same API response is understood honestly when the action cannot use
  // free_upto yet (no fake "free" table).
  assert.strictEqual(methods.shopAdminPreviewIssue.call(ctx, {
    action: { pricing_issue: 'free_upto_unsupported' },
    shared_tiers: [],
  }), 'Бесплатный срок недоступен для этого действия.');
  assert.strictEqual(methods.shopAdminPreviewIssue.call(ctx, {
    action: { pricing_issue: null, price_state: 'invalid' },
    shared_tiers: [],
  }), 'Не удалось рассчитать цены.');
})();

const sharedGrid = (function oneSharedGrid() {
  const product = {
    key: 'moderation', pricing_mode: 'free', price_state: 'configured',
    price_xtr: 0, has_tiers: false,
    tiers: [],
    moderation: {
      shared_tiers: [
        { id: 'h1', name: 'Час', duration_seconds: 3600, price_xtr: 100,
          effective_price_xtr: 100, enabled: true, available: true },
        { id: 'w1', name: 'Неделя', duration_seconds: 604800,
          price_xtr: 1000, effective_price_xtr: 1000, enabled: true,
          available: true },
      ],
    },
  };
  const views = methods.shopTiers.call({}, product);
  assert.strictEqual(views.length, 2,
    'storefront reads the same shared moderation grid in the admin model');
  // SHOP-CONFIG-SIMPLIFICATION-01: an explicit free mode is rendered as a
  // simple «Бесплатно» and saved tariffs are temporarily not applied.
  assert.deepStrictEqual(
    methods.shopStorefrontTiers.call({ shopTiers: methods.shopTiers },
      product).map(function (t) { return t.name; }),
    []);
  assert.strictEqual(
    methods.shopStorefrontPriceLabel.call({}, product), 'Бесплатно');
  const resolved = methods.shopPriceLabel.call({}, product, views[0]);
  assert.strictEqual(resolved, 'Бесплатно');
  assert.strictEqual(
    methods.shopAdminPriceLabel.call({}, product), 'Бесплатно');
  const emptyGrid = Object.assign({}, product, {
    moderation: { shared_tiers: [] },
  });
  assert.strictEqual(
    methods.shopStorefrontPriceLabel.call({}, emptyGrid), 'Бесплатно',
    'free mode does not require any saved tariff grid');
  return true;
})();

const oneShotState = (function serverStateVsDraft() {
  const row = {
    key: 'unban', needs_action_price: true,
    price_state: 'invalid', price_xtr: '',
  };
  assert.strictEqual(
    methods.shopAdminOneShotMissingPrice.call({}, row), true,
    'an empty invalid server price is a current warning');
  row.price_xtr = 0;
  assert.strictEqual(
    methods.shopAdminOneShotMissingPrice.call({}, row), false,
    'typed 0 hides the stale "not configured" text');
  row.price_xtr = 300;
  assert.strictEqual(
    methods.shopAdminOneShotMissingPrice.call({}, row), false,
    'typed 300 hides the stale "not configured" text');
  row.price_xtr = '';
  row.price_state = 'configured';
  assert.strictEqual(
    methods.shopAdminOneShotMissingPrice.call({}, row), false,
    'a configured server row with a cleared field is free, not invalid');
  return true;
})();

const htmlContract = (function markup() {
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(!html.includes('data-shop-admin-effective-preview'),
    'the standalone bottom preview block is gone');
  assert.ok(!html.includes('data-shop-admin-preview-action'),
    'no moderation action selector for preview');
  assert.ok(!html.includes('data-shop-admin-preview-toggle'),
    'no "Показать цены" button');
  assert.ok(!html.includes('Показать цены'));
  assert.ok(!html.includes('Предпросмотр эффективных цен'));
  assert.ok(!html.includes('— срок') && !html.includes('— разово'),
    'no technical preview suffixes');
  assert.ok(html.includes('data-shop-admin-action-preview'),
    'the preview lives next to a long action');
  assert.ok(html.includes('<summary>Цены для участников</summary>'),
    'compact expandable participant-price block');
  assert.ok(html.includes('shopAdminPreviewToggled'));
  assert.ok(html.includes('shopAdminPreviewTierPrice'));
  assert.ok(html.includes('shopAdminPreviewTierDuration'),
    'the inline preview renders the deduplicated duration label');
  assert.ok(!html.includes('data-shop-admin-one-shot-missing'),
    'empty/zero one-shot price is valid free, never a missing-price warning');
  assert.ok(html.includes('Пустая цена или 0 — бесплатно.'));
  assert.ok(html.includes('Если выключено, администраторов нельзя модерировать через бота.'));
  assert.ok(html.includes('shop-os-row'),
    'one-shot rows use the compact availability/name/price line');
  assert.ok(html.includes('data-shop-admin-tariffs-summary')
    && html.includes('>Длительные действия</div>')
    && html.includes('>Разовые действия</div>')
    && html.includes('>Полномочия</div>'),
    'four full-width titled sections');
  assert.ok(html.includes('data-shop-admin-long-actions')
    && html.includes('class="shop-field"'),
    'moderation sections stack vertically');
  return true;
})();

const previewRace = (async function stalePreview() {
  let resolveFirst;
  const first = new Promise(function (resolve) { resolveFirst = resolve; });
  const calls = [];
  const ctx = previewCtx(async function (url, opts) {
    calls.push(JSON.parse(opts.body));
    if (calls.length === 1) return first;
    return { ok: true, action: { pricing_issue: null, price_state: 'configured' },
             shared_tiers: [{ tier_id: 'w1', name: 'Неделя', duration_seconds: 604800,
                              effective_price_xtr: 777, available: true }] };
  });
  const row = ctx.shopAdminDraft.longActions[0];
  row.previewOpen = true;
  const pending = methods.shopAdminLoadActionPreview.call(ctx, row);
  // Parameters change before the first response arrives.
  ctx.shopAdminDraft.tiers[1].price_xtr = 777;
  methods.shopAdminPreviewsChanged.call(ctx, ctx.shopAdminDraft);
  resolveFirst({ ok: true, action: { pricing_issue: null, price_state: 'configured' },
                 shared_tiers: [{ tier_id: 'w1', name: 'Неделя',
                                  duration_seconds: 604800,
                                  effective_price_xtr: 1000, available: true }] });
  await pending;
  assert.strictEqual(row.previewData, null,
    'a response for superseded conditions is discarded');
  assert.strictEqual(row.previewLoading, false);
  // A non-free-upto row never requests the free-upto preview.
  const callsBefore = calls.length;
  await methods.shopAdminLoadActionPreview.call(
    ctx, ctx.shopAdminDraft.longActions[1]);
  assert.strictEqual(calls.length, callsBefore,
    'the preview belongs only to the free-upto action');
})();

const previewErrors = (async function humanErrors() {
  const connectionText =
    'Не удалось получить цены. Проверьте соединение и повторите.';
  const tiersText =
    'Проверьте тарифы: сохранённые значения некорректны.';
  async function errorText(err) {
    const ctx = previewCtx(async function () { throw err; });
    const row = ctx.shopAdminDraft.longActions[0];
    row.previewOpen = true;
    await methods.shopAdminLoadActionPreview.call(ctx, row);
    return row.previewError;
  }
  assert.strictEqual(await errorText({ status: 0, message: 'network' }),
    connectionText, 'a network failure is not printed as "network"');
  assert.strictEqual(await errorText({
    status: 0, message: 'timeout', aborted: true, timeout: true,
  }), connectionText, 'a timeout is not printed as "timeout"');
  assert.strictEqual(await errorText({
    status: 422,
    message: { code: 'tier_invalid', field: 'tiers', message: 'raw' },
  }), tiersText, 'a 422 object detail is not printed as [object Object]');
  assert.strictEqual(await errorText({
    status: 422, message: { code: 'invalid_tiers' },
  }), tiersText, 'the invalid_tiers code maps to the same owner text');
  assert.strictEqual(await errorText({
    status: 422, message: { code: 'free_upto_missing' },
  }), 'Укажите бесплатный срок больше нуля.');
  assert.strictEqual(await errorText({ status: 500, message: 'HTTP 500' }),
    'Не удалось рассчитать цены.', 'an unknown failure keeps generic text');
})();

const previewDisabledTier = (async function disabledTier() {
  const ctx = previewCtx(async function () { throw new Error('no fetch'); });
  const base = {
    tier_id: 'w1', name: 'Неделя', duration_seconds: 604800,
    price_xtr: 1000, effective_price_xtr: 0, effective_free: true,
  };
  assert.strictEqual(methods.shopAdminPreviewTierPrice.call(ctx,
    Object.assign({}, base, { enabled: false, available: true })),
  'недоступно',
  'a disabled tier with a free effective price is not shown as free');
  assert.strictEqual(methods.shopAdminPreviewTierPrice.call(ctx,
    Object.assign({}, base, { enabled: true, available: true,
      selectable: false })),
  'недоступно', 'the storefront selectable=false criterion is honored');
  assert.strictEqual(methods.shopAdminPreviewTierPrice.call(ctx,
    Object.assign({}, base, { enabled: true, available: true,
      selectable: true })),
  'Бесплатно', 'an offered tier still shows the server free price');
})();

const previewIndefinite = (async function indefiniteOnce() {
  const ctx = previewCtx(async function () { throw new Error('no fetch'); });
  assert.strictEqual(methods.shopAdminPreviewTierDuration.call(ctx,
    { name: 'Бессрочно' }), '',
  'a tier named "Бессрочно" does not repeat the term');
  assert.strictEqual(methods.shopAdminPreviewTierDuration.call(ctx,
    { name: 'бессрочно' }), '', 'the duplicate check ignores case');
  assert.strictEqual(methods.shopAdminPreviewTierDuration.call(ctx,
    { name: 'Бессрочный доступ' }), 'бессрочно',
  'a differently named indefinite tier keeps the term');
  assert.strictEqual(methods.shopAdminPreviewTierDuration.call(ctx,
    { name: 'Сутки', duration_seconds: 86400 }), '1 дн',
  'a finite tier shows its duration');
})();

Promise.all([previewApi, previewRace, previewErrors, previewDisabledTier,
  previewIndefinite]).then(function () {
  assert.ok(sharedGrid, 'shared-grid checks ran');
  assert.ok(oneShotState, 'one-shot state checks ran');
  assert.ok(htmlContract, 'HTML checks ran');
  console.log('MODERATION-PREVIEW-SELECTOR-OK');
}).catch(function (err) {
  console.error(err);
  process.exit(1);
});
