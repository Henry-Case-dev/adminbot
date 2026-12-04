# LLM-BUDGET-BASIS-01 — model timeout/attempt bases (owner audit 2026-12-05 §4)

Base: `9c4caa67e` (2.58.308). Branch: `fix/llm-budget-basis-01`.
Source: `plans/owner_inputs/2026-12-05-epic-audit-findings.md` §4.
Review history: `plans/reports/review-llm-budget-basis-01-2026-12-05.md`
(candidate `5abf5ce7c`); B1 fixed below.

## Decision table

| Limit | Purpose in code | Link to real transport/provider policy | Quality impact | Basis / decision |
|---|---|---|---|---|
| `shop_natural_purchase.detect_purchase` `deadline=8.0`, `max_attempts=1` | Auxiliary purchase-intent LLM call before the normal answer | None: 8 s / one attempt are local constants, independent of `models.llm_timeout` (180 s), `models.llm_total_budget` (360 s), `models.llm_max_retries` (2) and provider rate limits | A transient provider error silently lost the paid-request offer for that message; the same semantic decision was also already available to the L1 planner (a second paid call per addressed message) | **Artificial / duplicate. Closed by removal, not by re-basing.** LP-REQUEST-KIND-01 r2 (`ce0a264ca`, deletion commit `e5e321d7c`) deletes `services/shop_natural_purchase.py`, its prompt block and the call; `request_kind` is emitted by the one existing L1 planner. No budget is moved into a new component. |
| `shop_moderation_intent` `deadline=20.0`, `max_attempts=2` (`parse_intent`, `parse_edit_intent`) | Interactive semantic parse of a moderation request / one-field edit | The **attempt count** had no basis: `max_attempts=2` hardcoded one retry and overrode hot-config `models.llm_max_retries` (default 2 → 3 attempts). The **deadline** was a real user-facing UX bound (Telegram command latency), but was a local magic constant | One transient failure after the local retry turned into `llm_unavailable`; a retry could also be refused by the provider while the configured policy would have handled it. Removing the deadline entirely let one stalled parse hold an interactive command for up to 360 s with no typing/ack | **Mixed: attempt count removed, interactive bound kept and named.** `max_attempts=None` — retries/backoff/HTTP timeout/total budget stay transport-owned. `deadline` comes from the named setting `SHOP_MODERATION_INTENT_DEADLINE_SECONDS` (documented default 20 s, `config/settings.py`), scope only the interactive moderation parse; expiry is an honest `llm_unavailable`, not a product quota. The post-payment worker is explicitly documented to use the same bound (normal route freezes typed capability before payment). |
| `shop_task_plan` dependency on `direct_l1.L1_MAX_CALLS_PER_LEG=3` | Upper bound of the plan compile loop | None: it is the L1 ladder's paid-call cap (primary + up to two field/budget corrections). The shop planner used it for a different contour and additionally retried transient failures in the outer loop, while `LLMClient.generate` already performs configured retries and provider fallback. On persistent errors one plan could therefore multiply transport attempts (up to 3 outer × transport policy) | Duplicate retries could increase paid calls and latency; the numeric coupling made the shop planner depend on an unrelated L1 budget | **Inherited / duplicate. Decoupled and duplication removed.** Transient failure now returns `provider_error` after the transport's own policy; the planner owns only deterministic repairs. `SHOP_PLAN_MAX_REPAIRS=2` is a local loop-protection bound (primary + two *different* repairs), documented as reliability, not a provider/product quota. Identical failure still stops as `no_progress`; no unlimited loop was introduced. |

## B1 — interactive moderation deadline (review `54a89d19`)

Problem: candidate `5abf5ce7c` passed `deadline=None` for both interactive
parses. On a stalled provider the real defaults (`LLM_TOTAL_BUDGET=360 s`,
`LLM_TIMEOUT=180 s`, `LLM_MAX_RETRIES=2`) could hold `/shop` for about six
minutes with no typing indicator or acknowledgement.

Fix (this commit):

* `config/settings.py`: new named env setting
  `SHOP_MODERATION_INTENT_DEADLINE_SECONDS` (`_env_float_min`, default `20.0`,
  minimum `1.0`). Comment states basis (interactive latency), scope (only
  interactive moderation parse), and boundary (predictable `llm_unavailable`).
* `services/shop_moderation_intent.py`: `interactive_deadline_seconds()` reads
  that setting; both `parse_intent` and `parse_edit_intent` pass it as
  `deadline` and keep `max_attempts=None`. No new per-call attempt cap, no
  local backoff, no second transport contour.
* Not a mechanical restoration of `20 s / 2`: only the deadline returns, from a
  setting; the local retry override does not. The 360 s transport budget still
  governs background/planner calls and is untouched.
* `services/shop_vote_effects.py`: comment makes the post-payment worker policy
  explicit — it shares the same interactive bound (as at base); the normal route
  freezes the typed intent before payment, and a stalled provider does not
  benefit from a six-minute wait.

## NB-1 — corrected RED claim

