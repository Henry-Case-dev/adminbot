# Release 2.58.338 - combined corrective (shop status + result term + current state)

Date: 2026-12-09
Branch: `release/2.58.338-corrective`
Scope: assembly of three independently approved commits on top of the deployed
2.58.337 ref. No deploy, SSH, Telegram, Stars or push was performed; no DONE.

## Base / rollback

- Base and rollback: `d34ffa56c3077e9ddb35a00ffb0110f4ecc86b27`
  (tree `fbf85d347e6e7e7f965ba57cfd358238edf89eb2`; version `2.58.337`,
  currently deployed).
- Rollback is code-only: no schema change, no migration, no settings reset.
  `PRAGMA user_version` stays 63.

## Inputs (independently approved)

All three inputs have `d34ffa56` as parent; no rebase or squash was used.

| Input | Commit | Tree | Parent |
| --- | --- | --- | --- |
| Shop admin-free status (SHOP-INTERFACE-LIFECYCLE-01 rev50) | `2361d444d92b23fe3af77d3bdcddb74db410fc73` | `c1b9f6cfc11d0c7aa7f001457ac0ecf11a3e9f9a` | `d34ffa56` |
| Moderation result confirmed term | `c19e8106d054140dd35269fe928a7381a5ef9cfd` | `3654c7758c6a060ec5d853cd6b7101e9e57f6d90` | `d34ffa56` |
| Current-state derivation in simple_tools | `3f73ffcd1f6cf9103f00f9cb875f5eb3036d25ac` | `19f7d621ef64f8144e3feedd198962e1e7ceeb11` | `d34ffa56` |

## Merge commits (real ancestry)

- `2361d444d` was integrated by `--ff-only`; the branch reached it exactly
  (no synthetic commit).
- `ad07eb224ab0848a83bdd74f19a6a891962a3b34` - real `--no-ff` merge of
  `c19e8106d` into `2361d444d`.
  - parents: `2361d444d92b23fe3af77d3bdcddb74db410fc73` +
    `c19e8106d054140dd35269fe928a7381a5ef9cfd`
  - tree: `a7408c9edb06d8590280ecc4ac5b4ae85814990a`
  - clean `ort` merge, no conflicts.
- `ac58873cccdb52229952d8f5bc3c15d578cdb7ca` - real `--no-ff` merge of
  `3f73ffcd1` into `ad07eb224`.
  - parents: `ad07eb224ab0848a83bdd74f19a6a891962a3b34` +
    `3f73ffcd1f6cf9103f00f9cb875f5eb3036d25ac`
  - tree: `f5bc92bdfb8bbe88f56b003542f370d99fb8dc23`
  - clean `ort` merge, no conflicts.
- All three approved tips are reachable from the candidate; `d34ffa56` is an
  ancestor (fast-forward path preserved, no force, no reset).

## Candidate

- Code/version candidate: `5643c38ed4dd15cb409ef6232d923cbda2915fe4`
  (tree `faa544989e64eef00bfd2a7c7a2336d0c792019d`), parent `ac58873cc`.
  - release pins: `config/settings.py` `APP_VERSION = "2.58.338"`, plus the
    live/docstring pins in
    `tests/test_moderation_interaction_live_220.py`,
    `tests/test_q07_field_stats.py` (2),
    `tools/ui_mod_acl_m4b2_status_e2e.py` (3),
    `tools/ui_mod_acl_m4b3_status_e2e.py` (1) - 5 files / 8 occurrences.
  - no other production file was touched by the pin step.
- This report is committed immediately after the candidate; that commit adds
  only this file and is the release ref to deploy after approval. Its exact
  identity is recorded by the deployment manifest.
- Delta vs `d34ffa56`: **18 files, +479 / -18** (3 services, 3 tests changed,
  1 test added, 6 evidence files added, 5 pin files).
- No DDL, migration, settings, flag, prompt-Core, media, schema or endpoint
  change. Prompt audit tree stays 391 files; canonical tool count stays 20.

## Version / audit pins

- `APP_VERSION = "2.58.338"` (history summarized in the same comment line;
  prior releases retained verbatim after `Prior: 2.58.337`).
- No new module or structural file, so `docs/prompt-versioning-contract.md`
  and `tests/test_evol018_prompt_audit.py` keep the measured 391-file audit
  pin unchanged (`12 passed`).
- `tests/version_contract.py` meta pin still names the historical
  `2.58.328` snapshot; that is a known base condition (see below), not changed
  by this release.

## Combined seam verification

1. **Result message uses the confirmed term (c19e8106).**
   `ShopVoteLifecycle._result_facts` now builds `goal` from the
   execution-confirmed action, target and term; an applied effect prefers
   `effect_term_seconds`/`effect_until` (real execution facts), and the raw
   `proposal_text` is kept only as `original_request` (historical material).
   The Writer fact block states the confirmed term; the deterministic fallback
   does the same. Real lifecycle regressions cover request 2 h/3 h vs
   confirmed 1 h and applied manual 6 h vs request 2 h, including fallback
   parity (`tests/test_shop_vote_result_delivery.py`, `111 passed` in the
   changed-test set).
   - The pre-existing `extended` ("Продление") render line is unchanged; the
     current `build_policy_document` effect carries no
     `projected_total_seconds`/`existing_remaining_seconds`, so the changed
     `final_term` order cannot introduce a new user-visible contradiction from
     current intake data (the line renders only for legacy/frozen documents
     that actually carry those fields).

