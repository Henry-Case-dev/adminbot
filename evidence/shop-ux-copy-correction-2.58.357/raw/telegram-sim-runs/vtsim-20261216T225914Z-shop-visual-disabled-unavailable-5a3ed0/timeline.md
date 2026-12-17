# Virtual Telegram run vtsim-20261216T225914Z-shop-visual-disabled-unavailable-5a3ed0

- Scenario: shop-visual-disabled-unavailable
- Verdict: PASS
- Seed: 12
- Commit: bc652da56a21a8057b86640807d076b7e4e4c6cd
- Checks: 0 (0 ok)

- Final virtual time: 1797461954

[0001] t=1797461954 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n⚖️ Мод'
[0002] t=1797461954 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"Покупатель","user_id":7001}
[0003] t=1797461954 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\n\nПредложи замутить, кикнуть или забанить участника, удалить сообщения или снять ограничение.\n\nРешение принимается голосованием. Если голосов за больше, чем против, я выполню действие.\n\nМодерация доступна только там, где я могу провести голосование."}
[0004] t=1797461954 virtual_participant:callback_pressed {"button_text":"← Назад","callback_data":"sp:home","message_id":1001,"name":"Покупатель","user_id":7001}
[0005] t=1797461954 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:moderation","text":"⚖️ Модерация"}],[{"data":"sp:p:avatar","text":"👤 Аватар"},{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n⚖️ Модерация — муты, баны и другие ограничения.\n👤 Аватар — изменить мою аватарку.\n🎨 Генерации — купить генерации изображений.\n\nВыбери услугу, с оформлением я помогу."}
[0006] t=1797461954 virtual_participant:callback_pressed {"button_text":"🎨 Генерации","callback_data":"sp:p:image_generation","message_id":1001,"name":"Покупатель","user_id":7001}
[0007] t=1797461954 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"🎨 <b>Генерации</b>\n\nКупи генерации, чтобы просить меня создавать и редактировать изображения.\n\nКупленные генерации не сгорают.\n\n<b>Твой баланс:</b> сейчас недоступен\n\nНедоступно: цена настроена некорректно."}
[0008] t=1797461954 check:verdict verdict=PASS
