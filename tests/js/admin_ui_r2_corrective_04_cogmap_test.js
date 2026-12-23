'use strict';
/* R04-05 focused runtime/contract test: cognitive map load/single-flight/cancel,
 * local error without toast, one-shot retry, summary independence and finite
 * states (success/partial/error + log-count error), no accumulation.
 * Run: node tests/js/admin_ui_r2_corrective_04_cogmap_test.js
 * Expected marker: ADMIN-UI-R2-CORRECTIVE-04-COGMAP-OK
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const ROOT = process.env.ADMINBOT_TEST_ROOT || path.join(__dirname, '..', '..');
const APP = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
const INDEX = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const CSS = fs.readFileSync(path.join(ROOT, 'web', 'static', 'app.css'), 'utf8');
const CM = require(path.join(ROOT, 'web', 'static', 'cognitive-map.js'));

function loadApp() {
  const body = { __name: 'body', tagName: 'BODY', focus() {},
    querySelectorAll() { return []; },
    classList: { add() {}, remove() {}, contains() { return false; } } };
  const doc = {
    activeElement: body, addEventListener() {}, removeEventListener() {},
    getElementById() { return null; },
    createElement(tag) {
      return { tagName: String(tag).toUpperCase(), style: {}, children: [],
        setAttribute() {}, appendChild() {}, querySelectorAll() { return []; },
        classList: { add() {}, remove() {}, contains() { return false; } } };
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
  global.fetch = async function () { throw new Error('no fetch'); };
  require(path.join(ROOT, 'web', 'app.js'));
  global.window.CognitiveMap = CM;
  return captured;
}

function payload(chatId, marker) {
  const mode = chatId == null ? 'global' : 'chat';
  const id = 'f-' + marker;
  return {
    version: 'cog-map/1', generated_at: Math.floor(Date.now() / 1000),
    state: 'partial', scope: { mode: mode, chat_id: chatId },
    degraded: { active: false, not_loaded: [] },
    caps: { nodes: 1, edges: 0, per_class: 10, entity_nodes: 0 },
    truncated: { nodes: false, edges: false, by_class: {} },
    shown_of: { nodes: 1, edges: 0, totals: { nodes: 1, edges: 0 } },
    search: { enabled: true }, communities: { available: false, reason: 'not_computed' },
    nodes: [{ id: id, kind: 'fact', scope: mode, chat_id: chatId,
      title: marker, text: marker, status: 'active', metrics: {} }],
    edges: [],
  };
}

function makeVm(captured) {
  const vm = Object.assign({}, captured.methods);
  Object.keys(captured.computed).forEach(function (key) {
    Object.defineProperty(vm, key, {
      get: function () { return captured.computed[key].call(vm); },
      configurable: true,
    });
  });
  Object.defineProperty(vm, 'isGlobalAdmin', { get: () => true, configurable: true });
  vm.activeChatId = null;
  vm.activeTab = 'status';
  vm.toastLog = [];
  vm.toast = function (msg) { vm.toastLog.push(String(msg)); };
  vm.summaryAliasesMap = function () { return {}; };
  vm.authLocked = false;
  vm.hasInitData = function () { return true; };
  vm.initDataCause = function () { return null; };
  vm.$nextTick = function (fn) { if (fn) fn(); };
  vm.$refs = {};
  vm.cogSearch = { query: '', open: false, state: 'empty_input', notice: '', rows: [],
    activeIndex: -1, busy: false, canRetry: false, retryFirstPage: false,
    reasonCode: '', hasMore: false, cursor: null };
  vm._cogSearchCancelPending = function () {};
  vm._cogSearchReset = function () {};
  vm.graphClearDetail = function () {};
  vm.renderCognitionGraph = async function () {};
  vm.cognitionGraphData = null;
  vm.cognitionNetwork = null;
  vm._cogScene = null;
  vm.cogCard = null;
  vm.cogCounts = null;
  vm.cogLoadError = null;
  vm.cogViewNodes = 0;
  vm.cogViewEdges = 0;
  vm._cogView = null;
  vm.graphSearchStatus = '';
  vm._graphSearchMatches = [];
  vm._graphSearchMatchIds = [];
  vm.cognitionMapFailed = false;
  vm.cognitionMapVisMissing = false;
  vm.cogSearchEnabled = false;
  vm._cogGraphBusy = false;
  vm._cogGraphBusyChat = null;
  vm._cogGraphBusyGen = null;
  vm._cogGraphBusyReq = null;
  vm._cogGraphAbort = null;
  vm._cogGraphReqSeq = 0;
  vm._cogChatGen = 0;
  vm._cogChatId = null;
  vm._cogGraphLoadedAt = 0;
  vm._cogGraphLoadedChat = null;
  vm._cogGraphLoadedGen = 0;
  // status fields
  vm.scopeEpoch = 0;
  vm._statusToken = 0;
  vm._statusInflight = 0;
  vm._statusPromise = null;
  vm._statusAbortReason = '';
  vm._statusDelayTimer = null;
  vm._statusAbortSummary = null;
  vm._statusAbortFull = null;
  vm.statusData = null;
  vm.statusError = null;
  vm.statusLoading = false;
  vm.statusDelayed = false;
  vm.statusRefreshing = false;
  vm.statusPartial = false;
  vm.statusDetailError = '';
  vm.statusDetailBusy = false;
  vm.logErrorCount = null;
  vm.logWarnCount = null;
  vm.logCountsError = '';
  vm.logCountsBusy = false;
  vm.statusSummaryAt = 0;
  vm.statusFullAt = 0;
  vm.statusLastOkAt = 0;
  vm._applyHeartbeatSample = function () {};
  vm.heartbeatSample = function () { return {}; };
  vm._scopeGuard = function () { return true; };
  vm.loadExecPreview = function () {};
  vm.loadBudgetInfo = function () {};
  vm.loadDossierFeed = function () {};
  vm.oversightLoadFunnel = function () {};
  vm.loadKeyHistory = function () {};
  vm.loadCognition = function () {};
  return vm;
}

const tick = function () { return new Promise(function (r) { setTimeout(r, 0); }); };

(async function main() {
  const captured = loadApp();
  assert.ok(captured && captured.methods && captured.methods.loadCognitionGraph);
  assert.ok(captured.computed && captured.computed.statusSummaryState);
  assert.ok(captured.methods._abortCognitionGraphLoad);

  // ── 1. Template/CSS contract: local red error, collapsed canvas, summary states
  assert.ok(INDEX.indexOf(':data-summary-state="statusSummaryState"') >= 0,
    'summary exposes finite state marker');
  assert.ok(INDEX.indexOf('data-log-counts-error') >= 0 &&
    INDEX.indexOf('data-log-counts-retry') >= 0 &&
    INDEX.indexOf('data-log-errors-count') >= 0 &&
    INDEX.indexOf('data-bot-errors-total') >= 0,
    'summary distinguishes journal-period errors from since-start errors with local retry');
  assert.ok(INDEX.indexOf('cog-state--error text-red-300') >= 0 &&
    INDEX.indexOf(":hidden=\"cogEmpty || cogStatus.kind === 'loading' || cogStatus.kind === 'not_loaded' || cogStatus.kind === 'empty' || cogStatus.kind === 'renderer_failed' || cogStatus.kind === 'error'\"") >= 0 &&
    INDEX.indexOf(":hidden=\"cogEmpty || cogStatus.kind === 'error'\"") >= 0,
    'map error is red and collapses the empty canvas in embedded+full layouts');
  assert.ok((INDEX.match(/data-cog-load-more/g) || []).length >= 2 &&
    (INDEX.match(/data-cog-core-map/g) || []).length >= 2 &&
    INDEX.indexOf('loadCognitionGraph({detail:\'full\'})') >= 0,
    'core detail exposes honest load-more action in embedded + fullscreen');
  assert.ok(INDEX.indexOf('data-cog-vis-preload') >= 0 &&
    INDEX.indexOf('/static/vendor/vis-network/vis-network.min.js?v=__APP_VERSION__') >= 0 &&
    INDEX.indexOf('/static/vendor/vis-network/vis-network.min.js?v=__APP_VERSION__') <
      INDEX.indexOf('/web/app.js?v=__APP_VERSION__'),
    'vis-network is preloaded early with versioned content-hash URL before app.js');
  assert.ok(CSS.indexOf('.cog-state--error') >= 0 &&
    CSS.indexOf('.status-graph-full[data-cog-state="error"]') >= 0 &&
    APP.indexOf("this.toast('Когнитивная карта: '") < 0,
    'compact local error styling exists and global map toast is removed');

  // ── 2. No global toast on timeout/503/network; single local error; retry once
  {
    const vm = makeVm(captured);
    const calls = [];
    vm.api = function (url) {
      const rec = { url: url };
      calls.push(rec);
      return Promise.reject(Object.assign(new Error('timeout'), {
        aborted: true, timeout: true }));
    };
    await vm.loadCognitionGraph();
    assert.strictEqual(calls.length, 1);
    assert.strictEqual(vm.cogLoadError.message, 'сервер не ответил вовремя');
    assert.strictEqual(vm.cogStatus.kind, 'error');
    assert.strictEqual(vm.cogNoDataError, true);
    assert.strictEqual(vm.toastLog.length, 0, 'no global toast for map timeout');
    // retry twice while busy -> exactly one current request, fresh bypass
    let resolve;
    const retryCalls = [];
    vm.api = function (url, opts) {
      retryCalls.push({ url: url, opts: opts });
      return new Promise(function (res) { resolve = res; });
    };
    const p1 = vm.loadCognitionGraph({ force: true });
    const p2 = vm.loadCognitionGraph({ force: true });
    assert.strictEqual(retryCalls.length, 1, 'retry creates exactly one request');
    assert.ok(/[?&]fresh=1/.test(retryCalls[0].url),
      'explicit retry asks server fresh projection');
    assert.strictEqual(vm._cogGraphBusy, true);
    resolve(payload(null, 'RECOVERED'));
    await p1; await p2; await tick();
    assert.strictEqual(vm.cogLoadError, null);
    vm.cognitionNetwork = {};
    assert.strictEqual(vm.cogStatus.kind, 'ready');
    assert.strictEqual(vm._cogGraphBusy, false);
    assert.strictEqual(vm.cognitionGraphLoading, false);
    assert.strictEqual(vm.toastLog.length, 0);
  }

  // ── 3. Leave cancels request, late success/error ignored, no toast
  {
    const vm = makeVm(captured);
    let resolve, reject;
    let sig = null;
    vm.api = function (url, opts) {
      sig = opts && opts.signal;
      return new Promise(function (res, rej) { resolve = res; reject = rej; });
    };
    const p = vm.loadCognitionGraph();
    assert.strictEqual(vm._cogGraphBusy, true);
    vm.activeTab = 'modules';
    vm._abortCognitionGraphLoad('leave');
    assert.ok(sig && sig.aborted === true, 'leave aborts in-flight map request');
    assert.strictEqual(vm._cogGraphBusy, false);
    assert.strictEqual(vm.cognitionGraphLoading, false);
    resolve(payload(null, 'LATE_SUCCESS'));
    await p; await tick();
    assert.strictEqual(vm.cognitionGraphData, null, 'late response after leave ignored');
    assert.strictEqual(vm.cogLoadError, null);
    assert.strictEqual(vm.toastLog.length, 0);
  }
  {
    const vm = makeVm(captured);
    let reject;
    vm.api = function () {
      return new Promise(function (res, rej) { reject = rej; });
    };
    const p = vm.loadCognitionGraph();
    vm.activeTab = 'modules';
    vm._abortCognitionGraphLoad('leave');
    reject(Object.assign(new Error('fail'), { status: 503 }));
    await p; await tick();
    assert.strictEqual(vm.cogLoadError, null, 'late error after leave ignored');
    assert.strictEqual(vm.toastLog.length, 0);
  }

  // ── 4. Old request finally must not clear a newer request's busy/loading
  {
    const vm = makeVm(captured);
    const calls = [];
    vm.api = function (url, opts) {
      let resolve, reject;
      const p = new Promise(function (res, rej) { resolve = res; reject = rej; });
      calls.push({ url: url, opts: opts || {}, resolve: resolve, reject: reject });
      return p;
    };
    const p1 = vm.loadCognitionGraph();
    vm.activeTab = 'modules';
    vm._abortCognitionGraphLoad('leave');
    vm.activeTab = 'status';
    const p2 = vm.loadCognitionGraph();
    assert.strictEqual(calls.length, 2);
    calls[0].resolve(payload(null, 'OLD'));
    await p1; await tick();
    assert.strictEqual(vm._cogGraphBusy, true,
      'stale finally does not clear newer request busy owner');
    assert.strictEqual(vm.cognitionGraphLoading, true);
    assert.strictEqual(vm.cognitionGraphData, null);
    calls[1].resolve(payload(null, 'NEW'));
    await p2; await tick();
    assert.ok(vm.cognitionGraphData &&
      vm.cognitionGraphData.nodes[0].title === 'NEW');
    assert.strictEqual(vm._cogGraphBusy, false);
    assert.strictEqual(vm.cognitionGraphLoading, false);
  }

  // ── 5. Fresh cache reuse within 30s; force reloads; scope keyed
  {
    const vm = makeVm(captured);
    const calls = [];
    vm.api = function (url) {
      calls.push(url);
      return Promise.resolve(payload(vm.activeChatId, 'C' + calls.length));
    };
    await vm.loadCognitionGraph();
    assert.strictEqual(calls.length, 1);
    await vm.loadCognitionGraph();
    assert.strictEqual(calls.length, 1, 'fresh confirmed map reused without request');
    const pf = vm.loadCognitionGraph({ force: true });
    await pf; await tick();
    assert.strictEqual(calls.length, 2);
    assert.ok(/[?&]fresh=1/.test(calls[1]));
    vm.activeChatId = -1001;
    await vm.loadCognitionGraph();
    assert.strictEqual(calls.length, 3, 'chat scope has its own cache key');
  }

  // ── 6. Summary state machine and log counts error/recovery
  {
    const vm = makeVm(captured);
    assert.strictEqual(vm.statusSummaryState, 'loading');
    vm.statusError = 'Не удалось получить статус';
    assert.strictEqual(vm.statusSummaryState, 'error');
    vm.statusError = null;
    vm.statusData = { bot: { state: 'polling' } };
    assert.strictEqual(vm.statusSummaryState, 'success');
    vm.statusPartial = true;
    assert.strictEqual(vm.statusSummaryState, 'partial');
    vm.statusPartial = false;
    vm.logCountsError = 'журнал недоступен';
    assert.strictEqual(vm.statusSummaryState, 'partial');
    vm.logCountsError = '';
    assert.strictEqual(vm.statusSummaryState, 'success');
  }
  {
    const vm = makeVm(captured);
    let fail = true;
    vm.api = async function () {
      if (fail) throw Object.assign(new Error('offline'), { status: 503 });
      return { counts: { ERROR: 4, WARNING: 2, INFO: 1 } };
    };
    await vm.loadLogCounts.call(vm);
    assert.strictEqual(vm.logErrorCount, null);
    assert.strictEqual(vm.logWarnCount, null);
    assert.ok(/503/.test(vm.logCountsError), 'journal failure is visible separately');
    fail = false;
    await vm.loadLogCounts.call(vm);
    assert.strictEqual(vm.logErrorCount, 4);
    assert.strictEqual(vm.logWarnCount, 2);
    assert.strictEqual(vm.logCountsError, '');
  }

  // ── 7. Summary launches log counts before slow full /api/status finishes
  {
    const vm = makeVm(captured);
    const realLoadStatus = captured.methods.loadStatus;
    const calls = [];
    let resolveSummary, resolveFull;
    vm.api = function (url) {
      calls.push(url);
      if (url === '/api/status/summary') {
        return new Promise(function (res) { resolveSummary = res; });
      }
      if (url === '/api/status') {
        return new Promise(function (res) { resolveFull = res; });
      }
      return Promise.resolve({});
    };
    const logCalls = [];
    vm.loadLogCounts = function () { logCalls.push(Date.now()); return Promise.resolve(); };
    const now = new Date().toISOString();
    const p = realLoadStatus.call(vm);
    await tick();
    resolveSummary({
      projection: 'summary',
      bot: { state: 'polling', version: '2.58.382', errors_total: 1,
        started_at: now, uptime_seconds: 10 },
      server: { cpu_percent: 1 },
      llm: [{ module_id: 'chat', module_title: 'Основной',
        health: { status: 'pending', ok: null } }],
      uptime: { buckets: [], generated_at: now },
      context: { used: 1, limit: 100 }, permsoc: { pending: true, modules: {} },
    });
    await tick(); await tick(); await tick();
    assert.strictEqual(vm.statusPartial, true);
    assert.strictEqual(vm.statusDetailBusy, true);
    assert.strictEqual(logCalls.length, 1,
      'log counts start right after summary, before slow full details');
    assert.strictEqual(vm.statusSummaryState, 'partial');
    assert.ok(calls.indexOf('/api/status') >= 0,
      'full details still load independently');
    resolveFull({
      bot: { state: 'polling', version: '2.58.382', errors_total: 1,
        started_at: now, uptime_seconds: 11 },
      server: { cpu_percent: 1 }, llm: [], uptime: { buckets: [], generated_at: now },
      context: { used: 1, limit: 100 }, permsoc: {},
    });
    await p; await tick();
    assert.strictEqual(vm.statusPartial, false);
    assert.strictEqual(vm.statusDetailError, '');
    assert.strictEqual(vm.statusSummaryState, 'success');
    assert.strictEqual(logCalls.length, 1, 'log counts are not duplicated after full');
  }

  // ── 7b. Core detail -> full lazy load, cache keys by detail/scope
  {
    const vm = makeVm(captured);
    vm.cogMapDetail = 'core';
    vm.cogMapCoreActive = false;
    vm.cogMapFullAvailable = false;
    const calls = [];
    vm.api = function (url) {
      calls.push(url);
      if (url.indexOf('detail=full') >= 0) {
        return Promise.resolve(payload(null, 'FULL'));
      }
      const p = payload(null, 'CORE');
      p.detail = { mode: 'core', full_available: true };
      return Promise.resolve(p);
    };
    await vm.loadCognitionGraph();
    assert.strictEqual(calls.length, 1);
    assert.ok(/[?&]detail=core(?:&|$)/.test(calls[0]));
    assert.strictEqual(vm.cogMapDetail, 'core');
    assert.strictEqual(vm.cogMapCoreActive, true);
    assert.strictEqual(vm.cogMapFullAvailable, true);
    await vm.loadCognitionGraph();
    assert.strictEqual(calls.length, 1, 'core cache reused by detail');
    const pf = vm.loadCognitionGraph({ detail: 'full' });
    await pf; await tick();
    assert.strictEqual(calls.length, 2, 'load more requests full detail');
    assert.ok(/[?&]detail=full(?:&|$)/.test(calls[1]));
    assert.strictEqual(vm.cogMapDetail, 'full');
    assert.strictEqual(vm.cogMapCoreActive, false);
    await vm.loadCognitionGraph();
    assert.strictEqual(calls.length, 2, 'full cache reused; core key not reused as full');
    // chat switch resets back to initial core detail
    vm.activeChatId = -1001;
    vm._cogInvalidateForChatSwitch();
    assert.strictEqual(vm.cogMapDetail, 'core');
    assert.strictEqual(vm.cogMapCoreActive, false);
    assert.strictEqual(vm.cogMapFullAvailable, false);
    assert.strictEqual(vm._cogGraphLoadedDetail, null);
    await tick();
  }

  // ── 7c. ensureVisNetwork reuses early preload href and in-flight promise
  {
    const savedWindow = global.window;
    const savedDoc = global.document;
    const preloadHref = '/static/vendor/vis-network/vis-network.min.js?v=9&h=abcdef123456';
    const appended = [];
    const created = [];
    const doc = {
      querySelector(sel) {
        if (String(sel).indexOf('rel="preload"') >= 0 &&
            String(sel).indexOf('vis-network') >= 0) {
          return { getAttribute(k) { return k === 'href' ? preloadHref : null; } };
        }
        return null;
      },
      createElement(tag) {
        const el = { tagName: String(tag).toUpperCase(), attrs: {},
          setAttribute(k, v) { this.attrs[k] = v; this[k] = v; } };
        created.push(el);
        return el;
      },
      head: { appendChild(el) { appended.push(el); } },
    };
    const fakeWin = { vis: null };
    global.document = doc;
    global.window = fakeWin;
    const vm = makeVm(captured);
    vm.cognitionVisLoaded = false;
    vm._visPromise = null;
    const p1 = vm.ensureVisNetwork();
    const p2 = vm.ensureVisNetwork();
    assert.strictEqual(p1, p2, 'in-flight vis promise is reused');
    assert.strictEqual(appended.length, 1, 'only one vis script request/append');
    assert.strictEqual(created[0].src, preloadHref,
      'script uses exact versioned+fingerprinted preload href');
    assert.strictEqual(created[0].async, true);
    assert.strictEqual(created[0].attrs['data-vis-network'], '1');
    fakeWin.vis = { Network: function FakeNet() {} };
    created[0].onload();
    const ok = await p1;
    assert.strictEqual(ok, true);
    assert.strictEqual(vm.cognitionVisLoaded, true);

    // honest failure keeps not_loaded path (promise false, no fake canvas)
    const failedDoc = {
      querySelector() { return null; },
      createElement(tag) {
        const el = { tagName: String(tag).toUpperCase(), attrs: {},
          setAttribute(k, v) { this.attrs[k] = v; this[k] = v; } };
        created.push(el);
        return el;
      },
      head: { appendChild() {} },
    };
    global.document = failedDoc;
    global.window = { vis: null };
    const vm2 = makeVm(captured);
    vm2.cognitionVisLoaded = false;
    vm2._visPromise = null;
    const pf = vm2.ensureVisNetwork();
    created[created.length - 1].onerror();
    const okFail = await pf;
    assert.strictEqual(okFail, false, 'vis load failure resolves false honestly');
    assert.strictEqual(vm2.cognitionVisLoaded, false);
    global.window = savedWindow;
    global.document = savedDoc;
  }

  // ── 8. _cogApplyData survives re-entrant update during filter change
  {
    const vm = makeVm(captured);
    function FakeDS(ids) {
      this.map = new Map();
      ids.forEach((id) => this.map.set(String(id), { id: id }));
      this.clearCalls = 0;
      this.onEvent = null;
    }
    FakeDS.prototype.getIds = function () { return Array.from(this.map.keys()); };
    FakeDS.prototype.clear = function () { this.clearCalls += 1; this.map.clear(); };
    FakeDS.prototype.update = function (rows) {
      rows.forEach((r) => this.map.set(String(r.id), r));
      if (this.onEvent) this.onEvent();
    };
    FakeDS.prototype.remove = function (ids) {
      ids.forEach((id) => this.map.delete(String(id)));
      if (this.onEvent) this.onEvent();
    };
    FakeDS.prototype.add = function (rows) {
      rows.forEach((r) => {
        if (this.map.has(String(r.id))) {
          throw new Error('A duplicate id was found in the parameter array.');
        }
        this.map.set(String(r.id), r);
      });
      if (this.onEvent) this.onEvent();
    };
    const ds = new FakeDS(['old1', 'old2', 'keep']);
    const eds = new FakeDS(['e-old', 'e-keep']);
    vm._cognitionNodesDS = ds;
    vm._cognitionEdgesDS = eds;
    vm._cogRowOpts = function () { return {}; };
    vm._cogFallbackPosition = function () { return { x: 0, y: 0 }; };
    vm._cogRefreshFitScale = function () {};
    vm._cogRestoreCamera = function () {};
    vm._cogSyncPositions = function () {};
    vm._cogApplyNodeSizes = function () {};
    vm._cogBuildPulse = function () {};
    vm._cogBuildAggregates = function () {};
    vm._cogApplyLodVisibility = function () {};
    vm._cogApplyHighlight = function () {};
    vm._cogPaintStatic = function () {};
    global.window.CogVisual = {
      nodeRows: function (nodes) { return nodes.map(function (n) { return { id: n.id }; }); },
      edgeRows: function (edges) { return edges.map(function (e) { return { id: e.id }; }); },
    };
    // simulates re-entrant DataSet update while remove/update events fire
    ds.onEvent = function () {
      ds.onEvent = null;
      ds.update([{ id: 'keep' }, { id: 'new1' }]);
    };
    vm._cogApplyData({ nodes: [{ id: 'keep' }, { id: 'new1' }],
      edges: [{ id: 'e-keep' }, { id: 'e-new1' }] }, {});
    assert.strictEqual(ds.clearCalls, 0, 'filter update must not clear()+add()');
    assert.deepStrictEqual(ds.getIds().sort(), ['keep', 'new1']);
    assert.deepStrictEqual(eds.getIds().sort(), ['e-keep', 'e-new1']);
    delete global.window.CogVisual;
  }

  // ── 9. No map request outside Status tab
  {
    const vm = makeVm(captured);
    vm.activeTab = 'modules';
    let calls = 0;
    vm.api = function () { calls += 1; return Promise.resolve(payload(null, 'NO')); };
    await vm.loadCognitionGraph();
    assert.strictEqual(calls, 0, 'map loader is inert outside Status');
  }

  console.log('ADMIN-UI-R2-CORRECTIVE-04-COGMAP-OK');
})().catch(function (err) {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
