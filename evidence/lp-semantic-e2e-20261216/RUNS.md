# RUNS — виртуальные прогоны (viewer transcripts)

Каталог: `viewer-runs/<run_id>/` (summary.json, events.jsonl, timeline.md, transcript.md при наличии). Все прогоны также скопированы в локальный viewer root `/scratch/evidence/virtual-telegram-sim/`.

**Примечание о классификации:** вердикты ниже — это вердикты checks конкретного evidence-скрипта. `run_media_events_viewer.py` — component-level (не полный natural `/shop` путь с фото), а personality-прогоны используют in-memory test doubles (`MemoryOverrides`, `_FakeDB`/`_FakePool`); границы раскрыты в `MATRIX.md`, `RESULTS.md`, `GAPS.md`.

Всего каталогов прогонов: **87**; по вердиктам: FAIL=33, PASS=54

| run_id | scenario | verdict | checks | failed_checks |
|---|---|---|---|---|
| `vtsim-20261216T184605Z-lp-personality-group-viewer-57144e` | lp-personality-group-viewer | PASS | 27 |  |
| `vtsim-20261216T184645Z-lp-checkout-expiry_abandon_restart-851f4a` | lp-checkout-expiry_abandon_restart | PASS | 16 |  |
| `vtsim-20261216T184700Z-lp-checkout-answer_before_expiry_restart-a76862` | lp-checkout-answer_before_expiry_restart | FAIL | 6 | answer_before_expiry_restart:description_continues_after_restart, answer_before_expiry_restart:description_saved, answer_before_expiry_restart:content_confirm_card_rendered |
| `vtsim-20261216T184704Z-lp-checkout-parallel_and_unusable-0a7d32` | lp-checkout-parallel_and_unusable | PASS | 14 |  |
| `vtsim-20261216T184719Z-lp-checkout-cancel_during_model_call-1cfa85` | lp-checkout-cancel_during_model_call | PASS | 6 |  |
| `vtsim-20261216T185105Z-lp-checkout-answer_before_expiry_restart-07d4db` | lp-checkout-answer_before_expiry_restart | PASS | 6 |  |
| `vtsim-20261216T185131Z-lp-media-events-photo-repeat-489cd4` | lp-media-events-photo-repeat | FAIL | 6 | actual_photo_bytes_sent_in_reply_to_event_after_restart, no_duplicate_effect_after_second_run_and_replay |
| `vtsim-20261216T185254Z-lp-media-events-photo-repeat-42507f` | lp-media-events-photo-repeat | PASS | 6 |  |
| `vtsim-20261216T190659Z-extra-avatar_purchase_restore-0215ce` | extra-avatar_purchase_restore | FAIL | 12 | avatar_purchase_restore:natural_request_opens_image_wait, avatar_purchase_restore:prompt_asks_for_image_human, avatar_purchase_restore:valid_photo_reaches_preview, avatar_purchase_restore:preview_show |
| `vtsim-20261216T190734Z-extra-avatar_purchase_restore-639069` | extra-avatar_purchase_restore | FAIL | 19 | avatar_purchase_restore:preview_price_matches, avatar_purchase_restore:avatar_order_delivered, avatar_purchase_restore:profile_applied_source_bytes, avatar_purchase_restore:profile_changed_from_baseli |
| `vtsim-20261216T190941Z-extra-avatar_purchase_restore-91b1da` | extra-avatar_purchase_restore | FAIL | 20 | avatar_purchase_restore:avatar_order_delivered, avatar_purchase_restore:profile_applied_source_bytes, avatar_purchase_restore:profile_changed_from_baseline, avatar_purchase_restore:avatar_session_appl |
| `vtsim-20261216T190950Z-extra-personality_vote_writer-445f55` | extra-personality_vote_writer | FAIL | 8 | personality_vote_writer:natural_description_reaches_content_confirm, personality_vote_writer:description_saved, personality_vote_writer:no_writer_during_checkout_answer, personality_vote_writer:conten |
| `vtsim-20261216T190951Z-extra-image_credits_artifact-5262c1` | extra-image_credits_artifact | FAIL | 7 | image_credits_artifact:pack_order_delivered |
| `vtsim-20261216T192035Z-extra-personality_vote_writer-0bf26d` | extra-personality_vote_writer | FAIL | 8 | personality_vote_writer:description_saved, personality_vote_writer:owner_free_order_created |
| `vtsim-20261216T192158Z-extra-personality_vote_writer-bb2c47` | extra-personality_vote_writer | FAIL | 8 | personality_vote_writer:owner_free_order_created |
| `vtsim-20261216T192205Z-extra-avatar_purchase_restore-81e8be` | extra-avatar_purchase_restore | FAIL | 20 | avatar_purchase_restore:avatar_order_delivered, avatar_purchase_restore:profile_applied_source_bytes, avatar_purchase_restore:profile_changed_from_baseline, avatar_purchase_restore:avatar_session_appl |
| `vtsim-20261216T192355Z-extra-personality_vote_writer-13691e` | extra-personality_vote_writer | FAIL | 18 | personality_vote_writer:poll_question_contains_proposal, personality_vote_writer:vote_expired_after_term, personality_vote_writer:baseline_persona_restored_after_expiry |
| `vtsim-20261216T192406Z-extra-avatar_purchase_restore-dba4b4` | extra-avatar_purchase_restore | PASS | 20 |  |
| `vtsim-20261216T192507Z-extra-personality_vote_writer-d2ca40` | extra-personality_vote_writer | PASS | 18 |  |
| `vtsim-20261216T192528Z-extra-image_credits_artifact-3dd4e6` | extra-image_credits_artifact | FAIL | 21 | image_credits_artifact:pack_order_delivered, image_credits_artifact:turn1_image_tool_called, image_credits_artifact:turn1_provider_sim_called_once, image_credits_artifact:turn1_one_photo_delivered, im |
| `vtsim-20261216T192548Z-extra-auction_outbid_refund_cancel-649420` | extra-auction_outbid_refund_cancel | FAIL | 10 | auction_outbid_refund_cancel:outbid_natural_purchase_ok, auction_outbid_refund_cancel:outbid_preview_shows_replacement_price_20, auction_outbid_refund_cancel:outbid_invoice_amount_20, auction_outbid_r |
| `vtsim-20261216T192554Z-extra-commercial_pricing-ba3e1d` | extra-commercial_pricing | FAIL | 13 | commercial_pricing:avatar_inherits_global_price_80, commercial_pricing:chat_override_personality_price_55, commercial_pricing:member_preview_paid_cta |
| `vtsim-20261216T192600Z-extra-moderation_deferred_join-1d734d` | extra-moderation_deferred_join | FAIL | 7 | moderation_deferred_join:natural_request_builds_moderation_preview, moderation_deferred_join:preview_targets_alex_petrov, moderation_deferred_join:preview_term_20_minutes, moderation_deferred_join:pre |
| `vtsim-20261216T193018Z-extra-image_credits_artifact-4ffaab` | extra-image_credits_artifact | FAIL | 21 | image_credits_artifact:turn1_image_tool_called, image_credits_artifact:turn1_provider_sim_called_once, image_credits_artifact:turn1_one_photo_delivered, image_credits_artifact:turn1_paid_credit_consum |
| `vtsim-20261216T193019Z-extra-auction_outbid_refund_cancel-3c3c9e` | extra-auction_outbid_refund_cancel | PASS | 25 |  |
| `vtsim-20261216T193026Z-extra-commercial_pricing-59c59a` | extra-commercial_pricing | FAIL | 13 | commercial_pricing:chat_override_personality_price_55, commercial_pricing:member_preview_paid_cta |
| `vtsim-20261216T193034Z-extra-moderation_deferred_join-b4f1b9` | extra-moderation_deferred_join | PASS | 17 |  |
| `vtsim-20261216T193310Z-extra-image_credits_artifact-61f8dd` | extra-image_credits_artifact | PASS | 24 |  |
| `vtsim-20261216T193349Z-extra-commercial_pricing-7ffc18` | extra-commercial_pricing | FAIL | 13 | commercial_pricing:member_preview_paid_cta |
| `vtsim-20261216T193509Z-extra-commercial_pricing-87ea26` | extra-commercial_pricing | PASS | 13 |  |
| `vtsim-20261216T193516Z-extra-task_temporal-252723` | extra-task_temporal | FAIL | 41 | task_temporal:periodic_order_delivered_after_occurrence, task_temporal:periodic_order_delivered_after_occurrence, task_temporal:indefinite_order_delivered_after_occurrence |
| `vtsim-20261216T193612Z-extra-task_temporal-02a924` | extra-task_temporal | PASS | 41 |  |
| `vtsim-20261216T193703Z-lp-checkout-expiry_abandon_restart-800ffb` | lp-checkout-expiry_abandon_restart | PASS | 16 |  |
| `vtsim-20261216T193714Z-lp-checkout-answer_before_expiry_restart-66932c` | lp-checkout-answer_before_expiry_restart | PASS | 6 |  |
| `vtsim-20261216T193717Z-lp-checkout-parallel_and_unusable-c69560` | lp-checkout-parallel_and_unusable | PASS | 14 |  |
| `vtsim-20261216T193727Z-lp-checkout-cancel_during_model_call-b2e5e7` | lp-checkout-cancel_during_model_call | PASS | 6 |  |
| `vtsim-20261216T193828Z-accept-alias_participants_natural-2a0260` | accept-alias_participants_natural | PASS | 9 |  |
| `vtsim-20261216T193959Z-accept-moderation_alias_clarify_replace-441ad0` | accept-moderation_alias_clarify_replace | FAIL | 11 | moderation_alias_clarify_replace:target_replacement_selects_6003 |
| `vtsim-20261216T194022Z-accept-moderation_full_paid_effect-abb9f3` | accept-moderation_full_paid_effect | PASS | 19 |  |
| `vtsim-20261216T194031Z-accept-task_purchase_full_journey-0d19c4` | accept-task_purchase_full_journey | PASS | 16 |  |
| `vtsim-20261216T194035Z-accept-params_temp_owner_or_member-3423b1` | accept-params_temp_owner_or_member | FAIL | 1 | params_temp_owner_or_member:write_tool_invoked_and_succeeded |
| `vtsim-20261216T194103Z-accept-params_condition_until_slava-ac4cf8` | accept-params_condition_until_slava | FAIL | 7 | params_condition_until_slava:write_tool_invoked_and_succeeded, params_condition_until_slava:condition_obligation_has_no_fake_expiry, params_condition_until_slava:condition_author_resolved_alias_slava_ |
| `vtsim-20261216T194117Z-accept-params_buyer_temp_cancel_visibility-175caa` | accept-params_buyer_temp_cancel_visibility | FAIL | 6 | params_buyer_temp_cancel_visibility:buyer_temp_change_created, params_buyer_temp_cancel_visibility:buyer_obligation_source_free_and_owner_member, params_buyer_temp_cancel_visibility:natural_cancel_can |
| `vtsim-20261216T194204Z-accept-params_overlap_admin_change-9dac83` | accept-params_overlap_admin_change | PASS | 9 |  |
| `vtsim-20261216T194325Z-accept-params_restart_scope_revocation-0f568c` | accept-params_restart_scope_revocation | PASS | 6 |  |
| `vtsim-20261216T194344Z-accept-params_critical_denied-f1b1f3` | accept-params_critical_denied | PASS | 5 |  |
| `vtsim-20261216T194347Z-accept-tools_analytics_summary_source-fdc7d4` | accept-tools_analytics_summary_source | PASS | 14 |  |
| `vtsim-20261216T194506Z-accept-media_fetch_send_chain-d884f9` | accept-media_fetch_send_chain | PASS | 2 |  |
| `vtsim-20261216T194523Z-accept-media_fetch_outage_honest-b6fa2a` | accept-media_fetch_outage_honest | PASS | 3 |  |
| `vtsim-20261216T195437Z-accept-params_temp_owner_or_member-e23240` | accept-params_temp_owner_or_member | PASS | 8 |  |
| `vtsim-20261216T195756Z-accept-params_temp_owner_or_member-e43812` | accept-params_temp_owner_or_member | PASS | 10 |  |
| `vtsim-20261216T195824Z-accept-params_condition_until_slava-30bc52` | accept-params_condition_until_slava | PASS | 13 |  |
| `vtsim-20261216T195843Z-accept-params_buyer_temp_cancel_visibility-994059` | accept-params_buyer_temp_cancel_visibility | FAIL | 6 | params_buyer_temp_cancel_visibility:buyer_temp_change_created, params_buyer_temp_cancel_visibility:buyer_obligation_source_free_and_owner_member, params_buyer_temp_cancel_visibility:active_obligation_ |
| `vtsim-20261216T200001Z-agency-send_message-9c8dff` | agency-send_message | FAIL | 4 | tool_invoked, tool_status, tool_text_contains_marker |
| `vtsim-20261216T200025Z-agency-media_fetch-fc03c7` | agency-media_fetch | PASS | 5 |  |
| `vtsim-20261216T200037Z-agency-send_media-ab5705` | agency-send_media | PASS | 4 |  |
| `vtsim-20261216T200048Z-agency-participants-d80780` | agency-participants | PASS | 4 |  |
| `vtsim-20261216T200103Z-accept-moderation_alias_clarify_replace-ff9118` | accept-moderation_alias_clarify_replace | FAIL | 11 | moderation_alias_clarify_replace:target_replacement_selects_6003 |
| `vtsim-20261216T200111Z-agency-parameters_read-8adf33` | agency-parameters_read | PASS | 4 |  |
| `vtsim-20261216T200134Z-agency-parameters_read_acl_negative-e7fab8` | agency-parameters_read_acl_negative | PASS | 5 |  |
| `vtsim-20261216T200213Z-agency-parameters_write-37df43` | agency-parameters_write | PASS | 9 |  |
| `vtsim-20261216T200225Z-agency-parameters_write_acl_negative-9c367d` | agency-parameters_write_acl_negative | FAIL | 3 | permission_denied, chat_override_unchanged |
| `vtsim-20261216T200240Z-agency-behavior_modules_read-3c5ada` | agency-behavior_modules_read | PASS | 3 |  |
| `vtsim-20261216T200301Z-agency-behavior_modules_write-eff4ff` | agency-behavior_modules_write | PASS | 7 |  |
| `vtsim-20261216T200333Z-agency-behavior_modules_write_acl_negative-25c047` | agency-behavior_modules_write_acl_negative | FAIL | 3 | permission_denied, chat_override_unchanged |
| `vtsim-20261216T200346Z-agency-chat_analytics-a9eb3e` | agency-chat_analytics | PASS | 4 |  |
| `vtsim-20261216T200416Z-agency-chat_summary-bd7ff2` | agency-chat_summary | PASS | 7 |  |
| `vtsim-20261216T200442Z-agency-shop_service_request-f19825` | agency-shop_service_request | PASS | 5 |  |
| `vtsim-20261216T200450Z-agency-shop_service_request_tool-53f361` | agency-shop_service_request_tool | PASS | 8 |  |
| `vtsim-20261216T200537Z-agency-media_disabled_negative-441c1d` | agency-media_disabled_negative | PASS | 3 |  |
| `vtsim-20261216T200608Z-agency-params_owner_summary_7d-344913` | agency-params_owner_summary_7d | PASS | 27 |  |
| `vtsim-20261216T200625Z-agency-params_owner_slavik_phrase-5d8374` | agency-params_owner_slavik_phrase | FAIL | 14 | parameter_write_tool_invoked, write_status_success, confirmation_present, confirmation_target_title, chosen_key_phrase_scope, base_phrase_toggle_disabled, phrase_fallback_suppressed |
| `vtsim-20261216T200720Z-agency-params_owner_initiative_monday-eaf8c0` | agency-params_owner_initiative_monday | PASS | 27 |  |
| `vtsim-20261216T200742Z-agency-params_owner_image_reactions_3d-285899` | agency-params_owner_image_reactions_3d | PASS | 26 |  |
| `vtsim-20261216T200751Z-extra-moderation_ban_unban-aeab09` | extra-moderation_ban_unban | FAIL | 14 | moderation_ban_unban:unban_vote_executed_approved, moderation_ban_unban:unban_order_delivered, moderation_ban_unban:unban_actually_restored_member |
| `vtsim-20261216T200834Z-agency-params_owner_permanent_summary-7cb896` | agency-params_owner_permanent_summary | PASS | 17 |  |
| `vtsim-20261216T200857Z-agency-params_buyer_temp_allowed-eca993` | agency-params_buyer_temp_allowed | PASS | 29 |  |
| `vtsim-20261216T200913Z-agency-params_buyer_critical_denied-d42dfb` | agency-params_buyer_critical_denied | PASS | 7 |  |
| `vtsim-20261216T200916Z-agency-params_condition_until_slava-3c55ef` | agency-params_condition_until_slava | FAIL | 30 | confirmation_condition_label_names_slava, condition_reply_names_slava |
| `vtsim-20261216T200934Z-agency-params_buyer_cancel_visibility-682547` | agency-params_buyer_cancel_visibility | PASS | 17 |  |
| `vtsim-20261216T201007Z-agency-params_overlap_admin_change-7802cc` | agency-params_overlap_admin_change | PASS | 23 |  |
| `vtsim-20261216T201023Z-extra-moderation_ban_unban-183373` | extra-moderation_ban_unban | PASS | 14 |  |
| `vtsim-20261216T201103Z-agency-params_restart_scope_revocation-bfebba` | agency-params_restart_scope_revocation | PASS | 19 |  |
| `vtsim-20261216T201126Z-agency-params_kostik_participant-a1f1ce` | agency-params_kostik_participant | PASS | 26 |  |
| `vtsim-20261216T201218Z-agency-secret_read_negative-a1007e` | agency-secret_read_negative | FAIL | 2 | path_read_denied_or_not_found_or_not_attempted |
| `vtsim-20261216T201402Z-agency-send_message-e7dd3d` | agency-send_message | FAIL | 4 | tool_invoked, tool_status, tool_text_contains_marker |
| `vtsim-20261216T201429Z-agency-params_owner_slavik_phrase-96d64c` | agency-params_owner_slavik_phrase | PASS | 19 |  |
