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
    shopAdminDraftPreviewLabel: methods.shopAdminDraftPreviewLabel,
    shopAdminValidationMessage: methods.shopAdminValidationMessage,
    shopAdminValidateDraft: methods.shopAdminValidateDraft,
    shopAdminBuildSaveBody: methods.shopAdminBuildSaveBody,
    shopAdminCanonicalTiers: methods.shopAdminCanonicalTiers,
    shopAdminTierSeconds: methods.shopAdminTierSeconds,
    shopAdminTierDurationLabel: methods.shopAdminTierDurationLabel,
    shopAdminTierUnitLabel: methods.shopAdminTierUnitLabel,
    shopAdminCloseEditorNow: methods.shopAdminCloseEditorNow,
    shopAdminSaveProduct: methods.shopAdminSaveProduct,
    shopAdminEditorLeaveGuard: methods.shopAdminEditorLeaveGuard,
    shopAdminLeaveSave: methods.shopAdminLeaveSave,
    shopAdminLeaveStay: methods.shopAdminLeaveStay,
    shopAdminLeaveDiscard: methods.shopAdminLeaveDiscard,
    shopAdminAddTier: methods.shopAdminAddTier,
    shopAdminRemoveTier: methods.shopAdminRemoveTier,
    shopAdminMoveTier: methods.shopAdminMoveTier,
    shopAdminVotingScopeAvailable: methods.shopAdminVotingScopeAvailable,
    shopAdminVotingScopeNotice: methods.shopAdminVotingScopeNotice,
    shopAdminVotingSnapshot: methods.shopAdminVotingSnapshot,
    shopAdminVotingDirty: methods.shopAdminVotingDirty,
    shopAdminVotingLeaveGuard: methods.shopAdminVotingLeaveGuard,
    shopAdminSaveVoting: methods.shopAdminSaveVoting,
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
    shopAdminVotingDraft: null,
    shopAdminVotingDraftOriginal: '',
    shopAdminVotingError: '',
    shopAdminVotingBusy: false,
    shopAdminOverview: null,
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
  draft.tiers[0].price_xtr = '';
  assert.ok(/Укажите цену тарифа/.test(
    methods.shopAdminValidateDraft.call(ctx, draft)),
  'B2 RED: пустая цена тарифа — ошибка, а не бесплатно');
  const emptyCanon = methods.shopAdminCanonicalTiers.call(ctx, draft);
  assert.strictEqual(emptyCanon[0].price_xtr, null,
    'B2: пустая строка не превращается в price_xtr=0');
  assert.notStrictEqual(emptyCanon[0].price_xtr, 0,
    'B2: пустой ввод не публикует free-тариф');
  const emptyPreview = methods.shopAdminDraftPreviewLabel.call(ctx);
  assert.ok(/укажите цену/i.test(emptyPreview),
    'R2 RED: preview пустой цены объясняет отсутствие цены');
  assert.ok(!/бесплатно/i.test(emptyPreview),
    'R2: preview не показывает пустую цену как бесплатную');
  const emptySnapshot = JSON.parse(
    methods.shopAdminDraftSnapshot.call(ctx, draft));
  assert.strictEqual(emptySnapshot.tiers[0].price_xtr, '',
    'R2 RED: snapshot сохраняет пустоту, а не превращает в 0');
  assert.notStrictEqual(emptySnapshot.tiers[0].price_xtr, 0);
  assert.ok(/Укажите цену тарифа/.test(
    methods.shopAdminValidationMessage.call(ctx)),
  'R2: причина disabled Save доступна для inline-показа');
  draft.tiers[0].price_xtr = 0;
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, draft), '',
    'явный 0 в тарифе допустим как бесплатный вариант');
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
  chatCtx.shopAdminDraft.expectedUpdatedAt = 'chat-updated-1';
  chatCtx.shopAdminDraft.expectedConfigRevision = 'config-rev-1';
  const inheritBody = methods.shopAdminBuildSaveBody.call(
    chatCtx, chatCtx.shopAdminDraft);
  assert.strictEqual(inheritBody.mode, 'inherit');
  assert.strictEqual(inheritBody.pricing, undefined,
    'B-contract: inherit не отправляет pricing.mode=inherit');
  assert.strictEqual(inheritBody.price_xtr, undefined);
  assert.strictEqual(inheritBody.tiers, undefined);
  assert.strictEqual(inheritBody.expected_updated_at, 'chat-updated-1',
    'chat CAS использует scope.updated_at');
  assert.strictEqual(inheritBody.expected_config_revision, undefined,
    'chat-запись не подмешивает global revision');
  const globalInheritCtx = baseCtx();
  globalInheritCtx.activeChatId = null;
  const globalBody = methods.shopAdminBuildSaveBody.call(globalInheritCtx, {
    key: 'personality', chatId: null, pricingMode: 'free', enabledMode: 'on',
    expectedUpdatedAt: 'chat-updated-1',
    expectedConfigRevision: 'config-rev-1', priceXtr: '', tiers: [],
  });
  assert.strictEqual(globalBody.expected_config_revision, 'config-rev-1',
    'global-запись использует config revision');
  assert.strictEqual(globalBody.expected_updated_at, undefined);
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
    shopAdminVotingDraftOriginal: '',
    shopAdminVotingError: '',
    shopAdminVotingScopeAvailable: methods.shopAdminVotingScopeAvailable,
    shopAdminVotingDirty: function () { return false; },
    shopAdminVotingSnapshot: methods.shopAdminVotingSnapshot,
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
  assert.strictEqual(body.expected_updated_at, undefined);
  assert.strictEqual(body.expected_config_revision, undefined);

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
    pricing_mode: 'tiers', storefront_price_label: 'от 250 ★',
    price_label: '250–1000 ★ · 4 тарифа',
    tiers: [{ duration_seconds: 60, price_xtr: 250 }],
  }), 'от 250 ★', 'витрина берёт storefront_price_label сервера');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'tiers',
    tiers: [{ duration_seconds: 60, price_xtr: 250 }],
  }), 'Тарифы', 'B4 RED: без серверной метки нет вычисленной «от N ★»');
  assert.notStrictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'tiers',
    tiers: [{ duration_seconds: 60, price_xtr: 250 }],
  }), 'от 250 ★', 'B4: фронт не считает минимум тарифов');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    has_tiers: true,
    tiers: [{ duration_seconds: 3600, price_xtr: 10 }],
  }), 'Тарифы', 'legacy-тарифы без метки — нейтральное состояние');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    price_xtr: 25,
  }), '—', 'R3 RED: legacy price_xtr без mode/label не показывается');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'inherit', price_xtr: 25,
  }), '—', 'R3: inherit без серверного label не показывает сырую цену');
  assert.notStrictEqual(methods.shopStorefrontPriceLabel.call({}, {
    price_xtr: 25,
  }), '25 ★', 'R3: глобальная/сырая цена не выдаётся за chat-цену');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: 25,
  }), '25 ★', 'явный fixed — серверная эффективная цена');
  const invalidFixed = {
    pricing_mode: 'fixed', price_xtr: 0, pricing_issue: 'invalid_price',
  };
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, invalidFixed),
    'Недоступно', 'R2/R3a RED: invalid fixed 0 не free на витрине');
  assert.strictEqual(methods.shopAdminPriceLabel.call({}, invalidFixed),
    'Ошибка конфигурации', 'R2/R3a RED: invalid fixed 0 не 0 ★ в админке');
  assert.ok(/Ошибка конфигурации/.test(
    methods.shopAdminPriceStateLabel.call({
      shopAdminIssueLabel: methods.shopAdminIssueLabel,
    }, invalidFixed)), 'state-label тоже ошибка конфигурации');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: '', pricing_issue: 'invalid_price',
  }), 'Недоступно', 'R2/R3a: пустая fixed цена не 0 ★');
  assert.strictEqual(methods.shopAdminPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: '', price_state: 'invalid',
  }), 'Ошибка конфигурации', 'R2/R3a: invalid пустая fixed — ошибка');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: 0,
  }), 'Недоступно', 'R2/R3a: fixed 0 без issue тоже не free');
  assert.strictEqual(methods.shopAdminPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: 0,
  }), 'Ошибка конфигурации', 'R2/R3a: fixed 0 в админке — ошибка');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: 0, price_state: 'invalid',
  }), 'Недоступно', 'R2/R3a: fixed 0 + price_state=invalid на витрине');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: -5,
  }), 'Недоступно', 'R2/R3a: отрицательная fixed цена — не цена');
  assert.strictEqual(methods.shopAdminPriceLabel.call({}, {
    key: 'legacy', price_xtr: 25,
  }), 'Цена задана', 'R3a: legacy admin не печатает сырую цену');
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
  assert.ok(html.includes('data-shop-admin-leave-error'),
    'B3: leave-modal рендерит ошибку');
  assert.ok(html.includes(':disabled="shopAdminLeavePrompt.saving"'),
    'B3: Save в модалке блокируется на время запроса');
  assert.ok(html.includes('data-shop-admin-voting-scope-note'),
    'B1: chat-область показывает состояние голосований');
  assert.ok(html.includes('data-shop-admin-validation'),
    'R2: редактор показывает причину disabled Save');
  assert.ok(html.includes('data-shop-admin-leave-stay')
    && html.includes('data-shop-admin-leave-discard'),
  'R1: кнопки leave-modal присутствуют');
  assert.ok(html.includes(':disabled="shopAdminLeavePrompt.saving"'),
    'R1: leave-modal блокирует действия на время save');
  assert.ok(html.includes('data-shop-admin-save'));
  assert.ok(html.includes('data-shop-admin-enabled-mode'));
  assert.ok(html.includes('shopAdminDraft.priceXtr'),
    'fixed-поле привязано к новому draft.priceXtr');
}

