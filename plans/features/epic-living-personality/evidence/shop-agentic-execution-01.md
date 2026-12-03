# SHOP-AGENTIC-EXECUTION-01 — typed refs, participant behavior, gated loop

**Status:** merged candidate for bounded re-review (R3 rebase onto production
2.58.299). Not deployed, not pushed.
**Branch:** `shop-agentic-execution`
**Product candidate (merge):** `ef89e01a4690c0ffc4f616fc41870a8ac33d1750`
**Product tree:** `58bf76c2af75d9aa11c3c47c3e0de27a95a280ed`
**Merge base target:** `4f1917d19ab6642a36e0efd78a183b4a9603ec99`
(production 2.58.299, tree `167f9b3f`, schema v59)
**R2 approved candidate:** `abec8ed404e2a9bcc05d0f2836f9934fabcafe75`
(review `ab6653a55`, APPROVED_FOR_RELEASE_PREPARATION)
**Predecessor candidate (R1):** `f118e959b024b64e24fc84d33408a2c984da195a`
**Prior candidate recovered (unfrozen, no review/evidence):** `c58b0090b`
**Original base for comparison:** `a03c7de9e` (2.58.298 line). No migration
added by this slice.
**Contract:** `plans/owner_inputs/2026-12-04-action-runtime-capability-acceptance.md`
§1–§28; `plans/features/epic-living-personality/design-auction-conflict-calendar.md`.

This unit owns the execution grammar; calendar/misfire/estimate (separate
`SHOP-SCHEDULE-CALENDAR-01`), auction/claims (v59 `shop_claims`, another
builder) and DM delivery are explicitly out of this candidate.

---

## 1. Audit of the inherited candidate `c58b0090b`

Implemented and retained (verified by reading and tests):

* additive v54 plan grammar: `deliver`, `tool`, `behavior`, `loop`;
* whole-value typed `$ref` (`event.*`, `directive.*`, `targets.*`,
  `steps.<n>.<field>`) validated before any side effect;
* event facts projected only from the durable event row's integer ids;
* durable earlier-step results read from `action_directive_steps` so refs
  survive a restart;
* `behavior` on the existing `chat_params.overrides` overlay, chat and
  participant scope, expiry-bound, conflict refusal;
* `loop` on the existing `tool_loop.chat_with_tools` behind a durable gate
  (scope stop, directive generation/revision, grant generation, managed-action
  gate);
* compiler prompt/grammar + prompt registry pins; bot wiring; participant
  speaker passed through `DirectChatService`/`prompt_composer`.

Defects found by this audit (fixed in `b178d5c4c`):

1. **L2 writer referenced an undefined `user_id`.** `_l2_write_answer_impl`
   used `speaker_user_id=(int(user_id) or None)` but had no such name. With
   the unified composer ON, every real L2 answer raised `NameError`, so a
   participant overlay could never reach a reply. This is why a real-entrypoint
   regression test was needed; the inherited suite only exercised
   `resolve_core_ref` directly.
2. **Terminated-behavior maintenance query produced invalid SQL.**
   `'%"action":"%s"%%' % value` raises `ValueError` for the `"` after `%`, so
   the terminated sweep always failed silently and cancelled/expired/failed/
   stopped participant overlays were never cleared by maintenance.
3. **A loop could dispatch a tool the frozen plan did not declare.** The
   declared list constrained the prompt but not the actual `dispatch`; an
   injected/hallucinated tool name could expand the plan surface (still under
   the grant/policy check, but outside the purchased plan). The gated router
   now refuses undeclared names.

Also added: `list_directives(not_expired_before=...)` so terminated sweeps stop
revisiting directives whose term has already elapsed (readers ignore those
overlays anyway).

---

## 2. Requirement → implementation → test mapping

