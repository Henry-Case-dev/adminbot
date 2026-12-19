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
- `src/DecryptRevealVanilla.ts`: optional `raster` source, `liveReveal`
  (opaque cipher outside, transparent revealed area inside so exact live DOM
  shows through), explicit `setReveal(progress, x, y, maxRadius)` and
  `invalidateSource()` so navigation progress drives the original distance
  field/ring/glyph shader without synthetic pointer events. Original glyph
  atlas, scramble, colour fringe and reveal math unchanged.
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
  frontier; each visible/long-section block gets a bounded local **html2canvas
  safe content snapshot via `NeuralVendor.snapshot`** (real DOM text/card/table
  raster, per-block only, never a full-page/root capture; sensitive inputs,
  secret/price fields, private logs/prompts/errors, dialogs and live inner
  canvases are transparent/native holes). Until that async snapshot arrives a
  lightweight live-DOM text-shape fallback paints real surfaces and actual
  wrapped text glyphs, never synthetic skeleton bars. Prewarm runs only while
  the scroller is settled (never inside the scroll handler/rAF); every cache
  insert path enforces <=14 blocks and <=3,600,000 px. Memory lists, table/form
  blocks and graph cards (card frame/header/text) participate; inner graph
  canvases stay native.
- **Decrypt Reveal:** local semantic card/section/panel/table/form/service
  blocks composed with one shared clock/duration; tall tables/forms are
  accepted as visible-portion targets (viewport-clipped, no whole-block skip);
  Shop storefront and model connection modal blocks participate; immediate
  safe structural raster fallback plus native input holes; scroll cancels
  active decrypt masks synchronously so Scroll owns the frontier alone.
- **Particle Select:** native `<select>` options/optgroups/disabled state from
  DOM; real change dispatched after selection.

## Corrective-03 provenance patches and hashes

Current `src/` adapters are reproduced against unmodified `original/` by the
cumulative corrective-03 patches in
`plans/features/admin-ui-r2-corrective-03/evidence/provenance/`
(`web/static/neural/vendor/canvas-ui/src/<name>.ts` each has
`canvas-ui-<name>.ts.c03.patch`; hashes for patches, src and built bundles are
in `SHA256SUMS.txt`). Earlier corrective-02 patches under
`plans/features/admin-ui-r2-corrective-02/evidence/provenance/` are historical
and no longer match current src for these files; the corrective-03 patches are
full diffs `original -> src`.

| Patch | SHA-256 |
|---|---|
| `canvas-ui-DecryptRevealVanilla.ts.c03.patch` | `3f6f883bcb39746822606e9a665f9c23eb057fc1dba5815d2f21c7c1f09b488d` |
| `canvas-ui-ParticleScrollVanilla.ts.c03.patch` | `a220bb8d353f43b9cbec30e3e94167f3b236f6b817b9741ac90137dafda106f3` |
| `canvas-ui-ParticleSelectVanilla.ts.c03.patch` | `116f74d1bcd4cfb541a205547f48f785987bb3b9f41ed7ba5b3055beef21095a` |
| `canvas-ui-VHSVanilla.ts.c03.patch` | `4b1f53964704a086f10ec7e93a593d838932457df9e94470e4fc2ed2f13d1266` |
| `canvas-ui.js` (build output) | `90908aeaacd4c4f7c3e16d605bb75eaed05684a5b8a63fcf58c194a8fd8202d8` |

Verification (run from repo root or a temp copy): `diff -u original/<f>.ts
src/<f>.ts` equals the patch body; `patch -p0 -R -i <patch>` on a copy of
`src/` reproduces `original/`; rebuilding with the documented esbuild command
produces a byte-identical `canvas-ui.js` (sha256 above).
