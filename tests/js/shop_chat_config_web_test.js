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

// SHOP-UNIVERSAL-PARAMS-01: active-actions cards use canonical read-model
// labels for parameter obligations (human target, recurrence, end/condition).
{
  const timed = {
    product: 'parameter_override', title: 'Изменение настройки',
    human_target_label: 'настройка «Модуль саммари включён»',
    recurrence_label: 'однократно',
    end_label: '17.12.2026 11:07 UTC',
  };
  assert.strictEqual(methods.shopActionTitle.call({}, timed),
    'Изменение настройки');
  assert.strictEqual(methods.shopActionTargetLabel.call({}, timed),
    'настройка «Модуль саммари включён»');
  assert.strictEqual(methods.shopActionScheduleLabel.call({}, timed),
    'Порядок: однократно · Окончание: 17.12.2026 11:07 UTC');
  const cond = {
    product: 'parameter_override',
    human_target_label: 'настройка «Модуль саммари включён»',
    recurrence_label: 'по условию',
    end_label: 'до выполнения условия',
  };
  assert.strictEqual(methods.shopActionScheduleLabel.call({}, cond),
    'Порядок: по условию · Окончание: до выполнения условия');
  assert.strictEqual(methods.shopActionScheduleLabel.call({}, {}), '');
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(html.indexOf('data-shop-action-schedule') >= 0);
}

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
    shopAdminValidationMessage: methods.shopAdminValidationMessage,
    shopAdminValidateDraft: methods.shopAdminValidateDraft,
    shopAdminDraftIssues: methods.shopAdminDraftIssues,
    shopAdminTierError: methods.shopAdminTierError,
    shopAdminDurationText: methods.shopAdminDurationText,
    shopAdminMarkPriceTouched: methods.shopAdminMarkPriceTouched,
    shopAdminMarkPricingIntent: methods.shopAdminMarkPricingIntent,
    shopAdminShowFreePrice: methods.shopAdminShowFreePrice,
    shopAdminSetTierEnabled: methods.shopAdminSetTierEnabled,
    shopAdminSaveReady: methods.shopAdminSaveReady,
    shopAdminBuildSaveBody: methods.shopAdminBuildSaveBody,
    shopAdminDraftBaseline: methods.shopAdminDraftBaseline,
    shopAdminPricingChanged: methods.shopAdminPricingChanged,
    shopAdminPriceSummary: methods.shopAdminPriceSummary,
    shopAdminHasChatPrice: methods.shopAdminHasChatPrice,
    shopAdminPriceSourceText: methods.shopAdminPriceSourceText,
    shopAdminCanResetPrice: methods.shopAdminCanResetPrice,
    shopAdminResetPrice: methods.shopAdminResetPrice,
    shopAdminCanonicalTiers: methods.shopAdminCanonicalTiers,
    shopAdminTierSeconds: methods.shopAdminTierSeconds,
    shopAdminTierDurationLabel: methods.shopAdminTierDurationLabel,
    shopAdminTierUnitLabel: methods.shopAdminTierUnitLabel,
    shopAdminCloseEditorNow: methods.shopAdminCloseEditorNow,
    shopAdminSaveProduct: methods.shopAdminSaveProduct,
    shopAdminApplyServerError: methods.shopAdminApplyServerError,
    shopAdminEditorLeaveGuard: methods.shopAdminEditorLeaveGuard,
    shopAdminLeaveSave: methods.shopAdminLeaveSave,
    shopAdminLeaveStay: methods.shopAdminLeaveStay,
    shopAdminLeaveDiscard: methods.shopAdminLeaveDiscard,
    shopAdminAddTier: methods.shopAdminAddTier,
    shopAdminRemoveTier: methods.shopAdminRemoveTier,
    shopAdminMoveTier: methods.shopAdminMoveTier,
    shopAdminSetMode: methods.shopAdminSetMode,
    shopAdminSetActionMode: methods.shopAdminSetActionMode,
    shopAdminFreeUptoSeconds: methods.shopAdminFreeUptoSeconds,
    shopAdminTouchActionPrice: methods.shopAdminTouchActionPrice,
    shopAdminActionError: methods.shopAdminActionError,
    shopAdminFixedAction: methods.shopAdminFixedAction,
    shopAdminSetEnabled: methods.shopAdminSetEnabled,
    shopTimersLeaveGuard: methods.shopTimersLeaveGuard,
    shopTimersDirty: methods.shopTimersDirty,
    shopTimersSnapshot: methods.shopTimersSnapshot,
    shopTimersBuildDraft: methods.shopTimersBuildDraft,
    shopTimersValidate: methods.shopTimersValidate,
    shopTimersTable: methods.shopTimersTable,
    shopTimersAddRow: methods.shopTimersAddRow,
    shopTimersRemoveRow: methods.shopTimersRemoveRow,
    shopTimersMoveRow: methods.shopTimersMoveRow,
    shopTimersSelectAction: methods.shopTimersSelectAction,
    shopTimersLongActions: methods.shopTimersLongActions,
    shopTimersOneOffActions: methods.shopTimersOneOffActions,
    shopTimersSelectedLong: methods.shopTimersSelectedLong,
    shopTimersCanInherit: methods.shopTimersCanInherit,
    shopTimersReadOnly: methods.shopTimersReadOnly,
    shopTimersArmRestore: methods.shopTimersArmRestore,
    shopTimersRestoreInheritance: methods.shopTimersRestoreInheritance,
    shopAdminSaveTimers: methods.shopAdminSaveTimers,
    shopTimerSplit: methods.shopTimerSplit,
    shopTimerParse: methods.shopTimerParse,
    shopTimerFormat: methods.shopTimerFormat,
    shopTimersTailLabel: methods.shopTimersTailLabel,
    shopTimersScopeSourceLabel: methods.shopTimersScopeSourceLabel,
    shopAdminSaveErrorMessage: methods.shopAdminSaveErrorMessage,
    activeChatId: -100,
    activeChatTitleLabel: 'Тестовая',
    scopeEpoch: 4,
    shopAdminEpoch: 3,
    shopAdminDraft: null,
    shopAdminDraftOriginal: '',
    shopAdminNotice: '',
    shopAdminLeavePrompt: null,
    shopAdminSaveAbort: null,
    shopTimers: null,
    shopTimersEpoch: 0,
    shopTimersLoading: false,
    shopTimersError: '',
    shopTimersNotice: '',
    shopTimersBusy: false,
    shopTimersDraft: null,
    shopTimersDraftOriginal: '',
    shopTimersAction: 'mute',
    shopTimersRestoreArmed: false,
    shopTimersPreview: null,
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
    price_label: '10–20 ★ · 2 тарифа',
    price_xtr: null,
    has_tiers: true,
    tiers_raw_present: true,
    default_duration_seconds: 3600,
    tiers: [
      { duration_seconds: 3600, price_xtr: 10, label: 'Час' },
      { duration_seconds: 21600, price_xtr: 20, label: 'Шесть часов' },
    ],
  };
}

// ── 1. Owner editor: one price element, one duration element, no modes ───
{
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, tieredProduct());
  const draft = ctx.shopAdminDraft;
  assert.strictEqual(draft.pricingMode, 'tiers');
  assert.strictEqual(draft.modeChoice, false,
    'moderation uses the four-mode long-action rows, not the generic picker');
  assert.strictEqual(draft.chatId, -100, 'draft is bound to the selected chat');
  assert.strictEqual(draft.tiers.length, 2);
  assert.notStrictEqual(draft.tiers[0].id, draft.tiers[1].id);
  assert.strictEqual(draft.tiers[0].duration_unit, 'hours');
  assert.strictEqual(draft.tiers[0].price_xtr, 10);
  const firstTierId = draft.tiers[0].id;
  methods.shopAdminMoveTier.call(ctx, 0, 1);
  assert.strictEqual(draft.tiers[1].id, firstTierId);
  methods.shopAdminMoveTier.call(ctx, 1, -1);

  methods.shopAdminRemoveTier.call(ctx, 0);
  assert.strictEqual(draft.tiers.length, 1);
  assert.strictEqual(draft.pricingMode, 'tiers',
    'removing a non-last tier keeps the grid editor');
  methods.shopAdminRemoveTier.call(ctx, 0);
  assert.strictEqual(draft.pricingMode, 'tiers',
    'removing the last tier does not revive a hidden fixed price');
  assert.ok(/Добавьте хотя бы один тариф/.test(
    methods.shopAdminValidateDraft.call(ctx, draft)),
  'an empty grid is a field/table error');
  assert.ok(/Добавьте хотя бы один тариф/.test(
    draft.fieldErrors.general || ''));

  // Moderation uses the four-mode long-action editor; the generic
  // fixed/tiers picker is not a moderation pricing source.
  methods.shopAdminSetMode.call(ctx, 'fixed');
  assert.strictEqual(draft.pricingMode, 'tiers');
  let body = methods.shopAdminBuildSaveBody.call(ctx, draft);
  assert.strictEqual(body.mode, 'set');
  assert.strictEqual(body.pricing.mode, 'tiers');

  methods.shopAdminSetMode.call(ctx, 'tiers');
  methods.shopAdminAddTier.call(ctx, draft);
  assert.strictEqual(draft.pricingMode, 'tiers');
  assert.strictEqual(draft.tiers.length, 1);
  draft.tiers[0].duration_value = 90;
  draft.tiers[0].duration_unit = 'minutes';
  draft.tiers[0].price_xtr = '';
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, draft), '');
  const emptyCanon = methods.shopAdminCanonicalTiers.call(ctx, draft);
  assert.strictEqual(emptyCanon[0].price_xtr, 0,
    'explicitly empty price is free');
  assert.strictEqual(emptyCanon[0].duration_seconds, 5400);
  assert.ok(!('free' in emptyCanon[0]), 'no second free flag');
  assert.ok(!('inherit' in emptyCanon[0]), 'no inherit in stored row');

  draft.tiers[0].duration_value = '';
  const finite = baseCtx();
  methods.shopAdminOpenEditor.call(finite, {
    key: 'personality', title: 'Личность', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers_supported: true, supports_indefinite: false,
    tiers: [{ id: 'p1', name: 'Час', duration_seconds: 3600,
              price_xtr: 10 }],
  });
  finite.shopAdminDraft.tiers[0].duration_value = '';
  assert.ok(/не поддерживает бессроч/i.test(
    methods.shopAdminValidateDraft.call(finite, finite.shopAdminDraft)));

  // Server field error maps to the exact tariff; no modal, no global text.
  const errorCtx = baseCtx();
  errorCtx.shopAdminDraft = { fieldErrors: { price: '', tiers: {} }, error: '' };
  methods.shopAdminApplyServerError.call(errorCtx, errorCtx.shopAdminDraft, {
    status: 422,
    message: { code: 'tier_invalid', field: 'duration', tier_id: 't9',
               tier_name: 'Долгий',
               message: 'Максимальный срок — 366 дн.' },
  });
  assert.strictEqual(errorCtx.shopAdminDraft.error, '');
  assert.strictEqual(errorCtx.shopAdminDraft.fieldErrors.tiers.t9.duration,
    'Максимальный срок — 366 дн.');
}

// ── 2. Owner duration semantics: finite, indefinite, no inherited flags ──
{
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'moderation', title: 'Управление чатом', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers_supported: true, supports_indefinite: true, min_duration_seconds: 60,
    max_duration_seconds: 366 * 86400,
    tiers: [{ id: 'm1', name: 'Час', duration_seconds: 3600, price_xtr: 10 }],
  });
  const draft = ctx.shopAdminDraft;
  assert.strictEqual(draft.supportsIndefinite, true);
  draft.tiers[0].price_xtr = '';
  draft.tiers[0].duration_value = '';
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, draft), '');
  let canon = methods.shopAdminCanonicalTiers.call(ctx, draft);
  assert.strictEqual(canon[0].price_xtr, 0);
  assert.strictEqual(canon[0].indefinite, true);
  assert.strictEqual(canon[0].duration_seconds, null);

  // Explicitly finite 30 minutes is accepted (old 1-hour floor removed).
  draft.tiers[0].duration_value = 30;
  draft.tiers[0].duration_unit = 'minutes';
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, draft), '');
  canon = methods.shopAdminCanonicalTiers.call(ctx, draft);
  assert.strictEqual(canon[0].duration_seconds, 1800);

  // The real Telegram moderation window remains a field-local error.
  draft.tiers[0].duration_value = 400;
  draft.tiers[0].duration_unit = 'days';
  const issue = methods.shopAdminValidateDraft.call(ctx, draft);
  assert.ok(/Максимальный срок/.test(issue));
  assert.ok(!/366.*\.\./.test(issue), 'single, readable range punctuation');
}

