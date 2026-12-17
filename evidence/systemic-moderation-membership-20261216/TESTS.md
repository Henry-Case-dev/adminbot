# TESTS — команды и результаты

Все команды выполнялись из worktree
`/scratch/worktrees/b09e23f3a1543f6e/SYSTEMIC-MODERATION-AUDIT-01` с
`/home/node/.venvs/adminbot/bin/pytest`.

| Лог | Команда/набор | Результат |
|---|---|---|
| `checks/focused_systemic.txt` | `tests/test_systemic_moderation_membership_01.py` | 26 passed |
| `checks/focused_with_hotfix.txt` | focused + `test_p0_moderation_durable_hotfix_01.py` + `test_p0ab_durable_moderation_recovery.py` | 94 passed |
| `checks/moderation_suite.txt` | 22 файла moderation/hotfix/media/admin/unban/intake/intent | 692 passed |
| `checks/vote_suite.txt` | 21 файл lifecycle/effects/policy/periodic/integrity/simulation/handlers | 340 passed |
| `checks/contracts_suite.txt` | managed_directives×2, policy_default_deny, interval_term, current_state, prompt_audit, release_manifest | 146 passed |
| `checks/current_state.txt` | `test_current_state_awareness_01.py` | 33 passed |
| `checks/handlers.txt` | `test_shop_votes_handlers.py` | 9 passed |
| `checks/live01_scope.txt` | `test_moderation_interaction_live_01.py` без известного unrelated UI-теста | 22 passed, 1 deselected |
| `checks/static_contracts.txt` | py_compile изменённых модулей, `version_contract.py`, schema/version constants | COMPILE_OK, VERSION_CONTRACT_OK, user_version 65, shop 56/55, APP_VERSION 2.58.354 |
| `checks/pre_existing_live01_base.txt` | base `b7af15f4d`: `test_bot_mention_with_reply_target_uses_named_participant` | 1 failed (pre-existing) |
| `checks/pre_existing_live220_base.txt` | base `b7af15f4d`: `test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer` | 1 failed (pre-existing) |

Не запускались production/live Telegram/Stars, deploy и workflow DB:
задача product/evidence-only в изолированном worktree.


Reviewer follow-up focused checks included in the above counts:
`test_join_evidence_spools_under_db_lock_and_excludes_return`,
`test_active_renewal_lookup_survives_more_than_200_directives`,
`test_long_finite_renewal_rights_loss_retries_and_recovers`,
`test_legacy_renewal_absent_skip_migrates_guard_and_restores`,
`test_periodic_bot_rights_loss_retries_and_recovers`,
`test_periodic_protected_target_is_permanent_honest_failure`,
`test_renewal_protected_target_is_permanent_honest_failure`.
