# R05B MOTION — baseline measurement on old build

- **Base commit:** `5d97fe2082bb327985b518dfdc71a491b6fec9f8` (`release/2.58.375-r05`, before R05B fixes)
- **Worktree/branch:** `/scratch/worktrees/b09e23f3a1543f6e/R05B-MOTION-3b820e2abba3-98f53c67`, `feature/r05b-motion`
- **Status:** baseline defects reproduced with independent harness; **not** a product acceptance pass.
- **Environment:** existing fixture stand + real `web/` tree; headless Chromium 156/SwiftShader via Playwright; 1366×768 DPR1 unless noted; loopback only, no production/Telegram/DB/secrets.
- **Commands run (exact):**
  ```bash
  node tests/r05b/select-landing.mjs
  /scratch/r05-venv312/bin/python tests/r05b/roi_gate.py
  /scratch/r05-venv312/bin/python tests/r05b/bg_metrics.py
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite selftest
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite selectors
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite scope
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite scroll --route status
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite scroll --route modules
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite scroll --route ai_llm
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite background
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite layout
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite performance
  /scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --out evidence/r05b-motion/5d97fe2082bb327985b518dfdc71a491b6fec9f8 --suite mutations
  ```
  All harness runs exited 0 (the baseline `select-landing.mjs` intentionally exits 1 on old build). No harness errors were logged in any section (`errors_count: 0` in run summaries).

## 1. Fast selector regression (§7.1)

`node tests/r05b/select-landing.mjs` **fails as required** on base:

- `side=1`: `count=8051`, `bands=2`, `mae=85.75421686746985` (need `bands=5` and `mae<1`)
- `side=-1`: `count=8051`, `bands=2`, `mae=85.06265060240987`
- Node in container: v22.24.0 with `module.stripTypeScriptTypes` available.
- Evidence: `raw/selftests.json`.

`python tests/r05b/roi_gate.py` prints `ROI self-test OK`; `bg_metrics.py` prints
`BG metrics self-test OK`. These prove harness math only.

## 2. P01 Menu opening (5-row scope list, §4.2/§7.2)

Fixture extension gives 5 scope options (`global` + 3 chats + 1 DM; panel
`260×257.7` at `[945.1, 51]`, 5 `.scope-option` rows).
Deterministic 12 samples at 33 ms with A = normal, B = same open menu at same
coordinates with only `.nc-scope-select-effect` hidden:

- `scope.row.0`: hit 12/12, peak 0.0923 -> **ok** (particles only near first row)
- `scope.row.1`: hit 12/12, peak 0.2891 -> **ok**
- `scope.row.2`, `scope.row.3`, `scope.row.4`: hit **0/12**, peak **0.0**, run 0 -> **FAIL**
- `roi_gate_all_ok: false`; search-field control max diff 0.0; outside-panel
  control max diff 0.0.
- Selected evidence: `raw/frames/scope/f00_open_A.jpg`, `f05_mid_A.jpg`,
  `f11_end_A.jpg` and `_B_control.jpg`, `raw/crops/scope_*.jpg`,
  `coverage.json -> scope_open`.
- Interpretation: old build only animates the active/first area; rows 3–5
  (and the bottom of the list) are static — matches "light horizontal mass on
  first row, rest static".

## 3. Scroll coverage, masks and source (§3, §7.2)

Independent target ground truth comes from explicit DOM selectors before masks
(`TARGET_SPECS` in `capture_motion.py`), never from `_scrollBlocks`, cache or
drawn telemetry. Frames are deterministic 17 ms virtual-clock steps, scroll
down then up; A = normal, B = same DOM/scroll position with
`.nc-scroll-overlay` hidden and `[data-nc-scroll-mask]` text restored. No pair
was invalid (`invalid_pairs: 0`); all pairs had identical scrollTop.

### Status (`#/`, 19 scene blocks, 21 DOM targets, 32 frames; `coverage.json -> scroll_status`)

- `roi_gate_all_ok: false`; **6 failed targets**:
  - `cell.state:0/1/2` ("OK —" status cells): hit **0**, peak 0.0075/0.0034/0.0033, run 0 (eligible 20/16/18), while ancestor was masked 13/11/9 frames.
  - `action.copy:0/1/2` ("Копировать" buttons): hit **0**, peak ≤0.0008, run 0, while ancestor masked 13/11/9 frames.
