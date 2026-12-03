# Vote/execution corrective — VOTE-REC-01, GRANT-WINDOW-01, VOTE-SELFCLOSE-01

**Lane:** product fixes, isolated worktree.
**Base:** `release-2-58-303` (`b0890864c`, product freeze `f25732a2f`).
**Branch:** `fix/vote-rec-01-2026-12-04`.
**Candidates:** `93bd74f79` (VOTE-REC-01) and
`44fc9e41d` (GRANT-WINDOW-01 + VOTE-SELFCLOSE-01); this report is the
documentation tip on top of them.
**Product code changed:** `services/action_grants.py`,
`services/shop_grants.py`, `services/shop_votes.py`,
`services/shop_vote_lifecycle.py`.
**No** schema change, no payment/ACL change, no Stars call, no live message,
no deploy.

The three defects share the paid-vote execution path but are independent
mechanisms; each section below has its own cause, fix, proof and residual risk.

---

## 1. VOTE-REC-01 — approved-vote recovery of a pre-registered managed action

`ShopVoteLifecycle._execute_approved` runs, in order:

1. `register_managed_action(vote:<id>:execute, grant, scope)` — durable row,
   `state=queued`, so emergency stop can cancel the step;
2. `managed_action_gate` — re-reads the row and the scope stop;
3. `consume_for_action` — already idempotent by `(grant_id, action_key)`;
4. CAS `approved → executing` — durable marker **before** the effect;
5. the moderation/personality effect.

Two pre-effect crash windows existed:

* **A — after 1, before 3:** retry hits `INSERT OR IGNORE` `rowcount=0` and
  `register_managed_action` returned `False`;
* **B — after 3, before 4:** same, and the grant was already consumed.

Both became `managed_action_unavailable`, a failed vote and a refund instead
of resuming the paid action (window C, after 4, is intentionally
`outcome_unknown` attention: the external effect cannot be proven).

### Fix

`register_managed_action` treats an existing row bound to the **same
`action_ref`, `grant_id` and `scope_key`** as an idempotent success
(`_managed_action_identity`); a different grant/scope is a real conflict and
fails closed. The live state stays owned by `managed_action_gate`, so a
cancelled/closed row is still denied.

Chosen over an attempt-specific `action_ref`: emergency stop must keep
targeting the logical action, and a per-attempt ref would let a retry register
a fresh, uncancelled action under the same work.

**Exactly-once is guaranteed by step 4, not by registration.** The
`APPROVED → EXECUTING` CAS is written before the effect and `EXECUTING` is
never blindly replayed, so any retry reaching `_execute_approved` provably has
not applied the effect; concurrent ticks race on the CAS and only one wins.
Previously the insert accidentally serialized them — by refunding.

### Proof

RED (fix stashed, tests kept): `1 failed, 18 passed` in the simulation —
`state=failed reason='managed_action_unavailable'`; `2 failed` at the unit
level. GREEN: `21 passed`; plus the pre-consumed window (one usage row, one
effect, no refund) and the genuine-conflict scenario (no effect, one refund,
no second refund). Permanent tests:
`test_pre_registered_managed_action_is_resumable_after_restart`,
`test_pre_consumed_managed_action_resumes_without_second_use`,
`test_conflicting_managed_action_ref_still_fails_closed`,
`test_managed_action_registration_is_idempotent_for_same_identity`,
`test_idempotent_registration_never_resurrects_a_cancelled_action`.

---

## 2. GRANT-WINDOW-01 — grant authorization expired with the poll

`ShopGrants.issue_for_order` set `expires_at = activation + duration`, while a
vote poll can run for the whole `poll_seconds` window and the action is
consumed only after finalization. With `duration=600` and `poll_seconds=600`
the grant expired exactly when the poll closed: the approved action failed as
`grant:grant_expired` and was refunded. The harness revealed this was not a
boundary curiosity: every paid vote whose term is shorter than
poll+finalization lost its result (six existing scenarios failed once the
grant clock was aligned with the simulated clock).

### Fix

Only vote-managed products (`ProductSpec.requires_vote`, i.e. `moderation` and
`personality_vote`) get a bounded authorization horizon:

```
expires_at = activation + duration + poll_seconds + 1800
```

* `services/shop_votes.py`: `VOTE_GRANT_MARGIN_SECONDS = 1800` and
  `vote_grant_term_seconds()`; 1800 s covers the declared 900 s approved-retry
  window plus finalization/queue slack. Bounded by the catalog duration limits
  (7 days for vote products) and `MAX_POLL_SECONDS`.
* `services/shop_grants.py`: the horizon is applied only when
  `requires_vote`; `_directives_for`/`_requires_vote` centralize the product
  lookup.
* Non-vote products keep their existing TTL. The **paid term is unchanged**:
  the mute/role duration still starts at execution; only authorization lives
  longer.

Why not extend at approval: at approval the 600/600 grant is already expired,
and `extend_grant_expiry` never resurrects an expired grant (its contract is
covered by `test_grant_expiry_extends_only_active_and_never_shortens`), so it
cannot fix the reported case. Why not shorten the poll or the term: both are
the purchased product.

### Proof

RED (issuance change reverted): `8 failed, 15 passed` — the new boundary test
fails with `expires_at == closes_at` and the existing scenarios end in
`grant:grant_expired`. GREEN: `23 passed` at that point; the boundary test
(600/600) executes once, is delivered, refunds nothing, and the grant expiry
is asserted to cover `closes_at + margin`. Genuine expiry test: an outage past
the whole horizon still fails closed with `grant:grant_expired`, exactly one
refund, the expired grant stays `expired` and retries do not refund again.

