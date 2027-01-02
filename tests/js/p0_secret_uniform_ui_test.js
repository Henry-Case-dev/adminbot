'use strict';
/* P0 25.12.2026 (P0-3) — единый механизм секретов на всю админку.
 * Проверяет: атомарный batch-секрет через persistItems/applySecretWrite,
 * человеческие ошибки сохранения, обновление маски из secret_states,
 * проверку личного ключа чата, черновик YouTube-прокси без записи,
 * модульные advanced secret-поля и сброс устаревших проверок.
 * Запуск: node tests/js/p0_secret_uniform_ui_test.js (P0-SECRET-UNIFORM-OK)
 */
const path = require('path');
const fs = require('fs');
const assert = require('assert');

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
global.window = { location: { hash: '' }, addEventListener() {}, Telegram: null,
                  confirm: function () { return true; } };
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement() { return { style: {}, setAttribute() {}, remove() {}, focus() {} }; },
  body: { appendChild() {}, removeChild() {} },
};
Object.defineProperty(global, 'navigator', {
  configurable: true,
  value: { clipboard: { writeText: async function () {} } },
});
global.sessionStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
global.localStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(__dirname, '..', '..', 'web', 'app.js'));
assert(captured, 'Vue.createApp должен быть вызван');
const methods = captured.methods;
const computed = captured.computed;
const INDEX = fs.readFileSync(
  path.join(__dirname, '..', '..', 'web', 'index.html'), 'utf8');