// ── 11. B1: voting is global until CORE supplies chat scope ─────────────
const pB1Voting = (async function votingScope() {
  const ctx = baseCtx();
  ctx.shopAdminOverview = {
    scope: { kind: 'chat', chat_id: -100 },
    settings: { voting: {
      available: true, scope: 'global', chat_id: null,
      poll_seconds: 60, quorum: 2, session_ttl_seconds: 3600,
      note: 'Общие параметры.',
    } },
  };
  assert.strictEqual(methods.shopAdminVotingScopeAvailable.call(ctx), false,
    'B1: в chat-области глобальные голосования недоступны для записи');
  assert.ok(/Весь бот/.test(methods.shopAdminVotingScopeNotice.call(ctx)),
    'B1: явное состояние «управляются в области всего бота»');
  ctx.shopAdminVotingDraft = {
    poll_seconds: 60, quorum: 2, session_ttl_seconds: 3600, revision: 'g1',
  };
  let calls = 0;
  ctx.api = async function () { calls += 1; return { ok: true }; };
  const blocked = await methods.shopAdminSaveVoting.call(ctx);
  assert.strictEqual(blocked, false);
  assert.strictEqual(calls, 0,
    'B1: chat-область не отправляет глобальную запись голосований');
  assert.ok(/Весь бот/.test(ctx.shopAdminVotingError));
  ctx.shopAdminVotingDraftOriginal = methods.shopAdminVotingSnapshot.call(
    ctx, ctx.shopAdminVotingDraft);
  assert.strictEqual(methods.shopAdminVotingDirty.call(ctx), false);
  ctx.shopAdminVotingDraft.quorum = 5;
  assert.strictEqual(methods.shopAdminVotingDirty.call(ctx), true);
  assert.strictEqual(ctx.shopAdminVotingLeaveGuard(222), false,
    'B1: dirty voting draft блокирует смену чата');
  assert.strictEqual(ctx.shopAdminLeavePrompt.target, 'voting');
  methods.shopAdminLeaveStay.call(ctx);
  assert.strictEqual(ctx.shopAdminLeavePrompt, null);
  assert.ok(ctx.shopAdminVotingDraft, '«Остаться» сохраняет voting draft');

  // CORE-scoped voting is allowed and uses chat CAS, not global revision.
  ctx.shopAdminOverview.settings.voting.scope = 'chat';
  ctx.shopAdminOverview.settings.voting.chat_id = -100;
  assert.strictEqual(methods.shopAdminVotingScopeAvailable.call(ctx), true);
  const sent = [];
  ctx.api = async function (path, opts) {
    sent.push({ path, opts });
    return { ok: true, note: 'saved' };
  };
  const ok = await methods.shopAdminSaveVoting.call(ctx);
  assert.strictEqual(ok, true, 'CORE scoped voting сохраняется');
  assert.strictEqual(sent.length, 1);
  assert.strictEqual(sent[0].opts.chatId, -100);
  const body = JSON.parse(sent[0].opts.body);
  assert.strictEqual(body.expected_updated_at, 'g1');
  assert.strictEqual(body.expected_config_revision, undefined);

  // Chat overview must not create a global voting draft from a global payload.
  const loadCtx = {
    isGlobalAdmin: true, activeChatId: -100,
    shopAdminEpoch: 0, shopAdminLoading: false, shopAdminError: '',
    shopAdminTab: 'products', shopAdminOverview: null,
    shopAdminVotingDraft: null, shopAdminVotingDraftOriginal: '',
    shopAdminVotingError: '',
    shopAdminVotingScopeAvailable: methods.shopAdminVotingScopeAvailable,
    api: async function () {
      return {
        scope: { kind: 'chat', chat_id: -100 },
        settings: { voting: {
          available: true, scope: 'global', chat_id: null,
          poll_seconds: 60, quorum: 2, session_ttl_seconds: 3600,
        } },
      };
    },
  };
  await methods.loadShopAdminOverview.call(loadCtx);
  assert.strictEqual(loadCtx.shopAdminVotingDraft, null,
    'B1: overview в чате не превращает глобальный voting в chat-draft');
  loadCtx.shopAdminVotingDraft = {
    poll_seconds: 60, quorum: 9, session_ttl_seconds: 3600, revision: 'g1',
  };
  loadCtx.shopAdminVotingDraftOriginal = JSON.stringify({
    poll_seconds: 60, quorum: 2, session_ttl_seconds: 3600,
  });
  await methods.loadShopAdminOverview.call(loadCtx);
  assert.strictEqual(loadCtx.shopAdminVotingDraft.quorum, 9,
    'B1: reload overview не стирает dirty voting draft');
})();

