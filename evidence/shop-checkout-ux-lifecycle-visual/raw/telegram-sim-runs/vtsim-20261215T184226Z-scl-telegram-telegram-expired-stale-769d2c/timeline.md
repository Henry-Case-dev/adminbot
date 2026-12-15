# Virtual Telegram run vtsim-20261215T184226Z-scl-telegram-telegram-expired-stale-769d2c

- Scenario: scl-telegram-telegram-expired-stale
- Verdict: PASS
- Seed: 1234
- Commit: 9e0fd9e82cefc6e3d744b0394c688c74d185c334
- Checks: 0 (0 ok)

- Final virtual time: 1797325381

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.\n\nОт'
[0004] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0005] t=1797325381 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[],"text":"🧠 <b>Личность</b>\nОформление отменено: не было ответа. Ничего не списано и не запущено. Чтобы оформить заново, откройте /shop."}
[0006] t=1797325381 virtual_participant:callback_pressed {"button_text":"stale button","callback_data":"sp:c:8535c4fe","message_id":300,"name":"U7001","user_id":7001}
[0007] t=1797325381 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":300,"reply_markup":[],"text":"🧠 <b>Личность</b>\nОформление отменено: не было ответа. Ничего не списано и не запущено. Чтобы оформить заново, откройте /shop."}
[0008] t=1797325381 virtual_participant:callback_pressed {"button_text":"stale button","callback_data":"sp:e:8535c4fe","message_id":300,"name":"U7001","user_id":7001}
[0009] t=1797325381 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":300,"reply_markup":[],"text":"🧠 <b>Личность</b>\nОформление отменено: не было ответа. Ничего не списано и не запущено. Чтобы оформить заново, откройте /shop."}
[0010] t=1797325381 virtual_participant:callback_pressed {"button_text":"stale button","callback_data":"sp:x:8535c4fe","message_id":300,"name":"U7001","user_id":7001}
[0011] t=1797325381 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":300,"reply_markup":[],"text":"🧠 <b>Личность</b>\nОформление отменено: не было ответа. Ничего не списано и не запущено. Чтобы оформить заново, откройте /shop."}
[0012] t=1797325381 virtual_participant:callback_pressed {"button_text":"stale button","callback_data":"sp:r:8535c4fe","message_id":300,"name":"U7001","user_id":7001}
[0013] t=1797325381 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":300,"reply_markup":[],"text":"🧠 <b>Личность</b>\nОформление отменено: не было ответа. Ничего не списано и не запущено. Чтобы оформить заново, откройте /shop."}
[0014] t=1797325381 virtual_participant:callback_pressed {"button_text":"stale button","callback_data":"sp:cc:8535c4fe","message_id":300,"name":"U7001","user_id":7001}
[0015] t=1797325381 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":300,"reply_markup":[],"text":"🧠 <b>Личность</b>\nОформление отменено: не было ответа. Ничего не списано и не запущено. Чтобы оформить заново, откройте /shop."}
[0016] t=1797325381 virtual_participant:callback_pressed {"button_text":"stale button","callback_data":"sp:nd:8535c4fe:3600","message_id":300,"name":"U7001","user_id":7001}
[0017] t=1797325381 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0018] t=1797325381 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1003,"name":"U7001","user_id":7001}
[0019] t=1797325381 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1003 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.\n\nОт'
[0020] t=1797325381 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0021] t=1797325381 check:verdict verdict=PASS
