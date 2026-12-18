'use strict';
// T01/T02 synthetic scheduler probe on original neural-scene.js _tick (only render output + RAF scheduling replaced)
// plus P05/T02 Canvas2D fallback cost probe on original _render2d.
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const WT = path.resolve(__dirname, '../../../../..');
const SRC = path.join(WT, 'web/static/neural/neural-scene.js');
const OUT = path.resolve(__dirname, '../raw/t01_t02_node.json');

function loadScene() {
  const source = fs.readFileSync(SRC, 'utf8');
  // Expose the real internal Scene constructor without changing _tick/_render2d.
  const marker = '  root.NeuralScene = {';
  if (!source.includes(marker)) throw new Error('marker not found');
  const patched = source.replace(marker, '  root.__BaselineScene = Scene;\n' + marker);
  const sandbox = {
    console,
    Math, Date, Number, String, Array, Object, Boolean, Error, RegExp, JSON,
    Uint8ClampedArray, Float32Array, Promise, setTimeout, clearTimeout,
    performance: { now: () => Number(process.hrtime.bigint()) / 1e6 },
    requestAnimationFrame: () => 1,
    cancelAnimationFrame: () => {},
    document: { hidden: false, addEventListener() {}, removeEventListener() {} },
    window: null,
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(patched, sandbox, { filename: 'neural-scene.js' });
  return { sandbox, Scene: sandbox.__BaselineScene };
}

function makeScene(Scene, quality) {
  const s = new Scene({});
  s.quality = quality;
  s.qualitySetting = quality;
  s._autoMode = '';
  s._mode = function () { if (this.reduced) return 'off'; if (this.quality === 'auto') return this._autoMode || 'full'; return this.quality; };
  s.visible = true;
  s.brainVisible = false;
  s.threadOk = true; // WebGL branch
  s.glLost = false;
  s.reduced = false;
  s.frameTimes = [];
  s.stats = { frames: 0 };
  s.raf = 0;
  s.renderCalls = [];
  s._renderGL = function (t) { this.renderCalls.push({ kind: 'gl', t, at: s.__now }); this.stats.frames++; };
  s._render2d = function (t) { this.renderCalls.push({ kind: '2d', t, at: s.__now }); this.stats.frames++; };
  s._updateStats = function () {};
  s._autoTune = function () {};
  return s;
}

function driveTicks(scene, msList) {
  scene.renderCalls = [];
  for (const ms of msList) {
    scene.__now = ms;
    scene._tick(ms);
  }
  return scene.renderCalls.slice();
}

function scheduledFrom(scene) {
  // _tick calls requestAnimationFrame(this._tick); our stub returns 1 and sets running=true/raf=1
  return { raf: scene.raf, running: scene.running, last: scene.last };
}

const { sandbox, Scene } = loadScene();
const out = {
  node: process.version,
  source: SRC,
  source_sha256: require('crypto').createHash('sha256').update(fs.readFileSync(SRC)).digest('hex'),
  generated_at: new Date().toISOString(),
  scheduler: { rates: {}, uniform_600: {}, every30th_45ms: {}, firstTick: {} },
  canvas2d: {},
};

// T01: uniform RAF stream at 60/90/120/144 Hz for 10 seconds, both profiles (+auto).
for (const quality of ['full', 'light', 'auto']) {
  out.scheduler.rates[quality] = {};
  for (const hz of [60, 90, 120, 144]) {
    const scene = makeScene(Scene, quality);
    const n = Math.round(hz * 10);
    const msList = [];
    for (let i = 0; i <= n; i++) msList.push(1000 * i / hz);
    const calls = driveTicks(scene, msList);
    out.scheduler.rates[quality][hz] = {
      ticks: msList.length,
      duration_ms: msList[msList.length - 1],
      render_calls: calls.length,
      render_times_sample: calls.slice(0, 5),
      final_last: scene.last,
      final_dt_example: msList[msList.length - 1] - msList[msList.length - 2],
      final_stats_frames: scene.stats.frames,
    };
  }
}

// T02: 600 ticks at 16.67ms, every 30th interval replaced with 45ms, and uniform 600 ticks.
for (const quality of ['full', 'light']) {
  const scene = makeScene(Scene, quality);
  let ms = 0;
  const uniform = [];
  for (let i = 0; i < 600; i++) { uniform.push(ms); ms += 16.67; }
  const ucalls = driveTicks(scene, uniform);
  out.scheduler.uniform_600[quality] = { ticks: 600, render_calls: ucalls.length, render_times: ucalls };

  const scene2 = makeScene(Scene, quality);
  ms = 0;
  const mixed = [];
  const longAt = [];
  for (let i = 0; i < 600; i++) {
    if (i % 30 === 29) { ms += 45; longAt.push(+ms.toFixed(2)); }
    else ms += 16.67;
    mixed.push(ms);
  }
  const mcalls = driveTicks(scene2, mixed);
  out.scheduler.every30th_45ms[quality] = {
    ticks: 600, render_calls: mcalls.length,
    render_times: mcalls.map(c => +c.at.toFixed(2)),
    match_long_interval_ends: mcalls.length === longAt.length && mcalls.every((c, i) => Math.abs(c.at - longAt[i]) < 0.02),
    long_interval_count: longAt.length,
  };
}

// First tick at 0 and at 16.67 for each profile.
for (const quality of ['full', 'light']) {
  const sc = makeScene(Scene, quality);
  const r0 = driveTicks(sc, [0]);
  const sc2 = makeScene(Scene, quality);
  const r1 = driveTicks(sc2, [0, 16.67, 33.34, 50.01]);
  out.scheduler.firstTick[quality] = { tick0_render: r0.length, four_ticks_16_67_render: r1.length, last: sc2.last };
}

// T02/P05 Canvas2D cost: call original _render2d with fake 2D output; same cell math.
function probeRender2d(cssW, cssH, runs) {
  const scene = new Scene({});
  scene.cssW = cssW; scene.cssH = cssH;
  scene.quality = 'light';
  scene._mode = () => 'light';
  scene.mouse = [0.5, 0.5, 0];
  scene.reduced = false;
  scene.bgCanvas = { width: cssW, height: cssH };
  const bw = Math.max(180, Math.round(cssW * 0.42));
  const bh = Math.max(120, Math.round(cssH * 0.42));
  scene._buf = { width: bw, height: bh };
  scene._bufCtx = {
    createImageData(w, h) { return { data: new Uint8ClampedArray(w * h * 4), width: w, height: h }; },
    putImageData() {},
  };
  scene._ctx2d = { clearRect() {}, drawImage() {}, imageSmoothingEnabled: false };
  const times = [];
  const actual = [];
  for (let i = 0; i < runs; i++) {
    const t0 = process.hrtime.bigint();
    Scene.prototype._render2d.call(scene, i);
    times.push(Number(process.hrtime.bigint() - t0) / 1e6);
    actual.push({ buf: scene._buf ? [scene._buf.width, scene._buf.height] : null, grid: scene._buf ? scene._buf.width * scene._buf.height : null });
  }
  return { css: { w: cssW, h: cssH }, css_cells: bw * bh, runs, times_ms: times.map(x => +x.toFixed(1)), adaptive_grid: actual };
}
out.canvas2d['1440x900'] = probeRender2d(1440, 900, 5);
out.canvas2d['2560x1600'] = probeRender2d(2560, 1600, 2);

// V03/V02-related code fact: current VHS output opacity/resolution from CSS + code (line hints supplied in baseline.md).
fs.writeFileSync(OUT, JSON.stringify(out, null, 2));
console.log(JSON.stringify(out, null, 2));