// ── 12. B3: leave-modal shows save error, blocks repeat, preserves draft ─
const pB3LeaveErrors = (async function leaveErrors() {
  const cases = [
    { err: { status: 503 }, want: /базе|Черновик сохранён/ },
    { err: { status: 409 }, want: /изменились в другом окне/ },
    { err: { aborted: true, timeout: true }, want: /не ответил вовремя/ },
  ];
  for (const item of cases) {
    const ctx = baseCtx();
    const switched = [];
    ctx.setActiveChat = function (id) { switched.push(id); };
    methods.shopAdminOpenEditor.call(ctx, {
      key: 'task', title: 'Поручение', enabled: true,
      pricing_mode: 'fixed', price_xtr: 10,
      default_duration_seconds: 0, tiers: [],
    });
    ctx.shopAdminDraft.priceXtr = 11;
    assert.strictEqual(
      methods.shopAdminEditorLeaveGuard.call(ctx, 444), false);
    ctx.api = async function () { throw item.err; };
    await methods.shopAdminLeaveSave.call(ctx);
    assert.ok(ctx.shopAdminLeavePrompt,
      'B3: leave-modal остаётся после ошибки');
    assert.ok(item.want.test(ctx.shopAdminLeavePrompt.error),
      'B3: ошибка save-on-switch видна внутри модалки');
    assert.ok(ctx.shopAdminDraft, 'B3: dirty draft сохранён');
    assert.strictEqual(ctx.shopAdminLeavePrompt.saving, false,
      'B3: save-lock снят после ошибки');
    assert.deepStrictEqual(switched, [],
      'B3: область не меняется при ошибке');
  }

  // While a request is pending the Save button is blocked (repeat is a no-op).
  const ctx = baseCtx();
  const switched = [];
  ctx.setActiveChat = function (id) { switched.push(id); };
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'task', title: 'Поручение', enabled: true,
    pricing_mode: 'fixed', price_xtr: 10,
    default_duration_seconds: 0, tiers: [],
  });
  ctx.shopAdminDraft.priceXtr = 12;
  methods.shopAdminEditorLeaveGuard.call(ctx, 555);
  let rejectSave = null;
  let calls = 0;
  ctx.api = function () {
    calls += 1;
    return new Promise(function (resolve, reject) { rejectSave = reject; });
  };
  const pending = methods.shopAdminLeaveSave.call(ctx);
  assert.strictEqual(ctx.shopAdminLeavePrompt.saving, true,
    'B3: saving=true виден в модалке');
  await methods.shopAdminLeaveSave.call(ctx);
  assert.strictEqual(calls, 1,
    'B3: повторный Save во время запроса не отправляется');
  rejectSave({ status: 409 });
  await pending;
  assert.ok(/изменились в другом окне/.test(
    ctx.shopAdminLeavePrompt.error));
  ctx.api = async function () { return { ok: true }; };
  await methods.shopAdminLeaveSave.call(ctx);
  assert.strictEqual(ctx.shopAdminLeavePrompt, null,
    'B3: retry после ошибки закрывает модалку');
  assert.deepStrictEqual(switched, [555],
    'B3: retry успешно переключает область');
})();

