# ADMIN-UI-R2-FULL-MIGRATION-01 — evidence (final review-fix round)

## Identity

- Release/version: **2.58.366**, branch `feature/admin-ui-r2-full-migration`.
- Production base: `ebba4dcd5` (2.58.364, accepted production fixes preserved).
- Integrated 2.58.365 production state: merged parent `4baeedbfd` (its product ancestor is `8deef368a`; `8deef368a` is an ancestor of `4baeedbfd`).
- Accepted UI prototype/candidate lineage: `959f9c055` (prototype, product `d2d72f2fd`), previous accepted UI product `7242600bf` / UI evidence `c8d9cee4b`.
- Release metadata commit: `68c5b55a52a178c68c3d61387eade9491e9bc7b5` (2.58.366 on merged 2.58.365 state).
- **Final product candidate (this fix round):** `f2b849cd6904c18ac0da54ff6f6b2970529c60bd` (`fix(admin-ui): true static mode, honest status/key-history, ASCII controls and ParticleSelect migration`).
- Evidence commit: the commit adding this README/evidence on top of `f2b849cd6`.
- No backend/API/DB/settings/prompt/personality changes. Existing Vue 3 root, routes, RBAC and data contracts remain the single source.

## Blocking findings fixed

1. **True «Без анимаций» / static mode.** `neural-scene.js` now clears active transitions, detaches/destroys ParticleScroll overlay+engine, disposes VHS engine and cancels scene RAF when effective quality is `off` (including reduced-motion path); `canvas-ui.js` + `ParticleScrollVanilla.ts` refuse to start under `data-quality="off"`/`data-reduced="1"`; `neural.css` hides VHS, disables `nc-grain`/`nc-tracking` and all shell animations/transitions under off/reduced, and inert prototype `.neural-console` selectors were removed/converted to the real `.app-shell`. Switching back to auto/full/light reattaches scroll/VHS/frames/transitions cleanly. Rendered check: off mode `getAnimations()=0`, VHS hidden/`animation:none`, overlay/decrypt/VHS-output removed, scrolling changes zero frames/canvases/overlays, scope/input still work, restore resumes frames.
2. **Truthful key-history ASCII sparkline + Russian copy.** `neuralKeySpark` derives slot interval/span from real sample timestamps (300s slots, ISO or epoch seconds), passes label/rate/span to the original ascii.rest sparkline adapter; adapter defaults to Russian `Доступ`, preserves original bars/algorithm, and replaces the false English `Ns ago` axis with truthful Russian span (`1 ч 55 мин назад … сейчас`) and localized header. Series label is `Доступность ключа/провайдера · …`. Diagnostics remain available.
3. **Honest `/api/status` error/stale/unknown states + recovery.** Added freshness/severity computation (`statusError`, stale `generated_at`/flags, missing data, heartbeat unknown, bot/LLM health). Error/stale/unknown/warning no longer render green/ok/normal: status line/statusbar/frame reflect non-ok state with Russian reason and aria text; last confirmed status remains visible and is explicitly marked stale/non-success. `Обновить` is enabled even when `statusData` is null/error and recovers normally; raw technical codes (`polling_error`, `timeout`, `unreachable`) are mapped to human Russian in the main summary and kept only in technical details/diagnostics. Rendered fault check: initial `/api/status` 503 -> non-ok state with Refresh enabled -> Refresh recovery -> later 503 -> stale/last-confirmed state (KPIs kept) -> Refresh recovery.
4. **Shared ASCII controls + ParticleSelect adoption.** Real admin checkboxes/radios use shared square pixel/ASCII visuals (SVG cross/square on `appearance:none`, focus/disabled, dark square) and switches (`.ctl-toggle`/`.shop-switch`) use square tracks/thumbs — no native-blue/round controls on actual forms. Added shared accessible adapter in `neural-console.js` that overlays original Canvas UI ParticleSelect on every genuine native `<select>` while preserving the real hidden `<select>` as the value/v-model/change/RBAC source; options/groups/disabled/invalid/async updates stay synced, real picks dispatch native input/change and animation never mutates model. Applied to shop/personality/moderation/tariff/mode/filter/model/provider selectors; existing custom scope selector keeps search/groups/avatars and uses an original ParticleSelect animated shell (duplicate menu suppressed behind the real panel, animation never mutates model). Rendered checks cover shop editor, moderation editor (real POST payload `mute.mode=free`, `t-forever.indefinite=true`), personality/switch controls, model routing task editor (radio + provider/model selects, selection updates draft), oversight filter select and scope selector.

