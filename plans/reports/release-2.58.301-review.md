# Release 2.58.301 — независимое release review

**Verdict: APPROVED_FOR_RELEASE_PREPARATION**
**Дата:** 2026-12-03
**Ревьюер:** независимый Reviewer (read-only product; этот файл — единственная запись)
**HEAD:** `88b7c693009d0ff910cee0d784cb630b8fae75b1` (tree `0351c782110283ae3cb3f34356c899d87759414c`)
**Product:** `40abe81a02bec0125499ca83a01c7360be715500` (tree `2f2070f4f339d8d01fdb29a04063ffa119f61000`)
**Merge:** `731f690cf0c7363cc1ec99b11dd05b0ba8a31094` (tree `423f674674c0010ac0ad91ac4db0eb7ad33e814a`)
**Parents:** `717ca6e02f1ab2b856b4143e48b19095c7151e7c` (production 2.58.300, schema v59) + `55e67d1221a2dc86beb1d0e64d0569d496b5671e` (agentic slice)
**Merge base:** `a03c7de9e89d46a9af16201778f66ed1a1f6d5aa`

No product edits, no push, no deploy, no SSH, no real Stars. Worktree clean after review.

---

## 1. Identity and merge integrity (hard check)

```
HEAD 88b7c6930 -> tree 0351c782..., parent 40abe81a0
product 40abe81a0 -> tree 2f2070f4..., parent 731f690cf
merge 731f690cf -> tree 423f6746..., parents 717ca6e02 + 55e67d122
717ca6e02 is ancestor of 731f690cf: yes
55e67d122 is ancestor of 731f690cf: yes
git diff --name-only 40abe81a0..88b7c6930 -> only plans/reports/release-2.58.301-assembly.md
```

**The merge is the union, not a resolution that rewrote either side:**

- `git diff --stat 717ca6e02..731f690cf` = exactly the agentic slice, **17 files**, +3099/−77, including `services/managed_directives.py`, `shop_task_effect.py`, `shop_task_plan.py`, `shop_personality_effect.py`, `shop_personality_session.py`, `direct_chat_service.py`, `prompt_composer.py`, `prompt_registry.py`, `bot.py`, tests/evidence.
- `git diff --stat 55e67d122..731f690cf` = exactly the 2.58.300 delta, **20 files**, including `handlers/shop_panel.py`, `services/shop_panel.py`, `shop_orders.py`, `shop_store.py`, `shop_claims.py`, `config/settings.py`, panel tests/evidence/tools.
- Per-file content check: for every file in `717ca6e02..731f690cf`, the merge blob equals `55e67d122:<file>`; for every file in `55e67d122..731f690cf`, the merge blob equals `717ca6e02:<file>`. **All side files are byte-identical to their parent; no silent drop on either side.**
- Candidate above product is exactly one docs file (`release-2.58.301-assembly.md`, +231). Product above merge is exactly the version bump: 5 files / 9 occurrences.

---

## 2. Re-derived guarantees on the merged tree (real stores)

- **Declared-tool gate:** `_GatedLoopRouter.dispatch` rejects an undeclared tool before `_check_live`/DB/authority. `test_loop_cannot_call_a_tool_the_plan_did_not_declare` passes: `router.calls == []`, `sender.sent == []`, directive `failed` with `loop_tool_forbidden`.
- **Pre-final-send `assert_live()`:** `_execute_loop` calls `proxy.assert_live()` before `sender`; `_check_live` covers expiry, `db`, `state/generation/revision`, current expiry, `is_stopped`, `managed_action_gate`, `check_generation`. Selected tests pass. Independent real-store probe on this merged tree: cancel inside `generate_chat` → `sender.sent == []`, directive `cancelled` with reason; emergency stop inside `generate_chat` → `sender.sent == []`, directive `failed`/`loop_delivery_blocked`, stop table still effective; clean run → exactly one send. A second `run_due` sends nothing in all three cases.
- **Honest terminal states:** cancel/stop do not retry delivery; the step/order settlement sees the durable failure/cancel; clean loop is `completed` once.
- **`$ref`:** 30-test agentic suite covers unknown/forward/never-produced rejection, event ids, tool receipt message id, chat mismatch and durable prior results.
- **Delivery facts:** `complete_step` persists `_delivery_confirmed` only when every occurrence step is `done`; `_outcome_unknown` on unknown; `test_shop_task_delivery_state` in the 148 focused suite passes.
- **Grant gate:** loop and final delivery use existing `managed_action_gate`/`check_generation`; no new authority/limit.
- **Participant overlay:** `test_participant_behavior_core_reaches_real_l2_for_that_speaker` passes; other speaker does not inherit.
- **Terminated sweep:** cancelled participant overlay cleared; expired-term rows skipped.
- **At/interval/event:** `test_task_periodic_and_event_triggers_execute` and ten-step generic sequence pass.
- **No new instruction quota:** agentic delta has no token/message/instruction/step quota; only existing bounded maintenance `limit=budget`.

