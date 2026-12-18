# Release 2.58.367 — Admin UI R2 corrective (`ADMIN-UI-R2-CORRECTIVE-01`)

**New product/release-metadata commit:** `2995795fe6a76ac010ea2d7e984b792b87b58d04`
(`release(2.58.367): ADMIN-UI-R2-CORRECTIVE-01 release metadata`, tree `903b6adf4983ebd689662ea33aa15da5c06a1c93`)
**Evidence commit:** the commit adding this file (and the provenance update) on `feature/admin-ui-r2-corrective-01` on top of `2995795fe6a76ac010ea2d7e984b792b87b58d04`
**Branch:** `feature/admin-ui-r2-corrective-01`
**Base production 2.58.366:** `07bc3e0a7c497359689a6aa4cae622b8c6a2b6a2`
**Owner corrective spec:** `plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC.md` (19.12.2026, редакция 1.0), commit `6166f695994b6275dbe0b9c0bcc4737cb3adbd59`
**Previous corrective candidate:** HEAD `473a718adeafb937032fc2a5e6cb421a7ca2c269` (`docs(admin-ui): pin round-5 evidence commit hash`), product `4114477a967cde330a547f82981a58509c384094` (tree `c8f603a692bb84fefb9ff8f4e987148532e492ed`), evidence `bbb7c88e13a140467f1be3860d1134faed0b313d`
**Independent review / visual acceptance:** `READY_TO_SHIP` / `PASSED` — `evidence/release-2.58.367-admin-ui-r2-corrective/REVIEW.md` at commit `e1e8f20986149c3b33fa03d504bad9316b0ff543` (evidence branch; not duplicated into the feature branch)
**Date:** 18.12.2026
**Scope:** prepare release 2.58.367 metadata/evidence only. No product behavior code was changed after the approved candidate, no production deployment, no force push, no changes to review input directories.

## Version 2.58.367 identity

```text
APP_VERSION (runtime + literal): 2.58.367
config/settings.py: release comment prepended; 2.58.366 kept as Prior history only
README.md: текущая версия 2.58.367 (18.12.2026), base rollback 2.58.366 (07bc3e0a7)
CHANGELOG.md: ## 2.58.367 — 18.12.2026
plans/docs/param-registry-round1025.meta.md: APP_VERSION 2.58.367, HEAD short 473a718ad (generator/--check)
tests/js/admin_ui_r2_full_migration_test.js: representative status fixture version 2.58.367 (no stale product 2.58.366 pin)
schema: global user_version 65, shop 56, votes 55 (unchanged, no DDL)
prompt identity: FACTORY_SET_SHA256_12 1ade908a92cc, seal_integrity empty, prompt audit 410/96/94/2/0 (unchanged)
```

`2.58.366` remains only as rollback/history metadata (base production, prior changelog/comment history and historical evidence captures). The release commit touches only version metadata, README/CHANGELOG, generated param-registry meta and test fixture version strings; all product frontend/backend logic from approved candidate `473a718a`/`4114477a9` is unchanged.

## Corrective scope delivered (P01–P05 / V01–V04 / T01–T03 / B01–B04 / D01–D02 / S01–S02 / U01–U08)

