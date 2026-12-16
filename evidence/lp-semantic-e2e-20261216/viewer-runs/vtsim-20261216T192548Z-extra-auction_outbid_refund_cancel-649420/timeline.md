# Virtual Telegram run vtsim-20261216T192548Z-extra-auction_outbid_refund_cancel-649420

- Scenario: extra-auction_outbid_refund_cancel
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 10 (6 ok)

- Final virtual time: 1797449148

[0001] t=1797449148 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797449148 virtual_participant:user_message {"message_id":201,"text":"/shop@adminbot","user_id":7001}
[0003] t=1797449148 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0004] t=1797449148 virtual_participant:button_pressed {"data":"sp:per","message_id":1001,"user_id":7001}
[0005] t=1797449148 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='@irina_test, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я долж'
[0006] t=1797449148 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797449148 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1001,"user_id":7001}
[0008] t=1797449148 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:3fff0a04","text":"Да"}],[{"data":"sp:ce:3fff0a04","text":"Изменить"},{"data":"sp:cx:3fff0a04","text":"Отмена"}]],"text":"Меняем личность на эту?\nЛичность для Виртуальная тестовая\nвесёлый пират: шутит, говорит дерзко и уверенно\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0009] t=1797449148 virtual_participant:user_message {"message_id":202,"text":"Ты весёлый пират: шути, говори дерзко и уверенно.","user_id":7001}
[0010] t=1797449148 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:nd:3fff0a04:86400","text":"1 день — 10 ★"}],[{"data":"sp:bk:3fff0a04","text":"← Назад"},{"data":"sp:x:3fff0a04","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nВыбери срок:\nВыбери тариф до 17.12 00:26\n\nСуть: весёлый пират: шутит, говорит дерзко и уверенно\n"}
[0011] t=1797449148 virtual_participant:button_pressed {"data":"sp:cc:3fff0a04","message_id":1002,"user_id":7001}
[0012] t=1797449148 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:c:3fff0a04:10:424299280bab","text":"Подтвердить и оплатить"}],[{"data":"sp:e:3fff0a04","text":"Изменить"},{"data":"sp:x:3fff0a04","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nХарактер: весёлый пират: шутит, говорит дерзко и уверенно\nЛичность для Виртуальная тестовая\nОбласть действия: эта беседа\nСрок: 1 день\nСтоимость: 10 ★\n\nПосле подтверждения личность изменится.\nОплата звёздами Telegram."}
[0013] t=1797449148 virtual_participant:button_pressed {"data":"sp:nd:3fff0a04:86400","message_id":1002,"user_id":7001}
[0014] t=1797449148 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:o:6c7451ec9b7b7e7308efff7bee1d9713","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0015] t=1797449148 virtual_participant:button_pressed {"data":"sp:c:3fff0a04:10:424299280bab","message_id":1002,"user_id":7001}
[0016] t=1797449148 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0017] t=1797449148 virtual_participant:user_message {"message_id":203,"text":"/shop@adminbot","user_id":7002}
[0018] t=1797449148 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0019] t=1797449148 virtual_participant:button_pressed {"data":"sp:per","message_id":1004,"user_id":7002}
[0020] t=1797449148 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=1004 text='@oleg_test, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я долже'
[0021] t=1797449148 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0022] t=1797449148 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1004,"user_id":7002}
[0023] t=1797449148 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Не получилось использовать этот ответ. Напиши обычным сообщением, каки'
[0024] t=1797449148 virtual_participant:user_message {"message_id":204,"text":"Ты спокойный робот-библиотекарь: отвечай точно и сухо.","user_id":7002}
[0025] t=1797449148 check:check auction_outbid_refund_cancel:isolated_claims_schema_ready: expected=() actual=() OK
[0026] t=1797449148 check:check auction_outbid_refund_cancel:first_natural_purchase_ok: expected=True actual=True OK
[0027] t=1797449148 check:check auction_outbid_refund_cancel:first_invoice_amount_10: expected=10 actual=10 OK
[0028] t=1797449148 check:check auction_outbid_refund_cancel:first_order_delivered: expected='delivered' actual='delivered' OK
[0029] t=1797449148 check:check auction_outbid_refund_cancel:first_personality_applied: expected=True actual=True OK
[0030] t=1797449148 check:check auction_outbid_refund_cancel:first_claim_held_by_order: expected=(1, '6c7451ec9b7b7e7308efff7bee1d9713') actual=(1, '6c7451ec9b7b7e7308efff7bee1d9713') OK
[0031] t=1797449148 check:check auction_outbid_refund_cancel:outbid_natural_purchase_ok: expected=True actual=False MISMATCH
[0032] t=1797449148 check:check auction_outbid_refund_cancel:outbid_preview_shows_replacement_price_20: expected=True actual=False MISMATCH
[0033] t=1797449148 check:check auction_outbid_refund_cancel:outbid_invoice_amount_20: expected=20 actual=None MISMATCH
[0034] t=1797449148 check:check auction_outbid_refund_cancel:outbid_order_delivered: expected='delivered' actual=None MISMATCH
[0035] t=1797449148 check:verdict verdict=FAIL
[0036] t=1797449148 check:verdict verdict=FAIL
