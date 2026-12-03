# Independent review — production-exec follow-up 2.58.303 (`0f69c2246`)

**Date:** 2026-12-04
**Reviewer:** independent adversarial review
**Candidate:** `0f69c22460369e1056abe609b3ab72fe0b700091`
(branch `fix/prod-exec-followup-2-58-303`)
**Base:** `b0890864ce39b95e58d45a460f0922b5cfcd4ddb` (2.58.303 delivery; product freeze `f25732a2f`)
**Worktree:** `...WorkspaceData/worktrees/c742e4de9e92c489/prod-exec-followup-2026-12-04-15b516f81b1e-c40e7414`
**Evidence:** `plans/features/epic-living-personality/evidence/product-acceptance-2.58.303.md`
(live DEF-1/OBS-1/OBS-2).

## Verdict: NEEDS_FIXES

The deliver-path DEF-1 fix, the OBS-1 settlement change and the positive OBS-2
path are implemented and green, and there are no new regressions. Two blocking
gaps remain:

1. **DEF-1 is not fixed for `loop` steps.** `_execute_loop` builds its
   `_GatedLoopRouter` without `expires_grace_seconds` (and uses the executor
   `now_fn`, not the claimed-run instant). An interval `loop` occurrence at the
   term boundary is still blocked with `reason=expired`.
2. **OBS-2 splits on negated wording.** `explicit_separate_messages` returns
   True for “не отправляй отдельными сообщениями, пришли одним”, “без отдельных
   сообщений”, “не нужно отдельными сообщениями …”, etc. The direct path then
   splits a multi-paragraph answer although the user explicitly asked for one
   message.

---

## 1. DEF-1 — interval last occurrence — PARTIAL (deliver PASS, loop FAIL)

**Reported root cause confirmed.** `claim_due` does not filter `expires_at`
(it claims `next_due_at <= now`), so the last slot is claimable; the fix adds
`INTERVAL_EXPIRY_GRACE_SECONDS=300`, `_interval_expiry_grace()` =
`min(period, 300)`, and `_run_expired()` with `is_missed()` (the following slot
has not arrived). Applied to the runner pre-check, per-step re-check,
`claim_step` (bound only) and the **deliver** live gate
(`_step_live_gate` → `ctx.expires_grace_seconds`).

**RED on the base.** The new file on `b0890864c`: **18 failed, 4 passed**;
`test_interval_last_occurrence_survives_the_term_boundary[-1]` and `[0]` fail
(third run lost), OBS-1/OBS-2 tests fail.

**GREEN on the candidate (deliver).** New file **22 passed**. Boundary tests at
`expires_at = last_slot-1 / last_slot / last_slot+1` deliver **3/3**,
directive `completed`, `run_count=3`. The negative test (`expires_at=last_slot`,
tick at `+240` = following slot) sends 2 and expires; no late run. `at` grace is
unchanged (the change is interval-only; existing at/P2 tests pass).

**BLOCKING: loop path still loses the last run (my probe).** Interval
`every=60`, `max_runs=3`, `expires_at=last_slot`, steps=`loop` (real
`chat_with_tools`), ticks `+60/+120/+180` with a mutable run clock:

```
LOOP_SENT ['ТИК', 'ТИК']
WARNING managed_directives … loop final delivery blocked | … | reason=expired
```

Only 2 of 3 delivered; the third step failed at the same term boundary. Cause:
`_execute_loop` constructs `_GatedLoopRouter(..., expires_at=ctx.expires_at,
..., now_fn=now_fn)` **without** `expires_grace_seconds`, and its
`_expired()` uses `expires_at + 0` and `now_fn` (real time), not
`ctx.expires_grace_seconds`/`ctx.now`. The freeze report’s claim “runner/step/
loop gates use the bounded grace” and “DEF-1 covers delivery/loop steps” is
false; the new suite has no loop-at-boundary test.

**Fix:** pass
`expires_grace_seconds=int(getattr(ctx, "expires_grace_seconds", 0) or 0)`
to the `_execute_loop` `_GatedLoopRouter` (and use the claimed-run instant, as
`_step_live_gate` does), plus a loop-at-boundary test.

**Residual / semantics**
* The grace allows a slot *after* `expires_at` (within `min(period,300)`) to
  run; the live defect is covered (term `created+178`, slot `+180`). The report’s
  residual “No run is delivered after the term” is inaccurate — the
  `expiry_delta=-1` test delivers after the term by design. For an interval
  without `max_runs` a slot up to the grace bound after the term can be an
  “extra” occurrence; the bound is intentional but should be stated honestly.
* For weekday intervals the next slot can be a weekend away; the directive (and
  the shop order) can stay active/EXECUTING longer than “at most one period”
  until that slot’s tick, then expire. No data loss; label latency only.
* `claim_step` uses the grace bound without `is_missed`; production is protected
  by the runner pre-check, but a direct caller with a grace could claim a
  missed step. Test-only/residual.
* A `misfire=skip` relevance window is unchanged; it can still skip a late last
  slot independently of the term grace (deliberate policy, not a regression).

## 2. OBS-1 — multi-run order settlement — PASS (stated checks)

`settle_directive` now keeps the order `EXECUTING` while the directive is
`active`/`paused`, even when an occurrence is already `delivery_confirmed`; on
terminal state `ran and not live` confirms delivery, so:
* after run 1: order `EXECUTING`, directive `active`; after run 2: `DELIVERED`,
  directive `completed` (test green);
* one-shot `at` still settles `DELIVERED` immediately (test green);
* a delivered multi-run task that later expires stays `DELIVERED`; no
  refund/attention (test green).
The `test_shop_task_delivery_state` obsolete early-settlement assertion was
updated to the new contract (same delivery-proof intent) and passes.

