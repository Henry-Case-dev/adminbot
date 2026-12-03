# Release 2.58.299 — assembly (FINAL CANDIDATE, corrected after review BLK-01)

Status: **FINAL RELEASE CANDIDATE (corrected BLK-01) — frozen for bounded
re-review.** No push, no deploy, no production/SSH, no real Stars.

- Assembly worktree:
  `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-299-82337f3481eb-cf911718`
- Branch: `release-2-58-299`
- Base: `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9` — production 2.58.298,
  tree `22b72a574722b18e9601bd8f7193307ccd04e651`, schema v58
- Product candidate commit: `edf1f2336c74e3eb24ae2d283af8c9953e50df8e`
- Product candidate tree: `5f486df8dfe9cc48a33487168412328e67897402`
- Review-response commit: `edf1f2336` — **tests only**, stale registry pins
  700/299 → 703/302; product code is byte-identical to the previously reviewed
  `fd0e8465a` candidate.
- `APP_VERSION = "2.58.299"` (config/settings.py), version pins bumped.

## 1. Inputs

| Order | Candidate | Commit | Tree | Content |
|---|---|---|---|---|
| 1 | SHOP-CONFLICT-MODEL-01 A | `fb6b47c0cc62fa09f3d37ddb9e2d83b5e08cb3b1` | `2c49dce288ef76601cf00abf16d4ff36ccfce7c0` | typed claim/conflict model, `services/shop_claims.py`, migration v59, partial unique exclusive-holder index, `shop_replacements` token table |
| 2 | SHOP-AUCTION-01 B | `acefe132d086dc6f619986d4fe9c75b415054061` | `e1a8059d6fa931fd9b8fa2d8c3c13fad6d70ac87` | `services/shop_auction.py`, atomic outbid swap, refund-after-effect, personality/avatar supersede, bid card, web payload, 3 auction settings |
| 3 | PANEL-ACTIVE-CANCEL-01 r5 | `7569c092f1047ceea0da4e0a83b672d191078bf7` | `e9f864e86a8515d3ca806fc1130d915d9ebe6a2c` | `list_by_order` (WHERE order_id, newest-first), order-id directive resolution for personality/task, overlay clear by order_id, honest ACTION REQUIRED on failed clear, 205-directive regressions |
| 3r | Panel r5 independent review (evidence) | `4f6fa8bf9` | — | `plans/features/shop-panel-live-fixes/evidence/review-r5.md`, verdict APPROVED_FOR_RELEASE_PREPARATION |
| 4 | Release review BLK-01 corrective (tests only) | `edf1f2336` | `5f486df8` | stale registry pins 700/299 → 703/302 in `test_mca19_block_f_round1043.py` and `test_mca10b_random_applications_block_d_round1041.py` |

A was branched from `5c3322a13`; B is on top of A; the panel product commit is
based directly on `33c3bff53`. All merges are true 3-way merges against
production 2.58.298.

## 2. Merge order and conflicts

| Step | Commit | Description |
|---|---|---|
| 1 | `aba14c517` | merge A (`fb6b47c0`) into 2.58.298 base |
| 2 | `3d6c3d0cf` | merge B (`acefe132`) on top of A |
| 3 | `fc8cb0c47` | merge panel r5 product (`7569c092`) on top of A+B |
| 4 | `36ce77b74` | merge panel r5 review evidence (`4f6fa8bf`) |
| 5 | `fd0e8465a` | bump `APP_VERSION` and version pins (5 files / 9 occurrences) |
| 6 | `e9f5f12b` | independent release review — NEEDS_FIXES (BLK-01) |
| 7 | `edf1f2336` | BLK-01 pin correction (tests only) |
| 8 | evidence commit | this report |

**No conflict markers, no manual hunk resolution.** Git auto-merged the
overlapping files; every auto-merge was verified semantically, not just
textually:

