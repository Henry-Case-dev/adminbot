# Release 2.58.302 — independent release review

**Date:** 2026-12-03
**Reviewer:** independent Reviewer (DeepSeek V4.1 Flash 1017); read-only
product, no product/test edits, no push/deploy/SSH/Stars.
**Prior approval:** calendar R2 `plans/features/epic-living-personality/evidence/review-calendar-r2.md`
(`90d1ede53`) — APPROVED_FOR_RELEASE_PREPARATION.

## Identity (verified)

| Role | Value |
|---|---|
| HEAD / candidate | `eb9355c5d19bd7febb6f4bc5b797d2ea08e4a1d4`, tree `c07748272a60a77c94d5ca8d19f0e5ff0eaa5017` (docs evidence on top) |
| Product freeze | `a1d2f2bf7301c8559dcedac258c36feab75204ce`, tree `ccb9b236903ad8117e9deecc98db237fb39a39b7` |
| Base / production 2.58.301, v59 | `cc4ede79bda601082e98e80ff687645bd0ba18b6`, tree `2deb6db3776cc6e4724254af94112b89123c76e4` |
| Merge | `02150baa2a9ca387d8e8d7f3d874b9b711fe9168`, parents `cc4ede79` + `93260bf6e`, tree `e77f2ad77f9bac8fc5444505c65f2d169db19962` |
| Slice base | `55e67d1221a2dc86beb1d0e64d0569d496b5671e` |
| HEAD vs product | `a1d2f2bf7..HEAD` = only `plans/reports/release-2.58.302-assembly.md` |
| Worktree | clean; base and RED checkouts removed; no product/test edits by this review |

`cc4ede79` and `02150baa2` are ancestors of HEAD; the reviewed merge has
exactly the two parents stated. Product freeze and docs/evidence HEAD are
correctly separated.

## Verdict: **APPROVED_FOR_RELEASE_PREPARATION**

No blocking product defect or regression in the release delta. The calendar
slice is merged byte-for-byte; agentic/claims/panel behaviour is preserved;
version, pins, registry, schema and media are correct; all test counts match
and all 22 unique failures are base-identical. Deployment/rollback proof
remains a DevOps step; see the rollback condition in §7.

## 1. Merge integrity (independently checked)

`git diff --name-only 55e67d12..93260bf6e` is exactly **10 files**:
`docs/prompt-versioning-contract.md`, `services/managed_directives.py`,
`services/prompt_registry.py`, `services/schedule_calendar.py`,
`services/shop_task_effect.py`, `services/shop_task_plan.py`,
`tests/test_evol018_prompt_audit.py`, `tests/test_schedule_calendar.py`, and
the two calendar evidence files.

- `cc4ede79..02150baa2` is the **same 10 files**, no additions/deletions
  outside them. For every one of the 10, the merge blob hash equals the
  `93260bf6e` slice blob (`slice-blobs-identical=True`).
- Mainline delta `55e67d12..cc4ede79` (22 files) and the 10 slice files have
  **zero overlap**. No side-file was resolved by rewriting the other side.
- Final product vs merge adds only the 5 version files, 2 pin files and the
  new schedule regression test (8 files); no unrelated product files.
- Agentic/claims/panel are byte-identical to base:
  `services/shop_catalog.py`, `shop_claims.py`, `shop_orders.py`,
  `shop_execution.py`, `shop_store.py`, `shop_service.py`, `shop_context.py`,
  `shop_panel.py`, `handlers/shop_panel.py`, `bot.py`; likewise
  `tests/test_shop_agentic_execution.py` and `test_shop_task_delivery_state.py`
  do not appear in the diff. No silent drops.

## 2. Re-derived guarantees on the merged tree

### Agentic final-delivery / declared-tool gate
- Focused agentic tests pass:
  `test_loop_cannot_call_a_tool_the_plan_did_not_declare`,
  `test_loop_cancel_during_final_generation_sends_nothing`,
  `test_loop_emergency_stop_during_final_generation_sends_nothing`,
  `test_loop_clean_final_delivery_after_gate_sends_once` (4/4).
- Code inspection: `_GatedLoopRouter.dispatch` rejects an undeclared tool
  before `_check_live`/DB/authority (`managed_directives.py:2856-2862`);
  `assert_live()` re-reads directive state/generation/revision, deadline,
  emergency stop, managed-action gate and grant generation
  (`:2808-2854`), and is called immediately before the final sender
  (`:3187-3196`). Cancel/stop during `generate_chat` therefore cannot publish.