- Copy buttons are descendant controls hidden from the content raster by
  `isDescControl`/stripShape and only restored native text by CSS; they never
  receive particles. Status cells show near-zero effect despite parent mask.
- Scene selection: `nc-home-hero` is one block `1066×855.8` (includes summary,
  quick links and model table); `.intel-card` stripOnly parent; `.status-health`
  etc. Blocks total 19, cached snapshots 2 at the captured point; cache alpha
  sample had 0.0123 ink fraction.
- Cold first gesture (`wait_ms=0`, first real wheel 320 px): `scrollTop=320`,
  scene has 19 blocks but `cacheSize=1` (one snapshot), one mask; overlay
  visible and `data-scroll-effect=1`. First gesture sees partial coverage
  (1 of 19 blocks cached) rather than the whole surface.
- Evidence: `raw/frames/scroll_status/f00_A.jpg`, `f15_A.jpg`, `f31_A.jpg` + B,
  `raw/crops/scroll_status_*.jpg`, `raw/shots/cold_first_gesture_status.jpg`.

### Modules (`#/modules`, fixture groups 5+2, 50 DOM targets, 32 frames; `coverage.json -> scroll_modules`)

- `roi_gate_all_ok: false`; **23 failed targets**:
  - all 4 `.module-filter-btn` controls (`Все`, `Включены`, `Выключены`, `Требуют внимания`): hit 0, peak 0.0 (toolbar excluded wholesale by `SCROLL_EXCLUDE` `.module-toolbar`).
  - all 7 `[data-module-open]` / card `button` actions ("Открыть"): hit 0, peak 0.0 (descendant control excluded from raster; CSS restores native text).
  - card states for `mod_summary`, `mod_random`, `mod_images` ("Состояние неизвестно Измерение не подтверждено"): hit 4/18, run 2 (<3) -> fail.
  - card titles for `mod_vision`/`mod_reminders`: hit 1, run 1 -> fail.
  - Protected input `.module-search` control: diff 0.0, not masked -> stays readable (recorded separately in `protected_controls`, not a gate failure).
- Scene blocks: only **2** `.module-group` blocks (5-card and 2-card); cards
  are swallowed as descendants of the chosen group, toolbar separated.
- Cold first gesture (wheel 292 px): `blocks=2`, `cacheSize=2`, `masks=1`,
  overlay visible, `data-scroll-effect=1`.
- Evidence: `raw/frames/scroll_modules/*.jpg`, `raw/crops/scroll_modules_*.jpg`, `raw/shots/cold_first_gesture_modules.jpg`.

### AI task list (`#/ai/llm`, 10 fixture task rows, 53 DOM targets, 36 frames from scrollTop 620; `coverage.json -> scroll_ai_llm`)

- `roi_gate_all_ok: false`; **10 failed targets**: every task action
  `[data-model-task-edit]` "Настроить" (hit 0, peak 0.0, eligible 10–22).
  All 10 rows/cells themselves reached the gate; the long list card
  `.model-tasks card` is selected as **one block** `1066×1059.5` (height below
  old strip threshold `1.55*684=1060`), so per-line/column control is not
  independent.
- Cold first gesture (wheel 320 px): `blocks=7`, `cacheSize=1`, **`masks=0`**
  (overlay visible, `data-scroll-effect=1`): no masked content despite active
  flag; first-gesture source missing on that path.
- Evidence: `raw/frames/scroll_ai_llm/*.jpg`, `raw/crops/scroll_ai_llm_*.jpg`, `raw/shots/cold_first_gesture_ai_llm.jpg`.

## 4. Background isolation (§5/BG3)

Full result: `background.json` (copy in `raw/background_isolation.json`),
frames `raw/layers/`. Sequence captured separately: Thread only → Thread +
injected test-only empty glass → Thread + VHS → real content → active Scroll →
Decrypt route transition (observed, `raw/layers/decrypt_active.png`).

- **Engine:** `threadOk=true`, `threadBackend=webgl2`, `glLost=false`,
  `vhsExists=true`, `.nc-vhs.has-engine`, bg canvas 984×553.
