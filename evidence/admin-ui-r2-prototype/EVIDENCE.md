# EVIDENCE — Neural Console prototype

## Final validation after second review fixes (product candidate `d2d72f2fd`, 2026-12-17)

Independent non-author Playwright executor5 on exact snapshot `d2d72f2fde43c17c5fcd7b6f75c394d2f7bd715f` — **PASS**, 12/12 checks, no remaining defect in scope:

- VHS is a thin translucent layer over crisp live DOM (computed opacity 0.06,
  mix-blend-mode screen). Home/Settings 1440 and Settings 390×844 standard
  viewport show readable select values/headings/labels and correct ON/OFF
  switch markers (left 25px accent vs left 3px muted; 16×16 crops 100%
  nonzero, differ 1128 px). Toggle off removes output/has-engine, on recreates it.
- No periodic capture: idle 5 s with VHS on produced 0 html2canvas calls;
  one text change +1; route change tied to DOM changes +5.
- Particle Scroll restricted to home sections with `[data-particle-scroll]`:
  Settings 390×844 has 0 overlays; Home 390×844 has 1 overlay with tuned
  options point 0.92/band 180/spread 110/fade 0.55, particles confined to lower
  frontier (y=708–769 of 770; 4.1% significant pixels; upper 75% clean); Home
  1440 at scroll 420 visible-vs-hidden diff 458,689 px (>1000).
- Regressions: old UI 0 errors; all neural configurations 0 console/page/
  request/HTTP errors; mobile widths 390/390/390 and 360/360/360 with overflow
  0; settings 7 fields, edit dirty `Не сохранено: 2`, POST 200, `Сохранено: 2`;
  decrypt overlay cleaned 1.38–1.48 s (≤1.5 s); reduced frames 0/brain 0/no
  overlays; Canvas2D backend canvas2d crisp hatch; legacy exit removes
  neural console, scene null, 0 neural canvases/overlays/hidden select canvases,
  stable 1300 ms; re-enter single scene.
- Static: manifest 186/186 hashes/sizes; snapshot 183 files match Git at
  `d2d72f2fd`; 10/10 node checks; py_compile rc 0.

Screenshots: `screenshots-v2/` refreshed with executor5 names
(`home-1440-vhs.png`, `settings-390x844-vhs.png`,
`settings-390x844-vhs-off.png`, `home-390x844.png`,
`home-1440-scroll-420.png`, ...). Transcript/raw under
`evidence/review-source-inputs-admin-ui-r2/executor5/`.
Limits: headless SwiftShader only; hardware GPU, real Telegram WebView/Mini
App, iOS/Safari, safe-area/keyboard hardware and production backend not verified.

---

# EVIDENCE — Neural Console prototype (prior validation)

## Current review-fix validation (product candidate `074e37ab5`, 2026-12-17)

Independent non-author Playwright executor (exact snapshot `074e37ab5c9521f246d8e603794db5db299adf0a`,
headless Chromium 156/SwiftShader) — **PASS**, 10/10 areas, no remaining defect in scope:

- Old UI `/web/` 1440: `.app-shell` visible, `data-neural-ui` absent, **0**
  console/page/request/HTTP errors.
- Home 1440/1024/390/360: renders, doc/body/main horizontal overflow 0, 0
  errors; chat selector initial `Весь бот`, quality `Авто`, real selections
  `Тестовая`→`Мастерская`→`Весь бот` work through two original `.cui-ps`
  controls.
- Source-first engines active: original Canvas UI Vanilla components at
  revision `004b8332a4cc63b49a0d56c62a5f34e1245c75ee` vendored under
  `web/static/neural/vendor/canvas-ui/` with license/provenance and raster
  compatibility patch; original 12 ascii.rest recipes under
  `vendor/ascii-rest/` (MIT) replace custom glyph code.
- VHS home and Settings: `.nc-vhs.has-engine` + visible `canvas.nc-vhs-output`
  (1440×900, 100% opaque/nonzero); pixels change over 650 ms; Settings snapshot
  6 resolved / 0 rejected / 0 CSS parse errors; 7 fields + labels + 5 custom
  switches visible; edit `Не сохранено: 2` → fixture POST 200 → `Сохранено: 2`;
  VHS off removes output/class, on recreates both.
