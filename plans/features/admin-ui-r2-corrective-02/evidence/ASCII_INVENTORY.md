# ASCII widget inventory (owner addendum 20.12.2026)

Upstream: `bas3line/ascii` @ `5f46144f3071fa83353db60fa50902520ae1eabc` (MIT).
Vendored originals preserved under `web/static/neural/vendor/ascii-rest/original/`;
minimal Adminbot adaptations in `src/` and build/provenance in `PROVENANCE.md`.

| Recipe | Upstream source | Current Adminbot surface (real usage) | Behaviour / real data / static & reduced | Status |
|---|---|---|---|---|
| heartbeat | `original/heartbeat.ts` | `web/index.html` existing `[data-status-seg="heartbeat"]` via `NeuralAscii` + `heartbeatAsciiOpts` (app.js collects real `/api/status` CPU samples in bounded `hbSeries`, deduped per poll) | Original 72×15 grid / dots / sweep (`SPEED=25`, `W=46`, `GAP=4`) / block digits / separator / pixel heart. Real received CPU series + unit `%`; gaps are null; no sample → `—`; unknown/disabled/critical → rest heart, no cheerful pulse. Tooltip: hover/keyboard/tap; first tap opens, second/outside/Esc closes. Compact stacked variant on narrow/medium containers; reduced motion static frame; shared coordinator advances logical time by real active elapsed time at original fps and preserves phase across options refresh. | ASCII-01..03/08 integrated, tested (frames/video/touch) |
| not-found | `original/not-found.ts` | Real 404 inspection record (`data-status-record-not-found`, `:fps="15"`); startup ghost extracted to `web/static/boot-ghost.js` | Full original 404 piece kept for genuine 404 (code/title/message). Boot ghost uses original shape/eyes/trajectory (60 cols, 15 fps, 9 s) with 404 rows removed; static frame embedded in HTML fallback; reduced static; ready/error stop loop. | ASCII-04..06, ASCII-11 integrated |
| spinners | `original/spinners.ts` | Status summary loading, palette/AI/modules/config loading, memory coverage, analytics, random/quantum/experience pending and action spinners (`names: scan/line/dots/wave`, 8–12 fps original) | Original discrete glyph frames; mounted only while real loading/pending; all legacy `.spinner` square markup replaced with original ASCII spinner on active paths; disappears on success/error; coordinator pauses hidden/offscreen/reduced. | ASCII-07 integrated |
| skeleton | `original/skeleton.ts` | Status/AI/modules/config/palette/map local loading blocks | Original shade-block card + diagonal shimmer at original 24 fps via shared coordinator; full 23-row geometry visible (clientHeight == scrollHeight, no max-height clip) so shimmer rows are visible; optional responsive `cols` (24–52, default original 52×23) fitted to padded host content width so 320/390 skeletons do not overflow/clip while desktop geometry stays unchanged; local to loading state; static reduced; removed when data/error arrives. | ASCII-07/08 integrated |
| progress-bar | `original/progress-bar.ts` | Status summary context/resource ASCII bars (`neuralContextProgress`, `neuralResourcesProgress`) via `NeuralASCII.valuesProgress` | Original five bar styles/values; inputs are real `context.used/limit`, CPU/RAM/disk percentages; no fake percentage on unknown; static frame (no loop) because values are state snapshots; narrow width/label adaptation. | ASCII-07 integrated |
| digital-clock | `original/digital-clock.ts` | Status `Проверено` timestamp (`statusGeneratedEpoch`, ru locale) | Original glyph clock with real `generated_at` epoch, not local ticking demo; static frame. | ASCII-07 integrated |
| gauge | `original/gauge.ts` | Status server `details` CPU scale (`value: statusSys.cpu`, 0–100%) | Original semicircle/dots/ticks/needle + block label; single exact real reading with original spring settling from previous real reading (`fromValue`, 30 fps); real 23→72% change produced 17–19 distinct spring frames in evidence; options equality preserves handle/phase; no random/demo targets; mounted only when CPU finite. | ASCII-07 integrated |
| uptime-bar | `original/uptime-bar.ts` | Status server section `[data-status-uptime]` when `statusUptimeBuckets` has real `/api/status` `uptime.buckets` (all buckets preserved incl. unknown) | Original bar glyphs; ALL real 5-minute buckets aggregated into responsive columns matching host width (`cols` measured from container; 1440=33, 390=41, 320=32; no clipping); unknown buckets counted explicitly, never zero; visible and aria percentages consistent over all known buckets (288→96.5%); honest period/aggregation caption; not mounted with no history. | ASCII-07/08 integrated |
| sparkline | `original/sparkline.ts` | Status key-history sparkline from real 5-minute buckets (`_neuralKeySpark*`) | Original bars/min/max/series; localized truthful axis window; static frame; no synthetic data. | Existing real usage verified |
| scramble | `original/scramble.ts` | Status `Проверено` timestamp reveal (`:once` 1100 ms) | Original scramble glyphs on real checked timestamp; one-shot on update, static/reduced frame, no infinite loop; no synthetic bytes. | Existing usage verified |
| wave-text | `original/wave-text.ts` | No product surface currently assigned | Original renderer bundled; product has no short truthful decorative label surface where a wave would not compete with status/readability; not faked or placed in a catalog. | Honest not used (no fake; originals preserved) |
| radar | `original/radar.ts` | No real bearing/range data source in Adminbot UI | Original renderer bundled; no synthetic contacts/telemetry invented; not placed as misleading live radar. | Honest not used (no fake) |
| kotlin | `original/kotlin.ts` | No Kotlin branding surface in Adminbot admin UI | Original logo/glint preserved; not forcing an unrelated vendor logo into product. | Honest not used |

