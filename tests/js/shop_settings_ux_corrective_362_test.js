'use strict';
/* SHOP-SETTINGS-UX-CORRECTIVE-01 (2.58.362) JS contract. */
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
    accessChats: [{ chat_id: -100, title: 'Тестовая' }],
    activeChatTitleLabel: 'Тестовая',
    chatTitleFor: function (id) { return id === -100 ? 'Тестовая' : ''; },
    scopeEpoch: 4,
    shopAdminEpoch: 1,
    shopAdminDraft: null,
    shopAdminDraftOriginal: '',
    shopAdminNotice: '',
    shopAdminError: '',
    shopAdminLeavePrompt: null,
    shopAdminSaveAbort: null,
    shopAdminEditorAbort: null,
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

function fixedProduct(extra) {
  return Object.assign({
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services', price_xtr: 10,
    price_state: 'configured', price_state_raw: 'paid',
    tiers_supported: false, local_pricing_override: false,
  }, extra || {});
}

// ── Canonical price contract (same table across fields) ─────────────────
{
  const cases = [
    ['', true, 0], ['   ', true, 0], ['0', true, 0], ['00', true, 0],
    ['000', true, 0], ['1', true, 1], ['500', true, 500],
    [' 500 ', true, 500],
    ['-1', false, 'Цена не может быть отрицательной.'],
    ['1.5', false, 'Укажите целое число Stars.'],
    ['1,5', false, 'Укажите целое число Stars.'],
    ['abc', false, 'Укажите целое число Stars.'],
    ['NaN', false, 'Укажите целое число Stars.'],
    ['Infinity', false, 'Укажите целое число Stars.'],
    ['1e3', false, 'Укажите целое число Stars.'],
  ];
  for (const [input, ok, expected] of cases) {
    const c = ctx();
    methods.shopAdminOpenEditor.call(c, fixedProduct());
    c.shopAdminDraft.priceXtr = input;
    methods.shopAdminMarkPriceTouched.call(c);
    const issue = methods.shopAdminValidateDraft.call(c, c.shopAdminDraft);
    if (ok) {
      assert.strictEqual(issue, '', 'valid price ' + JSON.stringify(input));
      const body = methods.shopAdminBuildSaveBody.call(c, c.shopAdminDraft);
      assert.strictEqual(body.pricing.price_xtr, expected,
        'normalized price ' + JSON.stringify(input));
      assert.ok(/^[0-9]+$/.test(String(body.pricing.price_xtr)),
        'no truthiness loss for ' + JSON.stringify(input));
    } else {
      assert.strictEqual(issue, expected, 'invalid price ' + JSON.stringify(input));
    }
  }
  const c = ctx();
  methods.shopAdminOpenEditor.call(c, fixedProduct());
  c.shopAdminDraft.priceXtr = 10000001;
  methods.shopAdminMarkPriceTouched.call(c);
  assert.ok(/10 000 000/.test(
    methods.shopAdminValidateDraft.call(c, c.shopAdminDraft)));
}

// ── Scenario A draft: free long actions + empty/zero one-shot + no grid ──
{
  const c = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'tiers', payment_mode: 'paid', payment_override: 'paid',
    global_payment_mode: 'services', tiers_supported: true,
    supports_indefinite: true, has_tiers: false, tiers_raw_present: false,
    tiers: [], tier_count: 0,
    actions: [
      { key: 'mute', title: 'Мут', kind: 'duration',
        duration_policy: 'tiers', pricing_source: 'global_action',
        pricing_mode: 'tiers', price_state: 'configured', price_xtr: null },
      { key: 'kick', title: 'Кик', kind: 'one_shot',
        duration_policy: 'fixed_only', pricing_source: 'global_action',
        pricing_mode: 'fixed', price_state: 'invalid', price_xtr: null,
        enabled: true, needs_action_price: true },
    ],
  });
  const d = c.shopAdminDraft;
  methods.shopAdminSetLongActionMode.call(c, 'mute', 'free');
  const kick = methods.shopAdminOneShot.call(c, 'kick');
  for (const value of ['', '0', '']) {
    kick.price_xtr = value;
    methods.shopAdminTouchOneShot.call(c, 'kick');
    assert.strictEqual(methods.shopAdminValidateDraft.call(c, d), '',
      'empty/0 one-shot valid: ' + JSON.stringify(value));
  }
  assert.strictEqual(methods.shopAdminSaveReady.call(c), true);
  const body = methods.shopAdminBuildSaveBody.call(c, d);
  assert.strictEqual(body.action_pricing.kick.price_xtr, 0);
  assert.strictEqual(body.action_pricing.mute.mode, 'free');
  assert.strictEqual(body.payment_mode, undefined,
    'paid mode is not rewritten when only actions changed');
  assert.strictEqual(methods.shopAdminLongNeedsTariff.call(
    c, d.longActions[0]), false, 'free action does not require a tariff');
}

