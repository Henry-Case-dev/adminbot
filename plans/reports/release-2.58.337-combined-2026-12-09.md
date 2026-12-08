# Release 2.58.337 — combined shop live-tier + current-state awareness

Date: 2026-12-09
Branch: `release/2.58.337-combined`

## Inputs (independently approved)

- Base / rollback: `1f77eac6021b74bc418fa764abde1455d2ad2b22`
  (tree `e227a609ad66e17acca30648e7fd4fb2fce965a0`; version `2.58.336`).
- State input: `696de4bd61a9efc82ed58f01c484808b57022f01`
  (tree `9ce7365fb711f8552502d6613db0ddb0b0cd7d8f`; parent
  `37f13c4a48f3ef3b7dbafbb8537f7421a0ff3709`). Contains the independently
  approved result/roles/periodic slice
  `aa4b4b5229526cdd001f0577ed8f4ff6fce5bc10`
  (tree `dd96d5481b3826b563e50c72355d07af1eda261f`).
- Shop input: `defe2fae00966eacf833477dd115d794c6dca22c`
  (tree `6965b7c30db70176f13a937c914315038cdbdf6e`; branch
  `fix/shop-live-tier`; parent `0f359b688eb54b914a926c8ce9468d9efbcdf48d`,
  tree `859271b0030b78439fe833c37ad3173564725202`, parent `1f77eac`).
- Merge base of both inputs: `1f77eac`.

No rebase or squash was used. The state and shop inputs are real histories.

## Merge commit

- `a20ab031fc35ab1d34d6f05c77f4f797f1c7c50f` — real `--no-ff` merge of
  `defe2fae0` into `696de4bd`.
  - parents: `696de4bd61a9efc82ed58f01c484808b57022f01` +
    `defe2fae00966eacf833477dd115d794c6dca22c`
  - tree: `3723b2d5ed8ef684b758ff35a6c18b87bedff590` (identical to the
    clean `git merge-tree --write-tree` result `3723b2d5…`, so no conflict
    resolution was needed).
- Delta vs `1f77eac`: **55 files, +4731 / −239** (state 40 + shop 15,
  including the approved shop evidence `evidence/shop-live-tier-rev31/`,
  `evidence/shop-live-tier-rev37/`).
- No `services/database.py` or migration file changed: no new DDL, no
  schema-version bump (`PRAGMA user_version` stays 63), no settings reset.

## Combined seam verification

- **Shop tier wake → intake → vote/result/pending recovery.** The shop input
  only changes `handlers/shop_panel.py`, `services/shop_panel.py` and
  `services/shop_panel_store.py`; the state input changes
  `services/shop_vote_lifecycle.py` / `services/shop_votes.py` and the
  read-only `services/current_state.py`. The two sides write/read the same
  durable `shop_orders` / `shop_service_claims` / `shop_votes` rows without a
  textual overlap, so the tier-wait continuation (intake `edit_field` /
  `confirm`) still reaches the same vote lifecycle and periodic recovery.
  The state readers only SELECT those existing rows and never buy, resume or
  mutate them.
- **Tier wake ownership.** One retained `asyncio.TimerHandle` per warning
  token, cancelled/re-armed by setup/recover/manual/cancel/timeout, and
  re-armed from durable `warned_tier_waits()` after a restart. Stale
  `sp:ifd` callbacks are rejected in `tier_resolving` / `cancelled` / `done`
  before `intake.edit_field`; the CAS winner is preserved.
- **State reads services/votes/obligations + actual Telegram.** `get_current_state`
  (20th tool) composes the existing effect journal (`obligation_effects`),
  open/approved votes (`shop_votes`), live obligations
  (`obligations_admin` / `managed_directives`), `shop_orders` +
  `shop_service_claims`, purchased personality (`chat_params`), and the
  actual `getChatMember` restriction. The actual Telegram end is
  authoritative; a recorded/actual mismatch is reported, never hidden.
- **Trusted viewer privacy.** Participant personality is returned only for the
  trusted `ctx.user_id` (alias/numeric target does not grant it); private
  pending services expose `owner_user_id` only to the buyer. The shared
  compact block contains active existence + target/action/end and an
  aggregate pending count, never another participant's confidential data.
- **One-read compact state into L1 + Writer.** `read_summary` is read once per
  turn; the same `context_block` is appended to the L1 planner payload and the
  L2 Writer system prompt (no second model stage, no second read). Empty
  state keeps the prompt byte-identical; the block is protected from
  truncation. `chat_id` is server context, never a model argument.
- **Unavailable != empty.** A missing schema, failed `obligations_admin` store,
  `getChatMember` failure or unavailable source returns typed
  `unavailable`/`unknown`; it is never rendered as a proven empty list.
- **Native pin/unpin and registry.** The merge does not touch the native
  pin/unpin path or the social/tool registry; the only registry additions
  (`current_state` capability/tool, 20th canonical tool) come from the
  approved state input. Native pin tests and the 20-tool canon pass.

## Version and audit pins (2.58.337)

- Corrective commit: the commit containing this report (child of
  `a20ab031`).
- `config/settings.py` — `APP_VERSION = "2.58.337"` with a release note;
  `2.58.336` demoted to `Prior:`.
