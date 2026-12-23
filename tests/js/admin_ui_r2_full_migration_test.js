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
const CONSOLE = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'neural-console.js'), 'utf8');
const ASCII = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'neural-ascii.js'), 'utf8');
const CANVAS_UI = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'vendor', 'canvas-ui.js'), 'utf8');
const VENDOR_SRC = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'vendor', 'canvas-ui', 'src', 'ParticleScrollVanilla.ts'), 'utf8');
const SELECT_VENDOR_SRC = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'vendor', 'canvas-ui', 'src', 'ParticleSelectVanilla.ts'), 'utf8');
const APP_JS = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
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
  // Brace-aware parser: inspects every style rule at any nesting depth
  // (including @media blocks) and checks only the selector directly owning
  // the declaration block.
  var text = String(css || '').replace(/\/\*[\s\S]*?\*\//g, '');
  var stack = [];
  var buf = '';
  for (var i = 0; i < text.length; i++) {
    var ch = text[i];
    if (ch === '{') {
      var prelude = buf.trim();
      buf = '';
      stack.push({
        prelude: prelude,
        at: prelude.charAt(0) === '@',
        bodyStart: i + 1
      });
    } else if (ch === '}') {
      var top = stack.pop();
      buf = '';
      if (!top || top.at) continue;
      var body = text.slice(top.bodyStart, i);
      if (/\{/.test(body)) continue;
      if (!/display\s*:\s*none/i.test(body)) continue;
      var selectors = top.prelude.split(',');
      for (var si = 0; si < selectors.length; si++) {
        if (selectorRe.test(selectors[si].trim())) return true;
      }
    } else {
      buf += ch;
    }
  }
  return false;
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
assert.strictEqual(
  cssRuleHidesSelector('@media (max-width: 640px) { html[data-neural-ui] .app-shell { display: none; } }', shellRuleRe),
  true, 'media-nested direct .app-shell hide rule is detected');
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
// R2 corrective: no raw template flash, single splash outside #app, no VHS
// buttons, legacy aurora/polygon/glass scripts are not loaded, heavy
// canvas-ui/html2canvas/chart load after the shell/on use.
assert.ok(INDEX.indexOf('<div id="app" v-cloak') >= 0 &&
  INDEX.indexOf('boot-splash') >= 0 &&
  INDEX.indexOf('Открываем админку') >= 0,
  'P01 single splash outside #app exists and #app is hidden until mount');
assert.ok(INDEX.indexOf('<div class="boot-splash"') < INDEX.indexOf('<div id="app"'),
  'P01 splash precedes the hidden app root');
assert.ok(/html\[data-neural-ui\] #app\[v-cloak\]/.test(CSS) &&
  /html\[data-neural-ui\] #app\[v-cloak\][\s\S]{0,160}display:\s*none\s*!important/.test(CSS),
  'P01 neural CSS hides #app with v-cloak');
assert.ok(INDEX.indexOf('nc-vhs-btn') < 0 &&
  INDEX.indexOf('toggleNeuralVhs') < 0 &&
  INDEX.indexOf('neuralVhs') < 0,
  'V01 both VHS buttons and independent user VHS state are removed');
assert.ok(INDEX.indexOf('/static/vendor/ogl.1.0.11') < 0 &&
  INDEX.indexOf('/static/vendor/liquidglass.core') < 0 &&
  INDEX.indexOf('/static/vendor/delaunator') < 0 &&
  INDEX.indexOf('/static/polygon-background.js') < 0 &&
  INDEX.indexOf('/static/aurora-flow.js') < 0 &&
  INDEX.indexOf('/static/glass-probe.js') < 0,
  'P02 excluded legacy graphics layers are no longer downloaded/initialised');
assert.ok(INDEX.indexOf('/static/neural/vendor/html2canvas.min.js') < 0 &&
  INDEX.indexOf('/static/neural/vendor/canvas-ui.js') < 0 &&
  INDEX.indexOf('/static/vendor/chart.umd.min.js') < 0 &&
  VENDOR.indexOf('loadGraphics') >= 0,
  'P02 heavy graphics/chart modules are loaded after shell/on use');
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
assert.ok(SCENE.indexOf('_periodFull = 1000 / 45') >= 0 &&
  SCENE.indexOf('_periodLight = 1000 / 24') >= 0 &&
  SCENE.indexOf('this._accum') >= 0 &&
  SCENE.indexOf('this._tickPrev') >= 0,
  'T01/T02 scheduler keeps accumulated time and fractional remainder');
assert.ok(SCENE.indexOf('setSelectOpen') >= 0 &&
  SCENE.indexOf('setReveal') >= 0 &&
  SCENE.indexOf("dispatchEvent(new PointerEvent('pointermove'") < 0,
  'D01/S02 explicit transition arbitration and no synthetic pointermove');
assert.ok(VENDOR.indexOf('hasCanvasUI') >= 0 &&
  VENDOR.indexOf('hasCapture') >= 0 &&
  VENDOR.indexOf("document.head.appendChild(pseudoStyle)") < 0 &&
  VENDOR.indexOf('onclone') >= 0,
  'P05/V04 capture capability split and isolated clone (no live style mutation)');
assert.ok(SCENE.indexOf('_drawBrainNoise') >= 0 && SCENE.indexOf('BRAIN_FRAMES') >= 0 &&
  SCENE.indexOf('/static/neural/brain/prisma-static.png?v=') >= 0,
  'B02/B03 64-frame brain cycle, local cold noise and static fallback');
assert.ok(SCENE.indexOf("'neural.vhs'") < 0 &&
  SCENE.indexOf('neural-vhs-off') < 0 &&
  SCENE.indexOf('vhsObserver') < 0 &&
  SCENE.indexOf('_syncVhsGrainFallback') >= 0,
  'V01/V02 no legacy vhs preference; no DOM snapshot/geometry observer path used');

// ── 3. Root state/computed/methods for effects + VHS + status summary ────
assert.strictEqual('neuralQuality' in data, false,
  'Q01 user-facing effect quality preference removed');
assert.strictEqual('neuralVhs' in data, false,
  'V01 independent user VHS state is removed');
assert.strictEqual('neuralQualityOptions' in computed, false,
  'Q01 effect selector options removed');
assert.strictEqual('setNeuralQuality' in methods, false,
  'Q01 effect setter removed');
assert.strictEqual('toggleNeuralVhs' in methods, false);
assert.strictEqual(typeof methods._neuralInit, 'function');
assert.strictEqual(typeof methods._neuralOnRoute, 'function');
assert.strictEqual(typeof methods.refreshNeuralStatus, 'function');
assert.ok(methods._neuralLoadPrefs.toString().indexOf("removeItem('neural.vhs')") >= 0 &&
  methods._neuralLoadPrefs.toString().indexOf("removeItem('neural.quality')") >= 0,
  'Q01/V01 legacy neural.quality / neural.vhs keys are ignored and narrowly cleaned on load');
assert.ok(INDEX.indexOf('nc-top-quality') < 0 &&
  INDEX.indexOf('Качество эффектов') < 0 &&
  INDEX.indexOf('Эффекты:') < 0,
  'Q01 no visible effect selector or effects readout in HTML');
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

  // ── 5. True static «Без анимаций» / reduced-motion contract ───────────
  {
    assert.ok(SCENE.indexOf('this._staticMode = (mode === \'off\')') >= 0 &&
      SCENE.indexOf('_clearTransitions();') >= 0 &&
      SCENE.indexOf('this.detachScroll();') >= 0 &&
      SCENE.indexOf('this._disposeVhs();') >= 0,
      'off mode clears transitions, detaches ParticleScroll and disposes VHS');
    assert.ok(SCENE.indexOf('if (wasStatic) {') >= 0 &&
      /if \(wasStatic\) \{[\s\S]{0,160}this\.attachScroll\(\)/.test(SCENE),
      'leaving static mode restores local scroll effect');
    assert.ok(VENDOR_SRC.indexOf('data-quality="off"]') >= 0 &&
      VENDOR_SRC.indexOf('effectsDisabled()') >= 0 &&
      CANVAS_UI.indexOf('effectsDisabled()') >= 0,
      'ParticleScrollVanilla refuses to start under data-quality=off/reduced');
    assert.ok(CSS.indexOf('html[data-neural-ui] .app-shell[data-quality="off"] .nc-vhs') >= 0 &&
      /html\[data-neural-ui\] \.app-shell\[data-quality="off"\] \*,[\s\S]*animation:\s*none !important/.test(CSS),
      'off mode hides VHS and disables continuous CSS animations');
    assert.strictEqual(CSS.indexOf('.neural-console'), -1,
      'inert prototype .neural-console state selectors are removed');
    assert.ok(/html\[data-neural-ui\] \.app-shell\[data-reduced="1"\] \*,[\s\S]*animation:\s*none !important/.test(CSS),
      'reduced-motion static mode disables CSS animations');
  }

  // ── 6. Truthful key-history ASCII sparkline + Russian copy ─────────────
  {
    global.window.NeuralASCII = undefined;
    require(path.join(ROOT, 'web', 'static', 'neural', 'vendor', 'ascii-rest.js'));
    global.window.AsciiRest = globalThis.AsciiRest;
    require(path.join(ROOT, 'web', 'static', 'neural', 'neural-ascii.js'));
    assert.ok(global.window.NeuralASCII, 'NeuralASCII loads for sparkline test');
    const now = Math.floor(Date.now() / 1000);
    const samples = [];
    for (let i = 24; i >= 1; i--) {
      samples.push({ ts: now - i * 300, ok: (i % 11 !== 0) });
    }
    const keyCtx = {
      keyHistory: { providers: [{ module_id: 'chat', module_title: 'Основной диалог', samples }] },
      _neuralKeyHistoryAxis: methods._neuralKeyHistoryAxis,
      _neuralDurationRu: methods._neuralDurationRu
    };
    const axis = methods._neuralKeyHistoryAxis.call(keyCtx, samples);
    assert.strictEqual(axis.slotSeconds, 300,
      'slot interval is derived from real sample timestamps (300s)');
    assert.strictEqual(axis.spanSeconds, 23 * 300,
      'span is derived from real timestamps');
    assert.strictEqual(axis.spanText, '1 ч 55 мин');
    const label = computed.neuralKeySparkLabel.call(keyCtx);
    assert.ok(label.indexOf('Доступность ключа/провайдера') >= 0,
      'series label is human-readable Russian, not keys');
    assert.ok(label.indexOf('22 из 24') >= 0 && label.indexOf('1 ч 55 мин') >= 0 &&
      label.indexOf('шаг 5 мин') >= 0, 'label carries honest counts/span/step');
    assert.strictEqual(/keys/.test(label), false);
    const iso = samples.map(function (x) { return { ts: new Date(x.ts * 1000).toISOString(), ok: x.ok }; });
    const axisIso = methods._neuralKeyHistoryAxis.call(keyCtx, iso);
    assert.strictEqual(axisIso.spanSeconds, 23 * 300,
      'ISO timestamps from the fixture API produce the same truthful span');
    const sp = global.window.NeuralASCII.sparkline(samples.map(function (x) { return x.ok ? 1 : 0; }), {
      min: 0, max: 1, label: 'Доступ', rate: 1 / axis.slotSeconds,
      spanSeconds: axis.spanSeconds, spanText: axis.spanText, axis: 'ru'
    });
    assert.ok(sp.text.indexOf('Доступ') >= 0, 'ASCII sparkline keeps Russian series label');
    assert.ok(sp.text.indexOf('1 ч 55 мин назад') >= 0 && sp.text.indexOf('сейчас') >= 0,
      'time axis is truthful Russian span, not false seconds');
    assert.strictEqual(/\bkeys\b/.test(sp.text), false);
    assert.strictEqual(/s ago/.test(sp.text), false);
    assert.ok(/[▁▂▃▄▅▆▇█]/.test(sp.text), 'original ascii.rest block bars remain');
    assert.strictEqual(ASCII.indexOf("opts.label || 'keys'"), -1,
      'adapter no longer defaults to English keys');
    assert.strictEqual(global.window.NeuralASCII.sparklineWidth, 36,
      'sparkline adapter exposes the original 36-column render window');

    // Full real backend history (up to 288 samples): the label/axis must
    // describe exactly the last 36 rendered bars, keeping total stats separate.
    const longSamples = [];
    for (let idx = 0; idx < 288; idx++) {
      const ok = [0, 2, 9, 17, 270].indexOf(idx) < 0;
      longSamples.push({ ts: now - (288 - idx) * 300, ok: ok });
    }
    const longCtx = {
      keyHistory: { providers: [{ module_id: 'chat', module_title: 'Основной диалог', samples: longSamples }] },
      _neuralKeyHistoryAxis: methods._neuralKeyHistoryAxis,
      _neuralDurationRu: methods._neuralDurationRu
    };
    const longLabel = computed.neuralKeySparkLabel.call(longCtx);
    const longSpark = computed.neuralKeySpark.call(longCtx);
    assert.ok(longLabel.indexOf('на графике 35 из 36') >= 0,
      '288-sample label counts the shown 36-bar window separately');
    assert.ok(longLabel.indexOf('за 2 ч 55 мин') >= 0 &&
      longLabel.indexOf('шаг 5 мин') >= 0,
      '288-sample label span/step come from the displayed window, not full history');
    assert.ok(longLabel.indexOf('всего 283 из 288') >= 0,
      'total history count is explicit and separate');
    assert.strictEqual(longLabel.indexOf('23 ч 55 мин'), -1,
      'label never advertises the full-history span over a 36-bar subset');
    assert.ok(longSpark.indexOf('2 ч 55 мин назад') >= 0 &&
      longSpark.indexOf('сейчас') >= 0, 'axis matches the 36-bar displayed window');
    assert.ok(longSpark.indexOf('23 ч 55 мин') < 0,
      'axis does not claim the hidden full-history span');
    assert.strictEqual(/\bkeys\b/.test(longLabel + longSpark), false);
    assert.strictEqual(/s ago/.test(longSpark), false);
    assert.strictEqual(/\bmin\b|\bmax\b/.test(longSpark), false,
      'sparkline headers stay Russian');
    const longBarLine = longSpark.split('\n').find(function (line) {
      return line.indexOf('Доступ') >= 0;
    }) || '';
    const longBars = longBarLine.match(/[▁▂▃▄▅▆▇█]/g) || [];
    assert.strictEqual(longBars.length, 36, 'displayed bar count is the 36-window');
    assert.strictEqual(longBars.filter(function (b) { return b === '▁'; }).length, 1,
      'visible failure in the last window is actually drawn as a low bar');
    assert.strictEqual(longBars.filter(function (b) { return b === '█'; }).length, 35,
      'older failures outside the window do not falsify the bars');

    // Exact boundary: 36 samples fill the window; 6 samples show partial span.
    const samples36 = longSamples.slice(-36);
    const ctx36 = {
      keyHistory: { providers: [{ module_id: 'chat', module_title: 'Основной диалог', samples: samples36 }] },
      _neuralKeyHistoryAxis: methods._neuralKeyHistoryAxis,
      _neuralDurationRu: methods._neuralDurationRu
    };
    const label36 = computed.neuralKeySparkLabel.call(ctx36);
    const spark36 = computed.neuralKeySpark.call(ctx36);
    assert.ok(label36.indexOf('35 из 36') >= 0 && label36.indexOf('всего') < 0,
      '36-sample history is the full displayed window with no separate total');
    assert.ok(label36.indexOf('2 ч 55 мин') >= 0 && spark36.indexOf('2 ч 55 мин назад') >= 0,
      '36-sample span matches displayed window (35 intervals * 300s)');
    const samples6 = longSamples.slice(-6).map(function (x) { return { ts: x.ts, ok: x.ok !== false }; });
    // ensure deterministic failure in a 6-sample fixture (5 of 6 ok)
    samples6[0].ok = false;
    const ctx6 = {
      keyHistory: { providers: [{ module_id: 'chat', module_title: 'Основной диалог', samples: samples6 }] },
      _neuralKeyHistoryAxis: methods._neuralKeyHistoryAxis,
      _neuralDurationRu: methods._neuralDurationRu
    };
    const label6 = computed.neuralKeySparkLabel.call(ctx6);
    const spark6 = computed.neuralKeySpark.call(ctx6);
    assert.ok(label6.indexOf('5 из 6') >= 0 && label6.indexOf('25 мин') >= 0 &&
      label6.indexOf('шаг 5 мин') >= 0, '6-sample label uses its real 25-minute span');
    assert.ok(spark6.indexOf('25 мин назад') >= 0 && spark6.indexOf('сейчас') >= 0,
      '6-sample axis matches its displayed samples');
    assert.strictEqual(/s ago|\bmin\b|\bmax\b|\bkeys\b/.test(spark6), false);
    // Narrow layout recomputes columns/compact fields instead of clipping.
    {
      const nopts = computed._neuralSparkOpts.call({ viewportWidth: 320 });
      assert.ok(nopts.cols >= 32 && nopts.cols <= 36,
        'U02 narrow sparkline columns fit 320px: ' + nopts.cols);
      assert.strictEqual(nopts.labelWidth, 0, 'U02 narrow sparkline drops redundant label column');
      const ng = global.window.NeuralASCII.sparklineGeometry(nopts);
      assert.ok(ng.windowWidth >= 8, 'U02 narrow sparkline retains visible bars');
      const nshown = longSamples.slice(-ng.windowWidth);
      const nvals = nshown.map(function (x, ix) {
        return ix === 0 ? 0 : (x.ok ? 1 : 0);
      });
      const nsp = global.window.NeuralASCII.sparkline(nvals, {
          cols: nopts.cols, labelWidth: nopts.labelWidth,
          valueWidth: nopts.valueWidth, rangeWidth: nopts.rangeWidth,
          width: ng.windowWidth, windowWidth: ng.windowWidth,
          min: 0, max: 1, label: 'Доступ', rate: 1 / 300,
          spanSeconds: (nshown.length - 1) * 300,
          spanText: methods._neuralDurationRu((nshown.length - 1) * 300),
          axis: 'ru'
        });
      nsp.text.split('\n').forEach(function (line) {
        assert.ok(line.length <= nopts.cols,
          'U02 narrow sparkline line fits cols: ' + line.length + ' <= ' + nopts.cols);
      });
      assert.ok(/мин/.test(nsp.text) && /макс/.test(nsp.text),
        'U02 narrow sparkline keeps readable min/max labels');
      assert.ok(nsp.text.indexOf('1.00') >= 0 && nsp.text.indexOf('0.00') >= 0,
        'U02 narrow sparkline keeps readable values');
      assert.ok(/[▁▂▃▄▅▆▇█]/.test(nsp.text), 'U02 narrow sparkline keeps bars');
    }

  }

  // ── 7. Honest /api/status error/stale/unknown state ────────────────────
  {
    function statusCtx(extra) {
      const c = Object.assign({
        statusData: null, statusError: null, statusLastOkAt: 0,
        statusCheckedAt: '18.12.2026, 05:00:00',
        botSectionHealth: { state: 'normal', label: 'Норма', reason: '' },
        heartbeatHealth: { state: 'normal', label: 'Норма', reason: '' },
        healthLabel: methods.healthLabel,
        _neuralHumanReason: methods._neuralHumanReason
      }, extra || {});
      ['neuralStatusFreshness', 'neuralStatusState', 'neuralStatusProblem',
        'neuralStatusLabel', 'neuralStatusDetail', 'neuralProblemText',
        'neuralBotStateLabel', 'neuralStatusAria'].forEach(function (name) {
        Object.defineProperty(c, name, {
          configurable: true,
          get: function () { return computed[name].call(c); }
        });
      });
      return c;
    }
    const nowIso = new Date().toISOString();
    const freshData = {
      bot: { state: 'polling', version: '2.58.382' },
      uptime: { generated_at: nowIso },
      server: { cpu_percent: 20, memory: { percent: 40 }, disk: { percent: 50 } },
      llm: [{ module_title: 'Диалог', health: { status: 'ok', ok: true } }]
    };
    const fresh = statusCtx({ statusData: freshData });
    assert.strictEqual(fresh.neuralStatusProblem, false);
    assert.strictEqual(fresh.neuralStatusState, 'ok');
    assert.strictEqual(fresh.neuralStatusLabel, 'Работает');

    const noData = statusCtx({ statusData: null, statusError: null });
    assert.strictEqual(noData.neuralStatusFreshness.ok, false);
    assert.strictEqual(noData.neuralStatusState, 'unknown');
    assert.strictEqual(noData.neuralStatusProblem, false,
      'P04 unknown/initial wait is not presented as confirmed breakage');
    assert.strictEqual(noData.neuralStatusLabel, 'Состояние неизвестно');
    const waiting = statusCtx({ statusData: null, statusError: null,
      statusLoading: true, statusDelayed: false });
    assert.strictEqual(waiting.neuralStatusState, 'loading');
    assert.strictEqual(waiting.neuralStatusProblem, false);
    assert.strictEqual(waiting.neuralStatusLabel, 'Получаем состояние…');
    const delayed = statusCtx({ statusData: null, statusError: null,
      statusLoading: true, statusDelayed: true });
    assert.strictEqual(delayed.neuralStatusState, 'delayed');
    assert.strictEqual(delayed.neuralStatusLabel, 'Ответ задерживается');
    assert.strictEqual(delayed.neuralStatusProblem, false);

    const errorOnly = statusCtx({
      statusData: null,
      statusError: 'Не удалось получить статус сервера (HTTP 503).'
    });
    assert.strictEqual(errorOnly.neuralStatusProblem, true);
    assert.notStrictEqual(errorOnly.neuralStatusState, 'ok');
    assert.ok(/Статус недоступен/.test(errorOnly.neuralStatusLabel));
    assert.ok(/HTTP 503/.test(errorOnly.neuralProblemText));

    const staleAfterSuccess = statusCtx({
      statusData: freshData,
      statusError: 'Не удалось получить статус сервера (HTTP 503).'
    });
    assert.strictEqual(staleAfterSuccess.neuralStatusProblem, false,
      'P04 stale confirmed data uses warning severity, not a red problem');
    assert.strictEqual(staleAfterSuccess.neuralStatusState, 'warning');
    assert.ok(/устарел/i.test(staleAfterSuccess.neuralStatusLabel));
    assert.ok(/последние подтверждённые данные/i.test(staleAfterSuccess.neuralStatusDetail));
    assert.ok(/показаны последние подтверждённые данные/i.test(staleAfterSuccess.neuralProblemText));

    const staleData = statusCtx({
      statusData: Object.assign({}, freshData, {
        uptime: { generated_at: new Date(Date.now() - 600000).toISOString() }
      })
    });
    assert.strictEqual(staleData.neuralStatusFreshness.ok, false);
    assert.strictEqual(staleData.neuralStatusState, 'warning');
    assert.ok(/устарел/i.test(staleData.neuralProblemText));
    assert.ok(staleData.neuralProblemText.indexOf('Статус недоступен') < 0,
      'P04 stale data with confirmed values is not labelled unavailable');

    // P03/P04 merge with the REAL quick-projection shape: empty uptime
    // buckets, pending permsoc placeholder, global context, heavy null.
    // Repeated summary refresh must preserve all confirmed full data.
    {
      const fullPrev = {
        bot: { state: 'polling', version: '2.58.382', errors_total: 0 },
        server: { cpu_percent: 3 },
        llm: [{ module_id: 'chat', module_title: 'Основной', health: { ok: true, status: 'ok' } }],
        llm_stats: { requests: 1 },
        context: { used: 1234, limit: 64000, source: 'chat' },
        permsoc: { master: true, enabled: 3, total: 5, modules: { a: true } },
        random: { enabled: true },
        quantum: { enabled: false },
        experience: { lessons: 4 },
        intents: { state: 'active' },
        uptime: {
          buckets: [{ ts: 't1', status: 'up' }, { ts: 't2', status: 'up' }],
          last_heartbeat: 't2', generated_at: new Date().toISOString()
        }
      };
      const quickShape = {
        bot: { state: 'polling', version: '2.58.382', errors_total: 0 },
        server: { cpu_percent: 3 },
        llm: [{ module_id: 'chat', module_title: 'Основной', health: { ok: null, status: 'pending' } }],
        llm_stats: { requests: 1 },
        context: { used: 1234, limit: 64000, source: 'global' },
        permsoc: { master: null, enabled: null, total: 0, modules: {}, pending: true },
        random: null, quantum: null, experience: null, intents: null,
        uptime: { buckets: [], last_heartbeat: null, since: 's', until: 'u',
                  generated_at: new Date().toISOString() },
        projection: 'summary'
      };
      const mctx = {
        statusData: fullPrev,
        _mergeStatusLlm: methods._mergeStatusLlm,
        _applyHeartbeatSample: function () {},
        heartbeatSample: function () { return {}; }
      };
      methods._applyStatusData.call(mctx, quickShape, true);
      methods._applyStatusData.call(mctx, quickShape, true);
      assert.strictEqual(mctx.statusPartial, true);
      assert.deepStrictEqual(mctx.statusData.random, { enabled: true });
      assert.deepStrictEqual(mctx.statusData.quantum, { enabled: false });
      assert.deepStrictEqual(mctx.statusData.experience, { lessons: 4 });
      assert.deepStrictEqual(mctx.statusData.intents, { state: 'active' });
      assert.strictEqual(mctx.statusData.permsoc.pending, undefined);
      assert.strictEqual(mctx.statusData.permsoc.enabled, 3);
      assert.strictEqual(mctx.statusData.context.source, 'chat');
      assert.strictEqual(mctx.statusData.uptime.buckets.length, 2);
      assert.strictEqual(mctx.statusData.uptime.last_heartbeat, 't2');
      assert.strictEqual(mctx.statusData.llm[0].health.status, 'ok',
        'confirmed LLM health survives pending quick cards');
      const abortCtx = {
        statusDetailBusy: true, statusDetailError: 'x', statusLoading: true,
        statusRefreshing: true, statusDelayed: true, statusPartial: true,
        _statusAbortSummary: null, _statusAbortFull: null,
        _statusDelayTimer: null, _statusInflight: 1, _statusToken: 1
      };
      methods._abortStatusRequests.call(abortCtx, 'hidden');
      assert.strictEqual(abortCtx.statusDetailBusy, false,
        'P03 hidden abort clears detail busy state');
      assert.strictEqual(abortCtx.statusPartial, true,
        'P03 summary partial stays honest for reload on visible');
    }

    const hbUnknown = statusCtx({
      statusData: freshData,
      heartbeatHealth: { state: 'unknown', label: 'Нет данных', reason: 'метрик нет' }
    });
    assert.strictEqual(hbUnknown.neuralStatusState, 'unknown');
    assert.strictEqual(hbUnknown.neuralStatusProblem, false,
      'P04 unknown measurement is neutral, not a red problem');

    const codeContext = statusCtx({
      statusData: freshData,
      botSectionHealth: { state: 'failed', label: 'Сбой', reason: 'polling_error' },
      heartbeatHealth: { state: 'failed', label: 'Сбой', reason: 'критическая нагрузка 95%' },
      statusData2: null
    });
    codeContext.statusData = Object.assign({}, freshData, {
      llm: [{ module_title: 'Эмбеддинги', health: { status: 'timeout', ok: false } }]
    });
    assert.strictEqual(codeContext.neuralStatusState, 'problem');
    assert.ok(codeContext.neuralProblemText.indexOf('timeout') < 0,
      'raw provider code timeout is not shown in main summary');
    assert.ok(/таймаут/i.test(codeContext.neuralProblemText));
    assert.ok(codeContext.neuralProblemText.indexOf('polling_error') < 0,
      'raw polling_error code is not shown in main summary');
    assert.ok(/ошибка опроса Telegram/i.test(codeContext.neuralProblemText));
    assert.strictEqual(methods._neuralHumanReason.call({}, 'unreachable'),
      'провайдер недоступен');

    assert.ok(INDEX.indexOf('@click="refreshNeuralStatus()"') >= 0 &&
      INDEX.indexOf(':disabled="!statusData" @click="refreshNeuralStatus()"') < 0 &&
      INDEX.indexOf(':aria-busy="statusLoading || statusRefreshing ? \'true\' : \'false\'"') >= 0,
      'Обновить is not blocked by missing statusData (busy reflects loading/refresh)');
    assert.ok(INDEX.indexOf(':data-state="neuralStatusState"') >= 0 &&
      INDEX.indexOf('data-problem="neuralStatusProblem ? \'1\' : \'0\'"') >= 0 &&
      INDEX.indexOf(':aria-label="neuralStatusAria"') >= 0,
      'status line/frame/statusbar reflect honest non-ok state with aria');
    const appLoadStatus = methods.loadStatus.toString();
    assert.ok(/statusLoading: false/.test(fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8')) &&
      /_statusPromise/.test(appLoadStatus) &&
      /finally \{[\s\S]*statusLoading = self\._statusInflight > 0/.test(appLoadStatus) &&
      /\/api\/status\/summary/.test(appLoadStatus) &&
      /timeoutMs/.test(appLoadStatus) &&
      /AbortController/.test(appLoadStatus),
      'P03 loadStatus dedupes, times out, aborts, loads fast summary then full and releases busy state');
    assert.ok(/unsupported_capability/.test(methods.healthLabel.toString()),
      'U07 unsupported_capability is explained as a capability fact');
  }

  // ── 8. Shared ASCII controls + ParticleSelect adoption ─────────────────
  {
    assert.ok(CSS.indexOf('html[data-neural-ui] input[type="checkbox"]:not(.sr-only)') >= 0 &&
      CSS.indexOf(':checked {') >= 0 &&
      CSS.indexOf('data:image/svg+xml') >= 0 &&
      /accent-color:\s*transparent !important/.test(CSS) &&
      /border-radius:\s*0 !important/.test(CSS),
      'real admin checkboxes/radios use shared pixel/ASCII visuals, not native blue');
    assert.ok(CSS.indexOf('html[data-neural-ui] .ctl-toggle__track') >= 0 &&
      CSS.indexOf('html[data-neural-ui] .shop-switch__track') >= 0 &&
      CSS.indexOf('.nc-scope-select-effect') >= 0,
      'switches and scope ParticleSelect shell use shared neural styles');
    assert.ok(CONSOLE.indexOf('function enhanceSelects') >= 0 &&
      CONSOLE.indexOf('createParticleSelect') >= 0 &&
      CONSOLE.indexOf('onChange: function (v) { pick(rec, v); }') >= 0 &&
      CONSOLE.indexOf('syncScopeEffect') >= 0 &&
      CONSOLE.indexOf("onChange: function () { /* animation never mutates model */ }") >= 0,
      'shared accessible adapter applies original ParticleSelect to native selects and scope');
    const appSrc = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
    assert.ok(appSrc.indexOf('__NeuralConsole.enhanceSelects(document)') >= 0,
      'integrated admin shell initialises the select adapter');
    assert.ok(CONSOLE.indexOf('dispatchEvent(new Event(\'change\'') >= 0 &&
      CONSOLE.indexOf('dispatchEvent(new Event(\'input\'') >= 0,
      'real picks dispatch native input/change so v-model/@change contracts run');
    assert.ok(CONSOLE.indexOf('sel.parentNode.insertBefore(root, sel.nextSibling)') >= 0 &&
      CONSOLE.indexOf('document.body.appendChild(root)') < 0,
      'visible combobox is mounted in the original parent flow, not at body end');
    assert.ok(CONSOLE.indexOf('onDocClickCapture') >= 0 &&
      CONSOLE.indexOf('event.preventDefault()') >= 0 &&
      CONSOLE.indexOf('rec.instance.focus()') >= 0,
      'associated label click focuses the visible combobox, not hidden native select');
    assert.ok(CONSOLE.indexOf('defineSelectorHooks') >= 0 &&
      CONSOLE.indexOf('optionSelectedDesc') >= 0 &&
      CONSOLE.indexOf('Object.defineProperty(sel, \'value\'') >= 0 &&
      CONSOLE.indexOf('Object.defineProperty(sel, \'selectedIndex\'') >= 0 &&
      CONSOLE.indexOf('Object.defineProperty(opt, \'selected\'') >= 0,
      'programmatic value/selectedIndex/option.selected updates sync visible trigger');
    assert.ok(CONSOLE.indexOf('group: it.group') >= 0 &&
      CONSOLE.indexOf("aria-required") >= 0 &&
      CONSOLE.indexOf("aria-invalid") >= 0 &&
      CONSOLE.indexOf("aria-labelledby") >= 0,
      'adapter forwards optgroup groups and required/invalid/accessible-name state');
    assert.ok(CSS.indexOf('html[data-neural-ui] select.nc-native-select-hidden') >= 0 &&
      /position:\s*absolute !important/.test(CSS.slice(
        CSS.indexOf('select.nc-native-select-hidden'),
        CSS.indexOf('select.nc-native-select-hidden') + 500)),
      'hidden native select is out of flow/focus; visible trigger keeps layout slot');
    assert.ok(CANVAS_UI.indexOf('.cui-ps-group{') >= 0 &&
      CANVAS_UI.indexOf('.cui-ps-group-label{') >= 0 &&
      CANVAS_UI.indexOf('setAttribute("role", "group")') >= 0 &&
      CANVAS_UI.indexOf('heading.textContent = groupName') >= 0,
      'visual ParticleSelect popup renders accessible group headings/roles');
    assert.ok(CANVAS_UI.indexOf('function effectsDisabled()') >= 0 &&
      CANVAS_UI.indexOf('data-quality="off"') >= 0 &&
      CANVAS_UI.indexOf('!effectsDisabled() && rendererReady()') >= 0 &&
      CANVAS_UI.indexOf('if (!effectsDisabled()) {\n          popup.animate(') >= 0 &&
      SELECT_VENDOR_SRC.indexOf('function effectsDisabled()') >= 0 &&
      SELECT_VENDOR_SRC.indexOf('group?: string;') >= 0,
      'ParticleSelect is static/no-animation under off/reduced and restores animated mode dynamically');
    assert.ok(CONSOLE.indexOf('match.disabled || (matchGroup && matchGroup.disabled)') >= 0,
      'adapter pick() also rejects disabled native options/optgroups defensively');
  }

  // ── 9. Fixed dialog stacking, constrained ParticleSelect, modal focus ──
  {
    // Stacking/layout ownership: no isolated frame or main stacking context
    // traps fixed dialogs below shell chrome; the decorative background sits
    // below the frame geometry (negative z layers inside the app-shell).
    const frameBlock = CSS.slice(CSS.indexOf('.nc-frame {'), CSS.indexOf('\n}', CSS.indexOf('.nc-frame {')));
    assert.ok(frameBlock.indexOf('isolation') < 0,
      '.nc-frame no longer creates a stacking context that traps fixed dialogs');
    assert.ok(/html\[data-neural-ui\] \.app-shell > main\.scroll-area \{\s*position:\s*relative;\s*z-index:\s*auto;\s*\}/.test(CSS),
      'main stays positioned without a stacking context; fixed dialogs join app-shell stacking');
    assert.ok(/html\[data-neural-ui\] \.nc-bg \{[^}]*z-index:\s*-2;/.test(CSS),
      'background scene paints below the frame geometry negative layer');
    assert.ok(CSS.indexOf('html[data-neural-ui] .app-shell > .main-header {') >= 0 &&
      /html\[data-neural-ui\] \.app-shell > \.main-header \{\s*position:\s*relative;\s*z-index:\s*12;\s*\}/.test(CSS),
      'header sticky/rank remains intact');

    // Constrained select popup/trigger/canvas geometry in both vendor copies.
    assert.ok(CANVAS_UI.indexOf('.cui-ps-stage{') >= 0 &&
      CANVAS_UI.indexOf('.cui-ps-stage{position:absolute;z-index:50;overflow:hidden;pointer-events:none') >= 0 &&
      SELECT_VENDOR_SRC.indexOf('.cui-ps-stage{position:absolute;z-index:50;overflow:hidden;pointer-events:none') >= 0,
      'ParticleSelect wraps host/canvas in a clipped stage so decorative spread cannot cause scroll overflow');
    assert.ok(CANVAS_UI.indexOf('function clipBounds()') >= 0 &&
      CANVAS_UI.indexOf('document.documentElement') >= 0 &&
      CANVAS_UI.indexOf('overflowX') >= 0 &&
      CANVAS_UI.indexOf('safeRight - safeLeft') >= 0 &&
      CANVAS_UI.indexOf('popup.style.maxWidth = `${pw}px`') >= 0 &&
      CANVAS_UI.indexOf('popup.style.maxHeight = `${effectiveMaxHeight}px`') >= 0 &&
      SELECT_VENDOR_SRC.indexOf('function clipBounds()') >= 0 &&
      SELECT_VENDOR_SRC.indexOf('popup.style.maxWidth = `${pw}px`') >= 0,
      'ParticleSelect measures nearest scroll clip and clamps width/position/max-height to viewport/parent');
    assert.ok(CANVAS_UI.indexOf('overflow-x:hidden') >= 0 &&
      CANVAS_UI.indexOf('overflow-wrap:anywhere') >= 0 &&
      CANVAS_UI.indexOf('function onDocumentKeyDown(event)') >= 0 &&
      SELECT_VENDOR_SRC.indexOf('function onDocumentKeyDown(event: KeyboardEvent)') >= 0 &&
      CANVAS_UI.indexOf('document.addEventListener("keydown", onDocumentKeyDown)') >= 0,
      'popup text wraps within constrained width and open menu owns Escape before modal Escape');
    assert.ok(CSS.indexOf('.nc-native-select-root .cui-ps,') >= 0 &&
      CSS.indexOf('.nc-native-select-root .cui-ps-trigger {') >= 0 &&
      !/\.nc-native-select-root \.cui-ps,[\s\S]{0,120}\.cui-ps-stage/.test(CSS),
      'native select root/trigger width constraints preserved without clipping stage');

    // Generic focus containment + modal Escape stack for the real admin.
    assert.ok(APP_JS.indexOf('function _activeAriaModalRoot()') >= 0 &&
      APP_JS.indexOf('[role="dialog"][aria-modal="true"]') >= 0 &&
      /e\.key === 'Tab'[\s\S]*?_activeAriaModalRoot\(\)[\s\S]*?_trapTabKey\(e, ariaModal, true\)/.test(APP_JS),
      'global Tab traps active aria-modal dialogs/drawers/modals via the shared helper');
    const layers = methods.backStackLayers.call({
      paletteOpen: true, shopAdminLeavePrompt: {}, shopAdminDraft: {},
      modelTaskEditorTask: { id: 'x' }, connectionEditorOpen: true
    });
    assert.deepStrictEqual(layers,
      ['palette', 'shop-admin-leave', 'shop-admin', 'model-task', 'connection-editor'],
      'Escape back-stack includes shop admin editor/leave, model-task drawer and connection editor');
    assert.ok(APP_JS.indexOf('_focusDialogBySelector(\'[data-model-task-editor] [role="dialog"]\')') >= 0 &&
      APP_JS.indexOf('modelTaskReturnFocus') >= 0 &&
      APP_JS.indexOf('_focusDialogBySelector(\'[data-shop-admin-editor]\')') >= 0 &&
      APP_JS.indexOf('shopAdminReturnFocus') >= 0 &&
      APP_JS.indexOf('_focusDialogBySelector(\'[data-shop-admin-leave]\')') >= 0 &&
      APP_JS.indexOf('_restoreOverlayFocus(back)') >= 0,
      'model-task/shop/connection modals move focus inside and restore it on close');
  }

  console.log('ADMIN-UI-R2-FULL-MIGRATION-OK');
})().catch(function (e) {
  console.error(e);
  process.exit(1);
});
