const canvasDimensionLimits = new WeakMap<WebGLRenderingContext | WebGL2RenderingContext, number>();

function getCanvasPixelRatio(
  element: HTMLElement,
  context?: WebGLRenderingContext | WebGL2RenderingContext,
): number {
  const scale = window.visualViewport?.scale || 1;
  const requested = Math.min(window.devicePixelRatio || 1, 2) * scale;
  const width = Math.max(element.clientWidth, 1);
  const height = Math.max(element.clientHeight, 1);
  let maxDimension = 8192;
  if (context) {
    let limit = canvasDimensionLimits.get(context);
    if (limit === undefined) {
      limit = Math.min(
        maxDimension,
        context.getParameter(context.MAX_TEXTURE_SIZE),
        context.getParameter(context.MAX_RENDERBUFFER_SIZE),
      );
      canvasDimensionLimits.set(context, limit);
    }
    maxDimension = limit;
  }
  return Math.min(
    requested,
    maxDimension / Math.max(width, height),
    Math.sqrt(16_777_216 / (width * height)),
  );
}

function createCanvasResizeObserver(onResize: () => void) {
  const viewport = window.visualViewport;
  let frame = 0;
  let disconnected = false;
  const schedule = () => {
    if (frame || disconnected) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      onResize();
    });
  };
  const observer = new ResizeObserver(schedule);
  window.addEventListener("resize", schedule, { passive: true });
  viewport?.addEventListener("resize", schedule, { passive: true });
  return {
    observe(element: Element, options?: ResizeObserverOptions) {
      observer.observe(element, options);
    },
    unobserve(element: Element) {
      observer.unobserve(element);
    },
    disconnect() {
      disconnected = true;
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", schedule);
      viewport?.removeEventListener("resize", schedule);
    },
  };
}

type HtmlInCanvasContext = CanvasRenderingContext2D & {
  drawElementImage: (element: Element, x: number, y: number) => DOMMatrix | void;
};

type HtmlInCanvasElement = HTMLCanvasElement & {
  updateElementGeometry?: (
    element: Element,
    options: { canvasTransform: DOMMatrix },
  ) => void;
};

function isHtmlInCanvasBlocked(): boolean {
  if (typeof navigator === "undefined") return false;
  const platform = (navigator as Navigator & {
    userAgentData?: { platform?: string };
  }).userAgentData?.platform;
  return platform === "Android" || /Android/i.test(navigator.userAgent);
}

function prepareHtmlInCanvas(source: HTMLCanvasElement, content: HTMLElement) {
  if ("content" in source) {
    source.setAttribute("content", "drawable");
    content.setAttribute("drawable", "");
  } else {
    source.setAttribute("layoutsubtree", "");
  }
}

const captureBackdrops = new WeakMap<
  HTMLCanvasElement,
  { at: number; layers: string[] }
>();

function captureBackdrop(source: HTMLCanvasElement): string[] {
  const now = performance.now();
  const cached = captureBackdrops.get(source);
  if (cached && now - cached.at < 500) return cached.layers;
  const layers: string[] = [];
  for (let node: Element | null = source; node; node = node.parentElement) {
    const color = getComputedStyle(node).backgroundColor;
    let alpha = 1;
    if (!color || color === "transparent") {
      alpha = 0;
    } else {
      const slash = /\/\s*([\d.]+)(%?)\s*\)$/.exec(color);
      const rgba = /^rgba\(([^)]+)\)$/.exec(color);
      if (slash) alpha = Number(slash[1]) / (slash[2] ? 100 : 1);
      else if (rgba) alpha = Number(rgba[1].split(",")[3] ?? 1);
    }
    if (!(alpha > 0)) continue;
    layers.unshift(color);
    if (alpha >= 1) break;
  }
  captureBackdrops.set(source, { at: now, layers });
  return layers;
}

function drawHtmlInCanvas(
  source: HTMLCanvasElement,
  context: CanvasRenderingContext2D,
  content: HTMLElement,
  fillBackdrop = false,
) {
  if (fillBackdrop) {
    for (const color of captureBackdrop(source)) {
      context.fillStyle = color;
      context.fillRect(0, 0, source.width, source.height);
    }
  }
  const transform = (context as HtmlInCanvasContext).drawElementImage(content, 0, 0);
  const canvas = source as HtmlInCanvasElement;
  if (transform && typeof canvas.updateElementGeometry === "function") {
    canvas.updateElementGeometry(content, { canvasTransform: transform });
  }
}

function resolveOptions<T extends object>(
  defaults: T,
  options: Partial<T>,
): Partial<T> {
  const resolved: Partial<T> = {};
  for (const key of Object.keys(options) as (keyof T)[]) {
    const value = options[key];
    resolved[key] = value === undefined ? defaults[key] : value;
  }
  return resolved;
}

