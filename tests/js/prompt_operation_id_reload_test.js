'use strict';
/* LP-COMBINED-F01-FIX-01: operation_id сохранения конфига уникален между
 * загрузками/перезагрузками страницы.
 *
 * Проверяется поведение реального web/app.js:
 *   1. после «перезагрузки» (повторная загрузка app.js с _opSeq=0) первое
 *      сохранение получает другой operation_id, а не прежний `op-1`;
 *   2. в пределах одной страницы последовательные операции тоже уникальны;
 *   3. явный operationId (retry/double-click одного действия) сохраняется
 *      без подмены — идемпотентность внутри действия не сломана;
 *   4. серверные форматы (op-/sticky-/mod-/modc-/modg-/del-) используют
 *      страничный nonce, а не голый счётчик.
 *
 * Запуск: node tests/js/prompt_operation_id_reload_test.js
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const ROOT = path.join(__dirname, '..', '..');
const APP_PATH = path.join(ROOT, 'web', 'app.js');
const APP_JS = fs.readFileSync(APP_PATH, 'utf8');

function installGlobals() {
  global.window = { location: { hash: '' }, addEventListener() {}, Telegram: null };
  global.document = {
    addEventListener() {},
    getElementById() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    createElement(tag) {
      return { tagName: tag, className: '', value: '', style: {},
               setAttribute() {}, focus() {}, select() {}, remove() {} };
    },
    body: { appendChild(el) { return el; }, removeChild(el) { return el; } },
    documentElement: { style: { setProperty() {} } },
    execCommand() { return true; },
  };
  Object.defineProperty(global, 'navigator', {
    configurable: true,
    value: { clipboard: { writeText: async function () {} } },
  });
  global.sessionStorage = {
    _s: {},
    getItem(k) { return this._s[k] || null; },
    setItem(k, v) { this._s[k] = String(v); },
    removeItem(k) { delete this._s[k]; },
  };
  global.localStorage = global.sessionStorage;
  global.history = { replaceState() {}, pushState() {} };
  global.Chart = function () {};
  global.fetch = async function () { throw new Error('no fetch in test'); };
}
installGlobals();

function loadAppFresh() {
  let captured = null;
  const registry = {};
  global.Vue = {
    createApp: function (opts) {
      captured = opts;
      return {
        component(name, def) { if (name && def) registry[name] = def; },
        directive() {}, provide() {}, use() {}, mount() {},
      };
    },
  };
  const resolved = require.resolve(APP_PATH);
  delete require.cache[resolved];
  require(APP_PATH);
  assert(captured && captured.methods, 'app.js должен вызвать Vue.createApp');
  return { methods: captured.methods, registry: registry };
}

function makeCtx() {
  const posts = [];
  const ctx = {
    _opSeq: 0,
    saving: new Set(),
    activeChatId: 42,
    configChatUpdatedAt: '2026-12-15T10:00:00Z',
    scopeEpoch: 1,
    stickyConflict: [],
    stickySyncPending: [],
    stickyFailed: [],
    stickyFailedKeys: [],
    _posts: posts,
    toast() {},
    notify() {},
    async loadConfig() {},
    _serializeValue(v) { return JSON.stringify(v); },
    async api(path, opts) {
      posts.push({ path: path, body: JSON.parse(opts.body) });
      return { updated: ['prompts.meme_joke'] };
    },
  };
  return ctx;
}

async function saveOnCtx(methods, ctx, value, opts) {
  const before = ctx._posts.length;
  await methods.persistItems.call(ctx, [
    { key: 'prompts.meme_joke', value: value, per_chat: false },
  ], opts || {});
  assert.strictEqual(ctx._posts.length, before + 1,
    'ожидался один POST /api/config');
  return ctx._posts[ctx._posts.length - 1].body.operation_id;
}

(async function main() {
  // Первая загрузка страницы: один экземпляр = один _opSeq.
  const firstLoad = loadAppFresh();
  const page1 = makeCtx();
  const firstOp = await saveOnCtx(firstLoad.methods, page1, 'v1');
  assert.ok(firstOp && typeof firstOp === 'string', 'operation_id задан');
  assert.ok(/^op-[a-z0-9]+-1$/.test(firstOp),
    'op-<nonce>-<seq>: ' + firstOp);
  const secondOp = await saveOnCtx(firstLoad.methods, page1, 'v2');
  assert.ok(/^op-[a-z0-9]+-2$/.test(secondOp),
    'вторая операция той же страницы: ' + secondOp);
  assert.notStrictEqual(secondOp, firstOp,
    'последовательные операции одной страницы уникальны');

  // Логика retry одного действия: явный operationId не переписывается.
  const explicit = 'op-retry-same-action';
  const explicitOp1 = await saveOnCtx(firstLoad.methods, page1, 'v3',
    { operationId: explicit });
  const explicitOp2 = await saveOnCtx(firstLoad.methods, page1, 'v3',
    { operationId: explicit });
  assert.strictEqual(explicitOp1, explicit);
  assert.strictEqual(explicitOp2, explicit,
    'повтор действия с тем же operationId остаётся идемпотентным');

  // Имитация перезагрузки страницы: _opSeq снова 0, но nonce новый.
  const secondLoad = loadAppFresh();
  const page2 = makeCtx();
  const reloadedOp = await saveOnCtx(secondLoad.methods, page2, 'v1');
  assert.notStrictEqual(reloadedOp, firstOp,
    'после reload первый operation_id не совпадает с прошлой загрузкой');
  assert.ok(/^op-[a-z0-9]+-1$/.test(reloadedOp),
    'после reload сохранён формат op-<nonce>-<seq>: ' + reloadedOp);

  // Fallback без crypto.randomUUID тоже даёт новый nonce при reload.
  const descriptor = Object.getOwnPropertyDescriptor(global, 'crypto');
  try {
    Object.defineProperty(global, 'crypto', {
      configurable: true,
      value: undefined,
      writable: true,
    });
    const fallbackLoad1 = loadAppFresh();
    const fbOp1 = await saveOnCtx(fallbackLoad1.methods, makeCtx(), 'a');
    const fallbackLoad2 = loadAppFresh();
    const fbOp2 = await saveOnCtx(fallbackLoad2.methods, makeCtx(), 'a');
    assert.notStrictEqual(fbOp1, fbOp2,
      'fallback nonce уникален между загрузками');
    assert.ok(/^op-[a-z0-9]+-1$/.test(fbOp1) &&
              /^op-[a-z0-9]+-1$/.test(fbOp2),
      'fallback сохраняет формат op-<nonce>-<seq>');
  } finally {
    if (descriptor) Object.defineProperty(global, 'crypto', descriptor);
    else delete global.crypto;
  }

  // Серверный 409 operation_id_conflict — не тихий успех: провал с явной
  // причиной, а не saved; конфликтная обработка CAS-409 не подменяется.
  {
    const conflictPosts = [];
    const conflictCtx = makeCtx();
    conflictCtx.api = async function (path, opts) {
      conflictPosts.push({ path: path, body: JSON.parse(opts.body) });
      const err = new Error('operation_id_conflict');
      err.status = 409;
      err.message = {
        code: 'operation_id_conflict',
        message: 'Изменения не сохранены: идентификатор операции уже '
          + 'использован с другим содержимым.',
        applied: [],
      };
      throw err;
    };
    const res = await firstLoad.methods.persistItems.call(conflictCtx, [
      { key: 'prompts.meme_joke', value: 'v2', per_chat: false },
    ]);
    assert.strictEqual(conflictPosts.length, 1);
    assert.deepStrictEqual(res.saved, [],
      '409 operation_id_conflict не объявляется сохранением');
    assert.strictEqual(res.failed.length, 1);
    assert.strictEqual(res.failed[0].reason, 'operation_id_conflict');
    assert.strictEqual(res.state, 'error');
    assert.strictEqual(conflictCtx.stickyConflict.length, 0,
      'это не CAS-конфликт версии — отдельная явная причина');
  }

  // Все call-sites operation_id используют страничный nonce.
  assert.strictEqual(
    /['"](?:op|sticky|mod|modc|modg|del)-['"]\s*\+\s*\(\+\+this\._opSeq\)/
      .test(APP_JS),
    false, 'не должно остаться голых op-<seq> без page nonce');
  ['sticky', 'modc', 'mod', 'modg', 'op', 'del'].forEach(function (prefix) {
    assert.ok(APP_JS.indexOf("makeOperationId('" + prefix + "'") >= 0,
      'prefix ' + prefix + ' использует makeOperationId');
  });

  console.log('OK prompt operation_id reload: all checks');
})().catch(function (err) {
  console.error(err && err.stack || err);
  process.exit(1);
});
