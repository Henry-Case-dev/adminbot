# ADMIN-UI-R2-FULL-MIGRATION-01 — evidence

## Identity

- Base production state: `ebba4dcd5` (2.58.364, accepted production fixes preserved).
- Accepted prototype branch integrated: `feature/admin-ui-r2-prototype` at `959f9c055` (product `d2d72f2fd`), merge commit `3e08f5dec`.
- Product candidate (code): `985457910` (feature commit `497589fba` + mobile header follow-up `985457910`).
- Branch: `feature/admin-ui-r2-full-migration`.
- No backend/API/DB/settings/prompt changes. Existing admin remains the single Vue 3 root and route source.

## What was implemented

- Neural Console is now the default admin surface (`html[data-neural-ui]`); the standalone prototype page/`?ui=neural` gate is removed. Existing `#app > .app-shell` stays the only admin shell.
- Unified shell: existing RBAC-filtered `sidebarGroups` nav in the new grouped sidebar/drawer; existing header scope selector, search palette, fullscreen, user/save indicator; added real quality selector (original Canvas UI ParticleSelect) and VHS toggle in header/drawer, persisted in localStorage; existing status bar layer added.
- All existing route branches are rendered inside one shared Dead Space `NeuralFrame` page window (`wide` / `diagnostic` for Analytics / `composite` for workspace; `vertical` brain panel on home). Existing screens, forms, modals, teleports, sticky-save, tables and dialogs are preserved (not static copies).
- Dark ASCII / Neural Console design layer overrides old glass/purple/aurora tokens with matte tokens, square geometry, structural problem frames, ASCII progress/spinner/skeleton/sparkline from the 12 vendored ascii.rest recipes, original Canvas UI engines for VHS/Particle Scroll/Particle Select/Decrypt Reveal, procedural Thread Light (120 s periodic cycle) and Prisma brain atlas.
- Problem indication now colors the structural contour of the affected window (`[data-health-state]` + page frame state), not glass fill; recovery follows existing health state only.
- Lifecycle: single scene owner; visibility pause/resume; pagehide/pageshow BFCache handling; WebGL context loss/restore fallback; reduced motion static; Canvas2D fallback; dispose on unmount; repeated route changes reuse one scene.
- Shop form §11.4: timeout after POST keeps the draft, reports unknown outcome, does not auto-retry, re-reads the original scope and advances expected revision tokens; confirmed write whose list refresh fails reports the refresh error separately. Existing preview/price/inheritance/conflict/duration behavior preserved and tested.

## Files changed by migration commits

- `web/index.html` — integrated shell layers, grouped nav labels, neural controls, page frame wrapper, home brain/summary, status bar.
- `web/app.js` — root neural state/methods/computed, scene lifecycle hooks, legacy background/glass disabled in neural mode, shop unknown-outcome reconciliation.
- `web/static/neural/neural.css` — integrated theme, responsive shell, matte surfaces, controls, problem frames, component de-glass overrides.
- `web/static/neural/neural-console.js` — trimmed prototype console to `NeuralFrame`, `NeuralSelect`, `NeuralAscii` adapters.
- `web/static/neural/neural-scene.js` — BFCache lifecycle, brain reattach/detach, transition cleanup guard, scroll texture refresh on DOM change.
- `web/static/neural/neural-ascii.js` — compact output helpers for original recipes.
- `tests/js/admin_ui_r2_full_migration_test.js` — new integrated contract test.
- `tests/js/evol_glass_seam_test.js` — allowlist updated for new frontend theme files (protected glass files still byte-identical).
- Vendored prototype assets (Canvas UI revision `004b8332a4cc63b49a0d56c62a5f34e1245c75ee`, ascii.rest MIT recipes, Prisma atlas, html2canvas fallback, licenses/provenance) carried from the accepted prototype branch.

## Checks executed

