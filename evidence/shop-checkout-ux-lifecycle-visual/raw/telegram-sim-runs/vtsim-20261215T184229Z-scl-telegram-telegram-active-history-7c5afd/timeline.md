# Virtual Telegram run vtsim-20261215T184229Z-scl-telegram-telegram-active-history-7c5afd

- Scenario: scl-telegram-telegram-active-history
- Verdict: PASS
- Seed: 1234
- Commit: 9e0fd9e82cefc6e3d744b0394c688c74d185c334
- Checks: 0 (0 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1002 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Личность</b> — Пират — действует до '
[0004] t=1797325200 virtual_participant:callback_pressed {"button_text":"Остановить: Личность — Пират · 16.12 14:00","callback_data":"sp:oc:7936aa7d4aa84e11a108c8f515df4de7","message_id":1002,"name":"U7001","user_id":7001}
[0005] t=1797325200 virtual_telegram:message_edited {"chat_id":7001,"message_id":1002,"reply_markup":[[{"data":"sp:oc:0e1b1cc715274d07916a8867de8d2b6f","text":"Остановить: Личность — Пират"}],[{"data":"sp:oc:31207fac3774414bbda8f356ebd6e113","text":"Остановить: Модерация — мут для Лёха"}],[{"data":"sp:oc:dc5640b7b356480eae4cced0229bd5b5","text":"Остановить: Поручение — Отвечать Лёхе на латинском"}]],"text":"⏳ <b>Мои активные услуги</b>\n• <b>Личность</b> — Пират — действует до 16.12 14:00 · осталось 1 дн\n• <b>Модерация</b> — мут для Лёха — действует до 16.12 14:00 · осталось 1 дн\n• <b>Аватар</b> — Ночной город — действует до 16.12 14:00 · осталось 1 дн · во всех чатах\n• <b>Поручение</b> — Отвечать Лёхе на латинском — действует до 16.12 14:00 · осталось 1 дн"}
[0006] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои покупки","callback_data":"sp:mine","message_id":1001,"name":"U7001","user_id":7001}
[0007] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1003 reply_to=None text='🧾 <b>Мои покупки</b>\n• Личность — Отменено — Бесплатно — 15.12\n• Лично'
[0008] t=1797325200 virtual_participant:callback_pressed {"button_text":"status","callback_data":"sp:st:0e1b1cc715274d07916a8867de8d2b6f","message_id":400,"name":"U7001","user_id":7001}
[0009] t=1797325200 virtual_participant:callback_pressed {"button_text":"История услуг","callback_data":"sp:hist","message_id":1001,"name":"U7001","user_id":7001}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:home","text":"← В магазин"},{"data":"sp:close","text":"Закрыть"}]],"text":"📜 <b>История услуг</b>\n✗ 🧠 <b>Личность</b> — Пират — Покупатель · Отменено · только что\n✗ 🧠 <b>Личность</b> — Робот-учитель — Покупатель · Отменено · только что\n↺ 🧠 <b>Личность</b> — Старый сторож — Покупатель · Заменена новой услугой · 1 мин назад\n✓ 🧠 <b>Личность</b> — Василиса Премудрая — Покупатель · Выполнено · 3 ч назад"}
[0011] t=1797325200 check:verdict verdict=PASS