// ── Scenario B: payment mode switch changes only mode in payload ────────
{
  const c = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'tiers', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'paid',
    global_payment_mode: 'services', tiers_supported: true,
    supports_indefinite: true, has_tiers: true, tiers_raw_present: true,
    tiers: [
      { id: 't1', name: 'Час', duration_seconds: 3600, price_xtr: 11,
        order: 0, enabled: true },
      { id: 't2', name: 'День', duration_seconds: 86400, price_xtr: 22,
        order: 1, enabled: false },
    ],
    actions: [
      { key: 'mute', title: 'Мут', kind: 'duration',
        duration_policy: 'tiers', pricing_source: 'global_action',
        pricing_mode: 'free_upto', free_upto_seconds: 7200,
        price_state: 'configured' },
      { key: 'kick', title: 'Кик', kind: 'one_shot',
        duration_policy: 'fixed_only', pricing_source: 'global_action',
        pricing_mode: 'fixed', price_state: 'configured', price_xtr: 7,
        enabled: true },
    ],
  });
  const d = c.shopAdminDraft;
  methods.shopAdminSetPaymentMode.call(c, 'free');
  assert.strictEqual(methods.shopAdminIsFreeDraft.call(c, d), true);
  const body = methods.shopAdminBuildSaveBody.call(c, d);
  assert.deepStrictEqual(Object.keys(body).sort(),
    ['mode', 'payment_mode'], 'mode-only save does not rewrite tariffs/actions');
  assert.strictEqual(body.payment_mode, 'free');
  assert.strictEqual(d.tiers[0].price_xtr, 11);
  assert.strictEqual(d.tiers[1].enabled, false);
  assert.strictEqual(d.longActions[0].mode, 'free_upto');
  assert.strictEqual(d.oneShotActions[0].price_xtr, 7);
  methods.shopAdminSetPaymentMode.call(c, 'paid');
  const noop = methods.shopAdminBuildSaveBody.call(c, d);
  assert.strictEqual(noop.payment_mode, undefined,
    'returning to the original saved mode is not a server write');

  // After saving free and reopening, returning to paid writes only the mode.
  const c2 = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c2, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'tiers', pricing_source: 'global_product',
    payment_mode: 'free', payment_override: 'free',
    global_payment_mode: 'services', tiers_supported: true,
    supports_indefinite: true, has_tiers: true, tiers_raw_present: true,
    tiers: [{ id: 't1', name: 'Час', duration_seconds: 3600,
              price_xtr: 11, order: 0, enabled: true }],
    actions: [
      { key: 'mute', title: 'Мут', kind: 'duration',
        duration_policy: 'tiers', pricing_source: 'global_action',
        pricing_mode: 'tiers', price_state: 'configured' },
    ],
  });
  methods.shopAdminSetPaymentMode.call(c2, 'paid');
  const back = methods.shopAdminBuildSaveBody.call(c2, c2.shopAdminDraft);
  assert.deepStrictEqual(Object.keys(back).sort(), ['mode', 'payment_mode']);
  assert.strictEqual(back.payment_mode, 'paid');
  assert.strictEqual(c2.shopAdminDraft.tiers[0].price_xtr, 11);
}

// ── Scenario C: independent permissions, exact copy, minimal save ────────
{
  const html = fs.readFileSync(
    path.join(__dirname, '..', '..', 'web', 'index.html'), 'utf8');
  assert.ok(html.includes('Разрешить модерацию администраторов'));
  assert.ok(html.includes(
    'Если выключено, администраторов нельзя модерировать через бота.'));
  assert.ok(html.includes('Приоритет решений бота над ручной модерацией'));
  assert.ok(html.includes(
    'Восстанавливать действующие ограничения после ручного'));
  assert.ok(html.includes('data-shop-admin-allow-admin-moderation'));
  assert.ok(html.includes('data-shop-admin-authority-priority'));
  assert.ok(html.includes('Настраивается отдельно для каждого чата.'));

  const c = ctx();
  methods.shopAdminOpenEditor.call(c, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'tiers', payment_mode: 'paid', payment_override: 'paid',
    global_payment_mode: 'services', tiers_supported: true,
    has_tiers: true, tiers_raw_present: true,
    tiers: [{ id: 'h', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, order: 0 }],
    actions: [],
    moderation: {
      allow_admin_moderation: false, can_edit_admin_moderation: true,
      admin_moderation_scope_supported: true,
      authority_priority: true, authority_priority_inherited: true,
      can_edit_authority_priority: true,
    },
  });
  const d = c.shopAdminDraft;
  d.allowAdminModeration = true;
  let body = methods.shopAdminBuildSaveBody.call(c, d);
  assert.deepStrictEqual(body, { allow_admin_moderation: true },
    'only changed first permission is written');
  d.allowAdminModeration = false;
  d.authorityPriority = false;
  body = methods.shopAdminBuildSaveBody.call(c, d);
  assert.deepStrictEqual(body, { authority_priority: false },
    'second permission is independent');
}

// ── Scenario D: duplicate submit guard and draft on network error ───────
const pSave = (async function saveBehaviour() {
  let resolveApi;
  let calls = 0;
  const c = ctx();
  c.api = function () {
    calls += 1;
    return new Promise(function (resolve) { resolveApi = resolve; });
  };
  methods.shopAdminOpenEditor.call(c, fixedProduct());
  c.shopAdminDraft.priceXtr = '30';
  methods.shopAdminMarkPriceTouched.call(c);
  const draft = c.shopAdminDraft;
  const p1 = methods.shopAdminSaveProduct.call(c);
  const p2 = methods.shopAdminSaveProduct.call(c);
  await new Promise(function (r) { setTimeout(r, 20); });
  assert.strictEqual(calls, 1, 'two rapid clicks send one save');
  assert.strictEqual(draft.saving, true);
  resolveApi({ ok: true });
  assert.strictEqual(await p1, true);
  assert.strictEqual(await p2, false);

  const net = ctx();
  net.api = async function () {
    const e = new Error('network');
    e.status = 503;
    throw e;
  };
  methods.shopAdminOpenEditor.call(net, fixedProduct());
  net.shopAdminDraft.priceXtr = '42';
  net.shopAdminMarkPriceTouched.call(net);
  const netDraft = net.shopAdminDraft;
  const ok = await methods.shopAdminSaveProduct.call(net);
  assert.strictEqual(ok, false);
  assert.strictEqual(net.shopAdminDraft, netDraft, 'draft preserved on error');
  assert.strictEqual(netDraft.priceXtr, '42');
  assert.strictEqual(netDraft.saving, false);
  assert.ok(netDraft.error, 'server/network error is shown');
  assert.ok(!netDraft.loading && !netDraft.loadError);
})();

