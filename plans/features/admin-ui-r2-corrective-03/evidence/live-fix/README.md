# ADMIN-UI-R2-CORRECTIVE-03 — live Telegram Mini App defects fix (candidate, no version bump)

- **Branch:** `fix/admin-ui-r2-corrective-03-live` (worktree `/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-03-8c8486e36e3d-9d15a463`).
- **Base:** `85ebc914b45050003f749939cee189a1589bf31e` (release `2.58.369`, deployed product `b47fe8682`, approved code lineage `56c5e99d7` / `79ba04253`).
- **Product fix commit:** `6d2193c1376ee059e1beca53e6fcc9c31b294c47` (`web/` + `tests/js/admin_ui_r2_live_fix_03_test.js` + vendor `progress-bar` provenance files). **Evidence commit:** see `git log -1` / branch HEAD (this directory and evidence README summary).
- **Not done here:** no version bump (2.58.370 is separate release metadata), no deploy, no force-push, no live Telegram/profile/gateway/Chromium changes, no product backend/API/auth/payment/moderation/prompts/personality/schema/Browser-Use changes.
- **Live defect source (read-only):** `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-03/live-telegram/validation.md` and `raw/live_stageF2_help_metrics.json`, `raw/live_stageD2_fixes.json`, `raw/live_destroy_diag.json`, `raw/live_stageF2_all.json`.

## Fix summary

| Live defect | Root cause | Fix |
|---|---|---|
| **1. Help overflow / 11.9px (R03-05 / matrix-09)** | `.help-layout` base track was `1fr` (`minmax(auto,1fr)`), `.help-toc` had automatic min-width; long production TOC/card intrinsic width expanded the single track to `617.297px` inside 409/327/257px content boxes. `.info-html blockquote`/`.guide-markdown code` `font-size:.85em` = 11.9px from 14px `.text-sm`; `.help-toc-link.lvl-3` `.72rem` = 11.52px. | In `web/static/app.css`: `grid-template-columns: minmax(0,1fr)` + `min-width:0/max-width:100%` on layout/TOC/TOC-list/content cards; TOC links wrap (`white-space:normal; overflow-wrap:anywhere; flex:0 0 auto`, no ellipsis/nowrap and no flex-shrink overlap); `.info-html`/`.guide-markdown` `overflow-wrap:anywhere`, table `table-layout:fixed`, `pre` `white-space:pre-wrap`, media `max-width:100%`; 12px floor via `max(12px,.85em)` for blockquote/code and `.75rem` for TOC lvl-3. Desktop `240px minmax(0,1fr)` grid and sticky TOC preserved with specificity beating `html[data-neural-ui] .card { position:relative }` (`html[data-neural-ui] .help-layout > .help-toc { position:sticky; ... }`). |
| **2. 320px Oversight bar value truncation (R03-02)** | Vendor `progress-bar.ts` values formatter computed `barW = Math.max(8, outCols - labelW - 1 - valW)` and then `(label + bar + " " + pct).slice(0, outCols)`: at 195px/26 cols with `45105/500000` the line became 28 cols and the slice cut value digits; `_neuralBarOpts`/`_neuralProgressOpts`/server floor was 20/26 cols. | `web/static/neural/vendor/ascii-rest/src/pieces/progress-bar.ts` (rebuilt `ascii-rest.js` with esbuild 0.28.2): allocate full label and value/unit first, shrink bar cells down to 2 cells (`barCols >= 2`) with no post-slice value truncation, otherwise stack label/value and full-width bar on separate lines and wrap over-wide value text into full lines; no min-8 bar. `web/app.js` measured-col floors lowered to 8 so narrow containers use real columns. Provenance updated: `PROVENANCE.md`, `ascii-rest-progress-bar.ts.c03.patch`, `SHA256SUMS.txt`. |
| **3. Scrolled navigation Decrypt cancellation race (R03-04)** | `setTab()` `$nextTick` scroll reset (`main.scrollTop=0`) queues an async scroll event after the new route's Decrypt engine starts; `Scene._onScroll` treats any scroll event as user ownership and synchronously clears reveals (engine lifetime ~4–5ms live). The reveal `moveListener2` also treats programmatic target movement as scroll cancellation. | Existing coordinator extended in `web/static/neural/neural-scene.js` (`noteProgrammaticScrollReset(target)`, effective-scroll matching, 1.2s stale release; `_onScroll` suppresses programmatic reset/restore without clearing reveals or showing frontier; `moveListener2` ignores programmatic movement; any scrollTop mismatch clears the flag and follows normal user-scroll ownership synchronously). `web/app.js` notifies the Scene before `setTab` route scroll reset and `_restoreRouteScroll` restore (`_noteProgrammaticScrollReset`). No new scheduler/engine; user scroll during active reveal still clears Decrypt synchronously. |
| **4. Optional: live 390 heartbeat 3px overflow** | `heartbeatAsciiOpts` derived compact cols from `innerWidth` (41/31) while `.hb-ascii` content width was 293/223px under Web K's 15px classic scrollbar (`scrollWidth 296 vs 293`). | `web/app.js`: `_syncNeuralBarFitPx` measures actual `.hb-ascii` `clientWidth` + monospace cell width (`neuralHbFitPx`/`neuralHbChPx`); compact heartbeat uses `floor((hbPx-1)/hbCh)` with existing 28–42 clamp; desktop full `72×15` recipe and compact breakpoints unchanged. |
| Help long content in Decrypt | — | Verified in fixture probe: Help route composes 3 targets (TOC + two long content cards), overlay clipped to viewport height, full ~500ms transition, clean settle; no selector change needed. |

