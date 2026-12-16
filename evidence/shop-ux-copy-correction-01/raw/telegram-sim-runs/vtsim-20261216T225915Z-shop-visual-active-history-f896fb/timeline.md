# Virtual Telegram run vtsim-20261216T225915Z-shop-visual-active-history-f896fb

- Scenario: shop-visual-active-history
- Verdict: PASS
- Seed: 12
- Commit: bc652da56a21a8057b86640807d076b7e4e4c6cd
- Checks: 0 (0 ok)

- Final virtual time: 1797461954

[0001] t=1797461954 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Пору'
[0002] t=1797461954 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1001,"name":"Покупатель","user_id":7001}
[0003] t=1797461954 virtual_telegram:message_sent chat=7001 msg=1002 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Личность</b> — Пират — действует до '
[0004] t=1797461954 virtual_participant:callback_pressed {"button_text":"Мои покупки","callback_data":"sp:mine","message_id":1001,"name":"Покупатель","user_id":7001}
[0005] t=1797461954 virtual_telegram:message_sent chat=7001 msg=1003 reply_to=None text='🧾 <b>Мои покупки</b>\n• <b>Личность</b> — Пират · чат: Тестовая — Дейст'
[0006] t=1797461954 virtual_participant:callback_pressed {"button_text":"История услуг","callback_data":"sp:hist","message_id":1001,"name":"Покупатель","user_id":7001}
[0007] t=1797461954 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:home","text":"← В магазин"},{"data":"sp:close","text":"Закрыть"}]],"text":"📜 <b>История услуг</b>\n↺ 📋 <b>Поручение</b> — Старый сторож — Покупатель · Заменена новой услугой · только что\n✓ 📋 <b>Поручение</b> — Напомни полить цветы — Покупатель · Выполнено · только что"}
[0008] t=1797461954 virtual_participant:callback_pressed {"button_text":"← В магазин","callback_data":"sp:home","message_id":1001,"name":"Покупатель","user_id":7001}
[0009] t=1797461954 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:per","text":"🧠 Личность"},{"data":"sp:p:task","text":"📋 Поручения"}],[{"data":"sp:p:moderation","text":"⚖️ Модерация"},{"data":"sp:p:avatar","text":"👤 Аватар"}],[{"data":"sp:p:image_generation","text":"🎨 Генерации"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:hist","text":"История услуг"}],[{"data":"sp:active","text":"Мои активные услуги"},{"data":"sp:close","text":"Закрыть"}]],"text":"🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Поручения — поручить мне что-нибудь.\n⚖️ Модерация — муты, баны и другие ограничения.\n👤 Аватар — изменить мою аватарку.\n🎨 Генерации — купить генерации изображений.\n\nВыбери услугу, с оформлением я помогу.\n\n⚡ <b>Активные услуги чата</b>\n• ⚖️ <b>Модерация</b> — мут — Лёха · Покупатель · до 18.12 03:59 · осталось 23 ч 59 мин\n• 👤 <b>Аватар</b> · Лёха · во всех чатах · до 16.01 03:59 · осталось 29 дн 23 ч\n• 📋 <b>Поручение</b> — Каждое утро присылай новости · Покупатель · до 16.01 03:59 · осталось 29 дн 23 ч\n• 🧠 <b>Личность</b> — Пират · Покупатель · до 16.01 03:59 · осталось 29 дн 23 ч\n• 📋 <b>Поручение</b> — Присылай сводку по пятницам · Покупатель · бессрочно"}
[0010] t=1797461954 virtual_participant:callback_pressed {"button_text":"📋 Поручения","callback_data":"sp:p:task","message_id":1001,"name":"Покупатель","user_id":7001}
[0011] t=1797461954 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:task:0","text":"Дать поручение"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"📋 <b>Поручения</b>\n\nПоручи мне что-нибудь. Я могу выполнять разовые задания, работать по расписанию или реагировать на события в чате.\n\nНапример:\n- Напомни завтра о встрече.\n- Каждое утро присылай новости.\n- Когда Вася напишет, отправь ему эту картинку.\n\nСейчас: активно — Каждое утро присылай новости · Покупатель · до 16.01 03:59 · осталось 29 дн 23 ч\n\n<b>Тарифы:</b>\n• Поручение — Бесплатно"}
[0012] t=1797461954 check:verdict verdict=PASS