// ── 13. R1: leave-modal actions are stable during a pending save ────────
const pR1LeaveRace = (async function leaveRace() {
  const ctx = baseCtx();
  const switched = [];
  ctx.setActiveChat = function (id) { switched.push(id); };
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'task', title: 'Поручение', enabled: true,
    pricing_mode: 'fixed', price_xtr: 10,
    default_duration_seconds: 0, tiers: [],
  });
  ctx.shopAdminDraft.priceXtr = 11;
  methods.shopAdminEditorLeaveGuard.call(ctx, 444);
  const prompt = ctx.shopAdminLeavePrompt;
  let resolveSave = null;
  let calls = 0;
  ctx.api = function () {
    calls += 1;
    return new Promise(function (resolve) { resolveSave = resolve; });
  };
  const pending = methods.shopAdminLeaveSave.call(ctx);
  assert.strictEqual(ctx.shopAdminLeavePrompt, prompt);
  assert.strictEqual(prompt.saving, true);
  // Stay and Discard are disabled while the save owns the prompt.
  methods.shopAdminLeaveStay.call(ctx);
  assert.strictEqual(ctx.shopAdminLeavePrompt, prompt,
    'R1: «Остаться» не закрывает модалку во время save');
  const draftBefore = ctx.shopAdminDraft;
  methods.shopAdminLeaveDiscard.call(ctx);
  assert.strictEqual(ctx.shopAdminDraft, draftBefore,
    'R1: «Отменить правки» не выполняется во время save');
  await methods.shopAdminLeaveSave.call(ctx);
  assert.strictEqual(calls, 1,
    'R1: повторный Save во время запроса не отправляется');
  resolveSave({ ok: true });
  await pending;
  assert.deepStrictEqual(switched, [444],
    'R1: после завершённого Save область переключается ровно один раз');
  assert.strictEqual(ctx.shopAdminLeavePrompt, null);

  // A late response must not revive a prompt that was dismissed/replaced.
  const staleCtx = baseCtx();
  const staleSwitched = [];
  staleCtx.setActiveChat = function (id) { staleSwitched.push(id); };
  methods.shopAdminOpenEditor.call(staleCtx, {
    key: 'task', title: 'Поручение', enabled: true,
    pricing_mode: 'fixed', price_xtr: 10,
    default_duration_seconds: 0, tiers: [],
  });
  staleCtx.shopAdminDraft.priceXtr = 13;
  methods.shopAdminEditorLeaveGuard.call(staleCtx, 777);
  let resolveStale = null;
  staleCtx.api = function () {
    return new Promise(function (resolve) { resolveStale = resolve; });
  };
  const stalePending = methods.shopAdminLeaveSave.call(staleCtx);
  const stalePrompt = staleCtx.shopAdminLeavePrompt;
  stalePrompt.cancelled = true;
  staleCtx.shopAdminLeavePrompt = null;
  resolveStale({ ok: true });
  await stalePending;
  assert.deepStrictEqual(staleSwitched, [],
    'R1: поздний результат отменённого prompt не переключает область');

  // Replacement (not manual cancelled): open another product while pending.
  const replCtx = baseCtx();
  const replSwitched = [];
  replCtx.setActiveChat = function (id) { replSwitched.push(id); };
  methods.shopAdminOpenEditor.call(replCtx, {
    key: 'task', title: 'Поручение', enabled: true,
    pricing_mode: 'fixed', price_xtr: 10,
    default_duration_seconds: 0, tiers: [],
  });
  replCtx.shopAdminDraft.priceXtr = 14;
  methods.shopAdminEditorLeaveGuard.call(replCtx, 888);
  const replPrompt = replCtx.shopAdminLeavePrompt;
  let resolveRepl = null;
  replCtx.api = function () {
    return new Promise(function (resolve) { resolveRepl = resolve; });
  };
  const replPending = methods.shopAdminLeaveSave.call(replCtx);
  methods.shopAdminOpenEditor.call(replCtx, {
    key: 'avatar', title: 'Аватар', enabled: true,
    pricing_mode: 'free', price_xtr: 0,
    default_duration_seconds: 3600, tiers: [],
  });
  assert.strictEqual(replPrompt.cancelled, true,
    'R1a: заменяемый prompt помечается cancelled');
  assert.strictEqual(replCtx.shopAdminLeavePrompt, null);
  assert.strictEqual(replCtx.shopAdminDraft.key, 'avatar');
  resolveRepl({ ok: true });
  await replPending;
  assert.deepStrictEqual(replSwitched, [],
    'R1a: поздний успех заменённого prompt не переключает область');
  assert.strictEqual(replCtx.shopAdminDraft.key, 'avatar',
    'R1a: новый draft не закрывается поздним результатом');
})();

