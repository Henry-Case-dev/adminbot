# SHOP-AGENTIC-EXECUTION-01 r8 — semantic event, delayed terminal, F1–F5

- **Role:** Builder evidence after the independent r8 source review; candidate
  bound, not an independent review and not full epic/shop acceptance.
- **Base / parent:** `35219b5e7d1ab8ea8b6ab859e6627773eb9becfb`
  (tree `e19c97a22a1945565a7a964b705fc7fe7a9675c8`), the reviewed r8 candidate.
- **Candidate:** the commit containing this directory. No deploy, no push, no
  remote branch change, no queue write.

Review source: `evidence/shop-agentic-r8-review-inputs/reviewer/REVIEW.md`
(sha256 `151e775990da523875070996d0d1d73f8bba527dc40575d56e4ef3d664ffc6a9`).

## Addressed findings

### F1 (blocking) — semantic prompt is now a registered factory block
- `managed_directives._SEMANTIC_EVENT_SYSTEM_PROMPT` is declared via
  `prompt_registry.declare_prompt` as `shop.task_event.semantic`
  (label `shop-task-event-semantic-01`, seal `832ba84cd286`).
- It is part of `FACTORY_SET_SHA256_12` (now `cc3004e9b28f`); the two literal
  pins and the EVOL-018 count pins were updated (95 candidates / 93 closed /
  2 allowlist / 0 outside; file count unchanged at 391).
- The instruction is not hidden in `PROMPT_AUDIT_ALLOWLIST`; the real
  `test_evol014_meme_initiative.py::test_factory_prompt_is_exact_literal_and_registered`
  audit now passes.

### F2 — reachability before any grant mutation
- `TaskEffect.handler` runs `materialized_schedule_problem` **before**
  `extend_grant_expiry` (and before any other grant mutation), while keeping
  the one captured `materialization_now` shared with `create_directive`.
- New test `test_stale_schedule_does_not_extend_the_grant` reads the durable
  grant before/after a stale plan and asserts the expiry is unchanged.

### F3 — notice only for the failure that performed the transition
- `_fail_order` now returns `True` only when this call performed the terminal
  transition (FAILED/CANCELLED). Already terminal orders (buyer/admin cancel,
  concurrent delivery, earlier failure, refund already queued) return `False`.
- `_fail_order_safe` / `_fail_order_attention_safe` propagate the result
  (False on their internal failure).
- The effect-failure path sends `_notify_task_failure` only when
  `transitioned` is true and the fresh order is a terminal TASK.
- New tests: buyer cancel during compilation (no notice), concurrent delivery
  that wins the race (DELIVERED, no notice), and already-terminal repeat.

### F4 — explicit oracles
- Paid stale task: `FAILED` + `REFUND_PENDING` + notice; notifier observes the
  order already terminal.
- Free stale task: `CANCELLED` (no payment), notice, no Stars refund.
- A repeated tick and a second queued job produce no second notice.
- DELIVERED concurrent delivery produces no failure notice.

### F5 — no new caller-local deadline
- Removed `SEMANTIC_EVENT_MATCH_TIMEOUT_SECONDS` and the `deadline=` override.
  `semantic_event_matches` now calls the existing
  `LLMClient.generate_background(messages, purpose=...)` and lets the client
  transport policy own timeout/retry/backoff.
- The semantic test fake records call kwargs and asserts no local override.

### Preserved from r8
- R4-F3 shared instant between reachability and durable creation
  (`test_clock_tick_between_check_and_create_cannot_drop_a_run`).
- R5-J2 semantic seam: structural `event_matches`, real-LLM boolean check,
  literal `text_contains` control, duplicate pre-check, no substring fallback,
  no phrase table / second executor / scheduler / migration.

## Changed files (this fix)

- `services/managed_directives.py`
- `services/shop_task_effect.py`
- `services/shop_execution.py`
- `services/prompt_registry.py`
- `tests/test_shop_task_semantic_delay_r8.py`
- `tests/test_evol018_prompt_audit.py` (count pin)
- `tests/test_expression_isolation_followup.py` (literal pin)
- `tests/test_p0_prompts_core.py` (literal pin)
- `evidence/shop-task-root-fix-r8/`

Not touched: `services/shop_personality_effect.py`,
`tests/test_shop_personality_task_effects.py`, UI/viewer, deploy,
Telegram/live, production.

## Exact commands and results

Environment: Python 3.12 venv `/scratch/oc-abvenv312`, worktree root.

