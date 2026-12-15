# Tests and commands — candidate `8046e01ad` (2.58.350)

All Python runs: `/scratch/venvs/adminbot-sp/bin/python` (3.12.16),
`-q -p no:cacheprovider -p no:randomly`, from the release worktree root.
Tracked non-ignored logs are in `checks/*.txt` (directory `checks/` is not
gitignored). Base-identical comparison was read-only in
`/scratch/worktrees/b09e23f3a1543f6e/MASTER-DOCS-INTEGRATION-20261214`
(`8f7427c38`, deployed 2.58.349 lineage).

Code candidate `8046e01ad2fad570649790e4c6afbca259930318` includes runtime
product commit `dd6005197946b50ac4459ca6868b05b22f11558c` and test/docs
prompt-audit pin fix `8046e01ad`.

## Identity, static, import, prompt seals

- `tests/version_contract.assert_version_contract()` + identity probe
  (`APP_VERSION`, meta, fingerprint, migration head, shop schema, index
  substitution) → **OK**: `2.58.350`, `FACTORY_SET_SHA256_12 487057e586e7`,
  migration head `64` (`64` steps), `SHOP_SCHEMA_VERSION 55`
  (`checks/identity-version-schema.txt`).
- `python -m compileall -q config handlers services web tools tests bot.py manage.py`
  → exit 0, empty output (`checks/compileall.txt`).
- Import smoke 14 affected modules (without `bot.py`, which is covered by
  compileall) → `IMPORT_SMOKE_OK 14` (`checks/import-smoke.txt`).
- Prompt seals:
  `pytest tests/test_evol018_prompt_audit.py tests/test_moderation_interaction_live_230.py::test_referenced_prompt_keys_resolve`
  → **13 passed** (`checks/prompt-seals.txt`). Includes grep audit counts:
  392 files / 95 candidates / 93 closed / 2 allowlist / 0 outside; pin updated
  for new `services/shop_commercial_display.py` with no prompt constants.
- `pytest tests/test_soul1_registry_completeness.py` → **11 passed, 1 failed**
  (`test_registry_consumer_pointers_point_at_real_lines`); base `8f7427c38`
  same **11 passed, 1 failed** (`checks/soul1-registry-completeness.txt`,
  `checks/base-soul1-registry-completeness.txt`).
- `git diff --check 8f7427c38 -- . ':!evidence/**'` → exit 0
  (`checks/diff-check.txt`); changed Python AST duplicate symbols = none,
  conflict markers = 0, `node --check web/app.js` OK
  (`checks/merged-symbols.txt`).

## New regression suites

- `pytest tests/test_shop_natural_personality_group_2026_12_15.py`
  → **14 passed** (`checks/new-personality-group.txt`).
- `pytest tests/test_shop_price_display_349_01.py` → **7 passed**
  (`checks/new-price-display.txt`).
- `pytest tests/test_shop_web.py::test_admin_image_chat_scope_save_contract_and_reload tests/test_shop_web.py::test_admin_image_pack_fields_and_canonical_price`
  → **2 passed** (`checks/admin-chat-save.txt`).
- `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`
  (`checks/js-shop-chat-config.txt`).
- `for f in tests/js/shop_*.js tests/js/moderation_preview_selector_test.js tests/js/moderation_timers_preview_race_test.js; do node "$f"; done`
  → 8 files OK (`checks/js-shop-tests.txt`).

## Combined targeted seams

Command:

```
pytest tests/test_moderation_media_scope_01.py \
  tests/test_moderation_media_allow_filter_01.py \
  tests/test_moderation_media_condition_01.py \
  tests/test_moderation_admin_rights_01.py \
  tests/test_moderation_open_checkout_context_01.py \
  tests/test_moderation_numeric_target_plain_2026_12_14.py \
  tests/test_shop_avatar_tier_confirm_01.py \
  tests/test_shop_panel.py \
  tests/test_disk_retention_deploy_backups.py \
  tests/test_memory_backup.py \
  tests/test_shop_natural_personality_group_2026_12_15.py \
  tests/test_shop_price_display_349_01.py \
  tests/test_shop_web.py \
  tests/test_shop_moderation_intake.py \
  tests/test_shop_moderation_intent.py \
  tests/test_shop_pending_input_plain_2026_12_12.py \
  tests/test_shop_interface_lifecycle_rev14.py \
  tests/test_shop_interface_lifecycle_rev20.py \
  tests/test_owner_free_stale_offer_01.py \
  tests/test_shop_owner_free_privilege_01.py \
  tests/test_shop_natural_purchase.py \
  tests/test_shop_avatar_effect.py \
  tests/test_shop_visual_now.py \
  tests/test_shop_live_tier_rev31.py \
  tests/test_shop_admin_free_status_rev50.py \
  tests/test_moderation_pricing_arch_01.py \
  tests/test_moderation_342_regressions.py \
  tests/test_shop_task_event_context_01.py \
  tests/test_commercial_confirm_law13_01.py \
  tests/test_shop_ux_overhaul_01.py
```

→ **889 passed, 1 failed** (`checks/targeted-combined.txt`). Only failure:
`tests/test_memory_backup.py::TestBackupAndExport::test_subprocess_missing_sqlite_quiet_warning`
(env: `/usr/bin/sqlite3` is installed so fallback warning is absent); same
test fails identically on base `8f7427c38`
(`checks/base-memory-backup-env.txt`).

## Direct chat and avatar/web seams

- `pytest tests/test_direct_chat*.py` → **416 passed**
  (`checks/direct-chat-suite.txt`).
- `pytest tests/test_avatar*.py tests/test_avatars*.py tests/test_image_generation*.py tests/test_shop_task_event_context_01.py tests/test_webapp_api.py tests/test_webapp_js_unit.py tests/test_webapp_avatars_ui.py tests/test_webapp_tma_fixes_ui.py tests/test_webapp_parity_smoke.py tests/test_web_handlers.py tests/test_web_prompts.py`
  → **411 passed, 15 failed** (`checks/avatar-generation-web.txt`). The same
  15 node IDs fail on base `8f7427c38` (`checks/base-avatar-generation-web-failures.txt`,
  **43 passed, 15 failed**): 1 docs Brotli test, 13 legacy JS-unit tests,
  1 catalog parity pin (`test_catalog_total_392`).
- `pytest tests/test_disk_retention_round1024.py tests/test_disk_retention_server_t4506.py tests/test_disk_retention_deploy_backups.py tests/test_memory_backup.py`
  → **115 passed, 1 failed** (same sqlite3 env test; base-identical)
  (`checks/disk-retention-extra.txt`).

## Broad shop / moderation / commercial / owner-free

Command:

```
pytest tests/test_shop*.py tests/test_moderation*.py tests/test_commercial*.py tests/test_owner_free*.py
```

→ **2671 passed, 5 failed** (`checks/shop-moderation-commerce-broad.txt`).
All 5 failures are identical to base `8f7427c38`
(`checks/base-moderation-5-failures.txt`, 5 failed):

- `tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`
- `tests/test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`
- `tests/test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`
- `tests/test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`
- `tests/test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`

## Version / registry / callers

- `pytest tests/test_release_manifest.py tests/test_round1025_f8_registry.py tests/test_q07_field_stats.py tests/test_hotfix_round1025_cachebust.py tests/test_webapp_hotfix6_round1025.py`
  → **85 passed, 9 failed** (`checks/version-registry-callers.txt`). Same 9
  node IDs fail on base `8f7427c38` (`checks/base-version-registry-callers.txt`,
  **85 passed, 9 failed**): frozen registry invariants/rows/screen-map/
  generator idempotency drift.
- `python tools/gen_param_registry_round1025.py --check` → exit 1 with the
  same 3 discrepancies as base (`checks/gen-param-registry-check.txt`,
  `checks/base-gen-param-registry-check.txt`).

## Candidate-only failures

**None.** Every failing node in candidate runs reproduces identically on base
`8f7427c38` (or is the installed-`sqlite3` environment test verified on base).
No tests were weakened or deleted; new regressions cover combined group
personality continuation and price/tariff display contract.