// ── Opening: skeleton/error/retry and stale response fencing ────────────
const pOpen = (async function openBehaviour() {
  let fail = true;
  const c = ctx({
    api: async function () {
      if (fail) {
        const e = new Error('down');
        e.status = 503;
        throw e;
      }
      return {
        products: [fixedProduct({ key: 'moderation', title: 'Модерация' })],
      };
    },
  });
  await methods.shopAdminOpenPendingEditor.call(
    c, 'moderation', 'Модерация', -100);
  assert.strictEqual(c.shopAdminDraft.loading, false);
  assert.strictEqual(c.shopAdminDraft.loadError,
    'Не удалось загрузить настройки.');
  assert.strictEqual(methods.shopAdminSaveReady.call(c), false,
    'unloaded editor cannot save an empty config');
  assert.strictEqual(methods.shopAdminDraftDirty.call(c), false);
  fail = false;
  await methods.shopAdminRetryEditor.call(c);
  assert.strictEqual(c.shopAdminDraft.loadError, '');
  assert.strictEqual(c.shopAdminDraft.key, 'moderation');
  assert.strictEqual(c.shopAdminDraft.loading, false);
  assert.strictEqual(methods.shopAdminSaveReady.call(c), true);

  // Stale pending response cannot overwrite a newer opened service.
  let resolveSlow;
  const slow = ctx({
    api: function () {
      return new Promise(function (resolve) { resolveSlow = resolve; });
    },
  });
  const pending = methods.shopAdminOpenPendingEditor.call(
    slow, 'moderation', 'Модерация', -100);
  methods.shopAdminOpenEditor.call(slow, fixedProduct({
    key: 'personality', title: 'Личность' }));
  const newer = slow.shopAdminDraft;
  resolveSlow({ products: [
    fixedProduct({ key: 'moderation', title: 'Модерация' }),
  ] });
  await pending;
  assert.strictEqual(slow.shopAdminDraft, newer,
    'stale load does not replace the newly opened editor');
  assert.strictEqual(slow.shopAdminDraft.key, 'personality');
})();

// ── Explicit finite/indefinite duration choice ──────────────────────────
{
  const c = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'tiers', payment_mode: 'paid', payment_override: 'paid',
    global_payment_mode: 'services', tiers_supported: true,
    supports_indefinite: true, has_tiers: true, tiers_raw_present: true,
    tiers: [{ id: 'h', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, order: 0 }],
    actions: [],
  });
  const t = c.shopAdminDraft.tiers[0];
  assert.strictEqual(methods.shopAdminTierDurationMode.call(c, t), 'finite');
  methods.shopAdminSetTierDurationMode.call(c, t, 'indefinite');
  assert.strictEqual(t.duration_value, '');
  assert.strictEqual(methods.shopAdminValidateDraft.call(
    c, c.shopAdminDraft), '');
  let canon = methods.shopAdminCanonicalTiers.call(c, c.shopAdminDraft);
  assert.strictEqual(canon[0].indefinite, true);
  assert.strictEqual(canon[0].duration_seconds, null);
  methods.shopAdminSetTierDurationMode.call(c, t, 'finite');
  t.duration_value = '';
  assert.ok(/срок/i.test(
    methods.shopAdminValidateDraft.call(c, c.shopAdminDraft)),
    'explicit finite mode requires a finite duration');
  t.duration_value = 2;
  t.duration_unit = 'hours';
  canon = methods.shopAdminCanonicalTiers.call(c, c.shopAdminDraft);
  assert.strictEqual(canon[0].indefinite, false);
  assert.strictEqual(canon[0].duration_seconds, 7200);
}


// ── Reviewer corrective findings 1-7 ────────────────────────────────────
{
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(html.includes('0 — безлимит.'),
    'Generations free daily hint matches 0 = unlimited contract');
  assert.ok(!html.includes('0 — отключить бесплатные генерации.'),
    'old contradictory quota hint removed');
}

// Saved fixed price stays visible/editable in free layers (global/inherit),
// for all canonical fixed-price products, not replaced by effective 0.
{
  const freeGlobal = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(freeGlobal, {
    key: 'task', title: 'Поручения', enabled: true, scope: 'chat',
    pricing_mode: 'free', pricing_source: 'global_shop_free',
    payment_mode: 'free', payment_source: 'global_shop_free',
    payment_override: 'paid', global_payment_mode: 'free',
    saved_pricing_mode: 'fixed', saved_price_xtr: 75,
    price_xtr: 0, price_state: 'configured', price_state_raw: 'unset',
    tiers_supported: false,
  });
  assert.strictEqual(freeGlobal.shopAdminDraft.priceXtr, 75,
    'global shop free keeps saved fixed price in editor');
  assert.strictEqual(freeGlobal.shopAdminDraft.pricingMode, 'fixed');
  assert.strictEqual(methods.shopAdminValidateDraft.call(
    freeGlobal, freeGlobal.shopAdminDraft), '');
  const inherit = ctx({ activeChatId: -100 });
  methods.shopAdminOpenEditor.call(inherit, {
    key: 'avatar', title: 'Аватар', enabled: true, scope: 'chat',
    pricing_mode: 'free', pricing_source: 'global_payment_mode',
    payment_mode: 'free', payment_source: 'global_payment_mode',
    payment_override: 'inherit', global_payment_mode: 'services',
    saved_pricing_mode: 'fixed', saved_price_xtr: 120,
    price_xtr: 0, price_state: 'configured', price_state_raw: 'unset',
    tiers_supported: false, local_pricing_override: false,
  });
  assert.strictEqual(inherit.shopAdminDraft.priceXtr, 120,
    'chat inherit free keeps saved fixed price from effective-free layer');
  // Companion vote method has the same saved-price rule.
  const personality = ctx({ activeChatId: -100 });
  personality.shopAdminOverview = { products: [
    { key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
      pricing_mode: 'tiers', pricing_source: 'global_product',
      payment_mode: 'paid', payment_override: 'inherit',
      global_payment_mode: 'services', tiers_supported: true,
      has_tiers: true, tiers_raw_present: true,
      tiers: [{ id: 'p1', name: 'Час', duration_seconds: 3600,
                price_xtr: 100, order: 0 }],
      saved_pricing_mode: 'tiers', price_state: 'configured',
      price_xtr: null },
    { key: 'personality_vote', title: 'Личность', enabled: true,
      pricing_mode: 'free', pricing_source: 'global_payment_mode',
      payment_mode: 'free', payment_source: 'global_payment_mode',
      payment_override: 'free', global_payment_mode: 'services',
      tiers_supported: false, saved_pricing_mode: 'fixed',
      saved_price_xtr: 25, price_xtr: 0, price_state: 'configured' },
  ] };
  methods.shopAdminOpenEditor.call(personality,
    personality.shopAdminOverview.products[0]);
  assert.strictEqual(personality.shopAdminDraft.voteMethod.priceXtr, 25,
    'companion vote keeps saved fixed price while free');
  // Generations package fixed price too.
  const image = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(image, {
    key: 'image_generation', title: 'Генерации', enabled: true,
    scope: 'chat', pricing_mode: 'free', pricing_source: 'global_shop_free',
    payment_mode: 'free', payment_override: 'paid',
    global_payment_mode: 'free', saved_pricing_mode: 'fixed',
    saved_price_xtr: 40, price_xtr: 0, price_state: 'configured',
    tiers_supported: false,
    image_billing: { pack_size: 5, free_daily: 2, stars_enabled: true,
                     resume_pending: true },
  });
  assert.strictEqual(image.shopAdminDraft.priceXtr, 40,
    'Generations keeps saved package price while free');
}

