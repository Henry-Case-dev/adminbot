'use strict';
/* SHOP-CHAT-CONFIG-WEB-01 — JS contract gate for the scoped shop editor.
 *
 * Loads the real web/app.js with a stubbed Vue runtime (same pattern as
 * tests/js/shop_ui_test.js) and checks observable editor behaviour:
 *   * explicit inherit/free/fixed/tiers modes, no fallback to old fixed price
 *     when the last tier is removed;
 *   * stable tier ids, minute/hour/day units, duplicate-duration validation;
 *   * draft bound to the original chat_id, dirty comparison includes it;
 *   * scope epoch + AbortController discard a late previous-chat response;
 *   * save failure keeps the draft and releases the save lock;
 *   * three-way leave prompt (stay/discard/save);
 *   * HTML no longer disables the price field when tiers exist.
 *
 * Run: node tests/js/shop_chat_config_web_test.js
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

function baseCtx(extra) {
  const ctx = {
    shopProductDescription: function () { return 'desc'; },
    shopAdminSourceLabel: methods.shopAdminSourceLabel,
    shopAdminIssueLabel: methods.shopAdminIssueLabel,
    shopAdminModeLabel: methods.shopAdminModeLabel,
    shopAdminTierFromServer: methods.shopAdminTierFromServer,
    shopAdminNextTierId: methods.shopAdminNextTierId,
    shopAdminDraftSnapshot: methods.shopAdminDraftSnapshot,
    shopAdminDraftDirty: methods.shopAdminDraftDirty,
    shopAdminValidateDraft: methods.shopAdminValidateDraft,
    shopAdminBuildSaveBody: methods.shopAdminBuildSaveBody,
    shopAdminCanonicalTiers: methods.shopAdminCanonicalTiers,
    shopAdminTierSeconds: methods.shopAdminTierSeconds,
    shopAdminTierDurationLabel: methods.shopAdminTierDurationLabel,
    shopAdminCloseEditorNow: methods.shopAdminCloseEditorNow,
    shopAdminSaveProduct: methods.shopAdminSaveProduct,
    shopAdminEditorLeaveGuard: methods.shopAdminEditorLeaveGuard,
    shopAdminLeaveSave: methods.shopAdminLeaveSave,
    shopAdminLeaveStay: methods.shopAdminLeaveStay,
    shopAdminLeaveDiscard: methods.shopAdminLeaveDiscard,
    shopAdminAddTier: methods.shopAdminAddTier,
    shopAdminRemoveTier: methods.shopAdminRemoveTier,
    shopAdminMoveTier: methods.shopAdminMoveTier,
    shopAdminChooseMode: methods.shopAdminChooseMode,
    shopAdminSaveErrorMessage: methods.shopAdminSaveErrorMessage,
    shopAdminScopeWritesAvailable: function () { return true; },
    activeChatId: -100,
    activeChatTitleLabel: 'Тестовая',
    scopeEpoch: 4,
    shopAdminEpoch: 3,
    shopAdminDraft: null,
    shopAdminDraftOriginal: '',
    shopAdminNotice: '',
    shopAdminLeavePrompt: null,
    shopAdminSaveAbort: null,
    loadShop: async function () {},
    loadShopAdminOverview: async function () {},
  };
  return Object.assign(ctx, extra || {});
}

function tieredProduct() {
  return {
    key: 'moderation',
    title: 'Управление чатом',
    enabled: true,
    pricing_mode: 'tiers',
    pricing_source: 'chat_action',
    price_label: '250–1000 ★ · 4 тарифа',
    price_xtr: null,
    has_tiers: true,
    tiers_raw_present: true,
    default_duration_seconds: 3600,
    tiers: [
      { duration_seconds: 3600, price_xtr: 250, label: 'Час' },
      { duration_seconds: 21600, price_xtr: 500, label: 'Шесть часов' },
    ],
  };
}

// ── 1. Explicit modes: tiers → remove last → picker, never fixed ─────────
{
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, tieredProduct());
  const draft = ctx.shopAdminDraft;
  assert.strictEqual(draft.pricingMode, 'tiers');
  assert.strictEqual(draft.chatId, -100, 'draft привязан к исходному чату');
  assert.strictEqual(draft.tiers.length, 2);
  assert.notStrictEqual(draft.tiers[0].id, draft.tiers[1].id,
    'у строк тарифов уникальные стабильные id');
  assert.strictEqual(draft.tiers[0].duration_unit, 'hours');
  assert.strictEqual(draft.tiers[1].duration_unit, 'hours');
  const firstTierId = draft.tiers[0].id;
  methods.shopAdminMoveTier.call(ctx, 0, 1);
  assert.strictEqual(draft.tiers[1].id, firstTierId,
    'порядок тарифов меняется без потери строки');
  methods.shopAdminMoveTier.call(ctx, 1, -1);

  methods.shopAdminRemoveTier.call(ctx, 0);
  assert.strictEqual(draft.tiers.length, 1);
  assert.strictEqual(draft.pricingMode, 'tiers',
    'удаление не последнего тарифа не меняет режим');
  methods.shopAdminRemoveTier.call(ctx, 0);
  assert.strictEqual(draft.pricingMode, '',
    'удаление последнего тарифа не активирует старую fixed-цену');
  assert.strictEqual(draft.modePicker, true);
  assert.ok(/Выберите режим/.test(
    methods.shopAdminValidateDraft.call(ctx, draft)),
  'Save заблокирован до выбора нового режима');

  methods.shopAdminChooseMode.call(ctx, 'fixed');
  draft.priceXtr = 0;
  assert.ok(/больше нуля/.test(
    methods.shopAdminValidateDraft.call(ctx, draft)),
  'fixed 0 отклоняется: для бесплатного есть отдельный режим');
  draft.priceXtr = 300;
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, draft), '');
  let body = methods.shopAdminBuildSaveBody.call(ctx, draft);
  assert.strictEqual(body.mode, 'set');
  assert.strictEqual(body.pricing.mode, 'fixed');
  assert.strictEqual(body.pricing.price_xtr, 300);
  assert.strictEqual(body.price_xtr, 300,
    'переходный legacy-контракт получает ту же цену');
  assert.strictEqual(body.tiers, null);

  methods.shopAdminChooseMode.call(ctx, 'tiers');
  methods.shopAdminAddTier.call(ctx, draft);
  assert.strictEqual(draft.pricingMode, 'tiers');
  assert.strictEqual(draft.tiers.length, 1);
  draft.tiers[0].duration_value = 90;
  draft.tiers[0].duration_unit = 'minutes';
  draft.tiers[0].price_xtr = 25;
  assert.strictEqual(methods.shopAdminTierSeconds.call(ctx, draft.tiers[0]),
    5400, 'минуты конвертируются в канонические секунды');
  body = methods.shopAdminBuildSaveBody.call(ctx, draft);
  assert.strictEqual(body.pricing.mode, 'tiers');
  assert.strictEqual(body.pricing.tiers[0].duration_seconds, 5400);
  assert.strictEqual(body.price_xtr, undefined,
    'в режиме tiers фиксированная цена не отправляется');

  draft.tiers.push({
    id: 'dup', duration_value: 90, duration_unit: 'minutes',
    price_xtr: 30, label: 'Дубль',
  });
  assert.ok(/одинаковый срок/.test(
    methods.shopAdminValidateDraft.call(ctx, draft)),
  'дубликат duration_seconds — ошибка');
}

// ── 2. Legacy mode is not guessed; explicit free/inherit are honest ─────
{
  const ctx = baseCtx();
  ctx.activeChatId = null;
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'task', title: 'Поручение', enabled: true,
    price_state_raw: 'paid', price_xtr_raw: 25, tiers_raw_present: false,
    tiers: [], default_duration_seconds: 0,
  });
  const legacy = ctx.shopAdminDraft;
  assert.strictEqual(legacy.pricingMode, '',
    'legacy payload требует явного режима');
  assert.strictEqual(legacy.priceXtr, 25,
    'сохранённая цена доступна для выбора fixed');
  assert.strictEqual(legacy.tiersSupported, false,
    'товар без duration-механики не навязывает тарифы');
  methods.shopAdminChooseMode.call(ctx, 'inherit');
  assert.strictEqual(legacy.pricingMode, '',
    'inherit недоступен в глобальной области');
  methods.shopAdminChooseMode.call(ctx, 'free');
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, legacy), '');
  const body = methods.shopAdminBuildSaveBody.call(ctx, legacy);
  assert.strictEqual(body.pricing.mode, 'free');
  assert.strictEqual(body.price_xtr, 0);
  assert.strictEqual(body.tiers, null);

  const chatCtx = baseCtx();
  methods.shopAdminOpenEditor.call(chatCtx, {
    key: 'personality', title: 'Личность', enabled: true,
    pricing_mode: 'inherit', pricing_source: 'global_product',
    price_label: 'Наследует: 10–50 ★', default_duration_seconds: 3600,
    tiers: [],
  });
  assert.strictEqual(chatCtx.shopAdminDraft.pricingMode, 'inherit');
  assert.ok(/Наследует/.test(
    methods.shopAdminPriceStateLabel.call(chatCtx,
      { pricing_mode: 'inherit', pricing_source: 'global_product' })),
  'наследование прозрачно в таблице');
}

// ── 3. Dirty draft includes chat_id ─────────────────────────────────────
{
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'task', title: 'Поручение', enabled: true,
    pricing_mode: 'free', price_state_raw: 'zero', price_xtr_raw: 0,
    default_duration_seconds: 0, tiers: [],
  });
  const draft = ctx.shopAdminDraft;
  assert.strictEqual(methods.shopAdminDraftDirty.call(ctx), false);
  draft.chatId = 999;
  assert.strictEqual(methods.shopAdminDraftDirty.call(ctx), true,
    'смена chatId делает draft грязным');
  draft.chatId = -100;
  draft.priceXtr = '123';
  assert.strictEqual(methods.shopAdminDraftDirty.call(ctx), true);
}

// ── 4. Scope epoch + abort: a late previous-chat response is discarded ──
const pEpochRace = (async function epochRace() {
  const calls = [];
  function deferred() {
    let resolve;
    let reject;
    const promise = new Promise(function (res, rej) {
      resolve = res;
      reject = rej;
    });
    return { promise, resolve, reject };
  }
  const ctx = {
    isGlobalAdmin: true,
    activeChatId: 111,
    shopAdminEpoch: 0,
    shopAdminLoading: false,
    shopAdminError: '',
    shopAdminTab: 'products',
    shopAdminOverview: null,
    shopAdminVotingDraft: null,
    api: function (path, opts) {
      const d = deferred();
      calls.push({ path, opts, d });
      return d.promise;
    },
  };
  const first = methods.loadShopAdminOverview.call(ctx);
  ctx.activeChatId = 222;
  const second = methods.loadShopAdminOverview.call(ctx);
  assert.strictEqual(calls.length, 2, 'новый запрос не блокируется старым');
  assert.strictEqual(calls[0].opts.chatId, 111);
  assert.strictEqual(calls[1].opts.chatId, 222);
  assert.strictEqual(calls[0].opts.signal.aborted, true,
    'предыдущий запрос отменяется AbortController');
  calls[1].d.resolve({ products: [{ key: 'new' }] });
  await second;
  calls[0].d.resolve({ products: [{ key: 'old' }] });
  await first;
  assert.strictEqual(ctx.shopAdminOverview.products[0].key, 'new',
    'поздний ответ предыдущего чата отброшен');
  assert.strictEqual(ctx.shopAdminLoading, false,
    'после гонки не остаётся зависший loading');
})();

// ── 5. Save failure keeps draft and releases lock; retry works ──────────
const pSaveRecovery = (async function saveRecovery() {
  const bodies = [];
  let shouldFail = true;
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'task', title: 'Поручение', enabled: true,
    pricing_mode: 'fixed', price_xtr: 10,
    default_duration_seconds: 0, tiers: [],
  });
  const draft = ctx.shopAdminDraft;
  draft.priceXtr = 42;
  assert.strictEqual(methods.shopAdminDraftDirty.call(ctx), true);
  ctx.api = async function (path, opts) {
    bodies.push({ path, opts });
    if (shouldFail) {
      const err = new Error('database down');
      err.status = 503;
      throw err;
    }
    return { ok: true };
  };
  const first = await methods.shopAdminSaveProduct.call(ctx);
  assert.strictEqual(first, false);
  assert.strictEqual(ctx.shopAdminDraft, draft,
    'при ошибке draft не теряется');
  assert.strictEqual(draft.saving, false, 'save-lock снят в finally');
  assert.ok(/Черновик сохранён/.test(draft.error));
  assert.strictEqual(bodies.length, 1);
  assert.strictEqual(bodies[0].opts.chatId, -100,
    'сохранение адресовано исходному chat_id, а не текущему заголовку');
  const body = JSON.parse(bodies[0].opts.body);
  assert.strictEqual(body.pricing.mode, 'fixed');
  assert.strictEqual(body.pricing.price_xtr, 42);
  assert.strictEqual(body.expected_updated_at, null);

  shouldFail = false;
  const second = await methods.shopAdminSaveProduct.call(ctx);
  assert.strictEqual(second, true, 'повторное сохранение после ошибки');
  assert.strictEqual(ctx.shopAdminDraft, null);
  assert.ok(/сохранены/i.test(ctx.shopAdminNotice));
})();

// ── 6. Three-way leave prompt ───────────────────────────────────────────
{
  const ctx = baseCtx();
  const switched = [];
  ctx.setActiveChat = function (id) { switched.push(id); };
  methods.shopAdminOpenEditor.call(ctx, tieredProduct());
  methods.shopAdminChooseMode.call(ctx, 'fixed');
  ctx.shopAdminDraft.priceXtr = 300;
  assert.strictEqual(
    methods.shopAdminEditorLeaveGuard.call(ctx, 222), false);
  assert.strictEqual(ctx.shopAdminLeavePrompt.kind, 'switch');
  assert.strictEqual(ctx.shopAdminLeavePrompt.nextChatId, 222);
  methods.shopAdminLeaveStay.call(ctx);
  assert.strictEqual(ctx.shopAdminLeavePrompt, null);
  assert.strictEqual(ctx.shopAdminDraft !== null, true,
    '«Остаться» сохраняет draft');
  assert.strictEqual(
    methods.shopAdminEditorLeaveGuard.call(ctx, 222), false);
  methods.shopAdminLeaveDiscard.call(ctx);
  assert.strictEqual(ctx.shopAdminDraft, null,
    '«Отменить правки» очищает draft');
  assert.deepStrictEqual(switched, [222],
    '«Отменить правки» затем переключает область');
}

// ── 7. Save-on-switch and timeout messages ──────────────────────────────
const pSaveOnSwitch = (async function saveOnSwitch() {
  const ctx = baseCtx();
  const switched = [];
  ctx.setActiveChat = function (id) { switched.push(id); };
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'task', title: 'Поручение', enabled: true,
    pricing_mode: 'fixed', price_xtr: 10,
    default_duration_seconds: 0, tiers: [],
  });
  ctx.shopAdminDraft.priceXtr = 11;
  ctx.api = async function () { return { ok: true }; };
  methods.shopAdminEditorLeaveGuard.call(ctx, 333);
  await methods.shopAdminLeaveSave.call(ctx);
  assert.strictEqual(ctx.shopAdminDraft, null);
  assert.deepStrictEqual(switched, [333],
    '«Сохранить» пишет в старый chatId и затем переключает');

  assert.ok(/не ответил вовремя/.test(
    methods.shopAdminSaveErrorMessage.call({}, {
      aborted: true, timeout: true,
    })));
  assert.ok(/изменились в другом окне/.test(
    methods.shopAdminSaveErrorMessage.call({}, { status: 409 })));
  assert.ok(/Черновик сохранён/.test(
    methods.shopAdminSaveErrorMessage.call({}, { status: 500 })));
})();

// ── 8. API timeout/abort is typed, not a fake network error ─────────────
const pApiTimeout = (async function apiTimeout() {
  global.fetch = function (path, init) {
    return new Promise(function (resolve, reject) {
      if (init && init.signal) {
        init.signal.addEventListener('abort', function () {
          const err = new Error('aborted');
          err.name = 'AbortError';
          reject(err);
        });
      }
    });
  };
  const apiCtx = {
    authLocked: false,
    hasInitData: function () { return true; },
    activeChatId: null,
    initDataCause: function () { return ''; },
    accessErrorHint: function () { return ''; },
    toast: function () {},
    authError: '',
  };
  let caught = null;
  try {
    await methods.api.call(apiCtx, '/api/test', { timeoutMs: 5 });
  } catch (e) {
    caught = e;
  }
  assert.ok(caught && caught.aborted === true,
    'abort не маскируется под network');
  assert.ok(caught && caught.timeout === true,
    'timeout различим для сообщения пользователю');
})();

// ── 9. Display uses server labels, no internal NULL/MISSING/CONFIGURED ──
{
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'tiers', price_label: 'от 250 ★',
    tiers: [{ duration_seconds: 60, price_xtr: 250 }],
  }), 'от 250 ★', 'витрина берёт серверную метку, а не считает min');
  assert.ok(!/NULL|MISSING|CONFIGURED/.test(
    methods.shopAdminPriceStateLabel.call({
      shopAdminSourceLabel: methods.shopAdminSourceLabel,
      shopAdminIssueLabel: methods.shopAdminIssueLabel,
    }, {
      pricing_mode: 'fixed', price_state: 'configured',
      price_state_raw: 'paid', price_xtr_raw: 25, has_tiers: false,
    })), 'UI не печатает внутренние состояния');
}

// ── 10. HTML contract: no disabled price field, stable rows, mode picker ─
{
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(!html.includes(':disabled="shopAdminDraft.tiers.length > 0"'),
    'поле цены больше не disabled при тарифах');
  assert.ok(!html.includes('duration_hours'),
    'редактор не привязан к часам — есть единицы измерения');
  assert.ok(html.includes(':key="t.id"'),
    'строки тарифов используют стабильный id');
  assert.ok(html.includes('data-shop-admin-mode="inherit"'));
  assert.ok(html.includes('data-shop-admin-mode="free"'));
  assert.ok(html.includes('data-shop-admin-mode="fixed"'));
  assert.ok(html.includes('data-shop-admin-mode="tiers"'));
  assert.ok(html.includes('data-shop-admin-mode-picker'));
  assert.ok(html.includes('data-shop-admin-leave'));
  assert.ok(html.includes('data-shop-admin-save'));
  assert.ok(html.includes('data-shop-admin-enabled-mode'));
  assert.ok(html.includes('shopAdminDraft.priceXtr'),
    'fixed-поле привязано к новому draft.priceXtr');
}

Promise.all([
  pEpochRace, pSaveRecovery, pSaveOnSwitch, pApiTimeout,
]).then(function () {
  console.log('SHOP-CHAT-CONFIG-WEB-OK');
}).catch(function (err) {
  console.error(err);
  process.exit(1);
});