---

## 3. Preserved 2.58.300 behaviour

The 2.58.300 side is byte-identical to production for every file it touched; the merge did not rewrite it. Real-store tests pass:

- `test_shop_dynamic_panel.py` + `test_shop_panel.py` = **59 passed** (14 + 45).
- Claim/replacement/panel subset (`claims_conflict`, `auction`, `panel`, `panel_lifecycle_58`) = **96 passed**, 0 failed.
- Named behaviours: replaced order is terminal immediately and after term; refund label wins over delivered-effect; free preview has no Telegram-payment copy; paid preview keeps real price; character header uses `bot.me()` with fallback; canonical close releases the v59 claim exactly once (state `released`, revision +1, repeat close no double release, no refund side effect).
- `services/shop_orders.py`, `services/shop_claims.py`, `services/shop_store.py` are byte-identical to base; claim release logic is the reviewed 2.58.300 code, not a reimplementation.

---

## 4. Version, registry, pins, schema

- `APP_VERSION = "2.58.301"`; exact version delta is **5 files / 9 occurrences**: `config/settings.py` 1, `plans/docs/param-registry-round1025.meta.md` 1, `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3, `tools/ui_mod_acl_m4b3_status_e2e.py` 1. `tests/version_contract.py` passes; no assertion was weakened. Residual `2.58.300` strings are historical reports/evidence only.
- `FACTORY_SET_SHA256_12 = "85b74669f5ab"`; `factory_set_fingerprint()` on this tree is exactly `85b74669f5ab`. Seals: `shop.task_plan = ("shop-task-plan-02", "759580ba1a86")`, `shop.natural_purchase.intent = ("shop-natural-purchase-intent-01", "73485d58f344")`; unchanged. Prompt blocks 117; registry `703 / 123 / 121 / 23` (703−411=302) unchanged.
- `services/database.py`, `services/shop_execution.py`, `services/param_catalog.py`, `services/shop_claims.py`, `services/shop_store.py`, `services/shop_orders.py` are **byte-identical to base**; `_SCHEMA_VERSION_SHOP_CLAIMS = 59`; no migration/DDL/ALTER; no `media/**` delta.

---

## 5. Counts and base identity

| Set | 2.58.301 candidate | Detached base `717ca6e02` |
|---|---|---|
| `test_shop_agentic_execution.py` | **30 passed** | n/a (new file) |
| `test_shop_personality_task_effects.py` | **49 passed** | — |
| `test_soul1_core_composer_integration.py` | **9 passed** | — |
| focused (agentic + personality_task + task_delivery_state + managed_directives + soul1_composer) | **148 passed** | — |
| shop set (27 `test_shop_*.py` + `test_managed_directives.py`) | **695 passed, 4 failed** | **664 passed, 4 failed** |
| claim/replacement/panel (`claims_conflict` + `auction` + `panel` + `panel_lifecycle_58`) | **96 passed** | — |
| 2.58.300 panel (`dynamic_panel` + `panel`) | **59 passed** | — |
| prompt set (12 files) | **189 passed, 4 failed** | **188 passed, 4 failed** |
| version/pin/registry/contract set | **348 passed, 13 failed** | **348 passed, 13 failed** |

The 13-failure pin set is reproducible with the eight failure-bearing files plus twelve registry/pin files (the assembly calls it “22 files”; the exact 22-file list is not written, and the documented 2.58.299 22-file list instead yields 367/11 — bookkeeping mismatch only, see §7). The counts 348/13 and the failure IDs match base exactly.

**All 19 unique remaining failures are base-identical** (set equality, same node IDs, same suite counts):

1–4. `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`; `test_shop_union_grants::test_union_real_grants_issue_consume_and_execute`, `test_union_emergency_stop_blocks_effect_and_refunds`, `test_union_revoked_grant_blocks_effect_and_refunds`.
5–6. `test_soul1_composer_parity_off::test_p1_l2_writer_detailed_matches_recorded_dump`, `test_off_path_is_default_and_does_not_consult_composer`.
7–19. `test_mca19_block_f_round1043::test_js_mirrors_mod_vision`; `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`; `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`; two `test_model_routing_registry_coverage`; two `test_cfg03_param_audit`; `test_ia_inventory_round1025::test_no_orphan_tabs`; three `test_frontend_tab_mapping`; two `test_epic33_router_isolation`.

No candidate-only failure, hang or flake appeared. Base worktree was detached at `717ca6e02`, HEAD and clean status verified, and removed after the runs; no base checkout remains. Temporary probe was removed; worktree is clean.

Static: `compileall` rc 0; `node --check web/app.js` rc 0; `tests.routes_contract --check` CHECK OK for both fixtures; `tests.version_contract` rc 0; `git diff --check 717ca6e02..HEAD` rc 0; worktree diff check rc 0.

---

## 6. Blocking / non-blocking

**Blocking: none.**

**Non-blocking:**
1. **R301-N1 — pin-set label.** The assembly calls the final set “22 files”; the exact list is not written, and the documented 2.58.299 22-file set gives 367/11, not 348/13. I reproduced 348/13 with an explicit 20-file selection and the same 13 IDs; underlying failure set is base-identical. Bookkeeping only, not a product defect.
2. **R301-N2 — pre-existing frozen-plan limitation.** `shop_catalog.build_quote` freezes `terms["plan"]` only when `static_claims` is non-empty; this compiler emits no claims, so claim-less agentic tasks still compile in `TaskEffect` after payment. The frozen path is intact for claim-bearing external plans; assembly states this honestly. Release must not claim pre-payment plan freeze for the current compiler.
3. **R301-N3 — overlay-clear timeout.** `TaskEffect.cancel` awaits chat-params `clear`/`clear_for_user`; exceptions are caught (cancel result is not blocked), but a hung PG call can delay the return. Pre-existing from R2/2.58.299, not introduced by this merge; acceptable for this release with the existing maintenance/expiry backstop.
4. **R301-N4 — pre-existing whitespace** in two historical report files on the `a03` range; `717ca6e02..HEAD` is clean. No slice impact.

---

## 7. Honest limitations and release obligations

Evidence limitations are accurately stated: no live Telegram E2E, no deploy/effective-state, no live two-actor auction/claim takeover, no compiler-emitted claim plan. The claim-bearing external-plan path exists via `shop_claims.claims_from_plan`, but is not exercised by this compiler and is not claimed as proven.

**DevOps must prove on the code-only deploy:**
- deployed commit/tree equals the approved product `40abe81a` (docs HEAD `88b7c693` may be the evidence tip; deploy the product commit), `APP_VERSION = 2.58.301` visible via `/healthz`/status;
- `PRAGMA user_version` stays **59**, no migration/DDL runs, `services/database.py` unchanged, backup policy/keep=2/disk audit-cleanup completed;
- one `systemctl restart admin_bot`, health 200, no unexpected ERROR/R17, shop panel and agentic directive scheduler initialized, effective auction/claim/panel flags observed;
- free preview/header and the existing shop surfaces render; no live claim/refund regression; no test task with real Stars.

**Rollback is required** if: deployed version ≠ 2.58.301; schema changes from 59 or a migration is attempted; health fails or unexpected errors/crash loops appear; a shop/panel/claim regression is observed (double release, refund mismatch, live state wrong); or the agentic scheduler creates duplicate/unauthorized effects. Roll back code to 2.58.300 (`717ca6e02` line); schema 59 remains valid.

---

## 8. Verdict

**APPROVED_FOR_RELEASE_PREPARATION.** The hard merge check proves the candidate is exactly the agentic slice merged onto 2.58.300, with every side file byte-identical to its parent; no silent drop. The reviewed agentic guarantees and the 2.58.300 panel/claim/header/copy behaviours re-derive on the merged tree with real stores. Version bump is exactly 5/9, FACTORY_SET and seals match, registry and schema are unchanged, and all 19 unique failures are base-identical. Remaining items are release deployment/live proof and the stated non-blocking limitations.
