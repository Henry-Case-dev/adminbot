# Virtual Telegram run vtsim-20261215T151406Z-accept-params_buyer_temp_cancel_visibility-efac47

- Scenario: accept-params_buyer_temp_cancel_visibility
- Verdict: PASS
- Seed: 17
- Commit: 0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f
- Checks: 6 (6 ok)

- Final virtual time: 1797347646

[0001] t=1797347646 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, отключи, пожалуйста, саммари в этом чате дня на два","user_id":7001}
[0002] t=1797347646 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до 17'
[0003] t=1797347646 product_observation:assistant_turn {"bot_messages":["Готово: настройка «Модуль саммари включён» выключена в этом чате до 17.12.2026, четверг, 20:14 (UTC+05:00). Срок: 2 дня. После окончания срока настройка снова включится автоматически."],"tools":["set_behavior_module"],"user_id":7001}
[0004] t=1797347646 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, покажи, какие временные поручения сейчас действуют в этом чате?","user_id":7001}
[0005] t=1797347646 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1007 text='Сейчас в чате висит одно временное поручение: саммари отключено по тво'
[0006] t=1797347646 product_observation:assistant_turn {"bot_messages":["Сейчас в чате висит одно временное поручение: саммари отключено по твоей просьбе, и это держится до 17.12, 20:14 по Екатеринбургу - то есть ещё пара дней. Больше ничего со сроком не запущено, остальное живёт без дедлайна"],"tools":["execute_web_search"],"user_id":7001}
[0007] t=1797347646 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Бот, отмени это временное отключение саммари","user_id":7001}
[0008] t=1797347646 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Готово: настройка «Модуль саммари включён» снова включена в этом чате.'
[0009] t=1797347646 product_observation:assistant_turn {"bot_messages":["Готово: настройка «Модуль саммари включён» снова включена в этом чате."],"tools":[],"user_id":7001}
[0010] t=1797347646 check:check params_buyer_temp_cancel_visibility:buyer_temp_change_created: expected=True actual=True OK
[0011] t=1797347646 check:check params_buyer_temp_cancel_visibility:buyer_obligation_source_free_and_owner_member: expected=('free', 7001) actual=('free', 7001) OK
[0012] t=1797347646 check:check params_buyer_temp_cancel_visibility:active_obligation_visible_to_user: expected=True actual=True OK
[0013] t=1797347646 check:check params_buyer_temp_cancel_visibility:natural_cancel_cancels_obligation: expected='cancelled' actual='cancelled' OK
[0014] t=1797347646 check:check params_buyer_temp_cancel_visibility:summary_restored_after_cancel: expected=True actual=True OK
[0015] t=1797347646 check:check params_buyer_temp_cancel_visibility:cancel_reply_names_setting_and_restore: expected=True actual=True OK
[0016] t=1797347646 check:verdict verdict=PASS