## Non-blocking evidence fixes

- Release README lineage corrected: `4baeedbfd` is the merged parent; `8deef368a` is its product ancestor.
- Evidence metadata refreshed to candidate `f2b849cd6`, version 2.58.366; no stale previous-head/version claims.
- `rendered-summary.json` uses clarified live-element context naming (`liveElementContext.webgl2Acquired`, `liveElementContext.has2dContextOnLiveElement`) instead of an ambiguous boolean key name.
- `tests/js/admin_ui_r2_full_migration_test.js` `cssRuleHidesSelector` is now brace-aware and detects direct `.app-shell { display:none }` rules nested inside `@media` (with regression self-check).

## Checks executed on product candidate `f2b849cd6`

| Check | Result |
|---|---|
| `node --check web/app.js web/static/neural/neural-vendor.js neural-console.js neural-scene.js neural-ascii.js vendor/canvas-ui.js tests/js/admin_ui_r2_full_migration_test.js` | PASS |
| `python -m py_compile web/app.py web/api/*.py` | PASS |
| `node tests/js/admin_ui_r2_full_migration_test.js` | PASS (`ADMIN-UI-R2-FULL-MIGRATION-OK`), extended regressions for all 4 blockers + nested-media CSS helper |
| Targeted JS suite (shell/nav/forms/shop/moderation/save contracts, 31 files) + 5 extra status/health tests | PASS (36/36) |
| `pytest -q` webapp/shop/moderation/RBAC suite (12 files) | **454 passed**, 16 pre-existing warnings |
| `version_contract.assert_version_contract()` / `tools/gen_param_registry_round1025.py --check` | `VERSION_CONTRACT_OK 2.58.366` / registry CHECK OK |
| `verify_rendered.js` against local representative fixture server (Chromium headless + SwiftShader) | **PASS** (`rendered-summary.json` `ok=true`): static mode, truthful sparkline, status fault/recovery, scope/controls/selects/model/filter, moderation POST payload, contrast 0 failures, 10 sizes no overflow/clipped |
| `git diff --check` | clean |

Rendered summary: `rendered-summary.json`; screenshots in `screenshots/` include:
`home-1440.png`, `home-320.png`, `home-360.png`, `particle-select-open-1440.png`, `status-spark-1440.png`, `quality-off-1440.png`, `quality-restored-1440.png`, `status-error-503-1440.png`, `status-stale-1440.png`, `status-recovered-1440.png`, `scope-particle-open-1440.png`, `shop-editor-1440.png`, `shop-moderation-editor-1440.png`, `shop-moderation-saved-1440.png`, `oversight-filters-1440.png`, `model-task-editor-1440.png`.

Reproduce rendered check (requires local fixture server serving the worktree `web/`; no production access):
```bash
BASE=http://127.0.0.1:8899 OUT=plans/features/admin-ui-r2-full-migration-01/evidence \
NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
node plans/features/admin-ui-r2-full-migration-01/evidence/verify_rendered.js
```

## Known limits / not verified

- Browser checks used a local representative fixture server (not production DB/backends/Telegram/Stars) and headless Chromium + SwiftShader software WebGL; no hardware/mobile GPU FPS/INP/soak was measured.
- Real Telegram WebView/Mini App, physical Android/iOS/Safari/WebKit, safe-area/virtual keyboard hardware were not run; existing Telegram/viewport contracts are preserved.
- Native HTML-in-Canvas capture path is unavailable in this container (`drawElementImage` absent); the original Canvas UI raster-compatibility path was exercised (ParticleSelect acquires WebGL2; Particle Scroll/Decrypt/VHS use raster path).
- Model routing task editor rendered via representative `/api/model-routing` fixture intercept (fixture backend has no populated model-task rows); provider/model selects are handled by the same generic adapter verified on real shop/moderation/filter/scope selects.
- Owner visual calibration of art/effects remains after live delivery; production deploy was not performed by Builder and independent Reviewer acceptance is still required.
- Previous review-input evidence directories under `/workspace/adminbot/evidence/review-source-inputs-*` were treated as read-only and not modified.
