# Virtual Telegram run vtsim-20261216T122048Z-lp-combined-tg-group-personality-member-reply-7fccad

- Scenario: lp-combined-tg-group-personality-member-reply
- Verdict: PASS
- Seed: 350
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 19 (19 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":100,"name":"Покупатель","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":null,"user_id":7001}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"Покупатель","user_id":7001}
[0004] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.\nЛич'
[0005] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797325200 virtual_participant:user_message {"message_id":210,"name":"Другой","reply_to_message_id":1002,"text":"привет","thread_id":null,"user_id":7002}
[0007] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Привет, иностранец.'
[0008] t=1797325200 virtual_participant:user_message {"message_id":201,"name":"Покупатель","reply_to_message_id":1002,"text":"Говори как спокойный экскурсовод по старым библиотекам.","thread_id":1002,"user_id":7001}
[0009] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:a2b8dbc2","text":"Да"}],[{"data":"sp:ce:a2b8dbc2","text":"Изменить"},{"data":"sp:cx:a2b8dbc2","text":"Отмена"}]],"text":"Меняем личность на эту?\nЛичность для Тестовая\nГовори как спокойный экскурсовод по старым библиотекам.\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0010] t=1797325200 virtual_participant:callback_pressed {"button_text":"Да","callback_data":"sp:cc:a2b8dbc2","message_id":1002,"name":"Покупатель","user_id":7001}
[0011] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:nd:a2b8dbc2:3600:p1","text":"1 час — 200 ⭐"},{"data":"sp:nd:a2b8dbc2:86400:p2","text":"1 день — 500 ⭐"}],[{"data":"sp:bk:a2b8dbc2","text":"← Назад"},{"data":"sp:x:a2b8dbc2","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nВыбери срок:\nВыбери тариф до 16.12 17:21\n\nСуть: Говори как спокойный экскурсовод по старым библиотекам.\n"}
[0012] t=1797325200 virtual_participant:callback_pressed {"button_text":"1 день — 500 ⭐","callback_data":"sp:nd:a2b8dbc2:86400:p2","message_id":1002,"name":"Покупатель","user_id":7001}
[0013] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:c:a2b8dbc2:500:ee9f9871d2e0","text":"Подтвердить и оплатить"}],[{"data":"sp:e:a2b8dbc2","text":"Изменить"},{"data":"sp:x:a2b8dbc2","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nХарактер: Говори как спокойный экскурсовод по старым библиотекам.\nЛичность для Тестовая\nОбласть действия: эта беседа\nСрок: Сутки · 1 день\nСтоимость: 500 ⭐\n\nПосле подтверждения личность изменится.\nОплата звёздами Telegram."}
[0014] t=1797325200 virtual_participant:callback_pressed {"button_text":"Подтвердить и оплатить","callback_data":"sp:c:a2b8dbc2:500:ee9f9871d2e0","message_id":1002,"name":"Покупатель","user_id":7001}
[0015] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:o:f773e5360c0e7d184e6620bdeff2a787","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0016] t=1797325200 check:check group-personality-member-reply.foreign_reply_not_captured: expected=True actual=True OK
[0017] t=1797325200 check:check group-personality-member-reply.foreign_writer_message_plain: expected=True actual=True OK
[0018] t=1797325200 check:check group-personality-member-reply.same_draft_pre_l1_once: expected=True actual=True OK
[0019] t=1797325200 check:check group-personality-member-reply.pre_l1_no_extra_l1_or_writer: expected=True actual=True OK
[0020] t=1797325200 check:check group-personality-member-reply.no_order_or_invoice_yet: expected=True actual=True OK
[0021] t=1797325200 check:check group-personality-member-reply.content_confirm_text: expected=True actual=True OK
[0022] t=1797325200 check:check group-personality-member-reply.content_confirm_buttons: expected=True actual=True OK
[0023] t=1797325200 check:check group-personality-member-reply.content_confirm_no_tokens: expected=True actual=True OK
[0024] t=1797325200 check:check group-personality-member-reply.duration_member_no_owner_label: expected=True actual=True OK
[0025] t=1797325200 check:check group-personality-member-reply.preview_real_price_500: expected=True actual=True OK
[0026] t=1797325200 check:check group-personality-member-reply.preview_member_payable: expected=True actual=True OK
[0027] t=1797325200 check:check group-personality-member-reply.preview_no_owner_free: expected=True actual=True OK
[0028] t=1797325200 check:check group-personality-member-reply.preview_no_duplicate_labels: expected=True actual=True OK
[0029] t=1797325200 check:check group-personality-member-reply.preview_no_tokens: expected=True actual=True OK
[0030] t=1797325200 check:check group-personality-member-reply.member_order_invoice: expected=True actual=True OK
[0031] t=1797325200 check:check group-personality-member-reply.member_invoice_500: expected=True actual=True OK
[0032] t=1797325200 check:check group-personality-member-reply.result_awaiting_payment: expected=True actual=True OK
[0033] t=1797325200 check:check group-personality-member-reply.result_no_tokens: expected=True actual=True OK
[0034] t=1797325200 check:check group-personality-member-reply.distinct_writer_vs_shop: expected=True actual=True OK
[0035] t=1797325200 check:verdict verdict=PASS
