# R05B-BG evidence (BG1–BG3)

- Base: `5d97fe2082bb327985b518dfdc71a491b6fec9f8` (`release/2.58.375-r05`)
- Branch: `feature/r05b-bg` (worktree `R05B-BG-17fa06d1bd7a-bf4ffb57`)
- Scope: BG1–BG3 only; prompts, personality, prices and rights untouched.

## Changes

- **BG1** `neural-scene.js`: VHS signal section 2 no longer walks DOM geometry
  or paints stale panel/heading/brain rectangles. `_prepareVhsField` copies the
  existing background canvas into an offscreen buffer on the same tick
  immediately after the background render, only at the VHS source cadence
  (120/200/300 ms); `_drawVhsSignal` draws that live field at alpha `0.32`
  (safe fallback hatch/dashes/interference remains when field is unavailable,
  empty, `glLost`, or equal to the VHS/output canvas). `_collectVhsGeometry`,
  `_paintVhsBrainPatch`, `_vhsEls`, VHS geometry observers/scroll hooks removed.
  Shader parameters, VHS sync/phase and Canvas UI adapter unchanged.
- **BG2** `neural-scene.js`: `_render2d` upscales composed buffer with
  `imageSmoothingEnabled=true` / `imageSmoothingQuality='high'`. `HATCH_FS`
  staggers every second halftone dot row by half a step and lowers `hd`
  contribution from `0.8` to `0.5`, keeping both diagonals and grain.
  `neural.css`: removed all four `vhs-grain.png` tiled rules (`96/128px`) and
  replaced with one canonical `--nc-vhs-grain` full-screen generated layer
  (`100% 100%`, `no-repeat`) produced by `_syncVhsGrainFallback` only while no
  `has-engine` is active and recreated only on viewport resize. Removed global
  `data-scroll-effect="1"` opacity/filter jumps for `.nc-bg canvas` and
  `.nc-vhs-output`; state marker and settle restore kept.
- **BG3** `tests/r05b/bg_measurement.py` + `test_bg_measurement.py`:
  uncompressed RGB adjacent-line energy profiles per axis, repeated-peak lag
  energy vs neighbor-shift median (ratio > 1.5 on >=3 lines in >=8/12 phases),
  explicit 96/128 CSS px and DPR scaling, unknown 24–256 CSS px scan, 12 phases,
  long single seam edges (persistent same-position edge across phases), free
  DOM-box mask, and independent empty/frozen/contrast failures. Positive tile
  and single-edge fixtures fail; clean moving field passes.
- Tests added: `tests/js/r05b_bg_test.js`, `tests/r05b/test_bg_measurement.py`,
  `tests/r05b/test_bg_browser.py`, `tests/r05b/bg_measurement.py`,
  `tests/r05b/fixture/bg_fixture.html`. Updated obsolete R05 source-contract
  assertions in four existing JS tests for the new BG1/BG2 contracts.

## Commands and results

```text
node --check web/static/neural/neural-scene.js                 -> OK
git diff --check                                               -> clean
node tests/js/r05b_bg_test.js                                  -> R05B-BG-OK
/scratch/r05-venv312/bin/python -m pytest \
  tests/r05b/test_bg_measurement.py tests/r05b/test_bg_browser.py -q
  -> 9 passed (5 unit + 4 browser)
node tests/js/admin_ui_r2_corrective_test.js                   -> ADMIN-UI-R2-CORRECTIVE-OK
node tests/js/admin_ui_r2_effect_fidelity_test.js              -> ADMIN-UI-R2-EFFECT-FIDELITY-OK
node tests/js/admin_ui_r2_round2_regressions_test.js           -> ADMIN-UI-R2-ROUND2-REGRESSIONS-OK
node tests/js/admin_ui_r2_full_migration_test.js               -> ADMIN-UI-R2-FULL-MIGRATION-OK
node tests/js/admin_ui_r2_corrective_03_test.js                -> ADMIN-UI-R2-CORRECTIVE-03-OK
node tests/js/admin_ui_r2_corrective_04_test.js                -> ADMIN-UI-R2-CORRECTIVE-04-OK
node tests/js/r05_fx_effects_test.js                           -> R05-FX-EFFECTS-OK
node tests/js/r05_route_ui_test.js                             -> R05-ROUTE-UI-OK
node tests/js/r05_perf_entry_test.js                           -> R05-PERF-ENTRY-OK
node tests/js/r05_ux_screens_test.js                           -> R05-UX-SCREENS-OK
/scratch/r05-venv312/bin/python -m pytest \
  tests/test_r05_ux_screens.py tests/test_r05_perf_entry.py -q -> 15 passed
# R04 browser regressions passed after pointing Playwright at the available
# cached Chromium 1259 via a temporary /tmp/opencode 1260 symlink:
PLAYWRIGHT_BROWSERS_PATH=/tmp/opencode/ms-playwright \
TMPDIR=/tmp/opencode TMP=/tmp/opencode TEMP=/tmp/opencode \
/scratch/r05-venv312/bin/python -m pytest \
  tests/test_r04_01_scroll_regression.py \
  tests/test_r04_06_shop_scroll_regression.py -q               -> 5 passed
```

Without the temporary browser-path mapping, the two R04 browser test modules
error at setup with `Executable doesn't exist ... chromium_headless_shell-1260`
(environment Playwright build expects 1260; cache provides 1259). No product
test failed. No skips in the new BG tests. `pytest-asyncio` unset-loop-scope
warning only.

## Representative browser measurements (`measurements.json`)

Isolated 400×400 fixture with real `neural.css`, `neural-scene.js`, CanvasUI,
headless Chromium/SwiftShader, 12 phases, raw RGBA frames (no JPEG):

- WebGL Thread Light: `ok=true`, `contrast_std=32.25`, `motion_mean=5.98`,
  max periodic ratios x/y = `1.04/1.03`.
- VHS signal: `ok=true`, `contrast_std=32.57`, `motion_mean=7.81`, no flagged
  periodic periods; field copy `std=32.84`, motion `10.82`, fallback std `69.0`,
  field contribution `35.72` mean luminance difference (field not invisible).
- DOM/private card inserted after capture: VHS signal bytes identical
  (`dom_private_card_identical=true`) — no DOM capture/stale rectangle source.
- Canvas2D fallback: `ok=true`, smoothing observed `{smooth:true, quality:'high'}`,
  `contrast_std=75.62`, `motion_mean=10.89`, no flagged periods.
- Working engine: `::before`/`::after` computed `display: none`, no fallback
  CSS var generated (`css_var_len=0`).
- Static fallback: 400×400 generated data-URL layer, `background-size=100% 100%`,
  `no-repeat`, `display:block`, opacity `0.12`, no flagged periods, regenerated
  after viewport resize only.
- `data-scroll-effect` toggle: `.nc-bg canvas` opacity `0.68` and filter
  `contrast(1.06)` unchanged off → on → off.

## Residuals / limits

- Live production/Telegram deployment and independent MOTION acceptance are
  outside BG scope and not performed here.
- Browser measurements use headless Chromium/SwiftShader at 400×400 DPR 1 plus
  synthetic DPR/12-phase controls; no Android Telegram WebView capture.
- Full compositor/uncompressed frame review for the six original layer-isolation
  orderings remains with independent Reviewer per spec §5/§7.