| Command | Result | Evidence |
|---|---|---|
| `python -m pytest tests/test_shop_task_semantic_delay_r8.py -q` | **18 passed** | `results/green_pytest_focused.txt` (combined run) |
| `python -m pytest tests/test_shop_task_semantic_delay_r8.py tests/test_shop_task_schedule_provenance_r7.py tests/test_shop_task_root_fix_r6.py tests/test_shop_personality_task_effects.py tests/test_interval_term_2026_12_04.py -q` | **98 passed** | `results/green_pytest_focused.txt` |
| `python -m pytest tests/test_shop_agentic_execution.py tests/test_managed_directives.py tests/test_shop_task_delivery_state.py tests/test_p0_prompts_core.py tests/test_expression_isolation_followup.py tests/test_prod_agentic_delivery_258302.py -q` | **122 passed** | `results/green_pytest_related.txt` |
| `python -m pytest "tests/test_shop_*.py" tests/test_managed_directives.py -q` | candidate **1809 passed / 4 failed**; previous `35219b5e` **1804 / 4**; base `1bb6d18d` **1791 / 4**, same 4 IDs | `results/shop_set_candidate_vs_base.txt` |
| `python -m pytest tests/test_evol018_prompt_audit.py tests/test_evol014_meme_initiative.py tests/test_p0_prompts_core.py tests/test_expression_isolation_followup.py -q` | **91 passed / 2 failed** (pre-existing schema 48-vs-63 assertions) | `results/prompt_audit.txt` |
| `python -m pytest tests/test_evol018_prompt_audit.py tests/test_p0_prompts_core.py tests/test_expression_isolation_followup.py -q` | **25 passed** (seals, FACTORY and literal pins) | `results/prompt_seals_and_pins.txt` |
| `PYTHONPATH=. python evidence/shop-task-root-fix-r8/probe_r8.py` | `ok: true` | `results/green_probe_r8.json` |
| `python -m compileall -q services/... handlers/direct_chat.py tests/...` | rc 0 | this record |
| `git diff --check` | rc 0 | this record |

Pre-existing failures, identical on parent `35219b5e` (see
`results/preexisting_parent_failures.txt`; that run failed 3/65 because the
unregistered semantic prompt was still caught by the audit):
- `tests/test_evol014_meme_initiative.py::test_fresh_db_migrates_to_v41_with_quota_and_claim_tables`
- `tests/test_evol014_meme_initiative.py::test_v39_db_upgrades_to_v40_without_data_loss`
- Shop set: the same four `test_shop_settlement_fix_*` / `test_shop_task_plan_contract_*` IDs as before.

## RED / GREEN

RED on parent `35219b5e` (temporary detached worktree, the updated test file
copied in, then removed): **4 failed, 14 passed** in
`results/base_red_r9.txt`:
- F1 registered-seal test (block absent),
- F2 stale grant extension,
- F3 cancel during compilation (false failure notice),
- F5 caller deadline override (`kwargs` contained `deadline=30.0`).

The same parent run of `tests/test_evol014_meme_initiative.py` failed
`test_factory_prompt_is_exact_literal_and_registered` (unregistered prompt);
the candidate run passes it (`results/preexisting_parent_failures.txt`).

GREEN on the fixed candidate: 18/18 new file, 98 focused, 122 related,
1809/4 shop set (+5 tests vs previous candidate, zero new failures),
25/25 prompt seals/pins, probe `ok: true`.

## Evidence files

- `README.md` (this file)
- `MANIFEST.json`
- `SHA256SUMS`
- `probe_r8.py`
- `results/base_red_r9.txt`
- `results/green_probe_r8.json`
- `results/green_pytest_focused.txt`
- `results/green_pytest_related.txt`
- `results/prompt_audit.txt`
- `results/prompt_seals_and_pins.txt`
- `results/preexisting_parent_failures.txt`
- `results/shop_set_candidate_vs_base.txt`

## Limitations / still unverified

- No real provider call in this worktree (no `.env`): the semantic seam is
  exercised through the real `notify_event`/`LLMClient` edge with a scripted
  model; real topic judgement, latency and provider failure behaviour need an
  independent live run.
- No Telegram live delivery, rendered UI/Mini App, or visual acceptance; the
  buyer notice is asserted through the real worker + notifier seam only.
- No deploy/production verification; no schema migration added.
- Independent reviewer execution and full epic acceptance remain open.