## Before (live production `2.58.369` Telegram Web K) vs After (candidate fixture probe)

**Before (live, official Web K Mini App, `validation.md` + raw JSON):**
- Help 480×640: `main.scrollWidth 645 vs clientWidth 465`; `.help-layout` width 409 with grid track `617.297px`; `.help-toc` width 617; 28 elements computed `11.9px` (including `blockquote`, `b`, `i`). 390×844: `641 vs 375`; 320×700: `641 vs 305`; TOC/content clipped right (`live_help_480_overflow.png`, `live_help_320_overflow.png`).
- Oversight 320 Web K: token bar at `cw=195` rendered `Токены ░ ░ ░ ░  45105/5000` (last digits cut) while aria stayed `...45105 токенов из 500000...` (`live_stageD2_fixes.json`, `shots/live_mobile320_r0302_oversight_bars_loaded.png`).
- Scrolled Status (`main.scrollTop=900`) → real sidebar Help/Shop click: engine created `5954.6ms`, reset scroll event top `0` at `5958.9ms`, `Scene._onScroll → _clearRevealItem → destroy` by `5959.6ms` (~5ms); Shop same (~4ms) (`live_destroy_diag.json`).
- Live 390 heartbeat: `pre scrollWidth 296 vs clientWidth 293` (3px), `colsOpt=41`.

**After (candidate worktree `6d2193c13`, loopback fixture with production-like long Help content + live values `75/200`, `45105/500000`; headless Chromium 156.0.8078.129, SwiftShader, no production/Telegram):**
- **Help (`raw/live_fix_probe.json` → `help`):**
  - 480×640: `main [480,480]` (`mainOverflow=false`), `.help-layout` width/scroll `424/424`, grid `424px`, TOC `422/422`, content `424/424`, `badFontsCount=0`, `clippedCount=0`, TOC links all 12.48px, `ellipsis=0/nowrap=0/overlaps=0`, blockquote/b/i `12px`; long info 12,939 chars (height ~11,061px), table/pre present and fit. Screenshot `shots/help_480x640_top.jpg`.
  - 390×844: `main [390,390]`, layout `342/342`, `badFonts=0`, `clipped=0`, TOC wrap/no overlap; `shots/help_390x844_top.jpg`.
  - 320×700: `main [320,320]`, layout `272/272`, `badFonts=0`, `clipped=0`, TOC wrap/no overlap (flex-shrink fixed); long code/pre and fixed table wrap inside card; `shots/help_320x700_top.jpg`, `shots/help_320x700_pre_table.jpg`.
  - 1440×900 desktop: `main [1216,1216]`, grid `240px 884px`, TOC `position:sticky`, `top:12px`, `align-self:start`, `badFonts=0`, `clipped=0`; `shots/help_1440x900_top.jpg`.
  - Note: headless fixture has no 15px classic scrollbar, so candidate content widths are 480/390/320 instead of live Web K 465/375/305; the defect mechanism (track exceeding container) is eliminated at each width.
