# MODERATION-COMPLETE-01 — remaining classes and isolated matrix

- **Task:** MODERATION-INTERACTION-ACCEPT-01 (P0), EPIC-LIVING-PERSONALITY
- **Owner source:** `plans/owner_inputs/2026-12-07-moderation-complete.md`
- **Base:** `3c7c45a54c6c8aac9de1bb650a969e864e644155`
- **Code candidate:** `22ba147505ea72f724417a86fbf5788c71129283`
- **Branch/worktree:** `fix/moderation-complete-01` /
  `...\EPIC-LIVING-PERSONALITY-2ef6a0d1792c-b2038f69`
- **Scope:** isolated stand only. No live Telegram/Stars/deploy in this run.

## 1. Remaining mechanisms implemented

### M26/§7 — admin stop of a standing delete

- `ShopVoteStore.active_rules_for_vote`.
- `ShopVoteLifecycle.standing_rule_live` / `stop_standing_rule`:
  move active `shop_moderation_rules` rows to `cancelled`, cancel a periodic
  moderation directive for the same order, revoke the grant.
- `services/shop_moderation_effect.py` is the owner-scoped effect adapter used
  by the existing panel/service-cancel seam (`_effect_for` + `_live_effect_ids`).
- Already-applied deletes are not reverted; future events no longer match.
- Tests: `test_admin_stop_standing_rule_prevents_future_deletes`,
  `test_long_delete_rule_respects_media_filter_and_scope`.

### M28 — periodic moderation without a second scheduler

- Model intent now has `schedule` (interval/calendar) and
  `effect_duration_seconds`; `duration_seconds` is the obligation term.
- The server injects the chat timezone/anchor for calendar schedules
  (`resolve_schedule`), never an absolute UTC from the model.
- The vote execution creates one existing `action_directives` row with
  `steps=[{"action":"moderation"}]` and the existing moderation grant.
- `managed_directives._execute_moderation_step` has a one-occurrence branch:
  one finite mute/ban of `effect_duration_seconds`; no permanent conversion,
  no renewal chain, no second runner.
- `stop_standing_rule` cancels the directive; grant revoke is defense in depth.
- Tests: `test_periodic_moderation_uses_existing_directive_runner`,
  `test_periodic_moderation_keeps_term_effect_and_schedule_separate`,
  `test_periodic_schedule_requires_effect_and_finite_term`,
  `test_calendar_schedule_resolves_server_zone_not_model_utc`,
  `test_periodic_moderation_preview_shows_schedule_and_effect`.

### M29 — composite free speech + protected effect

- `normalize_l1_plan` keeps a separate `free_task` alongside
  `request_kind=admin_action`.
- `free_tasks.submit_plan` accepts that free part only through the existing
  free-safe compiler; protected/moderation tools cannot ride it.
- `direct_chat_service` executes the free part, then the existing moderation
  checkout/vote/grant path. If the protected part cannot start, the free part
  is not hidden and the refusal says so.
- Tests: `test_composite_admin_action_runs_free_and_protected_parts`,
  `test_composite_free_part_does_not_mask_failed_protected_part`.

### Conditional `delete_new_messages`

- Formal media filter remains the supported deterministic condition
  (photo/video/text/...).
- Non-media semantic conditions are referred to clarification by the model;
  the server never widens them to "delete every message".
- Tests: `test_conditional_media_delete_is_explicit_before_purchase`,
  `test_editing_term_keeps_conditional_delete_filter`,
  `test_media_filter_is_typed_only_for_standing_delete`.

### Migration

`shop_moderation_rules.match_media` is one additive, idempotent column;
old rows read as `""` (any message). Test:
`test_match_media_additive_migration_is_idempotent_and_preserves_rows`.

## 2. V01–V18 isolated stand

