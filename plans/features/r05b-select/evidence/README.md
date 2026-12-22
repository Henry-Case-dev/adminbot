# R05B-SELECT evidence — Particle Select opening/landing/geometry/adapters

- Task: `R05B-SELECT` (spec `plans/ADMINBOT-R05B-FX-CORRECTIVE-SPEC.md` §4.1–4.3, §8).
- Base: `5d97fe2082bb327985b518dfdc71a491b6fec9f8` (`release/2.58.375-r05`).
- Branch: `feature/r05b-select`.
- Product files changed: `web/static/neural/neural-console.js`,
  `web/static/neural/neural.css`, `web/index.html`,
  `web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts`,
  `web/static/neural/vendor/canvas-ui.js` (rebuilt with esbuild),
  `web/static/neural/vendor/canvas-ui/PROVENANCE.md`.
- New tests: `tests/r05b/select-landing.mjs`,
  `tests/r05b/select_registry_test.js`, `tests/r05b/select_adapters_test.py`.
- Fixture browser: Playwright 1.x, Chromium 1259 / SwiftShader headless,
  Linux container; real vendored `canvas-ui.js`, `neural-vendor.js`,
  `neural-console.js` and `neural.css`, synthetic DOM controls. Not live
  Telegram/Android.

## Summary of changes

**P1 — scope list mirror.** `scopePanelSnapshot` now intersects the panel
scroller/content rectangle with the real window viewport. Added
`listOpeningRect(snap)` (union of all visible clipped row rectangles) and
`openingSide(trigger, panel)` (real panel center vs trigger center). Split
scope synchronization into `prepareScopePanel`, `openScopePanel`,
`syncScopePanel`/`syncScopeFocus`, open completion `onScopeOpenComplete`, and
`closeScopeEffect` cleanup. Both early single-row `setFocusRect` calls are
removed; opening passes the whole visible list area and the correct side before
`open()`. `onOpenComplete` generation checked against panel connectivity;
real input during opening is preserved in `pendingFocus` and applied only
after completion; polling/relayout never re-opens, never overwrites the opening
area with the default selected row, and never calls `setFocusRect`/`pulse` for
a non-input focus change (pointer/keyboard/tap only). Zero results destroy the
old particle layer immediately; layout/filter changes stay keyed by
`data-scope-key`; relayout during opening keeps elapsed phase and recomputes
the visible area when its geometry changes. Passive alpha/size is reduced and
the styling remains transparent over the opaque real panel.

**P2 — `ParticleSelectVanilla.ts`.** Overlay `measure()` honors
`config.side === "top"`; `surfaceOnly` `origin()` starts on the requested
edge of the visual area; MODE_IN clamp is restricted to the ordinary trigger
path (`wasHome[i] && !surfaceOnly`), eliminating the old 70% vertical return.
Added optional technical `onOpenComplete` callback (settable through
`setOptions`), fired once on `opening -> open` in `finishOpen`/step and normal
no-motion open, suppressed for `pulse()` local reactions. `closeMenu` in
`surfaceOnly` mode is immediate/tail-free (cancels rAF, hides host/output,
clears renderer, does not acquire a context for close animation). Relayout
during surface opening preserves elapsed phase; passive starts distribute `t0`
by distance to target row and reduce visual intensity only for passive mode.
Bundle rebuilt with the documented reproducible command; byte-identical
repeat verified.

**P3 — registry and all select/choice types.** Added top-level
`CHOICES`/`choiceCandidates`, exposed on `__NeuralConsole`; scope owns exactly
one registration. Registry scans/mutations/cleanup/refcounts cover:
- native `select`: single, optgroup, disabled, empty, dynamic options,
  `v-if`, `v-show` (lazy visible init), reset/value hooks, label/ARIA,
  keyboard pick and one change dispatch;
- `multiple` and `size>1`: native control remains fully visible/interactive
  (ranges, values, keyboard preserved); no array passed to single `pick`;
  local passive impulse on real change; hidden duplicate stays native until
  the visible control initializes;