// ── 2b. R1/R2/R3/R4 contract checks from the independent review ─────────
{
  // R1: a read error / unknown price is not free and cannot become 0.
  const unknown = baseCtx();
  methods.shopAdminOpenEditor.call(unknown, {
    key: 'personality', title: 'Личность', enabled: true,
    pricing_mode: 'fixed', price_xtr: null,
    price_state_raw: 'unset', pricing_issue: 'scope_unavailable',
    tiers_supported: false,
  });
  const draft = unknown.shopAdminDraft;
  assert.strictEqual(draft.priceUnknown, true);
  assert.strictEqual(methods.shopAdminShowFreePrice.call(unknown), false);
  assert.ok(/не прочитана/i.test(
    methods.shopAdminValidateDraft.call(unknown, draft)));
  assert.strictEqual(methods.shopAdminSaveReady.call(unknown), false,
    'unknown price keeps Save blocked');
  const blockedBody = methods.shopAdminBuildSaveBody.call(unknown, draft);
  assert.strictEqual(blockedBody.pricing, undefined,
    'unknown price must not become free/0');
  methods.shopAdminMarkPriceTouched.call(unknown);
  draft.priceXtr = 0;
  assert.strictEqual(methods.shopAdminValidateDraft.call(unknown, draft), '');
  assert.strictEqual(methods.shopAdminSaveReady.call(unknown), true);
  const explicitFree = methods.shopAdminBuildSaveBody.call(unknown, draft);
  assert.strictEqual(explicitFree.pricing.price_xtr, 0,
    'typing an explicit 0 is the only free write');

  // R1B: an inherited effective fixed price is known even when this chat has
  // no local raw override. Saving an unrelated setting must not freeze that
  // inherited value into a local override.
  const inheritedFixed = baseCtx();
  methods.shopAdminOpenEditor.call(inheritedFixed, {
    key: 'personality_vote', title: 'Решение конфы', enabled: true,
    pricing_mode: 'fixed', price_xtr: 100, price_state: 'configured',
    pricing_source: 'global_product', pricing_issue: null,
    price_state_raw: 'unset', tiers_supported: false,
    local_pricing_override: false,
  });
  assert.strictEqual(inheritedFixed.shopAdminDraft.priceUnknown, false);
  assert.strictEqual(inheritedFixed.shopAdminDraft.priceXtr, 100);
  assert.strictEqual(
    inheritedFixed.shopAdminDraft.hasLocalPricingOverride, false);
  assert.strictEqual(methods.shopAdminSaveReady.call(inheritedFixed), true);
  assert.strictEqual(
    methods.shopAdminBuildSaveBody.call(
      inheritedFixed, inheritedFixed.shopAdminDraft).pricing, undefined,
    'unchanged inherited price is not copied into this chat');
  assert.strictEqual(
    methods.shopAdminCanResetPrice.call(inheritedFixed), false,
    'no local price means nothing to reset');
  // Editing the single price field is the explicit local override, even when
  // the owner pins the inherited number as a deliberate local value.
  inheritedFixed.shopAdminDraft.priceXtr = 100;
  methods.shopAdminMarkPriceTouched.call(inheritedFixed);
  assert.strictEqual(
    methods.shopAdminBuildSaveBody.call(
      inheritedFixed, inheritedFixed.shopAdminDraft).pricing.price_xtr, 100,
    'a typed same-value price can be pinned locally');
  inheritedFixed.shopAdminDraft.priceXtr = 101;
  methods.shopAdminMarkPriceTouched.call(inheritedFixed);
  assert.strictEqual(
    methods.shopAdminBuildSaveBody.call(
      inheritedFixed, inheritedFixed.shopAdminDraft).pricing.price_xtr, 101);
  const pendingText = methods.shopAdminPriceSourceText.call(inheritedFixed);
  assert.ok(/после сохранения появится настройка/i.test(pendingText),
    'an unsaved local override is not reported as already effective');
  assert.ok(/будет: 101/i.test(pendingText),
    'the future value is labelled as future, not as effective now');

  // R7: inherited tier grids show effective duration/price, not the internal
  // "Наследует" marker.
  const inheritedTiers = methods.shopTiers.call({}, {
    key: 'personality_vote', pricing_mode: 'tiers', has_tiers: true,
    tiers: [{ id: 'i1', name: 'Час', inherit: true,
              duration_seconds: 3600, price_xtr: 10 }],
  });
  assert.strictEqual(inheritedTiers[0].durationLabel, '1 ч.');
  assert.strictEqual(inheritedTiers[0].priceLabel, '10 ★');
  assert.ok(!/Наследует/.test(
    inheritedTiers[0].durationLabel + inheritedTiers[0].priceLabel));

  // R2: one compact enabled control per row, hidden on storefront.
  const tiers = baseCtx();
  methods.shopAdminOpenEditor.call(tiers, {
    key: 'personality', title: 'Личность', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers_supported: true,
    tiers: [{ id: 'off', name: 'Выключен', duration_seconds: 1800,
              price_xtr: 10, enabled: false }],
  });
  const row = tiers.shopAdminDraft.tiers[0];
  assert.strictEqual(row.enabled, false);
  let enabledRows = methods.shopAdminCanonicalTiers.call(
    tiers, tiers.shopAdminDraft);
  assert.strictEqual(enabledRows[0].enabled, false,
    'disabled state survives canonicalization');
  methods.shopAdminSetTierEnabled.call(tiers, 0, true);
  enabledRows = methods.shopAdminCanonicalTiers.call(
    tiers, tiers.shopAdminDraft);
  assert.strictEqual(enabledRows[0].enabled, true);
  const publicViews = methods.shopTiers.call(tiers, {
    key: 'personality', pricing_mode: 'tiers', has_tiers: true,
    tiers: [{ id: 'off', name: 'Выключен', duration_seconds: 1800,
              price_xtr: 10, enabled: false }],
  });
  assert.strictEqual(publicViews[0].selectable, false,
    'storefront excludes a disabled tariff');
  const publicCardTiers = methods.shopStorefrontTiers.call(tiers, {
    key: 'personality', pricing_mode: 'tiers', has_tiers: true,
    tiers: [{ id: 'off', name: 'Выключен', duration_seconds: 1800,
              price_xtr: 10, enabled: false }],
  });
  assert.strictEqual(publicCardTiers.length, 0,
    'public product card hides the disabled tariff');

  // R3: finite-only products never advertise indefinite.
  const finite = baseCtx();
  methods.shopAdminOpenEditor.call(finite, {
    key: 'personality', title: 'Личность', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers_supported: true, supports_indefinite: false,
    tiers: [{ id: 'empty', name: 'Пустой', duration_seconds: 1800,
              price_xtr: 10 }],
  });
  finite.shopAdminDraft.tiers[0].duration_value = '';
  assert.ok(/не поддерживает бессроч|срок обязателен/i.test(
    methods.shopAdminValidateDraft.call(finite, finite.shopAdminDraft)));
  assert.notStrictEqual(
    methods.shopAdminTierDurationLabel.call(
      finite, finite.shopAdminDraft.tiers[0], false), 'Бессрочно');

  // R4: legacy description survives rename/price/reorder with no UI field.
  const described = baseCtx();
  methods.shopAdminOpenEditor.call(described, {
    key: 'personality', title: 'Личность', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers_supported: true,
    tiers: [{ id: 'd', name: 'Старое', description: 'legacy-desc',
              duration_seconds: 1800, price_xtr: 10 }],
  });
  described.shopAdminDraft.tiers[0].name = 'Новое';
  described.shopAdminDraft.tiers[0].price_xtr = 12;
  const describedRows = methods.shopAdminCanonicalTiers.call(
    described, described.shopAdminDraft);
  assert.strictEqual(describedRows[0].description, 'legacy-desc');
}

// ── 2c. Return to global: exact inheritance/free distinction ────────────
{
  // Global scope has no parent row: never show "inherit" semantics there.
  const globalScope = baseCtx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(globalScope, {
    key: 'task', title: 'Поручение', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', price_xtr: 10, pricing_source: 'global_product',
    local_pricing_override: false, tiers_supported: false,
  });
  assert.strictEqual(
    methods.shopAdminCanResetPrice.call(globalScope), false);
  assert.ok(/общие настройки бота/i.test(
    methods.shopAdminPriceSourceText.call(globalScope)));
  assert.ok(!/наследу/i.test(
    methods.shopAdminPriceSourceText.call(globalScope)));
  globalScope.shopAdminDraft.priceXtr = 12;
  methods.shopAdminMarkPriceTouched.call(globalScope);
  const globalPending = methods.shopAdminPriceSourceText.call(globalScope);
  assert.ok(/после сохранения изменятся общие настройки бота/i.test(
    globalPending), 'a global draft is not reported as already effective');
  assert.ok(/будет: 12/i.test(globalPending));

  // A global product (avatar) has no chat parent even in chat scope.
  const globalProduct = baseCtx();
  methods.shopAdminOpenEditor.call(globalProduct, {
    key: 'avatar', title: 'Аватар', enabled: true, scope: 'global',
    pricing_mode: 'fixed', price_xtr: 15, pricing_source: 'global_product',
    local_pricing_override: false, tiers_supported: false,
  });
  assert.strictEqual(
    methods.shopAdminCanResetPrice.call(globalProduct), false);
  assert.ok(/общие настройки бота/i.test(
    methods.shopAdminPriceSourceText.call(globalProduct)));
  assert.ok(!/наследу/i.test(
    methods.shopAdminPriceSourceText.call(globalProduct)));
  // A stray chat override for that global product is still deletable.
  globalProduct.shopAdminDraft.hasLocalPricingOverride = true;
  globalProduct.shopAdminDraft.pricing_source = 'chat_product';
  assert.strictEqual(
    methods.shopAdminCanResetPrice.call(globalProduct), true);
  assert.ok(/настройка этого чата/i.test(
    methods.shopAdminPriceSourceText.call(globalProduct)));

  // A chat that uses the global explicit free value says so; it does not
  // pretend to own the free price and offers no deletion.
  const inheritedFree = baseCtx();
  methods.shopAdminOpenEditor.call(inheritedFree, {
    key: 'task', title: 'Поручение', enabled: true, scope: 'chat',
    pricing_mode: 'free', price_xtr: 0, pricing_source: 'global_product',
    local_pricing_override: false, price_state: 'configured',
    price_state_raw: 'unset', tiers_supported: false,
  });
  assert.ok(/общая настройка/i.test(
    methods.shopAdminPriceSourceText.call(inheritedFree)));
  assert.ok(/бесплатно/i.test(
    methods.shopAdminPriceSourceText.call(inheritedFree)));
  assert.strictEqual(
    methods.shopAdminCanResetPrice.call(inheritedFree), false);

  // An explicit local free price is a different state: it is own and can be
  // returned to the global value.
  const localFree = baseCtx();
  methods.shopAdminOpenEditor.call(localFree, {
    key: 'task', title: 'Поручение', enabled: true, scope: 'chat',
    pricing_mode: 'free', price_xtr: 0, pricing_source: 'chat_product',
    local_pricing_override: true, price_state: 'configured',
    price_state_raw: 'zero', tiers_supported: false,
  });
  assert.ok(/настройка этого чата/i.test(
    methods.shopAdminPriceSourceText.call(localFree)));
  assert.ok(/бесплатно/i.test(
    methods.shopAdminPriceSourceText.call(localFree)));
  assert.strictEqual(
    methods.shopAdminCanResetPrice.call(localFree), true);

  // Switching from an inherited tier grid to one fixed price cannot turn an
  // empty input into a silent 0.
  const switched = baseCtx();
  methods.shopAdminOpenEditor.call(switched, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers_supported: true, local_pricing_override: true,
    tiers: [{ id: 'h', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, order: 0 }],
  });
  methods.shopAdminSetMode.call(switched, 'fixed');
  assert.strictEqual(
    switched.shopAdminDraft.priceNeedsExplicit, true);
  assert.strictEqual(
    methods.shopAdminSaveReady.call(switched), false,
    'empty fixed price after a mode switch is not silently free');
  assert.strictEqual(
    methods.shopAdminBuildSaveBody.call(
      switched, switched.shopAdminDraft).pricing, undefined);
  switched.shopAdminDraft.priceXtr = 0;
  methods.shopAdminMarkPriceTouched.call(switched);
  assert.strictEqual(
    methods.shopAdminBuildSaveBody.call(
      switched, switched.shopAdminDraft).pricing.price_xtr, 0,
    'typing 0 is the explicit free choice');
}

// ── 2d. Reset removes the chat price unit and reports the real result ────
const pPriceReset = (async function priceReset() {
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', price_xtr: 100, pricing_source: 'chat_product',
    local_pricing_override: true, price_state: 'configured',
    price_state_raw: 'paid', tiers_supported: false,
    chat_updated_at: '2026-12-12T10:00:00+00:00',
  });
  const calls = [];
  ctx.api = async function (path, opts) {
    calls.push({ path: path, opts: opts });
    return {
      ok: true,
      scope: { kind: 'chat', chat_id: -100 },
      product: {
        key: 'personality', local_pricing_override: false,
        pricing_source: 'global_product', price_label: '10 ★',
        price_state: 'configured', price_xtr: 10,
      },
    };
  };
  const resetOk = await methods.shopAdminResetPrice.call(ctx);
  assert.strictEqual(resetOk, true);
  assert.strictEqual(calls.length, 1);
  assert.strictEqual(calls[0].opts.chatId, -100);
  const body = JSON.parse(calls[0].opts.body);
  assert.strictEqual(body.mode, 'inherit');
  assert.strictEqual(body.pricing, undefined,
    'reset never invents a local price');
  assert.strictEqual(body.expected_updated_at,
    '2026-12-12T10:00:00+00:00');
  assert.strictEqual(ctx.shopAdminDraft, null);
  assert.ok(/удалена/.test(ctx.shopAdminNotice));
  assert.ok(/общая настройка: 10 ★/.test(ctx.shopAdminNotice));

  // A failed request keeps the draft and never shows a success notice.
  const failed = baseCtx();
  methods.shopAdminOpenEditor.call(failed, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', price_xtr: 100, pricing_source: 'chat_product',
    local_pricing_override: true, price_state: 'configured',
    price_state_raw: 'paid', tiers_supported: false,
  });
  const failedDraft = failed.shopAdminDraft;
  failed.api = async function () {
    const err = new Error('unavailable');
    err.status = 503;
    throw err;
  };
  const resetFailed = await methods.shopAdminResetPrice.call(failed);
  assert.strictEqual(resetFailed, false);
  assert.strictEqual(failed.shopAdminDraft, failedDraft,
    'a failed reset keeps the editor and draft');
  assert.strictEqual(failedDraft.resetting, false,
    'the reset lock is released');
  assert.strictEqual(failed.shopAdminNotice, '',
    'no false success after a failed reset');
  assert.ok(/Черновик сохранён/.test(failedDraft.error));

  // If the server did not actually delete the override, do not claim
  // success even though the HTTP request returned 200.
  const stale = baseCtx();
  methods.shopAdminOpenEditor.call(stale, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', price_xtr: 100, pricing_source: 'chat_product',
    local_pricing_override: true, price_state: 'configured',
    price_state_raw: 'paid', tiers_supported: false,
  });
  const staleDraft = stale.shopAdminDraft;
  stale.api = async function () {
    return {
      ok: true,
      scope: { kind: 'chat', chat_id: -100 },
      product: { local_pricing_override: true, price_label: '100 ★' },
    };
  };
  const resetStale = await methods.shopAdminResetPrice.call(stale);
  assert.strictEqual(resetStale, false);
  assert.strictEqual(stale.shopAdminDraft, staleDraft);
  assert.ok(/не удалена/i.test(staleDraft.error));
  assert.strictEqual(stale.shopAdminNotice, '');
})();

// ── 2e. Unchanged inherited moderation grid is not frozen locally ───────
{
  const mod = baseCtx();
  methods.shopAdminOpenEditor.call(mod, {
    key: 'moderation', title: 'Модерация', enabled: true, scope: 'chat',
    pricing_mode: 'tiers', pricing_source: 'global_product',
    local_pricing_override: false, has_tiers: true,
    default_duration_seconds: 3600, tiers_supported: true,
    tiers: [{ id: 'h', name: 'Час', duration_seconds: 3600,
              price_xtr: 100, order: 0 }],
    actions: [
      { key: 'unban', title: 'Разбан', kind: 'one_shot',
        duration_policy: 'fixed_only', pricing_source: 'global_action',
        pricing_mode: 'fixed', price_state: 'configured', price_xtr: 300,
        enabled: true, needs_action_price: false },
      { key: 'mute', title: 'Мут', kind: 'duration',
        duration_policy: 'tiers', pricing_source: 'global_action',
        pricing_mode: 'tiers', price_state: 'configured' },
    ],
  });
  const unban = methods.shopAdminOneShot.call(mod, 'unban');
  unban.price_xtr = 250;
  let body = methods.shopAdminBuildSaveBody.call(mod, mod.shopAdminDraft);
  assert.strictEqual(body.pricing, undefined,
    'editing one action does not copy the inherited tier grid into the chat');
  assert.strictEqual(body.action_pricing.unban.price_xtr, 250);

  mod.shopAdminDraft.tiers[0].price_xtr = 120;
  body = methods.shopAdminBuildSaveBody.call(mod, mod.shopAdminDraft);
  assert.strictEqual(body.pricing.mode, 'tiers',
    'an actually changed tier grid is written');
  assert.strictEqual(body.pricing.tiers[0].price_xtr, 120);
}

