# ADMIN-UI-R2-FULL-MIGRATION-01 — evidence (review-fix round)

## Identity

- Base production state: `ebba4dcd5` (2.58.364, accepted production fixes preserved).
- Accepted prototype branch integrated: `feature/admin-ui-r2-prototype` at `959f9c055` (product `d2d72f2fd`), merge `3e08f5dec`.
- Product candidate (fix round): `7242600bf60bf4ee68890cf1b7e7272096aceb2e` (previous product `985457910`, previous evidence HEAD `463bd8a6a`).
- Branch: `feature/admin-ui-r2-full-migration`.
- No backend/API/DB/settings/prompt changes. Existing admin remains the single Vue 3 root and route source.

## Review blockers fixed

1. **Contract test at HEAD:** `tests/js/admin_ui_r2_full_migration_test.js` now detects only a rule directly hiding `.app-shell` itself (descendant `.app-shell... .header-user-role { display:none }` no longer false-positives; synthetic direct `.app-shell { display:none }` is proven detected). `web/index.html` stale `?ui=neural` / “current admin is untouched” comments updated to the integrated default theme.
2. **§11.4 abort-after-POST + close-while-saving:** `shopAdminSaveProduct` tracks `postStarted`; both timeout **and** non-timeout abort after POST enter unknown-outcome handling: draft kept, no silent retry, explicit unknown-outcome message (not “cancelled/rollback”), original scope re-read. `shopAdminCloseEditor()` during `d.saving` no longer aborts+discards; it keeps the editor/draft open, marks outcome unknown and lets the save catch reconcile the original scope.
3. **Original-scope reconciliation:** `shopAdminReconcileAfterUnknownSave(d)` binds to `d.chatId` (chat or explicit global). When active chat switched to another scope, it uses a direct scoped `GET /api/shop/admin/overview` with `chatId: d.chatId` (and `global:true` for global scope so `X-Chat-Id` is suppressed), never calls active-scope loaders and never overwrites displayed storefront/admin state or error of the other chat. Only the matching draft token (`expected_updated_at` for chat, `expected_config_revision` for global) advances from a matching-scope response.
4. **Refresh failure reporting + single overview:** confirmed save refresh suppresses `loadShop()`’s internal unawaited overview via `{ skipOverview: true }` and awaits one `loadShopAdminOverview()`. Storefront `shopError` and admin `shopAdminError` are reported separately in `shopAdminNotice` (`Настройки сохранены, но список не обновился: ...`). A later successful overview refresh clears the stale list-refresh notice.
5. **Particle Select original effect:** `neural-vendor.js` snapshot `ignoreElements` excludes `.cui-ps-canvas`, `.cui-ps-host`, neural scene canvases and live `nc-`/`cui-ps` canvases before html2canvas clones them. Verified no `getContext('2d')` on live `.cui-ps-canvas`; original CanvasUI ParticleSelect acquires WebGL2 and shows its canvas on open and close (`canvasShownOnOpen=true`, `canvasShownOnClose=true`). VHS/Particle Scroll/Decrypt Reveal remain active.
6. **320px layout + 360 slack:** `main.scroll-area` forced single `minmax(0,1fr)` column; page/content/summary tracks constrained with `min-width:0`; progress/ASCII containers scroll internally; status header/rows wrap; 320/360 breakpoints give scope control full readable room (77px at 320 showing «Весь бот», 93px at 360) and hide non-primary role badge; `Обновить`, KPI tiles and row values fit. Verified 320/360/390/430/768/1024/1280/1920 + two landscapes: 0 doc/body/main/content overflow, no clipped viewport elements.
7. **Contrast:** `--ui-dim` raised `#737b85`→`#8f98a3` and `.nc-kpi__label` set `500 11px/1.25`; `.nc-kpi__label` composited contrast 5.96:1 (was 4.08:1); all sampled text passes.

## Checks executed on product candidate `7242600bf`

