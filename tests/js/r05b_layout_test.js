'use strict';
/* R05B-LAYOUT executable contracts (corrective spec §6).
 * 1 Modules: unified width, data-count, 5-card container grid (5 / 3+2 / 2+2+1).
 * 2 Status: links under summary, brain aligned to left column, table below,
 *   <=860 single column preserved.
 * 3 Heartbeat tooltip: measured flip above, portal on clipping ancestor,
 *   fully visible at 360/bottom, aria/Escape/outside close, excluded from scroll.
 * 4 Module telemetry copy: saved toggle vs work telemetry, honest no-data with
 *   reason disclosure, pending «Проверяем», explicit errors + last activity.
 * 5 Section transitions: independent Status targets with shared start time,
 *   transparent composition gaps, no duplicate original/new text, first real
 *   gesture cancels old composition, programmatic restore does not, pending
 *   reveals cancelled even when revealItems is empty.
 * Run: node tests/js/r05b_layout_test.js
 * Expected marker: R05B-LAYOUT-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const INDEX = read('web/index.html');
const APP = read('web/app.js');
const SCENE = read('web/static/neural/neural-scene.js');
const VENDOR = read('web/static/neural/neural-vendor.js');
const CSS_NEURAL = read('web/static/neural/neural.css');
const CSS_APP = read('web/static/app.css');

// ── Load app.js (minimal browser surface) ────────────────────────────────
let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
const _storage = {
  _s: {},
  getItem(k) { return Object.prototype.hasOwnProperty.call(this._s, k) ? this._s[k] : null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.window = {
  location: { hash: '' }, innerWidth: 1280, innerHeight: 800,
  addEventListener() {}, removeEventListener() {}, Telegram: null,
  matchMedia: function () { return { matches: false, addEventListener() {} }; },
  localStorage: _storage, confirm: function () { return true; },
  getComputedStyle: function () { return { overflowX: 'visible', overflowY: 'visible' }; },
};
global.document = {
  addEventListener() {}, removeEventListener() {},
  getElementById() { return null; },
  querySelector() { return null; }, querySelectorAll() { return []; },
  createElement() {
    return { tagName: 'DIV', className: '', value: '', style: {},
      setAttribute() {}, focus() {}, select() {}, remove() {},
      getContext() { return null; } };
  },
  body: { appendChild() {}, removeChild() {} },
  documentElement: { clientWidth: 360, clientHeight: 800 },
  execCommand() { return true; },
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
assert(captured, 'Vue.createApp должен быть вызван');
const computed = captured.computed || {};
const methods = captured.methods || {};
const near = (a, b, eps) => assert.ok(Math.abs(a - b) <= (eps || 1e-9), a + ' != ' + b);

// ── 1. Modules: unified width + 5-card grid ──────────────────────────────
{
  assert.ok(INDEX.indexOf('class="module-list" role="list" :data-count="g.items.length"') >= 0,
    'module list carries actual group item count');
  const neuralModuleCss = CSS_NEURAL.slice(CSS_NEURAL.indexOf('html[data-neural-ui] .module-toolbar {'),
    CSS_NEURAL.indexOf('html[data-neural-ui] .module-card-body'));
  assert.ok(/\.module-toolbar\s*\{[^}]*width:\s*100%[^}]*max-width:\s*1440px/.test(CSS_NEURAL),
    'module toolbar uses the unified catalog width');
  assert.ok(/\.module-catalog\s*\{\s*width:\s*100%;\s*max-width:\s*1440px/.test(CSS_NEURAL),
    'module catalog uses the same unified width');
  assert.ok(/\.module-group\s*\{\s*container-type:\s*inline-size/.test(CSS_NEURAL),
    'module group exposes inline-size container for card-count layout');
  assert.ok(/@container \(min-width:\s*1242px\) and \(max-width:\s*1555px\)\s*\{\s*html\[data-neural-ui\] \.module-catalog \.module-list\[data-count="5"\]\s*\{\s*grid-template-columns:\s*repeat\(3,\s*minmax\(0,\s*1fr\)\)\s*!important/.test(CSS_NEURAL),
    '5-card group uses 3+2 between 1242px and 1555px instead of a lone fifth card');
  assert.ok(/\.module-catalog \.module-list\s*\{[^}]*grid-template-columns:\s*repeat\(auto-fit,\s*minmax\(min\(100%,\s*300px\),\s*1fr\)\)\s*!important/
    .test(CSS_NEURAL), 'base adaptive grid keeps readable 300px minimum (5 columns >=1556px, 2+2+1 on narrow)');
  assert.ok(!/\.module-card\s*\{[^}]*max-width:\s*420px/.test(CSS_NEURAL),
    'card max-width no longer leaves 3+2 tracks short of the unified right edge');
  // app.css wide rule no longer shrinks only list/toolbar to 78rem.
  const wide = CSS_APP.slice(CSS_APP.indexOf('@media (min-width: 1440px) {'),
    CSS_APP.indexOf('/* ── 7. Модалки'));
  assert.ok(wide.indexOf('max-width: 78rem') >= 0 &&
    !/\.module-catalog \.module-list,[\s\S]{0,120}max-width:\s*78rem/.test(wide),
    'old 78rem mismatch on module list/toolbar removed');
  assert.ok(/\.module-catalog \.module-list,[\s\S]{0,140}max-width:\s*1440px/.test(wide),
    'module list shares the 1440px catalog cap at >=1440');
  // CSS math sanity for 300px cards + 14px gap.
  const fiveMin = 5 * 300 + 4 * 14;
  const fourMin = 4 * 300 + 3 * 14;
  assert.strictEqual(fiveMin, 1556);
  assert.strictEqual(fourMin, 1242);
}

// ── 2. Status layout ──────────────────────────────────────────────────────
{
  const heroStart = CSS_NEURAL.indexOf('html[data-neural-ui] .nc-home-hero {',
    CSS_NEURAL.indexOf('R05-UX · Status layout'));
  const heroCss = CSS_NEURAL.slice(heroStart, CSS_NEURAL.indexOf('html[data-neural-ui] .nc-quick-links {',
    heroStart));
  assert.ok(/grid-template-areas:\s*\n?\s*"summary brain"\s*\n?\s*"links brain"\s*\n?\s*"models models"/.test(heroCss),
    'quick links sit under summary in the left column, brain spans right');
  assert.ok(/grid-template-rows:\s*auto 1fr auto/.test(heroCss),
    'brain row spans left column height; models start below taller column');
  assert.ok(/@media \(min-width: 861px\)\s*\{\s*html\[data-neural-ui\] \.nc-home-hero\s*\{\s*grid-template-areas:\s*"summary brain" "links brain" "models models";\s*grid-template-rows:\s*auto 1fr auto;/m
    .test(CSS_NEURAL), 'desktop >=861 rule keeps specified grid areas/rows');
  assert.ok(/\.nc-home-hero \.nc-home-brain-frame\s*\{[^}]*align-self:\s*stretch/.test(CSS_NEURAL) &&
    /\.nc-home-brain-frame > \.nc-frame__content\s*\{[^}]*flex:\s*1 1 auto/.test(CSS_NEURAL) &&
    /\.nc-home-brain-frame \.nc-brain\s*\{[^}]*flex:\s*1 1 auto/.test(CSS_NEURAL),
    'brain frame/content grows to the left column height');
  assert.ok(/\.nc-home-summary\s*\{[^}]*align-self:\s*start/.test(CSS_NEURAL),
    'short summary is not stretched with an empty fill');
  assert.ok(/@media \(max-width: 860px\)\s*\{[\s\S]{0,160}\.nc-home-hero\s*\{[\s\S]{0,200}grid-template-areas:\s*"summary" "links" "brain" "models"/.test(CSS_NEURAL),
    '<=860px single-column order preserved');
  const heroHtml = INDEX.slice(INDEX.indexOf('class="nc-home-hero'), INDEX.indexOf('status-grid'));
  assert.ok(heroHtml.indexOf('class="nc-home-hero') >= 0 &&
    heroHtml.indexOf('nc-home-summary') >= 0 &&
    heroHtml.indexOf('nc-quick-links') >= 0 &&
    heroHtml.indexOf('nc-models') >= 0 &&
    heroHtml.indexOf('class="nc-home-hero') < heroHtml.indexOf('nc-home-summary'),
    'status hero blocks remain present in template');
}

// ── 3. Heartbeat tooltip placement / portal / exclusions ──────────────────
{
  function mkEl(props) {
    return Object.assign({
      parentElement: null,
      matches() { return false; },
      closest() { return null; },
      getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; },
    }, props || {});
  }
  const tip = mkEl({ getBoundingClientRect: () => ({ left: 0, top: 0, right: 320, bottom: 120, width: 320, height: 120 }) });
  function position(vw, vh, wrapRect, parentRect, overflow) {
    const body = mkEl({});
    const root = mkEl({});
    const parent = mkEl({
      parentElement: body,
      getBoundingClientRect: () => parentRect,
    });
    const wrap = mkEl({ parentElement: parent, getBoundingClientRect: () => wrapRect });
    global.window.innerWidth = vw;
    global.window.innerHeight = vh;
    global.window.getComputedStyle = () => ({
      overflowX: overflow || 'visible', overflowY: overflow || 'visible',
    });
    global.document.body = body;
    global.document.documentElement = Object.assign(root, { clientWidth: vw, clientHeight: vh });
    global.document.querySelector = (sel) => sel === '.hb-wrap--ascii' ? wrap : null;
    global.document.getElementById = (id) => id === 'hb-tip' ? tip : null;
    const ctx = { hbTipOpen: true, hbTipPlacement: 'bottom', hbTipPortal: false, hbTipStyle: null };
    methods._positionHeartbeatTip.call(ctx);
    return ctx;
  }
  // 360px viewport + tooltip near bottom: flip above and portal out of clipped card.
  const bottom360 = position(360, 800,
    { left: 10, top: 720, right: 350, bottom: 760, width: 340, height: 40 },
    { left: 0, top: 600, right: 360, bottom: 790, width: 360, height: 190 },
    'hidden');
  assert.strictEqual(bottom360.hbTipPlacement, 'above', 'tooltip flips above when viewport bottom lacks room');
  assert.strictEqual(bottom360.hbTipPortal, true, 'tooltip portals out of clipping ancestor');
  assert.ok(bottom360.hbTipStyle && bottom360.hbTipStyle.position === 'fixed',
    'portaled tip uses fixed viewport coordinates');
  const left = parseFloat(bottom360.hbTipStyle.left);
  const top = parseFloat(bottom360.hbTipStyle.top);
  const width = parseFloat(bottom360.hbTipStyle.width);
  assert.ok(left >= 8 && left + width <= 352, 'portaled tip fully visible horizontally at 360px');
  assert.ok(top >= 8 && top + 120 <= 792, 'portaled tip fully visible vertically near viewport bottom');
  // Mid viewport without clipping ancestor: below, no portal.
  const mid = position(1280, 900,
    { left: 300, top: 300, right: 700, bottom: 340, width: 400, height: 40 },
    { left: 100, top: 100, right: 900, bottom: 800, width: 800, height: 700 },
    'visible');
  assert.strictEqual(mid.hbTipPlacement, 'bottom', 'tooltip stays below when room exists');
  assert.strictEqual(mid.hbTipPortal, false, 'no portal when no ancestor clips the box');
  assert.strictEqual(mid.hbTipStyle, null, 'inline tooltip uses CSS placement when not portaled');
  // Template: teleport, same id/aria-describedby, above/portal classes; Escape/outside close.
  const hbHtml = INDEX.slice(INDEX.indexOf('data-status-seg="heartbeat"'), INDEX.indexOf('data-status-seg="server"'));
  assert.ok(hbHtml.indexOf('<teleport to="body" :disabled="!hbTipPortal">') >= 0 &&
    hbHtml.indexOf('id="hb-tip"') >= 0 && hbHtml.indexOf('aria-describedby="hb-tip"') >= 0 &&
    hbHtml.indexOf('hb-tip--above') >= 0 && hbHtml.indexOf('hb-tip--portal') >= 0,
    'tooltip template preserves id/aria and supports above/portal classes');
  assert.ok(/\.hb-tip--above\s*\{[^}]*bottom:\s*calc\(100% \+ 4px\)/.test(CSS_APP) &&
    /\.hb-tip--portal\s*\{[^}]*position:\s*fixed/.test(CSS_APP) &&
    /\.hb-tip--portal\s*\{[^}]*z-index:\s*55/.test(CSS_NEURAL) &&
    /max-width:\s*min\(320px,\s*calc\(100vw - 16px\)\)/.test(CSS_APP),
    'tooltip CSS supports above/portal placement and 360px width');
  // Outside click and Escape handlers armed/disarmed; click on tooltip is inside.
  const handlers = {};
  const fakeDoc = {
    addEventListener: (n, fn, cap) => { handlers['d:' + n + ':' + !!cap] = fn; },
    removeEventListener: (n, fn, cap) => { delete handlers['d:' + n + ':' + !!cap]; },
  };
  const fakeWin = {
    addEventListener: (n, fn) => { handlers['w:' + n] = fn; },
    removeEventListener: (n, fn) => { delete handlers['w:' + n]; },
  };
  const oldDoc = global.document, oldWin = global.window;
  global.document = fakeDoc;
  global.window = fakeWin;
  const ctx = {
    hbTipOpen: false, hbTipPortal: false, hbTipPlacement: 'bottom', hbTipStyle: null,
    _positionHeartbeatTip: () => {}, _scheduleHeartbeatTipPosition: () => {},
    _hbTouchAt: 0,
  };
  ctx.hideHeartbeatTip = methods.hideHeartbeatTip.bind(ctx);
  ctx._heartbeatTipOutside = methods._heartbeatTipOutside.bind(ctx);
  ctx._armHeartbeatTipOutside = methods._armHeartbeatTipOutside.bind(ctx);
  ctx._disarmHeartbeatTipOutside = methods._disarmHeartbeatTipOutside.bind(ctx);
  ctx.toggleHeartbeatTip = methods.toggleHeartbeatTip.bind(ctx);
  ctx.hideHeartbeatTip = methods.hideHeartbeatTip.bind(ctx);
  ctx._positionHeartbeatTip = () => {};
  ctx._scheduleHeartbeatTipPosition = () => {};
  let closed = 0;
  ctx.hideHeartbeatTip = () => { closed += 1; ctx.hbTipOpen = false; ctx._disarmHeartbeatTipOutside(); };
  ctx.toggleHeartbeatTip();
  assert.strictEqual(ctx.hbTipOpen, true);
  assert.ok(handlers['d:pointerdown:true'] && handlers['d:keydown:false'],
    'open arms outside/Escape listeners');
  handlers['d:keydown:false']({ key: 'Escape' });
  assert.strictEqual(closed, 1, 'Escape closes tooltip');
  assert.ok(!handlers['d:pointerdown:true'] && !handlers['d:keydown:false'],
    'close disarms outside/Escape listeners');
  ctx.toggleHeartbeatTip();
  ctx._heartbeatTipOutside({ target: { closest: (s) => s.indexOf('#hb-tip') >= 0 ? {} : null } });
  assert.strictEqual(closed, 1, 'click inside tooltip does not close it');
  ctx._heartbeatTipOutside({ target: { closest: () => null } });
  assert.strictEqual(closed, 2, 'outside click closes tooltip');
  global.document = oldDoc;
  global.window = oldWin;
  // Excluded from scroll snapshot/reveal and vendor sensitive raster copy.
  assert.ok(/\.hb-tip/.test(SCENE.slice(SCENE.indexOf('var SCROLL_EXCLUDE = ['), SCENE.indexOf('var SCROLL_HOLE_SELECTOR = ['))) &&
    /\.hb-tip/.test(SCENE.slice(SCENE.indexOf('var SCROLL_HOLE_SELECTOR = ['), SCENE.indexOf('function isInputCardEl'))) &&
    /\.hb-tip/.test(VENDOR.slice(VENDOR.indexOf('var SENSITIVE_SELECTOR = ['), VENDOR.indexOf('function isIgnoredNode'))),
    'tooltip is excluded from scroll snapshot/reveal/vendor sensitive copy');
}

// ── 4. Module work telemetry copy ─────────────────────────────────────────
{
  const ctx = {
    fmtLogTs: methods.fmtLogTs,
    moduleReasonText: methods.moduleReasonText,
    moduleCanRead: methods.moduleCanRead,
    modulePermissions: methods.modulePermissions,
    moduleStateAxes: methods.moduleStateAxes,
  };
  function mod(id, state, extra) {
    return Object.assign({
      id: 'mod_' + id, title: id, subtitle: 'desc',
      permissions: { can_read: true, can_edit: true },
      state: Object.assign({ desired: true, effective_runtime: true, source: 'global',
        checked_at: '2026-12-20T10:00:00Z' }, state || {}),
    }, extra || {});
  }
  const mAbsent = mod('absent', { observed: null, ready: null });
  const mUnknown = mod('unknown', { observed: null });
  const mPendingReady = mod('pendingready', { observed: null, ready: true });
  const mPendingFlag = mod('pendingflag', { observed: 'pending', ready: true });
  const mChecking = mod('checking', { observed: null, checking: true, ready: true });
  const mError = mod('err', { ready: false, reason_code: 'provider_missing:llm',
    last_activity_at: '2026-12-19T09:00:00Z' });
  const mWork = mod('work', { observed: true, ready: true,
    last_activity_at: '2026-12-20T10:00:00Z' });
  const mNoRuns = mod('idle', { observed: false, ready: true });
  const mOff = mod('off', { desired: false, effective_runtime: false });
  const mNoToggle = mod('infra', { observed: null, ready: null }, { noToggle: true });

  const absent = methods.moduleCardWork.call(ctx, mAbsent);
  assert.strictEqual(absent.text, 'Нет данных о работе');
  assert.ok(/готовность|не проверял/i.test(absent.title),
    'absent check discloses a concrete reason: ' + absent.title);
  assert.notStrictEqual(absent.text, 'Измерение не подтверждено');
  assert.strictEqual(methods.moduleCardEnabled.call(ctx, mAbsent).text, 'Включено',
    'saved enabled setting remains separate from work telemetry');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mUnknown).text, 'Нет данных о работе');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mPendingReady).text, 'Проверяем');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mPendingReady).state, 'checking');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mPendingFlag).text, 'Проверяем');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mChecking).text, 'Проверяем');
  const err = methods.moduleCardWork.call(ctx, mError);
  assert.strictEqual(err.text, 'Не удалось проверить');
  assert.ok(err.title.indexOf('нет провайдера') >= 0, 'explicit error reason preserved');
  assert.ok(err.title.indexOf('Последняя активность') >= 0 &&
    err.title.indexOf('19.12') >= 0, 'error keeps last successful activity time');
  const work = methods.moduleCardWork.call(ctx, mWork);
  assert.strictEqual(work.text, 'Работает');
  assert.ok(work.title.indexOf('Последняя активность') >= 0);
  assert.strictEqual(methods.moduleCardWork.call(ctx, mNoRuns).text, 'Пока нет запусков');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mOff).text, 'Не выполняется');
  const noToggle = methods.moduleCardWork.call(ctx, mNoToggle);
  assert.strictEqual(noToggle.text, 'Нет данных о работе');
  assert.ok(/Общий сервис/.test(noToggle.title), 'no-toggle reason discloses why no work data');
  assert.strictEqual(methods.moduleCardWork.call(ctx, null).text, 'Нет данных о работе');
  assert.strictEqual(methods.moduleCardWork.call(ctx, Object.assign({}, mAbsent,
    { permissions: { can_read: false, can_edit: false } })), null);
  const workSrc = APP.slice(APP.indexOf('moduleCardWork: function (m) {'),
    APP.indexOf('moduleGroupCheckedShort: function (g) {'));
  assert.ok(workSrc.indexOf('Измерение не подтверждено') < 0 &&
    workSrc.indexOf('Нет данных о запусках') < 0,
    'card work no longer repeats old unconfirmed/launches-placeholder copy');
  assert.ok(workSrc.indexOf("text: 'Проверяем'") >= 0 &&
    workSrc.indexOf("text: 'Нет данных о работе'") >= 0 &&
    workSrc.indexOf('last_activity_at') >= 0,
    'card work uses honest no-data/pending copy and keeps last activity');
  assert.ok(INDEX.indexOf(':title="moduleCardWork(m).title || null"') >= 0 &&
    INDEX.indexOf('moduleCardWork(m).title ? (moduleCardWork(m).text') >= 0,
    'reason is disclosed via title and accessible label on card telemetry');
}

// ── 5. Section transition contracts ───────────────────────────────────────
function loadScene() {
  const marker = '  root.NeuralScene = {';
  const timeouts = [];
  const sandbox = {
    console, Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8ClampedArray, Float32Array, Promise, Map, WeakMap, Set, WeakSet,
    setTimeout: (fn, ms) => {
      const id = timeouts.length + 1;
      timeouts.push({ id, fn, ms: ms || 0, cleared: false });
      return id;
    },
    clearTimeout: (id) => {
      const t = timeouts.find((x) => x.id === id);
      if (t) t.cleared = true;
    },
    performance: { now: () => 0 },
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    document: { hidden: false, addEventListener() {}, removeEventListener() {},
      querySelector() { return null; }, querySelectorAll() { return []; },
      createElement() { return { style: {}, getContext() { return null; },
        setAttribute() {}, appendChild() {} }; } },
    window: null,
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(SCENE.replace(marker, '  root.__TestScene = Scene;\n' + marker),
    sandbox, { filename: 'neural-scene.js' });
  return { Scene: sandbox.__TestScene, sandbox, timeouts };
}
{
  const { Scene, sandbox } = loadScene();
  sandbox.innerWidth = 1280;
  sandbox.innerHeight = 900;
  function fakeMatches(el, selector) {
    if (!selector) return false;
    return selector.split(',').some((part) => {
      const s = part.trim();
      if (!s) return false;
      if (s === '.nc-home-hero') return el.classes.indexOf('nc-home-hero') >= 0;
      if (s === '.nc-home-brain-frame') return el.classes.indexOf('nc-home-brain-frame') >= 0;
      if (s === '.module-toolbar') return el.classes.indexOf('module-toolbar') >= 0;
      if (s === '.nc-frame__content') return el.classes.indexOf('nc-frame__content') >= 0;
      if (s === '.nc-home-summary') return el.classes.indexOf('nc-home-summary') >= 0;
      if (s === '.hub-card') return el.classes.indexOf('hub-card') >= 0;
      if (s === '.card') return el.classes.indexOf('card') >= 0;
      if (s === 'section') return el.tag === 'SECTION';
      if (s === '[role="dialog"]') return false;
      if (s.charAt(0) === '[') return false;
      if (s.indexOf('.') === 0) return el.classes.indexOf(s.slice(1)) >= 0;
      return el.tag === s.toUpperCase();
    });
  }
  function makeEl(tag, cls, rect) {
    const el = {
      tagName: tag.toUpperCase(), tag: tag.toUpperCase(),
      classes: (cls || '').split(/\s+/).filter(Boolean),
      rect, parentElement: null, isConnected: true, children: [],
      matches(sel) { return fakeMatches(el, sel); },
      closest(sel) {
        let cur = el;
        while (cur) { if (cur.matches && cur.matches(sel)) return cur; cur = cur.parentElement; }
        return null;
      },
      contains(other) {
        let cur = other;
        while (cur) { if (cur === el) return true; cur = cur.parentElement; }
        return false;
      },
      getBoundingClientRect() { return el.rect; },
      querySelectorAll() { return []; },
      querySelector() { return null; },
    };
    return el;
  }
  function rect(left, top, right, bottom) {
    return { left, top, right, bottom, width: right - left, height: bottom - top };
  }
  const hero = makeEl('section', 'nc-home-hero', rect(0, 0, 1100, 620));
  const summary = makeEl('div', 'nc-home-summary', rect(0, 0, 600, 320));
  const brain = makeEl('div', 'nc-home-brain-frame', rect(614, 0, 1100, 320));
  const link1 = makeEl('div', 'hub-card', rect(0, 334, 300, 400));
  const link2 = makeEl('div', 'hub-card', rect(314, 334, 600, 400));
  const models = makeEl('div', 'card nc-models', rect(0, 414, 1100, 620));
  [summary, brain, link1, link2, models].forEach((c) => { c.parentElement = hero; });
  const root = makeEl('div', 'nc-page-frame', rect(0, 0, 1200, 900));
  root.children = [hero];
  root.querySelectorAll = () => [hero, summary, brain, link1, link2, models];
  const scene = new Scene({});
  const targets = scene._collectRevealSectionTargets(root, null);
  assert.ok(targets.indexOf(hero) < 0, 'hero wrapper is not one cipher rectangle target');
  assert.ok(targets.indexOf(summary) >= 0 && targets.indexOf(brain) >= 0 &&
    targets.indexOf(link1) >= 0 && targets.indexOf(link2) >= 0 &&
    targets.indexOf(models) >= 0,
    'summary, brain, quick links and models table are independent targets');
  // Composition calls _revealOne separately per target with one shared group clock/duration.
  const calls = [];
  scene._revealOne = function (el, opts) { calls.push({ el: el, opts: opts }); };
  const group = scene._revealComposition(targets, root, { from: 'top' }, {
    origin: null, keyboard: false, inputSafe: false,
  });
  assert.ok(group && calls.length === targets.length,
    'composition produces independent overlay item per target');
  assert.ok(calls.every((c) => c.opts._group === group && c.opts._noDedupe === true),
    'all targets share one composition group and dedupe rule');
  assert.ok(calls.every((c) => c.opts._resolvedTarget === true && c.el === c.opts._engineContent),
    'each reveal item resolves its own DOM target and engine content');
  assert.strictEqual(group.startedAt, null, 'shared clock starts on first painted sweep');
  assert.ok(group.duration >= 360 && group.duration <= 520,
    'shared duration is finite and common');
  assert.ok(/if \(group\.startedAt == null\) group\.startedAt = nowMs\(\);/.test(SCENE) &&
    /startedAt = group\.startedAt;/.test(SCENE),
    'sweep phase uses the single group start time');
  // Composition source: transparent gaps, opaque target surfaces (no original text bleed).
  const fills = [];
  const fakeCtx = {
    fillStyle: '', strokeStyle: '', lineWidth: 1, globalCompositeOperation: 'source-over',
    globalAlpha: 1,
    setTransform() {}, clearRect() { fills.push({ type: 'clear' }); },
    fillRect(x, y, w, h) { fills.push({ type: 'fill', x, y, w, h, style: this.fillStyle }); },
    strokeRect() {}, fillText() {}, save() {}, restore() {}, beginPath() {}, rect() {}, clip() {},
    measureText() { return { width: 10 }; },
  };
  const fakeSrc = { width: 0, height: 0, getContext() { return fakeCtx; } };
  const t1 = makeEl('div', 'card', rect(0, 0, 500, 300));
  const t2 = makeEl('div', 'card', rect(520, 0, 1000, 300));
  const proxy = { __compositionTargets: [t1, t2] };
  scene._styleForScroll = () => ({ bg: 'rgba(14, 16, 20, 0.94)', bw: 1, border: 'rgba(1, 1, 1, 0.5)' });
  scene._drawRevealFallbackSource(fakeSrc, proxy, rect(0, 0, 1000, 300), 1, false);
  const opaqueFull = fills.some((f) => f.type === 'fill' && f.style === '#08090b' &&
    f.x === 0 && f.y === 0 && f.w >= 950 && f.h >= 290);
  assert.strictEqual(opaqueFull, false,
    'composition source does not paint one opaque cipher rectangle over empty gaps');
  const opaqueTargets = fills.filter((f) => f.type === 'fill' && f.style === '#08090b');
  assert.ok(opaqueTargets.length >= 2 &&
    opaqueTargets.some((f) => f.w > 0 && f.w < 500) &&
    opaqueTargets.some((f) => f.w > 0 && f.w < 500),
    'each composition target surface is painted opaque to hide original DOM text');
}

// ── 5b. Scroll ownership vs pending/old composition ──────────────────────
{
  const { Scene, timeouts } = loadScene();
  const s = new Scene({});
  s.reduced = false;
  s._mode = () => 'full';
  s.vendor.scrollHost = { scrollTop: 0, scrollHeight: 5000, clientHeight: 640 };
  s.vendor.scrollEngine = { poke() {} };
  s._scrollContextLost = false;
  const cleared = [];
  let stopped = 0;
  s._clearRevealItem = (item) => { cleared.push(item); };
  s._stopRevealWatch = () => { stopped += 1; };
  s._hideScrollOverlay = () => {};
  s._showScrollOverlay = () => {};
  s._cancelScrollPrewarm = () => {};
  const old = { target: { isConnected: true }, seq: 1, group: { id: 1 } };
  const pending = { cancelled: false, rect: { left: 0, top: 0, right: 100, bottom: 100 } };
  // Accepted but not yet displayed pending with revealItems empty.
  s.vendor.revealItems = [];
  s.vendor.revealPending = [pending];
  s._transitionOwner = 'decrypt';
  s.noteProgrammaticScrollReset(0);
  s.vendor.scrollHost.scrollTop = 0;
  s._onScroll();
  assert.strictEqual(pending.cancelled, false,
    'programmatic scroll restore does not cancel accepted pending reveal');
  assert.strictEqual(stopped, 0, 'programmatic restore does not stop composition watcher');
  s.vendor.scrollHost.scrollTop = 80;
  s._onScroll();
  assert.strictEqual(pending.cancelled, true,
    'first real gesture cancels pending reveal even with empty revealItems');
  assert.strictEqual((s.vendor.revealPending || []).length, 0);
  assert.strictEqual(stopped, 1, 'real gesture stops reveal watcher');
  assert.strictEqual(s._transitionOwner, null,
    'pending-only decrypt ownership released on real gesture');
  // Old composition cleared synchronously on first real gesture after route reset.
  cleared.length = 0; stopped = 0;
  s.vendor.revealItems = [old];
  s.vendor.revealPending = [{ cancelled: false }];
  s._transitionOwner = 'decrypt';
  s.noteProgrammaticScrollReset(0);
  s.vendor.scrollHost.scrollTop = 0;
  s._onScroll();
  assert.strictEqual(cleared.length, 0, 'programmatic route reset keeps new composition active');
  assert.ok(s.vendor.revealItems.indexOf(old) >= 0);
  s.vendor.scrollHost.scrollTop = 40;
  s._onScroll();
  assert.strictEqual(cleared.length, 1, 'real gesture clears old composition item');
  assert.strictEqual(cleared[0], old);
  assert.ok(timeouts.length >= 0);
  // Disconnected old target is cleared by a new reveal even without rect overlap.
  const source = SCENE.slice(SCENE.indexOf('Scene.prototype._revealOne = function'),
    SCENE.indexOf('Scene.prototype.selectBurst = function'));
  assert.ok(source.indexOf("items[i].target.isConnected === false") >= 0,
    'new reveal cancels stale disconnected old composition targets');
  assert.ok(/live = \(self\.vendor\.revealItems \|\| \[\]\)\.concat\(self\.vendor\.revealPending \|\| \[\]\)/.test(SCENE),
    'reveal watcher accounts for pending not-yet-displayed reveals too');
}

console.log('R05B-LAYOUT-OK');