| Contract | Status in this candidate | Implementation | Evidence |
|---|---|---|---|
| §2 no hardcoded scenario | Implemented | generic step list; no numeral/count handler anywhere in the diff | `tests/test_shop_agentic_execution.py::test_ten_step_sequence_is_generic_sender_receipts` (real order → store → 10 sends); manual diff review |
| §3 composition primitives | Partial by design | one-shot/sequence/at/interval/event/repetition/limit/state/cancel; **parallel and explicit branch are not added** (tool_loop is sequential and outside allowed files) | `test_task_one_off_multi_step_delayed_and_addressed_execute`; `test_ten_step_sequence...`; existing `test_managed_directives` restart/chain tests |
| §4 capability truth | Implemented for this surface | `is_safe_loop_tool` / `safe_loop_tool_names` subtract admin/identity/moderation/external-send classes and source/prompt readback using existing `action_policy` metadata; compiler filters its surface | `test_compiler_tool_allowlist_uses_capability_metadata`; `test_compiler_rejects_privileged_tool_and_unknown_loop_tool` |
| §5 paid vs normal chat | Wired-only (existing product rule) | behavior/loop only appear when a task plan uses them; no lexical trigger added | compiler tests; diff review |
| §6 completion conditions | Partial | at / interval / event + `limits.max_runs` / `expires_at`; `behavior.set` requires an end | `test_behavior_set_is_idempotent_and_expires_by_reader`; `test_compiler_accepts_full_event_surface...`; existing `test_unbounded_interval_is_rejected` |
| §7 long/intense + scale estimate | **Missing here** | separate `SHOP-SCHEDULE-CALENDAR-01`; no hidden cap added | not claimed |
| §8 calendar time | **Missing here**; event surface expanded | at/interval/event only; no calendar kind, no grid re-anchor in this candidate | `test_every_n_event_runs_only_the_third_with_event_ref`; compiler trigger test |
| §9 missed runs | Wired-only (base) | existing durable step/event/occurrence semantics; no single hard rule added | existing `test_managed_directives` dedup/restart tests |
| §10 events | Implemented | `event` kinds + `user_id/chat_id/message_id/reply_to_bot/has_media/media_kind/text_contains/every_n`; integer event projection; transactional dedup | `test_photo_event_feeds_recognize_image_and_reply_refs`; `test_every_n_event_runs_only_the_third_with_event_ref` |
| §11 addressed delivery | Partial | current chat + confirmed `reply_to` + addressed participant overlay; no DM channel | `test_missing_ref_fails_before_delivery_side_effect`; `test_participant_behavior_never_applies_chat_wide`; existing reply-target tests |
| §12 periodic fresh data | Wired-only | interval plan + `loop` declares fetch tools; each occurrence re-executes the plan steps | existing `test_task_periodic_and_event_triggers_execute`; `test_history_image_edit_reply_through_generic_loop` |
| §13 behavior change | Implemented | chat-params overlay, participant key, expiry, conflict, emergency/cancel cleanup, speaker-scoped Core | behavior tests in `test_shop_agentic_execution.py`; `test_participant_overlay_resolves_per_speaker`; `test_soul1_core_composer_integration.py::test_participant_behavior_core_reaches_real_l2_for_that_speaker` |
| §14 real tool composition | Implemented for declared surface | `$ref` carries real ids/results; tool receipt `message_id`; loop returns text/message id to later steps | `test_tool_receipt_message_id_is_ref_for_later_step`; `test_history_image_edit_reply_through_generic_loop` |
| §15 execution state / confirmation | Implemented (R2) | durable occurrence/revision step rows, durable prior results, durable participant targets; delivery receipt is the proof; final loop send re-reads durable state before the external effect | `test_loop_cancel_during_final_generation_sends_nothing`; `test_loop_emergency_stop_during_final_generation_sends_nothing`; `test_loop_clean_final_delivery_after_gate_sends_once`; existing settlement tests |
| §16 cancel/conflict/emergency | Implemented (R2) | loop re-checks durable guards before every inner dispatch **and immediately before the final send**; behavior conflict; maintenance clears cancelled/expired/stopped overlays; no burst | same R2 tests + `test_loop_gated_proxy_stops_on_emergency_stop`; `test_loop_gated_proxy_stops_on_directive_cancel`; `test_cancelled_behavior_overlay_cleared_by_terminated_sweep` |
| §17 live matrix | **Not run** | no Telegram live send in this unit | honest gap §4 below |
| §18 robustness | Partial (in-process) | restart between steps, duplicate consume, cancel/emergency mid-run, event dedup | `test_loop_consumed_step_is_not_replayed_after_restart`; existing `test_managed_directives` crash/lease tests |
| §19 platform limits | Not changed | no invented message/step/tool cap; delivery failure is honest | diff review |
| §20 agent security | Implemented for new surfaces (R2) | declared-tool gate; per-dispatch **and pre-final-send** grant/stop gate; participant target allow-list; `$ref` chat-mismatch refusal | `test_loop_cannot_call_a_tool_the_plan_did_not_declare`; R2 race tests; `test_chat_id_ref_never_crosses_chat`; `test_participant_behavior_fails_without_user_scope` |
| §21 independent unknown scenarios | Reviewer obligation | — | not executed here |
| §22 live acceptance | **Not run** | no Telegram / production action | honest gap §4 |
| §23 long-horizon without waiting | **Not run** | separate calendar slice | honest gap §4 |
| §24 evidence per check | This document | — | — |
| §25 defect repair loop | Three defects fixed in `b178d5c4c` and re-tested | see §1 | suite counts §3 |
| §26 no artificial limits | Held | no new token/money/step/instruction quota; `every_n` is user schedule semantics; loop declared set is the plan's own tool surface | diff review |
| §27 Definition of DONE | **Partial for the epic** | this slice closes its part; calendar/auction/DM/live remain | §4 |
| §28 ordering | Held | no new epic/executor/scheduler/migration; existing components only | diff review |

