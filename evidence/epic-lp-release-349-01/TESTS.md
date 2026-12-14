# Tests and commands — candidate `a25d9d65b` (2.58.349)

Все Python-прогоны: `/scratch/venvs/adminbot-sp/bin/python` (3.12.16),
`-q -p no:cacheprovider -p no:randomly`, из корня release worktree.
Сырые логи — в `logs/`. Base-identical сравнение — read-only в
`RELEASE-2.58.348-20261214` (`1fa059a40`).

## Identity, static, import, prompt seals

- `tests/version_contract.assert_version_contract()` → OK;
  `APP_VERSION 2.58.349`; `FACTORY_SET_SHA256_12 487057e586e7` совпадает с
  `factory_set_fingerprint()`; `migration_head 64`; `SHOP_SCHEMA_VERSION 55`
  (`logs/identity-version-schema.log`).
- `python -m compileall -q config handlers services web tools tests bot.py manage.py`
  → exit 0 (`logs/compileall.log`).
- Import smoke 13 затронутых модулей (без импорта `bot.py`, требующего токен;
  `bot.py` покрыт compileall) → `IMPORT_SMOKE_OK`
  (`logs/import-smoke.log`).
- Prompt seals: `tests/test_evol018_prompt_audit.py
  tests/test_moderation_interaction_live_230.py::test_referenced_prompt_keys_resolve`
  → **13 passed** (`logs/prompt-seals.log`).
- `tests/test_soul1_registry_completeness.py` → **11 passed, 1 failed**
  (`test_registry_consumer_pointers_point_at_real_lines`, `lore_worker.py:709`);
  на base `1fa059a40` тот же **1 failed, 11 passed**
  (`logs/soul1-registry-completeness.log`,
  `logs/base-soul1-registry-completeness.log`).

## Targeted combined batch (affected contracts)

Команда:
`tests/test_moderation_media_scope_01.py tests/test_moderation_media_allow_filter_01.py tests/test_moderation_media_condition_01.py tests/test_moderation_admin_rights_01.py tests/test_moderation_open_checkout_context_01.py tests/test_moderation_numeric_target_plain_2026_12_14.py tests/test_shop_avatar_tier_confirm_01.py tests/test_shop_panel.py tests/test_disk_retention_deploy_backups.py tests/test_memory_backup.py`

→ **293 passed, 1 failed** (`logs/targeted-combined.log`). Единственное
падение — `tests/test_memory_backup.py::TestBackupAndExport::test_subprocess_missing_sqlite_quiet_warning`:
в контейнере установлен `/usr/bin/sqlite3` 3.40.1, поэтому fallback-предупреждение
не возникает; на base `1fa059a40` тест падает так же
(`logs/base-memory-backup-env.log`).

## Broader moderation seal

`tests/test_moderation_*.py tests/test_shop_moderation_intent.py tests/test_shop_moderation_intake.py`
→ **640 passed, 5 failed** (`logs/moderation-broad.log`). Все 5 node ID
совпадают 1:1 с base `1fa059a40` (`logs/base-moderation-5-failures.log`):

- `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`
- `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`
- `test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`
- `test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`
- `test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`

## Broader shop/media acceptance seam

Команда из media-scope evidence: панель, lifecycle, UI backend/rebuild,
visual-now, vote lifecycle/effects/result/periodic/adaptive/store, natural
purchase, virtual e2e, UX overhaul/corrective, owner-free, dynamic panel,
shop_web/web, availability/policy/timers, moderation interaction rev191,
tier-wait consent, shop core/enablement/durable, final accept fix 255a,
virtual semantic harness/live.

→ **733 passed, 1 skipped** за 100.45s (`logs/shop-media-suites.log`).

## Disk retention extra

`tests/test_disk_retention_round1024.py tests/test_disk_retention_server_t4506.py`
→ **77 passed** (`logs/disk-retention-extra.log`).

## Version / registry / callers

`tests/test_release_manifest.py tests/test_round1025_f8_registry.py
tests/test_q07_field_stats.py tests/test_hotfix_round1025_cachebust.py
tests/test_webapp_hotfix6_round1025.py`
→ **85 passed, 9 failed** (`logs/version-registry-callers.log`). Те же 9 node
ID падают на base `1fa059a40` (`logs/base-version-registry-callers.log`):
`test_round1025_f8_registry.py::TestFrozenInvariants::{test_param_catalog_identity_contract,test_routes_contract_intact,test_counts_frozen,test_registry_keys_match_catalog_baseline}`,
`TestRegistry::{test_rows_complete_no_empty,test_delta_explicit}`,
`TestScreenMap::test_all_params_have_a_place`,
`TestGeneratorIdempotency::{test_check_passes_on_committed,test_check_subprocess_exit_zero}`.

`python tools/gen_param_registry_round1025.py --check` → exit 1 с тем же
списком расхождений TSV/screen-map, что и на base
(`logs/gen-param-registry-check.log`,
`logs/base-gen-param-registry-check.log`); версия в meta при этом
согласована (`test_meta_provenance` прошёл, `APP_VERSION in meta`).

## New failures

Candidate-only падений нет. Все перечисленные падения воспроизведены на
base `1fa059a40` либо зависят от наличия `sqlite3` в контейнере (тот же
результат на base). Полный репозиторный suite не запускался; проверены
затронутые контракты и их broader moderation/shop/retention seams.
