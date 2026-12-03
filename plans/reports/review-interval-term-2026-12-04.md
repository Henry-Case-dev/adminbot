# Independent review — interval term covers the requested schedule (2.58.306 live N=2)

**Verdict: APPROVED_FOR_RELEASE_PREPARATION** — no blocking finding.
**Reviewer:** independent Reviewer subagent (read-only candidate; one temp worktree at the base, removed).
**Date:** 2026-12-04.

## Candidate / base

| Item | Value |
|---|---|
| Candidate | `75c6c69d37c3c390d79cc612caae51c6cb48903d` (`fix(interval): cover the requested schedule in the directive term`) |
| Branch | `fix/interval-term-2026-12-04` |
| Base | `599fe77eb9c143becf054a7c2f96d616fc8a3ae7` (2.58.306) |
| Merge-base | `599fe77eb…` (candidate is exactly base + the six-file change) |
| Worktree | `…/worktrees/c742e4de9e92c489/interval-term-2026-12-04-6aa26765aeec-22f736c2` (actual name `6aa26765…`, not the task's `6aa265…`) |
| Files | `services/managed_directives.py` (+112/−35), `services/shop_execution.py` (+15), 1 new test file, 3 amended tests — 6 files, no deletions |

The live defect evidence `plans/features/epic-living-personality/evidence/interval-grant-2.58.306.md` (N=2 quote term 60 s from activation, grid span `created_at+120`, 2nd slot skipped `expired`, order settled DELIVERED 1 of 2) is real and is the concrete shape the candidate addresses.

## 1. One shared schedule floor, clamped — PASS

- `_scheduled_term_floor(trigger, limits, first_due)` is the single invariant: for a bounded interval `last_slot = first_due + (N−1)·P`, then `min(last_slot, trigger.until)`; returns `None` for non-interval / no `max_runs` / non-positive period.
- The directive term calls it directly (`create_directive`, lines 1530–1534) and only **raises** `expires` when it is shorter; it never lowers or extends past the floor/`until`.
- The grant floor `_scheduled_authorization_floor` (lines 1292–1313) delegates to `_scheduled_term_floor` and adds the existing bounded grace `min(period, INTERVAL_EXPIRY_GRACE_SECONDS)` — no second copy.
- Clamp check: `until` is applied with `min`; `max_runs` and `_next_due_after_run` cap the count, so the floor cannot add runs. Verified by reading the runner (`_run_expired` admits `now == expires` inside grace; `_next_due_after_run` returns `completed` at `completed_runs >= max_runs`).
- Minor: the pre-existing `expires = ts + every*max_runs` fallback (only when `expires is None`) remains. For the shop path (`expires` supplied from the quote) it is not used, and analytically it is always `>=` the floor (never shortens), so it cannot disagree downward. It is redundant duplication to clean up later (non-blocking).

## 2. Anchor consistency vs the real runner — PASS (one named disagreement)

| Layer | Anchor |
|---|---|
| Directive term (`_scheduled_term_floor`) | `first_due` from `_initial_next_due(starts_at, created_at)` |
| Runner grid (`_initial_next_due`, `_next_due_after_run`, `_schedule_anchor`) | `starts_at` else `created_at` |
| Grant floor (`_scheduled_authorization_floor`) | same `first_due`, plus grace |
| Quote label (`duration_seconds` / preview `term_seconds`) | **activation** (`quote.frozen_at`) |

The directive term, runner grid and grant all agree on `created_at` (or explicit `starts_at`). The only remaining disagreement is the **commercial quote/label**, which is still measured from activation. For the live N=2 the directive was created 6 s after activation, so `created_at + 120` (authoritative) > `activation + 60` (label). See §7.

## 3. Honesty / shortfall — PASS (independently reproduced)

`requested_run_shortfall()` is structural, not phrase-based: interval + `max_runs` + state in `{expired, failed}` + `_runs_completed < max_runs`. `completed` (incl. a legitimate `until`-terminated schedule), `stopped`, `cancelled` are excluded.

- **Free order shortfall** (amended OBS-1): order → `CANCELLED`, `failure_reason="execution_task_runs_incomplete"`, `financial_state != STARS_PAID`, `refund is None`, idempotent settle, no re-execution.
- **Paid order shortfall** (new test + my probe): order → `FAILED`, `financial_state=REFUND_ATTENTION`, `refund.status="attention"`; `_record_refund_attention` writes `requires_refund=False`, so the refund outbox cannot auto-refund a performed run.
- `ran and not live` guard: the shortfall path only runs when at least one occurrence was actually delivered; zero-run directives still take the pre-existing terminal/refund path.
- `until`-terminated normal end → `completed` → delivered (test `test_until_earlier_than_run_span_stops_at_until`).
- Independent probe (temp, removed): N=3 paid, term deliberately cut after run 1 → `FAILED` + `REFUND_ATTENTION`, no second settle, no re-run, no auto-refund; N=3 with short quote term → exactly 3 delivered, no 4th.

## 4. No over-run — PASS

- New tests: N=2 → exactly 2 then delivered; N=3 → exactly 3, 4th tick adds nothing; `until` → exactly 1 then completed, no slot after `until`; runner returns `completed` at `max_runs`.
- `_next_due_after_run` checks `completed_runs >= max_runs` before scheduling, so a raised term cannot add occurrences; a dropped occurrence ends in `expired` (honest shortfall) rather than an extra run.

## 5. Amended tests preserve their purpose — PASS

1. `test_exec_interval_grant_2026_12_04.py::test_interval_task_delivers_exactly_all_scheduled_runs` — only the `expires_at` expectation changed: old asserted the activation-based term, new asserts `expires_at == created_at + N·P` and keeps `last_slot > activation_term`. All delivery assertions (3/3, `EXECUTING` until last, step rows `done`, grant `>= last_slot`) are unchanged — stricter, not weaker.
2. `test_prod_exec_followup_2026_12_04.py` OBS-1 → renamed `test_multi_run_task_expiring_before_all_runs_is_not_delivered` — genuinely superseded: the old "later expiry of a partially run task is `delivered`" encoded the defect. New asserts `CANCELLED` + shortfall reason + no refund + idempotency. The paid no-auto-refund case is covered by the new shortfall test (`REFUND_ATTENTION`).
3. `test_shop_task_delivery_state.py::test_edited_directive_still_proves_completed_delivery` — `max_runs=3` replaced by an explicit `expires_at` (no run budget). The revision-bump/delivery-proof regression is intact (`delivery_confirmed` survives the bump; not settled while live; delivered after term end); removing `max_runs` avoids a truthful shortfall masking the original purpose. Not a weakened assertion for the stated regression.

No test deleted; only one new file and three amendments.

## 6. Test evidence (candidate vs base)

| Set | Candidate `75c6c69d` | Base `599fe77eb` |
|---|---|---|
| New `tests/test_interval_term_2026_12_04.py` (6) | **6 passed** (9.21 s) | n/a (file absent) |
| `tests/test_prod_exec_followup_2026_12_04.py` (exec 61) | **61 passed** (17.28 s) | **61 passed** (18.86 s) |
| Task/agentic 6-file set (managed_directives, schedule_calendar, prod_agentic, task_delivery_state, shop_agentic_execution, new) | **197 passed** (55.28 s) | **197 passed** (52.58 s) |
| Broad `-k "shop or directive or grant or schedule_calendar"` | **4 failed, 828 passed** (193.77 s) | **4 failed, 828 passed** (267.51 s) |

- The "consolidated 158" figure is an earlier snapshot of the same six-file set (`review-prod-exec-followup-2026-12-04.md` line 154); the set is now 197 (line 661) and both candidate and base are 197/197.
- The four broad failures are identical by name on both trees (pre-existing, unrelated): `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`, `test_shop_union_grants::{test_union_real_grants_issue_consume_and_execute, test_union_emergency_stop_blocks_effect_and_refunds, test_union_revoked_grant_blocks_effect_and_refunds}`.
- `python -m compileall services/managed_directives.py services/shop_execution.py` → exit 0; `git diff --check 599fe77eb..75c6c69d` → exit 0.
- Independent probe: 2/2 passed (see §3), file removed; candidate worktree clean (`git status --short` empty).

## 7. Residual: quoted `duration_seconds` can still display the shorter commercial term — acceptable for this fix, must be a follow-up

The live N=2 offer card said «Срок: 1 минута», produced from `quote.duration_seconds`; after this fix the directive (and its grant) run to `created_at+120`, so a second message arrives after the displayed "term" ended. This is a **real user-visible inconsistency**, but:

- it is a presentation/commercial label only (from the quote/preview pipeline, not this module), the primary paid contract ("2 times") is now honoured, and the mismatch is in the user's favour;
- the previous state was worse: the label matched an execution that silently dropped the paid run;
- it is not a security/data/production hazard.

Honest position: **not blocking for this candidate**, but it should be tracked and fixed in the quote/preview pipeline — derive the term/preview from the schedule span (or render the authoritative directive floor) so the offer does not state a shorter term than the task runs. The candidate's own commit message discloses it.

## Non-blocking observations

1. **Redundant term formula**: remove the legacy `ts + every*max_runs` fallback once the floor is authoritative (it never shortens the term, but two formulas invite drift).
2. **Narrow edge**: interval `max_runs=1` + future `starts_at` within one period + no explicit `expires` can now trip `starts >= expires` (`floor == starts`). Not reachable from the normal shop path (quote supplies `expires`); low risk.
3. **Idempotency**: when the plan term is shorter than the floor, `expires` becomes a function of creation time; a concurrent duplicate `create_directive` with the same idempotency key at a different `now` could return `IDEMPOTENCY_CONFLICT`. The effect handler short-circuits on an existing directive and the worker lease serializes attempts; not expected, note only.
4. **Grant resurrection**: an already-expired grant cannot be extended; if plan materialization outlives the quote term before `create_directive`, the last run could still fail `grant_expired`. Pre-existing edge, not the live defect.
5. **In-flight directives**: no backfill — directives created before the deploy keep the old short `expires_at`; the new settlement code will at least settle a resulting 1-of-N as an honest shortfall instead of `delivered`. New creations only.

## Deployment safety

Code-only: no schema/DDL, no migration, no settings/flags, no Stars, no live sends. Rollback = redeploy `599fe77eb` with no data migration. No blocking security/data hazard in raising a bounded interval term: the grant scope/capabilities are unchanged, the extension guarded (never resurrects expired/revoked), and run count is capped by `max_runs`/`until`.

## Blocker

None. Verdict: **APPROVED_FOR_RELEASE_PREPARATION**.