// ── 2f. Same-value price intent owns dirty/save (ADM03) ─────────────────
const pSameValueIntent = (async function sameValueIntent() {
  function inheritedFixed() {
    return {
      key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
      pricing_mode: 'fixed', price_xtr: 21, pricing_source: 'global_product',
      local_pricing_override: false, price_state: 'configured',
      price_state_raw: 'unset', tiers_supported: false,
    };
  }

  // RED regression: open inherited 21, clear the field and type 21 again.
  // The value equals the inherited snapshot, but the owner explicitly chose
  // it; Save must POST a local fixed price instead of early-closing.
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, inheritedFixed());
  assert.strictEqual(methods.shopAdminDraftDirty.call(ctx), false,
    'opening an inherited price is clean');
  ctx.shopAdminDraft.priceXtr = '';
  methods.shopAdminMarkPriceTouched.call(ctx);
  ctx.shopAdminDraft.priceXtr = '21';
  methods.shopAdminMarkPriceTouched.call(ctx);
  const calls = [];
  ctx.api = async function (path, opts) {
    calls.push({ path: path, opts: opts });
    return { ok: true };
  };
  const saved = await methods.shopAdminSaveProduct.call(ctx);
  assert.strictEqual(saved, true);
  assert.strictEqual(calls.length, 1,
    'Save posts the same-value local price instead of early-closing');
  const body = JSON.parse(calls[0].opts.body);
  assert.strictEqual(calls[0].opts.chatId, -100,
    'the write stays bound to the chat captured at open');
  assert.strictEqual(body.pricing.mode, 'fixed');
  assert.strictEqual(body.pricing.price_xtr, 21);
  assert.strictEqual(ctx.shopAdminDraft, null,
    'only a confirmed server success closes the editor');

  // The same intent must also be visible as unsaved before Save, so the
  // leave guard and close prompt do not silently discard it.
  const intent = baseCtx();
  methods.shopAdminOpenEditor.call(intent, inheritedFixed());
  intent.shopAdminDraft.priceXtr = '21';
  methods.shopAdminMarkPriceTouched.call(intent);
  assert.strictEqual(methods.shopAdminDraftDirty.call(intent), true,
    'typed same-value price is a real unsaved local intent');

  // Negative: open inherited and Save with no input must stay inherited.
  const clean = baseCtx();
  methods.shopAdminOpenEditor.call(clean, inheritedFixed());
  const cleanCalls = [];
  clean.api = async function (path, opts) {
    cleanCalls.push({ path: path, opts: opts });
    return { ok: true };
  };
  const cleanSaved = await methods.shopAdminSaveProduct.call(clean);
  assert.strictEqual(cleanSaved, true);
  assert.strictEqual(cleanCalls.length, 0,
    'no owner input means no local price write');
  assert.strictEqual(clean.shopAdminDraft, null);

  // Explicit 0 / NULL still become an explicit free local value.
  const zero = baseCtx();
  methods.shopAdminOpenEditor.call(zero, inheritedFixed());
  zero.shopAdminDraft.priceXtr = '';
  methods.shopAdminMarkPriceTouched.call(zero);
  zero.shopAdminDraft.priceXtr = '0';
  methods.shopAdminMarkPriceTouched.call(zero);
  const zeroCalls = [];
  zero.api = async function (path, opts) {
    zeroCalls.push({ path: path, opts: opts });
    return { ok: true };
  };
  await methods.shopAdminSaveProduct.call(zero);
  const zeroBody = JSON.parse(zeroCalls[0].opts.body);
  assert.strictEqual(zeroBody.pricing.mode, 'fixed');
  assert.strictEqual(zeroBody.pricing.price_xtr, 0,
    'explicit 0 is an explicit free local value');

  // Same-value tier intent follows the same rule.
  const tiers = baseCtx();
  methods.shopAdminOpenEditor.call(tiers, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: false,
    pricing_source: 'global_product', local_pricing_override: false,
    tiers_supported: true,
    tiers: [{ id: 't1', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, order: 0 }],
  });
  assert.strictEqual(methods.shopAdminDraftDirty.call(tiers), false);
  methods.shopAdminMarkPricingIntent.call(tiers);
  assert.strictEqual(methods.shopAdminDraftDirty.call(tiers), true,
    'a tier input is an explicit local intent even without value change');
  const tierBody = methods.shopAdminBuildSaveBody.call(
    tiers, tiers.shopAdminDraft);
  assert.strictEqual(tierBody.pricing.mode, 'tiers');
  assert.strictEqual(tierBody.pricing.tiers[0].price_xtr, 10);

  // A network error keeps the changed same-value draft and allows retry.
  const net = baseCtx();
  methods.shopAdminOpenEditor.call(net, inheritedFixed());
  net.shopAdminDraft.priceXtr = '21';
  methods.shopAdminMarkPriceTouched.call(net);
  const netDraft = net.shopAdminDraft;
  const netCalls = [];
  let fail = true;
  net.api = async function (path, opts) {
    netCalls.push({ path: path, opts: opts });
    if (fail) {
      const err = new Error('database down');
      err.status = 503;
      throw err;
    }
    return { ok: true };
  };
  const first = await methods.shopAdminSaveProduct.call(net);
  assert.strictEqual(first, false);
  assert.strictEqual(net.shopAdminDraft, netDraft,
    'the changed same-value draft is retained');
  assert.strictEqual(net.shopAdminDraft.saving, false);
  assert.strictEqual(netCalls.length, 1);
  fail = false;
  const second = await methods.shopAdminSaveProduct.call(net);
  assert.strictEqual(second, true, 'retry after a network error succeeds');
  assert.strictEqual(net.shopAdminDraft, null);

  // Scope switch while Save is in flight: the old response must not close
  // the new editor, and its write stays bound to the old chat.
  const race = baseCtx();
  methods.shopAdminOpenEditor.call(race, {
    key: 'task', title: 'Поручение', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', price_xtr: 10, pricing_source: 'chat_product',
    local_pricing_override: true, price_state: 'configured',
    tiers_supported: false,
  });
  race.shopAdminDraft.priceXtr = '11';
  methods.shopAdminMarkPriceTouched.call(race);
  let release;
  const raceCalls = [];
  race.api = function (path, opts) {
    raceCalls.push({ path: path, opts: opts });
    return new Promise(function (resolve) { release = resolve; });
  };
  const pending = methods.shopAdminSaveProduct.call(race);
  assert.strictEqual(race.shopAdminDraft.saving, true);
  race.activeChatId = -200;
  methods.shopAdminOpenEditor.call(race, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', price_xtr: 5, pricing_source: 'global_product',
    local_pricing_override: false, tiers_supported: false,
  });
  const newDraft = race.shopAdminDraft;
  release({ ok: true });
  await pending;
  assert.strictEqual(JSON.parse(raceCalls[0].opts.body).pricing.price_xtr, 11);
  assert.strictEqual(raceCalls[0].opts.chatId, -100,
    'the in-flight save is bound to the chat captured at open');
  assert.strictEqual(race.shopAdminDraft, newDraft,
    'a late save response never closes/replaces the new scope editor');
})();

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
    shopTimersDraft: null,
    shopTimersDraftOriginal: '',
    shopTimersDirty: function () { return false; },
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

  const superseded = methods.loadShopAdminOverview.call(ctx);
  const current = methods.loadShopAdminOverview.call(ctx);
  const active = { kpi: { active_actions: 1 }, actions: [{
    id: 'd1', kind: 'directive', can_cancel: true, state: 'active',
  }] };
  calls[3].d.resolve(active);
  await current;
  calls[2].d.reject({ aborted: true, timeout: true });
  await superseded;
  assert.strictEqual(ctx.shopAdminOverview, active);
  assert.strictEqual(ctx.shopAdminError, '');

  ctx.loadShopAdminOverview = methods.loadShopAdminOverview;
  for (const failure of [{ aborted: true, timeout: true }, { status: 503 }]) {
    const reason = 'Обычная личность восстановлена, но отмену не удалось подтвердить.';
    const requests = [];
    const pendingRefresh = deferred();
    const responses = [{ status: 409, message: reason }, pendingRefresh.promise,
      { kpi: { active_actions: 0 }, actions: [{ ...active.actions[0], state: 'inactive' }] },
      { ok: true }, { kpi: { active_actions: 0 }, actions: [] }];
    ctx.api = async function (path, opts) {
      requests.push([opts.method || 'GET', path]);
      const response = responses.shift();
      if (response.status || response.timeout) throw response;
      return response;
    };
    ctx.shopAdminOverview = active;
    const cancellation = methods.shopAdminCancelAction.call(ctx, active.actions[0]);
    await Promise.resolve();
    assert.strictEqual(ctx.shopAdminLoading, true);
    assert.strictEqual(ctx.shopAdminNotice, reason);
    assert.strictEqual(ctx.shopAdminOverview, null, '409 сразу скрывает старые действия и счётчик');
    pendingRefresh.reject(failure);
    await cancellation;
    assert.strictEqual(ctx.shopAdminNotice, reason);
    assert.strictEqual(ctx.shopAdminOverview, null, 'сбой обновления скрывает старую сводку');
    assert.ok(ctx.shopAdminError);
    assert.strictEqual(ctx.shopAdminLoading, false);
    assert.strictEqual(ctx.shopAdminBusy, '');
    await ctx.loadShopAdminOverview();
    assert.strictEqual(ctx.shopAdminError, '');
    assert.strictEqual(ctx.shopAdminOverview.kpi.active_actions, 0);
    await methods.shopAdminCancelAction.call(ctx, ctx.shopAdminOverview.actions[0]);
    assert.deepStrictEqual(ctx.shopAdminOverview.actions, []);
    const cancel = ['POST', '/api/shop/admin/directives/d1/cancel'];
    const refresh = ['GET', '/api/shop/admin/overview'];
    assert.deepStrictEqual(requests, [cancel, refresh, refresh, cancel, refresh]);
  }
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

// ── 5b. 422 rejection keeps the editor open and the user input ──────────
const p422SaveKeepsDraft = (async function save422KeepsDraft() {
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'moderation', title: 'Управление чатом', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers: [{ id: 'h1', name: 'Час', duration_seconds: 3600,
              price_xtr: 100, order: 0 }],
    actions: [
      { key: 'kick', title: 'Кик', duration_policy: 'fixed_only',
        pricing_source: 'chat_product', pricing_mode: 'fixed',
        price_state: 'configured', price_xtr: 0,
        needs_action_price: false },
      { key: 'unban', title: 'Разбан', duration_policy: 'fixed_only',
        pricing_source: 'chat_product', pricing_mode: 'fixed',
        price_state: 'configured', price_xtr: 300,
        needs_action_price: false },
      { key: 'mute', title: 'Мут', duration_policy: 'tiers',
        pricing_source: 'chat_product', pricing_mode: 'free_upto',
        free_upto_seconds: 86400, price_state: 'configured' },
    ],
  });
  const draft = ctx.shopAdminDraft;
  const unban = methods.shopAdminOneShot.call(ctx, 'unban');
  unban.price_xtr = 250;
  assert.strictEqual(methods.shopAdminDraftDirty.call(ctx), true,
    'the edited one-shot price marks the draft dirty');
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, draft), '',
    'the edited price and the saved 0/300 values are valid input');

  let attempts = 0;
  ctx.api = async function () {
    attempts += 1;
    const err = new Error('rejected');
    err.status = 422;
    err.message = {
      code: 'action_price_invalid', field: 'action_price',
      action: 'unban',
      actions: [{ key: 'unban', title: 'Разбан' }],
      message: 'Разбан: укажите корректную цену.',
    };
    throw err;
  };
  const rejected = await methods.shopAdminSaveProduct.call(ctx);
  assert.strictEqual(rejected, false, '422 returns a failed save');
  assert.strictEqual(attempts, 1);
  assert.strictEqual(ctx.shopAdminDraft, draft,
    '422 does not close the editor');
  assert.strictEqual(draft.saving, false, '422 releases the save lock');
  assert.strictEqual(methods.shopAdminOneShot.call(ctx, 'unban').price_xtr,
    250, 'the entered price is not lost on 422');
  assert.strictEqual(methods.shopAdminOneShot.call(ctx, 'kick').price_xtr,
    0, 'the other explicit free value is not lost');
  assert.strictEqual(draft.error, '',
    'the rejection is shown next to the field, not as a generic banner');
  assert.ok(/Разбан/.test(methods.shopAdminActionError.call(ctx, 'unban')),
    'the exact action field carries the server reason');

  // The owner can correct/retry in the still-open editor.
  ctx.api = async function () { return { ok: true }; };
  const saved = await methods.shopAdminSaveProduct.call(ctx);
  assert.strictEqual(saved, true, 'retry after 422 saves the same draft');
  assert.strictEqual(ctx.shopAdminDraft, null,
    'only a confirmed success closes the editor');
})();

// ── 6. Three-way leave prompt ───────────────────────────────────────────
{
  const ctx = baseCtx();
  const switched = [];
  ctx.setActiveChat = function (id) { switched.push(id); };
  methods.shopAdminOpenEditor.call(ctx, tieredProduct());
  methods.shopAdminSetMode.call(ctx, 'fixed');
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
    pricing_mode: 'tiers', storefront_price_label: 'от 10 ★',
    price_label: '10–20 ★ · 2 тарифа',
    tiers: [{ duration_seconds: 60, price_xtr: 10 }],
  }), 'от 10 ★', 'витрина берёт storefront_price_label сервера');
  assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'tiers',
    tiers: [{ duration_seconds: 60, price_xtr: 10 }],
  }), 'Тарифы', 'B4 RED: без серверной метки нет вычисленной «от N ★»');
  assert.notStrictEqual(methods.shopStorefrontPriceLabel.call({}, {
    pricing_mode: 'tiers',
    tiers: [{ duration_seconds: 60, price_xtr: 10 }],
  }), 'от 10 ★', 'B4: фронт не считает минимум тарифов');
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

