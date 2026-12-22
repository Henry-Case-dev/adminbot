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
  viewport-fixed frontier, `coverAlpha` (R04-01 content-shape mode: only
  assembled glyph/content pixels are painted; transparent gaps/rounded
  corners/glass remain native; dispersion lives in a bounded content-hashed
  core with both boundaries returning to the source image and particles
  cross-fading out under the assembled pass), `poke()`/`invalidateSource()`.
  Original particle physics/trajectory and non-raster shader path are
  retained; the raster adapter mode is the only changed fragment/point branch.
- `src/DecryptRevealVanilla.ts`: optional `raster` source, `liveReveal`
  (opaque cipher outside, transparent revealed area inside so exact live DOM
  shows through), explicit `setReveal(progress, x, y, maxRadius)` and
  `invalidateSource()` so navigation progress drives the original distance
  field/ring/glyph shader without synthetic pointer events. Original glyph
  atlas, scramble, colour fringe and reveal math unchanged.
- `src/ParticleSelectVanilla.ts`: Adminbot adapter patch retained from prior
  corrective work (option-group headings, layout/wrapping CSS, native-select
  hit/disabled/empty behavior, stage wrapper and widened trigger hit area).
  Corrective-04 adds minimal hooks: `overlay` geometry (menu over the supplied
  trigger/surface rect with occlusion disabled), `passive` decorative-mirror
  mode (no own focus/roles/pointer listeners), `relayout()` recomputation on
  scroll/visualViewport/orientation/trigger height changes, viewport-edge
  width shifting, and highlight clamping when dynamic options change. The
  original trigger/menu morph, particle trajectory, sampling and accessibility
  engine are preserved; Adminbot mounts it from `neural-console.js` on real
  native `<select>` controls and as a passive mirror of `#scope-panel`.

## Build

Reproducible bundle command (project root; esbuild 0.28.2 via npx cache):

```bash
npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts \
  --bundle --format=iife --legal-comments=none \
  --outfile=web/static/neural/vendor/canvas-ui.js
```

Output: `web/static/neural/vendor/canvas-ui.js` (IIFE, global `CanvasUI`).

## R05B-SCROLL adapter patch (release 2.58.375 lineage)

- `src/ParticleScrollVanilla.ts`: `rowTarget` mode now keeps only the visible
  document-row window (plus source margin for lag/fallout), maps progress by
  absolute row number with incoming rows initialized at the current target,
  speed-limits catch-up and rebuilds on density changes; the standard
  no-`rowTarget` path is preserved unchanged. Base shader uses the already
  computed document `cell`/`d`/`p` in the alpha-mask branch (no fractional
  scroll remainder loss), both passes keep an 18% reference-shape floor
  (`mix(0.18, 1.0, smoothstep(0.86, 0.995, ...))`), and render invokes the
  optional `onFrameConfirmed(frameId, info)` adapter callback only after the
  frame layers were drawn (with explicit upload/context error reports).
- SCROLL addendum §2.2: the adapter now carries one real
  `ParticleScrollPreparedFrame` snapshot per animation frame from `beforeFrame`
  through `render`, `rowTarget`, texture sampling, both WebGL passes and
  `onFrameConfirmed` (`null`/`no-frame`/`prepare`/`upload`/`context` error
  paths). The shader maps the anchored content surface via `surfaceDocTop` and
  the readable pass has no `uLag` (only scattered particles drift);
  `IntersectionObserver` observes the scroll host (`content`) instead of the
  moving output canvas so a fast jump never pauses the engine before the next
  prepared surface is installed.
- `web/static/neural/neural-scene.js`: R05B adds two-zone edge geometry
  (`scrollZones/scrollStrength/touchesZone`), spatial final-target index
  (`indexTextParts`, 128px segments), separate `_fxRuns` fast transparent
  raster WeakMap + LRU, observed Range line rects in Canvas2D fast capture,
  per-node/per-role targets (`fx:<id>:<role>`; text/line/fill/graphic/SVG
  shapes/safe allowlisted canvases/ASCII), anchored absolute content surface,
  `layoutRevision` and `sameScrollFrame`, confirmed split masks with
  epoch/generation/frame checks, limited heavy-capture retry, and settle
  quiet/ease/hard deadlines (130ms / 220ms / 500ms). No secrets or private
  text enter raster/diagnostics.