- **Bars (`raw/live_fix_probe.json` → `bars`):**
  - 480/390/320: both Oversight budget bars fit (`barsOver=0`, `sw==cw==342/280/210`), full `75/200` and `45105/500000`, legacy DOM 0, gauges 0, main/doc no overflow; `shots/oversight_480x640_bars.jpg`, `oversight_390x844_bars.jpg`, `oversight_320x700_bars.jpg`.
  - Deterministic live-Web-K 195px/26-col container: forcing token pre width `195px` + re-measure gives `_neuralBarOpts.width=26`, text `Токены ░ ░ ░  45105/500000` (full digits), `sw=cw=195`, `lineLens=[26]`, `fontSize=12`, `role=progressbar`, aria `Бюджет токенов, 45105 токенов из 500000 токенов, за сутки`; `shots/oversight_narrow195_bars.jpg`.
  - Unit contracts (`tests/js/admin_ui_r2_live_fix_03_test.js`): 26/28/36/20 cols for `45105/500000` and `75/200`, longer label+value `1234567890/9876543210` wrapped without digit loss, all lines ≤ width.
- **Scrolled navigation Decrypt (`raw/live_fix_probe.json` → `navigation`):**
  - Natural scrolled Status (`scrollTop=900`) → real sidebar/drawer Help click: overlay span **506ms**, 45 overlay samples, `maxTargets=3`, `maxOverlays=1`, `clears=[]`, final `#/how scrollTop=0 overlays=0 items=0 pending=0`; frames `frames/help_scrolled_0..2.jpg`, shots `help_scrolled_overlay_early/mid/settled.jpg`; Help targets include TOC/cards and overlay height stays ≤ viewport (640px).
  - Deterministic injected post-engine scroll event at reset target top=0: immediately before/after `overlays 1→1`, `items 1→1`, `clears 0→0`; span **515ms**, final `overlays=0/items=0`; proves event-order independence (reset event arriving after reveal creation is suppressed).
  - Natural scrolled Status (`scrollTop=900`) → real `[data-shop-entry]` click: span **507ms**, `maxTargets=5`, `maxOverlays=1`, `clears=[]`, final `#/shop overlays=0 items=0`; shots `shop_scrolled_overlay_mid.jpg`, `shop_scrolled_settled.jpg`.
  - Real user scroll during active reveal: setting `scrollTop=420` + scroll event synchronously yields `overlays=0`, `items=0`, `pending=0`, `scrollVisible=visible`, `owner=null` (existing ownership contract preserved).
  - Rapid route sequence settles 0/0; palette opens, typing `мод` preserved, `overlays=0`, Escape closes.
- **Heartbeat (`raw/live_fix_probe.json` → `heartbeat`, `heartbeatNarrowWebK`):**
  - 860×640: `rows=15 cols=72` full recipe, `sw=cw=733`, `fits=true`; 480×640 `rows=26 cols=42 sw=cw=390`; 390×844 `rows=26 cols=42 sw=cw=308`; 320×700 `rows=26 cols=32 sw=cw=238`; 12px, trace/block digits/% present, no overflow.
  - Simulated live Web K content widths: 293px → `cols=40 sw=cw=293 fits`; 223px → `cols=30 sw=cw=223 fits` (measured `hbCh=7.225`, no innerWidth scrollbar overshoot). `shots/heartbeat_860x640.jpg`, `heartbeat_390x844.jpg`, `heartbeat_320x700.jpg`.

