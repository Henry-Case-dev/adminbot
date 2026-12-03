# VOTE-REC-01 — approved-vote recovery of a pre-registered managed action

**Defect:** `register_managed_action` reports an existing durable row as failure,
so `_execute_approved` fails a paid approved vote as
`managed_action_unavailable` and refunds instead of resuming the granted action.

**Lane:** product fix, isolated worktree.
**Base:** `release-2-58-303` (`b0890864c`, product freeze `f25732a2f`).
**Branch:** `fix/vote-rec-01-2026-12-04`.
**Candidate:** `93bd74f79a95ff5fd7c3678e63a6f2d125e019ba` (code + tests).
**Product code changed:** `services/action_grants.py` only.
**No** schema change, no payment/ACL change, no Stars call, no live message,
no deploy.

---

## 1. Reproduction and crash windows

`ShopVoteLifecycle._execute_approved` runs, in this order:

1. `register_managed_action(vote:<id>:execute, grant, scope)` — durable row,
   `state=queued`, so emergency stop can cancel the step;
2. `managed_action_gate` — re-reads the row and the scope stop;
3. `consume_for_action` — idempotent by `(grant_id, action_key)`;
4. CAS `approved → executing` — durable marker **before** the external effect;
5. the moderation/personality effect.

Two pre-effect crash windows exist and both were broken:

* **A — after 1, before 3:** retry hits `INSERT OR IGNORE` `rowcount=0`,
  `register_managed_action` returns `False`;
* **B — after 3, before 4:** same, and the grant is already consumed (the
  consumption itself is already idempotent, but never reached).

Both were reproduced exactly as reported:

```text
AssertionError: recovery refused the pre-registered action:
state=failed reason='managed_action_unavailable'
assert 'failed' == 'executed'
```

Window C (after 4, before 5) is intentionally different and unchanged:
`executing` is not replayed blindly; `_recover_executing` records
`outcome_unknown` attention + refund because the external effect cannot be
proven.

## 2. Fix and why this option

`register_managed_action` now treats an existing row bound to the **same
`action_ref`, `grant_id` and `scope_key`** as an idempotent success
(`_managed_action_identity`). A different grant or scope under the same ref is
a real conflict and stays fail-closed.

Chosen over an attempt-specific `action_ref` because:

* the registered row already *is* the identity of this logical action, and
  emergency stop/`cancel_managed_action` must keep targeting it; a
  per-attempt ref would orphan the stopped identity and let a retry register a
  fresh, uncancelled action under the same work;
* the row's live state remains owned by `managed_action_gate`
  (`cancelled`/`closed`/foreign scope deny), so idempotent registration cannot
  resurrect a stopped action;
* no schema change, no new column, no migration.

**Exactly-once is still guaranteed by step 4, not by registration.** The
`APPROVED → EXECUTING` CAS is written before the effect, and `EXECUTING` is
never blindly replayed. Any retry that reaches `_execute_approved` therefore
provably has not applied the effect yet; the CAS admits exactly one winner
(two concurrent ticks both pass idempotent register/consume, one wins the CAS,
the loser returns without effect). Previously the registration insert
accidentally serialized the two ticks, but by refunding the paid action.

## 3. Preserved failure paths

* `register_managed_action` still returns `False` on store errors and on
  identity conflict → `managed_action_unavailable` → exactly one refund
  (conflict scenario covered by a test).
* Emergency stop: the row becomes `cancelled`; registration is satisfied but
  `managed_action_gate` denies with `managed_action_cancelled` /
  `emergency_stop` → fail closed, one refund (existing scenario 15 still
  green; new unit test pins the invalid-state gate).
* Grant expiry/revocation/ACL/scope checks in `managed_action_gate` and
  `consume_for_action` are untouched.
* The `shop_runtime` "cannot register → cancel job" fail-closed path is
  unchanged; with a genuine registration failure it still cancels the job.