| File | Sides | Preserved behaviour |
|---|---|---|
| `handlers/shop_panel.py` | 2.58.298 corrective + A/B + panel r5 | intake-owned term (`_intake_owns_term`), superseded/expired real term chooser, stale-price confirm guard (`price_xtr` / `expected_conflict` / `expected_price_xtr`), active-session stop via the single effect seam, private surface refresh |
| `services/shop_execution.py` | 2.58.298 corrective + B + panel r5 | durable `outcome_unknown` → `refund_attention` regardless of `stop_on_failure`; `_claim_held` before effect; `_on_effect_applied` + replacement reconcile; post-effect `_terminal_after_effect` / `_fenced_result` / `_cancel_orphan_effect` with honest ACTION REQUIRED and no auto-refund |
| `services/shop_panel.py` | B bid card + panel r5 | `active_view(..., stoppable_order_ids=...)`, `is_cancelled_session`, bid/holder card all present |
| `services/shop_personality_effect.py` | B supersede + panel r5 | `supersede_replaced` (B) and `cancel` / `session_live` / `default_effect` (panel) coexist; overlay `clear(order_id=...)` |
| `services/shop_task_effect.py` | A frozen `terms["plan"]` + panel r5 | typed plan from frozen terms preserved; `list_by_order`, order-id directive creation, `cancel` / `session_live` added |
| `services/managed_directives.py` | 2.58.298 `outcome_unknown` + panel `list_by_order` | both present |
| `bot.py` | A claim ports + B supersede + panel cancel registration | `_shop_claim_slots`, `_shop_supersede`, `register_effect(..., cancel=...)` for personality/task |

### Cross-candidate semantic checks

- Panel "stop active" and generic cancel both route through
  `PersonalityEffect.cancel` / `TaskEffect.cancel` (single cancel seam), never a
  second cancellation path; order-id lookup is authoritative, not term guess.
- A displaced auction order still cannot apply its effect (`_claim_held`), and
  a delivered-then-cancelled new order maps `cancelled → STATE_RESTORED` in
  `shop_auction.replacement_outcome_for_new_order`; the bounded
  `reconcile_replacements` restores the old claim (no old refund).
- The panel's post-effect fence returns before B's `_on_effect_applied`; the
  `swapped` replacement row is resolved by the same reconciliation loop
  (cancelled/failed → restored; delivered → applied). This is B's designed
  bounded path, not a lost effect.
- 2.58.298 task delivery: delivered still requires every occurrence step done;
  panel cancel makes the order terminal and the worker stops the directive.

## 3. Migration v59 proof (real runs on the final candidate)

Exactly one new migration: **v59 (A)**. v58 stays `58`
(`_SCHEMA_VERSION_SHOP_PANEL_DRAFTS = 58`, `_SCHEMA_VERSION_SHOP_CLAIMS = 59`);
B and panel r5 add no migration.

Direct `DatabaseService` run (fresh DB → reconstructed real v58 → upgrade →
second start) on the final corrected tree:

```
PRE user_version: 58
PRE v52..v58 present: True
PRE v59 tables: []
POST user_version: 59
POST book59: 1
POST book58: 1
POST v52..v58 intact: True
POST partial index: CREATE UNIQUE INDEX idx_shop_claim_exclusive_holder
  ON shop_service_claims(resource_key)
  WHERE mode = 'exclusive' AND state IN ('pending','held')
SECOND START user_version: 59
SECOND START book59: 1
```

Migration tests in `tests/test_shop_claims_conflict.py` all pass:
`test_fresh_db_reaches_v59_and_second_start_is_noop`,
`test_v58_copy_upgrades_once_and_keeps_v52_v58`,
`test_code_only_rollback_to_v58_runner_is_runnable`,
`test_partial_unique_index_rejects_second_exclusive_held_claim`.

## 4. Version bump 2.58.298 → 2.58.299

Exact repository pattern of `18a6eb4b7` (2.58.297 → 2.58.298):
**5 files / 9 occurrences**.

| File | Occurrences |
|---|---|
| `config/settings.py` (`APP_VERSION`) | 1 |
| `plans/docs/param-registry-round1025.meta.md` | 1 |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Historical prose mentions of 2.58.298 in evidence/reports and code comments were
left unchanged, as in prior bumps. Version-pin tests pass
(`test_q07_field_stats`, `test_deploy_identity`,
`test_aliases_render_round1022`, `test_prompt_versioning_enforcement`,
`test_soul1_core_version_propagation`).

