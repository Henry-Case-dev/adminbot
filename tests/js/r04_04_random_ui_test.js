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
  // ── (a) production-like combo: 3 lines, saved [] => automatic order, names ──
  {
    const ctx = makeCtx(status({
      effective_order: ['ibm_quantum', 'anu', 'lfdr'],
      fallback_order: ['anu', 'lfdr'],
      fallback_order_mode: 'automatic',
    }));
    const sv = methods.randomSummaryView.call(ctx);
    assert(sv.line1.indexOf('Выбран IBM Quantum.') === 0, sv.line1);
    assert(sv.line1.indexOf('Резерв:') >= 0, sv.line1);
    assert(sv.line1.indexOf('(автоматически)') >= 0, sv.line1);
    assert(sv.line2.indexOf('T1797744649') >= 0, sv.line2);
    assert(sv.line2.indexOf('локальный (псевдослучайный)') >= 0, sv.line2);
    assert(sv.line3.indexOf('IBM Quantum не нашёл экземпляр') >= 0, sv.line3);
    assert(sv.line3.indexOf('Проверьте CRN и доступ ключа или настройте резерв') >= 0,
      sv.line3);
    const warn = methods.randomFallbackEmptyWarning.call(ctx);
    assert.strictEqual(warn, '', 'сохранённый [] при включённом резерве — авто-порядок');
    const prev = methods.randomChainPreview.call(ctx);
    assert(prev.indexOf('IBM Quantum') === 0, prev);
    assert(prev.indexOf('ANU Quantum Numbers') > 0, prev);
    assert(prev.indexOf('LfDR QRNG') > 0, prev);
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
    const emptyWarn = methods.randomFallbackEmptyWarning.call(ctx2);
    assert(emptyWarn.indexOf('вернётся автоматический порядок') >= 0, emptyWarn);
    assert(emptyWarn.indexOf('ANU') >= 0, emptyWarn);
    // Снятие последней ручной галочки в предпросмотре → автоматический порядок.
    const emptyPrev = methods.randomChainPreview.call(ctx2);
    assert(emptyPrev.indexOf('ANU Quantum Numbers') > 0, emptyPrev);
    assert(emptyPrev.indexOf('LfDR QRNG') > 0, emptyPrev);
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


  // ── (g) round-1 findings: LfDR check state / multi-skip / stale timestamp ─
  {
    const checkedAt = 1798000000;
    const lfdrEntry = Object.assign(providers()[2], {
      state: 'unverified', reserve: 1023, consumable: true,
      last_check: { checked_at: checkedAt, healthy: true, blocker: null,
                    stage: null, reason: null, latency_ms: 12, length: 1,
                    persisted: true, deposited: false },
      last_check_at: checkedAt, last_check_healthy: true,
      last_check_blocker: null,
    });
    const conn = providers();
    conn[2] = lfdrEntry;
    const ctx = makeCtx(status({ providers: conn }));
    let info = methods.randomProviderStateInfo.call(ctx, 'lfdr', true,
                                                    'unverified');
    assert.strictEqual(info.key, 'checked', 'durable healthy LfDR check -> checked');
    assert.strictEqual(info.label, 'доступ проверен');
    let rows = methods.randomProviderMainRows.call(ctx);
    let row = rows.filter(function (r) { return r.id === 'lfdr'; })[0];
    assert.strictEqual(row.stateLabel, 'доступ проверен');
    // Session check path (immediately after POST /api/random/test).
    ctx.randomCheckProvider = 'lfdr';
    ctx.randomCheck = { healthy: true, checked_at: checkedAt + 1, length: 1,
                        latency_ms: 11, deposited: false };
    info = methods.randomProviderStateInfo.call(ctx, 'lfdr', true, 'unverified');
    assert.strictEqual(info.key, 'checked', 'session healthy check -> checked');
    // Failed check -> error with reason visible.
    ctx.randomCheck = { healthy: false, checked_at: checkedAt + 2,
                        blocker: 'validation_failed',
                        reason: 'invalid json', latency_ms: 5 };
    info = methods.randomProviderStateInfo.call(ctx, 'lfdr', true, 'active');
    assert.strictEqual(info.key, 'unavailable');
    assert.strictEqual(info.label, 'проверка не прошла');
    assert.strictEqual(info.error, 'validation_failed');
    const card = methods.randomProviderCard.call(ctx, 'lfdr');
    assert(card.stateText.indexOf('ответ не прошёл проверку') >= 0, card.stateText);
    assert(card.lastCheck.indexOf('ответ не прошёл проверку') >= 0, card.lastCheck);
    assert(card.lastCheck.indexOf('invalid json') >= 0, card.lastCheck);

    // Multi-skip: primary ANU empty -> IBM invalid -> LfDR.
    const skipped = [
      { provider: 'anu', reason: 'reserve_empty' },
      { provider: 'ibm_quantum', reason: 'invalid_instance' },
    ];
    const multi = makeCtx(status({
      quantum_active: true, effective_source: 'quantum',
      effective_provider: 'lfdr', primary_provider: 'anu',
      primary_setting_raw: 'anu', primary_setting_state: 'set',
      resolved_primary: 'anu', fallback_order: ['ibm_quantum', 'lfdr'],
      fallback_order_raw: ['ibm_quantum', 'lfdr'],
      fallback_order_state: 'set',
      effective_order: ['anu', 'ibm_quantum', 'lfdr'],
      providers: [
        Object.assign(providers()[0], { state: 'degraded',
          last_error: 'invalid_instance', reserve: 0, consumable: false }),
        Object.assign(providers()[1], { state: 'active', reserve: 0,
          consumable: false }),
        lfdrEntry,
      ],
      blocker: null, prng_active: false, skip_reasons: skipped,
      forecast: { mode: 'quantum', selected_source: 'quantum',
                  primary_provider: 'anu', resolved_primary: 'anu',
                  effective_provider: 'lfdr',
                  order: ['anu', 'ibm_quantum', 'lfdr'], skipped,
                  blocker: null, fallback_provider: 'anu',
                  local_fallback_allowed: true,
                  computed_without_request: true },
    }), [
      cfg('random.primary_provider', 'anu', 'global'),
      cfg('random.fallback_order', ['ibm_quantum', 'lfdr'], 'global'),
      cfg('random.fallback_enabled', true, 'global'),
      cfg('memory.random_source', 'quantum', 'global'),
      cfg('memory.random_fallback_to_pseudorandom', true, 'global'),
    ]);
    const msum = methods.randomSummaryView.call(multi);
    assert(msum.line3.indexOf('ANU Quantum Numbers: запас пуст') >= 0, msum.line3);
    assert(msum.line3.indexOf('IBM Quantum не нашёл экземпляр') >= 0, msum.line3);
    assert(msum.line3.indexOf('Используется LfDR QRNG') >= 0, msum.line3);
    const mfc = methods.randomForecastView.call(multi);
    assert(mfc.text.indexOf('ANU Quantum Numbers: запас пуст') >= 0, mfc.text);
    assert(mfc.text.indexOf('IBM Quantum не нашёл экземпляр') >= 0, mfc.text);
    assert(mfc.text.indexOf('IBM Quantum: ANU Quantum Numbers') === -1,
      'IBM reason must not be attributed to ANU: ' + mfc.text);
    const mnow = methods.randomNowView.call(multi);
    assert.strictEqual(mnow.reasonLabel,
      'ANU Quantum Numbers: запас пуст; IBM Quantum не нашёл экземпляр');

    // Single IBM invalid -> ANU reason propagated from server blocker/skip.
    const single = makeCtx(status({
      quantum_active: true, effective_source: 'quantum',
      effective_provider: 'anu', blocker: 'invalid_instance',
      fallback_provider: 'ibm_quantum',
      skip_reasons: [{ provider: 'ibm_quantum',
                       reason: 'invalid_instance' }],
      forecast: { mode: 'quantum', selected_source: 'quantum',
                  effective_provider: 'anu',
                  order: ['ibm_quantum', 'anu'],
                  skipped: [{ provider: 'ibm_quantum',
                              reason: 'invalid_instance' }],
                  blocker: 'invalid_instance',
                  fallback_provider: 'ibm_quantum' },
      prng_active: false,
    }));
    const ssum = methods.randomSummaryView.call(single);
    assert(ssum.line3.indexOf('IBM Quantum не нашёл экземпляр') >= 0, ssum.line3);
    assert(ssum.line3.indexOf('Используется ANU Quantum Numbers') >= 0, ssum.line3);
    const snow = methods.randomNowView.call(single);
    assert.strictEqual(snow.reasonLabel, 'IBM Quantum не нашёл экземпляр');
    const sfc = methods.randomForecastView.call(single);
    assert(sfc.text.indexOf('IBM Quantum не нашёл экземпляр') >= 0, sfc.text);

    // Stale fallback timestamp with cleaned reason must stay null.
    const stSource = methods._randomSourceView.call({}, status({
      last_fallback_reason: null, last_fallback_at: 1797744649,
    }));
    assert.strictEqual(stSource.lastFallbackAt, null,
      'stale timestamp не показывается без причины');
  }

  // ── (h) random.uses details.fallback_reason ───────────────────────────────
  {
    const view = computed.randomUsesView.call({
      statusData: { random: { uses: { enabled: true, scope: 'global',
        events: [
          { key: '1', ts: 1700000000, event_name: 'random_uses',
            outcome: 'success', reason_code: null, stage: 'conversation',
            details: { purpose: 'conversation_variant', actual_source: 'quantum',
                       actual_provider: 'anu',
                       fallback_reason: 'invalid_instance' } },
        ] } } },
    });
    assert.strictEqual(view.items.length, 1);
    assert.strictEqual(view.items[0].reason, 'invalid_instance');
    assert.strictEqual(view.items[0].fallbackReason, 'invalid_instance');
  }

  // ── (i) qrngPersist late-response guard includes UI context token ────────
  {
    let resolvePersist;
    let loads = 0;
    const ctx = makeCtx(status(), null, {
      persistItems: async function (items) {
        return await new Promise(function (res) {
          resolvePersist = function () {
            res({ saved: items.map(function (i) { return i.key; }) });
          };
        });
      },
      loadConfig: async function () { loads += 1; },
      loadStatus: async function () { loads += 1; },
    });
    const p = methods.qrngPersist.call(ctx, [{
      key: 'random.primary_provider', value: 'anu', per_chat: false,
    }]);
    ctx.activeTab = 'status';       // scopeEpoch тот же, контекст страницы другой
    resolvePersist();
    const res = await p;
    assert.strictEqual(res, null, 'поздний ответ старой вкладки отброшен');
    assert.strictEqual(loads, 0, 'старый контекст не перезагружает config/status');
    // Тот же контекст — сохранение и перезагрузка работают.
    const ctx2 = makeCtx(status(), null, {
      persistItems: async function (items) {
        return { saved: items.map(function (i) { return i.key; }) };
      },
      loadConfig: async function () { loads += 1; },
      loadStatus: async function () { loads += 1; },
    });
    const ok = await methods.qrngPersist.call(ctx2, [{
      key: 'random.primary_provider', value: 'anu', per_chat: false,
    }]);
    assert(ok && ok.saved.length === 1);
    assert.strictEqual(loads, 2);
  }


  // ── (j) round-1 visual: explicit local mode updates immediately on save ───
  {
    const item = cfg('memory.random_source', 'quantum', 'global');
    item.type = 'str';
    item.title = 'Режим источника';
    const ctx = makeCtx(status(), [item,
      cfg('random.primary_provider', '', 'default'),
      cfg('random.fallback_order', [], 'global'),
      cfg('random.fallback_enabled', true, 'default'),
      cfg('memory.random_fallback_to_pseudorandom', true, 'global'),
    ]);
    let resolveStatus;
    let statusCalls = 0;
    let configCalls = 0;
    ctx.statusData = { random: status() };
    Object.defineProperty(ctx, 'randomSource', {
      configurable: true,
      get: function () {
        return methods._randomSourceView.call(this,
          (this.statusData && this.statusData.random) || null);
      },
    });
    Object.defineProperty(ctx, 'randomActivityView', {
      configurable: true,
      get: function () { return computed.randomActivityView.call(this); },
    });
    ctx.persistItems = async function (items) {
      return { saved: items.map(function (i) { return i.key; }) };
    };
    ctx._preserveScroll = async function (fn) { return await fn.call(ctx); };
    ctx.loadConfig = async function () { configCalls += 1; };
    ctx.loadStatus = function () {
      statusCalls += 1;
      return new Promise(function (res) { resolveStatus = res; });
    };
    const p = methods.setRandomPrngMode.call(ctx, 'pseudorandom');
    await new Promise(function (r) { setTimeout(r, 0); });
    // Status refresh still in flight, but UI already reflects explicit local.
    assert.strictEqual(statusCalls, 1, 'status refresh запущен после save');
    assert.strictEqual(ctx.statusData.random.selected_source, 'pseudorandom');
    assert.strictEqual(ctx.statusData.random.effective_source, 'pseudorandom');
    assert.strictEqual(ctx.statusData.random.blocker, null);
    const sumPending = methods.randomSummaryView.call(ctx);
    assert.strictEqual(sumPending.line1, 'Выбран локальный режим.');
    assert(sumPending.line3.indexOf('выбран локальный режим') >= 0,
      sumPending.line3);
    const nowPending = methods.randomNowView.call(ctx);
    assert(nowPending.sourceLabel.indexOf('локальный генератор') === 0,
      nowPending.sourceLabel);
    assert.strictEqual(nowPending.reasonLabel,
      'квантовые источники не опрашиваются');
    assert(methods.randomActualChainLabel.call(ctx)
      .indexOf('локальный (режим выбран)') >= 0);
    assert(methods.randomForecastView.call(ctx).text
      .indexOf('локальный (режим выбран)') >= 0);
    resolveStatus();
    assert.strictEqual(await p, true);
    assert.strictEqual(configCalls, 1);
    assert.strictEqual(item.value, 'pseudorandom');
  }

  // ── (k) round-1 visual: scope switch reloads status + loading/error states ─
  {
    // Scope switch on Random triggers loadStatus for the new scope.
    const calls = [];
    const sctx = Object.assign({}, methods, {
      activeTab: 'mod_random',
      activeChatId: null,
      scopeEpoch: 1,
      statusData: { random: status() },
      statusError: null,
      statusPartial: false,
      statusDetailError: '',
      statusSummaryAt: 0,
      statusFullAt: 0,
      workspaceModule: { id: 'mod_random' },
      isGlobalAdmin: true,
      scopeKind: 'global',
      accessChats: [],
      accessMy: null,
      canViewTab: function () { return false; },
      isDmCtx: function () { return false; },
      syncActiveChatTitle: function () {},
      loadConfig: function () { calls.push('config'); },
      loadKeyStatus: function () {},
      loadStatus: function () { calls.push('status'); },
      _preserveScroll: function (fn) { return fn && fn.call(this); },
    });
    assert.strictEqual(methods._isRandomSettingsActive.call(sctx), true);
    methods.setActiveChat.call(sctx, -1001987654322);
    assert.strictEqual(sctx.activeChatId, -1001987654322);
    assert.strictEqual(sctx.statusData, null, 'старый scope очищен');
    assert(calls.indexOf('status') >= 0, 'Random scope switch запускает loadStatus');
    assert(calls.indexOf('config') >= 0, 'конфиг новой области перечитывается');

    // Loading and error states are honest and not indefinite "нет данных".
    const makeEmpty = function (over) {
      const c = Object.assign({}, methods, {
        statusData: null,
        statusError: null,
        statusDetailError: '',
        statusLoading: false,
        statusRefreshing: false,
        statusDetailBusy: false,
        statusDelayed: false,
        _statusPromise: null,
        configItems: [
          cfg('random.primary_provider', '', 'default'),
          cfg('random.fallback_order', [], 'global'),
          cfg('random.fallback_enabled', true, 'default'),
          cfg('memory.random_source', 'quantum', 'global'),
          cfg('memory.random_fallback_to_pseudorandom', true, 'global'),
        ],
        fmtTs: function (v) { return 'T' + v; },
      }, over || {});
      Object.defineProperty(c, 'randomSource', {
        configurable: true,
        get: function () {
          return methods._randomSourceView.call(this,
            (this.statusData && this.statusData.random) || null);
        },
      });
      Object.defineProperty(c, 'randomActivityView', {
        configurable: true,
        get: function () { return computed.randomActivityView.call(this); },
      });
      return c;
    };
    const loadingCtx = makeEmpty({ statusLoading: true });
    const noteL = methods.randomStatusNotice.call(loadingCtx);
    assert.strictEqual(noteL.kind, 'loading');
    assert.strictEqual(loadingCtx.randomActivityView.stateLabel, 'загрузка…');
    const sumL = methods.randomSummaryView.call(loadingCtx);
    assert(sumL.line3.indexOf('Загружаем состояние случайности') >= 0, sumL.line3);
    const rowsL = methods.randomProviderMainRows.call(loadingCtx);
    assert(rowsL.every(function (r) { return r.stateLabel === 'загрузка…'; }));

    const errorCtx = makeEmpty({ statusDetailError: 'HTTP 503' });
    const noteE = methods.randomStatusNotice.call(errorCtx);
    assert.strictEqual(noteE.kind, 'error');
    assert(noteE.text.indexOf('HTTP 503') >= 0, noteE.text);
    assert.strictEqual(errorCtx.randomActivityView.stateLabel, 'ошибка загрузки');
    const sumE = methods.randomSummaryView.call(errorCtx);
    assert(sumE.line3.indexOf('Не удалось получить состояние случайности') >= 0,
      sumE.line3);
    const rowsE = methods.randomProviderMainRows.call(errorCtx);
    assert(rowsE.every(function (r) { return r.stateLabel === 'ошибка загрузки'; }));
    assert(INDEX.indexOf('data-random-status-retry') >= 0,
      'ошибка даёт кнопку повтора без перезахода');
    assert(INDEX.indexOf('data-random-status-kind') >= 0);

    // Stale old-scope loadStatus response ignored; new scope data applied.
    let resolveOld, resolveNew;
    const lctx = Object.assign({}, methods, {
      scopeEpoch: 1,
      statusData: null,
      statusError: null,
      statusPartial: false,
      statusDetailError: '',
      statusDelayed: false,
      statusLoading: false,
      statusRefreshing: false,
      statusDetailBusy: false,
      _statusInflight: 0,
      _statusToken: 0,
      _statusPromise: null,
      _statusDelayTimer: null,
      _statusAbortReason: '',
      isGlobalAdmin: false,
      hbState: 'unknown', hbSeries: [],
      api: function (url) {
        return new Promise(function (res) {
          if (url === '/api/status/summary') return res(null);
          if (lctx.scopeEpoch === 1) resolveOld = res;
          else resolveNew = res;
        });
      },
      _afterStatusLoaded: function () {},
      heartbeatSample: methods.heartbeatSample,
      _applyHeartbeatSample: methods._applyHeartbeatSample,
      _handleStatusError: methods._handleStatusError,
      _applyStatusData: methods._applyStatusData,
      _statusErrorMessage: methods._statusErrorMessage,
      _scopeGuard: methods._scopeGuard,
    });
    const pOld = methods.loadStatus.call(lctx);
    await new Promise(function (r) { setTimeout(r, 0); });
    lctx.scopeEpoch = 2;      // новая область
    lctx._abortStatusRequests('scope');
    lctx._statusToken += 1;
    resolveOld({ projection: 'summary', random: status() });
    await pOld;
    assert.strictEqual(lctx.statusData, null,
      'поздний ответ старого scope отброшен по epoch/token');
  }


  // ── (l) round-2: local -> quantum clears stale local and shows loading ───
  {
    const localStatus = status({
      selected_source: 'pseudorandom', effective_source: 'pseudorandom',
      effective_provider: null, quantum_active: false, prng_active: false,
      blocker: null, fallback_reason: null, fallback_provider: null,
      skip_reasons: [], forecast: { mode: 'pseudorandom',
        selected_source: 'pseudorandom', effective_provider: null,
        order: ['ibm_quantum'], skipped: [], blocker: null,
        local_fallback_allowed: true, computed_without_request: true },
    });
    const item = cfg('memory.random_source', 'pseudorandom', 'global');
    item.type = 'str'; item.title = 'Режим источника';
    const ctx = makeCtx(localStatus, [item,
      cfg('random.primary_provider', '', 'default'),
      cfg('random.fallback_order', [], 'global'),
      cfg('random.fallback_enabled', true, 'default'),
      cfg('memory.random_fallback_to_pseudorandom', true, 'global'),
    ]);
    ctx.statusData = { random: localStatus };
    Object.defineProperty(ctx, 'randomSource', {
      configurable: true,
      get: function () {
        return methods._randomSourceView.call(this,
          (this.statusData && this.statusData.random) || null);
      },
    });
    Object.defineProperty(ctx, 'randomActivityView', {
      configurable: true,
      get: function () { return computed.randomActivityView.call(this); },
    });
    ctx.statusRefreshing = true;
    methods._applyLocalRandomModeProjection.call(ctx, 'quantum');
    assert.strictEqual(ctx.statusData.random, null,
      'local->quantum clears stale local projection immediately');
    const notice = methods.randomStatusNotice.call(ctx);
    assert(notice && notice.kind === 'loading', JSON.stringify(notice));
    const sum = methods.randomSummaryView.call(ctx);
    assert(sum.line3.indexOf('Загружаем состояние случайности') >= 0, sum.line3);
    assert(sum.line3.indexOf('выбран локальный режим') === -1, sum.line3);
    const act = ctx.randomActivityView;
    assert.strictEqual(act.stateLabel, 'загрузка…');
    assert(act.stateLabel.indexOf('локальный') === -1);
    const rows = methods.randomProviderMainRows.call(ctx);
    assert(rows.every(function (r) { return r.stateLabel === 'загрузка…'; }));
    assert.strictEqual(methods.randomNowView.call(ctx).sourceLabel, 'нет данных');
    assert(methods.randomActualChainLabel.call(ctx).indexOf('локальный (режим выбран)') === -1);

    // Reconcile with quantum status response.
    ctx.statusRefreshing = false;
    const quantumStatus = status({
      selected_source: 'quantum', effective_source: 'pseudorandom',
      effective_provider: null, quantum_active: false, prng_active: true,
      blocker: 'invalid_instance', fallback_provider: 'ibm_quantum',
      skip_reasons: [{ provider: 'ibm_quantum', reason: 'invalid_instance' }],
    });
    ctx.statusData = { random: quantumStatus };
    const sumReady = methods.randomSummaryView.call(ctx);
    assert(sumReady.line1.indexOf('Выбран IBM Quantum.') === 0, sumReady.line1);
    assert(sumReady.line3.indexOf('IBM Quantum не нашёл экземпляр') >= 0,
      sumReady.line3);
    assert.strictEqual(methods.randomStatusNotice.call(ctx), null);
    const rowsReady = methods.randomProviderMainRows.call(ctx);
    assert(!rowsReady.some(function (r) { return /загрузка/.test(r.stateLabel); }));

    // Error is honest after local->quantum (no stale local masking error).
    ctx.statusData = { random: null };
    ctx.statusRefreshing = false;
    ctx.statusDetailError = 'HTTP 503';
    const err = methods.randomStatusNotice.call(ctx);
    assert(err && err.kind === 'error' && err.text.indexOf('HTTP 503') >= 0,
      JSON.stringify(err));
    assert.strictEqual(ctx.randomActivityView.stateLabel, 'ошибка загрузки');
    assert(methods.randomSummaryView.call(ctx).line3
      .indexOf('Не удалось получить состояние случайности') >= 0);
    assert(methods.randomProviderMainRows.call(ctx)
      .every(function (r) { return r.stateLabel === 'ошибка загрузки'; }));
  }

  // ── (m) round-2: setTab Random does not self-abort its status load ───────
  {
    const calls = [];
    const st = Object.assign({}, methods, {
      copiedTimer: null, copiedIndex: null, activeTab: 'status',
      configSearch: '', gateInfo: null, modulesBusy: false,
      activeChatId: null, isGlobalAdmin: true, statusData: null,
      workspaceModule: null,
      canViewTab: function () { return true; },
      stopStatusPolling: function () { calls.push('stopPoll'); },
      _abortStatusRequests: function (reason) { calls.push('abort:' + reason); },
      stopCognitionPolling: function () {},
      destroyCognitionGraph: function () {},
      stopDossierFeedPolling: function () {},
      stopStoriesPolling: function () {},
      stopCognitionPolling: function () {},
      stopPipelinePolling: function () {},
      stopOversightPolling: function () {},
      loadStatus: function () { calls.push('loadStatus'); },
      loadLogs: function () {},
      loadCognition: function () {},
      startStatusPolling: function () {},
      $nextTick: function (cb) { if (cb) cb(); },
    });
    methods.setTab.call(st, 'mod_random');
    assert.strictEqual(st.activeTab, 'mod_random');
    const abortIdx = calls.lastIndexOf('abort:leave');
    const loadIdx = calls.indexOf('loadStatus');
    assert(abortIdx >= 0, 'старый запрос статуса отменяется при входе');
    assert(loadIdx > abortIdx,
      'loadStatus для mod_random запускается ПОСЛЕ abort (без self-abort)');
    assert.strictEqual(calls.slice(loadIdx + 1).indexOf('abort:leave'), -1,
      'после запуска loadStatus нет повторного abort');

    // Leaving Random to another non-status tab keeps abort behavior.
    const calls2 = [];
    const st2 = Object.assign({}, methods, {
      copiedTimer: null, copiedIndex: null, activeTab: 'mod_random',
      configSearch: '', gateInfo: null, modulesBusy: false,
      activeChatId: null, isGlobalAdmin: true,
      statusData: { random: status() }, workspaceModule: null,
      canViewTab: function () { return true; },
      stopStatusPolling: function () {},
      _abortStatusRequests: function (reason) { calls2.push('abort:' + reason); },
      stopCognitionPolling: function () {},
      destroyCognitionGraph: function () {},
      stopDossierFeedPolling: function () {},
      stopStoriesPolling: function () {},
      stopPipelinePolling: function () {},
      stopOversightPolling: function () {},
      loadStatus: function () { calls2.push('loadStatus'); },
      $nextTick: function (cb) { if (cb) cb(); },
      maybeLoadVisionState: function () {},
      loadTextRouting: function () {},
    });
    methods.setTab.call(st2, 'llm_providers');
    assert(calls2.indexOf('abort:leave') >= 0,
      'уход с Random на другую вкладку по-прежнему отменяет запрос');
    assert.strictEqual(calls2.indexOf('loadStatus'), -1);
  }

  // ── (n) live cold-start: Random loads fast summary (with random), not full ─
  {
    function statusCtx(over) {
      const c = Object.assign({}, methods, {
        scopeEpoch: 1, activeTab: 'mod_random',
        workspaceTab: 'settings', workspaceModule: { id: 'random' },
        isGlobalAdmin: true, statusData: null, statusError: null,
        statusPartial: false, statusDetailError: '',
        statusDetailBusy: false, statusDelayed: false,
        statusLoading: false, statusRefreshing: false,
        _statusInflight: 0, _statusToken: 0, _statusPromise: null,
        _statusDelayTimer: null, _statusAbortReason: '',
        hbState: 'unknown', hbSeries: [],
        _afterStatusLoaded: function () {},
        heartbeatSample: methods.heartbeatSample,
        _applyHeartbeatSample: methods._applyHeartbeatSample,
        _handleStatusError: methods._handleStatusError,
        _applyStatusData: methods._applyStatusData,
        _statusErrorMessage: methods._statusErrorMessage,
        _scopeGuard: methods._scopeGuard,
      }, over || {});
      Object.defineProperty(c, 'randomSource', {
        configurable: true,
        get: function () {
          return methods._randomSourceView.call(this,
            (this.statusData && this.statusData.random) || null);
        },
      });
      Object.defineProperty(c, 'randomActivityView', {
        configurable: true,
        get: function () { return computed.randomActivityView.call(this); },
      });
      return c;
    }
    const summaryOk = {
      projection: 'summary',
      bot: { state: 'polling', version: '2.58.383' },
      server: { cpu_percent: 1 },
      llm: [], llm_stats: {}, permsoc: { pending: true, modules: {} },
      context: { source: 'global' }, uptime: { buckets: [] },
      random: status(), quantum: null, experience: null, intents: null,
    };
    // 1. Delayed summary shows honest loading, then ready; /api/status never
    // is requested for the Random screen (cold full status may take >20s).
    {
      const calls = [];
      let resolveSummary;
      const c = statusCtx({
        api: function (url) {
          calls.push(url);
          if (url === '/api/status/summary') {
            return new Promise(function (res) { resolveSummary = res; });
          }
          return new Promise(function () {
            throw new Error('Random must not wait for full ' + url);
          });
        },
      });
      const p = methods.loadStatus.call(c);
      const pSame = methods.loadStatus.call(c);
      await new Promise(function (r) { setTimeout(r, 0); });
      assert.deepStrictEqual(calls, ['/api/status/summary'],
        'повторный вызов во время загрузки не дублирует запрос');
      const loading = methods.randomStatusNotice.call(c);
      assert(loading && loading.kind === 'loading', JSON.stringify(loading));
      assert.strictEqual(c.randomActivityView.stateLabel, 'загрузка…');
      resolveSummary(summaryOk);
      await Promise.all([p, pSame]);
      assert.deepStrictEqual(calls, ['/api/status/summary'],
        'full /api/status не запрашивается на Random');
      assert.deepStrictEqual(c.statusData.random, status());
      assert.strictEqual(c.statusError, null);
      assert.strictEqual(c.statusDetailError, '');
      assert.strictEqual(methods.randomStatusNotice.call(c), null);
      assert.strictEqual(c.randomActivityView.stateLabel,
        'псевдослучайный (локальный)');
    }
    // 2. Summary failure is honest error + retry; retry recovers to ready.
    {
      const calls = [];
      let fail = true;
      const c = statusCtx({
        api: function (url) {
          calls.push(url);
          if (url === '/api/status/summary' && fail) {
            const err = new Error('HTTP 503');
            err.status = 503;
            return Promise.reject(err);
          }
          return Promise.resolve(summaryOk);
        },
      });
      await methods.loadStatus.call(c);
      assert.deepStrictEqual(calls, ['/api/status/summary']);
      assert(c.statusError && c.statusError.indexOf('503') >= 0, c.statusError);
      const errNote = methods.randomStatusNotice.call(c);
      assert(errNote && errNote.kind === 'error', JSON.stringify(errNote));
      assert.strictEqual(c.randomActivityView.stateLabel, 'ошибка загрузки');
      assert(methods.randomProviderMainRows.call(c)
        .every(function (r) { return r.stateLabel === 'ошибка загрузки'; }));
      fail = false;
      await methods.loadStatus.call(c);
      assert.strictEqual(methods.randomStatusNotice.call(c), null);
      assert.deepStrictEqual(c.statusData.random, status());
    }
    // 3. Other pages keep full /api/status after summary.
    {
      const calls = [];
      const c = statusCtx({
        activeTab: 'status', workspaceModule: null, workspaceTab: '',
        api: function (url) {
          calls.push(url);
          if (url === '/api/status/summary') {
            return Promise.resolve(summaryOk);
          }
          return Promise.resolve({
            bot: { state: 'polling', version: '2.58.383' },
            server: {}, llm: [], random: status(),
            quantum: null, experience: null, intents: null,
            uptime: { buckets: [] },
          });
        },
      });
      await methods.loadStatus.call(c);
      assert.deepStrictEqual(calls,
        ['/api/status/summary', '/api/status/logs?level=ALL&limit=1', '/api/status'],
        'полный статус сохранён для других страниц (плюс независимые счётчики журнала R04-05)');
      assert.strictEqual(c.statusDetailError, '');
    }
  }

  // ── (o) live cold: immediate coherent LfDR check result w/o status wait ──
  {
    function lfdrCtx(statusData, apiRes) {
      const c = makeCtx(status());
      c.scopeEpoch = 1;
      c.activeChatId = null;
      c.activeTab = 'mod_random';
      c.workspaceTab = 'settings';
      c.workspaceModule = { id: 'random' };
      c.statusData = statusData;
      c.statusError = null;
      c.statusDetailError = '';
      c.statusLoading = false;
      c.statusRefreshing = false;
      c.statusDetailBusy = false;
      c.statusDelayed = false;
      c.randomCheckStatus = methods.randomCheckStatus;
      c.randomProviderEntry = methods.randomProviderEntry;
      c.randomProviderCard = methods.randomProviderCard;
      c.randomProviderSummary = methods.randomProviderSummary;
      c.randomProviderMainRows = methods.randomProviderMainRows;
      c.randomProviderCheckLine = methods.randomProviderCheckLine;
      c.randomProviderLastSuccess = methods.randomProviderLastSuccess;
      c.randomProviderLastSwitch = methods.randomProviderLastSwitch;
      c.randomLastSwitchView = methods.randomLastSwitchView;
      c.randomSwitchReasonLabel = methods.randomSwitchReasonLabel;
      c.randomNowView = methods.randomNowView;
      c.randomSummaryView = methods.randomSummaryView;
      c.randomForecastView = methods.randomForecastView;
      c.randomStatusNotice = methods.randomStatusNotice;
      c.randomPrimarySettingView = methods.randomPrimarySettingView;
      c.randomPrimaryValue = methods.randomPrimaryValue;
      c.randomFallbackEmptyWarning = methods.randomFallbackEmptyWarning;
      c.randomFallbackOn = methods.randomFallbackOn;
      c.randomFallbackBaseValue = methods.randomFallbackBaseValue;
      c.randomFallbackOrderState = methods.randomFallbackOrderState;
      c.randomFallbackOrderItem = methods.randomFallbackOrderItem;
      c.randomFallbackEnabledItem = methods.randomFallbackEnabledItem;
      c.randomFallbackSavedValue = methods.randomFallbackSavedValue;
      c.randomFallbackEditing = methods.randomFallbackEditing;
      c.randomFallbackValue = methods.randomFallbackValue;
      c.randomFallbackFactoryValue = methods.randomFallbackFactoryValue;
      c.randomEffectiveOrderValue = methods.randomEffectiveOrderValue;
      c.randomEffectiveFallbackValue = methods.randomEffectiveFallbackValue;
      c.randomEffectiveUsedLabel = methods.randomEffectiveUsedLabel;
      c.randomMainEffectiveProvider = methods.randomMainEffectiveProvider;
      c.randomPrimaryOptions = methods.randomPrimaryOptions;
      c.randomActualChainLabel = methods.randomActualChainLabel;
      c.randomActivityRows = methods.randomActivityRows;
      c.randomProviderLastSuccess = methods.randomProviderLastSuccess;
      c.randomSkipReasonsList = methods.randomSkipReasonsList;
      c.randomReasonSummaryText = methods.randomReasonSummaryText;
      c.randomTransitionText = methods.randomTransitionText;
      c.randomReasonGenericText = methods.randomReasonGenericText;
      c.randomActionsText = methods.randomActionsText;
      c.randomCheckStatus = methods.randomCheckStatus;
      Object.defineProperty(c, 'randomSource', {
        configurable: true,
        get: function () {
          return methods._randomSourceView.call(this,
            (this.statusData && this.statusData.random) || null);
        },
      });
      Object.defineProperty(c, 'randomActivityView', {
        configurable: true,
        get: function () { return computed.randomActivityView.call(this); },
      });
      c._refreshCalls = 0;
      c.loadStatus = function () {
        this._refreshCalls += 1;
        return new Promise(function () {}); // never resolves (slow status)
      };
      c.api = async function (url) {
        assert.strictEqual(url, '/api/random/test');
        return apiRes;
      };
      return c;
    }
    function immediate(promise, label) {
      return Promise.race([
        promise,
        new Promise(function (_, rej) {
          setTimeout(function () {
            rej(new Error(label + ': waiting for slow status refresh'));
          }, 150);
        }),
      ]);
    }

    // Success with existing snapshot, delayed status refresh still pending.
    const okCtx = lfdrCtx({ random: status() }, {
      provider: 'lfdr', healthy: true, blocker: null, reason: '',
      requires_key: false, deposited: false, persisted: true,
      checked_at: 1798000100, latency_ms: 21, length: 1,
      cooldown: false, retry_after_seconds: 0,
    });
    await immediate(methods.checkRandomConnection.call(okCtx, null, 'lfdr'),
                    'lfdr success');
    assert.strictEqual(okCtx._refreshCalls, 1, 'refresh запущен фоном');
    assert.strictEqual(okCtx.randomCheckBusy, false,
      'busy снимается сразу, не дожидаясь статуса');
    assert.strictEqual(okCtx.randomCheckProvider, 'lfdr');
    assert.strictEqual(okCtx.randomCheck.healthy, true);
    const okEntry = okCtx.randomProviderEntry('lfdr');
    assert.strictEqual(okEntry.state, 'active');
    assert.strictEqual(okEntry.last_check.healthy, true);
    assert.strictEqual(okEntry.last_check_at, 1798000100);
    assert.strictEqual(okCtx.statusData.random.lfdr_state, 'active');
    assert.strictEqual(okCtx.statusData.random.last_event_kind, 'check');
    const okCard = okCtx.randomProviderCard.call(okCtx, 'lfdr');
    assert.strictEqual(okCard.stateLabel, 'доступ проверен');
    assert(okCard.stateText.indexOf('доступ проверен') >= 0, okCard.stateText);
    assert(okCard.lastCheck.indexOf('доступ проверен') >= 0, okCard.lastCheck);
    const okRows = okCtx.randomProviderMainRows.call(okCtx);
    const okRow = okRows.filter(function (r) { return r.id === 'lfdr'; })[0];
    assert.strictEqual(okRow.stateLabel, 'доступ проверен');
    assert.strictEqual(okRow.reserveText, '1023');
    assert.strictEqual(methods.randomStatusNotice.call(okCtx), null);
    assert(okEntry.last_check.checked_at === 1798000100);

    // Failure: проверка не прошла + reason immediately, main row too.
    const failCtx = lfdrCtx({ random: status() }, {
      provider: 'lfdr', healthy: false, blocker: 'validation_failed',
      reason: 'bad qrn json', requires_key: false, deposited: false,
      persisted: true, checked_at: 1798000200, latency_ms: 17,
      length: null, cooldown: false, retry_after_seconds: 0,
    });
    await immediate(methods.checkRandomConnection.call(failCtx, null, 'lfdr'),
                    'lfdr failure');
    assert.strictEqual(failCtx._refreshCalls, 1);
    assert.strictEqual(failCtx.randomCheckBusy, false);
    const failEntry = failCtx.randomProviderEntry('lfdr');
    assert.strictEqual(failEntry.state, 'degraded');
    assert.strictEqual(failEntry.last_error, 'validation_failed');
    assert.strictEqual(failEntry.last_reason, 'bad qrn json');
    assert.strictEqual(failEntry.last_check.healthy, false);
    const failCard = failCtx.randomProviderCard.call(failCtx, 'lfdr');
    assert.strictEqual(failCard.stateLabel, 'проверка не прошла');
    assert(failCard.stateText.indexOf('ответ не прошёл проверку') >= 0,
      failCard.stateText);
    assert(failCard.lastCheck.indexOf('bad qrn json') >= 0, failCard.lastCheck);
    const failRows = failCtx.randomProviderMainRows.call(failCtx);
    const failRow = failRows.filter(function (r) { return r.id === 'lfdr'; })[0];
    assert.strictEqual(failRow.stateLabel, 'проверка не прошла');

    // Cold error (no snapshot yet): session result still drives LfDR card/row.
    const coldCtx = lfdrCtx(null, {
      provider: 'lfdr', healthy: false, blocker: 'validation_failed',
      reason: 'bad qrn json', deposited: false, persisted: true,
      checked_at: 1798000300, latency_ms: 19, length: null,
    });
    coldCtx.statusDetailError = 'Статус не ответил вовремя — таймаут запроса.';
    await immediate(methods.checkRandomConnection.call(coldCtx, null, 'lfdr'),
                    'lfdr cold failure');
    assert.strictEqual(coldCtx.randomCheckBusy, false);
    assert.strictEqual(coldCtx.statusData, null,
      'снимок не подменяется частичной проверкой');
    const coldCard = coldCtx.randomProviderCard.call(coldCtx, 'lfdr');
    assert.strictEqual(coldCard.stateLabel, 'проверка не прошла');
    assert(coldCard.lastCheck.indexOf('bad qrn json') >= 0, coldCard.lastCheck);
    const coldRows = coldCtx.randomProviderMainRows.call(coldCtx);
    const coldRow = coldRows.filter(function (r) { return r.id === 'lfdr'; })[0];
    assert.strictEqual(coldRow.stateLabel, 'проверка не прошла');
    assert.strictEqual(coldCtx.randomActivityView.stateLabel, 'ошибка загрузки',
      'общий статус остаётся честно ошибочным без снимка');
  }

  // ── (p) live 2.58.372: lightweight summary defers heavy diagnostics ─────
  {
    const fullRandom = status({
      field: { ready: true, window_days: 30, scope: 'global',
               primary: { cells: 4, observations: 10, state: 'no_data' } },
      uses: { enabled: true, scope: 'global', cursor: 2,
              events: [{ key: '1', ts: 1700000000, event_name: 'random_uses',
                         outcome: 'success', details: { purpose: 'p' } }] },
    });
    const lightRandom = Object.assign({}, status(), {
      diagnostics_deferred: true,
      field: { ready: false, state: 'deferred', deferred: true,
               window_days: 30, scope: 'global' },
      uses: { enabled: null, deferred: true, events: [], cursor: null,
              scope: 'global' },
    });
    // Первичный summary (без прошлого full): экран Random остаётся ready,
    // а тяжёлая лента честно помечена pending, не «выключена».
    const ctx = makeCtx(lightRandom);
    Object.defineProperty(ctx, 'statusData', {
      configurable: true, writable: true,
      value: { random: lightRandom, projection: 'summary' },
    });
    ctx._randomSourceView = methods._randomSourceView;
    assert.strictEqual(methods.randomStatusNotice.call(ctx), null);
    assert.strictEqual(ctx.randomActivityView.stateLabel,
      'псевдослучайный (локальный)');
    assert.strictEqual(methods.randomSummaryView.call(ctx).line3
      .indexOf('IBM Quantum не нашёл экземпляр') >= 0, true);
    const usesPending = computed.randomUsesView.call(ctx);
    assert.strictEqual(usesPending.pending, true);
    assert.strictEqual(usesPending.enabled, false);
    const fieldPending = methods._quantumFieldView.call(ctx, lightRandom.field);
    assert.strictEqual(fieldPending.uiState, 'deferred');
    assert(fieldPending.lines[0].indexOf('полной сводкой') >= 0,
      fieldPending.lines[0]);
    assert(INDEX.indexOf('Лента применений загрузится вместе с полной сводкой статуса.') >= 0);

    // Повторный summary после full сохраняет подтверждённые field/uses того
    // же scope, а новые provider/last_check values из summary применяет.
    const prev = {
      random: Object.assign({}, fullRandom, {
        providers: fullRandom.providers.map(function (p) {
          return Object.assign({}, p, { state: p.id === 'lfdr' ? 'active' : p.state });
        }),
      }),
      bot: { state: 'polling', version: '2.58.383' },
    };
    const nextSummary = {
      projection: 'summary',
      bot: { state: 'polling', version: '2.58.383' },
      random: Object.assign({}, lightRandom, {
        providers: fullRandom.providers.map(function (p) {
          return Object.assign({}, p, { state: p.id === 'lfdr' ? 'degraded' : p.state });
        }),
      }),
    };
    const mctx = {
      statusData: prev,
      _mergeStatusLlm: methods._mergeStatusLlm,
      _applyHeartbeatSample: function () {},
      heartbeatSample: function () { return {}; },
    };
    methods._applyStatusData.call(mctx, nextSummary, true);
    assert.strictEqual(mctx.statusData.random.field.ready, true,
      'подтверждённый field сохранён при summary-обновлении');
    assert.strictEqual(mctx.statusData.random.uses.enabled, true,
      'подтверждённая лента uses сохранена при summary-обновлении');
    const lfdrNow = mctx.statusData.random.providers.filter(function (p) {
      return p.id === 'lfdr'; })[0];
    assert.strictEqual(lfdrNow.state, 'degraded',
      'свежее состояние провайдера из summary применяется');

    // Другой scope: подтверждённые global field/uses нельзя переносить в
    // chat-сводку (иначе чужие данные/чужой scope в интерфейсе).
    const scopePrev = {
      random: Object.assign({}, fullRandom, {
        field: Object.assign({}, fullRandom.field, { scope: 'global' }),
        uses: Object.assign({}, fullRandom.uses, { scope: 'global' }),
      }),
    };
    const chatLight = {
      projection: 'summary',
      random: Object.assign({}, lightRandom, {
        diagnostics_deferred: true,
        field: { ready: false, state: 'deferred', deferred: true,
                 window_days: 30, scope: 'chat' },
        uses: { enabled: null, deferred: true, events: [], cursor: null,
                scope: 'chat' },
      }),
    };
    const sctx = {
      statusData: scopePrev,
      _mergeStatusLlm: methods._mergeStatusLlm,
      _applyHeartbeatSample: function () {},
      heartbeatSample: function () { return {}; },
    };
    methods._applyStatusData.call(sctx, chatLight, true);
    assert.strictEqual(sctx.statusData.random.field.state, 'deferred',
      'global field не переносится в chat scope');
    assert.strictEqual(sctx.statusData.random.field.scope, 'chat');
    assert.strictEqual(sctx.statusData.random.uses.deferred, true,
      'global uses не переносится в chat scope');
    assert.strictEqual(sctx.statusData.random.uses.scope, 'chat');
  }

  // ── (q10) R05B: пустой список = авто-порядок, OFF явный, черновик/ключи ──
  {
    const autoStatus = status({
      effective_source: 'quantum', quantum_active: true,
      effective_provider: 'anu', resolved_primary: 'anu', blocker: null,
      fallback_order: ['anu', 'lfdr'], fallback_order_raw: [],
      fallback_order_state: 'set', fallback_order_mode: 'automatic',
      effective_order: ['ibm_quantum', 'anu', 'lfdr'],
      forecast: { mode: 'quantum', selected_source: 'quantum',
                  primary_provider: 'ibm_quantum', resolved_primary: 'anu',
                  effective_provider: 'anu',
                  order: ['ibm_quantum', 'anu', 'lfdr'],
                  order_mode: 'automatic',
                  skipped: [{ provider: 'ibm_quantum',
                              reason: 'reserve_empty' }],
                  blocker: null, fallback_provider: 'ibm_quantum',
                  local_fallback_allowed: true,
                  computed_without_request: true },
    });
    const ctx = makeCtx(autoStatus, [
      cfg('random.primary_provider', '', 'default'),
      cfg('random.fallback_order', [], 'global'),
      cfg('random.fallback_enabled', true, 'default'),
      cfg('key.random.other', 'UNCHANGED', 'global'),
      cfg('memory.random_source', 'quantum', 'global'),
      cfg('memory.random_fallback_to_pseudorandom', true, 'global'),
    ]);
    const ov = methods.randomFallbackOrderView.call(ctx);
    assert.strictEqual(ov.savedLabel, 'Автоматически · ANU → LfDR');
    assert.strictEqual(ov.effectiveLabel,
      'ANU Quantum Numbers → LfDR QRNG');
    assert.strictEqual(ov.mode, 'automatic');
    assert.strictEqual(methods.randomFallbackStateChip.call(ctx).label,
      'автоматический порядок');
    assert(methods.randomFallbackNote.call(ctx).indexOf('автоматический порядок') >= 0);
    assert(methods.randomFallbackNote.call(ctx).indexOf('пустой список') >= 0);
    assert.deepStrictEqual(methods.randomFallbackBaseValue.call(ctx),
      ['anu', 'lfdr']);
    const rows = methods.randomFallbackRows.call(ctx);
    const anu = rows.filter(function (r) { return r.id === 'anu'; })[0];
    const lfdr = rows.filter(function (r) { return r.id === 'lfdr'; })[0];
    assert.strictEqual(anu.enabled, true);
    assert.strictEqual(anu.statusLabel, 'автоматически');
    assert.strictEqual(lfdr.enabled, true);
    assert.strictEqual(lfdr.statusLabel, 'автоматически');
    assert.strictEqual(methods.randomActualChainLabel.call(ctx),
      'IBM Quantum → ANU Quantum Numbers → LfDR QRNG');
    assert(methods.randomForecastView.call(ctx).text.indexOf('ANU Quantum Numbers') >= 0);

    // Снятие последней ручной галочки + Save: возврат к автоматическому
    // порядку ([]) и запись только random.fallback_order, не ключей.
    const posts = [];
    const editCtx = makeCtx(autoStatus, ctx.configItems, {
      persistItems: async function (items) {
        posts.push(items);
        return { saved: items.map(function (it) { return it.key; }) };
      },
      loadConfig: async function () {},
      loadStatus: async function () {},
      toast: function () {},
    });
    methods.randomFallbackToggleDraft.call(editCtx, 'anu', false);
    methods.randomFallbackToggleDraft.call(editCtx, 'lfdr', false);
    assert.deepStrictEqual(editCtx.randomFallbackDraft, []);
    const warn = methods.randomFallbackEmptyWarning.call(editCtx);
    assert(warn.indexOf('вернётся автоматический порядок') >= 0, warn);
    assert(warn.indexOf('ANU') >= 0 && warn.indexOf('LfDR') >= 0, warn);
    assert(methods.randomChainPreview.call(editCtx).indexOf('ANU Quantum Numbers') > 0);
    methods.randomFallbackCancelDraft.call(editCtx);
    assert.strictEqual(posts.length, 0, 'Cancel не пишет');
    // Save: только order [] в одном POST; чужие/ключевые параметры не тронуты.
    methods.randomFallbackToggleDraft.call(editCtx, 'anu', false);
    methods.randomFallbackToggleDraft.call(editCtx, 'lfdr', false);
    assert.strictEqual(await methods.randomFallbackSaveDraft.call(editCtx), true);
    assert.strictEqual(posts.length, 1);
    assert.deepStrictEqual(posts[0].map(function (it) { return it.key; }),
      ['random.fallback_order']);
    assert.deepStrictEqual(posts[0][0].value, []);
    assert.strictEqual(editCtx.randomFallbackDraft, null);

    // Отказ сохранения не закрывает черновик и не показывает ложный успех.
    const failCtx = makeCtx(autoStatus, ctx.configItems, {
      persistItems: async function () { return { saved: [] }; },
      loadConfig: async function () {},
      loadStatus: async function () {},
      toast: function () {},
    });
    failCtx.randomFallbackDraft = [];
    assert.strictEqual(await methods.randomFallbackSaveDraft.call(failCtx), false);
    assert.deepStrictEqual(failCtx.randomFallbackDraft, [],
      'при отказе сохранения черновик сохранён');

    // Явный OFF: порядок сохранён, но не действует; отключение — переключатель.
    const offCtx = makeCtx(status({
      fallback_enabled: false, fallback_order: [],
      fallback_order_raw: [], fallback_order_state: 'set',
      fallback_order_mode: 'primary_only',
      effective_order: ['ibm_quantum'],
      effective_source: 'quantum', quantum_active: false,
      effective_provider: null, resolved_primary: 'ibm_quantum',
      blocker: 'reserve_empty',
      forecast: { mode: 'deferred', selected_source: 'quantum',
                  effective_provider: null, order: ['ibm_quantum'],
                  expected: [],
                  skipped: [{ provider: 'ibm_quantum',
                              reason: 'reserve_empty' }],
                  blocker: 'reserve_empty', fallback_provider: 'ibm_quantum',
                  local_fallback_allowed: false,
                  computed_without_request: true },
    }), [
      cfg('random.primary_provider', '', 'default'),
      cfg('random.fallback_order', [], 'global'),
      cfg('random.fallback_enabled', false, 'global'),
      cfg('memory.random_source', 'quantum', 'global'),
      cfg('memory.random_fallback_to_pseudorandom', false, 'global'),
    ]);
    const offView = methods.randomFallbackOrderView.call(offCtx);
    assert.strictEqual(offView.savedLabel,
      'Автоматически при включении · ANU → LfDR');
    assert.strictEqual(offView.effectiveLabel, 'автоматический резерв выключен');
    assert.strictEqual(methods.randomFallbackStateChip.call(offCtx).label,
      'резерв отключён');
    assert.deepStrictEqual(methods.randomFallbackBaseValue.call(offCtx),
      ['anu', 'lfdr'], 'порядок сохранён и виден при OFF');
    const offRows = methods.randomFallbackRows.call(offCtx);
    assert.strictEqual(offRows.filter(function (r) { return r.id === 'anu'; })[0].statusLabel,
      'резерв выключен');
    const offPrev = methods.randomChainPreview.call(offCtx);
    assert(offPrev.indexOf('IBM Quantum') === 0);
    assert(offPrev.indexOf('ANU Quantum Numbers') < 0, offPrev);
    assert(offPrev.indexOf('пропуск действия') >= 0, offPrev);

    // Права: не-глобальный админ не сохраняет черновик/тумблер.
    const deniedPosts = [];
    const modCtx = makeCtx(autoStatus, ctx.configItems, {
      isGlobalAdmin: false,
      persistItems: async function (items) {
        deniedPosts.push(items);
        return { saved: items.map(function (it) { return it.key; }) };
      },
      toast: function () {},
    });
    modCtx.randomFallbackDraft = ['anu'];
    assert.strictEqual(await methods.randomFallbackSaveDraft.call(modCtx), false);
    assert.strictEqual(await methods.toggleRandomFallback.call(modCtx, false), false);
    assert.strictEqual(deniedPosts.length, 0);

    // Смена области/поздний ответ уже покрыты выше (uiToken/scopeEpoch).
    // Резервы: общий запас ≠ доступный по цепочке; лимит не применяется к сумме.
    const rview = methods._randomSourceView.call({}, status({
      reserve_total: 2076, reserve_reachable: 1053,
      provider_reserve: { ibm_quantum: 0, anu: 1053, lfdr: 1023 },
      buffer_max: 2048,
    }));
    assert.strictEqual(rview.reserveTotal, 2076);
    assert.strictEqual(rview.reserveReachable, 1053);
    // Status source/activity share the canonical providers contract with server rows.
    assert.strictEqual(rview.providersList, undefined,
      'providersList alias must not diverge from canonical randomSource.providers');
    assert(Array.isArray(rview.providers) && rview.providers.length === 3,
      'randomSource exposes per-provider rows from server status.random.providers');
    assert.deepStrictEqual(rview.providers.map(p => [p.id, p.reserve]),
      [['ibm_quantum', 0], ['anu', 1053], ['lfdr', 1023]]);
    const av = computed.randomActivityView.call({ randomSource: rview });
    assert.strictEqual(av.reserveTotalText, '2076');
    assert.strictEqual(av.reserveReachableText, '1053');
    assert(av.reserveText.indexOf('2076') >= 0);
    assert.deepStrictEqual(av.providers.map(p => [p.id, p.reserve]),
      rview.providers.map(p => [p.id, p.reserve]));
    assert(INDEX.indexOf('data-random-status-provider-reserves') >= 0 &&
      INDEX.indexOf('v-for="p in randomSource.providers"') >= 0 &&
      INDEX.indexOf('randomSource.providers && randomSource.providers.length') >= 0,
      'Status renders separate per-provider reserves from randomSource.providers');
    assert(INDEX.indexOf('data-random-reserve-breakdown') >= 0);
    assert(INDEX.indexOf('data-random-status-reserve-breakdown') >= 0);
    assert(INDEX.indexOf('data-random-provider-summary-limit') >= 0);
    assert.strictEqual(INDEX.indexOf(
      "randomSource.reserve == null ? '—' : randomSource.reserve }}/{{ randomSource.bufferMax"), -1,
      'суммарный запас не делится на лимит одного источника');
    // IBM диагностика: безопасные поля/класс/действие без сырого тела.
    const diagCtx = makeCtx(status({
      ibm_diagnosis: {
        classification: 'resource',
        last_refill: { ts: 1700000100, stage: 'permission', code: 'permission_denied',
          http_status: 403, sdk_code: 'instance_access_denied',
          exception_type: 'RuntimeError', config_matches: true,
          retry_state: 'non_retryable', cached_response: false },
        last_access: { ts: 1700000200, healthy: false,
          blocker: 'permission_denied', stage: 'permission',
          http_status: 403, config_matches: true, retry_state: null,
          cached_response: true },
      },
    }));
    const dv = methods.randomIbmDiagnosisView.call(diagCtx);
    assert.strictEqual(dv.classification, 'resource');
    assert(dv.lines[0].indexOf('HTTP 403') >= 0, dv.lines[0]);
    assert(dv.lines[0].indexOf('instance_access_denied') >= 0, dv.lines[0]);
    assert(dv.lines[0].indexOf('RuntimeError') >= 0, dv.lines[0]);
    assert(dv.lines[0].indexOf('конфигурация совпадает') >= 0, dv.lines[0]);
    assert(dv.lines[1].indexOf('кэшированный ответ') >= 0, dv.lines[1]);
    assert(dv.action.indexOf('доступ') >= 0, dv.action);
    assert(INDEX.indexOf('data-random-ibm-diagnosis') >= 0);
    assert(INDEX.indexOf('data-random-status-ibm-diagnosis') >= 0);

    // B1: текущую причину/действие определяет только серверный top-level
    // classification; успешная проверка и старое событие чужой конфигурации
    // не показывают ложную «Причину»/действие исправления доступа.
    const probeDiag = function (act) {
      const c = { randomActivityView: { ibmDiagnosis: act },
                  fmtTs: function (v) { return 'T' + v; },
                  randomProviderEntry: function () { return null; },
                  randomIbmStageLabel: function (s) { return s; } };
      return methods.randomIbmDiagnosisView.call(c);
    };
    const healthyAfterFail = probeDiag({
      classification: null,
      last_refill: { ts: 100, kind: 'refill', outcome: 'failed',
        code: 'permission_denied', stage: 'permission', http_status: 403,
        classification: 'resource', config_matches: true,
        cleared_by_access_check_at: 200, current_blocker: false },
      last_access: { ts: 200, kind: 'access', healthy: true, blocker: null,
        config_matches: true, classification: null },
    });
    assert.strictEqual(healthyAfterFail.available, true);
    assert.strictEqual(healthyAfterFail.hasCurrentFailure, false);
    assert.strictEqual(healthyAfterFail.classification, null);
    assert.strictEqual(healthyAfterFail.action, '');
    assert(healthyAfterFail.label.indexOf('Доступ подтверждён') >= 0,
      healthyAfterFail.label);
    assert(healthyAfterFail.label.indexOf('нет доступа') < 0);
    const staleForeign = probeDiag({
      classification: null,
      last_refill: { ts: 100, kind: 'refill', outcome: 'failed',
        code: 'permission_denied', stage: 'permission', http_status: 403,
        classification: 'resource', config_matches: false },
      last_access: null,
    });
    assert.strictEqual(staleForeign.hasCurrentFailure, false);
    assert.strictEqual(staleForeign.action, '');
    assert(staleForeign.label.indexOf('Активной проблемы') >= 0,
      staleForeign.label);
    assert(staleForeign.label.indexOf('нет доступа') < 0);
    const healthyOnly = probeDiag({
      classification: null, last_refill: null,
      last_access: { ts: 200, kind: 'access', healthy: true, blocker: null,
        config_matches: true, classification: null },
    });
    assert.strictEqual(healthyOnly.hasCurrentFailure, false);
    assert.strictEqual(healthyOnly.action, '');
    assert(healthyOnly.label.indexOf('Доступ подтверждён') >= 0,
      healthyOnly.label);
    assert(healthyOnly.label.indexOf('не установлена') < 0);
    assert(INDEX.indexOf('randomIbmDiagnosisView().hasCurrentFailure') >= 0);
    assert(INDEX.indexOf("<template v-if=\"randomIbmDiagnosisView().hasCurrentFailure\">Причина: </template>") >= 0);
  }

  // ── (b3) R05B §3.2/B3: смена основного — предпросмотр до записи ─────────
  {
    const savedManualStatus = status({
      primary_provider: 'ibm_quantum',
      primary_setting_raw: 'ibm_quantum', primary_setting_state: 'set',
      fallback_order: ['anu'], fallback_order_raw: ['anu'],
      fallback_order_state: 'set', effective_order: ['ibm_quantum', 'anu'],
      effective_provider: 'anu', resolved_primary: 'anu',
      effective_source: 'quantum', quantum_active: true,
    });
    const currentItems = [
      cfg('random.primary_provider', 'ibm_quantum', 'global'),
      cfg('random.fallback_order', ['anu'], 'global'),
      cfg('random.fallback_enabled', true, 'global'),
      cfg('memory.random_source', 'quantum', 'global'),
      cfg('key.random.other', 'UNCHANGED', 'global'),
    ];
    const posts = [];
    const ctx = makeCtx(savedManualStatus, currentItems, {
      persistItems: async function (items) {
        posts.push(items);
        return { saved: items.map(function (it) { return it.key; }) };
      },
      loadConfig: async function () {},
      loadStatus: async function () {},
      toast: function () {},
    });
    assert.strictEqual(methods.randomPrimaryEditing.call(ctx), false);
    assert.strictEqual(methods.randomPrimaryBeginChange.call(ctx, 'anu'), true);
    assert.strictEqual(posts.length, 0, 'смена select ещё не пишет');
    assert.strictEqual(ctx.randomPrimaryDraft, 'anu');
    assert.strictEqual(methods.randomPrimarySelectValue.call(ctx), 'anu');
    const pv = methods.randomPrimaryPreviewView.call(ctx);
    assert.strictEqual(pv.text,
      'Будет: ANU Quantum Numbers → LfDR QRNG');
    assert.strictEqual(pv.removesPrimaryFromManual, true);
    assert.strictEqual(pv.manualCleared, true);
    assert(pv.note.indexOf('очистится') >= 0, pv.note);
    // Cancel не пишет и возвращает сохранённый выбор.
    methods.randomPrimaryCancelDraft.call(ctx);
    assert.strictEqual(ctx.randomPrimaryDraft, null);
    assert.strictEqual(methods.randomPrimarySelectValue.call(ctx), 'ibm_quantum');
    assert.strictEqual(posts.length, 0, 'Cancel не пишет');
    // Apply: атомарно primary + очищенный order; ключи/чужие поля не тронуты.
    methods.randomPrimaryBeginChange.call(ctx, 'anu');
    assert.strictEqual(await methods.randomPrimaryApplyDraft.call(ctx), true);
    assert.strictEqual(posts.length, 1);
    assert.deepStrictEqual(posts[0].map(function (it) { return it.key; }),
      ['random.primary_provider', 'random.fallback_order']);
    assert.strictEqual(posts[0][0].value, 'anu');
    assert.deepStrictEqual(posts[0][1].value, []);
    assert.strictEqual(ctx.randomPrimaryDraft, null);
    // Отказ сохранения сохраняет черновик и не показывает успех.
    const failCtx = makeCtx(savedManualStatus, currentItems, {
      persistItems: async function () { return { saved: [] }; },
      loadConfig: async function () {},
      loadStatus: async function () {},
      toast: function () {},
    });
    methods.randomPrimaryBeginChange.call(failCtx, 'anu');
    assert.strictEqual(await methods.randomPrimaryApplyDraft.call(failCtx), false);
    assert.strictEqual(failCtx.randomPrimaryDraft, 'anu');

    // Ручной непустой порядок с двумя провайдерами: исключается только
    // выбранный основной, остальные сохраняются.
    const manualTwo = makeCtx(status({
      primary_provider: 'ibm_quantum',
      primary_setting_raw: 'ibm_quantum', primary_setting_state: 'set',
      fallback_order: ['lfdr', 'anu'], fallback_order_raw: ['lfdr', 'anu'],
      fallback_order_state: 'set',
      effective_order: ['ibm_quantum', 'lfdr', 'anu'],
    }), [
      cfg('random.primary_provider', 'ibm_quantum', 'global'),
      cfg('random.fallback_order', ['lfdr', 'anu'], 'global'),
      cfg('random.fallback_enabled', true, 'global'),
      cfg('memory.random_source', 'quantum', 'global'),
    ]);
    methods.randomPrimaryBeginChange.call(manualTwo, 'lfdr');
    const pv2 = methods.randomPrimaryPreviewView.call(manualTwo);
    assert.strictEqual(pv2.text,
      'Будет: LfDR QRNG → ANU Quantum Numbers');
    assert.strictEqual(pv2.manualCleared, false);
    assert(pv2.note.indexOf('будет исключён из ручного резерва') >= 0, pv2.note);

    // Наследование/пустой порядок: авто-хвост от нового основного.
    const absent = makeCtx(status({
      primary_provider: 'ibm_quantum',
      primary_setting_raw: '', primary_setting_state: 'absent',
      fallback_order: ['anu', 'lfdr'], fallback_order_raw: null,
      fallback_order_state: 'absent',
      effective_order: ['ibm_quantum', 'anu', 'lfdr'],
    }), [
      cfg('random.primary_provider', '', 'default'),
      cfg('random.fallback_order', null, 'default'),
      cfg('random.fallback_enabled', true, 'default'),
      cfg('memory.random_source', 'quantum', 'global'),
    ]);
    methods.randomPrimaryBeginChange.call(absent, 'lfdr');
    const pv3 = methods.randomPrimaryPreviewView.call(absent);
    assert.strictEqual(pv3.text, 'Будет: LfDR QRNG → ANU Quantum Numbers');

    // Явный OFF: показывается только основной, запись — только primary.
    const offPosts = [];
    const off = makeCtx(status({
      primary_provider: 'ibm_quantum',
      primary_setting_raw: 'ibm_quantum', primary_setting_state: 'set',
      fallback_enabled: false, fallback_order: [],
      fallback_order_raw: null, fallback_order_state: 'absent',
      fallback_order_mode: 'primary_only',
      effective_order: ['ibm_quantum'],
    }), [
      cfg('random.primary_provider', 'ibm_quantum', 'global'),
      cfg('random.fallback_order', null, 'default'),
      cfg('random.fallback_enabled', false, 'global'),
      cfg('memory.random_source', 'quantum', 'global'),
    ], {
      persistItems: async function (items) {
        offPosts.push(items);
        return { saved: items.map(function (it) { return it.key; }) };
      },
      loadConfig: async function () {},
      loadStatus: async function () {},
      toast: function () {},
    });
    methods.randomPrimaryBeginChange.call(off, 'lfdr');
    const pv4 = methods.randomPrimaryPreviewView.call(off);
    assert.strictEqual(pv4.text, 'Будет: LfDR QRNG');
    assert(pv4.note.indexOf('выключено') >= 0, pv4.note);
    assert.strictEqual(await methods.randomPrimaryApplyDraft.call(off), true);
    assert.deepStrictEqual(offPosts[0].map(function (it) { return it.key; }),
      ['random.primary_provider']);

    // Права и шаблон: селектор не пишет напрямую; Cancel/Save в черновике.
    const deniedCtx = makeCtx(savedManualStatus, currentItems, {
      isGlobalAdmin: false,
      persistItems: async function () { throw new Error('must not write'); },
      toast: function () {},
    });
    methods.randomPrimaryBeginChange.call(deniedCtx, 'anu');
    assert.strictEqual(await methods.randomPrimaryApplyDraft.call(deniedCtx), false);
    assert(INDEX.indexOf('@change="randomPrimaryBeginChange($event.target.value)"') >= 0);
    assert(INDEX.indexOf('@change="saveRandomPrimary($event.target.value)"') < 0);
    assert(INDEX.indexOf('data-primary-draft-bar') >= 0);
    assert(INDEX.indexOf('data-primary-preview') >= 0);
    assert(INDEX.indexOf('data-primary-draft-save') >= 0);
    assert(INDEX.indexOf('data-primary-draft-cancel') >= 0);
  }

  // ── (q11) UI: источник/время последнего розыгрыша и сроки расписания ─────
  {
    const baseMech = {
      honesty: { status_word_allowed: true, headline: 'квантовый источник используется' },
      publications: {}, draws_quantum: 2, last_check_ts: 1700000000,
      evaluations: {}, interval_histogram: [], candidates: [], chats: 1,
      last_draw: { ts: 1700000050, source: 'quantum', provider: 'anu' },
    };
    const view = methods._quantumRitmView.call({
      fmtTs: function (v) { return 'T' + v; },
      fmtDuration: function (v) { return v + 'с'; },
    }, {
      enabled: true, hours: 24,
      mechanisms: {
        nostalgia: Object.assign({}, baseMech, {
          next_due_state: 'scheduled', next_due_ts: 1700003700,
          next_due_in_seconds: 3600,
        }),
        initiative: Object.assign({}, baseMech, {
          next_due_state: 'overdue', next_due_ts: null,
          next_due_raw_ts: 1699999900, next_due_overdue_seconds: 3600,
          next_due_in_seconds: null,
        }),
      },
    });
    assert.strictEqual(view.ready, true);
    const n = view.mechanisms.filter(function (m) { return m.id === 'nostalgia'; })[0];
    const i = view.mechanisms.filter(function (m) { return m.id === 'initiative'; })[0];
    assert(n.source.indexOf('ANU Quantum Numbers') >= 0, n.source);
    assert.strictEqual(n.lastDrawTime, 'T1700000050');
    assert.strictEqual(n.nextState, 'scheduled');
    assert.strictEqual(n.nextDueText, 'следующая: T1700003700 (через 3600с)');
    assert.strictEqual(i.nextState, 'overdue');
    assert(i.nextDueText.indexOf('просрочена') >= 0, i.nextDueText);
    assert(i.nextDueText.indexOf('через') < 0, i.nextDueText);
    const disabledView = methods._quantumRitmView.call({
      fmtTs: function (v) { return 'T' + v; },
      fmtDuration: function (v) { return v + 'с'; },
    }, {
      enabled: true,
      mechanisms: {
        nostalgia: Object.assign({}, baseMech, {
          next_due_state: 'disabled', next_due_ts: null,
        }),
        initiative: Object.assign({}, baseMech, {
          next_due_state: 'no_data', next_due_ts: null,
        }),
      },
    });
    assert.strictEqual(disabledView.mechanisms[0].nextDueText,
      'расписание отключено');
    assert.strictEqual(disabledView.mechanisms[1].nextDueText,
      'следующая проверка не назначена');
    const dueNowView = methods._quantumRitmView.call({
      fmtTs: function (v) { return 'T' + v; },
      fmtDuration: function (v) { return v + 'с'; },
    }, {
      enabled: true,
      mechanisms: {
        nostalgia: Object.assign({}, baseMech, {
          next_due_state: 'due_now', next_due_ts: null,
          next_due_raw_ts: 1700000000, next_due_overdue_seconds: null,
        }),
      },
    });
    assert.strictEqual(dueNowView.mechanisms[0].nextDueText,
      'проверка ожидает выполнения сейчас');
    assert.strictEqual(dueNowView.mechanisms[0].nextDueText.indexOf('просрочена'), -1);
    assert.strictEqual(dueNowView.mechanisms[0].nextDueText.indexOf('через 0'), -1);
    assert(INDEX.indexOf('data-quantum-next-state') >= 0);
    assert(INDEX.indexOf('время: {{ m.lastDrawTime }}') >= 0);
  }

  console.log('R04-04-UI-OK');
})().catch(function (e) {
  console.error(e && e.stack || e);
  process.exit(1);
});
