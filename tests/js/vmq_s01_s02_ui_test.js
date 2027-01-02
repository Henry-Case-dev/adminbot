'use strict';
/* S-01/S-02/U-01 UI: honest measured provider health, probe journal, IBM
 * runtime separation, durable QAN funnel and analytics deep link.
 * Run: node tests/js/vmq_s01_s02_ui_test.js -> VMQ-S01-S02-UI-OK */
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
require(path.join(ROOT, 'web', 'app.js'));
assert(captured, 'Vue.createApp не вызван');
const methods = captured.methods || {};
const computed = captured.computed || {};

function status(over) {
  const base = {
    enabled: true, available: true, quantum: true, key_present: true,
    primary_provider: 'ibm_quantum', resolved_primary: 'lfdr',
    effective_provider: 'lfdr', selected_source: 'quantum',
    effective_source: 'quantum', fallback_enabled: true,
    fallback_order: ['anu', 'lfdr'], effective_order: ['ibm_quantum', 'anu', 'lfdr'],
    reserve_total: 10, reserve_remaining: 10, buffer_max: 1024,
    last_batch: null, recent_draws: [], recent_draws_scope: 'global',
    providers: [
      { id: 'ibm_quantum', configured: true, state: 'active', reserve: 0,
        consumable: false, last_check: { checked_at: 100, healthy: true,
          config_fp: 'x' },
        health: {
          provider_id: 'ibm_quantum', config_status: 'configured',
          service_status: 'unknown', healthy: false,
          last_checked_at: 100, last_valid_sample_at: null,
          probe_age_sec: 3600, sample_age_sec: null,
          response_latency_ms: 77, latency_p95: 80,
          consecutive_failures: 0, circuit_state: 'closed',
          next_probe_at: null, last_error_code: null,
          quota_remaining_if_known: null, bytes_ready: 0,
          seed_age_sec_if_known: null, probe_ttl_seconds: 300,
          probe_stale: false,
        },
        probe_log: [
          { checked_at: 100, healthy: true, latency_ms: 77,
            length: null, payload_validated: null,
            blocker: null, cached_response: false },
        ],
        ibm_runtime: {
          provider_id: 'ibm_quantum', connected: true, connected_at: 100,
          backend_operational: true, selected_backend: 'ibm_hw_1',
          queues: { ibm_hw_1: 2 }, selected_queue: 2,
          last_access_check_at: 100, last_access_check_healthy: true,
          last_qpu_job_completed: null, last_qpu_job_completed_at: null,
          active_job: null, inflight_jobs: 0, jobs: [],
          plan: 'open', quota: {
            daily_jobs_used: 0, daily_jobs_limit: 10,
            daily_jobs_remaining: 10, daily_qpu_seconds_used: 0,
            daily_qpu_seconds_limit: 60, daily_qpu_seconds_remaining: 60,
            usage_remaining_ru: null, usage_limit_reached: false,
          },
          pool: { pools: 0, bits_ready: 0, bits_claimed: 0, claims: 0,
                  late_to_pool_pools: 0, last_measured_at: null,
                  last_claim_at: null },
          fallback: { enabled: true, order: ['ibm_quantum', 'anu', 'lfdr'],
                      order_mode: 'automatic', fallback_reason: null,
                      blocker: null, fallback_provider: null, skipped: [],
                      local_fallback_allowed: true,
                      last_fallback_reason: null, last_fallback_at: null },
          rates: { fresh_attempt: null, fresh_in_deadline: null,
                   late_to_pool: null },
          adaptive_wait_budget_ms: null, max_inflight: 2,
          key_present: true, crn_present: true, dependency: true,
        },
      },
      { id: 'anu', configured: true, state: 'active', reserve: 5,
        consumable: true,
        health: {
          provider_id: 'anu', config_status: 'configured',
          service_status: 'stale', healthy: false,
          last_checked_at: 200, last_valid_sample_at: 200,
          probe_age_sec: 3700, sample_age_sec: 3700,
          response_latency_ms: 90, latency_p95: 95,
          consecutive_failures: 0, circuit_state: 'closed',
          next_probe_at: null, last_error_code: null,
          quota_remaining_if_known: 90, seed_age_sec_if_known: null,
          probe_ttl_seconds: 60, probe_stale: true,
        },
        probe_log: [
          { checked_at: 200, healthy: true, latency_ms: 90, length: 3,
            payload_validated: true, blocker: null, cached_response: false },
          { checked_at: 150, healthy: false, latency_ms: 12, length: null,
            payload_validated: false, blocker: 'validation_failed',
            cached_response: false },
        ],
      },
      { id: 'lfdr', configured: true, state: 'active', reserve: 5,
        consumable: true,
        health: {
          provider_id: 'lfdr', config_status: 'configured',
          service_status: 'healthy', healthy: true,
          last_checked_at: 299, last_valid_sample_at: 299,
          probe_age_sec: 1, sample_age_sec: 1,
          response_latency_ms: 42, latency_p95: 44,
          consecutive_failures: 0, circuit_state: 'closed',
          next_probe_at: null, last_error_code: null,
          quota_remaining_if_known: null, bytes_ready: null,
          seed_age_sec_if_known: null, probe_ttl_seconds: 60,
          probe_stale: false,
        },
        probe_log: [
          { checked_at: 299, healthy: true, latency_ms: 42, length: 8,
            payload_validated: true, blocker: null, cached_response: false },
        ],
      },
    ],
    funnel: {
      policy_version: 'v1', window_days: 30, generated_at: 300,
      scope: 'global', state: 'ok',
      counts: { runs: 4, suggested: 10, accepted: 8,
                persisted_or_published: 6, not_persisted: 2, silent: 0,
                failed: 1, skipped: 1, no_draw: 2 },
      funnel: [
        { stage: 'suggested', count: 10, denominator: null, rate: null },
        { stage: 'accepted', count: 8, denominator: 10, rate: 0.8 },
        { stage: 'persisted_or_published', count: 6, denominator: 8,
          rate: 0.75 },
      ],
      denominators: {
        accepted: { numerator: 8, denominator: 10, rate: 0.8 },
        persisted_or_published: { numerator: 6, denominator: 8, rate: 0.75 },
      },
      outcomes: { persisted_or_published: 6, failed: 1 },
      detail_replay: { available: true, events_count: 12 },
    },
  };
  return Object.assign(base, over || {});
}

