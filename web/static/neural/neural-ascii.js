/* Neural Console — ASCII presentation primitives.
 *
 * Small original adapters of the visual algorithms the owner specified for
 * ascii.rest (progress bar, discrete spinner, sparkline, 5x7 block digits,
 * gauge, trace). They format real values supplied by Vue. No demo signal
 * generator, no random telemetry, no timers here: the single NeuralScene
 * coordinator schedules any animation.
 */
(function (root) {
  'use strict';

  var BARS = '▁▂▃▄▅▆▇█';
  var clamp = function (v, lo, hi) { return Math.max(lo, Math.min(hi, v)); };

  function progress(value, width, style) {
    width = Math.max(3, Math.floor(width || 20));
    if (!Number.isFinite(value)) {
      return { text: '[' + '·'.repeat(width) + ']', value: null };
    }
    var p = clamp(value, 0, 100);
    var n = Math.floor(p * width / 100 + 1e-9);
    var pairs = {
      blocks: ['█', '░'], hash: ['#', '.'], line: ['━', '─'],
      arrow: ['=', ' '], lamps: ['■', '·']
    };
    var pair = pairs[style] || pairs.blocks;
    var fill = pair[0].repeat(n) + pair[1].repeat(width - n);
    if (style === 'arrow' && n < width) {
      fill = pair[0].repeat(n) + '>' + pair[1].repeat(width - n - 1);
    }
    return { text: '[' + fill + ']', value: p };
  }

  function spinner(t, kind) {
    var k = Math.floor(Math.max(0, t) * 12);
    if (kind === 'scan') {
      var j = k % 12;
      j = j < 7 ? j : 12 - j;
      var out = '';
      for (var i = 0; i < 7; i++) {
        out += i === j ? '█' : Math.abs(i - j) === 1 ? '▓'
          : Math.abs(i - j) === 2 ? '░' : '·';
      }
      return out;
    }
    var cycles = {
      line: ['│', '╱', '─', '╲'], dots: ['▄ ▄ ▄', '▀ ▄ ▄', '▄ ▀ ▄', '▄ ▄ ▀'],
      pipe: ['┼', '├', '┤', '┴', '┬'],
      arc: ['╭', '─', '╮', '│', '╯', '─', '╰', '│'],
      clock: ['◴', '◷', '◶', '◵'], bar: ['▁', '▃', '▅', '▇', '█', '▇', '▅', '▃'],
      loop: ['▘▖', '▝▖', '▝▗', '▘▗'],
      slide: ['[===   ]', '[ ===  ]', '[  === ]', '[   ===]'],
      orbit: ['o···', '·o··', '··o·', '···o']
    };
    var arr = cycles[kind] || cycles.line;
    return arr[k % arr.length];
  }

  function sparkline(values, opts) {
    opts = opts || {};
    var width = opts.width || 26;
    var raw = Array.from(values || []).slice(-width);
    var finite = raw.filter(Number.isFinite);
    if (!finite.length) {
      return { text: ' '.repeat(width), last: null, min: null, max: null };
    }
    var actualMin = Math.min.apply(null, finite);
    var actualMax = Math.max.apply(null, finite);
    var lo = Number.isFinite(opts.min) ? opts.min : actualMin;
    var hi = Number.isFinite(opts.max) ? opts.max : actualMax;
    var text = raw.map(function (v) {
      return Number.isFinite(v)
        ? BARS[clamp(Math.round((v - lo) / (hi - lo || 1) * 7), 0, 7)]
        : ' ';
    }).join('').padStart(width, ' ');
    var last = raw.length && Number.isFinite(raw[raw.length - 1])
      ? raw[raw.length - 1] : null;
    return { text: text, last: last, min: actualMin, max: actualMax };
  }

  var DIGITS = [
    '###,#.#,#.#,#.#,###', '.#.,##.,.#.,.#.,###', '###,..#,###,#..,###',
    '###,..#,###,..#,###', '#.#,#.#,###,..#,..#', '###,#..,###,..#,###',
    '###,#..,###,#.#,###', '###,..#,..#,..#,..#', '###,#.#,###,#.#,###',
    '###,#.#,###,..#,###'
  ].map(function (x) { return x.split(','); });

  function blockDigits(text) {
    var chars = String(text).split('');
    var rows = [];
    for (var r = 0; r < 5; r++) {
      var line = '';
      for (var i = 0; i < chars.length; i++) {
        var ch = chars[i];
        if (ch === ':') {
          line += (r === 1 || r === 3) ? '██' : '  ';
        } else if (ch === '.') {
          line += r === 4 ? '██' : '  ';
        } else if (ch === '-') {
          line += r === 2 ? '██████' : '      ';
        } else if (/^[0-9]$/.test(ch)) {
          line += DIGITS[Number(ch)][r].replace(/#/g, '██').replace(/\./g, '  ');
        } else if (ch === ' ') {
          line += '  ';
        } else {
          line += '  ';
        }
        line += ' ';
      }
      rows.push(line);
    }
    return rows.join('\n');
  }

  function digitalClock(date, seconds) {
    try {
      return new Intl.DateTimeFormat('ru-RU', {
        hour: '2-digit', minute: '2-digit',
        second: seconds ? '2-digit' : undefined, hourCycle: 'h23'
      }).format(date || new Date());
    } catch (e) { return '--:--'; }
  }

  function scramble(text, t, duration) {
    var src = Array.from(String(text));
    var d = duration == null ? 0.32 : duration;
    var p = d > 0 ? clamp(t / d, 0, 1) : 1;
    var glyphs = '!<>-_\\/[]{}=+*^?#%&0123456789';
    return src.map(function (ch, i) {
      if (ch === ' ' || p >= 1 || i / src.length < p) return ch;
      var x = (Math.imul(i + 1, 2654435761) ^
               Math.imul(Math.floor(t * 20) + 1, 2246822519)) >>> 0;
      return glyphs[x % glyphs.length];
    }).join('');
  }

  function gauge(value, min, max) {
    if (!Number.isFinite(value) || !(max > min)) return null;
    var p = clamp((value - min) / (max - min), 0, 1);
    var angle = Math.PI * (1 - p);
    return {
      p: p, angle: angle, value: value,
      needle: [50 + 36 * Math.cos(angle), 47 - 36 * Math.sin(angle)]
    };
  }

  function trace(values, opts) {
    opts = opts || {};
    var width = opts.width || 240;
    var height = opts.height || 80;
    var min = opts.min || 0;
    var max = opts.max == null ? 100 : opts.max;
    if (!(max > min)) return '';
    var arr = Array.from(values || []);
    var d = '';
    var open = false;
    arr.forEach(function (v, i) {
      if (!Number.isFinite(v)) { open = false; return; }
      var x = i * width / Math.max(1, arr.length - 1);
      var y = height * (1 - clamp((v - min) / (max - min), 0, 1));
      d += (open ? 'L' : 'M') + x.toFixed(2) + ' ' + y.toFixed(2) + ' ';
      open = true;
    });
    return d.trim();
  }

  root.NeuralASCII = {
    progress: progress, spinner: spinner, sparkline: sparkline,
    blockDigits: blockDigits, digitalClock: digitalClock,
    scramble: scramble, gauge: gauge, trace: trace
  };
})(typeof window === 'undefined' ? globalThis : window);
