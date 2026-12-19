'use strict';
/* hotfix7 round 10.25 (T-2658…T-2694, ADR-1025-13) — регресс областей A/B/C/D:
 *   A (D1)  — единый сток высоты `--shell-h`, два явных режима normal/fullscreen,
 *             legacy-откат `shell-layout-legacy` (`UI_SHELL_LAYOUT_V2`).
 *   B (D2)  — premium ECG sweep-wipe (Canvas 2D), форма P/Q/R/S/T, свечение,
 *             отсутствие «плавающей точки»/`pulseX`; off-путь canvas-legacy.
 *   C (D3)  — серо-графитовые `--shell-*`-токены, specular/texture, глубина,
 *             удаление виньетки; `UI_SHELL_GLASS_V2` + `shell-glass-legacy`.
 *   D (D4)  — выравнивание shell; env-only флаги в settings/routes.
 *
 * Падает на коде до HOTFIX7 (нет --shell-*, pulseX, нет premium-рендера).
 * Запуск: node tests/js/round1025_hotfix7_shell_glass_heartbeat_test.js
 */
const path = require('path');
const fs = require('fs');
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
  matchMedia: () => ({ matches: false }), devicePixelRatio: 2,
  requestAnimationFrame: () => 1, cancelAnimationFrame() {},
};
global.document = {
  addEventListener() {}, getElementById() { return null; },
  querySelector() { return null; }, querySelectorAll() { return []; },
  createElement() {
    return { getContext: () => ({}), clientWidth: 320, clientHeight: 56,
             width: 0, height: 0 };
  },
  documentElement: {
    style: { setProperty() {} },
    classList: {
      _s: {},
      toggle(name, on) { this._s[name] = !!on; },
      contains(name) { return !!this._s[name]; },
    },
  },
};
global.history = { replaceState() {} };
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(__dirname, '..', '..', 'web', 'app.js'));
assert(captured, 'Vue.createApp должен быть вызван');
const methods = captured.methods;
const computed = captured.computed;

const ROOT = path.join(__dirname, '..', '..');
const INDEX = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const APP_JS = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
const CSS = fs.readFileSync(path.join(ROOT, 'web', 'static', 'app.css'), 'utf8');
const SETTINGS = fs.readFileSync(
  path.join(ROOT, 'config', 'settings.py'), 'utf8');
const ROUTES = fs.readFileSync(path.join(ROOT, 'web', 'api', 'routes.py'),
  'utf8');
const MATRIX = fs.readFileSync(
  path.join(ROOT, 'tools', 'ui_round1025_matrix.py'), 'utf8');

function mockCtx() {
  const calls = { arc: 0, radial: 0, lineTo: 0, stroke: 0, moveTo: 0 };
  const grad = { addColorStop() {} };
  return {
    _calls: calls,
    clearRect() {}, save() {}, restore() {}, beginPath() {},
    moveTo() { calls.moveTo++; }, lineTo() { calls.lineTo++; },
    stroke() { calls.stroke++; }, closePath() {},
    arc() { calls.arc++; }, fill() {},
    createRadialGradient() { calls.radial++; return grad; },
    set strokeStyle(v) {}, get strokeStyle() { return ''; },
    set fillStyle(v) {}, get fillStyle() { return ''; },
    set lineWidth(v) {}, get lineWidth() { return 1; },
    set globalAlpha(v) {}, get globalAlpha() { return 1; },
    set shadowBlur(v) {}, get shadowBlur() { return 0; },
    set shadowColor(v) {}, get shadowColor() { return ''; },
    set lineJoin(v) {}, get lineJoin() { return ''; },
    set lineCap(v) {}, get lineCap() { return ''; },
  };
}

function canvasStub() {
  const ctx = mockCtx();
  return { cv: { getContext: () => ctx, clientWidth: 320, clientHeight: 56,
                 width: 0, height: 0 }, ctx };
}

