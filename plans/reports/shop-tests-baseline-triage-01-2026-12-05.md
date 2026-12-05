# Shop tests baseline triage — SHOP-TESTS-BASELINE-TRIAGE-01

**Base candidate:** `release-2-58-313` = `5cf0daa8a` (deployment report tip; product freeze `fb901819e`).
**Branch / worktree:** `fix/shop-tests-baseline-triage-01` /
`WorkspaceData/worktrees/c742e4de9e92c489/SHOP-TESTS-BASELINE-TRIAGE-01`.
**Scope:** test-only. No production file changed; `services/managed_directives.py`
and `services/shop_catalog.py` were not touched.
**No** test deleted, skipped, x-failed or weakened; no live Telegram/Stars, no
deploy, no arbitrary timer.

## 1. Result in numbers

| Run | Before (`5cf0daa8a`) | After |
|---|---|---|
| `tests/test_shop_personality_task_effects.py` + `tests/test_shop_task_delivery_state.py` | **31 failed, 39 passed** (23 + 8, exactly as reported) | **70 passed, 0 failed** |
| `tests/test_exec_interval_grant_2026_12_04.py` + `tests/test_interval_term_2026_12_04.py` | **7 failed, 2 passed** | **9 passed, 0 failed** |
| Broad: all `tests/test_shop_*.py` + `tests/test_free_task_*.py` + the 3 interval/plan files (48 files, 1232 tests) | **38 failed, 1194 passed** | **1232 passed, 0 failed** |

Both "before" runs were executed in a detached worktree at the exact base
`5cf0daa8a`, not inferred. The broad after-run includes every
`tests/test_shop_*.py` file.

## 2. Root cause

All 38 baseline failures are fixture-staleness, class **(a)**.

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

`git diff --stat`: 4 test files, +46/−1. No production source touched.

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

## 6. Verification commands

```
python -m pytest tests/test_shop_personality_task_effects.py \
  tests/test_shop_task_delivery_state.py -q
# before: 31 failed, 39 passed
# after:  70 passed

python -m pytest tests/test_exec_interval_grant_2026_12_04.py \
  tests/test_interval_term_2026_12_04.py -q
# before: 7 failed, 2 passed
# after:  9 passed

python -m pytest tests/test_managed_directives_full_sequence_2026_12_04.py -q
# 18 passed (failed_part, refund and preview_message_volume included)

# 48 files: all tests/test_shop_*.py, all tests/test_free_task_*.py,
# test_exec_interval_grant_2026_12_04.py, test_interval_term_2026_12_04.py,
# test_lp_plan_interval_form_2026_12_05.py
python -m pytest <48 files> -q
# before: 38 failed, 1194 passed
# after:  1232 passed
```

Notes / limits: the environment's aiosqlite emits a pre-existing
`closed N leaked aiosqlite connection(s)` warning at interpreter exit; it does
not mark any test failed. A first broad after-run hit the Windows temp disk
limit (`database or disk is full`); the stale pytest temp tree created by earlier
runs was removed and the clean rerun passed. PowerShell reports exit code 1 for
pytest's stderr warning on this host even with a green summary; the pytest
summary line is the authoritative result and shows 0 failures.

## 7. Real defects / excluded files

None found. There is no evidence of wrong interval behaviour, lost message
volume, missing refund, non-idempotent refund or charge. Consequently there is
no finding to queue for `MODERATION-INTERACTION-CORE-01` or
`SHOP-DYNAMIC-CATALOG-CORE-01`, and `services/managed_directives.py` /
`services/shop_catalog.py` were not edited.

Residual risk: `NOW` is captured at test-module import. Every affected paid
term is 60 s–3600 s, far longer than the suite runtime, and the grant seam is
pinned to the same instant; if a future test ever needs to cross a multi-hour
boundary it should advance the existing `grant_clock` dict rather than reintroduce
a past calendar constant.
