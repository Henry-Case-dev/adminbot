# Virtual Telegram run vtsim-20261216T105602Z-lp-combined-tg-shop-telegram-main-nested-177939

- Scenario: lp-combined-tg-shop-telegram-main-nested
- Verdict: PASS
- Seed: 1234
- Commit: fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2
- Checks: 71 (71 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:per","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0004] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер, поручить мне что-нибудь или предложить действие в отношении участника чата.\nВыбери услугу и опиши, чего хочешь. Перед запуском покажу условия и стоимость; если каких-то данных не хватает, уточню.\n\nСейчас нет активных услуг.\n"}
[0005] t=1797325200 virtual_participant:callback_pressed {"button_text":"📋 Поручения","callback_data":"sp:p:task","message_id":1001,"name":"U7001","user_id":7001}
[0006] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:task:0","text":"Оформить — 500 ⭐"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"📋 <b>Дать поручение</b>\nМожешь попросить меня выполнить разовое действие, работать по расписанию или реагировать на события в чате.\nНапример: напомнить о встрече; присылать подборку по утрам; ответить участнику на условие; выполнить цепочку действий с фотографией. Это лишь примеры — можно описать своими словами.\n\n<b>Тарифы:</b>\n• разово — 500 ⭐\n\n<b>Как оформить:</b> Опиши задачу обычными словами: что сделать, когда и до какого момента."}
[0007] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер, поручить мне что-нибудь или предложить действие в отношении участника чата.\nВыбери услугу и опиши, чего хочешь. Перед запуском покажу условия и стоимость; если каких-то данных не хватает, уточню.\n\nСейчас нет активных услуг.\n"}
[0008] t=1797325200 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"U7001","user_id":7001}
[0009] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:3600","text":"Час · 1 час — 111 ⭐"},{"data":"sp:start:moderation:86400","text":"День · 1 день — 555 ⭐"}],[{"data":"sp:start:moderation:604800","text":"Неделя · 7 дней — 777 ⭐"},{"data":"sp:start:moderation:0:s4","text":"бессрочно — 3333 ⭐"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\nПредложи действие в отношении участника: например, мут, бан или ограничение медиа. После оформления участники чата проголосуют, применять ли его.\nНапример: замутить на час; запретить отправлять медиа; удалить одно сообщение; снять ограничение. Это лишь примеры — можно описать своими словами.\n\n<b>Тарифы:</b>\n• Час · 1 час — 111 ⭐\n• День · 1 день — 555 ⭐\n• Неделя · 7 дней — 777 ⭐\n• бессрочно — 3333 ⭐\nЦена: от 111 ⭐\n\n<b>Условия действий:</b>\n• Мут — Бесплатно до 1 дня, далее по тарифам\n• Бан — По тарифам\n• Запрет медиа — Бесплатно до 3 дней, далее по тарифам\n• Снятие мута — Бесплатно\n• Разбан — 321 ⭐\n• Кик — Бесплатно\n\n<b>Как оформить:</b> Назови участника и опиши действие обычными словами — недостающие детали я уточню до голосования.\n\n<b>Решение:</b> голосование идёт по таймеру. «За» больше «Против» — одобрено; при равенстве или отсутствии голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер, поручить мне что-нибудь или предложить действие в отношении участника чата.\nВыбери услугу и опиши, чего хочешь. Перед запуском покажу условия и стоимость; если каких-то данных не хватает, уточню.\n\nСейчас нет активных услуг.\n"}
[0011] t=1797325200 virtual_participant:callback_pressed {"button_text":"👤 Аватар","callback_data":"sp:p:avatar","message_id":1001,"name":"U7001","user_id":7001}
[0012] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:avatar:3600","text":"1 час — 150 ⭐"},{"data":"sp:start:avatar:86400","text":"Сутки · 1 день — 350 ⭐"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"👤 <b>Сменить аватар</b>\nМожешь на время сменить мне фотографию профиля. Она будет действовать во всех чатах, а после окончания срока вернётся прежний аватар.\nНапример: фото на несколько часов; своя картинка на день; вернуть прежний аватар по окончании срока. Это лишь примеры — можно описать своими словами.\n\n<b>Выбери срок:</b>\n• 1 час — 150 ⭐\n• Сутки · 1 день — 350 ⭐\nЦена: от 150 ⭐\n\n<b>Как оформить:</b> Выбери срок и пришли изображение или ответь на сообщение с картинкой.\n\n⚠️ <b>Область:</b> изменение затронет все чаты."}
[0013] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер, поручить мне что-нибудь или предложить действие в отношении участника чата.\nВыбери услугу и опиши, чего хочешь. Перед запуском покажу условия и стоимость; если каких-то данных не хватает, уточню.\n\nСейчас нет активных услуг.\n"}
[0014] t=1797325200 virtual_participant:callback_pressed {"button_text":"🎨 Генерации","callback_data":"sp:p:image_generation","message_id":1001,"name":"U7001","user_id":7001}
[0015] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:image_generation:0","text":"Оформить — 750 ⭐"}],[{"data":"sp:bal","text":"Мой баланс"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"🎨 <b>Сгенерировать изображение</b>\nЗдесь можно пополнять баланс генераций изображений: купленные генерации не сгорают, а бесплатные доступны по действующему дневному лимиту этого чата.\nНапример: пополнить баланс; посмотреть остаток; проверить бесплатные генерации. Это лишь примеры — можно описать своими словами.\n\nБаланс: куплено генераций — 0; бесплатных сегодня — 2 из 2.\n\n<b>Пакет:</b> 5 генераций\n\nЦена: 750 ⭐\n\nПромпт здесь не нужен: выбери пакет, и генерации добавятся к балансу. Баланс и бесплатный лимит показаны по фактическим данным сервера."}
[0016] t=1797325200 check:check telegram-main-nested.home_intro: expected=True actual=True OK
[0017] t=1797325200 check:check telegram-main-nested.home_buttons_exact: expected=True actual=True OK
[0018] t=1797325200 check:check telegram-main-nested.home_no_old_buttons: expected=True actual=True OK
[0019] t=1797325200 check:check telegram-main-nested.home_no_tokens: expected=True actual=True OK
[0020] t=1797325200 check:check telegram-main-nested.home_no_internal_status: expected=True actual=True OK
[0021] t=1797325200 check:check telegram-main-nested.personality_choice_explanation: expected=True actual=True OK
[0022] t=1797325200 check:check telegram-main-nested.personality_choice_buttons: expected=True actual=True OK
[0023] t=1797325200 check:check telegram-main-nested.personality_choice_no_tokens: expected=True actual=True OK
[0024] t=1797325200 check:check telegram-main-nested.task.card_has_Можешь попросить: expected=True actual=True OK
[0025] t=1797325200 check:check telegram-main-nested.task.card_has_Например:: expected=True actual=True OK
[0026] t=1797325200 check:check telegram-main-nested.task.card_has_напомнить о встр: expected=True actual=True OK
[0027] t=1797325200 check:check telegram-main-nested.task.card_has_присылать подбор: expected=True actual=True OK
[0028] t=1797325200 check:check telegram-main-nested.task.card_has_выполнить цепочк: expected=True actual=True OK
[0029] t=1797325200 check:check telegram-main-nested.task.card_has_Опиши задачу обы: expected=True actual=True OK
[0030] t=1797325200 check:check telegram-main-nested.task.card_has_Как оформить:: expected=True actual=True OK
[0031] t=1797325200 check:check telegram-main-nested.task.card_has_500 ⭐: expected=True actual=True OK
[0032] t=1797325200 check:check telegram-main-nested.task.card_no_tokens: expected=True actual=True OK
[0033] t=1797325200 check:check telegram-main-nested.task.card_no_internal_status: expected=True actual=True OK
[0034] t=1797325200 check:check telegram-main-nested.moderation.card_has_Предложи действи: expected=True actual=True OK
[0035] t=1797325200 check:check telegram-main-nested.moderation.card_has_После оформления: expected=True actual=True OK
[0036] t=1797325200 check:check telegram-main-nested.moderation.card_has_Например:: expected=True actual=True OK
[0037] t=1797325200 check:check telegram-main-nested.moderation.card_has_замутить на час: expected=True actual=True OK
[0038] t=1797325200 check:check telegram-main-nested.moderation.card_has_запретить отправ: expected=True actual=True OK
[0039] t=1797325200 check:check telegram-main-nested.moderation.card_has_Мут: expected=True actual=True OK
[0040] t=1797325200 check:check telegram-main-nested.moderation.card_has_Бесплатно до 1 д: expected=True actual=True OK
[0041] t=1797325200 check:check telegram-main-nested.moderation.card_has_Запрет медиа: expected=True actual=True OK
[0042] t=1797325200 check:check telegram-main-nested.moderation.card_has_Бесплатно до 3 д: expected=True actual=True OK
[0043] t=1797325200 check:check telegram-main-nested.moderation.card_has_Бан: expected=True actual=True OK
[0044] t=1797325200 check:check telegram-main-nested.moderation.card_has_По тарифам: expected=True actual=True OK
[0045] t=1797325200 check:check telegram-main-nested.moderation.card_has_Разбан: expected=True actual=True OK
[0046] t=1797325200 check:check telegram-main-nested.moderation.card_has_321 ⭐: expected=True actual=True OK
[0047] t=1797325200 check:check telegram-main-nested.moderation.card_has_Решение:: expected=True actual=True OK
[0048] t=1797325200 check:check telegram-main-nested.moderation.card_has_голосование идёт: expected=True actual=True OK
[0049] t=1797325200 check:check telegram-main-nested.moderation.card_has_«За» больше: expected=True actual=True OK
[0050] t=1797325200 check:check telegram-main-nested.moderation.card_has_Цена: от 111 ⭐: expected=True actual=True OK
[0051] t=1797325200 check:check telegram-main-nested.moderation.card_no_tokens: expected=True actual=True OK
[0052] t=1797325200 check:check telegram-main-nested.moderation.card_no_internal_status: expected=True actual=True OK
[0053] t=1797325200 check:check telegram-main-nested.moderation.disabled_absent_Удаление: expected=True actual=True OK
[0054] t=1797325200 check:check telegram-main-nested.moderation.disabled_absent_Удаление: expected=True actual=True OK
[0055] t=1797325200 check:check telegram-main-nested.moderation.disabled_absent_Снятие з: expected=True actual=True OK
[0056] t=1797325200 check:check telegram-main-nested.moderation.vote_rules_present: expected=True actual=True OK
[0057] t=1797325200 check:check telegram-main-nested.avatar.card_has_Можешь на время : expected=True actual=True OK
[0058] t=1797325200 check:check telegram-main-nested.avatar.card_has_во всех чатах: expected=True actual=True OK
[0059] t=1797325200 check:check telegram-main-nested.avatar.card_has_после окончания : expected=True actual=True OK
[0060] t=1797325200 check:check telegram-main-nested.avatar.card_has_Например:: expected=True actual=True OK
[0061] t=1797325200 check:check telegram-main-nested.avatar.card_has_своя картинка на: expected=True actual=True OK
[0062] t=1797325200 check:check telegram-main-nested.avatar.card_has_Выбери срок и пр: expected=True actual=True OK
[0063] t=1797325200 check:check telegram-main-nested.avatar.card_has_Область:: expected=True actual=True OK
[0064] t=1797325200 check:check telegram-main-nested.avatar.card_has_изменение затрон: expected=True actual=True OK
[0065] t=1797325200 check:check telegram-main-nested.avatar.card_has_от 150: expected=True actual=True OK
[0066] t=1797325200 check:check telegram-main-nested.avatar.card_has_150 ⭐: expected=True actual=True OK
[0067] t=1797325200 check:check telegram-main-nested.avatar.card_has_350 ⭐: expected=True actual=True OK
[0068] t=1797325200 check:check telegram-main-nested.avatar.card_no_tokens: expected=True actual=True OK
[0069] t=1797325200 check:check telegram-main-nested.avatar.card_no_internal_status: expected=True actual=True OK
[0070] t=1797325200 check:check telegram-main-nested.image_generation.card_has_Здесь можно попо: expected=True actual=True OK
[0071] t=1797325200 check:check telegram-main-nested.image_generation.card_has_купленные генера: expected=True actual=True OK
[0072] t=1797325200 check:check telegram-main-nested.image_generation.card_has_бесплатные досту: expected=True actual=True OK
[0073] t=1797325200 check:check telegram-main-nested.image_generation.card_has_Например:: expected=True actual=True OK
[0074] t=1797325200 check:check telegram-main-nested.image_generation.card_has_пополнить баланс: expected=True actual=True OK
[0075] t=1797325200 check:check telegram-main-nested.image_generation.card_has_Промпт здесь не : expected=True actual=True OK
[0076] t=1797325200 check:check telegram-main-nested.image_generation.card_has_Пакет:: expected=True actual=True OK
[0077] t=1797325200 check:check telegram-main-nested.image_generation.card_has_5 генераций: expected=True actual=True OK
[0078] t=1797325200 check:check telegram-main-nested.image_generation.card_has_Цена:: expected=True actual=True OK
[0079] t=1797325200 check:check telegram-main-nested.image_generation.card_has_750 ⭐: expected=True actual=True OK
[0080] t=1797325200 check:check telegram-main-nested.image_generation.card_has_Баланс:: expected=True actual=True OK
[0081] t=1797325200 check:check telegram-main-nested.image_generation.card_no_tokens: expected=True actual=True OK
[0082] t=1797325200 check:check telegram-main-nested.image_generation.card_no_internal_status: expected=True actual=True OK
[0083] t=1797325200 check:check telegram-main-nested.task_card.not_huge: expected=True actual=True OK
[0084] t=1797325200 check:check telegram-main-nested.moderation_card.not_huge: expected=True actual=True OK
[0085] t=1797325200 check:check telegram-main-nested.avatar_card.not_huge: expected=True actual=True OK
[0086] t=1797325200 check:check telegram-main-nested.image_generation_card.not_huge: expected=True actual=True OK
[0087] t=1797325200 check:verdict verdict=PASS
