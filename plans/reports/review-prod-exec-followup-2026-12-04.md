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