---

## 3. Verification performed (exact commands/results)

Environment: Windows, project `.venv` Python 3.12, worktree path. All runs use
real stores/temp SQLite; only Telegram/LLM edges are fakes in focused tests.

### 3.1 New/changed tests

* `tests/test_shop_agentic_execution.py` — **27 tests**, all pass.
* `tests/test_shop_personality_task_effects.py` — **36 tests** (35 + new
  ten-step real-chain test), all pass.
* `tests/test_soul1_core_composer_integration.py` — **9 tests** (8 + new real
  L2 participant test), all pass.
* Focused combined run:
  `test_shop_agentic_execution + test_shop_personality_task_effects +
  test_shop_task_delivery_state + test_managed_directives +
  test_soul1_core_composer_integration` → **124 passed**.

### 3.2 Full shop test set (R1 candidate vs base)

> R1 snapshot below; R2 re-ran it (`545 / 4`, base `514 / 4`) and R3 merged
> 2.58.299 re-ran it (`678 / 4`, base `647 / 4`) — see §8.3.

Selection: `tests/test_shop_*.py` (20 files) + `tests/test_managed_directives.py`.

| Tree | Passed | Failed |
|---|---|---|
| candidate `b178d5c4c` | **542** | **4** |
| base `a03c7de9e` | **514** | **4** |

Delta = 28 new tests, zero new failures. The same four tests fail on both:

1. `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
2. `tests/test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
3. `tests/test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
4. `tests/test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`

Base identity was proven in a temporary detached checkout at `a03c7de9e`
(created with `git worktree add --detach`, run, `git status` clean, removed
with `git worktree remove`; no base worktree remains).

### 3.3 Prompt/composer surface (R1 candidate vs base)

> R1 snapshot; R2 re-ran it (`188 / 5`, base `187 / 5`) and R3 merged
> 2.58.299 re-ran it (`189 / 4`, base `188 / 4`) — see §8.3.

Selection: `test_p0_prompts_core`, `test_expression_isolation_followup`,
`test_soul1_core_composer_integration`, `test_soul1_composer_parity_off`,
`test_soul1_composer_layers`, `test_soul1_direct_prompt_reads`,
`test_direct_chat_prompts`, `test_prompt_baseline`, `test_prompt_field_audit`,
`test_prompt_versioning_enforcement`, `test_soul1_registry_completeness`,
`test_prompts_round1024`.

| Tree | Passed | Failed |
|---|---|---|
| candidate | **188** | **5** |
| base | **187** | **5** |

Same five failures on both (pre-existing prompt-audit/parity/dump drift):

* `test_soul1_composer_parity_off.py::test_p1_l2_writer_detailed_matches_recorded_dump`
* `test_soul1_composer_parity_off.py::test_off_path_is_default_and_does_not_consult_composer`
* `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
* `test_prompt_field_audit.py::test_registry_snapshot_counts_are_stable`
* `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`

Delta = 1 new test (the real-L2 participant regression).

### 3.4 Broad direct-chat/L2 surface (candidate vs base)