Harness change (test-only): `services.action_grants` now reads the same
controllable epoch as the vote/order stores (`_install_grant_clock`), so a
600 s poll is simulated deterministically without wall-clock waits; the
harness docstring documents this seam.

---

## 3. VOTE-SELFCLOSE-01 — a self-closed poll must still be tallied

Live evidence: `plans/features/epic-living-personality/evidence/vote-live-acceptance-2.58.303.md`
(commit `ee6188368`). The poll auto-closed at `closes_at`; `stop_poll` got
`TelegramBadRequest`; no closed snapshot existed; the vote was rejected with
`result_json={"reason":"poll_unavailable","stopped":false}` and the
announcement said «0 за, 0 против» although `shop_vote_ballots` held a real
ballot (`[0]`, user 9191771888). A poll that reached quorum could lose its
result this way.

### Fix

`_stop_poll` now returns `(reason, poll, stopped)`:

* `stop_poll` success → real poll, `stopped=True`;
* stored closed `poll` update → its `native_total`, `stopped=False`;
* `stop_poll` error, no snapshot, `now >= closes_at` → **self-closed**: the
  poll was created with `open_period=poll_seconds`, so Telegram has closed it
  by contract; `total_voter_count` is unknown (`None`), `closed_source`
  is recorded;
* `stop_poll` error before `closes_at` (e.g. poll message deleted) → honest
  `poll_unavailable`, no invented tally.

Finalization tallies the durable non-retracted ballots. The strict
`native_total == recorded` completeness check runs only when the total is
known (a closed update); a self-closed poll without the update is tallied from
the durable ballots, which are authoritative and cannot invent an approval
(quorum still comes from real eligible voters). `stopped` in the durable
result is now truthful (`False` for both close-by-update and self-close).

`_reject` prints vote numbers only when a tally was actually evaluated
(`approved` in the result); otherwise it announces «Не удалось достоверно
определить итог голосования…». Recorded ballots can no longer be reported as
0/0.

Exactly-once is unchanged: the existing state machine and the VOTE-REC-01 fix
apply; an approved self-closed poll executes once.

### Proof

RED: `2 failed` in the simulation (both `poll_unavailable` instead of tally)
and `3 failed` in the lifecycle unit tests (0/0 announcement, no execution,
wrong failure reason). GREEN: both simulation scenarios pass; the unit suite
passes. The updated `test_poll_unavailable_before_self_close_is_honest_rejection`
replaces the obsolete test that encoded the defective expectation and still
proves the genuine failure path (stop before `closes_at` → honest rejection,
neutral wording).

---

## 4. Combined counts and checks

```text
tests/test_shop_vote_lifecycle.py
tests/test_vote_simulation_acceptance.py
tests/test_action_grants.py
tests/test_shop_votes_handlers.py
tests/test_shop_vote_store.py
tests/test_shop_vote_effects.py
   111 passed in 16.78s

tests -k "shop or vote or grant or managed_directive or schedule_calendar"
   815 passed, 4 failed, 24456 deselected in 102.07s
```

The 4 failures are pre-existing and time-dependent, not caused by this
change: `tests/test_shop_union_grants.py` (3) and
`tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
fail with `grant_unavailable`/`enqueued=False` because their fixed `NOW`
(`2026-12-02`) is in the past relative to real time. Verified identical with
the product changes stashed (4 failed on the same selection); flagged for the
test-hardening queue, not fixed here.

## 5. Residual risk

* VOTE-REC-01 window C stays attention + refund by design (crash after the
  `EXECUTING` marker). A completed vote leaves its managed-action row
  `queued` (retention backlog, pre-existing).
* GRANT-WINDOW-01 horizon is computed from `vote_policy()` at issuance; if
  `shop.votes.poll_seconds` is raised between payment and publication, or
  publication is delayed beyond `duration + margin`, authorization can still
  expire. The result is the existing fail-closed refund with a user notice,
  not a charge without a decision. No extension is attempted at approval
  because an already-expired grant must not be resurrected.
* VOTE-SELFCLOSE-01 without a closed update has no `native_total`, so
  completeness is the durable ballot set. A lost `poll_answer` could
  under-count (never invent approval); a stored closed update keeps the strict
  equality check. «0/0» is now printed only when no ballot exists.
* Evidence level: simulation + unit, with the live result rows from
  `ee6188368` as the reported symptom. No live Telegram message, no Stars and
  no production access were used in this lane.
* Merge note: `test/vote-simulation-acceptance-2026-12-04` adds the same
  simulation files. If it merges after this branch, keep this branch's
  versions (removed `xfail`, added scenarios, aligned grant clock, updated
  acceptance matrix rows for the three defects).

## 6. Files

* `services/action_grants.py` — idempotent managed-action registration.
* `services/shop_votes.py` — grant horizon constant/helper.
* `services/shop_grants.py` — vote-product authorization horizon.
* `services/shop_vote_lifecycle.py` — self-close finalization path and
  truthful rejection wording.
* `tests/test_action_grants.py` — 2 registration contract tests.
* `tests/test_shop_vote_lifecycle.py` — self-close unit tests; obsolete
  `poll_unavailable` expectation corrected to the pre-close case.
* `tests/test_vote_simulation_acceptance.py` — REC-01 un-xfail + 6 scenarios
  for the three defects.
* `tests/support/vote_simulation.py` — ported harness + grants clock seam.
