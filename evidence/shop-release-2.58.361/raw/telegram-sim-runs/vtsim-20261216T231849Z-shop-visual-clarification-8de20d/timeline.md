# Virtual Telegram run vtsim-20261216T231849Z-shop-visual-clarification-8de20d

- Scenario: shop-visual-clarification
- Verdict: PASS
- Seed: 12
- Commit: b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df
- Checks: 0 (0 ok)

- Final virtual time: 1797463127

[0001] t=1797463127 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Пору'
[0002] t=1797463127 virtual_participant:callback_pressed {"button_text":"⚖️ Модерация","callback_data":"sp:p:moderation","message_id":1001,"name":"Покупатель","user_id":7001}
[0003] t=1797463127 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:moderation:0","text":"Предложить модерацию"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"⚖️ <b>Модерация</b>\n\nПредложи замутить, кикнуть или забанить участника, удалить сообщения или снять ограничение.\n\nРешение принимается голосованием. Если голосов за больше, чем против, я выполню действие.\n\n<b>Тарифы:</b>\n• Снятие мута — 75 ★\n• Разбан — 75 ★\n• Кик — 75 ★\n• Удаление одного сообщения — 75 ★\n• Снятие запрета медиа — 75 ★"}
[0004] t=1797463127 virtual_participant:callback_pressed {"button_text":"Предложить модерацию","callback_data":"sp:start:moderation:0","message_id":1001,"name":"Покупатель","user_id":7001}
[0005] t=1797463127 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='⚖️ <b>Модерация</b>\n\nКого и как нужно ограничить?'
[0006] t=1797463127 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797463127 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:bk:d898f746","text":"← Назад"},{"data":"sp:ix:d898f746","text":"Отмена"}]],"text":"Кого замутить? Напиши ник, @username или ID — или ответь на его сообщение.\n\nОтветь обычным сообщением. Звёзды пока не списаны."}
[0008] t=1797463127 virtual_participant:callback_pressed {"button_text":"Отмена","callback_data":"sp:ix:d898f746","message_id":1002,"name":"Покупатель","user_id":7001}
[0009] t=1797463127 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[],"text":"Оформление отменено."}
[0010] t=1797463127 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0011] t=1797463127 check:verdict verdict=PASS