## 5. Review BLK-01 — stale registry pins (corrected)

The first freeze reported "no new failure" **limited to the broad selection**.
The broad selection did not include the older parameter-registry pin tests, so
it missed two stale pins that the 700/299 → 703/302 release change legitimately
invalidates:

| File | Before | After |
|---|---|---|
| `tests/test_mca19_block_f_round1043.py:146` | `assert "700" in meta and "411" in meta and "299" in meta` | `assert "703" in meta and "411" in meta and "302" in meta` |
| `tests/test_mca10b_random_applications_block_d_round1041.py:337` | `assert fx["counts"]["delta"] == 299` | `assert fx["counts"]["delta"] == 302` |

Both files are test-only; no product code changed. A scan for other
same-class 700/299 registry pins found no further matches
(`test_round1025_f8_registry.py` was already updated to 703/302 in the B
candidate; the remaining `299` there is a historical comment, not an
assertion).

RED → GREEN proof:

- Detached worktree at the reviewed pre-fix HEAD `e9f5f12b`:
  `test_mca19_block_f_round1043.py::test_screen_map_and_registry_artifacts_regenerated`
  FAILED and
  `test_mca10b_random_applications_block_d_round1041.py::test_blockE_f8_check_green_and_baselines`
  FAILED — **2 failed**.
- Corrected candidate `edf1f2336`: both node IDs **2 passed**.

## 6. Full test matrix (real runs)

| Set | Result |
|---|---|
| A `tests/test_shop_claims_conflict.py` | **18 passed** |
| B `tests/test_shop_auction.py` | **21 passed** |
| Panel/effects: `test_shop_panel.py` (42) + `test_shop_personality_task_effects.py` (48) | **90 passed** |
| Focused (A+B+panel/effects+managed_directives) | **170 passed** = 18+21+90+41; the coordinator's 169 was measured at the intermediate HEAD, where `test_managed_directives.py` had 40 tests — panel r5 adds 1 (205-directive regressions) |
| Release-relevant pin/registry set (22 files): `test_mca19_block_f_round1043`, `test_mca19_rework_r1_round1044`, `test_mca10b_random_applications_block_d_round1041`, `test_round1025_f8_registry`, `test_q07_field_stats`, `test_aliases_render_round1022/1024`, `test_deploy_identity`, `test_prompt_versioning_enforcement`, `test_soul1_core_version_propagation`, `test_prompt_field_audit`, `test_evol018_prompt_audit`, `test_ia_inventory_round1025`, `test_frontend_tab_mapping`, `test_cfg03_param_audit`, `test_model_routing_registry_coverage`, `test_soul1_registry_completeness`, `test_soul1_capability_registry`, `test_soul1_core_registry_api`, `test_asap7_module_registry`, `test_command_registry_round1015`, `test_test_environment_registry` | **367 passed, 11 failed** — all 11 base-identical (table below) |
| Combined targeted release matrix after the pin fix (A+B+panel+focused+lifecycle 58+votes+natural purchase+task delivery+release_258298+version pins+the two corrected files) | **381 passed, 1 failed** — only `test_mca19_block_f_round1043.py::test_js_mirrors_mod_vision`, base-identical |
| Broad set (same selection as 2.58.298): all `tests/test_shop_*.py` + `test_action_grants`, `test_managed_directives`, `test_prompt_field_audit`, `test_evol018_prompt_audit`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_direct_chat`, `test_direct_chat_handlers` | **946 passed, 5 failed** (91 s) |

The corrected node IDs now pass:

- `tests/test_mca19_block_f_round1043.py::test_screen_map_and_registry_artifacts_regenerated`
- `tests/test_mca10b_random_applications_block_d_round1041.py::test_blockE_f8_check_green_and_baselines`

### Complete failure list and base identity (all on `33c3bff53`)

Every failure below was run on a detached `33c3bff53` worktree and reproduced
with the same node ID; none is caused by this release.

| # | Node ID | Base |
|---|---|---|
| 1 | `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants` | FAILED |
| 2 | `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute` | FAILED |
| 3 | `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds` | FAILED |
| 4 | `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds` | FAILED |
| 5 | `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` (`direct.base.synthesizer`) | FAILED |
| 6 | `test_mca19_block_f_round1043.py::test_js_mirrors_mod_vision` | FAILED |
| 7 | `test_ia_inventory_round1025.py::TestIaMapCoverage::test_no_orphan_tabs` | FAILED |
| 8 | `test_frontend_tab_mapping.py::TestJsMirror::test_matrix_nav_grouping_markers` | FAILED |
| 9 | `test_frontend_tab_mapping.py::TestJsMirror::test_access_windows` | FAILED |
| 10 | `test_frontend_tab_mapping.py::TestJsMirror::test_no_old_section_labels_in_web` | FAILED |
| 11 | `test_cfg03_param_audit.py::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented` | FAILED |
| 12 | `test_cfg03_param_audit.py::TestConsumerCoverage::test_dynamic_consumer_paths_intact` | FAILED |
| 13 | `test_model_routing_registry_coverage.py::test_every_text_call_site_is_mapped_or_explicitly_transport` | FAILED |
| 14 | `test_model_routing_registry_coverage.py::test_call_site_registry_points_at_real_functions_and_task_literals` | FAILED |
| 15 | `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` | FAILED |

No test that passes on base fails on the candidate.

## 7. Static and contract checks

| Check | Result |
|---|---|
| `python -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `python -m tests.routes_contract --check` | `CHECK OK` for `routes_contract.json` and `shop_routes_contract.json`, exit 0 |
| `git diff --check 33c3bff53..HEAD -- . ':!plans/**'` | exit 0 |
| `git diff --check 33c3bff53..HEAD` | one inherited nit only: `plans/features/shop-auction-01/evidence/review-r1.md:204: new blank line at EOF` — approved B input evidence, not code |