// ── 10. HTML contract: simplified editor, one control per user parameter ─
{
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(html.includes(':key="t.id"'),
    'tier rows use a stable id');
  assert.ok(html.includes('data-shop-admin-editor-scope'),
    'one informational chat badge inside the editor');
  assert.ok(html.includes('shopAdminChatTitle()'));
  assert.ok(html.includes('data-shop-admin-enabled'),
    'single availability switch');
  assert.ok(!html.includes('data-shop-admin-enabled-mode'),
    'no inherit/on/off availability select');
  assert.ok(html.includes('data-shop-admin-mode="fixed"'));
  assert.ok(html.includes('data-shop-admin-mode="tiers"'));
  assert.ok(!html.includes('data-shop-admin-mode="inherit"'),
    'inherit is not in the owner editor');
  assert.ok(!html.includes('data-shop-admin-mode="free"'),
    'free is not a separate mode');
  assert.ok(!html.includes('data-shop-admin-tier-free'),
    'no free checkbox');
  assert.ok(!html.includes('data-shop-admin-tier-indefinite'),
    'no indefinite checkbox');
  assert.ok(!html.includes('data-shop-admin-tier-inherit'),
    'no inherit checkbox');
  assert.ok(!html.includes('data-shop-admin-preview-card'),
    'no duplicate preview section');
  assert.ok(!html.includes('data-shop-admin-validation'),
    'no global validation banner');
  assert.ok(!html.includes('shopAdminResetProduct'),
    'no undefined reset button');
  assert.ok(html.includes('data-shop-admin-leave'));
  assert.ok(html.includes('Продолжить редактирование')
    && html.includes('Не сохранять'));
  assert.ok(html.includes('data-shop-admin-save'));
  assert.ok(html.includes('data-shop-admin-help'));
  assert.ok(html.includes('shopAdminDraft.priceXtr'),
    'fixed price is bound to the single draft price field');
  assert.ok(html.includes('data-shop-tier-duration'));
  assert.ok(html.includes('data-shop-tier-price'));
}

