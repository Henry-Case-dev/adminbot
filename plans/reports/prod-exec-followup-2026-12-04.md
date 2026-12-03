# Production-exec follow-up 2.58.303 — DEF-1, OBS-1, OBS-2

**Date:** 2026-12-04 (r2/r3/r4/r5 correctives 2026-12-04)
**Branch:** `fix/prod-exec-followup-2-58-303`
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/prod-exec-followup-2026-12-04-15b516f81b1e-c40e7414`
**Base:** `b0890864c` (`release-2-58-303` tip; product freeze `f25732a2f`, deployed 2.58.303)
**Prior candidates:** `0f69c2246` (review `e88ecb7a7`), `f9ae056fa`
(re-review), `1ca601c02` (r3 review `e8a8e2dc`), `a08100cbf` (r4 review
`daff20ce8`)
**Scope:** fix only the three reproduced live defects from
`plans/features/epic-living-personality/evidence/product-acceptance-2.58.303.md`
(commit `54c0e7953`). No schema change, no Stars, no live messages, no deploy.

## r3 corrective (review findings)

* **OBS-2 detector rewritten object/subordination-aware.** The clause-scoped
  guard in `f9ae056fa` still failed both ways:
  * false positives (split although the user rejected separate messages):
    «Не хочу, чтобы ты отправлял отдельными сообщениями», «Не надо, чтобы это
    было отдельными сообщениями», «Не нужно, чтобы ты делил на отдельные
    сообщения», «Я не хочу, чтобы ответ приходил отдельными сообщениями» —
    the negation sits in the main clause and governs the subordinate term;
  * false negatives (single although the user asked for separate messages):
    «Пришли без воды тремя отдельными сообщениями», «Без лишних слов пришли
    тремя отдельными сообщениями», «Не спеши но пришли тремя отдельными
    сообщениями» — an unrelated "без"/"не" suppressed a genuine request.

  The detector now classifies each separation term by its governing request:
  1. direct cue immediately before the term, only intensifier adverbs in
     between («не отдельными», «без отдельных», «не по отдельности») →
     negative;
  2. negated desire/send predicate governing the term, including across
     `, чтобы/что`; an adversative (`но/однако/зато`) anywhere between the
     predicate and the term means the clause is a positive contrast, not the
     object of the negation, so the predicate does not apply. Unrelated «без
     воды / без лишних слов / не спеши» are not predicates and do not negate;
  3. otherwise a non-negated imperative send/split verb must govern the term
     («пришли/отправь/напиши/раздели/сделай/дай …») → positive;
  4. contrast «не одним сообщением, а/но/однако/зато … отдельно» → positive;
  5. any remaining ambiguity → single (fail closed toward not splitting).

  Added tests for all four false-positive phrases, all three false-negative
  phrases, the existing nine negative phrases plus English, the contrast, and
  ordinary «не/без» text unrelated to messages.

## r4 corrective (review `e8a8e2dc`)

**One blocking case: positive adversative contrast was negative.** The r3
`_CONTRAST_RE` accepted only «а», and `_predicate_link_ok` looked for an
adversative only before the subordinate. So these seven phrases returned
`False` (single) although they ask for separate messages:

* «Не одним сообщением, но каждым отдельно»
* «Не одним сообщением, однако каждым отдельно»
* «Не одним сообщением, зато каждым отдельно»
* «Не одним сообщением, но отдельными»
* «Не хочу, чтобы ты присылал отдельными сообщениями, но пришли отдельными»
* «…, однако пришли отдельными»
* «…, зато пришли отдельными»

**Fix.**
* `_CONTRAST_RE` accepts `а | но | однако | зато` after «не одним/единым
  сообщением».
* `_predicate_link_ok` rejects the negative-predicate link when an adversative
  appears **anywhere** between the predicate and the term (not only before the
  subordinate), so a following contrast clause is a positive request.
* A candidate span is extended to the end of the sentence: a contrast clause
  may repeat «отдельными» without repeating «сообщениями», and the governing
  positive imperative lives in that clause.

**RED on `1ca601c02`.** All seven phrases → `False` (7 failed, 10 passed in the
detector test).
**GREEN.** All seven → `True`; negative contrast «Не одним сообщением, но
одним» → `False`; previous 16 negatives and 9 positives unchanged.

## r5 corrective (review `daff20ce8`)

**Blocking regression: negative contrast over-split.** Because contrast was
evaluated before predicate negation, a contrast clause that itself negates the
term was still positive. RED on `a08100cbf` (3 failed): «Не одним сообщением,
но не надо отдельными», «Не одним сообщением, но, пожалуйста, не надо
отдельными», «Не одним сообщением, но не надо отдельными сообщениями».

**Fix (minimal).** `_term_requests_separate` now evaluates direct negation,
predicate negation, post-term negation and a final one-message instruction
**before** contrast. Contrast remains the r4 `а/но/однако/зато` form; it is not
re-widened.

**Post-term negation** (cheap same-clause lookahead after the term, bounded at
`. ! ? ;`/newline) is now negative: «Отправь это. А теперь про отдельные
сообщения: не надо», «Отправь это одним сообщением, а отдельными сообщениями
не надо», «Пришли одним сообщением. А отдельными сообщениями не надо». This is
a short-window heuristic, not a full discourse parser; unusual distant wording
fails closed to single.

**Quote direction.** A later imperative + «одним» wins over an earlier quoted
contrast: «Он сказал: "не одним сообщением, но отдельными", но пришли одним»
→ single. RED on `a08100cbf` (1 failed), GREEN now. Quote-awareness is still
not semantic: a quoted phrase with no later one-message imperative is not
distinguished from the user's own words (residual).

**RED/GREEN for the r5 groups.** All seven phrases above (3 negative contrast +
3 post-term + 1 quote) returned `True` on `a08100cbf` (7 failed, 35 passed in
the detector run); on the candidate all are `False`. Positive «Пришли
отдельными сообщениями, а не одним» stays `True`; the r4 positive adversative
contrast stays `True`.

## r2 corrective (loop gate; earlier detector superseded)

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
2. **OBS-2 clause-scoped negation guard (r2, superseded by r3).** That guard
   checked only the local clause and therefore missed main-clause negation
   governing a subordinate «чтобы» clause, and over-trusted unrelated
   «без/не» in the same clause. The r3 object/subordination-aware detector
   above replaces it.

## Changed seams

| File | Change |
|---|---|
| `services/managed_directives.py` | DEF-1: `INTERVAL_EXPIRY_GRACE_SECONDS=300`, `_interval_expiry_grace()`, `_run_expired()`; runner/step/loop gates use the bounded grace and the claimed-run clock; `claim_step` uses `_run_expired`. |
| `services/shop_execution.py` | OBS-1: `settle_directive()` keeps a multi-run order `executing` while the directive is active/paused; settles on terminal state. |
| `services/response_extent.py` | OBS-2: deterministic object/subordination-aware `explicit_separate_messages(query)`. |
| `services/direct_chat_service.py` | OBS-2: `_separate_answer_parts()` + `_send_direct_answer(..., separate=)` sends each requested part through the existing delivery primitive. |
| `tests/test_prod_exec_followup_2026_12_04.py` | New contract tests (61): deliver and loop boundaries, missed slots, OBS-1 lifecycle, OBS-2 positive/negated/subordinate/adversative/post-term/quote/cancel/fail/end-to-end. |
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

**RED on `f9ae056fa` (r3 probes).** The rewritten guard was still wrong in both
directions: the four subordinate-negation phrases («Не хочу, чтобы ты отправлял
отдельными сообщениями», «Не надо, чтобы это было отдельными сообщениями», «Не
нужно, чтобы ты делил на отдельные сообщения», «Я не хочу, чтобы ответ приходил
отдельными сообщениями») returned **True** (false positives), while the three
unrelated-negation requests («Пришли без воды тремя отдельными сообщениями»,
«Без лишних слов пришли тремя отдельными сообщениями», «Не спеши но пришли
тремя отдельными сообщениями») returned **False** (false negatives). All seven
fail the new tests on that candidate.
**GREEN (r3).** 16 negative detector cases → False (the prior 9, the four
subordinate-negation phrases, «Не спеши…», «Не знаю…», «Без воды, только по
делу»); 9 positive cases → True (including the three false-negative phrases and
the contrast «Не одним сообщением, а каждым отдельно»). Paragraphs/line lists →
3 distinct sends with distinct ids; no request → one message; cancellation after
part 2 stops part 3; failed part stops the batch; real Direct turn via
`tests/test_p0t_reply_target._run` → 3 real `send_message` texts.

## Tests run (r5)

* New: `tests/test_prod_exec_followup_2026_12_04.py` — **61 passed**.
* Task/agentic 6 files (`managed_directives`, `schedule_calendar`,
  `prod_agentic_delivery`, `shop_task_delivery_state`,
  `shop_agentic_execution`, new) — **197 passed**.
* Personality/task + Direct/prompt 16-file set (personality/task,
  direct-chat, p0 hc egress, mca23, asap7, p0t reply, evol reply consumers,
  bgs02, decision-making, p0 trigger, prompts core, expression isolation,
  image-edit derivation) — **633 passed** on this composition (the r4 review's
  644 uses a different 16-file composition); the four extra direct-chat files
  (`concurrency`, `handlers`, `lore_inject`, `relations_inject`) add **105
  passed**.
* Loop boundary explicitly: deliver + loop, 4 boundary cases — **4 passed**
  (also part of the 61).
* Broad `-k "shop or directive or schedule_calendar or action_grant"` —
  **787 passed, 4 failed**; the 4 are the same pre-existing
  `test_shop_durable` union + 3 `test_shop_union_grants` failures seen on the
  base.
* Pre-existing on base `b0890864c` (verified with `git stash`): 5
  `test_lore_compiler_round1020.py` (`FakeLLM.generate` lacks `role`) and 4
  `test_asap2_clar_contract.py`/`test_soul1_composer_parity_off.py`
  (ChatClock seconds / payload legend drift). On the candidate the same 9
  fail; `test_24_second_turn_sees_original_request_bot_question_answer` is a
  real pre-existing `Chat_Time_Context` minute-boundary test (two calls can
  straddle `18:59`/`19:00`), it fails individually **5/5 on both base and
  candidate** and passes in the full-file run on both — not a candidate
  regression (the r2 report's "FireAndForget/FakeDB flake" cause was wrong).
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
* **Detector rule (actual):** a direct/predicate/post-term negation of the
  separation term wins; a contrast that itself negates the term
  («не одним сообщением, но не надо отдельными») is single; a later imperative
  «… одним» wins over an earlier contrast; otherwise the explicit
  «не одним сообщением, а/но/однако/зато … отдельно» contrast or a non-negated
  imperative send/split request is required to split. Remaining ambiguity fails
  closed to single. This is a bounded heuristic, not a full discourse parser:
  unusual phrasing can still be classified as single (safe direction), and a
  negated request can only be over-split if it matches one of the positive
  contrast/imperative shapes.
* **Known detector limitations (honest residuals):** double negation («Не могу
  не отправить отдельными сообщениями») stays single; English adversative
  contrast («Not in one message, but each separately») stays single; quote
  handling is only the final imperative «… одним» override — a quoted phrase
  without that override is not distinguished from the user's own instruction;
  post-term negation is a bounded same-clause/short-window heuristic (distant
  wording stays single by fail-closed, unusual nearby wording can over-suppress).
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
