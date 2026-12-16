# Virtual Telegram run vtsim-20261216T201007Z-agency-params_overlap_admin_change-7802cc

- Scenario: agency-params_overlap_admin_change
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 23 (23 ok)

- Final virtual time: 1797451806

[0001] t=1797451806 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, отключи саммари в этом чате на два дня","user_id":7001}
[0002] t=1797451806 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до 19'
[0003] t=1797451806 virtual_participant:user_message {"message_id":5002,"name":"Владелец","text":"Бот, включи саммари в этом чате на один час","user_id":9001}
[0004] t=1797451806 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Готово: настройка «Модуль саммари включён» включена в этом чате до 17.'
[0005] t=1797451806 virtual_participant:user_message {"message_id":5003,"name":"Владелец","text":"Бот, включи сводки в этом чате насовсем","user_id":9001}
[0006] t=1797451806 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Готово: настройка «Модуль саммари включён» включена в этом чате.'
[0007] t=1797451806 check:check three_natural_turns: expected=3 actual=3 OK
[0008] t=1797451806 check:check two_distinct_obligations: expected=True actual=True OK
[0009] t=1797451806 check:check both_writes_temporary: expected=True actual=True OK
[0010] t=1797451806 check:check overlap_both_obligations_live: expected=True actual=True OK
[0011] t=1797451806 check:check newest_overlap_effective_true: expected=True actual=True OK
[0012] t=1797451806 check:check overlap_timed_confirmation_a_expiry: expected='19.12.2026, суббота, 01:10 (UTC+05:00)' actual='19.12.2026, суббота, 01:10 (UTC+05:00)' OK
[0013] t=1797451806 check:check overlap_timed_confirmation_b_expiry: expected='17.12.2026, четверг, 02:10 (UTC+05:00)' actual='17.12.2026, четверг, 02:10 (UTC+05:00)' OK
[0014] t=1797451806 check:check overlap_actual_after_short_expiry_disabled: expected=False actual=False OK
[0015] t=1797451806 check:check overlap_actual_after_long_expiry_enabled: expected=True actual=True OK
[0016] t=1797451806 check:check overlap_short_confirmation_restore_truthful: expected=False actual=False OK
[0017] t=1797451806 check:check overlap_short_human_message_restore_truthful: expected=False actual=False OK
[0018] t=1797451806 check:check overlap_short_reply_restore_truthful: expected=False actual=False OK
[0019] t=1797451806 check:check overlap_long_confirmation_restore_truthful: expected=True actual=True OK
[0020] t=1797451806 check:check admin_write_permanent: expected=True actual=True OK
[0021] t=1797451806 check:check admin_confirmation_no_restore_promise: expected=True actual=True OK
[0022] t=1797451806 check:check admin_base_value_saved_true: expected=True actual=True OK
[0023] t=1797451806 check:check older_holder_superseded_by_admin: expected=True actual=True OK
[0024] t=1797451806 check:check other_holder_superseded_by_admin: expected=True actual=True OK
[0025] t=1797451806 check:check admin_value_effective_true: expected=True actual=True OK
[0026] t=1797451806 check:check admin_value_survives_old_expiry: expected=True actual=True OK
[0027] t=1797451806 check:check admin_base_survives_old_expiry: expected=True actual=True OK
[0028] t=1797451806 check:check user_facing_no_internal_leaks: expected=[] actual=[] OK
[0029] t=1797451806 check:check successful_write_confirmation_clean: expected=[] actual=[] OK
[0030] t=1797451806 check:verdict verdict=PASS
