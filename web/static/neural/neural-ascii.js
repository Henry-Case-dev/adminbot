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
    return String(text || '').replace(/^\n+/, '').replace(/\n+$/, '');
  }

  function valuesProgress(values) {
    // The original 48x11 recipe reserves blank rows around fewer bars; keep
    // the exact glyphs and only trim unused outer blank rows for density.
    return trimBlankLines(frameText('progress-bar', 0, {
      values: (values || []).map(function (v) {
        return { label: v.label, value: Number(v.value) || 0 };
      })
    }));
  }

  function sparkline(values, opts) {
    opts = opts || {};
    var vals = Array.from(values || []);
    var text = frameText('sparkline', 0, {
      series: [{
        label: opts.label || 'keys', unit: opts.unit || '', lo: opts.min, hi: opts.max,
        digits: opts.digits == null ? 2 : opts.digits,
        values: vals
      }],
      range: opts.range !== false,
      rate: opts.rate || 1
    });
    var finite = vals.filter(Number.isFinite);
    return {
      text: trimBlankLines(text),
      last: vals.length && Number.isFinite(vals[vals.length - 1]) ? vals[vals.length - 1] : null,
      min: finite.length ? Math.min.apply(null, finite) : null,
      max: finite.length ? Math.max.apply(null, finite) : null
    };
  }

  root.NeuralASCII = {
    pieceNames: ['spinners', 'skeleton', 'progress-bar', 'digital-clock', 'kotlin',
      'wave-text', 'scramble', 'heartbeat', 'gauge', 'radar', 'sparkline', 'not-found'],
    frameText: frameText,
    mount: mount,
    valuesProgress: valuesProgress,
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