- Full `test_shop_agentic_execution.py` = **30 passed**.

### Frozen plan / claims
- `services/shop_catalog.py` and `services/shop_claims.py` are byte-identical
  to base; no claim path was reimplemented or re-written by the merge.
- The calendar compiler still emits no claims; this remains the documented
  pre-existing limitation, not a merge regression.

### Calendar grace and control
- `tests/test_schedule_calendar.py` = **28 passed**.
- Specifically passing: daily 09:00 `skip` at 23:00 -> `misfire_skipped`,
  0 steps, audit `scheduled_at=DAY1`, `lateness_seconds=50400`,
  `beyond_grace=true`, `missed_count=1`, next due next day 09:00;
  +3600 s normal run and +3601 s skip; 2h interval +1800 s normal run,
  +3601 s skip; stop/emergency before misfire; paused `next_due` unchanged.
- **SCHED-R2-01 RED/GREEN:** the new
  `test_emergency_stop_wins_on_a_multi_day_missed_skip` was copied into a
  temporary detached `72d5752e8` checkout and **failed** there (old ordering
  gave active/misfire_skipped); on the release tree it **passes**. The test
  uses a multi-day missed slot, so it is a genuine regression test, unlike the
  earlier same-day control test.

## 3. Version, pins, registry, schema, media

- `APP_VERSION = "2.58.302"`; exact version delta = **5 files / 9
  occurrences**: `config/settings.py` 1, `plans/docs/param-registry-round1025.meta.md`
  1, `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py`
  3, `tools/ui_mod_acl_m4b3_status_e2e.py` 1.
  `py -3 -m tests.version_contract` rc 0.
- `FACTORY_SET_SHA256_12 = "7a7ba6baf76c"`; actual
  `factory_set_fingerprint()` on this tree = `7a7ba6baf76c`.
  `shop.task_plan` seal = `("shop-task-plan-03", "8be71c171763")`; both pin
  tests that hold the fingerprint pass with provenance comments; no assertion
  weakened.
- Registry: **703 / 123 / 121 / 23** (REGISTRY / GROUPS / `_TAB_BY_GROUP` /
  TAB_RULES), unchanged. `services/param_catalog.py` byte-identical to base.
- `services/database.py` byte-identical to base; `_SCHEMA_VERSION_SHOP_CLAIMS = 59`;
  no migration/DDL/ALTER; calendar uses existing `trigger_json`.
- `services/shop_claims.py`, `shop_store.py`, `shop_execution.py`,
  `shop_orders.py`, `shop_panel.py`, `handlers/shop_panel.py` byte-identical.
- `git diff cc4ede79..HEAD -- media/` is empty; no media delta.
- Prompt audit remains 369 files / 84 candidates / 82 closed / 2 allowlist /
  0 outside; comments/pins were corrected, assertions unchanged.

## 4. Test evidence (independently reproduced)

| Set | Candidate | Base `cc4ede79` |
|---|---|---|
| `tests/test_schedule_calendar.py` | **28 passed** | file absent (new) |
| `tests/test_managed_directives.py` | **41 passed** | 41 passed |
| `tests/test_shop_agentic_execution.py` | **30 passed** | 30 passed |
| `tests/test_shop_personality_task_effects.py` | **49 passed** | 49 passed |
| focused: agentic + personality_task + task_delivery_state + managed + soul1_core_composer_integration | **148 passed** | not required |
| shop set: 27 `test_shop_*.py` + managed | **695 passed, 4 failed** | **695 passed, 4 failed** |
| prompt set (14 files, §7.1) | **278 passed, 1 skipped, 7 failed** | same |
| pin/version set (15 files, §7.2) | **219 passed, 12 failed** | same |
| `tests.version_contract` | rc 0 | rc 0 |

Base was a fresh detached `cc4ede79` worktree (HEAD/tree verified, clean,
removed after runs). The **22 unique failure IDs** are identical on candidate
and base:

