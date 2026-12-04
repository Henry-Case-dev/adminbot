# FREE-TASK-EXECUTION-01 — ordinary/deferred free tasks really execute

Base: `6d1e66862` (deployed 2.58.310).
Branch: `feat/free-task-execution-01`.
Scope: owner audit 2026-12-05 §2 (free task executor is not just a category).

## Contract implemented

* The single L1 plan gained one optional typed field `free_task`:
  `{needed, kind: message|reminder|addressed|analysis|composite, text, goal,
  parts, due {day_offset,hour,minute}, capabilities}`.
  The L1 model decides the meaning; code only validates the closed shape
  (`services/direct_l1.normalize_free_task`). No phrase list, synonym table,
  regex or second classifier was added.
* The canonical L1 system prompt stays byte-identical (sealed). The free-task
  field is described as context DATA by `DIRECT_L1_FREE_TASK_ADDENDUM` in the
  same existing L1 call (the existing diagnostic-addendum precedent), and only
  when the free-task runtime is configured.
* `services/free_tasks.py` is a thin adapter over the EXISTING durable
  directive store/runner/scheduler (`services/managed_directives`):
  * `create_free_directive` writes `source_kind="free"`, `grant_id=""` into
    the same `action_directives` / steps / events tables; no grant row and no
    new queue/scheduler is created;
  * deferred work survives a restart because the row, per-step lease, step
    state and multi-part delivery cursor are durable;
  * immediate work is claimed with the same atomic lease and executed by the
    same `DirectiveRunner` in the turn; the background tick cannot run the
    same occurrence concurrently;
  * duplicate submissions collapse through the existing idempotency key and
    `INSERT OR IGNORE`; a completed/in-flight delivery is never re-sent
    (`_deliver_parts` in-flight cursor, same as the paid path).
* Free-safe authority:
  `managed_directives.is_free_loop_tool` subtracts every
  grant class + paid media + admin from the existing `action_policy`
  classification. `_validate_free_steps` allows only `deliver`, `noop` and a
  `loop` with those free-safe tools. `tool`, `behavior`, moderation, Stars,
  grant, paid media, identity change and external send are refused at
  creation; the runner skips every grant branch for a free row.
* Adapter `submit_plan` maps the validated plan:
  * `message|reminder|addressed` → one `deliver` step per text/part;
  * `analysis|composite` → the existing deterministic capability → tool
    derivation (`direct_execution.derive_simple_steps`) filtered by
    `is_free_loop_tool`, then the existing `loop` step (same tool loop /
    Writer / delivery path);
  * local wall-clock `due` → `chat_clock.local_wall_to_utc` (server zone from
    `Chat_Time_Context`), never a model-supplied UTC timestamp;
  * addressed target/reply anchor comes from the validated plan/context, not
    from free_task text; no chat/user authority is accepted from the field.

## RED on base `6d1e66862`

Probe in a clean detached checkout of the base:

```
free_task field: MISSING
create_free_directive: False
```

The full new suite on the base fails at collection:
`ImportError: cannot import name 'free_tasks' from 'services'`.
Thus on base an ordinary/deferred plan creates no execution/durable job.

## GREEN on the candidate

Commands (worktree): `py -3 -m pytest ...`

* `tests/test_free_task_execution.py` — **15 passed**
  (plan normalization; invalid/non-ordinary ignored; durable free row with
  zero grant rows; restart + exactly-once; duplicate submission idempotency;
  immediate chat/reply addressing; composite parts once; paid/sensitive/
  behavior/tool refusal; free tool classification; deferred Writer
  acknowledgment vs immediate suppression; duplicate-event adapter; analysis
  step declares only free tools).
* `tests/test_managed_directives.py` — **41 passed** (paid path unchanged).
* `tests/test_evol018_prompt_audit.py` + `tests/test_prompt_migrations.py` —
  **51 passed** (prompt bytes/seals unchanged; audited file count 375 → 376
  only because `services/free_tasks.py` was added, candidates 88/86
  unchanged).
* `tests/test_direct_chat_prompts.py`, `test_direct_chat.py`,
  `test_direct_chat_handlers.py`, `test_direct_chat_concurrency.py`,
  `test_direct_l1_l1d_contract.py`, `test_shop_natural_purchase.py` —
  **357 passed**.
* `tests/test_shop_natural_purchase.py`, `test_managed_directives.py`,
  `test_managed_directives_full_sequence_2026_12_04.py`,
  `test_action_runtime_plan.py`, `test_action_runtime_contract.py` —
  **207 passed, 2 pre-existing failures** (the same two fail on a clean
  `6d1e66862` checkout: shop grant fixture clock drift, unrelated to this
  change).
* `tests/test_asap2_clar_contract.py`, `test_asap_speech_r3b_canon.py`,
  `test_direct_l1_l1d_contract.py`, `test_lp12b_social_selection.py`,
  `test_speech_p0_corrective_l1_route.py`, `test_post_asap5_w1_writer_core.py`,
  `test_post_asap5_w2_tech_reasoning.py`,
  `test_asap_fc_voice_l1_decision_profile.py`,
  `test_evol_evidence_routing.py`, `test_p0_goal_media_2026_11_25.py`,
  `test_evol_w17_small_canon_reqs.py` — **275 passed, 2 pre-existing**
  (`test_24_truncated_window...`, `test_33_composer_on_off...`; both fail on
  clean base too).
