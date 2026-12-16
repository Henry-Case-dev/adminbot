# Virtual Telegram run vtsim-20261216T025953Z-lp-combined-tg-shop-telegram-checkout-clarify-172962

- Scenario: lp-combined-tg-shop-telegram-checkout-clarify
- Verdict: PASS
- Seed: 1234
- Commit: d04d56a435767df12dfc498ef97bf93f7f748251
- Checks: 23 (23 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.\n\nОт'
[0004] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0005] t=1797325200 virtual_participant:user_message {"name":"U7001","text":"Строгий экскурсовод с сухим юмором","user_id":7001}
[0006] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:a09d7649","text":"Да"}],[{"data":"sp:ce:a09d7649","text":"Изменить"},{"data":"sp:cx:a09d7649","text":"Отмена"}]],"text":"Меняем личность на эту?\nСтрогий экскурсовод с сухим юмором\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0007] t=1797325200 virtual_participant:callback_pressed {"button_text":"Да","callback_data":"sp:cc:a09d7649","message_id":1002,"name":"U7001","user_id":7001}
[0008] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:nd:a09d7649:3600:p1","text":"1 час — 20 ⭐"},{"data":"sp:nd:a09d7649:86400:p2","text":"1 день — 200 ⭐"}],[{"data":"sp:bk:a09d7649","text":"← Назад"},{"data":"sp:x:a09d7649","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nВыбери срок:\nВыбери тариф до 15.12 14:00\n\nСуть: Строгий экскурсовод с сухим юмором\n"}
[0009] t=1797325200 virtual_participant:callback_pressed {"button_text":"1 час — 20 ⭐","callback_data":"sp:nd:a09d7649:3600:p1","message_id":1002,"name":"U7001","user_id":7001}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:c:a09d7649:20:73e57de9a9a6","text":"Подтвердить и оплатить"}],[{"data":"sp:e:a09d7649","text":"Изменить"},{"data":"sp:x:a09d7649","text":"Отмена"}]],"text":"🧠 <b>Личность</b>\nХарактер: Строгий экскурсовод с сухим юмором\nОбласть действия: эта беседа\nСрок: 1 час\nСтоимость: 20 ⭐\n\nПосле подтверждения личность изменится.\nОплата звёздами Telegram."}
[0011] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0012] t=1797325200 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1003,"name":"U7001","user_id":7001}
[0013] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1003,"reply_markup":[[{"data":"sp:start:moderation:3600","text":"Час · 1 час — 111 ⭐"},{"data":"sp:start:moderation:86400","text":"День · 1 день — 555 ⭐"}],[{"data":"sp:start:moderation:604800","text":"Неделя · 7 дней — 777 ⭐"},{"data":"sp:start:moderation:0:s4","text":"бессрочно — 3333 ⭐"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\n<b>Тарифы:</b>\n• Час · 1 час — 111 ⭐\n• День · 1 день — 555 ⭐\n• Неделя · 7 дней — 777 ⭐\n• бессрочно — 3333 ⭐\nЦена: от 111 ⭐\n\n<b>Условия действий:</b>\n• Мут — Бесплатно до 1 дня, далее по тарифам\n• Бан — По тарифам\n• Запрет медиа — Бесплатно до 3 дней, далее по тарифам\n• Снятие мута — Бесплатно\n• Разбан — 321 ⭐\n• Кик — Бесплатно\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0014] t=1797325200 virtual_participant:callback_pressed {"button_text":"Час · 1 час — 111 ⭐","callback_data":"sp:start:moderation:3600","message_id":1003,"name":"U7001","user_id":7001}
[0015] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0016] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1003 text='⚖️ <b>Модерация</b>\nНазовите участника (@username или именем в чате) л'
[0017] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0018] t=1797325200 virtual_participant:user_message {"name":"U7001","text":"Замутить его (reply to participant)","user_id":7001}
[0019] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:ifd:6805ebc1:3600:s1","text":"1 час — Бесплатно"},{"data":"sp:ifd:6805ebc1:86400:s2","text":"1 день — Бесплатно"}],[{"data":"sp:ifd:6805ebc1:604800:s3","text":"7 дней — 777 ⭐"},{"data":"sp:ifd:6805ebc1:0:s4","text":"бессрочно — 3333 ⭐"}],[{"data":"sp:bk:6805ebc1","text":"← Назад"},{"data":"sp:ix:6805ebc1","text":"Отмена"}]],"text":"На какой срок? На какой срок? Например: «на день» или «на 2 часа».\n\nВыберите срок кнопкой или назовите его ответом."}
[0020] t=1797325200 virtual_participant:user_message {"name":"U7001","text":"на час","user_id":7001}
[0021] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:ic:6805ebc1:1afde6817349","text":"Начать голосование"}],[{"data":"sp:ie:6805ebc1","text":"Изменить"}],[{"data":"sp:ix:6805ebc1","text":"Отмена"}]],"text":"Замутить @u5005 на 1 час?\n\nБесплатно. Решает голосование."}
[0022] t=1797325200 check:check telegram-checkout-clarify.personality_prompt_expected_input: expected=True actual=True OK
[0023] t=1797325200 check:check telegram-checkout-clarify.personality_prompt_no_charge: expected=True actual=True OK
[0024] t=1797325200 check:check telegram-checkout-clarify.content_confirm_known_data: expected=True actual=True OK
[0025] t=1797325200 check:check telegram-checkout-clarify.content_confirm_next_press_not_execute: expected=True actual=True OK
[0026] t=1797325200 check:check telegram-checkout-clarify.content_confirm_buttons: expected=True actual=True OK
[0027] t=1797325200 check:check telegram-checkout-clarify.content_confirm_yes_callback: expected=True actual=True OK
[0028] t=1797325200 check:check telegram-checkout-clarify.duration_card_asks_term: expected=True actual=True OK
[0029] t=1797325200 check:check telegram-checkout-clarify.duration_card_back_cancel: expected=True actual=True OK
[0030] t=1797325200 check:check telegram-checkout-clarify.duration_card_no_tokens: expected=True actual=True OK
[0031] t=1797325200 check:check telegram-checkout-clarify.duration_card_has_term_buttons: expected=True actual=True OK
[0032] t=1797325200 check:check telegram-checkout-clarify.personality_preview_final_cost: expected=True actual=True OK
[0033] t=1797325200 check:check telegram-checkout-clarify.personality_preview_confirm_cancel: expected=True actual=True OK
[0034] t=1797325200 check:check telegram-checkout-clarify.personality_preview_no_tokens: expected=True actual=True OK
[0035] t=1797325200 check:check telegram-checkout-clarify.moderation_card_start_callback: expected=True actual=True OK
[0036] t=1797325200 check:check telegram-checkout-clarify.moderation_prompt_hint: expected=True actual=True OK
[0037] t=1797325200 check:check telegram-checkout-clarify.moderation_clarification_question: expected=True actual=True OK
[0038] t=1797325200 check:check telegram-checkout-clarify.moderation_clarification_expected_input: expected=True actual=True OK
[0039] t=1797325200 check:check telegram-checkout-clarify.moderation_clarification_no_order: expected=True actual=True OK
[0040] t=1797325200 check:check telegram-checkout-clarify.moderation_preview_conditions: expected=True actual=True OK
[0041] t=1797325200 check:check telegram-checkout-clarify.moderation_preview_cost_and_vote: expected=True actual=True OK
[0042] t=1797325200 check:check telegram-checkout-clarify.moderation_preview_no_tokens: expected=True actual=True OK
[0043] t=1797325200 check:check telegram-checkout-clarify.moderation_preview_no_internal_status: expected=True actual=True OK
[0044] t=1797325200 check:check telegram-checkout-clarify.moderation_preview_no_order_yet: expected=True actual=True OK
[0045] t=1797325200 check:verdict verdict=PASS
