# PRODUCTION-LINEAGE — 2.58.347 delta from deployed 2.58.346

Evidence-only document. Produced by a non-author executor; product, tests,
prompts, schema and production were not modified.

## 1. Fixed endpoints

| Role | Commit | Tree |
|---|---|---|
| Production HEAD (read-only SSH, 2026-12-14) | `70a34a62db228831c9209329a904a34441e6eb29` | `48880cc89af303e7b97871d70cf917c112d42e60` |
| Base of the release branch | `255a8d143cc13b577590b9c6b2e68048c35c23a0` | `9cbfeee4714e0618afab65b8c645c86826d53c1a` |
| Code candidate | `7a0694942b888d6afa876ab0eab13f7244017632` | `4534099541956190bd58813ab6a6f5c97fc91a04` |
| Evidence commit on release branch | `6bc4810a8fa164d9918e99126fc8a754851b3302` (before this evidence round) | `56cd7ecb35c98f3dc3435561d2e9572242d0a715` |

`git merge-base --is-ancestor` returns 0 for `70a34a62 -> 255a8d14`,
`255a8d14 -> 7a069494` and `70a34a62 -> 7a069494`; the production checkout was
verified over SSH with `git rev-parse HEAD` = `70a34a62…`. See
`IDENTITY-EXEC.md` for raw commands.

`git diff --name-status 70a34a62 7a069494` = **72 product/test/tool paths +
208 evidence paths**. Product paths are grouped below; evidence-only additions
are prior evidence packages and tests, not runtime code.

## 2. Coverage by prior approvals (slice level)

This is a mapping of the existing evidence to the product paths in the release
delta, not a new audit. Shared paths (for example `bot.py`, `handlers/shop_panel.py`,
`web/api/shop.py`) appear in more than one row because they carry changes from
more than one approved slice.

### A. Release metadata — 2 paths

`config/settings.py`, `plans/docs/param-registry-round1025.meta.md`

- **What:** `APP_VERSION` 2.58.346 → 2.58.347 and the registry meta pin.
- **Prior/contract:** `evidence/epic-lp-final-release/VERSION-SCHEMA.txt` for
  the 2.58.346 baseline; `evidence/epic-lp-release-347/VERSION-SCHEMA.txt` and
  the version-contract tests in this release.
- **Status:** release-only; no product behavior. `APP_VERSION=2.58.347` and
  `assert_version_contract` pass on `7a069494`.

### B. Moderation final accept r3 / release integration — 16 paths

`bot.py` (getMe cache part), `handlers/shop_panel.py`,
`services/chat_prompts.py`, `services/prompt_registry.py`,
`services/shop_moderation_intake.py`, `services/shop_moderation_intent.py`,
`services/shop_panel_store.py`, `tests/test_moderation_final_accept_fix_255a.py`,
`tests/test_moderation_media_allow_filter_01.py`,
`tests/test_moderation_reverse_edit_bypass_01.py`,
`tests/test_moderation_reverse_independent_01.py`,
`tests/test_shop_moderation_intake.py`, `tests/test_shop_panel.py`,
`tests/test_shop_pending_input_plain_2026_12_12.py`,
`tests/test_virtual_semantic_p3_target_fallback.py`,
`tests/support/virtual_semantic_scenario.py`

- **Commits:** `be0b0648` → `d08e8853` → `74fcbadc` (r3); `8f8c8451`
  (release-integration target provenance); earlier `db59d5f2` chain.
- **Prior approvals:** `evidence/moderation-fix-be0b-review/REVIEW.md`
  (NEEDS_FIXES on be0b), `evidence/moderation-fix-be0b-r2/README.md`
  (d08e source), `evidence/moderation-fix-74fc-review/REVIEW.md` **APPROVED**
  for 74fcbadc/43e547f6, `evidence/moderation-target-8f8c/REVIEW.md`
  **approved for controlled delivery** (open live gaps named there),
  `evidence/moderation-release-integration-review-r2/` for the earlier
  integration package, `evidence/moderation-fix-255a/README.md` for the base.
- **Residual:** exact 2.58.347 moderation cards were not rerun in official
  Telegram/Browser Use; the combined moderation tests are run on the exact
  candidate in this package. Real Telegram/Stars were not used.

### C. Shortfall / truthful preview / execution — 10 paths

`bot.py` (task-failure notice part), `services/managed_directives.py`,
`services/shop_execution.py`, `services/shop_panel.py`,
`tests/test_shop_task_delivery_state.py`,
`tests/test_shop_task_run_shortfall_r11.py`,
`tests/test_shop_task_preview_truth_60235.py`,
`tests/test_shop_settlement_fix_2026_12_12.py`,
`tests/test_shop_settlement_fix_r2_2026_12_12.py`,
`tests/test_shop_settlement_fix_r4_2026_12_13.py`

