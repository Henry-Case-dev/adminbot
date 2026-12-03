# Independent review — vote fixes 2.58.303 (`5fe13292e`)

**Date:** 2026-12-04
**Reviewer:** independent adversarial review
**Branch:** `fix/vote-rec-01-2026-12-04` (from `release-2-58-303` /
`b0890864c`; production 2.58.303)
**Candidate:** `5fe13292e96190c305ce5b972eada4ebcd606e78`
(commits `93bd74f79` VOTE-REC-01, `44fc9e41d` GRANT-WINDOW-01 +
VOTE-SELFCLOSE-01, `5fe13292e` report)
**Worktree:** `...WorkspaceData/worktrees/c742e4de9e92c489/VOTE-REC-01-580f18aa4c53-4f453460`
**Fix report:** `plans/reports/vote-rec-fix-2026-12-04.md`
**Evidence:** `plans/features/epic-living-personality/evidence/vote-live-acceptance-2.58.303.md`
(commit `ee6188368`), simulation lane VOTE-REC-01/GRANT-WINDOW-01.

## Verdict: APPROVED_FOR_RELEASE_PREPARATION

All three fixes are correct on the real durable stacks; the targeted set is
green, the broad baseline has the same four pre-existing failures, the
simulation-branch merge resolution is unambiguous, and the deployment is
code-only. Residuals are documented at the end (no blocking defect).

---

## 1. VOTE-REC-01 — PASS

`register_managed_action` is idempotent only for the same durable identity
`(action_ref, grant_id, scope_key)`; a different grant/scope returns False
(fail-closed). The live state remains owned by `managed_action_gate`
(cancelled/foreign/other state denied), and exactly-once is the
`APPROVED → EXECUTING` CAS before the effect.

**My probes (real stack):**
* Pre-registered window (register, restart, recovery): vote `EXECUTED`, one
  sanction, order `DELIVERED`, **no refunds**, one `action_grant_usages` row;
  a late ballot after execution does not re-apply or refund.
* Pre-consumed window (register + consume, restart): one usage row, one
  sanction, delivered, no refunds.
* Genuine conflict (pre-registered under a different scope): vote `FAILED`
  with `managed_action_unavailable`, **no sanction**, exactly **one refund**;
  a retry adds no second refund.
* Unit: same identity -> True, one row, gate ok; different grant/scope ->
  False; a cancelled row is not resurrected by registration (gate denies
  `managed_action_cancelled`).

**RED (base `services/action_grants.py` restored in an isolated copy):**
4 failed, 1 passed — both pre-effect windows (`state=failed
reason='managed_action_unavailable'`) and both unit idempotency tests; the
conflict test correctly passes (fail-closed). The report’s “1 failed, 18
passed + 2 unit” undercounts the pre-consumed simulation failure; the RED is
stronger than stated, not weaker.

## 2. GRANT-WINDOW-01 — PASS

Vote products (`ProductSpec.requires_vote`) get
`expires_at = activation + duration + poll_seconds + 1800`; non-vote TTL and
the paid term are unchanged; the helper is additive and the existing grant
columns are reused. No `extend_grant_expiry`/resurrection path is used for an
already-expired grant.

**My checks:**
* 600/600 (`duration=600`, `poll_seconds=600`): grant expiry asserted
  `>= closes_at + 1800`; the poll runs the whole window, the vote executes
  once, the order is `DELIVERED`, **no refunds**.
* Genuine outage past the horizon: vote `FAILED` with
  `grant:grant_expired`, one refund, the grant stays `expired`, retries add no
  second refund and no effect.
* Non-vote TTL/paid term: the code applies the horizon only in the
  `_requires_vote` branch; the order quote/paid duration is untouched.
* Over-long grant: bounded by the validated quote duration (<=7 days for vote
  products), `vote_policy().poll_seconds` (<=`MAX_POLL_SECONDS`) and the fixed
  1800 s margin; worst case is the sum of those bounds, not an unbounded value.
* Hot-raise edge (documented): the grant is issued at execution/payment and
  the poll is created later with the then-current policy; a policy raise in
  that gap (or a publication delay beyond `duration + margin`) can expire the
  grant. The result is the existing fail-closed `grant:grant_expired` + one
  refund + user notice — never a charge without a decision. The analogous
  expiry path is covered by the genuine-outage test.

**RED (base `services/shop_grants.py` restored):** 9 failed, 16 passed — the
600/600 boundary, smoke/restart/target/closed-update scenarios and a
grant-dependent self-close scenario fail with `grant_expired`; the report’s
“8 failed, 15 passed” is a slightly different selection. Core RED confirmed.

