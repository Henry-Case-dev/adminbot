# P0AB — durable moderation reconciliation and shop stall fix

**Base:** `4e3eee74f12f699126854d752602b107262f3a1d` (production 2.58.350 code)
**Candidate code:** `dc2a248e32d96f87424ed1ec40a687b335ff1bc8`
**Branch:** `fix/p0ab-durable-moderation-2026-12-16`
**Runtime used:** `/scratch/oc-abvenv312/bin/python` (Python 3.12.16, pytest 9.2.0)

No production writes, restarts, deploy, vote changes, version edits or AGENTS
edits were made. Production preflight findings from 21:23:48Z are used only as
an isolated fixture requirement: the live vote remains untouched; the two
missing «За» ballots correlate with `database is locked` + exhausted
`BEGIN IMMEDIATE` retries, which the candidate now prevents for every new
`PollAnswer` and `poll` closed update.

## Root causes fixed (initial candidate)

### P0-A — durable moderation
1. **Lost `poll_answer` on SQLite lock (confirmed in production preflight).**
   Ballot writes only retried the `BEGIN IMMEDIATE` three times and then raised;
   aiogram treats a failed handler as processed and the update is gone. Ballot
   intake is now off the event loop, retries lock contention without dropping
   the answer, and lazily spools the received answer durably beside the DB on
   the first lock conflict, preserving its original receipt timestamp. The
   spool is replayed before tally/finalization, is idempotent, and is cleaned up
   after persistence. `busy_timeout` remains 5000 ms (not inflated).
2. **Stale moderation execution could not recover.** Crash after
   decision/claim/pending marker or after Telegram applied the effect but before
   local commit left `executing` forever and recovery marked an attention
   failure instead of reconciling. Recovery now reconciles `unknown`/`pending`/
   `applied` journal states against actual Telegram state; safely resumes only
   a proven pre-arm pending reservation with fencing; never blind-retries armed
   `unknown`; records durable `execution_attention` with retry timing; and
   separates explicit Telegram 429 (Retry-After, retryable) from permanent and
   ambiguous network/5xx outcomes.
3. **UI/unpin notification was coupled to the effect.** Unpin/cleanup is a
   durable `poll_cleanup` outbox in `result_json` claimed with token/lease and
   retried independently; crash after effect before cleanup recovers without
   re-running the vote; permanent deleted/inaccessible message errors are
   recorded and stop retry. Result composition uses normal Writer/provider
   exception handling (the artificial fixed 5 s `RESULT_WRITER_DEADLINE_SECONDS`
   cutoff was removed under §0/Law 03: an available model call is not truncated
   by an agent-invented product budget; Writer/provider timeouts still fall back
   to the deterministic factual result). Cleanup is committed before optional
   Writer announcement.
4. **Ballot boundary/duplicate races.** Ballot writes are one atomic transaction
   covering state check, duplicate/stale detection and upsert; exact duplicates
   do not move `updated_at` past `closes_at`; stale/late changes preserve the
   valid in-period ballot; duplicate callback/update/parallel finalize never
   double count or create a second terminal result. `BallotOutcome`/
   `record_ballot_open_result` is now a real atomic implementation.
5. **Indefinite bans** keep no fabricated TTL: `ban_chat_member` is called
   without `until_date`, durable result has `effect_indefinite=true`,
   `effect_until=null`, and the durable obligation has no expiry. Existing
   strict «За > Против», no hidden quorum/threshold, owner-free privilege,
   payment/entitlement idempotency and conflict/accumulation semantics remain.

### P0-B — shop reconciliation event-loop stall
Measured on base with a realistic DB (4000 delivered orders × 10 history events
× 10 idempotency rows, 80 executing orders/40 terminal) and 8 ticks with a
real concurrent `poll_answer` callback per tick:
- Base tick: median **331.4 ms**, max **363.2 ms**, **8230–8449 SQL
  statements/tick**, max loop gap **363.6 ms**, concurrent callback max
  **362.5 ms** (blocked by the synchronous tick).
