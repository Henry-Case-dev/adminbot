# SHOP-AGENTIC-EXECUTION-01 r6 — R5-F1, R5-F2, R4-F3 delayed confirmation

- **Role:** Builder (planner owner `ses_d96be2e8bffej2Xjb8ioGMxIUb`). Corrected
  candidate + evidence for independent review; **not** self-approval.
- **Base / reviewed candidate:** `28465d1106f95b1c1a6ab8fecbcdce8663b39d73`
  (tree `d81c05c9960e89472dc349650135e8754d47c2ec`), parent
  `1fd2908deeefa0e438e639404270f1c4ea0b8fa9`. Independent r5 review:
  `evidence/shop-task-r5-review-inputs/REVIEW-r5.md` → Needs Fixes.
- **Write scope:** `services/shop_task_plan.py`, `services/shop_task_effect.py`,
  `tests/test_shop_task_root_fix_r6.py`, `evidence/shop-task-root-fix-r6/**`.
  No panel/handler/web/calendar/claims/settlement/store/deploy/remote writes.
  `services/shop_panel.py` is owned by the active visual author; a small
  proposed confirm-time diff is in `panel-proposed-diff.md` (not applied).

## Confirmed defects (source findings in REVIEW-r5)

- **R5-F1** — the effect preview ran the calendar counter for an `event`
  trigger, which returns 0, storing `Не более 0 запусков (срок)` in
  `directive.targets.preview`.
- **R5-F2** — `_schedule_volume_problem` called `count_scheduled_runs` without
  `max_runs`, walking the whole grid to `until` (≈31.5M steps for 1 s × 365
  days × N=3).
- **R4-F3 (delayed confirmation)** — a plan coherent at preview
  (`starts_at`/`every`/`until`/`max_runs`) lost a slot when
  confirmation/payment/materialization happened after the first slot, then
  completed and settled as delivered (promise 3, deliver 2).

## Fix

### R5-F1 — event volume uses the event contract (`shop_task_plan.py`)
`count_scheduled_runs` now handles `event` explicitly: an event task has no
wall-clock grid, so its volume is exactly the requested `max_runs` (0 when no
count was requested). The effect preview therefore shows the model's real end
condition / `ожидаемо N запусков`, never `Не более 0 запусков`.

### R5-F2 — bounded reachability (`shop_task_plan.py`)
`_schedule_volume_problem` passes `max_runs` to `count_scheduled_runs`, whose
loop already stops at the cap. Reachability is proven in **at most `max_runs`
grid steps** (3 for N=3), not by enumerating a 31.5M-slot grid. The grid is the
existing `schedule_calendar` (`first_interval_slot`/`next_interval_slot`/
`first_occurrence`/`next_occurrence`); no duplicate scheduler and no artificial
product deadline/count limit. `max_runs` is the plan's own requested count.

### R4-F3 — preserve the accepted run count across a materialization delay (`shop_task_effect.py`)
`TaskEffect.handler` revalidates the frozen schedule against the **actual
materialization instant** before `create_directive` (before first
materialization), via `_reconcile_materialized_schedule`:

- reachable ≥ `max_runs` → unchanged;
- no own `until` (or `starts_at` absent) → the runtime already runs exactly
  `max_runs`; unchanged;
- unreachable with a **derived** deadline (exactly the last requested slot from
  the preview anchor) → re-anchor the grid to the materialization instant and
  move that derived deadline to the new last slot. Count and interval are
  preserved; only absolute times shift by the delay. The stored preview is
  recomputed so it matches the materialized schedule;
- unreachable with an **explicit** deadline → never extend it. An explicit
  **earlier** deadline is kept (the runtime stops honestly at the user's own
  bound; the preview shows the effective count). An explicit **later** deadline
  the delay can no longer satisfy fails the effect with `task_schedule_unreachable`
  (no false delivered; the existing settlement refunds).