// ── 11. Voting timers: editable ranges, inheritance, save contract ──────
const pTimers = (async function timerEditor() {
  const payload = {
    available: true, scope: 'chat', chat_id: -100, inherited: false,
    updated_at: 'rev1',
    actions: [
      { action: 'mute', kind: 'long', label: 'Мут',
        ranges: [[3600, 600], [21600, 1200], [null, 900]],
        indefinite: 1200, inherited: false },
      { action: 'ban', kind: 'long', label: 'Бан',
        ranges: [[3600, 1800], [null, 28800]],
        indefinite: 43200, inherited: true },
      { action: 'kick', kind: 'one_off', label: 'Кик',
        vote_seconds: 3600, inherited: false },
      { action: 'unban', kind: 'reverse', label: 'Разбан',
        vote_seconds: 1800, inherited: true },
    ],
  };
  const ctx = baseCtx();
  ctx.shopTimers = payload;
  ctx.shopTimersDraft = methods.shopTimersBuildDraft.call(ctx, payload);
  ctx.shopTimersDraftOriginal = ctx.shopTimersDraft.original;
  assert.strictEqual(ctx.shopTimersDraft.actions.mute.rows.length, 3);
  assert.strictEqual(methods.shopTimersDirty.call(ctx), false);
  assert.strictEqual(methods.shopTimersCanInherit.call(ctx), true);

  // Add a finite row before the tail; bounds stay ordered and the draft dirty.
  ctx.shopTimersAction = 'mute';
  methods.shopTimersAddRow.call(ctx);
  assert.strictEqual(ctx.shopTimersDraft.actions.mute.rows.length, 4);
  assert.strictEqual(methods.shopTimersDirty.call(ctx), true);
  const rows = ctx.shopTimersDraft.actions.mute.rows;
  assert.strictEqual(rows[rows.length - 1].tail, true,
    'tail stays last');
  const firstBound = methods.shopTimerParse.call(
    ctx, rows[0].bound, rows[0].boundUnit);
  const secondBound = methods.shopTimerParse.call(
    ctx, rows[1].bound, rows[1].boundUnit);
  assert.ok(secondBound > firstBound, 'new bound stays increasing');

  // A duplicate bound is rejected next to the row and keeps the input.
  rows[1].bound = rows[0].bound;
  rows[1].boundUnit = rows[0].boundUnit;
  assert.strictEqual(methods.shopTimersValidate.call(ctx, ctx.shopTimersDraft),
    false);
  assert.ok(/больше предыдущего/.test(rows[1].errorBound));
  assert.strictEqual(rows[1].bound, rows[0].bound,
    'invalid input is preserved for correction');
  rows[1].bound = 5;
  rows[1].boundUnit = 3600;
  assert.strictEqual(methods.shopTimersValidate.call(ctx, ctx.shopTimersDraft),
    true);

  // Dirty timers block a scope switch; stay keeps the draft.
  assert.strictEqual(methods.shopTimersLeaveGuard.call(ctx, 222), false);
  assert.strictEqual(ctx.shopAdminLeavePrompt.target, 'timers');
  methods.shopAdminLeaveStay.call(ctx);
  assert.strictEqual(ctx.shopAdminLeavePrompt, null);
  assert.ok(ctx.shopTimersDraft, 'stay keeps the timer draft');

  // Save sends the whole canonical table to the captured scope + CAS token.
  const sent = [];
  ctx.api = async function (path, opts) {
    sent.push({ path, opts });
    return Object.assign({}, payload, { note: 'Таймеры сохранены.' });
  };
  assert.strictEqual(await methods.shopAdminSaveTimers.call(ctx), true);
  assert.strictEqual(sent.length, 1);
  assert.strictEqual(sent[0].opts.chatId, -100);
  const body = JSON.parse(sent[0].opts.body);
  assert.strictEqual(body.expected_updated_at, 'rev1');
  assert.ok(Array.isArray(body.timers.mute.ranges));
  assert.strictEqual(body.timers.mute.ranges[0][0], 3600);
  assert.strictEqual(body.timers.one_off.kick, 3600);
  assert.strictEqual(body.timers.one_off.unban, 1800);

  // A scope changed mid-edit never writes the draft to another scope.
  ctx.shopTimersDraft.chatId = -100;
  ctx.activeChatId = -200;
  let blockedCalls = 0;
  ctx.api = async function () { blockedCalls += 1; return payload; };
  assert.strictEqual(await methods.shopAdminSaveTimers.call(ctx), false);
  assert.strictEqual(blockedCalls, 0);
  assert.ok(/Область изменилась/.test(ctx.shopTimersError));

  // Restore inheritance is a whole-table delete in the chat scope.
  ctx.activeChatId = -100;
  ctx.shopTimersDraft = methods.shopTimersBuildDraft.call(ctx, payload);
  const restore = [];
  ctx.api = async function (path, opts) {
    restore.push({ path, opts });
    return Object.assign({}, payload, { inherited: true,
      actions: payload.actions.map(function (a) {
        return Object.assign({}, a, { inherited: true });
      }) });
  };
  assert.strictEqual(await methods.shopTimersRestoreInheritance.call(ctx),
    true);
  const restoreBody = JSON.parse(restore[0].opts.body);
  assert.strictEqual(restoreBody.mode, 'inherit');
  assert.strictEqual(restore[0].opts.chatId, -100);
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
    assert.strictEqual(ctx.shopAdminLeavePrompt, null,
      'failure returns to the editor instead of stacking a second modal');
    assert.ok(ctx.shopAdminDraft, 'dirty draft is preserved');
    assert.ok(item.want.test(ctx.shopAdminDraft.error || ''),
      'the save error is visible in the original editor');
    assert.deepStrictEqual(switched, [],
      'the scope never changes when save fails');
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
  assert.strictEqual(ctx.shopAdminLeavePrompt, null,
    'B3: failure closes the prompt and keeps the editor');
  assert.ok(/изменились в другом окне/.test(ctx.shopAdminDraft.error));
  assert.deepStrictEqual(switched, [],
    'B3: failed save does not switch the scope');
  ctx.api = async function () { return { ok: true }; };
  await methods.shopAdminSaveProduct.call(ctx);
  assert.strictEqual(ctx.shopAdminDraft, null,
    'B3: an explicit retry saves and closes the editor');
  assert.deepStrictEqual(switched, [],
    'B3: a direct retry never switches the scope');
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
      shopIntakeIsFree: methods.shopIntakeIsFree,
      shopIntakeStartedNotice: methods.shopIntakeStartedNotice,
      shopPackSize: methods.shopPackSize,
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
  assert.strictEqual(checkoutCta(freeMode), 'Изменить личность');
  assert.strictEqual(checkoutBlocked(freeMode), '');

  const freeTier = { key: 'task', pricing_mode: 'tiers', has_tiers: true,
    default_tier_duration: 3600,
    tiers: [{ duration_seconds: 3600, price_xtr: 0, label: '1 час' }],
    availability: { state: 'available' } };
  assert.strictEqual(checkoutLabel(freeTier), 'Бесплатно',
    'R4-1: явный 0-tier остаётся бесплатным');
  assert.strictEqual(checkoutCta(freeTier), 'Запустить поручение');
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
  assert.strictEqual(checkoutCta(legacyFree), 'Продолжить');
  assert.strictEqual(checkoutBlocked(legacyFree), '');
}

// ── 15. P0 owner defect: dynamic tier name + duration + price rows ────────
function p0Ctx(extra) {
  var ctx = {
    shopSelected: {},
    shopCheckoutProduct: null,
    shopCheckoutTier: null,
    shopCheckoutKind: 'user',
    shopCheckoutBusy: '',
    shopCatalog: { checkout: { state: 'open', paid: true, free: true } },
    shopTierOptions: methods.shopTierOptions,
    shopCheckoutTierOptions: methods.shopCheckoutTierOptions,
    shopTiers: methods.shopTiers,
    shopSelectedTier: methods.shopSelectedTier,
    shopTierIsSelected: methods.shopTierIsSelected,
    shopTierNameLabel: methods.shopTierNameLabel,
    shopTierDurationLabel: methods.shopTierDurationLabel,
    shopTierPriceLabel: methods.shopTierPriceLabel,
    shopTierRowLabel: methods.shopTierRowLabel,
    shopIntakeIsFree: methods.shopIntakeIsFree,
    shopIntakeStartedNotice: methods.shopIntakeStartedNotice,
    shopPackSize: methods.shopPackSize,
    shopTierPrice: methods.shopTierPrice,
    shopIsFree: methods.shopIsFree,
    shopPriceLabel: methods.shopPriceLabel,
    shopProductAvailability: methods.shopProductAvailability,
    shopProductAvailabilityLabel: methods.shopProductAvailabilityLabel,
    shopProductAvailabilityTone: methods.shopProductAvailabilityTone,
    shopCanPurchase: methods.shopCanPurchase,
    shopCheckoutPriceLabel: methods.shopCheckoutPriceLabel,
    shopCheckoutCtaLabel: methods.shopCheckoutCtaLabel,
    shopCheckoutBlocked: methods.shopCheckoutBlocked,
    shopOpenProduct: methods.shopOpenProduct,
    shopOpenAdminTest: methods.shopOpenAdminTest,
    shopSelectTier: methods.shopSelectTier,
    shopStartCheckout: methods.shopStartCheckout,
    shopResetCheckoutOffer: methods.shopResetCheckoutOffer,
    shopNeedsUserInput: function () { return false; },
    shopRequiresPrompt: function () { return false; },
    shopUsesIntake: function () { return false; },
    shopCanAdminRun: function () { return true; },
    shopSetNotice: function (text, kind) {
      ctx.notice = { text: text, kind: kind };
    },
    loadShop: async function () {
      ctx.loadShopCalls = (ctx.loadShopCalls || 0) + 1;
    },
    loadShopOrders: async function () {},
    api: async function (url, opts) {
      ctx.apiCalls = (ctx.apiCalls || 0) + 1;
      ctx.lastPayload = opts && opts.body ? JSON.parse(opts.body) : null;
      if (ctx.apiImpl) return ctx.apiImpl(url, opts);
      return { status: 'noop' };
    },
  };
  return Object.assign(ctx, extra || {});
}

{
  const ctx = p0Ctx();

  // R7: an inherited tier is an effective offer. Its real duration/price are
  // used for display and checkout; the source marker is not a user value.
  const inheritTier = {
    id: 'inh', name: 'Inherited', inherit: true,
    price_xtr: 0, free: true, duration_seconds: 3600,
  };
  const inheritProduct = {
    key: 'inherit', pricing_mode: 'tiers', has_tiers: true,
    default_duration_seconds: 3600, tiers: [inheritTier],
    availability: { state: 'available' },
  };
  const inheritCtx = p0Ctx();
  inheritCtx.shopCheckoutProduct = inheritProduct;
  inheritCtx.shopCheckoutTier = inheritTier;
  assert.strictEqual(
    methods.shopPriceLabel.call(inheritCtx, inheritProduct, inheritTier),
    'Бесплатно', 'R7: inherited effective zero is free');
  assert.strictEqual(
    methods.shopPriceLabel.call(inheritCtx, inheritProduct,
      Object.assign({}, inheritTier, { price_xtr: 25, free: false })),
    '25 ★', 'R7: inherited effective price is shown');
  assert.strictEqual(
    methods.shopPriceLabel.call(inheritCtx, inheritProduct,
      Object.assign({}, inheritTier, { price_xtr: null, free: false })),
    'Недоступно', 'R7: unresolved inherited price is not a technical label');
  // A product whose own mode is unresolved inheritance (invalid config) stays
  // neutral here; the storefront server label/availability owns that state.
  assert.strictEqual(
    methods.shopPriceLabel.call(inheritCtx, {
      key: 'product-inherit', pricing_mode: 'inherit',
      price_xtr: 25, price_label: '25 ★',
      availability: { state: 'available' },
    }), 'Наследует', 'R7-1: product mode inherit remains a neutral state');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(inheritCtx),
    'Бесплатно', 'R7: checkout uses the inherited effective price');
  assert.strictEqual(methods.shopCheckoutCtaLabel.call(inheritCtx),
    'Продолжить', 'R7: inherited free tier is purchasable with a neutral action');
  const paidInheritCtx = Object.assign({}, inheritCtx, {
    shopCheckoutTier: Object.assign({}, inheritTier,
      { price_xtr: 25, free: false }),
  });
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(paidInheritCtx),
    '25 ★', 'R7: paid inherited tier shows its price');
  assert.strictEqual(methods.shopCheckoutCtaLabel.call(paidInheritCtx),
    'Оплатить 25 ★', 'R7: paid inherited tier stays purchasable');
  assert.strictEqual(
    methods.shopCheckoutBlocked.call(inheritCtx, inheritProduct), '',
    'R7: inherited tier does not block checkout');
  assert.strictEqual(
    methods.shopCanPurchase.call(inheritCtx, inheritProduct), true,
    'R7: inherited tier keeps the card purchasable');

  // R7-2 RED: admin editor must preserve server order; explicit reorder wins.
  const orderTiers = [
    { id: 'a', name: 'A', duration_seconds: 3600, price_xtr: 10, order: 3 },
    { id: 'b', name: 'B', duration_seconds: 7200, price_xtr: 20, order: 1 },
    { id: 'c', name: 'C', duration_seconds: 10800, price_xtr: 30, order: 2 },
  ];
  const orderCtx = baseCtx();
  methods.shopAdminOpenEditor.call(orderCtx, {
    key: 'task', title: 'Задача', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    default_duration_seconds: 3600, tiers: orderTiers,
  });
  const orderDraft = orderCtx.shopAdminDraft;
  assert.deepStrictEqual(orderDraft.tiers.map(function (t) { return t.name; }),
    ['B', 'C', 'A'], 'R7-2 RED: admin draft идёт в server order');
  const orderBefore = methods.shopAdminCanonicalTiers.call(
    orderCtx, orderDraft);
  assert.deepStrictEqual(orderBefore.map(function (t) { return t.name; }),
    ['B', 'C', 'A']);
  assert.deepStrictEqual(orderBefore.map(function (t) { return t.order; }),
    [1, 2, 3], 'R7-2: unchanged save сохраняет order');
  methods.shopAdminMoveTier.call(orderCtx, 1, -1);
  const orderAfter = methods.shopAdminCanonicalTiers.call(
    orderCtx, orderDraft);
  assert.deepStrictEqual(orderAfter.map(function (t) { return t.name; }),
    ['C', 'B', 'A'], 'R7-2: explicit reorder меняет порядок');
  assert.deepStrictEqual(orderAfter.map(function (t) { return t.order; }),
    [0, 1, 2], 'R7-2: explicit reorder переписывает order');

  // R8-1: absent order (CORE-less backend sends order:null) must not create
  // a duplicate order or move a newly added tier into the middle.
  const nullOrderTiers = [
    { id: 'n-a', name: 'A', duration_seconds: 3600, price_xtr: 10 },
    { id: 'n-b', name: 'B', duration_seconds: 7200, price_xtr: 20 },
    { id: 'n-c', name: 'C', duration_seconds: 10800, price_xtr: 30 },
  ];
  const nullCtx = baseCtx();
  methods.shopAdminOpenEditor.call(nullCtx, {
    key: 'null-order', title: 'Без order', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    default_duration_seconds: 3600, tiers: nullOrderTiers,
  });
  const nullDraft = nullCtx.shopAdminDraft;
  assert.deepStrictEqual(
    nullDraft.tiers.map(function (t) { return t.name; }),
    ['A', 'B', 'C'], 'R8-1 RED: null order сохраняет серверный порядок');
  methods.shopAdminAddTier.call(nullCtx, nullDraft);
  nullDraft.tiers[3].name = 'NEW';
  const nullCanon = methods.shopAdminCanonicalTiers.call(nullCtx, nullDraft);
  assert.strictEqual(nullCanon[3].name, 'NEW');
  const nullOrders = nullCanon.map(function (t) { return t.order; });
  assert.strictEqual(
    new Set(nullOrders).size, nullOrders.length,
    'R8-1 RED: null/absent order не создаёт дубли order');
  const nullPublic = methods.shopTiers.call(nullCtx, {
    key: 'null-order', pricing_mode: 'tiers', has_tiers: true,
    tiers: nullCanon,
  });
  assert.deepStrictEqual(
    nullPublic.map(function (t) { return t.name; }),
    ['A', 'B', 'C', 'NEW'],
    'R8-1 RED: новый тариф остаётся последним при order:null');

  // R8-1: mixed explicit/absent payload. An unchanged save must neither
  // reverse the public order nor discard the explicit order.
  const mixedTiers = [
    { id: 'm-a', name: 'A', duration_seconds: 3600, price_xtr: 10, order: 5 },
    { id: 'm-b', name: 'B', duration_seconds: 7200, price_xtr: 20 },
  ];
  const mixedCtx = baseCtx();
  methods.shopAdminOpenEditor.call(mixedCtx, {
    key: 'mixed-order', title: 'Смешанный order', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    default_duration_seconds: 3600, tiers: mixedTiers,
  });
  const mixedDraft = mixedCtx.shopAdminDraft;
  assert.deepStrictEqual(
    mixedDraft.tiers.map(function (t) { return t.name; }),
    ['A', 'B']);
  const mixedCanon = methods.shopAdminCanonicalTiers.call(
    mixedCtx, mixedDraft);
  assert.strictEqual(mixedCanon[0].order, 5,
    'R8-1: явный order сохраняется при смешанном payload');
  assert.ok(mixedCanon[1].order > 5,
    'R8-1: отсутствующий order встаёт после максимума');
  const mixedPublic = methods.shopTiers.call(mixedCtx, {
    key: 'mixed-order', pricing_mode: 'tiers', has_tiers: true,
    tiers: mixedCanon,
  });
  assert.deepStrictEqual(
    mixedPublic.map(function (t) { return t.name; }), ['A', 'B'],
    'R8-1 RED: неизменённое сохранение не переворачивает порядок');

  // R8-1: an explicit reorder still wins over the raw order values.
  methods.shopAdminMoveTier.call(mixedCtx, 1, -1);
  const mixedReordered = methods.shopAdminCanonicalTiers.call(
    mixedCtx, mixedDraft);
  assert.deepStrictEqual(
    mixedReordered.map(function (t) { return t.name; }), ['B', 'A'],
    'R8-1: явный reorder меняет порядок');
  const mixedReorderPublic = methods.shopTiers.call(mixedCtx, {
    key: 'mixed-order', pricing_mode: 'tiers', has_tiers: true,
    tiers: mixedReordered,
  });
  assert.deepStrictEqual(
    mixedReorderPublic.map(function (t) { return t.name; }), ['B', 'A'],
    'R8-1: reorder доходит до публичного порядка');

  // R7-3: on the pre-P0 app.js `shopTiers` is absent; fail with a behavioral
  // assertion instead of `TypeError: ... reading 'call'`.
  assert.strictEqual(typeof methods.shopTiers, 'function',
    'R7-3 RED: dynamic tier view-model отсутствует');

  // R7-2: admin order matches public card/checkout order.
  const publicOrder = methods.shopTiers.call(ctx, {
    key: 'order-public', pricing_mode: 'tiers', has_tiers: true, tiers: orderTiers,
  });
  assert.deepStrictEqual(publicOrder.map(function (t) { return t.name; }),
    ['B', 'C', 'A'], 'R7-2: card/checkout используют тот же order');

  // 1) Fully dynamic tier counts: 1/2/3/6, no four-row preset assumption.
  [1, 2, 3, 6].forEach(function (count) {
    var tiers = [];
    for (var i = 0; i < count; i++) {
      tiers.push({
        id: 'dyn-' + count + '-' + i,
        name: 'Тариф ' + count + '/' + i,
        duration_seconds: (i + 1) * 3600,
        price_xtr: (i + 1) * 10,
      });
    }
    var product = {
      key: 'dyn-' + count, pricing_mode: 'tiers', has_tiers: true,
      default_duration_seconds: 3600, tiers: tiers,
      availability: { state: 'available' },
    };
    var rows = methods.shopTiers.call(ctx, product);
    assert.strictEqual(rows.length, count,
      'P0: число тарифов приходит из payload, не из пресета');
    rows.forEach(function (row, i) {
      assert.strictEqual(row.name, 'Тариф ' + count + '/' + i);
      assert.strictEqual(row.durationLabel, (i + 1) + ' ч.',
        'P0: длительность видна вместе с именем');
      assert.strictEqual(row.priceLabel, ((i + 1) * 10) + ' ★',
        'P0: цена видна вместе с именем и сроком');
    });
  });

  // 2) Same name, different durations: name never hides duration.
  const sameName = {
    key: 'same-name', pricing_mode: 'tiers', has_tiers: true,
    tiers: [
      { id: 'same-1', name: 'Одинаковое', duration_seconds: 3600, price_xtr: 10 },
      { id: 'same-2', name: 'Одинаковое', duration_seconds: 7200, price_xtr: 20 },
    ],
  };
  const sameRows = methods.shopTiers.call(ctx, sameName);
  assert.strictEqual(sameRows[0].name, sameRows[1].name);
  assert.notStrictEqual(sameRows[0].durationLabel, sameRows[1].durationLabel);
  assert.strictEqual(sameRows[0].durationLabel, '1 ч.');
  assert.strictEqual(sameRows[1].durationLabel, '2 ч.');

  // 3) zero / NULL-free / unknown / indefinite / inherit.
  const priceRows = methods.shopTiers.call(ctx, {
    key: 'prices', pricing_mode: 'tiers', has_tiers: true,
    tiers: [
      { id: 'z', name: 'Zero', duration_seconds: 3600, price_xtr: 0 },
      { id: 'nf', name: 'NullFree', duration_seconds: 7200,
        price_xtr: null, free: true },
      { id: 'nu', name: 'NullUnknown', duration_seconds: 10800,
        price_xtr: null },
      { id: 'indef', name: 'Indefinite', indefinite: true,
        duration_seconds: null, price_xtr: 25 },
      { id: 'inh', name: 'Inherited', duration_seconds: 3600,
        inherit: true, price_xtr: 0, free: true, indefinite: true },
    ],
  });
  const byId = {};
  priceRows.forEach(function (row) { byId[row.id] = row; });
  assert.strictEqual(byId.z.priceLabel, 'Бесплатно');
  assert.strictEqual(byId.z.free, true);
  assert.strictEqual(byId.nf.priceLabel, 'Бесплатно', 'NULL+free = бесплатно');
  assert.strictEqual(byId.nf.free, true);
  assert.strictEqual(byId.nu.priceLabel, 'Цена не указана',
    'NULL без free — нейтральное состояние, не 0');
  assert.strictEqual(byId.nu.free, false);
  assert.strictEqual(byId.indef.durationLabel, 'Бессрочно');
  assert.strictEqual(byId.indef.priceLabel, '25 ★');
  assert.strictEqual(byId.inh.priceLabel, 'Бесплатно',
    'R7: effective price is shown, not the source marker');
  assert.strictEqual(byId.inh.inherit, true);
  assert.strictEqual(byId.inh.free, true);
  assert.strictEqual(byId.inh.durationLabel, 'Бессрочно',
    'R7: effective duration is shown, not "Наследует"');

  // 4) Explicit order is respected; absent order keeps server order.
  const ordered = methods.shopTiers.call(ctx, {
    key: 'ordered', pricing_mode: 'tiers', has_tiers: true,
    tiers: [
      { id: 'o-a', name: 'A', duration_seconds: 3600, price_xtr: 10, order: 3 },
      { id: 'o-b', name: 'B', duration_seconds: 7200, price_xtr: 20, order: 1 },
      { id: 'o-c', name: 'C', duration_seconds: 10800, price_xtr: 30, order: 2 },
    ],
  });
  assert.deepStrictEqual(ordered.map(function (r) { return r.name; }),
    ['B', 'C', 'A'], 'P0: order из payload меняет порядок');
  const serverOrder = methods.shopTiers.call(ctx, {
    key: 'server-order', pricing_mode: 'tiers', has_tiers: true,
    tiers: [
      { id: 's-a', name: 'First', duration_seconds: 7200, price_xtr: 20 },
      { id: 's-b', name: 'Second', duration_seconds: 3600, price_xtr: 10 },
    ],
  });
  assert.deepStrictEqual(serverOrder.map(function (r) { return r.name; }),
    ['First', 'Second'], 'P0: без order сохраняется серверный порядок');

  // 5) Invalid/unknown values stay neutral, never free or a raw price.
  const invalidRows = methods.shopTiers.call(ctx, {
    key: 'invalid-tiers', pricing_mode: 'tiers', has_tiers: true,
    tiers: [
      { id: 'neg', name: 'Negative', duration_seconds: 3600, price_xtr: -5 },
      { id: 'abc', name: 'Abc', duration_seconds: 7200, price_xtr: 'abc' },
      { id: 'nodur', name: 'NoDuration', duration_seconds: null },
    ],
  });
  const invById = {};
  invalidRows.forEach(function (row) { invById[row.id] = row; });
  assert.strictEqual(invById.neg.priceLabel, 'Цена не указана');
  assert.strictEqual(invById.abc.priceLabel, 'Цена не указана');
  assert.strictEqual(invById.nodur.durationLabel, 'Срок не указан');

  // 6) Admin CRUD/reorder is dynamic and carries all forward fields.
  const adminCtx = baseCtx();
  methods.shopAdminOpenEditor.call(adminCtx, {
    key: 'task', title: 'Поручение', enabled: true,
    pricing_mode: 'tiers', pricing_source: 'chat_action',
    has_tiers: true, tiers_raw_present: true,
    tiers_supported: true, supports_indefinite: true,
    default_duration_seconds: 3600,
    tiers: [
      { id: 'srv-1', name: 'Быстрый', duration_seconds: 600,
        price_xtr: 10, order: 1 },
      { id: 'srv-2', name: 'Долгий', duration_seconds: 86400,
        price_xtr: 100, order: 2 },
    ],
  });
  const adminDraft = adminCtx.shopAdminDraft;
  assert.strictEqual(adminDraft.tiers.length, 2);
  assert.strictEqual(adminDraft.tiers[0].name, 'Быстрый');
  assert.strictEqual(adminDraft.tiers[1].name, 'Долгий');
  methods.shopAdminAddTier.call(adminCtx, adminDraft);
  assert.strictEqual(adminDraft.tiers.length, 3, 'P0: добавление строки');
  adminDraft.tiers[2].name = 'Бессрочный';
  adminDraft.tiers[2].price_xtr = '';
  assert.strictEqual(
    methods.shopAdminValidateDraft.call(adminCtx, adminDraft), '',
    'P0: indefinite + explicit empty price=free');
  let canon = methods.shopAdminCanonicalTiers.call(adminCtx, adminDraft);
  assert.strictEqual(canon[2].name, 'Бессрочный');
  assert.strictEqual(canon[2].indefinite, true);
  assert.strictEqual(canon[2].duration_seconds, null);
  assert.strictEqual(canon[2].price_xtr, 0);
  assert.ok(!('free' in canon[2]));
  assert.strictEqual(canon[2].order, 3,
    'P0: новый тариф добавляется после серверного order');
  methods.shopAdminMoveTier.call(adminCtx, 2, -1);
  canon = methods.shopAdminCanonicalTiers.call(adminCtx, adminDraft);
  assert.deepStrictEqual(canon.map(function (t) { return t.name; }),
    ['Быстрый', 'Бессрочный', 'Долгий'],
    'P0: порядок сохраняется и уходит в payload');
  assert.deepStrictEqual(canon.map(function (t) { return t.order; }), [0, 1, 2]);
  adminDraft.tiers[0].price_xtr = '';
  assert.strictEqual(
    methods.shopAdminValidateDraft.call(adminCtx, adminDraft), '',
    'P0: empty price is free');
  canon = methods.shopAdminCanonicalTiers.call(adminCtx, adminDraft);
  assert.strictEqual(canon[0].price_xtr, 0);
  methods.shopAdminRemoveTier.call(adminCtx, 2);
  assert.strictEqual(adminDraft.tiers.length, 2, 'P0: удаление строки');
  const body = methods.shopAdminBuildSaveBody.call(adminCtx, adminDraft);
  assert.strictEqual(body.pricing.tiers.length, 2);
  assert.ok(body.pricing.tiers[0].name);
  assert.ok('enabled' in body.pricing.tiers[0]);
  assert.ok(!('free' in body.pricing.tiers[0]));
  assert.ok(!('inherit' in body.pricing.tiers[0]));

  const shopHtml = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  ['data-shop-tier-name', 'data-shop-tier-duration', 'data-shop-tier-price',
    'v-model="t.name"', 'v-model="t.duration_value"'].forEach(function (marker) {
    assert.ok(shopHtml.indexOf(marker) >= 0,
      'P0 HTML: редактор тарифа содержит ' + marker);
  });
  ['data-shop-admin-tier-free', 'data-shop-admin-tier-indefinite',
    'data-shop-admin-tier-inherit', 'data-shop-tier-enabled'].forEach(
    function (marker) {
      assert.ok(shopHtml.indexOf(marker) < 0,
        'P0 HTML: удалён старый элемент ' + marker);
    });

  // 7) Order confirmation separates name, duration and price; admin keeps
  //    the public tariff visible.
  const checkoutCtx = p0Ctx();
  const confirmationProduct = {
    key: 'personality', title: 'Личность', pricing_mode: 'tiers',
    has_tiers: true, default_duration_seconds: 3600,
    availability: { state: 'available' },
    tiers: [
      { id: 'hour', name: 'Час', duration_seconds: 3600, price_xtr: 25 },
      { id: 'day', name: 'День', duration_seconds: 86400, price_xtr: 100 },
    ],
  };
  methods.shopOpenProduct.call(checkoutCtx, confirmationProduct);
  assert.strictEqual(checkoutCtx.shopCheckoutTier.name, 'Час');
  assert.strictEqual(checkoutCtx.shopCheckoutTier.durationLabel, '1 ч.');
  assert.strictEqual(checkoutCtx.shopCheckoutTier.priceLabel, '25 ★');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(checkoutCtx), '25 ★');
  checkoutCtx.shopCheckoutKind = 'admin';
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(checkoutCtx),
    '25 ★', 'P0: админ-запуск показывает реальный публичный тариф');
  assert.strictEqual(checkoutCtx.shopCheckoutTier.priceLabel, '25 ★',
    'P0: публичный тариф не скрыт админ-режимом');
  checkoutCtx.shopCheckoutKind = 'user';
  methods.shopSelectTier.call(checkoutCtx, checkoutCtx.shopCheckoutProduct,
    methods.shopTiers.call(checkoutCtx, confirmationProduct)[1]);
  assert.strictEqual(checkoutCtx.shopCheckoutTier.name, 'День');
  assert.strictEqual(checkoutCtx.shopCheckoutTier.durationLabel, '1 дн.');
  assert.strictEqual(checkoutCtx.shopCheckoutTier.priceLabel, '100 ★');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(checkoutCtx), '100 ★');

  // Snapshot: a concurrent catalog mutation must not change the open window.
  confirmationProduct.tiers[0].price_xtr = 999;
  confirmationProduct.tiers[1].price_xtr = 999;
  confirmationProduct.price_xtr = 999;
  assert.strictEqual(checkoutCtx.shopCheckoutProduct.tiers[0].price_xtr, 25,
    'P0: окно подтверждения держит snapshot');
  assert.strictEqual(checkoutCtx.shopCheckoutProduct.tiers[1].price_xtr, 100);
  assert.strictEqual(checkoutCtx.shopCheckoutTier.priceLabel, '100 ★');

  // 8) Product-level availability: one state, vote readiness fails safe.
  assert.strictEqual(methods.shopProductAvailability.call(ctx, {
    availability: { state: 'available' },
  }).state, 'available');
  assert.strictEqual(methods.shopProductAvailability.call(ctx, {
    availability: { state: 'available' },
  }).blocking, false);
  const unavailable = methods.shopProductAvailability.call(ctx, {
    availability: { state: 'unavailable',
      reason_labels: ['голосование недоступно'] },
  });
  assert.strictEqual(unavailable.blocking, true);
  assert.ok(/голосование недоступно/.test(unavailable.label));
  assert.strictEqual(methods.shopProductAvailability.call(ctx, {}).state,
    'unknown', 'P0: без server availability нет выдуманного «Доступно»');
  const voteUnknown = methods.shopProductAvailability.call(ctx, {
    requires_vote: true, availability: { state: 'available' },
  });
  assert.strictEqual(voteUnknown.blocking, true,
    'P0: vote readiness без подтверждения не считается available');
  assert.ok(/голосован/i.test(voteUnknown.label));
  assert.strictEqual(methods.shopProductAvailability.call(ctx, {
    requires_vote: true, vote_ready: true,
    availability: { state: 'available' },
  }).state, 'available');
  const voteProduct = {
    key: 'moderation', requires_vote: true,
    availability: { state: 'available' },
    pricing_mode: 'tiers', has_tiers: true,
    tiers: [{ id: 'v1', name: 'Голос', duration_seconds: 3600,
      price_xtr: 10 }],
  };
  const voteRows = methods.shopTiers.call(ctx, voteProduct);
  assert.ok(!/голосован/i.test(
    voteRows[0].name + voteRows[0].durationLabel + voteRows[0].priceLabel),
  'P0: длинная причина доступности не дублируется в каждой строке тарифа');
  const blockedCtx = p0Ctx();
  blockedCtx.shopCheckoutProduct = voteProduct;
  blockedCtx.shopCheckoutTier = methods.shopSelectedTier.call(
    blockedCtx, voteProduct);
  assert.ok(/голосован/i.test(
    methods.shopCheckoutBlocked.call(blockedCtx, voteProduct)),
  'P0: vote-unready один раз блокирует checkout');
  assert.strictEqual(methods.shopCheckoutCtaLabel.call(blockedCtx),
    'Покупка недоступна', 'P0: CTA не обещает покупку при vote-unready');

  const adminRunCtx = p0Ctx();
  const adminProduct = {
    key: 'personality', title: 'Личность', pricing_mode: 'tiers',
    has_tiers: true, default_duration_seconds: 3600,
    availability: { state: 'available' },
    tiers: [
      { id: 'hour', name: 'Час', duration_seconds: 3600, price_xtr: 25 },
      { id: 'day', name: 'День', duration_seconds: 86400, price_xtr: 100 },
    ],
  };
  methods.shopOpenAdminTest.call(adminRunCtx, adminProduct);
  assert.strictEqual(adminRunCtx.shopCheckoutKind, 'admin');
  assert.strictEqual(methods.shopCheckoutPriceLabel.call(adminRunCtx),
    '25 ★', 'P0: админ-запуск показывает реальный публичный тариф');
  assert.strictEqual(adminRunCtx.shopCheckoutTier.priceLabel, '25 ★',
    'P0: админ-запуск не скрывает публичный тариф');
}

