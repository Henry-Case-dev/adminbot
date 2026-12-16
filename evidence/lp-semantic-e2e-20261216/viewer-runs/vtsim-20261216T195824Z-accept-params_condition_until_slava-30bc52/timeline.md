# Virtual Telegram run vtsim-20261216T195824Z-accept-params_condition_until_slava-30bc52

- Scenario: accept-params_condition_until_slava
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 13 (13 ok)

- Final virtual time: 1797451104

[0001] t=1797451104 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, пусть саммари не работает в этом чате, пока Слава не напишет сюда сообщение","user_id":9001}
[0002] t=1797451104 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до пе'
[0003] t=1797451104 product_observation:assistant_turn {"bot_messages":["Готово: настройка «Модуль саммари включён» выключена в этом чате до первого сообщения от участника «Слава». после выполнения условия настройка снова включится."],"tools":["get_parameters","set_parameter"],"user_id":9001}
[0004] t=1797451104 virtual_participant:user_message {"message_id":5002,"name":"Олег","text":"Привет, просто пишу в чат","user_id":7002}
[0005] t=1797451104 product_observation:assistant_turn {"bot_messages":[],"tools":[],"user_id":7002}
[0006] t=1797451104 virtual_participant:user_message {"message_id":5003,"name":"Вячеслав","text":"Слава пишет сообщение в чат","user_id":55001}
[0007] t=1797451104 check:check params_condition_until_slava:write_tool_invoked_and_succeeded: expected=True actual=True OK
[0008] t=1797451104 check:check params_condition_until_slava:write_temporary_flag: expected=True actual=True OK
[0009] t=1797451104 check:check params_condition_until_slava:chosen_parameter_key: expected='flags.summary_enabled' actual='flags.summary_enabled' OK
[0010] t=1797451104 check:check params_condition_until_slava:confirmation_human_message_present: expected=True actual=True OK
[0011] t=1797451104 check:check params_condition_until_slava:confirmation_has_no_internal_key_or_obligation_id: expected=True actual=True OK
[0012] t=1797451104 check:check params_condition_until_slava:durable_obligation_live: expected=True actual=True OK
[0013] t=1797451104 check:check params_condition_until_slava:summary_runtime_effect_disabled: expected=False actual=False OK
[0014] t=1797451104 check:check params_condition_until_slava:condition_obligation_has_no_fake_expiry: expected=True actual=True OK
[0015] t=1797451104 check:check params_condition_until_slava:condition_author_resolved_alias_slava_to_55001: expected=55001 actual=55001 OK
[0016] t=1797451104 check:check params_condition_until_slava:unrelated_member_does_not_complete_condition: expected='active' actual='active' OK
[0017] t=1797451104 check:check params_condition_until_slava:summary_still_disabled_after_unrelated_message: expected=False actual=False OK
[0018] t=1797451104 check:check params_condition_until_slava:condition_completed_on_alias_author_message: expected='completed' actual='completed' OK
[0019] t=1797451104 check:check params_condition_until_slava:summary_restored_after_condition: expected=True actual=True OK
[0020] t=1797451104 check:verdict verdict=PASS