- Root causes fixed: `active_slot_orders()` hydrated every delivered/active
  order with eager per-order history/idempotency N+1 queries; `reconcile_orders`
  then scanned all active orders synchronously on the event loop and queried
  votes per order.
- Candidate changes: batch hydration (2 chunked queries per page); targeted
  light projections; `executing_orders_page` over the additive
  `(status, order_id)` index; batched `latest_terminal_votes`; durable cursor in
  `shop_runtime_cursors` with wrap and no age cut/starvation; single-flight
  guard; heavy reconciliation offloaded to a worker thread; shop slot/execution
  maintenance uses light projections off-loop; worker/tick observability.
- Candidate same fixture: tick median **2.75 ms**, max **9.46 ms**, **67–68
  SQL statements/tick** (includes the concurrent callback), max loop gap
  **5.58 ms**, P99 **5.32 ms**, concurrent callback median **0.88 ms**, max
  **1.91 ms**; all 40 terminal executing orders delivered.

Raw comparable metrics, with command and per-tick metrics recorded:
`metrics_before_4e3eee74f.json`, `metrics_after.json`; script:
`scripts/benchmark_reconcile.py`. Commands used:
```
# base (base archive + copied script)
cd /tmp/opencode/p0ab-base && PYTHONPATH=. /scratch/oc-abvenv312/bin/python \
  benchmark_reconcile.py --label base --delivered 4000 --events 10 --idem 10 \
  --executing 80 --ticks 8
# candidate
cd /scratch/worktrees/b09e23f3a1543f6e/P0AB-DURABLE-MODERATION-RECONCILIATION-01 && \
  PYTHONPATH=. /scratch/oc-abvenv312/bin/python \
  evidence/p0ab-durable-moderation-reconciliation-01/scripts/benchmark_reconcile.py \
  --label candidate --delivered 4000 --events 10 --idem 10 --executing 80 --ticks 8
```

## Independent-review follow-up fixes

- **B1 — paid ambiguous → confirmed applied refund-attention resolved.** When
  Telegram times out/returns unknown, `_hold_unknown_moderation` still records
  a durable provisional attention marker for a paid order (never auto-refunded),
  but confirmed delivery now resolves all provisional `attention` ledger rows
  via `SQLiteShopStore.resolve_refund_attention` and `mark_delivered` clears
  `financial_state=REFUND_ATTENTION`/attention `RefundRecord` back to
  `STARS_PAID`/no refund in the same delivery transition. The
  `reconcile_orders` path uses the same `_complete_delivery` helper. A
  free/owner-free order is no longer cancelled while its outcome is merely
  unknown, so a later read-back proof delivers it normally without a refund or
  cancellation. Tests cover paid, free and owner-free ambiguous→applied,
  reconcile path, panel/status text, public result and no refund outbox.
- **B2 — generic `TelegramBadRequest` is permanent.** Classification is now
  exception-class driven: explicit network/server/retry/conflict classes stay
  ambiguous/retryable (`telegram_failed`), while every non-transient
  `TelegramBadRequest` is permanent. Known categories refine the reason
  (`chat_unavailable`, `target_not_member`, `message_already_deleted`,
  `bot_cannot_*`), and an unfamiliar BadRequest maps to canonical permanent
  reason `telegram_rejected` (added to `PERMANENT_TELEGRAM_FAILURE_REASONS` and
  `managed_directives.PERMANENT_MODERATION_REASONS`). A rejected effect settles
  as `EFFECT_FAILED`, fails the vote and refunds instead of remaining
  `EFFECT_UNKNOWN`/executing attention forever.
- **B3 — closed-poll update off loop and durably spooled.** The `poll` handler
  now offloads `record_poll_closed` to a thread. The store's
  `record_poll_closed_update` writes the closed snapshot atomically with vote
  lookup, and on SQLite lock conflict lazily spools it (with receipt instant)
  and retries; replay before tally/finalize handles both ballots and closed
  updates. Tests prove event-loop responsiveness and spool recovery under a held
  writer lock, restart before finalize, and closed snapshot use when `stopPoll`
  fails.
