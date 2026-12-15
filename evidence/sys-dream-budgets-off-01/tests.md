# Tests and checks (candidate `9c8c3b0cef549394ef7dd810a56a2fd282f51055`)

Environment: `/scratch/oc-abvenv312/bin/python` (Python 3.12.16),
Node for JS harness, Chromium headless for rendered label probe.

## New deterministic tests (`tests/test_sys_dream_budgets_off_01.py`)

Result: **32 passed**.

Covers (original 18 + follow-up 14):
- follow-up: parse_bridge_answer 12 paradigms; parse_distill_answer 6 beliefs;
  deep budgets OFF writes all 12 paradigms; budgets ON max_paradigms=2 still
  caps to 2; 30-fact cluster source_ids/evidence [1,30] preserved; budgets OFF
  writes 4 beliefs beyond cap 2; deep packet 60 fact source_ids not sliced at
  50; CLI consolidate per-chat OFF ignores top_k/max_paradigms while ON applies
  both; ordinary dream multi-chat global ON + chat OFF not dropped by
  max_chats=1; deep auto cap only for ON chats; manual cascade cap only for ON
  chats; legacy self-facts fallback raw db and statuses path read
  confirmed+tentative;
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

- Follow-up focused+broad suite (`test_sys_dream_budgets_off_01.py`,
  `test_dream_prompts.py`, `test_deep_sleep.py`,
  `test_dream_persona_traits.py`, `test_feature_gates.py`,
  `test_memory_consolidation_round1021.py`,
  `test_evol009_memory_diagnostics.py`, `test_bot_persona.py`,
  `test_mca06_sleep_bc/de/fg/i`, `test_mca17_sleep_memory_workers_round1050.py`,
  `test_virtual_telegram_sim_populated.py`): **349 passed**.
- Populated simulator test `tests/test_virtual_telegram_sim_populated.py`:
  **1 passed** (included above).
- JS UI label checks: `node tests/js/asap8_v6_p1_d09_panels_test.js` →
  `P1-D09-PANELS-UNIT-OK` (now also asserts `gate_disabled` label);
  `node tests/js/round1047_mca17c_ui_test.js` → `MCA17C-UI-OK`.
- `py_compile`/`compileall` for changed Python files: **OK**
  (`PY_COMPILE_OK`, `COMPILEALL_CHANGED_OK`).
  Whole-tree `compileall services` hits pre-existing unrelated
  `services/shop_moderation_intent.py` syntax error (untouched by candidate).
- Local rendered check (Chromium headless, Playwright; harness serves candidate
  `web/app.js`, captures real methods, renders labels in DOM): no page errors;
  `web/app.js` `dreamStatusLabel('gate_disabled')` rendered as
  `сон выключен для этого чата`; `budget_skip` still
  `пропущено: дневной лимит`; screenshot
  `evidence/sys-dream-budgets-off-01/ui-gate-disabled.png`.
  Independent non-author visual review still required after handoff.
- Known pre-existing baseline failures not caused by candidate (confirmed by
  base replay on samples): old test fakes call `generate(..., role=...)`
  missing `role` kwarg; catalog count pins (`762` vs `703`); old JS `var MODULES`
  pin; `test_budget_global_toggle` stub `_render_thread` signature;
  `test_mca06_sleep_h` random-provider test / `test_memory_maintenance`
  fake LLM role.
- Earlier candidate check retained for history: focused 311 passed + 6 known
  pre-existing fake-LLM failures; broad 257 passed.