- **Thread only (WebGL, 12 phases):** luma min/max 12.285/12.365, luma motion
  0.08, mean frame diff 0.0992; no periodic flags (`period_report.flagged: []`),
  focus 96/128 ratios <=1.205.
- **VHS geometry redraw:** `_vhsEls` has 17 items: 9 panel, 3 heading, 2 box,
  2 bar, 1 sidebar; 10 with border stroke (`strokeRect`). Sample shows
  `.module-group`/card/panel boxes repainted. Stale geometry probe: after
  scrolling 180 px without a VHS draw, `_vhsEls` still has old box positions
  `[242,72,1106,938]`, `[262,222,1066,490]` while live cards are at y=68/306/...
  (`background.json -> vhs_geometry`). Thread+VHS layer has 4 long horizontal
  edges detected.
- **Brightness jump (`data-scroll-effect`):** background-only luma drops
  **14.965 → 13.131 (−1.834, −12.25%)** when active. Computed CSS changes
  simultaneously: `.nc-bg canvas` opacity `0.68 → 0.4216` (and contrast
  `1.06 → 1`), `.nc-vhs-output` opacity `0.24 → 0.12`. Saved:
  `raw/layers/brightness_bg_no_scroll_effect.png`,
  `..._with_scroll_effect.png`.
- **WebGL unavailable / Canvas2D fallback:** `threadOk=false`,
  `threadBackend=canvas2d`, `vhsExists=false`, `.nc-vhs` has no `has-engine`;
  computed `::after` shows `background-image: url(vhs-grain.png?v=1)`,
  `background-size: 128px 128px`, `display:block`, `opacity:0.12` (and
  `::before` repeating-linear-gradient). 12-phase analysis flags period 128
  on rows (ratio 4.996, 12/12 phases) and cols (ratio 3.062, 12/12), cols 96
  ratio 2.522 (12/12), plus many unknown-period hits (225) that are triage noise/aliases of the 4 px CSS
  scanline and fine grain (not all independent seams; see review.md).
- **Analyzer controls:** injected 128 px tile control flags period 128 (rows
  and cols, `tile128_flagged:true`); flat empty control: no periodic flags,
  luma motion 0.0, frame diff 0.0, luma std 0.0 -> `empty_fails_motion_and_contrast:true`.
  This proves the detector can distinguish a tile from flat, and that empty
  background fails motion/contrast checks.

## 5. Layout (§6)

`layout.json`, screenshots `raw/shots/layout_<size>/`.

- **Modules 5-card group** (`communication` group has 5 cards; `memory` 2):
  - 1600×1000: rows **[4, 1]** — fifth card alone in second row; group
    header/list width delta **+52 px** (header wider than list).
  - 1366×768: rows **[3, 2]**, width delta 0.
  - 390×844 and 360×800: 1 card per row (5 rows), width delta 0; no horizontal
    overflow (`overflowX:false`).
  - `.module-list` has no `data-count` attribute (`has_count:false` all sizes).
- **Status gaps:** summary bottom → models top: **291.8 px** (1600×1000),
  **170.4 px** (1366×768), **532.1 px** (390×844), **505.9 px** (360×800);
  quick links sit under brain on desktop (14 px gap) and overlap summary
  bounds horizontally; mobile order summary → quick links → brain.
- **Heartbeat tip:** opened via real focus+Enter; `#hb-tip` present on all
  sizes but `fullyVisible:false`, clipped by `viewport-bottom`, `scroller-bottom`
  and ancestor overflow (`clippedBy: "viewport-bottom+scroller-bottom+ancestor-overflow"`).
  Tip rect at 1366×768: `[626.6, 666.1, 320, 139.7]` extends below viewport
  768; mobile 360×800 tip bottom > 800. Screenshots
  `raw/shots/layout_*/status_heartbeat_tip.jpg`.
- **Module texts:** 4 visible cards show `Состояние неизвестно` +
  `Измерение не подтверждено` (count 4); no `Нет данных о работе` (0) and no
  `Проверяем` (0) — matches repeated unconfirmed text defect.
- Open **layout gaps/limits:** module catalog fixture has 2 groups (5+2), not
  all 1/4/5/6/9 module-count variants; U02 reduced-motion/keyboard/ACL and
  long help/modal layouts were not included in this baseline pass.

## 6. Performance ordinary run (§7.2/§7.3 preliminary)

