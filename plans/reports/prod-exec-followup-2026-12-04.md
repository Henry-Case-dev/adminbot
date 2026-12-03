# Production-exec follow-up 2.58.303 — DEF-1, OBS-1, OBS-2

**Date:** 2026-12-04
**Branch:** `fix/prod-exec-followup-2-58-303`
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/prod-exec-followup-2026-12-04-15b516f81b1e-c40e7414`
**Base:** `b0890864c` (`release-2-58-303` tip; product freeze `f25732a2f`, deployed 2.58.303)
**Scope:** fix only the three reproduced live defects from
`plans/features/epic-living-personality/evidence/product-acceptance-2.58.303.md`
(commit `54c0e7953`). No schema change, no Stars, no live messages, no deploy.

## Changed seams

| File | Change |
|---|---|
| `services/managed_directives.py` | DEF-1: `INTERVAL_EXPIRY_GRACE_SECONDS=300`, `_interval_expiry_grace()`, `_run_expired()`; runner/step/loop gates use the bounded grace. |
| `services/shop_execution.py` | OBS-1: `settle_directive()` keeps a multi-run order `executing` while the directive is active/paused; settles on terminal state. |
| `services/response_extent.py` | OBS-2: deterministic `explicit_separate_messages(query)` signal (same family as `explicit_form_override`). |
| `services/direct_chat_service.py` | OBS-2: `_separate_answer_parts()` + `_send_direct_answer(..., separate=)` sends each requested part through the existing delivery primitive. |
| `tests/test_prod_exec_followup_2026_12_04.py` | New contract tests (22). |
| `tests/test_shop_task_delivery_state.py` | Corrected the one obsolete multi-run assertion superseded by OBS-1 (same intent: delivery proof survives a revision bump, plus later term end must not refund). |

## DEF-1 — interval task loses its last occurrence

**Cause.** `create_directive`/paid term make the last grid slot of
`every P, max_runs=N` coincide with `expires_at` (live: `created+178`,
slot `+180`). The runner expired at `ts >= expires_at` and `claim_step`
rejected the step at the same boundary.

**Fix.** An interval occurrence scheduled inside the term may run at the
boundary and within `min(period, 300 s)`. It is refused once the following
grid slot has arrived (`is_missed`), so a genuinely missed occurrence never
fires late/out of order. Applied to: runner pre-check, step re-check,
`claim_step`, and the loop/delivery live gate (same run clock).

**RED (parent).** `test_interval_last_occurrence_survives_the_term_boundary[-1]`
→ `assert ['ТИК','ТИК'] == ['ТИК']*3`; `[0]` also failed. Third occurrence
was `skipped/expired` as in production.
**GREEN.** Same test at term end `last_slot-1`, `last_slot`, `last_slot+1`:
3/3 delivered, directive `completed`, `run_count=3`.
**Negative.** A slot whose following slot already arrived (run at `+240`
for `expires=+180`) → 0 sends, `expired`; no runs at all + late tick (`+200`)
→ 0 sends, `expired`. Grace bound: `min(period, 300)` unit-pinned.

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
was asserting the old early settlement for a 3-run interval; it now asserts
the delivery proof survives the revision bump, settlement stays pending while
live, and the order settles delivered after the term ends (same intent, new
multi-run contract).

## OBS-2 — “each as a separate message” ignored on the direct path

**Cause.** Directive `deliver`/`loop separate` handled multi-message output,
but the direct reply path had no delivery instruction, so the Writer answer
was sent as one message.

**Fix.** `explicit_separate_messages(query)` recognises only an explicit
“separate/own messages” request (never an ordinary “list three facts”).
`_send_direct_answer` then splits on blank-line paragraphs using the existing
directive splitter (`_split_separate_messages`, same cap), with a line-list
fallback for numbered/bulleted facts, and calls the same delivery primitive
once per part. No directive, no second send path, no plan duplication;
sequential awaits preserve cancellation, a failed part stops the remaining
batch. Rich/lore/deep-research artifacts keep single-artifact delivery.

**RED (parent).** Detector absent; `separate=` kwarg rejected
(`TypeError`); end-to-end direct turn produced one message.
**GREEN.** Detector positives/negatives; paragraphs and line lists → 3
distinct sends with distinct ids; no request → one message; cancellation
after part 2 stops part 3; failed part stops the batch; real Direct turn via
`tests/test_p0t_reply_target._run` → 3 real `send_message` texts.

## Tests run

* New: `tests/test_prod_exec_followup_2026_12_04.py` — **22 passed**.
* `test_managed_directives.py`, `test_schedule_calendar.py`,
  `test_prod_agentic_delivery_258302.py`, `test_shop_task_delivery_state.py`,
  `test_shop_agentic_execution.py`, new file — **157 passed**.
* `test_shop_personality_task_effects.py` (with the above task suites) —
  **98 passed**.
* Direct path: `test_direct_chat.py`, `test_direct_chat_prompts.py`,
  `test_p0_hc_egress_c2.py`, `test_mca23_phase2.py`,
  `test_mca23_response_plan.py`, `test_asap7_direct_l1.py`,
  `test_p0t_reply_target.py`, `test_evol_reply_context_consumers.py`,
  `test_bgs02_egress_observation.py`, `test_decision_making_round1026.py`,
  `test_p0_trigger_force_l1.py` — **364 passed, 5 pre-existing failures**
  (`test_lore_compiler_round1020.py`: fake LLM lacks `role` kwarg, unrelated
  to the changed files).
* Prompt/expression: `test_p0_prompts_core.py`,
  `test_expression_isolation_followup.py`,
  `test_direct_execution_image_edit_derivation.py` — **25 passed**.
* Extent/composer batch — **146 passed, 4 pre-existing failures**
  (`test_asap2_clar_contract.py`, `test_soul1_composer_parity_off.py`:
  ChatClock seconds / payload legend drift). Two were re-run on the
  untouched parent with `git stash`: same failures, so not caused by this
  change.
* `python -m compileall` on the four changed modules — OK.
* `git diff --check` — OK.

## Residual risk / honest limits

* A split part is still one Telegram message per part only when the Writer
  produced paragraph/line boundaries. A single-paragraph answer that mixes
  three facts in one line cannot be split without semantic guessing; it is
  sent once (no force-split).
* Explicit separate-message requests combined with `rich`/`lore`/
  `deep_research` keep the single-artifact document path by design.
* An interval directive whose next grid slot lies after `expires_at` stays
  `active` until that slot's tick (at most one period) before it expires; the
  shop order stays `executing` during that window. No run is delivered after
  the term; this is the bounded consequence of the same grace.
* A behavior step (personality overlay) scheduled exactly at the term end
  still uses its own exact `expires_at` bound; DEF-1 covers delivery/loop
  steps, which are the reported defect.
* Ledger/`remember_bot_reply` store the full answer under the first delivered
  id for a split reply, matching the existing `send_chunked_reply` precedent
  for multi-chunk answers.

## Safety / cleanup

No schema, migrations, flags, prompts, Stars, live messages or deployment.
The only temporary process was a local debug run (no repo artifacts); it was
stopped. The worktree is retained for review/integration.
