'use strict';
/* P0-2 (25.12.2026) — stable admin Mini App boot.
 *
 * Behavior checks against the real web/app.js:
 *  A. Bounded preflight timeout: a hanging /api/me and /api/access/me turn
 *     into a concrete stage error (no endless splash), auth/context stay
 *     unconfirmed, and /api/access/chat_links is never part of boot.
 *  B. Partial access failure names the concrete stage (/api/access/chats).
 *  C. Successful access context does not await secondary chat links.
 *  D. HTTP failure falls through to bounded api() and names HTTP status+stage.
 *  E. Retry re-initialization starts fresh preflight requests (does not reuse
 *     the failed timeout outcome) and completes boot with a valid context.
 *  F. Watchdog shows the current boot stage in its message; retry hook runs
 *     without reloading when mounted.
 *
 * Run: node tests/js/p0_admin_boot_resilience_test.js
 * Expected marker: P0-ADMIN-BOOT-RESILIENCE-OK
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const ROOT = path.join(__dirname, '..', '..');
const APP_JS = process.env.APP_JS
  ? path.resolve(process.env.APP_JS)
  : path.join(ROOT, 'web', 'app.js');

function abortError() {
  const err = new Error('aborted');
  err.name = 'AbortError';
  return err;
}

function jsonResponse(status, data) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status: status,
    json: function () { return Promise.resolve(data); },
  });
}

function hangUntilAbort(init) {
  return new Promise(function (_resolve, reject) {
    const signal = init && init.signal;
    if (!signal) return;
    if (signal.aborted) { reject(abortError()); return; }
    signal.addEventListener('abort', function () { reject(abortError()); }, { once: true });
  });
}

let fetchPlan = function () { return jsonResponse(200, {}); };
const fetchCalls = [];

global.fetch = function (url, init) {
  fetchCalls.push({ url: url, init: init || {} });
  return fetchPlan(url, init);
};

// Shorten only the 7s boot timeout so this test stays fast; production value
// stays 7000ms in web/app.js.
const realSetTimeout = global.setTimeout;
global.setTimeout = function (fn, ms) {
  if (ms >= 7000) ms = 40;
  return realSetTimeout(fn, ms);
};

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return {
      component() {}, provide() {}, use() {}, mount() {},
      directive() {}, config: {},
    };
  },
};
const body = {
  tagName: 'BODY',
  children: [],
  classList: {
    _s: {},
    add(c) { this._s[c] = true; },
    remove(c) { delete this._s[c]; },
    contains(c) { return !!this._s[c]; },
  },
  appendChild() {}, removeChild() {}, setAttribute() {}, removeAttribute() {},
  focus() {},
};
const doc = {
  activeElement: body,
  addEventListener() {},
  removeEventListener() {},
  getElementById() { return null; },
  head: { appendChild() {} },
  querySelector() { return null; },
  querySelectorAll() { return []; },
  body: body,
  execCommand() { return true; },
  createElement() {
    return {
      style: {},
      classList: { add() {}, remove() {}, contains() { return false; } },
      setAttribute() {}, appendChild() {}, removeAttribute() {},
      querySelectorAll() { return []; },
      addEventListener() {},
    };
  },
};
const win = {
  location: { hash: '' },
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent() { return true; },
  document: doc,
  Telegram: null,
  innerWidth: 1280,
  innerHeight: 900,
  requestAnimationFrame() { return 1; },
  cancelAnimationFrame() {},
};
global.window = win;
global.document = doc;
global.CogVisual = require(path.join(ROOT, 'web', 'static', 'cog-visual.js'));
Object.defineProperty(global, 'navigator', {
  configurable: true,
  value: {
    clipboard: { writeText: async function () { throw new Error('no clipboard'); } },
  },
});
const store = {
  _s: { 'adminbot.initData': 'user=%7B%22id%22%3A1%7D&hash=test' },
  getItem(k) { return Object.prototype.hasOwnProperty.call(this._s, k)
    ? this._s[k] : null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.sessionStorage = store;
let localStore = {};
global.localStorage = {
  getItem(k) { return Object.prototype.hasOwnProperty.call(localStore, k)
    ? localStore[k] : null; },
  setItem(k, v) { localStore[k] = String(v); },
  removeItem(k) { delete localStore[k]; },
};
global.history = { replaceState() {} };
global.Chart = function () {};
if (!global.CustomEvent) {
  global.CustomEvent = function (type) { this.type = type; };
}

function bootFetch(url, init) {
  if (url === '/api/me') return hangUntilAbort(init);
  if (url === '/api/access/me') return hangUntilAbort(init);
  if (url === '/api/access/chats') {
    return jsonResponse(200, [{ chat_id: -1001, title: 'ЧАТ',
      is_active: true, access: 'admin' }]);
  }
  if (url === '/api/status/summary') return jsonResponse(200, {});
  if (url === '/api/access/chat_links') {
    throw new Error('chat_links must not be requested during boot');
  }
  return jsonResponse(200, {});
}
fetchPlan = bootFetch;

require(APP_JS);
assert(captured && captured.methods, 'web/app.js did not create app');
const methods = captured.methods;

function makeCtx() {
  const ctx = Object.assign({}, captured.data());
  Object.keys(methods).forEach(function (k) {
    if (typeof methods[k] === 'function') ctx[k] = methods[k];
  });
  ctx.$nextTick = function () {};
  ctx.toast = function () {};
  return ctx;
}

function bootOk(data) {
  return {
    __adminbotBootFetch: true, ok: true, status: 200, data: data,
    timeout: false, aborted: false, networkError: false,
  };
}

function bootFail(status, timeout, aborted) {
  return {
    __adminbotBootFetch: true, ok: false, status: status, data: null,
    timeout: !!timeout, aborted: !!aborted,
    networkError: status === 0 && !timeout && !aborted,
  };
}

const tick = function (ms) {
  return new Promise(function (resolve) { realSetTimeout(resolve, ms || 0); });
};

function deferred() {
  let resolve, reject;
  const promise = new Promise(function (res, rej) { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

async function run() {
  // ── A. Hanging boot preflight becomes a concrete stage error ─────────────
  let ctx = makeCtx();
  ctx.chatCtxReady = false;
  const started = Date.now();
  const pMe = ctx.loadMe();
  const pCtx = ctx.loadAccessCtx();
  await Promise.all([pMe, pCtx]);
  const accessRes = await pCtx;
  assert.strictEqual(accessRes.failed, true,
    'hanging /api/access/me must fail visibly');
  assert.strictEqual(accessRes.stage, '/api/access/me');
  assert(/права пользователя/.test(accessRes.message),
    'stage label missing: ' + accessRes.message);
  assert(/не ответил вовремя/.test(accessRes.message),
    'timeout wording missing: ' + accessRes.message);
  assert(ctx.me === null, 'failed /api/me must not leave a user');
  assert(/данные пользователя/.test(ctx.authError || ''),
    'auth stage wording missing: ' + ctx.authError);
  assert(ctx.chatCtxReady === false,
    'failed access context must not be marked ready');
  assert(Array.isArray(ctx.accessChats) && ctx.accessChats.length === 0);
  assert(Date.now() - started < 1500, 'boot timeout must be bounded');
  assert(!fetchCalls.some(function (c) {
    return c.url.indexOf('/api/access/chat_links') === 0;
  }), 'chat_links must not block boot');

  // ── B. Partial access failure names /api/access/chats ─────────────────────
  ctx = makeCtx();
  ctx.chatCtxReady = false;
  ctx.api = async function (url) {
    throw new Error('api() must not be called on preflight timeout: ' + url);
  };
  win.__adminbotBootAccessCtx = Promise.resolve([
    bootOk({ is_global_admin: false }),
    bootFail(0, true, true),
  ]);
  const partial = await ctx.loadAccessCtx();
  assert.strictEqual(partial.failed, true);
  assert.strictEqual(partial.stage, '/api/access/chats');
  assert(/список чатов/.test(partial.message),
    'chat stage missing: ' + partial.message);
  assert(ctx.chatCtxReady === false);

  // ── C. Access success never awaits secondary chat links ───────────────────
  ctx = makeCtx();
  ctx.chatCtxReady = false;
  const apiCalls = [];
  ctx.api = async function (url, options) {
    apiCalls.push({ url: url, options: options || {} });
    return [];
  };
  win.__adminbotBootAccessCtx = Promise.resolve([
    bootOk({ is_global_admin: false }),
    bootOk([{ chat_id: -1001, title: 'ЧАТ', is_active: true,
      access: 'admin' }]),
  ]);
  await ctx.loadAccessCtx();
  assert(ctx.chatCtxReady === true,
    'successful context must be marked ready');
  assert.strictEqual(ctx.accessChats.length, 1);
  assert.strictEqual(apiCalls.filter(function (c) {
    return c.url.indexOf('/api/access/chat_links') === 0;
  }).length, 0, 'chat_links is loaded on demand, not during loadAccessCtx');

  // ── D. HTTP status falls through to bounded api() with stage+status ───────
  ctx = makeCtx();
  ctx.chatCtxReady = false;
  const fallback = [];
  ctx.api = async function (url, options) {
    fallback.push({ url: url, options: options || {} });
    if (url === '/api/access/me') {
      const err = new Error('HTTP 503');
      err.status = 503;
      throw err;
    }
    return [{ chat_id: -1001, title: 'ЧАТ', is_active: true,
      access: 'admin' }];
  };
  win.__adminbotBootAccessCtx = Promise.resolve([
    bootFail(503, false, false),
    bootOk([{ chat_id: -1001, title: 'ЧАТ', is_active: true,
      access: 'admin' }]),
  ]);
  const httpRes = await ctx.loadAccessCtx();
  assert.strictEqual(httpRes.failed, true);
  assert.strictEqual(httpRes.stage, '/api/access/me');
  assert(/HTTP 503/.test(httpRes.message) &&
    /права пользователя/.test(httpRes.message),
    'HTTP failure must name status+stage: ' + httpRes.message);
  const meCall = fallback.find(function (c) { return c.url === '/api/access/me'; });
  const chatsCall = fallback.find(function (c) { return c.url === '/api/access/chats'; });
  assert(meCall && meCall.options.timeoutMs === 7000,
    'fallback /api/access/me must be bounded');
  assert(chatsCall && chatsCall.options.timeoutMs === 7000,
    'fallback /api/access/chats must be bounded');

  // ── E. Retry starts fresh preflight and finishes boot ─────────────────────
  const chatDisplayCalls = [];
  ctx = makeCtx();
  ctx.authLocked = true;
  ctx.authError = 'старая ошибка';
  ctx.hasInitData = function () { return true; };
  ctx.lockAuth = function (text) { this.authLocked = true; this.authError = text; };
  ctx.loadConfig = function () { return Promise.resolve(); };
  ctx.loadKeyStatus = function () { return Promise.resolve(); };
  ctx._syncBgLayer = function () {};
  ctx.setTab = function () {};
  ctx._neuralStartGraphics = function () {};
  ctx._scheduleBootDeferred = function (fn) { fn(); };
  ctx.canViewTab = function () { return false; };
  ctx.hasPerm = function () { return true; };
  ctx.loadChats = function () {};
  ctx.loadChatDisplayInfo = function () {
    chatDisplayCalls.push(Date.now());
    return Promise.resolve();
  };
  ctx.api = async function (url) {
    throw new Error('retry success should consume preflight, not api(): ' + url);
  };

  const beforeCalls = fetchCalls.filter(function (c) {
    return c.url === '/api/me';
  }).length;
  fetchPlan = function (url, init) {
    if (url === '/api/me') {
      return jsonResponse(200, { telegram_id: 1, first_name: 'T' });
    }
    if (url === '/api/access/me') {
      return jsonResponse(200, { is_global_admin: false });
    }
    if (url === '/api/access/chats') {
      return jsonResponse(200, [{ chat_id: -1001, title: 'ЧАТ',
        is_active: true, access: 'admin' }]);
    }
    if (url === '/api/status/summary') return jsonResponse(200, {});
    if (url === '/api/access/chat_links') {
      throw new Error('chat_links must not be requested during retry boot');
    }
    return jsonResponse(200, {});
  };
  ctx.retryInitData();
  for (let i = 0; i < 60 && (!ctx.me || !ctx.accessChats.length); i++) {
    await tick(10);
  }
  assert(ctx.me && ctx.me.telegram_id === 1,
    'retry must re-run /api/me with fresh preflight');
  assert(ctx.accessChats.length === 1,
    'retry must apply fresh access context');
  assert(ctx.authLocked === false && ctx.authError === null,
    'successful retry must clear auth lock/error');
  assert.strictEqual(ctx.chatCtxReady, true);
  const afterCalls = fetchCalls.filter(function (c) {
    return c.url === '/api/me';
  }).length;
  assert.strictEqual(afterCalls, beforeCalls + 1,
    'retry must issue a new /api/me request instead of reusing failed one');
  assert(chatDisplayCalls.length >= 1,
    'secondary chat display enrichment should run after successful retry');

  // ── F. Watchdog reports stage and uses mounted retry hook ─────────────────
  const watchdogSrc = fs.readFileSync(
    path.join(ROOT, 'web', 'static', 'boot-watchdog.js'), 'utf8');
  let timerFn = null;
  let retryCalls = 0;
  const fallbackBox = {
    hidden: true, textContent: '', children: [],
    appendChild(el) { this.children.push(el); },
  };
  const splash = {
    classList: { add() {}, remove() {} },
    querySelector(sel) { return sel === '[data-boot-fallback]' ? fallbackBox : null; },
  };
  const wdDoc = {
    body: { classList: { contains() { return false; } } },
    querySelector(sel) { return sel === '[data-boot-loading]' ? splash : null; },
    createElement(tag) {
      return {
        tagName: String(tag).toUpperCase(),
        textContent: '', children: [],
        addEventListener(ev, fn) { if (ev === 'click') this._click = fn; },
        appendChild(el) { this.children.push(el); },
      };
    },
  };
  const wdWin = {
    __adminbotBootStage: { key: 'access', label: 'права и список чатов' },
    __adminbotBootRetry() { retryCalls += 1; },
    addEventListener() {},
    dispatchEvent() {},
  };
  const sandbox = {
    window: wdWin,
    document: wdDoc,
    Date: Date,
    CustomEvent: function (type) { this.type = type; },
    setTimeout(fn) { timerFn = fn; return 1; },
    clearTimeout() {},
  };
  vm.runInNewContext(watchdogSrc, sandbox);
  assert(typeof timerFn === 'function', 'watchdog deadline not armed');
  timerFn();
  assert(fallbackBox.hidden === false);
  const msgEl = fallbackBox.children.find(function (c) {
    return c.tagName === 'DIV';
  });
  assert(msgEl && /права и список чатов/.test(msgEl.textContent),
    'watchdog must name the concrete boot stage');
  const btn = fallbackBox.children.find(function (c) {
    return c.tagName === 'BUTTON';
  });
  assert(btn && typeof btn._click === 'function');
  btn._click();
  assert.strictEqual(retryCalls, 1,
    'watchdog retry must use mounted retry hook rather than reload');

  console.log('P0-ADMIN-BOOT-RESILIENCE-OK');
}

run().catch(function (err) {
  console.error(err && err.stack || err);
  process.exit(1);
});