function makeCtx(st) {
  const source = methods._randomSourceView.call({}, st);
  const activity = computed.randomActivityView.call({ randomSource: source });
  return Object.assign({}, methods, {
    statusData: { random: st },
    randomSource: source,
    randomActivityView: activity,
    activeChatId: 777,
    fmtTs: function (v) { return 'T' + v; },
  });
}

// ── S-01: measurable health states, no green for unknown/stale ──────────────
{
  const ctx = makeCtx(status());
  const ibm = methods.randomProviderHealthView.call(ctx, 'ibm_quantum');
  assert.strictEqual(ibm.present, true);
  assert.strictEqual(ibm.serviceLabel, 'не проверено');
  assert(ibm.serviceCls.indexOf('badge-ok') < 0, ibm.serviceCls);
  assert.strictEqual(ibm.lastValidSampleLabel, '—');
  assert.strictEqual(ibm.sampleAgeLabel, 'нет данных');
  assert.strictEqual(ibm.probeLog.length, 1);
  assert.strictEqual(ibm.probeLog[0].validationLabel, 'payload не проверялся');

  const anu = methods.randomProviderHealthView.call(ctx, 'anu');
  assert.strictEqual(anu.serviceLabel, 'sample устарел');
  assert(anu.serviceCls.indexOf('badge-warn') >= 0, anu.serviceCls);
  assert(anu.serviceCls.indexOf('badge-ok') < 0, anu.serviceCls);
  assert.strictEqual(anu.stale, true);
  assert.strictEqual(anu.probeLog[0].validationLabel, 'payload проверен');
  assert.strictEqual(anu.probeLog[1].validationLabel,
                   'payload не проверен');
  assert.strictEqual(anu.probeLog[1].outcomeLabel, 'ошибка');
  assert.strictEqual(anu.quotaLabel, '90');

  const lf = methods.randomProviderHealthView.call(ctx, 'lfdr');
  assert.strictEqual(lf.serviceLabel, 'здоров');
  assert(lf.serviceCls.indexOf('badge-ok') >= 0, lf.serviceCls);
  assert.strictEqual(lf.sampleAgeLabel, '1 с');
  assert.strictEqual(lf.latencyLabel, '42 мс');
  assert.strictEqual(lf.ttlLabel, 'порог свежести 60 с');
}