## 3. VOTE-SELFCLOSE-01 — PASS

`_stop_poll` now returns `(reason, poll, stopped)`:
`stopPoll` error with no closed snapshot at/after `closes_at` is the normal
self-close; durable ballots are tallied; `native_total=None` and
`closed_source='self_closed'` are recorded; `stopped=False` is truthful. The
strict `native_total == recorded` check runs only when the total is known; a
closed update keeps the strict check. `_reject` prints numbers only when a
real tally exists (`'approved' in result`); otherwise it uses the neutral
wording.

**My checks:**
* Self-closed poll with quorum (3 yes): vote `EXECUTED`, one sanction,
  delivered, no refund; result `yes=3/no=0`, `stopped=False`,
  `closed_source='self_closed'`, `native_total=None`.
* Live-shaped 1-yes: vote `VOTE_REJECTED` with `vote_not_passed` (not
  `poll_unavailable`), `yes=1/no=0`, `recorded=1`, announcement
  «Голосование не прошло: 1 за, 0 против» — never 0/0.
* Pre-`closes_at` failure: honest `poll_unavailable`, neutral wording, no
  invented tally.
* Closed-update snapshot path: `closed_source='closed_update'`,
  `stopped=False`, the stored `native_total` is used with the strict equality.
* A self-closed quorum executes once (the existing CAS/exactly-once path).

**RED (base `services/shop_vote_lifecycle.py` restored):** 5 failed (2
simulation + 3 lifecycle) — the self-close is rejected as `poll_unavailable`,
the announcement prints «0 за, 0 против» despite a real ballot, and the
pre-close honesty test catches the old wording. Matches the report.

## 4. Regression — PASS

| Set | Result |
|---|---|
| Targeted 6 files (vote lifecycle, simulation, action grants, handlers, store, effects) | **111 passed** |
| Candidate broad `-k "shop or vote or grant or managed_directive or schedule_calendar"` | **815 passed, 4 failed** |
| Base `b0890864c` same broad | **786 passed, 4 failed** — same four |
| `compileall` changed modules/tests | exit 0 |
| `git diff --check b0890864c 5fe13292e` | exit 0 |

The four broad failures are the identical pre-existing
`test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`
+ three `test_shop_union_grants` (`grant_unavailable`/`enqueued=False`); their
fixed `NOW` (2026-12-02) is behind real time, and the base fails the same four.
No new failure. No schema/DDL (`services/database.py` untouched; no
`CREATE/ALTER/MIGRATION/SCHEMA_VERSION` in the diff), no prompts/pins, no
feature flags, no Stars, no live sends.

## 5. Merge note — exact resolution

The simulation branch `test/vote-simulation-acceptance-2026-12-04` (tip
`1d4099a34`) adds the same test files, but its
`tests/test_vote_simulation_acceptance.py` has
`@pytest.mark.xfail(strict=True)` on
`test_pre_registered_managed_action_is_resumable_after_restart`, and its
`tests/support/vote_simulation.py` uses a `ClockAwareVoteGrants` consume-only
clock rather than this branch’s `_install_grant_clock` seam (the “false-PASS
clock”). This branch `5fe13292e` has the test un-xfailed and the full grant
clock.

**Resolution:** when the simulation branch merges, take **this branch’s
versions** of the four shared test files
(`tests/test_vote_simulation_acceptance.py`,
`tests/support/vote_simulation.py`, `tests/test_action_grants.py`,
`tests/test_shop_vote_lifecycle.py`) — resolve in favor of
`fix/vote-rec-01-2026-12-04` (ours; e.g. `git checkout 5fe13292e -- <files>`
after the merge). Verify no `xfail` remains and `_install_grant_clock` is
present, then run the 111 targeted set. The production `services/*` are not on
the simulation branch, so there is no product-code conflict.

## 6. Deployment / rollback

* **Code-only on v59:** no migration/DDL; the idempotent registration uses
  existing `action_managed_actions` columns; the grant horizon uses the
  existing `action_grants.expires_at`; `_stop_poll`/`_reject` are runtime.
* **Rollback:** redeploy `b0890864c`; no data migration. In-flight effects:
  longer vote grants remain longer in the DB (old code accepts them until
  expiry — no data loss); a pre-registered/pre-consumed vote or a self-closed
  poll that the new code would resume/tally would, under the old code, fail
  and refund. No data loss; the user-visible difference is the refund instead
  of the action for those in-flight rows.