- `tests/test_moderation_interaction_live_220.py` — live rev header.
- `tests/test_q07_field_stats.py` — two synthetic `config_version` fixtures.
- `tools/ui_mod_acl_m4b2_status_e2e.py` — three version/status fields.
- `tools/ui_mod_acl_m4b3_status_e2e.py` — `PROD_VERSION`.
- Exact version delta: **5 files / 9 occurrences** (2 + 1 + 2 + 3 + 1), the
  same standard set as `2.58.335`/`2.58.336`.
- Historical `2.58.336` remains only in the `config/settings.py` `Prior:`
  history and the approved `tests/test_shop_live_tier_rev31.py` docstring
  (its live base is 2.58.336).
- Prompt audit: `services/current_state.py` is a new read-only service file
  with no prompt constants, so the measured tree is **391 files / 93
  candidates / 91 closed code_source / 2 allowlist / 0 outside**.
  `tests/test_evol018_prompt_audit.py` and `docs/prompt-versioning-contract.md`
  §5 now state 391. Canonical tool count: **20**.

## Checks and results

- Focused combined shop/result/state/schema group
  (`test_shop_live_tier_rev31`, `test_shop_owner_free_privilege_01`,
  `test_current_state_awareness_01`, `test_moderation_production_fix`,
  `test_shop_vote_result_delivery`, `test_shop_adaptive_votes`) —
  **152 passed**.
- `test_current_state_awareness_01` + `test_shop_live_tier_rev31` alone —
  **41 passed**.
- Full assembled shop suite `tests/test_shop*.py` — **1487 passed**.
- L1/tool/schema group (`test_moderation_interaction_live_220`,
  `test_q07_field_stats`, `test_tool_schemas`, `test_action_runtime_e2e`,
  `test_agentic_ai_round1020`, `test_mca11_tool_result_round1028`) —
  **129 passed**.
- Native pin/registry/schema group (`test_shop_vote_native_notification`,
  `test_shop_vote_pin_gate`, `test_shop_release_258297`,
  `test_param_catalog`, `test_release_manifest`,
  `test_direct_l1_l1d_contract`, `test_tool_calling_round1015`,
  `test_tool_chains_round1026`, `test_action_runtime_media`,
  `test_lp11c_topic_consumers`, `test_lp12b_social_selection`) —
  **225 passed / 4 failed** (all 4 base-identical, below).
- Broad changed-test group (14 modules touched by the state input) —
  **648 passed / 19 failed** (all 19 reproduce identically on `1f77eac`).
- Version-contract group (`test_decision_making_round1026`,
  `test_image_context_memory_round1026`,
  `test_mca17c_invariants_round1047`) — **181 passed / 6 failed**
  (all 6 base-identical).
- `pytest -q tests/test_evol018_prompt_audit.py` — **12 passed** (391-file pin).
- `python -m tests.routes_contract --check` — **OK** (`routes.py` + `shop.py`
  fixtures).
- `py_compile` of all changed Python (state, shop, version-pin and audit
  modules) — **OK**.
- `node --check web/app.js` — **OK**.
- `git diff --check` — **OK**.

### Base-identical failures (not introduced by this release)

Every failure below was re-run on a detached `1f77eac` worktree and fails
identically there; the candidate adds **zero** new failures:

- `test_direct_l1_l1d_contract.py` — 2 stale canon/ladder pins
  (`SC17` expectation vs the already-deployed `SC18`/`SC19` relation).
- `test_tool_calling_round1015.py::…::test_identical_repeat_stops_by_no_progress`
  — expects 3 LLM calls, finalize path raises `AttributeError`; base-identical.
- `test_tool_chains_round1026.py::…::test_catalog_counts_unchanged` and the
  other param-registry count pins (`test_memory_lookup_round1026`,
  `test_telegram_reactions_round1026`, `test_image_context_memory_round1026`,
  `test_mca17c_invariants_round1047`, `test_decision_making_round1026`) —
  `756` actual vs the abandoned `703` pin.
- `tests/version_contract.py` meta pin — `plans/docs/param-registry-round1025.meta.md`
  is the historical F8 snapshot at `2.58.328`; it has not been a release pin
  since `2.58.329`, so the contract tests fail identically on `1f77eac`. This
  release follows the established 5-file/9-occurrence bump and does not
  rewrite the historical snapshot.
- `test_asap5_integration_w3.py` (8 nostalgia worker cases),
  `test_checkup_contract.py` (3 prompt-telemetry cases),
  `test_mca20_integration_round1045.py` (3 factcheck cases),
  `test_tool_download_quality_round1017.py` (2 downloader cases) — same
  environment/base failures on `1f77eac`.

## Live acceptance (pending, not run)

No production, SSH, Telegram, Stars, deploy or push occurred. The following
mandatory live checks remain pending for the independent reviewer / authorized
deployment and targeted live pass:

- manual **6 h** intake option in a real chat (shop rev31/rev37);
- real **30 s** tier-warning window: delivery-anchored deadline, manual
  choice, timeout continuation, stale-button rejection, restart re-arm;
- real vote **result** delivery and terminal-pending **result recovery**
  (state result/roles/periodic slice);
- real **current-state** read: actual Telegram mute/ban vs recorded,
  trusted-viewer privacy, and the compact block reaching L1 + Writer;
- native pin/unpin of a real poll.

## Rollback

Code-only rollback to `1f77eac` (2.58.336) after quiescing writers; earlier
rollback base `79d2f960` (2.58.335) and `8d723b5c` (2.58.334). No DDL/schema
change and no data reset, so existing shop orders, claims, votes, effects,
obligations and personality data are preserved. `PRAGMA user_version` remains
63.