// ── 16. P0 stale/concurrent checkout: CAS + fail-closed ──────────────────
const pP0CheckoutCas = (async function checkoutCas() {
  const ctx = p0Ctx();
  const product = {
    key: 'personality', title: 'Личность', pricing_mode: 'fixed',
    price_xtr: 25, availability: { state: 'available' },
    revision: 'rev-1', updated_at: '2026-01-01T00:00:00Z',
  };
  ctx.shopCheckoutProduct = product;
  ctx.lastPayload = null;
  for (const status of ['invoice_created', 'authorized_unpaid', 'error']) {
    for (const stage of ['checkout', 'orders', 'current']) {
      if (status === 'error' && stage !== 'checkout') continue;
      let release, markLoading;
      const hold = new Promise(resolve => { release = resolve; });
      const loading = new Promise(resolve => { markLoading = resolve; });
      const invoices = [];
      const card = p0Ctx({
        shopCheckoutDisabled: methods.shopCheckoutDisabled,
        shopCheckoutBlockedReason: methods.shopCheckoutBlockedReason,
        shopCloseCheckout: methods.shopCloseCheckout,
        shopMode: 'store', shopUserTab: 'store',
        shopOpenInvoice: link => invoices.push(link),
        async apiImpl() {
          if (stage === 'checkout') await hold;
          if (status === 'error') throw new Error('old request failed');
          return { status, invoice_link: 'invoice-1' };
        },
        async loadShopOrders() { markLoading(); await hold; },
      });
      card.shopOpenProduct(product);
      const pending = methods.shopConfirmCheckout.call(card);
      assert.strictEqual(card.apiCalls, 1);
      if (stage === 'orders') await Promise.race([loading, pending]);
      if (stage !== 'current') {
        card.shopOpenProduct(product); // same key, different window
        card.shopSetNotice('new', 'info');
        card.shopLastOrder = null;
      }
      const next = card.shopCheckoutProduct;
      release();
      await pending;
      assert.deepStrictEqual(invoices, status === 'invoice_created' && stage !== 'checkout'
        ? ['invoice-1'] : []);
      assert.strictEqual(card.shopCheckoutProduct, stage === 'current' ? null : next);
      assert.strictEqual(card.shopUserTab, stage === 'current' ? 'orders' : 'store');
      assert.strictEqual(card.shopCheckoutBusy, '');
      if (stage !== 'current') {
        assert.strictEqual(card.notice.text, 'new');
        assert.strictEqual(card.shopLastOrder, null);
      }
    }
  }
  // Keep a failed cancellation retryable, without reviving a superseded card.
  for (const result of ['cancelled', 'error', 'current', 'retry']) {
    let finish;
    const card = p0Ctx({
      shopCloseCheckout: methods.shopCloseCheckout,
      apiImpl: () => new Promise((resolve, reject) => {
        finish = () => result === 'error' || result === 'retry' ? reject(new Error()) : resolve({status: 'cancelled'});
      }),
    });
    card.shopOpenProduct({key: 'moderation'});
    card.shopIntake = { session_id: 'old' };
    const pending = methods.shopCancelIntake.call(card);
    if (result !== 'current' && result !== 'retry') card.shopOpenProduct(product);
    const next = card.shopCheckoutProduct;
    finish();
    await pending;
    assert.strictEqual(card.shopCheckoutProduct, result === 'current' ? null : next);
    if (result === 'retry') assert.strictEqual(card.shopIntake.session_id, 'old');
    assert.strictEqual(card.shopIntakeBusy, false);
  }
  await methods.shopStartCheckout.call(ctx, product, 'user');
  assert.strictEqual(ctx.lastPayload.expected_config_revision, 'rev-1');
  assert.strictEqual(ctx.lastPayload.expected_updated_at,
    '2026-01-01T00:00:00Z');

  const tierCtx = p0Ctx();
  const tierProduct = {
    key: 'task', title: 'Поручение', pricing_mode: 'tiers',
    has_tiers: true, default_duration_seconds: 3600,
    revision: 'rev-2', availability: { state: 'available' },
    tiers: [{ id: 'srv-tier-1', name: 'Смена', duration_seconds: 3600,
      price_xtr: 50 }],
  };
  tierCtx.shopCheckoutProduct = tierProduct;
  tierCtx.shopCheckoutTier = methods.shopSelectedTier.call(
    tierCtx, tierProduct);
  await methods.shopStartCheckout.call(tierCtx, tierProduct, 'user');
  assert.strictEqual(tierCtx.lastPayload.tier_id, 'srv-tier-1');
  assert.strictEqual(tierCtx.lastPayload.duration_seconds, 3600);
  assert.strictEqual(tierCtx.lastPayload.expected_config_revision, 'rev-2');

  // 409: one attempt, fail closed, refresh catalog, never retry old price.
  const conflict = p0Ctx();
  conflict.shopCheckoutProduct = product;
  conflict.apiImpl = function () {
    const err = new Error('conflict');
    err.status = 409;
    throw err;
  };
  const conflictResp = await methods.shopStartCheckout.call(
    conflict, product, 'user');
  assert.strictEqual(conflictResp, null);
  assert.strictEqual(conflict.apiCalls, 1, 'P0: 409 не повторяется сам');
  assert.strictEqual(conflict.loadShopCalls, 1,
    'P0: после 409 каталог перечитывается');
  assert.ok(/изменились/i.test(conflict.notice.text));
  assert.ok(/Оплата не/i.test(conflict.notice.text));

  // The real API adapter stores a JSON error detail in ApiError.message.
  // Render a reason from the server code, not the raw machine code or a
  // client guess about whether price, duration, or availability changed.
  const reasonedConflict = p0Ctx();
  reasonedConflict.shopCheckoutProduct = product;
  reasonedConflict.apiImpl = function () {
    const err = new Error('request failed');
    err.status = 409;
    err.message = { code: 'config_revision_conflict',
                    current_config_revision: 'rev-2' };
    throw err;
  };
  await methods.shopStartCheckout.call(reasonedConflict, product, 'user');
  assert.ok(/настройки товара изменились/i.test(reasonedConflict.notice.text),
    reasonedConflict.notice.text);
  assert.ok(/Оплата не начата/.test(reasonedConflict.notice.text)
    && /Звёзды не списывались/.test(reasonedConflict.notice.text),
  reasonedConflict.notice.text);
  assert.ok(!/config_revision_conflict|current_config_revision/.test(
    reasonedConflict.notice.text), 'technical conflict code stays hidden');

  // Stale status is also fail-closed, not a silent old-price order.
  const stale = p0Ctx();
  stale.shopCheckoutProduct = product;
  stale.apiImpl = async function () { return { status: 'stale' }; };
  const staleResp = await methods.shopStartCheckout.call(
    stale, product, 'user');
  assert.strictEqual(stale.apiCalls, 1);
  assert.strictEqual(stale.loadShopCalls, 1);
  assert.ok(/изменились/i.test(stale.notice.text));
  assert.strictEqual(staleResp && staleResp.status, 'stale');

  for (const status of ['stale', 409, 412]) {
    const card = p0Ctx();
    card.shopOpenProduct(tierProduct);
    assert.strictEqual(card.shopCheckoutCtaLabel(), 'Оплатить 50 ★');
    card.apiImpl = async function () {
      if (typeof status === 'number') throw { status };
      return { status };
    };
    // Hold the refresh to exercise a second click before new terms arrive.
    let finishRefresh;
    const refreshing = new Promise(started => {
      card.loadShop = () => new Promise(resolve => {
        finishRefresh = resolve;
        started();
      });
    });
    const pending = card.shopStartCheckout(card.shopCheckoutProduct, 'user');
    await Promise.race([refreshing, pending]);
    assert.strictEqual(typeof finishRefresh, 'function');
    assert.strictEqual(card.shopCheckoutProduct, null, String(status));
    assert.strictEqual(card.shopCheckoutTier, null);
    assert.strictEqual(card.shopCatalog, null, 'no stale card during refresh');
    finishRefresh(); // no catalog returned, as after a failed reload
    await pending;
    await methods.shopConfirmCheckout.call(card);
    assert.strictEqual(card.apiCalls, 1);
    assert.ok(/Звёзды не списывались/.test(card.notice.text));
  }
})();

