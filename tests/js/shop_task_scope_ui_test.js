'use strict';
/* SHOP-UNIVERSAL-SCOPE-01 follow-up UI contract:
 *   - global-only/chat-incompatible parameter write controls explain why they
 *     are disabled in chat scope (and stay disabled);
 *   - an empty search shows an accessible «Ничего не найдено» status while
 *     groups remain visible for an empty query;
 *   - ordinary parameter rows show human title/description, never raw keys;
 *     the key remains only in the machine-readable data attribute.
 *
 * Exercises the real web/app.js view-model and index.html template in a
 * stubbed Vue environment. Run: node tests/js/shop_task_scope_ui_test.js
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
global.window = {
  location: { hash: '' }, addEventListener() {}, Telegram: null,
  confirm: function () { return true; },
};
global.window.CogVisual = require(path.join(__dirname, '..', '..', 'web',
  'static', 'cog-visual.js'));
global.document = {
  addEventListener() {},
  getElementById() { return null; },
  createElement(tag) {
    return {
      tagName: tag, className: '', value: '', style: {},
      setAttribute() {}, focus() {}, select() {}, remove() {},
    };
  },
  body: { appendChild(el) { return el; }, removeChild(el) { return el; } },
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
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(__dirname, '..', '..', 'web', 'app.js'));
assert(captured, 'Vue.createApp не был вызван');
const methods = captured.methods;

const payload = {
  ok: true,
  scope: { kind: 'chat', chat_id: -1001234567890, available: true,
           has_chat_override: false, has_global_override: false },
  policy: { global: {}, chat_override: {} },
  catalog: {
    tools: [
      { name: 'send_message', title: 'Отправить сообщение', group: 'messages',
        group_title: 'Общение', requires_admin: false },
    ],
    tool_groups: [{ id: 'messages', title: 'Общение', count: 1 }],
    params: [
      { key: 'models.llm_model_name', title: 'Модель основной нейросети',
        description: 'Название основной модели бота.',
        group: 'models_main', group_title: 'Основная модель',
        category: 'models', category_title: 'Нейросети',
        per_chat: false, global_only: false, critical: false,
        available_read: true, available_write: true },
      { key: 'random.primary_provider',
        title: 'Случайность: основной провайдер',
        description: 'Источник квантовых значений для всего бота.',
        group: 'memory_random', group_title: 'Случайность',
        category: 'memory', category_title: 'Память',
        per_chat: false, global_only: true, critical: false,
        available_read: true, available_write: true },
      { key: 'memory.random_uses_conversation_variant',
        title: 'Случайность: смена формы реплики',
        description: 'Доступно для отдельного чата.',
        group: 'memory_random', group_title: 'Случайность',
        category: 'memory', category_title: 'Память',
        per_chat: true, global_only: false, critical: false,
        available_read: true, available_write: true },
      { key: 'keys.llm_api_key', title: 'Ключ основной нейросети',
        description: 'Ключ основной нейросети.',
        group: 'keys_llm', group_title: 'Ключи LLM',
        category: 'keys', category_title: 'Ключи',
        per_chat: false, global_only: false, critical: true,
        available_read: false, available_write: false },
      { key: 'flags.summary_enabled', title: 'Модуль саммари включён',
        description: 'Пересказы разговоров и каналов.',
        group: 'flags_module_summary', group_title: 'Саммари',
        category: 'flags', category_title: 'Флаги',
        per_chat: true, global_only: false, critical: false,
        available_read: true, available_write: true },
    ],
    param_groups: [
      { id: 'models_main', title: 'Основная модель', category_title: 'Нейросети',
        count: 1, available_read: true, available_write: true,
        chat_write_available: false, chat_write_mixed: false,
        chat_write_locked_count: 1 },
      { id: 'memory_random', title: 'Случайность', category_title: 'Память',
        count: 2, available_read: true, available_write: true,
        chat_write_available: true, chat_write_mixed: true,
        chat_write_locked_count: 1 },
      { id: 'keys_llm', title: 'Ключи LLM', category_title: 'Ключи',
        count: 1, available_read: false, available_write: false,
        chat_write_available: false, chat_write_mixed: false,
        chat_write_locked_count: 1 },
      { id: 'flags_module_summary', title: 'Саммари', category_title: 'Флаги',
        count: 1, available_read: true, available_write: true,
        chat_write_available: true, chat_write_mixed: false,
        chat_write_locked_count: 0 },
    ],
    modules: [
      { id: 'summary', title: 'Саммари', description: 'Пересказы.',
        area: 'content', area_title: 'Контент', critical: false,
        available_read: true, available_write: true },
    ],
    module_areas: [{ id: 'content', title: 'Контент', count: 1,
                     available_read: true, available_write: true }],
  },
};

const state = methods.shopAdminTaskScopeState.call(methods, payload);
const draft = { chatId: -1001234567890, taskScope: state };
const params = state.catalog.params;
const byKey = {};
params.forEach(function (param) { byKey[param.key] = param; });

// Chat scope: global-only / non-per-chat write selects stay locked, and the
// reason is a concise human explanation, not a silent disabled control.
['models.llm_model_name', 'random.primary_provider'].forEach(function (key) {
  const param = byKey[key];
  assert.strictEqual(param.per_chat === false || param.global_only === true,
    true, key + ' is global-only/chat-incompatible');
  const note = methods.shopAdminTaskScopeParamScopeNote.call(methods,
    draft, param);
  assert.ok(note && /бот/i.test(note) && /чат/i.test(note),
    key + ' explains the chat-scope lock: ' + note);
  assert.ok(note.indexOf(key) < 0, 'hint does not leak internal key');
  assert.notStrictEqual(
    methods.shopAdminTaskScopeParamScopeNote.call(methods,
      { chatId: null, taskScope: state }, param),
    undefined);
});
assert.strictEqual(
  methods.shopAdminTaskScopeParamScopeNote.call(methods, draft,
    byKey['flags.summary_enabled']), '',
  'normal per-chat parameter has no lock hint');
assert.ok(/поручен/i.test(
  methods.shopAdminTaskScopeParamScopeNote.call(methods, draft,
    byKey['keys.llm_api_key'])),
  'critical parameter keeps its task-scope explanation');

// Empty search state: no matches yields the accessible status flag; empty
// query keeps parameter groups (and does not claim an empty search).
draft.taskScope.tab = 'params';
draft.taskScope.search = '';
assert.ok(methods.shopAdminTaskScopeParamGroups.call(methods, draft).length > 0,
  'groups remain visible for an empty query');
assert.strictEqual(methods.shopAdminTaskScopeEmptyParams.call(methods, draft),
  false);
draft.taskScope.search = 'нет-такого-совпадения';
assert.strictEqual(
  methods.shopAdminTaskScopeParamsFiltered.call(methods, draft).length, 0);
assert.strictEqual(methods.shopAdminTaskScopeEmptyParams.call(methods, draft),
  true, 'empty parameter search reports nothing found');
draft.taskScope.tab = 'tools';
draft.taskScope.search = 'нет-такого-совпадения';
assert.strictEqual(methods.shopAdminTaskScopeEmptyTools.call(methods, draft),
  true);
draft.taskScope.search = 'Отправить';
assert.strictEqual(methods.shopAdminTaskScopeEmptyTools.call(methods, draft),
  false);
draft.taskScope.tab = 'modules';
draft.taskScope.search = 'нет-такого-совпадения';
assert.strictEqual(methods.shopAdminTaskScopeEmptyModules.call(methods, draft),
  true);
draft.taskScope.search = '';
assert.strictEqual(methods.shopAdminTaskScopeEmptyModules.call(methods, draft),
  false);

// Template contract: human title/description are visible; internal keys are
// not rendered as text, only kept in data attributes; empty state is an
// accessible status; global-only explanation is bound near the select.
const html = fs.readFileSync(path.join(__dirname, '..', '..', 'web',
  'index.html'), 'utf8');
assert.ok(html.indexOf('{{ p.key }}') < 0,
  'ordinary parameter rows must not print raw internal keys');
assert.ok(html.indexOf(':data-shop-task-scope-param="p.key"') >= 0,
  'parameter key stays available as a diagnostics data attribute');
assert.ok(html.indexOf('{{ p.title }}') >= 0);
assert.ok(html.indexOf('{{ p.description }}') >= 0,
  'human description is the secondary parameter text');
assert.ok(html.indexOf('data-shop-task-scope-empty') >= 0 &&
  /role="status"/.test(html) && html.indexOf('Ничего не найдено') >= 0,
  'empty search has an accessible status');
assert.ok(html.indexOf('data-shop-task-scope-param-scope-note') >= 0 &&
  html.indexOf('shopAdminTaskScopeParamScopeNote(shopAdminDraft, p)') >= 0,
  'chat-scope lock explanation is rendered near the parameter control');
assert.ok(/:disabled="!p\.available_write \|\| \(shopAdminDraft\.chatId != null && \(!p\.per_chat \|\| p\.global_only\)\)"/.test(html),
  'global-only write prevention remains in the markup');

// Group write controls: an all-global-only group cannot be granted in chat
// scope (disabled control + visible explanation), while a mixed group stays
// grantable for its per-chat subset and explains that global-only members
// remain locked. Global scope keeps the existing group control.
const groups = {};
state.catalog.param_groups.forEach(function (g) { groups[g.id] = g; });
const modelsGroup = groups.models_main;
assert.strictEqual(
  methods.shopAdminTaskScopeGroupWriteAvailable.call(methods, draft,
    modelsGroup), false,
  'all-global-only group write is disabled in chat scope');
const groupModelsNote = methods.shopAdminTaskScopeGroupWriteNote.call(
  methods, draft, modelsGroup);
assert.ok(/общие настройки/i.test(groupModelsNote)
  && /отдельном чате/i.test(groupModelsNote),
  'all-global-only group explains why: ' + groupModelsNote);
draft.taskScope.fields.param_groups_write = { models_main: 'allow' };
assert.strictEqual(
  methods.shopAdminTaskScopeGroupWriteValue.call(methods, draft, modelsGroup),
  '', 'disabled all-global-only group does not display a false allow');
draft.taskScope.fields.param_groups_write = {};
const mixedGroup = groups.memory_random;
assert.strictEqual(
  methods.shopAdminTaskScopeGroupWriteAvailable.call(methods, draft,
    mixedGroup), true,
  'mixed group keeps the legitimate per-chat group grant');
const mixedNote = methods.shopAdminTaskScopeGroupWriteNote.call(
  methods, draft, mixedGroup);
assert.ok(/отдельного чата/i.test(mixedNote)
  && /общие настройки/i.test(mixedNote),
  'mixed group clarifies the writable subset: ' + mixedNote);
draft.taskScope.fields.param_groups_write = { memory_random: 'allow' };
assert.strictEqual(
  methods.shopAdminTaskScopeGroupWriteValue.call(methods, draft, mixedGroup),
  'allow', 'mixed group shows its legitimate stored grant');
draft.taskScope.fields.param_groups_write = {};
const flagsGroup = groups.flags_module_summary;
assert.strictEqual(
  methods.shopAdminTaskScopeGroupWriteAvailable.call(methods, draft,
    flagsGroup), true);
assert.strictEqual(
  methods.shopAdminTaskScopeGroupWriteNote.call(methods, draft, flagsGroup),
  '', 'all-per-chat group has no group-level lock note');
const globalDraft = { chatId: null, taskScope: state };
assert.strictEqual(
  methods.shopAdminTaskScopeGroupWriteAvailable.call(methods, globalDraft,
    modelsGroup), true,
  'global scope keeps the group write control');
assert.strictEqual(
  methods.shopAdminTaskScopeGroupWriteNote.call(methods, globalDraft,
    modelsGroup), '');
assert.ok(/:disabled="!shopAdminTaskScopeGroupWriteAvailable\(shopAdminDraft, g\)"/.test(html),
  'group write select uses the scope-aware availability predicate');
assert.ok(html.indexOf('data-shop-task-scope-param-group-note') >= 0 &&
  html.indexOf('shopAdminTaskScopeGroupWriteNote(shopAdminDraft, g)') >= 0,
  'group write explanation is rendered near the group control');

console.log('SHOP-TASK-SCOPE-UI-OK');