// Personality category state: explicit 0 vs null and invalid configuration.
{
  const c = ctx();
  const paidTiers = methods.shopAdminListStateLabel.call(c, {
    key: 'personality', methods: {
      immediate: { enabled: true, pricing_mode: 'tiers', price_xtr: null,
                   price_state: 'configured' },
      vote: { enabled: true, pricing_mode: 'tiers', price_xtr: null,
              price_state: 'configured' },
    },
  });
  assert.strictEqual(paidTiers, 'По тарифам',
    'null price/tier product is not shown as free');
  const invalid = methods.shopAdminListStateLabel.call(c, {
    key: 'personality', methods: {
      immediate: { enabled: true, pricing_mode: 'fixed', price_xtr: 0,
                   pricing_issue: 'invalid_price', price_state: 'invalid' },
      vote: { enabled: true, pricing_mode: 'fixed', price_xtr: 25,
              price_state: 'configured' },
    },
  });
  assert.strictEqual(invalid, 'Ошибка конфигурации',
    'invalid config is not hidden by a zero price');
  const free = methods.shopAdminListStateLabel.call(c, {
    key: 'personality', methods: {
      immediate: { enabled: true, pricing_mode: 'fixed', price_xtr: 0,
                   price_state: 'configured' },
      vote: { enabled: true, pricing_mode: 'free', price_xtr: 0,
              price_state: 'configured' },
    },
  });
  assert.strictEqual(free, 'Бесплатно');
}

// Independent per-method payment modes, mixed state caption/tariffs,
// and non-destructive aggregate switch.
{
  const c = ctx({ activeChatId: null });
  const immediate = {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'tiers', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'paid',
    global_payment_mode: 'services', tiers_supported: true,
    has_tiers: true, tiers_raw_present: true, saved_pricing_mode: 'tiers',
    tiers: [{ id: 'p1', name: 'Час', duration_seconds: 3600,
              price_xtr: 100, order: 0 }],
    price_state: 'configured', price_xtr: null,
  };
  const vote = {
    key: 'personality_vote', title: 'Личность', enabled: true,
    pricing_mode: 'fixed', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'paid',
    global_payment_mode: 'services', tiers_supported: false,
    saved_pricing_mode: 'fixed', price_xtr: 25,
    price_state: 'configured', price_state_raw: 'paid',
  };
  c.shopAdminOverview = { products: [immediate, vote] };
  methods.shopAdminOpenEditor.call(c, immediate);
  const d = c.shopAdminDraft;
  methods.shopAdminSetMethodPaymentMode.call(c, 'immediate', 'free');
  assert.strictEqual(d.paymentMode, 'free');
  assert.strictEqual(d.voteMethod.paymentMode, 'paid',
    'changing immediate payment mode does not touch vote');
  assert.strictEqual(methods.shopAdminPersonalityPaymentMode.call(c, d),
    'mixed');
  assert.strictEqual(methods.shopAdminIsFreeDraft.call(c, d), false,
    'mixed state is not a fully free service caption');
  assert.strictEqual(methods.shopAdminTariffsOpen.call(c, d), true,
    'mixed state keeps tariffs visible for the paid method');
  assert.strictEqual(methods.shopAdminSetPersonalityPaymentMode.call(c, 'paid'),
    false, 'aggregate switch does not clobber independent modes');
  assert.strictEqual(d.paymentMode, 'free');
  assert.strictEqual(d.voteMethod.paymentMode, 'paid');
  const mixedBody = methods.shopAdminBuildSaveBody.call(c, d);
  assert.strictEqual(mixedBody.payment_mode, 'free');
  assert.strictEqual(mixedBody.personality_vote, undefined);

  // Both same paid -> free -> paid applies to both while preserving prices.
  methods.shopAdminSetMethodPaymentMode.call(c, 'immediate', 'paid');
  assert.strictEqual(methods.shopAdminPersonalityPaymentMode.call(c, d),
    'paid');
  assert.strictEqual(methods.shopAdminSetPersonalityPaymentMode.call(c, 'free'),
    true);
  assert.strictEqual(d.paymentMode, 'free');
  assert.strictEqual(d.voteMethod.paymentMode, 'free');
  assert.strictEqual(methods.shopAdminIsFreeDraft.call(c, d), true);
  assert.strictEqual(d.tiers[0].price_xtr, 100);
  assert.strictEqual(d.voteMethod.priceXtr, 25);
  const bothFree = methods.shopAdminBuildSaveBody.call(c, d);
  assert.strictEqual(bothFree.payment_mode, 'free');
  assert.strictEqual(bothFree.personality_vote.payment_mode, 'free');
  methods.shopAdminSetPersonalityPaymentMode.call(c, 'paid');
  assert.strictEqual(d.paymentMode, 'paid');
  assert.strictEqual(d.voteMethod.paymentMode, 'paid');
  assert.strictEqual(d.tiers[0].price_xtr, 100);
  assert.strictEqual(d.voteMethod.priceXtr, 25);

  // Mixed state under global shop free is effectively free for both.
  methods.shopAdminSetMethodPaymentMode.call(c, 'immediate', 'free');
  d.globalPaymentMode = 'free';
  d.voteMethod.globalPaymentMode = 'free';
  assert.strictEqual(methods.shopAdminIsFreeDraft.call(c, d), true);
}