const pLiveFiniteGate = (async function liveFiniteGate() {
  const ctx = baseCtx({
    api: async function () { ctx.calls += 1; return { ok: true }; },
  });
  ctx.calls = 0;
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'personality', title: 'Личность', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers_supported: true, supports_indefinite: false,
    tiers: [{ id: 'p1', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, order: 0 }],
  });
  // A new finite-only row starts empty; no silent 1-hour default.
  methods.shopAdminAddTier.call(ctx, ctx.shopAdminDraft);
  const added = ctx.shopAdminDraft.tiers[ctx.shopAdminDraft.tiers.length - 1];
  assert.strictEqual(added.duration_value, '');
  ctx.shopAdminDraft.tiers[0].duration_value = '';
  ctx.shopAdminDraft.tiers[0].price_xtr = '';
  const before = ctx.calls;
  const saved = await methods.shopAdminSaveProduct.call(ctx);
  assert.strictEqual(saved, false, 'empty finite term blocks Save');
  assert.strictEqual(ctx.calls, before,
    'no save request when a finite-only term is empty');
  assert.ok(methods.shopAdminTierError.call(
    ctx, ctx.shopAdminDraft.tiers[0].id, 'duration'),
  'inline duration error is shown');

  // A missing profile is not misreported as a concurrent-edit conflict.
  assert.ok(/создать настройки чата/i.test(
    methods.shopAdminSaveErrorMessage.call({}, {
      status: 409,
      message: { code: 'conflict', current_updated_at: null },
    })));
})();

function moderationActionProduct(action, extra) {
  const item = Object.assign({
    key: 'kick', title: 'Кик', duration_policy: 'fixed_only',
    pricing_source: 'global_product', pricing_mode: 'fixed',
    price_state: 'configured', price_xtr: 3,
    needs_action_price: false, price_parameter:
      'shop.moderation.actions.kick.price_xtr',
  }, action || {});
  item.inherits = String(item.pricing_source).indexOf('global_') === 0;
  const product = {
    key: 'moderation', title: 'Управление чатом', enabled: true,
    pricing_mode: 'fixed', pricing_source: 'global_product',
    price_xtr: 3, price_state: 'configured', has_tiers: false,
    tiers: [], tiers_raw_present: false, tiers_supported: true,
    supports_indefinite: false,
    actions: [item],
  };
  return Object.assign(product, extra || {});
}

const pFixedActionScope = (async function fixedActionScope() {
  // Chat scope + global_action is an inherited global setting, not a local
  // action override. Saving must keep it inherited (no frozen 7).
  const chat = baseCtx();
  methods.shopAdminOpenEditor.call(chat, moderationActionProduct({
    pricing_source: 'global_action', pricing_mode: 'fixed',
    price_state: 'configured', price_xtr: 7,
  }));
  let row = methods.shopAdminOneShot.call(chat, 'kick');
  assert.strictEqual(row.inherited, true,
    'chat + global_action must render an inherited global one-shot');
  let body = methods.shopAdminBuildSaveBody.call(chat, chat.shopAdminDraft);
  assert.strictEqual(body.action_pricing.kick, undefined,
    'an unchanged inherited global one-shot must not be frozen locally');

  // Reopening the saved/inherited payload keeps the inherited source.
  methods.shopAdminOpenEditor.call(chat, moderationActionProduct({
    pricing_source: 'global_action', pricing_mode: 'fixed',
    price_state: 'configured', price_xtr: 7,
  }));
  row = methods.shopAdminOneShot.call(chat, 'kick');
  assert.strictEqual(row.inherited, true);
  body = methods.shopAdminBuildSaveBody.call(chat, chat.shopAdminDraft);
  assert.strictEqual(body.action_pricing.kick, undefined);

  // A later global price change propagates: the chat draft shows the new
  // inherited value and does not retain the old value as its own.
  methods.shopAdminOpenEditor.call(chat, moderationActionProduct({
    pricing_source: 'global_action', pricing_mode: 'fixed',
    price_state: 'configured', price_xtr: 9,
  }));
  row = methods.shopAdminOneShot.call(chat, 'kick');
  assert.strictEqual(row.inherited, true);
  assert.notStrictEqual(row.price_xtr, 7);
  body = methods.shopAdminBuildSaveBody.call(chat, chat.shopAdminDraft);
  assert.strictEqual(body.action_pricing.kick, undefined);

  // Chat + global_action free0 is inheritance, not a local free override.
  methods.shopAdminOpenEditor.call(chat, moderationActionProduct({
    pricing_source: 'global_action', pricing_mode: 'free',
    price_state: 'configured', price_xtr: 0,
  }));
  row = methods.shopAdminOneShot.call(chat, 'kick');
  assert.strictEqual(row.inherited, true);
  body = methods.shopAdminBuildSaveBody.call(chat, chat.shopAdminDraft);
  assert.strictEqual(body.action_pricing.kick, undefined);

  // Chat + chat_action is the real local override and stays fixed.
  methods.shopAdminOpenEditor.call(chat, moderationActionProduct({
    pricing_source: 'chat_action', pricing_mode: 'fixed',
    price_state: 'configured', price_xtr: 5,
  }));
  row = methods.shopAdminOneShot.call(chat, 'kick');
  assert.strictEqual(row.inherited, false);
  assert.strictEqual(row.price_xtr, 5);
  body = methods.shopAdminBuildSaveBody.call(chat, chat.shopAdminDraft);
  assert.strictEqual(body.action_pricing.kick.price_xtr, 5);

  // Global scope: global_action is an own setting and is written explicitly.
  const globalCtx = baseCtx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(globalCtx, moderationActionProduct({
    pricing_source: 'global_action', pricing_mode: 'fixed',
    price_state: 'configured', price_xtr: 7,
  }));
  row = methods.shopAdminOneShot.call(globalCtx, 'kick');
  assert.strictEqual(row.inherited, false);
  body = methods.shopAdminBuildSaveBody.call(
    globalCtx, globalCtx.shopAdminDraft);
  assert.strictEqual(body.action_pricing.kick.price_xtr, 7);

  methods.shopAdminOpenEditor.call(globalCtx, moderationActionProduct({
    pricing_source: 'global_action', pricing_mode: 'free',
    price_state: 'configured', price_xtr: 0,
  }));
  row = methods.shopAdminOneShot.call(globalCtx, 'kick');
  assert.strictEqual(row.price_xtr, 0);
  body = methods.shopAdminBuildSaveBody.call(
    globalCtx, globalCtx.shopAdminDraft);
  assert.strictEqual(body.action_pricing.kick.price_xtr, 0);

  // A product-level free0 is not a live one-shot source: the action row keeps
  // the effective value in the editor, but its own price state remains the
  // owner-configured value (no hidden mode).
  methods.shopAdminOpenEditor.call(globalCtx, moderationActionProduct({
    pricing_source: 'global_product', pricing_mode: 'free',
    price_state: 'configured', price_xtr: 0,
  }));
  row = methods.shopAdminOneShot.call(globalCtx, 'kick');
  assert.strictEqual(row.price_xtr, 0);

  // Chat isolation: the same server shape in another chat does not leak the
  // local override intent into the inherited chat body.
  const chatA = baseCtx();
  methods.shopAdminOpenEditor.call(chatA, moderationActionProduct({
    pricing_source: 'global_action', pricing_mode: 'fixed',
    price_state: 'configured', price_xtr: 7,
  }));
  const chatB = baseCtx();
  methods.shopAdminOpenEditor.call(chatB, moderationActionProduct({
    pricing_source: 'chat_action', pricing_mode: 'fixed',
    price_state: 'configured', price_xtr: 11,
  }));
  const bodyA = methods.shopAdminBuildSaveBody.call(
    chatA, chatA.shopAdminDraft);
  const bodyB = methods.shopAdminBuildSaveBody.call(
    chatB, chatB.shopAdminDraft);
  assert.strictEqual(bodyA.action_pricing.kick, undefined,
    'unchanged inherited global one-shot is not frozen');
  assert.strictEqual(bodyB.action_pricing.kick.price_xtr, 11);
})();

const pFixedActionPricing = (async function fixedActionPricing() {
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'moderation', title: 'Управление чатом', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers: [{ id: 'h1', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, order: 0 }],
    actions: [
      { key: 'kick', title: 'Кик', duration_policy: 'fixed_only',
        pricing_source: 'global_product', pricing_mode: 'fixed',
        price_state: 'configured', price_xtr: 3,
        needs_action_price: false },
      { key: 'unban', title: 'Разбан', duration_policy: 'fixed_only',
        pricing_source: 'chat_product', pricing_mode: 'tiers',
        price_state: 'invalid', price_xtr: null,
        needs_action_price: true },
      { key: 'mute', title: 'Мут', duration_policy: 'tiers',
        pricing_source: 'chat_product', pricing_mode: 'tiers',
        price_state: 'configured' },
    ],
  });
  const draft = ctx.shopAdminDraft;
  assert.strictEqual(draft.oneShotActions.length, 2,
    'duration-less actions get their own price row');
  assert.strictEqual(draft.longActions.length, 1,
    'duration actions use the shared grid');
  assert.strictEqual(draft.oneShotActions[0].price_xtr, 3,
    'a configured one-shot price is shown as its own value');
  assert.strictEqual(draft.oneShotActions[1].needs_action_price, true);

  const unban = methods.shopAdminOneShot.call(ctx, 'unban');
  unban.price_xtr = '';
  assert.ok(/Цена не настроена/.test(
    methods.shopAdminValidateDraft.call(ctx, draft)),
    'a missing one-shot price is blocked, not converted to free');
  unban.price_xtr = 0;
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, draft), '',
    'an explicit 0 is a free one-shot value');
  let body = methods.shopAdminBuildSaveBody.call(ctx, draft);
  assert.strictEqual(body.action_pricing.unban.price_xtr, 0);

  unban.price_xtr = 5;
  assert.ok(methods.shopAdminDraftDirty.call(ctx),
    'changing an action setting marks the draft dirty');
  assert.strictEqual(methods.shopAdminValidateDraft.call(ctx, draft), '');
  body = methods.shopAdminBuildSaveBody.call(ctx, draft);
  assert.strictEqual(body.action_pricing.unban.price_xtr, 5);
  assert.strictEqual(body.action_pricing.unban.mode, undefined);
  assert.strictEqual(body.action_pricing.kick.price_xtr, 3);
  assert.strictEqual(body.action_pricing.mute.mode, 'tiers',
    'duration actions save their four-mode rule, never a one-shot price');

  // Server names the exact action; the editor renders it on that row.
  const errCtx = baseCtx();
  errCtx.shopAdminDraft = {
    key: 'moderation',
    fieldErrors: { price: '', tiers: {}, actions: {} },
    error: '',
    fixedActions: [
      { key: 'kick', title: 'Кик', mode: 'inherit' },
    ],
  };
  methods.shopAdminApplyServerError.call(errCtx, errCtx.shopAdminDraft, {
    status: 422,
    message: { code: 'action_price_invalid', field: 'action_price',
               actions: [{ key: 'kick', title: 'Кик' }],
               message: 'Не настроена цена разовых действий: Кик.' },
  });
  assert.strictEqual(errCtx.shopAdminDraft.error, '');
  assert.ok(/Кик/.test(methods.shopAdminActionError.call(errCtx, 'kick')));
})();

const pConflictAndInherit = (async function conflictAndInherit() {
  const ctx = baseCtx();
  methods.shopAdminOpenEditor.call(ctx, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'tiers', has_tiers: true, tiers_raw_present: true,
    tiers: [{ id: 'h1', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, order: 0 }],
    moderation: {
      indefinite_conflict: { actions: ['temp_ban'] },
      long_actions: [{
        key: 'temp_ban', title: 'Бан', kind: 'duration',
        pricing_source: 'global_action', mode: 'tiers',
        price_state: 'configured',
      }],
      one_shot_actions: [],
    },
  });
  const draft = ctx.shopAdminDraft;
  assert.ok(draft.indefiniteConflict, 'migration conflict is visible');
  assert.strictEqual(draft.longActions[0].mode, 'inherit',
    'a chat row inherits the global long-action rule');
  let body = methods.shopAdminBuildSaveBody.call(ctx, draft);
  assert.strictEqual(body.action_pricing.temp_ban, undefined,
    'unchanged inherited long rule is not frozen');
  assert.strictEqual(body.resolve_indefinite_conflict, undefined,
    'unrelated save does not clear the conflict');
  methods.shopAdminResolveConflict.call(ctx);
  body = methods.shopAdminBuildSaveBody.call(ctx, draft);
  assert.strictEqual(body.resolve_indefinite_conflict, true,
    'explicit owner resolution clears the conflict');
})();