1 `test_shop_moderation_grant_union_with_real_action_grants`;
2-4 `test_union_real_grants_issue_consume_and_execute` /
`test_union_emergency_stop_blocks_effect_and_refunds` /
`test_union_revoked_grant_blocks_effect_and_refunds`;
5 `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`;
6 `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`;
7-8 `test_soul1_composer_parity_off` (writer dump, off-path);
9-11 `test_evol016_prompt_journal_v39` (3 migration tests);
12 `test_mca19_block_f_round1043::test_js_mirrors_mod_vision`;
13-14 `test_cfg03_param_audit` (2 consumer tests);
15-17 `test_frontend_tab_mapping` (3 JS mirrors);
18 `test_ia_inventory_round1025::test_no_orphan_tabs`;
19-20 `test_epic33_router_isolation` (2);
21-22 `test_model_routing_registry_coverage` (2).

No new failure, flake or hang. Static checks: `py -3 -m compileall -q
services handlers tests tools config` rc 0; `node --check web/app.js` rc 0;
`py -3 -m tests.routes_contract --check` rc 0 (routes + shop routes);
`py -3 -m tests.version_contract` rc 0; `git diff --check cc4ede79..HEAD`
rc 0.

## 5. Honest gaps (accurately stated by Builder)

- C2 pre-purchase panel estimate line is still not rendered; `estimate`
  exists only in the task preview payload.
- `ProductKey.TASK.max_duration_seconds = 90*86400` and `shop_panel`
  `90*86400` guards remain.
- Unbounded calendar/interval (`until I cancel`) remains refused by `_bounded`.
- Live Telegram E2E, production effective-state and real rate limits are
  unverified; no UI change, so Playwright/Browser Use is not applicable.
- The calendar compiler emits no claims (pre-existing; `shop_claims` byte-identical).
- Calendar R2 review commit is not merged; the approved product `93260bf6e`
  and its evidence are in the tree.

## 6. Release readiness / DevOps proof

Deploy the **product freeze `a1d2f2bf7`** (tree `ccb9b236`), not the docs HEAD
`eb9355c5d`. DevOps must prove on the actual host:

- deployed commit/tree equals `a1d2f2bf7` / `ccb9b236`; `APP_VERSION` is
  `2.58.302` through `/healthz`/status; service healthy (HTTP 200).
- `PRAGMA user_version` remains **59**; no migration/DDL/ALTER ran; no media
  delta; backup/disk audit/cleanup completed.
- startup/scheduler init succeeds; no import/attribute errors from the new
  `schedule_calendar` module; existing agentic/claims/panel paths still work.
- the four calendar grace/control behaviours and the multi-day missed-skip
  stop test are covered by deployed code identity (no live Telegram required
  for this decision/math slice); real live E2E remains separately pending.
- no new hard failure in logs; kill/restart does not double-run a slot.

## 7. Rollback to `cc4ede79` — schema-safe, not behaviour-neutral

Code-only rollback is mechanically safe: `services/database.py` is unchanged,
schema stays 59, and no migration exists. However, active calendar directives
created under 2.58.302 remain in the existing `trigger_json`. The old code
does not know `kind=calendar` but treats the row as a generic directive:
a probe with a calendar row created by the release and run under `cc4ede79`
returned `completed`, `steps_run=1`, executor called once. It does not loop,
but it can perform one unexpected step/delivery at the stored next-due after a
rollback. **Before rollback, DevOps must stop/cancel active calendar
directives (or prove none are due) and/or pause the scheduler; then verify no
calendar effects after rollback.** This is a release/rollback runbook
condition, not a defect in the new product code.

## 8. Findings

**Blocking findings: none.**

**Non-blocking findings / conditions:**
- **REL-302-01:** rollback is schema-safe but not behaviour-neutral for
  existing calendar directives; add the stop/cancel-or-prove-none precondition
  to the rollback runbook (§7).
- **REL-302-02:** `focused 148` is reproduced only with
  `test_soul1_core_composer_integration.py` (9 tests), not the separate
  `test_soul1_composer_layers.py`; record the exact set in the release report
  to keep future counts unambiguous.
- The honest gaps in §5 remain open; they are not claimed as delivered here.

**Verdict: APPROVED_FOR_RELEASE_PREPARATION** — the release delta is the
approved calendar slice merged without loss, all re-derived guarantees hold,
counts are exact, and the only remaining work is the authorized DevOps
deploy/effective-state/rollback proof, including the calendar rollback
precondition above.