| ID | Result | Evidence |
|---|---|---|
| V01 approved | PASS | `test_smoke_positive_paid_vote`; `test_positive_vote_executes_mute_and_cleans_poll` |
| V02 majority against | PASS | `test_lost_vote_refunds_exactly_once_across_retries_and_restart`; `test_v60_quorum_short_and_tie_are_rejected_without_execution` |
| V03 exact threshold | PASS | `test_approval_threshold_is_exact_integer_no_rounding` |
| V04 one vote short | PASS | `test_v60_quorum_short_and_tie_are_rejected_without_execution` |
| V05 high yes / low turnout | PASS | `test_adaptive_quorum_is_capped_by_real_eligible_voters`; `test_v60_quorum_short_and_tie_are_rejected_without_execution` |
| V06 tie | PASS | `test_tie_is_not_approval_even_when_quorum_is_reached` |
| V07 no valid votes | PASS | `test_no_eligible_voters_never_auto_approves`; `test_nonmember_and_bot_ballots_are_not_valid` |
| V08 abstention | N/A (contract) | `VOTE_OPTIONS` is exactly "За"/"Против"; no abstain option exists to count. Not a gap in code. |
| V09 change vote | PASS | `test_v60_change_retract_and_duplicate_are_counted_once` |
| V10 retract | PASS | same |
| V11 approval then changed | PASS | `test_strict_majority_and_repeat_changed_revoked_votes`; `test_v60_change_retract_and_duplicate_are_counted_once` |
| V12 cancel before effect | PASS | `test_buyer_cancel_via_callback_refunds_exactly_once`; `test_v60_buyer_cancel_and_lost_rights_never_execute` |
| V13 manual close/delete | PASS | `test_v60_self_close_without_total_waits_until_validity_then_refunds`; `test_lost_vote_refunds_exactly_once_across_retries_and_restart` |
| V14 executability changes | PASS | `test_v60_target_left_before_execution_refunds`; `test_v60_expired_validity_fails_before_any_effect` |
| V15 lost reliability | PASS | `test_v60_native_total_mismatch_is_failed_with_attention` |
| V16 model/delivery failure | PASS | `test_closed_poll_update_survives_unavailable_stop_poll` |
| V17 restart recovery | PASS | `test_v60_restart_does_not_execute_twice`; `test_v60_restart_delayed_closed_total_executes_once` |
| V18 small chat | PASS | `test_microgroup_owner_initiated_moderation_executes_without_poll`; `test_owner_direct_only_for_verified_creator_under_unreachable_quorum` |

## 3. §12 vote/ballot integrity

| Class | Result | Evidence |
|---|---|---|
| repeated event/vote | PASS | `test_v60_change_retract_and_duplicate_are_counted_once` |
| revote/retract | PASS | same; `test_strict_majority_and_repeat_changed_revoked_votes` |
| out-of-order/late | PASS | `test_late_duplicate_stale_and_unknown_ballots_are_typed`; `test_redelivered_old_update_id_does_not_overwrite_newer_ballot` |
| after finalization | PASS | `test_v60_change_retract_and_duplicate_are_counted_once`; `late.reason == vote_closed` in `test_late_duplicate_stale_and_unknown_ballots_are_typed` |
| poll_id substitution / foreign poll / forward | PASS | `forged.reason == unknown_vote` in `test_late_duplicate_stale_and_unknown_ballots_are_typed`; `test_competing_polls_in_one_chat_are_isolated` |
| channel/stranger/non-member/bot | PASS | `test_nonmember_and_bot_ballots_are_not_valid`; `test_owner_confirm_callback_forwards_and_rejects_stranger` |
| join after start / leave / role | PASS | `test_member_joining_after_start_does_not_capture_running_poll`; `test_member_departure_excludes_ballot_and_recomputes_quorum`; `test_membership_join_raises_quorum_and_blocks_early_execution` |
| change quorum/target/term after start | PASS | `test_v60_publication_freezes_conditions_and_refuses_early_close`; `test_open_legacy_vote_keeps_frozen_configured_quorum_after_config_edit` |
| foreign result / repeat finalization | PASS | `test_v60_rows_cannot_be_tampered_or_replaced`; `test_v60_concurrent_finalizers_execute_once` |
| restart between close and effect | PASS | `test_v60_restart_delayed_closed_total_executes_once`; `test_v60_approved_restart_within_validity_executes` |

