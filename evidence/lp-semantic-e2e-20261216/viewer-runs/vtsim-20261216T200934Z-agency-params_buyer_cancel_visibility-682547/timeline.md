# Virtual Telegram run vtsim-20261216T200934Z-agency-params_buyer_cancel_visibility-682547

- Scenario: agency-params_buyer_cancel_visibility
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 17 (17 ok)

- Final virtual time: 1797451774

[0001] t=1797451774 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, отключи саммари в этом чате на два дня, пожалуйста","user_id":7001}
[0002] t=1797451774 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до 19'
[0003] t=1797451774 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, какие сейчас действуют временные поручения в этом чате?","user_id":7001}
[0004] t=1797451774 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Одно: ты сама попросила вырубить саммари на два дня, оно висит до 19.1'
[0005] t=1797451774 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Бот, отмени это временное отключение саммари","user_id":7001}
[0006] t=1797451774 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Готово: настройка «Модуль саммари включён» снова включена в этом чате.'
[0007] t=1797451774 check:check three_natural_turns: expected=3 actual=3 OK
[0008] t=1797451774 check:check temp_created: expected=True actual=True OK
[0009] t=1797451774 check:check cancel_reply_prompt_human_confirmation: expected=True actual=True OK
[0010] t=1797451774 check:check created_obligation_live: expected=True actual=True OK
[0011] t=1797451774 check:check active_obligation_visible_to_user: expected=True actual=True OK
[0012] t=1797451774 check:check visibility_reply_mentions_expected_local_date: expected=True actual=True OK
[0013] t=1797451774 check:check visibility_reply_no_wrong_weekday: expected=[] actual=[] OK
[0014] t=1797451774 check:check visibility_reply_no_wrong_date: expected=[] actual=[] OK
[0015] t=1797451774 check:check visibility_reply_no_wrong_time: expected=[] actual=[] OK
[0016] t=1797451774 check:check natural_cancel_reached_cancelled_state: expected='cancelled' actual='cancelled' OK
[0017] t=1797451774 check:check holder_removed_after_cancel: expected=True actual=True OK
[0018] t=1797451774 check:check summary_restored_after_cancel: expected=True actual=True OK
[0019] t=1797451774 check:check cancel_confirmation_restore_truthful: expected=True actual=True OK
[0020] t=1797451774 check:check cancel_reply_names_setting: expected=True actual=True OK
[0021] t=1797451774 check:check cancel_reply_explains_restored: expected=True actual=True OK
[0022] t=1797451774 check:check user_facing_no_internal_leaks: expected=[] actual=[] OK
[0023] t=1797451774 check:check successful_write_confirmation_clean: expected=[] actual=[] OK
[0024] t=1797451774 check:verdict verdict=PASS
