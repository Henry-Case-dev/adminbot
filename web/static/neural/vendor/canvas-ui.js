(() => {
  // web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts
  var canvasDimensionLimits = /* @__PURE__ */ new WeakMap();
  function getCanvasPixelRatio(element, context) {
    const scale = window.visualViewport?.scale || 1;
    const requested = Math.min(window.devicePixelRatio || 1, 2) * scale;
    const width = Math.max(element.clientWidth, 1);
    const height = Math.max(element.clientHeight, 1);
    let maxDimension = 8192;
    if (context) {
      let limit = canvasDimensionLimits.get(context);
      if (limit === void 0) {
        limit = Math.min(
          maxDimension,
          context.getParameter(context.MAX_TEXTURE_SIZE),
          context.getParameter(context.MAX_RENDERBUFFER_SIZE)
        );
        canvasDimensionLimits.set(context, limit);
      }
      maxDimension = limit;
    }
    return Math.min(
      requested,
      maxDimension / Math.max(width, height),
      Math.sqrt(16777216 / (width * height))
    );
  }
  function createCanvasResizeObserver(onResize) {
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
      observe(element, options) {
        observer.observe(element, options);
      },
      unobserve(element) {
        observer.unobserve(element);
      },
      disconnect() {
        disconnected = true;
        observer.disconnect();
        cancelAnimationFrame(frame);
        window.removeEventListener("resize", schedule);
        viewport?.removeEventListener("resize", schedule);
      }
    };
  }
  function isHtmlInCanvasBlocked() {
    if (typeof navigator === "undefined") return false;
    const platform = navigator.userAgentData?.platform;
    return platform === "Android" || /Android/i.test(navigator.userAgent);
  }
  function prepareHtmlInCanvas(source, content) {
    if ("content" in source) {
      source.setAttribute("content", "drawable");
      content.setAttribute("drawable", "");
    } else {
      source.setAttribute("layoutsubtree", "");
    }
  }
  var captureBackdrops = /* @__PURE__ */ new WeakMap();
  function captureBackdrop(source) {
    const now = performance.now();
    const cached = captureBackdrops.get(source);
    if (cached && now - cached.at < 500) return cached.layers;
    const layers = [];
    for (let node = source; node; node = node.parentElement) {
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
  function drawHtmlInCanvas(source, context, content, fillBackdrop = false) {
    if (fillBackdrop) {
      for (const color of captureBackdrop(source)) {
        context.fillStyle = color;
        context.fillRect(0, 0, source.width, source.height);
      }
    }
    const transform = context.drawElementImage(content, 0, 0);
    const canvas = source;
    if (transform && typeof canvas.updateElementGeometry === "function") {
      canvas.updateElementGeometry(content, { canvasTransform: transform });
    }
  }
  function resolveOptions(defaults, options) {
    const resolved = {};
    for (const key of Object.keys(options)) {
      const value = options[key];
      resolved[key] = value === void 0 ? defaults[key] : value;
    }
    return resolved;
  }
  var DEFAULTS = {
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
    lagLimit: 400
  };
  var HASH = `
float hash (vec2 p) {
  return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}`;
  var QUAD_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec2 aPos;
out vec2 vUv;
void main () {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`;
  var BASE_FRAG = `#version 300 es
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
  var POINT_VERT = `#version 300 es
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
  var POINT_FRAG = `#version 300 es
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
  function createParticleScroll(elements, options = {}) {
    const config = { ...DEFAULTS, ...resolveOptions(DEFAULTS, options) };
    const { source, content, output } = elements;
    const metrics = () => {
      if (typeof elements.metrics === "function") {
        const m = elements.metrics();
        return {
          scrollTop: Number(m.scrollTop) || 0,
          scrollHeight: Math.max(1, Number(m.scrollHeight) || 1),
          clientHeight: Math.max(1, Number(m.clientHeight) || 1)
        };
      }
      return {
        scrollTop: content.scrollTop,
        scrollHeight: Math.max(1, content.scrollHeight),
        clientHeight: Math.max(1, content.clientHeight)
      };
    };
    const sourceCtx = source.getContext("2d");
    const paintable = source;
    const nativeHtml = Boolean(
      !isHtmlInCanvasBlocked() && source.contains(content) && sourceCtx && typeof sourceCtx.drawElementImage === "function" && typeof paintable.requestPaint === "function"
    );
    const rasterMode = !nativeHtml && Boolean(elements.raster);
    const htmlInCanvas = nativeHtml || rasterMode;
    if (!htmlInCanvas) return null;
    const gl = output.getContext("webgl2", {
      alpha: true,
      depth: false,
      stencil: false,
      antialias: false,
      premultipliedAlpha: false
    });
    if (!gl || gl.isContextLost()) return null;
    if (nativeHtml) prepareHtmlInCanvas(source, content);
    let contentDirty = false;
    let wake = () => {
    };
    if (nativeHtml) {
      paintable.onpaint = () => {
        try {
          sourceCtx.reset();
          drawHtmlInCanvas(source, sourceCtx, content);
          contentDirty = true;
          wake();
        } catch {
        }
      };
    }
    function compile(type, text) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        console.error(
          "ParticleScroll shader error:",
          gl.getShaderInfoLog(shader)
        );
      }
      return shader;
    }
    function link(vertText, fragText) {
      const vert = compile(gl.VERTEX_SHADER, vertText);
      const frag = compile(gl.FRAGMENT_SHADER, fragText);
      const program = gl.createProgram();
      gl.attachShader(program, vert);
      gl.attachShader(program, frag);
      gl.linkProgram(program);
      const uniforms = {};
      const count = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < count; i++) {
        const info = gl.getActiveUniform(program, i);
        uniforms[info.name] = gl.getUniformLocation(program, info.name);
      }
      return { program, vert, frag, uniforms };
    }
    const base = link(QUAD_VERT, BASE_FRAG);
    const points = link(POINT_VERT, POINT_FRAG);
    const quadVao = gl.createVertexArray();
    gl.bindVertexArray(quadVao);
    const quad = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
      gl.STATIC_DRAW
    );
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    const pointVao = gl.createVertexArray();
    const contentTexture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, contentTexture);
    gl.texParameteri(
      gl.TEXTURE_2D,
      gl.TEXTURE_MIN_FILTER,
      gl.LINEAR_MIPMAP_LINEAR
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
      new Uint8Array([0, 0, 0, 0])
    );
    gl.generateMipmap(gl.TEXTURE_2D);
    let contentMaxX = 1;
    const rowTex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, rowTex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    let rowProgress = new Float32Array(0);
    let rowWindow = new Float32Array(0);
    let rowWinProgress = new Float32Array(0);
    let rowWinStart = 0;
    let rowWinDensity = 0;
    let rowsAnimating = false;
    let rowsAssembled = false;
    let bg = [0, 0, 0];
    const bgProbe = document.createElement("canvas");
    bgProbe.width = bgProbe.height = 1;
    const bgCtx = bgProbe.getContext("2d", { willReadFrequently: true });
    function syncBgColor() {
      if (!bgCtx) return;
      let el = content;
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
    function fallbackPreparedFrame() {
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
        scrollTop: m.scrollTop
      };
    }
    function prepareFrame() {
      let prepared = null;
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
      if (!isFinite(prepared.surfaceWidth) || prepared.surfaceWidth <= 0 || !isFinite(prepared.surfaceHeight) || prepared.surfaceHeight <= 0 || !isFinite(prepared.dpr) || prepared.dpr <= 0 || !isFinite(prepared.top)) {
        return null;
      }
      return prepared;
    }
    function syncCanvasSize(prepared) {
      const frame2 = prepared || fallbackPreparedFrame();
      const dpr = Math.max(0.1, Number(frame2.dpr) || 1);
      const width = Math.max(1, Math.round(frame2.surfaceWidth * dpr));
      const height = Math.max(1, Math.round(frame2.surfaceHeight * dpr));
      if (output.width !== width || output.height !== height) {
        output.width = width;
        output.height = height;
      }
      contentMaxX = Math.min(
        1,
        Math.max(0.05, Number(frame2.maxX) || 1)
      );
      if (nativeHtml) {
        const sourceWidth = Math.max(1, Math.round(source.clientWidth * dpr));
        const sourceHeight = Math.max(1, Math.round(source.clientHeight * dpr));
        if (source.width !== sourceWidth || source.height !== sourceHeight) {
          source.width = sourceWidth;
          source.height = sourceHeight;
        }
        paintable.requestPaint();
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
    function uploadContent() {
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
          source
        );
        gl.generateMipmap(gl.TEXTURE_2D);
        contentDirty = false;
        return true;
      } catch {
        contentDirty = true;
        return false;
      }
    }
    function rowTargetFor(docRowY, prepared) {
      if (typeof elements.rowTarget === "function") {
        try {
          return Math.min(
            Math.max(Number(elements.rowTarget(docRowY, prepared)) || 0, 0),
            1
          );
        } catch {
          return 1;
        }
      }
      if (reducedMotion || !introDone) return 1;
      const m = prepared ? {
        scrollTop: Number(prepared.scrollTop ?? prepared.top) || 0,
        scrollHeight: Math.max(1, Number(prepared.scrollHeight) || 1),
        clientHeight: Math.max(1, Number(prepared.clientHeight) || 1)
      } : metrics();
      const h = Math.max(Number(prepared?.height) || output.clientHeight, 1);
      const band = Math.max(config.band, 1);
      const max = m.scrollHeight - m.clientHeight;
      let line = Math.min(Math.max(config.point, 0), 1) * h;
      if (max <= 1) {
        line = h + band;
      } else {
        const endP = Math.min(
          Math.max((scrollSmooth - (max - h * 0.5)) / (h * 0.5), 0),
          1
        );
        line += (h + band - line) * endP * endP;
      }
      const vy = docRowY - scrollSmooth;
      return Math.min(Math.max((line + band - vy) / band, 0), 1);
    }
    function updateRows(dt, density, winStart, winLen, scrollDelta, prepared) {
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
        let minP2 = 1;
        const settle2 = Math.max(config.settle, 0.05);
        for (let i = 0; i < docRows; i++) {
          const target = rowTargetFor((i + 0.5) * density, prepared);
          let p = rowProgress[i];
          const inWin = i >= winStart - 4 && i < winStart + winLen + 4;
          if (p !== target) {
            if (reducedMotion || !inWin) {
              p = target;
            } else {
              if (p < target) p = Math.min(p + dt / settle2, target);
              else p = Math.max(p - dt / (settle2 * 0.6), target);
              if (p !== target) rowsAnimating = true;
            }
            rowProgress[i] = p;
          }
          if (inWin && p < minP2) minP2 = p;
        }
        rowsAssembled = minP2 >= 0.9995;
        rowWindow.fill(1);
        const from = Math.min(Math.max(winStart, 0), docRows);
        const to = Math.min(winStart + winLen, docRows);
        if (to > from)
          rowWindow.set(rowProgress.subarray(from, to), from - winStart);
        gl.bindTexture(gl.TEXTURE_2D, rowTex);
        gl.texImage2D(
          gl.TEXTURE_2D,
          0,
          gl.R32F,
          winLen,
          1,
          0,
          gl.RED,
          gl.FLOAT,
          rowWindow
        );
        return;
      }
      const densityChanged = Math.abs(rowWinDensity - density) > 1e-4;
      if (densityChanged || rowWinStart !== winStart || rowWinProgress.length !== winLen) {
        const next = new Float32Array(winLen);
        next.fill(-1);
        if (!densityChanged && rowWinProgress.length > 0) {
          const fromAbs = Math.max(winStart, rowWinStart);
          const toAbs = Math.min(
            winStart + winLen,
            rowWinStart + rowWinProgress.length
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
      const downTime = Math.max(0.02, activeSettle * 0.6 / catchScale);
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
      gl.bindTexture(gl.TEXTURE_2D, rowTex);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.R32F,
        winLen,
        1,
        0,
        gl.RED,
        gl.FLOAT,
        rowWindow
      );
    }
    function confirmFrame(frameId, ok, rows, reason) {
      if (typeof elements.onFrameConfirmed !== "function") return;
      try {
        elements.onFrameConfirmed(frameId, {
          ok,
          rowsAssembled: rows,
          reason
        });
      } catch {
      }
    }
    function render(dt, scrollDelta, prepared) {
      if (!prepared) return false;
      syncCanvasSize(prepared);
      if (!gl || gl.isContextLost()) {
        confirmFrame(
          prepared.id ?? null,
          false,
          false,
          "context"
        );
        return false;
      }
      if (!uploadContent()) {
        confirmFrame(
          prepared.id ?? null,
          false,
          false,
          "upload"
        );
        return false;
      }
      const w = Math.max(1, Number(prepared.surfaceWidth) || 1);
      const h = Math.max(1, Number(prepared.surfaceHeight) || 1);
      const dpr = Math.max(0.1, Number(prepared.dpr) || output.width / w);
      const density = Math.max(
        Math.max(config.density, 1),
        Math.sqrt(w * h / 8e5)
      );
      const docTop = Number(prepared.surfaceDocTop) || 0;
      const gridX = Math.ceil(w / density);
      const explicitRowTarget = typeof elements.rowTarget === "function";
      let winStart;
      let winLen;
      if (explicitRowTarget) {
        const baseStart = Math.floor(docTop / density);
        const marginRows = Math.max(
          4,
          Math.ceil((Math.max(0, config.lagLimit) + 12) / density) + 2
        );
        winStart = Math.max(0, baseStart - marginRows);
        winLen = Math.ceil(h / density) + (baseStart - winStart) + marginRows + 2;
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
      gl.uniform1f(base.uniforms.uCover, nativeHtml || elements.coverAlpha ? 1 : 0);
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
        gl.ONE_MINUS_SRC_ALPHA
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
        Math.min(Math.max(config.gravity, -1), 1)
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
          content && typeof content.closest === "function" && content.closest('[data-quality="off"], [data-reduced="1"]')
        );
      } catch {
        return false;
      }
    }
    function frame(now) {
      if (destroyed) return;
      if (!visible || effectsDisabled()) {
        running = false;
        return;
      }
      const delta = Math.min((now - lastTime) / 1e3, 1 / 30);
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
      const k = reducedMotion || tau <= 0 ? 1 : 1 - Math.exp(-delta / Math.max(tau, 1e-4));
      scrollSmooth += (scrollTop - scrollSmooth) * k;
      if (Math.abs(scrollTop - scrollSmooth) < 0.5) scrollSmooth = scrollTop;
      const rendered = render(delta, scrollDelta, prepared);
      if (!rendered) {
        running = false;
        return;
      }
      if (!contentDirty && scrollSmooth === scrollTop && !rowsAnimating && rowsAssembled && introDone && lag === 0) {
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
      if (nativeHtml) paintable.requestPaint();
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
    intersection.observe(content);
    return {
      setOptions(next) {
        next = resolveOptions(DEFAULTS, next);
        if (!Object.entries(next).some(
          ([key, value]) => config[key] !== value
        ))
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
        gl.deleteTexture(contentTexture);
        gl.deleteTexture(rowTex);
        gl.deleteProgram(base.program);
        gl.deleteProgram(points.program);
        gl.deleteShader(base.vert);
        gl.deleteShader(base.frag);
        gl.deleteShader(points.vert);
        gl.deleteShader(points.frag);
        gl.deleteBuffer(quad);
        gl.deleteVertexArray(quadVao);
        gl.deleteVertexArray(pointVao);
        try {
          const lose = gl.getExtension("WEBGL_lose_context");
          if (lose) lose.loseContext();
        } catch {
        }
        if (nativeHtml) paintable.onpaint = null;
      }
    };
  }

  // web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts
  var canvasDimensionLimits2 = /* @__PURE__ */ new WeakMap();
  function getCanvasPixelRatio2(element, context) {
    const scale = window.visualViewport?.scale || 1;
    const requested = Math.min(window.devicePixelRatio || 1, 2) * scale;
    const width = Math.max(element.clientWidth, 1);
    const height = Math.max(element.clientHeight, 1);
    let maxDimension = 8192;
    if (context) {
      let limit = canvasDimensionLimits2.get(context);
      if (limit === void 0) {
        limit = Math.min(
          maxDimension,
          context.getParameter(context.MAX_TEXTURE_SIZE),
          context.getParameter(context.MAX_RENDERBUFFER_SIZE)
        );
        canvasDimensionLimits2.set(context, limit);
      }
      maxDimension = limit;
    }
    return Math.min(
      requested,
      maxDimension / Math.max(width, height),
      Math.sqrt(16777216 / (width * height))
    );
  }
  function isHtmlInCanvasBlocked2() {
    if (typeof navigator === "undefined") return false;
    const platform = navigator.userAgentData?.platform;
    return platform === "Android" || /Android/i.test(navigator.userAgent);
  }
  function prepareHtmlInCanvas2(source, content) {
    if ("content" in source) {
      source.setAttribute("content", "drawable");
      content.setAttribute("drawable", "");
    } else {
      source.setAttribute("layoutsubtree", "");
    }
  }
  var captureBackdrops2 = /* @__PURE__ */ new WeakMap();
  function captureBackdrop2(source) {
    const now = performance.now();
    const cached = captureBackdrops2.get(source);
    if (cached && now - cached.at < 500) return cached.layers;
    const layers = [];
    for (let node = source; node; node = node.parentElement) {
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
    captureBackdrops2.set(source, { at: now, layers });
    return layers;
  }
  function drawHtmlInCanvas2(source, context, content, fillBackdrop = false) {
    if (fillBackdrop) {
      for (const color of captureBackdrop2(source)) {
        context.fillStyle = color;
        context.fillRect(0, 0, source.width, source.height);
      }
    }
    const transform = context.drawElementImage(content, 0, 0);
    const canvas = source;
    if (transform && typeof canvas.updateElementGeometry === "function") {
      canvas.updateElementGeometry(content, { canvasTransform: transform });
    }
  }
  function resolveOptions2(defaults, options) {
    const resolved = {};
    for (const key of Object.keys(options)) {
      const value = options[key];
      resolved[key] = value === void 0 ? defaults[key] : value;
    }
    return resolved;
  }
  var DEFAULTS2 = {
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
    ariaLabel: ""
  };
  var PAD = 40;
  var STRIDE = 12;
  var LAND = 0.12;
  var MAX_CELLS = 16e3;
  var MAX_TEXT = 6e3;
  var CHECK_PATH = "M3.5 8.5 6.5 11.5 12.5 4.5";
  var CHEVRON_PATH = "M4 6 8 10 12 6";
  var STYLE_ID = "cui-particle-select-style";
  var GLYPHS = ".:-=+*#%@";
  var DITHER_SPLAT = 2.5;
  var DITHER_INK = 0.04;
  var SVG_NS = "http://www.w3.org/2000/svg";
  var EASE = "cubic-bezier(.23,1,.32,1)";
  var CSS = `.cui-ps{--cui-ps-bg:#fff;--cui-ps-fg:#171717;--cui-ps-muted:#737373;--cui-ps-border:rgb(0 0 0/.1);--cui-ps-hover:rgb(0 0 0/.045);--cui-ps-ring:#a3a3a3;--cui-ps-shadow:0 1px 2px rgb(0 0 0/.04),0 14px 36px -12px rgb(0 0 0/.16);position:relative;display:block;max-width:100%;min-width:0;font-family:inherit;font-size:var(--ps-font-size,14px);line-height:20px;color:var(--ps-fg,var(--cui-ps-fg));-webkit-tap-highlight-color:transparent}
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
  var PANEL_VS = `#version 300 es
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
  var BAYER8_GLSL = `
float bayer8(vec2 p) {
  ivec2 q = ivec2(mod(p, 8.0));
  int s = q.x ^ q.y;
  int v = ((s & 1) << 5) | ((q.y & 1) << 4) | ((s & 2) << 2) | ((q.y & 2) << 1) | ((s & 4) >> 1) | ((q.y & 4) >> 2);
  return (float(v) + 0.5) / 64.0;
}`;
  var PANEL_FS = `#version 300 es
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
  var PARTICLE_VS = `#version 300 es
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
  var PARTICLE_FS = `#version 300 es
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
  var DENSITY_VS = `#version 300 es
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
  var DENSITY_FS = `#version 300 es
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
  var COMPOSITE_FS = `#version 300 es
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
  var MAX_CONTEXTS = 6;
  var contextPool = [];
  function touchPooledContext(entry) {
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
  function dropPooledContext(entry) {
    const index = contextPool.indexOf(entry);
    if (index >= 0) contextPool.splice(index, 1);
  }
  var instanceSeed = 0;
  function createRandom(seed) {
    let a = seed >>> 0;
    return () => {
      a = a + 1831565813 >>> 0;
      let t = a;
      t = Math.imul(t ^ t >>> 15, t | 1);
      t ^= t + Math.imul(t ^ t >>> 7, t | 61);
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  var probeCtx = null;
  var colorCache = /* @__PURE__ */ new Map();
  function parseColor(input) {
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
    const rgb = [d[0] / 255, d[1] / 255, d[2] / 255];
    if (colorCache.size > 256) colorCache.clear();
    colorCache.set(input, rgb);
    return rgb;
  }
  function colorAlpha(input) {
    if (!input || input === "transparent") return 0;
    const slash = /\/\s*([\d.]+)(%?)\s*\)$/.exec(input);
    if (slash) return Number(slash[1]) / (slash[2] ? 100 : 1);
    const rgba = /^rgba\(([^)]+)\)$/.exec(input);
    if (rgba) return Number(rgba[1].split(",")[3] ?? 1);
    return 1;
  }
  function luminance(c) {
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function legible(c, dark) {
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
  function rgbString(c) {
    return `rgb(${Math.round(c[0] * 255)} ${Math.round(c[1] * 255)} ${Math.round(c[2] * 255)})`;
  }
  var clamp01 = (v) => v < 0 ? 0 : v > 1 ? 1 : v;
  var smooth = (a, b, v) => {
    const t = clamp01((v - a) / (b - a));
    return t * t * (3 - 2 * t);
  };
  var easeOut = (s) => 1 - (1 - s) * (1 - s) * (1 - s);
  var hash01 = (n) => {
    const x = Math.sin(n) * 43758.5453;
    return x - Math.floor(x);
  };
  var easeInOut = (s) => s < 0.5 ? 4 * s * s * s : 1 - Math.pow(-2 * s + 2, 3) / 2;
  function bezier(a, b, c, d, t) {
    const u = 1 - t;
    return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d;
  }
  function parseShadows(value) {
    if (!value || value === "none") return [];
    const layers = [];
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
    const shadows = [];
    for (const layer of layers) {
      const tokens = layer.match(/[a-z-]+\([^)]*\)|#[0-9a-f]+|-?[\d.]+(?:px)?|[a-z]+/gi) ?? [];
      let color = "rgba(0, 0, 0, 0)";
      let inset = false;
      const lengths = [];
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
        inset
      });
    }
    return shadows;
  }
  function roundRect(ctx, x, y, w, h, r) {
    const radius = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.moveTo(x + radius, y);
    ctx.arcTo(x + w, y, x + w, y + h, radius);
    ctx.arcTo(x + w, y + h, x, y + h, radius);
    ctx.arcTo(x, y + h, x, y, radius);
    ctx.arcTo(x, y, x + w, y, radius);
    ctx.closePath();
  }
  function fontOf(style) {
    return `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
  }
  function svgIcon(path, className, strokeWidth) {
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
  function injectStyles(root) {
    const node = root.getRootNode();
    const scope = typeof ShadowRoot !== "undefined" && node instanceof ShadowRoot ? node : document;
    if (scope.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = CSS;
    if (scope === document) document.head.append(style);
    else scope.prepend(style);
  }
  function supportsHtmlInCanvas() {
    if (typeof document === "undefined" || isHtmlInCanvasBlocked2()) return false;
    const probe = document.createElement("canvas");
    const ctx = probe.getContext("2d");
    return Boolean(
      ctx && typeof ctx.drawElementImage === "function" && typeof probe.requestPaint === "function"
    );
  }
  function createParticleSelect(elements, options = {}) {
    const { root } = elements;
    if (!root || typeof document === "undefined") return null;
    injectStyles(root);
    const config = { ...DEFAULTS2, ...pickConfig(options) };
    let items = Array.isArray(options.items) ? options.items : [];
    let itemsKey = keyOf(items);
    let controlledValue = options.value;
    let selected = options.value !== void 0 ? options.value : options.defaultValue ?? null;
    let onChange = options.onChange ?? null;
    let onOpenChange = options.onOpenChange ?? null;
    let onOpenComplete = options.onOpenComplete ?? null;
    const uid = `cui-ps-${++instanceSeed}`;
    const random = createRandom(2654435769 ^ instanceSeed * 2246822507);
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
    const surfaceOnly = Boolean(config.overlay && config.passive);
    const htmlInCanvasAvailable = supportsHtmlInCanvas();
    let native = htmlInCanvasAvailable && !surfaceOnly;
    let host = native ? document.createElement("canvas") : document.createElement("div");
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
    let sourceCtx = null;
    if (native) {
      sourceCtx = host.getContext("2d");
      if (!sourceCtx || typeof sourceCtx.drawElementImage !== "function") {
        native = false;
      } else {
        prepareHtmlInCanvas2(host, box);
      }
    }
    if (!native && host instanceof HTMLCanvasElement) swapToDivHost();
    let gl = null;
    let glFailed = false;
    let panelProgram = null;
    let particleProgram = null;
    let densityProgram = null;
    let compositeProgram = null;
    let panelUniforms = {};
    let particleUniforms = {};
    let densityUniforms = {};
    let compositeUniforms = {};
    let densityTexture = null;
    let densityFbo = null;
    let densitySize = [0, 0];
    let quadVao = null;
    let particleVao = null;
    let quadBuffer = null;
    let cornerBuffer = null;
    let instanceBuffer = null;
    let instanceCapacity = 0;
    let panelTexture = null;
    let maskTexture = null;
    let glyphTexture = null;
    let maskSize = [0, 0];
    let glReady = false;
    let shaders = [];
    function compile(type, text) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        console.error("ParticleSelect shader error:", gl.getShaderInfoLog(shader));
      }
      shaders.push(shader);
      return shader;
    }
    function link(vs, fs) {
      const program = gl.createProgram();
      gl.attachShader(program, compile(gl.VERTEX_SHADER, vs));
      gl.attachShader(program, compile(gl.FRAGMENT_SHADER, fs));
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
        console.error("ParticleSelect link error:", gl.getProgramInfoLog(program));
        return null;
      }
      return program;
    }
    function uniformsOf(program) {
      const found = {};
      const count2 = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < count2; i++) {
        const info = gl.getActiveUniform(program, i);
        if (info) found[info.name] = gl.getUniformLocation(program, info.name);
      }
      return found;
    }
    function makeTexture(filter) {
      const texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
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
        gl.STATIC_DRAW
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
    function sizeDensity(frame) {
      const g = gl;
      const dot = Math.max(1, frame.ditherPx);
      const width = Math.max(1, Math.ceil(output.width / dot));
      const height = Math.max(1, Math.ceil(output.height / dot));
      if (densitySize[0] !== width || densitySize[1] !== height) {
        g.bindTexture(g.TEXTURE_2D, densityTexture);
        g.texImage2D(g.TEXTURE_2D, 0, g.RGBA8, width, height, 0, g.RGBA, g.UNSIGNED_BYTE, null);
        densitySize = [width, height];
      }
      return [
        width * dot * frame.width / Math.max(1, output.width),
        height * dot * frame.height / Math.max(1, output.height)
      ];
    }
    function rendererResize(width, height) {
      if (output.width !== width || output.height !== height) {
        output.width = width;
        output.height = height;
      }
    }
    function rendererUploadPanel(image) {
      if (!glReady) return;
      gl.bindTexture(gl.TEXTURE_2D, panelTexture);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    }
    function rendererUploadGlyphs(image) {
      if (!glReady) return;
      gl.bindTexture(gl.TEXTURE_2D, glyphTexture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    }
    function rendererUploadMask(data, cols2, rows2) {
      if (!glReady) return;
      gl.bindTexture(gl.TEXTURE_2D, maskTexture);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      if (maskSize[0] !== cols2 || maskSize[1] !== rows2) {
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, cols2, rows2, 0, gl.RED, gl.UNSIGNED_BYTE, data);
        maskSize = [cols2, rows2];
      } else {
        gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, cols2, rows2, gl.RED, gl.UNSIGNED_BYTE, data);
      }
    }
    function rendererDraw(frame, data, count2) {
      if (!glReady) return;
      const g = gl;
      const dither = frame.mode === 1 && count2 > 0;
      if (count2 > 0) {
        g.bindBuffer(g.ARRAY_BUFFER, instanceBuffer);
        if (data.length > instanceCapacity) {
          instanceCapacity = data.length;
          g.bufferData(g.ARRAY_BUFFER, instanceCapacity * 4, g.DYNAMIC_DRAW);
        }
        g.bufferSubData(g.ARRAY_BUFFER, 0, data, 0, count2 * STRIDE);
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
        g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, count2);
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
          output.height / Math.max(1, frame.height)
        );
        g.uniform4f(compositeUniforms.uTrigger, ...frame.trigger);
        g.uniform1f(compositeUniforms.uRadius, frame.radius);
        g.uniform1f(compositeUniforms.uDitherPx, frame.ditherPx);
        g.uniform1f(compositeUniforms.uCanvasH, output.height);
        g.uniform3f(compositeUniforms.uInk, ...frame.ink);
        g.drawArrays(g.TRIANGLE_STRIP, 0, 4);
      }
      if (count2 > 0) {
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
        g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, count2);
      }
      g.bindVertexArray(null);
    }
    function rendererClear() {
      if (!glReady) return;
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, output.width, output.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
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
    const pooled = {
      busy: () => raf !== 0 || phase === "opening" || phase === "closing" || morphActive,
      release: releaseContext
    };
    function acquireContext() {
      if (glReady && gl && !gl.isContextLost()) {
        touchPooledContext(pooled);
        return true;
      }
      if (glFailed || destroyed) return false;
      if (gl) {
        output.removeEventListener("webglcontextlost", onContextLost);
        const fresh = output.cloneNode(false);
        output.replaceWith(fresh);
        output = fresh;
        gl = null;
      }
      gl = output.getContext("webgl2", {
        alpha: true,
        premultipliedAlpha: true,
        antialias: false,
        depth: false,
        stencil: false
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
      return gl ? getCanvasPixelRatio2(output, gl) : Math.min(window.devicePixelRatio || 1, 2);
    }
    function onContextLost(event) {
      event.preventDefault();
      glReady = false;
      finishAll();
    }
    let phase = "closed";
    let side = 1;
    let highlighted = -1;
    let optionEls = [];
    let destroyed = false;
    let raf = 0;
    let handoffPending = false;
    let handoffQueued = false;
    let handoffCopy = null;
    let closePending = null;
    let closeTimer = 0;
    let panelReady = false;
    let openedWithParticles = false;
    let replica = null;
    let openStartT = 0;
    let openCompletePending = false;
    let tw = 0;
    let th = 0;
    let triggerRadius = 10;
    let pw = 0;
    let ph = 0;
    let focusRect = null;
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
    let newInk = new Float32Array(0);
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
    function pickConfig(next) {
      const resolved = resolveOptions2(DEFAULTS2, next);
      const picked = {};
      for (const key of Object.keys(DEFAULTS2)) {
        if (key in resolved) {
          picked[key] = resolved[key];
        }
      }
      return picked;
    }
    function keyOf(list) {
      return list.map(
        (item) => `${item.value}${item.label}${item.color ?? ""}${item.disabled ? 1 : 0}${item.group ?? ""}`
      ).join("");
    }
    function indexOf(value) {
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
          container.closest?.('[data-quality="off"], [data-reduced="1"]') || root.closest?.('[data-quality="off"], [data-reduced="1"]') || document.querySelector?.('.app-shell[data-quality="off"], .app-shell[data-reduced="1"]')
        );
      } catch {
        return false;
      }
    }
    function particlesOn() {
      return !effectsDisabled() && rendererReady();
    }
    function relRect(el) {
      const r = el.getBoundingClientRect();
      const c = container.getBoundingClientRect();
      return { x: r.left - c.left, y: r.top - c.top, w: r.width, h: r.height };
    }
    function fgColor() {
      return parseColor(getComputedStyle(container).color);
    }
    function accentFor(index) {
      const raw = (index >= 0 ? items[index]?.color : "") || config.color;
      return legible(raw ? parseColor(raw) : fgColor(), dark);
    }
    function detectScheme() {
      let el = root.parentElement ?? root;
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
      let currentGroup = null;
      let groupEl = popup;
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
      const swatches = popup.querySelectorAll(".cui-ps-swatch");
      swatches.forEach((swatch, i) => {
        swatch.style.background = rgbString(accentFor(i));
      });
    }
    function syncSelection() {
      const index = indexOf(selected);
      const options2 = optionEls;
      for (let i = 0; i < options2.length; i++) {
        options2[i].setAttribute("aria-selected", i === index ? "true" : "false");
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
    function setHighlight(index, scroll = true) {
      if (highlighted === index) return;
      const options2 = optionEls;
      if (highlighted >= 0 && options2[highlighted]) {
        options2[highlighted].removeAttribute("data-highlighted");
      }
      highlighted = index;
      if (index >= 0 && options2[index]) {
        const el = options2[index];
        el.setAttribute("data-highlighted", "");
        trigger.setAttribute("aria-activedescendant", el.id);
        if (scroll && phase === "open" && !config.passive) el.scrollIntoView({ block: "nearest" });
      } else {
        trigger.removeAttribute("aria-activedescendant");
      }
    }
    function enabledFrom(start, step2) {
      const n = items.length;
      for (let k = 0; k < n; k++) {
        const i = start + step2 * k;
        if (i < 0 || i >= n) break;
        if (!items[i].disabled) return i;
      }
      return -1;
    }
    function clipBounds() {
      const bounds = {
        left: 0,
        top: 0,
        right: window.innerWidth || 0,
        bottom: window.innerHeight || 0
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
      let popupLeft;
      let popupTop;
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
        valueRect = fg ? { x: fg.x, y: fg.y, w: fg.w, h: fg.h } : { x: 0, y: 0, w: pw, h: ph };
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
        const maxHeightCap = Number.isFinite(cssMaxHeight) && cssMaxHeight > 0 ? cssMaxHeight : 320;
        const natural = popup.getBoundingClientRect();
        const naturalWidth = Math.ceil(natural.width);
        const anchorLeft = Math.min(Math.max(triggerRect.left, safeLeft), safeRight);
        const minPopupWidth = Math.min(
          Math.max(1, Math.floor(tw)),
          Math.max(1, safeRight - safeLeft)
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
          Math.max(safeLeft, safeRight - pw)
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
          Math.min(maxHeightCap, Math.floor(sideSpace))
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
    function textRect(el) {
      const node = el.firstChild;
      if (!node || !el.textContent) return null;
      const range = document.createRange();
      range.selectNodeContents(el);
      const r = relRect(range);
      range.detach?.();
      if (r.w <= 0 || r.h <= 0) return null;
      const box2 = relRect(el);
      const w = Math.min(r.w, Math.max(box2.x + box2.w - r.x, 1));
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
      const list = [];
      const corners = [];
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
    let glyphAtlas = null;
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
    let ink = [0, 0, 0];
    function shadeAll(accent) {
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
            Math.max(0, radius + shadow.spread)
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
      const options2 = Array.from(
        popup.querySelectorAll(".cui-ps-option, .cui-ps-group-label")
      );
      for (let i = 0; i < options2.length; i++) {
        const option = options2[i];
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
            drawText(ctx, child, popupBox.left, popupBox.top);
          }
        }
        ctx.restore();
      }
      ctx.restore();
      return replica;
    }
    function drawText(ctx, el, originX, originY) {
      const text = el.textContent ?? "";
      if (!text) return;
      const style = getComputedStyle(el);
      const range = document.createRange();
      range.selectNodeContents(el);
      const r = range.getBoundingClientRect();
      ctx.font = fontOf(style);
      const spacing = style.letterSpacing;
      if ("letterSpacing" in ctx) {
        ctx.letterSpacing = spacing === "normal" ? "0px" : spacing;
      }
      ctx.fillStyle = style.color;
      ctx.textBaseline = "alphabetic";
      const ascent = ctx.measureText(text).fontBoundingBoxAscent;
      ctx.fillText(text, r.left - originX, r.top - originY + ascent);
    }
    function inkOf(el) {
      const rect = textRect(el);
      const text = el.textContent ?? "";
      if (!rect || !text) return null;
      const style = getComputedStyle(el);
      const color = parseColor(style.color);
      const pad = 2;
      const step2 = 1 / dpr;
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
        ctx.letterSpacing = spacing === "normal" ? "0px" : spacing;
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
      const cells = [];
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
            rect.x - pad + (x + stride / 2) * step2,
            rect.y - pad + (y + stride / 2) * step2,
            a / 255
          );
        }
      }
      return { cells: Float32Array.from(cells), color, size: step2 * stride, rect };
    }
    function origin(i, out) {
      out[0] = valueRect.x + rand[i * 6] * valueRect.w;
      if (surfaceOnly && focusRect) {
        const edge = side > 0 ? valueRect.y : valueRect.y + valueRect.h;
        const depth = Math.min(42, valueRect.h * 0.32);
        out[1] = edge + side * depth * (0.1 + 0.9 * rand[i * 6 + 1]);
        return;
      }
      if (config.overlay) {
        out[1] = (side > 0 ? valueRect.y + valueRect.h - cell * 0.8 : valueRect.y + cell * 0.8) + (rand[i * 6 + 1] - 0.5) * cell * 0.6;
        return;
      }
      out[1] = (side > 0 ? th - cell * 0.8 : cell * 0.8) + (rand[i * 6 + 1] - 0.5) * cell * 0.6;
    }
    const state = { x: 0, y: 0, size: 0, tex: 0, alpha: 0, mask: 0 };
    function evaluate(i, t) {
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
        let x2 = ax[i] + (bx[i] - ax[i]) * across + c2x[i] * Math.sin(Math.PI * s);
        let y2 = ay[i] + (by[i] - ay[i]) * down + c2y[i] * Math.sin(Math.PI * sv);
        const wobble2 = Math.pow(Math.sin(Math.PI * s), 1.2) * config.turbulence * 20;
        if (wobble2 > 0.01) {
          x2 += wobble2 * noiseX(i, t);
          y2 += wobble2 * 0.7 * noiseY(i, t);
        }
        if (wasHome[i] && !surfaceOnly) {
          const focusMode = surfaceOnly && focusRect !== null;
          const boundX = focusMode ? valueRect.x : hostX + PAD;
          const boundW = focusMode ? valueRect.w : pw;
          const slack = boundW * 0.15 + 8;
          const left = boundX - slack;
          x2 = Math.min(Math.max(x2, left), left + boundW + slack * 2);
          const loose = 1 - smooth(0.55, 1, s);
          const beyondRight = focusMode ? boundX + boundW : tw;
          const beyond = Math.max(0, -x2, x2 - beyondRight);
          const droop = (beyond * 0.65 + beyond * beyond * 6e-3) * loose * (0.7 + 0.6 * rand[i * 6 + 3]);
          const rough = 1 - smooth(0.15, 0.85, s);
          const ragged = (rand[i * 6 + 1] * 3 + noiseY(i, t) * 0.8) * cell * rough;
          y2 += side * (droop + ragged);
          const boundTop = focusMode ? valueRect.y : 0;
          const boundH = focusMode ? valueRect.h : th;
          const top = (side > 0 ? boundTop + boundH - cell : boundTop + cell) + side * droop;
          const over2 = side > 0 ? top - y2 : y2 - top;
          if (over2 > 0) y2 += side * over2 * 0.7;
        }
        const landed = smooth(start + dur[i], start + dur[i] + LAND / speed(), t);
        state.x = x2;
        state.y = y2;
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
    function noiseX(i, t) {
      const hx = homeX[i];
      const hy = homeY[i];
      const r = rand[i * 6 + 2];
      return (Math.sin(t * 2.3 + hy * 0.045 + r * 1.7) + 0.5 * Math.sin(t * 4.1 + hx * 0.07 + r * 4)) * 0.66;
    }
    function noiseY(i, t) {
      const hx = homeX[i];
      const hy = homeY[i];
      const r = rand[i * 6 + 3];
      return (Math.cos(t * 1.9 + hx * 0.05 + r * 2.1) + 0.5 * Math.cos(t * 3.6 + hy * 0.06 + r * 3.3)) * 0.66;
    }
    function beginOpen(t) {
      const k = speed();
      const spread = clamp01(config.spread);
      const focusMode = surfaceOnly && focusGridBounds() !== null;
      const centerX = focusMode ? valueRect.x + valueRect.w / 2 : hostX + PAD + pw / 2;
      const spanW = focusMode ? valueRect.w : pw;
      const o = [0, 0];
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
          t0[i] = surfaceOnly ? t + (0.015 + 0.15 * dist + 0.04 * rand[r + 4]) / k : t + rand[r + 4] * 0.08 / k;
          dur[i] = (0.4 + 0.28 * dist + 0.1 * rand[r + 5]) / k;
          c1x[i] = (0.6 + 2.6 * spread) * (0.6 + 0.4 * rand[r + 2]);
          c1y[i] = Math.min(0.62, 0.5 * Math.pow(across, 1.1) * (0.75 + 0.5 * rand[r + 3]));
          c2x[i] = (tx - centerX) / Math.max(1, spanW / 2) * spread * (8 + 24 * rand[r + 5]);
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
    function beginClose(t) {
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
        let sx;
        let sy;
        if (m === MODE_HOME || m === MODE_IN && state.mask > 0.5) {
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
        spin[i] = turnSign * (rand[r + 5] < 0.86 ? 1 : -0.7) * (0.35 + 0.55 * rand[r + 2]) * Math.PI * (0.4 + config.turbulence);
        mode[i] = MODE_OUT;
      }
      shadowFrom = currentShadow(t);
      shadowTo = 0;
      shadowStart = t;
      shadowDur = 0.36 / k;
    }
    function currentShadow(t) {
      const s = smooth(0, 1, (t - shadowStart) / Math.max(shadowDur, 1e-3));
      return shadowFrom + (shadowTo - shadowFrom) * s;
    }
    function beginMorph(t, oldInk, nextInk) {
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
    function ensureInstances(n) {
      if (instances.length < n * STRIDE) {
        instances = new Float32Array(Math.ceil(n * 1.25) * STRIDE);
      }
    }
    function step(t) {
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
        if (state.alpha <= 4e-3 || state.size <= 0.05) continue;
        const o = n * STRIDE;
        if (dither) {
          const hx = homeX[i];
          const hy = homeY[i];
          const patch = 0.6 * Math.sin(hx * 0.05 + 0.6 * Math.sin(hy * 0.04)) * Math.cos(hy * 0.07 - 0.8) + 0.4 * Math.sin((hx * 0.7 - hy) * 0.035 + 2.1);
          const weight = state.alpha * (surfaceOnly ? 0.62 : 1) * DITHER_INK * (1 + shading * 0.8 * patch) * (leaving ? 1 - state.tex : 1);
          if (weight <= 2e-3) continue;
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
        let x;
        let y;
        let alpha;
        let size;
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
        if (alpha <= 4e-3) continue;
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
      const frame = {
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
        glyphCount: GLYPHS.length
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
      const busy = step(performance.now() / 1e3);
      if (busy && document.visibilityState !== "hidden") {
        raf = requestAnimationFrame(loop);
      }
    }
    function kick() {
      if (!raf && !destroyed) raf = requestAnimationFrame(loop);
    }
    function setOpenAttr(open) {
      if (open) container.dataset.open = "";
      else delete container.dataset.open;
      trigger.setAttribute("aria-expanded", open ? "true" : "false");
    }
    function hideMenu(hidden) {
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
            reducedMotion ? [{ opacity: 0 }, { opacity: 1 }] : [
              { opacity: 0, transform: `translateY(${-4 * side}px) scale(.98)` },
              { opacity: 1, transform: "none" }
            ],
            { duration: 150, easing: EASE }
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
      const t = performance.now() / 1e3;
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
    function closeMenu(pick) {
      if (destroyed) return;
      if (phase === "closed" || phase === "closing") {
        if (pick !== void 0) applyPick(pick, true);
        return;
      }
      openCompletePending = false;
      const t = performance.now() / 1e3;
      const changed = pick !== void 0 && pick >= 0 && items[pick]?.value !== selected;
      const animated = !surfaceOnly && particlesOn() && (phase === "opening" || openedWithParticles);
      const oldInk = changed && animated ? inkOf(currentEl) : null;
      if (pick !== void 0) applyPick(pick, false);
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
          easing: EASE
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
          startClose(performance.now() / 1e3);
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
    function startClose(t) {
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
    function applyPick(index, animate) {
      const item = items[index];
      if (!item || item.disabled || item.value === selected) return;
      let oldInk = null;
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
    function morphTo(oldInk) {
      if (!particlesOn()) return;
      valueRect = textRect(currentEl) ?? valueRect;
      const nextInk = inkOf(currentEl);
      if (phase === "closed") newInk = nextInk ? nextInk.cells : new Float32Array(0);
      output.style.display = "block";
      beginMorph(performance.now() / 1e3, oldInk, nextInk);
      kick();
    }
    function notifyOpenComplete() {
      if (!openCompletePending) return;
      openCompletePending = false;
      try {
        onOpenComplete?.();
      } catch {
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
        host.requestPaint?.();
      }
    }
    let paintRetries = 0;
    function stashCapture(canvas) {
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
        drawHtmlInCanvas2(canvas, sourceCtx, box);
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
      const t = performance.now() / 1e3;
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
      host.onpaint = onPaint;
    }
    let typeBuffer = "";
    let typeTimer = 0;
    function typeahead(char) {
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
    function onKeyDown(event) {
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
            closeMenu(highlighted >= 0 ? highlighted : void 0);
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
            closeMenu(highlighted >= 0 ? highlighted : void 0);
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
          if (open) closeMenu(highlighted >= 0 ? highlighted : void 0);
          else openMenu();
          return;
        case " ":
          if (typeBuffer) {
            event.preventDefault();
            typeahead(" ");
            return;
          }
          event.preventDefault();
          if (open) closeMenu(highlighted >= 0 ? highlighted : void 0);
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
    function optionIndex(target) {
      const el = target?.closest?.(".cui-ps-option");
      if (!el || !popup.contains(el)) return -1;
      return Number(el.dataset.index ?? -1);
    }
    function onPopupPointerMove(event) {
      if (phase !== "open" && phase !== "opening") return;
      const index = optionIndex(event.target);
      if (index >= 0 && !items[index]?.disabled) setHighlight(index, false);
    }
    function onPopupClick(event) {
      if (phase !== "open" && phase !== "opening") return;
      const index = optionIndex(event.target);
      if (index < 0 || items[index]?.disabled) return;
      closeMenu(index);
    }
    function onPopupMouseDown(event) {
      event.preventDefault();
    }
    function onDocumentPointerDown(event) {
      if (phase !== "open" && phase !== "opening") return;
      const target = event.target;
      if (target && container.contains(target)) return;
      closeMenu();
    }
    function onDocumentKeyDown(event) {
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
          const sizeChanged = Math.abs(pw - prevW) > 0.5 || Math.abs(ph - prevH) > 0.5;
          if (sizeChanged) {
            const now = performance.now() / 1e3;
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
    function onDocumentScroll(event) {
      if (destroyed) return;
      if (phase !== "open" && phase !== "opening") return;
      const target = event.target;
      if (target && popup.contains(target)) return;
      scheduleRelayout();
    }
    function onViewportChange() {
      if (destroyed) return;
      if (phase === "closed") return;
      scheduleRelayout();
    }
    function onFocusOut(event) {
      if (phase !== "open" && phase !== "opening") return;
      const next = event.relatedTarget;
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
      attributeFilter: ["class", "style", "data-theme", "data-mode"]
    });
    if (document.body) {
      themeObserver.observe(document.body, {
        attributes: true,
        attributeFilter: ["class", "style", "data-theme", "data-mode"]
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
        if (next.onChange !== void 0) onChange = next.onChange ?? null;
        if (next.onOpenChange !== void 0) onOpenChange = next.onOpenChange ?? null;
        if (next.onOpenComplete !== void 0) onOpenComplete = next.onOpenComplete ?? null;
        const picked = pickConfig(next);
        const changedKeys = Object.keys(picked).filter(
          (key) => config[key] !== picked[key]
        );
        const nextItems = Array.isArray(next.items) ? next.items : null;
        const nextKey = nextItems ? keyOf(nextItems) : itemsKey;
        const itemsChanged = nextKey !== itemsKey;
        const valueChanged = next.value !== void 0 && next.value !== controlledValue;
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
        } else if (changedKeys.some((key) => key === "swatches" || key === "placeholder")) {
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
        focusRect = rect && rect.w > 0 && rect.h > 0 ? { x: rect.x, y: rect.y, w: rect.w, h: rect.h } : null;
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
        const t = performance.now() / 1e3;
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
        if (host instanceof HTMLCanvasElement) host.onpaint = null;
        rendererDestroy();
        container.remove();
      }
    };
  }

  // web/static/neural/vendor/canvas-ui/src/DecryptRevealVanilla.ts
  var canvasDimensionLimits3 = /* @__PURE__ */ new WeakMap();
  function getCanvasPixelRatio3(element, context) {
    const scale = window.visualViewport?.scale || 1;
    const requested = Math.min(window.devicePixelRatio || 1, 2) * scale;
    const width = Math.max(element.clientWidth, 1);
    const height = Math.max(element.clientHeight, 1);
    let maxDimension = 8192;
    if (context) {
      let limit = canvasDimensionLimits3.get(context);
      if (limit === void 0) {
        limit = Math.min(
          maxDimension,
          context.getParameter(context.MAX_TEXTURE_SIZE),
          context.getParameter(context.MAX_RENDERBUFFER_SIZE)
        );
        canvasDimensionLimits3.set(context, limit);
      }
      maxDimension = limit;
    }
    return Math.min(
      requested,
      maxDimension / Math.max(width, height),
      Math.sqrt(16777216 / (width * height))
    );
  }
  function createCanvasResizeObserver2(onResize) {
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
      observe(element, options) {
        observer.observe(element, options);
      },
      unobserve(element) {
        observer.unobserve(element);
      },
      disconnect() {
        disconnected = true;
        observer.disconnect();
        cancelAnimationFrame(frame);
        window.removeEventListener("resize", schedule);
        viewport?.removeEventListener("resize", schedule);
      }
    };
  }
  function isHtmlInCanvasBlocked3() {
    if (typeof navigator === "undefined") return false;
    const platform = navigator.userAgentData?.platform;
    return platform === "Android" || /Android/i.test(navigator.userAgent);
  }
  function prepareHtmlInCanvas3(source, content) {
    if ("content" in source) {
      source.setAttribute("content", "drawable");
      content.setAttribute("drawable", "");
    } else {
      source.setAttribute("layoutsubtree", "");
    }
  }
  var captureBackdrops3 = /* @__PURE__ */ new WeakMap();
  function captureBackdrop3(source) {
    const now = performance.now();
    const cached = captureBackdrops3.get(source);
    if (cached && now - cached.at < 500) return cached.layers;
    const layers = [];
    for (let node = source; node; node = node.parentElement) {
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
    captureBackdrops3.set(source, { at: now, layers });
    return layers;
  }
  function drawHtmlInCanvas3(source, context, content, fillBackdrop = false) {
    if (fillBackdrop) {
      for (const color of captureBackdrop3(source)) {
        context.fillStyle = color;
        context.fillRect(0, 0, source.width, source.height);
      }
    }
    const transform = context.drawElementImage(content, 0, 0);
    const canvas = source;
    if (transform && typeof canvas.updateElementGeometry === "function") {
      canvas.updateElementGeometry(content, { canvasTransform: transform });
    }
  }
  function createRectCache(element) {
    let current = element.getBoundingClientRect();
    const refresh = () => {
      current = element.getBoundingClientRect();
    };
    const settle = (event) => {
      if (event.target instanceof Node && event.target.contains(element)) {
        refresh();
      }
    };
    const observer = new ResizeObserver(refresh);
    observer.observe(element);
    window.addEventListener("resize", refresh, { passive: true });
    window.addEventListener("scroll", refresh, {
      capture: true,
      passive: true
    });
    document.addEventListener("animationend", settle, true);
    document.addEventListener("transitionend", settle, true);
    return {
      get current() {
        return current;
      },
      destroy() {
        observer.disconnect();
        window.removeEventListener("resize", refresh);
        window.removeEventListener("scroll", refresh, true);
        document.removeEventListener("animationend", settle, true);
        document.removeEventListener("transitionend", settle, true);
      }
    };
  }
  function resolveOptions3(defaults, options) {
    const resolved = {};
    for (const key of Object.keys(options)) {
      const value = options[key];
      resolved[key] = value === void 0 ? defaults[key] : value;
    }
    return resolved;
  }
  var PRINTABLE_ASCII = Array.from(
    { length: 95 },
    (_, i) => String.fromCharCode(32 + i)
  ).join("");
  var DEFAULTS3 = {
    radius: 400,
    softness: 0.5,
    cell: 10,
    aspect: 0.75,
    charset: PRINTABLE_ASCII,
    colored: 1,
    color: "#4ade80",
    brightness: 1,
    legibility: 1,
    contrast: 1,
    exposure: 1,
    scramble: 0.1,
    scrambleSpeed: 6,
    edgeWidth: 0.2,
    edgeFlicker: 1,
    edgeGlow: 2,
    edgeTint: 0.75,
    aberration: 10,
    passthrough: 0.15,
    threshold: 5e-3,
    background: "#000000",
    smoothing: 0.2,
    liveReveal: false
  };
  var ATLAS_CELL = 64;
  var ATLAS_PAD = 8;
  var MAX_GLYPHS = 255;
  var INNER_CIRCLES = [
    [0.28, 0.26],
    [0.72, 0.14],
    [0.28, 0.56],
    [0.72, 0.44],
    [0.28, 0.86],
    [0.72, 0.74]
  ];
  var VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec2 aPos;
out vec2 vUv;
void main () {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`;
  var CELL_FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 outColor;
uniform sampler2D uContent;
uniform sampler2D uShapes;
uniform vec2 uContentRes;
uniform vec2 uCellPx;
uniform int uGlyphCount;
uniform float uContrast;
uniform float uExposure;
uniform float uThreshold;
uniform vec3 uBg;

const vec2 INNER[6] = vec2[6](
  vec2(0.28, 0.26), vec2(0.72, 0.14),
  vec2(0.28, 0.56), vec2(0.72, 0.44),
  vec2(0.28, 0.86), vec2(0.72, 0.74)
);
const vec2 OUTER[10] = vec2[10](
  vec2(0.28, -0.2), vec2(0.72, -0.2),
  vec2(-0.22, 0.25), vec2(1.22, 0.25),
  vec2(-0.22, 0.5), vec2(1.22, 0.5),
  vec2(-0.22, 0.75), vec2(1.22, 0.75),
  vec2(0.28, 1.2), vec2(0.72, 1.2)
);
const vec2 RING[6] = vec2[6](
  vec2(1.0, 0.0), vec2(0.5, 0.8660254), vec2(-0.5, 0.8660254),
  vec2(-1.0, 0.0), vec2(-0.5, -0.8660254), vec2(0.5, -0.8660254)
);

vec2 cellBase;

vec4 fetchTap (vec2 p) {
  vec2 uv = p / uContentRes;
  if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) return vec4(0.0);
  return texture(uContent, uv);
}

vec4 sampleCircle (vec2 c) {
  vec2 middle = cellBase + c * uCellPx;
  float r = uCellPx.y * 0.161;
  vec4 acc = fetchTap(middle);
  for (int k = 0; k < 6; k++) acc += fetchTap(middle + RING[k] * r);
  return acc / 7.0;
}

float tapLevel (vec4 t) {
  vec3 straight = t.rgb / max(t.a, 1e-4);
  return dot(abs(straight - uBg), vec3(0.299, 0.587, 0.114)) * t.a;
}

float circleSig (vec4 acc) {
  return clamp(tapLevel(acc) * uExposure, 0.0, 1.0);
}

float dirContrast (float value, float ext) {
  float peak = max(value, ext);
  if (peak < 1e-4) return value;
  return pow(value / peak, uContrast) * peak;
}

void main () {
  cellBase = floor(gl_FragCoord.xy) * uCellPx;
  float v[6];
  vec3 colAcc = vec3(0.0);
  float alphaAcc = 0.0;
  for (int i = 0; i < 6; i++) {
    vec4 acc = sampleCircle(INNER[i]);
    v[i] = circleSig(acc);
    colAcc += acc.rgb;
    alphaAcc += acc.a;
  }
  float e[10];
  for (int i = 0; i < 10; i++) e[i] = circleSig(sampleCircle(OUTER[i]));
  v[0] = dirContrast(v[0], max(max(e[0], e[1]), max(e[2], e[4])));
  v[1] = dirContrast(v[1], max(max(e[0], e[1]), max(e[3], e[5])));
  v[2] = dirContrast(v[2], max(e[2], max(e[4], e[6])));
  v[3] = dirContrast(v[3], max(e[3], max(e[5], e[7])));
  v[4] = dirContrast(v[4], max(max(e[4], e[6]), max(e[8], e[9])));
  v[5] = dirContrast(v[5], max(max(e[5], e[7]), max(e[8], e[9])));
  float gm[6];
  for (int i = 0; i < 6; i++) gm[i] = 0.0;
  float levSum = 0.0;
  float inkLev = 0.0;
  vec3 inkCol = vec3(0.0);
  int nx = int(clamp(uCellPx.x, 6.0, 20.0));
  int ny = int(clamp(uCellPx.y, 8.0, 32.0));
  float fx = float(nx - 1);
  float fy = float(ny - 1);
  for (int gy = 0; gy < ny; gy++) {
    for (int gx = 0; gx < nx; gx++) {
      vec2 p = vec2(float(gx) / fx, float(gy) / fy);
      vec4 t = fetchTap(cellBase + p * uCellPx);
      float lev = tapLevel(t);
      int idx = (p.y < 0.41 ? 0 : (p.y < 0.71 ? 2 : 4)) + (p.x < 0.5 ? 0 : 1);
      gm[idx] = max(gm[idx], lev);
      levSum += lev;
      if (lev > inkLev) {
        inkLev = lev;
        inkCol = t.rgb / max(t.a, 1e-4);
      }
    }
  }
  inkLev *= uExposure;
  for (int i = 0; i < 6; i++)
    v[i] = max(v[i], clamp(gm[i] * uExposure, 0.0, 1.0));
  float peak = max(max(max(v[0], v[1]), max(v[2], v[3])), max(v[4], v[5]));
  vec3 avgCol = colAcc / max(alphaAcc, 1e-4);
  if (peak < uThreshold) {
    outColor = vec4(avgCol, 0.0);
    return;
  }
  float mean = levSum * uExposure / float(nx * ny);
  float sharp = inkLev / max(mean, 1e-4);
  float solid = smoothstep(uThreshold, uThreshold * 1.6, inkLev);
  float lift = smoothstep(1.5, 3.0, sharp) * solid;
  float lifted = mix(peak, 1.0, lift);
  for (int i = 0; i < 6; i++)
    v[i] = pow(min(v[i] / max(peak, 1e-4), 1.0), uContrast) * lifted;
  vec3 cellCol = mix(avgCol, inkCol, lift);
  int best = 0;
  float bestD = 1e9;
  for (int g = 0; g < uGlyphCount; g++) {
    float d = 0.0;
    for (int i = 0; i < 6; i++) {
      float diff = v[i] - texelFetch(uShapes, ivec2(i, g), 0).r;
      d += diff * diff;
    }
    if (d < bestD) {
      bestD = d;
      best = g;
    }
  }
  outColor = vec4(cellCol, float(best) / 255.0);
}`;
  var MAIN_FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 outColor;
uniform sampler2D uContent;
uniform sampler2D uCells;
uniform sampler2D uAtlas;
uniform vec2 uRes;
uniform float uDpr;
uniform vec2 uCellPx;
uniform vec2 uGrid;
uniform vec2 uAtlasGrid;
uniform vec2 uAtlasPad;
uniform vec2 uAtlasInner;
uniform int uGlyphCount;
uniform vec2 uPointer;
uniform float uActive;
uniform float uRadius;
uniform float uSoftness;
uniform float uColored;
uniform vec3 uColor;
uniform float uBrightness;
uniform float uLegibility;
uniform float uScramble;
uniform float uScrambleSpeed;
uniform float uEdgeWidth;
uniform float uEdgeFlicker;
uniform float uEdgeGlow;
uniform float uEdgeTint;
uniform float uAberration;
uniform float uPassthrough;
uniform vec3 uBg;
uniform float uTime;
uniform float uMaxX;
uniform float uCrisp;
uniform float uLiveReveal;

float hash (vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}

vec4 samp (vec2 p) {
  vec2 uv = p / uRes;
  uv = clamp(uv, vec2(0.001), vec2(uMaxX - 0.001, 0.999));
  return texture(uContent, uv);
}

void main () {
  vec2 pc = vec2(vUv.x, 1.0 - vUv.y) * uRes;
  if (pc.x > uMaxX * uRes.x) {
    outColor = vec4(0.0);
    return;
  }
  if (uCrisp > 0.5) {
    outColor = samp(pc);
    return;
  }

  float dist = length(pc - uPointer);
  float radius = max(uRadius, 1.0);
  float inner = radius * (1.0 - clamp(uSoftness, 0.02, 1.0));
  float e = (1.0 - smoothstep(inner, radius, dist)) * uActive;

  float bandW = max(radius * clamp(uEdgeWidth, 0.0, 1.0) * 0.5, 6.0);
  float bandD = dist - mix(inner, radius, 0.5);
  float ring = exp(-bandD * bandD / (2.0 * bandW * bandW)) * uActive;

  vec2 dir = (pc - uPointer) / max(dist, 1e-3);
  float ca = uAberration * ring;
  vec4 rC = samp(pc);
  vec3 real = vec3(samp(pc + dir * ca).r, rC.g, samp(pc - dir * ca).b);

  vec2 cellPos = pc * uDpr / uCellPx;
  vec2 cell = clamp(floor(cellPos), vec2(0.0), uGrid - 1.0);
  vec4 info = texelFetch(uCells, ivec2(cell), 0);
  float glyph = floor(info.a * 255.0 + 0.5);

  float rerollP = clamp(uScramble * 0.35 + ring * uEdgeFlicker, 0.0, 1.0);
  float speed = max(uScrambleSpeed, 0.001) * (1.0 + ring * 2.5);
  float ft = floor(uTime * speed);
  float swap = step(1.0 - rerollP, hash(cell * 3.3 + vec2(ft * 0.717, ft * 0.523)))
    * step(0.5, glyph);
  float pick = hash(cell + vec2(ft * 0.613, ft * 0.831));
  glyph = mix(glyph, floor(pick * float(uGlyphCount - 1)) + 1.0, swap);

  vec2 local = clamp(cellPos - cell, 0.0, 1.0);
  float gx = mod(glyph, uAtlasGrid.x);
  float gy = floor(glyph / uAtlasGrid.x);
  vec2 atlasUv = vec2(
    (gx + uAtlasPad.x + local.x * uAtlasInner.x) / uAtlasGrid.x,
    (gy + uAtlasPad.y + local.y * uAtlasInner.y) / uAtlasGrid.y
  );
  vec2 atlasStep = uAtlasInner / uAtlasGrid;
  float mask = textureGrad(
    uAtlas,
    atlasUv,
    dFdx(cellPos) * atlasStep,
    dFdy(cellPos) * atlasStep
  ).a * step(0.5, glyph);

  vec3 cellCol = info.rgb;
  vec3 lw = vec3(0.299, 0.587, 0.114);
  vec3 dev = cellCol - uBg;
  float mag = dot(abs(dev), lw);
  float target = clamp(uLegibility, 0.0, 1.0) * 0.75;
  float boost = clamp(target / max(mag, 0.01), 1.0, 32.0);
  vec3 vivid = clamp(uBg + dev * boost, 0.0, 1.0);
  float vividMag = dot(abs(vivid - uBg), lw);
  vec3 ink = mix(vec3(1.0), vec3(0.06), step(0.5, dot(uBg, lw)));
  vivid = mix(vivid, ink, clamp((target - vividMag) / max(target, 1e-3), 0.0, 1.0));
  float cellSig = clamp(mag * 1.6, 0.0, 1.0);
  vec3 mono = uColor * mix(0.35, 1.2, cellSig);
  vec3 glyphColor = mix(mono, vivid, clamp(uColored, 0.0, 1.0));
  glyphColor = clamp(uBg + (glyphColor - uBg) * uBrightness, 0.0, 1.0);
  float cellLum = dot(vivid, lw);
  glyphColor = mix(
    glyphColor,
    uColor * max(uBrightness, 1.0) * (0.6 + cellLum),
    ring * clamp(uEdgeTint, 0.0, 1.0)
  );
  glyphColor = clamp(
    uBg + (glyphColor - uBg) * (1.0 + ring * uEdgeGlow * 1.6),
    0.0,
    1.0
  );

  vec3 base = mix(uBg, real, clamp(uPassthrough, 0.0, 1.0));
  vec3 encrypted = mix(base, glyphColor, mask);
  vec3 col;
  float alpha;
  if (uLiveReveal > 0.5) {
    // Adminbot adapter: opaque cipher outside the frontier, transparent inside
    // it so the exact live DOM is revealed beneath the overlay (input holes
    // stay transparent where the raster source was cut out).
    col = encrypted;
    alpha = mix(rC.a, 0.0, e);
  } else {
    col = mix(encrypted, real, e);
    alpha = mix(max(rC.a, mask), rC.a, e);
  }
  outColor = vec4(col, alpha);
}`;
  var colorProbe = null;
  function parseColor2(input) {
    if (typeof document === "undefined") return [0, 0, 0];
    if (!colorProbe) {
      const probe = document.createElement("canvas");
      probe.width = 1;
      probe.height = 1;
      colorProbe = probe.getContext("2d", { willReadFrequently: true });
    }
    if (!colorProbe) return [0, 0, 0];
    colorProbe.fillStyle = "#000000";
    colorProbe.fillStyle = input;
    colorProbe.clearRect(0, 0, 1, 1);
    colorProbe.fillRect(0, 0, 1, 1);
    const data = colorProbe.getImageData(0, 0, 1, 1).data;
    return [data[0] / 255, data[1] / 255, data[2] / 255];
  }
  function buildGlyphList(charset) {
    const seen = /* @__PURE__ */ new Set([" "]);
    const glyphs = [" "];
    for (const ch of charset) {
      if (glyphs.length >= MAX_GLYPHS) break;
      if (ch === "\n" || ch === "\r" || ch === "	" || seen.has(ch)) continue;
      seen.add(ch);
      glyphs.push(ch);
    }
    return glyphs;
  }
  function glyphShapes(image, cols, cellW, cellH, count) {
    const vectors = new Float32Array(count * 6);
    const radius = cellH * 0.26;
    const padW = cellW + ATLAS_PAD * 2;
    const padH = cellH + ATLAS_PAD * 2;
    for (let g = 0; g < count; g++) {
      const originX = g % cols * padW + ATLAS_PAD;
      const originY = Math.floor(g / cols) * padH + ATLAS_PAD;
      for (let c = 0; c < 6; c++) {
        const cx = INNER_CIRCLES[c][0] * cellW;
        const cy = INNER_CIRCLES[c][1] * cellH;
        let sum = 0;
        let total = 0;
        for (let y = Math.floor(cy - radius); y <= Math.ceil(cy + radius); y++) {
          for (let x = Math.floor(cx - radius); x <= Math.ceil(cx + radius); x++) {
            const dx = x + 0.5 - cx;
            const dy = y + 0.5 - cy;
            if (dx * dx + dy * dy > radius * radius) continue;
            total += 1;
            if (x < -ATLAS_PAD || y < -ATLAS_PAD || x >= cellW + ATLAS_PAD || y >= cellH + ATLAS_PAD)
              continue;
            sum += image.data[((originY + y) * image.width + originX + x) * 4 + 3];
          }
        }
        vectors[g * 6 + c] = total ? sum / (total * 255) : 0;
      }
    }
    for (let c = 0; c < 6; c++) {
      let peak = 0;
      for (let g = 0; g < count; g++) {
        peak = Math.max(peak, vectors[g * 6 + c]);
      }
      if (peak > 0) {
        for (let g = 0; g < count; g++) vectors[g * 6 + c] /= peak;
      }
    }
    return vectors;
  }
  function clampAspect(aspect) {
    return Math.min(Math.max(aspect || DEFAULTS3.aspect, 0.35), 1.25);
  }
  function createDecryptReveal(elements, options = {}) {
    const config = { ...DEFAULTS3, ...resolveOptions3(DEFAULTS3, options) };
    const { source, content, output } = elements;
    const gl = output.getContext("webgl2", {
      alpha: true,
      depth: false,
      stencil: false,
      antialias: false,
      premultipliedAlpha: false
    });
    if (!gl || gl.isContextLost()) return null;
    const sourceCtx = source.getContext("2d");
    const paintable = source;
    const nativeHtml = Boolean(
      !isHtmlInCanvasBlocked3() && source.contains(content) && sourceCtx && typeof sourceCtx.drawElementImage === "function" && typeof paintable.requestPaint === "function"
    );
    const rasterMode = !nativeHtml && Boolean(elements.raster);
    const htmlInCanvas = nativeHtml || rasterMode;
    if (nativeHtml) prepareHtmlInCanvas3(source, content);
    let contentDirty = false;
    let cellsDirty = true;
    let wake = () => {
    };
    if (nativeHtml) {
      paintable.onpaint = () => {
        try {
          sourceCtx.reset();
          drawHtmlInCanvas3(source, sourceCtx, content);
          contentDirty = true;
          wake();
        } catch {
        }
      };
    }
    function compile(type, text) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        console.error(
          "DecryptReveal shader error:",
          gl.getShaderInfoLog(shader)
        );
      }
      return shader;
    }
    function link(frag) {
      const vs = compile(gl.VERTEX_SHADER, VERT);
      const fs = compile(gl.FRAGMENT_SHADER, frag);
      const program = gl.createProgram();
      gl.attachShader(program, vs);
      gl.attachShader(program, fs);
      gl.linkProgram(program);
      const uniforms = {};
      const count = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < count; i++) {
        const info = gl.getActiveUniform(program, i);
        uniforms[info.name] = gl.getUniformLocation(program, info.name);
      }
      return { program, vs, fs, uniforms };
    }
    const cellPass = link(CELL_FRAG);
    const mainPass = link(MAIN_FRAG);
    const quad = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
      gl.STATIC_DRAW
    );
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    function makeTexture(filter) {
      const texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return texture;
    }
    const contentTexture = makeTexture(gl.LINEAR);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA,
      1,
      1,
      0,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      new Uint8Array([0, 0, 0, 0])
    );
    const cellTexture = makeTexture(gl.NEAREST);
    const cellFbo = gl.createFramebuffer();
    let cellCols = 0;
    let cellRows = 0;
    const shapeTexture = makeTexture(gl.NEAREST);
    const atlasTexture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, atlasTexture);
    gl.texParameteri(
      gl.TEXTURE_2D,
      gl.TEXTURE_MIN_FILTER,
      gl.LINEAR_MIPMAP_LINEAR
    );
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    let glyphCount = 0;
    let atlasCols = 1;
    let atlasRows = 1;
    let atlasPad = [0, 0];
    let atlasInner = [1, 1];
    let builtCharset = "";
    let builtAspect = 0;
    function rebuildAtlas() {
      const aspect = clampAspect(config.aspect);
      if (builtCharset === config.charset && builtAspect === aspect) return;
      const glyphs = buildGlyphList(config.charset);
      const cellH = ATLAS_CELL;
      const cellW = Math.max(Math.round(cellH * aspect), 8);
      const padW = cellW + ATLAS_PAD * 2;
      const padH = cellH + ATLAS_PAD * 2;
      const cols = Math.ceil(Math.sqrt(glyphs.length));
      const rows = Math.ceil(glyphs.length / cols);
      const surface = document.createElement("canvas");
      surface.width = cols * padW;
      surface.height = rows * padH;
      const ctx = surface.getContext("2d");
      if (!ctx) return;
      builtCharset = config.charset;
      builtAspect = aspect;
      ctx.clearRect(0, 0, surface.width, surface.height);
      ctx.fillStyle = "#ffffff";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const fontPx = Math.floor(Math.min(cellH * 0.92, cellW / 0.58));
      ctx.font = `600 ${fontPx}px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;
      for (let g = 0; g < glyphs.length; g++) {
        ctx.fillText(
          glyphs[g],
          g % cols * padW + padW / 2,
          Math.floor(g / cols) * padH + padH / 2
        );
      }
      const image = ctx.getImageData(0, 0, surface.width, surface.height);
      const vectors = glyphShapes(image, cols, cellW, cellH, glyphs.length);
      gl.bindTexture(gl.TEXTURE_2D, atlasTexture);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        surface
      );
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.bindTexture(gl.TEXTURE_2D, shapeTexture);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.R32F,
        6,
        glyphs.length,
        0,
        gl.RED,
        gl.FLOAT,
        vectors
      );
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
      glyphCount = glyphs.length;
      atlasCols = cols;
      atlasRows = rows;
      atlasPad = [ATLAS_PAD / padW, ATLAS_PAD / padH];
      atlasInner = [cellW / padW, cellH / padH];
      cellsDirty = true;
    }
    let contentMaxX = 1;
    function cellSizePx(dpr) {
      const h = Math.min(Math.max(config.cell, 4), 40) * dpr;
      return [h * clampAspect(config.aspect), h];
    }
    function syncCanvasSize() {
      const dpr = getCanvasPixelRatio3(output, gl);
      const width = Math.max(1, Math.round(output.clientWidth * dpr));
      const height = Math.max(1, Math.round(output.clientHeight * dpr));
      if (output.width !== width || output.height !== height) {
        output.width = width;
        output.height = height;
      }
      contentMaxX = Math.min(
        1,
        Math.max(0.05, content.clientWidth / Math.max(output.clientWidth, 1))
      );
      if (nativeHtml) {
        const sourceWidth = Math.max(1, Math.round(source.clientWidth * dpr));
        const sourceHeight = Math.max(1, Math.round(source.clientHeight * dpr));
        if (source.width !== sourceWidth || source.height !== sourceHeight) {
          source.width = sourceWidth;
          source.height = sourceHeight;
        }
        paintable.requestPaint();
      } else if (rasterMode) {
        contentDirty = true;
      }
      cellsDirty = true;
    }
    function syncCellGrid() {
      const dpr = output.width / Math.max(output.clientWidth, 1);
      const [cw, ch] = cellSizePx(dpr);
      const cols = Math.max(Math.ceil(output.width / cw), 1);
      const rows = Math.max(Math.ceil(output.height / ch), 1);
      if (cols === cellCols && rows === cellRows) return;
      cellCols = cols;
      cellRows = rows;
      gl.bindTexture(gl.TEXTURE_2D, cellTexture);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        cols,
        rows,
        0,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        null
      );
      gl.bindFramebuffer(gl.FRAMEBUFFER, cellFbo);
      gl.framebufferTexture2D(
        gl.FRAMEBUFFER,
        gl.COLOR_ATTACHMENT0,
        gl.TEXTURE_2D,
        cellTexture,
        0
      );
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      cellsDirty = true;
    }
    const pointer = {
      x: -1e5,
      y: -1e5,
      tx: -1e5,
      ty: -1e5,
      active: 0,
      target: 0
    };
    let time = 0;
    let bgKey = "";
    let bg = [0, 0, 0];
    let colorKey = "";
    let fg = [0.29, 0.87, 0.5];
    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let reducedMotion = motionQuery.matches;
    rebuildAtlas();
    syncCanvasSize();
    function uploadContent() {
      if (!htmlInCanvas || !contentDirty) return;
      contentDirty = false;
      cellsDirty = true;
      gl.bindTexture(gl.TEXTURE_2D, contentTexture);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        source
      );
    }
    function renderCells() {
      if (!cellsDirty) return;
      cellsDirty = false;
      const dpr = output.width / Math.max(output.clientWidth, 1);
      const [cw, ch] = cellSizePx(dpr);
      const u = cellPass.uniforms;
      gl.useProgram(cellPass.program);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, contentTexture);
      gl.uniform1i(u.uContent, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, shapeTexture);
      gl.uniform1i(u.uShapes, 1);
      gl.uniform2f(u.uContentRes, output.width, output.height);
      gl.uniform2f(u.uCellPx, cw, ch);
      gl.uniform1i(u.uGlyphCount, glyphCount);
      gl.uniform1f(u.uContrast, Math.min(Math.max(config.contrast, 0.3), 3));
      gl.uniform1f(u.uExposure, Math.min(Math.max(config.exposure, 0.2), 3));
      gl.uniform1f(u.uThreshold, Math.max(config.threshold, 5e-3));
      gl.uniform3f(u.uBg, bg[0], bg[1], bg[2]);
      gl.bindFramebuffer(gl.FRAMEBUFFER, cellFbo);
      gl.viewport(0, 0, cellCols, cellRows);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    }
    function render() {
      uploadContent();
      if (config.background !== bgKey) {
        bgKey = config.background;
        bg = parseColor2(config.background);
        cellsDirty = true;
      }
      if (config.color !== colorKey) {
        colorKey = config.color;
        fg = parseColor2(config.color);
      }
      rebuildAtlas();
      syncCellGrid();
      renderCells();
      const w = Math.max(output.clientWidth, 1);
      const h = Math.max(output.clientHeight, 1);
      const dpr = output.width / w;
      const [cw, ch] = cellSizePx(dpr);
      const u = mainPass.uniforms;
      gl.useProgram(mainPass.program);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, contentTexture);
      gl.uniform1i(u.uContent, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, cellTexture);
      gl.uniform1i(u.uCells, 1);
      gl.activeTexture(gl.TEXTURE2);
      gl.bindTexture(gl.TEXTURE_2D, atlasTexture);
      gl.uniform1i(u.uAtlas, 2);
      gl.uniform2f(u.uRes, w, h);
      gl.uniform1f(u.uDpr, dpr);
      gl.uniform2f(u.uCellPx, cw, ch);
      gl.uniform2f(u.uGrid, cellCols, cellRows);
      gl.uniform2f(u.uAtlasGrid, atlasCols, atlasRows);
      gl.uniform2f(u.uAtlasPad, atlasPad[0], atlasPad[1]);
      gl.uniform2f(u.uAtlasInner, atlasInner[0], atlasInner[1]);
      gl.uniform1i(u.uGlyphCount, glyphCount);
      gl.uniform2f(u.uPointer, pointer.x, pointer.y);
      gl.uniform1f(u.uActive, pointer.active);
      gl.uniform1f(u.uRadius, Math.max(config.radius, 1));
      gl.uniform1f(u.uSoftness, config.softness);
      gl.uniform1f(u.uColored, config.colored);
      gl.uniform3f(u.uColor, fg[0], fg[1], fg[2]);
      gl.uniform1f(u.uBrightness, Math.min(Math.max(config.brightness, 0.2), 3));
      gl.uniform1f(u.uLegibility, Math.min(Math.max(config.legibility, 0), 1));
      gl.uniform1f(u.uScramble, Math.min(Math.max(config.scramble, 0), 1));
      gl.uniform1f(
        u.uScrambleSpeed,
        Math.min(Math.max(config.scrambleSpeed, 0), 30)
      );
      gl.uniform1f(u.uEdgeWidth, config.edgeWidth);
      gl.uniform1f(u.uEdgeFlicker, Math.min(Math.max(config.edgeFlicker, 0), 1));
      gl.uniform1f(u.uEdgeGlow, Math.min(Math.max(config.edgeGlow, 0), 3));
      gl.uniform1f(u.uEdgeTint, config.edgeTint);
      gl.uniform1f(u.uAberration, Math.max(config.aberration, 0));
      gl.uniform1f(u.uPassthrough, config.passthrough);
      gl.uniform3f(u.uBg, bg[0], bg[1], bg[2]);
      gl.uniform1f(u.uTime, time);
      gl.uniform1f(u.uMaxX, contentMaxX);
      gl.uniform1f(u.uCrisp, reducedMotion || !htmlInCanvas ? 1 : 0);
      gl.uniform1f(u.uLiveReveal, config.liveReveal ? 1 : 0);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, output.width, output.height);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    let raf = 0;
    let lastTime = performance.now();
    let destroyed = false;
    let running = false;
    let visible = true;
    function frame(now) {
      if (destroyed) return;
      if (!visible) {
        running = false;
        return;
      }
      const delta = Math.min((now - lastTime) / 1e3, 1 / 30);
      lastTime = now;
      time += delta;
      const tau = Math.max(config.smoothing, 1e-4);
      const k = reducedMotion ? 1 : 1 - Math.exp(-delta / tau);
      pointer.x += (pointer.tx - pointer.x) * k;
      pointer.y += (pointer.ty - pointer.y) * k;
      pointer.active += (pointer.target - pointer.active) * k;
      render();
      const settled = Math.abs(pointer.tx - pointer.x) < 0.1 && Math.abs(pointer.ty - pointer.y) < 0.1 && Math.abs(pointer.target - pointer.active) < 1e-3;
      const churning = config.scramble > 0 && config.scrambleSpeed > 0 || pointer.active > 1e-3 && config.edgeFlicker > 0;
      if (settled && !contentDirty && (reducedMotion || !htmlInCanvas || !churning)) {
        pointer.x = pointer.tx;
        pointer.y = pointer.ty;
        pointer.active = pointer.target;
        running = false;
        return;
      }
      raf = requestAnimationFrame(frame);
    }
    function start() {
      if (destroyed || running || !visible) return;
      running = true;
      lastTime = performance.now();
      raf = requestAnimationFrame(frame);
    }
    wake = start;
    start();
    function onMotionChange() {
      reducedMotion = motionQuery.matches;
      start();
    }
    motionQuery.addEventListener("change", onMotionChange);
    const observer = createCanvasResizeObserver2(() => {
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
    intersection.observe(output);
    const listenTarget = output.parentElement ?? output;
    const rectCache = createRectCache(output);
    function onPointerMove(event) {
      const rect = rectCache.current;
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      if (pointer.target === 0 && pointer.active < 1e-3) {
        pointer.x = x;
        pointer.y = y;
      }
      pointer.tx = x;
      pointer.ty = y;
      pointer.target = 1;
      start();
    }
    function onPointerLeave() {
      pointer.target = 0;
      start();
    }
    listenTarget.addEventListener("pointermove", onPointerMove, { passive: true });
    listenTarget.addEventListener("pointerleave", onPointerLeave, { passive: true });
    return {
      setOptions(next) {
        next = resolveOptions3(DEFAULTS3, next);
        let changed = false;
        for (const [key, value] of Object.entries(next)) {
          if (typeof value === "function") continue;
          if (config[key] !== value) {
            changed = true;
            break;
          }
        }
        if (!changed) {
          Object.assign(config, next);
          return;
        }
        const prev = {
          cell: config.cell,
          aspect: config.aspect,
          contrast: config.contrast,
          exposure: config.exposure,
          threshold: config.threshold
        };
        Object.assign(config, next);
        if (config.cell !== prev.cell || config.aspect !== prev.aspect || config.contrast !== prev.contrast || config.exposure !== prev.exposure || config.threshold !== prev.threshold) {
          cellsDirty = true;
        }
        start();
      },
      resize() {
        syncCanvasSize();
        start();
      },
      invalidateSource() {
        if (rasterMode) contentDirty = true;
        cellsDirty = true;
        start();
      },
      setReveal(progress, x, y, maxRadius) {
        const p = Math.min(1, Math.max(0, Number(progress) || 0));
        pointer.x = pointer.tx = x;
        pointer.y = pointer.ty = y;
        pointer.active = pointer.target = p > 0 ? 1 : 0;
        if (typeof maxRadius === "number" && maxRadius > 0) {
          config.radius = Math.max(1, maxRadius * p);
        }
        cellsDirty = true;
        start();
      },
      destroy() {
        destroyed = true;
        rectCache.destroy();
        cancelAnimationFrame(raf);
        observer.disconnect();
        intersection.disconnect();
        document.removeEventListener("visibilitychange", syncVisibility);
        motionQuery.removeEventListener("change", onMotionChange);
        listenTarget.removeEventListener("pointermove", onPointerMove);
        listenTarget.removeEventListener("pointerleave", onPointerLeave);
        gl.deleteTexture(contentTexture);
        gl.deleteTexture(cellTexture);
        gl.deleteTexture(shapeTexture);
        gl.deleteTexture(atlasTexture);
        gl.deleteFramebuffer(cellFbo);
        gl.deleteProgram(cellPass.program);
        gl.deleteShader(cellPass.vs);
        gl.deleteShader(cellPass.fs);
        gl.deleteProgram(mainPass.program);
        gl.deleteShader(mainPass.vs);
        gl.deleteShader(mainPass.fs);
        gl.deleteBuffer(quad);
        try {
          const lose = gl.getExtension("WEBGL_lose_context");
          if (lose) lose.loseContext();
        } catch {
        }
        if (nativeHtml) paintable.onpaint = null;
      }
    };
  }

  // web/static/neural/vendor/canvas-ui/src/VHSVanilla.ts
  var canvasDimensionLimits4 = /* @__PURE__ */ new WeakMap();
  function getCanvasPixelRatio4(element, context) {
    const scale = window.visualViewport?.scale || 1;
    const requested = Math.min(window.devicePixelRatio || 1, 2) * scale;
    const width = Math.max(element.clientWidth, 1);
    const height = Math.max(element.clientHeight, 1);
    let maxDimension = 8192;
    if (context) {
      let limit = canvasDimensionLimits4.get(context);
      if (limit === void 0) {
        limit = Math.min(
          maxDimension,
          context.getParameter(context.MAX_TEXTURE_SIZE),
          context.getParameter(context.MAX_RENDERBUFFER_SIZE)
        );
        canvasDimensionLimits4.set(context, limit);
      }
      maxDimension = limit;
    }
    return Math.min(
      requested,
      maxDimension / Math.max(width, height),
      Math.sqrt(16777216 / (width * height))
    );
  }
  function createCanvasResizeObserver3(onResize) {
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
      observe(element, options) {
        observer.observe(element, options);
      },
      unobserve(element) {
        observer.unobserve(element);
      },
      disconnect() {
        disconnected = true;
        observer.disconnect();
        cancelAnimationFrame(frame);
        window.removeEventListener("resize", schedule);
        viewport?.removeEventListener("resize", schedule);
      }
    };
  }
  function isHtmlInCanvasBlocked4() {
    if (typeof navigator === "undefined") return false;
    const platform = navigator.userAgentData?.platform;
    return platform === "Android" || /Android/i.test(navigator.userAgent);
  }
  function prepareHtmlInCanvas4(source, content) {
    if ("content" in source) {
      source.setAttribute("content", "drawable");
      content.setAttribute("drawable", "");
    } else {
      source.setAttribute("layoutsubtree", "");
    }
  }
  var captureBackdrops4 = /* @__PURE__ */ new WeakMap();
  function captureBackdrop4(source) {
    const now = performance.now();
    const cached = captureBackdrops4.get(source);
    if (cached && now - cached.at < 500) return cached.layers;
    const layers = [];
    for (let node = source; node; node = node.parentElement) {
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
    captureBackdrops4.set(source, { at: now, layers });
    return layers;
  }
  function drawHtmlInCanvas4(source, context, content, fillBackdrop = false) {
    if (fillBackdrop) {
      for (const color of captureBackdrop4(source)) {
        context.fillStyle = color;
        context.fillRect(0, 0, source.width, source.height);
      }
    }
    const transform = context.drawElementImage(content, 0, 0);
    const canvas = source;
    if (transform && typeof canvas.updateElementGeometry === "function") {
      canvas.updateElementGeometry(content, { canvasTransform: transform });
    }
  }
  function resolveOptions4(defaults, options) {
    const resolved = {};
    for (const key of Object.keys(options)) {
      const value = options[key];
      resolved[key] = value === void 0 ? defaults[key] : value;
    }
    return resolved;
  }
  var DEFAULTS4 = {
    speed: 0.5,
    wave: 1,
    jitter: 0.25,
    crease: 0.1,
    switching: 0.05,
    switchingHeight: 0.02,
    bloom: 0.4,
    aberration: 2,
    acBeat: 1,
    grain: 0.1,
    scanlines: 0.1,
    vignette: 0,
    barrel: 0,
    saturation: 1,
    exposure: 1,
    resolutionScale: 1
  };
  var VERT2 = `#version 300 es
precision highp float;
layout(location = 0) in vec2 aPos;
out vec2 vUv;
void main () {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`;
  var FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 outColor;
uniform sampler2D uContent;
uniform vec2 uResolution;
uniform float uTime;
uniform float uWave;
uniform float uJitter;
uniform float uCrease;
uniform float uSwitching;
uniform float uSwitchHeight;
uniform float uBloom;
uniform float uAberration;
uniform float uAcBeat;
uniform float uGrain;
uniform float uScanlines;
uniform float uVignette;
uniform float uSaturation;
uniform float uExposure;
uniform float uBarrel;
uniform vec3 uBezel;
uniform float uCreaseNoise;
uniform float uMaxX;

#define PI 3.14159265

float hash (vec2 v) {
  return fract(sin(dot(v, vec2(89.44, 19.36))) * 22189.22);
}

float iHash (vec2 v, vec2 r) {
  float h00 = hash(floor(v * r + vec2(0.0, 0.0)) / r);
  float h10 = hash(floor(v * r + vec2(1.0, 0.0)) / r);
  float h01 = hash(floor(v * r + vec2(0.0, 1.0)) / r);
  float h11 = hash(floor(v * r + vec2(1.0, 1.0)) / r);
  vec2 ip = smoothstep(vec2(0.0), vec2(1.0), mod(v * r, 1.0));
  return (h00 * (1.0 - ip.x) + h10 * ip.x) * (1.0 - ip.y)
    + (h01 * (1.0 - ip.x) + h11 * ip.x) * ip.y;
}

float noise (vec2 v) {
  float sum = 0.0;
  float s = 2.0;
  for (int i = 1; i < 7; i++) {
    sum += iHash(v + vec2(i), vec2(2.0 * s)) / s;
    s *= 2.0;
  }
  return sum;
}

vec4 tape (vec2 p) {
  p.x = clamp(p.x, 0.0005, uMaxX - 0.0005);
  p.y = clamp(p.y, 0.0005, 0.9995);
  return texture(uContent, vec2(p.x, 1.0 - p.y));
}

void main () {
  vec2 uv = vUv;
  if (uv.x > uMaxX) {
    outColor = vec4(0.0);
    return;
  }

  float edgeMask = 1.0;
  if (uBarrel > 0.0) {
    vec2 c = vec2(uv.x / uMaxX, uv.y) * 2.0 - 1.0;
    c *= 1.0 + uBarrel * 0.15 * dot(c, c);
    float m = max(abs(c.x), abs(c.y));
    edgeMask = 1.0 - smoothstep(1.0 - 0.12 * uBarrel, 1.0, m);
    if (edgeMask <= 0.0) {
      outColor = vec4(uBezel, 1.0);
      return;
    }
    uv = vec2((c.x * 0.5 + 0.5) * uMaxX, c.y * 0.5 + 0.5);
  }

  vec2 uvn = uv;
  float t = uTime;

  float lineNoise = 0.0;
  if (uJitter + uCrease + uSwitching > 0.0) {
    lineNoise = noise(vec2(uvn.y * 100.0, t * 10.0));
  }

  if (uWave > 0.0) {
    uvn.x += (noise(vec2(uvn.y, t)) - 0.5) * 0.005 * uWave;
  }
  uvn.x += (lineNoise - 0.5) * 0.01 * uJitter;

  float tcPhase = clamp(
    (sin(uvn.y * 8.0 - t * PI * 1.2) - 0.92) * uCreaseNoise,
    0.0, 0.01
  ) * 10.0 * uCrease;
  float tcNoise = max(lineNoise - 0.5, 0.0);
  uvn.x -= tcNoise * tcPhase;

  float snPhase = smoothstep(max(uSwitchHeight, 1e-4), 0.0, uvn.y) * uSwitching;
  uvn.y += snPhase * 0.3;
  uvn.x += snPhase * ((lineNoise - 0.5) * 0.2);

  vec4 base = tape(uvn);
  vec3 col = base.rgb;
  col *= 1.0 - tcPhase;

  col = mix(col, col.yzx, clamp(snPhase, 0.0, 1.0));

  if (uBloom > 0.0) {
    float px = uAberration / max(uResolution.x, 1.0);
    vec3 bloomSum = vec3(0.0);
    for (int i = -8; i <= 2; i++) {
      vec3 s = tape(uvn + vec2(float(i) * px, 0.0)).rgb;
      if (i >= -4) bloomSum.r += s.r;
      if (i >= -6 && i <= 0) bloomSum.g += s.g;
      if (i <= -2) bloomSum.b += s.b;
    }
    bloomSum *= 0.1;

    col = mix(col, (col + bloomSum) / 1.7, clamp(uBloom, 0.0, 1.0));
  }

  if (uAcBeat > 0.0) {
    col *= 1.0 + clamp(
      noise(vec2(0.0, uv.y + t * 0.2)) * 0.6 - 0.25, 0.0, 0.1
    ) * uAcBeat;
  }

  float g = hash(uv * uResolution + fract(t) * vec2(127.1, 311.7)) - 0.5;
  col += g * uGrain;

  float scan = sin(uv.y * uResolution.y * PI) * 0.5;
  col *= 1.0 - uScanlines * 0.35 * scan;

  vec2 vd = (uv - 0.5) * vec2(uResolution.x / max(uResolution.y, 1.0), 1.0);
  col *= 1.0 - uVignette * smoothstep(0.4, 1.1, length(vd));

  float lum = dot(col, vec3(0.299, 0.587, 0.114));
  col = mix(vec3(lum), col, clamp(uSaturation, 0.0, 2.0));

  col *= uExposure;

  float alpha = max(base.a, clamp(snPhase + tcPhase, 0.0, 1.0));

  if (uBarrel > 0.0) {
    col = mix(uBezel, col, edgeMask);
    alpha = 1.0;
  }
  outColor = vec4(col, alpha);
}`;
  function createVHS(elements, options = {}) {
    const config = { ...DEFAULTS4, ...resolveOptions4(DEFAULTS4, options) };
    const { source, content, output } = elements;
    const gl = output.getContext("webgl2", {
      alpha: true,
      depth: false,
      stencil: false,
      antialias: false,
      premultipliedAlpha: false
    });
    if (!gl || gl.isContextLost()) return null;
    const sourceCtx = source.getContext("2d");
    const paintable = source;
    const nativeHtml = Boolean(
      !isHtmlInCanvasBlocked4() && source.contains(content) && sourceCtx && typeof sourceCtx.drawElementImage === "function" && typeof paintable.requestPaint === "function"
    );
    const rasterMode = !nativeHtml && Boolean(elements.raster);
    const htmlInCanvas = nativeHtml || rasterMode;
    if (nativeHtml) prepareHtmlInCanvas4(source, content);
    let contentDirty = false;
    let wake = () => {
    };
    if (nativeHtml) {
      paintable.onpaint = () => {
        try {
          sourceCtx.reset();
          drawHtmlInCanvas4(source, sourceCtx, content);
          contentDirty = true;
          wake();
        } catch {
        }
      };
    }
    function compile(type, text) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        console.error("VHS shader error:", gl.getShaderInfoLog(shader));
      }
      return shader;
    }
    const vertexShader = compile(gl.VERTEX_SHADER, VERT2);
    const fragmentShader = compile(gl.FRAGMENT_SHADER, FRAG);
    const program = gl.createProgram();
    gl.attachShader(program, vertexShader);
    gl.attachShader(program, fragmentShader);
    gl.linkProgram(program);
    const uniforms = {};
    const count = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS);
    for (let i = 0; i < count; i++) {
      const info = gl.getActiveUniform(program, i);
      uniforms[info.name] = gl.getUniformLocation(program, info.name);
    }
    const quad = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
      gl.STATIC_DRAW
    );
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    const contentTexture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, contentTexture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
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
      new Uint8Array([0, 0, 0, 0])
    );
    let contentMaxX = 1;
    let bezel = [0, 0, 0];
    const bezelProbe = document.createElement("canvas");
    bezelProbe.width = bezelProbe.height = 1;
    const bezelCtx = bezelProbe.getContext("2d", { willReadFrequently: true });
    function syncBezelColor() {
      if (!bezelCtx) return;
      let el = content;
      while (el) {
        const bg = getComputedStyle(el).backgroundColor;
        if (bg && bg !== "transparent") {
          bezelCtx.clearRect(0, 0, 1, 1);
          bezelCtx.fillStyle = bg;
          bezelCtx.fillRect(0, 0, 1, 1);
          const [r, g, b, a] = bezelCtx.getImageData(0, 0, 1, 1).data;
          if (a > 0) {
            bezel = [r / 255, g / 255, b / 255];
            return;
          }
        }
        el = el.parentElement;
      }
      bezel = [0, 0, 0];
    }
    function syncCanvasSize() {
      const baseDpr = getCanvasPixelRatio4(output, gl);
      const dpr = baseDpr * Math.max(0.2, Math.min(1, config.resolutionScale ?? 1));
      const width = Math.max(1, Math.round(output.clientWidth * dpr));
      const height = Math.max(1, Math.round(output.clientHeight * dpr));
      if (output.width !== width || output.height !== height) {
        output.width = width;
        output.height = height;
      }
      contentMaxX = Math.min(
        1,
        Math.max(0.05, content.clientWidth / Math.max(output.clientWidth, 1))
      );
      if (nativeHtml) {
        const sourceWidth = Math.max(1, Math.round(source.clientWidth * dpr));
        const sourceHeight = Math.max(1, Math.round(source.clientHeight * dpr));
        if (source.width !== sourceWidth || source.height !== sourceHeight) {
          source.width = sourceWidth;
          source.height = sourceHeight;
        }
        paintable.requestPaint();
      } else if (rasterMode) {
        contentDirty = true;
      }
    }
    syncCanvasSize();
    syncBezelColor();
    function uploadContent() {
      if (!htmlInCanvas || !contentDirty) return;
      contentDirty = false;
      syncBezelColor();
      gl.bindTexture(gl.TEXTURE_2D, contentTexture);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        source
      );
    }
    let time = 0;
    const fract = (x) => x - Math.floor(x);
    const hash2 = (x, y) => fract(Math.sin(x * 89.44 + y * 19.36) * 22189.22);
    const smooth01 = (x) => x * x * (3 - 2 * x);
    function iHashCpu(vx, vy, r) {
      const fx = Math.floor(vx * r);
      const fy = Math.floor(vy * r);
      const h00 = hash2(fx / r, fy / r);
      const h10 = hash2((fx + 1) / r, fy / r);
      const h01 = hash2(fx / r, (fy + 1) / r);
      const h11 = hash2((fx + 1) / r, (fy + 1) / r);
      const ix = smooth01(fract(vx * r));
      const iy = smooth01(fract(vy * r));
      return (h00 * (1 - ix) + h10 * ix) * (1 - iy) + (h01 * (1 - ix) + h11 * ix) * iy;
    }
    function noiseCpu(vx, vy) {
      let sum = 0;
      let s = 2;
      for (let i = 1; i < 7; i++) {
        sum += iHashCpu(vx + i, vy + i, 2 * s) / s;
        s *= 2;
      }
      return sum;
    }
    function render() {
      uploadContent();
      gl.useProgram(program);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, contentTexture);
      gl.uniform1i(uniforms.uContent, 0);
      gl.uniform2f(uniforms.uResolution, output.width, output.height);
      gl.uniform1f(uniforms.uTime, time);
      gl.uniform1f(uniforms.uWave, Math.max(config.wave, 0));
      gl.uniform1f(uniforms.uJitter, Math.max(config.jitter, 0));
      gl.uniform1f(uniforms.uCrease, Math.max(config.crease, 0));
      gl.uniform1f(uniforms.uSwitching, Math.max(config.switching, 0));
      gl.uniform1f(uniforms.uSwitchHeight, Math.max(config.switchingHeight, 0));
      gl.uniform1f(uniforms.uBloom, config.bloom);
      const dpr = output.width / Math.max(output.clientWidth, 1);
      gl.uniform1f(uniforms.uAberration, Math.max(config.aberration, 0) * dpr);
      gl.uniform1f(uniforms.uAcBeat, Math.max(config.acBeat, 0));
      gl.uniform1f(uniforms.uGrain, Math.max(config.grain, 0));
      gl.uniform1f(uniforms.uScanlines, Math.max(config.scanlines, 0));
      gl.uniform1f(uniforms.uVignette, Math.max(config.vignette, 0));
      gl.uniform1f(
        uniforms.uBarrel,
        nativeHtml ? Math.max(config.barrel, 0) : 0
      );
      gl.uniform3f(uniforms.uBezel, bezel[0], bezel[1], bezel[2]);
      gl.uniform1f(uniforms.uCreaseNoise, noiseCpu(time, time));
      gl.uniform1f(uniforms.uSaturation, config.saturation);
      gl.uniform1f(uniforms.uExposure, Math.max(config.exposure, 0));
      gl.uniform1f(uniforms.uMaxX, contentMaxX);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, output.width, output.height);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    let raf = 0;
    let lastTime = performance.now();
    let destroyed = false;
    let running = false;
    let visible = true;
    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let reducedMotion = motionQuery.matches;
    function frame(now) {
      if (destroyed) return;
      if (!visible) {
        running = false;
        return;
      }
      const delta = Math.min((now - lastTime) / 1e3, 1 / 30);
      lastTime = now;
      if (!reducedMotion) time += delta * config.speed;
      render();
      if (reducedMotion && !contentDirty) {
        running = false;
        return;
      }
      raf = requestAnimationFrame(frame);
    }
    function start() {
      if (destroyed || running || !visible) return;
      running = true;
      lastTime = performance.now();
      raf = requestAnimationFrame(frame);
    }
    wake = start;
    start();
    function onMotionChange() {
      reducedMotion = motionQuery.matches;
      start();
    }
    motionQuery.addEventListener("change", onMotionChange);
    const observer = createCanvasResizeObserver3(() => {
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
    intersection.observe(output);
    return {
      setOptions(next) {
        next = resolveOptions4(DEFAULTS4, next);
        if (!Object.entries(next).some(
          ([key, value]) => config[key] !== value
        ))
          return;
        const resChanged = config.resolutionScale !== next.resolutionScale;
        Object.assign(config, next);
        if (resChanged) syncCanvasSize();
        start();
      },
      resize() {
        syncCanvasSize();
        start();
      },
      invalidateSource() {
        if (rasterMode) contentDirty = true;
        start();
      },
      destroy() {
        destroyed = true;
        cancelAnimationFrame(raf);
        observer.disconnect();
        intersection.disconnect();
        document.removeEventListener("visibilitychange", syncVisibility);
        motionQuery.removeEventListener("change", onMotionChange);
        gl.deleteTexture(contentTexture);
        gl.deleteProgram(program);
        gl.deleteShader(vertexShader);
        gl.deleteShader(fragmentShader);
        gl.deleteBuffer(quad);
        try {
          const lose = gl.getExtension("WEBGL_lose_context");
          if (lose) lose.loseContext();
        } catch {
        }
        if (nativeHtml) paintable.onpaint = null;
      }
    };
  }

  // web/static/neural/vendor/canvas-ui/src/index.ts
  globalThis.CanvasUI = { createParticleScroll, createParticleSelect, createDecryptReveal, createVHS };
})();
