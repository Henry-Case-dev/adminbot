# Virtual Telegram run vtsim-20261216T200513Z-shop-visual-shop-cfg359-tg-free-moderation-247941

- Scenario: shop-visual-shop-cfg359-tg-free-moderation
- Verdict: PASS
- Seed: 12
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 1 (1 ok)

- Final virtual time: 1797451513

[0001] t=1797451513 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797451513 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"Покупатель","user_id":7001}
[0003] t=1797451513 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:3600","text":"Начать голосование"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\nСтоимость: Бесплатно\n\n<b>Условия действий:</b>\n• Мут — Бесплатно\n• Бан — Бесплатно\n• Удаление новых сообщений — Бесплатно\n• Запрет медиа — Бесплатно\n• Снятие мута — Бесплатно\n• Разбан — Бесплатно\n• Кик — Бесплатно\n• Удаление одного сообщения — Бесплатно\n• Снятие запрета медиа — Бесплатно\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0004] t=1797451513 virtual_participant:callback_pressed {"button_text":"Начать голосование","callback_data":"sp:start:moderation:3600","message_id":1001,"name":"Покупатель","user_id":7001}
[0005] t=1797451513 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='⚖️ <b>Модерация</b>\nНазовите участника (@username или именем в чате) л'
[0006] t=1797451513 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797451513 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:ic:5defb0a0:1a41942f6238","text":"Начать голосование"}],[{"data":"sp:ie:5defb0a0","text":"Изменить"}],[{"data":"sp:ix:5defb0a0","text":"Отмена"}]],"text":"Замутить @u5005 на 15 минут?\n\nБесплатно. Решает голосование."}
[0008] t=1797451513 virtual_participant:callback_pressed {"button_text":"Начать голосование","callback_data":"sp:ic:5defb0a0:1a41942f6238","message_id":1002,"name":"Покупатель","user_id":7001}
[0009] t=1797451513 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:st:66577814a3005cc44ee756f503a57d05","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Запускаю голосование."}
[0010] t=1797451513 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=600 closes_at=1797452113
[0011] t=1797451513 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0012] t=1797451513 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0013] t=1797451513 check:check telegram_free_moderation_natural_flow: expected=True actual=True OK
[0014] t=1797451513 check:verdict verdict=PASS
