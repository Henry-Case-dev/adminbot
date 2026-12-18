# ADMIN-UI-R2-FULL-MIGRATION-01 — evidence (final review-fix round)

## Identity

- Release/version: **2.58.366**, branch `feature/admin-ui-r2-full-migration`.
- Production base: `ebba4dcd5` (2.58.364, accepted production fixes preserved).
- Integrated 2.58.365 production state: merged parent `4baeedbfd` (its product ancestor is `8deef368a`; `8deef368a` is an ancestor of `4baeedbfd`).
- Accepted UI prototype/candidate lineage: `959f9c055` (prototype, product `d2d72f2fd`), previous accepted UI product `7242600bf` / UI evidence `c8d9cee4b`.
- Release metadata commit: `68c5b55a52a178c68c3d61387eade9491e9bc7b5` (2.58.366 on merged 2.58.365 state).
- **Final product candidate (this fix round):** `6191f90ebed6bab3fda084b00332e76dcdeeaae8` (`fix(admin-ui): truthful key-history window and accessible in-flow ParticleSelect adapter`), on top of prior review-fix candidate `f2b849cd6904c18ac0da54ff6f6b2970529c60bd`.
- Evidence commit: the commit adding this README/evidence on top of `6191f90eb`.
- No backend/API/DB/settings/prompt/personality changes. Existing Vue 3 root, routes, RBAC and data contracts remain the single source.

## Blocking findings fixed

1. **True «Без анимаций» / static mode.** `neural-scene.js` now clears active transitions, detaches/destroys ParticleScroll overlay+engine, disposes VHS engine and cancels scene RAF when effective quality is `off` (including reduced-motion path); `canvas-ui.js` + `ParticleScrollVanilla.ts` refuse to start under `data-quality="off"`/`data-reduced="1"`; `neural.css` hides VHS, disables `nc-grain`/`nc-tracking` and all shell animations/transitions under off/reduced, and inert prototype `.neural-console` selectors were removed/converted to the real `.app-shell`. Switching back to auto/full/light reattaches scroll/VHS/frames/transitions cleanly. Rendered check: off mode `getAnimations()=0`, VHS hidden/`animation:none`, overlay/decrypt/VHS-output removed, scrolling changes zero frames/canvases/overlays, scope/input still work, restore resumes frames.
2. **Truthful key-history ASCII sparkline + Russian copy (including full 288-sample history).** The original ascii.rest sparkline renders its last W=36 samples, so `neuralKeySpark`/`neuralKeySparkLabel` now slice the exact displayed window (`sparklineWidth=36`) and derive the Russian axis/span/step and shown-window count from that slice only; full-history totals are shown separately (`на графике 35 из 36 за 2 ч 55 мин (шаг 5 мин) · всего 283 из 288`), never claiming total-history span over bars not drawn. The vendored recipe bars/algorithm are preserved; adapter defaults to Russian `Доступ`, localizes `мин/макс`, replaces false English `Ns ago`, and handles ISO/epoch timestamps and 288/36/24/6-sample fixtures.
3. **Honest `/api/status` error/stale/unknown states + recovery.** Added freshness/severity computation (`statusError`, stale `generated_at`/flags, missing data, heartbeat unknown, bot/LLM health). Error/stale/unknown/warning no longer render green/ok/normal: status line/statusbar/frame reflect non-ok state with Russian reason and aria text; last confirmed status remains visible and is explicitly marked stale/non-success. `Обновить` is enabled even when `statusData` is null/error and recovers normally; raw technical codes (`polling_error`, `timeout`, `unreachable`) are mapped to human Russian in the main summary and kept only in technical details/diagnostics. Rendered fault check: initial `/api/status` 503 -> non-ok state with Refresh enabled -> Refresh recovery -> later 503 -> stale/last-confirmed state (KPIs kept) -> Refresh recovery.
4. **Shared ASCII controls + accessible in-flow ParticleSelect adapter.** Real admin checkboxes/radios use shared square pixel/ASCII visuals (SVG cross/square on `appearance:none`, focus/disabled, dark square) and switches (`.ctl-toggle`/`.shop-switch`) use square tracks/thumbs — no native-blue/round controls on actual forms. The shared adapter in `neural-console.js` now mounts the visible ParticleSelect trigger/combobox in the native `<select>`'s natural parent flow directly after it (never at body end), keeping Tab/Shift+Tab order and dialog focus containment identical to original control order; native `<select>` remains the value/v-model/FormData/RBAC source. Label clicks (wrapping or `for`/`id`) focus the visible combobox, which exposes accessible label association, `aria-expanded`, `aria-controls`, required/invalid/disabled states; programmatic `select.value`/`selectedIndex`/`option.selected`/options/reset changes sync the visible selection without input/change events; real picks dispatch native input/change exactly once and animation never mutates the model; `<optgroup>` groups/disabled options render as accessible `role=group` headings in the ParticleSelect popup and remain keyboard navigable. Under `data-quality="off"`/`data-reduced="1"`/reduced-motion, opening any enhanced select (quality selector and native select adapters) renders a fully static accessible menu with no particle/canvas renderer, RAF or animation; returning to auto restores the animated ParticleSelect. Applied to shop/personality/moderation/tariff/mode/filter/model/provider selectors; existing custom scope selector keeps search/groups/avatars and uses an original ParticleSelect animated shell (duplicate menu suppressed behind the real panel, animation never mutates model). Rendered checks cover shop editor, moderation editor (real POST payload `mute.mode=free`, `t-forever.indefinite=true`), personality/switch controls, model routing task editor (focus/Tab order, label click, programmatic sync, visible group headings/roles, provider/model selection updates draft), oversight filter select, scope selector and off-mode static select menus.

