# Tests and checks (candidate `126dddd5b2bade421e29818e5f78a1594034885c`)

Environment: `/scratch/oc-abvenv312/bin/python` (Python 3.12.16),
Node for JS harness.

## New deterministic tests (`tests/test_sys_dream_budgets_off_01.py`)

Result: **18 passed**.

Covers:
- budget_gate global OFF inheritance, chat ON/OFF override, NULL/garbage
  inherit, last-known-valid OFF preserved on read error;
- worker_budget chat OFF vs global ON: usage recorded, enforcement/degradation
  disabled for that chat, neighbor chat ON still enforced;
- ordinary dream budgets OFF ignores daily distillation/token caps, near-limit,
  max_clusters_per_run (6 clusters processed, usage written, no budget skip);
  ON control still stops; chat-off override vs neighbor ON;
- feature gate disabled logs `skipped/gate_disabled` (not `budget_skip`, no
  run-ok), manual still `gate_override`;
- deep sleep budgets OFF: resource gate ignores daily attempt caps; owner
  global `flags.deep_sleep_enabled=false` + chat override true runs while
  neighbor inherits disabled; auto deep run passes token cap + daily attempts
  + max_paradigms, writes 2 paradigms and traits; `_deep_budget_ok` OFF vs ON;
  `_run_deep_all` processes all chats OFF vs 1 ON; legacy resolver daily_limit
  bypassed OFF;
- persona traits read tentative `bot_self_reply` fact under budgets OFF and
  write trait; expired/other-origin facts ignored;
- `enrich_history` budgets OFF completes all rounds vs default cap ON;
- populated multi-chat background memory load (3 chats × 3 clusters,
  max_chats/max_clusters/daily caps set to 1, budgets OFF): 9 clusters
  distilled, no budget skips, watermarks advanced, tentative self facts
  available in all chats.

## Targeted / broad checks

- Focused suite (`test_deep_sleep.py`, `test_dream_persona_traits.py`,
  `test_feature_gates.py`, `test_evol009_memory_diagnostics.py`,
  `test_bot_persona.py`, `test_mca06_sleep_bc/de/fg/i`, `test_mca17_sleep_*`,
  plus new tests): **311 passed, 6 failed** — all 6 `test_sleep_manual_cascade_round1018.py`
  failures are pre-existing fake-LLM `generate()` lacking `role` kwarg (same at
  base, verified by stash/replay on `test_dream_worker`).
- Broad clean set (new tests + `test_memory_consolidation_round1021.py` +
  `test_evol009_memory_diagnostics.py` + `test_mca06_sleep_bc/de/fg/i` +
  `test_mca17_sleep_memory_workers_round1050.py` +
  `test_virtual_telegram_sim_populated.py` +
  `test_budget_unlimited_round1019.py` + `test_feature_gates.py`):
  **257 passed**.
- Populated simulator test `tests/test_virtual_telegram_sim_populated.py`:
  **1 passed**.
- JS UI label checks: `node tests/js/asap8_v6_p1_d09_panels_test.js` →
  `P1-D09-PANELS-UNIT-OK`; `node tests/js/round1047_mca17c_ui_test.js` →
  `MCA17C-UI-OK`.
- `py_compile`/`compileall` for all 14 changed Python files + new test:
  **OK** (`PY_COMPILE_CHANGED_OK`, `COMPILEALL_CHANGED_OK`).
  Whole-tree `compileall services` hits pre-existing unrelated
  `services/shop_moderation_intent.py` syntax error (untouched by candidate).
- Known pre-existing baseline failures not caused by candidate (confirmed by
  base replay on samples): old test fakes call `generate(..., role=...)`
  missing `role` kwarg; catalog count pins (`762` vs `703`); old JS `var MODULES`
  pin; `test_budget_global_toggle` stub `_render_thread` signature;
  `test_mca06_sleep_h` random-provider test.
