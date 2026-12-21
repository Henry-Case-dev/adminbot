# R05B-LAYOUT — evidence (spec §6)

## Identity

- Task: `R05B-LAYOUT` (corrective spec `plans/ADMINBOT-R05B-FX-CORRECTIVE-SPEC.md` §6, §8).
- Base commit: `5d97fe2082bb327985b518dfdc71a491b6fec9f8`.
- Product/tests commit: `c8ff266bf1a54baf1e16247dd667c3638709d2ab`.
- Evidence commit: this commit (HEAD of `feature/r05b-layout`).
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/R05B-LAYOUT-8dbabad08dfe-89054d6d`.
- Scope: LAYOUT only. Production, Telegram, Gateway, other R05B branches and workflow task were not touched; spec files under `plans/` remain untracked and are not part of either commit.

## Changed behavior

1. **Modules.** Added `:data-count="g.items.length"` to `.module-list`; unified `.module-toolbar`, `.module-catalog`, group header and list at 1440px (removed the conflicting 78rem block on list/toolbar, overrode `.nc-frame__content > *` max-width with equal specificity); removed card `max-width:420px` so columns fill aligned tracks. Added `.module-group` inline-size container and the 5-card container rule (>=1556px fits 5 columns via base 300px auto-fit; 1242–1555px forces 3+2; narrower auto-fit gives 2+2+1/1).
2. **Status.** Desktop grid areas are `"summary brain" "links brain" "models models"` with `grid-template-rows: auto 1fr auto`; summary stays `align-self:start`; brain frame/content/brain stretch and grow to the left column height; models start below the taller column; <=860px keeps `"summary" "links" "brain" "models"` single column.
3. **Heartbeat tooltip.** After opening, measured viewport space flips it above when needed and detects clipping ancestors; clipping triggers a body teleport with fixed viewport coordinates while keeping `id="hb-tip"`/`aria-describedby="hb-tip"`, outside pointer/touch close, Escape close, and reposition on scroll/resize. `.hb-tip` added to scroll/reveal hole/exclude selectors and vendor sensitive snapshot selector.
4. **Module telemetry copy.** `moduleCardWork` is separate from saved `moduleCardEnabled`; absent checks show `Нет данных о работе` with a concrete reason in `title`/`aria-label`; expected/pending checks show `Проверяем`; explicit errors stay `Не удалось проверить`; last activity (`last_activity_at`) retained in titles. Removed repeated `Измерение не подтверждено` / `Нет данных о запусках` from card work.
5. **Section transitions.** Status hero wrapper is no longer one decrypt target; composition creates one independent overlay/engine per target (summary, brain, links, models table) sharing one group id/startedAt/duration; composition fallback paints transparent gaps and opaque target surfaces to avoid original+new text overlap; stale disconnected targets are cleared; scroll ownership cancels active and pending reveals even when `revealItems` is empty, while programmatic scroll reset/restore does not; watcher coverage accounts for pending reveals.

## Commands and results

Environment: Node `v22.24.0`; Python `3.12.16` via `/scratch/r05-venv312/bin/python`; Chromium `/usr/bin/chromium` headless via Playwright with loopback fixture `plans/features/r05-ux/evidence/scripts/fixture_server.py` (synthetic data only).

Passed JS contracts (rc=0):

```bash
node tests/js/r05b_layout_test.js                                      # R05B-LAYOUT-OK
node tests/js/r05_ux_screens_test.js                                   # R05-UX-SCREENS-OK
node tests/js/admin_ui_r2_corrective_04_heartbeat_test.js              # ADMIN-UI-R2-CORRECTIVE-04-HEARTBEAT-OK
node tests/js/admin_ui_r2_corrective_03_test.js                        # ADMIN-UI-R2-CORRECTIVE-03-OK
node tests/js/admin_ui_r2_round2_regressions_test.js                   # ADMIN-UI-R2-ROUND2-REGRESSIONS-OK
node tests/js/admin_ui_r2_effect_fidelity_test.js                      # ADMIN-UI-R2-EFFECT-FIDELITY-OK
node tests/js/admin_ui_r2_live_fix_03_test.js                          # ADMIN-UI-R2-LIVE-FIX-03-OK
node tests/js/round1025_f11_status_grid_test.js                        # F11-STATUS-GRID-OK / F11-HEARTBEAT-OK
node tests/js/round1025_f4_catalog_ui_test.js                          # MODULE-CATALOG-OK
node tests/js/round1025_hotfix6_lens_heartbeat_shell_test.js           # HOTFIX6-LENS-HEARTBEAT-SHELL-OK
node tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js                # 142 checks OK
node tests/js/mod_acl_ux_m4_catalog_test.js                            # 207 checks OK
node tests/js/mod_acl_ux_m5c_corrective_test.js                        # 54 checks OK
node tests/js/r05_fx_effects_test.js                                   # R05-FX-EFFECTS-OK
node tests/js/r05_route_ui_test.js                                     # R05-ROUTE-UI-OK
```

Python checks (rc=0): `60 passed, 1 warning`:

```bash
/scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_r05b_layout.py tests/test_r05_ux_screens.py \
  tests/test_admin_ui_r2_corrective_04_heartbeat.py \
  tests/test_webapp_evol_w9_responsive.py \
  tests/test_asap8_v6_c06a_heartbeat.py tests/test_asap8_v6_c06a_status_ui.py
