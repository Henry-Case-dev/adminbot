# Release 2.58.335 — shop interface lifecycle merge

Date: 2026-12-09
Branch: `release/2.58.335-shop`

## Inputs

- Base: `8d723b5cdb217b77c1d7331e80ee3701229564a8` (2.58.334 combined
  electorate/cancel + rich notifications, including the 391-file audit pin).
- Approved shop candidate: `3fc388ef933d885bc38e018e862256d79da5b4a8`
  (rev20 intake ambiguity + forum-topic resend + cancel; rev14/rev8
  nearest-term, one-window/TTL, admin menu behavior).
- Merge base: `727ef48c12075381118148b4f94bc50faf2d1bf9`.
- Merge commit: `6a75e51eb0fc3962a42ba83300251f183ff00242`
  (parents `8d723b5c` + `3fc388ef`).
- Merge tree: `d21b1fcc943f21e75bc55d2c4a5dc5fb2bc47b78`.
- Version commit: the commit containing this report (`APP_VERSION =
  "2.58.335"`).
- Rollback base: `8d723b5c` (2.58.334); optional earlier rollback base:
  `345885a7` (2.58.333).

No rebase or squash was used.

## Conflict resolution

Only `web/app.js` conflicted. Both hunks were independent state blocks and both
were retained:

- rich notification admin state/methods (`shopNotifyMode*`, `loadShopTimers`
  notification payload);
- shop menu-behavior state/methods (`shopMenuBehavior*`, per-scope drafts,
  epoch/abort, dirty-leave prompt).

No shared key was dropped, renamed or retargeted.

## Semantic review of auto-merged files

- `services/shop_moderation_intake.py`: base quorum-free deterministic
  `_plan_vote`/`_preview`/`_decision_line` retained together with the shop
  duplicate-exact-tier chooser and `tier_id`, nearest-term warning, forum-topic
  and cancel paths. Duplicate exact tiers return a real chooser and never
  preselect the first tier; the eventual new-vote preview carries no quorum
  sentence.
- `services/shop_panel.py`: base zero-quorum hiding (`_vote_quorum`) retained
  together with the shop owner actual-price `display_price`/`preview_view` and
  `tier_wait_view`.
- `services/shop_vote_lifecycle.py`, `services/shop_vote_conditions.py`,
  `services/shop_votes.py`, `services/shop_vote_effects.py`: byte-identical to
  `8d723b5c`; the shop candidate does not touch the electorate/rich
  notification engine.
- `handlers/shop_panel.py`, `services/shop_panel_store.py`, `web/api/shop.py`,
  `web/index.html`, `web/static/app.css`: merge kept both sides. The shop
  routes fixture was re-emitted (26 routes) so `tests.routes_contract --check`
  passes for both `routes.py` and `shop.py`.

## Merged-seam regressions

- `tests/test_shop_interface_lifecycle_rev20.py` duplicate-exact tests now also
  assert that neither the duplicate chooser nor the resulting new-vote preview
  contains quorum wording. On `3fc388ef` those two assertions are RED (the
  pre-merge preview still showed `кворум 3 ...`); on the merge they are GREEN.
- `tests/test_moderation_interaction_live_01.py` was reconciled with the
  approved nearest-term wait stage (`awaiting_tier`), actionable term buttons
  and owner-facing strings. One real gap was fixed: a transient panel-store
  lock during the new tier-wait L1 continuation now reports the existing
  "занято / не исполнено / не списано" retry instead of letting
  `sqlite3.OperationalError` escape and losing the open order. Success-path
  behavior is unchanged.
- Existing rev8/rev14/rev20 tests cover forum-topic resend, window/TTL/cancel,
  owner-free display and duplicate tier ids; all remain green.

## Version pins (2.58.335)

- `config/settings.py` — `APP_VERSION = "2.58.335"`.
- `tests/test_q07_field_stats.py` — two synthetic `config_version` values.
- `tools/ui_mod_acl_m4b2_status_e2e.py` — three live/status version strings.
- `tools/ui_mod_acl_m4b3_status_e2e.py` — `PROD_VERSION`.

Historical `2.58.334`/`2.58.333` notes in docs and test docstrings were left
unchanged. `tests/test_evol018_prompt_audit.py` stays at the 391-file pin; the
shop merge adds no new audited service/handler module. No DDL/schema change, no
settings reset.

## Checks and results

- `pytest tests/test_shop*.py` — **1497 passed**.
- Vote/moderation group (vote simulation, electorate, all `test_shop_vote*`,
  adaptive votes, moderation intake/intent, cancel) — **486 passed**.
- All `test_moderation*.py` + `test_mod_acl_ux_01_m3_module_routes.py` —
  **107 passed**.
- Window/owner-free/web/routes/composition —
  **191 passed, 1 known baseline failure**
  (`test_webapp_evol_w15_composition::test_role_classes_have_no_literal_geometry`).
- Version/audit focused (`release_manifest`, `q07`, `soul1` version,
  `evol018` prompt audit, `param_catalog`) — **90 passed**.
- `python -m tests.routes_contract --check` — OK (84 routes.py + 26 shop.py).
- `py_compile` of touched Python modules — OK; `node --check web/app.js` — OK;
  `git diff --check` — OK.
- Both rev20 tests: **4 passed**; the added no-quorum assertions are RED on the
  pre-merge candidate and GREEN on the merge.

### Base-identical wider failures (not introduced by this merge)

- `test_webapp_evol_w15_composition::test_role_classes_have_no_literal_geometry`
  — identical at `8d723b5c`.
- `test_cfg03_param_audit.py` — the same 5 pinned-count failures at
  `8d723b5c`.
- `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
  — identical at `8d723b5c`.
- `test_mod_acl_ux_01_m4_module_params.py` — 3 stale-fixture failures
  (`keys_llm` 11 vs 9) identical at `8d723b5c`; outside this release's
  selected shop/merge surface.

## Deployment

Deployment is **not** part of this task and was not performed. 2.58.334
deployment was still in progress. Next stage: independent combined review; deploy
only after 2.58.334 is verified. No SSH, Telegram, Stars or push occurred.

## Rollback

Code-only rollback to `8d723b5c` (2.58.334) after quiescing writers; no DDL,
schema 63 and existing data are unchanged. `345885a7` remains the earlier
2.58.333 rollback base.