- Particle Scroll: overlay z-index 36 > VHS 30; scroll 0→420; visible-vs-hidden
  diff 944,708 px raw (953,681 isolated); 0 errors.
- Decrypt Reveal: overlay appears then removed 994.5 ms after appearing; mid
  glyph frontier screenshot; 0 errors.
- Brain: elongated side silhouette (frontal/occipital/temporal/brainstem) with
  dense white/ice-blue dither; frame changes; ±18° return yaw, 8 fps nominal.
  Reduced motion: frames 0, brainFrame 0, static crisp WebGL hatch. Canvas2D
  fallback: backend `canvas2d`, crisp diagonal hatch, no VHS has-engine.
- Frame actions «Обновить»: top 44 px desktop / 39 px mobile, dark bg/fg
  contrast 15.459:1, no overlap with title/top band/content.
- Mobile 390/360: top/main/status widths 390/360, overflow 0; `.nc-avail`
  scrollWidth ≤ clientWidth, 288/288 bars visible.
- Legacy exit: `.app-shell` visible, no neural attr, `NeuralScene.current`
  falsy, 0 bg/brain canvases, 0 vendor/VHS overlays, 0 hidden `.cui-ps-canvas`,
  stable 1300 ms, 0 errors; re-enter gives one scene.
- Static: 175/175 manifest hashes/sizes; 172/172 snapshot files match Git at
  `074e37ab5`; 8/8 `node --check`; `py_compile` rc 0.

Screenshots: `screenshots-v2/` (current candidate). Transcript/artifacts:
`evidence/review-source-inputs-admin-ui-r2/executor4/` (local review input).
Limits: headless SwiftShader only; hardware GPU timings, real Telegram
WebView/Mini App, iOS/Safari, safe-area/keyboard hardware and production
backend not verified. Prior `screenshots/`, `video/` are retained as the
earlier prototype evidence before source-first fixes.

---

# EVIDENCE — Neural Console prototype (initial prototype, candidate cd06b8f)

Candidate: see `IMPLEMENTATION.md` for the exact commit SHA. Base product
`2.58.346` (`70a34a62`, tree `48880cc8`). This is a design prototype, not a
DONE/visual approval; the independent Reviewer and the owner calibration are
still required.

## 1. How to open

```bash
# from the worktree
python evidence/admin-ui-r2-prototype/preview/server.py --port 8879
# then:
http://127.0.0.1:8879/web/?ui=neural            # home, normal data is fault=0
http://127.0.0.1:8879/web/?ui=neural#/ai/llm    # dense settings
http://127.0.0.1:8879/web/?ui=neural&fault=0    # normal (no embeddings timeout)
http://127.0.0.1:8879/web/                     # old UI, untouched
```

`fault=0` is a preview-fixture switch (healthy LLM/logs), not a product
feature. The preview serves the real `web/` frontend and representative
read-only API shapes; no production backend or data is touched.

## 2. Actual checks and results

