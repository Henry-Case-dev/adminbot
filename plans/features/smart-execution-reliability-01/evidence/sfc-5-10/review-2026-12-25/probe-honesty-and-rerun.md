# SFC-5-10 probe honesty and independent rerun — 2026-12-25

Candidate worktree read-only: `/scratch/worktrees/b09e23f3a1543f6e/smart-exec-resume-2026-12-25-7282869d6023-5e5739dd`
HEAD = candidate evidence/map commit `83315c3a274ce13f60e9b06c3b6abd6eedfebf10`; base `58faeb54c26427776b8c2d4135cf98453d986b98`.

## Probe honesty review (`real_path_probe.py`, 355 lines)

- Uses real product configuration/resolution stack: temporary SQLite (`bot_settings`, `chat_profiles`) via existing `SqlitePg` shim → `ConfigCache._load_all()` → `hot_config.set_config_cache` → `chat_params.ChatParamsCache` → `worker_settings` / `budget_gate.resolve_budgets` (inside `resolve_factcheck_limits`) → `factcheck_planner.resolve_factcheck_limits` → `factcheck_planner.run_retrieval(plan, aggregator, ...)` with no `limits=` argument for standard-path runs (lines 77-91, 105-136, 159-200, 203-245, 248-311).
- Only external search/fetch boundary is offline fake `_Agg` / `_offline_fetch` and test plan builders imported from existing `tests/test_factcheck_resources.py`; enforcement/resolution/planner are not mocked.
- No branches keyed on scenario names/topics to alter product behavior; branches only choose configuration inputs (`flag_scope == "global"` / `"chat"` at lines 206-213). Assertions check explicit contract values (new defaults 120/600/24/64/100000/20/32/2/600; old saved 10/45/3/12/8000/4/8/2/600; ON/OFF behavior); no hardcoded expected results substituted for product output.
- Probe does not write to worktree or production; uses in-memory SQLite. `real_path_probe_output.json` is the committed raw output with trailing `RESULT: PASS 6 scenarios`.

## Independent rerun

Command (from `/tmp/opencode`):
`ADMINBOT_SKIP_DOTENV=1 timeout 180 /scratch/r05-venv312/bin/python <worktree>/plans/features/smart-execution-reliability-01/evidence/sfc-5-10/real_path_probe.py`
Result: **exit 0, `RESULT: PASS 6 scenarios`**, output in `checks/real-path-probe-rerun.txt`.
Parsed JSON of rerun is byte-for-byte structurally identical (`equal: True`) to committed `real_path_probe_output.json`.

Scenarios observed:
- `PROD_EFFECTIVE_OFF`: `budgets_enabled=false`, source `chat`, all budget fields `null`, `page_size=20`, `claim_portion=32`, run40 80 queries/40 refine, `budget_exhausted=false`.
- `PROD_SAVED_NEW_VALUES_ON`: `budgets_enabled=true`, source `global`, 120/600/24/64/100000/20/32/2/600, run40 64/24, `budget_seconds=600.0`, exhausted true.
- `FACTORY_NEW_VALUES_ON_DEFAULT`: source `default`, same new values, run40 64/24, exhausted true.
- `SAVED_OLD_OFF_GLOBAL` and `SAVED_OLD_OFF_CHAT`: `budgets_enabled=false`, all budget fields `null`, old values visible with source `chat`, run40 80/40, not exhausted; text not truncated (26766 chars, 1 portion). Structural `page_size=4`/`claim_portion=8` remain from saved old config, as structural non-budget fields.
- `SAVED_OLD_ON_CONTROL`: old 10/45/3/12/8000/4/8/2/600 enforced; run40 12 queries/exhausted, text truncated to 8000 chars in 4 portions.

## Focused tests independently run

- `ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest tests/test_factcheck_resources.py -q` → **21 passed** (exit 0), `checks/pytest-factcheck-resources.txt`.
- `... tests/test_smart_corrective_budget_policy.py -q` → **19 passed** (exit 0), `checks/pytest-smart-corrective-budget-policy.txt`.
- `... tests/test_smart_exec_ab_round1114.py -q` → **14 passed, 1 failed** (`TestSingleToolLoopPolicy::test_no_progress_stops_identical_repeats`), exit 1; matches documented pre-existing product-base tool-loop failure (`checks/pytest-smart-exec-ab-round1114.txt`).
