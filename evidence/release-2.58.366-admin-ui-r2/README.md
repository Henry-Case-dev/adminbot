# Release candidate 2.58.366 — Admin UI R2 full migration on production 2.58.365

**Release metadata commit:** `68c5b55a52a178c68c3d61387eade9491e9bc7b5` (`release(2.58.366): admin UI full migration on production 2.58.365 release metadata`)
**Final product candidate (review fixes):** `95c28a02d2bab246164261a2427fb02b79a8fdc4` (`fix(admin-ui): raise fixed modals above shell chrome, contain select popups, trap modal focus`), on top of prior review-fix candidates `6191f90ebed6bab3fda084b00332e76dcdeeaae8` (`fix(admin-ui): truthful key-history window and accessible in-flow ParticleSelect adapter`) and `f2b849cd6904c18ac0da54ff6f6b2970529c60bd`
**Evidence commit:** the commit adding this file on top of the candidate commit
**Merge commit:** `c1dbf99fd2d9ffca745baa076a535e422d094a08` (`merge(2.58.366): integrate accepted production 2.58.365 Browser Use into admin UI full migration`)
**Branch:** `feature/admin-ui-r2-full-migration`
**Admin UI product candidate:** `95c28a02d2bab246164261a2427fb02b79a8fdc4`; prior review-fix candidates `6191f90ebed6bab3fda084b00332e76dcdeeaae8`, `f2b849cd6904c18ac0da54ff6f6b2970529c60bd`; previous accepted UI candidate `7242600bf60bf4ee68890cf1b7e7272096aceb2e` / evidence HEAD `c8d9cee4bf460180ad7bc681d3189caefab1d086`
**Accepted production state merged:** merged parent `4baeedbfd` (`origin/master`); its product ancestor `8deef368a85c8adb60b9ef264698cf2a9e3642ae` is the 2.58.365 Browser Use release metadata (`8deef368a` is an ancestor of `4baeedbfd`)
**Production base:** `ebba4dcd502b40febbc2b7a461fe97db32859228` (2.58.364)
**Date:** 18.12.2026
**Scope:** prepare final integrated release candidate only. No production deployment, no force push, no production changes.

## Integrated branches and merge

- Fetched `origin/master` (`4baeedbfd`, evidence for accepted 2.58.365) and merged it into `feature/admin-ui-r2-full-migration` with `--no-ff --no-commit` at prior candidate `c8d9cee4b`. Merge completed automatically with **no conflicts**.
- Preserved both sides: full Admin UI migration (`web/app.js`, `web/index.html`, `web/static/neural/**` and UI tests/evidence from `7242600bf`/`c8d9cee4b`, plus review-fix candidates `f2b849cd6`, `6191f90eb` and `95c28a02d`) and all 2.58.365 Browser Use backend/capability/tests/evidence/docs/version metadata (`services/browser_use.py`, `services/capability_catalog.py`, `services/universal_capabilities.py`, `services/direct_execution.py`, `services/postgen_vision.py`, `bot.py`, semantic harness, Browser Use tests/evidence, 2.58.365 release evidence).
- Ancestry verified: `4baeedbfd` (and its product ancestor `8deef368a`) and `c8d9cee4b`/`7242600bf`/`f2b849cd6`/`6191f90eb`/`95c28a02d` are ancestors of the evidence HEAD.
- `git diff 4baeedbfd..95c28a02d -- services config bot.py manage.py web/app.py web/api handlers tests/test_browser_use_capability_01.py` is only `config/settings.py` version/comment (2.58.366). UI migration and review fixes add no backend/API/prompt/personality/schema changes beyond merged Browser Use; `web/` diff vs earlier accepted UI candidate `c8d9cee4b` contains only the review-fix changes in `f2b849cd6`, `6191f90eb` and `95c28a02d`.

## Version 2.58.366 identity

Bumped following 2.58.365/2.58.364 convention:

```text
APP_VERSION (runtime + literal): 2.58.366
plans/docs/param-registry-round1025.meta.md APP_VERSION: 2.58.366 (HEAD short c1dbf99fd)
CHANGELOG.md: ## 2.58.366 — 18.12.2026
README.md: текущая версия 2.58.366 (18.12.2026)
Schema: global user_version 65, shop 56, votes 55 (unchanged)
Prompt identity: FACTORY_SET_SHA256_12 1ade908a92cc, seal_integrity empty, prompt audit 410/96/94/2/0 (unchanged)
```

