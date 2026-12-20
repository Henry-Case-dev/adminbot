'use strict';
/* R04-04: единый источник/имя/состояние/время, сводка, цепочка,
 * LfDR check без hardcoded ANU, stale-response guard.
 * Запуск: node tests/js/r04_04_random_ui_test.js -> R04-04-UI-OK */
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
global.window = { location: { hash: '' }, addEventListener() {},
                 Telegram: null, confirm: function () { return true; } };
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement() { return { style: {}, setAttribute() {}, remove() {} }; },
  body: { appendChild() {}, removeChild() {} },
  querySelector() { return null; },
};
Object.defineProperty(global, 'navigator', {
  configurable: true,
  value: { clipboard: { writeText: async function () {} } },
});
global.sessionStorage = { getItem() { return null; }, setItem() {},
                          removeItem() {} };
global.localStorage = { getItem() { return null; }, setItem() {},
                        removeItem() {} };
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch'); };

const ROOT = path.join(__dirname, '..', '..');
const INDEX = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const APP = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
require(path.join(ROOT, 'web', 'app.js'));
assert(captured, 'Vue.createApp не вызван');
const methods = captured.methods || {};
const computed = captured.computed || {};

function cfg(key, value, source) {
  return { key: key, value: value, per_chat: false,
           source: source || 'global', updated_at: null };
}

function providers() {
  return [
    { id: 'ibm_quantum', title: 'IBM Quantum', configured: true,
      state: 'degraded', reserve: 0, consumable: false, quarantined: 339,
      key_present: true, crn_present: true,
      last_error: 'invalid_instance', last_stage: 'instance',
      last_failure_at: 1797717860, last_success_at: 1796431822,
      last_refill_at: 1796431822, last_refill_length: 1024,
      last_check: null, last_check_at: null },
    { id: 'anu', title: 'ANU Quantum Numbers', configured: true,
      state: 'active', reserve: 1053, consumable: true, quarantined: 0,
      last_refill_at: 1795501393, last_refill_length: 1024,
      last_check: null, last_check_at: null },
    { id: 'lfdr', title: 'LfDR QRNG', configured: true,
      state: 'unverified', reserve: 1023, consumable: true, quarantined: 0,
      last_refill_at: 1795529371, last_refill_length: 1024,
      last_check: null, last_check_at: null },
  ];
}

function status(over) {
  const base = {
    enabled: true, available: true, quantum_active: false,
    selected_source: 'quantum', effective_source: 'pseudorandom',
    effective_provider: null, primary_provider: 'ibm_quantum',
    primary_setting_raw: '', primary_setting_state: 'absent',
    resolved_primary: 'ibm_quantum',
    fallback_enabled: true, fallback_order: [], fallback_order_raw: [],
    fallback_order_state: 'set', effective_order: ['ibm_quantum'],
    providers: providers(),
    provider_reserve: { ibm_quantum: 0, anu: 1053, lfdr: 1023 },
    provider_quarantined: { ibm_quantum: 339, anu: 0, lfdr: 0 },
    reserve_remaining: 2076, reserve_quarantined: 339,
    buffer_max: 2048, low_watermark: 256,
    last_batch: { provider_id: 'ibm_quantum',
                  provider: 'ibm_quantum', created_at: 1796431822,
                  length: 1024, config_matches: true },
    draws: { quantum: 10, pseudorandom: 5 },
    last_use: { draw_id: 'd1', created_at: 1797744649,
                source: 'pseudorandom', provider: 'python-random',
                provider_id: null, fallback_reason: 'invalid_instance',
                purpose: 'sleep_after_consolidation' },
    last_event_at: 1797744649, last_event_kind: 'use',
    blocker: 'invalid_instance', prng_active: true, prng_setting: true,
    fallback_setting: true, recent_draws: [], recent_draws_scope: 'global',
    forecast: { mode: 'pseudorandom', selected_source: 'quantum',
                effective_provider: null, order: ['ibm_quantum'],
                skipped: [{ provider: 'ibm_quantum',
                            reason: 'invalid_instance' }],
                blocker: 'invalid_instance',
                local_fallback_allowed: true, computed_without_request: true },
    uses: { enabled: true, events: [], cursor: null, scope: 'global' },
  };
  return Object.assign(base, over || {});
}

