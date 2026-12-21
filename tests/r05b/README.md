# R05B reviewer motion harness (`tests/r05b/`)

Independent, reviewer-owned test/measurement harness for R05B (continuous
scroll, Particle Select coverage, background isolation, layout). It does not
modify product files, production, Telegram, DB or secrets. Spec files under
`plans/` are reference copies and are never staged by this harness.

## Components

- `select-landing.mjs` — §7.1 fast regression of the original vendor
  `ParticleSelectVanilla.ts` functions (292×250 grid, step 3, five zones, MAE<1).
  Runs with Node that has `module.stripTypeScriptTypes` (verified Node 22.24.0
  in this container; spec target Node 24).
- `roi_gate.py` — §7.2 M1 NumPy ROI metric + `require_all_ok()` fail-loud helper.
  Self-test proves math only, not product acceptance.
- `bg_metrics.py` — §5/BG3 periodic peak + long-edge analyzer with synthetic
  128px-tile/flat controls.
- `stand.py` — wraps the existing browser test stand
  `plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py`
  and extends only runtime fixture data (5 scope rows, canonical module groups
  5+2, 10 model tasks, fixed fixture clock). Real `web/` files are served.
- `capture_motion.py` — Playwright harness using system Chromium
  (`/usr/bin/chromium`, override with `R05B_CHROMIUM`) with deterministic
  virtual clock stepping (rAF/timers/performance.now) for A/control-B pairs and
  ordinary non-frozen run for performance.
- `pngutil.py` — PNG decoder via ImageMagick `convert` or pure Python fallback.

## Environment

Requires Python with `numpy` and `playwright` (verified in
`/scratch/r05-venv312/bin/python`), Chromium/`convert`, and Node with
`stripTypeScriptTypes`. No network, tokens or `.env` are needed; all endpoints
are loopback fixture routes.

## Commands (from repository root)

```bash
node tests/r05b/select-landing.mjs                 # FAIL on old base 5d97fe208
/scratch/r05-venv312/bin/python tests/r05b/roi_gate.py
/scratch/r05-venv312/bin/python tests/r05b/bg_metrics.py
/scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --suite baseline --out evidence/r05b-motion/<sha>
# focused sections:
/scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --suite scroll --route status
/scratch/r05-venv312/bin/python tests/r05b/capture_motion.py --root . --suite background
```

Suites: `selftest`, `selectors`, `scope`, `scroll` (or
`scroll_status`/`scroll_modules`/`scroll_ai_llm`), `background`, `layout`,
`performance`, `mutations`, `baseline`, `all`.

Outputs are written to `--out` (default `evidence/r05b-motion/<sha>/`):
`coverage.json`, `selectors.json`, `background.json`, `layout.json`,
`performance.json`, `mutations.json`, plus `raw/` artifacts (JSON diagnostics,
selected A/B frames, crops, layer frames, cold-gesture shots). Full A/B frames
are kept only for selected key frames by default; `--keep-all-frames` keeps all.

## Scope and explicit limits

- Deterministic captures use a test-only virtual clock after boot; A/B pairs
  share identical DOM, scroll/layout, background and data; B hides only the
  measured effect layer and restores its mask CSS. No product globals are
  mutated.
- Targets come from explicit DOM selectors (`TARGET_SPECS`) and scenario
  fixtures before masks; product `_scrollBlocks`/cache/telemetry is never used
  to derive targets (diagnostics only).
- Headless Chromium/SwiftShader on Linux is not Android Telegram WebView;
  visual/touch/DPR profiles beyond 1366×768 DPR1 baseline are not yet all run.
- Live production/Telegram acceptance, real device checks, full candidate
  mutation injection (§7.4) and 10×/20-minute performance campaigns (§7.3)
  remain follow-up work on the merged candidate.
