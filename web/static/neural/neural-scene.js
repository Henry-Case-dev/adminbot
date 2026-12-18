/* Neural Console — single owner of the decorative scene.
 *
 * Owns exactly one continuous animation loop for:
 *   • Thread light  — procedural black/white smoke + diagonal hatch/halftone
 *                     (WebGL2 two-pass; Canvas2D fallback; 120 s periodic cycle)
 *   • Prisma Brain  — pre-rendered 3D rotation atlas, deliberately ~8 fps
 *   • VHS           — original Canvas UI GLSL shader, thin translucent layer
 *   • Particle Scroll — original Canvas UI dust/settle engine on intended sections
 *   • Decrypt Reveal  — original Canvas UI glyph/frontier reveal on route/modal
 *   • Particle Select — original Canvas UI trigger → menu → value trajectory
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
    this.vendor = {
      vhs: null, vhsSource: null, vhsOutput: null, vhsBusy: false,
      vhsTimer: null, vhsObserver: null, vhsOptionsSeen: '',
      scroll: null, revealSeq: 0, revealCleanups: []
    };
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
    this._onPageHide = this._onPageHide.bind(this);
    this._onPageShow = this._onPageShow.bind(this);
    this._bfcachePaused = false;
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
      this.bgCanvas.setAttribute('data-neural-bg', '');
      var bgHost = this.root.querySelector('.nc-bg');
      if (bgHost) bgHost.appendChild(this.bgCanvas);
      this.bgCanvases = null;
    }
    if (!this.brainCanvas) {
      var brainHost = this.root.querySelector('.nc-brain');
      if (brainHost) {
        this.brainCanvas = document.createElement('canvas');
        this.brainCanvas.setAttribute('data-neural-brain', '');
        this.brainCanvas.setAttribute('aria-hidden', 'true');
        brainHost.appendChild(this.brainCanvas);
      }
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
    this._initVhs();
    if (this.bgCanvas && this.bgCanvas.addEventListener) {
      this.bgCanvas.addEventListener('webglcontextlost', this._onContextLost, false);
      this.bgCanvas.addEventListener('webglcontextrestored',
                                     this._onContextRestored, false);
    }
    window.addEventListener('resize', this._onResize, { passive: true });
    window.addEventListener('orientationchange', this._onResize, { passive: true });
    window.addEventListener('pagehide', this._onPageHide);
    window.addEventListener('pageshow', this._onPageShow);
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
      if (self.vhs) self._refreshVhs();
    }, 120);
  };

  Scene.prototype._onVisibility = function () {
    this.visible = !document.hidden && !this._bfcachePaused;
    if (this.visible) {
      this.last = 0;
      this._wake();
    } else {
      this._cancel();
      // leave a static frame, no continuous work
      this._renderStatic();
    }
  };

  // Back/forward cache: pause the decorative loop, finish any transition
  // masks and keep the page resurrectable; pageshow restores exactly once.
  Scene.prototype._onPageHide = function (e) {
    if (!e || !e.persisted) return;
    this._bfcachePaused = true;
    this._cancel();
    this._clearTransitions();
    this.invalidateVhs();
    this._renderStatic();
  };

  Scene.prototype._onPageShow = function (e) {
    if (!e || !e.persisted) return;
    this._bfcachePaused = false;
    this.visible = !document.hidden;
    this.last = 0;
    this._resize();
    this._applyMode();
    if (this.vhs) this._refreshVhs();
    if (this.brainCanvas) this.attachBrain();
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
    // Reduced motion uses a static WebGL frame of the original Thread Light
    // shader when WebGL is available (the loop is stopped in _applyMode);
    // Canvas2D is only the technical compatibility fallback.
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
    // Compatible Canvas2D path: keep the crisp diagonal Thread Light hatch
    // character (two hatch directions masked by a slow smoke field), not a
    // blurred grey cloud. Static under reduced motion / off.
    var ctx = this._ctx2d;
    if (!ctx) return;
    var bw = Math.max(180, Math.round(this.cssW * 0.42));
    var bh = Math.max(120, Math.round(this.cssH * 0.42));
    if (!this._buf || this._buf.width !== bw || this._buf.height !== bh) {
      this._buf.width = bw; this._buf.height = bh;
    }
    var bctx = this._bufCtx;
    var img = bctx.createImageData(bw, bh);
    var t = this._mode() === 'off' ? 0 : time;
    var phase = (t % 120) / 120 * Math.PI * 2;
    var warpX = Math.sin(phase) * 0.55 + Math.sin(phase * 2) * 0.16;
    var warpY = Math.cos(phase) * 0.55 + Math.cos(phase * 3) * 0.12;
    var m = this.mouse;
    for (var y = 0; y < bh; y++) {
      for (var x = 0; x < bw; x++) {
        var u = x / bw * 3.3, v = y / bh * 3.3 * (this.cssH / this.cssW);
        var q1 = valueNoise(u + warpX, v + warpY);
        var q2 = valueNoise(u + 5.2 + warpX, v + 1.3 + warpY);
        var r1 = valueNoise(u + q1 * 3.1 + 1.7 + warpX, v + q1 * 3.1 + 9.2);
        var r2 = valueNoise(u + q2 * 3.1 + 8.3, v + q2 * 3.1 + 2.8 - warpY);
        var f = valueNoise(u + r1 * 3.7 + r2 * 2.0, v + r2 * 3.7 - r1);
        var l = clamp((f - 0.34) * 2.5 + 0.42, 0, 1);
        var dx = x / bw - m[0], dy = 1 - y / bh - m[1];
        if (m[2]) l += 0.10 * Math.exp(-(dx * dx + dy * dy) * 7);
        l = clamp(l, 0, 1);
        // two diagonal hatch families, hard-edged like the original shader
        var cell = 5.0;
        var h1 = Math.abs((((x + y * 0.82) / cell) + l * 1.15) % 1 - 0.5);
        var h2 = Math.abs((((x - y * 0.62) / (cell * 1.6)) + l * 0.55) % 1 - 0.5);
        var ink1 = h1 > 0.40 ? (h1 - 0.40) / 0.10 : 0;
        var ink2 = h2 > 0.43 ? (h2 - 0.43) / 0.07 : 0;
        var mask = clamp((l - 0.24) / 0.52, 0, 1);
        var ink = Math.min(1, (ink1 * 0.92 + ink2 * 0.32) * mask + Math.max(0, l - 0.72) * 0.45);
        var c = Math.round(14 + 205 * ink);
        var o = (y * bw + x) * 4;
        img.data[o] = c; img.data[o + 1] = c + 2; img.data[o + 2] = Math.min(255, c + 7); img.data[o + 3] = 255;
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
    var c = this.root ? this.root.querySelector('[data-neural-brain]') : null;
    if (!c) {
      if (this._brainIO) { this._brainIO.disconnect(); this._brainIO = null; }
      this.brainCanvas = null;
      this.brainCtx = null;
      return;
    }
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
    if (this.root) this.root.setAttribute('data-quality', q);
    this._applyMode();
  };

  Scene.prototype.setVhs = function (on) {
    this.vhs = !!on;
    if (this.root) this.root.setAttribute('data-vhs', this.vhs ? 'on' : 'off');
    this._applyVhs();
  };

  Scene.prototype._clearTransitions = function () {
    this.vendor.revealSeq++;
    var cleanups = this.vendor.revealCleanups.splice(0);
    for (var i = 0; i < cleanups.length; i++) {
      try { cleanups[i](); } catch (e) {}
    }
    var all = this.decrypts.concat(this.selectBursts);
    for (var j = 0; j < all.length; j++) {
      if (all[j].cv && all[j].cv.parentNode) all[j].cv.parentNode.removeChild(all[j].cv);
    }
    this.decrypts = [];
    this.selectBursts = [];
  };

  Scene.prototype._applyVhs = function () {
    var active = this.vhs && this._mode() !== 'off' && this.visible;
    if (active) this._refreshVhs(); else this._disposeVhs();
  };

  Scene.prototype._applyMode = function () {
    var mode = this._mode();
    var wasStatic = this._staticMode === true;
    this.stats.mode = this.quality;
    this.stats.effective = mode;
    this._staticMode = (mode === 'off');
    if (this.root) {
      this.root.setAttribute('data-reduced', this.reduced ? '1' : '0');
    }
    if (mode === 'off') {
      // True static mode: no scene loop, no VHS engine/CSS layer, no
      // Particle Scroll overlay and no transition masks over the live DOM.
      this._clearTransitions();
      this.detachScroll();
      this._disposeVhs();
      this._cancel();
      this.brainFrame = 0;
      this._renderStatic();
      return;
    }
    this._applyVhs();
    if (wasStatic) {
      // Restoring from static mode must bring local effects back without a
      // route change.
      var target = this._findScrollTarget();
      if (target) this.attachScroll([target]);
    }
    this._resizeTargets();
    this._renderStatic();
    this._wake();
  };

  Scene.prototype._findScrollTarget = function () {
    try {
      var doc = (this.root && this.root.ownerDocument) || document;
      if (!doc || !doc.querySelector) return null;
      return doc.querySelector('.nc-home-hero')
        || doc.querySelector('.nc-page-frame .nc-frame__content > *');
    } catch (e) { return null; }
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
    if (this.running || !this.visible || this._bfcachePaused) return;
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
    var self = this;
    try {
      this._cancel();
      if (this._resizeTimer) clearTimeout(this._resizeTimer);
      window.removeEventListener('resize', this._onResize);
      window.removeEventListener('orientationchange', this._onResize);
      window.removeEventListener('pagehide', this._onPageHide);
      window.removeEventListener('pageshow', this._onPageShow);
      document.removeEventListener('visibilitychange', this._onVisibility);
      if (this._reducedQuery && this._reducedQuery.removeEventListener && this._onReduced) {
        this._reducedQuery.removeEventListener('change', this._onReduced);
      }
      if (this._brainIO) this._brainIO.disconnect();
      if (this.vendor.vhsObserver) { this.vendor.vhsObserver.disconnect(); this.vendor.vhsObserver = null; }
      if (this.vendor.scrollObserver) { this.vendor.scrollObserver.disconnect(); this.vendor.scrollObserver = null; }
      if (this._onVhsInput && this.root) {
        this.root.removeEventListener('input', this._onVhsInput, true);
        this.root.removeEventListener('change', this._onVhsInput, true);
        this._onVhsInput = null;
      }
      this._clearTransitions();
      this._disposeVhs();
      this.detachScroll();
      if (this.bgCanvas) {
        this.bgCanvas.removeEventListener('webglcontextlost', this._onContextLost);
        this.bgCanvas.removeEventListener('webglcontextrestored', this._onContextRestored);
        this.bgCanvas.removeEventListener('pointermove', this._onPointer);
        this.bgCanvas.removeEventListener('pointerleave', this._onPointer);
      }
      if (this.gl) {
        try {
          if (this.smokeTex) this.gl.deleteTexture(this.smokeTex);
          if (this.fbo) this.gl.deleteFramebuffer(this.fbo);
          if (this.buf) this.gl.deleteBuffer(this.buf);
          if (this.progs.smoke) this.gl.deleteProgram(this.progs.smoke);
          if (this.progs.hatch) this.gl.deleteProgram(this.progs.hatch);
          var lose = this.gl.getExtension && this.gl.getExtension('WEBGL_lose_context');
          if (lose) lose.loseContext();
        } catch (e) { /* no-op */ }
      }
      if (this.root) {
        this.root.removeAttribute('data-gl-lost');
        this.root.removeAttribute('data-reduced');
      }
      this.atlas = null;
      // Release DOM canvases so leaving the prototype surface leaves no
      // hidden GPU/canvas objects behind. They are recreated in init().
      var canvases = [this.bgCanvas, this.brainCanvas];
      for (var ci = 0; ci < canvases.length; ci++) {
        var cv = canvases[ci];
        if (!cv) continue;
        try { cv.width = 0; cv.height = 0; } catch (e) {}
        if (cv.parentNode) cv.parentNode.removeChild(cv);
      }
      this.bgCanvas = null;
      this.brainCanvas = null;
      this.brainCtx = null;
      this._ctx2d = null;
      this._buf = null;
      this.overlays.forEach(function (o) { if (o.parentNode) o.parentNode.removeChild(o); });
      this.overlays = [];
    } finally {
      // Vue may hand us a reactive proxy around the raw Scene instance, so
      // release the singleton unconditionally on dispose.
      if (!STATE.inst || STATE.inst === this || STATE.inst.root === this.root) {
        STATE.inst = null;
      }
    }
  };

  // ── VHS (original Canvas UI GLSL engine, raster compatibility source) ────
  Scene.prototype._ensureVhsOutput = function () {
    var box = this.root ? this.root.querySelector('.nc-vhs') : null;
    if (!box) return null;
    var out = box.querySelector('canvas.nc-vhs-output');
    if (!out) {
      out = document.createElement('canvas');
      out.className = 'nc-vhs-output';
      out.setAttribute('aria-hidden', 'true');
      out.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;z-index:1;display:block;pointer-events:none;visibility:hidden;';
      box.appendChild(out);
    }
    this.vendor.vhsOutput = out;
    return out;
  };

  Scene.prototype._initVhs = function () {
    var self = this;
    this.vendor.vhsSource = document.createElement('canvas');
    var box = this.root ? this.root.querySelector('.nc-vhs') : null;
    if (!box) return;
    this._ensureVhsOutput();
    if (typeof MutationObserver === 'function') {
      this.vendor.vhsObserver = new MutationObserver(function () {
        if (!self.vhs || self._mode() === 'off') return;
        if (self.vendor.vhsTimer) clearTimeout(self.vendor.vhsTimer);
        self.vendor.vhsTimer = setTimeout(function () { self._refreshVhs(); }, 650);
      });
      this.vendor.vhsObserver.observe(this.root, {
        childList: true, subtree: true, characterData: true
      });
      // Re-capture local scroll texture when async data changes the page;
      // otherwise scattered particles would use an outdated initial frame.
      this.vendor.scrollObserver = new MutationObserver(function () {
        var item = self.vendor.scroll;
        if (!item || !item.alive || item.busy) return;
        if (item.captureTimer) clearTimeout(item.captureTimer);
        item.captureTimer = setTimeout(function () {
          if (item.alive && item.capture) item.capture();
        }, 420);
      });
    }
    this._onVhsInput = function () {
      if (!self.vhs || self._mode() === 'off') return;
      if (self.vendor.vhsTimer) clearTimeout(self.vendor.vhsTimer);
      self.vendor.vhsTimer = setTimeout(function () { self._refreshVhs(); }, 380);
    };
    this.root.addEventListener('input', this._onVhsInput, true);
    this.root.addEventListener('change', this._onVhsInput, true);
  };

  Scene.prototype._disposeVhs = function () {
    if (this.vendor.vhsTimer) { clearTimeout(this.vendor.vhsTimer); this.vendor.vhsTimer = null; }
    if (this.vendor.vhs) {
      try { this.vendor.vhs.destroy(); } catch (e) {}
      this.vendor.vhs = null;
    }
    var box = this.root ? this.root.querySelector('.nc-vhs') : null;
    if (box) box.classList.remove('has-engine');
    if (this.vendor.vhsOutput) {
      var ctx = this.vendor.vhsOutput.getContext('2d');
      if (ctx) ctx.clearRect(0, 0, this.vendor.vhsOutput.width, this.vendor.vhsOutput.height);
      if (this.vendor.vhsOutput.parentNode) this.vendor.vhsOutput.parentNode.removeChild(this.vendor.vhsOutput);
      this.vendor.vhsOutput = null;
    }
    if (this.vendor.vhsSource) { this.vendor.vhsSource.width = 0; this.vendor.vhsSource.height = 0; }
  };

  Scene.prototype.invalidateVhs = function () {
    if (this.vendor.vhsOutput) this.vendor.vhsOutput.style.visibility = 'hidden';
  };

  Scene.prototype._refreshVhs = function () {
    var self = this;
    if (!this.vhs || this._mode() === 'off' || !this.visible) return;
    if (!window.NeuralVendor || !NeuralVendor.ready()) return;
    if (!this._ensureVhsOutput()) return;
    if (this.vendor.vhsBusy) return;
    this.vendor.vhsBusy = true;
    NeuralVendor.snapshot(this.root).then(function (snap) {
      self.vendor.vhsBusy = false;
      if (!self.vhs || self._mode() === 'off') return;
      if (!self._ensureVhsOutput()) return;
      var out = self.vendor.vhsOutput;
      var src = self.vendor.vhsSource;
      if (!self.vendor.vhs) {
        var box = self.root.querySelector('.nc-vhs');
        self.vendor.vhs = NeuralVendor.createVHS({
          source: src, content: self.root, output: out, raster: true
        }, {
          speed: 0.5, wave: 0.35, jitter: 0.12, crease: 0.06,
          switching: 0.03, switchingHeight: 0.02, bloom: 0.25,
          aberration: 1.2, acBeat: 0.3, grain: 0.05, scanlines: 0.07,
          vignette: 0, barrel: 0, saturation: 1, exposure: 1
        });
        if (!self.vendor.vhs) { if (box) box.classList.remove('has-engine'); return; }
        if (box) box.classList.add('has-engine');
      }
      if (!out.width || out.width < 2) self.vendor.vhs.resize();
      src.width = Math.max(2, out.width);
      src.height = Math.max(2, out.height);
      var sctx = src.getContext('2d');
      sctx.clearRect(0, 0, src.width, src.height);
      sctx.drawImage(snap, 0, 0, src.width, src.height);
      self.vendor.vhs.resize();
      out.style.visibility = 'visible';
    }).catch(function () {
      self.vendor.vhsBusy = false;
      var box = self.root ? self.root.querySelector('.nc-vhs') : null;
      if (box) box.classList.remove('has-engine');
      if (self.vendor.vhsOutput) self.vendor.vhsOutput.style.visibility = 'hidden';
    });
  };

  // ── Particle Scroll (original Canvas UI engine, raster compatibility) ────
  Scene.prototype.attachScroll = function (elements) {
    var self = this;
    this.detachScroll();
    this.scrollEls = [];
    if (this.reduced || this._mode() === 'off') return;
    if (!window.NeuralVendor || !NeuralVendor.ready()) return;
    if (!elements || !elements.length) return;
    var main = this.root ? this.root.querySelector('.nc-main') : null;
    var first = elements[0];
    var content = (first && first.closest ? first.closest('.nc-main') : first) || main;
    if (!content) return;
    var out = document.createElement('canvas');
    out.className = 'nc-vendor-overlay nc-scroll-overlay';
    out.setAttribute('aria-hidden', 'true');
    out.style.cssText = 'position:fixed;z-index:36;pointer-events:none;display:block;';
    this.root.appendChild(out);
    this.overlays.push(out);
    var src = document.createElement('canvas');
    var item = {
      content: content, output: out, source: src, engine: null,
      alive: true, captureTimer: null, ro: null, busy: false
    };
    this.vendor.scroll = item;
    function layout() {
      var r = content.getBoundingClientRect();
      out.style.left = Math.round(r.left) + 'px';
      out.style.top = Math.round(r.top) + 'px';
      out.style.width = Math.max(1, Math.round(r.width)) + 'px';
      out.style.height = Math.max(1, Math.round(r.height)) + 'px';
      if (item.engine) item.engine.resize();
    }
    function capture() {
      if (!item.alive || item.busy) return;
      item.busy = true;
      NeuralVendor.snapshot(content).then(function (snap) {
        item.busy = false;
        if (!item.alive) return;
        if (snap.width !== src.width || snap.height !== src.height) {
          src.width = snap.width; src.height = snap.height;
        }
        var sctx = src.getContext('2d');
        sctx.clearRect(0, 0, src.width, src.height);
        sctx.drawImage(snap, 0, 0);
        layout();
        if (!item.engine) {
          item.engine = NeuralVendor.createParticleScroll({
            source: src, content: content, output: out, raster: true
          }, {
            point: 0.92, band: 180, density: 2.4, size: 1.05, spread: 110,
            gravity: 0.25, drift: 0.55, swirl: 36, stagger: 0.65,
            fade: 0.55, settle: 1.0, smoothing: 0.6
          });
        } else {
          item.engine.resize();
        }
      }).catch(function () { item.busy = false; });
    }
    this.vendor.scrollCapture = capture;
    item.capture = capture;
    if (this.vendor.scrollObserver && content) {
      try { this.vendor.scrollObserver.observe(content, { childList: true, subtree: true, characterData: true }); } catch (e) {}
    }
    layout();
    capture();
    item.onScroll = function () {
      if (item.captureTimer) clearTimeout(item.captureTimer);
      item.captureTimer = setTimeout(function () { capture(); }, 240);
    };
    content.addEventListener('scroll', item.onScroll, { passive: true });
    if (typeof ResizeObserver === 'function') {
      item.ro = new ResizeObserver(function () { layout(); });
      item.ro.observe(content);
    }
    this._scrollResize = function () { layout(); };
    window.addEventListener('resize', this._scrollResize, { passive: true });
  };

  Scene.prototype.detachScroll = function () {
    if (this.vendor.scrollObserver) {
      try { this.vendor.scrollObserver.disconnect(); } catch (e) {}
    }
    var item = this.vendor.scroll;
    if (this._scrollResize) {
      window.removeEventListener('resize', this._scrollResize);
      this._scrollResize = null;
    }
    if (item) {
      item.alive = false;
      if (item.captureTimer) clearTimeout(item.captureTimer);
      if (item.onScroll) item.content.removeEventListener('scroll', item.onScroll);
      if (item.ro) item.ro.disconnect();
      if (item.engine) { try { item.engine.destroy(); } catch (e) {} }
      if (item.output) {
        if (item.output.parentNode) item.output.parentNode.removeChild(item.output);
        var oi = this.overlays.indexOf(item.output);
        if (oi >= 0) this.overlays.splice(oi, 1);
      }
      if (item.source) { item.source.width = 0; item.source.height = 0; }
    }
    this.vendor.scroll = null;
    this.vendor.scrollCapture = null;
    this.scrollEls = [];
  };

  Scene.prototype._onScroll = function () {
    if (this.vendor.scroll && this.vendor.scroll.onScroll) this.vendor.scroll.onScroll();
    if (this.vhs) this._wake();
  };

  // ── Decrypt Reveal (original Canvas UI engine, raster compatibility) ─────
  Scene.prototype.reveal = function (el, opts) {
    var self = this;
    if (!el || this.reduced || this._mode() === 'off') return;
    if (!window.NeuralVendor || !NeuralVendor.ready()) return;
    var seq = ++this.vendor.revealSeq;
    var snapPromise = opts && opts.snap ? Promise.resolve(opts.snap) : NeuralVendor.snapshot(el);
    snapPromise.then(function (snap) {
      if (seq !== self.vendor.revealSeq || self._mode() === 'off' || self.reduced) return;
      var r = el.getBoundingClientRect();
      if (r.width < 24 || r.height < 24) return;
      var out = document.createElement('canvas');
      out.className = 'nc-vendor-overlay nc-decrypt-overlay';
      out.setAttribute('aria-hidden', 'true');
      out.style.cssText = 'position:fixed;left:' + Math.round(r.left) + 'px;top:' +
        Math.round(r.top) + 'px;width:' + Math.round(r.width) + 'px;height:' +
        Math.round(r.height) + 'px;z-index:35;pointer-events:none;display:block;';
      self.root.appendChild(out);
      self.overlays.push(out);
      var src = document.createElement('canvas');
      var engine = NeuralVendor.createDecryptReveal({
        source: src, content: el, output: out, raster: true
      }, {
        radius: Math.max(460, Math.hypot(r.width, r.height) * 0.62),
        softness: 0.5, cell: 10, aspect: 0.75, colored: 0.85,
        color: '#a9c6ff', brightness: 1.15, legibility: 1, contrast: 1.15,
        exposure: 1.05, scramble: 0.12, scrambleSpeed: 6, edgeWidth: 0.2,
        edgeFlicker: 1, edgeGlow: 2, edgeTint: 0.65, aberration: 6,
        passthrough: 0.15, threshold: 0.005, background: '#08090b',
        smoothing: 0.2
      });
      if (!engine) { if (out.parentNode) out.parentNode.removeChild(out); return; }
      if (!out.width || out.width < 2) engine.resize();
      src.width = Math.max(2, out.width);
      src.height = Math.max(2, out.height);
      var sctx = src.getContext('2d');
      sctx.clearRect(0, 0, src.width, src.height);
      sctx.drawImage(snap, 0, 0, src.width, src.height);
      engine.resize();
      var start = performance.now();
      var duration = 560;
      var cleaned = false;
      var guardTimer = null;
      function cleanup() {
        if (cleaned) return;
        cleaned = true;
        if (guardTimer) { clearTimeout(guardTimer); guardTimer = null; }
        try { engine.destroy(); } catch (e) {}
        if (out.parentNode) out.parentNode.removeChild(out);
        if (src) { src.width = 0; src.height = 0; }
      }
      // Hard cleanup guard: slow/throttled RAF (background/software renderer)
      // must never leave a transition mask over the live DOM.
      guardTimer = setTimeout(cleanup, duration + 420);
      self.vendor.revealCleanups.push(function () {
        if (guardTimer) { clearTimeout(guardTimer); guardTimer = null; }
        cleanup();
      });
      function sweep(now) {
        if (seq !== self.vendor.revealSeq || !out.isConnected) { cleanup(); return; }
        var p = Math.min(1, (now - start) / duration);
        var x = r.left + r.width * (p < 0.5 ? p * 2 : 1 - (p - 0.5) * 2);
        var y = r.top + r.height * (0.25 + 0.5 * Math.sin(p * Math.PI * 2) * 0.5 + 0.25);
        try {
          var parent = out.parentElement || self.root;
          parent.dispatchEvent(new PointerEvent('pointermove', {
            clientX: x, clientY: y, bubbles: true
          }));
        } catch (e) {}
        if (p < 1) requestAnimationFrame(sweep);
        else {
          try {
            var parent2 = out.parentElement || self.root;
            parent2.dispatchEvent(new PointerEvent('pointerleave', { bubbles: true }));
          } catch (e) {}
          setTimeout(cleanup, 120);
        }
      }
      requestAnimationFrame(sweep);
    }).catch(function () {});
  };

  // selectBurst is retained as a no-op compatibility hook: the original
  // Canvas UI ParticleSelect renders its own particle trajectory.
  Scene.prototype.selectBurst = function () {};
  Scene.prototype._renderBursts = function () {};
  Scene.prototype._renderDecrypts = function () {};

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
      static: this._mode() === 'off',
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
