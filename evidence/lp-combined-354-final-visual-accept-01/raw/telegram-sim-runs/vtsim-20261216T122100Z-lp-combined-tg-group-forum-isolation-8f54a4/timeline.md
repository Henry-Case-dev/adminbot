# Virtual Telegram run vtsim-20261216T122100Z-lp-combined-tg-group-forum-isolation-8f54a4

- Scenario: lp-combined-tg-group-forum-isolation
- Verdict: PASS
- Seed: 350
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 7 (7 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":100,"name":"Покупатель","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":11,"user_id":7001}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"Покупатель","user_id":7001}
[0004] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.\nЛич'
[0005] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797325200 virtual_participant:user_message {"message_id":502,"name":"Покупатель","reply_to_message_id":null,"text":"описание из темы Б","thread_id":22,"user_id":7001}
[0007] t=1797325200 virtual_participant:user_message {"message_id":503,"name":"Покупатель","reply_to_message_id":null,"text":"описание из темы А","thread_id":11,"user_id":7001}
[0008] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[[{"data":"sp:cc:66c92c13","text":"Да"}],[{"data":"sp:ce:66c92c13","text":"Изменить"},{"data":"sp:cx:66c92c13","text":"Отмена"}]],"text":"Меняем личность на эту?\nЛичность для Тестовая\nописание из темы А\nВсё верно?\nНажатие «Да» ещё не запускает услугу: дальше покажу срок, условия и окончательную стоимость."}
[0009] t=1797325200 check:check group-forum-isolation.topic_a_scope: expected=True actual=True OK
[0010] t=1797325200 check:check group-forum-isolation.topic_b_not_pending: expected=True actual=True OK
[0011] t=1797325200 check:check group-forum-isolation.topic_b_ignored: expected=True actual=True OK
[0012] t=1797325200 check:check group-forum-isolation.topic_a_pending: expected=True actual=True OK
[0013] t=1797325200 check:check group-forum-isolation.topic_a_continues: expected=True actual=True OK
[0014] t=1797325200 check:check group-forum-isolation.forum_confirm_text: expected=True actual=True OK
[0015] t=1797325200 check:check group-forum-isolation.forum_no_tokens: expected=True actual=True OK
[0016] t=1797325200 check:verdict verdict=PASS
