# Independent review — P0AB-DURABLE-MODERATION-RECONCILIATION-01 (final)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d842dc561ffeUZaQzSKyZx66oM` (2026-12-16). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-p0ab` at evidence HEAD
> `e979da71a323cdcd779489231adcd8b353da5ed4`.

## Verdict: APPROVED — READY_TO_SHIP

**Exact product candidate:** `dc2a248e32d96f87424ed1ec40a687b335ff1bc8`
(branch `fix/p0ab-durable-moderation-2026-12-16`, base
`4e3eee74f12f699126854d752602b107262f3a1d`)
**Reviewed evidence HEAD:** `e979da71a323cdcd779489231adcd8b353da5ed4`
**Recommended `review_ref`:** `evidence/p0ab-durable-moderation-reconciliation-01/REVIEW.md`
**Bindings checked:** `identity.json` matches exact candidate; retained evidence
paths present under `evidence/p0ab-durable-moderation-reconciliation-01/`.

## Blocking findings

None. B1, B2 and B3 closed in active code and covered by retained
candidate-bound tests.

- **B1 closed:** `_complete_delivery` resolves provisional attention via
  `resolve_refund_attention`; `mark_delivered` atomically clears order
  attention/refund back to `STARS_PAID`; `reconcile_orders` uses same helper;
  free/owner-free ambiguous outcomes no longer cancelled and deliver without
  refund; provisional attention is non-outbox; panel/public result no longer
  report manual-refund state. Verified by
  `test_b1_paid_ambiguous_applied_clears_attention_and_no_refund`,
  `test_b1_free_and_owner_free_ambiguous_applied_deliver_no_refund`,
  `test_b1_reconcile_orders_clears_paid_attention_on_delivery`.
- **B2 closed:** exception-class-first classification keeps network/server/
  retry/conflict ambiguous/retryable; non-transient `TelegramBadRequest`
  (including unknown -> `telegram_rejected`) is permanent; permanent failures
  settle effect `EFFECT_FAILED`, vote `VOTE_FAILED`, refund pending instead of
  eternal unknown/attention. Branch order covers conflict/retry-after before
  BadRequest. Verified by `test_b2_*` + existing classification tests.
- **B3 closed:** closed-poll handler off-loop via `asyncio.to_thread`;
  `record_poll_closed_update` atomically resolves poll_id + writes closed
  snapshot, lazily spools under lock with receipt instant, replays before
  tally/finalize; corrupt `.json` quarantined; replay uses
  `spool_on_lock=False`/non-blocking probe; no duplicate spool; closed metrics
  present; stopPoll failure uses closed snapshot. Verified by `test_b3_*`.
- **Prior invariants preserved:** spooled `poll_answer`, absolute deadline,
  strict «За > Против» no quorum, indefinite ban without fabricated TTL,
  LLM-independent deterministic fallback, durable cleanup/result outboxes,
  conflicts, owner-free, crash recovery and additive schema v56 with unchanged
  global `user_version`; F01 isolated migration/redeploy tests pass. Removed
  `RESULT_WRITER_DEADLINE_SECONDS`; cleanup precedes optional Writer.
- **Metrics match reported artifacts:** base tick median 331.4 ms/max 363.2 ms/
  SQL 8230–8449/loop gap 363.6 ms/callback max 362.5 ms; candidate tick median
  2.75 ms/max 9.46 ms/SQL 67–68/loop gap 5.58 ms/P99 5.32 ms/callback median
  0.88 ms/max 1.91 ms/40 delivered. Command, Python 3.12.16, 8 ticks, per-tick
  metrics and concurrent callback same loop-turn recorded.
- **Tests retained:** targeted **405 passed** (`tests-targeted.txt`); extras
  **637 passed, 1 failed** (`tests-extras.txt`) with failure isolated to
  pre-existing cross-test state leak
  `test_shop_ui_backend::test_shop_command_routes_to_native_panel`.
- **UI/copy:** no rendered web/layout change. Affected Telegram panel/public-
  result copy truthfulness checked in stateful tests; no material misleading
  visual/copy defect.

## Nonblocking gaps / notes

- Reviewer read-only: tests/benchmark not independently rerun here; verdict
  based on direct code inspection and retained artifacts bound to exact
  candidate.
- Baseline reproduction of single extras failure documented in README prose
  only; no separate base log retained; outside changed contracts, not candidate
  regression.
- B2 tests do not explicitly assert `TelegramConflictError`/
  `TelegramServerError`, though code classifies both retryable before
  `TelegramBadRequest`; optional regression.
- Early idempotent `_complete_delivery` branch for already-`DELIVERED` order
  resolves ledger attention but does not rewrite order-level
  `REFUND_ATTENTION`/refund; new transitions cannot create that state and no
  legacy such rows evidenced.
- Production untouched; live deploy/F01 on production pending by design; two
  previously lost votes remain unrecoverable.

## Russian outcome

Исправления B1/B2/B3 закрывают все блокеры; подтверждённых материальных
дефектов и регрессий нет. Рекомендую `READY_TO_SHIP` для точного кандидата
`dc2a248e32d96f87424ed1ec40a687b335ff1bc8`; production-доставка и live-F01
остаются отдельным штатным шагом.