* **User-visible changes beyond the three defects:** self-closed polls now
  show the real tally and execute/refund based on durable ballots instead of
  `0/0`/`poll_unavailable`; a paid vote no longer expires with its own poll;
  crash recovery resumes a paid vote instead of refunding it; the hot-raise
  edge fails closed with one refund + notice.

## 7. Residual risks (non-blocking)

1. The hot-raise/publication-delay edge is documented but not separately
   simulated; the genuine-outage test covers the same fail-closed
   `grant_expired`/one-refund path.
2. The vote grant can be long (duration + poll + 1800; with a 30-day
   `MAX_POLL_SECONDS` and a 7-day product the bound is ~37 days). It is the
   bounded authorization for the purchased poll, not a paid term; no explicit
   additional cap.
3. A completed vote leaves its managed-action row `queued` (retention backlog,
   pre-existing); the gate denies non-queued/running rows.
4. A self-close without a closed update has `native_total=None`; a lost
   `poll_answer` under-counts the durable ballot set (never invents approval).
5. A `stopPoll` error at/after `closes_at` with Telegram’s timer late (poll
   still open) treats the ballot set as final; later votes are ignored. The
   contract-based assumption is documented.
6. The four broad failures are pre-existing/time-dependent (fixed `NOW`
   2026-12-02), identical on the base; not caused by this change.
7. Live Telegram E2E of the self-close/tally and the paid vote recovery was not
   run in this lane; the simulation + unit stacks and the live result rows from
   `ee6188368` are the basis.

## 8. Counts / RED-GREEN summary

* VOTE-REC-01: RED 4 failed/1 passed (both windows + 2 unit; conflict passes);
  GREEN 111 targeted (all 5 contract tests pass).
* GRANT-WINDOW-01: RED 9 failed/16 passed (issuance reverted); GREEN 600/600
  executes/delivers/no refund; genuine outage one refund/no resurrection.
* VOTE-SELFCLOSE-01: RED 5 failed (2 simulation + 3 lifecycle); GREEN
  self-close tallies, 1-yes `vote_not_passed`/1-0 announcement, pre-close
  honest, quorum self-close executes once.
* Broad: candidate 815/4 vs base 786/4, same four pre-existing; target 111;
  compileall/diff-check clean; no schema/prompts/flags/Stars.

**APPROVED_FOR_RELEASE_PREPARATION.**

---

## 9. Post-deploy live acceptance 2.58.304 (2026-12-04)

**Deployed:** `85e0a1d68` / `2.58.304` (`release/2.58.304`, unit active),
verified read-only over SSH.
**Evidence:** `plans/features/epic-living-personality/evidence/vote-live-acceptance-2.58.304.md`.
**Lane:** live only; quorum/tie/refund remain simulation-lane.

**Verdict of the live lane: PASS for VOTE-SELFCLOSE-01 and for the vote
change/retract surface.**

* Real product poll `5228937848962424050` (message `218`, options За/Против,
  non-anonymous, revote allowed, `open_period=600`) was created in «Тестовая»
  from the panel + natural description; durable vote
  `787ade6888944e0384393c07a584b7a3`.
* Real `poll_answer` handling was observed through durable ballots: `[0]`
  (1796313538) -> `[1]` (1796313565, change) -> `[]` (1796313590, retract) ->
  `[0]` (1796313621), each with a newer `update_order`, and the rendered poll
  matched each state.
* At `closes_at` (`1796314112`) `stopPoll` returned `TelegramBadRequest`; the
  lifecycle logged `poll self-closed; tallying recorded ballots` and recorded
  `result_json={yes:1,no:0,recorded:1,closed_source:"self_closed",
  native_total:null,stopped:false}`, `failure_reason=vote_not_passed`, and
  announced «Голосование не прошло: 1 за, 0 против». The 2.58.303
  `poll_unavailable` / «0 за, 0 против» defect is gone; the order was
  `cancelled` with `moderation_vote_not_passed`, `zero_price`, no refund.
* Cleanup: own messages `211,212,214,217` deleted and verified absent; poll
  `218`/control `219` were deleted by the product on rejection.

Non-blocking observation reproduced (same class as the earlier OBS-1, not a
vote defect and not a 2.58.304 regression): a chat-only natural moderation
request (message `212`, reply to `211`) got a fabricated «инструмент удаления
… молчит» answer `213`, while the server log shows the natural-purchase
detector LLM call timed out (`step=shop_natural_purchase`, 8 s budget). The
product panel flow worked immediately afterwards.

**Residual 7 of this review is now closed for the self-close/tally and
change/retract paths.** Quorum approval/execution, tie and refunds still rest on
the simulation lane; no extra accounts or synthetic votes were used.