## Prior review-fix candidate (f2b849cd6) and this round

- `f2b849cd6` fixed the previous Reviewer blockers (static off/reduced mode, `/api/status` honesty, initial Russian key-history adapter, controls/select migration). Independent reverify3 identified residual blockers only in the sparkline displayed-window truth and select adapter accessibility/DOM/groups/programmatic sync/static menu; `6191f90eb` fixes those root causes and extends rendered verification/evidence.

## Non-blocking evidence fixes

- Release README lineage corrected: `4baeedbfd` is the merged parent; `8deef368a` is its product ancestor.
- Evidence metadata refreshed to candidate `f2b849cd6`, version 2.58.366; no stale previous-head/version claims.
- `rendered-summary.json` uses clarified live-element context naming (`liveElementContext.webgl2Acquired`, `liveElementContext.has2dContextOnLiveElement`) instead of an ambiguous boolean key name.
- `tests/js/admin_ui_r2_full_migration_test.js` `cssRuleHidesSelector` is now brace-aware and detects direct `.app-shell { display:none }` rules nested inside `@media` (with regression self-check).

## Checks executed on product candidate `6191f90eb`

| Check | Result |
|---|---|
| `node --check web/app.js web/static/neural/neural-vendor.js neural-console.js neural-scene.js neural-ascii.js vendor/canvas-ui.js tests/js/admin_ui_r2_full_migration_test.js` | PASS |
| `python -m py_compile web/app.py web/api/*.py` | PASS |
| `node tests/js/admin_ui_r2_full_migration_test.js` | PASS (`ADMIN-UI-R2-FULL-MIGRATION-OK`), extended regressions for 288/36/24/6 sparkline windows, in-flow select adapter/label/programmatic hooks/groups/static mode + nested-media CSS helper |
| Targeted JS suite (shell/nav/forms/shop/moderation/save contracts, 31 files) + 5 extra status/health tests + controls/disk tests | PASS (38/38) |
| `pytest -q` webapp/shop/moderation/RBAC suite (12 files) | **454 passed**, 16 pre-existing warnings |
| `version_contract.assert_version_contract()` / `tools/gen_param_registry_round1025.py --check` | `VERSION_CONTRACT_OK 2.58.366` / registry CHECK OK |
| `verify_rendered.js` against local representative fixture server (Chromium headless + SwiftShader) | **PASS** (`rendered-summary.json` `ok=true`): 288-sample sparkline truth (36 displayed bars/axis/window, separate total), static off mode + static select menus and animated restore, status fault/recovery, scope/controls/selects/model/filter, model dialog Tab/Shift+Tab, label focus, programmatic sync, visible optgroup roles/headings, moderation POST payload, contrast 0 failures, 10 sizes no overflow/clipped |
| `git diff --check` | clean |

Rendered summary: `rendered-summary.json`; screenshots in `screenshots/` include:
`home-1440.png`, `home-320.png`, `home-360.png`, `particle-select-open-1440.png`, `status-spark-1440.png`, `quality-off-1440.png`, `static-select-off-1440.png`, `quality-restored-1440.png`, `status-error-503-1440.png`, `status-stale-1440.png`, `status-recovered-1440.png`, `scope-particle-open-1440.png`, `shop-editor-1440.png`, `shop-moderation-editor-1440.png`, `shop-moderation-saved-1440.png`, `oversight-filters-1440.png`, `model-task-select-groups-1440.png`, `model-task-editor-1440.png`, `static-main-select-off-1440.png`.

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
- Rendered focus/tab/label/programmatic/group checks cover the model-task dialog and representative selects; scope photo avatars remain a pre-existing non-blocking observation for the custom scope selector (not a blocker for the native select adapter).
- Previous review-input evidence directories under `/workspace/adminbot/evidence/review-source-inputs-*` were treated as read-only and not modified.
