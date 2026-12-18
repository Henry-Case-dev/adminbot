'use strict';
/* ADMIN-UI-R2-FULL-MIGRATION-01 — integrated Neural Console contract.
 *
 * Verifies the real admin root still mounts all existing sections inside the
 * new shell, that the standalone prototype path is gone, and that the shop
 * save form keeps the §11.4 unknown-outcome / list-refresh contract.
 *
 * Run: node tests/js/admin_ui_r2_full_migration_test.js
 * Expected marker: ADMIN-UI-R2-FULL-MIGRATION-OK
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
global.window = {
  location: { hash: '', pathname: '/' }, addEventListener() {}, Telegram: null,
  confirm: function () { return true; },
};
global.document = {
  addEventListener() {}, getElementById() { return null; },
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
global.localStorage = {
  _s: {}, getItem(k) { return Object.prototype.hasOwnProperty.call(this._s, k) ? this._s[k] : null; },
  setItem(k, v) { this._s[k] = String(v); }, removeItem(k) { delete this._s[k]; },
};
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch'); };

require(path.join(ROOT, 'web', 'app.js'));
const INDEX = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const CSS = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'neural.css'), 'utf8');
const SCENE = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'neural-scene.js'), 'utf8');
const VENDOR = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'neural-vendor.js'), 'utf8');
const methods = captured.methods;
const computed = captured.computed;
const data = captured.data();

// ── 1. Integrated shell, no standalone prototype/demo path ───────────────
assert.ok(/<html lang="ru" data-neural-ui>/.test(INDEX),
  'new theme is the default admin surface');
assert.ok(INDEX.indexOf('<neural-console></neural-console>') < 0,
  'standalone prototype component is not mounted as a second app');
assert.ok(INDEX.indexOf('class="app-shell"') >= 0,
  'existing Vue admin shell remains the single application');
assert.ok(INDEX.indexOf('<neural-frame class="nc-page-frame"') >= 0,
  'all existing sections render inside the shared Neural frame');
assert.ok(INDEX.indexOf('data-neural-bg') >= 0 && INDEX.indexOf('data-neural-brain') >= 0,
  'single scene layers exist in the real shell');
assert.ok(INDEX.indexOf('data-shop-page') >= 0 && INDEX.indexOf('data-shop-admin') >= 0,
  'shop and shop admin surfaces are preserved');
assert.ok(INDEX.indexOf('v-for="n in sidebarGroups.pub"') >= 0 &&
  INDEX.indexOf('v-for="n in sidebarGroups.admin"') >= 0 &&
  INDEX.indexOf('v-for="n in sidebarGroups.local"') >= 0,
  'navigation reuses the existing RBAC-filtered route registry');
function cssRuleHidesSelector(css, selectorRe) {
  // Split at rule braces and inspect only the selector directly owning the
  // declaration block (handles @media blocks without matching descendants).
  return String(css || '').split('}').some(function (chunk) {
    var at = chunk.indexOf('{');
    if (at < 0) return false;
    var selector = chunk.slice(0, at);
    var body = chunk.slice(at + 1);
    if (!/display\s*:\s*none/i.test(body)) return false;
    return selector.split(',').some(function (part) {
      return selectorRe.test(part.trim());
    });
  });
}
var shellRuleRe = /(?:^|[\s>+~])\.app-shell(?:\.[\w-]+)*\s*$/;
assert.strictEqual(cssRuleHidesSelector(CSS, shellRuleRe), false,
  'neural CSS never hides the real app shell itself');
// The helper must be meaningful: a direct .app-shell display:none would fail,
// while an ancestor-scoped descendant rule must not trigger a false positive.
assert.strictEqual(
  cssRuleHidesSelector('html[data-neural-ui] .app-shell.shell-mobile .header-user-role { display: none; }', shellRuleRe),
  false, 'descendant rule does not look like hiding .app-shell itself');
assert.strictEqual(
  cssRuleHidesSelector('html[data-neural-ui] .app-shell { display: none; }', shellRuleRe),
  true, 'direct .app-shell hide rule would be detected');
assert.ok(/html\[data-neural-ui\] \.aurora-bg[\s\S]*display:\s*none/.test(CSS),
  'legacy Aurora/Polygon scene is disabled in the new theme');
assert.ok(INDEX.indexOf('?ui=neural') < 0 &&
  INDEX.indexOf('current admin is untouched') < 0,
  'index comments describe the integrated default theme, not an opt-in prototype');
assert.ok(/--ui-dim:\s*#8f98a3/.test(CSS) &&
  /\.nc-kpi__label\s*\{[^}]*font:\s*500 11px\/1\.25/.test(CSS),
  'small status labels use the higher-contrast dim token and readable weight');
assert.ok(/grid-template-columns:\s*minmax\(0,\s*1fr\)\s*!important/.test(CSS) &&
  /\.nc-home-summary\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/.test(CSS) &&
  /\.nc-home-summary > \*\s*\{[^}]*min-width:\s*0/.test(CSS),
  '320px layout rules constrain the shell grid and summary track');
assert.ok(VENDOR.indexOf('cui-ps-canvas') >= 0 &&
  VENDOR.indexOf('cui-ps-host') >= 0 &&
  VENDOR.indexOf('data-neural-brain') >= 0,
  'snapshot capture ignores live ParticleSelect/brain effect canvases');

// ── 2. Scene lifecycle / real engine hooks ───────────────────────────────
assert.ok(SCENE.indexOf("addEventListener('pagehide'") >= 0 &&
  SCENE.indexOf("addEventListener('pageshow'") >= 0,
  'scene handles BFCache pagehide/pageshow');
assert.ok(SCENE.indexOf("addEventListener('webglcontextlost'") >= 0 &&
  SCENE.indexOf("addEventListener('webglcontextrestored'") >= 0,
  'scene handles WebGL context loss/restore');
assert.ok(SCENE.indexOf('createParticleScroll') >= 0 &&
  SCENE.indexOf('createVHS') >= 0 &&
  SCENE.indexOf('createDecryptReveal') >= 0,
  'original Canvas UI engines stay active in the scene');

// ── 3. Root state/computed/methods for quality + VHS + status summary ────
assert.strictEqual(data.neuralQuality, 'auto');
assert.strictEqual(data.neuralVhs, true);
assert.deepStrictEqual(computed.neuralQualityOptions.call({}).map(o => o.value),
  ['auto', 'full', 'light', 'off']);
assert.strictEqual(typeof methods.setNeuralQuality, 'function');
assert.strictEqual(typeof methods.toggleNeuralVhs, 'function');
assert.strictEqual(typeof methods._neuralInit, 'function');
assert.strictEqual(typeof methods._neuralOnRoute, 'function');
assert.strictEqual(typeof methods.refreshNeuralStatus, 'function');
assert.strictEqual(computed.neuralFrameTitle.call({ route: '#/ai/llm', headerTitle: 'x' }), 'ИИ');
assert.strictEqual(computed.neuralFrameTitle.call({ route: '#/memory/rag', headerTitle: 'x' }), 'Память');

// ── 4. Shop form §11.4: timeout after POST is unknown, not rollback ──────
(async function shopUnknownOutcome() {
  function ctx() {
    const c = {
      activeChatId: -100, activeChatTitleLabel: 'Тестовая', scopeEpoch: 4,
      accessChats: [], shopAdminEpoch: 3, shopAdminDraft: null, shopAdminDraftOriginal: '',
      shopAdminNotice: '', shopAdminError: '', shopAdminLeavePrompt: null,
      shopAdminSaveAbort: null, shopAdminOverview: null, shopAdminTab: 'products',
      loadShop: async function () {},
      loadShopAdminOverview: async function () {},
    };
    Object.keys(methods).forEach(function (name) {
      if (typeof methods[name] === 'function' && !(name in c)) c[name] = methods[name];
    });
    return c;
  }
  const c = ctx();
  methods.shopAdminOpenEditor.call(c, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', pricing_source: 'chat_product', payment_mode: 'paid',
    payment_override: 'paid', global_payment_mode: 'services', price_xtr: 10,
    price_state: 'configured', price_state_raw: 'paid',
    tiers_supported: false, local_pricing_override: true,
    chat_updated_at: 'rev-old',
  });
  c.shopAdminDraft.priceXtr = '25';
  methods.shopAdminMarkPriceTouched.call(c);
  const draft = c.shopAdminDraft;
  let posts = 0;
  c.api = async function () {
    posts += 1;
    const err = new Error('timeout');
    err.aborted = true;
    err.timeout = true;
    throw err;
  };
  let overviewCalls = 0;
  c.loadShopAdminOverview = async function () {
    overviewCalls += 1;
    c.shopAdminOverview = { scope: { updated_at: 'rev-new' },
      products: [{ key: 'personality', chat_updated_at: 'rev-new' }] };
  };
  const ok = await methods.shopAdminSaveProduct.call(c);
  assert.strictEqual(ok, false, 'timeout does not report success');
  assert.strictEqual(posts, 1, 'timeout is not retried automatically');
  assert.strictEqual(overviewCalls, 1, 'original scope is re-read after timeout');
  assert.strictEqual(c.shopAdminDraft, draft, 'draft stays open after timeout');
  assert.strictEqual(draft.priceXtr, '25', 'user input survives timeout');
  assert.ok(/исход/i.test(draft.error) && /неизвестен/i.test(draft.error),
    'message states the outcome is unknown');
  assert.ok(/перечитано/i.test(draft.error),
    'message records the server reconciliation');
  assert.strictEqual(draft.expectedUpdatedAt, 'rev-new',
    'concurrency token advances to the freshly read scope');

  // Refresh failure after a confirmed write is reported separately.
  const c2 = ctx();
  methods.shopAdminOpenEditor.call(c2, {
    key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
    pricing_mode: 'fixed', pricing_source: 'chat_product', payment_mode: 'paid',
    payment_override: 'paid', global_payment_mode: 'services', price_xtr: 10,
    price_state: 'configured', price_state_raw: 'paid',
    tiers_supported: false, local_pricing_override: true,
  });
  c2.shopAdminDraft.priceXtr = '30';
  methods.shopAdminMarkPriceTouched.call(c2);
  c2.api = async function () { return { ok: true }; };
  c2.loadShopAdminOverview = async function () {
    c2.shopAdminError = 'Не удалось загрузить управление магазином.';
  };
  const saved = await methods.shopAdminSaveProduct.call(c2);
  assert.strictEqual(saved, true, 'confirmed write stays successful');
  assert.strictEqual(c2.shopAdminDraft, null, 'editor closes after confirmed write');
  assert.ok(/Настройки сохранены/.test(c2.shopAdminNotice),
    'success stays stated');
  assert.ok(/список не обновился/.test(c2.shopAdminNotice),
    'list refresh failure is reported separately');

  // ── 4b. §11.4: non-timeout abort after POST is also unknown outcome ────
  {
    const c3 = ctx();
    methods.shopAdminOpenEditor.call(c3, {
      key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
      pricing_mode: 'fixed', pricing_source: 'chat_product', payment_mode: 'paid',
      payment_override: 'paid', global_payment_mode: 'services', price_xtr: 10,
      price_state: 'configured', price_state_raw: 'paid',
      tiers_supported: false, local_pricing_override: true,
      chat_updated_at: 'rev-old',
    });
    c3.shopAdminDraft.priceXtr = '26';
    methods.shopAdminMarkPriceTouched.call(c3);
    const d3 = c3.shopAdminDraft;
    let p3 = 0, ov3 = 0;
    c3.api = async function () {
      p3 += 1;
      const err = new Error('aborted');
      err.aborted = true;
      err.timeout = false;
      throw err;
    };
    c3.loadShopAdminOverview = async function () {
      ov3 += 1;
      c3.shopAdminOverview = { scope: { updated_at: 'rev-abort' },
        products: [{ key: 'personality', chat_updated_at: 'rev-abort' }] };
    };
    const ok3 = await methods.shopAdminSaveProduct.call(c3);
    assert.strictEqual(ok3, false, 'abort after POST is not success');
    assert.strictEqual(p3, 1, 'abort is not retried automatically');
    assert.strictEqual(ov3, 1, 'abort after POST reconciles original scope');
    assert.strictEqual(c3.shopAdminDraft, d3, 'draft survives abort');
    assert.strictEqual(d3.priceXtr, '26', 'input survives abort');
    assert.strictEqual(d3.expectedUpdatedAt, 'rev-abort',
      'abort advances concurrency token from reconciliation');
    assert.ok(/неизвестен/i.test(d3.error) &&
      !/Сохранение отменено/.test(d3.error),
      'abort after POST reports unknown outcome, not rollback/cancel text');
  }

  // ── 4c. close while saving preserves draft and reconciles ─────────────
  {
    const c4 = ctx();
    methods.shopAdminOpenEditor.call(c4, {
      key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
      pricing_mode: 'fixed', pricing_source: 'chat_product', payment_mode: 'paid',
      payment_override: 'paid', global_payment_mode: 'services', price_xtr: 10,
      price_state: 'configured', price_state_raw: 'paid',
      tiers_supported: false, local_pricing_override: true,
      chat_updated_at: 'rev-old',
    });
    c4.shopAdminDraft.priceXtr = '27';
    methods.shopAdminMarkPriceTouched.call(c4);
    const d4 = c4.shopAdminDraft;
    let reject4 = null, ov4 = 0;
    c4.api = function () {
      return new Promise(function (resolve, reject) { reject4 = reject; });
    };
    c4.loadShopAdminOverview = async function () {
      ov4 += 1;
      c4.shopAdminOverview = { scope: { updated_at: 'rev-close' },
        products: [{ key: 'personality', chat_updated_at: 'rev-close' }] };
    };
    const pending4 = methods.shopAdminSaveProduct.call(c4);
    assert.strictEqual(d4.saving, true);
    methods.shopAdminCloseEditor.call(c4);
    assert.strictEqual(c4.shopAdminDraft, d4,
      'close while saving does not drop the draft');
    assert.strictEqual(d4.saving, true, 'close does not fake completion');
    reject4(Object.assign(new Error('aborted'),
      { aborted: true, timeout: false }));
    assert.strictEqual(await pending4, false);
    assert.strictEqual(c4.shopAdminDraft, d4,
      'draft remains open after close-abort reconciliation');
    assert.strictEqual(ov4, 1, 'close-abort re-reads original scope');
    assert.strictEqual(d4.expectedUpdatedAt, 'rev-close',
      'close-abort updates token after reconciliation');
    assert.ok(/неизвестен/i.test(d4.error),
      'close-abort reports unknown outcome instead of silent cancel');
  }

  // ── 4d. cross-scope reconcile reads original scope, not active chat ────
  {
    const c5 = ctx();
    methods.shopAdminOpenEditor.call(c5, {
      key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
      pricing_mode: 'fixed', pricing_source: 'chat_product', payment_mode: 'paid',
      payment_override: 'paid', global_payment_mode: 'services', price_xtr: 10,
      price_state: 'configured', price_state_raw: 'paid',
      tiers_supported: false, local_pricing_override: true,
      chat_updated_at: 'rev-old',
    });
    c5.shopAdminDraft.priceXtr = '28';
    methods.shopAdminMarkPriceTouched.call(c5);
    const d5 = c5.shopAdminDraft;
    const otherOverview = { scope: { updated_at: 'rev-active-other' },
      products: [], marker: 'other-scope-state' };
    c5.shopAdminOverview = otherOverview;
    c5.shopAdminError = 'other-scope-error';
    c5.shopError = 'other-storefront-error';
    const getChatIds = [];
    c5.api = async function (path, opts) {
      if (path.indexOf('/api/shop/admin/catalog/') === 0) {
        c5.activeChatId = -200; // active chat changes while POST is pending
        const err = new Error('timeout');
        err.aborted = true;
        err.timeout = true;
        throw err;
      }
      getChatIds.push(opts && opts.chatId);
      if (path === '/api/shop/admin/overview') {
        return { scope: { updated_at: 'rev-original-chat' },
          products: [{ key: 'personality',
            chat_updated_at: 'rev-original-chat' }] };
      }
      return { products: [] };
    };
    const ok5 = await methods.shopAdminSaveProduct.call(c5);
    assert.strictEqual(ok5, false);
    assert.deepStrictEqual(getChatIds, [-100],
      'reconcile reads original chatId (-100), not activeChatId (-200)');
    assert.strictEqual(d5.expectedUpdatedAt, 'rev-original-chat',
      'token advances only from original-scope response');
    assert.strictEqual(c5.shopAdminOverview, otherOverview,
      'displayed admin overview of the other active chat is not overwritten');
    assert.strictEqual(c5.shopAdminError, 'other-scope-error',
      'displayed admin error of the other active chat is not overwritten');
    assert.strictEqual(c5.shopError, 'other-storefront-error',
      'displayed storefront error of the other active chat is not overwritten');
  }

  // ── 4d2. global cross-scope reconcile explicitly suppresses X-Chat-Id ───
  {
    const c5g = ctx();
    c5g.activeChatId = null;
    methods.shopAdminOpenEditor.call(c5g, {
      key: 'personality', title: 'Личность', enabled: true, scope: 'global',
      pricing_mode: 'fixed', pricing_source: 'global_product', payment_mode: 'paid',
      payment_override: 'paid', global_payment_mode: 'services', price_xtr: 10,
      price_state: 'configured', price_state_raw: 'paid',
      tiers_supported: false, local_pricing_override: false,
      revision: 'rev-old-global',
    });
    c5g.shopAdminDraft.priceXtr = '29';
    methods.shopAdminMarkPriceTouched.call(c5g);
    const d5g = c5g.shopAdminDraft;
    assert.strictEqual(d5g.chatId, null);
    const getOpts = [];
    c5g.api = async function (path, opts) {
      if (path.indexOf('/api/shop/admin/catalog/') === 0) {
        c5g.activeChatId = -200; // active chat changed while global POST pending
        const err = new Error('timeout');
        err.aborted = true;
        err.timeout = true;
        throw err;
      }
      getOpts.push({ path: path, opts: opts });
      return { scope: { revision: 'rev-global-new' },
        products: [{ key: 'personality', revision: 'rev-global-new' }] };
    };
    const ok5g = await methods.shopAdminSaveProduct.call(c5g);
    assert.strictEqual(ok5g, false);
    assert.strictEqual(getOpts.length, 1);
    assert.strictEqual(getOpts[0].path, '/api/shop/admin/overview');
    assert.strictEqual(getOpts[0].opts.chatId, null);
    assert.strictEqual(getOpts[0].opts.global, true,
      'global reconciliation suppresses active chat X-Chat-Id');
    assert.strictEqual(d5g.expectedConfigRevision, 'rev-global-new');
    assert.strictEqual(d5g.expectedUpdatedAt, null);
  }

  // ── 4e. storefront+admin refresh errors reported; stale notice clears ──
  {
    const c6 = ctx();
    methods.shopAdminOpenEditor.call(c6, {
      key: 'personality', title: 'Личность', enabled: true, scope: 'chat',
      pricing_mode: 'fixed', pricing_source: 'chat_product', payment_mode: 'paid',
      payment_override: 'paid', global_payment_mode: 'services', price_xtr: 10,
      price_state: 'configured', price_state_raw: 'paid',
      tiers_supported: false, local_pricing_override: true,
    });
    c6.shopAdminDraft.priceXtr = '31';
    methods.shopAdminMarkPriceTouched.call(c6);
    c6.api = async function () { return { ok: true }; };
    const loadShopOpts = [];
    c6.loadShop = async function (opts) {
      loadShopOpts.push(opts);
      c6.shopError = 'Витрина временно недоступна.';
    };
    c6.loadShopAdminOverview = async function () {
      c6.shopAdminError = 'Управление временно недоступно.';
    };
    assert.strictEqual(await methods.shopAdminSaveProduct.call(c6), true);
    assert.deepStrictEqual(loadShopOpts, [{ skipOverview: true }],
      'save refresh suppresses loadShop unawaited overview duplicate');
    assert.ok(/витрина|Витрина временно недоступна/.test(c6.shopAdminNotice),
      'storefront refresh failure is reported separately');
    assert.ok(/Управление временно недоступно/.test(c6.shopAdminNotice),
      'admin refresh failure is reported separately');
    assert.ok(/Настройки сохранены/.test(c6.shopAdminNotice));

    // Stale notice clears when a later overview refresh succeeds.
    const c7 = ctx();
    c7.shopAdminEpoch = 0;
    c7.shopAdminLoadAbort = null;
    c7.shopAdminLoading = false;
    c7.shopAdminNotice = 'Настройки сохранены, но список не обновился: старый сбой';
    c7.shopAdminError = 'старый сбой';
    c7.isGlobalAdmin = true;
    c7.shopAdminTab = 'products';
    c7.activeChatId = -100;
    c7.api = async function () {
      return { products: [], scope: { chat_id: -100 } };
    };
    c7.loadShopAdminOrders = async function () {};
    await methods.loadShopAdminOverview.call(c7);
    assert.strictEqual(c7.shopAdminNotice, '',
      'successful later refresh clears stale list-refresh notice');
    assert.strictEqual(c7.shopAdminError, '');

    // Real loadShop honors skipOverview and does not fire duplicate overview.
    const lc = {
      activeChatId: -100, shopEpoch: 0, shopLoadAbort: null,
      shopLoading: false, shopError: '', shopSelected: {}, shopTargets: {},
      isGlobalAdmin: true, shopCompact: false,
      loadShopBalance: async function () {},
      loadShopOrders: async function () {},
      shopResetCheckoutOffer: function () {},
      loadShopAdminOverview: async function () { lc.overviewCalls += 1; },
      overviewCalls: 0,
      api: async function () { return { products: [] }; },
    };
    await methods.loadShop.call(lc, { skipOverview: true });
    assert.strictEqual(lc.overviewCalls, 0,
      'skipOverview prevents the unawaited overview GET');
    await methods.loadShop.call(lc);
    assert.strictEqual(lc.overviewCalls, 1,
      'default loadShop still triggers its existing overview refresh');
  }

  console.log('ADMIN-UI-R2-FULL-MIGRATION-OK');
})().catch(function (e) {
  console.error(e);
  process.exit(1);
});