// ── F1: healthy provider shows old failure only as historical, not active ──
{
  const st = status();
  const lf = st.providers.find(function (p) { return p.id === 'lfdr'; });
  lf.health.last_error_code = 'validation_failed';
  lf.health.last_failure_at = 150;
  lf.health.active_failure = false;
  lf.health.active_error_code = null;
  const ctx = makeCtx(st);
  const hv = methods.randomProviderHealthView.call(ctx, 'lfdr');
  assert.strictEqual(hv.serviceLabel, 'здоров');
  assert.strictEqual(hv.errorLabel, '—');
  assert.strictEqual(hv.pastErrorLabel, 'ответ не прошёл проверку');
  assert.strictEqual(hv.lastFailureAtLabel, 'T150');

  const st2 = status();
  const anu2 = st2.providers.find(function (p) { return p.id === 'anu'; });
  anu2.health.last_error_code = 'validation_failed';
  anu2.health.last_failure_at = 210;
  anu2.health.active_failure = true;
  anu2.health.active_error_code = 'validation_failed';
  const hv2 = methods.randomProviderHealthView.call(makeCtx(st2), 'anu');
  assert.strictEqual(hv2.errorLabel, 'ответ не прошёл проверку');
  assert.strictEqual(hv2.pastErrorLabel, '—');
}

// ── F3: unconfigured/unknown does not fabricate breaker or failures ─────────
{
  const st = status();
  st.providers.concat([]).forEach(function (p) {
    p.health.consecutive_failures = null;
    p.health.circuit_state = null;
  });
  const ctx = makeCtx(st);
  const hv = methods.randomProviderHealthView.call(ctx, 'ibm_quantum');
  assert.strictEqual(hv.failures, null);
  assert.strictEqual(hv.circuitLabel, '—');
  const absent = methods.randomProviderHealthView.call(ctx, 'unknown');
  assert.strictEqual(absent.present, false);
  assert.strictEqual(absent.failures, null);
  assert.strictEqual(absent.circuitLabel, '—');
}

// ── F2/F6: one pool unit, no unit when value absent, spaced timestamps ──────
{
  const ctx = makeCtx(status());
  const rt = methods.randomProviderHealthView.call(ctx, 'ibm_quantum').runtime;
  assert.strictEqual(rt.poolReadyLabel, 'нет данных');
  assert.strictEqual(rt.poolClaimedLabel, '—');
  assert.strictEqual(rt.poolBitsReady, '—');
  const stMeasured = status();
  stMeasured.providers[0].ibm_runtime = Object.assign(
    {}, stMeasured.providers[0].ibm_runtime, {
      pool: { pools: 1, bits_ready: 32, bits_claimed: 4, claims: 1,
              late_to_pool_pools: 0, last_measured_at: 280,
              last_claim_at: 281 },
    });
  const rtMeasured = methods.randomProviderHealthView.call(
    makeCtx(stMeasured), 'ibm_quantum').runtime;
  assert.strictEqual(rtMeasured.poolReadyLabel, '32 бит');
  assert.strictEqual(rtMeasured.poolClaimedLabel, '4 занято');
  assert.strictEqual(rtMeasured.poolBitsReady, '32');
  const stMissing = status();
  stMissing.providers[0].ibm_runtime = Object.assign(
    {}, stMissing.providers[0].ibm_runtime, {
      pool: { pools: 0, bits_ready: null, bits_claimed: null, claims: null,
              late_to_pool_pools: 0, last_measured_at: null,
              last_claim_at: null },
    });
  const rtMissing = methods.randomProviderHealthView.call(
    makeCtx(stMissing), 'ibm_quantum').runtime;
  assert.strictEqual(rtMissing.poolReadyLabel, 'нет данных');
  assert.strictEqual(rtMissing.poolClaimedLabel, '—');
  assert.strictEqual(rtMissing.poolBitsReady, '—');
  assert(INDEX.indexOf('bytesReadyLabel') < 0);
  assert(INDEX.indexOf("ready pool: {{ randomProviderHealthView") < 0);
  assert(INDEX.indexOf("{{ ' ' + randomIbmRuntimeCard().connectedAtLabel }}") >= 0);
  assert(INDEX.indexOf("{{ ' ' + randomIbmRuntimeCard().lastQpuAtLabel }}") >= 0);
}

