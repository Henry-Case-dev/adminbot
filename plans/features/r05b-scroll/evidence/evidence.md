# R05B-SCROLL evidence (addendum §2)

- Base: `5d97fe2082bb327985b518dfdc71a491b6fec9f8` (`release/2.58.375-r05`)
- Branch: `feature/r05b-scroll`
- Prior SCROLL commits: `52d8859f55d6fce104bfc5a78d4b3089f8de9f5a` (product+tests),
  `7430ce3bdc29ab3c9a4b0a9a64914a0b5e1a9217` (evidence).
- Addendum product+tests commit: `c27cfa4f28e1a203903ee2ebf68ad56466095c45`.
- Vendor bundle: `web/static/neural/vendor/canvas-ui.js`
  SHA-256 `486b79ba0b5f9bafbe3198c5d58a66313e671101da49ba5de43d43007c4c4d9c`
  rebuilt twice from clean `src/` with the documented command (byte-identical).

## Changes (addendum §2)

- §2.1 complete graphics/layer coverage: `FX_PRIVATE` keeps only real
  sensitive/private holes while public ASCII, allowlisted safe canvases and
  SVG shape layers participate; generic traversal collects per-node/per-role
  targets `fx:<stableId>:<text|line|fill|graphic>` (no hardcoded card demo
  cases). Inline phrasing merges/mixed labels keep own text; each SVG shape
  owns fill and/or stroke; safe canvases are only
  `[data-fx-safe-canvas]`, `.keys-chart canvas`, `.cognition-graph canvas:not(.cog-fx)`;
  arbitrary canvases remain ignored. New fast rasterizers cover measured text
  parts with real baseline + decoration, ASCII live text, border/outline lines,
  solid/linear/radial fills, inset shadows and pseudo shapes, SVG shape
  fill/stroke, and safe canvas snapshots, with alpha coverage grids and
  unmasked computed-style capture. Heavy `scrollParts` snapshots support
  per-layer clone (`fxLayer`/`fxTextAll`), remove all layer masks in clone,
  fix html2canvas font-metric measurement under Tailwind preflight, and
  dynamically align text snapshots vertically to the fast/native baseline
  (no hardcoded pixel offset).
- §2.2 layout/frame/anchor contract: `ParticleScrollPreparedFrame` carries one
  geometry snapshot (`top/left/width/height/dpr`, absolute content surface
  `surfaceWidth/Height/DocTop`, host, epoch, `layoutRevision`, source/masks)
  from `beforeFrame` through render/texture/both WebGL passes/`rowTarget`/confirm.
  `layoutRevision` bumps on geometry/font/theme/route/data/invalidation; reuse
  only on `sameScrollFrame`; stale renders/masks are rejected, hidden and
  re-requested; `no-frame` drops stale visual. `uLag` affects only scattered
  particles, not the readable pass. The output overlay is an absolute surface
  inside `main.scroll-area` (no `scrollHeight` change) with one-viewport margin,
  so native scrolling moves the current frame with its cards even before JS.
  Surface origin is subtracted once; fractional scale and `dpr` are preserved.
  The engine's `IntersectionObserver` watches the scroll host, so fast jumps
  cannot pause it when the previous surface is temporarily offscreen.
  Source/control/masks split per role (`data-nc-scroll-mask-text/line/fill/graphic`)
  with transition suppression and idle-marker cleanup; resize/theme/data
  invalidation keeps blocks rebuilt and the overlay hidden until reconfirmed.
- §2.3 checks: new browser acceptance `tests/test_r05b_scroll_addendum.py`
  covers S1 anchored rapid reverse/readable geometry, S2 no-letter graphics in
  top/bottom zones (fills, gradients, radial, toggle, heat cell, SVG fill/stroke
  icon, safe canvas, hidden text/private canvas), S3 cold/delayed capture +
  reverse + section switch + clean DOM, S4 live data/wrap/font/resize/DPR2,
  S5 privacy/secret cache/focus/typing/click/selection/snapshot-reject/context
  loss/reduced motion, plus real Status/Modules/Analytics graphics including
  heatmap cells/legend, ASCII gauge, cognitive canvas, toggle fill+line and
  key-history chart safe canvas. `plans/features/r05b-scroll/evidence/scripts/check_scroll_mutations.py`
  runs S6: product passes S2/S1; `no_graphics` mutant fails S2; `stale_frame`
  mutant fails S1 (artifacts in `mutations.json`).

## Commands and results

See `checks.txt`, `build_reproducibility.txt`, `mutations.json` and
`sha256sums.txt`. All listed JS checks, Python contract checks, browser
acceptance and S6 mutation check passed on product commit
`c27cfa4f28e1a203903ee2ebf68ad56466095c45`; `git diff --check` clean.
No QRNG/prompts/personality/settings/rights/prices/deploy changes.

## Residual limits

- Browser checks ran in headless Chromium (`/scratch/r05-venv312` Playwright,
  SwiftShader) against local fixture servers; no production, Telegram or
  external services. Actual Android WebView/device visual acceptance remains a
  reviewer live item per §2.3 S4.
- WebGL context loss clears masks/hides overlay (tested); the
  `webglcontextrestored` rebuild path is present but SwiftShader did not fire
  a restore event in the probe, so restore was not live-verified.
- Motion visual comparison on real production data (S1/S2 frames vs native)
  and performance measurements on owner hardware remain independent reviewer
  live acceptance items; no fitted example values or demo-only cases added.
