# FINDINGS — P0 vote integrity (2026-12-16, corrected after Reviewer)

## 1. Production state (read-only, 2026-12-16T03:53:18Z UTC)

- Vote `235506abaff844579b648dc51417decb` `open`; order
  `ad403a76eb6b7b47a2e2425df4504098` `executing`, product `moderation`,
  financial state `admin_bypass`, capability `ban`, `indefinite=true`.
- Window: `opens_at=1797358037` (`2026-12-15T18:07:17Z`),
  `closes_at=1797401237` (`2026-12-16T06:07:17Z`).
- Frozen policy schema 60, hash
  `sha256:053079b2f1148fd9eab2e4286f0a3e6602b568ebec606815b4ea9bce563209e8`:
  `quorum=0`, approval strictly greater (`1/2`, `strictly_greater`),
  `decision_mode=poll`, `single_rule=true`, `duration_seconds=43200`.
- Durable SQLite ballots: **12 FOR / 10 AGAINST / 1 retracted(empty)**
  = 23 rows, 22 period recorded. Canonical rows SHA256:
  `f9f629aaceb28fd8d25577e371b455ef118267fcd538afd6fceec53d98fcfb60`.
- Telegram native poll externally confirmed by owner/audit: **14 FOR / 10
  AGAINST, total 24** (2 FOR lost before P0AB; not re-queried via API because
  Bot API has no non-mutating poll read and `stopPoll` must not be called early).
- Poll message `1283731` pinned, poll id `5262750125029070022`; no spool dir.

## 2. Root cause and corrected safety conclusion

At base `7a24af11b`, `_finish_finalizing` only read `native_total` and discarded
`Poll.options`; any `native_total != len(counted)` failed as
`incomplete_ballots` (v60 `VOTE_FAILED` + refund/attention, legacy reject).

The first audit fix (commit `2057d771e`) persisted `native_options` and used
additive bounds treating known durable choices as guaranteed native votes and
unknown native voters as eligible. Independent Reviewer found two blocking
counterexamples:

1. **Lost revote masked by another lost ballot (strict majority quorum 0):**
   durable 11 FOR / 9 AGAINST (20), native 11 FOR / 10 AGAINST (21) from a lost
   revote X FOR→AGAINST plus a lost new ineligible FOR voter Y. Additive bounds
   `worst(11,10)` and `best(11,9)` falsely approved; actual eligible outcome is
   10 FOR / 10 AGAINST = tie reject.
2. **Legacy frozen quorum > 0:** durable 6 FOR / 4 AGAINST, quorum 11, lost
   native 1 FOR / 1 AGAINST (native 7/5 total 12). Corner bounds both met
   quorum+majority, but if lost ballots are ineligible the real total is
   10 < quorum → reject. Quorum participates opposite to majority margin.

Corrected principle implemented in this branch: **once ANY native/durable
count mismatch is observed, updates were lost**. Then:
- no recorded durable voter's choice is assumed retained (lost revote or
  retraction can change any known voter's current choice to either option or
  absence);
- no unknown native voter is assumed eligible (unknown user may be a left /
  nonmember / bot / excluded join etc.);
- known membership verification additionally cannot prove a durable voter is
  currently voting, so only invariant facts are:
  - current native option counts (or total if options unavailable) — current
    votes exist, identities/eligibility unknown;
  - frozen policy rule.

### Feasible set and bounds (proof)

For native option counts `N_yes, N_no` (sum = `N_total`):
- Any subset of native voters can be eligible, and any complementary subset
  ineligible: feasible eligible counts are
  `0 ≤ y ≤ N_yes`, `0 ≤ n ≤ N_no` (all combinations feasible: all native votes
  ineligible → (0,0); all eligible → (N_yes,N_no); intermediate subsets by
  choosing eligible/ineligible identities).
- For total-only snapshot `N_total`: feasible region is
  `y ≥ 0, n ≥ 0, y + n ≤ N_total` (options split arbitrary).
- For strict-majority (`single_rule` or frozen quorum ≤ 0): approval iff
  `y > n`. Because `(0,0)` is always feasible, rejection is always feasible.
  Approval is feasible iff some `y > n` is feasible, i.e. `N_yes > 0`
  (choose `(1,0)` when `N_yes≥1`; total-only `N_total>0` choose `(1,0)`).
  Therefore:
  - `N_yes > 0` (or unknown split with `N_total > 0`): both approve and reject
    feasible → **no invariant** → honest `_fail_undecidable("incomplete_ballots")`
    (VOTE_FAILED, no effect, no ban, refund-attention); **invariant approval is
    impossible once any native yes is possible**.
  - `N_yes == 0` (or total 0): eligible yes always 0 → approval impossible →
    **reliably reject** (VOTE_REJECTED), no effect/ban. Result marks
    `tally_verified=false, outcome_verified=true`; announces no invented split
    (`no=None`, no `"0 за / 0 против"`).
- For legacy frozen non-single-rule with quorum > 0 (or any non-strict-majority
  frozen row): no invariant is computed from aggregates; mismatch fails closed
  `VOTE_FAILED incomplete_ballots` (`reconciliation=legacy_quorum_mismatch_fail_closed`).
- Invalid native data (options sum != total, malformed record, options without
  total) fails closed `native_record_inconsistent`.
- Exact aggregate match (`native_total == period_recorded` and, when present,
  `native_options == period_counts`) keeps the normal verified durable `_tally`
  (membership getChatMember at tally, bots/leaves/join rules) unchanged.

### Production-shape outcome