- Rebuilt from `src/index.ts` with the documented reproducible esbuild command.
- Built `web/static/neural/vendor/canvas-ui.js` SHA-256:
  `486b79ba0b5f9bafbe3198c5d58a66313e671101da49ba5de43d43007c4c4d9c` (repeat from clean `src/`: byte-identical `486b79ba0b5f9bafbe3198c5d58a66313e671101da49ba5de43d43007c4c4d9c`).

## Data/geometry inputs at runtime

- **VHS:** `neural-scene.js::_prepareVhsField` + `_drawVhsSignal` supply a
  low-resolution safe raster from the live Thread background canvas (copied
  same-tick into an offscreen buffer at VHS cadence) plus thread-like hatching
  and interference. No DOM walk/snapshot, text, sensitive fields, logs,
  dialogs, private data or VHS canvas itself enters the shader; unavailable or
  lost fields fall back to the safe procedural signal.
- **Particle Scroll (R05B):** real `main.scroll-area` scroller metrics with
  two edge zones (`scrollZones/scrollStrength/touchesZone`) driven by explicit
  `rowTarget`; final targets (labels, icons, real lines/control outlines,
  fills, switches, heat cells/legend, SVG shapes, ASCII and allowlisted safe
  chart/graph canvases) are indexed in 128px document segments
  (`indexTextParts`, `_fxIndex`). Each node/role gets a synchronized
  transparent Canvas2D raster built from measured `Range.getClientRects`
  lines and computed fill/border/SVG/pseudo geometry (`_fxRuns` WeakMap + LRU)
  and a bounded heavy **html2canvas `scrollParts` per-layer snapshot** via
  `NeuralVendor.snapshot` (sensitive inputs, secret/price fields, private
  logs/prompts/errors, dialogs and arbitrary canvases stay native/ignored).
  The output canvas is an absolute content-coordinate surface anchored inside
  `main.scroll-area` (no `scrollHeight` change); native layer masks are split
  by role and applied only after `onFrameConfirmed`, checked against
  epoch/generation/layout/frame geometry. Prewarm heavy snapshots runs only
  while the scroller is settled; every cache insert path enforces the shared
  3,600,000 px cap (heavy <=14 blocks).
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
`plans/features/admin-ui-r2-corrective-03/evidence/provenance/` for
VHS/Scroll/Decrypt and by the corrective-04 cumulative patch
`plans/features/r04-03/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r0403.patch`
(full diff `original -> src`; hashes for patches, src and built bundles are in
`plans/features/r04-03/evidence/provenance/SHA256SUMS.txt`). Corrective-03's
ParticleSelect patch is historical and no longer matches current src. Earlier
corrective-02 patches under
`plans/features/admin-ui-r2-corrective-02/evidence/provenance/` are historical
and no longer match current src for these files.

| Patch | SHA-256 |
|---|---|
| `canvas-ui-DecryptRevealVanilla.ts.c03.patch` | `bcdd9c8f9ec345898ca9af7b9884b355464fcd96a93b2ec00bb6b3f73958051e` |
| `canvas-ui-ParticleScrollVanilla.ts.c03.patch` | `b8e5e32ba6e46aaf8ef79c1f73d336a4d8f390419f9c6e105c0f8d813ce56a96` |
| `canvas-ui-ParticleSelectVanilla.ts.c03.patch` | `1d5970c5ff10680933a2bd84b33dcb5afa12ebf3b6923325906779f3ef286134` (historical round-1; superseded) |
| `canvas-ui-VHSVanilla.ts.c03.patch` | `8c2d202c95c3a6f5d58ab668d6064502e907566ab5152852784ece08678e5aa2` |

R04-01 additive adapter: `ParticleScrollVanilla.ts` applies content-shape
rendering in the `coverAlpha` raster mode (bounded dispersion core, smooth
assembled/particle cross-fade, per-document-cell breakup) and an
`uAlphaMask` uniform in the point pass; `original/ParticleScrollVanilla.ts`
remains untouched. The cumulative `original -> src` patch and hashes are in
`plans/features/r04-01/evidence/provenance/`
(`canvas-ui-ParticleScrollVanilla.ts.r04.patch`, `SHA256SUMS.txt`).

| `canvas-ui.js` (R04-01 build, standalone, historical) | `b73a983b28c19da8d2084a08668f40bea38c8da3ddd0d4cd7f364df3e74e76df` |

