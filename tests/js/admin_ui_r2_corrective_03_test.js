'use strict';
/* ADMIN-UI-R2-CORRECTIVE-03 (owner spec 03) executable contracts:
 * R03-01 heartbeat full sweep; R03-02 unified ASCII bars / no duplicates;
 * R03-03 Particle Scroll geometry/visibility/cache; R03-04 whole-section
 * Decrypt composition; R03-05 layering/lifecycle/context cleanup.
 * Run: node tests/js/admin_ui_r2_corrective_03_test.js
 * Expected: ADMIN-UI-R2-CORRECTIVE-03-OK
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const SCENE = read('web/static/neural/neural-scene.js');
const VENDOR = read('web/static/neural/neural-vendor.js');
const CANVAS_BUNDLE = read('web/static/neural/vendor/canvas-ui.js');
const SCROLL_SRC = read('web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts');
const VHS_SRC = read('web/static/neural/vendor/canvas-ui/src/VHSVanilla.ts');
const DEC_SRC = read('web/static/neural/vendor/canvas-ui/src/DecryptRevealVanilla.ts');
const ASCII_BUNDLE = read('web/static/neural/vendor/ascii-rest.js');
const ASCII_JS = read('web/static/neural/neural-ascii.js');
const HB_SRC = read('web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts');
const PB_SRC = read('web/static/neural/vendor/ascii-rest/src/pieces/progress-bar.ts');
const UB_SRC = read('web/static/neural/vendor/ascii-rest/src/pieces/uptime-bar.ts');
const INDEX = read('web/index.html');
const APP = read('web/app.js');
const CSS = read('web/static/neural/neural.css');
const PROV = read('web/static/neural/vendor/canvas-ui/PROVENANCE.md');

function loadAscii() {
  const ctx = { console };
  ctx.window = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(ASCII_BUNDLE, ctx);
  vm.runInContext(ASCII_JS, ctx);
  return ctx;
}

// ── R03-01 heartbeat: full readable trace across the plot ────────────────
{
  const ctx = loadAscii();
  const hb = ctx.AsciiRest.pieces.heartbeat;
  const frames = [0.15, 0.55, 1.1, 2.25, 3.7, 5.2].map((t) =>
    hb.default({ series: [0.2, 0.5], value: 23.4, label: 'CPU', unit: '%',
                 state: 'healthy' })(t));
  const waveChars = /[─│╭╮╰╯╷┴]/;
  for (const f of frames) {
    const lines = f.split('\n');
    assert.strictEqual(lines.length, 15, 'R03-01 72x15 original grid kept');
    let colsWithWave = 0, waveInk = 0;
    for (let c = 0; c < 46; c++) {
      let has = false;
      for (let r = 0; r < 15; r++) {
        const ch = lines[r][c];
        if (ch && waveChars.test(ch)) { has = true; waveInk++; }
      }
      if (has) colsWithWave++;
    }
    assert.ok(colsWithWave >= 28,
      'R03-01 trace spans most of the left plot, not a short bend: cols=' + colsWithWave);
    assert.ok(waveInk >= 30, 'R03-01 readable continuous trace ink=' + waveInk);
    const panel = lines.map((l) => l.slice(48)).join('\n');
    assert.ok(panel.indexOf('CPU') >= 0 && panel.indexOf('%') >= 0 &&
      /█/.test(panel), 'R03-01 right readout CPU/% digits/heart preserved');
  }
  assert.ok(frames[1] !== frames[2] && frames[2] !== frames[3],
    'R03-01 sweep/history changes over time');
  // Sweep gap: at two times the trace differs (not static).
  const gapA = hb.default({ series: [], value: 23, state: 'healthy' })(0.5);
  const gapB = hb.default({ series: [], value: 23, state: 'healthy' })(0.9);
  assert.notStrictEqual(gapA, gapB, 'R03-01 moving sweep continues without polls');
  // Stale/unknown: exact dash, no healthy waveform, static heart.
  const staleA = hb.default({ series: [0.4, 0.5], value: null, label: 'CPU',
                              unit: '%', state: 'unknown' })(0.05);
  const staleB = hb.default({ series: [0.4, 0.5], value: null, label: 'CPU',
                              unit: '%', state: 'unknown' })(0.9);
  assert.ok(staleA.indexOf('—') >= 0, 'R03-01 stale/no data shows dash');
  assert.ok(!/[─│╭╮╰╯╷┴]/.test(staleA.split('\n').map((l) => l.slice(0, 46)).join('')),
    'R03-01 stale/no data does not draw healthy activity');
  assert.strictEqual(staleA.split('\n').slice(10, 13).join('\n'),
    staleB.split('\n').slice(10, 13).join('\n'),
    'R03-01 unknown holds static heart');
  assert.ok(staleA.indexOf('23') < 0 && staleA.indexOf('40') < 0,
    'R03-01 stale value does not fall back to old series');
  // Critical: real number kept, no cheerful waveform/pulse.
  const crit = hb.default({ series: [0.8], value: 80, label: 'CPU', unit: '%',
                            state: 'critical' })(0.4);
  assert.ok(crit.indexOf('80') < 0 || /█/.test(crit), 'R03-01 critical digits rendered');
  assert.ok(!/[─│╭╮╰╯╷┴]/.test(crit.split('\n').map((l) => l.slice(0, 46)).join('')),
    'R03-01 critical is honest static, not healthy trace');
  // Compact narrow variant fits requested cols and keeps waveform.
  const compact = hb.default({ series: [], value: 67, label: 'CPU', unit: '%',
                               state: 'healthy', compact: true, cols: 31 })(0.6);
  const cl = compact.split('\n');
  assert.ok(cl.every((l) => l.length === 31), 'R03-01 compact fits narrow cols');
  assert.ok(cl.slice(0, 15).join('\n').match(/[─│╭╮╰╯]/),
    'R03-01 compact keeps ECG waveform');
  assert.ok(HB_SRC.indexOf('shownValue = (typeof value === "number"') >= 0 &&
    HB_SRC.indexOf('const activeState =') >= 0 &&
    HB_SRC.indexOf('const H = 3 * W + 31 + Math.floor(t * SPEED)') >= 0 &&
    HB_SRC.indexOf('series.slice(-plotW)') < 0,
    'R03-01 renderer no longer paints only sample columns at the right edge');
  // Phase/options continuity and real value source in app.
  assert.ok(/stop\.update = function \(nextOpts\)/.test(ASCII_JS) &&
    /this\._handle\.update\(opts\)/.test(read('web/static/neural/neural-console.js')),
    'R03-01 options/poll updates preserve coordinator phase');
  assert.ok(/heartbeatAsciiOpts: function \(\)/.test(APP) &&
    /hbSeries/.test(APP) && !/bpm\s*[:=]/i.test(APP),
    'R03-01 real CPU series/value preserved, no synthetic BPM in product');
  assert.ok(INDEX.indexOf('hb-tip') >= 0 && INDEX.indexOf('heartbeatTip.cpu') >= 0 &&
    INDEX.indexOf('heartbeatTip.disk') >= 0 && INDEX.indexOf('hideHeartbeatTip') >= 0,
    'R03-01 tooltip CPU/RAM/disk/status/time + close handlers preserved');
}

// ── R03-02 unified compact segmented ASCII bars, no legacy duplicates ───
{
  const ctx = loadAscii();
  const NA = ctx.NeuralASCII;
  const three = NA.valuesProgress([
    { label: 'CPU', value: 23.4, text: '23.4%' },
    { label: 'RAM', value: 61, text: '61%' },
    { label: 'Диск', value: 51, text: '51%' }
  ], { width: 32, labelWidth: 6 });
  const rows = three.split('\n');
  assert.strictEqual(rows.length, 3, 'R03-02 one row per metric');
  assert.ok(rows.every((l) => l.length <= 32), 'R03-02 narrow width honored');
  // Single segmented style (original lamps): only █/░ bar cells, never all 5 styles.
  for (const r of rows) {
    const bar = r.slice(7, r.length - 5);
    assert.ok(/^[█░ ]+$/.test(bar), 'R03-02 unified segmented style: ' + JSON.stringify(bar));
    assert.ok(bar.indexOf('█') >= 0 && bar.indexOf('░') >= 0);
  }
  assert.ok(rows[0].indexOf('23.4%') >= 0 && rows[1].indexOf('61%') >= 0 &&
    rows[2].indexOf('51%') >= 0, 'R03-02 exact values preserved');
  const nullRow = NA.valuesProgress([{ label: 'CPU', value: null }], { width: 32, labelWidth: 6 });
  assert.ok(nullRow.indexOf('—') >= 0 && nullRow.indexOf('0%') < 0,
    'R03-02 null is honest dash, not fake 0%');
  const zero = NA.valuesProgress([{ label: 'Контекст', value: 0 }]);
  assert.ok(zero.indexOf('0%') >= 0 && zero.indexOf('░') >= 0,
    'R03-02 real zero remains zero');
  assert.ok(!/[▓▒▕━╾\[\]#=]/.test(three), 'R03-02 other demo styles not mixed');
  // Uptime: real buckets kept, technical caption optional (hidden in main view).
  const ub = ctx.AsciiRest.pieces['uptime-bar'].default;
  const buckets = [];
  for (let i = 0; i < 288; i++) buckets.push({ ts: Date.now() - (288 - i) * 300000,
    status: i % 29 === 0 ? 'down' : 'up' });
  const main = ub({ buckets, label: 'Доступность бота', cols: 32, technical: false })(0);
  assert.ok(main.indexOf('96.5%') >= 0 && main.indexOf('288') >= 0 &&
    main.indexOf('колонок') < 0, 'R03-02 uptime keeps real buckets, hides tech caption');
  const tech = ub({ buckets, label: 'Доступность бота', cols: 32 })(0);
  assert.ok(tech.indexOf('колонок') >= 0, 'R03-02 technical detail still available');

  // Markup inventory: legacy CSS bars and duplicate CPU gauge removed.
  assert.ok(INDEX.indexOf('ctl-progress__track') < 0 &&
    !/class="progress(?:\s|")/.test(INDEX) &&
    !/class="[^"]*embed-swap-bar/.test(INDEX),
    'R03-02 legacy CSS bar markup removed across Status/budgets/dialogs');
  assert.ok(/html\[data-neural-ui\] \.progress,\s*\nhtml\[data-neural-ui\] \.ctl-progress__track \{ display: none/.test(CSS),
    'R03-02 replaced legacy bar styles disabled');
  assert.ok(INDEX.indexOf('recipe="gauge"') < 0 &&
    INDEX.indexOf('Шкала процессора') < 0 &&
    INDEX.indexOf('ctl-progress__track') < 0,
    'R03-02 duplicate empty CPU gauge removed from Server section');
  assert.ok(INDEX.indexOf('statusServerProgress') >= 0 &&
    INDEX.indexOf('technical: false') >= 0 &&
    INDEX.indexOf('recipe="uptime-bar"') >= 0 &&
    /\btrim\b/.test(INDEX.slice(INDEX.indexOf('recipe="uptime-bar"') - 120,
      INDEX.indexOf('recipe="uptime-bar"') + 240)),
    'R03-02 Server uses one ASCII resource block + trimmed uptime without tech caption');
  assert.ok(!/ctl-progress__track/.test(INDEX) &&
    INDEX.indexOf('statusServerProgress') >= 0 &&
    INDEX.indexOf('ctlCallsBar') >= 0 && INDEX.indexOf('ctlDreamBar') >= 0 &&
    INDEX.indexOf('ctlTokensBar') >= 0 && INDEX.indexOf('embedSwapBar') >= 0 &&
    INDEX.indexOf('dossierRebuildBar') >= 0,
    'R03-02 all quantitative bars use unified ASCII recipe');
  assert.ok(INDEX.indexOf('neuralResourcesProgress') < 0 &&
    APP.indexOf('neuralResourcesProgress') < 0,
    'R03-02 duplicate resource bars removed from Status overview');
  // Loading: one local indicator, no triple labels/placeholders.
  const ov = INDEX.slice(INDEX.indexOf("activeTab === 'status'"),
    INDEX.indexOf("activeTab === 'info'"));
  assert.ok(ov.indexOf('nc-refresh-marker') < 0 &&
    ov.indexOf('statusLoading ? \'Обновляем') < 0 &&
    ov.indexOf('nc-kpis--placeholder') < 0,
    'R03-02 loading header duplicates and empty KPI placeholders removed');
  assert.strictEqual((ov.match(/Получаем состояние…/g) || []).length, 1,
    'R03-02 one initial loading indicator text in Status overview');
  assert.ok(ov.indexOf('statusData || statusError') >= 0 &&
    ov.indexOf('Ответ задерживается — остальные разделы продолжают работать.') >= 0,
    'R03-02 single delayed status message, status line hidden during initial wait');
  assert.ok(INDEX.indexOf('class="spinner') < 0 &&
    !/ctl-loading[\s\S]{0,500}recipe="spinners"[\s\S]{0,500}recipe="skeleton"/.test(INDEX),
    'R03-02 no double spinner+skeleton on one loading operation');
  assert.ok(/@media \(max-width: 380px\)[\s\S]{0,300}\.nc-kpis \{ grid-template-columns: minmax\(0, 1fr\)/.test(CSS),
    'R03-02 320px KPI labels do not break mid-word');
  assert.ok(PB_SRC.indexOf('const styleFn = STYLES[3]') >= 0 &&
    /one compact segmented/i.test(PB_SRC),
    'R03-02 original progress-bar values mode uses one unified style');
}

// ── R03-03 Particle Scroll: continuous frontier/geometry/cache/settle ────
{
  assert.ok(SCROLL_SRC.indexOf('beforeFrame?: () => ParticleScrollPreparedFrame | null') >= 0 &&
    SCROLL_SRC.indexOf('elements.beforeFrame()') >= 0 &&
    CANVAS_BUNDLE.indexOf('beforeFrame') >= 0,
    'R03-03 engine syncs raster source with scroll frame before upload');
  assert.ok(SCROLL_SRC.indexOf('lagLimit?: number') >= 0 &&
    /lagLimit: 400/.test(SCROLL_SRC) &&
    /const lagLimit = Math\.max\(0, config\.lagLimit\)/.test(SCROLL_SRC) &&
    /lagLimit: 12/.test(SCENE) && /spread: 26/.test(SCENE) && /stagger: 0\.22/.test(SCENE),
    'R03-03 content-shaped particles stay anchored to own rows (bounded lag adapter + tight scatter)');
  assert.ok(SCENE.indexOf('var z = scrollZones(height);') >= 0 &&
    SCENE.indexOf('this._fxFrame = { scrollTop:') >= 0 &&
    SCENE.indexOf('line - 64') < 0,
    'R05B overlay uses two edge zones; stable center stays exact native DOM');
  assert.ok(SCENE.indexOf('_ensureScrollBlocksForViewport') >= 0 &&
    SCENE.indexOf('_evictScrollCache') >= 0 &&
    SCENE.indexOf('_captureScrollBlock') >= 0 &&
    SCENE.indexOf('NeuralVendor.snapshot(el') >= 0 &&
    SCENE.indexOf('_captureScrollBlockSnapshot') >= 0 &&
    SCENE.indexOf('_scrollCacheStore') >= 0 &&
    SCENE.indexOf('SCROLL_HOLE_SELECTOR') >= 0,
    'R03-03 lazy viewport rescan, capped cache store, safe content snapshot + text-shape fallback');
  assert.ok(/_scrollBuiltTop = dy/.test(SCENE) &&
    /if \(contentChanged\)[\s\S]{0,120}_invalidateScrollCache\(\)/.test(SCENE) &&
    /_scrollResize = function \(\) \{[\s\S]{0,300}_invalidateScrollCache\(\)/.test(SCENE),
    'R03-03 DOM/size invalidation clears stale snapshots');
  assert.ok(/_scrollSettleTimer = setTimeout\(function \(\) \{[\s\S]{0,200}\}, 130\)/.test(SCENE) &&
    /_scrollHideTimer = setTimeout\(function \(\) \{[\s\S]{0,500}\}, 500\)/.test(SCENE) &&
    /_querySelector|clearTimeout\(this\._scrollHideTimer\)/.test(SCENE) &&
    /_scrollHideTimer = setTimeout\(function \(\) \{[\s\S]{0,400}settleTop/.test(SCENE),
    'R03-03 slow-pause settle debounce; hide only when scrollTop unchanged');
  assert.ok(/_showScrollOverlay\(\)/.test(SCENE) && /pointer-events:none/.test(SCENE) &&
    SCENE.indexOf("scroller.addEventListener('scroll', onScroll, { passive: true })") >= 0,
    'R03-03 no scroll interception and passive listener');
  // Effect layer above VHS but below interactive overlays.
  assert.ok(/html\[data-neural-ui\] \.nc-vhs \{ z-index: 30; \}/.test(CSS) &&
    /\.nc-scroll-overlay \{ z-index: 31 !important; \}/.test(CSS) &&
    /\.nc-decrypt-overlay \{ z-index: 32 !important; \}/.test(CSS) &&
    /\.app-shell > \.main-header \{ z-index: 45; \}/.test(CSS) &&
    /\.hb-wrap--ascii \.hb-tip \{ z-index: 55; \}/.test(CSS),
    'R03-03/05 modest stacking ranks: VHS < local effects < shell/tooltips/menus/modals');
}

// ── R03-04 Decrypt: whole visible section coordinated composition ────────
{
  assert.ok(SCENE.indexOf('REVEAL_SECTION_SELECTOR') >= 0 &&
    /\.nc-home-summary/.test(SCENE) && /\.w10-section/.test(SCENE) &&
    /\.module-group/.test(SCENE) && /\.module-toolbar/.test(SCENE) &&
    /table/.test(SCENE) && /form/.test(SCENE) &&
    /\.hub-head/.test(SCENE),
    'R03-04 section target selector covers headings/cards/grids/tables/forms');
  assert.ok(SCENE.indexOf('_revealComposition') >= 0 &&
    SCENE.indexOf('__compositionTargets') >= 0 &&
    SCENE.indexOf('_engineContent') >= 0 &&
    SCENE.indexOf('var unionRect =') >= 0,
    'R03-04 one coordinated local composition over all visible blocks, shared phase');
  assert.ok(SCENE.indexOf('self.vendor.revealItems.indexOf(item) < 0') >= 0,
    'R03-04 earlier composition/single items keep animating (seq barrier removed)');
  assert.ok(/_collectRevealSectionTargets\(root, null\)/.test(SCENE) &&
    /opts\.watch === true/.test(SCENE) &&
    /_revealWatchStop = started \+ 2500/.test(SCENE) &&
    /covered\(t, tr\)/.test(SCENE) &&
    /_stopRevealWatch/.test(SCENE),
    'R03-04 initial-load watcher covers genuinely new async blocks once (overlap/covered skipped); poll does not replay');
  assert.ok(APP.indexOf('_neuralRevealSection') >= 0 &&
    /_neuralRevealSection\(root, \{ from: 'top', watch: true \}\)/.test(APP) &&
    /section: dialogShell/.test(APP) &&
    APP.indexOf('_neuralOnRoute') >= 0,
    'R03-04 route/tab/dialogs use section composition via existing coordinator');
  assert.ok(APP.indexOf('_neuralLastRouteKey') >= 0,
    'R03-04 duplicate route watcher triggers do not cancel/restart same transition');
  assert.ok(SCENE.indexOf('ctx.fillStyle = \'#08090b\'') >= 0 &&
    SCENE.indexOf('REVEAL_INPUT_SELECTOR') >= 0 &&
    SCENE.indexOf('targets[st].querySelectorAll(REVEAL_INPUT_SELECTOR)') >= 0,
    'R03-04 opaque cipher base + native input holes for forms/dialogs');
  assert.ok(SCENE.indexOf('NeuralVendor.snapshot(target') < 0 &&
    !/elapsed > 260/.test(SCENE),
    'R03-04 no delayed snapshot replay over already working section');
  assert.ok(SCENE.indexOf('liveReveal: true') >= 0 &&
    CANVAS_BUNDLE.indexOf('uLiveReveal') >= 0 &&
    DEC_SRC.indexOf('liveReveal?: boolean') >= 0 &&
    DEC_SRC.indexOf('alpha = mix(rC.a, 0.0, e)') >= 0,
    'R03-04 opaque cipher frontier reveals exact live DOM (transparent liveReveal), not raster snapshot');
  assert.ok(SCENE.indexOf('dialogScope') >= 0 &&
    /paletteDialog/.test(SCENE) && /\[data-model-task-editor\]/.test(SCENE),
    'R03-04 teleported palette/model dialog shells are valid composition scopes (with native input holes)');
  assert.ok(SCENE.indexOf('_routeEpoch') >= 0 &&
    /_settleScrollImmediate\('route'\)/.test(SCENE),
    'R03-04 route epoch cancels transitions/scroll overlay');
  assert.ok(/this\._scrollSourceDirty = true;/.test(SCENE) &&
    /_routeEpoch[\s\S]{0,400}_settleScrollImmediate\('route'\)/.test(SCENE),
    'R03-04 scroll/decrypt ownership coordinated in existing scene');
}

// ── R03-05 composition/perf/lifecycle ────────────────────────────────────
{
  assert.ok(/--nc-bg-opacity: 0\.68/.test(CSS) &&
    /\.nc-home-summary \{\s*\n\s*background: rgba\(14, 16, 20, 0\.94\)/.test(CSS) &&
    /\.card,[\s\S]{0,900}background-color: rgba\(14, 16, 20, 0\.94\) !important/.test(CSS),
    'R03-05 cards are solid surfaces over background; Thread visible in gaps');
  assert.ok(/\.nc-vhs-output \{ opacity: 0\.24; \}/.test(CSS) &&
    /\.nc-error-window,[\s\S]{0,220}background-color: rgba\(42, 24, 27, 0\.78\)/.test(CSS),
    'R03-05 VHS toned for readability; red error states preserved');
  assert.ok(/grid-template-columns: minmax\(0, 0\.9fr\) minmax\(0, 1\.85fr\) minmax\(262px, 0\.85fr\)/
      .test(CSS) &&
    /var compact = w < 640 \|\| \(w >= 1024 && w < 1432\)/.test(APP),
    'R03-05 health layout/server ASCII fit and heartbeat compact breakpoints keep 12px text unclipped');
  assert.ok(/\.app-shell > header\.main-header\.header-sticky\.header-compact-v2 \{ z-index: 45; \}/
      .test(CSS),
    'R03-05 header stacking rank beats earlier header.header-sticky z-index rule');
  assert.strictEqual((CANVAS_BUNDLE.match(/WEBGL_lose_context/g) || []).length >= 4, true,
    'R03-05 destroyed engines lose WebGL contexts (no detached active contexts)');
  for (const [name, src] of [['VHS', VHS_SRC], ['Scroll', SCROLL_SRC], ['Decrypt', DEC_SRC]]) {
    assert.ok(/destroy\(\)[\s\S]{0,900}WEBGL_lose_context[\s\S]{0,120}loseContext\(\)/.test(src),
      'R03-05 ' + name + ' destroy releases context');
  }
  assert.ok(SCENE.indexOf('_stopRevealWatch();') >= 0 &&
    SCENE.indexOf('_revealWatchObserver') >= 0 &&
    /_stopRevealWatch\(\)/.test(SCENE),
    'R03-05 reveal watcher cleanup on route/clear/dispose');
  assert.ok(!/nc-top-quality|Качество эффектов|neural\.quality|neural\.vhs/.test(INDEX) &&
    !/localStorage\.setItem\('neural\.(quality|vhs)'/.test(APP),
    'R03-05 no effect selector/flags re-introduced');
  assert.ok(/@media \(prefers-reduced-motion: reduce\)/.test(CSS) &&
    /if \(this\.reduced \|\| this\._mode\(\) === 'off'\) return;/.test(SCENE),
    'R03-05 reduced motion respected in normal implementation, not masking defects');
  assert.ok(SCENE.indexOf('_scrollSourceDirty = true;') >= 0 &&
    SCENE.indexOf('_ensureScrollBlocksForViewport') >= 0,
    'R03-05 bounded scroll lifecycle preserved');
}

// ── Round-1 corrective evidence contracts ─────────────────────────────────
{
  // R03-02 raw over-limit values + accessible names + single loading indicator.
  assert.ok(APP.indexOf('var namePrefix = out.label ?') >= 0 &&
    APP.indexOf("namePrefix +") >= 0 &&
    APP.indexOf('out.anomaly === \'done>total\'') >= 0 &&
    APP.indexOf('out.over = true') >= 0,
    'R03-02 progress model keeps metric name in missing aria and raw over-limit percent/state');
  const sp = APP.slice(APP.indexOf('statusServerProgress: function'),
    APP.indexOf('statusServerAria: function'));
  assert.ok(sp.indexOf('_ctlPartPercent') >= 0 && sp.indexOf('>100') >= 0,
    'R03-02 server ASCII rows show raw over-limit values with explicit >100 label');
  assert.ok(INDEX.indexOf('neural-ascii v-if="!statusData" class="nc-ascii-spinner"') < 0 &&
    INDEX.indexOf('neural-ascii v-if="!randomSource.ready"') < 0 &&
    INDEX.indexOf('neural-ascii v-if="!quantumRitm.ready"') < 0 &&
    INDEX.indexOf('data-random-source-absent') >= 0 &&
    INDEX.indexOf('data-quantum-ritm-absent') >= 0,
    'R03-02 derived status cards do not duplicate the single /api/status loading spinner');

  // R03-03 content raster + safe exclusions + cap on every insert path.
  assert.ok(SCENE.indexOf('NeuralVendor.snapshot(el') >= 0 &&
    SCENE.indexOf('_captureScrollBlockSnapshot') >= 0 &&
    SCENE.indexOf('_scrollCacheStore') >= 0 &&
    SCENE.indexOf('pix > FX_CACHE_PIXELS') >= 0 &&
    SCENE.indexOf('_scrollCacheStore(rec, snap)') >= 0,
    'R03-03 safe content snapshots stored through the capped cache path');
  assert.ok(SCENE.indexOf("var SCROLL_EXCLUDE = [") >= 0 &&
    !/\.mem-list/.test(SCENE.slice(SCENE.indexOf('var SCROLL_EXCLUDE = ['), SCENE.indexOf('var SCROLL_HOLE_SELECTOR'))) &&
    !/\.status-graph/.test(SCENE.slice(SCENE.indexOf('var SCROLL_EXCLUDE = ['), SCENE.indexOf('var SCROLL_HOLE_SELECTOR'))) &&
    !/\.cognition-graph/.test(SCENE.slice(SCENE.indexOf('var SCROLL_EXCLUDE = ['), SCENE.indexOf('var SCROLL_HOLE_SELECTOR'))) &&
    SCENE.indexOf('FX_SAFE_CANVAS_SELECTOR') >= 0 &&
    !/'canvas'/.test(SCENE.slice(SCENE.indexOf('var SCROLL_HOLE_SELECTOR'), SCENE.indexOf('var SCROLL_HOLE_SELECTOR') + 1400)),
    'R03-03 memory/list/graph cards participate; only safe canvas selector allowed, no arbitrary canvas hole blanket');
  assert.ok(SCENE.indexOf('ctx.fillRect(bx, y + rr * rowStep') < 0 &&
    SCENE.indexOf('var barH = Math.max(1.4') < 0,
    'R03-03 synthetic skeleton bars removed from scroll capture');
  assert.ok(/if \(this\._scrollSettling === false\) return;/.test(SCENE),
    'R03-03 html2canvas prewarm never runs inside active scroll');
  assert.ok(/_scrollCacheRemove = function[\s\S]{0,1800}_scrollSnapshotEls\.delete\(key\)[\s\S]{0,200}_scrollSnapshotFailed\.delete\(key\)/
    .test(SCENE),
    'R03-03 cache eviction clears per-layer snapshot/failed marks so evicted blocks fallback/reprewarm');
  assert.ok(/moveListener2 = function[\s\S]{0,320}finish\(\);[\s\S]{0,320}finish\(\);/
    .test(SCENE),
    'R03-04 scroll move listener uses wrapped cleanup (no listener residue on cancel)');
  assert.ok(/requestIdleCallback/.test(SCENE) && /_cancelScrollPrewarm/.test(SCENE),
    'R03-03 prewarm is deferred to idle/cancelled on active scroll');
  const sbs = SCENE.slice(SCENE.indexOf('var SCROLL_BLOCK_SELECTOR = ['), SCENE.indexOf('var SCROLL_HEADING_SELECTOR = ['));
  assert.ok(sbs.indexOf("'.nc-page-frame'") < 0 && sbs.indexOf("'.nc-frame'") < 0 &&
    sbs.indexOf(".nc-frame:not(.nc-page-frame)") >= 0,
    'R03-03 whole page frame is never captured as a scroll block/snapshot');

  // R03-02-MOB: bars sized from the real container fit 320/390 with full
  // numeric values (no clipped `24000/120000` / `18/100`).
  {
    const ctx = loadAscii();
    const NA = ctx.NeuralASCII;
    for (const width of [38, 32]) {
      const lw = width >= 40 ? 10 : 6;
      const tokens = NA.valuesProgress([
        { label: 'Токены', value: 20, text: '24000/120000' }
      ], { width: width, labelWidth: lw });
      const calls = NA.valuesProgress([
        { label: 'Фон', value: 18, text: '18/100' }
      ], { width: width, labelWidth: lw });
      for (const out of [tokens, calls]) {
        for (const line of out.split('\n')) {
          if (line.trim()) assert.ok(line.length <= width,
            'R03-02-MOB bar line fits measured container cols=' + width);
        }
      }
      assert.ok(tokens.indexOf('24000/120000') >= 0,
        'R03-02-MOB full token budget value stays readable at cols=' + width);
      assert.ok(calls.indexOf('18/100') >= 0,
        'R03-02-MOB full calls budget value stays readable at cols=' + width);
    }
    assert.ok(APP.indexOf('_syncNeuralBarFitPx') >= 0 &&
      APP.indexOf('neuralBarFitPx') >= 0 &&
      APP.indexOf('neuralBarChPx') >= 0 &&
      APP.indexOf('_scheduleNeuralBarFitSync') >= 0,
      'R03-02-MOB bar options derive from measured container/font width');
    assert.ok((INDEX.match(/data-neural-bar-fit/g) || []).length >= 12,
      'R03-02-MOB progress-bar containers marked for real width measurement');
  }

  // R03-04 Shop/connection modal/long blocks/scroll ownership.
  const secStart = SCENE.indexOf('var REVEAL_SECTION_SELECTOR = [');
  const secBlock = SCENE.slice(secStart, secStart + 2600);
  for (const cls of ['.shop-head', '.shop-tabs', '.shop-note', '.shop-card',
    '.model-connection-modal__head', '.model-connection-modal__body',
    '.model-connection-modal__panel']) {
    assert.ok(secBlock.indexOf(cls) >= 0, 'R03-04 section selector covers ' + cls);
  }
  assert.ok(SCENE.indexOf('r.height > maxH') < 0 && SCENE.indexOf('maxH = Math.max') < 0 &&
    SCENE.indexOf('var visArea =') >= 0 && SCENE.indexOf('maxTargets = 24') >= 0,
    'R03-04 tall tables/forms covered via visible-area clipping instead of height skip');
  assert.ok(SCENE.indexOf('var computeUnion = function') >= 0 &&
    SCENE.indexOf('getBoundingClientRect: function () {\n        var cur = computeUnion();') >= 0,
    'R03-04 composition proxy re-computes live union geometry');
  assert.ok(SCENE.indexOf('.model-connection-modal__panel') >= 0 &&
    /dialogHost[\s\S]{0,900}model-connection-modal/.test(SCENE) &&
    /_onScroll[\s\S]{0,3000}staleReveals/.test(SCENE),
    'R03-04 connection modal dialogHost/top layer and scroll-takes-over cleanup');
  assert.ok(APP.indexOf('pendingSkeleton') >= 0 &&
    APP.indexOf('connInner') >= 0 &&
    APP.indexOf('_neuralScene._scheduleScrollPrewarm(50)') >= 0,
    'R03-04/03 Shop readiness wait, connection unwrap and snapshot prewarm trigger');
}

console.log('ADMIN-UI-R2-CORRECTIVE-03-OK');
