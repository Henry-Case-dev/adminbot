# Virtual Telegram run vtsim-20261214T154812Z-moderation-reverse-render-347-siblings-339a03

- Scenario: moderation-reverse-render-347-siblings
- Verdict: PASS
- Seed: 11
- Commit: aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a
- Checks: 15 (15 ok)

- Final virtual time: 1797263292

[0001] t=1797263292 virtual_participant:user_message {"message_id":5001,"name":"Ирина","reply_to_user_id":6003,"text":"Бот, запрети @u6003 присылать фото и видео на 2 дня","user_id":7001}
[0002] t=1797263292 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Запретить @u6003 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосов'
[0003] t=1797263292 virtual_participant:button_pressed {"data":"sp:ie:752885d1","message_id":1001,"user_id":7001}
[0004] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:if:752885d1:target","text":"Изменить адресата"},{"data":"sp:if:752885d1:duration","text":"Изменить срок"}],[{"data":"sp:if:752885d1:action","text":"Изменить действие"}],[{"data":"sp:r:752885d1","text":"← Назад"},{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Запретить @u6003 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование.\n\nЧто изменить?"}
[0005] t=1797263292 virtual_participant:button_pressed {"data":"sp:if:752885d1:target","message_id":1001,"user_id":7001}
[0006] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ie:752885d1","text":"← Назад"},{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Напишите, к кому теперь относится действие: @username, имя или ID участника — или ответьте на его сообщение."}
[0007] t=1797263292 virtual_participant:user_message {"message_id":5002,"name":"Ирина","reply_to_user_id":7002,"text":"нет, он","user_id":7001}
[0008] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ic:752885d1:6185a815849c","text":"Начать голосование"}],[{"data":"sp:ie:752885d1","text":"Изменить"}],[{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Запретить @u7002 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование."}
[0009] t=1797263292 check:check target_edit_same_session: expected='37950c5792db4f419e26f2ab8cd643a5' actual='37950c5792db4f419e26f2ab8cd643a5' OK
[0010] t=1797263292 check:check target_edit_capability_unchanged: expected='media_restrict' actual='media_restrict' OK
[0011] t=1797263292 check:check target_edit_new_target: expected=7002 actual=7002 OK
[0012] t=1797263292 virtual_participant:button_pressed {"data":"sp:ie:752885d1","message_id":1001,"user_id":7001}
[0013] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:if:752885d1:target","text":"Изменить адресата"},{"data":"sp:if:752885d1:duration","text":"Изменить срок"}],[{"data":"sp:if:752885d1:action","text":"Изменить действие"}],[{"data":"sp:r:752885d1","text":"← Назад"},{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Запретить @u7002 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование.\n\nЧто изменить?"}
[0014] t=1797263292 virtual_participant:button_pressed {"data":"sp:if:752885d1:duration","message_id":1001,"user_id":7001}
[0015] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ifd:752885d1:172800","text":"2 дня - Бесплатно"}],[{"data":"sp:ie:752885d1","text":"← Назад"},{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Запретить @u7002 отправлять медиа на 2 дня?\n\nБесплатно. Решает голосование.\n\nВыберите новый срок:"}
[0016] t=1797263292 check:check duration_editor_options_rendered: expected=True actual=True OK
[0017] t=1797263292 check:check duration_prepared_saved: expected=True actual=True OK
[0018] t=1797263292 virtual_participant:user_message {"message_id":5003,"name":"Ирина","reply_to_message_id":1001,"text":"Бот, измени срок на один час","user_id":7001}
[0019] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ic:752885d1:682498c1d8b2","text":"Начать голосование"}],[{"data":"sp:ie:752885d1","text":"Изменить"}],[{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Запретить @u7002 отправлять медиа на 1 час?\n\nБесплатно. Решает голосование."}
[0020] t=1797263292 check:check duration_edit_same_session: expected='37950c5792db4f419e26f2ab8cd643a5' actual='37950c5792db4f419e26f2ab8cd643a5' OK
[0021] t=1797263292 check:check duration_edit_seconds: expected=3600 actual=3600 OK
[0022] t=1797263292 check:check duration_edit_capability_unchanged: expected='media_restrict' actual='media_restrict' OK
[0023] t=1797263292 check:check duration_edit_revision_increased: expected=True actual=True OK
[0024] t=1797263292 check:check duration_edit_fingerprint_changed: expected=True actual=True OK
[0025] t=1797263292 check:check duration_edit_panel_preview: expected='intake_preview' actual='intake_preview' OK
[0026] t=1797263292 virtual_participant:button_pressed {"data":"sp:ie:752885d1","message_id":1001,"user_id":7001}
[0027] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:if:752885d1:target","text":"Изменить адресата"},{"data":"sp:if:752885d1:duration","text":"Изменить срок"}],[{"data":"sp:if:752885d1:action","text":"Изменить действие"}],[{"data":"sp:r:752885d1","text":"← Назад"},{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Запретить @u7002 отправлять медиа на 1 час?\n\nБесплатно. Решает голосование.\n\nЧто изменить?"}
[0028] t=1797263292 virtual_participant:button_pressed {"data":"sp:if:752885d1:action","message_id":1001,"user_id":7001}
[0029] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ifa:752885d1:mute","text":"Мут"},{"data":"sp:ifa:752885d1:kick","text":"Кик"}],[{"data":"sp:ifa:752885d1:ban","text":"Бан"},{"data":"sp:ifa:752885d1:delete_message","text":"Удалить одно сообщение"}],[{"data":"sp:ifa:752885d1:delete_new_messages","text":"Удалять новые сообщения"},{"data":"sp:ifa:752885d1:media_restrict","text":"Запрет медиа"}],[{"data":"sp:ifa:752885d1:unban","text":"Разбанить"}],[{"data":"sp:ie:752885d1","text":"← Назад"},{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Запретить @u7002 отправлять медиа на 1 час?\n\nБесплатно. Решает голосование.\n\nВыберите новое действие:"}
[0030] t=1797263292 virtual_participant:button_pressed {"data":"sp:ifa:752885d1:mute","message_id":1001,"user_id":7001}
[0031] t=1797263292 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:ic:752885d1:e3b23f167265","text":"Начать голосование"}],[{"data":"sp:ie:752885d1","text":"Изменить"}],[{"data":"sp:ix:752885d1","text":"Отмена"}]],"text":"Замутить @u7002 на 1 час?\n\nБесплатно. Решает голосование."}
[0032] t=1797263292 check:check sibling_mute_no_refusal: expected=False actual=False OK
[0033] t=1797263292 check:check sibling_mute_same_session: expected='37950c5792db4f419e26f2ab8cd643a5' actual='37950c5792db4f419e26f2ab8cd643a5' OK
[0034] t=1797263292 check:check sibling_mute_capability: expected='mute' actual='mute' OK
[0035] t=1797263292 check:check siblings_no_order: expected=0 actual=0 OK
[0036] t=1797263292 check:verdict verdict=PASS
