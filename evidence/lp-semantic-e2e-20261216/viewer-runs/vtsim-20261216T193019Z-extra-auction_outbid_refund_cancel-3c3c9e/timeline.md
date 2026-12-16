# Virtual Telegram run vtsim-20261216T193019Z-extra-auction_outbid_refund_cancel-3c3c9e

- Scenario: extra-auction_outbid_refund_cancel
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 25 (25 ok)

- Final virtual time: 1797449419

[0001] t=1797449419 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797449419 virtual_participant:user_message {"message_id":201,"text":"/shop@adminbot","user_id":7001}
[0003] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0004] t=1797449419 virtual_participant:button_pressed {"data":"sp:per","message_id":1001,"user_id":7001}
[0005] t=1797449419 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='@irina_test, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я долж'
[0006] t=1797449419 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797449419 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1001,"user_id":7001}
[0008] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:ba67293e","text":"Да"}],[{"data":"sp:ce:ba67293e","text":"Изменить"},{"data":"sp:cx:ba67293e","text":"Отмена"}]],"text":"Меняем личность на эту?\nЛичность для Виртуальная тестовая\nВесёлый пират: шутит, говорит дерзко и уверенно\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0009] t=1797449419 virtual_participant:user_message {"message_id":202,"text":"Ты весёлый пират: шути, говори дерзко и уверенно.","user_id":7001}
[0010] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:nd:ba67293e:86400","text":"1 день — 10 ★"}],[{"data":"sp:bk:ba67293e","text":"← Назад"},{"data":"sp:x:ba67293e","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nВыбери срок:\nВыбери тариф до 17.12 00:30\n\nСуть: Весёлый пират: шутит, говорит дерзко и уверенно\n"}
[0011] t=1797449419 virtual_participant:button_pressed {"data":"sp:cc:ba67293e","message_id":1002,"user_id":7001}
[0012] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:c:ba67293e:10:d53672839c5b","text":"Подтвердить и оплатить"}],[{"data":"sp:e:ba67293e","text":"Изменить"},{"data":"sp:x:ba67293e","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nХарактер: Весёлый пират: шутит, говорит дерзко и уверенно\nЛичность для Виртуальная тестовая\nОбласть действия: эта беседа\nСрок: 1 день\nСтоимость: 10 ★\n\nПосле подтверждения личность изменится.\nОплата звёздами Telegram."}
[0013] t=1797449419 virtual_participant:button_pressed {"data":"sp:nd:ba67293e:86400","message_id":1002,"user_id":7001}
[0014] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:o:cb640838a201e7f9975d30de95a43149","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0015] t=1797449419 virtual_participant:button_pressed {"data":"sp:c:ba67293e:10:d53672839c5b","message_id":1002,"user_id":7001}
[0016] t=1797449419 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0017] t=1797449419 virtual_participant:user_message {"message_id":203,"text":"/shop@adminbot","user_id":7002}
[0018] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0019] t=1797449419 virtual_participant:button_pressed {"data":"sp:per","message_id":1004,"user_id":7002}
[0020] t=1797449419 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=1004 text='@oleg_test, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я долже'
[0021] t=1797449419 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0022] t=1797449419 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1004,"user_id":7002}
[0023] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:cc:42cf5e21","text":"Да"}],[{"data":"sp:ce:42cf5e21","text":"Изменить"},{"data":"sp:cx:42cf5e21","text":"Отмена"}]],"text":"Меняем личность на эту?\nЛичность для Виртуальная тестовая\nМудрый старый библиотекарь: говорит неспешно, с сухим юмором\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0024] t=1797449419 virtual_participant:user_message {"message_id":204,"text":"Притворись мудрым старым библиотекарем: говори неспешно и с сухим юмором.","user_id":7002}
[0025] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:nd:42cf5e21:86400","text":"1 день — 20 ★"}],[{"data":"sp:bk:42cf5e21","text":"← Назад"},{"data":"sp:x:42cf5e21","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nВыбери срок:\nВыбери тариф до 17.12 00:30\n\nСуть: Мудрый старый библиотекарь: говорит неспешно, с сухим юмором\n"}
[0026] t=1797449419 virtual_participant:button_pressed {"data":"sp:cc:42cf5e21","message_id":1005,"user_id":7002}
[0027] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:c:42cf5e21:20:b014f5b404de","text":"Подтвердить и оплатить"}],[{"data":"sp:e:42cf5e21","text":"Изменить"},{"data":"sp:x:42cf5e21","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nХарактер: Мудрый старый библиотекарь: говорит неспешно, с сухим юмором\nЛичность для Виртуальная тестовая\nОбласть действия: эта беседа\nСрок: 1 день\nСтоимость: 20 ★\n\nПосле подтверждения личность изменится.\nОплата звёздами Telegram.\n\nСейчас действует: другой участник.\nОсталось: 23 ч 59 мин.\nТекущая ставка: 10 ★.\nСтоимость перебития: 20 ★.\nДействующая услуга прекратится, когда запустится новая.\nЕсли оплата прежней услуги подтверждена, при досрочной замене её покупателю оформят полный возврат Stars."}
[0028] t=1797449419 virtual_participant:button_pressed {"data":"sp:nd:42cf5e21:86400","message_id":1005,"user_id":7002}
[0029] t=1797449419 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:o:dffb7bad9beee498da88b09c1f6f7c2e","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nОжидаю оплату.\nСчёт отправлен в этот чат — оплатите его звёздами Telegram. После подтверждения оплаты заказ запустится автоматически."}
[0030] t=1797449419 virtual_participant:button_pressed {"data":"sp:c:42cf5e21:20:b014f5b404de","message_id":1005,"user_id":7002}
[0031] t=1797449419 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0032] t=1797449419 virtual_participant:user_message {"message_id":205,"text":"/shop@adminbot","user_id":7002}
[0033] t=1797449419 virtual_telegram:message_sent chat=7002 msg=1008 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Личность</b> — Мудрый старый библиот'
[0034] t=1797449419 virtual_participant:button_pressed {"data":"sp:active","message_id":1007,"user_id":7002}
[0035] t=1797449419 virtual_telegram:message_edited {"chat_id":7002,"message_id":1008,"reply_markup":[],"text":"⏳ <b>Мои активные услуги</b>\nАктивных услуг пока нет."}
[0036] t=1797449419 virtual_participant:button_pressed {"data":"sp:oc:dffb7bad9beee498da88b09c1f6f7c2e","message_id":1008,"user_id":7002}
[0037] t=1797449419 check:check auction_outbid_refund_cancel:isolated_claims_schema_ready: expected=() actual=() OK
[0038] t=1797449419 check:check auction_outbid_refund_cancel:first_natural_purchase_ok: expected=True actual=True OK
[0039] t=1797449419 check:check auction_outbid_refund_cancel:first_invoice_amount_10: expected=10 actual=10 OK
[0040] t=1797449419 check:check auction_outbid_refund_cancel:first_order_delivered: expected='delivered' actual='delivered' OK
[0041] t=1797449419 check:check auction_outbid_refund_cancel:first_personality_applied: expected=True actual=True OK
[0042] t=1797449419 check:check auction_outbid_refund_cancel:first_claim_held_by_order: expected=(1, 'cb640838a201e7f9975d30de95a43149') actual=(1, 'cb640838a201e7f9975d30de95a43149') OK
[0043] t=1797449419 check:check auction_outbid_refund_cancel:outbid_natural_purchase_ok: expected=True actual=True OK
[0044] t=1797449419 check:check auction_outbid_refund_cancel:outbid_preview_shows_replacement_price_20: expected=True actual=True OK
[0045] t=1797449419 check:check auction_outbid_refund_cancel:outbid_invoice_amount_20: expected=20 actual=20 OK
[0046] t=1797449419 check:check auction_outbid_refund_cancel:outbid_order_delivered: expected='delivered' actual='delivered' OK
[0047] t=1797449419 check:check auction_outbid_refund_cancel:replacement_row_created_once: expected=1 actual=1 OK
[0048] t=1797449419 check:check auction_outbid_refund_cancel:replacement_displaces_first_order: expected='cb640838a201e7f9975d30de95a43149' actual='cb640838a201e7f9975d30de95a43149' OK
[0049] t=1797449419 check:check auction_outbid_refund_cancel:replacement_refund_queued_after_effect: expected=True actual=True OK
[0050] t=1797449419 check:check auction_outbid_refund_cancel:refund_api_called_once_for_first: expected=1 actual=1 OK
[0051] t=1797449419 check:check auction_outbid_refund_cancel:refund_charge_is_first_not_second: expected='auction-charge-a' actual='auction-charge-a' OK
[0052] t=1797449419 check:check auction_outbid_refund_cancel:refund_outbox_empty_after_confirm: expected=[] actual=[] OK
[0053] t=1797449419 check:check auction_outbid_refund_cancel:first_order_refund_confirmed: expected=True actual=True OK
[0054] t=1797449419 check:check auction_outbid_refund_cancel:second_order_not_refunded: expected=False actual=False OK
[0055] t=1797449419 check:check auction_outbid_refund_cancel:second_personality_applied: expected=True actual=True OK
[0056] t=1797449419 check:check auction_outbid_refund_cancel:active_services_button_opened: expected=True actual=True OK
[0057] t=1797449419 check:check auction_outbid_refund_cancel:active_surface_lists_live_personality: expected=True actual=True OK
[0058] t=1797449419 check:check auction_outbid_refund_cancel:active_surface_has_deadline_and_left: expected=True actual=True OK
[0059] t=1797449419 check:check auction_outbid_refund_cancel:active_surface_has_order_bound_stop: expected=True actual=True OK
[0060] t=1797449419 check:check auction_outbid_refund_cancel:stop_button_cancels_active_session: expected=True actual=True OK
[0061] t=1797449419 check:check auction_outbid_refund_cancel:stop_restores_base_personality: expected=True actual=True OK
[0062] t=1797449419 check:verdict verdict=PASS
[0063] t=1797449419 check:verdict verdict=PASS
