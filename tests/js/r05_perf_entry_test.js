'use strict';
/* R05-PERF (P-01/P-02): early shell, deferred loaders, status state model,
 * slow-full independence, cancel/scope guards and stale/local error UI.
 * Run: node tests/js/r05_perf_entry_test.js
 * Expected marker: R05-PERF-ENTRY-OK
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const ROOT = process.env.ADMINBOT_TEST_ROOT || path.join(__dirname, '..', '..');
const INDEX = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const APP = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
const GHOST = fs.readFileSync(path.join(ROOT, 'web', 'static', 'boot-ghost.js'), 'utf8');
const TG = fs.readFileSync(path.join(ROOT, 'web', 'static', 'telegram-init.js'), 'utf8');
const SCENE = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'neural-scene.js'), 'utf8');

function loadApp() {
  const body = { __name: 'body', tagName: 'BODY', focus() {},
    querySelectorAll() { return []; },
    classList: { add() {}, remove() {}, contains() { return false; } } };
  const doc = {
    activeElement: body, addEventListener() {}, removeEventListener() {},
    getElementById() { return null; },
    head: { appendChild() {} },
    createElement(tag) {
      return { tagName: String(tag).toUpperCase(), style: {}, children: [],
        setAttribute() {}, appendChild() {}, querySelectorAll() { return []; },
        addEventListener() {}, classList: { add() {}, remove() {}, contains() { return false; } } };
    },
    body, execCommand() { return true; }, querySelector() { return null; },
    querySelectorAll() { return []; },
  };
  let captured = null;
  global.Vue = { createApp(opts) { captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {}, directive() {}, config: {} }; } };
  global.window = { location: { hash: '' }, addEventListener() {},
    removeEventListener() {}, Telegram: null, document: doc,
    innerWidth: 1280, innerHeight: 900,
    requestAnimationFrame() { return 1; }, cancelAnimationFrame() {},
    matchMedia() { return { matches: false, addEventListener() {},
      removeEventListener() {} }; },
    getComputedStyle() { return { fontSize: '12px' }; } };
  global.document = doc;
  try {
    Object.defineProperty(global, 'navigator', {
      value: { clipboard: { writeText: async function () {} } }, configurable: true });
  } catch (e) {}
  global.localStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
  global.sessionStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
  global.history = { replaceState() {} };
  global.fetch = async function () { throw new Error('no fetch'); };
  global.AbortController = AbortController;
  require(path.join(ROOT, 'web', 'app.js'));
  return captured;
}

function makeVm(captured) {
  const vm = Object.assign({}, captured.methods, {
    activeTab: 'status', activeChatId: null, scopeEpoch: 0,
    workspaceModule: null, workspace: null, workspaceTab: '',
    isGlobalAdmin: true, authLocked: false,
    _statusToken: 0, _statusInflight: 0, _statusPromise: null,
    _statusAbortReason: '', _statusDelayTimer: null,
    _statusAbortSummary: null, _statusAbortFull: null, _statusPhase: null,
    statusData: null, statusError: null, statusLoading: false,
    statusDelayed: false, statusRefreshing: false, statusPartial: false,
    statusDetailError: '', statusDetailBusy: false,
    statusSummaryAt: 0, statusFullAt: 0, statusLastOkAt: 0,
    statusSummaryAttemptAt: 0, statusSummaryResult: '',
    statusDetailAttemptAt: 0, statusDetailResult: '',
    logErrorCount: null, logWarnCount: null, logCountsError: '', logCountsBusy: false,
    _scopeGuard: function (epoch) { return epoch === undefined || epoch === this.scopeEpoch; },
    _applyHeartbeatSample: function () {}, heartbeatSample: function () { return {}; },
    loadLogCounts: function () { return Promise.resolve(); },
    loadExecPreview: function () {}, loadBudgetInfo: function () {},
    loadDossierFeed: function () {}, oversightLoadFunnel: function () {},
    loadKeyHistory: function () {}, loadCognition: function () {},
    $nextTick: function (fn) { if (fn) fn(); },
    toast: function () {}, notify: function () {},
  });
  Object.keys(captured.computed || {}).forEach(function (key) {
    if (Object.prototype.hasOwnProperty.call(vm, key)) return;
    Object.defineProperty(vm, key, {
      get: function () { return captured.computed[key].call(vm); },
      configurable: true,
    });
  });
  return vm;
}

const tick = function () { return new Promise(function (r) { setTimeout(r, 0); }); };

(async function main() {
  // ── P-01: early compact shell, nonblocking assets, theme, CSP ──────────
  assert.ok(INDEX.indexOf('data-boot-ghost') >= 0 &&
    INDEX.indexOf('boot-splash__ghost') >= 0 &&
    INDEX.indexOf('boot-splash__ascii') < 0 &&
    INDEX.indexOf('boot-splash__card') < 0 &&
    INDEX.indexOf('boot-splash__text') < 0,
    'P-01 compact ghost splash only (no 404/text/card/bar)');
  assert.ok(/<script async src="\/static\/boot-ghost\.js\?v=__APP_VERSION__"><\/script>/.test(INDEX) &&
    INDEX.indexOf('boot-ghost.js') < INDEX.indexOf('vue.global.prod.min.js'),
    'P-01 ghost loader is async and precedes critical app bundles');
  assert.ok(/<script defer src="\/static\/vendor\/telegram-web-app\.js\?v=__APP_VERSION__"><\/script>/.test(INDEX),
    'P-01 Telegram SDK is deferred, versioned and does not block first paint');
  assert.ok(!/<script src="\/static\/vendor\/telegram-web-app\.js"><\/script>/.test(INDEX),
    'P-01 synchronous Telegram SDK blocking script removed');
  assert.ok(!/<link[^>]+rel="preload"[^>]+as="style"/.test(INDEX),
    'P-01 full CSS is not fetched ahead of the shell critical path');
  const styleLinks = INDEX.match(/<link rel="stylesheet"[^>]*data-boot-style[^>]*>/g) || [];
  assert.strictEqual(styleLinks.length, 3, 'P-01 three full stylesheets are present');
  assert.ok(styleLinks.every(function (t) { return /\bdisabled\b/.test(t) && /media="print"/.test(t); }),
    'P-01 full stylesheets start disabled/non-rendering');
  assert.ok(INDEX.indexOf('/static/app.css?v=__APP_VERSION__') > INDEX.indexOf('tailwind.css?v=__APP_VERSION__'),
    'P-01 stylesheet cascade order preserved');
  assert.ok(GHOST.indexOf('disabled = false') >= 0 &&
    GHOST.indexOf('adminbotActivateStyles') >= 0 &&
    GHOST.indexOf('data-boot-style') >= 0,
    'P-01 boot-ghost activates full CSS only when requested');
  assert.ok(APP.indexOf('adminbotActivateStyles') >= 0 &&
    APP.indexOf('__adminbotBootStylesReady') >= 0 &&
    APP.indexOf('__adminbotBootStylesSettled') >= 0,
    'P-01 app activates CSS after its bundle execution and waits before app-ready');
  assert.ok(INDEX.indexOf('background: #08090b') >= 0 &&
    TG.indexOf("var _appBg = '#08090b'") >= 0 &&
    TG.indexOf("var _appPanel = '#121417'") >= 0,
    'P-01 splash/app/Telegram chrome share the Neural dark theme color');
  assert.ok(!/<(?:script|link|img|iframe)[^>]+(?:src|href)=["']https?:\/\//i.test(INDEX),
    'P-01 CSP/no external CDN preserved');
  const inlineExec = (INDEX.match(/<script\b[^>]*>/gi) || []).filter(function (tag) {
    return !/\ssrc\s*=/.test(tag) && !/type\s*=\s*["']text\/x-template["']/i.test(tag);
  });
  assert.deepStrictEqual(inlineExec, [], 'P-01 no inline executable script under CSP');

  // P-01 defer invisible/optional modules and heavy status work
  const deferredMeta = INDEX.match(/<meta name="r05-deferred-script" content="[^"]+">/g) || [];
  assert.strictEqual(deferredMeta.length, 5,
    'P-01 optional modules (dompurify/graph/cog/scene/exec) are deferred');
  ['cognitive-map.js', 'cog-visual.js', 'neural-scene.js', 'execution_graph.js'].forEach(function (name) {
    assert.ok(!new RegExp('<script[^>]+' + name.replace('.', '\\.')).test(INDEX),
      'P-01 eager script removed for ' + name);
    assert.ok(INDEX.indexOf('content="/static/' + (name === 'neural-scene.js' ? 'neural/' : '') + name) >= 0 ||
      INDEX.indexOf(name) >= 0, 'deferred descriptor present for ' + name);
  });
  assert.ok(APP.indexOf('__adminbotDeferredModulesReady') >= 0 &&
    APP.indexOf('meta[name="r05-deferred-script"]') >= 0 &&
    APP.indexOf('_r05StartDeferredModules') >= 0,
    'P-01 app loads deferred optional modules asynchronously');
  assert.ok(APP.indexOf('_scheduleStatusSecondary') >= 0 &&
    APP.indexOf('_flushStatusSecondary') >= 0 &&
    APP.indexOf('if (id === \'status\') {') >= 0 &&
    APP.indexOf('this.loadCognitionGraph();') >= 0 &&
    APP.indexOf('this.loadLogs();') >= 0,
    'P-01 status heavy loaders are queued behind the first summary');
  assert.ok(APP.indexOf('__adminbotBootMe') >= 0 &&
    APP.indexOf('__adminbotBootAccessCtx') >= 0 &&
    APP.indexOf('__adminbotBootSummary') >= 0 &&
    APP.indexOf('__adminbotBootSummaryAbort') >= 0,
    'P-01 /api/me, access context and fast summary preflight overlap mount');
  assert.ok(APP.indexOf('loadAccessCtx') >= 0 &&
    APP.indexOf('Promise.all([') >= 0,
    'P-01 access context requests are parallelized');
  assert.ok(SCENE.indexOf('__adminbotSummarySettled') >= 0 &&
    SCENE.indexOf('adminbot-summary-settled') >= 0 &&
    SCENE.indexOf('this.brainVisible === false') >= 0,
    'P-01 brain poster stays early; atlas decode waits for visible summary');
  assert.ok(INDEX.indexOf('class="nc-brain__poster"') >= 0 &&
    INDEX.indexOf('fetchpriority="high"') >= 0,
    'P-01 early brain poster preserved');

  // ── P-02: status UI state contracts ───────────────────────────────────
  assert.ok(INDEX.indexOf('data-status-stale') >= 0 &&
    INDEX.indexOf('data-status-stale-retry') >= 0 &&
    INDEX.indexOf('{{ statusStaleLine }}</span> ·') >= 0 &&
    INDEX.indexOf('data-status-detail-error') >= 0 &&
    INDEX.indexOf('data-status-detail-retry') >= 0 &&
    INDEX.indexOf('Не удалось обновить модели') >= 0 &&
    INDEX.indexOf('>Повторить</button>') >= 0,
    'P-02 stale one-line and local model error + retry render contracts');
  assert.ok(!/Подробности статуса обновятся позже/.test(INDEX),
    'P-02 misleading later-update detail error removed');
  assert.ok(/v-if="statusError && !statusData"/.test(INDEX) &&
    /v-if="!statusError \|\| statusData"/.test(INDEX),
    'P-02 total error card only when no data; stale data keeps grid visible');
  assert.ok(/v-if="!statusStaleLine && !statusError"/.test(INDEX),
    'P-02 footer does not repeat the summary/body warning');
  assert.ok(/:disabled="statusLoading"/.test(INDEX) &&
    INDEX.indexOf(':disabled="statusLoading || statusRefreshing"') < 0,
    'P-02 manual summary refresh is not blocked by slow full details');
  assert.ok(INDEX.indexOf('statusData || statusError') >= 0 &&
    INDEX.indexOf('statusStaleLine') >= 0,
    'P-02 status line hidden during initial wait/duplicate error state');

  const captured = loadApp();
  const methods = captured.methods;
  const vm = makeVm(captured);

  // computed stale line & summary states
  {
    vm.statusData = { bot: { state: 'polling', version: '2.58.373' },
      uptime: { generated_at: new Date().toISOString() }, llm: [] };
    vm.statusSummaryAt = new Date(2026, 11, 20, 3, 35, 14).getTime();
    vm.statusError = null;
    assert.strictEqual(vm.statusStaleLine, '', 'fresh summary has no stale line');
    vm.statusError = 'Не удалось получить статус сервера (HTTP 503).';
    assert.strictEqual(vm.statusStaleLine, 'Данные на 03:35', 'stale line uses received time');
    assert.strictEqual(vm.statusSummaryState, 'partial', 'stale data is partial not total error');
    vm.statusData = null;
    assert.strictEqual(vm.statusStaleLine, '', 'no stale line without data');
    assert.strictEqual(vm.statusSummaryState, 'error', 'no data summary error stays error');
  }

  // summary success + full failure local only
  {
    const v = makeVm(captured);
    const calls = [];
    v.api = function (url) {
      calls.push(url);
      if (url === '/api/status/summary') {
        return Promise.resolve({ projection: 'summary', bot: { state: 'polling', version: '2.58.373' },
          server: {}, llm: [], uptime: { buckets: [], generated_at: new Date().toISOString() },
          context: {}, permsoc: { pending: true, modules: {} } });
      }
      if (url === '/api/status') return Promise.reject(Object.assign(new Error('boom'), { status: 503 }));
      return Promise.resolve({});
    };
    await methods.loadStatus.call(v);
    assert.strictEqual(v.statusError, null, 'detail failure is not whole-service error');
    assert.ok(/503/.test(v.statusDetailError), 'detail error is recorded');
    assert.strictEqual(v.statusDetailResult, 'error');
    assert.strictEqual(v.statusSummaryResult, 'ok');
    assert.strictEqual(v.statusSummaryState, 'partial');
    assert.ok(calls.indexOf('/api/status/summary') >= 0 && calls.indexOf('/api/status') >= 0);
    assert.ok(v.statusSummaryAttemptAt > 0 && v.statusDetailAttemptAt > 0,
      'per-block attempt timestamps exist');
  }

  // slow full does not block next summary; old full is cancelled, not timeout
  {
    const v = makeVm(captured);
    let summaryCalls = 0, fullCalls = 0;
    let fullSignals = [];
    let resolveSummary2, resolveFull2;
    v.api = function (url, opts) {
      if (url === '/api/status/summary') {
        summaryCalls++;
        if (summaryCalls === 1) {
          return Promise.resolve({ projection: 'summary', bot: { state: 'polling', version: '2.58.373' },
            server: {}, llm: [], uptime: { buckets: [], generated_at: new Date().toISOString() },
            context: {}, permsoc: { pending: true, modules: {} } });
        }
        return new Promise(function (res) { resolveSummary2 = res; });
      }
      if (url === '/api/status') {
        fullCalls++;
        const sig = opts && opts.signal;
        fullSignals.push(sig);
        return new Promise(function (res, rej) {
          if (sig && sig.addEventListener) {
            sig.addEventListener('abort', function () {
              const e = new Error('aborted'); e.aborted = true; e.timeout = false; rej(e);
            }, { once: true });
          }
          if (fullCalls === 2) resolveFull2 = res;
        });
      }
      return Promise.resolve({});
    };
    const p1 = methods.loadStatus.call(v);
    await tick(); await tick();
    assert.strictEqual(summaryCalls, 1);
    assert.strictEqual(fullCalls, 1);
    assert.strictEqual(v.statusDetailBusy, true);
    assert.strictEqual(v.statusRefreshing, true);
    // second summary refresh while full is stalled
    const p2 = methods.loadStatus.call(v);
    await tick();
    assert.strictEqual(summaryCalls, 2, 'new summary is not blocked by slow full');
    assert.strictEqual(fullSignals[0].aborted, true, 'old full request is aborted');
    assert.strictEqual(v.statusError, null, 'cancel is not shown as timeout/error');
    assert.strictEqual(v.statusDetailError, '', 'cancel is not a detail error');
    resolveSummary2({ projection: 'summary', bot: { state: 'polling', version: '2.58.373' },
      server: {}, llm: [], uptime: { buckets: [], generated_at: new Date().toISOString() },
      context: {}, permsoc: { pending: true, modules: {} } });
    await tick(); await tick();
    if (resolveFull2) resolveFull2({ bot: { state: 'polling', version: '2.58.373' },
      server: {}, llm: [], uptime: { buckets: [], generated_at: new Date().toISOString() },
      context: {}, permsoc: {} });
    await Promise.all([p1.catch(function () {}), p2.catch(function () {})]);
    assert.strictEqual(v.statusError, null);
    assert.strictEqual(v.statusDetailResult, 'ok');
  }

  // legacy server without summary falls back to full
  {
    const v = makeVm(captured);
    const calls = [];
    v.api = function (url) {
      calls.push(url);
      if (url === '/api/status/summary') {
        return Promise.reject(Object.assign(new Error('not found'), { status: 404 }));
      }
      return Promise.resolve({ bot: { state: 'polling', version: '2.58.373' }, server: {}, llm: [],
        uptime: { buckets: [], generated_at: new Date().toISOString() }, context: {}, permsoc: {} });
    };
    await methods.loadStatus.call(v);
    assert.deepStrictEqual(calls.filter(function (u) { return u.indexOf('/api/status') === 0; }),
      ['/api/status/summary', '/api/status']);
    assert.ok(v.statusData && v.statusError === null);
    assert.strictEqual(v.statusSummaryResult, 'ok');
    assert.strictEqual(v.statusDetailResult, 'ok');
  }

  // summary 503 without data => visible error state + retry marker
  {
    const v = makeVm(captured);
    v.api = function (url) {
      if (url === '/api/status/summary') {
        return Promise.reject(Object.assign(new Error('HTTP 503'), { status: 503 }));
      }
      return Promise.reject(new Error('unexpected full'));
    };
    await methods.loadStatus.call(v);
    assert.ok(/503/.test(v.statusError));
    assert.strictEqual(v.statusData, null);
    assert.strictEqual(v.statusSummaryResult, 'error');
    assert.strictEqual(v.statusSummaryState, 'error');
  }

  // cancel/abort resets loaders and never becomes timeout; stale scope ignored
  {
    const v = makeVm(captured);
    let rejectSummary;
    v.api = function (url, opts) {
      if (url === '/api/status/summary') {
        return new Promise(function (res, rej) {
          rejectSummary = rej;
          const sig = opts && opts.signal;
          if (sig && sig.addEventListener) {
            sig.addEventListener('abort', function () {
              const e = new Error('aborted'); e.aborted = true; e.timeout = false; rej(e);
            }, { once: true });
          }
        });
      }
      return Promise.resolve({});
    };
    const p = methods.loadStatus.call(v);
    await tick();
    methods._abortStatusRequests.call(v, 'leave');
    await Promise.resolve(p);
    assert.strictEqual(v.statusError, null, 'cancel is not an error/timeout');
    assert.strictEqual(v.statusDetailError, '');
    assert.strictEqual(v.statusLoading, false);
    assert.strictEqual(v.statusRefreshing, false);
    assert.strictEqual(v._statusPhase, null);
    // stale response after scope generation change is ignored
    v.scopeEpoch = 1;
    const old = methods.loadStatus.call(v);
    v.scopeEpoch = 2;
    rejectSummary(Object.assign(new Error('old scope'), { status: 503 }));
    await old.catch(function () {});
    // old error must not set state for the new epoch
    assert.strictEqual(v.statusError, null);
  }

  // secondary queue runs after summary, once, no duplicate parallel burst
  {
    const v = makeVm(captured);
    let ran = 0;
    methods._scheduleStatusSecondary.call(v, function () { ran++; });
    methods._scheduleStatusSecondary.call(v, function () { ran++; });
    assert.strictEqual(ran, 0, 'secondary work is deferred');
    methods._flushStatusSecondary.call(v);
    await new Promise(function (r) { setTimeout(r, 100); });
    assert.strictEqual(ran, 2, 'queued secondary work runs once');
    if (v._statusSecondaryFlushTimer) clearTimeout(v._statusSecondaryFlushTimer);
  }

  // _syncExperiencePipelineScope queues on Status instead of immediate duplicate
  {
    const v = makeVm(captured);
    const calls = [];
    v.isGlobalAdmin = true;
    v.activeTab = 'status';
    v.workspaceModule = null;
    v.expPipeline = null; v.expPipelineScope = null;
    v.expPipelineIsCurrent = function () { return false; };
    methods._resetExperiencePipeline.call(v);
    v.loadExperiencePipeline = function () { calls.push('exp'); };
    v._scheduleStatusSecondary = function (fn) { calls.push('queued'); v._q = fn; };
    methods._syncExperiencePipelineScope.call(v);
    assert.deepStrictEqual(calls, ['queued'], 'status pipeline load waits for summary');
    v._q.call(v);
    assert.deepStrictEqual(calls, ['queued', 'exp']);
  }

  // source contracts for status metadata and cancellation
  assert.ok(/statusSummaryAttemptAt/.test(APP) &&
    /statusSummaryResult/.test(APP) &&
    /statusDetailAttemptAt/.test(APP) &&
    /statusDetailResult/.test(APP),
    'P-02 data received / attempt / result stored separately');
  assert.ok(APP.indexOf("_abortStatusRequests('refresh')") >= 0 &&
    APP.indexOf("eFull.aborted && !eFull.timeout") >= 0 &&
    APP.indexOf("eSummary.aborted && !eSummary.timeout") >= 0,
    'P-02 cancel is distinguished from timeout and old full is aborted on refresh');
  assert.ok(APP.indexOf("if (self._statusPromise && self._statusPhase === 'summary') return;") >= 0,
    'P-02 polling skips only while summary is in flight, not slow full');

  console.log('R05-PERF-ENTRY-OK');
})().catch(function (e) {
  console.error(e && e.stack || e);
  process.exit(1);
});