// Disabled one-shot with invalid price preserves server price instead of 0.
{
  const c = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'tiers', payment_mode: 'paid', payment_override: 'paid',
    global_payment_mode: 'services', tiers_supported: true,
    supports_indefinite: true, has_tiers: true, tiers_raw_present: true,
    tiers: [{ id: 'h', name: 'Час', duration_seconds: 3600,
              price_xtr: 10, order: 0 }],
    actions: [
      { key: 'kick', title: 'Кик', kind: 'one_shot',
        duration_policy: 'fixed_only', pricing_source: 'global_action',
        pricing_mode: 'fixed', price_state: 'configured', price_xtr: 55,
        saved_price_xtr: 55, saved_price_state: 'configured',
        enabled: false, needs_action_price: false },
    ],
  });
  const kick = methods.shopAdminOneShot.call(c, 'kick');
  kick.enabled = false;
  kick.price_xtr = 'abc';
  assert.strictEqual(methods.shopAdminValidateDraft.call(
    c, c.shopAdminDraft), '', 'disabled row does not block save');
  const body = methods.shopAdminBuildSaveBody.call(c, c.shopAdminDraft);
  assert.deepStrictEqual(body.action_pricing.kick, { enabled: false },
    'invalid disabled price is not converted to free 0');
  assert.notStrictEqual(body.action_pricing.kick.price_xtr, 0);
}

// Generations package/quota validation in every mode, no rounding/NaN loss.
{
  const c = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c, {
    key: 'image_generation', title: 'Генерации', enabled: true,
    pricing_mode: 'free', pricing_source: 'global_payment_mode',
    payment_mode: 'free', payment_override: 'free',
    global_payment_mode: 'services', saved_pricing_mode: 'fixed',
    saved_price_xtr: 40, price_xtr: 0, price_state: 'configured',
    tiers_supported: false,
    image_billing: { pack_size: 5, free_daily: 2, stars_enabled: true,
                     resume_pending: true },
  });
  const d = c.shopAdminDraft;
  d.pack_size = '1.5';
  assert.strictEqual(methods.shopAdminValidateDraft.call(c, d),
    'Размер пакета — целое число больше нуля.');
  d.pack_size = '0';
  assert.strictEqual(methods.shopAdminValidateDraft.call(c, d),
    'Размер пакета — целое число больше нуля.');
  d.pack_size = '5';
  d.free_daily = 'abc';
  assert.strictEqual(methods.shopAdminValidateDraft.call(c, d),
    'Суточная квота — целое число ≥ 0.');
  d.free_daily = '-1';
  assert.strictEqual(methods.shopAdminValidateDraft.call(c, d),
    'Суточная квота — целое число ≥ 0.');
  d.free_daily = 0;
  assert.strictEqual(methods.shopAdminValidateDraft.call(c, d), '');
  d.pack_size = '7';
  const body = methods.shopAdminBuildSaveBody.call(c, d);
  assert.strictEqual(body.pack_size, 7, 'pack size is exact integer');
  assert.strictEqual(body.free_daily, 0, '0 free_daily is sent, not null/empty');
}

// Free-mode saved tariffs validate name/term when edited, and explicit
// inherit marker is not rendered as an owned local override.
{
  const c = ctx({ activeChatId: null });
  methods.shopAdminOpenEditor.call(c, {
    key: 'moderation', title: 'Модерация', enabled: true,
    pricing_mode: 'tiers', payment_mode: 'free', payment_override: 'free',
    global_payment_mode: 'services', tiers_supported: true,
    supports_indefinite: true, has_tiers: true, tiers_raw_present: true,
    saved_pricing_mode: 'tiers',
    tiers: [{ id: 'h', name: 'Час', duration_mode: 'finite',
              duration_value: '1', duration_unit: 'hours', price_xtr: 10,
              order: 0 }],
    actions: [],
  });
  const d = c.shopAdminDraft;
  d.tiers[0].duration_value = '';
  d.pricingIntent = true;
  assert.ok(/срок/i.test(methods.shopAdminValidateDraft.call(c, d)),
    'edited dormant saved tariff still validates its term in free mode');
  d.tiers[0].duration_value = '1';
  d.tiers[0].name = 'x'.repeat(65);
  assert.ok(/Название/i.test(methods.shopAdminValidateDraft.call(c, d)),
    'edited dormant saved tariff validates name length in free mode');

  const inherit = ctx({ activeChatId: -100 });
  methods.shopAdminOpenEditor.call(inherit, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services', price_xtr: 100,
    price_state: 'configured', price_state_raw: 'unset',
    tiers_supported: false, local_pricing_override: false,
  });
  assert.strictEqual(inherit.shopAdminDraft.paymentMode, 'inherit');
  assert.strictEqual(methods.shopAdminCanResetPrice.call(inherit),
    false, 'explicit inherit has no local reset button');
  const source = methods.shopAdminPriceSourceText.call(inherit);
  assert.ok(source.indexOf('Общая настройка (наследуется)') >= 0, source);
  assert.ok(source.indexOf('Настройка этого чата') < 0, source);
}