`test_transport_recovers_transient_failure_within_its_own_policy` **passes on
clean base `9c4caa67e`** (measured: 1 passed). `PolicyTransportLLM` hides the
first failure inside its own `generate`, so the base planner never sees a
transient error; it is a regression guard, not a RED proof. The genuine RED is
`test_transient_failure_is_not_duplicated_by_the_planner`: on base it fails with
`attempts=2` / plan accepted; with the candidate it returns `provider_error`
after `attempts=1` / `llm.calls=1`. This table is corrected below.

## NB-2 — malformed HTTP 200 is not retried blindly

The old `_transient_error` also covered `LLMBadResponseError`, so the base
planner paid for an identical second call after a malformed 200. The candidate
returns `provider_error` on the first such exception, and `LLMClient._post`
does not retry a malformed HTTP 200 (and `generate_with_metadata` skips its
fallback for `LLMBadResponseError`). This is deliberate **no-blind-repeat**:
resending an identical prompt cannot repair a malformed response. New test
`test_malformed_response_is_not_repeated_blindly` pins the chosen behavior.
Measured RED on `9c4caa67e`: planner retried (`attempts=2`, plan accepted,
warning `transient model failure, retrying`). GREEN on the candidate:
`attempts=1`, `llm.calls=1`, `reason=provider_error`.

## RED / GREEN (measured)

| Check | Base `9c4caa67e` | Candidate |
|---|---|---|
| `test_transient_failure_is_not_duplicated_by_the_planner` | planner retried inside itself: `attempts=2`, plan accepted (test fails) | `attempts=1`, `llm.calls=1`, `reason=provider_error` |
| `test_transport_recovers_transient_failure_within_its_own_policy` | **passes on base** (NB-1; regression guard, not RED) | `semantic_calls=1`, `http_attempts=2`, `outcome.ok` |
| `test_malformed_response_is_not_repeated_blindly` (NB-2) | `attempts=2`, plan accepted after retry | `attempts=1`, `reason=provider_error` |
| `test_parse_intent_uses_interactive_deadline_and_transport_retries` | `deadline=20.0`, `max_attempts=2` (new contract fails) | `deadline=<setting, default 20.0>`, `max_attempts=None` |
| `test_parse_edit_intent_uses_interactive_deadline_and_transport_retries` | same `20.0 / 2` | `deadline=<setting>`, `max_attempts=None` |
| `test_interactive_deadline_is_configurable` | no named setting exists | patched setting `3.5` reaches `generate_background` as `deadline=3.5` |
| `test_stalled_transport_is_bounded_by_interactive_deadline` | scaled probe (`_budget=1.0 s`, `_timeout=5 s`, retries=2): **1.063 s**, **3 HTTP attempts**, `llm_unavailable`; with real defaults up to **360 s** | scaled probe (`deadline=0.25 s`, same budget/timeout/retries): **0.312 s**, **1 HTTP attempt**, `llm_unavailable`; with real defaults bounded by **20 s** |
| Deterministic repair loop (invalid JSON → repaired; identical failure → stop; second distinct repair) | 2–3 calls, unchanged | 2–3 calls, unchanged; `no_progress` preserved |

The two pre-existing grant-issuance failures in
`test_managed_directives_full_sequence_2026_12_04.py` and
`test_prod_agentic_delivery_258302.py` (`stack.grants.issue_for_order` returns
`None`) were reproduced on a clean stash of base and are unrelated to this
change. Likewise, `test_param_catalog.py::{test_pg_keys_dotted_and_unique,
test_group_counts_match_design}` fails identically on candidate base
`5abf5ce7c` (REGISTRY count drift 304 vs 296) and is not caused by this fix.

## Tests run

* Focused: `test_shop_moderation_intent.py`,
  `test_shop_replan_recovery_2026_12_04.py`, `test_llm_client.py` —
  **157 passed**.
* Full `tests/test_param_catalog.py` — **39 passed, 2 named pre-existing
  failures** (reproduced on `5abf5ce7c`: `limits 304 != 296` and the dotted-key
  baseline). The new completeness pin, configurable-setting pin and
  `Settings` field count (479) pass.
* Vote/lifecycle consumers of `parse_intent`/`parse_edit_intent`
  (`test_shop_adaptive_votes`, `test_shop_vote_effects`,
  `test_shop_vote_lifecycle`, `test_shop_duration_limits`) are rerun after the
  change; see the final test log in the task checkpoint.
* No live Telegram E2E or real provider call was needed: the changed property
  is a deterministic timing bound on the already tested transport seam,
  covered with a slow `httpx.MockTransport` through the real
  `LLMClient`/`_post` path. Semantic moderation choice and server-side
  authorization/validation are unchanged.

## Honest gaps

* On this branch the old `shop_natural_purchase.py` file is still present
  until LP-REQUEST-KIND-01 merges; the classifier is not removed twice here.
* The interactive bound defaults to 20 s and is env-tunable, not hot-reloadable:
  changing `SHOP_MODERATION_INTENT_DEADLINE_SECONDS` requires a restart. The
  transport policy (`models.llm_*`) remains hot-applied.
* Live moderation/plan execution was not re-run; the changed seam is the LLM
  transport call, covered by controlled fakes and the real client unit suite.
