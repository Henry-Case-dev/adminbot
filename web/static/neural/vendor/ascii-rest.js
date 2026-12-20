(() => {
  var __defProp = Object.defineProperty;
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };

  // web/static/neural/vendor/ascii-rest/src/width.ts
  function cellWidth(code) {
    return code >= 4352 && (code <= 4447 || // Hangul Jamo initials
    code === 9001 || code === 9002 || code >= 11904 && code <= 42191 && code !== 12351 || // CJK radicals through Yi
    code >= 44032 && code <= 55203 || // Hangul syllables
    code >= 63744 && code <= 64255 || // CJK compatibility ideographs
    code >= 65040 && code <= 65049 || code >= 65072 && code <= 65135 || code >= 65280 && code <= 65376 || // fullwidth forms
    code >= 65504 && code <= 65510) ? 2 : 1;
  }

  // web/static/neural/vendor/ascii-rest/src/mount.ts
  function mount(el, piece, options = {}) {
    const make = typeof piece === "function" ? piece : piece.default;
    const meta14 = typeof piece === "function" ? {} : piece.meta;
    const { fps = meta14.fps ?? 30, motion = false, ...rest } = { ...meta14.options, ...options };
    const frame = make(rest);
    const { cols = 80, rows: rows2 = 24, palette, ground, cell = 2 } = meta14;
    const canvas = el instanceof HTMLCanvasElement ? el : null;
    const color = palette && canvas ? new Uint8Array(cols * rows2) : void 0;
    const rgb = (css) => css[0] === "#" ? [1, 3, 5].map((i) => parseInt(css.slice(i, i + 2), 16)) : (css.match(/[\d.]+/g) || []).map(Number);
    const dark = (css) => {
      const c = rgb(css);
      return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] < 128;
    };
    const env = () => ({ paper: canvas && ground ? !dark(ground) : dark(getComputedStyle(el).color), color });
    const reduced = !motion && typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    let t = reduced ? meta14.still ?? 0 : 0;
    let draw = () => {
      el.textContent = frame(t, env());
    };
    let ro;
    if (canvas) {
      const font = (px) => `${px}px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;
      const ctx = canvas.getContext("2d");
      const atlas = document.createElement("canvas");
      const actx = atlas.getContext("2d");
      const slots = /* @__PURE__ */ new Map();
      let w = 0, h = 0, sw = 0, sh = 0, pw = 0, ph = 0, slotW = 0, width = -1, ink = "";
      let xs = new Int32Array(0), ys = new Int32Array(0), gx = new Int32Array(0), gy = new Int32Array(0);
      let full = true;
      const drawn = new Int32Array(cols * rows2).fill(-1);
      const next = new Int32Array(cols * rows2);
      const nextColor = color && new Uint8Array(cols * rows2);
      const lastColor = color && new Uint8Array(cols * rows2);
      canvas.style.display ||= "block";
      canvas.style.width ||= "100%";
      canvas.style.aspectRatio = `${cols} / ${rows2 * cell}`;
      const size = () => {
        width = canvas.clientWidth;
        w = width * (devicePixelRatio || 1) / cols;
        h = w * cell;
        sw = Math.ceil(w);
        sh = Math.ceil(h);
        pw = sw + 2;
        ph = sh + 2;
        slotW = 2 * pw;
        canvas.width = Math.round(w * cols);
        canvas.height = Math.round(h * rows2);
        atlas.width = slotW * 32;
        atlas.height = ph * 32;
        xs = Int32Array.from({ length: cols + 1 }, (_, x) => Math.round(x * w));
        ys = Int32Array.from({ length: rows2 + 1 }, (_, y) => Math.round(y * h));
        gx = Int32Array.from({ length: cols }, (_, x) => Math.round(x * w + (w - sw) / 2));
        gy = Int32Array.from({ length: rows2 }, (_, y) => Math.round(y * h + (h - sh) / 2));
        slots.clear();
        full = true;
      };
      const glyph = (code, i) => {
        const cells = cellWidth(code);
        const key = code * 256 + i;
        let s = slots.get(key);
        if (s !== void 0) return s;
        if (slots.size === 1024) {
          actx.clearRect(0, 0, atlas.width, atlas.height);
          slots.clear();
        }
        s = slots.size;
        const x = s % 32 * slotW + 1, y = Math.floor(s / 32) * ph + 1;
        actx.font = font(cells === 1 ? w / 0.6 : w / 0.5);
        actx.textAlign = "center";
        actx.textBaseline = "middle";
        actx.fillStyle = palette ? palette[i] || palette[0] : ink;
        actx.save();
        actx.beginPath();
        actx.rect(x - 1, y - 1, cells * pw, ph);
        actx.clip();
        actx.fillText(String.fromCharCode(code), x + cells * sw / 2, y + sh / 2);
        actx.restore();
        slots.set(key, s);
        return s;
      };
      draw = () => {
        if (!palette && getComputedStyle(canvas).color !== ink) {
          ink = getComputedStyle(canvas).color;
          slots.clear();
          actx.clearRect(0, 0, atlas.width, atlas.height);
          full = true;
        }
        const text = frame(t, env());
        if (ground) ctx.fillStyle = ground;
        next.fill(-1);
        for (let k = 0, j = 0, x = 0, y = 0; k < text.length; k++) {
          const c = text.charCodeAt(k);
          if (c === 10) {
            x = j = 0;
            y++;
            continue;
          }
          const at = y * cols + j++;
          const cells = cellWidth(c);
          if (x >= cols) {
            x += cells;
            continue;
          }
          const span = Math.min(cells, cols - x);
          const base = y * cols + x;
          next[base] = c;
          for (let n = 1; n < span; n++) next[base + n] = -2;
          if (color && nextColor) nextColor[base] = color[at];
          x += cells;
        }
        if (full) {
          if (ground) ctx.fillRect(0, 0, canvas.width, canvas.height);
          else ctx.clearRect(0, 0, canvas.width, canvas.height);
          drawn.fill(-1);
        }
        for (let i = 0, y = 0, x = 0; i < next.length; i++, ++x === cols && (x = 0, y++)) {
          const c = next[i];
          if (c === -2) continue;
          if (!full && c === drawn[i] && (!color || nextColor[i] === lastColor[i])) continue;
          const x0 = xs[x], y0 = ys[y];
          const cells = c === -1 ? 1 : cellWidth(c);
          const span = Math.min(cells, cols - x);
          const cw = xs[x + span] - x0, ch = ys[y + 1] - y0;
          if (ground) ctx.fillRect(x0, y0, cw, ch);
          else ctx.clearRect(x0, y0, cw, ch);
          if (c > 32) {
            const s = glyph(c, color ? nextColor[i] : 0);
            ctx.drawImage(atlas, s % 32 * slotW + 1 + x0 - gx[x], Math.floor(s / 32) * ph + 1 + y0 - gy[y], cw, ch, x0, y0, cw, ch);
          }
        }
        drawn.set(next);
        if (color && nextColor && lastColor) lastColor.set(nextColor);
        full = false;
      };
      size();
      ro = new ResizeObserver(() => {
        if (canvas.clientWidth !== width) {
          size();
          draw();
        }
      });
      ro.observe(canvas);
    }
    draw();
    if (!fps) return () => ro?.disconnect();
    const still = matchMedia("(prefers-reduced-motion: reduce)");
    let raf = 0;
    let last = 0;
    let seen = false;
    const tick = (now) => {
      raf = requestAnimationFrame(tick);
      const dt = now - last;
      if (dt < 1e3 / fps - 2) return;
      last = now;
      t += Math.min(dt, 100) / 1e3;
      draw();
    };
    const run = () => {
      const go = seen && !document.hidden && (motion || !still.matches);
      if (go && !raf) {
        last = performance.now();
        raf = requestAnimationFrame(tick);
      } else if (!go && raf) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
    };
    const io = new IntersectionObserver((entries) => {
      seen = entries[entries.length - 1].isIntersecting;
      run();
    });
    io.observe(el);
    document.addEventListener("visibilitychange", run);
    still.addEventListener("change", run);
    return () => {
      io.disconnect();
      ro?.disconnect();
      cancelAnimationFrame(raf);
      raf = 0;
      document.removeEventListener("visibilitychange", run);
      still.removeEventListener("change", run);
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/spinners.ts
  var spinners_exports = {};
  __export(spinners_exports, {
    default: () => spinners,
    meta: () => meta
  });
  var meta = {
    name: "spinners",
    category: "ui",
    note: "twelve loading spinners side by side, each with its name",
    cols: 66,
    rows: 13,
    fps: 12,
    options: { names: [], labels: true, speed: 1 }
  };
  var QUAD = " \u2597\u2596\u2584\u259D\u2590\u259E\u259F\u2598\u259A\u258C\u2599\u2580\u259C\u259B\u2588";
  var quad = (ul, ur, ll, lr) => QUAD[ul << 3 | ur << 2 | ll << 1 | lr];
  var ping = (n, i) => i % (2 * n - 2) < n ? i % (2 * n - 2) : 2 * n - 2 - i % (2 * n - 2);
  var blank = (w, h) => Array.from({ length: h }, () => new Array(w).fill(" "));
  var rows = (g) => g.map((r) => r.join(""));
  var plot = (w, h, cells) => {
    const g = blank(w, h);
    for (const [x, y, ch] of cells) g[y][x] = ch;
    return rows(g);
  };
  var SPINNERS = [
    ["line", 2, (i) => plot(5, 3, [
      [[2, 0, "\u2502"], [2, 1, "\u2502"], [2, 2, "\u2502"]],
      [[3, 0, "\u2571"], [2, 1, "\u2571"], [1, 2, "\u2571"]],
      [[0, 1, "\u2500"], [1, 1, "\u2500"], [2, 1, "\u2500"], [3, 1, "\u2500"], [4, 1, "\u2500"]],
      [[1, 0, "\u2572"], [2, 1, "\u2572"], [3, 2, "\u2572"]]
    ][i % 4])],
    ["dots", 2, (i) => {
      const g = blank(5, 2);
      for (let d = 0; d < 3; d++) {
        const h = [0, 1, 2, 1, 0, 0, 0][(i - d * 2 + 70) % 7];
        g[h === 2 ? 0 : 1][d * 2] = h === 1 ? "\u2580" : "\u2584";
      }
      return rows(g);
    }],
    ["pipe", 2, (i) => {
      const arms = [[1, 1, 0, 1], [1, 1, 0, 0], [1, 1, 1, 0], [1, 0, 1, 0], [1, 0, 1, 1], [0, 0, 1, 1], [0, 1, 1, 1], [0, 1, 0, 1]][i % 8];
      const [u, l, r, d] = arms;
      const hub = "\u253C\u251C\u2524\u2502\u2534\u2514\u2518\u2575\u252C\u250C\u2510\u2577\u2500\u2576\u2574 "[1 - u << 3 | 1 - d << 2 | 1 - r << 1 | 1 - l];
      return plot(5, 3, [[2, 1, hub], ...u ? [[2, 0, "\u2502"]] : [], ...d ? [[2, 2, "\u2502"]] : [], ...l ? [[0, 1, "\u2500"], [1, 1, "\u2500"]] : [], ...r ? [[3, 1, "\u2500"], [4, 1, "\u2500"]] : []]);
    }],
    ["arc", 1, (i) => {
      const ring = [[0, 0, "\u256D"], [1, 0, "\u2500"], [2, 0, "\u2500"], [3, 0, "\u2500"], [4, 0, "\u256E"], [4, 1, "\u2502"], [4, 2, "\u256F"], [3, 2, "\u2500"], [2, 2, "\u2500"], [1, 2, "\u2500"], [0, 2, "\u2570"], [0, 1, "\u2502"]];
      const n = 3 + Math.round(ping(8, i) * 4 / 7);
      return plot(5, 3, [...Array(n)].map((_, k) => ring[(i + 12 - k) % 12]));
    }],
    ["bounce", 1, (i) => ["[" + " ".repeat(ping(6, i)) + "o" + " ".repeat(5 - ping(6, i)) + "]"]],
    ["clock", 3, (i) => {
      const g = [[..."\u256D\u2500\u2500\u2500\u2500\u2500\u256E"], [..."\u2502     \u2502"], [..."\u2570\u2500\u2500\u2500\u2500\u2500\u256F"]];
      const hand = [[[3, 0, "\u252C"], [3, 1, "\u2575"]], [[3, 1, "\u2576"], [4, 1, "\u2500"], [5, 1, "\u2500"], [6, 1, "\u2524"]], [[3, 1, "\u2577"], [3, 2, "\u2534"]], [[0, 1, "\u251C"], [1, 1, "\u2500"], [2, 1, "\u2500"], [3, 1, "\u2574"]]][i % 4];
      for (const [x, y, ch] of hand) g[y][x] = ch;
      return rows(g);
    }],
    ["bar", 1, (i) => {
      const level = Math.round(ping(12, i + 2) * 24 / 11);
      return [2, 1, 0].map((k) => " \u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588"[Math.max(0, Math.min(8, level - 8 * k))].repeat(3));
    }],
    ["loop", 1, (i) => {
      const path = [[0, 0], [1, 0], [2, 0], [3, 0], [4, 0], [5, 0], [5, 1], [4, 1], [3, 1], [2, 1], [1, 1], [0, 1]];
      const on = new Set([0, 1, 2, 3].map((k) => path[(i + k) % 12].join()));
      const at = (x, y) => on.has(`${x},${y}`) ? 1 : 0;
      return [[0, 2, 4].map((x) => quad(at(x, 0), at(x + 1, 0), at(x, 1), at(x + 1, 1))).join("")];
    }],
    ["scan", 1, (i) => {
      const head = ping(7, i), dir = i % 12 < 6 ? -1 : 1;
      return [[...Array(7)].map((_, x) => x === head ? "\u2588" : x === head + dir ? "\u2593" : x === head + 2 * dir ? "\u2591" : "\xB7").join("")];
    }],
    ["wave", 1, (i) => [[0, 1, 2, 3, 4, 5, 6].map((x) => "\u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588"[Math.round(3.5 + 3.5 * Math.sin((x - i) * Math.PI / 4))]).join("")]],
    ["slide", 1, (i) => ["[" + [...Array(8)].map((_, x) => x - (i % 10 - 2) >= 0 && x - (i % 10 - 2) < 3 ? "=" : " ").join("") + "]"]],
    ["orbit", 1, (i) => {
      const ring = [[1, 0], [2, 0], [3, 0], [4, 1], [3, 2], [2, 2], [1, 2], [0, 1]];
      return plot(5, 3, ring.map(([x, y], k) => [x, y, k === i % 8 ? "o" : k === (i + 7) % 8 ? "\xB0" : "\xB7"]));
    }]
  ];
  function spinners({ names = meta.options.names, labels = meta.options.labels, speed = meta.options.speed } = {}) {
    const chosen = names && names.length ? names.map((n) => SPINNERS.find((s) => s[0] === n)).filter(Boolean) : SPINNERS;
    const all = chosen === SPINNERS;
    const slot = 11, per = all ? 6 : Math.min(6, chosen.length);
    const block = labels || all ? 5 : 3;
    const cols = all ? meta.cols : per * slot;
    const height = all ? meta.rows : Math.ceil(chosen.length / per) * (block + 1) + 1;
    return (t) => {
      const grid = Array.from({ length: height }, () => new Array(cols).fill(" "));
      chosen.forEach(([name, frames, draw], n) => {
        const x0 = n % per * slot, y0 = 1 + Math.floor(n / per) * (block + 1);
        const art = draw(Math.floor(t * meta.fps * speed / frames + 1e-3));
        const top = y0 + Math.floor((3 - art.length) / 2);
        art.forEach((line, j) => {
          const left = x0 + Math.floor((slot - [...line].length) / 2);
          [...line].forEach((g, i) => grid[top + j][left + i] = g);
        });
        if (labels) [...name].forEach((g, i) => grid[y0 + 4][x0 + Math.floor((slot - name.length) / 2) + i] = g);
      });
      return grid.map((l) => l.join("")).join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/skeleton.ts
  var skeleton_exports = {};
  __export(skeleton_exports, {
    default: () => skeleton,
    meta: () => meta2
  });
  var meta2 = {
    name: "skeleton",
    category: "ui",
    note: "a loading card in shade blocks with a shimmer passing over",
    cols: 52,
    rows: 23,
    fps: 24,
    options: { lines: 3, image: true, avatar: true }
  };
  var PERIOD = 1.8;
  var START = 0.3;
  var SLANT = 0.8;
  var LEFT = 3;
  function skeleton({ lines: lines2 = 3, image = true, avatar = true, cols } = {}) {
    const rows2 = meta2.rows;
    const req = Math.floor(Number(cols));
    const width = Number.isFinite(req) && req > 0 ? Math.max(24, Math.min(meta2.cols, req)) : meta2.cols;
    const RIGHT = width - 4;
    const full = RIGHT - LEFT + 1;
    const blocks = [];
    if (avatar) {
      const runs = [];
      const ax = LEFT + 6, R3 = 3;
      for (let r = 0; r < 6; r++) {
        let c0 = -1, c1 = -1;
        for (let c = LEFT; c < Math.min(LEFT + 12, RIGHT + 1); c++) {
          let hit = 0;
          for (let j = 0; j < 4; j++)
            for (let i = 0; i < 4; i++) {
              const x = (c + 0.125 + i * 0.25 - ax) / 2, y2 = r + 0.125 + j * 0.25 - R3;
              if (x * x + y2 * y2 < R3 * R3) hit++;
            }
          if (hit >= 8) {
            if (c0 < 0) c0 = c;
            c1 = c;
          }
        }
        runs.push([r, c0, c1]);
      }
      const nameEnd = Math.min(LEFT + 32, RIGHT);
      const byEnd = Math.min(LEFT + 26, RIGHT);
      if (nameEnd >= LEFT + 15) runs.push([1, LEFT + 15, nameEnd]);
      if (byEnd >= LEFT + 15) runs.push([4, LEFT + 15, byEnd]);
      blocks.push({ h: 6, runs });
    } else {
      blocks.push({ h: 3, runs: [[0, LEFT, Math.min(LEFT + 17, RIGHT)], [2, LEFT, Math.min(LEFT + 10, RIGHT)]] });
    }
    if (image) blocks.push({ h: 6, runs: [0, 1, 2, 3, 4, 5].map((r) => [r, LEFT, RIGHT]) });
    const used = blocks.reduce((a, b) => a + b.h + 1, 0);
    const n = Math.max(0, Math.min(Math.floor(lines2) || 0, Math.floor((rows2 - 4 - used + 1) / 2)));
    if (n) {
      const runs = [];
      for (let i = 0; i < n; i++) {
        const f = i === n - 1 ? n === 1 ? 0.72 : 0.58 : [1, 0.91, 0.96, 0.87][i % 4];
        runs.push([i * 2, LEFT, LEFT + Math.max(1, Math.round(full * f)) - 1]);
      }
      blocks.push({ h: n * 2 - 1, runs });
    }
    const inner = blocks.reduce((a, b) => a + b.h, 0) + blocks.length - 1;
    const H = inner + 4;
    const top = Math.floor((rows2 - H) / 2);
    const mask = new Uint8Array(width * rows2);
    let y = top + 2;
    for (const b of blocks) {
      for (const [r, c0, c1] of b.runs) for (let c = c0; c <= c1; c++) mask[(y + r) * width + c] = 1;
      y += b.h + 1;
    }
    const base = new Array(width * rows2).fill(" ");
    const bot = top + H - 1;
    for (let c = 1; c < width - 1; c++) base[top * width + c] = base[bot * width + c] = "\u2500";
    for (let r = top + 1; r < bot; r++) base[r * width] = base[r * width + width - 1] = "\u2502";
    base[top * width] = "\u256D";
    base[top * width + width - 1] = "\u256E";
    base[bot * width] = "\u2570";
    base[bot * width + width - 1] = "\u256F";
    const mid = top + H / 2;
    const out = new Array(width * rows2);
    return (t, { paper = false } = {}) => {
      const shade = paper ? ["\u2592", "\u2591", "\xB7"] : ["\u2591", "\u2592", "\u2593"];
      const x = -12 + (t / PERIOD + START) % 1 * (width + 24);
      for (let k = 0; k < width * rows2; k++) {
        if (!mask[k]) {
          out[k] = base[k];
          continue;
        }
        const r = k / width | 0, c = k % width;
        const d = Math.abs(c + 0.5 - x - (mid - r) * SLANT);
        out[k] = shade[d < 0.5 ? 2 : d < 4.5 ? 1 : 0];
      }
      const text = [];
      for (let r = 0; r < rows2; r++) text.push(out.slice(r * width, (r + 1) * width).join(""));
      return text.join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/progress-bar.ts
  var progress_bar_exports = {};
  __export(progress_bar_exports, {
    default: () => progressBar,
    meta: () => meta3
  });
  var meta3 = {
    name: "progress bar",
    category: "ui",
    note: "five bar styles filling at uneven paces, percent at right",
    cols: 48,
    rows: 11,
    fps: 30,
    options: { labels: ["fetching", "unpacking", "indexing", "building", "linking"] }
  };
  var W = 28;
  var EIGHTHS = " \u258F\u258E\u258D\u258C\u258B\u258A\u2589";
  var HOLD = 1.1;
  var REST = 0.4;
  function mulberry32(a) {
    return () => {
      a = a + 1831565813 | 0;
      let t = Math.imul(a ^ a >>> 15, 1 | a);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  var STYLES = [
    (p, w = W) => {
      const n = Math.floor(p * (w - 2));
      return "[" + "=".repeat(n) + (n < w - 2 ? ">" + " ".repeat(w - 3 - n) : "") + "]";
    },
    (p, w = W) => {
      const e = Math.round(p * (w - 2) * 8);
      const n = e >> 3;
      return "\u2595" + "\u2588".repeat(n) + (n < w - 2 ? EIGHTHS[e & 7] + " ".repeat(w - 3 - n) : "") + "\u258F";
    },
    (p, w = W) => {
      const n = Math.floor(p * (w - 2));
      return "[" + "#".repeat(n) + ".".repeat(w - 2 - n) + "]";
    },
    (p, w = W) => {
      const lamps = Math.max(4, Math.floor(w / 2));
      const n = Math.floor(p * lamps + 1e-9);
      return ("\u2588 ".repeat(n) + "\u2591 ".repeat(lamps - n)).slice(0, w - 1) + " ";
    },
    (p, w = W) => {
      const h = Math.floor(p * w * 2);
      const n = h >> 1;
      return "\u2501".repeat(n) + (n < w ? (h & 1 ? "\u257E" : "\u2500") + "\u2500".repeat(w - 1 - n) : "");
    }
  ];
  function progressBar({ labels = meta3.options.labels, values, width, labelWidth } = {}) {
    const { cols, rows: rows2 } = meta3;
    if (Array.isArray(values) && values.length) {
      const outCols = Math.max(8, Math.min(cols, Math.round(Number(width) || cols)));
      const lw = Math.max(0, Math.min(13, labelWidth == null ? 13 : Math.round(labelWidth)));
      const styleFn = STYLES[3];
      const valTexts = values.map((item) => {
        const isNull = item.value === null || item.value === void 0 || item.value === "";
        const p = isNull ? 0 : Math.max(0, Math.min(1, (Number(item.value) || 0) / 100));
        if (item.text != null) return String(item.text);
        return isNull ? "\u2014" : String(Math.round(p * 100)) + "%";
      });
      const valW = Math.max(4, ...valTexts.map((t) => t.length));
      const wrapToWidth = (text, width2) => {
        const w = Math.max(1, Math.floor(width2));
        const src = String(text == null ? "" : text);
        const wrapped = [];
        for (const para of src.split("\n")) {
          let rest = para.replace(/^\s+/, "");
          if (!rest) {
            wrapped.push("");
            continue;
          }
          while (rest.length > w) {
            let cut = rest.lastIndexOf(" ", w);
            if (cut <= 0) cut = w;
            const part = rest.slice(0, cut).replace(/\s+$/, "");
            wrapped.push(part);
            rest = rest.slice(cut).replace(/^\s+/, "");
            if (!rest) break;
          }
          if (rest) wrapped.push(rest);
        }
        return wrapped.length ? wrapped : [""];
      };
      const texts = [];
      for (let i = 0; i < values.length; i++) {
        const item = values[i];
        const isNull = item.value === null || item.value === void 0 || item.value === "";
        const p = isNull ? 0 : Math.max(0, Math.min(1, (Number(item.value) || 0) / 100));
        const rawLabel = String(item.label || "");
        const rawPct = valTexts[i];
        const pct = rawPct.padStart(valW, " ");
        const labelTextW = lw > 0 ? Math.max(lw, rawLabel.length) : rawLabel.length;
        const labelPad = labelTextW > 0 ? rawLabel.padEnd(labelTextW, " ") + " " : "";
        const barCols = outCols - labelPad.length - 1 - valW;
        if (barCols >= 2) {
          texts.push(labelPad + styleFn(p, barCols) + " " + pct);
        } else {
          const lines2 = [];
          if (labelTextW > 0 && rawLabel.trim().length) {
            const labelCol = rawLabel.padEnd(labelTextW, " ");
            if (labelCol.length + 1 + rawPct.length <= outCols) {
              lines2.push(labelCol + " ".repeat(outCols - labelCol.length - rawPct.length) + rawPct);
            } else {
              for (const ll of wrapToWidth(rawLabel, outCols)) {
                lines2.push(ll.padEnd(outCols, " "));
              }
              for (const vl of wrapToWidth(rawPct, outCols)) {
                lines2.push(vl.padEnd(outCols, " "));
              }
            }
          } else {
            for (const vl of wrapToWidth(rawPct, outCols)) {
              lines2.push(vl.padEnd(outCols, " "));
            }
          }
          lines2.push(styleFn(p, outCols).padEnd(outCols, " "));
          for (const line of lines2) texts.push(line);
        }
      }
      const still = texts.join("\n");
      return () => still;
    }
    const ease = (x) => x * x * (3 - 2 * x);
    const bars = STYLES.map((draw, i) => ({
      draw,
      fill: [4.2, 3.4, 5.6, 3.8, 4.8][i],
      phase: [2.9, 0.7, 4.6, 1.6, 1.9][i],
      k: -1,
      knots: null
    }));
    const knotsFor = (i, k) => {
      const rand = mulberry32(i * 7919 + k * 104729 + 17);
      const legs = 4 + Math.floor(rand() * 3);
      const dt = [], dv = [];
      for (let j = 0; j < legs; j++) {
        dt.push(0.5 + rand());
        dv.push(0.2 + rand());
      }
      const st = dt.reduce((a, b) => a + b), sv = dv.reduce((a, b) => a + b);
      const out = [[0, 0]];
      let u = 0, v = 0;
      for (let j = 0; j < legs; j++) out.push([u += dt[j] / st, v += dv[j] / sv]);
      out[legs] = [1, 1];
      return out;
    };
    const progress = (bar, i, t) => {
      const cycle = bar.fill + HOLD + REST;
      const tt = t + bar.phase;
      const k = Math.floor(tt / cycle);
      const u = tt - k * cycle;
      if (u >= bar.fill + HOLD) return 0;
      if (u >= bar.fill) return 1;
      if (bar.k !== k) {
        bar.k = k;
        bar.knots = knotsFor(i, k);
      }
      const x = u / bar.fill;
      const kn = bar.knots;
      let j = 1;
      while (kn[j][0] < x) j++;
      const [u0, v0] = kn[j - 1], [u1, v1] = kn[j];
      return v0 + (v1 - v0) * ease((x - u0) / (u1 - u0));
    };
    return (t) => {
      const lines2 = [];
      for (let r = 0; r < rows2; r++) {
        const i = (r - 1) / 2;
        if (r % 2 === 0 || i >= bars.length) {
          lines2.push(" ".repeat(cols));
          continue;
        }
        const p = progress(bars[i], i, t);
        const label = String(labels[i] ?? "").slice(0, 9).padEnd(10);
        const pct = (Math.floor(p * 100) + "%").padStart(4);
        lines2.push(("  " + label + bars[i].draw(p) + "  " + pct).padEnd(cols));
      }
      return lines2.join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/digital-clock.ts
  var digital_clock_exports = {};
  __export(digital_clock_exports, {
    default: () => digitalClock,
    meta: () => meta4
  });
  var meta4 = {
    name: "digital clock",
    category: "ui",
    note: "the local time in seven-segment digits, colon blinking",
    cols: 70,
    rows: 11,
    fps: 10,
    options: { hour12: false, seconds: true, date: true },
    clock: true
  };
  var DW = 8;
  var DH = 7;
  var SEGS = [
    [0, 0, 2, DW - 3],
    [1, 2, DW - 2, DW - 1],
    [4, 5, DW - 2, DW - 1],
    [6, 6, 2, DW - 3],
    [4, 5, 0, 1],
    [1, 2, 0, 1],
    [3, 3, 2, DW - 3]
  ];
  var DIGITS = [63, 6, 91, 79, 102, 109, 125, 7, 127, 111];
  var DAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  var MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
  var DAYS_RU = ["\u0432\u043E\u0441\u043A\u0440\u0435\u0441\u0435\u043D\u044C\u0435", "\u043F\u043E\u043D\u0435\u0434\u0435\u043B\u044C\u043D\u0438\u043A", "\u0432\u0442\u043E\u0440\u043D\u0438\u043A", "\u0441\u0440\u0435\u0434\u0430", "\u0447\u0435\u0442\u0432\u0435\u0440\u0433", "\u043F\u044F\u0442\u043D\u0438\u0446\u0430", "\u0441\u0443\u0431\u0431\u043E\u0442\u0430"];
  var MONTHS_RU = ["\u044F\u043D\u0432\u0430\u0440\u044F", "\u0444\u0435\u0432\u0440\u0430\u043B\u044F", "\u043C\u0430\u0440\u0442\u0430", "\u0430\u043F\u0440\u0435\u043B\u044F", "\u043C\u0430\u044F", "\u0438\u044E\u043D\u044F", "\u0438\u044E\u043B\u044F", "\u0430\u0432\u0433\u0443\u0441\u0442\u0430", "\u0441\u0435\u043D\u0442\u044F\u0431\u0440\u044F", "\u043E\u043A\u0442\u044F\u0431\u0440\u044F", "\u043D\u043E\u044F\u0431\u0440\u044F", "\u0434\u0435\u043A\u0430\u0431\u0440\u044F"];
  function digitalClock({ hour12 = false, seconds = true, date = true, time, locale } = {}) {
    const { cols, rows: rows2 } = meta4;
    const top = date ? 1 : 2;
    const fixed = typeof time === "number" && Number.isFinite(time) ? time : null;
    const ru = String(locale || "").toLowerCase().indexOf("ru") === 0;
    const grid = Array.from({ length: rows2 }, () => new Array(cols).fill(" "));
    const digit = (x, n) => {
      const mask = n < 0 ? 0 : DIGITS[n];
      SEGS.forEach(([r0, r1, c0, c1], s) => {
        const ch = mask >> s & 1 ? "\u2588" : "\u2591";
        for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) grid[top + r][x + c] = ch;
      });
    };
    const colon = (x, on) => {
      for (const r of [2, 4]) grid[top + r][x] = grid[top + r][x + 1] = on ? "\u2588" : "\u2591";
    };
    let offset = null;
    return (t) => {
      const wall = Date.now() / 1e3;
      if (offset === null || wall - (offset + t) > 0.25 || offset + t - wall > 60) offset = wall - t;
      const secs = fixed !== null ? fixed : offset + t;
      const now = new Date(secs * 1e3);
      const on = secs - Math.floor(secs) < 0.5;
      let h = now.getHours();
      const pm = h >= 12;
      if (hour12) h = h % 12 || 12;
      const pairs = [h, now.getMinutes(), now.getSeconds()].slice(0, seconds ? 3 : 2);
      const width = pairs.length * (2 * DW + 2) + (pairs.length - 1) * 6;
      let x = Math.floor((cols - width) / 2);
      for (const row of grid) row.fill(" ");
      pairs.forEach((v, i) => {
        if (i) {
          colon(x + 2, on);
          x += 6;
        }
        digit(x, i === 0 && hour12 && v < 10 ? -1 : Math.floor(v / 10));
        digit(x + DW + 2, v % 10);
        x += 2 * DW + 2;
      });
      if (date) {
        let line = (ru ? DAYS_RU[now.getDay()] : DAYS[now.getDay()]) + " " + now.getDate() + " " + (ru ? MONTHS_RU[now.getMonth()] : MONTHS[now.getMonth()]) + " " + now.getFullYear();
        if (hour12) line += pm ? "  pm" : "  am";
        const c0 = Math.floor((cols - line.length) / 2);
        for (let i = 0; i < line.length; i++) grid[top + DH + 1][c0 + i] = line[i];
      }
      return grid.map((row) => row.join("")).join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/kotlin.ts
  var kotlin_exports = {};
  __export(kotlin_exports, {
    default: () => kotlin,
    meta: () => meta5
  });
  var meta5 = {
    name: "kotlin",
    category: "logos",
    note: "the k, in violet and pink, glinting now and then",
    cols: 56,
    rows: 28,
    fps: 30,
    options: { shine: 5 },
    // The logo's 5 colours for a light page, then for a dark one; each as drawn, then twice lighter for the glint.
    palette: [
      "#c01ae1",
      "#963df5",
      "#d124b1",
      "#ac2aec",
      "#db3683",
      "#d66aec",
      "#bb81f9",
      "#e171cc",
      "#c975f3",
      "#e87cae",
      "#ecbaf6",
      "#e0c5fc",
      "#f1bde8",
      "#e6bff9",
      "#f4c3da",
      "#c01ae1",
      "#963df5",
      "#d124b1",
      "#ac2aec",
      "#db3683",
      "#d66aec",
      "#bb81f9",
      "#e171cc",
      "#c975f3",
      "#e87cae",
      "#ecbaf6",
      "#e0c5fc",
      "#f1bde8",
      "#e6bff9",
      "#f4c3da"
    ]
  };
  var MONO = String.raw`

  88888888888888888888888888888888888888888888888888P"
  888888888888888888888888888888888888888888888888P"
  8888888888888888888888888888888888888888888888P"
  88888888888888888888888888888888888888888888P"
  888888888888888888888888888888888888888888P"
  8888888888888888888888888888888888888888P"
  88888888888888888888888888888888888888P"
  888888888888888888888888888888888888P"
  8888888888888888888888888888888888P"
  88888888888888888888888888888888P"
  888888888888888888888888888888P"
  8888888888888888888888888888P"
  88888888888888888888888888P"
  88888888888888888888888888q_
  8888888888888888888888888888q_
  888888888888888888888888888888q_
  88888888888888888888888888888888q_
  8888888888888888888888888888888888q_
  888888888888888888888888888888888888q_
  88888888888888888888888888888888888888q_
  8888888888888888888888888888888888888888q_
  888888888888888888888888888888888888888888q_
  88888888888888888888888888888888888888888888q_
  8888888888888888888888888888888888888888888888q_
  888888888888888888888888888888888888888888888888q_
  88888888888888888888888888888888888888888888888888q_

`;
  var ART = String.raw`

  88888888888888888888888888888888888888888888888888P"
  888888888888888888888888888888888888888888888888P"
  8888888888888888888888888888888888888888888888P"
  88888888888888888888888888888888888888888888P"
  888888888888888888888888888888888888888888P"
  8888888888888888888888888888888888888888P"
  88888888888888888888888888888888888888P"
  888888888888888888888888888888888888P"
  8888888888888888888888888888888888P"
  88888888888888888888888888888888P"
  888888888888888888888888888888P"
  8888888888888888888888888888P"
  88888888888888888888888888P"
  88888888888888888888888888q_
  8888888888888888888888888888q_
  888888888888888888888888888888q_
  88888888888888888888888888888888q_
  8888888888888888888888888888888888q_
  888888888888888888888888888888888888q_
  88888888888888888888888888888888888888q_
  8888888888888888888888888888888888888888q_
  888888888888888888888888888888888888888888q_
  88888888888888888888888888888888888888888888q_
  8888888888888888888888888888888888888888888888q_
  888888888888888888888888888888888888888888888888q_
  88888888888888888888888888888888888888888888888888q_

`;
  var INK = String.raw`

  0000000000000222222222222222244444444444444444444444
  00000000000000022222222222222224444444444444444444
  000000000000000002222222222222222444444444444444
  0000000000000000000222222222222222244444444444
  00000000000000000000022222222222222224444444
  000000000000000000000002222222222222222444
  3300000000000000000000000222222222222222
  33330000000000000000000000022222222222
  333333000000000000000000000002222222
  3333333300000000000000000000000222
  33333333330000000000000000000000
  333333333333000000000000000000
  3333333333333300000000000000
  1333333333333333000000000000
  111333333333333333000000000000
  11111333333333333333000000000000
  1111111333333333333333000000000000
  111111111333333333333333000000000000
  11111111111333333333333333000000000000
  1111111111111333333333333333000000000000
  111111111111111333333333333333000000000000
  11111111111111111333333333333333000000000000
  1111111111111111111333333333333333000000000000
  111111111111111111111333333333333333000000000000
  11111111111111111111111333333333333333000000000000
  1111111111111111111111111333333333333333000000000000

`;
  var START2 = 0.5;
  var PASS = 2;
  var HALF = 5;
  var LEAN = 0.9;
  var SOLID = "8dbqpPYOo0";
  var lines = (art) => art.slice(1, -1).split("\n").map((line) => line.padEnd(meta5.cols));
  function kotlin({ shine = meta5.options.shine } = {}) {
    const { cols, rows: rows2 } = meta5;
    const mono = lines(MONO), art = lines(ART), ink = lines(INK);
    const n = meta5.palette.length / 6;
    const every = shine > 0 ? Math.max(shine, PASS + 0.5) : 0;
    let lo = Infinity, hi = -Infinity;
    for (const pic of [mono, art])
      pic.forEach((line, y) => {
        for (let x = 0; x < cols; x++) if (line[x] !== " ") lo = Math.min(lo, x + LEAN * y), hi = Math.max(hi, x + LEAN * y);
      });
    const span = hi - lo + 2 * HALF;
    return (t, { paper = false, color } = {}) => {
      const pic = color ? art : mono;
      const since = t - START2;
      const at = every && since >= 0 ? lo - HALF + span * (since % every) / PASS : -Infinity;
      const out = [];
      for (let y = 0; y < rows2; y++) {
        let line = "";
        for (let x = 0; x < cols; x++) {
          let ch = pic[y][x];
          if (ch !== " ") {
            const d = Math.abs(x + LEAN * y - at);
            let k = d < HALF ? 1 - d / HALF : 0;
            k = k * k * (3 - 2 * k);
            if (k > 0.55 && SOLID.includes(ch)) ch = "/";
            if (color) color[y * cols + x] = (paper ? 0 : 3 * n) + (k > 0.6 ? 2 : k > 0.25 ? 1 : 0) * n + parseInt(ink[y][x], 36);
          }
          line += ch;
        }
        out.push(line);
      }
      return out.join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/wave-text.ts
  var wave_text_exports = {};
  __export(wave_text_exports, {
    default: () => waveText,
    meta: () => meta6
  });
  var meta6 = {
    name: "wave text",
    category: "type",
    note: "a swell running through a line of text, left to right",
    cols: 36,
    rows: 5,
    fps: 15,
    options: { text: "making waves", amp: 1.25, wavelength: 18, speed: 8, spacing: 0, settle: true }
  };
  function waveText({
    text = meta6.options.text,
    amp = meta6.options.amp,
    // rows from the level line to a crest
    wavelength = meta6.options.wavelength,
    // letters from crest to crest
    speed = meta6.options.speed,
    // letters a second the swell travels
    spacing = meta6.options.spacing,
    // blank columns between letters
    settle = meta6.options.settle
    // level water between swells, or one endless swell
  } = {}) {
    const { cols, rows: rows2 } = meta6;
    const base = (rows2 - 1) / 2;
    const A = Math.min(Math.max(Number(amp) || 0, 0), base + 0.45);
    const W3 = Math.max(Number(wavelength) || 18, 4);
    const v = Math.max(Number(speed) || 8, 0.5);
    const step = 1 + Math.max(0, Math.floor(Number(spacing) || 0));
    const chars = [...String(text)].slice(0, Math.floor((cols - 1) / step) + 1);
    const n = chars.length;
    const x0 = Math.floor((cols - (n - 1) * step - 1) / 2);
    const rise = W3 / 2, top = 1.5 * W3, pass = 2 * rise + top;
    const L = pass + n;
    const start = settle ? 0 : W3 / 4 + (n - 1) / 2;
    const envelope = (u) => {
      if (!settle) return 1;
      if (u < rise) return Math.sin(Math.PI / 2 * (u / rise)) ** 2;
      if (u < rise + top) return 1;
      if (u < pass) return Math.cos(Math.PI / 2 * ((u - rise - top) / rise)) ** 2;
      return 0;
    };
    const height = (u) => {
      const w = settle ? (u % L + L) % L : u;
      return A * envelope(w) * Math.sin(2 * Math.PI * w / W3);
    };
    return (t) => {
      const grid = Array.from({ length: rows2 }, () => new Array(cols).fill(" "));
      const s = start + t * v;
      for (let i = 0; i < n; i++) {
        if (chars[i] === " ") continue;
        const u = s - i;
        const h = height(u);
        const lift = Math.round(h);
        const x = x0 + i * step;
        grid[base - lift][x] = chars[i];
        if (lift > 0 && h < 0.7 && height(u + 0.5) > h) grid[base][x] = "\xB7";
      }
      return grid.map((r) => r.join("")).join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/scramble.ts
  var scramble_exports = {};
  __export(scramble_exports, {
    default: () => scramble,
    meta: () => meta7
  });
  var meta7 = {
    name: "scramble",
    category: "type",
    note: "phrases decoding left to right out of flickering glyphs",
    cols: 44,
    rows: 3,
    fps: 20,
    options: { phrases: ["hello, world", "decoding the signal", "nothing is lost", "see you on the other side"] }
  };
  var GLYPHS = "!<>-_\\/[]{}=+*^?#%&$@0123456789abcdefxyz";
  var OUT = 0.022;
  var IN = 0.05;
  var LEAD = 0.32;
  var HOLD2 = 1.9;
  function mulberry322(a) {
    return () => {
      a = a + 1831565813 | 0;
      let t = Math.imul(a ^ a >>> 15, 1 | a);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  function scramble({ phrases = meta7.options.phrases } = {}) {
    const { cols, rows: rows2 } = meta7;
    const list = (phrases.length ? phrases : [""]).map((p) => String(p).slice(0, cols - 4));
    const rand = mulberry322(77);
    const placed = list.map((p) => ({ text: p, x: Math.floor((cols - p.length) / 2) }));
    let at = 0;
    const steps = placed.map((to, i) => {
      const from = placed[(i + placed.length - 1) % placed.length];
      const lo = Math.min(from.x, to.x);
      const hi = Math.max(from.x + from.text.length, to.x + to.text.length);
      const out = [], settle = [];
      for (let c = lo; c < hi; c++) {
        out.push(at + (c - lo) * OUT + rand() * 0.06);
        settle.push(at + LEAD + (c - lo) * IN + rand() * 0.14);
      }
      const s = { from, to, lo, hi, out, settle, start: at };
      at = Math.max(at + LEAD, ...settle) + HOLD2;
      s.end = at;
      return s;
    });
    const period = at;
    const offset = steps[0].end - 0.7;
    const charAt = (p, c) => c >= p.x && c < p.x + p.text.length ? p.text[c - p.x] : " ";
    return (t) => {
      const now = ((t + offset) % period + period) % period;
      const s = steps.find((st) => now < st.end) || steps[0];
      const tick = Math.floor(now * 20);
      const line = new Array(cols).fill(" ");
      for (let c = 0; c < cols; c++) {
        if (c < s.lo || c >= s.hi) continue;
        const k = c - s.lo;
        const a = charAt(s.from, c), b = charAt(s.to, c);
        if (now < s.out[k]) line[c] = a;
        else if (now >= s.settle[k]) line[c] = b;
        else if (a === " " && b === " " && now < s.out[k] + 0.12) line[c] = " ";
        else {
          let h = Math.imul(c ^ Math.imul(tick, 668265261), 2654435761);
          h = Math.imul(h ^ h >>> 15, 2246822519);
          line[c] = GLYPHS[((h ^ h >>> 13) >>> 0) % GLYPHS.length];
        }
      }
      const lines2 = [];
      for (let r = 0; r < rows2; r++) lines2.push(r === rows2 >> 1 ? line.join("") : " ".repeat(cols));
      return lines2.join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts
  var heartbeat_exports = {};
  __export(heartbeat_exports, {
    default: () => heartbeat,
    meta: () => meta8
  });
  var meta8 = {
    name: "heartbeat",
    category: "data",
    note: "an ecg trace sweeping over its last pass, with a bpm readout",
    cols: 72,
    rows: 15,
    fps: 25,
    options: { bpm: 72 }
  };
  var SPEED = 25;
  var W2 = 46;
  var GAP = 4;
  var BASE = 10;
  var BEAT = [0, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 2, 1, 0];
  var R_AT = 7;
  var R_TOP = 7;
  var QRS = { [R_AT - 1]: ["\u256E", "\u2570"], [R_AT + 1]: ["\u256D", "\u256F"] };
  var FONT = [
    "###,#.#,#.#,#.#,###",
    "##.,.#.,.#.,.#.,###",
    "###,..#,###,#..,###",
    "###,..#,###,..#,###",
    "#.#,#.#,###,..#,..#",
    "###,#..,###,..#,###",
    "###,#..,###,#.#,###",
    "###,..#,..#,..#,..#",
    "###,#.#,###,#.#,###",
    "###,#.#,###,..#,###"
  ].map((d) => d.split(","));
  var HEARTS = [
    [" \u2584\u2588\u2584\u2588\u2584 ", "  \u2580\u2588\u2580  ", "       "],
    ["\u2584\u2588\u2588\u2584\u2588\u2588\u2584", " \u2580\u2588\u2588\u2588\u2580 ", "   \u2580   "],
    ["\u2584\u2588\u2588\u2584\u2588\u2588\u2584", "\u2580\u2588\u2588\u2588\u2588\u2588\u2580", "  \u2580\u2588\u2580  "]
  ];
  var JOIN = { 1100: "\u2502", "0011": "\u2500", "0110": "\u256E", 1010: "\u256F", "0101": "\u256D", 1001: "\u2570" };
  function mulberry323(a) {
    return () => {
      a = a + 1831565813 | 0;
      let t = Math.imul(a ^ a >>> 15, 1 | a);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  function heartbeat({
    bpm = meta8.options.bpm,
    series,
    value,
    label = "cpu",
    unit = "%",
    state = "unknown",
    compact = false,
    cols: compactCols
  } = {}) {
    const { cols, rows: rows2 } = meta8;
    const X0 = 2;
    const PX = X0 + W2 + 3;
    const PW = cols - PX - 1;
    const realMode = Array.isArray(series);
    const rand = mulberry323(7240);
    const beats = [-400];
    const extend = (g) => {
      while (beats[beats.length - 1] <= g) {
        const n = beats.length;
        const rate = Math.max(30, Math.min(199, bpm)) + 2.5 * Math.sin(n * 0.8) + (rand() - 0.5) * 2;
        beats.push(beats[n - 1] + SPEED * 60 / rate);
      }
    };
    const beatOf = (g) => {
      let lo = 0, hi = beats.length - 1;
      while (lo < hi) {
        const mid = lo + hi + 1 >> 1;
        if (beats[mid] <= g) lo = mid;
        else hi = mid - 1;
      }
      return lo;
    };
    const start = (n) => Math.ceil(beats[n]);
    const cut = (n) => Math.max(0, Math.min(4, BEAT.length - (start(n + 1) - start(n))));
    const phase = (n, g) => {
      const c = cut(n), pr = c + 1 >> 1;
      let k = g - start(n);
      if (k >= R_AT - 1 - pr) k += pr;
      if (k >= 12 - (c - pr)) k += c - pr;
      return k;
    };
    const level = (g) => {
      const n = beatOf(g);
      return Math.max(BEAT[phase(n, g)] ?? 0, BEAT[phase(n - 1, g)] ?? 0);
    };
    const rAt = (n) => start(n) + R_AT - (cut(n) + 1 >> 1);
    const grid = Array.from({ length: rows2 }, () => new Array(cols).fill(" "));
    const put = (r, c, s) => [...s].forEach((ch, i) => grid[r][c + i] = ch);
    if (realMode) {
      const WIDE_X0 = 1;
      const WIDE_PANEL_MIN = 20;
      const HEART_W = 7;
      const requestedCols = Math.round(Number(compactCols) || 0);
      const outCols = compact ? Math.max(20, requestedCols > 0 ? requestedCols : 36) : Math.max(32, requestedCols > 0 ? requestedCols : cols);
      const plotX0 = compact ? 0 : WIDE_X0;
      const plotRows = rows2;
      const baseRow = BASE;
      const shownValue = typeof value === "number" && Number.isFinite(value) ? value : null;
      const lbl = String(label || "cpu").slice(0, 9);
      const un = String(unit || "%").slice(0, 4);
      const metricLabel = (lbl + (un ? " " + un : "")).slice(0, 14);
      const activeState = !(state === "unknown" || state === "disabled" || state === "missing" || state === "offline" || state === "unavailable" || state === "critical");
      const digitText = shownValue == null ? "" : String(Math.max(0, Math.round(shownValue)));
      const digitStep = digitText.length > 2 ? 7 : 8;
      const digitW = digitText ? Math.max(1, (digitText.length - 1) * digitStep + 6) : 1;
      const panelW = compact ? outCols : Math.max(WIDE_PANEL_MIN, digitW, metricLabel.length, HEART_W);
      const plotW = compact ? outCols : Math.max(8, outCols - plotX0 - 3 - panelW);
      const dividerX = plotX0 + plotW + 1;
      const panelX = compact ? 0 : plotX0 + plotW + 3;
      const topR = compact ? plotRows + 1 : 2;
      const heartRow = compact ? topR + 8 : 10;
      const totalRows = compact ? topR + 12 : rows2;
      const pulseFrame = (g) => {
        extend(g + 3 * W2);
        let n = beatOf(g);
        while (n > 0 && rAt(n) > g) n--;
        while (rAt(n + 1) <= g) n++;
        const since = g - rAt(n);
        return since < 4 ? 2 : since < 9 ? 1 : 0;
      };
      return (t) => {
        const rg = Array.from({ length: totalRows }, () => new Array(outCols).fill(" "));
        const putR = (r, c, text) => {
          const t2 = String(text);
          for (let i = 0; i < t2.length; i++) {
            const cc = c + i;
            if (r >= 0 && r < totalRows && cc >= 0 && cc < outCols) rg[r][cc] = t2[i];
          }
        };
        if (!compact) {
          for (let r = 1; r < rows2 - 1; r++) {
            if (dividerX >= 0 && dividerX < outCols) rg[r][dividerX] = "\u2502";
          }
        }
        const H = 3 * W2 + 31 + Math.floor(t * SPEED);
        if (activeState) extend(H + 3 * W2);
        const head = Math.floor((t * SPEED % plotW + plotW) % plotW);
        for (let c = 0; c < plotW; c++) {
          const ahead = (c - head + plotW) % plotW;
          if (activeState && ahead > 0 && ahead <= GAP) continue;
          const x = plotX0 + c;
          if (c % 5 === 2) {
            for (let r = compact ? 2 : baseRow - 6; r < (compact ? rows2 - 2 : rows2 - 1); r += 3) {
              if (compact || r !== baseRow) rg[r][x] = "\xB7";
            }
          }
          if (!activeState) continue;
          const g = H - (head - c + plotW) % plotW;
          const k = phase(beatOf(g), g);
          if (k === R_AT) {
            const peakTop = baseRow - R_TOP;
            if (peakTop >= 0 && peakTop < plotRows) rg[peakTop][x] = "\u2577";
            for (let r = peakTop + 1; r <= baseRow; r++) {
              if (r >= 0 && r < plotRows) rg[r][x] = "\u2502";
            }
            if (baseRow + 1 >= 0 && baseRow + 1 < plotRows) rg[baseRow + 1][x] = "\u2534";
            continue;
          }
          if (QRS[k]) {
            if (baseRow >= 0 && baseRow < plotRows) rg[baseRow][x] = QRS[k][0];
            if (baseRow + 1 >= 0 && baseRow + 1 < plotRows) rg[baseRow + 1][x] = QRS[k][1];
            continue;
          }
          const a = baseRow - level(g), b = baseRow - level(g + 1);
          const top = Math.min(a, b), bot = Math.max(a, b);
          for (let r = top; r <= bot; r++) {
            if (r < 0 || r >= plotRows) continue;
            const key = `${+(r > top)}${+(r < bot)}${+(r === a)}${+(r === b)}`;
            rg[r][x] = JOIN[key] || "\u2500";
          }
        }
        if (compact) {
          for (let c = 0; c < outCols; c++) rg[plotRows][c] = "\u2500";
        }
        if (compact) {
          const lc = Math.max(0, Math.floor((outCols - metricLabel.length) / 2));
          putR(topR, lc, metricLabel);
        } else {
          const lc = panelX + Math.max(0, Math.floor((panelW - metricLabel.length) / 2));
          putR(topR, lc, metricLabel);
        }
        if (shownValue == null) {
          putR(topR + 4, panelX + Math.floor((panelW - 1) / 2), "\u2014");
        } else {
          const shown = String(Math.max(0, Math.round(shownValue)));
          const step = shown.length > 2 ? 7 : 8;
          const totalW = (shown.length - 1) * step + 6;
          let dx = panelX + Math.max(0, Math.floor((panelW - totalW) / 2));
          for (const ch of shown) {
            const f = FONT[+ch];
            if (f) {
              for (let r = 0; r < 5; r++)
                for (let c = 0; c < 3; c++)
                  if (f[r][c] === "#") {
                    putR(topR + 2 + r, dx + 2 * c, "\u2588");
                    putR(topR + 2 + r, dx + 2 * c + 1, "\u2588");
                  }
            }
            dx += step;
          }
        }
        const hf = activeState ? pulseFrame(H) : 0;
        const heartCol = panelX + Math.max(0, Math.floor((panelW - HEART_W) / 2));
        HEARTS[hf].forEach((s, i) => putR(heartRow + i, heartCol, s));
        return rg.map((row) => row.join("")).join("\n");
      };
    }
    return (t) => {
      const H = 3 * W2 + 31 + Math.floor(t * SPEED);
      extend(H + 2);
      for (const row of grid) row.fill(" ");
      put(1, X0, "ecg  ii");
      put(1, X0 + W2 - 7, "25 mm/s");
      for (let r = 1; r < rows2 - 1; r++) grid[r][PX - 2] = "\u2502";
      const head = H % W2;
      for (let c = 0; c < W2; c++) {
        const ahead = (c - head + W2) % W2;
        if (ahead > 0 && ahead <= GAP) continue;
        const x = X0 + c;
        if (c % 5 === 2) {
          for (let r = BASE - 6; r < rows2 - 1; r += 3) if (r !== BASE) grid[r][x] = "\xB7";
        }
        const g = H - (head - c + W2) % W2;
        const k = phase(beatOf(g), g);
        if (k === R_AT) {
          grid[BASE - R_TOP][x] = "\u2577";
          for (let r = BASE - R_TOP + 1; r <= BASE; r++) grid[r][x] = "\u2502";
          grid[BASE + 1][x] = "\u2534";
          continue;
        }
        if (QRS[k]) {
          grid[BASE][x] = QRS[k][0];
          grid[BASE + 1][x] = QRS[k][1];
          continue;
        }
        const a = BASE - level(g), b = BASE - level(g + 1);
        const top = Math.min(a, b), bot = Math.max(a, b);
        for (let r = top; r <= bot; r++) {
          const key = `${+(r > top)}${+(r < bot)}${+(r === a)}${+(r === b)}`;
          grid[r][x] = JOIN[key] || "\u2500";
        }
      }
      let n = beatOf(H - R_AT + 2);
      if (rAt(n) > H) n--;
      const rr = (beats[n] - beats[n - 4]) / 4;
      const shown = String(Math.round(SPEED * 60 / rr));
      put(2, PX, "hr");
      put(2, PX + PW - 3, "bpm");
      const step = shown.length > 2 ? 7 : 8;
      let dx = PX + Math.floor((PW - shown.length * step + step - 6) / 2);
      for (const ch of shown) {
        const f = FONT[+ch];
        for (let r = 0; r < 5; r++)
          for (let c = 0; c < 3; c++) if (f[r][c] === "#") grid[4 + r][dx + 2 * c] = grid[4 + r][dx + 2 * c + 1] = "\u2588";
        dx += step;
      }
      const since = H - rAt(n);
      HEARTS[since < 4 ? 2 : since < 9 ? 1 : 0].forEach((s, i) => put(10 + i, PX + Math.floor((PW - 7) / 2), s));
      return grid.map((row) => row.join("")).join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/gauge.ts
  var gauge_exports = {};
  __export(gauge_exports, {
    default: () => gauge,
    meta: () => meta9
  });
  var meta9 = {
    name: "gauge",
    category: "data",
    note: "semicircle dial, the needle overshoots each new reading",
    cols: 55,
    rows: 18,
    fps: 30,
    options: { label: "load", unit: "%", min: 0, max: 100 }
  };
  var HOLD3 = 2.6;
  var ZETA = 0.38;
  var W0 = 5.2;
  var HALF2 = [" ", "\u2580", "\u2584", "\u2588"];
  var R = 22;
  function mulberry324(a) {
    return () => {
      a = a + 1831565813 | 0;
      let t = Math.imul(a ^ a >>> 15, 1 | a);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  function gauge({ label = "load", unit = "%", min = 0, max = 100, value: fixedValue, fromValue } = {}) {
    const { cols, rows: rows2 } = meta9;
    const H = rows2 * 2;
    const CX = 27, CY = 27;
    const angleOf = (v) => Math.PI * (1 - v / 100);
    const plot2 = (buf, x, y) => {
      const c = Math.round(x), r = Math.round(y);
      if (c >= 0 && c < cols && r >= 0 && r < H) buf[c + r * cols] = 1;
    };
    const fixed = new Uint8Array(cols * H);
    for (let x = -R; x <= R; x++) plot2(fixed, CX + x, CY - Math.sqrt(R * R - x * x));
    for (let y = 0; y <= R; y++) {
      const x = Math.sqrt(R * R - y * y);
      plot2(fixed, CX - x, CY - y);
      plot2(fixed, CX + x, CY - y);
    }
    for (let v = 0; v <= 100; v += 10) {
      const a2 = angleOf(v);
      for (const r of [R - 8, R - 7]) plot2(fixed, CX + r * Math.cos(a2), CY - r * Math.sin(a2));
    }
    for (let y = -2; y <= 2; y++) for (let x = -2; x <= 2; x++) if (x * x + y * y <= 5) plot2(fixed, CX + x, CY + y);
    const text = new Array(cols * rows2).fill("");
    const put = (s, c0, r) => {
      for (let i = 0; i < s.length; i++) if (c0 + i >= 0 && c0 + i < cols) text[c0 + i + r * cols] = s[i];
    };
    const dots = new Array(cols * rows2).fill("");
    for (let v = 5; v < 100; v += 10) {
      const a2 = angleOf(v);
      dots[Math.round(CX + (R - 7.5) * Math.cos(a2)) + Math.floor((CY - (R - 7.5) * Math.sin(a2) + 0.5) / 2) * cols] = "\xB7";
    }
    const band = new Float32Array(cols * rows2).fill(NaN);
    for (let r = 0; r < rows2; r++) {
      for (let c = 0; c < cols; c++) {
        const dx = c - CX, dy = CY - (2 * r + 0.5);
        const d = Math.hypot(dx, dy);
        if (dy > -0.6 && d > R - 4.1 && d < R - 2.1) band[c + r * cols] = Math.atan2(Math.max(0, dy), dx);
      }
    }
    for (let v = 0; v <= 100; v += 20) {
      const a2 = angleOf(v);
      const s = String(Math.round(min + (max - min) * v / 100));
      const rr = v % 100 ? R + 2.5 : R;
      const x = CX + rr * Math.cos(a2) + (v % 100 ? s.length / 2 * Math.cos(a2) : 0);
      const y = v % 100 ? CY - (rr + 1) * Math.sin(a2) : CY + 3;
      put(s, Math.round(x - (s.length - 1) / 2), Math.floor((y + 0.5) / 2));
    }
    const rand = mulberry324(42);
    const fixedNum = typeof fixedValue === "number" && Number.isFinite(fixedValue) ? fixedValue : null;
    const norm = (v) => Math.max(0, Math.min(100, (v - min) / Math.max(1e-9, max - min) * 100));
    const targets = [fixedNum !== null ? norm(fixedNum) : 55];
    const fromNorm = fixedNum !== null && typeof fromValue === "number" && Number.isFinite(fromValue) ? norm(fromValue) : targets[0];
    const states = [fixedNum !== null ? [fromNorm, 0] : [30, 0]];
    let springStart = null;
    const a = ZETA * W0, w = W0 * Math.sqrt(1 - ZETA * ZETA);
    const spring = (x0, v0, T, s) => {
      const A = x0 - T, B = (v0 + a * A) / w, e = Math.exp(-a * s), c = Math.cos(w * s), n = Math.sin(w * s);
      return [T + e * (A * c + B * n), e * (-a * (A * c + B * n) + w * (-A * n + B * c))];
    };
    const value = (t) => {
      if (fixedNum !== null) {
        if (springStart === null) springStart = t;
        const dt = Math.max(0, t - springStart);
        return spring(fromNorm, 0, targets[0], dt)[0];
      }
      const k = Math.floor(t / HOLD3);
      while (targets.length <= k) {
        const last = targets[targets.length - 1];
        let next;
        do
          next = 12 + rand() * 76;
        while (Math.abs(next - last) < 22);
        states.push(spring(...states[states.length - 1], last, HOLD3));
        targets.push(next);
      }
      return spring(...states[k], targets[k], t - k * HOLD3)[0];
    };
    const px = new Uint8Array(cols * H);
    const out = new Array(cols * rows2);
    const centre = (s, r) => {
      s = s.slice(0, cols);
      const c0 = Math.round(CX + 0.5 - s.length / 2);
      for (let j = 0; j < s.length; j++) if (c0 + j >= 0 && c0 + j < cols) out[c0 + j + r * cols] = s[j];
    };
    return (t) => {
      const v = Math.max(-1, Math.min(101, value(t + HOLD3 - 0.4)));
      const an = angleOf(v);
      px.set(fixed);
      for (let r = 2; r <= R - 6; r += 0.25) plot2(px, CX + r * Math.cos(an), CY - r * Math.sin(an));
      for (let i = 0; i < cols * rows2; i++) {
        const c = i % cols, y = 2 * Math.floor(i / cols);
        const k = px[c + y * cols] | px[c + (y + 1) * cols] << 1;
        const b = band[i];
        out[i] = text[i] || (k ? HALF2[k] : dots[i] || (b === b ? b >= an - 0.02 ? "\u2593" : "\u2591" : " "));
      }
      const shown = Math.round(min + (max - min) * Math.max(0, Math.min(100, v)) / 100);
      centre(shown + (/^[%°]/.test(unit) || !unit ? unit : " " + unit), (CY >> 1) + 2);
      centre(String(label), (CY >> 1) + 3);
      const lines2 = [];
      for (let r = 0; r < rows2; r++) lines2.push(out.slice(r * cols, (r + 1) * cols).join(""));
      return lines2.join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/radar.ts
  var radar_exports = {};
  __export(radar_exports, {
    default: () => radar,
    meta: () => meta10
  });
  var meta10 = {
    name: "radar",
    category: "data",
    note: "rotating sweep with afterglow, contacts fade between passes",
    cols: 53,
    rows: 25,
    fps: 30,
    options: { range: 24, unit: "nm" }
  };
  var R2 = 19;
  var TURN = 4;
  var TRAIL = 0.8;
  var FADE = 2.4;
  var HALF3 = [" ", "\u2580", "\u2584", "\u2588"];
  var SHADE = " \u2591\u2592\u2593\u2588";
  var TAU = Math.PI * 2;
  function radar({ range = 24, unit = "nm" } = {}) {
    const { cols, rows: rows2 } = meta10;
    const CX = 26, CY = 24.5;
    const cell = (x, y) => Math.round(x) + (Math.round(y - 0.01) >> 1) * cols;
    const bearing = (x, y) => (Math.atan2(x - CX, CY - y) + TAU) % TAU;
    const back = new Array(cols * rows2).fill(" ");
    const four = (x, y, f) => {
      const c = Math.round(x), p = Math.round(y - 0.01);
      for (const [cc, pp] of [[c, p], [2 * CX - c, p], [c, 2 * CY - p], [2 * CX - c, 2 * CY - p]]) f(cc, pp);
    };
    const ring = new Uint8Array(cols * rows2 * 2);
    const plot2 = (c, p) => {
      if (c >= 0 && c < cols && p >= 0 && p < rows2 * 2) ring[c + p * cols] = 1;
    };
    const RB = R2 + 1.5;
    for (let dx = 0; dx <= RB; dx++) four(CX + dx, CY - Math.sqrt(RB * RB - dx * dx), plot2);
    for (let dy = 0.5; dy <= RB; dy++) four(CX + Math.sqrt(RB * RB - dy * dy), CY - dy, plot2);
    for (let i = 0; i < cols * rows2; i++) {
      const c = i % cols, p = 2 * Math.floor(i / cols);
      const k = ring[c + p * cols] | ring[c + (p + 1) * cols] << 1;
      if (k) back[i] = HALF3[k];
    }
    for (const rr of [R2 / 3, 2 * R2 / 3]) {
      const path = [];
      for (let i = 0; i <= 200; i++) {
        const a = Math.PI / 2 * (i / 200);
        const x = CX + rr * Math.sin(a), y = CY - rr * Math.cos(a);
        const k = [Math.round(x), Math.round(y - 0.01) >> 1];
        const last = path[path.length - 1];
        if (!last || last[0] !== k[0] || last[1] !== k[1]) path.push(k);
      }
      const kept = [path[0]];
      for (let j = 1; j < path.length; j++) {
        const p = kept[kept.length - 1], n = path[j + 1];
        if (!n || Math.abs(p[0] - n[0]) > 1 || Math.abs(p[1] - n[1]) > 1) kept.push(path[j]);
      }
      for (const [c, r] of kept) four(c, 2 * r + 0.5, (cc, pp) => back[cc + (pp >> 1) * cols] = "\xB7");
    }
    back[cell(CX, CY)] = "+";
    const put = (s, c, r) => {
      for (let i = 0; i < s.length; i++) back[c + i + r * cols] = s[i];
    };
    put("000", CX - 1, 1);
    put("180", CX - 1, rows2 - 2);
    put("270", 1, 12);
    put("090", cols - 4, 12);
    const inside = [];
    for (let r = 0; r < rows2; r++) {
      for (let c = 0; c < cols; c++) {
        const x = c, y = 2 * r + 0.5;
        if (Math.hypot(x - CX, y - CY) < R2 - 0.3) inside.push([c + r * cols, bearing(x, y)]);
      }
    }
    const shore = (b) => R2 * (0.66 + 0.09 * Math.sin(b * 5 + 0.6) + 0.05 * Math.sin(b * 13) + 2.2 * Math.max(0, Math.abs(b - 4.15) - 0.62));
    const isLand = (x, y) => {
      const b = bearing(x, y);
      return b > 3.3 && b < 5 && Math.hypot(x - CX, y - CY) > shore(b);
    };
    const land = [];
    for (const [i, b] of inside) {
      const c = i % cols, y = 2 * Math.floor(i / cols) + 0.5;
      if (!isLand(c, y)) continue;
      const edge = [[1, 0], [-1, 0], [0, 2], [0, -2]].some(([dx, dy]) => !isLand(c + dx, y + dy));
      land.push([i, b, edge]);
    }
    const tracks = [
      [1.05, -5, 1.1, 15, 2, 8],
      [3.45, 6, 0.9, -1, 2, 10],
      [5.3, 9, 1.2, 4, 1, 6],
      [2.1, -11, 0.8, -9, 1, 8],
      [0.4, 3, 1.3, -21, 1, 8],
      [4.75, 13, 0.7, 2, 1, 6]
    ].map(([h, off, v, u, size, gap]) => {
      const L = 2 * Math.sqrt(R2 * R2 - off * off) + gap;
      return { h, off, v, L, u0: u + L / 2, size };
    });
    const where = (k, t) => {
      const { h, off, v, L, u0 } = tracks[k];
      const u = ((u0 + v * t) % L + L) % L - L / 2;
      return [CX + u * Math.sin(h) + off * Math.cos(h), CY - (u * Math.cos(h) - off * Math.sin(h))];
    };
    const out = new Array(cols * rows2);
    return (t) => {
      const sweep = t / TURN * TAU % TAU;
      const ago = (b) => ((sweep - b) % TAU + TAU) % TAU / TAU * TURN;
      for (let i = 0; i < out.length; i++) out[i] = back[i];
      for (const [i, b, edge] of land) out[i] = SHADE[edge && ago(b) < 1.2 ? 2 : 1];
      for (const [i, b] of inside) {
        const a = ago(b) / TURN * TAU;
        if (a < TRAIL) out[i] = SHADE[a < 0.08 ? 3 : a < 0.3 ? 2 : Math.max(1, SHADE.indexOf(out[i]))];
      }
      let seen = 0;
      for (let k = 0; k < tracks.length; k++) {
        const [x0, y0] = where(k, t);
        const s = ago(bearing(x0, y0));
        const [x, y] = where(k, t - s);
        if (Math.hypot(x - CX, y - CY) > R2 - 1.2 || isLand(x, y)) continue;
        seen++;
        const g = Math.exp(-s / FADE);
        const ch = SHADE[g > 0.7 ? 4 : g > 0.42 ? 3 : 2];
        const i = cell(x, y);
        out[i] = ch;
        if (tracks[k].size > 1) out[i + 1] = ch;
      }
      const deg = String(Math.round(sweep * 180 / Math.PI) % 360).padStart(3, "0");
      const lines2 = [];
      for (let r = 0; r < rows2; r++) lines2.push(out.slice(r * cols, (r + 1) * cols).join(""));
      const corner = (r, l, rt) => lines2[r] = l + lines2[r].slice(l.length, cols - rt.length) + rt;
      corner(1, ` brg ${deg}\xB0`, `rng ${range} ${unit} `);
      corner(rows2 - 2, ` contacts ${seen}`, `rings ${Math.round(range / 3)} ${unit} `);
      return lines2.join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/sparkline.ts
  var sparkline_exports = {};
  __export(sparkline_exports, {
    default: () => sparkline,
    meta: () => meta11
  });
  var meta11 = {
    name: "sparkline",
    category: "data",
    note: "three live block sparklines scrolling left, values at right",
    cols: 72,
    rows: 9,
    fps: 12,
    // A series with `values` shows the newest of them, read every frame, so
    // pushing to the array moves the line; without, it plays a sample signal.
    // `lo` and `hi` fix the scale (else it fits what is shown), `unit` and
    // `digits` format the value, or pass `format` as a function. Up to five
    // series fit, spaced a row apart when there are three or fewer. Without
    // `range` the min and max columns go and the lines grow longer. `rate` is
    // samples a second, which labels the time axis.
    options: {
      series: [
        { label: "cpu", unit: "%", lo: 0, hi: 100 },
        { label: "memory", unit: " gb", lo: 1.2, hi: 3.4, digits: 1 },
        { label: "requests", unit: "/s", lo: 0, hi: 260 }
      ],
      range: true,
      rate: 4
    }
  };
  var BARS = "\u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588";
  var SLOTS = 5;
  function mulberry325(a) {
    return () => {
      a = a + 1831565813 | 0;
      let t = Math.imul(a ^ a >>> 15, 1 | a);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  var SIGNALS = [
    // Mostly idle, with bursts of work that come and go.
    (s, rand) => {
      if (s.busy > 0) s.busy--;
      else if (rand() < 0.06) s.busy = 4 + Math.floor(rand() * 9);
      s.v += ((s.busy ? 0.78 : 0.22) - s.v) * 0.55 + (rand() - 0.5) * 0.3;
      return s.v = Math.max(0.02, Math.min(0.99, s.v));
    },
    // A heap that fills unevenly and falls back when it is collected.
    (s, rand) => {
      s.v += 0.01 + rand() * 0.035;
      if (s.v > s.cap) {
        s.v = 0.1 + rand() * 0.14;
        s.cap = 0.73 + rand() * 0.22;
      }
      return s.v;
    },
    // A slow swell in traffic with jitter on every sample.
    (s, rand) => {
      const base = 0.48 + 0.27 * Math.sin(s.n++ / 14);
      s.v += (base - s.v) * 0.7 + (rand() + rand() - 1) * 0.23;
      return s.v = Math.max(0.015, Math.min(1, s.v));
    }
  ];
  function sparkline({
    series = meta11.options.series,
    range = meta11.options.range,
    rate = meta11.options.rate,
    cols: optCols = meta11.cols,
    labelWidth = 10,
    valueWidth = 7,
    rangeWidth = 5
  } = {}) {
    const { rows: rows2 } = meta11;
    const cols = Math.max(24, Math.round(+optCols || meta11.cols));
    const LW = Math.max(0, Math.round(labelWidth));
    const VW = Math.max(1, Math.round(valueWidth));
    const RW = Math.max(1, Math.round(rangeWidth));
    rate = Math.max(0.05, +rate || meta11.options.rate);
    const x0 = 2 + LW;
    const W3 = Math.max(4, cols - x0 - 2 - VW - (range ? 2 + RW + 1 + RW : 0) - 2);
    series = (series || []).slice(0, SLOTS);
    const gap = series.length <= 3 ? 2 : 1;
    const span = (Math.max(1, series.length) - 1) * gap + 1;
    const top = Math.floor((rows2 - span - 2) / 2) + 1;
    const blank2 = " ".repeat(cols);
    const fit = (s) => s.slice(0, cols).padEnd(cols);
    const header = range ? fit(" ".repeat(x0 + W3 + 2 + VW + 2) + "min".padStart(RW) + " " + "max".padStart(RW)) : blank2;
    const axis = fit(" ".repeat(x0) + (Math.round(W3 / rate) + "s ago").padEnd(W3 - 2) + "now");
    const fmt = (s, v, unit) => typeof s.format === "function" ? String(s.format(v)) : v.toFixed(s.digits ?? 0) + (unit ? s.unit ?? "" : "");
    let made, rings, states, rands;
    const reset = () => {
      made = 0;
      rings = series.map(() => new Float32Array(W3));
      rands = series.map((_, i) => mulberry325(911 + i * 7919));
      states = series.map(() => ({ v: 0.4, busy: 0, cap: 0.82, n: 0 }));
    };
    const fill = (need) => {
      if (need < made) reset();
      for (; made < need; made++)
        series.forEach((s, i) => {
          if (!s.values) rings[i][made % W3] = SIGNALS[i % SIGNALS.length](states[i], rands[i]);
        });
    };
    reset();
    const win = new Array(W3);
    return (t) => {
      fill(W3 * 2 + Math.floor(t * rate));
      const lines2 = new Array(rows2).fill(blank2);
      lines2[top - 1] = header;
      lines2[top + span] = axis;
      series.forEach((s, i) => {
        let n = 0;
        if (s.values) {
          const v = s.values;
          for (let j = Math.max(0, v.length - W3); j < v.length; j++) win[n++] = +v[j];
        } else {
          const lo2 = s.lo ?? 0, hi2 = s.hi ?? 100;
          for (let j = 0; j < W3; j++) win[n++] = lo2 + rings[i][(made + j) % W3] * (hi2 - lo2);
        }
        let min = Infinity, max = -Infinity;
        for (let j = 0; j < n; j++) if (Number.isFinite(win[j])) min = Math.min(min, win[j]), max = Math.max(max, win[j]);
        const lo = s.lo ?? min, hi = s.hi ?? (max > lo ? max : lo + 1);
        const d = hi - lo || 1;
        let bars = " ".repeat(W3 - n);
        for (let j = 0; j < n; j++) {
          if (!Number.isFinite(win[j])) bars += " ";
          else bars += BARS[Math.max(0, Math.min(7, Math.round((win[j] - lo) / d * 7)))];
        }
        const last = win[n - 1];
        const label = LW > 0 ? String(s.label ?? "").slice(0, LW - 1).padEnd(LW) : "";
        const value = (n && Number.isFinite(last) ? fmt(s, last, true) : "").padStart(VW);
        let line = "  " + label + bars + "\u258F " + value;
        if (range && min <= max) line += "  " + fmt(s, min, false).padStart(RW) + " " + fmt(s, max, false).padStart(RW);
        lines2[top + i * gap] = fit(line);
      });
      return lines2.join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/not-found.ts
  var not_found_exports = {};
  __export(not_found_exports, {
    default: () => notFound,
    meta: () => meta12
  });
  var meta12 = {
    name: "not found",
    category: "ui",
    note: "a block-letter 404 with a small ghost drifting beneath it",
    cols: 60,
    rows: 21,
    fps: 15,
    options: {
      code: "404",
      title: "page not found",
      message: "the page you asked for has moved or never existed"
    }
  };
  var FONT2 = {
    0: "###,#.#,#.#,#.#,###",
    1: "##.,.#.,.#.,.#.,###",
    2: "###,..#,###,#..,###",
    3: "###,..#,###,..#,###",
    4: "#.#,#.#,###,..#,..#",
    5: "###,#..,###,..#,###",
    6: "###,#..,###,#.#,###",
    7: "###,..#,..#,..#,..#",
    8: "###,#.#,###,#.#,###",
    9: "###,#.#,###,..#,###"
  };
  var RH = [2, 1, 2, 1, 2];
  var DW2 = 12;
  var DH2 = 8;
  var GAP2 = 4;
  var TOP = 1;
  var BODY = [
    "..####..",
    ".######.",
    "########",
    "########",
    "########",
    "########",
    "########",
    "########",
    "########"
  ];
  var HEMS = [".##..##.", "#..##..#"];
  var GW = 8;
  var EYES = [1, 5];
  var PERIOD2 = 9;
  function notFound({
    code = meta12.options.code,
    title = meta12.options.title,
    message = meta12.options.message
  } = {}) {
    const { cols, rows: rows2 } = meta12;
    const base = new Array(cols * rows2).fill(" ");
    const face = new Uint8Array(cols * rows2);
    let digits = String(code ?? "").replace(/[^0-9]/g, "").slice(0, 3).split("");
    if (!digits.length) digits = ["4", "0", "4"];
    const width = digits.length * DW2 + (digits.length - 1) * GAP2 + 1;
    const x0 = Math.floor((cols - width) / 2);
    digits.forEach((d, i) => {
      const rowsOf = FONT2[d].split(",");
      let r = TOP;
      rowsOf.forEach((bits, fr) => {
        for (let k = 0; k < RH[fr]; k++, r++)
          for (let fc = 0; fc < 3; fc++)
            if (bits[fc] === "#") for (let c = 0; c < 4; c++) face[r * cols + x0 + i * (DW2 + GAP2) + fc * 4 + c] = 1;
      });
    });
    const at = (r, c) => r >= 0 && c >= 0 && r < rows2 && c < cols && face[r * cols + c] === 1;
    for (let r = 0; r < rows2; r++)
      for (let c = 0; c < cols; c++) {
        if (at(r, c)) {
          base[r * cols + c] = "\u2588";
          continue;
        }
        const L = at(r, c - 1), U = at(r - 1, c), UL = at(r - 1, c - 1);
        base[r * cols + c] = L && U ? "\u2554" : L ? UL ? "\u2551" : "\u2557" : U ? UL ? "\u2550" : "\u255A" : UL ? "\u255D" : " ";
      }
    const put = (r, s) => {
      s = String(s).slice(0, cols);
      const c0 = Math.floor((cols - s.length) / 2);
      for (let i = 0; i < s.length; i++) base[r * cols + c0 + i] = s[i];
    };
    put(TOP + DH2 + 9, title);
    put(TOP + DH2 + 10, message);
    const BAND = (TOP + DH2 + 2) * 2 + 1;
    const px = new Uint8Array(cols * rows2 * 2);
    const out = new Array(cols * rows2);
    return (t) => {
      const ph = t / PERIOD2 * Math.PI * 2;
      const gx = Math.round(cols / 2 - GW / 2 + 18 * Math.sin(ph));
      const gy = BAND + Math.round(Math.sin(t / 1.5 * Math.PI * 2));
      const look = Math.cos(ph) >= 0 ? 1 : 0;
      px.fill(0);
      const shape = BODY.concat(HEMS[Math.floor(t * 4) % 2]);
      shape.forEach((line, y) => {
        for (let x = 0; x < GW; x++) if (line[x] === "#") px[(gy + y) * cols + gx + x] = 1;
      });
      const ey = gy + 3 >> 1 << 1;
      for (const ex of EYES) {
        const e = gx + ex;
        for (let y = 0; y < 4; y++) px[(ey + y) * cols + e] = px[(ey + y) * cols + e + 1] = 0;
        px[(ey + 3) * cols + e + look] = 1;
      }
      for (let k = 0; k < cols * rows2; k++) {
        const r = k / cols | 0, c = k % cols;
        const a = px[2 * r * cols + c], b = px[(2 * r + 1) * cols + c];
        out[k] = a && b ? "\u2588" : a ? "\u2580" : b ? "\u2584" : base[k];
      }
      const lines2 = [];
      for (let r = 0; r < rows2; r++) lines2.push(out.slice(r * cols, (r + 1) * cols).join(""));
      return lines2.join("\n");
    };
  }

  // web/static/neural/vendor/ascii-rest/src/pieces/uptime-bar.ts
  var uptime_bar_exports = {};
  __export(uptime_bar_exports, {
    default: () => uptimeBar,
    meta: () => meta13
  });
  var meta13 = {
    name: "uptime bar",
    category: "data",
    note: "60-column availability bars from real status history",
    cols: 64,
    rows: 15,
    fps: 0,
    options: { label: "\u0421\u0435\u0440\u0432\u0438\u0441" }
  };
  var BAR = ["\u2581", "\u2596", "\u258C"];
  var UNKNOWN = " ";
  function bucketState(status) {
    const s = String(status || "").toLowerCase();
    if (s === "up" || s === "ok" || s === "running") return 2;
    if (s === "degraded" || s === "warning") return 1;
    if (s === "down" || s === "fail" || s === "failed" || s === "error") return 0;
    return null;
  }
  function fmtTime(ts) {
    if (ts == null || ts === "") return "";
    const d = new Date(ts);
    if (isNaN(d.getTime())) return "";
    const dd = String(d.getDate()).padStart(2, "0");
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mi = String(d.getMinutes()).padStart(2, "0");
    return `${dd}.${mm} ${hh}:${mi}`;
  }
  function uptimeBar({ buckets, label = "\u0421\u0435\u0440\u0432\u0438\u0441", cols: colsOpt, technical = true } = {}) {
    const { rows: rows2 } = meta13;
    const cols = Math.max(24, Math.min(meta13.cols, Math.round(Number(colsOpt) || meta13.cols)));
    const list = Array.isArray(buckets) ? buckets : [];
    const barCols = list.length ? Math.min(cols, list.length) : 0;
    const states = list.map((b) => bucketState(b && b.status));
    let up = 0, down = 0, degraded = 0, unknown = 0;
    for (const st of states) {
      if (st === 2) up++;
      else if (st === 1) degraded++;
      else if (st === 0) down++;
      else unknown++;
    }
    const known = up + down + degraded;
    const pct = known ? (up + degraded * 0.5) / known * 100 : null;
    const pctText = pct == null ? "\u2014" : pct.toFixed(1) + "%";
    let bar = "";
    for (let col = 0; col < barCols; col++) {
      const from = Math.floor(col * states.length / barCols);
      const to = Math.max(from + 1, Math.floor((col + 1) * states.length / barCols));
      let hasUp = false, hasDown = false, hasDeg = false, hasKnown = false;
      for (let i = from; i < to && i < states.length; i++) {
        const st = states[i];
        if (st === 2) {
          hasUp = true;
          hasKnown = true;
        } else if (st === 1) {
          hasDeg = true;
          hasKnown = true;
        } else if (st === 0) {
          hasDown = true;
          hasKnown = true;
        }
      }
      if (hasDown) bar += BAR[0];
      else if (hasDeg && !hasUp) bar += BAR[1];
      else if (hasKnown) bar += BAR[2];
      else bar += UNKNOWN;
    }
    const first = fmtTime(list.length ? list[0].ts : void 0);
    const last = fmtTime(list.length ? list[list.length - 1].ts : void 0);
    const period = first && last ? `${first} \u2014 ${last}` : list.length ? `${list.length} \u0438\u043D\u0442\u0435\u0440\u0432\u0430\u043B\u043E\u0432` : "\u043D\u0435\u0442 \u0438\u0441\u0442\u043E\u0440\u0438\u0438";
    const line = (s) => {
      const t = String(s);
      return t.length > cols ? t.slice(0, cols) : t.padEnd(cols);
    };
    const fit = (variants) => {
      for (const v of variants) if (v.length <= cols) return v;
      return variants[variants.length - 1].slice(0, cols);
    };
    const lbl = String(label || "\u0414\u043E\u0441\u0442\u0443\u043F\u043D\u043E\u0441\u0442\u044C");
    const head = fit([
      `${lbl}: ${pctText}`,
      `${lbl.slice(0, Math.max(4, cols - pctText.length - 2))}: ${pctText}`,
      `\u0414\u043E\u0441\u0442\u0443\u043F\u043D\u043E\u0441\u0442\u044C: ${pctText}`,
      `\u0414\u043E\u0441\u0442.: ${pctText}`
    ]);
    const periodLine = fit([
      `\u043F\u0435\u0440\u0438\u043E\u0434: ${period}`,
      period,
      `${first}\u2014${last}`,
      "\u043F\u0435\u0440\u0438\u043E\u0434: \u2014"
    ]);
    const countsLine = fit([
      `\u0438\u0437\u0432\u0435\u0441\u0442\u043D\u043E: ${known} \xB7 \u043D\u0435\u0438\u0437\u0432\u0435\u0441\u0442\u043D\u043E: ${unknown}`,
      `\u0438\u0437\u0432. ${known} \xB7 \u043D\u0435\u0438\u0437\u0432. ${unknown}`,
      `\u0438\u0437\u0432.${known} \xB7 ?${unknown}`
    ]);
    const totalLine = fit([
      list.length > barCols ? `\u0438\u043D\u0442\u0435\u0440\u0432\u0430\u043B\u043E\u0432 ${list.length} \u2192 \u043A\u043E\u043B\u043E\u043D\u043E\u043A ${barCols}` : `\u0438\u043D\u0442\u0435\u0440\u0432\u0430\u043B\u043E\u0432: ${list.length}`,
      list.length > barCols ? `${list.length} \u0438\u043D\u0442. \u2192 ${barCols} \u043A\u043E\u043B.` : `\u0438\u043D\u0442\u0435\u0440\u0432\u0430\u043B\u043E\u0432: ${list.length}`,
      `${list.length}/${barCols}`
    ]);
    const lines2 = [
      line(head),
      line(periodLine),
      line(bar + " ".repeat(Math.max(0, cols - bar.length))),
      line(countsLine)
    ];
    if (technical) lines2.push(line(totalLine));
    while (lines2.length < rows2) lines2.push(" ".repeat(cols));
    return () => lines2.slice(0, rows2).join("\n");
  }

  // web/static/neural/vendor/ascii-rest/src/index.ts
  var pieces = {
    "spinners": spinners_exports,
    "skeleton": skeleton_exports,
    "progress-bar": progress_bar_exports,
    "digital-clock": digital_clock_exports,
    "kotlin": kotlin_exports,
    "wave-text": wave_text_exports,
    "scramble": scramble_exports,
    "heartbeat": heartbeat_exports,
    "gauge": gauge_exports,
    "radar": radar_exports,
    "sparkline": sparkline_exports,
    "not-found": not_found_exports,
    "uptime-bar": uptime_bar_exports
  };
  globalThis.AsciiRest = { mount, cellWidth, pieces };
})();