Two runs over 25 `test_ur_*`, `test_rlr_*`, `test_soul1_*`, `test_evol_*`,
`test_bgs02`, `test_history_quality`, `test_mca23`, `test_p0_hc`,
`test_speech_p0`, `test_ui_verbilizer`, `test_add_exp`,
`test_initiative_speech_layers` files:

* candidate: **363 passed / 5 failed**; base: **363 passed / 5 failed** —
  identical IDs (`test_add_exp_expression::test_ui_renders_payload_not_raw_codes`
  and 4 `test_initiative_speech_layers_chat_overrides` cases).
* first half: candidate/base both **186 passed / 2 failed**
  (`test_soul1_w5_observer_gates` stub missing `_writer_evidence_capacity`).
* `tests/test_rlr_acceptance_rows.py::test_r0815_provider_fallback_same_stage_protected_blocks`
  hangs on both trees under the Windows event loop (pytest timeout); base-identical,
  excluded from the counts above.

### 3.5 Static

* `python -m compileall -q services bot.py tests/...` → rc 0.
* `git diff --check` → clean (rc 0).

---

## 4. Honest unverified items

1. **Live Telegram E2E** (§17/§22): not attempted in this unit. The real chat
   «Тестовая» was not touched; no message was sent. In-process real-store tests
   cannot prove server delivery, message ids from the Bot API, or live
   rate-limit behaviour.
2. **Production behaviour / effective flags**: nothing deployed. Whether the
   unified composer is ON in production (the overlay reader) is not verified
   here; if it is OFF, the existing legacy path does not render participant or
   shop overlays (pre-existing architecture, not introduced by this candidate).
3. **Calendar schedules, missed-run policy, interval grid anchoring, long-term
   terms and scale estimate** (§7–§9, §23): explicitly a separate
   `SHOP-SCHEDULE-CALENDAR-01` slice on the same scheduler; not in this
   candidate.
4. **DM / addressed external delivery** (§11 H01–H05): no new channel; only
   current-chat delivery + reply target + participant style.
5. **Parallel independent operations and explicit branch step** (§3): not
   added; `tool_loop` remains sequential and is outside the allowed file set.
6. **Auction/claims/replacement** (v59): not implemented here; when rebased onto
   2.58.299 the existing `shop_service_claims`/`shop_replacements` primitives
   must be used (no re-implementation, no migration in this candidate).
7. **Real Stars**: no payment was made; free/admin paths only.

---

## 5. Non-blocking follow-ups

* A `loop` step delivers its final text itself; a plan that puts a `loop`
  before another `deliver` can send two messages. The compiler prompt states
  the loop self-delivers, so this is a planner-prompt refinement, not a
  runtime defect. No hidden suppression was added.
* The terminated sweep still revisits unexpired, already-cleared directives
  until their declared term ends (idempotent no-op, bounded by the term). A
  processed marker is optional future work.
* `not_expired_before` uses the directive term; a step-level expiry shorter
  than the directive term may keep the row in the sweep until the directive
  expires (readers already ignore the overlay).
* `tool` steps created directly through `create_directive` are not filtered by
  `is_safe_loop_tool` at validation; the compiler filters its own surface and
  runtime policy/grant still authorizes each dispatch. This is existing
  behaviour, unchanged.
* No artificial instruction/step quota was introduced; `every_n`, tool lists
  and `max_runs` remain user/plan terms.

---

## 6. Files changed by this candidate (relative to `c58b0090b` recovery)

Product fix commit `b178d5c4c`:

* `services/direct_chat_service.py` (+4/−2): optional `speaker_user_id` on the
  real L2 writer; passes the turn speaker; removes the undefined-name bug.
* `services/managed_directives.py` (+16/−3): declared-tool gate in the loop
  proxy; `list_directives(not_expired_before=...)`; fixes the `LIKE` SQL.
* `services/shop_personality_effect.py` (+2/−1): pass the current instant to
  the terminated sweep.
* `tests/test_shop_agentic_execution.py` (+82): declared-tool confinement,
  terminated sweep filter, cancelled participant overlay cleanup.
* `tests/test_shop_personality_task_effects.py` (+34): generic ten-step
  sequence through the real order/store/directive chain.
