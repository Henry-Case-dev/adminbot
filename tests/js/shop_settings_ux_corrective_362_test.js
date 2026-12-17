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

Promise.all([pSave, pOpen]).then(function () {
  console.log('SHOP-SETTINGS-UX-CORRECTIVE-362-JS-OK');
}).catch(function (err) {
  console.error(err);
  process.exitCode = 1;
});
