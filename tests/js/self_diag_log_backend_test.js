'use strict';
/* SELF-DIAG-01 SD1-D6-12 — UI «Обзор»: реальная identity лог-бэкенда
 * и GitHub code-check state показываются раздельно.
 *
 * Дефект: шаблон печатал `code_check.provider` как «лог-бэкенд: github»,
 * поэтому GitHub считался локальным log backend. Контракт: helper
 * `selfDiagLogBackendLabel` берёт только `log_backend` (systemd journal /
 * container/standalone stream-ledger; unavailable/unknown честно), helper
 * `selfDiagCodeCheckLabel` — только `code_check.provider` (GitHub или
 * локальный снимок); шаблон использует оба helper'а раздельно.
 *
 * Запуск: node tests/js/self_diag_log_backend_test.js
 */
const path = require('path');
const fs = require('fs');
const assert = require('assert');

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
global.window = {
  location: { hash: '', pathname: '/web/index.html', search: '' },
  addEventListener() {},
  matchMedia: () => ({ matches: false }),
  Telegram: null,
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  innerWidth: 390,
  innerHeight: 844,
  devicePixelRatio: 2,
};
global.document = {
  addEventListener() {},
  getElementById() { return null; },
  querySelector() { return null; },
  querySelectorAll() { return []; },
  createElement() {
    return { getContext: () => ({}), clientWidth: 320, clientHeight: 56,
             style: {}, classList: { add() {}, remove() {}, toggle() {} } };
  },
  documentElement: {
    style: { setProperty() {} },
    classList: {
      _s: {},
      toggle(name, on) { this._s[name] = !!on; },
      contains(name) { return !!this._s[name]; },
      add() {}, remove() {},
    },
  },
  body: { classList: { add() {}, remove() {}, toggle() {} }, style: {} },
};
global.localStorage = global.window.localStorage;
global.sessionStorage = global.window.sessionStorage;
global.history = { replaceState() {}, pushState() {} };
global.fetch = async function () { throw new Error('no fetch in test'); };

const ROOT = path.join(__dirname, '..', '..');
const INDEX = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const APP_JS = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');

require(path.join(ROOT, 'web', 'app.js'));
assert(captured, 'Vue.createApp не вызван — app.js не зарегистрировал приложение');
const methods = captured.methods || {};

assert.strictEqual(typeof methods.selfDiagLogBackendLabel, 'function',
  'methods.selfDiagLogBackendLabel отсутствует');
assert.strictEqual(typeof methods.selfDiagCodeCheckLabel, 'function',
  'methods.selfDiagCodeCheckLabel отсутствует');

const systemdCtx = { selfDiag: {
  log_backend: { available: true, kind: 'systemd',
                 backend: 'systemd_journal', unit: 'admin_bot.service',
                 source: 'systemd journal (unit=admin_bot.service)' },
  code_check: { provider: 'github', source_read_enabled: true,
                repo_origin: 'Henry-Case-dev/adminbot' },
} };
assert.strictEqual(
  methods.selfDiagLogBackendLabel.call(systemdCtx),
  'системный журнал systemd (admin_bot.service)');
assert.strictEqual(methods.selfDiagCodeCheckLabel.call(systemdCtx), 'GitHub');

const containerCtx = { selfDiag: {
  log_backend: { available: true, kind: 'container',
                 backend: 'container_stream_or_ledger', unit: '' },
  code_check: { provider: 'local_snapshot', source_read_enabled: false },
} };
assert.strictEqual(methods.selfDiagLogBackendLabel.call(containerCtx),
  'поток или журнал событий контейнера');
assert.strictEqual(methods.selfDiagCodeCheckLabel.call(containerCtx),
  'локальный снимок');

const standaloneCtx = { selfDiag: {
  log_backend: { available: true, kind: 'standalone',
                 backend: 'standalone_stream_or_ledger', unit: '' },
} };
assert.strictEqual(methods.selfDiagLogBackendLabel.call(standaloneCtx),
  'поток или журнал событий процесса');

// Честные unavailable/unknown/legacy: никогда не подставляем GitHub.
for (const bad of [
  { selfDiag: { code_check: { provider: 'github' } } },
  { selfDiag: { log_backend: { available: false, backend: 'unknown' },
                code_check: { provider: 'github' } } },
  { selfDiag: { log_backend: { available: true, backend: 'unknown' } } },
  {},
]) {
  const label = methods.selfDiagLogBackendLabel.call(bad);
  assert.strictEqual(label, 'неизвестно');
  assert.ok(label.toLowerCase().indexOf('github') < 0);
}
assert.strictEqual(methods.selfDiagCodeCheckLabel.call({}), 'неизвестно');
assert.strictEqual(methods.selfDiagCodeCheckLabel.call(
  { selfDiag: { code_check: { provider: 'other' } } }), 'неизвестно');

// Шаблон: раздельные маркеры и helper'ы; GitHub не подписан лог-бэкендом.
assert.ok(INDEX.indexOf('data-self-diagnosis-log-backend') >= 0);
assert.ok(INDEX.indexOf('data-self-diagnosis-code-check') >= 0);
assert.ok(INDEX.indexOf('selfDiagLogBackendLabel()') >= 0);
assert.ok(INDEX.indexOf('selfDiagCodeCheckLabel()') >= 0);
assert.ok(INDEX.indexOf('Проверка кода:') >= 0);
assert.ok(INDEX.indexOf('лог-бэкенд: {{ (selfDiag.code_check') < 0,
  'старое смешение code_check.provider с лог-бэкендом вернулось');
assert.ok(APP_JS.indexOf('selfDiagLogBackendLabel') >= 0);
assert.ok(APP_JS.indexOf('selfDiagCodeCheckLabel') >= 0);

console.log('SELF-DIAG-LOG-BACKEND-UI-OK');