* `python -m compileall` on all changed modules and `git diff --check`: OK.

## r1 corrective (review 720324718, B1/B2/B3)

### B1 — exactly-once under an expired lease

- `claim_step(..., free_task=True)` now reads the durable `executing` marker.
  If a free step is `running` with an expired lease and no resumable
  delivery/loop cursor, a second worker gets
  `step_outcome_unknown` and resolves it as `STEP_UNKNOWN` **without calling
  the executor**. A resumable cursor (`delivery.cursor` without `in_flight`
  or a saved `loop_text`) is the only allowed reclaim.
- `renew_step_lease` and `step_lease_heartbeat` renew both the step and
  directive leases while the executor runs (including the LLM-generation
  phase). Every free `_GatedLoopRouter` tool dispatch and every
  `_deliver_parts` send calls the same `lease_guard`; a stale worker stops
  before the next effect.
- Free runner checks the attempt marker; if the worker no longer owns the
  step, it executes nothing and writes nothing (the real owner or the explicit
  stale-lease recovery decides the outcome). See R2 corrective below for the
  transient-store case.
- RED on `1a5e31c1d`: `test_expired_lease_never_runs_free_step_twice` →
  `{'A': 1, 'B': 1}`. GREEN now: exactly one executor run
  (`{'A': 1, 'B': 0}`), B reason `directive_step_outcome_unknown`; further
  ticks execute nothing. Deferred restart test remains green.

### B2 — clean immediate failure leaves Writer work

- `submit_plan` no longer treats `DirectiveRunResult.ok` as delivery. It reads
  the durable final directive and suppresses the Writer only for
  `STATE_COMPLETED` + `delivery_confirmed`, a partial delivery, or an honest
  outcome-unknown. A clean `STATE_FAILED` with zero completed steps returns
  `suppress_writer=False`.
- RED on `1a5e31c1d`: failing sender → `suppress_writer=True`, no message.
  GREEN now: `suppress_writer=False`, `reason="failed"`, directive
  `state=failed`, sender attempted once; successful immediate still suppresses
  Writer and sends once.

### B3 — no truncation and newline preservation

- `normalize_free_task` no longer uses the 4096 service-description cap for
  delivery text. `_normalize_delivery_text` collapses spaces/tabs but keeps
  `\n`/parts intact; the existing `_deliver_parts` / `_split_platform_message`
  splits a >4096 message into Telegram-sized physical messages.
- RED on `1a5e31c1d`: 5000-char text → 4096 (904 lost). GREEN now: 5000 chars
  retained, delivered as 2 physical messages, all `a` content and internal
  newlines preserved.

### Non-blocking fix

- Per-turn `free1:<sha256>` idempotency key (chat/message id/kind/content/due
  components/targets) makes a retry at `now+1` return the same immediate
  directive; no second send. `test_retry_at_next_second...` proves it (RED on
  `1a5e31c1d`: two directive ids, two sends).

### r1 metrics

- `tests/test_free_task_execution.py` — **19 passed** (15 old + 4 new
  blocker/non-blocking tests).
- `tests/test_managed_directives.py` — **41 passed**.
- `test_evol018_prompt_audit.py` + `test_prompt_migrations.py` — **51 passed**.
- Direct/Chat/Shop — **357 passed**.
- Managed/Shop/Action — **207 passed, 2 pre-existing** (`test_failed_part...`,
  `test_shop_preview...`; same on clean `6d1e66862`).
- Prompt/byte — **275 passed, 2 pre-existing** (`test_33...`, `test_24...`;
  same on clean `6d1e66862`).

## r2 corrective (review db6c550be, R2-B1/R2-B2)

### R2-B1 — attempt-marker failure is not a completed step

- `mark_step_attempt_result` returns `(ok, reason)` and distinguishes:
  * `(False, directive_store_unavailable)` — transient store failure;
  * `(False, directive_step_busy)` — foreign owner/terminal row.
- On store failure the free runner **does not call `complete_step`**. It
  releases its step/directive lease (best effort) and exits, so the directive
  stays `active`/retryable; the next successful scheduler tick executes and
  delivers exactly once.
- On foreign ownership the runner writes **nothing** — no `STEP_SKIPPED`, no
  overwrite.
- `complete_step` gained `expected_worker_id` (CAS on `lease_owner`) and
  `allow_stale_lease` (recovery only when the lease is actually expired).
  Free transitions pass `expected_worker_id=self.worker_id`; the claim-refusal
  recovery uses `allow_stale_lease=True`.
- RED on `f2700aecf`: controlled store failure on `directive_step_attempt` →
  `result.reason='completed'`, `state=completed`, `completed_steps=0`,
  `delivery_confirmed=False`, `sent=[]`. GREEN: state stays active, 0 sends;
  retry delivers once. Foreign-owner `complete_step` is refused with
  `directive_step_busy` and the RUNNING row is untouched.