## 4. M01–M30 isolated stand

| ID | Result | Evidence |
|---|---|---|
| M01 mute no restriction | PASS | `test_finite_mute_goes_through_the_effect_authority_journal` |
| M02 finite accumulation | PASS | `test_extension_accumulates_actual_remaining_time`; `test_sequential_extensions_keep_every_purchased_hour` |
| M03 repeated delivery | PASS | `test_repeated_executor_never_duplicates_the_native_call` |
| M04 concurrent orders | PASS | `test_concurrent_extensions_are_serialized_per_resource`; `test_concurrent_claims_produce_exactly_one_effect` |
| M05 stale old timer | PASS | `test_extension_of_a_long_term_keeps_the_remaining_logical_chain`; `test_renewal_after_expiry_applies_remaining_window_then_stops` |
| M06 finite ↔ indefinite | PASS | `test_indefinite_mute_is_stronger_than_an_active_finite_mute`; `test_indefinite_ban_overrides_active_mute_and_supersedes_it` |
| M07 repeat indefinite | PASS | `test_invalid_repeats_are_typed_and_not_paid_effects`; `test_indefinite_ban_is_one_permanent_call_and_durable_obligation` |
| M08 unmute active | PASS | `test_unmute_preserves_an_independent_admin_photo_restriction`; `test_unmute_is_authorized_and_restores_full_send_permissions` |
| M09 unmute non-muted | PASS | `test_unmute_of_member_is_refused_before_native_and_journaled` |
| M10 temporary ban | PASS | `test_real_banned_model_extends_three_hours_by_twelve` |
| M11 indefinite ban | PASS | `test_indefinite_ban_is_one_permanent_call_and_durable_obligation` |
| M12 temp-ban extension | PASS | `test_real_banned_model_extends_three_hours_by_twelve` |
| M13 repeat indefinite ban | PASS | `test_invalid_repeats_are_typed_and_not_paid_effects` |
| M14 unban banned | PASS | `test_unban_lifts_the_permanent_obligation_and_reverts_effect`; `test_production_vote_path_unban_reverts_the_indefinite_effect` |
| M15 unban not banned | PASS | `test_unban_is_authorized_and_calls_telegram_only_if_banned`; `test_invalid_repeats_are_typed_and_not_paid_effects` |
| M16 ban over mute | PASS | `test_finite_ban_supersedes_the_active_mute_obligation` |
| M17 unban after overlap | PASS | `test_finite_ban_supersedes_the_active_mute_obligation` + `test_unban_lifts_the_permanent_obligation_and_reverts_effect` (superseded mute resource is not re-applied) |
| M18 manual intervention | PASS | `test_manual_lift_invalidates_a_stale_shop_chain`; `test_expired_shop_mute_does_not_authorize_manual_mute_reversal` |
| M19 reverse order | PASS | `test_paid_reverse_auction_prices_and_refunds_every_contribution_once`; `test_unmute_preserves_an_independent_admin_photo_restriction` |
| M20 failed reverse vote | PASS | `test_lost_vote_refunds_exactly_once_across_retries_and_restart` |
| M21 competing votes | PASS | `test_active_vote_conflict_uses_the_same_opaque_target_key`; `test_competing_polls_in_one_chat_are_isolated` |
| M22 state change before execution | PASS | `test_v60_target_left_before_execution_refunds`; `test_production_vote_path_unban_reverts_the_indefinite_effect` |
| M23 term > native window | PASS | `test_400d_and_800d_initial_calls_never_exceed_the_window`; `test_executor_pre_send_guard_uses_catalog_sixty_seconds` |
| M24 idle expiry | PASS | `test_idle_expiry_is_observed_and_does_not_reapply` |
| M25 long delete | PASS | `test_long_delete_rule_respects_media_filter_and_scope`; `test_timed_delete_new_rule_keeps_one_hour` |
| M26 stop/end long delete | PASS | `test_admin_stop_standing_rule_prevents_future_deletes`; `test_long_delete_rule_respects_media_filter_and_scope` |
| M27 conditional moderation | PASS | `test_long_delete_rule_respects_media_filter_and_scope`; `test_conditional_media_delete_is_explicit_before_purchase` |
| M28 periodic moderation | PASS | `test_periodic_moderation_uses_existing_directive_runner` |
| M29 composite free + protected | PASS | `test_composite_admin_action_runs_free_and_protected_parts`; `test_composite_free_part_does_not_mask_failed_protected_part` |
| M30 cancel approved moderation | PASS | `test_buyer_cannot_cancel_collectively_approved_moderation`; `test_v60_buyer_cannot_cancel_poll_after_closes_at` |

