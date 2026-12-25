'use strict';
/* P0 25.12.2026 — единое поле ключа, атомарное сохранение, проверка
 * черновика и достоверный runtime-статус «Работает резерв».
 * Запуск: node tests/js/p0_model_keys_ui_test.js (P0-UI-OK)
 */
const path = require('path');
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
const comp = global.__components && global.__components['secret-field'];
assert(comp, 'secret-field должен быть зарегистрирован');

(async function main() {
  // ── 1. Единое поле API-ключа: маска внутри поля, глаз только для нового ──
  {
    const c = comp.computed;
    const configured = {
      configured: true, last4: '349c', draft: '', disabled: false,
      placeholder: 'Введите API-ключ', reveal: false,
    };
    configured.maskText = c.maskText.call(configured);
    configured.hasNewValue = c.hasNewValue.call(configured);
    assert.strictEqual(configured.maskText, '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022' + '349c');
    assert.strictEqual(c.displayValue.call(configured), configured.maskText,
      'сохранённый ключ показан маской внутри поля');
    assert.strictEqual(c.hasNewValue.call(configured), false);
    assert.strictEqual(c.inputType.call(configured), 'text',
      'маска не является секретом и не скрывается паролем');
    assert.strictEqual(c.canReveal.call(configured), false,
      'глаз для сохранённого секрета запрещён');

    // Пустой ключ → подсказка, пустое значение.
    const empty = {
      configured: false, last4: '', draft: '', disabled: false,
      placeholder: 'Введите API-ключ', reveal: false,
    };
    empty.maskText = c.maskText.call(empty);
    assert.strictEqual(c.displayValue.call(empty), '');
    assert.strictEqual(c.effectivePlaceholder.call(empty), 'Введите API-ключ');
    assert.strictEqual(c.hasNewValue.call(empty), false);

    // Новый ввод → скрыт (password), можно показать глазом только его.
    const typed = {
      configured: true, last4: '349c', draft: 'sk-new',
      disabled: false, reveal: false,
    };
    typed.maskText = c.maskText.call(typed);
    typed.hasNewValue = c.hasNewValue.call(typed);
    assert.strictEqual(c.displayValue.call(typed), 'sk-new');
    assert.strictEqual(c.hasNewValue.call(typed), true);
    assert.strictEqual(c.inputType.call(typed), 'password');
    assert.strictEqual(c.canReveal.call(typed), true);
    const cleared = { configured: true, draft: '', last4: '349c' };
    cleared.maskText = c.maskText.call(cleared);
    cleared.hasNewValue = c.hasNewValue.call(cleared);
    assert.strictEqual(c.displayValue.call(cleared), cleared.maskText,
      'очистка нового ввода возвращает маску сохранённого ключа');
  }

  // ── 2. Ввод заменяет маску, композит не уходит как ключ ─────────────────
  {
    const emitted = [];
    const ctx = Object.assign({}, comp.computed, {
      configured: true, last4: '349c', draft: '', reveal: true,
      $emit: function (ev, v) { emitted.push(v); },
    });
    Object.defineProperty(ctx, 'maskText', {
      get: function () { return comp.computed.maskText.call(this); },
    });
    Object.defineProperty(ctx, 'hasNewValue', {
      get: function () { return comp.computed.hasNewValue.call(this); },
    });
    const mask = ctx.maskText;
    comp.methods.onInput.call(ctx, { target: { value: mask } });
    assert.strictEqual(emitted.pop(), '', 'чистая маска не становится ключом');
    comp.methods.onInput.call(ctx, { target: { value: mask + 'typed' } });
    assert.strictEqual(emitted.pop(), 'typed', 'композит маски очищается');
    // D1: курсор внутри маски + ввод заменяет маску целиком, без пуль и
    // хвоста, сохраняя регистр введённого ключа.
    const insideRaw = mask.slice(0, 4) + 'sk-INSIDE-1234'
      + mask.slice(4);
    comp.methods.onInput.call(ctx, { target: { value: insideRaw } });
    assert.strictEqual(emitted.pop(), 'sk-INSIDE-1234',
      'ввод внутри маски даёт только введённый ключ (регистр сохранён)');
    comp.methods.onInput.call(ctx, { target: { value: '\u2022'.repeat(8) } });
    assert.strictEqual(emitted.pop(), '', 'только пули — не ключ');
    ctx.reveal = true;
    comp.methods.onInput.call(ctx, { target: { value: 'sk-brand-new' } });
    assert.strictEqual(emitted.pop(), 'sk-brand-new');
    assert.strictEqual(ctx.reveal, true, 'reveal сохраняется для нового ввода');
    comp.methods.onInput.call(ctx, { target: { value: '' } });
    assert.strictEqual(emitted.pop(), '');
    assert.strictEqual(ctx.reveal, false, 'очистка сбрасывает reveal');
  }

  // ── 3. Атомарное сохранение: адрес+модель+ключ в одном пакете ───────────
  {
    const persistCalls = [];
    const apiCalls = [];
    const ctx = Object.assign({}, methods, {
      blockDrafts: {
        'models.llm_base_url': 'https://new.example/v1',
        'models.llm_model_name': 'new-model',
        'keys.llm_api_key': 'sk-new-value',
      },
      blockSaving: {},
      blockSaveError: {},
      blockFieldErrors: {},
      configItems: [
        { key: 'models.llm_base_url', per_chat: false },
        { key: 'models.llm_model_name', per_chat: false },
        { key: 'keys.llm_api_key', secret: true, per_chat: false },
      ],
      toast: function () {},
      async api(url, opts) { apiCalls.push(url); return {}; },
      async persistItems(items) {
        persistCalls.push(items);
        return { saved: items.map(function (i) { return i.key; }),
                 failed: [], skipped: [], state: 'saved' };
      },
      loadConfig: function () {},
    });
    const block = { id: 'direct_main', title: 'Основная модель', fields: [
      { key: 'models.llm_base_url', role: 'base_url' },
      { key: 'models.llm_model_name', role: 'model' },
      { key: 'keys.llm_api_key', role: 'api_key', secret: true },
    ] };
    await methods.saveBlock.call(ctx, block);
    assert.strictEqual(apiCalls.length, 0,
      'сохранение блока идёт единым persistItems, без отдельных запросов');
    assert.strictEqual(persistCalls.length, 1, 'ровно один атомарный пакет');
    const byKey = {};
    persistCalls[0].forEach(function (i) { byKey[i.key] = i.value; });
    assert.strictEqual(byKey['models.llm_base_url'], 'https://new.example/v1');
    assert.strictEqual(byKey['models.llm_model_name'], 'new-model');
    assert.strictEqual(byKey['keys.llm_api_key'], 'sk-new-value');
    assert.strictEqual(ctx.blockDrafts['keys.llm_api_key'], undefined,
      'после успеха новый секрет очищен из состояния формы');
  }

  // ── 4. Пустой ввод сохраняет ключ; маска не уходит как секрет ───────────
  {
    const persistCalls = [];
    const ctx = Object.assign({}, methods, {
      blockDrafts: { 'models.llm_model_name': 'changed-model',
                     'keys.llm_api_key': '' },
      blockSaving: {}, blockSaveError: {}, blockFieldErrors: {},
      configItems: [
        { key: 'models.llm_model_name', per_chat: false },
        { key: 'keys.llm_api_key', secret: true, per_chat: false,
          value: { configured: true, last4: '349c' } },
      ],
      toast: function () {},
      async persistItems(items) {
        persistCalls.push(items);
        return { saved: items.map(function (i) { return i.key; }),
                 failed: [], skipped: [], state: 'saved' };
      },
      loadConfig: function () {},
    });
    const block = { id: 'direct_main', title: 'Основная', fields: [
      { key: 'models.llm_model_name', role: 'model' },
      { key: 'keys.llm_api_key', role: 'api_key', secret: true },
    ] };
    await methods.saveBlock.call(ctx, block);
    assert.strictEqual(persistCalls.length, 1);
    assert.strictEqual(persistCalls[0].some(function (i) {
      return i.key === 'keys.llm_api_key';
    }), false, 'пустой ввод при сохранённом ключе не меняет ключ');

    let maskPersistCalls = 0;
    let maskApiCalls = 0;
    const maskCtx = Object.assign({}, methods, {
      blockDrafts: { 'keys.llm_api_key':
        '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022' + '349c' },
      blockSaving: {}, blockSaveError: {}, blockFieldErrors: {},
      configItems: [{ key: 'keys.llm_api_key', secret: true,
                      per_chat: false }],
      toast: function () {},
      async api() { maskApiCalls++; return {}; },
      async persistItems() { maskPersistCalls++; return {}; },
      loadConfig: function () {},
    });
    await methods.saveBlock.call(maskCtx, {
      id: 'direct_main', title: 'Основная',
      fields: [{ key: 'keys.llm_api_key', role: 'api_key', secret: true }],
    });
    assert.strictEqual(maskPersistCalls, 0,
      'маска не уходит в persistItems');
    assert.strictEqual(maskApiCalls, 0,
      'маска не уходит ни в один API-вызов');

    let emptyPersistCalls = 0;
    let emptyApiCalls = 0;
    const emptySecretCtx = Object.assign({}, methods, {
      blockDrafts: { 'keys.llm_api_key': '' },
      blockSaving: {}, blockSaveError: {}, blockFieldErrors: {},
      configItems: [{ key: 'keys.llm_api_key', secret: true,
                      per_chat: false,
                      value: { configured: true, last4: '349c' } }],
      toast: function () {},
      async api() { emptyApiCalls++; return {}; },
      async persistItems() { emptyPersistCalls++; return {}; },
      loadConfig: function () {},
    });
    await methods.saveBlock.call(emptySecretCtx, {
      id: 'direct_main', title: 'Основная',
      fields: [{ key: 'keys.llm_api_key', role: 'api_key', secret: true }],
    });
    assert.strictEqual(emptyPersistCalls, 0,
      'пустой секретный черновик не создаёт «Нет изменений»-запрос');
    assert.strictEqual(emptyApiCalls, 0,
      'пустой секретный черновик не вызывает API');
  }

  // ── 5. Runtime «Работает резерв» в карточках и статусе ──────────────────
  {
    const runtime = {
      active: 'reserve', active_reserve: true,
      model: 'reserve-model', provider: 'reserve.example',
      primary_model: 'main-model', primary_provider: 'main.example',
      reserve_model: 'reserve-model', reserve_provider: 'reserve.example',
      reason_category: 'rate_limit',
      reason_message: 'Превышен лимит запросов. Повторите попытку через 30 секунд.',
      at: 1700000000,
    };
    const ctx = Object.assign({}, methods, {
      runtimeRouting: runtime,
      blockDrafts: {}, blockResults: {}, blockTestMeta: {}, blockTesting: {},
      configItems: [
        { key: 'models.llm_base_url', value: 'https://main.example/v1' },
        { key: 'models.llm_model_name', value: 'main-model' },
        { key: 'models.llm_fallback_base_url',
          value: 'https://reserve.example/v1' },
        { key: 'models.llm_fallback_model', value: 'reserve-model' },
      ],
    });
    const primaryBlock = {
      id: 'direct_main', title: 'Основная модель',
      fields: [{ key: 'models.llm_base_url', role: 'base_url' },
               { key: 'models.llm_model_name', role: 'model' }],
    };
    const reserveBlock = {
      id: 'direct_fallback', title: 'Резервная модель',
      fields: [{ key: 'models.llm_fallback_base_url', role: 'base_url' },
               { key: 'models.llm_fallback_model', role: 'model' }],
    };
    const pst = methods.providerBlockState.call(ctx, primaryBlock);
    assert.strictEqual(pst.text, 'Превышен лимит');
    assert.ok(pst.detail.indexOf('Превышен лимит') >= 0);
    const rst = methods.providerBlockState.call(ctx, reserveBlock);
    assert.strictEqual(rst.text, 'Работает резерв');
    assert.strictEqual(rst.cls, 'badge-warn');
    assert.ok(rst.detail.indexOf('reserve-model') >= 0);
    assert.ok(rst.detail.indexOf('30 секунд') >= 0);
    assert.strictEqual(methods.modelRoleCheckStatus.call(ctx, 'answers').text,
      'Работает резерв');
    assert.ok(methods.runtimeReserveLine.call(ctx)
      .indexOf('Работает резерв: reserve-model (reserve.example)') >= 0);

    // Status strip row (§7 «раздел статуса»).
    const statusCtx = Object.assign({}, methods, {
      statusData: { llm: [], llm_runtime: runtime },
      runtimeRouting: runtime,
      randomSource: { ready: false },
      healthLabel: function () { return 'OK'; },
    });
    const rows = methods.statusKeyStripRows.call(statusCtx);
    assert.ok(rows.some(function (r) {
      return r.label === 'Работает резерв'
        && r.text.indexOf('reserve-model') >= 0;
    }), 'статус «Работает резерв» виден в разделе статуса');

    // Основная восстановилась — статус возвращается к обычной проверке.
    ctx.runtimeRouting = { active: 'primary', active_reserve: false };
    assert.strictEqual(methods.providerBlockState.call(ctx, primaryBlock).text,
      'Не проверено');
    assert.strictEqual(methods.providerBlockState.call(ctx, reserveBlock).text,
      'Не проверено');
  }

  // ── 6. Инвалидация успешной проверки при смене черновика ────────────────
  {
    const ctx = Object.assign({}, methods, {
      runtimeRouting: null,
      blockDrafts: {},
      blockResults: { direct_main: { ok: true, text: 'OK', category: '' } },
      blockTestMeta: { direct_main: { at: 1000, ok: true } },
      blockTesting: {},
      configItems: [
        { key: 'models.llm_base_url', value: 'https://a.example/v1' },
        { key: 'models.llm_model_name', value: 'm1' },
      ],
    });
    const block = {
      id: 'direct_main', title: 'Основная',
      fields: [{ key: 'models.llm_base_url' }, { key: 'models.llm_model_name' }],
    };
    // result without fingerprint is treated as fresh only while unchanged;
    // record a matching fingerprint then change the draft.
    const fp = methods.blockDraftFingerprint.call(ctx, block);
    ctx.blockResults.direct_main.fingerprint = fp;
    assert.strictEqual(methods.providerBlockState.call(ctx, block).text,
      'Доступна');
    ctx.blockDrafts['models.llm_model_name'] = 'm2';
    assert.strictEqual(methods.providerBlockState.call(ctx, block).text,
      'Данные устарели');

    // P0 §7: смена нового ключа тоже инвалидирует проверку, но сам секрет
    // не хранится в отпечатке/состоянии формы.
    const secretBlock = {
      id: 'direct_main', title: 'Основная',
      fields: [{ key: 'keys.llm_api_key', secret: true }],
    };
    const secretCtx = Object.assign({}, methods, {
      blockDrafts: { 'keys.llm_api_key': 'very-secret-ABCD' },
      configItems: [{ key: 'keys.llm_api_key', secret: true,
                      value: { configured: true, last4: 'OLD1' } }],
    });
    const sfp = methods.blockDraftFingerprint.call(secretCtx, secretBlock);
    assert.strictEqual(sfp.indexOf('very-secret-ABCD'), -1,
      'отпечаток не хранит raw-секрет');
    secretCtx.blockDrafts['keys.llm_api_key'] = 'very-secret-WXYZ';
    const sfp2 = methods.blockDraftFingerprint.call(secretCtx, secretBlock);
    assert.notStrictEqual(sfp, sfp2,
      'изменение нового ключа меняет отпечаток проверки');
  }

  // ── 7. Проверка сохранённого состояния в заголовке роли после сохранения ─
  {
    const mainBlock = {
      id: 'direct_main', title: 'Основная',
      fields: [{ key: 'models.llm_base_url', role: 'base_url' },
               { key: 'models.llm_model_name', role: 'model' }],
    };
    const fbBlock = {
      id: 'direct_fallback', title: 'Запасная',
      fields: [{ key: 'models.llm_fallback_base_url', role: 'base_url' },
               { key: 'models.llm_fallback_model', role: 'model' }],
    };
    const host = { id: 'direct', title: 'Ответы', subBlocks: [mainBlock, fbBlock] };
    const ctx = Object.assign({}, methods, {
      runtimeRouting: null,
      blockDrafts: {},
      blockResults: { direct_main: { ok: true, text: 'OK 200', latency_ms: 12,
                                     category: '' } },
      blockTestMeta: { direct_main: { at: 2000, ok: true, text: 'OK 200' } },
      blockTesting: {},
      providerBlocks: [host],
      configItems: [
        { key: 'models.llm_base_url', value: 'https://main.example/v1' },
        { key: 'models.llm_model_name', value: 'main-model' },
        { key: 'models.llm_fallback_base_url', value: 'https://fb.example/v1' },
        { key: 'models.llm_fallback_model', value: 'fb-model' },
      ],
    });
    const fpMain = methods.blockDraftFingerprint.call(ctx, mainBlock);
    ctx.blockTestMeta.direct_main.fingerprint = fpMain;
    ctx.blockResults.direct_main.fingerprint = fpMain;
    assert.strictEqual(methods.providerBlockState.call(ctx, host).text,
      'Доступна',
      'заголовок роли не становится «Данные устарели» после сохранения');
    assert.strictEqual(methods.modelRoleCheckStatus.call(ctx, 'answers').text,
      'Доступна');
    ctx.blockDrafts['models.llm_model_name'] = 'changed-model';
    assert.strictEqual(methods.providerBlockState.call(ctx, host).text,
      'Данные устарели');
    assert.strictEqual(methods.modelRoleCheckStatus.call(ctx, 'answers').text,
      'Данные устарели');
  }

  // ── 8. Выбор модели из списка провайдера с поиском (только по кнопке) ───
  {
    const mp = global.__components && global.__components['model-picker'];
    assert(mp, 'model-picker должен быть зарегистрирован');
    const calls = [];
    const emitted = [];
    const ctx = Object.assign({}, mp.methods, {
      baseUrl: 'https://api.example/v1', apiKey: 'sk-draft-key',
      block: 'connection:draft', provider: 'custom', purpose: 'chat',
      disabled: false, open: false, loading: false, loaded: false,
      models: [], filter: '', errorMessage: '',
      root: { api: async function (url, opts) {
        calls.push({ url: url, opts: opts });
        return { ok: true, models: ['deepseek-chat', 'gpt-4o', 'Qwen/Qwen2'] };
      } },
      $emit: function (ev, val) { emitted.push([ev, val]); },
      $nextTick: function (fn) { fn(); },
    });
    Object.defineProperty(ctx, 'filteredModels', {
      get: function () { return mp.computed.filteredModels.call(this); },
    });
    mp.methods.toggle.call(ctx);
    await new Promise(function (r) { setImmediate(r); });
    assert.strictEqual(calls.length, 1, 'список грузится только по нажатию');
    assert.strictEqual(calls[0].url, '/api/llm/models');
    const body = JSON.parse(calls[0].opts.body);
    assert.strictEqual(body.base_url, 'https://api.example/v1');
    assert.strictEqual(body.api_key, 'sk-draft-key');
    assert.strictEqual(body.draft, true);
    assert.strictEqual(calls[0].url.indexOf('sk-draft-key'), -1,
      'ключ не передаётся в URL');
    assert.strictEqual(ctx.models.length, 3);
    ctx.filter = 'DEEP';
    assert.deepStrictEqual(Array.prototype.slice.call(ctx.filteredModels),
      ['deepseek-chat']);
    ctx.filter = 'qwen';
    assert.deepStrictEqual(Array.prototype.slice.call(ctx.filteredModels),
      ['Qwen/Qwen2']);
    mp.methods.pick.call(ctx, 'gpt-4o');
    assert.deepStrictEqual(emitted[emitted.length - 1], ['pick', 'gpt-4o']);
    assert.strictEqual(ctx.open, false);

    const noBase = Object.assign({}, mp.methods, {
      baseUrl: '', apiKey: '', block: '', provider: '', purpose: 'chat',
      loading: false, loaded: false, open: false, models: [],
      filter: '', errorMessage: '',
      root: { api: async function () { throw new Error('no network'); } },
      $emit: function () {}, $nextTick: function (fn) { fn(); },
    });
    await mp.methods.loadModels.call(noBase);
    assert.strictEqual(noBase.errorMessage, 'Сначала укажите адрес сервера.');
  }

  // ── 9. Статус подключения инвалидируется при изменении черновика ───────
  {
    const conn = { id: 'c1', name: 'Свой провайдер', provider: 'custom',
      base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
      has_key: true, key_last4: '1234' };
    const savedFp = JSON.stringify({ name: conn.name,
      provider: conn.provider, base_url: conn.base_url, model: conn.model,
      purpose: conn.purpose, api_key: '' });
    const ctx = Object.assign({}, methods, {
      blockResults: { 'connection:c1': { ok: true, text: 'OK 200',
        fingerprint: savedFp } },
      blockTestMeta: { 'connection:c1': { ok: true, text: 'OK 200',
        fingerprint: savedFp } },
    });
    assert.strictEqual(methods.connectionRowStatus.call(ctx, conn).text,
      'Доступна');
    const draftCtxx = Object.assign({}, methods, {
      connectionDraft: { name: conn.name, provider: conn.provider,
        base_url: conn.base_url, model: conn.model, purpose: conn.purpose,
        api_key: 'sk-new' },
      connectionEditingId: 'c1', connectionTesting: false,
      connectionSaving: false, connectionFieldErrors: {}, connectionError: '',
      blockResults: {}, blockTestMeta: {},
      api: async function () {
        return { ok: true, http_status: 200, latency_ms: 12,
                 error_category: '', checked_at: '2026-12-25T07:00:00Z' };
      },
    });
    await methods.testConnectionDraft.call(draftCtxx);
    assert.strictEqual(
      draftCtxx.blockResults['connection:c1'].fingerprint,
      draftCtxx.connectionTestFingerprint,
      'результат проверки подключения привязан к отпечатку черновика');
    assert.strictEqual(
      draftCtxx.blockTestMeta['connection:c1'].fingerprint,
      draftCtxx.connectionTestFingerprint);
    ctx.blockResults = draftCtxx.blockResults;
    ctx.blockTestMeta = draftCtxx.blockTestMeta;
    assert.strictEqual(methods.connectionRowStatus.call(ctx, conn).text,
      'Данные устарели',
      'несохранённый ключ/адрес не превращают сохранённую строку в «Доступна»');
  }

  // ── 10. D5: dirty/Save по фактическому diff с сохранённым ───────────────
  {
    const block = {
      id: 'direct_main', title: 'Основная',
      fields: [
        { key: 'models.llm_model_name', role: 'model' },
        { key: 'keys.llm_api_key', role: 'api_key', secret: true },
      ],
    };
    const ctx = Object.assign({}, methods, {
      blockDrafts: {
        'models.llm_model_name': 'local-model',
        'keys.llm_api_key': '',
      },
      configItems: [
        { key: 'models.llm_model_name', value: 'local-model' },
        { key: 'keys.llm_api_key', secret: true,
          value: { configured: true, last4: '1111' } },
      ],
    });
    assert.strictEqual(methods.blockHasDraft.call(ctx, block), false,
      'возврат модели к сохранённой и пустой секрет = нет изменений');
    ctx.blockDrafts['keys.llm_api_key'] = '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022' + '1111';
    assert.strictEqual(methods.blockHasDraft.call(ctx, block), false,
      'маска в черновике = нет изменений');
    ctx.blockDrafts['models.llm_model_name'] = 'other-model';
    assert.strictEqual(methods.blockHasDraft.call(ctx, block), true,
      'реально изменённое значение = есть изменения');
    ctx.blockDrafts['models.llm_model_name'] = 'local-model';
    ctx.blockDrafts['keys.llm_api_key'] = 'sk-new-value';
    assert.strictEqual(methods.blockHasDraft.call(ctx, block), true,
      'новый непустой ключ = есть изменения');
  }

  // ── 11. D2: post-save перенос результата только для того же черновика ────
  {
    const block = {
      id: 'direct_main', title: 'Основная',
      fields: [{ key: 'models.llm_model_name', role: 'model' },
               { key: 'models.llm_base_url', role: 'base_url' }],
    };
    const ctx = Object.assign({}, methods, {
      runtimeRouting: null, blockDrafts: {}, blockTesting: {},
      blockResults: { direct_main: { ok: true, text: 'OK', category: '' } },
      blockTestMeta: { direct_main: { at: 10, ok: true, text: 'OK' } },
      configItems: [
        { key: 'models.llm_model_name', value: 'm1' },
        { key: 'models.llm_base_url', value: 'https://a.example/v1' },
      ],
    });
    const fp = methods.blockDraftFingerprint.call(ctx, block);
    ctx.blockResults.direct_main.fingerprint = fp;
    ctx.blockTestMeta.direct_main.fingerprint = fp;
    const pre = methods._blockCheckPreSaveState.call(ctx, block);
    assert.strictEqual(pre.direct_main.verified, true);
    methods._rebaseBlockCheckAfterSave.call(ctx, block, pre);
    assert.ok(ctx.blockResults.direct_main,
      'проверенный тот же черновик сохраняет результат');

    ctx.blockDrafts['models.llm_model_name'] = 'm2';
    const pre2 = methods._blockCheckPreSaveState.call(ctx, block);
    assert.strictEqual(pre2.direct_main.verified, false);
    methods._rebaseBlockCheckAfterSave.call(ctx, block, pre2);
    assert.strictEqual(ctx.blockResults.direct_main, undefined,
      'непроверенная новая конфигурация не получает зелёный результат');
    assert.strictEqual(ctx.blockTestMeta.direct_main, undefined);

    // Inline-результат скрывается при изменении черновика.
    ctx.blockResults.direct_main = { ok: true, text: 'OK',
      fingerprint: methods.blockDraftFingerprint.call(ctx, block) };
    ctx.blockTestMeta.direct_main = { at: 10, ok: true,
      fingerprint: ctx.blockResults.direct_main.fingerprint };
    ctx.providerBlocks = [block];
    assert.ok(methods.blockInlineResult.call(ctx, block),
      'свежий inline-результат виден');
    ctx.blockDrafts['models.llm_model_name'] = 'm3';
    assert.strictEqual(methods.blockInlineResult.call(ctx, block), null,
      'устаревший inline-результат скрыт');
  }

  // ── 12. D6: UI синхронизирует runtimeRouting и statusData.llm_runtime ────
  {
    const ctx = Object.assign({}, methods, {
      statusData: { llm: [], llm_runtime: { active: 'reserve',
        active_reserve: true, model: 'reserve-model' } },
      runtimeRouting: { active: 'reserve', active_reserve: true },
      modelTaskId: '', modelTaskDraft: null, modelTaskEditorTask: null,
      textRouting: null, textTasks: [],
    });
    methods.applyRoutingSnapshot.call(ctx, {
      runtime: { active: '', active_reserve: false, model: '' },
      text_routing: null, text_tasks: [],
    });
    assert.strictEqual(ctx.runtimeRouting.active, '');
    assert.strictEqual(ctx.statusData.llm_runtime.active, '',
      'сброшенный runtime-снимок согласованно виден в статусе');
  }

  // ── 13. D8: ошибка связи браузер↔админка отличается от ошибки провайдера
  {
    const ctx = Object.assign({}, methods, {
      runtimeRouting: null, blockTestMeta: {}, blockTesting: {},
      blockResults: {},
      api: async function () {
        const e = { name: 'ApiError', status: 0, message: 'network' };
        throw e;
      },
    });
    const block = { id: 'direct_main', title: 'Основная', fields: [] };
    await methods.testBlock.call(ctx, block);
    const r = ctx.blockResults.direct_main;
    assert.strictEqual(r.category, 'admin_connection');
    assert.ok(r.text.indexOf('Не удалось связаться с админкой') >= 0);
    const state = methods.providerBlockState.call(ctx, block);
    assert.strictEqual(state.text, 'Нет связи с админкой');
    assert.ok(state.detail.indexOf('Не удалось связаться с админкой') >= 0,
      'человеческий текст ошибки связи с админкой');
  }

  // ── 14. D7: отзыв ключа из secret-field и статус подключения после revoke ─
  {
    const emitted = [];
    const ctx = Object.assign({}, comp.methods, {
      disabled: false,
      $emit: function (ev) { emitted.push(ev); },
    });
    ctx.onRevoke();
    assert.deepStrictEqual(emitted, ['revoke'],
      'кнопка отзыва эмитит подтверждаемое действие');
    ctx.disabled = true;
    ctx.onRevoke();
    assert.deepStrictEqual(emitted, ['revoke'],
      'disabled не инициирует отзыв');

    const rowCtx = Object.assign({}, methods, {
      blockResults: { 'connection:c1': { ok: true, text: 'OK 200' } },
      blockTestMeta: { 'connection:c1': { ok: true, text: 'OK 200' } },
    });
    const revoked = { id: 'c1', name: 'N', provider: 'acme',
      base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
      has_key: false, key_last4: '' };
    assert.strictEqual(methods.connectionRowStatus.call(rowCtx, revoked).text,
      'Не настроено', 'после отзыва ключа строка не «Данные устарели»');
  }

  // ── 15. D9: старый ошибочный тост снимается при успешном сохранении ─────
  {
    const ctx = {
      toasts: [
        { id: '1', text: 'Сохранено 0 из 2; не сохранено: Адрес, Ключ',
          kind: 'err' },
        { id: '2', text: 'Ошибка сохранения: network', kind: 'err' },
        { id: '3', text: 'Другое предупреждение', kind: 'warn' },
      ],
    };
    methods._dismissSaveFailureToasts.call(ctx);
    assert.strictEqual(ctx.toasts.length, 1);
    assert.strictEqual(ctx.toasts[0].id, '3');
  }

  console.log('P0-UI-OK');
  process.exit(0);
})().catch(function (e) {
  console.error(e && e.stack ? e.stack : e);
  process.exit(1);
});