**Residual (product decision, non-blocking for the stated checks):** a paid
multi-run task that delivers 1 of N and then expires/fails settles `DELIVERED`
with no partial refund/attention; the report acknowledges this needs a product
decision. An `active`/`paused` directive can keep the order `EXECUTING` while
the scheduler is stalled; on restart the runner expires/completes it (heals).
A terminal `COMPLETED` directive with no delivery still cancels without the new
notifier (pre-existing, outside this corrective).

## 3. OBS-2 — explicit separate messages on the direct path — PARTIAL

**Positive path PASS.** `_separate_answer_parts` reuses the bounded
`_split_separate_messages` (blank-line boundary, cap 20) with a line-list
fallback; each part calls the same `_send_direct_answer` primitive (no second
send path); cancellation aborts the remaining parts; a failed part stops the
batch; `rich`/`lore`/`deep_research` stay single. The positive detector cases,
the unit split tests and the real Direct-turn end-to-end test (3 real
`send_message` texts) are green.

**Negative ordinary wording PASS.** “одним сообщением”, “расскажи три факта”,
“отправь сообщение в чат” are not split; a single paragraph without an explicit
request stays one message.

**BLOCKING false positive on negated wording.** My detector probe on the
candidate:

```
TRUE  | Не отправляй отдельными сообщениями, пришли одним.
TRUE  | Не нужно отдельными сообщениями — всё одним сообщением.
TRUE  | Без отдельных сообщений, пожалуйста.
TRUE  | Не присылай отдельно, всё одним сообщением.
TRUE  | Пришли тремя фактами, но не отдельными сообщениями.
```

The regex matches the “отдельн/раздельн … сообщени” phrase without a negation
guard; the call site passes `separate=True`, and the unit split test proves a
multi-paragraph answer then becomes several messages. The contract “only an
explicit separate-message request triggers splitting” is violated. The new test
suite has no negated negative case. **Fix:** add a local negation guard
(“не/без” before the separate phrase; keep “не одним сообщением, а каждое
отдельно” positive, as that means separate) and negative tests.

**Residual:** the line-list fallback splits any 2–20 non-empty lines, including
a multi-line single artifact/code block (no numbered/bulleted check); split
parts pass `style_outcome=None`; the ledger/`remember_bot_reply` store the full
answer under the first id (existing chunked-reply precedent); live Telegram E2E
of the positive/negative direct split remains a post-deploy proof (the unit
end-to-end uses the real Direct turn with a fake bot).

## 4. Regression — PASS (no new failures)

| Set | Candidate | Base `b0890864c` |
|---|---|---|
| New `test_prod_exec_followup_2026_12_04.py` | **22 passed** | **18 failed, 4 passed** (RED) |
| Task/agentic 6 files (managed_directives, schedule_calendar, prod_agentic, shop_task_delivery_state, shop_agentic_execution, new) | **158 passed** | — |
| personality + task 4 files | **116 passed** | — |
| Direct 11-file set | **540 passed** | — |
| Prompt/expression 3 files | **25 passed** | — |
| Extent/composer (`test_asap2_clar_contract`, `test_soul1_composer_parity_off`) | **30 passed, 4 failed** | **same 4 failed** |
| `test_lore_compiler_round1020.py` | **25 passed, 5 failed** | **same 5 failed** |
| Broad `-k "shop or directive or schedule_calendar or action_grant"` | **787 passed, 4 failed** | **786 passed, 4 failed** |

* The 5 lore failures and 4 composer/extent failures are **identical on the
  untouched base** (combined run: 9 failed, 55 passed on both) — pre-existing.
* The 4 broad failures are the same pre-existing `test_shop_durable` union +
  3 `test_shop_union_grants`; the candidate’s +1 is the new
  `test_multi_run_task_order_stays_executing_until_directive_completes`
  (matches “directive”). No new failures.
* The freeze report’s “408 targeted set” is not enumerated in the report; I ran
  the listed task/agentic, personality, direct, prompt and extent/composer sets
  above (which cover and exceed it), plus the full broad set.
* `compileall` on the four changed modules — exit 0; `git diff --check` — exit 0.
* No schema/DDL (`services/database.py` untouched; directive/action-grant
  schema constants unchanged), no prompts/pins, no feature flags, no Stars, no
  live sends. The new behavior lives in existing columns/memory only.

## 5. Deployment safety / rollback

* **Code-only on v59**: no migration/DDL; rollback = redeploy `b0890864c`
  (2.58.303), no data migration. The new `DirectiveStepContext.expires_grace_seconds`
  is in-memory; the direct split is code-only.
* **In-flight:** existing interval directives gain the term grace (their last
  slot can now run); on rollback the old expiry returns (last slot lost again).
  Existing multi-run orders may stay `EXECUTING` until the directive terminal
  (or the scheduler expires it); on rollback the old early `DELIVERED` returns.
  No data loss either way.
* **Behavior beyond the three defects:** interval last-slot grace up to
  `min(period,300)s` after the term (including a post-term slot; possible extra
  occurrence if `max_runs` is unset, and longer `active`/`EXECUTING` windows for
  weekday intervals); multi-run orders stay `EXECUTING` (panel label change;
  paid partial 1-of-N settles delivered without partial refund/attention);
  direct answers split on explicit separate requests (negation false positive
  blocks); the `loop` gate remains unfixed (DEF-1 class persists for loop
  tasks); `claim_step` accepts the grace bound without `is_missed` for
  non-runner callers.

## 6. Residual risks (non-blocking unless noted)

