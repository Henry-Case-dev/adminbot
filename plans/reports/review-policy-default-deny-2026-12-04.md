# Independent review — POLICY-DEFAULT-DENY (owner directive 2026-12-04 §10)

| Item | Value |
|---|---|
| Verdict | **NEEDS_FIXES** |
| Candidate | `1f8d71fd887104c24ba8c395af7b0f4ddcb9b871` |
| Base | `f892c0358` (2.58.305) |
| Branch | `fix/policy-default-deny-2026-12-04` |
| Worktree | `.../worktrees/c742e4de9e92c489/policy-default-deny-2026-12-04-62cd05c4ecf1-741bc7ec` (read; experiments in temp) |
| Scope reviewed | `services/action_policy.py`, `services/action_runtime.py`, `services/capability_registry.py`, `services/managed_directives.py`, the 5 changed tests, real callers |

## Blocking finding

### F1 — Paid TASK directives that contain a `behavior` step are now rejected (functional regression)

**Expected:** a legitimately purchased TASK whose plan carries a `behavior` step keeps working under the paid grant. The TASK planner prompt explicitly offers `behavior` (`services/shop_task_plan.py:58-59, 83`), `shop_task_plan` validates it (`_behavior_has_bound`), and `shop_task_effect.py:361-367` passes the order grant `grant_id` into `create_directive`.

