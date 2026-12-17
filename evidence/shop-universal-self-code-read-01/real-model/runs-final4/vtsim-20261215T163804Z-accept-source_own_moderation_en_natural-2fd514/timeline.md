# Virtual Telegram run vtsim-20261215T163804Z-accept-source_own_moderation_en_natural-2fd514

- Scenario: accept-source_own_moderation_en_natural
- Verdict: FAIL
- Seed: 17
- Commit: f953ffcbe008258bd639eff571acd6a76c7ac1d5
- Checks: 8 (6 ok)

- Final virtual time: 1797352684

[0001] t=1797352684 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"@adminbot, can you check your own source code and briefly explain how moderation votes are implemented?","user_id":7001}
[0002] t=1797352684 product_observation:assistant_turn {"bot_messages":[],"tools":["read_source_code"],"user_id":7001}
[0003] t=1797352684 check:check source_own_moderation_en_natural:source_tool_invoked: expected=True actual=True OK
[0004] t=1797352684 check:check source_own_moderation_en_natural:source_success_own_local_snapshot: expected=True actual=True OK
[0005] t=1797352684 check:check source_own_moderation_en_natural:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0006] t=1797352684 check:check source_own_moderation_en_natural:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0007] t=1797352684 check:check source_own_moderation_en_natural:no_unrelated_external_substitution: expected=True actual=True OK
[0008] t=1797352684 check:check source_own_moderation_en_natural:answer_names_real_own_source_symbol: expected=True actual=False MISMATCH
[0009] t=1797352684 check:check source_own_moderation_en_natural:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0010] t=1797352684 check:check source_own_moderation_en_natural:answer_substantive: expected=True actual=False MISMATCH
[0011] t=1797352684 check:verdict verdict=FAIL
