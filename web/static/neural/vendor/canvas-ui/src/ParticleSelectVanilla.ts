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

export interface ParticleSelectItem {
  /** Value reported to onChange and submitted with forms. */
  value: string;
  /** Text shown in the menu and in the trigger. */
  label: string;
  /** Particle color for this item, as any CSS color. Falls back to `color`. */
  color?: string;
  /** Shows the item but skips it for selection. */
  disabled?: boolean;
  /** Optional visible group heading (native optgroup preserved by adapters). */
  group?: string;
}

export type ParticleSelectSide = "bottom" | "top" | "auto";

export type ParticleSelectMode = "particle" | "dither" | "ascii";

export interface ParticleSelectOptions {
  /** The choices. */
  items?: ParticleSelectItem[];
  /** Selected value. Pass it to control the select, or leave it out and use defaultValue. null clears it. */
  value?: string | null;
  /** Value selected on mount when `value` isn't passed. */
  defaultValue?: string | null;
  /** Muted text before the value, inside the trigger. Also names the select for screen readers. */
  label?: string;
  /** Text shown while nothing is selected. */
  placeholder?: string;
  /** Name of a hidden input, so the select submits with a form. */
  name?: string;
  /** Turns the select off. */
  disabled?: boolean;
  /** Particle color for items without their own, as any CSS color. Defaults to the text color. */
  color?: string;
  /** How the particles are drawn: square pixels, an 8x8 Bayer dither, or ASCII characters. */
  mode?: ParticleSelectMode;
  /** Particle size in CSS pixels. ASCII characters take two. */
  particleSize?: number;
  /** How far the cloud billows out around the menu (0 to 1). */
  spread?: number;
  /** Swirl in the cloud while particles fly (0 to 1). */
  turbulence?: number;
  /** Light and dark variation between particles (0 to 1). In dither mode it shades broad patches of the sheet. */
  shade?: number;
  /** Animation speed multiplier. */
  speed?: number;
  /** Show each item's color as a dot in the menu. */
  swatches?: boolean;
  /** Which side the menu opens on. "auto" flips it up when there's no room below. */
  side?: ParticleSelectSide;
  /** Render the menu over the trigger rect (decorative mirrors of an external list surface). */
  overlay?: boolean;
  /** Decorative mirror mode: no own interaction, focus or accessible roles. */
  passive?: boolean;
  /** Accessible name when there's no visible label. */
  ariaLabel?: string;
  /** Called with the new value when the user picks an item. */
  onChange?: ((value: string) => void) | null;
  /** Called when the menu opens or closes. */
  onOpenChange?: ((open: boolean) => void) | null;
  /** Technical callback fired once when the opening transition completes (or opens without motion). */
  onOpenComplete?: (() => void) | null;
}

export interface ParticleSelectElements {
  /** Element the select builds itself inside. */
  root: HTMLElement;
}

export interface ParticleSelectInstance {
  setOptions: (options: ParticleSelectOptions) => void;
  open: () => void;
  close: () => void;
  relayout: () => void;
  focus: () => void;
  destroy: () => void;
}

type Config = Required<
  Omit<
    ParticleSelectOptions,
    "items" | "value" | "defaultValue" | "onChange" | "onOpenChange" | "onOpenComplete"
  >
>;

const DEFAULTS: Config = {
  label: "",
  placeholder: "Select",
  name: "",
  disabled: false,
  color: "",
  mode: "particle",
  particleSize: 4,
  spread: 0.5,
  turbulence: 0.5,
  shade: 0.5,
  speed: 1,
  swatches: true,
  side: "auto",
  overlay: false,
  passive: false,
  ariaLabel: "",
};

type PaintableCanvas = HTMLCanvasElement & {
  onpaint?: (() => void) | null;
  requestPaint?: () => void;
};

type ElementImageContext = CanvasRenderingContext2D & {
  drawElementImage?: (element: Element, x: number, y: number) => void;
};

type RGB = [number, number, number];

const PAD = 40;
const STRIDE = 12;
const LAND = 0.12;
const MAX_CELLS = 16000;
const MAX_TEXT = 6000;
const CHECK_PATH = "M3.5 8.5 6.5 11.5 12.5 4.5";
const CHEVRON_PATH = "M4 6 8 10 12 6";
const STYLE_ID = "cui-particle-select-style";
const GLYPHS = ".:-=+*#%@";
const DITHER_SPLAT = 2.5;
const DITHER_INK = 0.04;
const SVG_NS = "http://www.w3.org/2000/svg";
const EASE = "cubic-bezier(.23,1,.32,1)";

const CSS = `.cui-ps{--cui-ps-bg:#fff;--cui-ps-fg:#171717;--cui-ps-muted:#737373;--cui-ps-border:rgb(0 0 0/.1);--cui-ps-hover:rgb(0 0 0/.045);--cui-ps-ring:#a3a3a3;--cui-ps-shadow:0 1px 2px rgb(0 0 0/.04),0 14px 36px -12px rgb(0 0 0/.16);position:relative;display:block;max-width:100%;min-width:0;font-family:inherit;font-size:var(--ps-font-size,14px);line-height:20px;color:var(--ps-fg,var(--cui-ps-fg));-webkit-tap-highlight-color:transparent}
.cui-ps[data-scheme=dark]{--cui-ps-bg:#171717;--cui-ps-fg:#fafafa;--cui-ps-muted:#a3a3a3;--cui-ps-border:rgb(255 255 255/.1);--cui-ps-hover:rgb(255 255 255/.06);--cui-ps-ring:#737373;--cui-ps-shadow:0 1px 2px rgb(0 0 0/.3),0 16px 40px -12px rgb(0 0 0/.65)}
.cui-ps-trigger{all:unset;box-sizing:border-box;position:relative;display:flex;align-items:center;gap:8px;width:100%;max-width:100%;height:var(--ps-height,40px);padding:0 12px 0 14px;border-radius:var(--ps-radius,10px);background:var(--ps-bg,var(--cui-ps-bg));box-shadow:inset 0 0 0 1px var(--ps-border,var(--cui-ps-border)),0 1px 2px rgb(0 0 0/.04);color:var(--ps-fg,var(--cui-ps-fg));font:inherit;cursor:pointer;user-select:none;-webkit-user-select:none;transition:background-color .15s ${EASE},transform .12s ${EASE}}
.cui-ps-trigger:hover{background:color-mix(in oklab,var(--ps-bg,var(--cui-ps-bg)),var(--ps-fg,var(--cui-ps-fg)) 3%)}
.cui-ps-trigger:active{transform:scale(.98)}
.cui-ps-trigger:focus-visible{outline:2px solid var(--ps-ring,var(--cui-ps-ring));outline-offset:2px}
.cui-ps-trigger:disabled{opacity:.5;cursor:not-allowed;transform:none}
.cui-ps-label{flex:none;color:var(--ps-muted,var(--cui-ps-muted))}
.cui-ps-value{display:grid;flex:1 1 auto;min-width:0;font-weight:500;text-align:left}
.cui-ps-value>span{grid-area:1/1;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.cui-ps-value>[data-sizer]{visibility:hidden}
.cui-ps-value[data-empty]>[data-current]{color:var(--ps-muted,var(--cui-ps-muted));font-weight:400}
.cui-ps-value[data-morph]>[data-current]{color:transparent}
.cui-ps-chevron{flex:none;width:14px;height:14px;margin-left:auto;color:var(--ps-muted,var(--cui-ps-muted));transition:transform .2s ${EASE}}
.cui-ps[data-open] .cui-ps-chevron{transform:rotate(180deg)}
.cui-ps-stage{position:absolute;z-index:50;overflow:hidden;pointer-events:none;margin:0;padding:0;border:0}
.cui-ps-host{position:absolute;z-index:50;margin:0;padding:0;border:0;pointer-events:none}
.cui-ps-box{box-sizing:border-box;width:100%;height:100%;padding:${PAD}px;pointer-events:none}
.cui-ps-popup{box-sizing:border-box;display:flex;flex-direction:column;margin:0;padding:8px;max-height:var(--ps-max-height,320px);overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;scrollbar-width:thin;border-radius:min(calc(var(--ps-radius,10px) + 8px),22px);background:var(--ps-bg,var(--cui-ps-bg));box-shadow:var(--ps-shadow,var(--cui-ps-shadow));color:var(--ps-muted,var(--cui-ps-muted));outline:none;pointer-events:auto}
.cui-ps-option{box-sizing:border-box;display:flex;flex:none;align-items:center;gap:10px;min-width:0;max-width:100%;padding:6px 8px 6px 10px;border-radius:min(var(--ps-radius,10px),14px);color:var(--ps-muted,var(--cui-ps-muted));cursor:pointer;white-space:normal;user-select:none;-webkit-user-select:none;transition:background-color .15s ${EASE},color .15s ${EASE}}
.cui-ps-text{min-width:0;max-width:100%;overflow-wrap:anywhere}
.cui-ps-option[data-highlighted]{background:var(--ps-hover,var(--cui-ps-hover));color:var(--ps-fg,var(--cui-ps-fg))}
.cui-ps-option[aria-selected=true]{color:var(--ps-fg,var(--cui-ps-fg));font-weight:500}
.cui-ps-option[aria-disabled=true]{opacity:.45;cursor:not-allowed}
.cui-ps-swatch{flex:none;width:8px;height:8px;border-radius:999px}
.cui-ps-check{flex:none;width:14px;height:14px;margin-left:auto;opacity:0}
.cui-ps-option[aria-selected=true] .cui-ps-check{opacity:1}
.cui-ps-group{display:flex;flex-direction:column;flex:none;min-width:0}
.cui-ps-group-label{padding:6px 8px 2px 10px;color:var(--ps-muted,var(--cui-ps-muted));font-size:11px;line-height:16px;letter-spacing:0.04em;text-transform:uppercase;white-space:normal;overflow-wrap:anywhere;pointer-events:none}
.cui-ps-canvas{position:absolute;z-index:60;display:block;pointer-events:none}`;

const PANEL_VS = `#version 300 es
layout(location = 0) in vec2 aPos;
uniform vec2 uRes;
uniform vec4 uRect;
out vec2 vUv;
void main() {
  vUv = aPos;
  vec2 p = uRect.xy + aPos * uRect.zw;
  vec2 clip = p / uRes * 2.0 - 1.0;
  gl_Position = vec4(clip.x, -clip.y, 0.0, 1.0);
}`;

const BAYER8_GLSL = `
float bayer8(vec2 p) {
  ivec2 q = ivec2(mod(p, 8.0));
  int s = q.x ^ q.y;
  int v = ((s & 1) << 5) | ((q.y & 1) << 4) | ((s & 2) << 2) | ((q.y & 2) << 1) | ((s & 4) >> 1) | ((q.y & 4) >> 2);
  return (float(v) + 0.5) / 64.0;
}`;

const PANEL_FS = `#version 300 es
precision highp float;
precision highp int;
in vec2 vUv;
uniform sampler2D uPanel;
uniform sampler2D uMask;
uniform vec2 uSize;
uniform vec4 uPopup;
uniform float uCell;
uniform vec2 uGrid;
uniform float uShadow;
uniform int uMode;
uniform float uDitherPx;
uniform float uCanvasH;
out vec4 outColor;
${BAYER8_GLSL}
float smoothMask(vec2 local) {
  vec2 last = max(uGrid - 1.0, vec2(0.0));
  vec2 g = clamp(local / uCell - 0.5, vec2(0.0), last);
  vec2 i0 = floor(g);
  vec2 f = g - i0;
  ivec2 a = ivec2(i0);
  ivec2 b = ivec2(min(i0 + 1.0, last));
  float m00 = texelFetch(uMask, a, 0).r;
  float m10 = texelFetch(uMask, ivec2(b.x, a.y), 0).r;
  float m01 = texelFetch(uMask, ivec2(a.x, b.y), 0).r;
  float m11 = texelFetch(uMask, b, 0).r;
  return mix(mix(m00, m10, f.x), mix(m01, m11, f.x), f.y);
}
void main() {
  vec4 c = texture(uPanel, vUv);
  vec2 local = vUv * uSize - uPopup.xy;
  float m = uShadow;
  bool inside = local.x >= 0.0 && local.y >= 0.0 && local.x < uPopup.z && local.y < uPopup.w;
  if (uMode == 1) {
    if (inside) m = smoothMask(local);
    vec2 frag = vec2(gl_FragCoord.x, uCanvasH - gl_FragCoord.y);
    m = 1.0 - bayer8(floor(frag / uDitherPx)) < m ? 1.0 : 0.0;
  } else if (inside) {
    ivec2 cell = min(ivec2(local / uCell), ivec2(uGrid) - 1);
    m = texelFetch(uMask, cell, 0).r;
  }
  outColor = c * m;
}`;

const PARTICLE_VS = `#version 300 es
layout(location = 0) in vec2 aCorner;
layout(location = 1) in vec4 aA;
layout(location = 2) in vec4 aB;
layout(location = 3) in vec4 aC;
uniform vec2 uRes;
uniform sampler2D uPanel;
uniform vec2 uTap;
uniform int uMode;
out vec3 vRGB;
out float vAlpha;
out vec2 vPos;
out float vOcclude;
out vec2 vUv;
flat out float vStyle;
void main() {
  float size = uMode == 1 && aC.w > -0.5 ? 0.0 : aA.z;
  vec2 p = aA.xy + aCorner * size;
  vec3 color = aB.rgb;
  if (aB.a > 0.001) {
    vec4 t = textureLod(uPanel, aC.xy + vec2(-uTap.x, -uTap.y), 0.0)
      + textureLod(uPanel, aC.xy + vec2(uTap.x, -uTap.y), 0.0)
      + textureLod(uPanel, aC.xy + vec2(-uTap.x, uTap.y), 0.0)
      + textureLod(uPanel, aC.xy + vec2(uTap.x, uTap.y), 0.0);
    t *= 0.25;
    vec3 cellColor = t.a > 0.004 ? t.rgb / t.a : color;
    color = mix(color, cellColor, aB.a);
  }
  vRGB = color;
  vAlpha = aA.w;
  vPos = p;
  vOcclude = aC.z;
  vUv = aCorner + 0.5;
  vStyle = aC.w;
  vec2 clip = p / uRes * 2.0 - 1.0;
  gl_Position = vec4(clip.x, -clip.y, 0.0, 1.0);
}`;

const PARTICLE_FS = `#version 300 es
precision highp float;
precision highp int;
in vec3 vRGB;
in float vAlpha;
in vec2 vPos;
in float vOcclude;
in vec2 vUv;
flat in float vStyle;
uniform vec4 uTrigger;
uniform float uRadius;
uniform int uMode;
uniform sampler2D uGlyphs;
uniform float uGlyphCount;
out vec4 outColor;
void main() {
  float a = 1.0;
  if (vOcclude > 0.5) {
    vec2 h = uTrigger.zw * 0.5;
    vec2 q = abs(vPos - uTrigger.xy - h) - h + uRadius;
    float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - uRadius;
    a = clamp(d + 0.5, 0.0, 1.0);
  }
  if (vStyle < -0.5 || uMode != 2) {
    outColor = vec4(vRGB * vAlpha, vAlpha) * a;
    return;
  }
  vec2 uv = clamp(vUv, 0.0, 1.0);
  float glyph = textureLod(uGlyphs, vec2((vStyle + uv.x) / uGlyphCount, uv.y), 0.0).a;
  outColor = vec4(vRGB, 1.0) * (glyph * vAlpha * a);
}`;

