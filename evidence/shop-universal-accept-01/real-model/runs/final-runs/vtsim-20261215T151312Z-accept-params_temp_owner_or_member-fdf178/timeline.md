# Virtual Telegram run vtsim-20261215T151312Z-accept-params_temp_owner_or_member-fdf178

- Scenario: accept-params_temp_owner_or_member
- Verdict: PASS
- Seed: 17
- Commit: 0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f
- Checks: 10 (10 ok)

- Final virtual time: 1797347592

[0001] t=1797347592 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, выключи саммари в этом чате ровно на три дня","user_id":7001}
[0002] t=1797347592 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Нашёл нужную настройку в каноническом каталоге — это «Модуль саммари в'
[0003] t=1797347592 product_observation:assistant_turn {"bot_messages":["Нашёл нужную настройку в каноническом каталоге — это «Модуль саммари включён» (пересказы разговоров). В этом чате она была включена.\n\nГотово: настройка «Модуль саммари включён» выключена в этом чате до 18.12.2026, пятница, 20:13 (UTC+05:00). Срок: 3 дня — после окончания срока настройка снова включится автоматически."],"tools":["get_parameters","get_parameters","set_parameter"],"user_id":7001}
[0004] t=1797347592 check:check params_temp_owner_or_member:write_tool_invoked_and_succeeded: expected=True actual=True OK
[0005] t=1797347592 check:check params_temp_owner_or_member:write_temporary_flag: expected=True actual=True OK
[0006] t=1797347592 check:check params_temp_owner_or_member:chosen_parameter_key: expected='flags.summary_enabled' actual='flags.summary_enabled' OK
[0007] t=1797347592 check:check params_temp_owner_or_member:confirmation_human_message_present: expected=True actual=True OK
[0008] t=1797347592 check:check params_temp_owner_or_member:confirmation_has_no_internal_key_or_obligation_id: expected=True actual=True OK
[0009] t=1797347592 check:check params_temp_owner_or_member:durable_obligation_live: expected=True actual=True OK
[0010] t=1797347592 check:check params_temp_owner_or_member:durable_duration_matches_requested_within_180s: expected=True actual=True OK
[0011] t=1797347592 check:check params_temp_owner_or_member:summary_runtime_effect_disabled: expected=False actual=False OK
[0012] t=1797347592 check:check params_temp_owner_or_member:summary_restored_after_expiry: expected=True actual=True OK
[0013] t=1797347592 check:check params_temp_owner_or_member:obligation_expired_after_term: expected='expired' actual='expired' OK
[0014] t=1797347592 check:verdict verdict=PASS
