# Shop tests baseline triage — SHOP-TESTS-BASELINE-TRIAGE-01

**Base candidate:** `release-2-58-313` = `5cf0daa8a` (deployment report tip; product freeze `fb901819e`).
**Branch / worktree:** `fix/shop-tests-baseline-triage-01` /
`WorkspaceData/worktrees/c742e4de9e92c489/SHOP-TESTS-BASELINE-TRIAGE-01`.
**Scope:** test-only. No production file changed; `services/managed_directives.py`
and `services/shop_catalog.py` were not touched.
**No** test deleted, skipped, x-failed or weakened; no live Telegram/Stars, no
deploy, no arbitrary timer.

**Correction (2026-12-06):** independent review found a **second stale file**,
`tests/test_shop_vote_effects.py`, which still held a fixed calendar `NOW` and
had no `grant_clock`. Its 24 h term expired at `2026-12-05 12:00Z`, so on
2026-12-06 eight of its tests failed with `grant_unavailable`. The earlier
"1232 passed" broad result was therefore time-dependent and did **not** remain
true; §1.1 and §5.1 record the re-measurement and the fix.

## 1. Result in numbers

| Run | Before (`5cf0daa8a`) | After |
|---|---|---|
| `tests/test_shop_personality_task_effects.py` + `tests/test_shop_task_delivery_state.py` | **31 failed, 39 passed** (23 + 8, exactly as reported) | **70 passed, 0 failed** |
| `tests/test_exec_interval_grant_2026_12_04.py` + `tests/test_interval_term_2026_12_04.py` | **7 failed, 2 passed** | **9 passed, 0 failed** |
| Broad: all `tests/test_shop_*.py` + `tests/test_free_task_*.py` + the 3 interval/plan files (48 files, 1232 tests) | **38 failed, 1194 passed** | **1232 passed, 0 failed** (measured 2026-12-05, before the second fixture's own expiry — see §1.1) |

Both original "before" runs were executed in a detached worktree at the exact
base `5cf0daa8a`, not inferred. The broad run includes every
`tests/test_shop_*.py` file.

### 1.1 Second round — review-found `test_shop_vote_effects.py`

Independent review proved that wrapping the file's `_paid_job` in
`grant_clock(t.NOW)` makes the suite pass. The branch tip before this
correction was `11b8c1ea0`; re-measurement on 2026-12-06 gave:

| Run | Before (`11b8c1ea0`) | After |
|---|---|---|
| `tests/test_shop_vote_effects.py` | **8 failed, 1 passed** | **9 passed, 0 failed** |
| Same 48-file set as above (1232 tests, identical IDs) | **8 failed, 1224 passed** | **1232 passed, 0 failed** |

The eight failures were the only status changes; the other 1224 test IDs were
already green and stayed green. No test was deselected, skipped or added to
reach 1232.

## 2. Root cause

The 38 first-round baseline failures are fixture-staleness, class **(a)**. The
eight additional failures in the second round (§1.1) are the same class.

`tests/test_shop_personality_task_effects.py` pinned the whole shop calendar to
`NOW = 2026-12-04 12:00Z`, while the production grant seam
`services.action_grants._now()` reads the real wall clock. On 2026-12-06 every
grant issued with `expires_at = NOW + duration` was already expired at issue
time:

```
tests/test_shop_personality_task_effects.py:192:
    grant_id = await self.grants.issue_for_order(current)
    assert grant_id        # None — action_grants rejected an expired grant
```

Every failure in the two named suites and in the interval suites terminated at
this same assertion (`test_shop_task_delivery_state.py:40` is its `_task_order`
wrapper, which calls the same `Stack.order`). The refund/interval/cancel
assertions after that line were never reached, so they were not independently
broken.

Two personality tests exposed a **second** wall-clock reader after the grant
clock was fixed: `services.shop_personality_session.active_personality()` (used
by `prompt_composer.resolve_core_ref`) compares the overlay `expires_at` with
`time.time()`. With a fixed 2026-12-04 anchor the paid overlay was already
expired for the reader. `test_personality_purchase_applies_effective_core_and_restores`
and `test_personality_effect_runs_through_real_worker` therefore failed with
`core.source == "default"` instead of `"temporary"`. This is still fixture
staleness, not product behaviour: the reader correctly ignores an expired
overlay.

The same class-(a) staleness affected **`tests/test_shop_vote_effects.py`**
(review finding, 2026-12-06). That file keeps `NOW = 2026-12-04 12:00Z` and
creates paid jobs with `duration_seconds=86400`, so the grant expires at
`2026-12-05 12:00Z`. It had no `grant_clock`; after that instant
`handle_successful_payment` returned `enqueued=False,
reason='grant_unavailable'` at `_paid_job` (`:213`), before the worker's
`executed` assertions. It was green during the earlier broad run and failed the
next day, which is exactly why the review — not the original run — caught it.
The fixed calendar itself is intentional (all order/term assertions are relative
to it); only the grant wall-clock seam was missing.

No product defect was found. Specifically, money/refund, interval continuation
and message-volume semantics are correct once the clock is simulated; see §4.

## 3. Fix (test-only)

1. **`tests/test_shop_personality_task_effects.py`**
   - `NOW` is now clock-relative:
     `NOW = datetime.now(timezone.utc).replace(microsecond=0)` (was the fixed
     2026-12-04 instant).
   - Added the existing `tests/support/grant_clock.py` seam as an autouse
     fixture: `with grant_clock(NOW): yield`. Issuance, consumption and expiry
     checks now observe the same instant as the order/quote/directive
     timestamps. No grant logic changed.
2. **`tests/test_shop_task_delivery_state.py`**
   - Same autouse `grant_clock(NOW)` fixture; it imports `NOW` from the
     personality module.
3. **`tests/test_exec_interval_grant_2026_12_04.py`** and
   **`tests/test_interval_term_2026_12_04.py`**
   - Same autouse `grant_clock(NOW)` fixture. These files intentionally exercise
     a later directive-creation instant (`ACTIVATION_TS + LAG_SECONDS`) and a
     schedule-derived grant extension; only the wall-clock seam is pinned to
     the order anchor, while `run_due(now=...)` and `TaskEffect` keep their
     explicit simulated instants. Their grant/directive-term assertions are
     untouched.
4. **`tests/test_shop_vote_effects.py`** (second round, after review)
   - `NOW` stays the fixed `2026-12-04 12:00Z` because every order/term
     timestamp in the file is asserted relative to it.
   - Added the same autouse fixture: `with grant_clock(NOW): yield`. Payment
     enqueue, grant consumption and expiry now read the same instant as the
     order calendar. `CLOCK` (vote-poll/session clock, `1_800_000_000`) is left
     untouched, as is every assertion.

`git diff --stat` vs `5cf0daa8a` (tests only): 5 test files, +63/−1. No
production source touched.

## 4. Requested special investigations

### interval_grant / interval_term
Before the clock fix the failure was at order→grant issuance
(`assert grant_id`), not at interval execution. After pinning the grant clock,
all assertions run unchanged and pass, including:

- `directive.expires_at == creation_ts + N * PERIOD` (term covers the last
  requested slot, not the shorter activation-based quote bound);
- `grant.expires_at >= last_slot` after the schedule-derived extension;
- exactly `N` deliveries, final `COMPLETED`, order `DELIVERED`;
- `until` / `max_runs` / non-interval `at` semantics unchanged.

Conclusion: interval continuation and grant-window extension are **not** wrong;
the baseline was an expired-grant fixture.

### failed_part / refund
- `tests/test_managed_directives_full_sequence_2026_12_04.py::test_failed_part_is_honest_unknown_with_refund_path`
  passes on the base and after the change (18/18 in that file). It proves the
  partial delivery stays `outcome_unknown`, the order becomes
  `FAILED` + `REFUND_ATTENTION`, and a durable `refund.status == "attention"` is
  recorded; a replay does not duplicate anything.
- The 8 `test_shop_task_delivery_state.py` refund/unknown/expiry tests failed
  only at their `Stack.order` grant assertion. Once issuance works, their real
  assertions execute and pass, including paid-task `FAILED` + `REFUND_PENDING`,
  unknown-outcome `REFUND_ATTENTION`, no auto-refund on unknown, and
  expiry-before-execution refunding without running a step.
- `tests/test_shop_auction.py` refund idempotency and `tests/test_shop_web.py`
  admin-refund tests are already green in the broad run.

Conclusion: no missing refund, wrong financial state or double-charge path was
found. Money assertions are real and pass.

### preview_message_volume
`tests/test_managed_directives_full_sequence_2026_12_04.py::test_shop_preview_discloses_planned_message_volume`
passes on the base and after the change: a 50-part `deliver` plan is reported
as `message_count == 50`, while a single-message plan has no `message_count`
key. `test_compiler_keeps_a_large_deliver_list` also keeps all 200 parts. No
silent message-volume cap or delivery loss was found.

## 5. Failure table (base `5cf0daa8a`)

Class (a) = stale test fixture; all rows are fixed in this branch.

| Test | Class | Evidence | Action |
|---|---|---|---|
| `test_shop_personality_task_effects.py::test_personality_purchase_applies_effective_core_and_restores` | a | `grant_id=None` at `:192`; after clock pin overlay reader also saw expired fixed `expires_at` | fixed: clock-relative `NOW` + `grant_clock(NOW)` |
| `test_shop_personality_task_effects.py::test_personality_admin_cancel_restores_and_restart_is_idempotent` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_rejects_targetless_or_unpaid_order` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_term_starts_at_activation_not_quote_freeze` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_slot_covers_activation_term` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_without_description_fails_before_side_effects` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_maintenance_clears_on_expiry_and_stop` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_maintenance_cleans_overlay_of_completed_session` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_maintenance_active_not_starved_by_completed_backlog` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_global_emergency_stop_restores_core` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_users_are_isolated` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_cancel_reports_failure_while_overlay_survives` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_cancel_between_apply_and_delivery_clears_overlay` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_grant_term_anchored_at_confirmed_payment_not_quote` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_grants_include_managed_directive_capability` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_effect_runs_through_real_worker` | a | `grant_id=None` at `:192`; then overlay reader saw expired fixed `expires_at` | fixed: clock-relative `NOW` + `grant_clock(NOW)` |
| `test_shop_personality_task_effects.py::test_worker_cancels_personality_when_cancel_lands_in_checkpoint` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_worker_cancels_personality_with_205_historical_directives` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_cancel_clears_overlay_without_directive_row` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_cancel_without_directive_never_claims_failed_clear` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_preview_is_human_readable` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_personality_saved_price_is_used_and_applied` | a | same grant expiry at `:192` | same |
| `test_shop_personality_task_effects.py::test_task_plan_default_expiry_starts_at_activation` | a | same grant expiry at `:192` | same |
| `test_shop_task_delivery_state.py::test_failed_directive_refunds_paid_task` | a | `_task_order` → `Stack.order`, `grant_id=None` at `:40`/`:192` | fixed: `grant_clock(NOW)` autouse fixture |
| `test_shop_task_delivery_state.py::test_unknown_outcome_is_attention_not_auto_refund` | a | same | same |
| `test_shop_task_delivery_state.py::test_step_outcome_unknown_maps_to_attention` | a | same | same |
| `test_shop_task_delivery_state.py::test_unknown_step_without_stop_on_failure_is_attention_not_refund` | a | same | same |
| `test_shop_task_delivery_state.py::test_expired_before_execution_refunds_and_runs_nothing` | a | same | same |
| `test_shop_task_delivery_state.py::test_multi_step_emergency_stop_between_steps_is_not_delivery` | a | same | same |
| `test_shop_task_delivery_state.py::test_failed_deliver_with_stop_on_failure_false_is_refunded` | a | same | same |
| `test_shop_task_delivery_state.py::test_permanent_delivery_record_failure_is_attention` | a | same | same |
| `test_exec_interval_grant_2026_12_04.py::test_interval_task_delivers_exactly_all_scheduled_runs` | a | `Stack.order` grant issuance, `grant_id=None` | fixed: `grant_clock(NOW)` autouse fixture |
| `test_interval_term_2026_12_04.py::test_short_quoted_term_still_delivers_every_requested_run` | a | same | same |
| `test_interval_term_2026_12_04.py::test_three_run_schedule_still_delivers_three_of_three` | a | same | same |
| `test_interval_term_2026_12_04.py::test_until_earlier_than_run_span_stops_at_until` | a | same | same |
| `test_interval_term_2026_12_04.py::test_skipped_requested_run_is_honest_failure_not_delivered` | a | same | same |
| `test_interval_term_2026_12_04.py::test_interval_without_max_runs_keeps_term_unchanged` | a | same | same |
| `test_interval_term_2026_12_04.py::test_non_interval_at_term_is_unchanged` | a | same | same |

### 5.1 Review-found second file (`11b8c1ea0`, 2026-12-06)

All rows are the same class (a): fixed order calendar without the grant clock.
They were green in the 2026-12-05 broad run (before their own grant-expiry
boundary) and failed after `2026-12-05 12:00Z`.

| Test | Class | Failing point | Action |
|---|---|---|---|
| `test_shop_vote_effects.py::test_paid_moderation_order_publishes_poll_via_existing_worker` | a | `_paid_job` → `paid.enqueued is True` (`:213`), reason `grant_unavailable` | fixed: autouse `grant_clock(NOW)` |
| `test_shop_vote_effects.py::test_pending_poll_order_is_not_orphan_swept_before_vote` | a | same `:213` | same |
| `test_shop_vote_effects.py::test_pending_resume_with_open_vote_returns_pending` | a | same `:213` | same |
| `test_shop_vote_effects.py::test_pending_resume_with_unconfirmed_publish_is_unknown` | a | same `:213` | same |
| `test_shop_vote_effects.py::test_free_moderation_order_needs_no_invoice_or_secret` | a | worker `results[0].executed is True` (`:354`) | same |
| `test_shop_vote_effects.py::test_personality_vote_order_publishes_separate_poll` | a | worker `results[0].executed is True` (`:374`) | same |
| `test_shop_vote_effects.py::test_protected_target_fails_order_and_refunds` | a | same `:213` | same |
| `test_shop_vote_effects.py::test_emergency_stop_blocks_publication_and_refunds` | a | same `:213` | same |

Observed evidence: no assertion was relaxed; the eight IDs above moved from
FAILED to PASSED, and `test_handler_replay_resume_and_authorization_guards`
(the file's ninth test, free path) stayed PASSED throughout.

## 6. Verification commands

Executed on 2026-12-06 with the repository venv
(`C:/Code/Python/adminbot/.venv/Scripts/python.exe`), cwd =
this worktree, `-p no:cacheprovider`, no `-k`, no skip/xfail flags.

```
python -m pytest tests/test_shop_personality_task_effects.py \
  tests/test_shop_task_delivery_state.py -q
# before (5cf0daa8a): 31 failed, 39 passed
# after:             70 passed

python -m pytest tests/test_exec_interval_grant_2026_12_04.py \
  tests/test_interval_term_2026_12_04.py -q
# before (5cf0daa8a): 7 failed, 2 passed
# after:             9 passed

python -m pytest tests/test_managed_directives_full_sequence_2026_12_04.py -q
# 18 passed (failed_part, refund and preview_message_volume included)

# second round — exact before/after on the review-found file
python -m pytest tests/test_shop_vote_effects.py -q
# before (11b8c1ea0): 8 failed, 1 passed
# after:              9 passed

# 48 files: all tests/test_shop_*.py (43), all tests/test_free_task_*.py (2),
# test_exec_interval_grant_2026_12_04.py, test_interval_term_2026_12_04.py,
# test_lp_plan_interval_form_2026_12_05.py
$files = @()
$files += Get-ChildItem tests -Filter "test_shop_*.py" |
  ForEach-Object { "tests/" + $_.Name }
$files += Get-ChildItem tests -Filter "test_free_task_*.py" |
  ForEach-Object { "tests/" + $_.Name }
$files += @(
  "tests/test_exec_interval_grant_2026_12_04.py",
  "tests/test_interval_term_2026_12_04.py",
  "tests/test_lp_plan_interval_form_2026_12_05.py")
python -m pytest @files -q
# before, same branch tip 11b8c1ea0 and same 48 files:
#   8 failed, 1224 passed  (only test_shop_vote_effects.py failures)
# after:
#   1232 passed, 0 failed
```

Test-ID invariant: both broad runs collected 1232 tests from the identical
48-file list; the eight `test_shop_vote_effects.py` IDs are the only ones whose
status changed (FAILED → PASSED). No ID disappeared and no new test was added to
inflate the count.

Notes / limits: the environment's aiosqlite emits a pre-existing
`closed N leaked aiosqlite connection(s)` warning at interpreter exit; it does
not mark any test failed. A first broad after-run hit the Windows temp disk
limit (`database or disk is full`); the stale pytest temp tree created by earlier
runs was removed and the clean rerun passed. PowerShell reports exit code 1 for
pytest's stderr warning on this host even with a green summary; the pytest
summary line is the authoritative result and shows 0 failures. The remaining
fixed-calendar shop fixtures were audited: those that use real
`ActionGrantsPort` now all install `grant_clock`
(`test_shop_personality_task_effects.py`, `test_shop_task_delivery_state.py`,
`test_shop_union_grants.py`, `test_shop_vote_effects.py`,
`test_exec_interval_grant_2026_12_04.py`, `test_interval_term_2026_12_04.py`,
plus the explicit block in `test_shop_durable.py`); the others either use fake
grant ports or pass explicit `now=` values, and all 48 files are green.

## 7. Real defects / excluded files

None found. There is no evidence of wrong interval behaviour, lost message
volume, missing refund, non-idempotent refund or charge. Consequently there is
no finding to queue for `MODERATION-INTERACTION-CORE-01` or
`SHOP-DYNAMIC-CATALOG-CORE-01`, and `services/managed_directives.py` /
`services/shop_catalog.py` were not edited.

Residual risk: `NOW` is captured at test-module import. Every affected paid
term is 60 s–3600 s, far longer than the suite runtime, and the grant seam is
pinned to the same instant. The original 2026-12-05 broad run showed that a
fixed calendar without the grant seam can stay green only until its own expiry
boundary; therefore any test module that keeps a fixed `NOW` **and** issues real
grants must install `grant_clock(NOW)` (or advance the existing clock dict) — the
2026-12-06 audit above found none remaining. If a future test needs to cross a
multi-hour boundary it should advance the existing `grant_clock` dict rather than
reintroduce a past calendar constant.
