# Virtual Telegram run vtsim-20261216T213439Z-shop-visual-shop-cfg359-tg-free-moderation-285754

- Scenario: shop-visual-shop-cfg359-tg-free-moderation
- Verdict: PASS
- Seed: 12
- Commit: e2bfc55062e5205d0af178674009fa4c14bc7921
- Checks: 1 (1 ok)

- Final virtual time: 1797456879

[0001] t=1797456879 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797456879 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"Покупатель","user_id":7001}
[0003] t=1797456879 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:3600","text":"Начать голосование"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\nСтоимость: Бесплатно\n\n<b>Условия действий:</b>\n• Мут — Бесплатно\n• Бан — Бесплатно\n• Удаление новых сообщений — Бесплатно\n• Запрет медиа — Бесплатно\n• Снятие мута — Бесплатно\n• Разбан — Бесплатно\n• Кик — Бесплатно\n• Удаление одного сообщения — Бесплатно\n• Снятие запрета медиа — Бесплатно\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0004] t=1797456879 virtual_participant:callback_pressed {"button_text":"Начать голосование","callback_data":"sp:start:moderation:3600","message_id":1001,"name":"Покупатель","user_id":7001}
[0005] t=1797456879 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='⚖️ <b>Модерация</b>\nНазовите участника (@username или именем в чате) л'
[0006] t=1797456879 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797456879 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:ic:98143b80:1a41942f6238","text":"Начать голосование"}],[{"data":"sp:ie:98143b80","text":"Изменить"}],[{"data":"sp:ix:98143b80","text":"Отмена"}]],"text":"Замутить @u5005 на 15 минут?\n\nБесплатно. Решает голосование."}
[0008] t=1797456879 virtual_participant:callback_pressed {"button_text":"Начать голосование","callback_data":"sp:ic:98143b80:1a41942f6238","message_id":1002,"name":"Покупатель","user_id":7001}
[0009] t=1797456879 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:st:1aae3dcd800f06fe6cfcde72489f07cc","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Запускаю голосование."}
[0010] t=1797456879 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=600 closes_at=1797457479
[0011] t=1797456879 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0012] t=1797456879 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0013] t=1797456879 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=301 text='🧠 <b>Личность</b>\nХарактер: Будь пиратом\nОбласть действия: эта беседа\n'
[0014] t=1797456879 virtual_participant:callback_pressed {"button_text":"Получить бесплатно","callback_data":"sp:c:5818185f:0:2cfa89ecec79","message_id":1005,"name":"Покупатель","user_id":8101}
[0015] t=1797456879 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:o:376f340246dbcc9731bc0ad692a0f4cf","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nЗапущено"}
[0016] t=1797456879 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=311 text='👤 <b>Аватар</b>\nПришлите изображение или ответьте на сообщение с карти'
[0017] t=1797456879 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1006,"reply_markup":[[{"data":"sp:c:b30ac0b0:0:937ae81bc26b","text":"Получить бесплатно"}],[{"data":"sp:bk:b30ac0b0","text":"← Назад"},{"data":"sp:e:b30ac0b0","text":"Изменить"}],[{"data":"sp:x:b30ac0b0","text":"Отмена"}]],"text":"👤 <b>Аватар</b>\nИзображение: выбрано\nОбласть действия: во всех чатах\nСрок: 15 минут\nСтоимость: Бесплатно\n\n⚠️ Изменение затронет все чаты, а не только эту беседу."}
[0018] t=1797456879 check:check telegram_free_moderation_natural_flow: expected=True actual=True OK
[0019] t=1797456879 check:verdict verdict=PASS