- **P01–P02 boot/splash/ready and critical path:** single static splash outside `#app`; `#app` hidden/`inert`/`aria-busy=true` until `_markAppReady`; no raw Vue/template flash under delayed CSS/Vue/app.js/api/me; clear failure reason + retry when main JS fails; 17 external scripts = 16 `defer` + 1 synchronous Telegram SDK (`telegram-web-app.js`), slow graphics/atlas/capture do not block shell/navigation/forms; `Telegram.WebApp.ready()` once after a visible ready screen for main and `/web/shop`; truth for `/web/shop` readiness.
- **P02 cache/API contract:** HTML (`/web/`, `/web/index.html`, `/web/shop`, `/web/shop.html`) always `no-cache, no-store, must-revalidate`; `immutable` only for exact fingerprinted `?h=` `.js/.css`; private `/api/*` `no-store`; strict `/api/status` key set preserved; `projection:'summary'` only on new `/api/status/summary`; route manifest 85 entries includes `/status/summary`.
- **P03–P04 fast status/data honesty:** `StatusService.build_snapshot(quick=, use_cached=)` fast projection separate from heavy diagnostics; repeated summary refresh merges without erasing confirmed heavy/288 buckets/PERMsoc/context/LLM health; hidden abort/resume cleanup; timeout classification; 401 stops polling; single honest wait/error/stale/problem state; real stale warning/recovery and Dead Space red frames.
- **P05/T01–T03 lifecycle/performance:** hidden tab and «Без анимаций»/`off` stop all non-scene RAF (SFeed/heartbeat/cognitive/scene), resume on visible/normal; static off profile produces 0 RAF; fixed time-accumulating Thread light scheduler (full 451 / light 241 renders per 10 s at 60–144 Hz with first frame/phase), bounded reused-buffer Canvas2D fallback and fixed field/spotlight/click-through.
- **V01–V04 VHS/capture:** permanent procedural VHS without toggle, old `neural.vhs=0` ignored, no disappearance under idle/mutations/scroll/navigation, off/reduced static base; local safe captures without mutating live styles or capturing sensitive fields; no duplicate text layers; local dialog/ancestor capture fixed.
- **B01–B04 Prisma Brain:** 2560×2240 8×8 atlas v7, 64/64 pixel-unique frames, 0 adjacent duplicates, static = frame 0; no brainstem, reduced overexposure, local cold light video-noise field behind transparent silhouette, single 8 s / 8 fps cycle, static fallback and hidden stop.
- **D01–D02 / S01–S02 transitions/select/scroll:** local semantic reveal targets for routes/tabs/sections/dialogs/editors/model drawer (not full-screen), sustained local overlay following enter animation, cancellation on scroll/input/focus/copy/route/resize/close and 50 rapid transitions clean; local Particle Scroll without full-page snapshot/hijack/ghosts; conflict priority for select/input; Particle Select preserved engine with groups/keyboard/edge/touch/off-static/single change, local button impulse.
- **U01–U08 UI frames/ASCII/responsive/copy:** ASCII blank-row trim and real 12-recipe usage map; compact main/status/modules/AI/memory/oversight/table layouts; Dead Space frames and red problem/recovery; health strip alignment and stale warning; compact select widths; no-toggle reason; 12 px visible typography floor (209 states / 27 routes at 1440/390/320, zero overflow), 44 px coarse touch targets, readable narrow sparkline and local scroll for wide tables.

## Verification and evidence summary

All corrective evidence is in `plans/features/admin-ui-r2-corrective-01/evidence/` (see its `README.md`; review input directories were read-only and not modified).

- **Functional round-4:** `360 passed, 2 warnings` in project venv (`/home/node/.venvs/adminbot/bin/python`, Python 3.12) across `tests/test_admin_ui_r2_corrective.py`, `test_status_service.py`, `test_webapp_status_control.py`, `test_routes_contract_barriers.py`, `test_webapp_design_tokens_round1025.py`, `test_webapp_api.py`, `test_webapp_hotfix6_round1025.py`; **17/17 JS contracts PASS** (`raw/round2_pytest_summary.json`, `raw/round2_js_tests.json`).
- **Effects round-3:** VHS/Thread/Prisma/reveal/scroll/select probes and typography/overflow/touch audit PASS (`raw/round3_ui.json`, `raw/round2_checks.json`, raw probes and shots).
- **UI round-5:** **209 states / 27 routes** at 1440/390/320, `minFontPx=12`, `below12Total=0`, `badOverflow=0`, all Oversight and shop admin tabs and table states checked (`raw/round5_ui.json`, round-5 screenshots).
- **B03 atlas:** 64/64 pixel-unique frames (0 adjacent duplicates, static = frame 0), decoded RGBA 22 937 600 B (21.88 MiB), static fallback 48 144 B, URL `v=7`; rebuild byte-identical (`raw/b03_atlas_analysis.json`, `raw/provenance.json`).
- **Local metrics (headless Chromium 156/SwiftShader, loopback fixture, not production):** launch bench 5 cold + 5 warm at 1440×900 DPR1 — cold medians shell/splash 767 ms, summary 1017 ms, action 1566 ms; warm 642/884/1623 ms; worst cold 799/1062 ms, warm 876/1135 ms; 0 errors, 0 `{{` (`raw/launch_bench.json`). D01 local reveal lifetime 304–354 ms; S01 clean settle 519–550 ms (nominal timer 440 ms).
- **Independent review:** Reviewer verdict **READY_TO_SHIP** (no blocking findings), visual review **PASSED** for all four scopes — see `REVIEW.md` at commit `e1e8f20986149c3b33fa03d504bad9316b0ff543`; acceptance IDs `r2_corrective_boot_raw_template_dom`, `r2_corrective_fast_status_heavy_diagnostics`, `r2_corrective_performance_lifecycle`, `r2_corrective_vhs_readability_permanent`, `r2_corrective_thread_light_scheduler_art`, `r2_corrective_prisma_silhouette_noise_cycle`, `r2_corrective_transitions_select_scroll`, `r2_corrective_ui_frames_ascii_responsive`, `r2_corrective_section7_evidence`, `visual-quality`.
- **Release metadata verification on `2995795fe6a76ac010ea2d7e984b792b87b58d04` tree:** `version_contract.assert_version_contract()` → `VERSION_CONTRACT_OK 2.58.367`; `node tests/js/admin_ui_r2_corrective_test.js` → `ADMIN-UI-R2-CORRECTIVE-OK`; `node tests/js/admin_ui_r2_full_migration_test.js` → `ADMIN-UI-R2-FULL-MIGRATION-OK`; 17/17 targeted JS tests PASS; critical Python suite `360 passed, 2 warnings` (35.49 s); `python tools/gen_param_registry_round1025.py --check` → `CHECK OK`; `node --check` and `py_compile`/`compileall` PASS; `git diff --check` clean; worktree clean after checks.