export interface ParticleScrollOptions {
  /** Viewport fraction of the formation line. Content assembles as it scrolls up past this line and dissolves back below it. */
  point?: number;
  /** Height in CSS pixels of the transition band where particles progressively reassemble. */
  band?: number;
  /** Grain spacing in CSS pixels. Smaller values mean finer, denser sand. */
  density?: number;
  /** Size of fully scattered dust grains in CSS pixels. Grains grow to cover their cell as they land. */
  size?: number;
  /** Maximum distance in CSS pixels particles scatter from their home position. */
  spread?: number;
  /** Downward bias of the scattered cloud (-1 to 1), like sand settling. Negative values lift it. */
  gravity?: number;
  /** Idle float speed of scattered particles (0 to 1). 0 freezes the cloud. */
  drift?: number;
  /** Sideways arc in CSS pixels particles take while flying home. */
  swirl?: number;
  /** Per-particle randomness of reassembly timing (0 to 1). */
  stagger?: number;
  /** Opacity of fully scattered particles (0 to 1). */
  fade?: number;
  /** Seconds a row of dust takes to condense into the page once the reveal reaches it. */
  settle?: number;
  /** Seconds the damped scroll takes to catch up with the real scroll. Higher feels more fluid. */
  smoothing?: number;
  /** Adminbot adapter: maximum vertical lag offset (CSS px) for scattered
   * content particles so the frontier stays anchored to its own rows. */
  lagLimit?: number;
}

export interface ParticleScrollPreparedFrame {
  /** Adminbot adapter prepared frame identifier. */
  id?: number | string | null;
  host?: unknown;
  epoch?: number;
  layoutRevision?: number;
  /** Scroll metrics captured for this frame (host client coordinates). */
  top: number;
  left: number;
  width: number;
  height: number;
  dpr: number;
  /** Raster surface in document/content coordinates (absolute surface). */
  surfaceWidth: number;
  surfaceHeight: number;
  surfaceDocTop: number;
  maxX?: number;
  /** Optional metrics fallback for standard/default mode. */
  scrollHeight?: number;
  clientHeight?: number;
  scrollTop?: number;
}

export interface ParticleScrollElements {
  source: HTMLCanvasElement;
  content: HTMLElement;
  output: HTMLCanvasElement;
  /** Adminbot compatibility adapter: source canvas already contains raster snapshot pixels. */
  raster?: boolean;
  /** Adminbot adapter: raster source stores only safe opaque pixels; holes stay
   * transparent so native interactive DOM remains visible beneath. */
  coverAlpha?: boolean;
  /** Adminbot adapter: local section metrics (defaults to element scroll metrics). */
  metrics?: () => { scrollTop: number; scrollHeight: number; clientHeight: number };
  /** Adminbot adapter: explicit local row progress (0 scattered .. 1 clean). */
  rowTarget?: (docRowY: number, prepared?: ParticleScrollPreparedFrame) => number;
  /** Adminbot adapter: synchronize the raster source with the current
      scroll/layout before the frame uploads it (no async capture here).
      Returns the actual prepared frame or null when no valid frame exists. */
  beforeFrame?: () => ParticleScrollPreparedFrame | null;
  /** Adminbot adapter: called only after the frame layers were drawn.
      `ok` is false on upload/context/no-frame errors so the adapter can restore
      native DOM without touching a newer confirmed frame. */
  onFrameConfirmed?: (
    frameId: number | string | null,
    info: { ok: boolean; rowsAssembled?: boolean; reason?: string },
  ) => void;
}

export interface ParticleScrollInstance {
  setOptions: (options: ParticleScrollOptions) => void;
  resize: () => void;
  destroy: () => void;
  /** Adminbot adapter: wake the original loop after local source/metrics changed. */
  poke?: () => void;
  /** Adminbot adapter: mark the raster source texture dirty before the next frame. */
  invalidateSource?: () => void;
}

const DEFAULTS: Required<ParticleScrollOptions> = {
  point: 0.68,
  band: 420,
  density: 2,
  size: 1.25,
  spread: 220,
  gravity: 0.35,
  drift: 0.7,
  swirl: 60,
  stagger: 0.7,
  fade: 0.85,
  settle: 1.2,
  smoothing: 0.6,
  lagLimit: 400,
};

type PaintableCanvas = HTMLCanvasElement & {
  onpaint?: (() => void) | null;
  requestPaint?: () => void;
};

type ElementImageContext = CanvasRenderingContext2D & {
  drawElementImage?: (element: Element, x: number, y: number) => void;
};

const HASH = `
float hash (vec2 p) {
  return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}`;

