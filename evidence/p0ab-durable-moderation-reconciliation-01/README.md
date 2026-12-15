# P0AB — durable moderation reconciliation and shop stall fix

**Base:** `4e3eee74f12f699126854d752602b107262f3a1d` (production 2.58.350 code)
**Candidate code:** `a3bbe23e3a168ddcc09892b8bdf6cc843f6ff8bd`
**Branch:** `fix/p0ab-durable-moderation-2026-12-16`
**Runtime used:** `/scratch/oc-abvenv312/bin/python -m pytest` (Python 3.12)

No production writes, restarts, deploy, vote changes, version edits or AGENTS edits were made.
Production preflight findings from 21:23:48Z are used only as an isolated fixture requirement:
the live vote remains untouched; the two missing «За» ballots correlate with `database is
locked` + exhausted `BEGIN IMMEDIATE` retries, which the candidate now prevents for every
new PollAnswer.

## Root causes fixed

### P0-A — durable moderation
1. **Lost `poll_answer` on SQLite lock (confirmed in production preflight).** Ballot writes
   only retried the `BEGIN IMMEDIATE` three times and then raised; aiogram treats a failed
   handler as processed and the update is gone. Ballot intake is now off the event loop,
   retries lock contention without dropping the answer, and spools the received answer
   durably beside the DB before waiting. The spool preserves the original receipt timestamp,
   is replayed before tally/finalization, is idempotent, and is cleaned up after persistence.
   `busy_timeout` remains 5000 ms (not inflated; verified by test).
2. **Stale moderation execution could not recover.** Crash after decision/claim/pending marker
   or after Telegram applied the effect but before local commit left `executing` forever and
   recovery marked an attention failure instead of reconciling. Recovery now:
   - reconciles `unknown`/`pending`/`applied` journal states against actual Telegram state;
   - safely resumes only a proven pre-arm pending reservation (`arm_moderation_resource`
     happens immediately before the native call), including already-consumed same-operation
     usage; fences stale pending reservations;
   - never blind-retries an armed `unknown` reservation; ambiguous outcomes get a durable
     `execution_attention` marker with attempts/next retry;
   - classifies explicit Telegram 429 separately from permanent (403/BadRequest) and
     ambiguous network/5xx failures, with Retry-After delay and exactly-once recovery.
3. **UI/unpin notification was coupled to the effect.** Unpin/cleanup is now a durable
   `poll_cleanup` outbox in `result_json` claimed with token/lease and retried independently;
   crash after effect before cleanup recovers without re-running the vote; permanent
   deleted/inaccessible message errors are recorded and stop retry; transient/429 failures
   retry. Result composition has its own optional Writer deadline with deterministic factual
   fallback; effect events don't depend on LLM/embedding availability. Cleanup is committed
   before optional Writer announcement.
4. **Ballot boundary/duplicate races.** Ballot writes are one atomic transaction covering
   state check, duplicate/stale detection and upsert. Exact duplicate deliveries no longer
   move `updated_at` past `closes_at` (previously could turn an in-period vote into late/
   excluded); stale updates and late changes preserve the valid in-period ballot; duplicate
   callback/update/parallel finalize never double count or create a second terminal result.
   The previously broken `record_ballot_outcome`/`BallotOutcome` path now has a real atomic
   outcome implementation (previous base called a non-existent store method).
5. **Indefinite bans** keep no fabricated TTL: `ban_chat_member` is called without
   `until_date`, durable result has `effect_indefinite=true`, `effect_until=null`, and the
   durable obligation has no expiry. Existing strict «За > Против», no quorum/threshold,
   owner-free privilege, payment/entitlement idempotency and conflict/accumulation semantics
   are preserved and covered by tests.

### P0-B — shop reconciliation event-loop stall
Measured on base with a realistic DB (4000 delivered orders × 10 history events × 10
idempotency rows, 80 executing orders/40 terminal):
- `active_slot_orders()` hydrated **every** delivered/active order with 2 extra queries per
  order (N+1 full history/idempotency load) on every tick; `reconcile_orders` then queried
  votes per order and ran synchronously on the asyncio loop.