// ── S-01: provider card state cannot be green for stale/unknown ─────────────
{
  const ctx = makeCtx(status({
    providers: [
      { id: 'ibm_quantum', configured: true, state: 'active',
        last_check: { checked_at: 100, healthy: true },
        health: { service_status: 'unknown', healthy: false,
                  last_error_code: null } },
      { id: 'anu', configured: true, state: 'active',
        last_check: { checked_at: 200, healthy: true },
        health: { service_status: 'stale', healthy: false,
                  last_error_code: null } },
      { id: 'lfdr', configured: true, state: 'active',
        last_check: { checked_at: 299, healthy: true },
        health: { service_status: 'healthy', healthy: true,
                  last_error_code: null } },
    ],
  }));
  const ibmState = methods.randomProviderStateInfo.call(
    ctx, 'ibm_quantum', true, 'active');
  assert.strictEqual(ibmState.key, 'saved_unverified', ibmState.label);
  assert(ibmState.cls.indexOf('badge-ok') < 0, ibmState.cls);
  assert.strictEqual(ibmState.checked, false);

  const anuState = methods.randomProviderStateInfo.call(
    ctx, 'anu', true, 'active');
  assert.strictEqual(anuState.key, 'stale', anuState.label);
  assert(anuState.cls.indexOf('badge-ok') < 0, anuState.cls);
  assert.strictEqual(anuState.checked, false);

  const lfState = methods.randomProviderStateInfo.call(
    ctx, 'lfdr', true, 'active');
  assert.strictEqual(lfState.key, 'checked', lfState.label);
  assert(lfState.cls.indexOf('badge-ok') >= 0, lfState.cls);

  const ibmCard = methods.randomIbmStateInfo.call(ctx);
  assert.strictEqual(ibmCard.key, 'saved_unverified', ibmCard.label);
  assert(ibmCard.cls.indexOf('badge-ok') < 0, ibmCard.cls);
}

