# IMPLEMENTATION — candidate identity and changed files

- Base product: `2.58.346`, commit `70a34a62d`, tree `48880cc8`.
- Candidate commit: `b2ac7d36174ff4ba040e5dfbeadebb0cca18f8f5`
  (`feat(admin-ui): Neural Console visual prototype (opt-in ?ui=neural)`).
- Branch: `feature/admin-ui-r2-prototype` (worktree
  `WorkspaceData/worktrees/.../EPIC-ADMIN-UI-REDESIGN-...`).
- No backend/API/database/settings changes. Only the two existing frontend
  entry files are touched; the rest is new frontend modules and evidence.

## Product diff

```
web/app.js                                  +10
web/index.html                              +12
web/static/neural/neural.css                +1246
web/static/neural/neural-scene.js           +1137
web/static/neural/neural-console.js         +1324
web/static/neural/neural-frame.js           +180
web/static/neural/neural-ascii.js           +172
web/static/neural/brain/prisma-atlas.png    (generated)
web/static/neural/vhs-grain.png             (generated)
tools/neural_brain_render.mjs               +437 (asset build tool)
tools/neural_vhs_grain.mjs                  +59  (asset build tool)
```

`web/index.html` adds the opt-in stylesheet, four self-hosted scripts before
`app.js`, and `<neural-console>` inside `#app`. `web/app.js` registers the
three Vue components only when `window.__NeuralConsole` exists. The old UI,
routes, APIs and config contracts are not otherwise modified.

## Evidence tree

```
evidence/admin-ui-r2-prototype/
  BASELINE.md
  DESIGN-NOTES.md
  EVIDENCE.md
  IMPLEMENTATION.md
  preview/server.py          # local-only real-frontend + API fixture server
  baseline/                  # old UI before the prototype
  screenshots/               # rendered states (webp)
  reference-comparison/      # owner originals vs prototype crops
  video/neural-console-walkthrough.mp4
```

## Local preview

```bash
python evidence/admin-ui-r2-prototype/preview/server.py --port 8879
```

Open `http://127.0.0.1:8879/web/?ui=neural` (home) or
`.../web/?ui=neural#/ai/llm` (settings). Add `&fault=0` for the healthy
fixture. Without `?ui=neural`, `/web/` is the untouched current admin.

## Generated assets

- `prisma-atlas.png` — 8×4 × 320×280, 32 frames, alpha, 2.3 MB. Rebuild:
  `node tools/neural_brain_render.mjs`.
- `vhs-grain.png` — 96×96 deterministic grain tile, 13 KB. Rebuild:
  `node tools/neural_vhs_grain.mjs`.
- Both are local, self-hosted, cache-busted via `?v=__APP_VERSION__` or the
  scene's `VERSION` constant. No external CDN.

## Verification run

- `node --check` on all `web/static/neural/*.js` and both tools.
- `python -m py_compile evidence/admin-ui-r2-prototype/preview/server.py`.
- `git diff --check` clean.
- Rendered checks and results are in `EVIDENCE.md`.
