# Virtual Telegram run vtsim-20261216T195437Z-accept-params_temp_owner_or_member-e23240

- Scenario: accept-params_temp_owner_or_member
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 8 (8 ok)

- Final virtual time: 1797450877

[0001] t=1797450877 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, выключи саммари в этом чате ровно на три дня","user_id":7001}
[0002] t=1797450877 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до 20'
[0003] t=1797450877 product_observation:assistant_turn {"bot_messages":["Готово: настройка «Модуль саммари включён» выключена в этом чате до 20.12.2026, воскресенье, 00:54 (UTC+05:00). Срок: 3 дня. после окончания срока настройка снова включится."],"tools":["get_behavior_modules","set_behavior_module"],"user_id":7001}
[0004] t=1797450877 check:check params_temp_owner_or_member:write_tool_invoked_and_succeeded: expected=True actual=True OK
[0005] t=1797450877 check:check params_temp_owner_or_member:write_temporary_flag: expected=True actual=True OK
[0006] t=1797450877 check:check params_temp_owner_or_member:confirmation_human_message_present: expected=True actual=True OK
[0007] t=1797450877 check:check params_temp_owner_or_member:confirmation_has_no_internal_key_or_obligation_id: expected=True actual=True OK
[0008] t=1797450877 check:check params_temp_owner_or_member:durable_obligation_live: expected=True actual=True OK
[0009] t=1797450877 check:check params_temp_owner_or_member:durable_duration_matches_requested_within_180s: expected=True actual=True OK
[0010] t=1797450877 check:check params_temp_owner_or_member:summary_restored_after_expiry: expected=True actual=True OK
[0011] t=1797450877 check:check params_temp_owner_or_member:obligation_expired_after_term: expected='expired' actual='expired' OK
[0012] t=1797450877 check:verdict verdict=PASS