2. **Admin-free shop authorization is a lifecycle state (2361d444).**
   `services/shop_panel.py::status_text` returns `"Бесплатный запуск"` for
   `AUTHORIZED_UNPAID` regardless of identity (no owner role label, no applied
   state claim). Real price stays separate through `order_price_text`
   (`Бесплатно`), so `purchases_text` / `order_card_view` never contain the
   role label. Queued/executing/completed/cancelled/failed wording is
   unchanged. Real `OrderService` + panel view regressions in
   `tests/test_shop_admin_free_status_rev50.py` and `tests/test_shop_panel.py`.

3. **Planned `current_state` is actually executed (3f73ffcd).**
   `derive_simple_steps` gained the missing `current_state` branch: it reuses
   the existing read-only `get_current_state` tool through the same
   router/authorization path, `scope="all"`, and the L1 plan's semantic
   `target_user_id` as `user_id` when established. No new tool, store, router
   or phrase logic. When the tool is not announced, the plan records a typed
   `tool_absent` limitation instead of silently dropping the capability.
   Dispatched-step coverage in `tests/test_current_state_awareness_01.py`
   (real `run_simple_tools` + router dispatch) plus the image-edit derivation
   contract (`12 passed`) and the tool/schema group.

No cross-input interaction was found: the three changes touch disjoint
functions (`_result_facts`/result prompt, `status_text`, `derive_simple_steps`)
and no shared state, schema or router contract.

## Tests (candidate tree)

| Check | Result |
| --- | --- |
| `tests/test_shop_vote_result_delivery.py`, `test_shop_panel.py`, `test_shop_admin_free_status_rev50.py`, `test_current_state_awareness_01.py` | **111 passed** |
| Full assembled shop suite `tests/test_shop*.py` | **1493 passed** (171.42 s) |
| `test_direct_execution_image_edit_derivation.py` | **12 passed** |
| L1/tool group (`test_moderation_interaction_live_220`, `test_q07_field_stats`, `test_tool_schemas`, `test_action_runtime_e2e`, `test_agentic_ai_round1020`, `test_mca11_tool_result_round1028`, `test_current_state_awareness_01`, `test_direct_l1_l1d_contract`, `test_tool_router`) | **224 passed / 2 failed** (both base-identical) |
| Version-contract group (`test_decision_making_round1026`, `test_image_context_memory_round1026`, `test_mca17c_invariants_round1047`, `test_release_manifest`) | **201 passed / 6 failed** (all base-identical) |
| `tests/test_evol018_prompt_audit.py` | **12 passed** (391-file pin) |
| `python -m tests.routes_contract --check` | **OK** (`routes.py` + `shop.py` fixtures) |
| `py_compile` of 12 changed Python files | **OK** |
| `node --check web/app.js` | **OK** |
| `git diff --check` | **OK** |

### Baseline-identical failures (reproduced on `d34ffa56`)

- `tests/test_direct_l1_l1d_contract.py::test_canon_schema_has_delivery_fields`
- `tests/test_direct_l1_l1d_contract.py::test_migration_ladder_leads_prod_109_to_new_canon`
- `tests/test_decision_making_round1026.py::TestBounds::test_counts_sanctioned`
- `tests/test_decision_making_round1026.py::TestBounds::test_version_unchanged`
- `tests/test_image_context_memory_round1026.py::TestFlagsAndCanon::test_kill_switch_env_only_not_in_catalog`
- `tests/test_image_context_memory_round1026.py::TestFlagsAndCanon::test_catalog_counts_unchanged`
- `tests/test_mca17c_invariants_round1047.py::test_no_ddl_catalog_ks_tools_delta`
- `tests/test_mca17c_invariants_round1047.py::test_app_version_not_bumped`

Baseline run in the clean `d34ffa56` worktree:
`test_direct_l1_l1d_contract.py` **2 failed / 13 passed** and the
version-contract group **6 failed / 201 passed** - exactly the same node IDs.
They are the already-known stale canon/meta pins (L1 `SC17` vs the deployed
`SC18`/`SC19` relation; `plans/docs/param-registry-round1025.meta.md` is the
historical `2.58.328` F8 snapshot), not regressions of this candidate.

## Preserved earlier live evidence (unchanged, not re-run)

The deployed `d34ffa56` live evidence stays valid and is not replaced. It is
retained on the owner machine (master checkout `C:\Code\Python\adminbot`,
not part of this branch's history), together with the tracked combined release
report `plans/reports/release-2.58.337-combined-2026-12-09.md`:

- `plans/reports/acceptance-2.58.337-shop-2026-12-09.md` - real chat: manual
  `6 ч` tier accepted after the warning, preview/cancel before the window,
  fresh `30 s` timeout measured at **29.49 s**, one poll, cancel preserved.
- `plans/reports/acceptance-2.58.336-native-pin-2026-12-09.md` - native pin.
- `plans/reports/acceptance-2.58.336-cancel-preservation-2026-12-09.md`.

## Not performed / still required after delivery

- No deploy, SSH, Telegram, Stars or push; no DONE.
- Mandatory new live acceptance after delivery remains **pending and not
  claimed here**: result message on a real vote, current-state answer through
  the Direct path, and the private-DM order card (separate price/status).

## Rollback

```bash
# on the VPS after approval, CLEAN STOP / quiesce writers first
git checkout release/2.58.337-combined      # d34ffa56
systemctl restart admin_bot
```

No schema downgrade and no data reset; `user_version`/schema 63 unchanged.
