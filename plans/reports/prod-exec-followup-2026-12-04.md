# Production-exec follow-up 2.58.303 — DEF-1, OBS-1, OBS-2

**Date:** 2026-12-04 (r2 corrective 2026-12-04)
**Branch:** `fix/prod-exec-followup-2-58-303`
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/prod-exec-followup-2026-12-04-15b516f81b1e-c40e7414`
**Base:** `b0890864c` (`release-2-58-303` tip; product freeze `f25732a2f`, deployed 2.58.303)
**Prior candidate:** `0f69c2246` (independent review `e88ecb7a7`: NEEDS_FIXES)
**Scope:** fix only the three reproduced live defects from
`plans/features/epic-living-personality/evidence/product-acceptance-2.58.303.md`
(commit `54c0e7953`). No schema change, no Stars, no live messages, no deploy.

## r2 corrective (review findings)

1. **DEF-1 for `loop` steps was NOT fixed in r1; the previous report claim
   was false.** `_execute_loop` built `_GatedLoopRouter` without
   `expires_grace_seconds` and with the executor `now_fn` (a wall clock)
   instead of the claimed-run instant, so the loop's final delivery was blocked
   with `reason=expired` at the term boundary. Fixed in `_execute_loop`:
   `expires_grace_seconds=ctx.expires_grace_seconds` and
   `now_fn = claimed ctx.now` (same rule as `_step_live_gate`).
   `claim_step` now uses the same `_run_expired(row, now=ts)` rule instead of a
   bare `expires+grace`, closing the reviewer's "grace without `is_missed`"
   residual.
2. **OBS-2 matched negated wording.** `explicit_separate_messages` now checks
   the separation term inside each candidate span against a local clause
   negation guard (`не/без/нет/никак`, `not/no/without/never/n't`). Negated
   requests keep one message; the contrast «не одним сообщением, а каждым
   отдельно» stays positive because the separation term sits in the
   un-negated contrast clause. Added negative tests for all reviewer phrasings
   plus that contrast case.

## Changed seams

| File | Change |
|---|---|
| `services/managed_directives.py` | DEF-1: `INTERVAL_EXPIRY_GRACE_SECONDS=300`, `_interval_expiry_grace()`, `_run_expired()`; runner/step/loop gates use the bounded grace and the claimed-run clock; `claim_step` uses `_run_expired`. |
| `services/shop_execution.py` | OBS-1: `settle_directive()` keeps a multi-run order `executing` while the directive is active/paused; settles on terminal state. |
| `services/response_extent.py` | OBS-2: deterministic `explicit_separate_messages(query)` with a local negation guard. |
| `services/direct_chat_service.py` | OBS-2: `_separate_answer_parts()` + `_send_direct_answer(..., separate=)` sends each requested part through the existing delivery primitive. |
| `tests/test_prod_exec_followup_2026_12_04.py` | New contract tests (33): deliver and loop boundaries, missed slots, OBS-1 lifecycle, OBS-2 positive/negated/cancel/fail/end-to-end. |
| `tests/test_shop_task_delivery_state.py` | Corrected the one obsolete multi-run assertion superseded by OBS-1 (same intent: delivery proof survives a revision bump, plus later term end must not refund). |

## DEF-1 — interval task loses its last occurrence

**Cause.** The last grid slot of `every P, max_runs=N` coincides with
`expires_at` (live: `created+178`, slot `+180`). The runner expired at
`ts >= expires_at`, `claim_step` rejected the step, and the loop gate's final
delivery re-expired the admitted run.

**Fix.** An interval occurrence may run at the boundary and within
`min(period, 300 s)` of `expires_at`; it is refused once the following grid
slot has arrived (`is_missed`). Applied to the runner pre-check, per-step
re-check, `claim_step`, the deliver live gate and the loop gate (loop uses
`ctx.now` and `ctx.expires_grace_seconds`). `at` behaviour is unchanged.

**RED on `0f69c2246` (deliver + loop probe).**
- deliver: `test_interval_last_occurrence_survives_the_term_boundary[-1]`
  → 2 of 3 (`['ТИК','ТИК']`); `[0]` also failed.
- loop: `test_interval_loop_last_occurrence_survives_the_term_boundary[-1]`
  and `[0]` → only 2 of 3; third loop final delivery blocked
  (`reason=expired`), reproducing the reviewer's probe.
- missed loop: not fired.

**GREEN (r2).** Deliver and loop at `expires = last_slot-1 / last_slot /
last_slot+1`: 3/3 delivered, directive `completed`, `run_count=3`. Missed
occurrence (`expires=last_slot`, tick at the following slot `+240`) → 0 sends,
`expired` for both deliver and loop; no-runs + late tick `+200` → 0 sends,
`expired`. Grace bound `min(period, 300)` is unit-pinned.

**Actual term rule (corrected wording).** The grace deliberately allows a
slot scheduled inside the term to execute at/after `expires_at`; for the
`expiry_delta=-1` case the occurrence runs after the term by design. For an
interval with no `max_runs`, a slot up to the grace bound after the term can
be an extra occurrence. This is the intended bound, not "no run after term".

## OBS-1 — multi-run order showed «Выполнено» while still live

**Cause.** `ShopOrderExecuteWorker.settle_directive()` confirmed the order as
`delivered` on the first `delivery_confirmed` occurrence, regardless of the
directive still being `active` with further runs.

**Fix.** While the directive is `active`/`paused`, the order stays
`executing` (the panel shows the existing honest «Запланировано», never
«Выполнено»). On terminal state: delivered if a real occurrence happened;
expired/cancelled without delivery still takes the existing
fail/refund/attention path. A one-shot `at` run settles `completed` inside
`complete_step`, so it is still delivered immediately.