Runtime completion semantics are unchanged; the directive's own `until`/anchor
reflect the reconciled schedule, and `create_directive` extends the grant to the
new schedule floor.

## Boundary map (confirm → payment → materialize → runtime → settle)

| Stage | Owner / file | r6 action |
|---|---|---|
| Confirm (plan freshness) | `shop_panel.py::task_plan_is_current` (visual author) | **proposed** reachability check in `panel-proposed-diff.md` (not applied) |
| Payment | `shop_payment`/`shop_execution` | no change |
| Materialize | `shop_task_effect.py::TaskEffect.handler` (this scope) | **implemented** revalidate + re-anchor / fail |
| Runtime | `managed_directives.DirectiveRunner` | unchanged (uses reconciled `until`/anchor) |
| Settle | `shop_execution.ShopOrderExecuteWorker.settle_directive` | unchanged (no false delivered because materialization is coherent) |

The deterministic guarantee is at materialization. The proposed confirm-time
check would reject a stale plan **before payment** so the user re-confirms the
changed terms; that file is out of scope and must be coordinated with the
visual author after their freeze.

## Evidence

| File | What |
|---|---|
| `probe_r6.py` | RED/GREEN probe (event preview, long-grid call count, delayed materialization runtime) |
| `results/red_r5_candidate.json` | RED on `28465d110`: event preview `Не более 0 запусков`; long grid **capped at 1001** calls (unbounded enumeration, stopped without the heavy loop); delayed materialization **2 runs**, order **delivered** |
| `results/green_r6_candidate.json` | GREEN: event preview real end condition; long grid **3** calls / 0.0 s; delayed materialization **3 runs**, delivered (re-anchored) |
| `results/green_pytest.txt` | 84/84 focused tests (r5 + r6 + effect + interval) |
| `results/real_llm_s2_s3.txt` | real configured LLM (`deepseek-v4-flash@apinet.cloud`): S2 `max_runs=3` (no `until`); S3 `trigger.user_id=7001` |
| `panel-proposed-diff.md` | exact small confirm-time reachability proposal for `shop_panel.py` (not applied) |
| `manifest.sha256` | evidence hashes |

### Real configured LLM (natural text, no hints)
- **S2** «через две минуты … повтори ещё два раза …» → `interval every 120`,
  `limits.max_runs=3`, **no `until`** (coherent: 3 runs).
- **S3** «… когда я напишу … на сообщения остальных это поручение не
  распространяется» → `event=message`, **`user_id=7001`** (author filter),
  `targets.addressed_user_id=7001`. Trusted author vs addressee preserved;
  registered author prompts byte-identical (seal `0ee487c8c750`).

## Verification run (this worktree, Python 3.12)
```
pytest tests/test_shop_task_root_fix_r6.py tests/test_shop_task_root_fix_r5.py \
       tests/test_shop_personality_task_effects.py tests/test_interval_term_2026_12_04.py -q
=> 84 passed
```
Pre-existing, out-of-scope failures on the untouched base (verified identical
with the r6 files reverted): `test_opposite_chatwide_task_purchase_is_refused`
and three shared-claim settlement tests (`test_two_compatible_shared_purchases_both_hold`,
`test_compatible_shared_behavior_overlays_coexist_and_survive_cancel`,
`test_reverse_free_agreement_zero_price_is_not_rejected`) — claims/settlement
assembly, no writes made there.

## Residual risks / gaps
- Confirm-time freshness is not fixed in-scope (panel owned by visual author);
  the materialization check is the deterministic backstop. Proposed diff in
  evidence; needs coordination.
- Re-anchoring shifts absolute times for a **derived** deadline (count/interval
  preserved). An explicit later deadline that the delay cannot satisfy fails
  honestly (refund) rather than re-confirm, because post-payment re-confirmation
  is a panel flow.
- Full natural journey (directive runtime + settlement) and rendered UI
  acceptance remain for the independent Reviewer/executor; this is Builder-level.
