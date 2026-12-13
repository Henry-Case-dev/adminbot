/* Neural Console — single owner of the decorative scene.
 *
 * Owns exactly one continuous animation loop for:
 *   • Thread light  — procedural black/white smoke + diagonal hatch/halftone
 *                     (WebGL2 two-pass; Canvas2D fallback; 120 s periodic cycle)
 *   • Prisma Brain  — pre-rendered 3D rotation atlas, deliberately ~8 fps
 *   • VHS           — CSS scanlines/grain/tracking overlay (no DOM capture)
 *   • Particle Scroll — scroll-bound assembly on real section geometry
 *   • Decrypt Reveal  — short glyph/frontier overlay on route/section/modal
 *   • Particle Select — trigger → menu → value particle trajectory
 *
 * It never reads or writes product data, never blocks input, and stops when
 * hidden, offscreen, reduced-motion or quality "off" requires it.
 */
(function (root) {
  'use strict';

  var STATE = {
    inst: null
  };
  // One decoded brain atlas shared by scene instances (route switches must
  // not pay the decode cost again or show an empty frame).
  var ATLAS = null;
  var ATLAS_READY = false;
  var ATLAS_WAITERS = [];

  var NEURAL_CHARS = '0123456789#%&@$*+=<>/\\|';
  var VERSION = 5;

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function rand(seed) {
    var x = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
    return x - Math.floor(x);
  }

  // ── WebGL helpers ────────────────────────────────────────────────────────
  function compile(gl, type, src) {
    var sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      var log = gl.getShaderInfoLog(sh);
      gl.deleteShader(sh);
      throw new Error('shader: ' + log);
    }
    return sh;
  }
  function program(gl, vs, fs) {
    var p = gl.createProgram();
    var v = compile(gl, gl.VERTEX_SHADER, vs);
    var f = compile(gl, gl.FRAGMENT_SHADER, fs);
    gl.attachShader(p, v);
    gl.attachShader(p, f);
    gl.linkProgram(p);
    gl.deleteShader(v);
    gl.deleteShader(f);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
      throw new Error('link: ' + gl.getProgramInfoLog(p));
    }
    return p;
  }

  var VS = [
    '#version 300 es',
    'in vec2 aPos; out vec2 vUv;',
    'void main(){ vUv = aPos * 0.5 + 0.5;',
    '  gl_Position = vec4(aPos, 0.0, 1.0); }'
  ].join('\n');

  var SMOKE_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 vUv; out vec4 outColor;',
    'uniform float uPhase;',
    'uniform float uTime;',
    'uniform vec2 uRes;',
    'uniform vec2 uMouse;',
    'uniform float uMouseOn;',
    'float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21));',
    '  p += dot(p, p + 45.32); return fract(p.x * p.y); }',
    'float noise(vec2 p){ vec2 i = floor(p), f = fract(p);',
    '  f = f * f * (3.0 - 2.0 * f);',
    '  float a = hash(i), b = hash(i + vec2(1.0, 0.0));',
    '  float c = hash(i + vec2(0.0, 1.0)), d = hash(i + vec2(1.0, 1.0));',
    '  return mix(mix(a, b, f.x), mix(c, d, f.x), f.y); }',
    'float fbm(vec2 p){ float v = 0.0, a = 0.5;',
    '  for (int i = 0; i < 4; i++){ v += a * noise(p);',
    '    p = p * 2.03 + vec2(1.7, 9.2); a *= 0.5; } return v; }',
    'void main(){',
    '  vec2 uv = vUv * vec2(uRes.x / uRes.y, 1.0) * 3.1;',
    '  vec2 warp = vec2(sin(uPhase) * 0.62 + sin(uPhase * 2.0) * 0.18,',
    '                   cos(uPhase) * 0.62 + cos(uPhase * 3.0) * 0.12);',
    '  vec2 q = vec2(fbm(uv + warp), fbm(uv + warp + vec2(5.2, 1.3)));',
    '  vec2 r = vec2(fbm(uv + 3.6 * q + vec2(1.7, 9.2) + warp * 1.3),',
    '                fbm(uv + 3.6 * q + vec2(8.3, 2.8) - warp * 1.1));',
    '  float f = fbm(uv + 4.1 * r + warp * 0.8);',
    '  float cloud = fbm(uv * 0.58 + warp * 0.45 + vec2(3.1, 7.7));',
    '  float shimmer = fbm(uv * 5.0 + vec2(sin(uPhase * 3.0), cos(uPhase * 3.0)) * 0.5);',
    '  float l = f * 0.72 + shimmer * 0.28;',
    '  l = clamp((l - 0.37) * 3.1 + 0.28, 0.0, 1.0);',
    '  float mask = smoothstep(0.30, 0.72, cloud);',
    '  l *= 0.25 + 0.75 * mask;',
    '  vec2 m = (uMouse - 0.5) * vec2(uRes.x / uRes.y, 1.0);',
    '  vec2 d = (vUv - 0.5) * vec2(uRes.x / uRes.y, 1.0) - m;',
    '  l += uMouseOn * 0.16 * exp(-dot(d, d) * 7.0);',
    '  l = clamp(l, 0.0, 1.0);',
    '  outColor = vec4(l, l, l, 1.0);',
    '}'
  ].join('\n');

  var HATCH_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 vUv; out vec4 outColor;',
    'uniform sampler2D uSmoke;',
    'uniform vec2 uCssRes;',
    'uniform float uScale;',
    'float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21));',
    '  p += dot(p, p + 45.32); return fract(p.x * p.y); }',
    'void main(){',
    '  float l = texture(uSmoke, vUv).r;',
    '  vec2 p = gl_FragCoord.xy / uScale;',
    '  float freq = 1.0 / 6.5;',
    '  float d1 = abs(fract((p.x + p.y) * freq + l * 1.35) - 0.5);',
    '  float line = 1.0 - smoothstep(0.05, 0.20, d1);',
    '  float d2 = abs(fract((p.x - p.y) * freq * 0.62 + l * 0.6) - 0.5);',
    '  float cross = 1.0 - smoothstep(0.04, 0.22, d2);',
    '  float dens = pow(clamp(l, 0.0, 1.0), 1.55);',
    '  float ink = line * smoothstep(0.22, 0.72, dens)',
    '           + cross * 0.34 * smoothstep(0.62, 1.0, dens);',
    '  vec2 q = fract(p / 9.0) - 0.5;',
    '  float hd = 1.0 - smoothstep(0.16, 0.34, length(q));',
    '  ink = max(ink, hd * smoothstep(0.34, 0.78, dens) * 0.8);',
    '  float grain = hash(floor(p / 2.0)) * 0.08;',
    '  vec3 col = vec3(0.86, 0.88, 0.91) * clamp(ink + grain * ink, 0.0, 1.0);',
    '  outColor = vec4(col, 1.0);',
    '}'
  ].join('\n');

  function Scene(rootEl) {
    this.root = rootEl;
    this.quality = 'auto';
    this.reduced = false;
    this.vhs = true;
    this.visible = true;
    this.running = false;
    this.raf = 0;
    this.last = 0;
    this.frameTimes = [];
    this.slowSince = 0;
    this.fastSince = 0;
    this.gl = null;
    this.glLost = false;
    this.progs = {};
    this.buf = null;
    this.smokeTex = null;
    this.fbo = null;
    this.atlas = null;
    this.brainFrame = 0;
    this.brainLast = 0;
    this.brainVisible = true;
    this.scrollEls = [];
    this.scrollDirty = false;
    this.overlays = [];
    this.selectBursts = [];
    this.decrypts = [];
    this.stats = {
      mode: 'auto', backend: 'none', avgMs: 0, p95Ms: 0,
      frames: 0, brainFps: 0, startedAt: Date.now()
    };
    this._onScroll = this._onScroll.bind(this);
    this._onResize = this._onResize.bind(this);
    this._onVisibility = this._onVisibility.bind(this);
    this._onPointer = this._onPointer.bind(this);
    this._onContextLost = this._onContextLost.bind(this);
    this._onContextRestored = this._onContextRestored.bind(this);
    this._tick = this._tick.bind(this);
    this.mouse = [0.5, 0.5, 0];
  }

  Scene.prototype.init = function () {
    var self = this;
    this.bgCanvas = this.root.querySelector('canvas[data-neural-bg]');
    this.bg = this.bgCanvas ? this.bgCanvas.parentNode : null;
    this.brainCanvas = this.root.querySelector('[data-neural-brain]');
    if (!this.bgCanvas) {
      this.bgCanvas = document.createElement('canvas');
      this.bgCanvases = null;
    }
    this.cssW = 1;
    this.cssH = 1;
    this.dpr = 1;
    this.threadOk = false;
    this._reducedQuery = null;
    try {
      this._reducedQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
      this.reduced = this._reducedQuery.matches;
      if (this._reducedQuery.addEventListener) {
        this._reducedQuery.addEventListener('change', this._onReduced = function (e) {
          self.reduced = e.matches;
          self._applyMode();
        });
      }
    } catch (e) { /* no matchMedia */ }
    this._resize();
    this._initThread();
    this._initBrain();
    if (this.bgCanvas && this.bgCanvas.addEventListener) {
      this.bgCanvas.addEventListener('webglcontextlost', this._onContextLost, false);
      this.bgCanvas.addEventListener('webglcontextrestored',
                                     this._onContextRestored, false);
    }
    window.addEventListener('resize', this._onResize, { passive: true });
    window.addEventListener('orientationchange', this._onResize, { passive: true });
    document.addEventListener('visibilitychange', this._onVisibility);
    this._applyMode();
    if (this.bgCanvas) {
      this.bgCanvas.addEventListener('pointermove', this._onPointer, { passive: true });
      this.bgCanvas.addEventListener('pointerleave', this._onPointer, { passive: true });
    }
    this._observeBrain();
    return this;
  };

  Scene.prototype._resize = function () {
    var r = this.root.getBoundingClientRect();
    this.cssW = Math.max(1, Math.round(r.width || window.innerWidth));
    this.cssH = Math.max(1, Math.round(r.height || window.innerHeight));
    this.dpr = Math.min(1.35, window.devicePixelRatio || 1);
    if (this.bgCanvas) {
      // Decorative hatch at a fraction of CSS resolution: UI text is native
      // DOM, and the background keeps its visible cell size without DPR cost.
      var bgScale = this._mode() === 'light' ? 0.55 : 0.72;
      var w = Math.round(this.cssW * bgScale);
      var h = Math.round(this.cssH * bgScale);
      if (this.bgCanvas.width !== w || this.bgCanvas.height !== h) {
        this.bgCanvas.width = w;
        this.bgCanvas.height = h;
        this.bgCanvas.style.width = this.cssW + 'px';
        this.bgCanvas.style.height = this.cssH + 'px';
        this._resizeTargets();
      }
    }
    for (var i = 0; i < this.scrollEls.length; i++) {
      this._sizeScrollOverlay(this.scrollEls[i]);
    }
  };

  Scene.prototype._onResize = function () {
    var self = this;
    if (this._resizeTimer) clearTimeout(this._resizeTimer);
    this._resizeTimer = setTimeout(function () {
      self._resize();
      self._renderStatic();
    }, 120);
  };

  Scene.prototype._onVisibility = function () {
    this.visible = !document.hidden;
    if (this.visible) {
      this.last = 0;
      this._wake();
    } else {
      this._cancel();
      // leave a static frame, no continuous work
      this._renderStatic();
    }
  };

  Scene.prototype._onPointer = function (e) {
    if (this.quality === 'light' || this.reduced || this._mode() === 'off') return;
    if (e.type === 'pointerleave') {
      this.mouse[2] = 0;
      return;
    }
    this.mouse[0] = e.clientX / Math.max(1, this.cssW);
    this.mouse[1] = 1 - e.clientY / Math.max(1, this.cssH);
    this.mouse[2] = 1;
  };

  Scene.prototype._onContextLost = function (e) {
    e.preventDefault();
    this.glLost = true;
    this.threadOk = false;
    if (this.root) this.root.setAttribute('data-gl-lost', '1');
    if (this.bgCanvas) this.bgCanvas.classList.add('is-lost');
    this._clearTransitions();
    // WebGL may restore; until then the CSS static hatch fallback is shown.
    this._wake();
  };

  Scene.prototype._onContextRestored = function () {
    this.glLost = false;
    if (this.root) this.root.removeAttribute('data-gl-lost');
    if (this.bgCanvas) this.bgCanvas.classList.remove('is-lost');
    try {
      this._initThread();
      this._applyMode();
    } catch (e) {
      this._fallbackThread(true);
    }
  };

  // ── Thread light ─────────────────────────────────────────────────────────
  Scene.prototype._initThread = function () {
    var self = this;
    if (this.reduced) { this._fallbackThread(true); return; }
    var canvas = this.bgCanvas;
    if (!canvas || !canvas.getContext) { this._fallbackThread(true); return; }
    var gl = null;
    try {
      gl = canvas.getContext('webgl2', {
        alpha: false, antialias: false, depth: false, stencil: false,
        powerPreference: 'low-power', preserveDrawingBuffer: false
      });
    } catch (e) { gl = null; }
    if (!gl) { this._fallbackThread(true); return; }
    this.gl = gl;
    try {
      this.progs.smoke = program(gl, VS, SMOKE_FS);
      this.progs.hatch = program(gl, VS, HATCH_FS);
    } catch (e) {
      this._fallbackThread(true);
      return;
    }
    this.buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([
      -1, -1, 3, -1, -1, 3
    ]), gl.STATIC_DRAW);
    this.smokeTex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this.smokeTex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    this.fbo = gl.createFramebuffer();
    this.threadOk = true;
    this.stats.backend = 'webgl2';
    this._resizeTargets();
    this._renderStatic();
  };

  Scene.prototype._resizeTargets = function () {
    var gl = this.gl;
    if (!gl || !this.threadOk) return;
    var scale = this._mode() === 'light' ? 0.20 : 0.30;
    var sw = Math.max(32, Math.round(this.cssW * scale * Math.min(1.15, this.dpr)));
    var sh = Math.max(32, Math.round(this.cssH * scale * Math.min(1.15, this.dpr)));
    if (this._sw === sw && this._sh === sh) return;
    this._sw = sw; this._sh = sh;
    gl.bindTexture(gl.TEXTURE_2D, this.smokeTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, sw, sh, 0, gl.RGBA,
                  gl.UNSIGNED_BYTE, null);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0,
                            gl.TEXTURE_2D, this.smokeTex, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  };

  Scene.prototype._renderGL = function (time) {
    var gl = this.gl;
    if (!gl || !this.threadOk) return;
    var phase = (time % 120) / 120 * Math.PI * 2;
    var p = this.progs.smoke;
    gl.useProgram(p);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo);
    gl.viewport(0, 0, this._sw || 1, this._sh || 1);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
    var loc = gl.getAttribLocation(p, 'aPos');
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    gl.uniform1f(gl.getUniformLocation(p, 'uPhase'), phase);
    gl.uniform1f(gl.getUniformLocation(p, 'uTime'), time);
    gl.uniform2f(gl.getUniformLocation(p, 'uRes'),
                 this._sw || 1, this._sh || 1);
    gl.uniform2f(gl.getUniformLocation(p, 'uMouse'),
                 this.mouse[0], this.mouse[1]);
    gl.uniform1f(gl.getUniformLocation(p, 'uMouseOn'),
                 this.mouse[2] && this._mode() !== 'light' ? 1 : 0);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    var h = this.progs.hatch;
    gl.useProgram(h);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, this.bgCanvas.width, this.bgCanvas.height);
    gl.bindTexture(gl.TEXTURE_2D, this.smokeTex);
    gl.uniform1i(gl.getUniformLocation(h, 'uSmoke'), 0);
    gl.uniform2f(gl.getUniformLocation(h, 'uCssRes'),
                 this.cssW, this.cssH);
    gl.uniform1f(gl.getUniformLocation(h, 'uScale'),
                 this.bgCanvas.height / Math.max(1, this.cssH));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };

  Scene.prototype._fallbackThread = function (once) {
    var self = this;
    this.threadOk = false;
    this.stats.backend = 'canvas2d';
    if (!this.bgCanvas) return;
    // If a WebGL context was created on this canvas, a 2D context cannot be
    // obtained from it. Replace the element with a fresh canvas.
    if (this.gl) {
      try { this.gl.getExtension('WEBGL_lose_context') &&
        this.gl.getExtension('WEBGL_lose_context').loseContext(); } catch (e) {}
      var fresh = this.bgCanvas.cloneNode(false);
      this.bgCanvas.parentNode.replaceChild(fresh, this.bgCanvas);
      this.bgCanvas = fresh;
      this.gl = null;
      this._ctx2d = null;
    }
    this._ensure2d();
    this._render2d(performance.now() / 1000);
    this._wake();
  };

  Scene.prototype._ensure2d = function () {
    if (!this.bgCanvas || this._ctx2d) return;
    try {
      this._ctx2d = this.bgCanvas.getContext('2d');
    } catch (e) { this._ctx2d = null; }
    if (this._ctx2d) {
      this._buf = document.createElement('canvas');
      this._bufCtx = this._buf.getContext('2d');
    }
  };

  // Coarse procedural field + screen-space hatch. Deliberately low-res: the
  // compatible path should preserve the character, not cost a CPU frame.
  Scene.prototype._render2d = function (time) {
    var ctx = this._ctx2d;
    if (!ctx) return;
    var bw = Math.max(120, Math.round(this.cssW * 0.24));
    var bh = Math.max(80, Math.round(this.cssH * 0.24));
    if (!this._buf || this._buf.width !== bw || this._buf.height !== bh) {
      this._buf.width = bw; this._buf.height = bh;
    }
    var bctx = this._bufCtx;
    var img = bctx.createImageData(bw, bh);
    var phase = (time % 120) / 120 * Math.PI * 2;
    var warpX = Math.sin(phase) * 0.75 + Math.sin(phase * 2) * 0.2;
    var warpY = Math.cos(phase) * 0.75 + Math.cos(phase * 3) * 0.15;
    var m = this.mouse;
    for (var y = 0; y < bh; y++) {
      for (var x = 0; x < bw; x++) {
        var u = x / bw * 3.1, v = y / bh * 3.1 * (this.cssH / this.cssW);
        var q1 = valueNoise(u + warpX, v + warpY);
        var q2 = valueNoise(u + 5.2 + warpX, v + 1.3 + warpY);
        var r1 = valueNoise(u + q1 * 3.6 + 1.7 + warpX * 1.2,
                            v + q1 * 3.6 + 9.2);
        var r2 = valueNoise(u + q2 * 3.6 + 8.3, v + q2 * 3.6 + 2.8 - warpY);
        var f = valueNoise(u + r1 * 4.1 + r2 * 2.0, v + r2 * 4.1 - r1);
        var l = clamp((f - 0.36) * 2.3 + 0.45, 0, 1);
        var dx = x / bw - m[0], dy = 1 - y / bh - m[1];
        l += m[2] ? 0.16 * Math.exp(-(dx * dx + dy * dy) * 7) : 0;
        l = clamp(l, 0, 1);
        var px = x * 6.5, py = y * 6.5;
        var d1 = Math.abs(((px + py) / 6.5 + l * 1.35) % 1 - 0.5);
        var line = d1 > 0.42 ? 0 : 1 - d1 / 0.42;
        var ink = line * clamp((l - 0.18) / 0.7, 0, 1);
        var d2 = Math.abs(((px - py) / 10.5 + l * 0.6) % 1 - 0.5);
        ink = Math.max(ink, (d2 > 0.45 ? 0 : (1 - d2 / 0.45)) * 0.35 *
                             clamp((l - 0.4) / 0.5, 0, 1));
        var c = Math.round(219 * ink);
        var o = (y * bw + x) * 4;
        img.data[o] = c; img.data[o + 1] = c + 2; img.data[o + 2] = c + 5;
        img.data[o + 3] = 255;
      }
    }
    bctx.putImageData(img, 0, 0);
    ctx.clearRect(0, 0, this.bgCanvas.width, this.bgCanvas.height);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(this._buf, 0, 0, this.bgCanvas.width, this.bgCanvas.height);
  };

  function valueNoise(x, y) {
    var xi = Math.floor(x), yi = Math.floor(y);
    var xf = x - xi, yf = y - yi;
    var u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    var a = rand(xi + yi * 57), b = rand(xi + 1 + yi * 57);
    var c = rand(xi + (yi + 1) * 57), d = rand(xi + 1 + (yi + 1) * 57);
    return lerp(lerp(a, b, u), lerp(c, d, u), v);
  }

  // ── Brain ────────────────────────────────────────────────────────────────
  Scene.prototype._initBrain = function () {
    var self = this;
    if (!this.brainCanvas) return;
    var c = this.brainCanvas;
    c.width = 320;
    c.height = 280;
    this.brainCtx = c.getContext('2d');
    this._loadAtlas();
  };

  Scene.prototype._loadAtlas = function () {
    if (ATLAS_READY && ATLAS) {
      this.atlas = ATLAS;
      this.atlasReady = true;
      this._drawBrain(0, true);
      return;
    }
    if (this._atlasWaiter) return;
    this._atlasWaiter = true;
    if (!ATLAS) {
      ATLAS = new Image();
      ATLAS.decoding = 'async';
      ATLAS.onload = function () {
        ATLAS_READY = true;
        for (var i = 0; i < ATLAS_WAITERS.length; i++) {
          var w = ATLAS_WAITERS[i];
          if (w) {
            w.atlas = ATLAS;
            w.atlasReady = true;
            w._drawBrain(0, true);
          }
        }
        ATLAS_WAITERS = [];
      };
      ATLAS.onerror = function () {
        for (var i = 0; i < ATLAS_WAITERS.length; i++) {
          if (ATLAS_WAITERS[i]) ATLAS_WAITERS[i].atlasReady = false;
        }
        ATLAS_WAITERS = [];
      };
      ATLAS.src = '/static/neural/brain/prisma-atlas.png?v=' + VERSION;
    }
    this.atlas = ATLAS;
    this.atlasReady = false;
    ATLAS_WAITERS.push(this);
    this._drawBrain(0, true);
  };

  Scene.prototype.attachBrain = function () {
    var c = this.root.querySelector('[data-neural-brain]');
    if (!c) return;
    if (c !== this.brainCanvas) {
      this.brainCanvas = c;
      c.width = 320;
      c.height = 280;
      this.brainCtx = c.getContext('2d');
      if (this._brainIO) this._brainIO.disconnect();
      this._observeBrain();
    }
    if (!this.atlas) this._loadAtlas();
    this._drawBrain(performance.now() / 1000, true);
    this._wake();
  };

  Scene.prototype._observeBrain = function () {
    var self = this;
    if (!this.brainCanvas || typeof IntersectionObserver !== 'function') return;
    this._brainIO = new IntersectionObserver(function (entries) {
      for (var i = 0; i < entries.length; i++) {
        self.brainVisible = entries[i].isIntersecting;
      }
      self._wake();
    }, { rootMargin: '80px' });
    this._brainIO.observe(this.brainCanvas);
  };

  Scene.prototype._drawBrain = function (time, force) {
    var ctx = this.brainCtx;
    if (!ctx) return;
    if (!this.atlasReady) {
      ctx.clearRect(0, 0, 320, 280);
      return;
    }
    if (this.reduced || this._mode() === 'off') {
      this.brainFrame = 0;
    } else {
      var tri = Math.floor((time * 8) % 64);
      this.brainFrame = tri < 32 ? tri : 63 - tri;
    }
    var col = this.brainFrame % 8;
    var row = Math.floor(this.brainFrame / 8);
    ctx.clearRect(0, 0, 320, 280);
    ctx.imageSmoothingEnabled = false;
    var flicker = this.reduced ? 1 : 0.93 + rand(Math.floor(time * 8)) * 0.07;
    ctx.globalAlpha = flicker;
    ctx.drawImage(this.atlas, col * 320, row * 280, 320, 280, 0, 0, 320, 280);
    // rare signal displacement (local, tiny, not a text distortion)
    if (!this.reduced && (time % 7.3) < 0.18) {
      ctx.globalCompositeOperation = 'lighter';
      ctx.globalAlpha = 0.16;
      ctx.drawImage(this.atlas, col * 320, row * 280, 320, 280, -1, 0, 320, 280);
      ctx.drawImage(this.atlas, col * 320, row * 280, 320, 280, 1, 0, 320, 280);
      ctx.globalCompositeOperation = 'source-over';
    }
    ctx.globalAlpha = 1;
  };

  // ── quality / loop ───────────────────────────────────────────────────────
  Scene.prototype._mode = function () {
    if (this.reduced) return 'off';
    if (this.quality === 'auto') {
      return this._autoMode || 'full';
    }
    return this.quality;
  };

  Scene.prototype.setQuality = function (q) {
    if (q !== 'auto' && q !== 'full' && q !== 'light' && q !== 'off') q = 'auto';
    this.quality = q;
    this.stats.mode = q;
    this._applyMode();
  };

  Scene.prototype.setVhs = function (on) {
    this.vhs = !!on;
    this._applyVhs();
  };

  Scene.prototype._clearTransitions = function () {
    var all = this.decrypts.concat(this.selectBursts);
    for (var i = 0; i < all.length; i++) {
      if (all[i].cv && all[i].cv.parentNode) all[i].cv.parentNode.removeChild(all[i].cv);
    }
    this.decrypts = [];
    this.selectBursts = [];
  };

  Scene.prototype._applyVhs = function () {
    // VHS visibility is owned by the Vue shell (quality + user toggle); the
    // scene only ensures its own loop stops when animation is off.
  };

  Scene.prototype._applyMode = function () {
    var mode = this._mode();
    this.stats.mode = this.quality;
    this.stats.effective = mode;
    this._applyVhs();
    if (this.root) {
      this.root.setAttribute('data-reduced', this.reduced ? '1' : '0');
    }
    if (mode === 'off') {
      this._cancel();
      this.brainFrame = 0;
      this._renderStatic();
      return;
    }
    this._resizeTargets();
    this._renderStatic();
    this._wake();
  };

  Scene.prototype._renderStatic = function () {
    if (this.threadOk) {
      this._renderGL(0);
    } else if (!this.glLost) {
      this._fallbackThread(true);
    }
    if (this.brainCtx) this._drawBrain(0, true);
  };

  Scene.prototype._wake = function () {
    if (this.running || !this.visible) return;
    if (this._mode() === 'off') return;
    this.running = true;
    this.last = 0;
    this.raf = requestAnimationFrame(this._tick);
  };

  Scene.prototype._cancel = function () {
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.running = false;
  };

  Scene.prototype._tick = function (ms) {
    var self = this;
    this.running = false;
    if (!this.visible) return;
    var mode = this._mode();
    if (mode === 'off') return;
    var t = ms / 1000;
    var dt = this.last ? (ms - this.last) : 16;
    this.last = ms;

    var interval = mode === 'light' ? 1000 / 24 : 1000 / 45;
    if (dt >= interval * 0.8) {
      if (this.glLost) {
        // static CSS fallback until webglcontextrestored
      } else if (this.threadOk) {
        this._renderGL(t);
        this.frameTimes.push(dt);
        if (this.frameTimes.length > 90) this.frameTimes.shift();
        this.stats.frames++;
        if (this.quality === 'auto') this._autoTune(dt);
      } else {
        this._render2d(t);
        this.frameTimes.push(dt);
        if (this.frameTimes.length > 90) this.frameTimes.shift();
        this.stats.frames++;
        if (this.quality === 'auto') this._autoTune(dt);
      }
    }

    if (this.brainVisible && this.brainCtx) {
      if (!this._brainLast || ms - this._brainLast >= 125) {
        this._brainLast = ms;
        this._drawBrain(t);
      }
    }

    if (this.scrollDirty) {
      this.scrollDirty = false;
      this._renderScroll();
    }
    this._renderBursts(dt);
    this._renderDecrypts(dt);

    this._updateStats();
    if (this.visible && this._mode() !== 'off') {
      this.running = true;
      this.raf = requestAnimationFrame(this._tick);
    }
  };

  Scene.prototype._autoTune = function (dt) {
    if (this.frameTimes.length < 12) return;
    var sorted = this.frameTimes.slice().sort(function (a, b) { return a - b; });
    var p95 = sorted[Math.floor(sorted.length * 0.95)];
    var now = performance.now();
    if (p95 > 34) {
      if (!this.slowSince) this.slowSince = now;
      if (now - this.slowSince > 900 && this._autoMode !== 'light') {
        this._autoMode = 'light';
        this._resizeTargets();
        this._applyVhs();
        this.slowSince = 0;
      }
    } else {
      this.slowSince = 0;
      if (p95 < 17) {
        if (!this.fastSince) this.fastSince = now;
        if (now - this.fastSince > 6000 && this._autoMode === 'light') {
          this._autoMode = 'full';
          this._resizeTargets();
          this._applyVhs();
          this.fastSince = 0;
        }
      } else {
        this.fastSince = 0;
      }
    }
  };

  Scene.prototype._updateStats = function () {
    if (!this.frameTimes.length) return;
    var s = 0;
    for (var i = 0; i < this.frameTimes.length; i++) s += this.frameTimes[i];
    this.stats.avgMs = +(s / this.frameTimes.length).toFixed(2);
    var sorted = this.frameTimes.slice().sort(function (a, b) { return a - b; });
    this.stats.p95Ms = +sorted[Math.floor(sorted.length * 0.95)].toFixed(2);
  };

  Scene.prototype.dispose = function () {
    this._cancel();
    if (this._resizeTimer) clearTimeout(this._resizeTimer);
    window.removeEventListener('resize', this._onResize);
    window.removeEventListener('orientationchange', this._onResize);
    document.removeEventListener('visibilitychange', this._onVisibility);
    if (this._reducedQuery && this._reducedQuery.removeEventListener && this._onReduced) {
      this._reducedQuery.removeEventListener('change', this._onReduced);
    }
    if (this._brainIO) this._brainIO.disconnect();
    if (this.bgCanvas) {
      this.bgCanvas.removeEventListener('webglcontextlost', this._onContextLost);
      this.bgCanvas.removeEventListener('webglcontextrestored', this._onContextRestored);
      this.bgCanvas.removeEventListener('pointermove', this._onPointer);
      this.bgCanvas.removeEventListener('pointerleave', this._onPointer);
    }
    this.detachScroll();
    if (this.gl) {
      try {
        if (this.smokeTex) this.gl.deleteTexture(this.smokeTex);
        if (this.fbo) this.gl.deleteFramebuffer(this.fbo);
        if (this.buf) this.gl.deleteBuffer(this.buf);
        if (this.progs.smoke) this.gl.deleteProgram(this.progs.smoke);
        if (this.progs.hatch) this.gl.deleteProgram(this.progs.hatch);
      } catch (e) { /* no-op */ }
    }
    if (this.root) this.root.removeAttribute('data-gl-lost');
    this.atlas = null;
    this.overlays.forEach(function (o) { if (o.parentNode) o.parentNode.removeChild(o); });
    this.overlays = [];
    if (STATE.inst === this) STATE.inst = null;
  };

  // ── Particle Scroll ──────────────────────────────────────────────────────
  Scene.prototype.attachScroll = function (elements) {
    var self = this;
    this.detachScroll();
    this.scrollEls = [];
    (elements || []).forEach(function (el) {
      if (!el || el.__ncScroll) return;
      el.__ncScroll = true;
      var cv = document.createElement('canvas');
      cv.className = 'nc-scroll-particles';
      cv.setAttribute('aria-hidden', 'true');
      el.appendChild(cv);
      var item = { el: el, cv: cv, ctx: cv.getContext('2d'), targets: null, p: -1 };
      self.scrollEls.push(item);
      var ro = null;
      if (typeof ResizeObserver === 'function') {
        ro = new ResizeObserver(function () { self._sizeScrollOverlay(item); });
        ro.observe(el);
      }
      item.ro = ro;
      self._sizeScrollOverlay(item);
    });
    window.addEventListener('scroll', this._onScroll, { passive: true, capture: true });
    this._onScroll();
  };

  Scene.prototype.detachScroll = function () {
    window.removeEventListener('scroll', this._onScroll, { capture: true });
    this.scrollEls.forEach(function (it) {
      if (it.ro) it.ro.disconnect();
      if (it.cv && it.cv.parentNode) it.cv.parentNode.removeChild(it.cv);
      if (it.el) it.el.__ncScroll = false;
    });
    this.scrollEls = [];
  };

  Scene.prototype._onScroll = function () {
    this.scrollDirty = true;
    this._wake();
  };

  Scene.prototype._sizeScrollOverlay = function (item) {
    var r = item.el.getBoundingClientRect();
    var dpr = Math.min(1.5, window.devicePixelRatio || 1);
    item.cv.width = Math.max(1, Math.round(r.width * dpr));
    item.cv.height = Math.max(1, Math.round(r.height * dpr));
    item.cv.style.width = Math.round(r.width) + 'px';
    item.cv.style.height = Math.round(r.height) + 'px';
    item.w = Math.round(r.width);
    item.h = Math.round(r.height);
    item.dpr = dpr;
    item.targets = null;
    item.p = -1;
  };

  Scene.prototype._collectTargets = function (item) {
    var el = item.el;
    var base = el.getBoundingClientRect();
    var nodes = el.querySelectorAll('h2,h3,p,li,tr,.nc-row,.nc-kpi,.nc-mini');
    var out = [];
    for (var i = 0; i < nodes.length && out.length < 260; i++) {
      var r = nodes[i].getBoundingClientRect();
      if (r.width < 8 || r.height < 6) continue;
      var x = r.left - base.left;
      var y = r.top - base.top;
      var n = Math.min(4, Math.max(1, Math.round(r.width / 90)));
      for (var j = 0; j < n; j++) {
        out.push({
          x: clamp(x + rand(i * 7 + j) * r.width, 2, item.w - 2),
          y: clamp(y + rand(i * 13 + j * 3) * r.height, 2, item.h - 2),
          edge: rand(i + j * 19)
        });
      }
    }
    if (!out.length) {
      for (var k = 0; k < 180; k++) {
        out.push({
          x: rand(k * 3) * item.w,
          y: rand(k * 5 + 1) * item.h,
          edge: rand(k)
        });
      }
    }
    item.targets = out;
  };

  Scene.prototype._renderScroll = function () {
    if (this._mode() === 'off') return;
    var vh = window.innerHeight || 800;
    for (var i = 0; i < this.scrollEls.length; i++) {
      var it = this.scrollEls[i];
      var r = it.el.getBoundingClientRect();
      if (r.bottom < -80 || r.top > vh + 120) {
        if (it.p !== 1) {
          it.p = 1;
          it.el.style.setProperty('--ns-reveal', '1');
          it.ctx.clearRect(0, 0, it.cv.width, it.cv.height);
        }
        continue;
      }
      if (!it.targets) this._collectTargets(it);
      var denom = Math.max(220, vh * 0.62 + it.h * 0.25);
      var p = clamp((vh * 0.96 - r.top) / denom, 0, 1);
      if (Math.abs(p - it.p) < 0.004 && p !== 0 && p !== 1) continue;
      it.p = p;
      it.el.style.setProperty('--ns-reveal', p.toFixed(3));
      this._drawParticles(it, p);
    }
  };

  Scene.prototype._drawParticles = function (it, p) {
    var ctx = it.ctx;
    var w = it.cv.width, h = it.cv.height;
    ctx.clearRect(0, 0, w, h);
    if (p >= 0.999) return;
    var dpr = it.dpr;
    var frontier = h * p;
    var count = this._mode() === 'light' ? 180 : 420;
    ctx.save();
    // Unassembled part: pixel ghosts sampled from the real section geometry.
    for (var g = 0; g < Math.min(count, it.targets.length); g++) {
      var gt = it.targets[g];
      var gy = gt.y * dpr;
      if (gy < frontier) continue;
      var gl = clamp((p - gt.edge * 0.55) / 0.45, 0, 1);
      var ga = (1 - gl) * 0.30;
      if (ga <= 0.02) continue;
      var gs = (2 + rand(g * 11) * 4) * dpr;
      ctx.fillStyle = 'rgba(8,9,11,' + ga.toFixed(3) + ')';
      ctx.fillRect(Math.round(gt.x * dpr), Math.round(gy), gs, gs);
    }
    ctx.globalCompositeOperation = 'lighter';
    for (var i = 0; i < Math.min(count, it.targets.length); i++) {
      var t = it.targets[i];
      var tx = t.x * dpr, ty = t.y * dpr;
      var local = clamp((p - t.edge * 0.55) / 0.45, 0, 1);
      var ease = 1 - Math.pow(1 - local, 3);
      var sx = tx + (rand(i * 31) - 0.5) * 70 * dpr;
      var sy = ty + (rand(i * 17 + 3) + 0.25) * 110 * dpr;
      var x = lerp(sx, tx, ease);
      var y = lerp(sy, ty, ease);
      var size = (2 + rand(i * 7) * 2.4) * dpr * (1 - ease * 0.35);
      var a = (1 - ease) * 0.72 + 0.16;
      if (y < frontier - 24 * dpr) continue;
      ctx.fillStyle = 'rgba(196,214,240,' + a.toFixed(3) + ')';
      ctx.fillRect(Math.round(x), Math.round(y), Math.max(1, size), Math.max(1, size));
      if (rand(i * 5) > 0.82) {
        ctx.fillStyle = 'rgba(169,198,255,' + (a * 0.8).toFixed(3) + ')';
        ctx.fillRect(Math.round(x + size), Math.round(y - size), 1.4 * dpr, 1.4 * dpr);
      }
    }
    // dithered frontier band: the unassembled edge, not a fade
    var band = Math.max(30, 52 * dpr);
    for (var by = 0; by < band; by += 2 * dpr) {
      var yy = frontier - band * 0.35 + by;
      if (yy < 0 || yy > h) continue;
      var alpha = (1 - by / band) * 0.5;
      for (var bx = (by % 4) * dpr; bx < w; bx += 3 * dpr) {
        if (rand(bx * 0.13 + by * 0.37 + Math.floor(p * 100)) > 0.42) continue;
        ctx.fillStyle = 'rgba(198,212,236,' + alpha.toFixed(3) + ')';
        ctx.fillRect(bx, yy, 1.8 * dpr, 1.8 * dpr);
      }
    }
    ctx.fillStyle = 'rgba(233,235,239,0.45)';
    ctx.fillRect(0, Math.round(frontier), w, Math.max(1, dpr));
    ctx.restore();
  };

  // ── Decrypt Reveal ───────────────────────────────────────────────────────
  Scene.prototype.reveal = function (el, opts) {
    if (!el || this.reduced || this._mode() === 'off') return;
    opts = opts || {};
    var active = document.activeElement;
    if (active && el.contains(active)) {
      var tag = (active.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select' ||
          active.isContentEditable) return;
    }
    var r = el.getBoundingClientRect();
    if (r.width < 40 || r.height < 30) return;
    var cv = document.createElement('canvas');
    cv.className = 'nc-reveal-canvas';
    cv.setAttribute('aria-hidden', 'true');
    var dpr = Math.min(1.5, window.devicePixelRatio || 1);
    cv.width = Math.round(r.width * dpr);
    cv.height = Math.round(r.height * dpr);
    cv.style.width = Math.round(r.width) + 'px';
    cv.style.height = Math.round(r.height) + 'px';
    cv.style.left = Math.round(r.left) + 'px';
    cv.style.top = Math.round(r.top) + 'px';
    document.body.appendChild(cv);
    var d = {
      cv: cv, ctx: cv.getContext('2d'), t0: performance.now(),
      dur: opts.duration || (this._mode() === 'light' ? 220 : 340),
      from: opts.from || 'top', w: cv.width, h: cv.height, dpr: dpr
    };
    this.decrypts.push(d);
    this.overlays.push(cv);
    this._wake();
  };

  Scene.prototype._renderDecrypts = function (dt) {
    var now = performance.now();
    for (var i = this.decrypts.length - 1; i >= 0; i--) {
      var d = this.decrypts[i];
      var p = clamp((now - d.t0) / d.dur, 0, 1);
      var ctx = d.ctx;
      var w = d.w, h = d.h;
      var frontier = d.from === 'bottom' ? h * p : h * (1 - p);
      var cell = 10 * d.dpr;
      ctx.clearRect(0, 0, w, h);
      // a dark veil + glyph structure over the not-yet-revealed part
      var top = d.from === 'bottom' ? 0 : 0;
      var veilY = d.from === 'bottom' ? frontier : 0;
      var veilH = d.from === 'bottom' ? h - frontier : frontier;
      if (veilH > 0) {
        ctx.fillStyle = 'rgba(8,9,11,0.88)';
        ctx.fillRect(0, veilY, w, veilH);
      }
      ctx.font = Math.round(9 * d.dpr) + 'px ui-monospace, monospace';
      ctx.textBaseline = 'middle';
      for (var y = 0; y < h; y += cell) {
        var inVeil = d.from === 'bottom' ? y > frontier : y < frontier;
        if (!inVeil) continue;
        var fade = clamp(Math.abs(y - frontier) / (cell * 4), 0, 1);
        for (var x = 0; x < w; x += cell * 0.9) {
          var seed = Math.floor(x / cell) * 17 + Math.floor(y / cell) * 31 +
                     Math.floor(now / 42);
          if (rand(seed) < 0.22) continue;
          var ch = NEURAL_CHARS[Math.floor(rand(seed + 7) * NEURAL_CHARS.length)];
          ctx.fillStyle = 'rgba(196,206,222,' +
            ((0.35 + rand(seed + 3) * 0.5) * (1 - fade * 0.3)).toFixed(3) + ')';
          ctx.fillText(ch, x, y);
        }
      }
      // flickering boundary with a restrained RGB fringe
      if (p < 1) {
        var gy = frontier;
        ctx.fillStyle = 'rgba(233,235,239,0.55)';
        ctx.fillRect(0, gy - 1, w, 1.4 * d.dpr);
        ctx.fillStyle = 'rgba(169,198,255,0.35)';
        ctx.fillRect(0, gy - 2.5 * d.dpr, w, 1);
        ctx.fillStyle = 'rgba(240,128,136,0.20)';
        ctx.fillRect(0, gy + 1.5 * d.dpr, w, 1);
        for (var gx = 0; gx < w; gx += 7 * d.dpr) {
          if (rand(gx + Math.floor(now / 30)) > 0.7) {
            ctx.fillStyle = 'rgba(233,235,239,0.28)';
            ctx.fillRect(gx, gy + (rand(gx) - 0.5) * 6 * d.dpr, 3 * d.dpr, 1);
          }
        }
      }
      if (p >= 1) {
        ctx.clearRect(0, 0, w, h);
        if (d.cv.parentNode) d.cv.parentNode.removeChild(d.cv);
        this.decrypts.splice(i, 1);
      }
    }
  };

  // ── Particle Select ──────────────────────────────────────────────────────
  Scene.prototype.selectBurst = function (fromRect, toRect, mode) {
    if (this.reduced || this._mode() === 'off' || !fromRect || !toRect) return;
    var cv = document.createElement('canvas');
    cv.className = 'nc-select-canvas';
    cv.setAttribute('aria-hidden', 'true');
    var vw = window.innerWidth, vh = window.innerHeight;
    cv.width = Math.round(vw * Math.min(1.5, window.devicePixelRatio || 1));
    cv.height = Math.round(vh * Math.min(1.5, window.devicePixelRatio || 1));
    cv.style.width = vw + 'px';
    cv.style.height = vh + 'px';
    document.body.appendChild(cv);
    var dpr = cv.width / vw;
    var n = this._mode() === 'light' ? 44 : 84;
    var parts = [];
    for (var i = 0; i < n; i++) {
      var t = rand(i * 13);
      var sx = fromRect.left + rand(i * 7) * fromRect.width;
      var sy = fromRect.top + rand(i * 11) * fromRect.height;
      var tx = toRect.left + rand(i * 17) * toRect.width;
      var ty = toRect.top + rand(i * 23) * toRect.height;
      if (mode === 'close') { var tmp = sx; sx = tx; tx = tmp; tmp = sy; sy = ty; ty = tmp; }
      parts.push({ sx: sx, sy: sy, tx: tx, ty: ty, d: rand(i * 3) * 0.18 });
    }
    var b = { cv: cv, ctx: cv.getContext('2d'), t0: performance.now(),
              dur: 240, parts: parts, dpr: dpr };
    this.selectBursts.push(b);
    this.overlays.push(cv);
    this._wake();
  };

  Scene.prototype._renderBursts = function () {
    var now = performance.now();
    for (var i = this.selectBursts.length - 1; i >= 0; i--) {
      var b = this.selectBursts[i];
      var p = clamp((now - b.t0) / b.dur, 0, 1);
      var ctx = b.ctx;
      ctx.clearRect(0, 0, b.cv.width, b.cv.height);
      var ease = 1 - Math.pow(1 - p, 3);
      for (var j = 0; j < b.parts.length; j++) {
        var q = b.parts[j];
        var lp = clamp((p - q.d) / (1 - q.d), 0, 1);
        var e = 1 - Math.pow(1 - lp, 3);
        var x = lerp(q.sx, q.tx, e) * b.dpr;
        var y = lerp(q.sy, q.ty, e) * b.dpr;
        var a = Math.sin(Math.PI * lp) * 0.85;
        ctx.fillStyle = 'rgba(169,198,255,' + a.toFixed(3) + ')';
        var s = (1.8 + rand(j * 5) * 2.2) * b.dpr;
        ctx.fillRect(x, y, s, s);
      }
      if (p >= 1) {
        if (b.cv.parentNode) b.cv.parentNode.removeChild(b.cv);
        this.selectBursts.splice(i, 1);
      }
    }
  };

  Scene.prototype.getStats = function () {
    return {
      backend: this.stats.backend,
      quality: this.quality,
      effective: this._mode(),
      avgMs: this.stats.avgMs,
      p95Ms: this.stats.p95Ms,
      frames: this.stats.frames,
      brainFrame: this.brainFrame,
      dpr: window.devicePixelRatio || 1,
      reduced: this.reduced,
      vhs: this.vhs,
      webgl2: !!this.threadOk
    };
  };

  function create(rootEl) {
    if (STATE.inst) {
      STATE.inst.dispose();
    }
    STATE.inst = new Scene(rootEl);
    return STATE.inst.init();
  }

  root.NeuralScene = {
    create: create,
    get current() { return STATE.inst; },
    stats: function () { return STATE.inst ? STATE.inst.getStats() : null; }
  };
})(typeof window === 'undefined' ? globalThis : window);
