/* Neural Console — single owner of the decorative scene.
 *
 * Owns one scheduler for:
 *   • Thread light  — procedural black/white smoke + diagonal hatch/halftone
 *                     (WebGL2 two-pass; Canvas2D compatibility fallback; 120 s cycle)
 *   • Prisma Brain  — pre-rendered 3D rotation atlas (64 unique frames, 8 fps)
 *                     over a local cold light video-noise field inside its window
 *   • VHS           — original Canvas UI GLSL shader fed by a procedural
 *                     signal texture (never a DOM snapshot, never a second copy)
 *   • Particle Scroll — original Canvas UI dust/settle engine on local sections
 *   • Decrypt Reveal  — original Canvas UI glyph/frontier reveal, one-way local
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
  var ATLAS_FAILED = false;
  var ATLAS_WAITERS = [];
  var STATIC_IMG = null;
  var STATIC_READY = false;
  var STATIC_FAILED = false;
  var STATIC_WAITERS = [];

  var NEURAL_CHARS = '0123456789#%&@$*+=<>/\\|';
  var VERSION = 7;
  var BRAIN_COLS = 8;
  var BRAIN_ROWS = 8;
  var BRAIN_FRAMES = BRAIN_COLS * BRAIN_ROWS; // 64 unique frames
  var BRAIN_COLS_CSS = 320;
  var BRAIN_ROWS_CSS = 280;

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

  // Sensitive / non-transition regions: never part of local captures.
  var SENSITIVE_SELECTOR = [
    'input', 'textarea', 'select', 'option', 'button', 'a[href]',
    '[contenteditable="true"]', '[data-secret]', '[data-sensitive]',
    '.secret-field', '.secret-field__input', '.shop-price', '[data-price]',
    '.price', '[data-status-logs]', '.log-panel', '.log-row',
    '[role="alert"]', '.nc-problem', '[data-status-error]', '.field-error',
    '.cui-ps-popup', '.cui-ps-canvas', '.nc-vendor-overlay', '.palette-root',
    '.modal-backdrop', '[role="dialog"]', '.graph', '.chart', 'canvas'
  ].join(',');

  function Scene(rootEl) {
    this.root = rootEl;
    this.quality = 'auto';
    this.reduced = false;
    this.vhs = true;
    this.visible = true;
    this.running = false;
    this.raf = 0;
    // Scheduler: previous RAF timestamp, accumulated active time and remainder.
    this._tickPrev = null;
    this._accum = 0;
    this._tickMs = 0;
    this.sceneTime = 0;
    this._periodFull = 1000 / 45;
    this._periodLight = 1000 / 24;
    this.frameTimes = [];
    this.effectTimes = [];
    this.slowSince = 0;
    this.fastSince = 0;
    this._autoMode = 'full';
    this._autoCooldownUntil = 0;
    this.gl = null;
    this.glLost = false;
    this.progs = {};
    this.buf = null;
    this.smokeTex = null;
    this.fbo = null;
    this.atlas = null;
    this.atlasReady = false;
    this.brainFrame = 0;
    this.brainLast = 0;
    this.brainVisible = true;
    this.scrollEls = [];
    this.scrollDirty = false;
    this.scrollHost = null;
    this.scrollListeners = [];
    this.overlays = [];
    this.selectBursts = [];
    this.decrypts = [];
    this.vendor = {
      vhs: null, vhsSource: null, vhsOutput: null, vhsBusy: false,
      vhsTimer: null, vhsObserver: null, vhsOptionsSeen: '',
      scroll: null, scrollItems: [], revealSeq: 0, revealCleanups: []
    };
    this.stats = {
      mode: 'auto', backend: 'none', avgMs: 0, p95Ms: 0, effectMs: 0,
      frames: 0, brainFps: 0, cadence: 0, startedAt: Date.now()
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
    this._transitionOwner = null;
    this.cssW = 1;
    this.cssH = 1;
    this.dpr = 1;
    this.threadOk = false;
    this.glLost = false;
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
    // Spotlight coordinates are read passively on the shell; the canvas inside
    // .nc-bg has pointer-events:none and never receives pointer events itself.
    if (this.root && this.root.addEventListener) {
      this.root.addEventListener('pointermove', this._onPointer, { passive: true });
      this.root.addEventListener('pointerleave', this._onPointer, { passive: true });
      this._onRootInput = function (e) {
        // Input/focus/menu interaction has priority over decorative transitions.
        var t = e && e.target;
        if (!t) return;
        var tag = String(t.tagName || '').toLowerCase();
        if (tag === 'input' || tag === 'textarea' || tag === 'select' ||
            t.isContentEditable) {
          self._cancelLocalTransitions('input');
        }
      };
      this.root.addEventListener('focusin', this._onRootInput, true);
      this.root.addEventListener('input', this._onRootInput, true);
    }
    this._onAnyScroll = function () {
      // Any scrolling surface (main scroller or a dialog body) invalidates
      // pending/active reveal masks so they never land on moved content;
      // fixed dialogs whose own rect did not move keep their local reveal.
      self._cancelRevealTransitions(true);
    };
    window.addEventListener('scroll', this._onAnyScroll, true);
    this._onDocInput = function (e) {
      // Input/focus inside teleported dialogs also has priority over masks.
      var t = e && e.target;
      if (!t) return;
      var tag = String(t.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select' ||
          t.isContentEditable) {
        self._cancelLocalTransitions('input');
      }
    };
    document.addEventListener('focusin', this._onDocInput, true);
    document.addEventListener('input', this._onDocInput, true);
    this._onDocCopy = function () {
      self._cancelLocalTransitions('input');
    };
    document.addEventListener('copy', this._onDocCopy, true);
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
    this._resizeVhs();
    for (var i = 0; i < this.vendor.scrollItems.length; i++) {
      this._layoutScrollItem(this.vendor.scrollItems[i]);
    }
  };

  Scene.prototype._onResize = function () {
    var self = this;
    this._cancelRevealTransitions();
    if (this._resizeRaf) return;
    this._resizeRaf = requestAnimationFrame(function () {
      self._resizeRaf = 0;
      self._resize();
      self._renderStatic();
      if (self.vhs) self._refreshVhs();
      self._cancelLocalTransitions('resize');
    });
  };

  Scene.prototype._onVisibility = function () {
    this.visible = !document.hidden && !this._bfcachePaused;
    if (this.visible) {
      this._resetScheduler();
      this._wake();
    } else {
      this._cancel();
      this._cancelLocalTransitions('hidden');
      this._clearTransitions();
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
    this._cancelLocalTransitions('pagehide');
    this._clearTransitions();
    this.invalidateVhs();
    this._renderStatic();
  };

  Scene.prototype._onPageShow = function (e) {
    if (!e || !e.persisted) return;
    this._bfcachePaused = false;
    this.visible = !document.hidden;
    this._resetScheduler();
    this._resize();
    this._applyMode();
    if (this.vhs) this._refreshVhs();
    if (this.brainCanvas) this.attachBrain();
  };

  Scene.prototype._onPointer = function (e) {
    if (this.quality === 'light' || this.reduced || this._mode() !== 'full') {
      this.mouse[2] = 0;
      return;
    }
    if (e.type === 'pointerleave') {
      this.mouse[2] = 0;
      return;
    }
    if (e.pointerType === 'touch') return;
    var r = this.root && this.root.getBoundingClientRect
      ? this.root.getBoundingClientRect() : { left: 0, top: 0, width: this.cssW, height: this.cssH };
    this.mouse[0] = clamp((e.clientX - r.left) / Math.max(1, r.width), 0, 1);
    this.mouse[1] = clamp(1 - (e.clientY - r.top) / Math.max(1, r.height), 0, 1);
    this.mouse[2] = 1;
  };

  Scene.prototype._onContextLost = function (e) {
    e.preventDefault();
    this.glLost = true;
    this.threadOk = false;
    if (this.root && this.root.setAttribute) this.root.setAttribute('data-gl-lost', '1');
    if (this.bgCanvas) this.bgCanvas.classList.add('is-lost');
    this._clearTransitions();
    // WebGL may restore; until then the CSS static hatch fallback is shown.
    this._wake();
  };

  Scene.prototype._onContextRestored = function () {
    this.glLost = false;
    if (this.root && this.root.removeAttribute) this.root.removeAttribute('data-gl-lost');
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
    this.glLost = false;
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
    var tt = (typeof time === 'number' && isFinite(time)) ? time : this.sceneTime;
    var phase = (((tt % 120) + 120) % 120) / 120 * Math.PI * 2;
    var p = this.progs.smoke;
    gl.useProgram(p);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo);
    gl.viewport(0, 0, this._sw || 1, this._sh || 1);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
    var loc = gl.getAttribLocation(p, 'aPos');
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    gl.uniform1f(gl.getUniformLocation(p, 'uPhase'), phase);
    gl.uniform1f(gl.getUniformLocation(p, 'uTime'), tt);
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
      try {
        var lose = this.gl.getExtension('WEBGL_lose_context');
        if (lose) lose.loseContext();
      } catch (e) {}
      var fresh = this.bgCanvas.cloneNode(false);
      if (this.bgCanvas.parentNode) {
        this.bgCanvas.parentNode.replaceChild(fresh, this.bgCanvas);
      }
      this.bgCanvas = fresh;
      this.bgCanvas.style.width = this.cssW + 'px';
      this.bgCanvas.style.height = this.cssH + 'px';
      this.bg = fresh.parentNode;
      this.gl = null;
      this._ctx2d = null;
      this._img = null;
    }
    this._ensure2d();
    var staticMode = once || this._mode() === 'off' || this.reduced;
    this._render2d(this.sceneTime, staticMode);
    if (!staticMode && !this._2dStatic) {
      this._resetScheduler();
      this._wake();
    } else {
      this._renderStatic();
    }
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

  // Time-bounded compatible Canvas2D path: reuse buffers, compute the smoke
  // field at a coarse budgeted grid and compose the crisp diagonal hatch in
  // CSS coordinates so visible stroke size stays constant at any fallback
  // resolution. If even the minimum budget is too slow, keep a static frame.
  Scene.prototype._render2d = function (time, forceStatic) {
    var ctx = this._ctx2d;
    if (!ctx) return;
    var staticMode = !!forceStatic || this._mode() === 'off' || this.reduced;
    if (this._2dStatic && !forceStatic) return;
    var t0 = (typeof performance !== 'undefined' && performance.now)
      ? performance.now() : Date.now();
    var maxCells = this._2dMaxCells || 14000;
    var aspect = this.cssW / Math.max(1, this.cssH);
    var gw = Math.max(48, Math.round(Math.sqrt(maxCells * aspect)));
    var gh = Math.max(32, Math.round(maxCells / Math.max(1, gw)));
    var bw = gw, bh = gh;
    if (!this._buf || this._buf.width !== bw || this._buf.height !== bh) {
      this._buf.width = bw; this._buf.height = bh;
    }
    var t = staticMode ? 0 : time;
    var phase = (((t % 120) + 120) % 120) / 120 * Math.PI * 2;
    var warpX = Math.sin(phase) * 0.55 + Math.sin(phase * 2) * 0.16;
    var warpY = Math.cos(phase) * 0.55 + Math.cos(phase * 3) * 0.12;
    var m = this.mouse;
    // Coarse smoke field: ~1/4 of the output cells, then bilinear upscale.
    var fw = Math.max(16, Math.round(gw / 2));
    var fh = Math.max(12, Math.round(gh / 2));
    if (!this._field || this._fieldW !== fw || this._fieldH !== fh) {
      this._field = new Float32Array(fw * fh);
      this._fieldW = fw;
      this._fieldH = fh;
    }
    var field = this._field;
    var aspectH = this.cssH / Math.max(1, this.cssW);
    for (var fy = 0; fy < fh; fy++) {
      var v = fy / fh * 3.3 * aspectH;
      for (var fx = 0; fx < fw; fx++) {
        var u = fx / fw * 3.3;
        var q1 = valueNoise(u + warpX, v + warpY);
        var q2 = valueNoise(u + 5.2 + warpX, v + 1.3 + warpY);
        var r1 = valueNoise(u + q1 * 3.1 + 1.7 + warpX, v + q1 * 3.1 + 9.2);
        var r2 = valueNoise(u + q2 * 3.1 + 8.3, v + q2 * 3.1 + 2.8 - warpY);
        var f = valueNoise(u + r1 * 3.7 + r2 * 2.0, v + r2 * 3.7 - r1);
        field[fy * fw + fx] = clamp((f - 0.34) * 2.5 + 0.42, 0, 1);
      }
    }
    if (!this._img || this._imgW !== bw || this._imgH !== bh) {
      var makeImg = (this._bufCtx && typeof this._bufCtx.createImageData === 'function')
        ? this._bufCtx.createImageData(bw, bh)
        : ctx.createImageData(bw, bh);
      this._img = makeImg;
      this._imgW = bw; this._imgH = bh;
    }
    var img = this._img;
    var data = img.data;
    var cellCss = 11.5;
    var scaleX = this.cssW / bw;
    var scaleY = this.cssH / bh;
    var fscaleX = (fw - 1) / bw;
    var fscaleY = (fh - 1) / bh;
    for (var y = 0; y < bh; y++) {
      var sy = y * fscaleY, y0 = sy | 0;
      var yy = sy - y0, y1 = Math.min(fh - 1, y0 + 1);
      var py = y * scaleY;
      var row = y * bw;
      for (var x = 0; x < bw; x++) {
        var sx = x * fscaleX, x0 = sx | 0;
        var xx = sx - x0, x1 = Math.min(fw - 1, x0 + 1);
        var topL = field[y0 * fw + x0];
        var topR = field[y0 * fw + x1];
        var botL = field[y1 * fw + x0];
        var botR = field[y1 * fw + x1];
        var l = (topL + (topR - topL) * xx) * (1 - yy) +
                (botL + (botR - botL) * xx) * yy;
        var px = x * scaleX;
        var dx = px / this.cssW - m[0], dy = 1 - py / this.cssH - m[1];
        if (m[2]) l += 0.10 * Math.exp(-(dx * dx + dy * dy) * 7);
        l = clamp(l, 0, 1);
        // two diagonal hatch families in CSS pixels (constant stroke size)
        var h1 = Math.abs((((px + py * 0.82) / cellCss) + l * 1.15) % 1 - 0.5);
        var h2 = Math.abs((((px - py * 0.62) / (cellCss * 1.6)) + l * 0.55) % 1 - 0.5);
        var ink1 = h1 > 0.40 ? (h1 - 0.40) / 0.10 : 0;
        var ink2 = h2 > 0.43 ? (h2 - 0.43) / 0.07 : 0;
        var mask = clamp((l - 0.24) / 0.52, 0, 1);
        var ink = Math.min(1, (ink1 * 0.92 + ink2 * 0.32) * mask +
          Math.max(0, l - 0.72) * 0.45);
        var c = Math.round(14 + 205 * ink);
        var o = (row + x) * 4;
        data[o] = c; data[o + 1] = c + 2;
        data[o + 2] = Math.min(255, c + 7); data[o + 3] = 255;
      }
    }
    this._bufCtx.putImageData(img, 0, 0);
    ctx.clearRect(0, 0, this.bgCanvas.width, this.bgCanvas.height);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(this._buf, 0, 0, this.bgCanvas.width, this.bgCanvas.height);
    if (!staticMode) {
      var t1 = (typeof performance !== 'undefined' && performance.now)
        ? performance.now() : Date.now();
      var cost = t1 - t0;
      this._2dCost = this._2dCost == null ? cost : (this._2dCost * 0.7 + cost * 0.3);
      if (this._2dCost > 15 && maxCells > 5000) {
        this._2dMaxCells = Math.max(5000, Math.round(maxCells * 0.72));
      } else if (this._2dCost < 7 && maxCells < 28000) {
        this._2dMaxCells = Math.min(28000, Math.round(maxCells * 1.2));
      }
      if (this._2dCost > 45 && this._2dMaxCells <= 5000) {
        this._2dSlowCount = (this._2dSlowCount || 0) + 1;
        if (this._2dSlowCount >= 3) {
          // Graphically insufficient: keep this qualitative static frame.
          this._2dStatic = true;
          this._cancelLocalTransitions('fallback-static');
        }
      } else if (this._2dCost <= 45) {
        this._2dSlowCount = 0;
      }
    }
  };

  function fastRand(x, y) {
    var h = Math.imul(x | 0, 374761393) ^ Math.imul(y | 0, 668265263);
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
  }
  function valueNoise(x, y) {
    var xi = Math.floor(x), yi = Math.floor(y);
    var xf = x - xi, yf = y - yi;
    var u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    var a = fastRand(xi, yi), b = fastRand(xi + 1, yi);
    var c = fastRand(xi, yi + 1), d = fastRand(xi + 1, yi + 1);
    return lerp(lerp(a, b, u), lerp(c, d, u), v);
  }

  // ── Brain ────────────────────────────────────────────────────────────────
  Scene.prototype._initBrain = function () {
    if (!this.brainCanvas) return;
    var c = this.brainCanvas;
    c.width = BRAIN_COLS_CSS;
    c.height = BRAIN_ROWS_CSS;
    this.brainCtx = c.getContext('2d');
    var host = c.parentNode;
    if (host) {
      var noise = host.querySelector('canvas[data-neural-brain-noise]');
      if (!noise) {
        noise = document.createElement('canvas');
        noise.setAttribute('data-neural-brain-noise', '');
        noise.setAttribute('aria-hidden', 'true');
        noise.className = 'nc-brain__noise';
        host.insertBefore(noise, c);
      }
      this.noiseCanvas = noise;
      noise.width = 160;
      noise.height = 140;
      this.noiseCtx = noise.getContext('2d');
    }
    this._loadAtlas();
  };

  Scene.prototype._loadAtlas = function () {
    var self = this;
    if (!STATIC_IMG && !STATIC_FAILED) {
      STATIC_IMG = new Image();
      STATIC_IMG.decoding = 'async';
      STATIC_IMG.onload = function () {
        STATIC_READY = true;
        for (var i = 0; i < STATIC_WAITERS.length; i++) {
          var w = STATIC_WAITERS[i];
          if (w && w._drawBrain) w._drawBrain(0, true);
        }
        STATIC_WAITERS = [];
      };
      STATIC_IMG.onerror = function () { STATIC_FAILED = true; };
      STATIC_IMG.src = '/static/neural/brain/prisma-static.png?v=' + VERSION;
    }
    if (ATLAS_READY && ATLAS) {
      this.atlas = ATLAS;
      this.atlasReady = true;
      this._drawBrain(this.sceneTime, true);
      return;
    }
    if (!ATLAS && !ATLAS_FAILED) {
      ATLAS = new Image();
      ATLAS.decoding = 'async';
      ATLAS.onload = function () {
        ATLAS_READY = true;
        for (var i = 0; i < ATLAS_WAITERS.length; i++) {
          var w = ATLAS_WAITERS[i];
          if (w) {
            w.atlas = ATLAS;
            w.atlasReady = true;
            w._drawBrain(w.sceneTime, true);
          }
        }
        ATLAS_WAITERS = [];
      };
      ATLAS.onerror = function () {
        ATLAS_FAILED = true;
        for (var i = 0; i < ATLAS_WAITERS.length; i++) {
          if (ATLAS_WAITERS[i]) {
            ATLAS_WAITERS[i].atlasReady = false;
            ATLAS_WAITERS[i]._drawBrain(0, true);
          }
        }
        ATLAS_WAITERS = [];
      };
      ATLAS.src = '/static/neural/brain/prisma-atlas.png?v=' + VERSION;
    }
    this.atlas = ATLAS;
    this.atlasReady = ATLAS_READY && !!ATLAS;
    if (!this.atlasReady) ATLAS_WAITERS.push(this);
    if (!STATIC_READY && !STATIC_FAILED) STATIC_WAITERS.push(this);
    this._drawBrain(this.sceneTime, true);
  };

  Scene.prototype.attachBrain = function () {
    var c = this.root ? this.root.querySelector('[data-neural-brain]') : null;
    if (!c) {
      if (this._brainIO) { this._brainIO.disconnect(); this._brainIO = null; }
      this.brainCanvas = null;
      this.brainCtx = null;
      return;
    }
    if (c !== this.brainCanvas || !this.brainCtx) {
      this.brainCanvas = c;
      c.width = BRAIN_COLS_CSS;
      c.height = BRAIN_ROWS_CSS;
      this.brainCtx = c.getContext('2d');
      if (this._brainIO) this._brainIO.disconnect();
      this._observeBrain();
    }
    var host = c.parentNode;
    if (host && !host.querySelector('canvas[data-neural-brain-noise]')) {
      var noise = document.createElement('canvas');
      noise.setAttribute('data-neural-brain-noise', '');
      noise.setAttribute('aria-hidden', 'true');
      noise.className = 'nc-brain__noise';
      host.insertBefore(noise, c);
      this.noiseCanvas = noise;
      noise.width = 160;
      noise.height = 140;
      this.noiseCtx = noise.getContext('2d');
    }
    if (!this.atlas && !ATLAS_FAILED) this._loadAtlas();
    this._drawBrain(this.sceneTime, true);
    this._drawBrainNoise(this.sceneTime, true);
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
    var still = this.reduced || this._mode() === 'off';
    var frame;
    if (still) {
      frame = 0;
    } else {
      var t = (typeof time === 'number' && isFinite(time)) ? time : this.sceneTime;
      // 64 unique frames over one full sinusoidal cycle at 8 fps = 8 s.
      frame = ((Math.floor(t * 8) % BRAIN_FRAMES) + BRAIN_FRAMES) % BRAIN_FRAMES;
    }
    this.brainFrame = frame;
    ctx.clearRect(0, 0, BRAIN_COLS_CSS, BRAIN_ROWS_CSS);
    ctx.imageSmoothingEnabled = false;
    if (this.atlasReady && this.atlas) {
      var col = frame % BRAIN_COLS;
      var row = Math.floor(frame / BRAIN_COLS);
      var flicker = still ? 1 : 0.94 + rand(Math.floor(this.sceneTime * 8)) * 0.06;
      ctx.globalAlpha = flicker;
      ctx.drawImage(this.atlas, col * BRAIN_COLS_CSS, row * BRAIN_ROWS_CSS,
                    BRAIN_COLS_CSS, BRAIN_ROWS_CSS, 0, 0,
                    BRAIN_COLS_CSS, BRAIN_ROWS_CSS);
      // rare local signal displacement (never text)
      if (!still && (this.sceneTime % 7.3) < 0.18) {
        ctx.globalCompositeOperation = 'lighter';
        ctx.globalAlpha = 0.14;
        ctx.drawImage(this.atlas, col * BRAIN_COLS_CSS, row * BRAIN_ROWS_CSS,
                      BRAIN_COLS_CSS, BRAIN_ROWS_CSS, -1, 0,
                      BRAIN_COLS_CSS, BRAIN_ROWS_CSS);
        ctx.drawImage(this.atlas, col * BRAIN_COLS_CSS, row * BRAIN_ROWS_CSS,
                      BRAIN_COLS_CSS, BRAIN_ROWS_CSS, 1, 0,
                      BRAIN_COLS_CSS, BRAIN_ROWS_CSS);
        ctx.globalCompositeOperation = 'source-over';
      }
      ctx.globalAlpha = 1;
    } else if (STATIC_READY && STATIC_IMG) {
      // Static frame of the same object while the atlas is cold/offline.
      ctx.drawImage(STATIC_IMG, 0, 0, BRAIN_COLS_CSS, BRAIN_ROWS_CSS);
    }
  };

  // Local cold light video-noise field behind the transparent brain silhouette,
  // strictly inside the brain window (no dark rectangle, no global VHS).
  Scene.prototype._drawBrainNoise = function (time, force) {
    var c = this.noiseCanvas;
    var ctx = this.noiseCtx;
    if (!c || !ctx) return;
    var W = c.width, H = c.height;
    if (!this._noiseImg || this._noiseImg.width !== W || this._noiseImg.height !== H) {
      this._noiseImg = ctx.createImageData(W, H);
    }
    var img = this._noiseImg;
    var data = img.data;
    var still = this.reduced || this._mode() === 'off';
    var t = still ? 0 : ((typeof time === 'number' && isFinite(time)) ? time : this.sceneTime);
    var ph = t * 0.28;
    var glitchPhase = still ? 0 : Math.floor(t * 6);
    for (var y = 0; y < H; y++) {
      var v = y / H;
      // Horizontal irregularity: thin shifting rows and weak line streaks.
      var rowSeed = fastRand(Math.floor(y / 2), glitchPhase * 13 | 0);
      var glitchRow = !still && rowSeed > 0.94;
      var lineRow = !still && (y % 3 === 0) && fastRand(y * 3, glitchPhase * 7 | 0) > 0.72;
      var shift = glitchRow ? (fastRand(y * 3 + 1, glitchPhase) - 0.5) * 0.22 : 0;
      var rowGain = glitchRow ? 0.34 : (lineRow ? 0.12 : 0);
      for (var x = 0; x < W; x++) {
        var u = x / W + shift;
        var n1 = valueNoise(u * 4.4 + Math.sin(ph) * 0.8, v * 4.0 + Math.cos(ph) * 0.5);
        var n2 = valueNoise(u * 12.0 + 3.1, v * 11.0 - ph * 0.35);
        var n3 = valueNoise(u * 26.0 + 8.2, v * 24.0 + ph * 0.2);
        // Non-uniform density with real dark gaps (never a solid white fill).
        var dens = clamp((n1 * 0.46 + n2 * 0.32 + n3 * 0.22 - 0.36) * 3.5, 0, 1);
        dens = clamp(dens + rowGain, 0, 1);
        var pulse = 0.84 + 0.16 * Math.sin(t * 1.05 + v * 9.0);
        dens *= pulse;
        // Fine per-pixel cold video grain, bounded inside the brain window.
        var grain = fastRand(x * 7 + 13, y * 11 + (glitchPhase * 5 | 0)) - 0.5;
        var lum = 78 + 138 * dens + grain * 34;
        var o = (y * W + x) * 4;
        data[o] = Math.round(lum * 0.70 + 18);
        data[o + 1] = Math.round(lum * 0.82 + 18);
        data[o + 2] = Math.round(Math.min(255, lum * 0.98 + 28));
        data[o + 3] = Math.round(56 + 186 * dens + grain * 18);
      }
    }
    ctx.putImageData(img, 0, 0);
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
    if (q === this.quality && this._sceneApplied) return;
    this.quality = q;
    if (q !== 'auto') this._autoMode = q === 'off' ? 'full' : q;
    this.stats.mode = q;
    if (this.root && this.root.setAttribute) this.root.setAttribute('data-quality', q);
    this._applyMode();
  };

  // Kept as a compatibility hook only: global VHS texture is permanent and
  // old neural.vhs=0 preferences must not disable it.
  Scene.prototype.setVhs = function () {
    this.vhs = true;
    if (this.root && this.root.setAttribute) this.root.setAttribute('data-vhs', 'on');
    this._applyVhs();
  };

  Scene.prototype._cancelRevealTransitions = function (keepFixed) {
    if (!this.vendor.revealCleanups.length && this._transitionOwner !== 'decrypt') {
      return;
    }
    if (keepFixed && this._revealTarget && this._revealRect &&
        this._revealTarget.isConnected && this._revealTarget.getBoundingClientRect) {
      var cur = this._revealTarget.getBoundingClientRect();
      if (Math.abs(cur.left - this._revealRect.left) <= 2 &&
          Math.abs(cur.top - this._revealRect.top) <= 2 &&
          Math.abs(cur.right - this._revealRect.right) <= 2 &&
          Math.abs(cur.bottom - this._revealRect.bottom) <= 2) {
        return;
      }
    }
    this.vendor.revealSeq++;
    var cleanups = this.vendor.revealCleanups.splice(0);
    for (var i = 0; i < cleanups.length; i++) {
      try { cleanups[i](); } catch (e) {}
    }
    if (this._transitionOwner === 'decrypt') this._transitionOwner = null;
    this._revealRect = null;
    this._revealTarget = null;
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
      if (all[j].cleanup) { try { all[j].cleanup(); } catch (e) {} }
    }
    this.decrypts = [];
    this.selectBursts = [];
    this._transitionOwner = null;
    this._revealRect = null;
    this._revealTarget = null;
  };

  Scene.prototype._cancelLocalTransitions = function (reason) {
    // Explicit target arbitration: input/menu/select/route/resize/hidden
    // cancel incompatible masks and stale captures immediately.
    if (reason === 'input' || reason === 'select' || reason === 'menu' ||
        reason === 'route' || reason === 'resize' || reason === 'hidden' ||
        reason === 'pagehide' || reason === 'scroll') {
      this._clearTransitions();
      if (reason !== 'scroll') this._cancelScrollItems();
    }
  };
  Scene.prototype.setSelectOpen = function (open) {
    if (open) {
      this._cancelLocalTransitions('select');
      this._transitionOwner = 'select';
    } else if (this._transitionOwner === 'select') {
      this._transitionOwner = null;
    }
  };

  Scene.prototype._applyVhs = function () {
    var active = this._mode() !== 'off' && this.visible;
    if (active) this._refreshVhs(); else this._disposeVhs();
  };

  Scene.prototype._applyMode = function () {
    var mode = this._mode();
    var wasStatic = this._staticMode === true;
    this._sceneApplied = true;
    this.stats.mode = this.quality;
    this.stats.effective = mode;
    this._staticMode = (mode === 'off');
    if (this.root && this.root.setAttribute) {
      this.root.setAttribute('data-reduced', this.reduced ? '1' : '0');
      this.root.setAttribute('data-quality', this.quality);
      this.root.setAttribute('data-vhs', 'on');
    }
    if (mode === 'off') {
      // True static mode: no scene loop, no VHS WebGL engine, no
      // Particle Scroll overlay and no transition masks; static VHS texture
      // stays visible through CSS (no continuous animation).
      this._clearTransitions();
      this._cancelScrollItems();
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
    this._resetScheduler();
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
      this._renderGL(this.sceneTime);
    } else if (!this.glLost) {
      this._ensure2d();
      this._render2d(this.sceneTime, true);
    }
    if (this.brainCtx) {
      this._drawBrain(this.sceneTime, true);
      this._drawBrainNoise(this.sceneTime, true);
    }
  };

  Scene.prototype._resetScheduler = function () {
    this._tickPrev = null;
    this._accum = 0;
  };

  Scene.prototype._wake = function () {
    if (this.running || !this.visible || this._bfcachePaused) return;
    if (this._mode() === 'off') return;
    this.running = true;
    this.raf = requestAnimationFrame(this._tick);
  };

  Scene.prototype._cancel = function () {
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.running = false;
    this._resetScheduler();
  };

  Scene.prototype._tick = function (ms) {
    var self = this;
    this.running = false;
    if (!this.visible) {
      this._resetScheduler();
      return;
    }
    var mode = this._mode();
    if (mode === 'off') {
      this._resetScheduler();
      return;
    }
    if (typeof ms !== 'number' || !isFinite(ms)) ms = this._tickMs + 16.67;
    var first = this._tickPrev == null;
    var dt = 0;
    if (!first) {
      dt = ms - this._tickPrev;
      if (!isFinite(dt) || dt < 0) dt = 0;
      if (dt > 250) dt = 250;
    }
    this._tickPrev = ms;
    this._tickMs = ms;
    if (!first) {
      this.sceneTime += dt / 1000;
      this.frameTimes.push(dt);
      if (this.frameTimes.length > 90) this.frameTimes.shift();
    }
    var period = mode === 'light' ? this._periodLight : this._periodFull;
    var doRender = first;
    if (!first) {
      this._accum += dt;
      if (this._accum >= period - 1e-6) {
        doRender = true;
        // Preserve fractional remainder; discard excess backlog after a hitch.
        this._accum = Math.min(this._accum - period, period - 0.001);
        if (this._accum < 0) this._accum = 0;
      }
    } else {
      this._accum = 0;
    }

    if (doRender) {
      var t0 = (typeof performance !== 'undefined' && performance.now)
        ? performance.now() : ms;
      if (this.glLost) {
        // static CSS fallback until webglcontextrestored
      } else if (this.threadOk) {
        this._renderGL(this.sceneTime);
      } else if (!this._2dStatic) {
        this._render2d(this.sceneTime, false);
      }
      var cost = ((typeof performance !== 'undefined' && performance.now)
        ? performance.now() : ms) - t0;
      this.effectTimes.push(cost);
      if (this.effectTimes.length > 60) this.effectTimes.shift();
      this.stats.frames++;
    }

    if (this.brainVisible && this.brainCtx) {
      if (!this._brainLast || ms - this._brainLast >= 125) {
        this._brainLast = ms;
        this._drawBrain(this.sceneTime);
        this._drawBrainNoise(this.sceneTime);
      }
    }

    this._updateStats(dt, doRender ? 1 : 0);
    if (this.quality === 'auto') this._autoTune(ms, dt);
    if (this.visible && this._mode() !== 'off') {
      this.running = true;
      this.raf = requestAnimationFrame(this._tick);
    }
  };

  Scene.prototype._autoTune = function (ms, dt) {
    if (this.quality !== 'auto') return;
    if (this.frameTimes.length < 45) return;
    if (this._autoCooldownUntil && ms < this._autoCooldownUntil) return;
    var sorted = this.frameTimes.slice().sort(function (a, b) { return a - b; });
    var p95 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))];
    var effAvg = 0;
    for (var i = 0; i < this.effectTimes.length; i++) effAvg += this.effectTimes[i];
    effAvg /= Math.max(1, this.effectTimes.length);
    // Full RAF series (p95/avg) AND effect compute cost are considered;
    // hysteresis + cooldown avoid toggling back and forth.
    var slow = p95 > 34 || effAvg > 14;
    var fast = p95 <= 21 && effAvg <= 7;
    if (slow) {
      this.fastSince = 0;
      if (!this.slowSince) this.slowSince = ms;
      if (ms - this.slowSince > 1500 && this._autoMode !== 'light') {
        this._autoMode = 'light';
        this.slowSince = 0;
        this.fastSince = 0;
        this.frameTimes = [];
        this.effectTimes = [];
        this._autoCooldownUntil = ms + 8000;
        this._resizeTargets();
        this._applyVhs();
        this._renderStatic();
      }
    } else if (fast) {
      this.slowSince = 0;
      if (!this.fastSince) this.fastSince = ms;
      if (ms - this.fastSince > 8000 && this._autoMode === 'light') {
        this._autoMode = 'full';
        this.slowSince = 0;
        this.fastSince = 0;
        this.frameTimes = [];
        this.effectTimes = [];
        this._autoCooldownUntil = ms + 8000;
        this._resizeTargets();
        this._applyVhs();
      }
    } else {
      this.slowSince = 0;
      this.fastSince = 0;
    }
  };

  Scene.prototype._updateStats = function (dt, rendered) {
    if (!this.frameTimes.length) return;
    // Cheap rolling update instead of copying/sorting every frame.
    if (this._statsFrameCounter == null) this._statsFrameCounter = 0;
    this._statsFrameCounter++;
    if (this._statsFrameCounter % 15 !== 0) return;
    var s = 0;
    for (var i = 0; i < this.frameTimes.length; i++) s += this.frameTimes[i];
    var avg = +(s / this.frameTimes.length).toFixed(2);
    var sorted = this.frameTimes.slice().sort(function (a, b) { return a - b; });
    var p95 = +(sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))]).toFixed(2);
    var es = 0;
    for (var j = 0; j < this.effectTimes.length; j++) es += this.effectTimes[j];
    var eff = +(es / Math.max(1, this.effectTimes.length)).toFixed(2);
    this.stats.avgMs = avg;
    this.stats.p95Ms = p95;
    this.stats.effectMs = eff;
    this.stats.cadence = Math.round(1000 / (this._mode() === 'light' ? this._periodLight : this._periodFull));
  };

  Scene.prototype.dispose = function () {
    var self = this;
    try {
      this._cancel();
      if (this._resizeRaf) cancelAnimationFrame(this._resizeRaf);
      if (this._resizeTimer) clearTimeout(this._resizeTimer);
      window.removeEventListener('resize', this._onResize);
      window.removeEventListener('orientationchange', this._onResize);
      window.removeEventListener('pagehide', this._onPageHide);
      window.removeEventListener('pageshow', this._onPageShow);
      document.removeEventListener('visibilitychange', this._onVisibility);
      if (this._onAnyScroll) {
        window.removeEventListener('scroll', this._onAnyScroll, true);
        this._onAnyScroll = null;
      }
      if (this._onDocInput) {
        document.removeEventListener('focusin', this._onDocInput, true);
        document.removeEventListener('input', this._onDocInput, true);
        this._onDocInput = null;
      }
      if (this._onDocCopy) {
        document.removeEventListener('copy', this._onDocCopy, true);
        this._onDocCopy = null;
      }
      if (this._reducedQuery && this._reducedQuery.removeEventListener && this._onReduced) {
        this._reducedQuery.removeEventListener('change', this._onReduced);
      }
      if (this._brainIO) this._brainIO.disconnect();
      if (this.vendor.vhsObserver) { this.vendor.vhsObserver.disconnect(); this.vendor.vhsObserver = null; }
      if (this.vendor.scrollObserver) { this.vendor.scrollObserver.disconnect(); this.vendor.scrollObserver = null; }
      this._clearTransitions();
      this._cancelScrollItems();
      this._disposeVhs();
      this.detachScroll();
      if (this.bgCanvas) {
        this.bgCanvas.removeEventListener('webglcontextlost', this._onContextLost);
        this.bgCanvas.removeEventListener('webglcontextrestored', this._onContextRestored);
      }
      if (this.root && this.root.removeEventListener) {
        this.root.removeEventListener('pointermove', this._onPointer);
        this.root.removeEventListener('pointerleave', this._onPointer);
        if (this._onRootInput) {
          this.root.removeEventListener('focusin', this._onRootInput, true);
          this.root.removeEventListener('input', this._onRootInput, true);
        }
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
      if (this.root && this.root.removeAttribute) {
        this.root.removeAttribute('data-gl-lost');
        this.root.removeAttribute('data-reduced');
      }
      this.atlas = null;
      // Release DOM canvases so leaving the surface leaves no hidden
      // GPU/canvas objects behind. They are recreated in init().
      var canvases = [this.bgCanvas, this.brainCanvas, this.noiseCanvas];
      for (var ci = 0; ci < canvases.length; ci++) {
        var cv = canvases[ci];
        if (!cv) continue;
        try { cv.width = 0; cv.height = 0; } catch (e) {}
        if (cv.parentNode) cv.parentNode.removeChild(cv);
      }
      this.bgCanvas = null;
      this.brainCanvas = null;
      this.brainCtx = null;
      this.noiseCanvas = null;
      this.noiseCtx = null;
      this._ctx2d = null;
      this._buf = null;
      this._img = null;
      this._field = null;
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

  // ── VHS (original Canvas UI GLSL engine, procedural signal source) ───────
  Scene.prototype._ensureVhsOutput = function () {
    var box = this.root ? this.root.querySelector('.nc-vhs') : null;
    if (!box) return null;
    var out = box.querySelector('canvas.nc-vhs-output');
    if (!out) {
      out = document.createElement('canvas');
      out.className = 'nc-vhs-output';
      out.setAttribute('aria-hidden', 'true');
      out.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;z-index:1;display:block;pointer-events:none;';
      box.appendChild(out);
    }
    this.vendor.vhsOutput = out;
    return out;
  };

  Scene.prototype._initVhs = function () {
    // No DOM MutationObserver / DOM snapshot: VHS texture is procedural and
    // independent from page content, so it never disappears on DOM updates.
    var self = this;
    var box = this.root ? this.root.querySelector('.nc-vhs') : null;
    if (!box) return;
    this._ensureVhsOutput();
    if (!this._vhsReadyHook && root && root.addEventListener) {
      this._vhsReadyHook = true;
      root.addEventListener('neural-modules-ready', function () {
        if (STATE.inst !== self) return;
        self._applyVhs();
      });
    }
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

  Scene.prototype._resizeVhs = function () {
    var out = this.vendor.vhsOutput;
    if (!out) return;
    var w = Math.max(2, Math.round(this.cssW));
    var h = Math.max(2, Math.round(this.cssH));
    var dpr = Math.min(1.35, window.devicePixelRatio || 1);
    var pw = Math.max(2, Math.round(w * dpr));
    var ph = Math.max(2, Math.round(h * dpr));
    if (out.width !== pw || out.height !== ph) {
      out.width = pw; out.height = ph;
      if (this.vendor.vhs) {
        try { this.vendor.vhs.resize(); } catch (e) {}
      }
    }
  };

  // Procedural sparse cold signal texture: moving flecks / scanline noise
  // through the original VHS shader, never a raster copy of the DOM text.
  Scene.prototype._drawVhsSignal = function (canvas, w, h) {
    var gw = Math.max(96, Math.min(320, Math.round(w / 3)));
    var gh = Math.max(64, Math.min(200, Math.round(h / 3)));
    if (canvas.width !== gw || canvas.height !== gh) {
      canvas.width = gw; canvas.height = gh;
    }
    var ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, gw, gh);
    var img = ctx.createImageData(gw, gh);
    var d = img.data;
    for (var y = 0; y < gh; y++) {
      var band = rand(y * 3.7 + 1.3);
      var lineOn = band > 0.86;
      for (var x = 0; x < gw; x++) {
        var n = rand(x * 1.7 + y * 13.1);
        var a = 0;
        if (lineOn && n > 0.45) a = 28 + Math.floor(rand(x + y * 5.3) * 50);
        else if (n > 0.994) a = 80 + Math.floor(rand(x * 3 + y) * 70);
        if (!a) continue;
        var cold = rand(x * 5.1 + y * 2.9);
        var o = (y * gw + x) * 4;
        d[o] = 170 + Math.floor(cold * 60);
        d[o + 1] = 190 + Math.floor(cold * 50);
        d[o + 2] = 235;
        d[o + 3] = a;
      }
    }
    ctx.putImageData(img, 0, 0);
  };

  Scene.prototype.invalidateVhs = function () {
    // Base CSS texture is permanent; never hide it or the engine output while
    // refreshing. The engine texture is procedural, so no recapture is needed.
    var out = this.vendor.vhsOutput;
    if (out && out.style) out.style.visibility = 'visible';
  };

  Scene.prototype._refreshVhs = function () {
    var self = this;
    if (!this.vhs || this._mode() === 'off' || !this.visible) return;
    if (this.reduced) return;
    if (!window.NeuralVendor || !window.NeuralVendor.hasCanvasUI ||
        !window.NeuralVendor.hasCanvasUI()) return;
    if (!this._ensureVhsOutput()) return;
    this._resizeVhs();
    var out = this.vendor.vhsOutput;
    var src = this.vendor.vhsSource;
    if (!src) {
      src = document.createElement('canvas');
      this.vendor.vhsSource = src;
    }
    if (!this.vendor.vhs) {
      var box = this.root.querySelector('.nc-vhs');
      this._drawVhsSignal(src, out.width || 320, out.height || 180);
      try {
        this.vendor.vhs = NeuralVendor.createVHS({
          source: src, content: this.root, output: out, raster: true
        }, {
          speed: 0.45, wave: 0.28, jitter: 0.1, crease: 0.05,
          switching: 0.025, switchingHeight: 0.015, bloom: 0.16,
          aberration: 0.9, acBeat: 0.28, grain: 0.05, scanlines: 0.06,
          vignette: 0, barrel: 0, saturation: 1, exposure: 1
        });
      } catch (e) { this.vendor.vhs = null; }
      if (!this.vendor.vhs) {
        if (box) box.classList.remove('has-engine');
        return;
      }
      if (box) box.classList.add('has-engine');
      try { this.vendor.vhs.resize(); } catch (e2) {}
      out.style.visibility = 'visible';
    } else {
      // Resize only: regenerate procedural source when dimensions changed.
      var lastW = src.width, lastH = src.height;
      var wantW = Math.max(96, Math.min(320, Math.round((out.width || 320) / 3)));
      var wantH = Math.max(64, Math.min(200, Math.round((out.height || 180) / 3)));
      if (lastW !== wantW || lastH !== wantH) {
        this._drawVhsSignal(src, out.width || 320, out.height || 180);
        try {
          this.vendor.vhs.resize();
          this.vendor.vhs.setOptions({ grain: 0.05, scanlines: 0.06 });
        } catch (e3) {}
      }
    }
  };

  // ── Particle Scroll (original Canvas UI engine, local section transitions) ─
  var SCROLL_EXCLUDE = [
    '.module-toolbar', '[data-status-logs]', '.status-logs', '#status-logs',
    '.logs-panel', '.log-panel', '.status-graph', '[data-cog-map]',
    '.cognition-graph', '.graph', '.chart', '.mem-list', '.log-row',
    '.palette-root', '.modal-backdrop', '.model-task-drawer', '.shop-modal',
    '.nc-home-hero .nc-home-brain-frame', '.cui-ps-popup', 'input',
    'textarea', 'select', '[contenteditable="true"]'
  ].join(',');
  // Reveal targets may live inside dialogs/editors (including modal wrappers),
  // so only live logs/graphs/toolbars/fields are excluded here.
  var REVEAL_EXCLUDE = [
    '.module-toolbar', '[data-status-logs]', '.status-logs', '#status-logs',
    '.logs-panel', '.log-panel', '.status-graph', '[data-cog-map]',
    '.cognition-graph', '.graph', '.chart', '.mem-list', '.log-row',
    '.palette-root', '.cui-ps-popup', 'input', 'textarea', 'select',
    '[contenteditable="true"]'
  ].join(',');

  function _rectVisible(r, vh) {
    return r.bottom > 0 && r.top < vh && r.width > 8 && r.height > 8;
  }

  Scene.prototype._scrollCandidates = function (scroller) {
    var doc = (this.root && this.root.ownerDocument) || document;
    if (!doc || !doc.querySelectorAll) return [];
    if (scroller && scroller.querySelector && !scroller.querySelector('.nc-page-frame') &&
        scroller !== doc) {
      // When a section element is passed, use the frame content as the container.
      var frame = scroller.closest ? scroller.closest('.nc-page-frame') : null;
      if (frame) scroller = frame;
    }
    var content = doc.querySelector('.nc-page-frame .nc-frame__content') ||
                  doc.querySelector('.nc-page-frame') || doc;
    var nodes = content.querySelectorAll(
      '.nc-home-summary, .hub-head, .module-group, .w10-section, ' +
      '.status-grid > .card, .hub-card, .nc-frame__content > .card, ' +
      '.nc-frame__content > section, .w10-panel > .card'
    );
    var out = [];
    var vh = window.innerHeight || this.cssH;
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      if (!el || !el.getBoundingClientRect) continue;
      if (el.closest && el.closest(SCROLL_EXCLUDE)) continue;
      var r = el.getBoundingClientRect();
      if (!_rectVisible(r, vh)) continue;
      // Skip blocks that are mostly live logs/graphs/forms.
      if (r.height > (window.innerHeight || this.cssH) * 1.6) continue;
      try {
        var ae = document.activeElement;
        if (ae && ae !== document.body && el.contains(ae)) continue;
      } catch (e0) {}
      try {
        if (el.querySelector('canvas, .chart, .graph, .cui-ps-popup, [data-status-logs], #status-logs')) continue;
      } catch (e1) {}
      out.push({ el: el, rect: r });
    }
    return out;
  };

  Scene.prototype._cancelScrollItems = function () {
    var items = this.vendor.scrollItems || [];
    for (var i = 0; i < items.length; i++) {
      var item = items[i];
      if (!item) continue;
      item.alive = false;
      if (item.timer) { clearTimeout(item.timer); item.timer = null; }
      if (item.settleTimer) { clearTimeout(item.settleTimer); item.settleTimer = null; }
      if (item.mo) { try { item.mo.disconnect(); } catch (e) {} item.mo = null; }
      if (item.engine) { try { item.engine.destroy(); } catch (e2) {} item.engine = null; }
      if (item.output) {
        if (item.output.parentNode) item.output.parentNode.removeChild(item.output);
        var oi = this.overlays.indexOf(item.output);
        if (oi >= 0) this.overlays.splice(oi, 1);
      }
      if (item.source) { item.source.width = 0; item.source.height = 0; }
    }
    this.vendor.scrollItems = [];
    this.vendor.scroll = null;
    this._transitionOwner = this._transitionOwner === 'scroll' ? null : this._transitionOwner;
  };

  Scene.prototype.attachScroll = function (elements) {
    var self = this;
    this.detachScroll();
    this.scrollEls = [];
    if (this.reduced || this._mode() === 'off') return;
    var first = elements && elements[0];
    var main = this.root ? this.root.querySelector('.nc-main') : null;
    var scroller = (first && first.closest ? (first.closest('.nc-main') || first.closest('.scroll-area')) : null)
      || main;
    if (!scroller) return;
    this.scrollHost = scroller;
    this.scrollEls = (elements || []).slice();
    this._lastScrollTop = scroller.scrollTop || 0;
    var onScroll = function () {
      self._onScroll();
    };
    scroller.addEventListener('scroll', onScroll, { passive: true });
    this.scrollListeners.push([scroller, 'scroll', onScroll]);
    // Cancel local scroll transition when the scroller loses relevance.
    this._scrollResize = function () { self._cancelScrollItems(); };
    window.addEventListener('resize', this._scrollResize, { passive: true });
  };

  Scene.prototype.detachScroll = function () {
    if (this.vendor.scrollObserver) {
      try { this.vendor.scrollObserver.disconnect(); } catch (e) {}
      this.vendor.scrollObserver = null;
    }
    this._cancelScrollItems();
    for (var i = 0; i < this.scrollListeners.length; i++) {
      var l = this.scrollListeners[i];
      try { l[0].removeEventListener(l[1], l[2]); } catch (e) {}
    }
    this.scrollListeners = [];
    if (this._scrollResize) {
      window.removeEventListener('resize', this._scrollResize);
      this._scrollResize = null;
    }
    this.scrollHost = null;
    this.scrollEls = [];
  };

  Scene.prototype._layoutScrollItem = function (item) {
    if (!item || !item.alive || !item.block) return false;
    var r = item.block.getBoundingClientRect();
    var vh = window.innerHeight || this.cssH;
    var top = Math.max(0, r.top);
    var bottom = Math.min(vh, r.bottom);
    if (bottom - top < 4 || r.width < 8) return false;
    var out = item.output;
    out.style.left = Math.round(r.left) + 'px';
    out.style.top = Math.round(top) + 'px';
    out.style.width = Math.max(1, Math.round(r.width)) + 'px';
    out.style.height = Math.max(1, Math.round(bottom - top)) + 'px';
    item.visibleTop = top;
    item.blockTop = r.top;
    item.visibleHeight = bottom - top;
    // Keep source canvas cropped to the visible block slice.
    if (item.snap && item.source) {
      var dpr = Math.min(1.5, window.devicePixelRatio || 1);
      var sw = Math.max(2, Math.round((r.width) * dpr));
      var sh = Math.max(2, Math.round((bottom - top) * dpr));
      if (item.source.width !== sw || item.source.height !== sh) {
        item.source.width = sw; item.source.height = sh;
      }
      var sctx = item.source.getContext('2d');
      if (sctx) {
        sctx.clearRect(0, 0, sw, sh);
        var scaleX = item.snap.width / Math.max(1, r.width);
        var scaleY = item.snap.height / Math.max(1, item.blockHeight || r.height);
        var sy = Math.max(0, top - r.top);
        sctx.drawImage(item.snap,
          Math.max(0, (0) * scaleX),
          sy * scaleY,
          Math.min(item.snap.width, Math.max(1, r.width * scaleX)),
          Math.min(item.snap.height - sy * scaleY, Math.max(1, (bottom - top) * scaleY)),
          0, 0, sw, sh);
      }
    }
    if (item.engine) {
      if (item.engine.invalidateSource) item.engine.invalidateSource();
      if (item.engine.poke) item.engine.poke();
    }
    return true;
  };

  Scene.prototype._startScrollItem = function (candidate, phase) {
    var self = this;
    if (!window.NeuralVendor || !window.NeuralVendor.hasCapture ||
        !window.NeuralVendor.hasCapture()) return;
    if (this._transitionOwner === 'decrypt' || this._transitionOwner === 'select') return;
    // Only one local scroll transition at a time; drop any previous item.
    if (this.vendor.scrollItems && this.vendor.scrollItems.length) {
      this._cancelScrollItems();
    }
    var block = candidate.el;
    var epoch = this.vendor.scrollEpoch = (this.vendor.scrollEpoch || 0) + 1;
    var out = document.createElement('canvas');
    out.className = 'nc-vendor-overlay nc-scroll-overlay';
    out.setAttribute('aria-hidden', 'true');
    out.style.cssText = 'position:fixed;z-index:36;pointer-events:none;display:block;visibility:hidden;';
    this.root.appendChild(out);
    this.overlays.push(out);
    var src = document.createElement('canvas');
    var item = {
      block: block, output: out, source: src, engine: null, snap: null,
      alive: true, epoch: epoch, busy: true, timer: null, settleTimer: null,
      mo: null, phase: phase, blockHeight: block.getBoundingClientRect().height,
      visibleTop: 0, blockTop: 0, visibleHeight: 1, settling: false,
      rowTargetFn: null
    };
    this.vendor.scrollItems.push(item);
    this.vendor.scroll = item;
    this._transitionOwner = 'scroll';
    var rectAtStart = block.getBoundingClientRect();
    var routeEpoch = this.vendor.routeEpoch || 0;
    NeuralVendor.snapshot(block, { scale: 1, forScroll: true }).then(function (snap) {
      item.busy = false;
      if (!item.alive || epoch !== self.vendor.scrollEpoch ||
          !block.isConnected || routeEpoch !== (self.vendor.routeEpoch || 0) ||
          self.reduced || self._mode() === 'off') {
        return;
      }
      // If the block moved far while capturing, discard the stale capture.
      var nowRect = block.getBoundingClientRect();
      if (!_rectVisible(nowRect, window.innerHeight || self.cssH)) return;
      item.snap = snap;
      item.blockHeight = Math.max(1, nowRect.height);
      item.rowTargetFn = function (docRowY) {
        var r = block.getBoundingClientRect();
        var vh = window.innerHeight || self.cssH;
        var viewportY = r.top + docRowY;
        var band = Math.max(150, item.visibleHeight * 0.7);
        if (item.settling) return 1;
        if (item.phase >= 0) {
          var edge = vh - 26;
          return clamp(((edge - viewportY) + band * 0.25) / band, 0, 1);
        }
        var edgeTop = 26;
        return clamp(((viewportY - edgeTop) + band * 0.25) / band, 0, 1);
      };
      try {
        item.engine = NeuralVendor.createParticleScroll({
          source: src, content: block, output: out, raster: true,
          metrics: function () {
            var r = block.getBoundingClientRect();
            var vh = window.innerHeight || self.cssH;
            var visTop = Math.max(0, r.top);
            return {
              scrollTop: Math.max(0, visTop - r.top),
              scrollHeight: Math.max(1, r.height),
              clientHeight: Math.max(1, Math.min(vh, r.bottom) - visTop)
            };
          },
          rowTarget: function (y) { return item.rowTargetFn ? item.rowTargetFn(y) : 1; }
        }, {
          point: 0.72, band: Math.max(140, Math.round(item.visibleHeight * 0.7)),
          density: 2.4, size: 1.05, spread: 95,
          gravity: 0.22, drift: 0.45, swirl: 30, stagger: 0.68,
          fade: 0.55, settle: 0.42, smoothing: 0.55
        });
      } catch (e) { item.engine = null; }
      if (!item.engine) { self._cancelScrollItems(); return; }
      if (!self._layoutScrollItem(item)) { self._cancelScrollItems(); return; }
      out.style.visibility = 'visible';
      // Observe block for content mutations only during active transition.
      if (typeof MutationObserver === 'function') {
        item.mo = new MutationObserver(function () {
          self._cancelScrollItems();
        });
        try { item.mo.observe(block, { childList: true, subtree: true, characterData: true }); } catch (e) {}
      }
      self._armScrollSettle(item);
    }).catch(function () {
      item.busy = false;
      if (item.alive) self._cancelScrollItems();
    });
  };

  Scene.prototype._armScrollSettle = function (item) {
    var self = this;
    if (!item || !item.alive) return;
    if (item.timer) clearTimeout(item.timer);
    item.timer = setTimeout(function () {
      item.timer = null;
      if (!item.alive) return;
      item.settling = true;
      if (item.engine && item.engine.poke) item.engine.poke();
      if (item.settleTimer) clearTimeout(item.settleTimer);
      item.settleTimer = setTimeout(function () {
        item.settleTimer = null;
        self._cancelScrollItems();
      }, 300);
    }, 140);
  };

  Scene.prototype._onScroll = function () {
    // Scroll gestures cancel incompatible Decrypt masks (priority rules),
    // including a snapshot still in flight before its overlay is created.
    this._cancelRevealTransitions(true);
    if (this.reduced || this._mode() === 'off') return;
    if (this._transitionOwner === 'select') return;
    var scroller = this.scrollHost ||
      (this.root ? this.root.querySelector('.nc-main') : null);
    if (!scroller) return;
    if (this._scrollRaf) return;
    var self = this;
    this._scrollRaf = requestAnimationFrame(function () {
      self._scrollRaf = 0;
      self._processScroll(scroller);
    });
    if (this.vhs) this._wake();
  };

  Scene.prototype._processScroll = function (scroller) {
    var top = scroller.scrollTop || 0;
    var delta = top - (this._lastScrollTop || 0);
    this._lastScrollTop = top;
    if (Math.abs(delta) < 0.5) return;
    var vh = window.innerHeight || this.cssH;
    var direction = delta > 0 ? 1 : -1;
    var jump = Math.abs(delta) > vh * 1.35;
    var active = this.vendor.scroll;
    if (active && active.alive) {
      if (jump || active.phase !== direction) {
        // Direction change / multi-screen jump: discard intermediate targets.
        this._cancelScrollItems();
        active = null;
      }
    }
    var candidates = this._scrollCandidates(scroller);
    if (!candidates.length) {
      if (active) { active.settling = true; this._armScrollSettle(active); }
      return;
    }
    // Incoming edge band for current direction.
    var bandTop = direction > 0 ? vh * 0.58 : 0;
    var bandBottom = direction > 0 ? vh : vh * 0.42;
    var best = null, bestScore = -1;
    for (var i = 0; i < candidates.length; i++) {
      var c = candidates[i];
      var r = c.rect;
      // Do not overlap an active decrypt target block.
      if (this._transitionOwner === 'decrypt' && this._revealRect) {
        var inter = !(r.right < this._revealRect.left || r.left > this._revealRect.right ||
                      r.bottom < this._revealRect.top || r.top > this._revealRect.bottom);
        if (inter) continue;
      }
      var overlap = Math.max(0, Math.min(r.bottom, bandBottom) - Math.max(r.top, bandTop));
      if (overlap <= 0) continue;
      // Prefer blocks entering across the incoming edge.
      var entering = direction > 0 ? r.bottom > bandTop && r.top < vh
                                   : r.top < bandBottom && r.bottom > 0;
      if (!entering) continue;
      var score = overlap + (r.height < vh * 0.9 ? 10 : 0);
      if (score > bestScore) { bestScore = score; best = c; }
    }
    if (!best) {
      if (active) { active.settling = true; this._armScrollSettle(active); }
      return;
    }
    if (active && active.alive && active.block === best.el && active.snap) {
      active.settling = false;
      if (this._layoutScrollItem(active)) {
        this._armScrollSettle(active);
        return;
      }
    }
    if (active && active.block === best.el && active.busy) return;
    if (best.el.getBoundingClientRect().height > vh * 1.6) return;
    this._startScrollItem(best, direction);
  };

  // ── Decrypt Reveal (original Canvas UI engine, explicit local progress) ──
  Scene.prototype._routeEpoch = function () {
    this.vendor.routeEpoch = (this.vendor.routeEpoch || 0) + 1;
    this._cancelLocalTransitions('route');
  };

  Scene.prototype._pickRevealElement = function (el) {
    if (!el) return null;
    try {
      var vw = window.innerWidth || this.cssW || 1440;
      var vh = window.innerHeight || this.cssH || 900;
      // Descend from full-viewport wrappers to their local panel first.
      if (el.matches && el.matches('.modal-backdrop')) {
        var inside = el.querySelector(
          '.modal-card, [role="dialog"], .shop-modal__panel, ' +
          '.model-task-drawer__panel, .speech-fullscreen .speech-row');
        if (inside) el = inside;
      }
      if (el.matches && el.matches('.model-task-drawer, [data-model-task-editor]')) {
        var mtPanel = el.querySelector('.model-task-drawer__panel') ||
          el.querySelector('[role="dialog"]');
        if (mtPanel) el = mtPanel;
      }
      if (el.matches && el.matches('.shop-modal, [data-shop-admin-editor]')) {
        var shopPanel = el.querySelector('.shop-modal__panel, .shop-editor-panel') ||
          el.querySelector('[role="dialog"]');
        if (shopPanel) el = shopPanel;
      }
      var isFullShell = el === this.root ||
        (el.matches && el.matches(
          '.app-shell, .nc-main, .nc-page-frame, ' +
          '.nc-page-frame > .nc-frame__content, .nc-frame__content, ' +
          '.nc-home-hero, .module-catalog, .status-grid, .w10-panel'));
      var isContainer = isFullShell ||
        (el.matches && el.matches(
          '[role="dialog"], .modal-card, .speech-fullscreen, ' +
          '.model-task-drawer__panel, .shop-modal__panel, .shop-editor-panel, ' +
          '.palette-panel, #scope-panel, [data-model-task-editor], ' +
          '[data-shop-admin-editor], [data-status-record-dialog], ' +
          '.speech-section'));
      if (isContainer) {
        var scope = el.querySelectorAll ? el : (el.ownerDocument || document);
        if (scope === document) scope = document;
        // Pick the leading local heading/title of the real screen/dialog/group,
        // excluding toolbars, fields, menus, logs and graphs.
        var list = scope.querySelectorAll(
          '.modal-title, .hub-head, .module-group-title, .w10-section__title, ' +
          '.nc-frame__title, .workspace-h1, .nc-home-summary__head .nc-h2, ' +
          '.model-task-drawer__title, .shop-modal__title, ' +
          '.speech-fullscreen .speech-row, .speech-section .speech-row, ' +
          '[role="dialog"] .text-sm.font-bold, .status-health__head .text-sm.font-bold'
        );
        var best = null;
        for (var i = 0; i < list.length; i++) {
          var cand = list[i];
          if (!cand || !cand.getBoundingClientRect) continue;
          if (cand.closest && cand.closest(REVEAL_EXCLUDE)) continue;
          if (cand.matches && cand.matches(REVEAL_EXCLUDE)) continue;
          if (el !== this.root && el.contains && !el.contains(cand)) continue;
          var rr = cand.getBoundingClientRect();
          if (rr.width < 24 || rr.height < 14) continue;
          if (rr.bottom < 0 || rr.top > vh) continue;
          if (rr.width * rr.height > 240000) continue;
          best = cand;
          break;
        }
        if (best) return best;
        // Local dialog/section panels without a standard heading can target
        // the panel itself, but never the full viewport/shell/scroller.
        if (!isFullShell && el.getBoundingClientRect) {
          var r = el.getBoundingClientRect();
          var local = r.width >= 24 && r.height >= 14 &&
            (r.width < vw * 0.96 || r.height < vh * 0.96) &&
            (r.width * r.height) < (vw * vh * 0.85);
          if (local) return el;
        }
        return null;
      }
      return el;
    } catch (e) { return null; }
  };

  Scene.prototype.reveal = function (el, opts) {
    var self = this;
    if (!el || this.reduced || this._mode() === 'off') return;
    if (!window.NeuralVendor || !window.NeuralVendor.hasCapture ||
        !window.NeuralVendor.hasCapture()) return;
    if (this._transitionOwner === 'select') return;
    opts = opts || {};
    var target = this._pickRevealElement(el);
    if (!target || !target.getBoundingClientRect) return;
    // Never run simultaneously with an active scroll overlay on the same area.
    if (this.vendor.scrollItems && this.vendor.scrollItems.length) {
      this._cancelScrollItems();
    }
    var seq = ++this.vendor.revealSeq;
    var routeEpoch = this.vendor.routeEpoch || 0;
    var startedAt = (typeof performance !== 'undefined' && performance.now)
      ? performance.now() : Date.now();
    var r0 = target.getBoundingClientRect();
    var vh0 = window.innerHeight || this.cssH;
    if (r0.width < 24 || r0.height < 14 || r0.bottom <= 0 || r0.top >= vh0) return;
    var origin = opts.origin || null;
    this._transitionOwner = 'decrypt';
    this._revealTarget = target;
    this._revealRect = { left: r0.left, top: r0.top, right: r0.right, bottom: r0.bottom };
    NeuralVendor.snapshot(target, { scale: 1 }).then(function (snap) {
      var now = (typeof performance !== 'undefined' && performance.now)
        ? performance.now() : Date.now();
      if (seq !== self.vendor.revealSeq) return;
      if (routeEpoch !== (self.vendor.routeEpoch || 0) ||
          self._mode() === 'off' || self.reduced || !target.isConnected ||
          (now - startedAt) > 650) {
        if (seq === self.vendor.revealSeq && self._transitionOwner === 'decrypt') {
          self._transitionOwner = null;
          self._revealRect = null;
          self._revealTarget = null;
        }
        return;
      }
      if (document.activeElement && document.activeElement !== document.body) {
        var ae = document.activeElement;
        var tag = String(ae.tagName || '').toLowerCase();
        if ((tag === 'input' || tag === 'textarea' || tag === 'select' ||
             ae.isContentEditable) && target.contains(ae)) {
          if (seq === self.vendor.revealSeq && self._transitionOwner === 'decrypt') {
            self._transitionOwner = null;
            self._revealRect = null;
            self._revealTarget = null;
          }
          return;
        }
      }
      var r = target.getBoundingClientRect();
      var vhNow = window.innerHeight || self.cssH;
      if (r.width < 24 || r.height < 14 || r.bottom <= 0 || r.top >= vhNow) {
        if (seq === self.vendor.revealSeq && self._transitionOwner === 'decrypt') {
          self._transitionOwner = null;
          self._revealRect = null;
          self._revealTarget = null;
        }
        return;
      }
      self._revealRect = { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
      // Local origin in the target's own box, recomputed whenever the target
      // rect moves (e.g. a dialog enter animation) so the one-way reveal stays
      // aligned with the real moving local title.
      function localOrigin(rect) {
        if (opts.from === 'top') return { x: rect.width * 0.5, y: 0 };
        if (opts.from === 'left') return { x: 0, y: rect.height * 0.5 };
        if (opts.from === 'center' || opts.keyboard) {
          return { x: rect.width * 0.5, y: rect.height * 0.5 };
        }
        if (origin && typeof origin.clientX === 'number') {
          return {
            x: clamp(origin.clientX - rect.left, 0, rect.width),
            y: clamp(origin.clientY - rect.top, 0, rect.height)
          };
        }
        if (origin && typeof origin.left === 'number') {
          return {
            x: clamp(origin.left + origin.width / 2 - rect.left, 0, rect.width),
            y: clamp(origin.top + origin.height / 2 - rect.top, 0, rect.height)
          };
        }
        return { x: rect.width * 0.12, y: rect.height * 0.5 };
      }
      var startOrigin = localOrigin(r);
      var originX = startOrigin.x;
      var originY = startOrigin.y;
      // If the local target is inside an actively transformed/animated local
      // container (dialog enter animation, drawer slide), mount the overlay in
      // that container using its local coordinates so it inherits the same
      // transform and stays glued to the moving target between frames.
      var host = null;
      (function () {
        var p = target.parentElement;
        var vw = window.innerWidth || self.cssW || 1440;
        var vh = window.innerHeight || self.cssH || 900;
        while (p && p !== document.body && p !== document.documentElement && p !== self.root) {
          var cs = null;
          try { cs = window.getComputedStyle(p); } catch (e) {}
          if (cs && cs.position && cs.position !== 'static' &&
              cs.transform && cs.transform !== 'none' &&
              p.offsetWidth > 24 && p.offsetHeight > 14 &&
              p.offsetWidth < vw * 0.96 && p.offsetHeight < vh * 0.96) {
            host = p;
            break;
          }
          p = p.parentElement;
        }
      })();
      function styleRectFor(targetRect) {
        if (!host) {
          return {
            left: Math.round(targetRect.left),
            top: Math.round(targetRect.top),
            width: Math.max(1, Math.round(targetRect.width)),
            height: Math.max(1, Math.round(targetRect.height))
          };
        }
        var hr = host.getBoundingClientRect();
        var sx = host.offsetWidth > 0 && hr.width > 0 ? hr.width / host.offsetWidth : 1;
        var sy = host.offsetHeight > 0 && hr.height > 0 ? hr.height / host.offsetHeight : 1;
        if (!isFinite(sx) || sx <= 0) sx = 1;
        if (!isFinite(sy) || sy <= 0) sy = 1;
        var left = (targetRect.left - hr.left) / sx - host.clientLeft;
        var top = (targetRect.top - hr.top) / sy - host.clientTop;
        return {
          left: Math.round(left * 10) / 10,
          top: Math.round(top * 10) / 10,
          width: Math.max(1, Math.round((targetRect.width / sx) * 10) / 10),
          height: Math.max(1, Math.round((targetRect.height / sy) * 10) / 10)
        };
      }
      var out = document.createElement('canvas');
      out.className = 'nc-vendor-overlay nc-decrypt-overlay';
      out.setAttribute('aria-hidden', 'true');
      var initStyle = styleRectFor(r);
      out.style.cssText = 'position:' + (host ? 'absolute' : 'fixed') +
        ';left:' + initStyle.left + 'px;top:' + initStyle.top +
        'px;width:' + initStyle.width + 'px;height:' + initStyle.height +
        'px;z-index:35;pointer-events:none;display:block;';
      (host || self.root).appendChild(out);
      self.overlays.push(out);
      var src = document.createElement('canvas');
      function radiusFor(rect, ox, oy) {
        return Math.max(
          Math.hypot(ox, oy),
          Math.hypot(rect.width - ox, oy),
          Math.hypot(ox, rect.height - oy),
          Math.hypot(rect.width - ox, rect.height - oy)
        ) + 10;
      }
      var maxRadius = radiusFor(r, originX, originY);
      var engine = NeuralVendor.createDecryptReveal({
        source: src, content: target, output: out, raster: true
      }, {
        radius: maxRadius,
        softness: 0.42, cell: 10, aspect: 0.75, colored: 0.85,
        color: '#a9c6ff', brightness: 1.12, legibility: 1, contrast: 1.12,
        exposure: 1.02, scramble: 0.06, scrambleSpeed: 10, edgeWidth: 0.2,
        edgeFlicker: 0.6, edgeGlow: 1.6, edgeTint: 0.65, aberration: 5,
        passthrough: 0.04, threshold: 0.005, background: '#08090b',
        smoothing: 0
      });
      if (!engine) {
        if (out.parentNode) out.parentNode.removeChild(out);
        var oi = self.overlays.indexOf(out); if (oi >= 0) self.overlays.splice(oi, 1);
        if (self._transitionOwner === 'decrypt') self._transitionOwner = null;
        return;
      }
      if (!out.width || out.width < 2) engine.resize();
      src.width = Math.max(2, out.width);
      src.height = Math.max(2, out.height);
      var sctx = src.getContext('2d');
      sctx.clearRect(0, 0, src.width, src.height);
      // Clear sensitive areas in the snapshot: live DOM stays visible through
      // holes (price, errors, inputs, logs, buttons never covered).
      try {
        var er = r;
        var scaleX = src.width / Math.max(1, er.width);
        var scaleY = src.height / Math.max(1, er.height);
        var sens = target.querySelectorAll(SENSITIVE_SELECTOR);
        sctx.drawImage(snap, 0, 0, src.width, src.height);
        for (var si = 0; si < sens.length; si++) {
          var sr = sens[si].getBoundingClientRect();
          if (sr.width < 1 || sr.height < 1) continue;
          sctx.clearRect(
            Math.floor((sr.left - er.left) * scaleX) - 1,
            Math.floor((sr.top - er.top) * scaleY) - 1,
            Math.ceil(sr.width * scaleX) + 2,
            Math.ceil(sr.height * scaleY) + 2
          );
        }
      } catch (e) { try { sctx.drawImage(snap, 0, 0, src.width, src.height); } catch (e2) {} }
      engine.resize();
      var start = (typeof performance !== 'undefined' && performance.now)
        ? performance.now() : Date.now();
      var duration = 280; // 180–400 ms one-way, sustained local reveal
      var lastRect = initStyle;
      var cleaned = false;
      var guardTimer = null;
      var finishTimer = null;
      var rafId = 0;
      var moveListener = null;
      function cleanup() {
        if (cleaned) return;
        cleaned = true;
        if (guardTimer) { clearTimeout(guardTimer); guardTimer = null; }
        if (finishTimer) { clearTimeout(finishTimer); finishTimer = null; }
        if (rafId) cancelAnimationFrame(rafId);
        rafId = 0;
        if (moveListener) {
          try { window.removeEventListener('scroll', moveListener, true); } catch (e) {}
          try { window.removeEventListener('resize', moveListener, true); } catch (e) {}
          moveListener = null;
        }
        try { engine.destroy(); } catch (e) {}
        if (out.parentNode) out.parentNode.removeChild(out);
        var oi2 = self.overlays.indexOf(out);
        if (oi2 >= 0) self.overlays.splice(oi2, 1);
        var ri = self.vendor.revealCleanups.indexOf(cleanup);
        if (ri >= 0) self.vendor.revealCleanups.splice(ri, 1);
        if (src) { src.width = 0; src.height = 0; }
        if (self._transitionOwner === 'decrypt') self._transitionOwner = null;
        self._revealRect = null;
        self._revealTarget = null;
      }
      guardTimer = setTimeout(cleanup, duration + 350);
      finishTimer = setTimeout(cleanup, duration + 40);
      self.vendor.revealCleanups.push(cleanup);
      moveListener = function () { cleanup(); };
      window.addEventListener('scroll', moveListener, true);
      window.addEventListener('resize', moveListener, true);
      function isSensitiveFocus() {
        var ae = document.activeElement;
        if (!ae || ae === document.body) return false;
        var tag = String(ae.tagName || '').toLowerCase();
        return tag === 'input' || tag === 'textarea' || tag === 'select' || !!ae.isContentEditable;
      }
      function sweep(now) {
        var curNow = (typeof performance !== 'undefined' && performance.now)
          ? performance.now() : Date.now();
        if (seq !== self.vendor.revealSeq || !out.isConnected) { cleanup(); return; }
        if (isSensitiveFocus() || !target.isConnected) { cleanup(); return; }
        var cr = target.getBoundingClientRect();
        var vhNow2 = window.innerHeight || self.cssH;
        if (!cr.width || !cr.height || cr.bottom <= 0 || cr.top >= vhNow2) {
          // Element collapsed/closed/offscreen: never leave a stale mask.
          cleanup();
          return;
        }
        // Follow the current local target rect every frame. Dialog enter
        // animations move/scale the title for ~220ms; the overlay tracks the
        // real element instead of being cancelled or left at a stale rect.
        self._revealRect = { left: cr.left, top: cr.top, right: cr.right, bottom: cr.bottom };
        var cur = styleRectFor(cr);
        if (cur.left !== lastRect.left || cur.top !== lastRect.top ||
            cur.width !== lastRect.width || cur.height !== lastRect.height) {
          out.style.left = cur.left + 'px';
          out.style.top = cur.top + 'px';
          out.style.width = cur.width + 'px';
          out.style.height = cur.height + 'px';
          lastRect = cur;
          var lo = localOrigin(cr);
          originX = lo.x;
          originY = lo.y;
          maxRadius = radiusFor(cr, originX, originY);
        }
        var p = clamp((curNow - start) / duration, 0, 1);
        var eased = p * p * (3 - 2 * p);
        if (engine.setReveal) engine.setReveal(eased, originX, originY, maxRadius);
        if (p < 1) {
          rafId = requestAnimationFrame(sweep);
        } else {
          cleanup();
        }
      }
      rafId = requestAnimationFrame(sweep);
    }).catch(function () {
      if (self._transitionOwner === 'decrypt') self._transitionOwner = null;
    });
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
      effectMs: this.stats.effectMs,
      cadence: this.stats.cadence,
      frames: this.stats.frames,
      brainFrame: this.brainFrame,
      dpr: window.devicePixelRatio || 1,
      reduced: this.reduced,
      static: this._mode() === 'off',
      vhs: true,
      webgl2: !!this.threadOk,
      canvas2dStatic: !!this._2dStatic,
      autoMode: this._autoMode
    };
  };

  function create(rootEl, initialQuality) {
    if (STATE.inst) {
      STATE.inst.dispose();
    }
    STATE.inst = new Scene(rootEl);
    if (initialQuality === 'auto' || initialQuality === 'full' ||
        initialQuality === 'light' || initialQuality === 'off') {
      STATE.inst.quality = initialQuality;
      if (initialQuality !== 'auto' && initialQuality !== 'off') {
        STATE.inst._autoMode = initialQuality;
      }
    }
    return STATE.inst.init();
  }

  root.NeuralScene = {
    create: create,
    version: VERSION,
    brainFrames: BRAIN_FRAMES,
    get current() { return STATE.inst; },
    stats: function () { return STATE.inst ? STATE.inst.getStats() : null; }
  };
})(typeof window === 'undefined' ? globalThis : window);