```

Syntax/diff: `node --check` on `web/app.js`, `web/static/neural/neural-scene.js`, `web/static/neural/neural-vendor.js` — OK; `git diff --check` — clean.

Rendered local probe (rc=0, `raw/probe_layout.json`, `pageerrors=[]`, probe `errors=[]`):

```bash
TMPDIR=/tmp /scratch/r05-venv312/bin/python \
  plans/features/r05b-layout/evidence/scripts/probe_layout.py \
  --out plans/features/r05b-layout/evidence/raw/probe_layout.json
```

Measured results:
- Modules at 390/768/1280/1600/1920: toolbar, catalog, group title and list share identical x/width/right (e.g. 1280: x262 w980 right1242; 1920: x262 w1440 right1702); doc/main overflow 0; 5-card groups 1 col at 390, 2 cols (2+2+1) at 768, 3 cols (3+2) at 1280/1600/1920 within unified 1440 cap; card text overflow false.
- Status: 1280 summary 637×351, links directly under summary (x262 y483), brain 329×451 aligned to combined left bottom 569, models starts y583 (=569+14); 1600/1920 same; 390/768 single-column order summary→links→brain→models; overflow 0.
- Heartbeat at 360×800: tooltip open in viewport (`inViewport=true`), flips above near viewport bottom (`hb-tip--above`); Escape and outside pointer close it; with artificially clipped ancestor it teleports to body fixed (`hb-tip--above hb-tip--portal`, `inBody=true`, `position=fixed`, in viewport).
- Return AI→Status: 5 independent reveal targets (summary, brain frame, 2 hub-card links, models table), all same group id/startedAt/duration=520, no `.nc-home-hero` wrapper target, 5 overlays, `coversHeroFull=false`.
- Modules visible work texts: `Работает`, `Пока нет запусков`, `Не удалось проверить`, `Проверяем`, `Нет данных о работе`, `Не выполняется`; no repeated `Измерение не подтверждено`.

## Skips / baseline failures

- Full `tests/js/*.js` sweep ran 175 files: 151 passed, 24 failed on pre-existing/unrelated baseline expectations (documented in `plans/features/r05-ux/evidence/README.md` and stale pinned-package/version assertions such as `round1025_hotfix7_shell_glass_heartbeat_test.js` expecting APP_VERSION 2.58.255, `round1020_ui*` tab list, `mod_acl_ux_m4_review_fixes_test.js` tri-state CSS, `asap8_w2_shell_mobile_nav_test.js`). None touch LAYOUT-changed contracts; targeted relevant suites above all pass.
- Live Telegram Desktop/Android Mini App and production delivery were not checked (out of scope/not deployed).
- Module pending state relies on existing state fields (`observed` pending/checking, `checking`, `check_pending`, `observed_pending`, or `ready===true` with no result yet); backend observation providers were not changed.
