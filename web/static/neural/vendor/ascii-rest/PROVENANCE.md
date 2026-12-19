# ascii.rest provenance (Adminbot)

- **Upstream:** ascii.rest source repository — https://github.com/bas3line/ascii
- **Pinned revision:** `5f46144f3071fa83353db60fa50902520ae1eabc` (merge
  pull request #89; checkout for reference at `/tmp/opencode/ascii-repo`).
- **License:** MIT — preserved verbatim in `LICENSE` (copyright bas3line).
- **Original sources in `original/`:** `spinners.ts`,
  `skeleton.ts`, `progress-bar.ts`, `digital-clock.ts`, `kotlin.ts`,
  `wave-text.ts`, `scramble.ts`, `heartbeat.ts`, `gauge.ts`, `radar.ts`,
  `sparkline.ts`, `not-found.ts`, `uptime-bar.ts`, `types.ts`, `mount.ts`,
  `width.ts`. All 12 original pieces and helpers preserve the upstream
  algorithms/behavior; relative TypeScript imports were normalized to local
  paths (e.g. `../types` → `../types.ts`, import declarations moved to the top)
  for the standalone local bundle. The added `original/uptime-bar.ts` is
  byte-identical to the pinned upstream commit.
- **Build (reproducible local IIFE bundle):**

```bash
npx --no-install esbuild web/static/neural/vendor/ascii-rest/src/index.ts \
  --bundle --format=iife --legal-comments=none \
  --outfile=web/static/neural/vendor/ascii-rest.js
```

## Minimal Adminbot adaptations in `src/`

- `src/mount.ts`: original `mount()` text/canvas renderer kept; Adminbot's
  `neural-ascii.js` shared coordinator drives `<pre>` frames at each piece's
  original cadence (`meta.fps`: heartbeat 25, not-found 15, spinners 12,
  skeleton 24, gauge 30, etc.) with one RAF, intersection/visibility pause and
  reduced-motion static frame.
- `src/pieces/heartbeat.ts`: original grid 72×15, dotted grid, moving sweep
  gap (`SPEED=25`, `W=46`, `GAP=4`), box-digit `FONT`, separator and pixel
  `HEARTS` preserved verbatim. Added real-series mode (`series`, `value`,
  `label`, `unit`, `state`) replacing only the demo PQRST/BPM generator: line
  maps received telemetry fractions, null samples leave honest gaps, big block
  number is the same series/unit, unknown/disabled state holds the rest heart.
  Original `bpm` demo path remains when `series` is absent.
- `src/pieces/uptime-bar.ts`: original 60-column bar glyphs/layout retained;
  demo random 60-day history replaced by real `/api/status` `uptime.buckets`
  (5-min status slots); unknown slots are blank and counted; percentages use
  only known real slots; no fake history.
- `src/pieces/gauge.ts`: optional `value` renders one exact real reading via
  original dial/ticks/spring implementation (no changing demo targets).
- `src/pieces/progress-bar.ts`: optional real `values` array renders real
  context/CPU/RAM/disk percentages using original five bar styles; optional
  `width`/`labelWidth` for narrow viewports.
- `src/pieces/digital-clock.ts`: optional real `time` epoch + Russian date
  locale used by status `generated_at`; no synthetic ticking for product.
- `src/pieces/sparkline.ts`: optional local width/label columns; original
  bars/algorithm preserved; presentation axis localized truthfully by
  `neural-ascii.js` for real 5-minute buckets.
- `src/pieces/skeleton.ts`: optional `cols` option (24–52, default original
  52×23) recomputes card width, border and content runs per host width so the
  skeleton fits 320/390 containers without horizontal clipping; default
  output is identical to upstream.

## Runtime placement / non-fake-data rules

- Boot splash ghost (`web/static/boot-ghost.js`) is a narrow extraction of
  `original/not-found.ts` ghost shape/eyes/trajectory (60-col grid, 15 fps,
  9 s period, MIT attribution) with 404 digits/title/message intentionally
  removed; static ghost frame is embedded in `web/index.html` as no-script
  fallback.
- Real 404 route still renders full original `not-found` piece in
  `web/index.html` (`data-status-record-not-found`).
- `heartbeat` real series is collected from actual `/api/status` polls
  (`server.cpu_percent` / fallback load-normalized CPU via existing status
  adapter); no synthetic BPM/sin/random telemetry is used by product.
- `uptime-bar` uses real `statusData.uptime.buckets`; when no buckets exist it
  is not mounted (no fake history). Gauge uses real CPU; progress bars use
  real context/resources; clock uses real status timestamp; sparkline uses
  real key-history samples; digital clock/scramble/gauge/spinners/skeleton/
  not-found usages verified in `plans/features/admin-ui-r2-corrective-02/evidence/ASCII_INVENTORY.md`.