- **At-most-once boundary (conscious decision):** if the process dies after
  the `executing` marker but before the first delivery checkpoint, a later
  worker resolves the step as `STEP_UNKNOWN` and does **not** re-execute. This
  is at-most-once, not guaranteed delivery; it prevents duplicate external
  effects and is recorded here explicitly.

### R2-B2 — Writer suppression follows durable final state

- `free_tasks.submit_plan` now computes `completed` from
  `final.state == STATE_COMPLETED and delivery_confirmed(final)`, never from
  `run.state`. A repeated submit of an already completed directive (the in-turn
  runner gets `directive_no_due`) still returns `suppress_writer=True` and
  `reason="delivered"`; one send total.
- Narrow scheduler/in-turn race: if the background scheduler owns the
  directive's lease before the in-turn `run_directive`, the final state is
  active with a live owner. The adapter returns `suppress_writer=True`
  (`reason="in_progress"`), so the Writer does not answer in parallel with the
  background delivery. No second scheduler was added.
- RED on `f2700aecf`: second submit → `suppress_writer=False`,
  `reason='directive_no_due'` despite `final.state=completed`; race probe →
  `suppress_writer=False`. GREEN: both `True`; exactly one send.

### r2 metrics

- `tests/test_free_task_execution.py` — **23 passed**.
- `tests/test_managed_directives.py` — **41 passed**.
- `test_evol018_prompt_audit.py` + `test_prompt_migrations.py` — **51 passed**.
- Direct/Chat/Shop — **357 passed**.
- Managed/Shop/Action — **207 passed, 2 pre-existing**.
- Prompt/byte — **275 passed, 2 pre-existing**.

## r3 corrective (review 9af7b051e, R3-B1)

### Atomic immediate create+claim

- `create_free_directive` gained `claim_worker_id`/`claim_lease_seconds`.
  For an immediate task the INSERT writes `lease_owner=in-turn worker` and
  `lease_until=now+lease` in the same transaction as the row. The in-turn
  adapter executes that exact claim through the existing `run_claim`; there is
  no second claim and no scheduler window.
- The background `claim_due` cannot take the row while the in-turn lease is
  live. If the process dies, the lease expires and the ordinary scheduler
  recovery claims the same row; deferred restart semantics are unchanged.
- RED on `f06358acb`: scheduler grabs the directive between create and
  `run_directive`; in-turn `suppress_writer=True` (`reason='in_progress'`),
  then a clean failing background sender leaves `sent=0`, `final=failed` —
  user gets neither delivery nor Writer. GREEN: the background claim cannot
  happen by construction; in-turn owns the row, and a clean in-turn failure
  returns `suppress_writer=False` so the Writer answers.

### Writer decision follows confirmed durable facts

- `in_progress` now requires `lease_until > now` **and** a lease owner; an
  expired lease does not suppress the Writer.
- `_delivered_any` checks the durable step results for confirmed sends
  (`message_ids`/`delivered_count`/delivery cursor), not `completed_steps`
  alone. Writer suppression is now only:
  completed + delivery confirmed, confirmed partial delivery, or a live
  (strictly future) background lease.
- A clean failure, expired/stale lease, or `outcome_unknown` without any
  confirmed send lets the Writer answer. This closes the "assumption suppresses
  Writer" branch; the at-most-once unknown may still duplicate in the rare
  in-flight-crash case, which is the consciously accepted side of the
  no-silence guarantee and is documented below.
- Tests: partial send (one part delivered, second failed) →
  `suppress_writer=True`, `reason='partial_delivery'`; unknown with zero
  confirmed sends → `suppress_writer=False`; expired lease → no suppression.

### r3 metrics

- `tests/test_free_task_execution.py` — **26 passed**.
- `tests/test_managed_directives.py` — **41 passed**.
- `test_evol018_prompt_audit.py` + `test_prompt_migrations.py` — **51 passed**.
- Direct/Chat/Shop — **357 passed**.
- Managed/Shop/Action — **207 passed, 2 pre-existing**.
- Prompt/byte — **275 passed, 2 pre-existing**.

## Honest gaps

1. Live Telegram E2E was not run in this unit (Reviewer owns live acceptance
   through the existing Gateway). The durable/runner path is exercised with
   the real SQLite schema, real directive runner and real sender contract.
2. `analysis/composite` loop execution is covered structurally (free tool
   selection + refusal of paid/sensitive tools). A live LLM loop run in the
   test chat is left to the independent live acceptance.
3. Free tasks are one-off (`at`) by design; recurring free schedules are not
   introduced (that would be a separate product decision, not a reminder).
4. The canonical L1 prompt remains byte-identical; the `free_task` schema is
   carried by the existing L1 context addendum. If the runtime is not
   configured, the addendum is not injected and the model simply answers
   normally.
5. At-most-once unknown without confirmed sends now lets the Writer answer
   (no silence). If the process died after an in-flight Telegram send but
   before the confirmation checkpoint, the Writer answer can duplicate that
   rare unknown message. This is the deliberate side of the "never silence"
   guarantee; there is no exactly-once delivery claim for that crash window.
