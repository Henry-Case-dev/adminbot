# R05B-SCROLL evidence

- Base: `5d97fe2082bb327985b518dfdc71a491b6fec9f8` (`release/2.58.375-r05`)
- Branch: `feature/r05b-scroll`
- Product+tests commit: `52d8859f55d6fce104bfc5a78d4b3089f8de9f5a`
- Vendor bundle: `web/static/neural/vendor/canvas-ui.js`
  SHA-256 `dfb69b3dddacdb11d62fad66247c799414326b58c1156321cdbd1627ac6029bc`
  rebuilt twice from clean `src/` with the documented command (byte-identical).

## Changes
- S1: `scrollZones`/`scrollStrength`/`touchesZone` symmetric two-zone geometry;
  `_fxFrame` scrollTop/zones updated before dirty early-exit; settle quiet 130ms,
  target ease 220ms, hard cleanup 500ms; new actual delta cancels settle;
  `ParticleScrollVanilla.ts` rowTarget window + absolute-row progress transfer,
  incoming init, speed-limited catch-up and lag/source margin; `lagLimit: 12`.
- S2: base shader mask uses document `cell`/`d`/`p`; 18% shape floor in both
  passes; `onFrameConfirmed(frameId, info)` callback after successful layer draw
  with rowsAssembled/upload/context/prepare error handling.
- S3: `FX_PRIVATE`, `indexTextParts`, 128px document spatial index, stable
  target IDs, per-label/icon/line ownership, explicit `data-fx-part` marks in
  `web/index.html` (module toolbar/cards, status home/models, model cards/rows,
  tasks), partial subtree reindex on batched mutations, no scroll-frame rebuild.
- S4: `chooseScrollRaster`, `_fxRuns` WeakMap fast transparent Canvas2D rasters
  with observed `Range.getClientRects` lines, computed border/control geometry,
  shared 3.6M px LRU with heavy snapshots (<=14 blocks), `__ncEpoch/__ncGen/__ncInk`
  metadata, segmented retry for failed heavy captures, `scrollParts` vendor
  option preserving Scroll lines while Decrypt keeps default behavior,
  masks applied only in confirmed callback with epoch/gen diff, immediate native
  restore on error/route/modal/selection/blur/visibility/context-loss, CSS mask
  narrowed to terminal `[data-fx-part="ink"|"line"][data-nc-scroll-mask="1"]`.

## Commands and results
See `checks.txt` and `build_reproducibility.txt`. All listed JS checks passed;
Python contract test 4 passed; browser R04-01/R04-06 Playwright tests 5 passed
in `/scratch/r05-venv312` with executable shim for installed Chromium 1259;
`git diff --check` clean. `round1025_hotfix10_glass_geometry_bg_test.js` is an
unrelated pre-existing version assertion failure (APP_VERSION expectation
2.58.34) outside SCROLL scope.
