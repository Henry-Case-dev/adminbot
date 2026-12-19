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
  `HEARTS` preserved. Real mode (`series`/`value`/`label`/`unit`/`state`)
  draws a readable decorative ECG sweep with previous-pass history and moving
  scan gap across the left plot; the right readout shows only the real current
  value/unit (no synthetic BPM/telemetry claim; null -> dash). `unknown`,
  `disabled`, `critical` and missing states suppress healthy wave animation
  and keep an honest static grid/heart. Compact stacked variant supports
  narrow viewports. Original `bpm` demo path remains only when `series` is
  absent.
- `src/pieces/uptime-bar.ts`: original 60-column bar glyphs/layout retained;
  demo random 60-day history replaced by real `/api/status` `uptime.buckets`
  (5-min status slots); unknown slots are blank and counted; percentages use
  only known real slots; no fake history.
- `src/pieces/gauge.ts`: optional `value` renders one exact real reading via
  original dial/ticks/spring implementation (no changing demo targets).
- `src/pieces/progress-bar.ts`: optional real `values` array renders real
  context/CPU/RAM/disk/budget percentages using ONE original compact segmented
  style (style index 3: `█ ░` lamps), with optional `text` for exact/raw
  over-limit values and `width`/`labelWidth` for narrow viewports; demo style
  variety is never mixed on product metrics.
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
- `heartbeat` real value/series is collected from actual `/api/status` polls
  (`server.cpu_percent` / fallback load-normalized CPU via existing status
  adapter); the waveform is explicitly decorative ECG animation, the readout
  is the real CPU value, and no synthetic BPM/sin/random telemetry is used by
  product.
- `uptime-bar` uses real `statusData.uptime.buckets`; when no buckets exist it
  is not mounted (no fake history). Product resource bars use real
  context/resources/budgets via `valuesProgress` unified segmented style;
  clock uses real status timestamp; sparkline uses real key-history samples;
  digital clock/scramble/spinners/skeleton/not-found usages verified in
  `plans/features/admin-ui-r2-corrective-02/evidence/ASCII_INVENTORY.md` (CPU
  gauge was removed from the Status server segment by R03-02).

## Corrective-03 provenance patches and hashes

Current `src/` adapters are reproduced against unmodified `original/` by the
cumulative corrective-03 patches in
`plans/features/admin-ui-r2-corrective-03/evidence/provenance/`. Earlier
corrective-02 patches under
`plans/features/admin-ui-r2-corrective-02/evidence/provenance/` are historical
and no longer match current src; the corrective-03 patches are full diffs
`original -> src`.

| Patch | SHA-256 |
|---|---|
| `ascii-rest-digital-clock.ts.c03.patch` | `6215ddb072a56a7a22fb3e875e5b8440613bece8b5471536a93f3b09c0038686` |
| `ascii-rest-gauge.ts.c03.patch` | `f6f868654e7f12f138b196a378476cbcb5cc5fca9a5d517e9057e41cddc8d309` |
| `ascii-rest-heartbeat.ts.c03.patch` | `57d261d0e587a63b56c31cb35bc00276211ab381f5f25e57140524a3488d8a8a` |
| `ascii-rest-progress-bar.ts.c03.patch` | `3edc5eb6677473a946c9c858f679ea6eaa0f667d0ac01440102660930f1f7978` |
| `ascii-rest-skeleton.ts.c03.patch` | `39168147fe6e24cf8133ce432de16990c7b51040d7622a14ccc42de447424a3a` |
| `ascii-rest-sparkline.ts.c03.patch` | `5a006b105f87e37aab5c687e78c612ca4c925eca76862fa2848fda1006e8e7b3` |
| `ascii-rest-uptime-bar.ts.c03.patch` | `ded63245b0c34270e556b0e5d952199d3a219db5aa84c2583d4afc6ae07389f1` |
| `ascii-rest.js` (build output) | `099bb76d5bcb7ca8efa7c340663d49d9885a7de30ea031e9344bcb135180d442` |

Verification: `diff -u original/<f>.ts src/pieces/<f>.ts` equals each patch
body; `patch -p0 -R -i <patch>` on a copy of `src/` reproduces `original/`;
rebuilding with the documented esbuild command produces a byte-identical
`ascii-rest.js` (sha256 above). Full src/bundle hashes are in
`plans/features/admin-ui-r2-corrective-03/evidence/provenance/SHA256SUMS.txt`.
