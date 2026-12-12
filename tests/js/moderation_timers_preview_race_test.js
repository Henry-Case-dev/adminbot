'use strict';
/* MODERATION-TIMERS-PREVIEW-RACE-01 — поведенческий гейт гонки preview
 * таймеров голосований.
 *
 * Загружает РЕАЛЬНЫЙ web/app.js со стабом Vue (как shop_ui_test.js) и
 * проверяет на фактических методах/состоянии:
 *   * поздний success/catch старого запроса не пишет preview/error/busy,
 *     если действие, черновик, значимые поля или чат уже сменились;
 *   * смена действия и новый запуск не блокируются старым busy, а ответы,
 *     пришедшие не по порядку, не перетирают более новый;
 *   * закрытие/сброс панели и смена чата инвалидируют ожидающий ответ;
 *   * семантика тела preview (long/ranges/indefinite/one-off/vote_seconds)
 *     сохранена.
 *
 * Запуск: node tests/js/moderation_timers_preview_race_test.js
 * Ожидаемо: MODERATION-TIMERS-PREVIEW-RACE-OK
 *
 * TEST-LIFECYCLE: REGRESSION owner=moderation (P1), candidate-bound evidence
 * в evidence/moderation-timers-preview-race/.
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return {
      component() {}, provide() {}, use() {}, mount() {},
    };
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

// Необязательный аргумент — путь к снимку app.js для фальсификации:
// прогон по pre-fix байтам обязан упасть.
const APP_JS = process.argv[2]
  ? path.resolve(process.argv[2])
  : path.join(__dirname, '..', '..', 'web', 'app.js');
require(APP_JS);
assert(captured, 'Vue.createApp не был вызван');
const methods = captured.methods;
const watch = captured.watch;

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise(function (res, rej) {
    resolve = res;
    reject = rej;
  });
  return { promise: promise, resolve: resolve, reject: reject };
}

function timersPayload() {
  return {
    available: true, scope: 'chat', chat_id: -100, inherited: false,
    updated_at: 'rev1',
    actions: [
      { action: 'mute', kind: 'long', label: 'Мут',
        ranges: [[3600, 600], [21600, 1200], [null, 900]],
        indefinite: 1200, inherited: false },
      { action: 'ban', kind: 'long', label: 'Бан',
        ranges: [[3600, 1800], [null, 28800]],
        indefinite: 43200, inherited: true },
      { action: 'kick', kind: 'one_off', label: 'Кик',
        vote_seconds: 3600, inherited: false },
      { action: 'unban', kind: 'reverse', label: 'Разбан',
        vote_seconds: 1800, inherited: true },
    ],
  };
}

function baseCtx() {
  const payload = timersPayload();
  const ctx = {
    activeChatId: -100,
    shopMode: 'admin',
    shopAdminTab: 'settings',
    shopTimers: payload,
    shopTimersEpoch: 0,
    shopTimersLoading: false,
    shopTimersError: '',
    shopTimersNotice: '',
    shopTimersBusy: false,
    shopTimersDraft: null,
    shopTimersDraftOriginal: '',
    shopTimersAction: 'mute',
    shopTimersRestoreArmed: false,
    shopTimersPreview: null,
    shopTimersPreviewBusy: false,
    shopTimersPreviewAction: 'mute',
    shopTimersPreviewEffectValue: '1',
    shopTimersPreviewEffectUnit: 3600,
    shopTimersPreviewIndefinite: false,
    calls: [],
  };
  Object.assign(ctx, methods);
  ctx.shopTimersDraft = methods.shopTimersBuildDraft.call(ctx, payload);
  ctx.shopTimersDraftOriginal = ctx.shopTimersDraft.original;
  ctx.api = function (url, opts) {
    const pending = deferred();
    ctx.calls.push({
      url: url,
      opts: opts,
      body: opts && opts.body ? JSON.parse(opts.body) : null,
      pending: pending,
    });
    return pending.promise;
  };
  return ctx;
}

async function actionChangeDiscardsLateSuccess() {
  const ctx = baseCtx();
  const first = methods.shopTimersRunPreview.call(ctx);
  assert.strictEqual(ctx.calls.length, 1, 'preview request issued');
  assert.strictEqual(ctx.shopTimersPreviewBusy, true, 'busy while in flight');

  // Пользователь переключил действие, пока запрос ещё не ответил. Старый
  // обработчик @change лишь очищал preview — поздний success не должен
  // вернуть результат «мута» под выбранным «баном».
  ctx.shopTimersPreviewAction = 'ban';
  ctx.shopTimersPreview = null;
  ctx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await first;

  assert.strictEqual(ctx.shopTimersPreview, null,
    'поздний success другого действия не должен появляться');
  assert.strictEqual(ctx.shopTimersPreviewBusy, false,
    'loading снят после позднего ответа');
  assert.strictEqual(ctx.shopTimersError, '',
    'поздний success не пишет ошибку');
}

async function outOfOrderResponsesKeepNewest() {
  const ctx = baseCtx();
  const first = methods.shopTimersRunPreview.call(ctx);
  assert.strictEqual(ctx.calls.length, 1);

  // Второй запуск для другого действия не должен блокироваться старым busy.
  ctx.shopTimersPreviewAction = 'ban';
  const second = methods.shopTimersRunPreview.call(ctx);
  assert.strictEqual(ctx.calls.length, 2,
    'новый preview не блокируется busy старого запроса');
  assert.strictEqual(ctx.calls[1].body.action, 'ban');

  // Ответы приходят не по порядку: сначала новый, затем старый.
  ctx.calls[1].pending.resolve({
    label: 'Бан', vote_label: '30 мин', source: 'chat',
  });
  await second;
  assert.strictEqual(ctx.shopTimersPreview.label, 'Бан',
    'применён результат актуального действия');

  ctx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await first;
  assert.strictEqual(ctx.shopTimersPreview.label, 'Бан',
    'поздний ответ старого действия не перетирает новый');
  assert.strictEqual(ctx.shopTimersPreviewBusy, false);
}

async function lateErrorDoesNotLeak() {
  const ctx = baseCtx();
  const first = methods.shopTimersRunPreview.call(ctx);
  ctx.shopTimersPreviewAction = 'ban';
  ctx.shopTimersPreview = null;
  const err = new Error('boom');
  err.status = 500;
  ctx.calls[0].pending.reject(err);
  await first;
  assert.strictEqual(ctx.shopTimersError, '',
    'ошибка устаревшего действия не показывается под новым');
  assert.strictEqual(ctx.shopTimersPreviewBusy, false);
  assert.strictEqual(ctx.shopTimersPreview, null);
}

async function draftEditDiscardsInFlight() {
  const ctx = baseCtx();
  const first = methods.shopTimersRunPreview.call(ctx);
  // Значимое поле таймера изменено прямо во время запроса.
  ctx.shopTimersDraft.actions.mute.rows[0].voteValue = 42;
  ctx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await first;
  assert.strictEqual(ctx.shopTimersPreview, null,
    'ответ для прежних значений черновика не показывается');
  assert.strictEqual(ctx.shopTimersPreviewBusy, false);
}

async function previewParamEditDiscardsInFlight() {
  const ctx = baseCtx();
  const first = methods.shopTimersRunPreview.call(ctx);
  ctx.shopTimersPreviewEffectValue = '2';
  ctx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await first;
  assert.strictEqual(ctx.shopTimersPreview, null,
    'ответ для прежнего срока эффекта не показывается');
  assert.strictEqual(ctx.shopTimersPreviewBusy, false);
}

async function chatSwitchDiscardsInFlight() {
  const ctx = baseCtx();
  const first = methods.shopTimersRunPreview.call(ctx);
  ctx.activeChatId = -200;
  ctx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await first;
  assert.strictEqual(ctx.shopTimersPreview, null,
    'ответ прежнего чата не показывается в новом');
  assert.strictEqual(ctx.shopTimersPreviewBusy, false);
}

async function closeResetAndReopen() {
  const ctx = baseCtx();
  const first = methods.shopTimersRunPreview.call(ctx);
  // Закрытие панели кнопкой «Витрина»: переключение shopMode инвалидирует
  // ожидающий ответ и снимает loading.
  assert.strictEqual(typeof watch.shopMode, 'function',
    'закрытие админ-панели инвалидирует preview');
  watch.shopMode.call(ctx, 'store');
  assert.strictEqual(ctx.shopTimersPreviewBusy, false,
    'закрытие панели не оставляет вечный busy');
  assert.strictEqual(ctx.shopTimersPreview, null);
  ctx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await first;
  assert.strictEqual(ctx.shopTimersPreview, null,
    'ответ закрытой панели не всплывает');

  // Повторное открытие и новый запрос работают, старый ответ уже не мешает.
  ctx.shopMode = 'admin';
  const second = methods.shopTimersRunPreview.call(ctx);
  assert.strictEqual(ctx.calls.length, 2, 'после reopen запрос снова уходит');
  ctx.calls[1].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await second;
  assert.strictEqual(ctx.shopTimersPreview.label, 'Мут');
}

async function leavingSettingsOrShopTabDiscardsInFlight() {
  // Уход с вкладки настроек админки.
  const settingsCtx = baseCtx();
  const settingsFirst = methods.shopTimersRunPreview.call(settingsCtx);
  assert.strictEqual(typeof watch.shopAdminTab, 'function',
    'уход с вкладки настроек инвалидирует preview');
  watch.shopAdminTab.call(settingsCtx, 'products');
  assert.strictEqual(settingsCtx.shopTimersPreviewBusy, false);
  settingsCtx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await settingsFirst;
  assert.strictEqual(settingsCtx.shopTimersPreview, null,
    'ответ покинутой вкладки настроек не всплывает');

  // Уход со всей вкладки магазина: панель больше не отрисована.
  const ctx = baseCtx();
  ctx.stopTimeClock = function () {};
  ctx._lgSchedule = function () {};
  ctx._syncGlassLib = function () {};
  ctx.stopHeartbeatCanvas = function () {};
  ctx.$nextTick = function () {};
  const first = methods.shopTimersRunPreview.call(ctx);
  watch.activeTab.call(ctx, 'status');
  assert.strictEqual(ctx.shopTimersPreviewBusy, false);
  ctx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await first;
  assert.strictEqual(ctx.shopTimersPreview, null,
    'ответ закрытой вкладки магазина не всплывает');
}

async function draftResetDiscardsInFlight() {
  const ctx = baseCtx();
  const first = methods.shopTimersRunPreview.call(ctx);
  ctx.shopTimersDraft = null;
  assert.ok(watch.shopTimersDraft
    && typeof watch.shopTimersDraft.handler === 'function',
  'у черновика есть watcher инвалидации');
  watch.shopTimersDraft.handler.call(ctx, null);
  assert.strictEqual(ctx.shopTimersPreviewBusy, false,
    'сброс черновика снимает loading');
  ctx.calls[0].pending.resolve({
    label: 'Мут', vote_label: '10 мин', source: 'chat',
  });
  await first;
  assert.strictEqual(ctx.shopTimersPreview, null,
    'ответ сброшенного/закрытого черновика не показывается');
}

async function previewBodySemanticsPreserved() {
  const ctx = baseCtx();

  // Long, конечный эффект: ranges + indefinite_seconds + effect_seconds.
  ctx.shopTimersPreviewAction = 'mute';
  const long = methods.shopTimersRunPreview.call(ctx);
  const longBody = ctx.calls[0].body;
  assert.strictEqual(longBody.action, 'mute');
  assert.strictEqual(longBody.indefinite, false);
  assert.deepStrictEqual(longBody.ranges, [
    [3600, 600], [21600, 1200], [null, 900],
  ]);
  assert.strictEqual(longBody.indefinite_seconds, 1200);
  assert.strictEqual(longBody.effect_seconds, 3600);
  ctx.calls[0].pending.resolve({ label: 'Мут' });
  await long;

  // Long, бессрочный эффект: effect_seconds не отправляется.
  ctx.shopTimersPreviewIndefinite = true;
  const indefinite = methods.shopTimersRunPreview.call(ctx);
  const indefiniteBody = ctx.calls[1].body;
  assert.strictEqual(indefiniteBody.indefinite, true);
  assert.ok(!('effect_seconds' in indefiniteBody),
    'при «бессрочно» срок эффекта не отправляется');
  assert.strictEqual(indefiniteBody.indefinite_seconds, 1200);
  ctx.calls[1].pending.resolve({ label: 'Мут' });
  await indefinite;

  // One-off: vote_seconds из строки черновика.
  ctx.shopTimersPreviewIndefinite = false;
  ctx.shopTimersPreviewAction = 'kick';
  const oneOff = methods.shopTimersRunPreview.call(ctx);
  assert.deepStrictEqual(ctx.calls[2].body, {
    action: 'kick', indefinite: false, vote_seconds: 3600,
  });
  ctx.calls[2].pending.resolve({ label: 'Кик' });
  await oneOff;
  assert.strictEqual(ctx.shopTimersPreview.label, 'Кик');
}

(async function run() {
  await actionChangeDiscardsLateSuccess();
  await outOfOrderResponsesKeepNewest();
  await lateErrorDoesNotLeak();
  await draftEditDiscardsInFlight();
  await previewParamEditDiscardsInFlight();
  await chatSwitchDiscardsInFlight();
  await closeResetAndReopen();
  await leavingSettingsOrShopTabDiscardsInFlight();
  await draftResetDiscardsInFlight();
  await previewBodySemanticsPreserved();
  console.log('MODERATION-TIMERS-PREVIEW-RACE-OK');
})().catch(function (e) {
  console.error('MODERATION-TIMERS-PREVIEW-RACE-FAIL');
  console.error(e && e.stack ? e.stack : e);
  process.exitCode = 1;
});