const DENSITY_VS = `#version 300 es
layout(location = 0) in vec2 aCorner;
layout(location = 1) in vec4 aA;
layout(location = 3) in vec4 aC;
uniform vec2 uRes;
out vec2 vUv;
out float vWeight;
void main() {
  float radius = aC.w < -0.5 ? 0.0 : aA.z * ${DITHER_SPLAT.toFixed(2)};
  vec2 p = aA.xy + aCorner * radius * 2.0;
  vUv = aCorner * 2.0;
  vWeight = aA.w;
  vec2 clip = p / uRes * 2.0 - 1.0;
  gl_Position = vec4(clip.x, clip.y, 0.0, 1.0);
}`;

const DENSITY_FS = `#version 300 es
precision highp float;
in vec2 vUv;
in float vWeight;
out vec4 outColor;
void main() {
  float r2 = dot(vUv, vUv);
  if (r2 >= 1.0) discard;
  float f = 1.0 - r2;
  outColor = vec4(vWeight * f * f, 0.0, 0.0, 0.0);
}`;

const COMPOSITE_FS = `#version 300 es
precision highp float;
precision highp int;
uniform sampler2D uDensity;
uniform vec2 uScale;
uniform vec4 uTrigger;
uniform float uRadius;
uniform float uDitherPx;
uniform float uCanvasH;
uniform vec3 uInk;
out vec4 outColor;
${BAYER8_GLSL}
void main() {
  vec2 frag = vec2(gl_FragCoord.x, uCanvasH - gl_FragCoord.y);
  vec2 tile = floor(frag / uDitherPx);
  float d = texelFetch(uDensity, min(ivec2(tile), textureSize(uDensity, 0) - 1), 0).r;
  if (bayer8(tile) >= 1.0 - exp(-2.4 * d)) discard;
  vec2 pos = frag / uScale;
  vec2 h = uTrigger.zw * 0.5;
  vec2 q = abs(pos - uTrigger.xy - h) - h + uRadius;
  if (length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - uRadius < 0.0) discard;
  outColor = vec4(uInk, 1.0);
}`;

interface PooledContext {
  busy: () => boolean;
  release: () => void;
}

const MAX_CONTEXTS = 6;
const contextPool: PooledContext[] = [];

function touchPooledContext(entry: PooledContext) {
  const index = contextPool.indexOf(entry);
  if (index >= 0) contextPool.splice(index, 1);
  contextPool.push(entry);
  let k = 0;
  while (contextPool.length > MAX_CONTEXTS && k < contextPool.length - 1) {
    const victim = contextPool[k];
    if (victim.busy()) {
      k++;
      continue;
    }
    contextPool.splice(k, 1);
    victim.release();
  }
}

function dropPooledContext(entry: PooledContext) {
  const index = contextPool.indexOf(entry);
  if (index >= 0) contextPool.splice(index, 1);
}

interface FrameParams {
  width: number;
  height: number;
  panel: boolean;
  panelRect: [number, number, number, number];
  popupRect: [number, number, number, number];
  cell: number;
  cols: number;
  rows: number;
  shadow: number;
  trigger: [number, number, number, number];
  radius: number;
  tap: [number, number];
  mode: number;
  ditherPx: number;
  ink: RGB;
  glyphCount: number;
}

let instanceSeed = 0;

function createRandom(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
let probeCtx: CanvasRenderingContext2D | null = null;
const colorCache = new Map<string, RGB>();

function parseColor(input: string): RGB {
  const cached = colorCache.get(input);
  if (cached) return cached;
  if (!probeCtx) {
    const probe = document.createElement("canvas");
    probe.width = 1;
    probe.height = 1;
    probeCtx = probe.getContext("2d", { willReadFrequently: true });
  }
  if (!probeCtx) return [0, 0, 0];
  probeCtx.clearRect(0, 0, 1, 1);
  probeCtx.fillStyle = "#000";
  probeCtx.fillStyle = input;
  probeCtx.fillRect(0, 0, 1, 1);
  const d = probeCtx.getImageData(0, 0, 1, 1).data;
  const rgb: RGB = [d[0] / 255, d[1] / 255, d[2] / 255];
  if (colorCache.size > 256) colorCache.clear();
  colorCache.set(input, rgb);
  return rgb;
}

function colorAlpha(input: string): number {
  if (!input || input === "transparent") return 0;
  const slash = /\/\s*([\d.]+)(%?)\s*\)$/.exec(input);
  if (slash) return Number(slash[1]) / (slash[2] ? 100 : 1);
  const rgba = /^rgba\(([^)]+)\)$/.exec(input);
  if (rgba) return Number(rgba[1].split(",")[3] ?? 1);
  return 1;
}

function luminance(c: RGB) {
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}

function legible(c: RGB, dark: boolean): RGB {
  const lum = luminance(c);
  if (dark && lum < 0.3) {
    const t = (0.3 - lum) / (1 - lum);
    return [c[0] + (1 - c[0]) * t, c[1] + (1 - c[1]) * t, c[2] + (1 - c[2]) * t];
  }
  if (!dark && lum > 0.8) {
    const t = 0.8 / lum;
    return [c[0] * t, c[1] * t, c[2] * t];
  }
  return c;
}

function rgbString(c: RGB) {
  return `rgb(${Math.round(c[0] * 255)} ${Math.round(c[1] * 255)} ${Math.round(c[2] * 255)})`;
}

const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v);
const smooth = (a: number, b: number, v: number) => {
  const t = clamp01((v - a) / (b - a));
  return t * t * (3 - 2 * t);
};
const easeOut = (s: number) => 1 - (1 - s) * (1 - s) * (1 - s);
const hash01 = (n: number) => {
  const x = Math.sin(n) * 43758.5453;
  return x - Math.floor(x);
};
const easeInOut = (s: number) =>
  s < 0.5 ? 4 * s * s * s : 1 - Math.pow(-2 * s + 2, 3) / 2;

function bezier(a: number, b: number, c: number, d: number, t: number) {
  const u = 1 - t;
  return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d;
}

interface Shadow {
  x: number;
  y: number;
  blur: number;
  spread: number;
  color: string;
  inset: boolean;
}

function parseShadows(value: string): Shadow[] {
  if (!value || value === "none") return [];
  const layers: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < value.length; i++) {
    const ch = value[i];
    if (ch === "(") depth++;
    else if (ch === ")") depth--;
    else if (ch === "," && depth === 0) {
      layers.push(value.slice(start, i));
      start = i + 1;
    }
  }
  layers.push(value.slice(start));
  const shadows: Shadow[] = [];
  for (const layer of layers) {
    const tokens =
      layer.match(/[a-z-]+\([^)]*\)|#[0-9a-f]+|-?[\d.]+(?:px)?|[a-z]+/gi) ?? [];
    let color = "rgba(0, 0, 0, 0)";
    let inset = false;
    const lengths: number[] = [];
    for (const token of tokens) {
      if (token === "inset") inset = true;
      else if (/^-?[\d.]+(px)?$/.test(token)) lengths.push(parseFloat(token));
      else color = token;
    }
    shadows.push({
      x: lengths[0] ?? 0,
      y: lengths[1] ?? 0,
      blur: lengths[2] ?? 0,
      spread: lengths[3] ?? 0,
      color,
      inset,
    });
  }
  return shadows;
}

function roundRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  const radius = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

