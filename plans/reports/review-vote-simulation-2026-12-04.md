# Independent review — vote-simulation acceptance (2026-12-04)

**Verdict: NEEDS_FIXES (harness).**
The simulation lane is largely faithful, isolated and useful, and the VOTE-REC-01
xfail is legitimate. It is not approvable as-is because several paid/free
moderation "PASS" scenarios are false positives: the harness freezes real time
for the action-grants store, and at the configured 600 s mute / 600 s poll the
real grant expires before execution. A real deployment would refund instead of
executing the approved mute. Details in VOTE-SIM-01 below.

## Candidate

| Item | Value |
|---|---|
| Worktree | `%USERPROFILE%/.config/opencode/WorkspaceData/worktrees/c742e4de9e92c489/epic-living-personality-vote-s-5819506fa7eb-a2aba166` |
| Branch | `test/vote-simulation-acceptance-2026-12-04` |
| HEAD | `b52bc6574a4a98dc1f279c557ec69063163f520f` |
| Tests commit | `71f484878` |
| Base | `f25732a2f` (product freeze), release tip `b0890864c` |
| Branch diff vs freeze | 5 files: `tests/support/vote_simulation.py`, `tests/test_vote_simulation_acceptance.py`, three report `.md` files |
| Product code changed | none |
| `compileall` / `git diff --check` | exit 0 / exit 0 |

## Fidelity: real product path, substituted boundary

Verified in the candidate and product sources:

* real `aiogram.Dispatcher` and `handlers.shop_votes` `poll_answer`, `poll`,
  `callback_query` handlers receive real `Update` / `PollAnswer` / `Poll` /
  `CallbackQuery` objects;
* real `ShopPaymentService` checkout/payment, `ShopOrderExecuteWorker`,
  `ShopEffectRegistry`, `services.shop_vote_effects`;
* real `ShopVoteLifecycle` / `ShopVoteLifecycleWorker`, `ShopVoteStore`,
  `services.shop_orders.OrderService`, `SQLiteShopStore`;
* real `services.action_grants` through `ActionGrantsVotePort` and
  `ActionGrantsPort` (issuance, managed-action registration, gate, consume,
  emergency stop);
* real `services.shop_moderation_intent` target validation, membership checks,
  tally, persona-port contract and effect execution.

Substituted only at the external boundary: a local `BaseSession` fake for
Telegram, a test persona port implementing `PersonaPort`, an injected vote
clock, and always-available access/slot/vote availability ports. I found no
duplicated quorum, refund, approval or execution logic in the harness. The
fake Telegram totals are computed from the synthetic ballots independently of
the product ballot store, so a dropped ballot is detected by the product's
`native_total != recorded` completeness check; this is a genuinely independent
oracle.

## Isolation

* Every test uses `tmp_path/vote-simulation.db`; `DatabaseService`, grants
  schema, shop store, vote store and `task_jobs` live there.
* `settings.DB_PATH` is not opened; no production chat, network, Stars or
  refund API is called; the bot token and payload secret are local literals and
  all calls terminate in the fake session.
* No production endpoint, command, flag or event-spoofing path was added; the
  branch contains tests/docs only.
* Real lifecycle buyer/owner checks, grant gate/consume and emergency-stop
  checks are exercised, not bypassed. The `_Access`/`_Slot` fakes only supply
  availability to checkout; they do not decide the vote outcome.
* `DEFAULT_CHAT` is the canonical test-chat id used as a local literal (existing
  test convention), not a production chat.

## Scenario matrix — independent re-run

```text
pytest tests/test_vote_simulation_acceptance.py -q
18 passed, 1 xfailed in 9.31s

pytest tests/test_shop_votes_handlers.py tests/test_shop_adaptive_votes.py \
       tests/test_vote_simulation_acceptance.py -q
45 passed, 1 xfailed in 10.30s
```

