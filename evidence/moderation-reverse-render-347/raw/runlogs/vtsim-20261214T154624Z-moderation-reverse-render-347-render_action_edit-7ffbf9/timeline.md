# Virtual Telegram run vtsim-20261214T154624Z-moderation-reverse-render-347-render_action_edit-7ffbf9

- Scenario: moderation-reverse-render-347-render_action_editor
- Verdict: PASS
- Seed: 11
- Commit: aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a
- Checks: 25 (25 ok)

- Final virtual time: 1797263184

[0001] t=1797263184 virtual_participant:user_message {"message_id":5001,"name":"Ирина","reply_to_user_id":6003,"text":"Бот, запрети @u6003 присылать фото и видео на 2 дня","user_id":7001}
[0002] t=1797263184 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Запретить @u6003 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосов'
[0003] t=1797263184 check:check open_media_preview: expected='intake_preview' actual='intake_preview' OK
[0004] t=1797263184 check:check open_media_capability: expected='media_restrict' actual='media_restrict' OK
[0005] t=1797263184 check:check edit_button_present: expected=True actual=True OK
[0006] t=1797263184 virtual_participant:button_pressed {"data":"sp:ie:0f0bbd6b","message_id":1001,"user_id":7001}
[0007] t=1797263184 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:if:0f0bbd6b:target","text":"Изменить адресата"},{"data":"sp:if:0f0bbd6b:duration","text":"Изменить срок"}],[{"data":"sp:if:0f0bbd6b:action","text":"Изменить действие"}],[{"data":"sp:r:0f0bbd6b","text":"← Назад"},{"data":"sp:ix:0f0bbd6b","text":"Отмена"}]],"text":"Запретить @u6003 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование.\n\nЧто изменить?"}
[0008] t=1797263184 check:check target_editor_present: expected=True actual=True OK
[0009] t=1797263184 check:check duration_editor_present: expected=True actual=True OK
[0010] t=1797263184 virtual_participant:button_pressed {"data":"sp:if:0f0bbd6b:duration","message_id":1001,"user_id":7001}
[0011] t=1797263184 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ifd:0f0bbd6b:172800","text":"2 дня - Бесплатно"}],[{"data":"sp:ie:0f0bbd6b","text":"← Назад"},{"data":"sp:ix:0f0bbd6b","text":"Отмена"}]],"text":"Запретить @u6003 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование.\n\nВыберите новый срок:"}
[0012] t=1797263184 check:check duration_options_rendered: expected=True actual=True OK
[0013] t=1797263184 virtual_participant:button_pressed {"data":"sp:ie:0f0bbd6b","message_id":1001,"user_id":7001}
[0014] t=1797263184 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:if:0f0bbd6b:target","text":"Изменить адресата"},{"data":"sp:if:0f0bbd6b:duration","text":"Изменить срок"}],[{"data":"sp:if:0f0bbd6b:action","text":"Изменить действие"}],[{"data":"sp:r:0f0bbd6b","text":"← Назад"},{"data":"sp:ix:0f0bbd6b","text":"Отмена"}]],"text":"Запретить @u6003 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование.\n\nЧто изменить?"}
[0015] t=1797263184 virtual_participant:button_pressed {"data":"sp:if:0f0bbd6b:action","message_id":1001,"user_id":7001}
[0016] t=1797263184 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ifa:0f0bbd6b:mute","text":"Мут"},{"data":"sp:ifa:0f0bbd6b:kick","text":"Кик"}],[{"data":"sp:ifa:0f0bbd6b:ban","text":"Бан"},{"data":"sp:ifa:0f0bbd6b:delete_message","text":"Удалить одно сообщение"}],[{"data":"sp:ifa:0f0bbd6b:delete_new_messages","text":"Удалять новые сообщения"},{"data":"sp:ifa:0f0bbd6b:media_restrict","text":"Запрет медиа"}],[{"data":"sp:ifa:0f0bbd6b:unban","text":"Разбанить"}],[{"data":"sp:ie:0f0bbd6b","text":"← Назад"},{"data":"sp:ix:0f0bbd6b","text":"Отмена"}]],"text":"Запретить @u6003 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование.\n\nВыберите новое действие:"}
[0017] t=1797263184 check:check action_callbacks_have_exact_token_prefix: expected=True actual=True OK
[0018] t=1797263184 check:check action_callbacks_unique: expected=True actual=True OK
[0019] t=1797263184 check:check action_callbacks_back_exact: expected=True actual=True OK
[0020] t=1797263184 check:check action_callbacks_cancel_exact: expected=True actual=True OK
[0021] t=1797263184 check:check action_editor_excludes_unmute: expected=False actual=False OK
[0022] t=1797263184 check:check action_editor_excludes_media_allow: expected=False actual=False OK
[0023] t=1797263184 check:check action_editor_excludes_media_unrestrict: expected=False actual=False OK
[0024] t=1797263184 check:check action_editor_keeps_sibling_mute: expected=True actual=True OK
[0025] t=1797263184 check:check action_editor_keeps_sibling_kick: expected=True actual=True OK
[0026] t=1797263184 check:check action_editor_keeps_sibling_ban: expected=True actual=True OK
[0027] t=1797263184 check:check action_editor_keeps_sibling_delete_message: expected=True actual=True OK
[0028] t=1797263184 check:check action_editor_keeps_sibling_delete_new_messages: expected=True actual=True OK
[0029] t=1797263184 check:check action_editor_keeps_sibling_media_restrict: expected=True actual=True OK
[0030] t=1797263184 check:check action_editor_keeps_sibling_unban: expected=True actual=True OK
[0031] t=1797263184 check:check action_editor_text: expected=True actual=True OK
[0032] t=1797263184 check:check action_editor_button_labels: expected=True actual=True OK
[0033] t=1797263184 check:check no_order_created: expected=0 actual=0 OK
[0034] t=1797263184 check:check no_invoice: expected=0 actual=0 OK
[0035] t=1797263184 check:check no_precheckout: expected=0 actual=0 OK
[0036] t=1797263184 check:verdict verdict=PASS