## 5. §14 abuse / fragmentation and §15 recovery

| Class | Result | Evidence |
|---|---|---|
| accumulated short purchases / split bypass | PASS | `test_accumulated_impact_raises_the_consequence_class` |
| repeat offer during active vote | PASS | `test_active_vote_conflict_uses_the_same_opaque_target_key` |
| concurrent buyers | PASS | `test_concurrent_extensions_are_serialized_per_resource`; `test_concurrent_claims_produce_exactly_one_effect` |
| reuse old approval / consumed grant | PASS | `test_pre_consumed_managed_action_resumes_without_second_use`; `test_expired_grant_still_fails_closed_with_one_refund` |
| notification spam | PASS | `test_floodwait_keeps_pending_without_sleeping_or_duplicate`; `test_two_votes_same_chat_are_paced_not_duplicated` |
| change authorized params | PASS | `test_edit_duration_recomputes_price_and_old_fingerprint_is_rejected`; `test_edit_addressee_keeps_action_and_term_and_reverifies_target` |
| crash after consume / unknown external | PASS | `test_crash_after_consume_does_not_replay_side_effect`; `test_unknown_outcome_stays_attention_until_restart_proves_it` |
| crash after executed commit | PASS | `test_crash_after_executed_commit_frees_only_its_proven_reservation` |
| lease/lost worker/stale worker | PASS | `test_lease_expiry_while_step_runs_does_not_duplicate_effect`; `test_stop_scheduler_mid_step_does_not_replay_effect`; `test_live_executor_cannot_erase_newer_effect_after_recovery` |
| long obligation restart | PASS | `test_restart_keeps_obligation_and_replay_never_repeats`; `test_restart_resumption_reads_durable_state` |
| cancel/refund once | PASS | `test_buyer_cancel_via_callback_refunds_exactly_once`; `test_lost_vote_refunds_exactly_once_across_retries_and_restart` |
| no resurrected cancelled rule | PASS | `test_admin_stop_standing_rule_prevents_future_deletes` |

## 5.1 Review blockers closed on `341c34c4`

- **MOD-ACCEPT-01 (reachability):** moderation added to
  `EFFECT_SESSION_PRODUCTS`, panel stop route/labels, service-cancel labels.
  User path tests:
  `test_service_cancel_reaches_moderation_stop_and_future_deletes_stop`,
  `test_panel_stop_button_reaches_moderation_effect`. Both stop future
  deletes, preserve already-deleted messages and record order/session stop.
- **MOD-ACCEPT-02 (expired rule):** `handle_message` compares
  `rule.expires_at` with the event clock and marks the rule `completed`
  before any delete. Test:
  `test_expired_standing_rule_never_deletes_before_worker_runs`.