Spot-checked all 19 scenarios. Each asserts a durable outcome: vote-store
state/result, order status/financial_state, refund-outbox entries, Telegram
restrict/delete effects, or persona-port state. The adaptive capped/not-lowered,
tie, competing-poll, ballot-change/retract, closed-poll snapshot, restart,
emergency-stop and persona-failure cases all use the real services and would
fail if the relevant product branch were wrong.

Controlled time: the vote store, lifecycle and worker use an injected epoch
clock; tests advance it explicitly; there are no sleeps and no global
`time.time` monkeypatch; personality `role_until` and expiry are checked on that
clock. **However, the action-grants clock is not controlled** — see VOTE-SIM-01.

## FINDING VOTE-SIM-01 (blocking, harness false PASS)

**Expected:** a paid/free moderation order with a 600 s mute should prove the
real execution path under realistic time. **Actual:** the harness advances only
the vote clock; `action_grants` uses wall time.

Evidence:

* `services/shop_grants.py::issue_for_order` sets
  `expires_at = order.updated_at + quote.duration_seconds`.
* `services/shop_vote_lifecycle.py::ActionGrantsVotePort.consume_for_action`
  calls real `action_grants.consume_for_action(self._db, grant_id, action_key)`
  without `now`, so `action_grants._now(None)` uses wall time.
* `services/action_grants.py:1252` rejects consumption when
  `ts >= grant.expires_at`.
* Test config: `_set_policy(poll_seconds=600)` and `_open_moderation` default
  `duration=600`. I measured the issued grant TTL as **599 s** and
  `vote.closes_at` as **publish + 600 s**. The poll can only be finalized at or
  after its close; in real time that is at/after grant expiry, so the product
  would record `grant:grant_expired` and refund instead of executing.
* Independent probe (real product code, grant `expires_at` set to `now - 1` to
  simulate the elapsed wall clock): vote state `failed`, reason
  `grant:grant_expired`, `restricted=[]`, one refund-outbox entry.

