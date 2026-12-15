# SYS-DREAM-BUDGETS-OFF-01 — identity

- Date (UTC): 2026-12-15
- Base: `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`
- Previous candidate: `126dddd5b2bade421e29818e5f78a1594034885c` (evidence `267cb490c7840fbb6074012ccad3244ae1c60506`)
- Follow-up product+tests candidate: `9c8c3b0cef549394ef7dd810a56a2fd282f51055`
- Branch: `fix/sys-dream-budget-2026-12-15`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/SYS-DREAM-BUDGETS-OFF-01`
- Scope: `services/dream_worker.py`, `services/dream_prompts.py`,
  `services/worker_budget.py`, `services/budget_gate.py` (read-only contract
  verification), `services/database.py`, `services/mca_gates.py`,
  `services/mca_dream_history.py`, `services/mca_dream_evidence.py`,
  `services/memory_diagnostics.py`, `services/memory_maintenance.py`,
  `services/lore_worker.py`, `services/nostalgia_worker.py`,
  `services/initiative_observer.py`, `web/api/routes.py`, `web/app.js`,
  `tests/js/asap8_v6_p1_d09_panels_test.js`,
  `tests/test_sys_dream_budgets_off_01.py`.
- No deploy, version bump, workflow DB mutation, AGENTS edit or owner setting
  change was performed.

## Production read-only facts (sanitized)

- Deployed host: VPS `192.255.209.205`, `/var/www/admin_bot`;
  service `admin_bot` active; `/healthz` version **2.58.350**;
  deployed HEAD `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`.
- Production files for the core dream/budget/memory path are byte-identical to
  base `03cfcb3cd` (sha256):
  - `services/dream_worker.py` `99b4fb2d93d63f9ffdae8e7b3bc8a51118d5290d160eebc3e35cf928410a5415`
  - `services/worker_budget.py` `70689b5782141bfcff01a6cefa30f272312ce4903fca079124218bf8952b0d4b`
  - `services/database.py` `e2b3c600d946265dafbb7ae868eeac98459b50928cb80bd64540b60d98a22ffa`
  - `services/mca_gates.py` `37f92f2e2a46254c431a20978e5bf3aea92a9db2015eec7428043743c187d3ad`
  - `services/mca_dream_history.py` `b33ffd40ed6da6561e5d064d699b17024318289040a010c5a319722764e46565`
  - `services/mca_dream_evidence.py` `0687f516d933e316b1e7cab814ba2670b6da52df9ef1edc76aef4e441d8f3202`
  - `services/memory_maintenance.py` `5efe558219b21ffa11967182dbe67cd0025f8e93780e2e230b8bc9ccbd1103fa`
  - `services/memory_diagnostics.py` `8136a2a2fb95fe886d33ce46120664369da9f394b43a8049c47a343754e852d3`
  - `services/lore_worker.py` `8d2a2ca02b1c7979e4c26ba5d4762f034c540d4849f02a1fab374c1af2ea0f30`
  - `services/nostalgia_worker.py` `25026a246125d3c1f8b43f000f75f57eccb0b06d6f77567a7ba1a2ddf0be2d19`
- Unrelated deployed files (`services/initiative_observer.py`,
  `web/api/routes.py`, `web/app.js`) differ from this base due other deployed
  commits; candidate changes there are small consistency/label updates and are
  not claimed as already deployed.