(async function main() {
  // ── 1. Пустой/пробельный ввод не секрет-изменение; набор — атомарный ──
  {
    const delta = { key: 'keys.tavily_api_key', secret: true, per_chat: false };
    const ctx = {
      configItems: [delta],
      configSnapshot: { 'keys.tavily_api_key': { configured: true, last4: '9999' } },
      keyDrafts: { 'keys.tavily_api_key': '   ' },
      canEditConfig() { return true; },
      hasSecretMask: function (v) { return methods.hasSecretMask.call(this, v); },
    };
    assert.strictEqual(computed.dirtyKeyItems.call(ctx).length, 0,
      'пробельный черновик не считается новым секретом');
    ctx.keyDrafts['keys.tavily_api_key'] = 'tvly-new-key-1234';
    const dirty = computed.dirtyKeyItems.call(ctx);
    assert.strictEqual(dirty.length, 1);
    const wi = methods.secretWriteItem.call(ctx, dirty[0]);
    assert.deepStrictEqual(wi, { key: 'keys.tavily_api_key', per_chat: false,
                                 value: 'tvly-new-key-1234' });
  }

  // ── 2. batch сохранение: один POST, secret_states, очистка ввода ────────
  {
    const calls = [];
    const item = { key: 'keys.tavily_api_key', title: 'Tavily',
                   secret: true, per_chat: false,
                   value: { configured: true, last4: 'OLD4' } };
    const ctx = {
      configItems: [item],
      keyDrafts: { 'keys.tavily_api_key': 'tvly-new-key-1234' },
      configSnapshot: { 'keys.tavily_api_key': JSON.stringify(item.value) },
      secretSaveErrors: {},
      stickyFailed: [], stickyFailedKeys: [], stickyConflict: [],
      stickySaving: false, stickySyncPending: [],
      dirtyItems: [], dirtyKeyItems: [item],
      saving: new Set(), _opSeq: 0,
      _scopeGuard: function () { return true; },
      _serializeValue: methods._serializeValue,
      _findConfigItem: methods._findConfigItem,
      onKeyDraft: methods.onKeyDraft,
      secretWriteItem: methods.secretWriteItem,
      applySecretWrite: methods.applySecretWrite,
      persistItems: methods.persistItems,
      _snapshotConfig() { this.snapshotCalls = (this.snapshotCalls || 0) + 1; },
      toast(m, k) { this.toasts = (this.toasts || []).concat([[m, k]]); },
      api: async function (url, opts) {
        calls.push({ url: url, opts: opts });
        return { secret_states: { 'keys.tavily_api_key':
                   { configured: true, last4: '1234' } } };
      },
    };
    const before = JSON.stringify(item.value);
    await methods.saveModalEdits.call(ctx);
    assert.strictEqual(calls.length, 1, 'секрет и параметры — один POST');
    const body = JSON.parse(calls[0].opts.body);
    assert.strictEqual(calls[0].url, '/api/config');
    assert.strictEqual(calls[0].opts.global, true, 'ключ уходит в своей глобальной области');
    assert.strictEqual(body.items[0].value, 'tvly-new-key-1234', 'сырой ключ только в теле запроса');
    assert.ok(calls[0].opts.body.indexOf('tavily') >= 0);
    assert.strictEqual(String(calls[0].url).indexOf('tvly-new-key-1234'), -1,
      'ключ не попадает в URL');
    assert.strictEqual(item.value.configured, true);
    assert.strictEqual(item.value.last4, '1234', 'маска обновлена из secret_states');
    assert.strictEqual(ctx.keyDrafts['keys.tavily_api_key'], '',
      'открытый ввод очищен после сохранения');
    assert.strictEqual(ctx.secretSaveErrors['keys.tavily_api_key'], undefined);
    assert.notStrictEqual(before, JSON.stringify(item.value));
  }

  // ── 3. ошибка сохранения: человеческий текст, ввод сохранён ─────────────
  {
    const item = { key: 'keys.tavily_api_key', title: 'Tavily',
                   secret: true, per_chat: false,
                   value: { configured: true, last4: 'OLD4' } };
    const ctx1 = {
      configItems: [item], keyDrafts: { 'keys.tavily_api_key': 'tvly-bad' },
      secretSaveErrors: {}, saving: new Set(), _opSeq: 0,
      onKeyDraft: methods.onKeyDraft,
    };
    methods.applySecretWrite.call(ctx1,
      [{ key: 'keys.tavily_api_key', value: 'tvly-bad' }],
      { saved: [], failed: [{ key: 'keys.tavily_api_key', reason: 'conflict' }] });
    assert.ok(/изменились в другом месте/.test(
      ctx1.secretSaveErrors['keys.tavily_api_key']),
      'конфликт показан человеческим текстом, не кодом');
    assert.strictEqual(ctx1.keyDrafts['keys.tavily_api_key'], 'tvly-bad',
      'несохранённый ввод не потерян');
    // При вводе ошибка поля снимается.
    methods.onKeyDraft.call(ctx1, item, 'tvly-next');
    assert.strictEqual(ctx1.secretSaveErrors['keys.tavily_api_key'], undefined);
    // Сырой технический код не показывается пользователю.
    const ctx2 = { keyDrafts: {}, secretSaveErrors: {},
                   onKeyDraft: methods.onKeyDraft };
    methods.applySecretWrite.call(ctx2,
      [{ key: 'keys.x', value: 'v' }],
      { saved: [], failed: [{ key: 'keys.x', reason: 'internal_code' }] });
    assert.ok(!/internal_code/.test(ctx2.secretSaveErrors['keys.x']),
      'технический код скрыт от пользователя');
  }

  // ── 4. YouTube proxy: черновик проверяется без записи и без кэша ─────────
  {
    const calls = [];
    const ctx = {
      scopeEpoch: 1,
      ytProxyHealthBusy: false, ytProxyError: '', ytProxyHealth: null,
      configItems: [
        { key: 'limits.youtube_transcript_proxy_domain', group: 'limits_youtube_proxy',
          value: 'old.example' },
        { key: 'keys.youtube_transcript_proxy_password', group: 'keys_youtube',
          secret: true, per_chat: false },
      ],
      _youtubeInputs: [],
      toast() {},
      api: async function (url, opts) {
        calls.push({ url: url, opts: opts });
        return { status: 'ok', configured: true, draft: true };
      },
    };
    ctx.dirtyKeyItems = [{ key: 'keys.youtube_transcript_proxy_password',
                           group: 'keys_youtube' }];
    ctx.keyDrafts = { 'keys.youtube_transcript_proxy_password': ' new-pass ' };
    ctx.dirtyItems = [{ key: 'limits.youtube_transcript_proxy_domain',
                        group: 'limits_youtube_proxy', value: 'new.example' }];
    const draft = computed.youtubeDraft.call(ctx);
    ctx.youtubeDraft = draft;
    assert.deepStrictEqual(draft, {
      'keys.youtube_transcript_proxy_password': 'new-pass',
      'limits.youtube_transcript_proxy_domain': 'new.example',
    });
    await methods.runYoutubeProxyTest.call(ctx);
    assert.strictEqual(calls.length, 1);
    assert.strictEqual(calls[0].opts.body,
      JSON.stringify(draft), 'проверка шлёт видимый черновик');
    assert.strictEqual(calls[0].opts.global, true);
    assert.strictEqual(calls[0].opts.method, 'POST');
    assert.ok(!/new-pass/.test(calls[0].url), 'секрет не в URL');
    assert.ok(ctx.ytProxyHealth && ctx.ytProxyHealth.configured === true);
    // Ошибка сохранения/проверки не оставляет ложный успех.
    ctx.ytProxyHealth = null;
    ctx.api = async function () { const e = new Error('bad request'); e.status = 422; throw e; };
    await methods.runYoutubeProxyTest.call(ctx);
    assert.strictEqual(ctx.ytProxyHealth, null);
    assert.ok(ctx.ytProxyError && /bad request/.test(ctx.ytProxyError),
      'ошибка проверки показана в форме');
  }

  // ── 5. Личный ключ чата: проверка черновика и статус ────────────────────
  {
    const calls = [];
    const ctx = {
      ownKeyDraft: 'sk-chat-new', ownKeySaving: false, ownKeyTesting: false,
      ownKeyProbe: null, ownKeyError: '', activeChatId: -77, scopeEpoch: 1,
      toast() {},
      _scopeGuard: function () { return true; },
      api: async function (url, opts) {
        calls.push({ url: url, opts: opts });
        return { ok: true, status: 'ok', checked_at: '2026-12-25T10:00:00Z', latency_ms: 12 };
      },
    };
    await methods.testOwnKey.call(ctx);
    assert.strictEqual(calls[0].url, '/api/config/keys/own/test');
    assert.strictEqual(calls[0].opts.method, 'POST');
    assert.strictEqual(JSON.parse(calls[0].opts.body).value, 'sk-chat-new');
    assert.strictEqual(ctx.ownKeyProbe.ok, true);
    // Сохранение очищает ввод, пробу и показывает состояние без перезагрузки.
    ctx.api = async function (url, opts) {
      calls.push({ url: url, opts: opts });
      return { configured: true, last4: '1234' };
    };
    ctx.loadKeyStatus = async function () {
      this.keyStatusOwn = { own: { 'keys.llm_api_key':
        { configured: true, last4: '1234' } } };
    };
    await methods.saveOwnKey.call(ctx);
    assert.strictEqual(ctx.ownKeyDraft, '');
    assert.strictEqual(ctx.ownKeyProbe, null);
    assert.strictEqual(
      computed.byokSecret.call(ctx).configured, true,
      'сохранённый ключ отображается маской');
    // Неверный ключ из формы (сохранённый секрет) не отправляется как ключ.
    ctx.ownKeyDraft = '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u20221234';
    ctx.api = async function () { throw new Error('must not send mask'); };
    await methods.testOwnKey.call(ctx);
    assert.ok(/маск/i.test(ctx.ownKeyError), 'маска не уходит в проверку');
  }

  // ── 6. Статика: все формы модулей/секретов используют secret-field ───────
  {
    assert.ok(INDEX.indexOf('data-module-master-note') >= 0);
    // advanced-ветка модульного редактора не рисует секрет как обычный input
    const moduleAdvanced = INDEX.slice(
      INDEX.indexOf('v-for="item in advancedItems(grp)" :key="\'a-\' + item.key"'),
      INDEX.indexOf('QRNG P4 (F1 review): в legacy-модалке'));
    assert.ok(moduleAdvanced.indexOf('v-else-if="item.secret"') >= 0 &&
              moduleAdvanced.indexOf('<secret-field') >= 0,
      'секрет в advanced-настройках модуля идёт через secret-field');
    assert.ok(!/v-model="item\.value"[^>]*secret/.test(INDEX));
    assert.ok(INDEX.indexOf('@update:draft="onKeyDraft(item, $event)"') >= 0);
  }

  console.log('P0-SECRET-UNIFORM-OK');
  process.exit(0);
})().catch(function (e) {
  console.error(e && e.stack || e);
  process.exit(1);
});
