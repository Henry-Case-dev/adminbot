# Release candidate 2.58.366 — Admin UI R2 full migration on production 2.58.365

**Candidate commit (product metadata):** `68c5b55a52a178c68c3d61387eade9491e9bc7b5` (`release(2.58.366): admin UI full migration on production 2.58.365 release metadata`)
**Evidence commit:** the commit adding this file on top of the candidate commit
**Merge commit:** `c1dbf99fd2d9ffca745baa076a535e422d094a08` (`merge(2.58.366): integrate accepted production 2.58.365 Browser Use into admin UI full migration`)
**Branch:** `feature/admin-ui-r2-full-migration`
**Admin UI product candidate:** `7242600bf60bf4ee68890cf1b7e7272096aceb2e` (`fix(admin-ui): close review blockers for shop recovery, particle select and 320px`), UI evidence HEAD `c8d9cee4bf460180ad7bc681d3189caefab1d086`
**Accepted production state merged:** `4baeedbfd` → `8deef368a85c8adb60b9ef264698cf2a9e3642ae` (2.58.365 Browser Use, master `4baeedbfd`)
**Production base:** `ebba4dcd502b40febbc2b7a461fe97db32859228` (2.58.364)
**Date:** 18.12.2026
**Scope:** prepare final integrated release candidate only. No production deployment, no force push, no production changes.

## Integrated branches and merge

- Fetched `origin/master` (`4baeedbfd`, evidence for accepted 2.58.365) and merged it into `feature/admin-ui-r2-full-migration` with `--no-ff --no-commit` at prior candidate `c8d9cee4b`. Merge completed automatically with **no conflicts**.
- Preserved both sides: full Admin UI migration (`web/app.js`, `web/index.html`, `web/static/neural/**` and UI tests/evidence from `7242600bf`/`c8d9cee4b`) and all 2.58.365 Browser Use backend/capability/tests/evidence/docs/version metadata (`services/browser_use.py`, `services/capability_catalog.py`, `services/universal_capabilities.py`, `services/direct_execution.py`, `services/postgen_vision.py`, `bot.py`, semantic harness, Browser Use tests/evidence, 2.58.365 release evidence).
- Ancestry verified: `4baeedbfd` (and `8deef368a`) and `c8d9cee4b` (and `7242600bf`) are ancestors of candidate HEAD.
- `git diff 4baeedbfd..HEAD -- services config bot.py manage.py web/app.py web/api handlers tests/test_browser_use_capability_01.py` is only `config/settings.py` version/comment (2.58.366). UI migration adds no backend/API/prompt/personality/schema changes beyond merged Browser Use; `web/` diff vs accepted UI candidate `c8d9cee4b` is zero.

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

- **Admin UI full migration:** real Vue admin shell (`web/index.html` + `web/app.js` + `web/static/neural/*`) is the default integrated Neural Console; all existing admin functions, API contracts and RBAC preserved; legacy Aurora/Polygon/glass shell inactive; shop §11.4 save/timeout/abort-after-POST reconciliation/CAS-token scoping/close-while-saving/conflict/refresh-failure/stale-notice fixes; Particle Select live WebGL canvas fix; 320px layout fix; KPI contrast fix.
- **Browser Use retained from 2.58.365:** universal headless Chromium capability through existing capability catalog/action runtime, SafeFetcher/EgressGuard isolation, per-chat incognito context, screenshots/vision/media delivery, existing tests and evidence unchanged.
- **Preserved:** all 2.58.365 fixes, prompts, personality/Law 14, schema 65/56/55, shop/moderation/vote behavior.

## Release verification (executed on candidate `68c5b55a5`)

Environment: `/home/node/.venvs/adminbot/bin/python` (Python 3.12), Node v22.24.0.

```text
node --check web/app.js web/static/neural/neural-vendor.js neural-console.js neural-scene.js tests/js/admin_ui_r2_full_migration_test.js
-> NODE_CHECK_OK

python3 -m py_compile web/app.py web/api/*.py
-> PY_COMPILE_OK

git diff --check
-> clean

node tests/js/admin_ui_r2_full_migration_test.js
-> ADMIN-UI-R2-FULL-MIGRATION-OK

node tests/js/evol_glass_seam_test.js, shop_settings_ux_corrective_362_test.js,
app_methods_dup_keys_guard_test.js, asap8_w2_fullscreen_policy_test.js,
ui_false_403_toast_test.js, round1025_hotfix4_shell_test.js,
round1025_scope_selector_test.js, round1025_shell_breakpoints_test.js,
shop_ui_test.js, mod_acl_ux_m4c1_roles_page_test.js, mod_acl_ux_m5c_corrective_test.js
-> all PASS (KEY_JS_OK / EXTRA_JS_OK)

python tools/gen_param_registry_round1025.py --check
-> CHECK OK: реестр 768 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны.

tests.version_contract.assert_version_contract()
-> VERSION_CONTRACT_OK 2.58.366

pytest -q tests/test_browser_use_capability_01.py tests/test_evol018_prompt_audit.py \
  tests/test_tool_schemas.py tests/test_round1025_f8_registry.py tests/test_param_catalog.py \
  tests/test_release_manifest.py
-> 135 passed, 1 warning (48.58 s; includes Browser Use 15 tests and prompt audit)

pytest -q tests/test_shop_admin_inheritance_reset.py tests/test_shop_chat_config_core.py \
  tests/test_shop_chat_config_no_unscoped_catalog.py tests/test_shop_web.py \
  tests/test_shop_settings_ux_corrective_362.py tests/test_shop_ui_rebuild_fix_255a.py \
  tests/test_shop_menu_behavior_js.py tests/test_moderation_342_regressions.py \
  tests/test_moderation_admin_rights_01.py tests/test_moderation_pricing_arch_01.py \
  tests/test_webapp_rbac_ui.py tests/test_webapp_api.py
-> 454 passed, 0 failed (16 pre-existing warnings, 56.21 s)

git status --porcelain=v1 --untracked-files=all
-> 0 lines (clean test tree)
```

Retained acceptance evidence for the UI candidate at `c8d9cee4b` (unchanged, read-only):
`evidence/review-source-inputs-admin-ui-r2-full/executor-functional/reverify2/validation.md`
(PASS; 31/31 JS targeted, 454 pytest, independent shop §11.4 probes) and
`evidence/review-source-inputs-admin-ui-r2-full/executor-visual/reverify2/validation.md`
(PASS; Particle Select WebGL live canvas, 320px/11 viewports, contrast 5.99:1, routes/effects/recovery, 57 screenshots). Note those review files live under the workspace evidence input path, not in this branch.

## Deployment prerequisites (for DevOps after independent review)

1. Deploy candidate commit `68c5b55a5` (or branch ref including it) via standard `git pull --ff-only` + `systemctl restart admin_bot`; verify exact deployed SHA/identity, `/healthz`, service health, logs and effective `APP_VERSION` 2.58.366.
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
