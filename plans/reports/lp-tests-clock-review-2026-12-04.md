# Independent review — LP union/durable grant clock pin (test-only)

- Candidate: `7d0789e98449afbf0d86c1351df43eb15e2b8512`
  (branch `fix/grant-tests-clock-2026-12-04`, worktree `.../GRANT-TESTS-CLOCK-2026-12-04-3af2951522f9-8758f0d2`)
- Base: `f892c0358` (release 2.58.305)
- Scope: 4 test files only — new `tests/support/grant_clock.py`, refactor of
  `tests/support/vote_simulation.py`, `tests/test_shop_union_grants.py`,
  `tests/test_shop_durable.py`.
- Production unchanged: `git diff f892c0358..HEAD -- services handlers config web` is empty.

## Verdict: APPROVED

## Root cause (independently reproduced)

`services/shop_grants.py::ActionGrantsPort.issue_for_order` calls
`issue_grant` / `issue_admin_free_grant` without `now`, and
`consume_for_action` without `now`, so `services.action_grants._now()`
falls back to the real wall clock (`time.time()`).

The union/durable tests pin `NOW = 2026-12-02T12:00Z` and a 3600 s paid
term, so `expires_at = 2026-12-02T13:00Z`. At review time the real clock
is 2026-12-03T18:22Z, after expiry:
`issue_grant` refuses with `grant_expired`; payment handling returns
`reason='grant_unavailable'`, `enqueued=False`, `refund_pending=True`.

Exact-base reproduction (base test files restored byte-identically in a
throwaway copy; production code identical between base and candidate):

```
tests/test_shop_union_grants.py  (3 tests)
tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants
=> 4 failed, 1 passed
```

Failures: `assert paid.enqueued is True` (reason `grant_unavailable`,
`refund_pending=True`) and `assert grant_id` (`assert None`). The 5th node
(`test_union_gate_denies_unknown_managed_action`) passed and does not need
the clock.

## Fix review

`tests/support/grant_clock.py::install_grant_clock/restore_grant_clock` are
a verbatim extraction of the pre-existing local helpers in
`tests/support/vote_simulation.py`; only the module moves. They replace the
module-level `action_grants._now` time seam (the same seam production uses
for explicit `now=` injection) and restore it in `finally`; no grant
business logic, capability check, scope check or expiry rule is modified.
The union module uses an autouse fixture bound to its own `NOW`; the durable
test wraps only the two `issue_for_order` calls in `grant_clock(NOW)`.

## Evidence

RED (base): 4 failed, 1 passed — as above.

GREEN (candidate):
- 5 affected nodes: **5 passed**, three consecutive runs (8.74 s / 8.15 s / 7.14 s).
- union + durable + vote acceptance: **79 passed**.
- vote simulation alone: **25 passed** (shared helper did not change its behaviour).
- broader grant-touching shop selection (12 files: adaptive/agentic/avatar/
  claims/image/moderation/panel/personality/task-delivery/ui-backend/
  vote-effects/web): **363 passed**, zero failures. Only the pre-existing
  `conftest` cleanup warning "closed 46 leaked aiosqlite connection(s)";
  those files are not touched by the candidate. No remaining failure of the
  fixed class.
- contamination/leak check plugin after union + `tests/test_action_grants.py`:
  `_sim_clock_original` absent, `_now.__name__ == "_now"`, real epoch sane
  => PASS (fixture teardown restores the clock).
- independent boundary probe against candidate code: clock at `NOW`,
  issue with `expires_at = NOW+3600`; consume at `NOW+3599` => ok; consume
  at `NOW+3600` => `ok=False, grant_expired`; without the injected clock the
  same grant is refused `grant_expired` despite wall clock; restored `_now`
  is the original object and no `_sim_clock_original` remains
  => BOUNDARY_PROBE_OK. The injected clock, not the wall clock, decides expiry.

## Assertions / selection honesty

`git diff -U0` over the two test files shows only re-indentation of existing
assertions. No assertion was removed, relaxed, skipped or xfailed; no
production or unrelated test was changed. The oracle still proves union
issue/consume, emergency-stop blocking with refund, revoked-grant blocking,
and the durable moderation grant path.

## Residual (non-blocking, out of scope)

- Other shop tests pin fixed calendar `NOW` values on/near 2026-12-04 and
  currently pass because they inject `now_fn`/`now=` into product services;
  they do not exercise `action_grants`' wall clock. If such a test later
  consumes that seam it would need the same clock helper. No current failure.
- The `conftest` aiosqlite leak warning is baseline/global and unrelated to
  this candidate.

No UI/interaction change, so browser checks are not applicable.
