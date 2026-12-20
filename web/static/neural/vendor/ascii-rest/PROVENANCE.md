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
  over-limit values and `width`/`labelWidth` for narrow viewports; the full
  label, value and unit are allocated first (bar cells shrink, labels wider than
  labelWidth widen the column or wrap, then label/value stack) so no label or
  digit is sliced at any width; demo style variety is never mixed
  on product metrics.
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

Current `src/` adapters (other than `heartbeat.ts`, updated in corrective-04)
are reproduced against unmodified `original/` by the cumulative corrective-03
patches in `plans/features/admin-ui-r2-corrective-03/evidence/provenance/`. Earlier
corrective-02 patches under
`plans/features/admin-ui-r2-corrective-02/evidence/provenance/` are historical
and no longer match current src; the corrective-03 patches are full diffs
`original -> src`.

| Patch | SHA-256 |
|---|---|
| `ascii-rest-digital-clock.ts.c03.patch` | `3e2f48393d0db0e70c731a7a2457440b5717416ea68789e1d0118ade74ca2c12` |
| `ascii-rest-gauge.ts.c03.patch` | `6feeb8c201533cee5d64352b7fb248ee14a92ee05997854d5662d6ac2edfdc86` |
| `ascii-rest-heartbeat.ts.c03.patch` | `16feaaaf68b1421c1d1df3639ec80a28dc24d94f7a6df65217b6d045f5c76795` |
| `ascii-rest-progress-bar.ts.c03.patch` | `93eec6897d17c3501fb90fe33b0f3b1dc8dbf47d3e1c5c4e1142ecf394667ad8` |
| `ascii-rest-skeleton.ts.c03.patch` | `8ca689fe7c7c4d109d1bf1f98a264643c86f4502839ec452b68a392f0f394a4d` |
| `ascii-rest-sparkline.ts.c03.patch` | `ba175903d08fb00d3ad1e5da23490e1dab2f9917d5c8b0e3abcd3c4247144f1c` |
| `ascii-rest-uptime-bar.ts.c03.patch` | `ed46a4ea614ac42d656750384a278725a9774b36eab21fd716d6d0e7681a65a1` |
| `ascii-rest.js` (build output) | `4b14defea885ceeb856a55e7dab037279ddbfbe931905da0be74a21e10c43b25` |

Verification: `diff -u original/<f>.ts src/pieces/<f>.ts` equals each patch
body; `patch -p0 -R -i <patch>` on a copy of `src/` reproduces `original/`;
rebuilding with the documented esbuild command produces a byte-identical
`ascii-rest.js` (sha256 above). Patch bodies are `diff -u original src` with trailing whitespace trimmed from blank context lines so `git diff --check` stays clean; forward/reverse `patch -p0` still reproduces exact src/original bytes. Full src/bundle hashes are in
`plans/features/admin-ui-r2-corrective-03/evidence/provenance/SHA256SUMS.txt`.
The heartbeat patch/bundle rows above are the historical R03 snapshot;
heartbeat was updated again by corrective-04 (R04-02), see below.

## Corrective-04 heartbeat patch, bundle and font (R04-02)

Current `src/pieces/heartbeat.ts` is reproduced from unmodified
`original/heartbeat.ts` by the full diff
`plans/features/r04-02/evidence/provenance/ascii-rest-heartbeat.ts.r04.patch`
(blank context lines trimmed for `git diff --check`; explicit-file
`patch -p0 -R` / forward reproduces exact original/src bytes). Rebuilding the
bundle with the documented esbuild command produces byte-identical
`web/static/neural/vendor/ascii-rest.js`.

| Artifact | SHA-256 |
|---|---|
| `plans/features/r04-02/evidence/provenance/ascii-rest-heartbeat.ts.r04.patch` | `fe9535a04b8e7e3cda323fe1dbe5f3f5ccdab225e785f4415dc598031deaed36` |
| `web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts` | `4684add63fe75c6cf5eca8c9129f538f2a5f0942c72371afbb754e1a5b3cac75` |
| `web/static/neural/vendor/ascii-rest.js` | `10d712183cca175418cc48084338c09d88dd867d4295870747a34c111d8aa186` |
| `web/static/fonts/heartbeat-mono.woff2` | `575713b20c1cb711ecdd18eca9799b1909bf07fd54f6125d4d5932481c391c04` |
| `web/static/fonts/LICENSE-dejavu-sans-mono.txt` | `e81d9dced49fea2a7d576cbea283873de58563c5d488f954deb282843c3ea79c` |

Adaptation notes (R04-02): wide layout fills the measured container width
(plot | vertical divider | centered unified `CPU %` / block number / pixel
heart group); compact layout uses a full-width 15-row plot, single-row thin
divider, centered `CPU %`, number, one fully empty row, max-size heart
(`topR+8..+10`) and bottom margin (`totalRows = topR+12 = 28`). The heart
pulse reuses the generator's own R-peak timeline at the sweep write control
point (no independent timer), preserves phase across value/poll and
layout/resize updates, and stops healthy waveform/pulse for
unknown/stale/unavailable/disabled/critical states. `heartbeat-mono.woff2` is
a ~14.8 KB subset of DejaVu Sans Mono (Bitstream Vera license preserved in
`web/static/fonts/LICENSE-dejavu-sans-mono.txt`; ASCII 0x20-0x7E, U+00B7,
U+2014, U+2500-259F; family renamed to `Adminbot Heartbeat Mono` for the
modified subset) so line/block/space/readout glyphs share one advance with no
symbol or emoji fallback in Android WebView. Full hashes are also in
`plans/features/r04-02/evidence/provenance/SHA256SUMS.txt`.