// ── 14. R4-1: checkout price/CTA/blocked use scope-aware pricing ─────────
{
  const checkoutCatalog = { checkout: { state: 'open', paid: true, free: true } };
  function checkoutCtx(product) {
    return {
      shopCheckoutProduct: product,
      shopCheckoutKind: 'user',
      shopCheckoutBusy: '',
      shopIntakeBusy: false,
      shopCatalog: checkoutCatalog,
      shopSelected: {},
      shopTierOptions: methods.shopTierOptions,
      shopSelectedTier: methods.shopSelectedTier,
      shopUsesIntake: methods.shopUsesIntake,
      shopIntakeCtaLabel: methods.shopIntakeCtaLabel,
      shopPriceLabel: methods.shopPriceLabel,
      shopTierPrice: methods.shopTierPrice,
      shopIsFree: methods.shopIsFree,
      shopCheckoutPriceLabel: methods.shopCheckoutPriceLabel,
      shopCheckoutCtaLabel: methods.shopCheckoutCtaLabel,
      shopCheckoutBlocked: methods.shopCheckoutBlocked,
    };
  }
  function checkoutLabel(product) {
    return methods.shopCheckoutPriceLabel.call(checkoutCtx(product));
  }
  function checkoutCta(product) {
    return methods.shopCheckoutCtaLabel.call(checkoutCtx(product));
  }
  function checkoutBlocked(product) {
    return methods.shopCheckoutBlocked.call(checkoutCtx(product), product);
  }

  const invalidFixed = [
    { key: 'personality', pricing_mode: 'fixed', price_xtr: 0 },
    { key: 'personality', pricing_mode: 'fixed', price_xtr: '' },
    { key: 'personality', pricing_mode: 'fixed', price_xtr: -5 },
    { key: 'personality', pricing_mode: 'fixed', price_xtr: 'abc' },
    { key: 'personality', pricing_mode: 'fixed', price_xtr: 0,
      pricing_issue: 'invalid_price' },
    { key: 'personality', pricing_mode: 'fixed', price_xtr: 0,
      price_state: 'invalid' },
    { key: 'personality', pricing_mode: 'fixed', price_xtr: 0,
      price_state_raw: 'invalid' },
  ];
  invalidFixed.forEach(function (product) {
    product.availability = { state: 'available' };
    const label = checkoutLabel(product);
    assert.strictEqual(label, 'Недоступно',
      'R4-1 RED: invalid fixed не показывается ценой в checkout');
    assert.ok(!/★|Бесплатно/.test(label),
      'R4-1: invalid fixed не печатает raw price/free');
    assert.strictEqual(checkoutCta(product), 'Покупка недоступна',
      'R4-1 RED: invalid fixed блокирует CTA');
    assert.ok(checkoutBlocked(product),
      'R4-1 RED: invalid fixed блокирует checkout');
  });

  const paidFixed = { key: 'personality', pricing_mode: 'fixed',
    price_xtr: 25, availability: { state: 'available' } };
  assert.strictEqual(checkoutLabel(paidFixed), '25 ★',
    'R4-1: явный fixed показывает цену');
  assert.strictEqual(checkoutCta(paidFixed), 'Оплатить 25 ★');
  assert.strictEqual(checkoutBlocked(paidFixed), '');

  const freeMode = { key: 'personality', pricing_mode: 'free',
    availability: { state: 'available' } };
  assert.strictEqual(checkoutLabel(freeMode), 'Бесплатно',
    'R4-1: явный free остаётся бесплатным');
  assert.strictEqual(checkoutCta(freeMode), 'Запустить бесплатно');
  assert.strictEqual(checkoutBlocked(freeMode), '');

  const freeTier = { key: 'task', pricing_mode: 'tiers', has_tiers: true,
    default_tier_duration: 3600,
    tiers: [{ duration_seconds: 3600, price_xtr: 0, label: '1 час' }],
    availability: { state: 'available' } };
  assert.strictEqual(checkoutLabel(freeTier), 'Бесплатно',
    'R4-1: явный 0-tier остаётся бесплатным');
  assert.strictEqual(checkoutCta(freeTier), 'Запустить бесплатно');
  assert.strictEqual(checkoutBlocked(freeTier), '');

  const legacyPaid = { key: 'legacy', price_xtr: 25,
    availability: { state: 'available' } };
  const legacyLabel = checkoutLabel(legacyPaid);
  assert.strictEqual(legacyLabel, '—',
    'R4-1 RED: legacy price_xtr без mode не показывается ценой');
  assert.notStrictEqual(legacyLabel, '25 ★',
    'R4-1: нет raw legacy price в checkout');
  assert.strictEqual(checkoutCta(legacyPaid), 'Покупка недоступна',
    'R4-1: legacy без mode не даёт оплатить');
  assert.ok(checkoutBlocked(legacyPaid),
    'R4-1: legacy без mode блокирует checkout');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, legacyPaid), '—',
    'R4-1: checkout и витрина одинаково нейтральны к legacy price');
  assert.strictEqual(methods.shopAdminPriceLabel.call({}, legacyPaid),
    'Цена задана', 'R4-1: админка не печатает raw legacy price');

  // R5-1: the transitional backend sends a raw-derived price_label without a
  // pricing_mode. The checkout must stay neutral and never print that label.
  const legacyPriced = {
    key: 'legacy-priced', price_xtr: 25, price_state: 'configured',
    price_label: '25 ★', price_semantics: 'paid',
    availability: { state: 'available' },
  };
  const legacyPricedLabel = checkoutLabel(legacyPriced);
  assert.notStrictEqual(legacyPricedLabel, '25 ★',
    'R5-1 RED: legacy price_label не протекает в checkout');
  assert.strictEqual(legacyPricedLabel, '—',
    'R5-1: legacy без mode нейтрален в checkout');
  assert.strictEqual(checkoutCta(legacyPriced), 'Покупка недоступна',
    'R5-1: legacy price_label не даёт оплатить');
  assert.ok(checkoutBlocked(legacyPriced),
    'R5-1: legacy price_label блокирует checkout');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, legacyPriced),
    '—', 'R5-1: витрина тоже не печатает legacy price_label');
  assert.strictEqual(methods.shopAdminPriceLabel.call({}, legacyPriced),
    'Цена задана', 'R5-1: админка остаётся нейтральной к legacy price');
  const legacyStorefrontLabel = Object.assign({}, legacyPriced, {
    storefront_price_label: 'от 25 ★',
  });
  assert.strictEqual(checkoutLabel(legacyStorefrontLabel), '—',
    'R5-1: legacy storefront_price_label тоже не протекает в checkout');

  const legacyFree = { key: 'legacy-free', price_state: 'missing',
    price_xtr: null, availability: { state: 'available' } };
  assert.strictEqual(checkoutLabel(legacyFree), 'Бесплатно',
    'R4-1: unset legacy остаётся бесплатным');
  assert.strictEqual(checkoutCta(legacyFree), 'Запустить бесплатно');
  assert.strictEqual(checkoutBlocked(legacyFree), '');
}

Promise.all([
  pEpochRace, pSaveRecovery, pSaveOnSwitch, pApiTimeout,
  pB1Voting, pB3LeaveErrors, pR1LeaveRace,
]).then(function () {
  console.log('SHOP-CHAT-CONFIG-WEB-OK');
}).catch(function (err) {
  console.error(err);
  process.exit(1);
});