| Check | Result |
|---|---|
| `node --check` on `web/app.js`, `web/static/neural/*.js`, vendored JS | PASS |
| `python3 -m py_compile web/app.py web/api/*.py` | PASS |
| `node tests/js/admin_ui_r2_full_migration_test.js` | PASS (`ADMIN-UI-R2-FULL-MIGRATION-OK`) |
| `node tests/js/round1025_shell_breakpoints_test.js`, `evol_w7_nav_test.js`, `evol_glass_seam_test.js` | PASS |
| `node tests/js/shop_chat_config_web_test.js`, `shop_settings_ux_corrective_362_test.js`, `shop_ui_test.js`, `shop_config_simplification_test.js`, `shop_duration_selection_test.js`, `moderation_preview_selector_test.js`, `moderation_timers_preview_race_test.js`, `asap8_d1213_save_contract_test.js`, `cfg04_forms_contract_test.js` | PASS |
| Playwright rendered routes (desktop 1440 + mobile 390, 19 routes) | 19/19 routes render frame/title/content, 0 page/console errors, 0 horizontal overflow |
| Playwright interactions | quality selector opens original ParticleSelect menu and switching to off stops frames; VHS toggles root attr/localStorage/opacity; chat scope switches; scroll overlay attaches; save form edit/save on `#/ai/prompts` sends real `POST /api/config` with changed text, toast/dirty state correct |
| Playwright lifecycle/modes | visibility pause/resume; pagehide/pageshow persisted pause/restore; context loss/restore; 6 route cycles → 1 scene/1 bg/1 brain/0 legacy background; reduced motion frames=0/no overlays; `--disable-webgl*` → Canvas2D backend; 360/390/430/768/1024/1280/1920 + landscape no overflow; mobile drawer opens with 9 links and quality/VHS controls |
| Playwright red state | simulated `/api/status` failure produced frame `problem` + 3 red health surfaces; recovery after `loadStatus()` returns frame `normal`, 0 red surfaces |
| Playwright shop admin preview | `[data-shop-admin-open]` opens admin panel, scope header present, 0 errors |

Rendered evidence JSON: `rendered-summary.json`; screenshots in `screenshots/*.webp` (home/llm/memory/oversight/shop desktop, home/llm mobile, drawer, problem, reduced, Canvas2D).

## Known limits / not verified

- Browser checks used local prototype preview server with representative API fixtures, not production DB/fixtures; headless Chromium + SwiftShader software GL; no hardware GPU FPS or 20–30 min soak was measured (auto quality dropped to light in software).
- Real Telegram WebView/Mini App, iOS/Safari, physical Android device, safe-area/virtual keyboard hardware were not available; existing Telegram/visualViewport CSS/JS contract is preserved.
- Native HTML-in-Canvas capture path is not available in the headless container; the vendored Canvas UI raster-compatibility path was exercised (original GLSL/algorithm retained).
- `#/ai/speech` could not be rendered against the prototype preview fixture because preview returns `{}` for its persona/speech endpoints (existing template expects `speechCore.document`); this is a preview-fixture gap, not a shell change. The shell wraps the route identically when data exists and backend/API contract is unchanged.
- Broad `tests/js` sweep: 138 passed; 19 existing stale/failing node tests were observed (old version pins `2.58.34`, old glass/aurora/58px visual assertions, stale tab/provider counts, CSP inline-URL checks). `routing_test.js` fails on missing `providerGrouped` in the base HEAD (verified absent in `ebba4dcd5`); those are pre-existing repository noise, not introduced by this migration.
- ASCII recipes: all 12 originals are vendored/exposed; real UI uses progress-bar, spinners, skeleton, sparkline where real data exists; other recipes stay available and are not forced onto screens without meaningful data (no fake telemetry).
- Existing accessible scope combobox (search/avatars/dirty-guard) is preserved; original ParticleSelect is used for the new quality selector.
- Owner visual calibration of brain/palette/VHS/frames/animations is expected after live delivery as decided; production deploy was intentionally not performed by Builder.
