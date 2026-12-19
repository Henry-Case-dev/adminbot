'use strict';
/* VM probe of the real scene auto-policy recovery and scroll-cache preservation
 * (continuous ~60fps fast frames from light/budget-2 -> budgets -> full).
 * Usage: node probe_round2_vm.js [out.json]
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ROOT = path.resolve(__dirname, '../../../../..');
const SCENE = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-scene.js'), 'utf8');
const marker = '  root.NeuralScene = {';
const sandbox = {
  console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
  Uint8ClampedArray, Float32Array, Uint8Array, Promise, Map, WeakMap, Set, WeakSet,
  setTimeout: () => 0, clearTimeout: () => {}, performance: { now: () => 0 },
  requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
  document: { hidden: false, addEventListener() {}, removeEventListener() {},
    querySelector() { return null; }, querySelectorAll() { return []; },
    createElement() { return { style: {}, getContext() { return null; }, setAttribute() {}, appendChild() {} }; } },
  window: null,
};
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(SCENE.replace(marker, '  root.__TestScene = Scene;\n' + marker), sandbox, { filename: 'neural-scene.js' });
const Scene = sandbox.__TestScene;
function makeScene() {
  const s = new Scene({});
  s.visible = true; s.reduced = false; s._internalMode = null; s._autoMode = 'full';
  s._frameWarmupUntil = 0; s._sceneStartedAt = 0; s.frameTimes = []; s.effectTimes = [];
  s._budget = { thread: 0, vhs: 0, scroll: 0, decrypt: 0 }; s._reasons = [];
  s._budgetChangedAt = 0; s._autoCooldownUntil = 0; s.slowSince = 0; s.fastSince = 0;
  s.sceneTime = 5; s.stats = {}; s._emitSystemMode = () => {};
  s._resizeTargets = () => {}; s._resizeVhs = () => {}; s._applyVhs = () => {};
  s._renderStatic = () => {}; s._updateVhsSourceIfNeeded = () => {};
  s.vendor = { scrollEngine: { setOptions() {} }, scrollHost: null };
  return s;
}
const s = makeScene();
s._budget = { thread: 2, vhs: 2, scroll: 2, decrypt: 2 };
s._autoMode = 'light';
const trace = [];
let prevSig = '';
let fullAt = null, budgetZeroAt = null;
for (let f = 0; f < 2400; f++) {
  const ms = f * 16.7;
  s.frameTimes.push(16.7); if (s.frameTimes.length > 120) s.frameTimes.shift();
  s.effectTimes.push(1.5); if (s.effectTimes.length > 60) s.effectTimes.shift();
  s._autoTune(ms, 16.7);
  const sig = JSON.stringify([s._autoMode, s._budget]);
  if (sig !== prevSig) {
    prevSig = sig;
    trace.push({ atMs: Math.round(ms), autoMode: s._autoMode, budget: Object.assign({}, s._budget),
      effective: s._mode(), fastSince: Math.round(s.fastSince || 0), cooldownUntil: Math.round(s._autoCooldownUntil || 0) });
  }
  if (budgetZeroAt == null && f > 100 && s._budget.thread === 0 && s._budget.vhs === 0 &&
      s._budget.scroll === 0 && s._budget.decrypt === 0) budgetZeroAt = ms;
  if (fullAt == null && s._autoMode === 'full') fullAt = ms;
}
const cacheScene = makeScene();
const snap = { width: 10, height: 10 };
cacheScene._scrollCache = new Map([['block', snap]]);
cacheScene._scrollCachePixels = 100;
let invalidations = 0;
cacheScene._invalidateScrollCache = () => { invalidations++; };
cacheScene._applyBudgetLevel('scroll', 2, 'vm probe');
const cache = {
  invalidations,
  sizeBefore: 1,
  sizeAfter: cacheScene._scrollCache.size,
  snapshotPreserved: cacheScene._scrollCache.get('block') === snap,
  pixels: cacheScene._scrollCachePixels
};
const out = {
  generatedAt: new Date().toISOString(),
  source: 'VM of real web/static/neural/neural-scene.js continuous 16.7ms frames (fast p95=16.7ms, effect 1.5ms)',
  scenario: 'start light with budgets {thread:2,vhs:2,scroll:2,decrypt:2}, sustained fast frames',
  budgetZeroAtMs: budgetZeroAt == null ? null : Math.round(budgetZeroAt),
  fullAtMs: fullAt == null ? null : Math.round(fullAt),
  final: { autoMode: s._autoMode, budget: s._budget, effective: s._mode() },
  transitions: trace,
  scrollCachePreserve: cache
};
const outPath = process.argv[2] || path.join(__dirname, '../raw/autotune_recovery.json');
fs.writeFileSync(outPath, JSON.stringify(out, null, 1));
console.log('VM probe:', JSON.stringify({ budgetZeroAtMs: out.budgetZeroAtMs, fullAtMs: out.fullAtMs, final: out.final, transitions: trace.length, cache }));
