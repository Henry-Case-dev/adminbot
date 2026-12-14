# Independent review — OWNER-LIMITS-REMOVAL-01, candidate ba853509

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8b6bd16cfferWQ9g5J0pR3vIM` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval.

## Verdict: NEEDS_FIXES

No confirmed product defect in the removed-limit class; the blocking gap is
the mandatory independent rendered evidence for the changed admin copy.
ACL/payment/idempotency are not weakened.

**Candidate:** `ba853509161d58062ed514de8a74f4d8fd57111d`; code
`1cd61431c689cf4898e33f87d428f72f04c12b70`, tree
`381b876cc98a8fac168af0784ab2f920273664f0`, base `74fcbadc`.
Read-only checkout `/workspace/adminbot/.review-limits`, HEAD `ba853509`.

## Confirmed by substance

- **Action Router:** `ORCHESTRATOR_MAX_STEPS`, `MAX_TOTAL_TOKENS`,
  `MAX_METERED_CALLS`, `STEPS_WINDOW_DIVISOR`, `STEPS_HARD_MAX`,
  `_apply_ceiling`, `safety_steps` removed. `OrchestratorBudget` no longer
  contains steps/tokens. 30 different useful steps reach `finish` (probe),
  40 steps in `test_unified_reply`; identical `tool+args` → `cycle_detected`;
  empty result → `step_skipped`; invalid output → honest stop. Explicit
  operator step/token/metered limits apply only with `budgets_enabled=true`;
  no enforcement when OFF.
- **L1:** `L1_PLAN_OUTPUT_TOKENS`, `L1_REASONING_RESERVE_TOKENS`,
  `L1_OUTPUT_MARGIN_RATIO`, `L1_OUTPUT_CEILING_TOKENS`,
  `L1_MAX_CALLS_PER_LEG`, `with_attempt`, `CORRECTION_BUDGET`,
  `output_reserve` removed. Output: owner override → real model `max_output`
  → no key (provider default). A model with `max_output=32000` gets 32000;
  no local 8192 ceiling. Corrections are not cut by a counter; identical
  failures are not repeated, different meaningful corrections run.
- **History:** `LLM_TOTAL_BUDGET/360` is no longer a global segmented-history
  deadline. Only the explicit operator fuse
  (`MCA_TOOL_CHAIN_TIMEOUT_SECONDS>0`) and per-call transport timeout remain;
  segmentation, progress, `complete`, failed segment row and continuation
  are preserved. Base RED/candidate GREEN probe demonstrates it.
- **Indefinite:** `every_seconds` without `repeat` creates a durable interval
  with `indefinite=1`, no `max_runs`, `expires_at=NULL`; test confirms it
  survives a new runner/restart. `repeat` when supplied becomes `max_runs`.
  Cancellation uses the existing mechanism.
- **Shop plan:** `SHOP_PLAN_MAX_REPAIRS`/`max_calls` removed; completion by
  the same `reason+detail` or absence of a repair. Different deterministic
  errors are not cut by a count.
- **Protections:** ACL/scope, grantless free tasks, payment/commerce,
  idempotency, side-effect dedup, lease/restart, cancel, emergency stop,
  FloodWait/transport, rate limits, concurrency, `METERED_TOOLS`, ER-08 and
  `DIRECT_ORCHESTRATOR_MAX_METERED_CALLS` are preserved; product diff does not
  touch payment/rights/ACL. Observer fairness/rate caps are background
  operational policy, not a user-task limit.
- **Tests/evidence:** affected 393 passed/2 deselected; broad 858 passed/8
  failed, all 8 reproduce on base `74fcbadc`; probe base `PROBE_FAIL` →
  candidate `PROBE_PASS`; `SHA256SUMS` present; product diff matches the
  declared scope.

## Blocking gap

**1. No rendered admin check; JS test is insufficient.**
Expected: Playwright + independent Browser Use on the real rendered admin for
the changed L1 block. Actual: only
`node tests/js/asap7_f2_direct_ui_test.js` (`ASAP7-F2-DIRECT-UI-OK`), a
function/string check, not rendered DOM. Impact: cannot confirm no
overflow/clip/wrap breakage at 320/390 or readability of the copy.

Exact minimal non-author executor checklist:
- Isolated admin instance; Modules → Direct → Settings; card
  `[data-direct-l1-planner]` and section «Direct: планировщик (L1): лимиты».
- Widths **320×568, 390×844, 1280×800**.
- Empty values: «Транспортный таймаут модели», «Максимум выбранной модели»,
  «По окну выбранной модели»; no old «15 с», «512», «1600»;
  row «Бюджет ответа / контекст» stays inside the card.
- Filled values (20 s, 32000, 128000): values/units visible, no clipping or
  overlap.
- `limits.direct_l1_max_output_tokens` description in the limits section:
  full text readable/wraps, no horizontal scroll.
- Reload and reopen settings: same copy, values preserved.
- Playwright: DOM/text/scrollWidth assertions; Browser Use: independent
  screenshots at all three widths; evidence bound to `ba853509`, no secrets.

## Other findings (non-blocking)

- History regression test `test_unset_chain_fuse_does_not_use_request_budget_as_deadline`
  uses a zero-delay `SegmentLLM()` and may pass on base; the real RED/GREEN
  proof is the probe with `delay=0.4`. Strengthen the regression with a delay.
- The 2 deselected affected tests are not named by ID; broad log has 8
  base-failing tests. Name the two IDs for traceability.
- No separate secret-scan artifact in `evidence/limits-removal-74fc`; the
  Builder scanned it, but independent scan evidence is missing.
- Copy: empty max-output is labeled «Максимум выбранной модели», while an
  unknown `max_output` sends no key and the provider default applies. A label
  like «максимум модели, иначе ограничение провайдера» would be more accurate;
  low/medium impact, verify with the rendered pass.
- Base-preexisting failures (8) are not regressions of the candidate; the
  anti-loop itself stops the repeat. `MCA_TOOL_MAX_METERED_CALLS` is
  overridden by `DIRECT_ORCHESTRATOR_MAX_METERED_CALLS`; `METERED_TOOLS`/ER-08
  are not weakened, but the README claim about all `MCA_TOOL_*` is broader
  than actual behavior.

## Russian outcome

The code and tests match OWNER-LIMITS-REMOVAL-01: 30/40 useful steps, real
`max_output=32000`, no global history deadline, indefinite interval,
shop-repair without a counter; no confirmed regressions, ACL/payment/
idempotency weakening or hidden equivalent limit with budgets OFF. But
APPROVED cannot be given: the changed user-facing copy has no mandatory
independent rendered evidence. After Playwright + Browser Use at 320/390/1280
(empty/filled values, no overflow) and, if needed, copy clarification, the
exact candidate `ba853509` can be approved; changing code/copy requires a new
candidate and re-bound evidence.
