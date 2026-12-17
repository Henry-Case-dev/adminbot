# IMPLEMENTATION — candidate identity and changed files

- Base product: `2.58.346`, commit `70a34a62d`, tree `48880cc8`.
- Product candidate: `074e37ab5` on `feature/admin-ui-r2-prototype`
  (prototype `cd06b8f03` + review fixes `ff9f0e170`, `d1c938708`, `bc52b93e9`,
  `074e37ab5`; evidence-only commits follow on the same branch).
- Branch: `feature/admin-ui-r2-prototype`.
- No backend/API/database/settings changes. Only existing frontend entry files
  are touched; the rest is new frontend modules, vendored original engines and
  evidence.

## Product diff

- `web/index.html`: opt-in stylesheet + vendor/original engine scripts +
  `<neural-console>`; `web/app.js`: registers the three Vue components only
  when `window.__NeuralConsole` exists.
- `web/static/neural/neural.css`, `neural-scene.js`, `neural-console.js`,
  `neural-frame.js`, `neural-ascii.js`, `neural-vendor.js`.
- `web/static/neural/vendor/canvas-ui/` — original Canvas UI Vanilla TS from
  `DavidHDev/canvas-ui` revision `004b8332a4cc63b49a0d56c62a5f34e1245c75ee`
  (four components, MIT + Commons Clause in `LICENSE.md`, `PROVENANCE.md`),
  plus `src/` with the minimal Adminbot raster-source compatibility patch and
  `canvas-ui.js` bundle.
- `web/static/neural/vendor/ascii-rest/` — 12 original ascii.rest TypeScript
  recipes (spinners, skeleton, progress-bar, digital-clock, kotlin, wave-text,
  scramble, heartbeat, gauge, radar, sparkline, not-found) from
  `bas3line/ascii` commit `5f46144f3071fa83353db60fa50902520ae1eabc`, MIT
  license + provenance, compiled `ascii-rest.js`.
- `web/static/neural/vendor/html2canvas.min.js` (1.4.1, MIT, provenance) —
  used only as bounded local raster capture fallback when native
  HTML-in-Canvas is unavailable.
- `web/static/neural/brain/prisma-atlas.png` — side-view elongated brain
  silhouette (frontal/occipital/temporal/brainstem/cerebellum) with dense
  white/ice-blue dither/ragged edges; rebuild via `tools/neural_brain_render.mjs`.
- `web/static/neural/vhs-grain.png` + `tools/neural_vhs_grain.mjs` retained
  only as the non-engine CSS fallback tile.

## Original engine integration

- VHS, Decrypt Reveal and Particle Scroll use the vendored original Canvas UI
  engines/shaders. Native HTML-in-Canvas is used when available; otherwise a
  bounded section raster snapshot feeds the original shader
  (`raster: true` compatibility patch preserves original GLSL/algorithm).
- Particle Select uses original `createParticleSelect` (no HTML capture needed)
  inside the existing `NeuralSelect` Vue adapter.
- Particle Scroll keeps the original shader/particle algorithm; raster mode
  draws dust over the live DOM (transparent base) and is layered above VHS.
- ASCII components call original ascii.rest recipe modules; progress bars pass
  real labels/percent values through the adapted progress-bar recipe; skeleton
  and sparkline use original recipes; no custom glyph algorithms remain.

## Local preview

```bash
python evidence/admin-ui-r2-prototype/preview/server.py --port 8879
# http://127.0.0.1:8879/web/?ui=neural
# http://127.0.0.1:8879/web/?ui=neural#/ai/llm
```

Preview is local fixture-only; production backend/data are never touched.

## Evidence tree

```
evidence/admin-ui-r2-prototype/
  BASELINE.md / DESIGN-NOTES.md / EVIDENCE.md / IMPLEMENTATION.md / README.md
  preview/server.py
  baseline/ screenshots/ screenshots-v2/ reference-comparison/ video/
  SHA256SUMS.txt   # hashes of product + vendor + evidence files
```

## Verification

- `node --check` all `web/static/neural/*.js` and `vendor/*.js`; `py_compile`
  preview server; manifest and Git blob identity checked; rendered Playwright
  checks and results are in `EVIDENCE.md` and `evidence/review-source-inputs-admin-ui-r2/executor4/`.
