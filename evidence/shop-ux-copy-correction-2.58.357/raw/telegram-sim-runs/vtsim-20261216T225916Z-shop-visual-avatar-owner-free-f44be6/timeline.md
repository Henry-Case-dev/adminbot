# Virtual Telegram run vtsim-20261216T225916Z-shop-visual-avatar-owner-free-f44be6

- Scenario: shop-visual-avatar-owner-free
- Verdict: PASS
- Seed: 12
- Commit: bc652da56a21a8057b86640807d076b7e4e4c6cd
- Checks: 0 (0 ok)

- Final virtual time: 1797461954

[0001] t=1797461954 virtual_telegram:media_sent {"chat_id":-1005778012842,"filename":"avatar.png","media_kind":"photo","message_id":1001,"mime":"","size":104}
[0002] t=1797461954 telegram_media:message_sent chat=-1005778012842 msg=1001 reply_to=None text='👤 Сменить аватар\n\nСрок: 1 ч.\nСтоимость: Бесплатно.\nАватар изменится во'
[0003] t=1797461954 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\n🧠 Личность — изменить мой характер.\n📋 Пору'
[0004] t=1797461954 virtual_participant:callback_pressed {"button_text":"👤 Аватар","callback_data":"sp:p:avatar","message_id":1002,"name":"Покупатель","user_id":9001}
[0005] t=1797461954 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:start:avatar:86400","text":"Изменить аватар"}],[{"data":"sp:home","text":"← Назад"},{"data":"sp:close","text":"Закрыть"}]],"text":"👤 <b>Аватар</b>\n\nИзмени мою аватарку на выбранное время.\n\nОтправь картинку или ответь на изображение, которое хочешь поставить.\n\n<b>Тарифы:</b>\n• Аватар на 1 день — Бесплатно"}
[0006] t=1797461954 virtual_participant:callback_pressed {"button_text":"Изменить аватар","callback_data":"sp:start:avatar:86400","message_id":1002,"name":"Покупатель","user_id":9001}
[0007] t=1797461954 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1002 text='👤 <b>Аватар</b>\n\nПришли картинку или ответь на нужное изображение.'
[0008] t=1797461954 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0009] t=1797461954 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1003,"reply_markup":[[{"data":"sp:c:df5fa173:0:783879ac361e","text":"Получить бесплатно"}],[{"data":"sp:bk:df5fa173","text":"← Назад"},{"data":"sp:e:df5fa173","text":"Изменить"}],[{"data":"sp:x:df5fa173","text":"Отмена"}]],"text":"👤 <b>Аватар</b>\nИзображение: выбрано\nОбласть действия: во всех чатах\nСрок аватара: 1 день\nСтоимость: Бесплатно\n\n⚠️ Изменение затронет все чаты, а не только эту беседу."}
[0010] t=1797461954 check:verdict verdict=PASS
