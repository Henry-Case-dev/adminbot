# MATRIX — сценарии и фактические проверки

| ID | Сценарий | Доказательство |
|---|---|---|
| M01 | Finite mute: выход/возврат, исходный end, истечение | `test_finite_mute_leave_return_restores_original_end` |
| M02 | Indefinite mute: выход/возврат, бессрочность | `test_indefinite_mute_leave_return_restores_indefinite` |
| M03 | Media restrict: выход/возврат, точные поля и срок | `test_media_restriction_leave_return_restores_and_respects_expiry` |
| M04 | Absence не отменяет durable term; accumulation сохраняет остаток | `test_with_durable_term_absence_never_supersedes_obligation` |
| M05 | Unban отсутствующей цели отменяет deferred ban (direct + natural intake) | `test_authorized_unban_cancels_deferred_obligation_while_absent`, `test_natural_unban_preview_for_absent_target_with_active_obligation` |
| M06 | Unmute/media_allow отсутствующей цели отменяют ограничение | `test_authorized_unmute_cancels_deferred_active_mute_while_absent`, `test_media_allow_of_absent_target_cancels_pending_restriction` |
| M07 | Голосование: возврат после выхода исключает бюллетень по frozen policy | `test_vote_return_after_join_matches_frozen_eligibility_policy` |
| M08 | Ручное снятие при присутствующем участнике не воскрешается reconcile | `test_manual_lift_while_present_is_not_resurrected_by_reconcile` |
| M09 | Long-finite: renewal skip при отсутствии, guard восстанавливает исходное окно | `test_long_finite_absence_renewal_skips_and_guard_restores_original_chain` |
| M10 | Periodic: occurrence guard восстанавливает внутри окна; authority окна | `test_periodic_occurrence_guard_restores_within_active_window` |
| M11 | Уход во время открытого голосования не аннулирует одобрение | `test_target_exit_during_open_vote_does_not_annul_approved_result` |
| M12 | Уход между оплатой и публикацией не отменяет заказ | `test_target_exit_between_payment_and_publication_does_not_cancel` |
| M13 | Kick отсутствующей цели не превращается в deferred ban | `test_one_shot_kick_of_absent_target_never_becomes_deferred_ban` |
| M14 | Повторные выходы/возвраты сохраняют исходный срок | `test_repeated_exit_return_keeps_original_term_each_time` |
| M15 | Restart во время активного guard; offline missed join | `test_restart_preserves_active_guard_and_restores_on_return`, `test_offline_missed_join_restores_mute_from_recorded_absence` |
| M16 | Временная потеря прав бота сохраняет guard | `test_temporary_bot_permission_loss_keeps_pending_guard` |
| M17 | Renamed user: trusted user_id | `test_join_handler_with_renamed_user_uses_trusted_user_id` |
| M18 | Legacy moderation_indefinite → join guard | `test_legacy_indefinite_directive_gets_join_guard_on_return` |
| M19 | Канонические факты deferred ban | `test_deferred_obligation_canonical_facts_are_truthful` |
| R01 | Существующие ban/mute/media/restore/admin-rights/durable hotfix контракты | moderation suite 684 passed; focused+hotfix 90 passed |
| R02 | Vote lifecycle/self-close/integrity/simulator | vote suite 340 passed |
| R03 | Managed directives/current_state/prompt/version/manifest | contracts 146 passed, current_state 33 passed |
| K01 | Known pre-existing UI failures verified on base `b7af15f4d` | `checks/pre_existing_live01_base.txt`, `checks/pre_existing_live220_base.txt` |


## Reviewer round 2 matrix

| ID | Сценарий | Доказательство |
|---|---|---|
| B1 | DB lock во время join: handler не блокирует loop, evidence в spool, после unlock бюллетень исключён | `test_join_evidence_spools_under_db_lock_and_excludes_return` |
| B2 | >200 активных директив не скрывают активный renewal | `test_active_renewal_lookup_survives_more_than_200_directives` |
| B3a | Periodic rights loss → retry → recovery/delivered | `test_periodic_bot_rights_loss_retries_and_recovers` |
| B3b | Long-finite renewal rights loss → retry → original window | `test_long_finite_renewal_rights_loss_retries_and_recovers` |
| B3c | Permanent protected target honest terminal failure (periodic/renewal) | `test_periodic_protected_target_is_permanent_honest_failure`, `test_renewal_protected_target_is_permanent_honest_failure` |
| B4 | Legacy renewal absent skip мигрирует guard и восстанавливает remaining window | `test_legacy_renewal_absent_skip_migrates_guard_and_restores` |
