/* Neural Console — single owner of the decorative scene.
 *
 * Owns one scheduler for:
 *   • Thread light  — procedural black/white smoke + diagonal hatch/halftone
 *                     (WebGL2 two-pass; Canvas2D compatibility fallback; 120 s cycle)
 *   • Prisma Brain  — pre-rendered 3D rotation atlas (64 unique frames, 8 fps)
 *                     over a local cold light video-noise field inside its window
 *   • VHS           — original Canvas UI GLSL shader fed by the live
 *                     background field copied same-tick at VHS cadence
 *   • Particle Scroll — original Canvas UI dust/settle engine on the real
 *                     scroll viewport with a viewport-fixed frontier
 *   • Decrypt Reveal  — original Canvas UI glyph/frontier reveal, local
 *                     semantic regions with regional arbitration
 *   • Particle Select — original Canvas UI trigger → menu → value trajectory
 *
 * Effect configuration is automatic and internal: the maximum safe set of
 * capabilities runs by default, with per-layer budgets that adapt only to
 * measured sustained load. There is no user-facing quality/effect selector.
 * System reduced-motion, hidden/offscreen lifecycle and GPU loss remain
 * accessibility/technical safety paths. Native DOM always owns actions,
 * focus, text, accessibility and business state; effects are decorative.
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
  var VERSION = 8;
  var BRAIN_COLS = 8;
  var BRAIN_ROWS = 8;
  var BRAIN_FRAMES = BRAIN_COLS * BRAIN_ROWS; // 64 unique frames
  var BRAIN_COLS_CSS = 320;
  var BRAIN_ROWS_CSS = 280;
  var BRAIN_FPS = 8;
  var BRAIN_CYCLE_SECONDS = 8;
  // First-screen poster timing instrumentation (B01).
  var BRAIN_TIMING = {
    posterRequestedAt: null, posterLoadedAt: null, posterFailedAt: null,
    atlasRequestedAt: null, atlasLoadedAt: null, atlasFailedAt: null,
    firstDrawnAt: null, firstAtlasFrameAt: null
  };
  function nowMs() {
    return (typeof performance !== 'undefined' && performance.now)
      ? performance.now() : Date.now();
  }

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
    '  vec2 dots = p / 9.0;',
    '  dots.x += 0.5 * mod(floor(dots.y), 2.0);',
    '  vec2 q = fract(dots) - 0.5;',
    '  float hd = 1.0 - smoothstep(0.16, 0.34, length(q));',
    '  ink = max(ink, hd * smoothstep(0.34, 0.78, dens) * 0.5);',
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
    '.price', '[data-status-logs]', '.status-logs', '.log-panel', '.log-row',
    '[role="alert"]', '.nc-problem', '[data-status-error]', '.field-error',
    '.cui-ps-popup', '.cui-ps-canvas', '.nc-vendor-overlay', '.palette-root',
    '.modal-backdrop', '[role="dialog"]', '.graph', '.chart', 'canvas',
    'pre', 'code', '.prompt-body', '.prompt-editor', '.kv-editor',
    '.shop-checkout', '.payment', '.speech-editor'
  ].join(',');
  // Dialog-shell reveal input holes: native inputs/caret stay visible while
  // the rest of the shell is ciphered. Route/card reveals keep the whole field
  // opaque (no native text through cipher); focusing an input cancels that
  // local reveal regionally and restores the native control immediately.
  var REVEAL_INPUT_SELECTOR = [
    'input', 'textarea', 'select', '[contenteditable="true"]',
    '.cui-ps-popup', '.cui-ps-canvas'
  ].join(',');

  function Scene(rootEl) {
    this.root = rootEl;
    this.reduced = false;
    this.vhs = true;
    this.visible = true;
    this.running = false;
    this.raf = 0;
    this._internalMode = null;   // test/diagnostic override only
    this._caps = null;
    this._budget = { thread: 0, vhs: 0, scroll: 0, decrypt: 0 };
    this._reasons = [];
    this._budgetChangedAt = 0;
    this._sceneStartedAt = 0;
    this._frameWarmupUntil = 0;
    // Scheduler: previous RAF timestamp, accumulated active time and remainder.
    this._tickPrev = null;
    this._accum = 0;
    this._tickMs = 0;
    this.sceneTime = 0;
    this._periodFull = 1000 / 45;
    this._periodLight = 1000 / 24;
    this.frameTimes = [];
    this.effectTimes = [];
    this._layerTimes = { thread: [], vhs: [], brain: [], scroll: [], decrypt: [] };
    this.slowSince = 0;
    this.fastSince = 0;
    this._autoMode = 'full';
    this._autoCooldownUntil = 0;
    this._vhsSourceAt = 0;
    this._vhsResizePending = false;
    this._vhsResizeTimer = 0;
    this._vhsFieldCanvas = null;
    this._vhsFieldCtx = null;
    this._vhsFieldAt = 0;
    this._vhsFieldValid = false;
    this._vhsGrainBox = null;
    this._vhsGrainW = 0;
    this._vhsGrainH = 0;
    this._vhsGrainUrl = '';
    this._vhsTimer = 0;
    this._brainPhaseStart = null;
    this._brainHost = null;
    this._brainPoster = null;
    this._brainError = false;
    this._atlasTimer = 0;
    this._atlasStarted = false;
    this._revealCache = null;
    this._pendingRevealRequests = [];
    this._lastRevealTarget = null;
    this._lastRevealAt = 0;
    this._lastRevealSectionRoot = null;
    this._lastRevealSectionAt = 0;
    this._revealGroupSeq = 0;
    this._revealWatchObserver = null;
    this._revealWatchTimer = 0;
    this._revealWatchStop = 0;
    this._scrollViewport = null;
    this._scrollClipTop = 0;
    this._scrollOverlayVisible = false;
    this._fxOutStyleKey = null;
    this._fxTailHeightKey = null;
    this._scrollTail = null;
    this._scrollMaskedEls = [];
    this._scrollRo = null;
    this._scrollVisualViewportHandler = null;
    this._scrollCache = new Map();
    this._scrollCachePixels = 0;
    this._fxRuns = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._fxRunLru = new Map();
    this._fxRunPixels = 0;
    this._fxFailures = new Map();
    this._fxFrame = null;
    this._fxZoneRects = null;
    this._fxPreparedFrame = null;
    this._fxConfirmedFrame = null;
    this._fxConfirmedRowsAssembled = false;
    this._fxFrameSeq = 0;
    this._fxScrollDir = 0;
    this.layoutRevision = 0;
    this._scrollLayoutSig = '';
    this._fxKeys = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._fxMaskLayers = new Map();
    this._fxSettleStart = 0;
    this._fxSettleDur = 220;
    this._fxMetrics = { hits: 0, misses: 0, exact: 0, fast: 0 };
    this._fxLastScrollTop = null;
    this._fxTargets = [];
    this._fxIndex = new Map();
    this._fxTargetIds = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._fxBlurHandler = null;
    this._fxSelectionHandler = null;
    this._scrollBodyMo = null;
    this._scrollSnapshotEls = new Set();
    this._scrollSnapshotFailed = new Set();
    this._scrollBlockGen = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._scrollCaptureSeq = 0;
    this._scrollBlocks = [];
    this._scrollSettling = false;
    this._scrollSettleTimer = 0;
    this._scrollHideTimer = 0;
    this._scrollSourceDirty = true;
    this._scrollPrewarmQueue = [];
    this._scrollCapturing = false;
    this._scrollLastInputAt = 0;
    this._scrollIdleHandle = 0;
    this._scrollBlocksDirty = true;
    this._scrollThemeMo = null;
    this._scrollFontHandler = null;
    this._scrollFontToken = 0;
    this._scrollFontLoadingHandler = null;
    this._scrollSchemeQuery = null;
    this._scrollSchemeHandler = null;
    this._scrollStyleTimer = 0;
    this._scrollSelection = null;
    this._programmaticScrollReset = null;
    this._programmaticScrollResetTimer = 0;
    this.vendor = this.vendor || {};
    this._revealItems = [];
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
      vhsTimer: null, vhsOptionsSeen: '',
      scroll: null, scrollItems: [], scrollEngine: null,
      scrollOutput: null, scrollSource: null, scrollHost: null,
      scrollEpoch: 0, scrollMo: null,
      revealSeq: 0, revealCleanups: [], revealItems: [], revealPending: []
    };
    this.vendor.revealItems = this.vendor.revealItems || [];
    this.vendor.revealPending = this.vendor.revealPending || [];
    this.stats = {
      mode: 'auto', backend: 'none', avgMs: 0, p95Ms: 0, effectMs: 0,
      frames: 0, brainFps: 0, cadence: 0, startedAt: Date.now(),
      layers: {}, reasons: []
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
    this._sceneStartedAt = nowMs();
    this._reducedQuery = null;
    try {
      this._reducedQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
      this.reduced = this._reducedQuery.matches;
      if (this._reducedQuery.addEventListener) {
        this._reducedQuery.addEventListener('change', this._onReduced = function (e) {
          self.reduced = e.matches;
          self._applyMode();
          self._emitSystemMode();
        });
      }
    } catch (e) { /* no matchMedia */ }
    this._resize();
    this._detectCaps();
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
        // Input/focus has priority only in its own geometric region, not as a
        // global kill switch for independent decorative areas.
        var t = e && e.target;
        if (!t) return;
        var tag = String(t.tagName || '').toLowerCase();
        if (tag === 'input' || tag === 'textarea' || tag === 'select' ||
            t.isContentEditable) {
          self._cancelLocalTransitions(e && e.type === 'focusin' ? 'focus' : 'input', t);
        }
      };
      this.root.addEventListener('focusin', this._onRootInput, true);
      this.root.addEventListener('input', this._onRootInput, true);
    }
    this._onAnyScroll = function () {
      // Active local reveal masks recalculate their target geometry every
      // frame (styleRectFor) and clean up when the target leaves the viewport;
      // a scroll elsewhere does not cancel an independent local transition.
    };
    window.addEventListener('scroll', this._onAnyScroll, true);
    this._onDocInput = function (e) {
      // Input/focus inside teleported dialogs also has priority regionally.
      var t = e && e.target;
      if (!t) return;
      var tag = String(t.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select' ||
          t.isContentEditable) {
        self._cancelLocalTransitions(e && e.type === 'focusin' ? 'focus' : 'input', t);
      }
    };
    document.addEventListener('focusin', this._onDocInput, true);
    document.addEventListener('input', this._onDocInput, true);
    this._onDocCopy = function (e) {
      var t = e && e.target;
      self._cancelLocalTransitions('input', t || null);
    };
    document.addEventListener('copy', this._onDocCopy, true);
    this._onEscape = function (e) {
      if (e && e.key === 'Escape') self._cancelRevealTransitions(false, null);
    };
    document.addEventListener('keydown', this._onEscape, true);
    this._observeBrain();
    return this;
  };

  Scene.prototype._detectCaps = function () {
    var c2d = false, htmlInCanvas = false, webgl2 = false;
    try {
      var probe = document.createElement('canvas');
      c2d = !!probe.getContext('2d');
      var ctx = probe.getContext('2d');
      htmlInCanvas = !!(ctx && typeof ctx.drawElementImage === 'function' &&
        typeof probe.requestPaint === 'function');
    } catch (e) {}
    try {
      var glProbe = document.createElement('canvas');
      var g = glProbe.getContext('webgl2');
      webgl2 = !!g;
      if (g) {
        var lose = g.getExtension && g.getExtension('WEBGL_lose_context');
        if (lose) lose.loseContext();
      }
    } catch (e2) {}
    this._caps = {
      webgl2: webgl2,
      canvas2d: c2d,
      htmlInCanvas: htmlInCanvas,
      canvasUi: !!(root.NeuralVendor && root.NeuralVendor.hasCanvasUI &&
        root.NeuralVendor.hasCanvasUI()),
      capture: !!(root.NeuralVendor && root.NeuralVendor.hasCapture &&
        root.NeuralVendor.hasCapture()),
      dpr: window.devicePixelRatio || 1,
      viewport: (window.innerWidth || this.cssW || 1) + 'x' + (window.innerHeight || this.cssH || 1),
      visibility: !document.hidden,
      reducedMotion: this.reduced,
      coarse: !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches)
    };
  };

  Scene.prototype._emitSystemMode = function () {
    try {
      if (root && root.dispatchEvent) {
        root.dispatchEvent(new CustomEvent('neural-system-mode-change', {
          detail: { effective: this._mode(), reduced: this.reduced,
                    reasons: this._reasons.slice() }
        }));
      }
    } catch (e) {}
  };

  Scene.prototype._resize = function () {
    var r = this.root.getBoundingClientRect();
    this.cssW = Math.max(1, Math.round(r.width || window.innerWidth));
    this.cssH = Math.max(1, Math.round(r.height || window.innerHeight));
    this.dpr = Math.min(1.35, window.devicePixelRatio || 1);
    if (this.bgCanvas) {
      // Decorative hatch at a fraction of CSS resolution: UI text is native
      // DOM, and the background keeps its visible cell size without DPR cost.
      var bgScale = 0.72;
      if (this._autoMode === 'light') bgScale = 0.55;
      if (this._budget.thread >= 1) bgScale *= 0.88;
      if (this._budget.thread >= 2) bgScale *= 0.84;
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
    this._resizeVhs(true);
    this._vhsFieldAt = 0;
    this._layoutScrollViewport();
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
      self._syncVhsGrainFallback();
      self._cancelLocalTransitions('resize');
    });
  };

  Scene.prototype._onVisibility = function () {
    this.visible = !document.hidden && !this._bfcachePaused;
    if (this.visible) {
      this._resetScheduler();
      this._frameWarmupUntil = nowMs() + 1200;
      this._wake();
      if (this.vendor.vhs && this.vendor.vhs.resize) {
        try { this.vendor.vhs.resize(); } catch (e0) {}
      }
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
    if (this._autoMode === 'light' || this.reduced || this._mode() !== 'full') {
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
    if (this._budget.thread >= 1) scale *= 0.88;
    if (this._budget.thread >= 2) scale *= 0.84;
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
    ctx.save();
    ctx.imageSmoothingEnabled = true;
    if ('imageSmoothingQuality' in ctx) ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(this._buf, 0, 0, this.bgCanvas.width, this.bgCanvas.height);
    ctx.restore();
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
    var self = this;
    var c = this.brainCanvas;
    c.width = BRAIN_COLS_CSS;
    c.height = BRAIN_ROWS_CSS;
    this.brainCtx = c.getContext('2d');
    var host = c.parentNode;
    if (host) {
      this._brainHost = host;
      var noise = host.querySelector('canvas[data-neural-brain-noise]');
      if (!noise) {
        noise = document.createElement('canvas');
        noise.setAttribute('data-neural-brain-noise', '');
        noise.setAttribute('aria-hidden', 'true');
        noise.className = 'nc-brain__noise';
        host.insertBefore(noise, c);
      }
      this.noiseCanvas = noise;
      noise.width = 192;
      noise.height = 160;
      this.noiseCtx = noise.getContext('2d');
      this._attachBrainPoster();
    }
    this._loadAtlas();
    this._observeBrain();
    if (root.addEventListener && !this._summaryAtlasHook) {
      this._summaryAtlasHook = function () {
        if (self._atlasStarted && !ATLAS && !ATLAS_FAILED && !self._atlasTimer) {
          self._atlasTimer = setTimeout(function () { self._startAtlasLoad(); }, 220);
        }
      };
      root.addEventListener('adminbot-summary-settled', this._summaryAtlasHook);
    }
  };

  Scene.prototype._attachBrainPoster = function () {
    var host = this._brainHost;
    if (!host) return;
    var img = host.querySelector('img.nc-brain__poster');
    if (!img) {
      img = document.createElement('img');
      img.className = 'nc-brain__poster';
      img.alt = '';
      img.setAttribute('aria-hidden', 'true');
      img.decoding = 'sync';
      img.draggable = false;
      try { img.fetchPriority = 'high'; } catch (e) {}
      img.src = '/static/neural/brain/prisma-static.png?v=' + VERSION;
      host.insertBefore(img, this.brainCanvas);
    }
    this._brainPoster = img;
    var status = host.querySelector('.nc-brain__status');
    if (!status) {
      status = document.createElement('div');
      status.className = 'nc-brain__status';
      status.setAttribute('role', 'status');
      status.innerHTML = '<span>Изображение мозга недоступно</span>' +
        '<button type="button" class="nc-btn nc-btn--quiet" data-brain-retry>Повторить</button>';
      host.appendChild(status);
    }
    var existingBtn = status.querySelector('[data-brain-retry]');
    if (existingBtn && !existingBtn.__ncBrainBound) {
      existingBtn.__ncBrainBound = true;
      var selfB = this;
      existingBtn.addEventListener('click', function () { selfB.retryBrain(); });
    }
    this._brainStatus = status;
  };

  Scene.prototype.retryBrain = function () {
    STATIC_FAILED = false;
    ATLAS_FAILED = false;
    STATIC_READY = false;
    STATIC_IMG = null;
    ATLAS = null;
    ATLAS_READY = false;
    BRAIN_TIMING.posterFailedAt = null;
    BRAIN_TIMING.atlasFailedAt = null;
    this.atlas = null;
    this.atlasReady = false;
    this._atlasStarted = false;
    if (this._brainHost) {
      this._brainHost.removeAttribute('data-brain-error');
      this._brainHost.removeAttribute('data-brain-ready');
    }
    this._brainPoster = null;
    if (this._brainHost) {
      var old = this._brainHost.querySelector('img.nc-brain__poster');
      if (old && old.parentNode) old.parentNode.removeChild(old);
      this._attachBrainPoster();
    }
    this._loadAtlas();
    this._drawBrain(this.sceneTime, true);
  };

  Scene.prototype._loadAtlas = function () {
    var self = this;
    if (!this._brainPoster) this._attachBrainPoster();
    var poster = this._brainPoster;
    if (!STATIC_IMG && poster) {
      STATIC_IMG = poster;
      BRAIN_TIMING.posterRequestedAt = poster.getAttribute('data-requested') ? 0 : nowMs();
      poster.setAttribute('data-requested', '1');
    }
    if (!STATIC_IMG && !STATIC_FAILED) {
      STATIC_IMG = new Image();
      STATIC_IMG.decoding = 'sync';
      BRAIN_TIMING.posterRequestedAt = nowMs();
      STATIC_IMG.onload = function () {
        STATIC_READY = true;
        BRAIN_TIMING.posterLoadedAt = nowMs();
        if (STATE.inst && STATE.inst._drawBrain) STATE.inst._drawBrain(STATE.inst.sceneTime, true);
      };
      STATIC_IMG.onerror = function () {
        STATIC_FAILED = true;
        BRAIN_TIMING.posterFailedAt = nowMs();
        if (STATE.inst && STATE.inst._drawBrain) STATE.inst._drawBrain(STATE.inst.sceneTime, true);
      };
      STATIC_IMG.src = '/static/neural/brain/prisma-static.png?v=' + VERSION;
    } else if (STATIC_IMG) {
      if (!poster) {
        // fallback image path without DOM poster element
      }
      if (STATIC_IMG.complete && STATIC_IMG.naturalWidth > 0) {
        STATIC_READY = true;
        if (!BRAIN_TIMING.posterLoadedAt) BRAIN_TIMING.posterLoadedAt = nowMs();
      } else if (STATIC_IMG.complete && STATIC_IMG.naturalWidth === 0) {
        STATIC_FAILED = true;
        if (!BRAIN_TIMING.posterFailedAt) BRAIN_TIMING.posterFailedAt = nowMs();
      } else if (!STATIC_READY && !STATIC_FAILED) {
        var onLoad = function () {
          STATIC_READY = true;
          BRAIN_TIMING.posterLoadedAt = nowMs();
          if (STATE.inst && STATE.inst._drawBrain) STATE.inst._drawBrain(STATE.inst.sceneTime, true);
        };
        STATIC_IMG.addEventListener('load', onLoad, { once: true });
        STATIC_IMG.addEventListener('error', function () {
          STATIC_FAILED = true;
          BRAIN_TIMING.posterFailedAt = nowMs();
          if (STATE.inst && STATE.inst._drawBrain) STATE.inst._drawBrain(STATE.inst.sceneTime, true);
        }, { once: true });
      }
    }
    // Poster first, atlas lazily (never competes with the critical first view).
    if (ATLAS_READY && ATLAS) {
      this.atlas = ATLAS;
      this.atlasReady = true;
      this._drawBrain(this.sceneTime, true);
    } else if (!ATLAS && !ATLAS_FAILED) {
      if (!this._atlasStarted) {
        this._atlasStarted = true;
        var begin = function () { self._startAtlasLoad(); };
        var delay = (STATIC_READY || STATIC_FAILED) ? 30 : 450;
        this._atlasTimer = setTimeout(begin, delay);
      }
    } else if (ATLAS_FAILED) {
      this.atlasReady = false;
    }
    this._drawBrain(this.sceneTime, true);
    this._drawBrainNoise(this.sceneTime, true);
  };

  Scene.prototype._startAtlasLoad = function () {
    var self = this;
    if (ATLAS || ATLAS_FAILED) {
      if (ATLAS_READY && ATLAS) {
        this.atlas = ATLAS;
        this.atlasReady = true;
        this._drawBrain(this.sceneTime, true);
      }
      return;
    }
    // R05-PERF: poster is enough for the first screen. Do not spend 2.8 MB
    // of network/main-thread decode while the first status summary/details
    // are still arriving; start once the summary is usable, then fall back
    // to a bounded wait for standalone/legacy pages without the app signal.
    if (this.brainCanvas && this.brainVisible === false) {
      clearTimeout(this._atlasTimer);
      this._atlasTimer = setTimeout(function () { self._startAtlasLoad(); }, 400);
      return;
    }
    var summaryReady = false;
    try { summaryReady = root.__adminbotSummarySettled === true; } catch (eReady) {}
    if (!summaryReady && !ATLAS) {
      var elapsed = nowMs() - (this._sceneStartedAt || nowMs());
      if (elapsed < 2600) {
        clearTimeout(this._atlasTimer);
        this._atlasTimer = setTimeout(function () { self._startAtlasLoad(); }, 250);
        return;
      }
    }
    this._atlasTimer = 0;
    ATLAS = new Image();
    ATLAS.decoding = 'async';
    try { ATLAS.fetchPriority = 'low'; } catch (e) {}
    BRAIN_TIMING.atlasRequestedAt = nowMs();
    ATLAS.onload = function () {
      ATLAS_READY = true;
      BRAIN_TIMING.atlasLoadedAt = nowMs();
      if (STATE.inst && STATE.inst._onAtlasReady) STATE.inst._onAtlasReady();
    };
    ATLAS.onerror = function () {
      ATLAS_FAILED = true;
      BRAIN_TIMING.atlasFailedAt = nowMs();
      if (STATE.inst && STATE.inst._drawBrain) STATE.inst._drawBrain(STATE.inst.sceneTime, true);
    };
    ATLAS.src = '/static/neural/brain/prisma-atlas.png?v=' + VERSION;
  };

  Scene.prototype._onAtlasReady = function () {
    this.atlas = ATLAS;
    this.atlasReady = true;
    // Start the animation cycle at frame 0 so the static poster hands off
    // without a jump or restart.
    if (this._brainPhaseStart == null) this._brainPhaseStart = this.sceneTime;
    BRAIN_TIMING.firstAtlasFrameAt = nowMs();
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
      this._brainHost = c.parentNode;
      if (this._brainIO) this._brainIO.disconnect();
      this._observeBrain();
    }
    var host = c.parentNode;
    if (host) {
      this._brainHost = host;
      if (!host.querySelector('canvas[data-neural-brain-noise]')) {
        var noise = document.createElement('canvas');
        noise.setAttribute('data-neural-brain-noise', '');
        noise.setAttribute('aria-hidden', 'true');
        noise.className = 'nc-brain__noise';
        host.insertBefore(noise, c);
        this.noiseCanvas = noise;
        noise.width = 192;
        noise.height = 160;
        this.noiseCtx = noise.getContext('2d');
      } else if (!this.noiseCanvas) {
        this.noiseCanvas = host.querySelector('canvas[data-neural-brain-noise]');
        this.noiseCtx = this.noiseCanvas.getContext('2d');
      }
      this._attachBrainPoster();
    }
    if (!this.atlas && !ATLAS_FAILED && !this._atlasStarted) {
      this._atlasStarted = true;
      var self = this;
      this._atlasTimer = setTimeout(function () { self._startAtlasLoad(); }, 30);
    } else if (ATLAS_READY && ATLAS) {
      this.atlas = ATLAS;
      this.atlasReady = true;
    }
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
    var t = (typeof time === 'number' && isFinite(time)) ? time : this.sceneTime;
    var frame = 0;
    var useAtlas = this.atlasReady && this.atlas;
    var useStatic = !useAtlas && STATIC_READY && STATIC_IMG;
    if (still || !useAtlas) {
      frame = 0;
    } else {
      if (this._brainPhaseStart == null) this._brainPhaseStart = t;
      var local = Math.max(0, t - this._brainPhaseStart);
      frame = ((Math.floor(local * BRAIN_FPS) % BRAIN_FRAMES) + BRAIN_FRAMES) % BRAIN_FRAMES;
    }
    this.brainFrame = frame;
    if (!useAtlas && !useStatic) {
      // Honest short state if both poster and atlas failed; no fake noise mask.
      if (this._brainHost) {
        if (STATIC_FAILED && ATLAS_FAILED) this._brainHost.setAttribute('data-brain-error', '1');
        else this._brainHost.removeAttribute('data-brain-ready');
      }
      return;
    }
    ctx.clearRect(0, 0, BRAIN_COLS_CSS, BRAIN_ROWS_CSS);
    // Internal pixel strokes stay crisp while the soft alpha edging generated
    // in the atlas composites smoothly over the cold noise field.
    ctx.imageSmoothingEnabled = !useAtlas ? true : (window.devicePixelRatio || 1) > 1;
    if (useAtlas) {
      var col = frame % BRAIN_COLS;
      var row = Math.floor(frame / BRAIN_COLS);
      ctx.globalAlpha = 1;
      ctx.drawImage(this.atlas, col * BRAIN_COLS_CSS, row * BRAIN_ROWS_CSS,
                    BRAIN_COLS_CSS, BRAIN_ROWS_CSS, 0, 0,
                    BRAIN_COLS_CSS, BRAIN_ROWS_CSS);
      ctx.globalAlpha = 1;
      if (!BRAIN_TIMING.firstDrawnAt) BRAIN_TIMING.firstDrawnAt = nowMs();
      if (!BRAIN_TIMING.firstAtlasFrameAt) BRAIN_TIMING.firstAtlasFrameAt = nowMs();
      if (this._brainHost) {
        this._brainHost.setAttribute('data-brain-ready', 'atlas');
        this._brainHost.removeAttribute('data-brain-error');
      }
    } else if (useStatic) {
      ctx.drawImage(STATIC_IMG, 0, 0, BRAIN_COLS_CSS, BRAIN_ROWS_CSS);
      if (!BRAIN_TIMING.firstDrawnAt) BRAIN_TIMING.firstDrawnAt = nowMs();
      if (this._brainHost) {
        this._brainHost.setAttribute('data-brain-ready', 'poster');
        this._brainHost.removeAttribute('data-brain-error');
      }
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
    var rawT = (typeof time === 'number' && isFinite(time)) ? time : this.sceneTime;
    var t = still ? 0 : Math.floor(rawT * 8) / 8;
    var ph = t * 0.22;
    for (var y = 0; y < H; y++) {
      var v = y / H;
      var rowSeed = fastRand(y * 3 + 1, Math.floor(t * 4));
      var rowPhase = (!still && rowSeed > 0.82)
        ? (fastRand(y * 5 + 2, Math.floor(t * 6)) - 0.5) * 0.08 : 0;
      var rowTrace = rowSeed > 0.88 ? (0.4 + 0.6 * fastRand(y * 11 + 3, Math.floor(t * 5))) : 0;
      for (var x = 0; x < W; x++) {
        var u = x / W + rowPhase;
        // Fine, cold horizontal interference + grain (no large cloud bank or
        // vertical streak plate). High frequencies keep the field delicate.
        var n1 = valueNoise(u * 26.0 + Math.sin(ph) * 0.35, v * 34.0 + Math.cos(ph) * 0.25);
        var n2 = valueNoise(u * 68.0 + 3.1, v * 70.0 - ph * 0.3);
        var grain = fastRand(x * 7 + 13, y * 11 + Math.floor(t * 10) * 5) - 0.5;
        var dens = clamp((n1 * 0.42 + n2 * 0.30 + grain * 0.28 - 0.30) * 2.5, 0, 1);
        // Sparse thin horizontal interference dashes, drifting in time.
        var seg = 2 + Math.floor(fastRand(y * 7 + 2, Math.floor(t * 3)) * 6);
        var segOn = fastRand(Math.floor(x / seg) + y * 13, Math.floor(t * 7) * 3 + y) > 0.57 ? 1 : 0;
        var trace = rowTrace * segOn * (0.35 + 0.65 * fastRand(x * 3 + 5, y * 17));
        var signal = clamp(dens * 0.58 + trace * 0.46 + grain * 0.10, 0, 1);
        var o = (y * W + x) * 4;
        // Sparse dark field: a large share of pixels stay fully transparent so
        // the window is not a bright nonzero rectangular plate.
        if (signal < 0.135) {
          data[o] = data[o + 1] = data[o + 2] = data[o + 3] = 0;
          continue;
        }
        var lum = 12 + 88 * signal;
        data[o] = Math.round(lum * 0.66 + 6);
        data[o + 1] = Math.round(lum * 0.82 + 8);
        data[o + 2] = Math.round(Math.min(190, lum * 1.04 + 14));
        data[o + 3] = Math.round(clamp(12 + 88 * dens + 118 * trace + grain * 12, 0, 190));
      }
    }
    ctx.putImageData(img, 0, 0);
  };

  // ── automatic internal mode / loop ──────────────────────────────────────
  Scene.prototype._mode = function () {
    if (this.reduced) return 'off';
    if (this._internalMode) return this._internalMode;
    return this._autoMode || 'full';
  };

  // Internal test/profiling hook only. There is no public preference, storage
  // key, UI control or selector for effect modes.
  Scene.prototype._setInternalMode = function (q) {
    if (q !== 'full' && q !== 'light' && q !== 'off') q = null;
    if (q === this._internalMode) return;
    this._internalMode = q;
    // Diagnostic override never overwrites the automatic recovery target.
    this._applyMode();
  };

  // Kept as a compatibility hook only: global VHS texture is permanent and
  // old neural.vhs=0 preferences must not disable it.
  Scene.prototype.setVhs = function () {
    this.vhs = true;
    if (this.root && this.root.setAttribute) this.root.setAttribute('data-vhs', 'on');
    this._applyVhs();
  };

  function rectsIntersect(a, b) {
    if (!a || !b) return false;
    return !(a.right < b.left || a.left > b.right ||
             a.bottom < b.top || a.top > b.bottom);
  }
  function rectOf(el, pad) {
    if (!el || !el.getBoundingClientRect) return null;
    try {
      var r = el.getBoundingClientRect();
      var p = pad || 0;
      return { left: r.left - p, top: r.top - p, right: r.right + p, bottom: r.bottom + p };
    } catch (e) { return null; }
  }

  Scene.prototype._clearRevealItem = function (item) {
    if (!item || item._cleaned) return;
    try { if (item.cleanup) item.cleanup(); } catch (e) {}
    if (!item._cleaned) {
      item._cleaned = true;
      try { if (item.engine) item.engine.destroy(); } catch (e2) {}
      if (item.out && item.out.parentNode) item.out.parentNode.removeChild(item.out);
      if (item.out) {
        var oi = this.overlays.indexOf(item.out);
        if (oi >= 0) this.overlays.splice(oi, 1);
      }
      if (item.src) { item.src.width = 0; item.src.height = 0; }
    }
    var idx = this.vendor.revealItems.indexOf(item);
    if (idx >= 0) this.vendor.revealItems.splice(idx, 1);
    if (this._revealTarget === item.target) {
      this._revealTarget = null;
      this._revealRect = null;
    }
    if (!this.vendor.revealItems.length && this._transitionOwner === 'decrypt') {
      this._transitionOwner = null;
    }
  };

  Scene.prototype._cancelRevealTransitions = function (keepFixed, regionRect, opts) {
    opts = opts || {};
    var items = this.vendor.revealItems.slice();
    for (var i = 0; i < items.length; i++) {
      var item = items[i];
      if (!item || item._cleaned) continue;
      if (regionRect && !rectsIntersect(item.rect || rectOf(item.target), regionRect)) continue;
      // A safe dialog shell reveal keeps the focused input hole native during
      // the opening focus event; actual typing/copy still cancels regionally.
      if (opts.focusOnly && item.inputSafe && opts.inputEl &&
          item.target && item.target.contains && item.target.contains(opts.inputEl)) {
        continue;
      }
      if (keepFixed && item.target && item.rect &&
          item.target.isConnected && item.target.getBoundingClientRect) {
        var cur = item.target.getBoundingClientRect();
        if (Math.abs(cur.left - item.rect.left) <= 2 &&
            Math.abs(cur.top - item.rect.top) <= 2 &&
            Math.abs(cur.right - item.rect.right) <= 2 &&
            Math.abs(cur.bottom - item.rect.bottom) <= 2) {
          continue;
        }
      }
      this._clearRevealItem(item);
    }
    var pending = this.vendor.revealPending || [];
    for (var j = pending.length - 1; j >= 0; j--) {
      var p = pending[j];
      if (!p) continue;
      if (regionRect && p.rect && !rectsIntersect(p.rect, regionRect)) continue;
      if (keepFixed && p.rect && p.target && p.target.getBoundingClientRect) {
        var cr = p.target.getBoundingClientRect();
        if (Math.abs(cr.left - p.rect.left) <= 2 && Math.abs(cr.top - p.rect.top) <= 2 &&
            Math.abs(cr.right - p.rect.right) <= 2 && Math.abs(cr.bottom - p.rect.bottom) <= 2) {
          continue;
        }
      }
      p.cancelled = true;
      pending.splice(j, 1);
    }
    if (!this.vendor.revealItems.length) {
      if (this._transitionOwner === 'decrypt') this._transitionOwner = null;
    }
  };

  Scene.prototype._clearTransitions = function () {
    this._stopRevealWatch();
    this.vendor.revealSeq++;
    var items = this.vendor.revealItems.slice();
    for (var i = 0; i < items.length; i++) this._clearRevealItem(items[i]);
    this.vendor.revealItems = [];
    var cleanups = this.vendor.revealCleanups.splice(0);
    for (var j = 0; j < cleanups.length; j++) {
      try { cleanups[j](); } catch (e) {}
    }
    if (this.vendor.revealPending) {
      for (var p = 0; p < this.vendor.revealPending.length; p++) {
        if (this.vendor.revealPending[p]) this.vendor.revealPending[p].cancelled = true;
      }
      this.vendor.revealPending = [];
    }
    var all = this.decrypts.concat(this.selectBursts);
    for (var k = 0; k < all.length; k++) {
      if (all[k].cv && all[k].cv.parentNode) all[k].cv.parentNode.removeChild(all[k].cv);
      if (all[k].cleanup) { try { all[k].cleanup(); } catch (e) {} }
    }
    this.decrypts = [];
    this.selectBursts = [];
    this._transitionOwner = null;
    this._revealRect = null;
    this._revealTarget = null;
  };

  Scene.prototype._cancelLocalTransitions = function (reason, targetEl) {
    if (reason === 'input' || reason === 'focus' || reason === 'copy' || reason === 'select' || reason === 'menu') {
      var region = null;
      if (reason === 'select') {
        var sel = null;
        try {
          sel = (targetEl && targetEl.closest &&
            targetEl.closest('.cui-ps, .nc-select, .nc-native-select-root')) ||
            document.querySelector('.cui-ps-stage, .cui-ps-host, .cui-ps-popup');
        } catch (e0) {}
        region = rectOf(sel, 12) || rectOf(targetEl, 12);
      } else {
        region = rectOf(targetEl, 6);
      }
      if (region) {
        this._cancelRevealTransitions(false, region, {
          focusOnly: reason === 'focus', inputEl: targetEl
        });
        var zr = this._fxZoneRects;
        if (reason !== 'focus' && zr &&
            ((zr.top && rectsIntersect(zr.top, region)) ||
             (zr.bottom && rectsIntersect(zr.bottom, region)))) {
          this._settleScrollImmediate(reason);
        }
      } else {
        this._clearTransitions();
      }
      return;
    }
    if (reason === 'route' || reason === 'resize' || reason === 'hidden' ||
        reason === 'pagehide') {
      this._clearTransitions();
      if (reason === 'resize') {
        // _scrollResize/ResizeObserver already invalidates and rebuilds the
        // scroll index for the new geometry; avoid a second empty-index gap.
        if (!this._scrollResize) this._invalidateScrollCache();
      } else if (reason === 'route') {
        this._invalidateScrollCache();
      }
      if (reason === 'hidden' || reason === 'pagehide') {
        this._settleScrollImmediate(reason);
      }
    }
  };

  Scene.prototype.setSelectOpen = function (open, targetEl) {
    if (open) {
      this._cancelLocalTransitions('select', targetEl || null);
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
    this.stats.mode = 'auto';
    this.stats.effective = mode;
    this._staticMode = (mode === 'off');
    if (this.root && this.root.setAttribute) {
      this.root.setAttribute('data-reduced', this.reduced ? '1' : '0');
      this.root.setAttribute('data-quality', mode);
      this.root.setAttribute('data-vhs', 'on');
    }
    this._emitSystemMode();
    if (mode === 'off') {
      // True static mode: no scene loop, no VHS WebGL engine, no
      // Particle Scroll overlay and no transition masks; static VHS texture
      // stays visible through CSS (no continuous animation).
      this._clearTransitions();
      this._settleScrollImmediate('static');
      this._disposeVhs();
      this.detachScroll();
      this._cancel();
      this.brainFrame = 0;
      this._renderStatic();
      this._syncVhsGrainFallback();
      return;
    }
    this._applyVhs();
    this._syncVhsGrainFallback();
    if (wasStatic) {
      this.attachScroll();
      if (this.vendor.scrollEngine && this.vendor.scrollEngine.poke) {
        try { this.vendor.scrollEngine.poke(); } catch (eSp) {}
      }
    }
    this._resizeTargets();
    this._renderStatic();
    this._resetScheduler();
    this._frameWarmupUntil = nowMs() + 1200;
    this._wake();
  };

  Scene.prototype._findScrollTarget = function () {
    try {
      var doc = (this.root && this.root.ownerDocument) || document;
      if (!doc || !doc.querySelector) return null;
      return doc.querySelector('.nc-main') ||
        doc.querySelector('.nc-home-hero') ||
        doc.querySelector('.nc-page-frame .nc-frame__content > *');
    } catch (e) { return null; }
  };

  Scene.prototype._renderStatic = function () {
    if (this.threadOk) {
      this._renderGL(this.sceneTime);
    } else if (!this.glLost) {
      this._ensure2d();
      this._render2d(this.sceneTime, true);
    }
    if (!this.reduced && this._mode() !== 'off') {
      this._prepareVhsField(this._tickMs || nowMs(), true);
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
      // Only presentation intervals participate in adaptation; intervals
      // after hidden/tab throttling or extreme pauses cannot prove hardware
      // weakness. Sustained moderate slowness is still measured (median/p75).
      if (dt > 0 && dt < 600 && ms > this._frameWarmupUntil) {
        this.frameTimes.push(dt);
        if (this.frameTimes.length > 120) this.frameTimes.shift();
      }
    }
    var period = mode === 'light' ? this._periodLight : this._periodFull;
    if (this._budget.thread >= 1) period = Math.max(period, 1000 / 36);
    if (this._budget.thread >= 2) period = Math.max(period, 1000 / 26);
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
      var t0 = nowMs();
      if (this.glLost) {
        // static CSS fallback until webglcontextrestored
      } else if (this.threadOk) {
        this._renderGL(this.sceneTime);
      } else if (!this._2dStatic) {
        this._render2d(this.sceneTime, false);
      }
      var cost = nowMs() - t0;
      if (cost < 60) {
        this.effectTimes.push(cost);
        if (this.effectTimes.length > 60) this.effectTimes.shift();
      }
      this.stats.frames++;
      if (!this.glLost) this._prepareVhsField(ms, false);
    }

    if (this.brainVisible && this.brainCtx) {
      if (!this._brainLast || ms - this._brainLast >= 1000 / BRAIN_FPS) {
        this._brainLast = ms;
        this._drawBrain(this.sceneTime);
        this._drawBrainNoise(this.sceneTime);
      }
    }
    // VHS source texture is refreshed on its own bounded cadence; the
    // original Canvas UI shader animates continuously on its own RAF.
    this._updateVhsSourceIfNeeded(ms);

    this._updateStats(dt, doRender ? 1 : 0);
    if (!this._internalMode) this._autoTune(ms, dt);
    if (this.visible && this._mode() !== 'off') {
      this.running = true;
      this.raf = requestAnimationFrame(this._tick);
    }
  };

  Scene.prototype._applyBudgetLevel = function (layer, next, reason) {
    next = Math.max(0, Math.min(2, next));
    if (this._budget[layer] === next) return;
    this._budget[layer] = next;
    var text = layer + ': ' + (next === 0 ? 'restored max available profile' :
      (next === 1 ? 'reduced resolution/cadence (level 1)' : 'reduced resolution/cadence (level 2)')) +
      (reason ? ' — ' + reason : '');
    this._reasons.push({ at: Date.now(), layer: layer, level: next, reason: reason || '', text: text });
    if (this._reasons.length > 30) this._reasons.shift();
    this._budgetChangedAt = nowMs();
    if (layer === 'thread') {
      this._resizeTargets();
      this._renderStatic();
    } else if (layer === 'vhs') {
      this._resizeVhs();
      this._vhsFieldAt = 0;
      this._updateVhsSourceIfNeeded(0, true);
    } else if (layer === 'scroll') {
      // Budget changes only adjust grain density; never drop prewarmed safe
      // snapshots or block geometry mid-scroll (cache is reused/rescaled).
      if (this.vendor.scrollEngine && this.vendor.scrollEngine.setOptions) {
        // Preserve the original mechanics; only grain spacing changes.
        try {
          this.vendor.scrollEngine.setOptions({
            density: next >= 2 ? 3.2 : (next === 1 ? 2.7 : 2.0)
          });
        } catch (e) {}
      }
    } else if (layer === 'decrypt') {
      // Applied to new reveal instances via _decryptCell().
    }
  };

  Scene.prototype._autoTune = function (ms, dt) {
    if (this.reduced || !this.visible) return;
    // Never reallocate/repaint effect layers or switch budgets while scroll
    // motion or settle overlay owns the frame; defer until interaction ends.
    if (this._scrollInteractionActive()) return;
    if (ms < this._frameWarmupUntil + 1600) return;
    if (this._autoCooldownUntil && ms < this._autoCooldownUntil) return;
    if (this.frameTimes.length < 24) return;
    var sorted = this.frameTimes.slice().sort(function (a, b) { return a - b; });
    var p75 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.75))];
    var p95 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))];
    var eff = this.effectTimes.slice().sort(function (a, b) { return a - b; });
    var effP75 = eff.length ? eff[Math.min(eff.length - 1, Math.floor(eff.length * 0.75))] : 0;
    var slow = p75 > 26 || p95 > 42 || effP75 > 11;
    var fast = p75 <= 20 && p95 <= 30 && effP75 <= 7;
    if (slow) {
      this.fastSince = 0;
      if (!this.slowSince) this.slowSince = ms;
      var slowFor = ms - this.slowSince;
      var reason = 'sustained p75 ' + p75.toFixed(1) + 'ms, p95 ' + p95.toFixed(1) + 'ms / effect ' + effP75.toFixed(1) + 'ms';
      if (slowFor > 1400 && this._budget.thread < 2) {
        var nextLvl = this._budget.thread + 1;
        this._applyBudgetLevel('thread', nextLvl, reason);
        if (this._budget.vhs < nextLvl) this._applyBudgetLevel('vhs', nextLvl, reason);
        if (this._budget.scroll < nextLvl && nextLvl >= 2) this._applyBudgetLevel('scroll', nextLvl, reason);
        this.slowSince = ms;
        this.frameTimes = [];
        this.effectTimes = [];
      } else if (slowFor > 3200 && this._autoMode !== 'light') {
        // Still sustained after lighter internal budgets: keep every effect
        // active in compatible raster mode, only lower cadence/detail.
        this._applyBudgetLevel('thread', 2, reason);
        this._applyBudgetLevel('vhs', 2, reason);
        this._applyBudgetLevel('scroll', 2, reason);
        this._applyBudgetLevel('decrypt', 2, reason);
        this._autoMode = 'light';
        this.slowSince = 0;
        this.fastSince = 0;
        this.frameTimes = [];
        this.effectTimes = [];
        this._autoCooldownUntil = ms + 8000;
        this._resizeTargets();
        this._applyVhs();
        this._renderStatic();
        this._emitSystemMode();
      }
    } else if (fast) {
      this.slowSince = 0;
      if (!this.fastSince) this.fastSince = ms;
      var fastFor = ms - this.fastSince;
      var needBudget = this._budget.thread > 0 || this._budget.vhs > 0 ||
        this._budget.scroll > 0 || this._budget.decrypt > 0;
      var needMode = this._autoMode === 'light';
      var changed = false;
      if (needBudget && fastFor > 4000) {
        if (this._budget.thread > 0) this._applyBudgetLevel('thread', 0, 'performance recovered');
        if (this._budget.vhs > 0) this._applyBudgetLevel('vhs', 0, 'performance recovered');
        if (this._budget.scroll > 0) this._applyBudgetLevel('scroll', 0, 'performance recovered');
        if (this._budget.decrypt > 0) this._applyBudgetLevel('decrypt', 0, 'performance recovered');
        changed = true;
      }
      // Full-profile recovery needs its own longer sustained fast window;
      // keep fastSince across the intermediate budget restore so continuous
      // fast frames can reach it after cooldown.
      if (needMode && fastFor > 8000) {
        this._autoMode = 'full';
        this._emitSystemMode();
        changed = true;
      }
      if (changed) {
        this.slowSince = 0;
        this.frameTimes = [];
        this.effectTimes = [];
        this._autoCooldownUntil = ms + 6000;
        // Once both budgets and mode are restored the fast window is done;
        // while only budgets were restored and mode is still light, keep the
        // fast clock running so the later mode restore is reachable.
        if (!this._autoMode || this._autoMode === 'full') this.fastSince = 0;
        if (this._autoMode === 'full' && !needBudget) this.fastSince = 0;
        this._resizeTargets();
        this._applyVhs();
        this._renderStatic();
      }
    } else {
      this.slowSince = 0;
      this.fastSince = 0;
    }
  };

  Scene.prototype._updateStats = function (dt, rendered) {
    this.stats.layers = {
      thread: { enabled: this.threadOk && !this.glLost, level: this._budget.thread,
                backend: this.threadOk ? 'webgl2' : (this._2dStatic ? 'canvas2d-static' : 'canvas2d') },
      vhs: { engine: !!this.vendor.vhs, level: this._budget.vhs,
             reason: this._budget.vhs ? 'sustained load budget' : 'capability available' },
      scroll: { engine: !!this.vendor.scrollEngine, level: this._budget.scroll,
                cachedBlocks: this._scrollCache.size,
                cacheMisses: (this._fxMetrics && this._fxMetrics.misses) || 0,
                fastHits: (this._fxMetrics && this._fxMetrics.fast) || 0,
                exactHits: (this._fxMetrics && this._fxMetrics.exact) || 0,
                targets: (this._scrollBlocks || []).length },
      decrypt: { engine: !!(window.NeuralVendor && window.NeuralVendor.hasCanvasUI &&
                  window.NeuralVendor.hasCanvasUI()), level: this._budget.decrypt },
      brain: { atlas: !!this.atlasReady, poster: !!STATIC_READY,
               frame: this.brainFrame, fps: BRAIN_FPS, cycleSeconds: BRAIN_CYCLE_SECONDS },
      select: { engine: !!(window.NeuralVendor && window.NeuralVendor.hasCanvasUI &&
                  window.NeuralVendor.hasCanvasUI()) }
    };
    this.stats.reasons = this._reasons.slice(-8);
    this.stats.caps = this._caps;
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
      if (this._summaryAtlasHook && root.removeEventListener) {
        root.removeEventListener('adminbot-summary-settled', this._summaryAtlasHook);
      }
      this._summaryAtlasHook = null;
      this._cancel();
      if (this._resizeRaf) cancelAnimationFrame(this._resizeRaf);
      if (this._resizeTimer) clearTimeout(this._resizeTimer);
      if (this._atlasTimer) { clearTimeout(this._atlasTimer); this._atlasTimer = 0; }
      if (this._scrollSettleTimer) { clearTimeout(this._scrollSettleTimer); this._scrollSettleTimer = 0; }
      if (this._scrollHideTimer) { clearTimeout(this._scrollHideTimer); this._scrollHideTimer = 0; }
      if (this._vhsResizeTimer) { clearTimeout(this._vhsResizeTimer); this._vhsResizeTimer = 0; }
      this._vhsResizePending = false;
      this._clearProgrammaticScrollReset();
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
      if (this._onEscape) {
        document.removeEventListener('keydown', this._onEscape, true);
        this._onEscape = null;
      }
      if (this.vendor.vhs) {
        try { this.vendor.vhs.destroy(); } catch (eV) {}
        this.vendor.vhs = null;
      }
      if (this._reducedQuery && this._reducedQuery.removeEventListener && this._onReduced) {
        this._reducedQuery.removeEventListener('change', this._onReduced);
      }
      if (this._brainIO) this._brainIO.disconnect();
      if (this.vendor.scrollObserver) { this.vendor.scrollObserver.disconnect(); this.vendor.scrollObserver = null; }
      this._stopRevealWatch();
      this._clearTransitions();
      this._settleScrollImmediate('dispose');
      this._disposeVhs();
      this.detachScroll();
      if (this._vhsFieldCanvas) { this._vhsFieldCanvas.width = 0; this._vhsFieldCanvas.height = 0; }
      this._vhsFieldCanvas = null;
      this._vhsFieldCtx = null;
      this._vhsFieldValid = false;
      if (this._scrollCache && this._scrollCache.clear) this._scrollCache.clear();
      this._scrollCachePixels = 0;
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
      this._brainHost = null;
      this._brainPoster = null;
      this._brainStatus = null;
      this._ctx2d = null;
      this._buf = null;
      this._img = null;
      this._field = null;
      this.overlays.forEach(function (o) { if (o.parentNode) o.parentNode.removeChild(o); });
      this.overlays = [];
    } finally {
      if (!STATE.inst || STATE.inst === this || STATE.inst.root === this.root) {
        STATE.inst = null;
      }
    }
  };

  // ── VHS (original Canvas UI GLSL engine + live safe shell signal) ───────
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

  function makeVhsGrainDataUrl(w, h) {
    var c;
    try { c = document.createElement('canvas'); } catch (e) { return null; }
    if (!c || !c.getContext) return null;
    w = Math.max(1, Math.round(w));
    h = Math.max(1, Math.round(h));
    c.width = w; c.height = h;
    var g;
    try { g = c.getContext('2d'); } catch (e2) { g = null; }
    if (!g || typeof g.createImageData !== 'function' || typeof c.toDataURL !== 'function') return null;
    var img = g.createImageData(w, h);
    if (!img || !img.data) return null;
    var d = img.data;
    var seed = 1234567;
    function rnd() {
      seed = (seed * 1103515245 + 12345) & 0x7fffffff;
      return seed / 0x7fffffff;
    }
    for (var y = 0; y < h; y++) {
      var row = y * w * 4;
      for (var x = 0; x < w; x++) {
        var o = row + x * 4;
        var v = 150 + Math.round(rnd() * 105);
        d[o] = v; d[o + 1] = v; d[o + 2] = v;
        d[o + 3] = rnd() < 0.55 ? Math.round(10 + rnd() * 34) : 0;
      }
    }
    try {
      g.putImageData(img, 0, 0);
      return c.toDataURL('image/png');
    } catch (e3) { return null; }
  }

  Scene.prototype._syncVhsGrainFallback = function (force) {
    var box = null;
    try { box = this.root ? this.root.querySelector('.nc-vhs') : null; } catch (e) { box = null; }
    if (!box || !box.style || !box.classList) return;
    if (box.classList.contains('has-engine')) return;
    var w = Math.max(1, Math.round(
      (typeof window !== 'undefined' && window.innerWidth) || this.cssW || 1));
    var h = Math.max(1, Math.round(
      (typeof window !== 'undefined' && window.innerHeight) || this.cssH || 1));
    if (!force && this._vhsGrainBox === box && this._vhsGrainW === w &&
        this._vhsGrainH === h && this._vhsGrainUrl) return;
    var url = makeVhsGrainDataUrl(w, h);
    if (!url) return;
    this._vhsGrainBox = box;
    this._vhsGrainW = w;
    this._vhsGrainH = h;
    this._vhsGrainUrl = url;
    try { box.style.setProperty('--nc-vhs-grain', 'url("' + url + '")'); } catch (e2) {}
  };

  Scene.prototype._initVhs = function () {
    var self = this;
    var box = this.root ? this.root.querySelector('.nc-vhs') : null;
    if (!box) return;
    this._ensureVhsOutput();
    if (!this._vhsReadyHook && root && root.addEventListener) {
      this._vhsReadyHook = true;
      root.addEventListener('neural-modules-ready', function () {
        if (STATE.inst !== self) return;
        self._detectCaps();
        self.stats.caps = self._caps;
        self._applyVhs();
        self._flushPendingReveals();
        if (!self.vendor.scrollEngine) self.attachScroll();
      });
    }
    this._vhsReadyHookBound = true;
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

  Scene.prototype._vhsResolutionScale = function () {
    var w = Math.max(2, Math.round(this.cssW));
    var h = Math.max(2, Math.round(this.cssH));
    var baseDpr = Math.min(2, window.devicePixelRatio || 1);
    var resScale = this._budget.vhs >= 2 ? 0.52 : (this._budget.vhs >= 1 ? 0.74 : 1);
    var maxDim = 1500;
    if (Math.max(w, h) * baseDpr * resScale > maxDim) {
      resScale = maxDim / (Math.max(w, h) * baseDpr);
    }
    return Math.max(0.2, resScale);
  };

  Scene.prototype._scrollInteractionActive = function () {
    if (!this.vendor || !this.vendor.scrollHost) return false;
    if (this._scrollOverlayVisible || this._scrollSettling === false) return true;
    var last = this._scrollLastInputAt || 0;
    return !!(last && (nowMs() - last) < 700);
  };

  Scene.prototype._schedulePendingVhsResize = function () {
    if (this._vhsResizeTimer) return;
    var self = this;
    this._vhsResizeTimer = setTimeout(function () {
      self._vhsResizeTimer = 0;
      if (!self.vendor || !self.vendor.vhs) {
        self._vhsResizePending = false;
        return;
      }
      if (self._scrollInteractionActive()) {
        self._schedulePendingVhsResize();
        return;
      }
      self._resizeVhs(true);
    }, 220);
  };

  Scene.prototype._resizeVhs = function (force) {
    var out = this.vendor.vhsOutput;
    if (!out) return;
    // Resizing the WebGL VHS canvas reallocates its backing store; defer
    // adaptive budget changes while scroll motion/input is active.
    if (!force && this._scrollInteractionActive()) {
      this._vhsResizePending = true;
      this._schedulePendingVhsResize();
      return;
    }
    if (this._vhsResizeTimer) {
      clearTimeout(this._vhsResizeTimer);
      this._vhsResizeTimer = 0;
    }
    this._vhsResizePending = false;
    var resScale = this._vhsResolutionScale();
    if (this.vendor.vhs) {
      try {
        this.vendor.vhs.setOptions({ resolutionScale: resScale });
        this.vendor.vhs.resize();
      } catch (e) {}
    }
  };

  // Safe VHS field source: the already rendered background canvas (Thread
  // light / Canvas2D hatch) is copied into an offscreen buffer immediately
  // after the background render on the same tick, before the browser can
  // clear the WebGL back buffer. No DOM walk, private data or VHS canvas
  // itself enters the signal.
  Scene.prototype._vhsSourcePeriod = function () {
    return this._budget.vhs >= 2 ? 300 : (this._budget.vhs >= 1 ? 200 : 120);
  };

  Scene.prototype._vhsSignalSize = function () {
    var cssW = Math.max(1, this.cssW), cssH = Math.max(1, this.cssH);
    var budgetScale = this._budget.vhs >= 2 ? 0.62 : (this._budget.vhs >= 1 ? 0.8 : 1);
    var targetW = Math.max(180, Math.min(760, Math.round(cssW * 0.5 * budgetScale)));
    var targetH = Math.max(120, Math.round(targetW * cssH / cssW));
    return { w: targetW, h: targetH };
  };

  Scene.prototype._prepareVhsField = function (ms, force) {
    if (this.reduced || this._mode() === 'off' || !this.visible) return false;
    var src = this.bgCanvas;
    if (!src || !src.width || !src.height || this.glLost ||
        src === this.vendor.vhsSource || src === this.vendor.vhsOutput) {
      this._vhsFieldValid = false;
      return false;
    }
    var period = this._vhsSourcePeriod();
    var t = ms || nowMs();
    if (!force && this._vhsFieldAt && Math.abs(t - this._vhsFieldAt) < period) return false;
    this._vhsFieldAt = t;
    var dims = this._vhsSignalSize();
    var copy = this._vhsFieldCanvas;
    if (!copy) {
      try { copy = document.createElement('canvas'); } catch (e) { copy = null; }
      if (!copy) { this._vhsFieldValid = false; return false; }
      this._vhsFieldCanvas = copy;
      this._vhsFieldCtx = null;
    }
    if (copy.width !== dims.w || copy.height !== dims.h) {
      copy.width = dims.w;
      copy.height = dims.h;
      this._vhsFieldCtx = null;
    }
    var fctx = this._vhsFieldCtx;
    if (!fctx) {
      try { fctx = copy.getContext('2d'); } catch (e2) { fctx = null; }
      this._vhsFieldCtx = fctx;
    }
    if (!fctx) { this._vhsFieldValid = false; return false; }
    try {
      fctx.setTransform(1, 0, 0, 1, 0, 0);
      fctx.globalAlpha = 1;
      fctx.globalCompositeOperation = 'source-over';
      fctx.clearRect(0, 0, copy.width, copy.height);
      fctx.imageSmoothingEnabled = true;
      if ('imageSmoothingQuality' in fctx) fctx.imageSmoothingQuality = 'high';
      fctx.drawImage(src, 0, 0, copy.width, copy.height);
      this._vhsFieldValid = true;
      return true;
    } catch (e3) {
      this._vhsFieldValid = false;
      return false;
    }
  };

  Scene.prototype._drawVhsSignal = function (canvas, w, h, time) {
    // Safe analog signal: live background field + subtle thread hatching and
    // time-varying horizontal interference. The original VHS shader applies
    // wave/jitter/crease/switching/grain/chroma/scanlines continuously.
    var dims = this._vhsSignalSize();
    var targetW = dims.w, targetH = dims.h;
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW; canvas.height = targetH;
    }
    var ctx = canvas.getContext('2d');
    if (!ctx) return;
    var cssW = Math.max(1, this.cssW), cssH = Math.max(1, this.cssH);
    var sx = targetW / cssW, sy = targetH / cssH;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, targetW, targetH);
    var still = this.reduced || this._mode() === 'off';
    var t = still ? 0 : time;
    // 1) Delicate, broken diagonal thread hatch (closer to the reference's
    // subtle analog surface than a uniform bright procedural overlay).
    ctx.save();
    ctx.globalAlpha = 0.34;
    var hatchGap = 14 * Math.max(0.7, sx * 1.7);
    var phase = t * 0.35;
    for (var d = -targetH; d < targetW + targetH; d += hatchGap) {
      var grad = (Math.sin((d + phase * 18) * 0.045) + 1) * 0.5;
      var segSeed = Math.floor(d * 0.37 + t * 1.3);
      ctx.strokeStyle = 'rgba(150, 176, 214, ' + (0.028 + 0.07 * grad) + ')';
      ctx.lineWidth = 1;
      for (var hy = 0; hy < targetH; hy += 22) {
        if (fastRand(segSeed, Math.floor(hy / 22)) < 0.36) continue;
        var l0 = hy + fastRand(segSeed + 5, hy) * 8;
        var l1 = Math.min(targetH, l0 + 10 + fastRand(segSeed + 9, hy) * 14);
        ctx.beginPath();
        ctx.moveTo(d + l0 * 0.72, l0);
        ctx.lineTo(d + l1 * 0.72, l1);
        ctx.stroke();
      }
    }
    ctx.restore();
    // 2) Live background field (copied same-tick at VHS cadence). A missing
    // or lost field falls back safely to the hatch/interference signal below.
    var field = (this._vhsFieldValid && this._vhsFieldCanvas)
      ? this._vhsFieldCanvas : this.bgCanvas;
    if (field && field !== canvas && field !== this.vendor.vhsOutput &&
        field.width && field.height && !this.glLost) {
      ctx.save();
      try {
        ctx.globalAlpha = 0.32;
        ctx.globalCompositeOperation = 'source-over';
        ctx.drawImage(field, 0, 0, targetW, targetH);
      } finally {
        ctx.restore();
      }
    }
    // 3) Spatial horizontal dashes/bits of varied length (not one looping band).
    ctx.save();
    var seedBase = Math.floor(t * 6);
    var rows = Math.max(24, Math.round(targetH / 4));
    for (var r = 0; r < rows; r++) {
      var rowY = (r + 0.5) * targetH / rows;
      var rv = fastRand(r * 7 + 3, seedBase);
      if (rv < 0.52) continue;
      var len = 3 + Math.floor(fastRand(r + 11, seedBase * 3) * 16);
      var rx = fastRand(r * 13 + 5, seedBase) * targetW;
      var bright = 0.10 + 0.28 * fastRand(r * 3 + 1, seedBase * 5);
      ctx.fillStyle = 'rgba(176, 202, 236, ' + bright.toFixed(3) + ')';
      ctx.fillRect(rx, rowY, len, 1);
      if (fastRand(r, seedBase + 4) > 0.82) {
        ctx.fillStyle = 'rgba(214, 226, 246, ' + (bright * 0.8).toFixed(3) + ')';
        ctx.fillRect((rx + targetW * 0.37) % targetW, rowY, Math.max(2, len * 0.6), 1);
      }
    }
    ctx.restore();
    // 4) Subtle time-varying horizontal interference (multi-frequency).
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    for (var k = 0; k < 5; k++) {
      var gy = (fastRand(k * 9 + 2, seedBase) * targetH) | 0;
      var gw = targetW * (0.25 + 0.6 * fastRand(k + 4, seedBase));
      var gx = (fastRand(k * 5 + 7, seedBase) * Math.max(1, targetW - gw)) | 0;
      ctx.fillStyle = 'rgba(120, 152, 200, ' + (0.035 + 0.05 * fastRand(k, seedBase)).toFixed(3) + ')';
      ctx.fillRect(gx, gy, gw, 1);
    }
    ctx.restore();
  };

  Scene.prototype._updateVhsSourceIfNeeded = function (ms, force) {
    if (!this.vendor.vhs || this.reduced || this._mode() === 'off' || !this.visible) return;
    if (!this.vendor.vhs.invalidateSource) return;
    var period = this._vhsSourcePeriod();
    if (!force && this._vhsSourceAt && Math.abs(ms - this._vhsSourceAt) < period) return;
    this._vhsSourceAt = ms || nowMs();
    var src = this.vendor.vhsSource;
    var out = this.vendor.vhsOutput;
    if (!src || !out) return;
    this._drawVhsSignal(src, out.width || 640, out.height || 360, this.sceneTime);
    try { this.vendor.vhs.invalidateSource(); } catch (e) {}
  };

  Scene.prototype._bindVhsContextHandlers = function (out) {
    var self = this;
    if (!out || this._vhsCtxBound === out) return;
    this._vhsCtxBound = out;
    out.addEventListener('webglcontextlost', function (e) {
      e.preventDefault();
      self._vhsContextLost = true;
    }, false);
    out.addEventListener('webglcontextrestored', function () {
      self._vhsContextLost = false;
      // Recreate only the lost WebGL context; page/state/native DOM untouched.
      try { if (self.vendor.vhs) self.vendor.vhs.destroy(); } catch (e) {}
      self.vendor.vhs = null;
      self._refreshVhs();
    }, false);
  };

  Scene.prototype.invalidateVhs = function () {
    // Keep the engine and its time/phase; only refresh the safe signal source.
    this._vhsFieldAt = 0;
    var out = this.vendor.vhsOutput;
    if (out && out.style) out.style.visibility = 'visible';
    if (this.vendor.vhs) this._updateVhsSourceIfNeeded(0, true);
  };

  Scene.prototype._refreshVhs = function () {
    var self = this;
    if (!this.vhs || this._mode() === 'off' || !this.visible) return;
    if (this.reduced) return;
    if (!window.NeuralVendor || !window.NeuralVendor.hasCanvasUI ||
        !window.NeuralVendor.hasCanvasUI()) return;
    if (!this._ensureVhsOutput()) return;
    this._resizeVhs(true);
    var out = this.vendor.vhsOutput;
    var src = this.vendor.vhsSource;
    if (!src) {
      src = document.createElement('canvas');
      this.vendor.vhsSource = src;
    }
    if (!this.vendor.vhs) {
      var box = this.root.querySelector('.nc-vhs');
      this._drawVhsSignal(src, out.width || 640, out.height || 360, this.sceneTime);
      try {
        this.vendor.vhs = NeuralVendor.createVHS({
          source: src, content: this.root, output: out, raster: true
        }, {
          speed: 0.5, wave: 0.9, jitter: 0.22, crease: 0.12,
          switching: 0.05, switchingHeight: 0.02, bloom: 0.34,
          aberration: 1.6, acBeat: 0.7, grain: 0.09, scanlines: 0.08,
          vignette: 0, barrel: 0, saturation: 1, exposure: 1,
          resolutionScale: this._vhsResolutionScale()
        });
      } catch (e) { this.vendor.vhs = null; }
      if (!this.vendor.vhs) {
        if (box) box.classList.remove('has-engine');
        this._syncVhsGrainFallback();
        return;
      }
      if (box) box.classList.add('has-engine');
      try { this.vendor.vhs.resize(); } catch (e2) {}
      out.style.visibility = 'visible';
      this._vhsSourceAt = nowMs();
      this._bindVhsContextHandlers(out);
    } else {
      // Refresh the field source only; never recreate the WebGL context or
      // reset the tape time phase on route/resize/modal changes.
    }
    this._updateVhsSourceIfNeeded(0, true);
  };

  // ── Particle Scroll (original Canvas UI engine, real scroll viewport) ────
  // Safe visible content participates in the scroll/decrypt effects: memory
  // lists, long Status/Analytics blocks, graph cards and neutral table/form
  // framing are included; only private logs/prompts, form inputs/secret
  // fields/dialogs and live inner canvases (charts/graphs/particles) are
  // excluded or punched as native holes.
  var SCROLL_EXCLUDE = [
    '[data-status-logs]', '.status-logs', '#status-logs',
    '.logs-panel', '.log-panel', '.log-row',
    '.palette-root', '.modal-backdrop', '.model-task-drawer', '.shop-modal',
    '.nc-home-hero .nc-home-brain-frame', '.cui-ps-popup', '.cui-ps-stage',
    '.cui-ps-canvas', '.nc-scope-select-effect', '#scope-panel', '.scope-panel',
    '.main-header', '.nc-statusbar', '.app-sidebar', '.app-drawer',
    '.speech-fullscreen', 'input', 'textarea', 'select',
    '[contenteditable="true"]', '[role="dialog"]', '.modal-card',
    '.nc-scroll-overlay', '.nc-decrypt-overlay', '.hb-tip'
  ].join(',');
  var REVEAL_EXCLUDE = [
    '.module-toolbar', '[data-status-logs]', '.status-logs', '#status-logs',
    '.logs-panel', '.log-panel', '.log-row',
    '.palette-root', '.cui-ps-popup', '.nc-scope-select-effect',
    '#scope-panel', '.scope-panel', 'input', 'textarea', 'select',
    '[contenteditable="true"]', '.hb-tip'
  ].join(',');
  // Sensitive/interactive holes for the scroll raster fallback and source
  // punch-out: inputs/secrets/private logs/prompts/errors and live canvases
  // stay native; ordinary buttons/cards/text participate in the frontier.
  var SCROLL_HOLE_SELECTOR = [
    'input', 'textarea', 'select', '[contenteditable="true"]',
    '[data-secret]', '[data-sensitive]', '[data-fx-private]',
    '[hidden]', '[inert]', '.secret-field', '.secret-field__input',
    '.shop-price', '[data-price]', '.price', '[data-status-logs]',
    '.status-logs', '.log-panel', '.log-row', '[role="alert"]',
    '.nc-problem', '[data-status-error]', '.field-error',
    '.cui-ps-popup', '.cui-ps-stage', '.cui-ps-canvas', '.cui-ps-host',
    '.nc-scope-select-effect', '#scope-panel', '.scope-panel',
    '.main-header', '.nc-statusbar', '.app-sidebar', '.palette-root',
    '.modal-backdrop', '[role="dialog"]', '.app-drawer',
    '.shop-modal', '.model-task-drawer', '.speech-fullscreen',
    '.prompt-body', '.prompt-editor', '.kv-editor', '.shop-checkout',
    '.payment', '.speech-editor', '.hb-tip', 'iframe', 'object', 'video'
  ].join(',');
  // Search/filter cards containing live inputs: prefer a neutral local block
  // for Decrypt targets, and keep any focused/typed input hole native.
  var INPUT_CARD_SELECTOR = [
    '.mem-search-card', '.model-center__search', '[data-mca17c="root"]'
  ].join(',');
  function isInputCardEl(el) {
    try { return !!(el && el.matches && el.matches(INPUT_CARD_SELECTOR)); }
    catch (e) { return false; }
  }
  var SCROLL_BLOCK_SELECTOR = [
    '.nc-home-summary', '.nc-home-hero > .nc-frame', '.hub-head',
    '.module-group', '.w10-section', '.status-grid > .card', '.hub-card',
    '.nc-frame__content > .card', '.nc-frame__content > section',
    '.nc-frame__content > .nc-home-hero', '.card', '.module-card',
    '.status-block', '.nc-frame:not(.nc-page-frame)', '.mem-list', '.status-graph',
    '[data-cog-map]', '.cognition-graph', '.shop-head', '.shop-balance', '.shop-card'
  ].join(',');
  var SCROLL_HEADING_SELECTOR = [
    'h1', 'h2', 'h3', 'h4', '.card-title', '.w10-section__title',
    '.module-group-title', '.nc-frame__title', '.nc-h2', '.hub-head',
    '.nc-home-summary__head .nc-h2', '.workspace-h1', '.modal-title'
  ].join(',');
  // Single private/excluded contract for the candidate traversal, text
  // indexing, fast raster and source punch-out. Synchronized with
  // neural-vendor.js SENSITIVE_SELECTOR.
  var FX_PRIVATE = [
    SCROLL_EXCLUDE, SCROLL_HOLE_SELECTOR, '.hb-tip', '[data-fx-private]',
    '[contenteditable]:not([contenteditable="false"])',
    '[hidden]', '[inert]', '.nc-scroll-overlay', '.nc-decrypt-overlay',
    'script', 'style', 'template', 'iframe', 'object', 'video'
  ].join(',');
  var FX_SPATIAL_STEP = 128;
  var FX_SAFE_CANVAS_SELECTOR = [
    'canvas[data-fx-safe-canvas]', '.keys-chart canvas',
    '.cognition-graph canvas:not(.cog-fx)'
  ].join(',');
  var FX_SURFACE_SELECTOR = [
    '.card', '.card-solid', '[data-glass]', '.nc-frame', '.nc-home-summary',
    '.w10-section', '.status-block', '.module-card', '.module-group',
    '.hub-card', '.shop-card', '.shop-head', '.shop-balance', '.prov-block',
    '.model-role-card', '.model-connection-row', '.model-task-row',
    '.nc-llm-row', '.ribbon', '.sfeed-item', '.mem-list', 'section', 'article',
    '.nc-home-hero .nc-frame', '.status-graph', '.cognition-graph'
  ].join(',');
  var FX_FILL_SELECTOR = [
    '[data-fx-part="fill"]', '[data-fx-fill]', 'button', '[role="button"]',
    '.badge', '.nc-pip', '.nc-dot', '.viz-heat__cell', '.viz-heat__legend-cell',
    '.viz-heat__legend-dot', '.viz-heat__picked', '.ctl-toggle__track',
    '.ctl-toggle__thumb', '.ctl-progress__track', '.ctl-progress__fill',
    '.progress', '.progress-bar', '.ctl-meter', '.nc-avail-dot'
  ].join(',');
  var FX_LINE_TARGET_SELECTOR = '[data-fx-part="line"]';
  var FX_LINE_CONTAINER_SELECTOR = SCROLL_BLOCK_SELECTOR;
  var FX_TARGET_ID_SEQ = 0;

  function scrollZones(height) {
    var h = Math.max(1, height);
    var band = Math.min(h * 0.32, Math.max(88, Math.min(196, h * 0.23)));
    return { h: h, band: band, pad: 52 };
  }
  function scrollStrength(y, z) {
    var u = Math.max(0, Math.min(1, Math.min(y, z.h - y) / z.band));
    return 0.5 + 0.5 * u * u * (3 - 2 * u);
  }
  function touchesZone(rect, top, z) {
    var a = rect.top - top, b = rect.bottom - top;
    return b > -z.pad && a < z.h + z.pad &&
      (a < z.band + z.pad || b > z.h - z.band - z.pad);
  }
  function sameScrollFrame(prepared, scene) {
    var host = scene.vendor.scrollHost;
    return Boolean(prepared && host && host.isConnected &&
      prepared.host === host &&
      prepared.epoch === scene.vendor.scrollEpoch &&
      prepared.layoutRevision === scene.layoutRevision &&
      prepared.top === host.scrollTop && prepared.left === host.scrollLeft &&
      prepared.width === host.clientWidth &&
      prepared.height === host.clientHeight &&
      prepared.dpr === window.devicePixelRatio);
  }
  function chooseScrollRaster(scene, el, rect, exact, role) {
    var usable = function (s) {
      return s && s.width > 0 && s.height > 0 &&
        s.__ncEpoch === scene.vendor.scrollEpoch &&
        s.__ncGen === scene._scrollBlockGeneration(el) &&
        s.__ncInk === true &&
        (!role || !s.__ncRole || s.__ncRole === role) &&
        Math.abs(s.__ncCssW - rect.width) <= 1 &&
        Math.abs(s.__ncCssH - rect.height) <= 1;
    };
    if (usable(exact)) return exact;
    var fastMap = scene._fxRuns && scene._fxRuns.get(el);
    var fast = fastMap && role ? fastMap[role] : fastMap;
    return usable(fast) ? fast : null;
  }
  function fxZoneRectsFor(sr, z) {
    var w = sr.width || 0;
    var top = sr.top;
    return {
      top: { left: sr.left, right: sr.left + w, top: top - z.pad,
        bottom: top + z.band + z.pad, width: w, height: z.band + 2 * z.pad },
      bottom: { left: sr.left, right: sr.left + w,
        top: top + z.h - z.band - z.pad, bottom: top + z.h + z.pad,
        width: w, height: z.band + 2 * z.pad }
    };
  }
  var FX_CACHE_PIXELS = 3600000;
  function fxCoreZoneRects(sr, z) {
    var w = sr.width || 0;
    var top = sr.top;
    return {
      top: { left: sr.left, right: sr.left + w, top: top,
        bottom: top + z.band, width: w, height: z.band },
      bottom: { left: sr.left, right: sr.left + w,
        top: top + z.h - z.band, bottom: top + z.h,
        width: w, height: z.band }
    };
  }
  function fxDistanceToZones(r, zr) {
    if (!r || !zr) return { inZone: false, dist: 1e9 };
    var inTop = r.bottom > zr.top.top && r.top < zr.top.bottom;
    var inBottom = r.bottom > zr.bottom.top && r.top < zr.bottom.bottom;
    if (inTop || inBottom) return { inZone: true, dist: 0 };
    var dTop = r.bottom <= zr.top.top ? zr.top.top - r.bottom : r.top - zr.top.bottom;
    var dBottom = r.bottom <= zr.bottom.top ? zr.bottom.top - r.bottom : r.top - zr.bottom.bottom;
    var dist = Math.min(Math.max(0, dTop), Math.max(0, dBottom));
    return { inZone: false, dist: dist };
  }
  function fxHiddenByAncestor(el, scroller) {
    var cur = el;
    while (cur) {
      try {
        if (cur.hidden || cur.inert) return true;
        var cs = window.getComputedStyle(cur);
        if (!cs || cs.display === 'none' || cs.visibility === 'hidden' ||
            cs.visibility === 'collapse' || cs.position === 'fixed' ||
            Number(cs.opacity) === 0) return true;
      } catch (e) {}
      if (cur === scroller) break;
      cur = cur.parentElement;
    }
    return false;
  }
  function fxClipRect(scroller, el) {
    // Actual ancestor clip only (overflow hidden/clip/scroll between the node
    // and the scroller); the scroll viewport itself must never truncate the
    // route-wide index or off-screen rows would lose their targets.
    var clip = null;
    var cur = el;
    while (cur && cur !== scroller) {
      try {
        var cs = window.getComputedStyle(cur);
        var ovs = cs ? [cs.overflow, cs.overflowX, cs.overflowY] : [];
        var clipped = false;
        for (var ovi = 0; ovi < ovs.length; ovi++) {
          if (ovs[ovi] && ovs[ovi] !== 'visible') { clipped = true; break; }
        }
        if (cs && clipped) {
          var cr = cur.getBoundingClientRect();
          if (!clip) {
            clip = { left: cr.left, top: cr.top, right: cr.right, bottom: cr.bottom };
          } else {
            clip.left = Math.max(clip.left, cr.left);
            clip.top = Math.max(clip.top, cr.top);
            clip.right = Math.min(clip.right, cr.right);
            clip.bottom = Math.min(clip.bottom, cr.bottom);
          }
        }
      } catch (e1) {}
      cur = cur.parentElement;
    }
    if (!clip) return null;
    clip.width = Math.max(0, clip.right - clip.left);
    clip.height = Math.max(0, clip.bottom - clip.top);
    return clip;
  }
  function fxHasDirectText(el) {
    if (!el || !el.childNodes) return false;
    for (var i = 0; i < el.childNodes.length; i++) {
      var n = el.childNodes[i];
      if (n && n.nodeType === 3 && /\S/.test(n.data || '')) return true;
    }
    return false;
  }
  function fxElementHasChildText(el) {
    if (!el || !el.querySelectorAll) return false;
    try {
      var kids = el.querySelectorAll('*');
      for (var i = 0; i < kids.length; i++) {
        if (fxHasDirectText(kids[i])) return true;
      }
    } catch (e) {}
    return false;
  }
  function fxCanvasHasInk(canvas) {
    try {
      var ctx = canvas.getContext('2d');
      if (!ctx || typeof ctx.getImageData !== 'function') return true;
      var d = ctx.getImageData(0, 0, Math.max(1, canvas.width),
        Math.max(1, canvas.height)).data;
      for (var i = 3; i < d.length; i += 4) if (d[i] > 8) return true;
      return false;
    } catch (e) { return true; }
  }
  function indexTextParts(root, scroller, put) {
    var doc = (root && root.ownerDocument) || document;
    if (!root || !doc || typeof doc.createTreeWalker !== 'function') return;
    var NF = (typeof NodeFilter !== 'undefined') ? NodeFilter :
      (window.NodeFilter || { SHOW_TEXT: 4, FILTER_ACCEPT: 1, FILTER_REJECT: 2 });
    var walk = doc.createTreeWalker(root, NF.SHOW_TEXT, {
      acceptNode: function (n) {
        var el = n.parentElement;
        if (!el || (el.closest && el.closest(FX_PRIVATE))) return NF.FILTER_REJECT;
        if (el.closest && el.closest('svg')) return NF.FILTER_REJECT;
        return /\S/.test(n.data || '') ? NF.FILTER_ACCEPT : NF.FILTER_REJECT;
      }
    });
    var sr = scroller.getBoundingClientRect();
    var top = sr.top + (scroller.clientTop || 0);
    var dy = scroller.scrollTop || 0;
    var r = doc.createRange ? doc.createRange() : null;
    if (!r) return;
    for (var n = walk.nextNode(); n; n = walk.nextNode()) {
      var el = n.parentElement, cs = null;
      try { cs = window.getComputedStyle(el); } catch (eCs) { continue; }
      if (!cs || cs.visibility !== 'visible' || Number(cs.opacity) === 0 ||
          cs.display === 'none') continue;
      if (fxHiddenByAncestor(el, scroller)) continue;
      r.selectNodeContents(n);
      var clip = fxClipRect(scroller, el);
      var rects0 = Array.from(r.getClientRects()).filter(function (b) {
        if (!b.width || !b.height) return false;
        if (clip && (b.right <= clip.left || b.left >= clip.right ||
            b.bottom <= clip.top || b.top >= clip.bottom)) return false;
        return true;
      });
      if (!rects0.length) continue;
      var rects = rects0.map(function (b) {
        return { left: b.left, top: b.top, right: b.right, bottom: b.bottom,
          width: b.width, height: b.height };
      });
      put({ node: n, owner: el, rects: rects, y0: rects[0].top - top + dy,
        y1: rects[rects.length - 1].bottom - top + dy });
    }
  }

  Scene.prototype._scrollScroller = function () {
    if (!this.root || !this.root.querySelector) return null;
    return this.root.querySelector('main.scroll-area, .nc-main') ||
      this.root.querySelector('.scroll-area');
  };

  Scene.prototype._scrollSpreadMargin = function () {
    // Lateral allowance for glyph dust: the effect canvas extends past the
    // scroller sides (under the shell chrome / clipped by the viewport) so
    // particles never end on an inner vertical scissor line at content edges.
    return 36;
  };

  function _rectVisibleIn(r, vh) {
    return r.bottom > 0 && r.top < vh && r.width > 8 && r.height > 8;
  }
  Scene.scrollZones = scrollZones;
  Scene.scrollStrength = scrollStrength;
  Scene.touchesZone = touchesZone;
  Scene.chooseScrollRaster = chooseScrollRaster;
  Scene.sameScrollFrame = sameScrollFrame;

  Scene.prototype._bumpLayoutRevision = function () {
    this.layoutRevision = (this.layoutRevision || 0) + 1;
    this._scrollSourceDirty = true;
  };

  Scene.prototype._layoutScrollViewport = function () {
    var scroller = this.vendor.scrollHost;
    var out = this.vendor.scrollOutput;
    if (!scroller || !out) return;
    var r = scroller.getBoundingClientRect();
    var clientLeft = Number(scroller.clientLeft) || 0;
    var clientTop = Number(scroller.clientTop) || 0;
    var width = Math.max(2, Number(scroller.clientWidth) || Math.round(r.width));
    var height = Math.max(2, Number(scroller.clientHeight) || Math.round(r.height));
    var left = Number(r.left) + clientLeft;
    var top = Number(r.top) + clientTop;
    var dpr = window.devicePixelRatio || 1;
    var sig = [r.left, r.top, r.width, r.height, width, height, dpr,
      window.innerWidth || 0, window.innerHeight || 0, scroller.scrollWidth || 0].join('|');
    if (sig !== this._scrollLayoutSig) {
      this._scrollLayoutSig = sig;
      this._bumpLayoutRevision();
    }
    var z = scrollZones(height);
    var scrollTop = Number(scroller.scrollTop) || 0;
    var scrollLeft = Number(scroller.scrollLeft) || 0;
    this._scrollClipTop = 0;
    this._scrollViewport = {
      left: left, top: top, width: width, height: height,
      rawLeft: r.left, rawTop: r.top, rawWidth: r.width, rawHeight: r.height,
      clientLeft: clientLeft, clientTop: clientTop, dpr: dpr,
      scrollTop: scrollTop, scrollLeft: scrollLeft
    };
    this._fxFrame = { scrollTop: scrollTop, z: z };
    var zr = fxZoneRectsFor({ left: left, top: top, width: width }, z);
    this._fxZoneRects = {
      top: zr.top, bottom: zr.bottom,
      topEdge: top, height: height, z: z
    };
    if (this.vendor.scrollEngine && this.vendor.scrollEngine.resize) {
      try { this.vendor.scrollEngine.resize(); } catch (e) {}
    }
  };

  Scene.prototype._styleForScroll = function (el) {
    if (!this._scrollStyleCache) this._scrollStyleCache = new WeakMap();
    var cached = this._scrollStyleCache.get(el);
    if (cached) return cached;
    var info = { bg: '', border: '', bw: 0, color: '' };
    try {
      var cs = window.getComputedStyle(el);
      info.bg = cs.backgroundColor || '';
      info.border = cs.borderTopColor || cs.borderLeftColor || '';
      info.bw = parseFloat(cs.borderTopWidth || '0') || 0;
      info.color = cs.color || '';
    } catch (e) {}
    this._scrollStyleCache.set(el, info);
    return info;
  };

  Scene.prototype._fxStableId = function (el) {
    if (!this._fxTargetIds) this._fxTargetIds = new WeakMap();
    var id = this._fxTargetIds.get(el);
    if (!id) {
      id = ++FX_TARGET_ID_SEQ;
      this._fxTargetIds.set(el, id);
    }
    return id;
  };

  Scene.prototype._fxKeyEntry = function (el, role) {
    if (!this._fxKeys) this._fxKeys = new WeakMap();
    var map = this._fxKeys.get(el);
    if (!map) { map = {}; this._fxKeys.set(el, map); }
    var entry = map[role];
    if (!entry) {
      var nid = this._fxStableId(el);
      entry = { el: el, role: role, nodeId: nid,
        key: 'fx:' + nid + ':' + role };
      map[role] = entry;
    }
    return entry;
  };

  Scene.prototype._fxHasLineGeometry = function (el, cs) {
    if (!cs) return false;
    try {
      var sides = ['Top', 'Right', 'Bottom', 'Left'];
      for (var i = 0; i < sides.length; i++) {
        var w = parseFloat(cs['border' + sides[i] + 'Width'] || '0') || 0;
        var st = cs['border' + sides[i] + 'Style'] || '';
        var col = cs['border' + sides[i] + 'Color'] || '';
        if (w > 0 && st !== 'none' && st !== 'hidden' &&
            fxVisibleColor(col)) return true;
      }
    } catch (e) {}
    return false;
  };

  Scene.prototype._fxHasPseudoShape = function (el) {
    var pseudos = ['::before', '::after'];
    for (var i = 0; i < pseudos.length; i++) {
      try {
        var ps = window.getComputedStyle(el, pseudos[i]);
        if (!ps) continue;
        var content = ps.content;
        if (!content || content === 'none' || content === 'normal') continue;
        if (ps.display === 'none' || ps.visibility === 'hidden') continue;
        var hasBg = fxVisibleColor(ps.backgroundColor) ||
          (ps.backgroundImage && ps.backgroundImage !== 'none');
        var hasBorder = (parseFloat(ps.borderTopWidth || '0') || 0) > 0 ||
          (parseFloat(ps.borderLeftWidth || '0') || 0) > 0;
        if (hasBg || hasBorder) return true;
      } catch (e) {}
    }
    return false;
  };

  Scene.prototype._fxShouldFill = function (el, cs) {
    if (!el || !cs) return false;
    try {
      if (el.matches && el.matches(FX_SURFACE_SELECTOR)) return false;
      var hasBg = fxVisibleColor(cs.backgroundColor) ||
        (cs.backgroundImage && cs.backgroundImage !== 'none');
      var hasShadow = cs.boxShadow && cs.boxShadow !== 'none';
      var hasPseudo = this._fxHasPseudoShape(el);
      if (!hasBg && !hasShadow && !hasPseudo) return false;
      var explicit = !!(el.matches &&
        el.matches('[data-fx-part="fill"], [data-fx-fill]'));
      var control = !!(el.matches && el.matches(FX_FILL_SELECTOR));
      var noDescText = !fxElementHasChildText(el);
      return !!(explicit || control || ((hasBg || hasShadow || hasPseudo) && noDescText));
    } catch (e) { return false; }
  };

  Scene.prototype._fxQueryTargets = function (topDoc, bottomDoc) {
    var out = [];
    var index = this._fxIndex;
    if (!index || !index.size) return out;
    var step = FX_SPATIAL_STEP;
    var s0 = Math.floor(topDoc / step), s1 = Math.floor(bottomDoc / step);
    var seen = this._fxQuerySeen || (this._fxQuerySeen = new Set());
    seen.clear();
    for (var seg = s0; seg <= s1; seg++) {
      var list = index.get(seg);
      if (!list) continue;
      for (var i = 0; i < list.length; i++) {
        var rec = list[i];
        if (seen.has(rec.key)) continue;
        seen.add(rec.key);
        out.push(rec);
      }
    }
    seen.clear();
    return out;
  };

  Scene.prototype._fxSegmentIndex = function (rec, remove) {
    if (!this._fxIndex) this._fxIndex = new Map();
    var step = FX_SPATIAL_STEP;
    var s0 = Math.floor(rec.y0 / step), s1 = Math.floor(rec.y1 / step);
    for (var seg = s0; seg <= s1; seg++) {
      var list = this._fxIndex.get(seg);
      if (!list) { list = []; this._fxIndex.set(seg, list); }
      if (remove) {
        var ri = list.indexOf(rec);
        if (ri >= 0) list.splice(ri, 1);
      } else {
        list.push(rec);
      }
    }
  };

  Scene.prototype._fxRemoveTargetsIn = function (root) {
    if (!root || !this._scrollBlocks) return;
    var keep = [];
    var clearedEls = new Set();
    for (var i = 0; i < this._scrollBlocks.length; i++) {
      var rec = this._scrollBlocks[i];
      var el = rec.el;
      var inside = el && (el === root ||
        (root.contains && root.contains(el)) ||
        (el.contains && el.contains(root)));
      if (inside) {
        if (el) {
          this._fxSegmentIndex(rec, true);
          this._scrollUnmaskEl(el);
          if (!clearedEls.has(el)) {
            clearedEls.add(el);
            this._scrollCacheRemove(el);
            this._fxRunDelete(el);
            this._fxClearFailureByEl(el);
          }
        }
      } else {
        keep.push(rec);
      }
    }
    this._scrollBlocks = keep;
    this._fxTargets = keep;
  };

  Scene.prototype._fxCollectTargets = function (root, scroller, sr, dy, out) {
    if (!root || !root.querySelectorAll) return;
    var sceneSelf = this;
    var topOffset = sr.top + (scroller.clientTop || 0);
    var allEls = [];
    if (root.nodeType === 1 && root !== scroller) allEls.push(root);
    try {
      var descendants = root.querySelectorAll('*');
      for (var di = 0; di < descendants.length; di++) allEls.push(descendants[di]);
    } catch (eAll) {}
    var elementOrder = new Map();
    for (var eo = 0; eo < allEls.length; eo++) {
      if (!elementOrder.has(allEls[eo])) elementOrder.set(allEls[eo], eo);
    }
    var orderSeq = allEls.length + 1;
    var recordsByKey = new Map();
    function ensureRecord(el, role, extra) {
      if (!el || !el.isConnected) return null;
      var entry = sceneSelf._fxKeyEntry(el, role);
      if (recordsByKey.has(entry.key)) return recordsByKey.get(entry.key);
      var er = null;
      try { er = el.getBoundingClientRect(); } catch (eR) { er = null; }
      if (!er || er.width < 0.5 || er.height < 0.5) return null;
      var extraObj = extra || {};
      var rec = {
        id: entry.key,
        key: entry.key,
        nodeId: entry.nodeId,
        el: el,
        role: role,
        kind: role,
        textParts: extraObj.textParts || [],
        textAll: !!extraObj.textAll,
        ascii: !!extraObj.ascii,
        noHeavy: !!extraObj.noHeavy,
        svgShape: !!extraObj.svgShape,
        pad: Number(extraObj.pad) || 0,
        y0: extraObj.y0 != null ? extraObj.y0 : er.top - topOffset + dy,
        y1: extraObj.y1 != null ? extraObj.y1 : er.bottom - topOffset + dy,
        domOrder: elementOrder.has(el) ? elementOrder.get(el) : orderSeq++,
        layerOrder: role === 'fill' ? 0 : role === 'line' ? 1 : role === 'graphic' ? 2 : 3,
        headings: []
      };
      recordsByKey.set(entry.key, rec);
      out.push(rec);
      return rec;
    }
    // 1) Text layers: direct text + merged inline phrasing children; mixed
    // block labels keep own text target (CSS restores unmasked descendants).
    var partsByOwner = new Map();
    indexTextParts(root, scroller, function (part) {
      var owner = part.owner;
      if (!owner) return;
      try {
        if (owner.closest && owner.closest('svg')) return;
        if (owner.closest && owner.closest(FX_PRIVATE)) return;
        var inkAnc = owner.closest && owner.closest('[data-fx-part="ink"]');
        if (inkAnc && scroller.contains(inkAnc) &&
            !(inkAnc.closest && inkAnc.closest(FX_PRIVATE))) owner = inkAnc;
      } catch (eAnc) {}
      var arr = partsByOwner.get(owner);
      if (!arr) { arr = []; partsByOwner.set(owner, arr); }
      arr.push(part);
    });
    var owners = Array.from(partsByOwner.keys());
    var mergedOwners = new Set();
    for (var oi = 0; oi < owners.length; oi++) {
      var owner0 = owners[oi];
      if (!partsByOwner.has(owner0)) continue;
      var childOwners = [];
      for (var oj = 0; oj < owners.length; oj++) {
        var other = owners[oj];
        if (other === owner0 || !partsByOwner.has(other)) continue;
        if (owner0.contains && owner0.contains(other)) childOwners.push(other);
      }
      if (!childOwners.length) continue;
      var allInline = true;
      for (var ci = 0; ci < childOwners.length; ci++) {
        var ch = childOwners[ci];
        try {
          var chPart = ch.getAttribute && ch.getAttribute('data-fx-part');
          if (chPart && chPart !== 'group') { allInline = false; break; }
          var csCh = window.getComputedStyle(ch);
          var disp = csCh ? (csCh.display || '') : '';
          var tag = String(ch.tagName || '').toUpperCase();
          if (!/^inline/.test(disp) &&
              !/^(SPAN|SMALL|B|STRONG|EM|I|SUP|SUB|TIME|CODE|MARK|ABBR|BDO)$/.test(tag)) {
            allInline = false; break;
          }
        } catch (eCh) { allInline = false; break; }
      }
      if (!allInline) continue;
      var targetParts = partsByOwner.get(owner0);
      for (var cj = 0; cj < childOwners.length; cj++) {
        var cp = partsByOwner.get(childOwners[cj]);
        if (cp) {
          for (var ck = 0; ck < cp.length; ck++) targetParts.push(cp[ck]);
        }
        partsByOwner.delete(childOwners[cj]);
      }
      mergedOwners.add(owner0);
    }
    partsByOwner.forEach(function (parts, owner) {
      if (!owner || !owner.isConnected) return;
      try { if (owner.closest && owner.closest(FX_PRIVATE)) return; } catch (ePr) {}
      if (owner.closest && owner.closest('svg')) return;
      if (fxHiddenByAncestor(owner, scroller)) return;
      if (!parts || !parts.length) return;
      var er = null;
      try { er = owner.getBoundingClientRect(); } catch (eR0) { er = null; }
      if (!er || er.width < 0.5 || er.height < 0.5) return;
      var cs = null;
      try { cs = window.getComputedStyle(owner); } catch (eCs) { cs = null; }
      if (cs && (cs.visibility !== 'visible' || Number(cs.opacity) === 0 ||
          cs.display === 'none')) return;
      var y0 = er.top - topOffset + dy, y1 = er.bottom - topOffset + dy;
      for (var pi = 0; pi < parts.length; pi++) {
        if (parts[pi].y0 < y0) y0 = parts[pi].y0;
        if (parts[pi].y1 > y1) y1 = parts[pi].y1;
      }
      var isExplicit = false;
      try { isExplicit = !!(owner.getAttribute && owner.getAttribute('data-fx-part') === 'ink'); } catch (eExp) {}
      var textAll = mergedOwners.has(owner) || (isExplicit && fxElementHasChildText(owner));
      var ascii = false;
      try {
        ascii = !!(owner.closest && owner.closest(
          '.nc-ascii, .nc-ascii-recipe, .nc-ascii-spinner, .nc-ascii-block, neural-ascii'));
      } catch (eAsc) {}
      ensureRecord(owner, 'text', {
        textParts: parts, textAll: textAll, ascii: ascii, noHeavy: ascii,
        y0: y0, y1: y1
      });
    });
    // 2) Visual layers in DOM order: fill -> line -> graphic; one node may own
    // any combination of text/line/fill/graphic without skipping lines.
    for (var ai = 0; ai < allEls.length; ai++) {
      var el = allEls[ai];
      if (!el || el.nodeType !== 1) continue;
      if (el === scroller) continue;
      try { if (el.closest && el.closest(FX_PRIVATE)) continue; } catch (ePr2) {}
      var tagName = String(el.tagName || '').toLowerCase();
      if (tagName === 'svg') {
        // SVG shapes are owned individually (fill/stroke layers); the svg
        // element itself never becomes a filled rectangular plate target.
        continue;
      }
      if (el.ownerSVGElement || (el.closest && el.closest('svg'))) {
        if (!/^(path|rect|circle|ellipse|line|polyline|polygon)$/.test(tagName)) continue;
        try {
          if (el.closest && el.closest('defs,clipPath,mask,pattern,marker,filter,symbol')) continue;
        } catch (eSvgDefs) {}
        if (fxHiddenByAncestor(el, scroller)) continue;
        var svgEl = el.ownerSVGElement || (el.closest && el.closest('svg'));
        if (svgEl && svgEl.closest && svgEl.closest(FX_PRIVATE)) continue;
        var scs = null;
        try { scs = window.getComputedStyle(el); } catch (eSvgCs) { scs = null; }
        if (!scs || scs.display === 'none' || scs.visibility === 'hidden' ||
            Number(scs.opacity) === 0) continue;
        var fillCol = fxSvgColor(scs.fill, scs);
        var strokeCol = fxSvgColor(scs.stroke, scs);
        var isPlate = !!(svgEl && svgEl.matches && svgEl.matches('.nc-geometry') &&
          el.getAttribute && el.getAttribute('data-part') === 'inner');
        var shapeRect = null;
        try { shapeRect = el.getBoundingClientRect(); } catch (eSvgRect) { shapeRect = null; }
        if (!shapeRect || shapeRect.width < 0.1 || shapeRect.height < 0.1) continue;
        if (fillCol && !isPlate) {
          ensureRecord(el, 'fill', { noHeavy: true, svgShape: true, pad: 0 });
        }
        if (strokeCol) {
          var sw = parseFloat(scs.strokeWidth || '1') || 1;
          ensureRecord(el, 'line', { noHeavy: true, svgShape: true,
            pad: Math.max(1, sw * 0.5 + 1) });
        }
        continue;
      }
      if (tagName === 'canvas') {
        var safeCanvas = false;
        try { safeCanvas = !!(el.matches && el.matches(FX_SAFE_CANVAS_SELECTOR)); } catch (eCvSel) {}
        if (!safeCanvas) continue;
        if (fxHiddenByAncestor(el, scroller)) continue;
        var cvr = null;
        try { cvr = el.getBoundingClientRect(); } catch (eCvR) { cvr = null; }
        if (!cvr || cvr.width < 0.5 || cvr.height < 0.5 || !el.width || !el.height) continue;
        ensureRecord(el, 'graphic', { noHeavy: true });
        continue;
      }
      if (el.closest && el.closest('svg')) continue;
      if (fxHiddenByAncestor(el, scroller)) continue;
      var rr = null;
      try { rr = el.getBoundingClientRect(); } catch (eR1) { rr = null; }
      if (!rr || rr.width < 0.5 || rr.height < 0.5) continue;
      var cs = null;
      try { cs = window.getComputedStyle(el); } catch (eCs1) { cs = null; }
      if (!cs || cs.visibility !== 'visible' || Number(cs.opacity) === 0 ||
          cs.display === 'none') continue;
      if (this._fxHasLineGeometry(el, cs) ||
          (el.matches && el.matches('[data-fx-part="line"]'))) {
        ensureRecord(el, 'line');
      }
      if (this._fxShouldFill(el, cs)) {
        ensureRecord(el, 'fill');
      }
    }
    out.sort(function (a, b) {
      return (a.domOrder - b.domOrder) ||
        (a.layerOrder - b.layerOrder) ||
        (a.nodeId - b.nodeId);
    });
    return out;
  };

  Scene.prototype._fxRefreshIndexPositions = function (scroller, sr, dy) {
    // A partial subtree rebuild can change layout height above unrelated
    // blocks; refresh every record's document-space bounds so the spatial
    // index never serves stale positions for subsequent scroll frames.
    if (!scroller || !this._scrollBlocks) return;
    if (!sr) {
      try { sr = scroller.getBoundingClientRect(); } catch (eSrR) { sr = null; }
    }
    if (!sr) return;
    var topOffset = sr.top + (scroller.clientTop || 0);
    var topNow = scroller.scrollTop || 0;
    this._fxIndex = new Map();
    for (var i = 0; i < this._scrollBlocks.length; i++) {
      var rec = this._scrollBlocks[i];
      if (!rec || !rec.el || !rec.el.isConnected) continue;
      var r = fxRecordRect(rec);
      if (!r) continue;
      rec.y0 = r.top - topOffset + topNow;
      rec.y1 = r.bottom - topOffset + topNow;
      this._fxSegmentIndex(rec, false);
    }
    this._scrollBuiltTop = topNow;
  };

  Scene.prototype._buildScrollBlocks = function (partialRoot) {
    var scroller = this.vendor.scrollHost;
    if (!scroller || !scroller.querySelectorAll) return;
    // Collection inspects computed fills/borders/text; our own layer masks hide
    // those styles, so clear them before indexing (next confirmed frame masks
    // the reproduced layers again).
    this._clearScrollMasks();
    if (!this._fxIndex) this._fxIndex = new Map();
    if (!this._fxTargetIds) this._fxTargetIds = new WeakMap();
    if (!this._scrollBlocks) this._scrollBlocks = [];
    var sr = scroller.getBoundingClientRect();
    var dy = scroller.scrollTop || 0;
    if (partialRoot && partialRoot !== scroller && scroller.contains(partialRoot)) {
      this._fxRemoveTargetsIn(partialRoot);
    } else {
      this._scrollBlocks = [];
      this._fxIndex = new Map();
    }
    var fresh = [];
    var partial = !!(partialRoot && partialRoot !== scroller && scroller.contains(partialRoot));
    var root = partial ? partialRoot : scroller;
    this._fxCollectTargets(root, scroller, sr, dy, fresh);
    for (var fi = 0; fi < fresh.length; fi++) {
      this._scrollBlocks.push(fresh[fi]);
      this._fxSegmentIndex(fresh[fi], false);
    }
    if (partial) this._fxRefreshIndexPositions(scroller, sr, dy);
    this._scrollBlocks.sort(function (a, b) {
      return (a.domOrder - b.domOrder) ||
        (a.layerOrder - b.layerOrder) ||
        (a.nodeId - b.nodeId);
    });
    this._fxTargets = this._scrollBlocks;
    this._scrollSensitiveNodes = [];
    try {
      var snodes = scroller.querySelectorAll(SCROLL_HOLE_SELECTOR);
      for (var si2 = 0; si2 < snodes.length; si2++) {
        this._scrollSensitiveNodes.push(snodes[si2]);
      }
    } catch (eSn) {}
    var hs = [];
    try { hs = scroller.querySelectorAll(SCROLL_HEADING_SELECTOR); } catch (e1) { hs = []; }
    this._scrollHeadings = [];
    for (var j = 0; j < hs.length; j++) {
      var h = hs[j];
      try { if (h.closest && h.closest(FX_PRIVATE)) continue; } catch (e2) {}
      var hr = h.getBoundingClientRect();
      if (hr.width < 12 || hr.height < 8) continue;
      this._scrollHeadings.push({ el: h });
    }
    this._scrollBuiltTop = dy;
    this._scrollBuiltAt = nowMs();
    this._scrollBlocksDirty = false;
    this._scrollSourceDirty = true;
    this._bumpLayoutRevision();
  };

  Scene.prototype._fxReindexSubtree = function (root) {
    if (!root || !this.vendor.scrollHost) return;
    var scroller = this.vendor.scrollHost;
    var targetRoot = (root.nodeType === 3) ? root.parentElement : root;
    if (!targetRoot || !scroller.contains(targetRoot)) return;
    this._buildScrollBlocks(targetRoot);
  };

  Scene.prototype._ensureScrollBlocksForViewport = function () {
    var scroller = this.vendor.scrollHost;
    if (!scroller) return false;
    if (!this._scrollBlocksDirty && (this._scrollBlocks || []).length) return false;
    if (!this._scrollBlocksDirty && this._scrollBuiltAt) return false;
    this._scrollStyleCache = new WeakMap();
    this._buildScrollBlocks();
    this._scrollSourceDirty = true;
    this._scheduleScrollPrewarm(30);
    return true;
  };

  Scene.prototype._scrollCandidateBlocksForPrewarm = function () {
    var scroller = this.vendor.scrollHost;
    if (!scroller) return [];
    var sr = scroller.getBoundingClientRect();
    var ch = Math.max(1, scroller.clientHeight || sr.height || 1);
    var z = this._fxFrame && this._fxFrame.z ? this._fxFrame.z : scrollZones(ch);
    var zr = fxCoreZoneRects({ left: sr.left, top: sr.top, width: sr.width || ch }, z);
    var dir = this._fxScrollDir || 0;
    var out = [];
    var list = this._scrollBlocks || [];
    for (var i = 0; i < list.length; i++) {
      var rec = list[i];
      var el = rec.el;
      if (!el || !el.isConnected || rec.noHeavy) continue;
      if (this._scrollCache && this._scrollCache.has(rec.key)) continue;
      if (this._scrollSnapshotEls && this._scrollSnapshotEls.has(rec.key)) continue;
      var r = fxRecordRect(rec);
      if (!r) continue;
      if (r.bottom < sr.top - ch * 1.7 || r.top > sr.bottom + ch * 1.7) continue;
      var topZone = zr.top, bottomZone = zr.bottom;
      var inTop = r.bottom > topZone.top && r.top < topZone.bottom;
      var inBottom = r.bottom > bottomZone.top && r.top < bottomZone.bottom;
      var inZone = inTop || inBottom;
      var dTop = r.bottom <= topZone.top ? topZone.top - r.bottom
        : (r.top >= topZone.bottom ? r.top - topZone.bottom : 0);
      var dBottom = r.bottom <= bottomZone.top ? bottomZone.top - r.bottom
        : (r.top >= bottomZone.bottom ? r.top - bottomZone.bottom : 0);
      var dist = Math.min(dTop, dBottom);
      var directional = 0;
      if (!inZone) {
        var below = r.top >= bottomZone.bottom;
        if (dir > 0 && below) directional = 0;
        else if (dir < 0 && !below) directional = 0;
        else directional = ch * 0.5;
      }
      if (this._scrollSnapshotFailed && this._scrollSnapshotFailed.has(rec.key) &&
          !this._fxFailureReady(rec)) directional += ch * 0.25;
      out.push({ rec: rec, score: (inZone ? 0 : 1) * 1e9 +
        directional * 4 + dist, dist: dist, inZone: inZone });
    }
    out.sort(function (a, b) {
      return (a.score - b.score) ||
        (String(a.rec.key) < String(b.rec.key) ? -1 : String(a.rec.key) > String(b.rec.key) ? 1 : 0);
    });
    return out.map(function (x) { return x.rec; });
  };

  Scene.prototype._cancelScrollPrewarm = function () {
    if (this._scrollCaptureTimer) {
      clearTimeout(this._scrollCaptureTimer);
      this._scrollCaptureTimer = 0;
    }
    if (this._scrollIdleHandle) {
      try {
        if (typeof window !== 'undefined'
            && typeof window.cancelIdleCallback === 'function') {
          window.cancelIdleCallback(this._scrollIdleHandle);
        } else if (typeof cancelIdleCallback === 'function') {
          cancelIdleCallback(this._scrollIdleHandle);
        }
      } catch (eIdle) {}
      this._scrollIdleHandle = 0;
    }
  };

  var FX_PREWARM_BURST = 4;
  var FX_PREWARM_QUIET_MS = 1200;
  Scene.prototype._scheduleScrollPrewarm = function (delay) {
    var self = this;
    var keepBurst = this._scrollPrewarmKeepBurst === true;
    this._scrollPrewarmKeepBurst = false;
    if (!keepBurst) this._scrollPrewarmBurst = 0;
    this._cancelScrollPrewarm();
    this._scrollCaptureTimer = setTimeout(function () {
      self._scrollCaptureTimer = 0;
      if (self._scrollSettling !== true) return;
      var lastIn = self._scrollLastInputAt || 0;
      if (lastIn && (nowMs() - lastIn) < FX_PREWARM_QUIET_MS) {
        self._scrollPrewarmKeepBurst = true;
        self._scheduleScrollPrewarm(Math.max(40, FX_PREWARM_QUIET_MS - (nowMs() - lastIn)));
        return;
      }
      if (typeof window !== 'undefined'
          && typeof window.requestIdleCallback === 'function') {
        self._scrollIdleHandle = window.requestIdleCallback(function () {
          self._scrollIdleHandle = 0;
          if (!self.vendor.scrollHost || self._scrollSettling !== true) return;
          var lastIn2 = self._scrollLastInputAt || 0;
          if (lastIn2 && (nowMs() - lastIn2) < FX_PREWARM_QUIET_MS) return;
          self._prewarmScrollNext();
        }, { timeout: 220 });
        return;
      }
      self._prewarmScrollNext();
    }, delay == null ? 60 : delay);
  };

  Scene.prototype._fxRunGet = function (el, role) {
    if (!this._fxRuns || !el) return null;
    var map = this._fxRuns.get(el);
    if (!map) return null;
    if (role) return map[role] || null;
    return map.__single || null;
  };

  Scene.prototype._fxReleaseCanvas = function (cv) {
    if (!cv) return;
    try { cv.width = 0; cv.height = 0; } catch (e) {}
  };

  Scene.prototype._fxRunDelete = function (el, role) {
    if (!el) return false;
    var lru = this._fxRunLru;
    var keys = [];
    var entry = this._fxKeys && this._fxKeys.get(el);
    if (role) {
      if (entry && entry[role]) keys.push(entry[role].key);
      if (lru) lru.forEach(function (e, k) {
        if (e && e.el === el && e.role === role && keys.indexOf(k) < 0) keys.push(k);
      });
    } else {
      if (entry) {
        for (var r in entry) {
          if (Object.prototype.hasOwnProperty.call(entry, r) && entry[r] && entry[r].key) keys.push(entry[r].key);
        }
      }
      if (lru) lru.forEach(function (e, k) {
        if (e && e.el === el && keys.indexOf(k) < 0) keys.push(k);
      });
    }
    var removed = false;
    var map = this._fxRuns && this._fxRuns.get(el);
    for (var i = 0; i < keys.length; i++) {
      var key = keys[i];
      var item = lru && lru.get(key);
      if (item && item.snap) {
        var snap = item.snap;
        if (snap.width && snap.height) {
          this._fxRunPixels = Math.max(0, (this._fxRunPixels || 0) - snap.width * snap.height);
        }
        this._fxReleaseCanvas(snap);
        lru.delete(key);
        removed = true;
      }
      if (map) {
        if (role && map[role]) { delete map[role]; removed = true; }
        else if (!role) {
          for (var mr in map) { if (Object.prototype.hasOwnProperty.call(map, mr)) { delete map[mr]; removed = true; } }
        }
      }
    }
    if (removed && map) {
      var left = 0;
      for (var lr in map) if (Object.prototype.hasOwnProperty.call(map, lr)) left++;
      if (!left && this._fxRuns && this._fxRuns.delete) {
        try { this._fxRuns.delete(el); } catch (e) {}
      }
    }
    return removed;
  };

  Scene.prototype._fxClearRuns = function () {
    if (this._fxRunLru) {
      var self = this;
      this._fxRunLru.forEach(function (item) {
        self._fxReleaseCanvas(item && item.snap);
      });
      this._fxRunLru.clear();
    }
    this._fxRuns = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._fxRunPixels = 0;
  };

  Scene.prototype._fxTrimRuns = function (needPixels) {
    var need = Math.max(0, Number(needPixels) || 0);
    if (!need || !this._fxRunLru || !this._fxRunLru.size) return 0;
    var scroller = this.vendor && this.vendor.scrollHost;
    var sr = null;
    try { sr = scroller && scroller.getBoundingClientRect ? scroller.getBoundingClientRect() : null; } catch (eSrT) { sr = null; }
    var z = (sr && sr.height) ? scrollZones(sr.height) : null;
    var keys = Array.from(this._fxRunLru.keys());
    var removedPix = 0;
    function active(item) {
      if (!sr || !z || !item || !item.el || !item.el.isConnected) return false;
      var r = null;
      try { r = item.el.getBoundingClientRect(); } catch (eRT) { r = null; }
      return !!(r && touchesZone(r, sr.top, z));
    }
    // First evict out-of-zone fast rasters, then oldest active ones: fast
    // capture is cheap while heavy snapshots are expensive and must survive.
    for (var pass = 0; pass < 2 && removedPix < need; pass++) {
      for (var i = 0; i < keys.length && removedPix < need; i++) {
        var k = keys[i];
        var item = this._fxRunLru && this._fxRunLru.get(k);
        if (!item || !item.el || !item.role) continue;
        if (pass === 0 && active(item)) continue;
        var snap = item.snap;
        var pix = (snap && snap.width && snap.height) ? snap.width * snap.height : 0;
        this._fxRunDelete(item.el, item.role);
        removedPix += pix;
      }
    }
    return removedPix;
  };

  Scene.prototype._fxRunStore = function (el, role, snap, key) {
    if (!el || !role || !snap || !snap.width || !snap.height) return false;
    if (!this._fxRuns) this._fxRuns = new WeakMap();
    if (!this._fxRunLru) this._fxRunLru = new Map();
    key = key || this._fxKeyEntry(el, role).key;
    var pix = snap.width * snap.height;
    if (!isFinite(pix) || pix <= 0 || pix > FX_CACHE_PIXELS) return false;
    if (this._fxRunLru.has(key)) this._fxRunDelete(el, role);
    var total = (this._scrollCachePixels || 0) + (this._fxRunPixels || 0);
    if (total + pix > FX_CACHE_PIXELS) {
      this._fxTrimRuns(total + pix - FX_CACHE_PIXELS);
      total = (this._scrollCachePixels || 0) + (this._fxRunPixels || 0);
    }
    if (total + pix > FX_CACHE_PIXELS) {
      // Fast rasters are required for visible layer masks on every frame;
      // reclaim out-of-band/oldest heavy DOM snapshots instead of failing.
      var info = this._scrollCacheLayout();
      var pool = [];
      for (var hi = 0; hi < info.entries.length; hi++) {
        var he = info.entries[hi];
        if (!he.inBand && this._scrollCache.has(he.key)) pool.push(he);
      }
      pool.sort(function (a, b) { return (b.dist - a.dist) || (a.order - b.order); });
      for (var pi = 0; pi < pool.length && total + pix > FX_CACHE_PIXELS; pi++) {
        var pentry = pool[pi];
        var sp = this._scrollCache.get(pentry.key);
        this._scrollCacheRemove(pentry.el, pentry.role);
        this._fxReleaseCanvas(sp);
        total = (this._scrollCachePixels || 0) + (this._fxRunPixels || 0);
      }
    }
    if (total + pix > FX_CACHE_PIXELS) return false;
    var map = this._fxRuns.get(el);
    if (!map) { map = {}; this._fxRuns.set(el, map); }
    map[role] = snap;
    this._fxRunLru.set(key, { el: el, role: role, snap: snap, key: key });
    this._fxRunPixels = (this._fxRunPixels || 0) + pix;
    return true;
  };

  Scene.prototype._scrollCacheRemove = function (el, role) {
    if (!el || !this._scrollCache) return false;
    var removed = false;
    var keys = [];
    var entry = this._fxKeys && this._fxKeys.get(el);
    if (role) {
      if (entry && entry[role]) keys.push(entry[role].key);
    } else if (entry) {
      for (var r in entry) {
        if (Object.prototype.hasOwnProperty.call(entry, r) && entry[r] && entry[r].key) keys.push(entry[r].key);
      }
    }
    if (!keys.length) {
      this._scrollCache.forEach(function (snap, k) {
        if (snap && snap.__ncEl === el) keys.push(k);
      });
    }
    for (var i = 0; i < keys.length; i++) {
      var key = keys[i];
      if (this._scrollCache.has(key)) {
        var snap = this._scrollCache.get(key);
        this._scrollCache.delete(key);
        if (snap && snap.width && snap.height) {
          this._scrollCachePixels = Math.max(0, (this._scrollCachePixels || 0) -
            snap.width * snap.height);
        }
        removed = true;
        this._scrollSourceDirty = true;
      }
      if (this._scrollSnapshotEls && this._scrollSnapshotEls.delete) {
        this._scrollSnapshotEls.delete(key);
      }
      if (this._scrollSnapshotFailed && this._scrollSnapshotFailed.delete) {
        this._scrollSnapshotFailed.delete(key);
      }
      if (this._fxFailures && this._fxFailures.delete) this._fxFailures.delete(key);
    }
    return removed;
  };

  Scene.prototype._fxClearFailureByEl = function (el) {
    if (!el) return;
    var entry = this._fxKeys && this._fxKeys.get(el);
    if (entry) {
      for (var r in entry) {
        if (!Object.prototype.hasOwnProperty.call(entry, r) || !entry[r]) continue;
        var key = entry[r].key;
        if (this._scrollSnapshotFailed && this._scrollSnapshotFailed.delete) {
          this._scrollSnapshotFailed.delete(key);
        }
        if (this._fxFailures && this._fxFailures.delete) this._fxFailures.delete(key);
      }
    }
  };

  Scene.prototype._scrollCacheLayout = function () {
    var scroller = this.vendor.scrollHost;
    var sr = null;
    try {
      if (scroller && typeof scroller.getBoundingClientRect === 'function') {
        sr = scroller.getBoundingClientRect();
      }
    } catch (eSr0) { sr = null; }
    var ch = Math.max(1, (scroller && scroller.clientHeight) || this.cssH || 1);
    var margin = ch * 1.8;
    var z = (sr && sr.height) ? scrollZones(Math.max(1, sr.height)) : scrollZones(ch);
    var zr = sr ? fxCoreZoneRects({ left: sr.left, top: sr.top,
      width: sr.width || ch }, z) : null;
    var entries = [];
    var order = 0;
    if (this._scrollCache) {
      this._scrollCache.forEach(function (snap, key) {
        var el = snap && snap.__ncEl;
        var role = snap && snap.__ncRole;
        var r = null;
        try { r = el && el.isConnected ? el.getBoundingClientRect() : null; } catch (e) { r = null; }
        var far = !sr || !r || r.bottom < sr.top - margin || r.top > sr.bottom + margin;
        var dz = r ? fxDistanceToZones(r, zr) : { inZone: false, dist: 1e9 };
        entries.push({ key: key, el: el, role: role, snap: snap, r: r, far: far,
          inBand: dz.inZone, dist: dz.dist, order: order++ });
      });
    }
    return { entries: entries, sr: sr, band: zr, zones: z, margin: margin };
  };

  Scene.prototype._evictScrollCache = function (extraPixels) {
    if (!this._scrollCache || !this._scrollCache.size) return 0;
    var extra = Math.max(0, Number(extraPixels) || 0);
    var info = this._scrollCacheLayout();
    var removed = 0;
    for (var i = 0; i < info.entries.length; i++) {
      var fe = info.entries[i];
      if (fe.far && this._scrollCache.has(fe.key)) {
        this._scrollCacheRemove(fe.el, fe.role);
        this._fxReleaseCanvas(fe.snap);
        fe.gone = true;
        removed++;
      }
    }
    while (this._scrollCache.size > 14 ||
           ((this._scrollCachePixels || 0) + (this._fxRunPixels || 0)) > FX_CACHE_PIXELS ||
           (extra > 0 && ((this._scrollCachePixels || 0) +
             (this._fxRunPixels || 0)) + extra > FX_CACHE_PIXELS)) {
      var pool = [];
      for (var j = 0; j < info.entries.length; j++) {
        var e = info.entries[j];
        if (!e.gone && !e.inBand && this._scrollCache.has(e.key)) pool.push(e);
      }
      if (!pool.length) break;
      pool.sort(function (a, b) {
        return (b.dist - a.dist) || (a.order - b.order);
      });
      var victim = pool[0];
      this._scrollCacheRemove(victim.el, victim.role);
      this._fxReleaseCanvas(victim.snap);
      victim.gone = true;
      removed++;
    }
    return removed;
  };

  Scene.prototype._scrollCacheStore = function (rec, snap) {
    if (!rec || !snap || !snap.width || !snap.height) return false;
    var el = rec.el;
    var role = rec.role;
    var key = rec.key;
    if (!el || !role || !key) return false;
    var pix = snap.width * snap.height;
    if (!isFinite(pix) || pix <= 0 || pix > FX_CACHE_PIXELS) return false;
    var existing = this._scrollCache.get(key) || null;
    var existingSnap = !!(existing && this._scrollSnapshotEls && this._scrollSnapshotEls.has(key));
    var existingFailed = !!(existing && this._scrollSnapshotFailed && this._scrollSnapshotFailed.has(key));
    var existingPix = (existing && existing.width && existing.height)
      ? existing.width * existing.height : 0;
    var preInfo = this._scrollCacheLayout();
    var cdist = 1e9;
    if (preInfo.band) {
      try {
        var cr = fxRecordRect(rec);
        cdist = fxDistanceToZones(cr, preInfo.band).dist;
      } catch (eCdist) { cdist = 1e9; }
    }
    var evictable = [];
    var farCount = 0, farPix = 0;
    var curSize = this._scrollCache.size - (existing ? 1 : 0);
    var combinedPix = Math.max(0, ((this._scrollCachePixels || 0) +
      (this._fxRunPixels || 0)) - existingPix);
    if (combinedPix + pix > FX_CACHE_PIXELS) {
      this._fxTrimRuns(combinedPix + pix - FX_CACHE_PIXELS);
      combinedPix = Math.max(0, ((this._scrollCachePixels || 0) +
        (this._fxRunPixels || 0)) - existingPix);
    }
    for (var pi = 0; pi < preInfo.entries.length; pi++) {
      var pe = preInfo.entries[pi];
      if (pe.key === key || !this._scrollCache.has(pe.key)) continue;
      var psnap = this._scrollCache.get(pe.key);
      var ppix = (psnap && psnap.width && psnap.height) ? psnap.width * psnap.height : 0;
      if (pe.far) { farCount++; farPix += ppix; }
      else if (!pe.inBand) evictable.push({ key: pe.key, el: pe.el, role: pe.role, dist: pe.dist, order: pe.order });
    }
    var overAfterFar = (curSize - farCount + 1 > 14) ||
      (combinedPix - farPix + pix > FX_CACHE_PIXELS);
    if (overAfterFar) {
      evictable.sort(function (a, b) {
        return (b.dist - a.dist) || (a.order - b.order);
      });
      if (!evictable.length || (cdist > 0 && cdist > evictable[0].dist)) {
        return false;
      }
    }
    if (existing) this._scrollCacheRemove(el, role);
    this._evictScrollCache(pix);
    var afterTotal = (this._scrollCachePixels || 0) + (this._fxRunPixels || 0);
    if (this._scrollCache.size >= 14 || afterTotal + pix > FX_CACHE_PIXELS) {
      if (existing) {
        this._scrollCache.set(key, existing);
        this._scrollCachePixels = (this._scrollCachePixels || 0) + existingPix;
        if (existingSnap && this._scrollSnapshotEls) this._scrollSnapshotEls.add(key);
        if (existingFailed && this._scrollSnapshotFailed) this._scrollSnapshotFailed.add(key);
        this._scrollSourceDirty = true;
      }
      return false;
    }
    if (existing) this._fxReleaseCanvas(existing);
    snap.__ncEl = el;
    snap.__ncRole = role;
    snap.__ncKey = key;
    this._scrollCache.set(key, snap);
    this._scrollCachePixels = (this._scrollCachePixels || 0) + pix;
    this._scrollSourceDirty = true;
    return true;
  };

  function fxRoundRectPath(ctx, x, y, w, h, r) {
    r = Math.max(0, Math.min(Number(r) || 0, Math.min(w, h) * 0.5));
    if (!r || typeof ctx.arcTo !== 'function') {
      ctx.beginPath();
      ctx.rect(x, y, w, h);
      return;
    }
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.arcTo(x + w, y, x + w, y + r, r);
    ctx.lineTo(x + w, y + h - r);
    ctx.arcTo(x + w, y + h, x + w - r, y + h, r);
    ctx.lineTo(x + r, y + h);
    ctx.arcTo(x, y + h, x, y + h - r, r);
    ctx.lineTo(x, y + r);
    ctx.arcTo(x, y, x + r, y, r);
    ctx.closePath();
  }
  function fxColorAlpha(c) {
    if (!c || c === 'transparent' || c === 'none') return 0;
    var m = /^rgba?\(([^)]+)\)$/.exec(c);
    if (m) {
      var parts = m[1].split(/[\s,\/]+/).filter(Boolean);
      if (parts.length >= 4) {
        var a = parts[3];
        if (a.slice(-1) === '%') return parseFloat(a) / 100;
        return parseFloat(a);
      }
      return 1;
    }
    if (/^color\(/.test(c)) return 1;
    return 1;
  }
  function fxVisibleColor(c) { return fxColorAlpha(c) > 0; }
  function fxSplitTop(str, sep) {
    var out = [], cur = '', depth = 0;
    for (var i = 0; i < str.length; i++) {
      var ch = str.charAt(i);
      if (ch === '(') depth++;
      else if (ch === ')') depth = Math.max(0, depth - 1);
      if (ch === sep && depth === 0) { out.push(cur.trim()); cur = ''; }
      else cur += ch;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
  }
  function fxParseGradientLayer(css) {
    var m = /^(repeating-)?linear-gradient\((.*)\)$/.exec(css.trim());
    if (!m) return null;
    var repeating = !!m[1];
    var tokens = fxSplitTop(m[2], ',');
    if (!tokens.length) return null;
    var dir = { x: 0, y: 1 };
    var startIdx = 0;
    var first = tokens[0].toLowerCase();
    if (/deg$/.test(first)) {
      var deg = parseFloat(first) || 0;
      var rad = deg * Math.PI / 180;
      dir = { x: Math.sin(rad), y: -Math.cos(rad) };
      startIdx = 1;
    } else if (/^to\s+/.test(first)) {
      var sides = first.replace(/^to\s+/, '').split(/\s+/);
      var dx = 0, dy = 0;
      if (sides.indexOf('right') >= 0) dx = 1;
      if (sides.indexOf('left') >= 0) dx = -1;
      if (sides.indexOf('bottom') >= 0) dy = 1;
      if (sides.indexOf('top') >= 0) dy = -1;
      var lenD = Math.sqrt(dx * dx + dy * dy) || 1;
      dir = { x: dx / lenD, y: dy / lenD };
      startIdx = 1;
    }
    var stops = [];
    for (var i = startIdx; i < tokens.length; i++) {
      var tok = tokens[i];
      var cm = /^(rgba?\([^)]*\)|#[0-9a-fA-F]{3,8}|[a-zA-Z]+)/.exec(tok);
      if (!cm) continue;
      var color = cm[1];
      var rest = tok.slice(cm[0].length).trim();
      var pos = null;
      var unit = null;
      if (rest) {
        var pm = /^([+-]?[\d.]+)(%|px)$/.exec(rest);
        if (pm) {
          pos = parseFloat(pm[1]);
          unit = pm[2];
        }
      }
      stops.push({ color: color, pos: pos, unit: unit });
    }
    if (!stops.length) return null;
    return { repeating: repeating, dir: dir, stops: stops };
  }
  function fxParseRadialGradient(css) {
    var m = /^(repeating-)?radial-gradient\((.*)\)$/.exec(css.trim());
    if (!m) return null;
    var tokens = fxSplitTop(m[2], ',');
    if (!tokens.length) return null;
    var prelude = null, startIdx = 0;
    var first = tokens[0].trim();
    if (!/^(rgba?\(|#|transparent\b|white\b|black\b)/i.test(first)) {
      prelude = first;
      startIdx = 1;
    }
    var cx = 0.5, cy = 0.5;
    var rx = 0.5, ry = 0.5;
    var hasShape = false, hasSize = false;
    if (prelude) {
      var atIdx = prelude.toLowerCase().indexOf(' at ');
      var shapePart = prelude, posPart = '';
      if (atIdx >= 0) {
        shapePart = prelude.slice(0, atIdx).trim();
        posPart = prelude.slice(atIdx + 4).trim();
      }
      if (posPart) {
        var pp = posPart.split(/\s+/);
        var parsePos = function (v, base) {
          if (!v) return 0.5;
          if (/%$/.test(v)) return (parseFloat(v) || 0) / 100;
          if (/px$/.test(v)) return (parseFloat(v) || 0) / Math.max(1, base);
          if (v === 'left' || v === 'top') return 0;
          if (v === 'right' || v === 'bottom') return 1;
          return (parseFloat(v) || 0) / Math.max(1, base);
        };
        cx = parsePos(pp[0], 1);
        cy = parsePos(pp[1], 1);
      }
      var sp = shapePart.toLowerCase();
      var sized = /(?:^|\s)([\d.]+)(%|px)(?:\s+([\d.]+)(%|px))?/.exec(sp);
      if (sized) {
        hasSize = true;
        var parseRadius = function (num, unit) {
          if (unit === 'px') return { px: parseFloat(num) || 0 };
          return { pct: (parseFloat(num) || 0) / 100 };
        };
        var r1 = parseRadius(sized[1], sized[2]);
        var r2 = sized[3] ? parseRadius(sized[3], sized[4]) : null;
        if (sp.indexOf('circle') >= 0 && r1.pct != null) {
          rx = r1.pct; ry = r1.pct;
        } else {
          rx = r1.pct != null ? r1.pct : null; ry = r2 && r2.pct != null ? r2.pct : rx;
          if (r1.px != null) {
            // Resolved against element size below via _px markers.
            rx = null; ry = null;
            var pxR = r1.px, pxR2 = r2 && r2.px != null ? r2.px : r1.px;
            return { kind: 'radial', cx: cx, cy: cy,
              pxX: pxR, pxY: pxR2, stops: parseRadialStops(tokens, startIdx) };
          }
        }
      } else {
        if (sp.indexOf('circle') >= 0) hasShape = true;
        if (sp.indexOf('ellipse') >= 0) hasShape = true;
        if (sp.indexOf('closest-side') >= 0) { rx = Math.min(cx, 1 - cx) || 0.5; ry = Math.min(cy, 1 - cy) || 0.5; }
        else if (sp.indexOf('farthest-side') >= 0) { rx = Math.max(cx, 1 - cx) || 0.5; ry = Math.max(cy, 1 - cy) || 0.5; }
      }
    }
    return { kind: 'radial', cx: cx, cy: cy,
      rx: rx == null ? 0.5 : rx, ry: ry == null ? 0.5 : ry,
      stops: parseRadialStops(tokens, startIdx) };
  }
  function parseRadialStops(tokens, startIdx) {
    var stops = [];
    for (var i = startIdx; i < tokens.length; i++) {
      var tok = tokens[i].trim();
      if (!tok) continue;
      var cm = /^(rgba?\([^)]*\)|#[0-9a-fA-F]{3,8}|[a-zA-Z]+)/.exec(tok);
      if (!cm) continue;
      var color = cm[1];
      var rest = tok.slice(cm[0].length).trim();
      var pos = null, unit = null;
      if (rest) {
        var pm = /^([+-]?[\d.]+)(%|px)$/.exec(rest);
        if (pm) { pos = parseFloat(pm[1]); unit = pm[2]; }
      }
      stops.push({ color: color, pos: pos, unit: unit });
    }
    if (!stops.length) return null;
    return stops;
  }
  function fxDrawRadialGradient(ctx, er, layer) {
    var stops = layer.stops;
    if (!stops || !stops.length) return false;
    var w = Math.max(1, er.width), h = Math.max(1, er.height);
    var cx = layer.cx * w, cy = layer.cy * h;
    var rx = layer.pxX != null ? layer.pxX : (layer.rx || 0.5) * w;
    var ry = layer.pxY != null ? layer.pxY : (layer.ry || 0.5) * h;
    if (!(rx > 0) || !(ry > 0)) { rx = w * 0.5; ry = h * 0.5; }
    var unit = Math.max(1, Math.min(rx, ry));
    var stopsNorm = stops.map(function (st) {
      var p = st.pos;
      if (p == null) p = 0;
      else if (st.unit === '%') p = p / 100;
      else if (st.unit === 'px') p = p / unit;
      return { color: st.color, pos: Math.max(0, Math.min(1, p)) };
    });
    for (var i = 0; i < stopsNorm.length; i++) {
      if (stopsNorm[i].pos == null) {
        if (i === 0) stopsNorm[i].pos = 0;
        else if (i === stopsNorm.length - 1) stopsNorm[i].pos = 1;
      }
    }
    var last = 0;
    for (var j = 0; j < stopsNorm.length; j++) {
      if (stopsNorm[j].pos < last) stopsNorm[j].pos = last;
      last = stopsNorm[j].pos;
    }
    try {
      ctx.save();
      ctx.translate(cx, cy);
      ctx.scale(rx, ry);
      var grad = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
      for (var k = 0; k < stopsNorm.length; k++) {
        try { grad.addColorStop(stopsNorm[k].pos, stopsNorm[k].color); } catch (eSt) {}
      }
      ctx.fillStyle = grad;
      ctx.fillRect(-1, -1, 2, 2);
      ctx.restore();
      return true;
    } catch (eRad) { try { ctx.restore(); } catch (eR2) {} return false; }
  }
  function fxDrawBackgroundImage(ctx, er, cs) {
    var bi = cs && cs.backgroundImage;
    if (!bi || bi === 'none' || bi === 'initial') return false;
    var layers = fxSplitTop(bi, ',');
    var drew = false;
    for (var li = layers.length - 1; li >= 0; li--) {
      var layer = fxParseGradientLayer(layers[li]);
      if (!layer) {
        var radial = fxParseRadialGradient(layers[li]);
        if (radial && fxDrawRadialGradient(ctx, er, radial)) drew = true;
        continue;
      }
      var w = er.width, h = er.height;
      var dir = layer.dir;
      var cx = w / 2, cy = h / 2;
      var len = Math.abs(w * dir.x) + Math.abs(h * dir.y);
      if (!(len > 0)) continue;
      var p0x = cx - dir.x * len / 2, p0y = cy - dir.y * len / 2;
      var p1x = cx + dir.x * len / 2, p1y = cy + dir.y * len / 2;
      var grad = ctx.createLinearGradient(p0x, p0y, p1x, p1y);
      var stops = layer.stops;
      for (var si = 0; si < stops.length; si++) {
        var st = stops[si];
        if (st.pos != null) {
          if (st.unit === 'px') st.pos = st.pos / len;
          else if (st.unit === '%') st.pos = st.pos / 100;
        }
        if (st.pos == null) {
          if (si === 0) st.pos = 0;
          else if (si === stops.length - 1) st.pos = 1;
        }
      }
      var last = 0;
      for (var sj = 0; sj < stops.length; sj++) {
        if (stops[sj].pos != null) {
          if (stops[sj].pos < last) stops[sj].pos = last;
          last = stops[sj].pos;
        }
      }
      var unresolved = [];
      for (var sk = 0; sk < stops.length; sk++) if (stops[sk].pos == null) unresolved.push(sk);
      for (var ui = 0; ui < unresolved.length; ui++) {
        var idx = unresolved[ui];
        var prev = idx - 1; while (prev >= 0 && stops[prev].pos == null) prev--;
        var next = idx + 1; while (next < stops.length && stops[next].pos == null) next++;
        var a = prev >= 0 ? stops[prev].pos : 0;
        var b = next < stops.length ? stops[next].pos : 1;
        stops[idx].pos = a + (b - a) * ((idx - prev) / (next - prev));
      }
      if (layer.repeating && stops.length >= 2) {
        var pFirst = stops[0].pos, pLast = stops[stops.length - 1].pos;
        var period = pLast - pFirst;
        if (period > 0.0001) {
          for (var rep = -1; rep <= Math.ceil(1 / period) + 1; rep++) {
            for (var rs = 0; rs < stops.length; rs++) {
              var tpos = stops[rs].pos - period + rep * period;
              if (tpos >= -0.001 && tpos <= 1.001) {
                try { grad.addColorStop(Math.max(0, Math.min(1, tpos)), stops[rs].color); } catch (eGs) {}
              }
            }
          }
        } else {
          for (var s2 = 0; s2 < stops.length; s2++) {
            try { grad.addColorStop(stops[s2].pos, stops[s2].color); } catch (eGs2) {}
          }
        }
      } else {
        for (var s3 = 0; s3 < stops.length; s3++) {
          try { grad.addColorStop(stops[s3].pos, stops[s3].color); } catch (eGs3) {}
        }
      }
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);
      drew = true;
    }
    return drew;
  }
  function fxParseBoxShadows(cs) {
    var bs = cs && cs.boxShadow;
    if (!bs || bs === 'none') return [];
    var parts = fxSplitTop(bs, ',');
    var out = [];
    for (var i = 0; i < parts.length; i++) {
      var s = parts[i].trim();
      var inset = /\binset\b/.test(s);
      s = s.replace(/\binset\b/g, '').trim();
      var color = 'rgb(0, 0, 0)';
      var cm = /(rgba?\([^)]*\)|#[0-9a-fA-F]{3,8}|[a-zA-Z]+)/.exec(s);
      if (cm) { color = cm[1]; s = s.replace(cm[0], ' ').trim(); }
      var nums = s.split(/\s+/).map(function (x) { return parseFloat(x) || 0; });
      if (nums.length < 2) continue;
      out.push({ inset: inset, color: color, x: nums[0], y: nums[1],
        blur: nums[2] || 0, spread: nums[3] || 0, w: nums[3] || 0, h: nums[3] || 0 });
    }
    return out;
  }
  function fxDrawInsetShadows(ctx, er, cs) {
    var shadows = fxParseBoxShadows(cs);
    if (!shadows.length) return false;
    var drew = false;
    var radius = parseFloat(cs.borderTopLeftRadius || '0') || 0;
    for (var i = 0; i < shadows.length; i++) {
      var sh = shadows[i];
      if (!sh.inset || !fxVisibleColor(sh.color)) continue;
      var spread = sh.spread;
      if (spread > 0 && sh.blur <= 0.5) {
        ctx.save();
        ctx.strokeStyle = sh.color;
        ctx.lineWidth = spread;
        fxRoundRectPath(ctx, spread * 0.5, spread * 0.5,
          Math.max(0, er.width - spread), Math.max(0, er.height - spread),
          Math.max(0, radius - spread * 0.5));
        ctx.stroke();
        ctx.restore();
        drew = true;
      } else if (spread > 0) {
        ctx.save();
        ctx.globalAlpha *= 0.55;
        ctx.strokeStyle = sh.color;
        ctx.lineWidth = Math.max(1, spread);
        fxRoundRectPath(ctx, spread * 0.5, spread * 0.5,
          Math.max(0, er.width - spread), Math.max(0, er.height - spread),
          Math.max(0, radius - spread * 0.5));
        ctx.stroke();
        ctx.restore();
        drew = true;
      }
    }
    return drew;
  }
  function fxCssRadiusPx(cs, er) {
    var raw = String((cs && cs.borderTopLeftRadius) || '0').trim();
    if (/%$/.test(raw)) {
      return Math.min(er.width, er.height) * (parseFloat(raw) || 0) / 100;
    }
    var n = parseFloat(raw);
    if (!isFinite(n) || n <= 0) return 0;
    return Math.min(n, Math.min(er.width, er.height) * 0.5);
  }
  function fxCssLenPx(val, base) {
    if (val == null || val === 'auto') return null;
    var s = String(val).trim();
    if (/%$/.test(s)) return (parseFloat(s) || 0) / 100 * base;
    if (/px$/.test(s)) return parseFloat(s) || 0;
    var n = parseFloat(s);
    return isFinite(n) ? n : null;
  }
  function fxDrawPseudoShapes(ctx, el, er, cs) {
    var drew = false;
    var pseudos = ['::before', '::after'];
    for (var pi = 0; pi < pseudos.length; pi++) {
      try {
        var ps = window.getComputedStyle(el, pseudos[pi]);
        if (!ps) continue;
        var content = ps.content;
        if (!content || content === 'none' || content === 'normal') continue;
        if (ps.display === 'none' || ps.visibility === 'hidden' || Number(ps.opacity) === 0) continue;
        var hasBg = fxVisibleColor(ps.backgroundColor) ||
          (ps.backgroundImage && ps.backgroundImage !== 'none');
        var hasBorder = (parseFloat(ps.borderTopWidth || '0') || 0) > 0;
        if (!hasBg && !hasBorder) continue;
        var pw = fxCssLenPx(ps.width, er.width);
        var ph = fxCssLenPx(ps.height, er.height);
        if (!(pw > 0) || !(ph > 0)) continue;
        var px = 0, py = 0;
        if (ps.position === 'absolute' || ps.position === 'fixed') {
          var pl = ps.left, pr = ps.right, pt = ps.top, pb = ps.bottom;
          if (pl && pl !== 'auto') px = parseFloat(pl) || 0;
          else if (pr && pr !== 'auto') px = er.width - (parseFloat(pr) || 0) - pw;
          if (pt && pt !== 'auto') py = parseFloat(pt) || 0;
          else if (pb && pb !== 'auto') py = er.height - (parseFloat(pb) || 0) - ph;
        } else {
          var ml = parseFloat(ps.marginLeft);
          var mt = parseFloat(ps.marginTop);
          if (isFinite(ml)) px += ml;
          if (isFinite(mt)) py += mt;
        }
        var op = parseFloat(cs.opacity);
        if (!isFinite(op)) op = 1;
        var pop = parseFloat(ps.opacity);
        if (!isFinite(pop)) pop = 1;
        var radRaw = ps.borderTopLeftRadius || '0';
        var radius = 0;
        if (/%$/.test(radRaw)) radius = Math.min(pw, ph) * (parseFloat(radRaw) || 0) / 100;
        else radius = parseFloat(radRaw) || 0;
        ctx.save();
        ctx.globalAlpha = Math.max(0, Math.min(1, op * pop));
        if (hasBg) {
          try {
            fxRoundRectPath(ctx, px, py, pw, ph, radius);
            if (fxVisibleColor(ps.backgroundColor)) {
              ctx.fillStyle = ps.backgroundColor;
              ctx.fill();
              drew = true;
            }
            if (ps.backgroundImage && ps.backgroundImage !== 'none') {
              ctx.save();
              ctx.translate(px, py);
              if (fxDrawBackgroundImage(ctx, { width: pw, height: ph }, ps)) drew = true;
              ctx.restore();
            }
          } catch (ePseudo) {}
        }
        if (hasBorder) {
          var bw = parseFloat(ps.borderTopWidth || '0') || 0;
          var bcol = ps.borderTopColor || cs.color || '';
          if (bw > 0 && fxVisibleColor(bcol)) {
            ctx.strokeStyle = bcol;
            ctx.lineWidth = bw;
            fxRoundRectPath(ctx, px + bw * 0.5, py + bw * 0.5,
              Math.max(0, pw - bw), Math.max(0, ph - bw), Math.max(0, radius - bw * 0.5));
            ctx.stroke();
            drew = true;
          }
        }
        ctx.restore();
      } catch (ePseudoOuter) {}
    }
    return drew;
  }
  function fxDrawElementFill(ctx, el, er, cs) {
    if (!cs) return false;
    var op = parseFloat(cs.opacity);
    if (!isFinite(op)) op = 1;
    if (op <= 0) return false;
    var drew = false;
    var radius = fxCssRadiusPx(cs, er);
    var hasBg = fxVisibleColor(cs.backgroundColor) ||
      (cs.backgroundImage && cs.backgroundImage !== 'none');
    try {
      ctx.save();
      ctx.globalAlpha = Math.max(0, Math.min(1, op));
      if (hasBg) {
        fxRoundRectPath(ctx, 0, 0, er.width, er.height, radius);
        if (fxVisibleColor(cs.backgroundColor)) {
          ctx.fillStyle = cs.backgroundColor;
          ctx.fill();
          drew = true;
        }
        if (cs.backgroundImage && cs.backgroundImage !== 'none') {
          ctx.save();
          ctx.clip();
          if (fxDrawBackgroundImage(ctx, er, cs)) drew = true;
          ctx.restore();
        }
      }
      ctx.restore();
    } catch (eBg) {}
    try {
      ctx.save();
      ctx.globalAlpha = Math.max(0, Math.min(1, op));
      if (fxDrawInsetShadows(ctx, er, cs)) drew = true;
      ctx.restore();
    } catch (eSh) {}
    try {
      ctx.save();
      ctx.globalAlpha = Math.max(0, Math.min(1, op));
      if (fxDrawPseudoShapes(ctx, el, er, cs)) drew = true;
      ctx.restore();
    } catch (ePs) {}
    return drew;
  }
  function fxDrawElementLines(ctx, el, er, cs) {
    if (!cs) return false;
    var drew = false;
    var op = parseFloat(cs.opacity);
    if (!isFinite(op)) op = 1;
    if (op <= 0) return false;
    try {
      ctx.save();
      ctx.globalAlpha = Math.max(0, Math.min(1, op));
      var widths = {
        Top: parseFloat(cs.borderTopWidth || '0') || 0,
        Right: parseFloat(cs.borderRightWidth || '0') || 0,
        Bottom: parseFloat(cs.borderBottomWidth || '0') || 0,
        Left: parseFloat(cs.borderLeftWidth || '0') || 0
      };
      var styles = {
        Top: cs.borderTopStyle || 'none',
        Right: cs.borderRightStyle || 'none',
        Bottom: cs.borderBottomStyle || 'none',
        Left: cs.borderLeftStyle || 'none'
      };
      var colors = {
        Top: cs.borderTopColor || cs.color || '',
        Right: cs.borderRightColor || cs.color || '',
        Bottom: cs.borderBottomColor || cs.color || '',
        Left: cs.borderLeftColor || cs.color || ''
      };
      var uniform = widths.Top > 0 &&
        widths.Top === widths.Right && widths.Top === widths.Bottom &&
        widths.Top === widths.Left &&
        styles.Top !== 'none' && styles.Top !== 'hidden' &&
        colors.Top === colors.Right && colors.Top === colors.Bottom &&
        colors.Top === colors.Left && fxVisibleColor(colors.Top);
      var radius = fxCssRadiusPx(cs, er);
      if (uniform && radius > 0) {
        var bw = widths.Top;
        ctx.strokeStyle = colors.Top;
        ctx.lineWidth = bw;
        if (styles.Top === 'dashed') { ctx.setLineDash([Math.max(2, bw * 2), Math.max(1, bw)]); }
        else if (styles.Top === 'dotted') { ctx.setLineDash([Math.max(1, bw), Math.max(1, bw)]); }
        fxRoundRectPath(ctx, bw * 0.5, bw * 0.5,
          Math.max(0, er.width - bw), Math.max(0, er.height - bw),
          Math.max(0, radius - bw * 0.5));
        ctx.stroke();
        drew = true;
      } else {
        var sideSpecs = [
          ['Top', 0, 0, er.width, widths.Top, true],
          ['Right', er.width - widths.Right, 0, widths.Right, er.height, false],
          ['Bottom', 0, er.height - widths.Bottom, er.width, widths.Bottom, true],
          ['Left', 0, 0, widths.Left, er.height, false]
        ];
        for (var i = 0; i < sideSpecs.length; i++) {
          var side = sideSpecs[i][0];
          var sx = sideSpecs[i][1], sy = sideSpecs[i][2];
          var sw = sideSpecs[i][3], sh = sideSpecs[i][4];
          var w = widths[side];
          if (!(w > 0) || styles[side] === 'none' || styles[side] === 'hidden' ||
              !fxVisibleColor(colors[side])) continue;
          if (styles[side] === 'dashed' || styles[side] === 'dotted') {
            ctx.save();
            ctx.strokeStyle = colors[side];
            ctx.lineWidth = w;
            ctx.setLineDash(styles[side] === 'dashed'
              ? [Math.max(2, w * 2), Math.max(1, w)] : [Math.max(1, w), Math.max(1, w)]);
            ctx.beginPath();
            if (sideSpecs[i][5]) {
              ctx.moveTo(sx, sy + w * 0.5);
              ctx.lineTo(sx + sw, sy + w * 0.5);
            } else {
              ctx.moveTo(sx + w * 0.5, sy);
              ctx.lineTo(sx + w * 0.5, sy + sh);
            }
            ctx.stroke();
            ctx.restore();
          } else {
            ctx.fillStyle = colors[side];
            ctx.fillRect(sx, sy, sw, sh);
          }
          drew = true;
        }
      }
      ctx.restore();
    } catch (e) {}
    return drew;
  }
  function fxSvgColor(val, cs) {
    if (!val || val === 'none' || val === 'transparent') return null;
    if (val.indexOf('url(') === 0) return null;
    if (val === 'currentColor') return cs.color || null;
    return fxVisibleColor(val) ? val : null;
  }
  function fxSvgPathData(ctx, node, tag) {
    if (tag === 'rect') {
      var x = parseFloat(node.getAttribute('x') || '0') || 0;
      var y = parseFloat(node.getAttribute('y') || '0') || 0;
      var w = parseFloat(node.getAttribute('width') || '0') || 0;
      var h = parseFloat(node.getAttribute('height') || '0') || 0;
      if (!(w > 0) || !(h > 0)) return false;
      var rx = parseFloat(node.getAttribute('rx') || '0') || 0;
      var ry = parseFloat(node.getAttribute('ry') || '0') || 0;
      if (typeof ctx.roundRect === 'function') ctx.beginPath();
      if (rx > 0 || ry > 0) fxRoundRectPath(ctx, x, y, w, h, Math.min(rx || ry, w / 2, h / 2));
      else { ctx.beginPath(); ctx.rect(x, y, w, h); }
      return true;
    }
    if (tag === 'circle') {
      var cx = parseFloat(node.getAttribute('cx') || '0') || 0;
      var cy = parseFloat(node.getAttribute('cy') || '0') || 0;
      var r = parseFloat(node.getAttribute('r') || '0') || 0;
      if (!(r > 0)) return false;
      ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); return true;
    }
    if (tag === 'ellipse') {
      var ex = parseFloat(node.getAttribute('cx') || '0') || 0;
      var ey = parseFloat(node.getAttribute('cy') || '0') || 0;
      var erx = parseFloat(node.getAttribute('rx') || '0') || 0;
      var ery = parseFloat(node.getAttribute('ry') || '0') || 0;
      if (!(erx > 0) || !(ery > 0)) return false;
      ctx.beginPath(); ctx.ellipse(ex, ey, erx, ery, 0, 0, Math.PI * 2); return true;
    }
    if (tag === 'line') {
      ctx.beginPath();
      ctx.moveTo(parseFloat(node.getAttribute('x1') || '0') || 0,
        parseFloat(node.getAttribute('y1') || '0') || 0);
      ctx.lineTo(parseFloat(node.getAttribute('x2') || '0') || 0,
        parseFloat(node.getAttribute('y2') || '0') || 0);
      return true;
    }
    if (tag === 'polyline' || tag === 'polygon') {
      var pts = (node.getAttribute('points') || '').trim().split(/[\s,]+/).map(Number);
      if (pts.length < 4 || pts.length % 2 !== 0) return false;
      ctx.beginPath();
      ctx.moveTo(pts[0], pts[1]);
      for (var pi = 2; pi < pts.length; pi += 2) ctx.lineTo(pts[pi], pts[pi + 1]);
      if (tag === 'polygon') ctx.closePath();
      return true;
    }
    return false;
  }
  function fxDrawSvgElement(ctx, svg, er) {
    if (!svg || !svg.querySelectorAll) return false;
    var base = svg.getScreenCTM ? svg.getScreenCTM() : null;
    var nodes = [];
    try {
      nodes = Array.from(svg.querySelectorAll(
        'path,rect,circle,ellipse,line,polyline,polygon'));
    } catch (eSvgQ) { nodes = []; }
    var drew = false;
    for (var i = 0; i < nodes.length; i++) {
      var node = nodes[i];
      try {
        if (node.closest && node.closest(
            'defs,clipPath,mask,pattern,marker,filter,symbol')) continue;
        var cs = window.getComputedStyle(node);
        if (!cs || cs.display === 'none' || cs.visibility === 'hidden' ||
            Number(cs.opacity) === 0) continue;
        var ctm = node.getScreenCTM ? node.getScreenCTM() : base;
        if (!ctm) continue;
        var tag = String(node.tagName || '').toLowerCase();
        var pathObj = null;
        if (tag === 'path') {
          var d = node.getAttribute('d');
          if (!d || typeof Path2D === 'undefined') continue;
          pathObj = new Path2D(d);
        } else {
          if (!fxSvgPathData(ctx, node, tag)) continue;
        }
        var fill = fxSvgColor(cs.fill, cs);
        var stroke = fxSvgColor(cs.stroke, cs);
        var op = parseFloat(cs.opacity); if (!isFinite(op)) op = 1;
        var fop = parseFloat(cs.fillOpacity); if (!isFinite(fop)) fop = 1;
        var sop = parseFloat(cs.strokeOpacity); if (!isFinite(sop)) sop = 1;
        ctx.save();
        ctx.translate(-er.left, -er.top);
        ctx.transform(ctm.a, ctm.b, ctm.c, ctm.d, ctm.e, ctm.f);
        if (fill || (pathObj && fill)) {
          ctx.globalAlpha = Math.max(0, Math.min(1, op * fop));
          ctx.fillStyle = fill;
          if (pathObj) ctx.fill(pathObj); else ctx.fill();
          if (cs.fillRule) { /* default nonzero; evenodd rare */ }
          drew = true;
        }
        if (stroke) {
          ctx.globalAlpha = Math.max(0, Math.min(1, op * sop));
          ctx.strokeStyle = stroke;
          ctx.lineWidth = parseFloat(cs.strokeWidth || '1') || 1;
          if (cs.strokeLinecap) ctx.lineCap = cs.strokeLinecap;
          if (cs.strokeLinejoin) ctx.lineJoin = cs.strokeLinejoin;
          if (cs.strokeDasharray && cs.strokeDasharray !== 'none') {
            var dash = cs.strokeDasharray.split(/[\s,]+/).map(function (x) { return parseFloat(x) || 0; });
            try { ctx.setLineDash(dash); } catch (eDash) {}
          }
          if (pathObj) ctx.stroke(pathObj); else ctx.stroke();
          drew = true;
        }
        ctx.restore();
      } catch (eSvgNode) {}
    }
    return drew;
  }
  function fxDrawSafeCanvas(ctx, canvas, er) {
    if (!canvas || !canvas.width || !canvas.height) return false;
    try {
      ctx.drawImage(canvas, 0, 0, canvas.width, canvas.height,
        0, 0, er.width, er.height);
      return true;
    } catch (eCvDraw) { return false; }
  }
  function fxRasterCoverage(canvas, cssW, cssH) {
    // Fast raster captures already know whether their draw calls emitted ink;
    // avoid a per-capture getImageData GPU sync/readback on the scroll path.
    if (canvas && canvas.__ncAnalyticCoverage) {
      var inkKnown = canvas.__ncInkHint === true;
      return { ink: inkKnown,
        cells: inkKnown ? [{ x: 0, y: 0, w: Math.max(0.1, cssW), h: Math.max(0.1, cssH) }] : [] };
    }
    try {
      var ctx = canvas.getContext('2d');
      if (!ctx || typeof ctx.getImageData !== 'function') {
        return { ink: true, cells: [{ x: 0, y: 0, w: cssW, h: cssH }] };
      }
      var cw = Math.max(1, canvas.width), ch = Math.max(1, canvas.height);
      var d = ctx.getImageData(0, 0, cw, ch).data;
      var cols = Math.max(1, Math.ceil(cssW / 4));
      var rows = Math.max(1, Math.ceil(cssH / 4));
      var bits = new Uint8Array(cols * rows);
      var any = false;
      for (var y = 0; y < ch; y++) {
        var cy = Math.min(rows - 1, Math.floor((y * rows) / ch));
        var base = y * cw * 4;
        for (var x = 0; x < cw; x++) {
          if (d[base + x * 4 + 3] > 8) {
            var cx = Math.min(cols - 1, Math.floor((x * cols) / cw));
            bits[cy * cols + cx] = 1;
            any = true;
          }
        }
      }
      if (!any) return { ink: false, cells: [] };
      var cells = [];
      for (var r = 0; r < rows; r++) {
        for (var c = 0; c < cols; c++) {
          if (bits[r * cols + c]) {
            var x0 = c * 4, y0 = r * 4;
            cells.push({ x: x0, y: y0,
              w: Math.min(4, Math.max(0.1, cssW - x0)),
              h: Math.min(4, Math.max(0.1, cssH - y0)) });
          }
        }
      }
      return { ink: true, cells: cells };
    } catch (e) {
      return { ink: true, cells: [{ x: 0, y: 0, w: cssW, h: cssH }] };
    }
  }
  function fxIsHighSurrogate(code) { return code >= 0xD800 && code <= 0xDBFF; }
  function fxIsLowSurrogate(code) { return code >= 0xDC00 && code <= 0xDFFF; }
  function fxMeasureNodeLines(node, er) {
    var doc = (node && node.ownerDocument) || document;
    if (!node || !doc || typeof doc.createRange !== 'function') return [];
    var data = String(node.data || '');
    if (!/\S/.test(data)) return [];
    var range = doc.createRange();
    range.selectNodeContents(node);
    var raw = Array.from(range.getClientRects()).filter(function (b) {
      return b.width > 0 && b.height > 0;
    });
    if (!raw.length) return [];
    var lineBoxes = [];
    for (var i = 0; i < raw.length; i++) {
      var b = raw[i];
      var found = null;
      for (var j = 0; j < lineBoxes.length; j++) {
        var lb = lineBoxes[j];
        if (Math.abs(lb.top - b.top) <= 1.5 && Math.abs(lb.height - b.height) <= 2) {
          found = lb; break;
        }
      }
      if (!found) {
        lineBoxes.push({ top: b.top, left: b.left, right: b.right,
          bottom: b.bottom, height: b.height });
      } else {
        found.left = Math.min(found.left, b.left);
        found.right = Math.max(found.right, b.right);
        found.bottom = Math.max(found.bottom, b.bottom);
        found.top = Math.min(found.top, b.top);
      }
    }
    lineBoxes.sort(function (a, b) { return a.top - b.top; });
    var len = data.length;
    function prefixTop(off) {
      if (off <= 0) return -Infinity;
      range.setStart(node, 0);
      range.setEnd(node, off);
      var rs = range.getClientRects();
      if (!rs.length) return -Infinity;
      return rs[rs.length - 1].top;
    }
    var out = [];
    for (var li = 0; li < lineBoxes.length; li++) {
      var box = lineBoxes[li];
      var tol = Math.max(1.5, box.height * 0.35);
      var lo = 1, hi = len, start = len;
      while (lo <= hi) {
        var mid = (lo + hi) >> 1;
        if (prefixTop(mid) >= box.top - tol) { start = mid; hi = mid - 1; }
        else lo = mid + 1;
      }
      if (start > len) start = len;
      if (start > 0 && prefixTop(start) < box.top - tol) start = len;
      var sliceStart = Math.max(0, start - 1);
      var lo2 = 1, hi2 = len, after = len + 1;
      while (lo2 <= hi2) {
        var mid2 = (lo2 + hi2) >> 1;
        if (prefixTop(mid2) > box.top + tol) { after = mid2; hi2 = mid2 - 1; }
        else lo2 = mid2 + 1;
      }
      var sliceEnd = (after === len + 1) ? len : Math.max(0, after - 1);
      if (sliceEnd <= sliceStart) continue;
      while (sliceStart > 0 && fxIsLowSurrogate(data.charCodeAt(sliceStart)) &&
          fxIsHighSurrogate(data.charCodeAt(sliceStart - 1))) sliceStart--;
      while (sliceEnd < len && fxIsHighSurrogate(data.charCodeAt(sliceEnd - 1)) &&
          fxIsLowSurrogate(data.charCodeAt(sliceEnd))) sliceEnd++;
      var text = data.slice(sliceStart, sliceEnd);
      if (!/\S/.test(text)) continue;
      range.setStart(node, sliceStart);
      range.setEnd(node, sliceEnd);
      var segRects = Array.from(range.getClientRects()).filter(function (rb) {
        return rb.width > 0 && rb.height > 0;
      });
      if (!segRects.length) continue;
      var minLeft = Infinity, maxRight = -Infinity, minTop = Infinity, maxBottom = -Infinity;
      for (var ri = 0; ri < segRects.length; ri++) {
        minLeft = Math.min(minLeft, segRects[ri].left);
        maxRight = Math.max(maxRight, segRects[ri].right);
        minTop = Math.min(minTop, segRects[ri].top);
        maxBottom = Math.max(maxBottom, segRects[ri].bottom);
      }
      out.push({ text: text, left: minLeft - er.left, top: minTop - er.top,
        width: maxRight - minLeft, height: maxBottom - minTop });
    }
    return out;
  }
  function fxDrawTextParts(ctx, el, er, doc, parts, clip) {
    var drew = false;
    if (!parts || !parts.length) return false;
    for (var pi = 0; pi < parts.length; pi++) {
      var n = parts[pi] && parts[pi].node;
      if (!n) continue;
      var parent = n.parentElement;
      if (!parent) continue;
      var cs = null;
      try { cs = window.getComputedStyle(parent); } catch (eCs) { continue; }
      if (!cs || cs.visibility !== 'visible' || Number(cs.opacity) === 0 ||
          cs.display === 'none') continue;
      var lines = fxMeasureNodeLines(n, er);
      if (!lines.length) continue;
      var fs = parseFloat(cs.fontSize || '12') || 12;
      var weight = cs.fontWeight || '400';
      var style = cs.fontStyle || 'normal';
      var family = cs.fontFamily || 'system-ui, sans-serif';
      var col = cs.webkitTextFillColor || cs.color || 'rgb(214, 222, 236)';
      if (!fxVisibleColor(col)) col = cs.color || '';
      if (!fxVisibleColor(col)) continue;
      var op = parseFloat(cs.opacity);
      if (!isFinite(op)) op = 1;
      try {
        ctx.save();
        ctx.beginPath();
        if (clip) ctx.rect(clip.x, clip.y, clip.w, clip.h);
        else ctx.rect(0, 0, er.width, er.height);
        ctx.clip();
        ctx.globalAlpha = Math.max(0, Math.min(1, op));
        ctx.font = style + ' ' + weight + ' ' + fs + 'px ' + family;
        if ('letterSpacing' in ctx && cs.letterSpacing &&
            cs.letterSpacing !== 'normal') {
          try { ctx.letterSpacing = cs.letterSpacing; } catch (eLs) {}
        }
        ctx.textBaseline = 'alphabetic';
        ctx.fillStyle = col;
        var metrics = null;
        try { metrics = ctx.measureText('Mg'); } catch (eMet) {}
        var asc = metrics && isFinite(metrics.fontBoundingBoxAscent)
          ? metrics.fontBoundingBoxAscent
          : (metrics && isFinite(metrics.actualBoundingBoxAscent)
            ? metrics.actualBoundingBoxAscent : fs * 0.8);
        var desc = metrics && isFinite(metrics.fontBoundingBoxDescent)
          ? metrics.fontBoundingBoxDescent
          : (metrics && isFinite(metrics.actualBoundingBoxDescent)
            ? metrics.actualBoundingBoxDescent : fs * 0.2);
        var decoLine = String(cs.textDecorationLine || cs.textDecoration || '');
        var decoColor = cs.textDecorationColor || col;
        if (!fxVisibleColor(decoColor)) decoColor = col;
        var decoThick = parseFloat(cs.textDecorationThickness || '0');
        if (!isFinite(decoThick) || decoThick <= 0) decoThick = Math.max(1, fs / 14);
        var underlineOff = parseFloat(cs.textUnderlineOffset || '0');
        if (!isFinite(underlineOff)) underlineOff = 0;
        for (var i = 0; i < lines.length; i++) {
          var ln = lines[i];
          var baseline = ln.top + (ln.height - (asc + desc)) / 2 + asc;
          ctx.fillText(ln.text, ln.left, baseline);
          if (fxVisibleColor(decoColor)) {
            ctx.fillStyle = decoColor;
            if (/\bunderline\b/.test(decoLine)) {
              var uy = baseline + (underlineOff || Math.max(1, fs * 0.08));
              ctx.fillRect(ln.left, uy, ln.width, decoThick);
            }
            if (/\bline-through\b/.test(decoLine)) {
              var ly = baseline - asc * 0.32;
              ctx.fillRect(ln.left, ly, ln.width, decoThick);
            }
            if (/\boverline\b/.test(decoLine)) {
              ctx.fillRect(ln.left, baseline - asc, ln.width, decoThick);
            }
          }
        }
        ctx.restore();
        drew = true;
      } catch (eTxt) {}
    }
    return drew;
  }

  function fxDrawAsciiElement(ctx, el, er, cs, clip) {
    if (!cs) return false;
    var text = String(el.textContent || '');
    if (!text) return false;
    var lines = text.split('\n');
    var fs = parseFloat(cs.fontSize || '12') || 12;
    var weight = cs.fontWeight || '400';
    var style = cs.fontStyle || 'normal';
    var family = cs.fontFamily || 'ui-monospace, monospace';
    var lh = parseFloat(cs.lineHeight || '0');
    if (!isFinite(lh) || lh <= 2) lh = fs * 1.2;
    var col = cs.webkitTextFillColor || cs.color || 'rgb(214, 222, 236)';
    if (!fxVisibleColor(col)) col = cs.color || '';
    if (!fxVisibleColor(col)) return false;
    var op = parseFloat(cs.opacity);
    if (!isFinite(op)) op = 1;
    var bl = parseFloat(cs.borderLeftWidth || '0') || 0;
    var bt = parseFloat(cs.borderTopWidth || '0') || 0;
    var pl = parseFloat(cs.paddingLeft || '0') || 0;
    var pt = parseFloat(cs.paddingTop || '0') || 0;
    try {
      ctx.save();
      ctx.beginPath();
      if (clip) ctx.rect(clip.x, clip.y, clip.w, clip.h);
      else ctx.rect(0, 0, er.width, er.height);
      ctx.clip();
      ctx.globalAlpha = Math.max(0, Math.min(1, op));
      ctx.font = style + ' ' + weight + ' ' + fs + 'px ' + family;
      if ('letterSpacing' in ctx && cs.letterSpacing &&
          cs.letterSpacing !== 'normal') {
        try { ctx.letterSpacing = cs.letterSpacing; } catch (eLsA) {}
      }
      ctx.textBaseline = 'alphabetic';
      ctx.fillStyle = col;
      var metrics = null;
      try { metrics = ctx.measureText('Mg'); } catch (eMetA) {}
      var asc = metrics && isFinite(metrics.fontBoundingBoxAscent)
        ? metrics.fontBoundingBoxAscent
        : (metrics && isFinite(metrics.actualBoundingBoxAscent)
          ? metrics.actualBoundingBoxAscent : fs * 0.8);
      var desc = metrics && isFinite(metrics.fontBoundingBoxDescent)
        ? metrics.fontBoundingBoxDescent
        : (metrics && isFinite(metrics.actualBoundingBoxDescent)
          ? metrics.actualBoundingBoxDescent : fs * 0.2);
      var x0 = bl + pl;
      var top0 = bt + pt;
      for (var i = 0; i < lines.length; i++) {
        var line = lines[i];
        if (!line) continue;
        var baseline = top0 + i * lh + (lh - (asc + desc)) / 2 + asc;
        ctx.fillText(line, x0, baseline);
      }
      ctx.restore();
      return true;
    } catch (eAsciiDraw) { return false; }
  }

  function fxRecordRect(record) {
    if (!record || !record.el) return null;
    var r = null;
    try { r = record.el.getBoundingClientRect(); } catch (e) { return null; }
    if (!r) return null;
    var pad = Number(record.pad) || 0;
    if (!(pad > 0)) return r;
    return {
      left: r.left - pad, top: r.top - pad,
      right: r.right + pad, bottom: r.bottom + pad,
      width: r.width + pad * 2, height: r.height + pad * 2
    };
  }
  function fxDrawSvgShape(ctx, node, er, cs, mode) {
    if (!node || !cs) return false;
    var tag = String(node.tagName || '').toLowerCase();
    var ctm = node.getScreenCTM ? node.getScreenCTM() : null;
    if (!ctm) return false;
    try {
      ctx.save();
      ctx.translate(-er.left, -er.top);
      ctx.transform(ctm.a, ctm.b, ctm.c, ctm.d, ctm.e, ctm.f);
      var pathObj = null;
      if (tag === 'path') {
        var d = node.getAttribute('d');
        if (!d || typeof Path2D === 'undefined') { ctx.restore(); return false; }
        pathObj = new Path2D(d);
      } else if (!fxSvgPathData(ctx, node, tag)) {
        ctx.restore();
        return false;
      }
      var op = parseFloat(cs.opacity); if (!isFinite(op)) op = 1;
      var drew = false;
      if (mode === 'fill') {
        var fill = fxSvgColor(cs.fill, cs);
        var fop = parseFloat(cs.fillOpacity); if (!isFinite(fop)) fop = 1;
        if (fill) {
          ctx.globalAlpha = Math.max(0, Math.min(1, op * fop));
          ctx.fillStyle = fill;
          if (pathObj) ctx.fill(pathObj); else ctx.fill();
          drew = true;
        }
      } else {
        var stroke = fxSvgColor(cs.stroke, cs);
        var sop = parseFloat(cs.strokeOpacity); if (!isFinite(sop)) sop = 1;
        if (stroke) {
          ctx.globalAlpha = Math.max(0, Math.min(1, op * sop));
          ctx.strokeStyle = stroke;
          ctx.lineWidth = parseFloat(cs.strokeWidth || '1') || 1;
          if (cs.strokeLinecap) ctx.lineCap = cs.strokeLinecap;
          if (cs.strokeLinejoin) ctx.lineJoin = cs.strokeLinejoin;
          if (cs.strokeDasharray && cs.strokeDasharray !== 'none') {
            var dash = cs.strokeDasharray.split(/[\s,]+/).map(function (x) { return parseFloat(x) || 0; });
            try { ctx.setLineDash(dash); } catch (eDashS) {}
          }
          if (pathObj) ctx.stroke(pathObj); else ctx.stroke();
          drew = true;
        }
      }
      ctx.restore();
      return drew;
    } catch (eShape) { try { ctx.restore(); } catch (e2) {} return false; }
  }

  var FX_ALL_MASK_ATTRS = [
    'data-nc-scroll-mask', 'data-nc-scroll-mask-text',
    'data-nc-scroll-mask-line', 'data-nc-scroll-mask-fill',
    'data-nc-scroll-mask-graphic'
  ];
  var FX_MASK_IDLE_ATTR = 'data-nc-scroll-mask-idle';
  Scene.prototype._fxHoldMaskIdle = function (el) {
    if (!el || !el.setAttribute) return;
    try { el.setAttribute(FX_MASK_IDLE_ATTR, '1'); } catch (eIdleMask) {}
    if (!this._fxMaskIdleEls) this._fxMaskIdleEls = [];
    if (this._fxMaskIdleEls.indexOf(el) < 0) this._fxMaskIdleEls.push(el);
    if (this._fxMaskIdleTimer) return;
    var self = this;
    this._fxMaskIdleTimer = setTimeout(function () {
      self._fxMaskIdleTimer = 0;
      var list = self._fxMaskIdleEls || [];
      self._fxMaskIdleEls = [];
      for (var i = 0; i < list.length; i++) {
        try { if (list[i] && list[i].removeAttribute) list[i].removeAttribute(FX_MASK_IDLE_ATTR); } catch (eRemIdle) {}
      }
    }, 0);
  };
  function fxAttrsUnmaskedNodes(nodes, fn) {
    var saved = [];
    var seen = typeof Set === 'function' ? new Set() : null;
    for (var ni = 0; ni < nodes.length; ni++) {
      var n = nodes[ni];
      if (!n || !n.getAttribute || !n.removeAttribute || (seen && seen.has(n))) continue;
      if (seen) seen.add(n);
      var list = null;
      for (var ai = 0; ai < FX_ALL_MASK_ATTRS.length; ai++) {
        var name = FX_ALL_MASK_ATTRS[ai];
        var val = n.getAttribute(name);
        if (val !== null && val !== undefined) {
          if (!list) list = [];
          list.push([name, val]);
          try { n.removeAttribute(name); } catch (eUnmask) {}
        }
      }
      if (list) saved.push([n, list]);
    }
    try {
      return fn();
    } finally {
      for (var si = saved.length - 1; si >= 0; si--) {
        var item = saved[si];
        for (var aj = 0; aj < item[1].length; aj++) {
          try { item[0].setAttribute(item[1][aj][0], item[1][aj][1]); } catch (eRestore) {}
        }
      }
    }
  }
  Scene.prototype._captureScrollBlock = function (el, record, rectOverride) {
    if (!el || !el.getBoundingClientRect || !record) return null;
    var er = rectOverride || null;
    if (!er) { try { er = el.getBoundingClientRect(); } catch (e) { return null; } }
    if (!er || er.width < 0.5 || er.height < 0.5) return null;
    var role = record.role || 'text';
    var epoch = this.vendor.scrollEpoch || 0;
    var blockGen = this._scrollBlockGeneration(el);
    var scale = Math.min(1.5, window.devicePixelRatio || 1);
    var maxPx = 1200000;
    if (er.width * er.height * scale * scale > maxPx) {
      scale = Math.sqrt(maxPx / Math.max(1, er.width * er.height));
    }
    if (!isFinite(scale) || scale <= 0) scale = 0.5;
    var cw = Math.max(1, Math.round(er.width * scale));
    var ch = Math.max(1, Math.round(er.height * scale));
    var snap = document.createElement('canvas');
    snap.width = cw; snap.height = ch;
    var ctx = snap.getContext('2d', { willReadFrequently: true });
    if (!ctx) return null;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    var clip = null;
    try {
      var scroller = this.vendor.scrollHost;
      var cr = scroller ? fxClipRect(scroller, el) : null;
      if (cr) {
        var lx = Math.max(0, cr.left - er.left);
        var ly = Math.max(0, cr.top - er.top);
        var rx = Math.min(er.width, cr.right - er.left);
        var ry = Math.min(er.height, cr.bottom - er.top);
        if (rx <= lx || ry <= ly) return null;
        clip = { x: lx, y: ly, w: rx - lx, h: ry - ly };
      }
    } catch (eClip) { clip = null; }
    var drew = false;
    var unmaskNodes = [el];
    if (role === 'text' && !record.ascii && record.textParts) {
      for (var up = 0; up < record.textParts.length; up++) {
        var pn = record.textParts[up] && record.textParts[up].node;
        if (pn && pn.parentElement) unmaskNodes.push(pn.parentElement);
      }
    }
    fxAttrsUnmaskedNodes(unmaskNodes, function () {
      var cs = null;
      try { cs = window.getComputedStyle(el); } catch (eCs) { cs = null; }
      try {
        ctx.save();
        if (clip) {
          ctx.beginPath();
          ctx.rect(clip.x, clip.y, clip.w, clip.h);
          ctx.clip();
        }
        if (role === 'text') {
          var doc = el.ownerDocument || document;
          if (record.ascii) {
            if (fxDrawAsciiElement(ctx, el, er, cs, clip)) drew = true;
          } else {
            if (fxDrawTextParts(ctx, el, er, doc, record.textParts, clip)) drew = true;
          }
        } else if (role === 'line') {
          if (record.svgShape) {
            if (fxDrawSvgShape(ctx, el, er, cs, 'line')) drew = true;
          } else if (fxDrawElementLines(ctx, el, er, cs)) drew = true;
        } else if (role === 'fill') {
          if (record.svgShape) {
            if (fxDrawSvgShape(ctx, el, er, cs, 'fill')) drew = true;
          } else if (fxDrawElementFill(ctx, el, er, cs)) drew = true;
        } else if (role === 'graphic') {
          var tag = String(el.tagName || '').toLowerCase();
          if (tag === 'svg') {
            if (fxDrawSvgElement(ctx, el, er)) drew = true;
          } else if (tag === 'canvas') {
            if (fxDrawSafeCanvas(ctx, el, er)) drew = true;
          }
        }
        ctx.restore();
      } catch (eDraw) {}
    });
    snap.__ncAnalyticCoverage = true;
    snap.__ncInkHint = !!drew;
    var cov = fxRasterCoverage(snap, er.width, er.height);
    snap.__ncContentShape = role === 'text' ? 'fast' : 'fast-' + role;
    snap.__ncCssW = er.width;
    snap.__ncCssH = er.height;
    snap.__ncCaptureScale = scale;
    snap.__ncCssYOffset = 0;
    snap.__ncEpoch = epoch;
    snap.__ncGen = blockGen;
    snap.__ncInk = !!(drew && cov.ink);
    snap.__ncCoverage = cov;
    snap.__ncKind = role;
    snap.__ncRole = role;
    snap.__ncKey = record.key;
    snap.__ncEl = el;
    if (record.ascii) {
      snap.__ncFrameText = String(el.textContent || '');
    }
    return snap;
  };

  Scene.prototype._fxEnsureFastRaster = function (record, el, r) {
    if (!record || !el || !r) return null;
    var role = record.role || 'text';
    var epoch = this.vendor.scrollEpoch || 0;
    var gen = this._scrollBlockGeneration(el);
    var existing = this._fxRunGet(el, role);
    var staleAscii = record.ascii &&
      existing && existing.__ncFrameText !== String(el.textContent || '');
    var isSafeCanvas = role === 'graphic' &&
      String(el.tagName || '').toLowerCase() === 'canvas';
    var staleCanvas = isSafeCanvas && existing && (
      existing.__ncInk !== true ||
      existing.__ncCanvasW !== el.width ||
      existing.__ncCanvasH !== el.height);
    if (existing && existing.width > 0 && existing.height > 0 &&
        existing.__ncRole === role &&
        existing.__ncEpoch === epoch && existing.__ncGen === gen &&
        Math.abs(existing.__ncCssW - r.width) <= 1 &&
        Math.abs(existing.__ncCssH - r.height) <= 1 &&
        !staleAscii && !staleCanvas) {
      if (this._fxRunLru && this._fxRunLru.has(record.key)) {
        var it = this._fxRunLru.get(record.key);
        this._fxRunLru.delete(record.key);
        this._fxRunLru.set(record.key, it || { el: el, role: role, snap: existing, key: record.key });
      }
      return existing.__ncInk === true ? existing : null;
    }
    var snap = null;
    try { snap = this._captureScrollBlock(el, record, r); }
    catch (eCap) { snap = null; }
    if (!snap || !snap.width || !snap.height) return null;
    if (snap.__ncEpoch !== epoch || snap.__ncGen !== gen) return null;
    if (isSafeCanvas) {
      snap.__ncCanvasW = el.width;
      snap.__ncCanvasH = el.height;
    }
    this._fxRunStore(el, role, snap, record.key);
    return snap.__ncInk === true ? snap : null;
  };

  Scene.prototype._scrollBlockGeneration = function (el) {
    if (!el) return 0;
    if (!this._scrollBlockGen) {
      this._scrollBlockGen = typeof WeakMap === 'function' ? new WeakMap() : null;
    }
    return (this._scrollBlockGen && this._scrollBlockGen.get(el)) || 0;
  };

  Scene.prototype._bumpScrollBlockGeneration = function (el) {
    if (!el) return 0;
    if (!this._scrollBlockGen) {
      this._scrollBlockGen = typeof WeakMap === 'function' ? new WeakMap() : null;
    }
    var next = ((this._scrollBlockGen && this._scrollBlockGen.get(el)) || 0) + 1;
    if (this._scrollBlockGen) this._scrollBlockGen.set(el, next);
    return next;
  };

  function fxAlignTextSnapshotVertical(canvas, fast, cssScale) {
    if (!canvas || !fast || !canvas.width || !canvas.height ||
        !fast.width || !fast.height) return canvas;
    var w = Math.min(canvas.width, fast.width);
    var h = Math.min(canvas.height, fast.height);
    if (w < 1 || h < 1) return canvas;
    var cctx = canvas.getContext('2d');
    var fctx = fast.getContext('2d');
    if (!cctx || !fctx) return canvas;
    var cd, fd;
    try {
      cd = cctx.getImageData(0, 0, w, h).data;
      fd = fctx.getImageData(0, 0, w, h).data;
    } catch (eAlignGet) { return canvas; }
    var maxShift = Math.max(2, Math.ceil((cssScale || 1) * 2));
    var total = w * h;
    var step = Math.max(1, Math.floor(total / 12000));
    var bestDy = 0;
    var bestScore = Infinity;
    for (var dy = -maxShift; dy <= maxShift; dy++) {
      var score = 0;
      for (var idx = 0; idx < total; idx += step) {
        var y = Math.floor(idx / w);
        var x = idx - y * w;
        var cy = y + dy;
        if (cy < 0 || cy >= h) continue;
        var a = fd[(y * w + x) * 4 + 3];
        var b = cd[(cy * w + x) * 4 + 3];
        var d = a - b;
        score += d < 0 ? -d : d;
      }
      if (score < bestScore) { bestScore = score; bestDy = dy; }
    }
    if (!bestDy || bestDy === 0) return canvas;
    // Prefer no shift on ties/near-ties (e.g. two identical empty rows).
    var zeroScore = 0;
    for (var zidx = 0; zidx < total; zidx += step) {
      var zy = Math.floor(zidx / w);
      var zx = zidx - zy * w;
      zeroScore += Math.abs(fd[(zy * w + zx) * 4 + 3] - cd[(zy * w + zx) * 4 + 3]);
    }
    if (zeroScore <= bestScore) return canvas;
    var tmp = document.createElement('canvas');
    tmp.width = canvas.width;
    tmp.height = canvas.height;
    var tctx = tmp.getContext('2d', { willReadFrequently: true });
    if (!tctx) return canvas;
    tctx.clearRect(0, 0, tmp.width, tmp.height);
    try {
      tctx.drawImage(canvas, 0, 0, canvas.width, canvas.height,
        0, -bestDy, canvas.width, canvas.height);
      cctx.save();
      cctx.setTransform(1, 0, 0, 1, 0, 0);
      cctx.globalCompositeOperation = 'source-over';
      cctx.globalAlpha = 1;
      cctx.filter = 'none';
      cctx.clearRect(0, 0, canvas.width, canvas.height);
      cctx.drawImage(tmp, 0, 0);
      cctx.restore();
    } catch (eAlignDraw) {
      return canvas;
    }
    return canvas;
  }
  Scene.prototype._captureScrollBlockSnapshot = function (record) {
    if (!record || record.noHeavy) return Promise.resolve(null);
    var el = record.el;
    var role = record.role;
    if (!el || !el.getBoundingClientRect) return Promise.resolve(null);
    if (!window.NeuralVendor || typeof window.NeuralVendor.snapshot !== 'function' ||
        typeof window.NeuralVendor.hasCapture !== 'function' ||
        !window.NeuralVendor.hasCapture()) return Promise.resolve(null);
    if (role === 'graphic') return Promise.resolve(null);
    var er = null;
    try { er = el.getBoundingClientRect(); } catch (e) { er = null; }
    if (!er || er.width < 0.5 || er.height < 0.5) return Promise.resolve(null);
    var maxPx = 1200000;
    var scale = Math.min(1.5, window.devicePixelRatio || 1);
    if (er.width * er.height * scale * scale > maxPx) {
      scale = Math.sqrt(maxPx / Math.max(1, er.width * er.height));
    }
    if (!isFinite(scale) || scale <= 0) scale = 0.5;
    var self = this;
    var epoch = this.vendor.scrollEpoch || 0;
    var blockGen = this._scrollBlockGeneration(el);
    try {
      return window.NeuralVendor.snapshot(el, {
        scale: scale, contentOnly: true, scrollParts: true,
        fxLayer: role, fxKey: record.key, fxTextAll: !!record.textAll
      }).then(function (canvas) {
        if (!canvas || !canvas.width || !canvas.height) return null;
        if (epoch !== self.vendor.scrollEpoch || !el.isConnected) return null;
        if (blockGen !== self._scrollBlockGeneration(el)) return null;
        var capScale = canvas.width / Math.max(0.1, er.width);
        if (role === 'text') {
          var fast = self._fxRunGet(el, 'text');
          if (!fast || fast.__ncGen !== blockGen ||
              fast.__ncEpoch !== epoch || !fast.width || !fast.height) {
            try { fast = self._captureScrollBlock(el, record, er); } catch (eFastAlign) { fast = null; }
          }
          if (fast) {
            try {
              var aligned = fxAlignTextSnapshotVertical(canvas, fast, capScale);
              if (aligned && aligned !== canvas) {
                canvas = aligned;
                capScale = canvas.width / Math.max(0.1, er.width);
              }
            } catch (eAlign) {}
          }
        }
        var cov = fxRasterCoverage(canvas, er.width, er.height);
        if (!cov.ink) return null;
        canvas.__ncContentShape = 'snapshot';
        canvas.__ncCssW = er.width;
        canvas.__ncCssH = er.height;
        canvas.__ncCaptureScale = capScale;
        canvas.__ncCssYOffset = 0;
        canvas.__ncEpoch = epoch;
        canvas.__ncGen = blockGen;
        canvas.__ncInk = true;
        canvas.__ncCoverage = cov;
        canvas.__ncKind = role;
        canvas.__ncRole = role;
        canvas.__ncKey = record.key;
        canvas.__ncEl = el;
        return canvas;
      }).catch(function () { return null; });
    } catch (e) { return Promise.resolve(null); }
  };

  Scene.prototype._fxRecordFailure = function (rec, gen) {
    var key = rec && rec.key ? rec.key : String(rec);
    var el = rec && rec.el;
    if (!this._scrollSnapshotFailed) this._scrollSnapshotFailed = new Set();
    this._scrollSnapshotFailed.add(key);
    if (!this._fxFailures) this._fxFailures = new Map();
    var prev = this._fxFailures.get(key);
    var attempts = (prev && prev.gen === gen) ? (prev.attempts || 0) + 1 : 1;
    this._fxFailures.set(key, { gen: gen, attempts: attempts, at: nowMs(), el: el });
  };

  Scene.prototype._fxFailureReady = function (rec) {
    var key = rec && rec.key ? rec.key : String(rec);
    if (!this._scrollSnapshotFailed || !this._scrollSnapshotFailed.has(key)) return true;
    var info = this._fxFailures && this._fxFailures.get(key);
    if (!info) return true;
    var el = (rec && rec.el) || info.el;
    var gen = el ? this._scrollBlockGeneration(el) : 0;
    if (info.gen !== gen) {
      this._scrollSnapshotFailed.delete(key);
      if (this._fxFailures) this._fxFailures.delete(key);
      return true;
    }
    var delay = Math.min(1500, 250 * Math.pow(2, Math.min(info.attempts || 0, 3)));
    return (nowMs() - (info.at || 0)) >= delay;
  };

  Scene.prototype._fxClearFailure = function (rec) {
    var key = rec && rec.key ? rec.key : String(rec);
    if (this._scrollSnapshotFailed && this._scrollSnapshotFailed.delete) {
      this._scrollSnapshotFailed.delete(key);
    }
    if (this._fxFailures && this._fxFailures.delete) this._fxFailures.delete(key);
  };

  Scene.prototype._prewarmScrollNext = function () {
    var self = this;
    if (this._scrollCapturing || !this.vendor.scrollHost) return;
    if (this.reduced || this._mode() === 'off') return;
    if (!this.vendor.scrollEngine) return;
    if (this._scrollSettling === false) return;
    // Heavy DOM snapshots wait for a genuine quiet window after the last
    // scroll input, so repeated gestures/settle animations never absorb them.
    if (this._scrollLastInputAt &&
        (nowMs() - this._scrollLastInputAt) < FX_PREWARM_QUIET_MS) return;
    // Bound one idle/settle prewarm burst: heavy HTML snapshot capture is
    // expensive and must never chain endlessly across active interaction.
    if ((this._scrollPrewarmBurst || 0) >= FX_PREWARM_BURST) return;
    if (!window.NeuralVendor || typeof window.NeuralVendor.snapshot !== 'function' ||
        typeof window.NeuralVendor.hasCapture !== 'function' ||
        !window.NeuralVendor.hasCapture()) return;
    if (this._scrollCache.size >= 14 ||
        ((this._scrollCachePixels || 0) + (this._fxRunPixels || 0)) > FX_CACHE_PIXELS) {
      this._evictScrollCache();
    }
    var queue = this._scrollCandidateBlocksForPrewarm();
    if (!queue.length) return;
    var rec = null;
    var hasWaitingFailure = false;
    for (var qi = 0; qi < queue.length; qi++) {
      var cand = queue[qi];
      if (!cand || !cand.el) continue;
      if (this._scrollCache && this._scrollCache.has(cand.key)) continue;
      if (this._scrollSnapshotEls && this._scrollSnapshotEls.has(cand.key)) continue;
      if (this._scrollSnapshotFailed && this._scrollSnapshotFailed.has(cand.key) &&
          !this._fxFailureReady(cand)) {
        hasWaitingFailure = true;
        continue;
      }
      rec = cand;
      break;
    }
    if (!rec) {
      if (hasWaitingFailure && this._scrollSettling === true &&
          (this._scrollPrewarmBurst || 0) < FX_PREWARM_BURST) {
        this._scrollPrewarmKeepBurst = true;
        this._scheduleScrollPrewarm(260);
      }
      return;
    }
    var el = rec.el;
    var key = rec.key;
    var epoch = this.vendor.scrollEpoch || 0;
    var blockGen = this._scrollBlockGeneration(el);
    var captureSeq = (this._scrollCaptureSeq || 0) + 1;
    this._scrollCaptureSeq = captureSeq;
    this._scrollCapturing = true;
    var done = function (snap) {
      if (captureSeq !== self._scrollCaptureSeq) return;
      self._scrollCapturing = false;
      if (epoch !== self.vendor.scrollEpoch || !el.isConnected || !self.vendor.scrollHost) return;
      self._scrollPrewarmBurst = (self._scrollPrewarmBurst || 0) + 1;
      if (blockGen !== self._scrollBlockGeneration(el)) {
        self._scrollSourceDirty = true;
        if (self._scrollSettling === true &&
            (self._scrollPrewarmBurst || 0) < FX_PREWARM_BURST) {
          self._scrollPrewarmKeepBurst = true;
          self._scheduleScrollPrewarm(40);
        }
        return;
      }
      var stopQueue = false;
      if (snap && snap.width > 0 && snap.height > 0 && snap.__ncInk === true &&
          snap.__ncEpoch === epoch && snap.__ncGen === blockGen &&
          snap.__ncRole === rec.role && snap.__ncKey === key) {
        if (self._scrollCacheStore(rec, snap)) {
          if (self._scrollSnapshotEls) self._scrollSnapshotEls.add(key);
          self._fxClearFailure(rec);
        } else if (snap.width * snap.height > FX_CACHE_PIXELS) {
          self._fxRecordFailure(rec, blockGen);
        } else {
          // Rejected by the heavy cache cap without evicting nearer rows:
          // stop this idle prewarm pass instead of capturing in a loop.
          stopQueue = true;
        }
      } else {
        self._fxRecordFailure(rec, blockGen);
      }
      self._scrollSourceDirty = true;
      self._updateScrollSource(false);
      if (!stopQueue && (self._scrollPrewarmBurst || 0) < FX_PREWARM_BURST) {
        self._scrollPrewarmKeepBurst = true;
        self._scheduleScrollPrewarm(8);
      }
    };
    try {
      this._captureScrollBlockSnapshot(rec).then(done, function () { done(null); });
    } catch (eCap) { done(null); }
  };

  var FX_MASK_ATTRS = {
    text: 'data-nc-scroll-mask-text',
    line: 'data-nc-scroll-mask-line',
    fill: 'data-nc-scroll-mask-fill',
    graphic: 'data-nc-scroll-mask-graphic'
  };
  Scene.prototype._fxMaskRoleOnEl = function (el) {
    if (!this._fxMaskLayers) this._fxMaskLayers = new Map();
    var map = this._fxMaskLayers.get(el);
    if (!map) { map = {}; this._fxMaskLayers.set(el, map); }
    return map;
  };
  Scene.prototype._fxSetLayerMask = function (el, role, value) {
    if (!el || !role || !FX_MASK_ATTRS[role]) return;
    try { el.setAttribute(FX_MASK_ATTRS[role], value || '1'); } catch (e) {}
    var map = this._fxMaskRoleOnEl(el);
    map[role] = value || '1';
    try { if (el.getAttribute('data-nc-scroll-mask') !== '1') el.setAttribute('data-nc-scroll-mask', '1'); } catch (e2) {}
  };
  Scene.prototype._fxRemoveLayerMask = function (el, role) {
    if (!el) return;
    if (role && FX_MASK_ATTRS[role]) {
      try { el.removeAttribute(FX_MASK_ATTRS[role]); } catch (e) {}
      var map = this._fxMaskLayers && this._fxMaskLayers.get(el);
      if (map) delete map[role];
    } else {
      for (var r in FX_MASK_ATTRS) {
        try { if (el.removeAttribute) el.removeAttribute(FX_MASK_ATTRS[r]); } catch (e2) {}
      }
      if (this._fxMaskLayers) this._fxMaskLayers.delete(el);
    }
    var left = false;
    var cur = this._fxMaskLayers && this._fxMaskLayers.get(el);
    if (cur) for (var k in cur) if (Object.prototype.hasOwnProperty.call(cur, k) && cur[k]) left = true;
    if (!left) {
      this._fxHoldMaskIdle(el);
      try { if (el.removeAttribute) el.removeAttribute('data-nc-scroll-mask'); } catch (e3) {}
    }
  };
  Scene.prototype._scrollUnmaskEl = function (el, role) {
    if (!el) return;
    this._fxRemoveLayerMask(el, role);
    var list = this._scrollMaskedEls;
    if (list && list.length) {
      var map = this._fxMaskLayers && this._fxMaskLayers.get(el);
      var any = false;
      if (map) for (var k in map) if (Object.prototype.hasOwnProperty.call(map, k) && map[k]) any = true;
      if (!any) {
        var idx = list.indexOf(el);
        if (idx >= 0) list.splice(idx, 1);
      }
    }
  };
  Scene.prototype._clearScrollMasks = function () {
    var self = this;
    var markIdle = function (el) {
      if (el) self._fxHoldMaskIdle(el);
    };
    if (this._fxMaskLayers) {
      this._fxMaskLayers.forEach(function (map, el) {
        if (!el) return;
        markIdle(el);
        for (var r in FX_MASK_ATTRS) {
          try { if (el.removeAttribute) el.removeAttribute(FX_MASK_ATTRS[r]); } catch (e) {}
        }
        try { if (el.removeAttribute) el.removeAttribute('data-nc-scroll-mask'); } catch (e2) {}
      });
      this._fxMaskLayers.clear();
    }
    try {
      var host = this.vendor && this.vendor.scrollHost;
      if (host && host.querySelectorAll) {
        var all = host.querySelectorAll(
          '[data-nc-scroll-mask],[data-nc-scroll-mask-text],' +
          '[data-nc-scroll-mask-line],[data-nc-scroll-mask-fill],' +
          '[data-nc-scroll-mask-graphic]');
        for (var j = 0; j < all.length; j++) {
          var el = all[j];
          markIdle(el);
          try {
            el.removeAttribute('data-nc-scroll-mask');
            el.removeAttribute('data-nc-scroll-mask-text');
            el.removeAttribute('data-nc-scroll-mask-line');
            el.removeAttribute('data-nc-scroll-mask-fill');
            el.removeAttribute('data-nc-scroll-mask-graphic');
          } catch (e3) {}
        }
      }
    } catch (eHost) {}
    this._scrollMaskedEls = [];
  };
  Scene.prototype._fxApplyMaskDiff = function (nextList) {
    var self2 = this;
    var nextMap = new Map();
    for (var i = 0; i < nextList.length; i++) {
      var m = nextList[i];
      if (!m || !m.el || !m.role) continue;
      var elMap = nextMap.get(m.el);
      if (!elMap) { elMap = {}; nextMap.set(m.el, elMap); }
      elMap[m.role] = m.value || '1';
    }
    var prevMap = this._fxMaskLayers || new Map();
    prevMap.forEach(function (roles, el) {
      var nextEl = nextMap.get(el);
      for (var r in roles) {
        if (!Object.prototype.hasOwnProperty.call(roles, r) || !roles[r]) continue;
        if (!nextEl || !nextEl[r]) {
          if (FX_MASK_ATTRS[r]) {
            try { if (el.removeAttribute) el.removeAttribute(FX_MASK_ATTRS[r]); } catch (e) {}
          }
        }
      }
      if (!nextEl) {
        self2._fxHoldMaskIdle(el);
        try {
          if (el.removeAttribute) el.removeAttribute('data-nc-scroll-mask');
        } catch (e2) {}
      }
    });
    var maskedEls = [];
    nextMap.forEach(function (roles, el) {
      var any = false;
      for (var r in roles) {
        if (!Object.prototype.hasOwnProperty.call(roles, r) || !roles[r]) continue;
        any = true;
        if (FX_MASK_ATTRS[r]) {
          try {
            if (el.getAttribute(FX_MASK_ATTRS[r]) !== roles[r]) {
              el.setAttribute(FX_MASK_ATTRS[r], roles[r]);
            }
          } catch (e3) {}
        }
      }
      if (any) {
        try { if (el.getAttribute('data-nc-scroll-mask') !== '1') el.setAttribute('data-nc-scroll-mask', '1'); } catch (e4) {}
        maskedEls.push(el);
      }
    });
    this._fxMaskLayers = nextMap;
    this._scrollMaskedEls = maskedEls;
  };
  Scene.prototype._invalidateScrollBlock = function (el) {
    if (!el) return;
    this._bumpScrollBlockGeneration(el);
    var self = this;
    var oldSnaps = [];
    var entry = this._fxKeys && this._fxKeys.get(el);
    if (entry) {
      for (var r in entry) {
        if (!Object.prototype.hasOwnProperty.call(entry, r) || !entry[r]) continue;
        var key = entry[r].key;
        var snap = this._scrollCache && this._scrollCache.get(key);
        if (snap) oldSnaps.push(snap);
      }
    }
    this._scrollUnmaskEl(el);
    this._scrollCacheRemove(el);
    for (var i = 0; i < oldSnaps.length; i++) this._fxReleaseCanvas(oldSnaps[i]);
    this._fxRunDelete(el);
    this._fiPreparedInvalidateFor(el);
    this._scrollSourceDirty = true;
  };
  Scene.prototype._fiPreparedInvalidateFor = function (el) {
    var pending = this._fxPreparedFrame;
    if (!pending || !pending.masks || !pending.masks.length) return;
    for (var i = 0; i < pending.masks.length; i++) {
      if (pending.masks[i].el === el) pending.masks[i].stale = true;
    }
  };
  Scene.prototype._fxClearHeavyCache = function () {
    if (this._scrollCache) {
      var self = this;
      this._scrollCache.forEach(function (snap) {
        self._fxReleaseCanvas(snap);
      });
      this._scrollCache.clear();
    }
    this._scrollCachePixels = 0;
  };
  Scene.prototype._invalidateScrollCache = function () {
    this._clearScrollMasks();
    var outNow = this.vendor && this.vendor.scrollOutput;
    if (outNow && outNow.style) outNow.style.visibility = 'hidden';
    this._fxPreparedFrame = null;
    this._fxConfirmedFrame = null;
    this.vendor.scrollEpoch = (this.vendor.scrollEpoch || 0) + 1;
    this._fxClearHeavyCache();
    this._scrollCache = new Map();
    this._fxClearRuns();
    this._scrollSnapshotEls = new Set();
    this._scrollSnapshotFailed = new Set();
    this._fxFailures = new Map();
    this._scrollBlockGen = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._scrollStyleCache = new WeakMap();
    this._scrollBlocks = [];
    this._fxTargets = [];
    this._fxIndex = new Map();
    this._scrollHeadings = [];
    this._scrollBlocksDirty = true;
    this._scrollSourceDirty = true;
    this._cancelScrollPrewarm();
    if (this._scrollMutationTimer) { clearTimeout(this._scrollMutationTimer); this._scrollMutationTimer = 0; }
    this._bumpLayoutRevision();
  };

  Scene.prototype._fxClearSourceCanvas = function () {
    var src = this.vendor.scrollSource;
    if (!src) return;
    try {
      var ctx = src.getContext('2d');
      if (ctx && src.width && src.height) {
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.clearRect(0, 0, src.width, src.height);
      }
    } catch (e) {}
  };

  function fxRectHasVisiblePart(x, y, w, h, holes) {
    if (w <= 0 || h <= 0) return false;
    var samples = [
      [x + w / 2, y + h / 2],
      [x + w * 0.15, y + h * 0.15],
      [x + w * 0.85, y + h * 0.15],
      [x + w * 0.15, y + h * 0.85],
      [x + w * 0.85, y + h * 0.85]
    ];
    for (var s = 0; s < samples.length; s++) {
      var px = samples[s][0], py = samples[s][1];
      var covered = false;
      for (var h = holes ? holes.length - 1 : -1; h >= 0; h--) {
        var r = holes[h];
        if (px >= r.x && px <= r.x + r.w && py >= r.y && py <= r.y + r.h) {
          covered = true; break;
        }
      }
      if (!covered) return true;
    }
    return false;
  }
  function fxLayerHasVisibleCoverage(op, sw, sh, holes) {
    var snap = op.snap;
    if (!snap || snap.__ncInk !== true) return false;
    var cov = snap.__ncCoverage;
    if (!cov || !cov.cells || !cov.cells.length) return true;
    var cssW = snap.__ncCssW || op.r.width || 1;
    var cssH = snap.__ncCssH || op.r.height || 1;
    var cells = cov.cells;
    for (var i = 0; i < cells.length; i++) {
      var c = cells[i];
      var cx0 = op.dx + (c.x / cssW) * op.dw;
      var cy0 = op.dy + (c.y / cssH) * op.dh;
      var cw = Math.max(0.5, (c.w / cssW) * op.dw);
      var chh = Math.max(0.5, (c.h / cssH) * op.dh);
      if (cx0 + cw <= 0 || cy0 + chh <= 0 || cx0 >= sw || cy0 >= sh) continue;
      var vx = Math.max(0, cx0), vy = Math.max(0, cy0);
      var vw = Math.min(sw, cx0 + cw) - vx;
      var vh = Math.min(sh, cy0 + chh) - vy;
      if (vw <= 0 || vh <= 0) continue;
      if (fxRectHasVisiblePart(vx, vy, vw, vh, holes)) return true;
    }
    return false;
  }

  Scene.prototype._fxDropConfirmedVisual = function () {
    this._clearScrollMasks();
    var out = this.vendor.scrollOutput;
    if (out && out.style) out.style.visibility = 'hidden';
    this._fxConfirmedFrame = null;
    this._fxConfirmedRowsAssembled = false;
  };
  Scene.prototype._fxRequestScrollFrame = function () {
    this._scrollSourceDirty = true;
    var eng = this.vendor.scrollEngine;
    if (eng && eng.invalidateSource) {
      try { eng.invalidateSource(); } catch (eInv2) {}
    }
    if (eng && eng.poke) {
      try { eng.poke(); } catch (ePk3) {}
    }
  };

  Scene.prototype._updateScrollSource = function (force) {
    var out = this.vendor.scrollOutput;
    var src = this.vendor.scrollSource;
    var scroller = this.vendor.scrollHost;
    if (!out || !src || !scroller || !this.vendor.scrollEngine) return null;
    if (this.reduced || this._mode() === 'off') return null;
    if (!this._fxMetrics) this._fxMetrics = { hits: 0, misses: 0, exact: 0, fast: 0 };
    var now = nowMs();
    var topNow = Number(scroller.scrollTop) || 0;
    var leftNow = Number(scroller.scrollLeft) || 0;
    var widthNow = Math.max(1, Number(scroller.clientWidth) || 1);
    var heightNow = Math.max(1, Number(scroller.clientHeight) || 1);
    var dprNow = window.devicePixelRatio || 1;
    var srNow = null;
    try { srNow = scroller.getBoundingClientRect(); } catch (eSr) { srNow = null; }
    if (!srNow) return null;
    var vpNow = this._scrollViewport;
    if (!vpNow || Math.abs(srNow.left - vpNow.rawLeft) > 0.01 ||
        Math.abs(srNow.top - vpNow.rawTop) > 0.01 ||
        Math.abs(srNow.width - vpNow.rawWidth) > 0.01 ||
        Math.abs(srNow.height - vpNow.rawHeight) > 0.01 ||
        Math.round(widthNow) !== Math.round(vpNow.width) ||
        Math.round(heightNow) !== Math.round(vpNow.height) ||
        vpNow.dpr !== dprNow) {
      this._layoutScrollViewport();
      vpNow = this._scrollViewport;
      this._scrollSourceDirty = true;
    }
    var z = scrollZones(heightNow);
    var prevTop = this._fxFrame ? this._fxFrame.scrollTop : topNow;
    this._fxFrame = { scrollTop: topNow, z: z };
    this._scrollViewport.scrollTop = topNow;
    this._scrollViewport.scrollLeft = leftNow;
    if (Math.abs(topNow - prevTop) > 0.001) {
      this._fxScrollDir = topNow > prevTop ? 1 : -1;
    }
    if (topNow !== this._scrollSourceTop) {
      this._scrollSourceTop = topNow;
      this._scrollSourceDirty = true;
    }
    var overlayVisible = !!this._scrollOverlayVisible;
    var existing = this._fxPreparedFrame;
    if (!force && existing && existing.valid &&
        sameScrollFrame(existing, this) && !this._scrollSourceDirty) {
      return existing;
    }
    if (this._scrollViewport) {
      var vleft = this._scrollViewport.left;
      var vtop = this._scrollViewport.top;
      var vwid = this._scrollViewport.width;
      var zr = fxZoneRectsFor({ left: vleft, top: vtop, width: vwid }, z);
      this._fxZoneRects = { top: zr.top, bottom: zr.bottom,
        topEdge: vtop, height: heightNow, z: z };
    }
    if (this._fxConfirmedFrame && !sameScrollFrame(this._fxConfirmedFrame, this)) {
      this._fxDropConfirmedVisual();
    }
    this._scrollSourceAt = now;
    this._scrollSourceDirty = false;
    var scrollHeight = Math.max(1, Number(scroller.scrollHeight) || heightNow);
    // Compact anchored surface reserve: keep a native-scroll band around the
    // viewport without filling/uploading a full extra viewport of GPU pixels.
    var margin = Math.max(1, Math.round(heightNow * 0.1));
    var desiredH = heightNow + 2 * margin;
    var surfaceHeight = Math.max(1, Math.min(scrollHeight, desiredH));
    if (surfaceHeight < 1) surfaceHeight = Math.max(1, Math.min(scrollHeight, heightNow));
    var maxSurfTop = Math.max(0, scrollHeight - surfaceHeight);
    var surfDocTop = Math.max(0, Math.min(topNow - margin, maxSurfTop));
    if (scrollHeight <= heightNow + 2 * margin) surfDocTop = 0;
    var surfaceWidth = Math.max(1, widthNow);
    var surfClientLeft = Number(srNow.left) + (Number(scroller.clientLeft) || 0) - leftNow;
    var surfClientTop = Number(srNow.top) + (Number(scroller.clientTop) || 0) +
      surfDocTop - topNow;
    var budgetScale = this._budget.scroll >= 2 ? 0.55 : (this._budget.scroll >= 1 ? 0.75 : 1);
    var maxSourcePx = 2400000;
    var maxSourceW = 1920;
    var ratio = surfaceHeight / Math.max(1, surfaceWidth);
    var sw = Math.max(120, Math.min(maxSourceW,
      Math.round(surfaceWidth * dprNow * budgetScale)));
    var sh = Math.max(80, Math.round(sw * ratio));
    if (sw * sh > maxSourcePx) {
      var k = Math.sqrt(maxSourcePx / (sw * sh));
      sw = Math.max(120, Math.round(sw * k));
      sh = Math.max(80, Math.round(sw * ratio));
    }
    if (src.width !== sw || src.height !== sh) {
      src.width = sw; src.height = sh;
    }
    var sx = sw / Math.max(1, surfaceWidth);
    var sy = sh / Math.max(1, surfaceHeight);
    var viewTop = Number(srNow.top) + (Number(scroller.clientTop) || 0);
    var selRange = null;
    try {
      var sel = window.getSelection ? window.getSelection() : null;
      if (sel && !sel.isCollapsed && sel.rangeCount) selRange = sel.getRangeAt(0);
    } catch (eSel) {}
    var candidates = this._fxQueryTargets(topNow - z.pad - 8, topNow + heightNow + z.pad + 8);
    var ops = [];
    for (var i = 0; i < candidates.length; i++) {
      var record = candidates[i];
      var el = record.el;
      if (!el || !el.isConnected) continue;
      if (selRange && typeof selRange.intersectsNode === 'function') {
        try { if (selRange.intersectsNode(el)) continue; } catch (eSelHit) {}
      }
      var r = fxRecordRect(record);
      if (!r || r.width < 0.5 || r.height < 0.5) continue;
      if (r.bottom < srNow.top - 4 || r.top > srNow.bottom + 4) continue;
      if (!touchesZone(r, viewTop, z)) continue;
      var exact = this._scrollCache ? this._scrollCache.get(record.key) : null;
      if (exact && exact.__ncContentShape === 'snapshot' &&
          typeof exact.__ncCssW === 'number' && typeof exact.__ncCssH === 'number' &&
          (Math.abs(r.width - exact.__ncCssW) > 1.0 ||
           Math.abs(r.height - exact.__ncCssH) > 1.0)) {
        this._invalidateScrollBlock(el);
        if (this._scrollSettling === true) this._scheduleScrollPrewarm(30);
        exact = null;
      }
      var snap = chooseScrollRaster(this, el, r, exact, record.role);
      if (!snap) {
        snap = this._fxEnsureFastRaster(record, el, r);
        if (!snap) {
          this._fxMetrics.misses++;
          continue;
        }
        this._fxMetrics.hits++;
        this._fxMetrics.fast++;
      } else {
        this._fxMetrics.hits++;
        if (snap === exact) this._fxMetrics.exact++;
        else this._fxMetrics.fast++;
      }
      ops.push({ el: el, r: r, snap: snap, record: record });
    }
    ops.sort(function (a, b) {
      var da = a.record.domOrder || 0, db = b.record.domOrder || 0;
      if (da !== db) return da - db;
      var la = a.record.layerOrder || 0, lb = b.record.layerOrder || 0;
      if (la !== lb) return la - lb;
      return (a.record.nodeId || 0) - (b.record.nodeId || 0);
    });
    var holes = [];
    var snodes = this._scrollSensitiveNodes || [];
    for (var si = 0; si < snodes.length; si++) {
      var sn = snodes[si];
      if (!sn || !sn.isConnected) continue;
      var srect = null;
      try { srect = sn.getBoundingClientRect(); } catch (eS) { srect = null; }
      if (!srect || srect.width < 1 || srect.height < 1) continue;
      if (srect.bottom < srNow.top || srect.top > srNow.bottom) continue;
      holes.push({
        x: (srect.left - surfClientLeft) * sx - 1,
        y: (srect.top - surfClientTop) * sy - 1,
        w: srect.width * sx + 2, h: srect.height * sy + 2
      });
    }
    var reveals = (this.vendor.revealItems || []).map(function (it) {
      var rr = it.target && it.target.getBoundingClientRect ? it.target.getBoundingClientRect() : null;
      if (!rr) return null;
      return {
        x: (rr.left - surfClientLeft) * sx - 1,
        y: (rr.top - surfClientTop) * sy - 1,
        w: rr.width * sx + 2, h: rr.height * sy + 2
      };
    }).filter(Boolean);
    for (var rv = 0; rv < reveals.length; rv++) holes.push(reveals[rv]);
    var ctx = src.getContext('2d');
    if (!ctx) {
      this._clearScrollMasks();
      this._hideScrollOverlay();
      this._fxPreparedFrame = null;
      return null;
    }
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, sw, sh);
    var drawn = [];
    for (var di = 0; di < ops.length; di++) {
      var op = ops[di];
      if (!op.snap || op.snap.__ncInk !== true) continue;
      var capScale = op.snap.__ncCaptureScale;
      if (!isFinite(capScale) || capScale <= 0) capScale = 1;
      var yOff = (typeof op.snap.__ncCssYOffset === 'number') ? op.snap.__ncCssYOffset : 0;
      op.dx = (op.r.left - surfClientLeft) * sx;
      op.dy = (op.r.top - surfClientTop - yOff) * sy;
      op.dw = (op.snap.width / capScale) * sx;
      op.dh = (op.snap.height / capScale) * sy;
      if (op.dw < 0.5 || op.dh < 0.5) continue;
      var ix0 = Math.max(0, op.dx);
      var iy0 = Math.max(0, op.dy);
      var ix1 = Math.min(sw, op.dx + op.dw);
      var iy1 = Math.min(sh, op.dy + op.dh);
      if (ix1 - ix0 < 0.5 || iy1 - iy0 < 0.5) continue;
      var drawnOk = false;
      try {
        ctx.drawImage(op.snap, 0, 0, op.snap.width, op.snap.height,
          op.dx, op.dy, op.dw, op.dh);
        drawnOk = true;
      } catch (eDraw) {}
      if (drawnOk) drawn.push(op);
    }
    ctx.globalCompositeOperation = 'destination-out';
    ctx.fillStyle = '#000';
    ctx.globalAlpha = 1;
    for (var p = 0; p < holes.length; p++) {
      ctx.fillRect(holes[p].x, holes[p].y, holes[p].w, holes[p].h);
    }
    ctx.globalCompositeOperation = 'source-over';
    var maskList = [];
    if (overlayVisible) {
      for (var mi = 0; mi < drawn.length; mi++) {
        var mop = drawn[mi];
        var mrec = mop.record;
        var mel = mop.el;
        if (!mel || !mel.isConnected) continue;
        if (mop.snap.__ncInk !== true) continue;
        if (mop.snap.__ncRole && mop.snap.__ncRole !== mrec.role) continue;
        if (!fxLayerHasVisibleCoverage(mop, sw, sh, holes)) continue;
        maskList.push({
          el: mel,
          role: mrec.role,
          key: mrec.key,
          value: mrec.role === 'text' && mrec.textAll ? 'all' : '1',
          gen: this._scrollBlockGeneration(mel),
          epoch: this.vendor.scrollEpoch || 0
        });
      }
    } else if (this._scrollMaskedEls && this._scrollMaskedEls.length) {
      this._clearScrollMasks();
    }
    // Write overlay geometry only after all rectangle reads in this frame:
    // mutating inline style before measurement forces a fresh layout on every
    // scroll frame. Size/position changes are coalesced and top updates only
    // when the anchored document offset actually changes.
    var styleKey = surfaceWidth + 'x' + surfaceHeight;
    if (this._fxOutStyleKey !== styleKey) {
      this._fxOutStyleKey = styleKey;
      out.style.position = 'absolute';
      out.style.left = '0px';
      out.style.width = surfaceWidth + 'px';
      out.style.height = surfaceHeight + 'px';
      out.style.zIndex = '31';
      out.style.clipPath = 'none';
    }
    if (out.style.top !== surfDocTop + 'px') {
      out.style.top = surfDocTop + 'px';
    }
    if (this._scrollTail) {
      var tailH = Math.min(scrollHeight, heightNow * 3);
      var tailKey = String(tailH);
      if (this._fxTailHeightKey !== tailKey) {
        this._fxTailHeightKey = tailKey;
        this._scrollTail.style.height = tailH + 'px';
      }
    }
    this._fxFrameSeq = (this._fxFrameSeq || 0) + 1;
    var prepared = {
      id: this._fxFrameSeq,
      frameId: this._fxFrameSeq,
      valid: true,
      host: scroller,
      epoch: this.vendor.scrollEpoch || 0,
      layoutRevision: this.layoutRevision,
      top: topNow,
      left: leftNow,
      width: widthNow,
      height: heightNow,
      dpr: dprNow,
      z: z,
      zones: this._fxZoneRects,
      sr: { left: srNow.left, top: srNow.top, width: srNow.width, height: srNow.height },
      scrollTop: topNow,
      clientHeight: heightNow,
      clientWidth: widthNow,
      scrollHeight: scrollHeight,
      surfaceWidth: surfaceWidth,
      surfaceHeight: surfaceHeight,
      surfaceDocTop: surfDocTop,
      maxX: 1,
      surface: {
        docTop: surfDocTop, docLeft: 0, width: surfaceWidth, height: surfaceHeight,
        leftCss: 0, topCss: surfDocTop,
        clientLeft: surfClientLeft, clientTop: surfClientTop, margin: margin
      },
      masks: maskList,
      source: { width: sw, height: sh, sx: sx, sy: sy },
      preparedAt: now
    };
    this._fxPreparedFrame = prepared;
    if (this.vendor.scrollEngine.invalidateSource) {
      try { this.vendor.scrollEngine.invalidateSource(); } catch (eInv) {}
    }
    return prepared;
  };

  Scene.prototype._fxConfirmScrollFrame = function (frameId, info) {
    var pending = this._fxPreparedFrame;
    if (info && info.ok === false) {
      // No valid frame at all (beforeFrame returned null / no-frame): the
      // stale visible overlay and masks must be dropped immediately.
      if (frameId == null) {
        this._fxDropConfirmedVisual();
        this._fxPreparedFrame = null;
        this._fxClearSourceCanvas();
        return;
      }
      // Only the current prepared frame may clear output; stale callbacks from
      // an older frame must not erase a newer confirmed frame.
      if (!pending || pending.id !== frameId) return;
      this._clearScrollMasks();
      this._hideScrollOverlay();
      this._fxPreparedFrame = null;
      this._fxConfirmedFrame = null;
      this._fxConfirmedRowsAssembled = false;
      this._fxClearSourceCanvas();
      this._fxRequestScrollFrame();
      return;
    }
    if (!pending || pending.id !== frameId) return;
    if (!this.vendor.scrollHost || !this._scrollOverlayVisible) {
      this._clearScrollMasks();
      return;
    }
    if (pending.epoch !== (this.vendor.scrollEpoch || 0)) {
      this._fxDropConfirmedVisual();
      this._fxPreparedFrame = null;
      this._fxRequestScrollFrame();
      return;
    }
    if (!sameScrollFrame(pending, this)) {
      this._fxDropConfirmedVisual();
      this._fxPreparedFrame = null;
      this._fxRequestScrollFrame();
      return;
    }
    var next = [];
    var masks = pending.masks || [];
    for (var i = 0; i < masks.length; i++) {
      var m = masks[i];
      if (!m || m.stale) continue;
      var el = m.el;
      if (!el || !el.isConnected) continue;
      if (this._scrollBlockGeneration(el) !== m.gen) continue;
      next.push(m);
    }
    this._fxApplyMaskDiff(next);
    var out = this.vendor.scrollOutput;
    if (out && out.style) out.style.visibility = 'visible';
    if (this.root && this.root.setAttribute) {
      this.root.setAttribute('data-scroll-effect', '1');
    }
    this._fxConfirmedFrame = pending;
    this._fxConfirmedRowsAssembled = !!(info && info.rowsAssembled);
    if (this._fxConfirmedRowsAssembled && this._scrollSettling) {
      this._fxFinishScrollSettle();
    }
  };

  Scene.prototype._scrollRowTarget = function (docY, prepared) {
    var f = prepared && prepared.z && prepared.top != null
      ? { scrollTop: prepared.top, z: prepared.z }
      : this._fxFrame;
    if (!f || !f.z || this.reduced) return 1;
    if (this._scrollSettling) {
      if (!this._fxSettleStart) return 1;
      var st = Math.max(0, Math.min(1,
        (nowMs() - this._fxSettleStart) / (this._fxSettleDur || 220)));
      if (st >= 1) return 1;
      var edge = scrollStrength(docY - f.scrollTop, f.z);
      var e = st * st * (3 - 2 * st);
      return edge + (1 - edge) * e;
    }
    return scrollStrength(docY - f.scrollTop, f.z);
  };

  Scene.prototype._scheduleScrollStyleInvalidation = function () {
    var self = this;
    if (this._scrollStyleTimer) clearTimeout(this._scrollStyleTimer);
    this._scrollStyleTimer = setTimeout(function () {
      self._scrollStyleTimer = 0;
      if (!self.vendor.scrollHost) return;
      self._scrollStyleCache = new WeakMap();
      self._scrollBlocksDirty = true;
      self._invalidateScrollCache();
      self._layoutScrollViewport();
      self._buildScrollBlocks();
      self._scrollSourceDirty = true;
      self._updateScrollSource(true);
      self._scheduleScrollPrewarm(30);
    }, 120);
  };

  Scene.prototype.attachScroll = function (elements) {
    var self = this;
    var scroller = this._scrollScroller();
    if (!scroller) {
      this.detachScroll();
      return;
    }
    if (this.vendor.scrollHost === scroller && this.vendor.scrollEngine) {
      // Same scroller: refresh safe cache for new route/data, keep engine phase.
      this._invalidateScrollCache();
      this._scrollSettling = true;
      this._fxSettleStart = 0;
      this._hideScrollOverlay();
      this._scrollSourceTop = null;
      this._scrollBuiltTop = null;
      this._fxLastScrollTop = scroller.scrollTop || 0;
      this._layoutScrollViewport();
      this._buildScrollBlocks();
      this._scrollSourceDirty = true;
      this._updateScrollSource(true);
      this._scheduleScrollPrewarm(0);
      return;
    }
    this.detachScroll();
    this.scrollEls = [];
    if (this.reduced || this._mode() === 'off') return;
    if (!window.NeuralVendor || !window.NeuralVendor.hasCanvasUI ||
        !window.NeuralVendor.hasCanvasUI()) return;
    this.scrollHost = scroller;
    this.vendor.scrollHost = scroller;
    this.vendor.scrollEpoch = (this.vendor.scrollEpoch || 0) + 1;
    this._lastScrollTop = scroller.scrollTop || 0;
    this._fxLastScrollTop = scroller.scrollTop || 0;
    var out = document.createElement('canvas');
    out.className = 'nc-vendor-overlay nc-scroll-overlay';
    out.setAttribute('aria-hidden', 'true');
    out.style.cssText = 'position:absolute;left:0;top:0;z-index:31;pointer-events:none;display:block;visibility:hidden;';
    try { scroller.appendChild(out); } catch (eOut) { this.root.appendChild(out); }
    this.overlays.push(out);
    this.vendor.scrollOutput = out;
    this._fxOutStyleKey = null;
    // Keep the accepted short-route scroll range (the compact surface no
    // longer contributes its old full-height overflow) via a hidden private
    // 0.5px tail; it is never captured, masked, focused or announced.
    var tail = document.createElement('div');
    tail.className = 'nc-scroll-overlay-tail';
    tail.setAttribute('aria-hidden', 'true');
    tail.setAttribute('data-fx-private', '1');
    tail.style.cssText = 'position:absolute;left:0;top:0;width:0.5px;height:0;pointer-events:none;visibility:hidden;';
    try { scroller.appendChild(tail); } catch (eTail) { tail = null; }
    this._scrollTail = tail;
    this._fxTailHeightKey = null;
    var src = document.createElement('canvas');
    this.vendor.scrollSource = src;
    this._scrollCache = new Map();
    this._scrollCachePixels = 0;
    this._fxClearRuns();
    this._fxFailures = new Map();
    this._fxPreparedFrame = null;
    this._fxConfirmedFrame = null;
    this._fxSettleStart = 0;
    this._fxKeys = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._fxMaskLayers = new Map();
    this._scrollMaskedEls = [];
    this._bumpLayoutRevision();
    this._fxMetrics = { hits: 0, misses: 0, exact: 0, fast: 0 };
    this._fxTargets = [];
    this._fxIndex = new Map();
    this._fxTargetIds = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._scrollSnapshotEls = new Set();
    this._scrollSnapshotFailed = new Set();
    this._fxFailures = new Map();
    this._fxKeys = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._fxMaskLayers = new Map();
    this._scrollMaskedEls = [];
    this._scrollBlockGen = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._scrollCaptureSeq = (this._scrollCaptureSeq || 0) + 1;
    this._scrollCapturing = false;
    this._scrollStyleCache = new WeakMap();
    this._scrollBlocksDirty = true;
    this._scrollSettling = true;
    this._scrollSourceTop = scroller.scrollTop || 0;
    this._scrollBuiltTop = null;
    this._layoutScrollViewport();
    this._buildScrollBlocks();
    try {
      this.vendor.scrollEngine = NeuralVendor.createParticleScroll({
        source: src, content: scroller, output: out, raster: true,
        coverAlpha: true,
        metrics: function () {
          return {
            scrollTop: scroller.scrollTop || 0,
            scrollHeight: Math.max(1, scroller.scrollHeight || 1),
            clientHeight: Math.max(1, scroller.clientHeight || self.cssH)
          };
        },
        rowTarget: function (y, prepared) {
          return self._scrollRowTarget(y, prepared);
        },
        beforeFrame: function () {
          if (!self.vendor.scrollHost) return null;
          return self._updateScrollSource(false);
        },
        onFrameConfirmed: function (frameId, info) {
          self._fxConfirmScrollFrame(frameId, info);
        }
      }, {
        // Content-shaped dust: tighter scatter keeps particles clustered to
        // their own text/card rows while they condense at the frontier;
        // brighter grains read over the dark theme but remain below overlays.
        density: 2.0,
        size: 2.0, spread: 26, gravity: 0.08, drift: 0.35, swirl: 9,
        stagger: 0.22, fade: 1.0, settle: 0.5, smoothing: 0.34,
        lagLimit: 12
      });
    } catch (e) { this.vendor.scrollEngine = null; }
    if (!this.vendor.scrollEngine) {
      if (out.parentNode) out.parentNode.removeChild(out);
      var oi = this.overlays.indexOf(out);
      if (oi >= 0) this.overlays.splice(oi, 1);
      this.vendor.scrollOutput = null;
      this.vendor.scrollSource = null;
      this.vendor.scrollHost = null;
      this.scrollHost = null;
      return;
    }
    var selfCtx = this;
    out.addEventListener('webglcontextlost', function (e) {
      e.preventDefault();
      selfCtx._scrollContextLost = true;
      selfCtx._clearScrollMasks();
      selfCtx._hideScrollOverlay();
      selfCtx._fxPreparedFrame = null;
      selfCtx._fxConfirmedFrame = null;
      selfCtx._fxClearSourceCanvas();
    }, false);
    out.addEventListener('webglcontextrestored', function () {
      selfCtx._scrollContextLost = false;
      // Rebuild the original engine without reloading the application.
      try { if (selfCtx.vendor.scrollEngine) selfCtx.vendor.scrollEngine.destroy(); } catch (e) {}
      selfCtx.vendor.scrollEngine = null;
      selfCtx.vendor.scroll = null;
      if (out.parentNode) out.parentNode.removeChild(out);
      var oi2 = selfCtx.overlays.indexOf(out);
      if (oi2 >= 0) selfCtx.overlays.splice(oi2, 1);
      selfCtx.vendor.scrollOutput = null;
      selfCtx.vendor.scrollSource = null;
      selfCtx.vendor.scrollHost = null;
      selfCtx.scrollHost = null;
      selfCtx.attachScroll();
    }, false);
    this.vendor.scroll = { block: scroller, engine: this.vendor.scrollEngine, alive: true };
    var onScroll = function () { self._onScroll(); };
    scroller.addEventListener('scroll', onScroll, { passive: true });
    this.scrollListeners.push([scroller, 'scroll', onScroll]);
    this._scrollResize = function () {
      self._scrollSourceTop = null;
      self._scrollBuiltTop = null;
      self._invalidateScrollCache();
      self._layoutScrollViewport();
      self._buildScrollBlocks();
      self._scrollSourceDirty = true;
      self._updateScrollSource(true);
      if (self.vendor.scrollEngine && self.vendor.scrollEngine.poke) {
        try { self.vendor.scrollEngine.poke(); } catch (ePoke) {}
      }
      self._scheduleScrollPrewarm(0);
    };
    window.addEventListener('resize', this._scrollResize, { passive: true });
    window.addEventListener('orientationchange', this._scrollResize, { passive: true });
    this._scrollResizeOrientation = true;
    if (typeof ResizeObserver === 'function') {
      this._scrollRo = new ResizeObserver(function () {
        if (!self.vendor.scrollHost) return;
        var r = null;
        try { r = self.vendor.scrollHost.getBoundingClientRect(); } catch (eRo) { r = null; }
        var vp = self._scrollViewport;
        if (!r || !vp) return;
        if (Math.abs(r.left - vp.rawLeft) > 0.5 || Math.abs(r.top - vp.rawTop) > 0.5 ||
            Math.abs(r.width - vp.rawWidth) > 0.5 || Math.abs(r.height - vp.rawHeight) > 0.5 ||
            Math.round(self.vendor.scrollHost.clientHeight || 0) !== vp.height) {
          self._scrollResize();
        }
      });
      try { this._scrollRo.observe(scroller); } catch (eRo2) {}
    }
    if (window.visualViewport && window.visualViewport.addEventListener) {
      this._scrollVisualViewportHandler = function () {
        if (self.vendor.scrollHost) self._scrollResize();
      };
      try {
        window.visualViewport.addEventListener('resize',
          this._scrollVisualViewportHandler, { passive: true });
      } catch (eVV) { this._scrollVisualViewportHandler = null; }
    }
    this._isScrollBlockEl = function (el) {
      var list = this._scrollBlocks || [];
      for (var bi = 0; bi < list.length; bi++) {
        if (list[bi] && list[bi].el === el) return true;
      }
      return false;
    };
    if (typeof MutationObserver === 'function') {
      this.vendor.scrollMo = new MutationObserver(function (muts) {
        if (!self.vendor.scrollHost) return;
        var affected = [];
        var structural = false;
        var globalInvalidate = false;
        var modalOpened = false;
        var sawRelevant = false;
        try {
          for (var mi = 0; mi < (muts ? muts.length : 0); mi++) {
            var mm = muts[mi];
            if (!mm) continue;
            var mt = mm.target;
            var node0 = mt && mt.nodeType === 1 ? mt : (mt && mt.parentElement ? mt.parentElement : null);
            // Own overlays, decorative ASCII heartbeat/pulse widgets and the
            // heartbeat tooltip are native raster holes/excluded layers. Their
            // 25fps text/class/style updates must never invalidate blocks or
            // reset the rebuild timer; ignore them before marking relevance.
            try {
              if (node0 && node0.closest && node0.closest(
                  '.nc-scroll-overlay, .nc-decrypt-overlay, .nc-ascii, .nc-ascii-recipe, ' +
                  '.nc-ascii-spinner, neural-ascii, .hb-wrap--ascii, .hb-tip')) continue;
            } catch (eOwnMut) {}
            if (mm.type === 'attributes' && mm.attributeName &&
                /^(data-fx-|data-nc-)/.test(mm.attributeName)) continue;
            if (mm.type === 'childList' && mm.addedNodes) {
              var onlyOverlay = mm.addedNodes.length > 0 && mm.removedNodes &&
                mm.removedNodes.length === 0;
              for (var aoi = 0; aoi < mm.addedNodes.length; aoi++) {
                var ano = mm.addedNodes[aoi];
                if (!(ano && ano.nodeType === 1 && ano.matches &&
                    ano.matches('.nc-scroll-overlay, .nc-decrypt-overlay'))) {
                  onlyOverlay = false; break;
                }
              }
              if (onlyOverlay) continue;
            }
            var target0 = mm.target;
            if (mm.type === 'attributes' && target0) {
              // html2canvas temporarily touches caret-color on form controls in
              // the live document while cloning; those are excluded holes and
              // must never invalidate the surrounding content snapshot.
              var ttag0 = String((target0.tagName || '')).toUpperCase();
              if (ttag0 === 'INPUT' || ttag0 === 'TEXTAREA' || ttag0 === 'SELECT' ||
                  ttag0 === 'OPTION' || target0.isContentEditable) continue;
              try {
                if (target0.closest && target0.closest(SCROLL_HOLE_SELECTOR)) continue;
              } catch (eSkip0) {}
            }
            sawRelevant = true;
            if (mm.type === 'childList' && mm.addedNodes && mm.addedNodes.length) {
              for (var an = 0; an < mm.addedNodes.length; an++) {
                var anode = mm.addedNodes[an];
                if (!anode || anode.nodeType !== 1) continue;
                try {
                  if ((anode.matches && anode.matches(
                      '.modal-backdrop,.palette-root,.model-task-drawer,.shop-modal,' +
                      '.model-connection-modal,.speech-fullscreen,[role="dialog"]')) ||
                      (anode.querySelector && anode.querySelector(
                      '.modal-backdrop,.palette-root,.model-task-drawer,.shop-modal,' +
                      '.model-connection-modal,.speech-fullscreen,[role="dialog"]'))) {
                    modalOpened = true;
                  }
                } catch (eModalNode) {}
              }
            }
            if (mm.type === 'childList' || mm.type === 'characterData' ||
                mm.type === 'attributes') {
              structural = true;
            }
            var target = mm.target;
            if (mm.type === 'attributes' && target) {
              // Keep the same hole check for any remaining attribute target.
              var ttag = String((target.tagName || '')).toUpperCase();
              if (ttag === 'INPUT' || ttag === 'TEXTAREA' || ttag === 'SELECT' ||
                  ttag === 'OPTION' || target.isContentEditable) continue;
              try {
                if (target.closest && target.closest(SCROLL_HOLE_SELECTOR)) continue;
              } catch (eSkip) {}
            }
            var node = target && target.nodeType === 1 ? target :
              (target && target.parentElement ? target.parentElement : null);
            var hit = null;
            var cur = node;
            while (cur && cur !== scroller) {
              if (self._isScrollBlockEl(cur)) { hit = cur; break; }
              cur = cur.parentElement;
            }
            if (hit) {
              if (affected.indexOf(hit) < 0) affected.push(hit);
            } else if (target === scroller ||
                (mm.type === 'childList' && target && target === scroller)) {
              globalInvalidate = true;
            } else if (mm.type === 'childList' && mm.addedNodes && mm.addedNodes.length) {
              // Added nodes outside known blocks can introduce a new block.
              globalInvalidate = true;
            }
          }
        } catch (eMut) { globalInvalidate = true; sawRelevant = true; }
        if (!sawRelevant) return;
        if (modalOpened) {
          self._settleScrollImmediate('modal');
        }
        // Immediate affected-block invalidation: stale percentages/labels
        // must not remain in an active raster layer; the live DOM shows the
        // new content until the affected snapshot is rebuilt.
        for (var ai = 0; ai < affected.length; ai++) {
          self._invalidateScrollBlock(affected[ai]);
        }
        if (globalInvalidate) self._invalidateScrollCache();
        if (affected.length || globalInvalidate) {
          self._scrollSourceDirty = true;
          if (self._scrollOverlayVisible ||
              (self.vendor.scrollEngine && !self._scrollSettling)) {
            try { self._updateScrollSource(true); } catch (eSrc) {}
            if (self.vendor.scrollEngine && self.vendor.scrollEngine.invalidateSource) {
              try { self.vendor.scrollEngine.invalidateSource(); } catch (eInv) {}
            }
            if (self.vendor.scrollEngine && self.vendor.scrollEngine.poke) {
              try { self.vendor.scrollEngine.poke(); } catch (ePk) {}
            }
          }
        }
        if (self._scrollMutationTimer) clearTimeout(self._scrollMutationTimer);
        var contentChanged = globalInvalidate;
        self._scrollMutationTimer = setTimeout(function () {
          self._scrollMutationTimer = 0;
          if (!self.vendor.scrollHost) return;
          self._scrollStyleCache = new WeakMap();
          self._scrollBuiltTop = null;
          self._scrollSourceTop = null;
          if (contentChanged) {
            self._invalidateScrollCache();
            self._scrollBlocksDirty = true;
            self._buildScrollBlocks();
          } else if (affected.length) {
            for (var ari = 0; ari < affected.length; ari++) {
              self._fxReindexSubtree(affected[ari]);
            }
          } else {
            self._scrollBlocksDirty = true;
            self._buildScrollBlocks();
          }
          self._scrollSourceDirty = true;
          self._updateScrollSource(true);
          self._scheduleScrollPrewarm((affected.length || structural) ? 30 : 80);
        }, 140);
      });
      try {
        this.vendor.scrollMo.observe(scroller, {
          childList: true, subtree: true, characterData: true,
          attributes: true, attributeFilter: ['class', 'style', 'hidden', 'disabled', 'open', 'inert']
        });
      } catch (eMo) {}
    }
    // Theme / font-size / font-load changes affect captured text metrics and
    // theme colors across the whole scroller; observe once and invalidate the
    // prepared cache (never rebuild blocks inside scroll frames).
    if (typeof MutationObserver === 'function' && document.documentElement) {
      this._scrollThemeMo = new MutationObserver(function () {
        self._scheduleScrollStyleInvalidation();
      });
      try {
        this._scrollThemeMo.observe(document.documentElement, {
          attributes: true,
          attributeFilter: ['class', 'style', 'data-theme', 'data-mode',
            'data-font-scale', 'data-neural-ui']
        });
        if (document.body) {
          this._scrollThemeMo.observe(document.body, {
            attributes: true,
            attributeFilter: ['class', 'style', 'data-theme', 'data-mode',
              'data-font-scale']
          });
        }
      } catch (eThemeMo) {}
    }
    if (document.fonts) {
      this._scrollFontToken = (this._scrollFontToken || 0) + 1;
      var fontToken = this._scrollFontToken;
      this._scrollFontHandler = function () {
        if (fontToken !== self._scrollFontToken) return;
        self._scheduleScrollStyleInvalidation();
      };
      try {
        if (document.fonts.addEventListener) {
          document.fonts.addEventListener('loadingdone', this._scrollFontHandler);
        }
      } catch (eFontEv) {}
      try {
        if (document.fonts.ready && typeof document.fonts.ready.then === 'function' &&
            document.fonts.status !== 'loaded') {
          document.fonts.ready.then(function () {
            if (fontToken === self._scrollFontToken) {
              self._scheduleScrollStyleInvalidation();
            }
          });
        }
      } catch (eFontReady) {}
    }
    try {
      if (window.matchMedia) {
        this._scrollSchemeQuery = window.matchMedia('(prefers-color-scheme: dark)');
        this._scrollSchemeHandler = function () {
          self._scheduleScrollStyleInvalidation();
        };
        if (this._scrollSchemeQuery.addEventListener) {
          this._scrollSchemeQuery.addEventListener('change', this._scrollSchemeHandler);
        } else if (this._scrollSchemeQuery.addListener) {
          this._scrollSchemeQuery.addListener(this._scrollSchemeHandler);
        }
      }
    } catch (eScheme) {}
    this._fxBlurHandler = function () {
      if (self.vendor.scrollHost) self._settleScrollImmediate('blur');
    };
    window.addEventListener('blur', this._fxBlurHandler);
    this._fxSelectionHandler = function () {
      if (!self.vendor.scrollHost) return;
      var sels = null;
      try { sels = window.getSelection ? window.getSelection() : null; } catch (eSel0) {}
      if (!sels || sels.isCollapsed) return;
      if (self._scrollOverlayVisible ||
          (self._scrollMaskedEls && self._scrollMaskedEls.length)) {
        self._settleScrollImmediate('selection');
      }
    };
    document.addEventListener('selectionchange', this._fxSelectionHandler);
    if (typeof MutationObserver === 'function' && document.body) {
      this._scrollBodyMo = new MutationObserver(function (muts) {
        if (!self.vendor.scrollHost) return;
        for (var bi0 = 0; bi0 < (muts ? muts.length : 0); bi0++) {
          var mm0 = muts[bi0];
          if (!mm0 || mm0.type !== 'childList' || !mm0.addedNodes) continue;
          for (var bi1 = 0; bi1 < mm0.addedNodes.length; bi1++) {
            var ad = mm0.addedNodes[bi1];
            if (!ad || ad.nodeType !== 1) continue;
            try {
              if ((ad.matches && ad.matches(
                  '.modal-backdrop,.palette-root,.model-task-drawer,.shop-modal,' +
                  '.model-connection-modal,.speech-fullscreen,[role="dialog"]')) ||
                  (ad.querySelector && ad.querySelector(
                  '.modal-backdrop,.palette-root,.model-task-drawer,.shop-modal,' +
                  '.model-connection-modal,.speech-fullscreen,[role="dialog"]'))) {
                self._settleScrollImmediate('modal');
                return;
              }
            } catch (eMod) {}
          }
        }
      });
      try { this._scrollBodyMo.observe(document.body, { childList: true }); }
      catch (eBodyMo) { this._scrollBodyMo = null; }
    }
    this._updateScrollSource(true);
    this._scheduleScrollPrewarm(0);
  };

  Scene.prototype.detachScroll = function () {
    this._cancelScrollPrewarm();
    if (this._scrollMutationTimer) { clearTimeout(this._scrollMutationTimer); this._scrollMutationTimer = 0; }
    if (this._scrollRaf) { cancelAnimationFrame(this._scrollRaf); this._scrollRaf = 0; }
    if (this._scrollSettleTimer) { clearTimeout(this._scrollSettleTimer); this._scrollSettleTimer = 0; }
    if (this._scrollHideTimer) { clearTimeout(this._scrollHideTimer); this._scrollHideTimer = 0; }
    if (this.vendor.scrollMo) {
      try { this.vendor.scrollMo.disconnect(); } catch (e) {}
      this.vendor.scrollMo = null;
    }
    if (this._scrollStyleTimer) {
      clearTimeout(this._scrollStyleTimer);
      this._scrollStyleTimer = 0;
    }
    if (this._scrollThemeMo) {
      try { this._scrollThemeMo.disconnect(); } catch (eTh) {}
      this._scrollThemeMo = null;
    }
    if (this._scrollFontHandler && document.fonts && document.fonts.removeEventListener) {
      try { document.fonts.removeEventListener('loadingdone', this._scrollFontHandler); } catch (eFh) {}
    }
    this._scrollFontHandler = null;
    this._scrollFontToken = (this._scrollFontToken || 0) + 1;
    if (this._scrollSchemeQuery && this._scrollSchemeHandler) {
      try {
        if (this._scrollSchemeQuery.removeEventListener) {
          this._scrollSchemeQuery.removeEventListener('change', this._scrollSchemeHandler);
        } else if (this._scrollSchemeQuery.removeListener) {
          this._scrollSchemeQuery.removeListener(this._scrollSchemeHandler);
        }
      } catch (eSh) {}
    }
    this._scrollSchemeQuery = null;
    this._scrollSchemeHandler = null;
    if (this._fxBlurHandler) {
      window.removeEventListener('blur', this._fxBlurHandler);
      this._fxBlurHandler = null;
    }
    if (this._fxSelectionHandler) {
      document.removeEventListener('selectionchange', this._fxSelectionHandler);
      this._fxSelectionHandler = null;
    }
    if (this._scrollBodyMo) {
      try { this._scrollBodyMo.disconnect(); } catch (eBodyD) {}
      this._scrollBodyMo = null;
    }
    this._scrollBlocksDirty = true;
    if (this.vendor.scrollObserver) {
      try { this.vendor.scrollObserver.disconnect(); } catch (e) {}
      this.vendor.scrollObserver = null;
    }
    if (this._scrollResize) {
      window.removeEventListener('resize', this._scrollResize);
      if (this._scrollResizeOrientation) {
        window.removeEventListener('orientationchange', this._scrollResize);
      }
      this._scrollResize = null;
      this._scrollResizeOrientation = false;
    }
    if (this._scrollRo) {
      try { this._scrollRo.disconnect(); } catch (eRoD) {}
      this._scrollRo = null;
    }
    if (this._scrollVisualViewportHandler && window.visualViewport &&
        window.visualViewport.removeEventListener) {
      try {
        window.visualViewport.removeEventListener('resize',
          this._scrollVisualViewportHandler);
      } catch (eVVd) {}
      this._scrollVisualViewportHandler = null;
    }
    this._clearScrollMasks();
    this._scrollOverlayVisible = false;
    if (this.root && this.root.removeAttribute) {
      this.root.removeAttribute('data-scroll-effect');
    }
    this._fxZoneRects = null;
    this._fxFrame = null;
    this._fxPreparedFrame = null;
    this._fxSettleStart = 0;
    this._fxLastScrollTop = null;
    this._fxClearRuns();
    this._fxTargets = [];
    this._fxIndex = new Map();
    this.vendor.scrollEpoch = (this.vendor.scrollEpoch || 0) + 1;
    if (this.vendor.scrollEngine) {
      try { this.vendor.scrollEngine.destroy(); } catch (e2) {}
      this.vendor.scrollEngine = null;
    }
    this.vendor.scroll = null;
    if (this.vendor.scrollOutput) {
      if (this.vendor.scrollOutput.parentNode) this.vendor.scrollOutput.parentNode.removeChild(this.vendor.scrollOutput);
      var oi = this.overlays.indexOf(this.vendor.scrollOutput);
      if (oi >= 0) this.overlays.splice(oi, 1);
      this.vendor.scrollOutput = null;
    }
    if (this._scrollTail) {
      if (this._scrollTail.parentNode) this._scrollTail.parentNode.removeChild(this._scrollTail);
      this._scrollTail = null;
      this._fxTailHeightKey = null;
    }
    if (this.vendor.scrollSource) {
      this.vendor.scrollSource.width = 0;
      this.vendor.scrollSource.height = 0;
      this.vendor.scrollSource = null;
    }
    this._fxClearHeavyCache();
    this._scrollCache = new Map();
    this._scrollCachePixels = 0;
    this._scrollSnapshotEls = new Set();
    this._scrollSnapshotFailed = new Set();
    this._fxFailures = new Map();
    this._fxMaskLayers = new Map();
    this._scrollBlockGen = typeof WeakMap === 'function' ? new WeakMap() : null;
    this._scrollCaptureSeq = (this._scrollCaptureSeq || 0) + 1;
    this._scrollCapturing = false;
    this._scrollBlocks = [];
    this._scrollHeadings = [];
    this._scrollBuiltTop = null;
    this._scrollSourceTop = null;
    this.vendor.scrollHost = null;
    this.scrollHost = null;
    this.scrollEls = [];
    for (var i = 0; i < this.scrollListeners.length; i++) {
      var l = this.scrollListeners[i];
      try { l[0].removeEventListener(l[1], l[2]); } catch (e3) {}
    }
    this.scrollListeners = [];
    if (this._transitionOwner === 'scroll') this._transitionOwner = null;
  };

  Scene.prototype._showScrollOverlay = function () {
    var out = this.vendor.scrollOutput;
    if (!out) return;
    if (this._scrollClipTop == null) this._layoutScrollViewport();
    this._scrollOverlayVisible = true;
    if (this.root && this.root.setAttribute) {
      this.root.setAttribute('data-scroll-effect', '1');
    }
    out.style.clipPath = 'none';
    out.style.visibility = 'visible';
    this._scrollSourceDirty = true;
  };

  Scene.prototype._hideScrollOverlay = function () {
    var out = this.vendor.scrollOutput;
    this._scrollOverlayVisible = false;
    this._clearScrollMasks();
    this._fxPreparedFrame = null;
    this._fxConfirmedFrame = null;
    this._fxConfirmedRowsAssembled = false;
    if (this.root && this.root.removeAttribute) {
      this.root.removeAttribute('data-scroll-effect');
    }
    if (!out) return;
    out.style.visibility = 'hidden';
  };

  Scene.prototype._fxFinishScrollSettle = function () {
    if (!this.vendor.scrollHost) return;
    this._scrollSettling = true;
    this._fxSettleStart = 0;
    if (this._scrollSettleTimer) { clearTimeout(this._scrollSettleTimer); this._scrollSettleTimer = 0; }
    if (this._scrollHideTimer) { clearTimeout(this._scrollHideTimer); this._scrollHideTimer = 0; }
    // Output and masks leave together only once rows are assembled.
    this._hideScrollOverlay();
    if (this.vendor.scrollEngine && this.vendor.scrollEngine.poke) {
      try { this.vendor.scrollEngine.poke(); } catch (e) {}
    }
    this._scheduleScrollPrewarm(0);
  };

  Scene.prototype._settleScrollNow = function () {
    var self = this;
    var scroller = this.vendor.scrollHost;
    if (!scroller) return;
    var settleTop = scroller.scrollTop || 0;
    this._scrollSettling = true;
    this._fxSettleStart = nowMs();
    this._fxSettleDur = 220;
    if (this._scrollSettleTimer) { clearTimeout(this._scrollSettleTimer); this._scrollSettleTimer = 0; }
    if (!this._scrollHideTimer) {
      var nowS = nowMs();
      var deadline = (this._scrollLastInputAt || nowS) + 500;
      var remain = Math.max(0, deadline - nowS);
      this._scrollHideTimer = setTimeout(function () {
        self._scrollHideTimer = 0;
        if (!self.vendor.scrollHost || !self._scrollSettling) return;
        if ((self.vendor.scrollHost.scrollTop || 0) !== settleTop) return;
        var cf = self._fxConfirmedFrame;
        if (!cf || Math.abs(cf.top - settleTop) > 0.75 ||
            !self._fxConfirmedRowsAssembled) return;
        self._fxFinishScrollSettle();
      }, remain);
    }
    this._scrollSourceDirty = true;
    this._updateScrollSource(true);
    if (this.vendor.scrollEngine && this.vendor.scrollEngine.poke) {
      try { this.vendor.scrollEngine.poke(); } catch (e) {}
    }
    // Heavy DOM snapshots start only after the settle animation finishes
    // (see _fxFinishScrollSettle), never during moving frames/input latency.
  };

  Scene.prototype._settleScrollImmediate = function (reason) {
    if (!this.vendor.scrollHost) {
      this._clearScrollMasks();
      this._fxPreparedFrame = null;
      return;
    }
    this._scrollSettling = true;
    this._fxSettleStart = 0;
    if (this._scrollSettleTimer) { clearTimeout(this._scrollSettleTimer); this._scrollSettleTimer = 0; }
    if (this._scrollHideTimer) { clearTimeout(this._scrollHideTimer); this._scrollHideTimer = 0; }
    this._fxLastScrollTop = Number(this.vendor.scrollHost.scrollTop) || 0;
    this._fxPreparedFrame = null;
    this._fxConfirmedFrame = null;
    this._hideScrollOverlay();
    this._fxClearSourceCanvas();
    if (this.vendor.scrollEngine && this.vendor.scrollEngine.poke) {
      try { this.vendor.scrollEngine.poke(); } catch (e) {}
    }
  };

  Scene.prototype._clearProgrammaticScrollReset = function () {
    if (this._programmaticScrollResetTimer) {
      clearTimeout(this._programmaticScrollResetTimer);
      this._programmaticScrollResetTimer = 0;
    }
    this._programmaticScrollReset = null;
  };

  // Router/coordinator hook: route navigation scroll reset/restore is
  // programmatic, not user scroll ownership. Remember the expected target
  // until the asynchronous scroll event has been observed (or a different
  // scrollTop shows it was a real user scroll).
  Scene.prototype.noteProgrammaticScrollReset = function (target) {
    var t = Number(target);
    if (!isFinite(t)) t = 0;
    if (this._programmaticScrollResetTimer) {
      clearTimeout(this._programmaticScrollResetTimer);
      this._programmaticScrollResetTimer = 0;
    }
    this._programmaticScrollReset = { target: t, at: nowMs() };
    var self = this;
    this._programmaticScrollResetTimer = setTimeout(function () {
      self._programmaticScrollResetTimer = 0;
      self._programmaticScrollReset = null;
    }, 1200);
  };

  Scene.prototype._effectiveScrollTop = function () {
    var sc = this.vendor.scrollHost || this.scrollHost || this._scrollScroller();
    if (sc && typeof sc.scrollHeight === 'number' &&
        typeof sc.clientHeight === 'number' &&
        sc.scrollHeight > sc.clientHeight + 1) {
      return Number(sc.scrollTop) || 0;
    }
    try {
      var de = document.scrollingElement || document.documentElement;
      if (de && typeof de.scrollTop === 'number') return Number(de.scrollTop) || 0;
    } catch (e) {}
    return sc ? (Number(sc.scrollTop) || 0) : 0;
  };

  Scene.prototype._shortenProgrammaticScrollReset = function () {
    // A matching reset/restore scroll event can be followed by another
    // same-frame scroll event (e.g. document + main reset, or a queued reset
    // event after an injected one). Keep suppression for one short handoff
    // window instead of the full 1.2s fallback timer; any movement away from
    // the exact target still clears immediately as user ownership.
    var marker = this._programmaticScrollReset;
    if (!marker) return;
    if (this._programmaticScrollResetTimer) {
      clearTimeout(this._programmaticScrollResetTimer);
      this._programmaticScrollResetTimer = 0;
    }
    var self = this;
    this._programmaticScrollResetTimer = setTimeout(function () {
      self._programmaticScrollResetTimer = 0;
      if (self._programmaticScrollReset === marker) self._programmaticScrollReset = null;
    }, 120);
  };

  Scene.prototype._programmaticScrollResetMatches = function () {
    if (!this._programmaticScrollReset) return false;
    var top = this._effectiveScrollTop();
    // Programmatic scrollTop writes land on the exact target (reset 0 or a
    // saved integer offset); a 1px user scroll must already count as user
    // ownership rather than being absorbed by a loose tolerance.
    if (Math.abs(top - this._programmaticScrollReset.target) <= 0.5) return true;
    // Scroll position moved away from the programmatic target: this is a real
    // user scroll and must take ownership normally.
    this._clearProgrammaticScrollReset();
    return false;
  };

  Scene.prototype._onScroll = function () {
    if (this.reduced || this._mode() === 'off') return;
    var scroller = this.vendor.scrollHost || this.scrollHost;
    if (!scroller || !this.vendor.scrollEngine) return;
    if (this._scrollContextLost) return;
    var now = nowMs();
    var topNow = Number(scroller.scrollTop) || 0;
    if (this._programmaticScrollResetMatches()) {
      // A synchronous/asynchronous scroll event caused by route scroll reset
      // or restore must not take ownership or cancel the new route's Decrypt
      // composition (the mask follows live geometry). Keep the frontier hidden.
      this._shortenProgrammaticScrollReset();
      if (this._scrollRaf) { cancelAnimationFrame(this._scrollRaf); this._scrollRaf = 0; }
      if (this._scrollSettleTimer) { clearTimeout(this._scrollSettleTimer); this._scrollSettleTimer = 0; }
      if (this._scrollHideTimer) { clearTimeout(this._scrollHideTimer); this._scrollHideTimer = 0; }
      this._scrollSettling = true;
      this._fxSettleStart = 0;
      this._fxLastScrollTop = topNow;
      this._scrollSourceDirty = true;
      this._hideScrollOverlay();
      return;
    }
    // Quiet/settle timing is based on the last actual scrollTop delta; a
    // duplicate event without movement never extends the scattered state.
    var lastTop = (this._fxLastScrollTop == null) ? topNow : this._fxLastScrollTop;
    if (Math.abs(topNow - lastTop) < 0.001) return;
    this._fxLastScrollTop = topNow;
    // Ownership: an active Decrypt composition (or accepted but not yet
    // displayed pending reveal) cannot keep a stale fixed mask over content
    // the user is already scrolling. Scroll takes over at once: all decrypt
    // overlays/engines/pending items are cleaned synchronously (no
    // simultaneous Decrypt+Scroll DOM), the pending watcher stops, then the
    // frontier overlay appears alone and scroll keeps working.
    var staleReveals = (this.vendor.revealItems || []).slice();
    var hasRevealPending = !!(this.vendor.revealPending && this.vendor.revealPending.length);
    if (staleReveals.length || hasRevealPending) {
      this._stopRevealWatch();
      if (staleReveals.length) {
        for (var srvi = 0; srvi < staleReveals.length; srvi++) {
          this._clearRevealItem(staleReveals[srvi]);
        }
      }
      if (this.vendor.revealPending) {
        for (var rpi = 0; rpi < this.vendor.revealPending.length; rpi++) {
          if (this.vendor.revealPending[rpi]) this.vendor.revealPending[rpi].cancelled = true;
        }
        this.vendor.revealPending = [];
      }
      if (this._transitionOwner === 'decrypt') this._transitionOwner = null;
      this._scrollSourceDirty = true;
    }
    // Cancel pending settle/hide/prewarm timers synchronously on a new delta
    // so a scheduled hand-off or html2canvas snapshot cannot overlap motion.
    if (this._scrollSettleTimer) { clearTimeout(this._scrollSettleTimer); this._scrollSettleTimer = 0; }
    if (this._scrollHideTimer) { clearTimeout(this._scrollHideTimer); this._scrollHideTimer = 0; }
    this._cancelScrollPrewarm();
    this._scrollLastInputAt = now;
    this._scrollSettling = false;
    this._fxSettleStart = 0;
    this._showScrollOverlay();
    if (this.vendor.scrollEngine.poke) {
      try { this.vendor.scrollEngine.poke(); } catch (e) {}
    }
    var self = this;
    if (!this._scrollRaf) {
      this._scrollRaf = requestAnimationFrame(function () {
        self._scrollRaf = 0;
        if (!self.vendor.scrollHost || !self.vendor.scrollEngine) return;
        self._ensureScrollBlocksForViewport();
        self._scrollSourceDirty = true;
      });
    }
    // 110-150ms quiet window, then targets ease to 1 over ~220ms; the hard
    // cleanup deadline after the last actual input is 500ms.
    this._scrollSettleTimer = setTimeout(function () {
      self._scrollSettleTimer = 0;
      if (!self.vendor.scrollHost || !self.vendor.scrollEngine) return;
      self._settleScrollNow();
    }, 130);
    this._scrollHideTimer = setTimeout(function () {
      self._scrollHideTimer = 0;
      if (!self.vendor.scrollHost || !self._scrollSettling) return;
      if ((self.vendor.scrollHost.scrollTop || 0) !== topNow) return;
      var cf = self._fxConfirmedFrame;
      if (!cf || Math.abs(cf.top - topNow) > 0.75 ||
          !self._fxConfirmedRowsAssembled) return;
      self._fxFinishScrollSettle();
    }, 500);
    if (this.vhs) this._wake();
  };

  // ── Decrypt Reveal (original Canvas UI engine, explicit local progress) ──
  Scene.prototype._routeEpoch = function () {
    this.vendor.routeEpoch = (this.vendor.routeEpoch || 0) + 1;
    this._stopRevealWatch();
    this._lastRevealSectionRoot = null;
    this._settleScrollImmediate('route');
    this._fxClearRuns();
    this._fxPreparedFrame = null;
    this._fxConfirmedFrame = null;
    this._bumpLayoutRevision();
    if (this._scrollHideTimer) { clearTimeout(this._scrollHideTimer); this._scrollHideTimer = 0; }
    this._scrollSourceTop = null;
    this._scrollBuiltTop = null;
    this._cancelLocalTransitions('route');
    if (this.vendor.vhs) this._updateVhsSourceIfNeeded(0, true);
  };

  Scene.prototype._localArea = function (el, vw, vh) {
    if (!el || !el.getBoundingClientRect) return null;
    try {
      var r = el.getBoundingClientRect();
      if (r.width < 60 || r.height < 26) return null;
      if (r.width > vw * 0.92 || r.height > vh * 0.62) return null;
      var area = r.width * r.height;
      if (area > Math.min(vw * vh * 0.4, 720000)) return null;
      if (r.bottom <= 0 || r.top >= vh) return null;
      return { rect: r, area: area };
    } catch (e) { return null; }
  };

  Scene.prototype._pickRevealElement = function (el) {
    if (!el) return null;
    try {
      var vw = window.innerWidth || this.cssW || 1440;
      var vh = window.innerHeight || this.cssH || 900;
      var doc = (el.ownerDocument) || document;
      if (el.matches && el.matches('#scope-panel, .scope-panel, .nc-scope-select-effect')) {
        return null;
      }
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
      if (el.matches && el.matches('.model-task-drawer, [data-model-task-editor], .model-task-drawer__panel')) {
        // Full-height drawer (560x900): reveal its local header shell rather
        // than an oversized panel that cannot be a local semantic area.
        var mtHead = el.querySelector('.model-task-drawer__head');
        if (mtHead && this._localArea(mtHead, vw, vh)) return mtHead;
        var mtTitle = el.querySelector('.model-task-drawer__title');
        if (mtTitle && this._localArea(mtTitle, vw, vh)) return mtTitle;
      }
      if (el.matches && el.matches('.palette-panel, .palette-root')) {
        var palEl = el.matches('.palette-root')
          ? el.querySelector('.palette-panel') : el;
        if (palEl) {
          var pr = palEl.getBoundingClientRect();
          if (pr.width >= 60 && pr.height >= 26 &&
              pr.width <= vw * 0.92 && pr.height <= vh * 0.80 &&
              pr.width * pr.height <= 720000) return palEl;
          var palHead = palEl.querySelector('.palette-head');
          if (palHead && this._localArea(palHead, vw, vh)) return palHead;
          var palMeta = palEl.querySelector('.palette-meta');
          if (palMeta && this._localArea(palMeta, vw, vh)) return palMeta;
        }
      }
      if (el.matches && el.matches('.shop-modal, [data-shop-admin-editor]')) {
        var shopPanel = el.querySelector('.shop-modal__panel, .shop-editor-panel') ||
          el.querySelector('[role="dialog"]');
        if (shopPanel) el = shopPanel;
      }
      if (el.matches && el.matches('.model-connection-modal')) {
        var connPanel = el.querySelector('.model-connection-modal__panel') ||
          el.querySelector('[role="dialog"]');
        if (connPanel) el = connPanel;
      }
      // Heading/small route hints expand to their meaningful local card or
      // section (heading + neutral structure), never the full viewport.
      var HEADING_SEL = '.hub-head, .w10-section__title, .nc-frame__title, ' +
        '.module-group-title, .nc-home-summary__head, .workspace-h1, ' +
        '.modal-title, .card-title, h1, h2, h3';
      if (el.matches && el.matches(HEADING_SEL)) {
        var headingEl = el;
        var wasHubHead = el.matches('.hub-head');
        var climb = el.closest(
          '.card, .nc-home-summary, .w10-section, .module-group, .modal-card, ' +
          '[role="dialog"], .model-task-drawer__panel, .shop-modal__panel, ' +
          '.speech-section, section, .status-block, .w10-panel');
        if (climb) {
          var ca = this._localArea(climb, vw, vh);
          if (ca) el = climb;
        }
        if (el === headingEl) {
          // Hub/page heading: pick the real incoming local card/section that
          // directly follows the heading (heading + structure + first card).
          var sib = wasHubHead || (el.matches && el.matches('.hub-head'))
            ? el.nextElementSibling : null;
          if (!sib && el.parentElement) {
            var pn = el.parentElement;
            sib = el.nextElementSibling || (pn && pn.querySelector &&
              pn.querySelector('.w10-panel, .hub-grid, .nc-frame__content, .card, section'));
          }
          if (sib) {
            var firstLocal = null;
            var inputLocal = null;
            var cands = [];
            if (sib.matches && sib.matches('.card, .w10-section, .hub-card, section, .module-group')) {
              cands.push(sib);
            }
            if (sib.querySelectorAll) {
              var found = sib.querySelectorAll('.w10-section, .card, .hub-card, section, .module-group');
              for (var ci = 0; ci < found.length; ci++) cands.push(found[ci]);
            }
            for (var cj = 0; cj < cands.length; cj++) {
              var cand = cands[cj];
              if (!cand) continue;
              if (cand.closest && cand.closest(REVEAL_EXCLUDE)) continue;
              if (!this._localArea(cand, vw, vh)) continue;
              if (isInputCardEl(cand)) {
                if (!inputLocal) inputLocal = cand;   // kept only as input-safe fallback
                continue;
              }
              firstLocal = cand; break;
            }
            if (!firstLocal && sib.querySelectorAll) {
              // Fallback inside an input/filter card: prefer a neutral local
              // sub-block (results/header/list) over the input row itself.
              var innerCands = sib.querySelectorAll('.mem-results-card, .model-center__head, .space-y-2, .w10-section, section');
              for (var i2 = 0; i2 < innerCands.length; i2++) {
                if (isInputCardEl(innerCands[i2])) continue;
                if (this._localArea(innerCands[i2], vw, vh)) { firstLocal = innerCands[i2]; break; }
              }
            }
            if (!firstLocal && inputLocal) firstLocal = inputLocal;
            var fa = this._localArea(firstLocal, vw, vh);
            if (fa) el = firstLocal;
            else if (!isInputCardEl(sib)) {
              var sa = this._localArea(sib, vw, vh);
              if (sa) el = sib;
            }
          }
          if (el === headingEl && el.matches && el.matches('.nc-frame__title')) {
            var frameEl = el.closest('.nc-frame, .nc-page-frame');
            var frameChild = null;
            if (frameEl && frameEl.querySelectorAll) {
              var fcs = frameEl.querySelectorAll('.nc-frame__content > .card, .nc-frame__content > section, .nc-frame__content > .permsoc-nochat, .nc-frame__content > .w10-panel, .nc-frame__content > *');
              for (var fci = 0; fci < fcs.length; fci++) {
                if (isInputCardEl(fcs[fci])) continue;
                if (fcs[fci].closest && fcs[fci].closest(REVEAL_EXCLUDE)) continue;
                if (this._localArea(fcs[fci], vw, vh)) { frameChild = fcs[fci]; break; }
              }
            }
            var fca = this._localArea(frameChild, vw, vh);
            if (fca) el = frameChild;
          }
        }
      }
      var isFullShell = el === this.root ||
        (el.matches && el.matches(
          '.app-shell, .nc-main, .nc-page-frame, ' +
          '.nc-page-frame > .nc-frame__content, .nc-frame__content, ' +
          '.nc-home-hero, .module-catalog, .status-grid, .w10-panel'));
      if (isFullShell) {
        var areaRoot = el.querySelector('.nc-frame__content') || el;
        var scope = areaRoot.querySelectorAll ? areaRoot : (el.querySelectorAll ? el : doc);
        // Prefer a meaningful incoming local card/section within the screen.
        var blocks = scope.querySelectorAll(
          '.nc-home-summary, .nc-home-hero > .nc-frame:not(.nc-home-brain-frame), ' +
          '.hub-head, .module-group, .w10-section, .status-grid > .card, ' +
          '.hub-card, .card, .nc-frame__content > .grid > .card, section'
        );
        var pick = null;
        for (var i = 0; i < blocks.length; i++) {
          var b = blocks[i];
          if (!b || !b.getBoundingClientRect) continue;
          if (isInputCardEl(b)) continue;
          if (b.closest && b.closest(REVEAL_EXCLUDE)) continue;
          if (b.closest && b.closest('.nc-home-brain-frame')) continue;
          var br = b.getBoundingClientRect();
          if (br.bottom <= 0 || br.top >= vh) continue;
          var ba = this._localArea(b, vw, vh);
          if (!ba) continue;
          pick = b;
          break;
        }
        if (pick) return pick;
        // Else a heading + its nearest local panel.
        var heads = scope.querySelectorAll(HEADING_SEL);
        for (var j = 0; j < heads.length; j++) {
          var hd = heads[j];
          if (hd.closest && hd.closest(REVEAL_EXCLUDE)) continue;
          if (hd.closest && hd.closest('.nc-home-brain-frame')) continue;
          var hr = hd.getBoundingClientRect();
          if (hr.bottom <= 0 || hr.top >= vh) continue;
          var panel = hd.closest('.card, .nc-home-summary, .w10-section, .module-group, section, .hub-head');
          if (panel && this._localArea(panel, vw, vh)) return panel;
          var hb = hd.closest('.nc-frame__content > *, .nc-page-frame') || hd;
          if (hb && this._localArea(hb, vw, vh)) return hb;
          return hd;
        }
        return null;
      }
      if (el.matches && el.matches(
        '[role="dialog"], .modal-card, .speech-fullscreen, ' +
        '.model-task-drawer__panel, .model-connection-modal__panel, ' +
        '.shop-modal__panel, .shop-editor-panel, ' +
        '.palette-panel, #scope-panel, [data-model-task-editor], ' +
        '[data-shop-admin-editor], [data-status-record-dialog]')) {
        var panelArea = this._localArea(el, vw, vh);
        if (panelArea && !el.matches('.speech-fullscreen, .palette-panel')) return el;
        // Large dialogs: reveal a safe local card/section or heading region.
        var inner = el.querySelectorAll('.card, .speech-section, .modal-head, .shop-section, .model-task-drawer__head, section');
        for (var k = 0; k < inner.length; k++) {
          var ia = this._localArea(inner[k], vw, vh);
          if (ia && (!inner[k].closest || !inner[k].closest(REVEAL_EXCLUDE))) return inner[k];
        }
        if (panelArea) return el;
      }
      // Never mask a search/filter card as the final target when a neutral
      // local content block inside it is available.
      if (isInputCardEl(el) && el.querySelectorAll) {
        var neutralSel = '.mem-results-card, .model-center__head, [data-mca17c="processes"] .space-y-2, .space-y-2';
        var neutral = el.querySelectorAll(neutralSel);
        for (var ni = 0; ni < neutral.length; ni++) {
          if (isInputCardEl(neutral[ni])) continue;
          if (neutral[ni].closest && neutral[ni].closest(REVEAL_EXCLUDE)) continue;
          if (this._localArea(neutral[ni], vw, vh)) return neutral[ni];
        }
      }
      if (this._localArea(el, vw, vh)) return el;
      var parentLocal = el.closest && el.closest(
        '.card, .nc-home-summary, .w10-section, .module-group, section, ' +
        '.hub-head, .status-block, [role="dialog"], .modal-card');
      if (parentLocal && this._localArea(parentLocal, vw, vh)) return parentLocal;
      var er = el.getBoundingClientRect ? el.getBoundingClientRect() : null;
      if (er && er.width >= 24 && er.height >= 14 &&
          (er.width < vw * 0.92 && er.height < vh * 0.62)) return el;
      return null;
    } catch (e) { return null; }
  };

  Scene.prototype._drawRevealFallbackSource = function (src, target, rect, dpr, inputSafe) {
    var sw = Math.max(80, Math.min(960, Math.round(rect.width * Math.min(dpr, 1.35) * 0.85)));
    var sh = Math.max(48, Math.round(sw * rect.height / Math.max(1, rect.width)));
    src.width = sw; src.height = sh;
    var ctx = src.getContext('2d');
    if (!ctx) return;
    var sx = sw / Math.max(1, rect.width), sy = sh / Math.max(1, rect.height);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    var targets = (target && target.__compositionTargets) ? target.__compositionTargets : [target];
    var isComp = targets.length > 1 || !!(target && target.__compositionTargets);
    if (!isComp) {
      // Opaque cold base: the encrypted cipher field must sit over the page and
      // never leak legible native text through translucent card backgrounds.
      ctx.fillStyle = '#08090b';
      ctx.fillRect(0, 0, sw, sh);
      var info0 = this._styleForScroll(target);
      var bg0 = info0.bg && info0.bg !== 'rgba(0, 0, 0, 0)' && info0.bg !== 'transparent'
        ? info0.bg : 'rgba(18, 22, 32, 0.92)';
      ctx.fillStyle = bg0;
      ctx.fillRect(0, 0, sw, sh);
      // Subtle neutral surface tone so even quiet card areas become a structured
      // glyph field in the original cell/shape shader.
      ctx.fillStyle = 'rgba(34, 46, 68, 0.26)';
      ctx.fillRect(0, 0, sw, sh);
      if (info0.bw > 0 && info0.border && info0.border !== 'rgba(0, 0, 0, 0)') {
        ctx.strokeStyle = info0.border;
        ctx.lineWidth = Math.max(1, (info0.bw || 1) * sx);
        ctx.strokeRect(0.5, 0.5, sw - 1, sh - 1);
      } else {
        ctx.strokeStyle = 'rgba(150, 170, 200, 0.5)';
        ctx.lineWidth = 1;
        ctx.strokeRect(0.5, 0.5, sw - 1, sh - 1);
      }
    } else {
      // Transparent gaps stay visibly empty background; each target area is
      // opaque so native text never shows through the cipher glyphs.
      ctx.clearRect(0, 0, sw, sh);
      for (var ti = 0; ti < targets.length; ti++) {
        var tel = targets[ti];
        if (!tel || !tel.getBoundingClientRect) continue;
        var tr = tel.getBoundingClientRect();
        if (tr.bottom <= rect.top || tr.top >= rect.bottom ||
            tr.right <= rect.left || tr.left >= rect.right) continue;
        var tx = Math.max(0, (tr.left - rect.left) * sx);
        var ty = Math.max(0, (tr.top - rect.top) * sy);
        var tw = Math.min(sw - tx, tr.width * sx);
        var th = Math.min(sh - ty, tr.height * sy);
        if (tw < 4 || th < 4) continue;
        var tinfo = this._styleForScroll(tel);
        var tbg = tinfo.bg && tinfo.bg !== 'rgba(0, 0, 0, 0)' && tinfo.bg !== 'transparent'
          ? tinfo.bg : 'rgba(18, 22, 32, 0.92)';
        ctx.fillStyle = '#08090b';
        ctx.fillRect(tx, ty, tw, th);
        ctx.fillStyle = tbg;
        ctx.fillRect(tx, ty, tw, th);
        ctx.fillStyle = 'rgba(34, 46, 68, 0.26)';
        ctx.fillRect(tx, ty, tw, th);
        if (tinfo.bw > 0 && tinfo.border && tinfo.border !== 'rgba(0, 0, 0, 0)') {
          ctx.strokeStyle = tinfo.border;
          ctx.lineWidth = Math.max(1, (tinfo.bw || 1) * sx);
          ctx.strokeRect(tx + 0.5, ty + 0.5, Math.max(1, tw - 1), Math.max(1, th - 1));
        } else {
          ctx.strokeStyle = 'rgba(150, 170, 200, 0.35)';
          ctx.lineWidth = 1;
          ctx.strokeRect(tx + 0.5, ty + 0.5, Math.max(1, tw - 1), Math.max(1, th - 1));
        }
      }
    }
    // Real container silhouettes/rows at actual geometry.
    var boxes = [];
    for (var bt = 0; bt < targets.length; bt++) {
      try {
        var ps = targets[bt].querySelectorAll('.card, .w10-row, .hub-card, .status-block, .mem-item, .kv-row, .palette-meta, .palette-group-title, .palette-row, .model-task-drawer__head, .model-task-drawer__modes, .model-task-drawer__field, .model-task-drawer__actions');
        for (var p = 0; p < ps.length && boxes.length < 120; p++) {
          var pr = ps[p].getBoundingClientRect();
          if (pr.width < 12 || pr.height < 6) continue;
          if (pr.bottom <= rect.top || pr.top >= rect.bottom) continue;
          boxes.push({
            x: (pr.left - rect.left) * sx, y: (pr.top - rect.top) * sy,
            w: Math.min(sw, pr.width * sx), h: Math.min(sh, pr.height * sy)
          });
        }
      } catch (eP) {}
    }
    for (var b = 0; b < boxes.length; b++) {
      var bx = boxes[b];
      ctx.fillStyle = 'rgba(30, 40, 58, 0.34)';
      ctx.fillRect(bx.x, bx.y, bx.w, bx.h);
      ctx.strokeStyle = 'rgba(112, 138, 178, 0.30)';
      ctx.lineWidth = 1;
      ctx.strokeRect(bx.x + 0.5, bx.y + 0.5, Math.max(1, bx.w - 1), Math.max(1, bx.h - 1));
    }
    // Dense geometry-only text rows: every leaf text/control region of the
    // actual target becomes horizontal bars so the original cipher cell pass
    // yields a full structured glyph field across the real content layout
    // (never reading or encoding private text bytes).
    var leafCount = 0;
    for (var lt = 0; lt < targets.length; lt++) {
      try {
        var all = targets[lt].querySelectorAll('*');
        for (var li = 0; li < all.length && leafCount < 420; li++) {
          var el = all[li];
          if (!el || !el.getBoundingClientRect) continue;
          var hasOwnText = false;
          if (el.childNodes) {
            for (var cn = 0; cn < el.childNodes.length; cn++) {
              if (el.childNodes[cn].nodeType === 3) { hasOwnText = true; break; }
            }
          }
          if (!hasOwnText && el.children && el.children.length) continue;
          if (!hasOwnText) continue;
          var er = el.getBoundingClientRect();
          if (er.width < 4 || er.height < 4) continue;
          if (er.bottom <= rect.top || er.top >= rect.bottom) continue;
          var ex = (er.left - rect.left) * sx, ey = (er.top - rect.top) * sy;
          var ew = Math.min(sw - Math.max(0, ex), er.width * sx);
          if (ew < 4) continue;
          var cs = null;
          try { cs = window.getComputedStyle(el); } catch (eC) {}
          var lineH = 12;
          try {
            var lh = parseFloat(cs && cs.lineHeight);
            if (isFinite(lh) && lh > 4) lineH = lh;
            else {
              var fs = parseFloat(cs && cs.fontSize);
              if (isFinite(fs) && fs > 4) lineH = fs * 1.25;
            }
          } catch (eL) {}
          var rows = Math.max(1, Math.min(5, Math.round(er.height / Math.max(6, lineH))));
          var rowStep = (er.height * sy) / rows;
          for (var rr = 0; rr < rows; rr++) {
            var frac = 0.48 + 0.44 * fastRand(li * 7 + rr * 3 + 1, 11);
            if (li % 5 === 0 && rr === rows - 1) frac = 0.32 + 0.3 * fastRand(li, 5);
            var barH = Math.max(1.6, Math.min(4, rowStep * 0.45));
            ctx.fillStyle = rr === 0 ? 'rgba(214, 228, 250, 0.62)' : 'rgba(172, 194, 226, 0.50)';
            ctx.fillRect(ex, ey + rr * rowStep + rowStep * 0.25, Math.max(2, ew * frac), barH);
          }
          leafCount++;
        }
      } catch (eAll) {}
    }
    // Headings as broader bright bands.
    var heads = [];
    for (var ht = 0; ht < targets.length; ht++) {
      try {
        var hs = targets[ht].querySelectorAll('h1,h2,h3,h4,.card-title,.modal-title,' +
          '.nc-frame__title,.w10-section__title,.module-group-title,.hub-head,' +
          '.nc-home-summary__head .nc-h2,.nc-h2,.workspace-h1,.model-task-drawer__title');
        for (var i = 0; i < hs.length && heads.length < 24; i++) {
          var hr = hs[i].getBoundingClientRect();
          if (hr.width < 8 || hr.height < 6) continue;
          if (hr.bottom <= rect.top || hr.top >= rect.bottom) continue;
          heads.push({
            x: (hr.left - rect.left) * sx, y: (hr.top - rect.top) * sy,
            w: Math.min(sw, hr.width * sx), h: Math.max(3, Math.min(10, hr.height * sy * 0.46))
          });
        }
      } catch (eH) {}
    }
    ctx.fillStyle = 'rgba(232, 240, 255, 0.78)';
    for (var j = 0; j < heads.length; j++) {
      var h = heads[j];
      ctx.fillRect(h.x, h.y, h.w, h.h);
    }
    // Input-safe dialog/forms leave native input/caret holes; regular local
    // reveals stay fully opaque so no native text/filters show through.
    if (inputSafe) {
      ctx.globalCompositeOperation = 'destination-out';
      ctx.fillStyle = '#000';
      ctx.globalAlpha = 1;
      try {
        for (var st = 0; st < targets.length; st++) {
          var sens = targets[st].querySelectorAll(REVEAL_INPUT_SELECTOR);
          for (var s = 0; s < sens.length && s < 80; s++) {
            var sr = sens[s].getBoundingClientRect();
            if (sr.width < 1 || sr.height < 1) continue;
            if (sr.bottom <= rect.top || sr.top >= rect.bottom) continue;
            ctx.fillRect((sr.left - rect.left) * sx - 2, (sr.top - rect.top) * sy - 2,
              sr.width * sx + 4, sr.height * sy + 4);
          }
        }
      } catch (eS) {}
      ctx.globalCompositeOperation = 'source-over';
    }
  };

  Scene.prototype._flushPendingReveals = function () {
    var q = this._pendingRevealRequests || [];
    this._pendingRevealRequests = [];
    var now = Date.now();
    for (var i = 0; i < q.length; i++) {
      var req = q[i];
      if (!req || now - req.at > 1600) continue;
      try { this.reveal(req.el, req.opts); } catch (e) {}
    }
  };

  // Section composition targets: top-level visible content blocks inside the
  // current route/tab (headings, cards, grids, tables, forms). Stable shell
  // (sidebar, topbar, background, footer) is outside this root and is never
  // re-decrypted. Nested descendants of an already chosen block are skipped.
  var REVEAL_SECTION_SELECTOR = [
    '.nc-home-summary', '.nc-home-brain-frame', '.hub-head',
    '.w10-section', '.module-group', '.status-block',
    '.status-grid > .card', '.nc-quick-links > .hub-card',
    '.hub-card', '.nc-frame__content > .card',
    '.nc-frame__content > .grid > .card', '.nc-frame__content > section',
    '.nc-frame__content > form', '.nc-frame__content > table',
    '.card', 'section', 'table', 'form', '.workspace-head',
    '.permsoc-nochat', '.module-toolbar',
    '.modal-head', '.modal-body', '.modal-foot',
    '.palette-head', '.palette-meta', '.palette-list',
    '.model-task-drawer__head', '.model-task-drawer__body', '.model-task-drawer__actions',
    '.model-connection-modal__head', '.model-connection-modal__body',
    '.model-connection-modal__panel',
    '.shop-modal__head', '.shop-modal__body', '.shop-modal__foot',
    // Shop storefront route: every visible new block (head, tabs, notes,
    // balance, intro, product cards, list/rows) participates atomically.
    '.shop-head', '.shop-tabs', '.shop-note', '[data-shop-intro]',
    '.shop-balance', '.shop-card', '.shop-list', '.shop-section-head',
    '.shop-empty', '.shop-skeleton', '.shop-shell > .shop-grid > .shop-card',
    '.speech-row'
  ].join(',');

  Scene.prototype._stopRevealWatch = function () {
    if (this._revealWatchObserver) {
      try { this._revealWatchObserver.disconnect(); } catch (e) {}
      this._revealWatchObserver = null;
    }
    if (this._revealWatchTimer) {
      clearTimeout(this._revealWatchTimer);
      this._revealWatchTimer = 0;
    }
    if (this._revealWatchRetry) {
      clearTimeout(this._revealWatchRetry);
      this._revealWatchRetry = 0;
    }
  };

  Scene.prototype._collectRevealSectionTargets = function (root, excludeSet) {
    var out = [];
    if (!root || !root.querySelectorAll) return out;
    var vw = window.innerWidth || this.cssW || 1440;
    var vh = window.innerHeight || this.cssH || 900;
    var maxArea = 2800000;
    var maxTargets = 24;
    var list = [];
    // Dialog shells teleported into `.palette-root`/own modal layers are the
    // transition target themselves: their local blocks must participate even
    // though the same roots are excluded from route-content selection.
    var dialogScope = false;
    try {
      dialogScope = !!(root.matches && root.matches(
        '.palette-panel, .palette-root, .modal-card, .modal-backdrop, ' +
        '.shop-modal__panel, .model-task-drawer__panel, .model-task-drawer, ' +
        '.model-connection-modal, .model-connection-modal__panel, ' +
        '[role="dialog"], [data-model-task-editor]')) ||
        !!(root.closest && root.closest(
          '.palette-root, .modal-backdrop, .model-task-drawer, .modal-card, ' +
          '.model-connection-modal'));
    } catch (eDS) {}
    function overlapsChosen(el, r) {
      for (var j = 0; j < out.length; j++) {
        var chosen = out[j];
        if (chosen === el || (chosen.contains && chosen.contains(el))) return true;
        try {
          if (el.contains && el.contains(chosen)) return true;
          var cr = chosen.getBoundingClientRect();
          var ix = Math.max(0, Math.min(r.right, cr.right) - Math.max(r.left, cr.left));
          var iy = Math.max(0, Math.min(r.bottom, cr.bottom) - Math.max(r.top, cr.top));
          if (ix * iy > Math.min(r.width * r.height, cr.width * cr.height) * 0.45) return true;
        } catch (e2) {}
      }
      return false;
    }
    function addCandidate(el, r) {
      if (!el || !el.getBoundingClientRect) return false;
      if (excludeSet && excludeSet.has(el)) return false;
      if (root !== el && el.contains && el.contains(root)) return false;
      // The Status hero is a layout wrapper around independent summary,
      // links, brain and model-table targets; masking the wrapper itself
      // paints one rectangle across empty gaps.
      try {
        if (el.matches && el.matches('.nc-home-hero')) return false;
      } catch (eHero) {}
      var isToolbar = false;
      try { isToolbar = !!(el.matches && el.matches('.module-toolbar')); } catch (eT) {}
      try {
        var exHit = el.closest ? el.closest(REVEAL_EXCLUDE) : null;
        if (!isToolbar && exHit) {
          var paletteDialog = dialogScope &&
            (exHit.matches && exHit.matches('.palette-root'));
          if (!paletteDialog) return false;
        }
        if (el.closest && el.closest('.nc-home-brain-frame') && !(el.matches && el.matches('.nc-home-brain-frame'))) return false;
      } catch (e0) { return false; }
      if (r.width < 60 || r.height < 16) return false;
      if (r.bottom <= -24 || r.top >= vh + 24) return false;
      if (r.width > vw * 0.99) return false;
      // Tall tables/forms are accepted as visible-portion targets: the
      // composition union rect is clipped to the viewport and only the
      // visible slice is painted (no whole-block skip, no offscreen capture).
      var visLeft = Math.max(0, r.left);
      var visTop = Math.max(0, r.top);
      var visRight = Math.min(vw, r.right);
      var visBottom = Math.min(vh, r.bottom);
      if (visRight <= visLeft || visBottom <= visTop) return false;
      var visArea = (visRight - visLeft) * (visBottom - visTop);
      if (visArea > maxArea) return false;
      if (overlapsChosen(el, r)) return false;
      out.push(el);
      return true;
    }
    try { list = root.querySelectorAll(REVEAL_SECTION_SELECTOR); } catch (e) { list = []; }
    for (var i = 0; i < list.length; i++) {
      var el = list[i];
      if (!el || !el.getBoundingClientRect) continue;
      var r;
      try { r = el.getBoundingClientRect(); } catch (e1) { continue; }
      if (addCandidate(el, r) && out.length >= maxTargets) break;
    }
    // Generic visible-block fallback: catches route content that does not
    // match the semantic selector list (e.g. new tab/card markup) by walking
    // direct visible children of the content host. Blocks already covered by
    // a chosen target (or wrapping chosen targets) are skipped so the
    // composition never duplicates masks.
    if (!dialogScope && out.length < maxTargets) {
      var hosts = [root];
      try {
        var fc = root.querySelector ? root.querySelector('.nc-frame__content') : null;
        if (fc && fc !== root) hosts.push(fc);
        var extraHosts = root.querySelectorAll ? root.querySelectorAll('.nc-frame__content > div, .shop-shell, .w10-panel, .hub-grid') : [];
        for (var eh = 0; eh < extraHosts.length && hosts.length < 12; eh++) {
          if (extraHosts[eh] && extraHosts[eh].querySelectorAll) hosts.push(extraHosts[eh]);
        }
      } catch (eHosts) {}
      var seenHost = [];
      for (var hi = 0; hi < hosts.length && out.length < maxTargets; hi++) {
        var host = hosts[hi];
        if (!host || !host.children || seenHost.indexOf(host) >= 0) continue;
        seenHost.push(host);
        for (var ci = 0; ci < host.children.length && out.length < maxTargets; ci++) {
          var child = host.children[ci];
          if (!child || !child.getBoundingClientRect) continue;
          var tag = String(child.tagName || '').toUpperCase();
          if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TEMPLATE' || tag === 'LINK') continue;
          var cr;
          try { cr = child.getBoundingClientRect(); } catch (eC) { continue; }
          if (cr.width < 60 || cr.height < 16) continue;
          try { if (child.closest && child.closest(REVEAL_EXCLUDE)) continue; } catch (eEx) {}
          var hasVisual = false;
          try {
            var cs = window.getComputedStyle(child);
            hasVisual = !!(cs && ((cs.backgroundColor && cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent') ||
              (parseFloat(cs.borderTopWidth || '0') > 0) || (child.textContent || '').trim().length > 0));
          } catch (eVis) {}
          if (!hasVisual) continue;
          addCandidate(child, cr);
        }
      }
    }
    return out;
  };

  Scene.prototype._revealComposition = function (targets, root, opts, baseOpts) {
    if (!targets || !targets.length) return null;
    var vw = window.innerWidth || this.cssW || 1440;
    var vh = window.innerHeight || this.cssH || 900;
    var left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
    for (var i = 0; i < targets.length; i++) {
      try {
        var r = targets[i].getBoundingClientRect();
        var l = Math.max(0, r.left), t = Math.max(0, r.top);
        var rt = Math.min(vw, r.right), b = Math.min(vh, r.bottom);
        if (rt <= l || b <= t) continue;
        if (l < left) left = l; if (t < top) top = t;
        if (rt > right) right = rt; if (b > bottom) bottom = b;
      } catch (e) {}
    }
    if (!isFinite(left) || !isFinite(top) || right <= left || bottom <= top) return null;
    var unionRect = {
      left: Math.floor(left), top: Math.floor(top),
      right: Math.ceil(right), bottom: Math.ceil(bottom),
      width: Math.max(1, Math.ceil(right - left)),
      height: Math.max(1, Math.ceil(bottom - top))
    };
    var computeUnion = function () {
      var l2 = Infinity, t2 = Infinity, r2 = -Infinity, b2 = -Infinity;
      for (var ti = 0; ti < targets.length; ti++) {
        try {
          var tr = targets[ti].getBoundingClientRect();
          var tl = Math.max(0, tr.left), tt = Math.max(0, tr.top);
          var trg = Math.min(vw, tr.right), tb = Math.min(vh, tr.bottom);
          if (trg <= tl || tb <= tt) continue;
          if (tl < l2) l2 = tl; if (tt < t2) t2 = tt;
          if (trg > r2) r2 = trg; if (tb > b2) b2 = tb;
        } catch (eCU) {}
      }
      if (!isFinite(l2) || !isFinite(t2) || r2 <= l2 || b2 <= t2) return null;
      var ur = {
        left: Math.floor(l2), top: Math.floor(t2),
        right: Math.ceil(r2), bottom: Math.ceil(b2),
        width: Math.max(1, Math.ceil(r2 - l2)),
        height: Math.max(1, Math.ceil(b2 - t2))
      };
      return ur;
    };
    var proxy = {
      __compositionTargets: targets,
      __compositionRoot: root,
      parentElement: root || targets[0].parentElement,
      getBoundingClientRect: function () {
        var cur = computeUnion();
        return cur || unionRect;
      },
      querySelector: function (sel) {
        for (var q = 0; q < targets.length; q++) {
          try {
            var hit = targets[q].querySelector(sel);
            if (hit) return hit;
          } catch (e) {}
        }
        return null;
      },
      contains: function (el) {
        for (var q2 = 0; q2 < targets.length; q2++) {
          if (targets[q2] === el || (targets[q2].contains && targets[q2].contains(el))) return true;
        }
        return false;
      },
      matches: function () { return false; }
    };
    try {
      Object.defineProperty(proxy, 'isConnected', {
        get: function () {
          for (var q3 = 0; q3 < targets.length; q3++) {
            if (targets[q3].isConnected) return true;
          }
          return false;
        }
      });
    } catch (eP) { proxy.isConnected = true; }
    var now0 = nowMs();
    var group = {
      id: ++this._revealGroupSeq,
      targets: targets.slice(),
      __compositionTargets: targets.slice(),
      __compositionRoot: root || null,
      root: root || null,
      bounds: proxy,
      startedAt: null,
      duration: clamp(320 + Math.sqrt(unionRect.width * unionRect.height) * 0.36, 360, 520)
    };
    for (var gi = 0; gi < targets.length; gi++) {
      var target = targets[gi];
      if (!target || !target.getBoundingClientRect) continue;
      // Each independent target gets its own overlay/engine (content-shaped
      // geometry, no union rectangle across empty gaps) while sharing one
      // phase clock/duration through _group.
      var merged = Object.assign({}, baseOpts || {}, opts || {}, {
        _resolvedTarget: true,
        _noDedupe: true,
        _group: group,
        _engineContent: target,
        section: false,
        from: (opts && opts.from) || 'top'
      });
      this._revealOne(target, merged);
    }
    return group;
  };

  Scene.prototype._revealSection = function (root, opts) {
    if (!root || !root.querySelectorAll) return;
    opts = opts || {};
    var now0 = Date.now();
    this._lastRevealSectionRoot = root;
    this._lastRevealSectionAt = now0;
    if (opts.clear === true) {
      this._clearTransitions();
    }
    var self = this;
    var targets = this._collectRevealSectionTargets(root, null);
    if (!targets.length && opts.watch !== true) {
      // Generic fallback: the existing semantic local target picker.
      this._revealOne(root, Object.assign({}, opts, { section: false }));
      return;
    }
    var group = null;
    if (targets.length) {
      group = this._revealComposition(targets, root, opts, {
        origin: opts.origin || null,
        keyboard: !!opts.keyboard,
        inputSafe: opts.inputSafe === true
      });
    }
    // Initial-load watcher: newly mounted blocks from lazy route data enter
    // the transition once. Blocks inside/over an already covered region (or
    // Vue re-replacements of the same region) are skipped: they are already
    // covered by the active mask or were part of the same section transition,
    // so polling/async re-renders never replay a whole-page decrypt.
    if (opts.watch === true) {
      this._stopRevealWatch();
      var seenNodes = typeof WeakSet === 'function' ? new WeakSet() : null;
      var seenList = [];
      var remember = function (el) {
        if (!el) return;
        if (seenNodes) seenNodes.add(el);
        var r = null;
        try { r = el.getBoundingClientRect(); } catch (e0) {}
        seenList.push({ el: el, rect: r ? { left: r.left, top: r.top, right: r.right, bottom: r.bottom } : null });
      };
      targets.forEach(remember);
      var started = Date.now();
      var routeEpoch = this.vendor.routeEpoch || 0;
      var rootRef = root;
      var covered = function (t, tr) {
        if (seenNodes && seenNodes.has(t)) return true;
        for (var i = 0; i < seenList.length; i++) {
          var s = seenList[i];
          if (!s) continue;
          // A removed/replaced block (e.g. shop skeleton replaced by the
          // real product grid) no longer "covers" the new content; only
          // connected blocks and the live mask below suppress replays.
          var oldAlive = s.el && s.el.isConnected;
          if (oldAlive) {
            if (s.el === t) return true;
            try {
              if (s.el.contains && s.el.contains(t)) return true;
              if (t.contains && t.contains(s.el)) return true;
            } catch (eC) {}
          }
          if (oldAlive && tr && s.rect) {
            var ix = Math.max(0, Math.min(tr.right, s.rect.right) - Math.max(tr.left, s.rect.left));
            var iy = Math.max(0, Math.min(tr.bottom, s.rect.bottom) - Math.max(tr.top, s.rect.top));
            var smaller = Math.min(Math.max(1, tr.width * tr.height),
              Math.max(1, (s.rect.right - s.rect.left) * (s.rect.bottom - s.rect.top)));
            if (ix * iy > smaller * 0.35) return true;
          }
        }
        // Already beneath an active mask (or accepted pending reveal): the
        // frontier will reveal exact DOM together with its composition; do
        // not start a competing overlay.
        var live = (self.vendor.revealItems || []).concat(self.vendor.revealPending || []);
        for (var j = 0; j < live.length; j++) {
          var lr = live[j] && live[j].rect;
          if (!lr || !tr) continue;
          var ov = !(tr.right <= lr.left || tr.left >= lr.right ||
                     tr.bottom <= lr.top || tr.top >= lr.bottom);
          if (!ov) continue;
          // Beneath an active mask: wait for it to finish, then reveal the
          // genuinely new block (never mark it permanently covered).
          return 'wait';
        }
        return false;
      };
      var runNew = function () {
        if (self.reduced || self._mode() === 'off') return;
        if (rootRef !== self._lastRevealSectionRoot) return;
        if ((self.vendor.routeEpoch || 0) !== routeEpoch) return;
        if (self._revealWatchStop && Date.now() > self._revealWatchStop) return;
        var fresh = self._collectRevealSectionTargets(rootRef, seenNodes);
        var list = [];
        var wait = false;
        for (var k = 0; k < fresh.length; k++) {
          var t = fresh[k];
          var tr = null;
          try { tr = t.getBoundingClientRect(); } catch (eT) {}
          var cov = covered(t, tr);
          if (cov === true) {
            // Remember overlapping replacements so later mutation scans do not
            // reconsider the same region; they are not newly revealed.
            remember(t);
            continue;
          }
          if (cov === 'wait') { wait = true; continue; }
          remember(t);
          list.push(t);
        }
        if (list.length) {
          self._revealComposition(list, rootRef, opts, {
            origin: opts.origin || null,
            keyboard: !!opts.keyboard,
            inputSafe: opts.inputSafe === true
          });
        }
        if (wait) {
          if (self._revealWatchRetry) clearTimeout(self._revealWatchRetry);
          self._revealWatchRetry = setTimeout(function () {
            self._revealWatchRetry = 0;
            runNew();
          }, 140);
        }
      };
      if (typeof MutationObserver === 'function') {
        try {
          this._revealWatchObserver = new MutationObserver(function () {
            if (self._revealWatchStop && Date.now() > self._revealWatchStop) return;
            if ((self.vendor.routeEpoch || 0) !== routeEpoch) { self._stopRevealWatch(); return; }
            if (self._revealWatchTimer) clearTimeout(self._revealWatchTimer);
            self._revealWatchTimer = setTimeout(function () {
              self._revealWatchTimer = 0;
              runNew();
            }, 70);
          });
          this._revealWatchObserver.observe(root, { childList: true, subtree: true });
        } catch (eW) {}
        // Covers initial route data up to ~2.5s; periodic polling (15-45s) is
        // far outside and existing route epoch stops it on navigation.
        this._revealWatchStop = started + 2500;
        this._revealWatchTimer = setTimeout(function () {
          self._revealWatchTimer = 0;
          runNew();
          self._stopRevealWatch();
        }, 2500);
      }
    }
    return group;
  };

  Scene.prototype.reveal = function (el, opts) {
    if (!el || this.reduced || this._mode() === 'off') return;
    opts = opts || {};
    if (!window.NeuralVendor || !window.NeuralVendor.hasCanvasUI ||
        !window.NeuralVendor.hasCanvasUI()) {
      if (!this._pendingRevealRequests) this._pendingRevealRequests = [];
      this._pendingRevealRequests.push({ el: el, opts: opts, at: Date.now() });
      if (this._pendingRevealRequests.length > 6) this._pendingRevealRequests.shift();
      return;
    }
    if (opts.section === true) { this._revealSection(el, opts); return; }
    this._revealOne(el, opts);
  };

  Scene.prototype._revealOne = function (el, opts) {
    var self = this;
    if (!el || this.reduced || this._mode() === 'off') return;
    if (!window.NeuralVendor || !window.NeuralVendor.hasCanvasUI ||
        !window.NeuralVendor.hasCanvasUI()) return;
    opts = opts || {};
    var nowMs0 = Date.now();
    var target = opts._resolvedTarget ? el : this._pickRevealElement(el);
    if (!target || !target.getBoundingClientRect) return;
    try {
      if (target.closest && target.closest('#scope-panel, .scope-panel, .nc-scope-select-effect')) return;
    } catch (eScopeRev) {}
    // Explicit trigger dedupe: repeated route/poll hooks in one action must
    // not replay the transition over already working content. Composition
    // groups use their own root dedupe and always render every target.
    if (!opts._noDedupe) {
      if (this._lastRevealTarget === target && nowMs0 - (this._lastRevealAt || 0) < 900) return;
      this._lastRevealTarget = target;
      this._lastRevealAt = nowMs0;
    }
    var r0 = target.getBoundingClientRect();
    var vh0 = window.innerHeight || this.cssH;
    if (r0.width < 24 || r0.height < 14 || r0.bottom <= 0 || r0.top >= vh0) return;
    // Competing masks never overlap the same region; cancel only overlapping
    // active reveals, keep independent local areas.
    var group = opts._group || null;
    var newRect = { left: r0.left - 2, top: r0.top - 2, right: r0.right + 2, bottom: r0.bottom + 2 };
    var items = this.vendor.revealItems.slice();
    for (var i = 0; i < items.length; i++) {
      if (group && items[i].group === group) continue;
      var staleTarget = items[i].target && items[i].target.isConnected === false;
      if (staleTarget || items[i].target === target ||
          rectsIntersect(items[i].rect || rectOf(items[i].target), newRect)) {
        this._clearRevealItem(items[i]);
      }
    }
    if (!group && this.vendor.revealItems.length >= 3) {
      this._clearRevealItem(this.vendor.revealItems[0]);
    }
    var seq = ++this.vendor.revealSeq;
    var routeEpoch = this.vendor.routeEpoch || 0;
    var startedAt = (group && group.startedAt != null) ? group.startedAt : nowMs();
    var origin = opts.origin || null;
    var item = {
      target: target, group: group, rect: { left: r0.left, top: r0.top, right: r0.right, bottom: r0.bottom },
      seq: seq, cleanup: null, _cleaned: false, _cancelled: false,
      // Input stays visible/typing stays immediate for dialog shells AND for
      // any route/tab card that contains native inputs/selects.
      inputSafe: opts.inputSafe === true || !!(
        target.querySelector && target.querySelector(REVEAL_INPUT_SELECTOR))
    };
    this.vendor.revealItems.push(item);
    this._scrollSourceDirty = true;
    if (!this.vendor.revealPending) this.vendor.revealPending = [];
    var pending = { target: target, rect: item.rect, seq: seq, cancelled: false };
    this.vendor.revealPending.push(pending);
    this._transitionOwner = 'decrypt';
    this._revealTarget = target;
    this._revealRect = item.rect;
    function removePending() {
      var ix = self.vendor.revealPending ? self.vendor.revealPending.indexOf(pending) : -1;
      if (ix >= 0) self.vendor.revealPending.splice(ix, 1);
    }
    function cleanup() {
      if (item._cleaned) return;
      item._cleaned = true;
      removePending();
      if (item._raf) cancelAnimationFrame(item._raf);
      item._raf = 0;
      if (item._guardTimer) { clearTimeout(item._guardTimer); item._guardTimer = null; }
      if (item._finishTimer) { clearTimeout(item._finishTimer); item._finishTimer = null; }
      try { if (item.engine) item.engine.destroy(); } catch (e) {}
      item.engine = null;
      if (item.out && item.out.parentNode) item.out.parentNode.removeChild(item.out);
      if (item.out) {
        var oi = self.overlays.indexOf(item.out);
        if (oi >= 0) self.overlays.splice(oi, 1);
      }
      var ri = self.vendor.revealItems.indexOf(item);
      if (ri >= 0) self.vendor.revealItems.splice(ri, 1);
      var ci = self.vendor.revealCleanups.indexOf(cleanup);
      if (ci >= 0) self.vendor.revealCleanups.splice(ci, 1);
      if (item.src) { item.src.width = 0; item.src.height = 0; }
      if (self._revealTarget === target) {
        self._revealTarget = null;
        self._revealRect = null;
      }
      if (!self.vendor.revealItems.length && self._transitionOwner === 'decrypt') {
        self._transitionOwner = null;
      }
      self._scrollSourceDirty = true;
    }
    item.cleanup = cleanup;
    this.vendor.revealCleanups.push(cleanup);

    // Overlay placement: follow a transformed local dialog host if present
    // so the mask stays glued to its entering animation. Teleported/fixed
    // dialogs (command palette, model-task drawer, modals) mount the overlay
    // inside their own top layer so it is never painted below the dialog.
    var host = null;
    var dialogHost = null;
    (function () {
      var p = target.parentElement;
      var vw = window.innerWidth || self.cssW || 1440;
      var vh = window.innerHeight || self.cssH || 900;
      while (p && p !== document.body && p !== document.documentElement && p !== self.root) {
        if (!dialogHost && p.matches && p.matches(
            '.palette-root, .model-task-drawer, .modal-backdrop, .shop-modal, ' +
            '.model-connection-modal, .model-connection-modal__panel, ' +
            '.app-drawer, .speech-fullscreen, .status-record-modal')) {
          dialogHost = p;
        }
        var cs = null;
        try { cs = window.getComputedStyle(p); } catch (e) {}
        if (!host && cs && cs.position && cs.position !== 'static' &&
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
        // Fixed viewport positioning (route overlays in root and dialog
        // overlays mounted on body) keeps target-relative rects exact.
        return {
          left: Math.round(targetRect.left), top: Math.round(targetRect.top),
          width: Math.max(1, Math.round(targetRect.width)),
          height: Math.max(1, Math.round(targetRect.height))
        };
      }
      var base = host;
      var hr = base.getBoundingClientRect();
      var sx = base.offsetWidth > 0 && hr.width > 0 ? hr.width / base.offsetWidth : 1;
      var sy = base.offsetHeight > 0 && hr.height > 0 ? hr.height / base.offsetHeight : 1;
      if (!isFinite(sx) || sx <= 0) sx = 1;
      if (!isFinite(sy) || sy <= 0) sy = 1;
      var left = (targetRect.left - hr.left) / sx - base.clientLeft;
      var top = (targetRect.top - hr.top) / sy - base.clientTop;
      return {
        left: Math.round(left * 10) / 10, top: Math.round(top * 10) / 10,
        width: Math.max(1, Math.round((targetRect.width / sx) * 10) / 10),
        height: Math.max(1, Math.round((targetRect.height / sy) * 10) / 10)
      };
    }
    var out = document.createElement('canvas');
    out.className = 'nc-vendor-overlay nc-decrypt-overlay' +
      ((dialogHost && !host) ? ' nc-decrypt-overlay--top' : '');
    out.setAttribute('aria-hidden', 'true');
    var initStyle = styleRectFor(r0);
    // Dialogs are mounted in their own top layer or teleported; a body-level
    // fixed overlay above the modal layer stays visible and is not patched away
    // by Vue re-renders of the dialog subtree.
    var appendHost = host || ((dialogHost && !host) ? (document.body || self.root) : self.root);
    out.style.cssText = 'position:' + (host ? 'absolute' : 'fixed') +
      ';left:' + initStyle.left + 'px;top:' + initStyle.top +
      'px;width:' + initStyle.width + 'px;height:' + initStyle.height +
      'px;z-index:' + ((dialogHost && !host) ? 20000 : 32) + ';pointer-events:none;display:block;';
    appendHost.appendChild(out);
    self.overlays.push(out);
    item.out = out;
    var src = document.createElement('canvas');
    item.src = src;
    // Start immediately at visual appearance with a safe structural fallback
    // raster (no waiting for HTML capture), then refine with a real safe
    // snapshot if it arrives early enough.
    var dpr0 = Math.min(1.35, window.devicePixelRatio || 1);
    this._drawRevealFallbackSource(src, target, r0, dpr0, item.inputSafe);
    function localOrigin(rect) {
      if (opts.keyboard || opts.from === 'center' || opts.from === 'keyboard') {
        return { x: rect.width * 0.5, y: rect.height * 0.5 };
      }
      if (opts.from === 'top') return { x: rect.width * 0.5, y: rect.height * 0.32 };
      if (opts.from === 'left') return { x: 0, y: rect.height * 0.5 };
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
      return { x: rect.width * 0.34, y: rect.height * 0.45 };
    }
    function radiusFor(rect, ox, oy) {
      return Math.max(
        Math.hypot(ox, oy),
        Math.hypot(rect.width - ox, oy),
        Math.hypot(ox, rect.height - oy),
        Math.hypot(rect.width - ox, rect.height - oy)
      ) + 12;
    }
    var startOrigin = localOrigin(r0);
    var originX = startOrigin.x;
    var originY = startOrigin.y;
    var maxRadius = radiusFor(r0, originX, originY);
    var cell = this._budget.decrypt >= 2 ? 16 : (this._budget.decrypt >= 1 ? 12 : 10);
    var engine = null;
    try {
      engine = NeuralVendor.createDecryptReveal({
        source: src, content: opts._engineContent || target, output: out, raster: true
      }, {
        radius: maxRadius, softness: 0.42, cell: cell, aspect: 0.75,
        colored: 0.9, color: '#a9c6ff', brightness: 1.28, legibility: 1,
        contrast: 1.15, exposure: 1.08, scramble: 0.10, scrambleSpeed: 10,
        edgeWidth: 0.24, edgeFlicker: 0.90, edgeGlow: 2.2, edgeTint: 0.90,
        aberration: 7.5, passthrough: 0.02, threshold: 0.005,
        background: '#08090b', smoothing: 0, liveReveal: true
      });
    } catch (e) { engine = null; }
    if (!engine) { cleanup(); return; }
    item.engine = engine;
    if (!out.width || out.width < 2) engine.resize();
    if (engine.invalidateSource) { try { engine.invalidateSource(); } catch (eI) {} }
    var duration = (group && group.duration)
      ? group.duration
      : clamp(320 + Math.sqrt(r0.width * r0.height) * 0.36, 360, 520);
    var lastRect = initStyle;
    var lastNow = nowMs();
    var sweepStarted = false;
    var finish = function () {};
    function isSensitiveFocus() {
      var ae = document.activeElement;
      if (!ae || ae === document.body) return false;
      var tag = String(ae.tagName || '').toLowerCase();
      return tag === 'input' || tag === 'textarea' || tag === 'select' || !!ae.isContentEditable;
    }
    var moveListener = null;
    cleanup.preservedMove = moveListener;
    function sweep() {
      item._raf = 0;
      if (item._cleaned) return;
      if (pending.cancelled || self.vendor.revealItems.indexOf(item) < 0 || !out.isConnected) { finish(); return; }
      if (!sweepStarted) {
        // Start the visible progress clock on the first painted sweep frame so
        // a slow software first frame cannot consume the whole transition
        // before the cipher/frontier ever appears. Composition targets share
        // one phase clock (group.startedAt) and one duration.
        sweepStarted = true;
        if (group) {
          if (group.startedAt == null) group.startedAt = nowMs();
          startedAt = group.startedAt;
        } else {
          startedAt = nowMs();
        }
        if (item._guardTimer) clearTimeout(item._guardTimer);
        item._guardTimer = setTimeout(function () { finish(); }, duration + 420);
        if (engine.setReveal) engine.setReveal(0, originX, originY, maxRadius);
      }
      var crNow = target.getBoundingClientRect();
      var vhNow = window.innerHeight || self.cssH;
      if (!target.isConnected || !crNow.width || !crNow.height ||
          crNow.bottom <= 0 || crNow.top >= vhNow) { finish(); return; }
      if (!item.inputSafe && isSensitiveFocus()) {
        var ae = document.activeElement;
        if (ae && target.contains && target.contains(ae)) { finish(); return; }
      }
      item.rect = { left: crNow.left, top: crNow.top, right: crNow.right, bottom: crNow.bottom };
      var cur = styleRectFor(crNow);
      if (cur.left !== lastRect.left || cur.top !== lastRect.top ||
          cur.width !== lastRect.width || cur.height !== lastRect.height) {
        out.style.left = cur.left + 'px';
        out.style.top = cur.top + 'px';
        out.style.width = cur.width + 'px';
        out.style.height = cur.height + 'px';
        lastRect = cur;
        var lo = localOrigin(crNow);
        originX = lo.x;
        originY = lo.y;
        maxRadius = radiusFor(crNow, originX, originY);
      }
      var curNow = nowMs();
      var p = clamp((curNow - startedAt) / duration, 0, 1);
      if (engine.setReveal) engine.setReveal(p, originX, originY, maxRadius);
      if (p < 1) {
        item._raf = requestAnimationFrame(sweep);
      } else {
        finish();
      }
    }
    item._guardTimer = setTimeout(function () { finish(); }, duration + 900);
    item._raf = requestAnimationFrame(sweep);
    removePending();
    var moveListener2 = function (ev) {
      if (!target.isConnected) { finish(); return; }
      if (self._programmaticScrollResetMatches()) {
        self._shortenProgrammaticScrollReset();
        return;
      }
      var r = target.getBoundingClientRect();
      if (item.rect && (Math.abs(r.left - item.rect.left) > 2 ||
          Math.abs(r.top - item.rect.top) > 2)) finish();
    };
    item._moveListener = moveListener2;
    window.addEventListener('scroll', moveListener2, true);
    var resizeListener = function () { finish(); };
    item._resizeListener = resizeListener;
    window.addEventListener('resize', resizeListener);
    var priorCleanup = cleanup;
    // cleanup wrapper removes listeners added after initial definition
    var wrappedCleanup = function () {
      if (item._moveListener) {
        window.removeEventListener('scroll', item._moveListener, true);
        item._moveListener = null;
      }
      if (item._resizeListener) {
        window.removeEventListener('resize', item._resizeListener);
        item._resizeListener = null;
      }
      priorCleanup();
      var wi = self.vendor.revealCleanups.indexOf(wrappedCleanup);
      if (wi >= 0) self.vendor.revealCleanups.splice(wi, 1);
    };
    finish = wrappedCleanup;
    var idxC = self.vendor.revealCleanups.indexOf(cleanup);
    if (idxC >= 0) self.vendor.revealCleanups[idxC] = wrappedCleanup;
    item.cleanup = wrappedCleanup;
  };

  // selectBurst is retained as a no-op compatibility hook: the original
  // Canvas UI ParticleSelect renders its own particle trajectory.
  // selectBurst is retained as a no-op compatibility hook: the original
  // Canvas UI ParticleSelect renders its own particle trajectory.
  Scene.prototype.selectBurst = function () {};
  Scene.prototype._renderBursts = function () {};
  Scene.prototype._renderDecrypts = function () {};

  Scene.prototype.getStats = function () {
    return {
      backend: this.stats.backend,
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
      autoMode: this._autoMode,
      budget: { thread: this._budget.thread, vhs: this._budget.vhs,
                scroll: this._budget.scroll, decrypt: this._budget.decrypt },
      layers: this.stats.layers,
      reasons: this._reasons.slice(-8),
      caps: this._caps,
      brainTiming: {
        posterRequestedAt: BRAIN_TIMING.posterRequestedAt,
        posterLoadedAt: BRAIN_TIMING.posterLoadedAt,
        posterFailedAt: BRAIN_TIMING.posterFailedAt,
        atlasRequestedAt: BRAIN_TIMING.atlasRequestedAt,
        atlasLoadedAt: BRAIN_TIMING.atlasLoadedAt,
        atlasFailedAt: BRAIN_TIMING.atlasFailedAt,
        firstDrawnAt: BRAIN_TIMING.firstDrawnAt,
        firstAtlasFrameAt: BRAIN_TIMING.firstAtlasFrameAt
      }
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
    version: VERSION,
    brainFrames: BRAIN_FRAMES,
    get current() { return STATE.inst; },
    stats: function () { return STATE.inst ? STATE.inst.getStats() : null; }
  };
})(typeof window === 'undefined' ? globalThis : window);