No stale 2.58.365 current-version pins remain (2.58.365 remains in history text only). Regenerated `param-registry` artifacts via generator; TSV/screen-map unchanged, meta updated.

## Summary of changes

- **Admin UI full migration (including final review fixes at `f2b849cd6`, residual-blocker fixes at `6191f90eb`, and reverify4 rendered blockers at `95c28a02d`):** real Vue admin shell (`web/index.html` + `web/app.js` + `web/static/neural/*`) is the default integrated Neural Console; all existing admin functions, API contracts and RBAC preserved; legacy Aurora/Polygon/glass shell inactive; shop §11.4 save/timeout/abort-after-POST reconciliation/CAS-token scoping/close-while-saving/conflict/refresh-failure/stale-notice fixes; true static «Без анимаций» mode (no scene RAF/Particle Scroll/Decrypt/VHS/CSS animations, clean restore); truthful Russian key-history ASCII sparkline over the exact 36-bar displayed window with separate full-history total (no `keys`/`36s ago`, no full-history span over a subset); honest `/api/status` error/stale/unknown states with recovery and human Russian reasons; shared ASCII checkbox/radio/switch controls; original Canvas UI ParticleSelect accessible adapter mounted in natural DOM flow across real admin selects (accessible labels/focus, programmatic value sync, preserved optgroups, static off/reduced menus with animated restore) + scope shell; Particle Select live WebGL canvas fix; 320px layout fix; KPI contrast fix; reverify4 fixes at `95c28a02d`: fixed modals/drawers inside `main` paint above shell header/sidebar/statusbar at 320/390/1440 without hiding sticky header or breaking scroll/backdrop/focus (removed `.nc-frame` isolation stacking trap and main z-index context, adjusted background negative layer); ParticleSelect popup/trigger constrained to viewport/scroll-clip with clipped decorative stage and wrapped text so popup/options stay inside viewport and panel/document `scrollWidth === clientWidth` at 320–1440 while preserving in-flow DOM/a11y/optgroup/programmatic/off-static behavior; generic aria-modal focus trap + Escape back-stack and focus start/return for model-task/shop/connection/checkout modals (Tab/Shift+Tab cycle, background unreachable, palette/search/native select keyboard preserved).
- **Browser Use retained from 2.58.365:** universal headless Chromium capability through existing capability catalog/action runtime, SafeFetcher/EgressGuard isolation, per-chat incognito context, screenshots/vision/media delivery, existing tests and evidence unchanged.
- **Preserved:** all 2.58.365 fixes, prompts, personality/Law 14, schema 65/56/55, shop/moderation/vote behavior.

## Release verification (executed on final product candidate `95c28a02d`; version metadata unchanged from `68c5b55a5`)

Environment: `/home/node/.venvs/adminbot/bin/python` (Python 3.12), Node v22.24.0.

```text
node --check web/app.js web/static/neural/neural-vendor.js web/static/neural/neural-console.js web/static/neural/neural-scene.js web/static/neural/neural-ascii.js web/static/neural/vendor/canvas-ui.js tests/js/admin_ui_r2_full_migration_test.js
-> PASS (rc 0)

python3 -m py_compile web/app.py web/api/*.py
-> PASS (rc 0)

git diff --check
-> clean

node tests/js/admin_ui_r2_full_migration_test.js
-> ADMIN-UI-R2-FULL-MIGRATION-OK (extended regressions for static mode, sparkline, status error/stale, ASCII controls/ParticleSelect, nested-media CSS)

targeted JS shell/nav/forms/shop/moderation/save tests (31 files) + 5 extra status/health tests + controls/disk tests
-> PASS (38/38)

node plans/features/admin-ui-r2-full-migration-01/evidence/verify_rendered.js
-> PASS: rendered-summary.json ok=true (288-sample sparkline displayed-window truth, static off mode + static select menus and restore, model dialog focus/Tab/label/programmatic/group checks, /api/status 503/stale/recovery,
   scope + shop/moderation/model/filter controls, ParticleSelect WebGL, moderation POST payload,
   modalContainment stacking/close/Escape at 320/390/1440, select popup containment/scrollWidth==clientWidth across 8 model widths + 3 shop widths, Tab/Shift+Tab focus wrap, existing shop checkout modal,
   contrast 0 failures, 10 sizes no overflow/clipped)

python tools/gen_param_registry_round1025.py --check
-> CHECK OK: реестр 768 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны.

tests.version_contract.assert_version_contract()
-> VERSION_CONTRACT_OK 2.58.366

pytest -q tests/test_browser_use_capability_01.py tests/test_evol018_prompt_audit.py \
  tests/test_tool_schemas.py tests/test_round1025_f8_registry.py tests/test_param_catalog.py \
  tests/test_release_manifest.py
-> 135 passed, 1 warning (48.58 s; retained from unchanged 68c5b55a5 release metadata / Browser Use lineage)

pytest -q tests/test_shop_admin_inheritance_reset.py tests/test_shop_chat_config_core.py \
  tests/test_shop_chat_config_no_unscoped_catalog.py tests/test_shop_web.py \
  tests/test_shop_settings_ux_corrective_362.py tests/test_shop_ui_rebuild_fix_255a.py \
  tests/test_shop_menu_behavior_js.py tests/test_moderation_342_regressions.py \
  tests/test_moderation_admin_rights_01.py tests/test_moderation_pricing_arch_01.py \
  tests/test_webapp_rbac_ui.py tests/test_webapp_api.py
-> 454 passed, 0 failed (16 pre-existing warnings; rerun on 95c28a02d)

git status --porcelain=v1 --untracked-files=all
-> 0 lines (clean test tree)
```