1. **DEF-1 loop gate** — blocking (above).
2. **OBS-2 negation false positive** — blocking (above).
3. DEF-1 grace can run a post-term slot up to the bound; the report’s “no run
   after the term” statement is wrong; an extra occurrence is possible for
   unbounded `max_runs`; weekday intervals stay active/EXECUTING longer than
   “one period”.
4. OBS-1 paid partial multi-run settlement (1 of N → delivered, no partial
   refund/attention) — product decision, not a regression.
5. OBS-2 line-list over-split of multi-line artifacts, lost `style_outcome` on
   parts, ledger under first id — minor.
6. Live Telegram E2E of the direct split (positive and negated negative) and a
   live loop-at-boundary check remain post-deploy acceptance; the review proves
   the code paths with real services/Direct turn and fake transport.

## 7. Bottom line

The candidate is a clean, code-only corrective with honest RED/GREEN for the
deliver path, OBS-1 and the positive OBS-2 path, and no new regressions. **Do not
release as-is:** fix the `_execute_loop` grace/claimed-run clock (DEF-1 loop) and
the OBS-2 negation guard, add the two missing tests, then re-run the same sets.

**Verdict: NEEDS_FIXES.**

---

# r2 review — candidate `f9ae056fa` (parent `0f69c2246`)

**Date:** 2026-12-04
**Candidate:** `f9ae056fade250c95a9d6963fb3c046e0d49c22a`
(branch `fix/prod-exec-followup-2-58-303`)
**Base:** `b0890864ce39b95e58d45a460f0922b5cfcd4ddb`
**Verdict:** **NEEDS_FIXES** — DEF-1 loop is fixed; the OBS-2 negation guard
still misfires on the “elsewhere” cases; one report claim about the extra
timing test is inaccurate.

## 1. DEF-1 loop gate — PASS

* `_execute_loop` now passes `expires_grace_seconds=ctx.expires_grace_seconds`
  and uses the claimed-run instant (`ctx.now`, else `now_fn`) for the loop
  proxy; `claim_step` now uses `_run_expired(row, now=ts)` (same rule as the
  runner, including `is_missed`), not a bare `expires+grace`.
* My original probe (real runner/executor/storage, interval every=60,
  max_runs=3, expires=last slot, loop step): **3/3** `ТИК`, directive
  `completed`, `run_count=3`; a genuinely missed slot (tick at the following
  slot `+240`) — **0 sends**, `expired`.
* Additional probes: restart mid-interval (runner1 at +60, runner2 at
  +120/+180) — 3/3, completed; double tick at +180 twice — 3/3, no fourth
  execution; short period every=5 — 3/3, completed. No ordering/duplication
  seen at the boundary.
* New deliver+loop boundary tests are green (part of the 33); `at` unchanged.

## 2. OBS-1 — PASS (unchanged)

`settle_directive` still keeps a multi-run order `EXECUTING` while
`active`/`paused`, settles `DELIVERED` on completion, keeps one-shot `at`
immediate, and keeps a delivered-then-expired task `DELIVERED` without
refund/attention. The relevant tests are green; no code change in r2.

## 3. OBS-2 negation guard — PARTIAL (BLOCKING)

**Tested cases pass.** The ten negative phrasings (including “Do not send each
fact in a separate message.”) all return False; the contrast “Не одним
сообщением, а каждым отдельно.” and the positive phrasings return True;
different-clause positive text (“Не забудь, пришли … отдельными сообщениями.”,
“Без шуток, пришли … отдельными сообщениями.”) returns True.

**But the clause-scoped guard still misfires on “elsewhere” cases** (my probe
on the candidate):

```
TRUE  | Не хочу, чтобы ты отправлял отдельными сообщениями.
TRUE  | Не надо, чтобы это было отдельными сообщениями.
TRUE  | Не нужно, чтобы ты делил на отдельные сообщения.
TRUE  | Я не хочу, чтобы ответ приходил отдельными сообщениями.
false | Пришли без воды тремя отдельными сообщениями.
false | Без лишних слов пришли тремя отдельными сообщениями.
false | Не спеши но пришли тремя отдельными сообщениями.
```

* The first four are **false positives**: the negation is in the main clause and
  governs the subordinate clause; the comma/clause break makes the guard treat
  it as “elsewhere”, so the direct path splits although the user says they do
  not want separate messages.
* The last three are **false negatives**: an unrelated “без”/“не” in the same
  clause (“без воды”, “без лишних слов”, “не спеши”) suppresses a genuine
  separate request; the user gets one message.
* This is exactly the user’s “does not misfire on ordinary text containing
  ‘не’/‘без’ elsewhere” check. The new test suite has no cross-clause negative
  or same-clause unrelated-negation case.

**Fix:** make the negation check aware of the object/subordination rather than
any negation in the clause (e.g., a short proximity window tied to
`отдельн/раздельн/сообщени`, and a main-clause negation governing a
`чтобы/что` subordinate), and add tests for both groups above.

## 4. Regression — PASS (no new failures)

| Set | Candidate |
|---|---|
| New `test_prod_exec_followup_2026_12_04.py` | **33 passed** |
| Task/agentic 6 files | **169 passed** |
| Personality/task + direct/prompt 16-file set | **644 passed** (report says 633; set composition) |
| Broad `-k "shop or directive or schedule_calendar or action_grant"` | **787 passed, 4 failed** — same four pre-existing |
| `test_lore_compiler_round1020.py` + `test_asap2_clar_contract.py` + `test_soul1_composer_parity_off.py` | **9 failed, 55 passed** — identical on base |
| `test_asap2_clar_contract.py` full file | 2 failed, 22 passed (same 2 pre-existing) |

* The 5 lore + 4 composer/extent failures are identical on the untouched base
  `b0890864c` (9 failed/55 passed both).
