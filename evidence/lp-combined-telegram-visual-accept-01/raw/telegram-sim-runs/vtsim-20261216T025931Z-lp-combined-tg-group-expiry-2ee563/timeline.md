# Virtual Telegram run vtsim-20261216T025931Z-lp-combined-tg-group-expiry-2ee563

- Scenario: lp-combined-tg-group-expiry
- Verdict: PASS
- Seed: 350
- Commit: 07235661b729fe23d00f59b62b5f6c1907ed57d8
- Checks: 7 (7 ok)

- Final virtual time: 1797325231

[0001] t=1797325200 virtual_participant:user_message {"message_id":100,"name":"Покупатель","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":null,"user_id":7001}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"Покупатель","user_id":7001}
[0004] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.\nЛич'
[0005] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797325200 virtual_participant:user_message {"message_id":260,"name":"Покупатель","reply_to_message_id":null,"text":"После окна: стань спокойным радиоведущим.","thread_id":null,"user_id":7001}
[0007] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:0092ae4a","text":"Да"}],[{"data":"sp:ce:0092ae4a","text":"Изменить"},{"data":"sp:cx:0092ae4a","text":"Отмена"}]],"text":"Меняем личность на эту?\nЛичность для Тестовая\nПосле окна: стань спокойным радиоведущим.\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0008] t=1797325200 virtual_participant:callback_pressed {"button_text":"Да","callback_data":"sp:cc:0092ae4a","message_id":1002,"name":"Покупатель","user_id":7001}
[0009] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:nd:0092ae4a:3600:p1","text":"1 час — 200 ⭐"},{"data":"sp:nd:0092ae4a:86400:p2","text":"1 день — 500 ⭐"}],[{"data":"sp:bk:0092ae4a","text":"← Назад"},{"data":"sp:x:0092ae4a","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nВыбери срок:\nВыбери тариф до 15.12 14:00\n\nСуть: После окна: стань спокойным радиоведущим.\n"}
[0010] t=1797325231 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0011] t=1797325231 scheduled_maintenance:expiry_sweep {"deferred":0,"done":0,"drafts":0,"expired":1,"panels":0,"retired":0,"retried":0,"stale":0,"tiers":0,"timed_out":0,"windows":0}
[0012] t=1797325231 virtual_participant:callback_pressed {"button_text":"Подтвердить и оплатить (устаревшая)","callback_data":"sp:c:0092ae4a:0:stale","message_id":1002,"name":"Покупатель","user_id":7001}
[0013] t=1797325231 virtual_participant:user_message {"message_id":500,"name":"Покупатель","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":null,"user_id":7001}
[0014] t=1797325231 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0015] t=1797325231 virtual_participant:callback_pressed {"button_text":"Продолжить оформление","callback_data":"sp:r:0092ae4a","message_id":1003,"name":"Покупатель","user_id":7001}
[0016] t=1797325231 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1001 text='Меняем личность на эту?\nЛичность для Тестовая\nПосле окна: стань спокой'
[0017] t=1797325231 check:check group-expiry.awaiting_duration_deadline: expected=True actual=True OK
[0018] t=1797325231 check:check group-expiry.tariff_expired_state: expected=True actual=True OK
[0019] t=1797325231 check:check group-expiry.expiry_no_order_invoice: expected=True actual=True OK
[0020] t=1797325231 check:check group-expiry.stale_confirm_rejected: expected=True actual=True OK
[0021] t=1797325231 check:check group-expiry.resume_button_visible: expected=True actual=True OK
[0022] t=1797325231 check:check group-expiry.preserved_description_restored: expected=True actual=True OK
[0023] t=1797325231 check:check group-expiry.restored_no_tokens: expected=True actual=True OK
[0024] t=1797325231 check:verdict verdict=PASS