- **MOD-ACCEPT-03 (transient occurrence):** periodic directive carries
  `limits.stop_on_failure=False`; one failed occurrence leaves the directive
  active and advances to the next slot; the unknown journal fact remains.
  Test: `test_periodic_transient_occurrence_does_not_kill_obligation`.
- **MOD-ACCEPT-04 (30–59 s):** intent/build/frozen/executor all use the
  executable 60 s catalog minimum. Tests:
  `test_45s_is_rejected_before_purchase_while_60s_is_sellable`,
  `test_executor_rejects_45s_and_applies_60s`.
- **M29 integration:** real `free_tasks.submit_plan` + free-safe executor +
  existing moderation checkout/invoice path:
  `test_composite_free_and_moderation_uses_real_adapters`. The free part
  produces no invoice/payment; the protected part creates the standard
  moderation invoice/order only after confirmation.

## 5.2 MOD-ACCEPT-05 — persistent failure is no longer silent/retryable

- `_execute_moderation_step` distinguishes known permanent moderation refusals
  (`PERMANENT_MODERATION_REASONS`) from unknown/transient outcomes.
- `complete_step(..., terminal_failure=...)` persists `last_error` on every
  failed occurrence; a repeated unresolvable failure (2 consecutive) or a
  permanent refusal moves the directive to `failed` / `next_due_at=NULL`.
- `settle_directive` now recognizes `targets.kind="moderation_periodic"`:
  - first real occurrence → order delivered once;
  - terminal without any occurrence → existing `_fail_order` path
    (`attention` when outcome is unknown, refund/cancel when permanent);
  - repeated settlement is idempotent (order already terminal/delivered).
- A periodic order is no longer marked `DELIVERED` when its directive is
  created; it stays `EXECUTING` until the first actual occurrence.
- Tests:
  `test_periodic_repeated_runtime_error_terminates_and_not_delivered`,
  `test_periodic_permanent_refusal_terminates_immediately`,
  `test_periodic_success_settles_delivered_exactly_once`.

## 5.3 MOD-ACCEPT-06 — reconcile tick cannot deliver periodic early

- `ShopVoteLifecycle.reconcile_orders` skips moderation votes that carry an
  explicit `schedule` or a `directive:` execution ref. Periodic delivery is
  owned solely by `settle_directive`/`delivery_confirmed`; the 5 s reconcile
  tick can no longer mark a paid order `DELIVERED` with zero effects.
- The actual `ShopVoteLifecycleWorker.tick()` is used in the periodic tests
  before and after occurrences.
- `_consecutive_failures` is a private limits key, filtered by
  `ManagedDirective.limits`; `last_error` is cleared by a successful
  occurrence.
- Tests: `test_periodic_transient_occurrence_does_not_kill_obligation`,
  `test_periodic_repeated_runtime_error_terminates_and_not_delivered`,
  `test_periodic_success_settles_delivered_exactly_once`,
  `test_periodic_permanent_refusal_terminates_immediately`.

## 5.4 MOD-ACCEPT-07 — real Telegram refusals are typed permanent

`shop_moderation_intent.classify_telegram_failure` maps real aiogram
exceptions/protocol codes:
`TelegramForbiddenError` → `bot_cannot_restrict`/`bot_cannot_delete`;
`USER_NOT_PARTICIPANT`/`user not found` → `target_not_member`;
`CHAT_ADMIN_REQUIRED`/`not enough rights` → `bot_cannot_restrict`;
`chat not found`/`peer_id_invalid` → `chat_unavailable`;
`MESSAGE_ID_INVALID`/`message to delete not found` →
`message_already_deleted`; `TelegramUnauthorizedError` → `bot_unavailable`;
network/server/RetryAfter/generic → `telegram_failed` (retryable).

The real executor catch persists `EFFECT_FAILED` for permanent reasons (not
unknown) and returns the typed reason. Tests use real exception classes:
`test_real_telegram_exceptions_map_to_permanent_or_transient`,
`test_periodic_real_forbidden_is_permanent_and_settles_free`.

