# LLM-BUDGET-BASIS-01 — model timeout/attempt bases (owner audit 2026-12-05 §4)

Base: `9c4caa67e` (2.58.308). Branch: `fix/llm-budget-basis-01`.
Source: `plans/owner_inputs/2026-12-05-epic-audit-findings.md` §4.

## Decision table

| Limit | Purpose in code | Link to real transport/provider policy | Quality impact | Basis / decision |
|---|---|---|---|---|
| `shop_natural_purchase.detect_purchase` `deadline=8.0`, `max_attempts=1` | Auxiliary purchase-intent LLM call before the normal answer | None: 8 s / one attempt are local constants, independent of `models.llm_timeout` (180 s), `models.llm_total_budget` (360 s), `models.llm_max_retries` (2) and provider rate limits | A transient provider error silently lost the paid-request offer for that message; the same semantic decision was also already available to the L1 planner (a second paid call per addressed message) | **Artificial / duplicate. Closed by removal, not by re-basing.** LP-REQUEST-KIND-01 r2 (`ce0a264ca`, deletion commit `e5e321d7c`) deletes `services/shop_natural_purchase.py`, its prompt block and the call; `request_kind` is emitted by the one existing L1 planner. No budget is moved into a new component. |
| `shop_moderation_intent` `deadline=20.0`, `max_attempts=2` (`parse_intent`, `parse_edit_intent`) | Interactive semantic parse of a moderation request / one-field edit | None: 20 s is below the configured request timeout and 2 attempts hardcode one retry, overriding hot-config `models.llm_max_retries` (default 2 → 3 attempts). It was unrelated to provider rate limits/backoff | One transient failure after the local retry turned into `llm_unavailable`; a retry could also be refused by the provider while the configured policy would have handled it. It did not affect authorization/execution (server-side validation stays) | **No basis as a separate budget. Tied to the shared transport policy.** Both calls now pass `deadline=None, max_attempts=None`; `LLMClient.generate_background` reads the effective hot-config timeout/total budget/backoff/retry policy. If an operator wants a shorter interactive fuse, it belongs in the shared policy, not a per-call constant. |
| `shop_task_plan` dependency on `direct_l1.L1_MAX_CALLS_PER_LEG=3` | Upper bound of the plan compile loop | None: it is the L1 ladder's paid-call cap (primary + up to two field/budget corrections). The shop planner used it for a different contour and additionally retried transient failures in the outer loop, while `LLMClient.generate` already performs configured retries and provider fallback. On persistent errors one plan could therefore multiply transport attempts (up to 3 outer × transport policy) | Duplicate retries could increase paid calls and latency; the numeric coupling made the shop planner depend on an unrelated L1 budget | **Inherited / duplicate. Decoupled and duplication removed.** Transient failure now returns `provider_error` after the transport's own policy; the planner owns only deterministic repairs. `SHOP_PLAN_MAX_REPAIRS=2` is a local loop-protection bound (primary + two *different* repairs), documented as reliability, not a provider/product quota. Identical failure still stops as `no_progress`; no unlimited loop was introduced. |

## Duplicate classifier — closed by LP-REQUEST-KIND-01 (handoff, not duplicated here)

This branch is based on `9c4caa67e`, where `services/shop_natural_purchase.py`
still exists. The module is deleted by the concurrent LP-REQUEST-KIND-01 r2
candidate (`ce0a264ca`, on `e5e321d7c`); its evidence already records the
handoff of the remaining §4 budgets to this unit.

* Before: each addressed direct message could make one extra LLM call
  (`detect_purchase`) and then the normal L1 planner call — two semantic calls.
* After (LP-REQUEST-KIND-01): one L1 planner call emits
  `request_kind=managed_service` + `service_id`; the post-L1 branch starts the
  same shop checkout. The second classifier and its `8 s / 1 attempt` budget
  no longer exist.
* This branch deliberately does **not** modify `shop_natural_purchase.py`,
  `shop_panel.try_natural_purchase`, `prompt_registry` or the L1 prompt/schema:
  that would conflict with the in-flight LP-REQUEST-KIND-01 change. The
  purchase-classifier item is closed by that deletion, not by new code here.

## RED / GREEN (measured)

| Check | Base `9c4caa67e` | Candidate |
|---|---|---|
| `test_transient_failure_is_not_duplicated_by_the_planner` | original contract retried inside the planner: `attempts=2`, `llm.calls=2` | `attempts=1`, `llm.calls=1`, `reason=provider_error` |
| `test_transport_recovers_transient_failure_within_its_own_policy` | n/a (base retried in the planner) | `semantic_calls=1`, `http_attempts=2`, `outcome.ok` |
| `test_parse_intent_delegates_timeout_and_retries_to_transport` | base passes `deadline=20.0`, `attempts=2` (assertion would fail) | `deadline=None`, `attempts=None` |
| `test_parse_edit_intent_delegates_...` | same 20.0 / 2 | `None` / `None` |
| `test_none_uses_effective_transport_policy` (`test_llm_client`) | signature requires float/int; `float(None)` is not a valid path | `max_retries=2` → 3 HTTP attempts; no local budget |
| Deterministic repair loop (invalid JSON → repaired; identical failure → stop; second distinct repair) | 2–3 calls, unchanged | 2–3 calls, unchanged; `no_progress` preserved |

The two pre-existing grant-issuance failures in
`test_managed_directives_full_sequence_2026_12_04.py` and
`test_prod_agentic_delivery_258302.py` (`stack.grants.issue_for_order` returns
`None`) were reproduced on a clean stash of this base and are unrelated to the
planner/transport changes.

## Tests run

* Focused: `test_shop_replan_recovery_2026_12_04.py`,
  `test_shop_moderation_intent.py`, `TestGenerateBackgroundF1` — **42 passed**.
* Full `tests/test_llm_client.py` — **117 passed**; the three changed suites
  together (`replan` + `moderation_intent` + `llm_client`) — **154 passed**.
* Vote/lifecycle consumers of `parse_intent`/`parse_edit_intent`
  (`test_shop_adaptive_votes`, `test_shop_vote_effects`,
  `test_shop_vote_lifecycle`, `test_shop_duration_limits`) — **84 passed**.
* Shop/prepay/planner/moderation set — **132 passed, 2 failed pre-existing**
  (grant issuance, verified on base); natural-purchase/release/panel —
  **71 passed**; agentic execution/prod delivery — **47 passed, 2 failed**
  with the same pre-existing grant failure.
* No live Telegram E2E or real provider call was needed: the change removes
  local budgets and delegates to the already tested client transport policy.
  The semantic moderation choice itself is unchanged (model-owned; server
  validation/authorization unchanged).

## Honest gaps

* On this branch the old `shop_natural_purchase.py` file is still present
  until LP-REQUEST-KIND-01 merges; the classifier is not removed twice here.
* Worst-case waiting time for a moderation parse is now the shared transport
  policy (up to the configured total budget) instead of 20 s. That is the
  price of not inventing a per-call budget; normal latency is unchanged and
  operators can tune the shared policy.
* Live moderation/plan execution was not re-run; the changed seam is the LLM
  transport call, covered by controlled fakes and the real client unit suite.
