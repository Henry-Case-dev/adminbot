# 2.58.393 integration — check artifacts

Raw stdout/exit logs produced on the release worktree in the isolated container
(no production, no SSH, no real secrets/LLM/Telegram/YouTube/network calls).
Environment: Python `/scratch/r05-venv312/bin/python`, `ADMINBOT_SKIP_DOTENV=1`.

## Raw logs (`logs/`)

- `pytest-audit390.txt`: audit/shop focused suite — 370 passed, 2 pre-existing baseline failures.
- `pytest-fc-basis.txt`: FOLLOWUP factcheck basis suite — 103 passed.
- `pytest-fc-voice-verb.txt`: `test_asap_fc_voice01_verbalizer.py` — 34 passed, 6 pre-existing baseline failures.
- `pytest-vmq.txt`: VMQ health/status/IBM/funnel focused suite — 139 passed.
- `pytest-p0-boot-media.txt`: P0 boot/media/goodmorning suite — 236 passed, 9 pre-existing goodmorning failures.
- `pytest-manifest-version-param.txt`: release manifest + version fixture/contract checks — 77 passed, 1 transient manifest failure; see `pytest-manifest-run{1,2,3}.txt` (20 passed each).
- `pytest-baseline-829a835a0.txt`: base `829a835a0` baseline subset — 15 failed, 39 passed (matches candidate failures; includes shop panel/universal + voice verb + 7 of 9 goodmorning failures).
- `pytest-baseline-goodmorning-shop-829a835a0.txt`: extra base confirmation of all 9 goodmorning failures + shop_universal_agency failure — 10 failed (clean base).
- `pytest-baseline-failures-829a835a0.txt`: combined clean-base reproduction of shop panel/universal + cache toggle (4) + voice verb (6): 11 failed, 39 passed.
- Additional integrator raw logs: `pytest-audit-focused-integrator.txt`, `pytest-factcheck-integrator.txt`, `pytest-vmq-focused-integrator.txt`, `pytest-p0-release-integrator.txt`, `pytest-p0-focused-integrator.txt`, `pytest-p0-focused-baseline-829a835a0.txt`.
- `node-contracts.txt` / `node-vmq-ui.txt` / `node-check*.txt`: 9 JS contract files rc=0 + syntax checks.
- `param-registry-check.txt`, `routes-contract-check.txt`, `version-contract.txt`: `CHECK OK` / `CHECK OK` / `VERSION_CONTRACT_OK` (2.58.393).
- `results/playwright-vmq-status-analytics-candidate.json` and `...-base-829a835a0.json`:
  `tests/ui_vmq_status_analytics_e2e.py` on candidate and clean base `829a835a0` —
  both 62/66 checks true, 0 console errors, same 4 failed checks
  (`diag_one_request_on_entry`, `analytics_shared_cache_no_second_request`,
  `mobile_tabs_44_390`, `mobile_tabs_44_320`), pre-existing baseline; summary in
  `results/playwright-vmq-status-analytics.txt`.

## Additional integrator commands and results

Commands executed on candidate (and identical failing node IDs reproduced on extracted
base `829a835a0` where shown):

```bash
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_audit_390_directive_topic_2026_12_25.py \
  tests/test_audit_385_p0_attribution_2026_12_23.py \
  tests/test_audit_385_continuations_2026_12_23.py \
  tests/test_managed_directives.py \
  tests/test_shop_task_plan_contract_2026_12_12.py \
  tests/test_shop_prepay_clarify_2026_12_04.py \
  tests/test_shop_panel.py
# 178 passed, 1 failed (baseline shop_panel active-personality; identical on base 829a835a0)

ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_asap8_v6_p1_d10_temporal.py \
  tests/test_asap_fc_voice01_verbalizer.py \
  tests/test_factcheck_post_release_w1.py \
  tests/test_p0_fc_release_contract.py \
  tests/test_p0_prompts_core.py
# 131 passed, 6 failed (baseline voice-verb composition; identical on base 829a835a0)

ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_vmq_s01_s02_provider_health.py tests/test_status_service.py \
  tests/test_vmq_q03_ibm_demand.py tests/test_vmq_q05_q06_ibm_pool.py \
  tests/test_vmq_s03_run_funnel.py
# 76 passed

ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_p0_admin_boot_resilience.py tests/test_p0_admin_boot_ui.py \
  tests/test_p0_admin_cache_toggle_save.py tests/test_release_manifest.py \
  tests/test_r04_04_qrng_matrix.py
# 66 passed, 4 failed (test_p0_admin_cache_toggle_save baseline; identical on base 829a835a0)

ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_webapp_round1011_ui.py tests/test_webapp_round1020_ui.py \
  tests/test_webapp_f9_round1025.py tests/test_round106_ia_smoke.py \
  tests/test_chat_keys.py tests/test_budget_global_toggle_round1024.py \
  tests/test_byok_image_key_round1024.py tests/test_embed_fallback_slots_routing.py \
  tests/test_llm_probe_routing.py tests/test_p0_model_config_runtime.py \
  tests/test_p0_model_ui.py tests/test_p0_secret_ux.py \
  tests/test_model_connections.py tests/test_model_routing_ui.py \
  tests/test_model_task_routing.py
# 297 passed, 18 failed (all 18 identical node IDs on base 829a835a0)
```

## Deterministic checks

- `checks/integrity.txt`: merge parents, clean merge-tree reproduction, changed files,
  protected-path/media/boot absence, no conflict markers, owner input doc sha.
- `checks/migration-compat.txt`: old 2.58.392-shaped `action_goal_continuations`
  upgraded by `_ensure_columns` -> `forum_topic_id` added, old row preserved (`NULL`),
  repeat ensure idempotent.
- `checks/changed-files.txt`: `git diff --name-status 829a835a0..HEAD` (excludes this
  release evidence directory; add current `evidence/release-2.58.393-2027-01-02/` files).
- `py_compile` changed Python (29 files), `node --check web/app.js` and VMQ JS test,
  `git diff --check`, conflict-marker scan: all OK.