## Corrective-04 provenance patches and hashes (ParticleScroll + ParticleSelect)

| File | SHA-256 |
|---|---|
| `canvas-ui-ParticleScrollVanilla.ts.r04.patch` | `c54901207de728641689511692f19e0d0e948ae6b3a4dd570049375765116dac` |
| `canvas-ui-ParticleSelectVanilla.ts.r0403.patch` | `f1c8ffa2f89bce201001c8090efd95ab02c48368f123fdb642d9c554b88e376e` |
| `web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts` | `b191ad647a7f6a21ab6a6d9ad2574cc94ebd2e38133855eae3dc93eb1d7b4190` |
| `web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts` | `20be1947b206cd73d4ea13be80047962bb324379ff99a973861ab6a1cf84a287` |
| `web/static/neural/vendor/canvas-ui.js` (combined R04-01+R04-03 build output) | `9cfcc7a8ab048d70d7ea6ff9cb3c2f76def060886845e76e77b2a6d3014bd782` |
| `web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts` (upstream, unchanged) | `20535090c8df9446308da64faac67fb5715c9a2cbfff0925f6d035021440e682` |
| `web/static/neural/vendor/canvas-ui/original/ParticleScrollVanilla.ts` (upstream, unchanged) | `3c361a3705d295d6186a0de4b81f9e993627e5033a4f300304b189f7becf65cc` |

Rebuilding with the documented esbuild 0.28.2 command produces the
byte-identical combined `canvas-ui.js` hash above (both the R04-01
ParticleScroll and R04-03 ParticleSelect adapter patches are present in
`src/`). The corrective-03 ParticleSelect patch remains as a historical
round-1 record; its hash no longer equals the current adaptive source.

Verification (run from repo root or a temp copy): `diff -u original/<f>.ts
src/<f>.ts` equals the patch body; `patch -p0 -R -i <patch>` on a copy of
`src/` reproduces `original/`; rebuilding with the documented esbuild command
produces a byte-identical `canvas-ui.js` (sha256 above). Patch bodies are `diff -u original src` with trailing whitespace trimmed from blank context lines so `git diff --check` stays clean; forward/reverse `patch -p0` still reproduces exact src/original bytes.

## R05-FX provenance (Particle Select surface-only scope mirror)

Cumulative `original -> src` adapter patch for `ParticleSelectVanilla.ts`
preserves the upstream trigger/menu morph, particle sampling/physics and
native `<select>` behavior. It adds the minimal `surfaceOnly`
(`overlay: true && passive: true`) branch used by the real `#scope-panel`
mirror:

- no own panel replica/frame/background/duplicated text is rendered
  (`drawReplica` returns null, panel pass disabled, native HTML-in-Canvas path
  disabled for this decorative mode);
- particle homes are restricted to the active row `focusRect` supplied by the
  console adapter (clamped to the panel viewport, origin/top clamp follow the
  focus rect so particles stay on the active row);
- `setFocusRect()`/`pulse()` expose short surface particle bursts following the
  hovered/keyboard/selected row; close is immediate/transparent; relayout
  recomputes geometry after panel scroll/resize/move/filter;
- `copyScopePopupStyle` is transparent/surface-only and the real DOM menu owns
  its opaque base, search, secondary lines, selected mark and focus.

| File | SHA-256 |
|---|---|
| `plans/features/r05-fx/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r05.patch` | `669a3e9657dc54fce4b270389237c1fdb50bc433628637a60d01375f89931bb2` |
| `web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts` | `e9225a02a6b343923df2e6e35f65ba07926b0abcb680976be4229113394e20f5` |
| `web/static/neural/vendor/canvas-ui.js` (R05 rebuild, includes R04-01+R04-03+R05) | `9e9cbcac9669d0bb34367e6479d9616fdc96b57dff17c45eaaf711705ec3205f` |
| `web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts` (upstream, unchanged) | `20535090c8df9446308da64faac67fb5715c9a2cbfff0925f6d035021440e682` |

Rebuild command: `npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts --bundle --format=iife --legal-comments=none --outfile=web/static/neural/vendor/canvas-ui.js` (esbuild 0.28.2; byte-identical verified by `plans/features/r05-fx/evidence/scripts/verify_provenance_r05.py`). Historical R04-01/R04-03 patch files remain as round records; the R05 patch is the current cumulative `original -> src` for ParticleSelect.