## 5.5 MOD-ACCEPT-08 — actual shop-worker settlement for paid periodic

`ShopOrderExecuteWorker.settle_task_orders` now finds a moderation periodic
directive by order/chat and runs the same `settle_directive` path. Paid test:
`test_paid_periodic_permanent_refusal_refunds_once` uses a real paid order,
real `TelegramForbiddenError`, the actual directive runner and
`settle_task_orders`; asserts order `FAILED`, one refund record, repeated
settlement is idempotent, no delivery. Free test:
`test_periodic_real_forbidden_is_permanent_and_settles_free` asserts
`FAILED/CANCELLED`, no payment/refund, future settlement no-op.

## 6. RED on the approved base `3c7c45a5`

A detached worktree of `3c7c45a5` with only these test files copied back
produced **7 failed, 0 passed** for the new properties:

```text
test_accumulated_impact_raises_the_consequence_class      -> FAIL (moderate, not serious)
test_missing_exact_tier_offers_only_real_catalog_options   -> FAIL (no alternatives)
test_long_delete_rule_respects_media_filter_and_scope      -> FAIL (no match_media)
test_admin_stop_standing_rule_prevents_future_deletes      -> FAIL (no stop seam)
test_periodic_moderation_uses_existing_directive_runner    -> FAIL (no periodic intent)
test_composite_admin_action_runs_free_and_protected_parts  -> FAIL (free part ignored)
test_match_media_additive_migration_...                    -> FAIL (column absent)
```

The second RED pass (same base, updated tests) produced **6 failed / 1 passed**:
`test_service_cancel_reaches_moderation_stop_and_future_deletes_stop`,
`test_panel_stop_button_reaches_moderation_effect`,
`test_expired_standing_rule_never_deletes_before_worker_runs`,
`test_periodic_transient_occurrence_does_not_kill_obligation`,
`test_45s_is_rejected_before_purchase_while_60s_is_sellable`,
`test_composite_free_and_moderation_uses_real_adapters`.
`test_executor_rejects_45s_and_applies_60s` passed on the base because the
native executor already enforced 60 s; the new gap was the pre-purchase
intent/frozen validation, which the failed test above covers.

The MOD-ACCEPT-05 RED pass on the same base produced **2 failed**:
`test_periodic_repeated_runtime_error_terminates_and_not_delivered` and
`test_periodic_permanent_refusal_terminates_immediately` (base creates no
periodic directive at all). The MOD-ACCEPT-06 RED property is the same setup
boundary: on `3c7c45a5` there is no periodic directive to reconcile, so the
actual-worker tests fail before any periodic delivery; the fixed tests now
exercise `ShopVoteLifecycleWorker.tick()` and keep the order `EXECUTING` until
the first real occurrence.

MOD-ACCEPT-07/08 RED pass on the same base: **3 failed** —
`test_real_telegram_exceptions_map_to_permanent_or_transient` (classifier
absent), `test_periodic_real_forbidden_is_permanent_and_settles_free` and
`test_paid_periodic_permanent_refusal_refunds_once` (no periodic directive /
no `moderation_periodic` settlement).

The base probe for accumulated impact separately printed `moderate` for a
15-hour projected mute before the fix. The temporary RED worktree was removed
after collecting this evidence.

## 7. Execution evidence

```text
combined final run (moderation/votes/shop/directives/prompt/direct) ->
963 passed, 1 Starlette warning
```

The complete targeted matrix command and exact test names are the rows above.
Python compile of every changed module: OK. `git diff --check`: OK.

## 8. Still not done here

- Real Telegram LIVE-01..18 matrix (real membership, native poll, real LLM
  formulations unknown to Builder, real Stars) — not executed.
- Production identity/health/effective config and deploy — not performed.
- Calendar periodic scheduling is wired and unit-tested; a real live evening
  occurrence is not waited for (controlled-clock stand used, as required).
