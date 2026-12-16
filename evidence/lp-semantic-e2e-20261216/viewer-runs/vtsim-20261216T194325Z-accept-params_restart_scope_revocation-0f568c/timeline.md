# Virtual Telegram run vtsim-20261216T194325Z-accept-params_restart_scope_revocation-0f568c

- Scenario: accept-params_restart_scope_revocation
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 6 (6 ok)

- Final virtual time: 1797450205

[0001] t=1797450205 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, выключи саммари в этом чате на два дня","user_id":7001}
[0002] t=1797450205 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до 19'
[0003] t=1797450205 product_observation:assistant_turn {"bot_messages":["Готово: настройка «Модуль саммари включён» выключена в этом чате до 19.12.2026, суббота, 00:43 (UTC+05:00). Срок: 2 дня. после окончания срока настройка снова включится."],"tools":["get_behavior_modules","set_behavior_module"],"user_id":7001}
[0004] t=1797450205 check:check params_restart_scope_revocation:temp_obligation_live_before_restart: expected=True actual=True OK
[0005] t=1797450205 check:check params_restart_scope_revocation:effect_disabled_before_restart: expected=False actual=False OK
[0006] t=1797450205 check:check params_restart_scope_revocation:obligation_survives_restart: expected='active' actual='active' OK
[0007] t=1797450205 check:check params_restart_scope_revocation:effect_survives_restart: expected=False actual=False OK
[0008] t=1797450205 check:check params_restart_scope_revocation:scope_revocation_stops_obligation: expected=True actual=True OK
[0009] t=1797450205 check:check params_restart_scope_revocation:scope_revocation_restores_setting: expected=True actual=True OK
[0010] t=1797450205 check:verdict verdict=PASS
