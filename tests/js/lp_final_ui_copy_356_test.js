'use strict';
/* Release 2.58.356 — owner-facing avatar copy, canonical star glyph
 * consumers, legacy admin history/log humanization and responsive CSS.
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const ROOT = path.join(__dirname, '..', '..');
const APP_JS = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
const INDEX_HTML = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const APP_CSS = fs.readFileSync(
  path.join(ROOT, 'web', 'static', 'app.css'), 'utf8');
const SHOP_API = fs.readFileSync(
  path.join(ROOT, 'web', 'api', 'shop.py'), 'utf8');

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
const _storage = {
  _s: {},
  getItem(k) {
    return Object.prototype.hasOwnProperty.call(this._s, k) ? this._s[k] : null;
  },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.window = {
  location: { hash: '' }, addEventListener() {}, Telegram: null,
  confirm: function () { return true; }, localStorage: _storage,
};
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement() { return { style: {}, setAttribute() {}, remove() {} }; },
  body: { appendChild() {}, removeChild() {} },
  querySelector() { return null; },
};
Object.defineProperty(global, 'navigator', {
  configurable: true, value: { clipboard: { writeText: async function () {} } },
});
global.sessionStorage = _storage;
global.localStorage = _storage;
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(ROOT, 'web', 'app.js'));
assert(captured && captured.methods, 'Vue.createApp must capture methods');
const methods = captured.methods;

// ── Owner-facing avatar copy is human; internals stay in API/state ───────
assert.ok(SHOP_API.indexOf('Передайте asset_id') < 0,
  'avatar API note must not ask the owner to pass asset_id');
assert.ok(SHOP_API.indexOf('Изображение сохранено') >= 0
  && SHOP_API.indexOf('запуске смены аватара') >= 0,
  'avatar API note states the next human action');
assert.ok(INDEX_HTML.indexOf('Изображение аватара') >= 0,
  'avatar upload label names the human purpose');
assert.ok(INDEX_HTML.indexOf('Изображение для проверки') < 0,
  'technical testing label is gone');
assert.ok(INDEX_HTML.indexOf('Изображение загружено: {{ shopAdminAvatarUpload.filename }}')
  >= 0, 'uploaded state uses a clear human saved-image label');
assert.ok(INDEX_HTML.indexOf('Загружено: {{ shopAdminAvatarUpload.filename }}') < 0,
  'old terse upload state is gone');
assert.ok(APP_JS.indexOf('Результат и статус появятся после ответа сервера.') < 0,
  'technical server-response footer copy is gone');

const footerCtx = Object.assign({}, methods, {
  shopCheckoutProduct: { key: 'task', pricing_mode: 'free' },
  shopCheckoutKind: 'admin',
  shopIsFree: function () { return true; },
  shopOwnerFreeApplies: function () { return false; },
  shopIntakePreviewOf: function () { return null; },
  shopAvatarImageReady: function () { return true; },
});
const adminFooter = methods.shopCheckoutFooterNote.call(footerCtx);
assert.strictEqual(adminFooter,
  'После запуска результат и статус появятся в разделе «Покупки».',
  'admin/free footer names the real next state');
assert.ok(!/Stars|оплат|звёзд|ответа сервера/i.test(adminFooter));
footerCtx.shopCheckoutKind = 'user';
footerCtx.shopCheckoutProduct = { key: 'personality', pricing_mode: 'fixed',
  price_xtr: 25 };
footerCtx.shopIsFree = function () { return false; };
const paidFooter = methods.shopCheckoutFooterNote.call(footerCtx);
assert.ok(/Telegram Stars/.test(paidFooter)
  && /закрытие окна оплаты не считается покупкой/.test(paidFooter),
  'paid footer keeps the Stars warning and purchase confirmation contract');

// ── Legacy admin history/log humanization + truthful skip origin ─────────
const SLEEP = { id: 'mod_sleep', historySource: 'memory.dream.log' };
const NOSTALGIA = { id: 'mod_nostalgia',
  historySource: 'memory.nostalgia.log' };
const ctx = Object.assign({}, methods, {
  activeChatId: -100,
  activeChatTitle: 'Тестовый чат',
  accessChats: [{ chat_id: -100, title: 'Тестовый чат' }],
});
const legacyRow = { id: 11, chat_id: -100, run_at: 1700000000,
  kind: 'skipped', cluster_id: null, status: 'budget_skip' };
const budgetRow = { id: 12, chat_id: -100, run_at: 1700000100,
  kind: 'skipped', cluster_id: 80, status: 'budget_skip' };
const gateRow = { id: 13, chat_id: -100, run_at: 1700000200,
  kind: 'skipped', cluster_id: null, status: 'gate_disabled' };
assert.strictEqual(methods.dreamRowSkipOrigin.call(ctx, legacyRow),
  'legacy_gate_skip');
assert.strictEqual(methods.dreamStatusLabel.call(
  ctx, 'budget_skip', legacyRow),
  'пропущено: сон был выключен (старая запись)',
  'legacy gate skip is not mislabeled as a daily limit');
assert.strictEqual(methods.dreamStatusLabel.call(
  ctx, 'budget_skip', budgetRow), 'пропущено: дневной лимит');
assert.strictEqual(methods.dreamStatusLabel.call(
  ctx, 'gate_disabled', gateRow), 'сон выключен для этого чата');
assert.strictEqual(methods.historyStatusLabel.call(
  ctx, SLEEP, 'legacy_gate_skip'),
  'пропущено: сон был выключен (старая запись)');
assert.strictEqual(methods.historyStatusLabel.call(ctx, SLEEP, 'ok'),
  'успешно', 'raw ok status is humanized in the history filter');
assert.strictEqual(methods.historyRowStatusCode.call(ctx, SLEEP, legacyRow),
  'legacy_gate_skip');
assert.strictEqual(methods.historyRowKindText.call(ctx, SLEEP, legacyRow),
  'пропуск');
assert.strictEqual(methods.historyRowChatText.call(ctx, SLEEP, legacyRow),
  'чат: Тестовый чат');
assert.ok(methods.historyRowChatText.call(ctx, SLEEP, legacyRow)
  .indexOf('-100') < 0, 'primary history row has no raw chat id');
const raw = methods.historyRowRawText.call(ctx, SLEEP, legacyRow);
assert.ok(raw.indexOf('kind: skipped') >= 0
  && raw.indexOf('chat_id: -100') >= 0
  && raw.indexOf('status: budget_skip') >= 0
  && raw.indexOf('origin: legacy_gate_skip') >= 0,
  'diagnostics keep the raw fields and origin: ' + raw);
assert.strictEqual(methods.logChatLabel.call(ctx, -999), 'чат без названия');
assert.ok(methods.logChatLabel.call(ctx, -999).indexOf('-999') < 0);

assert.strictEqual(methods.dreamKindLabel('deep_skip'),
  'пропуск глубокого сна');
assert.strictEqual(methods.dreamKindLabel('some_raw_kind'), 'операция сна');
assert.strictEqual(methods.nostalgiaKindLabel('year_back'), 'год назад');
assert.strictEqual(methods.nostalgiaStatusLabel('sent'), 'отправлено');
assert.strictEqual(methods.nostalgiaReasonLabel('gate_nostalgia'),
  'ностальгия выключена для этого чата');
assert.strictEqual(methods.nostalgiaReasonLabel('unknown_raw_code'), '');
assert.strictEqual(methods.nostalgiaReasonLabel('нет повода'), 'нет повода');
assert.ok(INDEX_HTML.indexOf('dreamKindLabel(l.kind)') >= 0,
  'dream log primary badge uses the human kind label');
assert.ok(!/class="badge"[^>]*>\s*\{\{\s*l\.kind\s*\}\}/.test(INDEX_HTML),
  'raw kind is not the dream log primary badge text');
assert.ok(INDEX_HTML.indexOf('чат {{ l.chat_id }}') < 0,
  'dream log primary row does not print raw chat id');
assert.ok(INDEX_HTML.indexOf('чат {{ n.chat_id }}') < 0,
  'nostalgia primary row does not print raw chat id');
assert.ok(INDEX_HTML.indexOf('data-module-history-diagnostics') >= 0
  && INDEX_HTML.indexOf('data-dream-log-raw') >= 0
  && INDEX_HTML.indexOf('data-nostalgia-log-raw') >= 0,
  'diagnostics expanders preserve technical field access');

// ── Unused helper removed; responsive fixes present ──────────────────────
assert.ok(APP_JS.indexOf('oversightDeepReasonLabel') < 0,
  'unused oversightDeepReasonLabel helper is removed');
assert.ok(/\.pv-panel__head > \[data-pv-panel-close\][\s\S]*?flex:\s*0 0 auto/
  .test(APP_CSS), 'panel close button cannot be squeezed/covered');
assert.ok(/\.pv-panel__scope\s*\{[\s\S]*?text-overflow:\s*ellipsis/
  .test(APP_CSS), 'long chat title in panel scope is truncated, not overflowing');
assert.ok(/\.pv-panel__title[\s\S]*?-webkit-line-clamp:\s*2/.test(APP_CSS),
  'long history panel title is constrained to two lines');
assert.ok(/@media \(max-width: 767px\)[\s\S]*?\.module-history__filter\s*\{[\s\S]*?flex-direction:\s*column/
  .test(APP_CSS), 'module history filter stacks on narrow screens');
assert.ok(/\.module-history__filter select\s*\{[\s\S]*?min-width:\s*0/
  .test(APP_CSS), 'module history select can shrink inside the viewport');

// ── Web-member boot: admin-only status loaders stay off for members ──────
{
  const calls = [];
  const member = Object.assign({}, methods, {
    isGlobalAdmin: false,
    _adjacentAt: 0,
    adjacentVision: { old: true },
    adjacentFactcheck: { old: true },
    adjacentSelfModel: { old: true },
    dossierFeed: [{ old: true }],
    dossierFeedBusy: false,
    dossierFeedLoaded: true,
    dossierFeedTimer: null,
    api: function (path) { calls.push(path); return Promise.resolve({}); },
  });
  methods.loadAdjacentVitrines.call(member);
  methods.startDossierFeedPolling.call(member);
  assert.deepStrictEqual(calls, [],
    'member boot must not call admin-only vision/factcheck/selfmodel/dossier');
  assert.strictEqual(member.adjacentVision, null);
  assert.strictEqual(member.adjacentSelfModel, null);
  assert.strictEqual(member.dossierFeedTimer, null);

  const adminCalls = [];
  const admin = Object.assign({}, methods, {
    isGlobalAdmin: true,
    _adjacentAt: 0,
    api: function (path) { adminCalls.push(path); return Promise.resolve({}); },
  });
  methods.loadAdjacentVitrines.call(admin);
  assert.deepStrictEqual(adminCalls, [
    '/api/vision/state',
    '/api/factcheck/temporal/runs?limit=1',
    '/api/persona/self-model',
  ], 'admin retains adjacent vitrines');
}

(async function asyncMemberLoaders() {
  const calls = [];
  const member = Object.assign({}, methods, {
    isGlobalAdmin: false,
    activeChatId: -100,
    scopeEpoch: 0,
    dossierFeedBusy: false,
    dossierFeedSeq: 0,
    api: function (path) { calls.push(path); return Promise.resolve({}); },
  });
  await methods.loadDossierFeed.call(member);
  await methods.vizLoadActivity.call(member, true);
  assert.deepStrictEqual(calls, [],
    'member boot must not load admin dossier/activity endpoints');
  assert.strictEqual(member.dossierFeedLoaded, false);

  const adminCalls = [];
  const admin = Object.assign({}, methods, {
    isGlobalAdmin: true,
    activeChatId: -100,
    scopeEpoch: 0,
    dossierFeedBusy: false,
    dossierFeedSeq: 0,
    vizActivityBusy: false,
    vizActivityAt: 0,
    vizActivityDays: 14,
    api: function (path) {
      adminCalls.push(path);
      return Promise.resolve({ available: true, items: [], runs: [] });
    },
  });
  await methods.loadDossierFeed.call(admin);
  await methods.vizLoadActivity.call(admin, true);
  assert.deepStrictEqual(adminCalls, [
    '/api/oversight/dossier_feed?limit=16&chat_id=-100',
    '/api/analytics/viz/activity?days=14',
  ], 'admin retains status dossier/activity loaders');
  console.log('LP-FINAL-UI-COPY-356-OK');
})().catch(function (err) {
  console.error(err);
  process.exit(1);
});