| Check | Method | Result |
|---|---|---|
| Old UI untouched | `/web/` without `ui=neural`; screenshot `screenshots/legacy-ui-1440.webp` | **PASS** — `data-neural-ui` absent, `.app-shell` visible, no console errors |
| Opt-in routes | `?ui=neural` on `#/`, `#/ai/llm`; `#/shop` fallback | **PASS** — prototype only on the two routes; other routes show old UI |
| Full scene | real Chromium, WebGL2 (SwiftShader in container) | **PASS (renderer)**; `backend=webgl2`, background + brain + VHS active |
| Thread light cycle seam | read 240×180 pixels at shader t=0 and t=120 | **PASS** — 0 differing bytes; near-boundary (119.999) 40/172800 bytes with small delta |
| Brain motion | atlas 32 frames, 8 fps ping-pong | **PASS (motion)** — 8 s cycle; visible in video |
| Brain static/reduced | `prefers-reduced-motion` | **PASS** — `effective=off`, frame 0, no RAF |
| Particle Scroll | real scroll 0→420→900 and back | **PASS (compatible mode)** — frontier/particles/ghost pixels visible; content readable; screenshots `particle-scroll-*` |
| Particle Select | real open / keyboard / choose / close | **PASS** — menu, 240 ms burst, selection updates chat; `screenshots/particle-select-open-1440.webp` |
| Decrypt Reveal | route settings→home | **PASS** — glyph mask/frontier for ~340 ms, then clean UI; mid/done screenshots |
| VHS | on/off toggle | **PASS** — thin grain/scanlines; `reference-comparison/vhs-on-vs-off.webp` |
| Frames | normal/problem/recovery; 4 variants | **PASS** — problem only changes structural color; no size/DOM change; `home-problem-1440.webp` |
| ASCII components | segmented bars, availability, key sparkline, skeleton, error, buttons, switch, forms | **PASS** — real data; see `ascii-reference-vs-prototype.webp` and home/settings |
| Chat scope | header select, keyboard select, global→chat | **PASS** — real `setActiveChat` path; header updates to «Тестовая»/«Мастерская» |
| Save | edit switch, save through `persistItems` | **PASS (fixture)** — «Не сохранено: 1» → «Сохранено: 1»; fixture POST echoes keys; production endpoint unchanged |
| Dirty guard | edit then switch chat | **PASS** — Teleport modal, focus moves to «Остаться», Escape closes and returns focus |
| Text input | multi-line prompt, Cyrillic | **PASS** — value kept; dirty counter; no focus loss |
| Responsive | 1440/1280/1024/390/360, portrait | **PASS** — no horizontal document overflow; mobile drawer/header fit; `home-*`/`settings-*` |
| WebGL disabled | `--disable-webgl --disable-webgl2 --disable-3d-apis` | **PASS (compatible)** — Canvas2D fallback, no JS errors; `home-canvas2d-1440.webp` |
| Context loss/restore | `WEBGL_lose_context` | **PASS** — static CSS hatch + frozen frame; restore reinitialises; `context-lost/restored` |
| Hidden tab | simulated `visibilitychange` | **PASS** — `running=false`, frames stop; resume `running=true` |
| Repeated navigation | 12 UI home↔settings cycles | **PASS** — 1 background canvas, 1 brain canvas, 1 scene; no console errors |
| Old tests/pins | runtime smoke on old UI | **PASS** — no change to routes/APIs; no backend files changed |

## 3. Screenshots (webp, actual rendered UI)

- Home: `home-1440`, `home-1280`, `home-1024`, `home-390`, `home-360`,
  `home-problem-1440`, `home-light-1440`, `home-off-1440`,
  `home-reduced-1440`, `home-canvas2d-1440`, `home-novhs-1440`.
- Settings: `settings-1440`, `settings-1280`, `settings-1024`,
  `settings-390`, `settings-390-scrolled`, `settings-360`,
  `settings-dirty-1440`, `settings-saved-1440`.
- Effects: `thread-light-only-1440`, `particle-scroll-before/mid/after-1440`,
  `particle-select-open-1440`, `decrypt-reveal-mid/done-1440`,
  `modal-unsaved-1440`.
- Resilience: `context-lost-1440`, `context-restored-1440`,
  `legacy-ui-1440`.
- Motion: `video/neural-console-walkthrough.mp4` (23.1 s, 1280×720, H.264):
  home/thread light/brain, scroll assembly both directions, select, settings,
  dirty modal, route decrypt.

## 4. Reference comparisons

