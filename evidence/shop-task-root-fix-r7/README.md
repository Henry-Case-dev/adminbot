# SHOP-AGENTIC-EXECUTION-01 r7 — explicit-vs-derived deadline provenance

- **Role:** Builder slice for the r6 blocking finding; candidate-bound evidence,
  not independent review, not full epic/shop acceptance.
- **Base:** `627b9cffc21a1f6ed139aece4f592f442654bf0f` (tree
  `d252e4bfa917a2483777b7b17a71828e0e8166d5`), the exact r6 candidate.
- **Candidate:** the commit containing this evidence directory (reported in the
  handoff as commit/tree). No deploy, no queue write, no remote branch change.

## Blocking finding (independent r6 review)

`services/shop_task_effect.py::_reconcile_materialized_schedule` inferred
"derived deadline" from `trigger.until == last preview slot`. A user deadline
that happened to equal that slot was silently extended. Separately, an
unreachable calendar/interval with `starts_at is None` returned unchanged even
though the runtime anchors that grid at directive creation, so a delayed
materialization could deliver fewer than the accepted `max_runs`.

The fix follows the owner contract: an explicitly supplied `until` is never
prolonged; a count-only plan (no `until`) must materialize exactly `max_runs`
from the durable creation anchor.

## Fix (structural provenance, no equality inference)

The planner guidance already makes `trigger.until` the explicit-deadline
marker: a count-only "N раз" plan uses `limits.max_runs` and omits `until`
(`PLAN_SCOPE_GUIDANCE`). Provenance is therefore **presence**, not a numeric
coincidence.

- `services/shop_task_plan.py`
  - new `materialized_schedule_problem(trigger, limits, starts_at, *, now)`
    (and `SCHEDULE_STALE = "task_schedule_unreachable"`):
    - an explicit `until` is never extended or moved. If the actual
      materialization instant leaves fewer than `max_runs` grid slots inside
      it, return `SCHEDULE_STALE`; the effect fails honestly and the existing
      settlement refunds. Reachability is measured from materialization, which
      also covers `starts_at is None` because the runtime anchors at creation.
    - `until` absent -> the horizon is the count; the runtime anchors at
      creation/`starts_at` and delivers exactly `max_runs`, so nothing needs
      changing.
- `services/shop_task_effect.py` (required call site; see scope note below)
  - the local equality/re-anchor implementation (`_grid_slots`,
    `_first_grid_slot`, `_reconcile_materialized_schedule`) is removed; the
    handler calls the planner policy and raises `SCHEDULE_STALE` honestly.
    `SCHEDULE_STALE` remains importable from the effect module.
- No prompt, `managed_directives`, event-trigger, panel, calendar, payment,
  runtime/queue, UI or production write.

**Scope note.** The assignment named `services/shop_task_plan.py` as the single
product file. The r6 defect is implemented in
`services/shop_task_effect.py::_reconcile_materialized_schedule`; a plan-only
change cannot alter the call site. The substantive policy was moved into the
planner file and the effect change is limited to importing/calling it and
removing the old local function. The alternative was leaving the reviewed
defect unfixed. Everything else stayed untouched.

## Tests

- `tests/test_shop_task_schedule_provenance_r7.py` (new): structural
  provenance; explicit `until` equal to the old preview last slot is not
  extended; explicit three-run control; count-only interval/calendar N3 with
  `starts_at is None`; explicit unreachable interval/calendar N4 with
  `starts_at is None` fails `task_schedule_unreachable`; the exact r5
  late-payment shape (`starts_at` + `until` + `max_runs=3`) fails before any
  directive exists.
- `tests/test_shop_task_root_fix_r6.py`: the two equality/re-anchor tests were
  replaced by corrected provenance expectations; the delayed-materialization
  integration test now uses a count-only plan with no `starts_at`.
- `tests/test_interval_term_2026_12_04.py::test_until_earlier_than_run_span_stops_at_until`:
  the shop layer now rejects that incoherent promise before payment, so the
  directive-runtime "explicit `until` is a hard stop" property is asserted
  directly through `create_directive` instead of the shop materialization.

Results (Python 3.12 venv `/scratch/oc-abvenv312`):

| File | What |
|---|---|
| `results/green_pytest_focused.txt` | 94 passed: r5 + r6 + r7 + personality task effects + interval term |
| `results/green_pytest_related.txt` | 79 passed: agentic execution, calendar fix/indefinite, preview term, task delivery state |
| `results/green_probe_r7.json` | `probe_r7.py` OK: explicit-equals-last-slot -> stale; count-only -> 3; calendar short/fit |
| `results/preexisting_base_failures.txt` | 4 failures on exact base `627b9cff` with the r7 tracked changes stashed: claims/settlement assembly, not r7 |

## Carried findings (not fixed in this slice, same task next)

- **R5-J2 semantic event vs literal substring.** An independent check found a
  semantic event request (weather/parking description) compiling to a literal
  `text_contains` substring instead of semantic event matching; the literal
  control worked. Event triggers/`managed_directives` were explicitly out of
  this slice. Needs a targeted plan/event-binding fix + independent check under
  the same task.
- **R4-F3 independent confirmation on saved r5.** Evidence
  `evidence/shop-task-r5-independent/ses_d954f6b6fffeyGFNShxO6tdsi8/n3-late-payment-reply.json`
  (line 549 area) shows the promised 3 runs delivering 2 after payment delay,
  directive `completed`, order `delivered` (r5 candidate; old
  `managed_directives.py:1422` path). This r7 materialization check turns that
  delayed shape into an honest `task_schedule_unreachable` failure/refund
  instead of a false delivery; the independent journey still needs re-running
  on the combined candidate.
- Calendar count-only plans whose paid `expires_at` is shorter than the
  requested occurrences were not changed (only `trigger.until` was in scope);
  expiry semantics are otherwise untouched.

## Limitations

No live Telegram/rendered UI/payment test, no deploy and no workflow DB write.
These are targeted SQLite/grant/directive tests on the exact source, not full
epic acceptance. The reviewer's independent execution remains required.