- **Commits:** `d3e501ed` (R11), `255a8d143` (truthful paid-task preview and
  exact-count coverage), `95f95842` (R11-F1).
- **Prior approvals:** `evidence/shop-agentic-60235-review/REVIEW.md`
  (NEEDS_FIXES: F1 preview promise, F3 exact-count branch),
  `evidence/shop-journeys-60235-review/REVIEW-FINAL.md` (J1–J5 143/143,
  APPROVED for the fixed 255a8d14 line),
  `evidence/shop-journeys-255a-preview-review/REVIEW.md` (28/28 preview
  checks on exact 255a8d14),
  `evidence/shop-task-shortfall-255a-review/REVIEW.md` (base RED proof),
  `evidence/shop-task-shortfall-fix-95f-review/REVIEW.md` **APPROVED** for
  95f95842/c0e8678d (920 passed, base-red regression).
- **Residual:** real Stars/refund execution remains a platform gap; no real
  payment was made. The legacy production rows are separately reported in
  `LEGACY-SHORTFALL.md`.

### D. Calendar / continuation / cancellation — 22 paths

`handlers/shop_service_cancel.py`, `services/direct_chat_service.py`,
`services/direct_l1.py`, `services/schedule_calendar.py`,
`services/shop_task_effect.py`, `services/shop_task_plan.py`,
`services/shop_panel.py`, `tests/test_shop_acceptance_virtual_e2e.py`,
`tests/test_interval_term_2026_12_04.py`,
`tests/test_shop_calendar_schedule_contract_r12.py`,
`tests/test_shop_cancel_intent.py`,
`tests/test_shop_preview_term_2026_12_05.py`,
`tests/test_shop_task_plan_contract_2026_12_12.py`,
`tests/test_shop_task_root_fix_r6.py`,
`tests/test_shop_task_schedule_base_red_r13.py`,
`tests/test_shop_task_schedule_differential_r13.py`,
`tests/test_shop_task_schedule_provenance_r7.py`,
`tests/test_shop_task_scheduler_cancel_r11.py`,
`tests/test_shop_task_semantic_delay_r8.py`,
`tests/test_shop_financial_status_r9_2026_12_13.py`,
`tests/test_shop_web.py` (schedule/continuation part),
`tests/test_shop_task_preview_truth_60235.py` (deadline part)

- **Commits:** `812e16782`, `704a567f2`, `2f81cb071`, `841536a96`,
  `9a064ea54`, `ca18003c4`, `3a3f369a4`.
- **Prior approvals:** `evidence/shop-calendar-review-r12/REVIEW.md`
  (NEEDS_FIXES), `evidence/shop-calendar-review-r13/REVIEW.md` and
  `evidence/shop-calendar-review-r13-final/REVIEW.md` **READY_TO_SHIP for
  release preparation**; `evidence/shop-calendar-fix-r13/REPORT.md` and
  `evidence/shop-calendar-exec-r13/` (independent Browser Use, 39 payload
  files); `evidence/shop-task-root-fix-r11/README.md`;
  `evidence/auction-3a3f/REVIEW-3a3f.md` for the refund/displaced-order part.
- **Residual:** official Telegram client not rendered; the r13 independent
  Browser Use is on the r13 line and is cited as prior evidence.

### E. Shop UI / web / auction / owner-free — 21 paths

`web/app.js`, `web/index.html`, `web/static/app.css`, `web/shop.html`,
`web/app.py`, `web/api/shop.py` (web/auction part),
`tools/ui_voting_timers_admin_e2e.py`, `services/shop_auction.py`,
`services/shop_panel.py` (UI/status part),
`tests/js/shop_chat_config_web_test.js`,
`tests/js/shop_checkout_offer_summary_test.js`,
`tests/js/shop_duration_selection_test.js`,
`tests/js/shop_offer_presentation_ux_test.js`, `tests/js/shop_ui_test.js`,
`tests/test_shop_ui_css_320.py`, `tests/test_shop_ui_rebuild_fix_255a.py`,
`tests/test_shop_web.py`, `tests/test_shop_auction.py`,
`tests/test_shop_auction_refund_copy.py`,
`tests/test_shop_financial_status_r9_2026_12_13.py`,
`tests/test_shop_panel.py` (UI part)

- **Commits:** `cefb74fe2`, `1f977c192`, `8b55a0d18`, `4f594c2f0`,
  `cdc640c48`, `5cbc1c3a2`, `b2f13a9c1`, `3287b23f7`, `33dfbe484`,
  `8ccacff87`, `4e6ccc424`, `c531cd825`, `7afeec7bb`, `d2665fca` (merge).