`performance.json` (headless Chromium/SwiftShader, 1366×768 DPR1, not Android):

- Startup app-ready: cold median **780.8 ms** (3 new contexts), warm median
  **736.3 ms** (3 reloads). Baseline 2.58.375 has no post-fix comparison yet.
- Ordinary wheel scroll (#/, 10 wheels × 110 px): distinct rAF intervals
  count 30, p50 **116.6 ms**, p95 **233.4 ms**, p99 **300.0 ms**, max 300 ms
  (196 callbacks total; many same-frame callbacks excluded by >0.5 ms filter).
- Long tasks: 2 entries, total 376 ms, max 274 ms (PerformanceObserver longtask).
- Wheel→scroll/rAF latency (in-page): 10 samples, p50 **18.9 ms**, p95 **269.3 ms**,
  max 269.3 ms.
- Cache wrapper (`_scrollSnapUsable` calls during scroll): 68 hit / 1 miss /
  69 calls; skip groups at end: blocks 19, stripOnly 1, snapshot 2, fallback 0,
  no_cache **17**, masked_now 1. This reflects the partial cache coverage and
  is not a hit-rate claim for all blocks.
- Contexts/ memory: getContext calls webgl2 **7**, webgl 0, 2d **134**;
  JS heap before/after 52.6 MB → 55.9 MB; DOM nodes/canvases captured in
  `performance.json`.
- Limits: only 3 cold/warm starts, one scroll run, no 10×/20-minute campaign,
  no Android device/WebView, no production comparison yet.

## 7. Selector registry (`selectors.json`)

- Template scan: **110** `<select` tags in `web/index.html`; `multiple` tags 0;
  7 with ids; spec focus lines found on 1083, 5020, 6919, 6935, 23304 (line
  1835 in template has id `module-history-filter` at line 1834; parsed).
- Mounted DOM scan across 14 routes/panels: 12 `<select>` instances seen; all
  12 have `.nc-native-select-hidden` + sibling `.nc-native-select-root` and
  `effect:true` marker; distinct mounted id only `roles-mobile-select` in the
  fixture (most template selects are behind tabs/modals not mounted on current
  fixture routes — known coverage gap).
- 24 visible custom choice groups (`module-filters`, `model-tasks__filter`,
  `scope-trigger` listbox, `workspace-tabs`, `model-center__tabs`,
  `oversight-tabs__row`, `speech-tabs`, `roles-page__tabs`, `roles-page__list`,
  etc.) have no `[data-fx-choice]` / old-base choice adapter (expected on old
  build; gaps listed in `selectors.json -> known_gaps`).
- `multiple` and `size>1` selects are not mounted in the baseline fixture;
  need a follow-up fixture/modal for §4.3 P06. Drawer on `ai_llm` was opened,
  but no select rendered in the opened editor state in this fixture snapshot.

## 8. Preliminary mutation plan/results (`mutations.json`)

- Executed: `old_select_landing = FAIL_AS_EXPECTED`; `roi_gate` and
  `bg_metrics` self-tests PASS (math only); synthetic gates reject
  no-particles, one-frame flash, two-frame flash, first-row-only menu, and
  accept all-five-rows positive control.
- Planned real candidate injections (§7.4 M01–M11: all particles off, one
  column missing, first row only, canvas under opaque card, plain text hide,
  static raster, one-frame flash, popup +80 px, 128 px grid, frozen bg, stale
  mask) are listed but **not yet run**; they require the merged candidate.

## Not yet verified / limitations (honest baseline)

- No candidate build exists on this branch; no post-fix PASS is claimed.
- No live production or Telegram delivery check was possible/performed here;
  owner/Reviewer follow-up will run on the merged candidate after deployment.
- No Android Telegram WebView/device, DPR 2/3, 125% scaling, or the full
  §7.3 S01–S10/P01–P07/B01–B02/U01–U03 matrix was run yet; this baseline
  covers the required initial harness, old-build reproduction and preliminary
  metrics. All targets/ROIs use independent DOM selectors; product cache
  telemetry is used only for diagnostics/performance, never for ground truth.
- Continuous raw frames beyond selected key frames are reproducible with
  `--keep-all-frames`; baseline evidence stores selected key frames/crops and
  full JSON metrics to keep the repository compact.
