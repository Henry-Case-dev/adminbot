# Release 2.58.377 — R05B continuous scroll, background/select/layout and QRNG release

**Branch:** `release/2.58.377-final` (also fast-forwards `release/2.58.377-r05b`)
**Owner spec / addendum:** `plans/ADMINBOT-R05B-FX-CORRECTIVE-SPEC.md`, `plans/ADMINBOT-R05B-SCROLL-QRNG-ADDENDUM.md`
**Reviewed candidate HEAD:** `5d930041f8291a5667175e1d68a3e0ebc2c5d3e3`
**Reviewed product code commit:** `0af9d362aea538960afd56ced421c3f9808eca16`
**Independent engineering review (motion/QRNG recheck):**
`/workspace/adminbot/evidence/review-source-inputs-r05b/motion-recheck/validation.md` — **PASS**
`/workspace/adminbot/evidence/review-source-inputs-r05b/qrng-recheck/validation.md` — **PASS**
**Release metadata commit:** `96b65a858a8287ff8ce02aff273db59c315de74c` (version `2.58.377`; metadata/docs/version fixtures only)
**Base / production 2.58.376:** product `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e` (tree `ad5e9662c21ada775e65a3fcc6d2eff432574e0f`); release ref `e0fbb84d57e9724f4c50f54284c9ee0f66b19fad` (evidence commit on top of product)
**Date:** 22.12.2026

## Outcome

Admin users receive verified R05B + addendum fixes on production 2.58.376:

- **SCROLL / motion:** whole-card and graphics coverage with two-zone geometry,
  content-shaped measured rasters, confirm-before-mask, anchored card-bound
  output surface, compact private tail preserving scroll range, deferred VHS
  resize/budget changes during interaction and no per-upload mipmap on the
  raster content texture; S1–S6 covered by independent recheck.
- **SELECT:** all-type opening/selection, full-row area/opening side, stable
  registry and adapter semantics.
- **BG / layout / status / heartbeat:** seamless live-field background, VHS,
  hatch/no-stale-rectangle fallback, reduced gaps, unified module/status
  layout, heartbeat tooltip containment and text transitions.
- **QRNG:** automatic fallback for saved empty order when enabled, per-provider
  and chain-available reserves in Modules/Status, primary-change preview and
  explicit save/cancel, truthful IBM access diagnosis and scheduled/overdue/
  disabled states; Q1–Q11 covered by independent recheck.
- **Preserved:** all P0 2.58.376 factcheck/`AGENTS.md` rules and R04/R05
  behavior; no R06 (R06 files absent from diff).

## Release delta and preserved state

- Diff reviewed candidate `5d930041f..96b65a858` is metadata/docs/version only:
  `CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` line only),
  `plans/docs/param-registry-round1025.meta.md`, and version literals in five
  existing JS/Python test fixtures.
- Product runtime in this release branch is identical to reviewed candidate
  `5d930041f` and reviewed product code `0af9d362a`; no behavior edits in the
  release metadata commit.
- Production 2.58.376 base (`c9d4e8de6`, tree `ad5e9662c...`) is an ancestor
  of the release commit; reviewed candidate is an ancestor.
- Owner-authored prompts, Personality Core/Style/Expression, Law 14, settings,
  tariffs and rights unchanged: `FACTORY_SET_SHA256_12 f2fcbcef6056`,
  `seal_integrity {}`. Schema unchanged: global `user_version 65`,
  `SHOP_SCHEMA_VERSION 56`, `SHOP_VOTES_SCHEMA_VERSION 55`; no DDL/migration.
- Vendor bundle `canvas-ui.js` provenance intact:
  `0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545`,
  rebuild from merged `src/` byte-identical (repeat twice).

## Verification (this release execution, metadata commit `96b65a858`)

Raw checks in `checks/`; provenance in `PROVENANCE.md`.

- `checks/release_checks.txt`: version contract OK (`2.58.377`), param registry
  check OK (768 == REGISTRY), compileall/node check OK, `git diff --check`
  clean, protected paths unchanged vs production base, no R06 files, prompt and
  schema pins preserved.
- `checks/js_contracts.txt`: **18/18** JS contract scripts rc=0 (R05B
  scroll/bg/layout/select, R05/R04/R05B UI/motion, QRNG UI, version fixture
  suites).
- `checks/pytest_r05b_qrng.txt`: **287 passed** focused R05B/QRNG suites.
- `checks/pytest_p0_factcheck.txt`: **305 passed, 4 skipped** P0 factcheck
  contract/live-fix suites.
- `checks/pytest_release_tools.txt`: **232 passed, 1 pre-existing failure**
  (`test_deploy_identity_d4b::test_missing_root_or_commit_is_honest`, same
  baseline failure documented in 2.58.376 release).
- `checks/browser_contracts.txt`: rendered/browser suites **15 passed, 1 known
  timing-sensitive S4 failure** (`test_s4_live_data_resize_font_and_dpr` under
  cold SwiftShader; documented in independent motion recheck, also fails on
  targeted repeat; virtual-clock S4 passes and independent acceptance is PASS);
  `R05B-SELECT-ADAPTERS-OK`, `R05B-SELECT-LANDING-OK`.
- `checks/provenance_checks.txt`: release `SHA256SUMS.txt` 16/16 OK; esbuild
  0.28.2 rebuild byte-identical.
- Earlier broader QRNG exploratory run (`tests/test_qrng_p1_isolation.py`
  included) saw schema-version 48 vs current 65 and `_no_health purpose`
  failures; both are pre-existing stale baseline tests unrelated to this
  release and are not part of the focused acceptance set.

## Deployment / rollback

- Standard §7 deploy on `192.255.209.205:/var/www/admin_bot`, service
  `admin_bot`: fetch/checkout exact pushed release commit,
  `tools/release_manifest.py`, one controlled `systemctl restart admin_bot`,
  preserve `.env`, DB, media, caches and pre-existing untracked runtime files.
  No Telegram/production chat messages, owner prompts, personality or settings
  changes.
- Rollback target: production 2.58.376 product
  `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e` / release ref
  `e0fbb84d57e9724f4c50f54284c9ee0f66b19fad`; code-only rollback after writer
  quiesce, schema unchanged 65/56/55, no DB restore. Earlier rollback 2.58.375
  `4e6dc4b044b57688e4c73b7897501679a401f419` /
  `5d97fe2082bb327985b518dfdc71a491b6fec9f8`.
- Final deployment record: `DEPLOY_FINAL.md`.

## Honest residual

- Real Android Telegram WebView/device, real Telegram client and owner GPU
  hardware not verified; headless Chromium/SwiftShader only.
- Real IBM Cloud account access/refill/QPU job not verified (no external IBM
  credentials/network used in this release execution; local/disposable storage
  and controlled adapters cover adapter/UI/server contracts).
- Full U03 20-minute/10× campaign shortened paired probe was not executed;
  independent recheck 10 paired shortened runs passed owner ≤10% thresholds.
- WebGL context restore under SwiftShader remains NOT_VERIFIED (loss path
  works); known S4 SwiftShader timing flake in candidate browser test.
- Production live post-deploy verification is limited to read-only health,
  identity, state preservation, web shell/static contract and logs; no
  production chat messages or paid/QPU jobs were triggered.
