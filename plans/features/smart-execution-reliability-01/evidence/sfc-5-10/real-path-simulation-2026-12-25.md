# SFC-5-10 — isolated real-storage standard-path simulation (2026-12-25)

Purpose: prove both SFC-5-10 legs on the actual product path without mocking
the enforcement/resolution logic under test:

1. new values apply on the standard `run_retrieval` path without any
   S14-specific manual enable;
2. with effective `flags.budgets_enabled=false`, even a saved old numeric
   factcheck budget does not continue enforcement;
3. positive ON control: the same saved old numeric budget is enforced when
   effective budgets are ON.

## Method

`real_path_probe.py` uses only the external search/fetch boundary as offline
fake (`_Agg` / `_offline_fetch`); all configuration and factcheck mechanisms
are real product code over an isolated temporary SQLite database via the
existing asyncpg-compatible shim reused from
`tests/test_p0_persistfix_speech_chat_scope.py`:

`sqlite bot_settings/chat_profiles` -> `ConfigCache._load_all()` ->
`hot_config` -> `chat_params.ChatParamsCache` -> `worker_settings` ->
`budget_gate.resolve_budgets` -> `factcheck_planner.resolve_factcheck_limits`
-> standard `factcheck_planner.run_retrieval(plan, aggregator, ...)` with no
`limits=` argument (exactly how orchestration calls it).

Command (run in worktree, `ADMINBOT_SKIP_DOTENV=1`, not production):

```bash
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python \
  plans/features/smart-execution-reliability-01/evidence/sfc-5-10/real_path_probe.py
```

Result: `RESULT: PASS 6 scenarios` (exit 0; full raw output in
`real_path_probe_output.json`).

## Scenarios and observed results

| scenario | storage / effective config | resolved limits | standard-path `run_retrieval` |
|---|---|---|---|
| `PROD_EFFECTIVE_OFF` | mirror of production 2.58.389 rows: global `flags.budgets_enabled=false` + saved global new values; chat `-1004482340693` flag override false | `budgets_enabled=false`, source `chat`; all budget fields `null`; `page_size=20`, `claim_portion=32`; saved limit sources `global` | 40 claims + refine: 80 queries attempted (40 refine), `budget_exhausted=false`, `budget_seconds=null`, stop `paths_exhausted` |
| `PROD_SAVED_NEW_VALUES_ON` | same production saved global values, only master flag true (no S14-specific manual enable) | `budgets_enabled=true`, source `global`; `120/600/24/64/100000/20/32/2/600` | 40 claims + refine: 64 queries attempted (24 refine), `budget_seconds=600.0`, `budget_exhausted=true` |
| `FACTORY_NEW_VALUES_ON_DEFAULT` | empty storage (no saved limits/flag; factory default budgets ON) | `budgets_enabled=true`, source `default`; new factory values `120/600/24/64/100000/20/32/2/600` | 40 claims + refine: 64 queries attempted (24 refine), `budget_seconds=600.0`, `budget_exhausted=true` |
| `SAVED_OLD_OFF_GLOBAL` | global flag false + saved old chat budget `10/45/3/12/8000/4/8/2/600` | `budgets_enabled=false`, source `global`; all budget fields `null`; saved values visible as `source=chat`; no guessed provenance | 80 queries attempted (40 refine), `budget_exhausted=false`; long text `search_text_truncated=false` with full portions and total > 8000 |
| `SAVED_OLD_OFF_CHAT` | global flag true + chat flag false override + same saved old chat budget | `budgets_enabled=false`, source `chat`; all budget fields `null`; saved values `source=chat` | 80 queries attempted (40 refine), `budget_exhausted=false`; long text `search_text_truncated=false` with full portions and total > 8000 |
| `SAVED_OLD_ON_CONTROL` | global flag true + same saved old chat budget | `budgets_enabled=true`, source `global`; `10/45/3/12/8000/4/8/2/600` all applied; saved limits `source=chat` | 40+refine: 12 queries (saved total cap 12), `budget_exhausted=true`, `budget_seconds=45.0`; 4+refine: 7 queries = 4 base + saved refine cap 3; long text truncated to 8000 chars in 4 portions |

All assertions are based on actual observed state/results, not source-text
matching. No production code was changed by this verification.

## Focused tests executed (worktree product base = production ab2b59349)

- `ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q tests/test_factcheck_resources.py`
  -> **21 passed** (includes `test_off_saved_budget_does_not_enforce_end_to_end`,
  `test_off_ignores_saved_old_budget_and_reports_source`,
  `test_normal_path_uses_plan_chat_limits_without_manual_args`,
  `test_on_deadline_and_query_budget_are_applied`,
  `test_off_removes_deadline_query_and_char_caps`).
- `... -m pytest -q tests/test_smart_corrective_budget_policy.py`
  -> **19 passed**.
- Combined run of `tests/test_smart_exec_ab_round1114.py` together with the
  above: 54 passed, 1 failed —
  `TestSingleToolLoopPolicy::test_no_progress_stops_identical_repeats`
  (`assert len(llm.all_messages) == 3`, got 2). That failure is in the
  tool-loop round counter, unrelated to SFC-5-10 factcheck limits/master
  switch, and is present on the unchanged production product base
  `ab2b593493f696f68d4428effcf4dc09876a016c`; no product code was modified
  for this task.

## Honest boundary

- Production effective-config facts are from read-only SSH queries on
  2.58.389 (`production-effective-config-2026-12-25.md`).
- The saved-old-budget-with-OFF transition is proven in isolated real-storage
  simulation because production currently has no distinct older numeric saved
  budget (its saved global S14 values equal the new defaults). This is
  consistent with Law 15 simulation-first acceptance.
- No live Telegram, production LLM, paid provider call, or hardware check was
  performed or claimed.
