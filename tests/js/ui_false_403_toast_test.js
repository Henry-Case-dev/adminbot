'use strict';
/* UI-FALSE-403-TOAST-01 — background admin read must not toast for a user.
 *
 * Regression: opening the Mini App as a plain user unconditionally called
 * GET /api/memory/embedding-change, got 403 and showed a visible
 * "Доступ запрещён: permission denied" toast for a background panel probe.
 * Explicit user actions must keep their normal 403 toast; a global admin
 * must still receive the panel snapshot.
 *
 * Run: node tests/js/ui_false_403_toast_test.js
 *      → UI-FALSE-403-TOAST-OK
 */
const path = require('path');
const assert = require('assert');

const _ls = {};
global.localStorage = {
  get length() { return Object.keys(_ls).length; },
  key(i) { return Object.keys(_ls)[i]; },
  getItem(k) {
    return Object.prototype.hasOwnProperty.call(_ls, k) ? _ls[k] : null;
  },
  setItem(k, v) { _ls[k] = String(v); },
  removeItem(k) { delete _ls[k]; },
};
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
global.window = {
  location: { hash: '' },
  addEventListener() {},
  Telegram: { WebApp: { initData: 'test-init-data' } },
};
const _bodyChildren = [];
global.document = {
  addEventListener() {},
  getElementById() { return null; },
  createElement(tag) {
    return {
      tagName: tag, className: '', value: '', style: {},
      setAttribute() {}, focus() {}, select() {},
      remove() {
        const i = _bodyChildren.indexOf(this);
        if (i >= 0) _bodyChildren.splice(i, 1);
      },
    };
  },
  body: {
    appendChild(el) { _bodyChildren.push(el); return el; },
    removeChild(el) {
      const i = _bodyChildren.indexOf(el);
      if (i >= 0) _bodyChildren.splice(i, 1);
      return el;
    },
  },
  execCommand() { return true; },
  querySelector() { return null; },
  querySelectorAll() { return []; },
};
Object.defineProperty(global, 'navigator', {
  configurable: true,
  value: { clipboard: { writeText: async function () { throw new Error('x'); } } },
});
global.sessionStorage = {
  _s: {},
  getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('fetch not stubbed'); };

require(path.join(__dirname, '..', '..', 'web', 'app.js'));
assert(captured, 'Vue.createApp должен быть вызван');
const methods = captured.methods;

function response(status, body) {
  return {
    status: status,
    ok: status >= 200 && status < 300,
    async json() { return body; },
  };
}

function makeCtx(toasts) {
  return {
    authLocked: false,
    activeChatId: null,
    hasInitData: function () { return true; },
    toast: function (msg, kind) { toasts.push([msg, kind]); },
    api: methods.api,
    embedModelSwap: null,
    embedModelSwapTimer: null,
    _syncEmbedSwapTimer: function () {},
  };
}

(async function run() {
  // 1. Background probe as a plain user: 403 must not surface a toast.
  {
    const toasts = [];
    const ctx = makeCtx(toasts);
    global.fetch = async function () {
      return response(403, { detail: 'permission denied' });
    };
    await methods.loadEmbeddingChange.call(ctx);
    assert.strictEqual(toasts.length, 0,
      'background embedding-change 403 не должен показывать тост');
    assert.strictEqual(ctx.embedModelSwap, null,
      'обычный пользователь не получает admin-панель');
  }

  // 2. A real user action keeps the normal 403 toast.
  {
    const toasts = [];
    const ctx = makeCtx(toasts);
    global.fetch = async function () {
      return response(403, { detail: 'permission denied' });
    };
    let raised = false;
    try {
      await methods.api.call(ctx, '/api/config', {
        method: 'POST', body: JSON.stringify({ key: 'x' }),
      });
    } catch (err) {
      raised = true;
      assert.strictEqual(err.status, 403, 'ApiError сохраняет статус 403');
    }
    assert.ok(raised, 'явное действие с 403 должно завершиться ошибкой');
    assert.strictEqual(toasts.length, 1,
      'явное действие с 403 обязано показать тост');
    assert.ok(/Доступ запрещён/.test(toasts[0][0]),
      'тост явного действия содержит причину');
    assert.strictEqual(toasts[0][1], 'err');
  }

  // 3. Global admin still gets the panel snapshot and no error toast.
  {
    const toasts = [];
    const ctx = makeCtx(toasts);
    const snapshot = { pending: null, same_space: true };
    global.fetch = async function () {
      return response(200, snapshot);
    };
    await methods.loadEmbeddingChange.call(ctx);
    assert.deepStrictEqual(ctx.embedModelSwap, snapshot,
      'глобальный админ по-прежнему получает снимок панели');
    assert.strictEqual(toasts.length, 0,
      'успешный admin-запрос не показывает тост');
  }

  console.log('UI-FALSE-403-TOAST-OK');
})();