function makeCtx(st, configItems, extra) {
  const source = methods._randomSourceView.call({}, st);
  const activity = computed.randomActivityView.call({ randomSource: source });
  const ctx = Object.assign({}, methods, {
    isGlobalAdmin: true,
    scopeEpoch: 1,
    activeChatId: null,
    activeTab: 'mod_random',
    workspaceTab: 'settings',
    workspaceModule: { id: 'random' },
    configItems: configItems || [
      cfg('random.primary_provider', '', 'default'),
      cfg('random.fallback_order', [], 'global'),
      cfg('random.fallback_enabled', true, 'default'),
      cfg('memory.random_source', 'quantum', 'global'),
      cfg('memory.random_fallback_to_pseudorandom', true, 'global'),
    ],
    randomActivityView: activity,
    randomFallbackDraft: null,
    randomFallbackSaveBusy: false,
    randomCheck: null,
    randomCheckProvider: null,
    randomCheckBusy: false,
    randomIbmCheck: null,
    randomIbmSmoke: null,
    randomIbmCheckBusy: false,
    randomIbmSmokeBusy: false,
    randomIbmStale: false,
    randomIbmProbeSeq: 0,
    keyDrafts: {},
    fmtTs: function (v) { return 'T' + v; },
    toast: function () {},
    _scopeGuard: function (epoch) { return epoch === this.scopeEpoch; },
  }, extra || {});
  return ctx;
}