- **Nonblocking spool/benchmark fixes.** Corrupt `*.json` spool entries are
  quarantined as `*.corrupt` (preserved for diagnosis, not counted as pending),
  so they cannot block tallies forever. Replay uses `spool_on_lock=False` and a
  non-blocking lock probe, so a locked DB does not create duplicate spool files
  and 50 pending files return immediately instead of ~15 s/file. Spool metrics
  now count actual lock-spooled entries (clean writes create no file/counter);
  closed-update spool counters were added. Benchmark/test now launch a real
  `poll_answer` callback in the same loop turn as the heavy tick and record
  command, Python version, 8 ticks and per-tick metrics. Shop schema docstring
  now says revision 56, matching `SHOP_SCHEMA_VERSION`.

## Failpoint/acceptance matrix

All tests use isolated SQLite/stateful Telegram boundary; no production or live
test votes were created. Own test files:
`tests/test_p0ab_durable_moderation_recovery.py`,
`tests/test_p0ab_reconcile_performance.py`.

| ID | Evidence test(s) |
|---|---|
| A01 | `test_a01_a14_indefinite_ban_open_vote_survives_restart_before_vote`, `test_a01_indefinite_ban_telegram_call_has_no_fabricated_ttl` |
| A02 | `test_a02_votes_and_changes_survive_restart_without_loss` |
| A03 | `test_a03_duplicate_updates_and_callbacks_do_not_double_ballot`, `test_a03_ballot_outcome_is_typed_atomic_and_rejects_stale`, `test_p0a_poll_answer_survives_sqlite_lock_without_drop_or_inflate` |
| A04 | `test_a04_deadline_boundary_and_parallel_finalize_one_terminal_result` |
| A05 | `test_a05_downtime_past_deadline_with_all_llm_down_executes_once` |
| A06 | `test_a06_crash_after_decision_before_telegram_pending_resume_once`; existing `test_recovery_retries_approved_execution_after_restart` |
| A07 | `test_a07_telegram_applied_ban_response_lost_reconciles_once` |
| A08 | `test_a08_429_is_retryable_and_recovers_without_false_success`, `test_a08_permanent_forbidden_and_ambiguous_network_are_distinct`, `test_b2_generic_bad_request_is_permanent_refund_not_unknown`, `test_b2_classification_distinguishes_permanent_and_transient` |
| A09 | `test_a09_unpin_failure_keeps_effect_and_recovers_independently`, `test_a09_crash_after_effect_before_cleanup_recovers_ui_without_vote`, `test_a09_deleted_poll_message_unpin_failure_preserves_evidence` |
| A10 | `test_a10_microchat_same_strict_majority_no_hidden_quorum` (plus existing single-rule tests) |
| A11 | `test_a11_legitimate_unban_not_overwritten_by_delayed_old_ban` |
| A12 | `test_a12_mute_accumulates_and_repeat_indefinite_ban_has_no_effect`; existing `test_sequential_extensions_keep_every_purchased_hour`, `test_concurrent_extensions_are_serialized_per_resource` |
| A13 | `test_a13_owner_free_paid_order_and_repeat_payment_do_not_double` |
| A14 | `test_a14_active_indefinite_and_finite_obligations_survive_restart` |
| B01 | `test_b01_reconcile_bounded_page_cursor_and_batch_queries`, `test_b01_heavy_history_tick_does_not_stall_loop_or_callbacks`; before/after JSON with concurrent callback |
| F01 | `test_f01_redeploy_with_active_vote_preserves_accepted_state`, `test_f01_additive_schema_upgrade_preserves_active_vote_and_ids` (isolated stand only; production deploy not performed) |
| P0A lock | `test_p0a_poll_answer_survives_sqlite_lock_without_drop_or_inflate`, `test_p0a_spooled_poll_answer_recovers_after_restart_before_tally` |
| B1/B2/B3 follow-up | `test_b1_paid_ambiguous_applied_clears_attention_and_no_refund`, `test_b1_free_and_owner_free_ambiguous_applied_deliver_no_refund`, `test_b1_reconcile_orders_clears_paid_attention_on_delivery`, `test_b2_*`, `test_b3_closed_update_survives_lock_and_loop_stays_responsive`, `test_b3_closed_update_spool_replays_after_restart_before_finalize`, `test_b3_flush_quarantines_corrupt_and_never_duplicates_spool`, `test_b3_flush_under_long_lock_is_fast_with_many_spool_files` |

