# Canvas UI provenance (Adminbot vendored adapters)

- **Upstream:** Canvas UI — https://github.com/DavidHDev/canvas-ui
- **Pinned revision:** `004b8332a4cc63b49a0d56c62a5f34e1245c75ee` (upstream checkout
  used for the local comparison at `/tmp/opencode/canvas-ui`, commit `004b833`).
- **License:** MIT + Commons Clause v1.0 (`LICENSE.md`, preserved verbatim).
  Components are used as part of the Adminbot application; the upstream
  components themselves are not sold, sublicensed or redistributed separately.
- **Upstream sources preserved unmodified:** `original/VHSVanilla.ts`,
  `original/ParticleScrollVanilla.ts`, `original/DecryptRevealVanilla.ts`,
  `original/ParticleSelectVanilla.ts`.

## Local compatibility patch (`src/`)

Only minimal adapter hooks were added; original shaders and algorithms remain
intact (glyph renderer/scramble, particle sampling/trajectory/settle, VHS
GLSL shader, select morph):

- `src/VHSVanilla.ts`: optional `raster` source mode (safe pre-rendered local
  source canvas instead of HTML-in-Canvas when unavailable), optional
  `coverAlpha` is not used here, `invalidateSource()` to mark the raster source
  dirty without recreating the WebGL context, and `resolutionScale` for
  automatic per-layer GPU budget adaptation. Original GLSL fragment/vertex
  shaders, wave/jitter/crease/switching/bloom/aberration/acBeat/grain/scanlines
  math and time phase are unchanged.
- `src/ParticleScrollVanilla.ts`: optional `raster` source, local `metrics()`
  for the real Adminbot scroller, explicit `rowTarget(docRowY)` for the
  viewport-fixed frontier, `coverAlpha` (raster source alpha mask keeps
  sensitive/interactive DOM holes transparent while covering safe surfaces),
  `poke()`/`invalidateSource()`. Original particle vertex/fragment shaders,
  row progress/settle/stagger/spread/swirl physics and trail blending unchanged.
- `src/DecryptRevealVanilla.ts`: optional `raster` source and explicit
  `setReveal(progress, x, y, maxRadius)` + `invalidateSource()` so navigation
  progress drives the original distance field/ring/glyph shader without
  synthetic pointer events. Original glyph atlas, scramble, colour fringe and
  reveal math unchanged.
- `src/ParticleSelectVanilla.ts`: Adminbot adapter patch retained from prior
  corrective work (20 hunks in `evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.patch`:
  option-group headings, layout/wrapping CSS, native-select hit/disabled/empty
  behavior, stage wrapper and widened trigger hit area). The original
  trigger/menu morph, particle trajectory, sampling and accessibility engine
  are preserved; Adminbot mounts it from `neural-console.js` on real native
  `<select>` controls through the existing enhancer.

## Build

Reproducible bundle command (project root; esbuild 0.28.2 via npx cache):

```bash
npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts \
  --bundle --format=iife --legal-comments=none \
  --outfile=web/static/neural/vendor/canvas-ui.js
```

Output: `web/static/neural/vendor/canvas-ui.js` (IIFE, global `CanvasUI`).

## Data/geometry inputs at runtime

- **VHS:** `neural-scene.js::_collectVhsGeometry` + `_drawVhsSignal` supply a
  low-resolution safe raster built from live viewport geometry of neutral
  panels/frames/headings/brain window and thread-like hatching. No DOM text,
  sensitive fields, logs, dialogs or full-page snapshot enters the shader.
- **Particle Scroll:** real `main.scroll-area` scroller metrics + viewport-fixed
  frontier; source is a prewarmed local safe cache of visible/long-section-safe
  blocks/children (html2canvas clone with sensitive selectors excluded and
  transparent holes), with an immediate safe geometry fallback; original
  renderer samples real pixels.
- **Decrypt Reveal:** local semantic card/section/panel target; immediate safe
  structural raster fallback plus early bounded safe snapshot refinement; no
  full-page/root capture.
- **Particle Select:** native `<select>` options/optgroups/disabled state from
  DOM; real change dispatched after selection.
