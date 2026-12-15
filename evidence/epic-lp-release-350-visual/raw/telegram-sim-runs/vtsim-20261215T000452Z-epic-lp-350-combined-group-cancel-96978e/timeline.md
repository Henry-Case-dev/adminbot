# Virtual Telegram run vtsim-20261215T000452Z-epic-lp-350-combined-group-cancel-96978e

- Scenario: epic-lp-350-combined-group-cancel
- Verdict: PASS
- Seed: 350
- Commit: 960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d
- Checks: 4 (4 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":100,"name":"Покупатель","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":null,"user_id":7001}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nПокупки и поручения в этой беседе.\n\nСейчас'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"Покупатель","user_id":7001}
[0004] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.'
[0005] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797325200 virtual_participant:user_message {"message_id":250,"name":"Покупатель","reply_to_message_id":null,"text":"Говори как спокойный экскурсовод по старым библиотекам.","thread_id":null,"user_id":7001}
[0007] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:ff223f90","text":"Да"}],[{"data":"sp:ce:ff223f90","text":"Изменить"},{"data":"sp:cx:ff223f90","text":"Отмена"}]],"text":"Меняем личность на эту?\nЛичность для Тестовая\nГовори как спокойный экскурсовод по старым библиотекам.\nВсё верно?"}
[0008] t=1797325200 virtual_participant:callback_pressed {"button_text":"Да","callback_data":"sp:cc:ff223f90","message_id":1002,"name":"Покупатель","user_id":7001}
[0009] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:nd:ff223f90:3600:p1","text":"1 час — 200 ⭐"},{"data":"sp:nd:ff223f90:86400:p2","text":"1 день — 500 ⭐"}],[{"data":"sp:bk:ff223f90","text":"← Назад"},{"data":"sp:x:ff223f90","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nВыбери срок:\nВыбери тариф до 15.12 00:05\n\nСуть: Говори как спокойный экскурсовод по старым библиотекам.\n"}
[0010] t=1797325200 virtual_participant:callback_pressed {"button_text":"1 день — 500 ⭐","callback_data":"sp:nd:ff223f90:86400:p2","message_id":1002,"name":"Покупатель","user_id":7001}
[0011] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:c:ff223f90:500:ee9f9871d2e0","text":"Подтвердить и оплатить"}],[{"data":"sp:e:ff223f90","text":"Изменить"},{"data":"sp:x:ff223f90","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nХарактер: Говори как спокойный экскурсовод по старым библиотекам.\nЛичность для Тестовая\nОбласть действия: эта беседа\nСрок: Сутки · 1 день\nСтоимость: 500 ⭐\n\nПосле подтверждения личность изменится.\nОплата звёздами Telegram."}
[0012] t=1797325200 virtual_participant:callback_pressed {"button_text":"Отмена","callback_data":"sp:x:ff223f90","message_id":1002,"name":"Покупатель","user_id":7001}
[0013] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[],"text":"Оформление отменено."}
[0014] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0015] t=1797325200 check:check group-cancel.preview_has_cancel: expected=True actual=True OK
[0016] t=1797325200 check:check group-cancel.cancelled_text_shown: expected=True actual=True OK
[0017] t=1797325200 check:check group-cancel.no_order_invoice: expected=True actual=True OK
[0018] t=1797325200 check:check group-cancel.cancel_no_tokens: expected=True actual=True OK
[0019] t=1797325200 check:verdict verdict=PASS
