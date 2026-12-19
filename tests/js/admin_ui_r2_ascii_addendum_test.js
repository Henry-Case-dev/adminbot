'use strict';
/* ADMINBOT-UI-R2-ASCII-WIDGETS-ADDENDUM (20.12.2026) contracts.
 * Run: node tests/js/admin_ui_r2_ascii_addendum_test.js
 * Expected: ADMIN-UI-R2-ASCII-ADDENDUM-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const INDEX = fs.readFileSync(path.join(ROOT, 'web/index.html'), 'utf8');
const APP = fs.readFileSync(path.join(ROOT, 'web/app.js'), 'utf8');
const CSS = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural.css'), 'utf8');
const ASCII_JS = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-ascii.js'), 'utf8');
const CONSOLE_JS = fs.readFileSync(path.join(ROOT, 'web/static/neural/neural-console.js'), 'utf8');
const BOOT_GHOST = fs.readFileSync(path.join(ROOT, 'web/static/boot-ghost.js'), 'utf8');
const WATCHDOG = fs.readFileSync(path.join(ROOT, 'web/static/boot-watchdog.js'), 'utf8');
const PROV = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/ascii-rest/PROVENANCE.md'), 'utf8');
const INVENTORY = fs.readFileSync(path.join(ROOT, 'plans/features/admin-ui-r2-corrective-02/evidence/ASCII_INVENTORY.md'), 'utf8');
const BUNDLE = fs.readFileSync(path.join(ROOT, 'web/static/neural/vendor/ascii-rest.js'), 'utf8');

function loadAscii() {
  const ctx = { console };
  ctx.window = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(BUNDLE, ctx);
  return ctx.AsciiRest;
}
function loadGhost() {
  const g = require(path.join(ROOT, 'web/static/boot-ghost.js'));
  return g;
}

// ── ASCII-01/02: real heartbeat via original ascii.rest renderer ──────────
assert.ok(INDEX.indexOf('recipe="heartbeat"') >= 0 &&
  INDEX.indexOf('data-status-seg="heartbeat"') >= 0 &&
  INDEX.indexOf('heartbeatAsciiOpts') >= 0,
  'ASCII-01 heartbeat mounted inside existing status segment');
assert.ok(/hb-wrap--ascii/.test(INDEX) && /hb-tip/.test(INDEX) &&
  INDEX.indexOf('heartbeatTip.cpu') >= 0 && INDEX.indexOf('heartbeatTip.disk') >= 0 &&
  INDEX.indexOf('heartbeatAria') >= 0,
  'ASCII-01/03 diagnostics tooltip, reason and accessibility preserved');
assert.ok(!/class="hb-canvas"/.test(INDEX) && !/class="ekg-trace"/.test(INDEX) &&
  !/polyline class="ekg/.test(INDEX),
  'ASCII-01 superseded simple line/SVG heartbeat removed');
assert.ok(ASCII_JS.indexOf("'heartbeat'") >= 0 && PROV.indexOf('heartbeat.ts') >= 0);
assert.ok(APP.indexOf("heartbeatAsciiOpts: function ()") >= 0 &&
  APP.indexOf("this.hbSeries = arr") >= 0 &&
  APP.indexOf("label: 'CPU'") >= 0 && APP.indexOf("unit: '%'") >= 0,
  'ASCII-02 heartbeat uses bounded real CPU series and same unit/number');
assert.ok(!/bpm\s*[:=]/i.test(APP), 'ASCII-02 no fake BPM in product');
assert.ok(!/_hbEcg: function \(u\) \{[\s\S]{0,300}Math\.exp/.test(APP),
  'ASCII-02 synthetic PQRST generator not active');
assert.ok(/hbSeries: \[\]/.test(APP) && /arr\.length > 120/.test(APP),
  'ASCII-02 bounded real sample window');

// Real renderer behavior via original piece VM
{
  const R = loadAscii();
  const hb = R.pieces.heartbeat;
  assert.ok(hb && typeof hb.default === 'function' && hb.meta.cols === 72 &&
    hb.meta.rows === 15 && hb.meta.fps === 25,
    'ASCII-01 original heartbeat meta 72x15 @25fps');
  const built = hb.default({ series: [0.2, 0.3, null, 0.5, 0.61], value: 61,
    label: 'CPU', unit: '%', state: 'healthy' });
  const f0 = built(0.2), f1 = built(0.6);
  assert.strictEqual(f0.split('\n').length, 15, 'ASCII-01 heartbeat keeps 15 rows');
  assert.ok(f0.indexOf('│') >= 0 && f0.indexOf('·') >= 0,
    'ASCII-01 separator and dotted grid visible');
  assert.notStrictEqual(f0, f1, 'ASCII-01 frame motion/sweep changes over time');
  assert.ok(/█/.test(f0), 'ASCII-01 block digits/heart rendered');
  assert.ok(f0.indexOf('CPU') >= 0 && f0.indexOf('%') >= 0,
    'ASCII-02 metric label/unit visible');
  const noData = hb.default({ series: [], value: null, state: 'unknown' })(0.5);
  assert.ok(noData.indexOf('—') >= 0, 'ASCII-03 no data shows dash');
  const compact = hb.default({ series: [0.2, 0.5], value: 50, compact: true, cols: 36,
    state: 'healthy' })(0.3);
  assert.strictEqual(compact.split('\n')[0].length, 36,
    'ASCII-08 compact variant fits narrow container');
  assert.ok(compact.indexOf('─') >= 0 && compact.indexOf('█') >= 0,
    'ASCII-08 compact preserves grid/separator/digits/heart layout');
  // Heart pulse stops for unknown/disabled state.
  const unknownA = hb.default({ series: [0.2], value: 20, state: 'unknown' })(0.05);
  const unknownB = hb.default({ series: [0.2], value: 20, state: 'unknown' })(0.9);
  const heartRows = (s) => s.split('\n').slice(10, 13).join('\n');
  assert.strictEqual(heartRows(unknownA), heartRows(unknownB),
    'ASCII-03 unknown state holds rest heart (no cheerful pulse)');
}

// ── ASCII-04..06: boot ghost only on splash, lifecycle, error/retry ──────
assert.ok(INDEX.indexOf('boot-splash__ghost') >= 0 &&
  INDEX.indexOf('data-boot-ghost') >= 0 &&
  INDEX.indexOf('boot-splash__ascii') < 0 &&
  INDEX.indexOf('boot-splash__card') < 0 &&
  INDEX.indexOf('boot-splash__text') < 0,
  'ASCII-04 normal splash shows only ghost (no bar/card/demo text)');
assert.ok(/body\.app-ready \.boot-splash \{ display: none !important; \}/.test(INDEX),
  'ASCII-05 splash hides immediately on app-ready without min duration');
assert.ok(INDEX.indexOf('boot-ghost.js?v=__APP_VERSION__') >= 0 &&
  INDEX.indexOf('boot-ghost.js') < INDEX.indexOf('vue.global.prod.min.js'),
  'ASCII-04/11 tiny local boot ghost loads before deferred Vue critical path');
assert.ok(BOOT_GHOST.indexOf('not-found') >= 0 && BOOT_GHOST.indexOf('bas3line') >= 0 &&
  BOOT_GHOST.indexOf('MIT') >= 0,
  'ASCII-11 boot ghost extracted from original not-found with MIT attribution');
assert.ok(BOOT_GHOST.indexOf('requestAnimationFrame') >= 0 &&
  BOOT_GHOST.indexOf('adminbot-app-ready') >= 0 &&
  BOOT_GHOST.indexOf('visibilitychange') >= 0 &&
  BOOT_GHOST.indexOf('prefers-reduced-motion') >= 0 &&
  BOOT_GHOST.indexOf('cancelAnimationFrame') >= 0,
  'ASCII-04/06/09 ghost loop pauses hidden, stops on ready/error, reduced static');
assert.ok(BOOT_GHOST.indexOf("'404'") < 0 && BOOT_GHOST.indexOf('page not found') < 0,
  'ASCII-04 ghost loader omits 404 digits/title/message');
assert.ok(WATCHDOG.indexOf('adminbot-boot-error') >= 0 &&
  WATCHDOG.indexOf('adminbot-app-ready') >= 0 &&
  WATCHDOG.indexOf('Повторить') >= 0 &&
  /location\.reload/.test(WATCHDOG),
  'ASCII-06 watchdog error/retry + late success splash cleanup');
assert.ok(APP.indexOf("_markAppReady") >= 0 &&
  APP.indexOf("adminbot-app-ready") >= 0 &&
  INDEX.indexOf('v-cloak') >= 0 && INDEX.indexOf('inert') >= 0,
  'ASCII-04/06 boot guards/auth/ready lifecycle unchanged');
// Emitted static ghost fallback + motion variants
{
  const G = loadGhost();
  assert.strictEqual(G.COLS, 60);
  const a = G.frame(0), b = G.frame(2.25), c = G.frame(4.5);
  assert.notStrictEqual(a, b, 'ASCII-04 ghost moves horizontally across frames');
  assert.notStrictEqual(b, c, 'ASCII-04 ghost trajectory has distinct phases');
  assert.ok(INDEX.indexOf(G.frame(0).split('\n')[0].trim() ||
    '&gt;') >= 0 || INDEX.indexOf('&#') >= 0 || INDEX.indexOf('█') >= 0,
    'ASCII-04 static fallback ghost frame is present in HTML');
  assert.strictEqual(a.split('\n')[0].length, 60,
    'ASCII-04 ghost retains 60-column grid scale');
}

// ── ASCII-07/11/12: other recipes + real data + inventory ────────────────
for (const r of ['spinners', 'skeleton', 'progress-bar', 'digital-clock', 'gauge',
  'sparkline', 'scramble', 'not-found', 'uptime-bar']) {
  assert.ok(INDEX.indexOf('recipe="' + r + '"') >= 0 ||
    (r === 'progress-bar' && APP.indexOf('valuesProgress') >= 0) ||
    (r === 'sparkline' && APP.indexOf('NeuralASCII.sparkline') >= 0) ||
    (r === 'gauge' && /'gauge'/.test(ASCII_JS) && BUNDLE.indexOf('name: "gauge"') >= 0),
    'ASCII-07 real surface exists for ' + r);
  assert.ok(INVENTORY.indexOf('| ' + r + ' |') >= 0,
    'ASCII-11 inventory lists ' + r);
}
assert.ok(CONSOLE_JS.indexOf('window.NeuralASCII.mount') >= 0 &&
  CONSOLE_JS.indexOf('addAnimation') < 0 &&
  ASCII_JS.indexOf('function addAnimation') >= 0 &&
  ASCII_JS.indexOf('animIo = new IntersectionObserver') >= 0 &&
  ASCII_JS.indexOf('visibilitychange') >= 0 &&
  ASCII_JS.indexOf('prefers-reduced-motion: reduce') >= 0,
  'ASCII-09 shared coordinator handles all ASCII animations/lifecycle');
assert.ok(ASCII_JS.indexOf('animRaf = requestAnimationFrame(animTick)') >= 0 &&
  ASCII_JS.indexOf('frameMs = 1000 / a.fps') >= 0 &&
  ASCII_JS.indexOf('a.t += elapsedMs / 1000') >= 0 &&
  ASCII_JS.indexOf('steps > 1 ? frameMs / 1000 : dt / 1000') < 0,
  'ASCII-09 one RAF with real elapsed timebase and per-piece fps');
assert.ok(INDEX.indexOf('recipe="uptime-bar"') >= 0 &&
  APP.indexOf('statusUptimeBuckets') >= 0 &&
  APP.indexOf('u.buckets') >= 0 && APP.indexOf('this.statusData.uptime') >= 0,
  'ASCII-07 uptime-bar uses real /api/status uptime buckets');
assert.ok(ASCII_JS.indexOf("'uptime-bar'") >= 0 &&
  BUNDLE.indexOf('bucketState') >= 0,
  'ASCII-11 uptime-bar original piece registered/bundled');
{
  const R = loadAscii();
  const ub = R.pieces['uptime-bar'];
  assert.ok(ub && typeof ub.default === 'function');
  const real = ub.default({ buckets: [
    { ts: '2026-12-20T10:00:00Z', status: 'up' },
    { ts: '2026-12-20T10:05:00Z', status: 'down' },
    { ts: '2026-12-20T10:10:00Z', status: 'up' }
  ], label: 'Бот' })(0);
  assert.ok(real.indexOf('66.7%') >= 0 && real.indexOf('▌') >= 0 && real.indexOf('▁') >= 0,
    'ASCII-07 uptime percentage/bars derived from real buckets');
  assert.ok(!/all systems operational/i.test(real),
    'ASCII-07 no demo all-systems-operational string');
  const empty = ub.default({ buckets: [] })(0);
  assert.ok(empty.indexOf('—') >= 0 && empty.indexOf('нет истории') >= 0,
    'ASCII-07 no history -> honest dash, no fake history');
  const many = [];
  for (let i = 0; i < 288; i++) many.push({ ts: Date.now() - (288 - i) * 300000,
    status: i % 29 === 0 ? 'down' : 'up' });
  const agg = ub.default({ buckets: many, label: 'Бот', cols: 32 })(0);
  assert.ok(agg.indexOf('96.5%') >= 0 && agg.indexOf('288') >= 0 &&
    agg.indexOf('32') >= 0, 'ASCII-07 aggregates all 288 buckets honestly into 32 cols');
  assert.ok(agg.indexOf('60 из 60') < 0, 'ASCII-07 no silent 60-of-60 relabeling');
  const gaps = many.map((b, i) => i < 40 ? { ts: b.ts, status: null } : b);
  const gapTxt = ub.default({ buckets: gaps, label: 'Бот', cols: 32 })(0);
  assert.ok(gapTxt.indexOf('неизвестно: 40') >= 0 || gapTxt.indexOf('неизв. 40') >= 0,
    'ASCII-07 unknown buckets counted explicitly, not zero');
  assert.ok(gapTxt.indexOf('без данных: 0') < 0 && gapTxt.indexOf('неизвестно: 0') < 0,
    'ASCII-07 unknown count is not shown as zero');
  // Critical confirmed-unavailable state holds the rest heart (no pulse).
  const hb2 = R.pieces.heartbeat;
  const critA = hb2.default({ series: [0.2], value: 20, state: 'critical' })(0.05);
  const critB = hb2.default({ series: [0.2], value: 20, state: 'critical' })(0.9);
  const heartRows2 = (s) => s.split('\n').slice(10, 13).join('\n');
  assert.strictEqual(heartRows2(critA), heartRows2(critB),
    'ASCII-03 critical/unavailable state holds static heart');
  // All rows fit within cols.
  for (const line of gapTxt.split('\n')) assert.ok(line.length === 32,
    'ASCII-08 responsive width matches requested cols');
}
assert.ok(INVENTORY.indexOf('wave-text') >= 0 &&
  INVENTORY.indexOf('Honest not used') >= 0 &&
  INVENTORY.indexOf('radar') >= 0 && INVENTORY.indexOf('kotlin') >= 0,
  'ASCII-07/11 inventory covers all 12 recipes + uptime-bar honestly');
assert.ok(PROV.indexOf('5f46144f3071fa83353db60fa50902520ae1eabc') >= 0 &&
  PROV.indexOf('MIT') >= 0 &&
  PROV.indexOf('esbuild') >= 0 &&
  PROV.indexOf('heartbeat.ts') >= 0 &&
  PROV.indexOf('uptime-bar.ts') >= 0,
  'ASCII-11 upstream pin/license/build/adaptation provenance');
assert.ok(!/user.*selector|nc-top-quality/.test(INDEX),
  'ASCII-12 no user effect selector re-introduced');
assert.ok(/boot-splash__retry[\s\S]{0,80}min-height:\s*44px/.test(CSS) &&
  /\.nc-ai-loading \.nc-ascii-recipe,[\s\S]{0,400}max-height:\s*none/.test(CSS) &&
  /html\[data-neural-ui\] \.status-uptime \.nc-ascii[\s\S]{0,160}overflow:\s*visible/.test(CSS),
  'ASCII-06/07/08 boot retry 44px, skeleton unclipped, uptime responsive pre');
assert.ok(/hb-ascii/.test(CSS) &&
  /\.hb-wrap--ascii\.hb-warning/.test(CSS) &&
  /\.hb-wrap--ascii\.hb-critical/.test(CSS) &&
  /@media \(max-width: 600px\)/.test(CSS),
  'ASCII-08 heartbeat responsive/state palette CSS');
console.log('ADMIN-UI-R2-ASCII-ADDENDUM-OK');