* `tests/test_soul1_core_composer_integration.py` (+40): real L2 participant
  Core selection and non-leak to another speaker.

Inherited candidate `c58b0090b` (unchanged by this audit): `bot.py`,
`services/shop_task_plan.py`, `services/shop_task_effect.py`,
`services/prompt_composer.py`, `services/prompt_registry.py`,
`services/shop_personality_session.py`, `services/managed_directives.py`
($ref/behavior/loop), `tests/test_shop_agentic_execution.py` base, plus two
existing prompt-pin test comments.

---

## 7. R2 corrective — independent review R1 F1 (blocking)

**Review:** `plans/features/epic-living-personality/evidence/review-agentic-r1.md`
(commit `f56426ba`), verdict NEEDS_FIXES with one blocking finding.

### 7.1 Root cause

`_execute_loop` called `chat_with_tools(...)` and then `sender(...)` directly.
`_GatedLoopRouter` checked directive state/generation/revision, expiry,
emergency stop, managed-action gate and grant generation only inside
`dispatch`. The final LLM generation happens after the last dispatch, so a
cancel or `engage_emergency_stop` committed during that generation was
observed by no check and the final message was published. The R1 evidence
table overclaimed §16/§20 ("re-checks before every inner dispatch") because
the final send is an outer effect, not an inner dispatch.

### 7.2 Guard placement

* Extracted the existing checks into `_GatedLoopRouter._check_live()`; the
  public `assert_live()` is the pre-delivery gate.
* `dispatch()` still rejects an undeclared tool first, then calls
  `_check_live()` (order unchanged for the declared-tool contract).
* `_execute_loop` calls `await proxy.assert_live()` immediately before
  `sender(...)`. On `_LoopBlocked` it logs the underlying reason and returns
  `{"ok": False, "reason": "loop_delivery_blocked"}`; no send happens.
* No new limit, no second authority check and no weakening of the router
  guards. The same durable reads are reused.

Observed terminal states:

* cancel during generation → directive stays `cancelled` with its recorded
  reason (`test_cancel`); the step CAS cannot rewrite it; nothing is sent.
* emergency stop during generation → no send; the step settles `failed` with
  `last_error = loop_delivery_blocked` (the stop table remains active, so the
  product settlement sees an honest failure). The R1 instruction allowed
  failed/stopped; this path is `failed` because the stop commits without
  changing directive generation, so the step outcome is recordable.
* clean run → exactly one final message.

### 7.3 RED / GREEN

RED on predecessor `f118e959b` (temporary detached worktree, candidate test
file copied in, worktree removed afterwards):

* `test_loop_cancel_during_final_generation_sends_nothing` — **FAILED**:
  `sender.sent == [(CHAT, 'ФИНАЛ', None)]`.
* `test_loop_emergency_stop_during_final_generation_sends_nothing` —
  **FAILED**: same.
* `test_loop_clean_final_delivery_after_gate_sends_once` — passed.

GREEN on `09e89cfeb`:

* `tests/test_shop_agentic_execution.py` — **30 passed** (27 + 3).
* `tests/test_shop_personality_task_effects.py` — **36 passed**.
* `tests/test_soul1_core_composer_integration.py` — **9 passed**.
* focused (agentic + personality_task + task_delivery_state +
  managed_directives + soul1_composer) — **127 passed**.
* shop set (20 `test_shop_*.py` + `test_managed_directives.py`) —
  **545 passed / 4 failed** (R1 was 542/4; delta = +3 new tests).
* prompt set (12 files) — **188 passed / 5 failed** (unchanged).
* base `a03c7de9e` (temporary detached worktree, removed): shop **514 passed /
  4 failed**, prompt **187 passed / 5 failed**. The 4 shop IDs and 5 prompt IDs
  are exactly the same as on the candidate (pre-existing; see §3.2/§3.3).
* `compileall` rc 0; `git diff --check` rc 0.

### 7.4 Deferred at R2 — rebase onto 2.58.299 (completed in §8)

**Completed in §8.** At R2 the candidate remained on the 2.58.298 line
(`a03c7de9e`); production is 2.58.299 with v59. The merge in §8 performed the
rebase as a reviewed change with these requirements:

1. keep v59 `shop_service_claims`/`shop_replacements` and use those existing
   primitives — do not re-implement claiming;