// ── S-02: connected/backend/last QPU separated, quota/pool/fallback ─────────
{
  const ctx = makeCtx(status());
  const rt = methods.randomProviderHealthView.call(ctx, 'ibm_quantum').runtime;
  assert.strictEqual(rt.present, true);
  assert.strictEqual(rt.connected.label, 'доступ подтверждён');
  assert.strictEqual(rt.connected.cls, 'badge-ok');
  assert.strictEqual(rt.backendOperational.label, 'backend отвечает');
  assert.strictEqual(rt.lastQpu.label, 'не проверено');
  assert.strictEqual(rt.lastQpu.cls, 'badge-muted');
  assert.strictEqual(rt.selectedBackend, 'ibm_hw_1');
  assert.strictEqual(rt.selectedQueue, '2');
  assert.strictEqual(rt.jobsTodayLabel, '0 / 10 (осталось 10)');
  assert.strictEqual(rt.qpuTodayLabel, '0 с / 60 с (осталось 60 с)');
  assert.strictEqual(rt.freshDeadlineRateLabel, 'нет данных');
  assert.strictEqual(rt.adaptiveWaitLabel, 'не рассчитан');
  assert.strictEqual(rt.fallbackOrder, 'IBM Quantum → ANU Quantum Numbers → LfDR QRNG');
  assert.strictEqual(rt.fallbackLocalAllowed, 'да');
  assert.strictEqual(rt.poolLateRateLabel, 'нет данных');

  // Completed hardware sample -> lastQpu true, late rate visible.
  const st2 = status();
  st2.providers[0].ibm_runtime = Object.assign(
    {}, st2.providers[0].ibm_runtime, {
      last_qpu_job_completed: true,
      last_qpu_job_completed_at: 280,
      pool: { pools: 2, bits_ready: 32, bits_claimed: 0, claims: 1,
              late_to_pool_pools: 1, last_measured_at: 280,
              last_claim_at: 281 },
      rates: { fresh_attempt: null, fresh_in_deadline: null,
               late_to_pool: 0.5 },
    });
  const ctx2 = makeCtx(st2);
  const rt2 = methods.randomProviderHealthView.call(ctx2, 'ibm_quantum').runtime;
  assert.strictEqual(rt2.lastQpu.label, 'измерение было');
  assert.strictEqual(rt2.lastQpu.cls, 'badge-ok');
  assert.strictEqual(rt2.poolLateRateLabel, '50%');
  assert.strictEqual(rt2.poolBitsReady, '32');
  assert.strictEqual(rt2.poolLateToPool, '1');
}

// ── U-01: durable QAN funnel states + denominator honesty ───────────────────
{
  const ctx = makeCtx(status());
  const f = methods.randomFunnelView.call(ctx);
  assert.strictEqual(f.ready, true);
  assert.strictEqual(f.state, 'ok');
  assert.strictEqual(f.rows[0].rateLabel, 'нет знаменателя');
  assert.strictEqual(f.rows[1].rateLabel, '80%');
  assert.strictEqual(f.rows[2].rateLabel, '75%');
  assert.strictEqual(f.denominators[0].rateLabel, '80%');
  assert(f.replayLabel.indexOf('событий 12') >= 0, f.replayLabel);
  assert.strictEqual(
    methods.randomRunsLink.call(ctx, 30),
    '#/oversight?view=runs&pipeline_type=random.uses&days=30&chat_id=777');
}
{
  const empty = makeCtx(status({ funnel: null }));
  const f0 = methods.randomFunnelView.call(empty);
  assert.strictEqual(f0.ready, false);
  assert.strictEqual(f0.state, 'no_data');
  assert.strictEqual(f0.stateCls, 'badge-muted');
  assert(f0.stateCls.indexOf('badge-ok') < 0, f0.stateCls);

  const unavailable = makeCtx(status({ funnel: {
    state: 'unavailable', window_days: 30, scope: 'global',
    detail_replay: { available: false, reason: 'store_unavailable' },
  } }));
  const fu = methods.randomFunnelView.call(unavailable);
  assert.strictEqual(fu.stateLabel, 'данные недоступны');
  assert.strictEqual(fu.stateCls, 'badge-err');
  assert.strictEqual(fu.replayLabel, 'детали недоступны');

  const zeros = makeCtx(status({ funnel: {
    state: 'ok', window_days: 30, scope: 'global',
    counts: { runs: 0, suggested: 0, accepted: 0,
              persisted_or_published: 0 },
    funnel: [{ stage: 'accepted', count: 0, denominator: 0, rate: null }],
    denominators: { accepted: { numerator: 0, denominator: 0, rate: null } },
    detail_replay: { available: false, reason: 'no_runs' },
  } }));
  const fz = methods.randomFunnelView.call(zeros);
  assert.strictEqual(fz.rows[0].rateLabel, 'нет знаменателя');
  assert.strictEqual(fz.denominators[0].rateLabel, 'нет знаменателя');
  assert.strictEqual(fz.replayLabel, 'прогонов нет');
}

