/* Neural Console — thin presentation adapters over the original vendored
 * ascii.rest recipes (MIT, commit recorded in vendor/ascii-rest/PROVENANCE.md).
 * No local glyph/algorithm reimplementation: every frame comes from the
 * original piece module; data passed in is real Adminbot data.
 */
(function (root) {
  'use strict';

  function piece(name) {
    return root.AsciiRest && root.AsciiRest.pieces
      ? root.AsciiRest.pieces[name] : null;
  }

  function frameText(name, t, opts) {
    var mod = piece(name);
    if (!mod || typeof mod.default !== 'function') return '';
    try {
      var meta = mod.meta || {};
      var built = mod.default(Object.assign({}, meta.options || {}, opts || {}));
      return built(t || 0);
    } catch (e) { return ''; }
  }

  // ── shared ASCII animation coordinator ──────────────────────────────────
  // One RAF for all visible ASCII pieces after mount; each piece advances at
  // its original ascii.rest meta.fps (heartbeat 25, not-found 15, ...).
  // Pauses hidden/offscreen/reduced-motion; static frame on reduced/empty.
  var anims = [];
  var animRaf = 0;
  var animLast = 0;
  var animIo = null;
  var animBound = false;
  var animReduced = null;
  var animByEl = typeof WeakMap === 'function' ? new WeakMap() : null;

  function animAnyActive() {
    for (var i = 0; i < anims.length; i++) {
      var a = anims[i];
      if (a.visible && !document.hidden && !(a.reduced && !a.motion) && a.fps > 0) return true;
    }
    return false;
  }
  function drawEntry(a, staticMode) {
    if (!a || !a.el || !a.built) return;
    try {
      var meta = a.mod && a.mod.meta ? a.mod.meta : {};
      var t = staticMode ? (meta.still != null ? meta.still : 0) : a.t;
      a.el.textContent = a.built(t, { paper: true });
    } catch (e) {}
  }
  function animSync() {
    var active = animAnyActive();
    for (var i = 0; i < anims.length; i++) {
      var a = anims[i];
      var runningForEntry = a.visible && !document.hidden && !(a.reduced && !a.motion) && a.fps > 0;
      if (!runningForEntry) drawEntry(a, a.fps <= 0 || (a.reduced && !a.motion));
    }
    if (active && !animRaf) {
      animLast = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
      animRaf = requestAnimationFrame(animTick);
    } else if (!active && animRaf) {
      cancelAnimationFrame(animRaf);
      animRaf = 0;
    }
  }
  function animTick(now) {
    animRaf = 0;
    if (!anims.length) return;
    var dt = now - animLast;
    animLast = now;
    if (!isFinite(dt) || dt < 0) dt = 0;
    // Cap catch-up after hidden/tab throttling (no burst of missed frames),
    // while normal wall-time elapsed advances the logical clock consistently
    // at every display refresh rate.
    var elapsedMs = Math.min(dt, 120);
    for (var i = 0; i < anims.length; i++) {
      var a = anims[i];
      var run = a.visible && !document.hidden && !(a.reduced && !a.motion) && a.fps > 0;
      if (!run) continue;
      // Logical piece time advances with real elapsed active time, so sweep
      // speed (heartbeat 25 cols/s) and springs match wall time on any rAF rate.
      a.t += elapsedMs / 1000;
      a.acc += elapsedMs;
      var frameMs = 1000 / a.fps;
      if (a.acc < frameMs) continue;
      var steps = Math.floor(a.acc / frameMs);
      a.acc -= steps * frameMs;
      if (a.acc >= frameMs) a.acc = a.acc % frameMs;
      drawEntry(a, false);
    }
    if (animAnyActive()) {
      animRaf = requestAnimationFrame(animTick);
    }
  }
  function animIoCallback(entries) {
    for (var i = 0; i < entries.length; i++) {
      var e = entries[i];
      var a = animByEl ? animByEl.get(e.target) : null;
      if (a) a.visible = e.isIntersecting;
    }
    animSync();
  }
  var animMotionHandler = null;
  function animBindGlobal() {
    if (animBound || typeof document === 'undefined') return;
    animBound = true;
    try {
      animReduced = root.matchMedia ? root.matchMedia('(prefers-reduced-motion: reduce)') : null;
    } catch (e) { animReduced = null; }
    if (typeof IntersectionObserver === 'function') {
      animIo = new IntersectionObserver(animIoCallback, { rootMargin: '40px' });
    }
    document.addEventListener('visibilitychange', animSync);
    animMotionHandler = function () {
      for (var i = 0; i < anims.length; i++) anims[i].reduced = !!(animReduced && animReduced.matches);
      animSync();
    };
    if (animReduced && animReduced.addEventListener) {
      animReduced.addEventListener('change', animMotionHandler);
    }
  }
  function animUnbindIfEmpty() {
    if (anims.length || !animBound) return;
    if (animRaf) { cancelAnimationFrame(animRaf); animRaf = 0; }
    if (animIo) { try { animIo.disconnect(); } catch (e) {} animIo = null; }
    if (typeof document !== 'undefined') document.removeEventListener('visibilitychange', animSync);
    if (animReduced && animReduced.removeEventListener && animMotionHandler) {
      animReduced.removeEventListener('change', animMotionHandler);
    }
    animMotionHandler = null;
    animBound = false;
  }
  function addAnimation(el, name, opts, mountOpts) {
    if (!el || typeof document === 'undefined') return function () {};
    animBindGlobal();
    var mod = piece(name);
    if (!mod || typeof mod.default !== 'function') return function () {};
    var meta = mod.meta || {};
    mountOpts = mountOpts || {};
    var initialOpts = Object.assign({}, opts || {});
    var initialKey = null;
    try { initialKey = JSON.stringify(initialOpts); } catch (eInit) {}
    var a = {
      el: el, name: name, mod: mod, opts: initialOpts, optsKey: initialKey,
      fps: mountOpts.fps != null ? mountOpts.fps : (meta.fps || 12),
      t: 0, acc: 0, visible: true, reduced: !!(animReduced && animReduced.matches),
      motion: !!mountOpts.motion, built: null
    };
    function rebuild() {
      try {
        a.built = mod.default(Object.assign({}, meta.options || {}, a.opts || {}));
      } catch (e) { a.built = null; }
    }
    rebuild();
    anims.push(a);
    if (animByEl) animByEl.set(el, a);
    if (animIo) { try { animIo.observe(el); } catch (e) {} }
    drawEntry(a, a.fps <= 0 || (a.reduced && !a.motion));
    animSync();
    function stop() {
      var idx = anims.indexOf(a);
      if (idx >= 0) anims.splice(idx, 1);
      if (animByEl) animByEl.delete(el);
      if (animIo) { try { animIo.unobserve(el); } catch (e) {} }
      animSync();
      animUnbindIfEmpty();
    }
    stop.update = function (nextOpts) {
      var next = Object.assign({}, nextOpts || {});
      var key = null;
      try { key = JSON.stringify(next); } catch (eKey) {}
      if (key !== null && key === a.optsKey) return;
      a.optsKey = key;
      a.opts = next;
      rebuild();
      if (!animAnyActive() || (a.reduced && !a.motion)) drawEntry(a, a.reduced && !a.motion);
      animSync();
    };
    stop.pause = function () { a.visible = false; animSync(); };
    stop.resume = function () { a.visible = true; animSync(); };
    return stop;
  }

  function mount(el, name, opts, mountOpts) {
    if (!el || !root.AsciiRest) return function () {};
    var mod = piece(name);
    if (!mod) return function () {};
    mountOpts = mountOpts || {};
    // Canvas mode retains original ascii.rest canvas renderer; text mode uses
    // the shared coordinator above to avoid one RAF per piece.
    if (el.tagName === 'CANVAS' && typeof root.AsciiRest.mount === 'function') {
      try {
        return root.AsciiRest.mount(el, mod, Object.assign({}, opts || {}, mountOpts || {}));
      } catch (e) { return function () {}; }
    }
    if (mountOpts.fps === 0) {
      var text = frameText(name, 0, opts || {});
      el.textContent = text || '';
      var fn = function () {};
      fn.update = function (nextOpts) {
        el.textContent = frameText(name, 0, nextOpts || {}) || '';
      };
      return fn;
    }
    return addAnimation(el, name, opts || {}, mountOpts);
  }

  function trimBlankLines(text) {
    // U01: strip only outer rows consisting entirely of whitespace; preserve
    // internal blank separators, leading offsets and all drawing columns.
    var lines = String(text == null ? '' : text).split('\n');
    var start = 0;
    var end = lines.length;
    function blank(line) { return !/\S/.test(line); }
    while (start < end && blank(lines[start])) start++;
    while (end > start && blank(lines[end - 1])) end--;
    return lines.slice(start, end).join('\n');
  }

  function valuesProgress(values, opts) {
    // The original 48x11 recipe reserves blank rows around fewer bars; keep
    // the exact glyphs/values and only trim unused outer blank rows. On narrow
    // screens the table width and label column are recalculated instead of
    // shrinking the font.
    opts = opts || {};
    var list = (values || []).filter(function (v) {
      if (!v || typeof v !== 'object') return false;
      if (v.value === null || v.value === undefined || v.value === '') return true;
      return isFinite(Number(v.value));
    });
    if (!list.length) return '';
    var patch = {
      values: list.map(function (v) {
        var isNull = (v.value === null || v.value === undefined || v.value === '');
        var row = { label: v.label, value: isNull ? null : Number(v.value) };
        if (v.text != null) row.text = String(v.text);
        return row;
      })
    };
    if (opts.width) patch.width = opts.width;
    if (opts.labelWidth != null) patch.labelWidth = opts.labelWidth;
    return trimBlankLines(frameText('progress-bar', 0, patch));
  }

  function durationRu(seconds) {
    var s = Math.max(0, Math.round(Number(seconds) || 0));
    if (!s) return '';
    if (s >= 86400) return Math.round(s / 86400) + ' дн';
    if (s >= 3600) {
      var h = Math.floor(s / 3600);
      var m = Math.round((s % 3600) / 60);
      return m ? (h + ' ч ' + m + ' мин') : (h + ' ч');
    }
    if (s >= 60) return Math.round(s / 60) + ' мин';
    return s + ' с';
  }

  var SPARK_WINDOW_WIDTH = 36;

  function sparklineGeometry(opts) {
    opts = opts || {};
    var cols = Math.max(24, Math.round(Number(opts.cols) || 72));
    var LW = opts.labelWidth != null ? Math.max(0, Math.round(Number(opts.labelWidth))) : 10;
    var VW = opts.valueWidth != null ? Math.max(1, Math.round(Number(opts.valueWidth))) : 7;
    var RW = opts.rangeWidth != null ? Math.max(1, Math.round(Number(opts.rangeWidth))) : 5;
    var range = opts.range !== false;
    var x0 = 2 + LW;
    var W = Math.max(4, cols - x0 - 2 - VW -
      (range ? 2 + RW + 1 + RW : 0) - 2);
    return { cols: cols, x0: x0, windowWidth: W, labelWidth: LW,
             valueWidth: VW, rangeWidth: RW, range: range };
  }

  function localizeSparklineFrame(text, opts) {
    // The vendored ascii.rest sparkline computes a generic English "Ns ago"
    // axis from a samples/second rate. For real 5-minute buckets that label
    // is misleading; keep the original bars/values/algorithm untouched and
    // replace only the presentation axis/header with truthful Russian text
    // for the exact displayed window.
    var lines = String(text || '').split('\n');
    var cols = Math.max(24, Math.round(Number(opts.cols) || 72));
    var x0 = opts.x0 != null ? Number(opts.x0) : 12;
    var W = opts.windowWidth || SPARK_WINDOW_WIDTH;
    var spanText = opts.spanText ||
      (opts.spanSeconds ? durationRu(opts.spanSeconds) : '');
    var axisLine = -1;
    for (var i = 0; i < lines.length; i++) {
      if (/\bago\b/.test(lines[i]) || /now\s*$/.test(lines[i])) {
        axisLine = i;
        break;
      }
      if (/\bmin\b/.test(lines[i]) && /\bmax\b/.test(lines[i])) {
        lines[i] = lines[i].replace(/\bmin\b/g, 'мин').replace(/\bmax\b/g, 'макс');
        if (lines[i].length > cols) lines[i] = lines[i].slice(0, cols);
      }
    }
    if (axisLine >= 0) {
      if (spanText) {
        var nowLabel = 'сейчас';
        var maxLeft = Math.max(0, W - nowLabel.length - 1);
        var spanLabel = (spanText + ' назад');
        if (spanLabel.length > maxLeft) spanLabel = spanText;
        if (spanLabel.length > maxLeft) {
          var compact = String(spanText || '')
            .replace(/\s*дн\s*/g, 'д')
            .replace(/\s*ч\s*/g, 'ч')
            .replace(/\s*мин\s*/g, 'м')
            .replace(/\s*с\s*/g, 'с');
          spanLabel = (compact + ' назад');
          if (spanLabel.length > maxLeft) spanLabel = compact;
          if (spanLabel.length > maxLeft) spanLabel = spanLabel.slice(0, maxLeft);
        }
        var left = spanLabel.padEnd(maxLeft);
        lines[axisLine] = (' '.repeat(x0) + left + nowLabel).slice(0, cols).padEnd(cols);
      } else {
        lines[axisLine] = ' '.repeat(cols);
      }
    }
    return lines.join('\n');
  }

  function sparkline(values, opts) {
    opts = opts || {};
    var geom = sparklineGeometry(opts);
    var vals = Array.from(values || []);
    var text = frameText('sparkline', 0, {
      series: [{
        label: opts.label || 'Доступ', unit: opts.unit || '', lo: opts.min, hi: opts.max,
        digits: opts.digits == null ? 2 : opts.digits,
        values: vals
      }],
      range: geom.range,
      rate: opts.rate || 1,
      cols: geom.cols,
      labelWidth: geom.labelWidth,
      valueWidth: geom.valueWidth,
      rangeWidth: geom.rangeWidth
    });
    if (opts.axis !== 'en') {
      text = localizeSparklineFrame(text, Object.assign({}, opts, {
        cols: geom.cols, x0: geom.x0, windowWidth: geom.windowWidth
      }));
    }
    var finite = vals.filter(Number.isFinite);
    return {
      text: trimBlankLines(text),
      cols: geom.cols,
      windowWidth: geom.windowWidth,
      last: vals.length && Number.isFinite(vals[vals.length - 1]) ? vals[vals.length - 1] : null,
      min: finite.length ? Math.min.apply(null, finite) : null,
      max: finite.length ? Math.max.apply(null, finite) : null
    };
  }

  root.NeuralASCII = {
    pieceNames: ['spinners', 'skeleton', 'progress-bar', 'digital-clock', 'kotlin',
      'wave-text', 'scramble', 'heartbeat', 'gauge', 'radar', 'sparkline', 'not-found', 'uptime-bar'],
    sparklineWidth: SPARK_WINDOW_WIDTH,
    frameText: frameText,
    mount: mount,
    valuesProgress: valuesProgress,
    sparklineGeometry: sparklineGeometry,
    sparkline: sparkline,
    skeletonText: function (opts) {
      return trimBlankLines(frameText('skeleton', 0, opts || { lines: 3, image: true, avatar: true }));
    },
    gaugeText: function (opts) {
      return trimBlankLines(frameText('gauge', 0, opts || {}));
    },
    clockText: function (opts) {
      return trimBlankLines(frameText('digital-clock', 0, opts || {}));
    },
    coordinator: { activeCount: function () { return anims.length; }, running: function () { return !!animRaf; }, entries: function () { return anims.map(function (a) { return { name: a.name, fps: a.fps, t: a.t, visible: a.visible, reduced: a.reduced, acc: a.acc }; }); } },
    notFoundText: function (opts) {
      return trimBlankLines(frameText('not-found', 0, opts || {}));
    }
  };
})(typeof window === 'undefined' ? globalThis : window);
