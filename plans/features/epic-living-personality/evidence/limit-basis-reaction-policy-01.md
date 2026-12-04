# LIMIT-BASIS-REACTION-POLICY-01 — audit 2026-12-05 §3

Base `6d1e66862` (2.58.310, deployed). Branch `fix/limit-basis-reaction-policy-01`.
Source: `plans/owner_inputs/2026-12-05-epic-audit-2.md` §3.
Review: `plans/reports/review-limit-basis-reaction-policy-01-2026-12-05.md`
(`c28da24d4` r1, `f2a4a3408` r2, NEEDS_FIXES F1-LIMITBASIS-r2). r2 fixed the
bare/clause-final forms; r3 replaces the tail hack with a clause scanner and
closes continuation forms (emoji/comma/dash/bracket/next sentence).

Scope: `services/shop_outcome_reaction.py`, `services/shop_vote_policy.py`,
their tests. No product behaviour outside these seams was changed; the
simulator, scheduler, vote lifecycle and moderation route are untouched.

## Decision table

| Limit / mechanism | Purpose in code | Basis before | Decision |
|---|---|---|---|
| `shop_outcome_reaction` `deadline=8.0`, `max_attempts=1` | Optional in-character line next to a shop outcome | None: local magic constant and one-attempt override, independent of `models.llm_timeout` / `llm_total_budget` / `llm_max_retries` and of provider retry policy | **Artificial. Removed, not rebased to a new local counter.** `generate_background(..., deadline=None, max_attempts=None)` — the existing transport policy owns timeout/budget/backoff/attempts. The deterministic panel/report text is delivered before this optional call, so it never gates required text; any transport failure is fail-open (`sent=False`). |
| `shop_vote_policy._plan_call_budget` inheriting `direct_l1.L1_MAX_CALLS_PER_LEG` | Upper bound of the vote-plan repair loop | None: the L1 ladder's paid-call cap belongs to another semantic contour. The planner also retried transient failures in its own outer loop while `LLMClient` already retried, multiplying attempts | **Inherited / duplicate. Decoupled and duplication removed.** Local `SHOP_VOTE_PLAN_MAX_REPAIRS = 2` bounds only *deterministic* repairs (primary + two different corrections); an identical failure stops earlier as `no_progress`. Transport timeout/retries/backoff stay owned by `LLMClient`; the planner makes one semantic call per attempt and does not repeat a transport failure. |
| `shop_moderation_intent` interactive `deadline=20.0` | Interactive semantic parse of a moderation command / one-field edit | Real user-facing latency bound; `/shop` otherwise has no typing/ack and the transport budget could hold it for minutes | **Kept, already rebased by LLM-BUDGET-BASIS-01.** `interactive_deadline_seconds()` reads the named setting `SHOP_MODERATION_INTENT_DEADLINE_SECONDS` (default 20 s, min 1 s, `config/settings.py`); `max_attempts=None`. Scope = interactive moderation parse only; boundary = honest `llm_unavailable`. No change needed here. |
| `shop_task_plan.SHOP_PLAN_MAX_REPAIRS = 2` | Plan compile repair loop | Deterministic loop/cycle protection, not a provider or product quota; identical failure stops as `no_progress`; no L1 import; transport owns retries | **Kept as a documented reliability bound.** The vote planner now mirrors this decision with its own constant rather than importing the task planner's constant, so the two contours stay decoupled. |
| Russian word-numeral validator in `validate_reply` | Reject invented amounts/links in the generated line while letting normal free speech through | Converted **every** Russian numeral word anywhere in the reply into a digit, then required it to match a trusted amount/context value. Ordinary speech ("один момент", "сто раз спасибо", "тысяча извинений", "ноль проблем") was rejected as `untrusted_number`. The r2 positional tail was still fooled by a following emoji/comma/dash/bracket or a second sentence | **Clause-scoped numeric-claim scan, without disabling the money guard.** `_clause_bounds` splits the reply by `. ! ? … ; :` and newline with offsets; a numeral is judged inside its own clause. A claim is: money marker, sign, formal fraction, clause tail (every following char is non-alphanumeric — Unicode predicate, no emoji list), or a compound numeral (2+ numeral words) followed within the clause by a word that is not a time unit (skipping any non-letter, so comma/dash/bracket do not hide the noun). A single numeral word followed by a noun remains an idiom quantifier ("тысяча извинений", "ноль проблем"). Digits, money-marker amounts, signs, fractions and links are still checked; structured server facts remain the only source of financial data. No word/currency lists or meaning tables were added. |