// ── Markup contract: new blocks exist and are bound to server fields ────────
for (const marker of [
  'data-random-health-summary', 'data-random-health-provider',
  'data-random-funnel-block', 'data-random-funnel-runs-link',
  'data-random-provider-health="ibm_quantum"',
  'data-random-provider-health="anu"',
  'data-random-provider-health="lfdr"',
  'data-random-ibm-runtime', 'data-random-ibm-connected',
  'data-random-ibm-backend', 'data-random-ibm-last-qpu',
  'data-random-ibm-quota', 'data-random-ibm-pool',
  'data-random-ibm-fallback', 'data-random-probe-log',
]) {
  assert(INDEX.indexOf(marker) >= 0, 'missing markup marker: ' + marker);
}
assert(INDEX.indexOf('randomIbmRuntimeCard().lastQpu') >= 0);
assert(INDEX.indexOf('randomFunnelView().stateCls') >= 0);

// ── F5/U-02: run row focus ring + mobile period select >=44px markup ────────
{
  const APP_CSS = fs.readFileSync(
    path.join(ROOT, 'web', 'static', 'app.css'), 'utf8');
  const NEURAL_CSS = fs.readFileSync(
    path.join(ROOT, 'web', 'static', 'neural', 'neural.css'), 'utf8');
  assert(INDEX.indexOf('oversight-run-row') >= 0);
  assert(APP_CSS.indexOf('.oversight-run-row:focus-visible') >= 0);
  assert(APP_CSS.indexOf('outline: var(--focus-ring') >= 0);
  assert(/\(max-width:\s*767px\)\s*\{[^}]*\.cui-ps-trigger[^}]*min-height:\s*44px/
    .test(NEURAL_CSS.replace(/\n/g, ' ')));
}

// ── U-02: a filter change during in-flight runs load is not dropped ─────────
(async function () {
  const calls = [];
  let resolveFirst = null;
  const ctx = Object.assign({}, methods, {
    mca17cRunsBusy: false,
    mca17cRunsReloadPending: false,
    mca17cRunF: { status: '', pipeline_type: '', component: '',
                  chat_id: '777', days: '7' },
    mca17cRuns: [],
    mca17cRunCounts: {},
    mca17cRunsNext: null,
    mca17cRunsError: '',
    mca17cRunsScroll: 0,
    oversightSyncHash: function () {},
    $nextTick: function (fn) { fn(); },
    api: function (url) {
      calls.push(url);
      if (calls.length === 1) {
        return new Promise(function (resolve) { resolveFirst = resolve; });
      }
      return Promise.resolve({
        runs: [{ pipeline_run_id: 'run-chat-ui' }],
        counts: { total: 1 }, next_cursor: null,
      });
    },
  });
  const p1 = methods.oversightLoadRuns.call(ctx, true);
  assert.strictEqual(ctx.mca17cRunsBusy, true);
  ctx.mca17cRunF.chat_id = '999';
  methods.oversightApplyRunFilters.call(ctx);
  assert.strictEqual(ctx.mca17cRunsReloadPending, true);
  assert.strictEqual(calls.length, 1);
  resolveFirst({ enabled: false });
  await p1;
  await new Promise(function (resolve) { setTimeout(resolve, 0); });
  assert.strictEqual(calls.length, 2);
  assert(calls[1].indexOf('chat_id=999') >= 0, calls[1]);
  assert.strictEqual(ctx.mca17cRunsReloadPending, false);
  assert.strictEqual(ctx.mca17cRunsBusy, false);
  assert.strictEqual(ctx.mca17cRuns.length, 1);
  assert.strictEqual(ctx.mca17cRuns[0].pipeline_run_id, 'run-chat-ui');
  console.log('VMQ-S01-S02-UI-OK');
})().catch(function (e) {
  console.error(e);
  process.exit(1);
});
