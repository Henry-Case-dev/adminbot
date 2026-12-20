'use strict';
/* ADMIN-UI-R2-CORRECTIVE-04 / R04-02 heartbeat contracts.
 * Run: node tests/js/admin_ui_r2_corrective_04_heartbeat_test.js
 * Expected: ADMIN-UI-R2-CORRECTIVE-04-HEARTBEAT-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const INDEX = read('web/index.html');
const APP = read('web/app.js');
const CSS = read('web/static/neural/neural.css');
const ASCII_BUNDLE = read('web/static/neural/vendor/ascii-rest.js');
const HB_SRC = read('web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts');
const HB_ORIG = read('web/static/neural/vendor/ascii-rest/original/heartbeat.ts');
const FONT_PATH = path.join(ROOT, 'web/static/fonts/heartbeat-mono.woff2');

function loadAscii() {
  const ctx = { console };
  ctx.window = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(ASCII_BUNDLE, ctx);
  return ctx.AsciiRest;
}

// ── R04-02: original ascii.rest source/bundle/provenance ─────────────────
assert.ok(HB_ORIG.indexOf('an ECG monitor') >= 0 && HB_ORIG.indexOf('HEARTS') >= 0,
  'original upsteam heartbeat preserved in vendor/original');
assert.ok(HB_SRC.indexOf('t % 1.4') < 0 &&
  HB_SRC.indexOf('pulseFrame') >= 0 &&
  HB_SRC.indexOf('rAt(n)') >= 0 &&
  HB_SRC.indexOf('const H = 3 * W + 31 + Math.floor(t * SPEED)') >= 0 &&
  HB_SRC.indexOf('const activeState =') >= 0 &&
  HB_SRC.indexOf('const W = 46') >= 0 &&
  HB_SRC.indexOf('const SPEED = 25') >= 0,
  'R04-02 real mode reuses generator R-peak timeline (no separate t % 1.4), 25fps/46-col sweep');
assert.ok(fs.existsSync(FONT_PATH) && fs.statSync(FONT_PATH).size > 1000 &&
  fs.statSync(FONT_PATH).size < 65536,
  'R04-02 small self-hosted heartbeat monospace subset present');
assert.ok(fs.existsSync(path.join(ROOT, 'web/static/fonts/LICENSE-dejavu-sans-mono.txt')),
  'R04-02 subset font license preserved');

const R = loadAscii();
const hb = R.pieces.heartbeat;
assert.ok(hb && typeof hb.default === 'function' && hb.meta.cols === 72 &&
  hb.meta.rows === 15 && hb.meta.fps === 25,
  'R04-02 original heartbeat meta 72x15 @25fps');
assert.ok(HB_SRC.indexOf('const totalRows = compact ? topR + 12 : rows') >= 0 &&
  HB_SRC.indexOf('const heartRow = compact ? topR + 8 : 10') >= 0,
  'R04-02 compact topR+8 heart and totalRows cover all three heart rows + bottom margin');

const VALUES = [0, 7, 10, 44, 51, 88, 99, 100, null];
const WIDE_COLS = 72;
const COMPACT_COLS = 32;

function wideFrame(value, t, state) {
  return hb.default({ series: [0.5], value: value, label: 'CPU', unit: '%',
    state: state || 'healthy', compact: false, cols: WIDE_COLS })(t);
}
function compactFrame(value, t, state, cols) {
  return hb.default({ series: [0.5], value: value, label: 'CPU', unit: '%',
    state: state || 'healthy', compact: true, cols: cols || COMPACT_COLS })(t);
}

// ── Wide layout: graph | divider | unified "CPU %"/number/heart group ─────
{
  const lines = wideFrame(51, 2.25).split('\n');
  assert.strictEqual(lines.length, 15, 'wide keeps 15 rows');
  assert.ok(lines.every((l) => l.length === 72), 'wide default 72 columns');
  const panelX = 52; // 1 left margin + 48 plot + 3 separators + 20 panel = 72
  const dividerX = 50;
  assert.strictEqual(lines[2].slice(panelX).trim(), 'CPU %',
    'wide right header is one unified "CPU %" group, not CPU/% at opposite edges');
  for (let r = 1; r <= 13; r++) {
    assert.strictEqual(lines[r][dividerX], '│', 'vertical divider row ' + r);
  }
  assert.strictEqual(lines[0][dividerX], ' ', 'divider has top margin');
  assert.strictEqual(lines[14][dividerX], ' ', 'divider has bottom margin');
  assert.ok(lines.slice(1, 14).some((l) => l.slice(1, 49).indexOf('╭') >= 0) &&
    lines.slice(1, 14).some((l) => l.slice(52).indexOf('█') >= 0),
    'wide plot left and block readout right');
  // Wide columns adapt to measured container width (no fixed 72-col island).
  const wide101 = hb.default({ series: [0.5], value: 51, label: 'CPU', unit: '%',
    state: 'healthy', compact: false, cols: 101 })(2.25).split('\n');
  assert.ok(wide101.every((l) => l.length === 101),
    'wide uses requested available columns');
  const plotW101 = 101 - 1 - 3 - 20;
  assert.strictEqual(wide101[5][1 + plotW101 + 1], '│', 'divider follows plot at 101 cols');
  assert.strictEqual(wide101[2].slice(101 - 20).trim(), 'CPU %',
    'right group remains unified at wider container');
  // The added columns are used by the trace/grid (no empty right island).
  let farInk = false;
  for (let k = 0; k < 80 && !farInk; k++) {
    const f = hb.default({ series: [0.5], value: 51, label: 'CPU', unit: '%',
      state: 'healthy', compact: false, cols: 101 })(k / 25).split('\n');
    if (f.some((l) => /[^ ]/.test(l.slice(70, 1 + plotW101)))) farInk = true;
  }
  assert.ok(farInk, 'wide plot fills expanded measured width (no excess right void)');
}

// ── Compact layout: full-width plot, thin divider, label, number, empty row,
//    max-size heart and bottom margin ───────────────────────────────────────
{
  for (const cols of [31, 32, 42, 54]) {
    const lines = compactFrame(100, 2.25, 'healthy', cols).split('\n');
    assert.strictEqual(lines.length, 28, 'compact totalRows 28 covers heart + margin');
    assert.ok(lines.every((l) => l.length === cols), 'compact lines fit requested cols');
    assert.strictEqual(lines[15], '─'.repeat(cols), 'compact thin divider full width');
    const label = 'CPU %';
    const labelStart = Math.floor((cols - label.length) / 2);
    assert.strictEqual(lines[16].slice(labelStart, labelStart + label.length), label,
      'compact centered "CPU %" label');
    assert.ok(lines[16].slice(0, labelStart).trim() === '' &&
      lines[16].slice(labelStart + label.length).trim() === '',
      'compact label centered');
    assert.ok(/^\s*$/.test(lines[23]), 'compact fully empty row between number and heart');
    assert.ok(/^\s*$/.test(lines[27]), 'compact bottom margin row below all heart rows');
    // Full available width plot: waveform and grid reach both edges over time.
    let edgeL = false, edgeR = false;
    for (let k = 0; k < 100 && !(edgeL && edgeR); k++) {
      const f = compactFrame(51, k / 25, 'healthy', cols).split('\n');
      for (let r = 0; r < 15; r++) {
        if (f[r][0] !== ' ') edgeL = true;
        if (f[r][cols - 1] !== ' ') edgeR = true;
      }
    }
    assert.ok(edgeL && edgeR, 'compact plot uses full available width at ' + cols);
  }
}

// ── All values × phases: no digit/heart collision, exact widths ───────────
function checkFrames(compact, cols, digitTop, digitBottom, heartTop, heartBottom, sepRow, marginRow, panelX, panelW) {
  const seenDigitMasks = {};
  const frames = 0;
  for (const value of VALUES) {
    for (let k = 0; k < 201; k++) { // 8.04s at 25fps > 3 passes in both layouts
      const t = k / 25;
      const out = (compact ? compactFrame(value, t, 'healthy', cols) : wideFrame(value, t)).split('\n');
      assert.strictEqual(out.length, compact ? 28 : 15);
      assert.ok(out.every((l) => l.length === cols),
        'output width matches cols for value ' + value + ' t=' + t);
      // separator row between digits and heart is fully empty in the panel
      if (compact) {
        assert.ok(/^\s*$/.test(out[sepRow]),
          'compact empty row is fully blank value=' + value + ' t=' + t);
        assert.ok(/^\s*$/.test(out[marginRow]),
          'compact bottom margin blank value=' + value + ' t=' + t);
      } else {
        assert.ok(/^\s*$/.test(out[sepRow].slice(panelX, panelX + panelW)),
          'wide panel empty row between digits and heart value=' + value + ' t=' + t);
        assert.ok(/^\s*$/.test(out[marginRow].slice(panelX, panelX + panelW)),
          'wide panel bottom margin blank value=' + value + ' t=' + t);
      }
      let digitInk = 0, heartInk = 0;
      for (let r = 0; r < out.length; r++) {
        const seg = compact ? out[r] : out[r].slice(panelX, panelX + panelW);
        if (r >= digitTop && r <= digitBottom) {
          assert.ok(!/[▄▀│╭╮╰╯─╷┴·]/.test(seg),
            'digit rows contain no heart/wave glyphs value=' + value + ' t=' + t);
          if (/█/.test(seg)) digitInk++;
        }
        if (r >= heartTop && r <= heartBottom) {
          assert.ok(!/[╭╮╰╯─│╷┴·%A-Za-z0-9]/.test(seg),
            'heart rows contain only heart block/space glyphs value=' + value + ' t=' + t);
          if (/[▄▀█]/.test(seg)) heartInk++;
        }
      }
      assert.ok(heartInk >= 2 && heartInk <= 3, 'heart ink rows in reserved 3-row band');
      assert.ok(heartTop - digitBottom >= 2,
        'reserved empty row separates digits and heart');
      if (value === null) {
        assert.ok((compact ? out[digitTop + 2]
          : out[digitTop + 2].slice(panelX, panelX + panelW)).indexOf('—') >= 0,
          'missing value shows honest dash');
      } else {
        assert.ok(digitInk > 0, 'value ' + value + ' has block digits');
        // Capture normalized digit mask for uniqueness check.
        const mask = [];
        for (let r = digitTop; r <= digitBottom; r++) {
          const seg = compact ? out[r] : out[r].slice(panelX, panelX + panelW);
          mask.push(seg.replace(/ /g, '.'));
        }
        const key = value + '|' + mask.join('/');
        seenDigitMasks[value] = mask.join('\n');
      }
      // no value block bleeds outside panel (compact row width already checked;
      // wide panel content must stay inside its columns)
      if (!compact) {
        const left = out.map((l) => l.slice(0, panelX)).join('\n');
        assert.ok(!/[▄▀]/.test(left), 'wide digits/heart never bleed into plot/divider');
      }
    }
  }
  const distinct = new Set(Object.values(seenDigitMasks));
  assert.strictEqual(distinct.size, Object.keys(seenDigitMasks).length,
    'each CPU value renders a distinct block-digit mask');
  return true;
}
// wide: panelX=52,panelW=20, digits rows 4..8, sep 9, heart 10..12, margin 13/14
checkFrames(false, 72, 4, 8, 10, 12, 9, 14, 52, 20);
// compact: cols32, panel full row, digits 18..22, sep 23, heart 24..26, margin27
checkFrames(true, 32, 18, 22, 24, 26, 23, 27, 0, 32);

// ── Trace connectivity: peaks/steps connected except moving scan gap ──────
{
  const CONN = {
    '─': { L: 1, R: 1 }, '│': { U: 1, D: 1 },
    '╭': { R: 1, D: 1 }, '╮': { L: 1, D: 1 },
    '╰': { U: 1, R: 1 }, '╯': { U: 1, L: 1 },
    '╷': { D: 1 }, '┴': { U: 1, L: 1, R: 1 },
  };
  for (const cfg of [
    { compact: false, cols: 72, plotX0: 1, plotW: 48 },
    { compact: true, cols: 32, plotX0: 0, plotW: 32 },
    { compact: true, cols: 42, plotX0: 0, plotW: 42 },
  ]) {
    let peaks = 0, breaks = 0, emptyNonGap = 0;
    for (let k = 0; k < 101; k++) {
      const t = k / 25;
      const out = (cfg.compact ? compactFrame(51, t, 'healthy', cfg.cols)
        : wideFrame(51, t)).split('\n');
      const head = Math.floor((((t * 25) % cfg.plotW) + cfg.plotW) % cfg.plotW);
      const isGap = (c) => {
        const a = (c - head + cfg.plotW) % cfg.plotW;
        return a > 0 && a <= 4;
      };
      for (let c = 0; c < cfg.plotW; c++) {
        if (!isGap(c)) {
          let ink = false;
          for (let r = 0; r < 15; r++) {
            if (CONN[out[r][cfg.plotX0 + c]]) { ink = true; break; }
          }
          if (!ink) emptyNonGap++;
        }
        if (c < cfg.plotW - 1 && !isGap(c) && !isGap(c + 1)) {
          let linked = false;
          for (let r = 0; r < 15; r++) {
            const L = CONN[out[r][cfg.plotX0 + c]] || {};
            const R = CONN[out[r][cfg.plotX0 + c + 1]] || {};
            if (L.R && R.L) { linked = true; break; }
          }
          if (!linked) breaks++;
        }
      }
      // Every R peak top must connect down into its vertical stroke and to
      // the QRS chain below via ┴ (except the single moving scan gap).
      for (let r = 3; r < 15; r++) {
        for (let c = 0; c < cfg.plotW; c++) {
          if (out[r][cfg.plotX0 + c] === '╷') {
            peaks++;
            const down = r + 1 < 15 && (CONN[out[r + 1][cfg.plotX0 + c]] || {}).U;
            const bottom = out[11][cfg.plotX0 + c] === '┴';
            if (!down || !bottom || isGap(c)) breaks++;
          }
        }
      }
    }
    assert.strictEqual(breaks, 0,
      'trace/peaks connected across phases (only moving scan gap excluded) ' +
      (cfg.compact ? 'compact' : 'wide') + ' cols=' + cfg.cols);
    assert.strictEqual(emptyNonGap, 0, 'every non-gap plot column carries trace ink');
    assert.ok(peaks > 10, 'peaks rendered across sampled phases');
  }
}

// ── Heart pulse synced to generator R peak at trace write control point ───
{
  const maxFrame = (line, heartRow) => {
    const third = line[heartRow + 2] || '';
    return (third.match(/[▀█]/g) || []).length >= 3;
  };
  for (const cfg of [
    { compact: false, cols: 72, plotX0: 1, plotW: 48, heartRow: 10 },
    { compact: true, cols: 32, plotX0: 0, plotW: 32, heartRow: 24 },
  ]) {
    let starts = [], maxFrames = 0, peakStarts = 0;
    let prevMax = false;
    for (let k = 0; k < 301; k++) { // 12s at 25fps, offset to avoid float floor skips
      const t = (k + 0.5) / 25;
      const lines = (cfg.compact ? compactFrame(51, t, 'healthy', cfg.cols)
        : wideFrame(51, t)).split('\n');
      const isMax = maxFrame(lines, cfg.heartRow);
      if (k === 0) { prevMax = isMax; continue; }
      if (isMax) {
        maxFrames++;
        const head = Math.floor((((t * 25) % cfg.plotW) + cfg.plotW) % cfg.plotW);
        const headPeak = lines[3][cfg.plotX0 + head] === '╷';
        if (!prevMax) {
          starts.push(t);
          if (headPeak) peakStarts++;
          else console.log('miss onset', cfg.compact, k, t, head, JSON.stringify(lines[3]));
        }
      }
      prevMax = isMax;
    }
    assert.ok(maxFrames >= 30 && starts.length >= 12,
      'heart pulses regularly on generator beats (' + (cfg.compact ? 'compact' : 'wide') + ')');
    assert.strictEqual(peakStarts, starts.length,
      'every heart max-frame onset coincides with R peak at the sweep control point');
    const intervals = [];
    for (let i = 1; i < starts.length; i++) intervals.push(starts[i] - starts[i - 1]);
    const avg = intervals.reduce((a, b) => a + b, 0) / intervals.length;
    assert.ok(avg > 0.65 && avg < 1.05,
      'heart period follows generator ~72bpm (~0.83s), not old t % 1.4s: ' + avg);
    assert.ok(intervals.every((x) => x < 1.2),
      'no 1.4s synthetic heart cycle');
    // Warning state also pulses; loss/critical/disabled stop healthy pulse.
    const warnA = compactFrame(88, 1.0, 'warning', cfg.cols);
    const warnB = compactFrame(88, 1.2, 'warning', cfg.cols);
    assert.notStrictEqual(warnA, warnB, 'warning still animates pulse');
  }
  // Update value at same phase does not jump trace/heart; layouts share phase.
  for (const t of [1.0, 2.25, 4.7]) {
    const a = wideFrame(51, t).split('\n');
    const b = wideFrame(99, t).split('\n');
    assert.strictEqual(a.slice(0, 4).join('\n'), b.slice(0, 4).join('\n'),
      'number update does not reset trace/phase (plot rows)');
    assert.strictEqual(a.slice(9).join('\n'), b.slice(9).join('\n'),
      'number update does not reset heart/phase (heart/margin rows)');
    const ca = compactFrame(51, t, 'healthy', 32).split('\n');
    const cb = compactFrame(99, t, 'healthy', 32).split('\n');
    assert.strictEqual(ca.slice(0, 18).join('\n'), cb.slice(0, 18).join('\n'),
      'compact number update keeps plot/label phase');
    assert.strictEqual(ca.slice(23).join('\n'), cb.slice(23).join('\n'),
      'compact number update keeps heart/phase');
    const wa = wideFrame(51, t).split('\n');
    const cc = compactFrame(51, t, 'healthy', 32).split('\n');
    assert.strictEqual(
      wa.slice(10, 13).map((l) => l.slice(52, 72)).join('\n').replace(/\s/g, ''),
      cc.slice(24, 27).join('\n').replace(/\s/g, ''),
      'heart pulse phase is layout-independent and survives resize/compact switch');
  }
}

// ── State semantics in renderer ──────────────────────────────────────────
{
  for (const st of ['unknown', 'disabled', 'critical', 'missing', 'offline', 'unavailable']) {
    const a = wideFrame(88, 0.2, st).split('\n');
    const b = wideFrame(88, 0.9, st).split('\n');
    const plotA = a.slice(0, 15).map((l) => l.slice(0, 49)).join('\n');
    assert.ok(!/[─│╭╮╰╯╷┴]/.test(plotA), st + ' draws no healthy waveform');
    assert.ok(plotA.indexOf('·') >= 0, st + ' keeps static dotted grid');
    assert.deepStrictEqual(a.slice(10, 13), b.slice(10, 13),
      st + ' holds static rest heart (no healthy pulse)');
    assert.ok(a[2].indexOf('CPU %') >= 0, st + ' keeps metric label');
  }
  const zeroFrame = wideFrame(0, 1.0).split('\n');
  assert.ok(zeroFrame.slice(4, 9).join('').indexOf('█') >= 0,
    'zero value renders real block digit 0, not dash');
  assert.ok(!zeroFrame.slice(4, 9).join('').includes('—'),
    'zero value is not treated as missing');
  const missing = wideFrame(null, 1.0).split('\n');
  assert.ok(missing.join('\n').indexOf('—') >= 0, 'null shows dash');
}

// ── App real functions: measured layout, sample=Server CPU, states/tip ───
let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
global.window = {
  location: { hash: '' }, addEventListener() {}, Telegram: null,
  matchMedia: () => ({ matches: false }),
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

require(path.join(ROOT, 'web', 'app.js'));
assert(captured, 'Vue.createApp должен быть вызван');
const methods = captured.methods;
const computed = captured.computed;

{
  const opts = computed.heartbeatAsciiOpts;
  const cfg = (extra) => Object.assign({
    hbSeries: [{ ts: 1, v: 51.1 }], hbState: 'healthy', viewportWidth: 1440
  }, extra || {});
  let o = opts.call(cfg({ neuralHbFitPx: 733, neuralHbChPx: 7.234 }));
  assert.strictEqual(o.compact, false, 'measured 733px => wide');
  assert.strictEqual(o.cols, Math.floor((733 - 1) / 7.234), 'wide cols match measured width/cell');
  assert.strictEqual(o.value, 51.1, 'big number uses real CPU sample');
  assert.strictEqual(o.label, 'CPU'); assert.strictEqual(o.unit, '%');
  o = opts.call(cfg({ neuralHbFitPx: 308, neuralHbChPx: 7.234 }));
  assert.strictEqual(o.compact, true, 'measured 308px => compact');
  assert.strictEqual(o.cols, Math.floor((308 - 1) / 7.234), '390 compact full cols');
  o = opts.call(cfg({ neuralHbFitPx: 238, neuralHbChPx: 7.234 }));
  assert.strictEqual(o.compact, true); assert.strictEqual(o.cols, Math.floor((238 - 1) / 7.234));
  o = opts.call(cfg({ neuralHbFitPx: 397, neuralHbChPx: 7.234 }));
  assert.strictEqual(o.compact, true, '1024 3-col health uses compact');
  o = opts.call(cfg({ neuralHbFitPx: 477, neuralHbChPx: 7.234 }));
  assert.strictEqual(o.compact, true, '1366 3-col health uses compact');
  o = opts.call(cfg({ neuralHbFitPx: 527, neuralHbChPx: 7.234 }));
  assert.strictEqual(o.compact, false, '72-col measured width switches to wide');
  // transition exactly at 72-cell boundary
  const ch = 7.234;
  o = opts.call(cfg({ neuralHbFitPx: Math.round(71 * ch) + 1, neuralHbChPx: ch }));
  assert.strictEqual(o.compact, true, '71 cols => compact');
  o = opts.call(cfg({ neuralHbFitPx: Math.round(72 * ch) + 2, neuralHbChPx: ch }));
  assert.strictEqual(o.compact, false, '72 cols => wide');
  // pre-measure fallback still preserves viewport behavior
  o = opts.call({ hbSeries: [], hbState: 'unknown', viewportWidth: 390 });
  assert.strictEqual(o.compact, true); assert.strictEqual(o.value, null);
  o = opts.call({ hbSeries: [], hbState: 'unknown', viewportWidth: 1440 });
  assert.strictEqual(o.compact, false); assert.strictEqual(o.value, null);
  o = opts.call({ hbSeries: [{ ts: 1, v: 0 }], hbState: 'healthy',
    viewportWidth: 390, neuralHbFitPx: 238, neuralHbChPx: ch });
  assert.strictEqual(o.value, 0, 'zero CPU sample survives as value 0');
  o = opts.call({ hbSeries: [{ ts: 1, v: 51.1 }, { ts: 2, v: null }],
    hbState: 'unknown', viewportWidth: 390, neuralHbFitPx: 238, neuralHbChPx: ch });
  assert.strictEqual(o.value, null, 'missing latest sample => dash, not old value');
}

{
  const tip = computed.heartbeatTip.call({
    statusData: {
      server: { cpu_percent: 51.1, memory: { percent: 61 }, disk: { percent: 51 } },
      bot: { state: 'polling' },
      uptime: { generated_at: '2026-12-20T05:37:12.000Z' },
    },
    hbEma: 0.611, hbReason: 'нагрузка в норме 61%',
  });
  assert.strictEqual(tip.cpu, '51.1%', 'tooltip keeps exact CPU value like Server');
  assert.strictEqual(tip.mem, '61%'); assert.strictEqual(tip.disk, '51%');
  assert.strictEqual(tip.load, '61%', 'tooltip explains smoothed combined load');
  assert.notStrictEqual(tip.updated, '—');
  assert.ok(/\d{1,2}:\d{2}/.test(tip.updated), 'tooltip includes exact observation time');
  const aria = computed.heartbeatAria.call({ heartbeat: { label: 'норма' },
    hbReason: 'нагрузка в норме 61%' });
  assert.ok(aria.indexOf('норма') >= 0 && aria.indexOf('нагрузка в норме') >= 0);
  assert.ok(/декоратив/i.test(aria), 'aria notes decorative ECG');
}

{
  const hs = methods.heartbeatSample;
  const now = new Date().toISOString();
  const base = {
    bot: { state: 'polling' },
    uptime: { generated_at: now },
    server: { cpu_percent: 0, cpu_count: 1, loadavg: [3, 3, 3],
      memory: { percent: 10 }, disk: { percent: 5 } },
  };
  let s = hs.call({ statusData: base });
  assert.strictEqual(s.cpu, 0, 'CPU 0 is a real zero (no loadavg substitution)');
  assert.strictEqual(s.missing, false);
  s = hs.call({ statusData: Object.assign({}, base, {
    server: { cpu_percent: 51.1, memory: { percent: 61 }, disk: { percent: 51 } }
  }) });
  assert.ok(Math.abs(s.cpu - 0.511) < 1e-9, 'CPU fraction from server sample');
  s = hs.call({ statusData: Object.assign({}, base, {
    server: { cpu_percent: null, cpu_count: 1, loadavg: [3, 3, 3],
      memory: { percent: 20 }, disk: { percent: 10 } }
  }) });
  assert.strictEqual(s.cpu, null, 'missing cpu is null, not Number(null)=0/loadavg');
  s = hs.call({ statusData: { bot: { state: 'polling' }, uptime: { generated_at: now },
    server: { memory: { percent: 20 }, disk: { percent: 10 } } } });
  assert.strictEqual(s.cpu, null);
  s = hs.call({ statusData: { bot: { state: 'polling' },
    uptime: { generated_at: new Date(Date.now() - 300000).toISOString() },
    server: { cpu_percent: 10, memory: { percent: 10 }, disk: { percent: 10 } } } });
  assert.strictEqual(s.stale, true); assert.strictEqual(s.reason, 'телеметрия устарела');
  s = hs.call({ statusData: { bot: { state: 'polling' },
    server: { cpu_percent: 10, memory: { percent: 10 }, disk: { percent: 10 } } } });
  assert.strictEqual(s.stale, true); assert.strictEqual(s.reason, 'нет отметки времени');
  s = hs.call({ statusData: { bot: { state: 'polling' }, uptime: { generated_at: now },
    server: { cpu_percent: 10, memory: { percent: 10 }, disk: { percent: 10 } }, stale: true } });
  assert.strictEqual(s.stale, true); assert.strictEqual(s.reason, 'телеметрия устарела');
  s = hs.call({ statusData: { bot: { state: 'polling' }, uptime: { generated_at: now } } });
  assert.strictEqual(s.missing, true); assert.strictEqual(s.reason, 'нет данных телеметрии');
  s = hs.call({ statusData: { uptime: { generated_at: now }, server: base.server } });
  assert.strictEqual(s.missing, true); assert.strictEqual(s.reason, 'нет состояния бота');
  s = hs.call({ statusData: { bot: { state: 'polling' }, uptime: { generated_at: now },
    server: { memory: null, disk: null } } });
  assert.strictEqual(s.missing, true); assert.strictEqual(s.reason, 'метрик нет');
}

{
  const tr = methods._heartbeatTransition;
  const healthy = tr({ cpu: 0.51, mem: 0.61, disk: 0.51, botOk: true },
    { state: 'unknown', ema: null });
  assert.strictEqual(healthy.state, 'healthy');
  assert.ok(/нагрузка в норме/.test(healthy.reason));
  const critical = tr({ cpu: 0.99, mem: 0.2, disk: 0.2, botOk: true },
    { state: 'unknown', ema: null });
  assert.strictEqual(critical.state, 'critical');
  assert.ok(/критическая нагрузка 99%/.test(critical.reason));
  const disabled = tr({ botStopped: true, cpu: 0.2, botOk: true },
    { state: 'healthy', ema: 0.2 });
  assert.strictEqual(disabled.state, 'disabled');
  assert.ok(/бот остановлен/.test(disabled.reason));
  const starting = tr({ botStarting: true }, { state: 'unknown', ema: null });
  assert.strictEqual(starting.state, 'unknown');
  assert.ok(/запускается/.test(starting.reason));
  const stale = tr({ stale: true, reason: 'телеметрия устарела' },
    { state: 'healthy', ema: 0.2 });
  assert.strictEqual(stale.state, 'unknown');
  assert.strictEqual(stale.reason, 'телеметрия устарела');
  const unavailable = tr({ missing: true, reason: 'статус недоступен' },
    { state: 'healthy', ema: 0.2 });
  assert.strictEqual(unavailable.state, 'unknown');
  assert.strictEqual(unavailable.reason, 'статус недоступен');
  const missing = tr({ missing: true }, { state: 'healthy', ema: 0.2 });
  assert.strictEqual(missing.state, 'unknown');
  assert.strictEqual(missing.reason, 'нет данных');
  const botDead = tr({ cpu: 0.1, botOk: false }, { state: 'unknown', ema: null });
  assert.strictEqual(botDead.state, 'critical');
  assert.strictEqual(botDead.reason, 'бот не работает');
}

{
  const capturedSamples = [];
  const ctx = {
    statusError: null, statusDelayed: true, statusDetailBusy: true,
    statusRefreshing: true, statusData: {},
    _statusErrorMessage: methods._statusErrorMessage,
    lockAuth: function () {},
    _applyHeartbeatSample: function (s) { capturedSamples.push(s); },
  };
  methods._handleStatusError.call(ctx, { status: 503 });
  assert.strictEqual(ctx.statusError.indexOf('HTTP 503') >= 0, true);
  assert.deepStrictEqual(capturedSamples.pop(), { missing: true });
  assert.strictEqual(ctx.statusErrorList, undefined);
  ctx.statusData = null;
  methods._handleStatusError.call(ctx, { status: 401 });
  assert.deepStrictEqual(capturedSamples.pop(), { missing: true });
  // The real state application maps a status error to distinct unavailable cause.
  const hctx = {
    statusData: { uptime: { generated_at: new Date().toISOString() } },
    statusError: 'Не удалось получить статус сервера (HTTP 503).',
    hbState: 'healthy', hbEma: 0.5, hbReason: 'нагрузка в норме 50%',
    hbDwellPending: null, hbDwellCount: 0, hbSeries: [{ ts: 1, v: 50 }],
    _heartbeatTransition: methods._heartbeatTransition,
  };
  methods._applyHeartbeatSample.call(hctx, { missing: true });
  assert.strictEqual(hctx.hbState, 'unknown');
  assert.strictEqual(hctx.hbReason, 'статус недоступен',
    'status error becomes distinct unavailable cause');
  assert.strictEqual(computed.heartbeatAsciiOpts.call(hctx).value, null);
}

{
  // _applyHeartbeatSample stores the real CPU sample including 0 and null gaps.
  const state = {
    statusData: { uptime: { generated_at: new Date().toISOString() } },
    hbState: 'unknown', hbEma: null, hbReason: '', hbDwellPending: null,
    hbDwellCount: 0, hbSeries: [],
    _heartbeatTransition: methods._heartbeatTransition,
  };
  methods._applyHeartbeatSample.call(state, {
    missing: false, stale: false, cpu: 0, mem: 0.1, disk: 0.1, botOk: true });
  assert.strictEqual(state.hbSeries[state.hbSeries.length - 1].v, 0,
    'zero CPU sample stored as 0');
  assert.strictEqual(state.hbState, 'healthy');
  assert.strictEqual(computed.heartbeatAsciiOpts.call(state).value, 0,
    'big number adapter receives zero (not null)');
  methods._applyHeartbeatSample.call(state, { missing: true, reason: 'статус недоступен' });
  assert.strictEqual(state.hbState, 'unknown');
  assert.strictEqual(state.hbReason, 'статус недоступен');
  assert.strictEqual(state.hbSeries[state.hbSeries.length - 1].v, null,
    'data loss appends honest null sample');
  assert.strictEqual(computed.heartbeatAsciiOpts.call(state).value, null,
    'data loss big number becomes dash');
}

// ── HTML/CSS/copy contracts ───────────────────────────────────────────────
{
  const blockStart = INDEX.indexOf('data-status-seg="heartbeat"');
  const blockEnd = INDEX.indexOf('data-status-seg="server"', blockStart);
  assert.ok(blockStart >= 0 && blockEnd > blockStart);
  const HB_HTML = INDEX.slice(blockStart, blockEnd);
  assert.strictEqual((HB_HTML.match(/class="badge"/g) || []).length, 1,
    'one state badge near heartbeat title');
  assert.ok(/v-if="heartbeat\.state !== 'healthy'"[\s\S]{0,220}data-health-inline="heartbeat"/
    .test(HB_HTML), 'normal state hides repeated health sentence row');
  assert.ok(HB_HTML.indexOf('data-health-inline="heartbeat"') >= 0 &&
    HB_HTML.indexOf('v-if="heartbeat.detail"') >= 0,
    'canonical health line markup preserved for non-normal states');
  assert.ok(HB_HTML.indexOf('heartbeatTip.load') >= 0 &&
    HB_HTML.indexOf('сглаженная оценка') >= 0 &&
    HB_HTML.indexOf('ЭКГ декоративна') >= 0 &&
    HB_HTML.indexOf('heartbeatTip.cpu') >= 0 &&
    HB_HTML.indexOf('heartbeatTip.updated') >= 0,
    'details explain smoothed combined load, exact CPU/time and decorative ECG');
  assert.ok(!/\bbpm\b/i.test(HB_HTML) && !/25\s*mm\/s/i.test(HB_HTML),
    'no BPM/paper-speed claims in heartbeat UI');
  assert.ok(!/heartbeatTip\.cpu[^<]{0,80}Math\.round/.test(APP),
    'tooltip does not round CPU away');
  assert.ok(APP.indexOf("label: 'CPU'") >= 0 && APP.indexOf("unit: '%'") >= 0);
  assert.ok(APP.indexOf("reason: 'статус недоступен'") >= 0 &&
    APP.indexOf("'метрик нет'") >= 0 &&
    APP.indexOf("'бот остановлен (не авария)'") >= 0,
    'app distinguishes unavailable/missing/stale/critical/disabled causes');
  assert.ok(APP.indexOf('_measureHeartbeatCell') >= 0 &&
    APP.indexOf('neuralHbChEqual') >= 0 &&
    APP.indexOf('document.fonts') >= 0 &&
    APP.indexOf('ResizeObserver') >= 0,
    'layout uses loaded font glyph metrics and observes container/font changes');
  const hbMeasure = APP.slice(APP.indexOf('_measureHeartbeatCell: function'),
    APP.indexOf('aiModelGroups: function'));
  assert.ok(hbMeasure.indexOf("'text-rendering:'") >= 0 &&
    hbMeasure.indexOf("cs.textRendering") >= 0 &&
    hbMeasure.indexOf("'font-variant-emoji:'") >= 0,
    'glyph metric probe copies text-rendering/emoji style to match rendered advance');
  assert.ok(APP.indexOf('var compact = w < 640 || (w >= 1024 && w < 1432)') >= 0 &&
    APP.indexOf('var cols = 72;') >= 0 &&
    APP.indexOf('Math.floor((hbPx - 1) / hbCh)') >= 0,
    'measured layout override keeps legacy pre-measure fallback constants');
  const fb = CSS.indexOf("@font-face");
  const hbCss = CSS.slice(CSS.indexOf("html[data-neural-ui] .hb-ascii {"),
    CSS.indexOf("html[data-neural-ui] .hb-wrap--ascii.hb-warning"));
  assert.ok(fb >= 0 && CSS.slice(fb, fb + 400).indexOf("Adminbot Heartbeat Mono") >= 0 &&
    CSS.slice(fb, fb + 400).indexOf("heartbeat-mono.woff2") >= 0,
    'self-hosted heartbeat font faced');
  for (const prop of ['white-space: pre', 'overflow-wrap: normal', 'word-break: normal',
    'font-variant-ligatures: none', 'font-feature-settings: "liga" 0, "calt" 0, "clig" 0',
    'font-variant-emoji: text', 'transform: none', "'Adminbot Heartbeat Mono'"]) {
    assert.ok(hbCss.indexOf(prop) >= 0, 'heartbeat CSS preserves ' + prop);
  }
  assert.ok(!/transform:\s*scale|zoom\s*:|scale\(/.test(hbCss),
    'card/heartbeat is not shrunk with transform/zoom');
  assert.ok(hbCss.indexOf('letter-spacing: 0') >= 0 && CSS.indexOf('line-height: 13px') >= 0,
    'integer row height and zero tracking keep glyph joints stable');
}
console.log('ADMIN-UI-R2-CORRECTIVE-04-HEARTBEAT-OK');