Release 2.58.375 (R05-RELEASE) integrates the same cumulative R04-01 ParticleScroll + R04-03/R05 ParticleSelect adapter sources and the R04-02 ascii.rest heartbeat adapter; esbuild 0.28.2 rebuilds both `canvas-ui.js` and `ascii-rest.js` byte-identically (combined hashes above; ascii.rest hash in its own PROVENANCE.md). Upstream `original/` files and both licenses remain unchanged.

## R05B-SELECT provenance (Particle Select opening/landing/geometry corrective)

Cumulative `original -> src` adapter patch for `ParticleSelectVanilla.ts`
preserves upstream behavior and prior R04-03/R05 adapters; R05B-SELECT adds
the corrective geometry and lifecycle changes from spec §4:

- `measure()` overlay branch honors `config.side` (top/bottom) for passive
  open-side placement; `origin()` in `surfaceOnly` mode starts along the
  requested edge of the visible area; `evaluate()` MODE_IN keeps the
  upstream clamp only for the ordinary trigger path (surfaceOnly no longer
  returns 70% vertically at trajectory completion);
- optional technical `onOpenComplete` callback fires once on the
  `opening -> open` transition (in `step`/`finishOpen`) and on no-motion open,
  and is suppressed for `pulse()` local row reactions;
- `closeMenu()` in `surfaceOnly` mode performs immediate tail-free cleanup
  (cancel rAF, hide host/output, clear renderer) without delaying the actual
  pick; `relayout()` preserves the opening phase/elapsed time when the
  passive surface size changes;
- passive starts distribute delays by distance to the target row and use a
  reduced particle intensity; `setFocusRect()` during opening recalculates
  instead of replaying the full opening from the beginning.

| File | SHA-256 |
|---|---|
| `plans/features/r05b-select/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r05b.patch` | 0bea29d57d38a9b9475d83efae2d0c743e7198cfd14c556aae97c932f0b06caf |
| `web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts` | fff2da7d41f3b8b679bbf6cc9f7dc5b0cf274dc9fe5db1b3a8d01171dfe4cc7a |
| `web/static/neural/vendor/canvas-ui.js` (R05B rebuild, includes R04-01+R04-03+R05+R05B) | fa6136abe80f6deec4e4db02e0acd419d473a6fed11db6c00d451d3adfecb547 |
| `web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts` (upstream, unchanged) | 20535090c8df9446308da64faac67fb5715c9a2cbfff0925f6d035021440e682 |

Rebuild command: `npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts --bundle --format=iife --legal-comments=none --outfile=web/static/neural/vendor/canvas-ui.js` (esbuild 0.28.2; byte-identical verified by `plans/features/r05b-select/evidence/scripts/verify_provenance_r05b.py`). Earlier R05-FX provenance hashes above are historical records and are superseded for the current `src/` and bundle.

## R05B integration provenance (release 2.58.377)

The R05B-SCROLL and R05B-SELECT source adapters were merged together and
`canvas-ui.js` was rebuilt from the merged `src/` with the documented esbuild
0.28.2 command (never hand-merged or hand-edited); a repeat rebuild is
byte-identical. The R05B-SELECT hash above is the branch-only build record;
the combined hash below is the canonical release 2.58.377 build output.

| File | SHA-256 |
|---|---|
| `web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts` (R05B-SCROLL) | `5d0fcf10a53cbe7a9c95180788f9e4438845b3f85df9081887670b91388129f1` |
| `web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts` (R05B-SELECT) | `fff2da7d41f3b8b679bbf6cc9f7dc5b0cf274dc9fe5db1b3a8d01171dfe4cc7a` |
| `web/static/neural/vendor/canvas-ui.js` (combined R04-01+R04-03+R05+R05B build output) | `0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545` |

Release 2.58.377 round-2 scroll performance fix: the raster content texture
uses `LINEAR` minification and no longer calls `generateMipmap` on every source
upload/initial 1x1 setup; the adapter raster surface is sampled at its native
size and the shader/particle behavior is unchanged. Rebuilt from `src/` with
the documented esbuild 0.28.2 command (repeat byte-identical). The previous
combined hash `7e0ffe79154439323acd7fa6180a81c05b166b770f9c237d8912df889fe01003`
is superseded for the current release candidate.