| Effect | Comparison file | Source / limit |
|---|---|---|
| Thread light | `screenshots/thread-light-only-1440.webp` | Owner screenshot of the original thread-light preview is not available in this revision; compared to the written recipe (smoke masses, diagonal hatch, dark voids, 120 s cycle). Similarity: **recognisable**, not a pixel match. |
| Prisma Brain | `reference-comparison/brain-reference-vs-prototype.webp` | `references/prisma-owner-original.webp` (cropped to the object, no retouch) vs prototype. Similar: cold blue/black, dense pixel grain, ice highlights, scanlines, alpha edges, limited rotation. Gaps: prototype is rounder, darker, less white-speckled; procedural anatomy, not the owner/approved asset. |
| Frames wide | `frame-wide-reference-vs-prototype.webp` | `references/dead-space-window-owner-original.webp`. Similar: long top band, asymmetric raised left segment/diagonal, thin inner contour, bottom band step; no rounded card/4 L-corners/glass. Gaps: proportions differ; prototype band is shorter and title smaller. |
| Frames vertical | `frame-vertical-reference-vs-prototype.webp` | `references/dead-space-vertical.webp`. Similar: top band only left, stepped contour, bottom-right cut, bottom band ends short. |
| Frames diagnostic | `frame-diagnostic-reference-vs-prototype.webp` | `references/dead-space-diagnostics.webp`. Similar: wide top band, inner diagonal/step, lower-left cut, offset bottom band. |
| Frames composite | `frame-composite-reference-vs-prototype.webp` | `references/dead-space-composite.webp`. Similar: near-horizontal top band, lower boundary steps at mid/right, two-level contour; reserved lower zone. |
| ASCII UI | `ascii-reference-vs-prototype.webp` | `references/ascii-rest-owner-original.webp`. Similar: block/segmented progress, mono technical labels, bracket buttons, pixel switch/checkbox, skeleton/error grammar. Gaps: prototype form is a real settings form, not a copy of the catalog; full 404 shadow/character, radar, full gauge/ECG not implemented. |
| VHS | `reference-comparison/vhs-on-vs-off.webp` | Canvas UI VHS demo was not available as motion capture here; compared to the written contract. Thin grain/scanlines/tracking are present; no DOM capture, no text drift. |
| Particle Scroll | `reference-comparison/particle-scroll-phases.webp` | Canvas UI demo not available as capture; compatible mode preserves the structure-derived particle/frontier mechanic (no HTML-in-Canvas). |
| Particle Select | `screenshots/particle-select-open-1440.webp` | Trigger→menu particles + selected value return; accessible real menu. |
| Decrypt | `screenshots/decrypt-reveal-mid-1440.webp` / `done` | Glyph mask/frontier/fringe then clean UI; trigger is route entry, not mouse. |

## 5. Performance / lifecycle measurements

Measured in the container's headless Chromium with SwiftShader (no hardware
GPU). These numbers are **not** a hardware-GPU acceptance result.

- Full quality: p95 frame interval roughly 500–800 ms; auto quality dropped to
  `light` after ~1–2 s. The UI stayed interactive; no input was blocked by the
  decorative frame.
- Light quality: p95 remained high in software (200–600 ms), so this
  environment cannot prove the 60 fps target.
- Off/reduced: `frames=0`; no continuous RAF. Hidden tab: `running=false` and
  frame count stops; resume re-enters one loop.
- Brain: intentional 8 fps atlas updates, independent of UI frame rate.
- Memory/leaks: 12 home↔settings cycles left one background canvas, one brain
  canvas, one scene; no console errors; no accumulated decrypt/select
  canvases.
- No server-side rendering, no video stream, no model call for graphics.
- Safe-area, iOS/Safari WebGL, hardware GPU, Telegram WebView and long 20–30
  min runs are **not verified** here.

## 6. PASS / FAIL / gaps

**Passed (prototype level):** opt-in isolation, old UI untouched, all six
effects present with real phases, four frame variants, ASCII components, real
chat/config paths, responsive 1440/1280/1024/390/360, keyboard/select/modal,
save callback, Canvas2D fallback, context loss/restore, reduced motion, hidden
tab, no canvas/context leak in repeated navigation.

**Partial:** artistic fidelity of the brain and thread light; Particle Scroll
compatible mode; VHS/reference motion not captured from the source demos;
settings renderer covers only common scalar widgets; preview uses fixtures,
not the production DB.

**Not verified / out of scope:** real Telegram WebView/safe-area/keyboard,
iOS/Safari, hardware GPU frame times, production deploy, full route migration,
all config widgets and inheritance reset, real Stars/payments.

This is evidence for design calibration and independent review, **not** a
DONE or visual approval.
