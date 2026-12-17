# Independent review — P0-VOTE-SELFCLOSE-OUTCOME-FIX-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d826152d0ffeYujOTC9cF5Q83Q` (2026-12-16).

## Verdict: APPROVED / READY_TO_SHIP

**Exact candidate:** `2da21ea8e4c5c1171c3223e174e96340d8fbce1a`
**Base:** `5dbc7c410`; branch `release/2.58.353-lp`
**Reviewed evidence HEAD:** `3c98a698ec87cb8d6e20e5c07968435db1f4c7aa`
**Recommended `review_ref`:** `evidence/p0-vote-selfclose-outcome-fix-01/REVIEW.md`

## Verified independently

- Root cause: `durable_capture="write_ahead_spool_v1"` marker written only on
  new poll publication in immutable intent; self-close without native snapshot
  trusts `durable_period_ballots` only for marked polls; pre-marker/legacy
  fail-closed via `_fail_undecidable(VOTE_FAILED, incomplete_ballots)` without
  approved/effect/ban, grant revoked/refund/cleanup correct; no special IDs;
  exact/mismatch fail-closed bounds preserved.
- Races: row reread after `_stop_poll` catches closed-update race;
  `_write_poll_closed_tx` ignores terminal/duplicate/late updates; CAS
  transitions/test confirm no double finalize/events.
- Execution: all permanent errors incl. `target:target_not_member` go through
  `_fail_execution` (CAS failed, revoke grant, cleanup, release reservation,
  cancel/refund, truthful public result); `_fail_undecidable`/`_expire_proposal`
  revoke grant; `_result_facts` returns `execution_failed`/`cancelled` without
  "waiting execution"; `_pending_result` preserves `public_result.sent`;
  `_announce_terminal` edits sent message in-place without duplicate; Writer
  receives factual state without Law14 filters.
- Tests/evidence: 7 new production-shape tests; vote suite 347 passed; law13
  result/intent 89 passed +1 known stale panel test (`services/shop_panel.py`
  unchanged); prompt audit12; compile/diff exit0; SHA present; no secrets; no
  test weakening.

## Nonblocking limitations

- Production not deployed; real Telegram sends not performed; historical
  production vote/order/message 1284361 untouched; separately applied ban is
  outside this code review.
- Hotfix branch port to production and production restoration pending separate
  step.
- Real production-model Writer not called; public text covered by server facts/
  fallback; UI/render unchanged.

## Russian outcome

Исправление закрывает производственную причину самозакрытия опроса и
рассогласования ошибок исполнения; доказательства и тесты соответствуют
задаче, блокирующих замечаний нет. Нужен отдельный шаг доставки на production
и отдельное применение ранее назначенного бана (фактически применён отдельно).