| Check | Result |
|---|---|
| `node --check web/app.js` + neural JS/vendor/tools/test files; `python3 -m py_compile web/app.py web/api/*.py` | PASS |
| `node tests/js/admin_ui_r2_full_migration_test.js` | PASS (`ADMIN-UI-R2-FULL-MIGRATION-OK`), including new abort/close/cross-scope(global+chat)/refresh/stale-notice/ParticleSelect-ignore/320/contrast assertions |
| Targeted JS: `round1025_shell_breakpoints_test.js`, `evol_w7_nav_test.js`, `evol_glass_seam_test.js`, `shop_chat_config_web_test.js`, `shop_settings_ux_corrective_362_test.js`, `shop_ui_test.js`, `shop_config_simplification_test.js`, `shop_duration_selection_test.js`, `moderation_preview_selector_test.js`, `moderation_timers_preview_race_test.js`, `asap8_d1213_save_contract_test.js`, `cfg04_forms_contract_test.js` | PASS (13/13) |
| Full `tests/js/*.js` sweep (159 files, `timeout 30s node`) | **139 PASS / 20 FAIL / 0 TIMEOUT**; the 20 failures are the pre-existing baseline set (baseline 158 files: 138/20): `asap8_w2_shell_mobile_nav_test`, `evol_cog_scene_test`, `mca23_response_pipeline_test`, `mod_acl_ux_m4_review_fixes_test`, `mod_acl_ux_m4b_feeds_test`, `round1020_ui_rework_test`, `round1020_ui_test`, `round1021_ui_audit_test`, `round1024_dossier_feed_test`, `round1024_nodeflow_test`, `round1025_f5_models_test`, `round1025_f6_analytics_memory_test`, `round1025_hotfix10_glass_geometry_bg_test`, `round1025_hotfix7_shell_glass_heartbeat_test`, `round1025_hotfix8_shell_aurora_test`, `round1025_hotfix9_shell_flex_glass_aurora_test`, `round1025_ia_routing_test`, `routing_test`, `ur_f_inspector_step3_test`, `vue_mount_test`. No candidate-only failures. |
| Python targeted (`shop_web`, `shop_ui_rebuild_fix_255a`, `shop_settings_ux_corrective_362`, `webapp_rbac_ui`, `shop_menu_behavior_js`) | 129 passed |
| `plans/.../evidence/verify_rendered.js` (Playwright + preview fixture) | PASS: ParticleSelect open/close visible + no 2d context poisoning; contrast failures 0 (min 5.96); 10 viewport sizes 320–1920 + landscapes 0 overflow, scope readable, `clipped=0` |
| Review fixture recheck (copy in `/tmp`, original review inputs untouched): `03_effects_frames.js` | `canvasShownOnOpen=true`, `canvasShownOnClose=true`; Thread/Brain/VHS/Scroll/Decrypt still active |
| Review fixture recheck: `04_responsive_a11y.js` | All 11 sizes PASS (overflow 0); `a11y.contrastFailures=[]`; reduced/Canvas2D pass |
| Review fixture recheck: `07_diagnostics.js` | `webgl2ContextAcquiredOnLiveElement=true`, `html2canvas2dOnLiveElement=false`; 320 main 320/320, content 284/284, scope 77px «Весь бот»; 360 content 324/324 |
| Review fixture recheck: `02_interactions.js` | Save 200, timeout unknown-outcome with draft preserved and single catalog+overview reconcile, refresh failure reported separately, recovery refresh clears notice and restores 5 rows; 0 page/JS errors (expected simulated 503 resource log) |

Rendered summary: `rendered-summary.json` (regenerated by `verify_rendered.js`); screenshots in `screenshots/*.webp` include `home-320.webp`, `home-360.webp`, `particle-select-open-1440.webp` and refreshed existing captures.

## Known limits / not verified

- Browser checks used local preview/reviewer fixture servers with representative API fixtures, not production DB/fixtures; headless Chromium + SwiftShader software GL; no hardware GPU FPS or 20–30 min soak measured (auto quality drops to light in software).
- Real Telegram WebView/Mini App, iOS/Safari, physical Android, safe-area/virtual keyboard hardware were not run; existing Telegram/visualViewport contract is preserved.
- Native HTML-in-Canvas capture path is unavailable in the headless container (`drawElementImage` absent); vendored Canvas UI raster-compatibility path was exercised for VHS/Particle Scroll/Decrypt Reveal; ParticleSelect itself acquires WebGL2 normally.
- Local prototype preview fixture lacks complete speech/persona endpoints; reviewer-owned fixture passes all 31 deep-link routes including speech. Backend/API contracts unchanged.
- ASCII recipes: all 12 originals vendored/exposed; real UI uses progress-bar/spinners/skeleton/sparkline where real data exists; other recipes stay available without fake telemetry.
- Existing accessible scope combobox is preserved; original ParticleSelect is used for the quality selector.
- Owner visual calibration of brain/palette/VHS/frames/animations remains after live delivery; production deploy was not performed by Builder.