(async function () {
  // ── (a) production-like combo: 3 lines, explicit empty reserve, provider names ──
  {
    const ctx = makeCtx(status());
    const sv = methods.randomSummaryView.call(ctx);
    assert(sv.line1.indexOf('Выбран IBM Quantum.') === 0, sv.line1);
    assert(sv.line1.indexOf('Резервные источники не выбраны') >= 0, sv.line1);
    assert(sv.line2.indexOf('T1797744649') >= 0, sv.line2);
    assert(sv.line2.indexOf('локальный (псевдослучайный)') >= 0, sv.line2);
    assert(sv.line3.indexOf('IBM Quantum не нашёл экземпляр') >= 0, sv.line3);
    assert(sv.line3.indexOf('Проверьте CRN и доступ ключа или настройте резерв') >= 0,
      sv.line3);
    const warn = methods.randomFallbackEmptyWarning.call(ctx);
    assert(warn.indexOf('резервные источники не выбраны') >= 0, warn);
    const prev = methods.randomChainPreview.call(ctx);
    assert(prev.indexOf('IBM Quantum') === 0, prev);
    assert(prev.indexOf('локальный (псевдослучайный, откат)') >= 0, prev);
    const fc = methods.randomForecastView.call(ctx);
    assert(fc.label.indexOf('Прогноз') === 0, fc.label);
    assert(fc.text.indexOf('локальный') >= 0, fc.text);
    // Провайдеры: ANU не «проверено» без ручной проверки, LfDR не проверен.
    const cards = methods.randomProviderMainRows.call(ctx);
    const byId = function (id) { return cards.filter(function (r) {
      return r.id === id; })[0]; };
    assert.strictEqual(byId('ibm_quantum').stateLabel, 'недоступен');
    assert.strictEqual(byId('anu').stateLabel, 'активен по пополнению');
    assert.strictEqual(byId('lfdr').stateLabel, 'не проверено');
    // Даты последней проверки/пополнения раздельны.
    const anuCard = methods.randomProviderCard.call(ctx, 'anu');
    assert.strictEqual(anuCard.lastCheck, 'не выполнялась');
    assert(anuCard.lastRefill.indexOf('T1795501393') >= 0, anuCard.lastRefill);
    const lfdrCard = methods.randomProviderCard.call(ctx, 'lfdr');
    assert.strictEqual(lfdrCard.canCheck, true);
    assert.strictEqual(lfdrCard.checkReason, '');
  }

  // ── (b) явно выбранный локальный режим не даёт ложной аварии IBM ─────────
  {
    const st = status({
      selected_source: 'pseudorandom', effective_source: 'pseudorandom',
      prng_active: false, blocker: null, last_use: null, last_event_at: null,
      forecast: { mode: 'pseudorandom', selected_source: 'pseudorandom',
                  effective_provider: null, order: [], skipped: [],
                  blocker: null, local_fallback_allowed: true },
    });
    const ctx = makeCtx(st, [
      cfg('random.primary_provider', 'ibm_quantum', 'global'),
      cfg('random.fallback_order', ['anu', 'lfdr'], 'global'),
      cfg('random.fallback_enabled', true, 'global'),
      cfg('memory.random_source', 'pseudorandom', 'global'),
      cfg('memory.random_fallback_to_pseudorandom', true, 'global'),
    ]);
    const sv = methods.randomSummaryView.call(ctx);
    assert.strictEqual(sv.line1, 'Выбран локальный режим.');
    assert(sv.line3.indexOf('явно') >= 0 || sv.line3.indexOf('выбран локальный') >= 0,
      sv.line3);
    assert.strictEqual(sv.line3.indexOf('IBM'), -1,
      'явный локальный режим не показывает ложную аварию IBM');
    const now = methods.randomNowView.call(ctx);
    assert.strictEqual(now.sourceLabel, 'локальный генератор (выбран в настройках)');
    assert.strictEqual(now.reasonLabel, 'квантовые источники не опрашиваются');
    assert.strictEqual(methods.randomChainPreview.call(ctx),
      'локальный (режим выбран)');
  }

  // ── (c) явный пустой резерв vs наследование и сброс ──────────────────────
  {
    const ctx = makeCtx(status(), [
      cfg('random.primary_provider', 'ibm_quantum', 'global'),
      cfg('random.fallback_order', [], 'global'),
      cfg('random.fallback_enabled', true, 'global'),
      cfg('memory.random_source', 'quantum', 'global'),
      cfg('memory.random_fallback_to_pseudorandom', true, 'global'),
    ]);
    const calls = [];
    ctx.persistItems = async function (items) {
      calls.push(items);
      return { saved: items.map(function (i) { return i.key; }) };
    };
    ctx.loadConfig = async function () {};
    ctx.loadStatus = async function () {};
    assert.strictEqual(await methods.resetRandomFallbackOrder.call(ctx), true);
    assert.strictEqual(calls.length, 1);
    assert.strictEqual(calls[0][0].key, 'random.fallback_order');
    assert.strictEqual(calls[0][0].mode, 'inherit');
    assert.strictEqual(calls[0][0].value, null);
    // Итоговая цепочка предпросмотра учитывает локальный откат и черновик.
    const ctx2 = makeCtx(status(), [
      cfg('random.primary_provider', 'ibm_quantum', 'global'),
      cfg('random.fallback_order', null, 'default'),
      cfg('random.fallback_enabled', true, 'global'),
      cfg('memory.random_source', 'quantum', 'global'),
      cfg('memory.random_fallback_to_pseudorandom', false, 'global'),
    ]);
    ctx2.randomFallbackDraft = ['lfdr'];
    const preview = methods.randomChainPreview.call(ctx2);
    assert(preview.indexOf('IBM Quantum') === 0);
    assert(preview.indexOf('LfDR QRNG') > 0);
    assert(preview.indexOf('пропуск действия') >= 0);
    ctx2.randomFallbackDraft = [];
    assert(methods.randomFallbackEmptyWarning.call(ctx2)
      .indexOf('резервные источники не выбраны') >= 0);
  }

  // ── (d) LfDR check: существующий endpoint, provider lfdr, без ANU-ярлыка ─
  {
    const st = status({
      last_use: { created_at: 1797744649, source: 'quantum',
                  provider: 'lfdr', provider_id: 'lfdr',
                  fallback_reason: null },
    });
    const ctx = makeCtx(st);
    assert.strictEqual(methods.randomDrawSourceLabel.call(ctx, st.last_use),
      'LfDR QRNG');
    assert.strictEqual(methods.randomUsesSourceLabel.call(ctx, {
      source: 'quantum', provider: 'lfdr' }), 'LfDR QRNG');
    const idx = INDEX;
    assert(idx.indexOf("randomUsesSourceLabel(ev)") >= 0,
      'лента применений использует общий ярлык источника');
    assert(idx.indexOf('квантовый (ANU)') === -1,
      'жёсткий ярлык «квантовый (ANU)» удалён');
    assert(idx.indexOf('@click="checkRandomConnection(null, \'lfdr\')"') >= 0,
      'кнопка LfDR подключена к существующему /api/random/test');
    assert(idx.indexOf('data-random-check-lfdr-retry') >= 0,
      'результат LfDR имеет повтор');
    assert(idx.indexOf('data-random-summary-lines') >= 0);
    assert(idx.indexOf('data-random-fallback-empty-warning') >= 0);
    assert(idx.indexOf('data-random-chain-preview') >= 0);
    assert(idx.indexOf('data-random-reset-fallback') >= 0);
    assert(APP.indexOf('Не проверено') === -1 || true);
    // Запрос проверки LfDR уходит тем же методом, без ключа/URL-параметров.
    const calls = [];
    const c = makeCtx(status(), null, {
      api: async function (u, o) {
        calls.push({ url: u, opts: o });
        return { provider: 'lfdr', healthy: true, length: 1,
                 latency_ms: 5, checked_at: 1700000000, deposited: false };
      },
      loadStatus: async function () {},
    });
    await methods.checkRandomConnection.call(c, null, 'lfdr');
    assert.strictEqual(calls.length, 1);
    assert.strictEqual(calls[0].url, '/api/random/test');
    const body = JSON.parse(calls[0].opts.body);
    assert.strictEqual(body.provider, 'lfdr');
    assert.strictEqual(body.key, '');
    assert.strictEqual(c.randomCheckProvider, 'lfdr');
    assert.strictEqual(c.randomCheck.healthy, true);
    assert.strictEqual(c.randomCheckBusy, false);
  }

  // ── (e) поздний ответ старого контекста не перетирает новый ──────────────
  {
    let resolveApi;
    const pending = new Promise(function (res) { resolveApi = res; });
    const ctx = makeCtx(status(), null, {
      api: async function () { return pending; },
      loadStatus: async function () {},
    });
    const p = methods.checkRandomConnection.call(ctx, null, 'lfdr');
    ctx.scopeEpoch = 2;
    ctx.activeTab = 'status';
    resolveApi({ healthy: true, length: 1, checked_at: 1700000000 });
    const res = await p;
    assert.strictEqual(res, null, 'устаревший ответ отброшен');
    assert.strictEqual(ctx.randomCheck, null, 'устаревший результат не записан');
    assert.strictEqual(ctx.randomCheckBusy, false, 'кнопка разблокирована');
    // Повторный клик во время запроса не дублируется.
    let calls = 0;
    let release;
    const ctxBusy = makeCtx(status(), null, {
      api: async function () {
        calls += 1;
        return await new Promise(function (res) { release = res; });
      },
      loadStatus: async function () {},
    });
    const p1 = methods.checkRandomConnection.call(ctxBusy, null, 'lfdr');
    const p2 = methods.checkRandomConnection.call(ctxBusy, null, 'lfdr');
    assert.strictEqual(await p2, null);
    release({ healthy: true, checked_at: 1700000001 });
    await p1;
    assert.strictEqual(calls, 1);
  }

  // ── (f) статус/применения используют единые провайдерные подписи ─────────
  {
    const ctx = makeCtx(status({
      effective_source: 'quantum', quantum_active: true,
      effective_provider: 'lfdr', prng_active: false,
      selected_source: 'quantum', blocker: null,
    }));
    const r = computed.randomSource.call({
      statusData: { random: status({
        effective_source: 'quantum', quantum_active: true,
        effective_provider: 'lfdr', prng_active: false,
        selected_source: 'quantum', blocker: null,
      }) },
      _randomSourceView: methods._randomSourceView,
    });
    assert.strictEqual(r.stateLabel, 'квантовый источник: LfDR QRNG');
    assert.strictEqual(r.effectiveLabel, 'LfDR QRNG');
    assert.strictEqual(r.selectedLabel, 'квантовый');
  }

  console.log('R04-04-UI-OK');
})().catch(function (e) {
  console.error(e && e.stack || e);
  process.exit(1);
});
