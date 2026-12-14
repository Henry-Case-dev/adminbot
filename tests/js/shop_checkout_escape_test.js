'use strict';
/* SHOP-CHECKOUT-ESCAPE-FIX-01 — регресс Esc для checkout магазина.
 *
 * TEST-LIFECYCLE: CONTRACT SHOP-CHECKOUT-ESCAPE-FIX-01
 *   Дефект exact-70: Esc не закрывал checkout ни в полном /web/#/shop, ни в
 *   compact /web/shop; X/backdrop/«Отмена» закрывали. Причина — checkout не
 *   входил в единый back-stack, а compact-mounted() рано возвращался до
 *   регистрации глобального Esc.
 *
 * Проверяется РЕАЛЬНЫЙ web/app.js (Vue-stub), а не grep:
 *   1) открытый checkout — ровно один слой back-stack; Esc/backStackClose
 *      вызывают существующий shopCancelIntake() один раз и не дублируют
 *      закрытие через shopCloseCheckout();
 *   2) палитра остаётся выше checkout: первый Esc закрывает только её;
 *   3) compact mounted() регистрирует глобальный Esc ДО раннего return, и
 *      Esc проходит весь путь escClose → backStackClose → shopCancelIntake;
 *      не-Escape и повторный Esc после закрытия ничего не делают.
 *
 * Запуск: node tests/js/shop_checkout_escape_test.js
 * RED на e190000b: слоя нет, compact listener не регистрируется.
 * Успешный маркер: SHOP-CHECKOUT-ESCAPE-OK
 */
const path = require('path');
const assert = require('assert');

const ROOT = path.join(__dirname, '..', '..');
const APP_JS = process.env.APP_JS || path.join(ROOT, 'web', 'app.js');

let captured = null;
const listeners = { keydown: [] };

// ── окружение (как в tests/js/asap_ui02_delta_test.js) ─────────────────────
global.Vue = {
  createApp(opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, directive() {}, mount() {} };
  },
};

global.window = {
  innerWidth: 390,
  innerHeight: 844,
  location: { pathname: '/web/', hash: '#/shop', search: '' },
  addEventListener(type, fn) {
    if (type === 'keydown') listeners.keydown.push(fn);
  },
  removeEventListener() {},
  Telegram: { WebApp: { viewportHeight: 800 } },
  visualViewport: null,
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  requestAnimationFrame: null,
};
global.document = {
  documentElement: {
    setAttribute() {},
    getAttribute() { return null; },
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    style: { setProperty() {}, removeProperty() {} },
  },
  activeElement: null,
  body: {
    appendChild(el) { return el; },
    removeChild(el) { return el; },
    classList: { add() {}, remove() {} },
  },
  addEventListener() {},
  getElementById() { return null; },
  querySelector() { return null; },
  createElement() { return { style: {}, setAttribute() {}, appendChild() {} }; },
};
global.history = { replaceState() {} };
global.sessionStorage = {
  _s: {},
  getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.localStorage = {
  _s: {},
  getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.Chart = function () {};
global.fetch = async () => { throw new Error('no fetch in this unit test'); };

require(APP_JS);
const methods = captured.methods || {};
const computed = captured.computed || {};

function vm(extra) {
  const base = {
    route: '#/shop',
    toast() {},
    $nextTick(fn) { if (fn) fn(); },
  };
  const out = Object.assign(base, extra || {});
  Object.keys(methods).forEach((k) => {
    if (typeof methods[k] !== 'function') return;
    if (extra && Object.prototype.hasOwnProperty.call(extra, k)) return;
    out[k] = methods[k].bind(out);
  });
  Object.keys(computed).forEach((k) => {
    if (extra && Object.prototype.hasOwnProperty.call(extra, k)) return;
    Object.defineProperty(out, k, {
      configurable: true,
      get: () => computed[k].call(out),
    });
  });
  return out;
}

const failures = [];
function check(name, fn) {
  try {
    fn();
  } catch (e) {
    failures.push({ name: name, error: e });
  }
}

// ═══ 1. Checkout — один слой back-stack; закрывает его shopCancelIntake ══
check('main: checkout is one back-stack layer closed by shopCancelIntake', function () {
  const calls = [];
  const v = vm({
    shopCheckoutProduct: { key: 'task', title: 'Поручение' },
    shopCancelIntake() {
      calls.push('cancel');
      this.shopCheckoutProduct = null;
    },
    shopCloseCheckout() {
      calls.push('close');
      this.shopCheckoutProduct = null;
    },
  });
  assert.deepStrictEqual(v.backStack, ['shop-checkout'],
    'открытый checkout — ровно один слой единого back-stack');
  assert.strictEqual(v.backStackClose(), true,
    'backStackClose сообщает, что закрыл checkout');
  assert.deepStrictEqual(calls, ['cancel'],
    'Esc идёт через существующий shopCancelIntake, без второго закрывателя');
  assert.strictEqual(v.shopCheckoutProduct, null,
    'checkout действительно закрыт');
});

// ═══ 2. Палитра выше checkout: первый Esc закрывает только её ═══════════
check('main: palette stays above checkout, one layer per Escape', function () {
  const calls = [];
  const v = vm({
    paletteOpen: true,
    shopCheckoutProduct: { key: 'task' },
    closePalette() { calls.push('palette'); this.paletteOpen = false; },
    shopCancelIntake() { calls.push('cancel'); this.shopCheckoutProduct = null; },
  });
  assert.deepStrictEqual(v.backStack, ['palette', 'shop-checkout'],
    'палитра остаётся верхним слоем над checkout');
  v.escClose();
  assert.deepStrictEqual(calls, ['palette'], 'первый Esc закрыл только палитру');
  assert.ok(v.shopCheckoutProduct, 'checkout не закрылся вместе с палитрой');
  v.escClose();
  assert.deepStrictEqual(calls, ['palette', 'cancel'], 'второй Esc закрыл checkout');
  assert.strictEqual(v.shopCheckoutProduct, null);
});

// ═══ 3. Compact /web/shop: Esc регистрируется до раннего return ═════════
check('compact: mounted registers Escape before early return', function () {
  const calls = [];
  let compactStarts = 0;
  const v = vm({
    shopCompact: true,
    startCompactShop() { compactStarts += 1; },
    shopCheckoutProduct: { key: 'task' },
    shopCancelIntake() { calls.push('cancel'); this.shopCheckoutProduct = null; },
  });
  listeners.keydown.length = 0;
  captured.mounted.call(v);
  assert.strictEqual(compactStarts, 1, 'compact bootstrap выполнен');
  assert.strictEqual(listeners.keydown.length, 1,
    'compact mounted регистрирует глобальный Esc до early return');
  listeners.keydown[0]({ key: 'Enter' });
  assert.deepStrictEqual(calls, [], 'обычная клавиша checkout не закрывает');
  listeners.keydown[0]({ key: 'Escape' });
  assert.deepStrictEqual(calls, ['cancel'],
    'Esc на compact проходит escClose → backStackClose → shopCancelIntake');
  assert.strictEqual(v.shopCheckoutProduct, null, 'compact checkout закрыт');
  listeners.keydown[0]({ key: 'Escape' });
  assert.deepStrictEqual(calls, ['cancel'],
    'повторный Esc после закрытия не вызывает закрыватель второй раз');
});

if (failures.length) {
  failures.forEach(function (f) {
    console.error('FAIL ' + f.name);
    console.error(f.error && f.error.stack ? f.error.stack : f.error);
  });
  process.exit(1);
}

console.log('SHOP-CHECKOUT-ESCAPE-OK');