- Base tick: median **371.6 ms**, max **374.8 ms**, **8409–8419 SQL statements/tick**, loop
  gap **368.8 ms** at this fixture size (scaling linearly; production stack showed 7.5 s).
Candidate changes:
- `SQLiteShopStore` batch-hydrates history/idempotency in 2 chunked queries per page,
  provides targeted `orders_by_statuses`/`executing_orders_page(hydrate_meta=False)` and
  `active_slot_orders(hydrate_meta=False)` projections; write paths insert only new events/
  idempotency rows.
- `reconcile_orders` scans one bounded to the limit keyset page of `EXECUTING` orders from
  the additive `(status, order_id)` index, uses one batched `latest_terminal_votes` query,
  persists a durable cursor in `shop_runtime_cursors` (no age cut, no starvation), and is
  single-flight guarded. Heavy reconciliation runs in a worker thread (`asyncio.to_thread`)
  while vote intake/finalization remains on the event loop; vote handler ballot write is
  off-loop too.
- Shop slot port and execute-worker maintenance use targeted/light projections off-loop.
- Observability: per-tick/per-stage duration, batch/limit, scanned/settled, cursor before/
  after, SQL statement counts, lock wait/busy retries, ballot lock retries/spool counters,
  recovery progress; logged and exposed as `last_tick_metrics` / `_last_reconcile_metrics` /
  `_last_recovery_metrics`.
- Candidate same fixture: tick median **5.8 ms**, max **8.2 ms**, **60 SQL statements/tick**,
  max loop gap **5.9 ms**, P99 loop gap **5.7 ms**; concurrent vote callback/intake test
  stays below 1 s (measured in test).

Raw comparable metrics: `metrics_before_4e3eee74f.json`, `metrics_after.json`
(script: `scripts/benchmark_reconcile.py`).

## Failpoint/acceptance matrix

All tests use isolated SQLite/stateful Telegram boundary; no production or live test votes
were created. Own test files:
`tests/test_p0ab_durable_moderation_recovery.py`, `tests/test_p0ab_reconcile_performance.py`.

| ID | Evidence test(s) |
|---|---|
| A01 | `test_a01_a14_indefinite_ban_open_vote_survives_restart_before_vote`, `test_a01_indefinite_ban_telegram_call_has_no_fabricated_ttl` |
| A02 | `test_a02_votes_and_changes_survive_restart_without_loss` |
| A03 | `test_a03_duplicate_updates_and_callbacks_do_not_double_ballot`, `test_a03_ballot_outcome_is_typed_atomic_and_rejects_stale`, `test_p0a_poll_answer_survives_sqlite_lock_without_drop_or_inflate` |
| A04 | `test_a04_deadline_boundary_and_parallel_finalize_one_terminal_result` |
| A05 | `test_a05_downtime_past_deadline_with_all_llm_down_executes_once` |
| A06 | `test_a06_crash_after_decision_before_telegram_pending_resume_once`; existing `test_recovery_retries_approved_execution_after_restart` |
| A07 | `test_a07_telegram_applied_ban_response_lost_reconciles_once` |
| A08 | `test_a08_429_is_retryable_and_recovers_without_false_success`, `test_a08_permanent_forbidden_and_ambiguous_network_are_distinct` |
| A09 | `test_a09_unpin_failure_keeps_effect_and_recovers_independently`, `test_a09_crash_after_effect_before_cleanup_recovers_ui_without_vote`, `test_a09_deleted_poll_message_unpin_failure_preserves_evidence` |
| A10 | `test_a10_microchat_same_strict_majority_no_hidden_quorum` (plus existing single-rule tests) |
| A11 | `test_a11_legitimate_unban_not_overwritten_by_delayed_old_ban` |
| A12 | `test_a12_mute_accumulates_and_repeat_indefinite_ban_has_no_effect`; existing `test_sequential_extensions_keep_every_purchased_hour`, `test_concurrent_extensions_are_serialized_per_resource` |
| A13 | `test_a13_owner_free_paid_order_and_repeat_payment_do_not_double` |
| A14 | `test_a14_active_indefinite_and_finite_obligations_survive_restart` |
| B01 | `test_b01_reconcile_bounded_page_cursor_and_batch_queries`, `test_b01_heavy_history_tick_does_not_stall_loop_or_callbacks`; before/after JSON |
| F01 | `test_f01_redeploy_with_active_vote_preserves_accepted_state`, `test_f01_additive_schema_upgrade_preserves_active_vote_and_ids` (isolated stand only; production deploy not performed) |
| P0A lock | `test_p0a_poll_answer_survives_sqlite_lock_without_drop_or_inflate`, `test_p0a_spooled_poll_answer_recovers_after_restart_before_tally` |