2. keep the frozen `terms["plan"]` produced by checkout preflight; do not
   recompile a second plan after payment;
3. keep 2.58.299 order fencing/`_fresh_order` and settlement facts
   (`delivery_confirmed`, `outcome_unknown`, `list_by_order`), and do not
   resurrect the removed `has_completed_step`;
4. merge `_directive_overrides`/cancel overlay in `shop_task_effect` with the
   2.58.299 order reader/frozen plan, and participant behavior/terminated
   sweep with supersede/claims;
5. merge the sender message-id and `build_tool_executor(db/llm/overrides)`
   wiring with the claims/auction wiring in `bot.py`;
6. recompute `FACTORY_SET_SHA256_12` on the merged tree: the 2.58.299 base is
   `dd1012fccc71`; candidate pin `a0b02b167086` is valid only for
   `a03c7de9e`, so `test_expression_isolation_followup` /
   `test_p0_prompts_core` pins must be recalculated, not copied;
7. re-run 30/36/9/127/545/4 and base-identity on the merged SHA — this
   evidence does not transfer to a different SHA.

### 7.5 Delta vs R1 candidate `f118e959b`

Product commit `09e89cfeb` (tree `32f5c7da2`): 2 files, +127/−7.
`services/managed_directives.py` (+36/−7): `_check_live`, `assert_live`,
pre-send gate, `REASON_LOOP_DELIVERY_BLOCKED`, `__all__`.
`tests/test_shop_agentic_execution.py` (+91): cancel/stop race regressions and
the clean-run control. Everything else in the R1 candidate is unchanged.

---

## 8. R3 — rebase/merge onto production 2.58.299 (schema v59)

**Merge commit:** `ef89e01a4690c0ffc4f616fc41870a8ac33d1750` (tree
`58bf76c2af75d9aa11c3c47c3e0de27a95a280ed`), merge of
`4f1917d19ab6642a36e0efd78a183b4a9603ec99` (production 2.58.299, tree
`167f9b3f`) into the approved R2 branch at `ab6653a55`. History is preserved;
no rebase/force.

### 8.1 Conflicts resolved semantically

1. `services/managed_directives.py`
   Kept the agentic `_prior_step_results` / `behavior_targets` /
   `list_directives(not_expired_before=...)`; accepted 2.58.299's removal of
   `has_completed_step` and kept its replacement facts `delivery_confirmed`,
   `outcome_unknown`, `list_by_order` and the `complete_step` occurrence
   delivery/unknown persistence. The agentic pre-send gate and `$ref` code are
   unchanged.
2. `services/shop_task_effect.py`
   Combined the reviewed `overrides` seam (behavior/loop overlay cleanup on
   cancel) with 2.58.299 `order_reader`, `_fresh_order`, pre/pre-checkpoint/
   post-create fences, retry + durable grant revocation, and `actor_source`.
   Overlay clearing stays best-effort exactly as reviewed; it never replaces
   the 2.58.299 "stopped" decision or blocks a panel cancel on a chat-params
   outage. Both factories now accept `overrides` and `order_reader`.
3. `bot.py`
   Passed both `overrides=_directive_overrides` and
   `order_reader=_shop_orders.store.get`; kept 2.58.299 claims/auction/panel,
   natural-purchase, `supersede_handler`, cancellation seam registration and
   the reviewed sender message-id/`build_tool_executor(db/llm/overrides)`
   wiring.
4. `services/prompt_registry.py` and the two pin tests
   `tests/test_expression_isolation_followup.py::test_fingerprint_constant_matches_recomputed_registry`
   and `tests/test_p0_prompts_core.py::test_factory_fingerprint_and_labels_after_p0_changes`
   The merged tree contains both 2.58.299 `shop.natural_purchase.intent` and
   the expanded agentic `shop.task_plan`. Recomputed
   `FACTORY_SET_SHA256_12 = 85b74669f5ab` from
   `pr.factory_set_fingerprint()` and updated the two pins to that literal;
   the double check (`factory_set_fingerprint()`) is unchanged, not weakened.
   `shop.task_plan` seal stays `759580ba1a86` (`shop-task-plan-02`); natural
   purchase seal stays `73485d58f344`.
