# FINDINGS — P0 vote integrity (2026-12-16)

## 1. Production state (read-only, 2026-12-16T03:53:18Z UTC)

- Vote `235506abaff844579b648dc51417decb` is `open`; order
  `ad403a76eb6b7b47a2e2425df4504098` is `executing`, product `moderation`,
  financial state `admin_bypass`, capability `ban`, `indefinite=true`.
- Window: `opens_at=1797358037` (`2026-12-15T18:07:17Z`),
  `closes_at=1797401237` (`2026-12-16T06:07:17Z`).
- Frozen policy schema 60, hash
  `sha256:053079b2f1148fd9eab2e4286f0a3e6602b568ebec606815b4ea9bce563209e8`:
  `quorum=0`, approval strictly greater (`1/2`, `strictly_greater`),
  decision mode `poll`, `single_rule=true`, `duration_seconds=43200`.
- Durable SQLite ballots: **12 FOR / 10 AGAINST / 1 retracted(empty)**
  = 23 rows, 22 period recorded. Canonical rows SHA256:
  `f9f629aaceb28fd8d25577e371b455ef118267fcd538afd6fceec53d98fcfb60`.
- Telegram native poll externally confirmed by owner/audit: **14 FOR / 10
  AGAINST, total 24** (2 FOR lost before P0AB; native count was not re-queried
  via API because Bot API has no non-mutating poll read method and `stopPoll`
  must not be called on the active production vote).
- Poll message `1283731` pinned (`pinned_message_id=1283731`), poll id
  `5262750125029070022`; no `.vote_spool` directory existed on production.

Both available tallies agree on the frozen decision rule: Telegram 14/10 and
verified durable 12/10 both approve (`FOR > AGAINST`). Current base code would
however fail the vote because `native_total=24 != len(counted)=22`.

## 2. Confirmed root cause: erroneous refusal of a legitimate approved outcome

At base `7a24af11b`, `services/shop_vote_lifecycle.py` `_finish_finalizing`
does:

1. only reads `poll.total_voter_count` and discards Telegram `Poll.options`
   voter counts (the closed-poll update handler also persisted only total);
2. if `native_total is not None and int(native_total) != len(counted)`:
   - v60: `_fail_undecidable(reason="incomplete_ballots")` →
     `VOTE_FAILED` + refund/attention lane, no moderation;
   - legacy: `_reject(reason="incomplete_ballots")`.

For the production shape (`24 != 22`), that unconditionally refuses to apply
the strict-majority result even though:
- verified durable period ballots already approve (12 > 10), and
- Telegram's closed poll option breakdown (14 > 10) also approves and shows
  the 2 missing ballots were FOR (removing them cannot turn approval into
  rejection).

Before the natural deadline, a hotfix containing this branch's reconciliation
is required: current production can end in `VOTE_FAILED incomplete_ballots`
(no ban / refund-attention) depending on whether `stopPoll` returns total 24 or
the closed-poll update snapshot is used at 06:07:17Z. Once terminal, a later
fix cannot re-run finalization automatically.

## 3. Universal safe fix implemented

No special case for any vote, no fabricated/added ballot rows, no changes to
deadline/order/payment/target/ACL/policy.

1. **Persist native option breakdown** (`native_options: [FOR, AGAINST]`) from
   Telegram `Poll.options[].voter_count` in:
   - `handlers/shop_votes.py` closed-poll update handler (`shop_vote_closed`);
   - `ShopVoteStore.record_poll_closed` / `record_poll_closed_update` and its
     durable spool payload;
   - lifecycle `record_poll_closed` wrapper and failed-`stopPoll` closed
     snapshot use;
   - `stopPoll` returned `Poll` already carries `options`.
