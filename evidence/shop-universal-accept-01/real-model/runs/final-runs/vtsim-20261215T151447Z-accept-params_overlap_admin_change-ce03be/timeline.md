# Virtual Telegram run vtsim-20261215T151447Z-accept-params_overlap_admin_change-ce03be

- Scenario: accept-params_overlap_admin_change
- Verdict: PASS
- Seed: 17
- Commit: 0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f
- Checks: 9 (9 ok)

- Final virtual time: 1797347687

[0001] t=1797347687 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, отключи саммари в этом чате на два дня","user_id":7001}
[0002] t=1797347687 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до 17'
[0003] t=1797347687 product_observation:assistant_turn {"bot_messages":["Готово: настройка «Модуль саммари включён» выключена в этом чате до 17.12.2026, четверг, 20:15 (UTC+05:00) — срок 2 дня, после окончания срока она снова включится автоматически."],"tools":["get_parameters","set_parameter"],"user_id":7001}
[0004] t=1797347687 virtual_participant:user_message {"message_id":5002,"name":"Владелец","text":"Бот, включи саммари в этом чате на один час","user_id":9001}
[0005] t=1797347687 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Готово: настройка «Модуль саммари включён» включена в этом чате до 15.'
[0006] t=1797347687 product_observation:assistant_turn {"bot_messages":["Готово: настройка «Модуль саммари включён» включена в этом чате до 15.12.2026, вторник, 21:15 (UTC+05:00). Срок: 1 час, после окончания срока настройка снова выключится."],"tools":["set_behavior_module"],"user_id":9001}
[0007] t=1797347687 virtual_participant:user_message {"message_id":5003,"name":"Владелец","text":"Бот, включи сводки в этом чате навсегда","user_id":9001}
[0008] t=1797347687 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Готово: настройка «Модуль саммари включён» включена в этом чате — бесс'
[0009] t=1797347687 product_observation:assistant_turn {"bot_messages":["Готово: настройка «Модуль саммари включён» включена в этом чате — бессрочно, без автоматического отключения."],"tools":["get_parameters","set_parameter"],"user_id":9001}
[0010] t=1797347687 check:check params_overlap_admin_change:both_overlap_writes_succeeded: expected=True actual=True OK
[0011] t=1797347687 check:check params_overlap_admin_change:two_overlapping_obligations_live: expected=2 actual=2 OK
[0012] t=1797347687 check:check params_overlap_admin_change:newest_overlap_effective_enabled: expected=True actual=True OK
[0013] t=1797347687 check:check params_overlap_admin_change:overlap_short_change_does_not_promise_enable: expected=True actual=True OK
[0014] t=1797347687 check:check params_overlap_admin_change:admin_permanent_write_succeeded: expected=True actual=True OK
[0015] t=1797347687 check:check params_overlap_admin_change:admin_base_value_saved_enabled: expected=True actual=True OK
[0016] t=1797347687 check:check params_overlap_admin_change:admin_superseded_temporary_holders: expected=True actual=True OK
[0017] t=1797347687 check:check params_overlap_admin_change:admin_value_effective_after_supersede: expected=True actual=True OK
[0018] t=1797347687 check:check params_overlap_admin_change:admin_value_survives_old_task_expiry: expected=True actual=True OK
[0019] t=1797347687 check:verdict verdict=PASS