## Verification run

- **Probe command:** `/home/node/.venvs/adminbot/bin/python plans/features/admin-ui-r2-corrective-03/evidence/live-fix/scripts/probe_live_fix.py` → `RC=0`, **125/125 checks passed**, 0 page errors, raw `raw/live_fix_probe.json` (fixture fault `long_help=true`, budget `75/200`, `45105/500000`).
- **Targeted JS:** `raw/tests_summary.txt` — passing: `admin_ui_r2_corrective`, `admin_ui_r2_ascii_addendum`, `admin_ui_r2_effect_fidelity`, `admin_ui_r2_round2_regressions`, `admin_ui_r2_corrective_03`, new `admin_ui_r2_live_fix_03`, `evol_w11_controls`, `admin_ui_r2_full_migration`, `p0_disk_status_thresholds`, `evol_glass_seam`, `round1022_help`. Known pre-existing base failure `round1025_hotfix7_shell_glass_heartbeat_test.js` (stale `APP_VERSION` literal) left untouched.
- **Targeted Python:** `raw/tests_summary.txt` — 123 passed, 3 pre-existing known failures (`test_webapp_evol_w11_controls`: two CSS audits + stale live e2e expecting removed `.ctl-progress__track`), 2 warnings; earlier subset 85 passed. `test_webapp_asap_ui02_delta.py` separately has pre-existing `test_no_magic_z_index_outside_decorative_in_card` failure (unrelated; no z-index changes here).
- **Vendor provenance:** `raw/provenance_verify.txt` — esbuild 0.28.2 rebuild byte-identical (`ascii-rest.js` `ab3e9124…`), patch reverse/forward reproduces original/src, `sha256sum -c SHA256SUMS.txt` all OK, patch SHA `77206e6e…`.

## Residual gaps / honest limits

- **Live Telegram Mini App re-acceptance is pending:** this candidate is not deployed (no version bump here). Official Web K 480×640/390/320 and real profile/gateway were **not touched**; Orchestrator/Reviewer should bump 2.58.370, deploy, and repeat the real Mini App check (especially real Web K 15px scrollbar widths 465/305 and 195px Oversight container).
- Fixture probe ran headless Chromium/SwiftShader on the loopback server without Telegram/network; 195px / 293px / 223px live-like widths were reproduced by setting the actual measured container width in the app and invoking the existing `_syncNeuralBarFitPx`/`heartbeatAsciiOpts` path (not by using production).
- `raw/live_fix_probe.json` before/after live data is referenced from reviewer-owned `/workspace/adminbot/evidence/...`; no secrets, initData, session, cookies, QR, or profile data were read/stored.

## Evidence map (this directory)

- `README.md` — this report (before/after, measurements, limits).
- `raw/live_fix_probe.json` — full 125-check probe measurements (Help, bars/narrow195, navigation/race, heartbeat, palette/rapid, pageErrors).
- `raw/provenance_verify.txt` — esbuild rebuild + patch reverse/forward + SHA256SUMS verification.
- `raw/tests_summary.txt` — targeted JS/Python test outputs and known pre-existing failures.
- `scripts/probe_live_fix.py` — rerunnable probe (uses `evidence/scripts/fixture_server.py` extended with `long_help` + budget fault fields).
- `shots/*.jpg` — rendered views: `help_{480x640,390x844,320x700,1440x900}_top`, `help_320x700_pre_table`, `oversight_{480x640,390x844,320x700,narrow195}_bars`, `help_scrolled_overlay_{early,mid}`, `help_scrolled_settled`, `shop_scrolled_overlay_mid`, `shop_scrolled_settled`, `heartbeat_{860x640,390x844,320x700}`.
- `frames/help_scrolled_{0,1,2}.jpg` — sequential cipher→frontier→settled frames for scrolled Status→Help.