**RED (parent).** `test_multi_run_task_order_stays_executing_until_directive_completes`
→ order was `DELIVERED` after the first run.
**GREEN.** After run 1: order `EXECUTING`, directive `active`; after run 2:
order `DELIVERED`, directive `completed`. One-shot test still delivered
immediately. `test_delivered_multi_run_task_expiring_later_is_not_refunded`:
delivered then expired → `DELIVERED`, no refund/attention change.
**Corrected obsolete test.** `test_edited_directive_still_proves_completed_delivery`
now asserts the delivery proof survives the revision bump, settlement stays
pending while live, and the order settles delivered after the term ends.

## OBS-2 — “each as a separate message” ignored on the direct path

**Cause.** Directive `deliver`/`loop separate` handled multi-message output,
but the direct reply path had no delivery instruction, so the Writer answer
was sent as one message.

**Fix.** `explicit_separate_messages(query)` recognises only an explicit,
non-negated “separate/own messages” request. `_send_direct_answer` then splits
on blank-line paragraphs using the existing directive splitter
(`_split_separate_messages`, same cap), with a line-list fallback, and calls
the same delivery primitive once per part. No directive, no second send path,
no plan duplication; sequential awaits preserve cancellation, a failed part
stops the batch. Rich/lore/deep-research artifacts keep single-artifact
delivery.

**RED on `0f69c2246`.** Detector absent/`separate=` rejected; and the negated
phrases «Не отправляй отдельными сообщениями, пришли одним», «Не нужно
отдельными сообщениями — всё одним сообщением», «Без отдельных сообщений,
пожалуйста», «Не присылай отдельно, всё одним сообщением», «Пришли тремя
фактами, но не отдельными сообщениями», «Do not send each fact in a separate
message» all returned **True** (false positive).
**GREEN (r2).** All ten negative phrases → False; positives including «Не
одним сообщением, а каждым отдельно» → True. Paragraphs/line lists → 3
distinct sends with distinct ids; no request → one message; cancellation after
part 2 stops part 3; failed part stops the batch; real Direct turn via
`tests/test_p0t_reply_target._run` → 3 real `send_message` texts.

## Tests run (r2)

* New: `tests/test_prod_exec_followup_2026_12_04.py` — **33 passed**.
* Task/agentic 6 files (`managed_directives`, `schedule_calendar`,
  `prod_agentic_delivery`, `shop_task_delivery_state`,
  `shop_agentic_execution`, new) — **169 passed**.
* Personality/task + Direct/prompt set (16 files: personality/task,
  direct-chat, p0 hc egress, mca23, asap7, p0t reply, evol reply consumers,
  bgs02, decision-making, p0 trigger, prompts core, expression isolation,
  image-edit derivation) — **633 passed**.
* Loop boundary explicitly: deliver + loop, 4 boundary cases — **4 passed**
  (also part of the 33).
* Broad `-k "shop or directive or schedule_calendar or action_grant"` —
  **787 passed, 4 failed**; the 4 are the same pre-existing
  `test_shop_durable` union + 3 `test_shop_union_grants` failures seen on the
  base.
* Pre-existing on base `b0890864c` (verified with `git stash`): 5
  `test_lore_compiler_round1020.py` (`FakeLLM.generate` lacks `role`) and 4
  `test_asap2_clar_contract.py`/`test_soul1_composer_parity_off.py`
  (ChatClock seconds / payload legend drift). On the candidate the same 9
  fail; one extra `test_24_second_turn_sees_original_request_bot_question_answer`
  is an order/timing flake around `FireAndForget`/`FakeDB` (passes on rerun;
  not a deterministic regression).
* `python -m compileall` on the four changed modules + new test — OK.
* `git diff --check` — OK.

## Residual risk / honest limits

* **Post-term grace is real:** a slot inside the term may execute at/after
  `expires_at` within `min(period, 300 s)`; for unbounded `max_runs` that can
  be an extra occurrence. It is refused once the following slot arrives.
* **Weekday intervals:** after the last in-term run the next allowed grid slot
  can be a weekend away; the directive (and a shop order) can stay
  `active`/`EXECUTING` until that slot's tick, then expire. No data loss; label
  latency only. For plain intervals the same window is at most one period.
* **OBS-1 product decision:** a paid multi-run task that delivers 1 of N and
  then expires/fails settles `DELIVERED` with no partial refund/attention.
  This is unchanged from the previous settlement rule for performed actions;
  it needs a separate product decision if partial refunds are wanted.
* **OBS-2 line fallback** splits any 2–20 non-empty lines when no blank-line
  paragraphs exist, so a multi-line single artifact/code block can be
  over-split. Split parts pass `style_outcome=None` (the style pass already
  ran on the full answer); ledger/`remember_bot_reply` store the full answer
  under the first id, matching `send_chunked_reply`.
* **A single-paragraph answer** mixing several items in one line cannot be
  split without semantic guessing; it stays one message.
* Explicit separate-message requests combined with `rich`/`lore`/
  `deep_research` keep the single-artifact document path by design.
* A behavior step (personality overlay) at the exact term end still uses its
  own exact `expires_at` bound; DEF-1 covers deliver/loop steps, the reported
  defect.
* Live Telegram E2E of the positive and negated direct split, and a live
  loop-at-boundary check, remain post-deploy acceptance; the code paths are
  proved here with real runner/executor/storage and a fake Telegram transport.

## Safety / cleanup

No schema, migrations, flags, prompts, Stars, live messages or deployment.
The only temporary process was a local debug run (no repo artifacts); it was
stopped. The worktree is retained for review/integration.