- removed `.shop-compact` and `data-neural-select-skip` skips;
- common list adapter configured for scope, oversight mobile list
  (`data-oversight-key`, `aria-controls`), palette, roles (permanent selection
  mode), memory search panels and legacy memory results; one owner per
  `aria-controls` pair/panel, keyed rows, real-input-only row pulses, no
  reopen per query char, query text never copied into effect DOM;
- static choice groups (`role=tablist`, `role=radiogroup`, `.module-filters`,
  `.model-tasks__filter`, `.shop-mode-picker`, `[data-fx-choice]` marks on
  memory/stories filters) with local change pulse and no extra menu;
- unmount/route/destroy cleanup removes listeners, observers, rAFs and
  context portals; hidden controls do not allocate WebGL contexts upfront.

## Commands and results

```bash
# from worktree root
node tests/r05b/select-landing.mjs
# old base fail -> new candidate pass (raw/select_landing_base|candidate.txt):
# base: bands=2, mae=85.75/85.06, exit 1; candidate: bands=5, mae=0 both sides, exit 0
node tests/r05b/select_registry_test.js
# R05B-SELECT-REGISTRY-OK
TMPDIR=/tmp /scratch/r05-venv312/bin/python tests/r05b/select_adapters_test.py
# R05B-SELECT-ADAPTERS-OK
TMPDIR=/tmp /scratch/r05-venv312/bin/python plans/features/r05b-select/evidence/scripts/verify_provenance_r05b.py
# PROVENANCE_R05B_OK True; bundle sha256 fa6136ab...
npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts \
  --bundle --format=iife --legal-comments=none \
  --outfile=web/static/neural/vendor/canvas-ui.js
node tests/js/r05_fx_effects_test.js
node tests/js/admin_ui_r2_corrective_04_r0403_test.js
node tests/js/admin_ui_r2_corrective_04_test.js
node tests/js/admin_ui_r2_effect_fidelity_test.js
node tests/js/admin_ui_r2_round2_regressions_test.js
node tests/js/admin_ui_r2_full_migration_test.js
node tests/js/admin_ui_r2_corrective_test.js
node tests/js/r05_ux_screens_test.js
node tests/js/round1025_scope_selector_test.js
node tests/js/evol_glass_seam_test.js
# all 10 exit 0 (raw/existing_js.txt)
TMPDIR=/tmp /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_scope_selector_round1025.py tests/test_webapp_asap_ui02_delta.py \
  tests/test_webapp_hubs_matrix_ui.py tests/test_webapp_evol_w11_controls.py
# 95 passed, 6 failed (raw/existing_python.txt):
#  - 5 pre-existing assertions against untouched app.css/app.js (z-index ladder,
#    matrix/toggle strings, font token) — base files unchanged in this branch;
#  - 1 Playwright launch failure: chromium_headless_shell-1260 absent in cache
#    (test_webapp_evol_w11_controls.py::TestAuditAndLive::test_live_render_w11_e2e).
# App fixture smoke: raw/app_smoke.txt (no page/console errors; scope panel opens
# with passive effect root and 4 rows).
```

## Provenance

- Cumulative `original -> src` patch:
  `plans/features/r05b-select/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r05b.patch`.
- Hashes recorded in `plans/features/r05b-select/evidence/provenance/SHA256SUMS.txt`
  and in `web/static/neural/vendor/canvas-ui/PROVENANCE.md` (R05B section).
- `web/static/neural/vendor/canvas-ui.js` is generated, never hand-edited;
  esbuild 0.28.2 rebuild is byte-identical.

## Residual gaps

- Live Telegram/Android device acceptance and full motion-frame review are
  reviewer-level scenarios (spec §6–7) and were not run in this Builder task.
- The older R05-FX probe `plans/features/r05-fx/evidence/scripts/probe_fx_select.py`
  encodes pre-R05B expectations (single-row opening focus and old zero-result
  root count); it was not overwritten or treated as new evidence.
- The Python static failures listed above are pre-existing unrelated assertions
  against unchanged `web/static/app.css` / `web/app.js` or a missing local
  Chromium 1260 binary.
