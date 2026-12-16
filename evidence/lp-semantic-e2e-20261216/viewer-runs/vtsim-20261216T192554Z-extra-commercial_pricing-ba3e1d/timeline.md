# Virtual Telegram run vtsim-20261216T192554Z-extra-commercial_pricing-ba3e1d

- Scenario: extra-commercial_pricing
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 13 (10 ok)

- Final virtual time: 1797449154

[0001] t=1797449154 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797449154 virtual_participant:user_message {"message_id":201,"text":"/shop@adminbot","user_id":9001}
[0003] t=1797449154 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:1200","text":"20 минут — 200 ★"},{"data":"sp:start:moderation:3600","text":"1 час — 300 ★"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\n<b>Тарифы:</b>\n• 20 минут — 200 ★\n• 1 час — 300 ★\nЦена: от 200 ★\n\n<b>Условия действий:</b>\n• Мут — По тарифам\n• Бан — По тарифам\n• Удаление новых сообщений — По тарифам\n• Запрет медиа — По тарифам\n\nДля вас бесплатно\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0004] t=1797449154 virtual_participant:button_pressed {"data":"sp:p:moderation","message_id":1001,"user_id":9001}
[0005] t=1797449154 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0006] t=1797449154 virtual_participant:user_message {"message_id":202,"text":"/shop@adminbot","user_id":7001}
[0007] t=1797449154 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:start:moderation:1200","text":"20 минут — 200 ★"},{"data":"sp:start:moderation:3600","text":"1 час — 300 ★"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\n<b>Тарифы:</b>\n• 20 минут — 200 ★\n• 1 час — 300 ★\nЦена: от 200 ★\n\n<b>Условия действий:</b>\n• Мут — По тарифам\n• Бан — По тарифам\n• Удаление новых сообщений — По тарифам\n• Запрет медиа — По тарифам\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0008] t=1797449154 virtual_participant:button_pressed {"data":"sp:p:moderation","message_id":1002,"user_id":7001}
[0009] t=1797449154 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:start:personality:0","text":"🧠 Личность"},{"data":"sp:p:moderation","text":"⚖️ Модерация"}],[{"data":"sp:p:avatar","text":"👤 Аватар"},{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер, поручить мне что-нибудь или предложить действие в отношении участника чата.\nВыбери услугу и опиши, чего хочешь. Перед запуском покажу условия и стоимость; если каких-то данных не хватает, уточню.\n\nСейчас нет активных услуг.\n"}
[0010] t=1797449154 virtual_participant:user_message {"message_id":203,"text":"/shop@adminbot","user_id":7001}
[0011] t=1797449154 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1002 text='@irina_test, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я долж'
[0012] t=1797449154 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0013] t=1797449154 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1002,"user_id":7001}
[0014] t=1797449154 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Кратко и точно - понял, Ирина'
[0015] t=1797449154 virtual_participant:user_message {"message_id":204,"text":"Будь кратким и точным экспертом.","user_id":7001}
[0016] t=1797449154 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1003,"reply_markup":[],"text":"Оформление отменено."}
[0017] t=1797449154 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0018] t=1797449154 virtual_participant:button_pressed {"data":"sp:x:ae0c55fb","message_id":1003,"user_id":7001}
[0019] t=1797449154 check:check commercial_pricing:disabled_task_hidden_from_owner_home: expected=True actual=True OK
[0020] t=1797449154 check:check commercial_pricing:personality_vote_disabled_hidden: expected=True actual=True OK
[0021] t=1797449154 check:check commercial_pricing:owner_moderation_card_public_tariffs: expected=True actual=True OK
[0022] t=1797449154 check:check commercial_pricing:owner_moderation_card_personal_free: expected=True actual=True OK
[0023] t=1797449154 check:check commercial_pricing:avatar_inherits_global_price_80: expected=True actual=False MISMATCH
[0024] t=1797449154 check:check commercial_pricing:disabled_task_hidden_from_member_home: expected=True actual=True OK
[0025] t=1797449154 check:check commercial_pricing:member_moderation_card_public_tariffs: expected=True actual=True OK
[0026] t=1797449154 check:check commercial_pricing:member_moderation_card_no_owner_privilege: expected=False actual=False OK
[0027] t=1797449154 check:check commercial_pricing:member_personality_checkout_started: expected='awaiting_description' actual='awaiting_description' OK
[0028] t=1797449154 check:check commercial_pricing:chat_override_personality_price_55: expected=True actual=False MISMATCH
[0029] t=1797449154 check:check commercial_pricing:member_preview_no_owner_free: expected=False actual=False OK
[0030] t=1797449154 check:check commercial_pricing:member_preview_paid_cta: expected=True actual=False MISMATCH
[0031] t=1797449154 check:check commercial_pricing:member_cancel_leaves_no_order_invoice: expected=(0, 0) actual=(0, 0) OK
[0032] t=1797449154 check:verdict verdict=FAIL
[0033] t=1797449154 check:verdict verdict=FAIL