const QUAD_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec2 aPos;
out vec2 vUv;
void main () {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`;

const BASE_FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 outColor;
uniform sampler2D uContent;
uniform sampler2D uRowTex;
uniform vec2 uRes;
uniform float uDensity;
uniform float uRowCount;
uniform float uStagger;
uniform float uMaxX;
uniform float uCover;
uniform float uAlphaMask;
uniform float uScroll;
uniform float uWinStart;
uniform vec3 uBg;
${HASH}
void main () {
  vec2 px = vec2(vUv.x, 1.0 - vUv.y) * uRes;
  vec2 cell = floor(vec2(px.x, px.y + uScroll) / uDensity);
  float h1 = hash(cell);
  float d = h1 * uStagger;
  int row = int(clamp(cell.y - uWinStart, 0.0, uRowCount - 1.0));
  float p = texelFetch(uRowTex, ivec2(row, 0), 0).r;
  float t = clamp((p - d) / max(1.0 - d, 1e-3), 0.0, 1.0);
  float inBounds = step(px.x, uMaxX * uRes.x);
  vec4 tex = texture(uContent, vec2(vUv.x, 1.0 - vUv.y));
  float coverA = mix(1.0, tex.a, uAlphaMask);
  if (uAlphaMask > 0.5) {
    // R04-01 content-shape raster: only assembled glyph/content pixels are
    // painted over the live page (gaps, rounded corners and glass stay
    // native). Dispersion lives in a bounded core (rawP peaks mid-band,
    // zero at both source-matched boundaries) and breaks up per document
    // cell/content shape; assembled coverage cross-fades smoothly with the
    // particle pass instead of snapping on a straight line.
    vec2 c2 = cell;
    float d2 = d;
    float p2 = p;
    float rawP = 4.0 * p2 * (1.0 - p2);
    float h5 = hash(c2 + vec2(11.3, 4.7));
    float rawCell = clamp(rawP * (1.0 + 0.5 * h5), 0.0, 1.0);
    float disp = clamp((rawCell - d2) / max(1.0 - d2, 1e-3), 0.0, 1.0);
    float tShape = 1.0 - disp;
    float solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, tShape));
    outColor = vec4(tex.rgb, tex.a * solid * inBounds);
  } else {
    float vis = step(0.9995, t) * inBounds;
    outColor = vec4(mix(uBg, tex.rgb, vis * tex.a), uCover * coverA);
  }
}`;

const POINT_VERT = `#version 300 es
precision highp float;
uniform sampler2D uRowTex;
uniform vec2 uRes;
uniform vec2 uGrid;
uniform float uDensity;
uniform float uStagger;
uniform float uSpread;
uniform float uGravity;
uniform float uDrift;
uniform float uSwirl;
uniform float uTime;
uniform float uFade;
uniform float uSize;
uniform float uDpr;
uniform float uMaxX;
uniform float uLag;
uniform float uScroll;
uniform float uWinStart;
uniform float uAlphaMask;
out vec2 vCenter;
out float vSize;
out float vAlpha;
out float vLod;
out float vMerge;
out float vSolid;
${HASH}
void main () {
  float fid = float(gl_VertexID);
  vec2 local = vec2(mod(fid, uGrid.x), floor(fid / uGrid.x));
  vec2 cell = vec2(local.x, local.y + uWinStart);
  float h1 = hash(cell);
  float h2 = hash(cell + vec2(1.7, 9.1));
  float h3 = hash(cell + vec2(5.5, 2.9));
  float h4 = hash(cell + vec2(8.4, 4.2));
  float d = h1 * uStagger;
  vec2 home = vec2(
    (cell.x + 0.5) * uDensity,
    (cell.y + 0.5) * uDensity - uScroll
  );
  int row = int(clamp(local.y, 0.0, uGrid.y - 1.0));
  float p = texelFetch(uRowTex, ivec2(row, 0), 0).r;
  float t = clamp((p - d) / max(1.0 - d, 1e-3), 0.0, 1.0);
  float solid = 0.0;
  if (uAlphaMask > 0.5) {
    float rawP = 4.0 * p * (1.0 - p);
    float h5 = hash(cell + vec2(11.3, 4.7));
    float rawCell = clamp(rawP * (1.0 + 0.5 * h5), 0.0, 1.0);
    float disp = clamp((rawCell - d) / max(1.0 - d, 1e-3), 0.0, 1.0);
    t = 1.0 - disp;
    solid = mix(0.18, 1.0, smoothstep(0.86, 0.995, t));
  }
  float e = 1.0 - pow(1.0 - t, 3.0);
  float vis = (1.0 - step(0.9995, t))
    * step(home.x, uMaxX * uRes.x)
    * step(home.y, uRes.y)
    * step(-uDensity, home.y);
  if (vis < 0.5) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    vCenter = vec2(0.0);
    vSize = 0.0;
    vAlpha = 0.0;
    vLod = 0.0;
    vMerge = 0.0;
    vSolid = 1.0;
    return;
  }
  vec2 dir = normalize(vec2(h2 - 0.5, h3 - 0.5) + vec2(1e-4, 0.0));
  float reach = 0.08 + 0.92 * pow(h4, 2.4);
  vec2 off = dir * uSpread * reach;
  off.y += uGravity * uSpread * (0.25 + 0.75 * h4);
  vec2 scat = home + off;
  vec2 pos = mix(scat, home, e);
  vec2 perp = vec2(-dir.y, dir.x);
  pos += perp * (h2 - 0.5) * 2.0 * uSwirl * sin(e * 3.14159);
  float tt = uTime * uDrift;
  float amp = (1.0 - e) * (uSpread * 0.05 + 2.5);
  pos += vec2(
    sin(tt * (4.0 + 5.0 * h2) + h3 * 40.0),
    cos(tt * (3.5 + 5.5 * h3) + h2 * 40.0)
  ) * amp;
  pos.y += uLag * (1.0 - e) * (0.5 + 0.5 * h4);
  pos += vec2(h4 - 0.5, h1 - 0.5) * uDensity * 3.0
    * (1.0 - smoothstep(0.5, 0.85, t));
  float grow = smoothstep(0.55, 1.0, e);
  float sizeCss = mix(uSize, uDensity * 1.3, grow);
  vCenter = home;
  vSize = sizeCss;
  vAlpha = mix(uFade, 1.0, e);
  vLod = (1.0 - e) * 1.5;
  vMerge = smoothstep(0.75, 0.97, t);
  vSolid = solid;
  gl_Position = vec4(
    pos.x / uRes.x * 2.0 - 1.0,
    1.0 - pos.y / uRes.y * 2.0,
    0.0,
    1.0
  );
  gl_PointSize = max(sizeCss * uDpr, 1.0);
}`;

const POINT_FRAG = `#version 300 es
precision highp float;
uniform sampler2D uContent;
uniform vec2 uRes;
in vec2 vCenter;
in float vSize;
in float vAlpha;
in float vLod;
in float vMerge;
in float vSolid;
out vec4 outColor;
void main () {
  vec2 o = gl_PointCoord - 0.5;
  vec2 uv = clamp((vCenter + o * vSize) / uRes, 0.0, 1.0);
  vec4 tex = textureLod(uContent, uv, vLod);
  float circle = 1.0 - smoothstep(0.25, 0.5, length(o));
  float mask = mix(circle, 1.0, vMerge);
  float a = vAlpha * mask * tex.a * (1.0 - vSolid);
  if (a < 0.01) discard;
  outColor = vec4(tex.rgb, a);
}`;

export function supportsHtmlInCanvas(): boolean {
  if (typeof document === "undefined" || isHtmlInCanvasBlocked()) return false;
  const probe = document.createElement("canvas") as PaintableCanvas;
  const ctx = probe.getContext("2d") as ElementImageContext | null;
  return Boolean(
    ctx &&
    typeof ctx.drawElementImage === "function" &&
    typeof probe.requestPaint === "function",
  );
}

export function createParticleScroll(
  elements: ParticleScrollElements,
  options: ParticleScrollOptions = {},
): ParticleScrollInstance | null {
  const config = { ...DEFAULTS, ...resolveOptions(DEFAULTS, options) };
  const { source, content, output } = elements;
  const metrics = () => {
    if (typeof elements.metrics === "function") {
      const m = elements.metrics();
      return {
        scrollTop: Number(m.scrollTop) || 0,
        scrollHeight: Math.max(1, Number(m.scrollHeight) || 1),
        clientHeight: Math.max(1, Number(m.clientHeight) || 1),
      };
    }
    return {
      scrollTop: content.scrollTop,
      scrollHeight: Math.max(1, content.scrollHeight),
      clientHeight: Math.max(1, content.clientHeight),
    };
  };

  const sourceCtx = source.getContext("2d") as ElementImageContext | null;
  const paintable = source as PaintableCanvas;
  const nativeHtml = Boolean(
    !isHtmlInCanvasBlocked() &&
    source.contains(content) &&
    sourceCtx &&
    typeof sourceCtx.drawElementImage === "function" &&
    typeof paintable.requestPaint === "function",
  );
  // Adminbot compatibility adapter: original HTML-in-Canvas path when
  // available; otherwise adapter supplies pre-rendered section pixels in
  // `source`; the original shader/algorithm below stays unchanged.
  const rasterMode = !nativeHtml && Boolean(elements.raster);
  const htmlInCanvas = nativeHtml || rasterMode;

  if (!htmlInCanvas) return null;

  const gl = output.getContext("webgl2", {
    alpha: true,
    depth: false,
    stencil: false,
    antialias: false,
    premultipliedAlpha: false,
  });
  if (!gl || gl.isContextLost()) return null;

  if (nativeHtml) prepareHtmlInCanvas(source, content);

  let contentDirty = false;
  let wake = () => {};

  if (nativeHtml) {
    paintable.onpaint = () => {
      try {
        sourceCtx!.reset();
        drawHtmlInCanvas(source, sourceCtx!, content);
        contentDirty = true;
        wake();
      } catch {}
    };
  }

  function compile(type: number, text: string): WebGLShader {
    const shader = gl!.createShader(type)!;
    gl!.shaderSource(shader, text);
    gl!.compileShader(shader);
    if (!gl!.getShaderParameter(shader, gl!.COMPILE_STATUS)) {
      console.error(
        "ParticleScroll shader error:",
        gl!.getShaderInfoLog(shader),
      );
    }
    return shader;
  }

  function link(vertText: string, fragText: string) {
    const vert = compile(gl!.VERTEX_SHADER, vertText);
    const frag = compile(gl!.FRAGMENT_SHADER, fragText);
    const program = gl!.createProgram()!;
    gl!.attachShader(program, vert);
    gl!.attachShader(program, frag);
    gl!.linkProgram(program);
    const uniforms: Record<string, WebGLUniformLocation> = {};
    const count = gl!.getProgramParameter(program, gl!.ACTIVE_UNIFORMS);
    for (let i = 0; i < count; i++) {
      const info = gl!.getActiveUniform(program, i)!;
      uniforms[info.name] = gl!.getUniformLocation(program, info.name)!;
    }
    return { program, vert, frag, uniforms };
  }

  const base = link(QUAD_VERT, BASE_FRAG);
  const points = link(POINT_VERT, POINT_FRAG);

  const quadVao = gl.createVertexArray()!;
  gl.bindVertexArray(quadVao);
  const quad = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, quad);
  gl.bufferData(
    gl.ARRAY_BUFFER,
    new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
    gl.STATIC_DRAW,
  );
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const pointVao = gl.createVertexArray()!;

  const contentTexture = gl.createTexture()!;
  gl.bindTexture(gl.TEXTURE_2D, contentTexture);
  gl.texParameteri(
    gl.TEXTURE_2D,
    gl.TEXTURE_MIN_FILTER,
    gl.LINEAR_MIPMAP_LINEAR,
  );
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texImage2D(
    gl.TEXTURE_2D,
    0,
    gl.RGBA,
    1,
    1,
    0,
    gl.RGBA,
    gl.UNSIGNED_BYTE,
    new Uint8Array([0, 0, 0, 0]),
  );
  gl.generateMipmap(gl.TEXTURE_2D);

  let contentMaxX = 1;

  const rowTex = gl.createTexture()!;
  gl.bindTexture(gl.TEXTURE_2D, rowTex);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  let rowProgress = new Float32Array(0);
  let rowWindow = new Float32Array(0);
  // Adapter rowTarget mode: only the visible document row window (plus margin)
  // is retained; progress follows absolute row numbers across window shifts.
  let rowWinProgress = new Float32Array(0);
  let rowWinStart = 0;
  let rowWinDensity = 0;
  let rowsAnimating = false;
  let rowsAssembled = false;

  let bg: [number, number, number] = [0, 0, 0];
  const bgProbe = document.createElement("canvas");
  bgProbe.width = bgProbe.height = 1;
  const bgCtx = bgProbe.getContext("2d", { willReadFrequently: true });

  function syncBgColor() {
    if (!bgCtx) return;
    let el: Element | null = content;
    while (el) {
      const css = getComputedStyle(el).backgroundColor;
      if (css && css !== "transparent") {
        bgCtx.clearRect(0, 0, 1, 1);
        bgCtx.fillStyle = css;
        bgCtx.fillRect(0, 0, 1, 1);
        const [r, g, b, a] = bgCtx.getImageData(0, 0, 1, 1).data;
        if (a > 0) {
          bg = [r / 255, g / 255, b / 255];
          return;
        }
      }
      el = el.parentElement;
    }
    bg = [0, 0, 0];
  }

  function fallbackPreparedFrame(): ParticleScrollPreparedFrame {
    const m = metrics();
    const w = Math.max(1, output.clientWidth);
    const h = Math.max(1, output.clientHeight);
    const dpr = getCanvasPixelRatio(output, gl);
    return {
      id: null,
      top: m.scrollTop,
      left: 0,
      width: w,
      height: h,
      dpr,
      surfaceWidth: w,
      surfaceHeight: h,
      surfaceDocTop: m.scrollTop,
      scrollHeight: m.scrollHeight,
      clientHeight: m.clientHeight,
      scrollTop: m.scrollTop,
    };
  }

  function prepareFrame(): ParticleScrollPreparedFrame | null {
    let prepared: ParticleScrollPreparedFrame | null = null;
    if (typeof elements.beforeFrame === "function") {
      try {
        prepared = elements.beforeFrame() || null;
      } catch {
        prepared = null;
      }
    } else {
      prepared = fallbackPreparedFrame();
    }
    if (!prepared) return null;
    if (
      !isFinite(prepared.surfaceWidth) || prepared.surfaceWidth <= 0 ||
      !isFinite(prepared.surfaceHeight) || prepared.surfaceHeight <= 0 ||
      !isFinite(prepared.dpr) || prepared.dpr <= 0 ||
      !isFinite(prepared.top)
    ) {
      return null;
    }
    return prepared;
  }

  function syncCanvasSize(prepared?: ParticleScrollPreparedFrame) {
    const frame = prepared || fallbackPreparedFrame();
    const dpr = Math.max(0.1, Number(frame.dpr) || 1);
    const width = Math.max(1, Math.round(frame.surfaceWidth * dpr));
    const height = Math.max(1, Math.round(frame.surfaceHeight * dpr));
    if (output.width !== width || output.height !== height) {
      output.width = width;
      output.height = height;
    }
    contentMaxX = Math.min(
      1,
      Math.max(0.05, Number(frame.maxX) || 1),
    );
    if (nativeHtml) {
      const sourceWidth = Math.max(1, Math.round(source.clientWidth * dpr));
      const sourceHeight = Math.max(1, Math.round(source.clientHeight * dpr));
      if (source.width !== sourceWidth || source.height !== sourceHeight) {
        source.width = sourceWidth;
        source.height = sourceHeight;
      }
      paintable.requestPaint!();
    } else if (rasterMode) {
      contentDirty = true;
    }
  }

  const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  let reducedMotion = motionQuery.matches;

  let time = 0;
  let introDone = false;
  let introWait = 0;
  let introReady = false;
  let scrollSmooth = metrics().scrollTop;
  syncCanvasSize();
  syncBgColor();

  function uploadContent(): boolean {
    if (!htmlInCanvas || !contentDirty) return true;
    if (!gl || gl.isContextLost()) return false;
    introReady = true;
    syncBgColor();
    try {
      gl.bindTexture(gl.TEXTURE_2D, contentTexture);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        source,
      );
      gl.generateMipmap(gl.TEXTURE_2D);
      contentDirty = false;
      return true;
    } catch {
      contentDirty = true;
      return false;
    }
  }

  function rowTargetFor(
    docRowY: number,
    prepared?: ParticleScrollPreparedFrame,
  ) {
    if (typeof elements.rowTarget === "function") {
      try {
        return Math.min(
          Math.max(Number(elements.rowTarget(docRowY, prepared)) || 0, 0),
          1,
        );
      } catch {
        return 1;
      }
    }
    if (reducedMotion || !introDone) return 1;
    const m = prepared
      ? {
          scrollTop: Number(prepared.scrollTop ?? prepared.top) || 0,
          scrollHeight: Math.max(1, Number(prepared.scrollHeight) || 1),
          clientHeight: Math.max(1, Number(prepared.clientHeight) || 1),
        }
      : metrics();
    const h = Math.max(Number(prepared?.height) || output.clientHeight, 1);
    const band = Math.max(config.band, 1);
    const max = m.scrollHeight - m.clientHeight;
    let line = Math.min(Math.max(config.point, 0), 1) * h;
    if (max <= 1) {
      line = h + band;
    } else {
      const endP = Math.min(
        Math.max((scrollSmooth - (max - h * 0.5)) / (h * 0.5), 0),
        1,
      );
      line += (h + band - line) * endP * endP;
    }
    const vy = docRowY - scrollSmooth;
    return Math.min(Math.max((line + band - vy) / band, 0), 1);
  }

  function updateRows(
    dt: number,
    density: number,
    winStart: number,
    winLen: number,
    scrollDelta: number,
    prepared: ParticleScrollPreparedFrame,
  ) {
    const explicitRowTarget = typeof elements.rowTarget === "function";
    if (!explicitRowTarget) {
      const docRows = Math.max(1, Math.ceil(metrics().scrollHeight / density));
      if (rowProgress.length !== docRows) {
        const next = new Float32Array(docRows);
        for (let i = 0; i < docRows; i++) {
          next[i] = rowTargetFor((i + 0.5) * density, prepared);
        }
        rowProgress = next;
      }
      if (rowWindow.length !== winLen) rowWindow = new Float32Array(winLen);
      rowsAnimating = false;
      let minP = 1;
      const settle = Math.max(config.settle, 0.05);
      for (let i = 0; i < docRows; i++) {
        const target = rowTargetFor((i + 0.5) * density, prepared);
        let p = rowProgress[i];
        const inWin = i >= winStart - 4 && i < winStart + winLen + 4;
        if (p !== target) {
          if (reducedMotion || !inWin) {
            p = target;
          } else {
            if (p < target) p = Math.min(p + dt / settle, target);
            else p = Math.max(p - dt / (settle * 0.6), target);
            if (p !== target) rowsAnimating = true;
          }
          rowProgress[i] = p;
        }
        if (inWin && p < minP) minP = p;
      }
      rowsAssembled = minP >= 0.9995;
      rowWindow.fill(1);
      const from = Math.min(Math.max(winStart, 0), docRows);
      const to = Math.min(winStart + winLen, docRows);
      if (to > from)
        rowWindow.set(rowProgress.subarray(from, to), from - winStart);
      gl!.bindTexture(gl!.TEXTURE_2D, rowTex);
      gl!.texImage2D(
        gl!.TEXTURE_2D,
        0,
        gl!.R32F,
        winLen,
        1,
        0,
        gl!.RED,
        gl!.FLOAT,
        rowWindow,
      );
      return;
    }
    // Explicit rowTarget window: retain only winStart..winStart+winLen with
    // margin, map progress by absolute row number, and initialise incoming
    // rows directly at their current target so a fast swipe cannot outrun
    // the per-row physics. density changes rebuild the window completely.
    const densityChanged = Math.abs(rowWinDensity - density) > 1e-4;
    if (
      densityChanged ||
      rowWinStart !== winStart ||
      rowWinProgress.length !== winLen
    ) {
      const next = new Float32Array(winLen);
      next.fill(-1);
      if (!densityChanged && rowWinProgress.length > 0) {
        const fromAbs = Math.max(winStart, rowWinStart);
        const toAbs = Math.min(
          winStart + winLen,
          rowWinStart + rowWinProgress.length,
        );
        for (let abs = fromAbs; abs < toAbs; abs++) {
          next[abs - winStart] = rowWinProgress[abs - rowWinStart];
        }
      }
      rowWinProgress = next;
      rowWinStart = winStart;
      rowWinDensity = density;
    }
    if (rowWindow.length !== winLen) rowWindow = new Float32Array(winLen);
    rowsAnimating = false;
    let minP = 1;
    const settle = Math.max(config.settle, 0.05);
    const speed = Math.abs(scrollDelta) / Math.max(dt, 1e-3);
    const catchScale = 1 + Math.min(speed / 900, 3);
    const activeSettle = Math.min(settle, 0.22);
    const upTime = Math.max(0.02, activeSettle / catchScale);
    const downTime = Math.max(0.02, (activeSettle * 0.6) / catchScale);
    for (let i = 0; i < winLen; i++) {
      const absRow = winStart + i;
      const target = rowTargetFor((absRow + 0.5) * density, prepared);
      let p = rowWinProgress[i];
      if (!(p >= 0)) {
        p = target;
      } else if (p !== target) {
        if (reducedMotion) {
          p = target;
        } else if (p < target) {
          p = Math.min(p + dt / upTime, target);
        } else {
          p = Math.max(p - dt / downTime, target);
        }
        if (p !== target) rowsAnimating = true;
      }
      rowWinProgress[i] = p;
      if (p < minP) minP = p;
    }
    rowsAssembled = minP >= 0.9995;
    rowWindow.fill(1);
    rowWindow.set(rowWinProgress, 0);
    gl!.bindTexture(gl!.TEXTURE_2D, rowTex);
    gl!.texImage2D(
      gl!.TEXTURE_2D,
      0,
      gl!.R32F,
      winLen,
      1,
      0,
      gl!.RED,
      gl!.FLOAT,
      rowWindow,
    );
  }

  function confirmFrame(
    frameId: unknown,
    ok: boolean,
    rows: boolean,
    reason?: string,
  ) {
    if (typeof elements.onFrameConfirmed !== "function") return;
    try {
      elements.onFrameConfirmed(frameId, {
        ok,
        rowsAssembled: rows,
        reason,
      });
    } catch {}
  }

  function render(
    dt: number,
    scrollDelta: number,
    prepared: ParticleScrollPreparedFrame,
  ) {
    if (!prepared) return false;
    syncCanvasSize(prepared);
    if (!gl || gl.isContextLost()) {
      confirmFrame(
        prepared.id ?? null,
        false,
        false,
        "context",
      );
      return false;
    }
    if (!uploadContent()) {
      confirmFrame(
        prepared.id ?? null,
        false,
        false,
        "upload",
      );
      return false;
    }
    const w = Math.max(1, Number(prepared.surfaceWidth) || 1);
    const h = Math.max(1, Number(prepared.surfaceHeight) || 1);
    const dpr = Math.max(0.1, Number(prepared.dpr) || output.width / w);
    const density = Math.max(
      Math.max(config.density, 1),
      Math.sqrt((w * h) / 800000),
    );
    const docTop = Number(prepared.surfaceDocTop) || 0;
    const gridX = Math.ceil(w / density);
    const explicitRowTarget = typeof elements.rowTarget === "function";
    let winStart: number;
    let winLen: number;
    if (explicitRowTarget) {
      // Source/window margin covers the lag and particle fallout around the
      // visible rows so fast movement never reads past the prepared rows.
      const baseStart = Math.floor(docTop / density);
      const marginRows = Math.max(
        4,
        Math.ceil((Math.max(0, config.lagLimit) + 12) / density) + 2,
      );
      winStart = Math.max(0, baseStart - marginRows);
      winLen =
        Math.ceil(h / density) + (baseStart - winStart) + marginRows + 2;
    } else {
      winStart = Math.floor(docTop / density);
      winLen = Math.ceil(h / density) + 2;
    }
    const stagger = Math.min(Math.max(config.stagger, 0), 0.95);
    updateRows(dt, density, winStart, winLen, scrollDelta, prepared);

    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, output.width, output.height);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, rowTex);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, contentTexture);

    gl.disable(gl.BLEND);
    gl.useProgram(base.program);
    gl.bindVertexArray(quadVao);
    gl.uniform1i(base.uniforms.uContent, 0);
    gl.uniform1i(base.uniforms.uRowTex, 1);
    gl.uniform2f(base.uniforms.uRes, w, h);
    gl.uniform1f(base.uniforms.uDensity, density);
    gl.uniform1f(base.uniforms.uRowCount, winLen);
    gl.uniform1f(base.uniforms.uStagger, stagger);
    gl.uniform1f(base.uniforms.uMaxX, contentMaxX);
    gl.uniform1f(base.uniforms.uCover, (nativeHtml || elements.coverAlpha) ? 1 : 0);
    gl.uniform1f(base.uniforms.uAlphaMask, elements.coverAlpha ? 1 : 0);
    gl.uniform1f(base.uniforms.uScroll, docTop);
    gl.uniform1f(base.uniforms.uWinStart, winStart);
    gl.uniform3f(base.uniforms.uBg, bg[0], bg[1], bg[2]);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

    if (!htmlInCanvas || rowsAssembled) {
      confirmFrame(prepared.id ?? null, true, rowsAssembled);
      return true;
    }
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(
      gl.SRC_ALPHA,
      gl.ONE_MINUS_SRC_ALPHA,
      gl.ONE,
      gl.ONE_MINUS_SRC_ALPHA,
    );
    gl.useProgram(points.program);
    gl.bindVertexArray(pointVao);
    gl.uniform1i(points.uniforms.uRowTex, 1);
    gl.uniform2f(points.uniforms.uRes, w, h);
    gl.uniform2f(points.uniforms.uGrid, gridX, winLen);
    gl.uniform1f(points.uniforms.uDensity, density);
    gl.uniform1f(points.uniforms.uStagger, stagger);
    gl.uniform1f(points.uniforms.uSpread, Math.max(config.spread, 0));
    gl.uniform1f(
      points.uniforms.uGravity,
      Math.min(Math.max(config.gravity, -1), 1),
    );
    gl.uniform1f(points.uniforms.uDrift, Math.max(config.drift, 0));
    gl.uniform1f(points.uniforms.uSwirl, Math.max(config.swirl, 0));
    gl.uniform1f(points.uniforms.uTime, time);
    gl.uniform1f(points.uniforms.uFade, Math.min(Math.max(config.fade, 0), 1));
    gl.uniform1f(points.uniforms.uSize, Math.max(config.size, 0.5));
    gl.uniform1f(points.uniforms.uDpr, dpr);
    gl.uniform1f(points.uniforms.uMaxX, contentMaxX);
    gl.uniform1i(points.uniforms.uContent, 0);
    gl.uniform1f(points.uniforms.uLag, lag);
    gl.uniform1f(points.uniforms.uAlphaMask, elements.coverAlpha ? 1 : 0);
    gl.uniform1f(points.uniforms.uScroll, docTop);
    gl.uniform1f(points.uniforms.uWinStart, winStart);
    gl.drawArrays(gl.POINTS, 0, gridX * winLen);
    gl.bindVertexArray(quadVao);
    gl.disable(gl.BLEND);
    confirmFrame(prepared.id ?? null, true, false);
    return true;
  }

  let raf = 0;
  let lastTime = performance.now();
  let destroyed = false;
  let running = false;
  let visible = true;
  let lag = 0;
  let lastScrollTop = metrics().scrollTop;

  function effectsDisabled() {
    try {
      return Boolean(
        content &&
          typeof content.closest === "function" &&
          content.closest('[data-quality="off"], [data-reduced="1"]'),
      );
    } catch {
      return false;
    }
  }

  function frame(now: number) {
    if (destroyed) return;
    if (!visible || effectsDisabled()) {
      running = false;
      return;
    }
    const delta = Math.min((now - lastTime) / 1000, 1 / 30);
    lastTime = now;
    time += delta;
    const prepared = prepareFrame();
    if (!prepared) {
      confirmFrame(null, false, false, "no-frame");
      running = false;
      return;
    }
    const scrollTop = Number(prepared.top) || 0;
    const scrollDelta = scrollTop - lastScrollTop;
    lag += scrollDelta;
    lastScrollTop = scrollTop;
    lag *= Math.exp(-delta / 0.22);
    const lagLimit = Math.max(0, config.lagLimit);
    lag = Math.min(Math.max(lag, -lagLimit), lagLimit);
    if (reducedMotion || Math.abs(lag) < 0.1) lag = 0;
    if (!introDone) {
      if (reducedMotion || !htmlInCanvas || typeof elements.rowTarget === "function") introDone = true;
      else if (introReady) {
        introWait += delta;
        if (introWait >= 1) introDone = true;
      }
    }
    const tau = config.smoothing;
    const k =
      reducedMotion || tau <= 0
        ? 1
        : 1 - Math.exp(-delta / Math.max(tau, 1e-4));
    scrollSmooth += (scrollTop - scrollSmooth) * k;
    if (Math.abs(scrollTop - scrollSmooth) < 0.5) scrollSmooth = scrollTop;
    const rendered = render(delta, scrollDelta, prepared);
    if (!rendered) {
      running = false;
      return;
    }
    if (
      !contentDirty &&
      scrollSmooth === scrollTop &&
      !rowsAnimating &&
      rowsAssembled &&
      introDone &&
      lag === 0
    ) {
      running = false;
      return;
    }
    raf = requestAnimationFrame(frame);
  }

  function start() {
    if (destroyed || running || !visible || effectsDisabled()) return;
    running = true;
    lastTime = performance.now();
    raf = requestAnimationFrame(frame);
  }

  wake = start;
  start();

  function onScroll() {
    if (effectsDisabled()) return;
    if (nativeHtml) paintable.requestPaint!();
    start();
  }
  content.addEventListener("scroll", onScroll, { passive: true });

  function onMotionChange() {
    reducedMotion = motionQuery.matches;
    start();
  }
  motionQuery.addEventListener("change", onMotionChange);

  const observer = createCanvasResizeObserver(() => {
    syncCanvasSize();
    start();
  });
  observer.observe(output);
  observer.observe(content);

  let intersecting = true;
  function syncVisibility() {
    visible = intersecting && document.visibilityState !== "hidden";
    if (visible) {
      start();
    } else if (running) {
      cancelAnimationFrame(raf);
      running = false;
    }
  }
  const intersection = new IntersectionObserver((entries) => {
    intersecting = entries[entries.length - 1]?.isIntersecting ?? true;
    syncVisibility();
  });
  document.addEventListener("visibilitychange", syncVisibility);
  // The Adminbot adapter anchors the output surface inside the scroll content.
  // Observe the scroll host itself: a fast wheel/touch jump can temporarily
  // place the previous surface outside the viewport, and that must not pause
  // the engine before beforeFrame can prepare the new surface.
  intersection.observe(content);

  return {
    setOptions(next) {
      next = resolveOptions(DEFAULTS, next);
      if (
        !Object.entries(next).some(
          ([key, value]) =>
            config[key as keyof ParticleScrollOptions] !== value,
        )
      )
        return;
      Object.assign(config, next);
      start();
    },
    resize() {
      syncCanvasSize();
      start();
    },
    poke() {
      start();
    },
    invalidateSource() {
      contentDirty = true;
      start();
    },
    destroy() {
      destroyed = true;
      cancelAnimationFrame(raf);
      content.removeEventListener("scroll", onScroll);
      observer.disconnect();
      intersection.disconnect();
      document.removeEventListener("visibilitychange", syncVisibility);
      motionQuery.removeEventListener("change", onMotionChange);
      gl!.deleteTexture(contentTexture);
      gl!.deleteTexture(rowTex);
      gl!.deleteProgram(base.program);
      gl!.deleteProgram(points.program);
      gl!.deleteShader(base.vert);
      gl!.deleteShader(base.frag);
      gl!.deleteShader(points.vert);
      gl!.deleteShader(points.frag);
      gl!.deleteBuffer(quad);
      gl!.deleteVertexArray(quadVao);
      gl!.deleteVertexArray(pointVao);
      try {
        const lose = gl!.getExtension("WEBGL_lose_context");
        if (lose) lose.loseContext();
      } catch {}
      if (nativeHtml) paintable.onpaint = null;
    },
  };
}
