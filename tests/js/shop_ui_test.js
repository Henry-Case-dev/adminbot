'use strict';
/* v0.6 §3 — поведенческий JS-гейт витрины/checkout магазина.
 *
 * Проверяет на РЕАЛЬНОМ web/app.js:
 *   * отсутствие цены НЕ печатается как 0 ★;
 *   * явная цена 0 — «Бесплатно», положительная — «N ★»;
 *   * выбор/дефолт тарифа и цена выбранного тарифа;
 *   * честные состояния available / unavailable / not_configured;
 *   * статусы заказа paid / authorized_unpaid / refund_pending /
 *     refund_confirmed / attention;
 *   * сумма скрывается для не-покупателя;
 *   * target-товары требуют цель;
 *   * закрытый платный путь показывает причину, а не успех;
 *   * в разметке есть витрина/покупки/админский срез.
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
global.window = { location: { hash: '' }, addEventListener() {}, Telegram: null };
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
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(__dirname, '..', '..', 'web', 'app.js'));
assert(captured, 'Vue.createApp не был вызван');
const methods = captured.methods;

// ── 1. Форматирование цены: missing ≠ 0 ──────────────────────────────────
assert.strictEqual(
  methods.shopPriceLabel.call({}, { price_state: 'missing', price_xtr: null }),
  'Цена не задана', 'missing price не должен выглядеть как 0 ★');
assert.ok(!/0/.test(methods.shopPriceLabel.call(
  {}, { price_state: 'missing', price_xtr: null })),
  'missing price не содержит 0');
assert.strictEqual(
  methods.shopPriceLabel.call({}, { price_state: 'invalid', price_xtr: null }),
  'Цена настроена некорректно');
assert.strictEqual(
  methods.shopPriceLabel.call({}, { price_state: 'configured', price_xtr: 0 }),
  'Бесплатно');
assert.strictEqual(
  methods.shopPriceLabel.call({}, { price_state: 'configured', price_xtr: 25 }),
  '25 ★');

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
const noTier = {
  key: 'task', has_tiers: false, price_state: 'missing', price_xtr: null,
};
assert.strictEqual(methods.shopProductPriceLabel.call(tierCtx, noTier),
  'Цена не задана', 'отсутствующая цена не превращается в 0');
const freeCtx = {
  shopSelected: {},
  shopTierOptions: methods.shopTierOptions,
  shopSelectedTier: methods.shopSelectedTier,
  shopTierPrice: methods.shopTierPrice,
};
assert.strictEqual(methods.shopIsFree.call(freeCtx,
  { key: 'zero', has_tiers: false, price_state: 'configured', price_xtr: 0 }),
  true, 'явная цена 0 — бесплатно');
assert.strictEqual(methods.shopIsFree.call(freeCtx,
  { key: 'missing', has_tiers: false, price_state: 'missing', price_xtr: null }),
  false, 'missing price не считается бесплатным');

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
assert.ok(/Цена не задана/.test(methods.shopAvailabilityLabel.call({}, {
  price_state: 'missing',
  availability: { state: 'not_configured', reason_labels: ['цена не задана'] },
})));

// ── 4. Target-товары ─────────────────────────────────────────────────────
assert.strictEqual(methods.shopTargetRequired.call({}, { requires_target: true }),
  true);
assert.strictEqual(methods.shopTargetRequired.call({}, { requires_target: false }),
  false);
const targetCtx = {
  shopTargets: {
    moderation: { action: 'mute', target_user_id: '42', message_id: '' },
  },
  shopTargetDraft: methods.shopTargetDraft,
  shopTargetRequired: methods.shopTargetRequired,
};
assert.deepStrictEqual(
  methods.shopTargetPayload.call(targetCtx, { key: 'moderation', requires_target: true }),
  { action: 'mute', target_user_id: 42 },
  'target собирается только из явных полей');
const badTargetCtx = {
  shopTargets: { moderation: { action: 'mute', target_user_id: 'abc' } },
  shopTargetDraft: methods.shopTargetDraft,
  shopTargetRequired: methods.shopTargetRequired,
};
assert.deepStrictEqual(
  methods.shopTargetPayload.call(badTargetCtx,
    { key: 'moderation', requires_target: true }),
  { invalid: true, field: 'target_user_id' },
  'некорректный target отклоняется');
assert.strictEqual(
  methods.shopTargetPayload.call(targetCtx, { key: 'personality',
    requires_target: false }), null,
  'обычному товару target не нужен');

// ── 4b. image_generation: prompt обязателен, пустой/короткий — честный отказ ─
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

// ── 5. Закрытый платный путь — честная причина ───────────────────────────
const closedCtx = {
  shopCatalog: {
    checkout: {
      state: 'closed', paid: false, free: false,
      message: 'Платная покупка пока недоступна: нет контекста. Stars не списывались.',
    },
  },
  shopTierPrice: methods.shopTierPrice,
};
const blocked = methods.shopCheckoutBlocked.call(closedCtx,
  { key: 'personality', price_state: 'configured', price_xtr: 25 });
assert.ok(/недоступна/.test(blocked), 'закрытый checkout объясняет причину');
const openCtx = {
  shopCatalog: { checkout: { state: 'open', paid: true, free: true } },
  shopTierPrice: function () { return 25; },
};
assert.strictEqual(methods.shopCheckoutBlocked.call(openCtx,
  { key: 'personality' }), '', 'открытый checkout не блокирует');
assert.ok(/Цена не задана/.test(methods.shopCheckoutBlocked.call(openCtx,
  { key: 'task', price_state: 'missing', price_xtr: null })));

// ── 6. Статусы заказа и приватность суммы ────────────────────────────────
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Оплачено' }), 'Оплачено');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Запуск подтверждён без оплаты' }),
  'Запуск подтверждён без оплаты');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Возврат Stars ожидает выполнения' }),
  'Возврат Stars ожидает выполнения');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Возврат Stars подтверждён' }),
  'Возврат Stars подтверждён');
assert.strictEqual(methods.shopOrderStatusLabel.call({},
  { status_label: 'Требует внимания поддержки' }),
  'Требует внимания поддержки');

// Серверный payload теперь содержит выведенные из связи флаги; проверяем
// ровно его форму, а не объект без can_view_amount.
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
  { amount_xtr: null, is_free_authorization: true }), 'Без оплаты Stars');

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
const noServiceOrders = methods.shopOrdersState.call({},
  { ok: true, shop_available: false, orders: [] });
assert.ok(!!noServiceOrders.error,
  'shop_available=false не превращается в «покупок нет»');

// ── 6c. Admin-кнопки: missing/invalid price выглядят disabled ────────────
assert.ok(/Цена не задана/.test(methods.shopAdminCheckoutBlocked.call({},
  { price_state: 'missing' })), 'admin: missing price блокирует кнопки');
assert.ok(/некорректно/.test(methods.shopAdminCheckoutBlocked.call({},
  { price_state: 'invalid' })), 'admin: invalid price блокирует кнопки');
assert.strictEqual(methods.shopAdminCheckoutBlocked.call({},
  { price_state: 'configured' }), '', 'настроенная цена не блокирует');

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
global.window.Telegram = { WebApp: {
  isVersionAtLeast: function (v) { return v === '6.1'; },
  openInvoice: function () { invoiceCalls += 1; },
} };
methods.shopOpenInvoice.call(invoiceCtx, 'https://t.me/$new', 'o-new');
assert.strictEqual(invoiceCalls, 1, 'SDK >= 6.1: openInvoice вызывается');
assert.strictEqual(invoiceNotices.length, 0, 'успешный вызов без лишних notices');
global.window.Telegram = null;

// ── 7. Разметка/маршрут ──────────────────────────────────────────────────
const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
  'index.html'), 'utf8');
for (const marker of ['data-shop-page', 'data-shop-products',
  'data-shop-orders', 'data-shop-admin', 'data-shop-entry',
  'data-shop-admin-blocked']) {
  assert.ok(html.indexOf(marker) >= 0, 'в index.html нет ' + marker);
}
for (const label of ['aria-label="Действие модерации"',
  'aria-label="ID пользователя для действия"',
  'aria-label="ID сообщения для действия"',
  'aria-label="Предложение новой личности"',
  'aria-label="Запрос для генерации изображения"',
  'data-shop-target-prompt']) {
  assert.ok(html.indexOf(label) >= 0, 'target-поле без ' + label);
}
assert.ok(/activeTab === 'shop'/.test(html), 'нет ветки activeTab=shop');
assert.ok(/navigateTo\('#\/shop'\)|navTo\('#\/shop'\)/.test(html),
  'нет двери в магазин');
assert.ok(html.indexOf('<script src="https://') < 0,
  'внешний CDN-скрипт запрещён');

console.log('SHOP-UI-OK');