## 8. Preservation

- Changed-file set vs base: no `media/**`, no prompt content files, no
  `config/api_keys*`, no prompt-constant changes.
- `config/settings.py`: only the `APP_VERSION` line differs (same line length
  pattern as prior bump); the rest of the file is byte-identical to base.
- Settings added: only the three declared auction keys
  `shop.auction.enabled` / `shop.auction.factor_millis` /
  `shop.auction.products` (default ON per PET_PROJECT). Registry pin 700 → 703,
  delta 299 → 302; the two stale pin tests were updated in `edf1f2336`.
- Prompt file-count pin 366 → 368 (`services/shop_claims.py`,
  `services/shop_auction.py` added, no prompt constants);
  `docs/prompt-versioning-contract.md` and `test_evol018_prompt_audit.py`
  updated consistently and pass.
- v58 tables (`shop_panel_drafts`, `shop_votes`, `action_grants`,
  `action_directives`, `image_credit_lots`, `shop_avatar_sessions`,
  `shop_orders`) remain present after the v59 upgrade.
- No new quota/truncation/instruction cap; auction price is multiplicative and
  never below the catalog tariff; no test-flag bypass in money/security paths.

## 9. Known non-blocking items

1. The 15 base-identical failures listed in §6 (pre-existing; not caused here).
2. Inherited whitespace nit in the approved B evidence file
   (`review-r1.md` trailing blank line at EOF); no code impact.
3. Test teardown prints `closed N leaked aiosqlite connection(s)` warnings; the
   same harness noise exists on base; all tests pass.
4. `_send_private` now returns the sent `Message` (panel r5) while
   `_handle_mine` still tests truthiness — safe (`Message` truthy, `None`
   falsy); approved r5 behaviour, not a defect.
5. Replacement reconciliation of a panel-cancelled new order is eventual by B's
   design (`REPLACEMENT_STALE_SECONDS` window); the status mapping restores the
   old claim and never queues an old refund.
6. Historical `2.58.298` mentions remain in code comments and evidence docs
   (not version pins), consistent with prior releases.

## 10. Freeze

Corrected final candidate `edf1f2336c74e3eb24ae2d283af8c9953e50df8e`
(tree `5f486df8dfe9cc48a33487168412328e67897402`) plus this evidence commit.
Product code is unchanged from the reviewed `fd0e8465a`; the delta is two test
files only. **No push, no deploy. STOP for bounded re-review.**
