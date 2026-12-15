# Virtual Telegram run vtsim-20261215T202145Z-scl-telegram-telegram-active-history-7d4173

- Scenario: scl-telegram-telegram-active-history
- Verdict: PASS
- Seed: 1234
- Commit: 03a96c7668faac93c9f19e7712f8e3fdf9e83ad5
- Checks: 0 (0 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1002 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Модерация</b> — мут — Лёха — действу'
[0004] t=1797325200 virtual_participant:callback_pressed {"button_text":"Остановить: Личность — Пират · чат: Тестовая","callback_data":"sp:oc:85a9eeb99d4c41af8e151664885773b3","message_id":1002,"name":"U7001","user_id":7001}
[0005] t=1797325200 virtual_telegram:message_edited {"chat_id":7001,"message_id":1002,"reply_markup":[[{"data":"sp:oc:4f147fd5ed34407cbfc64b7aeb398431","text":"Остановить: Модерация — мут — Лёха · чат: Тестовая"}],[{"data":"sp:oc:5007944c665e4a02acb34603aa8c9537","text":"Остановить: Личность — Пират · чат: Семейный чат"}],[{"data":"sp:oc:720fd4718bff40bf84a95071602595c6","text":"Остановить: Поручение — Отвечать Лё…на латинском · чат: Тестовая"}]],"text":"⏳ <b>Мои активные услуги</b>\n• <b>Модерация</b> — мут — Лёха — действует до 16.12 14:00 · осталось 1 дн · чат: Тестовая\n• <b>Личность</b> — Пират — действует до 16.12 14:00 · осталось 1 дн · чат: Семейный чат\n• <b>Поручение</b> — Отвечать Лёхе на латинском — действует до 16.12 14:00 · осталось 1 дн · чат: Тестовая\n• <b>Аватар</b> — Ночной город — действует до 16.12 14:00 · осталось 1 дн · во всех чатах"}
[0006] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои покупки","callback_data":"sp:mine","message_id":1001,"name":"U7001","user_id":7001}
[0007] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1003 reply_to=None text='🧾 <b>Мои покупки</b>\n• <b>Личность</b> — Робот-учитель · чат: Тестовая'
[0008] t=1797325200 virtual_participant:callback_pressed {"button_text":"status","callback_data":"sp:st:5007944c665e4a02acb34603aa8c9537","message_id":400,"name":"U7001","user_id":7001}
[0009] t=1797325200 virtual_participant:callback_pressed {"button_text":"История услуг","callback_data":"sp:hist","message_id":1001,"name":"U7001","user_id":7001}
[0010] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:home","text":"← В магазин"},{"data":"sp:close","text":"Закрыть"}]],"text":"📜 <b>История услуг</b>\n✗ 🧠 <b>Личность</b> — Пират — Покупатель · Отменено · только что\n✗ 🧠 <b>Личность</b> — Робот-учитель — Покупатель · Отменено · только что\n↺ 🧠 <b>Личность</b> — Старый сторож — Покупатель · Заменена новой услугой · 1 мин назад\n✓ 🧠 <b>Личность</b> — Василиса Премудрая — Покупатель · Выполнено · 3 ч назад"}
[0011] t=1797325200 check:verdict verdict=PASS
