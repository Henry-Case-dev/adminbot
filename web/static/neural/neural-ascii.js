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

  function mount(el, name, opts, mountOpts) {
    if (!el || !root.AsciiRest || typeof root.AsciiRest.mount !== 'function') return function () {};
    var mod = piece(name);
    if (!mod) return function () {};
    try {
      return root.AsciiRest.mount(el, mod, Object.assign({}, opts || {}, mountOpts || {}));
    } catch (e) { return function () {}; }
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
      return v && v.value != null && isFinite(Number(v.value));
    });
    if (!list.length) return '';
    var patch = {
      values: list.map(function (v) {
        return { label: v.label, value: Number(v.value) };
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
      'wave-text', 'scramble', 'heartbeat', 'gauge', 'radar', 'sparkline', 'not-found'],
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
    notFoundText: function (opts) {
      return trimBlankLines(frameText('not-found', 0, opts || {}));
    }
  };
})(typeof window === 'undefined' ? globalThis : window);