Final targeted run (command and full output in `tests-targeted.txt`): **405 passed**
in 66.32 s:
```
/scratch/oc-abvenv312/bin/python -m pytest \
  tests/test_p0ab_durable_moderation_recovery.py \
  tests/test_p0ab_reconcile_performance.py \
  tests/test_shop_vote_lifecycle.py tests/test_shop_vote_lifecycle_adaptive.py \
  tests/test_shop_vote_result_delivery.py tests/test_shop_vote_native_notification.py \
  tests/test_shop_vote_pin_gate.py tests/test_shop_vote_effects.py \
  tests/test_shop_vote_periodic_obligation.py tests/test_shop_vote_write_contention.py \
  tests/test_shop_vote_store.py tests/test_shop_single_rule_votes.py \
  tests/test_vote_simulation_acceptance.py tests/test_shop_durable.py \
  tests/test_moderation_production_fix.py tests/test_moderation_reservation_ownership.py \
  tests/test_shop_votes_handlers.py tests/test_shop_panel.py \
  tests/test_shop_release_258297.py tests/test_shop_release_258298.py \
  -q --disable-warnings
```
Broad/extras run (`tests-extras.txt`): **637 passed, 1 failed**, with the single
failure reproduced identically on untouched base `4e3eee74f` in the same file
combination:
`test_shop_ui_backend.py::test_shop_command_routes_to_native_panel`
(pre-existing cross-test order-state leak; passes alone and with `test_shop_web.py`
on both base and candidate). Earlier targeted moderation/shop run: **348 passed**
(`test_shop_moderation_intent.py`, `test_shop_moderation_intake.py`,
`test_moderation_production_fix.py`, `test_moderation_reservation_ownership.py`,
`test_moderation_admin_rights_01.py`, `test_moderation_reverse_independent_01.py`,
`test_shop_owner_free_privilege_01.py`, `test_shop_core.py`,
`test_shop_durable.py`). `compileall` and `git diff --check` passed before commit.
The previously noted pre-existing failure
`test_moderation_durable_slice_corrective::test_executor_never_sends_a_telegram_term_above_the_window`
was reproduced on base as well (fake `_Bot` lacks `get_chat_member`).

## Deployment gate and retained gaps

- **Schema:** additive shop schema revision 56; no global migration/user_version
  bump. `shop_runtime_cursors` and `idx_shop_orders_status_order` are created by
  existing idempotent `ensure_schema` store open; also verified on an upgraded
  pre-candidate DB with rows preserved. Code-only rollback is safe: old code
  ignores both.
- **Production active vote:** untouched by this task; fixed code preserves its
  IDs, absolute deadline, ballots, policy hash and order ledger (F01 isolated
  test). Orchestrator/DevOps must apply the §3.4 deployment gate and existing
  backup/rollback plan; this evidence is isolated-stand compatibility/recovery
  evidence, not a live production deploy.
- **Live F01:** not executed because this Builder assignment forbids production
  writes/restarts/deploy; run by authorized delivery/independent review lane
  when the active vote and safe window permit. Do not re-create/reset/extend the
  live vote; two ballots already missing from DB before this fix cannot be
  reconstructed from code.
- **Metrics scope:** benchmark is synthetic but representative (4000 delivered +
  80 executing + history/idempotency + real concurrent callback); production
  stack had 7.5 s lag. Candidate metrics were measured in this container on the
  candidate code commit; watchdog remains enabled and no threshold/log
  suppression was added. The base archive `/tmp/opencode/p0ab-base` was
  disposable and removed after comparison.
- **Retained files:** `identity.json`, `README.md`,
  `metrics_before_4e3eee74f.json`, `metrics_after.json`,
  `tests-targeted.txt`, `tests-extras.txt`,
  `scripts/benchmark_reconcile.py` (reproducible candidate-bound evidence).