## Deployment prerequisites (for DevOps after authorization)

1. Deploy release candidate commit `2995795fe6a76ac010ea2d7e984b792b87b58d04` (branch ref including it) via standard `git pull --ff-only` + `systemctl restart admin_bot`; verify exact deployed SHA/identity, `/healthz`, service health, logs and effective `APP_VERSION` `2.58.367`.
2. **No database migration or schema step required** (global `user_version` 65, shop schema 56, votes 55 unchanged).
3. **No new required secrets/env variables and no new OS dependencies.** Admin UI static assets remain same-origin files under `web/static/neural/` served by the existing web app.
4. **Browser Use Chromium already installed on VPS for 2.58.365:** verify availability as the service user and record truthful `browser_use` availability; do not mix with the Telegram test profile.
5. Post-deploy production checks (pending, not claimed by local evidence): HTTP headers/cache behavior through the production proxy (HTML `no-store`, exact fingerprinted JS/CSS `immutable`, private API `no-store`), real `/api/status/summary` latency and merge vs `/api/status`, real Telegram Mini App/WebView launch/splash/ready-once behavior, real hardware GPU/animation behavior, cache update/rollback on VPS, and disk audit/cleanup.

## Rollback plan

- **Code-only rollback** to production 2.58.366 `07bc3e0a7c497359689a6aa4cae622b8c6a2b6a2` after writer quiesce via deployment workflow checkout/reset + `systemctl restart admin_bot`; no DB restore and no schema migration needed. Old 2.58.366 code is compatible with the unchanged schema and its previous admin UI/API behavior; HTML is always no-store and fingerprinted assets prevent stale-mix cache issues.
- Do not restore DB over accepted votes/orders; use forward-fix for state issues.

## Honest gaps / not claimed

- Real Telegram Desktop/WebView/Mini App on iOS/Android/Safari, real mobile/hardware GPU FPS/INP/battery/soak, and real production VPS/proxy/gzip/cache/provider/Stars checks were not executed here; local evidence is headless Chromium/SwiftShader over a synthetic loopback fixture (no production login, Telegram initData, keys, PII, HAR).
- No 120 s wall-clock Thread watch or 20–30 min soak; synthetic scheduler (600 ticks/10 s), 30 s idle + 10 s VHS mutations, 50 route transitions and hidden/off RAF inventory were checked instead.
- Full repository `pytest` was not run; the relevant 360-test critical suite and 17 JS contracts pass. Pre-existing base JS `routing_test.js` failure remains recorded in the corrective evidence and is not caused by this change.
- Local warm first-action median 1623 ms is slightly above the 1.5 s target (+0.12 s) on software-rendered headless Chromium; not a production/hardware benchmark.
- Dense memory table headers wrap on narrow columns and Oversight 320 time-range buttons wrap without clipping/overflow; palette secondary row keys may ellipsize; mobile memory consumption was not measured on a device.
- Documentation-only wording nit «17 defer-скриптов» is corrected in `plans/features/admin-ui-r2-corrective-01/evidence/README.md` to 17 external scripts = 16 `defer` + 1 synchronous Telegram SDK; prior evidence raw captures stay historical.
