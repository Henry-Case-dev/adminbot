'use strict';
/* SHOP-UI-UX-CONTRACT — поведенческий JS-гейт витрины, checkout и
 * административного управления магазином.
 *
 * Проверяет на РЕАЛЬНОМ web/app.js:
 *   * ценовую семантику 2026-12-04: NULL/unset и 0 Stars = бесплатно,
 *     >0 Stars = платно, invalid = ошибка конфигурации;
 *   * отсутствие технических полей mute/kick/delete_message и Telegram ID;
 *   * свободный текстовый ввод для личности, поручения, модерации и голосования;
 *   * честные состояния available/unavailable/executor missing;
 *   * статусы заказа и приватность суммы;
 *   * структуру витрины, отдельного управления и модального checkout.
 *
 * Запуск: node tests/js/shop_ui_test.js
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return {
      component(name, compOpts) {
        global.__components = global.__components || {};
        global.__components[name] = compOpts;
      },
      provide() {}, use() {}, mount() {},
    };
  },
};
global.window = { location: { hash: '' }, addEventListener() {}, Telegram: null, confirm: function () { return true; } };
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
  value: {
    clipboard: { writeText: async function () { throw new Error('no clipboard'); } },
  },
});
global.sessionStorage = {
  _s: {},
  getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.localStorage = {
  _s: {},
  getItem(k) { return this._s[k] == null ? null : this._s[k]; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(__dirname, '..', '..', 'web', 'app.js'));
assert(captured, 'Vue.createApp не был вызван');
const methods = captured.methods;

// ── 1. Ценовая семантика: NULL/unset = бесплатно, 0 = бесплатно ─────────
assert.strictEqual(
  methods.shopPriceLabel.call({}, { price_state: 'missing', price_xtr: null }),
  'Бесплатно', 'NULL/unset price — бесплатно, не «цена не задана»');
assert.strictEqual(
  methods.shopPriceLabel.call({}, { price_state: 'configured', price_xtr: 0 }),
  'Бесплатно', '0 Stars — бесплатно');
assert.strictEqual(
  methods.shopPriceLabel.call({}, { price_state: 'configured', price_xtr: 25 }),
  '—', 'legacy raw price без mode не печатается в chat-scope');
assert.strictEqual(
  methods.shopPriceLabel.call({}, { pricing_mode: 'fixed', price_xtr: 25 }),
  '25 ★', 'явный fixed — оплата');
assert.ok(/недоступ/i.test(methods.shopPriceLabel.call(
  {}, { price_state: 'invalid', price_xtr: null })),
  'invalid price — «Недоступно», не бесплатно');
assert.ok(/недоступ/i.test(methods.shopPriceLabel.call(
  {}, { pricing_mode: 'fixed', price_xtr: 0, pricing_issue: 'invalid_price' })),
  'pricing_issue fixed 0 — «Недоступно», не бесплатно');
assert.strictEqual(
  methods.shopPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: 0, price_state: 'configured',
  }), 'Бесплатно',
  'explicit saved fixed 0 Stars — бесплатно, не ошибка');
assert.strictEqual(
  methods.shopAdminPriceLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: 0, price_state: 'configured',
  }), 'Бесплатно', 'админка: explicit fixed 0 — бесплатно');
assert.strictEqual(
  methods.shopAdminPriceStateLabel.call({}, {
    pricing_mode: 'fixed', price_xtr: 0, price_state: 'configured',
  }), 'Бесплатно', 'админка: состояние fixed 0 — бесплатно');

// ── 2. Тарифы ────────────────────────────────────────────────────────────
const personality = {
  key: 'personality',
  has_tiers: true,
  price_state: 'configured',
  price_xtr: null,
  default_tier_duration: 3600,
  tiers: [
    { duration_seconds: 3600, price_xtr: 10, label: '1 час' },
    { duration_seconds: 21600, price_xtr: 25, label: '6 часов' },
    { duration_seconds: 86400, price_xtr: 50, label: '24 часа' },
  ],
};
const tierCtx = {
  shopSelected: {},
  shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
  shopPriceLabel: methods.shopPriceLabel,
  shopTierOptionLabel: methods.shopTierOptionLabel,
};
let tier = methods.shopSelectedTier.call(tierCtx, personality);
assert.strictEqual(tier.duration_seconds, 3600,
  'без выбора действует default_tier_duration');
tierCtx.shopSelected = { personality: 21600 };
tier = methods.shopSelectedTier.call(tierCtx, personality);
assert.strictEqual(tier.duration_seconds, 21600, 'выбранный тариф');
assert.strictEqual(methods.shopPriceLabel.call(tierCtx, personality, tier),
  '25 ★', 'цена выбранного тарифа');
assert.strictEqual(methods.shopProductPriceLabel.call(tierCtx, personality),
  '25 ★', 'цена товара по выбранному тарифу');
assert.strictEqual(methods.shopPriceLabel.call(tierCtx, personality, {
  duration_seconds: 86400, price_xtr: 500, effective_price_xtr: 0,
  effective_free: true,
}), 'Бесплатно', 'server effective free overrides grid base price');
assert.strictEqual(methods.shopPriceLabel.call(tierCtx, personality, {
  duration_seconds: 604800, price_xtr: 500, effective_price_xtr: 1000,
  effective_free: false,
}), '1000 ★', 'server effective paid price overrides grid base price');

// Витрина: только серверная метка; локального min-расчёта нет.
const storeCtx = {
  shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
  shopSelected: {},
};
assert.strictEqual(methods.shopStorefrontPriceLabel.call(storeCtx, {
  key: 'personality', has_tiers: true, tiers: personality.tiers,
  storefront_price_label: 'от 10 ★',
}), 'от 10 ★', 'витрина показывает серверный storefront_price_label');
assert.strictEqual(methods.shopStorefrontPriceLabel.call(storeCtx, personality),
  'Тарифы', 'без серверной метки витрина не считает «от N ★» сама');
assert.notStrictEqual(methods.shopStorefrontPriceLabel.call(storeCtx, personality),
  'от 10 ★', 'legacy-тарифы не дают вычисленную цену');
assert.strictEqual(methods.shopStorefrontPriceLabel.call(storeCtx, {
  key: 'task', has_tiers: false, price_state: 'missing', price_xtr: null,
}), '—', 'без серверной метки и цены — нейтральное состояние');
assert.strictEqual(methods.shopStorefrontPriceLabel.call(storeCtx, {
  key: 'zero', has_tiers: false, pricing_mode: 'free', price_state: 'configured',
  price_xtr: 0,
}), 'Бесплатно', 'явный free на витрине — бесплатно');
assert.strictEqual(methods.shopStorefrontPriceLabel.call(storeCtx, {
  key: 'paid', has_tiers: false, pricing_mode: 'fixed', price_state: 'configured',
  price_xtr: 7,
}), '7 ★', 'серверная эффективная цена fixed отображается');
assert.strictEqual(methods.shopStorefrontPriceLabel.call(storeCtx, {
  key: 'tiers-no-label', pricing_mode: 'tiers', has_tiers: true,
  tiers: [{ duration_seconds: 60, price_xtr: 3 }],
}), 'Тарифы', 'режим tiers без метки не вычисляет минимум');

// Админский редактор не печатает внутренние NULL/MISSING/CONFIGURED.
assert.strictEqual(methods.shopAdminPriceLabel.call({}, {
  key: 'task', price_state: 'missing', price_xtr: null, has_tiers: false,
}), 'Бесплатно', 'unset price в админке — человекочитаемое «Бесплатно»');
assert.strictEqual(methods.shopAdminPriceLabel.call({}, {
  key: 'zero', price_state: 'configured', price_xtr: 0, has_tiers: false,
}), 'Бесплатно', '0 Stars в админке — бесплатно');
assert.strictEqual(methods.shopAdminPriceLabel.call({}, {
  key: 'paid', price_state: 'configured', price_xtr: 7, has_tiers: false,
}), 'Цена задана', 'legacy >0 Stars в админке не печатает сырую цену');
assert.strictEqual(methods.shopAdminPriceLabel.call({}, {
  key: 'moderation', pricing_mode: 'tiers', price_label: '10–20 ★ · 2 тарифа',
  tiers: [],
}), '10–20 ★ · 2 тарифа',
  'админ-таблица тарифов показывает серверный диапазон, а не считает его');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({}, {
  price_state: 'missing', price_semantics: 'free_unset', has_tiers: false,
}), 'Бесплатно', 'unset price не печатает NULL');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({}, {
  price_state: 'configured', price_semantics: 'free_zero', price_xtr: 0,
  has_tiers: false,
}), 'Бесплатно', 'явный 0 показывается как бесплатно');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({}, {
  price_state: 'configured', price_semantics: 'paid', price_xtr: 7,
  has_tiers: false,
}), 'Цена задана', 'админка показывает платную цену');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({}, {
  price_state: 'configured', price_semantics: 'free_unset',
  price_state_raw: 'null', price_xtr_raw: null, has_tiers: false,
}), 'Бесплатно', 'raw unset не печатает NULL');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({}, {
  price_state: 'configured', price_semantics: 'free_zero',
  price_state_raw: 'zero', price_xtr_raw: 0, has_tiers: false,
}), 'Бесплатно', 'raw 0 показывается как бесплатно');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({}, {
  price_state: 'configured', price_semantics: 'free_unset',
  price_state_raw: 'unset', price_xtr_raw: null,
  has_tiers: true, tiers_raw_present: false,
}), 'Тарифы', 'tiered product без price_xtr — Тарифы');
assert.strictEqual(methods.shopAdminPriceStateTone.call({}, {
  price_state: 'configured', price_semantics: 'free_unset',
  price_state_raw: 'unset', has_tiers: true, tiers_raw_present: false,
}), 'ok', 'tiered product получает ok-tone');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({}, {
  price_state: 'configured', price_semantics: 'paid',
  price_state_raw: 'paid', price_xtr_raw: 25,
  has_tiers: false, tiers_raw_present: false,
}), 'Цена задана', 'canonical billing price показывается как платная');
assert.ok(/Ошибка конфигурации/.test(methods.shopAdminPriceStateLabel.call({}, {
  price_state: 'configured', price_semantics: 'invalid',
  price_state_raw: 'invalid', has_tiers: true, tiers_raw_present: true,
})), 'invalid имеет приоритет над тарифами и не печатает CONFIGURED');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({
  shopAdminSourceLabel: methods.shopAdminSourceLabel,
}, {
  pricing_mode: 'inherit', pricing_source: 'global_product',
}), 'Наследует: глобальные настройки товара',
  'наследование прозрачно показывает источник');
assert.strictEqual(methods.shopAdminPriceStateLabel.call({}, {
  pricing_mode: 'tiers', tiers: [{}, {}, {}],
}), '3 тарифа', 'режим tiers показывает число тарифов');
assert.ok(!/NULL|MISSING|CONFIGURED/.test(
  methods.shopAdminPriceStateLabel.call({}, {
    price_state: 'configured', price_semantics: 'paid', price_state_raw: 'paid',
    price_xtr_raw: 25, has_tiers: false, tiers_raw_present: false,
  })), 'UI не печатает внутренние состояния');

const editorCtx = {
  shopProductDescription: function () { return 'desc'; },
  shopAdminSourceLabel: methods.shopAdminSourceLabel,
  shopAdminTierFromServer: methods.shopAdminTierFromServer,
  shopAdminNextTierId: methods.shopAdminNextTierId,
  shopAdminDraftSnapshot: methods.shopAdminDraftSnapshot,
  activeChatId: -100,
  activeChatTitleLabel: 'Тестовая',
  scopeEpoch: 4,
  shopAdminDraft: null,
  shopAdminDraftOriginal: '',
};
methods.shopAdminOpenEditor.call(editorCtx, {
  key: 'task', title: 'Дать поручение', enabled: true,
  price_state_raw: 'null', price_xtr_raw: null, tiers_raw_present: false,
  tiers: [], scope_label: 'В выбранном чате',
});
assert.strictEqual(editorCtx.shopAdminDraft.priceXtr, '',
  'legacy unset не подставляет 0');
assert.strictEqual(editorCtx.shopAdminDraft.pricingMode, 'fixed',
  'legacy single-price product opens as a normal price field');
assert.strictEqual(editorCtx.shopAdminDraft.modeChoice, false,
  'non-tier product has no meaningless mode choice');
assert.strictEqual(editorCtx.shopAdminDraft.chatId, -100,
  'draft привязан к исходному chat_id');
editorCtx.shopAdminDraft = null;
methods.shopAdminOpenEditor.call(editorCtx, {
  key: 'zero', title: 'Ноль', enabled: true,
  price_state_raw: 'zero', price_xtr_raw: 0, tiers_raw_present: false,
  tiers: [], scope_label: 'В выбранном чате',
});
assert.strictEqual(editorCtx.shopAdminDraft.pricingMode, 'fixed',
  'legacy zero opens the single price field');
assert.strictEqual(editorCtx.shopAdminDraft.priceXtr, 0,
  'explicit zero is shown as a free price, not a separate mode');
editorCtx.shopAdminDraft = null;
methods.shopAdminOpenEditor.call(editorCtx, {
  key: 'moderation', title: 'Модерация', enabled: true,
  pricing_mode: 'tiers', pricing_source: 'chat_action',
  price_xtr: null, price_label: '10–20 ★ · 2 тарифа',
  tiers: [{ duration_seconds: 3600, price_xtr: 10, label: 'Час' }],
  default_duration_seconds: 3600,
  tiers_raw_present: true, scope_label: 'В выбранном чате',
});
assert.strictEqual(editorCtx.shopAdminDraft.pricingMode, 'tiers',
  'явный режим сохраняется в редакторе');
assert.strictEqual(editorCtx.shopAdminDraft.priceXtr, '',
  'в режиме tiers фиксированная цена не показывается');
assert.strictEqual(editorCtx.shopAdminDraft.tiers[0].duration_unit, 'hours',
  'серверные секунды показываются в часах');
assert.ok(editorCtx.shopAdminDraft.tiers[0].id,
  'строка тарифа имеет стабильный id');

let saveCalled = false;
const baseDraft = {
  key: 'task', chatId: 777, pricingMode: 'fixed', priceXtr: '', tiers: [],
  enabled: true, pack_size: '', free_daily: '', stars_enabled: true,
  resume_pending: true, saving: false, error: '',
  fieldErrors: { price: '', tiers: {}, general: '' }, original: '',
};
baseDraft.original = methods.shopAdminDraftSnapshot.call({}, baseDraft);
const saveCtx = {
  shopAdminDraft: baseDraft,
  shopAdminDraftOriginal: baseDraft.original,
  shopAdminDraftSnapshot: methods.shopAdminDraftSnapshot,
  shopAdminDraftDirty: methods.shopAdminDraftDirty,
  shopAdminDraftIssues: methods.shopAdminDraftIssues,
  shopAdminBuildSaveBody: methods.shopAdminBuildSaveBody,
  shopAdminApplyServerError: methods.shopAdminApplyServerError,
  shopAdminCloseEditorNow: methods.shopAdminCloseEditorNow,
  shopAdminNotice: '',
  api: async function () { saveCalled = true; },
  loadShop: async function () {},
  loadShopAdminOverview: async function () {},
};
methods.shopAdminSaveProduct.call(saveCtx);
assert.strictEqual(saveCtx.shopAdminDraft, null,
  'no-op save закрывает редактор без записи');
assert.strictEqual(saveCalled, false,
  'no-op save не пишет 0 поверх NULL');

const freeCtx = {
  shopSelected: {},
  shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
  shopTierPrice: methods.shopTierPrice,
};
assert.strictEqual(methods.shopTierPrice.call(freeCtx, {
  key: 'missing', has_tiers: false, price_state: 'missing', price_xtr: null,
}), 0, 'NULL price в checkout — 0, а не null');
assert.strictEqual(methods.shopIsFree.call(freeCtx, {
  key: 'missing', has_tiers: false, price_state: 'missing', price_xtr: null,
}), true, 'NULL price — бесплатно');
assert.strictEqual(methods.shopIsFree.call(freeCtx, {
  key: 'zero', has_tiers: false, price_state: 'configured', price_xtr: 0,
}), true, '0 Stars — бесплатно');
assert.strictEqual(methods.shopIsFree.call(freeCtx, {
  key: 'paid', has_tiers: false, price_state: 'configured', price_xtr: 7,
}), false, '>0 Stars — платно');

assert.strictEqual(methods.shopBalancePrimaryLabel.call({
  shopBalance: { credits_available: false, credits: null,
                 free: { available: true, status: 'available' } },
}), 'Бесплатные генерации доступны',
'баланс показывает реальную бесплатную квоту, а не «недоступен»');
assert.ok(/пакеты/i.test(methods.shopBalanceHint.call({
  shopBalance: { credits_available: false, credits: null,
                 free: { available: true, status: 'available' } },
})), 'баланс честно говорит, что пакеты ещё не подключены');

// ── 3. Доступность ───────────────────────────────────────────────────────
assert.strictEqual(methods.shopAvailabilityTone.call({}, {
  availability: { state: 'available' },
}), 'ok');
assert.strictEqual(methods.shopAvailabilityTone.call({}, {
  availability: { state: 'unavailable', reason_labels: ['слот занят'] },
}), 'err');
assert.strictEqual(methods.shopAvailabilityTone.call({}, {
  availability: { state: 'not_configured', reason_labels: ['цена не задана'] },
}), 'warn');
assert.ok(/Недоступно: слот занят/.test(methods.shopAvailabilityLabel.call({}, {
  availability: { state: 'unavailable', reason_labels: ['слот занят'] },
})));
assert.ok(!/Цена не задана/.test(methods.shopAvailabilityLabel.call({}, {
  price_state: 'missing',
  availability: { state: 'not_configured', reason_labels: [] },
})), 'missing price не печатается как «цена не задана»');
assert.ok(/некоррект/i.test(methods.shopAvailabilityLabel.call({}, {
  price_state: 'invalid',
  availability: { state: 'not_configured', reason_labels: [] },
})));

// ── 4. Свободный ввод вместо технических полей ───────────────────────────
const targetCtx = {
  shopTargets: {},
  shopTargetDraft: methods.shopTargetDraft,
  shopNeedsUserInput: methods.shopNeedsUserInput,
};
assert.strictEqual(methods.shopTargetPayload.call(targetCtx, {
  key: 'personality', requires_target: false,
}), null, 'пустая личность не отправляется');
targetCtx.shopTargets.personality = { core_text: '  чопорный радиоведущий  ' };
assert.deepStrictEqual(methods.shopTargetPayload.call(targetCtx, {
  key: 'personality',
}), { text: 'чопорный радиоведущий' },
'личность уходит shared payload text без обрезки');
targetCtx.shopTargets.task = { request: ' весь день отвечай Лёхе на латинском ' };
assert.deepStrictEqual(methods.shopTargetPayload.call(targetCtx, { key: 'task' }),
  { text: 'весь день отвечай Лёхе на латинском' }, 'поручение — shared payload text');
targetCtx.shopTargets.moderation = { request: ' заткнуть Лёху на день ' };
assert.deepStrictEqual(methods.shopTargetPayload.call(targetCtx, { key: 'moderation' }),
  { text: 'заткнуть Лёху на день' },
  'модерация — свободный текст, не mute/kick/delete_message');
targetCtx.shopTargets.personality_vote = { proposal: ' сделать бота пиратом ' };
assert.deepStrictEqual(methods.shopTargetPayload.call(targetCtx, {
  key: 'personality_vote',
}), { text: 'сделать бота пиратом' }, 'голосование — shared payload text');
targetCtx.shopTargets.avatar = { avatar_name: 'avatar.png', avatar_mime: 'image/png' };
assert.strictEqual(methods.shopTargetPayload.call(targetCtx, { key: 'avatar' }),
  null, 'имя файла без реальной ссылки на изображение не отправляется');
targetCtx.shopTargets.avatar = {
  avatar_name: 'avatar.png', avatar_mime: 'image/png',
  avatar_asset_id: 'avat_123',
};
assert.deepStrictEqual(methods.shopTargetPayload.call(targetCtx, { key: 'avatar' }),
  { description: 'avatar.png', mime_type: 'image/png', asset_id: 'avat_123' },
  'аватар — описание и реальный asset_id из загруженного изображения');
assert.strictEqual(methods.shopAvatarReferenceLabel.call({
  shopTargetDraft: function () { return targetCtx.shopTargets.avatar; },
  shopAvatarImageReady: methods.shopAvatarImageReady,
}, { key: 'avatar' }), 'avatar.png',
'подтверждение показывает выбранное имя файла, не внутренний asset ID');
targetCtx.shopTargets.avatar.avatar_preview_data_url =
  'data:image/png;base64,WA==';
assert.strictEqual(methods.shopAvatarPreviewUrl.call({
  shopTargetDraft: function () { return targetCtx.shopTargets.avatar; },
}, { key: 'avatar' }), 'data:image/png;base64,WA==',
'превью строится из данных выбранного изображения');
targetCtx.shopTargets.avatar.avatar_preview_data_url =
  'data:text/html;base64,WA==';
assert.strictEqual(methods.shopAvatarPreviewUrl.call({
  shopTargetDraft: function () { return targetCtx.shopTargets.avatar; },
}, { key: 'avatar' }), '', 'превью не принимает не-image data URL');

const avatarGateCtx = {
  shopCheckoutProduct: { key: 'avatar', availability: { state: 'available' } },
  shopCheckoutKind: 'user',
  shopCheckoutBlockedReason: function () { return ''; },
  shopUsesIntake: function () { return false; },
  shopNeedsUserInput: methods.shopNeedsUserInput,
  shopRequiresPrompt: methods.shopRequiresPrompt,
  shopImagePromptError: methods.shopImagePromptError,
  shopTargetPayload: methods.shopTargetPayload,
  shopTargetDraft: methods.shopTargetDraft,
  shopTargets: { avatar: { avatar_name: 'avatar.png' } },
};
assert.strictEqual(methods.shopCheckoutDisabled.call(avatarGateCtx), true,
  'avatar без реального изображения не находится в состоянии покупки');
avatarGateCtx.shopTargets.avatar = { avatar_name: 'avatar.png',
  avatar_asset_id: 'avat_1' };
assert.strictEqual(methods.shopCheckoutDisabled.call(avatarGateCtx), false,
  'загруженный asset_id разрешает оформление');


const imageProduct = { key: 'image_generation', requires_target: true,
  requires_prompt: true };
assert.strictEqual(methods.shopTargetRequired.call({}, imageProduct), true,
  'image_generation помечен requires_target сервером');
assert.strictEqual(methods.shopRequiresPrompt.call({}, imageProduct), true,
  'image_generation требует prompt');
const imageCtx = {
  shopTargets: { image_generation: { prompt: '' } },
  shopTargetDraft: methods.shopTargetDraft,
  shopTargetRequired: methods.shopTargetRequired,
  shopNeedsUserInput: methods.shopNeedsUserInput,
  shopRequiresPrompt: methods.shopRequiresPrompt,
  shopImagePromptError: methods.shopImagePromptError,
};
assert.ok(/Опишите/.test(methods.shopImagePromptError.call(imageCtx,
  imageProduct)), 'пустой prompt даёт честное состояние');
assert.strictEqual(methods.shopTargetPayload.call(imageCtx, imageProduct),
  null, 'пустой prompt не отправляется');
imageCtx.shopTargets.image_generation.prompt = '  ab  ';
assert.ok(/коротк/.test(methods.shopImagePromptError.call(imageCtx,
  imageProduct)), 'слишком короткий prompt объясняется');
assert.deepStrictEqual(methods.shopTargetPayload.call(imageCtx, imageProduct),
  { invalid: true, field: 'prompt', reason: 'too_short' },
  'слишком короткий prompt отклоняется');
imageCtx.shopTargets.image_generation.prompt = '  кот в космосе  ';
assert.strictEqual(methods.shopImagePromptError.call(imageCtx, imageProduct),
  '', 'валидный prompt не блокируется');
assert.deepStrictEqual(methods.shopTargetPayload.call(imageCtx, imageProduct),
  { prompt: 'кот в космосе' }, 'prompt уходит серверу без обрезки');

// ── 4c. Семантический intake модерации/решения конфы ────────────────────
assert.strictEqual(methods.shopUsesIntake.call({}, { key: 'moderation' }), true);
assert.strictEqual(methods.shopUsesIntake.call({}, { key: 'personality_vote' }), true);
assert.strictEqual(methods.shopUsesIntake.call({}, { key: 'personality' }), false);
const intakePreviewCtx = {
  shopIntake: { status: 'preview', session_id: 'sess-1',
                preview: { conditions: 'Предложение новой личности',
                           free: false, price_xtr: 4 } },
  shopCheckoutProduct: { key: 'personality_vote', price_state: 'configured', price_xtr: 4 },
  shopIntakeBusy: false,
  shopIsFree: methods.shopIsFree,
  shopTierPrice: methods.shopTierPrice,
  shopIntakeIsFree: methods.shopIntakeIsFree,
  shopIntakeStartedNotice: methods.shopIntakeStartedNotice,
  shopPackSize: methods.shopPackSize,
  shopSelected: {}, shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
};
assert.strictEqual(methods.shopIntakeCanConfirm.call(intakePreviewCtx), true,
  'preview разрешает подтверждение');
assert.strictEqual(methods.shopIntakeCtaLabel.call(intakePreviewCtx),
  'Оплатить 4 ★', 'preview CTA называет действие и фактическую сумму');
assert.strictEqual(methods.shopIntakePreviewText.call(intakePreviewCtx),
  'Предложение новой личности', 'preview текст условий');
const intakeFreeCtx = Object.assign({}, intakePreviewCtx, {
  shopCheckoutProduct: { key: 'personality_vote', price_state: 'missing', price_xtr: null },
  shopIntake: { status: 'preview', session_id: 'sess-1',
                preview: { conditions: 'Предложение новой личности',
                           free: true, price_xtr: 0 } },
});
assert.strictEqual(methods.shopIntakeCtaLabel.call(intakeFreeCtx),
  'Начать голосование', 'бесплатный intake CTA называет голосование');
assert.strictEqual(methods.shopIntakeNote.call(intakeFreeCtx),
  'Подтверждение создаёт заказ.', 'free intake не упоминает Stars');
const intakeLegacyOwnerCtx = Object.assign({}, intakePreviewCtx, {
  shopIntake: { status: 'preview', session_id: 'sess-owner',
                preview: { conditions: 'Предложение новой личности',
                           decision_mode: 'owner_confirmation',
                           free: false, price_xtr: 4 } },
});
assert.strictEqual(methods.shopIntakeCtaLabel.call(intakeLegacyOwnerCtx),
  'Оплатить 4 ★',
  'legacy owner preview uses the same paid CTA and amount');
const intakeClarifyCtx = {
  shopIntake: { status: 'clarification', session_id: 'sess-2',
                message: 'Ответьте на сообщение участника.' },
  shopCheckoutProduct: { key: 'moderation' },
  shopIntakeBusy: false,
};
assert.strictEqual(methods.shopIntakeCanConfirm.call(intakeClarifyCtx), false,
  'clarification не подтверждает заказ');
assert.strictEqual(methods.shopIntakeCtaLabel.call(intakeClarifyCtx),
  'Продолжить', 'clarification CTA — продолжить уточнение');

// ── 5. Checkout: бесплатный путь без invoice, закрытый платный — причина ─
const openCtx = {
  shopCatalog: { checkout: { state: 'open', paid: true, free: true } },
  shopTierPrice: function () { return 0; },
};
assert.strictEqual(methods.shopCheckoutBlocked.call(openCtx, {
  key: 'task', price_state: 'missing', price_xtr: null,
  availability: { state: 'available' },
}), '', 'NULL price не блокирует бесплатный checkout');
assert.strictEqual(methods.shopCheckoutBlocked.call(openCtx, {
  key: 'zero', price_state: 'configured', price_xtr: 0,
  availability: { state: 'available' },
}), '', '0 Stars не блокирует бесплатный checkout');
assert.ok(/некоррект/i.test(methods.shopCheckoutBlocked.call(openCtx, {
  key: 'bad', price_state: 'invalid', price_xtr: null,
  availability: { state: 'available' },
})), 'invalid price блокирует покупку');
assert.ok(/временно недоступна/i.test(methods.shopCheckoutBlocked.call(openCtx, {
  key: 'soon', price_state: 'missing', price_xtr: null,
  executor_available: false, availability: { state: 'available' },
})), 'отсутствующий исполнитель честно блокирует');

const closedCtx = {
  shopCatalog: {
    checkout: {
      state: 'closed', paid: false, free: false,
      message: 'Платная покупка пока недоступна.',
    },
  },
  shopTierPrice: function () { return 25; },
};
assert.ok(/Оформление|недоступна/.test(methods.shopCheckoutBlocked.call(closedCtx,
  { key: 'personality', pricing_mode: 'fixed', price_xtr: 25,
    availability: { state: 'available' } })),
  'закрытый checkout объясняет причину');

const unavailableFreeCtx = {
  shopCatalog: { checkout: { state: 'unavailable', paid: false, free: false } },
  shopIsFree: methods.shopIsFree,
  shopTierPrice: methods.shopTierPrice,
  shopSelected: {}, shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
};
assert.strictEqual(methods.shopCheckoutBlocked.call(unavailableFreeCtx, {
  key: 'task', pricing_mode: 'free', availability: { state: 'available' },
}), 'Запуск временно недоступен.',
  'free closed checkout is not described as a Stars payment problem');
const unavailablePaidCtx = Object.assign({}, unavailableFreeCtx, {
  shopCatalog: { checkout: { state: 'unavailable', paid: false, free: false } },
});
assert.strictEqual(methods.shopCheckoutBlocked.call(unavailablePaidCtx, {
  key: 'personality', pricing_mode: 'fixed', price_xtr: 25,
  availability: { state: 'available' },
}), 'Оплата временно недоступна. Звёзды не списываются.',
  'paid keeps the factual no-debit wording');
const closedPaidCtx = Object.assign({}, unavailablePaidCtx, {
  shopCatalog: { checkout: { state: 'closed', paid: false, free: false } },
});
assert.strictEqual(methods.shopCheckoutBlocked.call(closedPaidCtx, {
  key: 'personality', pricing_mode: 'fixed', price_xtr: 25,
  availability: { state: 'available' },
}), 'Оформление временно закрыто. Звёзды не списываются.',
  'paid closed checkout keeps the factual no-debit wording');
const noCatalogFreeCtx = Object.assign({}, unavailableFreeCtx, {
  shopCatalog: {}, shopCheckoutTier: null,
});
assert.strictEqual(methods.shopCheckoutBlocked.call(noCatalogFreeCtx, {
  key: 'task', pricing_mode: 'free', availability: { state: 'available' },
}), 'Состояние запуска ещё не загружено.',
  'free product does not see payment-state wording before load');
const noCatalogPaidCtx = Object.assign({}, noCatalogFreeCtx, {
  shopCatalog: {},
});
assert.strictEqual(methods.shopCheckoutBlocked.call(noCatalogPaidCtx, {
  key: 'personality', pricing_mode: 'fixed', price_xtr: 25,
  availability: { state: 'available' },
}), 'Состояние оплаты ещё не загружено.',
  'paid product keeps the payment-state wording before load');

// CTA: бесплатный товар не показывает оплату Stars.
const ctaCtx = {
  shopCheckoutBusy: '',
  shopCheckoutKind: 'user',
  shopCheckoutProduct: { key: 'task', price_state: 'missing', price_xtr: null,
    availability: { state: 'available' } },
  shopIsFree: methods.shopIsFree,
  shopTierPrice: methods.shopTierPrice,
  shopPackSize: methods.shopPackSize,
  shopSelected: {},
  shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
  shopUsesIntake: methods.shopUsesIntake,
  shopTargets: {},
  shopTargetDraft: methods.shopTargetDraft,
  shopAvatarImageReady: methods.shopAvatarImageReady,
};
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaCtx),
  'Запустить поручение', 'NULL price: CTA называет действие, не «Запустить бесплатно»');
ctaCtx.shopCheckoutProduct = { key: 'image_generation', price_state: 'configured',
  price_xtr: 0, availability: { state: 'available' } };
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaCtx),
  'Получить пакет', '0 Stars: CTA про пакет генераций');
ctaCtx.shopCheckoutProduct = { key: 'personality', price_state: 'configured',
  price_xtr: 25, availability: { state: 'available' } };
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaCtx),
  'Покупка недоступна', 'legacy raw price: оплата без явного режима недоступна');
ctaCtx.shopCheckoutProduct = { key: 'personality', pricing_mode: 'fixed',
  price_xtr: 25, availability: { state: 'available' } };
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaCtx),
  'Оплатить 25 ★', 'явный fixed: оплата с фактической суммой');
ctaCtx.shopTargets.avatar = { avatar_asset_id: 'avat_1' };
ctaCtx.shopCheckoutProduct = { key: 'avatar', pricing_mode: 'free',
  availability: { state: 'available' } };
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaCtx),
  'Установить аватар', 'avatar free CTA называет действие');
ctaCtx.shopTargets.avatar = {};
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaCtx),
  'Пришлите фото в чат', 'avatar без изображения не обещает покупку');
ctaCtx.shopCheckoutKind = 'admin';
ctaCtx.shopCheckoutProduct = { key: 'task', pricing_mode: 'fixed',
  price_xtr: 25, availability: { state: 'available' } };
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaCtx),
  'Запустить поручение', 'admin run: то же действие, не «Запустить бесплатно»');

const copyCtx = {
  shopCheckoutProduct: { key: 'task', price_state: 'missing', price_xtr: null },
  shopCheckoutKind: 'user',
  shopIsFree: methods.shopIsFree,
  shopTierPrice: methods.shopTierPrice,
  shopSelected: {},
  shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
};
assert.strictEqual(methods.shopCheckoutSummaryLabel.call(copyCtx),
  'После запуска', 'free checkout: «После запуска», не «После оплаты»');
assert.ok(!/Stars|оплат|звёзд/i.test(
  methods.shopCheckoutFooterNote.call(copyCtx)),
  'free checkout не содержит финансового шума');
assert.ok(/результат и статус/i.test(
  methods.shopCheckoutFooterNote.call(copyCtx))
  && /Покупки/.test(methods.shopCheckoutFooterNote.call(copyCtx)),
  'free checkout сообщает применимое состояние результата');
copyCtx.shopCheckoutProduct = { key: 'personality', pricing_mode: 'fixed', price_xtr: 25 };
assert.strictEqual(methods.shopCheckoutSummaryLabel.call(copyCtx),
  'После оплаты', 'paid checkout: «После оплаты»');
assert.ok(/Telegram Stars/.test(methods.shopCheckoutFooterNote.call(copyCtx)),
  'paid checkout объясняет оплату Stars');
copyCtx.shopCheckoutKind = 'admin';
assert.strictEqual(methods.shopCheckoutSummaryLabel.call(copyCtx),
  'После запуска', 'admin checkout: без оплаты');
assert.ok(!/Stars|оплат|звёзд/i.test(
  methods.shopCheckoutFooterNote.call(copyCtx)),
  'admin footer не дублирует финансовую отметку из summary');

// ── 6. Статусы заказа и приватность суммы ────────────────────────────────
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Оплачено' }), 'Оплачено');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Запущено' }),
  'Запущено', 'free status is execution, not "Без оплаты Stars"');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Ожидаю оплату' }),
  'Ожидаю оплату');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Возвращаю звёзды' }),
  'Возвращаю звёзды');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Звёзды возвращены' }),
  'Звёзды возвращены');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Требует внимания поддержки' }),
  'Требует внимания поддержки');

assert.strictEqual(methods.shopOrderShowsAmount.call({},
  { amount_xtr: 25, can_view_amount: true, viewer_is_buyer: true,
    buyer_user_id: 111 }, 111), true,
  'покупатель видит свою сумму');
assert.strictEqual(methods.shopOrderShowsAmount.call({},
  { amount_xtr: 25, can_view_amount: false, viewer_is_buyer: false,
    viewer_is_payer: false, buyer_user_id: 111 }, 222), false,
  'не-покупатель не видит сумму');
assert.strictEqual(methods.shopOrderShowsAmount.call({},
  { amount_xtr: 25, can_view_amount: true, viewer_is_payer: true,
    buyer_user_id: 111 }, 222), true,
  'подтверждённый плательщик видит сумму');
assert.strictEqual(methods.shopOrderShowsAmount.call({},
  { amount_xtr: 25, can_view_amount: true, viewer_is_buyer: false,
    buyer_user_id: 111 }, 222), false,
  'один флаг can_view_amount без связи с viewer не показывает сумму');
assert.strictEqual(methods.shopOrderAmountLabel.call({},
  { amount_xtr: null, is_free_authorization: true }), 'Бесплатно');
assert.strictEqual(methods.shopOrderAmountLabel.call({},
  { amount_xtr: null, financial_state: 'admin_bypass' }),
  'Бесплатно', 'admin bypass without a frozen public price is free');
assert.strictEqual(methods.shopOrderAmountLabel.call({},
  { amount_xtr: null, financial_state: 'admin_bypass',
    list_price_xtr: 500, price_display_label: '500 ⭐ · Для вас бесплатно' }),
  '500 ★ · Для вас бесплатно',
  'owner history keeps the real purchase-time price plus privilege');
assert.strictEqual(methods.shopOrderAmountLabel.call({},
  { amount_xtr: 25, financial_state: 'stars_paid' }), '25 ★');
assert.strictEqual(methods.shopFinancialStateLabel.call({}, 'stars_paid'),
  'Оплачено звёздами');
assert.strictEqual(methods.shopFinancialStateLabel.call({}, 'refunded'),
  'Возвращено');
assert.strictEqual(methods.shopFinancialStateLabel.call({}, 'admin_bypass'),
  'Административный запуск');
assert.strictEqual(methods.shopFinancialStateLabel.call({}, 'awaiting_payment'),
  'Ожидает оплаты');
assert.strictEqual(methods.shopFinancialStateLabel.call({}, 'none'),
  'Нет оплаты');
assert.strictEqual(methods.shopOrderDurationLabel.call({},
  { duration_seconds: 21600 }), '6 ч.',
  'duration is human, not raw seconds');
assert.strictEqual(methods.shopOrderDurationLabel.call({},
  { duration_seconds: 21600, tier_label: '6 часов' }), '6 часов',
  'the shown tier label wins and is preserved');
assert.strictEqual(methods.shopOrderScopeLabel.call({
  chatTitleFor: function (id) { return id === 111 ? 'Тестовая' : ''; },
  activeChatId: 111, activeChatTitleLabel: 'Тестовая',
}, { chat_id: 111, scope_label: 'Чат 111' }), 'Чат: Тестовая',
'scope uses the chat title, never the numeric id');
assert.strictEqual(methods.shopOrderScopeLabel.call({}, { chat_id: null }),
  'Весь бот');
assert.strictEqual(methods.shopActionTitle.call({},
  { kind: 'grant', title: 'moderation', moderation_action: 'mute' }),
  'Мут');
assert.strictEqual(methods.shopActionTitle.call({},
  { kind: 'grant', title: 'moderation', moderation_action: 'ban' }),
  'Бан');
assert.strictEqual(methods.shopActionTitle.call({},
  { kind: 'grant', title: 'moderation',
    moderation_action: 'media_restrict' }), 'Запрет медиа');
assert.strictEqual(methods.shopActionTitle.call({},
  { kind: 'directive', title: 'Поручение', product: 'avatar' }),
  'Смена аватара');
assert.strictEqual(methods.shopActionTitle.call({},
  { kind: 'grant', title: 'identity_change',
    capabilities: ['shop_avatar_replace'] }), 'Смена аватара',
  'an avatar grant is not a temporary personality');
assert.strictEqual(methods.shopActionTitle.call({},
  { kind: 'directive', title: 'Временная личность', product: 'personality' }),
  'Временная личность');
assert.strictEqual(methods.shopActionTargetLabel.call({},
  { target_label: '@u6003' }), '@u6003');

// ── 6a. Покупатель и инициатор: точная атрибуция в админке ───────────────
assert.strictEqual(
  methods.shopBuyerLabel.call({ me: { telegram_id: 111 } },
    { buyer_user_id: 111, buyer_label: '@self' }),
  'вы', 'свой заказ: «вы» важнее серверной подписи');
assert.strictEqual(
  methods.shopBuyerLabel.call({ me: { telegram_id: 111 } },
    { buyer_user_id: 222, buyer_label: '@buyer' }),
  '@buyer', 'чужой заказ: показывается серверная подпись покупателя');
assert.strictEqual(
  methods.shopBuyerLabel.call({ me: { telegram_id: 111 } },
    { buyer_user_id: 222 }),
  'ID 222', 'без подписи чужой покупатель не скрывается');
assert.strictEqual(
  methods.shopBuyerLabel.call({ me: { telegram_id: 111 } }, {}),
  '', 'без покупателя подпись пустая');

assert.strictEqual(
  methods.shopActionOwnerLabel.call({ me: { telegram_id: 111 } },
    { owner_user_id: 111, owner_label: '@self' }),
  'вы', 'свой инициатор: «вы» важнее серверной подписи');
assert.strictEqual(
  methods.shopActionOwnerLabel.call({ me: { telegram_id: 111 } },
    { owner_user_id: 222, owner_label: '@initiator' }),
  '@initiator', 'чужой инициатор: показывается серверная подпись');
assert.strictEqual(
  methods.shopActionOwnerLabel.call({ me: { telegram_id: 111 } },
    { owner_user_id: 222 }),
  'ID 222', 'без подписи чужой инициатор не скрывается');
assert.strictEqual(
  methods.shopActionOwnerLabel.call({
    me: { telegram_id: 111 },
    accessChats: [{ chat_id: 222, title: 'Чужой чат' }],
  }, { owner_user_id: 222 }),
  'ID 222',
  'owner_user_id — пользователь, а не chat_id: чужой чат не подставляется');
assert.strictEqual(
  methods.shopActionOwnerLabel.call({ me: { telegram_id: 111 } },
    { owner_user_id: null }),
  '', 'без инициатора подпись пустая');

const activeCtx = {
  shopOrders: [
    { order_id: 'a-run', display_status: 'executing' },
    { order_id: 'a-free', display_status: 'authorized_unpaid' },
    { order_id: 'a-paid', display_status: 'paid' },
    { order_id: 'a-vote', display_status: 'vote_open',
      created_at: '2026-12-14T09:00:00Z', duration_seconds: 60 },
    { order_id: 'a-owner', display_status: 'awaiting_owner' },
    { order_id: 'a-done', display_status: 'delivered' },
    { order_id: 'a-pay', display_status: 'awaiting_payment' },
    { order_id: 'a-cancel', display_status: 'cancelled' },
    { order_id: 'a-refund', display_status: 'refunded' },
    { order_id: 'a-quote', display_status: 'quoted' },
    { order_id: 'a-draft', display_status: 'draft' },
    // M4: refund/attention/expired rows are purchases, not active actions.
    { order_id: 'a-refund-pending', display_status: 'refund_pending' },
    { order_id: 'a-attention', display_status: 'attention' },
    { order_id: 'a-vote-expired', display_status: 'vote_expired' },
    { order_id: 'a-expired', display_status: 'executing',
      created_at: '2026-12-11T19:05:00+00:00', duration_seconds: 3600 },
  ],
  shopOrderIsActive: methods.shopOrderIsActive,
  shopOrderEndMs: methods.shopOrderEndMs,
};
const ACTIVE_NOW = Date.parse('2026-12-14T12:00:00Z');
const activeRows = methods.shopActiveOrders.call(
  Object.assign({}, activeCtx, { shopOrderIsActive: function (o, now) {
    return methods.shopOrderIsActive.call(activeCtx, o, now);
  } }));
assert.deepStrictEqual(activeRows.map(function (o) { return o.order_id; }),
  ['a-run', 'a-free', 'a-paid', 'a-vote', 'a-owner'],
  'active tab keeps only in-progress states and excludes expired/refund');
assert.strictEqual(methods.shopOrderIsActive.call(activeCtx,
  { display_status: 'executing', created_at: '2026-12-11T19:05:00+00:00',
    duration_seconds: 3600 }, ACTIVE_NOW), false,
  'an elapsed finite term is not active');
assert.strictEqual(methods.shopOrderIsActive.call(activeCtx,
  { display_status: 'vote_open' }, ACTIVE_NOW), true,
  'an open vote is active even when its effect term was short');
assert.strictEqual(methods.shopOrderIsActive.call(activeCtx,
  { display_status: 'refund_pending' }, ACTIVE_NOW), false,
  'refund pending is not an active action');
assert.strictEqual(methods.shopOrderIsActive.call(activeCtx,
  { display_status: 'attention' }, ACTIVE_NOW), false,
  'refund attention is not an active action');
assert.strictEqual(methods.shopOrderEndLabel.call(activeCtx,
  { display_status: 'refund_pending', created_at: '2026-12-11T19:05:00+00:00',
    duration_seconds: 3600 }, ACTIVE_NOW), '',
  'no "Действует до" for a refunded/completed order');
assert.strictEqual(methods.shopOrderEndLabel.call(activeCtx,
  { display_status: 'executing', created_at: '2026-12-20T19:05:00+00:00',
    duration_seconds: 3600 }, ACTIVE_NOW) === '', false,
  'an active finite service still shows its real end');
assert.strictEqual(methods.shopOrderEndLabel.call(activeCtx,
  { display_status: 'vote_open', created_at: '2026-12-20T19:05:00+00:00',
    duration_seconds: 3600 }, ACTIVE_NOW), '',
  'vote status never prints a misleading term end');

// M2: §17 admin free run includes semantic-intake products.
const adminIntakeCtx = {
  shopCatalog: { checkout: { admin_bypass: true }, owner_privilege: true },
  shopCheckoutKind: '', shopCheckoutProduct: null, shopCheckoutTier: null,
  shopCheckoutBusy: '', shopIntakeBusy: false, shopIntake: null,
  shopIntakeError: '', shopNotice: '', shopNoticeKind: 'info',
  shopTargets: {}, shopSelected: {},
  shopOfferEpoch: 0,
  shopUsesIntake: methods.shopUsesIntake,
  shopCanAdminRun: methods.shopCanAdminRun,
  shopIsFree: methods.shopIsFree,
  shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
  shopTargetDraft: function () {
    return { request: 'заткнуть Лёху на час', proposal: '' };
  },
  shopSetNotice: function (text, kind) {
    this.shopNotice = text; this.shopNoticeKind = kind;
  },
  api: async function () {
    return {
      status: 'preview', session_id: 's-admin',
      preview: { free: true, owner_privilege: true, price_xtr: 0,
                 fingerprint: 'fp-1' },
      message: 'Подтвердите запуск.',
    };
  },
  shopCheckoutDisabled: function () { return false; },
};
const adminIntakeProduct = {
  key: 'moderation', pricing_mode: 'tiers', executor_available: true,
  availability: { state: 'available' }, tiers: [],
};
methods.shopOpenAdminTest.call(adminIntakeCtx, adminIntakeProduct);
assert.strictEqual(adminIntakeCtx.shopCheckoutKind, 'admin',
  'admin test opens the same checkout for moderation');
assert.strictEqual(methods.shopCheckoutBlockedReason.call(adminIntakeCtx),
  '', 'admin intake checkout is not blocked by a fake contract gap');
const adminStartIntakeResult = methods.shopStartIntake.call(adminIntakeCtx);
assert.ok(adminStartIntakeResult && adminStartIntakeResult.then,
  'admin intake start reaches the async describe call');
assert.strictEqual(adminIntakeCtx.shopIntakeBusy, true,
  'admin intake start is not short-circuited by the removed client guard');
assert.ok(!/недоступен/.test(adminIntakeCtx.shopIntakeError || ''),
  'admin intake has no fake "unavailable" refusal');

// Disabled/unavailable product: no active dead «Тестировать» control. The
// predicate is false, the reason is human and visible, and a guarded
// invocation writes visible admin feedback without opening checkout.
const adminDisabledProduct = {
  key: 'task', title: 'Дать поручение', pricing_mode: 'fixed',
  price_xtr: 500, enabled: false, executor_available: true,
  admin_run_available: true, scope: 'chat',
  availability: { state: 'unavailable', reasons: ['product_disabled'],
                  reason_labels: ['товар выключен владельцем'] },
};
const adminDisabledCtx = Object.assign({}, adminIntakeCtx, {
  activeChatId: -1005778012842,
  shopCheckoutKind: '', shopCheckoutProduct: null, shopCheckoutTier: null,
  shopAdminNotice: '', shopNotice: '', shopNoticeKind: 'info',
  shopAdminTestBlockedReason: methods.shopAdminTestBlockedReason,
  shopCheckoutBlockedReason: methods.shopCheckoutBlockedReason,
  shopCheckoutConflictBlockedReason: function () { return ''; },
});
assert.strictEqual(methods.shopCanAdminRun.call(
  adminDisabledCtx, adminDisabledProduct), false,
  'disabled product has no admin test run');
const disabledReason = methods.shopAdminTestBlockedReason.call(
  adminDisabledCtx, adminDisabledProduct);
assert.ok(/выключен/i.test(disabledReason) && /тестов/i.test(disabledReason),
  'disabled test reason is concrete: ' + disabledReason);
assert.strictEqual(methods.shopOpenAdminTest.call(
  adminDisabledCtx, adminDisabledProduct), undefined);
assert.strictEqual(adminDisabledCtx.shopCheckoutKind, '',
  'blocked admin test does not open checkout');
assert.strictEqual(adminDisabledCtx.shopCheckoutProduct, null);
assert.strictEqual(adminDisabledCtx.shopAdminNotice, disabledReason,
  'admin tab receives visible feedback');
assert.strictEqual(adminDisabledCtx.shopNotice, disabledReason,
  'shared notice fallback is truthful too');
const adminDisabledModalCtx = Object.assign({}, adminDisabledCtx, {
  shopCheckoutKind: 'admin', shopCheckoutProduct: adminDisabledProduct,
});
assert.strictEqual(methods.shopCheckoutBlockedReason.call(
  adminDisabledModalCtx), disabledReason,
  'admin checkout modal shows the same disabled reason');
// Enabled product keeps the test flow (including explicit admin run with
// invalid/missing price, which stays a separate admin bypass).
const adminEnabledProduct = Object.assign({}, adminDisabledProduct, {
  enabled: true, availability: { state: 'not_configured',
                                reasons: ['invalid_price'],
                                reason_labels: ['цена настроена некорректно'] },
});
const adminEnabledCtx = Object.assign({}, adminDisabledCtx, {
  shopCheckoutKind: '', shopCheckoutProduct: null, shopCheckoutTier: null,
  shopAdminNotice: '', shopNotice: '',
});
assert.strictEqual(methods.shopCanAdminRun.call(
  adminEnabledCtx, adminEnabledProduct), true,
  'enabled product admin test remains available');
assert.strictEqual(methods.shopAdminTestBlockedReason.call(
  adminEnabledCtx, adminEnabledProduct), '');
methods.shopOpenAdminTest.call(adminEnabledCtx, adminEnabledProduct);
assert.strictEqual(adminEnabledCtx.shopCheckoutKind, 'admin',
  'enabled product admin test opens checkout');
assert.strictEqual(adminEnabledCtx.shopAdminNotice, '',
  'successful open clears stale admin notice');

// ── 6b. Ошибка чтения покупок ≠ «покупок нет» ───────────────────────────
const okOrders = methods.shopOrdersState.call({},
  { ok: true, shop_available: true, orders: [] });
assert.deepStrictEqual(okOrders, { orders: [], error: '' },
  'подтверждённое отсутствие покупок — валидный пустой список');
const failedOrders = methods.shopOrdersState.call({},
  { ok: false, shop_available: false, orders: [], detail: 'store down' });
assert.strictEqual(failedOrders.orders.length, 0);
assert.ok(/store down/.test(failedOrders.error),
  'серверная причина ошибки показывается, а не пустой успех');

// ── 6c. Admin-кнопки: цена не блокирует бесплатный запуск ────────────────
assert.strictEqual(methods.shopAdminCheckoutBlocked.call({}, {
  price_state: 'missing', executor_available: true,
  availability: { state: 'available' },
}), '', 'admin: missing price не блокирует запуск');
assert.ok(/исполнитель/i.test(methods.shopAdminCheckoutBlocked.call({}, {
  price_state: 'configured', executor_available: false,
  availability: { state: 'available' },
})), 'admin: отсутствующий исполнитель блокирует запуск');

// ── 6d. openInvoice: версия SDK и отсутствие выброшенной ошибки ─────────
const invoiceNotices = [];
const invoiceCtx = {
  shopSetNotice: function (text, kind) {
    invoiceNotices.push({ text: text, kind: kind });
  },
  loadShopOrders: function () {},
};
let invoiceCalls = 0;
global.window.Telegram = { WebApp: {
  isVersionAtLeast: function () { return false; },
  openInvoice: function () { invoiceCalls += 1; },
} };
methods.shopOpenInvoice.call(invoiceCtx, 'https://t.me/$old', 'o-old');
assert.strictEqual(invoiceCalls, 0, 'SDK < 6.1: openInvoice не вызывается');
assert.strictEqual(invoiceNotices.length, 1, 'старый SDK получает сообщение');
assert.strictEqual(invoiceNotices[0].kind, 'warn');
assert.ok(/6\.1/.test(invoiceNotices[0].text), 'сообщение называет версию');

invoiceNotices.length = 0;
let finishInvoice;
global.window.Telegram = { WebApp: {
  isVersionAtLeast: function (v) { return v === '6.1'; },
  openInvoice: function (link, callback) { invoiceCalls += 1; finishInvoice = callback; },
} };
invoiceCtx.shopCheckoutProduct = {key: 'personality'};
methods.shopOpenInvoice.call(invoiceCtx, 'https://t.me/$new', 'o-new');
assert.strictEqual(invoiceCalls, 1, 'SDK >= 6.1: openInvoice вызывается');
assert.strictEqual(invoiceNotices.length, 0, 'успешный вызов без лишних notices');
invoiceCtx.shopCheckoutProduct = {key: 'personality'};
finishInvoice('cancelled');
assert.strictEqual(invoiceNotices.length, 0, 'старое окно не пишет в новую карточку');
methods.shopOpenInvoice.call(invoiceCtx, 'https://t.me/$next', 'o-next');
invoiceCtx.shopCheckoutProduct = null;
finishInvoice('paid');
assert.match(invoiceNotices[0].text, /Ждём подтверждения сервера/);
global.window.Telegram = null;

// ── 6e. Админ-журнал заказов, голосования, пакет генераций ──────────────
const orderQueryCtx = {
  shopAdminOrderFilters: {
    q: 'a b', status: 'paid', product: 'task', scope: 'chat', period: '7d',
  },
};
assert.strictEqual(methods.shopAdminOrderQuery.call(orderQueryCtx),
  '/api/shop/admin/orders?limit=300&q=a%20b&status=paid&product=task'
  + '&scope=chat&period=7d', 'фильтры заказов уходят на сервер');
const emptyQueryCtx = { shopAdminOrderFilters: {} };
assert.strictEqual(methods.shopAdminOrderQuery.call(emptyQueryCtx),
  '/api/shop/admin/orders?limit=300', 'по умолчанию — только лимит');

const statusCtx = {
  shopScopeLabel: function () { return 'Весь бот'; },
  shopAdminOverview: { settings: {
    checkout: { state: 'open' },
    payment_secret_configured: true,
    context_provider_configured: true,
    scope_label: 'Весь бот',
    native_panel: { available: true },
    image: { pack_size: 5, price_label: '25 ⭐️', free_daily: 0 },
  } },
  shopTimers: { available: true, scope: 'chat', inherited: false },
};
const statusRows = methods.shopAdminStatusRows.call(statusCtx);
assert.ok(statusRows.some(function (r) {
  return r.label === 'Нативная панель' && /Подключена/.test(r.value);
}), 'настройки показывают реальное состояние нативной панели');
assert.ok(statusRows.some(function (r) {
  return r.label === 'Таймеры голосований' && /Свои таймеры чата/.test(r.value);
}), 'настройки показывают источник таймеров голосований');
assert.ok(statusRows.some(function (r) {
  return r.label === 'Пакет генераций'
    && r.value === '5 генераций · 25 ★';
}), 'настройки показывают фактический размер пакета и одну валютную метку');
assert.strictEqual(methods.shopStorefrontPriceLabel.call({}, {
  key: 'paid', pricing_mode: 'fixed', price_xtr: 25,
  price_state: 'configured', storefront_price_label: '25 ⭐️',
}), '25 ★', 'витрина приводит серверную цену к одному знаку валюты');
assert.ok(statusRows.some(function (r) {
  return r.label === 'Бесплатных в сутки' && /безлимит/.test(r.value);
}), '0 бесплатных в сутки — безлимит, а не «нет»');
assert.strictEqual(
  methods.shopVoteFinancialLabel.call({}, { financial_state: 'unknown' }),
  'Нет данных', 'unknown commercial state is human-readable');
assert.strictEqual(
  methods.shopVoteFinancialLabel.call({}, { financial_state: 'stars_paid' }),
  'Оплачено');

const imageEditorCtx = {
  shopProductDescription: function () { return 'd'; },
  shopAdminDraft: null,
  shopAdminDraftOriginal: '',
};
methods.shopAdminOpenEditor.call(imageEditorCtx, {
  key: 'image_generation', title: 'Генерации', enabled: true,
  price_state_raw: 'paid', price_xtr_raw: 25, tiers_raw_present: false,
  tiers: [], scope_label: 'Весь бот',
  image_billing: { pack_size: 4, free_daily: 2, stars_enabled: true,
                   resume_pending: false },
});
assert.strictEqual(imageEditorCtx.shopAdminDraft.pack_size, 4,
  'редактор генераций показывает размер пакета');
assert.strictEqual(imageEditorCtx.shopAdminDraft.free_daily, 2,
  'редактор генераций показывает суточную квоту');
assert.strictEqual(imageEditorCtx.shopAdminDraft.resume_pending, false,
  'редактор генераций показывает режим продолжения запроса');

// ── 6f. Баланс: реальные кредиты и пакет ────────────────────────────────
assert.strictEqual(methods.shopBalancePrimaryLabel.call({
  shopBalance: { credits_available: true, credits: 4,
                 free: { available: true, status: 'available' } },
}), '4 генерации', 'баланс показывает купленные кредиты');
assert.strictEqual(methods.shopBalancePrimaryLabel.call({
  shopBalance: { credits_available: true, credits: 1,
                 free: { available: true, status: 'available' } },
}), '1 генерация', 'баланс использует русское склонение для одного кредита');
assert.strictEqual(methods.shopPackSizeLabel.call({
  shopCheckoutProduct: { key: 'image_generation', pack_size: 5 },
  shopBalance: null,
  shopPackSize: methods.shopPackSize,
}), '5 генераций', 'checkout показывает серверный размер пакета до покупки');
assert.ok(/Бесплатных сегодня: 1/.test(methods.shopBalanceHint.call({
  shopBalance: { credits_available: true, credits: 4,
                 free: { available: true, status: 'available',
                         remaining: 1 } },
})), 'баланс показывает остаток бесплатной квоты');

// ── 6g. Owner-free: one actual price, no public price/privilege label ────
function ownerCheckoutCtx(owner, product) {
  return {
    shopCatalog: { owner_privilege: owner,
                   checkout: { state: 'open', paid: true, free: true } },
    shopCheckoutKind: 'user',
    shopCheckoutBusy: '',
    shopCheckoutProduct: product,
    shopCheckoutTier: null,
    shopSelected: {},
    shopTierOptions: methods.shopTierOptions,
    shopSelectedTier: methods.shopSelectedTier,
    shopStorefrontTiers: methods.shopStorefrontTiers,
    shopCheckoutTierOptions: methods.shopCheckoutTierOptions,
    shopTierPriceLabel: methods.shopTierPriceLabel,
    shopPriceLabel: methods.shopPriceLabel,
    shopProductPriceLabel: methods.shopProductPriceLabel,
    shopOwnerFreeLabel: methods.shopOwnerFreeLabel,
    shopOwnerPrivilege: methods.shopOwnerPrivilege,
    shopStorefrontPrivilegeLabel: methods.shopStorefrontPrivilegeLabel,
    shopCheckoutPrivilegeLabel: methods.shopCheckoutPrivilegeLabel,
    shopCheckoutPriceLabel: methods.shopCheckoutPriceLabel,
    shopCheckoutCtaLabel: methods.shopCheckoutCtaLabel,
    shopCheckoutFooterNote: methods.shopCheckoutFooterNote,
    shopCheckoutSummaryLabel: methods.shopCheckoutSummaryLabel,
    shopCheckoutBlocked: methods.shopCheckoutBlocked,
    shopCanPurchase: methods.shopCanPurchase,
    shopIsFree: methods.shopIsFree,
    shopTierPrice: methods.shopTierPrice,
    shopUsesIntake: methods.shopUsesIntake,
    shopPackSize: methods.shopPackSize,
    shopTargets: {},
    shopTargetDraft: methods.shopTargetDraft,
    shopAvatarImageReady: methods.shopAvatarImageReady,
    shopBalance: { packages: { size: 3 } },
  };
}
const ownerPersonality = {
  key: 'personality', pricing_mode: 'fixed', price_xtr: 25,
  availability: { state: 'available' },
};
const ownerCtx = ownerCheckoutCtx(true, ownerPersonality);
assert.strictEqual(methods.shopStorefrontPriceLabel.call(ownerCtx, ownerPersonality),
  '25 ★', 'owner storefront shows the real public price');
assert.strictEqual(methods.shopStorefrontPrivilegeLabel.call(ownerCtx, ownerPersonality),
  'Для вас бесплатно', 'owner storefront adds one compact privilege label');
assert.strictEqual(methods.shopCheckoutPriceLabel.call(ownerCtx), '25 ★',
  'owner checkout shows the real configured price');
assert.strictEqual(methods.shopCheckoutPrivilegeLabel.call(ownerCtx),
  'Для вас бесплатно', 'owner checkout shows the personal waiver');
assert.strictEqual(methods.shopOwnerFreeLabel.call(ownerCtx),
  'Для вас бесплатно');
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ownerCtx),
  'Изменить личность', 'owner CTA names the action');
assert.strictEqual(methods.shopCheckoutSummaryLabel.call(ownerCtx),
  'После запуска');
assert.ok(!/Stars|оплат|звёзд/i.test(
  methods.shopCheckoutFooterNote.call(ownerCtx)),
  'owner checkout has no Stars/no-debit copy');
const ownerTiered = {
  key: 'personality', pricing_mode: 'tiers', has_tiers: true,
  default_duration_seconds: 3600,
  tiers: [
    { id: 'hour', name: 'Час', duration_seconds: 3600, price_xtr: 25 },
    { id: 'day', name: 'День', duration_seconds: 86400, price_xtr: 100 },
  ],
  availability: { state: 'available' },
};
const ownerTieredCtx = ownerCheckoutCtx(true, ownerTiered);
const ownerTierRows = methods.shopStorefrontTiers.call(ownerTieredCtx, ownerTiered);
assert.deepStrictEqual(ownerTierRows.map(function (t) { return t.priceLabel; }),
  ['25 ★', '100 ★'], 'owner storefront keeps real tier prices');
assert.strictEqual(
  methods.shopStorefrontPrivilegeLabel.call(ownerTieredCtx, ownerTiered),
  'Для вас бесплатно', 'owner gets one card-level privilege label');
const ownerCheckoutRows = methods.shopCheckoutTierOptions.call(
  ownerTieredCtx, ownerTiered);
assert.deepStrictEqual(ownerCheckoutRows.map(function (t) { return t.priceLabel; }),
  ['25 ★', '100 ★'], 'owner checkout keeps real tier prices');
assert.strictEqual(methods.shopTierPriceLabel.call(ownerTieredCtx,
  ownerCheckoutRows[0]), '25 ★');
assert.strictEqual(methods.shopCheckoutPrivilegeLabel.call(ownerTieredCtx),
  'Для вас бесплатно', 'owner checkout has one compact privilege label');

const memberCtx = ownerCheckoutCtx(false, ownerPersonality);
assert.strictEqual(methods.shopStorefrontPriceLabel.call(memberCtx, ownerPersonality),
  '25 ★', 'ordinary member keeps the public storefront price');
assert.strictEqual(methods.shopCheckoutPriceLabel.call(memberCtx), '25 ★');
assert.strictEqual(methods.shopCheckoutCtaLabel.call(memberCtx),
  'Оплатить 25 ★');

// Invalid or missing required price is a truthful config error for owner and
// member alike: no «Для вас бесплатно», no enabled action. Explicit valid 0
// stays free for everyone; a valid paid price keeps the owner privilege.
for (const pricing of [
  { pricing_mode: 'fixed', price_xtr: 'abc', price_state: 'invalid',
    pricing_issue: 'invalid_price' },
  { pricing_mode: 'fixed', price_xtr: null, price_state: 'invalid',
    pricing_issue: 'fixed_price_missing' },
]) {
  const badProduct = Object.assign({
    key: 'task',
    availability: { state: 'not_configured', reasons: ['invalid_price'],
                    reason_labels: ['цена настроена некорректно'] },
  }, pricing);
  const errorText = 'Цена настроена некорректно. Нужна настройка администратора.';
  const ownerBad = ownerCheckoutCtx(true, badProduct);
  const memberBad = ownerCheckoutCtx(false, badProduct);
  for (const ctx of [ownerBad, memberBad]) {
    assert.strictEqual(methods.shopStorefrontPriceLabel.call(ctx, badProduct),
      'Недоступно', 'invalid/missing price is never a numeric price');
    assert.strictEqual(methods.shopStorefrontPrivilegeLabel.call(ctx, badProduct),
      '', 'no personal privilege note for broken price');
    assert.strictEqual(methods.shopCheckoutPriceLabel.call(ctx), 'Недоступно');
    assert.strictEqual(methods.shopCheckoutPrivilegeLabel.call(ctx), '');
    assert.strictEqual(methods.shopCheckoutBlocked.call(ctx, badProduct), errorText);
    assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctx),
      'Покупка недоступна');
    assert.strictEqual(methods.shopCanPurchase.call(ctx, badProduct), false);
  }
  assert.strictEqual(
    methods.shopCheckoutBlocked.call(ownerBad, badProduct),
    methods.shopCheckoutBlocked.call(memberBad, badProduct),
    'owner and member see the same truthful configuration reason');
}
const explicitFreeTask = {
  key: 'task', pricing_mode: 'fixed', price_xtr: 0,
  price_state: 'configured', availability: { state: 'available' },
};
const ownerFreeTaskCtx = ownerCheckoutCtx(true, explicitFreeTask);
assert.strictEqual(methods.shopStorefrontPriceLabel.call(
  ownerFreeTaskCtx, explicitFreeTask), 'Бесплатно');
assert.strictEqual(methods.shopStorefrontPrivilegeLabel.call(
  ownerFreeTaskCtx, explicitFreeTask), '');
assert.strictEqual(methods.shopCheckoutPrivilegeLabel.call(ownerFreeTaskCtx), '');
const validPaidTask = {
  key: 'task', pricing_mode: 'fixed', price_xtr: 500,
  price_state: 'configured', availability: { state: 'available' },
};
const ownerPaidTaskCtx = ownerCheckoutCtx(true, validPaidTask);
assert.strictEqual(methods.shopStorefrontPriceLabel.call(
  ownerPaidTaskCtx, validPaidTask), '500 ★');
assert.strictEqual(methods.shopStorefrontPrivilegeLabel.call(
  ownerPaidTaskCtx, validPaidTask), 'Для вас бесплатно');
assert.strictEqual(methods.shopCheckoutPrivilegeLabel.call(ownerPaidTaskCtx),
  'Для вас бесплатно');

// ── 6h. CTA by product/action/stage, not a generic free label ────────────
function freeProduct(key) {
  return { key: key, pricing_mode: 'free', availability: { state: 'available' } };
}
const ctaFreeCtx = ownerCheckoutCtx(false, freeProduct('personality'));
ctaFreeCtx.shopTargets.avatar = { avatar_asset_id: 'avat_1' };
[
  ['personality', 'Изменить личность'],
  ['task', 'Запустить поручение'],
  ['avatar', 'Установить аватар'],
  ['image_generation', 'Получить пакет'],
].forEach(function (pair) {
  ctaFreeCtx.shopCheckoutProduct = freeProduct(pair[0]);
  assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaFreeCtx), pair[1],
    'free CTA for ' + pair[0]);
});
ctaFreeCtx.shopCheckoutProduct = {
  key: 'image_generation', pricing_mode: 'fixed', price_xtr: 100,
  availability: { state: 'available' },
};
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaFreeCtx),
  'Купить 3 генерации за 100 ★', 'paid generation CTA names the pack and amount');
ctaFreeCtx.shopCheckoutProduct = {
  key: 'task', pricing_mode: 'fixed', price_xtr: 25,
  availability: { state: 'available' },
};
assert.strictEqual(methods.shopCheckoutCtaLabel.call(ctaFreeCtx),
  'Оплатить 25 ★');
['Получить бесплатно', 'Запустить бесплатно', 'Подтвердить бесплатно',
  'Подтвердить и оплатить'].forEach(function (banned) {
  assert.notStrictEqual(methods.shopCheckoutCtaLabel.call(ctaFreeCtx), banned,
    'generic label must not be used: ' + banned);
});

// ── 6i. Stale confirm refreshes through the real server response shape ──
const confirmFingerprint = (async function () {
  let confirmPosted = null;
  let describePosted = null;
  const notices = [];
  const fpCtx = {
    shopIntake: { status: 'preview', session_id: 'sess-fp',
                  preview: { fingerprint: 'fp-shown', free: false,
                             price_xtr: 4,
                             conditions: 'Предложение. Стоимость: 4 ★.' } },
    shopCheckoutProduct: { key: 'personality_vote' },
    shopIntakeBusy: false,
    shopIntakeCanConfirm: methods.shopIntakeCanConfirm,
    shopIntakeIsFree: methods.shopIntakeIsFree,
    shopIntakeStartedNotice: methods.shopIntakeStartedNotice,
    shopIntakeStatusMessage: methods.shopIntakeStatusMessage,
    shopRefreshIntakePreview: methods.shopRefreshIntakePreview,
    shopTargetDraft: function () {
      return { proposal: 'Более спокойная и ироничная личность' };
    },
    shopSetNotice: function (text, kind) { notices.push({ text, kind }); },
    loadShopOrders: async function () {},
    shopCloseCheckout: function () {},
    api: async function (url, opts) {
      const body = JSON.parse(opts.body);
      if (url.endsWith('/api/shop/confirm')) {
        confirmPosted = body;
        // The real server returns unavailable with an empty preview when the
        // shown material token no longer matches.
        return { status: 'unavailable', session_id: 'sess-fp',
                 preview: {}, message: 'Условия предложения изменились — ' +
                   'звёзды не списаны.' };
      }
      assert.ok(url.endsWith('/api/shop/describe'), url);
      describePosted = body;
      return { status: 'preview', session_id: 'sess-fp',
               preview: { fingerprint: 'fp-fresh', free: false,
                          price_xtr: 4, conditions: 'Обновлённое предложение.' } };
    },
  };
  await methods.shopConfirmIntake.call(fpCtx);
  assert.strictEqual(confirmPosted.session_id, 'sess-fp');
  assert.strictEqual(confirmPosted.fingerprint, 'fp-shown',
    'confirm request carries the material token shown to the user');
  assert.strictEqual(describePosted.session_id, 'sess-fp',
    'stale confirm refreshes the same durable session');
  assert.strictEqual(describePosted.product_key, 'personality_vote');
  assert.strictEqual(describePosted.text,
    'Более спокойная и ироничная личность');
  assert.strictEqual(fpCtx.shopIntake.preview.fingerprint, 'fp-fresh',
    'a fresh server preview replaces the stale card without a new order');
  assert.strictEqual(fpCtx.shopIntakeError, '');
  assert.ok(notices.length && /Условия предложения изменились/.test(
    notices[notices.length - 1].text), 'the user sees the refresh state');

  // Free stale + failed describe must keep the free context: no Stars text in
  // the visible error, even though the server message contains it.
  const freeCtx = Object.assign({}, fpCtx, {
    shopIntake: { status: 'preview', session_id: 'sess-free',
                  preview: { fingerprint: 'fp-free', free: true,
                             price_xtr: 0,
                             conditions: 'Предложение. Стоимость: Бесплатно.' } },
    shopIntakeError: '',
    shopSetNotice: function () {},
    shopTargetDraft: function () {
      return { proposal: 'Более спокойная и ироничная личность' };
    },
    api: async function (url) {
      if (url.endsWith('/api/shop/confirm')) {
        return { status: 'unavailable', session_id: 'sess-free',
                 preview: {}, message: 'Условия изменились — звёзды не списаны.' };
      }
      return { status: 'unavailable', session_id: 'sess-free',
               preview: {}, message: 'Не удалось обновить — звёзды не списаны.' };
    },
  });
  await methods.shopConfirmIntake.call(freeCtx);
  assert.ok(freeCtx.shopIntakeError, 'free failed refresh has a visible error');
  ['Stars', 'звёзд', 'оплат', 'счёт', 'возврат'].forEach(function (word) {
    assert.ok(freeCtx.shopIntakeError.toLowerCase()
      .indexOf(word.toLowerCase()) < 0,
      'free stale error must not contain ' + word + ': ' + freeCtx.shopIntakeError);
  });

  // Free direct checkout: a server message with paid wording must not become
  // the user-facing free error.
  const freeErrorNotices = [];
  const freeCheckoutCtx = {
    shopResetCheckoutOffer: methods.shopResetCheckoutOffer,
    shopCheckoutProduct: { key: 'task', pricing_mode: 'free',
                           availability: { state: 'available' } },
    shopCheckoutKind: 'user',
    shopCheckoutBusy: '',
    shopCatalog: { checkout: { state: 'open', paid: true, free: true } },
    shopCheckoutTier: null,
    shopSelected: {},
    shopTierOptions: methods.shopTierOptions,
    shopSelectedTier: methods.shopSelectedTier,
    shopIsFree: methods.shopIsFree,
    shopTierPrice: methods.shopTierPrice,
    shopCheckoutBlocked: methods.shopCheckoutBlocked,
    shopNeedsUserInput: methods.shopNeedsUserInput,
    shopRequiresPrompt: methods.shopRequiresPrompt,
    shopImagePromptError: methods.shopImagePromptError,
    shopTargetDraft: function () { return { request: 'Считай до десяти' }; },
    shopTargetPayload: methods.shopTargetPayload,
    shopSetNotice: function (text, kind) {
      freeErrorNotices.push({ text: text, kind: kind });
    },
    loadShopOrders: async function () {},
    loadShop: async function () {},
    api: async function () {
      return { status: 'closed',
               message: 'Платная покупка недоступна. Stars не списывались.' };
    },
  };
  await methods.shopStartCheckout.call(freeCheckoutCtx,
    freeCheckoutCtx.shopCheckoutProduct, 'user');
  const freeNotice = freeErrorNotices[freeErrorNotices.length - 1].text;
  assert.strictEqual(freeNotice, 'Покупка не начата. Попробуйте ещё раз.');
  ['Stars', 'звёзд', 'оплат', 'счёт', 'возврат'].forEach(function (word) {
    assert.ok(freeNotice.toLowerCase().indexOf(word.toLowerCase()) < 0,
      'free checkout error must not contain ' + word + ': ' + freeNotice);
  });

  function runFreeCheckout(apiImpl) {
    const notices = [];
    const ctx = Object.assign({}, freeCheckoutCtx, {
      shopSetNotice: function (text) { notices.push(text); },
      api: apiImpl,
    });
    return methods.shopStartCheckout.call(ctx, ctx.shopCheckoutProduct,
      'user').then(function () {
        return notices[notices.length - 1] || '';
      });
  }
  function assertFreeNeutral(text, label) {
    ['Платная', 'оплат', 'платёж', 'счёт', 'возврат', 'Stars', 'звёзд']
      .forEach(function (word) {
        assert.ok(text.toLowerCase().indexOf(word.toLowerCase()) < 0,
          label + ' must not contain ' + word + ': ' + text);
      });
  }
  for (const staleStatus of ['stale', 'catalog_changed', 'conflict']) {
    const text = await runFreeCheckout(async function () {
      return { status: staleStatus };
    });
    assert.ok(/Предложение изменилось/.test(text), staleStatus + ': ' + text);
    assertFreeNeutral(text, 'free ' + staleStatus);
  }
  for (const httpStatus of [409, 412]) {
    const text = await runFreeCheckout(async function () {
      throw { status: httpStatus };
    });
    assert.ok(/Предложение изменилось/.test(text), String(httpStatus) + ': ' + text);
    assertFreeNeutral(text, 'free ' + httpStatus);
  }
  const notConfigured = await runFreeCheckout(async function () {
    return { status: 'not_configured',
             message: 'У товара не задана цена — оплата не создаётся.' };
  });
  assertFreeNeutral(notConfigured, 'free not_configured');

  const paidNotices = [];
  const paidProduct = { key: 'personality', pricing_mode: 'fixed',
    price_xtr: 25, availability: { state: 'available' } };
  const paidCtx = Object.assign({}, freeCheckoutCtx, {
    shopCheckoutProduct: paidProduct,
    shopTargetDraft: function () { return { core_text: 'спокойнее' }; },
    shopSetNotice: function (text) { paidNotices.push(text); },
    api: async function () { return { status: 'stale' }; },
  });
  await methods.shopStartCheckout.call(paidCtx, paidCtx.shopCheckoutProduct,
    'user');
  const paidStale = paidNotices[paidNotices.length - 1];
  assert.ok(/Оплата не начата/.test(paidStale)
    && /Звёзды не списывались/.test(paidStale), paidStale);
  paidNotices.length = 0;
  paidCtx.shopCheckoutProduct = paidProduct;
  paidCtx.shopCatalog = freeCheckoutCtx.shopCatalog;
  paidCtx.api = async function () { throw { status: 409 }; };
  await methods.shopStartCheckout.call(paidCtx, paidCtx.shopCheckoutProduct,
    'user');
  const paid409 = paidNotices[paidNotices.length - 1];
  assert.ok(/Оплата не начата/.test(paid409)
    && /Звёзды не списывались/.test(paid409), paid409);

  function startIntakeCtx(product, owner, response) {
    return {
      shopCheckoutProduct: product,
      shopCheckoutKind: 'user',
      shopIntake: null,
      shopIntakeBusy: false,
      shopCatalog: { owner_privilege: !!owner,
                     checkout: { state: 'open', paid: true, free: true } },
      shopIsFree: methods.shopIsFree,
      shopTierPrice: methods.shopTierPrice,
      shopSelected: {},
      shopTierOptions: methods.shopTierOptions,
      shopSelectedTier: methods.shopSelectedTier,
      shopTargetDraft: function () {
        return { request: 'заткнуть Лёху', proposal: 'спокойнее' };
      },
      shopSetNotice: function () {},
      api: async function () { return response; },
    };
  }
  const freeIntakeProduct = { key: 'moderation', pricing_mode: 'free',
                              availability: { state: 'available' } };
  const paidIntakeProduct = { key: 'personality_vote', pricing_mode: 'fixed',
                              price_xtr: 25,
                              availability: { state: 'available' } };
  const serverUnavailable = {
    status: 'unavailable', session_id: 's-free',
    message: 'Магазин временно недоступен. Звёзды не списаны.',
  };
  const freeStart = startIntakeCtx(freeIntakeProduct, false,
    serverUnavailable);
  await methods.shopStartIntake.call(freeStart, freeIntakeProduct);
  assert.ok(freeStart.shopIntake && freeStart.shopIntake.message);
  ['Звёзд', 'звёзд', 'оплат', 'счёт', 'возврат', 'Платная'].forEach(
    function (word) {
      assert.ok(freeStart.shopIntake.message.toLowerCase()
        .indexOf(word.toLowerCase()) < 0,
        'free intake start must not contain ' + word + ': '
        + freeStart.shopIntake.message);
    });
  const freeErrorStart = startIntakeCtx(freeIntakeProduct, false,
    { status: 'error', session_id: 's-free',
      message: 'Магазин временно недоступен. Звёзды не списаны.' });
  await methods.shopStartIntake.call(freeErrorStart, freeIntakeProduct);
  assert.ok(freeErrorStart.shopIntake
    && !/звёзд|оплат|счёт|возврат/i.test(freeErrorStart.shopIntake.message),
    freeErrorStart.shopIntake.message);

  const ownerStart = startIntakeCtx(paidIntakeProduct, true,
    serverUnavailable);
  await methods.shopStartIntake.call(ownerStart, paidIntakeProduct);
  assert.ok(ownerStart.shopIntake
    && !/звёзд|оплат|счёт|возврат/i.test(ownerStart.shopIntake.message),
    ownerStart.shopIntake.message);

  const paidStart = startIntakeCtx(paidIntakeProduct, false,
    serverUnavailable);
  await methods.shopStartIntake.call(paidStart, paidIntakeProduct);
  assert.ok(/Звёзды не списаны/.test(paidStart.shopIntake.message),
    'paid intake start keeps the server no-debit message');

  // Selecting a replacement invalidates an old avatar before the upload
  // settles; success then binds the new server-issued reference and filename.
  const originalFileReader = global.FileReader;
  const originalImage = global.Image;
  global.Image = class { async decode() {} };
  global.FileReader = function () {
    this.readAsDataURL = function () {
      this.result = 'data:image/png;base64,iVBORw0KGgo=';
      this.onload();
    };
  };
  try {
    const replacement = { name: 'new-avatar.png', type: 'image/png' };
    const avatarUploadCtx = {
      activeChatId: -1005778012842,
      shopTargets: { avatar: { avatar_name: 'old-avatar.png',
        avatar_mime: 'image/png', avatar_asset_id: 'old-asset',
        avatar_preview_data_url: 'data:image/png;base64,old' } },
      shopAdminAvatarUpload: { filename: 'old-avatar.png', asset_id: 'old-asset' },
      shopAdminAvatarBusy: false,
      shopAdminNotice: '',
      shopTargetDraft: methods.shopTargetDraft,
      shopTargetPayload: methods.shopTargetPayload,
      shopNeedsUserInput: methods.shopNeedsUserInput,
      shopAvatarImageReady: methods.shopAvatarImageReady,
      shopAvatarReferenceLabel: methods.shopAvatarReferenceLabel,
      shopAdminUploadAvatar: methods.shopAdminUploadAvatar,
      api: async function () { throw new Error('upload refused'); },
    };
    await methods.shopAdminUploadAvatar.call(avatarUploadCtx,
      { target: { files: [replacement] } });
    assert.deepStrictEqual(avatarUploadCtx.shopTargets.avatar, {
      avatar_name: 'new-avatar.png', avatar_mime: 'image/png',
    }, 'failed replacement leaves only its name, not the old asset reference');
    assert.strictEqual(methods.shopAvatarImageReady.call(avatarUploadCtx,
      { key: 'avatar' }), false,
    'failed replacement cannot confirm the previously selected image');
    assert.strictEqual(methods.shopTargetPayload.call(avatarUploadCtx,
      { key: 'avatar' }), null,
    'failed replacement does not build a payload from filename alone');

    avatarUploadCtx.api = async function () {
      return { ok: true, asset_id: 'new-asset', filename: 'new-avatar.png',
        target: { description: 'new-avatar.png', mime_type: 'image/png' } };
    };
    await methods.shopAdminUploadAvatar.call(avatarUploadCtx,
      { target: { files: [replacement] } });
    assert.strictEqual(methods.shopAvatarImageReady.call(avatarUploadCtx,
      { key: 'avatar' }), true);
    assert.strictEqual(methods.shopAvatarReferenceLabel.call(avatarUploadCtx,
      { key: 'avatar' }), 'new-avatar.png');
    assert.strictEqual(methods.shopAvatarPreviewUrl.call(avatarUploadCtx,
      { key: 'avatar' }), 'data:image/png;base64,iVBORw0KGgo=');
    assert.deepStrictEqual(methods.shopTargetPayload.call(avatarUploadCtx,
      { key: 'avatar' }), {
      description: 'new-avatar.png', mime_type: 'image/png',
      asset_id: 'new-asset',
    });

    avatarUploadCtx.api = async function () {
      return { ok: true, filename: 'incomplete.png', target: {
        description: 'incomplete.png', mime_type: 'image/png',
      } };
    };
    await methods.shopAdminUploadAvatar.call(avatarUploadCtx,
      { target: { files: [{ name: 'incomplete.png', type: 'image/png' }] } });
    assert.strictEqual(methods.shopAvatarImageReady.call(avatarUploadCtx,
      { key: 'avatar' }), false,
    'успешный HTTP без asset_id не выдаётся за загруженное изображение');
    assert.strictEqual(methods.shopAvatarPreviewUrl.call(avatarUploadCtx,
      { key: 'avatar' }), '', 'неполный ответ не сохраняет старое превью');

    let releaseOldUpload;
    avatarUploadCtx.api = function () {
      return new Promise(function (resolve) { releaseOldUpload = resolve; });
    };
    const oldUpload = methods.shopAdminUploadAvatar.call(avatarUploadCtx,
      { target: { files: [{ name: 'old-pending.png', type: 'image/png' }] } });
    await Promise.resolve();
    avatarUploadCtx.api = async function () {
      return { ok: true, asset_id: 'newest-asset', filename: 'newest.png',
        target: { description: 'newest.png', mime_type: 'image/png' } };
    };
    await methods.shopAdminUploadAvatar.call(avatarUploadCtx,
      { target: { files: [{ name: 'newest.png', type: 'image/png' }] } });
    releaseOldUpload({ ok: true, asset_id: 'stale-asset',
      target: { description: 'old-pending.png', mime_type: 'image/png' } });
    await oldUpload;
    assert.strictEqual(avatarUploadCtx.shopTargets.avatar.avatar_asset_id,
      'newest-asset', 'запоздалый ответ не перезаписывает новую загрузку');
    assert.strictEqual(methods.shopAvatarReferenceLabel.call(avatarUploadCtx,
      { key: 'avatar' }), 'newest.png');
  } finally {
    if (originalImage === undefined) delete global.Image;
    else global.Image = originalImage;
    if (originalFileReader === undefined) delete global.FileReader;
    else global.FileReader = originalFileReader;
  }
})().then(function () {
  console.log('SHOP-UI-OK');
}).catch(function (err) {
  console.error(err);
  process.exitCode = 1;
});

// ── 7. Разметка: витрина, отдельное управление, модальный checkout ───────
const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
  'index.html'), 'utf8');
for (const marker of ['data-shop-page', 'data-shop-products',
  'data-shop-orders', 'data-shop-active', 'data-shop-admin',
  'data-shop-admin-products', 'data-shop-admin-orders',
  'data-shop-admin-actions', 'data-shop-admin-finance',
  'data-shop-admin-settings', 'data-shop-admin-editor',
  'data-shop-admin-banner', 'data-shop-confirm', 'data-shop-balance',
  'data-shop-target-prompt', 'data-shop-personality-text',
  'data-shop-task-text', 'data-shop-moderation-text', 'data-shop-vote-text',
  'data-shop-admin-blocked',
  'data-shop-intake', 'data-shop-intake-preview',
  'data-shop-intake-error',
  'data-shop-admin-orders-error', 'data-shop-admin-order',
  'data-shop-admin-order-detail', 'data-shop-admin-refund',
  'data-shop-admin-cancel', 'data-shop-timers',
  'data-shop-timers-save', 'data-shop-admin-avatar-upload',
  'data-shop-admin-votes', 'data-shop-admin-history',
  'data-shop-admin-emergency', 'data-shop-admin-stop',
  'data-shop-admin-resume', 'data-shop-emergency-note',
  'data-shop-timer-editor', 'data-shop-timer-add',
  'data-shop-timer-indefinite', 'data-shop-preview-run',
  'data-shop-history-next', 'data-shop-history-prev']) {
  assert.ok(html.indexOf(marker) >= 0, 'в index.html нет ' + marker);
}
// Старые технические поля модерации запрещены контрактом §7/§25.
for (const forbidden of ['aria-label="Действие модерации"',
  'aria-label="ID пользователя для действия"',
  'aria-label="ID сообщения для действия"',
  'placeholder="Действие: mute / kick / delete_message"',
  // The Mini App has no user upload seam: a local file picker would fake a
  // payload the server cannot receive.
  'data-shop-avatar-input']) {
  assert.ok(html.indexOf(forbidden) < 0,
    'в пользовательском UI осталось техническое поле: ' + forbidden);
}
assert.ok(html.indexOf('Пришлите фотографию в чат') >= 0,
  'avatar checkout explains the real chat-image action');
assert.ok(html.indexOf('Аватар меняется во всех чатах') >= 0,
  'avatar checkout states the global scope');
assert.ok(/activeTab === 'shop'/.test(html), 'нет ветки activeTab=shop');
assert.ok(/navigateTo\('#\/shop'\)|navTo\('#\/shop'\)/.test(html),
  'нет двери в магазин');
assert.ok(html.indexOf('<script src="https://') < 0,
  'внешний CDN-скрипт запрещён');
assert.ok(/shopMode === 'store'/.test(html) && /data-shop-admin/.test(html),
  'витрина и управление должны быть раздельными поверхностями');
// One actual price in the checkout summary: no tariff price + cost + owner
// privilege duplicates.
assert.ok(html.indexOf('data-shop-summary-price') >= 0,
  'checkout summary has one actual price row');
assert.ok(html.indexOf('data-shop-summary-tier-price') < 0,
  'checkout summary does not duplicate the tariff price');
assert.ok(html.indexOf('data-shop-owner-privilege') < 0,
  'checkout summary does not use the old owner-privilege block');
assert.ok(html.indexOf('data-shop-summary-privilege') >= 0,
  'owner checkout shows the compact personal-free label');
assert.ok(html.indexOf('Бесплатно — привилегия владельца') < 0,
  'owner privilege wording is not user-facing');
assert.ok(html.indexOf('Для вас оплата Stars не требуется') < 0,
  'owner checkout does not promise Stars-free payment as a label');

// ── 4d. Mini App confirm: показанный material fingerprint и refresh ──────
const confirmBodyCtx = {
  shopIntake: { status: 'preview', session_id: 'sess-4',
                preview: { fingerprint: 'fp-4',
                           conditions: 'Условия карточки' } },
};
assert.deepStrictEqual(methods.shopIntakeConfirmBody.call(confirmBodyCtx),
  { session_id: 'sess-4', fingerprint: 'fp-4' },
  'confirm отправляет fingerprint показанной карточки');
confirmBodyCtx.shopIntake = { status: 'preview', session_id: 'sess-5',
                              preview: { conditions: 'legacy card' } };
assert.deepStrictEqual(methods.shopIntakeConfirmBody.call(confirmBodyCtx),
  { session_id: 'sess-5', fingerprint: '' },
  'legacy preview отправляет пустой fingerprint: сервер вернёт свежую карточку');

// ── 6g. Аварийная остановка: честное unknown и server generation ─────────
function emergencyCtx(chatState, chatId) {
  var id = chatId === undefined ? 111 : chatId;
  return {
    activeChatId: id,
    shopAdminOverview: { chat_id: id, emergency: {
      scope_label: 'Тестовая',
      global: { available: true, stopped: false, generation: 1 },
      chat: chatState,
    } },
    shopEmergencyState: methods.shopEmergencyState,
  };
}
let ev = methods.shopEmergencyView.call(emergencyCtx(
  { available: true, stopped: false, generation: 3 }));
assert.strictEqual(ev.label, 'работает', 'подтверждённый running остаётся running');
assert.strictEqual(ev.canStop, true, 'running: остановка доступна');
assert.strictEqual(ev.canResume, false, 'running: снятие остановки недоступно');
assert.strictEqual(ev.generation, 3, 'running: generation берётся с сервера');

ev = methods.shopEmergencyView.call(emergencyCtx(
  { available: true, stopped: true, generation: 4 }));
assert.strictEqual(ev.label, 'остановлено', 'подтверждённый stopped остаётся stopped');
assert.strictEqual(ev.canStop, false, 'stopped: повторная остановка недоступна');
assert.strictEqual(ev.canResume, true, 'stopped: снятие остановки доступно');

ev = methods.shopEmergencyView.call(emergencyCtx(
  { available: false, stopped: null, generation: null,
    note: 'Хранилище управления не подключено.' }));
assert.strictEqual(ev.label, 'состояние недоступно',
  'available=false не называется «работает»');
assert.strictEqual(ev.canStop, false, 'available=false: stop недоступен');
assert.strictEqual(ev.canResume, false, 'available=false: resume недоступен');
assert.strictEqual(ev.note, 'Хранилище управления не подключено.',
  'available=false показывает серверную причину');

ev = methods.shopEmergencyView.call(emergencyCtx(
  { available: true, stopped: null, generation: null }));
assert.strictEqual(ev.label, 'состояние неизвестно',
  'stopped=null не называется «работает»');
assert.strictEqual(ev.canStop, false, 'stopped=null: stop недоступен');
assert.strictEqual(ev.canResume, false, 'stopped=null: resume недоступен');
assert.ok(/не сообщил/.test(ev.note), 'stopped=null объясняет неизвестность');

ev = methods.shopEmergencyView.call(emergencyCtx(
  { available: true, stopped: false, generation: null }));
assert.strictEqual(ev.label, 'работает',
  'подтверждённый stopped=false остаётся running');
assert.strictEqual(ev.canStop, false, 'missing generation: stop недоступен');
assert.strictEqual(ev.canResume, false, 'missing generation: resume недоступен');
assert.ok(/не подтвердил/.test(ev.note),
  'missing generation объясняет отсутствие подтверждения');

// Chat scope без собственного состояния не наследует глобальный ответ.
ev = methods.shopEmergencyView.call({
  activeChatId: 111,
  shopAdminOverview: { chat_id: 111, emergency: {
    global: { available: true, stopped: false, generation: 8 },
    chat: null,
  } },
  shopEmergencyState: methods.shopEmergencyState,
});
assert.strictEqual(ev.label, 'состояние недоступно',
  'отсутствующее состояние чата не подменяется глобальным');
assert.strictEqual(ev.canStop, false, 'чат без состояния: stop недоступен');
assert.strictEqual(ev.canResume, false, 'чат без состояния: resume недоступен');

// Смена области: старая overview-область не выдаётся за новый чат.
const staleEmergencyCtx = {
  activeChatId: 222,
  shopAdminOverview: {
    chat_id: 111,
    emergency: {
      scope_label: 'Старый чат',
      global: { available: true, stopped: false, generation: 1 },
      chat: { available: true, stopped: false, generation: 9 },
    },
  },
  shopEmergencyState: methods.shopEmergencyState,
  shopEmergencyScopeLabel: methods.shopEmergencyScopeLabel,
  shopScopeLabel: function () { return 'Новый чат'; },
};
ev = methods.shopEmergencyView.call(staleEmergencyCtx);
assert.strictEqual(ev.label, 'состояние недоступно',
  'старая область не показывается как состояние нового чата');
assert.strictEqual(ev.canStop, false,
  'старая область: stop нового чата заблокирован');
assert.strictEqual(ev.canResume, false,
  'старая область: resume нового чата заблокирован');
assert.ok(/не загружено/.test(ev.note),
  'старая область объясняет, что состояние ещё не загружено');
assert.strictEqual(
  methods.shopEmergencyScopeLabel.call(staleEmergencyCtx), 'Новый чат',
  'подпись области не берётся из старой overview');

const refreshCtx = {
  shopIntake: { status: 'preview', session_id: 'sess-6',
                preview: { fingerprint: 'fp-old',
                           conditions: 'Старые условия' } },
  shopIntakeBusy: false,
  shopIntakeError: '',
  shopIntakeCanConfirm: methods.shopIntakeCanConfirm,
  shopIntakeConfirmBody: methods.shopIntakeConfirmBody,
  shopIsFree: methods.shopIsFree,
  shopIntakeIsFree: methods.shopIntakeIsFree,
  shopIntakeStatusMessage: methods.shopIntakeStatusMessage,
  shopSetNotice: function (message) { this.notice = message; },
  shopCloseCheckout: function () {},
  api: function (url, opts) {
    this.sentUrl = url;
    this.sentBody = JSON.parse(opts.body);
    return Promise.resolve({
      status: 'preview',
      session_id: 'sess-6',
      refreshed: true,
      message: 'Условия предложения изменились. Проверьте обновлённую карточку.',
      preview: { fingerprint: 'fp-new', conditions: 'Новые условия' },
    });
  },
};
(async function () {
  await methods.shopConfirmIntake.call(refreshCtx);
  assert.strictEqual(refreshCtx.sentUrl, '/api/shop/confirm');
  assert.deepStrictEqual(refreshCtx.sentBody,
    { session_id: 'sess-6', fingerprint: 'fp-old' });
  assert.strictEqual(refreshCtx.shopIntakeBusy, false,
    'busy снимается после stale refresh');
  assert.strictEqual(refreshCtx.shopIntake.preview.fingerprint, 'fp-new',
    'UI показывает новые условия и новый fingerprint');
  assert.ok(/изменились/.test(refreshCtx.notice || ''),
    'stale confirm объясняет причину и требует новое подтверждение');

  // unknown/unavailable не отправляет запрос и не изобретает успех.
  let emergencyCalls = 0;
  const blockedEmergencyCtx = {
    activeChatId: 111,
    shopAdminOverview: { chat_id: 111, emergency: {
      global: { available: true, stopped: false, generation: 1 },
      chat: { available: false, stopped: null, generation: null,
              note: 'Хранилище управления не подключено.' },
    } },
    shopAdminStopBusy: false,
    shopAdminNotice: '',
    shopEmergencyState: methods.shopEmergencyState,
    shopEmergencyView: methods.shopEmergencyView,
    api: function () { emergencyCalls += 1; return Promise.resolve({}); },
    loadShopAdminOverview: function () { emergencyCalls += 1; },
  };
  await methods.shopAdminEmergencyStop.call(blockedEmergencyCtx);
  assert.strictEqual(emergencyCalls, 0,
    'недоступное состояние: stop не уходит на сервер');
  assert.ok(/Хранилище управления/.test(blockedEmergencyCtx.shopAdminNotice),
    'недоступное состояние: показывается серверная причина');
  await methods.shopAdminClearStop.call(blockedEmergencyCtx);
  assert.strictEqual(emergencyCalls, 0,
    'недоступное состояние: clear не уходит на сервер');

  // Подтверждённый running отправляет ровно серверный generation.
  let sent = null;
  const runningEmergencyCtx = {
    activeChatId: 111,
    shopAdminOverview: { chat_id: 111, emergency: {
      chat: { available: true, stopped: false, generation: 3 },
    } },
    shopAdminStopBusy: false,
    shopAdminNotice: '',
    shopEmergencyState: methods.shopEmergencyState,
    shopEmergencyView: methods.shopEmergencyView,
    api: function (url, opts) {
      sent = { url: url, body: JSON.parse(opts.body) };
      return Promise.resolve({ ok: true });
    },
    loadShopAdminOverview: function () { this.reloaded = true; },
  };
  await methods.shopAdminEmergencyStop.call(runningEmergencyCtx);
  assert.strictEqual(sent.url, '/api/action-control/stop');
  assert.strictEqual(sent.body.scope, 111, 'running: stop уходит в область чата');
  assert.strictEqual(sent.body.expected_generation, 3,
    'running: stop отправляет подтверждённый generation');
  assert.strictEqual(runningEmergencyCtx.shopAdminStopBusy, false,
    'running: busy снимается после успеха');
  assert.strictEqual(runningEmergencyCtx.reloaded, true,
    'после успеха состояние перечитывается с сервера');

  // Server error: честная ошибка, без поддельного успеха и зависшего busy.
  const errorEmergencyCtx = {
    activeChatId: 111,
    shopAdminOverview: { chat_id: 111, emergency: {
      chat: { available: true, stopped: true, generation: 5 },
    } },
    shopAdminStopBusy: false,
    shopAdminNotice: '',
    shopEmergencyState: methods.shopEmergencyState,
    shopEmergencyView: methods.shopEmergencyView,
    api: function () { return Promise.reject(new Error('server down')); },
    loadShopAdminOverview: function () { this.reloaded = true; },
  };
  await methods.shopAdminClearStop.call(errorEmergencyCtx);
  assert.strictEqual(errorEmergencyCtx.shopAdminNotice,
    'Не удалось снять остановку.',
    'server error: clear показывает ошибку, а не успех');
  assert.strictEqual(errorEmergencyCtx.shopAdminStopBusy, false,
    'server error: busy снимается');
  assert.strictEqual(errorEmergencyCtx.reloaded, undefined,
    'server error: состояние не выдаётся за перечитанное');

  assert.ok(html.indexOf('data-shop-admin-free-note') < 0,
    'admin note is not duplicated below the checkout banner');
  assert.ok(html.indexOf('data-shop-admin-banner') >= 0,
    'the single admin-run note stays in the banner');
  assert.ok(html.indexOf('shopCheckoutSummaryLabel()') < 0,
    'checkout summary does not repeat the post-launch/post-payment status');

  // ── AV-02: a member/user scope must not request admin-only config ──────
  // The storefront is available to ordinary chat members. Entering such a
  // scope must not call /api/config or /api/config/keys/status: the server
  // would answer 403 and the UI would show a false access failure. A chat
  // admin still loads both, because it genuinely may edit them.
  function scopeSwitch(access, isGlobal) {
    const requested = [];
    const ctx = {
      activeChatId: null,
      activeTab: 'help',
      route: '',
      scopeOpen: true,
      scopeEpoch: 0,
      isGlobalAdmin: !!isGlobal,
      accessChats: [{ chat_id: -1005778012842, access: access }],
      configLoading: true,
      configGroups: [{ old: true }],
      configItems: [{ key: 'old.option' }],
      keyStatusOwn: { old: true },
      directDiagnostics: { old: true },
      syncActiveChatTitle: function () {},
      api: function (path) {
        requested.push(path);
        return Promise.resolve({});
      },
      loadConfig: function () { return this.api('/api/config'); },
      loadKeyStatus: function () {
        return this.api('/api/config/keys/status');
      },
    };
    methods.setActiveChat.call(ctx, -1005778012842);
    return { ctx: ctx, requested: requested };
  }

  const memberScope = scopeSwitch('member', false);
  assert.deepStrictEqual(memberScope.requested, [],
    'AV-02: member scope must not request /api/config or keys/status');
  assert.deepStrictEqual(memberScope.ctx.configItems, [],
    'AV-02: member scope keeps no admin config data');
  assert.strictEqual(memberScope.ctx.configLoading, false,
    'AV-02: member scope is not left in a loading state');
  assert.strictEqual(memberScope.ctx.keyStatusOwn, null,
    'AV-02: member scope keeps no admin key status');
  assert.strictEqual(memberScope.ctx.directDiagnostics, null,
    'AV-02: member scope keeps no admin diagnostics');

  const userScope = scopeSwitch('user', false);
  assert.deepStrictEqual(userScope.requested, [],
    'AV-02: user scope must not request admin config endpoints');

  const chatAdminScope = scopeSwitch('admin', false);
  assert.deepStrictEqual(chatAdminScope.requested,
    ['/api/config', '/api/config/keys/status'],
    'AV-02: a chat admin still loads config and key status');

  // ── SHOP-AUCTION-01: conflict card + checkout revision ────────────────
  const auctionProduct = {
    key: 'personality',
    title: 'Личность',
    pricing_mode: 'tiers',
    availability: { state: 'available' },
    executor_available: true,
    tiers: [{
      id: 'tier-1h', duration_seconds: 3600, price_xtr: 50,
      effective_price_xtr: 50, enabled: true, available: true,
    }],
    conflict: {
      state: 'exclusive', biddable: true,
      holder_label: 'Лена', holder_user_id: 777,
      active_until: new Date(Date.now() + 3600 * 1000).toISOString(),
      current_bid_xtr: 50, required_xtr: 100, bid_revision: 'rev-total',
    },
  };
  const tierView = {
    id: 'tier-1h', serverId: 'tier-1h', duration_seconds: 3600,
    price_xtr: 50, effective_price_xtr: 50, selectable: true,
    required_xtr: 100, bid_revision: 'rev-tier',
  };
  const auctionUi = Object.assign({}, methods, {
    shopCatalog: { owner_privilege: false },
    shopCheckoutProduct: auctionProduct,
    shopCheckoutTier: tierView,
    shopCheckoutKind: 'user',
    shopIntakeBusy: false,
    shopCheckoutBusy: '',
  });
  assert.ok(/Занято: Лена/.test(
    auctionUi.shopStorefrontConflictLine(auctionProduct)),
    'storefront card names the current holder');
  assert.strictEqual(auctionUi.shopCheckoutPriceLabel(), '100 ★',
    'checkout summary shows the server replacement price');
  assert.strictEqual(auctionUi.shopCheckoutCtaLabel(), 'Перебить за 100 ★',
    'checkout CTA names the exact replacement price');
  assert.strictEqual(auctionUi.shopCheckoutConflictRequiredLabel(), '100 ★',
    'conflict card shows the replacement amount');
  assert.ok(/Если она была оплачена Stars/.test(
    auctionUi.shopCheckoutConflictNote()),
    'refund wording is conditional, not a confirmed return');

  let checkoutBody = null;
  const checkoutCtx = Object.assign({}, methods, {
    shopCheckoutBusy: '',
    shopOfferEpoch: 0,
    shopCheckoutProduct: auctionProduct,
    shopCheckoutTier: tierView,
    shopCatalog: {},
    shopCheckoutBlocked: function () { return ''; },
    shopNeedsUserInput: function () { return false; },
    shopSetNotice: function () {},
    loadShopOrders: async function () {},
    shopIsFree: function () { return false; },
    api: async function (url, opts) {
      checkoutBody = JSON.parse(opts.body);
      return { status: 'closed' };
    },
  });
  await methods.shopStartCheckout.call(
    checkoutCtx, auctionProduct, 'user');
  assert.strictEqual(checkoutBody.tier_id, 'tier-1h',
    'checkout sends the selected server tariff');
  assert.strictEqual(checkoutBody.expected_bid, 'rev-tier',
    'checkout confirms the displayed bid revision');

  const blockedProduct = Object.assign({}, auctionProduct, {
    conflict: { state: 'blocked', biddable: false,
                protected_reason: 'vote_in_progress' },
  });
  checkoutBody = null;
  const blockedCtx = Object.assign({}, checkoutCtx, {
    shopCheckoutProduct: blockedProduct,
    shopCheckoutTier: null,
  });
  await methods.shopStartCheckout.call(
    blockedCtx, blockedProduct, 'user');
  assert.strictEqual(checkoutBody.expected_bid, undefined,
    'a blocked holder never sends a bid revision');
  assert.ok(/Замена недоступна/.test(
    methods.shopStorefrontConflictLine.call({}, blockedProduct)),
    'blocked storefront state refuses replacement honestly');

  console.log('SHOP-UI-OK');
})().catch(function (err) {
  console.error(err);
  process.exit(1);
});
