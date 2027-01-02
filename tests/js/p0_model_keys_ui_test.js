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
    function makeCtx(last4) {
      const c = Object.assign({}, comp.methods, {
        configured: true, last4: last4, draft: '', reveal: false,
        $emit: function (ev, v) { emitted.push(v); },
      });
      Object.defineProperty(c, 'maskText', {
        get: function () { return comp.computed.maskText.call(this); },
      });
      Object.defineProperty(c, 'hasNewValue', {
        get: function () { return comp.computed.hasNewValue.call(this); },
      });
      Object.defineProperty(c, 'displayValue', {
        get: function () { return comp.computed.displayValue.call(this); },
      });
      Object.defineProperty(c, 'inputType', {
        get: function () { return comp.computed.inputType.call(this); },
      });
      return c;
    }
    const ctx = makeCtx('349c');
    const mask = ctx.maskText;
    assert.strictEqual(mask, '\u2022'.repeat(8) + '349c');
    comp.methods.onInput.call(ctx, { target: { value: mask } });
    assert.strictEqual(emitted.pop(), '', 'чистая маска не становится ключом');
    // Real typing while mask is shown: beforeinput replaces the mask wholly
    // with the exact typed value, preserves case, no bullets/tail.
    const el = { value: mask, setSelectionRange: function (a, b) { this.sel = [a, b]; } };
    let prevented = false;
    comp.methods.onBeforeInput.call(ctx, {
      target: el, inputType: 'insertText', data: 'sk-INSIDE-1234',
      preventDefault: function () { prevented = true; },
    });
    assert.strictEqual(prevented, true, 'beforeinput перехватывает ввод поверх маски');
    assert.strictEqual(emitted.pop(), 'sk-INSIDE-1234',
      'ввод внутри маски даёт только введённый ключ (регистр сохранён)');
    assert.strictEqual(el.value, 'sk-INSIDE-1234');
    assert.deepStrictEqual(el.sel, [14, 14], 'курсор после точного ключа');

    // Mask suffix collision: key ending with the same last4 and starting with
    // the same chars must not be trimmed/matched against mask characters.
    const ctx2 = makeCtx('1234');
    const mask2 = ctx2.maskText;
    const el2 = { value: mask2, setSelectionRange: function () {} };
    comp.methods.onBeforeInput.call(ctx2, {
      target: el2, inputType: 'insertText', data: 'sk-1234',
      preventDefault: function () {},
    });
    assert.strictEqual(emitted.pop(), 'sk-1234',
      'ключ с суффиксом last4 сохраняется полностью');
    assert.strictEqual(el2.value, 'sk-1234');

    const el3 = { value: mask2, setSelectionRange: function () {} };
    let pastePrevented = false;
    comp.methods.onPaste.call(ctx2, {
      target: el3,
      clipboardData: { getData: function () { return 'sk-1234'; } },
      preventDefault: function () { pastePrevented = true; },
    });
    assert.strictEqual(pastePrevented, true, 'paste поверх маски перехвачен');
    assert.strictEqual(emitted.pop(), 'sk-1234', 'вставка сохраняется точно');
    assert.strictEqual(el3.value, 'sk-1234');

    // Fallback input (programmatic fill): direct key without mask chars is
    // accepted as-is (no suffix trimming); composite with residual mask is
    // rejected rather than guessed.
    comp.methods.onInput.call(ctx, { target: { value: 'sk-1234' } });
    assert.strictEqual(emitted.pop(), 'sk-1234',
      'прямой ввод без символов маски не обрезается по last4');
    comp.methods.onInput.call(ctx, {
      target: { value: mask.slice(0, 4) + 'sk-NEW' + mask.slice(4) },
    });
    assert.strictEqual(emitted.pop(), '',
      'остаток маски в fallback не превращается в ключ');
    comp.methods.onInput.call(ctx, { target: { value: '\u2022'.repeat(8) } });
    assert.strictEqual(emitted.pop(), '', 'только пули — не ключ');

    emitted.length = 0;
    const el4 = { value: mask };
    let delPrevented = false;
    comp.methods.onBeforeInput.call(ctx, {
      target: el4, inputType: 'deleteContentBackward',
      preventDefault: function () { delPrevented = true; },
    });
    assert.strictEqual(delPrevented, true, 'удаление внутри маски перехвачено');
    assert.strictEqual(el4.value, mask, 'маска восстановлена после удаления');
    assert.strictEqual(emitted.length, 0, 'удаление не создаёт черновик ключа');

    const el5 = { value: '' };
    comp.methods.onBlur.call(ctx, { target: el5 });
    assert.strictEqual(el5.value, mask, 'blur восстанавливает отображение маски');

    ctx.reveal = true;
    comp.methods.onInput.call(ctx, { target: { value: 'sk-brand-new' } });
    assert.strictEqual(emitted.pop(), 'sk-brand-new');
    assert.strictEqual(ctx.reveal, true, 'reveal сохраняется для нового ввода');
    comp.methods.onInput.call(ctx, { target: { value: '' } });
    assert.strictEqual(emitted.pop(), '');
    assert.strictEqual(ctx.reveal, false, 'очистка сбрасывает reveal');

    const typedCtx = makeCtx('349c');
    typedCtx.draft = 'sk-new';
    assert.strictEqual(typedCtx.displayValue, 'sk-new');
    assert.strictEqual(typedCtx.inputType, 'password',
      'новый ключ по умолчанию скрыт');
    assert.strictEqual(comp.computed.canReveal.call(typedCtx), true,
      'глаз доступен только для нового ввода');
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

    // Saved-secret mask must never be sent to models endpoint.
    const maskCalls = [];
    const maskCtx = Object.assign({}, mp.methods, {
      baseUrl: 'https://api.example/v1', apiKey: '\u2022'.repeat(8) + '1234',
      block: 'direct_main', provider: '', purpose: 'chat', loading: false,
      loaded: false, open: false, models: [], filter: '', errorMessage: '',
      root: { api: async function (url, opts) {
        maskCalls.push({ url: url, opts: opts });
        return { ok: true, models: ['m1'] };
      } },
      $emit: function () {}, $nextTick: function (fn) { fn(); },
    });
    await mp.methods.loadModels.call(maskCtx);
    const maskBody = JSON.parse(maskCalls[0].opts.body);
    assert.strictEqual(maskBody.api_key, '', 'маска не уходит в список моделей');
    assert.strictEqual(JSON.stringify(maskBody).indexOf('\u2022'), -1);
  }

  // ── 9. Статус подключения инвалидируется при изменении черновика ───────
  {
    const conn = { id: 'c1', name: 'Свой провайдер', provider: 'custom',
      base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
      has_key: true, key_last4: '1234' };
    const okApi = async function () {
      return { ok: true, http_status: 200, latency_ms: 12,
               error_category: '', checked_at: '2026-12-25T07:00:00Z' };
    };
    // Fingerprint of the saved connection (empty draft key): computed via
    // testConnectionDraft so the test never depends on a hand-copied shape.
    const savedCtxx = Object.assign({}, methods, {
      connectionDraft: { name: conn.name, provider: conn.provider,
        base_url: conn.base_url, model: conn.model, purpose: conn.purpose,
        api_key: '' },
      connectionEditingId: 'c1', connectionTesting: false,
      connectionSaving: false, connectionFieldErrors: {}, connectionError: '',
      blockResults: {}, blockTestMeta: {}, api: okApi,
    });
    await methods.testConnectionDraft.call(savedCtxx);
    const savedFp = savedCtxx.connectionTestFingerprint;
    assert.ok(savedFp.indexOf('"api_key_present":false') >= 0,
      'отпечаток сохранённого подключения не содержит raw api_key');
    const ctx = Object.assign({}, methods, {
      blockResults: savedCtxx.blockResults,
      blockTestMeta: savedCtxx.blockTestMeta,
    });
    assert.strictEqual(methods.connectionRowStatus.call(ctx, conn).text,
      'Доступна');
    // Non-empty saved key: fingerprint uses digest+presence, never raw key.
    const draftCtxx = Object.assign({}, methods, {
      connectionDraft: { name: conn.name, provider: conn.provider,
        base_url: conn.base_url, model: conn.model, purpose: conn.purpose,
        api_key: 'sk-new' },
      connectionEditingId: 'c1', connectionTesting: false,
      connectionSaving: false, connectionFieldErrors: {}, connectionError: '',
      blockResults: {}, blockTestMeta: {}, api: okApi,
    });
    await methods.testConnectionDraft.call(draftCtxx);
    assert.strictEqual(
      draftCtxx.blockResults['connection:c1'].fingerprint,
      draftCtxx.connectionTestFingerprint,
      'результат проверки подключения привязан к отпечатку черновика');
    assert.strictEqual(
      draftCtxx.blockTestMeta['connection:c1'].fingerprint,
      draftCtxx.connectionTestFingerprint);
    assert.strictEqual(draftCtxx.connectionTestFingerprint.indexOf('sk-new'), -1,
      'отпечаток нового ключа не хранит raw секрет');
    assert.ok(draftCtxx.connectionTestFingerprint.indexOf('"api_key_present":true') >= 0,
      'отпечаток различает наличие нового ключа');
    ctx.blockResults = draftCtxx.blockResults;
    ctx.blockTestMeta = draftCtxx.blockTestMeta;
    assert.strictEqual(methods.connectionRowStatus.call(ctx, conn).text,
      'Данные устарели',
      'несохранённый ключ/адрес не превращают сохранённую строку в «Доступна»');
    // Two similar keys produce different fingerprints (collision resistance).
    const other = Object.assign({}, draftCtxx, {
      connectionDraft: Object.assign({}, draftCtxx.connectionDraft,
                                     { api_key: 'sk-neX' }),
      blockResults: {}, blockTestMeta: {}, connectionTestResult: null,
    });
    await methods.testConnectionDraft.call(other);
    assert.notStrictEqual(other.connectionTestFingerprint,
      draftCtxx.connectionTestFingerprint,
      'разные ключи дают разные отпечатки');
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

  // ── 16. Отмена не-ролевой формы (image/vision) сбрасывает черновики ──────
  {
    const block = {
      id: 'vision', title: 'Распознавание изображений',
      fields: [
        { key: 'models.vision_api_base_url', role: 'base_url' },
        { key: 'models.vision_model', role: 'model' },
        { key: 'keys.vision_api_key', role: 'api_key', secret: true },
      ],
    };
    const savedFp = methods.blockDraftFingerprint.call({
      blockDrafts: {}, configItems: [
        { key: 'models.vision_api_base_url',
          value: 'https://main.example/v1' },
        { key: 'models.vision_model', value: 'main-model' },
        { key: 'keys.vision_api_key', secret: true,
          value: { configured: true, last4: '1111' } },
      ],
      blockFieldConfigured: methods.blockFieldConfigured,
      blockFieldValue: methods.blockFieldValue,
    }, block);
    const ctx = Object.assign({}, methods, {
      blockDrafts: {
        'models.vision_api_base_url': 'https://new.example/v1',
        'models.vision_model': 'other-model',
        'keys.vision_api_key': 'sk-draft',
      },
      blockFieldErrors: { vision: { x: 'err' } },
      blockSaveError: { vision: 'save err' },
      connectionSettingsOpen: { vision: true },
      blockResults: { vision: { ok: true, text: 'draft', fingerprint: 'draft-fp' } },
      blockTestMeta: { vision: { ok: true, fingerprint: 'draft-fp' } },
      configItems: [
        { key: 'models.vision_api_base_url',
          value: 'https://main.example/v1' },
        { key: 'models.vision_model', value: 'main-model' },
        { key: 'keys.vision_api_key', secret: true,
          value: { configured: true, last4: '1111' } },
      ],
    });
    ctx._clearBlockDrafts = methods._clearBlockDrafts;
    methods.cancelProviderBlockEdit.call(ctx, block);
    assert.strictEqual(ctx.blockDrafts['models.vision_api_base_url'], undefined);
    assert.strictEqual(ctx.blockDrafts['models.vision_model'], undefined);
    assert.strictEqual(ctx.blockDrafts['keys.vision_api_key'], undefined);
    assert.strictEqual(ctx.blockFieldErrors.vision, undefined);
    assert.strictEqual(ctx.blockSaveError.vision, undefined);
    assert.strictEqual(ctx.connectionSettingsOpen.vision, false);
    assert.strictEqual(ctx.blockResults.vision, undefined,
      'результат отброшенного черновика снят при отмене');
    assert.strictEqual(ctx.blockTestMeta.vision, undefined);
    // Saved config is untouched.
    assert.strictEqual(ctx.configItems[0].value, 'https://main.example/v1');
    assert.strictEqual(ctx.configItems[2].value.configured, true);
    assert.ok(savedFp.length > 0);
  }

  // ── 17. modelTaskDraftDirty: фактический diff, маска, revert ──────────────
  {
    const legacyTask = {
      id: 'task.legacy', source: 'legacy',
      legacy: { base_url: 'https://a.example/v1', model: 'm1',
                display_name: 'Старое' },
      assignment: null, role: 'answers',
    };
    const ctx = Object.assign({}, methods, {
      modelTaskId: 'task.legacy', textTasks: [legacyTask],
      modelTaskEditorTask: legacyTask,
      modelTaskDraft: { mode: 'own', primary: '', reserve: '',
        base_url: 'https://a.example/v1', model: 'm1',
        display_name: 'Старое', secret: '' },
      modelTaskDirty: false, modelTaskCheck: { ok: true, text: 'OK' },
      modelTaskError: '',
    });
    methods.modelTaskDraftChanged.call(ctx);
    assert.strictEqual(ctx.modelTaskDirty, false,
      'неизменённый legacy-черновик не dirty');
    assert.ok(ctx.modelTaskCheck, 'check сохраняется без реального изменения');
    ctx.modelTaskDraft.model = 'm2';
    methods.modelTaskDraftChanged.call(ctx);
    assert.strictEqual(ctx.modelTaskDirty, true);
    assert.strictEqual(ctx.modelTaskCheck, null,
      'реальное изменение сбрасывает результат проверки');
    ctx.api = async () => ({ ok: true });
    await ctx.testModelTask();
    ctx.modelTaskDraftChanged();
    assert.ok(ctx.modelTaskCheck.ok, 'повтор события без изменений сохраняет проверку');
    ctx.modelTaskDraft.model = 'm1';
    methods.modelTaskDraftChanged.call(ctx);
    assert.strictEqual(ctx.modelTaskCheck, null);
    assert.strictEqual(ctx.modelTaskDirty, false,
      'возврат к сохранённому снимает dirty');
    ctx.modelTaskDraft.secret = '\u2022'.repeat(8) + '1111';
    methods.modelTaskDraftChanged.call(ctx);
    assert.strictEqual(ctx.modelTaskDirty, false, 'маска не считается новым ключом');
    ctx.modelTaskDraft.secret = 'sk-new';
    methods.modelTaskDraftChanged.call(ctx);
    assert.strictEqual(ctx.modelTaskDirty, true, 'новый секрет = изменение');
    await ctx.testModelTask();
    assert.ok(!ctx.modelTaskFingerprint.includes(ctx.modelTaskDraft.secret));
    ctx.modelTaskDraft.secret = 'sk-alt';
    ctx.modelTaskDraftChanged();
    assert.strictEqual(ctx.modelTaskCheck, null);
    ctx.modelTaskDraft.secret = '';
    methods.modelTaskDraftChanged.call(ctx);
    assert.strictEqual(ctx.modelTaskDirty, false, 'очистка секрета возвращает сохранённое');

    const ownTask = {
      id: 'task.own', source: 'own', role: 'answers',
      assignment: { mode: 'own', primary: 'answers.primary', reserve: '' },
    };
    const ownCtx = Object.assign({}, methods, {
      modelTaskId: 'task.own', textTasks: [ownTask],
      modelTaskEditorTask: ownTask,
      modelTaskDraft: { mode: 'own', primary: 'answers.primary',
        reserve: '', base_url: '', model: '', display_name: '', secret: '' },
      modelTaskDirty: false, modelTaskCheck: null, modelTaskError: '',
    });
    methods.modelTaskDraftChanged.call(ownCtx);
    assert.strictEqual(ownCtx.modelTaskDirty, false);
    ownCtx.modelTaskDraft.primary = 'connection:c1';
    methods.modelTaskDraftChanged.call(ownCtx);
    assert.strictEqual(ownCtx.modelTaskDirty, true);
    let respond;
    ownCtx.api = () => new Promise(resolve => { respond = resolve; });
    const previous = ownCtx.testModelTask();
    const late = respond;
    ownCtx.modelTaskDraft.primary = 'answers.primary';
    methods.modelTaskDraftChanged.call(ownCtx);
    assert.strictEqual(ownCtx.modelTaskDirty, false, 'revert primary снимает dirty');
    const current = ownCtx.testModelTask();
    late({ok: true});
    await previous;
    assert.ok(ownCtx.modelTaskTesting);
    assert.strictEqual(ownCtx.modelTaskCheck, null);
    respond({ok: false});
    await current;
    assert.strictEqual(ownCtx.modelTaskCheck.ok, false);
    ownCtx.modelTaskDraft.reserve = 'service.primary';
    methods.modelTaskDraftChanged.call(ownCtx);
    assert.strictEqual(ownCtx.modelTaskDirty, true, 'reserve учитывается');
    ownCtx.modelTaskDraft.reserve = '';
    ownCtx.modelTaskDraft.mode = 'inherit';
    methods.modelTaskDraftChanged.call(ownCtx);
    assert.strictEqual(ownCtx.modelTaskDirty, true, 'смена режима на inherit = изменение');
    ownCtx.modelTaskDraft.mode = 'own';
    methods.modelTaskDraftChanged.call(ownCtx);
    assert.strictEqual(ownCtx.modelTaskDirty, false, 'возврат режима снимает dirty');

    const inheritedTask = {
      id: 'task.inh', source: 'inherited', role: 'answers',
      assignment: null,
    };
    const inhCtx = Object.assign({}, methods, {
      modelTaskId: 'task.inh', textTasks: [inheritedTask],
      modelTaskEditorTask: inheritedTask,
      modelTaskDraft: { mode: 'inherit', primary: '', reserve: '',
        base_url: '', model: '', display_name: '', secret: '' },
      modelTaskDirty: false, modelTaskCheck: null, modelTaskError: '',
    });
    methods.modelTaskDraftChanged.call(inhCtx);
    assert.strictEqual(inhCtx.modelTaskDirty, false);
    inhCtx.modelTaskDraft.mode = 'own';
    methods.modelTaskDraftChanged.call(inhCtx);
    assert.strictEqual(inhCtx.modelTaskDirty, true);
    inhCtx.modelTaskDraft.mode = 'inherit';
    methods.modelTaskDraftChanged.call(inhCtx);
    assert.strictEqual(inhCtx.modelTaskDirty, false);
  }

  // ── 18. testModelTask: admin_connection категория и человеческий текст ────
  {
    const task = {
      id: 'task.own', source: 'own', role: 'answers',
      assignment: { mode: 'own', primary: 'connection:c1', reserve: '' },
      supports_reserve: false,
    };
    const ctx = Object.assign({}, methods, {
      modelTaskId: 'task.own', textTasks: [task],
      modelTaskEditorTask: task,
      modelTaskDraft: { mode: 'own', primary: 'connection:c1',
        reserve: '', base_url: '', model: '', display_name: '', secret: '' },
      modelTaskDirty: false, modelTaskTesting: false, modelTaskSaving: false,
      modelTaskCheck: null, modelTaskError: '',
      api: async function () {
        const e = { name: 'ApiError', status: 0, message: 'network' };
        throw e;
      },
    });
    await methods.testModelTask.call(ctx);
    const chk = ctx.modelTaskCheck;
    assert.strictEqual(chk.ok, false);
    assert.strictEqual(chk.error_category, 'admin_connection',
      'сетевая ошибка админки классифицирована как admin_connection');
    assert.ok(chk.text.indexOf('Не удалось связаться с админкой') >= 0);
    assert.ok(chk.at > 0);
    assert.strictEqual(methods.modelTaskStatus.call(ctx).text,
      'Нет связи с админкой',
      'состояние отличается от ошибки провайдера');
    assert.strictEqual(chk.error_category === 'transport_error', false);

    // modelTaskPayload never sends a mask as a new legacy secret.
    const legacy = { id: 'task.legacy', source: 'legacy', role: 'answers',
      legacy: { base_url: 'https://a.example/v1', model: 'm1',
                display_name: 'Старое' } };
    const pctx = Object.assign({}, methods, {
      modelTaskId: 'task.legacy', textTasks: [legacy],
      modelTaskEditorTask: legacy,
      modelTaskDraft: { mode: 'own', primary: '', reserve: '',
        base_url: 'https://a.example/v1', model: 'm1', display_name: 'Старое',
        secret: '\u2022'.repeat(8) + '1111' },
    });
    assert.strictEqual(methods.modelTaskPayload.call(pctx).secret, '',
      'маска не уходит как секрет');
    pctx.modelTaskDraft.secret = 'sk-exact';
    assert.strictEqual(methods.modelTaskPayload.call(pctx).secret, 'sk-exact');
  }

  // ── 19. Сетевые ошибки сохранения: человеческое сообщение админки ─────────
  {
    function netError() {
      return { name: 'ApiError', status: 0, message: 'network' };
    }
    for (const action of ['saveOwnKey', 'deleteOwnKey']) {
      const notices = [];
      const byok = { ownKeyDraft: 'new-draft', api: async () => { throw netError(); },
                     toast: text => notices.push(text) };
      await methods[action].call(byok);
      assert.strictEqual(byok.ownKeyDraft, 'new-draft');
      assert.ok(byok.ownKeyError.includes('Не удалось связаться с админкой'));
      assert.deepStrictEqual(notices, [byok.ownKeyError]);
    }
    const block = { id: 'direct_main', title: 'Основная', fields: [
      { key: 'models.llm_model_name', role: 'model' },
    ] };
    const toasts = [];
    const saveCtx = Object.assign({}, methods, {
      blockDrafts: { 'models.llm_model_name': 'm2' },
      blockSaving: {}, blockSaveError: {}, blockFieldErrors: {},
      configItems: [{ key: 'models.llm_model_name', per_chat: false }],
      toast: function (m, k) { toasts.push([m, k]); },
      persistItems: async function () { throw netError(); },
    });
    await methods.saveBlock.call(saveCtx, block);
    assert.ok(saveCtx.blockSaveError.direct_main.indexOf(
      'Не удалось связаться с админкой') >= 0,
      'saveBlock показывает человеческую ошибку админки');
    assert.strictEqual(saveCtx.blockSaveError.direct_main.indexOf('network'), -1);
    assert.ok(toasts.some(function (t) {
      return t[0].indexOf('Не удалось связаться с админкой') >= 0;
    }), 'тост saveBlock без сырого network');
    assert.strictEqual(saveCtx.blockDrafts['models.llm_model_name'], 'm2',
      'черновик сохранён при ошибке');

    // Real persistItems classifies network failure reason as human message.
    const pctx = Object.assign({}, methods, {
      api: async function () { throw netError(); },
      saving: new Set(), configChatUpdatedAt: null, activeChatId: null,
      _opSeq: 0, _scopeGuard: function () { return true; },
      _serializeValue: function (v) { return JSON.stringify(v); },
      toast: function () {},
    });
    const pres = await methods.persistItems.call(pctx, [{
      key: 'models.llm_model_name', value: 'm2', per_chat: false,
    }], { silent: true });
    assert.strictEqual(pres.state, 'error');
    assert.ok(pres.failed[0].reason.indexOf('Не удалось связаться с админкой') >= 0,
      'persistItems не отдаёт сырой network как причину');
    assert.strictEqual(pres.failed[0].reason.indexOf('network'), -1);

    // saveConnection network error: human hint, draft preserved.
    const cToasts = [];
    const cctx = Object.assign({}, methods, {
      connectionDraft: { name: 'N', provider: 'custom',
        base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
        api_key: 'sk-new' },
      connectionEditingId: null, connectionSaving: false,
      connectionTesting: false, connectionError: '',
      connectionFieldErrors: {},
      toast: function (m, k) { cToasts.push([m, k]); },
      api: async function () { throw netError(); },
    });
    await methods.saveConnection.call(cctx);
    assert.ok(cctx.connectionError.indexOf('Не удалось связаться с админкой') >= 0,
      'saveConnection показывает человеческую ошибку админки');
    assert.strictEqual(cctx.connectionError.indexOf('network'), -1);
    assert.strictEqual(cctx.connectionDraft.api_key, 'sk-new',
      'введённый ключ не теряется при сетевой ошибке');

    // deleteKeyItem network error human message (no raw network).
    const dToasts = [];
    const dctx = Object.assign({}, methods, {
      keyDrafts: {}, blockDrafts: {}, configItems: [
        { key: 'keys.llm_api_key', title: 'Ключ LLM', secret: true },
      ],
      _findConfigItem: methods._findConfigItem,
      toast: function (m, k) { dToasts.push([m, k]); },
      api: async function () { throw netError(); },
    });
    const removed = await methods.deleteKeyItem.call(dctx, 'keys.llm_api_key');
    assert.strictEqual(removed, false);
    assert.ok(dToasts[dToasts.length - 1][0].indexOf(
      'Не удалось связаться с админкой') >= 0,
      'deleteKeyItem показывает человеческую ошибку админки');
    assert.strictEqual(dToasts[dToasts.length - 1][0].indexOf('network'), -1);
  }

  // ── 20. Отмена/сохранение подключения очищает connection:<id> результат ───
  {
    const conn = { id: 'c1', name: 'N', provider: 'custom',
      base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
      api_key: '' };
    const ctx = Object.assign({}, methods, {
      connectionEditorOpen: true, connectionEditingId: 'c1',
      connectionDraft: Object.assign({}, conn), connectionDraftBase: conn,
      connectionSaving: false, connectionTesting: false,
      connectionError: '', connectionFieldErrors: {},
      connectionTestResult: { ok: true }, connectionTestFingerprint: 'fp',
      connectionReturnFocus: null,
      blockResults: { 'connection:c1': { ok: true, text: 'OK',
        fingerprint: 'fp' } },
      blockTestMeta: { 'connection:c1': { ok: true, fingerprint: 'fp' } },
    });
    methods.closeConnectionEditor.call(ctx);
    assert.strictEqual(ctx.connectionEditorOpen, false);
    assert.strictEqual(ctx.connectionDraft, null);
    assert.strictEqual(ctx.blockResults['connection:c1'], undefined,
      'cancel очищает connection result');
    assert.strictEqual(ctx.blockTestMeta['connection:c1'], undefined,
      'cancel очищает connection meta');

    // Save without matching tested result clears stale connection result and
    // raw key from reactive draft.
    const snap = {
      connections: [{ id: 'c1', name: 'N', provider: 'custom',
        base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
        has_key: true, key_last4: '2222' }],
      text_routing: null, text_tasks: [],
    };
    const sctx = Object.assign({}, methods, {
      connectionEditorOpen: true, connectionEditingId: 'c1',
      connectionDraft: { name: 'N', provider: 'custom',
        base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
        api_key: 'sk-saved-secret' },
      connectionDraftBase: { name: 'N', provider: 'custom',
        base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat' },
      connectionSaving: false, connectionTesting: false,
      connectionError: '', connectionFieldErrors: {},
      connectionTestResult: null, connectionTestFingerprint: '',
      modelConnections: [], blockResults: {
        'connection:c1': { ok: true, text: 'OLD', fingerprint: 'old-fp' },
      },
      blockTestMeta: {
        'connection:c1': { ok: true, fingerprint: 'old-fp' },
      },
      toast: function () {},
      api: async function () { return snap; },
      applyRoutingMutation: async function (data) {
        this.modelConnections = data.connections || [];
      },
    });
    await methods.saveConnection.call(sctx);
    assert.strictEqual(sctx.connectionDraft.api_key, '',
      'сырой новый ключ очищен из состояния после сохранения');
    assert.strictEqual(sctx.blockResults['connection:c1'], undefined,
      'без переноса результата связи старый result снят');
    assert.strictEqual(sctx.blockTestMeta['connection:c1'], undefined,
      'без переноса результата связи старый meta снят');
  }

  console.log('P0-UI-OK');
  process.exit(0);
})().catch(function (e) {
  console.error(e && e.stack ? e.stack : e);
  process.exit(1);
});
