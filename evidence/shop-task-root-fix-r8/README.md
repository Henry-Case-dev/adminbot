# SHOP-AGENTIC-EXECUTION-01 r8 — semantic event + delayed terminal + check/create

- **Role:** Builder evidence for the r7 NEEDS_FIXES; candidate-bound, not an
  independent review and not full epic/shop acceptance.
- **Base / parent:** `1bb6d18dfe3d9a5b478c4ebd5b6b77ca611f93b2`
  (tree `96781cecf0b501a7d346c12ce253f2e1c53ee92e`), the exact r7 candidate.
- **Candidate:** the commit containing this directory. No deploy, no push, no
  remote branch change, no queue write.

## Findings addressed

1. **R4-F3 — delayed schedule must reach the real terminal order and a
   user-visible result.** The r7 effect raised `task_schedule_unreachable`
   before any directive existed, so the directive settlement (the normal
   task-failure reporter) never saw it: the order reached a terminal state but
   the buyer received no message.
2. **check/create race.** The reachability check read the clock and
   `create_directive` read it again later. An interval grid is anchored at the
   directive's durable `created_at` (or `starts_at`), so a wall-clock tick
   between the two reads could pass the check and still persist a grid with
   fewer than the accepted `max_runs`.
3. **R5-J2 — semantic event trigger.** A natural topic/meaning request
   ("when I write about the weather / a walk") compiled to a literal
   `text_contains` substring; messages that carried the meaning without that
   exact substring never fired the event. The literal control worked.

## Fixes

### R4-F3 (`services/shop_task_effect.py`, `services/shop_execution.py`)
- The reachability check and `create_directive` now share one captured
  `materialization_now`; there is no clock read or `await` between the check
  and the persisted creation.
- `ShopOrderExecuteWorker` reports a `ShopEffectFailed` for
  `ProductKey.TASK` through the existing `_notify_task_failure` **after** the
  terminal order write landed. Paid → `FAILED` + `REFUND_PENDING`; free →
  `CANCELLED`; a concurrent delivery is left untouched and not notified.
- No new notifier, no second settlement path, no UI copy change: the existing
  buyer message is reused.

### R5-J2 (`services/managed_directives.py`, `services/shop_task_plan.py`,
`handlers/direct_chat.py`, `services/prompt_registry.py`)
- New optional `trigger.semantic` — a short user-defined meaning/topic
  condition, validated only on event triggers, non-empty, bounded to 500 chars.
- `event_matches` stays a pure structural matcher. `notify_event` accepts the
  project LLM client (`semantic_llm`) and evaluates `trigger.semantic` through
  `semantic_event_matches` → real `LLMClient.generate_background` with a 30 s
  auxiliary liveness bound; the answer is parsed as one boolean. A transport or
  parse failure does not fire and is not downgraded to a substring match.
- A duplicate `event_key` is pre-checked before the model call, so a duplicate
  update is not evaluated twice; the transactional insert remains the final
  dedup.
- `text_contains` is unchanged and remains the explicit literal control.
- Planner prompt `shop.task_plan` now separates `semantic` (meaning/theme) from
  `text_contains` (literal word only). Revision `plan-09 → plan-10`; seal
  recomputed to `bc00a956469a`; `FACTORY_SET_SHA256_12` recomputed to
  `bb9b7153ca2a`; the two literal pins updated.
- No phrase table, no keyword router, no second executor/scheduler, no schema
  migration.

## Changed files

Product:
- `services/shop_task_effect.py`
- `services/shop_execution.py`
- `services/managed_directives.py`
- `services/shop_task_plan.py`
- `handlers/direct_chat.py`
- `services/prompt_registry.py`

Tests:
- `tests/test_shop_task_semantic_delay_r8.py` (new)
- `tests/test_expression_isolation_followup.py` (pin only)
- `tests/test_p0_prompts_core.py` (pin only)

Not touched: `services/shop_personality_effect.py`,
`tests/test_shop_personality_task_effects.py`, UI/viewer, deployment,
Telegram/live, production.

## Exact commands and results

Environment: Python 3.12 venv `/scratch/oc-abvenv312`, worktree root.

| Command | Result | Evidence |
|---|---|---|
| `python -m pytest tests/test_shop_task_semantic_delay_r8.py -q` | **13 passed** | `results/green_pytest_focused.txt` (combined run) |
| `python -m pytest tests/test_shop_task_semantic_delay_r8.py tests/test_shop_task_schedule_provenance_r7.py tests/test_shop_task_root_fix_r6.py tests/test_shop_personality_task_effects.py tests/test_interval_term_2026_12_04.py -q` | **93 passed** | `results/green_pytest_focused.txt` |
| `python -m pytest tests/test_shop_agentic_execution.py tests/test_managed_directives.py tests/test_shop_task_delivery_state.py tests/test_p0_prompts_core.py tests/test_expression_isolation_followup.py tests/test_prod_agentic_delivery_258302.py -q` | **122 passed** | `results/green_pytest_related.txt` |
| `python -m pytest "tests/test_shop_*.py" tests/test_managed_directives.py -q` | candidate **1804 passed / 4 failed**; base **1791 passed / 4 failed**, same 4 IDs | `results/shop_set_candidate_vs_base.txt` |
| `PYTHONPATH=. python evidence/shop-task-root-fix-r8/probe_r8.py` | `ok: true` | `results/green_probe_r8.json` |
| `python -m compileall -q services/shop_task_effect.py services/shop_execution.py services/managed_directives.py services/shop_task_plan.py handlers/direct_chat.py` | rc 0 | this record |
| `git diff --check` | rc 0 | this record |

Pre-existing failures (same on base and candidate, unrelated to r8):
- `tests/test_shop_settlement_fix_2026_12_12.py::test_two_compatible_shared_purchases_both_hold`
- `tests/test_shop_settlement_fix_r2_2026_12_12.py::test_compatible_shared_behavior_overlays_coexist_and_survive_cancel`
- `tests/test_shop_settlement_fix_r4_2026_12_13.py::test_reverse_free_agreement_zero_price_is_not_rejected`
- `tests/test_shop_task_plan_contract_2026_12_12.py::test_opposite_chatwide_task_purchase_is_refused`
- `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
  (prompt-registry pointer drift, pre-existing)

## RED / GREEN

RED on exact base `1bb6d18df` (temporary detached worktree, the r8 test file
copied in, then removed): **11 failed, 2 passed** in
`results/base_red_r8.txt`. The two base passes are the literal
`text_contains` control and the effect-factory smoke; every semantic,
delayed-terminal and race assertion fails on base.

GREEN on the r8 candidate: 13/13 in the focused file, 93/93 focused, 122/122
related, +13 tests on the full shop set with zero new failures, probe
`ok: true`.

## Limitations / still unverified

- **No real provider call in this worktree** (no `.env`): the semantic path is
  proven through the real `notify_event`/`LLMClient` seam with a scripted LLM
  edge. Actual model topic judgement and provider latency need an independent
  live run.
- **No Telegram live, rendered UI/Mini App, or visual acceptance.** The buyer
  notice is asserted through the real worker + notifier seam, not a real
  Telegram delivery.
- **No deploy / production check.** No migration was added.
- Independent reviewer execution and full epic acceptance remain open.