// Explicit inherit marker with an active local positive price keeps the
// local source and reset button; fixed/image sections expose the reset.
{
  const c = ctx({ activeChatId: -100 });
  methods.shopAdminOpenEditor.call(c, {
    key: 'task', title: 'Поручения', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', pricing_source: 'chat_product',
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services', price_xtr: 75,
    price_state: 'configured', price_state_raw: 'paid',
    tiers_supported: false, local_pricing_override: true,
  });
  const d = c.shopAdminDraft;
  assert.strictEqual(d.priceXtr, 75);
  assert.strictEqual(d.paymentMode, 'inherit');
  assert.strictEqual(d.hasLocalPricingOverride, true);
  assert.strictEqual(methods.shopAdminCanResetPrice.call(c), true,
    'active local price with inherit still offers reset');
  const src = methods.shopAdminPriceSourceText.call(c);
  assert.ok(src.indexOf('Настройка этого чата') >= 0, src);
  assert.ok(src.indexOf('Общая настройка (наследуется)') < 0, src);
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(/data-shop-admin-fixed[\s\S]{0,1600}data-shop-admin-price-reset/.test(html),
    'fixed price section exposes reset control for active local config');
  assert.ok(/data-shop-admin-image-generation[\s\S]{0,4000}data-shop-admin-price-reset/.test(html),
    'Generations section exposes reset control for active local config');
}


// Personality vote method keeps its own local override/source/reset; reset
// targets personality_vote only and leaves immediate local config intact.
const pVote = (async function voteMethodLocalOverride() {
  const c = ctx({ activeChatId: -100 });
  const immediate = {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'tiers', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services', tiers_supported: true,
    has_tiers: true, tiers_raw_present: true, saved_pricing_mode: 'tiers',
    tiers: [{ id: 'p1', name: 'Час', duration_seconds: 3600,
              price_xtr: 123, order: 0 }],
    price_state: 'configured', price_xtr: null,
    local_pricing_override: true,
  };
  const vote = {
    key: 'personality_vote', title: 'Личность', enabled: true,
    scope: 'chat', pricing_mode: 'fixed', pricing_source: 'chat_product',
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services', tiers_supported: false,
    saved_pricing_mode: 'fixed', price_xtr: 50,
    price_state: 'configured', price_state_raw: 'paid',
    local_pricing_override: true,
  };
  c.shopAdminOverview = { products: [immediate, vote] };
  methods.shopAdminOpenEditor.call(c, immediate);
  const d = c.shopAdminDraft;
  assert.strictEqual(d.voteMethod.hasLocalPricingOverride, true,
    'companion carries local_pricing_override');
  assert.strictEqual(d.voteMethod.pricingSource, 'chat_product');
  assert.strictEqual(d.hasLocalPricingOverride, true);
  // Selected immediate source is own.
  assert.ok(methods.shopAdminPriceSourceText.call(c).indexOf(
    'Настройка этого чата') >= 0);
  assert.strictEqual(methods.shopAdminCanResetPrice.call(c), true);
  // Vote card source helper works even while immediate is selected.
  assert.ok(methods.shopAdminPriceSourceText.call(
    c, d.voteMethod).indexOf('Действует: 50 ★') >= 0);
  assert.strictEqual(methods.shopAdminPriceSummary.call(
    c, d.voteMethod), '50 ★');
  assert.strictEqual(methods.shopAdminCanResetPrice.call(
    c, d.voteMethod), true);
  // Switch selected tab to vote: selected block uses vote source/reset, and
  // the tariff block yields to the vote card so only one control renders.
  assert.strictEqual(methods.shopAdminShowPriceScope.call(c), true);
  methods.shopAdminSelectPersonalityMethod.call(c, d, 'vote');
  assert.strictEqual(methods.shopAdminActiveMethod.call(c, d), d.voteMethod);
  assert.strictEqual(methods.shopAdminShowPriceScope.call(c), false,
    'vote tab hides duplicate tariff-block source/reset');
  assert.ok(methods.shopAdminPriceSourceText.call(c).indexOf(
    'Настройка этого чата. Действует: 50 ★.') >= 0);
  methods.shopAdminSelectPersonalityMethod.call(c, d, 'immediate');
  assert.strictEqual(methods.shopAdminShowPriceScope.call(c), true);
  assert.ok(methods.shopAdminPriceSourceText.call(c).indexOf('123') >= 0);

  let captured = null;
  c.api = async function (path, options) {
    captured = { path: path, body: JSON.parse(options.body),
                 chatId: options.chatId };
    return { ok: true, scope: { chat_id: -100 },
             product: { local_pricing_override: false,
                        price_label: '25 ★' } };
  };
  d.selectedMethod = 'vote';
  const ok = await methods.shopAdminResetPrice.call(c);
  assert.strictEqual(ok, true);
  assert.strictEqual(captured.path,
    '/api/shop/admin/catalog/personality_vote');
  assert.strictEqual(captured.body.mode, 'inherit');
  assert.strictEqual(captured.chatId, -100);
  assert.strictEqual(d.hasLocalPricingOverride, true,
    'resetting vote does not alter immediate local config');
  const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
    'index.html'), 'utf8');
  assert.ok(html.includes('data-shop-admin-method-price-reset="vote"'));
  assert.ok(html.includes('data-shop-admin-vote-price-source'));
  assert.ok(html.includes('shopAdminShowPriceScope()'),
    'templates guard tariff source/reset against vote-card duplicate');
})();