5. Auto-merged and verified:
   `services/shop_personality_effect.py` keeps 2.58.299 `supersede_replaced`,
   `session_live`, order fencing and cancel semantics, plus the reviewed
   participant `get/apply/clear_for_user`, behavior/terminated maintenance
   sweep.
   `services/direct_chat_service.py` keeps 2.58.299 natural-purchase detection
   and the reviewed `speaker_user_id` L2/tool-phase plumbing.
   `services/shop_task_plan.py`, `services/prompt_composer.py`,
   `services/shop_personality_session.py` are unchanged by 2.58.299 and carry
   the reviewed grammar/participant code.
   `tests/test_shop_personality_task_effects.py` auto-merged both suites
   (2.58.299 additions + the reviewed ten-step real-chain test), all green.

### 8.2 v59 integration points

No claim/replacement code was re-implemented or added by this slice. Execution
still runs inside the 2.58.299 claim-checked path: `ShopOrderExecuteWorker`
verifies a live held claim immediately before the effect handler; claim
insert/release/transition and replacement reconciliation stay in
`services/shop_store.py` / `services/shop_execution.py` / `services/shop_auction.py`
(CAS + partial unique index). The agentic directives are created inside that
already-authorized effect; `PersonalityEffect.supersede_replaced` handles
displaced personality effects; `TaskEffect` keeps the frozen `terms["plan"]`
path and order fencing. No migration was added; schema remains v59.

### 8.3 Counts on the merged SHA

| Run | Result |
|---|---|
| `tests/test_shop_agentic_execution.py` | **30 passed** |
| `tests/test_shop_personality_task_effects.py` | **49 passed** (2.58.299 suite plus the reviewed ten-step real-chain test) |
| `tests/test_soul1_core_composer_integration.py` | **9 passed** |
| focused (agentic + personality_task + task_delivery_state + managed_directives + soul1_composer) | **148 passed** |
| full shop set (26 `test_shop_*.py` + `test_managed_directives.py`) | **678 passed / 4 failed** |
| claim/replacement/panel real-store paths (`test_shop_claims_conflict`, `test_shop_auction`, `test_shop_panel`, `test_shop_panel_lifecycle_58`) | **93 passed** |
| prompt set (12 files) | **189 passed / 4 failed** |
| base `4f1917d19` detached shop set | **647 passed / 4 failed** |
| base `4f1917d19` detached prompt set | **188 passed / 4 failed** |

The 4 remaining shop failures are the same IDs on base and candidate
(`test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`
and 3 × `test_shop_union_grants`); the 4 prompt failures are also identical
(2 × `test_soul1_composer_parity_off`, `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`,
`test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`).
The detached `4f1917d19` checkout was removed; worktree list has no base
checkout. `compileall` rc 0; `git diff --check` clean (working tree and
`4f1917d19..HEAD`).

### 8.4 Reviewed behaviours preserved (R2 regressions still green)

- loop declared-tool gate: `test_loop_cannot_call_a_tool_the_plan_did_not_declare`;
- final-delivery `assert_live()`: cancel and emergency-stop races send nothing
  (`test_loop_cancel_during_final_generation_sends_nothing`,
  `test_loop_emergency_stop_during_final_generation_sends_nothing`) and a clean
  run sends once;
- honest terminal states: cancelled reason / failed `loop_delivery_blocked`;
- L2 participant overlay: `test_participant_behavior_core_reaches_real_l2_for_that_speaker`;
- terminated-sweep cleanup: `test_cancelled_behavior_overlay_cleared_by_terminated_sweep`;
- `$ref` resolution, delivery proof (`_delivery_confirmed` from 2.58.299), grant
  gate and no new instruction quotas: agentic suite green.

### 8.5 Still unverified / next steps

- **No live Telegram E2E** and no production deploy; real Bot API delivery,
  live auction/claim takeover and message ids remain unverified here.
- The v59 claim/replacement tests are in-process real-store tests, not a live
  two-actor auction in «Тестовая».
- No task plan in this slice emits `claims` (the compiler does not), so a
  task-with-exclusive-claim replacement path is not exercised; personality
  replacement/supersede is covered by 2.58.299 tests.
- Release preparation (bounded re-review, deploy, postdeploy effective-state)
  is still required; this merge is not a deployment.
- No push, no SSH, no real Stars.