Side effect worth noting, not a requirement of this fix: a coalesced duplicate
`shop_runtime.enqueue` returns the same `job_id`, so its second registration is
now an idempotent success instead of cancelling the live job.

## 4. Tests

Ported from the acceptance lane (test-only files, base is the same lineage):
`tests/support/vote_simulation.py`, `tests/test_vote_simulation_acceptance.py`.
The strict `xfail` on the defect scenario is removed, and two further
scenarios were added:

| Test | Proves |
|---|---|
| `test_pre_registered_managed_action_is_resumable_after_restart` | crash in window A: restart → executed, sanction applied once, grant consumed once, order delivered, **no refund**, repeat tick/late ballot no-op |
| `test_pre_consumed_managed_action_resumes_without_second_use` | crash in window B: executed, one usage row, one effect, no refund |
| `test_conflicting_managed_action_ref_still_fails_closed` | genuine conflict: `failed/managed_action_unavailable`, no effect, exactly one refund, retries do not refund again |
| `test_managed_action_registration_is_idempotent_for_same_identity` (unit) | same identity `True`, one row, gate passes; different grant/scope `False`; empty-grant identity checked |
| `test_idempotent_registration_never_resurrects_a_cancelled_action` (unit) | registration success does not override a cancelled row; gate still denies |

Real product path exercised: real vote lifecycle/store/worker, real
`action_grants`, real handlers, checkout/payment and refund ledger; the fake
seam is only Telegram transport/persona clock, as in the acceptance lane.

### RED → GREEN

RED (product change temporarily stashed, tests kept):

```text
FAILED tests/test_vote_simulation_acceptance.py::test_pre_registered_managed_action_is_resumable_after_restart
FAILED tests/test_vote_simulation_acceptance.py::test_pre_consumed_managed_action_resumes_without_second_use
2 failed, 1 passed, 18 deselected
FAILED tests/test_action_grants.py::test_managed_action_registration_is_idempotent_for_same_identity
FAILED tests/test_action_grants.py::test_idempotent_registration_never_resurrects_a_cancelled_action
2 failed, 28 deselected
```

GREEN (candidate):

```text
tests/test_vote_simulation_acceptance.py .................. 21 passed
tests/test_action_grants.py + tests/test_shop_vote_lifecycle.py + simulation
83 passed in 12.81s
tests -k "shop or vote or grant or managed_directive or schedule_calendar"
809 passed, 4 failed, 24456 deselected in 171.93s
```

The 4 failures are pre-existing and time-dependent, not caused by this change:
`tests/test_shop_union_grants.py` (3) and
`tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
fail with `grant_unavailable`/`enqueued=False` because their fixed `NOW`
(`2026-12-02`) is in the past relative to real time. Verified identical with
the product change stashed (4 failed, 1 passed on the same selection); flagged
for the test-hardening queue, not fixed here.

## 5. Residual risk

* Window C remains attention + refund by design: a crash after the `EXECUTING`
  marker cannot prove whether Telegram applied the effect, so it is never
  replayed. This fix does not narrow that window; it only stops the
  *provably-unapplied* windows from being refunded instead of executed.
* A completed vote leaves its `action_managed_actions` row `queued` (the vote
  path does not call `finish_managed_action`). Harmless for the gate (the vote
  is terminal) but rows accumulate; pre-existing, noted for the retention
  backlog.
* Level of evidence: simulation + unit. No live Telegram delivery was required
  for this contract and none was performed; no Stars and no production access.
* Merge note: the acceptance branch
  `test/vote-simulation-acceptance-2026-12-04` adds the same two test files.
  If it merges after this branch, keep this branch's versions — the only
  differences are the removed `xfail` and the two added scenarios.

## 6. Files

* `services/action_grants.py` — idempotent registration by durable identity.
* `tests/test_action_grants.py` — 2 new contract tests.
* `tests/test_vote_simulation_acceptance.py` — un-xfailed REC-01 + 2 new
  scenarios.
* `tests/support/vote_simulation.py` — ported harness (unchanged).