// Dormant legacy local free/zero keys under explicit inherit: the editor
// shows the effective global paid price/source and offers no reset, even if
// the payload still carries raw saved 0/free fields.
const pDormant = (async function dormantLegacyPricing() {
  const c = ctx({ activeChatId: -100 });
  methods.shopAdminOpenEditor.call(c, {
    key: 'task', title: 'Поручения', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services', price_xtr: 500,
    price_state: 'configured', price_state_raw: 'zero',
    price_xtr_raw: 0, saved_pricing_mode: 'free', saved_price_xtr: 0,
    tiers_supported: false, local_pricing_override: false,
  });
  const d = c.shopAdminDraft;
  assert.strictEqual(d.priceXtr, 500,
    'dormant legacy 0 is not the active Task price');
  assert.strictEqual(d.paymentMode, 'inherit');
  assert.strictEqual(methods.shopAdminCanResetPrice.call(c), false,
    'dormant legacy keys do not show a false reset');
  const src = methods.shopAdminPriceSourceText.call(c);
  assert.ok(src.indexOf('Общая настройка (наследуется)') >= 0, src);
  assert.ok(src.indexOf('Действует: 500 ★') >= 0, src);
  assert.ok(src.indexOf('бесплатно') < 0, src);

  // Canonical server recovery also reports saved_price_xtr=500/fixed.
  const recovered = ctx({ activeChatId: -100 });
  methods.shopAdminOpenEditor.call(recovered, {
    key: 'task', title: 'Поручения', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services', price_xtr: 500,
    price_state: 'configured', price_state_raw: 'zero',
    price_xtr_raw: 0, saved_pricing_mode: 'fixed', saved_price_xtr: 500,
    tiers_supported: false, local_pricing_override: false,
  });
  assert.strictEqual(recovered.shopAdminDraft.priceXtr, 500);
  assert.strictEqual(methods.shopAdminCanResetPrice.call(recovered), false);
  assert.ok(methods.shopAdminPriceSourceText.call(recovered).indexOf(
    'Действует: 500 ★') >= 0);

  // Generations dormant legacy keeps effective global package price.
  const image = ctx({ activeChatId: -100 });
  methods.shopAdminOpenEditor.call(image, {
    key: 'image_generation', title: 'Генерации', enabled: true,
    scope: 'chat', pricing_mode: 'fixed', pricing_source: 'global_product',
    payment_mode: 'paid', payment_override: 'inherit',
    global_payment_mode: 'services', price_xtr: 40,
    price_state: 'configured', price_state_raw: 'zero', price_xtr_raw: 0,
    saved_pricing_mode: 'free', saved_price_xtr: 0,
    tiers_supported: false, local_pricing_override: false,
    image_billing: { pack_size: 5, free_daily: 0, stars_enabled: true,
                     resume_pending: true },
  });
  assert.strictEqual(image.shopAdminDraft.priceXtr, 40,
    'Generations ignores dormant legacy local 0');
  assert.strictEqual(methods.shopAdminCanResetPrice.call(image), false);
  assert.ok(methods.shopAdminPriceSourceText.call(image).indexOf(
    'Действует: 40 ★') >= 0);

  // Personality vote companion dormant legacy shows effective global 25.
  const persona = ctx({ activeChatId: -100 });
  persona.shopAdminOverview = { products: [
    { key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
      pricing_mode: 'tiers', pricing_source: 'global_product',
      payment_mode: 'paid', payment_override: 'inherit',
      global_payment_mode: 'services', tiers_supported: true,
      has_tiers: true, tiers_raw_present: true, saved_pricing_mode: 'tiers',
      tiers: [{ id: 'p1', name: 'Час', duration_seconds: 3600,
                price_xtr: 100, order: 0 }],
      price_state: 'configured', price_xtr: null,
      local_pricing_override: false },
    { key: 'personality_vote', title: 'Личность', enabled: true,
      scope: 'chat', pricing_mode: 'fixed', pricing_source: 'global_product',
      payment_mode: 'paid', payment_override: 'inherit',
      global_payment_mode: 'services', tiers_supported: false,
      saved_pricing_mode: 'free', saved_price_xtr: 0,
      price_xtr: 25, price_state: 'configured', price_state_raw: 'zero',
      price_xtr_raw: 0, local_pricing_override: false },
  ] };
  methods.shopAdminOpenEditor.call(persona,
    persona.shopAdminOverview.products[0]);
  const vote = persona.shopAdminDraft.voteMethod;
  assert.strictEqual(vote.priceXtr, 25,
    'vote companion ignores dormant legacy local 0');
  assert.strictEqual(methods.shopAdminCanResetPrice.call(persona, vote), false,
    'dormant vote legacy has no reset');
  const voteSrc = methods.shopAdminPriceSourceText.call(persona, vote);
  assert.ok(voteSrc.indexOf('Действует: 25 ★') >= 0, voteSrc);
  assert.ok(voteSrc.indexOf('Общая настройка (наследуется)') >= 0, voteSrc);
  assert.ok(voteSrc.indexOf('бесплатно') < 0, voteSrc);

  // Active free layer with dormant legacy local keys: the editor shows the
  // saved global paid price that returns after free, with no false reset.
  const taskFree = ctx({ activeChatId: -100 });
  methods.shopAdminOpenEditor.call(taskFree, {
    key: 'task', title: 'Поручения', enabled: true, scope: 'chat',
    pricing_mode: 'free', pricing_source: 'global_shop_free',
    payment_mode: 'free', payment_source: 'global_shop_free',
    payment_override: 'inherit', global_payment_mode: 'free',
    price_xtr: 0, price_state: 'configured', price_state_raw: 'zero',
    price_xtr_raw: 0, saved_pricing_mode: 'fixed', saved_price_xtr: 500,
    tiers_supported: false, local_pricing_override: false,
  });
  const taskFreeDraft = taskFree.shopAdminDraft;
  assert.strictEqual(taskFreeDraft.priceXtr, 500,
    'free layer keeps recovered global saved 500, not dormant 0');
  assert.strictEqual(methods.shopAdminCanResetPrice.call(taskFree), false);
  const taskFreeSrc = methods.shopAdminPriceSourceText.call(taskFree);
  assert.ok(taskFreeSrc.indexOf('Общая настройка (наследуется)') >= 0,
    taskFreeSrc);
  assert.ok(taskFreeSrc.indexOf('Действует: бесплатно') >= 0, taskFreeSrc);
  assert.ok(taskFreeSrc.indexOf('Настройка этого чата') < 0, taskFreeSrc);

  const imageFree = ctx({ activeChatId: -100 });
  methods.shopAdminOpenEditor.call(imageFree, {
    key: 'image_generation', title: 'Генерации', enabled: true,
    scope: 'chat', pricing_mode: 'free',
    pricing_source: 'global_shop_free', payment_mode: 'free',
    payment_source: 'global_shop_free', payment_override: 'inherit',
    global_payment_mode: 'free', price_xtr: 0, price_state: 'configured',
    price_state_raw: 'zero', price_xtr_raw: 0,
    saved_pricing_mode: 'fixed', saved_price_xtr: 55,
    tiers_supported: false, local_pricing_override: false,
    image_billing: { pack_size: 5, free_daily: 0, stars_enabled: true,
                     resume_pending: true },
  });
  assert.strictEqual(imageFree.shopAdminDraft.priceXtr, 55,
    'Generations free layer keeps recovered global saved 55');
  assert.strictEqual(methods.shopAdminCanResetPrice.call(imageFree), false);
  assert.ok(methods.shopAdminPriceSourceText.call(imageFree).indexOf(
    'Действует: бесплатно') >= 0);

  const personaFree = ctx({ activeChatId: -100 });
  personaFree.shopAdminOverview = { products: [
    { key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
      pricing_mode: 'free', pricing_source: 'global_shop_free',
      payment_mode: 'free', payment_override: 'inherit',
      global_payment_mode: 'free', tiers_supported: true,
      has_tiers: true, tiers_raw_present: true, saved_pricing_mode: 'tiers',
      tiers: [{ id: 'p1', name: 'Час', duration_seconds: 3600,
                price_xtr: 100, order: 0 }],
      price_state: 'configured', price_xtr: 0,
      local_pricing_override: false },
    { key: 'personality_vote', title: 'Личность', enabled: true,
      scope: 'chat', pricing_mode: 'free',
      pricing_source: 'global_payment_mode', payment_mode: 'free',
      payment_source: 'global_payment_mode', payment_override: 'inherit',
      global_payment_mode: 'services', tiers_supported: false,
      saved_pricing_mode: 'fixed', saved_price_xtr: 25,
      price_xtr: 0, price_state: 'configured', price_state_raw: 'zero',
      price_xtr_raw: 0, local_pricing_override: false },
  ] };
  methods.shopAdminOpenEditor.call(personaFree,
    personaFree.shopAdminOverview.products[0]);
  const voteFree = personaFree.shopAdminDraft.voteMethod;
  assert.strictEqual(voteFree.priceXtr, 25,
    'vote free layer keeps recovered global saved 25');
  assert.strictEqual(methods.shopAdminCanResetPrice.call(
    personaFree, voteFree), false);
  const voteFreeSrc = methods.shopAdminPriceSourceText.call(
    personaFree, voteFree);
  assert.ok(voteFreeSrc.indexOf('Действует: бесплатно') >= 0, voteFreeSrc);
  assert.ok(voteFreeSrc.indexOf('Настройка этого чата') < 0, voteFreeSrc);

  // Tiered free layer with dormant legacy local keys shows the recovered
  // saved paid grid (collapsed saved block) with no false reset.
  for (const [key, title, source] of [
    ['personality', 'Личность', 'global_shop_free'],
    ['avatar', 'Аватар', 'global_payment_mode'],
  ]) {
    const tiersFree = ctx({ activeChatId: -100 });
    methods.shopAdminOpenEditor.call(tiersFree, {
      key: key, title: title, enabled: true, scope: 'chat',
      pricing_mode: 'free', pricing_source: source,
      payment_mode: 'free', payment_source: source,
      payment_override: 'inherit', global_payment_mode: 'free',
      tiers_supported: true, has_tiers: true, tiers_raw_present: true,
      saved_pricing_mode: 'tiers', saved_price_xtr: null,
      price_xtr: 0, price_state: 'configured', price_state_raw: 'zero',
      price_xtr_raw: 0, local_pricing_override: false,
      tiers: [{ id: 't1', name: 'Час', duration_seconds: 3600,
                price_xtr: 100, order: 0 }],
    });
    const td = tiersFree.shopAdminDraft;
    assert.strictEqual(td.pricingMode, 'tiers',
      key + ' keeps recovered saved tier mode in free layer');
    assert.strictEqual(td.tiers.length, 1,
      key + ' keeps recovered tier grid in free layer');
    assert.strictEqual(td.tiers[0].name, 'Час');
    assert.strictEqual(td.tiers[0].price_xtr, 100);
    assert.strictEqual(methods.shopAdminShowTariffs.call(tiersFree, td), true);
    assert.strictEqual(methods.shopAdminTariffsOpen.call(tiersFree, td), false,
      key + ' saved tier block stays collapsed by default while free');
    assert.strictEqual(methods.shopAdminCanResetPrice.call(tiersFree), false,
      key + ' dormant legacy has no false reset');
    const ts = methods.shopAdminPriceSourceText.call(tiersFree);
    assert.ok(ts.indexOf('Общая настройка (наследуется)') >= 0, ts);
    assert.ok(ts.indexOf('Действует: бесплатно') >= 0, ts);
    assert.ok(ts.indexOf('Настройка этого чата') < 0, ts);
  }
})();

Promise.all([pSave, pOpen, pVote, pDormant]).then(function () {
  console.log('SHOP-SETTINGS-UX-CORRECTIVE-362-JS-OK');
}).catch(function (err) {
  console.error(err);
  process.exitCode = 1;
});
