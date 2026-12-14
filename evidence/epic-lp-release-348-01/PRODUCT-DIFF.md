# Product diff mapping — `aa245e0ca` (deployed 2.58.347) → `0e2edcdda` (2.58.348)

The merged candidate contains only the four approved slices, the already
accepted master docs/CI/cleanup delta, the release bump, and merged evidence.
No unrelated product changes.

## Product files by slice (vs merged product)

### Pricing r6 (`b3d9cfe13`)
- `handlers/shop_panel.py` (also contains arch extraction)
- `services/shop_moderation_intake.py`
- `tests/test_moderation_target_edit_stage_panel.py`
- `tests/test_shop_moderation_intake.py`

### Event context (`41b98a132`)
- `handlers/direct_chat.py`
- `services/database.py`
- `services/managed_directives.py` (also contains limits indefinite change)
- `services/shop_store.py`
- `tests/test_shop_agentic_execution.py`
- `tests/test_shop_claims_conflict.py`
- `tests/test_shop_durable.py`
- `tests/test_shop_task_event_context_01.py` (new, 12 tests)
- `tests/test_shop_window_lifecycle_02.py`

### Limits removal (`025dbe38c` / product `1cd61431`)
- `services/chat_prompts.py`
- `services/direct_chat_service.py`
- `services/direct_execution.py`
- `services/direct_l1.py`
- `services/free_tasks.py`
- `services/managed_directives.py`
- `services/param_catalog.py`
- `services/shop_task_plan.py`
- `tests/js/asap7_f2_direct_ui_test.js`
- `tests/test_bgs05_budgets.py`
- `tests/test_free_task_cancel_interval.py`
- `tests/test_history_segments.py`
- `tests/test_lvs_l1_discovery_partial.py`
- `tests/test_p0_l1_model_switch.py`
- `tests/test_selfdiag_corrective_research.py`
- `tests/test_shop_task_plan_contract_2026_12_12.py`
- `tests/test_unified_reply_ur_b_search_first.py`
- `web/app.js` (admin L1 copy; later master shop UI/Escape changes preserved)

### Arch extraction (`4980d28f9`)
- `handlers/shop_panel.py` (remove duplicate definitions, import aliases)
- `services/shop_panel.py` (moved pure predicates + exports)

### Release bump (`0e2edcdda`)
- `config/settings.py` (`APP_VERSION = "2.58.348"` + release note)
- `plans/docs/param-registry-round1025.meta.md` (`APP_VERSION` pin)
- `README.md` (current version → 2.58.348; CI note corrected)
- `CHANGELOG.md` (concise 2.58.348 entry)

### Master delta inherited from `aa245e0ca` (already accepted)
Docs/CI/repo hygiene only, no runtime product behavior:
- `.gitattributes`, `.github/workflows/ci.yml`, `.gitignore`, `SECURITY.md`,
  `docs/README.md`, docs runbook/retention references, `CHANGELOG.md`,
  `README.md`;
- moved legacy root probe/audit files to `plans/archive/legacy-root-scripts/`
  or `tools/` (`check_remote_bot.py`, `debug_remote.py`,
  `probes_full/analyze_l2_meta.py`, `probes_full/harness_probe_full.py`);
- path-only updates in tests/tools (`tests/js/round1021_ui_audit_test.js`,
  `tests/test_initiative_coordination.py`, `tests/test_speech_p0_*.py`,
  `tools/ui_audit_round1021.py`);
- `plans/` recovery/owner-input/evidence moves.

### Merged evidence (not runtime product)
Branch evidence directories:
- `evidence/moderation-pricing-r6-2026-12-14/`
- `evidence/shop-task-event-context-01/`
- `evidence/limits-removal-74fc/`
- `evidence/limits-removal-74fc-review/`
- `evidence/limits-removal-74fc-executor/`
Plus this assembly evidence `evidence/epic-lp-release-348-01/`.

## Safety checks

- Product/source diff (`git diff aa245e0ca HEAD -- . ':!evidence'`): only
  expected docs/CI/cleanup/master + four slices + release bump; source-only
  `git diff --check` exit 0.
- No `.db`, SQLite, `.env`, key or certificate files added (`logs/secret-artifact-scan.log`).
- High-risk added-line secret scan (diff excluding evidence): 0 matches.
- Own evidence logs scan: 0 matches (`logs/own-evidence-scan.log`).
- Large binaries in diff are the prior approved evidence screenshots/PNGs and
  moved audit PNG fixtures from master; no new runtime assets.