// ── A. Единый сток высоты + два режима ─────────────────────────────────────
{
  // HOTFIX9 (ADR-1025-17 D1): единственный источник — `--app-usable-height`
  // (JS inline в TMA), всегда валидный CSS-фолбэк `100vh`; апгрейд до `100dvh`
  // строго за @supports; `--shell-h` — только алиас (второго источника нет).
  assert.ok(/--app-usable-height:\s*100vh;/.test(CSS),
    'A: базовый --app-usable-height = 100vh');
  assert.ok(/--shell-h:\s*var\(--app-usable-height\)/.test(CSS),
    'A: --shell-h — алиас --app-usable-height');
  assert.ok(!/--shell-h:\s*100dvh;/.test(CSS) && !/--shell-h:\s*100vh;/.test(CSS),
    'A: у --shell-h нет собственного значения (только алиас)');
  assert.ok(
    /@supports \(height: 100dvh\)[\s\S]{0,200}--app-usable-height:\s*100dvh/
      .test(CSS),
    'A: dvh-апгрейд только внутри @supports (реальный фолбэк)');
  assert.ok(/\.app-shell \{[\s\S]{0,700}min-height: var\(--shell-h\)/.test(CSS),
    'A: .app-shell min-height из --shell-h');
  assert.ok(
    /\.app-shell\.shell-mobile:not\(\.shell-layout-legacy\),[\s\S]{0,200}height:\s*var\(--app-usable-height/
      .test(CSS),
    'A: mobile flex-колонка height = --app-usable-height');
  assert.ok(
    /\.app-shell\.fullscreen-mode:not\(\.shell-layout-legacy\)[\s\S]{0,200}height:\s*var\(--app-usable-height/
      .test(CSS),
    'A: fullscreen height = --app-usable-height');
  // Конкурирующего min-height(stable) в базовом .app-shell больше нет.
  assert.ok(!/\.app-shell \{[\s\S]{0,400}min-height: var\(--tg-viewport-stable-height/
    .test(CSS), 'A: убран конкурирующий min-height(stable)');
  // Legacy-откат.
  assert.ok(/\.app-shell\.shell-layout-legacy\.fullscreen-mode \{[\s\S]{0,200}height: 100dvh/
    .test(CSS), 'A: legacy-fullscreen возвращает 100dvh');
  assert.ok(computed.shellLayoutV2 &&
    computed.shellLayoutV2.call({ uiFlag: () => true }) === true,
    'A: shellLayoutV2 default ON');
  assert.ok(computed.shellLayoutV2.call({ uiFlag: () => false }) === false,
    'A: UI_SHELL_LAYOUT_V2=OFF → legacy');
  assert.ok(computed.shellFlexV3 &&
    computed.shellFlexV3.call({ uiFlag: () => true }) === true,
    'A: shellFlexV3 default ON');
  assert.ok(computed.shellFlexV3.call({ uiFlag: () => false }) === false,
    'A: UI_SHELL_FLEX_V3=OFF → legacy');
  assert.ok(INDEX.indexOf('shell-layout-legacy') >= 0,
    'A: класс legacy привязан в разметке');
  // heartbeat не схлопывается (D1.6).
  assert.ok(/\.hb-wrap \{[^}]*min-height: 56px/.test(CSS),
    'A: hb-wrap min-height 56px');
}

// ── B. ASCII heartbeat (owner addendum 20.12.2026 supersedes synthetic ECG) ─
{
  // Original ascii.rest heartbeat recipe is the actual renderer.
  assert.ok(INDEX.indexOf('recipe="heartbeat"') >= 0 &&
    INDEX.indexOf('heartbeatAsciiOpts') >= 0,
    'B: original ascii.rest heartbeat mounted in existing status block');
  const ascii = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-ascii.js'), 'utf8');
  const bundle = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/ascii-rest.js'), 'utf8');
  assert.ok(ascii.indexOf('addAnimation') >= 0 && ascii.indexOf('coordinator') >= 0,
    'B: shared ASCII coordinator owns visible animation cadence');
  assert.ok(bundle.indexOf('hidden gaps') >= 0 || bundle.indexOf('╷') >= 0 ||
    bundle.indexOf('HEARTS') >= 0, 'B: original heartbeat glyph/heart algorithm bundled');
  // No synthetic PQRST/BPM telemetry generator in active product code.
  assert.ok(!/_hbEcg: function \(u\) \{[\s\S]{0,400}Math\.exp/.test(APP_JS),
    'B: synthetic PQRST generator removed from active draw path');
  assert.ok(typeof methods._hbEcg === 'function' && methods._hbEcg(0.365) === 0,
    'B: legacy ECG helper is inert compatibility stub, returns 0');
  assert.ok(/heartbeatPremium/.test(APP_JS) &&
    computed.heartbeatPremium.call({ uiFlag: () => true }) === true,
    'B: compatibility flag no longer disables ASCII heartbeat');
  // Real series adapter from actual hbSeries samples (no random/sin/BPM).
  const opts = computed.heartbeatAsciiOpts.call({
    hbSeries: [{ ts: 1, v: 23.4 }, { ts: 2, v: 41 }],
    hbState: 'healthy', viewportWidth: 1440
  });
  assert.strictEqual(opts.value, 41, 'B: big number uses latest real sample');
  assert.strictEqual(opts.unit, '%', 'B: unit is the same real series unit');
  assert.strictEqual(opts.compact, false, 'B: desktop uses full 72x15 composition');
  assert.ok(opts.series.length === 2 && Math.abs(opts.series[1] - 0.41) < 1e-9,
    'B: normalized real series passed to original renderer');
  const noData = computed.heartbeatAsciiOpts.call({ hbSeries: [], hbState: 'unknown', viewportWidth: 390 });
  assert.strictEqual(noData.value, null, 'B: no data -> dash, not fake value');
  assert.strictEqual(noData.compact, true, 'B: narrow viewport uses compact stacked variant');
  // Real state/series method present; no synthetic BPM literal.
  assert.ok(/_applyHeartbeatSample: function/.test(APP_JS) &&
    APP_JS.indexOf('this.hbSeries = arr') >= 0, 'B: real bounded telemetry window');
  assert.ok(!/bpm\s*[:=]/i.test(APP_JS), 'B: без выдуманного BPM');
  assert.ok(/_heartbeatTransition: function/.test(APP_JS), 'B: state-machine на месте');
  assert.ok(/heartbeatSample: function/.test(APP_JS), 'B: телеметрия на месте');
  assert.ok(/class="hb-wrap/.test(INDEX) && INDEX.indexOf('hb-tip') >= 0 &&
    INDEX.indexOf('heartbeatTip.cpu') >= 0 && INDEX.indexOf('heartbeatTip.disk') >= 0,
    'B: tooltip CPU/RAM/disk/status/time/reason preserved');
}

// ── C. Серо-графитовый shell-слой + глубина ────────────────────────────────
{
  // HOTFIX9 (ADR-1025-17 D4): `--shell-texture` УДАЛЕНА; `--shell-specular`
  // (не-repeating блик) сохранён.
  for (const tok of ['--shell-bg', '--shell-bg-strong', '--shell-border-color',
                     '--shell-highlight', '--shell-shadow', '--shell-blur',
                     '--shell-specular', '--card-shadow']) {
    assert.ok(CSS.indexOf(tok + ':') >= 0, 'C: токен ' + tok);
  }
  assert.ok(CSS.indexOf('--shell-texture:') < 0,
    'C: --shell-texture удалена (UPD3 §7)');
  assert.ok(/--shell-blur:\s*blur\(/.test(CSS), 'C: shell-blur = blur()');
  assert.ok(/--glass-shadow:[^;]*0\.55/.test(CSS),
    'C: --glass-shadow смягчён (.55)');
  assert.ok(/--card-shadow:/.test(CSS), 'C: отдельная card-shadow');
  // Карточки — card-shadow; модалки — glass-shadow.
  assert.ok(/box-shadow: var\(--card-shadow\)/.test(CSS),
    'C: карточки на --card-shadow');
  assert.ok(/\.modal-card \{\s*box-shadow: var\(--glass-shadow\)/.test(CSS),
    'C: модалки на --glass-shadow');
  // Shell-панели — shell-токены. D13 (§18I.14) + ASAP-UI-02 §2.1:
  // bottom-nav/more-sheet/mobile-topnav удалены; shell-токены живут на
  // sidebar/drawer/шапке.
  for (const sel of ['.app-sidebar', '.app-drawer', 'header.header-sticky']) {
    assert.ok(CSS.indexOf(sel) >= 0, 'C: панель ' + sel);
  }
  assert.ok(CSS.indexOf('.bottom-nav') < 0 && CSS.indexOf('.more-sheet') < 0,
    'C/D13: правила удалённых нижних панелей отсутствуют');
  assert.ok(CSS.indexOf('mobile-topnav') < 0,
    'C/ASAP-UI-02: постоянной мобильной панели разделов нет');
  assert.ok(/box-shadow: var\(--shell-shadow\)/.test(CSS),
    'C: shell-shadow применён');
  assert.ok(/background-image: var\(--shell-specular\);/
    .test(CSS), 'C: specular (без текстуры, CSS-градиент)');
  assert.ok(!/background-image: var\(--shell-specular\), var\(--shell-texture\)/
    .test(CSS), 'C: диагональная текстура снята со всех shell-поверхностей');
  // @supports-фолбэк shell → --shell-bg-strong.
  assert.ok(/@supports not \(\(backdrop-filter: blur\(1px\)\)[\s\S]{0,900}background-color: var\(--shell-bg-strong\)/
    .test(CSS), 'C: @supports фолбэк shell');
  // Legacy-откат.
  assert.ok(/shell-glass-legacy/.test(CSS), 'C: legacy-токены shell');
  assert.ok(computed.shellGlassV2.call({ uiFlag: () => false }) === false,
    'C: UI_SHELL_GLASS_V2=OFF');
  assert.ok(INDEX.indexOf('shell-glass-legacy') >= 0,
    'C: класс legacy в разметке');
  // §10/виньетка: opacity .30; механизм сохранён.
  assert.ok(/body::before \{[\s\S]{0,900}opacity: \.30;/.test(CSS),
    'C: body::before opacity .30');
  assert.ok(/@keyframes grad-spin/.test(CSS) &&
    /--grad-speed:75s/.test(CSS), 'C: фон §10 сохранён');
  // CSP/§9: без data-URI/внешних ассетов и backdrop url-фильтра.
  assert.ok(!/backdrop-filter\s*:\s*url\(/.test(CSS),
    'C: нет backdrop url-фильтра');
  assert.ok(!/--shell-texture:\s*url\(/.test(CSS) &&
    !/--shell-specular:\s*url\(/.test(CSS),
    'C: текстура/specular без data-URI/ассетов');
}

// ── D. Флаги env-only + матрица ────────────────────────────────────────────
{
  for (const flag of ['UI_SHELL_GLASS_V2', 'UI_HEARTBEAT_PREMIUM',
                      'UI_SHELL_LAYOUT_V2']) {
    assert.ok(SETTINGS.indexOf(flag + ': ClassVar') >= 0,
      'D: settings флаг ' + flag);
    assert.ok(ROUTES.indexOf(flag) >= 0, 'D: ui_flags доставка ' + flag);
    assert.ok(APP_JS.indexOf(flag) >= 0, 'D: фронт читает ' + flag);
  }
  // HOTFIX10 (10.25) — bump 2.58.12 → 2.58.13 (ADR-1025-18, T-2864).
  assert.ok(/APP_VERSION = "2\.58\.255"/.test(SETTINGS), 'D: APP_VERSION 2.58.34');
  // Матрица: 5 режимов + пробы shell/glass/heartbeat.
  for (const m of ['desktop_normal', 'desktop_fullscreen', 'tablet',
                   'mobile_regular', 'mobile_fullscreen']) {
    assert.ok(MATRIX.indexOf(m) >= 0, 'D: режим ' + m);
  }
  assert.ok(MATRIX.indexOf('F7_PROBE_JS') >= 0, 'D: F7-проба');
  assert.ok(MATRIX.indexOf('_hotfix7_failures') >= 0, 'D: F7-failures');
  assert.ok(MATRIX.indexOf('fullscreenChanged') >= 0,
    'D: матрица форсирует fullscreen');
  assert.ok(MATRIX.indexOf('f2ShellH') >= 0, 'D: F-2 проба фолбэка height');
  assert.ok(MATRIX.indexOf('__f2_broken') >= 0,
    'D: F-2 эмуляция старого WebView без dvh');
  const CATALOG = fs.readFileSync(
    path.join(ROOT, 'services', 'param_catalog.py'), 'utf8');
  assert.ok(CATALOG.indexOf('UI_SHELL_GLASS_V2') < 0 &&
    CATALOG.indexOf('UI_HEARTBEAT_PREMIUM') < 0 &&
    CATALOG.indexOf('UI_SHELL_LAYOUT_V2') < 0,
    'D: Δ каталога = 0 (флаги вне param_catalog)');
}

console.log('HOTFIX7-SHELL-GLASS-HEARTBEAT-OK');
