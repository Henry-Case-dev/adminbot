# Provenance, licenses and reproducible builds

## Canvas UI (VHS, Particle Scroll, Decrypt Reveal, Particle Select)

- Upstream repository: https://github.com/DavidHDev/canvas-ui
- Pinned revision: `004b8332a4cc63b49a0d56c62a5f34e1245c75ee` (merge/demo
  revision 004b833; reference checkout `/tmp/opencode/canvas-ui`).
- License: MIT + Commons Clause v1.0 (`web/static/neural/vendor/canvas-ui/LICENSE.md`).
- Original upstream sources preserved byte-for-byte in
  `web/static/neural/vendor/canvas-ui/original/` (standalone helper preamble
  only; shaders/algorithms unchanged).
- Local adapter patches (minimal, diffed against `original/`):
  - `canvas-ui-VHSVanilla.ts.patch`: raster source mode, `invalidateSource()`,
    `resolutionScale` for automatic per-layer GPU budget; original GLSL shader
    and parameters math untouched.
  - `canvas-ui-ParticleScrollVanilla.ts.patch`: raster source, local
    `metrics()`, explicit `rowTarget(docRowY)`, `coverAlpha` safe alpha mask,
    `poke()`/`invalidateSource()`; original dust/settle shaders and physics
    untouched.
  - `canvas-ui-DecryptRevealVanilla.ts.patch`: raster source and explicit
    `setReveal(progress,x,y,maxRadius)` + `invalidateSource()`; original glyph
    atlas, scramble and edge/fringe shader untouched.
  - `canvas-ui-ParticleSelectVanilla.ts.patch`: retained prior Adminbot
    adapter patch (20 hunks: option groups, layout/wrapping CSS, stage wrapper,
    disabled/hit behavior); original morph/particle engine unchanged by corrective-02.
- Build command (esbuild 0.28.2 via npx cache; reproducible):

```bash
npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts \
  --bundle --format=iife --legal-comments=none \
  --outfile=web/static/neural/vendor/canvas-ui.js
```

## ascii.rest (heartbeat, boot ghost, not-found, spinners, skeleton, gauge, progress-bar, digital-clock, sparkline, scramble, uptime-bar, ...)

- Upstream repository: https://github.com/bas3line/ascii
- Pinned revision: `5f46144f3071fa83353db60fa50902520ae1eabc` (reference
  checkout `/tmp/opencode/ascii-repo`).
- License: MIT (`web/static/neural/vendor/ascii-rest/LICENSE`,
  Copyright (c) 2026 bas3line).
- Original sources in `web/static/neural/vendor/ascii-rest/original/` for all
  12 pieces plus `uptime-bar.ts` (copied from the same pinned revision);
  algorithms/behavior are unchanged, with relative TypeScript imports
  normalized to local `../types.ts` paths (import declarations moved to top)
  for the standalone bundle; new `uptime-bar.ts` is byte-identical upstream.
- Adapted `src/` diffs saved as `ascii-rest-*.patch`:
  - `heartbeat.ts`: original 72×15 grid/dots/sweep/gap/separator/block FONT/
    pixel heart preserved; added real-series mode (`series`, `value`, `label`,
    `unit`, `state`, compact stacked narrow layout); confirmed unavailable
    `critical` state holds the rest heart. Synthetic PQRST/BPM path remains
    only for the upstream demo when `series` is absent; product always supplies
    real bounded deduped telemetry samples.
  - `gauge.ts`: optional real `value` and `fromValue`; original semicircle,
    ticks and spring solver retained (needle settles from previous real
    reading, no demo targets).
  - `uptime-bar.ts`: original bar glyphs retained; demo random 60-day history
    replaced by ALL real `/api/status` `uptime.buckets` aggregated into
    responsive columns matching host width; unknown buckets counted explicitly
    (never zero) and visible/aria percentages computed over the same known
    buckets with honest period/aggregation captions.
  - `progress-bar.ts`, `digital-clock.ts`, `sparkline.ts`: prior real-value/
    width/epoch/localization hooks retained.
  - `skeleton.ts`: optional `cols` (24–52, default original 52×23) scales the
    card border/content runs to the host width for mobile without clipping;
    default output matches upstream.
- Boot ghost (`web/static/boot-ghost.js`) is a narrow extraction of the
  original `not-found.ts` ghost shape/eyes/hem/bob/9 s horizontal trajectory
  with the 404 rows intentionally omitted for the startup loader; attribution
  and MIT notice in the file header. Static ghost frame is also embedded in
  the critical HTML as no-script fallback.
- Build command:

```bash
npx --no-install esbuild web/static/neural/vendor/ascii-rest/src/index.ts \
  --bundle --format=iife --legal-comments=none \
  --outfile=web/static/neural/vendor/ascii-rest.js
```

## Prisma Brain atlas

- Generator: `tools/neural_brain_render.mjs` (no external runtime dependency;
  pure Node PNG writer).
- Rebuild command: `node tools/neural_brain_render.mjs`
- Round-2 generator fix: cerebellum vertices carry the 6-component contract
  `[x,y,z,rr,cavity,ridge]` (previously missing ridge -> NaN -> opaque black
  0,0,0,255), explicit finite guards, cold-blue floor and generator rejection of
  any opaque-black pixel; regenerated atlas/static/previews verified 0 opaque
  black pixels in all 64 frames and soft partial-alpha edge.
- Output: `web/static/neural/brain/prisma-atlas.png` (2560×2240, 64 unique
  320×280 frames on one 8 s / 8 fps sinusoidal cycle), `prisma-static.png`
  (320×280 frame 0 poster/fallback), plus 8 representative preview frames in
  `plans/features/admin-ui-r2-corrective-02/evidence/brain/`.
- Decoded RGBA memory: 64 × 320 × 280 × 4 = 22,937,600 bytes (~21.88 MiB) in
  the single shared immutable atlas image; poster ~32 KiB; transient canvas
  320×280 RGBA ≈ 0.35 MiB; noise buffer 192×160 RGBA ≈ 0.12 MiB. Atlas URL
  version bumped `?v=8`; static image `?v=8` cached by existing fingerprinted
  static contract? (plain static no-cache unless exact hash query; <50 KiB).

## Upstream reference frames (read-only analyst extraction)

`reference-upstream-heartbeat-contact.png` and
`reference-upstream-ghost-contact.png` were copied unmodified from the
read-only reference analysis generated by executing the actual upstream TS
renderers:
`/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-02/reference-analysis/ascii-addendum/reference/`.
Canvas UI upstream frames/contact sheets live under the same reference-analysis
`upstream/` directory (not duplicated here). Owner-provided `.mp4`/`.webp`
files were not present locally (honest gap confirmed by both analyses).

## Hashes

See `../raw/provenance.json` for SHA-256 hashes and sizes of bundles, atlas,
static poster, scene/console/css, boot ghost/watchdog, generator, provenance
records and round-2 regression test at the candidate checkpoint.