Retained prior acceptance evidence for the earlier UI candidate at `c8d9cee4b` (read-only reference; unchanged):
`evidence/review-source-inputs-admin-ui-r2-full/executor-functional/reverify2/validation.md`
and `evidence/review-source-inputs-admin-ui-r2-full/executor-visual/reverify2/validation.md`.
Final review-fix evidence for `95c28a02d` (including prior `6191f90eb`/`f2b849cd6` fixes): `plans/features/admin-ui-r2-full-migration-01/evidence/README.md`,
`checks.json`, `rendered-summary.json` and updated screenshots in that evidence directory.
Previous final Reviewer findings are recorded read-only at
`evidence/review-source-inputs-admin-ui-r2-final-2.58.366/REVIEWER_FINDINGS.md`; all four blockers were addressed in `f2b849cd6`, residual reverify3 blockers in the sparkline displayed window and select adapter were fixed in `6191f90eb`, and the three reverify4 rendered blockers (modal stacking, select mobile overflow, modal focus containment) were fixed in `95c28a02d`; fresh independent re-verification/review is still required.

## Deployment prerequisites (for DevOps after independent review)

1. Deploy product candidate commit `95c28a02d` (branch ref including it; release metadata 2.58.366 already at `68c5b55a5` in lineage) via standard `git pull --ff-only` + `systemctl restart admin_bot`; verify exact deployed SHA/identity, `/healthz`, service health, logs and effective `APP_VERSION` 2.58.366.
2. No new OS dependencies expected: Neural Console static assets are same-origin files under `web/static/neural/` served by the existing web app; no new backend services/env required.
3. Browser Use Chromium engine was already installed/verified for 2.58.365 production; verify availability as service user (no root/owner profile) and record `browser_use` truthful availability. Do not mix with Telegram test profile.
4. No database migration or schema step is required (schema unchanged 65/56/55). No new required secrets/env.

## Rollback plan

- **Code-only rollback** to production current `4baeedbfd` (2.58.365) after writer quiesce via deployment workflow checkout/reset to `4baeedbfd` + `systemctl restart admin_bot`; no DB restore and no schema migration needed. Old 2.58.365 code serves its previous admin UI and remains compatible with current DB/schema.
- Do not restore DB over accepted votes/orders; use forward-fix for state issues.

## Honest gaps / not claimed

- Rendered verification used headless Chromium + SwiftShader software WebGL (no hardware GPU/mobile GPU FPS/INP/battery measurement); native HTML-in-Canvas unavailable (CanvasUI raster path exercised).
- No real Telegram WebView/Android/iOS/Safari/WebKit, real production backend login/AI/Stars/Telegram live checks in this environment; local representative fixture server and simulation evidence retained.
- Owner will calibrate/approve visual details in the live admin after delivery; candidate does not claim production delivery or independent final review/visual acceptance.
- Source review-input evidence and prior 2.58.365/UI evidence directories were read-only references and not modified.
- Model routing task editor in builder rendered evidence used a representative `/api/model-routing` fixture intercept; independent Reviewer live verification remains pending.
