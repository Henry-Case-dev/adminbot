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
assert.ok(/\.app-shell[^{]*\{[^}]*display:\s*none/.test(CSS) === false,
  'neural CSS never hides the real app shell');
assert.ok(/html\[data-neural-ui\] \.aurora-bg[\s\S]*display:\s*none/.test(CSS),
  'legacy Aurora/Polygon scene is disabled in the new theme');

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

  console.log('ADMIN-UI-R2-FULL-MIGRATION-OK');
})().catch(function (e) {
  console.error(e);
  process.exit(1);
});