* `test_24_second_turn_sees_original_request_bot_question_answer` is a
  **pre-existing time-dependent test**, not a candidate regression: the L1
  payload includes the real `Chat_Time_Context`; when the two calls straddle a
  minute (observed `18:59` vs `19:00`), `text2 != text`. It fails individually
  **5/5 on both the base and the candidate**, and passes in the full-file run
  on both. The report’s “order/timing flake around FireAndForget/FakeDB
  (passes on rerun)” is inaccurate in cause and behavior; the conclusion “not
  a deterministic regression” is correct.
* `compileall` (managed_directives, response_extent, new test) — exit 0;
  `git diff --check` — exit 0. No schema/DDL, prompts/pins, flags, Stars or
  live sends. The diff is 4 files (report, two modules, new test).

## 5. Report accuracy

Corrected and matching the code: post-term grace can run a slot at/after
`expires_at` (the `expiry_delta=-1` case is by design; unbounded `max_runs` can
see an extra occurrence); weekday intervals can stay `active`/`EXECUTING`
until the next weekday slot (not “one period”); 1-of-N paid multi-run settles
`DELIVERED` without partial refund/attention; line-fallback over-split,
`style_outcome=None`, ledger-under-first-id caveats.

Remaining inaccuracies:
* The extra timing test cause/behavior (above): it is the real
  `Chat_Time_Context` minute boundary, not `FireAndForget`/`FakeDB`; it does not
  “pass on rerun” in individual runs; it is pre-existing on the base.
* “All ten negative phrases” — the test file has 9 negative params; more
  importantly, the claim is incomplete for the cross-clause/next-object cases
  in §3.

## 6. Deployment safety / rollback

Code-only on v59; no schema/DDL; rollback = redeploy `b0890864c`, no data
migration. In-flight: the DEF-1 loop fix and the negation guard are runtime
behavior only; existing interval directives gain the same boundary grace as
deliver; on rollback the old behavior returns. No new data shapes. Residual
behavior beyond the three defects: post-term grace (bounded
`min(period,300)s`), weekday active/EXECUTING window, paid 1-of-N no partial
refund, line-fallback over-split.

## 7. Bottom line

DEF-1 is now fixed for both deliver and loop (3/3 at the boundary, 0 for a
missed slot, restart/double-tick/short-period clean). OBS-1 is unchanged and
correct. Regression and schema/scope are clean. The OBS-2 negation guard still
false-positives on cross-clause negative requests and false-negatives on
same-clause unrelated negations; that is the second r1 blocking finding not
fully closed. **NEEDS_FIXES.**

---

# r3 review — candidate `1ca601c02` (parent `f9ae056fa`)

**Date:** 2026-12-04
**Candidate:** `1ca601c02d97a6f65ed06f41821a94a7f8c0de8e`
(branch `fix/prod-exec-followup-2-58-303`)
**Base:** `b0890864c`
**Verdict:** **NEEDS_FIXES** — the seven r2 phrases are fixed; the positive
«но/однако/зато» contrast is still classified negative, although the user
explicitly asks for separate messages there. Double negation and the English
contrast are conservative misses (residual).

## 1. The seven r2 phrases — PASS

The four cross-clause negatives return **False** (single message):
«Не хочу, чтобы ты отправлял отдельными сообщениями», «Не надо, чтобы это было
отдельными сообщениями», «Не нужно, чтобы ты делил на отдельные сообщения»,
«Я не хочу, чтобы ответ приходил отдельными сообщениями».

The three same-clause unrelated negations return **True** (split):
«Пришли без воды тремя отдельными сообщениями», «Без лишних слов пришли тремя
отдельными сообщениями», «Не спеши но пришли тремя отдельными сообщениями».

The 45-test new suite is green; the new negative/positive detector cases in
`test_ordinary_request_is_not_treated_as_separate` /
`test_explicit_separate_message_request_is_recognised` pass.

## 2. New edge probes — one blocking misclassification, two residuals

**Pass:**
* «Не прошу, чтобы ты отправлял отдельными сообщениями» → False;
  «Не нужно, чтобы ты присылал по одному» → False.
