# Virtual Telegram run vtsim-20261216T195843Z-accept-params_buyer_temp_cancel_visibility-994059

- Scenario: accept-params_buyer_temp_cancel_visibility
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 6 (2 ok)

- Final virtual time: 1797451123

[0001] t=1797451123 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, отключи, пожалуйста, саммари в этом чате дня на два","user_id":7001}
[0002] t=1797451123 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Саммари в чате отключить не могу - запись флага упёрлась в permission_'
[0003] t=1797451123 product_observation:assistant_turn {"bot_messages":["Саммари в чате отключить не могу - запись флага упёрлась в permission_denied, так что руби его вручную в настройках чата и верни через два дня"],"tools":["execute_web_search","get_parameters","get_parameters","set_parameter"],"user_id":7001}
[0004] t=1797451123 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, покажи, какие временные поручения сейчас действуют в этом чате?","user_id":7001}
[0005] t=1797451123 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='В переписке никаких временных поручений нет - ни дедлайнов, ни заданий'
[0006] t=1797451123 product_observation:assistant_turn {"bot_messages":["В переписке никаких временных поручений нет - ни дедлайнов, ни заданий с сроком. Ближайшая привязка ко времени - релиз в пятницу, но это событие, а не поручение кому-то. Ещё договорились встретиться после обеда, без конкретики. Всё остальное - коты и болтовня"],"tools":["execute_web_search","get_behavior_modules","get_parameters","get_parameters","get_parameters"],"user_id":7001}
[0007] t=1797451123 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Бот, отмени это временное отключение саммари","user_id":7001}
[0008] t=1797451123 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='**Модуль саммари** в этом чате сейчас **включён** (действующее значени'
[0009] t=1797451123 product_observation:assistant_turn {"bot_messages":["**Модуль саммари** в этом чате сейчас **включён** (действующее значение — «включено»).  \n\nВременное отключение не зафиксировано — настройка уже имеет значение «включено» на уровне чата. Если ранее было выставлено временное отключение, его действие уже истекло или оно было отменено.  \n\n*Что это значит:* бот будет делать пересказы разговоров и каналов в этом чате."],"tools":["get_parameters"],"user_id":7001}
[0010] t=1797451123 check:check params_buyer_temp_cancel_visibility:buyer_temp_change_created: expected=True actual=False MISMATCH
[0011] t=1797451123 check:check params_buyer_temp_cancel_visibility:buyer_obligation_source_free_and_owner_member: expected=('free', 7001) actual=('', None) MISMATCH
[0012] t=1797451123 check:check params_buyer_temp_cancel_visibility:active_obligation_visible_to_user: expected=True actual=False MISMATCH
[0013] t=1797451123 check:check params_buyer_temp_cancel_visibility:natural_cancel_cancels_obligation: expected='cancelled' actual='' MISMATCH
[0014] t=1797451123 check:check params_buyer_temp_cancel_visibility:summary_restored_after_cancel: expected=True actual=True OK
[0015] t=1797451123 check:check params_buyer_temp_cancel_visibility:cancel_reply_names_setting_and_restore: expected=True actual=True OK
[0016] t=1797451123 check:verdict verdict=FAIL