**Actual:** the production grant for a TASK order is built by `services/shop_grants.py::_capabilities_for` and contains only `managed_directive` + `shop_task_action` (the TASK product's `allowed_directives=(Directive.TASK_ACTION,)`). It never contains the new `managed_behavior`. `create_directive` now calls `_effect_grant_problem` and rejects the plan with `directive_effect_unauthorized`. Reproduced against a real DB:

```
caps=('managed_directive','shop_task_action')                 create_ok=False reason=directive_effect_unauthorized
caps=('managed_directive','shop_task_action','managed_behavior') create_ok=True  reason=
```

This is a regression: on the pre-candidate base the same grant shape created and executed `behavior` steps (the old `tests/test_shop_agentic_execution.py` `_issue(db)` did exactly that; the candidate had to add `managed_behavior` to those fixtures). Because the shop grant is issued *before* the typed plan exists, a paid order can move money and then fail at directive creation — the exact failure mode the `managed_directive` comment warns about.

**Impact:** paid TASK plans with a temporary personality/behavior step no longer execute. The PERSONALITY product is not affected because `shop_personality_effect.py:354-394` creates a `noop` directive and applies the overlay directly through `PersonalityEffect`; but its grant carries `shop_behavior`, not `managed_behavior`, so the same gap exists if that product ever uses a real `behavior` step.

**Fix direction:** make the grant path explicitly cover the behavior effect for products that authorize it — add `managed_behavior` in `shop_grants._capabilities_for` when the product allows a behavior effect (TASK, and PERSONALITY for parity), or map the protection onto the existing `shop_behavior` capability. Add an end-to-end test over the real `issue_for_order` → `create_directive` path that includes a `behavior` step. This is an integration gap, not a reason to drop `managed_behavior`.

## Per-scenario evidence

### 1. Every unknown path denies

| Scenario | Result |
|---|---|
| Tool with no capability mapping (`execute_arbitrary_code`) | `authorize_action` → `allowed=False`, `unknown_capability`, `deny` (probe) |
| Capability present in `TOOL_CAPABILITY` but absent from `CAPABILITY_METADATA` | `test_unclassified_mapped_capability_is_denied` passes |
| Metadata `auth_class=""` / unregistered class | `auth_class_of` returns `""`; `test_capability_with_unregistered_auth_class_is_denied` passes |
| Legacy `"default"` class | removed from `AUTH_CLASS_REQUIREMENT`; `test_capability_marked_default_is_not_known_ordinary` passes |
| Policy hook raising | `authorize_action` returns `allowed=False`, `policy_unavailable`, `deny` (probe). No dedicated test (gap, non-blocking; static proof is unambiguous) |
| Dispatch path | `ToolRouter.dispatch` → `_diagnostic_guard` → `action_grants.verify_dispatch` → `authorize_action` → handler; deny returns `ОШИБКА …` before the handler. All tool calls in `services/`/`bot.py` route through `router.dispatch` (no second executor) |

`PolicyDecision`/`ActionAuthorization` defaults were flipped to deny; `decide` returns deny before consulting any origin for an unknown classification.

### 2. Ordinary tools still work

All 19 tools in `ToolRouter.dispatch` classify as known (probe):

```
execute_web_search external_read | query_chat_memory memory_read | dig_into_lore memory_read
summarize_video external_read | download_media external_read | get_bot_health admin
get_recent_history memory_read | compile_lore_story memory_read | generate_image paid_media
transcribe_video external_read | fetch_article external_read | get_user_context memory_read
recognize_image external_read | fact_check external_read | edit_image paid_media
read_source_code external_read | inspect_runtime admin | search_social_sources external_read
prompt_readback admin (via existing diagnostic gate)
```

`prompt_readback` has no capability mapping; `classify_tool` intentionally bridges it to `diagnostic_policy.TOOL_CAPABILITIES`, whose gate already runs before the hook, so effective authorization is unchanged (admin class, `REQUIRE_EXISTING_GATE`). No ordinary tool became denied. `generate_image`/`edit_image` keep the pre-existing `paid_media`/`user_turn` behavior.

Test evidence: 287 passed in `test_action_runtime_*`, `test_action_grants`, `test_diagnostic_policy`, `test_direct_execution_image_edit_derivation`.

### 3. Laundering is blocked at execution, not only at creation

| Vector | Result |
|---|---|
| `behavior` inside an ordinary composite plan | create denied (`directive_effect_unauthorized`, test); execution `_behavior_grant_problem` returns `directive_effect_unauthorized` without the capability and `""` with it (probe) |
| `behavior` added by editing a directive | `update_directive` re-runs `_effect_grant_problem`; test passes |
| Legacy stored directive without the capability | executor calls `_behavior_grant_problem` before `_execute_behavior` (read + probe). No end-to-end test of a legacy row (gap) |
| Unknown tool step in a plan | create denied (`directive_tool_unclassified`, test); a hypothetical legacy row is denied by dispatch (`unknown_capability`) |
| Grant-class tool inside a composite plan | create denied (`directive_effect_unauthorized`, test with a monkeypatched moderation class); dispatch would also require the matching grant |
| Loop tool spawning tool steps | `is_safe_loop_tool` now requires a known class; `_execute_loop` rejects undeclared/unsafe tools; `_GatedLoopRouter.dispatch` re-checks the declared set; each inner call goes through `authorize_action` |

### 4. `managed_behavior` semantics

It is a real capability, not a string check: `CAPABILITY_METADATA["managed_behavior"]` has class `paid_directive`, and `issue_grant` enforces `auth_class_of(cap) == kind`, so it can be issued and is bound server-side by the existing grant store (`issue_grant` in the new test proves this). The shopper's paid personality change still works through its intended path (overlay apply), as above. The gap is the production grant composition for TASK (F1).

### 5. Tests

| Run | Result |
|---|---|
| `tests/test_policy_default_deny_2026_12_04.py` | 12 passed |
| New + `test_action_runtime_authorization` + `_contract` + `test_schedule_calendar` + `test_shop_agentic_execution` | 177 passed |
| `test_managed_directives` + `test_shop_personality_task_effects` + `test_shop_task_delivery_state` + `test_prod_agentic_delivery_258302` + `test_prod_exec_followup_2026_12_04` | 188 passed |
| Action-runtime / grants / diagnostic core | 287 passed |

Baseline RED: the new assertions test behaviour the baseline implements the opposite of (`decide` returned allow for unknown; `md.MANAGED_BEHAVIOR_CAPABILITY` did not exist), so they cannot pass on `f892c0358`. I could not re-run the baseline tree (temp export failed), but the diff of the changed tests was read: none was weakened. `test_action_runtime_authorization` is stricter (known class required, exact admin set including `prompt_readback`, gate-membership asserted); `test_action_runtime_contract` flips unknown from allow to deny; `test_schedule_calendar` replaces the non-existent test-only `fetch_rate` with a real known tool (the intended fail-closed change); `test_shop_agentic_execution` adds the required capability to behavior fixtures while keeping the semantic assertions.

Gaps: no test for the policy-hook-raise path; no execution-time test of a legacy behavior row; **no test of the real production TASK+behavior path** (this is why F1 escaped). A full `pytest tests` in this worktree shows ≥12 unrelated baseline failures (e.g. `FactsLLM.generate() got an unexpected keyword argument 'role'`, `DirectChatService` has no `llm`, log-coalescing, UI), none in the changed modules; it was not used as a pass gate, and the claimed exact `799/4` subset was not reproduced.

### 6. Owner rules

- No new lexical intent mechanism: classification is registry/table based (`capability_of` → `CAPABILITY_METADATA`), no keyword/regex intent.
- No new arbitrary limit: the behavior fence is a grant requirement; `PROTECTED_STEP_CAPABILITIES` and loop restrictions reuse existing capability classes.
- No production schema change: only Python metadata, no DDL.
- No silent behavioural loss: **F1 is a behavioural loss for paid TASK behavior.**

## Non-blocking observations

1. `_validate_steps` rejects *any* grant-class tool step, even when a same-class grant could explicitly carry that capability. No such tool exists today, so there is no present feature loss, but it is a conservative restriction to revisit when a `paid_directive`-class tool is added.
2. `ToolRouter.dispatch` still has `except Exception: decision = None` followed by proceed. It is currently unreachable because `authorize_action` catches everything internally, but it is a latent fail-open in the seam the fail-closed claim depends on; making that branch deny would harden it.
3. `managed_behavior` duplicates the semantic effect of the existing `shop_behavior` capability. Wiring the two layers (or documenting the mapping authoritatively) would prevent the F1 class of bug.
4. Hook-raise and legacy-execution fences lack dedicated tests; static proof is clear but the coverage is thin for claimed security behaviour.

## Verdict

**NEEDS_FIXES.** The fail-closed classification, unknown-path denial, ordinary-tool preservation, composite-plan gating and execution-time behavior fence are real and independently verified. The one blocking defect is the missing `managed_behavior` in the production TASK grant path, which turns a legitimate paid TASK containing a `behavior` step into a post-payment failure. Re-review should target that integration and its end-to-end test.

---

## r2 — re-review of the F1 fix (2026-12-04)

| Item | Value |
|---|---|
| Verdict | **APPROVED_FOR_RELEASE_PREPARATION** (with the in-flight-order release condition below) |
| Candidate | `5ecca899826c62ad204d0f6c024738f056f32600` |
| Fix commit | `6 files, +151/-3` (`capability_registry`, `managed_directives`, `shop_grants`, `tool_router`, 2 tests) |
| Prior F1 | closed: production TASK/PERSONALITY grants now carry `managed_behavior` |

### 1. Single canonical capability id — PASS

`services/capability_registry.py:982` defines `MANAGED_BEHAVIOR_CAPABILITY = "managed_behavior"`, exports it, and `CAPABILITY_METADATA` keys the entry with that constant (`auth_class=paid_directive`). `managed_directives.py` now sets `MANAGED_BEHAVIOR_CAPABILITY = _caps.MANAGED_BEHAVIOR_CAPABILITY` (an alias, not a second literal). Grep confirms `"managed_behavior"` appears as a literal only in `capability_registry.py` (plus test-local contract constants). No duplicated id.

### 2. Shop grant composition — PASS (relationship documented)

`shop_grants._capabilities_for` appends `caps.MANAGED_BEHAVIOR_CAPABILITY` for `PERSONALITY` and `TASK`. The comment states that `shop_behavior` remains the product-layer directive name for the same `paid_directive` class while `managed_behavior` is the single engine id used by `create_directive`. Real-path probe:

```
task          caps=('managed_directive','shop_task_action')                                   create=(False,'directive_effect_unauthorized')   # pre-fix
task          caps=('managed_behavior','managed_directive','shop_task_action')               create=(True,'')                                  # candidate
personality   caps=('managed_directive','shop_behavior','shop_core_override')                create=(False,'directive_effect_unauthorized')   # pre-fix
personality   caps=('managed_behavior','managed_directive','shop_behavior','shop_core_override') create=(True,'')                             # candidate
```

No double gate: the engine requires only `managed_behavior`; `shop_behavior` is product lineage, documented. The grant is intentionally issued before the typed plan exists, so it covers the behavior effect up front.

### 3. Protection not weakened — PASS

- `create_directive` still calls `_effect_grant_problem`; the new `test_task_grant_without_behavior_capability_is_denied` proves the old TASK shape (`managed_directive` + `shop_task_action`) still fails with `directive_effect_unauthorized`.
- `update_directive` still re-checks (existing `test_behavior_added_by_edit_is_denied` passes).
- Executor fence still runs before `_execute_behavior`; the new `test_legacy_behavior_directive_is_fenced_at_execution` mutates the durable grant back to `managed_directive` only and asserts the run ends `STATE_FAILED` with `last_error=directive_effect_unauthorized`. This is a genuine execution-time test, not a creation-time substitution.

### 4. Dispatch `decision is None` — PASS

`tool_router.dispatch` now returns `ОШИБКА <tool>: действие отклонено (policy_unavailable)` before the handler when no decision is produced; the new `test_dispatch_policy_unavailable_denies` asserts the error, the reason, and `router.handled == []`. In production `authorize_action` always returns an object (it catches internally), so no legitimate decision is masked; the branch only hardens the latent fail-open noted in r1.

### 5. RED/GREEN and legacy/dispatch tests — PASS

- Real-path e2e: `test_real_product_grant_covers_behavior_step[TASK]` and `[PERSONALITY]` both pass (16 tests in the file).
- RED reproduced independently by patching `shop_grants._capabilities_for` to the pre-fix composition (drops `managed_behavior`): both products then fail `create_directive` with `directive_effect_unauthorized`; the unpatched candidate passes. This is the same RED the new e2e encodes.
- Legacy fence and dispatch tests pass.

### 6. In-flight order risk at deploy — real but narrow; mitigation is operational, not a new mechanism

`shop_service._enqueue_after_paid` issues the grant, enqueues the job, then attaches `execution_ref`; a replay with `execution_ref` set never re-issues. Two deploy-time cases:

1. **Normal in-flight order** with `execution_ref` already recorded: the worker resumes with the job's pre-deploy `grant_id` (old capabilities). If its plan contains a `behavior` step, `create_directive` now denies `directive_effect_unauthorized` → the existing failure/settlement path (no unauthorized mutation). Orders without a behavior step are unaffected.
2. **Crash window**: grant issued pre-deploy, but `execution_ref` not recorded (e.g. process died between `issue_for_order` and attach). A re-issue after deploy uses the same idempotency key `shop-order:{order_id}:r{revision}`; `INSERT OR IGNORE` keeps the old row, `_issuance_matches` sees the capabilities differ, and `issue_grant` returns `REASON_GRANT_IDEMPOTENCY_CONFLICT` → `issue_for_order` → `None` → `grant_unavailable`. This is a real but narrow window; it is fail-closed (no effect, no double charge) but can leave a paid order un-enqueued.

Honest mitigation (no new mechanism): before deploy, drain/stop the shop worker and verify there is no order in `PAID`/`AUTHORIZED_UNPAID` without `execution_ref`, and no `EXECUTING` order whose plan contains a `behavior` step; let them finish or cancel/refund through the existing paths. If a stuck order is found after deploy, use the existing cancel/refund and let the buyer re-order — do not loosen the capability check, do not hand-add `managed_behavior` to an old grant, and do not create a second grant for the same order. This is a release-preparation step, not a code blocker: the normal restart path is unaffected, and the failure mode is fail-closed.

### 7. Regression evidence

| Run | Result |
|---|---|
| Changed + related 5 files | 182 passed |
| New policy file alone | 16 passed |
| `test_shop_union_grants.py` + `test_shop_durable.py` | 4 failed, 50 passed — the same pre-existing union/durable set (`NOW=2026-12-02` vs real 2026-12-04; `ActionGrantsPort` raw-connection/terms mismatch), not touched by the fix |
| Broad `test_action_*` + `test_shop_*` + `test_managed_directives` + `test_schedule_calendar` | 944 passed, 4 failed — exactly the same pre-existing 4; no new failure |

The builder's exact aggregate counts (567 / 803) were not reproduced as one command because the selections are not specified; the affected-area suites and the known pre-existing set are clean. The earlier r1 note about unrelated worktree baseline failures (e.g. `FactsLLM.generate` signature, `DirectChatService.llm`) still applies to a full `pytest tests` and is unrelated to this diff.

### Residual observations (non-blocking)

- `shop_behavior` is now vestigial for engine authorization (documented product-layer id); no double standard today, but keep the two layers from drifting.
- `_validate_steps` still rejects any grant-class tool step even if a same-class grant could explicitly carry that capability; no such tool exists today.
- The policy-hook-raise branch has static proof plus the new dispatch test; no separate `authorize_action`-raising test (the dispatch test covers the observable outcome).

### r2 verdict

**APPROVED_FOR_RELEASE_PREPARATION.** F1 is closed and independently reproduced RED→GREEN on both real product paths; the protection is intact, the legacy fence and dispatch hardening are tested, and the only residual is the documented narrow in-flight-order deploy window, which is handled by the pre-deploy drain/verify checklist rather than by changing the authorization code.
