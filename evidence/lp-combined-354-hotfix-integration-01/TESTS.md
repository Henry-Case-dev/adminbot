# TESTS — LP-COMBINED-354-HOTFIX-INTEGRATION-01 (2.58.354)

Product candidate (review-fix): `fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2`
(integration candidate до review-fix: `05ddaf5ea6d2eb276c28f85896b03751762a6e82`).
Python 3.12.16: `/scratch/oc-abvenv312/bin/python`, pytest 9.2.0; Node 22.24.
Логи — в `checks/`. Все прогоны выполнены на дереве product candidate
(до evidence-коммита; продуктовые файлы не менялись).

| Срез | Команда/объём | Результат | Лог |
|---|---|---|---|
| version/import/schema/factory smoke | `tests.version_contract` + импорт settings/database/shop_store/prompt_registry | **APP_VERSION 2.58.354, declared 2.58.354, VERSION_CONTRACT_OK; migration_max 65; incident_job_evidence 65; shop_schema 56; factory_set 1ade908a92cc; seal_integrity {}; IMPORT_OK** | `checks/version-import-cli-node-diff.txt` |
| restore CLI / node / diff | `scripts/restore_moderation_order.py --help`; `node --check web/app.js`; `git diff --check` | **CLI_HELP_EXIT:0; NODE_CHECK_OK; DIFF_CHECK_EXIT:0** | `checks/version-import-cli-node-diff.txt` |
| prompt audit/pin | `pytest -q tests/test_evol018_prompt_audit.py` | **12 passed**; 405 files / 96 candidates / 94 closed / 2 allowlist / 0 outside | `checks/prompt-audit.txt` |
| hotfix focused | `pytest -q tests/test_p0_moderation_durable_hotfix_01.py` | **31 passed** | `checks/hotfix-focused-31.txt` |
| hotfix targeted (17 файлов) | durable hotfix, self-close/outcome, result delivery, P0AB recovery, moderation production fix/unban/media scope/durable slice, adaptive lifecycle, vote simulation, moderation intent, lifecycle/effects, managed directives | **497 passed** | `checks/hotfix-targeted.txt` |
| vote integrity/selfclose/T01 | `test_p0_vote_integrity_audit_01.py`, `test_p0_vote_selfclose_outcome_fix_01.py`, `test_shop_vote_active_deadline_t01_fix_01.py` | **35 passed** | `checks/vote-t01.txt` |
| memory cap + LP combined integration/residual | `tests/test_p0_experience_archive_cap_off.py`, `tests/test_lp_combined_integration_01.py`, `tests/test_lp_residual_limits_cycle_01.py` | **23 passed** | `checks/memory-lp.txt` |
| vote broad | lifecycle/adaptive/store/write-contention/pin-gate/effects/result-delivery/periodic/policy/timers/native-notification/single-rule/handlers, P0AB recovery/reconcile, vote simulation | **290 passed** | `checks/vote-broad.txt` |
| P0D focused clean | P0D duplication, all direct_chat*, RLR (кроме 3 известных base-failing файлов), smart_cache/phrases | **645 passed** | `checks/p0d-focused.txt` |
| F01 prompt/checkup clean | prompt library/inheritance, PVR, conflict no-write, migrations, readback, versioning, baseline, truth, checkup handlers/prompts/service | **328 passed** | `checks/f01-prompt.txt` |
| combined LP slices | universal agency/followup/media-events/params/integration/scope/self-code, checkup tools continuation, dream budgets off, model latency, vision sweep timeout, watchdog reconcile, backup single-copy, sqlite write gate/stress | **295 passed** | `checks/combined-slices.txt` |
| F8 registry | `pytest -q tests/test_round1025_f8_registry.py` + meta-provenance | **20 passed, 9 failed** (те же pre-existing расхождения каталога, что в 2.58.353; входные артефакты merge не менял); **meta-provenance 1 passed** | `checks/f8-registry.txt` |
| compileall | `python -m compileall -q services handlers config web tools scripts tests` | **exit 0** | `checks/compileall.txt` |

## Review-fix прогоны (product fc7e8a0dc)

| Срез | Команда/объём | Результат | Лог |
|---|---|---|---|
| review-fix hotfix focused | `pytest -q tests/test_p0_moderation_durable_hotfix_01.py` (включая новый regression test off-loop deferred delivery) | **32 passed** | `checks/review-fixes-focused.txt` |
| review-fix affected vote/lifecycle | adaptive lifecycle, self-close/outcome, result delivery, vote integrity, lifecycle, effects, write contention, store | **160 passed** | `checks/review-fixes-affected.txt` |
| review-fix version/import/schema/factory + CLI/node/diff | `tests.version_contract`, imports, `restore_moderation_order.py --help`, `node --check web/app.js`, `git diff --check` | **APP_VERSION 2.58.354 / v65 / shop56 / factory 1ade908a92cc / seal {} / OK; CLI_HELP_OK; NODE_CHECK_OK; DIFF_CHECK_EXIT:0** | `checks/version-import-cli-node-diff.txt` |
| review-fix prompt audit | `pytest -q tests/test_evol018_prompt_audit.py` | **12 passed**; 405/96/94/2/0 | `checks/prompt-audit.txt` |
| review-fix compileall | `python -m compileall -q services handlers config web tools scripts tests` | **exit 0** | `checks/compileall.txt` |

Предыдущие широкие логи (`hotfix-targeted.txt` 497 passed, `vote-*`,
`p0d-focused*`, `f01-prompt*`, `combined-slices.txt`, `memory-lp.txt`,
`f8-registry.txt`) относятся к integration candidate `05ddaf5ea` и
сохранены; регрессионный фикс меняет только offload `_complete_delivery`
в deferred-пути и rollback-документацию, затронутые контракты перепроверены
на `fc7e8a0dc` выше. Регрессионный тест подтверждён как падающий до
исправления (событие `deferred _complete_delivery ran on the event-loop
thread`).


## Честные base-identical / raw наблюдения

- Известные pre-existing падения из
  `evidence/lp-combined-integration-01/BASE-FAILURES.md` (не относятся к
  merged контрактам): 3 RLR
  (`test_rlr_acceptance_rows::test_r0815_provider_fallback_same_stage_protected_blocks`,
  `test_rlr_dcs_postprocess::test_table_and_list_delivered_without_new_generation[...]`,
  `test_rlr_negative_matrix::test_search_unavailable_honest_evidence_and_no_sentence_dropped`),
  1 `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`,
  3 `test_checkup_contract::TestB1PromptTelemetry::*` (fake LLM
  `generate(role=...)`) и 9 `test_round1025_f8_registry.py`.
- Raw combined-прогоны с этими файлами сохранены без сокрытия:
  `checks/p0d-focused-with-base-known.txt` (699 passed, 4 failed: 3 RLR +
  timing/order-sensitive `test_direct_chat_concurrency` при совместном
  импорте RLR-файлов; отдельно файл 7 passed и clean P0D 645 passed) и
  `checks/f01-prompt-with-base-known.txt` (380 passed, 4 failed = 1 prompt
  field audit + 3 checkup contract). Clean-срезы выше исключают только эти
  известные файлы/случаи; проверки не ослаблялись.
- `test_prompt_field_audit`/`test_checkup_contract` и RLR-падения также
  воспроизведены на неизменённых базовых/previous evidence линии
  (`evidence/lp-combined-integration-01/BASE-FAILURES.md`).