Targeted run result: **317 passed** in 87.32s, command and output in
`tests-targeted.txt`:
```
/scratch/oc-abvenv312/bin/python -m pytest tests/test_p0ab_durable_moderation_recovery.py tests/test_p0ab_reconcile_performance.py tests/test_shop_vote_lifecycle.py tests/test_shop_vote_lifecycle_adaptive.py tests/test_shop_vote_result_delivery.py tests/test_shop_vote_native_notification.py tests/test_shop_vote_pin_gate.py tests/test_shop_vote_effects.py tests/test_shop_vote_periodic_obligation.py tests/test_shop_vote_write_contention.py tests/test_shop_vote_store.py tests/test_shop_single_rule_votes.py tests/test_vote_simulation_acceptance.py tests/test_shop_durable.py tests/test_moderation_production_fix.py tests/test_moderation_reservation_ownership.py -q
```
Additional affected checks executed: 77 passed (`test_shop_release_258297.py`,
`test_shop_release_258298.py`, `test_shop_votes_handlers.py`, `test_shop_panel.py`);
227 passed 1 pre-existing failure in `test_shop_core/claims_conflict/auction/natural_purchase/
durable/moderation_durable_slice`; 50 passed moderation admin rights/UX; 133 passed 1
pre-existing failure in the earlier moderation slice. The two baseline-identical failures
were reproduced on an untouched base archive (`4e3eee74f`):
- `test_moderation_durable_slice_corrective::test_executor_never_sends_a_telegram_term_above_the_window`
  (fake `_Bot` lacks `get_chat_member`; pre-existing) — not caused by this change;
- `test_moderation_interaction_live_230` latest two failures in this checkout (pre-existing
  baseline failures) — not caused by this change.

## Deployment gate and retained gaps

- **Schema:** additive shop schema revision 56; no global migration/user_version bump.
  `shop_runtime_cursors` and `idx_shop_orders_status_order` are created by existing
  idempotent `ensure_schema` store open (also verified on an upgraded pre-candidate DB with
  rows preserved). Code-only rollback is safe: old code ignores both.
- **Production active vote:** untouched by this task; fixed code preserves its IDs, absolute
  deadline, ballots, policy hash and order ledger (F01 isolated test). Orchestrator/DevOps
  must apply the §3.4 deployment gate and existing backup/rollback plan; this evidence is
  isolated-stand compatibility/recovery evidence, not a live production deploy.
- **Live F01:** not executed because this Builder assignment forbids production
  writes/restarts/deploy; run by authorized delivery/independent review lane when the active
  vote and safe window permit. Do not re-create/reset/extend the live vote; two ballots
  already missing from DB before this fix cannot be reconstructed from code.
- **Metrics scope:** benchmark is synthetic but representative (4000 delivered + 80
  executing + history/idempotency); production stack had 7.5 s lag. Candidate metrics were
  measured on this container; watchdog remains enabled and no threshold/log suppression was
  added.
- **Retained files:** `identity.json`, `README.md`, `metrics_before_4e3eee74f.json`,
  `metrics_after.json`, `tests-targeted.txt`, `scripts/benchmark_reconcile.py` (reproducible
  evidence). Temporary base archive and benchmark JSON copies under `/tmp/opencode` are
  removed after handoff.
