# Virtual Telegram run vtsim-20261216T231924Z-shop-visual-shop-release-361-tg-free-moderation-a82c92

- Scenario: shop-visual-shop-release-361-tg-free-moderation
- Verdict: PASS
- Seed: 12
- Commit: b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df
- Checks: 1 (1 ok)

- Final virtual time: 1797463164

[0001] t=1797463164 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Пору'
[0002] t=1797463164 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"Покупатель","user_id":7001}
[0003] t=1797463164 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:0","text":"Предложить модерацию"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\n\nПредложи замутить, кикнуть или забанить участника, удалить сообщения или снять ограничение.\n\nРешение принимается голосованием. Если голосов за больше, чем против, я выполню действие.\n\nСтоимость: Бесплатно"}
[0004] t=1797463164 virtual_participant:callback_pressed {"button_text":"Предложить модерацию","callback_data":"sp:start:moderation:0","message_id":1001,"name":"Покупатель","user_id":7001}
[0005] t=1797463164 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='⚖️ <b>Модерация</b>\n\nКого и как нужно ограничить?'
[0006] t=1797463164 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797463164 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:ic:77ea725d:1a41942f6238","text":"Начать голосование"}],[{"data":"sp:ie:77ea725d","text":"Изменить"}],[{"data":"sp:ix:77ea725d","text":"Отмена"}]],"text":"Замутить @u5005 на 15 минут?\n\nБесплатно. Решает голосование.\nГолосование идёт 10 мин. Решение: «За» больше «Против»; при равенстве или без голосов — отклонено. Одного голоса «За» при отсутствии «Против» достаточно."}
[0008] t=1797463164 virtual_participant:callback_pressed {"button_text":"Начать голосование","callback_data":"sp:ic:77ea725d:1a41942f6238","message_id":1002,"name":"Покупатель","user_id":7001}
[0009] t=1797463164 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:st:0b0a95e8cd6c6ce2f15577b8167f0dac","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Запускаю голосование."}
[0010] t=1797463164 virtual_telegram:poll_created poll=poll-1 msg=1003 open_period=600 closes_at=1797463764
[0011] t=1797463164 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0012] t=1797463164 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0013] t=1797463164 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=301 text='🧠 <b>Личность</b>\nЛичность: Будь пиратом\nОбласть действия: эта беседа\n'
[0014] t=1797463164 virtual_participant:callback_pressed {"button_text":"Получить бесплатно","callback_data":"sp:c:cac42b98:0:2cfa89ecec79","message_id":1005,"name":"Покупатель","user_id":8101}
[0015] t=1797463164 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:o:f64e422274b64fb9174969813845fb25","text":"Обновить"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"🧠 <b>Личность</b>\nЗапущено"}
[0016] t=1797463164 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=311 text='👤 <b>Аватар</b>\n\nПришли картинку или ответь на нужное изображение.'
[0017] t=1797463164 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1006,"reply_markup":[[{"data":"sp:c:51328b48:0:937ae81bc26b","text":"Получить бесплатно"}],[{"data":"sp:bk:51328b48","text":"← Назад"},{"data":"sp:e:51328b48","text":"Изменить"}],[{"data":"sp:x:51328b48","text":"Отмена"}]],"text":"👤 <b>Аватар</b>\nИзображение: выбрано\nОбласть действия: во всех чатах\nСрок аватара: 15 минут\nСтоимость: Бесплатно\n\n⚠️ Изменение затронет все чаты, а не только эту беседу."}
[0018] t=1797463164 check:check telegram_free_moderation_natural_flow: expected=True actual=True OK
[0019] t=1797463164 check:verdict verdict=PASS