* Quoted negative alone («Пользователь написал: "не отправляй отдельными
  сообщениями"») → False; quoted negative followed by a positive request
  (…", но пришли отдельными сообщениями") → True.
* English simple forms: «Send each fact in a separate message» → True;
  «Do not send each fact in a separate message» → False; «Please do not send
  them as separate messages» → False.
* Imperative + negated clause: «Пришли отдельными сообщениями, но не больше
  трёх» → True.
* «Не отправляй отдельными сообщениями, а одним» / «…, а одним сообщением» →
  False.

**BLOCKING — positive «но/однако/зато» contrast is not recognised:**
* «Не одним сообщением, но каждым отдельно» → **False** (expected True).
* «Не одним сообщением, однако каждым отдельно» → **False** (expected True).
* «Не одним сообщением, зато каждым отдельно» → **False** (expected True).
* «Не одним сообщением, но отдельными» → **False** (expected True).
* «Не хочу, чтобы ты присылал отдельными сообщениями, но пришли отдельными» →
  **False** (expected True).
* «…, однако пришли отдельными» → **False**; «…, зато пришли отдельными» →
  **False**.

Cause: `_CONTRAST_RE` accepts only the «а» form; `_predicate_link_ok` checks
`_ADVERSATIVE_RE` only in `between[:sub.start()]` (before the subordinate), so
a «но/однако/зато» after `, чтобы` still links the main-clause negation to the
positive contrast clause. The report’s r3 wording “no adversative
`но/однако/зато` in between” is therefore inaccurate for the after-subordinator
case, and the user’s “the split request should still hold” fails for a clear
positive contrast. Fix: accept «но/однако/зато» in `_CONTRAST_RE` (not only «а»)
and reject the negative-predicate link when an adversative appears anywhere
between the predicate and the term; add the four contrast phrases as tests.

**Residual (conservative misses, document precisely):**
* Double negation: «Не могу не отправить отдельными сообщениями» → False;
  «Не могу не присылать отдельными сообщениями» → False (expected True by
  logical double negation; the report’s conservative “unknown grammar/ambiguity
  fails closed” covers this).
* English contrast: «Not in one message, but each separately» → False
  (expected True; not claimed by the r3 “9 positive” list).
* A positive quoted instruction alone («Пользователь написал: "пришли
  отдельными сообщениями"») → True; the detector is not quote-aware (residual).
* The negative contrast «Не хочу, чтобы ты присылал отдельными сообщениями, но
  одним сообщением» → False (correct: the user asks for one message).

## 3. DEF-1 / OBS-1 unchanged — PASS

The r3 diff touches only `services/response_extent.py`, the new test file and
the report; `services/managed_directives.py` and `services/shop_execution.py`
are unchanged from `f9ae056fa`. The r2 loop probe (3/3 at the boundary, 0 for a
missed slot, restart/double-tick/short period 3/3) stands; the 45 new tests
include the loop boundary and OBS-1 lifecycle cases. The corrected timing-test
note matches reality: `test_24_second_turn_sees_original_request_bot_question_answer`
is a pre-existing real `Chat_Time_Context` minute-boundary test (two calls can
straddle `18:59`/`19:00`), fails individually 5/5 on both base and candidate,
and passes in the full-file run on both — not a candidate regression; the r2
“FireAndForget/FakeDB” cause was wrong.

## 4. Regression — PASS

| Set | Candidate |
|---|---|
| New `test_prod_exec_followup_2026_12_04.py` | **45 passed** |
| Task/agentic 6 files | **181 passed** |
| Personality/task + direct/prompt 16-file set | **644 passed** (report 633; set composition) |
| Broad `-k "shop or directive or schedule_calendar or action_grant"` | **787 passed, 4 failed** — same four pre-existing |

The 4 broad failures are the same union-grant/durable pre-existing; the 5 lore +
4 composer/extent and the timing test are unchanged from the r2 base evidence
(the r3 diff is only the detector). `compileall` (response_extent + new test) —
exit 0; `git diff --check` — exit 0. No schema/DDL, prompts/pins, flags, Stars
or live sends; the diff is 3 files (report, response_extent, new test).

## 5. Report accuracy

The r3 report correctly describes the seven r2 fixes and the conservative
residual. Remaining inaccuracies/typos:
* “no adversative `но/однако/зато` in between” is false for an adversative
  **after** `, чтобы` (the code checks only before the subordinator), and the
  positive «но/однако/зато» contrast is not covered despite the user’s check.
* “Loop boundary … also part of the **44**” — the new suite is **45**.
* The “9 positive” / “16 negative” count is accurate for the tested matrix, but
  the residual should explicitly list the «но/однако/зато» contrast, double
  negation and English contrast as missed positives, so no coverage is implied.

## 6. Bottom line

The r2 blockers (four cross-clause false positives, three same-clause false
negatives) are fixed. DEF-1/OBS-1 are untouched and the regression/scope checks
are clean. The positive «но/однако/зато» contrast — explicitly requested in this
review — is still misclassified as negative, and the report’s “no adversative in
between” claim is inaccurate; that is a blocking detector/report finding. The
double-negation and English-contrast misses are conservative residuals to
document. **NEEDS_FIXES.**

---

# r4 review — candidate `a08100cbf` (parent `1ca601c02`)

**Date:** 2026-12-04
**Candidate:** `a08100cbf406d9313772128ed71f6e2a7c58f1e9`
(branch `fix/prod-exec-followup-2-58-303`)
**Base:** `b0890864c`
**Verdict:** **NEEDS_FIXES** — the seven r3 contrast phrases now split, but the
widened contrast accepts a **negative** contrast clause and over-splits; the
report’s “never splits a negated one” is false for post-term negations.

## 1. The seven r3 phrases — PASS

All seven return **True** (split):
* «Не одним сообщением, но каждым отдельно»
* «Не одним сообщением, однако каждым отдельно»
* «Не одним сообщением, зато каждым отдельно»
* «Не одним сообщением, но отдельными»
* «Не хочу, чтобы ты присылал отдельными сообщениями, но пришли отдельными»
* «…, однако пришли отдельными»
* «…, зато пришли отдельными»

Negative contrast «Не одним сообщением, но одним» returns **False** (single).

## 2. Over-split probes — one blocking r4 regression, one pre-existing/report gap, one documented quote residual

**BLOCKING (r4 regression): negative contrast with a separate term is treated
as positive.** `_CONTRAST_RE` now accepts «но/однако/зато», and
`_term_in_contrast` is evaluated before `_term_negated_by_predicate`; a
contrast clause that itself negates the term is still returned as positive:

* «Не одним сообщением, но не надо отдельными» → **True** (expected False;
  `1ca601c02` returned False).
* «Не одним сообщением, но, пожалуйста, не надо отдельными» → **True**
  (expected False; r3 returned False).
* «Не одним сообщением, но не надо отдельными сообщениями» → **True**
  (expected False).

The report’s r4 “negative contrast «Не одним сообщением, но одним» → False”
only covers the no-separate-term case. Fix: evaluate the direct/predicate
negation before the contrast, or reject the contrast when its clause negates
the term; add the separate-term negative contrast to tests.

**Pre-existing over-split / false coverage claim (post-term negation):**
* «Отправь это. А теперь про отдельные сообщения: не надо» → **True**.
* «Отправь это одним сообщением, а отдельными сообщениями не надо» → **True**.
* «Пришли одним сообщением. А отдельными сообщениями не надо» → **True**.

The user is saying “not needed”; the detector splits because an earlier
imperative («Отправь/Пришли») is within the positive window and the negation
after the term is not inspected. The r3 detector also split these (not a new
r4 regression), but the report’s “never splits a negated one” is false for
them. Either handle a post-term negation in the same sentence/clause or state
the limitation honestly; check #5 (“no false coverage claim”) requires it.

**Quote residual (documented, direction not covered):**
* «Он сказал: "не одним сообщением, но отдельными", но пришли одним» →
  **True** (the user’s own final request is one message). The r4 change makes
  this split where r3 did not; the report’s quote-awareness residual covers
  “no quote-awareness” generically, but its example is the inverse (a quoted
  negative inside a positive request). Update the residual example; not a
  separate block beyond the quote limitation.

**Passes:**
* «Расскажи историю. Пришли отдельными сообщениями» → True;
  «Пришли три факта. Потом отправь отдельными сообщениями» → True
  (the later sentence is the actual request).
* «Пришли одним сообщением, но подробно» → False.
* «Не хочу, чтобы ты присылал отдельными сообщениями, но подробно» → False;
  «…, но пришли одним» → False.
* «Не одним сообщением, но и не двумя — пришли как хочешь» → False (no clear
  separate request; no `отдельн/раздельн` term).
* «Пришли отдельными сообщениями. Потом расскажи анекдот» → True;
  «Отправь это. Потом пришли отдельными сообщениями» → True.

## 3. DEF-1 / OBS-1 — unchanged

The r4 diff touches only `services/response_extent.py`, the new test file and
the report; `services/managed_directives.py` and `services/shop_execution.py`
are unchanged from `1ca601c02`. The r2/r3 loop probe (3/3 at the boundary, 0
for a missed slot, restart/double-tick/short-period) stands; the 53-test suite
(in the 189 agentic run) includes the loop boundary and OBS-1 lifecycle cases.
The report now states the actual DEF-1 rule, the suite count **53**, and the
double-negation / English-contrast / quote residuals — but the residual list
is incomplete for the negative-contrast and post-term-negation over-splits
above, and “never splits a negated one” is false.

## 4. Regression — PASS

| Set | Candidate |
|---|---|
| New `test_prod_exec_followup_2026_12_04.py` + task/agentic 6 files | **189 passed** (53 new) |
| Personality/task + direct/prompt 16-file set | **644 passed** (report says 633; set composition) |
| Broad `-k "shop or directive or schedule_calendar or action_grant"` | **787 passed, 4 failed** — same four pre-existing |

The four broad failures are the same `test_shop_durable` union + three
`test_shop_union_grants` (`grant_unavailable`/`enqueued=False`) pre-existing
failures. `compileall` (response_extent + new test) — exit 0; `git diff
--check 1ca601c02 a08100cbf` — exit 0. No schema/DDL, prompts/pins, feature
flags, Stars or live sends; the diff is 3 files (report, response_extent, new
test).

## 5. Report accuracy / coverage

The r4 report’s “GREEN: all seven → True; negative contrast «но одним» →
False” is accurate for the tested cases, but “never splits a negated one” is
false for the negative-contrast (new) and post-term-negation (pre-existing)
cases above. “53” is correct; the “633” direct/personality count is a set
composition (my 644-file set passes). The residual list should add:
* negative contrast with a separate term («но не надо отдельными») is
  currently over-split (r4 regression);
* a negation after the term/clause is not inspected, so an earlier imperative
  can still split a “not needed” request;
* the quote-awareness residual covers the quoted-contrast-in-a-one-message-
  request direction as well.

## 6. Bottom line

The seven r3 contrast phrases are fixed and the negative “но одним” case is
single. But the widened contrast creates a real over-split for a negative
contrast clause with a separate term — a user saying “not one message, but
separate is not needed” now gets a split (r3 did not). The report’s “never
splits a negated one” is also false for post-term negations (pre-existing) and
the quoted case. **NEEDS_FIXES.**

---

# r5 review — candidate `500df8ef2` (parent `a08100cbf`)

**Date:** 2026-12-04
**Candidate:** `500df8ef2fc08435ab2d2fe7b591924f589a8831`
(branch `fix/prod-exec-followup-2-58-303`)
**Base:** `b0890864c`
**Verdict:** **APPROVED_FOR_RELEASE_PREPARATION**

The agreed behaviour matrix is correct, the previously blocking split-on-
negative cases are single, all required positives still split, and the
remaining failures are fail-closed singles (safe) already in the report’s
residual class. One wording note: the “unusual nearby wording” residual should
be read to include the common nearby negations “не надо одним/объединять/
склеивать” (they are over-suppressed to a single message, safely).

## 1. Three negative-contrast phrases — PASS (single)

* «Не одним сообщением, но не надо отдельными» → **False**.
* «Не одним сообщением, но, пожалуйста, не надо отдельными» → **False**.
* «Не одним сообщением, но не надо отдельными сообщениями» → **False**.

`_term_requests_separate` now evaluates direct/predicate/post-term negation
before contrast, so the contrast no longer makes a negated clause positive.

## 2. Three post-term negation phrases — PASS (single)

* «Отправь это. А теперь про отдельные сообщения: не надо» → **False**.
* «Отправь это одним сообщением, а отдельными сообщениями не надо» → **False**.
* «Пришли одним сообщением. А отдельными сообщениями не надо» → **False**.

The bounded post-term lookahead catches the nearby “не надо” and fails closed.

## 3. Quote direction — PASS (single)

* «Он сказал: "не одним сообщением, но отдельными", но пришли одним» →
  **False**. The final imperative “пришли одним” overrides the earlier quoted
  contrast.

## 4. Positives still split — PASS

All seven r3/r4 adversative phrases → **True**; «Пришли отдельными
сообщениями, а не одним» → **True**; ordinary imperatives («Пришли три факта …
Каждый факт отдельным сообщением», «Отправь это тремя отдельными сообщениями»,
«Пришли без воды тремя отдельными сообщениями», «Без лишних слов пришли тремя
отдельными сообщениями», «Не спеши но пришли тремя отдельными сообщениями») →
**True**. «Пришли одним сообщением, но подробно» and the subordinate-negation
phrases stay **False**.

## 5. Regression — PASS

| Set | Result |
|---|---|
| New `test_prod_exec_followup_2026_12_04.py` | **61 passed** |
| Task/agentic 6 files | **197 passed** |
| Direct/personality composition | **614 passed** (my 15-file list) + **19** `test_shop_task_delivery_state.py` = **633**; the report’s 633 composition |
| Four extra direct-chat files (`concurrency`, `handlers`, `lore_inject`, `relations_inject`) | **105 passed** |
| Broad `-k "shop or directive or schedule_calendar or action_grant"` | **787 passed, 4 failed** — same four pre-existing |

The four broad failures are the same `test_shop_durable` union + 3
`test_shop_union_grants` pre-existing. `compileall` (response_extent + new test)
— exit 0; `git diff --check a08100cbf 500df8ef2` — exit 0. No schema/DDL,
prompts/pins, feature flags, Stars or live sends; the diff is 3 files (report,
response_extent, new test).

## 6. Report accuracy / residual

The report’s actual rule (negation before contrast, bounded post-term window,
final one-message override) and the double-negation / English-adversative /
quote residual list are substantively correct; the blocking split-on-negative
cases are gone and the detector’s remaining error direction is **single**
(fail-closed), not an unwanted split.

**Accepted residual for this change:** the post-term negation is a
short-window heuristic and over-suppresses a nearby negation that actually
*negates the alternative*, e.g.:
* «Пришли отдельными сообщениями, не надо объединять» → False.
* «Пришли отдельными сообщениями, не надо одним сообщением» → False.
* «Отправь отдельными сообщениями, не надо одним» → False.
* «Пришли отдельными сообщениями, не надо склеивать» → False.

These are safe (single message) and fall under the documented “nearby wording
can over-suppress” residual; the report’s word “unusual” should be read as
including these common nearby negations. The actual rule’s “negation of the
separation term” is the intent, not an object check (a negation of “one/
combine” also wins); recommend the residual example list them. Per the
scope/finiteness (five rounds; documented fail-closed singles are safe), this is
accepted, not a blocker. Double negation, English adversative contrast and
quote-awareness remain single as documented.

## 7. Bottom line

The agreed r5 matrix is correct: negative-contrast, post-term and quoted-
contrast cases are single; all required positives split; DEF-1/OBS-1 are
unchanged; regression is clean; no schema/prompts/flags/Stars. The remaining
common “не надо одним/объединять/склеивать” over-suppression is a fail-closed
single, documented in the residual class; accepted for this change.
**APPROVED_FOR_RELEASE_PREPARATION.**

---

# r6 review — candidate `172ef4c44` (branch `fix/exec-interval-grant-2026-12-04`)

**Date:** 2026-12-04
**Candidate:** `172ef4c442b0d8f5b4c6dd6746f981c96fbe5f08`
**Base:** `f892c0358` (2.58.305 delivery)
**Worktree:** `...WorkspaceData/worktrees/c742e4de9e92c489/EXEC-INTERVAL-GRANT-01-2026-12-f0232229a320-91c7c222`
**Live evidence:** `plans/features/epic-living-personality/evidence/action-runtime-2.58.305.md`
(order `1dd26ef1…`, directive `md1_fe7e6f99…`, every=60, max_runs=3, third slot
`created+180` > grant expiry `activation+180`).
**Verdict: APPROVED_FOR_RELEASE_PREPARATION.**

Diff is exactly 2 files / +316 lines: `services/managed_directives.py` +63 and
the new `tests/test_exec_interval_grant_2026_12_04.py` +253. No DDL, prompts,
flags, Stars, or unrelated modules.

## 1. Invariant verified (live shape)

`_scheduled_authorization_floor(trigger, limits, first_due)` returns
`min(first_due + (max_runs-1)*period, trigger.until) + min(period, 300)` only for
an `interval` trigger with an integer `max_runs`; otherwise `None`. In
`create_directive` it is applied through `extend_grant_expiry` only when the
resolved grant is still `active`/unexpired and `grant.expires_at < floor`.

Against the real runner:
* `_initial_next_due` anchors the grid at `starts_at` or `created_at` and returns
  the first slot at/after `now+1`; `first_due` is the real first grid slot, so
  the formula uses the actual anchor (a past `starts_at` is aligned, a future one
  is honoured).
* `_next_due_after_run` advances by `next_interval_slot`; the `max_runs`-th
  on-time slot is exactly `first_due+(max_runs-1)*period`; `until` completes the
  directive before a slot after it.
* `_run_expired` admits the last interval slot through
  `min(period, 300)` after `expires_at` only while the next slot has not arrived.

Live arithmetic: `first_due = created+60`, last slot `created+180`, floor
`created+240`; the grant originally expired at `activation+180 = created+170`,
so the extension (`+240`) now covers the last admitted slot. This matches the
live evidence exactly.

## 2. Fail-closed properties (probes, candidate code)

| Case | Result |
|---|---|
| Revoked grant + interval create | `ok=False reason=grant_revoked`; state stays `revoked`, expiry unchanged — not resurrected |
| Consumed grant + interval create | `ok=False reason=grant_consumed`; state stays `consumed` |
| Non-interval `at` create | `ok=True`; grant expiry unchanged (no extension) |
| Interval `max_runs=2`, long term | 2 calls, `completed`, `run_count=2`; no third effect |
| Interval with `until` earlier than max-run span | 1 call, `completed`, no post-`until` run |
| `update_directive` `max_runs` 3→5 | grant expiry unchanged; later runs would fail closed |

The guarded SQL in `action_grants.extend_grant_expiry` (`state='active' AND
expires_at > now AND expires_at < target`) prevents a revoked/consumed/expired
grant from being extended even under a create race. Extension failure is caught;
creation still succeeds with the old behaviour.

## 3. RED / GREEN

* **RED:** in a temp copy of the candidate with `services/managed_directives.py`
  reverted to `f892c0358` (tests unchanged): `1 failed, 2 passed`; the failing
  test is the live shape, third run lost (`assert 2 == 3`, exactly DEF-1).
* **GREEN:** candidate worktree: `3 passed`; the order settles `DELIVERED` only
  after all 3 runs, the terminal step row is `done`, and the stored grant
  `expires_at >= last_slot`.

The test uses the real `Stack.order` (draft → freeze → checkout → zero-price
authorize → grant → start_execution), a 10 s creation lag, the real
`TaskEffect` → `create_directive`, the real `DirectiveRunner` and the real
shop settlement — not a bare directive or a fake grant.

## 4. Regression (same worktree, clean base archive `f892c0358`)

| Set | Candidate | Base |
|---|---|---|
| `test_prod_exec_followup_2026_12_04.py` (61-case exec suite) | **61 passed** | **61 passed** |
| managed_directives + schedule_calendar + prod_agentic + task_delivery_state + shop_agentic (5 files) | **136 passed** | **136 passed** |
| same 5 files + new interval-grant file | **139 passed** | n/a (file is new) |
| `test_agentic_ai_round1020` + `test_agentic_events_round1026` + `test_shop_personality_task_effects` + `test_shop_task_delivery_state` | **165 passed** | — |
| Broad `-k "shop or directive or schedule_calendar or action_grant"` | **791 passed, 4 failed** | **791 passed, 4 failed** |

The 4 broad failures are identical on both trees and are the known pre-existing
union-grant/durable set: `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`
and `test_shop_union_grants::{test_union_real_grants_issue_consume_and_execute,
test_union_emergency_stop_blocks_effect_and_refunds,
test_union_revoked_grant_blocks_effect_and_refunds}`. (The new file’s test names
do not match the broad `-k`, so it was run explicitly; that is why the broad
selected count is unchanged.) `py_compile`/`compileall` exit 0;
`git diff --check f892c0358..172ef4c44` exit 0; worktree clean.

## 5. Over-authorization, loop grace, `expire_sessions`

* The extension changes only `expires_at`; scope, capabilities, owner, state,
  generation, `max_uses` are untouched. It cannot create a run: `max_runs` is
  enforced by `_next_due_after_run`, `until` completes the directive, and a
  failed step with `stop_on_failure` ends it. The `max_runs=2` probe produced
  exactly 2 effects even with a 30-day grant.
* Loop gate: `_GatedLoopRouter` receives `ctx.expires_grace_seconds` and uses the
  claimed-run instant (`ctx.now`); the grant floor (`last_slot+grace`) is never
  stricter than the loop’s `expires_at+grace` admission in the DEF-1 shape.
* `expire_sessions` is the shop vote checkout-session cleanup only; it does not
  touch `paid_directive` grants or directives. No interaction found.

## 6. Residuals (non-blocking, pre-existing/outside the live shape)

1. **R6-OBS-1 — weekday-filtered grids:** the floor formula treats the grid as
   consecutive `period` steps. With `weekdays=[0]`, a probe showed the real third
   allowed slot is 14 days after the first while the formula’s span is 2 days.
   In the DEF-1/default/shop-term shapes `floor >= expires_at+grace`, so every
   run the runner admits is still covered (a 30-day weekly-grid probe ran 3/3
   because the original grant already covered it). A caller-supplied term ending
   more than `grace` after the last nominal slot is the residual: a late/merged
   last run admitted inside the post-term grace can still fail `grant_expired`
   (probe: `every=3600`, `max_runs=2`, `expires=+8000`, second run at `+8100` →
   `grant_expired`). This is a pre-existing runner/grant window, not a
   regression, and is fail-closed.
2. **R6-OBS-2 — crash window:** `create_directive` commits the directive before
   the best-effort `extend_grant_expiry`; a process crash in that gap leaves the
   old expiry, and an idempotent re-create returns the existing directive without
   re-extending. Narrow window; normal path is covered.
3. **R6-OBS-3 — post-create edits:** raising `max_runs` via `update_directive`
   does not extend the grant; later runs fail closed. Deliberate (an edit cannot
   silently broaden paid authorization).
4. This is local independent review; no live Telegram E2E was performed here.
   Post-deploy proof should read the effective grant `expires_at` on a live N=3
   shop task whose last slot is after the term (expected `created+240`, not
   `activation+180`) and confirm 3/3 deliveries.

## 7. Bottom line

The live DEF-1 shape is reproduced and fixed at the grant layer without
resurrecting revoked/consumed/expired grants, without touching non-interval or
unbounded requests, and without adding a run beyond `max_runs`/`until`. The new
tests fail RED on the base service change and pass GREEN, and the broad/targeted
regression sets show only the four known pre-existing failures. The formula is
exact for the fixed-period on-time grid that produced the live defect; the
weekday/late-run and crash-window residuals above are pre-existing and
documented, not blockers for this corrective.

**APPROVED_FOR_RELEASE_PREPARATION.**