- **Prior approvals:** `evidence/shop-ui-rebuild-review-60235/REVIEW.md`
  (NEEDS_FIXES: 320 nav, admin scope), `evidence/shop-ui-rebuild-fix-1f97-review/REVIEW.md`
  (**UNPROVEN independent visual** for 1f977c19 after the fix),
  `evidence/shop-ui-rebuild-1f97-bu/README.md` (independent Playwright +
  Browser Use on exact 1f977c19: compact nav, auction holder/bid, admin intake,
  active/purchases; only the 320 admin strict `overflowNodes` was RED and was
  fixed by 8b55a0d1), `evidence/shop-ui-css-320-review/REVIEW-FINAL.md`
  **APPROVED** (Playwright on exact 8b55a0d1; CSS-only product diff),
  `evidence/epic-lp-web-merge-01-review/REVIEW.md` **APPROVED** for
  `d2665fca` merge correctness, `evidence/epic-lp-ux-review-final3/REVIEW.md`
  **READY_TO_SHIP** for the web/owner-free scope (PW 205/205 + Browser Use
  33/33 on `b2f13a9c`), `evidence/auction-3a3f/REVIEW-3a3f.md` and
  `evidence/auction-admin-60235/REVIEW.md` **approved for controlled
  deployment** (auction UI/history/refund copy), `evidence/visual-60235/REVIEW.md`
  PASS for the 60235 shop/admin/Mini App surface.
- **Residual:** independent Browser Use on the exact 8b55a0d1 fixed CSS is not
  present (Playwright is). Official Telegram WebView/Mini App and real Stars are
  not tested. This is the visual gap left for Reviewer/visual acceptance.

### F. Avatar / checkout / purchase — 8 paths

`bot.py` (avatar preflight hooks), `handlers/shop_panel.py` (checkout part),
`services/shop_avatar_effect.py`, `services/shop_checkout_claim.py`,
`services/shop_service.py`, `web/api/shop.py` (avatar part),
`tests/test_shop_avatar_effect.py`, `tests/test_webapp_avatars_ui.py`

- **Commits:** `4273ee38f`, `aad20e95e`, `30f4b1f68`, `4933ce454`,
  `78471e45c`, `d23615a30`.
- **Prior approvals:** `evidence/shop-avatar-fix-r3/README.md`,
  `evidence/shop-avatar-exec-fix/README.md` (D1/D2/D3),
  `evidence/shop-avatar-fix-r4/README.md`,
  `evidence/shop-avatar-exec-final/README.md`,
  `evidence/shop-avatar-review-final5/REVIEW.md` **READY_TO_SHIP for
  controlled deployment (engineering)**, with real Telegram/BU named as gaps;
  `evidence/avatar-visual-60235/` for the rendered surface.
- **Residual:** real Telegram/Stars; the avatar 60235 visual package is the
  latest rendered evidence. No confirmed product defect in the reviewed scope.

### G. Personality / admin cancel — 5 paths

`services/shop_personality_effect.py`, `services/shop_service.py` (personality part),
`web/api/shop.py` (personality part),
`tests/test_shop_personality_admin_cancel.py`,
`tests/test_shop_personality_task_effects.py`

- **Commits:** `654fc8bfc`, `98dc39412`, `35cd29747`, `0eb0c104a`,
  `726d3bed7`.
- **Prior approvals:** `evidence/shop-exec-personality-final-60235-review/REVIEW.md`
  **APPROVED (candidate-bound, virtual/engineering scope)** for the paid
  personality runtime; `evidence/shop-exec-personality-cancel-r7b/README.md`
  (source export), `evidence/shop-exec-personality-task-review-r7c/REVIEW.md`
  (NEEDS_FIXES M1 on 654fc8bf, false 409 text), and
  `evidence/shop-exec-personality-cancel-r8/README.md` (98dc39412 fixes the
  truthful 409; r8 candidate-bound).
- **Lineage gap:** `35cd29747`, `0eb0c104a`, `726d3bed7` are later
  panel/cancellation corrections without a separate candidate-bound review in
  the evidence tree. They are covered by the combined candidate tests in this
  package (`moderation`, `fix-regressions`, `shop-ui`), but not by a dedicated
  prior approval. This is a proof gap, not a confirmed defect.

## 3. Explicit gaps

1. `35cd29747`, `0eb0c104a`, `726d3bed7` (personality/admin-cancel corrections)
   have no dedicated candidate-bound review; combined tests cover final bytes.
2. The 60235 integration itself was reviewed for **merge correctness only**
   (`evidence/epic-lp-final-integration/REVIEW-merge.md`); independent
   approvals exist for its input slices, but not for every merge commit.
3. Independent Browser Use on exact `8b55a0d1` (fixed 320 CSS) is absent;
   Playwright is present. Official Telegram WebView/Mini App and real
   Telegram/Stars are unproven.
4. Moderation r3 visual evidence is local Chromium (360/1024), not official
   Telegram; exact 2.58.347 Telegram E2E was not run.

These gaps are carried into the release review; they are not silent approvals.
