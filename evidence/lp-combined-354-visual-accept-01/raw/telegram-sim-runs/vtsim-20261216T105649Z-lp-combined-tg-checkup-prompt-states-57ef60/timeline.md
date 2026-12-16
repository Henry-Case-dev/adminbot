# Virtual Telegram run vtsim-20261216T105649Z-lp-combined-tg-checkup-prompt-states-57ef60

- Scenario: lp-combined-tg-checkup-prompt-states
- Verdict: PASS
- Seed: 42
- Commit: fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2
- Checks: 40 (40 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":501,"name":"Владелец","text":"чекап","user_id":700000001}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=501 text='Проверил состояние: критичных ошибок не видно. Сон для этого чата выкл'
[0003] t=1797325200 check:check checkup.chat_own.delivered: expected='Проверил состояние: критичных ошибок не видно. Сон для этого чата выключен, а один запуск пропущен по бюджету.' actual='Проверил состояние: критичных ошибок не видно. Сон для этого чата выключен, а один запуск пропущен по бюджету.' OK
[0004] t=1797325200 virtual_participant:user_message {"message_id":502,"name":"Владелец","text":"чекап","user_id":700000001}
[0005] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=502 text='Короткий отчёт по глобальной редакции: служба на связи, инцидентов в с'
[0006] t=1797325200 check:check checkup.inherit_global.delivered: expected='Короткий отчёт по глобальной редакции: служба на связи, инцидентов в свежем окне нет.' actual='Короткий отчёт по глобальной редакции: служба на связи, инцидентов в свежем окне нет.' OK
[0007] t=1797325200 virtual_participant:user_message {"message_id":503,"name":"Владелец","text":"чекап","user_id":700000001}
[0008] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=503 text='Ответ после смены глобального промпта: состояние стабильное, замечаний'
[0009] t=1797325200 check:check checkup.global_edited.delivered: expected='Ответ после смены глобального промпта: состояние стабильное, замечаний к памяти нет.' actual='Ответ после смены глобального промпта: состояние стабильное, замечаний к памяти нет.' OK
[0010] t=1797325200 virtual_participant:user_message {"message_id":504,"name":"Владелец","text":"чекап","user_id":700000001}
[0011] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=504 text='Снова действует чатовая редакция: коротко и по-человечески, критичных '
[0012] t=1797325200 check:check checkup.restored_local.delivered: expected='Снова действует чатовая редакция: коротко и по-человечески, критичных проблем не найдено.' actual='Снова действует чатовая редакция: коротко и по-человечески, критичных проблем не найдено.' OK
[0013] t=1797325200 check:check owner_factory_prompt_bytes_preserved: expected=True actual=True OK
[0014] t=1797325200 check:check seeded_global_prompt_equals_owner_bytes: expected=True actual=True OK
[0015] t=1797325200 check:check dream_diagnostics_counts_truthful: expected=True actual=True OK
[0016] t=1797325200 check:check chat_local_prompt_saved_through_real_service: expected=True actual=True OK
[0017] t=1797325200 check:check checkup.chat_own.delivered_exact_final_message: expected=True actual=True OK
[0018] t=1797325200 check:check checkup.chat_own.system_starts_saved_prompt_bytes: expected=True actual=True OK
[0019] t=1797325200 check:check checkup.chat_own.no_other_layer_prompt_leak: expected=True actual=True OK
[0020] t=1797325200 check:check checkup.chat_own.tool_schema_and_model_tool_round: expected=True actual=True OK
[0021] t=1797325200 check:check checkup.chat_own.model_saw_dream_diagnostics_facts: expected=True actual=True OK
[0022] t=1797325200 check:check checkup.chat_own.delivered_no_raw_tool_dump_or_enums: expected=True actual=True OK
[0023] t=1797325200 check:check chat_own_saved_local_prompt_exact: expected=True actual=True OK
[0024] t=1797325200 check:check chat_inherit_true_global_state: expected=True actual=True OK
[0025] t=1797325200 check:check checkup.inherit_global.delivered_exact_final_message: expected=True actual=True OK
[0026] t=1797325200 check:check checkup.inherit_global.system_starts_saved_prompt_bytes: expected=True actual=True OK
[0027] t=1797325200 check:check checkup.inherit_global.no_other_layer_prompt_leak: expected=True actual=True OK
[0028] t=1797325200 check:check checkup.inherit_global.tool_schema_and_model_tool_round: expected=True actual=True OK
[0029] t=1797325200 check:check checkup.inherit_global.model_saw_dream_diagnostics_facts: expected=True actual=True OK
[0030] t=1797325200 check:check checkup.inherit_global.delivered_no_raw_tool_dump_or_enums: expected=True actual=True OK
[0031] t=1797325200 check:check global_edit_saved_through_real_service: expected=True actual=True OK
[0032] t=1797325200 check:check checkup.global_edited.delivered_exact_final_message: expected=True actual=True OK
[0033] t=1797325200 check:check checkup.global_edited.system_starts_saved_prompt_bytes: expected=True actual=True OK
[0034] t=1797325200 check:check checkup.global_edited.no_other_layer_prompt_leak: expected=True actual=True OK
[0035] t=1797325200 check:check checkup.global_edited.tool_schema_and_model_tool_round: expected=True actual=True OK
[0036] t=1797325200 check:check checkup.global_edited.model_saw_dream_diagnostics_facts: expected=True actual=True OK
[0037] t=1797325200 check:check checkup.global_edited.delivered_no_raw_tool_dump_or_enums: expected=True actual=True OK
[0038] t=1797325200 check:check restore_local_activates_chat_override_only: expected=True actual=True OK
[0039] t=1797325200 check:check checkup.restored_local.delivered_exact_final_message: expected=True actual=True OK
[0040] t=1797325200 check:check checkup.restored_local.system_starts_saved_prompt_bytes: expected=True actual=True OK
[0041] t=1797325200 check:check checkup.restored_local.no_other_layer_prompt_leak: expected=True actual=True OK
[0042] t=1797325200 check:check checkup.restored_local.tool_schema_and_model_tool_round: expected=True actual=True OK
[0043] t=1797325200 check:check checkup.restored_local.model_saw_dream_diagnostics_facts: expected=True actual=True OK
[0044] t=1797325200 check:check checkup.restored_local.delivered_no_raw_tool_dump_or_enums: expected=True actual=True OK
[0045] t=1797325200 check:check prompt_readback_effective_matches_restored_local_bytes: expected=True actual=True OK
[0046] t=1797325200 check:check owner_factory_prompt_bytes_unchanged_after_states: expected=True actual=True OK
[0047] t=1797325200 check:check global_prompt_exact_after_restore: expected=True actual=True OK
[0048] t=1797325200 check:check no_telegram_prompt_history_or_409_ui_surface: expected=True actual=True OK
[0049] t=1797325200 check:verdict verdict=PASS