Production durable 12 FOR / 10 AGAINST vs native 14 FOR / 10 AGAINST (total 24,
`N_yes=14 > 0`) is **not reliably confirmable** under the lost-update
adversarial model (14 native FOR could include/omit ineligible/revoted/
retracted voters). Correct safety behavior: **honest `VOTE_FAILED
incomplete_ballots`, no ban, refund-attention**, not execution. This matches the
owner rule «не исполнять модерацию без достоверного подтверждения».

## 3. Closing-path matrix (tests after correction)

| Path | Result | Test |
|---|---|---|
| producer shape, native 14/10 vs durable 12/10, stopPoll closed options | `VOTE_FAILED incomplete_ballots`, no ban | `test_production_shape_lost_two_yes_fails_closed_no_effect` |
| lost revote + lost new ineligible FOR (Reviewer #1, 11/9 vs 11/10) | `VOTE_FAILED incomplete_ballots`, no ban | `test_reviewer_counterexample_revote_masked_by_lost_ballot_fails_closed` |
| legacy quorum 11, durable 6/4, native 7/5 (Reviewer #2) | `VOTE_FAILED incomplete_ballots` legacy fail-closed | `test_legacy_quorum_mismatch_fails_closed_never_false_approve` |
| closed update snapshot native_options [14,10] + stopPoll fails | options persisted; `VOTE_FAILED`, no ban | `test_closed_update_snapshot_options_persist_and_fail_closed` |
| total-only snapshot total 24 (no option split) | `VOTE_FAILED incomplete_ballots` | `test_total_only_snapshot_production_shape_is_ambiguous` |
| total-only positive total clear margin | `VOTE_FAILED incomplete_ballots` (adversarial unknown eligibility) | `test_total_only_positive_total_fails_closed_under_adversarial_model` |
| native 0 FOR / 12 AGAINST vs durable 2/10 (same total 12) | reliably `VOTE_REJECTED`, no spend/ban, no invented numbers | `test_mismatch_with_zero_native_yes_is_reliably_rejected` |
| native total 0 vs durable 1 FOR | reliably `VOTE_REJECTED no_votes` | `test_mismatch_with_zero_native_total_is_reliably_no_votes` |
| native options sum != total | `VOTE_FAILED native_record_inconsistent` | `test_native_options_sum_mismatch_is_inconsistent_not_reconciled` |
| native option contradiction 11/12 vs durable 12/10 (total 23/24) | `VOTE_FAILED incomplete_ballots` | `test_native_option_contradiction_fails_closed` |
| matching revote/retract (no lost updates) | normal durable tally, executes once | `test_revote_retract_matching_native_tally_executes` |
| revote/retract + lost ballot mismatch | `VOTE_FAILED incomplete_ballots` | `test_revote_retract_with_lost_ballot_mismatch_fails_closed` |
| matching 12/10 total 22 + restart before deadline | normal tally executes once, no duplicate | `test_restart_immediately_before_deadline_matching_tally_executes_once` |
| native_total absent/self-close at deadline | existing `durable_period_ballots` contract | existing adaptive self-close tests + grace test |
| poll not closed / stopPoll unavailable before deadline / grace | existing honest fail/wait | existing lifecycle tests + `test_poll_not_closed_at_deadline_fails_undecidable`, `test_grace_waits_durably_before_deadline_for_closed_total` |
| poll-closed spool options across restart | options survive; mismatch fails closed | `test_poll_closed_spool_preserves_option_counts_across_restart` |

## 4. Durable ballot spool and update gate (unchanged from critical commit)

- Write-ahead spool before SQLite transaction/lock wait; fsync file + spool
  directory after rename; parent fsync on new dir; temp cleanup; quarantine
  fsync; replay idempotent; spool failure never returns success without DB
  commit.
- `services/telegram_update_gate.py` + `DurableUpdateDispatcher` in `bot.py`:
  polling offset is not advanced past `poll_answer`/`poll` until handler
  confirms durable write; failure refuses acknowledgement (redelivery).
- Tests preserved: write-ahead visibility under lock, fsync order, failed rename
  cleanup, spool failure/no false success, crash before commit/restart replay,
  polling gate withholding/failed confirmation, handler native_options forwarding.

## 5. `memory.experience_archive_per_run_max` with budgets OFF

Finding/fix preserved on this branch commit `9553a07ea`: when
`flags.budgets_enabled=false`, history-tail and archive passes no longer enforce
`memory.experience_archive_per_run_max`; budgets ON retains cap. Tests
`test_p0_experience_archive_cap_off.py` (2 passed).

## 6. Tests (fix branch)

See `tests.json`. Key runs: `test_p0_vote_integrity_audit_01.py` 24 passed;
combined lifecycle/adaptive/handlers/single-rule 136 passed; P0AB/spool/effects
95 passed. `compileall` and `git diff --check` pass. Two unrelated inherited
environment/base failures remain noted (`test_schema_v46...` migration head,
`test_summary_inc01_exit` fake getMe fields).

## 7. Deployment recommendation

- Hotfix release branch `release/2.58.352-p0-vote-hotfix` includes this
  corrected commit (cherry-picked) on 2.58.352; deploy before
  `2026-12-16T06:07:17Z` through existing reviewed workflow.
- Under the corrected safety model production shape will terminate as
  `VOTE_FAILED incomplete_ballots` (no ban, refund-attention) rather than
  falsely executing. This is the required honest non-execution when exact
  outcome cannot be confirmed from available Telegram data.
- After natural deadline verify actual terminal state, no ban, notification,
  order/refund/attention ledger, pin/cleanup, and no duplicate effects/refunds.
- Gaps: native 14/10 not re-read via API (no non-mutating method); actual
  production outcome after deadline not yet observed; live Telegram
  `Poll.options[].voter_count` relies on Bot API contract + simulated tests.