2. **Reconcile mismatch against frozen conditions** in `_finish_finalizing`:
   - Period-counted durable ballots are still verified with the existing
     `_tally` (Telegram `getChatMember`, bot exclusion, join/leave rules).
   - Validate native options: sum must equal `native_total`, durable period
     option counts must not exceed native counts, and differences must equal
     `native_total - period_recorded`. A contradiction (e.g., native FOR <
     recorded FOR) fails closed.
   - Missing native ballots have unknown identities (Bot API exposes no voter
     list), so concurrency of eligibility is bounded:
     - with option counts: `missing_yes/no` are exact; each missing ballot may
       be eligible or not;
     - total-only snapshot: missing count bounds both choices.
   - Evaluate the frozen approval rule at worst case
     (`known_yes`, `known_no + max_missing_no`) and best case
     (`known_yes + max_missing_yes`, `known_no`):
     - both approve → reliably approved, proceed to terminal approval/execution;
     - neither approves → reliably rejected, proceed to rejection;
     - mixed → honest `VOTE_FAILED incomplete_ballots` (no effect, no invented
       outcome).
   - Result records verified `yes/no`, `native_total`, `native_options`,
     `native_missing_yes/no` (or `native_missing_bound`), `recorded`,
     `period_recorded`, `reconciled_from_native`, and `tally_source`.
   - `native_total is None` at/after deadline keeps existing
     `durable_period_ballots` contract; before deadline keeps durable grace wait.
   - Crash/restart/retry retains atomic single transition (`OPEN→FINALIZING→
     APPROVED→EXECUTING/EXECUTED`), so no double execution/refund.

Production shape result: known 12 FOR / 10 AGAINST, missing 2 FOR → worst case
12/10 approves, best 14/10 approves → `VOTE_EXECUTED`/ban applied once; result
reports verified 12/10 with native metadata 24 / [14,10] / missing [2,0].

## 4. Closing-path matrix (real store/lifecycle/grant/order code, simulated Telegram)

| Path | Result | Test |
|---|---|---|
| stopPoll closed total 24 options [14,10] (prod shape) | `VOTE_EXECUTED` once, ban applied | `test_production_shape_lost_two_yes_still_executes_approved` |
| restart immediately before deadline, prod shape | `VOTE_EXECUTED` once, no duplicate on second restart | `test_restart_immediately_before_deadline_executes_once` |
| closed update snapshot options + stopPoll fails | `VOTE_EXECUTED` via `closed_update`, options preserved | `test_closed_update_snapshot_options_survive_failed_stop_poll` |
| total-only snapshot 24 (no option split), prod shape | `VOTE_FAILED incomplete_ballots` ambiguous honest refusal | `test_total_only_snapshot_production_shape_is_ambiguous` |
| total-only clear margin | `VOTE_EXECUTED` via bounded confirmation | `test_total_only_clear_margin_still_confirms_via_bounds` |
| missing AGAINST could flip approval | `VOTE_FAILED incomplete_ballots` ambiguous | `test_lost_no_votes_could_flip_outcome_fails_honestly` |
| missing FOR but even best case rejects | `VOTE_REJECTED vote_not_passed` | `test_lost_yes_reliably_rejected_when_even_best_case_fails` |
| native option count contradicts durable ballots | `VOTE_FAILED incomplete_ballots` inconsistent | `test_native_option_contradiction_fails_closed` |
| repeat/revote/retract + lost native ballot | repeated votes last-wins, retracted excluded, lost counted via invariant | `test_revote_retract_and_lost_ballot_combination` |
| native_total absent / self-close at deadline | existing durable-period-ballots contract; executes once | existing `test_v60_self_close_without_total_approves_period_ballots` + grace test |
| poll `is_closed=False` at deadline | `VOTE_FAILED poll_not_closed` | `test_poll_not_closed_at_deadline_fails_undecidable` |
| stopPoll fails before deadline/grace | existing `poll_unavailable` / durable grace wait | existing lifecycle tests + `test_grace_waits_durably_before_deadline_for_closed_total` |
| new votes before deadline, late answer excluded | existing contract preserved | existing lifecycle/adaptive tests |
| restart during finalizing/recovery | existing single-transition/idempotent recovery | existing `test_v60_restart_during_finalize_tallies_once` |

## 5. Durable ballot spool audit and fixes

Findings on base:

1. **Write-ahead gap:** spool file was created only after SQLite raised lock
   error, i.e. after up to the configured busy wait; a crash during lock wait
   (or before DB call) lost the ballot despite Telegram having advanced the
   update offset.
2. **Acknowledgement ordering:** aiogram concurrent polling (`handle_as_tasks=
   True`) creates the handler task and immediately requests the next
   `getUpdates` with offset `update_id+1`; Telegram confirms the update before
   the handler's durable write finishes. A crash while the handler waits on
   SQLite loses an already-confirmed `poll_answer`.
3. **Directory fsync missing:** spool write fsynced the temporary file but not
   the parent directory after creation/rename; unlink/quarantine did not fsync
   directory entries. A power loss could lose the renamed entry.
4. **Spool failure path:** `_write_spool_entry` swallowed failures; a failure
   plus DB lock could leave the update neither spooled nor committed while
   aiogram had already confirmed it.