function fontOf(style: CSSStyleDeclaration) {
  return `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
}

function svgIcon(path: string, className: string, strokeWidth: string) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", className);
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", strokeWidth);
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  const p = document.createElementNS(SVG_NS, "path");
  p.setAttribute("d", path);
  svg.append(p);
  return svg;
}

function injectStyles(root: HTMLElement) {
  const node = root.getRootNode();
  const scope: Document | ShadowRoot =
    typeof ShadowRoot !== "undefined" && node instanceof ShadowRoot
      ? node
      : document;
  if (scope.getElementById(STYLE_ID)) return;
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = CSS;
  if (scope === document) document.head.append(style);
  else (scope as ShadowRoot).prepend(style);
}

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

export function createParticleSelect(
  elements: ParticleSelectElements,
  options: ParticleSelectOptions = {},
): ParticleSelectInstance | null {
  const { root } = elements;
  if (!root || typeof document === "undefined") return null;
  injectStyles(root);

  const config: Config = { ...DEFAULTS, ...pickConfig(options) };
  let items: ParticleSelectItem[] = Array.isArray(options.items) ? options.items : [];
  let itemsKey = keyOf(items);
  let controlledValue = options.value;
  let selected: string | null =
    options.value !== undefined ? options.value : (options.defaultValue ?? null);
  let onChange = options.onChange ?? null;
  let onOpenChange = options.onOpenChange ?? null;
  let onOpenComplete = options.onOpenComplete ?? null;

  const uid = `cui-ps-${++instanceSeed}`;
  const random = createRandom(0x9e3779b9 ^ (instanceSeed * 0x85ebca6b));
  const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  const schemeQuery = window.matchMedia("(prefers-color-scheme: dark)");
  let reducedMotion = motionQuery.matches;
  let dark = false;

  const container = document.createElement("div");
  container.className = "cui-ps";

  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "cui-ps-trigger";
  if (!config.passive) {
    trigger.setAttribute("role", "combobox");
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-controls", `${uid}-list`);
    trigger.setAttribute("aria-autocomplete", "none");
  } else {
    trigger.tabIndex = -1;
    trigger.setAttribute("aria-hidden", "true");
  }

  const labelEl = document.createElement("span");
  labelEl.className = "cui-ps-label";
  labelEl.id = `${uid}-label`;

  const valueEl = document.createElement("span");
  valueEl.className = "cui-ps-value";
  const currentEl = document.createElement("span");
  currentEl.dataset.current = "";
  currentEl.id = `${uid}-value`;

  const chevron = svgIcon(CHEVRON_PATH, "cui-ps-chevron", "1.5");
  trigger.append(labelEl, valueEl, chevron);

  // Decorative surface mirror over an external real DOM panel: never draw
  // its own panel replica, frame, background or duplicated text.
  const surfaceOnly = Boolean(config.overlay && config.passive);
  const htmlInCanvasAvailable = supportsHtmlInCanvas();
  let native = htmlInCanvasAvailable && !surfaceOnly;

  let host: HTMLElement = native
    ? document.createElement("canvas")
    : document.createElement("div");
  host.className = "cui-ps-host";
  host.style.display = "none";
  const box = document.createElement("div");
  box.className = "cui-ps-box";
  const popup = document.createElement("div");
  popup.className = "cui-ps-popup";
  popup.id = `${uid}-list`;
  if (!config.passive) popup.setAttribute("role", "listbox");
  else {
    popup.setAttribute("aria-hidden", "true");
    popup.removeAttribute("role");
  }
  popup.tabIndex = -1;
  box.append(popup);
  host.append(box);

  let output = document.createElement("canvas");
  output.className = "cui-ps-canvas";
  output.setAttribute("aria-hidden", "true");
  output.style.display = "none";

  const input = document.createElement("input");
  input.type = "hidden";

  const stage = document.createElement("div");
  stage.className = "cui-ps-stage";
  stage.append(host, output);
  container.append(trigger, stage);
  if (config.passive) {
    container.setAttribute("aria-hidden", "true");
    container.setAttribute("inert", "");
    container.style.pointerEvents = "none";
  }
  root.append(container);

  let sourceCtx: ElementImageContext | null = null;
  if (native) {
    sourceCtx = (host as HTMLCanvasElement).getContext("2d") as ElementImageContext | null;
    if (!sourceCtx || typeof sourceCtx.drawElementImage !== "function") {
      native = false;
    } else {
      prepareHtmlInCanvas(host as HTMLCanvasElement, box);
    }
  }
  if (!native && host instanceof HTMLCanvasElement) swapToDivHost();

  let gl: WebGL2RenderingContext | null = null;
  let glFailed = false;

  let panelProgram: WebGLProgram | null = null;
  let particleProgram: WebGLProgram | null = null;
  let densityProgram: WebGLProgram | null = null;
  let compositeProgram: WebGLProgram | null = null;
  let panelUniforms: Record<string, WebGLUniformLocation | null> = {};
  let particleUniforms: Record<string, WebGLUniformLocation | null> = {};
  let densityUniforms: Record<string, WebGLUniformLocation | null> = {};
  let compositeUniforms: Record<string, WebGLUniformLocation | null> = {};
  let densityTexture: WebGLTexture | null = null;
  let densityFbo: WebGLFramebuffer | null = null;
  let densitySize = [0, 0];
  let quadVao: WebGLVertexArrayObject | null = null;
  let particleVao: WebGLVertexArrayObject | null = null;
  let quadBuffer: WebGLBuffer | null = null;
  let cornerBuffer: WebGLBuffer | null = null;
  let instanceBuffer: WebGLBuffer | null = null;
  let instanceCapacity = 0;
  let panelTexture: WebGLTexture | null = null;
  let maskTexture: WebGLTexture | null = null;
  let glyphTexture: WebGLTexture | null = null;
  let maskSize = [0, 0];
  let glReady = false;
  let shaders: WebGLShader[] = [];

  function compile(type: number, text: string) {
    const shader = gl!.createShader(type)!;
    gl!.shaderSource(shader, text);
    gl!.compileShader(shader);
    if (!gl!.getShaderParameter(shader, gl!.COMPILE_STATUS)) {
      console.error("ParticleSelect shader error:", gl!.getShaderInfoLog(shader));
    }
    shaders.push(shader);
    return shader;
  }

  function link(vs: string, fs: string) {
    const program = gl!.createProgram()!;
    gl!.attachShader(program, compile(gl!.VERTEX_SHADER, vs));
    gl!.attachShader(program, compile(gl!.FRAGMENT_SHADER, fs));
    gl!.linkProgram(program);
    if (!gl!.getProgramParameter(program, gl!.LINK_STATUS)) {
      console.error("ParticleSelect link error:", gl!.getProgramInfoLog(program));
      return null;
    }
    return program;
  }

  function uniformsOf(program: WebGLProgram) {
    const found: Record<string, WebGLUniformLocation | null> = {};
    const count = gl!.getProgramParameter(program, gl!.ACTIVE_UNIFORMS);
    for (let i = 0; i < count; i++) {
      const info = gl!.getActiveUniform(program, i);
      if (info) found[info.name] = gl!.getUniformLocation(program, info.name);
    }
    return found;
  }

  function makeTexture(filter: number) {
    const texture = gl!.createTexture()!;
    gl!.bindTexture(gl!.TEXTURE_2D, texture);
    gl!.texParameteri(gl!.TEXTURE_2D, gl!.TEXTURE_MIN_FILTER, filter);
    gl!.texParameteri(gl!.TEXTURE_2D, gl!.TEXTURE_MAG_FILTER, filter);
    gl!.texParameteri(gl!.TEXTURE_2D, gl!.TEXTURE_WRAP_S, gl!.CLAMP_TO_EDGE);
    gl!.texParameteri(gl!.TEXTURE_2D, gl!.TEXTURE_WRAP_T, gl!.CLAMP_TO_EDGE);
    return texture;
  }

  function initRenderer() {
    if (!gl || gl.isContextLost()) return false;
    shaders = [];
    instanceCapacity = 0;
    maskSize = [0, 0];
    panelProgram = link(PANEL_VS, PANEL_FS);
    particleProgram = link(PARTICLE_VS, PARTICLE_FS);
    densityProgram = link(DENSITY_VS, DENSITY_FS);
    compositeProgram = link(PANEL_VS, COMPOSITE_FS);
    if (!panelProgram || !particleProgram || !densityProgram || !compositeProgram) return false;
    panelUniforms = uniformsOf(panelProgram);
    particleUniforms = uniformsOf(particleProgram);
    densityUniforms = uniformsOf(densityProgram);
    compositeUniforms = uniformsOf(compositeProgram);

    quadVao = gl.createVertexArray();
    gl.bindVertexArray(quadVao);
    quadBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quadBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

    particleVao = gl.createVertexArray();
    gl.bindVertexArray(particleVao);
    cornerBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, cornerBuffer);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-0.5, -0.5, 0.5, -0.5, -0.5, 0.5, 0.5, 0.5]),
      gl.STATIC_DRAW,
    );
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    instanceBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, instanceBuffer);
    for (let i = 0; i < 3; i++) {
      gl.enableVertexAttribArray(1 + i);
      gl.vertexAttribPointer(1 + i, 4, gl.FLOAT, false, STRIDE * 4, i * 16);
      gl.vertexAttribDivisor(1 + i, 1);
    }
    gl.bindVertexArray(null);

    panelTexture = makeTexture(gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
    maskTexture = makeTexture(gl.NEAREST);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, 1, 1, 0, gl.RED, gl.UNSIGNED_BYTE, new Uint8Array(1));
    glyphTexture = makeTexture(gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
    densityTexture = makeTexture(gl.NEAREST);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    densitySize = [1, 1];
    densityFbo = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, densityFbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, densityTexture, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return true;
  }

  function sizeDensity(frame: FrameParams): [number, number] {
    const g = gl!;
    const dot = Math.max(1, frame.ditherPx);
    const width = Math.max(1, Math.ceil(output.width / dot));
    const height = Math.max(1, Math.ceil(output.height / dot));
    if (densitySize[0] !== width || densitySize[1] !== height) {
      g.bindTexture(g.TEXTURE_2D, densityTexture);
      g.texImage2D(g.TEXTURE_2D, 0, g.RGBA8, width, height, 0, g.RGBA, g.UNSIGNED_BYTE, null);
      densitySize = [width, height];
    }
    return [
      (width * dot * frame.width) / Math.max(1, output.width),
      (height * dot * frame.height) / Math.max(1, output.height),
    ];
  }

  function rendererResize(width: number, height: number) {
    if (output.width !== width || output.height !== height) {
      output.width = width;
      output.height = height;
    }
  }

  function rendererUploadPanel(image: TexImageSource) {
    if (!glReady) return;
    gl!.bindTexture(gl!.TEXTURE_2D, panelTexture);
    gl!.pixelStorei(gl!.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl!.texImage2D(gl!.TEXTURE_2D, 0, gl!.RGBA, gl!.RGBA, gl!.UNSIGNED_BYTE, image);
    gl!.pixelStorei(gl!.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
  }

  function rendererUploadGlyphs(image: TexImageSource) {
    if (!glReady) return;
    gl!.bindTexture(gl!.TEXTURE_2D, glyphTexture);
    gl!.texImage2D(gl!.TEXTURE_2D, 0, gl!.RGBA, gl!.RGBA, gl!.UNSIGNED_BYTE, image);
  }

  function rendererUploadMask(data: Uint8Array, cols: number, rows: number) {
    if (!glReady) return;
    gl!.bindTexture(gl!.TEXTURE_2D, maskTexture);
    gl!.pixelStorei(gl!.UNPACK_ALIGNMENT, 1);
    if (maskSize[0] !== cols || maskSize[1] !== rows) {
      gl!.texImage2D(gl!.TEXTURE_2D, 0, gl!.R8, cols, rows, 0, gl!.RED, gl!.UNSIGNED_BYTE, data);
      maskSize = [cols, rows];
    } else {
      gl!.texSubImage2D(gl!.TEXTURE_2D, 0, 0, 0, cols, rows, gl!.RED, gl!.UNSIGNED_BYTE, data);
    }
  }

  function rendererDraw(frame: FrameParams, data: Float32Array, count: number) {
    if (!glReady) return;
    const g = gl!;
    const dither = frame.mode === 1 && count > 0;
    if (count > 0) {
      g.bindBuffer(g.ARRAY_BUFFER, instanceBuffer);
      if (data.length > instanceCapacity) {
        instanceCapacity = data.length;
        g.bufferData(g.ARRAY_BUFFER, instanceCapacity * 4, g.DYNAMIC_DRAW);
      }
      g.bufferSubData(g.ARRAY_BUFFER, 0, data, 0, count * STRIDE);
    }
    g.enable(g.BLEND);

    if (dither) {
      const extent = sizeDensity(frame);
      g.bindFramebuffer(g.FRAMEBUFFER, densityFbo);
      g.viewport(0, 0, densitySize[0], densitySize[1]);
      g.clearColor(0, 0, 0, 0);
      g.clear(g.COLOR_BUFFER_BIT);
      g.blendFunc(g.ONE, g.ONE);
      g.useProgram(densityProgram);
      g.bindVertexArray(particleVao);
      g.uniform2f(densityUniforms.uRes, extent[0], extent[1]);
      g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, count);
    }

    g.bindFramebuffer(g.FRAMEBUFFER, null);
    g.viewport(0, 0, output.width, output.height);
    g.clearColor(0, 0, 0, 0);
    g.clear(g.COLOR_BUFFER_BIT);
    g.blendFunc(g.ONE, g.ONE_MINUS_SRC_ALPHA);

    if (frame.panel) {
      g.useProgram(panelProgram);
      g.bindVertexArray(quadVao);
      g.activeTexture(g.TEXTURE0);
      g.bindTexture(g.TEXTURE_2D, panelTexture);
      g.activeTexture(g.TEXTURE1);
      g.bindTexture(g.TEXTURE_2D, maskTexture);
      g.uniform1i(panelUniforms.uPanel, 0);
      g.uniform1i(panelUniforms.uMask, 1);
      g.uniform2f(panelUniforms.uRes, frame.width, frame.height);
      g.uniform4f(panelUniforms.uRect, ...frame.panelRect);
      g.uniform2f(panelUniforms.uSize, frame.panelRect[2], frame.panelRect[3]);
      g.uniform4f(panelUniforms.uPopup, ...frame.popupRect);
      g.uniform1f(panelUniforms.uCell, frame.cell);
      g.uniform2f(panelUniforms.uGrid, frame.cols, frame.rows);
      g.uniform1f(panelUniforms.uShadow, frame.shadow);
      g.uniform1i(panelUniforms.uMode, frame.mode);
      g.uniform1f(panelUniforms.uDitherPx, frame.ditherPx);
      g.uniform1f(panelUniforms.uCanvasH, output.height);
      g.drawArrays(g.TRIANGLE_STRIP, 0, 4);
    }

    if (dither) {
      g.useProgram(compositeProgram);
      g.bindVertexArray(quadVao);
      g.activeTexture(g.TEXTURE0);
      g.bindTexture(g.TEXTURE_2D, densityTexture);
      g.uniform1i(compositeUniforms.uDensity, 0);
      g.uniform2f(compositeUniforms.uRes, frame.width, frame.height);
      g.uniform4f(compositeUniforms.uRect, 0, 0, frame.width, frame.height);
      g.uniform2f(
        compositeUniforms.uScale,
        output.width / Math.max(1, frame.width),
        output.height / Math.max(1, frame.height),
      );
      g.uniform4f(compositeUniforms.uTrigger, ...frame.trigger);
      g.uniform1f(compositeUniforms.uRadius, frame.radius);
      g.uniform1f(compositeUniforms.uDitherPx, frame.ditherPx);
      g.uniform1f(compositeUniforms.uCanvasH, output.height);
      g.uniform3f(compositeUniforms.uInk, ...frame.ink);
      g.drawArrays(g.TRIANGLE_STRIP, 0, 4);
    }

    if (count > 0) {
      g.useProgram(particleProgram);
      g.bindVertexArray(particleVao);
      g.activeTexture(g.TEXTURE0);
      g.bindTexture(g.TEXTURE_2D, panelTexture);
      g.uniform1i(particleUniforms.uPanel, 0);
      g.uniform2f(particleUniforms.uRes, frame.width, frame.height);
      g.uniform2f(particleUniforms.uTap, frame.tap[0], frame.tap[1]);
      g.uniform4f(particleUniforms.uTrigger, ...frame.trigger);
      g.uniform1f(particleUniforms.uRadius, frame.radius);
      g.activeTexture(g.TEXTURE1);
      g.bindTexture(g.TEXTURE_2D, glyphTexture);
      g.uniform1i(particleUniforms.uGlyphs, 1);
      g.uniform1i(particleUniforms.uMode, frame.mode);
      g.uniform1f(particleUniforms.uGlyphCount, Math.max(frame.glyphCount, 1));
      g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, count);
    }
    g.bindVertexArray(null);
  }

  function rendererClear() {
    if (!glReady) return;
    gl!.bindFramebuffer(gl!.FRAMEBUFFER, null);
    gl!.viewport(0, 0, output.width, output.height);
    gl!.clearColor(0, 0, 0, 0);
    gl!.clear(gl!.COLOR_BUFFER_BIT);
  }

  function deleteResources() {
    if (!gl) return;
    gl.deleteProgram(panelProgram);
    gl.deleteProgram(particleProgram);
    gl.deleteProgram(densityProgram);
    gl.deleteProgram(compositeProgram);
    gl.deleteFramebuffer(densityFbo);
    gl.deleteTexture(densityTexture);
    for (const shader of shaders) gl.deleteShader(shader);
    gl.deleteBuffer(quadBuffer);
    gl.deleteBuffer(cornerBuffer);
    gl.deleteBuffer(instanceBuffer);
    gl.deleteVertexArray(quadVao);
    gl.deleteVertexArray(particleVao);
    gl.deleteTexture(panelTexture);
    gl.deleteTexture(maskTexture);
    gl.deleteTexture(glyphTexture);
  }

  const pooled: PooledContext = {
    busy: () => raf !== 0 || phase === "opening" || phase === "closing" || morphActive,
    release: releaseContext,
  };

  function acquireContext() {
    if (glReady && gl && !gl.isContextLost()) {
      touchPooledContext(pooled);
      return true;
    }
    if (glFailed || destroyed) return false;
    if (gl) {
      output.removeEventListener("webglcontextlost", onContextLost);
      const fresh = output.cloneNode(false) as HTMLCanvasElement;
      output.replaceWith(fresh);
      output = fresh;
      gl = null;
    }
    gl = output.getContext("webgl2", {
      alpha: true,
      premultipliedAlpha: true,
      antialias: false,
      depth: false,
      stencil: false,
    });
    if (!gl) {
      glFailed = true;
      return false;
    }
    output.addEventListener("webglcontextlost", onContextLost);
    glReady = initRenderer();
    if (!glReady) {
      glFailed = true;
      return false;
    }
    touchPooledContext(pooled);
    return true;
  }

  function releaseContext() {
    if (!gl) return;
    output.removeEventListener("webglcontextlost", onContextLost);
    if (!gl.isContextLost()) {
      deleteResources();
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    }
    glReady = false;
  }

  function rendererDestroy() {
    dropPooledContext(pooled);
    releaseContext();
  }

  function rendererReady() {
    return acquireContext();
  }

  function rendererPixelRatio() {
    return gl ? getCanvasPixelRatio(output, gl) : Math.min(window.devicePixelRatio || 1, 2);
  }

  function onContextLost(event: Event) {
    event.preventDefault();
    glReady = false;
    finishAll();
  }

  type Phase = "closed" | "opening" | "open" | "closing";
  let phase: Phase = "closed";
  let side: 1 | -1 = 1;
  let highlighted = -1;
  let optionEls: HTMLElement[] = [];
  let destroyed = false;
  let raf = 0;
  let handoffPending = false;
  let handoffQueued = false;
  let handoffCopy: HTMLCanvasElement | null = null;
  let closePending: { accent: RGB } | null = null;
  let closeTimer = 0;
  let panelReady = false;
  let openedWithParticles = false;
  let replica: HTMLCanvasElement | null = null;
  let openStartT = 0;
  let openCompletePending = false;

  let tw = 0;
  let th = 0;
  let triggerRadius = 10;
  let pw = 0;
  let ph = 0;
  let focusRect: { x: number; y: number; w: number; h: number } | null = null;
  let hostX = 0;
  let hostY = 0;
  let popupRadius = 18;
  let outX = 0;
  let outY = 0;
  let outW = 1;
  let outH = 1;
  let dpr = 1;

  let cell = 4;
  let cols = 0;
  let rows = 0;
  let mask = new Uint8Array(1);
  let cellOf = new Int32Array(0);
  let cornerCells = new Int32Array(0);

  let count = 0;
  let homeX = new Float32Array(0);
  let homeY = new Float32Array(0);
  let far = new Float32Array(0);
  let rand = new Float32Array(0);
  let shadeC = new Float32Array(0);
  let mode = new Uint8Array(0);
  let wasHome = new Uint8Array(0);
  let t0 = new Float32Array(0);
  let dur = new Float32Array(0);
  let ax = new Float32Array(0);
  let ay = new Float32Array(0);
  let c1x = new Float32Array(0);
  let c1y = new Float32Array(0);
  let c2x = new Float32Array(0);
  let c2y = new Float32Array(0);
  let bx = new Float32Array(0);
  let by = new Float32Array(0);
  let spin = new Float32Array(0);
  let startTex = new Float32Array(0);
  let startSize = new Float32Array(0);
  let valueRect = { x: 0, y: 0, w: 0, h: 0 };
  let newInk: Float32Array = new Float32Array(0);
  let shadowFrom = 0;
  let shadowTo = 0;
  let shadowStart = 0;
  let shadowDur = 1;

  let textCount = 0;
  let txFrom = new Float32Array(0);
  let tyFrom = new Float32Array(0);
  let txTo = new Float32Array(0);
  let tyTo = new Float32Array(0);
  let tt0 = new Float32Array(0);
  let tdur = new Float32Array(0);
  let tcov = new Float32Array(0);
  let tkind = new Uint8Array(0);
  let tcolor = new Float32Array(0);
  let tcell = new Float32Array(0);
  let morphEnd = 0;
  let morphActive = false;

  let instances = new Float32Array(0);

  const MODE_HOME = 0;
  const MODE_IN = 1;
  const MODE_OUT = 2;
  const MODE_GONE = 3;

  function pickConfig(next: ParticleSelectOptions): Partial<Config> {
    const resolved = resolveOptions(DEFAULTS, next) as Partial<Config> &
      ParticleSelectOptions;
    const picked: Partial<Config> = {};
    for (const key of Object.keys(DEFAULTS) as (keyof Config)[]) {
      if (key in resolved) {
        (picked as Record<string, unknown>)[key] = resolved[key];
      }
    }
    return picked;
  }

  function keyOf(list: ParticleSelectItem[]) {
    return list
      .map(
        (item) =>
          `${item.value}\u0001${item.label}\u0001${item.color ?? ""}\u0001${item.disabled ? 1 : 0}\u0001${item.group ?? ""}`,
      )
      .join("\u0002");
  }

  function indexOf(value: string | null) {
    if (value === null) return -1;
    return items.findIndex((item) => item.value === value);
  }

  function speed() {
    return Math.max(config.speed, 0.05);
  }

  function modeIndex() {
    const value = String(config.mode).toLowerCase();
    return value === "dither" ? 1 : value === "ascii" ? 2 : 0;
  }

  function effectsDisabled() {
    if (reducedMotion) return true;
    try {
      return Boolean(
        container.closest?.('[data-quality="off"], [data-reduced="1"]') ||
          root.closest?.('[data-quality="off"], [data-reduced="1"]') ||
          document.querySelector?.('.app-shell[data-quality="off"], .app-shell[data-reduced="1"]'),
      );
    } catch {
      return false;
    }
  }

  function particlesOn() {
    return !effectsDisabled() && rendererReady();
  }

  function relRect(el: Element | Range) {
    const r = el.getBoundingClientRect();
    const c = container.getBoundingClientRect();
    return { x: r.left - c.left, y: r.top - c.top, w: r.width, h: r.height };
  }

  function fgColor(): RGB {
    return parseColor(getComputedStyle(container).color);
  }

  function accentFor(index: number): RGB {
    const raw = (index >= 0 ? items[index]?.color : "") || config.color;
    return legible(raw ? parseColor(raw) : fgColor(), dark);
  }

  function detectScheme() {
    let el: Element | null = root.parentElement ?? root;
    while (el) {
      const bg = getComputedStyle(el).backgroundColor;
      if (colorAlpha(bg) > 0.5) return luminance(parseColor(bg)) < 0.5;
      el = el.parentElement;
    }
    return schemeQuery.matches;
  }

  function syncScheme() {
    const next = detectScheme();
    if (next === dark && container.dataset.scheme) return;
    dark = next;
    container.dataset.scheme = dark ? "dark" : "light";
    paintSwatches();
  }

  function swapToDivHost() {
    const div = document.createElement("div");
    div.className = "cui-ps-host";
    div.style.display = host.style.display;
    div.style.left = host.style.left;
    div.style.top = host.style.top;
    div.style.width = host.style.width;
    div.style.height = host.style.height;
    div.append(box);
    host.replaceWith(div);
    host = div;
    sourceCtx = null;
  }

  function renderItems() {
    popup.textContent = "";
    valueEl.textContent = "";
    optionEls = [];
    let currentGroup: string | null = null;
    let groupEl: HTMLElement = popup;
    for (let i = 0; i < items.length; i++) {
      const item = items[i];
      const groupName = String(item.group ?? "").replace(/\s+/g, " ").trim();
      if (currentGroup === null || groupName !== currentGroup) {
        currentGroup = groupName;
        if (groupName) {
          const group = document.createElement("div");
          group.className = "cui-ps-group";
          if (!config.passive) {
            group.setAttribute("role", "group");
            group.setAttribute("aria-label", groupName);
          }
          const heading = document.createElement("div");
          heading.className = "cui-ps-group-label";
          if (!config.passive) heading.setAttribute("role", "presentation");
          heading.textContent = groupName;
          group.append(heading);
          popup.append(group);
          groupEl = group;
        } else {
          groupEl = popup;
        }
      }
      const option = document.createElement("div");
      option.className = "cui-ps-option";
      option.id = `${uid}-opt-${i}`;
      if (!config.passive) option.setAttribute("role", "option");
      option.dataset.index = String(i);
      if (item.disabled) option.setAttribute("aria-disabled", "true");
      if (config.swatches) {
        const swatch = document.createElement("span");
        swatch.className = "cui-ps-swatch";
        swatch.setAttribute("aria-hidden", "true");
        option.append(swatch);
      }
      const text = document.createElement("span");
      text.className = "cui-ps-text";
      text.textContent = item.label;
      option.append(text, svgIcon(CHECK_PATH, "cui-ps-check", "1.75"));
      groupEl.append(option);
      optionEls.push(option);

      const sizer = document.createElement("span");
      sizer.dataset.sizer = "";
      sizer.setAttribute("aria-hidden", "true");
      sizer.textContent = item.label;
      valueEl.append(sizer);
    }
    const placeholderSizer = document.createElement("span");
    placeholderSizer.dataset.sizer = "";
    placeholderSizer.setAttribute("aria-hidden", "true");
    placeholderSizer.textContent = config.placeholder;
    valueEl.append(placeholderSizer, currentEl);
    paintSwatches();
    syncSelection();
  }

  function paintSwatches() {
    if (!config.swatches) return;
    const swatches = popup.querySelectorAll<HTMLElement>(".cui-ps-swatch");
    swatches.forEach((swatch, i) => {
      swatch.style.background = rgbString(accentFor(i));
    });
  }

  function syncSelection() {
    const index = indexOf(selected);
    const options = optionEls;
    for (let i = 0; i < options.length; i++) {
      options[i].setAttribute("aria-selected", i === index ? "true" : "false");
    }
    currentEl.textContent = index >= 0 ? items[index].label : config.placeholder;
    if (index >= 0) delete valueEl.dataset.empty;
    else valueEl.dataset.empty = "";
    input.value = index >= 0 ? items[index].value : "";
  }

  function syncStatic() {
    if (config.passive) {
      trigger.tabIndex = -1;
      trigger.setAttribute("aria-hidden", "true");
      if (config.name) {
        input.name = config.name;
        if (!input.isConnected) container.append(input);
      } else if (input.isConnected) {
        input.remove();
      }
      return;
    }
    labelEl.textContent = config.label;
    labelEl.style.display = config.label ? "" : "none";
    if (config.label) {
      trigger.setAttribute("aria-labelledby", `${uid}-label ${uid}-value`);
      popup.setAttribute("aria-labelledby", `${uid}-label`);
      trigger.removeAttribute("aria-label");
    } else {
      trigger.removeAttribute("aria-labelledby");
      popup.removeAttribute("aria-labelledby");
      if (config.ariaLabel) {
        trigger.setAttribute("aria-label", config.ariaLabel);
        popup.setAttribute("aria-label", config.ariaLabel);
      } else {
        trigger.removeAttribute("aria-label");
        popup.removeAttribute("aria-label");
      }
    }
    trigger.disabled = config.disabled;
    if (config.name) {
      input.name = config.name;
      if (!input.isConnected) container.append(input);
    } else if (input.isConnected) {
      input.remove();
    }
  }

  function setHighlight(index: number, scroll = true) {
    if (highlighted === index) return;
    const options = optionEls;
    if (highlighted >= 0 && options[highlighted]) {
      options[highlighted].removeAttribute("data-highlighted");
    }
    highlighted = index;
    if (index >= 0 && options[index]) {
      const el = options[index] as HTMLElement;
      el.setAttribute("data-highlighted", "");
      trigger.setAttribute("aria-activedescendant", el.id);
      if (scroll && phase === "open" && !config.passive) el.scrollIntoView({ block: "nearest" });
    } else {
      trigger.removeAttribute("aria-activedescendant");
    }
  }

  function enabledFrom(start: number, step: 1 | -1) {
    const n = items.length;
    for (let k = 0; k < n; k++) {
      const i = start + step * k;
      if (i < 0 || i >= n) break;
      if (!items[i].disabled) return i;
    }
    return -1;
  }

  type ClipBounds = { left: number; top: number; right: number; bottom: number };

  function clipBounds(): ClipBounds {
    const bounds: ClipBounds = {
      left: 0,
      top: 0,
      right: window.innerWidth || 0,
      bottom: window.innerHeight || 0,
    };
    try {
      let el = container.parentElement;
      while (el && el !== document.documentElement) {
        const cs = getComputedStyle(el);
        const clipsX = !!cs.overflowX && cs.overflowX !== "visible";
        const clipsY = !!cs.overflowY && cs.overflowY !== "visible";
        if (clipsX || clipsY) {
          const r = el.getBoundingClientRect();
          const cw = el.clientWidth;
          const ch = el.clientHeight;
          if (cw > 0 && ch > 0) {
            if (clipsX) {
              bounds.left = Math.max(bounds.left, r.left + el.clientLeft);
              bounds.right = Math.min(bounds.right, r.left + el.clientLeft + cw);
            }
            if (clipsY) {
              bounds.top = Math.max(bounds.top, r.top + el.clientTop);
              bounds.bottom = Math.min(bounds.bottom, r.top + el.clientTop + ch);
            }
          }
        }
        el = el.parentElement;
      }
    } catch {
      // fall back to viewport bounds
    }
    if (!(bounds.right > bounds.left)) {
      bounds.left = 0;
      bounds.right = window.innerWidth || 1;
    }
    if (!(bounds.bottom > bounds.top)) {
      bounds.top = 0;
      bounds.bottom = window.innerHeight || 1;
    }
    return bounds;
  }

  function focusGridBounds() {
    if (!surfaceOnly || !focusRect) return null;
    const x = Math.max(0, Math.min(pw, focusRect.x));
    const y = Math.max(0, Math.min(ph, focusRect.y));
    const w = Math.max(0, Math.min(pw - x, focusRect.w));
    const h = Math.max(0, Math.min(ph - y, focusRect.h));
    if (w < 1 || h < 1) return null;
    return { x, y, w, h };
  }

  function measure() {
    triggerRadius = parseFloat(getComputedStyle(trigger).borderTopLeftRadius) || 0;
    const triggerRect = trigger.getBoundingClientRect();
    const containerRect = container.getBoundingClientRect();
    const clip = clipBounds();
    const insetX = Math.min(8, Math.max(0, (clip.right - clip.left) / 4));
    const insetY = Math.min(8, Math.max(0, (clip.bottom - clip.top) / 4));
    const safeLeft = clip.left + insetX;
    const safeRight = clip.right - insetX;
    const safeTop = clip.top + insetY;
    const safeBottom = clip.bottom - insetY;

    host.style.display = "block";
    stage.style.display = "block";
    hideMenu(true);
    let popupLeft: number;
    let popupTop: number;
    if (config.overlay) {
      tw = Math.max(1, triggerRect.width);
      th = Math.max(1, triggerRect.height);
      pw = Math.max(1, triggerRect.width);
      ph = Math.max(1, triggerRect.height);
      popupLeft = triggerRect.left;
      popupTop = triggerRect.top;
      side = config.side === "top" ? -1 : 1;
      popup.style.minWidth = "0";
      popup.style.width = `${pw}px`;
      popup.style.maxWidth = `${pw}px`;
      popup.style.height = `${ph}px`;
      popup.style.maxHeight = `${ph}px`;
      popupRadius = parseFloat(getComputedStyle(popup).borderTopLeftRadius) || 0;
      const fg = focusGridBounds();
      valueRect = fg
        ? { x: fg.x, y: fg.y, w: fg.w, h: fg.h }
        : { x: 0, y: 0, w: pw, h: ph };
    } else {
      tw = trigger.offsetWidth;
      th = trigger.offsetHeight;
      const gap = parseFloat(getComputedStyle(container).getPropertyValue("--ps-gap")) || 8;
      popup.style.width = "max-content";
      popup.style.maxWidth = "none";
      popup.style.minWidth = `${Math.max(1, Math.floor(tw))}px`;
      popup.style.maxHeight = "";
      const popupStyle = getComputedStyle(popup);
      const cssMaxHeight = parseFloat(popupStyle.maxHeight);
      const maxHeightCap =
        Number.isFinite(cssMaxHeight) && cssMaxHeight > 0 ? cssMaxHeight : 320;
      const natural = popup.getBoundingClientRect();
      const naturalWidth = Math.ceil(natural.width);

      const anchorLeft = Math.min(Math.max(triggerRect.left, safeLeft), safeRight);
      const minPopupWidth = Math.min(
        Math.max(1, Math.floor(tw)),
        Math.max(1, safeRight - safeLeft),
      );
      const desiredWidth = Math.max(naturalWidth, Math.max(1, Math.floor(tw)));
      const availableWidth = Math.max(1, safeRight - safeLeft);
      let widthCandidate = Math.min(desiredWidth, availableWidth);
      if (widthCandidate < minPopupWidth) {
        widthCandidate = Math.min(minPopupWidth, availableWidth);
      }
      pw = Math.max(1, Math.floor(widthCandidate));
      popupLeft = Math.min(
        Math.max(anchorLeft, safeLeft),
        Math.max(safeLeft, safeRight - pw),
      );
      popup.style.width = `${pw}px`;
      popup.style.maxWidth = `${pw}px`;

      const naturalHeight = Math.ceil(popup.getBoundingClientRect().height);
      const spaceBelow = Math.max(0, safeBottom - triggerRect.bottom - gap);
      const spaceAbove = Math.max(0, triggerRect.top - safeTop - gap);
      if (config.side === "top") side = -1;
      else if (config.side === "bottom") side = 1;
      else {
        const fitsBelow = spaceBelow >= naturalHeight;
        const fitsAbove = spaceAbove >= naturalHeight;
        if (fitsBelow) side = 1;
        else if (fitsAbove) side = -1;
        else side = spaceAbove > spaceBelow ? -1 : 1;
      }
      const sideSpace = side > 0 ? spaceBelow : spaceAbove;
      const effectiveMaxHeight = Math.max(
        0,
        Math.min(maxHeightCap, Math.floor(sideSpace)),
      );
      popup.style.maxHeight = `${effectiveMaxHeight}px`;
      ph = Math.ceil(popup.getBoundingClientRect().height);
      if (ph > sideSpace) {
        popup.style.maxHeight = `${Math.max(0, Math.floor(sideSpace))}px`;
        ph = Math.ceil(popup.getBoundingClientRect().height);
      }
      if (ph > sideSpace) ph = Math.max(0, Math.floor(sideSpace));
      popupRadius = parseFloat(getComputedStyle(popup).borderTopLeftRadius) || 0;

      popupTop = side > 0 ? triggerRect.bottom + gap : triggerRect.top - gap - ph;
      const maxTop = Math.max(safeTop, safeBottom - ph);
      popupTop = Math.min(Math.max(popupTop, safeTop), maxTop);
    }

    const popupLeftRel = popupLeft - containerRect.left;
    const popupTopRel = popupTop - containerRect.top;
    hostX = popupLeftRel - PAD;
    hostY = popupTopRel - PAD;
    const hw = pw + PAD * 2;
    const hh = ph + PAD * 2;

    const hostLeftViewport = containerRect.left + hostX;
    const hostTopViewport = containerRect.top + hostY;
    const marginX = Math.max(56, pw * 0.22) + 24;
    const desiredMinX = Math.min(hostLeftViewport, triggerRect.left) - marginX;
    const desiredMaxX = Math.max(hostLeftViewport + hw, triggerRect.right) + marginX;
    const desiredMinY = Math.min(hostTopViewport, triggerRect.top) - 110;
    const desiredMaxY = Math.max(hostTopViewport + hh, triggerRect.bottom) + 110;
    let stageLeft = Math.max(desiredMinX, clip.left);
    let stageTop = Math.max(desiredMinY, clip.top);
    let stageRight = Math.min(desiredMaxX, clip.right);
    let stageBottom = Math.min(desiredMaxY, clip.bottom);
    if (!(stageRight > stageLeft)) {
      stageLeft = clip.left;
      stageRight = Math.max(clip.left + 1, clip.right);
    }
    if (!(stageBottom > stageTop)) {
      stageTop = clip.top;
      stageBottom = Math.max(clip.top + 1, clip.bottom);
    }
    outX = stageLeft - containerRect.left;
    outY = stageTop - containerRect.top;
    outW = Math.max(1, stageRight - stageLeft);
    outH = Math.max(1, stageBottom - stageTop);

    stage.style.left = `${outX}px`;
    stage.style.top = `${outY}px`;
    stage.style.width = `${outW}px`;
    stage.style.height = `${outH}px`;
    host.style.left = `${hostLeftViewport - stageLeft}px`;
    host.style.top = `${hostTopViewport - stageTop}px`;
    host.style.width = `${hw}px`;
    host.style.height = `${hh}px`;
    output.style.left = "0px";
    output.style.top = "0px";
    output.style.width = `${outW}px`;
    output.style.height = `${outH}px`;

    if (!config.overlay) {
      valueRect = textRect(currentEl) ?? { x: tw * 0.3, y: th * 0.5 - 6, w: tw * 0.4, h: 12 };
    }
    dpr = rendererPixelRatio();
    rendererResize(Math.max(1, Math.round(outW * dpr)), Math.max(1, Math.round(outH * dpr)));
    if (native && host instanceof HTMLCanvasElement) {
      const width = Math.max(1, Math.round(hw * dpr));
      const height = Math.max(1, Math.round(hh * dpr));
      if (host.width !== width || host.height !== height) {
        host.width = width;
        host.height = height;
      }
    }
  }

  function textRect(el: HTMLElement) {
    const node = el.firstChild;
    if (!node || !el.textContent) return null;
    const range = document.createRange();
    range.selectNodeContents(el);
    const r = relRect(range);
    range.detach?.();
    if (r.w <= 0 || r.h <= 0) return null;
    const box = relRect(el);
    const w = Math.min(r.w, Math.max(box.x + box.w - r.x, 1));
    return { x: r.x, y: r.y, w, h: r.h };
  }

  function buildGrid() {
    const fg = focusGridBounds();
    const gridW = fg ? fg.w : pw;
    const gridH = fg ? fg.h : ph;
    cell = Math.max(1, config.particleSize) * (modeIndex() === 2 ? 2 : 1);
    while (Math.ceil(gridW / cell) * Math.ceil(gridH / cell) > MAX_CELLS) cell += 0.5;
    cols = Math.max(1, fg ? Math.floor(gridW / cell) : Math.ceil(gridW / cell));
    rows = Math.max(1, fg ? Math.floor(gridH / cell) : Math.ceil(gridH / cell));
    mask = new Uint8Array(cols * rows);

    const popupX = hostX + PAD + (fg ? fg.x : 0);
    const popupY = hostY + PAD + (fg ? fg.y : 0);
    const list: number[] = [];
    const corners: number[] = [];
    const r = popupRadius;
    for (let row = 0; row < rows; row++) {
      for (let col = 0; col < cols; col++) {
        if (fg) {
          list.push(row * cols + col);
          continue;
        }
        const cx = (col + 0.5) * cell;
        const cy = (row + 0.5) * cell;
        const qx = Math.max(Math.abs(cx - pw / 2) - (pw / 2 - r), 0);
        const qy = Math.max(Math.abs(cy - ph / 2) - (ph / 2 - r), 0);
        if (cx > pw || cy > ph || qx * qx + qy * qy > r * r) {
          corners.push(row * cols + col);
          continue;
        }
        list.push(row * cols + col);
      }
    }
    count = list.length;
    cellOf = Int32Array.from(list);
    cornerCells = Int32Array.from(corners);
    homeX = new Float32Array(count);
    homeY = new Float32Array(count);
    far = new Float32Array(count);
    rand = new Float32Array(count * 6);
    shadeC = new Float32Array(count * 3);
    mode = new Uint8Array(count).fill(MODE_GONE);
    wasHome = new Uint8Array(count);
    t0 = new Float32Array(count);
    dur = new Float32Array(count).fill(1);
    ax = new Float32Array(count);
    ay = new Float32Array(count);
    c1x = new Float32Array(count);
    c1y = new Float32Array(count);
    c2x = new Float32Array(count);
    c2y = new Float32Array(count);
    bx = new Float32Array(count);
    by = new Float32Array(count);
    spin = new Float32Array(count);
    startTex = new Float32Array(count);
    startSize = new Float32Array(count);
    for (let i = 0; i < count; i++) {
      const index = cellOf[i];
      const col = index % cols;
      const row = (index - col) / cols;
      homeX[i] = popupX + (col + 0.5) * cell;
      homeY[i] = popupY + (row + 0.5) * cell;
      far[i] = side > 0 ? (row + 0.5) / rows : 1 - (row + 0.5) / rows;
      for (let k = 0; k < 6; k++) rand[i * 6 + k] = random();
    }
  }

  let glyphAtlas: HTMLCanvasElement | null = null;
  let glyphSize = 0;

  function uploadGlyphs() {
    if (modeIndex() !== 2) return;
    const px = Math.max(8, Math.round(cell * dpr));
    if (!glyphAtlas) glyphAtlas = document.createElement("canvas");
    if (px !== glyphSize) {
      glyphSize = px;
      glyphAtlas.width = px * GLYPHS.length;
      glyphAtlas.height = px;
      const ctx = glyphAtlas.getContext("2d");
      if (!ctx) return;
      ctx.clearRect(0, 0, glyphAtlas.width, px);
      ctx.fillStyle = "#fff";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = `600 ${Math.round(px * 0.92)}px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;
      for (let g = 0; g < GLYPHS.length; g++) {
        ctx.fillText(GLYPHS[g], g * px + px / 2, px * 0.54);
      }
    }
    rendererUploadGlyphs(glyphAtlas);
  }

  let ink: RGB = [0, 0, 0];

  function shadeAll(accent: RGB) {
    ink = accent;
    const amount = clamp01(config.shade);
    for (let i = 0; i < count; i++) {
      const v = (rand[i * 6 + 5] * 2 - 1) * amount;
      for (let k = 0; k < 3; k++) {
        const c = accent[k];
        shadeC[i * 3 + k] = v >= 0 ? c + (1 - c) * v * 0.85 : c * (1 + v * 0.5);
      }
    }
  }

  function drawReplica() {
    if (surfaceOnly) return null;
    const hw = pw + PAD * 2;
    const hh = ph + PAD * 2;
    if (!replica) replica = document.createElement("canvas");
    const width = Math.max(1, Math.round(hw * dpr));
    const height = Math.max(1, Math.round(hh * dpr));
    if (replica.width !== width || replica.height !== height) {
      replica.width = width;
      replica.height = height;
    }
    const ctx = replica.getContext("2d");
    if (!ctx) return null;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const sx = width / hw;
    const sy = height / hh;
    ctx.setTransform(sx, 0, 0, sy, PAD * sx, PAD * sy);

    const style = getComputedStyle(popup);
    const radius = parseFloat(style.borderTopLeftRadius) || 0;
    const popupBox = popup.getBoundingClientRect();

    const shadows = parseShadows(style.boxShadow);
    if (shadows.length) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(-PAD, -PAD, hw, hh);
      roundRect(ctx, 0, 0, pw, ph, radius);
      ctx.clip("evenodd");
      const offset = hw + 200;
      for (let s = shadows.length - 1; s >= 0; s--) {
        const shadow = shadows[s];
        if (shadow.inset || colorAlpha(shadow.color) <= 0) continue;
        ctx.save();
        ctx.shadowColor = shadow.color;
        ctx.shadowBlur = shadow.blur * sx;
        ctx.shadowOffsetX = (shadow.x + offset) * sx;
        ctx.shadowOffsetY = shadow.y * sy;
        ctx.fillStyle = "#000";
        ctx.beginPath();
        roundRect(
          ctx,
          -shadow.spread - offset,
          -shadow.spread,
          pw + shadow.spread * 2,
          ph + shadow.spread * 2,
          Math.max(0, radius + shadow.spread),
        );
        ctx.fill();
        ctx.restore();
      }
      ctx.restore();
    }

    ctx.save();
    ctx.beginPath();
    roundRect(ctx, 0, 0, pw, ph, radius);
    ctx.fillStyle = style.backgroundColor;
    ctx.fill();
    ctx.clip();
    const borderWidth = parseFloat(style.borderTopWidth) || 0;
    if (borderWidth > 0 && colorAlpha(style.borderTopColor) > 0) {
      ctx.lineWidth = borderWidth;
      ctx.strokeStyle = style.borderTopColor;
      ctx.beginPath();
      roundRect(ctx, borderWidth / 2, borderWidth / 2, pw - borderWidth, ph - borderWidth, radius);
      ctx.stroke();
    }

    const options = Array.from(
      popup.querySelectorAll<HTMLElement>(".cui-ps-option, .cui-ps-group-label"),
    );
    for (let i = 0; i < options.length; i++) {
      const option = options[i];
      const os = getComputedStyle(option);
      const rect = option.getBoundingClientRect();
      const x = rect.left - popupBox.left;
      const y = rect.top - popupBox.top;
      if (y > ph || y + rect.height < 0) continue;
      ctx.save();
      ctx.globalAlpha = parseFloat(os.opacity) || 1;
      if (colorAlpha(os.backgroundColor) > 0) {
        ctx.beginPath();
        roundRect(ctx, x, y, rect.width, rect.height, parseFloat(os.borderTopLeftRadius) || 0);
        ctx.fillStyle = os.backgroundColor;
        ctx.fill();
      }
      for (const child of Array.from(option.children)) {
        const cs = getComputedStyle(child);
        if (cs.display === "none" || parseFloat(cs.opacity) === 0) continue;
        const cr = child.getBoundingClientRect();
        const cx = cr.left - popupBox.left;
        const cy = cr.top - popupBox.top;
        if (child.classList.contains("cui-ps-swatch")) {
          ctx.beginPath();
          ctx.arc(cx + cr.width / 2, cy + cr.height / 2, cr.width / 2, 0, Math.PI * 2);
          ctx.fillStyle = cs.backgroundColor;
          ctx.fill();
        } else if (child.classList.contains("cui-ps-check")) {
          ctx.save();
          ctx.translate(cx, cy);
          ctx.scale(cr.width / 16, cr.height / 16);
          ctx.lineWidth = 1.75;
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          ctx.strokeStyle = cs.color;
          ctx.stroke(new Path2D(CHECK_PATH));
          ctx.restore();
        } else if (child.textContent) {
          drawText(ctx, child as HTMLElement, popupBox.left, popupBox.top);
        }
      }
      ctx.restore();
    }
    ctx.restore();
    return replica;
  }

  function drawText(
    ctx: CanvasRenderingContext2D,
    el: HTMLElement,
    originX: number,
    originY: number,
  ) {
    const text = el.textContent ?? "";
    if (!text) return;
    const style = getComputedStyle(el);
    const range = document.createRange();
    range.selectNodeContents(el);
    const r = range.getBoundingClientRect();
    ctx.font = fontOf(style);
    const spacing = style.letterSpacing;
    if ("letterSpacing" in ctx) {
      (ctx as CanvasRenderingContext2D & { letterSpacing: string }).letterSpacing =
        spacing === "normal" ? "0px" : spacing;
    }
    ctx.fillStyle = style.color;
    ctx.textBaseline = "alphabetic";
    const ascent = ctx.measureText(text).fontBoundingBoxAscent;
    ctx.fillText(text, r.left - originX, r.top - originY + ascent);
  }

  function inkOf(el: HTMLElement) {
    const rect = textRect(el);
    const text = el.textContent ?? "";
    if (!rect || !text) return null;
    const style = getComputedStyle(el);
    const color = parseColor(style.color);
    const pad = 2;
    const step = 1 / dpr;
    const width = Math.ceil((rect.w + pad * 2) * dpr);
    const height = Math.ceil((rect.h + pad * 2) * dpr);
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, width);
    canvas.height = Math.max(1, height);
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return null;
    ctx.scale(dpr, dpr);
    ctx.beginPath();
    ctx.rect(pad, pad, rect.w, rect.h);
    ctx.clip();
    ctx.font = fontOf(style);
    const spacing = style.letterSpacing;
    if ("letterSpacing" in ctx) {
      (ctx as CanvasRenderingContext2D & { letterSpacing: string }).letterSpacing =
        spacing === "normal" ? "0px" : spacing;
    }
    ctx.fillStyle = "#fff";
    ctx.textBaseline = "alphabetic";
    const ascent = ctx.measureText(text).fontBoundingBoxAscent;
    ctx.fillText(text, pad, pad + ascent);
    const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    let stride = 1;
    let inkCount = 0;
    for (let i = 3; i < data.length; i += 4) if (data[i] > 20) inkCount++;
    while (inkCount / (stride * stride) > MAX_TEXT) stride++;
    const cells: number[] = [];
    for (let y = 0; y < canvas.height; y += stride) {
      for (let x = 0; x < canvas.width; x += stride) {
        let a = 0;
        for (let yy = 0; yy < stride && y + yy < canvas.height; yy++) {
          for (let xx = 0; xx < stride && x + xx < canvas.width; xx++) {
            a = Math.max(a, data[((y + yy) * canvas.width + x + xx) * 4 + 3]);
          }
        }
        if (a <= 20) continue;
        cells.push(
          rect.x - pad + (x + stride / 2) * step,
          rect.y - pad + (y + stride / 2) * step,
          a / 255,
        );
      }
    }
    return { cells: Float32Array.from(cells), color, size: step * stride, rect };
  }

  function origin(i: number, out: [number, number]) {
    out[0] = valueRect.x + rand[i * 6] * valueRect.w;
    if (surfaceOnly && focusRect) {
      const edge = side > 0 ? valueRect.y : valueRect.y + valueRect.h;
      const depth = Math.min(42, valueRect.h * 0.32);
      out[1] = edge + side * depth * (0.1 + 0.9 * rand[i * 6 + 1]);
      return;
    }
    if (config.overlay) {
      out[1] = (side > 0 ? valueRect.y + valueRect.h - cell * 0.8
        : valueRect.y + cell * 0.8) + (rand[i * 6 + 1] - 0.5) * cell * 0.6;
      return;
    }
    out[1] = (side > 0 ? th - cell * 0.8 : cell * 0.8) + (rand[i * 6 + 1] - 0.5) * cell * 0.6;
  }

  const state = { x: 0, y: 0, size: 0, tex: 0, alpha: 0, mask: 0 };

  function evaluate(i: number, t: number) {
    const m = mode[i];
    const size = cell;
    if (m === MODE_HOME) {
      state.x = homeX[i];
      state.y = homeY[i];
      state.size = size;
      state.tex = 1;
      state.alpha = 0;
      state.mask = 1;
      return;
    }
    if (m === MODE_GONE) {
      state.x = bx[i];
      state.y = by[i];
      state.size = 0;
      state.tex = 0;
      state.alpha = 0;
      state.mask = 0;
      return;
    }
    const start = t0[i];
    const s = clamp01((t - start) / dur[i]);
    if (m === MODE_IN) {
      const over = c1x[i];
      const lag = c1y[i];
      const u = s - 1;
      const across = 1 + (over + 1) * u * u * u + over * u * u;
      const sv = clamp01((s - lag) / (1 - lag));
      const down = 1 - Math.pow(1 - sv, 2.4);
      let x = ax[i] + (bx[i] - ax[i]) * across + c2x[i] * Math.sin(Math.PI * s);
      let y = ay[i] + (by[i] - ay[i]) * down + c2y[i] * Math.sin(Math.PI * sv);
      const wobble = Math.pow(Math.sin(Math.PI * s), 1.2) * config.turbulence * 20;
      if (wobble > 0.01) {
        x += wobble * noiseX(i, t);
        y += wobble * 0.7 * noiseY(i, t);
      }
      if (wasHome[i] && !surfaceOnly) {
        const focusMode = surfaceOnly && focusRect !== null;
        const boundX = focusMode ? valueRect.x : hostX + PAD;
        const boundW = focusMode ? valueRect.w : pw;
        const slack = boundW * 0.15 + 8;
        const left = boundX - slack;
        x = Math.min(Math.max(x, left), left + boundW + slack * 2);
        const loose = 1 - smooth(0.55, 1, s);
        const beyondRight = focusMode ? boundX + boundW : tw;
        const beyond = Math.max(0, -x, x - beyondRight);
        const droop =
          (beyond * 0.65 + beyond * beyond * 0.006) * loose * (0.7 + 0.6 * rand[i * 6 + 3]);
        const rough = 1 - smooth(0.15, 0.85, s);
        const ragged =
          (rand[i * 6 + 1] * 3 + noiseY(i, t) * 0.8) * cell * rough;
        y += side * (droop + ragged);
        const boundTop = focusMode ? valueRect.y : 0;
        const boundH = focusMode ? valueRect.h : th;
        const top = (side > 0 ? boundTop + boundH - cell : boundTop + cell) + side * droop;
        const over = side > 0 ? top - y : y - top;
        if (over > 0) y += side * over * 0.7;
      }
      const landed = smooth(start + dur[i], start + dur[i] + LAND / speed(), t);
      state.x = x;
      state.y = y;
      state.size = startSize[i] + (size - startSize[i]) * smooth(0, 0.35, s);
      state.tex = startTex[i] + (1 - startTex[i]) * smooth(0.5, 1, s);
      state.alpha = 1 - landed;
      state.mask = landed;
      return;
    }
    if (t < start) {
      state.x = ax[i];
      state.y = ay[i];
      state.size = startSize[i];
      state.tex = startTex[i];
      state.alpha = wasHome[i] ? 0 : 1;
      state.mask = wasHome[i] ? 1 : 0;
      return;
    }
    const e = easeInOut(s);
    let x = bezier(ax[i], c1x[i], c2x[i], bx[i], e);
    let y = bezier(ay[i], c1y[i], c2y[i], by[i], e);
    const ox = x - bx[i];
    const oy = y - by[i];
    const turn = spin[i] * smooth(0.2, 1, s) * clamp01(1 - Math.hypot(ox, oy) / 240);
    if (turn !== 0) {
      const cs = Math.cos(turn);
      const sn = Math.sin(turn);
      const squash = 1 - 0.3 * Math.min(1, Math.abs(turn));
      x = bx[i] + ox * cs - oy * sn;
      y = by[i] + (ox * sn + oy * cs) * squash;
    }
    const wobble = Math.pow(Math.sin(Math.PI * s), 1.1) * config.turbulence * 24;
    if (wobble > 0.01) {
      x += wobble * noiseX(i, t);
      y += wobble * noiseY(i, t);
    }
    state.x = x;
    state.y = y;
    state.size = startSize[i] * (1 - 0.6 * smooth(0.6, 1, s));
    state.tex = startTex[i] * (1 - smooth(0, 0.3, s));
    state.alpha = 1 - smooth(0.82, 1, s);
    state.mask = 0;
    if (s >= 1) mode[i] = MODE_GONE;
  }

  function noiseX(i: number, t: number) {
    const hx = homeX[i];
    const hy = homeY[i];
    const r = rand[i * 6 + 2];
    return (
      Math.sin(t * 2.3 + hy * 0.045 + r * 1.7) +
      0.5 * Math.sin(t * 4.1 + hx * 0.07 + r * 4.0)
    ) * 0.66;
  }

  function noiseY(i: number, t: number) {
    const hx = homeX[i];
    const hy = homeY[i];
    const r = rand[i * 6 + 3];
    return (
      Math.cos(t * 1.9 + hx * 0.05 + r * 2.1) +
      0.5 * Math.cos(t * 3.6 + hy * 0.06 + r * 3.3)
    ) * 0.66;
  }

  function beginOpen(t: number) {
    const k = speed();
    const spread = clamp01(config.spread);
    const focusMode = surfaceOnly && focusGridBounds() !== null;
    const centerX = focusMode ? valueRect.x + valueRect.w / 2 : hostX + PAD + pw / 2;
    const spanW = focusMode ? valueRect.w : pw;
    const o: [number, number] = [0, 0];
    let maxDist = 1;
    for (let i = 0; i < count; i++) {
      origin(i, o);
      maxDist = Math.max(maxDist, Math.hypot(homeX[i] - o[0], homeY[i] - o[1]));
    }
    const axis = (valueRect.x + valueRect.w / 2 + centerX) / 2;
    const reach = Math.max(axis - (hostX + PAD), hostX + PAD + spanW - axis, 1);
    for (let i = 0; i < count; i++) {
      evaluate(i, t);
      const r = i * 6;
      const tx = homeX[i];
      const ty = homeY[i];
      if (mode[i] === MODE_OUT && t < t0[i] && wasHome[i]) {
        mode[i] = MODE_HOME;
        continue;
      }
      if (mode[i] === MODE_HOME) continue;
      if (mode[i] === MODE_OUT && state.alpha > 0.01) {
        ax[i] = state.x;
        ay[i] = state.y;
        startSize[i] = Math.max(state.size, cell * 0.5);
        startTex[i] = state.tex;
        t0[i] = t;
        dur[i] = (0.3 + 0.16 * rand[r + 4]) / k;
        c1x[i] = 0;
        c1y[i] = 0;
        c2x[i] = 0;
        c2y[i] = 0;
        wasHome[i] = 0;
      } else {
        origin(i, o);
        ax[i] = o[0];
        ay[i] = o[1];
        startSize[i] = cell * 0.9;
        startTex[i] = 0;
        const dist = Math.hypot(tx - o[0], ty - o[1]) / maxDist;
        const across = Math.abs(tx - axis) / reach;
        t0[i] = surfaceOnly
          ? t + (0.015 + 0.15 * dist + 0.04 * rand[r + 4]) / k
          : t + (rand[r + 4] * 0.08) / k;
        dur[i] = (0.4 + 0.28 * dist + 0.1 * rand[r + 5]) / k;
        c1x[i] = (0.6 + 2.6 * spread) * (0.6 + 0.4 * rand[r + 2]);
        c1y[i] = Math.min(0.62, 0.5 * Math.pow(across, 1.1) * (0.75 + 0.5 * rand[r + 3]));
        c2x[i] = ((tx - centerX) / Math.max(1, spanW / 2)) * spread * (8 + 24 * rand[r + 5]);
        c2y[i] = side * (rand[r + 1] - 0.5) * 10;
        wasHome[i] = 1;
      }
      bx[i] = tx;
      by[i] = ty;
      mode[i] = MODE_IN;
    }
    shadowFrom = currentShadow(t);
    shadowTo = 1;
    shadowStart = t + (surfaceOnly ? 0 : 0.42 / k);
    shadowDur = surfaceOnly ? 0.04 : 0.4 / k;
  }

  function beginClose(t: number) {
    const k = speed();
    const spread = clamp01(config.spread);
    const centerX = hostX + PAD + pw / 2;
    const inkCount = newInk.length / 3;
    const turnSign = -side;
    for (let i = 0; i < count; i++) {
      evaluate(i, t);
      const r = i * 6;
      const m = mode[i];
      if (m === MODE_GONE) continue;
      if (m === MODE_IN && t < t0[i]) {
        mode[i] = MODE_GONE;
        bx[i] = ax[i];
        by[i] = ay[i];
        continue;
      }
      let sx: number;
      let sy: number;
      if (m === MODE_HOME || (m === MODE_IN && state.mask > 0.5)) {
        sx = homeX[i];
        sy = homeY[i];
        wasHome[i] = 1;
        startTex[i] = 1;
        startSize[i] = cell;
        t0[i] = t + (0.03 + (1 - far[i]) * 0.16 + rand[r + 4] * 0.06) / k;
        dur[i] = (0.46 + 0.12 * rand[r + 5]) / k;
      } else {
        sx = state.x;
        sy = state.y;
        wasHome[i] = 0;
        startTex[i] = state.tex;
        startSize[i] = Math.max(state.size, cell * 0.3);
        t0[i] = t;
        dur[i] = (0.36 + 0.1 * rand[r + 5]) / k;
      }
      let ex = valueRect.x + valueRect.w * rand[r];
      let ey = valueRect.y + valueRect.h * 0.5;
      if (inkCount > 0) {
        const pick = Math.min(inkCount - 1, Math.floor(rand[r + 1] * inkCount));
        ex = newInk[pick * 3];
        ey = newInk[pick * 3 + 1];
      }
      const out = (sx - centerX) / (pw / 2);
      ax[i] = sx;
      ay[i] = sy;
      c1x[i] = sx + out * (0.3 + spread) * (18 + 40 * rand[r + 2]);
      c1y[i] = sy + side * (0.3 + spread) * (40 + 60 * rand[r + 3]);
      c2x[i] = ex + (rand[r + 4] - 0.5) * spread * 150;
      c2y[i] = ey - side * (26 + 54 * rand[r + 1]) * (0.4 + spread);
      bx[i] = ex;
      by[i] = ey;
      spin[i] =
        turnSign *
        (rand[r + 5] < 0.86 ? 1 : -0.7) *
        (0.35 + 0.55 * rand[r + 2]) *
        Math.PI *
        (0.4 + config.turbulence);
      mode[i] = MODE_OUT;
    }
    shadowFrom = currentShadow(t);
    shadowTo = 0;
    shadowStart = t;
    shadowDur = 0.36 / k;
  }

  function currentShadow(t: number) {
    const s = smooth(0, 1, (t - shadowStart) / Math.max(shadowDur, 1e-3));
    return shadowFrom + (shadowTo - shadowFrom) * s;
  }

  function beginMorph(t: number, oldInk: ReturnType<typeof inkOf>, nextInk: ReturnType<typeof inkOf>) {
    const k = speed();
    const oldN = oldInk ? oldInk.cells.length / 3 : 0;
    const newN = nextInk ? nextInk.cells.length / 3 : 0;
    textCount = oldN + newN;
    txFrom = new Float32Array(textCount);
    tyFrom = new Float32Array(textCount);
    txTo = new Float32Array(textCount);
    tyTo = new Float32Array(textCount);
    tt0 = new Float32Array(textCount);
    tdur = new Float32Array(textCount);
    tcov = new Float32Array(textCount);
    tkind = new Uint8Array(textCount);
    tcolor = new Float32Array(textCount * 3);
    tcell = new Float32Array(textCount);
    morphEnd = t;
    let n = 0;
    if (oldInk) {
      const { cells, color, size, rect } = oldInk;
      for (let j = 0; j < oldN; j++, n++) {
        const x = cells[j * 3];
        const y = cells[j * 3 + 1];
        const xFrac = (x - rect.x) / Math.max(rect.w, 1);
        txFrom[n] = x;
        tyFrom[n] = y;
        txTo[n] = x + (random() - 0.5) * 16;
        tyTo[n] = y + (random() - 0.5) * 9 + side * 3;
        tt0[n] = t + (0.02 + random() * 0.1 + xFrac * 0.06) / k;
        tdur[n] = (0.3 + random() * 0.12) / k;
        tcov[n] = cells[j * 3 + 2];
        tkind[n] = 0;
        tcolor.set(color, n * 3);
        tcell[n] = size;
        morphEnd = Math.max(morphEnd, tt0[n] + tdur[n]);
      }
    }
    if (nextInk) {
      const { cells, color, size, rect } = nextInk;
      for (let j = 0; j < newN; j++, n++) {
        const x = cells[j * 3];
        const y = cells[j * 3 + 1];
        const xFrac = (x - rect.x) / Math.max(rect.w, 1);
        txFrom[n] = x + (random() - 0.5) * 44;
        tyFrom[n] = y + (random() - 0.5) * 26 + side * 4;
        txTo[n] = x;
        tyTo[n] = y;
        tt0[n] = t + (0.26 + random() * 0.16 + xFrac * 0.1) / k;
        tdur[n] = (0.22 + random() * 0.06) / k;
        tcov[n] = cells[j * 3 + 2];
        tkind[n] = 1;
        tcolor.set(color, n * 3);
        tcell[n] = size;
        morphEnd = Math.max(morphEnd, tt0[n] + tdur[n]);
      }
    }
    morphActive = textCount > 0;
    if (morphActive) valueEl.dataset.morph = "";
  }

  function endMorph() {
    morphActive = false;
    textCount = 0;
    delete valueEl.dataset.morph;
  }

  function ensureInstances(n: number) {
    if (instances.length < n * STRIDE) {
      instances = new Float32Array(Math.ceil(n * 1.25) * STRIDE);
    }
  }

  function step(t: number) {
    let busy = false;
    let n = 0;
    ensureInstances(count + textCount);
    const data = instances;
    const ox = outX;
    const oy = outY;
    const hw = pw + PAD * 2;
    const hh = ph + PAD * 2;
    const gridX = hostX + PAD;
    const gridY = hostY + PAD;
    let allLanded = true;
    let allGone = true;
    const drawMode = modeIndex();
    const dither = drawMode === 1;
    const shading = clamp01(config.shade);
    const tick = Math.floor(t * 15);
    for (let i = 0; i < count; i++) {
      evaluate(i, t);
      const m = mode[i];
      const leaving = dither && m !== MODE_IN && wasHome[i] === 1;
      mask[cellOf[i]] = Math.round((leaving ? Math.max(state.mask, state.tex) : state.mask) * 255);
      if (m === MODE_IN && state.mask < 1) allLanded = false;
      if (m !== MODE_GONE) allGone = false;
      if (state.alpha <= 0.004 || state.size <= 0.05) continue;
      const o = n * STRIDE;
      if (dither) {
        const hx = homeX[i];
        const hy = homeY[i];
        const patch =
          0.6 * Math.sin(hx * 0.05 + 0.6 * Math.sin(hy * 0.04)) * Math.cos(hy * 0.07 - 0.8) +
          0.4 * Math.sin((hx * 0.7 - hy) * 0.035 + 2.1);
        const weight =
          state.alpha *
          (surfaceOnly ? 0.62 : 1) *
          DITHER_INK *
          (1 + shading * 0.8 * patch) *
          (leaving ? 1 - state.tex : 1);
        if (weight <= 0.002) continue;
        data[o] = state.x - ox;
        data[o + 1] = state.y - oy;
        data[o + 2] = state.size;
        data[o + 3] = weight;
        data[o + 4] = ink[0];
        data[o + 5] = ink[1];
        data[o + 6] = ink[2];
        data[o + 7] = 0;
        data[o + 8] = 0;
        data[o + 9] = 0;
        data[o + 10] = config.overlay ? 0 : 1;
        data[o + 11] = 0;
        n++;
        continue;
      }
      data[o] = gridX + (Math.floor((state.x - gridX) / cell) + 0.5) * cell - ox;
      data[o + 1] = gridY + (Math.floor((state.y - gridY) / cell) + 0.5) * cell - oy;
      let style = 0;
      if (drawMode === 2) {
        const energy = 0.3 + 0.7 * rand[i * 6 + 5];
        const fill = energy + (1 - energy) * state.tex;
        style = Math.min(GLYPHS.length - 1, Math.floor(fill * GLYPHS.length));
        if (hash01(i * 12.9898 + tick * 78.233) < 0.35 * (1 - state.tex)) {
          style = Math.floor(hash01(i * 4.1414 + tick * 31.7) * GLYPHS.length);
        }
      }
      data[o + 2] = surfaceOnly ? state.size * 0.9 : state.size;
      data[o + 3] = state.alpha * (surfaceOnly ? 0.62 : 1);
      data[o + 4] = shadeC[i * 3];
      data[o + 5] = shadeC[i * 3 + 1];
      data[o + 6] = shadeC[i * 3 + 2];
      data[o + 7] = state.tex;
      data[o + 8] = (homeX[i] - hostX) / hw;
      data[o + 9] = (homeY[i] - hostY) / hh;
      data[o + 10] = config.overlay ? 0 : 1;
      data[o + 11] = style;
      n++;
    }
    for (let j = 0; j < textCount; j++) {
      const s = clamp01((t - tt0[j]) / tdur[j]);
      let x: number;
      let y: number;
      let alpha: number;
      let size: number;
      if (tkind[j] === 0) {
        const e = 1 - (1 - s) * (1 - s);
        x = txFrom[j] + (txTo[j] - txFrom[j]) * e;
        y = tyFrom[j] + (tyTo[j] - tyFrom[j]) * e;
        alpha = tcov[j] * (1 - smooth(0.05, 0.9, s));
        size = tcell[j] * (1 + 1.2 * s);
      } else {
        if (t < tt0[j]) continue;
        const e = easeOut(s);
        x = txFrom[j] + (txTo[j] - txFrom[j]) * e;
        y = tyFrom[j] + (tyTo[j] - tyFrom[j]) * e;
        alpha = tcov[j] * smooth(0, 0.3, s);
        size = tcell[j] * (1 + 1.5 * (1 - e));
      }
      if (alpha <= 0.004) continue;
      const o = n * STRIDE;
      data[o] = x - ox;
      data[o + 1] = y - oy;
      data[o + 2] = size;
      data[o + 3] = alpha;
      data[o + 4] = tcolor[j * 3];
      data[o + 5] = tcolor[j * 3 + 1];
      data[o + 6] = tcolor[j * 3 + 2];
      data[o + 7] = 0;
      data[o + 8] = 0;
      data[o + 9] = 0;
      data[o + 10] = 0;
      data[o + 11] = -1;
      n++;
    }

    const shadow = currentShadow(t);
    const panelVisible = !surfaceOnly && panelReady && (phase === "opening" || phase === "closing");
    if (panelVisible) {
      const corner = Math.round(shadow * 255);
      for (let i = 0; i < cornerCells.length; i++) mask[cornerCells[i]] = corner;
      rendererUploadMask(mask, cols, rows);
    }
    const frame: FrameParams = {
      width: outW,
      height: outH,
      panel: panelVisible,
      panelRect: [hostX - ox, hostY - oy, hw, hh],
      popupRect: [PAD, PAD, pw, ph],
      cell,
      cols,
      rows,
      shadow,
      trigger: [-ox, -oy, tw, th],
      radius: triggerRadius,
      tap: [cell / 4 / hw, cell / 4 / hh],
      mode: drawMode,
      ditherPx: Math.max(1, Math.round(Math.max(1, Math.round(cell / 2)) * dpr)),
      ink,
      glyphCount: GLYPHS.length,
    };
    rendererDraw(frame, data, n);

    const shadowDone = t >= shadowStart + shadowDur;
    if (phase === "opening") {
      if (allLanded && shadowDone) finishOpen();
      else busy = true;
    } else if (phase === "closing") {
      if (allGone && shadowDone) finishClose();
      else busy = true;
    }
    if (morphActive) {
      if (t >= morphEnd) {
        endMorph();
        if (phase === "closed" || phase === "open") rendererClear();
      } else busy = true;
    }
    if (!busy && phase === "closed" && !morphActive) {
      output.style.display = "none";
    }
    return busy;
  }

  function loop() {
    raf = 0;
    if (destroyed) return;
    const busy = step(performance.now() / 1000);
    if (busy && document.visibilityState !== "hidden") {
      raf = requestAnimationFrame(loop);
    }
  }

  function kick() {
    if (!raf && !destroyed) raf = requestAnimationFrame(loop);
  }

  function setOpenAttr(open: boolean) {
    if (open) container.dataset.open = "";
    else delete container.dataset.open;
    trigger.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function hideMenu(hidden: boolean) {
    host.style.opacity = hidden && !native ? "0" : "";
  }

  function openMenu() {
    if (destroyed || config.disabled || items.length === 0) return;
    if (phase === "open" || phase === "opening") return;
    const wasClosing = phase === "closing";
    cancelClosePending();
    setOpenAttr(true);
    popup.style.pointerEvents = "";
    const index = indexOf(selected);
    setHighlight(index >= 0 && !items[index].disabled ? index : enabledFrom(0, 1), false);
    onOpenChange?.(true);
    openCompletePending = true;

    if (!particlesOn()) {
      if (morphActive) finishAll();
      phase = "open";
      openedWithParticles = false;
      measure();
      hideMenu(false);
      if (!effectsDisabled()) {
        popup.animate(
          reducedMotion
            ? [{ opacity: 0 }, { opacity: 1 }]
            : [
                { opacity: 0, transform: `translateY(${-4 * side}px) scale(.98)` },
                { opacity: 1, transform: "none" },
              ],
          { duration: 150, easing: EASE },
        );
      }
      requestNativePaint();
      scrollHighlightIntoView();
      notifyOpenComplete();
      return;
    }

    output.style.display = "block";
    if (!wasClosing) {
      measure();
      if (surfaceOnly && !focusGridBounds()) {
        phase = "open";
        openedWithParticles = false;
        output.style.display = "none";
        rendererClear();
        scrollHighlightIntoView();
        notifyOpenComplete();
        return;
      }
      buildGrid();
      panelReady = false;
    } else {
      host.style.display = "block";
    }
    hideMenu(true);
    phase = "opening";
    openedWithParticles = true;
    uploadGlyphs();
    shadeAll(accentFor(indexOf(selected)));
    const t = performance.now() / 1000;
    if (native) {
      requestNativePaint();
    } else if (!surfaceOnly) {
      const image = drawReplica();
      if (image) {
        rendererUploadPanel(image);
        panelReady = true;
      }
    }
    openStartT = t;
    beginOpen(t);
    step(t);
    kick();
  }

  function closeMenu(pick?: number) {
    if (destroyed) return;
    if (phase === "closed" || phase === "closing") {
      if (pick !== undefined) applyPick(pick, true);
      return;
    }
    openCompletePending = false;
    const t = performance.now() / 1000;
    const changed = pick !== undefined && pick >= 0 && items[pick]?.value !== selected;
    const animated = !surfaceOnly && particlesOn() &&
      (phase === "opening" || openedWithParticles);
    const oldInk = changed && animated ? inkOf(currentEl) : null;
    if (pick !== undefined) applyPick(pick, false);
    setOpenAttr(false);
    setHighlight(-1);
    popup.style.pointerEvents = "none";
    onOpenChange?.(false);
    const accent = accentFor(indexOf(selected));

    if (surfaceOnly) {
      phase = "closed";
      openCompletePending = false;
      cancelClosePending();
      if (morphActive) endMorph();
      if (raf) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
      hideMenu(true);
      host.style.display = "none";
      output.style.display = "none";
      rendererClear();
      return;
    }

    if (!animated || effectsDisabled()) {
      phase = "closed";
      cancelClosePending();
      if (morphActive) endMorph();
      if (effectsDisabled()) {
        host.style.display = "none";
        output.style.display = "none";
        rendererClear();
        return;
      }
      const animation = popup.animate([{ opacity: 1 }, { opacity: 0 }], {
        duration: 100,
        easing: EASE,
      });
      animation.onfinish = () => {
        if (phase === "closed") host.style.display = "none";
      };
      return;
    }

    valueRect = textRect(currentEl) ?? valueRect;
    const nextInk = inkOf(currentEl);
    newInk = nextInk ? nextInk.cells : new Float32Array(0);
    if (changed) beginMorph(t, oldInk, nextInk);

    const wasOpen = phase === "open";
    phase = "closing";
    output.style.display = "block";
    if (wasOpen && native) {
      panelReady = false;
      closePending = { accent };
      requestNativePaint();
      closeTimer = window.setTimeout(() => {
        if (!closePending) return;
        if (host instanceof HTMLCanvasElement) {
          rendererUploadPanel(host);
          panelReady = true;
        }
        startClose(performance.now() / 1000);
      }, 120);
      step(t);
      kick();
      return;
    }
    if (wasOpen) {
      const image = drawReplica();
      if (image) {
        rendererUploadPanel(image);
        panelReady = true;
      }
    }
    uploadGlyphs();
    shadeAll(accent);
    hideMenu(true);
    beginClose(t);
    step(t);
    kick();
  }

  function startClose(t: number) {
    if (!closePending) return;
    const { accent } = closePending;
    cancelClosePending();
    uploadGlyphs();
    shadeAll(accent);
    beginClose(t);
    step(t);
    kick();
    const canvas = host;
    const ctx = sourceCtx;
    if (ctx && canvas instanceof HTMLCanvasElement) {
      requestAnimationFrame(() => {
        if (phase === "closing" && host === canvas) {
          ctx.clearRect(0, 0, canvas.width, canvas.height);
        }
      });
    }
  }

  function cancelClosePending() {
    closePending = null;
    if (closeTimer) {
      window.clearTimeout(closeTimer);
      closeTimer = 0;
    }
  }

  function applyPick(index: number, animate: boolean) {
    const item = items[index];
    if (!item || item.disabled || item.value === selected) return;
    let oldInk: ReturnType<typeof inkOf> = null;
    if (animate && particlesOn()) {
      if (phase === "closed") {
        output.style.display = "block";
        measure();
        host.style.display = "none";
      }
      oldInk = inkOf(currentEl);
    }
    selected = item.value;
    syncSelection();
    onChange?.(item.value);
    if (animate && oldInk) morphTo(oldInk);
  }

  function morphTo(oldInk: ReturnType<typeof inkOf>) {
    if (!particlesOn()) return;
    valueRect = textRect(currentEl) ?? valueRect;
    const nextInk = inkOf(currentEl);
    if (phase === "closed") newInk = nextInk ? nextInk.cells : new Float32Array(0);
    output.style.display = "block";
    beginMorph(performance.now() / 1000, oldInk, nextInk);
    kick();
  }

  function notifyOpenComplete() {
    if (!openCompletePending) return;
    openCompletePending = false;
    try {
      onOpenComplete?.();
    } catch {
      // technical callback errors must never break the select lifecycle
    }
  }

  function finishOpen() {
    phase = "open";
    for (let i = 0; i < count; i++) mode[i] = MODE_HOME;
    if (native) {
      handoffPending = true;
      requestNativePaint();
    } else {
      hideMenu(false);
      if (!morphActive) rendererClear();
    }
    if (surfaceOnly) {
      output.style.display = "none";
      rendererClear();
    }
    scrollHighlightIntoView();
    notifyOpenComplete();
  }

  function finishClose() {
    phase = "closed";
    host.style.display = "none";
    panelReady = false;
    if (!morphActive) {
      rendererClear();
      output.style.display = "none";
    }
  }

  function finishAll() {
    cancelClosePending();
    if (morphActive) endMorph();
    if (phase === "opening") {
      phase = "open";
      for (let i = 0; i < count; i++) mode[i] = MODE_HOME;
      hideMenu(false);
      requestNativePaint();
      notifyOpenComplete();
    } else if (phase === "closing") {
      phase = "closed";
      for (let i = 0; i < count; i++) mode[i] = MODE_GONE;
      host.style.display = "none";
    }
    if (handoffPending || handoffQueued) requestNativePaint();
    handoffPending = false;
    handoffQueued = false;
    rendererClear();
    output.style.display = "none";
  }

  function scrollHighlightIntoView() {
    if (config.passive) return;
    const el = highlighted >= 0 ? optionEls[highlighted] : null;
    if (el && popup.scrollHeight > popup.clientHeight) {
      el.scrollIntoView({ block: "nearest" });
    }
  }

  function requestNativePaint() {
    if (native && host instanceof HTMLCanvasElement) {
      (host as PaintableCanvas).requestPaint?.();
    }
  }

  let paintRetries = 0;

  function stashCapture(canvas: HTMLCanvasElement) {
    if (!handoffCopy) handoffCopy = document.createElement("canvas");
    if (handoffCopy.width !== canvas.width || handoffCopy.height !== canvas.height) {
      handoffCopy.width = canvas.width;
      handoffCopy.height = canvas.height;
    }
    const ctx = handoffCopy.getContext("2d");
    if (!ctx || !sourceCtx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(canvas, 0, 0);
    sourceCtx.clearRect(0, 0, canvas.width, canvas.height);
  }

  function finishHandoff() {
    if (!handoffQueued) return;
    handoffQueued = false;
    if (phase !== "open" || !sourceCtx || !handoffCopy) return;
    if (!(host instanceof HTMLCanvasElement)) return;
    if (!morphActive) rendererClear();
    sourceCtx.drawImage(handoffCopy, 0, 0);
  }

  function onPaint() {
    if (!native || !sourceCtx || !(host instanceof HTMLCanvasElement)) return;
    if (phase === "closed" || host.style.display === "none") return;
    const canvas = host;
    try {
      sourceCtx.reset();
      drawHtmlInCanvas(canvas, sourceCtx, box);
      paintRetries = 0;
    } catch (error) {
      if (paintRetries < 6 && error instanceof DOMException && error.name === "InvalidStateError") {
        paintRetries++;
        requestAnimationFrame(() => requestNativePaint());
        return;
      }
      console.warn("ParticleSelect: html-in-canvas capture failed, drawing the menu itself.", error);
      native = false;
      swapToDivHost();
      if (phase === "opening" || phase === "closing") {
        hideMenu(true);
        const image = drawReplica();
        if (image) {
          rendererUploadPanel(image);
          panelReady = true;
        }
      }
      if (phase === "open") hideMenu(false);
      return;
    }
    if (phase === "open") {
      if (handoffPending || handoffQueued) {
        stashCapture(canvas);
        if (handoffPending) {
          handoffPending = false;
          handoffQueued = true;
          requestAnimationFrame(finishHandoff);
        }
      }
      return;
    }
    rendererUploadPanel(canvas);
    const t = performance.now() / 1000;
    if (closePending) {
      panelReady = true;
      startClose(t);
      return;
    }
    sourceCtx.clearRect(0, 0, canvas.width, canvas.height);
    if (phase === "opening") panelReady = true;
    step(t);
    kick();
  }

  if (native && host instanceof HTMLCanvasElement) {
    (host as PaintableCanvas).onpaint = onPaint;
  }

  let typeBuffer = "";
  let typeTimer = 0;

  function typeahead(char: string) {
    const n = items.length;
    if (!n) return;
    window.clearTimeout(typeTimer);
    typeBuffer += char.toLowerCase();
    typeTimer = window.setTimeout(() => {
      typeBuffer = "";
    }, 600);
    const open = phase === "open" || phase === "opening";
    const current = open ? highlighted : indexOf(selected);
    const repeated = typeBuffer.split("").every((c) => c === typeBuffer[0]);
    const query = repeated ? typeBuffer[0] : typeBuffer;
    const start = current < 0 ? 0 : query.length === 1 ? current + 1 : current;
    for (let k = 0; k < n; k++) {
      const index = (start + k) % n;
      const item = items[index];
      if (item.disabled || !item.label.toLowerCase().startsWith(query)) continue;
      if (open) setHighlight(index);
      else applyPick(index, true);
      return;
    }
  }

  function onKeyDown(event: KeyboardEvent) {
    if (config.disabled) return;
    const open = phase === "open" || phase === "opening";
    const n = items.length;
    switch (event.key) {
      case "ArrowDown": {
        event.preventDefault();
        if (!open) {
          openMenu();
          return;
        }
        if (event.altKey) {
          closeMenu(highlighted >= 0 ? highlighted : undefined);
          return;
        }
        const next = enabledFrom(highlighted + 1, 1);
        if (next >= 0) setHighlight(next);
        return;
      }
      case "ArrowUp": {
        event.preventDefault();
        if (!open) {
          openMenu();
          if (indexOf(selected) < 0) setHighlight(enabledFrom(n - 1, -1), false);
          return;
        }
        if (event.altKey) {
          closeMenu(highlighted >= 0 ? highlighted : undefined);
          return;
        }
        const previous = enabledFrom(highlighted < 0 ? n - 1 : highlighted - 1, -1);
        if (previous >= 0) setHighlight(previous);
        return;
      }
      case "Home":
      case "PageUp":
        event.preventDefault();
        if (!open) openMenu();
        setHighlight(enabledFrom(0, 1));
        return;
      case "End":
      case "PageDown":
        event.preventDefault();
        if (!open) openMenu();
        setHighlight(enabledFrom(n - 1, -1));
        return;
      case "Enter":
        event.preventDefault();
        if (open) closeMenu(highlighted >= 0 ? highlighted : undefined);
        else openMenu();
        return;
      case " ":
        if (typeBuffer) {
          event.preventDefault();
          typeahead(" ");
          return;
        }
        event.preventDefault();
        if (open) closeMenu(highlighted >= 0 ? highlighted : undefined);
        else openMenu();
        return;
      case "Escape":
        if (open) {
          event.preventDefault();
          event.stopPropagation();
          closeMenu();
        }
        return;
      case "Tab":
        if (open) closeMenu();
        return;
      default:
        if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
          typeahead(event.key);
        }
    }
  }

  function onTriggerClick() {
    if (config.disabled) return;
    if (phase === "open" || phase === "opening") closeMenu();
    else openMenu();
  }

  function optionIndex(target: EventTarget | null) {
    const el = (target as Element | null)?.closest?.(".cui-ps-option") as HTMLElement | null;
    if (!el || !popup.contains(el)) return -1;
    return Number(el.dataset.index ?? -1);
  }

  function onPopupPointerMove(event: PointerEvent) {
    if (phase !== "open" && phase !== "opening") return;
    const index = optionIndex(event.target);
    if (index >= 0 && !items[index]?.disabled) setHighlight(index, false);
  }

  function onPopupClick(event: MouseEvent) {
    if (phase !== "open" && phase !== "opening") return;
    const index = optionIndex(event.target);
    if (index < 0 || items[index]?.disabled) return;
    closeMenu(index);
  }

  function onPopupMouseDown(event: MouseEvent) {
    event.preventDefault();
  }

  function onDocumentPointerDown(event: PointerEvent) {
    if (phase !== "open" && phase !== "opening") return;
    const target = event.target as Node | null;
    if (target && container.contains(target)) return;
    closeMenu();
  }

  function onDocumentKeyDown(event: KeyboardEvent) {
    if (event.key !== "Escape") return;
    if (phase !== "open" && phase !== "opening") return;
    event.preventDefault();
    event.stopPropagation();
    closeMenu();
  }

  let relayoutFrame = 0;

  function relayout() {
    if (destroyed) return;
    if (surfaceOnly) {
      if (phase === "closed") {
        measure();
        return;
      }
      const wasOpening = phase === "opening";
      const prevW = pw;
      const prevH = ph;
      measure();
      if (!focusGridBounds()) {
        finishAll();
        output.style.display = "none";
        rendererClear();
        return;
      }
      if (wasOpening) {
        const sizeChanged =
          Math.abs(pw - prevW) > 0.5 || Math.abs(ph - prevH) > 0.5;
        if (sizeChanged) {
          const now = performance.now() / 1000;
          const elapsed = Math.max(0, now - openStartT);
          buildGrid();
          panelReady = false;
          uploadGlyphs();
          shadeAll(accentFor(indexOf(selected)));
          openStartT = now - elapsed;
          beginOpen(openStartT);
          step(now);
          kick();
        } else if (!raf) {
          kick();
        }
      } else if (raf) {
        kick();
      }
      return;
    }
    if (phase === "closed") {
      if (config.overlay) measure();
      return;
    }
    if (phase === "open") {
      measure();
      hideMenu(false);
      requestNativePaint();
      return;
    }
    if (phase === "opening" || phase === "closing") {
      if (!config.overlay) {
        finishAll();
        return;
      }
      const prevW = pw;
      const prevH = ph;
      measure();
      if (phase === "opening" && (Math.abs(pw - prevW) > 0.5 || Math.abs(ph - prevH) > 0.5)) {
        finishAll();
        return;
      }
      if (phase === "opening") {
        if (native) {
          requestNativePaint();
        } else {
          const image = drawReplica();
          if (image) {
            rendererUploadPanel(image);
            panelReady = true;
          }
        }
      }
      if (raf) kick();
    }
  }

  function scheduleRelayout() {
    if (destroyed || relayoutFrame) return;
    relayoutFrame = requestAnimationFrame(() => {
      relayoutFrame = 0;
      if (phase === "closed") return;
      relayout();
    });
  }

  function onWindowResize() {
    if (destroyed) return;
    if (config.overlay) {
      scheduleRelayout();
      return;
    }
    if (phase === "opening" || phase === "closing") finishAll();
    if (phase !== "open") return;
    measure();
    hideMenu(false);
    requestNativePaint();
  }

  function onDocumentScroll(event: Event) {
    if (destroyed) return;
    if (phase !== "open" && phase !== "opening") return;
    const target = event.target as Node | null;
    if (target && popup.contains(target)) return;
    scheduleRelayout();
  }

  function onViewportChange() {
    if (destroyed) return;
    if (phase === "closed") return;
    scheduleRelayout();
  }

  function onFocusOut(event: FocusEvent) {
    if (phase !== "open" && phase !== "opening") return;
    const next = event.relatedTarget as Node | null;
    if (next && container.contains(next)) return;
    if (!next && document.hasFocus()) return;
    closeMenu();
  }

  function onVisibility() {
    if (document.visibilityState === "hidden") {
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      if (phase === "opening" || phase === "closing" || morphActive) finishAll();
    }
  }

  function onMotionChange() {
    reducedMotion = motionQuery.matches;
    if (reducedMotion) finishAll();
  }

  function prewarm() {
    if (!config.disabled && !effectsDisabled()) rendererReady();
  }

  if (!config.passive) {
    trigger.addEventListener("click", onTriggerClick);
    trigger.addEventListener("keydown", onKeyDown);
    trigger.addEventListener("pointerenter", prewarm);
    trigger.addEventListener("focus", prewarm);
    popup.addEventListener("pointermove", onPopupPointerMove);
    popup.addEventListener("click", onPopupClick);
    box.addEventListener("mousedown", onPopupMouseDown);
    container.addEventListener("focusout", onFocusOut);
    document.addEventListener("pointerdown", onDocumentPointerDown, true);
    document.addEventListener("keydown", onDocumentKeyDown);
  }
  document.addEventListener("visibilitychange", onVisibility);
  window.addEventListener("resize", onWindowResize, { passive: true });
  document.addEventListener("scroll", onDocumentScroll, { capture: true, passive: true });
  window.visualViewport?.addEventListener("resize", onViewportChange, { passive: true });
  window.visualViewport?.addEventListener("scroll", onViewportChange, { passive: true });
  window.addEventListener("orientationchange", onViewportChange, { passive: true });
  const screenOrientation = typeof screen !== "undefined" ? screen.orientation : null;
  screenOrientation?.addEventListener?.("change", onViewportChange);
  motionQuery.addEventListener("change", onMotionChange);
  schemeQuery.addEventListener("change", syncScheme);
  const themeObserver = new MutationObserver(syncScheme);
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["class", "style", "data-theme", "data-mode"],
  });
  if (document.body) {
    themeObserver.observe(document.body, {
      attributes: true,
      attributeFilter: ["class", "style", "data-theme", "data-mode"],
    });
  }

  let observedSize = "";
  const resizeObserver = new ResizeObserver(() => {
    if (destroyed) return;
    const size = `${trigger.offsetWidth}x${trigger.offsetHeight}`;
    if (size === observedSize) return;
    observedSize = size;
    if (config.overlay) {
      scheduleRelayout();
      return;
    }
    if (phase === "opening" || phase === "closing") finishAll();
    if (phase !== "open") return;
    measure();
    hideMenu(false);
    requestNativePaint();
  });
  resizeObserver.observe(trigger);

  syncStatic();
  renderItems();
  syncScheme();

  return {
    setOptions(next) {
      if (destroyed) return;
      if (next.onChange !== undefined) onChange = next.onChange ?? null;
      if (next.onOpenChange !== undefined) onOpenChange = next.onOpenChange ?? null;
      if (next.onOpenComplete !== undefined) onOpenComplete = next.onOpenComplete ?? null;
      const picked = pickConfig(next);
      const changedKeys = (Object.keys(picked) as (keyof Config)[]).filter(
        (key) => config[key] !== picked[key],
      );
      const nextItems = Array.isArray(next.items) ? next.items : null;
      const nextKey = nextItems ? keyOf(nextItems) : itemsKey;
      const itemsChanged = nextKey !== itemsKey;
      const valueChanged =
        next.value !== undefined && next.value !== controlledValue;
      if (!changedKeys.length && !itemsChanged && !valueChanged) return;
      Object.assign(config, picked);

      if (itemsChanged && nextItems) {
        items = nextItems;
        itemsKey = nextKey;
        if (phase === "opening" || phase === "closing") finishAll();
        renderItems();
        if (phase === "open") {
          const idx = indexOf(selected);
          setHighlight(idx >= 0 && !items[idx].disabled ? idx : -1, false);
          measure();
          hideMenu(false);
          requestNativePaint();
        }
      } else if (
        changedKeys.some((key) => key === "swatches" || key === "placeholder")
      ) {
        renderItems();
      } else if (changedKeys.includes("color")) {
        paintSwatches();
      }
      if (changedKeys.some((key) => key === "label" || key === "ariaLabel" || key === "disabled" || key === "name")) {
        syncStatic();
        if (config.disabled && phase !== "closed") closeMenu();
      }
      if (valueChanged) {
        controlledValue = next.value;
        const target = next.value ?? null;
        if (target !== selected) {
          const oldInk = particlesOn() && phase === "closed" ? inkOf(currentEl) : null;
          selected = target;
          syncSelection();
          if (oldInk) morphTo(oldInk);
          else if (phase === "open") requestNativePaint();
        }
      }
    },
    open: openMenu,
    close: () => closeMenu(),
    relayout,
    setFocusRect(rect) {
      focusRect = rect && rect.w > 0 && rect.h > 0
        ? { x: rect.x, y: rect.y, w: rect.w, h: rect.h }
        : null;
      if (surfaceOnly && phase === "opening") relayout();
      else if (surfaceOnly && phase === "open") measure();
    },
    pulse() {
      if (destroyed || config.disabled || !surfaceOnly || !focusRect) return;
      if (!focusRect || focusRect.w < 1 || focusRect.h < 1) return;
      if (effectsDisabled() || !particlesOn()) return;
      cancelClosePending();
      if (phase === "opening" || phase === "closing") finishAll();
      const index = indexOf(selected);
      setHighlight(index >= 0 && !items[index].disabled ? index : enabledFrom(0, 1), false);
      setOpenAttr(true);
      popup.style.pointerEvents = "";
      output.style.display = "block";
      host.style.display = "block";
      hideMenu(true);
      measure();
      if (!focusGridBounds()) {
        phase = "open";
        output.style.display = "none";
        rendererClear();
        return;
      }
      buildGrid();
      panelReady = false;
      phase = "opening";
      openedWithParticles = true;
      openCompletePending = false;
      uploadGlyphs();
      shadeAll(accentFor(index >= 0 ? index : 0));
      const t = performance.now() / 1000;
      openStartT = t;
      beginOpen(t);
      step(t);
      kick();
    },
    focus: () => trigger.focus(),
    destroy() {
      destroyed = true;
      cancelClosePending();
      if (raf) cancelAnimationFrame(raf);
      if (relayoutFrame) cancelAnimationFrame(relayoutFrame);
      window.clearTimeout(typeTimer);
      trigger.removeEventListener("click", onTriggerClick);
      trigger.removeEventListener("keydown", onKeyDown);
      trigger.removeEventListener("pointerenter", prewarm);
      trigger.removeEventListener("focus", prewarm);
      popup.removeEventListener("pointermove", onPopupPointerMove);
      popup.removeEventListener("click", onPopupClick);
      box.removeEventListener("mousedown", onPopupMouseDown);
      container.removeEventListener("focusout", onFocusOut);
      document.removeEventListener("pointerdown", onDocumentPointerDown, true);
      document.removeEventListener("keydown", onDocumentKeyDown);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("resize", onWindowResize);
      document.removeEventListener("scroll", onDocumentScroll, true);
      window.visualViewport?.removeEventListener("resize", onViewportChange);
      window.visualViewport?.removeEventListener("scroll", onViewportChange);
      window.removeEventListener("orientationchange", onViewportChange);
      screenOrientation?.removeEventListener?.("change", onViewportChange);
      motionQuery.removeEventListener("change", onMotionChange);
      schemeQuery.removeEventListener("change", syncScheme);
      themeObserver.disconnect();
      resizeObserver.disconnect();
      if (host instanceof HTMLCanvasElement) (host as PaintableCanvas).onpaint = null;
      rendererDestroy();
      container.remove();
    },
  };
}