`next` logical steps not taken (not required by §3): none.

## RED → GREEN (measured)

| Check | Base `6d1e66862` | Candidate |
|---|---|---|
| `test_reaction_defers_timeout_and_retries_to_transport_policy` | `deadline=8.0`, `max_attempts=1` | `None`, `None` |
| `test_planner_does_not_repeat_a_transport_failure` | `LLMTimeoutError` retried inside the planner: `attempts=3`, `calls=3` | `attempts=1`, `calls=1`, fallback used |
| `test_planner_repair_bound_does_not_inherit_l1_budget` (L1 set to 1) | only 2 calls (`max(2, L1)`) | 3 calls (primary + two deterministic repairs) |
| `test_planner_identical_failure_stops_before_the_repair_bound` (L1 set to 99) | stops at 2 by no-progress | unchanged: 2 calls, `no_progress` |
| `test_free_personality_speech_is_not_treated_as_a_numeric_claim` (`один момент`, `одно место`, `сто раз`, `тысяча`, `ноль`, plus two number-free lines) | 5 of 7 rejected `untrusted_number` | all accepted |
| `test_free_speech_and_idiom_is_sent_end_to_end` (9 forms incl. `Подожди минуту.`, `Спасибо, сто раз выручил.`) | — (new r3) | all `sent=True`, bot receives the line |
| `test_explicit_money_claim_is_still_rejected` (money word, sign, fraction) | rejected | rejected (regression guard) |
| `test_word_form_amount_is_normalised_by_role` | `Списано двадцать четыре.` → `untrusted_number` (r4); candidate r1 wrongly returned `""` | restored to `untrusted_number`; `Списано двести.` (trusted 200) accepted; `двадцать четыре часа` accepted |
| `test_wrong_numeric_form_is_not_sent_end_to_end` — 23 forms (r2 continuations + digits/sign/fraction/link) | on `595cf64f7`: **9 failed / 14 passed**; the 7 r2 continuation forms (`🙂`, `, спасибо`, `— спасибо`, `(спасибо)`, `. Спасибо!`, `. Всё готово`, `, но это дорого`) plus `, долларов` / `(долларов)` were `sent=True` | all 23 `sent=False`, `bot=[]`, `reason ∈ {untrusted_number, untrusted_amount, untrusted_link}` |

Focused suites (candidate r3): **183 passed**
(`tests/test_shop_vote_policy.py`, `tests/test_shop_outcome_reaction.py`).
Base `595cf64f7` with the new r3 reaction test: **9 failed / 14 passed**.
Adjacent vote/moderation consumers: **213 passed**
(`test_shop_vote_lifecycle`, `test_shop_vote_effects`,
`test_shop_votes_handlers`, `test_shop_vote_store`, `test_shop_vote_notify`,
`test_shop_vote_lifecycle_adaptive`, `test_shop_adaptive_votes`,
`test_shop_moderation_intent`, `test_shop_moderation_intake`).
Shop integration: **154 passed** (`test_shop_agentic_execution`,
`test_shop_durable`, `test_shop_image_effect`, `test_shop_ui_backend`).
`test_evol018_prompt_audit.py`: **11 passed** (no prompt/seal change).

## Honest gaps / residual

* **Residual (honest):** a **single** numeral word followed by a noun
  (`Сто долларов.`, `Списано сто долларов.`) stays in the idiom-quantifier
  exception, because it is structurally identical to `Тысяча извинений.` /
  `Ноль проблем.` without a currency dictionary (forbidden). Everything the
  review reported is blocked: clause-final, compound numerals, and compound
  numerals followed through emoji/comma/dash/bracket/next sentence. Digits are
  always checked (`250 долларов` → `untrusted_number`).
* A compound numeral followed by a temporal word not present in the existing
  `_TIME_UNIT_RE` (e.g. `двадцать четыре секунды`) is treated as a numeric
  claim and rejected if the value is not trusted; it is never sent, so the
  error direction is safe. No new unit/currency words were added.
* A run-on sentence without a space after the period (`Готово.Всё хорошо.`)
  still parses as a host and is rejected by the link guard; this is the
  formal URL rule, not a semantic filter.
* Non-money digits outside trusted labels (e.g. `24/7` in a free line) are
  still rejected because the registered prompt already forbids numbers not in
  the structured JSON. No live Telegram run was needed: the changed seams are
  deterministic validation/planning and the already-tested LLM transport call.
* The optional reaction is awaited after the deterministic reply in handlers;
  the transport budget (not a local constant) now caps it. No required text or
  order state depends on it.