Fixes:

- `_spooled_write` now writes the durable spool entry **before** attempting
  the SQLite transaction; remove only after commit; replay remains idempotent
  (duplicate answer no double count; closed snapshot idempotent).
- `_write_spool_entry` fsyncs temp file, renames atomically, then fsyncs the
  spool directory; creates directory and fsyncs the parent when newly created;
  cleans temp on failure; `_remove_spooled_ballot` and quarantine fsync
  affected directories.
- Spool write failure is logged and never silently reports success: callers
  must obtain DB durability; with `retry_on_lock=False` the lock error
  propagates, with retry the handler stays unacknowledged until DB commit.
- New `services/telegram_update_gate.py` + `DurableUpdateDispatcher` (used in
  `bot.py`): `_listen_updates` does not advance the polling offset past
  `poll_answer`/`poll` until the handler calls `confirm(update_id, ok=True)`
  after the durable write (or explicit non-vote ignore). On a write exception
  the gate resolves `ok=False`; polling raises instead of acknowledging an
  unpersisted vote update, leaving it unconfirmed at Telegram for redelivery.
- Poll closed snapshot spool now preserves `native_options` across restart.

Tests added/updated cover write-ahead spool visibility while lock is held
before busy timeout, file+directory fsync ordering, failed rename cleanup,
spool failure without false success, crash before DB commit + restart replay,
closed-update option spool persistence, and polling offset withholding/failed
confirmation.

## 6. `memory.experience_archive_per_run_max` with budgets OFF

Finding: `archive_per_run_max()` was enforced unconditionally for both the
semantic history-tail budget (`semantic_history_rows_per_run()` returns the
same value) and `_archive_pass`'s per-run loop, even when the master switch
`flags.budgets_enabled=false` should disable budget enforcement. That imposed
an artificial cap (default 200, hot configurable) on historical processing.

Fix: `_semantic_pass` and `_archive_pass` now resolve
`budget_gate.budgets_enabled(None)`; when OFF, the history/archive cap is
removed (drain until work/error/provider-outage), while ON retains the existing
cap. `_archive_candidates` weighting still uses the configured nominal value
for direction scoring, not as a processing cap.

Tests (`tests/test_p0_experience_archive_cap_off.py`): with budgets OFF and cap
10, semantic history tail processed 30 rows and direct archive pass processed
all 35 rows with no cap counter; with budgets ON cap 10 still enforced.

## 7. Tests and inherited failures

See `tests.json`. New/updated P0 tests and all targeted vote/moderation/spool/
experience/memory suites pass (details in `tests.json`). `compileall` passes on
changed and test modules.

Two unrelated failures were observed in the available test environment:
- `test_schema_v46_additive_idempotent_and_after_v45` asserts migration head
  48 while base already has migration head 64 (untouched files; pre-existing).
- `test_summary_inc01_exit::test_aiogram_polling_stopped_gracefully_no_orphan_task`
  fails decoding the fake `/getMe` response because installed aiogram 3.34
  requires additional User fields missing in the test's stub (untouched test
  path / environment mismatch; not caused by this diff).

## 8. Deployment recommendation

- **Hotfix before 2026-12-16T06:07:17Z UTC** (naturally closing production
  vote). Cherry-pick the vote reconciliation commit (and ideally the spool/ack
  gate commit) onto `2.58.352-lp` / production branch, run focused tests, deploy
  with the normal reviewed workflow. Do not edit production vote/order or
  create synthetic votes.
- Without this deploy, production at deadline is at high risk of terminating
  the vote as `VOTE_FAILED incomplete_ballots` (no ban, refund-attention) due
  to 24 vs 22 mismatch.
- After deployment and after 06:07:17Z, observe natural finalization: expected
  approved outcome (verified 12/10, native 14/10), ban applied once, order
  delivered, pin/cleanup/notification per existing contract, no duplicate
  effect/refund. If new votes arrive before deadline they are naturally
  incorporated; the invariant logic still only confirms an outcome that no
  possible eligibility of lost ballots can alter.
- Experience archive-cap change is independent and may ship in the same
  release or after deadline; it does not affect the active vote.
- Gaps: native Telegram 14/10 not re-read via API (no non-mutating Bot API
  poll read; stopPoll must not be called early); production outcome after
  deadline not yet observed; live `Poll.options[].voter_count` presence in the
  deployed Telegram response relies on Bot API contract and simulated tests,
  with closed-update handler + stopPoll both persisting it when present.