Affected PASS scenarios (the stated outcomes would not occur in a real
deployment at 600 s): `test_smoke_positive_paid_vote` (#1),
`test_competing_polls_in_one_chat_are_isolated` (#8),
`test_vote_change_and_retraction_follow_last_update` (#10),
`test_closed_poll_update_survives_unavailable_stop_poll` (#13),
`test_restart_mid_vote_resumes_without_second_poll` (#14),
`test_target_leaving_after_vote_fails_closed_and_refunds` (#17). Tests that
reject/cancel/gate-fail before consumption are unaffected.

**Impact:** the report's "paid moderation ... mute executed" and several free
moderation PASS verdicts are not honest acceptance evidence for the configured
600 s duration. This either exposes a real product defect (grant TTL too short
for a full poll window) or an invalid test configuration; either way the
harness must not freeze the grant clock and report PASS.

**Required correction (test lane, no product edit by Reviewer):** for positive
execution scenarios use a duration safely above the poll window (e.g. 3600 s
mute vs 600 s poll), or inject/advance grant time through a test port; add a
separate boundary scenario with duration <= poll window to characterize the
`grant_expired`/refund behaviour, and disclose the product finding. Re-run the
affected scenarios.

## FINDING VOTE-REC-01 (confirmed product defect; xfail is legitimate)

Verified real:

* `services/action_grants.py::register_managed_action` is `INSERT OR IGNORE`
  and returns `rowcount > 0`; an existing `vote:<id>:execute` row returns
  `False` (action_managed_actions PK is `action_ref`).
* `ShopVoteLifecycle._execute_approved` treats `False` as
  `managed_action_unavailable` and `_fail_execution` refunds/cancels.
* `recover_stale` retries `approved` rows inside the 15-minute window via
  `_execute_approved`, so a crash after registration but before the effect is
  not resumable.

Evidence:

* `--runxfail`: `AssertionError: ... state=failed reason='managed_action_unavailable'`.
* Independent actual-recovery probe (approved row, pre-registered action,
  restart, clock +601, worker tick) reproduced `recovered: approved`,
  `state=failed`, `reason='managed_action_unavailable'`; with a paid order the
  outcome was `FinancialState.REFUND_PENDING` and one outbox refund. This proves
  the failure is not a test-fixture bug and the actual `recover_stale` path is
  affected.

The strict xfail is legitimate. The test triggers the conflict by
pre-registering before finalization rather than performing a literal restart;
that is a test-clarity limitation, not a masking bug (the real recovery path was
independently reproduced). Recommended product fix: make registration idempotent
for the same `action_ref`/grant/scope in `queued`/`running` state, or use an
attempt-specific action ref; remove the strict xfail afterwards.

## Pre-existing `test_shop_union_grants` failure

Three tests fail with `grant_unavailable` on this branch and on the untouched
release tip `b0890864c` (`3 failed, 1 passed`). The test uses a fixed
`NOW = 2026-12-02`, while `action_grants.issue_grant` checks expiry against real
time (`ts >= expires_at`); today is 2026-12-04. These tests do not import this
lane's files and are an unrelated pre-existing time-dependent test defect.

## Non-blocking observations

* The xfail test uses a free order, while the report describes a refund; the
  paid probe confirms the refund, but the xfail itself only asserts the failed
  state. Minor wording/coverage issue.
* The smoke test asserts the restrict target but not the mute permissions;
  `tests/test_shop_moderation_intent.py:245` already asserts
  `can_send_messages is False`.
* The report's "simulated only" list omits the access/slot availability fakes;
  they do not affect vote decisions.
* `DEFAULT_CHAT` hardcodes the canonical test-chat id; this follows existing
  test convention and is not a production-chat risk.

## Verdict

**NEEDS_FIXES** for the harness: fix VOTE-SIM-01 (grant/clock fidelity and the
resulting false PASS), then re-run the affected scenarios. VOTE-REC-01 is a
confirmed product defect and needs a separate product fix; the current strict
xfail honestly characterises it and is not itself a reason to reject the lane.
`test_shop_union_grants` failures are unrelated and pre-existing.

---

## r2 — corrective re-review (2026-12-04)

**Verdict: APPROVED (harness corrective).**
VOTE-SIM-01 is resolved. The positive execution scenarios now run with a term
that genuinely covers the poll window, the boundary scenario honestly
characterises the product's `grant_expired` outcome, and the dual probe no
longer produces a false PASS. VOTE-REC-01 remains a legitimate strict xfail;
the `test_shop_union_grants` failures remain pre-existing.

### Candidate

| Item | Value |
|---|---|
| HEAD | `1d4099a3420f739b075f5fa8ab309fd876935d7a` |
| Tests commit | `5cbf5468a` |
| Corrective diff vs prior review | `tests/support/vote_simulation.py`, `tests/test_vote_simulation_acceptance.py`, `plans/reports/vote-simulation-acceptance.md` |
| Product code | none (branch vs freeze still only 2 test files + 3 docs) |
| Worktree status | clean |

### Check 1 — clock seam, no copied business logic

`tests/support/vote_simulation.py::ClockAwareVoteGrants` subclasses the
production `ActionGrantsVotePort` and overrides only `consume_for_action`:

```python
return await action_grants.consume_for_action(
    self._db, grant_id, action_key, now=int(self._clock["now"]))
```

Grant expiry, state checks, duplicate/usage accounting and the refund path
remain the real `services.action_grants` code (`consume_for_action` checks
`ts >= expires_at`, records `action_grant_usages`, marks expired/consumed).
Inherited `register_managed_action`, `managed_action_gate`, `is_stopped` and
`revoke_grant` still call the production port. No quorum, refund, approval or
TTL logic was reimplemented in the harness. The only difference from the
production port is the injected `now`; the production wrapper's exception-to-
`None` guard is not reproduced, but no scenario induces a grant-store failure
and the real consume code is unchanged. Non-blocking.

### Check 2 — positive scenarios cover the poll

All listed positive execution scenarios (`#1`, `#8`, `#10`, `#13`, `#14`,
`#15`, `#17`, `#18`) now use a 3600 s term over a 600 s poll and call
`_assert_grant_covers_poll` before finalisation. The helper reads the real
`action_grants.expires_at` and asserts `expires_at > vote.closes_at`.

Independent spot checks:

```text
pytest tests/test_vote_simulation_acceptance.py -q -k \
  "smoke_positive or competing_polls or vote_change or closed_poll or \
   restart_mid or emergency_stop_blocks or target_leaving or \
   personality_activation_failure"
8 passed, 12 deselected
```

Coverage-guard probe: positive 3600 s term gave `expires` 3000 s after
`closes_at` and the helper passed; after setting the durable grant
`expires_at = closes_at`, the helper correctly raised
`grant expires at ... closes at ...: the harness must not report execution
past the real grant TTL`. The guard is therefore tied to the real grant row,
not to a fabricated assertion.

### Check 3 — boundary #19 is a characterisation, not acceptance

`test_poll_window_equal_to_grant_ttl_ends_in_grant_expired` uses term 600 and
poll 600, asserts `grant.expires_at <= vote.closes_at`, then finalises and
asserts `VOTE_FAILED`, `grant:grant_expired`, no restrict, exactly one refund
and `REFUND_PENDING`. Its docstring explicitly says "Product-behaviour
characterization, not acceptance"; the matrix row is labelled
"PASS (characterizes product failure)". This is correct: it exposes the real
product boundary rather than treating it as a successful mute.

### Check 4 — dual probe, no false PASS

Same 600/600 setup, changing only the grant-time port:

```text
clock-aware harness : expires == closes; state=failed
                      reason='grant:grant_expired'; restricted=0; refunds=1
old wall-clock port : expires == closes; state=executed
                      reason=''; restricted=1; refunds=0
```

With the clock-aware harness the boundary fails honestly; with the old port it
"executes" only because wall time is frozen. No false PASS remains in the
corrective suite.

### Check 5 — VOTE-REC-01 and the neighbouring failures

`pytest ... --runxfail -k pre_registered` still fails exactly with
`state=failed reason='managed_action_unavailable'`; the strict xfail is
legitimate and the product defect remains separate.

`tests/test_shop_union_grants.py` still shows the same three
`grant_unavailable` failures on this branch and on untouched release tip
`b0890864c`; the fixed `NOW=2026-12-02` vs real-time expiry cause is unchanged
and unrelated.

### Check 6 — counts, compileall, diff

```text
pytest tests/test_vote_simulation_acceptance.py -q
19 passed, 1 xfailed in 8.75s

pytest tests/test_shop_votes_handlers.py tests/test_shop_adaptive_votes.py \
       tests/test_shop_vote_lifecycle.py tests/test_shop_vote_effects.py \
       tests/test_vote_simulation_acceptance.py -q
87 passed, 1 xfailed in 17.36s
```

`compileall` exit 0; `git diff --check f25732a2f..HEAD` exit 0. The branch
touches only `tests/support/vote_simulation.py`,
`tests/test_vote_simulation_acceptance.py` and three report `.md` files; no
product code. The corrective diff vs the prior review is three files
(2 tests + 1 report).

### Residual non-blocking notes

* `ClockAwareVoteGrants` bypasses the production port's exception-to-`None`
  wrapper; the real `action_grants` consume function is still used and no
  test scenario injects a store failure.
* The boundary #19 is a deliberate characterisation of current product
  behaviour; if the product grant TTL is later fixed, that test must be
  updated along with the report.

**r2 verdict: APPROVED** for the corrective harness. VOTE-REC-01 remains an
open product defect to be fixed separately; the strict xfail is honest.
