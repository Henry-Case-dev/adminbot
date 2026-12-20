'use strict';
/* ADMIN-UI-R2-CORRECTIVE-03 live-fix regression contracts:
 *  - Help overflow/12px (minmax(0,1fr), min-width:0, wrap, >=12px floor);
 *  - narrow ASCII bars never truncate values (26/28/36+ cols, long values);
 *  - heartbeat cols sized from measured pre width/ch;
 *  - scrolled-navigation programmatic scroll reset never cancels Decrypt,
 *    while a real user scroll during active reveal still clears it.
 * Run: node tests/js/admin_ui_r2_live_fix_03_test.js
 * Expected marker: ADMIN-UI-R2-LIVE-FIX-03-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const APP_CSS = read('web/static/app.css');
const APP = read('web/app.js');
const SCENE = read('web/static/neural/neural-scene.js');
const ASCII_BUNDLE = read('web/static/neural/vendor/ascii-rest.js');
const ASCII_JS = read('web/static/neural/neural-ascii.js');
const PB_SRC = read('web/static/neural/vendor/ascii-rest/src/pieces/progress-bar.ts');

function loadAscii() {
  const ctx = { console };
  ctx.window = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(ASCII_BUNDLE, ctx);
  vm.runInContext(ASCII_JS, ctx);
  return ctx.NeuralASCII;
}

function loadScene() {
  const marker = '  root.NeuralScene = {';
  assert.ok(SCENE.includes(marker));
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
      querySelector() { return null; }, querySelectorAll() { return []; } },
    window: null,
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(SCENE.replace(marker, '  root.__TestScene = Scene;\n' + marker),
    sandbox, { filename: 'neural-scene.js' });
  return { Scene: sandbox.__TestScene, timeouts };
}

// ── Help overflow / 12px floor CSS contracts ──────────────────────────────
{
  const layout = APP_CSS.slice(APP_CSS.indexOf('.help-layout {'),
    APP_CSS.indexOf('.help-toc-list {'));
  assert.ok(/grid-template-columns:\s*minmax\(0,\s*1fr\)/.test(layout),
    'Help mobile grid uses minmax(0,1fr) (no intrinsic track growth)');
  assert.ok(/\.help-toc\s*\{[^}]*min-width:\s*0/.test(APP_CSS),
    'Help TOC grid item can shrink to container width');
  assert.ok(/\.help-content\s*\{[^}]*min-width:\s*0[^}]*max-width:\s*100%/.test(APP_CSS),
    'Help content is constrained and non-overflowing');
  assert.ok(/\.help-toc-link\s*\{[^}]*white-space:\s*normal[^}]*overflow-wrap:\s*anywhere/
    .test(APP_CSS), 'Help TOC titles wrap instead of pushing/clipping the column');
  assert.ok(/\.help-toc-link\s*\{[^}]*flex:\s*0 0 auto/.test(APP_CSS),
    'Help TOC links do not flex-shrink/overlap wrapped multi-line titles');
  assert.ok(!/\.help-toc-link\s*\{[^}]*text-overflow:\s*ellipsis/.test(APP_CSS),
    'Help TOC no longer hides content behind ellipsis');
  assert.ok(/\.info-html\s*\{[^}]*overflow-wrap:\s*anywhere/.test(APP_CSS) &&
    /\.guide-markdown\s*\{[^}]*overflow-wrap:\s*anywhere/.test(APP_CSS),
    'Help HTML/guide long content wraps anywhere');
  assert.ok(/\.info-html blockquote\s*\{[^}]*font-size:\s*max\(12px,\s*\.85em\)/
    .test(APP_CSS), 'Help blockquote enforces >=12px floor (live 11.9px defect)');
  assert.ok(/\.guide-markdown code\s*\{[^}]*font-size:\s*max\(12px,\s*\.85em\)/
    .test(APP_CSS), 'Guide code enforces >=12px floor');
  assert.ok(/\.help-toc-link\.lvl-3\s*\{[^}]*font-size:\s*\.75rem/
    .test(APP_CSS), 'Help TOC level 3 is 12px (.72rem was 11.52px)');
  assert.ok(/\.info-html pre\s*\{[^}]*white-space:\s*pre-wrap/.test(APP_CSS) &&
    /\.info-html table\s*\{[^}]*table-layout:\s*fixed/.test(APP_CSS) &&
    /\.guide-markdown table\s*\{[^}]*table-layout:\s*fixed/.test(APP_CSS),
    'Long code/pre and tables wrap inside Help cards');
  assert.ok(APP_CSS.indexOf('.help-layout { grid-template-columns: 240px minmax(0, 1fr); }') >= 0 &&
    /\.help-toc,\s*html\[data-neural-ui\] \.help-layout > \.help-toc \{\s*position: sticky; top: \.75rem; align-self: start;/.test(APP_CSS),
    'Desktop Help grid and sticky TOC preserved (specificity beats card position:relative)');
}

// ── Narrow ASCII bars: values never truncated at any width ───────────────
{
  const NA = loadAscii();
  const cases = [
    { label: 'Токены', value: 9, text: '45105/500000', width: 26, labelWidth: 6 },
    { label: 'Фон', value: 37.5, text: '75/200', width: 26, labelWidth: 6 },
    { label: 'Токены', value: 9, text: '45105/500000', width: 28, labelWidth: 6 },
    { label: 'Токены', value: 9, text: '45105/500000', width: 36, labelWidth: 6 },
    { label: 'Токены', value: 9, text: '45105/500000', width: 20, labelWidth: 6 },
  ];
  for (const c of cases) {
    const out = NA.valuesProgress([{ label: c.label, value: c.value, text: c.text }],
      { width: c.width, labelWidth: c.labelWidth });
    const lines = out.split('\n');
    assert.ok(lines.every((l) => l.length <= c.width),
      `bar lines fit width ${c.width}: ` + lines.map((l) => l.length));
    assert.ok(out.indexOf(c.text) >= 0,
      `full value ${c.text} visible at width ${c.width}`);
    assert.ok(/[█░]/.test(out), 'bar glyphs retained at width ' + c.width);
  }
  // Labels wider than labelWidth must never be sliced: full label + value at
  // product and generic widths (R03-02-LBL `Контекст`/long label).
  const labelCases = [
    { label: 'Контекст', value: 28, text: '28%', width: 38, labelWidth: 6 },
    { label: 'Контекст', value: 28, text: '18240/64000', width: 26, labelWidth: 6 },
    { label: 'Контекст', value: 28, text: '28%', width: 20, labelWidth: 6 },
    { label: 'Очень длинная метка', value: 5, text: '1234567890/9876543210', width: 26, labelWidth: 6 },
    { label: 'Очень длинная метка', value: 5, text: '1234567890/9876543210', width: 38, labelWidth: 10 },
    { label: 'Оченьдлиннаяметкабезпробелов', value: 5, text: '1234567890123/9876543210987', width: 26, labelWidth: 6 },
    { label: 'Заполнение контекста диалога', value: 100, text: '100%', width: 26, labelWidth: 6 },
  ];
  for (const c of labelCases) {
    const out = NA.valuesProgress([{ label: c.label, value: c.value, text: c.text }],
      { width: c.width, labelWidth: c.labelWidth });
    const lines = out.split('\n');
    assert.ok(lines.every((l) => l.length <= c.width),
      `full label lines fit width ${c.width}: ` + lines.map((l) => l.length));
    assert.ok(out.replace(/\s+/g, '').indexOf(c.label.replace(/\s+/g, '')) >= 0,
      `full label "${c.label}" preserved at width ${c.width}`);
    assert.ok(out.replace(/\s+/g, '').indexOf(c.text.replace(/\s+/g, '')) >= 0,
      `full value "${c.text}" preserved at width ${c.width}`);
    assert.ok(!/…/.test(out), 'label is not abbreviated/ellipsized');
  }
  // Longer label + value: every digit remains visible (wrapped/stacked).
  const longVal = '1234567890/9876543210';
  const longOut = NA.valuesProgress([
    { label: 'Очень длинная метка', value: 5, text: longVal }
  ], { width: 26, labelWidth: 6 });
  const longLines = longOut.split('\n');
  assert.ok(longLines.every((l) => l.length <= 26),
    'long value lines fit 26 cols: ' + longLines.map((l) => l.length));
  assert.ok(longOut.replace(/\s+/g, '').indexOf(longVal) >= 0,
    'long value is stacked/wrapped without losing digits');
  assert.ok(longOut.replace(/\s+/g, '').indexOf('Оченьдлиннаяметка') >= 0,
    'long label is stacked/wrapped without losing words');
  assert.ok(PB_SRC.indexOf('rawLabel.slice(0, lw)') < 0 &&
    PB_SRC.indexOf('barCols >= 2') >= 0 &&
    PB_SRC.indexOf('Math.max(8, outCols') < 0 &&
    /\(labelPad \+ styleFn\(p, barCols\) \+ " " \+ pct\)\.slice/.test(PB_SRC) === false,
    'progress-bar formatter preserves full label/value first, no min-8 bar / post-slice');
  assert.ok(APP.indexOf("label: 'Контекст', value: p") >= 0 &&
    APP.indexOf("'Конт.'") < 0,
    'product context progress uses full Контекст label (no width-driven abbreviation)');
  assert.ok(APP.indexOf('if (!isFinite(fit) || fit < 8) fit = 8;') >= 0,
    'measured bar width is not artificially floored above the real container');
}

// ── Heartbeat actual container measurement ───────────────────────────────
{
  assert.ok(APP.indexOf('neuralHbFitPx') >= 0 && APP.indexOf('neuralHbChPx') >= 0 &&
    /document\.querySelector\('\.hb-ascii'\)/.test(APP) &&
    /var fitCols = \(hbPx > 0 && hbCh > 0\)/.test(APP),
    'heartbeat compact cols derive from measured pre width/cell width');
  assert.ok(/var compact = w < 640 \|\| \(w >= 1024 && w < 1432\)/.test(APP),
    'heartbeat compact/full breakpoints preserved');
  const opts = (() => {
    // Extract heartbeatAsciiOpts from app via minimal Vue methods is heavy;
    // verify formula through static + direct function text.
    const block = APP.slice(APP.indexOf('heartbeatAsciiOpts: function ()'),
      APP.indexOf('heartbeatCpuPrevious: function ()'));
    return block;
  })();
  assert.ok(opts.indexOf('var cols = 72;') >= 0 &&
    opts.indexOf('Math.floor((hbPx - 1) / hbCh)') >= 0,
    'full desktop 72-col recipe kept, compact uses real container width');
}

// ── Scrolled route reset vs Decrypt ownership (deterministic) ────────────
{
  const { Scene, timeouts } = loadScene();
  const s = new Scene({});
  s.reduced = false;
  s._mode = () => 'full';
  s.vendor.scrollHost = { scrollTop: 0, scrollHeight: 5000, clientHeight: 640 };
  s.vendor.scrollEngine = { poke() {} };
  s._scrollContextLost = false;
  const cleared = [];
  s._clearRevealItem = (item) => cleared.push(item);
  s._stopRevealWatch = () => {};
  s._hideScrollOverlay = () => {};
  s._showScrollOverlay = () => {};
  let hidden = 0;
  s._hideScrollOverlay = () => { hidden++; };
  const item = { target: {}, seq: 1 };
  s.vendor.revealItems = [item];
  s.vendor.revealPending = [{ cancelled: false }];
  s._transitionOwner = 'decrypt';

  // 1) Programmatic route reset event arrives after the new reveal started:
  //    must not clear reveal; matching reset event is consumed/cleared at once.
  s.noteProgrammaticScrollReset(0);
  s.vendor.scrollHost.scrollTop = 0;
  s._onScroll();
  assert.strictEqual(cleared.length, 0,
    'programmatic route scroll reset does not cancel new route Decrypt');
  assert.strictEqual(s.vendor.revealItems.indexOf(item) >= 0, true,
    'reveal item stays active after programmatic scroll event');
  assert.strictEqual(s.vendor.revealPending[0].cancelled, false,
    'pending reveal not cancelled by programmatic reset');
  assert.ok(hidden >= 1, 'frontier stays hidden during programmatic reset event');
  const lastResetTimer = timeouts[timeouts.length - 1];
  assert.ok(s._programmaticScrollReset && lastResetTimer && lastResetTimer.ms === 120,
    'matching programmatic event shortens suppression timer to 120ms handoff');
  lastResetTimer.fn();
  assert.strictEqual(s._programmaticScrollReset, null,
    'shortened handoff timer clears programmatic reset flag');

  // 2) A real 1px user scroll during active reveal after a programmatic reset
  //    is not absorbed by loose tolerance; it synchronously clears Decrypt.
  s.noteProgrammaticScrollReset(0);
  s.vendor.scrollHost.scrollTop = 1;
  s._onScroll();
  assert.strictEqual(cleared.length, 1,
    '1px user scroll during active reveal synchronously clears Decrypt');
  assert.strictEqual(cleared[0], item);
  assert.strictEqual(s._programmaticScrollReset, null,
    'user scroll mismatch clears pending programmatic reset suppression');

  // 3) Programmatic reset observed before reveal, then user scroll before/after:
  //    first event suppressed/shortened, user event clears.
  cleared.length = 0;
  s.vendor.revealItems = [item];
  s.vendor.revealPending = [{ cancelled: false }];
  s._transitionOwner = 'decrypt';
  s.noteProgrammaticScrollReset(0);
  s.vendor.scrollHost.scrollTop = 0;
  s._onScroll();
  assert.strictEqual(cleared.length, 0, 'pre-reveal reset event suppressed');
  assert.ok(s._programmaticScrollReset !== null,
    'short handoff flag stays for possible same-frame reset event');
  s.vendor.scrollHost.scrollTop = 90;
  s._onScroll();
  assert.strictEqual(cleared.length, 1, 'subsequent user scroll clears Decrypt');
  assert.strictEqual(s._programmaticScrollReset, null,
    'user scroll clears short handoff flag');

  // 4) Programmatic route restore to a non-zero saved scroll is also not a
  //    user scroll cancellation; moving away from it is.
  cleared.length = 0;
  s.vendor.revealItems = [item];
  s.vendor.revealPending = [{ cancelled: false }];
  s._transitionOwner = 'decrypt';
  s.noteProgrammaticScrollReset(500);
  s.vendor.scrollHost.scrollTop = 500;
  s._onScroll();
  assert.strictEqual(cleared.length, 0, 'programmatic route restore suppressed');
  assert.ok(s._programmaticScrollReset !== null,
    'restore matching event shortens handoff timer');
  s.vendor.scrollHost.scrollTop = 430;
  s._onScroll();
  assert.strictEqual(cleared.length, 1, 'user scroll after restore clears Decrypt');

  // Router/coordinator wiring and move-listener guard.
  assert.ok(APP.indexOf('function _noteProgrammaticScrollReset') >= 0 &&
    APP.indexOf('_noteProgrammaticScrollReset(0);') >= 0 &&
    APP.indexOf('_noteProgrammaticScrollReset(top);') >= 0,
    'setTab reset and route scroll restore notify existing Scene coordinator');
  assert.ok(SCENE.indexOf('Scene.prototype.noteProgrammaticScrollReset = function') >= 0 &&
    /var moveListener2 = function \(ev\) \{[\s\S]{0,260}_programmaticScrollResetMatches\(\)\) \{/.test(SCENE) &&
    SCENE.indexOf('_shortenProgrammaticScrollReset') >= 0,
    'Scene coordinates programmatic reset with both scroll ownership paths');
  assert.ok(/<= 0\.5/.test(SCENE.slice(SCENE.indexOf('_programmaticScrollResetMatches = function'),
    SCENE.indexOf('Scene.prototype._onScroll'))),
    'programmatic reset tolerance is exact-target (1px user scroll not absorbed)');
  const onScrollBlock = SCENE.slice(SCENE.indexOf('Scene.prototype._onScroll = function'),
    SCENE.indexOf('Scene.prototype._routeEpoch'));
  assert.ok(onScrollBlock.indexOf('if (this._programmaticScrollResetMatches())') >= 0 &&
    onScrollBlock.indexOf('if (this._programmaticScrollResetMatches())') <
      onScrollBlock.indexOf('staleReveals'),
    'programmatic reset check precedes Decrypt ownership clear in _onScroll');
  assert.ok(/dispose = function \(\) \{[\s\S]{0,700}_clearProgrammaticScrollReset\(\);/.test(SCENE),
    'dispose clears pending programmatic scroll reset timer/flag');
}

console.log('ADMIN-UI-R2-LIVE-FIX-03-OK');