// ── 15b. SHOP-PRICE-DISPLAY-349-01: image chat-scope save contract ──────
const pImageChatScopeSave = (async function imageChatScopeSave() {
  const imageProduct = function (extra) {
    return Object.assign({
      key: 'image_generation', title: 'Генерации', enabled: true,
      scope: 'chat', pricing_mode: 'fixed', pricing_source: 'global_product',
      price_xtr: 100, price_state: 'configured', pricing_issue: null,
      price_state_raw: 'unset', tiers_supported: false,
      local_pricing_override: false,
      image_billing: { pack_size: 5, free_daily: 2, stars_enabled: true,
                       resume_pending: true },
    }, extra || {});
  };

  // Chat scope: explicit price 0 saves without resume_pending and without
  // freezing inherited image-billing fields into local overrides.
  const chat = baseCtx();
  methods.shopAdminOpenEditor.call(chat, imageProduct());
  assert.strictEqual(chat.shopAdminDraft.chatId, -100);
  assert.strictEqual(chat.shopAdminDraft.resume_pending, true);
  assert.strictEqual(methods.shopAdminDraftDirty.call(chat), false);
  chat.shopAdminDraft.priceXtr = 0;
  methods.shopAdminMarkPriceTouched.call(chat);
  assert.strictEqual(methods.shopAdminDraftDirty.call(chat), true);
  const calls = [];
  chat.api = async function (path, opts) {
    calls.push({ path: path, opts: opts });
    return { ok: true, product: {}, scope: { chat_id: -100 } };
  };
  const saved = await methods.shopAdminSaveProduct.call(chat);
  assert.strictEqual(saved, true);
  const body = JSON.parse(calls[0].opts.body);
  assert.strictEqual(calls[0].opts.chatId, -100);
  assert.strictEqual(body.pricing.mode, 'fixed');
  assert.strictEqual(body.pricing.price_xtr, 0);
  assert.strictEqual(Object.prototype.hasOwnProperty.call(body, 'resume_pending'),
    false, 'chat-scope image save never sends global-only resume_pending');
  assert.strictEqual(Object.prototype.hasOwnProperty.call(body, 'pack_size'),
    false, 'unchanged inherited pack_size is not frozen locally');
  assert.strictEqual(Object.prototype.hasOwnProperty.call(body, 'free_daily'),
    false, 'unchanged inherited free_daily is not frozen locally');
  assert.strictEqual(Object.prototype.hasOwnProperty.call(body, 'stars_enabled'),
    false, 'unchanged inherited stars_enabled is not frozen locally');

  // Explicit chat-scope image field change is sent, resume remains omitted.
  const chatStars = baseCtx();
  methods.shopAdminOpenEditor.call(chatStars, imageProduct());
  chatStars.shopAdminDraft.stars_enabled = false;
  assert.strictEqual(methods.shopAdminDraftDirty.call(chatStars), true);
  const starsBody = methods.shopAdminBuildSaveBody.call(
    chatStars, chatStars.shopAdminDraft);
  assert.strictEqual(starsBody.stars_enabled, false);
  assert.ok(!Object.prototype.hasOwnProperty.call(starsBody, 'resume_pending'));
  assert.ok(!Object.prototype.hasOwnProperty.call(starsBody, 'pack_size'));
  assert.ok(!Object.prototype.hasOwnProperty.call(starsBody, 'free_daily'));

  // Explicit 0 free_daily is sent (not confused with an empty field); it is
  // local to the chat and still never carries the global-only resume flag.
  const chatFree = baseCtx();
  methods.shopAdminOpenEditor.call(chatFree, imageProduct());
  chatFree.shopAdminDraft.free_daily = 0;
  assert.strictEqual(methods.shopAdminDraftDirty.call(chatFree), true);
  const freeBody = methods.shopAdminBuildSaveBody.call(
    chatFree, chatFree.shopAdminDraft);
  assert.strictEqual(freeBody.free_daily, 0);
  assert.ok(!Object.prototype.hasOwnProperty.call(freeBody, 'resume_pending'));
  assert.ok(!Object.prototype.hasOwnProperty.call(freeBody, 'pack_size'));
  assert.ok(!Object.prototype.hasOwnProperty.call(freeBody, 'stars_enabled'));

  // Global scope keeps sending all image fields including resume_pending.
  const globalCtx = baseCtx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(globalCtx, imageProduct({
    pricing_source: 'global_product',
    image_billing: { pack_size: 5, free_daily: 2, stars_enabled: true,
                     resume_pending: true },
  }));
  globalCtx.shopAdminDraft.resume_pending = false;
  globalCtx.shopAdminDraft.priceXtr = 0;
  methods.shopAdminMarkPriceTouched.call(globalCtx);
  const globalBody = methods.shopAdminBuildSaveBody.call(
    globalCtx, globalCtx.shopAdminDraft);
  assert.strictEqual(globalBody.pricing.price_xtr, 0);
  assert.strictEqual(globalBody.resume_pending, false);
  assert.strictEqual(globalBody.pack_size, 5);
  assert.strictEqual(globalBody.free_daily, 2);
  assert.strictEqual(globalBody.stars_enabled, true);

  // The chat-scope resume control is informational, not editable.
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(/v-if="shopAdminDraft.chatId == null"[\s\S]{0,400}shopAdminDraft\.resume_pending/.test(html),
    'resume checkbox is rendered only in global scope');
  assert.ok(html.includes('data-shop-resume-global-only'),
    'chat scope explains that resume is a global setting');
})();

// ── 16. MODERATION-UI-POLISH-01: no doubled «Бессрочно», no price on a
//        disabled tariff in checkout (storefront parity). ────────────────
const pModerationUiPolish = (async function moderationUiPolish() {
  // An indefinite tier already named "Бессрочно" shows the term once.
  const rows = methods.shopTiers.call({}, {
    key: 'moderation', pricing_mode: 'tiers', has_tiers: true,
    tiers: [
      { id: 'forever', name: 'Бессрочно', indefinite: true,
        duration_seconds: null, price_xtr: 5000 },
      { id: 'ci', name: 'БЕССРОЧНО', indefinite: true,
        duration_seconds: null, price_xtr: 1 },
      { id: 'finite', name: 'Бессрочно', duration_seconds: 3600,
        price_xtr: 10 },
      { id: 'other', name: 'Навсегда', indefinite: true,
        duration_seconds: null, price_xtr: 20 },
    ],
  });
  const byId = {};
  rows.forEach(function (row) { byId[row.id] = row; });
  assert.strictEqual(byId.forever.durationLabel, '',
    'имя «Бессрочно» не дублирует бессрочный срок');
  assert.strictEqual(byId.forever.priceLabel, '5000 ★');
  assert.strictEqual(byId.ci.durationLabel, '',
    'дубль убирается без учёта регистра');
  assert.strictEqual(byId.finite.durationLabel, '1 ч.',
    'явный конечный срок по-прежнему показывается');
  assert.strictEqual(byId.other.durationLabel, 'Бессрочно',
    'другое имя сохраняет подпись срока');
  assert.strictEqual(methods.shopTierRowLabel.call(
    { shopTierPriceLabel: methods.shopTierPriceLabel }, byId.forever),
    'Бессрочно · 5000 ★', 'строка тарифа не дублирует срок');

  // Checkout offers only selectable tiers, exactly like the storefront.
  const product = {
    key: 'moderation', pricing_mode: 'tiers', has_tiers: true,
    default_duration_seconds: 2592000,
    tiers: [
      { id: 'on', name: '30 дней', duration_seconds: 2592000, price_xtr: 100 },
      { id: 'off', name: 'Бессрочно', indefinite: true,
        duration_seconds: null, price_xtr: 700, enabled: false },
    ],
  };
  assert.deepStrictEqual(
    methods.shopCheckoutTierOptions.call({}, product).map(function (t) {
      return t.id;
    }),
    ['on'], 'выключенный тариф не предлагается в checkout');
  assert.deepStrictEqual(
    methods.shopStorefrontTiers.call({}, product).map(function (t) {
      return t.id;
    }),
    ['on'], 'витрина и checkout используют один критерий');

  const ctx = p0Ctx({ shopCheckoutProduct: product });
  ctx.shopCheckoutTier = methods.shopSelectedTier.call(ctx, product);
  assert.strictEqual(ctx.shopCheckoutTier.id, 'on',
    'автовыбор пропускает выключенный тариф');

  // Even a stale saved id/default pointing at the disabled row is ignored.
  const stale = p0Ctx({ shopCheckoutProduct: product,
                        shopSelected: { moderation: 'off' } });
  stale.shopCheckoutTier = methods.shopSelectedTier.call(stale, product);
  assert.strictEqual(stale.shopCheckoutTier.id, 'on',
    'сохранённый выключенный тариф не восстанавливается');
  const staleDefault = p0Ctx({
    shopCheckoutProduct: Object.assign({}, product,
      { default_duration_seconds: null }),
    shopSelected: { moderation: null },
  });
  staleDefault.shopCheckoutTier = methods.shopSelectedTier.call(
    staleDefault, staleDefault.shopCheckoutProduct);
  assert.strictEqual(staleDefault.shopCheckoutTier.id, 'on',
    'fallback не выбирает disabled-тариф');

  // A product whose only tier is disabled has no offered tier at all.
  const allOff = {
    key: 'moderation', pricing_mode: 'tiers', has_tiers: true,
    tiers: [{ id: 'off', name: 'Бессрочно', indefinite: true,
      duration_seconds: null, price_xtr: 700, selectable: false }],
  };
  assert.strictEqual(
    methods.shopCheckoutTierOptions.call({}, allOff).length, 0);
  const offCtx = p0Ctx({ shopCheckoutProduct: allOff });
  offCtx.shopCheckoutTier = methods.shopSelectedTier.call(offCtx, allOff);
  assert.strictEqual(offCtx.shopCheckoutTier, null,
    'без доступных тарифов ничего не выбрано и не показана цена');

  // The template must not reintroduce the disabled row or an empty
  // "Срок" line for the already-named indefinite tariff.
  const shopHtml = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(shopHtml.indexOf('shopCheckoutTierOptions(shopCheckoutProduct)') >= 0,
    'checkout рендерит только доступные тарифы');
  assert.ok(shopHtml.indexOf('v-if="t.durationLabel"') >= 0,
    'пустая подпись срока не рендерится');
  assert.ok(shopHtml.indexOf(
    'v-if="shopCheckoutSummaryTier() && shopCheckoutSummaryTier().durationLabel"') >= 0,
    'пустая строка «Срок» в сводке не рендерится');
})();

const pAuthorityPriority = (async function () {
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(html.indexOf('Приоритет над администраторами') >= 0,
    'владелец видит переключатель приоритета');
  assert.ok(html.indexOf(
    'Восстанавливать действующие ограничения, если\n                          администратор изменил или снял их вручную.') >= 0
    || html.indexOf('Восстанавливать действующие ограничения') >= 0,
  'описание настройки соответствует поручению');
  assert.ok(html.indexOf('data-shop-admin-authority-priority') >= 0);
  assert.ok(html.indexOf('data-shop-admin-authority-priority-field') >= 0);
  assert.ok(html.indexOf('shopAdminAuthorityPrioritySourceText(shopAdminDraft)') >= 0);
  assert.ok(html.indexOf('data-shop-admin-authority-priority-reset') >= 0);
  assert.ok(html.indexOf('Полномочия') >= 0);
  assert.ok(html.indexOf('data-shop-admin-allow-admin-moderation') >= 0,
    'обе независимые настройки находятся в разделе Полномочия');

  const product = Object.assign({}, tieredProduct(), {
    moderation: {
      allow_admin_moderation: false,
      can_edit_admin_moderation: true,
      admin_moderation_scope_supported: true,
      authority_priority: true,
      authority_priority_inherited: true,
      can_edit_authority_priority: true,
    },
  });
  const chat = baseCtx({
    shopAdminAuthorityPrioritySourceText:
      methods.shopAdminAuthorityPrioritySourceText,
    shopAdminCanResetAuthorityPriority:
      methods.shopAdminCanResetAuthorityPriority,
  });
  methods.shopAdminOpenEditor.call(chat, product);
  let draft = chat.shopAdminDraft;
  assert.strictEqual(draft.authorityPriority, true);
  assert.strictEqual(draft.authorityPriorityInitial, true);
  assert.strictEqual(draft.authorityPriorityInherited, true);
  assert.strictEqual(draft.canEditAuthorityPriority, true);
  assert.strictEqual(methods.shopAdminDraftDirty.call(chat), false);
  assert.strictEqual(
    methods.shopAdminAuthorityPrioritySourceText.call(chat, draft),
    'Общая настройка (наследуется).');
  draft.authorityPriority = false;
  assert.strictEqual(methods.shopAdminDraftDirty.call(chat), true,
    'изменение приоритета делает черновик изменённым');
  assert.strictEqual(
    methods.shopAdminAuthorityPrioritySourceText.call(chat, draft),
    'После сохранения появится настройка этого чата.');
  let body = methods.shopAdminBuildSaveBody.call(chat, draft);
  assert.deepStrictEqual(body, { authority_priority: false },
    'сохранение только приоритета не фиксирует цены и доступность чата');
  assert.strictEqual(methods.shopAdminCanResetAuthorityPriority.call(chat), false);

  // A chat override can be returned to the inherited global setting.
  const override = baseCtx({
    shopAdminAuthorityPrioritySourceText:
      methods.shopAdminAuthorityPrioritySourceText,
    shopAdminCanResetAuthorityPriority:
      methods.shopAdminCanResetAuthorityPriority,
  });
  const overridden = Object.assign({}, product, {
    moderation: Object.assign({}, product.moderation, {
      authority_priority: false,
      authority_priority_inherited: false,
    }),
  });
  methods.shopAdminOpenEditor.call(override, overridden);
  draft = override.shopAdminDraft;
  assert.strictEqual(draft.authorityPriority, false);
  assert.strictEqual(draft.authorityPriorityInherited, false);
  assert.strictEqual(
    methods.shopAdminAuthorityPrioritySourceText.call(override, draft),
    'Настройка этого чата.');
  assert.strictEqual(
    methods.shopAdminCanResetAuthorityPriority.call(override), true);
  let unchangedBody = methods.shopAdminBuildSaveBody.call(override, draft);
  assert.ok(!('authority_priority' in unchangedBody),
    'неизменённое значение приоритета не отправляется');
  assert.ok(!('allow_admin_moderation' in unchangedBody),
    'неизменённое разрешение модерации администраторов не отправляется');

  // An unrelated moderation pricing edit does not freeze priority.
  draft = override.shopAdminDraft;
  override.shopAdminDraftOriginal = methods.shopAdminDraftSnapshot.call(
    override, draft);
  draft.tiers[0].price_xtr = 15;
  body = methods.shopAdminBuildSaveBody.call(override, draft);
  assert.ok(body.pricing && body.pricing.mode === 'tiers');
  assert.ok(!('authority_priority' in body),
    'обычное сохранение цен не затрагивает настройку приоритета');

  // Global scope controls the common setting; an explicit change is sent.
  const globalCtx = baseCtx({
    activeChatId: null,
    activeChatTitleLabel: '',
    shopAdminAuthorityPrioritySourceText:
      methods.shopAdminAuthorityPrioritySourceText,
    shopAdminCanResetAuthorityPriority:
      methods.shopAdminCanResetAuthorityPriority,
  });
  methods.shopAdminOpenEditor.call(globalCtx, product);
  draft = globalCtx.shopAdminDraft;
  assert.strictEqual(draft.chatId, null);
  assert.strictEqual(
    methods.shopAdminAuthorityPrioritySourceText.call(globalCtx, draft),
    'Общая настройка бота.');
  draft.authorityPriority = false;
  body = methods.shopAdminBuildSaveBody.call(globalCtx, draft);
  assert.deepStrictEqual(body, { authority_priority: false });
  assert.strictEqual(methods.shopAdminCanResetAuthorityPriority.call(globalCtx),
    false, 'глобальная настройка не имеет наследования');
})();

Promise.all([
  pEpochRace, pSaveRecovery, p422SaveKeepsDraft, pSaveOnSwitch, pApiTimeout,
  pTimers, pB3LeaveErrors, pR1LeaveRace, pP0CheckoutCas,
  pLiveFiniteGate, pFixedActionPricing, pFixedActionScope,
  pConflictAndInherit, pModerationUiPolish, pPriceReset,
  pSameValueIntent, pImageChatScopeSave,
  pAuthorityPriority,
]).then(function () {
  console.log('SHOP-CHAT-CONFIG-WEB-OK');
}).catch(function (err) {
  console.error(err);
  process.exit(1);
});