## Shared lifecycle contract

- `neural-ascii.js` coordinator: one `requestAnimationFrame` for all visible text
  pieces at each recipe's original `meta.fps`; logical piece time advances by
  capped real elapsed active time (verified ~1.0 s/s at low software rAF),
  IntersectionObserver pauses offscreen, `visibilitychange` pauses hidden
  without catch-up burst, `prefers-reduced-motion` draws representative static
  frame, cleanup on unmount; options updates reuse the mounted built frame when
  options are unchanged and preserve phase otherwise; no Vue re-render per frame.
- `neural-console.js` preserves the live coordinator handle across options/data
  updates; only recipe/fps changes remount.
- Boot has its own tiny `web/static/boot-ghost.js` 15 fps loop (synchronous local
  file before deferred Vue/app bundle, CSP `script-src 'self'`), stopped by
  `adminbot-app-ready` / `adminbot-boot-error`; fallback static frame already in
  HTML; watchdog error/retry visible and late success clears hidden splash.
- No user-facing effect selector exists; all applicable widgets run by default.

## Verification references

- `plans/features/admin-ui-r2-corrective-02/evidence/raw/ascii_capture.json` (heartbeat/state/boot refreshed)
- `plans/features/admin-ui-r2-corrective-02/evidence/raw/round2_capture.json` (timebase slope/phase continuity, skeleton geometry, gauge spring, uptime 1440/390/320, critical heart, touch tooltip, legacy spinner, coverage wave)
- `plans/features/admin-ui-r2-corrective-02/evidence/raw/round3_capture.json` (responsive skeleton 1440/768/390/320 for AI/modules/palette/map, cognitive timeout/network/scope-switch)
- `plans/features/admin-ui-r2-corrective-02/evidence/shots/heartbeat_*`, `boot_*`, `round2_*`
- `plans/features/admin-ui-r2-corrective-02/evidence/video/heartbeat_*`, `boot_*`
- `tests/js/admin_ui_r2_ascii_addendum_test.js` (ASCII-01..12 targeted contracts)
- Reference/baseline analysis (read-only): `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-02/reference-analysis/ascii-addendum/ascii-addendum-analysis.md` (upstream TS reference frames, baseline 2.58.367 captures, telemetry source map).
